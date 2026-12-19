"""
لایه رابط کاربری (Presentation Layer) - نوار ورودی پیام (مسیر: ui/chat/input_bar.py)

مسئولیت‌ها:
۱. کادر متنی چندخطی خودتنظیم از نظر ارتفاع (`desc_text`) همراه با ردیابی فوکوس و پیست کلیپ‌بورد.
۲. میزبانی اختیاری یک ویجت بالایی (مانند نوار پیوست‌ها) بدون وابستگی مستقیم به کلاس `ChatAttachmentsBar`.
۳. دکمه ارسال/توقف همراه با `ButtonSpinner` و سه دکمه آیکونی:
   - دکمه حافظه میان‌چتی (`memory_toggle_btn`)
   - دکمه ارسال نتایج آزمون تعیین سطح (`skill_profile_btn`)
   - دکمه سنجاق پیوست فایل (`attach_btn`)
۴. انتشار سیگنال‌های شفاف به لایه هماهنگ‌کننده (`ui/chat_panel.py`) و بی‌طرفی کامل نسبت به جایگاه روی صفحه.
"""

from __future__ import annotations

import os
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QKeySequence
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
    build_attach_btn_stylesheet,
    build_memory_toggle_btn_stylesheet,
    build_skill_profile_btn_stylesheet,
    get_attach_button_icon,
    get_chat_theme_tokens,
    get_memory_toggle_icon,
    get_skill_profile_icon,
)
from ui.widgets import force_rtl


