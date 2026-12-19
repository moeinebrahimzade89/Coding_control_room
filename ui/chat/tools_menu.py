"""
لایه رابط کاربری (Presentation Layer) - منوی شناور توسعه‌پذیر ابزارهای گفتگو
(مسیر: ui/chat/tools_menu.py)

مسئولیت‌ها:
۱. پیاده‌سازی منوی شناور `ChatToolsPopover` (مبتنی بر `Qt.WindowType.Popup` با قاب شفاف،
   کارت گرد `QFrame#toolsPopoverCard` به عرض ۲۷۰ پیکسل و سایه نرم `QGraphicsDropShadowEffect`).
۲. معماری رجیستری‌محور و توسعه‌پذیر جهت افزودن تک‌خطی ابزارها و قابلیت‌های آینده:
   - `add_action_item(...)`: ردیف عملیاتی (آیکون، عنوان، زیرنویس) که با کلیک، منو را می‌بندد و عملیات را اجرا می‌کند.
   - `add_toggle_item(...)`: ردیف دوحالته دارای سوییچ کپسولی (`toolsToggleSwitch`) که با کلیک روی ردیف یا سوییچ
     بدون بستن منو وضعیت را تغییر می‌دهد.
   - `add_section_header(...)` و `add_separator()`: تفکیک تمیز بخش «عملیات» از «قابلیت‌های گفتگو».
۳. موقعیت‌یابی هوشمند `show_above(anchor)` / `toggle_above(anchor)` در فاصله ۸ پیکسلی بالای دکمه `+`
   با محدودسازی خودکار به `screen.availableGeometry()` در هر دو حالت «گفتگوی جدید» و «گفتگوی فعال».
۴. گارد ۱۸۰ میلی‌ثانیه‌ای در `hideEvent` برای جلوگیری از باز شدن مجدد منو هنگام کلیک روی دکمه `+` برای بستن آن.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui.chat.styles import build_tools_popover_stylesheet, get_chat_theme_tokens


# ===================================================================
# ۱. سوییچ کپسولی برداری استاندارد Qt 6 (_CapsuleToggleSwitch)
# ===================================================================

class _CapsuleToggleSwitch(QPushButton):
    """
    دکمه سوییچ کپسولی دوحالته (objectName='toolsToggleSwitch') با رسم برداری نرم و Anti-aliased.
    سازگار ۱۰۰٪ با رابط `QPushButton` (`isChecked()`، `setChecked()`، `setEnabled()`، `clicked`).
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        active_color: str = "#e5383b",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toolsToggleSwitch")
        self.setCheckable(True)
        self.setFixedSize(38, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._active_color: QColor = QColor(active_color)
        self._off_track_color: QColor = QColor(241, 241, 241, 46)
        self._off_border_color: QColor = QColor(241, 241, 241, 78)
        self._thumb_color: QColor = QColor("#ffffff")
        self._disabled_track_color: QColor = QColor(154, 154, 165, 34)
        self._disabled_thumb_color: QColor = QColor(154, 154, 165, 130)

    def set_visual_colors(
        self,
        *,
        active_color: Optional[str] = None,
        tokens: Optional[Dict[str, str]] = None,
    ) -> None:
        """به‌روزرسانی رنگ‌های سوییچ متناسب با تم فعال و رنگ اختصاصی هر قابلیت."""
        if active_color:
            parsed = QColor(active_color)
            if parsed.isValid():
                self._active_color = parsed

        t = tokens if isinstance(tokens, dict) else get_chat_theme_tokens()
        is_dark = t.get("theme_mode", "dark") == "dark"
        if is_dark:
            self._off_track_color = QColor(241, 241, 241, 44)
            self._off_border_color = QColor(241, 241, 241, 74)
            self._disabled_track_color = QColor(154, 154, 165, 28)
            self._disabled_thumb_color = QColor(154, 154, 165, 115)
        else:
            self._off_track_color = QColor(31, 41, 55, 36)
            self._off_border_color = QColor(31, 41, 55, 68)
            self._disabled_track_color = QColor(107, 114, 128, 30)
            self._disabled_thumb_color = QColor(107, 114, 128, 120)

        self.update()

    def setChecked(self, checked: bool) -> None:
        super().setChecked(bool(checked))
        self.update()

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(bool(enabled))
        self.setCursor(
            Qt.CursorShape.PointingHandCursor
            if bool(enabled)
            else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def paintEvent(self, event) -> None:
        _ = event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        radius = (h - 2.0) / 2.0
        track_rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)

        is_enabled = self.isEnabled()
        is_checked = self.isChecked() and is_enabled

        if not is_enabled:
            painter.setPen(QPen(self._off_border_color, 1.0))
            painter.setBrush(self._disabled_track_color)
        elif is_checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._active_color)
        else:
            painter.setPen(QPen(self._off_border_color, 1.0))
            painter.setBrush(self._off_track_color)

        painter.drawRoundedRect(track_rect, radius, radius)

        # دایره لغزان داخل سوییچ (راست = روشن، چپ = خاموش)
        thumb_d = h - 6.0
        thumb_y = 3.0
        thumb_x = (w - thumb_d - 3.0) if is_checked else 3.0

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._thumb_color if is_enabled else self._disabled_thumb_color)
        painter.drawEllipse(QRectF(thumb_x, thumb_y, thumb_d, thumb_d))
        painter.end()


