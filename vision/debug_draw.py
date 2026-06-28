"""
vision/debug_draw.py — 识别结果 debug 标注图
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from config import ANNOTATED_DIR, RECOGNITION_DEBUG_PREFIX
from logger import setup_logger
from state import BoardRecognition, Calibration

logger = setup_logger(__name__)

# 颜色定义
BOARD_BOX_COLOR = (0, 200, 0)     # 绿色 — board 识别框
TRAY_BOX_COLOR = (0, 120, 255)    # 橙色 — tray 识别框
REGION_BOARD_COLOR = (255, 0, 0)  # 红色 — board_region 大框
REGION_TRAY_COLOR = (0, 0, 255)   # 蓝色 — tray_region 大框
TEXT_COLOR = (0, 0, 0)            # 黑色文字
TEXT_BG = (255, 255, 255, 180)    # 半透明白底


def save_recognition_debug_image(
    image: Image.Image,
    recognition: BoardRecognition,
    calibration: Calibration,
    output_prefix: str = RECOGNITION_DEBUG_PREFIX,
) -> Path:
    """在原 game_region 截图上画识别结果和区域框。

    Args:
        image: PIL Image (game_region 截图)
        recognition: 识别结果
        calibration: 校准数据（用于画 board_region/tray_region 大框）
        output_prefix: 文件名前缀

    Returns:
        标注图保存路径
    """
    ANNOTATED_DIR.mkdir(parents=True, exist_ok=True)

    annotated = image.copy().convert("RGBA")
    overlay = Image.new("RGBA", annotated.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(annotated)
    draw_overlay = ImageDraw.Draw(overlay)

    cal = calibration
    br = cal.board_region
    tr = cal.tray_region

    # ---- 画 board_region 大框 ----
    draw.rectangle(
        [(br.left, br.top), (br.left + br.width, br.top + br.height)],
        outline=REGION_BOARD_COLOR,
        width=2,
    )
    draw.text((br.left + 4, br.top + 4), "board_region", fill=REGION_BOARD_COLOR)

    # ---- 画 tray_region 大框 ----
    draw.rectangle(
        [(tr.left, tr.top), (tr.left + tr.width, tr.top + tr.height)],
        outline=REGION_TRAY_COLOR,
        width=2,
    )
    draw.text((tr.left + 4, tr.top + 4), "tray_region", fill=REGION_TRAY_COLOR)

    # ---- 画 board tiles ----
    for tile in recognition.board_tiles:
        _draw_tile_box(draw, tile.x, tile.y, tile.w, tile.h,
                       tile.kind, tile.confidence, BOARD_BOX_COLOR)

    # ---- 画 tray tiles ----
    for tile in recognition.tray_tiles:
        _draw_tile_box(draw, tile.x, tile.y, tile.w, tile.h,
                       tile.kind, tile.confidence, TRAY_BOX_COLOR)

    # ---- 保存 ----
    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filename = f"{output_prefix}_{ts}.png"
    filepath = ANNOTATED_DIR / filename

    # 转回 RGB 保存
    final = annotated.convert("RGB")
    final.save(str(filepath))
    logger.info("识别标注图已保存: %s", filepath)
    return filepath


def _draw_tile_box(
    draw: ImageDraw.ImageDraw,
    x: int, y: int, w: int, h: int,
    kind: str, confidence: float,
    color: tuple,
) -> None:
    """画单个 tile 的检测框和标签。"""
    draw.rectangle([(x, y), (x + w, y + h)], outline=color, width=2)

    label = f"{kind} {confidence:.2f}"
    # 文本画在框上方
    text_y = max(y - 14, 0)
    draw.text((x, text_y), label, fill=color)
