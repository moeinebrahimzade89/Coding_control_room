"""
لایه رابط کاربری (Presentation Layer) - استایل‌ها و آیکون‌های پنجره اصلی (مسیر: ui/main_window/styles.py)

مسئولیت‌ها:
۱. متمرکزسازی ۱۰۰ درصدی رشته‌های QSS سطح پنجره اصلی (`MainWindow`، هدر سفارشی، Activity Bar،
   میزبان کشویی سمت چپ، دکمه بازگشت سایدبار و خط جداکننده QSplitter).
۲. ساخت شیء `QFont` معتبر و ایمن برای سراسر برنامه (`create_valid_app_font`).
۳. تولید توکن‌های رنگی تم فعال جهت تزریق به `PluginContext` افزونه‌های پایتونی (`get_plugin_theme_tokens`).
۴. بارگذاری یا رسم برداری آیکون‌های دکمه مدیریت افزونه‌ها و دکمه به‌روزرسانی برنامه در Activity Bar.
"""

from __future__ import annotations

import os
from typing import Any, Dict

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap

from data import storage
from ui.widgets import ACCENTS, THEMES, build_stylesheet, get_theme_icon, hex_to_rgb_str


# ===================================================================
# ۱. ساخت فونت معتبر و توکن‌های تم برای افزونه‌ها
# ===================================================================

def create_valid_app_font(family: str, pt_size: int) -> QFont:
    """
    ساخت شیء QFont با تضمین مقدار معتبر و مثبت برای pointSize.
    این تابع از بروز هشدار `QFont::setPointSize: Point size <= 0 (-1)` در ویجت‌های فرزند جلوگیری می‌کند.
    """
    safe_pt = max(9, int(pt_size))
    font = QFont()
    font.setFamily(family if family else "Segoe UI")
    font.setPointSize(safe_pt)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def get_plugin_theme_tokens() -> Dict[str, Any]:
    """تولید توکن‌های رنگی تم فعال جهت هماهنگی بصری ویجت‌های افزونه‌های پایتونی."""
    actual_theme, accent_color = storage.get_effective_theme_settings()
    th = THEMES.get(actual_theme, THEMES["dark"])
    ac = ACCENTS.get(accent_color, ACCENTS["red"])
    return {
        "theme_mode": actual_theme,
        "bg": th["bg"],
        "panel": th["panel"],
        "border": th["border"],
        "text": th["text"],
        "muted": th["muted"],
        "hover": th["hover"],
        "accent": ac["base"],
        "accent_hover": ac["hover"],
        "accent_pressed": ac["pressed"],
        "panel_rgb": th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40"),
        "text_rgb": th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241"),
        "accent_rgb": ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59"),
    }


# ===================================================================
# ۲. آیکون‌های برداری Activity Bar (مدیریت افزونه‌ها و به‌روزرسانی)
# ===================================================================

