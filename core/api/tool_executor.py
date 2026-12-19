"""
لایه هسته و منطق برنامه (Core Layer) - حلقه ایمن اجرای ابزارهای مدل (`ai_tool` و ابزار جستجو)
(مسیر: core/api/tool_executor.py)

مسئولیت‌ها:
۱. تجمیع ایمن تعاریف ابزارهای `ai_tool` از `PluginManager` (`_collect_plugin_ai_tools`).
۲. پارس ایمن آرگومان‌ها و اجرای ایزوله ابزار افزونه‌ها (`_execute_plugin_ai_tool_safely`).
۳. سریال‌سازی استاندارد `tool_calls` برای ارسال در دورهای بعدی مکالمه (`_serialize_tool_calls_for_message`).
۴. مدیریت حلقه تکمیل گفتگو با ابزارها (`_execute_completion_with_plugin_tools`) همراه با سقف دور مجاز،
   بررسی لغو همکاری‌جویانه (`cancel_check`) و بازگشت خودکار بدون ابزار در صورت عدم پشتیبانی مدل.
"""

from __future__ import annotations

import json
import traceback
from typing import Any, Callable, Dict, List, Optional

from core.api.errors import is_tool_unsupported_error


# سقف امن دورهای فراخوانی ابزار جهت جلوگیری از حلقه بی‌نهایت
_MAX_PLUGIN_TOOL_ROUNDS: int = 4


def _collect_plugin_ai_tools(plugin_manager: Optional[Any]) -> List[Dict[str, Any]]:
    """دریافت ایمن تعاریف ابزارهای `ai_tool` از افزونه‌های فعال برای الحاق به درخواست مدل."""
    if plugin_manager is None or not hasattr(plugin_manager, "collect_ai_tools"):
        return []
    try:
        tools = plugin_manager.collect_ai_tools()
        if isinstance(tools, list):
            return [t for t in tools if isinstance(t, dict)]
    except Exception:
        traceback.print_exc()
    return []


def _execute_plugin_ai_tool_safely(
    plugin_manager: Optional[Any],
    tool_name: str,
    raw_arguments: Any,
) -> str:
    """
    پارس ایمن آرگومان‌های ابزار و مسیریابی اجرای آن به `plugin_manager.execute_ai_tool`.
    در صورت هرگونه خطا، به‌جای متوقف کردن گفتگو یک پیام خطای متنی ایمن برای بازگشت به مدل تولید می‌کند.
    """
    clean_name = str(tool_name or "").strip()
    if not clean_name:
        return "خطا: نام ابزار فراخوانی‌شده توسط مدل نامعتبر است."

    parsed_args: Dict[str, Any] = {}
    if isinstance(raw_arguments, dict):
        parsed_args = raw_arguments
    elif isinstance(raw_arguments, str) and raw_arguments.strip():
        try:
            loaded = json.loads(raw_arguments)
            parsed_args = loaded if isinstance(loaded, dict) else {"value": loaded}
        except Exception as parse_err:
            return f"خطا در تفسیر آرگومان‌های JSON ابزار '{clean_name}': {parse_err}"

    if plugin_manager is None or not hasattr(plugin_manager, "execute_ai_tool"):
        return f"خطا: ابزار '{clean_name}' در دسترس نیست."

    try:
        if hasattr(plugin_manager, "has_ai_tool") and not plugin_manager.has_ai_tool(clean_name):
            return f"خطا: ابزار '{clean_name}' در میان افزونه‌های فعال ثبت نشده است."
        result = plugin_manager.execute_ai_tool(clean_name, parsed_args)
        return str(result if result is not None else "")
    except Exception as exc:
        traceback.print_exc()
        return f"خطای کنترل‌شده هنگام اجرای ابزار '{clean_name}': {exc}"


