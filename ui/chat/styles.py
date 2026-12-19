"""
لایه رابط کاربری (Presentation Layer) - استایل‌ها و آیکون‌های پنل گفتگو (مسیر: ui/chat/styles.py)

مسئولیت‌ها:
۱. متمرکزسازی ۱۰۰ درصدی رشته‌های QSS برای نوار بالا (`ChatHeaderBar`)، نوار ورودی (`ChatInputBar`)،
   نوار پیوست‌ها (`ChatAttachmentsBar`)، چیپ‌های پیوست، دکمه‌های حالت و منوی راست‌کلیک.
۲. تولید متغیرهای CSS پویای تم و فونت (`build_web_dynamic_theme_css`) و استایل‌های تکمیلی نمای وب.
۳. ساخت HTML شیمر اسکلتی ساب‌ایجنت مستندات (`build_skeleton_html`).
۴. بارگذاری یا رسم برداری آیکون‌های دکمه‌های سنجاق، نتایج آزمون و حافظه میان‌چتی بدون وابستگی به کلاس‌های ویجت.
"""

from __future__ import annotations

import os
from typing import Dict

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap

from data import storage
from ui.widgets import ACCENTS, THEMES, get_theme_icon, hex_to_rgb_str


# ===================================================================
# ۱. استخراج یکپارچه توکن‌های رنگی تم فعال
# ===================================================================

def get_chat_theme_tokens() -> Dict[str, str]:
    """استخراج تمام توکن‌های رنگی تم نهایی (dark/light) و رنگ مکمل فعال از دیتابیس."""
    theme_mode, accent = storage.get_effective_theme_settings()
    th = THEMES.get(theme_mode, THEMES["dark"])
    ac = ACCENTS.get(accent, ACCENTS["red"])

    panel_rgb = th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40")
    text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")
    border_rgb = th.get("border_rgb") or hex_to_rgb_str(th["border"], "51, 51, 61")
    muted_rgb = th.get("muted_rgb") or hex_to_rgb_str(th["muted"], "154, 154, 165")
    accent_rgb = ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59")

    return {
        "theme_mode": theme_mode,
        "accent_key": accent,
        "bg": th["bg"],
        "panel": th["panel"],
        "border": th["border"],
        "text": th["text"],
        "muted": th["muted"],
        "hover": th["hover"],
        "accent": ac["base"],
        "accent_hover": ac["hover"],
        "panel_rgb": panel_rgb,
        "text_rgb": text_rgb,
        "border_rgb": border_rgb,
        "muted_rgb": muted_rgb,
        "accent_rgb": accent_rgb,
        "glass_bg": th.get("glass_bg", f"rgba({panel_rgb}, 0.72)"),
        "glass_border": th.get("glass_border", f"rgba({text_rgb}, 0.08)"),
        "glass_highlight": th.get("glass_highlight", "rgba(255, 255, 255, 0.05)"),
        "card_shadow": th.get("card_shadow", "0 10px 30px -10px rgba(0, 0, 0, 0.35)"),
        "accent_glow": ac.get("glow", f"rgba({accent_rgb}, 0.16)"),
        "accent_soft": ac.get("soft", f"rgba({accent_rgb}, 0.12)"),
        "chart_grid": th.get("chart_grid", f"rgba({text_rgb}, 0.08)"),
        "radar_alt_fill": th.get("radar_alt_fill", f"rgba({muted_rgb}, 0.18)"),
        "radar_alt_border": th.get("radar_alt_border", f"rgba({muted_rgb}, 0.65)"),
        "status_success": th.get("status_success", "#10b981"),
        "status_warning": th.get("status_warning", "#f59e0b"),
    }


# ===================================================================
# ۲. سازنده‌های QSS برای ویجت‌های بومی پنل گفتگو
# ===================================================================

