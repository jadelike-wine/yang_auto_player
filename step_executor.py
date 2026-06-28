"""
step_executor.py — 安全单步执行器

截图 → 识别 → 构建状态 → Planner 推荐 → (可选) 点击 → 再次截图 → 验证变化
"""

from __future__ import annotations

import time
from datetime import datetime

from config import (
    PLANNER_DEFAULT_TYPE,
    SCREENSHOT_DIR,
    STEP_AFTER_CLICK_SLEEP_SECONDS,
    STEP_CONFIRM_REQUIRED,
    STEP_DEBUG_PREFIX,
    STATE_CHANGE_MIN_TILE_DELTA,
    TOOLS_ENABLED_DEFAULT,
    VISION_DEFAULT_MODE,
)
from logger import setup_logger
from state import (
    Calibration,
    GameState,
    MoveRecommendation,
    StepExecutionResult,
    ToolUsageResult,
)

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# 状态对比
# ---------------------------------------------------------------------------

def has_state_changed(
    before: GameState,
    after: GameState,
    min_tile_delta: int = STATE_CHANGE_MIN_TILE_DELTA,
) -> tuple[bool, str]:
    """对比点击前后的 GameState，判断是否有明显变化。

    返回 (changed, reason)。
    """
    # 1. tray 变化
    if before.tray != after.tray:
        return True, f"tray changed: {before.tray} -> {after.tray}"

    # 2. board tile 数量变化
    board_delta = abs(len(before.board_tiles) - len(after.board_tiles))
    if board_delta >= min_tile_delta:
        return True, (
            f"board tile count changed: "
            f"{len(before.board_tiles)} -> {len(after.board_tiles)}"
        )

    # 3. clickable 数量变化
    clickable_delta = abs(
        len(before.clickable_tiles) - len(after.clickable_tiles)
    )
    if clickable_delta >= min_tile_delta:
        return True, (
            f"clickable tile count changed: "
            f"{len(before.clickable_tiles)} -> {len(after.clickable_tiles)}"
        )

    # 4. board tile 位置/种类变化（数量相同但内容不同）
    if len(before.board_tiles) == len(after.board_tiles):
        before_kinds = sorted(t.kind for t in before.board_tiles)
        after_kinds = sorted(t.kind for t in after.board_tiles)
        if before_kinds != after_kinds:
            return True, (
                f"board tile kinds changed (same count {len(before.board_tiles)}): "
                f"{before_kinds} -> {after_kinds}"
            )

        # 检查位置偏移：如果有牌移动了超过 10px
        before_centers = sorted(
            [(t.center_x, t.center_y, t.kind) for t in before.board_tiles]
        )
        after_centers = sorted(
            [(t.center_x, t.center_y, t.kind) for t in after.board_tiles]
        )
        if before_centers != after_centers:
            max_shift = 0
            for (bx, by, _), (ax, ay, _) in zip(before_centers, after_centers):
                shift = abs(bx - ax) + abs(by - ay)
                max_shift = max(max_shift, shift)
            if max_shift > 10:
                return True, (
                    f"board tile positions shifted (max={max_shift}px)"
                )

    return False, "no obvious state change detected"


# ---------------------------------------------------------------------------
# StepExecutor
# ---------------------------------------------------------------------------

