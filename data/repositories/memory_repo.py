"""
لایه مدیریت داده‌ها (Data Layer) - ریپازیتوری حافظه بلندمدت میان‌چتی (مسیر: data/repositories/memory_repo.py)

مسئولیت‌ها:
۱. ذخیره و بازیابی `user_memory_summary`، `memory_enabled` و `user_memory_updated_at` در جدول `settings`
   همراه با ابطال خودکار کش تنظیمات پس از نوشتن/حذف مستقیم SQL.
۲. ذخیره و بازیابی وضعیت اختصاصی استفاده از حافظه برای هر چت (`use_memory`) در جدول `chats`.
۳. ردیابی بهینه و دقیق پیام‌های همگام‌نشده هر گفتگو از طریق ستون `last_memory_msg_id`
   با کوئری‌های هدفمند SQLite (و پشتیبان امن JSON در پایتون) جهت مصرف توسط `MemorySyncWorker`.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from data.repositories.chats_repo import get_chat_by_id
from data.repositories.connection import _get_connection
from data.repositories.messages_repo import _normalize_loaded_messages
from data.repositories.settings_repo import (
    get_setting,
    invalidate_setting_cache,
    set_setting,
)

logger = logging.getLogger(__name__)


# کلیدهای استاندارد حافظه بلندمدت میان‌چتی (Cross-Chat Memory)
USER_MEMORY_SUMMARY_KEY: str = "user_memory_summary"
MEMORY_ENABLED_SETTING_KEY: str = "memory_enabled"
USER_MEMORY_UPDATED_AT_KEY: str = "user_memory_updated_at"
USER_MEMORY_REVISION_KEY: str = "user_memory_revision"


# ===================================================================
# ۱. وضعیت سراسری و متن حافظه میان‌چتی (در جدول settings)
# ===================================================================

def get_memory_enabled() -> bool:
    """
    بررسی فعال یا غیرفعال بودن حافظه میان‌چتی از جدول settings (کلید `memory_enabled`).
    مقدار پیش‌فرض در صورت عدم تنظیم قبلی، `"1"` (فعال) است.
    """
    raw_val = get_setting(MEMORY_ENABLED_SETTING_KEY, "1").strip().lower()
    if raw_val in ("0", "false", "no", "off"):
        return False
    return True


def is_memory_enabled() -> bool:
    """نام معادل خوانا برای بررسی فعال بودن حافظه میان‌چتی."""
    return get_memory_enabled()


def set_memory_enabled(enabled: bool) -> None:
    """ذخیره ماندگار وضعیت روشن ("1") یا خاموش ("0") بودن حافظه میان‌چتی در جدول settings."""
    set_setting(MEMORY_ENABLED_SETTING_KEY, "1" if enabled else "0")


def get_user_memory() -> str:
    """واکشی متن تجمیعی حافظه میان‌چتی کاربر (`user_memory_summary`) از جدول settings."""
    return get_setting(USER_MEMORY_SUMMARY_KEY, "").strip()


def get_user_memory_updated_at() -> str:
    """واکشی تاریخ و زمان آخرین به‌روزرسانی حافظه میان‌چتی."""
    return get_setting(USER_MEMORY_UPDATED_AT_KEY, "").strip()


def get_user_memory_revision() -> int:
    """واکشی شمارنده نسخه (Revision) حافظه میان‌چتی جهت تشخیص ویرایش یا پاک‌سازی هم‌زمان."""
    raw = get_setting(USER_MEMORY_REVISION_KEY, "0").strip()
    try:
        return max(0, int(raw))
    except (ValueError, TypeError):
        return 0


def save_user_memory(
    summary_text: str,
    *,
    expected_revision: Optional[int] = None,
) -> bool:
    """
    ذخیره یا ویرایش دستی متن حافظه بلندمدت میان‌چتی (`user_memory_summary`) در جدول settings SQLite
    همراه با ثبت برچسب زمانی آخرین به‌روزرسانی، افزایش شمارنده نسخه (`user_memory_revision`)
    و ابطال فوری کش تنظیمات.
    - در صورت ارسال `expected_revision`، اگر نسخه فعلی در دیتابیس تغییر کرده باشد (ویرایش یا
      پاک‌سازی هم‌زمان توسط کاربر)، عملیات بدون بازنویسی با مقدار `False` متوقف می‌شود.
    """
    try:
        cleaned = str(summary_text or "").strip()
        updated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        expected_rev_int = int(expected_revision) if expected_revision is not None else None

        with _get_connection() as conn:
            rev_row = conn.execute(
                "SELECT value FROM settings WHERE key = ?",
                (USER_MEMORY_REVISION_KEY,),
            ).fetchone()
            try:
                current_rev = max(0, int(rev_row["value"])) if (rev_row is not None and rev_row["value"] is not None) else 0
            except (ValueError, TypeError):
                current_rev = 0

            if expected_rev_int is not None and current_rev != expected_rev_int:
                return False

            new_rev = current_rev + 1
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (USER_MEMORY_SUMMARY_KEY, cleaned),
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (USER_MEMORY_UPDATED_AT_KEY, updated_at),
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (USER_MEMORY_REVISION_KEY, str(new_rev)),
            )

        invalidate_setting_cache(USER_MEMORY_SUMMARY_KEY)
        invalidate_setting_cache(USER_MEMORY_UPDATED_AT_KEY)
        invalidate_setting_cache(USER_MEMORY_REVISION_KEY)
        return True
    except (sqlite3.Error, ValueError, TypeError) as exc:
        logger.warning("Failed to save user memory summary: %s", exc)
        return False


def update_user_memory_manual(summary_text: str) -> bool:
    """ذخیره ویرایش دستی کاربر روی متن حافظه میان‌چتی در پنل تنظیمات."""
    return save_user_memory(summary_text)


def clear_user_memory(reset_sync_pointers: bool = False) -> bool:
    """
    پاک‌سازی کامل متن حافظه میان‌چتی (`user_memory_summary`) از دیتابیس، افزایش شمارنده نسخه
    جهت مسدودسازی بازنویسی تردهای قدیمی در حال اجرا و ابطال فوری کش تنظیمات.
    - اگر `reset_sync_pointers=True` باشد، نشانگر `last_memory_msg_id` در تمامی چت‌ها به `0` بازنشانی می‌شود
      تا در صورت درخواست بازسازی مجدد (Bootstrapping)، تمام تاریخچه دوباره پردازش شود.
    - اگر `reset_sync_pointers=False` باشد، صرفاً متن حافظه پاک شده و پیام‌های قدیمی مجدداً به صورت ناخواسته
      وارد حافظه نمی‌شوند (فقط پیام‌های جدید بعدی همگام‌سازی خواهند شد).
    """
    try:
        with _get_connection() as conn:
            rev_row = conn.execute(
                "SELECT value FROM settings WHERE key = ?",
                (USER_MEMORY_REVISION_KEY,),
            ).fetchone()
            try:
                current_rev = max(0, int(rev_row["value"])) if (rev_row is not None and rev_row["value"] is not None) else 0
            except (ValueError, TypeError):
                current_rev = 0

            new_rev = current_rev + 1
            conn.execute(
                "DELETE FROM settings WHERE key IN (?, ?)",
                (USER_MEMORY_SUMMARY_KEY, USER_MEMORY_UPDATED_AT_KEY),
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (USER_MEMORY_REVISION_KEY, str(new_rev)),
            )
            if reset_sync_pointers:
                conn.execute("UPDATE chats SET last_memory_msg_id = 0")

        invalidate_setting_cache(USER_MEMORY_SUMMARY_KEY)
        invalidate_setting_cache(USER_MEMORY_UPDATED_AT_KEY)
        invalidate_setting_cache(USER_MEMORY_REVISION_KEY)
        return True
    except sqlite3.Error as exc:
        logger.warning("Failed to clear user memory summary: %s", exc)
        return False


def reset_all_chat_memory_sync() -> bool:
    """بازنشانی نشانگر `last_memory_msg_id` تمام چت‌ها به `0` (مناسب برای بازسازی کامل حافظه از صفر)."""
    try:
        with _get_connection() as conn:
            conn.execute("UPDATE chats SET last_memory_msg_id = 0")
        return True
    except sqlite3.Error as exc:
        logger.warning("Failed to reset chat memory sync pointers: %s", exc)
        return False


# ===================================================================
# ۲. وضعیت اختصاصی حافظه در سطح هر گفتگو و ردیابی پیام‌های همگام‌نشده
# ===================================================================

def get_chat_memory_enabled(chat_id: str) -> bool:
    """
    خواندن وضعیت اختصاصی استفاده از حافظه میان‌چتی (`use_memory`) برای یک گفتگوی مشخص از جدول chats.
    در صورت عدم وجود گفتگو یا مقدار NULL، پیش‌فرض True (روشن) بازگردانده می‌شود.
    """
    if not chat_id:
        return True
    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT use_memory FROM chats WHERE id = ?",
                (str(chat_id),),
            ).fetchone()
            if row is None:
                return True
            raw_val = row["use_memory"]
            if raw_val is None:
                return True
            return bool(int(raw_val))
    except (sqlite3.Error, ValueError, TypeError) as exc:
        logger.warning("Failed to read use_memory for chat '%s': %s", chat_id, exc)
        return True


def set_chat_memory_enabled(chat_id: str, enabled: bool) -> bool:
    """
    ذخیره ماندگار وضعیت اختصاصی استفاده از حافظه میان‌چتی (`use_memory`: 1 روشن / 0 خاموش)
    برای یک گفتگوی مشخص در جدول chats.
    """
    if not chat_id:
        return False
    try:
        flag = 1 if enabled else 0
        with _get_connection() as conn:
            cursor = conn.execute(
                "UPDATE chats SET use_memory = ? WHERE id = ?",
                (flag, str(chat_id)),
            )
            return cursor.rowcount > 0
    except sqlite3.Error as exc:
        logger.warning("Failed to update use_memory for chat '%s': %s", chat_id, exc)
        return False


def get_unsynced_messages(chat_id: str) -> List[Dict[str, Any]]:
    """
    دریافت لیست پیام‌های همگام‌نشده یک گفتگوی مشخص (پیام‌هایی که شناسه ترتیبی ۱-مبنای آن‌ها
    بزرگ‌تر از `last_memory_msg_id` ثبت‌شده برای آن گفتگو است).
    هر دیکشنری بازگشتی شامل فیلدهای اصلی پیام (`role`, `content`, ...) به همراه متادیتای
    `msg_id`، `chat_id`، `chat_title` و `language` جهت ارسال دقیق و ساختاریافته به ساب‌ایجنت حافظه است.
    """
    if not chat_id:
        return []

    chat = get_chat_by_id(chat_id)
    if not chat:
        return []

    messages = chat.get("messages", [])
    if not isinstance(messages, list) or not messages:
        return []

    try:
        last_synced_id = int(chat.get("last_memory_msg_id") or 0)
    except (ValueError, TypeError):
        last_synced_id = 0

    if last_synced_id < 0:
        last_synced_id = 0

    unsynced: List[Dict[str, Any]] = []
    chat_title = str(chat.get("title", "بدون عنوان") or "بدون عنوان")
    chat_language = str(chat.get("language", "Python") or "Python")

    for idx, msg in enumerate(messages):
        msg_id = idx + 1  # شناسه ترتیبی یکتا (۱-مبنا) درون هر گفتگو؛ مقدار 0 یعنی هیچ پیامی همگام نشده است
        if msg_id > last_synced_id and isinstance(msg, dict):
            msg_copy = dict(msg)
            msg_copy["msg_id"] = msg_id
            msg_copy["chat_id"] = chat_id
            msg_copy["chat_title"] = chat_title
            msg_copy["language"] = chat_language
            unsynced.append(msg_copy)

    return unsynced


def get_unsynced_message_count(chat_id: str) -> int:
    """
    محاسبه سریع و سبک تعداد پیام‌های همگام‌نشده یک چت (برای بررسی آستانه ۶ پیام در چت فعال)
    با استفاده از توابع JSON1 در SQLite و مسیر پشتیبان ایمن پایتون برای JSON خراب یا نبود JSON1.
    """
    if not chat_id:
        return 0

    clean_id = str(chat_id)
    try:
        with _get_connection() as conn:
            try:
                row = conn.execute(
                    """
                    SELECT
                        COALESCE(last_memory_msg_id, 0) AS last_id,
                        CASE
                            WHEN messages IS NULL OR TRIM(messages) IN ('', '[]') THEN 0
                            WHEN json_valid(messages) = 1 THEN json_array_length(messages)
                            ELSE -1
                        END AS msg_len
                    FROM chats
                    WHERE id = ?
                    """,
                    (clean_id,),
                ).fetchone()
                if row is None:
                    return 0
                last_synced_id = int(row["last_id"] or 0)
                msg_len = int(row["msg_len"])
                if msg_len >= 0:
                    return max(0, msg_len - max(0, last_synced_id))
            except sqlite3.OperationalError as op_exc:
                # مسیر پشتیبان در صورت کامپایل شدن SQLite بدون افزونه JSON1
                logger.debug(
                    "SQLite JSON1 unavailable in get_unsynced_message_count, falling back: %s",
                    op_exc,
                )

            fb_row = conn.execute(
                "SELECT COALESCE(last_memory_msg_id, 0) AS last_id, messages FROM chats WHERE id = ?",
                (clean_id,),
            ).fetchone()
            if fb_row is None:
                return 0

            last_synced_id = int(fb_row["last_id"] or 0)
            raw_messages = fb_row["messages"]
            if not raw_messages or str(raw_messages).strip() in ("", "[]"):
                total_msgs = 0
            else:
                try:
                    parsed = json.loads(raw_messages)
                    total_msgs = len(parsed) if isinstance(parsed, list) else 0
                except (json.JSONDecodeError, TypeError):
                    total_msgs = 0

            return max(0, total_msgs - max(0, last_synced_id))
    except (sqlite3.Error, ValueError, TypeError) as exc:
        logger.warning("Failed to count unsynced messages for chat '%s': %s", clean_id, exc)
        return 0


def mark_chat_memory_synced(chat_id: str, last_msg_id: int) -> bool:
    """
    ثبت اتمیک شناسه آخرین پیام پردازش‌شده (`last_memory_msg_id`) برای یک گفتگو پس از موفقیت‌آمیز بودن
    پاسخ ساب‌ایجنت حافظه با محدودسازی خودکار به طول واقعی پیام‌های گفتگو (جلوگیری از جلو افتادن نشانگر
    در صورت ویرایش یا کوتاه‌سازی هم‌زمان تاریخچه پیام‌ها).
    """
    if not chat_id:
        return False
    try:
        safe_id = max(0, int(last_msg_id))
        clean_id = str(chat_id)
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT messages FROM chats WHERE id = ?",
                (clean_id,),
            ).fetchone()
            if row is None:
                return False

            current_len = len(_normalize_loaded_messages(row["messages"] or ""))
            clamped_id = min(safe_id, current_len)
            conn.execute(
                "UPDATE chats SET last_memory_msg_id = ? WHERE id = ?",
                (clamped_id, clean_id),
            )
        return True
    except (sqlite3.Error, ValueError, TypeError) as exc:
        logger.warning(
            "Failed to mark chat '%s' memory synced (last_msg_id=%s): %s",
            chat_id,
            last_msg_id,
            exc,
        )
        return False


def get_all_unsynced_chats() -> List[Dict[str, Any]]:
    """
    استخراج بهینه تمام گفتگوهای دارای حافظه فعال (`use_memory != 0`) که پیام همگام‌نشده دارند،
    مرتب‌شده از قدیمی‌ترین به جدیدترین (`created_at ASC`) جهت ساخت اولیه تاریخچه (Bootstrapping)
    یا همگام‌سازی دستی کامل بدون بارگذاری پیام‌های گفتگوهای ازپیش‌همگام‌شده یا ایزوله‌شده.
    """
    pending_chats: List[Dict[str, Any]] = []
    try:
        with _get_connection() as conn:
            try:
                rows = conn.execute(
                    """
                    SELECT id, title, language, created_at, last_memory_msg_id, messages
                    FROM chats
                    WHERE messages IS NOT NULL
                      AND TRIM(messages) != ''
                      AND TRIM(messages) != '[]'
                      AND COALESCE(use_memory, 1) != 0
                      AND CASE
                            WHEN json_valid(messages) = 1
                            THEN json_array_length(messages) > COALESCE(last_memory_msg_id, 0)
                            ELSE 1
                          END
                    ORDER BY COALESCE(created_at, '') ASC
                    """
                ).fetchall()
            except sqlite3.OperationalError as op_exc:
                # مسیر پشتیبان امن در صورت نبود افزونه JSON1 در SQLite
                logger.debug(
                    "SQLite JSON1 unavailable in get_all_unsynced_chats, falling back: %s",
                    op_exc,
                )
                rows = conn.execute(
                    """
                    SELECT id, title, language, created_at, last_memory_msg_id, messages
                    FROM chats
                    WHERE messages IS NOT NULL
                      AND TRIM(messages) != ''
                      AND TRIM(messages) != '[]'
                      AND COALESCE(use_memory, 1) != 0
                    ORDER BY COALESCE(created_at, '') ASC
                    """
                ).fetchall()

        for row in rows:
            cid = row["id"]
            if not cid:
                continue

            messages = _normalize_loaded_messages(row["messages"] or "")
            if not messages:
                continue

            try:
                last_synced_id = int(row["last_memory_msg_id"] or 0)
            except (ValueError, TypeError):
                last_synced_id = 0

            if last_synced_id < 0:
                last_synced_id = 0

            if len(messages) <= last_synced_id:
                continue

            chat_title = str(row["title"] or "بدون عنوان")
            chat_language = str(row["language"] or "Python")
            unsynced_slice: List[Dict[str, Any]] = []
            for idx in range(last_synced_id, len(messages)):
                raw_m = messages[idx]
                if isinstance(raw_m, dict):
                    m_copy = dict(raw_m)
                    m_copy["msg_id"] = idx + 1
                    m_copy["chat_id"] = cid
                    m_copy["chat_title"] = chat_title
                    m_copy["language"] = chat_language
                    unsynced_slice.append(m_copy)

            if unsynced_slice:
                pending_chats.append({
                    "chat_id": cid,
                    "title": chat_title,
                    "language": chat_language,
                    "created_at": str(row["created_at"] or ""),
                    "last_memory_msg_id": last_synced_id,
                    "latest_msg_id": len(messages),
                    "messages": unsynced_slice,
                })
    except Exception as exc:
        logger.warning("Failed to query unsynced chats for memory sync: %s", exc)

    return pending_chats


__all__ = [
    "USER_MEMORY_SUMMARY_KEY",
    "MEMORY_ENABLED_SETTING_KEY",
    "USER_MEMORY_UPDATED_AT_KEY",
    "USER_MEMORY_REVISION_KEY",
    "get_memory_enabled",
    "is_memory_enabled",
    "set_memory_enabled",
    "get_user_memory",
    "get_user_memory_updated_at",
    "get_user_memory_revision",
    "save_user_memory",
    "update_user_memory_manual",
    "clear_user_memory",
    "reset_all_chat_memory_sync",
    "get_chat_memory_enabled",
    "set_chat_memory_enabled",
    "get_unsynced_messages",
    "get_unsynced_message_count",
    "mark_chat_memory_synced",
    "get_all_unsynced_chats",
]