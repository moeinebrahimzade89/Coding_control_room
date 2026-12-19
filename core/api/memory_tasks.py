"""
لایه هسته و منطق برنامه (Core Layer) - موتور ساب‌ایجنت حافظه بلندمدت میان‌چتی
(مسیر: core/api/memory_tasks.py)

مسئولیت‌ها (کاملاً بدون وابستگی به PySide6 یا utils.file_processor):
۱. پاک‌سازی قطعی و یک‌باره پیام‌های همگام‌نشده از بلوک‌های کد فنس‌شده، تصاویر Base64،
   پیوست‌های `<attached_file>` و اجزای Generative UI (`_sanitize_messages_for_memory` /
   `sanitize_messages_for_memory`).
۲. دسته‌بندی متناسب با پنجره متنی مدل (`_chunk_sanitized_messages`) و قالب‌بندی زمانی مکالمه.
۳. فراخوانی مدل سریع/اقتصادی با زنجیره Fallback ایمن و دمای پایین (`_call_memory_consolidator_llm`
   و `update_user_memory` / `consolidate_user_memory` با پشتیبانی از `pre_sanitized=True`).
4. همگام‌سازی تک‌گفتگو (`sync_single_chat_memory`) و همگام‌سازی کامل تاریخچه (`sync_all_unsynced_chats_memory`)
   بدون پاک‌سازی مضاعف و با حفظ دقیق `last_memory_msg_id` از روی پیام‌های خام.
"""

from __future__ import annotations

import re
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.api.errors import mask_sensitive_text
from core.api.models_registry import (
    get_fast_fallback_model_name,
    get_groq_model_name,
    get_memory_model_name,
)
from core.api.providers import get_cheap_client, get_groq_client, get_main_client
from core.api.stream_parser import parse_generative_ui
from core.prompts import (
    MEMORY_CONSOLIDATOR_PROMPT,
    strip_skill_profile_from_prompt,
    strip_user_memory_from_prompt,
)
from data import storage
from data.repositories.memory_repo import get_user_memory_revision


# الگوهای پاک‌سازی قطعی کدهای فنس‌شده و تگ‌های غیرمتنی پیش از ارسال به ساب‌ایجنت حافظه
_FENCED_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~", re.MULTILINE)
_UNCLOSED_FENCED_CODE_RE = re.compile(r"(?:```|~~~)[\s\S]*$", re.MULTILINE)
_ATTACHED_FILE_TAG_RE = re.compile(r"<attached_file\b[^>]*>.*?</attached_file>", re.DOTALL | re.IGNORECASE)
_THINK_TAG_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_EXTRA_GEN_UI_XML_RE = re.compile(
    r"<(?:gen-ui|gen_ui|interactive-form|checklist|cards|quiz|chart)\b[^>]*>.*?</(?:gen-ui|gen_ui|interactive-form|checklist|cards|quiz|chart)>",
    re.DOTALL | re.IGNORECASE,
)

# قفل سراسری جهت تضمین عدم تداخل هم‌زمان دو عملیات به‌روزرسانی حافظه در کل فرآیند
_MEMORY_SYNC_MUTEX = threading.Lock()
_MEMORY_BATCH_MAX_CHARS = 18000


