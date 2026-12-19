"""
کامپوننت پنل مدیریت افزونه‌ها (Plugins Management Panel) - معماری لایه‌بندی شده (مسیر: ui/plugins_panel.py)

مسئولیت‌ها:
۱. ناوبری دوصفحه‌ای در بالای پنل از طریق نوار دکمه‌ای متصل (Segmented Tab Bar با QButtonGroup):
   - صفحه ۰ («افزونه‌های نصب‌شده»): نمایش فهرست کارت‌های افزونه‌های پایتونی نصب‌شده درون QScrollArea عمودی
     بدون اسکرول افقی، نصب امن از فایل `.zip` (با QFileDialog و Drag & Drop) و مدیریت زنده افزونه‌ها.
   - صفحه ۱ («ساخت افزونه با AI»): دریافت اختیاری ایده افزونه، انتخاب قابلیت‌های مورد نیاز از `CAPABILITY_SPECS`،
     گزینه درج اسکریپت بسته‌بندی `.zip`، تولید پرامپت مهندسی‌شده انگلیسی از `core/plugin_prompt_builder.py`،
     کپی مستقیم در کلیپ‌بورد با بازخورد بصری ۲ ثانیه‌ای، پیش‌نمایش زنده (LTR / Monospace) همراه با آمار،
     و کارت راهنمای ۳ مرحله‌ای ساخت و نصب افزونه (بدون هیچ گزینه ارسال به چت داخلی CCR).
۲. کنترل زنده هر افزونه بدون نیاز به ری‌استارت برنامه:
   - سوییچ فعال/غیرفعال‌سازی آنی
   - باز کردن ویجت تنظیمات اختصاصی افزونه (`settings_widget`) درون دیالوگ تمیز و ایزوله (از طریق `safe_call`)
     با پاک‌سازی قطعی و تکرارپذیر چرخه حیات در `done()` و `closeEvent()`
   - نمایش گزارش کامل خطا (`last_error` / Traceback) با تایمر کپی ایمن و پاک کردن قرنطینه برای تلاش مجدد
   - حذف کامل افزونه همراه با پنجره تاییدیه
۳. همگام‌سازی خودکار با سیگنال‌های `PluginManager` (`plugins_changed` و `plugin_error_occurred`)
   و تطبیق آنی با پالت واحد تم (`ui.widgets.get_theme_palette`) بدون ویژگی‌های نامعتبر QSS.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.plugin_api import (
    CAPABILITY_LABELS_FA,
    CAP_SETTINGS_WIDGET,
    CAP_SIDEBAR_PANEL,
)
from core.plugin_manager import (
    PluginManager,
    PluginRecord,
    STATUS_ENABLED,
    STATUS_ERROR,
)
from core.plugin_prompt_builder import (
    CAPABILITY_SPECS,
    build_plugin_creator_prompt,
    get_prompt_stats,
)
from ui.widgets import RIGHT, get_theme_palette


# ===================================================================
# ۱. توابع کمکی ساخت آیکون و کنترل‌های واکنش‌گرا
# ===================================================================

def create_plugin_fallback_icon(
    label_text: str,
    accent_hex: str,
    size: int = 28,
) -> QIcon:
    """
    تولید یک آیکون برداری تمیز برای افزونه‌هایی که فایل آیکون اختصاصی تعریف نکرده‌اند.
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    bg_color = QColor(accent_hex)
    if not bg_color.isValid():
        bg_color = QColor("#3b82f6")
    bg_color.setAlpha(45)

    border_color = QColor(accent_hex)
    if not border_color.isValid():
        border_color = QColor("#3b82f6")
    border_color.setAlpha(150)

    painter.setBrush(bg_color)
    painter.setPen(border_color)
    painter.drawRoundedRect(1, 1, size - 2, size - 2, 7, 7)

    # حرف اول نام افزونه به عنوان نشانگر بصری
    initial = (str(label_text or "P").strip()[:1] or "P").upper()
    font = painter.font()
    font.setBold(True)
    font.setPixelSize(max(11, int(size * 0.48)))
    painter.setFont(font)
    painter.setPen(QColor(accent_hex) if QColor(accent_hex).isValid() else QColor("#ffffff"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, initial)
    painter.end()

    return QIcon(pixmap)


def load_plugin_record_icon(record: PluginRecord, accent_hex: str, size: int = 28) -> QIcon:
    """بارگذاری ایمن آیکون اختصاصی افزونه (`.svg`/`.png`) یا ساخت آیکون جایگزین."""
    icon_path = record.icon_path
    if icon_path is not None:
        try:
            loaded = QIcon(str(icon_path))
            if not loaded.isNull():
                pix = loaded.pixmap(size, size)
                if not pix.isNull():
                    return loaded
        except Exception:
            pass
    return create_plugin_fallback_icon(record.name, accent_hex, size=size)


def _make_responsive_label(text: str, object_name: str = "", word_wrap: bool = True) -> QLabel:
    """ساخت برچسب واکنش‌گرا با شکستن خط خودکار و حداقل عرض صفر جهت جلوگیری از اسکرول افقی."""
    lbl = QLabel(text)
    if object_name:
        lbl.setObjectName(object_name)
    lbl.setWordWrap(word_wrap)
    lbl.setMinimumWidth(0)
    lbl.setAlignment(RIGHT | Qt.AlignmentFlag.AlignVCenter)
    lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    return lbl


def _configure_responsive_button(button: QPushButton) -> None:
    """پیکربندی دکمه بدون عرض ثابت تا در عرض‌های مختلف پنل کش بیاید و بریده نشود."""
    button.setMinimumWidth(0)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    button.setCursor(Qt.CursorShape.PointingHandCursor)


# ===================================================================
# ۲. دیالوگ نمایش گزارش خطای افزونه و تلاش مجدد (PluginErrorDialog)
# ===================================================================

class PluginErrorDialog(QDialog):
    """
    پنجره تمیز برای مشاهده کامل متن خطا (`last_error` / Traceback) یک افزونه قرنطینه‌شده،
    کپی سریع لاگ خطا با تایمر ایمن و پاک کردن قرنطینه برای تلاش مجدد.
    """

    retry_requested = Signal(str)

    _COPY_BTN_DEFAULT_TEXT: str = "📋 کپی گزارش خطا"
    _COPY_BTN_SUCCESS_TEXT: str = "✅ کپی شد"

    def __init__(self, record: PluginRecord, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.plugin_id = record.plugin_id
        self.setWindowTitle(f"گزارش خطای افزونه — {record.name}")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(500, 360)
        self.resize(560, 420)

        # تایمر تک‌شلیک با مالکیت دیالوگ برای جلوگیری از RuntimeError پس از بستن دیالوگ
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_button_text)
        self.finished.connect(self._copy_reset_timer.stop)

        pal = get_theme_palette()
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {pal['bg']};
                color: {pal['text']};
            }}
            QLabel#errHeader {{
                color: #ef4444;
                font-size: 14px;
                font-weight: bold;
                background: transparent;
            }}
            QLabel#errSub {{
                color: {pal['muted']};
                font-size: 12px;
                background: transparent;
            }}
            QTextEdit#errTraceBox {{
                background-color: {pal['panel']};
                color: {pal['text']};
                border: 1px solid rgba(239, 68, 68, 0.45);
                border-radius: 8px;
                padding: 10px;
                font-family: Consolas, "Courier New", monospace;
                font-size: 12px;
            }}
            QPushButton {{
                background-color: rgba({pal['text_rgb']}, 0.08);
                color: {pal['text']};
                border: 1px solid {pal['border']};
                border-radius: 6px;
                padding: 7px 14px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {pal['hover']};
            }}
            QPushButton#retryBtn {{
                background-color: {pal['accent']};
                color: #ffffff;
                border: none;
            }}
            QPushButton#retryBtn:hover {{
                background-color: {pal['accent_hover']};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        header_lbl = QLabel(f"⚠️ افزونه «{record.name}» ({record.plugin_id}) قرنطینه شده است")
        header_lbl.setObjectName("errHeader")
        header_lbl.setWordWrap(True)
        layout.addWidget(header_lbl)

        sub_lbl = QLabel(
            "برای جلوگیری از اختلال یا بسته شدن نرم‌افزار، این افزونه به‌صورت خودکار غیرفعال و از نوار کناری حذف شد. "
            "جزئیات خطای ثبت‌شده در ادامه آمده است:"
        )
        sub_lbl.setObjectName("errSub")
        sub_lbl.setWordWrap(True)
        layout.addWidget(sub_lbl)

        self.trace_edit = QTextEdit()
        self.trace_edit.setObjectName("errTraceBox")
        self.trace_edit.setReadOnly(True)
        self.trace_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.trace_edit.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.trace_edit.setPlainText(
            record.last_error.strip() if record.last_error else "جزئیات خطایی ثبت نشده است."
        )
        layout.addWidget(self.trace_edit, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.btn_copy = QPushButton(self._COPY_BTN_DEFAULT_TEXT)
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.clicked.connect(self._on_copy_error)

        self.btn_retry = QPushButton("🔄 پاک کردن قرنطینه و تلاش مجدد")
        self.btn_retry.setObjectName("retryBtn")
        self.btn_retry.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_retry.clicked.connect(self._on_retry_clicked)

        self.btn_close = QPushButton("بستن")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.reject)

        btn_row.addWidget(self.btn_copy)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_retry)
        btn_row.addWidget(self.btn_close)
        layout.addLayout(btn_row)

    def _on_copy_error(self) -> None:
        self._copy_reset_timer.stop()
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.trace_edit.toPlainText())
        self.btn_copy.setText(self._COPY_BTN_SUCCESS_TEXT)
        self._copy_reset_timer.start(1800)

    def _reset_copy_button_text(self) -> None:
        try:
            self.btn_copy.setText(self._COPY_BTN_DEFAULT_TEXT)
        except RuntimeError:
            pass

    def done(self, result: int) -> None:
        self._copy_reset_timer.stop()
        super().done(result)

    def _on_retry_clicked(self) -> None:
        self.retry_requested.emit(self.plugin_id)
        self.accept()


