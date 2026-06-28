"""
plan_debug.py — Planner debug 标注图
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from config import ANNOTATED_DIR, PLANNER_DEBUG_PREFIX
from logger import setup_logger
from state import GameState, MoveRecommendation

logger = setup_logger(__name__)

# 颜色常量
CLICKABLE_COLOR = (0, 220, 0)          # 绿色 — 可点击（非推荐）
BEST_COLOR = (255, 215, 0)             # 金色 — 推荐 tile
BEST_OUTLINE_WIDTH = 4                 # 推荐 tile 框宽
BLOCKED_COLOR = (180, 0, 0)            # 暗红 — 被遮挡
TRAY_COLOR = (0, 120, 255)             # 橙色 — tray tile
INFO_BG_COLOR = (0, 0, 0, 180)         # 半透明黑底
INFO_TEXT_COLOR = (255, 255, 255)       # 白色文字


def save_plan_debug_image(
    image: Image.Image,
    state: GameState,
    recommendation: MoveRecommendation,
    output_prefix: str = PLANNER_DEBUG_PREFIX,
) -> Path:
    """在原 game_region 截图上画 planner 标注。

    * 推荐 tile: 金色粗框 + "BEST <kind> score=<score>" 标签
    * 其他 clickable: 绿色细框
    * blocked: 暗红细框（淡化）
    * tray: 橙色框
    * 图片底部附加信息条：tray、empty_slots、status、recommendation.status
    """
    ANNOTATED_DIR.mkdir(parents=True, exist_ok=True)

    annotated = image.copy().convert("RGBA")

    # 创建信息条叠加层（3 行文字需要更多空间）
    info_height = 80
    overlay = Image.new("RGBA", (annotated.width, annotated.height + info_height), (0, 0, 0, 0))
    overlay.paste(annotated, (0, 0))
    annotated = overlay

    draw = ImageDraw.Draw(annotated)

    # ---- 信息条背景 ----
    img_w = annotated.width
    img_h = annotated.height
    draw.rectangle(
        [(0, img_h - info_height), (img_w, img_h)],
        fill=(0, 0, 0, 200),
    )

    # ---- 信息条文字 ----
    tray_str = " ".join(state.tray) if state.tray else "(empty)"
    rec_status = recommendation.status
    rec_kind = recommendation.tile.kind if recommendation.tile else "N/A"
    rec_score = f"{recommendation.score:.1f}" if recommendation.tile else "N/A"

    # planner_type 标签
    planner_label = recommendation.planner_type or "basic"

    info_lines = [
        f"planner={planner_label}  tray: [{tray_str}]  "
        f"empty: {state.empty_slots}  status: {state.status}",
        f"rec: {rec_status}  best: {rec_kind}  score: {rec_score}  "
        f"clear: {recommendation.would_clear}",
    ]

    # beam path 展示
    if recommendation.beam_path is not None:
        path = recommendation.beam_path
        path_kinds = " -> ".join(s.kind for s in path.steps)
        # 截断过长的路径
        if len(path_kinds) > 80:
            path_kinds = path_kinds[:77] + "..."
        info_lines.append(f"path: {path_kinds}")

    y_offset = img_h - info_height + 4
    for line in info_lines:
        draw.text((6, y_offset), line, fill=INFO_TEXT_COLOR)
        y_offset += 22

    # ---- blocked tiles（先画，在最底层） ----
    for tile in state.board_tiles:
        if tile.clickable:
            continue
        draw.rectangle(
            [(tile.x, tile.y), (tile.x + tile.w, tile.y + tile.h)],
            outline=BLOCKED_COLOR, width=1,
        )

    # ---- clickable tiles（非推荐） ----
    best_id = recommendation.tile.id if recommendation.tile else None
    for tile in state.clickable_tiles:
        if tile.id == best_id:
            continue
        draw.rectangle(
            [(tile.x, tile.y), (tile.x + tile.w, tile.y + tile.h)],
            outline=CLICKABLE_COLOR, width=2,
        )
        label = f"{tile.kind} {tile.confidence:.2f}"
        text_y = max(tile.y - 12, 0)
        draw.text((tile.x, text_y), label, fill=CLICKABLE_COLOR)

    # ---- 推荐 tile（最后画，在最上层） ----
    if recommendation.tile is not None:
        t = recommendation.tile
        # 画两层：外框 + 内框，突出显示
        for offset in range(BEST_OUTLINE_WIDTH):
            draw.rectangle(
                [
                    (t.x - offset, t.y - offset),
                    (t.x + t.w + offset, t.y + t.h + offset),
                ],
                outline=BEST_COLOR, width=1,
            )

        # BEST 标签
        best_label = f"BEST {t.kind} score={recommendation.score:.0f}"
        text_y = max(t.y - 16, 0)
        # 黑色文字阴影
        draw.text((t.x + 1, text_y + 1), best_label, fill=(0, 0, 0))
        draw.text((t.x, text_y), best_label, fill=BEST_COLOR)

        # would_clear 标记
        if recommendation.would_clear:
            clear_label = "CLEAR!"
            draw.text((t.x, t.y + t.h + 2), clear_label, fill=(255, 255, 0))

    # ---- tray tiles ----
    for tile in state.tray_tiles:
        draw.rectangle(
            [(tile.x, tile.y), (tile.x + tile.w, tile.y + tile.h)],
            outline=TRAY_COLOR, width=2,
        )
        label = f"{tile.kind}"
        text_y = max(tile.y - 12, 0)
        draw.text((tile.x, text_y), label, fill=TRAY_COLOR)

    # ---- 保存 ----
    annotated_rgb = annotated.convert("RGB")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filename = f"{output_prefix}_{ts}.png"
    filepath = ANNOTATED_DIR / filename

    annotated_rgb.save(str(filepath))
    logger.info("Planner 标注图已保存: %s", filepath)
    return filepath
