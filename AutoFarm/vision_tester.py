"""
AutoFarm Vision 測試工具 v2
===========================
即時顯示遊戲畫面 + 偵測框 + HSV 取色器，用來驗證及設定視覺偵測系統。

操作說明：
  Q / ESC       → 結束
  T             → 切換偵測模式（兩者 / 僅模板 / 僅顏色）
  M             → 開關顏色遮罩疊層（半透明顯示 ColorDetector 偵測到的區域）
  S             → 儲存目前門檻值到 profiles.json
  R             → 重新載入模板（新增/修改模板後使用）
  C             → 截圖存成 screenshot_<timestamp>.png（方便用來裁切模板）
  滑鼠左鍵      → 取得該像素的 HSV 值，並在 Console 印出建議的 color_ranges 設定

使用方式：
  python vision_tester.py
  python vision_tester.py --profile "小圖-來回衝刺"
  python vision_tester.py --window "遊戲視窗標題的一部分"
  python vision_tester.py --templates templates

設定 color_ranges 步驟：
  1. 執行 vision_tester.py，切換至遊戲視窗
  2. 用滑鼠左鍵點擊怪物（或物品）顏色區域
  3. Console 會印出 HSV 值與建議的 color_ranges 設定
  4. 將設定複製到 profiles.json 的 vision.color_ranges 中
  5. 按 R 重新載入（或重啟 tester）
  6. 按 T 切換到「僅顏色」模式，按 M 開啟遮罩，驗證偵測效果
"""

import sys
import os
import time
import json
import math
import argparse

# 確保能匯入 auto_farm 套件
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

try:
    import cv2
    import numpy as np
except ImportError:
    print("[錯誤] 需要安裝 OpenCV: pip install opencv-python numpy")
    sys.exit(1)

try:
    from auto_farm.vision.capture import GameCapture
    from auto_farm.vision.detector import TemplateDetector, ColorDetector, Detection
except ImportError as e:
    print(f"[錯誤] 無法匯入 auto_farm 模組: {e}")
    sys.exit(1)


# ── 偵測模式 ──────────────────────────────────────────────────────────────────

MODE_BOTH     = 0   # 模板 + 顏色
MODE_TEMPLATE = 1   # 僅模板
MODE_COLOR    = 2   # 僅顏色

MODE_NAMES = {
    MODE_BOTH:     "兩者 (T+C)",
    MODE_TEMPLATE: "僅模板 (T)",
    MODE_COLOR:    "僅顏色 (C)",
}


# ── 顏色常數（BGR 格式） ──────────────────────────────────────────────────────

COL = {
    # 模板偵測框（實線）
    'monsters': (50,  50,  220),   # 紅
    'items':    (0,  200, 255),    # 橘黃
    'player':   (220, 80,   0),    # 藍
    # 顏色偵測框（虛線，比模板框亮）
    'c_monsters': (100, 100, 255),
    'c_items':    (50,  255, 220),
    'c_player':   (255, 140,  50),
    # 距離連線
    'line_ok':  (0,  200,  80),    # 綠（距離夠近）
    'line_far': (0,   80, 220),    # 紅（距離太遠）
}

# 顏色遮罩疊層色（BGR）
MASK_COL = {
    'monsters': (80,  80,  255),
    'items':    (50,  230, 255),
    'player':   (255, 120,  50),
}

WIN_NAME = "AutoFarm Vision Tester  |  Q=結束  T=模式  M=遮罩  左鍵=取色"
FONT = cv2.FONT_HERSHEY_SIMPLEX


# ── 畫框工具 ──────────────────────────────────────────────────────────────────

def put_text_with_bg(img, text: str, pos, scale=0.45, thick=1,
                     txt_col=(240, 240, 240), bg_col=(0, 0, 0)):
    """畫有背景的文字，提高可讀性。"""
    (tw, th), baseline = cv2.getTextSize(text, FONT, scale, thick)
    x, y = pos
    cv2.rectangle(img, (x - 2, y - th - 3), (x + tw + 3, y + baseline + 1), bg_col, -1)
    cv2.putText(img, text, (x, y), FONT, scale, txt_col, thick, cv2.LINE_AA)


