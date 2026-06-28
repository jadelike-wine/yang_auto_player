"""
vision/template_loader.py — 加载 templates/<kind>/*.png 模板
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from config import TEMPLATE_DIR, TILE_KINDS
from logger import setup_logger

logger = setup_logger(__name__)

try:
    import cv2
except ImportError:
    cv2 = None  # type: ignore[assignment]


@dataclass
class TemplateImage:
    """一张已加载的模板图片。"""

    kind: str
    path: Path
    image_gray: np.ndarray
    width: int
    height: int


def load_templates() -> dict[str, list[TemplateImage]]:
    """遍历 templates/ 目录，加载所有 .png 模板为灰度图。

    Returns:
        dict[kind] = list[TemplateImage]
    """
    if cv2 is None:
        logger.error("cv2 未安装，无法加载模板。请先运行: pip install opencv-python")
        return {}

    result: dict[str, list[TemplateImage]] = {}

    for kind in TILE_KINDS:
        kind_dir = TEMPLATE_DIR / kind
        if not kind_dir.exists():
            result[kind] = []
            continue

        templates: list[TemplateImage] = []
        for png_path in sorted(kind_dir.glob("*.png")):
            try:
                gray = cv2.imread(str(png_path), cv2.IMREAD_GRAYSCALE)
                if gray is None:
                    logger.warning("模板加载失败 (cv2 返回 None): %s", png_path)
                    continue
                h, w = gray.shape[:2]
                templates.append(
                    TemplateImage(
                        kind=kind,
                        path=png_path,
                        image_gray=gray,
                        width=w,
                        height=h,
                    )
                )
            except Exception as exc:
                logger.warning("模板加载异常: %s — %s", png_path, exc)

        result[kind] = templates

    # 日志统计
    counts = count_templates(result)
    loaded_kinds = [k for k, v in counts.items() if v > 0]
    empty_kinds = [k for k, v in counts.items() if v == 0]

    if loaded_kinds:
        logger.info("已加载模板: %s", ", ".join(f"{k}={counts[k]}" for k in loaded_kinds))
    if empty_kinds:
        logger.info("无模板的 kind: %s", ", ".join(empty_kinds))

    total = sum(counts.values())
    if total == 0:
        logger.warning("所有 kind 均无模板，识别将返回空结果。")

    return result


def count_templates(templates: dict[str, list[TemplateImage]]) -> dict[str, int]:
    """返回每个 kind 的模板数量。"""
    return {kind: len(tmpls) for kind, tmpls in templates.items()}
