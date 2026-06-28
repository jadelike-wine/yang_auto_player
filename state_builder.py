"""
state_builder.py — 从 BoardRecognition 构建 GameState
"""

from __future__ import annotations

from datetime import datetime

from config import (
    CLICKABLE_MIN_CONFIDENCE,
    COVER_CENTER_RADIUS_RATIO,
    COVER_OVERLAP_RATIO,
    TRAY_CAPACITY,
)
from logger import setup_logger
from state import (
    BoardRecognition,
    Calibration,
    DetectedTile,
    GameState,
    GameTile,
)

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# 几何工具
# ---------------------------------------------------------------------------

def _rect_area(x: int, y: int, w: int, h: int) -> int:
    return w * h


def _rect_intersection_area(
    ax: int, ay: int, aw: int, ah: int,
    bx: int, by: int, bw: int, bh: int,
) -> int:
    """计算两个矩形的交集面积。"""
    left = max(ax, bx)
    top = max(ay, by)
    right = min(ax + aw, bx + bw)
    bottom = min(ay + ah, by + bh)

    if right <= left or bottom <= top:
        return 0
    return (right - left) * (bottom - top)


# ---------------------------------------------------------------------------
# 遮挡判断
# ---------------------------------------------------------------------------

def is_tile_covered(a: GameTile, b: GameTile) -> bool:
    """判断 tile A 是否被 tile B 覆盖（保守策略）。

    规则:
    1. 自身不比较。
    2. 矩形交集面积 / area(A) < COVER_OVERLAP_RATIO → 不覆盖。
    3. B 的置信度需要 >= A 的置信度 - 0.05 才认为可能在上层。
    4. B 的中心是否落在 A 的中心区域附近（COVER_CENTER_RADIUS_RATIO * min(w,h)）。
    """
    if a.id == b.id:
        return False

    area_a = _rect_area(a.x, a.y, a.w, a.h)
    if area_a <= 0:
        return False

    intersection = _rect_intersection_area(
        a.x, a.y, a.w, a.h,
        b.x, b.y, b.w, b.h,
    )
    if intersection <= 0:
        return False

    overlap_ratio = intersection / area_a
    if overlap_ratio < COVER_OVERLAP_RATIO:
        return False

    # 置信度检查：B 的置信度需要 >= A 才可能是上层
    # 这确保只有高置信度（更可能是上层）的 tile 能覆盖低置信度的
    if b.confidence < a.confidence:
        return False

    # 中心距离检查：B 的中心是否落在 A 的中心区域附近
    a_cx, a_cy = a.center_x, a.center_y
    b_cx, b_cy = b.center_x, b.center_y

    min_dim = min(a.w, a.h)
    radius = min_dim * COVER_CENTER_RADIUS_RATIO

    dx = abs(b_cx - a_cx)
    dy = abs(b_cy - a_cy)

    if dx <= radius and dy <= radius:
        return True

    # 即使中心不在附近，但重叠足够大也认为覆盖
    if overlap_ratio >= COVER_OVERLAP_RATIO * 2:
        return True

    return False


def detect_clickable_tiles(
    board_tiles: list[GameTile],
    clickable_min_confidence: float = CLICKABLE_MIN_CONFIDENCE,
) -> list[GameTile]:
    """标记 board_tiles 中每张牌的可点击状态。

    原地修改 board_tiles 的 clickable 和 blocked_reason 字段。
    返回同一列表。
    """
    for tile in board_tiles:
        # 低置信度直接不可点
        if tile.confidence < clickable_min_confidence:
            tile.clickable = False
            tile.blocked_reason = "low_confidence"
            continue

        # 检查是否被其他 tile 覆盖
        covered = False
        for other in board_tiles:
            if is_tile_covered(tile, other):
                tile.clickable = False
                tile.blocked_reason = f"covered_by:{other.id}"
                covered = True
                break

        if not covered:
            tile.clickable = True
            tile.blocked_reason = None

    return board_tiles


# ---------------------------------------------------------------------------
# 转换工具
# ---------------------------------------------------------------------------

def _detected_to_game_tile(det: DetectedTile) -> GameTile:
    """将 DetectedTile 转为 GameTile。"""
    return GameTile(
        id=det.id,
        kind=det.kind,
        x=det.x,
        y=det.y,
        w=det.w,
        h=det.h,
        center_x=det.x + det.w // 2,
        center_y=det.y + det.h // 2,
        confidence=det.confidence,
        clickable=False,  # 后续由 detect_clickable_tiles 标记
        source_detection_id=det.id,
    )