def build_combo_stylesheet() -> str:
    """تولید QSS استاندارد برای کومبوباکس‌های انتخاب زبان و مدل در نوار بالا."""
    t = get_chat_theme_tokens()
    return f"""
        QComboBox {{
            background-color: {t['panel']};
            color: {t['text']};
            border: 1px solid {t['border']};
            border-radius: 8px;
            padding: 4px 24px 4px 6px;
            text-align: left;
        }}
        QComboBox::drop-down {{
            subcontrol-origin: padding;
            subcontrol-position: top right;
            width: 24px;
            border: none;
            background-color: transparent;
        }}
        QComboBox QAbstractItemView {{
            background-color: {t['panel']};
            color: {t['text']};
            border: 1px solid {t['border']};
            border-radius: 4px;
            selection-background-color: {t['accent']};
            outline: none;
        }}
        QComboBox QAbstractItemView::item {{
            min-height: 24px;
            padding: 6px 10px;
            background-color: {t['panel']};
            color: {t['text']};
        }}
        QComboBox QAbstractItemView::item:selected {{
            background-color: {t['accent']};
            color: white;
        }}
        QComboBox QAbstractItemView::item:hover {{
            background-color: {t['hover']};
            color: {t['text']};
        }}
        QComboBox:focus {{
            border: 1px solid {t['accent']};
        }}
    """


def build_attachment_chip_stylesheet() -> str:
    """تولید QSS چیپ کپسولی شیشه‌ای برای هر پیوست در نوار پیش‌نمایش بالای ورودی."""
    t = get_chat_theme_tokens()
    return f"""
        QFrame#attachmentChip {{
            background-color: rgba({t['panel_rgb']}, 0.85);
            border: 1px solid rgba({t['text_rgb']}, 0.14);
            border-radius: 20px;
        }}
        QFrame#attachmentChip:hover {{
            border: 1px solid {t['accent']};
        }}
        QLabel#attachmentChipName {{
            color: {t['text']};
        }}
        QLabel#attachmentChipMeta {{
            color: {t['muted']};
        }}
        QPushButton#attachmentChipRemoveBtn {{
            background-color: rgba({t['text_rgb']}, 0.08);
            color: {t['muted']};
            border: none;
            border-radius: 10px;
            font-size: 13px;
            font-weight: bold;
            padding: 0px;
        }}
        QPushButton#attachmentChipRemoveBtn:hover {{
            background-color: #ef4444;
            color: #ffffff;
        }}
    """


def build_attach_btn_stylesheet() -> str:
    """تولید QSS دکمه سنجاق پیوست فایل."""
    t = get_chat_theme_tokens()
    return f"""
        QPushButton#attachBtn {{
            background-color: rgba({t['text_rgb']}, 0.06);
            border: 1px solid rgba({t['text_rgb']}, 0.14);
            border-radius: 8px;
            padding: 4px;
        }}
        QPushButton#attachBtn:hover {{
            background-color: rgba({t['text_rgb']}, 0.12);
            border: 1px solid {t['accent']};
        }}
        QPushButton#attachBtn:pressed {{
            background-color: {t['accent']};
        }}
    """


def build_skill_profile_btn_stylesheet(is_on: bool) -> str:
    """تولید QSS دکمه دوحالته کنترل ارسال نتایج آزمون تعیین سطح به مدل."""
    t = get_chat_theme_tokens()
    if is_on:
        return f"""
            QPushButton#skillProfileBtn {{
                background-color: rgba({t['accent_rgb']}, 0.20);
                border: 1.5px solid {t['accent']};
                border-radius: 8px;
                padding: 4px;
            }}
            QPushButton#skillProfileBtn:hover {{
                background-color: rgba({t['accent_rgb']}, 0.30);
                border: 1.5px solid {t['accent_hover']};
            }}
            QPushButton#skillProfileBtn:pressed {{
                background-color: {t['accent']};
            }}
        """
    return f"""
        QPushButton#skillProfileBtn {{
            background-color: rgba({t['text_rgb']}, 0.06);
            border: 1px solid rgba({t['text_rgb']}, 0.14);
            border-radius: 8px;
            padding: 4px;
        }}
        QPushButton#skillProfileBtn:hover {{
            background-color: rgba({t['text_rgb']}, 0.12);
            border: 1px solid {t['accent']};
        }}
        QPushButton#skillProfileBtn:pressed {{
            background-color: rgba({t['accent_rgb']}, 0.22);
        }}
    """


