"""
tool_strategy.py — 道具使用策略

根据 StepExecutionResult 决定是否使用道具，以及使用哪个道具。
"""

from __future__ import annotations

from config import (
    TOOL_MAX_REMOVE_PER_RUN,
    TOOL_MAX_SHUFFLE_PER_RUN,
    TOOL_MAX_TOTAL_PER_RUN,
    TOOL_MAX_UNDO_PER_RUN,
    TOOL_USE_ON_MAYBE_LOST,
    TOOL_USE_ON_NO_RECOMMENDATION,
    TOOL_USE_ON_NO_STATE_CHANGE,
)
from logger import setup_logger
from state import Calibration, StepExecutionResult, ToolAction

logger = setup_logger(__name__)


class ToolUsageTracker:
    """追踪道具使用次数。"""

    def __init__(self, runtime_config: "RuntimeConfig | None" = None) -> None:
        self.runtime_config = runtime_config
        self.undo_used: int = 0
        self.shuffle_used: int = 0
        self.remove_used: int = 0

    def _get(self, name: str, default=None):
        if self.runtime_config:
            return self.runtime_config.get(name, default)
        return default

    def total_used(self) -> int:
        return self.undo_used + self.shuffle_used + self.remove_used

    def can_use(self, tool_name: str) -> bool:
        """检查是否还能使用该道具。"""
        max_total = self._get("TOOL_MAX_TOTAL_PER_RUN", TOOL_MAX_TOTAL_PER_RUN)
        if self.total_used() >= max_total:
            return False
        if tool_name == "undo":
            return self.undo_used < self._get("TOOL_MAX_UNDO_PER_RUN", TOOL_MAX_UNDO_PER_RUN)
        if tool_name == "shuffle":
            return self.shuffle_used < self._get("TOOL_MAX_SHUFFLE_PER_RUN", TOOL_MAX_SHUFFLE_PER_RUN)
        if tool_name == "remove":
            return self.remove_used < self._get("TOOL_MAX_REMOVE_PER_RUN", TOOL_MAX_REMOVE_PER_RUN)
        return False

    def record(self, tool_name: str) -> None:
        """记录一次使用。"""
        if tool_name == "undo":
            self.undo_used += 1
        elif tool_name == "shuffle":
            self.shuffle_used += 1
        elif tool_name == "remove":
            self.remove_used += 1

    def to_dict(self) -> dict[str, int]:
        return {
            "undo": self.undo_used,
            "shuffle": self.shuffle_used,
            "remove": self.remove_used,
        }


class ToolStrategy:
    """根据上一步结果决定下一步是否使用道具。"""

    def __init__(
        self,
        calibration: Calibration,
        tracker: ToolUsageTracker | None = None,
    ) -> None:
        self.calibration = calibration
        self.tracker = tracker or ToolUsageTracker()

        from tool_controller import ToolController
        self._controller = ToolController(calibration)

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------

    def choose_tool_after_step_failure(
        self,
        result: StepExecutionResult,
    ) -> ToolAction | None:
        """根据上一步结果选择道具。

        Args:
            result: 上一步的执行结果。

        Returns:
            ToolAction 或 None（无可用道具）。
        """
        rec_status = result.recommendation_status
        executed = result.executed
        state_changed = result.state_changed
        before_tray = result.before_tray or []
        after_tray = result.after_tray

        # 1. maybe_lost → 优先 remove，其次 shuffle，其次 undo
        if TOOL_USE_ON_MAYBE_LOST and rec_status == "maybe_lost":
            tool = self._try_tool("remove")
            if tool:
                return tool
            tool = self._try_tool("shuffle")
            if tool:
                return tool
            tool = self._try_tool("undo")
            if tool:
                return tool
            logger.info("maybe_lost: no tool available")
            return None

        # 2. no_recommendation → 优先 shuffle，其次 remove，其次 undo
        if TOOL_USE_ON_NO_RECOMMENDATION and rec_status in (
            "no_clickable_tiles", "no_safe_move",
        ):
            tool = self._try_tool("shuffle")
            if tool:
                return tool
            tool = self._try_tool("remove")
            if tool:
                return tool
            tool = self._try_tool("undo")
            if tool:
                return tool
            logger.info("no_recommendation: no tool available")
            return None

        # 3. no_state_change → 优先 undo，其次 shuffle
        if (
            TOOL_USE_ON_NO_STATE_CHANGE
            and executed
            and state_changed is False
        ):
            tool = self._try_tool("undo")
            if tool:
                return tool
            tool = self._try_tool("shuffle")
            if tool:
                return tool
            logger.info("no_state_change: no tool available")
            return None

        # 4. tray >= 6 → 优先 remove
        tray_len = len(after_tray) if after_tray else len(before_tray)
        if tray_len >= 6:
            tool = self._try_tool("remove")
            if tool:
                return tool
            logger.info("tray >= 6: no remove available")
            return None

        return None

    # ------------------------------------------------------------------
    # 辅助
    # ------------------------------------------------------------------

    def _try_tool(self, tool_name: str) -> ToolAction | None:
        """尝试选择某个道具。

        检查：已校准、还有次数。
        """
        if not self._controller.is_tool_calibrated(tool_name):
            return None
        if not self.tracker.can_use(tool_name):
            return None

        point = self._controller.get_tool_point(tool_name)
        if point is None:
            return None

        return ToolAction(
            tool_name=tool_name,
            reason=f"auto-select {tool_name} based on step result",
            image_point=point,
        )
