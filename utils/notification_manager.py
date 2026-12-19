"""
مدیر اعلان‌های سیستم‌عامل (OS Notification Manager)
مسیر: utils/notification_manager.py
---------------------------------------------------
وظیفه این کلاس ارتباط با سیستم‌عامل برای ارسال نوتفیکیشن‌های بومی (Native) است.
این فایل از الگوی Dependency Injection پیروی می‌کند و پنجره اصلی را می‌گیرد
تا وضعیت آن (مینیمایز بودن) را بررسی کرده و در صورت نیاز آن را بازیابی کند.

در این نسخه:
- خروج از منوی System Tray به جای `QApplication.instance().quit` از طریق `self.mw.close()`
  انجام می‌شود تا `MainWindow.closeEvent`، توقف ایمن تردها، تخلیه افزونه‌ها و گارد آپدیت
  به‌طور کامل اجرا شوند.
- تمام Enumها و فراخوانی `QApplication.style()` به استاندارد ایمن Qt 6 (PySide6) ارتقا یافته‌اند.
"""

from __future__ import annotations

import os
import sys
from typing import Any

from PySide6.QtCore import QObject
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

# پیدا کردن مسیر ریشه پروژه و لوگو سازگار با حالت سورس و بسته PyInstaller
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))


def _resolve_project_root() -> str:
    """تشخیص مسیر ریشه برنامه در هر دو حالت سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(CURRENT_DIR)


def _resolve_logo_path() -> str:
    """یافتن مسیر فایل `resources/logo/logo.png` در حالت سورس و بسته PyInstaller (`_MEIPASS`)."""
    primary = os.path.join(_resolve_project_root(), "resources", "logo", "logo.png")
    if os.path.isfile(primary):
        return primary
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = os.path.join(str(meipass), "resources", "logo", "logo.png")
            if os.path.isfile(bundled):
                return bundled
    return primary


PROJECT_ROOT = _resolve_project_root()
LOGO_PATH = _resolve_logo_path()


class NotificationManager(QObject):
    def __init__(self, main_window: Any) -> None:
        # QObject بودن باعث می‌شود بتوانیم از سیستم سیگنال‌های کیوت استفاده کنیم
        super().__init__(main_window)
        self.mw = main_window

        # ۱. ساخت شیء System Tray (آیکون کنار ساعت ویندوز)
        self.tray_icon = QSystemTrayIcon(self)

        # ۲. تنظیم آیکون اختصاصی برنامه برای System Tray و نوتفیکیشن
        self.app_icon = self._resolve_tray_icon()
        self.tray_icon.setIcon(self.app_icon)

        # ۳. ساخت منوی کلیک راست برای آیکون کنار ساعت (توسعه‌پذیری)
        self._build_context_menu()

        # ۴. اتصال رویداد کلیک روی خود نوتفیکیشن
        # وقتی کاربر روی پیغام گوشه تصویر کلیک کند، برنامه باز می‌شود
        self.tray_icon.messageClicked.connect(self._restore_window)

        # ۵. نمایش آیکون در کنار ساعت
        self.tray_icon.show()

    def _resolve_tray_icon(self) -> QIcon:
        """
        بارگذاری ایمن آیکون System Tray با ترتیب اولویت:
        ۱. فایل لوگو در `LOGO_PATH`
        ۲. آیکون پنجره اصلی یا آیکون سراسری `QApplication`
        ۳. آیکون استاندارد سیستم‌عامل (`QStyle.StandardPixmap.SP_ComputerIcon`) با گارد ایمن `style is not None`
        """
        icon = QIcon(LOGO_PATH)
        if not icon.isNull():
            return icon

        if self.mw is not None:
            mw_icon = self.mw.windowIcon()
            if not mw_icon.isNull():
                return mw_icon

        app_icon = QApplication.windowIcon()
        if not app_icon.isNull():
            return app_icon

        style = QApplication.style()
        if style is not None:
            return style.standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)

        return QIcon()

    def _build_context_menu(self) -> None:
        """ساخت منوی کلیک راست برای آیکون System Tray با والد مشخص جهت جلوگیری از نشت حافظه."""
        self.tray_menu = QMenu(self.mw)

        # دکمه بازگردانی برنامه
        restore_action = self.tray_menu.addAction("نمایش اتاق فرمان")
        restore_action.triggered.connect(self._restore_window)

        self.tray_menu.addSeparator()  # خط جداکننده

        # دکمه خروج کامل و ایمن از برنامه (عبور قطعی از MainWindow.closeEvent)
        quit_action = self.tray_menu.addAction("خروج از برنامه")
        quit_action.triggered.connect(self._quit_application)

        # اختصاص منو به آیکون
        self.tray_icon.setContextMenu(self.tray_menu)

    def _quit_application(self) -> None:
        """
        خروج ایمن برنامه از طریق بستن پنجره اصلی (`self.mw.close()`) تا `MainWindow.closeEvent`،
        متدهای `shutdown()` کنترلرها، تخلیه افزونه‌ها، پاک‌سازی چت‌های خالی و گارد `_is_updating`
        به‌طور کامل اجرا شوند.
        """
        if self.mw is not None:
            self.mw.close()
            return

        app = QApplication.instance()
        if app is not None:
            app.quit()

    def notify_if_minimized(self, title: str, message: str, duration_ms: int = 3000) -> None:
        """
        ارسال نوتفیکیشن فقط در صورتی که برنامه مینیمایز یا مخفی شده باشد.

        پارامترها:
        title: تیتر نوتفیکیشن
        message: متن اصلی نوتفیکیشن
        duration_ms: مدت زمان نمایش روی صفحه (پیش‌فرض ۳ ثانیه)
        """
        if self.mw is None:
            return

        # بررسی وضعیت پنجره: آیا مینیمایز است یا کاملاً مخفی شده؟
        if self.mw.isMinimized() or self.mw.isHidden():
            self.tray_icon.showMessage(
                title,
                message,
                self.app_icon,  # استفاده از لوگوی اختصاصی برنامه به جای آیکون ساده اطلاعات
                duration_ms,
            )

    def _restore_window(self) -> None:
        """
        بازگرداندن برنامه به حالت عادی (از مینیمایز) و آوردن آن به روی سایر پنجره‌ها.
        این تابع هم با کلیک روی منو و هم با کلیک روی نوتفیکیشن کار می‌کند.
        """
        if self.mw is None:
            return

        if self.mw.isMinimized() or self.mw.isHidden():
            self.mw.showNormal()

        # فوکوس دادن به برنامه و آوردن آن به بالاترین لایه تصویر
        self.mw.activateWindow()
        self.mw.raise_()