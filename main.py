"""
برنامه پیشنهاددهنده پروژه برنامه‌نویسی — اتاق فرمان برنامه‌نویسی (CCR)
نقطه ورود سبک برنامه (Bootstrap) در ریشه پروژه (مسیر: main.py)

مسئولیت‌ها:
۱. فعال‌سازی `faulthandler`، تنظیم مسیر مطلق ریشه پروژه و نصب قلاب خطای سراسری (با ایزولاسیون افزونه‌ها).
۲. ثبت `AppUserModelID` در ویندوز، راه‌اندازی `QApplication` با پشتیبانی از High DPI و جهت راست‌به‌چپ.
۳. اعمال آیکون رسمی برنامه (`resources/log/logo.ico`) و ساخت/به‌روزرسانی خودکار شورتکات دسکتاپ.
۴. پاک‌سازی اولیه گفتگوهای خالی، بارگذاری کامل تمام وزن‌های فونت پروژه، نمایش `SplashScreen` و `OnboardingWindow`.
5. نمونه‌سازی و نمایش `MainWindow` (بازصادرشده از `ui.main_window` برای سازگاری ۱۰۰ درصدی).
"""

from __future__ import annotations

import ctypes
import faulthandler
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional

# فعال‌سازی ردیاب خطاهای سطح پایین (C++ / Segfault) در صورت وجود خروجی استاندارد
try:
    if sys.stderr is not None:
        faulthandler.enable()
except Exception:
    pass

# تعریف مطلق مسیر ریشه پروژه بدون اتکا به os.getcwd
APP_ROOT: Path = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
PROJECT_ROOT: str = str(APP_ROOT)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from core.api_client import init_clients
from core.config import APP_USER_MODEL_ID
from data import storage
from ui.main_window import CustomTitleBar, MainWindow
from ui.main_window.integrations_controller import (
    install_global_exception_hook as _install_global_exception_hook,
)
from ui.main_window.styles import create_valid_app_font as _create_valid_app_font
from ui.onboarding import OnboardingWindow
from ui.splash_screen import SplashScreen
from utils.icon_converter import load_app_icon
from utils.shortcut import create_desktop_shortcut


def _resolve_fonts_dir() -> str:
    """تشخیص مسیر پوشه یکپارچه فونت‌ها (`resources/fonts`) در حالت سورس و بسته PyInstaller."""
    primary_dir = os.path.join(PROJECT_ROOT, "resources", "fonts")
    if os.path.isdir(primary_dir):
        return primary_dir

    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled_dir = os.path.join(str(meipass), "resources", "fonts")
            if os.path.isdir(bundled_dir):
                return bundled_dir

    return primary_dir


def _load_app_fonts() -> Dict[str, str]:
    """
    بارگذاری تمام فایل‌های وزن فونت (`.ttf` و `.otf`) از پوشه یکپارچه `resources/fonts`
    (شامل زیرپوشه‌های احتمالی) و ثبت نام خانواده اصلی هر پوشه در لایه داده (`storage.register_fonts`).
    """
    font_dir = _resolve_fonts_dir()
    loaded_fonts: Dict[str, str] = {"سیستم (پیش‌فرض)": "Segoe UI"}

    if os.path.isdir(font_dir):
        for folder_name in sorted(os.listdir(font_dir)):
            folder_path = os.path.join(font_dir, folder_name)
            if not os.path.isdir(folder_path):
                continue

            regular_family: Optional[str] = None
            discovered_families: List[str] = []

            for root, dirs, files in os.walk(folder_path):
                dirs.sort()
                for filename in sorted(files):
                    if not filename.lower().endswith((".ttf", ".otf")):
                        continue

                    font_path = os.path.join(root, filename)
                    font_id = QFontDatabase.addApplicationFont(font_path)
                    if font_id == -1:
                        continue

                    families = QFontDatabase.applicationFontFamilies(font_id)
                    for fam in families:
                        if fam not in discovered_families:
                            discovered_families.append(fam)

                    if regular_family is None and families and "regular" in filename.lower():
                        regular_family = families[0]

            if regular_family is not None:
                loaded_fonts[folder_name] = regular_family
            elif discovered_families:
                # انتخاب کوتاه‌ترین نام خانواده جهت جلوگیری از ثبت نام وزن خاص (مانند Black) به‌جای نام اصلی
                loaded_fonts[folder_name] = min(discovered_families, key=len)

    storage.register_fonts(loaded_fonts)
    return loaded_fonts


def main() -> None:
    """نقطه شروع اجرای نرم‌افزار اتاق فرمان برنامه‌نویسی (CCR)."""
    _install_global_exception_hook()

    # ثبت شناسه یکتای برنامه در تسک‌بار ویندوز پیش از ساخت QApplication جهت نمایش آیکون رسمی CCR
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("CCR")
    app.setApplicationDisplayName("اتاق فرمان برنامه‌نویسی")
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    # اعمال سراسری آیکون رسمی روی کل برنامه و دیالوگ‌ها + ساخت/به‌روزرسانی شورتکات دسکتاپ
    app_icon = load_app_icon(APP_ROOT)
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    create_desktop_shortcut()

    # پاک‌سازی اولیه گفتگوهای خالی باقی‌مانده از نشست‌های قبلی پیش از بارگذاری سایدبار
    try:
        storage.cleanup_empty_chats()
    except Exception:
        pass

    # بارگذاری فونت‌ها و اعمال فونت پایه معتبر پیش از ساخت ویجت‌ها
    loaded_fonts = _load_app_fonts()
    actual_font_name, slider_val = storage.get_ui_font()
    initial_pt_size = max(9, (8 + (slider_val * 2)) - 3)
    custom_font = _create_valid_app_font(actual_font_name, initial_pt_size)
    app.setFont(custom_font)

    # نمایش فوری اسپلش اسکرین
    splash = SplashScreen()
    splash.show()
    app.processEvents()

    # اجرای ویزارد راه‌اندازی در اولین اجرای برنامه
    if storage.get_setting("is_first_run", "True") == "True":
        splash.hide()
        wizard = OnboardingWindow()
        wizard.setFont(custom_font)
        wizard.exec()
        init_clients()
        splash.show()
        app.processEvents()

    # ساخت و نمایش پنجره اصلی برنامه
    window = MainWindow(available_fonts=loaded_fonts)
    if not app_icon.isNull():
        window.setWindowIcon(app_icon)

    splash.close()
    window.show()

    sys.exit(app.exec())


__all__ = [
    "APP_ROOT",
    "PROJECT_ROOT",
    "CustomTitleBar",
    "MainWindow",
    "main",
]


if __name__ == "__main__":
    main()