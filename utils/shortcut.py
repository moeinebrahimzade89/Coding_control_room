"""
لایه ابزارهای کمکی (Utils Layer) - مسیر: utils/shortcut.py

این ماژول وظیفه دارد در اجرای برنامه روی سیستم‌عامل ویندوز، یک شورتکات با نام CCR
روی دسکتاپ کاربر ایجاد یا به‌روزرسانی کند تا دسترسی به برنامه آسان‌تر شود و آیکون
رسمی برنامه (`resources/log/logo.ico`) روی دسکتاپ نمایش داده شود.
فایل هدف برای اجرا: main.py (در ریشه اصلی پروژه) یا فایل اجرایی بسته‌بندی‌شده (PyInstaller).
"""

import ctypes
import os
import sys

# ایمپورت ایمن کتابخانه pywin32
try:
    import win32com.client
    _has_win32 = True
except ImportError:
    _has_win32 = False

# ایمپورت ایمن مبدل آیکون رسمی برنامه (PNG -> ICO چندسایزه)
try:
    from utils.icon_converter import ensure_app_ico
except ImportError:
    ensure_app_ico = None


def _normalize_win_path(path_value: str) -> str:
    """نرمال‌سازی مسیرهای ویندوزی (حذف فاصله اضافی، یکسان‌سازی جداکننده‌ها و حروف کوچک/بزرگ)."""
    cleaned = str(path_value or "").strip().strip('"')
    if not cleaned:
        return ""
    try:
        return os.path.normcase(os.path.normpath(cleaned))
    except Exception:
        return cleaned.lower()


def _normalize_arguments(args_value: str) -> str:
    """نرمال‌سازی رشته آرگومان‌های شورتکات جهت مقایسه دقیق و بدون حساسیت به حروف در ویندوز."""
    cleaned = str(args_value or "").strip()
    if not cleaned:
        return ""
    # اگر آرگومان صرفاً یک مسیر کوتیشن‌دار (مانند "C:\...\main.py") باشد، خود مسیر را نرمال کن
    if len(cleaned) >= 2 and cleaned.startswith('"') and cleaned.endswith('"') and cleaned.count('"') == 2:
        inner = _normalize_win_path(cleaned[1:-1])
        return f'"{inner}"'
    return cleaned.lower()


def _normalize_icon_location(icon_value: str) -> str:
    """نرمال‌سازی رشته IconLocation (قالب `path,index`) برای مقایسه دقیق با شورتکات موجود."""
    cleaned = str(icon_value or "").strip()
    if not cleaned:
        return ""
    if "," in cleaned:
        raw_path, raw_idx = cleaned.rsplit(",", 1)
        norm_path = _normalize_win_path(raw_path)
        norm_idx = raw_idx.strip() or "0"
        return f"{norm_path},{norm_idx}"
    return f"{_normalize_win_path(cleaned)},0"


def _refresh_windows_icon_cache() -> None:
    """نوسازی فوری کش آیکون اکسپلورر ویندوز تا آیکون جدید روی دسکتاپ بلافاصله اعمال شود."""
    try:
        # SHCNE_ASSOCCHANGED = 0x08000000, SHCNF_IDLIST = 0x0000
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass


