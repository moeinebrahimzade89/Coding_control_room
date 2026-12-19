"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/template.py)

مسئولیت: لودر و اسمبلر سبک (Facade) برای قالب‌های وب جداشده در `resources/templates/`:
  - قالب محیط گفتگوی کرومیوم (`HTML_TEMPLATE` / `CHAT_HTML_TEMPLATE`):
    سرهم‌سازی امن `chat/base.html` به همراه ۳ فایل CSS (`styles_layout.css`،
    `styles_components.css`، `styles_code.css`)، ۲ فایل JS (`chat_core.js`، `chat_actions.js`)
    و تزریق ایمن آیکون‌های SVG از طریق `json.dumps`.
  - قالب چاپ و خروجی PDF (`PDF_HTML_TEMPLATE`): بارگذاری مستقیم از `pdf/pdf_export.html`.
  - سازنده داشبورد نموداری کارنامه آزمون تعیین سطح ۵ سطحی (`build_assessment_results_html`):
    بازصادرشده از `utils/assessment_template.py` برای حفظ ۱۰۰ درصدی سازگاری معکوس.

تمام عملیات جایگذاری منحصراً با `.replace()` روی Placeholderهای صریح انجام می‌شوند و هیچ
`.format()` یا `f-string` روی کدهای HTML/CSS/JS اعمال نمی‌شود.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Dict

from utils.assessment_template import (
    FIVE_TIER_COLOR_MAP,
    FIVE_TIER_LABELS_MAP,
    FIVE_TIER_ORDER,
    FIVE_TIER_PALETTE_META,
    build_assessment_results_html,
)


# ===================================================================
# ۱. تعریف مسیرهای مطلق پوشه پروژه، آیکون‌ها و قالب‌ها (مستقل از cwd)
# ===================================================================