def _sanitize_messages_for_memory(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    لایه پاک‌سازی قطعی (Sanitizer) روی پیام‌های همگام‌نشده پیش از ارسال به ساب‌ایجنت حافظه:
    - استخراج صرفاً متن در پیام‌های چندوجهی (حذف تصاویر Base64 و `<attached_file>`).
    - جداسازی و حذف تمام اجزای Generative UI و ۵ تگ تحلیلی.
    - حذف کامل بلوک‌های کد فنس‌شده (```...``` و ~~~...~~~).
    - نادیده گرفتن پیام‌هایی که پس از پاک‌سازی فاقد متن معنادار باشند.
    """
    if not isinstance(messages, list) or not messages:
        return []

    sanitized: List[Dict[str, Any]] = []

    for msg in messages:
        if not isinstance(msg, dict):
            continue

        role = str(msg.get("role", "")).strip().lower()
        if role not in ("user", "assistant"):
            continue

        raw_content = msg.get("content", "")
        if isinstance(raw_content, list):
            text_parts = [
                str(part.get("text", ""))
                for part in raw_content
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            text = "\n".join(t for t in text_parts if t)
        else:
            text = str(raw_content or "")

        if not text.strip():
            continue

        text = _THINK_TAG_RE.sub("", text)
        if "<attached_file" in text.lower():
            text = _ATTACHED_FILE_TAG_RE.sub("", text)

        text, _ = parse_generative_ui(text)
        text = _EXTRA_GEN_UI_XML_RE.sub("", text)

        text = _FENCED_CODE_BLOCK_RE.sub("", text)
        text = _UNCLOSED_FENCED_CODE_RE.sub("", text)

        cleaned_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        clean_text = "\n".join(cleaned_lines).strip()

        meaningful_chars = re.sub(r"[\s\W_]+", "", clean_text, flags=re.UNICODE)
        if len(meaningful_chars) < 2:
            continue

        entry: Dict[str, Any] = {
            "role": role,
            "content": clean_text,
            "chat_title": str(msg.get("chat_title", "بدون عنوان") or "بدون عنوان"),
            "language": str(msg.get("language", "Python") or "Python"),
        }
        if "msg_id" in msg:
            entry["msg_id"] = msg["msg_id"]
        if "chat_id" in msg:
            entry["chat_id"] = msg["chat_id"]

        sanitized.append(entry)

    return sanitized


# نام عمومی معادل برای استفاده خوانا و تست‌ها
sanitize_messages_for_memory = _sanitize_messages_for_memory


def _format_sanitized_messages_transcript(sanitized_messages: List[Dict[str, Any]]) -> str:
    """قالب‌بندی پیام‌های پاک‌سازی‌شده به ترتیب زمانی همراه با عنوان و زبان هر چت."""
    blocks: List[str] = []
    current_chat_header: Optional[Tuple[str, str]] = None

    for item in sanitized_messages:
        title = str(item.get("chat_title", "بدون عنوان"))
        lang = str(item.get("language", "Python"))
        header_key = (title, lang)
        if header_key != current_chat_header:
            blocks.append(f"\n--- [گفتگو: «{title}» | زبان: {lang}] ---")
            current_chat_header = header_key

        role_fa = "کاربر" if item.get("role") == "user" else "مربی هوش مصنوعی"
        blocks.append(f"{role_fa}: {item.get('content', '')}")

    return "\n".join(blocks).strip()


def _chunk_sanitized_messages(
    sanitized_messages: List[Dict[str, Any]],
    max_chars: int = _MEMORY_BATCH_MAX_CHARS,
) -> List[List[Dict[str, Any]]]:
    """تقسیم ایمن پیام‌های پاک‌سازی‌شده به دسته‌های متناسب با پنجره متنی مدل."""
    if not sanitized_messages:
        return []

    batches: List[List[Dict[str, Any]]] = []
    current_batch: List[Dict[str, Any]] = []
    current_len = 0

    for msg in sanitized_messages:
        msg_len = len(str(msg.get("content", ""))) + 64
        if current_batch and (current_len + msg_len > max_chars):
            batches.append(current_batch)
            current_batch = []
            current_len = 0
        current_batch.append(msg)
        current_len += msg_len

    if current_batch:
        batches.append(current_batch)

    return batches


def _clean_memory_subagent_output(raw_output: str) -> str:
    """پاک‌سازی خروجی متنی ساب‌ایجنت حافظه از تگ‌های تفکر یا فنس‌های مارک‌داون اضافی."""
    if not raw_output:
        return ""
    cleaned = _THINK_TAG_RE.sub("", str(raw_output)).strip()
    cleaned = strip_user_memory_from_prompt(cleaned)
    cleaned = strip_skill_profile_from_prompt(cleaned)
    cleaned = re.sub(r"^```(?:markdown|md|text)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"```\s*$", "", cleaned).strip()
    return cleaned


def _call_memory_consolidator_llm(current_summary: str, transcript_text: str) -> Tuple[bool, str]:
    """
    فراخوانی مدل سریع و اقتصادی با دمای پایین (temperature=0.2) برای تجمیع تدریجی حافظه
    همراه با زنجیره Fallback ایمن بین کلاینت سبک/اقتصادی، سرور اصلی و Groq.
    """
    summary_section = (
        current_summary.strip()
        if current_summary and current_summary.strip()
        else "(هنوز هیچ حافظه‌ای برای کاربر ثبت نشده است — این اولین تجمیع است.)"
    )

    user_prompt = (
        "### پروفایل حافظه فعلی کاربر (current_memory_summary):\n"
        f"{summary_section}\n\n"
        "### متن پاک‌سازی‌شده مکالمات جدید (به ترتیب زمانی؛ کدها و اجزای UI حذف شده‌اند):\n"
        f"{transcript_text}\n\n"
        "بر اساس دستورالعمل‌های سیستمی، پروفایل حافظه جدید و یکپارچه کاربر را دقیقاً در قالب ۴ بخشی استاندارد "
        "(حداکثر ۴۰۰ تا ۵۰۰ کلمه و بدون اشاره به سطح/نمره آزمون) تولید کن."
    )

    messages = [
        {"role": "system", "content": MEMORY_CONSOLIDATOR_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    cheap_model = get_memory_model_name()
    fast_fallback_model = get_fast_fallback_model_name()
    groq_model = get_groq_model_name()

    cheap_client = get_cheap_client()
    main_client = get_main_client()
    groq_client = get_groq_client()

    attempts: List[Tuple[str, Any, str, int]] = []
    if cheap_client:
        attempts.append(("cheap", cheap_client, cheap_model, 1400))
    if main_client:
        if cheap_model != fast_fallback_model or not cheap_client:
            attempts.append(("main_fast", main_client, fast_fallback_model, 1400))
    if groq_client:
        attempts.append(("groq", groq_client, groq_model, 2048))

    if not attempts:
        return False, "هیچ کلید API فعالی برای به‌روزرسانی حافظه میان‌چتی تنظیم نشده است."

    last_error = "خطای نامشخص در ارتباط با ساب‌ایجنت حافظه"

    for label, client, model_name, max_toks in attempts:
        try:
            active_client = client
            if label == "cheap" and hasattr(client, "with_options"):
                active_client = client.with_options(timeout=22.0)

            response = active_client.chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=0.2,
                max_tokens=max_toks,
            )
            raw_reply = response.choices[0].message.content or ""
            cleaned_reply = _clean_memory_subagent_output(raw_reply)
            if cleaned_reply and len(cleaned_reply) >= 20:
                return True, cleaned_reply
            last_error = f"پاسخ خالی یا نامعتبر از مدل ({model_name})"
        except Exception as e:
            last_error = mask_sensitive_text(str(e))
            print(f"[Memory Sub-Agent] Attempt '{label}' ({model_name}) failed: {last_error}")

    return False, f"خطا در به‌روزرسانی حافظه میان‌چتی:\n{last_error}"


def update_user_memory(
    current_summary: str,
    unsynced_messages: List[Dict[str, Any]],
    *,
    pre_sanitized: bool = False,
) -> Tuple[bool, str]:
    """
    ساب‌ایجنت تجمیع تدریجی حافظه بلندمدت میان‌چتی:
    ۱. در حالت پیش‌فرض (`pre_sanitized=False`)، پیام‌های ورودی را از کدها و اجزای Generative UI پاک‌سازی می‌کند؛
       در حالت `pre_sanitized=True`، بدون اجرای مجدد Regexها مستقیماً لیست ازپیش‌پاک‌سازی‌شده را مصرف می‌نماید.
    ۲. بدون مصرف توکن در صورت نبود متن معنادار.
    ۳. پردازش دسته‌ای با دمای 0.2 و حفظ `last_memory_msg_id` در صورت بروز خطای شبکه.
    """
    if pre_sanitized:
        sanitized_messages = (
            [m for m in unsynced_messages if isinstance(m, dict)]
            if isinstance(unsynced_messages, list)
            else []
        )
    else:
        sanitized_messages = _sanitize_messages_for_memory(unsynced_messages)

    if not sanitized_messages:
        return True, str(current_summary or "").strip()

    batches = _chunk_sanitized_messages(sanitized_messages, max_chars=_MEMORY_BATCH_MAX_CHARS)
    running_summary = str(current_summary or "").strip()

    for batch in batches:
        transcript = _format_sanitized_messages_transcript(batch)
        if not transcript:
            continue
        ok, result_or_err = _call_memory_consolidator_llm(running_summary, transcript)
        if not ok:
            return False, result_or_err
        running_summary = result_or_err

    return True, running_summary


# نام عمومی معادل برای سازگاری کامل با مستندات فنی و تست‌ها
consolidate_user_memory = update_user_memory


def sync_single_chat_memory(
    chat_id: str,
    is_cancelled_cb: Optional[Callable[[], bool]] = None,
) -> Tuple[bool, str, str, bool]:
    """
    همگام‌سازی افزایشی یک گفتگو با رعایت قطعی سوییچ `use_memory` گفتگو، گارد نسخه `expected_revision`
    برای محافظت از ویرایش/پاک‌سازی دستی کاربر، و کنترل سلامت طول تاریخچه پیش از ثبت `last_memory_msg_id`.
    """
    if not storage.get_chat_memory_enabled(chat_id):
        return True, storage.get_user_memory(), "حافظه میان‌چتی برای این گفتگو غیرفعال است.", False

    unsynced = storage.get_unsynced_messages(chat_id)
    if not unsynced:
        return True, storage.get_user_memory(), "پیام جدیدی برای همگام‌سازی در این گفتگو وجود ندارد.", False

    # محاسبه قطعی شناسه آخرین پیام از روی لیست خام پیش از حذف پیام‌های صرفاً کدی
    last_msg_id = max(int(m.get("msg_id", 0) or 0) for m in unsynced)
    start_revision = get_user_memory_revision()
    current_summary = storage.get_user_memory()

    sanitized = _sanitize_messages_for_memory(unsynced)
    if not sanitized:
        if (
            storage.get_chat_memory_enabled(chat_id)
            and len(storage.get_chat_messages(chat_id)) >= last_msg_id
        ):
            storage.mark_chat_memory_synced(chat_id, last_msg_id)
        return True, current_summary, "پیام‌های اخیر فاقد متن جدید برای ثبت در حافظه بودند.", False

    ok, new_summary_or_err = update_user_memory(current_summary, sanitized, pre_sanitized=True)
    if not ok:
        return False, new_summary_or_err, "خطا در ارتباط با ساب‌ایجنت حافظه؛ پیام‌ها برای تلاش بعدی حفظ شدند.", False

    if is_cancelled_cb is not None and is_cancelled_cb():
        return False, "عملیات همگام‌سازی لغو شد.", "لغو شد.", False

    if not storage.get_chat_memory_enabled(chat_id):
        return True, storage.get_user_memory(), "حافظه میان‌چتی برای این گفتگو غیرفعال است.", False

    saved = storage.save_user_memory(new_summary_or_err, expected_revision=start_revision)
    if not saved:
        return (
            True,
            storage.get_user_memory(),
            "حافظه حین همگام‌سازی توسط کاربر تغییر کرد؛ تغییرات دستی شما حفظ شد.",
            False,
        )

    fresh_chat = storage.get_chat_by_id(chat_id)
    if fresh_chat is not None and len(fresh_chat.get("messages", [])) >= last_msg_id:
        storage.mark_chat_memory_synced(chat_id, last_msg_id)
    return True, new_summary_or_err, "حافظه میان‌چتی با موفقیت به‌روزرسانی شد.", True


def sync_all_unsynced_chats_memory(
    is_cancelled_cb: Optional[Callable[[], bool]] = None,
) -> Tuple[bool, str, str, bool]:
    """
    ساخت اولیه تاریخچه (Bootstrapping) یا همگام‌سازی دستی کامل:
    پردازش چت‌های همگام‌نشده دارای حافظه فعال از قدیمی‌ترین به جدیدترین با گارد نسخه
    `expected_revision` و بررسی سلامت تاریخچه و `use_memory` پیش از به‌روزرسانی نشانگرها.
    """
    pending_chats = storage.get_all_unsynced_chats()
    current_summary = storage.get_user_memory()

    if not pending_chats:
        return True, current_summary, "تمام گفتگوها پیش‌تر با حافظه میان‌چتی همگام‌سازی شده‌اند.", False

    running_summary = current_summary
    synced_chats_count = 0
    any_changed = False

    chat_batches: List[List[Tuple[str, int, List[Dict[str, Any]]]]] = []
    curr_batch: List[Tuple[str, int, List[Dict[str, Any]]]] = []
    curr_chars = 0

    for chat_entry in pending_chats:
        if is_cancelled_cb is not None and is_cancelled_cb():
            return False, "عملیات همگام‌سازی لغو شد.", "لغو شد.", any_changed

        cid = chat_entry["chat_id"]
        latest_id = int(chat_entry["latest_msg_id"])
        sanitized_msgs = _sanitize_messages_for_memory(chat_entry.get("messages", []))

        if not sanitized_msgs:
            if (
                storage.get_chat_memory_enabled(cid)
                and len(storage.get_chat_messages(cid)) >= latest_id
            ):
                storage.mark_chat_memory_synced(cid, latest_id)
            continue

        entry_chars = sum(len(str(m.get("content", ""))) + 64 for m in sanitized_msgs)
        if curr_batch and (curr_chars + entry_chars > _MEMORY_BATCH_MAX_CHARS):
            chat_batches.append(curr_batch)
            curr_batch = []
            curr_chars = 0

        curr_batch.append((cid, latest_id, sanitized_msgs))
        curr_chars += entry_chars

    if curr_batch:
        chat_batches.append(curr_batch)

    if not chat_batches:
        return True, running_summary, "پیام متنی جدیدی برای افزودن به حافظه یافت نشد.", False

    for batch in chat_batches:
        if is_cancelled_cb is not None and is_cancelled_cb():
            return False, "عملیات همگام‌سازی لغو شد.", "لغو شد.", any_changed

        combined_msgs: List[Dict[str, Any]] = []
        for _, _, s_msgs in batch:
            combined_msgs.extend(s_msgs)

        batch_start_rev = get_user_memory_revision()
        running_summary = storage.get_user_memory()

        ok, result_or_err = update_user_memory(running_summary, combined_msgs, pre_sanitized=True)
        if not ok:
            return False, result_or_err, "خطای شبکه هنگام به‌روزرسانی حافظه؛ داده‌های همگام‌نشده حفظ شدند.", any_changed

        if is_cancelled_cb is not None and is_cancelled_cb():
            return False, "عملیات همگام‌سازی لغو شد.", "لغو شد.", any_changed

        saved = storage.save_user_memory(result_or_err, expected_revision=batch_start_rev)
        if not saved:
            return (
                True,
                storage.get_user_memory(),
                "حافظه حین همگام‌سازی توسط کاربر تغییر کرد؛ تغییرات دستی شما حفظ شد.",
                any_changed,
            )

        running_summary = result_or_err
        for cid, latest_id, _ in batch:
            fresh_chat = storage.get_chat_by_id(cid)
            if fresh_chat is None:
                continue
            raw_use_mem = fresh_chat.get("use_memory", 1)
            chat_mem_on = True if raw_use_mem is None else bool(int(raw_use_mem))
            if chat_mem_on and len(fresh_chat.get("messages", [])) >= latest_id:
                storage.mark_chat_memory_synced(cid, latest_id)
                synced_chats_count += 1
        any_changed = True

    return (
        True,
        running_summary,
        f"حافظه میان‌چتی با تحلیل {synced_chats_count} گفتگو با موفقیت به‌روزرسانی شد.",
        any_changed,
    )


__all__ = [
    "_FENCED_CODE_BLOCK_RE",
    "_UNCLOSED_FENCED_CODE_RE",
    "_ATTACHED_FILE_TAG_RE",
    "_THINK_TAG_RE",
    "_EXTRA_GEN_UI_XML_RE",
    "_MEMORY_SYNC_MUTEX",
    "_MEMORY_BATCH_MAX_CHARS",
    "_sanitize_messages_for_memory",
    "sanitize_messages_for_memory",
    "_format_sanitized_messages_transcript",
    "_chunk_sanitized_messages",
    "_clean_memory_subagent_output",
    "_call_memory_consolidator_llm",
    "update_user_memory",
    "consolidate_user_memory",
    "sync_single_chat_memory",
    "sync_all_unsynced_chats_memory",
]