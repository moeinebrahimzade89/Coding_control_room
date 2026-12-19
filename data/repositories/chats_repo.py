"""
لایه مدیریت داده‌ها (Data Layer) - ریپازیتوری گفتگوها و پین (مسیر: data/repositories/chats_repo.py)

مسئولیت‌ها:
۱. نرمال‌سازی ردیف جدول `chats` به دیکشنری استاندارد (`_normalize_chat_row`).
۲. بارگذاری فهرست گفتگوها با اولویت گفتگوهای پین‌شده (`load_chats`) و واکشی سریع تک‌گفتگو (`get_chat_by_id`).
۳. مدیریت پین و برداشتن پین گفتگوها (`set_chat_pinned`، `toggle_chat_pin`) بدون تغییر `created_at` و `updated_at`.
۴. ایجاد، به‌روزرسانی، حذف و پاک‌سازی گفتگوهای خالی و رهاشده (`create_chat`، `update_chat`، `delete_chat`، `cleanup_empty_chats`).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import datetime
from typing import List, Optional

from data.repositories.connection import _get_connection
from data.repositories.messages_repo import (
    _normalize_loaded_messages,
    _sanitize_messages_for_storage,
)

logger = logging.getLogger(__name__)


def _normalize_chat_row(row: sqlite3.Row) -> dict:
    """تبدیل یک ردیف جدول `chats` به دیکشنری استاندارد همراه با `is_pinned` (bool)، `pinned_at`، `updated_at` و `use_memory`."""
    chat = dict(row)
    chat["messages"] = _normalize_loaded_messages(chat.get("messages", ""))
    try:
        chat["last_memory_msg_id"] = int(chat.get("last_memory_msg_id") or 0)
    except (ValueError, TypeError):
        chat["last_memory_msg_id"] = 0

    raw_use_mem = chat.get("use_memory")
    try:
        chat["use_memory"] = 1 if raw_use_mem is None else (1 if int(raw_use_mem) else 0)
    except (ValueError, TypeError):
        chat["use_memory"] = 1

    raw_pinned = chat.get("is_pinned", 0)
    try:
        chat["is_pinned"] = bool(int(raw_pinned or 0))
    except (ValueError, TypeError):
        chat["is_pinned"] = bool(raw_pinned)

    pinned_at_val = chat.get("pinned_at")
    chat["pinned_at"] = str(pinned_at_val) if (chat["is_pinned"] and pinned_at_val) else None

    updated_at_val = chat.get("updated_at")
    chat["updated_at"] = str(updated_at_val) if updated_at_val else str(chat.get("created_at") or "")
    return chat


def load_chats() -> List[dict]:
    """
    بارگذاری فهرست گفتگوها از SQLite با اولویت گفتگوهای پین‌شده در بالای لیست
    و مرتب‌سازی نزولی بر اساس زمان آخرین به‌روزرسانی یا ایجاد.
    """
    chats: List[dict] = []
    try:
        with _get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM chats
                ORDER BY is_pinned DESC, pinned_at DESC, COALESCE(updated_at, created_at) DESC
                """
            ).fetchall()
            for row in rows:
                chats.append(_normalize_chat_row(row))
    except sqlite3.Error as exc:
        logger.warning("Failed to load chats from SQLite: %s", exc)
    return chats