def build_memory_toggle_btn_stylesheet(is_available: bool, is_on: bool) -> str:
    """تولید QSS دکمه دوحالته کنترل اختصاصی حافظه بلندمدت میان‌چتی."""
    t = get_chat_theme_tokens()
    emerald_base = "#10b981"
    emerald_hover = "#34d399"
    emerald_rgb = "16, 185, 129"

    if not is_available:
        return f"""
            QPushButton#memoryToggleBtn {{
                background-color: rgba({t['text_rgb']}, 0.03);
                border: 1px solid rgba({t['text_rgb']}, 0.08);
                border-radius: 8px;
                padding: 4px;
            }}
        """
    if is_on:
        return f"""
            QPushButton#memoryToggleBtn {{
                background-color: rgba({emerald_rgb}, 0.20);
                border: 1.5px solid {emerald_base};
                border-radius: 8px;
                padding: 4px;
            }}
            QPushButton#memoryToggleBtn:hover {{
                background-color: rgba({emerald_rgb}, 0.30);
                border: 1.5px solid {emerald_hover};
            }}
            QPushButton#memoryToggleBtn:pressed {{
                background-color: {emerald_base};
            }}
        """
    return f"""
        QPushButton#memoryToggleBtn {{
            background-color: rgba({t['text_rgb']}, 0.06);
            border: 1px solid rgba({t['text_rgb']}, 0.14);
            border-radius: 8px;
            padding: 4px;
        }}
        QPushButton#memoryToggleBtn:hover {{
            background-color: rgba({t['text_rgb']}, 0.12);
            border: 1px solid {emerald_base};
        }}
        QPushButton#memoryToggleBtn:pressed {{
            background-color: rgba({emerald_rgb}, 0.22);
        }}
    """


def build_context_menu_stylesheet() -> str:
    """تولید QSS منوی راست‌کلیک موتور وب هماهنگ با تم و رنگ تاکیدی فعال."""
    t = get_chat_theme_tokens()
    return f"""
        QMenu {{
            background-color: {t['panel']};
            color: {t['text']};
            border: 1px solid {t['border']};
            border-radius: 8px;
            padding: 6px 0px;
        }}
        QMenu::item {{
            padding: 8px 35px 8px 35px;
            border-radius: 4px;
            margin: 2px 8px;
        }}
        QMenu::item:selected {{
            background-color: {t['accent']};
            color: white;
        }}
        QMenu::icon {{
            padding: 0px 10px;
        }}
        QMenu::separator {{
            height: 1px;
            background-color: {t['border']};
            margin: 4px 15px;
        }}
    """


# ===================================================================
# ۳. استایل‌های CSS نمای وب و اسکلت لودینگ ساب‌ایجنت مستندات
# ===================================================================

def build_web_dynamic_theme_css() -> str:
    """تولید بلوک `:root` پویای CSS برای تزریق به تگ `<style id="dynamic-font">` در نمای وب."""
    ff, slider_val = storage.get_chat_font()
    size_map = {1: 13, 2: 15, 3: 17, 4: 20, 5: 24}
    fs = size_map.get(slider_val, 17)
    t = get_chat_theme_tokens()

    return f"""
        :root {{
            --chat-font: "{ff}";
            --chat-size: {fs}px;
            --bg-color: transparent;
            --text-color: {t['text']};
            --panel-color: {t['panel']};
            --border-color: {t['border']};
            --muted-color: {t['muted']};
            --accent-color: {t['accent']};
            --panel-rgb: {t['panel_rgb']};
            --text-rgb: {t['text_rgb']};
            --border-rgb: {t['border_rgb']};
            --muted-rgb: {t['muted_rgb']};
            --accent-rgb: {t['accent_rgb']};
            --glass-bg: {t['glass_bg']};
            --glass-border: {t['glass_border']};
            --glass-highlight: {t['glass_highlight']};
            --card-shadow: {t['card_shadow']};
            --accent-glow: {t['accent_glow']};
            --accent-soft: {t['accent_soft']};
            --chart-grid: {t['chart_grid']};
            --radar-alt-fill: {t['radar_alt_fill']};
            --radar-alt-border: {t['radar_alt_border']};
            --status-success: {t['status_success']};
            --status-warning: {t['status_warning']};
        }}
    """


