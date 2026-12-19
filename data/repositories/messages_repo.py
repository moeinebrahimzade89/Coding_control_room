"""
لایه مدیریت داده‌ها (Data Layer) - ریپازیتوری پیام‌ها، پیوست‌ها و وضعیت UI (مسیر: data/repositories/messages_repo.py)

مسئولیت‌ها:
۱. بهینه‌سازی، سبک‌سازی و استانداردسازی متادیتای پیوست‌ها (`sanitize_attachment_metadata`)
   و تضمین وجود شناسه یکتای عددی پایدار (`id`) روی تمام پیام‌ها (`_ensure_message_ids`).
۲. خواندن و افزودن پیام‌ها (`get_chat_messages`، `add_message`).
۳. پشتیبانی کامل و اتمیک از ویرایش پیام کاربر و کوتاه‌سازی تاریخچه (`get_trailing_messages_info`
   و `update_user_message_and_truncate`) با حفظ کامل پیوست‌ها، وضعیت پین، عنوان و رنگ گفتگو.
۴. مدیریت وضعیت تعاملی پیام‌ها (`ui_state`، `ui_data`) و استخراج استاندارد چک‌لیست‌ها (`get_message_checklist_items`).
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from data.repositories.connection import _get_connection

logger = logging.getLogger(__name__)


# الگوی استخراج بلوک‌های <attached_file> جهت حفظ خودکار پیوست‌های متنی/کد/PDF هنگام ویرایش پیام کاربر
_ATTACHED_FILE_BLOCK_RE = re.compile(
    r"<attached_file\b[^>]*>.*?</attached_file>",
    re.DOTALL | re.IGNORECASE,
)


# ===================================================================
# ۱. بهینه‌سازی متادیتای پیوست‌ها و نرمال‌سازی ساختار پیام‌ها
# ===================================================================

def sanitize_attachment_metadata(att: Any) -> Optional[Dict[str, Any]]:
    """
    پاکسازی و سبک‌سازی متادیتای یک فایل پیوست پیش از ذخیره در دیتابیس SQLite:
    - صرفاً فیلدهای سبک (نام، پسوند، حجم، دسته‌بندی، زبان و بندانگشتی کوچک) را نگه می‌دارد.
    - رشته‌های سنگین Base64 اصلی (`data_url`) یا متن خام فایل (`extracted_text`) را حذف می‌کند
      تا از افزایش بی‌رویه حجم `chat_history.db` جلوگیری شود و سرعت بارگذاری بالا بماند.
    """
    if hasattr(att, "to_db_metadata") and callable(att.to_db_metadata):
        return att.to_db_metadata()

    if not isinstance(att, dict):
        return None

    clean_meta: Dict[str, Any] = {
        "id": str(att.get("id") or uuid.uuid4()),
        "name": str(att.get("name", "file")),
        "extension": str(att.get("extension", "")),
        "category": str(att.get("category", "code")),
        "language": str(att.get("language", "text")),
        "size_bytes": int(att.get("size_bytes", 0) or 0),
        "size_label": str(att.get("size_label", "0 B")),
        "mime_type": str(att.get("mime_type", "text/plain")),
    }

    if att.get("page_count"):
        try:
            clean_meta["page_count"] = int(att["page_count"])
        except (ValueError, TypeError) as exc:
            logger.debug("Ignoring invalid attachment page_count value: %s", exc)

    if att.get("truncated"):
        clean_meta["truncated"] = bool(att["truncated"])

    # برای تصاویر، فقط بندانگشتی کوچک (Thumbnail) را در صورت کم‌حجم بودن (زیر ۴۵ کیلوبایت) نگه می‌داریم
    thumb = att.get("thumbnail") or att.get("thumbnail_data_url") or ""
    if clean_meta["category"] == "image" and isinstance(thumb, str) and thumb.startswith("data:image/"):
        if len(thumb) <= 45_000:
            clean_meta["thumbnail"] = thumb

    return clean_meta


def _parse_positive_int_id(raw_id: Any) -> int:
    """تبدیل ایمن شناسه پیام (عددی یا رشته عددی) به عدد صحیح مثبت؛ در غیر این صورت 0 برمی‌گرداند."""
    if isinstance(raw_id, bool) or raw_id is None:
        return 0
    if isinstance(raw_id, int):
        return raw_id if raw_id > 0 else 0
    if isinstance(raw_id, str):
        cleaned = raw_id.strip()
        if cleaned.isdigit():
            val = int(cleaned)
            return val if val > 0 else 0
    return 0


def _ensure_message_ids(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    تضمین وجود شناسه عددی یکتا و پایدار (`id`) برای تمامی پیام‌های یک گفتگو:
    - شناسه‌های عددی معتبر (اعم از int یا رشته عددی) و تکراری‌نشده موجود حفظ می‌شوند.
    - به پیام‌های قدیمی یا تازه‌اضافه‌شده که فاقد `id` هستند، به‌صورت صعودی و قطعی شناسه جدید
      (`max_id + 1`) تخصیص داده می‌شود تا قابلیت ویرایش فوری روی پیام‌های قدیمی و جدید دقیق عمل کند.
    """
    if not isinstance(messages, list):
        return []

    max_id = 0
    for msg in messages:
        if isinstance(msg, dict):
            parsed_id = _parse_positive_int_id(msg.get("id"))
            if parsed_id > max_id:
                max_id = parsed_id

    used_ids = set()
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        parsed_id = _parse_positive_int_id(msg.get("id"))
        if parsed_id > 0 and parsed_id not in used_ids:
            msg["id"] = parsed_id
            used_ids.add(parsed_id)
        else:
            max_id += 1
            msg["id"] = max_id
            used_ids.add(max_id)

    return messages


