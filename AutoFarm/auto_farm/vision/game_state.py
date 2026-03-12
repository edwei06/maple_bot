"""遊戲狀態追蹤 — 整合螢幕擷取與偵測結果，提供高階遊戲感知。

VisionSystem 在背景執行緒持續掃描，策略模組可隨時透過
get_state() 取得最新的遊戲狀態快照（執行緒安全）。

使用方式：
    vision = VisionSystem(vision_config)
    vision.start()

    state = vision.get_state()
    if state.has_monsters:
        ...  # 繼續打怪
    if state.has_items:
        ...  # 撿物品

    vision.stop()
"""

import time
import threading
from typing import List, Optional, Dict
from dataclasses import dataclass, field

from .capture import GameCapture, HAS_VISION_DEPS
from .detector import TemplateDetector, ColorDetector, Detection

# cv2 在 HAS_VISION_DEPS=True 時保證可用（detector.py 已驗證）
if HAS_VISION_DEPS:
    try:
        import cv2 as _cv2
    except ImportError:
        _cv2 = None  # type: ignore
else:
    _cv2 = None  # type: ignore


@dataclass
class GameState:
    """單次掃描的遊戲狀態快照。"""
    timestamp: float = 0.0          # time.time()
    monsters: List[Detection] = field(default_factory=list)
    items: List[Detection] = field(default_factory=list)
    player: Optional[Detection] = None
    screen_width: int = 0
    screen_height: int = 0
    scan_ok: bool = False           # 本次掃描是否成功

    @property
    def has_monsters(self) -> bool:
        return len(self.monsters) > 0

    @property
    def has_items(self) -> bool:
        return len(self.items) > 0

    @property
    def monster_count(self) -> int:
        return len(self.monsters)

    @property
    def item_count(self) -> int:
        return len(self.items)

    def monsters_on_side(self, side: str) -> List[Detection]:
        """回傳特定側的怪物（以畫面中心為界）。

        Args:
            side: "left" 或 "right"
        """
        if not self.monsters or self.screen_width == 0:
            return []

        mid_x = self.screen_width // 2
        if side == "left":
            return [m for m in self.monsters if m.cx < mid_x]
        elif side == "right":
            return [m for m in self.monsters if m.cx >= mid_x]
        return self.monsters

    @property
    def monster_direction(self) -> str:
        """怪物主要分布方向：'left' / 'right' / 'both' / 'none'。"""
        if not self.monsters or self.screen_width == 0:
            return "none"

        left = self.monsters_on_side("left")
        right = self.monsters_on_side("right")

        if left and right:
            return "both"
        elif left:
            return "left"
        elif right:
            return "right"
        return "none"

    @property
    def nearest_item(self) -> Optional[Detection]:
        """距離畫面中心最近的物品。"""
        if not self.items or self.screen_width == 0:
            return None
        mid_x = self.screen_width // 2
        mid_y = self.screen_height // 2
        return min(
            self.items,
            key=lambda d: abs(d.cx - mid_x) + abs(d.cy - mid_y),
        )

    @property
    def age(self) -> float:
        """狀態的年齡（秒）。"""
        if self.timestamp <= 0:
            return float('inf')
        return time.time() - self.timestamp


