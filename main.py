"""
برنامه پیشنهاددهنده پروژه برنامه‌نویسی — اتاق فرمان برنامه‌نویسی (CCR)
نقطه ورود سبک برنامه (Bootstrap) در ریشه پروژه (مسیر: main.py)

مسئولیت‌ها (همراه با یکپارچه‌سازی کامل لایه تاب‌آوری `core/resilience.py`):
۱. فعال‌سازی `faulthandler`، تنظیم مسیر مطلق ریشه پروژه و خودترمیمی پایگاه داده SQLite
   (`ensure_sqlite_db_healthy`) پیش از ایمپورت `data.storage`.
۲. راه‌اندازی گارد کرش استارتاپ (`begin_startup_guard`) پیش از ساخت `QApplication` برای
   تشخیص کرش‌های پیاپی و فعال‌سازی خودکار حالت امن (`Safe Mode`) + `--disable-gpu`.
۳. نصب قلاب خطای سراسری (با ایزولاسیون افزونه‌ها و ثبت در لاگ چرخشی تاب‌آوری).
۴. بارگذاری ایمن بخش‌های غیراصلی (`SplashScreen`، `OnboardingWindow`، آیکون و شورتکات) با `safe_import` / `safe_call`.
۵. ثبت پایداری استارتاپ (`mark_startup_success`) پس از اجرای پایدار حلقه رویداد و ثبت خروج تمیز (`mark_clean_exit`).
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

# ایمپورت لایه تاب‌آوری (۱۰۰٪ کتابخانه استاندارد پایتون در زمان ایمپورت)
from core.resilience import (
    begin_startup_guard,
    ensure_sqlite_db_healthy,
    get_resilience_log_path,
    log_resilience_error,
    mark_clean_exit,
    mark_startup_success,
    record_feature_ok,
    safe_call,
    safe_import,
)

# گام حیاتی پیش از ایمپورت `data.storage`: بررسی و خودترمیمی ایمن فایل SQLite
# تا اجرای `init_db()` در زمان ایمپورت `data.storage` هرگز به دلیل خرابی دیتابیس کرش نکند
ensure_sqlite_db_healthy(APP_ROOT)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from data import storage
from ui.main_window import CustomTitleBar, MainWindow
from ui.main_window.integrations_controller import (
    install_global_exception_hook as _install_global_exception_hook,
)
from ui.main_window.styles import create_valid_app_font as _create_valid_app_font

# ایمپورت ایمن ماژول‌های غیراصلی استارتاپ (در صورت خرابی یا نبود، برنامه بدون کرش بالا می‌آید)
APP_USER_MODEL_ID: str = str(
    safe_import(
        "app_config",
        "core.config",
        "APP_USER_MODEL_ID",
        display_name="تنظیمات هسته",
        default="CCR.CodeCommandRoom.App",
    )
    or "CCR.CodeCommandRoom.App"
)

init_clients = safe_import(
    "api_client",
    "core.api_client",
    "init_clients",
    display_name="کلاینت ارتباط با هوش مصنوعی",
    default=None,
)

OnboardingWindow = safe_import(
    "onboarding_wizard",
    "ui.onboarding",
    "OnboardingWindow",
    display_name="ویزارد راه‌اندازی اولیه",
    default=None,
)

SplashScreen = safe_import(
    "splash_screen",
    "ui.splash_screen",
    "SplashScreen",
    display_name="صفحه بارگذاری",
    default=None,
)

load_app_icon = safe_import(
    "app_icon",
    "utils.icon_converter",
    "load_app_icon",
    display_name="آیکون برنامه",
    default=None,
)

create_desktop_shortcut = safe_import(
    "desktop_shortcut",
    "utils.shortcut",
    "create_desktop_shortcut",
    display_name="شورتکات دسکتاپ",
    default=None,
)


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
    بارگذاری ایمن تمام فایل‌های وزن فونت (`.ttf` و `.otf`) از پوشه یکپارچه `resources/fonts`
    (شامل زیرپوشه‌های احتمالی) و ثبت نام خانواده اصلی هر پوشه در لایه داده (`storage.register_fonts`).
    """
    font_dir = _resolve_fonts_dir()
    loaded_fonts: Dict[str, str] = {"سیستم (پیش‌فرض)": "Segoe UI"}

    try:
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
                        try:
                            font_id = QFontDatabase.addApplicationFont(font_path)
                        except Exception:
                            continue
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
    except Exception as exc:
        log_resilience_error("app_fonts", f"Error loading custom fonts: {exc}", exc=exc)

    safe_call("app_fonts", storage.register_fonts, loaded_fonts, display_name="بارگذاری فونت‌ها")
    return loaded_fonts


def _resolve_initial_ui_font_spec() -> tuple[str, int]:
    """واکشی ایمن نام فونت و مقدار اسلایدر رابط کاربری با مقدار پشتیبان معتبر."""
    raw = safe_call(
        "sqlite_db",
        storage.get_ui_font,
        default=("Segoe UI", 3),
        display_name="پایگاه داده گفتگوها",
    )
    if isinstance(raw, (tuple, list)) and len(raw) >= 2:
        family = str(raw[0] or "Segoe UI").strip() or "Segoe UI"
        try:
            slider_val = max(1, min(5, int(raw[1])))
        except (TypeError, ValueError):
            slider_val = 3
        return family, slider_val
    return "Segoe UI", 3


