"""
لایه مدیریت داده‌ها (Data Layer) - ریپازیتوری وضعیت و تنظیمات افزونه‌ها (مسیر: data/repositories/plugins_repo.py)

مسئولیت‌ها:
۱. مدیریت جدول اختصاصی `plugins_state` جهت نگهداری وضعیت فعال/غیرفعال/قرنطینه و متن آخرین خطای هر افزونه.
۲. مدیریت جدول اختصاصی `plugin_settings` جهت ذخیره و بازیابی ایزوله تنظیمات JSON هر افزونه.
۳. مدیریت کلید محافظ حلقه کرش استارتاپ (`crash_guard_loading_plugin`) در جدول `settings`.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from typing import Any, Dict, Optional

from data.repositories.connection import _get_connection
from data.repositories.settings_repo import get_setting, set_setting

logger = logging.getLogger(__name__)


# کلید محافظ حلقه کرش استارتاپ برای سیستم افزونه‌های پایتونی در جدول settings
CRASH_GUARD_LOADING_PLUGIN_KEY: str = "crash_guard_loading_plugin"


def get_all_plugin_states() -> Dict[str, Dict[str, Any]]:
    """
    واکشی وضعیت تمامی افزونه‌های ثبت‌شده از جدول `plugins_state`.
    خروجی دیکشنری با کلید `plugin_id` شامل فیلدهای `enabled`، `status`، `last_error` و `installed_at` است.
    """
    states: Dict[str, Dict[str, Any]] = {}
    try:
        with _get_connection() as conn:
            rows = conn.execute(
                "SELECT plugin_id, enabled, status, last_error, installed_at FROM plugins_state"
            ).fetchall()
            for row in rows:
                pid = str(row["plugin_id"] or "").strip()
                if not pid:
                    continue
                raw_enabled = row["enabled"]
                try:
                    enabled_val = 1 if raw_enabled is None else (1 if int(raw_enabled) else 0)
                except (ValueError, TypeError):
                    enabled_val = 1
                states[pid] = {
                    "plugin_id": pid,
                    "enabled": enabled_val,
                    "status": str(row["status"] or "ok"),
                    "last_error": str(row["last_error"] or ""),
                    "installed_at": str(row["installed_at"] or ""),
                }
    except sqlite3.Error as exc:
        logger.warning("Failed to load plugin states from SQLite: %s", exc)
    return states


def upsert_plugin_state(
    plugin_id: str,
    enabled: bool = True,
    status: str = "ok",
    last_error: str = "",
    installed_at: Optional[str] = None,
) -> bool:
    """
    ثبت یا به‌روزرسانی اتمی وضعیت یک افزونه در جدول `plugins_state`.
    در صورتی که `installed_at` ارسال نشود، مقدار قبلی (در صورت وجود) حفظ شده و برای رکورد جدید
    زمان فعلی درج می‌گردد.
    """
    clean_pid = str(plugin_id or "").strip()
    if not clean_pid:
        return False

    enabled_flag = 1 if enabled else 0
    clean_status = str(status or "ok").strip().lower() or "ok"
    clean_error = str(last_error or "")

    try:
        with _get_connection() as conn:
            final_installed_at = str(installed_at).strip() if installed_at else ""
            if not final_installed_at:
                existing = conn.execute(
                    "SELECT installed_at FROM plugins_state WHERE plugin_id = ?",
                    (clean_pid,),
                ).fetchone()
                if existing and existing["installed_at"]:
                    final_installed_at = str(existing["installed_at"])
                else:
                    final_installed_at = datetime.now().isoformat(timespec="seconds")

            conn.execute(
                """
                INSERT OR REPLACE INTO plugins_state (plugin_id, enabled, status, last_error, installed_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (clean_pid, enabled_flag, clean_status, clean_error, final_installed_at),
            )
        return True
    except sqlite3.Error as exc:
        logger.warning("Failed to upsert plugin state for '%s': %s", clean_pid, exc)
        return False


