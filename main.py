"""
main.py — 命令行入口
"""

import argparse
import json
import os
import sys
from pathlib import Path

from calibration_io import load_calibration
from capture import ScreenCapture
from config import GAME_REGION, PLANNER_DEFAULT_TYPE
from controller import MouseController
from logger import setup_logger
from state import GameRegion
from template_utils import ensure_template_dirs, get_template_counts

logger = setup_logger("main")


# ---------------------------------------------------------------------------
# .env 文件加载
# ---------------------------------------------------------------------------

def _load_env_file(env_path: Path = Path(".env")) -> None:
    """从 .env 文件加载环境变量（不覆盖已有变量）。"""
    if not env_path.exists():
        return
    try:
        for _line in env_path.read_text(encoding="utf-8").splitlines():
            _line = _line.strip()
            if not _line or _line.startswith("#"):
                continue
            if "=" not in _line:
                continue
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())
    except Exception as _exc:
        logger.debug("加载 .env 失败: %s", _exc)


# 在 import 阶段就加载 .env，保证后续 config 读取时能拿到
_load_env_file()


def _default_game_region() -> tuple[GameRegion, str]:
    """获取 game_region，优先 calibration.json，其次 config 默认值。

    返回 (GameRegion, source_label)。
    """
    cal = load_calibration()
    if cal is not None:
        return cal.game_region, "calibration.json"

    return GameRegion(**GAME_REGION), "config.py 默认值"


# ---------------------------------------------------------------------------
# 子命令实现
# ---------------------------------------------------------------------------

def cmd_find_window(args: argparse.Namespace) -> None:  # noqa: ARG001
    """查找微信窗口并打印信息。"""
    capture = ScreenCapture()
    info = capture.find_window()

    if info is None:
        print("\n[提示] 未找到微信窗口。")
        print("请确认微信已打开且窗口标题包含 '微信'。")
        return

    print("\n找到微信窗口:")
    print(f"  标题:  {info.title}")
    print(f"  位置:  left={info.left}, top={info.top}")
    print(f"  尺寸:  {info.width} x {info.height}")


def cmd_screenshot(args: argparse.Namespace) -> None:  # noqa: ARG001
    """截取游戏区域并保存（自动选择校准或默认区域）。"""
    region, source = _default_game_region()
    logger.info("screenshot 命令使用 game_region 来源: %s", source)
    print(f"[区域来源] {source}")

    capture = ScreenCapture(game_region=region)

    try:
        path = capture.capture_and_save(prefix="frame")
        print(f"\n截图已保存: {path}")
    except RuntimeError as exc:
        print(f"\n截图失败: {exc}")
        sys.exit(1)


def cmd_move_test(args: argparse.Namespace) -> None:
    """移动鼠标到指定截图坐标（不点击）。"""
    region, source = _default_game_region()
    logger.info("move-test 命令使用 game_region 来源: %s", source)
    print(f"[区域来源] {source}")

    controller = MouseController(game_region=region)

    x: int = args.x
    y: int = args.y

    try:
        screen_x, screen_y = controller.image_to_screen_point(x, y)
        print(f"\n截图坐标 ({x}, {y}) -> 屏幕坐标 ({screen_x}, {screen_y})")
        print("正在移动鼠标...")
        controller.move_to_image_point(x, y)
        print("鼠标已移动到目标位置。")
    except ValueError as exc:
        print(f"\n坐标错误: {exc}")
        sys.exit(1)


def cmd_click_test(args: argparse.Namespace) -> None:
    """点击指定截图坐标（需要用户确认）。"""
    region, source = _default_game_region()
    logger.info("click-test 命令使用 game_region 来源: %s", source)
    print(f"[区域来源] {source}")

    controller = MouseController(game_region=region)

    x: int = args.x
    y: int = args.y

    try:
        controller._validate_image_point(x, y)  # noqa: SLF001
    except ValueError as exc:
        print(f"\n坐标错误: {exc}")
        sys.exit(1)

    screen_x, screen_y = controller.image_to_screen_point(x, y)

    print("\n===== 点击确认 =====")
    print(f"  截图坐标: ({x}, {y})")
    print(f"  屏幕坐标: ({screen_x}, {screen_y})")
    print(f"  游戏区域: left={region.left}, top={region.top}, "
          f"{region.width}x{region.height}")
    print()
    print("请确认微信窗口和游戏区域坐标正确！")
    print("安全提示: 将鼠标移到屏幕左上角可随时中断。")
    confirm = input("\n输入 y 确认点击，其他任意键取消: ").strip().lower()

    if confirm != "y":
        print("\n已取消点击。")
        return

    print("\n正在点击...")
    controller.click_image_point(x, y)
    print("点击完成。")


