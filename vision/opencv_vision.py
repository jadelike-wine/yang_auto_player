"""
vision/opencv_vision.py — OpenCV 模板匹配识别引擎
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
from PIL import Image

from config import MATCH_THRESHOLD, TRAY_MATCH_THRESHOLD
from logger import setup_logger
from state import BoardRecognition, Calibration, DetectedTile
from vision.nms import non_max_suppression_by_distance
from vision.template_loader import TemplateImage, load_templates

logger = setup_logger(__name__)

try:
    import cv2
except ImportError:
    cv2 = None  # type: ignore[assignment]


class OpenCVVisionEngine:
    """基于 OpenCV 模板匹配的牌面识别引擎。"""

    def __init__(
        self,
        calibration: Calibration,
        match_threshold: float | None = None,
        tray_match_threshold: float | None = None,
        runtime_config: "RuntimeConfig | None" = None,
    ) -> None:
        if cv2 is None:
            raise ImportError(
                "cv2 未安装。请先运行: pip install opencv-python"
            )

        self.calibration = calibration
        if match_threshold is not None:
            self.match_threshold = match_threshold
        elif runtime_config is not None:
            self.match_threshold = runtime_config.get("MATCH_THRESHOLD", MATCH_THRESHOLD)
        else:
            self.match_threshold = MATCH_THRESHOLD

        if tray_match_threshold is not None:
            self.tray_match_threshold = tray_match_threshold
        elif runtime_config is not None:
            self.tray_match_threshold = runtime_config.get("TRAY_MATCH_THRESHOLD", TRAY_MATCH_THRESHOLD)
        else:
            self.tray_match_threshold = TRAY_MATCH_THRESHOLD

        self.templates: dict[str, list[TemplateImage]] = load_templates()

        total = sum(len(v) for v in self.templates.values())
        if total == 0:
            logger.warning("模板库为空，识别将返回空结果。")
        else:
            logger.info("OpenCVVisionEngine 初始化完成，共 %d 个模板", total)

    # ------------------------------------------------------------------
    # 核心方法
    # ------------------------------------------------------------------
    def recognize_image(self, image: Image.Image) -> BoardRecognition:
        """对 game_region 截图执行识别。

        Args:
            image: PIL Image，game_region 区域截图

        Returns:
            BoardRecognition
        """
        # PIL → OpenCV grayscale
        img_cv = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY)

        cal = self.calibration
        br = cal.board_region
        tr = cal.tray_region

        # 裁剪 ROI（注意：坐标是相对于 game_region 的图片内坐标）
        board_roi = img_cv[
            br.top : br.top + br.height,
            br.left : br.left + br.width,
        ]
        tray_roi = img_cv[
            tr.top : tr.top + tr.height,
            tr.left : tr.left + tr.width,
        ]

        logger.debug(
            "board ROI: %dx%d, tray ROI: %dx%d",
            board_roi.shape[1], board_roi.shape[0],
            tray_roi.shape[1], tray_roi.shape[0],
        )

        # 匹配
        board_dets = self._match_region(
            board_roi,
            region_offset_x=br.left,
            region_offset_y=br.top,
            source="board",
            threshold=self.match_threshold,
        )
        tray_dets = self._match_region(
            tray_roi,
            region_offset_x=tr.left,
            region_offset_y=tr.top,
            source="tray",
            threshold=self.tray_match_threshold,
        )

        # NMS
        board_dets = non_max_suppression_by_distance(board_dets)
        tray_dets = non_max_suppression_by_distance(tray_dets)

        # ---- 半模板二次扫描：检测被部分遮挡的牌 ----
        covered_dets = self._match_region_half_templates(
            board_roi,
            region_offset_x=br.left,
            region_offset_y=br.top,
            existing_dets=board_dets,
            threshold=max(self.match_threshold - 0.05, 0.55),
        )
        if covered_dets:
            covered_dets = non_max_suppression_by_distance(covered_dets, distance_px=18)
            board_dets.extend(covered_dets)
            logger.info(
                "半模板二次扫描: 检测到 %d 张被遮挡的牌", len(covered_dets),
            )

        # tray 按 x 从左到右排序
        tray_dets.sort(key=lambda d: d.x)

        img_w, img_h = image.size

        recognition = BoardRecognition(
            board_tiles=board_dets,
            tray_tiles=tray_dets,
            image_width=img_w,
            image_height=img_h,
            created_at=datetime.now().isoformat(),
        )

        logger.info(
            "识别完成: board=%d, tray=%d",
            len(board_dets), len(tray_dets),
        )
        return recognition

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------
    # Multi-scale factors to handle size mismatch between template and screen tiles.
    # 1.0 = original size; values < 1 shrink the template; values > 1 enlarge it.
    # Wider range (0.70~1.40) needed because tray tiles can be significantly
    # different size than board tiles (e.g. corn needs ~1.25x in tray).
    MULTI_SCALE_FACTORS: list[float] = [
        0.70, 0.75, 0.80, 0.85, 0.90, 0.95,
        1.0, 1.05, 1.10, 1.15, 1.20, 1.25, 1.30, 1.35, 1.40,
    ]

    def _match_region(
        self,
        region_gray: np.ndarray,
        region_offset_x: int,
        region_offset_y: int,
        source: str,
        threshold: float,
    ) -> list[DetectedTile]:
        """对单个 ROI 区域执行多尺度模板匹配。

        在多个缩放比例下尝试匹配，取每个位置的最高置信度结果，
        以解决模板尺寸与屏幕实际牌面尺寸不一致导致的漏检问题。

        Args:
            region_gray: 灰度 ROI 图像
            region_offset_x: ROI 左上角在 game_region 图中的 x 偏移
            region_offset_y: ROI 左上角在 game_region 图中的 y 偏移
            source: "board" 或 "tray"
            threshold: 匹配阈值

        Returns:
            检测到的 DetectedTile 列表（坐标已转换为 game_region 图片内坐标）
        """
        detections: list[DetectedTile] = []
        region_h, region_w = region_gray.shape[:2]
        match_idx = 0

        for kind, templates in self.templates.items():
            kind_hits = 0
            # 收集该 kind 在所有 scale 下的候选，最后取每个位置的最佳匹配
            kind_candidates: list[DetectedTile] = []

            for tmpl in templates:
                for scale in self.MULTI_SCALE_FACTORS:
                    # 缩放模板
                    new_w = int(round(tmpl.width * scale))
                    new_h = int(round(tmpl.height * scale))

                    if new_w < 10 or new_h < 10:
                        continue
                    if new_w > region_w or new_h > region_h:
                        continue

                    if abs(scale - 1.0) < 0.01:
                        scaled_gray = tmpl.image_gray
                    else:
                        scaled_gray = cv2.resize(
                            tmpl.image_gray, (new_w, new_h),
                            interpolation=cv2.INTER_LINEAR,
                        )

                    # 模板匹配
                    result = cv2.matchTemplate(
                        region_gray, scaled_gray, cv2.TM_CCOEFF_NORMED,
                    )

                    # 找出所有 >= threshold 的位置
                    locations = np.where(result >= threshold)

                    for pt_y, pt_x in zip(*locations):
                        confidence = float(result[pt_y, pt_x])

                        det = DetectedTile(
                            id=f"{source}_{kind}_{match_idx}",
                            kind=kind,
                            x=int(pt_x) + region_offset_x,
                            y=int(pt_y) + region_offset_y,
                            w=new_w,
                            h=new_h,
                            confidence=round(confidence, 4),
                            source=source,
                        )
                        kind_candidates.append(det)
                        match_idx += 1

            # 对同 kind 候选做 NMS（用更小的距离阈值，因为它们都是同 kind）
            if kind_candidates:
                kind_kept = non_max_suppression_by_distance(
                    kind_candidates, distance_px=12,
                )
                kind_hits = len(kind_kept)
                detections.extend(kind_kept)

            if kind_hits > 0:
                logger.debug(
                    "%s region: kind=%s 命中 %d 次 (阈值=%.2f, 多尺度)",
                    source, kind, kind_hits, threshold,
                )

        logger.info(
            "%s region: 共检测 %d 个候选 (阈值=%.2f, 多尺度)",
            source, len(detections), threshold,
        )
        return detections

    # ------------------------------------------------------------------
    # 半模板二次扫描
    # ------------------------------------------------------------------

    def _match_region_half_templates(
        self,
        region_gray: np.ndarray,
        region_offset_x: int,
        region_offset_y: int,
        existing_dets: list[DetectedTile],
        threshold: float,
    ) -> list[DetectedTile]:
        """半模板二次扫描：检测被部分遮挡的牌。

        对每个模板取上半/下半，分别做多尺度匹配。
        仅保留与已有检测结果不重叠的新位置。
        用于发现被上层牌遮挡、只露出一半的底层牌。

        Args:
            region_gray: 灰度 board ROI
            region_offset_x: ROI x 偏移
            region_offset_y: ROI y 偏移
            existing_dets: 全模板已检测到的牌
            threshold: 匹配阈值

        Returns:
            新发现的被遮挡牌 DetectedTile 列表（source="board_covered"）
        """
        import math

        region_h, region_w = region_gray.shape[:2]
        match_idx = 0
        new_detections: list[DetectedTile] = []

        # 构建已有检测的中心点集合，用于过滤重叠
        existing_centers = [
            (d.x + d.w / 2, d.y + d.h / 2) for d in existing_dets
        ]

        def _is_near_existing(cx: float, cy: float, min_dist: float = 20) -> bool:
            """检查是否与已有检测的中心太近（说明同一张牌已被全模板检测到）。"""
            for ex, ey in existing_centers:
                if math.sqrt((cx - ex) ** 2 + (cy - ey) ** 2) < min_dist:
                    return True
            return False

        for kind, templates in self.templates.items():
            kind_candidates: list[DetectedTile] = []

            for tmpl in templates:
                # 生成半模板：上半和下半
                half_h = tmpl.height // 2
                if half_h < 8:
                    continue

                halves = [
                    ("top", tmpl.image_gray[:half_h, :]),
                    ("bottom", tmpl.image_gray[half_h:, :]),
                ]

                for half_name, half_gray in halves:
                    half_h_actual, half_w_actual = half_gray.shape[:2]

                    for scale in self.MULTI_SCALE_FACTORS:
                        new_w = int(round(half_w_actual * scale))
                        new_h = int(round(half_h_actual * scale))

                        if new_w < 8 or new_h < 8:
                            continue
                        if new_w > region_w or new_h > region_h:
                            continue

                        if abs(scale - 1.0) < 0.01:
                            scaled = half_gray
                        else:
                            scaled = cv2.resize(
                                half_gray, (new_w, new_h),
                                interpolation=cv2.INTER_LINEAR,
                            )

                        result = cv2.matchTemplate(
                            region_gray, scaled, cv2.TM_CCOEFF_NORMED,
                        )
                        locations = np.where(result >= threshold)

                        for pt_y, pt_x in zip(*locations):
                            confidence = float(result[pt_y, pt_x])

                            # 估算完整牌的位置（半模板位置 + 偏移）
                            # 如果匹配的是上半，完整牌的 y 不变
                            # 如果匹配的是下半，完整牌的 y 向上偏移 half_h
                            full_w = int(round(tmpl.width * scale))
                            full_h = int(round(tmpl.height * scale))

                            if half_name == "top":
                                full_x = int(pt_x) + region_offset_x
                                full_y = int(pt_y) + region_offset_y
                            else:  # bottom
                                full_x = int(pt_x) + region_offset_x
                                full_y = int(pt_y) + region_offset_y - int(half_h * scale)

                            # 估算中心
                            cx = full_x + full_w / 2
                            cy = full_y + full_h / 2

                            # 跳过与已有检测重叠的位置
                            if _is_near_existing(cx, cy):
                                continue

                            det = DetectedTile(
                                id=f"board_covered_{kind}_{match_idx}",
                                kind=kind,
                                x=full_x,
                                y=full_y,
                                w=full_w,
                                h=full_h,
                                confidence=round(confidence * 0.85, 4),  # 降权
                                source="board_covered",
                            )
                            kind_candidates.append(det)
                            match_idx += 1

            # NMS for this kind
            if kind_candidates:
                kind_kept = non_max_suppression_by_distance(
                    kind_candidates, distance_px=15,
                )
                # 再次过滤与已有检测重叠的
                for det in kind_kept:
                    cx = det.x + det.w / 2
                    cy = det.y + det.h / 2
                    if not _is_near_existing(cx, cy):
                        new_detections.append(det)

            if len(new_detections) > 0:
                logger.debug(
                    "半模板: kind=%s 发现 %d 张被遮挡的牌",
                    kind, len(new_detections),
                )

        return new_detections
