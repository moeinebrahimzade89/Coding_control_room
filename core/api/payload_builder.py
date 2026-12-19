"""
لایه هسته و منطق برنامه (Core Layer) - سازنده خالص Payload پیام‌های چت
(مسیر: core/api/payload_builder.py)

مسئولیت‌ها (بدون هیچ فراخوانی شبکه و بدون وابستگی به PySide6):
۱. تزریق شرطی یا پاک‌سازی کامل `<user_skill_profile>` و `<user_memory>` در پیام سیستمی.
۲. اعمال ایمن هوک‌های گفتگوی افزونه‌ها (`modify_system_prompt`، `on_before_send`، `on_after_response`).
۳. اعمال موقت (Ephemeral) حالت‌های ۵ گانه بازتولید پاسخ (`REGENERATE_MODIFIERS` و دمای پویا).
۴. پاک‌سازی کلیدهای داخلی رابط کاربری و تشخیص وجود ورودی تصویر (`has_images`).
"""

from __future__ import annotations

import traceback
from typing import Any, Dict, List, Optional, Tuple

from core.prompts import (
    REGENERATE_MODIFIERS,
    apply_plugin_system_prompt_hooks,
    format_skill_profile_block,
    format_user_memory_block,
    strip_skill_profile_from_prompt,
    strip_user_memory_from_prompt,
)
from data import storage


def _strip_skill_profile_block(text: str) -> str:
    """حذف کامل هرگونه بلوک `<user_skill_profile>` از متن پرامپت سیستم هنگام خاموش بودن ارسال نتایج آزمون."""
    return strip_skill_profile_from_prompt(text)


def _strip_user_memory_block(text: str) -> str:
    """حذف کامل هرگونه بلوک `<user_memory>` از متن پرامپت سیستم هنگام خاموش بودن حافظه میان‌چتی."""
    return strip_user_memory_from_prompt(text)


def _apply_regeneration_mode(
    messages: List[Dict[str, Any]],
    regen_mode: str = "normal",
) -> Tuple[List[Dict[str, Any]], Optional[float]]:
    """
    اعمال پویا و موقت (Ephemeral) حالت بازتولید پاسخ روی درخواست HTTP:
    - در حالت `creative`: دمای مدل به 0.95 افزایش می‌یابد.
    - در حالت `focused`: دمای مدل به 0.15 کاهش می‌یابد.
    - برای تمام حالت‌های غیر از `normal`، دستورالعمل متناظر از `REGENERATE_MODIFIERS`
      فقط به انتهای آرایه `messages` ارسالی اضافه می‌شود و در دیتابیس SQLite ذخیره نمی‌گردد.
    """
    mode = str(regen_mode or "normal").strip().lower()
    if mode not in REGENERATE_MODIFIERS:
        mode = "normal"

    outgoing_messages = [dict(m) for m in (messages or [])]
    temperature: Optional[float] = None

    if mode == "creative":
        temperature = 0.95
    elif mode == "focused":
        temperature = 0.15

    modifier_text = str(REGENERATE_MODIFIERS.get(mode, "") or "").strip()
    if mode != "normal" and modifier_text:
        outgoing_messages.append({
            "role": "system",
            "content": modifier_text,
        })

    return outgoing_messages, temperature


def _inject_saved_skill_profile_into_messages(
    messages: List[Dict[str, Any]],
    include_skill_profile: bool = True,
) -> List[Dict[str, Any]]:
    """
    اعمال شرط صریح تزریق یا پاکسازی پروفایل مهارتی ۵ سطحی کاربر در پرامپت سیستم چت‌های عادی:
    - در صورت `include_skill_profile is True`: خواندن از `storage` و تزریق بلوک به اولین پیام سیستمی.
    - در صورت `include_skill_profile is False`: عدم خواندن پروفایل و حذف هرگونه تگ `<user_skill_profile>`.
    """
    if not messages:
        return []

    updated = [dict(m) for m in messages]

    if include_skill_profile is not True:
        _ = format_skill_profile_block(None)
        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                msg["content"] = _strip_skill_profile_block(curr_content)
        return updated

    try:
        skill_profile = storage.get_skill_profile() if hasattr(storage, "get_skill_profile") else None
        profile_block = format_skill_profile_block(skill_profile)
        if not profile_block:
            return updated

        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                if "<user_skill_profile>" not in curr_content:
                    msg["content"] = curr_content + profile_block
                break
    except Exception:
        pass

    return updated


def _inject_saved_memory_into_messages(
    messages: List[Dict[str, Any]],
    include_memory: bool = True,
) -> List[Dict[str, Any]]:
    """
    اعمال شرط صریح تزریق یا پاکسازی حافظه بلندمدت میان‌چتی (`<user_memory>`) در پرامپت سیستم،
    کاملاً مستقل از `<user_skill_profile>` و با اولویت قطعی پارامتر `include_memory`.
    """
    if not messages:
        return []

    updated = [dict(m) for m in messages]

    if include_memory is not True:
        _ = format_user_memory_block(None)
        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                msg["content"] = _strip_user_memory_block(curr_content)
        return updated

    try:
        user_memory = storage.get_user_memory() if hasattr(storage, "get_user_memory") else None
        memory_block = format_user_memory_block(user_memory if user_memory else None)

        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                msg["content"] = _strip_user_memory_block(curr_content)

        if not memory_block:
            return updated

        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                msg["content"] = curr_content + memory_block
                break
    except Exception:
        pass

    return updated