def cmd_show_calibration(args: argparse.Namespace) -> None:  # noqa: ARG001
    """显示当前校准数据。"""
    cal = load_calibration()

    if cal is None:
        print("\n[提示] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        return

    print("\n校准数据 (calibration.json):")
    print(cal.model_dump_json(indent=2))


def cmd_screenshot_calibrated(args: argparse.Namespace) -> None:  # noqa: ARG001
    """使用 calibration.json 中的 game_region 截图。"""
    cal = load_calibration()

    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        print("注意: 此命令不会回退到 config.py 默认值。")
        sys.exit(1)

    print(f"[区域来源] calibration.json (创建于 {cal.created_at})")

    capture = ScreenCapture(game_region=cal.game_region)

    try:
        path = capture.capture_and_save(prefix="calibrated")
        print(f"\n截图已保存: {path}")
    except RuntimeError as exc:
        print(f"\n截图失败: {exc}")
        sys.exit(1)


def cmd_list_templates(args: argparse.Namespace) -> None:  # noqa: ARG001
    """列出各牌种类的模板数量。"""
    ensure_template_dirs()
    counts = get_template_counts()

    print("\nTemplate counts:")
    total = 0
    for kind, count in counts.items():
        print(f"  {kind:12s}: {count}")
        total += count
    print(f"  {'total':12s}: {total}")


def _print_recognition_result(recognition) -> None:
    """打印识别结果的摘要和 JSON。"""
    print(f"\n===== 识别结果 =====")
    print(f"  图片尺寸: {recognition.image_width}x{recognition.image_height}")
    print(f"  board tiles: {len(recognition.board_tiles)}")
    print(f"  tray tiles:  {len(recognition.tray_tiles)}")

    if recognition.tray_tiles:
        tray_kinds = [f"{t.kind}({t.confidence:.2f})" for t in recognition.tray_tiles]
        print(f"  tray (左→右): {' '.join(tray_kinds)}")

    print(f"\n完整 JSON:")
    print(recognition.model_dump_json(indent=2))


def cmd_recognize(args: argparse.Namespace) -> None:  # noqa: ARG001
    """截取 game_region 并执行 OpenCV 模板识别。"""
    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    # 延迟导入 vision 模块，避免 cv2 未安装时其他命令崩溃
    try:
        from vision.opencv_vision import OpenCVVisionEngine
        from vision.debug_draw import save_recognition_debug_image
    except ImportError as exc:
        print(f"\n[错误] 依赖缺失: {exc}")
        print("请先运行: pip install opencv-python numpy")
        sys.exit(1)

    # 截图
    print(f"[区域来源] calibration.json (创建于 {cal.created_at})")
    capture = ScreenCapture(game_region=cal.game_region)

    try:
        image = capture.capture_region()
        source_path = capture.save_screenshot(image, prefix="recognize_source")
        print(f"原始截图已保存: {source_path}")
    except RuntimeError as exc:
        print(f"\n截图失败: {exc}")
        sys.exit(1)

    # 识别
    print("\n正在识别...")
    engine = OpenCVVisionEngine(calibration=cal)
    recognition = engine.recognize_image(image)

    _print_recognition_result(recognition)

    # 保存 debug 标注图
    debug_path = save_recognition_debug_image(image, recognition, cal)
    print(f"\n标注图已保存: {debug_path}")


def cmd_recognize_image(args: argparse.Namespace) -> None:
    """对已有图片文件执行 OpenCV 模板识别。"""
    image_path = Path(args.path)

    if not image_path.exists():
        print(f"\n[错误] 文件不存在: {image_path}")
        sys.exit(1)

    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    # 延迟导入
    try:
        from vision.opencv_vision import OpenCVVisionEngine
        from vision.debug_draw import save_recognition_debug_image
    except ImportError as exc:
        print(f"\n[错误] 依赖缺失: {exc}")
        print("请先运行: pip install opencv-python numpy")
        sys.exit(1)

    # 加载图片
    from PIL import Image as PILImage

    try:
        image = PILImage.open(str(image_path))
        image = image.convert("RGB")
    except Exception as exc:
        print(f"\n[错误] 无法打开图片: {exc}")
        sys.exit(1)

    print(f"[输入图片] {image_path}")
    print(f"[图片尺寸] {image.width}x{image.height}")

    # 识别
    print("\n正在识别...")
    engine = OpenCVVisionEngine(calibration=cal)
    recognition = engine.recognize_image(image)

    _print_recognition_result(recognition)

    # 保存 debug 标注图
    debug_path = save_recognition_debug_image(image, recognition, cal)
    print(f"\n标注图已保存: {debug_path}")


def _do_recognize_and_build_state(image, cal) -> None:
    """对已有 PIL Image 执行识别+构建状态+打印+保存标注。"""
    from vision.opencv_vision import OpenCVVisionEngine
    from state_builder import GameStateBuilder
    from state_debug import save_state_debug_image

    print("\n正在识别...")
    engine = OpenCVVisionEngine(calibration=cal)
    recognition = engine.recognize_image(image)

    print("\n正在构建状态...")
    builder = GameStateBuilder(calibration=cal)
    game_state = builder.build(recognition)

    # 打印摘要
    print(f"\n===== 游戏状态 =====")
    print(f"  board_tiles:     {len(game_state.board_tiles)}")
    print(f"  clickable_tiles: {len(game_state.clickable_tiles)}")
    print(f"  tray:            {game_state.tray}")
    print(f"  empty_slots:     {game_state.empty_slots}")
    print(f"  status:          {game_state.status}")

    if game_state.clickable_tiles:
        print(f"\n  可点击牌:")
        for t in game_state.clickable_tiles:
            print(f"    {t.id}  kind={t.kind}  conf={t.confidence:.2f}  pos=({t.center_x},{t.center_y})")

    print(f"\n完整 JSON:")
    print(game_state.model_dump_json(indent=2))

    # 保存 debug 标注图
    debug_path = save_state_debug_image(image, game_state, cal)
    print(f"\n状态标注图已保存: {debug_path}")


def cmd_state(args: argparse.Namespace) -> None:  # noqa: ARG001
    """截取 game_region，识别并构建游戏状态。"""
    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    try:
        from vision.opencv_vision import OpenCVVisionEngine  # noqa: F401
    except ImportError as exc:
        print(f"\n[错误] 依赖缺失: {exc}")
        print("请先运行: pip install opencv-python numpy")
        sys.exit(1)

    print(f"[区域来源] calibration.json (创建于 {cal.created_at})")
    capture = ScreenCapture(game_region=cal.game_region)

    try:
        image = capture.capture_region()
        source_path = capture.save_screenshot(image, prefix="state_source")
        print(f"原始截图已保存: {source_path}")
    except RuntimeError as exc:
        print(f"\n截图失败: {exc}")
        sys.exit(1)

    _do_recognize_and_build_state(image, cal)


def cmd_state_image(args: argparse.Namespace) -> None:
    """对已有 game_region 截图构建游戏状态。"""
    image_path = Path(args.path)

    if not image_path.exists():
        print(f"\n[错误] 文件不存在: {image_path}")
        sys.exit(1)

    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    try:
        from vision.opencv_vision import OpenCVVisionEngine  # noqa: F401
    except ImportError as exc:
        print(f"\n[错误] 依赖缺失: {exc}")
        print("请先运行: pip install opencv-python numpy")
        sys.exit(1)

    from PIL import Image as PILImage

    try:
        image = PILImage.open(str(image_path)).convert("RGB")
    except Exception as exc:
        print(f"\n[错误] 无法打开图片: {exc}")
        sys.exit(1)

    print(f"[输入图片] {image_path}")
    print(f"[图片尺寸] {image.width}x{image.height}")

    _do_recognize_and_build_state(image, cal)


def _do_plan_pipeline(
    image,
    cal,
    planner_type: str = PLANNER_DEFAULT_TYPE,
    vision_mode: str = None,
    preset_name: str = None,
) -> None:
    """对已有 PIL Image 执行: 识别 → 构建状态 → planner 推荐 → 打印 → 保存标注。"""
    from planner.factory import create_planner
    from planner.plan_debug import save_plan_debug_image

    if vision_mode is None:
        from config import VISION_DEFAULT_MODE
        vision_mode = VISION_DEFAULT_MODE

    # 识别 + 构建状态（支持 vision mode + preset）
    from presets import load_preset
    runtime_config = load_preset(preset_name or "balanced")

    print(f"\n正在识别 (vision={vision_mode or 'opencv'}, preset={preset_name or 'balanced'})...")
    from vision.fallback_engine import VisionFallbackEngine
    fallback_engine = VisionFallbackEngine(
        calibration=cal, vision_mode=vision_mode or "opencv",
        runtime_config=runtime_config,
    )
    game_state, fallback_decision = fallback_engine.build_state(
        image, planner_probe=True, planner_type=planner_type,
    )

    print(f"  vision_source:       {game_state.vision_source or 'opencv'}")
    print(f"  fallback_attempted:  {fallback_decision.fallback_attempted}")
    print(f"  adopted_fallback:    {fallback_decision.adopted_fallback}")
    if fallback_decision.fallback_reason:
        print(f"  fallback_reason:     {fallback_decision.fallback_reason}")

    print(f"\n正在构建状态...")
    print(f"  board_tiles:     {len(game_state.board_tiles)}")
    print(f"  clickable_tiles: {len(game_state.clickable_tiles)}")
    print(f"  tray:            {game_state.tray}")
    print(f"  empty_slots:     {game_state.empty_slots}")
    print(f"  status:          {game_state.status}")

    # Planner 推荐
    print(f"\n正在规划下一步 (planner={planner_type})...")
    try:
        planner = create_planner(planner_type)
    except ValueError as exc:
        print(f"\n[错误] {exc}")
        return

    rec = planner.choose_move(game_state)

    # 写入 vision 信息
    rec.vision_source = game_state.vision_source
    rec.vision_fallback = fallback_decision

    # ---- 打印摘要 ----
    print(f"\n===== Planner 推荐 =====")
    print(f"  planner_type:    {planner_type}")
    print(f"  vision_source:   {rec.vision_source or 'opencv'}")
    print(f"  status:          {rec.status}")

    if rec.tile is not None:
        print(f"  推荐牌:          {rec.tile.kind}")
        print(f"  中心坐标:        ({rec.tile.center_x}, {rec.tile.center_y})")
        print(f"  分数:            {rec.score:.1f}")
        print(f"  would_clear:     {rec.would_clear}")
        print(f"  tray_after:      {rec.tray_after_preview}")
    else:
        print(f"  推荐牌:          (无)")

    if rec.beam_path is not None:
        path_kinds = " -> ".join(s.kind for s in rec.beam_path.steps)
        print(f"  beam path:       {path_kinds}")
        print(f"  beam score:      {rec.beam_path.total_score:.1f}")

    print(f"\n  reasons:")
    for r in rec.reasons:
        print(f"    - {r}")

    print(f"\n完整 MoveRecommendation JSON:")
    print(rec.model_dump_json(indent=2))

    # 保存 plan debug 标注图
    debug_path = save_plan_debug_image(image, game_state, rec)
    print(f"\nPlanner 标注图已保存: {debug_path}")

    # 保存 fallback 报告
    if fallback_decision.fallback_attempted:
        report_path = fallback_engine.save_fallback_decision_report(
            fallback_decision,
        )
        print(f"Fallback 报告已保存: {report_path}")


def cmd_plan(args: argparse.Namespace) -> None:
    """截取 game_region，识别、构建状态并给出下一步建议（不点击）。"""
    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    try:
        from vision.opencv_vision import OpenCVVisionEngine  # noqa: F401
    except ImportError as exc:
        print(f"\n[错误] 依赖缺失: {exc}")
        print("请先运行: pip install opencv-python numpy")
        sys.exit(1)

    planner_type: str = args.planner if args.planner is not None else PLANNER_DEFAULT_TYPE
    vision_mode: str = args.vision if args.vision is not None else None
    preset_name: str = args.preset if args.preset is not None else None

    print(f"[区域来源] calibration.json (创建于 {cal.created_at})")
    print(f"[Planner] {planner_type}")
    print(f"[Vision] {vision_mode or 'default'}")
    print(f"[Preset] {preset_name or 'balanced'}")

    capture = ScreenCapture(game_region=cal.game_region)

    try:
        image = capture.capture_region()
        source_path = capture.save_screenshot(image, prefix="plan_source")
        print(f"原始截图已保存: {source_path}")
    except RuntimeError as exc:
        print(f"\n截图失败: {exc}")
        sys.exit(1)

    _do_plan_pipeline(
        image, cal,
        planner_type=planner_type, vision_mode=vision_mode,
        preset_name=preset_name,
    )


def cmd_plan_image(args: argparse.Namespace) -> None:
    """对已有 game_region 截图给出下一步建议（不点击）。"""
    image_path = Path(args.path)

    if not image_path.exists():
        print(f"\n[错误] 文件不存在: {image_path}")
        sys.exit(1)

    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    try:
        from vision.opencv_vision import OpenCVVisionEngine  # noqa: F401
    except ImportError as exc:
        print(f"\n[错误] 依赖缺失: {exc}")
        print("请先运行: pip install opencv-python numpy")
        sys.exit(1)

    planner_type: str = args.planner if args.planner is not None else PLANNER_DEFAULT_TYPE
    vision_mode: str = args.vision if args.vision is not None else None
    preset_name: str = args.preset if args.preset is not None else None

    print(f"[输入图片] {image_path}")
    print(f"[Planner] {planner_type}")
    print(f"[Vision] {vision_mode or 'default'}")
    print(f"[Preset] {preset_name or 'balanced'}")

    from PIL import Image as PILImage

    try:
        image = PILImage.open(str(image_path)).convert("RGB")
    except Exception as exc:
        print(f"\n[错误] 无法打开图片: {exc}")
        sys.exit(1)

    print(f"[输入图片] {image_path}")
    print(f"[图片尺寸] {image.width}x{image.height}")

    _do_plan_pipeline(
        image, cal,
        planner_type=planner_type, vision_mode=vision_mode,
        preset_name=preset_name,
    )


def cmd_step_once(args: argparse.Namespace) -> None:
    """安全单步执行：截图 → 识别 → 规划 → (可选) 点击 → 验证。"""
    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    from step_executor import StepExecutor

    confirm: bool = not args.yes
    dry_run: bool = args.dry_run
    planner_type: str = args.planner if args.planner is not None else PLANNER_DEFAULT_TYPE

    if dry_run:
        print("\n[模式] dry-run: 只截图/识别/规划，不点击")
    elif not confirm:
        print("\n[模式] 跳过确认: 直接点击 planner 推荐（请谨慎使用）")
    else:
        print("\n[模式] 默认: 点击前需要确认")
    print(f"[Planner] {planner_type}")

    enable_tools: bool = args.tools
    tool_dry_run: bool = getattr(args, "tool_dry_run", False)
    vision_mode: str = args.vision if args.vision is not None else None
    preset_name: str = args.preset if args.preset is not None else None

    from presets import load_preset
    runtime_config = load_preset(preset_name or "balanced")

    print(f"[Preset] {preset_name or 'balanced'}")

    executor = StepExecutor(
        calibration=cal,
        planner_type=planner_type,
        enable_tools=enable_tools,
        tool_dry_run=tool_dry_run,
        vision_mode=vision_mode,
        runtime_config=runtime_config,
    )
    result = executor.run_once(confirm=confirm, dry_run=dry_run)

    print(f"\n===== StepExecutionResult JSON =====")
    print(result.model_dump_json(indent=2))


def cmd_auto_play(args: argparse.Namespace) -> None:
    """自动多步循环：连续执行 screenshot → recognize → plan → click → verify。"""
    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    from auto_player import AutoPlayer
    from config import (
        AUTO_PLAY_DEFAULT_DELAY_SECONDS,
        AUTO_PLAY_DEFAULT_MAX_STEPS,
        AUTO_PLAY_MAX_STEPS_LIMIT,
    )

    confirm_each_step: bool = not args.yes
    max_steps: int = args.max_steps if args.max_steps is not None else AUTO_PLAY_DEFAULT_MAX_STEPS
    delay_seconds: float = args.delay if args.delay is not None else AUTO_PLAY_DEFAULT_DELAY_SECONDS
    planner_type: str = args.planner if args.planner is not None else PLANNER_DEFAULT_TYPE

    # 检查 max_steps 是否被截断
    if max_steps > AUTO_PLAY_MAX_STEPS_LIMIT:
        print(
            f"\n[提示] max_steps={max_steps} 超过上限 "
            f"{AUTO_PLAY_MAX_STEPS_LIMIT}，已截断"
        )
        max_steps = AUTO_PLAY_MAX_STEPS_LIMIT

    if confirm_each_step:
        print("\n[模式] 默认: 每一步都需要确认")
    else:
        print("\n[模式] 跳过确认: 每步自动执行（请谨慎使用）")
    print(f"[Planner] {planner_type}")

    enable_tools: bool = args.tools
    tool_dry_run: bool = getattr(args, "tool_dry_run", False)
    vision_mode: str = args.vision if args.vision is not None else None
    preset_name: str = args.preset if args.preset is not None else None
    generate_replay: bool = getattr(args, "replay", False)

    from presets import load_preset
    runtime_config = load_preset(preset_name or "balanced")

    print(f"[Preset] {preset_name or 'balanced'}")

    player = AutoPlayer(
        calibration=cal,
        planner_type=planner_type,
        enable_tools=enable_tools,
        tool_dry_run=tool_dry_run,
        vision_mode=vision_mode,
        preset_name=preset_name,
        runtime_config=runtime_config,
    )
    summary = player.run(
        max_steps=max_steps,
        confirm_each_step=confirm_each_step,
        delay_seconds=delay_seconds,
    )

    # Replay report
    if generate_replay and summary.summary_path:
        from replay_report import generate_replay_report
        replay_path = generate_replay_report(Path(summary.summary_path))
        summary.replay_report_path = str(replay_path)
        print(f"\n[Replay] HTML 报告已保存: {replay_path}")

    print(f"\n===== AutoPlaySummary JSON =====")
    print(summary.model_dump_json(indent=2))


def cmd_diagnose_run(args: argparse.Namespace) -> None:
    """分析指定 auto_play summary JSON，生成诊断报告。"""
    from diagnosis import RunDiagnoser, load_auto_play_summary, save_diagnosis_report

    summary_path = Path(args.path)
    print(f"\n[诊断] 分析文件: {summary_path}")

    try:
        summary = load_auto_play_summary(summary_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"\n[错误] {exc}")
        sys.exit(1)

    diagnoser = RunDiagnoser()
    diagnosis = diagnoser.diagnose(summary_path)

    report_path = save_diagnosis_report(diagnosis, summary)

    # 统计
    error_count = sum(1 for f in diagnosis.findings if f.severity == "error")
    warning_count = sum(1 for f in diagnosis.findings if f.severity == "warning")
    info_count = sum(1 for f in diagnosis.findings if f.severity == "info")

    print(f"\n===== 诊断摘要 =====")
    print(f"  source_summary_path: {diagnosis.source_summary_path}")
    print(f"  stop_reason:         {diagnosis.stop_reason}")
    print(f"  total_steps:         {diagnosis.total_steps_attempted}")
    print(f"  executed_steps:      {diagnosis.total_steps_executed}")
    print(f"  final_status:        {diagnosis.final_status}")
    print(f"  findings:            {len(diagnosis.findings)} "
          f"(errors={error_count}, warnings={warning_count}, info={info_count})")
    print(f"  report_path:         {report_path}")

    # 打印前若干关键 findings
    key_findings = [
        f for f in diagnosis.findings
        if f.severity in ("error", "warning")
    ][:5]
    if key_findings:
        print(f"\n  关键发现:")
        for f in key_findings:
            step_str = f" (step {f.step_index})" if f.step_index else ""
            print(f"    [{f.severity.upper()}] {f.title}{step_str}")
            print(f"      {f.message[:80]}")
            if f.suggestion:
                print(f"      建议: {f.suggestion[:80]}")


def cmd_diagnose_latest(args: argparse.Namespace) -> None:  # noqa: ARG001
    """自动查找最新的 auto_play summary 并诊断。"""
    from config import LOG_DIR
    from diagnosis import find_latest_auto_play_summary

    print("\n[诊断] 查找最新 auto_play summary...")
    latest = find_latest_auto_play_summary(LOG_DIR)

    if latest is None:
        print("\n[提示] 未找到 auto_play summary 文件。")
        print(f"目录: {LOG_DIR}")
        print("请先运行: python main.py auto-play")
        return

    print(f"  找到: {latest}")
    cmd_diagnose_run(argparse.Namespace(path=str(latest)))


def cmd_tbox_check(args: argparse.Namespace) -> None:
    """TBox 视觉智能体兜底识别 dry-run。"""
    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    from PIL import Image as PILImage
    from capture import ScreenCapture
    from vision.opencv_vision import OpenCVVisionEngine
    from vision.tbox_vision import TBoxVisionEngine
    from state_builder import GameStateBuilder
    from tbox_compare import compare_tbox_with_opencv, save_tbox_comparison_report

    conversation_id = getattr(args, "conversation_id", None)

    # 截图
    print(f"[区域来源] calibration.json (创建于 {cal.created_at})")
    capture = ScreenCapture(game_region=cal.game_region)
    try:
        image = capture.capture_region()
        source_path = capture.save_screenshot(image, prefix="tbox_check_source")
        print(f"截图已保存: {source_path}")
    except RuntimeError as exc:
        print(f"\n截图失败: {exc}")
        sys.exit(1)

    # OpenCV 识别
    print("\n[OpenCV] 正在识别...")
    try:
        from vision.opencv_vision import OpenCVVisionEngine  # noqa: F401
    except ImportError as exc:
        print(f"\n[错误] 依赖缺失: {exc}")
        sys.exit(1)

    engine = OpenCVVisionEngine(calibration=cal)
    recognition = engine.recognize_image(image)
    builder = GameStateBuilder(calibration=cal)
    opencv_state = builder.build(recognition)

    print(f"  OpenCV tray: {opencv_state.tray}")
    print(f"  OpenCV clickable: {len(opencv_state.clickable_tiles)}")

    # TBox 识别
    print("\n[TBox] 正在识别...")
    tbox_engine = TBoxVisionEngine()
    tbox_result = tbox_engine.analyze_image(
        image, source_image_path=source_path,
        conversation_id=conversation_id,
    )

    print(f"  TBox status: {tbox_result.status}")
    if tbox_result.uploaded_file_id:
        print(f"  TBox fileId: {tbox_result.uploaded_file_id}")
    if tbox_result.conversation_id:
        print(f"  TBox conversationId: {tbox_result.conversation_id}")
    if tbox_result.error_message:
        print(f"  TBox error: {tbox_result.error_message[:100]}")
    print(f"  TBox tray: {tbox_result.tray}")
    print(f"  TBox clickable: {len(tbox_result.clickable_tiles)}")

    # 对比
    print("\n[对比] 正在生成报告...")
    report = compare_tbox_with_opencv(source_path, opencv_state, tbox_result)
    json_path, md_path = save_tbox_comparison_report(report)

    print(f"\n===== TBox 对照摘要 =====")
    print(f"  TBox status:          {tbox_result.status}")
    print(f"  uploaded_file_id:     {tbox_result.uploaded_file_id or 'N/A'}")
    print(f"  conversation_id:      {tbox_result.conversation_id or 'N/A'}")
    print(f"  tray_matches:         {report.tray_matches}")
    print(f"  opencv_tray:          {report.opencv_tray}")
    print(f"  tbox_tray:            {report.tbox_tray}")
    print(f"  opencv_clickable:     {report.opencv_clickable_count}")
    print(f"  tbox_clickable:       {report.tbox_clickable_count}")
    print(f"  report_json:          {json_path}")
    print(f"  report_md:            {md_path}")

    if report.notes:
        print(f"\n  Notes:")
        for note in report.notes:
            print(f"    - {note}")


def cmd_tbox_check_image(args: argparse.Namespace) -> None:
    """对已有截图运行 TBox 对照。"""
    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    image_path = Path(args.path)
    if not image_path.exists():
        print(f"\n[错误] 文件不存在: {image_path}")
        sys.exit(1)

    from PIL import Image as PILImage
    from vision.opencv_vision import OpenCVVisionEngine
    from vision.tbox_vision import TBoxVisionEngine
    from state_builder import GameStateBuilder
    from tbox_compare import compare_tbox_with_opencv, save_tbox_comparison_report

    conversation_id = getattr(args, "conversation_id", None)

    print(f"[输入图片] {image_path}")
    try:
        image = PILImage.open(str(image_path)).convert("RGB")
    except Exception as exc:
        print(f"\n[错误] 无法打开图片: {exc}")
        sys.exit(1)
    print(f"[图片尺寸] {image.width}x{image.height}")

    # OpenCV 识别
    print("\n[OpenCV] 正在识别...")
    try:
        from vision.opencv_vision import OpenCVVisionEngine  # noqa: F401
    except ImportError as exc:
        print(f"\n[错误] 依赖缺失: {exc}")
        sys.exit(1)

    engine = OpenCVVisionEngine(calibration=cal)
    recognition = engine.recognize_image(image)
    builder = GameStateBuilder(calibration=cal)
    opencv_state = builder.build(recognition)

    print(f"  OpenCV tray: {opencv_state.tray}")
    print(f"  OpenCV clickable: {len(opencv_state.clickable_tiles)}")

    # TBox 识别
    print("\n[TBox] 正在识别...")
    tbox_engine = TBoxVisionEngine()
    tbox_result = tbox_engine.analyze_image(
        image, source_image_path=image_path,
        conversation_id=conversation_id,
    )

    print(f"  TBox status: {tbox_result.status}")
    if tbox_result.uploaded_file_id:
        print(f"  TBox fileId: {tbox_result.uploaded_file_id}")
    if tbox_result.conversation_id:
        print(f"  TBox conversationId: {tbox_result.conversation_id}")
    if tbox_result.error_message:
        print(f"  TBox error: {tbox_result.error_message[:100]}")
    print(f"  TBox tray: {tbox_result.tray}")
    print(f"  TBox clickable: {len(tbox_result.clickable_tiles)}")

    # 对比
    print("\n[对比] 正在生成报告...")
    report = compare_tbox_with_opencv(image_path, opencv_state, tbox_result)
    json_path, md_path = save_tbox_comparison_report(report)

    print(f"\n===== TBox 对照摘要 =====")
    print(f"  TBox status:          {tbox_result.status}")
    print(f"  uploaded_file_id:     {tbox_result.uploaded_file_id or 'N/A'}")
    print(f"  conversation_id:      {tbox_result.conversation_id or 'N/A'}")
    print(f"  tray_matches:         {report.tray_matches}")
    print(f"  opencv_tray:          {report.opencv_tray}")
    print(f"  tbox_tray:            {report.tbox_tray}")
    print(f"  opencv_clickable:     {report.opencv_clickable_count}")
    print(f"  tbox_clickable:       {report.tbox_clickable_count}")
    print(f"  report_json:          {json_path}")
    print(f"  report_md:            {md_path}")

    if report.notes:
        print(f"\n  Notes:")
        for note in report.notes:
            print(f"    - {note}")


def cmd_replay_run(args: argparse.Namespace) -> None:
    """读取 auto_play summary，生成 HTML 回放报告。"""
    from replay_report import generate_replay_report

    summary_path = Path(args.path)
    print(f"\n[Replay] 分析文件: {summary_path}")

    try:
        html_path = generate_replay_report(summary_path)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"\n[错误] {exc}")
        sys.exit(1)

    print(f"\n===== Replay 报告 =====")
    print(f"  source: {summary_path}")
    print(f"  html:   {html_path}")


