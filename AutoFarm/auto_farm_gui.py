"""AutoFarm GUI 啟動器。

使用方式：
  Python 腳本：python auto_farm_gui.py
  打包後 exe ：直接雙擊 AutoFarm.exe

會自動檢查管理員權限並啟動 tkinter 控制面板。
profiles.json 需放在與此檔案（或 exe）相同的目錄下。
"""

import os
import sys

# ── 決定 base 目錄 ──────────────────────────────
# PyInstaller --onefile：sys.executable 是 exe 本身的路徑
# 一般 Python 腳本：__file__ 是此 .py 的路徑
if getattr(sys, 'frozen', False):
    _base_dir = os.path.dirname(sys.executable)
else:
    _base_dir = os.path.dirname(os.path.abspath(__file__))

# 確保 CWD 在 AutoFarm/（profiles.json 使用相對路徑）
os.chdir(_base_dir)
# ────────────────────────────────────────────────

from auto_farm.gui import launch

if __name__ == "__main__":
    launch()
