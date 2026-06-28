"""
controller.py — 鼠标控制
"""

import time

import pyautogui

from config import AFTER_CLICK_SLEEP_SECONDS, CLICK_PAUSE_SECONDS, ENABLE_FAILSAFE
from logger import setup_logger
from state import GameRegion

logger = setup_logger(__name__)


class MouseController:
    """封装鼠标点击与移动，内置安全检查。"""

    def __init__(self, game_region: GameRegion) -> None:
        self.game_region = game_region

        pyautogui.PAUSE = CLICK_PAUSE_SECONDS
        pyautogui.FAILSAFE = ENABLE_FAILSAFE

        logger.debug(
            "MouseController 初始化: PAUSE=%.2fs, FAILSAFE=%s",
            CLICK_PAUSE_SECONDS,
            ENABLE_FAILSAFE,
        )

    # ------------------------------------------------------------------
    # 坐标转换
    # ------------------------------------------------------------------
    def image_to_screen_point(self, x: int, y: int) -> tuple[int, int]:
        """将截图内坐标转换为屏幕绝对坐标。"""
        return self.game_region.image_to_screen_point(x, y)

    # ------------------------------------------------------------------
    # 边界检查
    # ------------------------------------------------------------------
    def _validate_image_point(self, x: int, y: int) -> None:
        """检查截图内坐标是否在 GameRegion 范围内。"""
        if x < 0 or x >= self.game_region.width:
            raise ValueError(
                f"x={x} 超出 GameRegion 宽度范围 [0, {self.game_region.width})"
            )
        if y < 0 or y >= self.game_region.height:
            raise ValueError(
                f"y={y} 超出 GameRegion 高度范围 [0, {self.game_region.height})"
            )

    # ------------------------------------------------------------------
    # 点击
    # ------------------------------------------------------------------
    def click_screen(self, x: int, y: int) -> None:
        """点击屏幕绝对坐标 (x, y)。"""
        logger.info("点击屏幕坐标: (%d, %d)", x, y)
        pyautogui.click(x=x, y=y)
        time.sleep(AFTER_CLICK_SLEEP_SECONDS)
        logger.debug("点击完成，已等待 %.2fs", AFTER_CLICK_SLEEP_SECONDS)

    def click_image_point(self, x: int, y: int) -> None:
        """将截图内坐标转换为屏幕坐标后点击。

        Args:
            x: 截图内横坐标
            y: 截图内纵坐标

        Raises:
            ValueError: 坐标超出 GameRegion 范围时抛出
        """
        self._validate_image_point(x, y)
        screen_x, screen_y = self.image_to_screen_point(x, y)
        logger.info(
            "截图坐标 (%d, %d) -> 屏幕坐标 (%d, %d)", x, y, screen_x, screen_y
        )
        self.click_screen(screen_x, screen_y)

    # ------------------------------------------------------------------
    # 移动
    # ------------------------------------------------------------------
    def move_to_image_point(self, x: int, y: int) -> None:
        """移动鼠标到截图内坐标对应的屏幕位置（不点击）。"""
        self._validate_image_point(x, y)
        screen_x, screen_y = self.image_to_screen_point(x, y)
        logger.info(
            "移动鼠标: 截图坐标 (%d, %d) -> 屏幕坐标 (%d, %d)",
            x, y, screen_x, screen_y,
        )
        pyautogui.moveTo(x=screen_x, y=screen_y)