def _prepare_messages_for_api(messages: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], bool]:
    """
    پاکسازی کلیدهای داخلی رابط کاربری (مثل attachments، docs، variants) پیش از ارسال به API
    و تشخیص وجود ورودی تصویر (Multimodal Vision Payload).
    """
    api_ready: List[Dict[str, Any]] = []
    has_images = False

    for msg in messages or []:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role", "user"))
        content = msg.get("content", "")

        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    has_images = True
            api_ready.append({"role": role, "content": content})
        else:
            api_ready.append({"role": role, "content": str(content or "")})

    return api_ready, has_images


def _apply_plugin_system_prompt_to_messages(
    messages: List[Dict[str, Any]],
    plugin_manager: Optional[Any],
) -> List[Dict[str, Any]]:
    """اعمال ایمن هوک‌های `modify_system_prompt` افزونه‌های فعال روی اولین پیام سیستمی گفتگو."""
    if not messages or plugin_manager is None:
        return messages

    updated = [dict(m) for m in messages]
    for msg in updated:
        if msg.get("role") == "system":
            curr_content = str(msg.get("content", "") or "")
            msg["content"] = apply_plugin_system_prompt_hooks(curr_content, plugin_manager)
            break
    return updated


def _apply_plugin_before_send_to_messages(
    messages: List[Dict[str, Any]],
    plugin_manager: Optional[Any],
) -> List[Dict[str, Any]]:
    """عبور آخرین پیام کاربر (متنی یا چندوجهی) از `plugin_manager.apply_before_send_hooks` پیش از ارسال."""
    if not messages or plugin_manager is None or not hasattr(plugin_manager, "apply_before_send_hooks"):
        return messages

    updated = [dict(m) for m in messages]
    for idx in range(len(updated) - 1, -1, -1):
        msg = updated[idx]
        if msg.get("role") != "user":
            continue

        content = msg.get("content", "")
        try:
            if isinstance(content, list):
                new_parts = []
                hook_applied = False
                for part in content:
                    if (
                        not hook_applied
                        and isinstance(part, dict)
                        and part.get("type") == "text"
                    ):
                        part_copy = dict(part)
                        orig_text = str(part_copy.get("text", "") or "")
                        modified_text = plugin_manager.apply_before_send_hooks(orig_text)
                        part_copy["text"] = modified_text if isinstance(modified_text, str) else orig_text
                        new_parts.append(part_copy)
                        hook_applied = True
                    else:
                        new_parts.append(dict(part) if isinstance(part, dict) else part)
                msg["content"] = new_parts
            else:
                orig_text = str(content or "")
                modified_text = plugin_manager.apply_before_send_hooks(orig_text)
                msg["content"] = modified_text if isinstance(modified_text, str) else orig_text
        except Exception:
            traceback.print_exc()
        break

    return updated


def _apply_plugin_after_response(
    response_text: str,
    plugin_manager: Optional[Any],
) -> str:
    """عبور پاسخ نهایی مدل از `plugin_manager.apply_after_response_hooks` پیش از تحویل به رابط کاربری."""
    base_text = str(response_text or "")
    if plugin_manager is None or not hasattr(plugin_manager, "apply_after_response_hooks"):
        return base_text
    try:
        modified = plugin_manager.apply_after_response_hooks(base_text)
        if isinstance(modified, str):
            return modified
    except Exception:
        traceback.print_exc()
    return base_text


def build_chat_request_payload(
    messages: List[Dict[str, Any]],
    model_id: str,
    *,
    regen_mode: str = "normal",
    include_skill_profile: bool = True,
    include_memory: bool = True,
    plugin_manager: Optional[Any] = None,
    max_tokens: int = 4096,
) -> Tuple[Dict[str, Any], bool]:
    """
    ساخت کامل و یکپارچه `request_kwargs` و پرچم `has_images` برای ارسال گفتگو به ارائه‌دهنده.
    """
    enriched_msgs = _inject_saved_skill_profile_into_messages(
        messages,
        include_skill_profile=(include_skill_profile is True),
    )
    enriched_msgs = _inject_saved_memory_into_messages(
        enriched_msgs,
        include_memory=(include_memory is True),
    )
    if plugin_manager is not None:
        enriched_msgs = _apply_plugin_system_prompt_to_messages(enriched_msgs, plugin_manager)
        enriched_msgs = _apply_plugin_before_send_to_messages(enriched_msgs, plugin_manager)

    final_msgs, dynamic_temp = _apply_regeneration_mode(enriched_msgs, regen_mode=regen_mode)
    clean_msgs, has_images = _prepare_messages_for_api(final_msgs)

    request_kwargs: Dict[str, Any] = {
        "model": model_id,
        "messages": clean_msgs,
        "max_tokens": int(max_tokens),
    }
    if dynamic_temp is not None:
        request_kwargs["temperature"] = dynamic_temp

    return request_kwargs, has_images


__all__ = [
    "_strip_skill_profile_block",
    "_strip_user_memory_block",
    "_apply_regeneration_mode",
    "_inject_saved_skill_profile_into_messages",
    "_inject_saved_memory_into_messages",
    "_prepare_messages_for_api",
    "_apply_plugin_system_prompt_to_messages",
    "_apply_plugin_before_send_to_messages",
    "_apply_plugin_after_response",
    "build_chat_request_payload",
]