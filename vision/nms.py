"""
vision/nms.py — 非极大值抑制 (Non-Maximum Suppression)
"""

from __future__ import annotations

import math

from config import NMS_DISTANCE_PX
from logger import setup_logger
from state import DetectedTile

logger = setup_logger(__name__)


def _center(tile: DetectedTile) -> tuple[float, float]:
    """返回检测框中心坐标。"""
    return (tile.x + tile.w / 2.0, tile.y + tile.h / 2.0)


def _distance(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    """两点欧氏距离。"""
    return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2)


def non_max_suppression_by_distance(
    detections: list[DetectedTile],
    distance_px: int = NMS_DISTANCE_PX,
) -> list[DetectedTile]:
    """基于中心点距离的去重 NMS。

    规则:
    1. 按 confidence 从高到低排序。
    2. 同 kind 且中心距离 < distance_px → 丢弃低置信度的。
    3. 不同 kind 且中心距离 < distance_px // 2 → 丢弃低置信度的。
    4. 结果按 (y, x) 排序。

    Args:
        detections: 候选检测列表
        distance_px: 同 kind 去重距离阈值

    Returns:
        去重后的检测列表
    """
    if not detections:
        return []

    # 按置信度从高到低排序
    sorted_dets = sorted(detections, key=lambda d: d.confidence, reverse=True)
    kept: list[DetectedTile] = []

    cross_kind_dist = distance_px // 2

    for candidate in sorted_dets:
        cand_center = _center(candidate)
        is_duplicate = False

        for existing in kept:
            existing_center = _center(existing)
            dist = _distance(cand_center, existing_center)

            if candidate.kind == existing.kind and dist < distance_px:
                is_duplicate = True
                break

            if candidate.kind != existing.kind and dist < cross_kind_dist:
                is_duplicate = True
                break

        if not is_duplicate:
            kept.append(candidate)

    # 按 y 再 x 排序
    kept.sort(key=lambda d: (d.y, d.x))

    removed = len(detections) - len(kept)
    if removed > 0:
        logger.debug("NMS 移除 %d 个重复检测，保留 %d 个", removed, len(kept))

    return kept
