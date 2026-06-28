"""
diagnosis.py — 失败诊断 + 自动调试报告

读取 auto_play summary JSON，分析每一步 StepExecutionResult，
自动判断停止原因和可能根因，生成 Markdown 调试报告。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from config import (
    DIAGNOSIS_CLICKABLE_COUNT_SWING_THRESHOLD,
    DIAGNOSIS_MAYBE_LOST_TRAY_SIZE,
    DIAGNOSIS_NO_CHANGE_LIMIT,
    DIAGNOSIS_REPORT_PREFIX,
    DIAGNOSIS_TILE_COUNT_SWING_THRESHOLD,
    LOG_DIR,
    TRAY_CAPACITY,
)
from logger import setup_logger
from state import (
    AutoPlaySummary,
    DiagnosisFinding,
    RunDiagnosis,
)

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# 加载 / 查找
# ---------------------------------------------------------------------------

def load_auto_play_summary(path: Path) -> dict:
    """读取 auto_play summary JSON。

    Args:
        path: summary JSON 文件路径。

    Returns:
        解析后的 dict。

    Raises:
        FileNotFoundError: 文件不存在。
        ValueError: JSON 格式错误。
    """
    if not path.exists():
        raise FileNotFoundError(f"Summary 文件不存在: {path}")

    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Summary JSON 格式错误: {exc}") from exc

    return data


def find_latest_auto_play_summary(
    log_dir: Path = LOG_DIR,
) -> Path | None:
    """在 debug/logs/ 中找最新的 auto_play_*.json。

    Args:
        log_dir: 日志目录。

    Returns:
        最新文件路径，找不到返回 None。
    """
    if not log_dir.exists():
        return None

    files = sorted(
        log_dir.glob("auto_play_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return files[0] if files else None


# ---------------------------------------------------------------------------
# 诊断器
# ---------------------------------------------------------------------------

class RunDiagnoser:
    """分析 auto_play summary，生成诊断发现。"""

    def diagnose(self, summary_path: Path) -> RunDiagnosis:
        """对指定 summary 执行完整诊断。

        Args:
            summary_path: summary JSON 文件路径。

        Returns:
            RunDiagnosis
        """
        summary = load_auto_play_summary(summary_path)
        findings: list[DiagnosisFinding] = []

        stop_reason = summary.get("stop_reason", "unknown")
        total_attempted = summary.get("total_steps_attempted", 0)
        total_executed = summary.get("total_steps_executed", 0)
        final_status = summary.get("final_status")
        final_tray = summary.get("final_tray")
        results = summary.get("results", [])

        # ---- 1. Summary 基础检查 ----
        if total_attempted == 0:
            findings.append(DiagnosisFinding(
                severity="warning",
                category="summary",
                title="No steps attempted",
                message="没有执行任何步骤。",
                suggestion=(
                    "检查 calibration.json 是否存在且有效，"
                    "检查模板是否充足，"
                    "检查 planner 是否能生成推荐。"
                ),
            ))

        if total_executed == 0 and total_attempted > 0:
            findings.append(DiagnosisFinding(
                severity="warning",
                category="summary",
                title="No steps executed",
                message=(
                    f"尝试了 {total_attempted} 步但没有一步实际点击。"
                ),
                suggestion=(
                    "可能是用户取消了每一步确认，"
                    "或 planner 每步都返回 no_clickable_tiles / no_safe_move，"
                    "或每步 recommendation_status != ok。"
                ),
            ))

        # ---- 2. stop_reason 分析 ----
        if stop_reason == "no_state_change":
            findings.append(DiagnosisFinding(
                severity="error",
                category="click",
                title="State did not change after click",
                message="点击后状态没有明显变化。",
                suggestion=(
                    "1. 检查 calibration 是否过期（重新运行 calibrate.py）\n"
                    "2. 检查 BEST 框是否真在可点击牌上\n"
                    "3. 增大 STEP_AFTER_CLICK_SLEEP_SECONDS\n"
                    "4. 改进 clickable 判断逻辑\n"
                    "5. 查看最后一步的 before/after 截图对比"
                ),
            ))
        elif stop_reason == "no_recommendation":
            findings.append(DiagnosisFinding(
                severity="warning",
                category="planner",
                title="No recommendation from planner",
                message="Planner 无法生成推荐。",
                suggestion=(
                    "1. 检查模板数量是否足够\n"
                    "2. 检查 clickable 判断是否过保守\n"
                    "3. 降低 CLICKABLE_MIN_CONFIDENCE\n"
                    "4. 调整 COVER_OVERLAP_RATIO\n"
                    "5. 检查 planner 惩罚项是否过高"
                ),
            ))
        elif stop_reason == "maybe_lost":
            tray_size = len(final_tray) if final_tray else 0
            findings.append(DiagnosisFinding(
                severity="error",
                category="state",
                title="Tray is full (maybe_lost)",
                message=f"槽位已满（tray 长度 {tray_size}）。",
                evidence={"tray_size": tray_size, "tray": final_tray},
                suggestion=(
                    "1. 检查 planner 是否频繁引入新 kind\n"
                    "2. 提高 PENALTY_NEW_KIND 或 BEAM_PENALTY_DIVERSITY\n"
                    "3. 使用 --planner beam\n"
                    "4. 检查识别是否漏掉了可三消的牌"
                ),
            ))
        elif stop_reason == "exception":
            last_msg = ""
            if results:
                last_msg = results[-1].get("validation_message", "")
            findings.append(DiagnosisFinding(
                severity="error",
                category="summary",
                title="Exception occurred",
                message="运行过程中抛出了异常。",
                evidence={"last_validation_message": last_msg},
                suggestion=(
                    "查看 debug/logs/app.log 和最后一步的 "
                    "validation_message 获取详细信息。"
                ),
            ))
        elif stop_reason == "completed_max_steps":
            findings.append(DiagnosisFinding(
                severity="info",
                category="summary",
                title="Completed max steps",
                message="已跑满设定的最大步数。",
                suggestion=(
                    "如果游戏还没结束，可提高 --max-steps 参数。"
                    "如果识别已漂移，建议先检查后几步 debug 图。"
                ),
            ))
        elif stop_reason == "user_cancelled":
            findings.append(DiagnosisFinding(
                severity="info",
                category="summary",
                title="User cancelled",
                message="用户取消了操作。",
                suggestion="这是正常行为，无需处理。",
            ))
        elif stop_reason == "dry_run":
            findings.append(DiagnosisFinding(
                severity="info",
                category="summary",
                title="Dry run mode",
                message="运行在 dry-run 模式，未实际点击。",
                suggestion="这是正常行为，无需处理。",
            ))
        elif stop_reason == "invalid_max_steps":
            findings.append(DiagnosisFinding(
                severity="warning",
                category="summary",
                title="Invalid max_steps",
                message="max_steps 参数无效（<= 0）。",
                suggestion="请传入正整数的 --max-steps 参数。",
            ))

        # ---- 3. 单步结果分析 ----
        no_change_count = 0
        no_clickable_count = 0
        no_safe_move_count = 0
        tile_swings: list[tuple[int, int, int]] = []  # (step, before, after)
        clickable_swings: list[tuple[int, int, int]] = []
        overflow_tray_steps: list[int] = []
        full_tray_steps: list[int] = []

        for i, step in enumerate(results):
            step_idx = i + 1
            executed = step.get("executed", False)
            confirmed = step.get("confirmed", False)
            rec_status = step.get("recommendation_status", "ok")
            state_changed = step.get("state_changed")
            clicked_kind = step.get("clicked_tile_kind")
            before_tray = step.get("before_tray", [])
            after_tray = step.get("after_tray")
            before_board = step.get("before_board_tile_count", 0)
            after_board = step.get("after_board_tile_count")
            before_clickable = step.get("before_clickable_count", 0)
            after_clickable = step.get("after_clickable_count")
            val_msg = step.get("validation_message", "")

            # 无推荐统计
            if rec_status == "no_clickable_tiles":
                no_clickable_count += 1
            elif rec_status == "no_safe_move":
                no_safe_move_count += 1

            # 用户取消
            if not executed and not confirmed:
                if rec_status == "ok":
                    # 有推荐但用户取消了
                    findings.append(DiagnosisFinding(
                        severity="info",
                        category="summary",
                        title=f"User cancelled at step {step_idx}",
                        message=f"用户在第 {step_idx} 步取消了确认。",
                        step_index=step_idx,
                        evidence={
                            "clicked_tile_kind": clicked_kind,
                            "validation_message": val_msg,
                        },
                    ))

            # 无状态变化
            if executed and state_changed is False:
                no_change_count += 1
                findings.append(DiagnosisFinding(
                    severity="error" if no_change_count == 1 else "warning",
                    category="click",
                    title=f"No state change at step {step_idx}",
                    message=(
                        f"第 {step_idx} 步点击后状态无变化。"
                    ),
                    step_index=step_idx,
                    evidence={
                        "clicked_tile_kind": clicked_kind,
                        "clicked_image_point": step.get("clicked_image_point"),
                        "clicked_screen_point": step.get("clicked_screen_point"),
                        "before_tray": before_tray,
                        "after_tray": after_tray,
                        "validation_message": val_msg,
                    },
                    suggestion=(
                        "检查 BEST 框位置是否正确，"
                        "检查 calibration 是否过期，"
                        "检查 clickable 判断是否误判。"
                    ),
                ))

            # tray 未变但 state_changed=True
            if (
                executed
                and state_changed is True
                and before_tray
                and after_tray is not None
                and before_tray == after_tray
            ):
                findings.append(DiagnosisFinding(
                    severity="warning",
                    category="recognition",
                    title=f"Tray unchanged at step {step_idx}",
                    message=(
                        f"第 {step_idx} 步 board 数量变了但槽位没识别变化，"
                        "可能是 tray_region 或槽位模板有问题。"
                    ),
                    step_index=step_idx,
                    evidence={
                        "before_tray": before_tray,
                        "after_tray": after_tray,
                        "before_board_count": before_board,
                        "after_board_count": after_board,
                    },
                ))

            # board tile 数量剧烈变化
            if after_board is not None:
                swing = abs(before_board - after_board)
                if swing >= DIAGNOSIS_TILE_COUNT_SWING_THRESHOLD:
                    tile_swings.append((step_idx, before_board, after_board))
                    findings.append(DiagnosisFinding(
                        severity="warning",
                        category="recognition",
                        title=f"Large tile count swing at step {step_idx}",
                        message=(
                            f"board tile 数量从 {before_board} 变为 "
                            f"{after_board}（变化 {swing}），"
                            "可能是识别不稳定。"
                        ),
                        step_index=step_idx,
                        evidence={
                            "before": before_board,
                            "after": after_board,
                            "swing": swing,
                        },
                    ))

            # clickable 数量剧烈变化
            if after_clickable is not None:
                swing = abs(before_clickable - after_clickable)
                if swing >= DIAGNOSIS_CLICKABLE_COUNT_SWING_THRESHOLD:
                    clickable_swings.append((step_idx, before_clickable, after_clickable))
                    findings.append(DiagnosisFinding(
                        severity="warning",
                        category="recognition",
                        title=f"Large clickable count swing at step {step_idx}",
                        message=(
                            f"clickable 数量从 {before_clickable} 变为 "
                            f"{after_clickable}（变化 {swing}），"
                            "可能是识别不稳定或遮挡判断波动。"
                        ),
                        step_index=step_idx,
                        evidence={
                            "before": before_clickable,
                            "after": after_clickable,
                            "swing": swing,
                        },
                    ))

            # tray 溢出（长度 > 7）
            if after_tray and len(after_tray) > TRAY_CAPACITY:
                overflow_tray_steps.append(step_idx)
                findings.append(DiagnosisFinding(
                    severity="error",
                    category="state",
                    title=f"Tray overflow at step {step_idx}",
                    message=(
                        f"after_tray 长度 {len(after_tray)} 超过 "
                        f"TRAY_CAPACITY({TRAY_CAPACITY})，"
                        "槽位识别可能重复或 NMS/阈值有问题。"
                    ),
                    step_index=step_idx,
                    evidence={"after_tray": after_tray},
                ))

            # tray 长度 == 7
            if after_tray and len(after_tray) == DIAGNOSIS_MAYBE_LOST_TRAY_SIZE:
                full_tray_steps.append(step_idx)
                findings.append(DiagnosisFinding(
                    severity="warning",
                    category="state",
                    title=f"Tray full at step {step_idx}",
                    message=(
                        f"after_tray 长度达到 {DIAGNOSIS_MAYBE_LOST_TRAY_SIZE}，"
                        "接近失败。"
                    ),
                    step_index=step_idx,
                    evidence={"after_tray": after_tray},
                ))

        # ---- 4. Planner 相关汇总分析 ----
        if no_clickable_count > len(results) // 2 and len(results) >= 3:
            findings.append(DiagnosisFinding(
                severity="warning",
                category="planner",
                title="Frequent no_clickable_tiles",
                message=(
                    f"在 {len(results)} 步中有 {no_clickable_count} 步 "
                    "no_clickable_tiles，clickable 判断可能太保守或识别漏牌。"
                ),
                suggestion=(
                    "降低 CLICKABLE_MIN_CONFIDENCE，"
                    "调整 COVER_OVERLAP_RATIO，"
                    "检查模板是否覆盖所有牌。"
                ),
            ))

        if no_safe_move_count > len(results) // 2 and len(results) >= 3:
            findings.append(DiagnosisFinding(
                severity="warning",
                category="planner",
                title="Frequent no_safe_move",
                message=(
                    f"在 {len(results)} 步中有 {no_safe_move_count} 步 "
                    "no_safe_move，planner 惩罚可能过重。"
                ),
                suggestion=(
                    "降低 PENALTY_LOW_EMPTY_SLOTS，"
                    "降低 PENALTY_NEW_KIND，"
                    "或使用 --planner beam。"
                ),
            ))

        # final_tray 多样性
        if final_tray and len(set(final_tray)) >= 5:
            findings.append(DiagnosisFinding(
                severity="warning",
                category="planner",
                title="High tray diversity",
                message=(
                    f"final_tray 有 {len(set(final_tray))} 种不同图案，"
                    "planner 可能引入太多新图案。"
                ),
                evidence={"final_tray": final_tray},
                suggestion=(
                    "提高 PENALTY_NEW_KIND 或 BEAM_PENALTY_DIVERSITY，"
                    "使用 --planner beam。"
                ),
            ))

        # ---- 5. Vision / TBox fallback 分析 ----
        vision_mode = summary.get("vision_mode")
        fallback_attempts = summary.get("fallback_attempts", 0)
        fallback_adoptions = summary.get("fallback_adoptions", 0)

        if vision_mode and vision_mode != "opencv":
            findings.append(DiagnosisFinding(
                severity="info",
                category="summary",
                title=f"Vision mode: {vision_mode}",
                message=f"运行使用了 vision_mode={vision_mode}。",
            ))

        if fallback_attempts > 0:
            if fallback_adoptions == 0:
                findings.append(DiagnosisFinding(
                    severity="warning",
                    category="state",
                    title="TBox fallback never adopted",
                    message=(
                        f"Fallback 尝试了 {fallback_attempts} 次，"
                        f"但从未被采用。"
                    ),
                    suggestion=(
                        "检查 TBox 凭据是否正确，"
                        "检查智能体是否支持图片输入，"
                        "查看 debug/logs/tbox_raw_response_*.txt。"
                    ),
                ))
            else:
                findings.append(DiagnosisFinding(
                    severity="info",
                    category="state",
                    title="TBox fallback adopted",
                    message=(
                        f"Fallback 尝试了 {fallback_attempts} 次，"
                        f"采用了 {fallback_adoptions} 次。"
                    ),
                ))

        # ---- 6. 道具使用分析 ----
        tool_attempted = summary.get("total_tools_attempted", 0)
        tool_executed = summary.get("total_tools_executed", 0)
        tool_counts = summary.get("tool_usage_counts")

        if tool_executed > 0:
            findings.append(DiagnosisFinding(
                severity="info",
                category="summary",
                title="Tools were used",
                message=(
                    f"共使用道具 {tool_executed} 次"
                    f"（尝试 {tool_attempted} 次）。"
                ),
                evidence={"tool_usage_counts": tool_counts},
            ))

        # 检查道具使用后是否改变了状态
        for i, step in enumerate(results):
            tool_usage = step.get("tool_usage")
            if tool_usage and tool_usage.get("executed"):
                if tool_usage.get("state_changed") is False:
                    findings.append(DiagnosisFinding(
                        severity="warning",
                        category="click",
                        title=f"Tool did not change state at step {i + 1}",
                        message=(
                            f"第 {i + 1} 步道具 "
                            f"'{tool_usage.get('tool_name')}' "
                            "执行后状态未改变。"
                        ),
                        step_index=i + 1,
                        evidence={
                            "tool_name": tool_usage.get("tool_name"),
                            "validation_message": tool_usage.get(
                                "validation_message", ""
                            ),
                        },
                        suggestion=(
                            "检查按钮校准是否正确，"
                            "或道具可能已耗尽/不可用。"
                        ),
                    ))

        # 如果 no_recommendation 且未启用 tools
        if (
            stop_reason == "no_recommendation"
            and tool_attempted == 0
        ):
            # 检查是否有 tool_usage 字段（说明可能旧版没有）
            has_tool_field = any(
                step.get("tool_usage") is not None for step in results
            )
            if not has_tool_field:
                findings.append(DiagnosisFinding(
                    severity="info",
                    category="planner",
                    title="Tools not enabled",
                    message="运行未启用道具，可能错过了恢复机会。",
                    suggestion="可尝试 auto-play --tools 开启道具策略。",
                ))

        # ---- 6. 汇总建议 ----
        debug_files: list[str] = []
        if results:
            last = results[-1]
            for key in [
                "before_screenshot_path",
                "after_screenshot_path",
                "plan_debug_path",
                "after_state_debug_path",
            ]:
                val = last.get(key)
                if val:
                    debug_files.append(f"  - {key}: {val}")

        if debug_files:
            findings.append(DiagnosisFinding(
                severity="info",
                category="summary",
                title="Debug files to inspect",
                message="建议优先查看以下文件：",
                evidence={"files": debug_files},
                suggestion=(
                    "查看 debug/logs/app.log 获取详细日志。\n"
                    "查看 debug/annotated/ 下的标注图。\n"
                    "查看 debug/screenshots/ 下的截图。"
                ),
            ))

        # ---- 构造诊断结果 ----
        diagnosis = RunDiagnosis(
            source_summary_path=str(summary_path),
            stop_reason=stop_reason,
            total_steps_attempted=total_attempted,
            total_steps_executed=total_executed,
            final_status=final_status,
            final_tray=final_tray,
            findings=findings,
            created_at=datetime.now().isoformat(),
        )

        return diagnosis


# ---------------------------------------------------------------------------
# 报告生成
# ---------------------------------------------------------------------------

def save_diagnosis_report(
    diagnosis: RunDiagnosis,
    summary: dict,
) -> Path:
    """保存 Markdown 诊断报告。

    Args:
        diagnosis: 诊断结果。
        summary: 原始 summary dict。

    Returns:
        保存路径。
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filename = f"{DIAGNOSIS_REPORT_PREFIX}_{ts}.md"
    filepath = LOG_DIR / filename

    # 统计
    error_count = sum(1 for f in diagnosis.findings if f.severity == "error")
    warning_count = sum(1 for f in diagnosis.findings if f.severity == "warning")
    info_count = sum(1 for f in diagnosis.findings if f.severity == "info")

    lines: list[str] = []

    # Header
    lines.append("# Auto Play Diagnosis Report")
    lines.append("")

    # Summary
    lines.append("## Summary")
    lines.append("")
    lines.append(f"| 字段 | 值 |")
    lines.append(f"|------|-----|")
    lines.append(f"| Source summary | `{diagnosis.source_summary_path}` |")
    lines.append(f"| Stop reason | `{diagnosis.stop_reason}` |")
    lines.append(f"| Steps attempted | {diagnosis.total_steps_attempted} |")
    lines.append(f"| Steps executed | {diagnosis.total_steps_executed} |")
    lines.append(f"| Final status | {diagnosis.final_status or 'N/A'} |")
    final_tray_str = (
        " ".join(diagnosis.final_tray) if diagnosis.final_tray else "N/A"
    )
    lines.append(f"| Final tray | {final_tray_str} |")
    lines.append(f"| Findings | {len(diagnosis.findings)} "
                 f"(errors={error_count}, warnings={warning_count}, "
                 f"info={info_count}) |")
    # vision/fallback 统计
    vision_mode = summary.get("vision_mode")
    fallback_attempts = summary.get("fallback_attempts", 0)
    fallback_adoptions = summary.get("fallback_adoptions", 0)
    if vision_mode:
        lines.append(f"| Vision mode | {vision_mode} |")
    if fallback_attempts > 0:
        lines.append(
            f"| Fallback | "
            f"attempts={fallback_attempts}, "
            f"adoptions={fallback_adoptions} |"
        )
    # Replay 报告
    replay_report_path = summary.get("replay_report_path")
    if replay_report_path:
        lines.append(f"| Replay report | `{replay_report_path}` |")

    # 道具统计
    tool_attempted = summary.get("total_tools_attempted", 0)
    tool_executed = summary.get("total_tools_executed", 0)
    tool_counts = summary.get("tool_usage_counts")
    if tool_executed > 0:
        counts_str = ", ".join(
            f"{k}={v}" for k, v in (tool_counts or {}).items()
        )
        lines.append(f"| Tools used | {tool_executed}/{tool_attempted} ({counts_str}) |")
    lines.append("")

    # Key Findings
    lines.append("## Key Findings")
    lines.append("")
    if not diagnosis.findings:
        lines.append("No issues found.")
        lines.append("")
    else:
        for i, finding in enumerate(diagnosis.findings, 1):
            severity_icon = {
                "error": "[ERROR]",
                "warning": "[WARNING]",
                "info": "[INFO]",
            }.get(finding.severity, "[UNKNOWN]")

            step_str = (
                f" (step {finding.step_index})"
                if finding.step_index is not None
                else ""
            )
            lines.append(f"### {i}. {severity_icon} {finding.category}/{finding.title}{step_str}")
            lines.append("")
            lines.append(f"**Message:** {finding.message}")
            lines.append("")

            if finding.evidence:
                lines.append("**Evidence:**")
                lines.append("```json")
                lines.append(json.dumps(finding.evidence, indent=2, ensure_ascii=False))
                lines.append("```")
                lines.append("")

            if finding.suggestion:
                lines.append("**Suggestion:**")
                lines.append(finding.suggestion)
                lines.append("")

    # Step Timeline
    results = summary.get("results", [])
    if results:
        lines.append("## Step Timeline")
        lines.append("")
        lines.append("| Step | Executed | Recommendation | Kind | "
                      "Before Tray | After Tray | State Changed | Message |")
        lines.append("|------|----------|----------------|------|"
                      "-------------|------------|---------------|---------|")
        for i, step in enumerate(results, 1):
            executed = step.get("executed", False)
            rec_status = step.get("recommendation_status", "")
            kind = step.get("clicked_tile_kind") or "N/A"
            before_tray = " ".join(step.get("before_tray", [])) or "(empty)"
            after_tray = " ".join(step.get("after_tray") or []) or "N/A"
            state_changed = step.get("state_changed")
            state_str = str(state_changed) if state_changed is not None else "N/A"
            msg = step.get("validation_message", "")
            if len(msg) > 40:
                msg = msg[:37] + "..."
            lines.append(
                f"| {i} | {executed} | {rec_status} | {kind} | "
                f"{before_tray} | {after_tray} | {state_str} | {msg} |"
            )
        lines.append("")

    # Debug Files To Inspect
    lines.append("## Debug Files To Inspect")
    lines.append("")
    if results:
        for i, step in enumerate(results, 1):
            for key in [
                "before_screenshot_path",
                "after_screenshot_path",
                "plan_debug_path",
                "after_state_debug_path",
            ]:
                val = step.get(key)
                if val:
                    lines.append(f"- Step {i} {key}: `{val}`")
        lines.append("")
    lines.append(f"- App log: `{LOG_DIR / 'app.log'}`")
    lines.append("")

    # Tuning Suggestions
    lines.append("## Tuning Suggestions")
    lines.append("")
    # 根据 findings 去重收集建议
    suggestions: list[str] = []
    has_no_state_change = any(
        f.title == "State did not change after click" for f in diagnosis.findings
    )
    has_no_recommendation = any(
        f.title == "No recommendation from planner" for f in diagnosis.findings
    )
    has_maybe_lost = any(
        f.title == "Tray is full (maybe_lost)" for f in diagnosis.findings
    )
    has_tile_swing = any(
        "tile count swing" in f.title for f in diagnosis.findings
    )

    if has_no_state_change:
        suggestions.append(
            "### 无状态变化\n"
            "- 重新运行 `python calibrate.py` 检查校准\n"
            "- 检查 BEST 框是否真正在可点击牌上\n"
            "- 增大 `STEP_AFTER_CLICK_SLEEP_SECONDS`\n"
            "- 改进 clickable 判断逻辑\n"
            "- 查看最后一步 before/after 截图对比"
        )
    if has_no_recommendation:
        suggestions.append(
            "### 无推荐\n"
            "- 补充更多模板\n"
            "- 降低 `CLICKABLE_MIN_CONFIDENCE`\n"
            "- 调整 `COVER_OVERLAP_RATIO`\n"
            "- 降低 planner 惩罚项"
        )
    if has_maybe_lost:
        suggestions.append(
            "### 槽位已满\n"
            "- 使用 `--planner beam`\n"
            "- 提高 `PENALTY_NEW_KIND` 或 `BEAM_PENALTY_DIVERSITY`\n"
            "- 降低 `BEAM_PENALTY_TRAY_SIZE`"
        )
    if has_tile_swing:
        suggestions.append(
            "### 识别数量剧烈波动\n"
            "- 检查 MATCH_THRESHOLD 和 TRAY_MATCH_THRESHOLD\n"
            "- 检查 NMS_DISTANCE_PX\n"
            "- 补充更多模板\n"
            "- 检查 board_region/tray_region 是否正确"
        )

    if suggestions:
        for s in suggestions:
            lines.append(s)
            lines.append("")
    else:
        lines.append("暂无特定建议。")
        lines.append("")

    # Write
    filepath.write_text("\n".join(lines), encoding="utf-8")
    diagnosis.report_path = str(filepath)
    logger.info("诊断报告已保存: %s", filepath)
    return filepath
