"""
tray_simulator.py — 模拟点击后槽位变化
"""

from __future__ import annotations

from config import TRAY_CAPACITY


def simulate_tray_after_click(
    tray: list[str], kind: str
) -> tuple[list[str], bool, bool]:
    """模拟点击一张 kind 牌后槽位的状态。

    Args:
        tray: 当前槽位 kind 列表（从左到右）。
        kind: 被点击牌的种类。

    Returns:
        (new_tray, would_clear, overflow)

    规则:
    1. 复制 tray，append kind。
    2. 如果该 kind 数量达到 3，移除 3 个该 kind，would_clear=True。
    3. 如果清除后 len(new_tray) > TRAY_CAPACITY，overflow=True。
    """
    new_tray = list(tray)
    new_tray.append(kind)

    # 检查该 kind 是否达到 3 个
    count = new_tray.count(kind)
    would_clear = False

    if count >= 3:
        # 移除 3 个该 kind（只移除 3 个，即使有异常多的情况也只移 3 个）
        removed = 0
        filtered: list[str] = []
        for item in new_tray:
            if item == kind and removed < 3:
                removed += 1
            else:
                filtered.append(item)
        new_tray = filtered
        would_clear = True

    overflow = len(new_tray) > TRAY_CAPACITY

    return new_tray, would_clear, overflow


def count_tray_kinds(tray: list[str]) -> dict[str, int]:
    """统计槽位中每种 kind 的数量。"""
    result: dict[str, int] = {}
    for kind in tray:
        result[kind] = result.get(kind, 0) + 1
    return result


def tray_diversity(tray: list[str]) -> int:
    """返回槽位中不同 kind 的数量。"""
    return len(set(tray))
