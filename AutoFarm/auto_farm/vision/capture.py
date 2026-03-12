"""螢幕擷取模組 — 使用 mss 高效擷取遊戲視窗畫面。

支援：
- 依視窗標題定位遊戲視窗
- DPI 感知，避免 Windows 縮放導致座標錯位
- 回傳灰階或彩色 numpy 陣列供偵測器使用
"""

import ctypes
from ctypes import wintypes
from typing import Optional, Dict

import numpy as np

# 視覺相依套件（可選安裝）
try:
    import mss
    import cv2
    HAS_VISION_DEPS = True
except ImportError:
    HAS_VISION_DEPS = False

user32 = ctypes.windll.user32


# ── DPI 感知 ──────────────────────────────────

def set_dpi_awareness():
    """設定行程 DPI 感知，避免 Windows 縮放導致截圖座標錯位。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor v2
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ── 視窗定位 ──────────────────────────────────

def _enum_visible_windows():
    """列舉所有可見視窗的 HWND。"""
    hwnds = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            hwnds.append(hwnd)
        return True

    user32.EnumWindows(callback, 0)
    return hwnds


def _get_window_text(hwnd) -> str:
    length = user32.GetWindowTextLengthW(hwnd) + 1
    buf = ctypes.create_unicode_buffer(length)
    user32.GetWindowTextW(hwnd, buf, length)
    return buf.value


def _get_client_rect(hwnd) -> Optional[Dict[str, int]]:
    """取得視窗 Client 區域在螢幕上的絕對座標。"""
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    pt = wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    return {
        "left": pt.x,
        "top": pt.y,
        "width": rect.right - rect.left,
        "height": rect.bottom - rect.top,
    }


# ── GameCapture 主類別 ────────────────────────

class GameCapture:
    """遊戲視窗擷取器。

    Args:
        window_title: 遊戲視窗標題的子字串（不區分大小寫）。
                      留空則使用目前前景視窗。
    """

    def __init__(self, window_title: str = ""):
        self._window_title = window_title.lower().strip()
        self._sct = None
        self._dpi_set = False
        self._cached_hwnd = None

    def _ensure_init(self):
        if not HAS_VISION_DEPS:
            raise RuntimeError(
                "視覺模組需要額外套件: pip install mss opencv-python numpy"
            )
        if not self._dpi_set:
            set_dpi_awareness()
            self._dpi_set = True
        if self._sct is None:
            self._sct = mss.mss()

    def find_game_window(self) -> Optional[int]:
        """找到遊戲視窗的 HWND。未指定標題時回傳前景視窗。"""
        if not self._window_title:
            return user32.GetForegroundWindow()

        for hwnd in _enum_visible_windows():
            title = _get_window_text(hwnd).lower()
            if self._window_title in title and title.strip():
                self._cached_hwnd = hwnd
                return hwnd
        return self._cached_hwnd  # 退回上次找到的

    def get_window_rect(self) -> Optional[Dict[str, int]]:
        """取得遊戲視窗的 Client 區域。"""
        hwnd = self.find_game_window()
        if not hwnd:
            return None
        return _get_client_rect(hwnd)

    def capture(self, region: Optional[Dict[str, int]] = None) -> Optional[np.ndarray]:
        """擷取遊戲畫面，回傳灰階 numpy 陣列 (H, W)。"""
        self._ensure_init()

        if region is None:
            region = self.get_window_rect()
        if region is None or region["width"] <= 0 or region["height"] <= 0:
            return None

        frame = np.array(self._sct.grab(region))
        gray = cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)
        return gray

    def capture_color(self, region: Optional[Dict[str, int]] = None) -> Optional[np.ndarray]:
        """擷取遊戲畫面，回傳彩色 BGR numpy 陣列 (H, W, 3)。"""
        self._ensure_init()

        if region is None:
            region = self.get_window_rect()
        if region is None or region["width"] <= 0 or region["height"] <= 0:
            return None

        frame = np.array(self._sct.grab(region))
        bgr = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        return bgr

    def close(self):
        """釋放資源。"""
        if self._sct:
            self._sct.close()
            self._sct = None
