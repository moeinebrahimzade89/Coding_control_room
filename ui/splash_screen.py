"""
کامپوننت صفحه بارگذاری (Splash Screen)
مسیر: ui/splash_screen.py
---------------------------------------------------
این فایل یک پنجره‌ی بسیار سبک و سریع می‌سازد که بلافاصله پس از اجرای برنامه
نمایش داده می‌شود تا زمان لود شدن کامل رابط کاربری را پوشش دهد.
این صفحه کاملاً مستقل است تا هیچ تاخیری در پردازش نداشته باشد.
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QLabel, QVBoxLayout, QWidget

from data import storage

# یافتن مسیر ریشه پروژه و فایل لوگو سازگار با حالت سورس و بسته PyInstaller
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


class SplashScreen(QWidget):
    def __init__(self) -> None:
        super().__init__()

        # تنظیمات پنجره: بدون حاشیه، همیشه روی صفحه، و با رفتار اختصاصی اسپلش اسکرین
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.SplashScreen
        )

        # پس‌زمینه شفاف کل پنجره (برای ایجاد گوشه‌های گرد و سایه لایه داخلی)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # اندازه ثابت پنجره بارگذاری
        self.setFixedSize(300, 300)

        self._build_ui()

    def _build_ui(self) -> None:
        # ۱. محاسبه سریع تم برای انتخاب رنگ پس‌زمینه
        bg_color = self._get_fast_theme_color()

        # لایه اصلی
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)

        # ۲. فریم نگهدارنده مرکزی (برای اعمال استایل، رنگ و گوشه‌های گرد)
        self.container = QWidget(self)
        self.container.setStyleSheet(f"""
            QWidget {{
                background-color: {bg_color};
                border-radius: 20px;
            }}
        """)

        # ۳. افزودن سایه نرم (Drop Shadow) برای مدرن شدن ظاهر صفحه
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(25)
        shadow.setColor(QColor(0, 0, 0, 120))
        shadow.setOffset(0, 8)
        self.container.setGraphicsEffect(shadow)

        container_layout = QVBoxLayout(self.container)
        container_layout.setContentsMargins(20, 20, 20, 20)

        # ۴. برچسب (Label) مربوط به لوگو
        self.logo_label = QLabel()
        self.logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo_label.setStyleSheet("background: transparent;")

        # ۵. بارگذاری و تنظیم سایز لوگو با بالاترین کیفیت
        if os.path.exists(LOGO_PATH):
            pixmap = QPixmap(LOGO_PATH)
            if not pixmap.isNull():
                # تغییر سایز نرم و باکیفیت لوگو (Anti-aliasing)
                scaled_pixmap = pixmap.scaled(
                    160,
                    160,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.logo_label.setPixmap(scaled_pixmap)
        else:
            # اگر به هر دلیلی فایل لوگو پاک شده بود، برنامه کرش نمی‌کند
            self.logo_label.setText("LOGO")
            text_color = "white" if bg_color == "#1e1e1e" else "#111111"
            self.logo_label.setStyleSheet(
                f"color: {text_color}; font-size: 28px; font-weight: bold; background: transparent;"
            )

        container_layout.addWidget(self.logo_label)
        main_layout.addWidget(self.container)

    def _get_fast_theme_color(self) -> str:
        """
        محاسبه فوق‌سریع رنگ پس‌زمینه بر اساس تنظیمات ذخیره شده از طریق تابع متمرکز storage.
        این کار بدون درگیر کردن و لود کردن ماژول‌های سنگین و CSSها انجام می‌شود
        تا اسپلش اسکرین در میلی‌ثانیه اول باز شود.
        """
        try:
            effective_theme, _ = storage.get_effective_theme_settings()
            if effective_theme == "light":
                return "#f5f5f5"
        except Exception:
            pass

        # پیش‌فرض همیشه تم تاریک است
        return "#1e1e1e"