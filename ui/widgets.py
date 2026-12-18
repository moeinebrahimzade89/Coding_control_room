"""
لایه‌ی نمایش (Presentation Layer) - معماری لایه‌بندی شده (مسیر: ui/widgets.py)

شامل رنگ‌بندی تم پویا، توکن‌های RGB، شیشه‌ای (Glassmorphism) و تحلیلی (نمودارها و ماتریس‌ها)
برای کامپوننت‌های تعاملی، ویجت‌های سفارشی سایدبار (آیتم چت + نماینده‌ی رنگ)،
ویجت چیپ شیشه‌ای فایل‌های پیوست (AttachmentChipWidget)،
توابع کمکی برای تولید آیکون‌های پویا و راست‌چین‌سازی متن، 
و شیت استایل (QSS) کل برنامه.
هیچ منطق کسب‌وکاری (business logic) اینجا نیست — فقط ظاهر.
"""

import os
from PySide6.QtCore import Qt, Signal, QByteArray
from PySide6.QtGui import QTextOption, QPainter, QColor, QPainterPath, QPixmap, QImage, QIcon
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QMenu, QFrame,
    QStyledItemDelegate, QSizePolicy
)

from data import storage
from utils.file_processor import shorten_filename

# ===================================================================
# تنظیمات مسیردهی برای دسترسی به آیکون‌ها
# ===================================================================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)

RIGHT = Qt.AlignRight | Qt.AlignAbsolute


def hex_to_rgb_str(hex_color: str, fallback: str = "229, 56, 59") -> str:
    """تبدیل کد رنگ HEX به رشته تفکیک‌شده RGB (مانند '33, 33, 40') جهت استفاده در rgba()."""
    color = QColor(hex_color)
    if color.isValid():
        return f"{color.red()}, {color.green()}, {color.blue()}"
    return fallback


# ===================================================================
# ۱. پالت‌های رنگی پویا (تم‌ها و رنگ‌های مکمل همراه با توکن‌های شیشه‌ای و تحلیلی)
# ===================================================================

THEMES = {
    "dark": {
        "bg": "#17171c",
        "panel": "#212128",
        "border": "#33333d",
        "text": "#f1f1f1",
        "muted": "#9a9aa5",
        "hover": "#2a2a35",
        "input_bg": "transparent",
        # توکن‌های مکمل برای کامپوننت‌های تعاملی و سطوح شیشه‌ای (Glassmorphism)
        "panel_rgb": "33, 33, 40",
        "text_rgb": "241, 241, 241",
        "border_rgb": "51, 51, 61",
        "muted_rgb": "154, 154, 165",
        "glass_bg": "rgba(33, 33, 40, 0.72)",
        "glass_border": "rgba(255, 255, 255, 0.08)",
        "glass_highlight": "rgba(255, 255, 255, 0.05)",
        "card_shadow": "0 10px 30px -10px rgba(0, 0, 0, 0.45), 0 4px 12px -2px rgba(0, 0, 0, 0.28)",
        # توکن‌های رنگی کمکی برای ۵ کامپوننت تحلیلی (نمودارهای بنچمارک/رادار، ماتریس و کارنامه کد)
        "chart_grid": "rgba(241, 241, 241, 0.07)",
        "radar_alt_fill": "rgba(154, 154, 165, 0.18)",
        "radar_alt_border": "rgba(154, 154, 165, 0.72)",
        "status_success": "#10b981",
        "status_warning": "#f59e0b",
        "status_danger": "#ef4444"
    },
    "light": {
        "bg": "#f3f4f6",       
        "panel": "#ffffff",    
        "border": "#e5e7eb",   
        "text": "#1f2937",     
        "muted": "#6b7280",    
        "hover": "#e5e7eb",    
        "input_bg": "transparent",
        # توکن‌های مکمل برای کامپوننت‌های تعاملی و سطوح شیشه‌ای در تم روشن
        "panel_rgb": "255, 255, 255",
        "text_rgb": "31, 41, 55",
        "border_rgb": "229, 231, 235",
        "muted_rgb": "107, 114, 128",
        "glass_bg": "rgba(255, 255, 255, 0.85)",
        "glass_border": "rgba(31, 41, 55, 0.10)",
        "glass_highlight": "rgba(255, 255, 255, 0.70)",
        "card_shadow": "0 10px 25px -8px rgba(15, 23, 42, 0.08), 0 4px 10px -2px rgba(15, 23, 42, 0.04)",
        # توکن‌های رنگی کمکی برای ۵ کامپوننت تحلیلی در تم روشن
        "chart_grid": "rgba(31, 41, 55, 0.09)",
        "radar_alt_fill": "rgba(107, 114, 128, 0.16)",
        "radar_alt_border": "rgba(107, 114, 128, 0.68)",
        "status_success": "#059669",
        "status_warning": "#d97706",
        "status_danger": "#dc2626"
    }
}

