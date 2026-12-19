"""
لایه رابط کاربری (Presentation Layer) - رندرر HTML داشبورد کارنامه آزمون
(مسیر: ui/assessment/results_renderer.py)

مسئولیت‌ها:
۱. اتصال مستقیم به قالب‌های تفکیک‌شده در `resources/templates/assessment/` از طریق
   `utils.template.build_assessment_results_html` (بدون تکرار کدهای HTML/CSS/JS).
۲. ارائه مسیر پشتیبان ایمن با `.replace()` و `json.dumps` (بدون f-string روی کد JS/CSS).
۳. محاسبه مسیر مطلق و مستقل از Working Directory برای پوشه `resources/` و تولید امن فایل
   موقت `%TEMP%/ccr_runtime/_assessment_results_runtime.html` با تزریق `<base href>`.
"""

from __future__ import annotations

import html
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from ui.assessment.engine import (
    TIER_ORDER,
    TIER_SHORT_LABELS,
    compute_tier_recommendation,
    get_adjacent_tier,
    normalize_tier_key,
)
from ui.assessment.styles import get_assessment_theme_tokens
from utils import template as utils_template


def _resolve_project_root() -> Path:
    """تشخیص مسیر ریشه برنامه در هر دو حالت سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def _resolve_resources_dir() -> Path:
    """
    یافتن مسیر پوشه `resources/` برای بارگذاری `assets/chart.umd.min.js`.
    در حالت `frozen` ابتدا کنار `sys.executable` و در صورت نبود `assets/` به `sys._MEIPASS` ارجاع می‌دهد.
    """
    primary = _resolve_project_root() / "resources"
    if getattr(sys, "frozen", False):
        if (primary / "assets").is_dir():
            return primary
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = Path(str(meipass)).resolve() / "resources"
            if (bundled / "assets").is_dir():
                return bundled
    return primary


def _resolve_runtime_dir() -> Path:
    """مسیر امن و قابل نوشتن فایل HTML موقت کارنامه درون `%TEMP%/ccr_runtime`."""
    return Path(tempfile.gettempdir()) / "ccr_runtime"


def _inject_base_href(html_content: str, resources_dir: Path) -> str:
    """تزریق `<base href="file:///.../resources/">` پس از `<head>` برای بارگذاری `assets/chart.umd.min.js`."""
    if not html_content or re.search(r"<base\b", html_content, flags=re.IGNORECASE):
        return html_content
    base_uri = resources_dir.resolve().as_uri().rstrip("/") + "/"
    base_tag = f'\n    <base href="{html.escape(base_uri, quote=True)}">'
    replaced, count = re.subn(
        r"(<head\b[^>]*>)",
        lambda m: m.group(1) + base_tag,
        html_content,
        count=1,
        flags=re.IGNORECASE,
    )
    return replaced if count > 0 else (base_tag + html_content)


PROJECT_ROOT: Path = _resolve_project_root()
RESOURCES_DIR: Path = _resolve_resources_dir()
RUNTIME_DIR: Path = _resolve_runtime_dir()
RESULTS_RUNTIME_HTML_PATH: Path = RUNTIME_DIR / "_assessment_results_runtime.html"


# قالب پشتیبان ایزوله (صرفاً با Placeholderهای .replace() و بدون f-string روی JS/CSS)
_FALLBACK_HTML_SKELETON: str = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<script src="assets/chart.umd.min.js"></script>
<style>
    :root {
        /* __FB_ROOT_VARS__ */
    }
    body {
        margin: 0; padding: 16px 22px; background: transparent;
        color: var(--text-color); font-family: var(--font-family);
        font-size: var(--font-size); direction: rtl; overflow-x: hidden;
    }
    .dashboard-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
    .glass-card {
        background: linear-gradient(145deg, rgba(var(--panel-rgb), 0.88) 0%, rgba(var(--panel-rgb), 0.62) 100%);
        border: 1px solid rgba(var(--text-rgb), 0.10); border-radius: 16px; padding: 18px 20px;
    }
    .full-span { grid-column: 1 / -1; }
    .hero-card { display: flex; align-items: center; gap: 24px; border-right: 4px solid var(--accent-color); }
    .gauge-wrap { position: relative; width: 112px; height: 112px; flex-shrink: 0; }
    .gauge-svg { width: 112px; height: 112px; transform: rotate(-90deg); }
    .gauge-bg { fill: none; stroke: rgba(var(--text-rgb), 0.10); stroke-width: 9; }
    .gauge-fg {
        fill: none; stroke: var(--gauge-color); stroke-width: 9; stroke-linecap: round;
        stroke-dasharray: var(--gauge-circ); stroke-dashoffset: var(--gauge-offset);
    }
    .gauge-center { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; direction: ltr; }
    .gauge-num { font-size: 26px; font-weight: 800; }
    .tier-stepper { display: flex; gap: 6px; margin: 10px 0; }
    .tier-step { padding: 4px 12px; border-radius: 9999px; font-size: 11.5px; background: rgba(var(--text-rgb), 0.06); color: var(--muted-color); }
    .tier-step.active { background: var(--accent-color); color: #fff; font-weight: bold; }
    .tier-rec-banner { display: flex; justify-content: space-between; align-items: center; padding: 10px 16px; border-radius: 12px; margin-top: 10px; font-size: 13px; }
    .tier-rec-banner.promote { background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.4); }
    .tier-rec-banner.demote { background: rgba(245, 158, 11, 0.14); border: 1px solid rgba(245, 158, 11, 0.4); }
    .tier-rec-link { color: #fff; background: var(--accent-color); padding: 5px 14px; border-radius: 8px; text-decoration: none; font-weight: bold; font-size: 12px; }
    .chart-box { position: relative; height: 240px; width: 100%; }
    .topic-pill { display: inline-block; padding: 4px 10px; border-radius: 9999px; background: rgba(var(--text-rgb), 0.06); font-size: 12px; margin: 2px; }
</style>
</head>
<body>
    <div class="dashboard-grid">
        <div class="glass-card hero-card full-span">
            <div class="gauge-wrap">
                <svg class="gauge-svg" viewBox="0 0 100 100">
                    <circle class="gauge-bg" cx="50" cy="50" r="44"></circle>
                    <circle class="gauge-fg" cx="50" cy="50" r="44"></circle>
                </svg>
                <div class="gauge-center"><span class="gauge-num">__FB_SCORE__</span><span style="font-size:11px;">از ۱۰۰</span></div>
            </div>
            <div style="flex:1;">
                <div><b>سطح آزمون: __FB_LEVEL__</b> <span style="font-size:11px; color:var(--muted-color);">__FB_DATE__</span></div>
                <div class="tier-stepper"><!-- __FB_STEPS__ --></div>
                <div style="line-height:1.75; margin:6px 0;">__FB_SUMMARY__</div>
                <div><!-- __FB_TOPICS__ --></div>
                <!-- __FB_REC_BANNER__ -->
            </div>
        </div>
        <div class="glass-card"><div style="font-weight:bold; margin-bottom:8px;">🕸️ نمودار رادار ۵ بُعدی</div><div class="chart-box"><canvas id="radarChartCanvas"></canvas></div></div>
        <div class="glass-card"><div style="font-weight:bold; margin-bottom:8px;">📊 امتیاز وزنی زبان‌ها و مهارت‌ها</div><div class="chart-box"><canvas id="barChartCanvas"></canvas></div></div>
        <div class="glass-card"><b>💪 نقاط قوت</b><ul><!-- __FB_STRENGTHS__ --></ul></div>
        <div class="glass-card"><b>🎯 محورهای ارتقا (+۱۰٪)</b><ul><!-- __FB_WEAKNESSES__ --></ul></div>
    </div>
<script>
    (function() {
        const payload = /* __FB_DATA_JSON__ */;
        const radarData = payload.radar;
        const barsData = payload.bars;
        const accent = payload.accent;
        const accentRgb = payload.accentRgb;
        if (typeof Chart !== 'undefined') {
            new Chart(document.getElementById('radarChartCanvas').getContext('2d'), {
                type: 'radar',
                data: { labels: radarData.labels, datasets: [{ data: radarData.values, borderColor: accent, backgroundColor: 'rgba(' + accentRgb + ', 0.24)' }] },
                options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { r: { min: 0, max: 100, ticks: { display: false } } } }
            });
            if (barsData.length > 0) {
                new Chart(document.getElementById('barChartCanvas').getContext('2d'), {
                    type: 'bar',
                    data: { labels: barsData.map(x => x.name), datasets: [{ data: barsData.map(x => x.score), backgroundColor: accent, borderRadius: 6 }] },
                    options: { indexAxis: 'y', responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { x: { min: 0, max: 100 } } }
                });
            }
        }
    })();
</script>
</body>
</html>"""


