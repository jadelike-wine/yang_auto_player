"""
fallback_engine.py — Vision 兜底引擎

根据 vision_mode 决定使用 OpenCV 还是 TBox fallback 构建 GameState。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from config import (
    LOG_DIR,
    TBOX_FALLBACK_MIN_OPENCV_BOARD_TILES,
    TBOX_FALLBACK_MIN_OPENCV_CLICKABLE,
    TBOX_FALLBACK_REPORT_PREFIX,
    TBOX_FALLBACK_TRIGGER_ON_MAYBE_LOST,
    TBOX_FALLBACK_TRIGGER_ON_NO_RECOMMENDATION,
    VALID_VISION_MODES,
    VISION_DEFAULT_MODE,
)
from logger import setup_logger
from state import (
    Calibration,
    GameState,
    MoveRecommendation,
    VisionFallbackDecision,
)

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# VisionFallbackEngine
# ---------------------------------------------------------------------------

class VisionFallbackEngine:
    """Vision 兜底引擎。

    根据 vision_mode 决定使用 OpenCV 还是 TBox fallback。
    """

    def __init__(
        self,
        calibration: Calibration,
        vision_mode: str = VISION_DEFAULT_MODE,
        runtime_config: "RuntimeConfig | None" = None,
    ) -> None:
        self.calibration = calibration
        self.vision_mode = vision_mode
        self.runtime_config = runtime_config

        if self.vision_mode not in VALID_VISION_MODES:
            raise ValueError(
                f"Unknown vision mode: '{self.vision_mode}'. "
                f"Valid modes: {VALID_VISION_MODES}"
            )

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------

    def build_state(
        self,
        image,
        source_image_path: Path | None = None,
        planner_probe: bool = False,
        planner_type: str | None = None,
    ) -> tuple[GameState, VisionFallbackDecision]:
        """构建 GameState。

        Args:
            image: PIL Image。
            source_image_path: 原始图片路径（可选）。
            planner_probe: 是否用 planner 探测 opencv state。
            planner_type: planner 类型（用于 planner_probe）。

        Returns:
            (GameState, VisionFallbackDecision)
        """
        decision = VisionFallbackDecision(
            vision_mode=self.vision_mode,
            created_at=datetime.now().isoformat(),
        )

        # 1. opencv 模式
        if self.vision_mode == "opencv":
            state = self._build_opencv_state(image)
            state.vision_source = "opencv"
            decision.used_fallback = False
            decision.fallback_attempted = False
            return state, decision

        # 2. tbox-fallback 模式
        return self._build_tbox_fallback_state(
            image, source_image_path, planner_probe, planner_type,
            decision,
        )

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    def _build_opencv_state(self, image) -> GameState:
        """用 OpenCV 构建 GameState。"""
        from vision.opencv_vision import OpenCVVisionEngine
        from state_builder import GameStateBuilder

        engine = OpenCVVisionEngine(
            calibration=self.calibration,
            runtime_config=self.runtime_config,
        )
        recognition = engine.recognize_image(image)
        builder = GameStateBuilder(
            calibration=self.calibration,
            runtime_config=self.runtime_config,
        )
        return builder.build(recognition)

    def _build_tbox_fallback_state(
        self,
        image,
        source_image_path: Path | None,
        planner_probe: bool,
        planner_type: str | None,
        decision: VisionFallbackDecision,
    ) -> tuple[GameState, VisionFallbackDecision]:
        """TBox fallback 流程。"""
        # 先构建 OpenCV state
        opencv_state = self._build_opencv_state(image)
        decision.opencv_status = opencv_state.status
        decision.opencv_board_tile_count = len(opencv_state.board_tiles)
        decision.opencv_clickable_count = len(opencv_state.clickable_tiles)
        decision.opencv_tray = list(opencv_state.tray)

        # 判断是否需要 fallback
        need_fallback = False
        fallback_reason_parts: list[str] = []

        # 条件 a: clickable 太少
        if (
            len(opencv_state.clickable_tiles)
            < TBOX_FALLBACK_MIN_OPENCV_CLICKABLE
        ):
            need_fallback = True
            fallback_reason_parts.append(
                f"opencv clickable={len(opencv_state.clickable_tiles)} "
                f"< {TBOX_FALLBACK_MIN_OPENCV_CLICKABLE}"
            )

        # 条件 b: board_tiles 太少
        if (
            len(opencv_state.board_tiles)
            < TBOX_FALLBACK_MIN_OPENCV_BOARD_TILES
        ):
            need_fallback = True
            fallback_reason_parts.append(
                f"opencv board_tiles={len(opencv_state.board_tiles)} "
                f"< {TBOX_FALLBACK_MIN_OPENCV_BOARD_TILES}"
            )

        # 条件 c: maybe_lost
        if (
            TBOX_FALLBACK_TRIGGER_ON_MAYBE_LOST
            and opencv_state.status == "maybe_lost"
        ):
            need_fallback = True
            fallback_reason_parts.append("opencv status=maybe_lost")

        # 条件 d: planner probe 无推荐
        if planner_probe and planner_type:
            from planner.factory import create_planner
            try:
                planner = create_planner(planner_type, runtime_config=self.runtime_config)
                rec = planner.choose_move(opencv_state)
                if (
                    TBOX_FALLBACK_TRIGGER_ON_NO_RECOMMENDATION
                    and rec.status != "ok"
                ):
                    need_fallback = True
                    fallback_reason_parts.append(
                        f"planner status={rec.status}"
                    )
            except Exception as e:
                logger.warning("planner probe failed: %s", e)

        if not need_fallback:
            decision.used_fallback = False
            decision.fallback_attempted = False
            opencv_state.vision_source = "opencv"
            return opencv_state, decision

        # 需要 fallback
        decision.fallback_attempted = True
        decision.fallback_reason = "; ".join(fallback_reason_parts)
        logger.info(
            "TBox fallback triggered: %s", decision.fallback_reason,
        )

        # 调用 TBox
        from vision.tbox_vision import TBoxVisionEngine

        tbox_engine = TBoxVisionEngine()
        tbox_result = tbox_engine.analyze_image(
            image, source_image_path=source_image_path,
        )

        decision.tbox_status = tbox_result.status
        decision.tbox_clickable_count = len(tbox_result.clickable_tiles)
        decision.tbox_tray = list(tbox_result.tray)

        if tbox_result.status != "ok":
            decision.adopted_fallback = False
            decision.notes.append(
                f"TBox status={tbox_result.status}, "
                f"error={tbox_result.error_message}"
            )
            logger.warning("TBox fallback not adopted: %s", tbox_result.status)
            opencv_state.vision_source = "opencv"
            return opencv_state, decision

        # 转换为 GameState
        from vision.fallback_builder import tbox_result_to_game_state

        tbox_state = tbox_result_to_game_state(
            tbox_result, image.width, image.height, decision,
        )

        # 校验
        if len(tbox_state.clickable_tiles) == 0:
            decision.adopted_fallback = False
            decision.notes.append("TBox returned 0 clickable tiles")
            logger.warning("TBox fallback not adopted: 0 clickable tiles")
            opencv_state.vision_source = "opencv"
            return opencv_state, decision

        # 采用 TBox state
        decision.adopted_fallback = True
        decision.used_fallback = True
        decision.notes.append("TBox state adopted")
        logger.info(
            "TBox fallback adopted: tray=%s, clickable=%d",
            tbox_state.tray, len(tbox_state.clickable_tiles),
        )

        return tbox_state, decision

    # ------------------------------------------------------------------
    # 报告保存
    # ------------------------------------------------------------------

    def save_fallback_decision_report(
        self,
        decision: VisionFallbackDecision,
    ) -> Path:
        """保存兜底决策报告。

        Args:
            decision: 兜底决策。

        Returns:
            保存路径。
        """
        LOG_DIR.mkdir(parents=True, exist_ok=True)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
        filename = f"{TBOX_FALLBACK_REPORT_PREFIX}_{ts}.json"
        filepath = LOG_DIR / filename

        data = decision.model_dump()
        filepath.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        decision.report_path = str(filepath)
        logger.info("Fallback decision report saved: %s", filepath)
        return filepath
