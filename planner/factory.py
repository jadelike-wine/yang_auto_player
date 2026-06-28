"""
factory.py — Planner 工厂

根据 planner_type 字符串创建对应的 Planner 实例。
"""

from __future__ import annotations

from logger import setup_logger

logger = setup_logger(__name__)

VALID_PLANNER_TYPES: list[str] = ["basic", "beam"]


def create_planner(
    planner_type: str,
    runtime_config: "RuntimeConfig | None" = None,
):
    """根据类型字符串创建 Planner 实例。

    Args:
        planner_type: "basic" 或 "beam"。
        runtime_config: 运行时配置（可选）。

    Returns:
        BasicPlanner 或 BeamSearchPlanner 实例。

    Raises:
        ValueError: 未知的 planner_type。
    """
    if planner_type == "basic":
        from planner.basic_planner import BasicPlanner
        logger.info("创建 BasicPlanner")
        return BasicPlanner(runtime_config=runtime_config)

    if planner_type == "beam":
        from planner.beam_search import BeamSearchPlanner
        logger.info("创建 BeamSearchPlanner")
        return BeamSearchPlanner(runtime_config=runtime_config)

    raise ValueError(
        f"Unknown planner type: '{planner_type}'. "
        f"Valid types: {VALID_PLANNER_TYPES}"
    )
