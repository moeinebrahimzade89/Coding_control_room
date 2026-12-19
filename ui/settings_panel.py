"""
کامپوننت پنل تنظیمات کشویی (Sliding Drawer) - معماری لایه‌بندی شده (مسیر: ui/settings_panel.py)
مسئولیت‌ها:
۱. مدیریت انیمیشن باز و بسته شدن پنل با عرض پویا (متناسب با عرض پنجره اصلی و نیاز محتوا).
۲. نمایش فیلدهای تنظیمات مجزا (رنگ، پوسته، رابط کاربری و محیط گفتگو) بدون اسکرول افقی.
۳. خواندن و ذخیره مستقیم تنظیمات در دیتابیس از طریق ماژول data.storage.
۴. ارسال سیگنال‌های تفکیک‌شده به main.py هنگام اعمال تغییرات.
۵. پشتیبانی از اضافه کردن رنگ سفارشی و تنظیم مسیر مشترک ذخیره خروجی‌ها (PDF و Markdown).
۶. مدیریت کلیدهای شخصی API کاربر و اطلاع‌رسانی به هسته شبکه.
۷. بخش «مدیریت حافظه میان‌چتی» (Cross-Chat Memory):
   - سوییچ روشن/خاموش کردن حافظه میان‌چتی (memory_enabled)
   - کادر QTextEdit قابل ویرایش جهت مشاهده و اصلاح دستی متن حافظه (user_memory_summary)
   - دکمه «ذخیره تغییرات»، دکمه «به‌روزرسانی دستی» (اتصال به MemorySyncWorker) و دکمه «پاک‌سازی کامل» با تاییدیه.
۸. پویاسازی عرض پنل و همگام‌سازی زنده (`compute_target_width` و `sync_width`) هنگام تغییر ابعاد پنجره اصلی.
"""

import json
from typing import Optional

from PySide6.QtCore import (
    Qt, Signal, QPropertyAnimation, QParallelAnimationGroup, QEasingCurve, QSize, QTimer
)
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import (
    QFrame, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QSlider, QScrollArea, QColorDialog, QInputDialog, QLineEdit,
    QFileDialog, QCheckBox, QTextEdit, QMessageBox, QSizePolicy
)

# ایمپورت‌ها بر اساس معماری جدید
from data import storage
from ui.widgets import RIGHT, force_rtl, get_theme_icon, add_custom_accent

# مپ کردن نام‌های نمایشی به مقادیر داخلی
THEME_MAP = {
    "تاریک (Dark)": "dark",
    "روشن (Light)": "light",
    "سیستم (System)": "system",
    "تطبیقی (Adaptive)": "adaptive"
}
REV_THEME_MAP = {v: k for k, v in THEME_MAP.items()}

# لیست پایه‌ی رنگ‌ها
COLOR_MAP = {
    "قرمز (پیش‌فرض)": "red",
    "آبی": "blue",
    "سبز": "green",
    "نارنجی": "orange",
    "زرد": "yellow",
    "بنفش": "purple",
    "صورتی": "pink",
    "مشکی": "black",
    "قهوه‌ای": "brown",
    "سرمه‌ای": "navy"
}
REV_COLOR_MAP = {v: k for k, v in COLOR_MAP.items()}


class DiscreteSlider(QSlider):
    """نوار لغزان سفارشی با 5 نقطه و یک دستگیره برای انتخاب سایز"""
    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self.setMinimum(1)
        self.setMaximum(5)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setLayoutDirection(Qt.LeftToRight)
        self.setStyleSheet("background: transparent;")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        margin = 14
        usable_width = self.width() - 2 * margin
        if usable_width <= 0:
            return
        y_center = self.height() // 2

        track_height = 6
        painter.setPen(Qt.NoPen)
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

    def _update_value_from_x(self, pos_x: float):
        """محاسبه و تنظیم پله اسلایدر بر اساس مختصات افقی موس (جلوگیری از تکرار کد)"""
        margin = 14
        usable_width = self.width() - 2 * margin
        if usable_width <= 0:
            return
        click_x = min(max(pos_x - margin, 0), usable_width)
        steps = self.maximum() - self.minimum()
        val = self.minimum() + round((click_x / usable_width) * steps)
        self.setValue(int(val))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._update_value_from_x(event.position().x())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self._update_value_from_x(event.position().x())
            event.accept()
        else:
            super().mouseMoveEvent(event)


