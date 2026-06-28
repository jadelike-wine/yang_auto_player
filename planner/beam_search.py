"""
beam_search.py — Beam Search 规划器

基于当前 clickable_tiles 和 tray，模拟未来 depth 步的槽位变化，
用 Beam Search 选择更稳的第一步。
只模拟当前可见的 clickable tiles，不预测隐藏牌。
"""

from __future__ import annotations

from datetime import datetime

from config import (
    BEAM_MIN_ACCEPTABLE_SCORE,
    BEAM_PENALTY_DEAD_END,
    BEAM_PENALTY_DIVERSITY,
    BEAM_PENALTY_NEW_KIND,
    BEAM_PENALTY_OVERFLOW,
    BEAM_PENALTY_TRAY_SIZE,
    BEAM_SCORE_CLEAR,
    BEAM_SCORE_EMPTY_SLOT,
    BEAM_SCORE_PAIR,
    BEAM_SCORE_REMAINING_CLICKABLE,
    BEAM_SCORE_SINGLE,
    BEAM_SEARCH_DEPTH,
    BEAM_SEARCH_MAX_BRANCHES,
    BEAM_SEARCH_WIDTH,
    TRAY_CAPACITY,
)
from logger import setup_logger
from planner.tray_simulator import (
    count_tray_kinds,
    simulate_tray_after_click,
    tray_diversity,
)
from state import (
    BeamPath,
    BeamStep,
    GameState,
    GameTile,
    MoveRecommendation,
    MoveScoreDetail,
)

logger = setup_logger(__name__)


