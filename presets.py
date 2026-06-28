"""
presets.py — 配置预设

safe / balanced / aggressive 三档预设，影响识别、planner、beam、道具、fallback。
"""

from __future__ import annotations

from config import (
    BEAM_MIN_ACCEPTABLE_SCORE,
    BEAM_PENALTY_DIVERSITY,
    BEAM_SEARCH_DEPTH,
    BEAM_SEARCH_WIDTH,
    CLICKABLE_MIN_CONFIDENCE,
    COVER_OVERLAP_RATIO,
    MATCH_THRESHOLD,
    PENALTY_LOW_EMPTY_SLOTS,
    PENALTY_NEW_KIND,
    TBOX_FALLBACK_MIN_TBOX_CONFIDENCE,
    TOOL_MAX_TOTAL_PER_RUN,
    TRAY_MATCH_THRESHOLD,
)
from logger import setup_logger

logger = setup_logger(__name__)

VALID_PRESETS = ["safe", "balanced", "aggressive"]

PRESETS: dict[str, dict[str, float | int | str]] = {
    "balanced": {
        "MATCH_THRESHOLD": MATCH_THRESHOLD,
        "TRAY_MATCH_THRESHOLD": TRAY_MATCH_THRESHOLD,
        "CLICKABLE_MIN_CONFIDENCE": CLICKABLE_MIN_CONFIDENCE,
        "COVER_OVERLAP_RATIO": COVER_OVERLAP_RATIO,
        "PENALTY_NEW_KIND": PENALTY_NEW_KIND,
        "PENALTY_LOW_EMPTY_SLOTS": PENALTY_LOW_EMPTY_SLOTS,
        "BEAM_SEARCH_DEPTH": BEAM_SEARCH_DEPTH,
        "BEAM_SEARCH_WIDTH": BEAM_SEARCH_WIDTH,
        "BEAM_PENALTY_DIVERSITY": BEAM_PENALTY_DIVERSITY,
        "BEAM_MIN_ACCEPTABLE_SCORE": BEAM_MIN_ACCEPTABLE_SCORE,
        "TOOL_MAX_TOTAL_PER_RUN": TOOL_MAX_TOTAL_PER_RUN,
        "TBOX_FALLBACK_MIN_TBOX_CONFIDENCE": TBOX_FALLBACK_MIN_TBOX_CONFIDENCE,
    },
    "safe": {
        "MATCH_THRESHOLD": 0.68,
        "TRAY_MATCH_THRESHOLD": 0.65,
        "CLICKABLE_MIN_CONFIDENCE": 0.60,
        "COVER_OVERLAP_RATIO": 0.15,
        "PENALTY_NEW_KIND": 35,
        "PENALTY_LOW_EMPTY_SLOTS": 100,
        "BEAM_SEARCH_DEPTH": 3,
        "BEAM_SEARCH_WIDTH": 15,
        "BEAM_PENALTY_DIVERSITY": 25,
        "BEAM_MIN_ACCEPTABLE_SCORE": -300,
        "TOOL_MAX_TOTAL_PER_RUN": 2,
        "TBOX_FALLBACK_MIN_TBOX_CONFIDENCE": 0.65,
    },
    "aggressive": {
        "MATCH_THRESHOLD": 0.62,
        "TRAY_MATCH_THRESHOLD": 0.58,
        "CLICKABLE_MIN_CONFIDENCE": 0.55,
        "COVER_OVERLAP_RATIO": 0.20,
        "PENALTY_NEW_KIND": 20,
        "PENALTY_LOW_EMPTY_SLOTS": 60,
        "BEAM_SEARCH_DEPTH": 5,
        "BEAM_SEARCH_WIDTH": 25,
        "BEAM_PENALTY_DIVERSITY": 15,
        "BEAM_MIN_ACCEPTABLE_SCORE": -700,
        "TOOL_MAX_TOTAL_PER_RUN": 4,
        "TBOX_FALLBACK_MIN_TBOX_CONFIDENCE": 0.50,
    },
}


class RuntimeConfig:
    """运行时配置，基于 preset 覆盖默认值。"""

    def __init__(self, preset_name: str = "balanced") -> None:
        if preset_name not in VALID_PRESETS:
            raise ValueError(
                f"Unknown preset: '{preset_name}'. "
                f"Valid presets: {VALID_PRESETS}"
            )
        self.preset_name = preset_name
        self._values = dict(PRESETS[preset_name])
        logger.info("RuntimeConfig loaded preset: %s", preset_name)

    def get(self, name: str, default=None):
        return self._values.get(name, default)

    def as_dict(self) -> dict:
        return dict(self._values)

    def __repr__(self) -> str:
        return f"RuntimeConfig(preset={self.preset_name})"


def load_preset(preset_name: str) -> RuntimeConfig:
    """加载指定 preset。"""
    return RuntimeConfig(preset_name)