def get_chat_by_id(chat_id: str) -> Optional[dict]:
    """
    واکشی سریع و بهینه فقط یک گفتگو بر اساس شناسه (ID) از دیتابیس
    همراه با فیلدهای `is_pinned` (نوع bool) و `pinned_at`.
    جایگزین فراخوانی سنگین load_chats در پردازش‌های پس‌زمینه.
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return None
    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT * FROM chats WHERE id = ?", (clean_id,)).fetchone()
            if row:
                return _normalize_chat_row(row)
    except sqlite3.Error as exc:
        logger.warning("Failed to fetch chat '%s' from SQLite: %s", clean_id, exc)
    return None


def set_chat_pinned(chat_id: str, pinned: bool) -> bool:
    """
    تنظیم وضعیت پین یک گفتگوی مشخص در جدول `chats`:
    - در حالت `pinned=True`: مقدار `is_pinned = 1` و `pinned_at` برابر زمان فعلی ISO ثبت می‌شود.
    - در حالت `pinned=False`: مقدار `is_pinned = 0` و `pinned_at = NULL` ثبت می‌شود.
    - نکته حیاتی: ستون‌های `created_at` و `updated_at` به هیچ وجه تغییر نمی‌کنند تا هنگام برداشتن پین،
      گفتگو دقیقاً به جایگاه زمانی واقعی خود در لیست برگردد.
    - در صورت وجود ردیف و موفقیت عملیات، وضعیت نهایی (`bool(pinned)`) برگردانده می‌شود.
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return False

    target_state = bool(pinned)
    is_pinned_int = 1 if target_state else 0
    pinned_at_val = datetime.now().isoformat(timespec="seconds") if target_state else None

    try:
        with _get_connection() as conn:
            cursor = conn.execute(
                "UPDATE chats SET is_pinned = ?, pinned_at = ? WHERE id = ?",
                (is_pinned_int, pinned_at_val, clean_id),
            )
            conn.commit()
            if cursor.rowcount > 0:
                return target_state
    except sqlite3.Error as exc:
        logger.warning("Failed to set pin state (%s) for chat '%s': %s", target_state, clean_id, exc)
    return False


def toggle_chat_pin(chat_id: str) -> bool:
    """
    معکوس‌سازی وضعیت پین یک گفتگو در دیتابیس SQLite و بازگرداندن وضعیت جدید
    (`True` برای پین‌شده و `False` برای غیرپین).
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return False

    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT is_pinned FROM chats WHERE id = ?",
                (clean_id,),
            ).fetchone()
            if row is None:
                return False
            current_pinned = bool(int(row["is_pinned"] or 0))
    except (sqlite3.Error, ValueError, TypeError) as exc:
        logger.warning("Failed to read pin state for chat '%s': %s", clean_id, exc)
        return False

    return set_chat_pinned(clean_id, not current_pinned)


def create_chat(
    language: str,
    model: str,
    title: str = "در حال تولید نام...",
    use_memory: int = 1,
) -> dict:
    """یک گفتگوی جدید ساخته و همراه با وضعیت اختصاصی حافظه (`use_memory`) و پیش‌فرض پین در دیتابیس درج می‌کند."""
    chat_id = str(uuid.uuid4())
    created_at = datetime.now().isoformat(timespec="seconds")
    color = "#808080"
    use_memory_flag = 1 if use_memory else 0

    chat_dict = {
        "id": chat_id,
        "language": language,
        "model": model,
        "title": title,
        "color": color,
        "created_at": created_at,
        "updated_at": created_at,
        "messages": [],
        "last_memory_msg_id": 0,
        "use_memory": use_memory_flag,
        "is_pinned": False,
        "pinned_at": None,
    }

    try:
        with _get_connection() as conn:
            conn.execute(
                """
                INSERT INTO chats (
                    id, language, model, title, color, created_at, messages,
                    last_memory_msg_id, use_memory, is_pinned, pinned_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chat_id,
                    language,
                    model,
                    title,
                    color,
                    created_at,
                    "[]",
                    0,
                    use_memory_flag,
                    0,
                    None,
                    created_at,
                ),
            )
    except sqlite3.Error as exc:
        logger.warning("Failed to insert new chat '%s' into SQLite: %s", chat_id, exc)

    return chat_dict