class StepExecutor:
    """安全单步执行器。

    每次调用 run_once() 执行一次完整的 "截图 → 识别 → 规划 → 点击 → 验证" 流程。
    默认需要用户确认后才点击。
    """

    def __init__(
        self,
        calibration: Calibration,
        planner_type: str = PLANNER_DEFAULT_TYPE,
        enable_tools: bool = TOOLS_ENABLED_DEFAULT,
        tool_tracker: "ToolUsageTracker | None" = None,
        tool_dry_run: bool = False,
        vision_mode: str | None = None,
        runtime_config: "RuntimeConfig | None" = None,
    ) -> None:
        self.calibration = calibration
        self.planner_type = planner_type
        self.enable_tools = enable_tools
        self.tool_tracker = tool_tracker
        self.tool_dry_run = tool_dry_run
        self.runtime_config = runtime_config
        if vision_mode is None:
            vision_mode = VISION_DEFAULT_MODE
        else:
            from config import VALID_VISION_MODES
            if vision_mode not in VALID_VISION_MODES:
                raise ValueError(
                    f"Unknown vision mode: '{vision_mode}'. "
                    f"Valid: {VALID_VISION_MODES}"
                )
            self.vision_mode = vision_mode

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------

    def run_once(
        self,
        confirm: bool = STEP_CONFIRM_REQUIRED,
        dry_run: bool = False,
    ) -> StepExecutionResult:
        """执行一次安全单步。

        Args:
            confirm: 是否需要在点击前让用户确认。
            dry_run: 只截图/识别/规划，不点击。

        Returns:
            StepExecutionResult
        """
        result = StepExecutionResult(
            created_at=datetime.now().isoformat(),
        )

        # ---- Step 1: 延迟导入 vision 模块和 planner ----
        try:
            from vision.opencv_vision import OpenCVVisionEngine
            from state_builder import GameStateBuilder
            from planner.factory import create_planner
            from planner.plan_debug import save_plan_debug_image
            from state_debug import save_state_debug_image
        except ImportError as exc:
            result.validation_message = (
                f"依赖缺失: {exc}。请先运行: pip install opencv-python numpy"
            )
            logger.error(result.validation_message)
            return result

        # ---- Step 2: 截图 before ----
        logger.info("=== Step 1: 截取 before 截图 ===")
        from capture import ScreenCapture

        capture = ScreenCapture(game_region=self.calibration.game_region)
        try:
            before_image = capture.capture_region()
            before_screenshot_path = capture.save_screenshot(
                before_image, prefix=f"{STEP_DEBUG_PREFIX}_before"
            )
            result.before_screenshot_path = str(before_screenshot_path)
            logger.info("before 截图已保存: %s", before_screenshot_path)
        except RuntimeError as exc:
            result.validation_message = f"截图失败: {exc}"
            logger.error(result.validation_message)
            return result

        # ---- Step 3: 识别 before（支持 vision mode）----
        logger.info("=== Step 2: 识别 before (vision=%s) ===", self.vision_mode)
        from vision.fallback_engine import VisionFallbackEngine

        fallback_engine = VisionFallbackEngine(
            calibration=self.calibration,
            vision_mode=self.vision_mode,
        )
        before_state, fallback_decision = fallback_engine.build_state(
            before_image,
            planner_probe=True,
            planner_type=self.planner_type,
        )

        result.before_state_status = before_state.status
        result.before_tray = list(before_state.tray)
        result.before_board_tile_count = len(before_state.board_tiles)
        result.before_clickable_count = len(before_state.clickable_tiles)
        result.vision_mode = self.vision_mode
        result.vision_fallback = fallback_decision

        logger.info(
            "before 状态: board=%d, clickable=%d, tray=%s, status=%s",
            result.before_board_tile_count,
            result.before_clickable_count,
            result.before_tray,
            result.before_state_status,
        )

        # ---- Step 4: Planner 推荐 ----
        logger.info(
            "=== Step 3: Planner 推荐 (type=%s) ===", self.planner_type,
        )
        try:
            planner = create_planner(
                self.planner_type,
                runtime_config=self.runtime_config,
            )
        except ValueError as exc:
            result.validation_message = f"Planner 创建失败: {exc}"
            logger.error(result.validation_message)
            return result

        recommendation = planner.choose_move(before_state)

        result.recommendation_status = recommendation.status
        recommendation.vision_source = before_state.vision_source
        recommendation.vision_fallback = fallback_decision

        # 保存 plan debug 图
        plan_debug_path = save_plan_debug_image(
            before_image, before_state, recommendation,
            output_prefix=STEP_DEBUG_PREFIX,
        )
        result.plan_debug_path = str(plan_debug_path)
        logger.info("plan debug 图已保存: %s", plan_debug_path)

        # ---- Step 5: 检查推荐 ----
        if recommendation.status != "ok" or recommendation.tile is None:
            result.validation_message = (
                f"Planner 无推荐: status={recommendation.status}, "
                f"reasons={recommendation.reasons}"
            )
            logger.info(result.validation_message)
            return result

        tile = recommendation.tile
        result.clicked_tile_kind = tile.kind
        result.clicked_image_point = (tile.center_x, tile.center_y)

        # 计算屏幕坐标
        screen_x, screen_y = self.calibration.game_region.image_to_screen_point(
            tile.center_x, tile.center_y,
        )
        result.clicked_screen_point = (screen_x, screen_y)

        # ---- Step 6: 打印推荐摘要 ----
        print("\n===== 推荐摘要 =====")
        print(f"  planner:        {self.planner_type}")
        print(f"  kind:           {tile.kind}")
        print(f"  image point:    ({tile.center_x}, {tile.center_y})")
        print(f"  screen point:   ({screen_x}, {screen_y})")
        print(f"  score:          {recommendation.score:.1f}")
        print(f"  would_clear:    {recommendation.would_clear}")
        print(f"  tray_before:    {recommendation.tray_before}")
        print(f"  tray_after:     {recommendation.tray_after_preview}")
        print(f"\n  reasons:")
        for r in recommendation.reasons:
            print(f"    - {r}")

        # ---- Step 7: dry_run 模式 ----
        if dry_run:
            result.validation_message = "dry run"
            logger.info("dry_run 模式: 不点击，直接返回")
            return result

        # ---- Step 8: 确认 ----
        if confirm:
            print("\n安全提示: 将鼠标移到屏幕左上角可随时中断。")
            user_input = input(
                "\nProceed with this click? [y/N]: "
            ).strip().lower()
            if user_input != "y":
                result.validation_message = "user cancelled"
                result.confirmed = False
                logger.info("用户取消点击")
                return result
            result.confirmed = True
        else:
            result.confirmed = True

        # ---- Step 9: 点击 ----
        logger.info("=== Step 4: 点击 ===")
        from controller import MouseController

        controller = MouseController(game_region=self.calibration.game_region)
        try:
            controller.click_image_point(tile.center_x, tile.center_y)
            logger.info(
                "点击完成，等待 %.2fs 让动画完成",
                STEP_AFTER_CLICK_SLEEP_SECONDS,
            )
            time.sleep(STEP_AFTER_CLICK_SLEEP_SECONDS)
        except Exception as exc:
            result.validation_message = f"点击失败: {exc}"
            result.executed = False
            logger.error(result.validation_message)
            return result

        result.executed = True

        # ---- Step 10: 截图 after ----
        logger.info("=== Step 5: 截取 after 截图 ===")
        try:
            after_image = capture.capture_region()
            after_screenshot_path = capture.save_screenshot(
                after_image, prefix=f"{STEP_DEBUG_PREFIX}_after"
            )
            result.after_screenshot_path = str(after_screenshot_path)
            logger.info("after 截图已保存: %s", after_screenshot_path)
        except RuntimeError as exc:
            result.validation_message = f"after 截图失败: {exc}"
            logger.error(result.validation_message)
            return result

        # ---- Step 11: 识别 after ----
        logger.info("=== Step 6: 识别 after ===")
        after_state, _ = fallback_engine.build_state(after_image)

        result.after_state_status = after_state.status
        result.after_tray = list(after_state.tray)
        result.after_board_tile_count = len(after_state.board_tiles)
        result.after_clickable_count = len(after_state.clickable_tiles)

        logger.info(
            "after 状态: board=%d, clickable=%d, tray=%s, status=%s",
            result.after_board_tile_count,
            result.after_clickable_count,
            result.after_tray,
            result.after_state_status,
        )

        # 保存 after state debug 图
        after_state_debug_path = save_state_debug_image(
            after_image, after_state, self.calibration,
            output_prefix=f"{STEP_DEBUG_PREFIX}_after_state",
        )
        result.after_state_debug_path = str(after_state_debug_path)
        logger.info("after state debug 图已保存: %s", after_state_debug_path)

        # ---- Step 12: 验证变化 ----
        logger.info("=== Step 7: 验证变化 ===")
        changed, reason = has_state_changed(before_state, after_state)
        result.state_changed = changed
        result.validation_message = reason

        if changed:
            logger.info("状态变化验证通过: %s", reason)
        else:
            logger.warning(
                "状态无明显变化，可能原因: 可点击判断误判 / 坐标偏移 / "
                "calibration 失效 / 动画未结束 / 模板识别不稳定"
            )

        # ---- 打印摘要 ----
        print("\n===== 执行结果 =====")
        print(f"  executed:           {result.executed}")
        print(f"  confirmed:          {result.confirmed}")
        print(f"  clicked_tile_kind:  {result.clicked_tile_kind}")
        print(f"  clicked_image_point:{result.clicked_image_point}")
        print(f"  clicked_screen_point:{result.clicked_screen_point}")
        print(f"  before_tray:        {result.before_tray}")
        print(f"  after_tray:         {result.after_tray}")
        print(f"  before_board_count: {result.before_board_tile_count}")
        print(f"  after_board_count:  {result.after_board_tile_count}")
        print(f"  state_changed:      {result.state_changed}")
        print(f"  validation_message: {result.validation_message}")
        print(f"  before_screenshot:  {result.before_screenshot_path}")
        print(f"  after_screenshot:   {result.after_screenshot_path}")
        print(f"  plan_debug:         {result.plan_debug_path}")
        print(f"  after_state_debug:  {result.after_state_debug_path}")

        # ---- Step 13: 道具逻辑 ----
        if self.enable_tools and self.tool_tracker is not None:
            tool_action = self._try_use_tool(result)
            if tool_action is not None:
                from tool_executor import ToolExecutor
                executor = ToolExecutor(
                    calibration=self.calibration,
                    tracker=self.tool_tracker,
                )
                tool_result = executor.execute_tool_action(
                    tool_action,
                    dry_run=self.tool_dry_run,
                )
                result.tool_usage = tool_result

                print(f"\n===== 道具结果 =====")
                print(f"  tool_name:      {tool_result.tool_name}")
                print(f"  executed:       {tool_result.executed}")
                print(f"  dry_run:       {tool_result.dry_run}")
                print(f"  state_changed:  {tool_result.state_changed}")
                print(f"  before_tray:    {tool_result.before_tray}")
                print(f"  after_tray:     {tool_result.after_tray}")
                print(f"  validation_msg: {tool_result.validation_message}")

        return result

    # ------------------------------------------------------------------
    # 道具辅助
    # ------------------------------------------------------------------

    def _try_use_tool(
        self,
        result: StepExecutionResult,
    ) -> "ToolAction | None":
        """根据上一步结果决定是否使用道具。

        Returns:
            ToolAction 或 None。
        """
        from tool_strategy import ToolStrategy

        strategy = ToolStrategy(
            calibration=self.calibration,
            tracker=self.tool_tracker,
        )
        action = strategy.choose_tool_after_step_failure(result)
        if action is not None:
            logger.info(
                "ToolStrategy selected: %s (reason: %s)",
                action.tool_name, action.reason,
            )
        return action
