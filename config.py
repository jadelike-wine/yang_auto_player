"""
config.py — 全局配置
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# 窗口定位
# ---------------------------------------------------------------------------
WINDOW_TITLE_KEYWORD: str = "微信"

# ---------------------------------------------------------------------------
# 目录
# ---------------------------------------------------------------------------
DEBUG_DIR: Path = Path("debug")
SCREENSHOT_DIR: Path = DEBUG_DIR / "screenshots"
ANNOTATED_DIR: Path = DEBUG_DIR / "annotated"
LOG_DIR: Path = DEBUG_DIR / "logs"

# 确保所有目录在 import 时就存在
for _dir in (DEBUG_DIR, SCREENSHOT_DIR, ANNOTATED_DIR, LOG_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# 默认游戏区域（占位值，后续需要校准）
# ---------------------------------------------------------------------------
GAME_REGION: dict[str, int] = {
    "left": 100,
    "top": 100,
    "width": 500,
    "height": 800,
}

# ---------------------------------------------------------------------------
# 校准
# ---------------------------------------------------------------------------
CALIBRATION_FILE: Path = Path("calibration.json")
FULL_SCREENSHOT_PREFIX: str = "calibration_fullscreen"

# ---------------------------------------------------------------------------
# 模板采集
# ---------------------------------------------------------------------------
TEMPLATE_DIR: Path = Path("templates")

# 以点击点为中心，裁剪 (2*half_size) x (2*half_size) 的模板
DEFAULT_TEMPLATE_HALF_SIZE: int = 22

TILE_KINDS: list[str] = [
    "carrot",
    "grass",
    "bucket",
    "corn",
    "scissors",
    "cabbage",
    "bell",
    "fire",
    "milk",
    "wool",
    "fork",
    "bottle",
    "unknown",
]

# ---------------------------------------------------------------------------
# TBox 视觉智能体 (tbox-check)
# ---------------------------------------------------------------------------
TBOX_ENABLED_DEFAULT: bool = False
TBOX_AUTHORIZATION_ENV: str = "TBOX_AUTHORIZATION"
TBOX_APP_ID_ENV: str = "TBOX_APP_ID"
TBOX_USER_ID_ENV: str = "TBOX_USER_ID"
TBOX_CONVERSATION_ID_ENV: str = "TBOX_CONVERSATION_ID"
TBOX_MAX_IMAGE_WIDTH: int = 900
TBOX_REPORT_PREFIX: str = "tbox_check"
TBOX_RAW_RESPONSE_PREFIX: str = "tbox_raw_response"
TBOX_UPLOAD_IMAGE_PREFIX: str = "tbox_upload"
TBOX_JSON_REPAIR_ATTEMPTS: int = 1
TBOX_ALLOWED_KINDS: list[str] = [
    "carrot",
    "grass",
    "bucket",
    "corn",
    "scissors",
    "cabbage",
    "bell",
    "fire",
    "milk",
    "wool",
    "fork",
    "bottle",
    "unknown",
]

# ---------------------------------------------------------------------------
# OpenCV 识别
# ---------------------------------------------------------------------------
MATCH_THRESHOLD: float = 0.68
TRAY_MATCH_THRESHOLD: float = 0.65
NMS_DISTANCE_PX: int = 22
MIN_TEMPLATE_COUNT_PER_KIND: int = 1
RECOGNITION_DEBUG_PREFIX: str = "recognition"

# ---------------------------------------------------------------------------
# 状态构建
# ---------------------------------------------------------------------------
TRAY_CAPACITY: int = 7
COVER_CENTER_RADIUS_RATIO: float = 0.35
COVER_OVERLAP_RATIO: float = 0.18
CLICKABLE_MIN_CONFIDENCE: float = 0.70
STATE_DEBUG_PREFIX: str = "state"

# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------
PLANNER_DEBUG_PREFIX: str = "plan"
PLANNER_DEFAULT_TYPE: str = "basic"

# 加分项
SCORE_IMMEDIATE_MATCH: float = 120       # 槽位已有 2 个同类，点击可三消
SCORE_PAIR_IN_TRAY: float = 70           # （预留，当前未使用）
SCORE_SINGLE_IN_TRAY: float = 35         # 槽位已有 1 个同类
SCORE_VISIBLE_SAME_KIND: float = 8       # 可点击区每张同类牌加分
SCORE_HIGH_CONFIDENCE_BONUS: float = 10  # 置信度 >= 0.90 加分

# 惩罚项
PENALTY_NEW_KIND: float = 25             # 引入新图案到槽位
PENALTY_LOW_EMPTY_SLOTS: float = 80      # 槽位剩余少且不能三消
PENALTY_TRAY_DIVERSITY: float = 12       # 按 move 后 diversity 乘算
PENALTY_MAYBE_LOST: float = 9999         # move 导致 overflow

# 阈值
SAFE_EMPTY_SLOTS_THRESHOLD: int = 2      # 低于此值时非三消操作受重罚

# ---------------------------------------------------------------------------
# 安全 / 运行参数
# ---------------------------------------------------------------------------
CLICK_PAUSE_SECONDS: float = 0.15
AFTER_CLICK_SLEEP_SECONDS: float = 0.35
ENABLE_FAILSAFE: bool = True

# ---------------------------------------------------------------------------
# 单步执行 (step-once)
# ---------------------------------------------------------------------------
STEP_DEBUG_PREFIX: str = "step"
STEP_CONFIRM_REQUIRED: bool = True
STEP_AFTER_CLICK_SLEEP_SECONDS: float = 0.45
STATE_CHANGE_MIN_TILE_DELTA: int = 1

# ---------------------------------------------------------------------------
# 自动多步循环 (auto-play)
# ---------------------------------------------------------------------------
AUTO_PLAY_DEFAULT_MAX_STEPS: int = 20
AUTO_PLAY_MAX_STEPS_LIMIT: int = 300
AUTO_PLAY_DEFAULT_DELAY_SECONDS: float = 0.25
AUTO_PLAY_STOP_ON_NO_CHANGE: bool = True
AUTO_PLAY_SUMMARY_PREFIX: str = "auto_play"

# ---------------------------------------------------------------------------
# Beam Search Planner
# ---------------------------------------------------------------------------
BEAM_SEARCH_DEPTH: int = 4
BEAM_SEARCH_WIDTH: int = 20
BEAM_SEARCH_MAX_BRANCHES: int = 40

BEAM_SCORE_CLEAR: float = 160
BEAM_SCORE_PAIR: float = 60
BEAM_SCORE_SINGLE: float = 15
BEAM_SCORE_EMPTY_SLOT: float = 18
BEAM_SCORE_REMAINING_CLICKABLE: float = 2

BEAM_PENALTY_DIVERSITY: float = 20
BEAM_PENALTY_TRAY_SIZE: float = 12
BEAM_PENALTY_NEW_KIND: float = 20
BEAM_PENALTY_OVERFLOW: float = 10000
BEAM_PENALTY_DEAD_END: float = 500

BEAM_MIN_ACCEPTABLE_SCORE: float = -500

# ---------------------------------------------------------------------------
# 失败诊断 (diagnose)
# ---------------------------------------------------------------------------
DIAGNOSIS_REPORT_PREFIX: str = "diagnosis"
DIAGNOSIS_TILE_COUNT_SWING_THRESHOLD: int = 6
DIAGNOSIS_CLICKABLE_COUNT_SWING_THRESHOLD: int = 5
DIAGNOSIS_NO_CHANGE_LIMIT: int = 1
DIAGNOSIS_MAYBE_LOST_TRAY_SIZE: int = 7

# ---------------------------------------------------------------------------
# 道具按钮 (tools)
# ---------------------------------------------------------------------------
TOOLS_ENABLED_DEFAULT: bool = False
TOOL_AFTER_CLICK_SLEEP_SECONDS: float = 0.7
TOOL_MAX_UNDO_PER_RUN: int = 2
TOOL_MAX_SHUFFLE_PER_RUN: int = 1
TOOL_MAX_REMOVE_PER_RUN: int = 1
TOOL_MAX_TOTAL_PER_RUN: int = 3
TOOL_USE_ON_NO_RECOMMENDATION: bool = True
TOOL_USE_ON_NO_STATE_CHANGE: bool = True
TOOL_USE_ON_MAYBE_LOST: bool = True
TOOL_DEBUG_PREFIX: str = "tool"

# ---------------------------------------------------------------------------
# Vision / TBox 兜底
# ---------------------------------------------------------------------------
VISION_DEFAULT_MODE: str = "opencv"
VALID_VISION_MODES: list[str] = ["opencv", "tbox-fallback"]

TBOX_FALLBACK_ENABLED_DEFAULT: bool = False
TBOX_FALLBACK_MIN_OPENCV_CLICKABLE: int = 1
TBOX_FALLBACK_MIN_OPENCV_BOARD_TILES: int = 3
TBOX_FALLBACK_TRIGGER_ON_MAYBE_LOST: bool = True
TBOX_FALLBACK_TRIGGER_ON_NO_RECOMMENDATION: bool = True
TBOX_FALLBACK_MIN_TBOX_CONFIDENCE: float = 0.55
TBOX_FALLBACK_MAX_CLICKABLE_TILES: int = 60

TBOX_FALLBACK_REPORT_PREFIX: str = "tbox_fallback"

# ---------------------------------------------------------------------------
# HTML 回放报告 (replay)
# ---------------------------------------------------------------------------
REPLAY_REPORT_PREFIX: str = "replay"
REPLAY_THUMBNAIL_MAX_WIDTH: int = 420
REPLAY_AUTO_GENERATE_DEFAULT: bool = False