def build_fallback_results_html(profile: Dict[str, Any], tokens: Dict[str, Any]) -> str:
    """تولید HTML پشتیبان ۵ سطحی با جایگذاری امن `.replace()` و `json.dumps`."""
    overall_score = max(0, min(100, int(profile.get("overall_score", 75))))
    overall_level = html.escape(str(profile.get("overall_level", "متوسط")))
    target_lvl = normalize_tier_key(profile.get("target_level", "intermediate"))
    tier_rec = str(
        profile.get("tier_recommendation", compute_tier_recommendation(overall_score, target_lvl))
    ).lower()
    evaluated_at = html.escape(str(profile.get("evaluated_at", "")))
    mentor_summary = html.escape(str(profile.get("mentor_summary", "")))

    circumference = 276.46
    dash_offset = round(circumference * (1.0 - overall_score / 100.0), 2)
    gauge_color = "#10b981" if overall_score >= 75 else ("#f59e0b" if overall_score >= 50 else "#ef4444")

    steps_html = "".join(
        f'<div class="{"tier-step active" if t_key == target_lvl else "tier-step"}">{html.escape(TIER_SHORT_LABELS[t_key])}</div>'
        for t_key in TIER_ORDER
    )

    rec_banner_html = ""
    adj_tier = get_adjacent_tier(target_lvl, tier_rec)
    if adj_tier and tier_rec == "promote":
        adj_fa = html.escape(TIER_SHORT_LABELS[adj_tier])
        rec_banner_html = (
            f'<div class="tier-rec-banner promote">'
            f'<span>🌟 تبریک! امتیاز وزنی شما بالای ۸۵ است و صلاحیت صعود به سطح <b>«{adj_fa}»</b> را دارید.</span>'
            f'<a href="http://app.action/start_tier?level={adj_tier}" class="tier-rec-link">شروع آزمون سطح {adj_fa} ⬅</a>'
            f'</div>'
        )
    elif adj_tier and tier_rec == "demote":
        adj_fa = html.escape(TIER_SHORT_LABELS[adj_tier])
        rec_banner_html = (
            f'<div class="tier-rec-banner demote">'
            f'<span>💡 پیشنهاد مربی: برای تثبیت مفاهیم پایه، ابتدا در آزمون سطح <b>«{adj_fa}»</b> شرکت کنید.</span>'
            f'<a href="http://app.action/start_tier?level={adj_tier}" class="tier-rec-link">آزمون سطح {adj_fa} ⬅</a>'
            f'</div>'
        )

    radar_dict = profile.get("radar_metrics") or {}
    radar_labels = list(radar_dict.keys()) or [
        "تسلط سینتکس و مفاهیم",
        "حل مسئله و الگوریتم",
        "دیباگ و شکار باگ",
        "معماری و استاندارد کد",
        "ابزارها و عملیات",
    ]
    radar_values = [int(radar_dict.get(k, overall_score)) for k in radar_labels]

    combined_bars = []
    for item in (profile.get("language_scores") or []) + (profile.get("skill_scores") or []):
        if isinstance(item, dict) and item.get("name"):
            combined_bars.append({
                "name": str(item.get("name")),
                "score": max(0, min(100, int(item.get("score", overall_score)))),
                "claimed": str(item.get("claimed", "")),
                "verified": str(item.get("verified_level", "")),
            })

    strengths_html = "".join(f"<li>{html.escape(str(s))}</li>" for s in (profile.get("strengths") or []))
    weaknesses_html = "".join(f"<li>{html.escape(str(w))}</li>" for w in (profile.get("weaknesses") or []))
    topics_html = "".join(
        f'<span class="topic-pill">✨ {html.escape(str(t))}</span>'
        for t in (profile.get("recommended_topics") or [])
    )

    font_family = str(tokens.get("font_family", "Tahoma")).replace('"', "")
    root_vars = "\n".join([
        f'--font-family: "{font_family}", Tahoma, sans-serif;',
        f"--font-size: {int(tokens.get('font_size', 15) or 15)}px;",
        f"--text-color: {tokens.get('text', '#f1f1f1')};",
        f"--muted-color: {tokens.get('muted', '#9a9aa5')};",
        f"--panel-rgb: {tokens.get('panel_rgb', '33, 33, 40')};",
        f"--text-rgb: {tokens.get('text_rgb', '241, 241, 241')};",
        f"--accent-color: {tokens.get('accent', '#e5383b')};",
        f"--accent-rgb: {tokens.get('accent_rgb', '229, 56, 59')};",
        f"--chart-grid: {tokens.get('chart_grid', 'rgba(241,241,241,0.08)')};",
        f"--gauge-color: {gauge_color};",
        f"--gauge-circ: {circumference};",
        f"--gauge-offset: {dash_offset};",
    ])

    data_json = (
        json.dumps(
            {
                "radar": {"labels": radar_labels, "values": radar_values},
                "bars": combined_bars,
                "accent": str(tokens.get("accent", "#e5383b")),
                "accentRgb": str(tokens.get("accent_rgb", "229, 56, 59")),
            },
            ensure_ascii=False,
        )
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )

    return (
        _FALLBACK_HTML_SKELETON
        .replace("/* __FB_ROOT_VARS__ */", root_vars)
        .replace("__FB_SCORE__", str(overall_score))
        .replace("__FB_LEVEL__", overall_level)
        .replace("__FB_DATE__", evaluated_at)
        .replace("<!-- __FB_STEPS__ -->", steps_html)
        .replace("__FB_SUMMARY__", mentor_summary)
        .replace("<!-- __FB_TOPICS__ -->", topics_html)
        .replace("<!-- __FB_REC_BANNER__ -->", rec_banner_html)
        .replace("<!-- __FB_STRENGTHS__ -->", strengths_html)
        .replace("<!-- __FB_WEAKNESSES__ -->", weaknesses_html)
        .replace("/* __FB_DATA_JSON__ */", data_json)
    )


