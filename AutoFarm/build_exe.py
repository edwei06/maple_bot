."""
AutoFarm 打包腳本。

執行方式（在 AutoFarm/ 目錄下）：
    python build_exe.py

產出：dist/AutoFarm.exe（含 UAC 管理員提示）
記得將以下檔案放在 AutoFarm.exe 旁邊一起發佈：
  - profiles.json
  - templates/  （若啟用視覺系統）
"""

import subprocess
import sys
import os

os.chdir(os.path.dirname(os.path.abspath(__file__)))

cmd = [
    sys.executable, "-m", "PyInstaller",
    "--onefile",                      # 單一 exe
    "--noconsole",                    # 不顯示 console 視窗（純 GUI）
    "--uac-admin",                    # 嵌入 UAC 清單，啟動時自動要求管理員
    "--name", "AutoFarm",             # 輸出檔名
    "--clean",                        # 清除舊的快取

    # 視覺系統相依套件（PyInstaller 有時抓不到的隱含 import）
    "--hidden-import", "cv2",
    "--hidden-import", "numpy",
    "--hidden-import", "mss",
    "--hidden-import", "mss.windows",

    "auto_farm_gui.py",               # 進入點
]

print("正在打包 AutoFarm.exe ...")
print("指令：", " ".join(cmd))
result = subprocess.run(cmd)

if result.returncode == 0:
    print()
    print("=" * 50)
    print("  打包成功！")
    print("  exe 位置：dist/AutoFarm.exe")
    print()
    print("  發佈時請將以下檔案放在同一目錄：")
    print("    AutoFarm.exe")
    print("    profiles.json  (使用者可自行編輯)")
    print("    templates/     (視覺系統模板，若有啟用)")
    print("      monsters/    (怪物截圖)")
    print("      items/       (互動物品截圖)")
    print("=" * 50)
else:
    print(f"\n打包失敗（return code {result.returncode}）。")
    sys.exit(result.returncode)
