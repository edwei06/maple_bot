"""AutoFarm 視覺系統 — 螢幕擷取 + 模板比對 + HSV 顏色範圍偵測。

使用前需安裝額外套件：
    pip install mss opencv-python numpy

兩種偵測方式：
  TemplateDetector  — 像素模板比對，精確但不耐怪物重疊
  ColorDetector     — HSV 顏色範圍偵測，耐重疊，需在 profiles.json 設定顏色範圍

模板目錄結構（放在 AutoFarm/templates/ 下）：
    templates/
        monsters/          ← 怪物截圖（灰階或彩色 PNG）
            slime.png
        items/             ← 互動物品截圖
            drop_gold.png
        player/            ← 玩家角色截圖
            character.png

顏色範圍設定方式：
    執行 python vision_tester.py，用滑鼠左鍵點擊怪物，
    Console 會印出建議的 color_ranges 設定，複製到 profiles.json 即可。
"""

from .capture import GameCapture, HAS_VISION_DEPS
from .detector import TemplateDetector, ColorDetector, ColorRange, Detection
from .game_state import GameState, VisionSystem

__all__ = [
    "GameCapture",
    "TemplateDetector",
    "ColorDetector",
    "ColorRange",
    "Detection",
    "GameState",
    "VisionSystem",
    "HAS_VISION_DEPS",
]