def _serialize_tool_calls_for_message(tool_calls: Any) -> List[Dict[str, Any]]:
    """تبدیل اشیای `tool_calls` پاسخ OpenAI/Groq به دیکشنری‌های استاندارد قابل ارسال در دور بعدی مکالمه."""
    serialized: List[Dict[str, Any]] = []
    for idx, tc in enumerate(tool_calls or []):
        tc_id = str(getattr(tc, "id", "") or f"plugin_call_{idx}")
        tc_type = str(getattr(tc, "type", "function") or "function")
        func_obj = getattr(tc, "function", None)
        func_name = str(getattr(func_obj, "name", "") or "")
        func_args = getattr(func_obj, "arguments", "{}")
        if not isinstance(func_args, str):
            try:
                func_args = json.dumps(func_args, ensure_ascii=False)
            except Exception:
                func_args = "{}"
        serialized.append({
            "id": tc_id,
            "type": tc_type,
            "function": {
                "name": func_name,
                "arguments": func_args,
            },
        })
    return serialized


def _execute_completion_with_plugin_tools(
    client: Any,
    request_kwargs: Dict[str, Any],
    plugin_manager: Optional[Any],
    plugin_tools: List[Dict[str, Any]],
    *,
    cancel_check: Optional[Callable[[], bool]] = None,
    max_rounds: int = _MAX_PLUGIN_TOOL_ROUNDS,
) -> str:
    """
    ارسال درخواست تکمیل گفتگو با پشتیبانی کامل و تاب‌آور از فراخوانی ابزارهای `ai_tool` افزونه‌ها:
    - در صورت نبود ابزار افزونه، درخواست استاندارد بدون پارامتر `tools` ارسال می‌شود.
    - در صورت عدم پشتیبانی مدل انتخاب‌شده از Function Calling، به‌صورت خودکار بدون ابزار تکرار می‌گردد.
    - هنگام دریافت `tool_calls` از مدل، ابزارهای افزونه تا سقف `max_rounds` دور به‌صورت ایزوله اجرا شده
      و در صورت فعال بودن `cancel_check`، پیش و پس از اجرای هر ابزار وضعیت لغو بررسی می‌گردد.
    """
    if cancel_check is not None and cancel_check():
        return ""

    if not plugin_tools:
        response = client.chat.completions.create(**request_kwargs)
        return response.choices[0].message.content or ""

    conversation_msgs: List[Dict[str, Any]] = list(request_kwargs.get("messages", []))
    tool_kwargs = dict(request_kwargs)
    tool_kwargs["messages"] = conversation_msgs
    tool_kwargs["tools"] = plugin_tools
    tool_kwargs["tool_choice"] = "auto"

    try:
        response = client.chat.completions.create(**tool_kwargs)
    except Exception as first_err:
        if is_tool_unsupported_error(first_err):
            fallback_kwargs = dict(request_kwargs)
            fallback_kwargs["messages"] = conversation_msgs
            response = client.chat.completions.create(**fallback_kwargs)
            return response.choices[0].message.content or ""
        raise

    assistant_msg = response.choices[0].message
    rounds = 0
    safe_max_rounds = max(1, int(max_rounds))

    while getattr(assistant_msg, "tool_calls", None) and rounds < safe_max_rounds:
        if cancel_check is not None and cancel_check():
            return assistant_msg.content or ""

        tool_calls = assistant_msg.tool_calls
        serialized_calls = _serialize_tool_calls_for_message(tool_calls)

        conversation_msgs.append({
            "role": "assistant",
            "content": assistant_msg.content or "",
            "tool_calls": serialized_calls,
        })

        for call_dict in serialized_calls:
            if cancel_check is not None and cancel_check():
                return assistant_msg.content or ""

            call_id = call_dict["id"]
            tool_name = call_dict["function"]["name"]
            raw_args = call_dict["function"]["arguments"]

            tool_output = _execute_plugin_ai_tool_safely(plugin_manager, tool_name, raw_args)
            conversation_msgs.append({
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": tool_output,
            })

            if cancel_check is not None and cancel_check():
                return assistant_msg.content or ""

        rounds += 1
        next_kwargs = dict(request_kwargs)
        next_kwargs["messages"] = conversation_msgs
        if rounds < safe_max_rounds:
            next_kwargs["tools"] = plugin_tools
            next_kwargs["tool_choice"] = "auto"

        response = client.chat.completions.create(**next_kwargs)
        assistant_msg = response.choices[0].message

    return assistant_msg.content or ""


__all__ = [
    "_MAX_PLUGIN_TOOL_ROUNDS",
    "_collect_plugin_ai_tools",
    "_execute_plugin_ai_tool_safely",
    "_serialize_tool_calls_for_message",
    "_execute_completion_with_plugin_tools",
]