# رنگ‌های مکمل (همراه با مقادیر تفکیک‌شده RGB، هاله‌های نوری و پوشش نیمه‌شفاف نمودار رادار)
ACCENTS = {
    "red":    {"base": "#e5383b", "hover": "#ff4d4f", "pressed": "#b3252a", "rgb": "229, 56, 59",  "glow": "rgba(229, 56, 59, 0.16)",  "soft": "rgba(229, 56, 59, 0.12)",  "radar_fill": "rgba(229, 56, 59, 0.24)"},
    "blue":   {"base": "#3b82f6", "hover": "#60a5fa", "pressed": "#2563eb", "rgb": "59, 130, 246", "glow": "rgba(59, 130, 246, 0.16)", "soft": "rgba(59, 130, 246, 0.12)", "radar_fill": "rgba(59, 130, 246, 0.24)"},
    "green":  {"base": "#10b981", "hover": "#34d399", "pressed": "#059669", "rgb": "16, 185, 129", "glow": "rgba(16, 185, 129, 0.16)", "soft": "rgba(16, 185, 129, 0.12)", "radar_fill": "rgba(16, 185, 129, 0.24)"},
    "orange": {"base": "#f97316", "hover": "#fb923c", "pressed": "#ea580c", "rgb": "249, 115, 22", "glow": "rgba(249, 115, 22, 0.16)", "soft": "rgba(249, 115, 22, 0.12)", "radar_fill": "rgba(249, 115, 22, 0.24)"},
    "yellow": {"base": "#eab308", "hover": "#facc15", "pressed": "#ca8a04", "rgb": "234, 179, 8",  "glow": "rgba(234, 179, 8, 0.16)",  "soft": "rgba(234, 179, 8, 0.12)",  "radar_fill": "rgba(234, 179, 8, 0.24)"},
    "purple": {"base": "#a855f7", "hover": "#c084fc", "pressed": "#9333ea", "rgb": "168, 85, 247", "glow": "rgba(168, 85, 247, 0.16)", "soft": "rgba(168, 85, 247, 0.12)", "radar_fill": "rgba(168, 85, 247, 0.24)"},
    "pink":   {"base": "#ec4899", "hover": "#f472b6", "pressed": "#db2777", "rgb": "236, 72, 153", "glow": "rgba(236, 72, 153, 0.16)", "soft": "rgba(236, 72, 153, 0.12)", "radar_fill": "rgba(236, 72, 153, 0.24)"},
    "black":  {"base": "#3f3f46", "hover": "#52525b", "pressed": "#27272a", "rgb": "63, 63, 70",   "glow": "rgba(63, 63, 70, 0.16)",   "soft": "rgba(63, 63, 70, 0.12)",   "radar_fill": "rgba(63, 63, 70, 0.24)"},
    "brown":  {"base": "#92400e", "hover": "#b45309", "pressed": "#78350f", "rgb": "146, 64, 14",  "glow": "rgba(146, 64, 14, 0.16)",  "soft": "rgba(146, 64, 14, 0.12)",  "radar_fill": "rgba(146, 64, 14, 0.24)"},
    "navy":   {"base": "#1e3a8a", "hover": "#2563eb", "pressed": "#1e40af", "rgb": "30, 58, 138",  "glow": "rgba(30, 58, 138, 0.16)",  "soft": "rgba(30, 58, 138, 0.12)",  "radar_fill": "rgba(30, 58, 138, 0.24)"}
}

