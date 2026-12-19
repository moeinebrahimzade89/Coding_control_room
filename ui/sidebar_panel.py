"""
کامپوننت سایدبار تاریخچه (Sidebar Panel) - معماری لایه‌بندی شده (مسیر: ui/sidebar_panel.py)
مسئولیت‌ها:
۱. مدیریت لیست گفتگوهای قبلی (خواندن از دیتابیس در پوشه data).
۲. نوار ابزار بالای فهرست شامل دکمه آیکون ذره‌بین جستجوی پیشرفته (`Ctrl+K`) و مرتب‌سازی سه‌گانه
   (زمان، رنگ، زبان) با آیکون‌های برداری کش‌شده و حفظ قطعی اولویت گفتگوهای پین‌شده در بالای لیست.
۳. ساخت تنبل (Lazy) منوی راست‌کلیک و دکمه سه‌نقطه (`⋮`) صرفاً در اولین باز شدن منو:
   - گزینه پویا و ابتدایی «پین کردن گفتگو» / «برداشتن پین» با آیکون برداری هماهنگ با تم
   - تغییر نام، تغییر رنگ از پیش‌فرض‌ها (با آیکون‌های کش‌شده) و حذف چت
۴. نمایش نشانگر بصری و دائمی سنجاق روی کارت‌های پین‌شده (بدون تداخل با دکمه سه‌نقطه و با حفظ کامل نوار عمودی رنگی)
   به همراه خط جداکننده ظریف میان گفتگوهای پین‌شده و عادی.
۵. ارسال سیگنال به main.py برای انتخاب چت، درخواست چت جدید، حذف چت، تغییر وضعیت پین (`pin_chat_requested`)
   و باز کردن پنجره جستجوی پیشرفته (`search_requested`).
۶. پشتیبانی از اسکرول و انتخاب خودکار گفتگوی یافت‌شده در جستجو (`select_and_scroll_to_chat`)،
   لغو کامل انتخاب و `currentItem` (`deselect_all`) و حذف آنی آیتم چت‌های خالی (`remove_chat_item`).
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# ایمپورت‌ها بر اساس معماری جدید (اتصال به منبع واحد حقیقت پالت تم در ui/widgets.py)
from data import storage
from ui.widgets import (
    ChatItemDelegate,
    PROJECT_COLORS,
    RIGHT,
    create_color_icon,
    get_theme_icon,
    get_theme_palette,
)


# نقش داخلی برای تشخیص ردیف خط جداکننده میان گفتگوهای پین‌شده و عادی
_DIVIDER_ITEM_ROLE = int(Qt.ItemDataRole.UserRole) + 2
_DIVIDER_MARKER = "__pinned_divider__"

# کش درون‌حافظه‌ای آیکون‌های برداری سایدبار برای حذف رسم‌های تکراری QPainter
_SEARCH_ICON_CACHE: Dict[Tuple[str, int], QIcon] = {}
_PIN_ICON_CACHE: Dict[Tuple[str, bool, int], QIcon] = {}


def clear_sidebar_icon_caches() -> None:
    """پاک‌سازی کش درون‌حافظه‌ای آیکون‌های برداری ذره‌بین و سنجاق (مفید برای تست‌ها)."""
    _SEARCH_ICON_CACHE.clear()
    _PIN_ICON_CACHE.clear()


def _create_search_icon(theme_mode: str, size: int = 18) -> QIcon:
    """
    تولید آیکون برداری واضح ذره‌بین با QPainter هم‌سبک و هم‌رنگ با دکمه‌های مرتب‌سازی سایدبار
    در هر دو تم تاریک و روشن (مجهز به کش درون‌حافظه‌ای).
    """
    resolved_mode = storage.resolve_theme(theme_mode)
    safe_size = int(size)
    cache_key = (resolved_mode, safe_size)
    has_gui = QGuiApplication.instance() is not None
    if has_gui and cache_key in _SEARCH_ICON_CACHE:
        return _SEARCH_ICON_CACHE[cache_key]

    stroke_color = QColor("#f1f1f1" if resolved_mode == "dark" else "#1f2937")

    pixmap = QPixmap(safe_size, safe_size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    scale = safe_size / 24.0
    painter.scale(scale, scale)

    pen = QPen(stroke_color)
    pen.setWidthF(2.1)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    painter.drawEllipse(QRectF(3.5, 3.5, 13.0, 13.0))
    painter.drawLine(QPointF(14.8, 14.8), QPointF(20.5, 20.5))

    painter.end()
    icon = QIcon(pixmap)
    if has_gui:
        _SEARCH_ICON_CACHE[cache_key] = icon
    return icon


def _create_pin_icon(color_hex: str, unpin: bool = False, size: int = 16) -> QIcon:
    """
    تولید آیکون برداری شفاف و مینیمال سنجاق (Pin / Unpin) با QPainter هماهنگ با سبک آیکون‌های CCR
    (مجهز به کش درون‌حافظه‌ای برای جلوگیری از رسم مجدد در تاریخچه‌های طولانی).
    در حالت `unpin=True` یک خط مورب تمیز جهت نمایش بصری «برداشتن پین» روی آیکون رسم می‌شود.
    """
    norm_hex = str(color_hex or "#e5383b").strip().lower()
    is_unpin = bool(unpin)
    safe_size = int(size)
    cache_key = (norm_hex, is_unpin, safe_size)
    has_gui = QGuiApplication.instance() is not None
    if has_gui and cache_key in _PIN_ICON_CACHE:
        return _PIN_ICON_CACHE[cache_key]

    pixmap = QPixmap(safe_size, safe_size)
    pixmap.fill(Qt.GlobalColor.transparent)

    color = QColor(norm_hex)
    if not color.isValid():
        color = QColor("#e5383b")

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    scale = safe_size / 24.0
    painter.scale(scale, scale)

    pen = QPen(color)
    pen.setWidthF(2.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    # سوزن پایین سنجاق
    painter.drawLine(QPointF(12.0, 17.0), QPointF(12.0, 22.0))

    # بدنه کلاسیک سنجاق (شکل هندسی تمیز با تقارن کامل)
    body = QPainterPath()
    body.moveTo(9.0, 10.76)
    body.lineTo(9.0, 4.0)
    body.lineTo(7.5, 4.0)
    body.lineTo(16.5, 4.0)
    body.lineTo(15.0, 4.0)
    body.lineTo(15.0, 10.76)
    body.lineTo(18.0, 14.5)
    body.lineTo(18.0, 17.0)
    body.lineTo(6.0, 17.0)
    body.lineTo(6.0, 14.5)
    body.closeSubpath()

    fill_color = QColor(color)
    fill_color.setAlpha(55 if not is_unpin else 25)
    painter.setBrush(fill_color)
    painter.drawPath(body)

    if is_unpin:
        slash_pen = QPen(color)
        slash_pen.setWidthF(2.2)
        slash_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(slash_pen)
        painter.drawLine(QPointF(4.0, 4.0), QPointF(20.0, 20.0))

    painter.end()
    icon = QIcon(pixmap)
    if has_gui:
        _PIN_ICON_CACHE[cache_key] = icon
    return icon


class _ElidedTextLabel(QLabel):
    """
    برچسب تک‌خطی واکنش‌گرا با `setMinimumWidth(0)` و کوتاه‌سازی هوشمند متن (`ElideRight`)
    تا عنوان‌های طولانی گفتگو هرگز باعث بریدگی زشت یا ایجاد اسکرول افقی نشوند.
    """

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._full_text = str(text or "")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._update_elided_text()

    def set_full_text(self, text: str) -> None:
        self._full_text = str(text or "")
        self._update_elided_text()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_elided_text()

    def _update_elided_text(self) -> None:
        available_w = self.width()
        if available_w <= 12:
            super().setText(self._full_text)
            return
        elided = self.fontMetrics().elidedText(
            self._full_text,
            Qt.TextElideMode.ElideRight,
            max(12, available_w - 2),
        )
        super().setText(elided)


class _PinnedSectionDivider(QWidget):
    """خط جداکننده ظریف و غیرتعاملی میان آخرین گفتگوی پین‌شده و اولین گفتگوی عادی."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        theme_palette: Optional[Dict[str, str]] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("pinnedSectionDivider")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setFixedHeight(14)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 12, 0)
        layout.setSpacing(0)

        self.line = QFrame()
        self.line.setObjectName("pinnedDividerLine")
        self.line.setFrameShape(QFrame.Shape.HLine)
        self.line.setFrameShadow(QFrame.Shadow.Plain)
        self.line.setFixedHeight(1)
        self.line.setMinimumWidth(0)
        self.line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout.addWidget(self.line)
        self.apply_theme(theme_palette=theme_palette)

    def apply_theme(
        self,
        theme_mode: Optional[str] = None,
        theme_palette: Optional[Dict[str, str]] = None,
    ) -> None:
        pal = (
            theme_palette
            if isinstance(theme_palette, dict)
            else get_theme_palette(theme_mode=theme_mode)
        )
        text_rgb = pal["text_rgb"]

        self.setStyleSheet("background: transparent; border: none;")
        self.line.setStyleSheet(
            f"background-color: rgba({text_rgb}, 0.16); border: none; max-height: 1px;"
        )