def create_desktop_shortcut() -> bool:
    """
    بررسی می‌کند که آیا شورتکات برنامه (CCR.lnk) روی دسکتاپ ویندوز وجود دارد و کاملاً
    به‌روز (شامل مسیر اجرا، آرگومان‌ها، پوشه کاری و آیکون رسمی `logo.ico`) است یا خیر.
    در صورت نبود شورتکات، قدیمی بودن آیکون/مسیر یا آسیب‌دیدگی فایل `.lnk`، آن را
    به‌صورت خودکار ایجاد یا بازنویسی کرده و کش آیکون ویندوز را نوسازی می‌کند.
    """
    # محدودیت سیستم‌عامل: شورتکات `.lnk` صرفاً مخصوص ویندوز است
    if sys.platform != "win32":
        return False

    if not _has_win32:
        print("[Shortcut] Library 'pywin32' is not installed. Run 'pip install pywin32' to enable desktop shortcuts.")
        return False

    try:
        # متصل شدن به Windows Shell API برای یافتن مسیر دقیق دسکتاپ کاربر
        shell = win32com.client.Dispatch("WScript.Shell")
        desktop_path = shell.SpecialFolders("Desktop")
        shortcut_path = os.path.join(desktop_path, "CCR.lnk")

        is_frozen = bool(getattr(sys, "frozen", False))

        if is_frozen:
            # حالت فایل اجرایی بسته‌بندی‌شده (PyInstaller .exe)
            target_path = os.path.abspath(sys.executable)
            project_root = os.path.dirname(target_path)
            expected_arguments = ""
            fallback_icon = f"{target_path},0"
        else:
            # مسیر پوشه utils و پوشه اصلی پروژه
            current_dir = os.path.dirname(os.path.abspath(__file__))
            project_root = os.path.dirname(current_dir)

            # مسیر دقیق فایل اجرایی main.py در ریشه اصلی پروژه (با پشتیبانی سازگار از مسیر قدیمی)
            main_py_path = os.path.join(project_root, "main.py")
            if not os.path.exists(main_py_path):
                fallback_path = os.path.join(project_root, "ui", "main.py")
                if os.path.exists(fallback_path):
                    main_py_path = fallback_path
                else:
                    print(f"[Shortcut Warn] Cannot find target file at: {main_py_path}")
                    return False

            # مسیر مفسر پایتون (مثل python.exe)
            python_exe = os.path.abspath(sys.executable)

            # ترفند حرفه‌ای: استفاده از pythonw.exe برای جلوگیری از باز شدن پنجره مزاحم CMD در پس‌زمینه برنامه
            if python_exe.lower().endswith("python.exe"):
                pythonw_exe = python_exe[:-10] + "pythonw.exe"
                if os.path.exists(pythonw_exe):
                    python_exe = pythonw_exe

            target_path = python_exe
            expected_arguments = f'"{main_py_path}"'
            fallback_icon = f"{python_exe},0"

        # تولید و دریافت مسیر مطلق آیکون رسمی چندسایزه (logo.ico) پیش از بررسی شورتکات قبلی
        ico_path = None
        if ensure_app_ico is not None:
            try:
                ico_path = ensure_app_ico(project_root)
            except Exception as icon_err:
                print(f"[Shortcut Warn] Could not prepare official app .ico: {icon_err}")

        if ico_path is not None and os.path.exists(str(ico_path)):
            expected_icon = f"{os.path.abspath(str(ico_path))},0"
        else:
            expected_icon = fallback_icon

        # بررسی شورتکات قبلی: تنها زمانی بدون بازنویسی خارج می‌شود که هر چهار مشخصه دقیقاً منطبق باشند
        if os.path.exists(shortcut_path):
            try:
                existing_shortcut = shell.CreateShortCut(shortcut_path)
                same_target = _normalize_win_path(existing_shortcut.Targetpath) == _normalize_win_path(target_path)
                same_args = _normalize_arguments(existing_shortcut.Arguments) == _normalize_arguments(expected_arguments)
                same_workdir = _normalize_win_path(existing_shortcut.WorkingDirectory) == _normalize_win_path(project_root)
                same_icon = _normalize_icon_location(existing_shortcut.IconLocation) == _normalize_icon_location(expected_icon)

                if same_target and same_args and same_workdir and same_icon:
                    return True
            except Exception:
                # در صورت آسیب‌دیدگی فایل .lnk قبلی، اجازه می‌دهیم شورتکات سالم بازنویسی شود
                pass

        # ایجاد و کانفیگ فایل شورتکات
        shortcut = shell.CreateShortCut(shortcut_path)
        shortcut.Targetpath = target_path
        shortcut.Arguments = expected_arguments

        # تنظیم پوشه کاری (Working Directory) روی پوشه اصلی پروژه تا ایمپورت‌ها دچار خطا نشوند
        shortcut.WorkingDirectory = project_root

        # تنظیم آیکون رسمی برنامه و توضیحات شورتکات
        shortcut.IconLocation = expected_icon
        shortcut.Description = "CCR - اتاق فرمان برنامه‌نویسی"

        # ذخیره فایل در دسکتاپ و نوسازی فوری کش آیکون اکسپلورر ویندوز
        shortcut.save()
        _refresh_windows_icon_cache()

        print(f"[Shortcut] Successfully created/updated desktop shortcut at: {shortcut_path}")
        return True

    except Exception as e:
        print(f"[Shortcut Error] Failed to create desktop shortcut: {e}")
        return False