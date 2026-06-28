"""
auto_player.py — 自动多步循环执行器

基于 StepExecutor 的自动多步循环：连续执行 screenshot → recognize → plan → click → verify，
直到达到 max_steps 或遇到停止条件（无推荐、用户取消、无状态变化、maybe_lost、异常）。
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from config import (
    AUTO_PLAY_DEFAULT_DELAY_SECONDS,
    AUTO_PLAY_DEFAULT_MAX_STEPS,
    AUTO_PLAY_MAX_STEPS_LIMIT,
    AUTO_PLAY_STOP_ON_NO_CHANGE,
    AUTO_PLAY_SUMMARY_PREFIX,
    LOG_DIR,
    PLANNER_DEFAULT_TYPE,
    TOOLS_ENABLED_DEFAULT,
)
from logger import setup_logger
from state import (
    AutoPlaySummary,
    Calibration,
    StepExecutionResult,
)

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# 摘要保存
# ---------------------------------------------------------------------------

def save_auto_play_summary(summary: AutoPlaySummary) -> Path:
    """将 AutoPlaySummary 保存为格式化 JSON。

    保存到 debug/logs/ 目录，文件名带时间戳。
    返回保存路径，并设置 summary.summary_path。
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filename = f"{AUTO_PLAY_SUMMARY_PREFIX}_{ts}.json"
    filepath = LOG_DIR / filename

    data = summary.model_dump()
    filepath.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    summary.summary_path = str(filepath)
    logger.info("AutoPlaySummary 已保存: %s", filepath)
    return filepath


# ---------------------------------------------------------------------------
# AutoPlayer
# ---------------------------------------------------------------------------