def update_chat(chat: dict, *, touch_updated_at: bool = True) -> None:
    """
    فقط یک گفتگوی خاص را (بدون دست زدن به بقیه تاریخچه و بدون تغییر مقادیر `is_pinned` و `pinned_at`)
    در دیتابیس آپدیت می‌کند.
    - پیش از ذخیره‌سازی، متادیتای پیوست‌ها سبک‌سازی می‌شود تا رشته‌های سنگین Base64 وارد دیتابیس نشوند.
    - در هنگام Rollback خطای API یا ارسال مجدد پیام قبلی که طول لیست پیام‌ها کاهش می‌یابد،
      نشانگر `last_memory_msg_id` به صورت خودکار به سقف طول جدید پیام‌ها محدود می‌شود تا پیام‌های بعدی
      در همگام‌سازی حافظه از دست نروند.
    - در صورت وجود کلید `use_memory` در دیکشنری چت، وضعیت اختصاصی حافظه این گفتگو نیز همگام‌سازی می‌شود.
    - در حالت پیش‌فرض (`touch_updated_at=True`)، ستون `updated_at` در SQLite و کلید `chat["updated_at"]`
      به زمان فعلی ISO به‌روزرسانی می‌شوند.
    """
    if not isinstance(chat, dict) or not chat.get("id"):
        return

    try:
        clean_messages = _sanitize_messages_for_storage(chat.get("messages", []))
        chat["messages"] = clean_messages
        msg_count = len(clean_messages)
        messages_json = "[]" if not clean_messages else json.dumps(clean_messages, ensure_ascii=False)
        has_use_memory = ("use_memory" in chat) and (chat.get("use_memory") is not None)
        now_iso = datetime.now().isoformat(timespec="seconds") if touch_updated_at else None

        set_clauses = [
            "title = ?",
            "color = ?",
            "messages = ?",
            "last_memory_msg_id = MIN(COALESCE(last_memory_msg_id, 0), ?)",
        ]
        params: list = [
            chat.get("title", "بدون عنوان"),
            chat.get("color", "#808080"),
            messages_json,
            msg_count,
        ]

        if has_use_memory:
            use_memory_flag = 1 if chat.get("use_memory") else 0
            set_clauses.append("use_memory = ?")
            params.append(use_memory_flag)

        if touch_updated_at and now_iso is not None:
            set_clauses.append("updated_at = ?")
            params.append(now_iso)

        params.append(chat["id"])
        sql = f"UPDATE chats SET {', '.join(set_clauses)} WHERE id = ?"

        with _get_connection() as conn:
            conn.execute(sql, tuple(params))

        if touch_updated_at and now_iso is not None:
            chat["updated_at"] = now_iso
    except sqlite3.Error as exc:
        logger.warning("Failed to update chat '%s' in SQLite: %s", chat.get("id"), exc)


def delete_chat(chat_id: str) -> None:
    """یک گفتگو را بر اساس ID از دیتابیس حذف می‌کند."""
    try:
        with _get_connection() as conn:
            conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
    except sqlite3.Error as exc:
        logger.warning("Failed to delete chat '%s' from SQLite: %s", chat_id, exc)


def cleanup_empty_chats(exclude_id: Optional[str] = None) -> List[str]:
    """
    پاکسازی خودکار تمام گفتگوهای بدون پیام (خالی و رهاشده) از پایگاه داده SQLite.
    - با اجرای کوئری بهینه، رکوردهایی را که مقدار ستون `messages` آن‌ها برابر با آرایه خالی ('[]')،
      رشته خالی یا NULL است شناسایی و حذف می‌کند.
    - پارامتر `exclude_id` تضمین می‌کند گفتگویی که هم‌اکنون در پنجره فعال باز است به اشتباه حذف نشود.
    - خروجی: لیست شناسه‌های (chat_id) حذف‌شده برای همگام‌سازی احتمالی با لایه رابط کاربری.
    """
    deleted_ids: List[str] = []
    try:
        with _get_connection() as conn:
            if exclude_id:
                rows = conn.execute(
                    """
                    SELECT id, messages FROM chats
                    WHERE id != ?
                      AND (messages IS NULL OR TRIM(messages) = '' OR TRIM(messages) = '[]')
                    """,
                    (str(exclude_id),),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, messages FROM chats
                    WHERE messages IS NULL OR TRIM(messages) = '' OR TRIM(messages) = '[]'
                    """
                ).fetchall()

            for row in rows:
                cid = row["id"]
                if cid:
                    deleted_ids.append(cid)

            if deleted_ids:
                placeholders = ",".join("?" for _ in deleted_ids)
                conn.execute(
                    f"DELETE FROM chats WHERE id IN ({placeholders})",
                    tuple(deleted_ids),
                )
    except sqlite3.Error as exc:
        logger.warning("Failed to clean up empty chats: %s", exc)

    return deleted_ids


__all__ = [
    "_normalize_chat_row",
    "load_chats",
    "get_chat_by_id",
    "set_chat_pinned",
    "toggle_chat_pin",
    "create_chat",
    "update_chat",
    "delete_chat",
    "cleanup_empty_chats",
]