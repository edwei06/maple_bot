"""AutoFarm GUI — tkinter 控制面板 + 設定編輯器。

功能：
  - Tab 1「控制」：Profile 選擇、Start/Stop、即時 Log
  - Tab 2「設定」：編輯定時技能、機率技能、回城時間、Discord 等常用參數
啟動時自動檢查管理員權限，未提升則提示 UAC 重啟。
"""

import sys
import os
import ctypes
import threading
import queue
import json
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox

from .config.profiles import load_profiles
from .core.hotkeys import reset_stop_latch, set_stop_latch
from .gui_redirect import StdoutRedirector


# ─────────────────────────────────────────────
# 管理員權限工具
# ─────────────────────────────────────────────

def check_admin() -> bool:
    """檢查目前是否以管理員身分執行。"""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    """透過 UAC 以管理員身分重新啟動目前腳本。"""
    params = " ".join(f'"{a}"' for a in sys.argv)
    ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, params, None, 1,
    )
    sys.exit(0)


# ─────────────────────────────────────────────
# GUI 主類別
# ─────────────────────────────────────────────

class AutoFarmGUI:
    def __init__(self):
        self._root = tk.Tk()
        self._root.title("AutoFarm v9")
        self._root.geometry("780x620")
        self._root.resizable(True, True)

        self._log_queue: queue.Queue = queue.Queue()
        self._bot_thread: threading.Thread | None = None
        self._profiles: dict = {}
        self._profile_names: list[str] = []
        self._closing = False

        self._build_ui()
        self._load_profiles()
        self._install_stdout_redirect()
        self._poll_log_queue()

    # ── UI 建構 ──

    def _build_ui(self):
        # Profile 選擇列（頂部，兩個 Tab 共用）
        frm_top = ttk.Frame(self._root, padding=(10, 10, 10, 5))
        frm_top.pack(fill=tk.X)

        ttk.Label(frm_top, text="Profile:").pack(side=tk.LEFT, padx=(0, 5))
        self._combo = ttk.Combobox(frm_top, state="readonly", width=40)
        self._combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Notebook（雙分頁）
        self._notebook = ttk.Notebook(self._root)
        self._notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=(0, 5))

        # Tab 1: 控制
        tab_control = ttk.Frame(self._notebook)
        self._notebook.add(tab_control, text=" 控制 ")
        self._build_control_tab(tab_control)

        # Tab 2: 設定
        tab_settings = ttk.Frame(self._notebook)
        self._notebook.add(tab_settings, text=" 設定 ")
        self._build_settings_tab(tab_settings)

    def _build_control_tab(self, parent):
        """建構「控制」分頁：Start/Stop + Log。"""
        # 按鈕列
        frm_btn = ttk.Frame(parent, padding=(10, 5, 10, 5))
        frm_btn.pack(fill=tk.X)

        self._btn_start = ttk.Button(frm_btn, text="Start (F5)", command=self._on_start)
        self._btn_start.pack(side=tk.LEFT, padx=(0, 5))

        self._btn_stop = ttk.Button(frm_btn, text="Stop (F12)", command=self._on_stop, state=tk.DISABLED)
        self._btn_stop.pack(side=tk.LEFT)

        # 視覺系統狀態
        self._vision_var = tk.StringVar(value="")
        ttk.Label(frm_btn, textvariable=self._vision_var, foreground="gray").pack(side=tk.RIGHT, padx=(10, 0))

        # 狀態列
        self._status_var = tk.StringVar(value="Status: Idle")
        ttk.Label(parent, textvariable=self._status_var, padding=(10, 0)).pack(fill=tk.X)

        # Log 顯示區
        self._log_text = scrolledtext.ScrolledText(
            parent, wrap=tk.WORD, state=tk.DISABLED,
            font=("Consolas", 9), height=20,
        )
        self._log_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=(5, 10))

        # 快捷鍵
        self._root.bind("<F5>", lambda _: self._on_start())
        self._root.bind("<F12>", lambda _: self._on_stop())

    # ── 設定分頁 ──

    def _build_settings_tab(self, parent):
        """建構「設定」分頁：常用參數編輯器。"""
        # 可捲動的設定面板
        canvas = tk.Canvas(parent, highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=canvas.yview)
        self._settings_frame = ttk.Frame(canvas, padding=10)

        self._settings_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.create_window((0, 0), window=self._settings_frame, anchor=tk.NW)
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # 滑鼠滾輪捲動
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        frm = self._settings_frame

        # ── 定時技能 ──
        lf_timed = ttk.LabelFrame(frm, text="定時技能 (Timed Skills)", padding=8)
        lf_timed.pack(fill=tk.X, pady=(0, 8))

        cols_t = ("key", "interval_min", "interval_max")
        self._tv_timed = ttk.Treeview(lf_timed, columns=cols_t, show="headings", height=4)
        self._tv_timed.heading("key", text="按鍵")
        self._tv_timed.heading("interval_min", text="最小間隔(秒)")
        self._tv_timed.heading("interval_max", text="最大間隔(秒)")
        self._tv_timed.column("key", width=80, anchor=tk.CENTER)
        self._tv_timed.column("interval_min", width=100, anchor=tk.CENTER)
        self._tv_timed.column("interval_max", width=100, anchor=tk.CENTER)
        self._tv_timed.pack(fill=tk.X)

        frm_t_input = ttk.Frame(lf_timed)
        frm_t_input.pack(fill=tk.X, pady=(5, 0))
        ttk.Label(frm_t_input, text="按鍵:").pack(side=tk.LEFT)
        self._ent_timed_key = ttk.Entry(frm_t_input, width=6)
        self._ent_timed_key.pack(side=tk.LEFT, padx=(2, 8))
        ttk.Label(frm_t_input, text="最小:").pack(side=tk.LEFT)
        self._ent_timed_min = ttk.Entry(frm_t_input, width=6)
        self._ent_timed_min.pack(side=tk.LEFT, padx=(2, 8))
        ttk.Label(frm_t_input, text="最大:").pack(side=tk.LEFT)
        self._ent_timed_max = ttk.Entry(frm_t_input, width=6)
        self._ent_timed_max.pack(side=tk.LEFT, padx=(2, 8))
        ttk.Button(frm_t_input, text="新增", command=self._add_timed_skill, width=6).pack(side=tk.LEFT, padx=2)
        ttk.Button(frm_t_input, text="刪除", command=self._del_timed_skill, width=6).pack(side=tk.LEFT, padx=2)

        # ── 機率技能 ──
        lf_chance = ttk.LabelFrame(frm, text="機率技能 (Chance Skills)", padding=8)
        lf_chance.pack(fill=tk.X, pady=(0, 8))

        cols_c = ("key", "chance")
        self._tv_chance = ttk.Treeview(lf_chance, columns=cols_c, show="headings", height=4)
        self._tv_chance.heading("key", text="按鍵")
        self._tv_chance.heading("chance", text="機率 (0~1)")
        self._tv_chance.column("key", width=80, anchor=tk.CENTER)
        self._tv_chance.column("chance", width=100, anchor=tk.CENTER)
        self._tv_chance.pack(fill=tk.X)

        frm_c_input = ttk.Frame(lf_chance)
        frm_c_input.pack(fill=tk.X, pady=(5, 0))
        ttk.Label(frm_c_input, text="按鍵:").pack(side=tk.LEFT)
        self._ent_chance_key = ttk.Entry(frm_c_input, width=6)
        self._ent_chance_key.pack(side=tk.LEFT, padx=(2, 8))
        ttk.Label(frm_c_input, text="機率:").pack(side=tk.LEFT)
        self._ent_chance_val = ttk.Entry(frm_c_input, width=6)
        self._ent_chance_val.pack(side=tk.LEFT, padx=(2, 8))
        ttk.Button(frm_c_input, text="新增", command=self._add_chance_skill, width=6).pack(side=tk.LEFT, padx=2)
        ttk.Button(frm_c_input, text="刪除", command=self._del_chance_skill, width=6).pack(side=tk.LEFT, padx=2)

        # ── 回城設定 ──
        lf_recall = ttk.LabelFrame(frm, text="回城設定", padding=8)
        lf_recall.pack(fill=tk.X, pady=(0, 8))

        frm_recall = ttk.Frame(lf_recall)
        frm_recall.pack(fill=tk.X)
        ttk.Label(frm_recall, text="回城時間（秒, 0=不回城）:").pack(side=tk.LEFT)
        self._ent_recall_sec = ttk.Entry(frm_recall, width=8)
        self._ent_recall_sec.pack(side=tk.LEFT, padx=(5, 15))
        ttk.Label(frm_recall, text="回城按鍵:").pack(side=tk.LEFT)
        self._ent_recall_key = ttk.Entry(frm_recall, width=6)
        self._ent_recall_key.pack(side=tk.LEFT, padx=5)

        # ── 其他設定 ──
        lf_other = ttk.LabelFrame(frm, text="其他設定", padding=8)
        lf_other.pack(fill=tk.X, pady=(0, 8))

        frm_other1 = ttk.Frame(lf_other)
        frm_other1.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(frm_other1, text="衝刺循環數 (cycles):").pack(side=tk.LEFT)
        self._ent_cycles = ttk.Entry(frm_other1, width=6)
        self._ent_cycles.pack(side=tk.LEFT, padx=5)

        self._var_vision = tk.BooleanVar()
        ttk.Checkbutton(frm_other1, text="啟用 Vision 視覺系統",
                        variable=self._var_vision).pack(side=tk.LEFT, padx=(20, 0))

        # ── Discord ──
        lf_discord = ttk.LabelFrame(frm, text="Discord 通知", padding=8)
        lf_discord.pack(fill=tk.X, pady=(0, 8))

        frm_dc1 = ttk.Frame(lf_discord)
        frm_dc1.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(frm_dc1, text="Webhook URL:").pack(side=tk.LEFT)
        self._ent_webhook = ttk.Entry(frm_dc1, width=50)
        self._ent_webhook.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)

        self._var_notify_recall = tk.BooleanVar(value=True)
        ttk.Checkbutton(lf_discord, text="回城時傳送通知",
                        variable=self._var_notify_recall).pack(anchor=tk.W)

        # ── 儲存按鈕 ──
        frm_save = ttk.Frame(frm)
        frm_save.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(frm_save, text="儲存設定", command=self._on_save_settings).pack(side=tk.RIGHT)
        self._save_status_var = tk.StringVar(value="")
        ttk.Label(frm_save, textvariable=self._save_status_var,
                  foreground="green").pack(side=tk.RIGHT, padx=10)

    # ── Treeview 操作 ──

    def _add_timed_skill(self):
        key = self._ent_timed_key.get().strip()
        try:
            mn = int(self._ent_timed_min.get().strip())
            mx = int(self._ent_timed_max.get().strip())
        except ValueError:
            messagebox.showwarning("輸入錯誤", "最小/最大間隔必須是整數")
            return
        if not key:
            return
        self._tv_timed.insert("", tk.END, values=(key, mn, mx))
        self._ent_timed_key.delete(0, tk.END)
        self._ent_timed_min.delete(0, tk.END)
        self._ent_timed_max.delete(0, tk.END)

    def _del_timed_skill(self):
        sel = self._tv_timed.selection()
        for item in sel:
            self._tv_timed.delete(item)

    def _add_chance_skill(self):
        key = self._ent_chance_key.get().strip()
        try:
            chance = float(self._ent_chance_val.get().strip())
        except ValueError:
            messagebox.showwarning("輸入錯誤", "機率必須是數字 (0~1)")
            return
        if not key:
            return
        self._tv_chance.insert("", tk.END, values=(key, chance))
        self._ent_chance_key.delete(0, tk.END)
        self._ent_chance_val.delete(0, tk.END)

    def _del_chance_skill(self):
        sel = self._tv_chance.selection()
        for item in sel:
            self._tv_chance.delete(item)

    # ── Profile 載入 / 設定同步 ──

    def _load_profiles(self):
        self._profiles = load_profiles()
        self._profile_names = list(self._profiles.keys())
        self._combo["values"] = self._profile_names
        if self._profile_names:
            self._combo.current(0)
        self._combo.bind("<<ComboboxSelected>>", lambda _: self._on_profile_changed())
        self._on_profile_changed()

    def _on_profile_changed(self):
        """Profile 切換時更新所有相關 UI。"""
        self._update_vision_label()
        self._populate_settings()

    def _update_vision_label(self):
        """更新視覺系統狀態標籤。"""
        idx = self._combo.current()
        if idx < 0:
            self._vision_var.set("")
            return
        profile = self._profiles[self._profile_names[idx]]
        vision_cfg = profile.get('vision', {})
        enabled = vision_cfg.get('enabled', False)
        self._vision_var.set("[Vision: ON]" if enabled else "[Vision: OFF]")

    def _populate_settings(self):
        """將目前選中的 profile 參數填入設定分頁的 widget。"""
        idx = self._combo.current()
        if idx < 0:
            return
        profile = self._profiles[self._profile_names[idx]]

        # 定時技能
        for item in self._tv_timed.get_children():
            self._tv_timed.delete(item)
        for skill in profile.get('timed_skills', []):
            interval = skill.get('interval', [60, 70])
            self._tv_timed.insert("", tk.END, values=(
                skill.get('key', ''),
                interval[0] if len(interval) > 0 else 60,
                interval[1] if len(interval) > 1 else 70,
            ))

        # 機率技能
        for item in self._tv_chance.get_children():
            self._tv_chance.delete(item)
        for skill in profile.get('chance_skills', []):
            self._tv_chance.insert("", tk.END, values=(
                skill.get('key', ''),
                skill.get('chance', 0),
            ))

        # 回城
        self._ent_recall_sec.delete(0, tk.END)
        self._ent_recall_sec.insert(0, str(profile.get('town_recall_seconds', 0)))
        self._ent_recall_key.delete(0, tk.END)
        self._ent_recall_key.insert(0, profile.get('town_recall_key', 'j'))

        # Cycles
        self._ent_cycles.delete(0, tk.END)
        dl = profile.get('dash_loop', {})
        self._ent_cycles.insert(0, str(dl.get('cycles', 8)))

        # Vision
        vision_cfg = profile.get('vision', {})
        self._var_vision.set(vision_cfg.get('enabled', False))

        # Discord
        discord_cfg = profile.get('discord', {})
        self._ent_webhook.delete(0, tk.END)
        self._ent_webhook.insert(0, discord_cfg.get('webhook_url', ''))
        self._var_notify_recall.set(discord_cfg.get('notify_on_recall', True))

        self._save_status_var.set("")

    def _on_save_settings(self):
        """從設定分頁的 widget 讀取值，寫回 profiles.json。"""
        idx = self._combo.current()
        if idx < 0:
            return
        name = self._profile_names[idx]
        profile = self._profiles[name]

        # 定時技能
        timed_skills = []
        for item in self._tv_timed.get_children():
            vals = self._tv_timed.item(item, "values")
            try:
                timed_skills.append({
                    "key": str(vals[0]),
                    "interval": [int(vals[1]), int(vals[2])],
                })
            except (ValueError, IndexError):
                pass
        profile['timed_skills'] = timed_skills

        # 機率技能
        chance_skills = []
        for item in self._tv_chance.get_children():
            vals = self._tv_chance.item(item, "values")
            try:
                chance_skills.append({
                    "key": str(vals[0]),
                    "chance": float(vals[1]),
                })
            except (ValueError, IndexError):
                pass
        profile['chance_skills'] = chance_skills

        # 回城
        try:
            profile['town_recall_seconds'] = int(self._ent_recall_sec.get().strip() or 0)
        except ValueError:
            profile['town_recall_seconds'] = 0
        recall_key = self._ent_recall_key.get().strip()
        if recall_key:
            profile['town_recall_key'] = recall_key

        # Cycles
        try:
            cycles = int(self._ent_cycles.get().strip() or 8)
            if 'dash_loop' not in profile:
                profile['dash_loop'] = {}
            profile['dash_loop']['cycles'] = cycles
        except ValueError:
            pass

        # Vision
        if 'vision' not in profile:
            profile['vision'] = {}
        profile['vision']['enabled'] = self._var_vision.get()

        # Discord
        profile['discord'] = {
            'webhook_url': self._ent_webhook.get().strip(),
            'notify_on_recall': self._var_notify_recall.get(),
        }

        # 寫入檔案
        try:
            with open('profiles.json', 'w', encoding='utf-8') as f:
                json.dump(self._profiles, f, indent=2, ensure_ascii=False)
            self._save_status_var.set("已儲存!")
            print(f"[設定] Profile '{name}' 已儲存到 profiles.json")
            # 重新載入以確保同步
            self._load_profiles()
        except Exception as e:
            messagebox.showerror("儲存失敗", str(e))

    # ── Stdout 重定向 ──

    def _install_stdout_redirect(self):
        self._orig_stdout = sys.stdout
        self._orig_stderr = sys.stderr
        sys.stdout = StdoutRedirector(self._log_queue, self._orig_stdout)
        sys.stderr = StdoutRedirector(self._log_queue, self._orig_stderr)

    def _restore_stdout(self):
        sys.stdout = self._orig_stdout
        sys.stderr = self._orig_stderr

    # ── Log 輪詢（主執行緒） ──

    def _poll_log_queue(self):
        batch: list[str] = []
        try:
            while True:
                batch.append(self._log_queue.get_nowait())
        except queue.Empty:
            pass

        if batch:
            self._log_text.config(state=tk.NORMAL)
            self._log_text.insert(tk.END, "".join(batch))
            self._log_text.see(tk.END)
            self._log_text.config(state=tk.DISABLED)

        if not self._closing:
            self._root.after(100, self._poll_log_queue)

    # ── Start / Stop ──

    def _on_start(self):
        if self._bot_thread and self._bot_thread.is_alive():
            return  # 防止重複啟動

        idx = self._combo.current()
        if idx < 0:
            return

        profile_name = self._profile_names[idx]
        config = json.loads(json.dumps(self._profiles[profile_name]))  # 深拷貝

        reset_stop_latch()

        # UI 切換
        self._btn_start.config(state=tk.DISABLED)
        self._btn_stop.config(state=tk.NORMAL)
        self._combo.config(state=tk.DISABLED)
        self._status_var.set(f"Status: Running ({profile_name})")

        # 清空 log
        self._log_text.config(state=tk.NORMAL)
        self._log_text.delete("1.0", tk.END)
        self._log_text.config(state=tk.DISABLED)

        # 啟動 bot 執行緒
        self._bot_thread = threading.Thread(
            target=self._bot_thread_entry,
            args=(profile_name, config),
            daemon=True,
        )
        self._bot_thread.start()

    def _bot_thread_entry(self, profile_name: str, config: dict):
        """Bot 執行緒的進入點。"""
        try:
            from .app import run_bot
            run_bot(profile_name, config)
        except Exception as e:
            print(f"[Bot 執行緒錯誤] {e}")
        finally:
            if not self._closing:
                try:
                    self._root.after(0, self._on_bot_finished)
                except Exception:
                    pass  # GUI 已被銷毀

    def _on_bot_finished(self):
        """Bot 執行緒結束後在主執行緒恢復 UI。"""
        self._btn_start.config(state=tk.NORMAL)
        self._btn_stop.config(state=tk.DISABLED)
        self._combo.config(state="readonly")
        self._status_var.set("Status: Stopped")

    def _on_stop(self):
        if not (self._bot_thread and self._bot_thread.is_alive()):
            return
        set_stop_latch()
        self._status_var.set("Status: Stopping...")
        self._btn_stop.config(state=tk.DISABLED)

    # ── 視窗關閉 ──

    def _on_close(self):
        self._closing = True
        if self._bot_thread and self._bot_thread.is_alive():
            set_stop_latch()
            self._bot_thread.join(timeout=2.0)
        self._restore_stdout()
        self._root.destroy()

    # ── 主迴圈 ──

    def run(self):
        self._root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._root.mainloop()


# ─────────────────────────────────────────────
# 啟動入口
# ─────────────────────────────────────────────

def launch():
    """GUI 啟動入口：檢查管理員權限 → 啟動 tkinter 視窗。"""
    if not check_admin():
        # 在 tkinter 初始化前使用 Win32 原生對話框
        MB_YESNO = 0x04
        MB_ICONWARNING = 0x30
        IDYES = 6
        result = ctypes.windll.user32.MessageBoxW(
            0,
            "此程式需要系統管理員權限才能正常發送按鍵。\n\n是否以管理員身分重新啟動？",
            "AutoFarm - 需要管理員權限",
            MB_YESNO | MB_ICONWARNING,
        )
        if result == IDYES:
            relaunch_as_admin()
        else:
            sys.exit(1)

    app = AutoFarmGUI()
    app.run()
