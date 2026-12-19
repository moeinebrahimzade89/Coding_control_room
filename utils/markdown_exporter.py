"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/markdown_exporter.py)

مسئولیت: تبدیل و ذخیره‌سازی پیام‌های هوش مصنوعی به فرمت مارک‌داون غنی‌شده (Enriched Markdown / .md)
هم‌الگو با `PdfExporter` با استفاده از `PySide6` و کتابخانه استاندارد پایتون (بدون وابستگی خارجی).

قابلیت‌های کلیدی:
۱. تولید YAML Frontmatter استاندارد و ایمن (عنوان، زبان، مدل، زمان خروجی و منبع CCR) در ابتدای فایل.
۲. تولید سرصفحه خوانای انسانی (H1 + نقل‌قول مشخصات + خط جداکننده) برای نمایشگرهای مختلف (VS Code، Obsidian، GitHub).
۳. پاک‌سازی هوشمند تگ‌ها و بلوک‌های داخلی رابط کاربری CCR (`gen-ui`، `<architecture-tree>`،
   `<benchmark-chart>`، `<radar-chart>`، `<tradeoff-matrix>`، `<code-scorecard>`، `<think>`)
   بدون کوچک‌ترین دست‌کاری در محتوای بلوک‌های کد برنامه‌نویسی (Fenced Code Blocks).
۴. تبدیل دقیق چک‌لیست مراحل انجام پروژه به قالب استاندارد مارک‌داون (`- [x]` / `- [ ]`) همراه با خلاصه پیشرفت.
۵. پشتیبانی از تبدیل اختیاری درخت معماری و منابع پیشنهادی (`docs`) به مارک‌داون خوانا و تمیز.
۶. ساخت نام فایل یکتا و کاملاً سازگار با ویندوز (`build_safe_markdown_filename`) بدون بازنویسی فایل‌های قبلی.
۷. ذخیره اتمیک فایل با انکودینگ استاندارد `UTF-8` (بدون BOM) و پایان خط یکدست `\n`.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from PySide6.QtCore import QObject, Signal


# ===================================================================
# ۱. ثابت‌ها و الگوهای منظم (Regex) جهت پاک‌سازی و استانداردسازی متن
# ===================================================================

EXPORT_SOURCE_NAME: str = "CCR - Code Command Room"
DEFAULT_FALLBACK_TITLE: str = "Chat_Export"
MAX_SAFE_TITLE_LENGTH: int = 60

# کاراکترهای غیرمجاز نام فایل در ویندوز و سیستم‌عامل‌های رایج (به‌علاوه کاراکترهای کنترلی ASCII)
_INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WHITESPACE_RUN_RE = re.compile(r"\s+")

# نام‌های رزروشده دستگاه‌ها در ویندوز که نباید به‌تنهایی نام فایل باشند
_WINDOWS_RESERVED_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
})

# الگوی بلوک‌های کد فنس‌شده (``` یا ~~~) برای استخراج gen-ui و محافظت از بلوک‌های کد واقعی
_FENCED_BLOCK_RE = re.compile(
    r"(?P<fence>`{3,}|~{3,})(?P<info>[^\n]*)\n(?P<body>.*?)\n?(?P=fence)[ \t]*(?=\n|$)",
    re.DOTALL,
)

# الگوی بلوک بسته‌نشده gen-ui در انتهای پیام (در صورت برش احتمالی پاسخ مدل)
_UNCLOSED_GEN_UI_RE = re.compile(
    r"(`{3,}|~{3,})[ \t]*(?:gen-ui|gen_ui|generative-ui)\b.*$",
    re.DOTALL | re.IGNORECASE,
)