class _SidebarChatItemWidget(QWidget):
    """
    ویجت نمایش‌دهنده کارت هر گفتگو در سایدبار با پشتیبانی کامل از پین کردن گفتگوها و ساخت تنبل منو:
    - حفظ کامل نوار عمودی رنگی لبه راست (رسم‌شده توسط `ChatItemDelegate`).
    - نمایش دائمی آیکون سنجاق کوچک کنار برچسب زبان برنامه‌نویسی (بدون هم‌پوشانی با دکمه `⋮` هنگام Hover).
    - ساخت تنبل (Lazy Creation) `QMenu` صرفاً هنگام کلیک روی `⋮` یا راست‌کلیک کاربر.
    - دریافت یک‌باره پالت تم از `SidebarWidget` بدون اجرای کوئری اضافه به ازای هر کارت.
    """

    pin_requested = Signal(str)
    rename_requested = Signal(str)
    change_color_requested = Signal(str, str)
    delete_requested = Signal(str)

    def __init__(
        self,
        chat: dict,
        parent: Optional[QWidget] = None,
        theme_palette: Optional[Dict[str, str]] = None,
    ) -> None:
        super().__init__(parent)
        self.chat_id: str = str(chat["id"])
        self.language: str = str(chat.get("language", ""))
        self.title: str = str(chat.get("title", ""))
        self.is_pinned: bool = bool(chat.get("is_pinned", False))

        # منو و اکشن پین به‌صورت تنبل (Lazy) ساخته می‌شوند تا در بارگذاری لیست، QMenu اضافه ایجاد نشود
        self._menu: Optional[QMenu] = None
        self._pin_action: Optional[QAction] = None
        self._theme_palette: Optional[Dict[str, str]] = theme_palette
        self._applied_style_sig: Optional[Tuple[bool, str, str]] = None
        self._applied_badge_accent: Optional[str] = None

        self.setObjectName("sidebarChatCard")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(75)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._build_ui()
        self.apply_theme(theme_palette=theme_palette)

    def _build_ui(self) -> None:
        # حاشیه راست ۱۸ پیکسل جهت حفظ فضای امن برای نوار عمودی رنگی ChatItemDelegate
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 18, 6)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # ستون متن‌ها (ردیف بالا: زبان + نشانگر دائمی سنجاق | ردیف پایین: عنوان گفتگو)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)
        text_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self.lang_label = QLabel(self.language)
        self.lang_label.setObjectName("chatItemLabel")
        self.lang_label.setMinimumWidth(0)
        self.lang_label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.lang_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        self.lang_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        # نشانگر دائمی پین کنار برچسب زبان (دور از دکمه سه‌نقطه در سمت چپ؛ بدون تداخل در Hover)
        self.pin_badge = QLabel()
        self.pin_badge.setObjectName("chatPinBadge")
        self.pin_badge.setFixedSize(16, 16)
        self.pin_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pin_badge.setToolTip("گفتگوی پین‌شده")
        self.pin_badge.setStyleSheet("background: transparent; border: none;")
        self.pin_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.pin_badge.setVisible(self.is_pinned)

        top_row.addWidget(self.lang_label)
        top_row.addWidget(self.pin_badge)
        top_row.addStretch(1)

        self.title_label = _ElidedTextLabel(self.title)
        self.title_label.setObjectName("chatItemLabel")

        text_col.addLayout(top_row)
        text_col.addWidget(self.title_label)

        # دکمه منوی سه‌نقطه (⋮) در لبه چپ کارت (نمایش هنگام Hover)
        self.btn = QPushButton("⋮")
        self.btn.setObjectName("chatItemBtn")
        self.btn.setFixedSize(24, 24)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setToolTip("گزینه‌های گفتگو")
        self.btn.hide()
        self.btn.clicked.connect(self.show_menu)

        layout.addLayout(text_col, stretch=1)
        layout.addWidget(self.btn, alignment=Qt.AlignmentFlag.AlignVCenter)

    def ensure_menu(self) -> QMenu:
        """ساخت تنبل (Lazy) منوی راست‌کلیک/سه‌نقطه صرفاً در اولین نیاز."""
        if self._menu is not None:
            return self._menu

        menu = QMenu(self)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # ۱. اولین گزینه منو: پین کردن گفتگو / برداشتن پین (پویا بر اساس وضعیت فعلی)
        pin_text = "برداشتن پین" if self.is_pinned else "پین کردن گفتگو"
        self._pin_action = menu.addAction(pin_text)
        self._pin_action.triggered.connect(lambda checked=False: self.pin_requested.emit(self.chat_id))

        menu.addSeparator()

        # ۲. تغییر عنوان
        rename_action = menu.addAction("تغییر عنوان")
        rename_action.triggered.connect(lambda checked=False: self.rename_requested.emit(self.chat_id))

        # ۳. زیرمنوی تغییر موضوع و رنگ (با استفاده از آیکون‌های رنگی کش‌شده در ui/widgets.py)
        color_menu = menu.addMenu("تغییر موضوع و رنگ")
        color_menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        for name, hex_code in PROJECT_COLORS.items():
            act = color_menu.addAction(create_color_icon(hex_code), name)
            act.triggered.connect(
                lambda checked=False, h=hex_code: self.change_color_requested.emit(self.chat_id, h)
            )

        # ۴. حذف گفتگو
        delete_action = menu.addAction("حذف گفتگو")
        delete_action.triggered.connect(lambda checked=False: self.delete_requested.emit(self.chat_id))

        self._menu = menu
        self._sync_menu_pin_action()
        return menu

    @property
    def menu(self) -> QMenu:
        """سازگاری معکوس در صورت دسترسی مستقیم بیرونی (تنها در لحظه دسترسی منو را می‌سازد)."""
        return self.ensure_menu()

    def _sync_menu_pin_action(self) -> None:
        """همگام‌سازی متن و آیکون اکشن پین/آنپین (فقط در صورتی که منو پیش‌تر ساخته شده باشد)."""
        if self._pin_action is None:
            return

        pal = (
            self._theme_palette
            if isinstance(self._theme_palette, dict)
            else get_theme_palette()
        )
        self._pin_action.setText("برداشتن پین" if self.is_pinned else "پین کردن گفتگو")
        menu_icon_color = pal["accent"] if not self.is_pinned else pal["text"]
        self._pin_action.setIcon(_create_pin_icon(menu_icon_color, unpin=self.is_pinned, size=16))

    def set_pinned(self, pinned: bool) -> None:
        """به‌روزرسانی وضعیت پین کارت، متن/آیکون منوی سه‌نقطه (در صورت وجود) و نشانگر دائمی سنجاق."""
        self.is_pinned = bool(pinned)
        self.pin_badge.setVisible(self.is_pinned)
        self.apply_theme(theme_palette=self._theme_palette)

    def update_text(self, language: str, title: str) -> None:
        """به‌روزرسانی زبان و عنوان نمایشی کارت (سازگار با متد قبلی)."""
        self.language = str(language or "")
        self.title = str(title or "")
        self.lang_label.setText(self.language)
        self.title_label.set_full_text(self.title)

    def apply_theme(
        self,
        theme_mode: Optional[str] = None,
        theme_palette: Optional[Dict[str, str]] = None,
    ) -> None:
        """هماهنگ‌سازی رنگ آیکون سنجاق، آیکون منو (در صورت ساخته‌شدن) و استایل کارت با پالت تم فعال."""
        pal = (
            theme_palette
            if isinstance(theme_palette, dict)
            else get_theme_palette(theme_mode=theme_mode)
        )
        self._theme_palette = pal
        resolved_mode = pal["theme_mode"]
        accent_hex = pal["accent"]
        accent_rgb = pal["accent_rgb"]

        # رسم/تنظیم آیکون سنجاق دائمی صرفاً روی کارت‌های پین‌شده (با آیکون کش‌شده)
        if self.is_pinned and self._applied_badge_accent != accent_hex:
            badge_icon = _create_pin_icon(accent_hex, unpin=False, size=14)
            self.pin_badge.setPixmap(badge_icon.pixmap(14, 14))
            self._applied_badge_accent = accent_hex

        # به‌روزرسانی آیکون منو فقط در صورت ساخته شدن قبلی منو
        self._sync_menu_pin_action()

        # استایل ظریف برای کارت‌های پین‌شده و جلوگیری از setStyleSheet تکراری در صورت عدم تغییر وضعیت
        style_sig = (True, resolved_mode, accent_rgb) if self.is_pinned else (False, "", "")
        if style_sig != self._applied_style_sig:
            if self.is_pinned:
                bg_alpha = "0.08" if resolved_mode == "dark" else "0.06"
                border_alpha = "0.22" if resolved_mode == "dark" else "0.18"
                self.setStyleSheet(f"""
                    QWidget#sidebarChatCard {{
                        background-color: rgba({accent_rgb}, {bg_alpha});
                        border: 1px solid rgba({accent_rgb}, {border_alpha});
                        border-radius: 6px;
                        margin: 3px 2px;
                    }}
                """)
            else:
                self.setStyleSheet("""
                    QWidget#sidebarChatCard {
                        background-color: transparent;
                        border: 1px solid transparent;
                        border-radius: 6px;
                        margin: 3px 2px;
                    }
                """)
            self._applied_style_sig = style_sig

    def show_menu_at(self, global_pos: QPoint) -> None:
        """نمایش منوی کارت در مختصات سراسری مشخص (ایمن در برابر سیگنال clicked(bool))."""
        menu = self.ensure_menu()
        self._sync_menu_pin_action()
        menu.exec(global_pos)

    def show_menu(self) -> None:
        """نمایش منوی کارت دقیقاً زیر دکمه سه‌نقطه (`⋮`)."""
        pos = self.btn.mapToGlobal(self.btn.rect().bottomLeft())
        self.show_menu_at(pos)

    def enterEvent(self, event) -> None:
        self.btn.show()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.btn.hide()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        event.ignore()
        super().mousePressEvent(event)


