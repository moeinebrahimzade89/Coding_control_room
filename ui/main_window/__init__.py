"""
پکیج پنجره اصلی و کنترلرهای هماهنگی CCR (مسیر: ui/main_window/__init__.py)

اکسپورت تمیز `MainWindow` و `CustomTitleBar` بدون اجرای هیچ منطق جانبی در زمان ایمپورت.
"""

from ui.main_window.window import CustomTitleBar, MainWindow

__all__ = [
    "CustomTitleBar",
    "MainWindow",
]