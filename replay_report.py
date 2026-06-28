"""
replay_report.py — auto-play HTML 回放报告

读取 auto_play summary JSON，生成 HTML 回放报告。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from config import LOG_DIR, REPLAY_REPORT_PREFIX, REPLAY_THUMBNAIL_MAX_WIDTH
from logger import setup_logger
from state import AutoPlaySummary

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# 查找
# ---------------------------------------------------------------------------

def find_latest_auto_play_summary(
    log_dir: Path = LOG_DIR,
) -> Path | None:
    """在 debug/logs/ 中找最新的 auto_play_*.json。"""
    if not log_dir.exists():
        return None
    files = sorted(
        log_dir.glob("auto_play_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return files[0] if files else None


# ---------------------------------------------------------------------------
# 生成
# ---------------------------------------------------------------------------

def generate_replay_report(summary_path: Path) -> Path:
    """生成 HTML 回放报告。

    Args:
        summary_path: auto_play summary JSON 路径。

    Returns:
        HTML 文件路径。
    """
    if not summary_path.exists():
        raise FileNotFoundError(f"Summary 文件不存在: {summary_path}")

    raw = summary_path.read_text(encoding="utf-8")
    summary = json.loads(raw)

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{datetime.now().microsecond // 1000:03d}"
    filename = f"{REPLAY_REPORT_PREFIX}_{ts}.html"
    html_path = LOG_DIR / filename

    html = _build_html(summary, html_path)
    html_path.write_text(html, encoding="utf-8")
    logger.info("Replay report saved: %s", html_path)
    return html_path


# ---------------------------------------------------------------------------
# HTML 构建
# ---------------------------------------------------------------------------

def _build_html(summary: dict, html_path: Path) -> str:
    """构建 HTML 内容。"""
    results = summary.get("results", [])
    stop_reason = summary.get("stop_reason", "unknown")
    final_status = summary.get("final_status")
    final_tray = summary.get("final_tray")
    vision_mode = summary.get("vision_mode", "opencv")
    preset_name = summary.get("preset_name", "balanced")
    fallback_attempts = summary.get("fallback_attempts", 0)
    fallback_adoptions = summary.get("fallback_adoptions", 0)

    # Step cards
    step_cards = []
    for i, step in enumerate(results):
        card = _build_step_card(step, i + 1, html_path)
        step_cards.append(card)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>Auto Play Replay Report</title>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 20px; background: #f5f5f5; color: #333; }}
h1 {{ color: #1a1a1a; border-bottom: 2px solid #4CAF50; padding-bottom: 10px; }}
h2 {{ color: #2c3e50; margin-top: 30px; }}
.summary {{ background: #fff; padding: 15px; border-radius: 8px; margin: 15px 0; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
.summary table {{ border-collapse: collapse; }}
.summary td {{ padding: 4px 12px; }}
.summary td:first-child {{ font-weight: bold; color: #555; }}
.step-card {{ background: #fff; padding: 15px; margin: 12px 0; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); border-left: 4px solid #4CAF50; }}
.step-card.error {{ border-left-color: #f44336; }}
.step-card.warning {{ border-left-color: #ff9800; }}
.step-header {{ font-weight: bold; font-size: 1.1em; margin-bottom: 8px; }}
.step-meta {{ color: #666; font-size: 0.9em; margin-bottom: 8px; }}
.img-row {{ display: flex; gap: 10px; flex-wrap: wrap; margin-top: 10px; }}
.img-box {{ text-align: center; }}
.img-box img {{ max-width: {REPLAY_THUMBNAIL_MAX_WIDTH}px; border: 1px solid #ddd; border-radius: 4px; }}
.img-box .label {{ font-size: 0.8em; color: #888; margin-top: 4px; }}
.missing {{ color: #999; font-style: italic; padding: 8px; background: #fafafa; border-radius: 4px; }}
</style>
</head>
<body>
<h1>Auto Play Replay Report</h1>

<div class="summary">
<h2>Summary</h2>
<table>
<tr><td>Stop reason</td><td><code>{stop_reason}</code></td></tr>
<tr><td>Steps attempted</td><td>{summary.get("total_steps_attempts", 0)}</td></tr>
<tr><td>Steps executed</td><td>{summary.get("total_steps_executed", 0)}</td></tr>
<tr><td>Final status</td><td>{final_status or "N/A"}</td></tr>
<tr><td>Final tray</td><td>{" ".join(final_tray) if final_tray else "N/A"}</td></tr>
<tr><td>Vision mode</td><td>{vision_mode}</td></tr>
<tr><td>Preset</td><td>{preset_name}</td></tr>
<tr><td>Fallback attempts</td><td>{fallback_attempts}</td></tr>
<tr><td>Fallback adoptions</td><td>{fallback_adoptions}</td></tr>
<tr><td>Tools used</td><td>{summary.get("total_tools_attempted", 0)}</td></tr>
</table>
</div>

<h2>Step Timeline</h2>
{"".join(step_cards)}

</body>
</html>"""
    return html


def _build_step_card(step: dict, step_num: int, html_path: Path) -> str:
    """构建单个 step card HTML."""
    executed = step.get("executed", False)
    rec_status = step.get("recommendation_status", "")
    state_changed = step.get("state_changed")
    clicked_kind = step.get("clicked_tile_kind")
    clicked_img_pt = step.get("clicked_image_point")
    clicked_scr_pt = step.get("clicked_screen_point")
    before_tray = step.get("before_tray", [])
    after_tray = step.get("after_tray")
    val_msg = step.get("validation_message", "")

    # 图片路径
    before_ss = step.get("before_screenshot_path") or ""
    after_ss = step.get("after_screenshot_path") or ""
    plan_dbg = step.get("plan_debug_path") or ""
    state_dbg = step.get("after_state_debug_path") or ""

    # 状态颜色
    card_class = ""
    if state_changed is False and executed:
        card_class = "error"
    elif rec_status in ("no_clickable_tiles", "no_safe_move", "maybe_lost"):
        card_class = "warning"

    def _img_box(path, label):
        if not path:
            return f'<div class="img-box"><div class="missing">missing: {label}</div></div>'
        # 相对路径
        try:
            rel = Path(path).relative_to(html_path.parent)
        except ValueError:
            rel = path
        return f'''<div class="img-box">
<img src="{rel}" alt="{label}" onerror="this.style.display='none';this.nextElementSibling.style.display='block'">
<div class="missing" style="display:none">missing: {label}</div>
<div class="label">{label}</div>
</div>'''

    img_row = f'''<div class="img-row">
{_img_box(before_ss, "before")}
{_img_box(after_ss, "after")}
{_img_box(plan_dbg, "plan debug")}
{_img_box(state_dbg, "state debug")}
</div>'''

    state_str = str(state_changed) if state_changed is not None else "N/A"

    return f'''<div class="step-card {card_class}">
<div class="step-header">Step {step_num}</div>
<div class="step-meta">
executed={executed} | status={rec_status} | kind={clicked_kind or "N/A"} | state_changed={state_str}
</div>
<div>
before_tray: {" ".join(before_tray) or "(empty)"}<br>
after_tray: {" ".join(after_tray) if after_tray else "N/A"}<br>
img_pt={clicked_img_pt or "N/A"} | scr_pt={clicked_scr_pt or "N/A"}<br>
val_msg={val_msg or "N/A"}
</div>
{img_row}
</div>'''