# ---------- دسته‌بندی‌های رنگی موضوعات پروژه‌ها ----------
PROJECT_COLORS = {
    "بازی‌سازی": "#e5383b",
    "طراحی سایت": "#ffc300",
    "اپلیکیشن موبایل": "#fd8c04",
    "هوش مصنوعی و یادگیری ماشین": "#023e8a",
    "برنامه‌نویسی و نرم‌افزار": "#00b4d8",
    "طراحی گرافیک و UI/UX": "#9d4edd",
    "تولید محتوا و ویدئو": "#ffb5a7",
    "داده و علم داده": "#a7c957",
    "امنیت سایبری و شبکه": "#386641",
    "سخت‌افزار و IoT": "#8b4513",
    "نامشخص / عمومی": "#808080"
}


# ===================================================================
# ۲. توابع تولید آیکون و ابزارهای کمکی
# ===================================================================

def add_custom_accent(color_name: str, base_hex: str):
    """
    یک رنگ سفارشی را به پالت رنگ‌های مکمل (ACCENTS) اضافه می‌کند.
    حالت‌های Hover، Pressed و همچنین مقادیر تفکیک‌شده RGB، Glow و Radar Fill به صورت خودکار محاسبه می‌شوند.
    """
    color = QColor(base_hex)
    if color.isValid():
        # تولید خودکار رنگ‌های روشن‌تر و تیره‌تر (115 یعنی ۱۵ درصد تغییر)
        hover_color = color.lighter(115).name()
        pressed_color = color.darker(115).name()
        rgb_str = f"{color.red()}, {color.green()}, {color.blue()}"
        
        ACCENTS[color_name] = {
            "base": base_hex,
            "hover": hover_color,
            "pressed": pressed_color,
            "rgb": rgb_str,
            "glow": f"rgba({rgb_str}, 0.16)",
            "soft": f"rgba({rgb_str}, 0.12)",
            "radar_fill": f"rgba({rgb_str}, 0.24)"
        }


def create_color_icon(color_hex: str) -> QIcon:
    """یک دایره رنگی کوچک به عنوان آیکون برای منو می‌سازد"""
    pixmap = QPixmap(18, 18)
    pixmap.fill(Qt.transparent)  # پس‌زمینه شفاف برای گرد شدن لبه‌ها
    
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)  # فعال‌سازی Anti-Aliasing برای کیفیت بالا
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color_hex))
    
    # رسم دایره در مرکز (مختصات 2 و 2، با عرض و ارتفاع 14)
    painter.drawEllipse(2, 2, 14, 14)
    painter.end()
    
    return QIcon(pixmap)


def get_theme_icon(icon_filename: str, theme_mode: str) -> QIcon:
    """
    آیکون SVG را لود کرده و بر اساس تم (تاریک/روشن) آن را رنگ‌آمیزی می‌کند.
    در تم تاریک، رنگ آیکون روشن و در تم روشن، رنگ آیکون تیره می‌شود.
    """
    icons_dir = os.path.join(PROJECT_ROOT, "resources", "icons")
    path = os.path.join(icons_dir, icon_filename)
    
    # تعیین رنگ متناسب با تم
    icon_color = "#f1f1f1" if theme_mode == "dark" else "#1f2937"
    
    # ایجاد یک Pixmap با سایز پایه و کیفیت بالا
    pixmap = QIcon(path).pixmap(24, 24)
    
    # رنگ‌آمیزی پیکسل‌های غیرشفافِ آیکون
    painter = QPainter(pixmap)
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(icon_color))
    painter.end()
    
    return QIcon(pixmap)


