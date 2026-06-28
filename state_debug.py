"""
state_debug.py — 游戏状态 debug 标注图
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from config import ANNOTATED_DIR, STATE_DEBUG_PREFIX
from logger import setup_logger
from state import Calibration, GameState

logger = setup_logger(__name__)

# 颜色
CLICKABLE_COLOR = (0, 220, 0)       # 绿色 — 可点击
BLOCKED_COLOR = (220, 0, 0)         # 红色 — 被遮挡
TRAY_COLOR = (0, 120, 255)          # 橙色 — tray
REGION_BOARD_COLOR = (255, 0, 0)    # 红色 — board_region 大框
REGION_TRAY_COLOR = (0, 0, 255)     # 蓝色 — tray_region 大框


def save_state_debug_image(
    image: Image.Image,
    game_state: GameState,
    calibration: Calibration,
    output_prefix: str = STATE_DEBUG_PREFIX,
) -> Path:
    """在原 game_region 截图上画状态标注。

    * board_region / tray_region 大框
    * 绿色粗框 = clickable
    * 红色框 = blocked
    * 橙色框 = tray tile
    * 文本标注 kind + confidence + clickable/blocked
    """
    ANNOTATED_DIR.mkdir(parents=True, exist_ok=True)

    annotated = image.copy().convert("RGB")
    draw = ImageDraw.Draw(annotated)

    cal = calibration
    br = cal.board_region
    tr = cal.tray_region

    # ---- board_region 大框 ----
    draw.rectangle(
        [(br.left, br.top), (br.left + br.width, br.top + br.height)],
        outline=REGION_BOARD_COLOR, width=2,
    )
    draw.text((br.left + 4, br.top + 4), "board_region", fill=REGION_BOARD_COLOR)

    # ---- tray_region 大框 ----
    draw.rectangle(
        [(tr.left, tr.top), (tr.left + tr.width, tr.top + tr.height)],
        outline=REGION_TRAY_COLOR, width=2,
    )
    draw.text((tr.left + 4, tr.top + 4), "tray_region", fill=REGION_TRAY_COLOR)

    # ---- board tiles ----
    for tile in game_state.board_tiles:
        if tile.clickable:
            color = CLICKABLE_COLOR
            width = 3
            label = f"{tile.kind} {tile.confidence:.2f} OK"
        else:
            color = BLOCKED_COLOR
            width = 1
            reason = tile.blocked_reason or "?"
            label = f"{tile.kind} {tile.confidence:.2f} {reason}"

        draw.rectangle(
            [(tile.x, tile.y), (tile.x + tile.w, tile.y + tile.h)],
            outline=color, width=width,
        )
        text_y = max(tile.y - 14, 0)
        draw.text((tile.x, text_y), label, fill=color)

    # ---- tray tiles ----
    for tile in game_state.tray_tiles:
        draw.rectangle(
            [(tile.x, tile.y), (tile.x + tile.w, tile.y + tile.h)],
            outline=TRAY_COLOR, width=2,
        )
        text_y = max(tile.y - 14, 0)
        label = f"{tile.kind} {tile.confidence:.2f}"
        draw.text((tile.x, text_y), label, fill=TRAY_COLOR)

    # ---- 保存 ----
    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filename = f"{output_prefix}_{ts}.png"
    filepath = ANNOTATED_DIR / filename

    annotated.save(str(filepath))
    logger.info("状态标注图已保存: %s", filepath)
    return filepath