def delete_plugin_data(plugin_id: str) -> bool:
    """
    پاک‌سازی کامل و هم‌زمان داده‌های یک افزونه از هر دو جدول `plugins_state` و `plugin_settings`
    (و پاک کردن کلید محافظ استارتاپ در صورت اشاره به همین افزونه) در یک تراکنش واحد SQLite.
    """
    clean_pid = str(plugin_id or "").strip()
    if not clean_pid:
        return False

    try:
        with _get_connection() as conn:
            conn.execute("DELETE FROM plugins_state WHERE plugin_id = ?", (clean_pid,))
            conn.execute("DELETE FROM plugin_settings WHERE plugin_id = ?", (clean_pid,))
            conn.execute(
                "DELETE FROM settings WHERE key = ? AND value = ?",
                (CRASH_GUARD_LOADING_PLUGIN_KEY, clean_pid),
            )
        return True
    except sqlite3.Error as exc:
        logger.warning("Failed to delete plugin data for '%s': %s", clean_pid, exc)
        return False


def get_plugin_setting(plugin_id: str, key: str, default: Any = None) -> Any:
    """
    خواندن یک کلید تنظیمات ایزوله برای افزونه مشخص از جدول `plugin_settings`.
    مقادیر ذخیره‌شده به‌صورت JSON به‌طور خودکار به نوع داده اصلی پایتون (bool, int, dict, list, str)
    تبدیل می‌شوند و در صورت نبود کلید، مقدار `default` برگردانده می‌شود.
    """
    clean_pid = str(plugin_id or "").strip()
    clean_key = str(key or "").strip()
    if not clean_pid or not clean_key:
        return default

    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT value FROM plugin_settings WHERE plugin_id = ? AND key = ?",
                (clean_pid, clean_key),
            ).fetchone()
            if row is None:
                return default
            raw_val = row["value"]
            if raw_val is None:
                return default
            try:
                return json.loads(raw_val)
            except (json.JSONDecodeError, TypeError):
                return raw_val
    except sqlite3.Error as exc:
        logger.warning("Failed to read plugin setting '%s.%s': %s", clean_pid, clean_key, exc)
        return default


def set_plugin_setting(plugin_id: str, key: str, value: Any) -> bool:
    """
    ذخیره یا به‌روزرسانی یک کلید تنظیمات ایزوله برای افزونه مشخص در جدول `plugin_settings`.
    """
    clean_pid = str(plugin_id or "").strip()
    clean_key = str(key or "").strip()
    if not clean_pid or not clean_key:
        return False

    try:
        serialized = json.dumps(value, ensure_ascii=False)
    except TypeError:
        serialized = json.dumps(str(value), ensure_ascii=False)

    try:
        with _get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO plugin_settings (plugin_id, key, value) VALUES (?, ?, ?)",
                (clean_pid, clean_key, serialized),
            )
        return True
    except sqlite3.Error as exc:
        logger.warning("Failed to save plugin setting '%s.%s': %s", clean_pid, clean_key, exc)
        return False


def get_crash_guard_loading_plugin() -> str:
    """خواندن شناسه افزونه‌ای که در لحظه شروع بارگذاری در کلید `crash_guard_loading_plugin` ثبت شده است."""
    return get_setting(CRASH_GUARD_LOADING_PLUGIN_KEY, "").strip()


def set_crash_guard_loading_plugin(plugin_id: str) -> None:
    """
    ثبت یا پاک کردن شناسه افزونه در حال بارگذاری در جدول `settings` تحت کلید
    `crash_guard_loading_plugin` جهت پیشگیری از حلقه کرش در استارتاپ (Crash-Loop Guard).
    """
    set_setting(CRASH_GUARD_LOADING_PLUGIN_KEY, str(plugin_id or "").strip())


__all__ = [
    "CRASH_GUARD_LOADING_PLUGIN_KEY",
    "get_all_plugin_states",
    "upsert_plugin_state",
    "delete_plugin_data",
    "get_plugin_setting",
    "set_plugin_setting",
    "get_crash_guard_loading_plugin",
    "set_crash_guard_loading_plugin",
]