# ===================================================================
# ۲. ویجت‌های ردیف اکشن و ردیف سوییچ درون منوی شناور
# ===================================================================

def _repolish_widget(widget: QWidget) -> None:
    """به‌روزرسانی فوری QSS پس از تغییر ویژگی‌های پویا (Dynamic Properties)."""
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


class _ActionRowButton(QPushButton):
    """ردیف دکمه‌ای شامل آیکون، عنوان و زیرنویس کوتاه برای اکشن‌های منو."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        icon: Optional[QIcon] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toolsActionRow")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(48)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        row_layout = QHBoxLayout(self)
        row_layout.setContentsMargins(10, 7, 10, 7)
        row_layout.setSpacing(10)

        self.icon_box = QLabel(self)
        self.icon_box.setObjectName("toolsRowIconBox")
        self.icon_box.setProperty("active", "false")
        self.icon_box.setFixedSize(32, 32)
        self.icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("toolsRowTitle")
        self.title_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setObjectName("toolsRowSubtitle")
        self.subtitle_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        self.subtitle_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.subtitle_label.setVisible(bool(subtitle))

        text_col.addWidget(self.title_label)
        text_col.addWidget(self.subtitle_label)

        row_layout.addWidget(self.icon_box, alignment=Qt.AlignmentFlag.AlignVCenter)
        row_layout.addLayout(text_col, stretch=1)

        if icon is not None:
            self.set_row_icon(icon)

    def set_row_icon(self, icon: Optional[QIcon]) -> None:
        if icon is not None and not icon.isNull():
            self.icon_box.setPixmap(icon.pixmap(18, 18))
        else:
            self.icon_box.clear()

    def set_row_subtitle(self, subtitle: str) -> None:
        text = str(subtitle or "")
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))


class _ToggleRowFrame(QFrame):
    """ردیف دوحالته دارای آیکون، عنوان، زیرنویس وضعیت و سوییچ کپسولی بدون بستن منو هنگام کلیک."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        icon: Optional[QIcon] = None,
        active_color: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toolsToggleRow")
        self.setProperty("disabledRow", "false")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(50)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        row_layout = QHBoxLayout(self)
        row_layout.setContentsMargins(10, 7, 10, 7)
        row_layout.setSpacing(10)

        self.icon_box = QLabel(self)
        self.icon_box.setObjectName("toolsRowIconBox")
        self.icon_box.setProperty("active", "false")
        self.icon_box.setFixedSize(32, 32)
        self.icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("toolsRowTitle")
        self.title_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setObjectName("toolsRowSubtitle")
        self.subtitle_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        self.subtitle_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.subtitle_label.setVisible(bool(subtitle))

        text_col.addWidget(self.title_label)
        text_col.addWidget(self.subtitle_label)

        self.switch = _CapsuleToggleSwitch(self, active_color=active_color or "#e5383b")

        row_layout.addWidget(self.icon_box, alignment=Qt.AlignmentFlag.AlignVCenter)
        row_layout.addLayout(text_col, stretch=1)
        row_layout.addWidget(self.switch, alignment=Qt.AlignmentFlag.AlignVCenter)

        if icon is not None:
            self.set_row_icon(icon)

    def set_row_icon(self, icon: Optional[QIcon]) -> None:
        if icon is not None and not icon.isNull():
            self.icon_box.setPixmap(icon.pixmap(18, 18))
        else:
            self.icon_box.clear()

    def set_row_subtitle(self, subtitle: str) -> None:
        text = str(subtitle or "")
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    def set_visual_state(
        self,
        *,
        is_active: bool,
        is_enabled: bool = True,
        active_color: Optional[str] = None,
        tokens: Optional[Dict[str, str]] = None,
    ) -> None:
        disabled_val = "false" if is_enabled else "true"
        if self.property("disabledRow") != disabled_val:
            self.setProperty("disabledRow", disabled_val)
            _repolish_widget(self)

        self.setCursor(
            Qt.CursorShape.PointingHandCursor if is_enabled else Qt.CursorShape.ArrowCursor
        )

        icon_active_val = "true" if (is_active and is_enabled) else "false"
        if self.icon_box.property("active") != icon_active_val:
            self.icon_box.setProperty("active", icon_active_val)
            _repolish_widget(self.icon_box)

        self.switch.set_visual_colors(active_color=active_color, tokens=tokens)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        # کلیک روی هر نقطه از ردیف (خارج از خود سوییچ) وضعیت سوییچ را تغییر می‌دهد و منو را نمی‌بندد
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
            and self.switch.isEnabled()
        ):
            self.switch.click()
            event.accept()
            return
        super().mouseReleaseEvent(event)


