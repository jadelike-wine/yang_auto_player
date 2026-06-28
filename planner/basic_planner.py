"""
basic_planner.py — 基础启发式决策器
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from config import (
    PENALTY_LOW_EMPTY_SLOTS,
    PENALTY_MAYBE_LOST,
    PENALTY_NEW_KIND,
    PENALTY_TRAY_DIVERSITY,
    SAFE_EMPTY_SLOTS_THRESHOLD,
    SCORE_HIGH_CONFIDENCE_BONUS,
    SCORE_IMMEDIATE_MATCH,
    SCORE_SINGLE_IN_TRAY,
    SCORE_VISIBLE_SAME_KIND,
)
from logger import setup_logger
from planner.tray_simulator import (
    count_tray_kinds,
    simulate_tray_after_click,
    tray_diversity,
)
from state import (
    GameState,
    GameTile,
    MoveRecommendation,
    MoveScoreDetail,
)

logger = setup_logger(__name__)


class BasicPlanner:
    """基础启发式 Planner。

    给每个 clickable tile 打分，选择最高分的 tile 作为推荐。
    不自动点击，只输出 MoveRecommendation。
    """

    def __init__(self, runtime_config: "RuntimeConfig | None" = None) -> None:
        self.runtime_config = runtime_config

    def _get(self, name: str, default=None):
        if self.runtime_config:
            return self.runtime_config.get(name, default)
        return default

    def choose_move(self, state: GameState) -> MoveRecommendation:
        """根据 GameState 给出下一步推荐。"""

        # 1. maybe_lost 直接返回
        if state.status == "maybe_lost":
            logger.info("Planner: status=maybe_lost, 无推荐")
            return MoveRecommendation(
                tile=None,
                score=0.0,
                reasons=["game status is maybe_lost; tray is full"],
                status="maybe_lost",
                tray_before=list(state.tray),
                created_at=datetime.now().isoformat(),
            )

        # 2. 无牌可点
        if not state.clickable_tiles:
            logger.info("Planner: no clickable tiles, 无推荐")
            return MoveRecommendation(
                tile=None,
                score=0.0,
                reasons=["no clickable tiles available"],
                status="no_clickable_tiles",
                tray_before=list(state.tray),
                created_at=datetime.now().isoformat(),
            )

        # 2.5 贪心短路：如果有立即三消机会，直接选择
        greedy_rec = self._greedy_immediate_match(state)
        if greedy_rec is not None:
            return greedy_rec

        # 3. 对每个 clickable tile 打分
        scored: list[tuple[float, GameTile, list[MoveScoreDetail], list[str], list[str], bool, bool]] = []

        for tile in state.clickable_tiles:
            score, details, reasons, tray_after, would_clear, overflow = self.score_tile(tile, state)
            scored.append((score, tile, details, reasons, tray_after, would_clear, overflow))

        # 4. 过滤 overflow 的 move（必然导致失败的直接排除）
        candidates = [s for s in scored if not s[5 + 1]]  # not overflow

        # 如果全部 overflow，从所有 scored 里选（至少给个建议）
        if not candidates:
            candidates = scored

        # 5. 排序：score desc → would_clear desc → confidence desc → (y, x) asc
        def sort_key(
            item: tuple[float, GameTile, list, list, list, bool, bool],
        ) -> tuple:
            score, tile, _, _, _, would_clear, _ = item
            return (
                -score,                    # 分数高优先
                -int(would_clear),         # would_clear=True 优先
                -tile.confidence,          # 置信度高优先
                tile.y,                    # y 小优先
                tile.x,                    # x 小优先
            )

        candidates.sort(key=sort_key)
        best = candidates[0]
        best_score, best_tile, best_details, best_reasons, best_tray_after, best_would_clear, best_overflow = best

        # 6. 分数太低 → no_safe_move
        if best_score < -100:
            logger.info("Planner: best score=%.1f < -100, no_safe_move", best_score)
            return MoveRecommendation(
                tile=best_tile,
                score=best_score,
                reasons=best_reasons,
                score_details=best_details,
                status="no_safe_move",
                tray_before=list(state.tray),
                tray_after_preview=best_tray_after,
                would_clear=best_would_clear,
                created_at=datetime.now().isoformat(),
            )

        # 7. 正常返回
        logger.info(
            "Planner: recommend %s (id=%s) score=%.1f would_clear=%s",
            best_tile.kind, best_tile.id, best_score, best_would_clear,
        )
        return MoveRecommendation(
            tile=best_tile,
            score=best_score,
            reasons=best_reasons,
            score_details=best_details,
            status="ok",
            tray_before=list(state.tray),
            tray_after_preview=best_tray_after,
            would_clear=best_would_clear,
            created_at=datetime.now().isoformat(),
        )

    def _greedy_immediate_match(
        self, state: GameState
    ) -> "MoveRecommendation | None":
        """贪心短路：如果 tray 中某类已有 2 个，且该类在可点击区有牌，直接三消。

        也检查被遮挡牌：如果遮挡牌匹配 tray pair，推荐点击覆盖它的可点击牌。

        Returns:
            MoveRecommendation 或 None（无立即三消机会）。
        """
        tray_count = count_tray_kinds(state.tray)

        # 找出 tray 中已有 2 个的 kind
        pairs = [kind for kind, cnt in tray_count.items() if cnt >= 2]
        if not pairs:
            return None

        # 优先在 clickable_tiles 中寻找匹配
        for kind in pairs:
            matching_tiles = [t for t in state.clickable_tiles if t.kind == kind]
            if not matching_tiles:
                continue

            # 选置信度最高的
            best_tile = max(matching_tiles, key=lambda t: t.confidence)

            logger.info(
                "Planner: 贪心三消! tray 有 2 个 %s，点击 %s (id=%s)",
                kind, best_tile.kind, best_tile.id,
            )

            _, _, _, tray_after, would_clear, _ = self.score_tile(
                best_tile, state
            )

            return MoveRecommendation(
                tile=best_tile,
                score=SCORE_IMMEDIATE_MATCH + 50,  # 确保最高优先
                reasons=[
                    f"greedy immediate 3-match: tray has 2 {kind}, "
                    f"clicking {kind} to clear",
                ],
                score_details=[
                    MoveScoreDetail(
                        name="greedy_immediate_match",
                        value=SCORE_IMMEDIATE_MATCH + 50,
                        reason=f"tray has 2 {kind}, clear on click",
                    )
                ],
                status="ok",
                tray_before=list(state.tray),
                tray_after_preview=tray_after,
                would_clear=True,
                created_at=datetime.now().isoformat(),
            )

        # 其次：检查被遮挡牌是否匹配 tray pair
        # 如果有遮挡牌匹配，推荐点击覆盖它的可点击牌（"挖掘"策略）
        covered_tiles = [
            t for t in state.board_tiles
            if getattr(t, 'blocked_reason', None) == "covered"
        ]
        for kind in pairs:
            matching_covered = [t for t in covered_tiles if t.kind == kind]
            if not matching_covered:
                continue

            for covered in matching_covered:
                # 找到覆盖这个遮挡牌的可点击牌
                covering_clickable = self._find_covering_tile(
                    covered, state.clickable_tiles,
                )
                if covering_clickable is None:
                    continue

                logger.info(
                    "Planner: 挖掘三消! tray 有 2 个 %s，被遮挡牌 %s，"
                    "点击覆盖它的 %s (id=%s) 来挖掘",
                    kind, covered.id, covering_clickable.kind, covering_clickable.id,
                )

                _, _, _, tray_after, _, _ = self.score_tile(
                    covering_clickable, state
                )

                return MoveRecommendation(
                    tile=covering_clickable,
                    score=SCORE_IMMEDIATE_MATCH + 30,
                    reasons=[
                        f"digging for 3-match: tray has 2 {kind}, "
                        f"covered {kind} under {covering_clickable.kind}, "
                        f"click {covering_clickable.kind} to uncover",
                    ],
                    score_details=[
                        MoveScoreDetail(
                            name="digging_immediate_match",
                            value=SCORE_IMMEDIATE_MATCH + 30,
                            reason=f"covered {kind} matches tray pair, "
                            f"click covering {covering_clickable.kind}",
                        )
                    ],
                    status="ok",
                    tray_before=list(state.tray),
                    tray_after_preview=tray_after,
                    would_clear=False,
                    created_at=datetime.now().isoformat(),
                )

        return None

    @staticmethod
    def _find_covering_tile(
        covered: "GameTile",
        clickable_tiles: list["GameTile"],
    ) -> "GameTile | None":
        """找到覆盖在 covered 牌上方的可点击牌。

        通过矩形重叠判断：可点击牌与遮挡牌有显著重叠即认为覆盖。
        """
        best = None
        best_overlap = 0

        cx, cy, cw, ch = covered.x, covered.y, covered.w, covered.h
        c_area = cw * ch
        if c_area <= 0:
            return None

        for ct in clickable_tiles:
            # 计算矩形交集
            left = max(cx, ct.x)
            top = max(cy, ct.y)
            right = min(cx + cw, ct.x + ct.w)
            bottom = min(cy + ch, ct.y + ct.h)

            if right <= left or bottom <= top:
                continue

            overlap = (right - left) * (bottom - top)
            overlap_ratio = overlap / c_area

            if overlap_ratio > 0.15 and overlap > best_overlap:
                best = ct
                best_overlap = overlap

        return best

    def score_tile(
        self, tile: GameTile, state: GameState
    ) -> tuple[float, list[MoveScoreDetail], list[str], list[str], bool, bool]:
        """对单个 clickable tile 打分。

        Returns:
            (score, score_details, reasons, tray_after_preview, would_clear, overflow)
        """
        score = 0.0
        details: list[MoveScoreDetail] = []
        reasons: list[str] = []

        tray_count = count_tray_kinds(state.tray)
        same_in_tray = tray_count.get(tile.kind, 0)

        # 模拟点击后 tray 状态
        tray_after, would_clear, overflow = simulate_tray_after_click(
            state.tray, tile.kind
        )

        # ---- 加分 ----

        # 1. 立即三消
        if same_in_tray >= 2:
            val = SCORE_IMMEDIATE_MATCH
            score += val
            reason = f"tray already has {same_in_tray} {tile.kind}; clicking this will clear a set"
            details.append(MoveScoreDetail(name="immediate_match", value=val, reason=reason))
            reasons.append(reason)

        # 2. 槽位有 1 个同类
        elif same_in_tray == 1:
            val = SCORE_SINGLE_IN_TRAY
            score += val
            reason = f"tray already has 1 {tile.kind}"
            details.append(MoveScoreDetail(name="single_in_tray", value=val, reason=reason))
            reasons.append(reason)

        # 3. 引入新图案
        elif same_in_tray == 0:
            penalty_new_kind = self._get("PENALTY_NEW_KIND", PENALTY_NEW_KIND)
            val = -penalty_new_kind
            score += val
            reason = f"introduces new kind '{tile.kind}' to tray"
            details.append(MoveScoreDetail(name="new_kind", value=val, reason=reason))
            reasons.append(reason)

        # 4. 可点击区同类牌数量
        visible_same = sum(
            1 for t in state.clickable_tiles if t.kind == tile.kind
        )
        if visible_same > 0:
            val = visible_same * SCORE_VISIBLE_SAME_KIND
            score += val
            reason = f"there are {visible_same} clickable {tile.kind} tiles"
            details.append(MoveScoreDetail(name="visible_same_kind", value=val, reason=reason))
            reasons.append(reason)

        # 5. 高置信度加分
        if tile.confidence >= 0.90:
            val = SCORE_HIGH_CONFIDENCE_BONUS
            score += val
            reason = "high recognition confidence"
            details.append(MoveScoreDetail(name="high_confidence", value=val, reason=reason))
            reasons.append(reason)

        # ---- 惩罚 ----

        # 1. 低空位且不能三消
        if state.empty_slots <= SAFE_EMPTY_SLOTS_THRESHOLD and not would_clear:
            penalty_low = self._get("PENALTY_LOW_EMPTY_SLOTS", PENALTY_LOW_EMPTY_SLOTS)
            val = -penalty_low
            score += val
            reason = f"tray has low empty slots ({state.empty_slots}) and this move does not clear"
            details.append(MoveScoreDetail(name="low_empty_slots", value=val, reason=reason))
            reasons.append(reason)

        # 2. diversity 惩罚
        diversity_after = tray_diversity(tray_after)
        val = -(diversity_after * PENALTY_TRAY_DIVERSITY)
        score += val
        reason = f"tray diversity after move is {diversity_after}"
        details.append(MoveScoreDetail(name="tray_diversity", value=val, reason=reason))
        reasons.append(reason)

        # 3. overflow 惩罚
        if overflow:
            val = -PENALTY_MAYBE_LOST
            score += val
            reason = "move would overflow tray"
            details.append(MoveScoreDetail(name="overflow", value=val, reason=reason))
            reasons.append(reason)

        return score, details, reasons, tray_after, would_clear, overflow
