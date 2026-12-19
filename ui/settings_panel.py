"""
کامپوننت پنل تنظیمات کشویی (Settings Panel) - معماری لایه‌بندی شده (مسیر: ui/settings_panel.py)

مسئولیت‌ها:
۱. نمایش واکنش‌گرا و بدون اسکرول افقی تمامی بخش‌های تنظیمات برنامه درون میزبان کشویی واحد
   (`left_drawer_stack` در `MainWindow`) هم‌الگو با `PluginsPanel` و `UpdatePanel`.
۲. مدیریت تنظیمات پوسته (تاریک، روشن، سیستمی، تطبیقی)، رنگ اصلی برنامه و افزودن رنگ سفارشی.
۳. مدیریت حافظه بلندمدت میان‌چتی (`Cross-Chat Memory`): سوییچ فعال‌سازی، ویرایش دستی،
   همگام‌سازی دستی و پاک‌سازی کامل با تاییدیه صریح کاربر.
۴. مدیریت کلیدهای شخصی API کاربر و مسیر مشترک ذخیره خروجی‌های PDF و Markdown (`pdf_export_path`).
۵. مدیریت تفکیک‌شده فونت و اندازه متون رابط کاربری و محیط گفتگو با `DiscreteSlider`.
۶. انتشار سیگنال استاندارد `close_requested` و تفویض تمیز متدهای کشو به پنجره والد
   با حفظ ۱۰۰ درصدی سازگاری معکوس.
"""

from __future__ import annotations

import json
from typing import Dict, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from data import storage
from ui.widgets import (
    RIGHT,
    add_custom_accent,
    ensure_custom_accents_loaded,
    force_rtl,
    get_theme_palette,
)

# مپ کردن نام‌های نمایشی به مقادیر داخلی
THEME_MAP: Dict[str, str] = {
    "تاریک (Dark)": "dark",
    "روشن (Light)": "light",
    "سیستم (System)": "system",
    "تطبیقی (Adaptive)": "adaptive",
}
REV_THEME_MAP: Dict[str, str] = {v: k for k, v in THEME_MAP.items()}

# لیست پایه‌ی رنگ‌ها
COLOR_MAP: Dict[str, str] = {
    "قرمز (پیش‌فرض)": "red",
    "آبی": "blue",
    "سبز": "green",
    "نارنجی": "orange",
    "زرد": "yellow",
    "بنفش": "purple",
    "صورتی": "pink",
    "مشکی": "black",
    "قهوه‌ای": "brown",
    "سرمه‌ای": "navy",
}
REV_COLOR_MAP: Dict[str, str] = {v: k for k, v in COLOR_MAP.items()}