class AutoPlayer:
    """自动多步循环执行器。

    循环调用 StepExecutor.run_once()，每步之间等待 delay_seconds。
    遇到停止条件时退出循环并生成摘要。
    """

    def __init__(
        self,
        calibration: Calibration,
        planner_type: str = PLANNER_DEFAULT_TYPE,
        enable_tools: bool = TOOLS_ENABLED_DEFAULT,
        tool_dry_run: bool = False,
        vision_mode: str | None = None,
        preset_name: str | None = None,
        runtime_config: "RuntimeConfig | None" = None,
    ) -> None:
        self.calibration = calibration
        self.planner_type = planner_type
        self.enable_tools = enable_tools
        self.tool_dry_run = tool_dry_run
        self.preset_name = preset_name
        self.runtime_config = runtime_config
        if vision_mode is None:
            from config import VISION_DEFAULT_MODE
            vision_mode = VISION_DEFAULT_MODE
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

    def run(
        self,
        max_steps: int = AUTO_PLAY_DEFAULT_MAX_STEPS,
        confirm_each_step: bool = True,
        delay_seconds: float = AUTO_PLAY_DEFAULT_DELAY_SECONDS,
    ) -> AutoPlaySummary:
        """执行自动多步循环。

        Args:
            max_steps: 最大执行步数。
            confirm_each_step: 是否每步都需要用户确认。
            delay_seconds: 每步之间的额外等待时间。

        Returns:
            AutoPlaySummary
        """
        # ---- 校验 max_steps ----
        if max_steps <= 0:
            logger.warning("max_steps=%d <= 0，不执行任何步骤", max_steps)
            summary = AutoPlaySummary(
                started_at=datetime.now().isoformat(),
                ended_at=datetime.now().isoformat(),
                max_steps=max_steps,
                requested_delay_seconds=delay_seconds,
                confirm_each_step=confirm_each_step,
                stop_reason="invalid_max_steps",
            )
            save_auto_play_summary(summary)
            return summary

        if max_steps > AUTO_PLAY_MAX_STEPS_LIMIT:
            logger.warning(
                "max_steps=%d 超过上限 %d，已截断",
                max_steps, AUTO_PLAY_MAX_STEPS_LIMIT,
            )
            max_steps = AUTO_PLAY_MAX_STEPS_LIMIT

        # ---- 延迟导入 StepExecutor ----
        try:
            from step_executor import StepExecutor
            from tool_strategy import ToolUsageTracker
        except ImportError as exc:
            logger.error("无法导入依赖: %s", exc)
            summary = AutoPlaySummary(
                started_at=datetime.now().isoformat(),
                ended_at=datetime.now().isoformat(),
                max_steps=max_steps,
                requested_delay_seconds=delay_seconds,
                confirm_each_step=confirm_each_step,
                stop_reason="exception",
            )
            save_auto_play_summary(summary)
            return summary

        # ---- 初始化摘要和工具追踪器 ----
        summary = AutoPlaySummary(
            started_at=datetime.now().isoformat(),
            max_steps=max_steps,
            requested_delay_seconds=delay_seconds,
            confirm_each_step=confirm_each_step,
        )

        tool_tracker = ToolUsageTracker() if self.enable_tools else None

        executor = StepExecutor(
            calibration=self.calibration,
            planner_type=self.planner_type,
            enable_tools=self.enable_tools,
            tool_tracker=tool_tracker,
            tool_dry_run=self.tool_dry_run,
            vision_mode=self.vision_mode,
            runtime_config=self.runtime_config,
        )
        stop_reason = "unknown"

        print(f"\n===== 自动多步循环开始 =====")
        print(f"  max_steps:           {max_steps}")
        print(f"  confirm_each_step:   {confirm_each_step}")
        print(f"  delay_seconds:       {delay_seconds}")
        print(f"  stop_on_no_change:   {AUTO_PLAY_STOP_ON_NO_CHANGE}")
        print()
        print("安全提示: 将鼠标移到屏幕左上角可随时中断。")

        # ---- 主循环 ----
        for step_index in range(max_steps):
            step_num = step_index + 1
            print(f"\n{'=' * 40}")
            print(f"  Step {step_num} / {max_steps}")
            print(f"{'=' * 40}")

            try:
                result = executor.run_once(confirm=confirm_each_step)
            except Exception as exc:
                logger.error("Step %d 抛异常: %s", step_num, exc, exc_info=True)
                print(f"\n[错误] Step {step_num} 抛异常: {exc}")
                stop_reason = "exception"
                summary.total_steps_attempted += 1
                # 保存已有摘要后退出
                break

            summary.results.append(result)
            summary.total_steps_attempted += 1

            if result.executed:
                summary.total_steps_executed += 1

            # ---- 打印本步摘要 ----
            print(f"\n  Step {step_num} 结果:")
            print(f"    executed:       {result.executed}")
            print(f"    confirmed:      {result.confirmed}")
            print(f"    tile_kind:      {result.clicked_tile_kind}")
            print(f"    state_changed:  {result.state_changed}")
            print(f"    validation_msg: {result.validation_message}")
            print(f"    before_tray:    {result.before_tray}")
            print(f"    after_tray:     {result.after_tray}")

            # ---- 判断是否停止 ----
            # 注意：推荐状态检查优先于确认状态检查。
            # 当 confirm=False 且无推荐时，confirmed 也是 False，
            # 此时应判定为 no_recommendation 而非 user_cancelled。

            # 检查道具是否恢复了状态（step_executor 内已经触发的道具）
            tool_recovered = (
                self.enable_tools
                and result.tool_usage is not None
                and result.tool_usage.executed
                and not result.tool_usage.dry_run
                and result.tool_usage.state_changed is True
            )

            # 如果 planner 无法推荐且道具已启用但 step_executor 未触发道具，
            # 在 auto_player 层主动尝试使用道具恢复
            needs_tool_recovery = (
                not tool_recovered
                and self.enable_tools
                and tool_tracker is not None
                and result.recommendation_status in (
                    "no_clickable_tiles", "no_safe_move", "maybe_lost",
                )
                and result.tool_usage is None  # step_executor 没有尝试过道具
            )

            if needs_tool_recovery:
                tool_recovered = self._try_tool_recovery(
                    executor, result, tool_tracker,
                )

            # a. 无推荐
            if result.recommendation_status in (
                "no_clickable_tiles", "no_safe_move",
            ):
                if tool_recovered:
                    print(f"\n  [恢复] 道具改变了状态，继续下一步")
                    # 不 break，继续循环
                else:
                    stop_reason = "no_recommendation"
                    print(f"\n  [停止] 无推荐: {result.recommendation_status}")
                    break

            # b. maybe_lost
            elif result.recommendation_status == "maybe_lost":
                if tool_recovered:
                    print(f"\n  [恢复] 道具改变了状态，继续下一步")
                else:
                    stop_reason = "maybe_lost"
                    print(f"\n  [停止] 槽位已满 (maybe_lost)")
                    break

            # c. 用户取消（仅在有推荐但未确认时判定）
            elif not result.executed and not result.confirmed:
                stop_reason = "user_cancelled"
                print(f"\n  [停止] 用户取消")
                break

            # d. 无状态变化
            elif (
                AUTO_PLAY_STOP_ON_NO_CHANGE
                and result.executed
                and result.state_changed is False
            ):
                if tool_recovered:
                    print(f"\n  [恢复] 道具改变了状态，继续下一步")
                else:
                    # 也尝试道具恢复
                    if (
                        self.enable_tools
                        and tool_tracker is not None
                        and result.tool_usage is None
                    ):
                        tool_recovered2 = self._try_tool_recovery(
                            executor, result, tool_tracker,
                        )
                        if tool_recovered2:
                            print(f"\n  [恢复] 道具改变了状态，继续下一步")
                            # 不 break
                        else:
                            stop_reason = "no_state_change"
                            print(f"\n  [停止] 状态无变化: {result.validation_message}")
                            print(f"  可能原因: 可点击判断误判 / 坐标偏移 / calibration 失效 /")
                            print(f"           动画未结束 / 模板识别不稳定")
                            break
                    else:
                        stop_reason = "no_state_change"
                        print(f"\n  [停止] 状态无变化: {result.validation_message}")
                        print(f"  可能原因: 可点击判断误判 / 坐标偏移 / calibration 失效 /")
                        print(f"           动画未结束 / 模板识别不稳定")
                        break

            # ---- 步间等待 ----
            if step_num < max_steps:
                logger.info(
                    "Step %d 完成，等待 %.2fs 后执行下一步",
                    step_num, delay_seconds,
                )
                time.sleep(delay_seconds)

        else:
            # 循环自然跑满 max_steps
            stop_reason = "completed_max_steps"
            print(f"\n  [停止] 已达到最大步数 {max_steps}")

        # ---- 设置最终状态 ----
        if summary.results:
            last_result = summary.results[-1]
            summary.final_status = (
                last_result.after_state_status
                or last_result.before_state_status
            )
            summary.final_tray = (
                last_result.after_tray or last_result.before_tray
            )

        summary.stop_reason = stop_reason
        summary.ended_at = datetime.now().isoformat()

        # ---- Preset / Vision 统计 ----
        summary.preset_name = self.preset_name
        summary.vision_mode = self.vision_mode
        fallback_attempts = 0
        fallback_adoptions = 0
        for r in summary.results:
            if r.vision_fallback:
                if r.vision_fallback.fallback_attempted:
                    fallback_attempts += 1
                if r.vision_fallback.adopted_fallback:
                    fallback_adoptions += 1
        summary.fallback_attempts = fallback_attempts
        summary.fallback_adoptions = fallback_adoptions

        # ---- 道具统计 ----
        if tool_tracker is not None:
            summary.total_tools_attempted = tool_tracker.total_used()
            summary.total_tools_executed = tool_tracker.total_used()
            summary.tool_usage_counts = tool_tracker.to_dict()

        # ---- 保存摘要 ----
        print(f"\n===== 自动多步循环结束 =====")
        print(f"  stop_reason:          {summary.stop_reason}")
        print(f"  total_steps_attempted:{summary.total_steps_attempted}")
        print(f"  total_steps_executed: {summary.total_steps_executed}")
        print(f"  final_status:         {summary.final_status}")
        print(f"  final_tray:           {summary.final_tray}")
        print(f"  vision_mode:          {summary.vision_mode}")
        print(f"  fallback_attempts:    {summary.fallback_attempts}")
        print(f"  fallback_adoptions:   {summary.fallback_adoptions}")
        if summary.tool_usage_counts:
            print(f"  tool_usage_counts:    {summary.tool_usage_counts}")

        save_auto_play_summary(summary)

        print(f"  summary_path:         {summary.summary_path}")

        return summary

    # ------------------------------------------------------------------
    # 道具恢复
    # ------------------------------------------------------------------

    def _try_tool_recovery(
        self,
        executor: "StepExecutor",
        result: "StepExecutionResult",
        tool_tracker: "ToolUsageTracker",
    ) -> bool:
        """当 planner 无法推荐时，主动尝试使用道具恢复局面。

        Args:
            executor: StepExecutor 实例。
            result: 当前步的执行结果。
            tool_tracker: 道具使用追踪器。

        Returns:
            True 如果道具成功改变了状态。
        """
        from tool_strategy import ToolStrategy
        from tool_executor import ToolExecutor

        strategy = ToolStrategy(
            calibration=self.calibration,
            tracker=tool_tracker,
        )

        action = strategy.choose_tool_after_step_failure(result)
        if action is None:
            print(f"\n  [道具] 无可用道具或道具未校准")
            # 检查是否因为未校准
            from tool_controller import ToolController
            controller = ToolController(self.calibration)
            calibrated = controller.list_calibrated_tools()
            if not calibrated:
                print(f"  [道具] 没有任何道具被校准！请运行 python calibrate.py 校准道具按钮。")
            else:
                print(f"  [道具] 已校准道具: {calibrated}，但均已用完或不适用")
            return False

        print(f"\n  [道具恢复] 尝试使用 {action.tool_name}: {action.reason}")

        tool_exec = ToolExecutor(
            calibration=self.calibration,
            tracker=tool_tracker,
        )
        tool_result = tool_exec.execute_tool_action(
            action,
            dry_run=self.tool_dry_run,
        )
        result.tool_usage = tool_result

        print(f"\n===== 道具恢复结果 =====")
        print(f"  tool_name:      {tool_result.tool_name}")
        print(f"  executed:       {tool_result.executed}")
        print(f"  state_changed:  {tool_result.state_changed}")
        print(f"  before_tray:    {tool_result.before_tray}")
        print(f"  after_tray:     {tool_result.after_tray}")
        print(f"  validation_msg: {tool_result.validation_message}")

        recovered = (
            tool_result.executed
            and not tool_result.dry_run
            and tool_result.state_changed is True
        )
        if recovered:
            logger.info("道具恢复成功: %s", tool_result.validation_message)
        else:
            logger.warning("道具恢复失败: %s", tool_result.validation_message)

        return recovered