_PROJECT_ROOT: str = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class ChatInputBar(QFrame):
    """ویجت کادر ورودی پیام (objectName='inputContainer') به همراه دکمه‌های حالت و دکمه ارسال/توقف."""

    submit_requested = Signal()
    attach_requested = Signal()
    skill_profile_clicked = Signal(bool)
    memory_toggle_clicked = Signal(bool)
    focus_changed = Signal(bool)
    height_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("inputContainer")

        self._top_widget: Optional[QWidget] = None
        self._paste_handler: Optional[Callable[[], bool]] = None
        self._has_skill_profile: bool = False
        self._skill_profile_checked: bool = False
        self._global_memory_available: bool = True
        self._memory_checked: bool = True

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

        self.desc_text.document().documentLayout().documentSizeChanged.connect(self.adjust_height)

        btn_column = QVBoxLayout()
        btn_column.setContentsMargins(0, 0, 0, 0)
        btn_column.addStretch(1)

        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(8)

        # دکمه دوحالته کنترل اختصاصی حافظه میان‌چتی
        self.memory_toggle_btn = QPushButton()
        self.memory_toggle_btn.setObjectName("memoryToggleBtn")
        self.memory_toggle_btn.setCheckable(True)
        self.memory_toggle_btn.setFixedSize(36, 36)
        self.memory_toggle_btn.setIconSize(QSize(18, 18))
        self.memory_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.memory_toggle_btn.clicked.connect(self.memory_toggle_clicked.emit)
        controls_row.addWidget(self.memory_toggle_btn)

        # دکمه دوحالته کنترل ارسال نتایج آزمون تعیین سطح
        self.skill_profile_btn = QPushButton()
        self.skill_profile_btn.setObjectName("skillProfileBtn")
        self.skill_profile_btn.setCheckable(True)
        self.skill_profile_btn.setFixedSize(36, 36)
        self.skill_profile_btn.setIconSize(QSize(18, 18))
        self.skill_profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skill_profile_btn.clicked.connect(self.skill_profile_clicked.emit)
        controls_row.addWidget(self.skill_profile_btn)

        # دکمه سنجاق پیوست فایل
        self.attach_btn = QPushButton()
        self.attach_btn.setObjectName("attachBtn")
        self.attach_btn.setFixedSize(36, 36)
        self.attach_btn.setIconSize(QSize(18, 18))
        self.attach_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.attach_btn.setToolTip("پیوست فایل کد، متن، PDF یا تصویر (یا کشیدن و رها کردن / Ctrl+V)")
        self.attach_btn.clicked.connect(self.attach_requested.emit)
        controls_row.addWidget(self.attach_btn)

        # دکمه ارسال / توقف
        self.submit_btn = QPushButton("ارسال")
        self.submit_btn.setObjectName("submitBtn")
        self.submit_btn.setFixedSize(90, 36)
        self.submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.submit_btn.clicked.connect(self.submit_requested.emit)
        controls_row.addWidget(self.submit_btn)

        btn_column.addLayout(controls_row)
        btn_column.addStretch(1)

        self.btn_spinner = ButtonSpinner(self.submit_btn, "ارسال")

        container_layout.addLayout(btn_column)
        self._outer_layout.addLayout(container_layout)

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

    def eventFilter(self, obj, event):
        if obj == self.desc_text:
            if event.type() == QEvent.Type.FocusIn:
                self.focus_changed.emit(True)
            elif event.type() == QEvent.Type.FocusOut:
                self.focus_changed.emit(False)
            elif event.type() == QEvent.Type.KeyPress:
                if event.matches(QKeySequence.StandardKey.Paste):
                    if self._paste_handler is not None and self._paste_handler():
                        return True
        return super().eventFilter(obj, event)

    # ---------------------------------------------------------------
    # متدهای عمومی متن، ارتفاع و اسپینر
    # ---------------------------------------------------------------

    def adjust_height(self, _=None) -> None:
        """محاسبه و تنظیم خودکار ارتفاع کادر ورودی متناسب با خطوط متن و نمایش نوار پیوست."""
        font_metrics = self.desc_text.fontMetrics()
        line_height = font_metrics.lineSpacing()
        doc_margin = int(self.desc_text.document().documentMargin())

        safe_margin = 5
        internal_padding = (doc_margin * 2) + safe_margin

        min_height = (line_height * 2) + internal_padding
        max_height = (line_height * 7) + internal_padding

        actual_text_height = int(self.desc_text.document().size().height()) + safe_margin
        target_text_height = max(min_height, min(actual_text_height, max_height))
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
    # مدیریت ظاهر دکمه‌های نتایج آزمون و حافظه میان‌چتی
    # ---------------------------------------------------------------

    def set_skill_profile_state(self, has_profile: bool, checked: bool) -> None:
        self._has_skill_profile = bool(has_profile)
        self._skill_profile_checked = bool(checked) if self._has_skill_profile else False

        self.skill_profile_btn.blockSignals(True)
        self.skill_profile_btn.setChecked(self._skill_profile_checked)
        self.skill_profile_btn.blockSignals(False)
        self._refresh_skill_profile_style()

    def show_no_profile_tooltip(self, notice_text: str) -> None:
        global_pos = self.skill_profile_btn.mapToGlobal(self.skill_profile_btn.rect().topRight())
        QToolTip.showText(global_pos, notice_text, self.skill_profile_btn)

    def set_memory_state(self, global_available: bool, checked: bool) -> None:
        self._global_memory_available = bool(global_available)
        self._memory_checked = bool(checked) if self._global_memory_available else False

        self.memory_toggle_btn.blockSignals(True)
        self.memory_toggle_btn.setEnabled(self._global_memory_available)
        self.memory_toggle_btn.setChecked(self._memory_checked)
        self.memory_toggle_btn.blockSignals(False)
        self._refresh_memory_style()

    def _refresh_skill_profile_style(self) -> None:
        t = get_chat_theme_tokens()
        is_on = self._has_skill_profile and self.skill_profile_btn.isChecked()
        if is_on:
            self.skill_profile_btn.setToolTip(
                "ارسال نتایج آزمون به مدل: روشن (شخصی‌سازی پاسخ بر اساس سطح شما)"
            )
        elif not self._has_skill_profile:
            self.skill_profile_btn.setToolTip(
                "ارسال نتایج آزمون به مدل: خاموش (هنوز نتیجه آزمونی ثبت نشده است)"
            )
        else:
            self.skill_profile_btn.setToolTip("ارسال نتایج آزمون به مدل: خاموش")

        self.skill_profile_btn.setStyleSheet(build_skill_profile_btn_stylesheet(is_on))
        self.skill_profile_btn.setIcon(
            get_skill_profile_icon(_PROJECT_ROOT, t["theme_mode"], is_on, t["accent"])
        )

    def _refresh_memory_style(self) -> None:
        t = get_chat_theme_tokens()
        is_avail = self._global_memory_available
        is_on = is_avail and self.memory_toggle_btn.isChecked()

        if not is_avail:
            self.memory_toggle_btn.setEnabled(False)
            self.memory_toggle_btn.setCursor(Qt.CursorShape.ArrowCursor)
            self.memory_toggle_btn.setToolTip(
                "حافظه میان‌چتی در تنظیمات اصلی خاموش است؛ برای استفاده، ابتدا آن را از تنظیمات فعال کنید."
            )
        elif is_on:
            self.memory_toggle_btn.setEnabled(True)
            self.memory_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.memory_toggle_btn.setToolTip("استفاده از حافظه میان‌چتی در این گفتگو: روشن")
        else:
            self.memory_toggle_btn.setEnabled(True)
            self.memory_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.memory_toggle_btn.setToolTip("استفاده از حافظه میان‌چتی در این گفتگو: خاموش")

        self.memory_toggle_btn.setStyleSheet(build_memory_toggle_btn_stylesheet(is_avail, is_on))
        self.memory_toggle_btn.setIcon(
            get_memory_toggle_icon(_PROJECT_ROOT, t["theme_mode"], is_on, is_avail, "#10b981")
        )

    def apply_theme(self) -> None:
        t = get_chat_theme_tokens()
        self.attach_btn.setIcon(get_attach_button_icon(_PROJECT_ROOT, t["theme_mode"]))
        self.attach_btn.setStyleSheet(build_attach_btn_stylesheet())
        self._refresh_skill_profile_style()
        self._refresh_memory_style()


__all__ = ["ChatInputBar"]