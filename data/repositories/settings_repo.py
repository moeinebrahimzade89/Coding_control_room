"""
لایه مدیریت داده‌ها (Data Layer) - ریپازیتوری تنظیمات برنامه (مسیر: data/repositories/settings_repo.py)

مسئولیت‌ها:
۱. خواندن و نوشتن عمومی کلید-مقدار در جدول `settings` (`get_setting`، `set_setting`)
   همراه با کش درون‌حافظه‌ای Thread-Safe، الگوی Sentinel (`_MISSING`) و تابع ابطال کش
   (`invalidate_setting_cache`) جهت جلوگیری از خوانش داده کهنه در تراکنش‌های چندجدولی.
۲. مدیریت نقشه فونت‌ها و بازیابی تنظیمات فونت رابط کاربری و محیط گفتگو (`get_ui_font`، `get_chat_font`).
۳. مدیریت تم تاریک/روشن، تم‌های هوشمند (`adaptive` / `system`) و رنگ تاکیدی برنامه
   بدون هیچ‌گونه وابستگی سطح بالا به `PySide6` (ایمپورت تنبل صرفاً در حالت `system`).
۴. مدیریت مسیر پوشه مشترک ذخیره خروجی‌های PDF و Markdown با حفظ کامل کلید قدیمی `pdf_export_path`.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from data.repositories import connection as _conn_mod
from data.repositories.connection import _get_connection


# کلید مشترک و سازگار با نسخه‌های قبلی برای مسیر پوشه ذخیره خروجی‌ها (PDF و Markdown)
EXPORT_DIR_SETTING_KEY: str = "pdf_export_path"

# کش داخلی برای نگهداری نگاشت نام نمایشی فونت‌ها به نام فنی آن‌ها در سیستم‌عامل
_FONT_MAP: Dict[str, str] = {"سیستم (پیش‌فرض)": "Segoe UI"}

# زیرساخت کش Thread-Safe و نسخه‌مند برای جدول settings (جلوگیری از کوئری‌های تکراری و داده کهنه)
_SETTINGS_CACHE_LOCK = threading.RLock()
_SETTINGS_CACHE: Dict[Tuple[str, int, str], Any] = {}
_SETTINGS_CACHE_MAX_SIZE: int = 512
_MISSING = object()

# کلیدهایی که یا توسط ماژول‌های دیگر با SQL مستقیم حذف/ویرایش می‌شوند یا JSON حجیم دارند
_UNCACHED_SETTING_KEYS = frozenset({
    "crash_guard_loading_plugin",
    "user_skill_profile",
    "user_skill_profile_updated_at",
})


# ===================================================================
# ۱. توابع کمکی تشخیص مسیر/نسل دیتابیس، نقشه فونت‌ها و ابطال کش تنظیمات
# ===================================================================

def _current_db_path() -> str:
    """واکشی ایمن مسیر فعال فایل دیتابیس SQLite (سازگار با تغییر پویای DB در تست‌ها)."""
    getter = getattr(_conn_mod, "get_db_path", None)
    if callable(getter):
        return str(getter())
    return str(getattr(_conn_mod, "DB_FILE", ""))


def _current_db_generation() -> int:
    """واکشی ایمن شمارنده نسل دیتابیس از `connection.get_db_generation()` جهت ابطال خودکار کش تنظیمات."""
    getter = getattr(_conn_mod, "get_db_generation", None)
    if callable(getter):
        try:
            return int(getter())
        except (TypeError, ValueError):
            return 0
    return 0


def register_fonts(font_map: dict) -> None:
    """ثبت دیکشنری فونت‌های بارگذاری‌شده تا نام فنی فونت در بخش وب و PDF در دسترس باشد."""
    if font_map:
        _FONT_MAP.update(font_map)


def resolve_font_family(font_key: str) -> str:
    """تبدیل نام نمایشی فونت (مثلاً نام پوشه) به نام فنی واقعی فونت."""
    return _FONT_MAP.get(font_key, font_key)


def invalidate_setting_cache(key: Optional[str] = None) -> None:
    """
    ابطال ایمن و Thread-Safe کش تنظیمات:
    - اگر `key is None` باشد کل کش تنظیمات پاک می‌شود (`.clear()`).
    - در غیر این صورت صرفاً همان کلید مشخص‌شده (از جمله رشته خالی `""`) برای دیتابیس
      و نسل فعلی با `.pop(..., None)` حذف می‌شود و برای کلید ناموجود بدون خطا (Idempotent) عمل می‌کند.
    """
    with _SETTINGS_CACHE_LOCK:
        if key is None:
            _SETTINGS_CACHE.clear()
            return
        cache_key = (_current_db_path(), _current_db_generation(), str(key))
        _SETTINGS_CACHE.pop(cache_key, None)


# ===================================================================
# ۲. خواندن و نوشتن پایه تنظیمات کلید-مقدار (Settings CRUD + Cache)
# ===================================================================

def get_setting(key: str, default_value: str = "") -> str:
    """
    یک تنظیم خاص را از کش امن یا دیتابیس می‌خواند؛ اگر وجود نداشت مقدار پیش‌فرض فراخواننده را برمی‌گرداند.
    قفل کش هرگز حین I/O پایگاه داده نگه داشته نمی‌شود تا احتمال Deadlock به‌طور کامل حذف گردد.
    """
    str_key = str(key)
    use_cache = str_key not in _UNCACHED_SETTING_KEYS
    db_path = _current_db_path()
    db_gen = _current_db_generation()
    cache_key = (db_path, db_gen, str_key)

    if use_cache:
        with _SETTINGS_CACHE_LOCK:
            if cache_key in _SETTINGS_CACHE:
                cached_val = _SETTINGS_CACHE[cache_key]
                if cached_val is _MISSING:
                    return default_value
                return str(cached_val)

    try:
        with _get_connection() as conn:
            cursor = conn.execute("SELECT value FROM settings WHERE key = ?", (str_key,))
            row = cursor.fetchone()
            found_val: Any = _MISSING if (row is None or row["value"] is None) else str(row["value"])
    except sqlite3.Error:
        return default_value

    if use_cache and _current_db_path() == db_path and _current_db_generation() == db_gen:
        with _SETTINGS_CACHE_LOCK:
            if len(_SETTINGS_CACHE) > _SETTINGS_CACHE_MAX_SIZE:
                _SETTINGS_CACHE.clear()
            _SETTINGS_CACHE[cache_key] = found_val

    if found_val is _MISSING:
        return default_value
    return str(found_val)


def set_setting(key: str, value: str) -> None:
    """
    یک تنظیم را در دیتابیس ذخیره یا به‌روزرسانی کرده و پس از commit موفق،
    مقدار متناظر در کش داخلی را (در صورت یکسان ماندن مسیر و نسل دیتابیس) همگام می‌کند.
    """
    str_key = str(key)
    str_val = str(value)
    db_path = _current_db_path()
    db_gen = _current_db_generation()
    try:
        with _get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (str_key, str_val),
            )
        if (
            str_key not in _UNCACHED_SETTING_KEYS
            and _current_db_path() == db_path
            and _current_db_generation() == db_gen
        ):
            cache_key = (db_path, db_gen, str_key)
            with _SETTINGS_CACHE_LOCK:
                if len(_SETTINGS_CACHE) > _SETTINGS_CACHE_MAX_SIZE:
                    _SETTINGS_CACHE.clear()
                _SETTINGS_CACHE[cache_key] = str_val
    except sqlite3.Error:
        invalidate_setting_cache(str_key)


# ===================================================================
# ۳. توابع کمکی مدیریت فونت‌ها (رابط کاربری، وب و PDF)
# ===================================================================

def get_ui_font() -> tuple:
    """فونت رابط کاربری را برمی‌گرداند. خروجی: (نام فنی فونت, مقدار اسلایدر ۱ تا ۵)"""
    font_key = get_setting("ui_font_family", "سیستم (پیش‌فرض)")
    family = resolve_font_family(font_key)
    try:
        size = int(get_setting("ui_font_size", "3"))
    except ValueError:
        size = 3
    return family, size


def get_chat_font() -> tuple:
    """فونت محیط گفتگو (وب و PDF) را برمی‌گرداند. خروجی: (نام فنی فونت, مقدار اسلایدر ۱ تا ۵)"""
    ui_font_key = get_setting("ui_font_family", "سیستم (پیش‌فرض)")
    chat_font_key = get_setting("chat_font_family", ui_font_key)
    family = resolve_font_family(chat_font_key)
    try:
        size = int(get_setting("chat_font_size", "3"))
    except ValueError:
        size = 3
    return family, size


# ===================================================================
# ۴. توابع کمکی مدیریت تم و رنگ مکمل
# ===================================================================

def resolve_theme(mode: str) -> str:
    """
    ترجمه متمرکز حالت‌های هوشمند تم (adaptive و system) به تم نهایی (dark یا light).
    ایمپورت `PySide6` به‌صورت تنبل صرفاً در حالت `system` انجام می‌شود تا لایه داده مستقل از GUI بماند.
    """
    if mode == "adaptive":
        hour = datetime.now().hour
        return "light" if 6 <= hour < 18 else "dark"
    elif mode == "system":
        try:
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if isinstance(app, QApplication):
                scheme = app.styleHints().colorScheme()
                return "dark" if scheme == Qt.ColorScheme.Dark else "light"
        except Exception:
            pass
        return "dark"
    return mode if mode in ("dark", "light") else "dark"


def get_theme_settings() -> tuple:
    """تم خام و رنگ مکمل ذخیره‌شده در دیتابیس را برمی‌گرداند. خروجی: (حالت تم خام, رنگ مکمل)"""
    theme_mode = get_setting("theme_mode", "dark")
    accent_color = get_setting("accent_color", "red")
    return theme_mode, accent_color


def get_effective_theme_settings() -> tuple:
    """تم نهاییِ محاسبه‌شده (dark/light) و رنگ مکمل را برمی‌گرداند. خروجی: (تم نهایی, رنگ مکمل)"""
    raw_mode, accent_color = get_theme_settings()
    return resolve_theme(raw_mode), accent_color


def set_theme_settings(theme_mode: str, accent_color: str) -> None:
    """تم و رنگ مکمل برنامه را ذخیره می‌کند."""
    set_setting("theme_mode", theme_mode)
    set_setting("accent_color", accent_color)


# ===================================================================
# ۵. توابع کمکی مدیریت پوشه مشترک خروجی‌ها (PDF و Markdown)
# ===================================================================

def get_export_dir() -> str:
    """
    خواندن مسیر پوشه مشترک ذخیره فایل‌های خروجی (PDF و Markdown) از جدول settings.
    از همان کلید `pdf_export_path` استفاده می‌کند تا تنظیمات کاربران فعلی بدون تغییر حفظ شود.
    """
    return get_setting(EXPORT_DIR_SETTING_KEY, "").strip()


def set_export_dir(dir_path: str) -> None:
    """
    ذخیره مسیر پوشه مشترک ذخیره فایل‌های خروجی (PDF و Markdown) تحت کلید `pdf_export_path`.
    """
    set_setting(EXPORT_DIR_SETTING_KEY, str(dir_path or "").strip())


# نام‌های معادل جهت سازگاری کامل با کدهای موجود
get_pdf_export_path = get_export_dir
set_pdf_export_path = set_export_dir


__all__ = [
    "EXPORT_DIR_SETTING_KEY",
    "_FONT_MAP",
    "register_fonts",
    "resolve_font_family",
    "invalidate_setting_cache",
    "get_setting",
    "set_setting",
    "get_ui_font",
    "get_chat_font",
    "resolve_theme",
    "get_theme_settings",
    "get_effective_theme_settings",
    "set_theme_settings",
    "get_export_dir",
    "set_export_dir",
    "get_pdf_export_path",
    "set_pdf_export_path",
]