"""
fallback_builder.py — TBox 结果转 GameState

将 TBoxVisionResult 转换为 GameState，供 planner 使用。
"""

from __future__ import annotations

from config import (
    TBOX_FALLBACK_MAX_CLICKABLE_TILES,
    TBOX_FALLBACK_MIN_TBOX_CONFIDENCE,
    TRAY_CAPACITY,
)
from logger import setup_logger
from state import (
    GameState,
    GameTile,
    TBoxDetectedTile,
    TBoxVisionResult,
    VisionFallbackDecision,
)

logger = setup_logger(__name__)

# ---------------------------------------------------------------------------
# 转换
# ---------------------------------------------------------------------------

def tbox_result_to_game_state(
    tbox_result: TBoxVisionResult,
    image_width: int,
    image_height: int,
    fallback_decision: VisionFallbackDecision,
) -> GameState:
    """将 TBoxVisionResult 转换为 GameState。

    Args:
        tbox_result: TBox 识别结果。
        image_width: 图片宽度。
        image_height: 图片高度。
        fallback_decision: 兜底决策记录。

    Returns:
        GameState，vision_source="tbox"。
    """
    # 1. tray
    tray = list(tbox_result.tray[:TRAY_CAPACITY])
    empty_slots = max(0, TRAY_CAPACITY - len(tray))

    # 2. clickable_tiles
    clickable_tiles: list[GameTile] = []
    for i, t in enumerate(tbox_result.clickable_tiles):
        # 置信度过滤
        if (
            t.confidence is not None
            and t.confidence < TBOX_FALLBACK_MIN_TBOX_CONFIDENCE
        ):
            fallback_decision.notes.append(
                f"TBox tile {i} ({t.kind}) filtered: "
                f"confidence {t.confidence:.2f} < "
                f"{TBOX_FALLBACK_MIN_TBOX_CONFIDENCE}"
            )
            continue

        # 坐标越界过滤
        if t.center_x < 0 or t.center_x >= image_width:
            fallback_decision.notes.append(
                f"TBox tile {i} ({t.kind}) filtered: "
                f"center_x={t.center_x} out of image width {image_width}"
            )
            continue
        if t.center_y < 0 or t.center_y >= image_height:
            fallback_decision.notes.append(
                f"TBox tile {i} ({t.kind}) filtered: "
                f"center_y={t.center_y} out of image height {image_height}"
            )
            continue

        # 构造 GameTile
        x = max(0, t.center_x - 22)
        y = max(0, t.center_y - 22)
        conf = t.confidence if t.confidence is not None else 0.6

        clickable_tiles.append(GameTile(
            id=f"tbox_{i}_{t.kind}",
            kind=t.kind,
            x=x,
            y=y,
            w=44,
            h=44,
            center_x=t.center_x,
            center_y=t.center_y,
            confidence=conf,
            clickable=True,
            blocked_reason=None,
            source_detection_id=None,
        ))

    # 3. 数量上限
    if len(clickable_tiles) > TBOX_FALLBACK_MAX_CLICKABLE_TILES:
        fallback_decision.notes.append(
            f"TBox clickable tiles too many: "
            f"{len(clickable_tiles)} > {TBOX_FALLBACK_MAX_CLICKABLE_TILES}, "
            f"truncating"
        )
        clickable_tiles = clickable_tiles[:TBOX_FALLBACK_MAX_CLICKABLE_TILES]

    # 4. board_tiles = clickable_tiles 的拷贝
    board_tiles = list(clickable_tiles)

    # 5. status
    status = "maybe_lost" if len(tray) >= TRAY_CAPACITY else "playing"

    return GameState(
        board_tiles=board_tiles,
        clickable_tiles=clickable_tiles,
        tray=tray,
        tray_tiles=[],
        empty_slots=empty_slots,
        status=status,
        image_width=image_width,
        image_height=image_height,
        vision_source="tbox",
        vision_fallback=fallback_decision,
    )
