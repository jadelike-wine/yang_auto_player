"""
capture.py — 窗口查找与截图
"""

from datetime import datetime
from pathlib import Path

import pyautogui
import pygetwindow as gw
from PIL import Image

from calibration_io import load_calibration
from config import GAME_REGION, SCREENSHOT_DIR, WINDOW_TITLE_KEYWORD
from logger import setup_logger
from state import GameRegion, WindowInfo

logger = setup_logger(__name__)


def _resolve_game_region(explicit: GameRegion | None) -> tuple[GameRegion | None, str]:
    """解析 game_region 来源优先级。

    1. 显式传入
    2. calibration.json
    3. config.GAME_REGION 默认值

    返回 (GameRegion | None, source_description)。
    """
    if explicit is not None:
        return explicit, "explicit"

    cal = load_calibration()
    if cal is not None:
        logger.info("使用 calibration.json 中的 game_region")
        return cal.game_region, "calibration"

    default = GameRegion(**GAME_REGION)
    logger.info("使用 config.GAME_REGION 默认值")
    return default, "config_default"


class ScreenCapture:
    """负责窗口查找、区域截图及文件保存。"""

    def __init__(self, game_region: GameRegion | None = None) -> None:
        self.game_region, self._region_source = _resolve_game_region(game_region)
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        logger.debug(
            "ScreenCapture 初始化完成 (来源: %s)，截图目录: %s",
            self._region_source, SCREENSHOT_DIR,
        )

    # ------------------------------------------------------------------
    # 窗口查找
    # ------------------------------------------------------------------
    def find_window(self, keyword: str = WINDOW_TITLE_KEYWORD) -> WindowInfo | None:
        """查找标题包含 *keyword* 的窗口。

        如果找到多个，优先返回第一个可见且尺寸大于 100×100 的窗口。
        找不到时返回 None，不抛异常。
        """
        try:
            all_windows = gw.getAllWindows()
        except Exception as exc:  # noqa: BLE001
            logger.error("获取窗口列表失败: %s", exc)
            return None

        candidates: list[WindowInfo] = []
        for win in all_windows:
            if keyword in (win.title or ""):
                candidates.append(
                    WindowInfo(
                        title=win.title,
                        left=win.left,
                        top=win.top,
                        width=win.width,
                        height=win.height,
                    )
                )

        if not candidates:
            logger.warning("未找到标题包含 '%s' 的窗口", keyword)
            return None

        # 优先返回可见且尺寸足够大的窗口
        for info in candidates:
            if info.width > 100 and info.height > 100:
                logger.info("找到目标窗口: %s", info.title)
                return info

        # 退而求其次，返回第一个
        logger.info("未找到尺寸足够的窗口，返回第一个匹配项: %s", candidates[0].title)
        return candidates[0]

    # ------------------------------------------------------------------
    # 截图
    # ------------------------------------------------------------------
    def capture_region(self, region: GameRegion | None = None) -> Image.Image:
        """截取指定区域的屏幕截图，返回 PIL Image。"""
        target_region = region or self.game_region
        if target_region is None:
            raise ValueError("未提供截图区域 (GameRegion)，无法截图。")

        pyautogui_region = target_region.to_pyautogui_region()
        logger.debug("截图区域: %s", pyautogui_region)

        try:
            image: Image.Image = pyautogui.screenshot(region=pyautogui_region)
        except Exception as exc:
            logger.error("截图失败: %s", exc)
            raise RuntimeError(f"截图失败: {exc}") from exc

        logger.info("截图成功，尺寸: %dx%d", image.width, image.height)
        return image

    # ------------------------------------------------------------------
    # 保存
    # ------------------------------------------------------------------
    def save_screenshot(self, image: Image.Image, prefix: str = "frame") -> Path:
        """将截图保存到 debug/screenshots/，文件名带时间戳。"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
        filename = f"{prefix}_{timestamp}.png"
        filepath = SCREENSHOT_DIR / filename

        image.save(str(filepath))
        logger.info("截图已保存: %s", filepath)
        return filepath

    def capture_and_save(self, prefix: str = "frame") -> Path:
        """截图并保存，返回保存路径。"""
        image = self.capture_region()
        return self.save_screenshot(image, prefix=prefix)
