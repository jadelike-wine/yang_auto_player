"""
calibration_io.py — 校准数据读写
"""

import json
from pathlib import Path

from config import CALIBRATION_FILE
from logger import setup_logger
from state import Calibration

logger = setup_logger(__name__)


def load_calibration(path: Path = CALIBRATION_FILE) -> Calibration | None:
    """读取 calibration.json。

    * 文件不存在时返回 None。
    * JSON 解析失败时记录日志并返回 None。
    """
    if not path.exists():
        logger.debug("校准文件不存在: %s", path)
        return None

    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        calibration = Calibration.model_validate(data)
        logger.info("已加载校准数据: %s", path)
        return calibration
    except (json.JSONDecodeError, ValueError, KeyError) as exc:
        logger.error("校准文件解析失败 (%s): %s", path, exc)
        return None


def save_calibration(calibration: Calibration, path: Path = CALIBRATION_FILE) -> Path:
    """将校准数据写入 JSON 文件。

    使用 indent=2 和 ensure_ascii=False 以便人工查看。
    返回保存路径。
    """
    data = calibration.model_dump()
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("校准数据已保存: %s", path)
    return path
