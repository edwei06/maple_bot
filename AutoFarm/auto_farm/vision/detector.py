"""模板比對偵測器 — 偵測怪物、互動物品等遊戲元素。

使用 OpenCV TM_CCOEFF_NORMED 進行模板比對，
支援多模板、多類別、NMS 去重、多尺度比對。

模板目錄結構：
    templates/
        monsters/       ← 怪物圖片（裁切好的 sprite）
            slime.png
        items/          ← 互動物品圖片
            portal.png
"""

import os
from dataclasses import dataclass
from typing import List, Tuple, Optional, NamedTuple, Dict

import numpy as np

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False


class Detection(NamedTuple):
    """單次偵測結果。"""
    label: str          # 類別標籤（如 "monsters", "items"）
    x: int              # 左上角 x（相對於擷取區域）
    y: int              # 左上角 y
    w: int              # 偵測框寬度
    h: int              # 偵測框高度
    cx: int             # 中心 x
    cy: int             # 中心 y
    confidence: float   # 匹配分數 (0~1)


class TemplateDetector:
    """基於 OpenCV 模板比對的遊戲元素偵測器。

    模板從 templates_dir 的子目錄載入，子目錄名稱即為類別名稱。
    每張圖片會被讀取為灰階模板。

    Args:
        templates_dir: 模板根目錄路徑
        threshold: 預設匹配門檻 (0~1)
        multi_scale: 是否啟用多尺度比對（適應不同解析度）
        scales: 多尺度比對的縮放範圍
    """

    def __init__(
        self,
        templates_dir: str,
        threshold: float = 0.75,
        multi_scale: bool = False,
        scales: Optional[List[float]] = None,
    ):
        self._templates_dir = templates_dir
        self._threshold = threshold
        self._multi_scale = multi_scale
        self._scales = scales or [0.8, 0.9, 1.0, 1.1, 1.2]
        self._templates: dict = {}   # {category: [(name, gray_img), ...]}
        self._load_templates()

    def _load_templates(self):
        """從目錄載入所有模板圖片。"""
        if not HAS_CV2:
            return

        if not os.path.isdir(self._templates_dir):
            print(f"[Vision] 模板目錄不存在: {self._templates_dir}")
            return

        for category in sorted(os.listdir(self._templates_dir)):
            cat_path = os.path.join(self._templates_dir, category)
            if not os.path.isdir(cat_path):
                continue

            self._templates[category] = []
            for fname in sorted(os.listdir(cat_path)):
                if not fname.lower().endswith(('.png', '.jpg', '.bmp')):
                    continue
                fpath = os.path.join(cat_path, fname)
                img = cv2.imread(fpath, cv2.IMREAD_GRAYSCALE)
                if img is not None:
                    name = os.path.splitext(fname)[0]
                    self._templates[category].append((name, img))
                    print(f"  [Vision] 載入模板: {category}/{fname} "
                          f"({img.shape[1]}x{img.shape[0]})")
                else:
                    print(f"  [Vision] 無法讀取模板: {fpath}")

        total = sum(len(v) for v in self._templates.values())
        cats = len(self._templates)
        print(f"[Vision] 共載入 {total} 個模板，{cats} 個類別")

    @property
    def has_templates(self) -> bool:
        return any(len(v) > 0 for v in self._templates.values())

    @property
    def categories(self) -> list:
        return list(self._templates.keys())

    def has_category(self, category: str) -> bool:
        return category in self._templates and len(self._templates[category]) > 0

    # ── 核心偵測方法 ──

    def detect_all(
        self,
        gray: np.ndarray,
        categories: Optional[List[str]] = None,
        threshold: Optional[float] = None,
        nms_overlap: float = 0.3,
    ) -> List[Detection]:
        """在灰階畫面中偵測所有匹配的遊戲元素。

        Args:
            gray: 灰階螢幕截圖 (H, W) numpy 陣列
            categories: 要偵測的類別列表（None = 全部）
            threshold: 匹配門檻（None = 使用預設值）
            nms_overlap: NMS IoU 門檻

        Returns:
            List[Detection] 按信心度降序排列
        """
        if not HAS_CV2 or not self._templates:
            return []

        thresh = threshold if threshold is not None else self._threshold
        cats = categories or list(self._templates.keys())
        H, W = gray.shape[:2]

        all_detections: List[Detection] = []

        for cat in cats:
            if cat not in self._templates:
                continue

            for name, tpl in self._templates[cat]:
                if self._multi_scale:
                    dets = self._match_multi_scale(gray, tpl, cat, thresh, H, W)
                else:
                    dets = self._match_single_scale(gray, tpl, cat, thresh, H, W)
                all_detections.extend(dets)

        # NMS 去除重疊偵測
        if all_detections:
            all_detections = self._nms(all_detections, nms_overlap)

        all_detections.sort(key=lambda d: d.confidence, reverse=True)
        return all_detections

    def detect_category(
        self,
        gray: np.ndarray,
        category: str,
        threshold: Optional[float] = None,
    ) -> List[Detection]:
        """偵測特定類別的元素。"""
        return self.detect_all(gray, categories=[category], threshold=threshold)

    def detect_best(
        self,
        gray: np.ndarray,
        category: str,
        threshold: Optional[float] = None,
    ) -> Optional[Detection]:
        """偵測特定類別中信心度最高的元素。"""
        detections = self.detect_category(gray, category, threshold)
        return detections[0] if detections else None

    # ── 匹配實作 ──

    def _match_single_scale(
        self, gray: np.ndarray, tpl: np.ndarray, label: str,
        threshold: float, H: int, W: int,
    ) -> List[Detection]:
        """單一尺度模板比對。"""
        th, tw = tpl.shape[:2]
        if th > H or tw > W:
            return []

        result = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
        locations = np.where(result >= threshold)

        dets = []
        for y, x in zip(*locations):
            score = float(result[y, x])
            dets.append(Detection(
                label=label,
                x=int(x), y=int(y),
                w=tw, h=th,
                cx=int(x + tw // 2),
                cy=int(y + th // 2),
                confidence=score,
            ))
        return dets

    def _match_multi_scale(
        self, gray: np.ndarray, tpl: np.ndarray, label: str,
        threshold: float, H: int, W: int,
    ) -> List[Detection]:
        """多尺度模板比對 — 適應不同遊戲解析度。"""
        th0, tw0 = tpl.shape[:2]
        dets = []

        for scale in self._scales:
            tw = int(max(1, round(tw0 * scale)))
            th = int(max(1, round(th0 * scale)))
            if th >= H or tw >= W:
                continue

            if scale != 1.0:
                interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
                scaled_tpl = cv2.resize(tpl, (tw, th), interpolation=interp)
            else:
                scaled_tpl = tpl

            result = cv2.matchTemplate(gray, scaled_tpl, cv2.TM_CCOEFF_NORMED)
            locations = np.where(result >= threshold)

            for y, x in zip(*locations):
                score = float(result[y, x])
                dets.append(Detection(
                    label=label,
                    x=int(x), y=int(y),
                    w=tw, h=th,
                    cx=int(x + tw // 2),
                    cy=int(y + th // 2),
                    confidence=score,
                ))

        return dets

    # ── NMS ──

    @staticmethod
    def _nms(detections: List[Detection], overlap_thresh: float) -> List[Detection]:
        """Non-Maximum Suppression — 去除重疊的偵測框。"""
        if len(detections) <= 1:
            return detections

        boxes = np.array(
            [(d.x, d.y, d.x + d.w, d.y + d.h) for d in detections],
            dtype=np.float32,
        )
        scores = np.array([d.confidence for d in detections], dtype=np.float32)

        x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
        areas = (x2 - x1) * (y2 - y1)

        order = scores.argsort()[::-1]
        keep = []

        while order.size > 0:
            i = order[0]
            keep.append(int(i))

            if order.size == 1:
                break

            xx1 = np.maximum(x1[i], x1[order[1:]])
            yy1 = np.maximum(y1[i], y1[order[1:]])
            xx2 = np.minimum(x2[i], x2[order[1:]])
            yy2 = np.minimum(y2[i], y2[order[1:]])

            inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
            union = areas[i] + areas[order[1:]] - inter
            iou = inter / np.maximum(union, 1e-6)

            inds = np.where(iou <= overlap_thresh)[0]
            order = order[inds + 1]

        return [detections[i] for i in keep]


# ── 顏色範圍偵測（解決怪物重疊問題） ─────────────────────────────────────


@dataclass
class ColorRange:
    """HSV 顏色範圍設定。

    h, s, v 分別為 [min, max] 列表。
    Hue 使用 OpenCV 慣例 (0-179)。
    若 h[0] > h[1]，代表 hue 跨越 179→0（紅色系），會自動拆為兩個 inRange 範圍。

    Args:
        h: [min, max] Hue 範圍 (0-179)
        s: [min, max] Saturation 範圍 (0-255)
        v: [min, max] Value 範圍 (0-255)
        min_area: 最小 blob 面積（像素），低於此值忽略
        max_area: 最大 blob 面積（像素），高於此值忽略
    """
    h: List[int]
    s: List[int]
    v: List[int]
    min_area: int = 100
    max_area: int = 100000

    def to_cv2_ranges(self) -> List[Tuple[np.ndarray, np.ndarray]]:
        """轉換為 cv2.inRange 所需的 (lower, upper) 配對列表。

        若 h[0] > h[1]，拆成兩段（紅色系跨越 179→0 的情況）。
        """
        if not HAS_CV2:
            return []

        h_min, h_max = int(self.h[0]), int(self.h[1])
        s_min, s_max = int(self.s[0]), int(self.s[1])
        v_min, v_max = int(self.v[0]), int(self.v[1])

        if h_min <= h_max:
            # 一般情況
            return [(
                np.array([h_min, s_min, v_min], dtype=np.uint8),
                np.array([h_max, s_max, v_max], dtype=np.uint8),
            )]
        else:
            # 紅色系：h 跨越 179→0，拆為兩段
            return [
                (np.array([h_min,  s_min, v_min], dtype=np.uint8),
                 np.array([179,    s_max, v_max], dtype=np.uint8)),
                (np.array([0,      s_min, v_min], dtype=np.uint8),
                 np.array([h_max,  s_max, v_max], dtype=np.uint8)),
            ]


class ColorDetector:
    """基於 HSV 顏色範圍的遊戲元素偵測器。

    不依賴模板比對，透過偵測特定 HSV 顏色像素群來識別遊戲元素。
    即使怪物互相重疊，每個像素仍保有其顏色特徵，因此偵測不受重疊影響。

    與 TemplateDetector 配合使用：
      - 模板偵測：精確但不耐重疊，適合玩家、道具等不重疊元素
      - 顏色偵測：耐重疊但需設定顏色範圍，適合怪物群

    Args:
        color_ranges_config: profiles.json 中的 color_ranges 區塊，格式::

            {
              "monsters": [
                {"h": [20, 45], "s": [100, 255], "v": [150, 255], "min_area": 200},
                ...
              ],
              "items": [...]
            }

        以 vision_tester.py 的滑鼠左鍵取色功能，可快速找出合適的 HSV 範圍。
    """

    def __init__(self, color_ranges_config: dict):
        self._ranges: Dict[str, List[ColorRange]] = {}
        self._parse_config(color_ranges_config)

    def _parse_config(self, cfg: dict):
        """將設定字典解析為 ColorRange 物件。"""
        for category, range_list in cfg.items():
            if category.startswith('_'):
                continue  # 跳過 _comment 等說明欄位
            if not isinstance(range_list, list):
                continue

            parsed: List[ColorRange] = []
            for r in range_list:
                if not isinstance(r, dict):
                    continue
                try:
                    cr = ColorRange(
                        h=list(r.get('h', [0, 179])),
                        s=list(r.get('s', [0, 255])),
                        v=list(r.get('v', [0, 255])),
                        min_area=int(r.get('min_area', 100)),
                        max_area=int(r.get('max_area', 100000)),
                    )
                    parsed.append(cr)
                except Exception as e:
                    print(f"  [ColorDetector] 解析 '{category}' 顏色範圍失敗: {e}")

            if parsed:
                self._ranges[category] = parsed
                print(f"  [ColorDetector] 載入 '{category}': {len(parsed)} 個顏色範圍")

    @property
    def has_any(self) -> bool:
        """是否有任何已設定的顏色範圍。"""
        return bool(self._ranges)

    @property
    def categories(self) -> List[str]:
        return list(self._ranges.keys())

    def has_category(self, category: str) -> bool:
        return category in self._ranges and len(self._ranges[category]) > 0

    # ── 遮罩（供 vision_tester 視覺化） ──

    def get_mask(self, hsv: np.ndarray, category: str) -> Optional[np.ndarray]:
        """取得特定類別的 HSV 顏色遮罩（二值化，用於視覺化）。

        Args:
            hsv: 已轉換為 HSV 格式的影像 (H, W, 3)
            category: 類別名稱

        Returns:
            uint8 二值遮罩 (0/255)，或 None（若該類別無設定）
        """
        if not HAS_CV2 or category not in self._ranges:
            return None

        combined = np.zeros(hsv.shape[:2], dtype=np.uint8)
        for cr in self._ranges[category]:
            for lower, upper in cr.to_cv2_ranges():
                combined = cv2.bitwise_or(combined, cv2.inRange(hsv, lower, upper))

        # 形態學開運算：去除細小雜訊點
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        return cv2.morphologyEx(combined, cv2.MORPH_OPEN, kernel)

    # ── 偵測 ──

    def detect_category(
        self,
        bgr: np.ndarray,
        category: str,
    ) -> List[Detection]:
        """偵測特定類別的顏色 blob。

        流程：BGR→HSV → 顏色遮罩 → 形態學清理 → 連通元件分析 → Detection 列表。

        Args:
            bgr: BGR 格式的彩色截圖
            category: 類別名稱（需在 color_ranges_config 中設定）

        Returns:
            List[Detection]，按信心度降序排列
        """
        if not HAS_CV2 or category not in self._ranges:
            return []

        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        H, W = bgr.shape[:2]
        detections: List[Detection] = []

        for cr in self._ranges[category]:
            # 建立合併遮罩
            mask = np.zeros((H, W), dtype=np.uint8)
            for lower, upper in cr.to_cv2_ranges():
                mask = cv2.bitwise_or(mask, cv2.inRange(hsv, lower, upper))

            # 形態學開運算：去除細小雜訊點
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)

            # 連通元件分析
            num_labels, _, stats, centroids = cv2.connectedComponentsWithStats(
                mask, connectivity=8,
            )

            for i in range(1, num_labels):  # 0 是背景，跳過
                area = int(stats[i, cv2.CC_STAT_AREA])
                if area < cr.min_area or area > cr.max_area:
                    continue

                x  = int(stats[i, cv2.CC_STAT_LEFT])
                y  = int(stats[i, cv2.CC_STAT_TOP])
                w  = int(stats[i, cv2.CC_STAT_WIDTH])
                h  = int(stats[i, cv2.CC_STAT_HEIGHT])
                cx = int(centroids[i, 0])
                cy = int(centroids[i, 1])

                # 信心度：面積相對 min_area*5 的比例，上限 1.0
                confidence = min(1.0, area / max(cr.min_area * 5, 1))

                detections.append(Detection(
                    label=category,
                    x=x, y=y, w=w, h=h,
                    cx=cx, cy=cy,
                    confidence=confidence,
                ))

        detections.sort(key=lambda d: d.confidence, reverse=True)
        return detections

    def detect_all(
        self,
        bgr: np.ndarray,
        categories: Optional[List[str]] = None,
    ) -> List[Detection]:
        """偵測所有（或指定）類別的顏色元素。"""
        if not HAS_CV2:
            return []

        cats = categories or list(self._ranges.keys())
        all_dets: List[Detection] = []
        for cat in cats:
            all_dets.extend(self.detect_category(bgr, cat))
        all_dets.sort(key=lambda d: d.confidence, reverse=True)
        return all_dets
