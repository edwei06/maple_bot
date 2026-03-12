"""AutoFarm GUI — tkinter 控制面板。

功能：Profile 下拉選單、Start/Stop 按鈕、即時 Log 顯示。
啟動時自動檢查管理員權限，未提升則提示 UAC 重啟。
"""

import sys
import os
import ctypes
import threading
import queue
import json
import tkinter as tk
from tkinter import ttk, scrolledtext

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
        self._root.title("AutoFarm v8 - Vision")
        self._root.geometry("720x560")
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
        # Profile 選擇列
        frm_top = ttk.Frame(self._root, padding=10)
        frm_top.pack(fill=tk.X)

        ttk.Label(frm_top, text="Profile:").pack(side=tk.LEFT, padx=(0, 5))
        self._combo = ttk.Combobox(frm_top, state="readonly", width=40)
        self._combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # 按鈕列
        frm_btn = ttk.Frame(self._root, padding=(10, 0, 10, 5))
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
        ttk.Label(self._root, textvariable=self._status_var, padding=(10, 0)).pack(fill=tk.X)

        # Log 顯示區
        self._log_text = scrolledtext.ScrolledText(
            self._root, wrap=tk.WORD, state=tk.DISABLED,
            font=("Consolas", 9), height=22,
        )
        self._log_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=(5, 10))

        # 快捷鍵
        self._root.bind("<F5>", lambda _: self._on_start())
        self._root.bind("<F12>", lambda _: self._on_stop())

    # ── Profile 載入 ──

    def _load_profiles(self):
        self._profiles = load_profiles()
        self._profile_names = list(self._profiles.keys())
        self._combo["values"] = self._profile_names
        if self._profile_names:
            self._combo.current(0)
        self._combo.bind("<<ComboboxSelected>>", lambda _: self._update_vision_label())
        self._update_vision_label()

    def _update_vision_label(self):
        """更新視覺系統狀態標籤。"""
        idx = self._combo.current()
        if idx < 0:
            self._vision_var.set("")
            return
        profile = self._profiles[self._profile_names[idx]]
        vision_cfg = profile.get('vision', {})
        enabled = vision_cfg.get('enabled', False)
        if enabled:
            self._vision_var.set("[Vision: ON]")
        else:
            self._vision_var.set("[Vision: OFF]")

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
