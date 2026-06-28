"""
tbox_compare.py — TBox 与 OpenCV 结果对比

比较 TBox 和 OpenCV 的识别结果，生成对照报告。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from config import LOG_DIR, TBOX_REPORT_PREFIX
from logger import setup_logger
from state import (
    GameState,
    TBoxComparisonReport,
    TBoxVisionResult,
)

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# 对比
# ---------------------------------------------------------------------------

def compare_tbox_with_opencv(
    image_path: Path,
    opencv_state: GameState,
    tbox_result: TBoxVisionResult,
) -> TBoxComparisonReport:
    """对比 TBox 和 OpenCV 的识别结果。

    Args:
        image_path: 截图路径。
        opencv_state: OpenCV 构建的 GameState。
        tbox_result: TBox 识别结果。

    Returns:
        TBoxComparisonReport
    """
    opencv_tray = list(opencv_state.tray)
    tbox_tray = list(tbox_result.tray)
    opencv_clickable_count = len(opencv_state.clickable_tiles)
    tbox_clickable_count = len(tbox_result.clickable_tiles)

    tray_matches = opencv_tray == tbox_tray

    # tray difference
    tray_difference = None
    if not tray_matches:
        tray_difference = {
            "opencv_length": len(opencv_tray),
            "tbox_length": len(tbox_tray),
        }
        # 逐位对比
        max_len = max(len(opencv_tray), len(tbox_tray))
        position_diffs = []
        for i in range(max_len):
            op_kind = opencv_tray[i] if i < len(opencv_tray) else None
            tb_kind = tbox_tray[i] if i < len(tbox_tray) else None
            if op_kind != tb_kind:
                position_diffs.append({
                    "position": i,
                    "opencv": op_kind,
                    "tbox": tb_kind,
                })
        tray_difference["position_diffs"] = position_diffs

    # notes
    notes: list[str] = []

    if tbox_result.status != "ok":
        notes.append(f"TBox status: {tbox_result.status}")

    if not tray_matches:
        notes.append(
            f"Tray mismatch: OpenCV={opencv_tray}, TBox={tbox_tray}"
        )

    clickable_diff = abs(opencv_clickable_count - tbox_clickable_count)
    if clickable_diff > 5:
        notes.append(
            f"Clickable count diff: OpenCV={opencv_clickable_count}, "
            f"TBox={tbox_clickable_count}, diff={clickable_diff}"
        )

    unknown_count = sum(
        1 for t in tbox_result.clickable_tiles if t.kind == "unknown"
    )
    if unknown_count > len(tbox_result.clickable_tiles) // 2:
        notes.append(f"TBox returned many unknowns: {unknown_count}/{len(tbox_result.clickable_tiles)}")

    if not tbox_result.uploaded_file_id:
        notes.append("TBox upload failed or no fileId")

    if tbox_result.error_message:
        notes.append(f"TBox error: {tbox_result.error_message[:100]}")

    report = TBoxComparisonReport(
        image_path=str(image_path),
        opencv_tray=opencv_tray,
        tbox_tray=tbox_tray,
        opencv_clickable_count=opencv_clickable_count,
        tbox_clickable_count=tbox_clickable_count,
        tray_matches=tray_matches,
        tray_difference=tray_difference,
        notes=notes,
        tbox_result=tbox_result,
        created_at=datetime.now().isoformat(),
    )

    return report


# ---------------------------------------------------------------------------
# 报告保存
# ---------------------------------------------------------------------------

def save_tbox_comparison_report(
    report: TBoxComparisonReport,
) -> tuple[Path, Path]:
    """保存对照报告为 JSON 和 Markdown。

    Args:
        report: 对照报告。

    Returns:
        (json_path, md_path)
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"

    # JSON
    json_filename = f"{TBOX_REPORT_PREFIX}_{ts}.json"
    json_path = LOG_DIR / json_filename
    data = report.model_dump()
    json_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    report.report_json_path = str(json_path)
    logger.info("TBox report JSON saved: %s", json_path)

    # Markdown
    md_filename = f"{TBOX_REPORT_PREFIX}_{ts}.md"
    md_path = LOG_DIR / md_filename

    lines: list[str] = []
    lines.append("# TBox Vision Check Report")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"| 字段 | 值 |")
    lines.append(f"|------|-----|")
    lines.append(f"| Image path | `{report.image_path}` |")
    lines.append(f"| TBox status | `{report.tbox_result.status if report.tbox_result else 'N/A'}` |")
    if report.tbox_result:
        lines.append(f"| Uploaded fileId | `{report.tbox_result.uploaded_file_id or 'N/A'}` |")
        lines.append(f"| Conversation id | `{report.tbox_result.conversation_id or 'N/A'}` |")
    lines.append(f"| Tray matches | `{report.tray_matches}` |")
    lines.append(f"| OpenCV tray | `{report.opencv_tray}` |")
    lines.append(f"| TBox tray | `{report.tbox_tray}` |")
    lines.append(f"| OpenCV clickable count | {report.opencv_clickable_count} |")
    lines.append(f"| TBox clickable count | {report.tbox_clickable_count} |")
    lines.append("")

    # Notes
    lines.append("## Notes")
    lines.append("")
    if report.notes:
        for note in report.notes:
            lines.append(f"- {note}")
    else:
        lines.append("No issues found.")
    lines.append("")

    # TBox Clickable Tiles
    lines.append("## TBox Clickable Tiles")
    lines.append("")
    if report.tbox_result and report.tbox_result.clickable_tiles:
        lines.append("| kind | center_x | center_y | confidence | note |")
        lines.append("|------|----------|----------|------------|------|")
        for t in report.tbox_result.clickable_tiles:
            conf = f"{t.confidence:.2f}" if t.confidence is not None else "N/A"
            note = t.note or ""
            lines.append(
                f"| {t.kind} | {t.center_x} | {t.center_y} | {conf} | {note} |"
            )
    else:
        lines.append("No TBox clickable tiles.")
    lines.append("")

    # OpenCV Clickable Tiles
    lines.append("## OpenCV Clickable Tiles")
    lines.append("")
    if report.tbox_result:
        # 从 opencv_state 获取（需要传入）
        pass
    lines.append(f"Count: {report.opencv_clickable_count}")
    lines.append("")

    # Tray difference
    if report.tray_difference:
        lines.append("## Tray Difference")
        lines.append("")
        lines.append("```json")
        lines.append(
            json.dumps(report.tray_difference, indent=2, ensure_ascii=False)
        )
        lines.append("```")
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    report.report_md_path = str(md_path)
    logger.info("TBox report Markdown saved: %s", md_path)

    return json_path, md_path
