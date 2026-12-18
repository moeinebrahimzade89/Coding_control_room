"""
لایه ابزارهای کمکی (Utils Layer) - مسیر: utils/shortcut.py

این ماژول وظیفه دارد در اولین اجرای برنامه، یک شورتکات با نام CCR
روی دسکتاپ کاربر ایجاد کند تا دسترسی به برنامه آسان‌تر شود.
فایل هدف برای اجرا: main.py (در ریشه اصلی پروژه)
"""

import os
import sys

# ایمپورت ایمن کتابخانه pywin32
try:
    import win32com.client
    _has_win32 = True
except ImportError:
    _has_win32 = False


def create_desktop_shortcut() -> bool:
    """
    بررسی می‌کند که آیا شورتکات برنامه (CCR.lnk) روی دسکتاپ وجود دارد یا خیر.
    اگر وجود نداشت، مسیرها را به صورت داینامیک محاسبه کرده و آن را می‌سازد.
    """
    if not _has_win32:
        print("[Shortcut] Library 'pywin32' is not installed. Run 'pip install pywin32' to enable desktop shortcuts.")
        return False

    try:
        # متصل شدن به Windows Shell API برای یافتن مسیر دقیق دسکتاپ کاربر
        shell = win32com.client.Dispatch("WScript.Shell")
        desktop_path = shell.SpecialFolders("Desktop")
        shortcut_path = os.path.join(desktop_path, "CCR.lnk")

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

        # بررسی شورتکات قبلی: اگر وجود دارد و به مسیر صحیح اشاره می‌کند، نیازی به ساخت مجدد نیست
        if os.path.exists(shortcut_path):
            try:
                existing_shortcut = shell.CreateShortCut(shortcut_path)
                if f'"{main_py_path}"' in existing_shortcut.Arguments:
                    return True
            except Exception:
                return True

        # مسیر مفسر پایتون (مثل python.exe)
        python_exe = sys.executable
        
        # ترفند حرفه‌ای: استفاده از pythonw.exe برای جلوگیری از باز شدن پنجره مزاحم CMD در پس‌زمینه برنامه
        if python_exe.lower().endswith("python.exe"):
            pythonw_exe = python_exe[:-10] + "pythonw.exe"
            if os.path.exists(pythonw_exe):
                python_exe = pythonw_exe

        # ایجاد و کانفیگ فایل شورتکات
        shortcut = shell.CreateShortCut(shortcut_path)
        shortcut.Targetpath = python_exe
        shortcut.Arguments = f'"{main_py_path}"'
        
        # تنظیم پوشه کاری (Working Directory) روی پوشه اصلی پروژه تا ایمپورت‌ها دچار خطا نشوند
        shortcut.WorkingDirectory = project_root
        
        # تنظیم آیکون شورتکات
        shortcut.IconLocation = python_exe
        
        # ذخیره فایل در دسکتاپ
        shortcut.save()
        
        print(f"[Shortcut] Successfully created/updated desktop shortcut at: {shortcut_path}")
        return True

    except Exception as e:
        print(f"[Shortcut Error] Failed to create desktop shortcut: {e}")
        return False