# تگ‌های XML اختصاصی رابط کاربری CCR و بلوک تفکر مدل‌های استدلالی
_INTERNAL_XML_TAG_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("architecture_tree", re.compile(r"<architecture-tree\b[^>]*>\s*(.*?)\s*</architecture-tree>", re.DOTALL | re.IGNORECASE)),
    ("benchmark_chart", re.compile(r"<benchmark-chart\b[^>]*>\s*(.*?)\s*</benchmark-chart>", re.DOTALL | re.IGNORECASE)),
    ("radar_chart", re.compile(r"<radar-chart\b[^>]*>\s*(.*?)\s*</radar-chart>", re.DOTALL | re.IGNORECASE)),
    ("tradeoff_matrix", re.compile(r"<tradeoff-matrix\b[^>]*>\s*(.*?)\s*</tradeoff-matrix>", re.DOTALL | re.IGNORECASE)),
    ("code_scorecard", re.compile(r"<code-scorecard\b[^>]*>\s*(.*?)\s*</code-scorecard>", re.DOTALL | re.IGNORECASE)),
    ("think", re.compile(r"<think\b[^>]*>.*?</think>", re.DOTALL | re.IGNORECASE)),
    ("checklist_tag", re.compile(r"\[CHECKLIST\](.*?)\[/CHECKLIST\]", re.DOTALL | re.IGNORECASE)),
)

# تگ‌های بازمانده یا بسته‌نشده تحلیلی در انتهای متن
_UNCLOSED_INTERNAL_TAG_RE = re.compile(
    r"<(?:architecture-tree|benchmark-chart|radar-chart|tradeoff-matrix|code-scorecard|think)\b[^>]*>.*$",
    re.DOTALL | re.IGNORECASE,
)

_GEN_UI_LANG_TOKENS = frozenset({"gen-ui", "gen_ui", "generative-ui"})


# ===================================================================
# ۲. توابع کمکی ساخت نام فایل ایمن، Escape کردن YAML و پارس JSON
# ===================================================================