def draw_detection_box(img, det: Detection, color: tuple, dashed: bool = False,
                       src_tag: str = "T"):
    """畫偵測框 + 中心點 + 標籤。

    Args:
        dashed: True = 虛線框（顏色偵測），False = 實線框（模板偵測）
        src_tag: 顯示在標籤的來源標記（"T"=模板, "C"=顏色）
    """
    x, y, w, h = det.x, det.y, det.w, det.h

    if dashed:
        # 虛線框
        def _dashed_line(p1, p2):
            dist = int(math.hypot(p2[0] - p1[0], p2[1] - p1[1]))
            if dist == 0:
                return
            for i in range(0, dist, 8):
                if (i // 8) % 2 == 0:
                    t0 = i / dist
                    t1 = min((i + 5) / dist, 1.0)
                    a = (int(p1[0] + t0 * (p2[0] - p1[0])),
                         int(p1[1] + t0 * (p2[1] - p1[1])))
                    b = (int(p1[0] + t1 * (p2[0] - p1[0])),
                         int(p1[1] + t1 * (p2[1] - p1[1])))
                    cv2.line(img, a, b, color, 2)

        _dashed_line((x, y),     (x + w, y))
        _dashed_line((x + w, y), (x + w, y + h))
        _dashed_line((x + w, y + h), (x, y + h))
        _dashed_line((x, y + h), (x, y))
    else:
        # 實線框 + 角落強調
        cv2.rectangle(img, (x, y), (x + w, y + h), color, 2)
        ln = max(8, min(w, h) // 4)
        for dx, dy in [(0, 0), (w, 0), (0, h), (w, h)]:
            sx, sy = x + dx, y + dy
            cv2.line(img, (sx, sy), (x + (ln if dx == 0 else -ln), sy), color, 3)
            cv2.line(img, (sx, sy), (sx, y + (ln if dy == 0 else -ln)), color, 3)

    # 中心點
    cv2.circle(img, (det.cx, det.cy), 4, color, -1)

    # 標籤（src_tag + 信心度）
    label = f"{src_tag} {det.confidence:.2f}"
    put_text_with_bg(img, label, (x + 2, y - 4),
                     scale=0.42, txt_col=(255, 255, 255), bg_col=color)


def draw_player_item_distance(img, player: Detection, item: Detection,
                               interact_dist: int) -> int:
    """畫 player↔item 距離連線，回傳像素邊緣距離。"""
    dx = player.cx - item.cx
    dy = player.cy - item.cy
    center_dist = int(math.hypot(dx, dy))

    # 邊緣距離（更符合遊戲互動判斷）
    gap_x = max(0, max(item.x, player.x) - min(item.x + item.w, player.x + player.w))
    gap_y = max(0, max(item.y, player.y) - min(item.y + item.h, player.y + player.h))
    edge_dist = int(math.hypot(gap_x, gap_y))

    is_close = edge_dist <= interact_dist
    line_col = COL['line_ok'] if is_close else COL['line_far']

    # 虛線連線
    steps = max(1, center_dist // 10)
    for i in range(steps + 1):
        t = i / max(steps, 1)
        px = int(player.cx + (item.cx - player.cx) * t)
        py = int(player.cy + (item.cy - player.cy) * t)
        if i % 2 == 0:
            cv2.circle(img, (px, py), 2, line_col, -1)

    mx = (player.cx + item.cx) // 2
    my = (player.cy + item.cy) // 2
    status = "CLOSE!" if is_close else f"edge:{edge_dist}px"
    put_text_with_bg(img, status, (mx + 4, my),
                     scale=0.6, thick=2, txt_col=line_col, bg_col=(0, 0, 0))
    put_text_with_bg(img, f"center:{center_dist}px", (mx + 4, my + 16),
                     scale=0.42, txt_col=(180, 180, 180), bg_col=(0, 0, 0))

    return edge_dist


# ── 顏色遮罩疊層 ──────────────────────────────────────────────────────────────

def apply_color_mask_overlay(display: np.ndarray, bgr: np.ndarray,
                              color_detector: ColorDetector):
    """將顏色偵測遮罩半透明疊加在顯示畫面上。"""
    if not color_detector or not color_detector.has_any:
        return

    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    H, W = display.shape[:2]
    overlay = display.copy()

    for cat, col in MASK_COL.items():
        if not color_detector.has_category(cat):
            continue
        mask = color_detector.get_mask(hsv, cat)
        if mask is None:
            continue
        colored = np.zeros((H, W, 3), dtype=np.uint8)
        colored[mask > 0] = col
        cv2.add(overlay, colored, overlay)

    cv2.addWeighted(overlay, 0.35, display, 0.65, 0, display)


# ── 資訊面板 ──────────────────────────────────────────────────────────────────

def draw_info_panel(img, info: dict):
    """左上角半透明資訊面板。"""
    mode_name = MODE_NAMES.get(info.get('mode', 0), '?')
    mask_str  = "ON" if info.get('show_mask') else "OFF"

    lines = [
        f"FPS:      {info.get('fps', 0):.1f}",
        f"Mode:     {mode_name}",
        f"Mask:     {mask_str}  (M=切換)",
        f"Monsters: {info.get('n_monsters', 0)}"
        f"  T:{info.get('nt_monsters', 0)}  C:{info.get('nc_monsters', 0)}",
        f"Items:    {info.get('n_items', 0)}"
        f"  T:{info.get('nt_items', 0)}  C:{info.get('nc_items', 0)}",
        f"Player:   {'YES' if info.get('has_player') else 'NO'}",
    ]

    if info.get('edge_dist') is not None:
        ed  = info['edge_dist']
        id_ = info.get('interact_dist', 100)
        flag = " <OK>" if ed <= id_ else " <FAR>"
        lines.append(f"EdgeDist: {ed}px{flag}")

    # 最近取色結果（3 秒內顯示）
    if info.get('click_info'):
        lines.append("")
        lines.append(f"[取色]")
        lines.append(f" {info['click_info']}")

    lines += ["", "T=模式  M=遮罩  S=儲存  R=重載  C=截圖"]

    x0, y0   = 8, 8
    pad      = 4
    line_h   = 18
    panel_w  = 240
    panel_h  = len(lines) * line_h + pad * 2

    overlay = img.copy()
    cv2.rectangle(overlay, (x0, y0), (x0 + panel_w, y0 + panel_h), (20, 20, 20), -1)
    cv2.addWeighted(overlay, 0.65, img, 0.35, 0, img)

    for i, line in enumerate(lines):
        y = y0 + pad + (i + 1) * line_h
        cv2.putText(img, line, (x0 + pad, y),
                    FONT, 0.44, (220, 220, 220), 1, cv2.LINE_AA)


def draw_threshold_bar(img, thresholds: dict, interact_dist: int, show_mask: bool):
    """底部門檻值列。"""
    H, W = img.shape[:2]
    mask_str = "Mask:ON " if show_mask else "Mask:OFF"
    text = (f"M:{thresholds['monsters']:.2f}  "
            f"I:{thresholds['items']:.2f}  "
            f"P:{thresholds['player']:.2f}  "
            f"dist:{interact_dist}px  {mask_str}")
    (tw, th), _ = cv2.getTextSize(text, FONT, 0.48, 1)
    x = W - tw - 10
    y = H - 8
    cv2.rectangle(img, (x - 4, y - th - 6), (W, H), (20, 20, 20), -1)
    cv2.putText(img, text, (x, y), FONT, 0.48, (180, 180, 180), 1, cv2.LINE_AA)


# ── 儲存門檻值 ────────────────────────────────────────────────────────────────

def save_thresholds(profiles: dict, thresholds: dict, interact_dist: int):
    """把目前調整好的門檻值寫回 profiles.json。"""
    updated = 0
    for name, cfg in profiles.items():
        if "vision" in cfg:
            cfg["vision"]["monster_threshold"] = round(thresholds['monsters'], 3)
            cfg["vision"]["item_threshold"]    = round(thresholds['items'],    3)
            cfg["vision"]["player_threshold"]  = round(thresholds['player'],   3)
            updated += 1
    if updated:
        profiles_path = os.path.join(BASE_DIR, "profiles.json")
        with open(profiles_path, "w", encoding="utf-8") as f:
            json.dump(profiles, f, indent=2, ensure_ascii=False)
        print(f"[儲存] 門檻值已寫入 profiles.json ({updated} 個 profile)")
        print(f"       monsters={thresholds['monsters']:.3f}  "
              f"items={thresholds['items']:.3f}  "
              f"player={thresholds['player']:.3f}")
    else:
        print("[儲存] profiles.json 中沒有 vision 區塊，未儲存。")


# ── 主程式 ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="AutoFarm Vision 測試工具 v2 — 即時偵測框 + HSV 取色器"
    )
    parser.add_argument("--profile",   default=None, help="使用的 Profile 名稱")
    parser.add_argument("--window",    default=None, help="遊戲視窗標題（部分符合）")
    parser.add_argument("--templates", default="templates", help="模板目錄路徑")
    parser.add_argument("--dist",      type=int, default=None,
                        help="互動距離門檻（像素，預設 100）")
    args = parser.parse_args()

    os.chdir(BASE_DIR)

    # ── 讀取 profiles.json ──
    profiles = {}
    vision_cfg = {}
    profiles_path = os.path.join(BASE_DIR, "profiles.json")

    if os.path.exists(profiles_path):
        with open(profiles_path, "r", encoding="utf-8") as f:
            profiles = json.load(f)
        print(f"[設定] 已載入 profiles.json ({len(profiles)} 個 profile)")

    if args.profile and args.profile in profiles:
        vision_cfg = profiles[args.profile].get("vision", {})
        print(f"[設定] 使用 Profile: {args.profile}")
    elif profiles:
        for name, cfg in profiles.items():
            if cfg.get("vision"):
                vision_cfg = cfg["vision"]
                print(f"[設定] 自動選擇 Profile: {name}")
                break

    window_title  = args.window    or vision_cfg.get("game_window_title", "")
    templates_dir = args.templates or vision_cfg.get("templates_dir", "templates")
    templates_dir = os.path.join(BASE_DIR, templates_dir)
    interact_dist = args.dist or 100

    init_thresh = {
        'monsters': int(vision_cfg.get("monster_threshold", 0.75) * 100),
        'items':    int(vision_cfg.get("item_threshold",    0.80) * 100),
        'player':   int(vision_cfg.get("player_threshold",  0.80) * 100),
    }

    print(f"[設定] 視窗標題 : '{window_title}' (空字串 = 前景視窗)")
    print(f"[設定] 模板目錄 : {templates_dir}")
    print(f"[設定] 互動距離 : {interact_dist}px")
    print()

    # ── 初始化擷取器 & 偵測器 ──
    capture  = GameCapture(window_title)
    detector = TemplateDetector(templates_dir, threshold=0.75)

    if not detector.has_templates:
        print("[警告] 沒有找到任何模板！")
        print(f"       請把裁切好的 PNG 放到：")
        print(f"         {templates_dir}/monsters/  （怪物）")
        print(f"         {templates_dir}/items/     （互動物品）")
        print(f"         {templates_dir}/player/    （玩家角色）")
        print("       或執行 python crop_template.py 來製作模板。")
        print("       程式仍然啟動，模板偵測結果會是空的。")
    else:
        print(f"[模板偵測器] 類別: {detector.categories}")

    # ── 初始化顏色偵測器 ──
    color_ranges_cfg = vision_cfg.get("color_ranges", {})
    color_detector: ColorDetector | None = None
    if color_ranges_cfg:
        cd = ColorDetector(color_ranges_cfg)
        if cd.has_any:
            color_detector = cd
            print(f"[顏色偵測器] 類別: {cd.categories}")
        else:
            print("[顏色偵測器] color_ranges 設定了但沒有非空的範圍")
    else:
        print("[顏色偵測器] 未設定 color_ranges（在 profiles.json 的 vision 區塊內設定）")
        print("             用滑鼠左鍵點擊怪物，Console 會印出建議的設定值")
    print()

    # ── OpenCV 視窗 + Trackbars ──
    cv2.namedWindow(WIN_NAME, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN_NAME, 1100, 680)

    cv2.createTrackbar("Monster  ", WIN_NAME, init_thresh['monsters'], 100, lambda _: None)
    cv2.createTrackbar("Item     ", WIN_NAME, init_thresh['items'],    100, lambda _: None)
    cv2.createTrackbar("Player   ", WIN_NAME, init_thresh['player'],   100, lambda _: None)
    cv2.createTrackbar("Interact dist", WIN_NAME, interact_dist,       400, lambda _: None)

    # ── 共用狀態（供 mouse callback 存取） ──
    detection_mode = [MODE_BOTH]
    show_mask      = [False]
    bgr_frame      = [None]          # 目前畫面，供 callback 讀取
    last_click     = {'info': '', 'time': 0.0, 'pos': None}

    def mouse_callback(event, x, y, flags, param):
        """滑鼠左鍵取色：印出 HSV 值 + 建議的 color_ranges 設定。"""
        if event != cv2.EVENT_LBUTTONDOWN:
            return
        frame = bgr_frame[0]
        if frame is None:
            return
        h_img, w_img = frame.shape[:2]
        if not (0 <= y < h_img and 0 <= x < w_img):
            return

        px_bgr = frame[y, x]
        px_hsv = cv2.cvtColor(
            np.array([[px_bgr]], dtype=np.uint8), cv2.COLOR_BGR2HSV
        )[0, 0]

        h, s, v = int(px_hsv[0]), int(px_hsv[1]), int(px_hsv[2])
        mh, ms, mv = 10, 40, 40  # 建議範圍寬度

        print(f"\n[HSV取色] 座標: ({x}, {y})")
        print(f"  BGR: ({int(px_bgr[0])}, {int(px_bgr[1])}, {int(px_bgr[2])})")
        print(f"  HSV: H={h}  S={s}  V={v}")
        print(f"  建議顏色範圍（複製到 profiles.json 的 vision.color_ranges）：")
        h_lo = max(0, h - mh)
        h_hi = min(179, h + mh)
        s_lo = max(0, s - ms)
        s_hi = min(255, s + ms)
        v_lo = max(0, v - mv)
        v_hi = min(255, v + mv)
        print(f'  {{"h": [{h_lo}, {h_hi}], '
              f'"s": [{s_lo}, {s_hi}], '
              f'"v": [{v_lo}, {v_hi}], '
              f'"min_area": 100}}')
        if h < mh or h > 179 - mh:
            print(f"  [提示] H={h} 接近紅色邊界，若偵測紅色可考慮跨越 179→0：")
            print(f'  {{"h": [{179 - mh}, {mh}], '
                  f'"s": [{s_lo}, {s_hi}], '
                  f'"v": [{v_lo}, {v_hi}], '
                  f'"min_area": 100}} (h[0]>h[1] 代表跨越 179→0)')

        last_click['info'] = f"({x},{y}) H:{h} S:{s} V:{v}"
        last_click['pos']  = (x, y)
        last_click['time'] = time.monotonic()

    cv2.setMouseCallback(WIN_NAME, mouse_callback)

    print("=" * 60)
    print(" Vision Tester v2 已啟動")
    print("   Q / ESC    = 結束")
    print("   T          = 切換偵測模式（兩者 / 僅模板 / 僅顏色）")
    print("   M          = 開關顏色遮罩疊層")
    print("   S          = 儲存門檻值到 profiles.json")
    print("   R          = 重新載入模板")
    print("   C          = 截圖存檔")
    print("   滑鼠左鍵    = 取得像素 HSV 值（印到此 Console）")
    print("=" * 60)
    print()

    fps = 0.0
    last_t = time.monotonic()
    window_region = None
    region_t = 0.0

    while True:
        now = time.monotonic()

        # 每 3 秒刷新視窗位置
        if now - region_t > 3.0:
            window_region = capture.get_window_rect()
            region_t = now

        # 讀取 Trackbar 值
        thresholds = {
            'monsters': cv2.getTrackbarPos("Monster  ", WIN_NAME) / 100.0,
            'items':    cv2.getTrackbarPos("Item     ", WIN_NAME) / 100.0,
            'player':   cv2.getTrackbarPos("Player   ", WIN_NAME) / 100.0,
        }
        interact_dist = max(1, cv2.getTrackbarPos("Interact dist", WIN_NAME))

        # 擷取彩色畫面（全程用彩色，省去一次轉換）
        bgr = capture.capture_color(window_region)
        bgr_frame[0] = bgr

        # 取色提示（3 秒後自動消失）
        click_info = last_click['info'] if (now - last_click['time'] < 3.0) else ''

        if bgr is None:
            # 找不到遊戲視窗
            blank = np.zeros((480, 720, 3), dtype=np.uint8)
            msg = f"找不到視窗 '{window_title}' 或無前景視窗"
            put_text_with_bg(blank, msg, (40, 240), scale=0.8, thick=2,
                             txt_col=(0, 80, 255))
            put_text_with_bg(blank,
                             "請在 profiles.json 設定 game_window_title，或切換至遊戲視窗",
                             (40, 290), scale=0.55, txt_col=(180, 180, 180))
            cv2.imshow(WIN_NAME, blank)
        else:
            gray    = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            display = bgr.copy()
            mode    = detection_mode[0]

            # ── 模板偵測 ──
            tpl_monsters: list = []
            tpl_items:    list = []
            tpl_player         = None
            if mode in (MODE_BOTH, MODE_TEMPLATE):
                tpl_monsters = (detector.detect_category(gray, 'monsters',
                                                         thresholds['monsters'])
                                if detector.has_category('monsters') else [])
                tpl_items    = (detector.detect_category(gray, 'items',
                                                         thresholds['items'])
                                if detector.has_category('items') else [])
                tpl_player   = (detector.detect_best(gray, 'player',
                                                     thresholds['player'])
                                if detector.has_category('player') else None)

            # ── 顏色偵測 ──
            col_monsters: list = []
            col_items:    list = []
            col_player         = None
            if mode in (MODE_BOTH, MODE_COLOR) and color_detector:
                col_monsters = color_detector.detect_category(bgr, 'monsters')
                col_items    = color_detector.detect_category(bgr, 'items')
                cp_list      = color_detector.detect_category(bgr, 'player')
                col_player   = max(cp_list, key=lambda d: d.confidence) if cp_list else None

            # ── 顏色遮罩疊層（需在畫框之前） ──
            if show_mask[0] and color_detector:
                apply_color_mask_overlay(display, bgr, color_detector)

            # ── 畫模板偵測框（實線，T 標記） ──
            for det in tpl_monsters:
                draw_detection_box(display, det, COL['monsters'], dashed=False, src_tag="T")
            for det in tpl_items:
                draw_detection_box(display, det, COL['items'], dashed=False, src_tag="T")
            if tpl_player:
                draw_detection_box(display, tpl_player, COL['player'], dashed=False, src_tag="T")

            # ── 畫顏色偵測框（虛線，C 標記） ──
            for det in col_monsters:
                draw_detection_box(display, det, COL['c_monsters'], dashed=True, src_tag="C")
            for det in col_items:
                draw_detection_box(display, det, COL['c_items'], dashed=True, src_tag="C")
            if col_player:
                draw_detection_box(display, col_player, COL['c_player'], dashed=True, src_tag="C")

            # ── 取色點標記（黃十字，持續 3 秒） ──
            if last_click['pos'] and click_info:
                cx_, cy_ = last_click['pos']
                cv2.circle(display, (cx_, cy_), 8, (0, 255, 255), 2)
                cv2.drawMarker(display, (cx_, cy_), (0, 255, 255),
                               cv2.MARKER_CROSS, 16, 2)

            # ── Player ↔ Nearest Item 距離 ──
            player    = tpl_player or col_player
            all_items = tpl_items + col_items
            edge_dist = None
            if player and all_items:
                nearest = min(all_items,
                              key=lambda d: math.hypot(d.cx - player.cx,
                                                       d.cy - player.cy))
                edge_dist = draw_player_item_distance(display, player, nearest, interact_dist)

            # ── 圖例（右上角） ──
            H_img, W_img = display.shape[:2]
            legend = [
                ("monsters (T)", COL['monsters']),
                ("items    (T)", COL['items']),
                ("player   (T)", COL['player']),
                ("monsters (C)", COL['c_monsters']),
                ("items    (C)", COL['c_items']),
            ]
            for i, (cat, col) in enumerate(legend):
                lx = W_img - 170
                ly = 24 + i * 22
                cv2.rectangle(display, (lx, ly - 12), (lx + 16, ly + 2), col, -1)
                put_text_with_bg(display, cat, (lx + 22, ly),
                                 scale=0.44, txt_col=col, bg_col=(20, 20, 20))

            # ── 資訊面板 ──
            draw_info_panel(display, {
                'fps':          fps,
                'mode':         mode,
                'show_mask':    show_mask[0],
                'n_monsters':   len(tpl_monsters) + len(col_monsters),
                'n_items':      len(tpl_items) + len(col_items),
                'nt_monsters':  len(tpl_monsters),
                'nc_monsters':  len(col_monsters),
                'nt_items':     len(tpl_items),
                'nc_items':     len(col_items),
                'has_player':   player is not None,
                'edge_dist':    edge_dist,
                'interact_dist': interact_dist,
                'click_info':   click_info,
            })

            draw_threshold_bar(display, thresholds, interact_dist, show_mask[0])
            cv2.imshow(WIN_NAME, display)

        # FPS 計算
        elapsed = time.monotonic() - last_t
        fps = 0.9 * fps + 0.1 * (1.0 / elapsed if elapsed > 0 else fps)
        last_t = time.monotonic()

        # ── 按鍵處理 ──
        key = cv2.waitKey(30) & 0xFF

        if key in (ord('q'), 27):       # Q / ESC — 結束
            break

        elif key == ord('t'):           # T — 切換偵測模式
            detection_mode[0] = (detection_mode[0] + 1) % 3
            print(f"[模式] 切換為: {MODE_NAMES[detection_mode[0]]}")

        elif key == ord('m'):           # M — 開關遮罩疊層
            show_mask[0] = not show_mask[0]
            status = "開啟" if show_mask[0] else "關閉"
            if show_mask[0] and not color_detector:
                print("[遮罩] 未設定 color_ranges，無法顯示顏色遮罩")
                show_mask[0] = False
            else:
                print(f"[遮罩] {status} 顏色遮罩疊層")

        elif key == ord('s'):           # S — 儲存門檻值
            save_thresholds(profiles, thresholds, interact_dist)

        elif key == ord('r'):           # R — 重載模板 & 顏色偵測器
            print("[重載] 重新載入模板...")
            detector = TemplateDetector(templates_dir, threshold=0.75)
            if detector.has_templates:
                print(f"[重載] 完成，類別: {detector.categories}")
            else:
                print("[重載] 警告：找不到模板")

            # 重新讀取 profiles.json 以更新 color_ranges
            if os.path.exists(profiles_path):
                with open(profiles_path, "r", encoding="utf-8") as f:
                    profiles = json.load(f)
                for name, cfg in profiles.items():
                    if cfg.get("vision"):
                        vision_cfg = cfg["vision"]
                        break
            cr_cfg = vision_cfg.get("color_ranges", {})
            if cr_cfg:
                cd = ColorDetector(cr_cfg)
                color_detector = cd if cd.has_any else None
                if color_detector:
                    print(f"[重載] 顏色偵測器更新，類別: {color_detector.categories}")

        elif key == ord('c'):           # C — 截圖
            if bgr is not None:
                fname = f"screenshot_{int(time.time())}.png"
                fpath = os.path.join(BASE_DIR, fname)
                cv2.imwrite(fpath, bgr)
                print(f"[截圖] 已儲存: {fname}")
                print(f"       用 crop_template.py 裁切模板：")
                print(f"       python crop_template.py {fname} monsters")

    cv2.destroyAllWindows()
    capture.close()
    print("Vision Tester 已結束。")


if __name__ == "__main__":
    main()
