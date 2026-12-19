"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/font_installer.py)

اسکریپت مستقل نصب فونت در ویندوز (Font Installer Worker)
این اسکریپت نیازی به PyQt/PySide ندارد و به صورت مجزا با دسترسی Administrator اجرا می‌شود.
وظایف:
۱. اسکن پوشه یکپارچه resources/fonts
۲. کپی فایل‌های ttf و otf در C:\\Windows\\Fonts
۳. ثبت کلیدها در رجیستری ویندوز
۴. اطلاع به سیستم‌عامل برای رفرش کردن کش فونت‌ها
"""

from __future__ import annotations

import ctypes
import os
import shutil
import sys

if sys.platform == "win32":
    import winreg
else:
    winreg = None  # type: ignore[assignment]


def _resolve_fonts_dir() -> str:
    """یافتن مسیر پوشه یکپارچه `resources/fonts` در حالت سورس و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        project_root = os.path.dirname(sys.executable)
        fonts_dir = os.path.join(project_root, "resources", "fonts")
        if not os.path.exists(fonts_dir):
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                bundled_dir = os.path.join(str(meipass), "resources", "fonts")
                if os.path.exists(bundled_dir):
                    return bundled_dir
        return fonts_dir

    current_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(current_dir)
    return os.path.join(project_root, "resources", "fonts")


def install_fonts() -> None:
    """نصب تمام فایل‌های `.ttf` و `.otf` موجود در `resources/fonts` روی سیستم‌عامل ویندوز."""
    if sys.platform != "win32" or winreg is None:
        print("نصب سیستمی فونت‌ها از طریق این اسکریپت فقط در سیستم‌عامل ویندوز پشتیبانی می‌شود.")
        return

    # بررسی اینکه آیا اسکریپت واقعاً با دسترسی ادمین اجرا شده است یا خیر
    if not ctypes.windll.shell32.IsUserAnAdmin():
        print("خطا: این اسکریپت برای نصب فونت نیازمند دسترسی Administrator است.")
        sys.exit(1)

    fonts_dir = _resolve_fonts_dir()

    if not os.path.exists(fonts_dir):
        print(f"پوشه فونت‌ها در مسیر مورد انتظار یافت نشد: {fonts_dir}")
        sys.exit(0)

    windows_fonts_dir = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")
    fonts_installed = False

    # جستجو در فایل‌های پوشه یکپارچه resources/fonts
    for root, dirs, files in os.walk(fonts_dir):
        dirs.sort()
        for filename in sorted(files):
            if filename.lower().endswith((".ttf", ".otf")):
                font_path = os.path.join(root, filename)
                dest_path = os.path.join(windows_fonts_dir, filename)

                # اگر فونت از قبل در ویندوز موجود نباشد
                if not os.path.exists(dest_path):
                    try:
                        # ۱. کپی فایل در مسیر فونت‌های ویندوز
                        shutil.copy2(font_path, dest_path)

                        # ۲. استخراج نام و پسوند برای ثبت دقیق در رجیستری
                        font_name, ext = os.path.splitext(filename)
                        font_type = "(OpenType)" if ext.lower() == ".otf" else "(TrueType)"
                        reg_key_name = f"{font_name} {font_type}"

                        # ۳. ثبت کلید فونت در رجیستری ویندوز
                        reg_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path, 0, winreg.KEY_SET_VALUE) as key:
                            winreg.SetValueEx(key, reg_key_name, 0, winreg.REG_SZ, filename)

                        # ۴. معرفی مستقیم فایل به هسته گرافیکی ویندوز (GDI)
                        ctypes.windll.gdi32.AddFontResourceW(dest_path)
                        fonts_installed = True
                        print(f"فونت '{filename}' با موفقیت نصب شد.")

                    except Exception as e:
                        print(f"خطا در نصب فونت '{filename}': {e}")

    # ۵. در صورتی که حتی یک فونت نصب شده باشد، به کل سیستم پیام آپدیت فونت می‌فرستیم
    if fonts_installed:
        HWND_BROADCAST = 0xFFFF
        WM_FONTCHANGE = 0x001D
        SMTO_ABORTIFHUNG = 0x0002
        # ارسال سیگنال رفرش با تایم‌اوت ۱ ثانیه تا برنامه هنگ نکند
        ctypes.windll.user32.SendMessageTimeoutW(
            HWND_BROADCAST,
            WM_FONTCHANGE,
            0,
            0,
            SMTO_ABORTIFHUNG,
            1000,
            None,
        )
        print("اطلاعات کش فونت سیستم‌عامل با موفقیت بروزرسانی شد.")
    else:
        print("هیچ فونت جدیدی برای نصب یافت نشد (فونت‌ها قبلاً نصب شده‌اند).")


if __name__ == "__main__":
    try:
        install_fonts()
    except Exception as e:
        print(f"خطای پیش‌بینی نشده: {e}")