def cmd_replay_latest(args: argparse.Namespace) -> None:  # noqa: ARG001
    """自动查找最新的 auto_play summary 并生成 HTML 回放报告。"""
    from replay_report import find_latest_auto_play_summary

    print("\n[Replay] 查找最新 auto_play summary...")
    latest = find_latest_auto_play_summary()

    if latest is None:
        print("\n[提示] 未找到 auto_play summary 文件。")
        print("请先运行: python main.py auto-play")
        return

    print(f"  找到: {latest}")
    cmd_replay_run(argparse.Namespace(path=str(latest)))


# ---------------------------------------------------------------------------
# argparse 配置
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="yang_auto_player",
        description="羊了个羊 — Windows 桌面自动化工具",
    )
    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    # --- Step 1 命令 ---
    subparsers.add_parser("find-window", help="查找微信窗口并打印信息")
    subparsers.add_parser("screenshot", help="截取游戏区域并保存（自动选择校准或默认区域）")

    p_move = subparsers.add_parser("move-test", help="移动鼠标到截图坐标（不点击）")
    p_move.add_argument("--x", type=int, required=True, help="截图内 x 坐标")
    p_move.add_argument("--y", type=int, required=True, help="截图内 y 坐标")

    p_click = subparsers.add_parser("click-test", help="点击截图坐标（需确认）")
    p_click.add_argument("--x", type=int, required=True, help="截图内 x 坐标")
    p_click.add_argument("--y", type=int, required=True, help="截图内 y 坐标")

    # --- Step 2 命令 ---
    subparsers.add_parser("show-calibration", help="显示当前校准数据")
    subparsers.add_parser("screenshot-calibrated", help="使用 calibration.json 截图")

    # --- Step 3 命令 ---
    subparsers.add_parser("list-templates", help="列出各牌种类的模板数量")

    # --- Step 4 命令 ---
    subparsers.add_parser("recognize", help="截图并执行 OpenCV 模板识别")

    p_rec_img = subparsers.add_parser(
        "recognize-image", help="对已有图片文件执行识别"
    )
    p_rec_img.add_argument("--path", type=str, required=True, help="game_region 截图路径")

    # --- Step 5 命令 ---
    subparsers.add_parser("state", help="截图、识别并构建游戏状态")

    p_state_img = subparsers.add_parser(
        "state-image", help="对已有图片构建游戏状态"
    )
    p_state_img.add_argument("--path", type=str, required=True, help="game_region 截图路径")

    # --- Step 6 命令 ---
    p_plan = subparsers.add_parser("plan", help="截图、识别、构建状态并给出下一步建议（不点击）")
    p_plan.add_argument(
        "--planner", type=str, default=None,
        help="planner 类型: basic 或 beam（默认 basic）",
    )
    p_plan.add_argument(
        "--vision", type=str, default=None,
        help="vision 模式: opencv 或 tbox-fallback（默认 opencv）",
    )
    p_plan.add_argument(
        "--preset", type=str, default=None,
        help="配置预设: safe / balanced / aggressive（默认 balanced）",
    )

    p_plan_img = subparsers.add_parser(
        "plan-image", help="对已有截图给出下一步建议（不点击）"
    )
    p_plan_img.add_argument("--path", type=str, required=True, help="game_region 截图路径")
    p_plan_img.add_argument(
        "--planner", type=str, default=None,
        help="planner 类型: basic 或 beam（默认 basic）",
    )
    p_plan_img.add_argument(
        "--vision", type=str, default=None,
        help="vision 模式: opencv 或 tbox-fallback（默认 opencv）",
    )
    p_plan_img.add_argument(
        "--preset", type=str, default=None,
        help="配置预设: safe / balanced / aggressive（默认 balanced）",
    )

    # --- Step 7 命令 ---
    p_step = subparsers.add_parser(
        "step-once",
        help="安全单步执行：截图 → 识别 → 规划 → (可选) 点击 → 验证",
    )
    p_step.add_argument(
        "--yes", action="store_true",
        help="跳过确认，直接点击 planner 推荐（请谨慎使用）",
    )
    p_step.add_argument(
        "--dry-run", action="store_true",
        help="只截图/识别/规划，不点击",
    )
    p_step.add_argument(
        "--planner", type=str, default=None,
        help="planner 类型: basic 或 beam（默认 basic）",
    )
    p_step.add_argument(
        "--tools", action="store_true",
        help="开启失败后尝试道具",
    )
    p_step.add_argument(
        "--tool-dry-run", action="store_true",
        help="只选择道具，不点击",
    )
    p_step.add_argument(
        "--vision", type=str, default=None,
        help="vision 模式: opencv 或 tbox-fallback（默认 opencv）",
    )
    p_step.add_argument(
        "--preset", type=str, default=None,
        help="配置预设: safe / balanced / aggressive（默认 balanced）",
    )

    # --- Step 8 命令 ---
    p_auto = subparsers.add_parser(
        "auto-play",
        help="自动多步循环：连续执行 screenshot → recognize → plan → click → verify",
    )
    p_auto.add_argument(
        "--yes", action="store_true",
        help="跳过每步确认，自动执行（请谨慎使用）",
    )
    p_auto.add_argument(
        "--max-steps", type=int, default=None,
        help="最大执行步数（默认 20，上限 300）",
    )
    p_auto.add_argument(
        "--delay", type=float, default=None,
        help="每步之间的额外等待秒数（默认 0.25）",
    )
    p_auto.add_argument(
        "--planner", type=str, default=None,
        help="planner 类型: basic 或 beam（默认 basic）",
    )
    p_auto.add_argument(
        "--tools", action="store_true",
        help="开启卡住时尝试道具",
    )
    p_auto.add_argument(
        "--tool-dry-run", action="store_true",
        help="只选择道具，不点击",
    )
    p_auto.add_argument(
        "--vision", type=str, default=None,
        help="vision 模式: opencv 或 tbox-fallback（默认 opencv）",
    )
    p_auto.add_argument(
        "--preset", type=str, default=None,
        help="配置预设: safe / balanced / aggressive（默认 balanced）",
    )
    p_auto.add_argument(
        "--replay", action="store_true",
        help="auto-play 结束后自动生成 HTML 回放报告",
    )

    # --- Step 10 命令 ---
    p_diag_run = subparsers.add_parser(
        "diagnose-run",
        help="分析指定 auto_play summary JSON，生成诊断报告",
    )
    p_diag_run.add_argument(
        "--path", type=str, required=True,
        help="auto_play_*.json 文件路径",
    )

    subparsers.add_parser(
        "diagnose-latest",
        help="自动查找最新的 auto_play summary 并诊断",
    )

    # --- Step 15 命令 ---
    p_replay_run = subparsers.add_parser(
        "replay-run",
        help="读取 auto_play summary，生成 HTML 回放报告",
    )
    p_replay_run.add_argument(
        "--path", type=str, required=True,
        help="auto_play_*.json 文件路径",
    )

    subparsers.add_parser(
        "replay-latest",
        help="自动查找最新的 auto_play summary 并生成 HTML 回放报告",
    )

    # --- Step 12 命令 ---
    p_tbox = subparsers.add_parser(
        "tbox-check",
        help="TBox 视觉智能体兜底识别 dry-run（截图 + OpenCV + TBox + 对比）",
    )
    p_tbox.add_argument(
        "--conversation-id", type=str, default=None,
        help="TBox 会话 ID（可选，优先于环境变量）",
    )

    p_tbox_img = subparsers.add_parser(
        "tbox-check-image",
        help="对已有截图运行 TBox 对照",
    )
    p_tbox_img.add_argument(
        "--path", type=str, required=True,
        help="game_region 截图路径",
    )
    p_tbox_img.add_argument(
        "--conversation-id", type=str, default=None,
        help="TBox 会话 ID（可选，优先于环境变量）",
    )

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(0)

    dispatch = {
        "find-window": cmd_find_window,
        "screenshot": cmd_screenshot,
        "move-test": cmd_move_test,
        "click-test": cmd_click_test,
        "show-calibration": cmd_show_calibration,
        "screenshot-calibrated": cmd_screenshot_calibrated,
        "list-templates": cmd_list_templates,
        "recognize": cmd_recognize,
        "recognize-image": cmd_recognize_image,
        "state": cmd_state,
        "state-image": cmd_state_image,
        "plan": cmd_plan,
        "plan-image": cmd_plan_image,
        "step-once": cmd_step_once,
        "auto-play": cmd_auto_play,
        "diagnose-run": cmd_diagnose_run,
        "diagnose-latest": cmd_diagnose_latest,
        "tbox-check": cmd_tbox_check,
        "tbox-check-image": cmd_tbox_check_image,
        "replay-run": cmd_replay_run,
        "replay-latest": cmd_replay_latest,
    }

    handler = dispatch.get(args.command)
    if handler is None:
        parser.print_help()
        sys.exit(1)

    handler(args)


if __name__ == "__main__":
    main()
