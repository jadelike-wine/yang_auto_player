"""
state.py — 数据模型
"""

from pydantic import BaseModel


class WindowInfo(BaseModel):
    """描述一个已发现的窗口。"""

    title: str
    left: int
    top: int
    width: int
    height: int


class GameRegion(BaseModel):
    """描述屏幕上的一个矩形游戏区域。"""

    left: int
    top: int
    width: int
    height: int

    def to_pyautogui_region(self) -> tuple[int, int, int, int]:
        """返回 pyautogui.screenshot(region=...) 所需的四元组。

        pyautogui 接受 (left, top, width, height)。
        """
        return (self.left, self.top, self.width, self.height)

    def image_to_screen_point(self, x: int, y: int) -> tuple[int, int]:
        """将截图内的像素坐标转换为屏幕绝对坐标。

        Args:
            x: 截图内横坐标（像素）
            y: 截图内纵坐标（像素）

        Returns:
            (screen_x, screen_y)
        """
        return (self.left + x, self.top + y)


class Calibration(BaseModel):
    """完整的校准数据。

    * game_region  — 屏幕绝对坐标
    * board_region  — 相对于 game_region 左上角的图片内坐标
    * tray_region   — 相对于 game_region 左上角的图片内坐标
    * undo_button / shuffle_button / remove_button — 相对于 game_region 的图片内坐标
    * created_at   — 校准时间戳（ISO-8601）
    """

    game_region: GameRegion
    board_region: GameRegion
    tray_region: GameRegion
    undo_button: tuple[int, int] | None = None
    shuffle_button: tuple[int, int] | None = None
    remove_button: tuple[int, int] | None = None
    created_at: str = ""


class DetectedTile(BaseModel):
    """一张被识别出的牌。

    * x/y/w/h 坐标和尺寸均为 game_region 图片内坐标。
    * confidence 是模板匹配得分。
    * source 为 "board" 或 "tray"。
    """

    id: str
    kind: str
    x: int
    y: int
    w: int
    h: int
    confidence: float
    source: str  # "board" or "tray"


class BoardRecognition(BaseModel):
    """一次完整的画面识别结果。"""

    board_tiles: list[DetectedTile] = []
    tray_tiles: list[DetectedTile] = []
    image_width: int = 0
    image_height: int = 0
    created_at: str = ""


class GameTile(BaseModel):
    """一张带有可点击判断的牌。

    坐标均为 game_region 图片内坐标。
    """

    id: str
    kind: str
    x: int
    y: int
    w: int
    h: int
    center_x: int
    center_y: int
    confidence: float
    clickable: bool
    blocked_reason: str | None = None
    source_detection_id: str | None = None


class VisionFallbackDecision(BaseModel):
    """TBox 兜底决策记录。"""

    vision_mode: str = "opencv"
    used_fallback: bool = False
    fallback_attempted: bool = False
    fallback_reason: str | None = None
    adopted_fallback: bool = False
    opencv_status: str | None = None
    opencv_board_tile_count: int | None = None
    opencv_clickable_count: int | None = None
    opencv_tray: list[str] | None = None
    tbox_status: str | None = None
    tbox_clickable_count: int | None = None
    tbox_tray: list[str] | None = None
    notes: list[str] = []
    report_path: str | None = None
    created_at: str = ""


class GameState(BaseModel):
    """一次完整的游戏状态。"""

    board_tiles: list[GameTile] = []
    clickable_tiles: list[GameTile] = []
    tray: list[str] = []
    tray_tiles: list[GameTile] = []
    empty_slots: int = 0
    status: str = "unknown"  # "playing", "maybe_lost", "unknown"
    image_width: int = 0
    image_height: int = 0
    created_at: str = ""
    vision_source: str | None = None
    vision_fallback: VisionFallbackDecision | None = None


class MoveScoreDetail(BaseModel):
    """一项打分明细。"""

    name: str
    value: float
    reason: str


class BeamStep(BaseModel):
    """Beam Search 路径中的一步。"""

    tile_id: str
    kind: str
    center_x: int
    center_y: int
    score_delta: float
    tray_after: list[str]
    would_clear: bool


class BeamPath(BaseModel):
    """Beam Search 中的一条完整路径。"""

    steps: list[BeamStep] = []
    total_score: float = 0.0
    final_tray: list[str] = []
    final_remaining_tile_ids: list[str] = []
    is_dead: bool = False
    reason: str | None = None


class MoveRecommendation(BaseModel):
    """Planner 给出的下一步推荐。

    * tile 为 None 时表示没有推荐（无牌可点或已输）。
    * tray_after_preview 是模拟点击后的槽位结果。
    * would_clear 表示这一步是否会触发三消。
    * planner_type / beam_path / candidate_count / searched_depth 为 Beam Search 扩展字段。
    """

    tile: GameTile | None = None
    score: float = 0.0
    reasons: list[str] = []
    score_details: list[MoveScoreDetail] = []
    status: str = "ok"  # "ok", "no_clickable_tiles", "maybe_lost", "no_safe_move"
    tray_before: list[str] = []
    tray_after_preview: list[str] | None = None
    would_clear: bool = False
    created_at: str = ""
    planner_type: str | None = None
    beam_path: BeamPath | None = None
    candidate_count: int | None = None
    searched_depth: int | None = None
    vision_source: str | None = None
    vision_fallback: VisionFallbackDecision | None = None


