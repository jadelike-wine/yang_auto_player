"""
calibrate.py — 交互式游戏区域校准工具

运行方式:
    python calibrate.py

流程:
    1. 提示用户打开微信并展示羊了个羊游戏画面
    2. 截取全屏截图
    3. 用 matplotlib 显示截图，让用户依次点击关键点
    4. 自动做坐标转换（game_region 用屏幕绝对坐标，其余用相对坐标）
    5. 校验合法性后保存 calibration.json
"""

from __future__ import annotations

import sys
from datetime import datetime

import matplotlib
matplotlib.use("TkAgg")  # noqa: E402  — 在 Windows 上使用 Tkinter 后端
import matplotlib.pyplot as plt  # noqa: E402
import pyautogui  # noqa: E402

from calibration_io import save_calibration  # noqa: E402
from config import FULL_SCREENSHOT_PREFIX, SCREENSHOT_DIR  # noqa: E402
from logger import setup_logger  # noqa: E402
from state import Calibration, GameRegion  # noqa: E402

logger = setup_logger("calibrate")


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------

def _take_full_screenshot() -> tuple:
    """截取全屏并保存到 debug/screenshots/，返回 (PIL.Image, Path)。"""
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

    image = pyautogui.screenshot()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filepath = SCREENSHOT_DIR / f"{FULL_SCREENSHOT_PREFIX}_{ts}.png"
    image.save(str(filepath))
    logger.info("全屏截图已保存: %s", filepath)
    return image, filepath


def _show_and_click(image, title: str, n: int = 1) -> list[tuple[int, int]]:
    """用 matplotlib 显示图片并获取 n 个鼠标点击坐标。

    返回 [(x1,y1), (x2,y2), ...]，坐标为图片像素坐标。
    """
    fig, ax = plt.subplots(figsize=(12, 9))
    ax.imshow(image)
    ax.set_title(title, fontsize=14, fontweight="bold")
    ax.axis("off")
    plt.tight_layout()

    print(f"  -> 请在图片上点击 {n} 个点...")
    points = plt.ginput(n=n, timeout=300)  # 5 分钟超时
    plt.close(fig)

    result = [(int(round(x)), int(round(y))) for x, y in points]
    return result


def _ask_optional_button(label: str, image) -> tuple[int, int] | None:
    """询问用户是否要设置某个可选按钮，返回坐标或 None。"""
    while True:
        answer = input(f"\n是否设置{label}？(y/N): ").strip().lower()
        if answer not in ("y", "yes"):
            print(f"  已跳过{label}。")
            return None

        print(f"\n  [{label}] 请在图片上点击{label}的中心位置:")
        pts = _show_and_click(image, f"点击 {label} 的中心位置", n=1)
        if not pts:
            print("  未获取到点击，跳过。")
            return None
        x, y = pts[0]
        print(f"  {label} 屏幕坐标: ({x}, {y})")
        return (x, y)


def _to_relative(screen_x: int, screen_y: int, gr_left: int, gr_top: int) -> tuple[int, int]:
    """将屏幕绝对坐标转换为相对于 game_region 左上角的坐标。"""
    return (screen_x - gr_left, screen_y - gr_top)


def _validate_region(label: str, region: GameRegion, parent: GameRegion | None = None) -> bool:
    """校验区域合法性。"""
    if region.width <= 0 or region.height <= 0:
        print(f"  [错误] {label} 宽度/高度必须大于 0 (当前: {region.width}x{region.height})")
        return False

    if parent is not None:
        right = region.left + region.width
        bottom = region.top + region.height
        if region.left < 0 or region.top < 0:
            print(f"  [错误] {label} 左上角不能为负值 (当前: left={region.left}, top={region.top})")
            return False
        if right > parent.width or bottom > parent.height:
            print(f"  [错误] {label} 超出 game_region 范围")
            print(f"    {label} 右下: ({right}, {bottom}), game_region 尺寸: {parent.width}x{parent.height}")
            return False

    return True