class SettingsDrawer(QFrame):
    # ثابت‌های معماری عرض پویا (جمع‌وجور و متناسب با ابعاد پنجره بدون اسکرول افقی)
    COLLAPSED_WIDTH = 50
    MIN_EXPANDED_WIDTH = 300
    MAX_EXPANDED_WIDTH = 390
    WINDOW_WIDTH_RATIO = 0.21
    MAX_WINDOW_WIDTH_RATIO = 0.30
    CONTENT_EXTRA_MARGIN = 22

    # سیگنال‌های تفکیک‌شده برای بخش‌های مختلف تنظیمات
    ui_font_changed = Signal(str)
    ui_font_size_changed = Signal(int)
    chat_font_changed = Signal(str)
    chat_font_size_changed = Signal(int)
    theme_mode_changed = Signal(str)
    accent_color_changed = Signal(str)

    # سیگنال برای اطلاع‌رسانی در مورد تغییر کلیدهای API
    api_keys_updated = Signal()

    # سیگنال باز کردن یا جابه‌جایی به صفحه آزمون هوشمند تعیین سطح
    assessment_requested = Signal()

    # سیگنال درخواست باز کردن کشو (برای هماهنگی اختیاری با پنجره اصلی جهت پاس دادن عرض لحظه‌ای)
    open_requested = Signal()

    # سیگنال‌های همگام‌سازی لحظه‌ای عرض و وضعیت کشو با چیدمان QSplitter در پنجره اصلی
    width_changed = Signal(int)
    drawer_toggled = Signal(bool)

    # سیگنال‌های بخش مدیریت حافظه بلندمدت میان‌چتی (Cross-Chat Memory)
    memory_enabled_changed = Signal(bool)
    memory_manual_sync_requested = Signal()
    memory_manual_saved = Signal(str)
    memory_cleared = Signal()

    # استایل‌های مشترک بدون min-width یا max-width ثابت جهت رشد کامل و واکنش‌گرا
    _INPUT_STYLE = """
        QLineEdit {
            background-color: rgba(128, 128, 128, 0.1);
            border: 1px solid rgba(128, 128, 128, 0.3);
            border-radius: 6px;
            padding: 6px;
            color: inherit;
        }
    """
    _TEXTEDIT_STYLE = """
        QTextEdit {
            background-color: rgba(128, 128, 128, 0.10);
            border: 1px solid rgba(128, 128, 128, 0.30);
            border-radius: 8px;
            padding: 8px;
            color: inherit;
            font-size: 12px;
        }
        QTextEdit:focus {
            border: 1px solid rgba(128, 128, 128, 0.65);
        }
    """
    _BTN_STYLE = """
        QPushButton {
            background-color: rgba(128, 128, 128, 0.15);
            border: 1px solid rgba(128, 128, 128, 0.3);
            border-radius: 6px;
            padding: 6px 6px;
            font-size: 12px;
        }
        QPushButton:hover {
            background-color: rgba(128, 128, 128, 0.3);
        }
        QPushButton:disabled {
            opacity: 0.55;
        }
    """
    _DANGER_BTN_STYLE = """
        QPushButton {
            background-color: rgba(239, 68, 68, 0.14);
            color: #ef4444;
            border: 1px solid rgba(239, 68, 68, 0.40);
            border-radius: 6px;
            padding: 6px 6px;
            font-size: 12px;
            font-weight: bold;
        }
        QPushButton:hover {
            background-color: #ef4444;
            color: #ffffff;
            border: 1px solid #ef4444;
        }
        QPushButton:disabled {
            opacity: 0.5;
        }
    """
    _MEMORY_TOGGLE_STYLE = """
        QCheckBox {
            spacing: 8px;
            font-weight: bold;
            background: transparent;
        }
        QCheckBox::indicator {
            width: 38px;
            height: 20px;
            border-radius: 10px;
            border: 1px solid rgba(128, 128, 128, 0.45);
            background-color: rgba(128, 128, 128, 0.25);
        }
        QCheckBox::indicator:checked {
            background-color: #10b981;
            border: 1px solid #10b981;
        }
    """

    def __init__(self, available_fonts: dict, parent=None):
        super().__init__(parent)
        self.available_fonts = available_fonts

        self.setObjectName("settingsPanel")
        # مقداردهی اولیه با minimum/maximum به جای setFixedWidth تا عرض در حالت باز کاملاً پویا باشد
        self.setMinimumWidth(self.COLLAPSED_WIDTH)
        self.setMaximumWidth(self.COLLAPSED_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

        self.setLayoutDirection(Qt.RightToLeft)

        # وضعیت‌های داخلی کشو برای مدیریت انیمیشن پویا و همگام‌سازی زنده در resizeEvent
        self._is_expanded = False
        self._is_closing = False
        self.anim_group: Optional[QParallelAnimationGroup] = None
        self.anim_min: Optional[QPropertyAnimation] = None
        self.anim_max: Optional[QPropertyAnimation] = None

        # نگهداری مقدار قبلی رنگ برای زمانی که کاربر دیالوگ را کنسل می‌کند
        self._prev_color_text = "قرمز (پیش‌فرض)"
        self._assessment_active = False
        self._memory_dirty = False
        self._is_memory_syncing = False

        self._load_custom_colors_from_db()
        self._build_ui()
        self._load_saved_settings()

    def _load_custom_colors_from_db(self):
        """رنگ‌های سفارشی ذخیره شده در دیتابیس را خوانده و به پالت اضافه می‌کند"""
        customs_json = storage.get_setting("custom_accents", "{}")
        try:
            customs = json.loads(customs_json)
            for fa_name, hex_code in customs.items():
                internal_key = f"custom_{hex_code.replace('#', '')}"
                COLOR_MAP[fa_name] = internal_key
                REV_COLOR_MAP[internal_key] = fa_name
                add_custom_accent(internal_key, hex_code)
        except Exception:
            pass

    def update_icons(self, theme_mode: str):
        """تغییر پویا و لحظه‌ای رنگ آیکون چرخ‌دنده و آیکون آزمون تعیین سطح با ترجمه تم‌های سیستمی/تطبیقی به تم نهایی"""
        resolved_mode = storage.resolve_theme(theme_mode)
        self.btn_open.setIcon(get_theme_icon("Settings.svg", resolved_mode))
        if hasattr(self, "assessment_btn"):
            self.assessment_btn.setIcon(get_theme_icon("assessment.svg", resolved_mode))

    def set_assessment_active(self, active: bool):
        """تنظیم وضعیت فعال بودن صفحه آزمون تعیین سطح برای نمایش نشانگر خطی هم‌رنگ با Accent تم"""
        self._assessment_active = bool(active)
        if hasattr(self, "assessment_btn"):
            self.assessment_btn.setProperty("active", "true" if self._assessment_active else "false")
            self.assessment_btn.style().unpolish(self.assessment_btn)
            self.assessment_btn.style().polish(self.assessment_btn)

    @staticmethod
    def _make_responsive_label(text: str, object_name: str = "", word_wrap: bool = True) -> QLabel:
        """ساخت برچسب واکنش‌گرا با شکستن خط خودکار و بدون حداقل عرض مزاحم"""
        lbl = QLabel(text)
        if object_name:
            lbl.setObjectName(object_name)
        lbl.setWordWrap(word_wrap)
        lbl.setMinimumWidth(0)
        lbl.setAlignment(RIGHT | Qt.AlignVCenter)
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return lbl

    @staticmethod
    def _configure_responsive_combo(combo: QComboBox):
        """واکنش‌گرا کردن کومبوباکس تا هم‌عرض پنل کش بیاید و لبه چپ آن بریده نشود"""
        combo.setLayoutDirection(Qt.RightToLeft)
        combo.setMinimumWidth(0)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)

    @staticmethod
    def _configure_responsive_line_edit(line_edit: QLineEdit):
        """واکنش‌گرا کردن فیلد متنی برای انطباق کامل با عرض پویای پنل"""
        line_edit.setMinimumWidth(0)
        line_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    @staticmethod
    def _configure_responsive_button(button: QPushButton):
        """حذف عرض ثابت از دکمه‌ها و اعمال سیاست Expanding برای پر کردن یکنواخت عرض پنل"""
        button.setMinimumWidth(0)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ==========================================
        # ۱. ویجت حالت بسته (نوار عمودی سمت چپ: آیکون آزمون در بالا + آیکون تنظیمات در پایین)
        # ==========================================
        self.collapsed_widget = QWidget()
        self.collapsed_widget.setLayoutDirection(Qt.RightToLeft)

        col_layout = QVBoxLayout(self.collapsed_widget)
        col_layout.setContentsMargins(0, 12, 0, 20)
        col_layout.setSpacing(8)

        # دکمه آزمون تعیین سطح در بالاترین نقطه نوار عمودی سمت چپ (در تقارن با آیکون تنظیمات در پایین)
        self.assessment_btn = QPushButton()
        self.assessment_btn.setObjectName("assessmentToggleBtn")
        self.assessment_btn.setProperty("active", "false")
        self.assessment_btn.setFixedSize(50, 50)
        self.assessment_btn.setCursor(Qt.PointingHandCursor)
        self.assessment_btn.setIconSize(QSize(24, 24))
        self.assessment_btn.setToolTip("آزمون هوشمند تعیین سطح و کارنامه مهارتی")
        self.assessment_btn.clicked.connect(self.assessment_requested.emit)

        self.btn_open = QPushButton()
        self.btn_open.setObjectName("settingsToggleBtn")
        self.btn_open.setFixedSize(50, 50)
        self.btn_open.setCursor(Qt.PointingHandCursor)
        self.btn_open.setIconSize(QSize(24, 24))
        self.btn_open.setToolTip("تنظیمات برنامه (Ctrl+Alt+S)")
        self.btn_open.clicked.connect(self._on_open_button_clicked)

        col_layout.addWidget(self.assessment_btn, alignment=Qt.AlignTop | Qt.AlignHCenter)
        col_layout.addStretch(1)
        col_layout.addWidget(self.btn_open, alignment=Qt.AlignBottom | Qt.AlignHCenter)

        # ==========================================
        # ۲. ویجت حالت باز (همراه با ScrollArea بدون اسکرول افقی)
        # ==========================================
        self.expanded_widget = QWidget()
        self.expanded_widget.setLayoutDirection(Qt.RightToLeft)
        self.expanded_widget.setMinimumWidth(0)
        self.expanded_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.expanded_widget.hide()

        exp_layout = QVBoxLayout(self.expanded_widget)
        exp_layout.setContentsMargins(10, 14, 10, 14)
        exp_layout.setSpacing(12)

        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        title_label = self._make_responsive_label("تنظیمات", "activeChatLabel", word_wrap=False)

        self.btn_close = QPushButton("✖")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setObjectName("sortBtn")
        self.btn_close.clicked.connect(self.close_panel)

        header_layout.addWidget(title_label, stretch=1)
        header_layout.addWidget(self.btn_close)
        exp_layout.addLayout(header_layout)

        # ایجاد اسکرول اریا برای محتوای تنظیمات با حذف قطعی نوار اسکرول افقی
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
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
        self.memory_enable_switch.setCursor(Qt.PointingHandCursor)
        self.memory_enable_switch.setStyleSheet(self._MEMORY_TOGGLE_STYLE)
        self.memory_enable_switch.setToolTip(
            "در حالت روشن، شناخت انباشته از پروژه‌ها، ابزارها و سبک یادگیری شما به چت‌های جدید منتقل می‌شود."
        )
        self.memory_enable_switch.toggled.connect(self._on_memory_toggle_changed)
        memory_section_layout.addWidget(self.memory_enable_switch)

        # برچسب وضعیت و زمان آخرین به‌روزرسانی حافظه (با شکستن خودکار خطوط طولانی)
        self.memory_status_label = self._make_responsive_label("هنوز حافظه‌ای ثبت نشده است.", word_wrap=True)
        self.memory_status_label.setStyleSheet("font-size: 11px; opacity: 0.72; background: transparent;")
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
        self.memory_text_edit.setStyleSheet(self._TEXTEDIT_STYLE)
        force_rtl(self.memory_text_edit)
        self.memory_text_edit.textChanged.connect(self._on_memory_text_changed)
        memory_section_layout.addWidget(self.memory_text_edit)

        # دکمه ذخیره ویرایش دستی متن حافظه
        self.btn_save_memory = QPushButton("💾 ذخیره ویرایش دستی حافظه")
        self.btn_save_memory.setCursor(Qt.PointingHandCursor)
        self.btn_save_memory.setObjectName("sortBtn")
        self.btn_save_memory.setStyleSheet(self._BTN_STYLE)
        self._configure_responsive_button(self.btn_save_memory)
        self.btn_save_memory.clicked.connect(self._on_save_memory_manual)
        memory_section_layout.addWidget(self.btn_save_memory)

        # ردیف دکمه‌های عملیاتی: «به‌روزرسانی دستی» و «پاک‌سازی کامل» با تقسیم عرض متوازن
        memory_actions_row = QHBoxLayout()
        memory_actions_row.setContentsMargins(0, 0, 0, 0)
        memory_actions_row.setSpacing(8)

        self.btn_sync_memory = QPushButton("🔄 به‌روزرسانی دستی")
        self.btn_sync_memory.setCursor(Qt.PointingHandCursor)
        self.btn_sync_memory.setObjectName("sortBtn")
        self.btn_sync_memory.setStyleSheet(self._BTN_STYLE)
        self._configure_responsive_button(self.btn_sync_memory)
        self.btn_sync_memory.setToolTip(
            "تحلیل و همگام‌سازی تمام گفتگوهای همگام‌نشده در پس‌زمینه (بدون کد و اجزای UI)"
        )
        self.btn_sync_memory.clicked.connect(self._on_manual_sync_memory_clicked)

        self.btn_clear_memory = QPushButton("🗑️ پاک‌سازی کامل")
        self.btn_clear_memory.setCursor(Qt.PointingHandCursor)
        self.btn_clear_memory.setStyleSheet(self._DANGER_BTN_STYLE)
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
        self.main_api_input.setEchoMode(QLineEdit.Password)
        self.main_api_input.setLayoutDirection(Qt.LeftToRight)
        self.main_api_input.setPlaceholderText("sk-...")
        self.main_api_input.setStyleSheet(self._INPUT_STYLE)
        self._configure_responsive_line_edit(self.main_api_input)
        main_api_layout.addWidget(main_api_label)
        main_api_layout.addWidget(self.main_api_input)
        content_layout.addLayout(main_api_layout)

        groq_api_layout = QVBoxLayout()
        groq_api_layout.setSpacing(8)
        groq_api_label = self._make_responsive_label("کلید جایگزین (Groq):", "fieldLabel")

        self.groq_api_input = QLineEdit()
        self.groq_api_input.setEchoMode(QLineEdit.Password)
        self.groq_api_input.setLayoutDirection(Qt.LeftToRight)
        self.groq_api_input.setPlaceholderText("gsk_...")
        self.groq_api_input.setStyleSheet(self._INPUT_STYLE)
        self._configure_responsive_line_edit(self.groq_api_input)
        groq_api_layout.addWidget(groq_api_label)
        groq_api_layout.addWidget(self.groq_api_input)
        content_layout.addLayout(groq_api_layout)

        # دکمه ذخیره کلیدها
        self.btn_save_keys = QPushButton("ذخیره کلیدها")
        self.btn_save_keys.setCursor(Qt.PointingHandCursor)
        self.btn_save_keys.setObjectName("sortBtn")
        self.btn_save_keys.setStyleSheet(self._BTN_STYLE)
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
            word_wrap=True,
        )
        self.export_path_hint.setStyleSheet("font-size: 11px; opacity: 0.72; background: transparent;")

        pdf_row = QHBoxLayout()
        pdf_row.setContentsMargins(0, 0, 0, 0)
        pdf_row.setSpacing(8)

        self.pdf_path_input = QLineEdit()
        self.pdf_path_input.setReadOnly(True)
        self.pdf_path_input.setLayoutDirection(Qt.LeftToRight)
        self.pdf_path_input.setPlaceholderText("مسیری انتخاب نشده است...")
        self.pdf_path_input.setToolTip(
            "مسیر پوشه مشترک ذخیره خودکار فایل‌های PDF و Markdown دانلودشده از پیام‌ها"
        )
        self.pdf_path_input.setStyleSheet(self._INPUT_STYLE)
        self._configure_responsive_line_edit(self.pdf_path_input)

        self.btn_select_pdf_dir = QPushButton("انتخاب پوشه")
        self.btn_select_pdf_dir.setCursor(Qt.PointingHandCursor)
        self.btn_select_pdf_dir.setObjectName("sortBtn")
        self.btn_select_pdf_dir.setToolTip(
            "انتخاب یا تغییر پوشه مشترک برای ذخیره خودکار تمام فایل‌های PDF و Markdown"
        )
        self.btn_select_pdf_dir.setStyleSheet(self._BTN_STYLE)
        self.btn_select_pdf_dir.setMinimumWidth(0)
        self.btn_select_pdf_dir.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.btn_select_pdf_dir.clicked.connect(self._on_select_pdf_dir)

        pdf_row.addWidget(self.pdf_path_input, stretch=1)
        pdf_row.addWidget(self.btn_select_pdf_dir)

        pdf_path_layout.addWidget(pdf_path_label)
        pdf_path_layout.addWidget(self.export_path_hint)
        pdf_path_layout.addLayout(pdf_row)
        content_layout.addLayout(pdf_path_layout)

        content_layout.addStretch(1)
        self.scroll_area.setWidget(self.content_widget)
        exp_layout.addWidget(self.scroll_area, stretch=1)

        layout.addWidget(self.collapsed_widget)
        layout.addWidget(self.expanded_widget)

    def _load_saved_settings(self):
        # بارگذاری تم و رنگ و رنگ‌آمیزی آیکون چرخ‌دنده بر اساس آن
        saved_theme, saved_color = storage.get_theme_settings()
        self.update_icons(saved_theme)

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

        # بارگذاری کلیدهای شخصی ذخیره شده در سیستم (API Keys)
        saved_main_key = storage.get_setting("user_main_api_key", "")
        if saved_main_key:
            self.main_api_input.setText(saved_main_key)

        saved_groq_key = storage.get_setting("user_groq_api_key", "")
        if saved_groq_key:
            self.groq_api_input.setText(saved_groq_key)

        # بارگذاری تنظیمات رابط کاربری
        saved_ui_font = storage.get_setting("ui_font_family", "سیستم (پیش‌فرض)")
        if saved_ui_font in self.available_fonts:
            self.ui_font_combo.blockSignals(True)
            self.ui_font_combo.setCurrentText(saved_ui_font)
            self.ui_font_combo.blockSignals(False)

        saved_ui_size = int(storage.get_setting("ui_font_size", "3"))
        self.ui_size_slider.blockSignals(True)
        self.ui_size_slider.setValue(saved_ui_size)
        self.ui_size_slider.blockSignals(False)

        # بارگذاری تنظیمات محیط چت
        saved_chat_font = storage.get_setting("chat_font_family", "سیستم (پیش‌فرض)")
        if saved_chat_font in self.available_fonts:
            self.chat_font_combo.blockSignals(True)
            self.chat_font_combo.setCurrentText(saved_chat_font)
            self.chat_font_combo.blockSignals(False)

        saved_chat_size = int(storage.get_setting("chat_font_size", "3"))
        self.chat_size_slider.blockSignals(True)
        self.chat_size_slider.setValue(saved_chat_size)
        self.chat_size_slider.blockSignals(False)

        # بارگذاری مسیر ذخیره PDF
        saved_pdf_path = storage.get_setting("pdf_export_path", "")
        if saved_pdf_path:
            self.pdf_path_input.setText(saved_pdf_path)

    # ========================================================================
    # معماری عرض پویا، انیمیشن باز/بسته شدن و همگام‌سازی زنده با ابعاد پنجره
    # ========================================================================

    def _resolve_parent_width(self, parent_width: Optional[int] = None) -> int:
        """استخراج امن عرض پنجره والد (با محافظت در برابر آرگومان بولی سیگنال clicked)"""
        if not isinstance(parent_width, bool) and isinstance(parent_width, (int, float)) and parent_width > 0:
            return int(parent_width)
        win = self.window()
        if win is not None and win.width() > 0:
            return int(win.width())
        parent_w = self.parentWidget()
        if parent_w is not None and parent_w.width() > 0:
            return int(parent_w.width())
        return 980

    def compute_target_width(self, parent_width: int) -> int:
        """
        محاسبه عرض هدف پویا و جمع‌وجور برای پنل تنظیمات بر اساس ابعاد لحظه‌ای پنجره اصلی و حداقل عرض محتوا:
        - کف ایمن مبتنی بر محتوا: بین 300 تا حداکثر 390 پیکسل بدون ایجاد اسکرول افقی
        - نسبت پویا به پنجره اصلی: int(parent_width * 0.21)
        - سقف محافظتی: min(int(parent_width * 0.30), 390)
        """
        safe_parent_w = self._resolve_parent_width(parent_width)

        content_hint_w = 0
        if hasattr(self, "content_widget") and self.content_widget is not None:
            content_hint_w = self.content_widget.minimumSizeHint().width()

        content_min_width = max(
            self.MIN_EXPANDED_WIDTH,
            min(content_hint_w + self.CONTENT_EXTRA_MARGIN, self.MAX_EXPANDED_WIDTH)
        )
        max_allowed_width = min(int(safe_parent_w * self.MAX_WINDOW_WIDTH_RATIO), self.MAX_EXPANDED_WIDTH)
        max_allowed_width = max(self.MIN_EXPANDED_WIDTH, max_allowed_width)

        preferred_width = int(safe_parent_w * self.WINDOW_WIDTH_RATIO)
        target_width = min(max(content_min_width, preferred_width), max_allowed_width)
        return max(self.COLLAPSED_WIDTH, int(target_width))

    def is_expanded(self) -> bool:
        """بررسی باز بودن پنل تنظیمات (و اینکه در حال بسته شدن نیست)"""
        return bool(self._is_expanded and not self._is_closing)

    def is_closing(self) -> bool:
        """بررسی اینکه آیا انیمیشن بسته شدن پنل هم‌اکنون در حال اجرا است"""
        return bool(self._is_closing)

    def _stop_width_animation(self):
        """توقف ایمن انیمیشن عرض در حال اجرا جهت جلوگیری از تداخل در کلیک‌های پی‌درپی یا resizeEvent"""
        if self.anim_group is not None:
            try:
                if self.anim_group.state() == QParallelAnimationGroup.State.Running:
                    self.anim_group.stop()
            except RuntimeError:
                pass
            self.anim_group = None

    def _run_width_animation(self, start_w: int, target_w: int, on_finished=None):
        """اجرای انیمیشن نرم تغییر عرض پنل میان عرض فعلی و عرض هدف محاسبه‌شده"""
        self._stop_width_animation()

        self.anim_min = QPropertyAnimation(self, b"minimumWidth", self)
        self.anim_max = QPropertyAnimation(self, b"maximumWidth", self)

        for anim in (self.anim_min, self.anim_max):
            anim.setDuration(250)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.setStartValue(int(start_w))
            anim.setEndValue(int(target_w))

        # اطلاع‌رسانی لحظه‌ای تغییر عرض در هر فریم انیمیشن جهت حفظ تعادل QSplitter و جلوگیری از له شدن سایدبار
        self.anim_max.valueChanged.connect(lambda val: self.width_changed.emit(int(val)))

        self.anim_group = QParallelAnimationGroup(self)
        self.anim_group.addAnimation(self.anim_min)
        self.anim_group.addAnimation(self.anim_max)
        if on_finished is not None:
            self.anim_group.finished.connect(on_finished)
        self.anim_group.start()

    def _on_open_button_clicked(self):
        """هندلر کلیک روی دکمه چرخ‌دنده: ابتدا سیگنال open_requested را ارسال می‌کند و در صورت عدم اتصال والد، مستقیماً پنل را باز می‌کند"""
        self.open_requested.emit()
        if not self.is_expanded():
            self.open_panel(self._resolve_parent_width())

    def open_panel(self, parent_width: Optional[int] = None):
        """باز کردن پنل تنظیمات با عرض هدف پویا متناسب با عرض لحظه‌ای پنجره اصلی"""
        self._is_closing = False
        self._is_expanded = True

        # هنگام باز کردن کشوی تنظیمات، آخرین وضعیت حافظه میان‌چتی و مسیر خروجی مشترک را از دیتابیس همگام کن
        self.refresh_memory_display(force=False)
        self.refresh_export_path()
        self.collapsed_widget.hide()
        self.expanded_widget.show()

        # محاسبه عرض هدف درست پیش از شروع انیمیشن
        start_w = max(self.COLLAPSED_WIDTH, self.width())
        target_w = self.compute_target_width(self._resolve_parent_width(parent_width))

        def _on_open_finished():
            self.width_changed.emit(int(target_w))
            self.drawer_toggled.emit(True)

        self._run_width_animation(start_w, target_w, on_finished=_on_open_finished)

    def close_panel(self):
        """بستن پنل تنظیمات و بازگرداندن آن به نوار عمودی باریک ۵۰ پیکسلی"""
        if not self._is_expanded and not self._is_closing and self.width() <= self.COLLAPSED_WIDTH:
            return

        self._is_closing = True
        self._is_expanded = False
        self.expanded_widget.hide()
        self.collapsed_widget.show()

        start_w = max(self.COLLAPSED_WIDTH, self.width())

        def _on_close_finished():
            self._is_closing = False
            self.setMinimumWidth(self.COLLAPSED_WIDTH)
            self.setMaximumWidth(self.COLLAPSED_WIDTH)
            self.width_changed.emit(self.COLLAPSED_WIDTH)
            self.drawer_toggled.emit(False)

        self._run_width_animation(start_w, self.COLLAPSED_WIDTH, on_finished=_on_close_finished)

    def toggle_drawer(self, parent_width: Optional[int] = None):
        """باز یا بسته کردن کشوی تنظیمات (با پشتیبانی از ارسال اختیاری عرض پنجره اصلی)"""
        if not self._is_expanded or self._is_closing:
            self.open_panel(parent_width)
        else:
            self.close_panel()

    def sync_width(self, parent_width: int):
        """
        همگام‌سازی فوری و زنده عرض پنل تنظیمات هنگام تغییر اندازه پنجره اصلی (Resize / Maximize / Restore)
        بدون تکرار انیمیشن باز شدن؛ صرفاً زمانی که پنل باز است و در حال بسته شدن نیست اجرا می‌گردد.
        """
        if not self.is_expanded():
            return

        self._stop_width_animation()
        target_w = self.compute_target_width(parent_width)
        self.setMinimumWidth(target_w)
        self.setMaximumWidth(target_w)
        self.width_changed.emit(int(target_w))

    # ========================================================================
    # متدهای مدیریت حافظه بلندمدت میان‌چتی (Cross-Chat Memory Controls)
    # ========================================================================

    def _on_memory_toggle_changed(self, checked: bool):
        """ذخیره وضعیت روشن/خاموش حافظه میان‌چتی در SQLite و اطلاع‌رسانی به MainWindow."""
        enabled = bool(checked)
        if hasattr(storage, "set_memory_enabled"):
            storage.set_memory_enabled(enabled)
        else:
            storage.set_setting("memory_enabled", "1" if enabled else "0")

        self._update_memory_status_text()
        self.memory_enabled_changed.emit(enabled)

    def _on_memory_text_changed(self):
        """ردیابی ویرایش‌های ذخیره‌نشده کاربر در کادر حافظه."""
        self._memory_dirty = True

    def _on_save_memory_manual(self):
        """ذخیره ویرایش دستی کاربر روی متن حافظه میان‌چتی در SQLite."""
        edited_text = self.memory_text_edit.toPlainText().strip()
        if hasattr(storage, "update_user_memory_manual"):
            storage.update_user_memory_manual(edited_text)
        else:
            storage.set_setting("user_memory_summary", edited_text)

        self._memory_dirty = False
        self._update_memory_status_text()
        self.memory_manual_saved.emit(edited_text)

        original_text = "💾 ذخیره ویرایش دستی حافظه"
        self.btn_save_memory.setText("✅ حافظه ذخیره شد")
        QTimer.singleShot(
            2000,
            lambda: self.btn_save_memory.setText(original_text) if "✅" in self.btn_save_memory.text() else None
        )

    def _on_manual_sync_memory_clicked(self):
        """درخواست به‌روزرسانی دستی و همگام‌سازی تاریخچه چت‌ها از طریق MemorySyncWorker."""
        if self._is_memory_syncing:
            return
        # اگر کاربر پیش از فشردن دکمه همگام‌سازی متن حافظه را دستی ویرایش کرده بود، ابتدا ذخیره کن تا از دست نرود
        if self._memory_dirty:
            edited_text = self.memory_text_edit.toPlainText().strip()
            if hasattr(storage, "update_user_memory_manual"):
                storage.update_user_memory_manual(edited_text)
            self._memory_dirty = False

        self.memory_manual_sync_requested.emit()

    def _on_clear_memory_clicked(self):
        """پاک‌سازی کامل حافظه میان‌چتی پس از دریافت تاییدیه صریح از کاربر."""
        if self._is_memory_syncing:
            return

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("تایید پاک‌سازی حافظه میان‌چتی")
        msg_box.setIcon(QMessageBox.Warning)
        msg_box.setText(
            "آیا از پاک‌سازی کامل حافظه میان‌چتی مطمئن هستید؟\n\n"
            "این عملیات تمام شناخت ثبت‌شده از پروژه‌ها، ابزارها و سبک یادگیری شما را حذف می‌کند "
            "(تاریخچه گفتگوها و کارنامه آزمون تعیین سطح شما دست‌نخورده باقی می‌مانند)."
        )
        msg_box.setLayoutDirection(Qt.RightToLeft)
        btn_yes = msg_box.addButton("بله، پاک‌سازی کامل", QMessageBox.DestructiveRole)
        msg_box.addButton("انصراف", QMessageBox.RejectRole)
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

    def _update_memory_status_text(self, custom_status: str = ""):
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

    def refresh_memory_display(self, summary_text: Optional[str] = None, force: bool = False):
        """
        همگام‌سازی نمایشگر QTextEdit با آخرین متن حافظه ذخیره‌شده در دیتابیس
        (مثلاً پس از پایان کار MemorySyncWorker در پس‌زمینه یا هنگام باز کردن کشوی تنظیمات).
        """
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

    def set_memory_syncing(self, is_syncing: bool, status_text: str = ""):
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

    def _on_save_api_keys(self):
        """ذخیره کلیدهای کاربر در دیتابیس محلی و ارسال سیگنال بروزرسانی به هسته شبکه"""
        main_key = self.main_api_input.text().strip()
        groq_key = self.groq_api_input.text().strip()

        storage.set_setting("user_main_api_key", main_key)
        storage.set_setting("user_groq_api_key", groq_key)

        self.api_keys_updated.emit()

        # نمایش بازخورد بصری به کاربر روی خود دکمه
        original_text = self.btn_save_keys.text()
        self.btn_save_keys.setText("✅ ذخیره شد")
        QTimer.singleShot(2000, lambda: self.btn_save_keys.setText(original_text) if "✅" in self.btn_save_keys.text() else None)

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

    def _on_select_pdf_dir(self):
        dir_path = QFileDialog.getExistingDirectory(
            self, "انتخاب پوشه ذخیره خروجی‌ها (PDF و Markdown)"
        )
        if dir_path:
            storage.set_setting("pdf_export_path", dir_path)
            self.pdf_path_input.setText(dir_path)

    def _on_theme_changed(self, text: str):
        mode = THEME_MAP.get(text, "dark")
        current_color = COLOR_MAP.get(self.color_combo.currentText(), "red")
        storage.set_theme_settings(mode, current_color)

        self.update_icons(mode)
        self.theme_mode_changed.emit(mode)

    def _on_color_changed(self, text: str):
        if text == "+ افزودن رنگ جدید...":
            self._handle_add_custom_color()
            return

        if text in COLOR_MAP:
            self._prev_color_text = text
            current_mode = THEME_MAP.get(self.theme_combo.currentText(), "dark")
            color = COLOR_MAP.get(text, "red")
            storage.set_theme_settings(current_mode, color)
            self.accent_color_changed.emit(color)

    def _handle_add_custom_color(self):
        """باز کردن دیالوگ رنگ، دریافت نام رنگ از کاربر و ذخیره‌ی آن در سیستم"""
        color = QColorDialog.getColor(Qt.white, self, "انتخاب رنگ سفارشی")

        if color.isValid():
            hex_code = color.name()

            # باز کردن دیالوگ ساده برای دریافت نام رنگ سفارشی از کاربر
            name, ok = QInputDialog.getText(
                self, "نام رنگ", "یک نام برای این رنگ وارد کنید:",
                QLineEdit.Normal, "رنگ سفارشی من"
            )

            if ok and name.strip():
                name = name.strip()
                if name in COLOR_MAP or name == "+ افزودن رنگ جدید...":
                    name = name + " (سفارشی)"

                internal_key = f"custom_{hex_code.replace('#', '')}"

                # افزودن رنگ به حافظه موقت برنامه (UI)
                COLOR_MAP[name] = internal_key
                REV_COLOR_MAP[internal_key] = name
                add_custom_accent(internal_key, hex_code)

                # ذخیره در دیتابیس (JSON)
                customs_json = storage.get_setting("custom_accents", "{}")
                try:
                    customs = json.loads(customs_json)
                except Exception:
                    customs = {}

                customs[name] = hex_code
                storage.set_setting("custom_accents", json.dumps(customs))

                # بروزرسانی منوی کشویی رنگ‌ها
                self.color_combo.blockSignals(True)
                self.color_combo.clear()
                self.color_combo.addItems(list(COLOR_MAP.keys()))
                self.color_combo.addItem("+ افزودن رنگ جدید...")
                self.color_combo.setCurrentText(name)
                self.color_combo.blockSignals(False)

                self._prev_color_text = name

                # اعمال رنگ و سیگنال‌دهی به کل برنامه
                current_mode = THEME_MAP.get(self.theme_combo.currentText(), "dark")
                storage.set_theme_settings(current_mode, internal_key)
                self.accent_color_changed.emit(internal_key)
                return

        # در صورتی که کاربر دیالوگ را ببندد (کنسل کند)، رنگ قبلی را برمی‌گردانیم
        self.color_combo.blockSignals(True)
        self.color_combo.setCurrentText(self._prev_color_text)
        self.color_combo.blockSignals(False)

    def _on_ui_font_selected(self, font_name: str):
        storage.set_setting("ui_font_family", font_name)
        self.ui_font_changed.emit(font_name)

    def _on_ui_size_selected(self, size_val: int):
        storage.set_setting("ui_font_size", str(size_val))
        self.ui_font_size_changed.emit(size_val)

    def _on_chat_font_selected(self, font_name: str):
        storage.set_setting("chat_font_family", font_name)
        self.chat_font_changed.emit(font_name)

    def _on_chat_size_selected(self, size_val: int):
        storage.set_setting("chat_font_size", str(size_val))
        self.chat_font_size_changed.emit(size_val)

    # ========================================================================
    # توابع کمکی (Helper Methods) برای تعامل با ShortcutManager
    # ========================================================================

    def set_theme_from_shortcut(self, mode_name: str):
        """تغییر مستقیم تم از طریق کلیدهای میانبر"""
        text = REV_THEME_MAP.get(mode_name)
        if text:
            self.theme_combo.setCurrentText(text)

    def toggle_theme_from_shortcut(self):
        """چرخش بین حالت‌های مختلف تم در منوی کشویی"""
        current = self.theme_combo.currentIndex()
        next_idx = (current + 1) % self.theme_combo.count()
        self.theme_combo.setCurrentIndex(next_idx)

    def step_ui_font(self, step: int):
        """حرکت دادنِ اسلایدر سایز فونت منوها"""
        current = self.ui_size_slider.value()
        new_val = max(self.ui_size_slider.minimum(), min(self.ui_size_slider.maximum(), current + step))
        self.ui_size_slider.setValue(new_val)

    def step_chat_font(self, step: int):
        """حرکت دادنِ اسلایدر سایز فونت پیام‌های چت"""
        current = self.chat_size_slider.value()
        new_val = max(self.chat_size_slider.minimum(), min(self.chat_size_slider.maximum(), current + step))
        self.chat_size_slider.setValue(new_val)