# ---------------------------------------------------------------------------
# GameStateBuilder
# ---------------------------------------------------------------------------

class GameStateBuilder:
    """从 BoardRecognition 构建 GameState。"""

    def __init__(
        self,
        calibration: Calibration,
        runtime_config: "RuntimeConfig | None" = None,
    ) -> None:
        self.calibration = calibration
        self.runtime_config = runtime_config
        if runtime_config:
            self._clickable_min_confidence = runtime_config.get(
                "CLICKABLE_MIN_CONFIDENCE", CLICKABLE_MIN_CONFIDENCE,
            )
            self._cover_overlap_ratio = runtime_config.get(
                "COVER_OVERLAP_RATIO", COVER_OVERLAP_RATIO,
            )
        else:
            self._clickable_min_confidence = CLICKABLE_MIN_CONFIDENCE
            self._cover_overlap_ratio = COVER_OVERLAP_RATIO

    def build(self, recognition: BoardRecognition) -> GameState:
        """构建完整的游戏状态。"""

        # 1. tray_tiles 按 x 排序
        tray_game_tiles = sorted(
            [_detected_to_game_tile(t) for t in recognition.tray_tiles],
            key=lambda t: t.x,
        )

        # 防御：tray 检测数超过物理容量时，按置信度保留最高的 N 张
        if len(tray_game_tiles) > TRAY_CAPACITY:
            logger.warning(
                "tray 检测数(%d)超过容量(%d)，按置信度裁剪",
                len(tray_game_tiles), TRAY_CAPACITY,
            )
            tray_game_tiles = sorted(
                tray_game_tiles, key=lambda t: t.confidence, reverse=True,
            )[:TRAY_CAPACITY]
            tray_game_tiles = sorted(tray_game_tiles, key=lambda t: t.x)

        # 防御：过滤低置信度的 unknown（容易误匹配背景噪音）
        _UNKNOWN_MIN_CONF = 0.75
        before_cnt = len(tray_game_tiles)
        tray_game_tiles = [
            t for t in tray_game_tiles
            if t.kind != "unknown" or t.confidence >= _UNKNOWN_MIN_CONF
        ]
        if len(tray_game_tiles) < before_cnt:
            logger.info(
                "tray 过滤低置信度 unknown: %d → %d (阈值=%.2f)",
                before_cnt, len(tray_game_tiles), _UNKNOWN_MIN_CONF,
            )

        # 标记 tray tile 的 clickable = False（tray 不可点）
        for tt in tray_game_tiles:
            tt.clickable = False
            tt.blocked_reason = "tray"

        # 2. tray kinds 列表
        tray_kinds = [t.kind for t in tray_game_tiles]

        # 3. empty_slots
        empty_slots = max(0, TRAY_CAPACITY - len(tray_kinds))

        # 4. board_tiles 转换：分离普通牌和被遮挡牌
        normal_board_tiles = []
        covered_board_tiles = []
        for t in recognition.board_tiles:
            gt = _detected_to_game_tile(t)
            if t.source == "board_covered":
                gt.clickable = False
                gt.blocked_reason = "covered"
                covered_board_tiles.append(gt)
            else:
                normal_board_tiles.append(gt)

        board_game_tiles = normal_board_tiles + covered_board_tiles

        # 5. 可点击判断（仅对非遮挡牌）
        detect_clickable_tiles(
            normal_board_tiles,
            clickable_min_confidence=self._clickable_min_confidence,
        )

        # 6. clickable_tiles
        clickable_tiles = [t for t in normal_board_tiles if t.clickable]

        # 7. status
        if empty_slots == 0:
            status = "maybe_lost"
        else:
            status = "playing"

        game_state = GameState(
            board_tiles=board_game_tiles,
            clickable_tiles=clickable_tiles,
            tray=tray_kinds,
            tray_tiles=tray_game_tiles,
            empty_slots=empty_slots,
            status=status,
            image_width=recognition.image_width,
            image_height=recognition.image_height,
            created_at=datetime.now().isoformat(),
        )

        logger.info(
            "GameState: board=%d, clickable=%d, tray=%d, empty=%d, status=%s",
            len(board_game_tiles), len(clickable_tiles),
            len(tray_kinds), empty_slots, status,
        )

        return game_state