class BeamSearchPlanner:
    """Beam Search Planner。

    模拟未来 depth 步的槽位变化，用 Beam Search 选择更稳的第一步。
    只模拟当前可见的 clickable tiles，不预测隐藏牌。
    """

    def __init__(
        self,
        depth: int | None = None,
        beam_width: int | None = None,
        max_branches: int = BEAM_SEARCH_MAX_BRANCHES,
        runtime_config: "RuntimeConfig | None" = None,
    ) -> None:
        self.runtime_config = runtime_config
        if depth is not None:
            self.depth = depth
        elif runtime_config:
            self.depth = runtime_config.get("BEAM_SEARCH_DEPTH", BEAM_SEARCH_DEPTH)
        else:
            self.depth = BEAM_SEARCH_DEPTH

        if beam_width is not None:
            self.beam_width = beam_width
        elif runtime_config:
            self.beam_width = runtime_config.get("BEAM_SEARCH_WIDTH", BEAM_SEARCH_WIDTH)
        else:
            self.beam_width = BEAM_SEARCH_WIDTH

        self.max_branches = max_branches

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------

    def choose_move(self, state: GameState) -> MoveRecommendation:
        """根据 GameState 给出下一步推荐。"""

        # 1. maybe_lost 直接返回
        if state.status == "maybe_lost":
            logger.info("BeamSearchPlanner: status=maybe_lost, 无推荐")
            return MoveRecommendation(
                tile=None,
                score=0.0,
                reasons=["game status is maybe_lost; tray is full"],
                status="maybe_lost",
                tray_before=list(state.tray),
                planner_type="beam",
                created_at=datetime.now().isoformat(),
            )

        # 2. 无牌可点
        if not state.clickable_tiles:
            logger.info("BeamSearchPlanner: no clickable tiles, 无推荐")
            return MoveRecommendation(
                tile=None,
                score=0.0,
                reasons=["no clickable tiles available"],
                status="no_clickable_tiles",
                tray_before=list(state.tray),
                planner_type="beam",
                created_at=datetime.now().isoformat(),
            )

        # 2.5 贪心短路：如果有立即三消机会，跳过 beam search 直接选
        greedy_rec = self._greedy_immediate_match(state)
        if greedy_rec is not None:
            return greedy_rec

        # 3. Beam Search
        best_path, candidate_count = self._beam_search(state)

        if best_path is None or not best_path.steps:
            logger.info("BeamSearchPlanner: 无有效路径")
            return MoveRecommendation(
                tile=None,
                score=0.0,
                reasons=["beam search found no valid path"],
                status="no_safe_move",
                tray_before=list(state.tray),
                planner_type="beam",
                searched_depth=self.depth,
                candidate_count=candidate_count,
                created_at=datetime.now().isoformat(),
            )

        # 4. 检查分数是否太低
        if best_path.total_score < BEAM_MIN_ACCEPTABLE_SCORE:
            logger.info(
                "BeamSearchPlanner: best score=%.1f < %.1f, no_safe_move",
                best_path.total_score, BEAM_MIN_ACCEPTABLE_SCORE,
            )
            first_step = best_path.steps[0]
            return MoveRecommendation(
                tile=self._find_tile(state, first_step.tile_id),
                score=best_path.total_score,
                reasons=[
                    f"beam search best path score too low "
                    f"({best_path.total_score:.1f} < {BEAM_MIN_ACCEPTABLE_SCORE})",
                    f"final tray preview: {best_path.final_tray}",
                ],
                status="no_safe_move",
                tray_before=list(state.tray),
                tray_after_preview=first_step.tray_after,
                would_clear=first_step.would_clear,
                planner_type="beam",
                beam_path=best_path,
                candidate_count=candidate_count,
                searched_depth=self.depth,
                created_at=datetime.now().isoformat(),
            )

        # 5. 构造推荐
        first_step = best_path.steps[0]
        tile = self._find_tile(state, first_step.tile_id)

        path_kinds = " -> ".join(s.kind for s in best_path.steps)
        reasons = [
            f"beam search selected path with depth={self.depth}, "
            f"width={self.beam_width}",
            f"first move: {first_step.kind} "
            f"({'clears' if first_step.would_clear else 'pairs' if first_step.score_delta > 0 else 'fills'})",
            f"final tray preview: {best_path.final_tray}",
            f"path: {path_kinds}",
        ]

        return MoveRecommendation(
            tile=tile,
            score=best_path.total_score,
            reasons=reasons,
            score_details=[
                MoveScoreDetail(
                    name=f"step_{i+1}_{s.kind}",
                    value=s.score_delta,
                    reason=f"tray_after={s.tray_after}, clear={s.would_clear}",
                )
                for i, s in enumerate(best_path.steps)
            ],
            status="ok",
            tray_before=list(state.tray),
            tray_after_preview=first_step.tray_after,
            would_clear=first_step.would_clear,
            planner_type="beam",
            beam_path=best_path,
            candidate_count=candidate_count,
            searched_depth=self.depth,
            created_at=datetime.now().isoformat(),
        )

    # ------------------------------------------------------------------
    # 贪心短路
    # ------------------------------------------------------------------

    def _greedy_immediate_match(
        self, state: GameState
    ) -> "MoveRecommendation | None":
        """贪心短路：如果 tray 中某类已有 2 个，且该类在可点击区有牌，直接三消。

        Returns:
            MoveRecommendation 或 None（无立即三消机会）。
        """
        tray_count = count_tray_kinds(state.tray)
        pairs = [kind for kind, cnt in tray_count.items() if cnt >= 2]
        if not pairs:
            return None

        for kind in pairs:
            matching_tiles = [t for t in state.clickable_tiles if t.kind == kind]
            if not matching_tiles:
                continue

            best_tile = max(matching_tiles, key=lambda t: t.confidence)

            logger.info(
                "BeamSearchPlanner: 贪心三消! tray 有 2 个 %s，点击 %s (id=%s)",
                kind, best_tile.kind, best_tile.id,
            )

            tray_after, would_clear, overflow = simulate_tray_after_click(
                state.tray, best_tile.kind,
            )

            return MoveRecommendation(
                tile=best_tile,
                score=BEAM_SCORE_CLEAR + 200,  # 确保最高优先
                reasons=[
                    f"greedy immediate 3-match: tray has 2 {kind}, "
                    f"clicking {kind} to clear (skipped beam search)",
                ],
                score_details=[
                    MoveScoreDetail(
                        name="greedy_immediate_match",
                        value=BEAM_SCORE_CLEAR + 200,
                        reason=f"tray has 2 {kind}, clear on click",
                    )
                ],
                status="ok",
                tray_before=list(state.tray),
                tray_after_preview=tray_after,
                would_clear=True,
                planner_type="beam",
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
                    "BeamSearchPlanner: 挖掘三消! tray 有 2 个 %s，"
                    "被遮挡牌 %s，点击覆盖它的 %s (id=%s) 来挖掘",
                    kind, covered.id,
                    covering_clickable.kind, covering_clickable.id,
                )

                tray_after, _, _ = simulate_tray_after_click(
                    state.tray, covering_clickable.kind,
                )

                return MoveRecommendation(
                    tile=covering_clickable,
                    score=BEAM_SCORE_CLEAR + 150,  # 低于直接三消但高于 beam
                    reasons=[
                        f"digging for 3-match: tray has 2 {kind}, "
                        f"covered {kind} under {covering_clickable.kind}, "
                        f"click {covering_clickable.kind} to uncover",
                    ],
                    score_details=[
                        MoveScoreDetail(
                            name="digging_immediate_match",
                            value=BEAM_SCORE_CLEAR + 150,
                            reason=f"covered {kind} matches tray pair, "
                            f"click covering {covering_clickable.kind}",
                        )
                    ],
                    status="ok",
                    tray_before=list(state.tray),
                    tray_after_preview=tray_after,
                    would_clear=False,
                    planner_type="beam",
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

    # ------------------------------------------------------------------
    # Beam Search 核心
    # ------------------------------------------------------------------

    def _beam_search(
        self, state: GameState,
    ) -> tuple[BeamPath | None, int]:
        """执行 Beam Search。

        返回 (best_path, total_candidate_count)。
        """
        initial_remaining = [t.id for t in state.clickable_tiles]
        initial_path = BeamPath(
            steps=[],
            total_score=0.0,
            final_tray=list(state.tray),
            final_remaining_tile_ids=initial_remaining,
        )

        beams: list[BeamPath] = [initial_path]
        total_candidate_count = 0

        for depth_idx in range(self.depth):
            new_paths: list[BeamPath] = []

            for beam in beams:
                # 如果路径已死，不扩展
                if beam.is_dead:
                    new_paths.append(beam)
                    continue

                # 获取当前路径的剩余 tile
                remaining_tiles = self._get_remaining_tiles(
                    state, beam.final_remaining_tile_ids,
                )

                if not remaining_tiles:
                    # 没有剩余 tile
                    # 如果路径已有步骤且 tray 状态良好，视为正常结束而非死路
                    tray_size = len(beam.final_tray)
                    tray_empty = (tray_size == 0)
                    tray_bad = (tray_size >= TRAY_CAPACITY - 1) and not tray_empty
                    if beam.steps and not tray_bad:
                        # 路径成功消耗了可点击牌，tray 状态健康，保留为有效路径
                        beam.reason = "exhausted clickable tiles (good end)"
                    else:
                        beam.is_dead = True
                        beam.reason = "no remaining clickable tiles"
                    new_paths.append(beam)
                    continue

                # 候选排序：优先 tray 中已有数量多的、置信度高的
                candidates = self._sort_candidates(
                    remaining_tiles, beam.final_tray,
                )

                # 限制候选数量
                if len(candidates) > self.max_branches:
                    candidates = candidates[: self.max_branches]

                total_candidate_count += len(candidates)

                for tile in candidates:
                    # 模拟点击
                    new_tray, would_clear, overflow = simulate_tray_after_click(
                        beam.final_tray, tile.kind,
                    )

                    # 计算分数
                    score_delta, score_reasons = self._score_step(
                        tile=tile,
                        tray_before=beam.final_tray,
                        tray_after=new_tray,
                        would_clear=would_clear,
                        overflow=overflow,
                        remaining_count=len(remaining_tiles) - 1,
                    )

                    # 新的剩余 tile ids
                    new_remaining = [
                        tid for tid in beam.final_remaining_tile_ids
                        if tid != tile.id
                    ]

                    step = BeamStep(
                        tile_id=tile.id,
                        kind=tile.kind,
                        center_x=tile.center_x,
                        center_y=tile.center_y,
                        score_delta=score_delta,
                        tray_after=new_tray,
                        would_clear=would_clear,
                    )

                    new_path = BeamPath(
                        steps=list(beam.steps) + [step],
                        total_score=beam.total_score + score_delta,
                        final_tray=new_tray,
                        final_remaining_tile_ids=new_remaining,
                        is_dead=overflow,
                        reason="overflow" if overflow else None,
                    )

                    new_paths.append(new_path)

            if not new_paths:
                logger.info(
                    "BeamSearchPlanner: depth=%d 无新路径，停止",
                    depth_idx + 1,
                )
                break

            # 按 total_score 降序，保留前 beam_width
            new_paths.sort(key=lambda p: p.total_score, reverse=True)
            beams = new_paths[: self.beam_width]

            logger.debug(
                "BeamSearchPlanner: depth=%d, kept %d paths, "
                "best_score=%.1f",
                depth_idx + 1, len(beams),
                beams[0].total_score if beams else 0,
            )

        # 选最优路径
        if not beams:
            return None, total_candidate_count

        best = beams[0]
        if best.is_dead or not best.steps:
            # 尝试找非死路径
            alive = [b for b in beams if not b.is_dead and b.steps]
            if alive:
                best = alive[0]
            else:
                return None, total_candidate_count

        return best, total_candidate_count

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    def _get_remaining_tiles(
        self, state: GameState, remaining_ids: list[str],
    ) -> list[GameTile]:
        """根据 remaining_ids 从 state.clickable_tiles 中获取 GameTile 列表。"""
        id_to_tile = {t.id: t for t in state.clickable_tiles}
        return [id_to_tile[tid] for tid in remaining_ids if tid in id_to_tile]

    def _sort_candidates(
        self, tiles: list[GameTile], tray: list[str],
    ) -> list[GameTile]:
        """对候选 tile 排序。

        优先级：
        1. tray 中已有数量多的（优先三消/对子）
        2. 置信度高
        3. 同类可点击数量多
        """
        tray_count = count_tray_kinds(tray)
        kind_clickable_count: dict[str, int] = {}
        for t in tiles:
            kind_clickable_count[t.kind] = kind_clickable_count.get(t.kind, 0) + 1

        def sort_key(tile: GameTile) -> tuple:
            same_in_tray = tray_count.get(tile.kind, 0)
            return (
                -same_in_tray,           # tray 中同类多优先
                -tile.confidence,        # 置信度高优先
                -kind_clickable_count.get(tile.kind, 0),  # 同类可点击多优先
                tile.y,                  # y 小优先
                tile.x,                  # x 小优先
            )

        return sorted(tiles, key=sort_key)

    def _score_step(
        self,
        tile: GameTile,
        tray_before: list[str],
        tray_after: list[str],
        would_clear: bool,
        overflow: bool,
        remaining_count: int,
    ) -> tuple[float, list[str]]:
        """计算单步的分数变化。

        返回 (score_delta, reasons)。
        """
        score = 0.0
        reasons: list[str] = []

        # 1. overflow 惩罚
        if overflow:
            score -= BEAM_PENALTY_OVERFLOW
            reasons.append(f"overflow penalty -{BEAM_PENALTY_OVERFLOW}")
            return score, reasons

        # 2. 三消奖励
        if would_clear:
            score += BEAM_SCORE_CLEAR
            reasons.append(f"clear reward +{BEAM_SCORE_CLEAR}")
        else:
            # 3. 对子/单子奖励
            same_in_tray = tray_before.count(tile.kind)
            if same_in_tray >= 1:
                score += BEAM_SCORE_PAIR
                reasons.append(
                    f"pair in tray +{BEAM_SCORE_PAIR} "
                    f"(tray had {same_in_tray} {tile.kind})"
                )
            elif same_in_tray == 0:
                score -= BEAM_PENALTY_NEW_KIND
                reasons.append(
                    f"new kind penalty -{BEAM_PENALTY_NEW_KIND}"
                )

        # 4. 空位奖励
        empty_slots_after = TRAY_CAPACITY - len(tray_after)
        if empty_slots_after > 0:
            val = empty_slots_after * BEAM_SCORE_EMPTY_SLOT
            score += val
            reasons.append(
                f"empty slots ({empty_slots_after}) +{val:.0f}"
            )

        # 5. diversity 惩罚
        diversity_after = tray_diversity(tray_after)
        val = -(diversity_after * BEAM_PENALTY_DIVERSITY)
        score += val
        reasons.append(f"diversity ({diversity_after}) {val:.0f}")

        # 6. tray size 惩罚
        tray_size = len(tray_after)
        val = -(tray_size * BEAM_PENALTY_TRAY_SIZE)
        score += val
        reasons.append(f"tray size ({tray_size}) {val:.0f}")

        # 7. 剩余可点击牌奖励
        val = remaining_count * BEAM_SCORE_REMAINING_CLICKABLE
        score += val
        reasons.append(f"remaining tiles ({remaining_count}) +{val:.0f}")

        # 8. 死路惩罚：tray 很满且没有对子
        if (
            empty_slots_after <= 1
            and not would_clear
            and tile.kind not in tray_before
        ):
            score -= BEAM_PENALTY_DEAD_END
            reasons.append(
                f"dead end penalty -{BEAM_PENALTY_DEAD_END} "
                f"(tray almost full, new kind)"
            )

        return score, reasons

    def _find_tile(
        self, state: GameState, tile_id: str,
    ) -> GameTile | None:
        """根据 tile_id 从 state.clickable_tiles 中查找 GameTile。"""
        for t in state.clickable_tiles:
            if t.id == tile_id:
                return t
        return None