class ToolAction(BaseModel):
    """一次道具使用的意图。"""

    tool_name: str  # "undo", "shuffle", "remove"
    reason: str
    image_point: tuple[int, int]
    screen_point: tuple[int, int] | None = None
    dry_run: bool = False


class ToolUsageResult(BaseModel):
    """一次道具使用的完整结果。"""

    attempted: bool = False
    executed: bool = False
    tool_name: str | None = None
    reason: str | None = None
    dry_run: bool = False
    before_tray: list[str] | None = None
    after_tray: list[str] | None = None
    before_status: str | None = None
    after_status: str | None = None
    before_board_tile_count: int | None = None
    after_board_tile_count: int | None = None
    state_changed: bool | None = None
    validation_message: str = ""
    screenshot_before_path: str | None = None
    screenshot_after_path: str | None = None
    debug_path: str | None = None
    created_at: str = ""


class StepExecutionResult(BaseModel):
    """单次 step-once 执行的完整结果。"""

    executed: bool = False
    confirmed: bool = False
    before_state_status: str = "unknown"
    after_state_status: str | None = None
    recommendation_status: str = "ok"
    clicked_tile_kind: str | None = None
    clicked_image_point: tuple[int, int] | None = None
    clicked_screen_point: tuple[int, int] | None = None
    before_tray: list[str] = []
    after_tray: list[str] | None = None
    before_board_tile_count: int = 0
    after_board_tile_count: int | None = None
    before_clickable_count: int = 0
    after_clickable_count: int | None = None
    state_changed: bool | None = None
    validation_message: str = ""
    before_screenshot_path: str | None = None
    after_screenshot_path: str | None = None
    plan_debug_path: str | None = None
    after_state_debug_path: str | None = None
    created_at: str = ""
    tool_usage: ToolUsageResult | None = None
    vision_mode: str | None = None
    vision_fallback: VisionFallbackDecision | None = None


class AutoPlaySummary(BaseModel):
    """一次 auto-play 运行的完整摘要。"""

    started_at: str = ""
    ended_at: str | None = None
    max_steps: int = 0
    requested_delay_seconds: float = 0.0
    confirm_each_step: bool = True
    total_steps_attempted: int = 0
    total_steps_executed: int = 0
    stop_reason: str = "unknown"
    final_status: str | None = None
    final_tray: list[str] | None = None
    results: list[StepExecutionResult] = []
    summary_path: str | None = None
    total_tools_attempted: int = 0
    total_tools_executed: int = 0
    tool_usage_counts: dict[str, int] | None = None
    vision_mode: str | None = None
    fallback_attempts: int = 0
    fallback_adoptions: int = 0
    preset_name: str | None = None
    replay_report_path: str | None = None


class DiagnosisFinding(BaseModel):
    """诊断发现的一条问题。"""

    severity: str  # "info", "warning", "error"
    category: str  # "recognition", "click", "planner", "state", "calibration", "summary"
    title: str
    message: str
    step_index: int | None = None
    evidence: dict | None = None
    suggestion: str | None = None


class RunDiagnosis(BaseModel):
    """一次 auto-play 运行的完整诊断结果。"""

    source_summary_path: str = ""
    report_path: str | None = None
    stop_reason: str | None = None
    total_steps_attempted: int = 0
    total_steps_executed: int = 0
    final_status: str | None = None
    final_tray: list[str] | None = None
    findings: list[DiagnosisFinding] = []
    created_at: str = ""


class TBoxDetectedTile(BaseModel):
    """TBox 识别出的单张牌。"""

    kind: str
    center_x: int
    center_y: int
    confidence: float | None = None
    clickable: bool | None = None
    note: str | None = None


class TBoxVisionResult(BaseModel):
    """TBox 视觉智能体的识别结果。"""

    tray: list[str] = []
    clickable_tiles: list[TBoxDetectedTile] = []
    all_visible_tiles: list[TBoxDetectedTile] | None = None
    status: str = "ok"  # "ok", "uncertain", "parse_error", "api_error", "missing_credentials", "upload_error"
    uploaded_file_id: str | None = None
    conversation_id: str | None = None
    raw_response_path: str | None = None
    error_message: str | None = None
    created_at: str = ""


class TBoxComparisonReport(BaseModel):
    """TBox 与 OpenCV 的对照报告。"""

    image_path: str = ""
    opencv_tray: list[str] = []
    tbox_tray: list[str] = []
    opencv_clickable_count: int = 0
    tbox_clickable_count: int = 0
    tray_matches: bool = False
    tray_difference: dict | None = None
    notes: list[str] = []
    tbox_result: TBoxVisionResult | None = None
    report_json_path: str | None = None
    report_md_path: str | None = None
    created_at: str = ""