class DiscreteSlider(QSlider):
    """نوار لغزان سفارشی با ۵ نقطه و یک دستگیره برای انتخاب اندازه فونت."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setMinimum(1)
        self.setMaximum(5)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setStyleSheet("background: transparent;")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        margin = 14
        usable_width = self.width() - 2 * margin
        if usable_width <= 0:
            painter.end()
            return
        y_center = self.height() // 2

        track_height = 6
        painter.setPen(Qt.PenStyle.NoPen)
        # رنگ پس‌زمینه مسیر لغزان
        painter.setBrush(QColor(150, 150, 150, 80))
        painter.drawRoundedRect(margin, y_center - track_height // 2, usable_width, track_height, 3, 3)

        steps = self.maximum() - self.minimum()
        dot_radius = 4
        for i in range(steps + 1):
            x = margin + int(i * usable_width / steps)
            painter.setBrush(QColor(150, 150, 150, 150))
            painter.drawEllipse(x - dot_radius, y_center - dot_radius, dot_radius * 2, dot_radius * 2)

        current_step = self.value() - self.minimum()
        handle_x = margin + int(current_step * usable_width / steps)
        handle_radius = 8

        # دستگیره با رنگی ثابت اما مشخص رسم می‌شود
        painter.setBrush(QColor(120, 120, 120))
        painter.drawEllipse(handle_x - handle_radius, y_center - handle_radius, handle_radius * 2, handle_radius * 2)
        painter.end()

    def _update_value_from_x(self, pos_x: float) -> None:
        """محاسبه و تنظیم پله اسلایدر بر اساس مختصات افقی موس."""
        margin = 14
        usable_width = self.width() - 2 * margin
        if usable_width <= 0:
            return
        click_x = min(max(pos_x - margin, 0.0), float(usable_width))
        steps = self.maximum() - self.minimum()
        val = self.minimum() + round((click_x / usable_width) * steps)
        self.setValue(int(val))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._update_value_from_x(event.position().x())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._update_value_from_x(event.position().x())
            event.accept()
        else:
            super().mouseMoveEvent(event)


class SettingsDrawer(QFrame):
    """
    صفحه تنظیمات استاندارد جهت میزبانی در کشوی واحد سمت چپ (`left_drawer_stack`)
    هم‌الگو با `PluginsPanel` و `UpdatePanel` با حفظ کامل سازگاری معکوس.
    """

    # ثابت‌های متن دکمه‌های دارای بازخورد موقت (جلوگیری از دائمی شدن متن تاییدیه در کلیک‌های متوالی)
    _SAVE_KEYS_DEFAULT_TEXT: str = "ذخیره کلیدها"
    _SAVE_MEMORY_DEFAULT_TEXT: str = "💾 ذخیره ویرایش دستی حافظه"

    # سیگنال‌های تفکیک‌شده برای بخش‌های مختلف تنظیمات
    ui_font_changed = Signal(str)
    ui_font_size_changed = Signal(int)
    chat_font_changed = Signal(str)
    chat_font_size_changed = Signal(int)
    theme_mode_changed = Signal(str)
    accent_color_changed = Signal(str)

    # سیگنال برای اطلاع‌رسانی در مورد تغییر کلیدهای API
    api_keys_updated = Signal()

    # سیگنال‌های ناوبری و کنترل کشو
    assessment_requested = Signal()
    tour_requested = Signal()
    open_requested = Signal()
    close_requested = Signal()

    # سیگنال‌های بخش مدیریت حافظه بلندمدت میان‌چتی (Cross-Chat Memory)
    memory_enabled_changed = Signal(bool)
    memory_manual_sync_requested = Signal()
    memory_manual_saved = Signal(str)
    memory_cleared = Signal()

    def __init__(self, available_fonts: dict, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.available_fonts = available_fonts

        self.setObjectName("settingsPanel")
        self.setMinimumWidth(0)
        self.setMaximumWidth(16777215)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # ویجت مخفی سبک صرفاً جهت حفظ سازگاری موقت با ارجاعات قبلی در MainWindow پیش از گام ۱۸
        self._compat_collapsed_widget = QWidget(self)
        self._compat_collapsed_widget.hide()

        # نگهداری مقدار قبلی رنگ برای زمانی که کاربر دیالوگ را کنسل می‌کند
        self._prev_color_text: str = "قرمز (پیش‌فرض)"
        self._memory_dirty: bool = False
        self._is_memory_syncing: bool = False

        # تایمرهای تک‌شلیک و قابل‌لغو برای بازگردانی مطمئن متن دکمه‌های ذخیره
        self._api_keys_feedback_timer = QTimer(self)
        self._api_keys_feedback_timer.setSingleShot(True)
        self._api_keys_feedback_timer.timeout.connect(self._reset_api_keys_button_text)

        self._memory_save_feedback_timer = QTimer(self)
        self._memory_save_feedback_timer.setSingleShot(True)
        self._memory_save_feedback_timer.timeout.connect(self._reset_memory_save_button_text)

        self._load_custom_colors_from_db()
        self._build_ui()
        self._load_saved_settings()
        self.apply_theme()

    @property
    def collapsed_widget(self) -> QWidget:
        """ویجت سازگار معکوس برای کدهای بیرونی که پیش از گام ۱۸ آن را مخفی می‌کنند."""
        return self._compat_collapsed_widget

    @property
    def expanded_widget(self) -> QWidget:
        """ویجت سازگار معکوس (اکنون کل `SettingsDrawer` مستقیماً صفحه باز تنظیمات است)."""
        return self

    def _load_custom_colors_from_db(self) -> None:
        """رنگ‌های سفارشی ذخیره‌شده در دیتابیس را از منبع واحد `ui.widgets` خوانده و به منوی انتخاب اضافه می‌کند."""
        customs = ensure_custom_accents_loaded(force=True)
        for fa_name, hex_code in customs.items():
            internal_key = f"custom_{str(hex_code).replace('#', '')}"
            COLOR_MAP[fa_name] = internal_key
            REV_COLOR_MAP[internal_key] = fa_name

    def update_icons(self, theme_mode: str = "dark") -> None:
        """همگام‌سازی استایل پنل تنظیمات با تم فعال (حفظ امضای سازگار با MainWindow)."""
        resolved_mode = storage.resolve_theme(theme_mode)
        self.apply_theme(get_theme_palette(theme_mode=resolved_mode))

    def set_assessment_active(self, active: bool) -> None:
        """متد سازگار معکوس با MainWindow (نمایش وضعیت فعال اکنون در Activity Bar انجام می‌شود)."""
        _ = active

    @staticmethod
    def _make_responsive_label(text: str, object_name: str = "", word_wrap: bool = True) -> QLabel:
        """ساخت برچسب واکنش‌گرا با شکستن خط خودکار و بدون حداقل عرض مزاحم."""
        lbl = QLabel(text)
        if object_name:
            lbl.setObjectName(object_name)
        lbl.setWordWrap(word_wrap)
        lbl.setMinimumWidth(0)
        lbl.setAlignment(RIGHT | Qt.AlignmentFlag.AlignVCenter)
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return lbl

    @staticmethod
    def _configure_responsive_combo(combo: QComboBox) -> None:
        """واکنش‌گرا کردن کومبوباکس تا هم‌عرض پنل کش بیاید و لبه چپ آن بریده نشود."""
        combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.setMinimumWidth(0)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)

    @staticmethod
    def _configure_responsive_line_edit(line_edit: QLineEdit) -> None:
        """واکنش‌گرا کردن فیلد متنی برای انطباق کامل با عرض پویای پنل."""
        line_edit.setMinimumWidth(0)
        line_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    @staticmethod
    def _configure_responsive_button(button: QPushButton) -> None:
        """حذف عرض ثابت از دکمه‌ها و اعمال سیاست Expanding برای پر کردن یکنواخت عرض پنل."""
        button.setMinimumWidth(0)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _build_ui(self) -> None:
        exp_layout = QVBoxLayout(self)
        exp_layout.setContentsMargins(10, 14, 10, 14)
        exp_layout.setSpacing(12)

        # نوار هدر پنل: عنوان «تنظیمات» + دکمه بستن کشو
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        title_label = self._make_responsive_label("تنظیمات", "activeChatLabel", word_wrap=False)

        self.btn_close = QPushButton("✖")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setObjectName("sortBtn")
        self.btn_close.setProperty("flatClose", "true")
        self.btn_close.setToolTip("بستن پنل تنظیمات")
        self.btn_close.clicked.connect(self.close_requested.emit)

        header_layout.addWidget(title_label, stretch=1)
        header_layout.addWidget(self.btn_close)
        exp_layout.addLayout(header_layout)

        # ایجاد اسکرول‌اریا برای محتوای تنظیمات با حذف قطعی نوار اسکرول افقی
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setStyleSheet("background: transparent;")

        self.content_widget = QWidget()
        self.content_widget.setMinimumWidth(0)
        self.content_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        content_layout = QVBoxLayout(self.content_widget)
        # حاشیه سمت چپ (۸ پیکسل) برای فاصله تنفس با نوار اسکرول عمودی در چیدمان RTL
        content_layout.setContentsMargins(8, 0, 2, 8)
        content_layout.setSpacing(12)

        # --- بخش تنظیمات پوسته و رنگ ---
        theme_title = self._make_responsive_label("پوسته و رنگ:", "sectionTitle")
        content_layout.addWidget(theme_title)

        theme_mode_layout = QVBoxLayout()
        theme_mode_layout.setSpacing(8)
        theme_mode_label = self._make_responsive_label("حالت نمایش:", "fieldLabel")

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(list(THEME_MAP.keys()))
        self._configure_responsive_combo(self.theme_combo)
        self.theme_combo.currentTextChanged.connect(self._on_theme_changed)

        theme_mode_layout.addWidget(theme_mode_label)
        theme_mode_layout.addWidget(self.theme_combo)
        content_layout.addLayout(theme_mode_layout)

        accent_color_layout = QVBoxLayout()
        accent_color_layout.setSpacing(8)
        accent_color_label = self._make_responsive_label("رنگ اصلی برنامه:", "fieldLabel")

        self.color_combo = QComboBox()
        self.color_combo.addItems(list(COLOR_MAP.keys()))
        self.color_combo.addItem("+ افزودن رنگ جدید...")
        self._configure_responsive_combo(self.color_combo)
        self.color_combo.currentTextChanged.connect(self._on_color_changed)

        accent_color_layout.addWidget(accent_color_label)
        accent_color_layout.addWidget(self.color_combo)
        content_layout.addLayout(accent_color_layout)

        # خط جداکننده
        divider1 = QFrame()
        divider1.setObjectName("divider")
        content_layout.addWidget(divider1)

        # --- بخش مدیریت حافظه میان‌چتی (Cross-Chat Memory) ---
        memory_title = self._make_responsive_label("مدیریت حافظه میان‌چتی:", "sectionTitle")
        content_layout.addWidget(memory_title)

        memory_section_layout = QVBoxLayout()
        memory_section_layout.setSpacing(8)

        # سوییچ روشن/خاموش کردن حافظه میان‌چتی
        self.memory_enable_switch = QCheckBox("حافظه میان‌چتی فعال باشد")
        self.memory_enable_switch.setObjectName("memoryEnableSwitch")
        self.memory_enable_switch.setMinimumWidth(0)
        self.memory_enable_switch.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.memory_enable_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.memory_enable_switch.setToolTip(
            "در حالت روشن، شناخت انباشته از پروژه‌ها، ابزارها و سبک یادگیری شما به چت‌های جدید منتقل می‌شود."
        )
        self.memory_enable_switch.toggled.connect(self._on_memory_toggle_changed)
        memory_section_layout.addWidget(self.memory_enable_switch)

        # برچسب وضعیت و زمان آخرین به‌روزرسانی حافظه
        self.memory_status_label = self._make_responsive_label(
            "هنوز حافظه‌ای ثبت نشده است.",
            object_name="settingsHintLabel",
            word_wrap=True,
        )
        memory_section_layout.addWidget(self.memory_status_label)

        # کادر قابل ویرایش برای مشاهده و اصلاح دستی متن حافظه
        memory_edit_label = self._make_responsive_label("متن حافظه (قابل ویرایش دستی):", "fieldLabel")
        memory_section_layout.addWidget(memory_edit_label)

        self.memory_text_edit = QTextEdit()
        self.memory_text_edit.setObjectName("memorySummaryEdit")
        self.memory_text_edit.setMinimumHeight(145)
        self.memory_text_edit.setMaximumHeight(220)
        self.memory_text_edit.setMinimumWidth(0)
        self.memory_text_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.memory_text_edit.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.memory_text_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.memory_text_edit.setPlaceholderText(
            "شناخت مدل از پروژه‌ها، ابزارها، ترجیحات یادگیری و چالش‌های شما در اینجا ثبت می‌شود. می‌توانید آن را دستی ویرایش کنید..."
        )
        force_rtl(self.memory_text_edit)
        self.memory_text_edit.textChanged.connect(self._on_memory_text_changed)
        memory_section_layout.addWidget(self.memory_text_edit)

        # دکمه ذخیره ویرایش دستی متن حافظه
        self.btn_save_memory = QPushButton(self._SAVE_MEMORY_DEFAULT_TEXT)
        self.btn_save_memory.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_memory.setObjectName("sortBtn")
        self._configure_responsive_button(self.btn_save_memory)
        self.btn_save_memory.clicked.connect(self._on_save_memory_manual)
        memory_section_layout.addWidget(self.btn_save_memory)

        # ردیف دکمه‌های عملیاتی: «به‌روزرسانی دستی» و «پاک‌سازی کامل» با تقسیم عرض متوازن
        memory_actions_row = QHBoxLayout()
        memory_actions_row.setContentsMargins(0, 0, 0, 0)
        memory_actions_row.setSpacing(8)

        self.btn_sync_memory = QPushButton("🔄 به‌روزرسانی دستی")
        self.btn_sync_memory.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sync_memory.setObjectName("sortBtn")
        self._configure_responsive_button(self.btn_sync_memory)
        self.btn_sync_memory.setToolTip(
            "تحلیل و همگام‌سازی تمام گفتگوهای همگام‌نشده در پس‌زمینه (بدون کد و اجزای UI)"
        )
        self.btn_sync_memory.clicked.connect(self._on_manual_sync_memory_clicked)

        self.btn_clear_memory = QPushButton("🗑️ پاک‌سازی کامل")
        self.btn_clear_memory.setObjectName("dangerBtn")
        self.btn_clear_memory.setCursor(Qt.CursorShape.PointingHandCursor)
        self._configure_responsive_button(self.btn_clear_memory)
        self.btn_clear_memory.setToolTip("حذف کامل متن حافظه میان‌چتی ذخیره‌شده")
        self.btn_clear_memory.clicked.connect(self._on_clear_memory_clicked)

        memory_actions_row.addWidget(self.btn_sync_memory, stretch=1)
        memory_actions_row.addWidget(self.btn_clear_memory, stretch=1)
        memory_section_layout.addLayout(memory_actions_row)

        content_layout.addLayout(memory_section_layout)

        # خط جداکننده
        divider_memory = QFrame()
        divider_memory.setObjectName("divider")
        content_layout.addWidget(divider_memory)

        # --- بخش تنظیمات کلیدهای دسترسی (API Keys) ---
        api_title = self._make_responsive_label("تنظیمات اتصال (API Keys):", "sectionTitle")
        content_layout.addWidget(api_title)

        main_api_layout = QVBoxLayout()
        main_api_layout.setSpacing(8)
        main_api_label = self._make_responsive_label("کلید اصلی (پیش‌فرض):", "fieldLabel")

        self.main_api_input = QLineEdit()
        self.main_api_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.main_api_input.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.main_api_input.setPlaceholderText("sk-...")
        self._configure_responsive_line_edit(self.main_api_input)
        main_api_layout.addWidget(main_api_label)
        main_api_layout.addWidget(self.main_api_input)
        content_layout.addLayout(main_api_layout)

        groq_api_layout = QVBoxLayout()
        groq_api_layout.setSpacing(8)
        groq_api_label = self._make_responsive_label("کلید جایگزین (Groq):", "fieldLabel")

        self.groq_api_input = QLineEdit()
        self.groq_api_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.groq_api_input.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.groq_api_input.setPlaceholderText("gsk_...")
        self._configure_responsive_line_edit(self.groq_api_input)
        groq_api_layout.addWidget(groq_api_label)
        groq_api_layout.addWidget(self.groq_api_input)
        content_layout.addLayout(groq_api_layout)

        # دکمه ذخیره کلیدها
        self.btn_save_keys = QPushButton(self._SAVE_KEYS_DEFAULT_TEXT)
        self.btn_save_keys.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_keys.setObjectName("sortBtn")
        self._configure_responsive_button(self.btn_save_keys)
        self.btn_save_keys.clicked.connect(self._on_save_api_keys)
        content_layout.addWidget(self.btn_save_keys)

        # خط جداکننده
        divider_api = QFrame()
        divider_api.setObjectName("divider")
        content_layout.addWidget(divider_api)

        # --- بخش تنظیمات رابط کاربری (UI) ---
        ui_title = self._make_responsive_label("قلم رابط کاربری:", "sectionTitle")
        content_layout.addWidget(ui_title)

        ui_font_layout = QVBoxLayout()
        ui_font_layout.setSpacing(8)
        ui_font_label = self._make_responsive_label("فونت منوها:", "fieldLabel")

        self.ui_font_combo = QComboBox()
        self.ui_font_combo.addItems(list(self.available_fonts.keys()))
        self._configure_responsive_combo(self.ui_font_combo)
        self.ui_font_combo.currentTextChanged.connect(self._on_ui_font_selected)

        ui_font_layout.addWidget(ui_font_label)
        ui_font_layout.addWidget(self.ui_font_combo)
        content_layout.addLayout(ui_font_layout)

        ui_size_layout = QVBoxLayout()
        ui_size_layout.setSpacing(8)
        ui_size_label = self._make_responsive_label("اندازه متون منوها:", "fieldLabel")

        self.ui_size_slider = DiscreteSlider()
        self.ui_size_slider.valueChanged.connect(self._on_ui_size_selected)
        self.ui_size_slider.setFixedHeight(30)

        ui_size_layout.addWidget(ui_size_label)
        ui_size_layout.addWidget(self.ui_size_slider)
        content_layout.addLayout(ui_size_layout)

        # خط جداکننده
        divider2 = QFrame()
        divider2.setObjectName("divider")
        content_layout.addWidget(divider2)

        # --- بخش تنظیمات محیط گفتگو (Chat) ---
        chat_title = self._make_responsive_label("قلم محیط گفتگو:", "sectionTitle")
        content_layout.addWidget(chat_title)

        chat_font_layout = QVBoxLayout()
        chat_font_layout.setSpacing(8)
        chat_font_label = self._make_responsive_label("فونت پیام‌ها:", "fieldLabel")

        self.chat_font_combo = QComboBox()
        self.chat_font_combo.addItems(list(self.available_fonts.keys()))
        self._configure_responsive_combo(self.chat_font_combo)
        self.chat_font_combo.currentTextChanged.connect(self._on_chat_font_selected)

        chat_font_layout.addWidget(chat_font_label)
        chat_font_layout.addWidget(self.chat_font_combo)
        content_layout.addLayout(chat_font_layout)

        chat_size_layout = QVBoxLayout()
        chat_size_layout.setSpacing(8)
        chat_size_label = self._make_responsive_label("اندازه متون پیام‌ها:", "fieldLabel")

        self.chat_size_slider = DiscreteSlider()
        self.chat_size_slider.valueChanged.connect(self._on_chat_size_selected)
        self.chat_size_slider.setFixedHeight(30)

        chat_size_layout.addWidget(chat_size_label)
        chat_size_layout.addWidget(self.chat_size_slider)
        content_layout.addLayout(chat_size_layout)

        # خط جداکننده
        divider3 = QFrame()
        divider3.setObjectName("divider")
        content_layout.addWidget(divider3)

        # --- بخش تنظیمات مسیر ذخیره خروجی‌ها (PDF و Markdown) ---
        pdf_title = self._make_responsive_label("مسیر ذخیره خروجی‌ها (PDF و Markdown):", "sectionTitle")
        content_layout.addWidget(pdf_title)

        pdf_path_layout = QVBoxLayout()
        pdf_path_layout.setSpacing(8)
        pdf_path_label = self._make_responsive_label("پوشه مشترک ذخیره فایل‌های خروجی:", "fieldLabel")

        self.export_path_hint = self._make_responsive_label(
            "تمام فایل‌های PDF و Markdown دانلودشده از پیام‌ها به‌طور خودکار در این پوشه ذخیره می‌شوند.",
            object_name="settingsHintLabel",
            word_wrap=True,
        )

        pdf_row = QHBoxLayout()
        pdf_row.setContentsMargins(0, 0, 0, 0)
        pdf_row.setSpacing(8)

        self.pdf_path_input = QLineEdit()
        self.pdf_path_input.setReadOnly(True)
        self.pdf_path_input.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.pdf_path_input.setPlaceholderText("مسیری انتخاب نشده است...")
        self.pdf_path_input.setToolTip(
            "مسیر پوشه مشترک ذخیره خودکار فایل‌های PDF و Markdown دانلودشده از پیام‌ها"
        )
        self._configure_responsive_line_edit(self.pdf_path_input)

        self.btn_select_pdf_dir = QPushButton("انتخاب پوشه")
        self.btn_select_pdf_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_select_pdf_dir.setObjectName("sortBtn")
        self.btn_select_pdf_dir.setToolTip(
            "انتخاب یا تغییر پوشه مشترک برای ذخیره خودکار تمام فایل‌های PDF و Markdown"
        )
        self.btn_select_pdf_dir.setMinimumWidth(0)
        self.btn_select_pdf_dir.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.btn_select_pdf_dir.clicked.connect(self._on_select_pdf_dir)

        pdf_row.addWidget(self.pdf_path_input, stretch=1)
        pdf_row.addWidget(self.btn_select_pdf_dir)

        pdf_path_layout.addWidget(pdf_path_label)
        pdf_path_layout.addWidget(self.export_path_hint)
        pdf_path_layout.addLayout(pdf_row)
        content_layout.addLayout(pdf_path_layout)

        # خط جداکننده و دکمه بازپخش راهنمای تعاملی برنامه
        divider4 = QFrame()
        divider4.setObjectName("divider")
        content_layout.addWidget(divider4)

        self.btn_replay_tour = QPushButton("🧭 شروع مجدد راهنمای تعاملی (F1)")
        self.btn_replay_tour.setObjectName("sortBtn")
        self.btn_replay_tour.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_replay_tour.setToolTip("اجرای مجدد راهنمای تعاملی شناور برای آشنایی با بخش‌های برنامه")
        self._configure_responsive_button(self.btn_replay_tour)
        self.btn_replay_tour.clicked.connect(self.tour_requested.emit)
        content_layout.addWidget(self.btn_replay_tour)

        content_layout.addStretch(1)
        self.scroll_area.setWidget(self.content_widget)
        exp_layout.addWidget(self.scroll_area, stretch=1)

    def _load_saved_settings(self) -> None:
        # بارگذاری تم و رنگ
        saved_theme, saved_color = storage.get_theme_settings()

        theme_text = REV_THEME_MAP.get(saved_theme, "تاریک (Dark)")
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentText(theme_text)
        self.theme_combo.blockSignals(False)

        color_text = REV_COLOR_MAP.get(saved_color, "قرمز (پیش‌فرض)")
        self._prev_color_text = color_text
        self.color_combo.blockSignals(True)
        self.color_combo.setCurrentText(color_text)
        self.color_combo.blockSignals(False)

        # بارگذاری وضعیت و متن حافظه میان‌چتی (Cross-Chat Memory)
        mem_enabled = storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
        self.memory_enable_switch.blockSignals(True)
        self.memory_enable_switch.setChecked(mem_enabled)
        self.memory_enable_switch.blockSignals(False)
        self.refresh_memory_display(force=True)

        # بارگذاری کلیدهای شخصی ذخیره‌شده در سیستم (API Keys)
        saved_main_key = storage.get_setting("user_main_api_key", "")
        if saved_main_key:
            self.main_api_input.setText(saved_main_key)

        saved_groq_key = storage.get_setting("user_groq_api_key", "")
        if saved_groq_key:
            self.groq_api_input.setText(saved_groq_key)

        # بارگذاری تنظیمات رابط کاربری
        saved_ui_font = storage.get_setting("ui_font_family", "سیستم (پیش‌فرض)").strip() or "سیستم (پیش‌فرض)"
        if saved_ui_font in self.available_fonts:
            self.ui_font_combo.blockSignals(True)
            self.ui_font_combo.setCurrentText(saved_ui_font)
            self.ui_font_combo.blockSignals(False)

        try:
            saved_ui_size = int(storage.get_setting("ui_font_size", "3"))
        except ValueError:
            saved_ui_size = 3
        saved_ui_size = max(1, min(5, saved_ui_size))
        self.ui_size_slider.blockSignals(True)
        self.ui_size_slider.setValue(saved_ui_size)
        self.ui_size_slider.blockSignals(False)

        # بارگذاری تنظیمات محیط چت (ارث‌بری هم‌تراز با storage.get_chat_font در صورت تعیین نشدن جداگانه)
        saved_chat_font = storage.get_setting("chat_font_family", saved_ui_font).strip() or saved_ui_font
        if saved_chat_font in self.available_fonts:
            self.chat_font_combo.blockSignals(True)
            self.chat_font_combo.setCurrentText(saved_chat_font)
            self.chat_font_combo.blockSignals(False)

        try:
            saved_chat_size = int(storage.get_setting("chat_font_size", "3"))
        except ValueError:
            saved_chat_size = 3
        saved_chat_size = max(1, min(5, saved_chat_size))
        self.chat_size_slider.blockSignals(True)
        self.chat_size_slider.setValue(saved_chat_size)
        self.chat_size_slider.blockSignals(False)

        # بارگذاری مسیر ذخیره خروجی‌ها (PDF و Markdown)
        saved_pdf_path = storage.get_setting("pdf_export_path", "")
        if saved_pdf_path:
            self.pdf_path_input.setText(saved_pdf_path)

    # ========================================================================
    # متدهای استاندارد Delegation به میزبان کشویی واحد در MainWindow
    # ========================================================================

    def is_expanded(self) -> bool:
        """بررسی باز بودن پنل تنظیمات از طریق میزبان کشویی پنجره اصلی."""
        win = self.window()
        if win is not None and win is not self and hasattr(win, "is_left_drawer_open"):
            return bool(win.is_left_drawer_open("settings"))
        return bool(self.isVisible())

    def open_panel(self, parent_width: Optional[int] = None) -> None:
        """درخواست باز کردن صفحه تنظیمات درون میزبان کشویی پنجره اصلی."""
        win = self.window()
        if win is not None and win is not self and hasattr(win, "open_left_drawer"):
            win.open_left_drawer("settings", parent_width=parent_width)
            return
        self.refresh_memory_display(force=False)
        self.refresh_export_path()
        self.show()

    def close_panel(self) -> None:
        """درخواست بستن پنل تنظیمات از طریق میزبان کشویی پنجره اصلی یا سیگنال `close_requested`."""
        win = self.window()
        if win is not None and win is not self and hasattr(win, "close_left_drawer"):
            win.close_left_drawer()
            return
        self.close_requested.emit()

    def toggle_drawer(self, parent_width: Optional[int] = None) -> None:
        """باز یا بسته کردن کشوی تنظیمات (مورد استفاده در ShortcutManager)."""
        win = self.window()
        if win is not None and win is not self and hasattr(win, "toggle_left_drawer"):
            win.toggle_left_drawer("settings")
            return
        if self.is_expanded():
            self.close_panel()
        else:
            self.open_panel(parent_width)

    def sync_width(self, parent_width: int) -> None:
        """همگام‌سازی عرض کشو از طریق میزبان کشویی پنجره اصلی."""
        win = self.window()
        if win is not None and win is not self and hasattr(win, "_sync_left_drawer_width"):
            win._sync_left_drawer_width(parent_width)

    # ========================================================================
    # همگام‌سازی کامل استایل پنل با پالت واحد تم (بدون ویژگی‌های نامعتبر QSS)
    # ========================================================================

    def apply_theme(self, palette: Optional[Dict[str, str]] = None) -> None:
        """اعمال یکپارچه QSS استاندارد Qt 6 روی کنترل‌های پنل تنظیمات بر اساس پالت تم فعال."""
        pal = palette if isinstance(palette, dict) else get_theme_palette()
        self.setStyleSheet(f"""
            QFrame#settingsPanel {{
                background-color: transparent;
                border: none;
            }}
            QLabel#settingsHintLabel {{
                color: {pal['muted']};
                font-size: 11px;
                background: transparent;
                border: none;
            }}
            QLineEdit {{
                background-color: rgba({pal['text_rgb']}, 0.08);
                border: 1px solid rgba({pal['text_rgb']}, 0.22);
                border-radius: 6px;
                padding: 6px;
                color: {pal['text']};
            }}
            QLineEdit:focus {{
                border: 1px solid {pal['accent']};
            }}
            QTextEdit#memorySummaryEdit {{
                background-color: rgba({pal['text_rgb']}, 0.08);
                border: 1px solid rgba({pal['text_rgb']}, 0.22);
                border-radius: 8px;
                padding: 8px;
                color: {pal['text']};
                font-size: 12px;
            }}
            QTextEdit#memorySummaryEdit:focus {{
                border: 1px solid {pal['accent']};
            }}
            QCheckBox#memoryEnableSwitch {{
                spacing: 8px;
                font-weight: bold;
                color: {pal['text']};
                background: transparent;
            }}
            QCheckBox#memoryEnableSwitch::indicator {{
                width: 38px;
                height: 20px;
                border-radius: 10px;
                border: 1px solid rgba({pal['text_rgb']}, 0.35);
                background-color: rgba({pal['text_rgb']}, 0.16);
            }}
            QCheckBox#memoryEnableSwitch::indicator:checked {{
                background-color: #10b981;
                border: 1px solid #10b981;
            }}
            QPushButton#sortBtn {{
                background-color: rgba({pal['text_rgb']}, 0.10);
                color: {pal['text']};
                border: 1px solid rgba({pal['text_rgb']}, 0.22);
                border-radius: 6px;
                padding: 6px 6px;
                font-size: 12px;
            }}
            QPushButton#sortBtn:hover {{
                background-color: rgba({pal['text_rgb']}, 0.18);
                border: 1px solid {pal['accent']};
            }}
            QPushButton#sortBtn:disabled {{
                color: {pal['muted']};
                background-color: rgba({pal['text_rgb']}, 0.04);
                border: 1px solid rgba({pal['text_rgb']}, 0.12);
            }}
            QPushButton#sortBtn[flatClose="true"] {{
                background-color: transparent;
                color: {pal['muted']};
                border: none;
                border-radius: 6px;
                padding: 0px;
            }}
            QPushButton#sortBtn[flatClose="true"]:hover {{
                background-color: {pal['hover']};
                color: {pal['text']};
                border: none;
            }}
            QPushButton#dangerBtn {{
                background-color: rgba(239, 68, 68, 0.14);
                color: #ef4444;
                border: 1px solid rgba(239, 68, 68, 0.40);
                border-radius: 6px;
                padding: 6px 6px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton#dangerBtn:hover {{
                background-color: #ef4444;
                color: #ffffff;
                border: 1px solid #ef4444;
            }}
            QPushButton#dangerBtn:disabled {{
                color: rgba(239, 68, 68, 0.45);
                background-color: rgba(239, 68, 68, 0.06);
                border: 1px solid rgba(239, 68, 68, 0.20);
            }}
        """)

    reload_theme = apply_theme

    # ========================================================================
    # متدهای مدیریت حافظه بلندمدت میان‌چتی (Cross-Chat Memory Controls)
    # ========================================================================

    def _on_memory_toggle_changed(self, checked: bool) -> None:
        """ذخیره وضعیت روشن/خاموش حافظه میان‌چتی در SQLite و اطلاع‌رسانی به MainWindow."""
        enabled = bool(checked)
        if hasattr(storage, "set_memory_enabled"):
            storage.set_memory_enabled(enabled)
        else:
            storage.set_setting("memory_enabled", "1" if enabled else "0")

        self._update_memory_status_text()
        self.memory_enabled_changed.emit(enabled)

    def _on_memory_text_changed(self) -> None:
        """ردیابی ویرایش‌های ذخیره‌نشده کاربر در کادر حافظه."""
        self._memory_dirty = True

    def _reset_memory_save_button_text(self) -> None:
        """بازگرداندن قطعی متن دکمه ذخیره حافظه به مقدار ثابت اولیه."""
        try:
            self.btn_save_memory.setText(self._SAVE_MEMORY_DEFAULT_TEXT)
        except RuntimeError:
            pass

    def _on_save_memory_manual(self) -> None:
        """ذخیره ویرایش دستی کاربر روی متن حافظه میان‌چتی در SQLite با تایمر ضدتداخل."""
        edited_text = self.memory_text_edit.toPlainText().strip()
        if hasattr(storage, "update_user_memory_manual"):
            storage.update_user_memory_manual(edited_text)
        else:
            storage.set_setting("user_memory_summary", edited_text)

        self._memory_dirty = False
        self._update_memory_status_text()
        self.memory_manual_saved.emit(edited_text)

        self._memory_save_feedback_timer.stop()
        self.btn_save_memory.setText("✅ حافظه ذخیره شد")
        self._memory_save_feedback_timer.start(2000)

    def _on_manual_sync_memory_clicked(self) -> None:
        """درخواست به‌روزرسانی دستی و همگام‌سازی تاریخچه چت‌ها از طریق MemorySyncWorker."""
        if self._is_memory_syncing:
            return
        if self._memory_dirty:
            edited_text = self.memory_text_edit.toPlainText().strip()
            if hasattr(storage, "update_user_memory_manual"):
                storage.update_user_memory_manual(edited_text)
            self._memory_dirty = False

        self.memory_manual_sync_requested.emit()

    def _on_clear_memory_clicked(self) -> None:
        """پاک‌سازی کامل حافظه میان‌چتی پس از دریافت تاییدیه صریح از کاربر."""
        if self._is_memory_syncing:
            return

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("تایید پاک‌سازی حافظه میان‌چتی")
        msg_box.setIcon(QMessageBox.Icon.Warning)
        msg_box.setText(
            "آیا از پاک‌سازی کامل حافظه میان‌چتی مطمئن هستید؟\n\n"
            "این عملیات تمام شناخت ثبت‌شده از پروژه‌ها، ابزارها و سبک یادگیری شما را حذف می‌کند "
            "(تاریخچه گفتگوها و کارنامه آزمون تعیین سطح شما دست‌نخورده باقی می‌مانند)."
        )
        msg_box.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        btn_yes = msg_box.addButton("بله، پاک‌سازی کامل", QMessageBox.ButtonRole.DestructiveRole)
        msg_box.addButton("انصراف", QMessageBox.ButtonRole.RejectRole)
        msg_box.exec()

        if msg_box.clickedButton() != btn_yes:
            return

        if hasattr(storage, "clear_user_memory"):
            storage.clear_user_memory(reset_sync_pointers=False)
        else:
            storage.set_setting("user_memory_summary", "")

        self._memory_dirty = False
        self.refresh_memory_display(summary_text="", force=True)
        self.memory_cleared.emit()

    def _update_memory_status_text(self, custom_status: str = "") -> None:
        """به‌روزرسانی برچسب وضعیت و زمان آخرین همگام‌سازی حافظه."""
        if not hasattr(self, "memory_status_label"):
            return

        if custom_status:
            self.memory_status_label.setText(custom_status)
            return

        is_on = self.memory_enable_switch.isChecked()
        mem_text = storage.get_user_memory() if hasattr(storage, "get_user_memory") else ""
        updated_at = storage.get_user_memory_updated_at() if hasattr(storage, "get_user_memory_updated_at") else ""

        if not is_on:
            self.memory_status_label.setText("وضعیت: خاموش (به مدل ارسال نمی‌شود)")
        elif not mem_text:
            self.memory_status_label.setText("وضعیت: فعال — هنوز حافظه‌ای ثبت نشده است.")
        elif updated_at:
            self.memory_status_label.setText(f"وضعیت: فعال | آخرین به‌روزرسانی: {updated_at}")
        else:
            self.memory_status_label.setText("وضعیت: فعال و آماده تزریق در گفتگوها")

    def refresh_memory_display(self, summary_text: Optional[str] = None, force: bool = False) -> None:
        """همگام‌سازی نمایشگر QTextEdit با آخرین متن حافظه ذخیره‌شده در دیتابیس."""
        if not hasattr(self, "memory_text_edit"):
            return

        if self._memory_dirty and not force:
            self._update_memory_status_text()
            return

        if summary_text is None:
            summary_text = storage.get_user_memory() if hasattr(storage, "get_user_memory") else ""

        self.memory_text_edit.blockSignals(True)
        self.memory_text_edit.setPlainText(str(summary_text or ""))
        self.memory_text_edit.blockSignals(False)
        self._memory_dirty = False
        self._update_memory_status_text()

    def set_memory_syncing(self, is_syncing: bool, status_text: str = "") -> None:
        """به‌روزرسانی حالت در حال همگام‌سازی روی دکمه‌ها و برچسب وضعیت بخش حافظه."""
        self._is_memory_syncing = bool(is_syncing)
        if not hasattr(self, "btn_sync_memory"):
            return

        self.btn_sync_memory.setEnabled(not self._is_memory_syncing)
        self.btn_clear_memory.setEnabled(not self._is_memory_syncing)
        self.btn_save_memory.setEnabled(not self._is_memory_syncing)

        if self._is_memory_syncing:
            self.btn_sync_memory.setText("⏳ در حال همگام‌سازی...")
            self._update_memory_status_text(status_text or "⏳ ساب‌ایجنت در حال تحلیل گفتگوها در پس‌زمینه است...")
        else:
            self.btn_sync_memory.setText("🔄 به‌روزرسانی دستی")
            self._update_memory_status_text(status_text)

    # ========================================================================
    # مدیریت کلیدهای API، پوشه مشترک خروجی‌ها، تم، رنگ و فونت
    # ========================================================================

    def _reset_api_keys_button_text(self) -> None:
        """بازگرداندن قطعی متن دکمه ذخیره کلیدهای API به مقدار ثابت اولیه."""
        try:
            self.btn_save_keys.setText(self._SAVE_KEYS_DEFAULT_TEXT)
        except RuntimeError:
            pass

    def _on_save_api_keys(self) -> None:
        """ذخیره کلیدهای کاربر در دیتابیس محلی و نمایش بازخورد موقت ضدتداخل روی دکمه."""
        main_key = self.main_api_input.text().strip()
        groq_key = self.groq_api_input.text().strip()

        storage.set_setting("user_main_api_key", main_key)
        storage.set_setting("user_groq_api_key", groq_key)

        self.api_keys_updated.emit()

        self._api_keys_feedback_timer.stop()
        self.btn_save_keys.setText("✅ ذخیره شد")
        self._api_keys_feedback_timer.start(2000)

    def refresh_export_path(self, export_path: Optional[str] = None) -> None:
        """همگام‌سازی فیلد نمایش مسیر پوشه مشترک خروجی‌ها (PDF و Markdown) با دیتابیس."""
        if not hasattr(self, "pdf_path_input"):
            return
        resolved = (
            str(export_path).strip()
            if export_path is not None
            else str(storage.get_setting("pdf_export_path", "") or "").strip()
        )
        self.pdf_path_input.setText(resolved)

    def _on_select_pdf_dir(self) -> None:
        dir_path = QFileDialog.getExistingDirectory(
            self, "انتخاب پوشه ذخیره خروجی‌ها (PDF و Markdown)"
        )
        if dir_path:
            storage.set_setting("pdf_export_path", dir_path)
            self.pdf_path_input.setText(dir_path)

    def _on_theme_changed(self, text: str) -> None:
        mode = THEME_MAP.get(text, "dark")
        current_color = COLOR_MAP.get(self.color_combo.currentText(), "red")
        storage.set_theme_settings(mode, current_color)

        self.apply_theme()
        self.theme_mode_changed.emit(mode)

    def _on_color_changed(self, text: str) -> None:
        if text == "+ افزودن رنگ جدید...":
            self._handle_add_custom_color()
            return

        if text in COLOR_MAP:
            self._prev_color_text = text
            current_mode = THEME_MAP.get(self.theme_combo.currentText(), "dark")
            color = COLOR_MAP.get(text, "red")
            storage.set_theme_settings(current_mode, color)
            self.apply_theme()
            self.accent_color_changed.emit(color)

    def _handle_add_custom_color(self) -> None:
        """باز کردن دیالوگ رنگ، دریافت نام رنگ از کاربر و ذخیره‌ی آن در سیستم."""
        color = QColorDialog.getColor(Qt.GlobalColor.white, self, "انتخاب رنگ سفارشی")

        if color.isValid():
            hex_code = color.name()

            name, ok = QInputDialog.getText(
                self,
                "نام رنگ",
                "یک نام برای این رنگ وارد کنید:",
                QLineEdit.EchoMode.Normal,
                "رنگ سفارشی من",
            )

            if ok and name.strip():
                name = name.strip()
                if name in COLOR_MAP or name == "+ افزودن رنگ جدید...":
                    name = name + " (سفارشی)"

                internal_key = f"custom_{hex_code.replace('#', '')}"

                COLOR_MAP[name] = internal_key
                REV_COLOR_MAP[internal_key] = name
                add_custom_accent(internal_key, hex_code)

                customs_json = storage.get_setting("custom_accents", "{}")
                try:
                    customs = json.loads(customs_json)
                    if not isinstance(customs, dict):
                        customs = {}
                except Exception:
                    customs = {}

                customs[name] = hex_code
                storage.set_setting("custom_accents", json.dumps(customs, ensure_ascii=False))
                ensure_custom_accents_loaded(force=True)

                self.color_combo.blockSignals(True)
                self.color_combo.clear()
                self.color_combo.addItems(list(COLOR_MAP.keys()))
                self.color_combo.addItem("+ افزودن رنگ جدید...")
                self.color_combo.setCurrentText(name)
                self.color_combo.blockSignals(False)

                self._prev_color_text = name

                current_mode = THEME_MAP.get(self.theme_combo.currentText(), "dark")
                storage.set_theme_settings(current_mode, internal_key)
                self.apply_theme()
                self.accent_color_changed.emit(internal_key)
                return

        # در صورتی که کاربر دیالوگ را ببندد (کنسل کند)، رنگ قبلی را برمی‌گردانیم
        self.color_combo.blockSignals(True)
        self.color_combo.setCurrentText(self._prev_color_text)
        self.color_combo.blockSignals(False)

    def _on_ui_font_selected(self, font_name: str) -> None:
        storage.set_setting("ui_font_family", font_name)
        if not storage.get_setting("chat_font_family", "").strip() and font_name in self.available_fonts:
            self.chat_font_combo.blockSignals(True)
            self.chat_font_combo.setCurrentText(font_name)
            self.chat_font_combo.blockSignals(False)
        self.ui_font_changed.emit(font_name)

    def _on_ui_size_selected(self, size_val: int) -> None:
        storage.set_setting("ui_font_size", str(size_val))
        self.ui_font_size_changed.emit(size_val)

    def _on_chat_font_selected(self, font_name: str) -> None:
        storage.set_setting("chat_font_family", font_name)
        self.chat_font_changed.emit(font_name)

    def _on_chat_size_selected(self, size_val: int) -> None:
        storage.set_setting("chat_font_size", str(size_val))
        self.chat_font_size_changed.emit(size_val)

    # ========================================================================
    # توابع کمکی (Helper Methods) برای تعامل با ShortcutManager
    # ========================================================================

    def set_theme_from_shortcut(self, mode_name: str) -> None:
        """تغییر مستقیم تم از طریق کلیدهای میانبر."""
        text = REV_THEME_MAP.get(mode_name)
        if text:
            self.theme_combo.setCurrentText(text)

    def toggle_theme_from_shortcut(self) -> None:
        """چرخش بین حالت‌های مختلف تم در منوی کشویی."""
        current = self.theme_combo.currentIndex()
        next_idx = (current + 1) % self.theme_combo.count()
        self.theme_combo.setCurrentIndex(next_idx)

    def step_ui_font(self, step: int) -> None:
        """حرکت دادن اسلایدر سایز فونت منوها."""
        current = self.ui_size_slider.value()
        new_val = max(self.ui_size_slider.minimum(), min(self.ui_size_slider.maximum(), current + step))
        self.ui_size_slider.setValue(new_val)

    def step_chat_font(self, step: int) -> None:
        """حرکت دادن اسلایدر سایز فونت پیام‌های چت."""
        current = self.chat_size_slider.value()
        new_val = max(self.chat_size_slider.minimum(), min(self.chat_size_slider.maximum(), current + step))
        self.chat_size_slider.setValue(new_val)