class VisionSystem:
    """視覺系統 — 提供遊戲狀態的即時快照。

    在背景執行緒持續擷取並分析遊戲畫面。
    若視覺相依套件未安裝或模板不存在，會優雅降級（enabled=False）。

    Args:
        vision_config: profiles.json 中的 vision 區塊設定
    """

    def __init__(self, vision_config: dict):
        self._config = vision_config
        self._enabled = vision_config.get('enabled', False)

        self._color_detector: Optional[ColorDetector] = None

        if not HAS_VISION_DEPS:
            print("[Vision] 視覺相依套件未安裝 (mss / opencv-python / numpy)")
            self._enabled = False
            self._capture = None
            self._detector = None
        else:
            # 擷取器
            window_title = vision_config.get('game_window_title', '')
            self._capture = GameCapture(window_title)

            # 模板偵測器
            templates_dir = vision_config.get('templates_dir', 'templates')
            default_thresh = vision_config.get('default_threshold', 0.75)
            multi_scale = vision_config.get('multi_scale', False)
            self._detector = TemplateDetector(
                templates_dir,
                threshold=default_thresh,
                multi_scale=multi_scale,
            )

            # 顏色偵測器（可選，解決模板比對不耐怪物重疊的問題）
            color_ranges_cfg = vision_config.get('color_ranges', {})
            if color_ranges_cfg:
                cd = ColorDetector(color_ranges_cfg)
                if cd.has_any:
                    self._color_detector = cd
                    print(f"[Vision] 顏色偵測器已啟用，類別: {cd.categories}")

            # 有模板或有顏色範圍，才啟用視覺系統
            has_templates = self._detector.has_templates
            has_color = self._color_detector is not None
            if not has_templates and not has_color:
                print("[Vision] 無可用模板且未設定顏色範圍，視覺系統將不啟用")
                self._enabled = False
            elif not has_templates:
                print("[Vision] 無模板，僅使用顏色偵測")
            elif not has_color:
                print("[Vision] 無顏色範圍設定，僅使用模板偵測")

        # 各類別獨立門檻
        self._thresholds = {
            'monsters': vision_config.get('monster_threshold', 0.75),
            'items': vision_config.get('item_threshold', 0.80),
            'player': vision_config.get('player_threshold', 0.80),
        }

        # 掃描間隔
        self._scan_interval = vision_config.get('scan_interval', 0.8)

        # 狀態（執行緒安全）
        self._state = GameState()
        self._state_lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None

        # 視窗區域快取
        self._window_region: Optional[Dict[str, int]] = None
        self._region_refresh_interval = 5.0
        self._last_region_refresh = 0.0

        # 統計
        self._scan_count = 0
        self._total_monsters_found = 0
        self._total_items_found = 0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def stats(self) -> dict:
        return {
            'scan_count': self._scan_count,
            'total_monsters_found': self._total_monsters_found,
            'total_items_found': self._total_items_found,
        }

    # ── 啟動 / 停止 ──

    def start(self):
        """啟動背景掃描執行緒。"""
        if not self._enabled:
            print("[Vision] 視覺系統未啟用（缺少套件或模板）")
            return

        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(
            target=self._scan_loop,
            daemon=True,
            name="VisionScanner",
        )
        self._thread.start()
        print(f"[Vision] 背景掃描已啟動 (間隔 {self._scan_interval}s)")

    def stop(self):
        """停止背景掃描並釋放資源。"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self._capture:
            self._capture.close()
        stats = self.stats
        print(f"[Vision] 已停止 | 掃描 {stats['scan_count']} 次 | "
              f"怪物偵測 {stats['total_monsters_found']} | "
              f"物品偵測 {stats['total_items_found']}")

    # ── 狀態存取 ──

    def get_state(self) -> GameState:
        """取得最新的遊戲狀態快照（執行緒安全）。"""
        with self._state_lock:
            return self._state

    def scan_once(self) -> GameState:
        """手動執行一次掃描（同步呼叫，用於即時判斷）。"""
        if not self._enabled:
            return GameState()
        return self._do_scan()

    # ── 背景掃描迴圈 ──

    def _scan_loop(self):
        """背景掃描迴圈，以固定間隔擷取並分析畫面。"""
        while self._running:
            try:
                state = self._do_scan()
                with self._state_lock:
                    self._state = state
            except Exception as e:
                print(f"[Vision] 掃描錯誤: {e}")

            time.sleep(self._scan_interval)

    def _do_scan(self) -> GameState:
        """執行一次完整掃描（模板偵測 + 顏色偵測）。"""
        now = time.monotonic()

        # 定期刷新視窗位置
        if now - self._last_region_refresh > self._region_refresh_interval:
            self._window_region = self._capture.get_window_rect()
            self._last_region_refresh = now

        # 若有顏色偵測器，直接擷取彩色再轉灰階（避免兩次截圖開銷）
        bgr: Optional[object] = None
        if self._color_detector is not None and _cv2 is not None:
            bgr = self._capture.capture_color(self._window_region)
            if bgr is None:
                return GameState(timestamp=time.time())
            gray = _cv2.cvtColor(bgr, _cv2.COLOR_BGR2GRAY)
        else:
            gray = self._capture.capture(self._window_region)
            if gray is None:
                return GameState(timestamp=time.time())

        H, W = gray.shape[:2]
        state = GameState(
            timestamp=time.time(),
            screen_width=W,
            screen_height=H,
            scan_ok=True,
        )

        # ── 模板偵測 ──
        if self._detector.has_category('monsters'):
            state.monsters = self._detector.detect_category(
                gray, 'monsters',
                threshold=self._thresholds.get('monsters'),
            )

        if self._detector.has_category('items'):
            state.items = self._detector.detect_category(
                gray, 'items',
                threshold=self._thresholds.get('items'),
            )

        if self._detector.has_category('player'):
            state.player = self._detector.detect_best(
                gray, 'player',
                threshold=self._thresholds.get('player'),
            )

        # ── 顏色偵測（補充模板偵測，主要解決怪物重疊問題） ──
        if bgr is not None and self._color_detector is not None:
            if self._color_detector.has_category('monsters'):
                color_monsters = self._color_detector.detect_category(bgr, 'monsters')
                state.monsters.extend(color_monsters)

            if self._color_detector.has_category('items'):
                color_items = self._color_detector.detect_category(bgr, 'items')
                state.items.extend(color_items)

            if self._color_detector.has_category('player') and state.player is None:
                color_player = self._color_detector.detect_category(bgr, 'player')
                if color_player:
                    state.player = max(color_player, key=lambda d: d.confidence)

        self._total_monsters_found += len(state.monsters)
        self._total_items_found += len(state.items)
        self._scan_count += 1
        return state
