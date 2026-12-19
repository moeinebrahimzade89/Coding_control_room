"""
کامپوننت راهنمای تعاملی شناور (Floating Callout Tour) - معماری لایه‌بندی شده (مسیر: ui/tour_callout.py)

مسئولیت‌ها:
۱. تعریف مدل مرحله راهنما (`TourStep`) با دریافت تنبل ویجت هدف و قلاب آماده‌سازی (`before_show`).
۲. پیاده‌سازی قاب برجسته‌ساز شفاف (`_TargetHighlightRing`) با هاله نرم و کادر گرد ۲ پیکسلی
   بدون دست‌کاری استایل QSS ویجت هدف و بدون مسدود کردن رویدادهای موس.
۳. پیاده‌سازی کارت شناور فلش‌دار (`FloatingCalloutCard`) با جهت راست‌به‌چپ، سایه نرم
   (`QGraphicsDropShadowEffect`)، رسم یکپارچه بدنه گرد و فلش مثلثی هم‌تراز با مرکز هدف،
   هماهنگی کامل با پالت واحد تم (`ui.widgets.get_theme_palette`) و بدون هیچ ویژگی نامعتبر QSS.
۴. پیاده‌سازی کنترلر ناوبری (`TourController`) شامل گاردهای آپدیت/پنجره مدال، ذخیره وضعیت
   تکمیل آموزش (`has_completed_tour`)، جایابی هوشمند درون قاب پنجره (پایین‌تر از نوار عنوان)،
   انیمیشن نرم انتقال بین مراحل، پشتیبانی کلید `Esc` و همگام‌سازی زنده با تغییر سایز و تم.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from data import storage
from ui.widgets import get_theme_palette


_PERSIAN_DIGITS_TABLE = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

_SIDE_FALLBACK_ORDER: Dict[str, Tuple[str, ...]] = {
    "left": ("left", "right", "bottom", "top"),
    "right": ("right", "left", "bottom", "top"),
    "top": ("top", "bottom", "left", "right"),
    "bottom": ("bottom", "top", "left", "right"),
}

_OPPOSITE_ARROW_SIDE: Dict[str, str] = {
    "left": "right",
    "right": "left",
    "top": "bottom",
    "bottom": "top",
}


def _to_persian_digits(text: str) -> str:
    """تبدیل ارقام لاتین به ارقام فارسی جهت نمایش یکدست شمارنده مراحل."""
    return str(text).translate(_PERSIAN_DIGITS_TABLE)


def _parse_rgb_color(rgb_str: str, fallback_hex: str, alpha: int) -> QColor:
    """تبدیل رشته `R, G, B` پالت تم به شیء معتبر `QColor` با میزان شفافیت مشخص."""
    try:
        parts = [int(p.strip()) for p in str(rgb_str or "").split(",")]
        if len(parts) == 3:
            return QColor(
                max(0, min(255, parts[0])),
                max(0, min(255, parts[1])),
                max(0, min(255, parts[2])),
                max(0, min(255, int(alpha))),
            )
    except (ValueError, TypeError):
        pass

    color = QColor(fallback_hex)
    if not color.isValid():
        color = QColor("#e5383b")
    color.setAlpha(max(0, min(255, int(alpha))))
    return color


# ===================================================================
# ۱. مدل داده هر مرحله از راهنمای تعاملی (TourStep)
# ===================================================================

@dataclass
class TourStep:
    """تعریف ساختاری یک مرحله از راهنمای تعاملی شناور."""

    step_id: str
    target_getter: Callable[[], Optional[QWidget]]
    title: str
    description: str
    preferred_side: str = "left"
    before_show: Optional[Callable[[], None]] = None


# ===================================================================
# ۲. قاب برجسته‌ساز شفاف اطراف ویجت هدف (_TargetHighlightRing)
# ===================================================================

class _TargetHighlightRing(QWidget):
    """
    ویجت شفاف غیرمسدودکننده برای رسم کادر ۲ پیکسلی با رنگ تاکیدی و هاله بیرونی نرم
    دقیقاً روی مستطیل ویجت هدف (با ۴ پیکسل حاشیه) بدون دست‌کاری QSS خود ویجت هدف.
    """

    TARGET_PADDING: int = 4
    HALO_BLEED: int = 4
    CORNER_RADIUS: float = 10.0

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("tourHighlightRing")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._accent_color: QColor = QColor("#e5383b")
        self._halo_color: QColor = QColor(229, 56, 59, 56)

        self.apply_theme()
        self.hide()

    def apply_theme(self, palette: Optional[Dict[str, str]] = None) -> None:
        """همگام‌سازی رنگ کادر برجسته‌ساز و هاله بیرونی با پالت واحد تم فعال."""
        pal = palette if isinstance(palette, dict) else get_theme_palette()
        accent_hex = str(pal.get("accent") or "#e5383b")

        accent_color = QColor(accent_hex)
        if not accent_color.isValid():
            accent_color = QColor("#e5383b")

        self._accent_color = accent_color
        # هاله نرم با شفافیت ۲۲٪ (معادل آلفای ۵۶ از ۲۵۵)
        self._halo_color = _parse_rgb_color(pal.get("accent_rgb", ""), accent_hex, 56)
        self.update()

    def set_target_rect(
        self,
        target_rect: QRect,
        clip_bounds: Optional[QRect] = None,
    ) -> None:
        """
        تنظیم ابعاد و موقعیت قاب برجسته‌ساز پیرامون مستطیل ویجت هدف در مختصات پنجره اصلی
        همراه با محدودسازی قطعی به محدوده داخلی قابل مشاهده پنجره (`y >= 47` پایین‌تر از نوار عنوان).
        """
        expand = self.TARGET_PADDING + self.HALO_BLEED
        ring_geom = target_rect.adjusted(-expand, -expand, expand, expand)

        bounds = clip_bounds
        if bounds is None:
            parent = self.parentWidget()
            if parent is not None:
                pr = parent.rect()
                min_top = 47
                tb = getattr(parent, "title_bar", None)
                if tb is not None and not tb.isHidden():
                    try:
                        min_top = max(min_top, tb.mapTo(parent, QPoint(0, tb.height())).y() + 2)
                    except RuntimeError:
                        pass
                bounds = QRect(
                    QPoint(pr.left() + 1, min_top),
                    QPoint(max(pr.left() + 2, pr.right() - 1), max(min_top + 1, pr.bottom() - 1)),
                )

        if bounds is not None and bounds.isValid():
            clamped = ring_geom.intersected(bounds)
            min_span = (2 * self.HALO_BLEED) + 4
            if clamped.isValid() and clamped.width() >= min_span and clamped.height() >= min_span:
                ring_geom = clamped

        self.setGeometry(ring_geom)
        self.update()

    def paintEvent(self, event) -> None:
        _ = event
        if self.width() <= 0 or self.height() <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        inset = float(self.HALO_BLEED)
        border_rect = QRectF(
            inset,
            inset,
            max(2.0, float(self.width()) - (2.0 * inset)),
            max(2.0, float(self.height()) - (2.0 * inset)),
        )

        # هاله بیرونی نرم اطراف کادر برجسته‌ساز
        halo_pen = QPen(self._halo_color, 6.0)
        halo_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(halo_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(border_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)

        # کادر اصلی ۲ پیکسلی با رنگ تاکیدی فعال
        border_pen = QPen(self._accent_color, 2.0)
        border_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(border_pen)
        painter.drawRoundedRect(border_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)
        painter.end()


# ===================================================================
# ۳. کارت راهنمای شناور فلش‌دار (FloatingCalloutCard)
# ===================================================================

class FloatingCalloutCard(QWidget):
    """
    کارت شناور راست‌به‌چپ با عرض ۳۱۰ پیکسل، گوشه‌های گرد ۱۲ پیکسلی، فلش مثلثی ۸ پیکسلی
    هم‌تراز با مرکز ویجت هدف و سایه نرم (`QGraphicsDropShadowEffect`).
    """

    next_requested = Signal()
    prev_requested = Signal()
    close_requested = Signal()

    CARD_WIDTH: int = 310
    ARROW_SIZE: float = 8.0
    GUTTER_PAD: int = 9  # فضای رزروشده اطراف بدنه کارت برای رسم کامل فلش ۸ پیکسلی و کادر بدون بریدگی
    CORNER_RADIUS: float = 12.0

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("tourCalloutCard")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(self.CARD_WIDTH)

        self._palette: Dict[str, str] = get_theme_palette()
        self._arrow_side: str = "right"
        self._arrow_offset: float = 48.0

        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(24)
        self._shadow.setOffset(0, 6)
        self._shadow.setColor(QColor(0, 0, 0, 120))
        self.setGraphicsEffect(self._shadow)

        self._build_ui()
        self.apply_theme(self._palette)
        self.hide()

    def _build_ui(self) -> None:
        inner_pad_x = self.GUTTER_PAD + 15
        inner_pad_y = self.GUTTER_PAD + 13

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(inner_pad_x, inner_pad_y, inner_pad_x, inner_pad_y)
        root_layout.setSpacing(10)

        # ردیف هدر: عنوان مرحله + بج شمارنده («۱ از ۱۲») + دکمه بستن ✖
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self.title_label = QLabel("", self)
        self.title_label.setObjectName("tourCardTitle")
        self.title_label.setWordWrap(True)
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.title_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )

        self.counter_label = QLabel("", self)
        self.counter_label.setObjectName("tourStepCounter")
        self.counter_label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.counter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_close = QPushButton("✖", self)
        self.btn_close.setObjectName("tourCloseBtn")
        self.btn_close.setFixedSize(24, 24)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setToolTip("بستن راهنما (Esc)")
        self.btn_close.clicked.connect(self.close_requested.emit)

        header_row.addWidget(self.title_label, stretch=1)
        header_row.addWidget(self.counter_label, alignment=Qt.AlignmentFlag.AlignTop)
        header_row.addWidget(self.btn_close, alignment=Qt.AlignmentFlag.AlignTop)
        root_layout.addLayout(header_row)

        # متن توضیح چندخطی مرحله
        self.desc_label = QLabel("", self)
        self.desc_label.setObjectName("tourCardDesc")
        self.desc_label.setWordWrap(True)
        self.desc_label.setMinimumWidth(0)
        self.desc_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.desc_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignAbsolute
        )
        root_layout.addWidget(self.desc_label)

        # نوار دکمه‌های پایین کارت («برگرد» و «متوجه شدم» / «پایان آموزش»)
        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(0, 4, 0, 0)
        footer_row.setSpacing(8)

        self.btn_prev = QPushButton("برگرد", self)
        self.btn_prev.setObjectName("tourPrevBtn")
        self.btn_prev.setFixedHeight(32)
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.clicked.connect(self.prev_requested.emit)

        self.btn_next = QPushButton("متوجه شدم", self)
        self.btn_next.setObjectName("tourNextBtn")
        self.btn_next.setFixedHeight(32)
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.clicked.connect(self.next_requested.emit)

        footer_row.addWidget(self.btn_prev)
        footer_row.addStretch(1)
        footer_row.addWidget(self.btn_next)
        root_layout.addLayout(footer_row)

    def set_step_content(self, title: str, description: str, index: int, total: int) -> None:
        """به‌روزرسانی عنوان، توضیح، شمارنده مرحله و حالت دکمه‌های ناوبری کارت."""
        safe_total = max(1, int(total))
        safe_index = max(0, min(int(index), safe_total - 1))

        self.title_label.setText(str(title or ""))
        self.desc_label.setText(str(description or ""))
        self.counter_label.setText(_to_persian_digits(f"{safe_index + 1} از {safe_total}"))

        self.btn_prev.setVisible(safe_index > 0)
        is_last = safe_index >= (safe_total - 1)
        self.btn_next.setText("پایان آموزش" if is_last else "متوجه شدم")

        layout = self.layout()
        if layout is not None:
            layout.activate()

    def compute_target_size(self) -> QSize:
        """محاسبه دقیق ارتفاع مورد نیاز کارت با احتساب شکستن خطوط عنوان و توضیحات."""
        layout = self.layout()
        if layout is not None:
            layout.activate()
            if layout.hasHeightForWidth():
                h = layout.totalHeightForWidth(self.CARD_WIDTH)
            else:
                h = layout.sizeHint().height()
        else:
            h = self.sizeHint().height()
        return QSize(self.CARD_WIDTH, max(128, int(h) + 2))

    def set_arrow(self, side: str, offset: float) -> None:
        """تنظیم ضلع قرارگیری فلش مثلثی (`left`/`right`/`top`/`bottom`) و مختصات تراز آن."""
        norm_side = side if side in ("left", "right", "top", "bottom") else "right"
        self._arrow_side = norm_side
        self._arrow_offset = float(offset)
        self.update()

    def apply_theme(self, palette: Optional[Dict[str, str]] = None) -> None:
        """همگام‌سازی کامل استایل داخلی و سایه کارت با پالت واحد تم (بدون ویژگی نامعتبر QSS)."""
        pal = palette if isinstance(palette, dict) else get_theme_palette()
        self._palette = pal

        is_dark = pal.get("theme_mode", "dark") == "dark"
        self._shadow.setColor(QColor(0, 0, 0, 125 if is_dark else 58))

        self.setStyleSheet(f"""
            QLabel#tourCardTitle {{
                color: {pal['text']};
                font-size: 13.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#tourStepCounter {{
                background-color: rgba({pal['accent_rgb']}, 0.14);
                color: {pal['accent']};
                border: 1px solid rgba({pal['accent_rgb']}, 0.34);
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QLabel#tourCardDesc {{
                color: {pal['muted']};
                font-size: 12px;
                background: transparent;
                border: none;
            }}
            QPushButton#tourCloseBtn {{
                background-color: transparent;
                color: {pal['muted']};
                border: none;
                border-radius: 6px;
                font-size: 12px;
                font-weight: bold;
                padding: 0px;
            }}
            QPushButton#tourCloseBtn:hover {{
                background-color: rgba({pal['text_rgb']}, 0.10);
                color: {pal['text']};
            }}
            QPushButton#tourPrevBtn {{
                background-color: rgba({pal['text_rgb']}, 0.07);
                color: {pal['text']};
                border: 1px solid {pal['border']};
                border-radius: 8px;
                padding: 0px 14px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton#tourPrevBtn:hover {{
                background-color: {pal['hover']};
                border: 1px solid rgba({pal['text_rgb']}, 0.24);
            }}
            QPushButton#tourNextBtn {{
                background-color: {pal['accent']};
                color: #ffffff;
                border: none;
                border-radius: 8px;
                padding: 0px 16px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton#tourNextBtn:hover {{
                background-color: {pal['accent_hover']};
            }}
            QPushButton#tourNextBtn:pressed {{
                background-color: {pal['accent_pressed']};
            }}
        """)
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        _ = event
        w = float(self.width())
        h = float(self.height())
        pad = float(self.GUTTER_PAD)
        if w <= (2.0 * pad) or h <= (2.0 * pad):
            return

        body_rect = QRectF(pad, pad, w - (2.0 * pad), h - (2.0 * pad))
        body_path = QPainterPath()
        body_path.addRoundedRect(body_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)

        arrow_h = float(self.ARROW_SIZE)
        half_base = float(self.ARROW_SIZE)
        overlap = 2.0

        arrow_path = QPainterPath()
        if self._arrow_side in ("left", "right"):
            min_y = max(20.0, body_rect.top() + self.CORNER_RADIUS + half_base)
            max_y = min(h - 20.0, body_rect.bottom() - self.CORNER_RADIUS - half_base)
            cy = (body_rect.center().y()) if max_y < min_y else max(min_y, min(self._arrow_offset, max_y))
            if self._arrow_side == "left":
                tip = QPointF(body_rect.left() - arrow_h, cy)
                p1 = QPointF(body_rect.left() + overlap, cy - half_base)
                p2 = QPointF(body_rect.left() + overlap, cy + half_base)
            else:
                tip = QPointF(body_rect.right() + arrow_h, cy)
                p1 = QPointF(body_rect.right() - overlap, cy - half_base)
                p2 = QPointF(body_rect.right() - overlap, cy + half_base)
            arrow_path.moveTo(tip)
            arrow_path.lineTo(p1)
            arrow_path.lineTo(p2)
            arrow_path.closeSubpath()
        else:
            min_x = max(20.0, body_rect.left() + self.CORNER_RADIUS + half_base)
            max_x = min(w - 20.0, body_rect.right() - self.CORNER_RADIUS - half_base)
            cx = (body_rect.center().x()) if max_x < min_x else max(min_x, min(self._arrow_offset, max_x))
            if self._arrow_side == "top":
                tip = QPointF(cx, body_rect.top() - arrow_h)
                p1 = QPointF(cx - half_base, body_rect.top() + overlap)
                p2 = QPointF(cx + half_base, body_rect.top() + overlap)
            else:
                tip = QPointF(cx, body_rect.bottom() + arrow_h)
                p1 = QPointF(cx - half_base, body_rect.bottom() - overlap)
                p2 = QPointF(cx + half_base, body_rect.bottom() - overlap)
            arrow_path.moveTo(tip)
            arrow_path.lineTo(p1)
            arrow_path.lineTo(p2)
            arrow_path.closeSubpath()

        bubble_path = body_path.united(arrow_path)

        panel_color = QColor(self._palette.get("panel", "#212128"))
        border_color = QColor(self._palette.get("border", "#33333d"))

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(panel_color)
        painter.setPen(QPen(border_color, 1.25))
        painter.drawPath(bubble_path)
        painter.end()


# ===================================================================
# ۴. کنترلر اصلی راهنمای تعاملی (TourController)
# ===================================================================

class TourController(QObject):
    """
    کنترلر هماهنگ‌کننده مراحل راهنمای تعاملی شناور روی `MainWindow`:
    - بدون تاریک کردن صفحه (بدون Backdrop)
    - جایابی هوشمند و خودکار با انتخاب ضلع جایگزین هنگام کمبود فضا
    - انتقال انیمیشنی نرم (220ms OutCubic) بین مراحل
    - همگام‌سازی زنده با `Resize`، تغییر اسپلیتر و تغییر تم
    """

    tour_started = Signal()
    tour_finished = Signal()

    TOUR_COMPLETED_SETTING_KEY: str = "has_completed_tour"
    TITLE_BAR_HEIGHT: int = 45
    WINDOW_EDGE_MARGIN: int = 12
    CALLOUT_GAP_PX: int = 8
    ANIM_DURATION_MS: int = 220

    def __init__(
        self,
        main_window: QWidget,
        steps_provider: Union[Callable[[], Sequence[TourStep]], Sequence[TourStep]],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent if parent is not None else main_window)
        self._window = main_window
        self._steps_provider = steps_provider

        self._steps: List[TourStep] = []
        self._current_index: int = -1
        self._active: bool = False
        self._event_filter_installed: bool = False

        self._highlight_ring: Optional[_TargetHighlightRing] = None
        self._callout_card: Optional[FloatingCalloutCard] = None
        self._geom_anim: Optional[QPropertyAnimation] = None

        # میان‌بر Esc صرفاً در زمان فعال بودن راهنما فعال می‌شود تا هیچ تداخلی با سایر بخش‌ها نداشته باشد
        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self._window)
        self._esc_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._esc_shortcut.setEnabled(False)
        self._esc_shortcut.activated.connect(self._on_escape_pressed)

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def current_index(self) -> int:
        return self._current_index

    def _ensure_widgets(self) -> None:
        """ساخت تنبل قاب برجسته‌ساز و کارت شناور به عنوان فرزندان مستقیم `MainWindow`."""
        if self._highlight_ring is None:
            self._highlight_ring = _TargetHighlightRing(self._window)

        if self._callout_card is None:
            self._callout_card = FloatingCalloutCard(self._window)
            self._callout_card.next_requested.connect(self.next_step)
            self._callout_card.prev_requested.connect(self.prev_step)
            self._callout_card.close_requested.connect(lambda: self.stop(mark_completed=True))

            self._geom_anim = QPropertyAnimation(self._callout_card, b"geometry", self)
            self._geom_anim.setDuration(self.ANIM_DURATION_MS)
            self._geom_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _resolve_steps(self) -> List[TourStep]:
        raw = self._steps_provider() if callable(self._steps_provider) else self._steps_provider
        return [s for s in (raw or []) if isinstance(s, TourStep)]

    def start(self, force: bool = False) -> bool:
        """
        آغاز راهنمای تعاملی شناور:
        - در صورت فعال بودن آپدیت (`_is_updating`) یا باز بودن پنجره مدال، اجرا نمی‌شود.
        - اگر `force=False` و کاربر قبلاً تور را تکمیل/بسته باشد (`has_completed_tour == "True"`), اجرا نمی‌شود.
        """
        if self._window is None:
            return False

        if getattr(self._window, "_is_updating", False):
            return False

        if QApplication.instance() is not None and QApplication.activeModalWidget() is not None:
            return False

        if self._window.isMinimized():
            return False

        if not force and not self._window.isVisible():
            return False

        if not force and storage.get_setting(self.TOUR_COMPLETED_SETTING_KEY, "False") == "True":
            return False

        steps = self._resolve_steps()
        if not steps:
            return False

        if self._active:
            self.stop(mark_completed=False)

        drawer_was_open = False
        if hasattr(self._window, "is_left_drawer_open") and hasattr(self._window, "close_left_drawer"):
            try:
                if self._window.is_left_drawer_open():
                    drawer_was_open = True
                    self._window.close_left_drawer()
            except Exception:
                pass

        self._ensure_widgets()
        self._steps = steps
        self._current_index = 0
        self._active = True

        if not self._event_filter_installed:
            self._window.installEventFilter(self)
            self._event_filter_installed = True

        self._esc_shortcut.setEnabled(True)
        self.apply_theme()

        shown = self._show_step(0, animate=False, direction=1)
        if not shown:
            self.stop(mark_completed=False)
            return False

        if drawer_was_open:
            # بازآرایی دقیق پس از پایان انیمیشن ۲۴۰ میلی‌ثانیه‌ای بسته شدن کشوی سمت چپ
            QTimer.singleShot(270, self, self.reposition)

        self.tour_started.emit()
        return True

    def next_step(self) -> None:
        """رفتن به مرحله بعدی یا پایان و ثبت تکمیل آموزش در مرحله آخر."""
        if not self._active:
            return
        if self._current_index + 1 >= len(self._steps):
            self.stop(mark_completed=True)
            return
        if not self._show_step(self._current_index + 1, animate=True, direction=1):
            self.stop(mark_completed=True)

    def prev_step(self) -> None:
        """بازگشت به مرحله قبلی آموزش."""
        if not self._active or self._current_index <= 0:
            return
        self._show_step(self._current_index - 1, animate=True, direction=-1)

    def stop(self, mark_completed: bool = True) -> None:
        """بستن ایمن راهنما، پاک‌سازی فیلتر رویداد و ثبت اختیاری تکمیل آموزش در SQLite."""
        was_active = self._active
        self._active = False
        self._current_index = -1

        if self._geom_anim is not None:
            try:
                if self._geom_anim.state() == QPropertyAnimation.State.Running:
                    self._geom_anim.stop()
            except RuntimeError:
                pass

        try:
            self._esc_shortcut.setEnabled(False)
        except RuntimeError:
            pass

        if self._event_filter_installed and self._window is not None:
            try:
                self._window.removeEventFilter(self)
            except RuntimeError:
                pass
            self._event_filter_installed = False

        if self._callout_card is not None:
            try:
                self._callout_card.hide()
            except RuntimeError:
                pass

        if self._highlight_ring is not None:
            try:
                self._highlight_ring.hide()
            except RuntimeError:
                pass

        if mark_completed:
            try:
                storage.set_setting(self.TOUR_COMPLETED_SETTING_KEY, "True")
            except Exception:
                pass

        if was_active:
            self.tour_finished.emit()

    def _on_escape_pressed(self) -> None:
        if self._active:
            self.stop(mark_completed=True)

    # ---------------------------------------------------------------
    # نمایش مرحله، محاسبه جایابی هوشمند و انیمیشن انتقال
    # ---------------------------------------------------------------

    def _get_step_target(self, step: TourStep) -> Optional[QWidget]:
        try:
            widget = step.target_getter()
            if widget is None:
                return None
            # بررسی زنده بودن شیء C++ ویجت
            _ = widget.size()
            return widget
        except RuntimeError:
            return None
        except Exception:
            return None

    def _is_target_visible(self, target: Optional[QWidget]) -> bool:
        """
        بررسی دقیق قابل‌مشاهده بودن واقعی ویجت هدف درون `MainWindow`:
        - مخفی بودن والدهای میانی (مانند صفحات غیرفعال QStackedWidget) را تشخیص می‌دهد.
        - ویجت‌های جمع‌شده با عرض یا ارتفاع صفر (مانند سایدبار بسته در QSplitter) را رد می‌کند.
        """
        if target is None:
            return False
        try:
            if self._window.isVisible():
                if not target.isVisible():
                    return False
            else:
                if not target.isVisibleTo(self._window):
                    return False
            return target.width() > 0 and target.height() > 0
        except RuntimeError:
            return False

    def _show_step(self, index: int, *, animate: bool, direction: int = 1) -> bool:
        """نمایش مرحله مشخص؛ در صورت نبود ویجت هدف، به شکل ایمن از روی آن عبور می‌کند."""
        idx = index
        step_dir = 1 if direction >= 0 else -1

        while 0 <= idx < len(self._steps):
            step = self._steps[idx]
            if step.before_show is not None:
                try:
                    step.before_show()
                except Exception:
                    pass

            layout = self._window.layout()
            if layout is not None:
                layout.activate()

            target = self._get_step_target(step)
            if self._is_target_visible(target) and target is not None:
                self._current_index = idx
                self._present_step(step, target, animate=animate)
                # بازآرایی غیرمخل در دور بعدی رویداد برای هماهنگی با تغییرات چیدمان پویا بدون قطع انیمیشن
                QTimer.singleShot(0, self, lambda: self.reposition(snap=False))
                return True

            idx += step_dir

        return False

    def _present_step(self, step: TourStep, target: QWidget, *, animate: bool) -> None:
        if self._highlight_ring is None or self._callout_card is None:
            return

        self._callout_card.set_step_content(
            title=step.title,
            description=step.description,
            index=self._current_index,
            total=len(self._steps),
        )
        card_size = self._callout_card.compute_target_size()

        visible_bounds = self._visible_interior_rect()
        target_rect = self._target_rect_in_window(target)
        card_geom, arrow_side, arrow_offset = self._compute_callout_geometry(
            target_rect=target_rect,
            card_size=card_size,
            preferred_side=step.preferred_side,
        )

        self._highlight_ring.set_target_rect(target_rect, clip_bounds=visible_bounds)
        self._highlight_ring.show()
        self._highlight_ring.raise_()

        self._callout_card.set_arrow(arrow_side, arrow_offset)

        if (
            animate
            and self._geom_anim is not None
            and self._callout_card.isVisible()
            and self._callout_card.geometry().isValid()
        ):
            if self._geom_anim.state() == QPropertyAnimation.State.Running:
                self._geom_anim.stop()
            self._geom_anim.setStartValue(self._callout_card.geometry())
            self._geom_anim.setEndValue(card_geom)
            self._callout_card.raise_()
            self._geom_anim.start()
        else:
            if self._geom_anim is not None and self._geom_anim.state() == QPropertyAnimation.State.Running:
                self._geom_anim.stop()
            self._callout_card.setGeometry(card_geom)
            self._callout_card.show()
            self._callout_card.raise_()

    def _visible_interior_rect(self) -> QRect:
        """محاسبه محدوده داخلی قابل مشاهده پنجره اصلی (`y >= 47` پایین‌تر از `CustomTitleBar` و درون `rect()`)."""
        win_rect = self._window.rect()
        min_top = self.TITLE_BAR_HEIGHT + 2
        title_bar = getattr(self._window, "title_bar", None)
        if title_bar is not None and not title_bar.isHidden():
            try:
                tb_bottom = title_bar.mapTo(self._window, QPoint(0, title_bar.height())).y()
                min_top = max(min_top, tb_bottom + 2)
            except RuntimeError:
                pass

        left = win_rect.left() + 1
        right = max(left + 1, win_rect.right() - 1)
        bottom = max(min_top + 1, win_rect.bottom() - 1)
        return QRect(QPoint(left, min_top), QPoint(right, bottom))

    def _target_rect_in_window(self, target: QWidget) -> QRect:
        """محاسبه مستطیل دقیق ویجت هدف در دستگاه مختصات `MainWindow`."""
        top_left = target.mapTo(self._window, QPoint(0, 0))
        return QRect(top_left, target.size())

    def _compute_callout_geometry(
        self,
        target_rect: QRect,
        card_size: QSize,
        preferred_side: str,
    ) -> Tuple[QRect, str, float]:
        """
        محاسبه هوشمند مختصات کارت شناور و جهت فلش:
        - ابتدا `preferred_side` بررسی می‌شود؛ در صورت کمبود فضا، خودکار سمت جایگزین انتخاب می‌گردد.
        - کارت همواره پایین‌تر از نوار عنوان (۴۵px) و با حاشیه امن ۱۲px درون قاب پنجره نگه داشته می‌شود.
        - موقعیت فلش مثلثی درون بازه امن بدنه کارت (`[20, span - 20]`) محدود می‌شود.
        """
        win_w = max(1, self._window.width())
        win_h = max(1, self._window.height())
        card_w = card_size.width()
        card_h = card_size.height()

        visible_bounds = self._visible_interior_rect()
        visible_target = target_rect.intersected(visible_bounds)
        anchor_rect = visible_target if visible_target.isValid() else target_rect

        safe_left = self.WINDOW_EDGE_MARGIN
        safe_top = max(self.TITLE_BAR_HEIGHT + self.WINDOW_EDGE_MARGIN, visible_bounds.top() + 4)

        # فاصله بصری از لبه ویجت هدف با احتساب ۴px حاشیه قاب برجسته‌ساز
        gap = self.CALLOUT_GAP_PX

        def _raw_pos_for(side: str) -> Tuple[int, int]:
            if side == "left":
                return anchor_rect.left() - gap - card_w, anchor_rect.center().y() - (card_h // 2)
            if side == "right":
                return anchor_rect.right() + gap, anchor_rect.center().y() - (card_h // 2)
            if side == "top":
                return anchor_rect.center().x() - (card_w // 2), anchor_rect.top() - gap - card_h
            return anchor_rect.center().x() - (card_w // 2), anchor_rect.bottom() + gap

        def _fits_side(side: str, x: int, y: int) -> bool:
            if side == "left":
                return x >= safe_left
            if side == "right":
                return (x + card_w) <= (win_w - self.WINDOW_EDGE_MARGIN)
            if side == "top":
                return y >= safe_top
            return (y + card_h) <= (win_h - self.WINDOW_EDGE_MARGIN)

        pref = preferred_side if preferred_side in _SIDE_FALLBACK_ORDER else "left"
        candidates = _SIDE_FALLBACK_ORDER[pref]

        chosen_side = pref
        raw_x, raw_y = _raw_pos_for(pref)
        for cand in candidates:
            cx, cy = _raw_pos_for(cand)
            if _fits_side(cand, cx, cy):
                chosen_side = cand
                raw_x, raw_y = cx, cy
                break

        max_x = max(safe_left, win_w - self.WINDOW_EDGE_MARGIN - card_w)
        max_y = max(safe_top, win_h - self.WINDOW_EDGE_MARGIN - card_h)
        final_x = max(safe_left, min(int(raw_x), int(max_x)))
        final_y = max(safe_top, min(int(raw_y), int(max_y)))

        arrow_side = _OPPOSITE_ARROW_SIDE.get(chosen_side, "right")
        if arrow_side in ("left", "right"):
            raw_offset = float(anchor_rect.center().y() - final_y)
            min_off = 20.0
            max_off = max(min_off, float(card_h) - 20.0)
            arrow_offset = max(min_off, min(raw_offset, max_off))
        else:
            raw_offset = float(anchor_rect.center().x() - final_x)
            min_off = 20.0
            max_off = max(min_off, float(card_w) - 20.0)
            arrow_offset = max(min_off, min(raw_offset, max_off))

        return QRect(final_x, final_y, card_w, card_h), arrow_side, arrow_offset

    # ---------------------------------------------------------------
    # ردیابی زنده تغییر سایز/اسپلیتر و همگام‌سازی تم
    # ---------------------------------------------------------------

    def reposition(self, *, snap: bool = True) -> None:
        """به‌روزرسانی آنی موقعیت قاب برجسته‌ساز و کارت راهنما (هنگام تغییر سایز پنجره یا اسپلیتر)."""
        if not self._active or self._highlight_ring is None or self._callout_card is None:
            return
        if not (0 <= self._current_index < len(self._steps)):
            return

        step = self._steps[self._current_index]
        target = self._get_step_target(step)
        if not self._is_target_visible(target) or target is None:
            return

        card_size = self._callout_card.compute_target_size()
        visible_bounds = self._visible_interior_rect()
        target_rect = self._target_rect_in_window(target)
        card_geom, arrow_side, arrow_offset = self._compute_callout_geometry(
            target_rect=target_rect,
            card_size=card_size,
            preferred_side=step.preferred_side,
        )

        self._highlight_ring.set_target_rect(target_rect, clip_bounds=visible_bounds)
        self._highlight_ring.raise_()
        self._callout_card.set_arrow(arrow_side, arrow_offset)

        anim_running = (
            self._geom_anim is not None
            and self._geom_anim.state() == QPropertyAnimation.State.Running
        )
        if not snap and anim_running and self._geom_anim is not None:
            if self._geom_anim.endValue() != card_geom:
                self._geom_anim.setEndValue(card_geom)
            self._callout_card.raise_()
            return

        if anim_running and self._geom_anim is not None:
            self._geom_anim.stop()

        self._callout_card.setGeometry(card_geom)
        self._callout_card.raise_()

    def apply_theme(self) -> None:
        """همگام‌سازی فوری رنگ کارت شناور و قاب برجسته‌ساز با تم و رنگ تاکیدی فعال برنامه."""
        pal = get_theme_palette()
        if self._highlight_ring is not None:
            try:
                self._highlight_ring.apply_theme(pal)
            except RuntimeError:
                pass
        if self._callout_card is not None:
            try:
                self._callout_card.apply_theme(pal)
            except RuntimeError:
                pass
        if self._active:
            self.reposition(snap=True)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._window and self._active:
            ev_type = event.type()
            if ev_type == QEvent.Type.Resize:
                self.reposition(snap=True)
            elif ev_type == QEvent.Type.WindowStateChange:
                self.reposition(snap=True)
                QTimer.singleShot(0, self, self.reposition)
            elif ev_type == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
                if event.key() == Qt.Key.Key_Escape:
                    self.stop(mark_completed=True)
                    return True
        return super().eventFilter(watched, event)


__all__ = [
    "TourStep",
    "FloatingCalloutCard",
    "TourController",
]