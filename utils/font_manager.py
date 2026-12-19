"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/font_manager.py)

مسئولیت: بررسی و مدیریت دارایی‌های محلی (Assets) و فونت‌های مورد نیاز برنامه.
این ماژول وابستگی‌های خارجی محیط چت (مانند فایل‌های highlight.js و بررسی نصب فونت‌ها در
پوشه یکپارچه `resources/fonts`) را مدیریت می‌کند.
"""

from __future__ import annotations

import os
import sys
from typing import List

import requests

# تنظیم مسیر ریشه پروژه سازگار با هر دو حالت سورس پایتون و فایل اجرایی PyInstaller
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = (
    os.path.dirname(sys.executable)
    if getattr(sys, "frozen", False)
    else os.path.dirname(CURRENT_DIR)
)


def _resolve_fonts_dir() -> str:
    """یافتن مسیر پوشه یکپارچه `resources/fonts` با پشتیبانی از حالت بسته‌بندی‌شده (`sys._MEIPASS`)."""
    fonts_dir = os.path.join(PROJECT_ROOT, "resources", "fonts")
    if os.path.isdir(fonts_dir):
        return fonts_dir

    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled_dir = os.path.join(str(meipass), "resources", "fonts")
            if os.path.isdir(bundled_dir):
                return bundled_dir

    return fonts_dir


def ensure_local_assets() -> str:
    """
    بررسی می‌کند که آیا فایل‌های مورد نیاز برای Syntax Highlighting دانلود شده‌اند یا خیر.
    در صورت عدم وجود، آن‌ها را از اینترنت با تایم‌اوت مشخص دانلود و در پوشه resources/assets ذخیره می‌کند
    تا در صورت قطعی اینترنت، رابط کاربری در لحظه شروع قفل (Freeze) نشود.
    خروجی: مسیر پوشه assets
    """
    assets_dir = os.path.join(PROJECT_ROOT, "resources", "assets")
    os.makedirs(assets_dir, exist_ok=True)

    files_to_download = {
        "highlight.min.js": "https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/highlight.min.js",
        "atom-one-dark.min.css": "https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/styles/atom-one-dark.min.css",
    }

    for filename, url in files_to_download.items():
        filepath = os.path.join(assets_dir, filename)
        if not os.path.exists(filepath):
            try:
                response = requests.get(url, timeout=5.0)
                response.raise_for_status()
                with open(filepath, "wb") as f:
                    f.write(response.content)
            except Exception as e:
                print(f"خطا در دانلود فایل {filename}: {e}")

    return assets_dir


def get_uninstalled_fonts() -> List[str]:
    """
    لیست فونت‌های نصب‌نشده‌ی داخل پوشه یکپارچه `resources/fonts` را با بررسی پوشه Fonts ویندوز پیدا می‌کند.
    در سیستم‌عامل‌های غیر‌ویندوزی، لیست خالی برمی‌گرداند.
    خروجی: لیستی از نام فایل فونت‌هایی که روی سیستم نصب نیستند.
    """
    if sys.platform != "win32":
        return []

    fonts_dir = _resolve_fonts_dir()
    if not os.path.exists(fonts_dir):
        return []

    windows_fonts_dir = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")
    uninstalled: List[str] = []

    for root, dirs, files in os.walk(fonts_dir):
        dirs.sort()
        for filename in sorted(files):
            if filename.lower().endswith((".ttf", ".otf")):
                dest_path = os.path.join(windows_fonts_dir, filename)
                if not os.path.exists(dest_path):
                    uninstalled.append(filename)

    return uninstalled