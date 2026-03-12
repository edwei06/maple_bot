"""模板裁切工具 — 從截圖中框選並儲存模板。

使用方式：
    python crop_template.py <截圖路徑> <類別>

範例：
    python crop_template.py screenshot.png monsters
    python crop_template.py game_screen.png items

操作：
    1. 圖片會顯示在視窗中
    2. 用滑鼠拖曳框選目標區域
    3. 按 Enter/Space 確認儲存
    4. 按 R 重新框選
    5. 按 ESC 結束
"""

import os
import sys

try:
    import cv2
    import numpy as np
except ImportError:
    print("需要安裝 opencv-python: pip install opencv-python numpy")
    sys.exit(1)


def crop_and_save(image_path: str, category: str):
    """開啟圖片讓使用者框選並儲存為模板。"""
    if not os.path.exists(image_path):
        print(f"找不到圖片: {image_path}")
        return

    img = cv2.imread(image_path)
    if img is None:
        print(f"無法讀取圖片: {image_path}")
        return

    # 確保模板目錄存在
    templates_dir = os.path.join("templates", category)
    os.makedirs(templates_dir, exist_ok=True)

    # 計算現有模板數量（用於命名）
    existing = [f for f in os.listdir(templates_dir)
                if f.lower().endswith(('.png', '.jpg', '.bmp'))]
    next_idx = len(existing) + 1

    print(f"\n{'=' * 50}")
    print(f"  模板裁切工具")
    print(f"  來源: {image_path}")
    print(f"  類別: {category}")
    print(f"  儲存至: {templates_dir}/")
    print(f"{'=' * 50}")
    print(f"  操作說明：")
    print(f"    滑鼠拖曳 → 框選目標")
    print(f"    Enter/Space → 儲存")
    print(f"    R → 重新框選")
    print(f"    ESC → 結束")
    print(f"{'=' * 50}\n")

    # 如果圖片太大，縮小顯示
    h, w = img.shape[:2]
    scale = 1.0
    max_dim = 1200
    if max(h, w) > max_dim:
        scale = max_dim / max(h, w)
        display_img = cv2.resize(img, None, fx=scale, fy=scale)
    else:
        display_img = img.copy()

    window_name = f"Crop Template - {category} (ESC to exit)"

    while True:
        # 使用 selectROI 讓使用者框選
        roi = cv2.selectROI(window_name, display_img, showCrosshair=True, fromCenter=False)
        x, y, w_roi, h_roi = roi

        if w_roi == 0 or h_roi == 0:
            print("未選擇區域，結束。")
            break

        # 還原到原始尺寸
        x_orig = int(x / scale)
        y_orig = int(y / scale)
        w_orig = int(w_roi / scale)
        h_orig = int(h_roi / scale)

        # 裁切
        cropped = img[y_orig:y_orig + h_orig, x_orig:x_orig + w_orig]

        # 預覽
        cv2.imshow("Preview", cropped)
        print(f"\n框選區域: ({x_orig}, {y_orig}) - {w_orig}x{h_orig}")
        print("按 Enter/Space 儲存, R 重選, ESC 結束")

        key = cv2.waitKey(0) & 0xFF

        if key == 27:  # ESC
            print("結束。")
            break
        elif key in (13, 32):  # Enter or Space
            filename = f"{category}_{next_idx:02d}.png"
            filepath = os.path.join(templates_dir, filename)
            cv2.imwrite(filepath, cropped)
            print(f"已儲存: {filepath} ({w_orig}x{h_orig})")
            next_idx += 1

            # 繼續框選下一個
            print("\n可繼續框選下一個目標，或按 ESC 結束。")
            cv2.destroyWindow("Preview")
        elif key in (ord('r'), ord('R')):
            print("重新框選...")
            cv2.destroyWindow("Preview")
            continue

    cv2.destroyAllWindows()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("使用方式: python crop_template.py <截圖路徑> <類別>")
        print("  類別: monsters, items")
        print()
        print("範例:")
        print("  python crop_template.py screenshot.png monsters")
        print("  python crop_template.py game_screen.png items")
        sys.exit(1)

    image_path = sys.argv[1]
    category = sys.argv[2]
    crop_and_save(image_path, category)
