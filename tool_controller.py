"""
tool_controller.py — 道具按钮控制器

读取 calibration.json 中的 undo/shuffle/remove 按钮坐标，
验证并在 game_region 范围内点击。
"""

from __future__ import annotations

import time
from datetime import datetime

from config import (
    TOOL_AFTER_CLICK_SLEEP_SECONDS,
    TOOL_DEBUG_PREFIX,
)
from logger import setup_logger
from state import Calibration, ToolAction

logger = setup_logger(__name__)

_VALID_TOOLS = {"undo", "shuffle", "remove"}

_TOOL_ATTR_MAP = {
    "undo": "undo_button",
    "shuffle": "shuffle_button",
    "remove": "remove_button",
}


class ToolController:
    """道具按钮控制器。

    从 calibration.json 读取按钮坐标，验证并在 game_region 内点击。
    """

    def __init__(self, calibration: Calibration) -> None:
        self.calibration = calibration

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    def get_tool_point(self, tool_name: str) -> tuple[int, int] | None:
        """获取道具按钮的 game_region 内坐标。

        Args:
            tool_name: "undo"、"shuffle" 或 "remove"。

        Returns:
            (x, y) 图片内坐标，未校准返回 None。
        """
        if tool_name not in _VALID_TOOLS:
            logger.warning("未知道具: %s", tool_name)
            return None

        attr_name = _TOOL_ATTR_MAP[tool_name]
        point: tuple[int, int] | None = getattr(
            self.calibration, attr_name, None,
        )
        return point

    def is_tool_calibrated(self, tool_name: str) -> bool:
        """检查道具按钮是否已校准。"""
        return self.get_tool_point(tool_name) is not None

    def list_calibrated_tools(self) -> list[str]:
        """返回已校准的道具名称列表。"""
        return [
            name for name in _VALID_TOOLS
            if self.is_tool_calibrated(name)
        ]

    # ------------------------------------------------------------------
    # 验证
    # ------------------------------------------------------------------

    def validate_tool_point(self, tool_name: str) -> tuple[int, int]:
        """验证道具按钮坐标。

        Args:
            tool_name: 道具名称。

        Returns:
            (x, y) 图片内坐标。

        Raises:
            ValueError: 未校准或坐标超出 game_region。
        """
        if tool_name not in _VALID_TOOLS:
            raise ValueError(f"Unknown tool: '{tool_name}'")

        point = self.get_tool_point(tool_name)
        if point is None:
            raise ValueError(
                f"Tool button '{tool_name}' is not calibrated. "
                f"Run 'python calibrate.py' to set it."
            )

        x, y = point
        gr = self.calibration.game_region
        if x < 0 or x >= gr.width:
            raise ValueError(
                f"Tool '{tool_name}' x={x} out of game_region "
                f"width [0, {gr.width})"
            )
        if y < 0 or y >= gr.height:
            raise ValueError(
                f"Tool '{tool_name}' y={y} out of game_region "
                f"height [0, {gr.height})"
            )

        return point

    # ------------------------------------------------------------------
    # 点击
    # ------------------------------------------------------------------

    def click_tool(
        self,
        tool_name: str,
        dry_run: bool = False,
    ) -> ToolAction:
        """点击道具按钮。

        Args:
            tool_name: 道具名称。
            dry_run: True 则只返回动作，不点击。

        Returns:
            ToolAction

        Raises:
            ValueError: 未校准或坐标无效。
        """
        image_point = self.validate_tool_point(tool_name)
        screen_point = self.calibration.game_region.image_to_screen_point(
            image_point[0], image_point[1],
        )

        action = ToolAction(
            tool_name=tool_name,
            reason=f"clicking {tool_name} button",
            image_point=image_point,
            screen_point=screen_point,
            dry_run=dry_run,
        )

        logger.info(
            "Tool action: %s at image=%s screen=%s dry_run=%s",
            tool_name, image_point, screen_point, dry_run,
        )

        if dry_run:
            logger.info("dry_run: skipping actual click")
            return action

        from controller import MouseController
        controller = MouseController(game_region=self.calibration.game_region)
        controller.click_image_point(image_point[0], image_point[1])

        logger.info(
            "Tool '%s' clicked, sleeping %.2fs",
            tool_name, TOOL_AFTER_CLICK_SLEEP_SECONDS,
        )
        time.sleep(TOOL_AFTER_CLICK_SLEEP_SECONDS)

        return action
