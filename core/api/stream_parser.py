"""
لایه هسته و منطق برنامه (Core Layer) - پارسر JSON، معماری Generative UI و چانک‌های استریم SSE
(مسیر: core/api/stream_parser.py)

مسئولیت‌ها (توابع خالص بدون هیچ وابستگی به شبکه یا UI):
۱. پاک‌سازی و پارس ایمن بلوک‌های JSON خروجی مدل (`_sanitize_and_parse_json`).
۲. تفکیک متن اصلی پاسخ از بلوک‌های ```gen-ui و ۵ تگ تحلیلی (`parse_generative_ui`).
۳. پردازش استاندارد خطوط جریان زنده SSE (`parse_sse_line`، `extract_stream_delta`
   و تجمیع تدریجی `tool_calls` با `accumulate_tool_call_delta`).
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple


# ===================================================================
# ۱. الگوهای Regex پارسر اختصاصی Generative UI و ۵ تگ تحلیلی
# ===================================================================

_GEN_UI_FENCE_RE = re.compile(
    r"```(?:gen-ui|gen_ui|generative-ui)\s*\n?(.*?)```",
    re.DOTALL | re.IGNORECASE,
)

_GEN_UI_UNCLOSED_FENCE_RE = re.compile(
    r"```(?:gen-ui|gen_ui|generative-ui)\s*\n?.*$",
    re.DOTALL | re.IGNORECASE,
)

_ANALYTICAL_TAG_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("architecture_tree", re.compile(r"<architecture-tree\b[^>]*>\s*(.*?)\s*</architecture-tree>", re.DOTALL | re.IGNORECASE)),
    ("benchmark_chart", re.compile(r"<benchmark-chart\b[^>]*>\s*(.*?)\s*</benchmark-chart>", re.DOTALL | re.IGNORECASE)),
    ("radar_chart", re.compile(r"<radar-chart\b[^>]*>\s*(.*?)\s*</radar-chart>", re.DOTALL | re.IGNORECASE)),
    ("tradeoff_matrix", re.compile(r"<tradeoff-matrix\b[^>]*>\s*(.*?)\s*</tradeoff-matrix>", re.DOTALL | re.IGNORECASE)),
    ("code_scorecard", re.compile(r"<code-scorecard\b[^>]*>\s*(.*?)\s*</code-scorecard>", re.DOTALL | re.IGNORECASE)),
]

_ANALYTICAL_UNCLOSED_TAG_RE = re.compile(
    r"<(?:architecture-tree|benchmark-chart|radar-chart|tradeoff-matrix|code-scorecard)\b[^>]*>.*$",
    re.DOTALL | re.IGNORECASE,
)

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


# ===================================================================
# ۲. پارسر ایمن JSON و جداسازی Generative UI
# ===================================================================

def strip_think_tags(text: str) -> str:
    """حذف بلوک‌های تفکر `<think>...</think>` مدل‌های استدلالی."""
    if not text:
        return ""
    return _THINK_BLOCK_RE.sub("", str(text))


def _sanitize_and_parse_json(raw_text: str) -> Dict[str, Any]:
    """
    پاکسازی هوشمند و تبدیل رشته خروجی مدل (حاوی تگ‌های تفکر، بلوک‌های کد یا کاماهای اضافی)
    به دیکشنری معتبر پایتون بدون بروز خطا.
    """
    if not raw_text or not str(raw_text).strip():
        return {}

    cleaned = str(raw_text).strip()
    cleaned = _THINK_BLOCK_RE.sub("", cleaned).strip()
    cleaned = re.sub(r"^```(?:json|gen-ui|gen_ui|generative-ui)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"```\s*$", "", cleaned).strip()

    candidates = [
        cleaned,
        re.sub(r",\s*([\]}])", r"\1", cleaned),
    ]
    for cand in candidates:
        try:
            parsed = json.loads(cand, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

    start_idx = cleaned.find("{")
    end_idx = cleaned.rfind("}")
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        sub = cleaned[start_idx : end_idx + 1]
        for cand in (sub, re.sub(r",\s*([\]}])", r"\1", sub)):
            try:
                parsed = json.loads(cand, strict=False)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass

    return {}


def parse_generative_ui(raw_text: str) -> Tuple[str, Dict[str, Any]]:
    """
    جداسازی کامل متن اصلی پاسخ هوش مصنوعی از تمام بلوک‌های رابط کاربری پویا (Generative UI):
    - استخراج و حذف بلوک‌های ```gen-ui ... ``` (کارت‌ها، چک‌لیست، فرم‌های تعاملی و دکمه‌های چیپ).
    - استخراج و حذف ۵ تگ تحلیلی/نموداری (`architecture-tree`، `benchmark-chart`، `radar-chart`،
      `tradeoff-matrix`، `code-scorecard`).
    خروجی: `(clean_text, ui_data_dict)`
    """
    if not raw_text:
        return "", {}

    working_text = str(raw_text)
    ui_data: Dict[str, Any] = {}

    for key_name, pattern in _ANALYTICAL_TAG_PATTERNS:
        for match in pattern.finditer(working_text):
            parsed_tag = _sanitize_and_parse_json(match.group(1))
            if parsed_tag:
                ui_data[key_name] = parsed_tag
        working_text = pattern.sub("", working_text)

    working_text = _ANALYTICAL_UNCLOSED_TAG_RE.sub("", working_text)

    for match in _GEN_UI_FENCE_RE.finditer(working_text):
        parsed_block = _sanitize_and_parse_json(match.group(1))
        if isinstance(parsed_block, dict):
            for k, v in parsed_block.items():
                if v:
                    ui_data[k] = v

    working_text = _GEN_UI_FENCE_RE.sub("", working_text)
    working_text = _GEN_UI_UNCLOSED_FENCE_RE.sub("", working_text)

    if "form" in ui_data and isinstance(ui_data["form"], dict) and "forms" not in ui_data:
        ui_data["forms"] = [ui_data["form"]]

    clean_text = re.sub(r"\n{3,}", "\n\n", working_text).strip()
    return clean_text, ui_data


# ===================================================================
# ۳. پردازشگر خالص خطوط SSE، تفکیک متن/استدلال و تجمیع tool_calls در استریم
# ===================================================================

def parse_sse_line(raw_line: Any) -> Tuple[Optional[Dict[str, Any]], bool]:
    """
    پارس ایمن یک خط SSE (`data: {...}` یا `data: [DONE]`):
    - خروجی: `(payload_dict_or_none, is_done)`
    - خطوط خالی، کامنت‌های SSE (`:...`) و JSONهای ناقص بدون پرتاب خطا مدیریت می‌شوند.
    """
    if raw_line is None:
        return None, False

    line = raw_line.decode("utf-8", errors="replace") if isinstance(raw_line, bytes) else str(raw_line)
    stripped = line.strip()
    if not stripped or stripped.startswith(":"):
        return None, False

    if stripped.startswith("data:"):
        data_part = stripped[5:].strip()
    else:
        return None, False

    if data_part == "[DONE]":
        return None, True

    try:
        parsed = json.loads(data_part)
        if isinstance(parsed, dict):
            return parsed, False
    except Exception:
        pass
    return None, False


def extract_stream_delta(chunk_obj: Any) -> Dict[str, Any]:
    """
    استخراج یکنواخت `content`، `reasoning`، `tool_calls` و `usage` از یک چانک استریم
    (سازگار هم با دیکشنری‌های SSE و هم با اشیای چانک SDKهای OpenAI/Groq).
    نکته: فضای خالی و تورفتگی‌های درون `content` هرگز دست‌کاری یا strip نمی‌شوند.
    """
    result: Dict[str, Any] = {
        "content": "",
        "reasoning": "",
        "tool_calls": [],
        "finish_reason": None,
        "usage": None,
    }
    if chunk_obj is None:
        return result

    if isinstance(chunk_obj, dict):
        result["usage"] = chunk_obj.get("usage")
        choices = chunk_obj.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            return result
        choice0 = choices[0]
        result["finish_reason"] = choice0.get("finish_reason")
        delta = choice0.get("delta") or choice0.get("message") or {}
        if isinstance(delta, dict):
            if isinstance(delta.get("content"), str):
                result["content"] = delta["content"]
            reasoning_val = delta.get("reasoning_content") or delta.get("reasoning") or ""
            if isinstance(reasoning_val, str):
                result["reasoning"] = reasoning_val
            if isinstance(delta.get("tool_calls"), list):
                result["tool_calls"] = delta["tool_calls"]
        return result

    # اشیای SDK (OpenAI / Groq)
    result["usage"] = getattr(chunk_obj, "usage", None)
    choices = getattr(chunk_obj, "choices", None) or []
    if not choices:
        return result
    choice0 = choices[0]
    result["finish_reason"] = getattr(choice0, "finish_reason", None)
    delta = getattr(choice0, "delta", None) or getattr(choice0, "message", None)
    if delta is None:
        return result

    content_val = getattr(delta, "content", None)
    if isinstance(content_val, str):
        result["content"] = content_val

    reasoning_val = getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None)
    if isinstance(reasoning_val, str):
        result["reasoning"] = reasoning_val

    raw_tcs = getattr(delta, "tool_calls", None)
    if raw_tcs:
        result["tool_calls"] = list(raw_tcs)

    return result


def accumulate_tool_call_delta(
    accumulator: Dict[int, Dict[str, Any]],
    tool_call_deltas: List[Any],
) -> None:
    """
    تجمیع تدریجی تکه‌های `tool_calls` دریافتی در طول استریم بر اساس `index`
    جهت بازسازی کامل `id`، نام تابع و رشته JSON آرگومان‌ها.
    """
    for pos, tc in enumerate(tool_call_deltas or []):
        if isinstance(tc, dict):
            idx = int(tc.get("index", pos))
            tc_id = tc.get("id")
            tc_type = tc.get("type")
            func_obj = tc.get("function") or {}
            fn_name = func_obj.get("name") if isinstance(func_obj, dict) else None
            fn_args = func_obj.get("arguments") if isinstance(func_obj, dict) else None
        else:
            idx = int(getattr(tc, "index", pos) or 0)
            tc_id = getattr(tc, "id", None)
            tc_type = getattr(tc, "type", None)
            func_obj = getattr(tc, "function", None)
            fn_name = getattr(func_obj, "name", None) if func_obj is not None else None
            fn_args = getattr(func_obj, "arguments", None) if func_obj is not None else None

        entry = accumulator.setdefault(
            idx,
            {
                "id": "",
                "type": "function",
                "function": {"name": "", "arguments": ""},
            },
        )
        if tc_id:
            entry["id"] = str(tc_id)
        if tc_type:
            entry["type"] = str(tc_type)
        if fn_name:
            entry["function"]["name"] += str(fn_name)
        if fn_args:
            entry["function"]["arguments"] += str(fn_args)


__all__ = [
    "_GEN_UI_FENCE_RE",
    "_GEN_UI_UNCLOSED_FENCE_RE",
    "_ANALYTICAL_TAG_PATTERNS",
    "_ANALYTICAL_UNCLOSED_TAG_RE",
    "strip_think_tags",
    "_sanitize_and_parse_json",
    "parse_generative_ui",
    "parse_sse_line",
    "extract_stream_delta",
    "accumulate_tool_call_delta",
]