def get_plugins_manager_icon(project_root: str, theme_mode: str) -> QIcon:
    """
    بارگذاری آیکون پازل/ماژول مدیریت افزونه‌ها با هماهنگی کامل با تم تاریک/روشن.
    در صورت نبود فایل SVG اختصاصی در resources/icons، یک آیکون برداری تمیز پازل رسم می‌شود.
    """
    resolved_mode = storage.resolve_theme(theme_mode)
    icons_dir = os.path.join(project_root, "resources", "icons")
    for candidate in ("plugins.svg", "puzzle.svg", "extensions.svg"):
        svg_path = os.path.join(icons_dir, candidate)
        if os.path.exists(svg_path):
            return get_theme_icon(candidate, resolved_mode)

    stroke_color = QColor("#f1f1f1" if resolved_mode == "dark" else "#1f2937")
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(stroke_color)
    pen.setWidthF(1.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    # چهار بلوک ماژولار پازل (سه بلوک تراز + یک بلوک شناور با علامت «+»)
    painter.drawRoundedRect(3, 3, 7, 7, 2, 2)
    painter.drawRoundedRect(3, 14, 7, 7, 2, 2)
    painter.drawRoundedRect(14, 14, 7, 7, 2, 2)
    painter.drawRoundedRect(14, 3, 7, 7, 2, 2)
    painter.drawLine(QPointF(17.5, 5.2), QPointF(17.5, 7.8))
    painter.drawLine(QPointF(16.2, 6.5), QPointF(18.8, 6.5))

    painter.end()
    return QIcon(pixmap)


def get_update_nav_icon(project_root: str, theme_mode: str) -> QIcon:
    """
    بارگذاری آیکون به‌روزرسانی برنامه با هماهنگی کامل با تم تاریک/روشن.
    در صورت نبود فایل SVG اختصاصی در resources/icons، یک آیکون برداری واضح دو فلش چرخشی رسم می‌شود.
    """
    resolved_mode = storage.resolve_theme(theme_mode)
    icons_dir = os.path.join(project_root, "resources", "icons")
    for candidate in ("update.svg", "app_update.svg", "refresh.svg"):
        svg_path = os.path.join(icons_dir, candidate)
        if os.path.exists(svg_path):
            return get_theme_icon(candidate, resolved_mode)

    stroke_color = QColor("#f1f1f1" if resolved_mode == "dark" else "#1f2937")
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(stroke_color)
    pen.setWidthF(1.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    arc_rect = QRectF(4.5, 4.5, 15.0, 15.0)
    painter.drawArc(arc_rect, 25 * 16, 135 * 16)
    painter.drawLine(QPointF(18.8, 8.8), QPointF(19.3, 5.1))
    painter.drawLine(QPointF(18.8, 8.8), QPointF(15.2, 8.5))

    painter.drawArc(arc_rect, 205 * 16, 135 * 16)
    painter.drawLine(QPointF(5.2, 15.2), QPointF(4.7, 18.9))
    painter.drawLine(QPointF(5.2, 15.2), QPointF(8.8, 15.5))

    painter.end()
    return QIcon(pixmap)


# ===================================================================
# ۳. سازنده متمرکز استایل‌شیت (QSS) پنجره اصلی
# ===================================================================

def build_main_window_extra_stylesheet(actual_theme: str, accent_color: str) -> str:
    """تولید QSS اختصاصی قاب پنجره اصلی، نوار عنوان، Activity Bar، میزبان کشویی و QSplitter."""
    th = THEMES.get(actual_theme, THEMES["dark"])
    ac = ACCENTS.get(accent_color, ACCENTS["red"])

    return f"""
        QFrame#mainContainer {{
            background-color: {th['bg']};
            border: 1px solid {th['border']};
            border-radius: 8px;
        }}

        QFrame#customTitleBar {{
            background-color: {th['panel']};
            border-bottom: 1px solid {th['border']};
            border-top-left-radius: 8px;
            border-top-right-radius: 8px;
        }}

        QPushButton#windowControlBtn {{
            background-color: transparent;
            color: {th['muted']};
            border: none;
            border-radius: 0px;
        }}
        QPushButton#windowControlBtn:hover {{
            background-color: {th['hover']};
        }}

        QPushButton#closeBtn {{
            background-color: transparent;
            border: none;
            border-top-left-radius: 8px;
            border-bottom-left-radius: 0px;
            border-top-right-radius: 0px;
            border-bottom-right-radius: 0px;
        }}
        QPushButton#closeBtn:hover {{
            background-color: #e81123;
            border-top-left-radius: 8px;
        }}

        /* نوار عمودی سمت چپ (Activity Bar) */
        QFrame#activityBar {{
            background-color: {th['bg']};
            border: none;
            border-right: 1px solid {th['border']};
            border-bottom-left-radius: 8px;
        }}

        /* میزبان کشویی واحد سمت چپ بدون محدودیت min-width یا max-width ثابت جهت رشد پویا */
        QFrame#leftDrawerHost {{
            background-color: {th['bg']};
            border: none;
            border-right: 1px solid {th['border']};
            border-radius: 0px;
        }}

        QFrame#settingsPanel,
        QFrame#pluginsPanel,
        QFrame#updatePanel,
        QFrame#pluginHostPage {{
            background-color: transparent;
            border: none;
        }}

        QFrame#settingsPanel > QWidget {{
            background-color: transparent;
        }}

        QPushButton#settingsToggleBtn,
        QPushButton#assessmentToggleBtn,
        QPushButton#pluginsManagerBtn,
        QPushButton#updateNavBtn,
        QPushButton#pluginDockBtn {{
            background-color: transparent;
            color: {th['muted']};
            font-size: 20px;
            border: none;
            border-radius: 0px;
        }}
        QPushButton#settingsToggleBtn:hover,
        QPushButton#assessmentToggleBtn:hover,
        QPushButton#pluginsManagerBtn:hover,
        QPushButton#updateNavBtn:hover,
        QPushButton#pluginDockBtn:hover {{
            background-color: {th['hover']};
        }}
        QPushButton#settingsToggleBtn[active="true"],
        QPushButton#assessmentToggleBtn[active="true"],
        QPushButton#pluginsManagerBtn[active="true"],
        QPushButton#updateNavBtn[active="true"],
        QPushButton#pluginDockBtn[active="true"] {{
            background-color: {th['hover']};
            border-left: 3px solid {ac['base']};
        }}

        /* ========================================================
           استایل نوار رنگیِ دکمه بازگشت (در زمان بسته بودن سایدبار)
           ======================================================== */
        QPushButton#sidebarToggleBtn {{
            background-color: {ac['base']};
            border: none;
            border-radius: 0px;
        }}
        QPushButton#sidebarToggleBtn:hover {{
            background-color: {ac['hover']};
        }}

        /* ========================================================
           استایل خط جداکننده و دستگیره موس (در زمان باز بودن)
           ======================================================== */
        QSplitter#mainSplitter::handle {{
            background-color: transparent;
            border-right: 2px solid {th['border']};
            margin: 0px;
        }}
        QSplitter#mainSplitter::handle:hover {{
            background-color: {th['hover']};
            border-right: 2px solid {ac['base']};
        }}
    """


def build_main_window_full_stylesheet(
    font_family: str,
    px_size: int,
    actual_theme: str,
    accent_color: str,
) -> str:
    """ترکیب استایل پایه برنامه با استایل اختصاصی قاب پنجره اصلی."""
    base_stylesheet = build_stylesheet(font_family, px_size, actual_theme, accent_color)
    extra_stylesheet = build_main_window_extra_stylesheet(actual_theme, accent_color)
    return base_stylesheet + extra_stylesheet


__all__ = [
    "create_valid_app_font",
    "get_plugin_theme_tokens",
    "get_plugins_manager_icon",
    "get_update_nav_icon",
    "build_main_window_extra_stylesheet",
    "build_main_window_full_stylesheet",
]