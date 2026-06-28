"""
tool_executor.py — 道具执行器

执行道具点击，截图前后对比，验证效果。
"""

from __future__ import annotations

import time
from datetime import datetime

from config import SCREENSHOT_DIR, TOOL_DEBUG_PREFIX
from logger import setup_logger
from state import (
    Calibration,
    GameState,
    ToolAction,
    ToolUsageResult,
)

logger = setup_logger(__name__)


class ToolExecutor:
    """执行道具动作，截图验证效果。"""

    def __init__(
        self,
        calibration: Calibration,
        tracker: "ToolUsageTracker",
    ) -> None:
        self.calibration = calibration
        self.tracker = tracker

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------

    def execute_tool_action(
        self,
        action: ToolAction,
        dry_run: bool = False,
    ) -> ToolUsageResult:
        """执行道具动作。

        Args:
            action: 道具动作。
            dry_run: True 则只模拟，不点击。

        Returns:
            ToolUsageResult
        """
        from capture import ScreenCapture

        result = ToolUsageResult(
            attempted=True,
            tool_name=action.tool_name,
            reason=action.reason,
            dry_run=dry_run,
            created_at=datetime.now().isoformat(),
        )

        # ---- 延迟导入 vision 模块 ----
        try:
            from vision.opencv_vision import OpenCVVisionEngine
            from state_builder import GameStateBuilder
            from state_debug import save_state_debug_image
        except ImportError as exc:
            result.validation_message = (
                f"依赖缺失: {exc}。请先运行: pip install opencv-python numpy"
            )
            logger.error(result.validation_message)
            return result

        capture = ScreenCapture(game_region=self.calibration.game_region)
        engine = OpenCVVisionEngine(calibration=self.calibration)
        builder = GameStateBuilder(calibration=self.calibration)

        # ---- 1. 截图 before ----
        logger.info("=== Tool: 截取 before 截图 ===")
        try:
            before_image = capture.capture_region()
            before_ss_path = capture.save_screenshot(
                before_image, prefix=f"{TOOL_DEBUG_PREFIX}_before"
            )
            result.screenshot_before_path = str(before_ss_path)
        except RuntimeError as exc:
            result.validation_message = f"before 截图失败: {exc}"
            logger.error(result.validation_message)
            return result

        # 识别 before
        before_recognition = engine.recognize_image(before_image)
        before_state = builder.build(before_recognition)
        result.before_tray = list(before_state.tray)
        result.before_status = before_state.status
        result.before_board_tile_count = len(before_state.board_tiles)

        # ---- 2. dry_run 模式 ----
        if dry_run:
            result.executed = False
            result.validation_message = "dry run"
            logger.info("dry_run: 跳过道具点击")
            return result

        # ---- 3. 点击道具 ----
        logger.info("=== Tool: 点击 %s ===", action.tool_name)
        from tool_controller import ToolController

        controller = ToolController(calibration=self.calibration)
        try:
            controller.click_tool(action.tool_name, dry_run=False)
        except Exception as exc:
            result.executed = False
            result.validation_message = f"道具点击失败: {exc}"
            logger.error(result.validation_message)
            return result

        # 记录使用
        self.tracker.record(action.tool_name)
        result.executed = True
        logger.info(
            "道具 %s 已使用 (undo=%d, shuffle=%d, remove=%d, total=%d)",
            action.tool_name,
            self.tracker.undo_used,
            self.tracker.shuffle_used,
            self.tracker.remove_used,
            self.tracker.total_used(),
        )

        # ---- 4. 截图 after ----
        logger.info("=== Tool: 截取 after 截图 ===")
        try:
            after_image = capture.capture_region()
            after_ss_path = capture.save_screenshot(
                after_image, prefix=f"{TOOL_DEBUG_PREFIX}_after"
            )
            result.screenshot_after_path = str(after_ss_path)
        except RuntimeError as exc:
            result.validation_message = f"after 截图失败: {exc}"
            logger.error(result.validation_message)
            return result

        # 识别 after
        after_recognition = engine.recognize_image(after_image)
        after_state = builder.build(after_recognition)
        result.after_tray = list(after_state.tray)
        result.after_status = after_state.status
        result.after_board_tile_count = len(after_state.board_tiles)

        # ---- 5. 验证变化 ----
        from step_executor import has_state_changed
        changed, reason = has_state_changed(before_state, after_state)
        result.state_changed = changed
        result.validation_message = reason

        if changed:
            logger.info("道具后状态变化: %s", reason)
        else:
            logger.warning("道具后状态无变化: %s", reason)

        # ---- 6. 保存 debug 图 ----
        try:
            debug_path = save_state_debug_image(
                after_image, after_state, self.calibration,
                output_prefix=f"{TOOL_DEBUG_PREFIX}_after_state",
            )
            result.debug_path = str(debug_path)
        except Exception as exc:
            logger.warning("保存 debug 图失败: %s", exc)

        return result
