"""
لایه هسته و منطق برنامه (Core Layer) - پارسر واحد JSON و معماری Generative UI (SSOT)
(مسیر: core/api/stream_parser.py)

مسئولیت‌ها (توابع خالص بدون هیچ وابستگی به شبکه یا UI):
۱. منبع واحد حقیقت برای پارس مقاوم JSON خروجی مدل (`safe_parse_json_block` با Alias سازگار
   `_sanitize_and_parse_json`).
۲. منبع واحد حقیقت برای تفکیک متن اصلی پاسخ از بلوک‌های ```gen-ui، ۵ تگ تحلیلی XML
   (`<architecture-tree>`، `<benchmark-chart>`، `<radar-chart>`، `<tradeoff-matrix>`،
   `<code-scorecard>`)، تگ اختیاری `<think>` و `[CHECKLIST]` با محافظت کامل از بلوک‌های کد واقعی
   (`parse_all_interactive_blocks` و `parse_generative_ui`).
۳. حذف توابع بلااستفاده SSE پس از تایید عدم ایمپورت آن‌ها در `core/api_client.py`.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, FrozenSet, List, Tuple


# ===================================================================
# ۱. ثابت‌ها و الگوهای منظم مرجع (Single Source of Truth)
# ===================================================================

GEN_UI_LANG_TOKENS: FrozenSet[str] = frozenset({
    "gen-ui",
    "gen_ui",
    "generative-ui",
})

# الگوی واحد بلوک‌های کد فنس‌شده (``` یا ~~~ با ۳ یا بیشتر کاراکتر) جهت تفکیک gen-ui و محافظت از کد واقعی
FENCED_BLOCK_RE: re.Pattern[str] = re.compile(
    r"(?P<fence>`{3,}|~{3,})(?P<info>[^\n]*)\n(?P<body>.*?)\n?(?P=fence)[ \t]*(?=\n|$)",
    re.DOTALL,
)

# الگوی پشتیبان برای بلوک‌های تک‌خطی احتمالی gen-ui (پس از محافظت از بلوک‌های کد واقعی)
_GEN_UI_FENCE_RE: re.Pattern[str] = re.compile(
    r"```(?:gen-ui|gen_ui|generative-ui)\s*\n?(.*?)```",
    re.DOTALL | re.IGNORECASE,
)

# الگوی بلوک بسته‌نشده gen-ui در انتهای متن (در صورت برش پاسخ مدل)
UNCLOSED_GEN_UI_RE: re.Pattern[str] = re.compile(
    r"(`{3,}|~{3,})[ \t]*(?:gen-ui|gen_ui|generative-ui)\b.*$",
    re.DOTALL | re.IGNORECASE,
)

# مشخصات ۵ تگ تحلیلی استاندارد
ANALYTICAL_TAG_SPECS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "architecture_tree",
        re.compile(r"<architecture-tree\b[^>]*>\s*(.*?)\s*</architecture-tree>", re.DOTALL | re.IGNORECASE),
    ),
    (
        "benchmark_chart",
        re.compile(r"<benchmark-chart\b[^>]*>\s*(.*?)\s*</benchmark-chart>", re.DOTALL | re.IGNORECASE),
    ),
    (
        "radar_chart",
        re.compile(r"<radar-chart\b[^>]*>\s*(.*?)\s*</radar-chart>", re.DOTALL | re.IGNORECASE),
    ),
    (
        "tradeoff_matrix",
        re.compile(r"<tradeoff-matrix\b[^>]*>\s*(.*?)\s*</tradeoff-matrix>", re.DOTALL | re.IGNORECASE),
    ),
    (
        "code_scorecard",
        re.compile(r"<code-scorecard\b[^>]*>\s*(.*?)\s*</code-scorecard>", re.DOTALL | re.IGNORECASE),
    ),
)

THINK_TAG_RE: re.Pattern[str] = re.compile(
    r"<think\b[^>]*>.*?</think>",
    re.DOTALL | re.IGNORECASE,
)

CHECKLIST_TAG_RE: re.Pattern[str] = re.compile(
    r"\[CHECKLIST\](.*?)\[/CHECKLIST\]",
    re.DOTALL | re.IGNORECASE,
)

UNCLOSED_ANALYTICAL_TAG_RE: re.Pattern[str] = re.compile(
    r"<(?:architecture-tree|benchmark-chart|radar-chart|tradeoff-matrix|code-scorecard)\b[^>]*>.*$",
    re.DOTALL | re.IGNORECASE,
)

UNCLOSED_ANALYTICAL_OR_THINK_TAG_RE: re.Pattern[str] = re.compile(
    r"<(?:architecture-tree|benchmark-chart|radar-chart|tradeoff-matrix|code-scorecard|think)\b[^>]*>.*$",
    re.DOTALL | re.IGNORECASE,
)

# نگاشت کلیدهای تحلیلی با خط‌تیره به نام استاندارد زیرخط‌دار
_HYPHEN_TO_UNDERSCORE_UI_KEYS: Dict[str, str] = {
    "architecture-tree": "architecture_tree",
    "benchmark-chart": "benchmark_chart",
    "radar-chart": "radar_chart",
    "tradeoff-matrix": "tradeoff_matrix",
    "code-scorecard": "code_scorecard",
}

# نام‌های سازگار با Facade (`core/api_client.py`)
_GEN_UI_UNCLOSED_FENCE_RE: re.Pattern[str] = UNCLOSED_GEN_UI_RE
_ANALYTICAL_TAG_PATTERNS: List[Tuple[str, re.Pattern[str]]] = list(ANALYTICAL_TAG_SPECS)
_ANALYTICAL_UNCLOSED_TAG_RE: re.Pattern[str] = UNCLOSED_ANALYTICAL_TAG_RE


# ===================================================================
# ۲. پارسر ایمن JSON و استخراج‌کننده واحد بلوک‌های تعاملی و تحلیلی
# ===================================================================

def strip_think_tags(text: str) -> str:
    """حذف بلوک‌های تفکر `<think>...</think>` مدل‌های استدلالی."""
    if not text:
        return ""
    return THINK_TAG_RE.sub("", str(text))


def safe_parse_json_block(raw_str: Any) -> Dict[str, Any]:
    """
    پاک‌سازی هوشمند و تبدیل رشته JSON درون بلوک‌های `gen-ui` یا تگ‌های تحلیلی به دیکشنری معتبر پایتون:
    - حذف تگ‌های تفکر `<think>...</think>` و فنس‌های احتمالی ` ```json ` / ` ``` `.
    - تحمل کاماهای اضافه انتهایی پیش از `}` و `]` و تبدیل آرایه سطح بالا به `{"items": parsed}`.
    - استخراج ایمن زیررشته بین اولین `{` و آخرین `}` در صورت وجود متن اضافه اطراف JSON.
    - بدون پرتاب هیچ‌گونه استثنا در برابر ورودی نامعتبر (بازگشت `{}`).
    """
    if raw_str is None or not str(raw_str).strip():
        return {}

    cleaned = str(raw_str).strip()
    cleaned = THINK_TAG_RE.sub("", cleaned).strip()
    cleaned = re.sub(r"^`{3}(?:json|gen-ui|gen_ui|generative-ui)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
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

    start_idx = cleaned.find("{")
    end_idx = cleaned.rfind("}")
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        sub = cleaned[start_idx : end_idx + 1]
        for candidate in (sub, re.sub(r",\s*([\]}])", r"\1", sub)):
            try:
                parsed = json.loads(candidate, strict=False)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass

    return {}


# نام داخلی سازگار با نسخه‌های قبلی و `core/api_client.py`
_sanitize_and_parse_json = safe_parse_json_block


def _merge_parsed_ui_block(target_ui: Dict[str, Any], parsed_block: Dict[str, Any]) -> None:
    """ادغام ایمن کلیدهای یک بلوک JSON پارس‌شده درون `target_ui` همراه با نرمال‌سازی خط‌تیره به زیرخط."""
    if not isinstance(parsed_block, dict):
        return
    for raw_key, value in parsed_block.items():
        if not value:
            continue
        key_str = str(raw_key)
        norm_key = _HYPHEN_TO_UNDERSCORE_UI_KEYS.get(key_str.strip().lower(), key_str)
        if norm_key not in target_ui:
            target_ui[norm_key] = value


def parse_all_interactive_blocks(
    raw_text: Any,
    *,
    strip_think: bool = False,
    extract_checklist_tag: bool = False,
    protect_code_blocks: bool = True,
) -> Tuple[str, Dict[str, Any]]:
    """
    استخراج‌کننده واحد (SSOT) برای پاک‌سازی و تفکیک تمام بلوک‌های رابط کاربری پویا و تحلیلی از متن:
    ۱. فاز ۱ (فنس‌ها): جداسازی بلوک‌های `gen-ui` و محافظت قطعی از بلوک‌های کد برنامه‌نویسی واقعی
       (مانند ```python ... ``` یا ```html ... ```) با Placeholder یکتا تا تگ‌های شبه‌XML داخل کد
       آموزشی هرگز دست‌کاری یا استخراج نشوند.
    ۲. فاز ۲ (تگ‌های XML و داخلی خارج از بلوک کد): استخراج و حذف ۵ تگ تحلیلی استاندارد،
       و در صورت درخواست، استخراج `[CHECKLIST]...[/CHECKLIST]` و حذف `<think>...</think>`.
    ۳. فاز ۳: بازگرداندن دقیق بلوک‌های کد محافظت‌شده و یکدست‌سازی خطوط خالی اضافی.
    """
    if raw_text is None:
        return "", {}

    text = str(raw_text).replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return "", {}

    extracted_ui: Dict[str, Any] = {}
    protected_blocks: Dict[str, str] = {}
    placeholder_counter = 0

    def _handle_fenced_block(match: re.Match[str]) -> str:
        nonlocal placeholder_counter
        info_str = (match.group("info") or "").strip().lower()
        first_token = info_str.split()[0] if info_str else ""

        if first_token in GEN_UI_LANG_TOKENS:
            parsed = safe_parse_json_block(match.group("body") or "")
            _merge_parsed_ui_block(extracted_ui, parsed)
            return ""

        if protect_code_blocks:
            token = f"\x00CCR_CODE_BLOCK_{placeholder_counter}\x00"
            placeholder_counter += 1
            protected_blocks[token] = match.group(0)
            return token

        return match.group(0)

    # فاز ۱: جداسازی بلوک‌های فنس‌شده gen-ui و محافظت از بلوک‌های کد واقعی
    working = FENCED_BLOCK_RE.sub(_handle_fenced_block, text)

    # پوشش بلوک‌های تک‌خطی احتمالی gen-ui (در حالی که کدهای واقعی قبلاً محافظت شده‌اند)
    for match in _GEN_UI_FENCE_RE.finditer(working):
        parsed = safe_parse_json_block(match.group(1) or "")
        _merge_parsed_ui_block(extracted_ui, parsed)
    working = _GEN_UI_FENCE_RE.sub("", working)
    working = UNCLOSED_GEN_UI_RE.sub("", working)

    # فاز ۲: استخراج و حذف ۵ تگ تحلیلی و تگ‌های داخلی خارج از بلوک‌های کد
    for key_name, pattern in ANALYTICAL_TAG_SPECS:
        for match in pattern.finditer(working):
            parsed_tag = safe_parse_json_block(match.group(1) or "")
            if parsed_tag and key_name not in extracted_ui:
                extracted_ui[key_name] = parsed_tag
        working = pattern.sub("", working)

    if extract_checklist_tag:
        for match in CHECKLIST_TAG_RE.finditer(working):
            raw_lines = [ln.strip() for ln in (match.group(1) or "").splitlines() if ln.strip()]
            if raw_lines and "checklist" not in extracted_ui:
                extracted_ui["checklist"] = raw_lines
        working = CHECKLIST_TAG_RE.sub("", working)

    if strip_think:
        working = THINK_TAG_RE.sub("", working)
        working = UNCLOSED_ANALYTICAL_OR_THINK_TAG_RE.sub("", working)
    else:
        working = UNCLOSED_ANALYTICAL_TAG_RE.sub("", working)

    # فاز ۳: بازگرداندن دقیق بلوک‌های کد محافظت‌شده و پاک‌سازی نهایی
    for token, original_block in protected_blocks.items():
        working = working.replace(token, original_block)

    if "form" in extracted_ui and isinstance(extracted_ui["form"], dict) and "forms" not in extracted_ui:
        extracted_ui["forms"] = [extracted_ui["form"]]

    clean_text = re.sub(r"\n{3,}", "\n\n", working).strip()
    return clean_text, extracted_ui


def parse_generative_ui(raw_text: str) -> Tuple[str, Dict[str, Any]]:
    """
    جداسازی کامل متن اصلی پاسخ هوش مصنوعی از تمام بلوک‌های رابط کاربری پویا (Generative UI)
    و ۵ تگ تحلیلی با حفظ ۱۰۰ درصدی بلوک‌های کد واقعی.
    """
    return parse_all_interactive_blocks(
        raw_text,
        strip_think=False,
        extract_checklist_tag=False,
        protect_code_blocks=True,
    )


__all__ = [
    "GEN_UI_LANG_TOKENS",
    "FENCED_BLOCK_RE",
    "UNCLOSED_GEN_UI_RE",
    "ANALYTICAL_TAG_SPECS",
    "THINK_TAG_RE",
    "CHECKLIST_TAG_RE",
    "UNCLOSED_ANALYTICAL_TAG_RE",
    "UNCLOSED_ANALYTICAL_OR_THINK_TAG_RE",
    "_GEN_UI_FENCE_RE",
    "_GEN_UI_UNCLOSED_FENCE_RE",
    "_ANALYTICAL_TAG_PATTERNS",
    "_ANALYTICAL_UNCLOSED_TAG_RE",
    "strip_think_tags",
    "safe_parse_json_block",
    "_sanitize_and_parse_json",
    "parse_all_interactive_blocks",
    "parse_generative_ui",
]