def _validate_point(label: str, x: int, y: int, parent: GameRegion) -> bool:
    """校验一个点是否在 game_region 内。"""
    if x < 0 or y < 0 or x >= parent.width or y >= parent.height:
        print(f"  [错误] {label} ({x}, {y}) 超出 game_region 范围 ({parent.width}x{parent.height})")
        return False
    return True


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def run_calibration() -> None:
    """执行完整校准流程。"""

    # ---------- 第 1 步: 提示用户 ----------
    print("\n" + "=" * 60)
    print("  羊了个羊 — 游戏区域校准工具")
    print("=" * 60)
    print()
    print("请确保以下条件已满足:")
    print("  1. PC 微信已打开")
    print("  2. 羊了个羊小程序已启动")
    print("  3. 游戏画面完整显示且窗口未被遮挡")
    print()
    input("按 Enter 开始截取全屏截图...")

    # ---------- 第 2 步: 全屏截图 ----------
    print("\n正在截图...")
    full_image, screenshot_path = _take_full_screenshot()
    print(f"全屏截图已保存: {screenshot_path}")
    print(f"截图尺寸: {full_image.width}x{full_image.height}")

    # ---------- 第 3 步: 采集 game_region ----------
    print("\n" + "-" * 40)
    print("[1/4] game_region — 游戏区域（屏幕绝对坐标）")
    print("  请在图片上依次点击:")
    print("    第 1 点: 游戏区域左上角")
    print("    第 2 点: 游戏区域右下角")

    pts = _show_and_click(full_image, "game_region: 点击左上角和右下角", n=2)
    if len(pts) < 2:
        print("[错误] 未获取到足够的点击点，校准取消。")
        return

    gr_tl, gr_br = pts
    print(f"  左上角屏幕坐标: {gr_tl}")
    print(f"  右下角屏幕坐标: {gr_br}")

    gr_left, gr_top = gr_tl
    gr_right, gr_bottom = gr_br

    if gr_right <= gr_left or gr_bottom <= gr_top:
        print("[错误] 右下角必须大于左上角，校准取消。")
        return

    game_region = GameRegion(
        left=gr_left,
        top=gr_top,
        width=gr_right - gr_left,
        height=gr_bottom - gr_top,
    )
    print(f"  game_region: left={game_region.left}, top={game_region.top}, "
          f"{game_region.width}x{game_region.height}")

    # ---------- 第 4 步: 采集 board_region ----------
    print("\n" + "-" * 40)
    print("[2/4] board_region — 牌区（相对于 game_region）")
    print("  请在图片上依次点击:")
    print("    第 1 点: 牌区左上角")
    print("    第 2 点: 牌区右下角")

    pts = _show_and_click(full_image, "board_region: 点击牌区左上角和右下角", n=2)
    if len(pts) < 2:
        print("[错误] 未获取到足够的点击点，校准取消。")
        return

    bd_tl_screen, bd_br_screen = pts
    print(f"  牌区左上角屏幕坐标: {bd_tl_screen}")
    print(f"  牌区右下角屏幕坐标: {bd_br_screen}")

    bd_left_rel, bd_top_rel = _to_relative(*bd_tl_screen, gr_left, gr_top)
    bd_right_rel, bd_bottom_rel = _to_relative(*bd_br_screen, gr_left, gr_top)

    if bd_right_rel <= bd_left_rel or bd_bottom_rel <= bd_top_rel:
        print("[错误] 牌区右下角必须大于左上角，校准取消。")
        return

    board_region = GameRegion(
        left=bd_left_rel,
        top=bd_top_rel,
        width=bd_right_rel - bd_left_rel,
        height=bd_bottom_rel - bd_top_rel,
    )
    print(f"  board_region (相对坐标): left={board_region.left}, top={board_region.top}, "
          f"{board_region.width}x{board_region.height}")

    # ---------- 第 5 步: 采集 tray_region ----------
    print("\n" + "-" * 40)
    print("[3/4] tray_region — 底部槽位（相对于 game_region）")
    print("  请在图片上依次点击:")
    print("    第 1 点: 槽位左上角")
    print("    第 2 点: 槽位右下角")

    pts = _show_and_click(full_image, "tray_region: 点击槽位左上角和右下角", n=2)
    if len(pts) < 2:
        print("[错误] 未获取到足够的点击点，校准取消。")
        return

    tr_tl_screen, tr_br_screen = pts
    print(f"  槽位左上角屏幕坐标: {tr_tl_screen}")
    print(f"  槽位右下角屏幕坐标: {tr_br_screen}")

    tr_left_rel, tr_top_rel = _to_relative(*tr_tl_screen, gr_left, gr_top)
    tr_right_rel, tr_bottom_rel = _to_relative(*tr_br_screen, gr_left, gr_top)

    if tr_right_rel <= tr_left_rel or tr_bottom_rel <= tr_top_rel:
        print("[错误] 槽位右下角必须大于左上角，校准取消。")
        return

    tray_region = GameRegion(
        left=tr_left_rel,
        top=tr_top_rel,
        width=tr_right_rel - tr_left_rel,
        height=tr_bottom_rel - tr_top_rel,
    )
    print(f"  tray_region (相对坐标): left={tray_region.left}, top={tray_region.top}, "
          f"{tray_region.width}x{tray_region.height}")

    # ---------- 第 6 步: 可选按钮 ----------
    print("\n" + "-" * 40)
    print("[4/4] 道具按钮（可选，相对于 game_region）")

    undo_screen = _ask_optional_button("撤回按钮", full_image)
    shuffle_screen = _ask_optional_button("洗牌按钮", full_image)
    remove_screen = _ask_optional_button("移出按钮", full_image)

    undo_rel = _to_relative(*undo_screen, gr_left, gr_top) if undo_screen else None
    shuffle_rel = _to_relative(*shuffle_screen, gr_left, gr_top) if shuffle_screen else None
    remove_rel = _to_relative(*remove_screen, gr_left, gr_top) if remove_screen else None

    # ---------- 第 7 步: 合法性校验 ----------
    print("\n" + "-" * 40)
    print("正在校验...")

    ok = True
    ok = _validate_region("game_region", game_region) and ok
    ok = _validate_region("board_region", board_region, parent=game_region) and ok
    ok = _validate_region("tray_region", tray_region, parent=game_region) and ok

    if undo_rel:
        ok = _validate_point("撤回按钮", *undo_rel, game_region) and ok
    if shuffle_rel:
        ok = _validate_point("洗牌按钮", *shuffle_rel, game_region) and ok
    if remove_rel:
        ok = _validate_point("移出按钮", *remove_rel, game_region) and ok

    if not ok:
        print("\n[错误] 校验未通过，calibration.json 未保存。")
        print("请重新运行 python calibrate.py 重试。")
        return

    print("  全部校验通过。")

    # ---------- 第 8 步: 保存 ----------
    calibration = Calibration(
        game_region=game_region,
        board_region=board_region,
        tray_region=tray_region,
        undo_button=undo_rel,
        shuffle_button=shuffle_rel,
        remove_button=remove_rel,
        created_at=datetime.now().isoformat(),
    )

    save_path = save_calibration(calibration)
    print(f"\n校准完成! 已保存到: {save_path}")
    print()
    print("校准结果 JSON:")
    print(calibration.model_dump_json(indent=2))
    logger.info("校准完成，数据已保存: %s", save_path)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    try:
        run_calibration()
    except KeyboardInterrupt:
        print("\n\n用户中断，校准取消。")
        sys.exit(0)
