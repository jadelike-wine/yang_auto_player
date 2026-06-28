"""
template_capture.py — 交互式模板采集工具

运行方式:
    python template_capture.py

前提:
    已运行 python calibrate.py 生成 calibration.json

流程:
    1. 读取 calibration.json
    2. 截取 game_region 截图
    3. 用户输入牌种类 (kind)
    4. 在 matplotlib 窗口中点击牌图案中心
    5. 程序裁剪并保存模板到 templates/<kind>/
    6. 支持连续采集、刷新截图、退出
"""

from __future__ import annotations

import sys

import matplotlib
matplotlib.use("TkAgg")  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from calibration_io import load_calibration  # noqa: E402
from capture import ScreenCapture  # noqa: E402
from config import DEFAULT_TEMPLATE_HALF_SIZE, TILE_KINDS  # noqa: E402
from logger import setup_logger  # noqa: E402
from template_utils import (  # noqa: E402
    draw_crop_debug,
    ensure_template_dirs,
    get_template_counts,
    save_template_crop,
)

logger = setup_logger("template_capture")


def _print_counts() -> None:
    """打印当前各 kind 模板数量。"""
    counts = get_template_counts()
    print("\n当前模板数量:")
    for kind, count in counts.items():
        print(f"  {kind:12s}: {count}")
    print()


def _take_source_screenshot(capture: ScreenCapture) -> "PIL.Image.Image":
    """截取 game_region 并保存到 debug/screenshots/template_source_*。"""
    from PIL import Image  # noqa: WPS433

    image = capture.capture_region()
    path = capture.save_screenshot(image, prefix="template_source")
    print(f"截图已保存: {path}  ({image.width}x{image.height})")
    return image


def _show_and_click(image, kind: str) -> tuple[int, int] | None:
    """显示截图并获取一次点击坐标。

    返回 (x, y) 或 None（超时/未点击）。
    """
    fig, ax = plt.subplots(figsize=(10, 8))
    ax.imshow(image)
    ax.set_title(
        f"Click center of '{kind}' tile\n(template {DEFAULT_TEMPLATE_HALF_SIZE*2}x{DEFAULT_TEMPLATE_HALF_SIZE*2}px)",
        fontsize=12,
        fontweight="bold",
    )
    ax.axis("off")
    plt.tight_layout()

    print(f"  -> 请在图片上点击 '{kind}' 图案的中心位置...")
    points = plt.ginput(n=1, timeout=300)  # 5 分钟超时
    plt.close(fig)

    if not points:
        return None

    x, y = points[0]
    return int(round(x)), int(round(y))


def _print_kind_list() -> None:
    """打印可选 kind 列表。"""
    print("\n可选牌种类:")
    for i, kind in enumerate(TILE_KINDS, 1):
        print(f"  {i:2d}. {kind}")
    print()
    print("输入 kind 名称开始采集，输入 r 刷新截图，输入 q 退出。")


def run_template_capture() -> None:
    """执行完整的模板采集流程。"""

    # ---------- 第 1 步: 加载校准 ----------
    cal = load_calibration()
    if cal is None:
        print("\n[错误] 未找到 calibration.json。")
        print("请先运行: python calibrate.py")
        sys.exit(1)

    print("\n" + "=" * 60)
    print("  羊了个羊 — 模板采集工具")
    print("=" * 60)
    print(f"\n使用校准: calibration.json (创建于 {cal.created_at})")
    print(f"game_region: left={cal.game_region.left}, top={cal.game_region.top}, "
          f"{cal.game_region.width}x{cal.game_region.height}")
    print(f"模板裁剪尺寸: {DEFAULT_TEMPLATE_HALF_SIZE * 2}x{DEFAULT_TEMPLATE_HALF_SIZE * 2} px")

    ensure_template_dirs()

    # ---------- 第 2 步: 初始截图 ----------
    capture = ScreenCapture(game_region=cal.game_region)

    print("\n正在截取游戏区域...")
    source_image = _take_source_screenshot(capture)

    # ---------- 第 3 步: 打印当前数量 ----------
    _print_counts()

    # ---------- 第 4 步: 采集循环 ----------
    total_collected = 0

    while True:
        _print_kind_list()
        user_input = input("请输入 kind: ").strip().lower()

        if user_input in ("q", "quit", "exit"):
            print("\n退出采集。")
            break

        if user_input in ("r", "refresh"):
            print("\n正在刷新截图...")
            source_image = _take_source_screenshot(capture)
            print("截图已刷新。\n")
            continue

        if user_input not in TILE_KINDS:
            print(f"\n[错误] '{user_input}' 不是合法的 kind，请重新输入。")
            continue

        kind = user_input

        # 让用户在图上点击
        click = _show_and_click(source_image, kind)
        if click is None:
            print("  未获取到点击，跳过本次采集。\n")
            continue

        center_x, center_y = click
        print(f"  点击坐标: ({center_x}, {center_y})")

        # 裁剪 & 保存模板
        try:
            template_path = save_template_crop(
                source_image, kind, center_x, center_y,
            )
            print(f"  模板已保存: {template_path}")
        except ValueError as exc:
            print(f"  [错误] {exc}")
            print("  本次未保存，请重新选择 kind 和点击位置。\n")
            continue

        # 保存标注 debug 图
        try:
            debug_path = draw_crop_debug(
                source_image, kind, center_x, center_y,
            )
            print(f"  标注图已保存: {debug_path}")
        except Exception as exc:
            print(f"  [警告] 标注图保存失败: {exc}")

        total_collected += 1
        print(f"  (累计采集 {total_collected} 个模板)\n")

    # ---------- 第 5 步: 打印最终数量 ----------
    print(f"\n本次共采集 {total_collected} 个模板。")
    _print_counts()
    logger.info("模板采集结束，本次共采集 %d 个", total_collected)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    try:
        run_template_capture()
    except KeyboardInterrupt:
        print("\n\n用户中断，采集结束。")
        sys.exit(0)