@dataclass
class _RegisteredItem:
    """نگهدارنده داخلی اطلاعات یک آیتم ثبت‌شده در رجیستری منوی شناور."""

    item_id: str
    kind: str  # "action" | "toggle"
    row_widget: QWidget
    control_btn: QPushButton
    active_color: Optional[str] = None


# ===================================================================
# ۳. کلاس اصلی منوی شناور ابزارهای گفتگو (ChatToolsPopover)
# ===================================================================

class ChatToolsPopover(QFrame):
    """
    منوی شناور رجیستری‌محور و توسعه‌پذیر بالای دکمه `+` در کادر تایپ گفتگو.
    افزودن ابزارها یا قابلیت‌های آینده (مانند جستجوی وب، اجرای کد، انتخاب پرسونا و...)
    تنها با یک خط فراخوانی `add_action_item` یا `add_toggle_item` انجام می‌شود.
    """

    closed = Signal()

    CARD_WIDTH: int = 270
    SHADOW_MARGIN_X: int = 14
    SHADOW_MARGIN_TOP: int = 10
    SHADOW_MARGIN_BOTTOM: int = 16
    ANCHOR_GAP_PX: int = 8
    REOPEN_GUARD_SECONDS: float = 0.18

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint,
        )
        self.setObjectName("toolsPopoverRoot")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        self._items: Dict[str, _RegisteredItem] = {}
        self._last_hidden_ts: float = 0.0
        self._tokens: Dict[str, str] = get_chat_theme_tokens()

        self._build_ui()
        self.apply_theme(self._tokens)

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(
            self.SHADOW_MARGIN_X,
            self.SHADOW_MARGIN_TOP,
            self.SHADOW_MARGIN_X,
            self.SHADOW_MARGIN_BOTTOM,
        )
        outer_layout.setSpacing(0)

        self.card = QFrame(self)
        self.card.setObjectName("toolsPopoverCard")
        self.card.setFixedWidth(self.CARD_WIDTH)
        self.card.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # سایه نرم مطابق استاندارد ظاهری منوهای شناور مدرن
        self._shadow = QGraphicsDropShadowEffect(self.card)
        self._shadow.setBlurRadius(24)
        self._shadow.setOffset(0, 6)
        self._shadow.setColor(QColor(0, 0, 0, 115))
        self.card.setGraphicsEffect(self._shadow)

        self._card_layout = QVBoxLayout(self.card)
        self._card_layout.setContentsMargins(8, 8, 8, 8)
        self._card_layout.setSpacing(4)

        outer_layout.addWidget(self.card)

    # ---------------------------------------------------------------
    # رابط رجیستری‌محور برای افزودن بخش‌ها، اکشن‌ها و سوییچ‌ها
    # ---------------------------------------------------------------

    def add_section_header(self, title: str) -> QLabel:
        """افزودن تیتر ظریف برای گروه‌بندی منطقی آیتم‌های منو (مانند «عملیات» یا «قابلیت‌های گفتگو»)."""
        lbl = QLabel(str(title or ""), self.card)
        lbl.setObjectName("toolsSectionHeader")
        lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        self._card_layout.addWidget(lbl)
        return lbl

    def add_separator(self) -> QFrame:
        """افزودن خط جداکننده افقی ظریف میان بخش‌های منو."""
        sep = QFrame(self.card)
        sep.setObjectName("toolsMenuSeparator")
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Plain)
        sep.setFixedHeight(1)
        self._card_layout.addWidget(sep)
        return sep

    def add_action_item(
        self,
        item_id: str,
        title: str,
        subtitle: str = "",
        icon: Optional[QIcon] = None,
        on_clicked: Optional[Callable[[], None]] = None,
    ) -> QPushButton:
        """
        ثبت یک ردیف عملیاتی در منو: با کلیک روی آن، منو بسته شده و `on_clicked` اجرا می‌شود.
        """
        row_btn = _ActionRowButton(title=title, subtitle=subtitle, icon=icon, parent=self.card)

        def _handle_action_click(_checked: bool = False) -> None:
            self.hide()
            if on_clicked is not None:
                on_clicked()

        row_btn.clicked.connect(_handle_action_click)
        self._card_layout.addWidget(row_btn)

        self._items[item_id] = _RegisteredItem(
            item_id=item_id,
            kind="action",
            row_widget=row_btn,
            control_btn=row_btn,
        )
        return row_btn

    def add_toggle_item(
        self,
        item_id: str,
        title: str,
        subtitle: str = "",
        icon: Optional[QIcon] = None,
        on_toggled: Optional[Callable[[bool], None]] = None,
        *,
        active_color: Optional[str] = None,
    ) -> QPushButton:
        """
        ثبت یک ردیف دوحالته دارای سوییچ کپسولی در منو:
        کلیک روی ردیف یا سوییچ وضعیت را تغییر داده، `on_toggled(checked)` را صدا می‌زند و منو را باز نگه می‌دارد.
        """
        row_frame = _ToggleRowFrame(
            title=title,
            subtitle=subtitle,
            icon=icon,
            active_color=active_color or self._tokens.get("accent", "#e5383b"),
            parent=self.card,
        )

        if on_toggled is not None:
            row_frame.switch.clicked.connect(lambda checked=False: on_toggled(bool(checked)))

        self._card_layout.addWidget(row_frame)

        self._items[item_id] = _RegisteredItem(
            item_id=item_id,
            kind="toggle",
            row_widget=row_frame,
            control_btn=row_frame.switch,
            active_color=active_color,
        )
        return row_frame.switch

    # ---------------------------------------------------------------
    # متدهای به‌روزرسانی پویا برای آیتم‌های ثبت‌شده در رجیستری
    # ---------------------------------------------------------------

    def set_item_icon(self, item_id: str, icon: Optional[QIcon]) -> None:
        entry = self._items.get(item_id)
        if entry is None:
            return
        if isinstance(entry.row_widget, (_ActionRowButton, _ToggleRowFrame)):
            entry.row_widget.set_row_icon(icon)

    def set_item_subtitle(self, item_id: str, subtitle: str) -> None:
        entry = self._items.get(item_id)
        if entry is None:
            return
        if isinstance(entry.row_widget, (_ActionRowButton, _ToggleRowFrame)):
            entry.row_widget.set_row_subtitle(subtitle)

    def set_item_tooltip(self, item_id: str, tooltip: str) -> None:
        entry = self._items.get(item_id)
        if entry is None:
            return
        tip = str(tooltip or "")
        entry.row_widget.setToolTip(tip)
        if entry.control_btn is not entry.row_widget:
            entry.control_btn.setToolTip(tip)

    def set_item_toggle_visual(
        self,
        item_id: str,
        *,
        is_active: bool,
        is_enabled: bool = True,
        active_color: Optional[str] = None,
        tokens: Optional[Dict[str, str]] = None,
    ) -> None:
        """به‌روزرسانی ظاهر ردیف و سوییچ یک قابلیت دوحالته."""
        entry = self._items.get(item_id)
        if entry is None or not isinstance(entry.row_widget, _ToggleRowFrame):
            return
        if active_color:
            entry.active_color = active_color
        t = tokens if isinstance(tokens, dict) else self._tokens
        entry.row_widget.set_visual_state(
            is_active=is_active,
            is_enabled=is_enabled,
            active_color=entry.active_color or t.get("accent", "#e5383b"),
            tokens=t,
        )

    def has_active_toggle(self) -> bool:
        """بررسی فعال بودن حداقل یک قابلیت دوحالته (برای نمایش نشانگر نقطه‌ای روی دکمه `+`)."""
        for entry in self._items.values():
            if entry.kind == "toggle":
                if entry.control_btn.isEnabled() and entry.control_btn.isChecked():
                    return True
        return False

    # ---------------------------------------------------------------
    # موقعیت‌یابی هوشمند بالای دکمه `+` و گارد ۱۸۰ میلی‌ثانیه‌ای
    # ---------------------------------------------------------------

    def show_above(self, anchor: QWidget) -> None:
        """
        نمایش منوی شناور دقیقاً ۸ پیکسل بالای ویجت `anchor` (دکمه `+`)
        با هم‌ترازی تمیز و محدودسازی مختصات به `screen.availableGeometry()`.
        """
        if anchor is None:
            return

        self.adjustSize()
        popup_w = self.width()
        popup_h = self.height()

        anchor_top_left = anchor.mapToGlobal(QPoint(0, 0))
        anchor_bottom_left = anchor.mapToGlobal(QPoint(0, anchor.height()))

        # هم‌تراز کردن لبه چپ کارت با لبه چپ دکمه `+` تا منو روی کادر ورودی (سمت راست دکمه) باز شود
        target_x = anchor_top_left.x() - self.SHADOW_MARGIN_X
        # قرار دادن لبه پایینی کارت دقیقاً ۸ پیکسل بالاتر از لبه بالایی دکمه `+`
        card_bottom_offset = popup_h - self.SHADOW_MARGIN_BOTTOM
        target_y = anchor_top_left.y() - self.ANCHOR_GAP_PX - card_bottom_offset

        screen = QGuiApplication.screenAt(anchor_top_left) or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()

            # اگر فضای بالای دکمه کافی نبود، منو را ۸ پیکسل پایین دکمه باز کن
            if target_y + self.SHADOW_MARGIN_TOP < avail.top():
                below_y = anchor_bottom_left.y() + self.ANCHOR_GAP_PX - self.SHADOW_MARGIN_TOP
                if below_y + popup_h <= avail.bottom() + self.SHADOW_MARGIN_BOTTOM:
                    target_y = below_y

            min_x = avail.left() - self.SHADOW_MARGIN_X + 4
            max_x = avail.right() - popup_w + self.SHADOW_MARGIN_X - 4
            if max_x >= min_x:
                target_x = max(min_x, min(target_x, max_x))
            else:
                target_x = avail.left()

            min_y = avail.top() - self.SHADOW_MARGIN_TOP + 4
            max_y = avail.bottom() - popup_h + self.SHADOW_MARGIN_BOTTOM - 4
            if max_y >= min_y:
                target_y = max(min_y, min(target_y, max_y))
            else:
                target_y = avail.top()

        self.move(int(target_x), int(target_y))
        self.show()
        self.raise_()

    def toggle_above(self, anchor: QWidget) -> None:
        """باز یا بسته کردن منو بالای `anchor` با گارد ۱۸۰ میلی‌ثانیه‌ای پس از `hideEvent`."""
        if self.isVisible():
            self.hide()
            return

        if (time.monotonic() - self._last_hidden_ts) < self.REOPEN_GUARD_SECONDS:
            return

        self.show_above(anchor)

    def hideEvent(self, event) -> None:
        self._last_hidden_ts = time.monotonic()
        super().hideEvent(event)
        self.closed.emit()

    # ---------------------------------------------------------------
    # همگام‌سازی کامل ظاهر منو و سوییچ‌ها با پالت تم فعال
    # ---------------------------------------------------------------

    def apply_theme(self, tokens: Optional[Dict[str, str]] = None) -> None:
        t = tokens if isinstance(tokens, dict) else get_chat_theme_tokens()
        self._tokens = t

        is_dark = t.get("theme_mode", "dark") == "dark"
        self._shadow.setColor(QColor(0, 0, 0, 125 if is_dark else 58))
        self.setStyleSheet(build_tools_popover_stylesheet(t))

        for entry in self._items.values():
            if entry.kind == "toggle" and isinstance(entry.row_widget, _ToggleRowFrame):
                entry.row_widget.set_visual_state(
                    is_active=entry.control_btn.isChecked(),
                    is_enabled=entry.control_btn.isEnabled(),
                    active_color=entry.active_color or t.get("accent", "#e5383b"),
                    tokens=t,
                )


__all__ = ["ChatToolsPopover"]