# ===================================================================
# ۳. دیالوگ نمایش ویجت تنظیمات اختصاصی افزونه (PluginSettingsDialog)
# ===================================================================

class PluginSettingsDialog(QDialog):
    """
    میزبان امن و ایزوله برای نمایش ویجت تنظیمات اختصاصی افزونه (`create_settings_widget`).
    در صورت بروز خطا در حین تعامل با ویجت و قرنطینه شدن افزونه، دیالوگ به‌صورت خودکار بسته می‌شود
    و پاک‌سازی سیگنال و ویجت در تمام مسیرهای خروج (`accept`، `reject`، `Esc` و `closeEvent`) تضمین می‌گردد.
    """

    def __init__(
        self,
        record: PluginRecord,
        settings_widget: QWidget,
        plugin_manager: PluginManager,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.plugin_id = record.plugin_id
        self._plugin_manager = plugin_manager
        self._settings_widget: Optional[QWidget] = settings_widget
        self._cleaned_up: bool = False

        self.setWindowTitle(f"تنظیمات افزونه — {record.name}")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(420, 260)
        self.resize(480, 380)

        pal = get_theme_palette()
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {pal['bg']};
                color: {pal['text']};
            }}
            QLabel#dlgTitle {{
                color: {pal['accent']};
                font-size: 14px;
                font-weight: bold;
                background: transparent;
            }}
            QLabel#dlgMeta {{
                color: {pal['muted']};
                font-size: 11px;
                background: transparent;
            }}
            QFrame#dlgHostFrame {{
                background-color: {pal['panel']};
                border: 1px solid {pal['border']};
                border-radius: 10px;
            }}
            QPushButton#dlgCloseBtn {{
                background-color: {pal['accent']};
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 7px 18px;
                font-weight: bold;
                font-size: 12px;
            }}
            QPushButton#dlgCloseBtn:hover {{
                background-color: {pal['accent_hover']};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        title_lbl = QLabel(f"⚙️ تنظیمات «{record.name}»")
        title_lbl.setObjectName("dlgTitle")
        meta_lbl = QLabel(f"نسخه {record.manifest.version} • نویسنده: {record.manifest.author}")
        meta_lbl.setObjectName("dlgMeta")

        layout.addWidget(title_lbl)
        layout.addWidget(meta_lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        host_frame = QFrame()
        host_frame.setObjectName("dlgHostFrame")
        host_layout = QVBoxLayout(host_frame)
        host_layout.setContentsMargins(14, 14, 14, 14)
        host_layout.setSpacing(8)

        settings_widget.setParent(host_frame)
        settings_widget.setMinimumWidth(0)
        host_layout.addWidget(settings_widget)
        host_layout.addStretch(1)

        scroll.setWidget(host_frame)
        layout.addWidget(scroll, stretch=1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        btn_close = QPushButton("بستن")
        btn_close.setObjectName("dlgCloseBtn")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        layout.addLayout(footer)

        # اگر افزونه در حین باز بودن پنجره تنظیماتش خطا داد و قرنطینه شد، پنجره را ایمن ببند
        self._plugin_manager.plugin_error_occurred.connect(self._on_plugin_error)

    def _on_plugin_error(self, pid: str, _summary: str) -> None:
        if pid == self.plugin_id and self.isVisible():
            self.reject()

    def _cleanup_dialog(self) -> None:
        """پاک‌سازی تکرارپذیر (Idempotent) اتصال سیگنال و ویجت تنظیمات افزونه در همه مسیرهای خروج."""
        if self._cleaned_up:
            return
        self._cleaned_up = True

        try:
            self._plugin_manager.plugin_error_occurred.disconnect(self._on_plugin_error)
        except (RuntimeError, TypeError):
            pass

        if self._settings_widget is not None:
            widget = self._settings_widget
            self._settings_widget = None
            try:
                widget.setParent(None)
                widget.deleteLater()
            except RuntimeError:
                pass

    def done(self, result: int) -> None:
        try:
            super().done(result)
        finally:
            self._cleanup_dialog()

    def closeEvent(self, event) -> None:
        try:
            super().closeEvent(event)
        finally:
            if event is None or event.isAccepted():
                self._cleanup_dialog()


# ===================================================================
# ۴. ویجت کارت هر افزونه نصب‌شده (PluginCardWidget)
# ===================================================================

class PluginCardWidget(QFrame):
    """
    کارت واکنش‌گرا برای نمایش اطلاعات، وضعیت و دکمه‌های کنترلی یک افزونه در پنل مدیریت.
    """

    toggle_requested = Signal(str, bool)        # (plugin_id, enable)
    settings_requested = Signal(str)            # (plugin_id)
    error_details_requested = Signal(str)       # (plugin_id)
    uninstall_requested = Signal(str)           # (plugin_id)
    open_sidebar_requested = Signal(str)        # (plugin_id)

    def __init__(
        self,
        record: PluginRecord,
        parent: Optional[QWidget] = None,
        theme_palette: Optional[Dict[str, str]] = None,
    ) -> None:
        super().__init__(parent)
        self.record = record
        self.plugin_id = record.plugin_id

        self.setObjectName("pluginCard")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        self._build_ui()
        self.apply_theme(theme_palette)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 11, 12, 11)
        root.setSpacing(8)

        # ۱. ردیف هدر کارت: آیکون + نام و نسخه + بج وضعیت + سوییچ فعال/غیرفعال
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(30, 30)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setStyleSheet("background: transparent; border: none;")

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)

        self.name_label = _make_responsive_label(self.record.name, "pluginCardName", word_wrap=True)
        self.meta_label = _make_responsive_label(
            f"v{self.record.manifest.version} • {self.record.manifest.author}",
            "pluginCardMeta",
            word_wrap=True,
        )
        title_col.addWidget(self.name_label)
        title_col.addWidget(self.meta_label)

        self.enable_switch = QCheckBox()
        self.enable_switch.setObjectName("pluginEnableSwitch")
        self.enable_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.enable_switch.setChecked(self.record.status == STATUS_ENABLED and self.record.enabled)
        if self.record.status == STATUS_ERROR:
            self.enable_switch.setToolTip("افزونه در قرنطینه است؛ برای تلاش مجدد کلیک کنید یا گزارش خطا را ببینید")
        elif self.record.status == STATUS_ENABLED:
            self.enable_switch.setToolTip("افزونه فعال است (برای غیرفعال‌سازی کلیک کنید)")
        else:
            self.enable_switch.setToolTip("افزونه غیرفعال است (برای فعال‌سازی کلیک کنید)")
        self.enable_switch.toggled.connect(self._on_switch_toggled)

        header_row.addWidget(self.icon_label, alignment=Qt.AlignmentFlag.AlignTop)
        header_row.addLayout(title_col, stretch=1)
        header_row.addWidget(self.enable_switch, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(header_row)

        # ۲. ردیف وضعیت و برچسب قابلیت‌ها (Capabilities)
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(6)

        status_text, status_key = self._resolve_status_meta()
        self.status_badge = QLabel(status_text)
        self.status_badge.setObjectName(f"statusBadge_{status_key}")
        self.status_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        caps_fa = [
            CAPABILITY_LABELS_FA.get(cap, cap)
            for cap in self.record.manifest.capabilities
        ]
        caps_text = "، ".join(caps_fa) if caps_fa else "عمومی"
        self.caps_label = _make_responsive_label(f"قابلیت‌ها: {caps_text}", "pluginCardCaps", word_wrap=True)

        status_row.addWidget(self.status_badge, alignment=Qt.AlignmentFlag.AlignTop)
        status_row.addWidget(self.caps_label, stretch=1)
        root.addLayout(status_row)

        # ۳. توضیحات کوتاه افزونه با شکستن خط خودکار
        self.desc_label = _make_responsive_label(self.record.manifest.description, "pluginCardDesc", word_wrap=True)
        root.addWidget(self.desc_label)

        # ۴. نمایش خلاصه خطا در وضعیت قرنطینه
        self.error_preview_label: Optional[QLabel] = None
        if self.record.status == STATUS_ERROR:
            last_line = ""
            for ln in reversed((self.record.last_error or "").splitlines()):
                if ln.strip():
                    last_line = ln.strip()
                    break
            preview_txt = f"خطای ثبت‌شده: {last_line[:130]}" if last_line else "این افزونه به دلیل خطای زمان اجرا قرنطینه شده است."
            self.error_preview_label = _make_responsive_label(preview_txt, "pluginErrorPreview", word_wrap=True)
            root.addWidget(self.error_preview_label)

        # ۵. دکمه‌های عملیاتی کارت (واکنش‌گرا و بدون عرض ثابت)
        actions_layout = QVBoxLayout()
        actions_layout.setContentsMargins(0, 2, 0, 0)
        actions_layout.setSpacing(6)

        # دکمه اختصاصی گزارش خطا و تلاش مجدد (فقط در وضعیت error)
        self.btn_error_retry: Optional[QPushButton] = None
        if self.record.status == STATUS_ERROR:
            self.btn_error_retry = QPushButton("⚠️ گزارش خطا و تلاش مجدد")
            self.btn_error_retry.setObjectName("pluginWarnBtn")
            _configure_responsive_button(self.btn_error_retry)
            self.btn_error_retry.clicked.connect(lambda: self.error_details_requested.emit(self.plugin_id))
            actions_layout.addWidget(self.btn_error_retry)

        # ردیف دکمه‌های فرعی: تنظیمات (در صورت پشتیبانی)، باز کردن پنل (در صورت فعال بودن) و حذف
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(6)

        self.btn_settings: Optional[QPushButton] = None
        if self.record.manifest.has_capability(CAP_SETTINGS_WIDGET):
            self.btn_settings = QPushButton("⚙️ تنظیمات")
            self.btn_settings.setObjectName("pluginActionBtn")
            _configure_responsive_button(self.btn_settings)
            is_active = self.record.status == STATUS_ENABLED and self.record.is_loaded
            self.btn_settings.setEnabled(is_active)
            if not is_active:
                self.btn_settings.setToolTip("برای دسترسی به تنظیمات اختصاصی، ابتدا افزونه را فعال کنید.")
            self.btn_settings.clicked.connect(lambda: self.settings_requested.emit(self.plugin_id))
            bottom_row.addWidget(self.btn_settings, stretch=1)

        self.btn_open_panel: Optional[QPushButton] = None
        if (
            self.record.manifest.has_capability(CAP_SIDEBAR_PANEL)
            and self.record.status == STATUS_ENABLED
            and self.record.widget is not None
        ):
            self.btn_open_panel = QPushButton("📌 باز کردن")
            self.btn_open_panel.setObjectName("pluginActionBtn")
            _configure_responsive_button(self.btn_open_panel)
            self.btn_open_panel.setToolTip("باز کردن پنل کناری این افزونه")
            self.btn_open_panel.clicked.connect(lambda: self.open_sidebar_requested.emit(self.plugin_id))
            bottom_row.addWidget(self.btn_open_panel, stretch=1)

        self.btn_delete = QPushButton("🗑️ حذف")
        self.btn_delete.setObjectName("pluginDangerBtn")
        _configure_responsive_button(self.btn_delete)
        self.btn_delete.setToolTip("حذف کامل فایل‌ها و تنظیمات این افزونه")
        self.btn_delete.clicked.connect(lambda: self.uninstall_requested.emit(self.plugin_id))
        bottom_row.addWidget(self.btn_delete, stretch=1)

        actions_layout.addLayout(bottom_row)
        root.addLayout(actions_layout)

    def _resolve_status_meta(self) -> tuple[str, str]:
        if self.record.status == STATUS_ENABLED:
            return "فعال", "enabled"
        if self.record.status == STATUS_ERROR:
            return "خطا / قرنطینه", "error"
        return "غیرفعال", "disabled"

    def _on_switch_toggled(self, checked: bool) -> None:
        self.toggle_requested.emit(self.plugin_id, bool(checked))

    def apply_theme(self, palette: Optional[Dict[str, str]] = None) -> None:
        """به‌روزرسانی ظاهر کارت، آیکون و برچسب‌های وضعیت متناسب با پالت تم فعال."""
        pal = palette if isinstance(palette, dict) else get_theme_palette()
        icon = load_plugin_record_icon(self.record, pal["accent"], size=28)
        self.icon_label.setPixmap(icon.pixmap(28, 28))

        border_color = (
            "rgba(239, 68, 68, 0.50)"
            if self.record.status == STATUS_ERROR
            else (f"rgba({pal['accent_rgb']}, 0.35)" if self.record.status == STATUS_ENABLED else pal["border"])
        )

        self.setStyleSheet(f"""
            QFrame#pluginCard {{
                background-color: rgba({pal['panel_rgb']}, 0.85);
                border: 1px solid {border_color};
                border-radius: 10px;
            }}
            QLabel#pluginCardName {{
                color: {pal['text']};
                font-size: 13px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#pluginCardMeta {{
                color: {pal['muted']};
                font-size: 11px;
                background: transparent;
                border: none;
            }}
            QLabel#pluginCardCaps {{
                color: {pal['muted']};
                font-size: 10.5px;
                background: transparent;
                border: none;
            }}
            QLabel#pluginCardDesc {{
                color: {pal['text']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
            QLabel#pluginErrorPreview {{
                color: #ef4444;
                background-color: rgba(239, 68, 68, 0.10);
                border: 1px solid rgba(239, 68, 68, 0.30);
                border-radius: 6px;
                padding: 6px 8px;
                font-size: 11px;
            }}
            QLabel#statusBadge_enabled {{
                background-color: rgba(16, 185, 129, 0.16);
                color: #10b981;
                border: 1px solid rgba(16, 185, 129, 0.42);
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QLabel#statusBadge_disabled {{
                background-color: rgba({pal['text_rgb']}, 0.08);
                color: {pal['muted']};
                border: 1px solid rgba({pal['text_rgb']}, 0.16);
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QLabel#statusBadge_error {{
                background-color: rgba(239, 68, 68, 0.16);
                color: #ef4444;
                border: 1px solid rgba(239, 68, 68, 0.45);
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QCheckBox#pluginEnableSwitch {{
                spacing: 0px;
                background: transparent;
            }}
            QCheckBox#pluginEnableSwitch::indicator {{
                width: 34px;
                height: 18px;
                border-radius: 9px;
                border: 1px solid rgba(128, 128, 128, 0.45);
                background-color: rgba(128, 128, 128, 0.25);
            }}
            QCheckBox#pluginEnableSwitch::indicator:checked {{
                background-color: #10b981;
                border: 1px solid #10b981;
            }}
            QPushButton#pluginActionBtn {{
                background-color: rgba(128, 128, 128, 0.15);
                color: {pal['text']};
                border: 1px solid rgba(128, 128, 128, 0.30);
                border-radius: 6px;
                padding: 5px 6px;
                font-size: 11.5px;
            }}
            QPushButton#pluginActionBtn:hover:enabled {{
                background-color: rgba(128, 128, 128, 0.28);
                border: 1px solid {pal['accent']};
            }}
            QPushButton#pluginActionBtn:disabled {{
                background-color: rgba({pal['text_rgb']}, 0.05);
                color: rgba({pal['text_rgb']}, 0.38);
                border: 1px solid rgba({pal['text_rgb']}, 0.12);
            }}
            QPushButton#pluginWarnBtn {{
                background-color: rgba(245, 158, 11, 0.16);
                color: #f59e0b;
                border: 1px solid rgba(245, 158, 11, 0.45);
                border-radius: 6px;
                padding: 6px 8px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QPushButton#pluginWarnBtn:hover {{
                background-color: #f59e0b;
                color: #111827;
            }}
            QPushButton#pluginDangerBtn {{
                background-color: rgba(239, 68, 68, 0.13);
                color: #ef4444;
                border: 1px solid rgba(239, 68, 68, 0.38);
                border-radius: 6px;
                padding: 5px 6px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QPushButton#pluginDangerBtn:hover {{
                background-color: #ef4444;
                color: #ffffff;
                border: 1px solid #ef4444;
            }}
        """)


# ===================================================================
# ۵. پنل اصلی مدیریت افزونه‌ها و سازنده پرامپت AI (PluginsPanel)
# ===================================================================

class PluginsPanel(QFrame):
    """
    پنل کشویی مدیریت افزونه‌های پایتونی CCR با دو تب یکپارچه:
    - تب ۰ («افزونه‌های نصب‌شده»): نصب `.zip` و مدیریت افزونه‌های نصب‌شده.
    - تب ۱ («ساخت افزونه با AI»): تولید و کپی پرامپت مهندسی‌شده انگلیسی برای ساخت افزونه
      توسط مدل‌های هوش مصنوعی کدنویس خارجی (بدون هیچ گزینه ارسال به چت داخلی).
    """

    close_requested = Signal()
    open_plugin_panel_requested = Signal(str)    # (plugin_id)
    status_message = Signal(str, str)            # (message, level: info|success|warning|error)

    PAGE_INSTALLED = 0
    PAGE_CREATOR = 1

    _COPY_BTN_DEFAULT_TEXT = "📋 کپی پرامپت کامل (انگلیسی)"
    _COPY_BTN_SUCCESS_TEXT = "کپی شد ✓"

    def __init__(
        self,
        plugin_manager: PluginManager,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.plugin_manager = plugin_manager

        self.setObjectName("pluginsPanel")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAcceptDrops(True)

        self._cards: List[PluginCardWidget] = []
        self._capability_checkboxes: Dict[str, QCheckBox] = {}

        self._feedback_timer = QTimer(self)
        self._feedback_timer.setSingleShot(True)
        self._feedback_timer.timeout.connect(self._hide_inline_feedback)

        self._copy_feedback_timer = QTimer(self)
        self._copy_feedback_timer.setSingleShot(True)
        self._copy_feedback_timer.timeout.connect(self._reset_copy_prompt_button_text)

        self._init_ui()
        self._connect_manager_signals()
        self.apply_theme()
        self.refresh_plugins()

    def _init_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(10, 14, 10, 14)
        root_layout.setSpacing(10)

        # ۱. نوار هدر بالای پنل: عنوان «مدیریت افزونه‌ها» + دکمه بستن کشو
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self.title_label = _make_responsive_label("مدیریت افزونه‌ها", "activeChatLabel", word_wrap=False)

        self.btn_close = QPushButton("✖")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setObjectName("sortBtn")
        self.btn_close.setToolTip("بستن پنل مدیریت افزونه‌ها")
        self.btn_close.clicked.connect(self.close_requested.emit)

        header_row.addWidget(self.title_label, stretch=1)
        header_row.addWidget(self.btn_close)
        root_layout.addLayout(header_row)

        # ۲. نوار دو دکمه‌ای متصل (Segmented Tab Bar) زیر عنوان
        self.segmented_bar = QFrame()
        self.segmented_bar.setObjectName("pluginsSegmentedBar")
        self.segmented_bar.setMinimumWidth(0)
        self.segmented_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        seg_layout = QHBoxLayout(self.segmented_bar)
        seg_layout.setContentsMargins(3, 3, 3, 3)
        seg_layout.setSpacing(4)

        self.tab_button_group = QButtonGroup(self)
        self.tab_button_group.setExclusive(True)

        self.btn_tab_installed = QPushButton("افزونه‌های نصب‌شده")
        self.btn_tab_installed.setObjectName("pluginsSegTabBtn")
        self.btn_tab_installed.setCheckable(True)
        self.btn_tab_installed.setChecked(True)
        self.btn_tab_installed.setFixedHeight(30)
        _configure_responsive_button(self.btn_tab_installed)

        self.btn_tab_creator = QPushButton("ساخت افزونه با AI")
        self.btn_tab_creator.setObjectName("pluginsSegTabBtn")
        self.btn_tab_creator.setCheckable(True)
        self.btn_tab_creator.setFixedHeight(30)
        _configure_responsive_button(self.btn_tab_creator)

        self.tab_button_group.addButton(self.btn_tab_installed, self.PAGE_INSTALLED)
        self.tab_button_group.addButton(self.btn_tab_creator, self.PAGE_CREATOR)
        self.tab_button_group.idClicked.connect(self._on_segmented_tab_clicked)

        seg_layout.addWidget(self.btn_tab_installed, stretch=1)
        seg_layout.addWidget(self.btn_tab_creator, stretch=1)
        root_layout.addWidget(self.segmented_bar)

        # ۳. استک دوصفحه‌ای (صفحه ۰: افزونه‌های نصب‌شده | صفحه ۱: ساخت افزونه با AI)
        self.pages_stack = QStackedWidget()
        self.pages_stack.setObjectName("pluginsPagesStack")
        self.pages_stack.setMinimumWidth(0)
        self.pages_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.installed_page = self._build_installed_page()
        self.creator_page = self._build_creator_page()

        self.pages_stack.addWidget(self.installed_page)  # Index 0
        self.pages_stack.addWidget(self.creator_page)    # Index 1
        self.pages_stack.setCurrentIndex(self.PAGE_INSTALLED)

        root_layout.addWidget(self.pages_stack, stretch=1)

    def _build_installed_page(self) -> QWidget:
        """صفحه اول (ایندکس ۰): دکمه نصب `.zip` و لیست کارت‌های افزونه‌های نصب‌شده."""
        page = QWidget()
        page.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        page.setMinimumWidth(0)
        page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        page.setStyleSheet("background: transparent;")

        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(10)

        # دکمه برجسته نصب افزونه از فایل فشرده (.zip)
        self.btn_install_zip = QPushButton("📦 نصب افزونه (.zip)")
        self.btn_install_zip.setObjectName("installPluginZipBtn")
        self.btn_install_zip.setFixedHeight(38)
        _configure_responsive_button(self.btn_install_zip)
        self.btn_install_zip.setToolTip(
            "انتخاب بسته افزونه پایتونی با فرمت .zip (یا کشیدن و رها کردن فایل روی این پنل)"
        )
        self.btn_install_zip.clicked.connect(self._on_install_zip_clicked)
        page_layout.addWidget(self.btn_install_zip)

        # برچسب خلاصه آمار افزونه‌ها (تعداد کل / فعال / قرنطینه)
        self.summary_label = _make_responsive_label("", "pluginsSummaryLabel", word_wrap=True)
        page_layout.addWidget(self.summary_label)

        # بنر پیام بازخورد درون‌صفحه‌ای (موفقیت / خطا)
        self.feedback_banner = _make_responsive_label("", "pluginsFeedbackBanner", word_wrap=True)
        self.feedback_banner.hide()
        page_layout.addWidget(self.feedback_banner)

        # خط جداکننده
        divider = QFrame()
        divider.setObjectName("divider")
        page_layout.addWidget(divider)

        # ناحیه اسکرول عمودی کارت‌های افزونه‌ها (بدون اسکرول افقی قطعی)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setStyleSheet("background: transparent;")

        self.content_widget = QWidget()
        self.content_widget.setMinimumWidth(0)
        self.content_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.content_widget.setStyleSheet("background: transparent;")

        self.cards_layout = QVBoxLayout(self.content_widget)
        # حاشیه سمت چپ (۸ پیکسل) برای فاصله تنفس با اسکرول‌بار عمودی در چیدمان RTL
        self.cards_layout.setContentsMargins(8, 2, 2, 8)
        self.cards_layout.setSpacing(10)

        # ویجت حالت خالی (وقتی هنوز هیچ افزونه‌ای نصب نشده است)
        self.empty_state_frame = QFrame()
        self.empty_state_frame.setObjectName("pluginsEmptyState")
        self.empty_state_frame.setMinimumWidth(0)
        self.empty_state_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        empty_layout = QVBoxLayout(self.empty_state_frame)
        empty_layout.setContentsMargins(14, 20, 14, 20)
        empty_layout.setSpacing(8)

        empty_icon = QLabel("🧩")
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon.setStyleSheet("font-size: 28px; background: transparent; border: none;")

        self.empty_title = _make_responsive_label("هنوز افزونه‌ای نصب نشده است", "emptyTitle", word_wrap=True)
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_hint = _make_responsive_label(
            "برای افزودن ابزارهای پایتونی جدید، روی دکمه «نصب افزونه (.zip)» کلیک کنید "
            "یا فایل .zip افزونه را مستقیماً در این بخش رها نمایید.",
            "emptyHint",
            word_wrap=True,
        )
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_layout.addWidget(empty_icon)
        empty_layout.addWidget(self.empty_title)
        empty_layout.addWidget(self.empty_hint)

        self.cards_layout.addWidget(self.empty_state_frame)
        self.cards_layout.addStretch(1)

        self.scroll_area.setWidget(self.content_widget)
        page_layout.addWidget(self.scroll_area, stretch=1)
        return page

    def _build_creator_page(self) -> QWidget:
        """
        صفحه دوم (ایندکس ۱): بخش «ساخت افزونه با AI»
        شامل معرفی کوتاه، ورودی اختیاری ایده، چک‌باکس‌های قابلیت‌ها (۲×۲)، گزینه اسکریپت `.zip`،
        دکمه کپی پرامپت کامل انگلیسی، پیش‌نمایش بازشونده و کارت راهنمای ۳ مرحله‌ای.
        """
        page = QWidget()
        page.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        page.setMinimumWidth(0)
        page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        page.setStyleSheet("background: transparent;")

        outer_layout = QVBoxLayout(page)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.creator_scroll_area = QScrollArea()
        self.creator_scroll_area.setWidgetResizable(True)
        self.creator_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.creator_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.creator_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.creator_scroll_area.setStyleSheet("background: transparent;")

        self.creator_content_widget = QWidget()
        self.creator_content_widget.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.creator_content_widget.setMinimumWidth(0)
        self.creator_content_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.creator_content_widget.setStyleSheet("background: transparent;")

        content_layout = QVBoxLayout(self.creator_content_widget)
        content_layout.setContentsMargins(8, 2, 2, 12)
        content_layout.setSpacing(10)

        # ۱. کادر معرفی کوتاه
        self.creator_intro_card = QFrame()
        self.creator_intro_card.setObjectName("creatorIntroCard")
        self.creator_intro_card.setMinimumWidth(0)
        self.creator_intro_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        intro_layout = QVBoxLayout(self.creator_intro_card)
        intro_layout.setContentsMargins(11, 10, 11, 10)
        intro_layout.setSpacing(4)

        self.creator_intro_label = _make_responsive_label(
            "با کپی کردن پرامپت تخصصی زیر و تحویل آن به هر هوش مصنوعی کدنویس خارجی "
            "(مانند Claude، ChatGPT، DeepSeek یا Gemini)، می‌توانید بدون نیاز به مطالعه کدهای داخلی برنامه، "
            "افزونه پایتونی کاملاً سازگار با CCR را بسازید.",
            "creatorIntroText",
            word_wrap=True,
        )
        intro_layout.addWidget(self.creator_intro_label)
        content_layout.addWidget(self.creator_intro_card)

        # ۲. ورودی اختیاری ایده افزونه
        idea_label = _make_responsive_label("ایده افزونه (اختیاری):", "fieldLabel", word_wrap=True)
        content_layout.addWidget(idea_label)

        self.creator_idea_edit = QPlainTextEdit()
        self.creator_idea_edit.setObjectName("creatorIdeaEdit")
        self.creator_idea_edit.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.creator_idea_edit.setFixedHeight(100)
        self.creator_idea_edit.setMinimumWidth(0)
        self.creator_idea_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.creator_idea_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.creator_idea_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.creator_idea_edit.setPlaceholderText(
            "مثلاً: یک مبدل تاریخ شمسی و میلادی در پنل کناری با دکمه کپی تاریخ..."
        )
        self.creator_idea_edit.textChanged.connect(self._on_creator_inputs_changed)
        content_layout.addWidget(self.creator_idea_edit)

        # ۳. بخش انتخاب قابلیت‌ها (چک‌باکس‌های ۲×۲ تولیدشده از CAPABILITY_SPECS)
        caps_header = _make_responsive_label(
            "قابلیت‌های مورد نیاز (اختیاری):",
            "fieldLabel",
            word_wrap=True,
        )
        content_layout.addWidget(caps_header)

        self.creator_caps_card = QFrame()
        self.creator_caps_card.setObjectName("creatorCapsCard")
        self.creator_caps_card.setMinimumWidth(0)
        self.creator_caps_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        caps_grid = QGridLayout(self.creator_caps_card)
        caps_grid.setContentsMargins(10, 9, 10, 9)
        caps_grid.setHorizontalSpacing(8)
        caps_grid.setVerticalSpacing(7)
        caps_grid.setColumnStretch(0, 1)
        caps_grid.setColumnStretch(1, 1)

        self._capability_checkboxes.clear()
        for idx, (cap_key, spec) in enumerate(CAPABILITY_SPECS.items()):
            cb = QCheckBox(spec["label_fa"])
            cb.setObjectName("creatorCapCheckBox")
            cb.setMinimumWidth(0)
            cb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.setToolTip(spec["short_desc_fa"])
            cb.toggled.connect(self._on_creator_inputs_changed)
            self._capability_checkboxes[cap_key] = cb
            caps_grid.addWidget(cb, idx // 2, idx % 2)

        content_layout.addWidget(self.creator_caps_card)

        # ۴. چک‌باکس اسکریپت بسته‌بندی .zip (پیش‌فرض تیک‌خورده)
        self.chk_include_zip_helper = QCheckBox("درج اسکریپت آماده ساخت فایل .zip در خروجی هوش مصنوعی")
        self.chk_include_zip_helper.setObjectName("creatorZipHelperCheckBox")
        self.chk_include_zip_helper.setChecked(True)
        self.chk_include_zip_helper.setMinimumWidth(0)
        self.chk_include_zip_helper.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.chk_include_zip_helper.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_include_zip_helper.setToolTip(
            "از مدل می‌خواهد در انتهای پاسخ، اسکریپت مستقل build_zip.py را برای ساخت بسته .zip استاندارد ارائه دهد."
        )
        self.chk_include_zip_helper.toggled.connect(self._on_creator_inputs_changed)
        content_layout.addWidget(self.chk_include_zip_helper)

        # ۵. دکمه‌های عملیات (صرفاً کپی کلیپ‌بورد و پیش‌نمایش؛ بدون هیچ دکمه ارسال به چت)
        self.btn_copy_prompt = QPushButton(self._COPY_BTN_DEFAULT_TEXT)
        self.btn_copy_prompt.setObjectName("copyPluginPromptBtn")
        self.btn_copy_prompt.setFixedHeight(38)
        _configure_responsive_button(self.btn_copy_prompt)
        self.btn_copy_prompt.setToolTip("تولید پرامپت نهایی انگلیسی و کپی مستقیم آن در کلیپ‌بورد سیستم")
        self.btn_copy_prompt.clicked.connect(self._copy_generated_prompt)
        content_layout.addWidget(self.btn_copy_prompt)

        self.btn_toggle_preview = QPushButton("👁️ نمایش پیش‌نمایش پرامپت")
        self.btn_toggle_preview.setObjectName("togglePromptPreviewBtn")
        self.btn_toggle_preview.setCheckable(True)
        self.btn_toggle_preview.setChecked(False)
        self.btn_toggle_preview.setFixedHeight(32)
        _configure_responsive_button(self.btn_toggle_preview)
        self.btn_toggle_preview.toggled.connect(self._on_toggle_preview_toggled)
        content_layout.addWidget(self.btn_toggle_preview)

        # ۶. کادر پیش‌نمایش پرامپت (به‌صورت پیش‌فرض مخفی؛ جهت LTR و فونت Monospace)
        self.preview_container = QWidget()
        self.preview_container.setMinimumWidth(0)
        self.preview_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.preview_container.setStyleSheet("background: transparent;")

        preview_layout = QVBoxLayout(self.preview_container)
        preview_layout.setContentsMargins(0, 2, 0, 2)
        preview_layout.setSpacing(5)

        self.prompt_preview_edit = QPlainTextEdit()
        self.prompt_preview_edit.setObjectName("promptPreviewBox")
        self.prompt_preview_edit.setReadOnly(True)
        self.prompt_preview_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.prompt_preview_edit.setMinimumHeight(220)
        self.prompt_preview_edit.setMinimumWidth(0)
        self.prompt_preview_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.prompt_preview_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.prompt_preview_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        mono_font = QFont("Consolas", 9)
        mono_font.setStyleHint(QFont.StyleHint.Monospace)
        self.prompt_preview_edit.setFont(mono_font)

        self.prompt_stats_label = _make_responsive_label("", "promptStatsLabel", word_wrap=True)

        preview_layout.addWidget(self.prompt_preview_edit)
        preview_layout.addWidget(self.prompt_stats_label)
        self.preview_container.hide()
        content_layout.addWidget(self.preview_container)

        # ۷. کارت راهنمای ۳ مرحله‌ای در پایین صفحه
        self.creator_guide_card = QFrame()
        self.creator_guide_card.setObjectName("creatorGuideCard")
        self.creator_guide_card.setMinimumWidth(0)
        self.creator_guide_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        guide_layout = QVBoxLayout(self.creator_guide_card)
        guide_layout.setContentsMargins(12, 11, 12, 11)
        guide_layout.setSpacing(6)

        self.guide_title_label = _make_responsive_label(
            "🧭 راهنمای ۳ مرحله‌ای ساخت و نصب",
            "creatorGuideTitle",
            word_wrap=True,
        )
        guide_layout.addWidget(self.guide_title_label)

        steps = [
            "۱. پرامپت را کپی کرده و در هوش مصنوعی کدنویس دلخواه خود ارسال کنید.",
            "۲. فایل‌های تولیدشده (manifest.json، plugin.py و icon.svg) را مستقیم در ریشه یک فایل .zip فشرده کنید.",
            "۳. به تب «افزونه‌های نصب‌شده» برگردید و از طریق دکمه «نصب افزونه (.zip)» افزونه را اضافه کنید.",
        ]
        self._guide_step_labels: List[QLabel] = []
        for step_text in steps:
            step_lbl = _make_responsive_label(step_text, "creatorGuideStep", word_wrap=True)
            self._guide_step_labels.append(step_lbl)
            guide_layout.addWidget(step_lbl)

        content_layout.addWidget(self.creator_guide_card)
        content_layout.addStretch(1)

        self.creator_scroll_area.setWidget(self.creator_content_widget)
        outer_layout.addWidget(self.creator_scroll_area, stretch=1)
        return page

    def _connect_manager_signals(self) -> None:
        self.plugin_manager.plugins_changed.connect(self.refresh_plugins)
        self.plugin_manager.plugin_error_occurred.connect(self._on_manager_plugin_error)

    # ---------------------------------------------------------------
    # مدیریت ناوبری تب‌های بالا و منطق صفحه «ساخت افزونه با AI»
    # ---------------------------------------------------------------

    def _on_segmented_tab_clicked(self, page_index: int) -> None:
        if page_index == self.PAGE_CREATOR:
            self.pages_stack.setCurrentIndex(self.PAGE_CREATOR)
            if self.preview_container.isVisible():
                self._refresh_prompt_preview()
        else:
            self.pages_stack.setCurrentIndex(self.PAGE_INSTALLED)

    def _collect_selected_capabilities(self) -> List[str]:
        return [
            cap_key
            for cap_key, cb in self._capability_checkboxes.items()
            if cb.isChecked()
        ]

    def _build_current_creator_prompt(self) -> str:
        user_idea = self.creator_idea_edit.toPlainText().strip()
        selected_caps = self._collect_selected_capabilities()
        include_zip = self.chk_include_zip_helper.isChecked()
        return build_plugin_creator_prompt(
            user_idea=user_idea,
            selected_capabilities=selected_caps if selected_caps else None,
            include_zip_helper=include_zip,
        )

    def _on_creator_inputs_changed(self) -> None:
        if self.preview_container.isVisible():
            self._refresh_prompt_preview()

    def _refresh_prompt_preview(self, prompt_text: Optional[str] = None) -> None:
        text = prompt_text if prompt_text is not None else self._build_current_creator_prompt()
        self.prompt_preview_edit.setPlainText(text)
        stats = get_prompt_stats(text)
        self.prompt_stats_label.setText(
            f"آمار پرامپت: {stats['chars']:,} کاراکتر  •  {stats['words']:,} کلمه  •  "
            f"حدود {stats['estimated_tokens']:,} توکن"
        )

    def _on_toggle_preview_toggled(self, checked: bool) -> None:
        if checked:
            self._refresh_prompt_preview()
            self.preview_container.show()
            self.btn_toggle_preview.setText("🙈 مخفی کردن پیش‌نمایش")
        else:
            self.preview_container.hide()
            self.btn_toggle_preview.setText("👁️ نمایش پیش‌نمایش پرامپت")

    def _copy_generated_prompt(self) -> None:
        """ساخت پرامپت انگلیسی نهایی، کپی در کلیپ‌بورد سیستم و نمایش بازخورد ۲ ثانیه‌ای «کپی شد ✓»."""
        prompt = self._build_current_creator_prompt()
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(prompt)

        if self.preview_container.isVisible():
            self._refresh_prompt_preview(prompt)

        self.btn_copy_prompt.setText(self._COPY_BTN_SUCCESS_TEXT)
        self._copy_feedback_timer.start(2000)

    def _reset_copy_prompt_button_text(self) -> None:
        if hasattr(self, "btn_copy_prompt"):
            self.btn_copy_prompt.setText(self._COPY_BTN_DEFAULT_TEXT)

    # ---------------------------------------------------------------
    # مدیریت رندر مجدد لیست کارت‌های افزونه و آمار
    # ---------------------------------------------------------------

    def refresh_plugins(self) -> None:
        """بازسازی ایمن لیست کارت‌های افزونه‌های نصب‌شده با تک‌واکشی پالت تم."""
        for card in self._cards:
            self.cards_layout.removeWidget(card)
            card.deleteLater()
        self._cards.clear()

        records = self.plugin_manager.get_all_plugins()

        if not records:
            self.empty_state_frame.show()
            self.summary_label.setText("تعداد افزونه‌های نصب‌شده: ۰")
            return

        self.empty_state_frame.hide()

        enabled_count = sum(1 for r in records if r.status == STATUS_ENABLED)
        error_count = sum(1 for r in records if r.status == STATUS_ERROR)
        summary_parts = [f"نصب‌شده: {len(records)}", f"فعال: {enabled_count}"]
        if error_count > 0:
            summary_parts.append(f"قرنطینه: {error_count}")
        self.summary_label.setText("  |  ".join(summary_parts))

        # تک‌واکشی پالت تم پیش از حلقه و تزریق یکسان به تمام کارت‌ها
        pal = get_theme_palette()

        # درج کارت‌ها پیش از stretch پایانی
        insert_pos = 1  # اندیس 0 متعلق به empty_state_frame است
        for rec in records:
            card = PluginCardWidget(rec, self.content_widget, theme_palette=pal)
            card.toggle_requested.connect(self._on_plugin_toggle_requested)
            card.settings_requested.connect(self._on_plugin_settings_requested)
            card.error_details_requested.connect(self._on_plugin_error_details_requested)
            card.uninstall_requested.connect(self._on_plugin_uninstall_requested)
            card.open_sidebar_requested.connect(self.open_plugin_panel_requested.emit)

            self.cards_layout.insertWidget(insert_pos, card)
            insert_pos += 1
            self._cards.append(card)

    # ---------------------------------------------------------------
    # نصب از فایل فشرده (.zip) و پشتیبانی از Drag & Drop
    # ---------------------------------------------------------------

    def _on_install_zip_clicked(self) -> None:
        """باز کردن پنجره انتخاب فایل با فیلتر `*.zip` و تحویل به `PluginManager.install_from_zip`."""
        zip_path, _ = QFileDialog.getOpenFileName(
            self,
            "انتخاب بسته افزونه پایتونی (.zip)",
            "",
            "بسته افزونه CCR (*.zip)",
        )
        if zip_path:
            self._install_zip_file(zip_path)

    def _install_zip_file(self, zip_path: str) -> None:
        # در صورت رها کردن فایل .zip هنگام حضور در تب ساخت پرامپت، به تب افزونه‌های نصب‌شده برگرد
        if self.pages_stack.currentIndex() != self.PAGE_INSTALLED:
            self.btn_tab_installed.setChecked(True)
            self.pages_stack.setCurrentIndex(self.PAGE_INSTALLED)

        ok, message = self.plugin_manager.install_from_zip(zip_path)
        if ok:
            self._show_inline_feedback(f"✅ {message}", "success")
            self.status_message.emit(message, "success")
        else:
            self._show_inline_feedback("❌ خطا در نصب افزونه", "error")
            self.status_message.emit("نصب افزونه با خطا مواجه شد", "error")
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("خطا در نصب بسته افزونه")
            msg_box.setIcon(QMessageBox.Icon.Warning)
            msg_box.setText(message)
            msg_box.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            msg_box.addButton("متوجه شدم", QMessageBox.ButtonRole.AcceptRole)
            msg_box.exec()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and url.toLocalFile().lower().endswith(".zip"):
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if mime and mime.hasUrls():
            zip_files = [
                u.toLocalFile()
                for u in mime.urls()
                if u.isLocalFile() and u.toLocalFile().lower().endswith(".zip")
            ]
            if zip_files:
                event.acceptProposedAction()
                for zp in zip_files:
                    self._install_zip_file(zp)
                return
        super().dropEvent(event)

    # ---------------------------------------------------------------
    # عملیات کارت‌های افزونه (فعال/غیرفعال، تنظیمات، گزارش خطا و حذف)
    # ---------------------------------------------------------------

    def _on_plugin_toggle_requested(self, plugin_id: str, enable: bool) -> None:
        rec = self.plugin_manager.get_plugin(plugin_id)
        if rec is None:
            return

        if enable:
            ok = self.plugin_manager.enable_plugin(plugin_id)
            if ok:
                msg = f"افزونه «{rec.name}» فعال شد."
                self._show_inline_feedback(f"✅ {msg}", "success")
                self.status_message.emit(msg, "success")
            else:
                msg = f"فعال‌سازی افزونه «{rec.name}» با خطا مواجه و قرنطینه شد."
                self._show_inline_feedback(f"⚠️ {msg}", "error")
                self.status_message.emit(msg, "error")
        else:
            self.plugin_manager.disable_plugin(plugin_id)
            msg = f"افزونه «{rec.name}» غیرفعال شد."
            self._show_inline_feedback(msg, "info")
            self.status_message.emit(msg, "info")

    def _on_plugin_settings_requested(self, plugin_id: str) -> None:
        rec = self.plugin_manager.get_plugin(plugin_id)
        if rec is None or rec.status != STATUS_ENABLED:
            return

        settings_widget = self.plugin_manager.create_plugin_settings_widget(plugin_id)
        if settings_widget is None:
            updated_rec = self.plugin_manager.get_plugin(plugin_id)
            if updated_rec and updated_rec.status == STATUS_ERROR:
                self._show_inline_feedback(
                    f"⚠️ ویجت تنظیمات «{updated_rec.name}» خطا داد و افزونه قرنطینه شد.",
                    "error",
                )
            else:
                self._show_inline_feedback(
                    f"افزونه «{rec.name}» ویجت تنظیماتی ارائه نکرد.",
                    "info",
                )
            return

        dlg = PluginSettingsDialog(rec, settings_widget, self.plugin_manager, parent=self)
        dlg.exec()
        dlg.deleteLater()

    def _on_plugin_error_details_requested(self, plugin_id: str) -> None:
        rec = self.plugin_manager.get_plugin(plugin_id)
        if rec is None:
            return

        dlg = PluginErrorDialog(rec, parent=self)
        dlg.retry_requested.connect(self._on_retry_plugin_requested)
        dlg.exec()
        dlg.deleteLater()

    def _on_retry_plugin_requested(self, plugin_id: str) -> None:
        rec = self.plugin_manager.get_plugin(plugin_id)
        plugin_name = rec.name if rec else plugin_id

        ok = self.plugin_manager.retry_plugin(plugin_id)
        if ok:
            msg = f"قرنطینه پاک شد و افزونه «{plugin_name}» با موفقیت فعال گردید."
            self._show_inline_feedback(f"✅ {msg}", "success")
            self.status_message.emit(msg, "success")
        else:
            msg = f"تلاش مجدد برای «{plugin_name}» همچنان با خطا مواجه شد."
            self._show_inline_feedback(f"❌ {msg}", "error")
            self.status_message.emit(msg, "error")

    def _on_plugin_uninstall_requested(self, plugin_id: str) -> None:
        rec = self.plugin_manager.get_plugin(plugin_id)
        if rec is None:
            return

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("تایید حذف افزونه")
        msg_box.setIcon(QMessageBox.Icon.Warning)
        msg_box.setText(
            f"آیا از حذف کامل افزونه «{rec.name}» (نسخه {rec.manifest.version}) مطمئن هستید؟\n\n"
            "با تایید این عملیات، پوشه فایل‌ها و تمام تنظیمات ذخیره‌شده این افزونه از سیستم پاک می‌شوند."
        )
        msg_box.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        btn_yes = msg_box.addButton("بله، حذف کامل", QMessageBox.ButtonRole.DestructiveRole)
        msg_box.addButton("انصراف", QMessageBox.ButtonRole.RejectRole)
        msg_box.exec()

        if msg_box.clickedButton() != btn_yes:
            return

        ok, message = self.plugin_manager.uninstall_plugin(plugin_id)
        if ok:
            self._show_inline_feedback(f"🗑️ {message}", "info")
            self.status_message.emit(message, "info")
        else:
            self._show_inline_feedback("❌ خطا در حذف افزونه", "error")
            QMessageBox.warning(self, "خطا در حذف افزونه", message)

    def _on_manager_plugin_error(self, plugin_id: str, error_summary: str) -> None:
        rec = self.plugin_manager.get_plugin(plugin_id)
        name = rec.name if rec else plugin_id
        self._show_inline_feedback(
            f"⚠️ خطا در افزونه «{name}»: قرنطینه خودکار انجام شد.",
            "error",
        )

    # ---------------------------------------------------------------
    # مدیریت بنر بازخورد درون‌صفحه‌ای و همگام‌سازی تم
    # ---------------------------------------------------------------

    def _show_inline_feedback(self, text: str, level: str = "info") -> None:
        color_map = {
            "success": ("#10b981", "rgba(16, 185, 129, 0.14)", "rgba(16, 185, 129, 0.42)"),
            "error": ("#ef4444", "rgba(239, 68, 68, 0.14)", "rgba(239, 68, 68, 0.45)"),
            "warning": ("#f59e0b", "rgba(245, 158, 11, 0.14)", "rgba(245, 158, 11, 0.42)"),
            "info": ("#3b82f6", "rgba(59, 130, 246, 0.14)", "rgba(59, 130, 246, 0.40)"),
        }
        fg, bg, border = color_map.get(level, color_map["info"])
        self.feedback_banner.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {border}; "
            f"border-radius: 7px; padding: 7px 9px; font-size: 11.5px; font-weight: bold;"
        )
        self.feedback_banner.setText(text)
        self.feedback_banner.show()
        self._feedback_timer.start(5500)

    def _hide_inline_feedback(self) -> None:
        self.feedback_banner.hide()

    def apply_theme(self, palette: Optional[Dict[str, str]] = None) -> None:
        """به‌روزرسانی ظاهر کل پنل مدیریت افزونه‌ها، سوئیچر بالا، بخش ساخت با AI و کارت‌ها با تک‌واکشی پالت."""
        pal = palette if isinstance(palette, dict) else get_theme_palette()
        self.setStyleSheet(f"""
            QFrame#pluginsPanel {{
                background-color: transparent;
                border: none;
            }}
            QFrame#pluginsSegmentedBar {{
                background-color: rgba({pal['text_rgb']}, 0.06);
                border: 1px solid {pal['border']};
                border-radius: 9px;
            }}
            QPushButton#pluginsSegTabBtn {{
                background-color: transparent;
                color: {pal['muted']};
                border: none;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QPushButton#pluginsSegTabBtn:hover:!checked {{
                color: {pal['text']};
                background-color: rgba({pal['text_rgb']}, 0.06);
            }}
            QPushButton#pluginsSegTabBtn:checked {{
                background-color: {pal['accent']};
                color: #ffffff;
            }}
            QPushButton#installPluginZipBtn,
            QPushButton#copyPluginPromptBtn {{
                background-color: {pal['accent']};
                color: #ffffff;
                border: none;
                border-radius: 8px;
                padding: 7px 12px;
                font-size: 12.5px;
                font-weight: bold;
            }}
            QPushButton#installPluginZipBtn:hover,
            QPushButton#copyPluginPromptBtn:hover {{
                background-color: {pal['accent_hover']};
            }}
            QPushButton#installPluginZipBtn:pressed,
            QPushButton#copyPluginPromptBtn:pressed {{
                background-color: {pal['accent_pressed']};
            }}
            QPushButton#togglePromptPreviewBtn {{
                background-color: rgba({pal['text_rgb']}, 0.07);
                color: {pal['text']};
                border: 1px solid {pal['border']};
                border-radius: 7px;
                padding: 5px 10px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QPushButton#togglePromptPreviewBtn:hover {{
                background-color: rgba({pal['text_rgb']}, 0.13);
                border: 1px solid {pal['accent']};
            }}
            QPushButton#togglePromptPreviewBtn:checked {{
                border: 1px solid {pal['accent']};
                background-color: rgba({pal['accent_rgb']}, 0.14);
            }}
            QLabel#pluginsSummaryLabel {{
                color: {pal['muted']};
                font-size: 11px;
                background: transparent;
                border: none;
            }}
            QFrame#pluginsEmptyState {{
                background-color: rgba({pal['panel_rgb']}, 0.55);
                border: 1px dashed {pal['border']};
                border-radius: 10px;
            }}
            QLabel#emptyTitle {{
                color: {pal['text']};
                font-size: 13px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#emptyHint {{
                color: {pal['muted']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
            QFrame#creatorIntroCard,
            QFrame#creatorCapsCard,
            QFrame#creatorGuideCard {{
                background-color: rgba({pal['panel_rgb']}, 0.78);
                border: 1px solid {pal['border']};
                border-radius: 9px;
            }}
            QLabel#creatorIntroText {{
                color: {pal['text']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
            QPlainTextEdit#creatorIdeaEdit {{
                background-color: rgba({pal['panel_rgb']}, 0.85);
                color: {pal['text']};
                border: 1px solid {pal['border']};
                border-radius: 8px;
                padding: 8px;
                font-size: 12px;
            }}
            QPlainTextEdit#creatorIdeaEdit:focus {{
                border: 1px solid {pal['accent']};
            }}
            QCheckBox#creatorCapCheckBox,
            QCheckBox#creatorZipHelperCheckBox {{
                color: {pal['text']};
                font-size: 11.5px;
                spacing: 6px;
                background: transparent;
            }}
            QCheckBox#creatorCapCheckBox::indicator,
            QCheckBox#creatorZipHelperCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid rgba({pal['text_rgb']}, 0.32);
                background-color: rgba({pal['panel_rgb']}, 0.90);
            }}
            QCheckBox#creatorCapCheckBox::indicator:checked,
            QCheckBox#creatorZipHelperCheckBox::indicator:checked {{
                background-color: {pal['accent']};
                border: 1px solid {pal['accent']};
            }}
            QPlainTextEdit#promptPreviewBox {{
                background-color: {pal['panel']};
                color: {pal['text']};
                border: 1px solid {pal['border']};
                border-radius: 8px;
                padding: 8px;
                font-family: Consolas, "Courier New", monospace;
                font-size: 11px;
            }}
            QLabel#promptStatsLabel {{
                color: {pal['muted']};
                font-size: 10.5px;
                background: transparent;
                border: none;
            }}
            QLabel#creatorGuideTitle {{
                color: {pal['accent']};
                font-size: 12px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#creatorGuideStep {{
                color: {pal['text']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
        """)

        for card in self._cards:
            card.apply_theme(pal)

    def reload_theme(self) -> None:
        """نام معادل جهت همخوانی با سایر پنل‌های رابط کاربری در `MainWindow._apply_styles`."""
        self.apply_theme()


__all__ = [
    "PluginErrorDialog",
    "PluginSettingsDialog",
    "PluginCardWidget",
    "PluginsPanel",
    "create_plugin_fallback_icon",
    "load_plugin_record_icon",
]