def render_assessment_results_html(
    profile_data: Dict[str, Any],
    theme_tokens: Optional[Dict[str, Any]] = None,
) -> str:
    """
    تولید HTML نهایی کارنامه ۵ سطحی با استفاده از `utils.template.build_assessment_results_html`
    (متصل به فایل‌های `resources/templates/assessment/`) و پشتیبان ایمن داخلی.
    """
    tokens = theme_tokens if isinstance(theme_tokens, dict) else get_assessment_theme_tokens()
    if hasattr(utils_template, "build_assessment_results_html"):
        try:
            return utils_template.build_assessment_results_html(profile_data, tokens)
        except Exception:
            pass
    return build_fallback_results_html(profile_data, tokens)


def write_results_runtime_html(
    profile_data: Dict[str, Any],
    theme_tokens: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Path], str]:
    """
    تولید HTML کارنامه با `<base href>` و نوشتن ایمن آن در `%TEMP%/ccr_runtime/_assessment_results_runtime.html`.
    خروجی: `(written_file_path_or_none, html_content)`
    """
    html_content = render_assessment_results_html(profile_data, theme_tokens=theme_tokens)
    html_with_base = _inject_base_href(html_content, RESOURCES_DIR)
    try:
        runtime_dir = RESULTS_RUNTIME_HTML_PATH.parent
        runtime_dir.mkdir(parents=True, exist_ok=True)
        RESULTS_RUNTIME_HTML_PATH.write_text(html_with_base, encoding="utf-8")
        return RESULTS_RUNTIME_HTML_PATH, html_with_base
    except Exception:
        return None, html_content


__all__ = [
    "PROJECT_ROOT",
    "RESOURCES_DIR",
    "RUNTIME_DIR",
    "RESULTS_RUNTIME_HTML_PATH",
    "build_fallback_results_html",
    "render_assessment_results_html",
    "write_results_runtime_html",
]