WEB_EXTRA_STYLES_CSS: str = """
        .actions {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
        }
        .actions a {
            outline: none !important;
            -webkit-user-drag: none;
            user-select: none;
        }
        .actions a:focus {
            outline: none !important;
        }
        .var-btn {
            display: flex;
            align-items: center;
            justify-content: center;
            width: 26px;
            height: 26px;
            border-radius: 6px;
            background-color: transparent;
            border: 1px solid var(--border-color);
            color: var(--text-color);
            font-size: 11px;
            transition: all 0.2s ease;
            text-decoration: none !important;
            padding: 0 !important;
            margin: 0 !important;
        }
        .var-btn:hover {
            background-color: var(--accent-color) !important;
            color: #ffffff !important;
            border-color: var(--accent-color) !important;
        }
        .var-text {
            font-size: 12px;
            color: var(--muted-color);
            font-weight: 600;
            user-select: none;
            min-width: 35px;
            text-align: center;
        }
        /* استایل کارت‌های فایل پیوست در بالای حباب پیام کاربر */
        .msg-attachments-row {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 8px;
            max-width: 85%;
        }
        .msg-attachment-badge {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 6px 12px;
            border-radius: 12px;
            background: rgba(var(--panel-rgb), 0.78);
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            border: 1px solid var(--glass-border);
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.14);
        }
        .msg-attachment-thumb {
            width: 32px;
            height: 32px;
            border-radius: 6px;
            object-fit: cover;
            border: 1px solid rgba(255, 255, 255, 0.18);
        }
        .msg-attachment-icon {
            font-size: 18px;
            line-height: 1;
        }
        .msg-attachment-info {
            display: flex;
            flex-direction: column;
            gap: 2px;
        }
        .msg-attachment-name {
            font-size: 12px;
            font-weight: 700;
            color: var(--text-color);
            direction: ltr;
            text-align: left;
        }
        .msg-attachment-meta {
            font-size: 10.5px;
            color: var(--muted-color);
            direction: ltr;
            text-align: left;
        }
"""


def build_skeleton_html(msg_idx: int) -> str:
    """تولید HTML لودینگ اسکلتی ساب‌ایجنت مستندات متناسب با تم تاریک یا روشن."""
    actual_theme, _ = storage.get_effective_theme_settings()
    is_dark = (actual_theme == "dark")

    base_color = "#2d2d30" if is_dark else "#e6e6e6"
    high_color = "#3e3e42" if is_dark else "#f5f5f5"
    line_color = "rgba(255, 255, 255, 0.04)" if is_dark else "rgba(0, 0, 0, 0.08)"

    return f"""
        <div id="subagent-loading-{msg_idx}" style="
            width: 100%;
            height: 120px;
            border-radius: 8px;
            margin-top: 15px;
            background: linear-gradient(90deg, {base_color} 25%, {high_color} 50%, {base_color} 75%);
            background-size: 200% 100%;
            animation: skeletonShimmer 1.5s infinite linear;
            position: relative;
            overflow: hidden;
        ">
            <style>
                @keyframes skeletonShimmer {{
                    0% {{ background-position: 200% 0; }}
                    100% {{ background-position: -200% 0; }}
                }}
            </style>
            <div style="position:absolute; top:20px; right:20px; width:40%; height:15px; border-radius:4px; background:{line_color};"></div>
            <div style="position:absolute; top:50px; right:20px; width:80%; height:12px; border-radius:4px; background:{line_color};"></div>
            <div style="position:absolute; top:75px; right:20px; width:65%; height:12px; border-radius:4px; background:{line_color};"></div>
        </div>
    """


# ===================================================================
# ۴. توابع ساخت و رنگ‌آمیزی آیکون‌های دکمه‌های نوار ورودی
# ===================================================================