def _sanitize_messages_for_storage(messages: list) -> List[Dict[str, Any]]:
    """
    پاکسازی لیست پیام‌ها پیش از سریال‌سازی JSON در دیتابیس:
    - اطمینان از اینکه فیلد `content` در دیتابیس همیشه به صورت رشته متنی ذخیره می‌شود (نه آرایه سنگین image_url).
    - حذف کلیدهای موقت جلسه (`image_data_urls`، `data_url`) و نگهداری متادیتای سبک در فیلد `attachments`.
    - تضمین وجود شناسه یکتای عددی `id` روی هر پیام جهت پشتیبانی از ویرایش و کوتاه‌سازی تاریخچه.
    """
    if not isinstance(messages, list):
        return []

    sanitized_list: List[Dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue

        msg_copy = dict(msg)

        # ۱. اگر content به صورت آرایه چندوجهی (text + image_url) بود، فقط بخش متنی را برای دیتابیس استخراج کن
        content_val = msg_copy.get("content", "")
        if isinstance(content_val, list):
            text_parts = [
                str(part.get("text", ""))
                for part in content_val
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            msg_copy["content"] = "\n".join(t for t in text_parts if t).strip()
        else:
            msg_copy["content"] = str(content_val or "")

        # ۲. حذف آرایه موقت تصاویر Base64 باکیفیت از دیکشنری پیام
        msg_copy.pop("image_data_urls", None)

        # ۳. استانداردسازی و سبک‌سازی لیست پیوست‌ها (attachments)
        raw_attachments = msg_copy.get("attachments")
        if isinstance(raw_attachments, list):
            clean_attachments = []
            for att in raw_attachments:
                clean_att = sanitize_attachment_metadata(att)
                if clean_att is not None:
                    clean_attachments.append(clean_att)
            if clean_attachments:
                msg_copy["attachments"] = clean_attachments
            else:
                msg_copy.pop("attachments", None)
        elif "attachments" in msg_copy:
            msg_copy.pop("attachments", None)

        sanitized_list.append(msg_copy)

    return _ensure_message_ids(sanitized_list)


def _normalize_loaded_messages(raw_messages_json: str) -> List[Dict[str, Any]]:
    """تبدیل ایمن رشته JSON پیام‌ها از دیتابیس به لیست استاندارد همراه با شناسه `id` و سازگاری عقب‌رو برای پیوست‌ها."""
    if not raw_messages_json:
        return []
    try:
        messages = json.loads(raw_messages_json)
        if not isinstance(messages, list):
            return []
        cleaned_msgs: List[Dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            if "attachments" in msg and not isinstance(msg["attachments"], list):
                msg["attachments"] = []
            cleaned_msgs.append(msg)
        return _ensure_message_ids(cleaned_msgs)
    except (json.JSONDecodeError, TypeError) as exc:
        logger.warning("Failed to decode stored chat messages JSON: %s", exc)
        return []


# ===================================================================
# ۲. خواندن و افزودن پیام‌ها و عملیات ویرایش + کوتاه‌سازی اتمیک (Edit & Resend)
# ===================================================================

def get_chat_messages(chat_id: str) -> List[Dict[str, Any]]:
    """
    واکشی فهرست استاندارد پیام‌های یک گفتگو شامل شناسه یکتای عددی (`id`)، نقش (`role`)،
    متن خام (`content`) و متادیتای پیوست‌ها (`attachments`).
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return []
    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT messages FROM chats WHERE id = ?",
                (clean_id,),
            ).fetchone()
            if row is None:
                return []
            return _normalize_loaded_messages(row["messages"])
    except sqlite3.Error as exc:
        logger.warning("Failed to load messages for chat '%s': %s", clean_id, exc)
        return []


# نام معادل برای سازگاری کامل با مستندات فنی
get_messages = get_chat_messages


def add_message(chat_id: str, message: Dict[str, Any]) -> int:
    """
    درج اتمیک یک پیام جدید در انتهای فهرست پیام‌های گفتگوی مشخص و بازگرداندن شناسه عددی یکتای
    ساخته‌شده (`message_id`) تا لایه رابط کاربری بلافاصله پس از ارسال پیام به شناسه واقعی آن دسترسی داشته باشد.
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id or not isinstance(message, dict):
        return 0

    now_iso = datetime.now().isoformat(timespec="seconds")
    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT messages FROM chats WHERE id = ?",
                (clean_id,),
            ).fetchone()
            if row is None:
                return 0

            messages = _normalize_loaded_messages(row["messages"])
            next_id = max((int(m.get("id") or 0) for m in messages), default=0) + 1

            new_msg = dict(message)
            new_msg["id"] = next_id
            new_msg.setdefault("created_at", now_iso)
            messages.append(new_msg)

            clean_messages = _sanitize_messages_for_storage(messages)
            assigned_id = int(clean_messages[-1].get("id") or next_id) if clean_messages else 0

            conn.execute(
                "UPDATE chats SET messages = ?, updated_at = ? WHERE id = ?",
                (json.dumps(clean_messages, ensure_ascii=False), now_iso, clean_id),
            )
            return assigned_id
    except sqlite3.Error as exc:
        logger.warning("Failed to add message to chat '%s': %s", clean_id, exc)
        return 0


# نام معادل برای سازگاری کامل با مستندات فنی
save_message = add_message


def _find_message_index_by_id(messages: List[Dict[str, Any]], message_id: int) -> int:
    """
    یافتن اندیس (۰-مبنا) پیام متناظر با `message_id` در فهرست پیام‌های نرمال‌شده یک گفتگو.
    از تطبیق ایمن با `_parse_positive_int_id` و مسیر جایگزین برای شناسه‌های ترتیبی ۱-مبنا پشتیبانی می‌کند.
    """
    target_id = _parse_positive_int_id(message_id)
    if target_id <= 0 or not isinstance(messages, list):
        return -1

    for idx, msg in enumerate(messages):
        if isinstance(msg, dict) and _parse_positive_int_id(msg.get("id")) == target_id:
            return idx

    # مسیر جایگزین ایمن برای پیام‌های قدیمی که شناسه ترتیبی (۱-مبنا) داشته‌اند
    fallback_idx = target_id - 1
    if 0 <= fallback_idx < len(messages) and isinstance(messages[fallback_idx], dict):
        if _parse_positive_int_id(messages[fallback_idx].get("id")) == 0:
            return fallback_idx

    return -1


def get_trailing_messages_info(chat_id: str, message_id: int) -> Dict[str, int]:
    """
    بررسی پیام‌های ثبت‌شده پس از `message_id` در یک گفتگو برای سیاست تایید هوشمند:
    - `total_after`: تعداد کل پیام‌های پس از این پیام (`id > message_id`).
    - `user_turns_after`: تعداد پیام‌های کاربر (`role == 'user'`) پس از این پیام.
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return {"total_after": 0, "user_turns_after": 0}

    messages = get_chat_messages(clean_id)
    target_idx = _find_message_index_by_id(messages, message_id)
    if target_idx < 0:
        return {"total_after": 0, "user_turns_after": 0}

    trailing_slice = messages[target_idx + 1 :]
    total_after = len(trailing_slice)
    user_turns_after = sum(
        1
        for m in trailing_slice
        if isinstance(m, dict) and str(m.get("role", "")).strip().lower() == "user"
    )
    return {
        "total_after": total_after,
        "user_turns_after": user_turns_after,
    }


def _merge_edited_text_with_existing_attached_files(
    original_content: str,
    new_user_text: str,
) -> str:
    """
    حفظ خودکار بلوک‌های `<attached_file ...>...</attached_file>` موجود در پیام اصلی کاربر
    هنگام ویرایش متن، تا محتوای فایل‌های کد/متن/PDF پیوست‌شده به آن پیام هرگز در ویرایش از دست نروند.
    """
    cleaned_new = str(new_user_text or "").strip()
    if "<attached_file" in cleaned_new.lower():
        return cleaned_new

    existing_blocks = _ATTACHED_FILE_BLOCK_RE.findall(str(original_content or ""))
    if not existing_blocks:
        return cleaned_new

    files_section = "\n\n".join(b.strip() for b in existing_blocks if b.strip())
    if cleaned_new:
        return f"{cleaned_new}\n\n{files_section}"
    return f"لطفاً فایل(های) پیوست‌شده زیر را بررسی کن:\n\n{files_section}"


def update_user_message_and_truncate(
    chat_id: str,
    message_id: int,
    new_content: str,
) -> Dict[str, Any]:
    """
    ویرایش اتمیک متن یک پیام کاربر و حذف کامل پاسخ قبلی و تمامی پیام‌های پس از آن در یک تراکنش SQLite:
    ۱. بررسی وجود پیام در `chat_id` و اطمینان از اینکه نقش آن دقیقاً `user` است (در غیر این صورت `ValueError`).
    ۲. به‌روزرسانی صرفاً متن پیام (`content`) با حفظ کامل پیوست‌های فایل/تصویر (`attachments` و تگ‌های `<attached_file>`)،
       نقش و زمان ایجاد اصلی پیام.
    ۳. حذف تمامی پیام‌های پس از `message_id` (`id > message_id`) و تنظیم ایمن `last_memory_msg_id`
       برای همگام‌سازی مجدد پیام ویرایش‌شده در حافظه میان‌چتی.
    ۴. به‌روزرسانی `updated_at` در جدول `chats` بدون دست زدن به `is_pinned`، `pinned_at`، رنگ یا عنوان دستی گفتگو.
    ۵. بازگرداندن دیکشنری شامل اطلاعات پیام ویرایش‌شده (از جمله پیوست‌های حفظ‌شده) و `deleted_count`.
    """
    clean_chat_id = str(chat_id or "").strip()
    if not clean_chat_id:
        raise ValueError("شناسه گفتگو نامعتبر است.")

    try:
        target_msg_id = int(message_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("شناسه پیام برای ویرایش نامعتبر است.") from exc

    cleaned_text = str(new_content or "").strip()
    now_iso = datetime.now().isoformat(timespec="seconds")

    with _get_connection() as conn:
        row = conn.execute(
            "SELECT id, messages FROM chats WHERE id = ?",
            (clean_chat_id,),
        ).fetchone()
        if row is None:
            raise ValueError("گفتگوی مورد نظر در پایگاه داده یافت نشد.")

        messages = _normalize_loaded_messages(row["messages"])
        target_idx = _find_message_index_by_id(messages, target_msg_id)
        if target_idx < 0:
            raise ValueError("پیام مورد نظر در این گفتگو یافت نشد.")

        target_msg = messages[target_idx]
        if str(target_msg.get("role", "")).strip().lower() != "user":
            raise ValueError("تنها پیام‌های ارسال‌شده توسط کاربر قابل ویرایش هستند.")

        existing_attachments = target_msg.get("attachments")
        has_attachments = isinstance(existing_attachments, list) and len(existing_attachments) > 0
        original_content = str(target_msg.get("content", "") or "")
        has_attached_blocks = bool(_ATTACHED_FILE_BLOCK_RE.search(original_content))

        if not cleaned_text and not has_attachments and not has_attached_blocks:
            raise ValueError("متن پیام نمی‌تواند خالی باشد.")

        final_content = _merge_edited_text_with_existing_attached_files(original_content, cleaned_text)

        # به‌روزرسانی صرفاً ستون/کلید متن پیام با حفظ کامل پیوست‌ها، نقش، شناسه و سایر متادیتای پیام
        edited_msg = dict(target_msg)
        edited_msg["content"] = final_content

        # حذف کامل پاسخ قبلی مدل و تمام پیام‌های بعدی گفتگو
        deleted_count = max(0, len(messages) - (target_idx + 1))
        truncated_messages = messages[:target_idx] + [edited_msg]
        sanitized_messages = _sanitize_messages_for_storage(truncated_messages)
        persisted_edited_msg = dict(sanitized_messages[target_idx])

        # به‌روزرسانی اتمی پیام‌ها، updated_at و محدود کردن نشانگر حافظه میان‌چتی بدون تغییر پین/رنگ/عنوان
        conn.execute(
            """
            UPDATE chats
            SET messages = ?,
                updated_at = ?,
                last_memory_msg_id = MIN(COALESCE(last_memory_msg_id, 0), ?)
            WHERE id = ?
            """,
            (
                json.dumps(sanitized_messages, ensure_ascii=False),
                now_iso,
                target_idx,
                clean_chat_id,
            ),
        )

    return {
        "chat_id": clean_chat_id,
        "message_id": int(persisted_edited_msg.get("id") or target_msg_id),
        "message_index": target_idx,
        "message": persisted_edited_msg,
        "attachments": list(persisted_edited_msg.get("attachments", []))
        if isinstance(persisted_edited_msg.get("attachments"), list)
        else [],
        "deleted_count": deleted_count,
        "remaining_count": len(sanitized_messages),
        "updated_at": now_iso,
    }


# ===================================================================
# ۳. مدیریت پیوست‌ها، وضعیت تعاملی (UI State/Data) و چک‌لیست پیام‌ها
# ===================================================================

def get_message_attachments(chat_id: str, msg_idx: int) -> List[Dict[str, Any]]:
    """واکشی لیست متادیتای فایل‌های پیوست‌شده به یک پیام خاص از دیتابیس."""
    messages = get_chat_messages(chat_id)
    if 0 <= msg_idx < len(messages):
        attachments = messages[msg_idx].get("attachments", [])
        return attachments if isinstance(attachments, list) else []
    return []


def update_message_attachments(chat_id: str, msg_idx: int, attachments: list) -> bool:
    """ذخیره یا به‌روزرسانی متادیتای سبک فایل‌های پیوست یک پیام خاص در دیتابیس SQLite."""
    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT messages FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if not row:
                return False

            messages = _normalize_loaded_messages(row["messages"])
            if msg_idx < 0 or msg_idx >= len(messages):
                return False

            clean_attachments = [
                c for c in (sanitize_attachment_metadata(a) for a in (attachments or []))
                if c is not None
            ]
            if clean_attachments:
                messages[msg_idx]["attachments"] = clean_attachments
            else:
                messages[msg_idx].pop("attachments", None)

            conn.execute(
                "UPDATE chats SET messages = ? WHERE id = ?",
                (json.dumps(messages, ensure_ascii=False), chat_id),
            )
            return True
    except sqlite3.Error as exc:
        logger.warning(
            "Failed to update attachments for chat '%s' (msg_idx=%s): %s",
            chat_id,
            msg_idx,
            exc,
        )
        return False


def get_message_ui_state(chat_id: str, msg_idx: int) -> dict:
    """
    خواندن وضعیت تعاملی یک پیام خاص (مانند تسک‌های تیک‌خورده در چک‌لیست یا فرم‌های ارسال‌شده)
    از داخل رکورد پیام در دیتابیس SQLite.
    """
    messages = get_chat_messages(chat_id)
    if 0 <= msg_idx < len(messages):
        state = messages[msg_idx].get("ui_state", {})
        return state if isinstance(state, dict) else {}
    return {}


def get_message_ui_data(chat_id: str, msg_idx: int) -> dict:
    """
    خواندن ساختار داده‌های Generative UI یک پیام خاص (از جمله چک‌لیست، کارت‌ها و درخت معماری)
    از داخل رکورد پیام در دیتابیس SQLite.
    """
    messages = get_chat_messages(chat_id)
    if 0 <= msg_idx < len(messages):
        ui_data = messages[msg_idx].get("ui_data", {})
        return ui_data if isinstance(ui_data, dict) else {}
    return {}


def get_message_checklist_items(chat_id: str, msg_idx: int) -> List[Dict[str, Any]]:
    """
    استخراج فهرست استاندارد آیتم‌های چک‌لیست یک پیام به همراه وضعیت دقیق تیک‌خوردگی (`checked`)
    از ترکیب `ui_data["checklist"]` و `ui_state["checked_tasks"]` ذخیره‌شده در SQLite
    جهت استفاده مستقیم در خروجی مارک‌داون غنی‌شده (`.md`).
    """
    messages = get_chat_messages(chat_id)
    if msg_idx < 0 or msg_idx >= len(messages):
        return []

    msg = messages[msg_idx]
    if not isinstance(msg, dict):
        return []

    ui_data = msg.get("ui_data", {})
    if not isinstance(ui_data, dict):
        return []

    raw_checklist = ui_data.get("checklist", [])
    if not isinstance(raw_checklist, list) or not raw_checklist:
        return []

    ui_state = msg.get("ui_state", {})
    if not isinstance(ui_state, dict):
        ui_state = {}

    has_saved_state = "checked_tasks" in ui_state and isinstance(ui_state.get("checked_tasks"), list)
    checked_ids = (
        {str(cid) for cid in ui_state.get("checked_tasks", []) if cid is not None}
        if has_saved_state
        else set()
    )

    items: List[Dict[str, Any]] = []
    for idx, task in enumerate(raw_checklist):
        if isinstance(task, dict):
            task_id = str(task.get("id", f"task_{idx}"))
            title = str(task.get("title") or task.get("text") or "").strip()
            default_checked = bool(task.get("checked", False))
        else:
            task_id = f"task_{idx}"
            title = str(task or "").strip()
            default_checked = False

        if not title:
            continue

        is_checked = (task_id in checked_ids) if has_saved_state else default_checked
        items.append({
            "id": task_id,
            "title": title,
            "checked": is_checked,
        })

    return items


def update_message_ui_state(chat_id: str, msg_idx: int, ui_state: dict) -> bool:
    """
    به‌روزرسانی اتمی وضعیت تعاملی یک پیام خاص (و نسخه/Variant فعال آن) در دیتابیس SQLite
    بدون نیاز به ارسال پرامپت جدید یا بازنویسی سایر چت‌ها.
    """
    if not isinstance(ui_state, dict):
        return False

    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT messages FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if not row:
                return False

            messages = _normalize_loaded_messages(row["messages"] or "")
            if msg_idx < 0 or msg_idx >= len(messages):
                return False

            msg = messages[msg_idx]
            msg["ui_state"] = ui_state

            # همگام‌سازی وضعیت تعاملی با نسخه (Variant) فعال پیام
            if "variants" in msg and isinstance(msg["variants"], list):
                curr_v = msg.get("current_variant_idx", 0)
                if 0 <= curr_v < len(msg["variants"]):
                    msg["variants"][curr_v]["ui_state"] = ui_state

            conn.execute(
                "UPDATE chats SET messages = ? WHERE id = ?",
                (json.dumps(messages, ensure_ascii=False), chat_id),
            )
            return True
    except (sqlite3.Error, json.JSONDecodeError) as exc:
        logger.warning(
            "Failed to update message ui_state for chat '%s' (msg_idx=%s): %s",
            chat_id,
            msg_idx,
            exc,
        )
        return False


def update_message_ui_data(chat_id: str, msg_idx: int, ui_data: dict) -> bool:
    """
    ذخیره یا به‌روزرسانی ساختار خام کامپوننت‌های Generative UI (کارت‌ها، چک‌لیست، فرم و چیپ‌ها)
    در رکورد پیام و نسخه فعال آن داخل دیتابیس.
    """
    if not isinstance(ui_data, dict):
        return False

    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT messages FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if not row:
                return False

            messages = _normalize_loaded_messages(row["messages"] or "")
            if msg_idx < 0 or msg_idx >= len(messages):
                return False

            msg = messages[msg_idx]
            msg["ui_data"] = ui_data

            if "variants" in msg and isinstance(msg["variants"], list):
                curr_v = msg.get("current_variant_idx", 0)
                if 0 <= curr_v < len(msg["variants"]):
                    msg["variants"][curr_v]["ui_data"] = ui_data

            conn.execute(
                "UPDATE chats SET messages = ? WHERE id = ?",
                (json.dumps(messages, ensure_ascii=False), chat_id),
            )
            return True
    except (sqlite3.Error, json.JSONDecodeError) as exc:
        logger.warning(
            "Failed to update message ui_data for chat '%s' (msg_idx=%s): %s",
            chat_id,
            msg_idx,
            exc,
        )
        return False


__all__ = [
    "_ATTACHED_FILE_BLOCK_RE",
    "sanitize_attachment_metadata",
    "_parse_positive_int_id",
    "_ensure_message_ids",
    "_sanitize_messages_for_storage",
    "_normalize_loaded_messages",
    "get_chat_messages",
    "get_messages",
    "add_message",
    "save_message",
    "_find_message_index_by_id",
    "get_trailing_messages_info",
    "_merge_edited_text_with_existing_attached_files",
    "update_user_message_and_truncate",
    "get_message_attachments",
    "update_message_attachments",
    "get_message_ui_state",
    "get_message_ui_data",
    "get_message_checklist_items",
    "update_message_ui_state",
    "update_message_ui_data",
]