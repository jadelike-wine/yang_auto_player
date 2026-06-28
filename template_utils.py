"""
template_utils.py — 模板采集工具函数
"""

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from config import ANNOTATED_DIR, DEFAULT_TEMPLATE_HALF_SIZE, TEMPLATE_DIR, TILE_KINDS
from logger import setup_logger

logger = setup_logger(__name__)


def ensure_template_dirs() -> None:
    """创建 templates/ 目录以及每个 kind 的子目录。"""
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    for kind in TILE_KINDS:
        (TEMPLATE_DIR / kind).mkdir(parents=True, exist_ok=True)
    logger.debug("模板目录已就绪: %s", TEMPLATE_DIR)


def get_template_counts() -> dict[str, int]:
    """返回每个 kind 当前有多少 .png 模板。"""
    ensure_template_dirs()
    counts: dict[str, int] = {}
    for kind in TILE_KINDS:
        kind_dir = TEMPLATE_DIR / kind
        png_files = list(kind_dir.glob("*.png"))
        counts[kind] = len(png_files)
    return counts


def save_template_crop(
    image: Image.Image,
    kind: str,
    center_x: int,
    center_y: int,
    half_size: int = DEFAULT_TEMPLATE_HALF_SIZE,
) -> Path:
    """以 (center_x, center_y) 为中心裁剪模板并保存。

    Args:
        image: 源图片（游戏区域截图，图片内坐标）
        kind: 牌种类，必须在 TILE_KINDS 中
        center_x: 中心点 x（图片内坐标）
        center_y: 中心点 y（图片内坐标）
        half_size: 裁剪半边长度，最终模板尺寸为 2*half_size x 2*half_size

    Returns:
        保存路径

    Raises:
        ValueError: kind 不合法或裁剪框超出图片边界
    """
    if kind not in TILE_KINDS:
        raise ValueError(f"kind '{kind}' 不在 TILE_KINDS 中。可选: {TILE_KINDS}")

    img_w, img_h = image.size
    left = center_x - half_size
    top = center_y - half_size
    right = center_x + half_size
    bottom = center_y + half_size

    if left < 0 or top < 0 or right > img_w or bottom > img_h:
        raise ValueError(
            f"裁剪框越界: crop=({left},{top},{right},{bottom}), "
            f"image_size=({img_w},{img_h})。"
            f"中心点 ({center_x},{center_y}) 距离边界不足 {half_size}px。"
        )

    crop = image.crop((left, top, right, bottom))

    ensure_template_dirs()
    kind_dir = TEMPLATE_DIR / kind
    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filename = f"{kind}_{ts}.png"
    filepath = kind_dir / filename

    crop.save(str(filepath))
    logger.info("模板已保存: %s (%dx%d)", filepath, crop.width, crop.height)
    return filepath


def draw_crop_debug(
    image: Image.Image,
    kind: str,
    center_x: int,
    center_y: int,
    half_size: int = DEFAULT_TEMPLATE_HALF_SIZE,
    output_prefix: str = "template_crop",
) -> Path:
    """在截图副本上画出裁剪框和 kind 文本，保存到 debug/annotated/。

    Args:
        image: 源图片（会被复制，不会修改原图）
        kind: 牌种类
        center_x: 中心点 x
        center_y: 中心点 y
        half_size: 裁剪半边长度
        output_prefix: 文件名前缀

    Returns:
        标注图保存路径
    """
    ANNOTATED_DIR.mkdir(parents=True, exist_ok=True)

    annotated = image.copy()
    draw = ImageDraw.Draw(annotated)

    left = center_x - half_size
    top = center_y - half_size
    right = center_x + half_size
    bottom = center_y + half_size

    # 画矩形框（红色，2px 粗）
    draw.rectangle(
        [(left, top), (right, bottom)],
        outline="red",
        width=2,
    )

    # 画十字中心点
    cross_len = 5
    draw.line(
        [(center_x - cross_len, center_y), (center_x + cross_len, center_y)],
        fill="red",
        width=2,
    )
    draw.line(
        [(center_x, center_y - cross_len), (center_x, center_y + cross_len)],
        fill="red",
        width=2,
    )

    # 写 kind 文本（在框上方）
    text_y = max(top - 16, 0)
    try:
        draw.text((left, text_y), kind, fill="red")
    except Exception:
        # 字体加载失败时静默降级
        pass

    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filename = f"{output_prefix}_{kind}_{ts}.png"
    filepath = ANNOTATED_DIR / filename

    annotated.save(str(filepath))
    logger.info("标注图已保存: %s", filepath)
    return filepath