class SidebarWidget(QWidget):
    # سیگنال‌های خروجی برای ارتباط با رهبر ارکستر (main.py)
    chat_selected = Signal(dict)       # وقتی چتی از لیست انتخاب می‌شود
    new_chat_requested = Signal()      # وقتی دکمه چت جدید فشرده می‌شود
    chat_deleted = Signal(str)         # وقتی چتی حذف می‌شود (تا اگر باز بود، پنل چت پاک شود)
    pin_chat_requested = Signal(str)   # وقتی کاربر از منوی سه‌نقطه درخواست پین/آنپین گفتگو می‌دهد
    search_requested = Signal()        # وقتی کاربر روی دکمه آیکون ذره‌بین جستجو کلیک می‌کند
    chat_renamed = Signal(str, str)        # (chat_id, new_title) پس از تغییر عنوان دستی در سایدبار
    chat_color_changed = Signal(str, str)  # (chat_id, new_color_hex) پس از تغییر رنگ دستی در سایدبار

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMaximumWidth(450)

        # حافظه داخلی برای نگهداری چت‌ها جهت مرتب‌سازی سریع بدون درگیر کردن دیتابیس
        self.chats = storage.load_chats()
        self.current_sort_mode = "time"
        self.time_descending = True

        # واکشی یک‌باره پالت تم در استارتاپ و حذف دوباره‌کاری apply_theme روی کارت‌ها
        self._current_palette: Dict[str, str] = get_theme_palette()

        self._build_ui()
        self._update_toolbar_icons(self._current_palette["theme_mode"])
        self.refresh_list(theme_palette=self._current_palette)

    def _update_toolbar_icons(self, resolved_mode: str) -> None:
        """به‌روزرسانی آیکون ۴ دکمه نوار ابزار بالای سایدبار (ذره‌بین و مرتب‌سازی سه‌گانه)."""
        if hasattr(self, "btn_search"):
            self.btn_search.setIcon(_create_search_icon(resolved_mode, size=18))
        self.btn_sort_lang.setIcon(get_theme_icon("Code.svg", resolved_mode))
        self.btn_sort_color.setIcon(get_theme_icon("Color.svg", resolved_mode))
        self.btn_sort_time.setIcon(get_theme_icon("Clock.svg", resolved_mode))

    def update_icons(self, theme_mode: str) -> None:
        """
        به‌روزرسانی رنگ آیکون ذره‌بین، آیکون‌های مرتب‌سازی، آیکون‌های سنجاق کارت‌ها و خط جداکننده
        با دقیقاً یک بار واکشی `get_theme_palette` و توزیع آن به تمامی ویجت‌های لیست.
        """
        palette = get_theme_palette(theme_mode=theme_mode)
        self._current_palette = palette
        resolved_mode = palette["theme_mode"]

        self._update_toolbar_icons(resolved_mode)

        if hasattr(self, "history_list"):
            for i in range(self.history_list.count()):
                item = self.history_list.item(i)
                if item is None:
                    continue
                widget = self.history_list.itemWidget(item)
                if isinstance(widget, (_SidebarChatItemWidget, _PinnedSectionDivider)):
                    widget.apply_theme(resolved_mode, theme_palette=palette)
                elif widget is not None and hasattr(widget, "apply_theme"):
                    widget.apply_theme(resolved_mode)

    def _make_label(self, text: str, object_name: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(object_name)
        label.setAlignment(RIGHT)
        return label

    def _make_sort_button(self, tooltip: str, slot) -> QPushButton:
        """ساخت دکمه آیکونی استاندارد برای نوار ابزار بالای فهرست گفتگوها"""
        btn = QPushButton()
        btn.setObjectName("sortBtn")
        btn.setToolTip(tooltip)
        btn.setFixedSize(28, 28)
        btn.setIconSize(QSize(18, 18))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _build_ui(self) -> None:
        # ساختار کلی سایدبار
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        top_layout = QVBoxLayout()
        top_layout.setContentsMargins(10, 0, 10, 0)
        top_layout.setSpacing(10)

        self.new_chat_btn = QPushButton("+ گفتگوی جدید")
        self.new_chat_btn.setObjectName("newChatBtn")
        self.new_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_chat_btn.clicked.connect(self.new_chat_requested.emit)
        top_layout.addWidget(self.new_chat_btn)

        # نوار ابزار بالای لیست گفتگوها: دکمه جستجو (ذره‌بین) در سمت راست + دکمه‌های مرتب‌سازی در سمت چپ
        history_header_layout = QHBoxLayout()
        history_header_layout.setContentsMargins(0, 0, 0, 0)
        history_header_layout.setSpacing(6)

        self.btn_search = self._make_sort_button("جستجو در گفتگوها (Ctrl+K)", self.search_requested.emit)
        self.btn_sort_lang = self._make_sort_button("مرتب‌سازی بر اساس زبان برنامه‌نویسی", self.sort_by_language)
        self.btn_sort_color = self._make_sort_button("مرتب‌سازی بر اساس موضوع پروژه", self.sort_by_color)
        self.btn_sort_time = self._make_sort_button("مرتب‌سازی بر اساس زمان", self.sort_by_time)

        history_header_layout.addWidget(self.btn_search)
        history_header_layout.addStretch(1)
        history_header_layout.addWidget(self.btn_sort_lang)
        history_header_layout.addWidget(self.btn_sort_color)
        history_header_layout.addWidget(self.btn_sort_time)
        top_layout.addLayout(history_header_layout)

        layout.addLayout(top_layout)

        list_layout = QVBoxLayout()
        list_layout.setContentsMargins(0, 0, 0, 0)

        self.history_list = QListWidget()
        self.history_list.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.history_list.setItemDelegate(ChatItemDelegate(self.history_list))
        self.history_list.itemClicked.connect(self._on_item_clicked)

        self.history_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.history_list.customContextMenuRequested.connect(self._on_context_menu)

        list_layout.addWidget(self.history_list)

        layout.addLayout(list_layout, stretch=1)

    def _update_sort_buttons_ui(self) -> None:
        for btn, mode in [
            (self.btn_sort_time, "time"),
            (self.btn_sort_color, "color"),
            (self.btn_sort_lang, "language"),
        ]:
            btn.setProperty("active", str(self.current_sort_mode == mode).lower())
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def sort_by_time(self) -> None:
        if self.current_sort_mode == "time":
            self.time_descending = not self.time_descending
        else:
            self.current_sort_mode = "time"
            self.time_descending = True
        self.refresh_list()

    def sort_by_color(self) -> None:
        self.current_sort_mode = "color"
        self.refresh_list()

    def sort_by_language(self) -> None:
        self.current_sort_mode = "language"
        self.refresh_list()

    def get_selected_chat_id(self) -> Optional[str]:
        """برگرداندن شناسه گفتگوی انتخاب‌شده فعلی در لیست (در صورت وجود)."""
        current_item = self.history_list.currentItem()
        if current_item is None:
            return None
        cid = current_item.data(Qt.ItemDataRole.UserRole)
        return str(cid) if cid else None

    @staticmethod
    def _chat_activity_timestamp(chat: dict) -> str:
        """استخراج زمان آخرین فعالیت گفتگو (`updated_at` با پشتیبان `created_at`) هم‌تراز با SQLite."""
        return str(chat.get("updated_at") or chat.get("created_at") or "")

    def _sort_chat_groups(self) -> tuple[list[dict], list[dict]]:
        """
        جداسازی گفتگوها به دو گروه `pinned` و `unpinned` و مرتب‌سازی هر گروه مطابق
        معیار فعال کاربر تا گفتگوهای پین‌شده در تمام حالت‌های مرتب‌سازی در بالای فهرست بمانند.
        """
        pinned_chats = [c for c in self.chats if bool(c.get("is_pinned", False))]
        unpinned_chats = [c for c in self.chats if not bool(c.get("is_pinned", False))]

        if self.current_sort_mode == "time":
            pinned_chats.sort(
                key=lambda c: (str(c.get("pinned_at") or ""), self._chat_activity_timestamp(c)),
                reverse=self.time_descending,
            )
            unpinned_chats.sort(
                key=self._chat_activity_timestamp,
                reverse=self.time_descending,
            )
        else:
            # ابتدا مرتب‌سازی ثانویه بر اساس جدیدترین زمان فعالیت/پین، سپس مرتب‌سازی پایدار بر اساس معیار انتخابی
            pinned_chats.sort(
                key=lambda c: (str(c.get("pinned_at") or ""), self._chat_activity_timestamp(c)),
                reverse=True,
            )
            unpinned_chats.sort(
                key=self._chat_activity_timestamp,
                reverse=True,
            )

            if self.current_sort_mode == "color":
                pinned_chats.sort(key=lambda c: str(c.get("color") or "#808080"))
                unpinned_chats.sort(key=lambda c: str(c.get("color") or "#808080"))
            elif self.current_sort_mode == "language":
                pinned_chats.sort(key=lambda c: str(c.get("language") or "").lower())
                unpinned_chats.sort(key=lambda c: str(c.get("language") or "").lower())

        return pinned_chats, unpinned_chats

    def reload_chats(self, select_chat_id: Optional[str] = None) -> None:
        """
        واکشی مجدد لیست گفتگوها از دیتابیس SQLite و بازچینی لیست سایدبار
        بدون ایجاد تغییر یا اختلال در محتوای گفتگوی فعال.
        """
        target_id = select_chat_id if select_chat_id is not None else self.get_selected_chat_id()
        self.chats = storage.load_chats()
        self.refresh_list(select_chat_id=target_id)

    def refresh_list(
        self,
        select_chat_id: Optional[str] = None,
        theme_palette: Optional[Dict[str, str]] = None,
    ) -> None:
        # حفظ انتخاب فعلی هنگام بازچینی (مگر اینکه شناسه مشخصی ارسال شده باشد)
        preserved_id = select_chat_id if select_chat_id is not None else self.get_selected_chat_id()

        palette = (
            theme_palette
            if isinstance(theme_palette, dict)
            else get_theme_palette()
        )
        self._current_palette = palette

        pinned_chats, unpinned_chats = self._sort_chat_groups()
        self._update_sort_buttons_ui()

        # غیرفعال‌سازی موقت بازنقاشی حین بازسازی دسته‌ای لیست برای حذف لگ و فریم‌های میانی
        self.history_list.setUpdatesEnabled(False)
        try:
            self.history_list.clear()

            for chat in pinned_chats:
                self._create_list_item(chat, theme_palette=palette)

            # نمایش خط جداکننده ظریف فقط زمانی که هم گفتگوی پین‌شده و هم گفتگوی عادی وجود داشته باشد
            if pinned_chats and unpinned_chats:
                self._add_pinned_divider_item(theme_palette=palette)

            for chat in unpinned_chats:
                self._create_list_item(chat, theme_palette=palette)

            if preserved_id:
                self.select_chat(preserved_id)
        finally:
            self.history_list.setUpdatesEnabled(True)

    def _add_pinned_divider_item(
        self,
        theme_palette: Optional[Dict[str, str]] = None,
    ) -> QListWidgetItem:
        """افزودن ردیف غیرقابل انتخابِ خط جداکننده میان بخش پین‌شده‌ها و گفتگوهای عادی."""
        divider_item = QListWidgetItem()
        divider_item.setFlags(Qt.ItemFlag.NoItemFlags)
        divider_item.setData(Qt.ItemDataRole.UserRole, None)
        divider_item.setData(int(Qt.ItemDataRole.UserRole) + 1, None)
        divider_item.setData(_DIVIDER_ITEM_ROLE, _DIVIDER_MARKER)
        divider_item.setSizeHint(QSize(0, 14))

        pal = theme_palette if isinstance(theme_palette, dict) else self._current_palette
        divider_widget = _PinnedSectionDivider(self.history_list, theme_palette=pal)
        self.history_list.addItem(divider_item)
        self.history_list.setItemWidget(divider_item, divider_widget)
        return divider_item

    def _cleanup_orphaned_divider(self) -> None:
        """حذف خط جداکننده در صورتی که پس از حذف یک گفتگو، یکی از دو گروه پین‌شده یا عادی خالی شده باشد."""
        count = self.history_list.count()
        for i in range(count - 1, -1, -1):
            item = self.history_list.item(i)
            if item is not None and item.data(_DIVIDER_ITEM_ROLE) == _DIVIDER_MARKER:
                if i == 0 or i == count - 1:
                    widget = self.history_list.itemWidget(item)
                    self.history_list.takeItem(i)
                    if widget is not None:
                        widget.deleteLater()

    def _create_list_item(
        self,
        chat: dict,
        insert_at_top: bool = False,
        theme_palette: Optional[Dict[str, str]] = None,
    ) -> QListWidgetItem:
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, chat["id"])
        item.setData(int(Qt.ItemDataRole.UserRole) + 1, chat.get("color", "#808080"))

        pal = theme_palette if isinstance(theme_palette, dict) else self._current_palette
        widget = _SidebarChatItemWidget(chat, theme_palette=pal)
        widget.pin_requested.connect(self.pin_chat_requested.emit)
        widget.rename_requested.connect(self.rename_chat)
        widget.change_color_requested.connect(self.change_chat_color)
        widget.delete_requested.connect(self.delete_chat)

        item.setSizeHint(QSize(0, 75))

        if insert_at_top:
            self.history_list.insertItem(0, item)
        else:
            self.history_list.addItem(item)

        self.history_list.setItemWidget(item, widget)
        return item

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        """
        واکشی آخرین وضعیت چت از دیتابیس هنگام کلیک روی آیتم.
        این کار تضمین می‌کند پیام‌ها و مستنداتی که در پس‌زمینه (Multi-Session) ذخیره شده‌اند
        همیشه به درستی نمایش داده شوند و حافظه داخلی نیز همگام بماند.
        """
        chat_id = item.data(Qt.ItemDataRole.UserRole)
        if not chat_id:
            return

        fresh_chat = storage.get_chat_by_id(chat_id)

        if fresh_chat:
            # به‌روزرسانی نسخه موجود در حافظه داخلی سایدبار
            for i, c in enumerate(self.chats):
                if c["id"] == chat_id:
                    self.chats[i] = fresh_chat
                    break
            self.chat_selected.emit(fresh_chat)
        else:
            # پشتیبان در صورت عدم دسترسی موقت
            chat = next((c for c in self.chats if c["id"] == chat_id), None)
            if chat:
                self.chat_selected.emit(chat)

    def _on_context_menu(self, pos: QPoint) -> None:
        """باز کردن تنبل منوی کارت هنگام راست‌کلیک بدون دسترسی پیش‌دستانه به property `menu`."""
        item = self.history_list.itemAt(pos)
        if item is None or not item.data(Qt.ItemDataRole.UserRole):
            return

        widget = self.history_list.itemWidget(item)
        if isinstance(widget, _SidebarChatItemWidget):
            widget.show_menu_at(self.history_list.mapToGlobal(pos))

    def rename_chat(self, chat_id: str) -> None:
        fresh_chat = storage.get_chat_by_id(chat_id)
        chat = fresh_chat if fresh_chat else next((c for c in self.chats if c["id"] == chat_id), None)
        if not chat:
            return

        dialog = QInputDialog(self)
        dialog.setWindowTitle("تغییر عنوان")
        dialog.setLabelText("عنوان جدید گفتگو را وارد کنید (حداکثر ۳۰ کاراکتر):")
        dialog.setTextValue(chat["title"])
        dialog.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        line_edit = dialog.findChild(QLineEdit)
        if line_edit:
            line_edit.setMaxLength(30)

        if dialog.exec() == QInputDialog.DialogCode.Accepted:
            new_title = dialog.textValue().strip()
            if new_title:
                chat["title"] = new_title
                try:
                    storage.update_chat(chat, touch_updated_at=False)
                except TypeError:
                    storage.update_chat(chat)

                for i, c in enumerate(self.chats):
                    if c["id"] == chat_id:
                        self.chats[i]["title"] = new_title
                        break

                item = self._find_list_item(chat_id)
                if item:
                    widget = self.history_list.itemWidget(item)
                    if isinstance(widget, _SidebarChatItemWidget):
                        widget.update_text(chat["language"], new_title)

                self.chat_renamed.emit(str(chat_id), new_title)

    def change_chat_color(self, chat_id: str, new_color_hex: str) -> None:
        """ذخیره و اعمال رنگ انتخاب‌شده از زیرمنو"""
        fresh_chat = storage.get_chat_by_id(chat_id)
        chat = fresh_chat if fresh_chat else next((c for c in self.chats if c["id"] == chat_id), None)
        if not chat:
            return

        chat["color"] = new_color_hex
        try:
            storage.update_chat(chat, touch_updated_at=False)
        except TypeError:
            storage.update_chat(chat)

        for i, c in enumerate(self.chats):
            if c["id"] == chat_id:
                self.chats[i]["color"] = new_color_hex
                break

        item = self._find_list_item(chat_id)
        if item:
            item.setData(int(Qt.ItemDataRole.UserRole) + 1, new_color_hex)

        if self.current_sort_mode == "color":
            self.refresh_list()

        self.chat_color_changed.emit(str(chat_id), new_color_hex)

    def remove_chat_item(self, chat_id: str) -> None:
        """
        حذف بصری و آنی یک آیتم از لیست سایدبار و حافظه داخلی (مخصوص گفتگوهای خالی و رهاشده).
        با استفاده از takeItem و deleteLater فقط ویجت متناظر حذف می‌شود تا کل لیست بازسازی نشود
        و وضعیت انتخاب سایر آیتم‌ها دست‌نخورده باقی بماند.
        """
        if not chat_id:
            return

        # ۱. حذف از حافظه داخلی سایدبار
        self.chats = [c for c in self.chats if c.get("id") != chat_id]

        # ۲. پیمایش آیتم‌های QListWidget و حذف ایمن ویجت متناظر
        for i in range(self.history_list.count()):
            item = self.history_list.item(i)
            if item and item.data(Qt.ItemDataRole.UserRole) == chat_id:
                widget = self.history_list.itemWidget(item)
                self.history_list.takeItem(i)
                if widget is not None:
                    widget.deleteLater()
                break

        # ۳. حذف خط جداکننده اگر پس از حذف این گفتگو یکی از بخش‌ها خالی شده باشد
        self._cleanup_orphaned_divider()

    def delete_chat(self, chat_id: str) -> None:
        storage.delete_chat(chat_id)
        self.remove_chat_item(chat_id)
        self.chat_deleted.emit(chat_id)

    def _find_list_item(self, chat_id: str) -> Optional[QListWidgetItem]:
        for i in range(self.history_list.count()):
            item = self.history_list.item(i)
            if item and item.data(Qt.ItemDataRole.UserRole) == chat_id:
                return item
        return None

    def add_new_chat(self, chat_dict: dict) -> None:
        """
        افزودن گفتگوی تازه ایجادشده به حافظه داخلی و بازچینی لیست به‌گونه‌ای که گفتگوهای پین‌شده
        همواره در بالای فهرست و بالای خط جداکننده باقی بمانند و گفتگوی جدید انتخاب شود.
        """
        chat_id = chat_dict.get("id")
        if chat_id and self._find_list_item(chat_id) is not None:
            self.select_chat(chat_id)
            return

        self.chats.append(chat_dict)
        self.refresh_list(select_chat_id=chat_id)

    def update_chat_metadata(
        self,
        chat_id: str,
        title: Optional[str] = None,
        color_hex: Optional[str] = None,
        is_pinned: Optional[bool] = None,
        pinned_at: Optional[str] = None,
        updated_at: Optional[str] = None,
    ) -> None:
        for chat in self.chats:
            if chat["id"] == chat_id:
                if title:
                    chat["title"] = title
                if color_hex:
                    chat["color"] = color_hex
                if is_pinned is not None:
                    chat["is_pinned"] = bool(is_pinned)
                    chat["pinned_at"] = pinned_at if chat["is_pinned"] else None
                if updated_at:
                    chat["updated_at"] = str(updated_at)
                break

        if is_pinned is not None or (updated_at and self.current_sort_mode == "time"):
            self.refresh_list()
            return

        item = self._find_list_item(chat_id)
        if item:
            if color_hex:
                item.setData(int(Qt.ItemDataRole.UserRole) + 1, color_hex)
            if title:
                widget = self.history_list.itemWidget(item)
                if isinstance(widget, _SidebarChatItemWidget):
                    lang = next((c["language"] for c in self.chats if c["id"] == chat_id), "")
                    widget.update_text(lang, title)

    def select_chat(self, chat_id: str) -> None:
        item = self._find_list_item(chat_id)
        if item:
            self.history_list.blockSignals(True)
            try:
                self.history_list.setCurrentItem(item)
            finally:
                self.history_list.blockSignals(False)

    def select_and_scroll_to_chat(self, chat_id: str) -> bool:
        """
        انتخاب بصری (Highlight) و اسکرول خودکار فهرست سایدبار تا نمایش کارت گفتگوی هدف.
        در صورتی که گفتگو به هر دلیل در لیست فعلی نبود، ابتدا فهرست را از دیتابیس بازآوری می‌کند.
        """
        clean_id = str(chat_id or "").strip()
        if not clean_id:
            return False

        item = self._find_list_item(clean_id)
        if item is None:
            self.reload_chats(select_chat_id=clean_id)
            item = self._find_list_item(clean_id)

        if item is None:
            return False

        self.history_list.blockSignals(True)
        try:
            self.history_list.setCurrentItem(item)
        finally:
            self.history_list.blockSignals(False)

        self.history_list.scrollToItem(
            item,
            QAbstractItemView.ScrollHint.PositionAtCenter,
        )
        return True

    def deselect_all(self) -> None:
        """پاک کردن قطعی هم‌زمان انتخاب بصری و `currentItem` بدون انتشار سیگنال ناخواسته."""
        self.history_list.blockSignals(True)
        try:
            self.history_list.clearSelection()
            self.history_list.setCurrentItem(None)
        finally:
            self.history_list.blockSignals(False)


# نام معادل برای سازگاری کامل با مستندات فنی (SidebarPanel / SidebarWidget)
SidebarPanel = SidebarWidget

__all__ = [
    "clear_sidebar_icon_caches",
    "SidebarWidget",
    "SidebarPanel",
]