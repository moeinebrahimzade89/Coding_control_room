"""
لایه رابط کاربری (Presentation Layer) - نوار ورودی پیام (مسیر: ui/chat/input_bar.py)

مسئولیت‌ها:
۱. کادر متنی چندخطی خودتنظیم از نظر ارتفاع (`desc_text`) همراه با ردیابی فوکوس و پیست کلیپ‌بورد.
۲. میزبانی اختیاری یک ویجت بالایی (مانند نوار پیوست‌ها) بدون وابستگی مستقیم به کلاس `ChatAttachmentsBar`.
۳. دکمه ارسال/توقف همراه با `ButtonSpinner` و دکمه مدرن `+` (`tools_btn`) متصل به منوی شناور
   توسعه‌پذیر `ChatToolsPopover` (شامل اکشن پیوست فایل و سوییچ‌های نتایج آزمون و حافظه میان‌چتی).
۴. حفظ ۱۰۰ درصدی سازگاری معکوس (`attach_btn`، `skill_profile_btn`، `memory_toggle_btn` و سیگنال‌ها)
   با `ui/chat_panel.py` بدون نیاز به هیچ تغییری در فایل‌های والد.
"""

from __future__ import annotations

import os
import sys
from typing import Callable, Dict, Optional

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QPushButton,
    QTextEdit,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ui.animations import ButtonSpinner
from ui.chat.styles import (
    build_expand_btn_stylesheet,
    build_tools_menu_btn_stylesheet,
    get_attach_button_icon,
    get_chat_theme_tokens,
    get_expand_input_icon,
    get_memory_toggle_icon,
    get_plus_menu_icon,
    get_skill_profile_icon,
)
from ui.chat.tools_menu import ChatToolsPopover
from ui.widgets import force_rtl


def _resolve_project_root() -> str:
    """تشخیص مسیر ریشه پروژه در هر دو حالت سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        exe_root = os.path.dirname(os.path.abspath(sys.executable))
        if os.path.isdir(os.path.join(exe_root, "resources", "icons")):
            return exe_root
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and os.path.isdir(os.path.join(str(meipass), "resources", "icons")):
            return str(meipass)
        return exe_root
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


_PROJECT_ROOT: str = _resolve_project_root()


class _ToolsMenuButton(QPushButton):
    """دکمه `+` نوار ورودی با نشانگر نقطه‌ای ظریف روی گوشه هنگامی که حداقل یک قابلیت گفتگو فعال است."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._indicator_visible: bool = False
        self._indicator_color: QColor = QColor("#e5383b")
        self._indicator_ring_color: QColor = QColor("#212128")

    def set_active_indicator(self, visible: bool, accent_hex: str, ring_hex: str) -> None:
        self._indicator_visible = bool(visible)
        accent_c = QColor(accent_hex)
        ring_c = QColor(ring_hex)
        if accent_c.isValid():
            self._indicator_color = accent_c
        if ring_c.isValid():
            self._indicator_ring_color = ring_c
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._indicator_visible:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        dot_d = 7.0
        dot_x = float(self.width()) - dot_d - 4.0
        dot_y = 4.0
        dot_rect = QRectF(dot_x, dot_y, dot_d, dot_d)

        painter.setPen(QPen(self._indicator_ring_color, 1.5))
        painter.setBrush(self._indicator_color)
        painter.drawEllipse(dot_rect)
        painter.end()