def _resolve_project_root() -> Path:
    """تشخیص مسیر ریشه پروژه در هر دو حالت اجرای سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _resolve_resources_dir() -> Path:
    """تشخیص مسیر پوشه `resources/` سازگار با `sys.frozen` و `sys._MEIPASS`."""
    primary = _resolve_project_root() / "resources"
    if getattr(sys, "frozen", False):
        if (primary / "templates").is_dir():
            return primary
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = Path(str(meipass)).resolve() / "resources"
            if (bundled / "templates").is_dir():
                return bundled
    return primary


PROJECT_ROOT: Path = _resolve_project_root()
RESOURCES_DIR: Path = _resolve_resources_dir()
TEMPLATES_DIR: Path = RESOURCES_DIR / "templates"
ICONS_DIR: Path = RESOURCES_DIR / "icons"

_FALLBACK_COPY_ICON_SVG: str = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="14" height="14" '
    'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>'
    '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>'
    "</svg>"
)

_CCR_CHECK_ICON_SVG: str = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="14" height="14" '
    'fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
    '<polyline points="20 6 9 17 4 12"></polyline>'
    "</svg>"
)


# ===================================================================
# ۲. توابع کمکی خواندن فایل‌های قالب و تزریق ایمن آیکون‌های SVG
# ===================================================================

def _read_template(rel_path: str) -> str:
    """
    خواندن یک فایل قالب از زیرمجموعه `resources/templates/` با انکودینگ صریح UTF-8.
    در صورت نبود فایل، خطای واضح فارسی همراه با مسیر کامل فایل پرتاب می‌کند.
    """
    target_path = TEMPLATES_DIR / rel_path
    if not target_path.is_file():
        raise FileNotFoundError(
            f"فایل قالب وب یافت نشد؛ لطفاً از وجود مسیر زیر اطمینان حاصل کنید:\n{target_path}"
        )
    return target_path.read_text(encoding="utf-8")


def _sanitize_single_line_svg(svg_str: str) -> str:
    """حذف هرگونه خط جدید از رشته SVG جهت ایمن‌سازی کامل پیش از سریال‌سازی JSON."""
    return re.sub(r"[\r\n]+", " ", str(svg_str or "")).strip()


def _read_svg_icon(icon_filename: str, fallback_svg: str = "", size: int = 14) -> str:
    """
    خواندن ایمن یک فایل SVG از `resources/icons/`:
    - حذف هدر `<?xml ...?>`، `<!DOCTYPE ...>`، کامنت‌ها و تگ‌های `<style>...</style>`.
    - نگاشت رنگ‌های ثابت `stroke`/`fill` به `currentColor` و یکسان‌سازی ابعاد (`size × size`).
    """
    try:
        svg_path = ICONS_DIR / icon_filename
        if not svg_path.is_file():
            return fallback_svg

        raw = svg_path.read_text(encoding="utf-8", errors="ignore")
        cleaned = re.sub(r"<\?xml[^>]*\?>", "", raw, flags=re.IGNORECASE)
        cleaned = re.sub(r"<!DOCTYPE[^>]*>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<!--.*?-->", "", cleaned, flags=re.DOTALL)
        cleaned = re.sub(r"<style\b[^>]*>.*?</style>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        svg_match = re.search(r"<svg\b[^>]*>.*?</svg>", cleaned, flags=re.DOTALL | re.IGNORECASE)
        if not svg_match:
            return fallback_svg

        svg_str = svg_match.group(0)

        def _normalize_color_attr(match: re.Match[str]) -> str:
            attr, quote, val = match.group(1), match.group(2), match.group(3).strip()
            if val.lower() in ("none", "transparent", "currentcolor"):
                return match.group(0)
            return f"{attr}={quote}currentColor{quote}"

        svg_str = re.sub(
            r'\b(stroke|fill)\s*=\s*(["\'])([^"\']+)\2',
            _normalize_color_attr,
            svg_str,
            flags=re.IGNORECASE,
        )

        if not re.search(r"\b(?:stroke|fill)\s*=", svg_str, flags=re.IGNORECASE):
            svg_str = re.sub(r"<svg\b", '<svg fill="currentColor"', svg_str, count=1, flags=re.IGNORECASE)

        def _normalize_svg_open_tag(match: re.Match[str]) -> str:
            tag = match.group(0)
            tag = re.sub(r'\s+width\s*=\s*(["\'])[^"\']*\1', "", tag, flags=re.IGNORECASE)
            tag = re.sub(r'\s+height\s*=\s*(["\'])[^"\']*\1', "", tag, flags=re.IGNORECASE)
            return tag[:-1] + f' width="{size}" height="{size}">'

        svg_str = re.sub(r"<svg\b[^>]*>", _normalize_svg_open_tag, svg_str, count=1, flags=re.IGNORECASE)
        return _sanitize_single_line_svg(svg_str)
    except Exception:
        return fallback_svg


def get_copy_icon_svg(size: int = 14) -> str:
    """واکشی ایمن رشته SVG آیکون `resources/icons/Copy.svg` آماده تزریق در قالب وب."""
    return _read_svg_icon("Copy.svg", _FALLBACK_COPY_ICON_SVG, size=size)


# ===================================================================
# ۳. توابع اسمبل قالب چت و بارگذاری قالب PDF
# ===================================================================

def _build_icons_json_payload() -> str:
    """
    تولید آبجکت JSON ایمن آیکون‌های تزریقی سمت کلاینت از طریق `json.dumps`
    همراه با ایمن‌سازی `</` و جداکننده‌های خط یونیکد در جاوااسکریپت.
    """
    icons_map: Dict[str, str] = {
        "copy": _sanitize_single_line_svg(get_copy_icon_svg(14)),
        "check": _sanitize_single_line_svg(_CCR_CHECK_ICON_SVG),
    }
    return (
        json.dumps(icons_map, ensure_ascii=False)
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _build_icons_init_script() -> str:
    """تولید دستور کامل مقداردهی `window.__CCR_ICONS__` جهت تزریق در `/* __CCR_ICONS_INIT__ */`."""
    return f"window.__CCR_ICONS__ = {_build_icons_json_payload()};"


def _assemble_chat_template() -> str:
    """
    سرهم‌سازی قالب کامل نمای چت از فایل‌های جداشده در `resources/templates/chat/`:
    ۱. تزریق CSSها به ترتیب: `styles_layout.css` ← `styles_components.css` ← `styles_code.css`.
    ۲. تزریق ایمن آیکون‌های SVG از طریق `json.dumps` (پشتیبانی هم‌زمان از `/* __CCR_ICONS_INIT__ */`
       و Placeholder قبلی `/* __CCR_ICONS_JSON__ */` برای سازگاری کامل).
    ۳. تزریق JSها به ترتیب: `chat_core.js` ← `chat_actions.js`.
    ۴. حفظ کامل Placeholderهای زمان اجرا (`/*DYNAMIC_FONT*/` و `</style>` و `</head>`).
    """
    base_html = _read_template("chat/base.html")
    css_layout = _read_template("chat/styles_layout.css")
    css_components = _read_template("chat/styles_components.css")
    css_code = _read_template("chat/styles_code.css")
    js_core = _read_template("chat/chat_core.js")
    js_actions = _read_template("chat/chat_actions.js")
    icons_json = _build_icons_json_payload()
    icons_init_js = _build_icons_init_script()

    assembled = base_html
    assembled = assembled.replace("/* __CCR_STYLE_LAYOUT__ */", css_layout)
    assembled = assembled.replace("/* __CCR_STYLE_COMPONENTS__ */", css_components)
    assembled = assembled.replace("/* __CCR_STYLE_CODE__ */", css_code)
    assembled = assembled.replace("/* __CCR_ICONS_INIT__ */", icons_init_js)
    assembled = assembled.replace("/* __CCR_ICONS_JSON__ */", icons_json)
    assembled = assembled.replace("/* __CCR_SCRIPT_CORE__ */", js_core)
    assembled = assembled.replace("/* __CCR_SCRIPT_ACTIONS__ */", js_actions)
    return assembled


def _load_pdf_template() -> str:
    """بارگذاری قالب مستقل و بدون دکمه تعاملی چاپ PDF از `resources/templates/pdf/pdf_export.html`."""
    return _read_template("pdf/pdf_export.html")


# ===================================================================
# ۴. ثابت‌های عمومی سازگار با تمامی ماژول‌های پروژه (Backward Compatible)
# ===================================================================

HTML_TEMPLATE: str = _assemble_chat_template()
CHAT_HTML_TEMPLATE: str = HTML_TEMPLATE
PDF_HTML_TEMPLATE: str = _load_pdf_template()


__all__ = [
    "PROJECT_ROOT",
    "TEMPLATES_DIR",
    "HTML_TEMPLATE",
    "CHAT_HTML_TEMPLATE",
    "PDF_HTML_TEMPLATE",
    "FIVE_TIER_PALETTE_META",
    "FIVE_TIER_LABELS_MAP",
    "FIVE_TIER_COLOR_MAP",
    "FIVE_TIER_ORDER",
    "get_copy_icon_svg",
    "build_assessment_results_html",
]