def _escape_yaml_scalar(value: Any) -> str:
    """
    تبدیل ایمن هر مقدار به رشته YAML استاندارد (دابل‌کوتیشن با Escape کردن کاراکترهای خاص)
    تا وجود کاراکترهایی مانند `:`، `"`، `#`، براکت یا خط جدید هرگز ساختار YAML Frontmatter را خراب نکند.
    """
    text = str(value if value is not None else "").replace("\r\n", " ").replace("\r", " ").replace("\n", " ").strip()
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _safe_parse_json(raw_str: str) -> Dict[str, Any]:
    """تبدیل ایمن رشته JSON درون بلوک‌های gen-ui یا تگ‌های تحلیلی به دیکشنری بدون پرتاب خطا."""
    if not raw_str or not str(raw_str).strip():
        return {}

    cleaned = str(raw_str).strip()
    cleaned = re.sub(r"^`{3}(?:json)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"`{3}\s*$", "", cleaned).strip()

    for candidate in (cleaned, re.sub(r",\s*([\]}])", r"\1", cleaned)):
        try:
            parsed = json.loads(candidate, strict=False)
            if isinstance(parsed, dict):
                return parsed
            if isinstance(parsed, list):
                return {"items": parsed}
        except Exception:
            pass

    start_i = cleaned.find("{")
    end_i = cleaned.rfind("}")
    if start_i != -1 and end_i != -1 and end_i > start_i:
        sub = re.sub(r",\s*([\]}])", r"\1", cleaned[start_i : end_i + 1])
        try:
            parsed = json.loads(sub, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

    return {}


def _sanitize_filename_stem(title: str, max_length: int = MAX_SAFE_TITLE_LENGTH) -> str:
    """
    تمیزسازی عنوان گفتگو برای استفاده امن در نام فایل در ویندوز، لینوکس و macOS:
    - حذف کاراکترهای غیرمجاز (`<>:"/\\|?*` و کاراکترهای کنترلی).
    - جایگزینی فاصله‌های متوالی با `_` و حذف نقطه/فاصله از ابتدا و انتها.
    - کوتاه‌سازی به سقف `max_length` کاراکتر و محافظت در برابر نام‌های رزروشده ویندوز.
    """
    raw = str(title or "").strip()
    cleaned = _INVALID_FILENAME_CHARS_RE.sub(" ", raw)
    cleaned = _WHITESPACE_RUN_RE.sub("_", cleaned).strip(" ._")

    if max_length > 0 and len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" ._")

    if not cleaned or cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        return DEFAULT_FALLBACK_TITLE

    return cleaned


def build_safe_markdown_filename(
    chat_title: str,
    export_dir: Union[str, Path],
    *,
    timestamp: Optional[datetime] = None,
    max_title_length: int = MAX_SAFE_TITLE_LENGTH,
) -> Path:
    """
    ساخت مسیر کامل و یکتای فایل `.md` در پوشه مقصد (`export_dir`):
    - قالب پایه: `<safe_title>_<YYYYMMDD_HHMMSS>.md`
    - در صورت وجود فایل هم‌نام در پوشه مقصد، پسوند شمارشی (`_2`، `_3`، ...) اضافه می‌کند
      تا هیچ فایل ذخیره‌شده قبلی کاربر سهواً بازنویسی نشود.
    """
    target_dir = Path(export_dir)
    safe_stem = _sanitize_filename_stem(chat_title, max_length=max_title_length)
    ts_str = (timestamp or datetime.now()).strftime("%Y%m%d_%H%M%S")

    base_name = f"{safe_stem}_{ts_str}"
    candidate = target_dir / f"{base_name}.md"

    counter = 2
    while candidate.exists():
        candidate = target_dir / f"{base_name}_{counter}.md"
        counter += 1

    return candidate


# ===================================================================
# ۳. پاک‌سازی بدنه پیام و تبدیل چک‌لیست و بخش‌های تکمیلی به مارک‌داون
# ===================================================================

def _normalize_checklist_items(
    raw_items: Optional[Sequence[Any]],
    checked_ids: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """
    استانداردسازی فهرست آیتم‌های چک‌لیست از ورودی مستقیم یا `ui_data["checklist"]`
    همراه با اعمال وضعیت تیک‌خوردگی ذخیره‌شده در `ui_state["checked_tasks"]`.
    """
    if not raw_items:
        return []

    checked_set = {str(cid) for cid in (checked_ids or []) if cid is not None}
    has_explicit_state = checked_ids is not None

    normalized: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_items):
        if isinstance(item, dict):
            task_id = str(item.get("id", f"task_{idx}"))
            title = str(item.get("title") or item.get("text") or item.get("label") or "").strip()
            if not title:
                continue
            if has_explicit_state:
                is_checked = (task_id in checked_set) or bool(item.get("checked", item.get("done", False)))
            else:
                is_checked = bool(item.get("checked", item.get("done", False)))
            normalized.append({
                "id": task_id,
                "title": title,
                "checked": is_checked,
            })
        else:
            title = str(item or "").strip()
            if not title:
                continue
            # تشخیص نشانه‌های [x] یا [ ] در صورت عبور خط متنی ساده
            m = re.match(r"^(?:[-*+]\s*)?\[([ xX✓✔])\]\s*(.+)$", title)
            if m:
                is_checked = m.group(1).strip() != ""
                title = m.group(2).strip()
            else:
                task_id = f"task_{idx}"
                is_checked = task_id in checked_set
            normalized.append({
                "id": f"task_{idx}",
                "title": title,
                "checked": is_checked,
            })

    return normalized


def _extract_embedded_ui_and_clean_body(
    raw_content: str,
) -> Tuple[str, Dict[str, Any]]:
    """
    پاک‌سازی متن خام پیام از بلوک‌های `gen-ui` و تگ‌های داخلی رابط کاربری CCR،
    در حالی که تمام بلوک‌های کد برنامه‌نویسی واقعی (مانند ```python ... ```)
    توسط Placeholder محافظت شده و ۱۰۰٪ دست‌نخورده باقی می‌مانند.

    خروجی: `(cleaned_markdown_body, extracted_ui_dict)`
    """
    text = str(raw_content or "").replace("\r\n", "\n").replace("\r", "\n")
    extracted_ui: Dict[str, Any] = {}
    protected_blocks: Dict[str, str] = {}
    placeholder_counter = 0

    def _handle_fenced_block(match: re.Match[str]) -> str:
        nonlocal placeholder_counter
        info_str = (match.group("info") or "").strip().lower()
        first_token = info_str.split()[0] if info_str else ""

        if first_token in _GEN_UI_LANG_TOKENS:
            parsed = _safe_parse_json(match.group("body") or "")
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if v and k not in extracted_ui:
                        extracted_ui[k] = v
            return ""

        # محافظت از بلوک‌های کد واقعی تا تگ‌های شبه‌XML داخل کد کاربر هرگز حذف نشوند
        token = f"__CCR_CODE_BLOCK_PLACEHOLDER_{placeholder_counter}__"
        placeholder_counter += 1
        protected_blocks[token] = match.group(0)
        return token

    # گام ۱: جداسازی بلوک‌های gen-ui و محافظت از بلوک‌های کد واقعی
    working = _FENCED_BLOCK_RE.sub(_handle_fenced_block, text)
    working = _UNCLOSED_GEN_UI_RE.sub("", working)

    # گام ۲: استخراج و حذف تگ‌های داخلی CCR خارج از بلوک‌های کد
    for key_name, pattern in _INTERNAL_XML_TAG_PATTERNS:
        if key_name == "think":
            working = pattern.sub("", working)
            continue

        if key_name == "checklist_tag":
            for m in pattern.finditer(working):
                raw_lines = [ln.strip() for ln in (m.group(1) or "").splitlines() if ln.strip()]
                if raw_lines and "checklist" not in extracted_ui:
                    extracted_ui["checklist"] = raw_lines
            working = pattern.sub("", working)
            continue

        for m in pattern.finditer(working):
            parsed = _safe_parse_json(m.group(1) or "")
            if parsed and key_name not in extracted_ui:
                extracted_ui[key_name] = parsed
        working = pattern.sub("", working)

    working = _UNCLOSED_INTERNAL_TAG_RE.sub("", working)

    # گام ۳: بازگرداندن دقیق بلوک‌های کد واقعی بدون تغییر
    for token, original_block in protected_blocks.items():
        working = working.replace(token, original_block)

    # یکدست‌سازی خطوط خالی متوالی بیش از ۲ خط
    cleaned_body = re.sub(r"\n{3,}", "\n\n", working).strip()
    return cleaned_body, extracted_ui


def _render_checklist_markdown(items: Sequence[Dict[str, Any]]) -> str:
    """تبدیل فهرست چک‌لیست به بخش استاندارد مارک‌داون با نمایش پیشرفت."""
    if not items:
        return ""

    total = len(items)
    done = sum(1 for it in items if bool(it.get("checked")))
    percent = int(round((done / total) * 100)) if total > 0 else 0

    lines = [
        "## چک‌لیست مراحل انجام پروژه",
        "",
        f"> **پیشرفت:** {done} از {total} ({percent}%)",
        "",
    ]
    for it in items:
        mark = "x" if bool(it.get("checked")) else " "
        title = str(it.get("title") or "").strip()
        if title:
            lines.append(f"- [{mark}] {title}")

    return "\n".join(lines)


def _render_architecture_tree_markdown(tree_data: Dict[str, Any]) -> str:
    """تبدیل ساختار درخت معماری (`architecture_tree`) به بلوک ASCII خوانا در مارک‌داون."""
    if not isinstance(tree_data, dict):
        return ""

    root_node = tree_data.get("root") if isinstance(tree_data.get("root"), dict) else tree_data
    if not isinstance(root_node, dict) or not root_node.get("name"):
        return ""

    title = str(tree_data.get("title") or "معماری و ساختار دایرکتوری پروژه").strip()
    ascii_lines: List[str] = []

    def _walk(node: Dict[str, Any], prefix: str = "", is_last: bool = True, is_root: bool = False) -> None:
        name = str(node.get("name", "project")).strip()
        children = node.get("children", [])
        has_children = isinstance(children, list) and len(children) > 0
        node_type = str(node.get("type", "folder" if has_children else "file")).lower()
        is_folder = node_type in ("folder", "dir", "directory") or has_children
        desc = str(node.get("description") or node.get("role") or node.get("desc") or "").strip()
        desc_suffix = f"  # {desc}" if desc else ""

        if is_root:
            ascii_lines.append(f"{name}/{desc_suffix}")
        else:
            connector = "└── " if is_last else "├── "
            slash = "/" if is_folder else ""
            ascii_lines.append(f"{prefix}{connector}{name}{slash}{desc_suffix}")

        if has_children:
            next_prefix = "" if is_root else (prefix + ("    " if is_last else "│   "))
            valid_children = [ch for ch in children if isinstance(ch, dict)]
            for idx, child in enumerate(valid_children):
                _walk(child, next_prefix, idx == len(valid_children) - 1, False)

    _walk(root_node, is_root=True)
    if not ascii_lines:
        return ""

    return f"## {title}\n\n```text\n" + "\n".join(ascii_lines) + "\n```"


def _render_docs_markdown(docs: Sequence[Dict[str, Any]]) -> str:
    """تبدیل کارت‌های مستندات پیشنهادی (`docs`) به فهرست لینک استاندارد مارک‌داون."""
    valid_docs = [
        d for d in (docs or [])
        if isinstance(d, dict) and not d.get("error") and (d.get("href") or d.get("title"))
    ]
    if not valid_docs:
        return ""

    lines = ["## مستندات پیشنهادی برای مطالعه بیشتر", ""]
    for doc in valid_docs:
        title = str(doc.get("title") or doc.get("href") or "منبع").strip()
        href = str(doc.get("href") or "").strip()
        body = re.sub(r"\s+", " ", str(doc.get("body") or "")).strip()
        if href:
            line = f"- [{title}]({href})"
        else:
            line = f"- **{title}**"
        if body:
            line += f" — {body}"
        lines.append(line)

    return "\n".join(lines)


def build_enriched_markdown(
    message_content: str,
    metadata: Optional[Dict[str, Any]] = None,
    checklist_items: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """
    تابع مستقل و قابل تست برای تولید متن نهایی مارک‌داون غنی‌شده (Enriched Markdown):
    ۱. YAML Frontmatter (در صورت ارسال `metadata`).
    ۲. سرصفحه خوانای انسانی (عنوان H1 + خلاصه متادیتا + `---`).
    ۳. بدنه تمیز پیام با حفظ کامل بلوک‌های کد، جداول و لیست‌ها.
    ۴. تبدیل چک‌لیست مراحل انجام پروژه به قالب `- [x]` / `- [ ]` به همراه خلاصه پیشرفت
       (و در صورت وجود درخت معماری یا مستندات پیشنهادی، درج آن‌ها به‌شکل مارک‌داون استاندارد).
    """
    meta = dict(metadata) if isinstance(metadata, dict) else {}
    sections: List[str] = []

    # ۱. استخراج فیلدهای متادیتا و ساخت YAML Frontmatter و سرصفحه خوانا
    if meta:
        title = str(meta.get("title") or "گفتگوی CCR").strip()
        language = str(meta.get("language") or "").strip()
        model = str(meta.get("model") or "").strip()
        exported_at = str(meta.get("exported_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")).strip()
        source = str(meta.get("source") or EXPORT_SOURCE_NAME).strip()

        fm_lines = [
            "---",
            f"title: {_escape_yaml_scalar(title)}",
        ]
        if language:
            fm_lines.append(f"language: {_escape_yaml_scalar(language)}")
        if model:
            fm_lines.append(f"model: {_escape_yaml_scalar(model)}")
        fm_lines.append(f"exported_at: {_escape_yaml_scalar(exported_at)}")
        fm_lines.append(f"source: {_escape_yaml_scalar(source)}")
        fm_lines.append("---")
        sections.append("\n".join(fm_lines))

        # ۲. سرصفحه خوانای انسانی (Readable Header)
        header_parts: List[str] = [f"# {title}"]
        meta_badges: List[str] = []
        if language:
            meta_badges.append(f"**زبان:** {language}")
        if model:
            meta_badges.append(f"**مدل:** {model}")
        if exported_at:
            meta_badges.append(f"**تاریخ ذخیره:** {exported_at}")

        if meta_badges:
            header_parts.append("")
            header_parts.append("> " + " | ".join(meta_badges))

        header_parts.append("")
        header_parts.append("---")
        sections.append("\n".join(header_parts))

    # ۳. پاک‌سازی بدنه پیام و استخراج داده‌های تعاملی جاسازی‌شده
    cleaned_body, embedded_ui = _extract_embedded_ui_and_clean_body(message_content)
    if cleaned_body:
        sections.append(cleaned_body)

    # ۴. رندر چک‌لیست مراحل پروژه (اولویت با checklist_items ارسالی؛ در غیر این صورت چک‌لیست استخراج‌شده)
    checked_ids: Optional[Sequence[str]] = None
    ui_state = meta.get("ui_state")
    if isinstance(ui_state, dict) and "checked_tasks" in ui_state:
        raw_checked = ui_state.get("checked_tasks")
        if isinstance(raw_checked, list):
            checked_ids = raw_checked

    raw_checklist: Optional[Sequence[Any]] = checklist_items
    if not raw_checklist:
        meta_ui = meta.get("ui_data") if isinstance(meta.get("ui_data"), dict) else {}
        raw_checklist = meta_ui.get("checklist") or embedded_ui.get("checklist")

    normalized_checklist = _normalize_checklist_items(raw_checklist, checked_ids=checked_ids)
    checklist_md = _render_checklist_markdown(normalized_checklist)
    if checklist_md:
        sections.append(checklist_md)

    # ۵. رندر اختیاری درخت معماری (در صورت وجود در ui_data یا متن پیام)
    meta_ui_dict = meta.get("ui_data") if isinstance(meta.get("ui_data"), dict) else {}
    arch_tree = (
        meta_ui_dict.get("architecture_tree")
        or meta_ui_dict.get("architecture-tree")
        or embedded_ui.get("architecture_tree")
    )
    if isinstance(arch_tree, dict):
        arch_md = _render_architecture_tree_markdown(arch_tree)
        if arch_md:
            sections.append(arch_md)

    # ۶. رندر اختیاری مستندات پیشنهادی (در صورت وجود در metadata["docs"])
    docs_list = meta.get("docs")
    if isinstance(docs_list, list) and docs_list:
        docs_md = _render_docs_markdown(docs_list)
        if docs_md:
            sections.append(docs_md)

    final_text = "\n\n".join(sec for sec in sections if sec and sec.strip()).strip()
    return (final_text + "\n") if final_text else ""


# ===================================================================
# ۴. کلاس اصلی اکسپورتر مارک‌داون هم‌الگو با PdfExporter
# ===================================================================

class MarkdownExporter(QObject):
    """
    اکسپورتر استاندارد پیام‌های هوش مصنوعی به فایل مارک‌داون غنی‌شده (`.md`) با نوشتن اتمیک UTF-8.
    امضای سیگنال `export_finished` دقیقاً هم‌نام و هم‌امضا با `PdfExporter` است.
    """

    export_finished = Signal(bool, str)  # (success, file_path_or_error_message)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)

    def export_message(
        self,
        message_content: str,
        file_path: str,
        metadata: Optional[Dict[str, Any]] = None,
        checklist_items: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """
        تولید محتوای غنی‌شده مارک‌داون و ذخیره اتمیک آن در `file_path` با انکودینگ `UTF-8` (بدون BOM)
        و پایان خط `\n`. پس از پایان عملیات، سیگنال `export_finished(success, path_or_error)` را منتشر می‌کند.
        """
        tmp_path: Optional[Path] = None
        try:
            raw_target = str(file_path or "").strip()
            if not raw_target:
                raise ValueError("مسیر فایل خروجی مارک‌داون نمی‌تواند خالی باشد.")

            target_path = Path(raw_target)
            target_path.parent.mkdir(parents=True, exist_ok=True)

            enriched_markdown = build_enriched_markdown(
                message_content=message_content,
                metadata=metadata,
                checklist_items=checklist_items,
            )

            # ذخیره اتمیک: نوشتن کامل در فایل موقت داخل همان پوشه و سپس جایگزینی اتمیک با os.replace
            fd, tmp_name = tempfile.mkstemp(
                prefix=".ccr_md_",
                suffix=".tmp",
                dir=str(target_path.parent),
            )
            tmp_path = Path(tmp_name)

            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fp:
                    fp.write(enriched_markdown)
                    fp.flush()
                    try:
                        os.fsync(fp.fileno())
                    except OSError:
                        pass
                os.replace(str(tmp_path), str(target_path))
                tmp_path = None
            finally:
                if tmp_path is not None and tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass

            self.export_finished.emit(True, str(target_path))

        except Exception as exc:
            self.export_finished.emit(False, f"خطا در ذخیره فایل مارک‌داون:\n{exc}")


__all__ = [
    "EXPORT_SOURCE_NAME",
    "build_safe_markdown_filename",
    "build_enriched_markdown",
    "MarkdownExporter",
]