class ChatInputBar(QFrame):
    """ویجت کادر ورودی پیام (objectName='inputContainer') به همراه دکمه `+`، منوی شناور و دکمه ارسال/توقف."""

    submit_requested = Signal()
    attach_requested = Signal()
    skill_profile_clicked = Signal(bool)
    memory_toggle_clicked = Signal(bool)
    focus_changed = Signal(bool)
    height_changed = Signal()
    expanded_changed = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("inputContainer")

        self._top_widget: Optional[QWidget] = None
        self._paste_handler: Optional[Callable[[], bool]] = None
        self._has_skill_profile: bool = False
        self._skill_profile_checked: bool = False
        self._global_memory_available: bool = True
        self._memory_checked: bool = True
        self._is_expanded: bool = False
        self._max_expanded_height: int = 380

        self._build_ui()
        self.apply_theme()
        self.adjust_height()

    def _build_ui(self) -> None:
        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(15, 8, 15, 8)
        self._outer_layout.setSpacing(6)

        container_layout = QHBoxLayout()
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(10)

        self.desc_text = QTextEdit()
        self.desc_text.setObjectName("descText")
        self.desc_text.setPlaceholderText("مثلاً: مبتدی هستم و به پردازش تصویر علاقه دارم... (یا فایل/تصویر پیوست کنید)")
        self.desc_text.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        force_rtl(self.desc_text)
        self.desc_text.installEventFilter(self)
        container_layout.addWidget(self.desc_text, stretch=1)

        doc_layout = self.desc_text.document().documentLayout()
        if doc_layout is not None:
            doc_layout.documentSizeChanged.connect(self.adjust_height)

        btn_column = QVBoxLayout()
        btn_column.setContentsMargins(0, 0, 0, 0)
        btn_column.setSpacing(4)

        # دکمه بزرگ‌نمایی/کوچک‌نمایی درجا در بالای ستون دکمه‌ها (فقط برای متن‌های بیش از ۴ خط نمایان است)
        self.expand_btn = QPushButton(self)
        self.expand_btn.setObjectName("expandInputBtn")
        self.expand_btn.setFixedSize(28, 28)
        self.expand_btn.setIconSize(QSize(15, 15))
        self.expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expand_btn.setToolTip("بزرگ‌نمایی کادر ورودی")
        self.expand_btn.clicked.connect(self.toggle_expanded)
        self.expand_btn.hide()
        btn_column.addWidget(
            self.expand_btn,
            0,
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute,
        )

        btn_column.addStretch(1)

        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(8)

        # منوی شناور توسعه‌پذیر ابزارها و قابلیت‌های گفتگو (با حفظ نگاشت سازگار معکوس دکمه‌ها)
        self.tools_popover = ChatToolsPopover(self)
        self.tools_popover.closed.connect(self._on_tools_popover_closed)

        self.tools_popover.add_section_header("عملیات")
        self.attach_btn = self.tools_popover.add_action_item(
            "attach",
            "پیوست فایل یا تصویر",
            "کد، متن، PDF یا تصویر (Ctrl+V)",
            None,
            self.attach_requested.emit,
        )
        self.tools_popover.set_item_tooltip(
            "attach",
            "پیوست فایل کد، متن، PDF یا تصویر (یا کشیدن و رها کردن / Ctrl+V)",
        )

        self.tools_popover.add_separator()
        self.tools_popover.add_section_header("قابلیت‌های گفتگو")

        self.skill_profile_btn = self.tools_popover.add_toggle_item(
            "skill_profile",
            "نتایج آزمون تعیین سطح",
            "خاموش",
            None,
            self._on_skill_profile_toggled,
        )
        self.memory_toggle_btn = self.tools_popover.add_toggle_item(
            "memory",
            "حافظه بلندمدت میان‌چتی",
            "روشن",
            None,
            self._on_memory_toggled,
            active_color="#10b981",
        )

        # همگام‌سازی وضعیت اولیه سوییچ حافظه پیش از اولین فراخوانی والد
        self.memory_toggle_btn.blockSignals(True)
        self.memory_toggle_btn.setChecked(self._memory_checked)
        self.memory_toggle_btn.blockSignals(False)

        # دکمه واحد `+` برای باز و بسته کردن منوی شناور ابزارها و قابلیت‌ها
        self.tools_btn = _ToolsMenuButton(self)
        self.tools_btn.setObjectName("toolsMenuBtn")
        self.tools_btn.setFixedSize(36, 36)
        self.tools_btn.setIconSize(QSize(18, 18))
        self.tools_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tools_btn.setToolTip("ابزارها و قابلیت‌های گفتگو (پیوست فایل، نتایج آزمون و حافظه)")
        self.tools_btn.clicked.connect(self._on_tools_btn_clicked)
        controls_row.addWidget(self.tools_btn)

        # دکمه ارسال / توقف
        self.submit_btn = QPushButton("ارسال")
        self.submit_btn.setObjectName("submitBtn")
        self.submit_btn.setFixedSize(90, 36)
        self.submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.submit_btn.clicked.connect(self.submit_requested.emit)
        controls_row.addWidget(self.submit_btn)

        btn_column.addLayout(controls_row)

        self.btn_spinner = ButtonSpinner(self.submit_btn, "ارسال")

        container_layout.addLayout(btn_column)
        self._outer_layout.addLayout(container_layout)

    # ---------------------------------------------------------------
    # هندلرهای داخلی منوی شناور ابزارها
    # ---------------------------------------------------------------

    def _on_tools_btn_clicked(self) -> None:
        self.tools_popover.toggle_above(self.tools_btn)
        self._refresh_tools_button_style()

    def _on_tools_popover_closed(self) -> None:
        self._refresh_tools_button_style()

    def _on_skill_profile_toggled(self, checked: bool) -> None:
        self._skill_profile_checked = bool(checked) if self._has_skill_profile else False
        self.skill_profile_clicked.emit(bool(checked))
        self._refresh_skill_profile_style()
        self._refresh_tools_button_style()

    def _on_memory_toggled(self, checked: bool) -> None:
        self._memory_checked = bool(checked) if self._global_memory_available else False
        self.memory_toggle_clicked.emit(bool(checked))
        self._refresh_memory_style()
        self._refresh_tools_button_style()

    # ---------------------------------------------------------------
    # نصب ویجت بالایی (اسلات پیوست‌ها) و کال‌بک پیست کلیپ‌بورد
    # ---------------------------------------------------------------

    def set_top_widget(self, widget: QWidget) -> None:
        """درج یک ویجت عمومی (مانند نوار پیوست‌ها) در بالای ردیف ورودی بدون وابستگی مستقیم."""
        if self._top_widget is not None:
            self._outer_layout.removeWidget(self._top_widget)
        self._top_widget = widget
        self._outer_layout.insertWidget(0, widget)
        self.adjust_height()

    def set_paste_handler(self, handler: Optional[Callable[[], bool]]) -> None:
        """تنظیم هندلر بررسی پیست تصویر/فایل از کلیپ‌بورد هنگام فشردن Ctrl+V."""
        self._paste_handler = handler

    def eventFilter(self, obj, event) -> bool:
        if obj == self.desc_text:
            if event.type() == QEvent.Type.FocusIn:
                self.focus_changed.emit(True)
            elif event.type() == QEvent.Type.FocusOut:
                self.focus_changed.emit(False)
            elif event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
                if event.key() == Qt.Key.Key_Escape and self._is_expanded:
                    self.set_expanded(False)
                    return True
                if event.matches(QKeySequence.StandardKey.Paste):
                    if self._paste_handler is not None and self._paste_handler():
                        return True
        return super().eventFilter(obj, event)

    # ---------------------------------------------------------------
    # متدهای عمومی متن، ارتفاع، بزرگ‌نمایی درجا و اسپینر
    # ---------------------------------------------------------------

    def is_expanded(self) -> bool:
        return bool(self._is_expanded)

    def set_expanded(self, expanded: bool) -> None:
        new_state = bool(expanded)
        if self._is_expanded == new_state:
            return
        self._is_expanded = new_state
        self._refresh_expand_button_style()
        self.adjust_height()
        self.expanded_changed.emit(self._is_expanded)

    def toggle_expanded(self) -> None:
        self.set_expanded(not self._is_expanded)
        self.desc_text.setFocus()

    def set_max_expanded_height(self, max_height: int) -> None:
        safe_height = max(200, int(max_height))
        if self._max_expanded_height == safe_height:
            return
        self._max_expanded_height = safe_height
        if self._is_expanded:
            self.adjust_height()

    def adjust_height(self, _=None) -> None:
        """محاسبه و تنظیم خودکار ارتفاع کادر ورودی متناسب با خطوط متن، حالت بزرگ‌نمایی و نوار پیوست."""
        font_metrics = self.desc_text.fontMetrics()
        line_height = max(1, font_metrics.lineSpacing())
        doc_margin = int(self.desc_text.document().documentMargin())

        safe_margin = 5
        internal_padding = (doc_margin * 2) + safe_margin

        min_height = (line_height * 2) + internal_padding
        max_normal_height = (line_height * 7) + internal_padding

        actual_text_height = int(self.desc_text.document().size().height()) + safe_margin
        text_content_height = max(0, actual_text_height - internal_padding)
        has_text = bool(self.desc_text.toPlainText())
        line_count = int(round(text_content_height / line_height)) if has_text else 0

        should_show_expand = self._is_expanded or (line_count > 4)
        if self.expand_btn.isHidden() == should_show_expand:
            self.expand_btn.setVisible(should_show_expand)

        if self._is_expanded:
            target_text_height = max(min_height, max_normal_height, self._max_expanded_height)
        else:
            target_text_height = max(min_height, min(actual_text_height, max_normal_height))

        container_margins = 18

        top_bar_height = 52 if (self._top_widget is not None and self._top_widget.isVisible()) else 0
        self.setFixedHeight(target_text_height + container_margins + top_bar_height)
        self.height_changed.emit()

    def get_text(self) -> str:
        return self.desc_text.toPlainText().strip()

    def set_text(self, text: str) -> None:
        self.desc_text.setPlainText(str(text or ""))

    def clear_text(self) -> None:
        self.desc_text.clear()
        self.set_expanded(False)

    def focus_input(self) -> None:
        self.desc_text.setFocus()

    def start_spinner(self, text: str, color: str) -> None:
        self.btn_spinner.start(text, color)

    def stop_spinner(self, end_text: Optional[str] = None) -> None:
        if end_text is not None:
            self.btn_spinner.stop(end_text=end_text)
        else:
            self.btn_spinner.stop()

    def trigger_spinner_success(self, text: str) -> None:
        self.btn_spinner.trigger_success(text)

    # ---------------------------------------------------------------
    # مدیریت ظاهر دکمه‌های نتایج آزمون، حافظه میان‌چتی و دکمه `+`
    # ---------------------------------------------------------------

    def set_skill_profile_state(self, has_profile: bool, checked: bool) -> None:
        self._has_skill_profile = bool(has_profile)
        self._skill_profile_checked = bool(checked) if self._has_skill_profile else False

        self.skill_profile_btn.blockSignals(True)
        self.skill_profile_btn.setChecked(self._skill_profile_checked)
        self.skill_profile_btn.blockSignals(False)
        self._refresh_skill_profile_style()
        self._refresh_tools_button_style()

    def show_no_profile_tooltip(self, notice_text: str) -> None:
        anchor = self.skill_profile_btn if self.tools_popover.isVisible() else self.tools_btn
        global_pos = anchor.mapToGlobal(anchor.rect().topRight())
        QToolTip.showText(global_pos, notice_text, anchor)

    def set_memory_state(self, global_available: bool, checked: bool) -> None:
        self._global_memory_available = bool(global_available)
        self._memory_checked = bool(checked) if self._global_memory_available else False

        self.memory_toggle_btn.blockSignals(True)
        self.memory_toggle_btn.setEnabled(self._global_memory_available)
        self.memory_toggle_btn.setChecked(self._memory_checked)
        self.memory_toggle_btn.blockSignals(False)
        self._refresh_memory_style()
        self._refresh_tools_button_style()

    def _refresh_skill_profile_style(self, tokens: Optional[Dict[str, str]] = None) -> None:
        t = tokens if isinstance(tokens, dict) else get_chat_theme_tokens()
        is_on = self._has_skill_profile and self.skill_profile_btn.isChecked()

        if is_on:
            subtitle = "روشن • شخصی‌سازی با سطح شما"
            tooltip = "ارسال نتایج آزمون به مدل: روشن (شخصی‌سازی پاسخ بر اساس سطح شما)"
        elif not self._has_skill_profile:
            subtitle = "نتیجه آزمونی ثبت نشده است"
            tooltip = "ارسال نتایج آزمون به مدل: خاموش (هنوز نتیجه آزمونی ثبت نشده است)"
        else:
            subtitle = "خاموش"
            tooltip = "ارسال نتایج آزمون به مدل: خاموش"

        self.tools_popover.set_item_subtitle("skill_profile", subtitle)
        self.tools_popover.set_item_tooltip("skill_profile", tooltip)
        self.tools_popover.set_item_icon(
            "skill_profile",
            get_skill_profile_icon(_PROJECT_ROOT, t["theme_mode"], is_on, t["accent"]),
        )
        self.tools_popover.set_item_toggle_visual(
            "skill_profile",
            is_active=is_on,
            is_enabled=True,
            active_color=t["accent"],
            tokens=t,
        )

    def _refresh_memory_style(self, tokens: Optional[Dict[str, str]] = None) -> None:
        t = tokens if isinstance(tokens, dict) else get_chat_theme_tokens()
        is_avail = self._global_memory_available
        is_on = is_avail and self.memory_toggle_btn.isChecked()

        if not is_avail:
            self.memory_toggle_btn.setEnabled(False)
            subtitle = "در تنظیمات اصلی خاموش است"
            tooltip = (
                "حافظه میان‌چتی در تنظیمات اصلی خاموش است؛ برای استفاده، ابتدا آن را از تنظیمات فعال کنید."
            )
        elif is_on:
            self.memory_toggle_btn.setEnabled(True)
            subtitle = "روشن • فعال در این گفتگو"
            tooltip = "استفاده از حافظه میان‌چتی در این گفتگو: روشن"
        else:
            self.memory_toggle_btn.setEnabled(True)
            subtitle = "خاموش"
            tooltip = "استفاده از حافظه میان‌چتی در این گفتگو: خاموش"

        self.tools_popover.set_item_subtitle("memory", subtitle)
        self.tools_popover.set_item_tooltip("memory", tooltip)
        self.tools_popover.set_item_icon(
            "memory",
            get_memory_toggle_icon(_PROJECT_ROOT, t["theme_mode"], is_on, is_avail, "#10b981"),
        )
        self.tools_popover.set_item_toggle_visual(
            "memory",
            is_active=is_on,
            is_enabled=is_avail,
            active_color="#10b981",
            tokens=t,
        )

    def _refresh_tools_button_style(self, tokens: Optional[Dict[str, str]] = None) -> None:
        t = tokens if isinstance(tokens, dict) else get_chat_theme_tokens()
        has_active = self.tools_popover.has_active_toggle()
        is_open = self.tools_popover.isVisible()

        self.tools_btn.setIcon(get_plus_menu_icon(_PROJECT_ROOT, t["theme_mode"]))
        self.tools_btn.setStyleSheet(build_tools_menu_btn_stylesheet(has_active, is_open, t))
        self.tools_btn.set_active_indicator(has_active, t["accent"], t["panel"])

    def _refresh_expand_button_style(self, tokens: Optional[Dict[str, str]] = None) -> None:
        t = tokens if isinstance(tokens, dict) else get_chat_theme_tokens()
        self.expand_btn.setIcon(get_expand_input_icon(_PROJECT_ROOT, t["theme_mode"], self._is_expanded))
        self.expand_btn.setStyleSheet(build_expand_btn_stylesheet(self._is_expanded, t))
        self.expand_btn.setToolTip(
            "کوچک‌نمایی کادر ورودی (Esc)" if self._is_expanded else "بزرگ‌نمایی کادر ورودی"
        )

    def apply_theme(self) -> None:
        t = get_chat_theme_tokens()
        self.tools_popover.apply_theme(t)
        self.tools_popover.set_item_icon(
            "attach",
            get_attach_button_icon(_PROJECT_ROOT, t["theme_mode"]),
        )
        self._refresh_skill_profile_style(t)
        self._refresh_memory_style(t)
        self._refresh_tools_button_style(t)
        self._refresh_expand_button_style(t)


__all__ = ["ChatInputBar"]