def force_rtl(text_widget):
    """جهت و چینش متن یک ویجت متنی را کاملاً راست‌به‌چپ می‌کند."""
    option = text_widget.document().defaultTextOption()
    option.setAlignment(RIGHT)
    option.setTextDirection(Qt.RightToLeft)
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    text_widget.document().setDefaultTextOption(option)
    text_widget.setLayoutDirection(Qt.RightToLeft)
    text_widget.setAlignment(RIGHT)


# ===================================================================
# ۳. ویجت‌های سفارشی رابط کاربری (سایدبار و نوار پیوست فایل‌ها)
# ===================================================================

class AttachmentChipWidget(QFrame):
    """
    ویجت چیپ کپسولی شیشه‌ای (Glassmorphic Chip) برای نمایش هر فایل پیوست
    در نوار پیش‌نمایش بالای کادر تایپ (Input Attachment Bar).
    شامل:
    - بندانگشتی (Thumbnail) مربعی با گوشه‌های گرد برای تصاویر یا بج رنگی اختصاصی بر اساس پسوند فایل.
    - نام کوتاه‌شده فایل (با جهت چپ‌به‌راست) و حجم/تعداد صفحات.
    - دکمه حذف دایره‌ای (×) با انیمیشن و تغییر رنگ در هاور.
    """
    remove_requested = Signal(str)

    def __init__(self, attachment, parent=None):
        super().__init__(parent)
        self.attachment_id = getattr(attachment, "id", "")
        self.setObjectName("attachmentChip")
        self.setLayoutDirection(Qt.RightToLeft)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.setFixedHeight(40)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 8, 4)
        layout.setSpacing(8)

        # ۱. آیکون نوع فایل یا بندانگشتی (Thumbnail) برای تصاویر
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(28, 28)
        self.icon_lbl.setAlignment(Qt.AlignCenter)

        category = getattr(attachment, "category", "code")
        thumb_url = getattr(attachment, "thumbnail_data_url", "") or getattr(attachment, "data_url", "")

        if category == "image" and thumb_url:
            pixmap = self._rounded_pixmap_from_data_url(thumb_url, 28, radius=6)
            if not pixmap.isNull():
                self.icon_lbl.setPixmap(pixmap)
                self.icon_lbl.setStyleSheet("background: transparent; border: none;")
            else:
                self.icon_lbl.setText("🖼️")
        else:
            ext_badge, badge_color = self._get_extension_badge(attachment)
            self.icon_lbl.setText(ext_badge)
            self.icon_lbl.setStyleSheet(
                f"background-color: {badge_color}22; color: {badge_color}; "
                f"border: 1px solid {badge_color}55; border-radius: 7px; "
                f"font-family: Consolas, 'Courier New', monospace; font-size: 10px; font-weight: bold;"
            )

        # ۲. ستون نام فایل و متادیتا (حجم و تعداد صفحات)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        raw_name = getattr(attachment, "name", "file")
        size_label = getattr(attachment, "size_label", "")
        page_count = getattr(attachment, "page_count", 0)

        self.name_lbl = QLabel(shorten_filename(raw_name, 20))
        self.name_lbl.setObjectName("attachmentChipName")
        self.name_lbl.setLayoutDirection(Qt.LeftToRight)
        self.name_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.name_lbl.setToolTip(f"{raw_name} ({size_label})")

        meta_str = f"{page_count} صفحه • {size_label}" if (category == "pdf" and page_count > 0) else size_label
        self.size_lbl = QLabel(meta_str)
        self.size_lbl.setObjectName("attachmentChipMeta")
        self.size_lbl.setLayoutDirection(Qt.LeftToRight)
        self.size_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        text_col.addWidget(self.name_lbl)
        text_col.addWidget(self.size_lbl)

        # ۳. دکمه حذف دایره‌ای (×)
        self.remove_btn = QPushButton("×")
        self.remove_btn.setObjectName("attachmentChipRemoveBtn")
        self.remove_btn.setFixedSize(20, 20)
        self.remove_btn.setCursor(Qt.PointingHandCursor)
        self.remove_btn.setToolTip("حذف پیوست")
        self.remove_btn.clicked.connect(lambda: self.remove_requested.emit(self.attachment_id))

        layout.addWidget(self.icon_lbl)
        layout.addLayout(text_col)
        layout.addWidget(self.remove_btn)

        self.apply_theme_style()

    @staticmethod
    def _rounded_pixmap_from_data_url(data_url: str, size: int, radius: int = 6) -> QPixmap:
        """تبدیل رشته Base64 تصویر به QPixmap مربعی با گوشه‌های گرد و Anti-aliasing."""
        try:
            if "," in data_url:
                b64_part = data_url.split(",", 1)[1]
                raw = QByteArray.fromBase64(b64_part.encode("ascii"))
                img = QImage.fromData(raw)
                if not img.isNull():
                    scaled = QPixmap.fromImage(
                        img.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                    )
                    # برش مرکزی در صورت مستطیل بودن تصویر
                    x_off = max(0, (scaled.width() - size) // 2)
                    y_off = max(0, (scaled.height() - size) // 2)
                    cropped = scaled.copy(x_off, y_off, size, size)

                    rounded = QPixmap(size, size)
                    rounded.fill(Qt.transparent)
                    painter = QPainter(rounded)
                    painter.setRenderHint(QPainter.Antialiasing)
                    path = QPainterPath()
                    path.addRoundedRect(0, 0, size, size, radius, radius)
                    painter.setClipPath(path)
                    painter.drawPixmap(0, 0, cropped)
                    painter.setPen(QColor(255, 255, 255, 45))
                    painter.drawRoundedRect(0, 0, size - 1, size - 1, radius, radius)
                    painter.end()
                    return rounded
        except Exception:
            pass
        return QPixmap()

    @staticmethod
    def _get_extension_badge(attachment) -> tuple:
        """تعیین برچسب کوتاه و رنگ اختصاصی بر اساس پسوند فایل برای چیپ پیوست."""
        category = getattr(attachment, "category", "code")
        if category == "pdf":
            return "PDF", "#ef4444"
        if category == "image":
            return "IMG", "#10b981"

        ext = (getattr(attachment, "extension", "") or "").lstrip(".").upper()
        color_map = {
            "PY": "#3b82f6",
            "JS": "#eab308",
            "TS": "#2563eb",
            "JSX": "#06b6d4",
            "TSX": "#2563eb",
            "CPP": "#0284c7",
            "C": "#06b6d4",
            "H": "#0891b2",
            "RS": "#f97316",
            "JAVA": "#ef4444",
            "HTML": "#f97316",
            "CSS": "#8b5cf6",
            "JSON": "#10b981",
            "SQL": "#ec4899",
            "CSV": "#22c55e",
            "MD": "#9a9aa5",
        }
        badge_text = ext[:4] if ext else "TXT"
        return badge_text, color_map.get(ext, "#9a9aa5")

    def apply_theme_style(self):
        """به‌روزرسانی پویا و لحظه‌ای استایل شیشه‌ای چیپ بر اساس تم تاریک/روشن و رنگ مکمل."""
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        panel_rgb = th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40")
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")
        accent_rgb = ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59")

        self.setStyleSheet(f"""
            QFrame#attachmentChip {{
                background-color: rgba({panel_rgb}, 0.88);
                border: 1px solid rgba({text_rgb}, 0.14);
                border-radius: 20px;
            }}
            QFrame#attachmentChip:hover {{
                background-color: rgba({accent_rgb}, 0.10);
                border: 1px solid {ac['base']};
            }}
            QLabel#attachmentChipName {{
                color: {th['text']};
                font-size: 12px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#attachmentChipMeta {{
                color: {th['muted']};
                font-size: 10px;
                background: transparent;
                border: none;
            }}
            QPushButton#attachmentChipRemoveBtn {{
                background-color: rgba({text_rgb}, 0.08);
                color: {th['muted']};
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
        """)


class ChatItemDelegate(QStyledItemDelegate):
    """یک نوار رنگی ضخیم در لبه‌ی راست هر آیتم سایدبار می‌کشد (رنگ موضوع پروژه)."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        color_hex = index.data(Qt.UserRole + 1)
        if color_hex:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color_hex))

            rect = option.rect
            bar_width = 6  
            radius = 6     

            margin_top = 3
            margin_bottom = 3
            margin_right = 2

            x = rect.right() - bar_width - margin_right + 1
            y = float(rect.top() + margin_top)
            w = float(bar_width)
            h = float(rect.height() - margin_top - margin_bottom)

            path = QPainterPath()
            path.moveTo(x, y) 
            path.lineTo(x + w - radius, y)
            path.arcTo(x + w - (radius * 2), y, radius * 2, radius * 2, 90, -90)
            path.lineTo(x + w, y + h - radius)
            path.arcTo(x + w - (radius * 2), y + h - (radius * 2), radius * 2, radius * 2, 0, -90)
            path.lineTo(x, y + h)
            path.closeSubpath()

            painter.drawPath(path)
            painter.restore()


class ChatItemWidget(QWidget):
    """ویجت نمایش‌دهنده‌ی هر گفتگو در سایدبار."""

    rename_requested = Signal(str)
    change_color_requested = Signal(str, str) 
    delete_requested = Signal(str)

    def __init__(self, chat, parent=None):
        super().__init__(parent)
        self.chat_id = chat["id"]

        self.setFixedHeight(75)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 20, 5)
        layout.setAlignment(Qt.AlignVCenter)

        self.label = QLabel(f'{chat["language"]}\n{chat["title"]}')
        self.label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.label.setAlignment(Qt.AlignRight | Qt.AlignVCenter | Qt.AlignAbsolute)
        self.label.setObjectName("chatItemLabel") 
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.btn = QPushButton("⋮")
        self.btn.setObjectName("chatItemBtn") 
        self.btn.setFixedSize(24, 24)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.hide()

        self.menu = QMenu(self)
        self.menu.setLayoutDirection(Qt.RightToLeft)

        rename_action = self.menu.addAction("تغییر عنوان")
        
        color_menu = self.menu.addMenu("تغییر موضوع و رنگ")
        color_menu.setLayoutDirection(Qt.RightToLeft)
        for name, hex_code in PROJECT_COLORS.items():
            act = color_menu.addAction(create_color_icon(hex_code), name)
            act.triggered.connect(lambda checked=False, h=hex_code: self.change_color_requested.emit(self.chat_id, h))
            
        delete_action = self.menu.addAction("حذف گفتگو")

        rename_action.triggered.connect(lambda: self.rename_requested.emit(self.chat_id))
        delete_action.triggered.connect(lambda: self.delete_requested.emit(self.chat_id))

        self.btn.clicked.connect(self.show_menu)

        layout.addWidget(self.label, stretch=1)
        layout.addWidget(self.btn, alignment=Qt.AlignVCenter)

    def update_text(self, language: str, title: str):
        self.label.setText(f'{language}\n{title}')

    def show_menu(self):
        pos = self.btn.mapToGlobal(self.btn.rect().bottomLeft())
        self.menu.exec(pos)

    def enterEvent(self, event):
        self.btn.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.btn.hide()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        event.ignore()
        super().mousePressEvent(event)


# ===================================================================
# ۴. تولیدکننده شیت استایل داینامیک
# ===================================================================

def build_stylesheet(font_family: str, base_font_size: int = 14, theme_mode: str = "dark", accent_color: str = "red") -> str:
    """شیت استایل (QSS) کامل برنامه را با توجه به تم و رنگ مکمل محاسبه‌شده می‌سازد."""
    
    th = THEMES.get(theme_mode, THEMES["dark"])
    
    # تلاش برای واکشی رنگ از ACCENTS (اگر رنگ سفارشی باشد، به درستی اعمال می‌شود)
    ac = ACCENTS.get(accent_color, ACCENTS["red"])
    
    title_size = base_font_size + 8
    active_chat_size = base_font_size + 1
    
    return f"""
        QWidget {{
            background-color: {th['bg']};
            color: {th['text']};
            font-family: "{font_family}", "Segoe UI", "Tahoma", sans-serif;
            font-size: {base_font_size}px;
        }}

        QLabel#title {{
            color: {ac['base']};
            font-size: {title_size}px;
            font-weight: bold;
        }}
        
        QLabel#sectionTitle {{
            color: {ac['base']};
            font-weight: bold;
            margin-top: 10px;
        }}

        QLabel#fieldLabel {{
            color: {th['text']};
            font-weight: bold;
            margin-top: 4px;
        }}

        QLabel#activeChatLabel {{
            color: {ac['base']};
            font-weight: bold;
            font-size: {active_chat_size}px;
        }}
        
        QLabel#chatItemLabel {{
            background: transparent;
            border: none;
            color: {th['text']};
        }}

        QFrame#divider {{
            background-color: {th['border']};
            max-height: 1px;
            border: none;
        }}

        QWidget#sidebar {{
            background-color: transparent;
        }}

        QMenu {{
            background-color: {th['panel']};
            color: {th['text']};
            border: 1px solid {th['border']};
            border-radius: 6px;
            padding: 4px 0px;
        }}
        QMenu::item {{
            padding: 8px 24px 8px 16px;
            background-color: transparent;
        }}
        QMenu::item:selected {{
            background-color: {ac['base']};
            color: white;
        }}
        QMenu::icon {{
            /* ایجاد فضای امن از سمت راست برای جدا شدن آیکون از لبه پنجره */
            padding-right: 14px; 
            padding-left: 10px;
        }}

        QPushButton#sortBtn {{
            background-color: transparent;
            border: none;
            border-radius: 6px;
            font-size: {base_font_size}px;
            color: {th['muted']};
        }}
        QPushButton#sortBtn:hover {{
            background-color: {th['hover']};
        }}
        QPushButton#sortBtn[active="true"] {{
            background-color: {ac['base']};
            color: white;
        }}
        
        QPushButton#chatItemBtn {{
            background: transparent;
            color: {th['muted']};
            font-size: 18px;
            font-weight: bold;
            border: none;
            border-radius: 4px;
        }}
        QPushButton#chatItemBtn:hover {{
            background-color: {th['hover']};
            color: {th['text']};
        }}

        QFrame#inputContainer {{
            background-color: {th['panel']};
            border: 1px solid {th['border']};
            border-radius: 8px;
        }}

        QTextEdit#descText {{
            background-color: {th['input_bg']};
            border: none;
            padding: 8px;
            padding-left: 4px;
            selection-background-color: {ac['base']};
        }}
        QTextEdit#descText:focus {{
            border: none;
        }}

        /* =======================================================
           تنظیمات دقیق QComboBox برای قطع وابستگی به سیستم‌عامل
           ======================================================= */
        QComboBox {{
            background-color: {th['panel']};
            color: {th['text']};
            border: 1px solid {th['border']};
            border-radius: 8px;
            padding: 8px;
            padding-left: 18px;
        }}

        QComboBox::drop-down {{
            subcontrol-origin: padding;
            subcontrol-position: top left;
            width: 35px;
            border: none;
            background-color: transparent;
        }}

        QComboBox QAbstractItemView {{
            background-color: {th['panel']};
            color: {th['text']};
            border: 1px solid {th['border']};
            border-radius: 4px; 
            selection-background-color: {ac['base']};
            outline: none;
        }}

        QComboBox QAbstractItemView::item {{
            min-height: 24px;
            padding: 6px 10px;
            background-color: {th['panel']};
            color: {th['text']};
        }}

        QComboBox QAbstractItemView::item:selected {{
            background-color: {ac['base']};
            color: white;
        }}

        QComboBox QAbstractItemView::item:hover {{
            background-color: {th['hover']};
            color: {th['text']};
        }}

        QComboBox:disabled, QTextEdit:disabled {{
            color: {th['muted']};
        }}

        QComboBox:focus {{
            border: 1px solid {ac['base']};
        }}

        /* ======================================================= */

        QPushButton#attachBtn {{
            background-color: rgba({th['text_rgb']}, 0.06);
            border: 1px solid {th['border']};
            border-radius: 8px;
            padding: 4px;
        }}
        QPushButton#attachBtn:hover {{
            background-color: {th['hover']};
            border: 1px solid {ac['base']};
        }}
        QPushButton#attachBtn:pressed {{
            background-color: {ac['base']};
        }}

        QPushButton#submitBtn {{
            background-color: {ac['base']};
            color: white;
            border: none;
            border-radius: 8px;
            font-weight: bold;
            font-size: {base_font_size}px;
        }}

        QPushButton#submitBtn:hover {{ background-color: {ac['hover']}; }}
        QPushButton#submitBtn:pressed {{ background-color: {ac['pressed']}; }}
        QPushButton#submitBtn:disabled {{ background-color: {th['border']}; color: {th['muted']}; }}

        QPushButton#newChatBtn {{
            background-color: transparent;
            color: {ac['base']};
            border: 1px solid {ac['base']};
            border-radius: 8px;
            padding: 8px;
            font-weight: bold;
        }}
        QPushButton#newChatBtn:hover {{ background-color: {th['hover']}; }}

        QListWidget {{
            background-color: transparent;
            border: none;
            outline: none;
            padding: 4px;
            padding-left: 15px; 
        }}

        QListWidget::item {{
            background-color: transparent;
            border-radius: 6px; 
            padding: 0px;
            margin-top: 3px;
            margin-bottom: 3px;
            margin-left: 2px;
            margin-right: 2px;
        }}

        QListWidget::item:hover {{
            background-color: {th['hover']};
        }}

        QListWidget::item:selected {{
            background-color: {ac['base']};
            color: white;
        }}

        QSplitter::handle {{
            background-color: transparent;
            width: 2px;
            margin: 0px 15px;
        }}

        QSplitter::handle:hover {{
            background-color: transparent;
        }}

        /* =======================================================
           استایل نوار پیشرفت (Scrollbar)
           ======================================================= */
        QScrollBar:vertical {{
            background-color: transparent;
            width: 14px; 
            margin: 0px;
        }}

        QScrollBar::handle:vertical {{
            background-color: {ac['base']};
            min-height: 20px; 
            border-radius: 3px;
            margin: 0px 4px 0px 4px; 
        }}

        QScrollBar::handle:vertical:hover {{
            background-color: {ac['hover']};
        }}

        QScrollBar::sub-line:vertical, QScrollBar::add-line:vertical {{
            height: 0px;
            background: none;
            border: none;
        }}

        QScrollBar::sub-page:vertical, QScrollBar::add-page:vertical {{
            background-color: transparent;
        }}

        QScrollBar:horizontal {{
            background-color: transparent;
            height: 8px;
            margin: 0px;
        }}

        QScrollBar::handle:horizontal {{
            background-color: {ac['base']};
            min-width: 24px;
            border-radius: 3px;
            margin: 2px;
        }}
    """