def main() -> None:
    """نقطه شروع اجرای نرم‌افزار اتاق فرمان برنامه‌نویسی (CCR)."""
    # ۱. آغاز گارد کرش استارتاپ پیش از ساخت QApplication (تزریق خودکار --disable-gpu در حالت امن)
    begin_startup_guard(sys.argv[1:])

    # ۲. نصب قلاب سراسری خطا (ایزولاسیون افزونه‌ها + ثبت در لاگ چرخشی تاب‌آوری)
    safe_call(
        "global_excepthook",
        _install_global_exception_hook,
        display_name="قلاب خطای سراسری",
    )

    # ۳. اطمینان مجدد از سلامت دیتابیس پیش از عملیات استارتاپ (در صورت تغییر فایل پیش از فراخوانی main)
    db_healthy, _ = ensure_sqlite_db_healthy(APP_ROOT)
    if not db_healthy:
        safe_call("sqlite_db", storage.init_db, display_name="پایگاه داده گفتگوها")

    # ۴. ثبت شناسه یکتای برنامه در تسک‌بار ویندوز پیش از ساخت QApplication جهت نمایش آیکون رسمی CCR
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

    # تضمین ثبت خروج تمیز برنامه برای جلوگیری از شمارش اشتباهی به‌عنوان کرش استارتاپ
    app.aboutToQuit.connect(mark_clean_exit)

    # ۵. اعمال ایمن آیکون رسمی و ساخت/به‌روزرسانی شورتکات دسکتاپ
    app_icon = safe_call(
        "app_icon",
        load_app_icon,
        APP_ROOT,
        default=QIcon(),
        display_name="آیکون برنامه",
    )
    if isinstance(app_icon, QIcon) and not app_icon.isNull():
        app.setWindowIcon(app_icon)
        record_feature_ok("app_icon", display_name="آیکون برنامه")

    safe_call(
        "desktop_shortcut",
        create_desktop_shortcut,
        display_name="شورتکات دسکتاپ",
    )

    # ۶. پاک‌سازی اولیه گفتگوهای خالی باقی‌مانده از نشست‌های قبلی پیش از بارگذاری سایدبار
    safe_call(
        "sqlite_db",
        storage.cleanup_empty_chats,
        display_name="پایگاه داده گفتگوها",
    )

    # ۷. بارگذاری فونت‌ها و اعمال فونت پایه معتبر پیش از ساخت ویجت‌ها
    loaded_fonts = _load_app_fonts()
    actual_font_name, slider_val = _resolve_initial_ui_font_spec()
    initial_pt_size = max(9, (8 + (slider_val * 2)) - 3)
    custom_font = _create_valid_app_font(actual_font_name, initial_pt_size)
    app.setFont(custom_font)

    # ۸. نمایش ایمن اسپلش اسکرین (در صورت خرابی یا نبود، برنامه بدون توقف ادامه می‌دهد)
    splash = None
    if SplashScreen is not None:
        splash = safe_call(
            "splash_screen",
            SplashScreen,
            default=None,
            display_name="صفحه بارگذاری",
        )
        if splash is not None:
            record_feature_ok("splash_screen", display_name="صفحه بارگذاری")
            safe_call("splash_screen", splash.show, display_name="صفحه بارگذاری")
            app.processEvents()

    # ۹. اجرای ایمن ویزارد راه‌اندازی در اولین اجرای برنامه
    is_first_run = safe_call(
        "sqlite_db",
        storage.get_setting,
        "is_first_run",
        "True",
        default="False",
        display_name="پایگاه داده گفتگوها",
    )
    if str(is_first_run) == "True" and OnboardingWindow is not None:
        if splash is not None:
            safe_call("splash_screen", splash.hide, display_name="صفحه بارگذاری")

        wizard = safe_call(
            "onboarding_wizard",
            OnboardingWindow,
            default=None,
            display_name="ویزارد راه‌اندازی اولیه",
        )
        if wizard is not None:
            record_feature_ok("onboarding_wizard", display_name="ویزارد راه‌اندازی اولیه")
            safe_call("onboarding_wizard", wizard.setFont, custom_font, display_name="ویزارد راه‌اندازی اولیه")
            safe_call("onboarding_wizard", wizard.exec, display_name="ویزارد راه‌اندازی اولیه")
            safe_call("api_client", init_clients, display_name="کلاینت ارتباط با هوش مصنوعی")

        if splash is not None:
            safe_call("splash_screen", splash.show, display_name="صفحه بارگذاری")
            app.processEvents()

    # ۱۰. ساخت و نمایش پنجره اصلی برنامه (با محافظت نهایی در برابر خطای غیرمنتظره بحرانی)
    try:
        window = MainWindow(available_fonts=loaded_fonts)
    except Exception as fatal_exc:
        log_resilience_error("main_window", f"Fatal error initializing MainWindow: {fatal_exc}", exc=fatal_exc)
        if splash is not None:
            safe_call("splash_screen", splash.close, display_name="صفحه بارگذاری")
        try:
            QMessageBox.critical(
                None,
                "خطای بحرانی در راه‌اندازی برنامه",
                "امکان باز کردن پنجره اصلی برنامه وجود نداشت.\n\n"
                f"علت: {fatal_exc}\n\n"
                f"مسیر فایل لاگ برای عیب‌یابی:\n{get_resilience_log_path()}",
            )
        except Exception:
            pass
        sys.exit(1)

    if isinstance(app_icon, QIcon) and not app_icon.isNull():
        window.setWindowIcon(app_icon)

    if splash is not None:
        safe_call("splash_screen", splash.close, display_name="صفحه بارگذاری")

    window.show()

    # ۱۱. ثبت موفقیت پایدار استارتاپ ۳ ثانیه پس از باز شدن پنجره و پایداری حلقه رویداد
    QTimer.singleShot(3000, mark_startup_success)

    exit_code = 0
    try:
        exit_code = int(app.exec())
    finally:
        mark_clean_exit()

    sys.exit(exit_code)


__all__ = [
    "APP_ROOT",
    "PROJECT_ROOT",
    "CustomTitleBar",
    "MainWindow",
    "main",
]


if __name__ == "__main__":
    main()