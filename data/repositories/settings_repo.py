"""
لایه مدیریت داده‌ها (Data Layer) - ریپازیتوری تنظیمات برنامه (مسیر: data/repositories/settings_repo.py)

مسئولیت‌ها:
۱. خواندن و نوشتن عمومی کلید-مقدار در جدول `settings` (`get_setting`، `set_setting`).
۲. مدیریت نقشه فونت‌ها و بازیابی تنظیمات فونت رابط کاربری و محیط گفتگو (`get_ui_font`، `get_chat_font`).
۳. مدیریت تم تاریک/روشن، تم‌های هوشمند (`adaptive` / `system`) و رنگ تاکیدی برنامه.
۴. مدیریت مسیر پوشه مشترک ذخیره خروجی‌های PDF و Markdown با حفظ کامل کلید قدیمی `pdf_export_path`.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Dict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from data.repositories.connection import _get_connection


# کلید مشترک و سازگار با نسخه‌های قبلی برای مسیر پوشه ذخیره خروجی‌ها (PDF و Markdown)
EXPORT_DIR_SETTING_KEY: str = "pdf_export_path"

# کش داخلی برای نگهداری نگاشت نام نمایشی فونت‌ها به نام فنی آن‌ها در سیستم‌عامل
_FONT_MAP: Dict[str, str] = {"سیستم (پیش‌فرض)": "Segoe UI"}


# ===================================================================
# ۱. مدیریت نقشه فونت‌های برنامه
# ===================================================================

def register_fonts(font_map: dict) -> None:
    """ثبت دیکشنری فونت‌های بارگذاری‌شده تا نام فنی فونت در بخش وب و PDF در دسترس باشد."""
    if font_map:
        _FONT_MAP.update(font_map)


def resolve_font_family(font_key: str) -> str:
    """تبدیل نام نمایشی فونت (مثلاً نام پوشه) به نام فنی واقعی فونت."""
    return _FONT_MAP.get(font_key, font_key)


# ===================================================================
# ۲. خواندن و نوشتن پایه تنظیمات کلید-مقدار (Settings CRUD)
# ===================================================================

def get_setting(key: str, default_value: str = "") -> str:
    """یک تنظیم خاص را از دیتابیس می‌خواند؛ اگر وجود نداشت مقدار پیش‌فرض را برمی‌گرداند."""
    try:
        with _get_connection() as conn:
            cursor = conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = cursor.fetchone()
            if row:
                return row["value"]
    except sqlite3.Error:
        pass
    return default_value


def set_setting(key: str, value: str) -> None:
    """یک تنظیم را در دیتابیس ذخیره یا به‌روزرسانی می‌کند."""
    try:
        with _get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, str(value)),
            )
    except sqlite3.Error:
        pass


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
    این تابع از تکرار کد در ماژول‌های مختلف رابط کاربری جلوگیری می‌کند.
    """
    if mode == "adaptive":
        hour = datetime.now().hour
        return "light" if 6 <= hour < 18 else "dark"
    elif mode == "system":
        try:
            app = QApplication.instance()
            if app:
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