def get_attach_button_icon(project_root: str, theme_mode: str) -> QIcon:
    """بارگذاری آیکون سنجاق (`attach.svg`) یا رسم برداری پشتیبان آن با رنگ متناسب با تم."""
    icons_dir = os.path.join(project_root, "resources", "icons")
    svg_path = os.path.join(icons_dir, "attach.svg")
    if os.path.exists(svg_path):
        return get_theme_icon("attach.svg", theme_mode)

    icon_color = QColor("#f1f1f1" if theme_mode == "dark" else "#1f2937")
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = painter.pen()
    pen.setColor(icon_color)
    pen.setWidthF(2.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawArc(7, 4, 10, 10, 0 * 16, 180 * 16)
    painter.drawLine(7, 9, 7, 17)
    painter.drawArc(7, 13, 8, 8, 180 * 16, 180 * 16)
    painter.drawLine(15, 17, 15, 9)
    painter.drawArc(9, 7, 6, 6, 0 * 16, 180 * 16)
    painter.drawLine(9, 10, 9, 16)
    painter.end()
    return QIcon(pixmap)


def get_skill_profile_icon(project_root: str, theme_mode: str, is_checked: bool, accent_hex: str) -> QIcon:
    """بارگذاری آیکون کلاه فارغ‌التحصیلی (`assessment.svg`) با رنگ‌آمیزی پویا در حالت روشن/خاموش."""
    icons_dir = os.path.join(project_root, "resources", "icons")
    svg_path = os.path.join(icons_dir, "assessment.svg")
    target_color = accent_hex if is_checked else ("#f1f1f1" if theme_mode == "dark" else "#1f2937")

    if os.path.exists(svg_path):
        pixmap = QIcon(svg_path).pixmap(24, 24)
        if not pixmap.isNull():
            painter = QPainter(pixmap)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            painter.fillRect(pixmap.rect(), QColor(target_color))
            painter.end()
            return QIcon(pixmap)

    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = painter.pen()
    pen.setColor(QColor(target_color))
    pen.setWidthF(2.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawLine(2, 10, 12, 5)
    painter.drawLine(12, 5, 22, 10)
    painter.drawLine(22, 10, 12, 15)
    painter.drawLine(12, 15, 2, 10)
    painter.drawLine(22, 10, 22, 16)
    painter.drawArc(6, 12, 12, 7, 180 * 16, 180 * 16)
    painter.end()
    return QIcon(pixmap)


def get_memory_toggle_icon(
    project_root: str,
    theme_mode: str,
    is_checked: bool,
    is_available: bool,
    active_hex: str = "#10b981",
) -> QIcon:
    """بارگذاری آیکون مغز/حافظه (`memory.svg`/`brain.svg`) یا رسم برداری تمیز آن در حافظه."""
    icons_dir = os.path.join(project_root, "resources", "icons")

    if not is_available:
        target_color = QColor("#6b7280" if theme_mode == "dark" else "#9ca3af")
        target_color.setAlpha(155)
    elif is_checked:
        target_color = QColor(active_hex)
    else:
        target_color = QColor("#f1f1f1" if theme_mode == "dark" else "#1f2937")

    for candidate in ("memory.svg", "brain.svg"):
        svg_path = os.path.join(icons_dir, candidate)
        if os.path.exists(svg_path):
            pixmap = QIcon(svg_path).pixmap(24, 24)
            if not pixmap.isNull():
                painter = QPainter(pixmap)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                painter.fillRect(pixmap.rect(), target_color)
                painter.end()
                return QIcon(pixmap)

    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = painter.pen()
    pen.setColor(target_color)
    pen.setWidthF(1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)

    painter.drawLine(12, 5, 12, 19)

    left_path = QPainterPath()
    left_path.moveTo(12.0, 6.0)
    left_path.cubicTo(10.5, 4.0, 6.8, 4.4, 6.6, 7.6)
    left_path.cubicTo(4.0, 8.2, 3.8, 12.2, 5.8, 13.5)
    left_path.cubicTo(4.6, 15.8, 6.4, 19.2, 9.6, 18.8)
    left_path.cubicTo(10.7, 19.6, 11.7, 19.4, 12.0, 18.6)
    painter.drawPath(left_path)

    right_path = QPainterPath()
    right_path.moveTo(12.0, 6.0)
    right_path.cubicTo(13.5, 4.0, 17.2, 4.4, 17.4, 7.6)
    right_path.cubicTo(20.0, 8.2, 20.2, 12.2, 18.2, 13.5)
    right_path.cubicTo(19.4, 15.8, 17.6, 19.2, 14.4, 18.8)
    right_path.cubicTo(13.3, 19.6, 12.3, 19.4, 12.0, 18.6)
    painter.drawPath(right_path)

    painter.drawArc(7, 8, 4, 4, 30 * 16, 160 * 16)
    painter.drawArc(13, 8, 4, 4, -10 * 16, 160 * 16)
    painter.drawArc(7, 13, 4, 3, 190 * 16, 140 * 16)
    painter.drawArc(13, 13, 4, 3, 210 * 16, 140 * 16)

    painter.end()
    return QIcon(pixmap)


__all__ = [
    "WEB_EXTRA_STYLES_CSS",
    "get_chat_theme_tokens",
    "build_combo_stylesheet",
    "build_attachment_chip_stylesheet",
    "build_attach_btn_stylesheet",
    "build_skill_profile_btn_stylesheet",
    "build_memory_toggle_btn_stylesheet",
    "build_context_menu_stylesheet",
    "build_web_dynamic_theme_css",
    "build_skeleton_html",
    "get_attach_button_icon",
    "get_skill_profile_icon",
    "get_memory_toggle_icon",
]