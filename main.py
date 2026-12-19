"""
برنامه پیشنهاددهنده پروژه برنامه‌نویسی (معماری لایه‌بندی شده)
نقطه ورود برنامه در ریشه اصلی پروژه (مسیر: main.py)
------------------------------------------------------------------
وظایف:
۱. حفظ هویت پنجره بومی برای پشتیبانی کامل از Snap Assist و Task View.
۲. ایجاد هدر سفارشی با طراحی مدرن و استفاده از آیکون‌های SVG پویا.
۳. ارتباط مستقیم با API ویندوز با پشتیبانی از High DPI Scaling.
۴. پشتیبانی کامل از تغییر رنگ پویا (تم تاریک و روشن) با معماری تمیز و یکپارچه.
۵. پشتیبانی از تم‌های هوشمند (تطبیقی و سیستمی) از طریق توابع متمرکز در data.storage.
۶. محافظت سراسری در برابر استثناها (Global Exception Hook & Faulthandler) همراه با رهگیری
   و قرنطینه فوری خطاهای زمان اجرا در افزونه‌های پایتونی برای جلوگیری از کرش هسته برنامه.
۷. اتصال سیگنال حذف خودکار چت‌های خالی (chat_discarded) به سایدبار و اجرای جاروبگر نهایی هنگام خروج (cleanup_empty_chats).
۸. مدیریت QStackedWidget مرکزی جهت جابه‌جایی روان بین محیط گفتگو (ChatPanel) و صفحه آزمون تعیین سطح (AssessmentPanel).
۹. هماهنگی وضعیت دکمه ارسال نتایج آزمون به مدل میان storage، ChatPanel و AssessmentPanel در زمان شروع و پس از پایان آزمون.
۱۰. مدیریت ناهمگام حافظه بلندمدت میان‌چتی (Cross-Chat Memory) از طریق MemorySyncWorker:
    - اتصال تریگرهای تعویض چت، ایجاد گفتگوی جدید و حد نصاب ۶ پیام به صف ایمن ورکر پس‌زمینه.
    - همگام‌سازی اولیه تاریخچه قدیمی (Bootstrapping) بدون کندی راه‌اندازی برنامه.
    - هماهنگی دوطرفه با بخش «مدیریت حافظه میان‌چتی» در SettingsDrawer و وضعیت memory_enabled در ChatPanel.
    - هماهنگی چرخه حیات دکمه اختصاصی حافظه هر گفتگو (`use_memory`) در زمان بارگذاری چت، گفتگوی جدید و قفل سراسری.
۱۱. معماری سیستم افزونه‌های پایتونی و میزبان کشویی واحد سمت چپ:
    - نوار عمودی سمت چپ (Activity Bar) شامل دکمه آزمون تعیین سطح، دکمه مدیریت افزونه‌ها دقیقاً زیر آن،
      داک اسکرول‌پذیر بدون اسکرول‌بار آیکون افزونه‌های فعال دقیقاً بالای چرخ‌دنده تنظیمات و دکمه تنظیمات.
    - میزبان کشویی واحد (`QStackedWidget`) برای `SettingsDrawer`، `PluginsPanel` و ویجت‌های `sidebar_panel`
      افزونه‌های فعال با عرض پویا و همگام‌سازی زنده در `resizeEvent` و حفظ عرض سایدبار گفتگوها.
    - مدیریت چرخه حیات `PluginManager`، تزریق `PluginContext` امن و بارگذاری افزونه‌های فعال با Crash-Loop Guard.
۱۲. سیستم به‌روزرسانی آفلاین برنامه با بسته `.zip` و اسکریپت کمکی جداشده:
    - افزودن دکمه به‌روزرسانی (`update_nav_btn`) زیر آیکون مدیریت افزونه‌ها در Activity Bar و ثبت `UpdatePanel`
      درون میزبان کشویی واحد سمت چپ با همگام‌سازی زنده تم و عرض پویا.
    - اجرای توالی ایمن قفل UI، توقف ورکرهای پس‌زمینه، تخلیه افزونه‌ها، فلاش SQLite (`prepare_for_update`)،
      پشتیبان‌گیری خودکار، Staging، پرتاب اسکریپت کمکی جداشده و نمایش گزارش نتیجه پس از راه‌اندازی مجدد.
۱۳. هویت بصری یکپارچه و آیکون رسمی برنامه در ویندوز:
    - ثبت شناسه یکتای `AppUserModelID` پیش از ساخت `QApplication` جهت جداسازی هویت CCR در تسک‌بار ویندوز.
    - بارگذاری و اعمال سراسری آیکون رسمی (`resources/log/logo.ico` / `logo.png`) روی `QApplication`، پنجره اصلی و تمام دیالوگ‌ها.
    - زمان‌بندی ساخت و ارتقای خودکار شورتکات دسکتاپ (`create_desktop_shortcut`) پس از آماده‌سازی Qt و فایل `.ico`.
۱۴. پشتیبانی از پین کردن گفتگوها در پنل تاریخچه چت (Pin / Unpin Chats):
    - اتصال سیگنال `pin_chat_requested` از `SidebarWidget` به متد دفاعی `_on_toggle_chat_pin` و لایه `storage.toggle_chat_pin`.
    - بازچینی فهرست سایدبار با حفظ قطعی گفتگوی باز فعلی، تداوم استریم فعال هوش مصنوعی و حفظ Highlight روی کارت فعال.
۱۵. یکپارچه‌سازی سیستم جستجوی پیشرفته گفتگوها (Advanced Chat Search):
    - اتصال سیگنال `search_requested` از دکمه ذره‌بین سایدبار و میان‌بر سراسری `Ctrl+K` به پنجره `SearchDialog`.
    - هدایت ایمن کاربر به گفتگوی انتخاب‌شده در نتایج جستجو با حفظ پایداری Multi-Session و اسکرول خودکار سایدبار.
۱۶. پشتیبانی از ویرایش پیام کاربر پس از ارسال و بازتولید پاسخ (Edit & Resend):
    - اتصال سیگنال `edit_message_requested` از `ChatPanel` به متد `_on_edit_message_requested`.
    - اعمال سیاست تایید هوشمند برای پیام‌های میانی گفتگو، به‌روزرسانی اتمیک دیتابیس، رفرش فوری نمای چت،
      عبور از خط لوله کامل تولید پاسخ (حافظه، پروفایل آزمون، افزونه‌ها و پیوست‌ها) و همگام‌سازی سایدبار.
۱۷. پشتیبانی از خروجی مارک‌داون غنی‌شده (Markdown Export) با پوشه خروجی مشترک:
    - مقداردهی `MarkdownExporter` در `MainWindow` و اتصال `export_markdown_requested` و `export_finished`.
    - استفاده از پوشه مشترک ذخیره‌شده در کلید `pdf_export_path` (با انتخاب در اولین اجرا و همگام‌سازی با `SettingsDrawer`).
    - جمع‌آوری متادیتای کامل گفتگو، وضعیت تیک چک‌لیست‌ها و نمایش اعلان نتیجه از طریق `ToastNotification`.
"""

import ctypes
import sys
import os
import traceback
import faulthandler
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Any

# فعال‌سازی ردیاب خطاهای سطح پایین (C++ / Segfault) در صورت وجود خروجی استاندارد
try:
    if sys.stderr is not None:
        faulthandler.enable()
except Exception:
    pass

# ===================================================================
# تنظیمات مسیردهی پروژه (تعریف مطلق Root Directory بدون اتکا به os.getcwd)
# ===================================================================
# اکنون که این فایل در ریشه پروژه (کنار ۵ پوشه اصلی) قرار دارد، مسیر جاری همان ریشه پروژه است
APP_ROOT: Path = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
PROJECT_ROOT = str(APP_ROOT)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from PySide6.QtCore import (
    Qt, QEvent, QSize, QTimer, QRectF, QPointF,
    QPropertyAnimation, QParallelAnimationGroup, QEasingCurve
)
from PySide6.QtGui import (
    QFontDatabase, QFont, QIcon, QColor, QPixmap, QPainter, QPen,
    QWheelEvent, QMouseEvent, QResizeEvent, QCursor, QCloseEvent,
    QKeySequence, QShortcut
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel,
    QSplitter, QPushButton, QComboBox, QStackedWidget, QSizePolicy,
    QScrollArea, QSpacerItem, QMessageBox, QFileDialog
)

# کتابخانه‌های لازم برای ارتباط با هسته ویندوز
try:
    from ctypes.wintypes import MSG
except ImportError:
    MSG = None

# ایمپورت ماژول‌ها بر اساس معماری لایه‌بندی شده
from data import storage
from ui.sidebar_panel import SidebarWidget
from ui.chat_panel import ChatWidget
from ui.assessment_panel import AssessmentPanel
from ui.settings_panel import SettingsDrawer
from ui.plugins_panel import PluginsPanel, load_plugin_record_icon
from ui.update_panel import UpdatePanel
from ui.search_dialog import SearchDialog
# کلاس‌های کاربردی (میانبرها، پیام شناور، نوتیفیکیشن دسکتاپ و صفحات راه‌اندازی)
from utils.shortcut_manager import ShortcutManager
from ui.toast import ToastNotification
from utils.notification_manager import NotificationManager
from ui.onboarding import OnboardingWindow
try:
    from ui.splash import SplashScreen
except ImportError:
    try:
        from ui.splash_screen import SplashScreen
    except ImportError:
        try:
            from ui.onboarding import SplashScreen
        except ImportError:
            SplashScreen = None
# ایمپورت ماژول ساخت شورتکات دسکتاپ و مبدل آیکون رسمی برنامه
from utils.shortcut import create_desktop_shortcut
from utils.icon_converter import load_app_icon
from utils.markdown_exporter import (
    MarkdownExporter,
    build_safe_markdown_filename,
    EXPORT_SOURCE_NAME,
)
from core.config import APP_USER_MODEL_ID

# ایمپورت پالت‌های تم و سازنده استایل و آیکون پویا
from ui.widgets import build_stylesheet, THEMES, ACCENTS, get_theme_icon, hex_to_rgb_str

# ایمپورت هسته شبکه، ورکر حافظه و موتور مدیریت افزونه‌های پایتونی
from core import api_client
from core.api_client import init_clients, MemorySyncWorker
from core.plugin_manager import PluginManager, PluginRecord
from core.updater import (
    get_app_root,
    get_current_app_version,
    inspect_update_zip,
    create_user_data_backup,
    stage_update_package,
    launch_detached_updater,
    consume_update_result,
)


# رفرنس سراسری به نمونه فعال PluginManager جهت استفاده در sys.excepthook
_ACTIVE_PLUGIN_MANAGER: Optional[PluginManager] = None


def _set_global_plugin_manager(manager: Optional[PluginManager]) -> None:
    """ثبت یا حذف رفرنس فعال PluginManager برای رهگیری استثناهای مدیریت‌نشده."""
    global _ACTIVE_PLUGIN_MANAGER
    _ACTIVE_PLUGIN_MANAGER = manager


def _install_global_exception_hook():
    """
    نصب قلاب سراسری خطا (Global Exception Hook) با لایه ایزولاسیون افزونه‌ها:
    ۱. ابتدا بررسی می‌کند آیا استثنای مدیریت‌نشده (به‌ویژه خطای داخل اسلات کلیک PySide6)
       متعلق به یکی از افزونه‌های پایتونی است یا خیر؛ در صورت تعلق، `PluginManager` آن افزونه
       را بلافاصله قرنطینه کرده، پنلش را می‌بندد، آیکونش را از داک حذف می‌کند و اعلان خطا نشان می‌دهد.
    ۲. در غیر این صورت، استثنا را لاگ کرده و مانع بسته شدن ناگهانی برنامه (qFatal/abort) می‌شود.
    """
    def _excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

        # اولویت اول: بررسی و قرنطینه خودکار خطاهای ناشی از افزونه‌های پایتونی
        pm = _ACTIVE_PLUGIN_MANAGER
        if pm is not None:
            try:
                if pm.handle_unhandled_exception(exc_type, exc_value, exc_tb):
                    print("\n[Plugin Exception Isolated - CCR Core Protected]:", file=sys.stderr)
                    traceback.print_exception(exc_type, exc_value, exc_tb)
                    return
            except Exception:
                traceback.print_exc()

        print("\n[Global Exception Caught - UI Protected]:", file=sys.stderr)
        traceback.print_exception(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook


def _load_app_fonts() -> dict:
    """بارگذاری فونت‌ها از پوشه resources/fonts و ثبت نگاشت نام آن‌ها در storage"""
    font_dir = os.path.join(PROJECT_ROOT, "resources", "fonts")
    loaded_fonts = {"سیستم (پیش‌فرض)": "Segoe UI"}

    if os.path.exists(font_dir):
        for folder_name in os.listdir(font_dir):
            folder_path = os.path.join(font_dir, folder_name)
            if os.path.isdir(folder_path):
                for filename in os.listdir(folder_path):
                    if filename.lower().endswith(".ttf"):
                        font_path = os.path.join(folder_path, filename)
                        font_id = QFontDatabase.addApplicationFont(font_path)
                        if font_id != -1:
                            families = QFontDatabase.applicationFontFamilies(font_id)
                            if families:
                                loaded_fonts[folder_name] = families[0]
                            break

    # ثبت دیکشنری فونت‌ها در لایه داده تا نام فنی فونت در بخش وب و PDF نیز در دسترس باشد
    storage.register_fonts(loaded_fonts)
    return loaded_fonts


def _create_valid_app_font(family: str, pt_size: int) -> QFont:
    """
    ساخت شیء QFont با تضمین مقدار معتبر و مثبت برای pointSize.
    این تابع از بروز هشدار QFont::setPointSize: Point size <= 0 (-1) در ویجت‌های فرزند جلوگیری می‌کند.
    """
    safe_pt = max(9, int(pt_size))
    font = QFont()
    font.setFamily(family if family else "Segoe UI")
    font.setPointSize(safe_pt)
    font.setStyleStrategy(QFont.PreferAntialias)
    return font


def _get_plugins_manager_icon(theme_mode: str) -> QIcon:
    """
    بارگذاری آیکون پازل/ماژول مدیریت افزونه‌ها با هماهنگی کامل با تم تاریک/روشن.
    در صورت نبود فایل SVG اختصاصی در resources/icons، یک آیکون برداری تمیز پازل رسم می‌شود.
    """
    resolved_mode = storage.resolve_theme(theme_mode)
    icons_dir = os.path.join(PROJECT_ROOT, "resources", "icons")
    for candidate in ("plugins.svg", "puzzle.svg", "extensions.svg"):
        svg_path = os.path.join(icons_dir, candidate)
        if os.path.exists(svg_path):
            return get_theme_icon(candidate, resolved_mode)

    # رسم برداری مینیمال آیکون پازل/ماژول (هماهنگ با ضخامت خط assessment.svg و Settings.svg)
    stroke_color = QColor("#f1f1f1" if resolved_mode == "dark" else "#1f2937")
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(stroke_color)
    pen.setWidthF(1.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    # چهار بلوک ماژولار پازل (سه بلوک تراز + یک بلوک شناور در گوشه بالا-راست به معنای افزودن افزونه)
    painter.drawRoundedRect(3, 3, 7, 7, 2, 2)
    painter.drawRoundedRect(3, 14, 7, 7, 2, 2)
    painter.drawRoundedRect(14, 14, 7, 7, 2, 2)
    painter.drawRoundedRect(14, 3, 7, 7, 2, 2)
    # علامت «+» ظریف درون بلوک بالا-راست (استفاده از QPointF جهت سازگاری کامل با PySide6)
    painter.drawLine(QPointF(17.5, 5.2), QPointF(17.5, 7.8))
    painter.drawLine(QPointF(16.2, 6.5), QPointF(18.8, 6.5))

    painter.end()
    return QIcon(pixmap)


def _get_update_nav_icon(theme_mode: str) -> QIcon:
    """
    بارگذاری آیکون به‌روزرسانی برنامه با هماهنگی کامل با تم تاریک/روشن.
    در صورت نبود فایل SVG اختصاصی در resources/icons، یک آیکون برداری واضح دو فلش چرخشی رسم می‌شود.
    """
    resolved_mode = storage.resolve_theme(theme_mode)
    icons_dir = os.path.join(PROJECT_ROOT, "resources", "icons")
    for candidate in ("update.svg", "app_update.svg", "refresh.svg"):
        svg_path = os.path.join(icons_dir, candidate)
        if os.path.exists(svg_path):
            return get_theme_icon(candidate, resolved_mode)

    stroke_color = QColor("#f1f1f1" if resolved_mode == "dark" else "#1f2937")
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(stroke_color)
    pen.setWidthF(1.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    arc_rect = QRectF(4.5, 4.5, 15.0, 15.0)
    # کمان بالایی با نوک فلش جهت‌دار (ساعت‌گرد)
    painter.drawArc(arc_rect, 25 * 16, 135 * 16)
    painter.drawLine(QPointF(18.8, 8.8), QPointF(19.3, 5.1))
    painter.drawLine(QPointF(18.8, 8.8), QPointF(15.2, 8.5))

    # کمان پایینی با نوک فلش جهت‌دار (ساعت‌گرد)
    painter.drawArc(arc_rect, 205 * 16, 135 * 16)
    painter.drawLine(QPointF(5.2, 15.2), QPointF(4.7, 18.9))
    painter.drawLine(QPointF(5.2, 15.2), QPointF(8.8, 15.5))

    painter.end()
    return QIcon(pixmap)


# ===================================================================
# اسکرول‌اریای عمودی باریک با اسکرول‌بارهای مخفی ویژه داک آیکون افزونه‌ها
# ===================================================================
class _PluginDockScrollArea(QScrollArea):
    """
    کانتینر اسکرول‌پذیر عمودی باریک برای ناحیه داک آیکون افزونه‌های فعال (بالای چرخ‌دنده تنظیمات):
    - نوارهای اسکرول افقی و عمودی کاملاً مخفی هستند (`ScrollBarAlwaysOff`).
    - از چرخ ماوس (Mouse Wheel) برای پیمایش نرم در زمان نصب بیش از ۳ افزونه پشتیبانی می‌کند.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("pluginDockScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("background: transparent; border: none;")

    def wheelEvent(self, event: QWheelEvent):
        vbar = self.verticalScrollBar()
        if vbar is not None and vbar.maximum() > 0:
            delta_y = event.angleDelta().y()
            if delta_y != 0:
                step = -int(delta_y / 3)
                vbar.setValue(vbar.value() + step)
                event.accept()
                return
        super().wheelEvent(event)


# ===================================================================
# کلاس نوار عنوان سفارشی (Custom Title Bar)
# ===================================================================
class CustomTitleBar(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.parent_window = parent
        self.setObjectName("customTitleBar")
        self.setFixedHeight(45)
        self.setAttribute(Qt.WA_StyledBackground, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        right_spacer = QLabel()
        right_spacer.setFixedWidth(135)
        right_spacer.setStyleSheet("background: transparent;")

        self.title_label = QLabel("اتاق فرمان برنامه نویسی")
        self.title_label.setObjectName("title")
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setStyleSheet("background: transparent;")

        self.btn_minimize = QPushButton()
        self.btn_maximize = QPushButton()
        self.btn_close = QPushButton()
        self.btn_close.setObjectName("closeBtn")

        # مقداردهی اولیه آیکون‌ها (مقدار واقعی بلافاصله در کلاس MainWindow تنظیم می‌شود)
        self.update_icons("dark")

        layout.addWidget(right_spacer)
        layout.addWidget(self.title_label, stretch=1)

        for btn in [self.btn_minimize, self.btn_maximize, self.btn_close]:
            if btn != self.btn_close:
                btn.setObjectName("windowControlBtn")
            btn.setFixedSize(46, 45)
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.ArrowCursor)
            layout.addWidget(btn)

        self.btn_close.clicked.connect(self.parent_window.close)
        self.btn_maximize.clicked.connect(self.toggle_maximize)
        self.btn_minimize.clicked.connect(self.parent_window.showMinimized)

    def update_icons(self, theme_mode: str):
        """دریافت آیکون‌های پویا (سفید/مشکی) از کارخانه تولید آیکون در ui.widgets"""
        resolved_mode = storage.resolve_theme(theme_mode)
        self.icon_close = get_theme_icon("Close.svg", resolved_mode)
        self.icon_maximize = get_theme_icon("Fullscreen.svg", resolved_mode)
        self.icon_restore = get_theme_icon("Exit-Fullscreen.svg", resolved_mode)
        self.icon_minimize = get_theme_icon("Minimize.svg", resolved_mode)

        self.btn_close.setIcon(self.icon_close)
        self.btn_minimize.setIcon(self.icon_minimize)

        if self.parent_window.isMaximized():
            self.btn_maximize.setIcon(self.icon_restore)
        else:
            self.btn_maximize.setIcon(self.icon_maximize)

    def toggle_maximize(self):
        if self.parent_window.isMaximized():
            self.parent_window.showNormal()
            self.btn_maximize.setIcon(self.icon_maximize)
        else:
            self.parent_window.showMaximized()
            self.btn_maximize.setIcon(self.icon_restore)

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton and sys.platform != "win32":
            self._start_pos = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event: QMouseEvent):
        if sys.platform != "win32" and hasattr(self, '_start_pos') and self._start_pos is not None:
            delta = event.globalPosition().toPoint() - self._start_pos
            self.parent_window.move(self.parent_window.pos() + delta)
            self._start_pos = event.globalPosition().toPoint()

    def mouseReleaseEvent(self, event: QMouseEvent):
        if sys.platform != "win32":
            self._start_pos = None

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self.toggle_maximize()


# ===================================================================
# پنجره اصلی برنامه
# ===================================================================
class MainWindow(QWidget):
    # ثابت‌های عرض پویا برای میزبان کشویی واحد سمت چپ (هم‌الگو با SettingsDrawer)
    ACTIVITY_BAR_WIDTH = 50
    DRAWER_MIN_WIDTH = 300
    DRAWER_MAX_WIDTH = 390
    DRAWER_WIDTH_RATIO = 0.21
    DRAWER_MAX_WINDOW_RATIO = 0.30
    DRAWER_CONTENT_MARGIN = 22

    def __init__(self, available_fonts: dict):
        super().__init__()
        self.available_fonts = available_fonts

        self.setWindowFlags(Qt.Window)

        self.setWindowTitle("پیشنهاددهنده پروژه برنامه‌نویسی")
        self.resize(980, 720)
        self.setLayoutDirection(Qt.RightToLeft)

        # متغیری برای ذخیره آخرین عرض سایدبار جهت بازیابیِ بی‌نقص
        self._last_sidebar_size = 250
        self._sidebar_user_collapsed = False
        self._syncing_splitter = False

        # وضعیت میزبان کشویی واحد سمت چپ (SettingsDrawer + PluginsPanel + ویجت‌های افزونه‌ها)
        self._active_drawer_key: Optional[str] = None
        self._drawer_is_open: bool = False
        self._drawer_is_closing: bool = False
        self._drawer_anim_group: Optional[QParallelAnimationGroup] = None
        self._drawer_anim_min: Optional[QPropertyAnimation] = None
        self._drawer_anim_max: Optional[QPropertyAnimation] = None

        # نگاشت صفحات و دکمه‌های داک افزونه‌های فعال دارای sidebar_panel
        self._plugin_drawer_pages: Dict[str, QWidget] = {}
        self._plugin_hosted_widgets: Dict[str, QWidget] = {}
        self._plugin_dock_buttons: Dict[str, QPushButton] = {}

        # ورکر صف‌بندی‌شده پس‌زمینه برای همگام‌سازی حافظه بلندمدت میان‌چتی
        self._memory_sync_worker: Optional[MemorySyncWorker] = None
        self._memory_manual_sync_pending: bool = False

        # وضعیت‌های کنترل فرآیند به‌روزرسانی آفلاین برنامه
        self._app_root: Path = get_app_root()
        self._is_updating: bool = False
        self._update_launching_exit: bool = False
        self._last_applied_effective_theme: Optional[str] = None

        # اکسپورتر مارک‌داون غنی‌شده (هم‌الگو با PdfExporter با پوشه خروجی مشترک)
        self.markdown_exporter = MarkdownExporter(self)

        # ساخت موتور مرکزی مدیریت افزونه‌های پایتونی با کال‌بک‌های امن PluginContext
        self.plugin_manager = PluginManager(
            get_theme_tokens_cb=self._get_plugin_theme_tokens,
            insert_chat_input_cb=self._insert_text_into_chat_input,
            notify_cb=self._on_plugin_notify,
            parent=self,
        )
        _set_global_plugin_manager(self.plugin_manager)
        if hasattr(api_client, "set_active_plugin_manager"):
            api_client.set_active_plugin_manager(self.plugin_manager)

        self._build_ui()
        self._init_memory_sync_worker()
        self._connect_signals()
        self._sync_skill_profile_state()
        self._sync_memory_state()

        # ===================================================================
        # راه‌اندازی پیام شناور و سیستم نوتیفیکیشن (پیش از لود افزونه‌ها جهت نمایش اعلان خطا)
        # ===================================================================
        self.toast = ToastNotification(self)
        self.notification_manager = NotificationManager(self)

        # اتصال رفرنس PluginManager به ChatPanel جهت عبور به لایه API و هوک‌های گفتگو
        if hasattr(self.chat_panel, "set_plugin_manager"):
            self.chat_panel.set_plugin_manager(self.plugin_manager)
        else:
            self.chat_panel.plugin_manager = self.plugin_manager

        self._update_global_font()

        # تایمر هوشمند: هر ۱ دقیقه چک می‌کند که آیا ساعت یا تم سیستم تغییر کرده است یا خیر
        self.theme_timer = QTimer(self)
        self.theme_timer.timeout.connect(self._check_dynamic_theme)
        self.theme_timer.start(60000)

        # ===================================================================
        # اتصال کلاس مدیریت میانبرها به برنامه
        # ===================================================================
        self.shortcut_manager = ShortcutManager(self)

        # میان‌بر سراسری باز کردن پنجره جستجوی پیشرفته گفتگوها (Ctrl+K)
        self.search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self.search_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self.search_shortcut.activated.connect(self._open_search_dialog)

        # بارگذاری افزونه‌های فعال در استارتاپ (همراه با Crash-Loop Guard) و ساخت دکمه‌های داک سبز
        self.plugin_manager.load_all_enabled_plugins()

        # اجرای غیرمسدودکننده Bootstrapping اولیه حافظه روی تاریخچه گفتگوهای قدیمی پس از لود کامل UI
        QTimer.singleShot(2500, self._maybe_bootstrap_memory)

        # بررسی و نمایش نتیجه به‌روزرسانی آفلاین پس از راه‌اندازی مجدد برنامه (Startup Hook)
        QTimer.singleShot(400, self._check_post_update_result)

    # ===================================================================
    # مدیریت ورکر حافظه بلندمدت میان‌چتی، پروفایل آزمون، تم پویا و رویدادهای پنجره
    # ===================================================================

    def _init_memory_sync_worker(self) -> None:
        """ایجاد و اتصال ورکر صف‌بندی‌شده پس‌زمینه برای همگام‌سازی حافظه بلندمدت میان‌چتی."""
        if self._memory_sync_worker is not None:
            try:
                if self._memory_sync_worker.isRunning():
                    return
            except RuntimeError:
                self._memory_sync_worker = None

        self._memory_sync_worker = MemorySyncWorker(parent=self)
        self._memory_sync_worker.sync_started.connect(self._on_memory_sync_started)
        self._memory_sync_worker.memory_updated.connect(self._on_memory_updated)
        self._memory_sync_worker.sync_finished.connect(self._on_memory_sync_finished)

    def _on_memory_sync_started(self) -> None:
        if hasattr(self, "settings_drawer") and hasattr(self.settings_drawer, "set_memory_syncing"):
            self.settings_drawer.set_memory_syncing(True)

    def _on_memory_updated(self, updated_summary: str) -> None:
        if hasattr(self, "settings_drawer") and hasattr(self.settings_drawer, "refresh_memory_display"):
            self.settings_drawer.refresh_memory_display(summary_text=updated_summary, force=False)

    def _on_memory_sync_finished(self, success: bool, summary_or_error: str, status_message: str) -> None:
        if hasattr(self, "settings_drawer") and hasattr(self.settings_drawer, "set_memory_syncing"):
            self.settings_drawer.set_memory_syncing(False)
            if success:
                self.settings_drawer.refresh_memory_display(force=False)

        if self._memory_manual_sync_pending:
            self._memory_manual_sync_pending = False
            if hasattr(self, "toast") and self.toast is not None:
                if success:
                    self.toast.show_message(f"✅ {status_message or 'حافظه میان‌چتی به‌روزرسانی شد.'}")
                else:
                    self.toast.show_message(f"⚠️ {status_message or 'خطا در همگام‌سازی حافظه میان‌چتی.'}")

    def _maybe_bootstrap_memory(self) -> None:
        """
        ساخت اولیه تاریخچه حافظه (Bootstrapping) بدون کندی استارتاپ:
        اگر حافظه فعال اما خالی باشد و گفتگوهای قدیمی همگام‌نشده وجود داشته باشند،
        به‌صورت خودکار در پس‌زمینه پردازش می‌شوند.
        """
        if self._is_updating:
            return
        try:
            if not (hasattr(storage, "get_memory_enabled") and storage.get_memory_enabled()):
                return
            if hasattr(storage, "get_user_memory") and storage.get_user_memory():
                return
            if hasattr(storage, "get_all_unsynced_chats") and not storage.get_all_unsynced_chats():
                return

            if self._memory_sync_worker is None:
                self._init_memory_sync_worker()
            if self._memory_sync_worker is not None:
                self._memory_sync_worker.enqueue_task(sync_all=True, force=False)
        except Exception:
            traceback.print_exc()

    def _on_memory_sync_requested(self, chat_id: str) -> None:
        """اتصال تریگرهای تعویض چت، گفتگوی جدید و حد نصاب ۶ پیام به صف ایمن ورکر حافظه."""
        if self._is_updating or not chat_id:
            return
        try:
            if hasattr(storage, "get_memory_enabled") and not storage.get_memory_enabled():
                return
            if self._memory_sync_worker is None:
                self._init_memory_sync_worker()
            if self._memory_sync_worker is not None:
                self._memory_sync_worker.enqueue_task(chat_id=chat_id, sync_all=False, force=False)
        except Exception:
            traceback.print_exc()

    def _on_memory_enabled_changed(self, enabled: bool) -> None:
        """هماهنگی سوییچ سراسری حافظه میان‌چتی در SettingsDrawer با دکمه اختصاصی درون ChatPanel."""
        is_enabled = bool(enabled)
        if hasattr(self, "chat_panel") and hasattr(self.chat_panel, "set_global_memory_available"):
            self.chat_panel.set_global_memory_available(is_enabled)

        if is_enabled:
            QTimer.singleShot(500, self._maybe_bootstrap_memory)

        if hasattr(self, "toast") and self.toast is not None:
            if is_enabled:
                self.toast.show_message("حافظه بلندمدت میان‌چتی در برنامه فعال شد")
            else:
                self.toast.show_message("حافظه بلندمدت میان‌چتی در کل برنامه غیرفعال شد")

    def _on_memory_manual_sync_requested(self) -> None:
        """همگام‌سازی دستی کل گفتگوهای همگام‌نشده از طریق پنل تنظیمات."""
        if self._is_updating:
            return
        try:
            self._memory_manual_sync_pending = True
            if self._memory_sync_worker is None:
                self._init_memory_sync_worker()
            if self._memory_sync_worker is not None:
                self._memory_sync_worker.enqueue_task(sync_all=True, force=True)
        except Exception:
            self._memory_manual_sync_pending = False
            traceback.print_exc()

    def _on_memory_manual_saved(self, _edited_text: str) -> None:
        if hasattr(self, "toast") and self.toast is not None:
            self.toast.show_message("✅ ویرایش دستی حافظه میان‌چتی ذخیره شد")

    def _on_memory_cleared(self) -> None:
        if hasattr(self, "toast") and self.toast is not None:
            self.toast.show_message("🗑️ حافظه میان‌چتی به‌طور کامل پاک‌سازی شد")

    def _sync_skill_profile_state(self) -> None:
        """همگام‌سازی وضعیت اولیه دکمه ارسال نتایج آزمون در ChatPanel با دیتابیس SQLite."""
        try:
            has_profile = storage.has_skill_profile() if hasattr(storage, "has_skill_profile") else bool(storage.get_skill_profile())
            enabled = (
                storage.get_use_skill_profile_in_chat(require_profile=True)
                if hasattr(storage, "get_use_skill_profile_in_chat")
                else has_profile
            )
            if hasattr(self, "chat_panel") and hasattr(self.chat_panel, "refresh_skill_profile_state"):
                self.chat_panel.refresh_skill_profile_state(has_profile, enabled)
        except Exception:
            traceback.print_exc()

    def _sync_memory_state(self) -> None:
        """همگام‌سازی وضعیت اولیه تنظیم سراسری حافظه میان‌چتی در ChatPanel و SettingsDrawer."""
        try:
            global_enabled = storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
            if hasattr(self, "chat_panel") and hasattr(self.chat_panel, "set_global_memory_available"):
                self.chat_panel.set_global_memory_available(global_enabled)
            if hasattr(self, "settings_drawer") and hasattr(self.settings_drawer, "refresh_memory_display"):
                self.settings_drawer.refresh_memory_display(force=False)
        except Exception:
            traceback.print_exc()

    def _check_dynamic_theme(self) -> None:
        """بررسی دوره‌ای تغییر تم در حالت‌های هوشمند (adaptive و system) و اعمال خودکار آن."""
        try:
            raw_mode, _ = storage.get_theme_settings()
            if raw_mode not in ("adaptive", "system"):
                return
            effective_theme, _ = storage.get_effective_theme_settings()
            if effective_theme != self._last_applied_effective_theme:
                self._update_global_font()
        except Exception:
            traceback.print_exc()

    def _on_settings_open_requested(self) -> None:
        """باز کردن پنل تنظیمات درون میزبان کشویی واحد با عرض لحظه‌ای پنجره."""
        self.open_left_drawer("settings", parent_width=self.width())

    def _preserve_sidebar_width(self) -> None:
        """محافظت از عرض سایدبار گفتگوهای قبلی در برابر فشرده شدن هنگام باز و بسته شدن کشوی سمت چپ."""
        if not hasattr(self, "splitter") or self._sidebar_user_collapsed:
            return
        try:
            sizes = self.splitter.sizes()
            total_w = sum(sizes)
            if total_w <= 0:
                return
            desired_sidebar = max(180, min(int(self._last_sidebar_size), 450, max(180, total_w - 300)))
            if total_w < 480:
                desired_sidebar = max(0, total_w // 3)
            remaining = max(0, total_w - desired_sidebar)
            self._syncing_splitter = True
            try:
                self.splitter.setSizes([desired_sidebar, remaining])
            finally:
                self._syncing_splitter = False
        except Exception:
            pass

    def _on_settings_width_changed(self, _width: int) -> None:
        """حفظ عرض سایدبار در هر فریم انیمیشن باز و بسته شدن کشوی سمت چپ."""
        self._preserve_sidebar_width()

    def _on_settings_drawer_toggled(self, _is_open: bool) -> None:
        """بازیابی دقیق توازن اسپلیتر بلافاصله پس از پایان انیمیشن باز یا بسته شدن کشو."""
        QTimer.singleShot(0, self._preserve_sidebar_width)

    def resizeEvent(self, event: QResizeEvent):
        """همگام‌سازی زنده عرض میزبان کشویی سمت چپ و حفظ عرض سایدبار هنگام تغییر ابعاد پنجره."""
        super().resizeEvent(event)
        if self.is_left_drawer_open():
            self._sync_left_drawer_width(self.width())
        self._preserve_sidebar_width()

    def changeEvent(self, event):
        """به‌روزرسانی آیکون تمام‌صفحه/بازیابی هدر سفارشی هنگام تغییر حالت پنجره."""
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "title_bar"):
            actual_theme, _ = storage.get_effective_theme_settings()
            self.title_bar.update_icons(actual_theme)
        super().changeEvent(event)

    def nativeEvent(self, eventType, message):
        """
        حفظ هویت پنجره بومی ویندوز (پشتیبانی کامل از Snap Assist، جابه‌جایی با هدر سفارشی
        و تغییر اندازه لبه‌ها با پشتیبانی از High DPI Scaling).
        """
        if sys.platform == "win32" and MSG is not None and eventType == b"windows_generic_MSG":
            try:
                msg = MSG.from_address(int(message))
                if msg.message == 0x0083:  # WM_NCCALCSIZE
                    if msg.wParam:
                        return True, 0
                elif msg.message == 0x0084:  # WM_NCHITTEST
                    local_pos = self.mapFromGlobal(QCursor.pos())
                    x, y = local_pos.x(), local_pos.y()
                    w, h = self.width(), self.height()
                    border = 8

                    if not self.isMaximized():
                        left = x < border
                        right = x >= w - border
                        top = y < border
                        bottom = y >= h - border

                        if top and left:
                            return True, 13  # HTTOPLEFT
                        if top and right:
                            return True, 14  # HTTOPRIGHT
                        if bottom and left:
                            return True, 16  # HTBOTTOMLEFT
                        if bottom and right:
                            return True, 17  # HTBOTTOMRIGHT
                        if left:
                            return True, 10  # HTLEFT
                        if right:
                            return True, 11  # HTRIGHT
                        if top:
                            return True, 12  # HTTOP
                        if bottom:
                            return True, 15  # HTBOTTOM

                    if hasattr(self, "title_bar") and self.title_bar.geometry().contains(local_pos):
                        tb_pos = self.title_bar.mapFromParent(local_pos)
                        child = self.title_bar.childAt(tb_pos)
                        if not isinstance(child, QPushButton):
                            return True, 2  # HTCAPTION
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    # ===================================================================
    # کال‌بک‌های امن PluginContext و مدیریت چرخه حیات افزونه‌ها
    # ===================================================================

    def _get_plugin_theme_tokens(self) -> Dict[str, Any]:
        """تولید توکن‌های رنگی تم فعال جهت هماهنگی بصری ویجت‌های افزونه‌های پایتونی."""
        actual_theme, accent_color = storage.get_effective_theme_settings()
        th = THEMES.get(actual_theme, THEMES["dark"])
        ac = ACCENTS.get(accent_color, ACCENTS["red"])
        return {
            "theme_mode": actual_theme,
            "bg": th["bg"],
            "panel": th["panel"],
            "border": th["border"],
            "text": th["text"],
            "muted": th["muted"],
            "hover": th["hover"],
            "accent": ac["base"],
            "accent_hover": ac["hover"],
            "accent_pressed": ac["pressed"],
            "panel_rgb": th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40"),
            "text_rgb": th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241"),
            "accent_rgb": ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59"),
        }

    def _insert_text_into_chat_input(self, text: str) -> None:
        """درج ایمن متن یا کد از طرف یک افزونه درون کادر ورودی گفتگوی فعال."""
        if not text or not hasattr(self, "chat_panel"):
            return
        try:
            if hasattr(self, "central_stack") and self.central_stack.currentWidget() != self.chat_wrapper:
                self._show_chat_view()
            desc_edit = getattr(self.chat_panel, "desc_text", None)
            if desc_edit is not None:
                cursor = desc_edit.textCursor()
                cursor.insertText(str(text))
                desc_edit.setTextCursor(cursor)
                desc_edit.setFocus()
                if hasattr(self.chat_panel, "_adjust_input_height"):
                    self.chat_panel._adjust_input_height()
        except Exception:
            traceback.print_exc()

    def _on_plugin_notify(self, plugin_id: str, message: str, level: str = "info") -> None:
        """نمایش اعلان غیرمسدودکننده (Toast) ارسالی از سوی افزونه‌ها یا پنل مدیریت افزونه‌ها."""
        if not message:
            return
        prefix_map = {
            "success": "✅ ",
            "warning": "⚠️ ",
            "error": "❌ ",
            "info": "ℹ️ ",
        }
        prefix = prefix_map.get(str(level or "info").lower(), "")
        if hasattr(self, "toast") and self.toast is not None:
            self.toast.show_message(f"{prefix}{message}")

    def _on_plugins_panel_status_message(self, message: str, level: str) -> None:
        """ارسال پیام‌های بازخورد پنل مدیریت افزونه‌ها به سیستم اعلان شناور."""
        self._on_plugin_notify("plugins_panel", message, level)

    def _on_plugin_error_occurred(self, plugin_id: str, error_summary: str) -> None:
        """
        واکنش فوری رابط کاربری هنگام خطا و قرنطینه یک افزونه:
        - بستن پنل کشویی آن افزونه در صورت باز بودن.
        - نمایش اعلان کوتاه خطا بدون مسدود کردن محیط گفتگو.
        """
        if self._active_drawer_key == f"plugin:{plugin_id}":
            self.close_left_drawer()

        rec = self.plugin_manager.get_plugin(plugin_id)
        plugin_name = rec.name if rec is not None else plugin_id
        if hasattr(self, "toast") and self.toast is not None:
            self.toast.show_message(
                f"⚠️ افزونه «{plugin_name}» دچار خطا شد و برای حفظ پایداری برنامه قرنطینه گردید."
            )

    def _create_plugin_drawer_page(self, record: PluginRecord) -> QWidget:
        """
        ساخت صفحه میزبان استاندارد و واکنش‌گرا برای ویجت `sidebar_panel` یک افزونه درون
        میزبان کشویی واحد سمت چپ (شامل هدر عنوان افزونه، دکمه بستن و اسکرول بدون اسکرول افقی).
        """
        page = QFrame()
        page.setObjectName("pluginHostPage")
        page.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        page.setMinimumWidth(0)
        page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(10, 14, 10, 14)
        page_layout.setSpacing(10)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        title_lbl = QLabel(record.name)
        title_lbl.setObjectName("activeChatLabel")
        title_lbl.setWordWrap(False)
        title_lbl.setMinimumWidth(0)
        title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        btn_close = QPushButton("✖")
        btn_close.setFixedSize(28, 28)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setObjectName("sortBtn")
        btn_close.setToolTip(f"بستن پنل {record.name}")
        btn_close.clicked.connect(self.close_left_drawer)

        header_row.addWidget(title_lbl, stretch=1)
        header_row.addWidget(btn_close)
        page_layout.addLayout(header_row)

        divider = QFrame()
        divider.setObjectName("divider")
        page_layout.addWidget(divider)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        body_container = QWidget()
        body_container.setMinimumWidth(0)
        body_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        body_container.setStyleSheet("background: transparent;")

        body_layout = QVBoxLayout(body_container)
        body_layout.setContentsMargins(4, 2, 2, 6)
        body_layout.setSpacing(8)

        if record.widget is not None:
            record.widget.setParent(body_container)
            record.widget.setMinimumWidth(0)
            record.widget.show()
            body_layout.addWidget(record.widget)

        scroll.setWidget(body_container)
        page_layout.addWidget(scroll, stretch=1)
        return page

    def _on_plugins_changed(self) -> None:
        """
        بازسازی ایمن داک آیکون‌های افزونه‌های فعال (ناحیه سبز بالای چرخ‌دنده) و همگام‌سازی صفحات
        `QStackedWidget` میزبان کشویی بدون تخریب وضعیت افزونه‌های سالمی که هم‌اکنون در حال اجرا هستند.
        """
        sidebar_records = self.plugin_manager.get_sidebar_plugins()
        active_map: Dict[str, PluginRecord] = {rec.plugin_id: rec for rec in sidebar_records}

        # ۱. اگر کشوی فعلی متعلق به افزونه‌ای است که غیرفعال، حذف یا قرنطینه شده، کشو را ببند
        if self._active_drawer_key and self._active_drawer_key.startswith("plugin:"):
            open_pid = self._active_drawer_key.split(":", 1)[1]
            if open_pid not in active_map:
                self.close_left_drawer()

        # ۲. حذف صفحات افزونه‌هایی که دیگر فعال نیستند یا ویجتشان بازسازی شده است
        for pid in list(self._plugin_drawer_pages.keys()):
            rec = active_map.get(pid)
            hosted_w = self._plugin_hosted_widgets.get(pid)
            if rec is None or rec.widget is not hosted_w:
                old_page = self._plugin_drawer_pages.pop(pid, None)
                self._plugin_hosted_widgets.pop(pid, None)
                if old_page is not None:
                    self.left_drawer_stack.removeWidget(old_page)
                    old_page.deleteLater()

        # ۳. ایجاد صفحه میزبان برای افزونه‌های sidebar_panel تازه‌فعال‌شده
        for rec in sidebar_records:
            pid = rec.plugin_id
            if pid not in self._plugin_drawer_pages and rec.widget is not None:
                page = self._create_plugin_drawer_page(rec)
                self.left_drawer_stack.addWidget(page)
                self._plugin_drawer_pages[pid] = page
                self._plugin_hosted_widgets[pid] = rec.widget

        # ۴. بازسازی دکمه‌های داک آیکون سبز در نوار عمودی سمت چپ (بالای چرخ‌دنده تنظیمات)
        for btn in self._plugin_dock_buttons.values():
            self.plugin_dock_layout.removeWidget(btn)
            btn.deleteLater()
        self._plugin_dock_buttons.clear()

        _, accent_key = storage.get_effective_theme_settings()
        ac = ACCENTS.get(accent_key, ACCENTS["red"])

        for rec in sidebar_records:
            pid = rec.plugin_id
            btn = QPushButton()
            btn.setObjectName("pluginDockBtn")
            btn.setProperty("active", "false")
            btn.setFixedSize(self.ACTIVITY_BAR_WIDTH, 44)
            btn.setIconSize(QSize(22, 22))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"{rec.name} (v{rec.manifest.version})")
            btn.setIcon(load_plugin_record_icon(rec, ac["base"], size=24))
            btn.clicked.connect(lambda checked=False, p=pid: self.toggle_left_drawer(f"plugin:{p}"))

            self.plugin_dock_layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)
            self._plugin_dock_buttons[pid] = btn

        self._update_activity_bar_active_states()

    # ===================================================================
    # مدیریت میزبان کشویی واحد سمت چپ (Unified Left Drawer Host) و عرض پویا
    # ===================================================================

    def _compute_left_drawer_target_width(self, parent_width: Optional[int] = None) -> int:
        """
        محاسبه عرض هدف پویا برای میزبان کشویی سمت چپ (تنظیمات، مدیریت افزونه‌ها و ویجت افزونه‌ها)
        بر اساس همان فرمول پویای بدون اسکرول افقی:
        - نسبت پویا به پنجره اصلی: 21% عرض لحظه‌ای
        - کف ایمن مبتنی بر محتوا: حداقل 300 پیکسل
        - سقف محافظتی: min(int(parent_width * 0.30), 390)
        """
        safe_parent_w = int(parent_width) if (parent_width and parent_width > 0) else max(980, self.width())

        content_hint_w = 0
        if hasattr(self, "left_drawer_stack") and self.left_drawer_stack is not None:
            curr_page = self.left_drawer_stack.currentWidget()
            if curr_page is self.settings_drawer and hasattr(self.settings_drawer, "content_widget"):
                content_hint_w = self.settings_drawer.content_widget.minimumSizeHint().width()
            elif curr_page is self.plugins_panel and hasattr(self.plugins_panel, "content_widget"):
                content_hint_w = self.plugins_panel.content_widget.minimumSizeHint().width()
            elif curr_page is self.update_panel and hasattr(self.update_panel, "content_widget"):
                content_hint_w = self.update_panel.content_widget.minimumSizeHint().width()
            elif curr_page is not None:
                content_hint_w = curr_page.minimumSizeHint().width()

        content_min_width = max(
            self.DRAWER_MIN_WIDTH,
            min(content_hint_w + self.DRAWER_CONTENT_MARGIN, self.DRAWER_MAX_WIDTH),
        )
        max_allowed_width = min(int(safe_parent_w * self.DRAWER_MAX_WINDOW_RATIO), self.DRAWER_MAX_WIDTH)
        max_allowed_width = max(self.DRAWER_MIN_WIDTH, max_allowed_width)

        preferred_width = int(safe_parent_w * self.DRAWER_WIDTH_RATIO)
        target_width = min(max(content_min_width, preferred_width), max_allowed_width)
        return max(self.DRAWER_MIN_WIDTH, int(target_width))

    def is_left_drawer_open(self, panel_key: Optional[str] = None) -> bool:
        """بررسی باز بودن میزبان کشویی سمت چپ (به‌طور کلی یا برای یک کلید پنل مشخص)."""
        if not (self._drawer_is_open and not self._drawer_is_closing):
            return False
        if panel_key is not None:
            return self._active_drawer_key == panel_key
        return True

    def _stop_left_drawer_animation(self) -> None:
        if self._drawer_anim_group is not None:
            try:
                if self._drawer_anim_group.state() == QParallelAnimationGroup.State.Running:
                    self._drawer_anim_group.stop()
            except RuntimeError:
                pass
            self._drawer_anim_group = None

    def _run_left_drawer_animation(self, start_w: int, target_w: int, on_finished=None) -> None:
        self._stop_left_drawer_animation()

        self._drawer_anim_min = QPropertyAnimation(self.left_drawer_host, b"minimumWidth", self)
        self._drawer_anim_max = QPropertyAnimation(self.left_drawer_host, b"maximumWidth", self)

        for anim in (self._drawer_anim_min, self._drawer_anim_max):
            anim.setDuration(240)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(int(start_w))
            anim.setEndValue(int(target_w))

        self._drawer_anim_max.valueChanged.connect(lambda val: self._on_settings_width_changed(int(val)))

        self._drawer_anim_group = QParallelAnimationGroup(self)
        self._drawer_anim_group.addAnimation(self._drawer_anim_min)
        self._drawer_anim_group.addAnimation(self._drawer_anim_max)
        if on_finished is not None:
            self._drawer_anim_group.finished.connect(on_finished)
        self._drawer_anim_group.start()

    def _resolve_drawer_page(self, panel_key: str) -> Optional[QWidget]:
        """تبدیل کلید پنل (`settings`، `plugins`، `update` یا `plugin:<id>`) به ویجت صفحه متناظر در QStackedWidget."""
        if panel_key == "settings":
            return self.settings_drawer
        if panel_key == "plugins":
            return self.plugins_panel
        if panel_key == "update":
            return self.update_panel
        if panel_key.startswith("plugin:"):
            pid = panel_key.split(":", 1)[1]
            return self._plugin_drawer_pages.get(pid)
        return None

    def _update_activity_bar_active_states(self) -> None:
        """به‌روزرسانی نشانگر خطی (Active Indicator) روی دکمه‌های نوار عمودی سمت چپ."""
        is_open = self.is_left_drawer_open()
        active_key = self._active_drawer_key if is_open else None

        def _set_btn_active(btn: QPushButton, active: bool):
            btn.setProperty("active", "true" if active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if hasattr(self, "btn_settings_toggle"):
            _set_btn_active(self.btn_settings_toggle, active_key == "settings")
        if hasattr(self, "btn_plugins_manager"):
            _set_btn_active(self.btn_plugins_manager, active_key == "plugins")
        if hasattr(self, "update_nav_btn"):
            _set_btn_active(self.update_nav_btn, active_key == "update")
        for pid, btn in self._plugin_dock_buttons.items():
            _set_btn_active(btn, active_key == f"plugin:{pid}")

    def open_left_drawer(self, panel_key: str, parent_width: Optional[int] = None) -> None:
        """باز کردن میزبان کشویی سمت چپ روی پنل مشخص‌شده یا تعویض فوری صفحه در صورت باز بودن."""
        if self._is_updating and panel_key != "update":
            return

        target_page = self._resolve_drawer_page(panel_key)
        if target_page is None:
            return

        # به‌روزرسانی محتوای تازه هر پنل پیش از نمایش
        if panel_key == "settings":
            self.settings_drawer.refresh_memory_display(force=False)
            if hasattr(self.settings_drawer, "refresh_export_path"):
                self.settings_drawer.refresh_export_path()
        elif panel_key == "plugins":
            self.plugins_panel.refresh_plugins()
        elif panel_key == "update":
            self.update_panel.refresh_current_version_info()

        was_open = self.is_left_drawer_open()
        self._active_drawer_key = panel_key
        self._drawer_is_closing = False
        self._drawer_is_open = True

        self.left_drawer_stack.setCurrentWidget(target_page)
        self.left_drawer_host.show()
        self._update_activity_bar_active_states()

        target_w = self._compute_left_drawer_target_width(parent_width or self.width())
        if was_open and self.left_drawer_host.width() >= self.DRAWER_MIN_WIDTH:
            # کشو از قبل باز است؛ صرفاً عرض پویا را با صفحه جدید هماهنگ کن
            self._sync_left_drawer_width(parent_width or self.width())
            return

        start_w = max(0, self.left_drawer_host.width())

        def _on_open_done():
            self._on_settings_drawer_toggled(True)

        self._run_left_drawer_animation(start_w, target_w, on_finished=_on_open_done)

    def close_left_drawer(self) -> None:
        """بستن نرم میزبان کشویی سمت چپ و آزادسازی کامل عرض برای ناحیه گفتگو."""
        if self._is_updating:
            return
        if not self._drawer_is_open and not self._drawer_is_closing and self.left_drawer_host.width() == 0:
            return

        self._drawer_is_closing = True
        self._drawer_is_open = False
        self._active_drawer_key = None
        self._update_activity_bar_active_states()

        start_w = max(0, self.left_drawer_host.width())

        def _on_close_done():
            self._drawer_is_closing = False
            self.left_drawer_host.setMinimumWidth(0)
            self.left_drawer_host.setMaximumWidth(0)
            self.left_drawer_host.hide()
            self._on_settings_drawer_toggled(False)

        self._run_left_drawer_animation(start_w, 0, on_finished=_on_close_done)

    def toggle_left_drawer(self, panel_key: str) -> None:
        """
        متد مرکزی کنترل میزبان کشویی سمت چپ:
        - کلیک روی آیکون فعال، کشو را می‌بندد.
        - کلیک روی آیکون دیگر، صفحه فعال `QStackedWidget` را تعویض می‌کند (یا کشو را روی آن باز می‌کند).
        """
        if self._is_updating:
            return
        if self.is_left_drawer_open(panel_key):
            self.close_left_drawer()
        else:
            self.open_left_drawer(panel_key, parent_width=self.width())

    def _sync_left_drawer_width(self, parent_width: int) -> None:
        """همگام‌سازی فوری و زنده عرض میزبان کشویی هنگام تغییر اندازه پنجره بدون تکرار انیمیشن."""
        if not self.is_left_drawer_open():
            return
        self._stop_left_drawer_animation()
        target_w = self._compute_left_drawer_target_width(parent_width)
        self.left_drawer_host.setMinimumWidth(target_w)
        self.left_drawer_host.setMaximumWidth(target_w)
        self._preserve_sidebar_width()

    # ===================================================================
    # هماهنگی توالی ایمن به‌روزرسانی آفلاین برنامه و گزارش نتیجه پس از ری‌استارت
    # ===================================================================

    def _set_update_ui_lock(self, locked: bool) -> None:
        """قفل یا آزادسازی موقت دکمه‌های ناوبری و ناحیه گفتگو هنگام آماده‌سازی به‌روزرسانی."""
        enabled = not bool(locked)
        for widget_attr in (
            "btn_assessment",
            "btn_plugins_manager",
            "update_nav_btn",
            "btn_settings_toggle",
            "sidebar",
            "chat_panel",
            "assessment_panel",
        ):
            w = getattr(self, widget_attr, None)
            if w is not None:
                w.setEnabled(enabled)

        for dock_btn in self._plugin_dock_buttons.values():
            dock_btn.setEnabled(enabled)

        if hasattr(self, "title_bar") and hasattr(self.title_bar, "btn_close"):
            self.title_bar.btn_close.setEnabled(enabled)

    def _stop_all_background_workers_for_update(self) -> None:
        """
        توقف کنترل‌شده و ایمن تمام تایمرها و تردهای پس‌زمینه فعال (چت، آزمون و همگام‌سازی حافظه)
        پیش از فلاش دیتابیس SQLite و پشتیبان‌گیری.
        """
        if hasattr(self, "theme_timer") and self.theme_timer.isActive():
            self.theme_timer.stop()

        workers_to_wait = []

        if hasattr(self, "chat_panel"):
            for job in list(getattr(self.chat_panel, "_bg_jobs", [])):
                if job is not None:
                    if hasattr(job, "cancel"):
                        job.cancel()
                    workers_to_wait.append(job)

            for orphan in list(getattr(self.chat_panel, "_orphaned_threads", [])):
                if orphan is not None:
                    if hasattr(orphan, "cancel"):
                        orphan.cancel()
                    workers_to_wait.append(orphan)

            for st in list(getattr(self.chat_panel, "_chat_states", {}).values()):
                if isinstance(st, dict):
                    st["is_processing"] = False
                    w = st.get("worker")
                    if w is not None:
                        if hasattr(w, "cancel"):
                            w.cancel()
                        workers_to_wait.append(w)

        if hasattr(self, "assessment_panel"):
            active_w = getattr(self.assessment_panel, "_active_worker", None)
            if active_w is not None:
                if hasattr(active_w, "cancel"):
                    active_w.cancel()
                workers_to_wait.append(active_w)

        if self._memory_sync_worker is not None:
            self._memory_sync_worker.cancel()
            workers_to_wait.append(self._memory_sync_worker)

        seen_ids = set()
        for w in workers_to_wait:
            wid = id(w)
            if wid in seen_ids:
                continue
            seen_ids.add(wid)
            try:
                if hasattr(w, "isRunning") and w.isRunning():
                    w.wait(1200)
            except RuntimeError:
                pass

    def _on_update_apply_requested(self, zip_path: str, create_backup: bool) -> None:
        """
        توالی ایمن و ۸ مرحله‌ای نصب بسته به‌روزرسانی آفلاین:
        ۱. نمایش حالت انتظار روی UpdatePanel و قفل کنترل‌های ناوبری و گفتگو.
        ۲. اعتبارسنجی مجدد فایل `.zip` با `inspect_update_zip`.
        ۳. توقف امن تردهای پس‌زمینه فعال و تخلیه تمیز افزونه‌ها (`unload_all_plugins`).
        ۴. اجرای `storage.prepare_for_update()` جهت WAL checkpoint و بستن کامل قفل SQLite.
        ۵. در صورت فعال بودن `create_backup`، ساخت بکاپ تاریخ‌دار از داده‌های کاربر (`40%`).
        ۶. استخراج و پاک‌سازی حفاظتی در پوشه Staging (`70%`).
        ۷. پرتاب اسکریپت کمکی جداشده (`95%`) و خروج فوری با `QApplication.instance().quit()`.
        ۸. در صورت بروز هر خطا پیش از خروج، بازیابی اتصال دیتابیس، افزونه‌ها و آزادسازی UI.
        """
        if self._is_updating:
            return

        app = QApplication.instance()
        prev_version = get_current_app_version()
        staging_dir: Optional[Path] = None
        plugins_unloaded = False
        db_prepared = False

        self._is_updating = True
        self._set_update_ui_lock(True)
        self.update_panel.clear_error()
        self.update_panel.set_busy(True, "در حال اعتبارسنجی بسته به‌روزرسانی...", 15)
        if app is not None:
            app.processEvents()

        try:
            # ۲. بازرسی مجدد بسته جهت اطمینان از دست‌نخوردگی فایل پیش از خروج
            info = inspect_update_zip(zip_path, prev_version)

            # ۳. توقف امن تردهای پس‌زمینه و تخلیه تمیز افزونه‌ها
            self.update_panel.set_busy(True, "در حال توقف سرویس‌های پس‌زمینه و تخلیه افزونه‌ها...", 25)
            if app is not None:
                app.processEvents()

            self._stop_all_background_workers_for_update()

            if hasattr(self, "plugin_manager") and self.plugin_manager is not None:
                self.plugin_manager.unload_all_plugins()
                plugins_unloaded = True

            # ۴. فلاش کامل SQLite و آزادسازی قطعی قفل فایل دیتابیس
            self.update_panel.set_busy(True, "در حال ذخیره‌سازی و بستن ایمن پایگاه داده...", 32)
            if app is not None:
                app.processEvents()

            if hasattr(storage, "prepare_for_update"):
                storage.prepare_for_update()
                db_prepared = True

            # ۵. پشتیبان‌گیری خودکار از داده‌های کاربر (در صورت انتخاب کاربر)
            if create_backup:
                self.update_panel.set_busy(True, "در حال پشتیبان‌گیری از تاریخچه، تنظیمات و افزونه‌ها...", 40)
                if app is not None:
                    app.processEvents()
                create_user_data_backup(self._app_root, previous_version=prev_version)

            # ۶. استخراج بسته و پاک‌سازی حفاظتی در فضای موقت (Staging)
            self.update_panel.set_busy(True, "در حال استخراج امن فایل‌های نسخه جدید...", 70)
            if app is not None:
                app.processEvents()
            staging_dir = stage_update_package(zip_path, info)

            # ۷. پرتاب اسکریپت کمکی جداشده و خروج ایمن برنامه برای جایگزینی و راه‌اندازی مجدد
            self.update_panel.set_busy(True, "در حال اجرای نصب‌کننده و راه‌اندازی مجدد برنامه...", 95)
            if app is not None:
                app.processEvents()

            launch_detached_updater(
                app_root=self._app_root,
                staging_dir=staging_dir,
                target_version=info.version,
                prev_version=prev_version,
            )

            self._update_launching_exit = True
            self.update_panel.set_busy(True, "در حال بستن برنامه برای اعمال به‌روزرسانی...", 100)
            if app is not None:
                app.processEvents()
                app.quit()
            else:
                self.close()

        except Exception as exc:
            traceback.print_exc()

            # پاک‌سازی پوشه Staging ناقص احتمالی
            if staging_dir is not None and staging_dir.exists():
                import shutil
                shutil.rmtree(staging_dir, ignore_errors=True)

            # ۸. بازیابی کامل برنامه در صورت بروز خطا پیش از خروج
            try:
                if db_prepared:
                    storage.init_db()
                if plugins_unloaded and hasattr(self, "plugin_manager") and self.plugin_manager is not None:
                    self.plugin_manager.load_all_enabled_plugins()
                if hasattr(self, "theme_timer") and not self.theme_timer.isActive():
                    self.theme_timer.start(60000)
                self._init_memory_sync_worker()
            except Exception:
                traceback.print_exc()

            self._is_updating = False
            self._update_launching_exit = False
            self._set_update_ui_lock(False)
            self.update_panel.set_busy(False)
            self.update_panel.show_error(str(exc))

            QMessageBox.critical(
                self,
                "خطا در آماده‌سازی به‌روزرسانی",
                f"فرآیند به‌روزرسانی پیش از تغییر فایل‌ها متوقف شد و تمام داده‌های شما سالم هستند:\n\n{exc}",
            )

    def _check_post_update_result(self) -> None:
        """
        بررسی و مصرف فایل `update_result.json` در استارتاپ برنامه جدید:
        - در صورت `"status": "success"` نمایش اعلان موفقیت ارتقا از نسخه قبلی به نسخه جدید.
        - در صورت `"status": "rolled_back"` نمایش هشدار کامل علت خطا و تایید بازگشت امن به نسخه قبلی.
        """
        try:
            result = consume_update_result(self._app_root)
            if not result or not isinstance(result, dict):
                return

            status = str(result.get("status", "") or "").strip().lower()
            from_ver = str(result.get("from_version", "") or "").strip() or "قبلی"
            to_ver = str(result.get("to_version", "") or "").strip() or get_current_app_version()
            err_detail = str(result.get("error", "") or "").strip()

            if hasattr(self, "update_panel") and self.update_panel is not None:
                self.update_panel.refresh_current_version_info()

            if status == "success":
                msg = f"✅ برنامه با موفقیت از نسخه {from_ver} به نسخه {to_ver} به‌روزرسانی شد."
                if hasattr(self, "toast") and self.toast is not None:
                    self.toast.show_message(msg)
            elif status == "rolled_back":
                warn_msg = (
                    f"به‌روزرسانی از نسخه {from_ver} به نسخه {to_ver} با خطا مواجه شد و برنامه به‌صورت خودکار "
                    "و ایمن به نسخه قبلی بازگردانده شد (تاریخچه و تنظیمات شما دست‌نخورده باقی مانده‌اند)."
                )
                if err_detail:
                    warn_msg += f"\n\nعلت خطا:\n{err_detail}"
                if hasattr(self, "toast") and self.toast is not None:
                    self.toast.show_message("⚠️ به‌روزرسانی ناموفق بود؛ نسخه قبلی به‌صورت امن بازیابی شد.")
                QMessageBox.warning(self, "بازگشت خودکار به نسخه قبلی (Rollback)", warn_msg)
        except Exception:
            traceback.print_exc()

    def _build_activity_bar(self) -> QFrame:
        """
        ساخت نوار عمودی سمت چپ (Activity Bar) مطابق چیدمان تصویری CCR:
        - بالا: دکمه آزمون تعیین سطح (کلاه فارغ‌التحصیلی)
        - دقیقاً زیر آن: دکمه مدیریت افزونه‌ها (آیکون پازل/ماژول)
        - دقیقاً زیر مدیریت افزونه‌ها: دکمه به‌روزرسانی برنامه (آیکون فلش چرخشی)
        - میانه: QSpacerItem جهت جدا نگه داشتن بخش بالا و پایین
        - پایین-بالا (دایره‌های سبز): داک اسکرول‌پذیر بدون اسکرول‌بار برای آیکون افزونه‌های فعال
        - پایین‌ترین نقطه: دکمه تنظیمات (چرخ‌دنده)
        """
        bar = QFrame()
        bar.setObjectName("activityBar")
        bar.setFixedWidth(self.ACTIVITY_BAR_WIDTH)
        bar.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        bar.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        layout = QVBoxLayout(bar)
        layout.setContentsMargins(0, 12, 0, 16)
        layout.setSpacing(6)

        # ۱. دکمه آزمون تعیین سطح (کلاه فارغ‌التحصیلی)
        self.btn_assessment = QPushButton()
        self.btn_assessment.setObjectName("assessmentToggleBtn")
        self.btn_assessment.setProperty("active", "false")
        self.btn_assessment.setFixedSize(self.ACTIVITY_BAR_WIDTH, 46)
        self.btn_assessment.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_assessment.setIconSize(QSize(24, 24))
        self.btn_assessment.setToolTip("آزمون هوشمند تعیین سطح و کارنامه مهارتی")
        self.btn_assessment.clicked.connect(self._toggle_assessment_view)
        layout.addWidget(self.btn_assessment, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        # ۲. دکمه مدیریت افزونه‌ها دقیقاً زیر آیکون کلاه فارغ‌التحصیلی (جایگاه دایره آبی)
        self.btn_plugins_manager = QPushButton()
        self.btn_plugins_manager.setObjectName("pluginsManagerBtn")
        self.btn_plugins_manager.setProperty("active", "false")
        self.btn_plugins_manager.setFixedSize(self.ACTIVITY_BAR_WIDTH, 46)
        self.btn_plugins_manager.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plugins_manager.setIconSize(QSize(22, 22))
        self.btn_plugins_manager.setToolTip("مدیریت و نصب افزونه‌های پایتونی (.zip)")
        self.btn_plugins_manager.clicked.connect(lambda: self.toggle_left_drawer("plugins"))
        layout.addWidget(self.btn_plugins_manager, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        # ۳. دکمه به‌روزرسانی آفلاین برنامه دقیقاً زیر آیکون مدیریت افزونه‌ها و بالای QSpacerItem میانی
        self.update_nav_btn = QPushButton()
        self.update_nav_btn.setObjectName("updateNavBtn")
        self.update_nav_btn.setProperty("active", "false")
        self.update_nav_btn.setFixedSize(self.ACTIVITY_BAR_WIDTH, 46)
        self.update_nav_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_nav_btn.setIconSize(QSize(22, 22))
        self.update_nav_btn.setToolTip("به‌روزرسانی برنامه با فایل فشرده (.zip)")
        self.update_nav_btn.clicked.connect(lambda: self.toggle_left_drawer("update"))
        layout.addWidget(self.update_nav_btn, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        # ۴. ناحیه داک آیکون افزونه‌های فعال دقیقاً بالای چرخ‌دنده تنظیمات (جایگاه دایره‌های سبز)
        # حاوی QSpacerItem میانی در بالای داک تا در حالت ۱ تا ۳ افزونه آیکون‌ها پایین و بالای چرخ‌دنده بنشینند
        # و در حالت ۴+ افزونه به‌صورت روان با چرخ ماوس اسکرول شوند
        self.plugin_dock_scroll = _PluginDockScrollArea(bar)
        self.plugin_dock_scroll.setFixedWidth(self.ACTIVITY_BAR_WIDTH)
        self.plugin_dock_scroll.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

        self.plugin_dock_container = QWidget()
        self.plugin_dock_container.setObjectName("pluginDockContainer")
        self.plugin_dock_container.setStyleSheet("background: transparent;")
        self.plugin_dock_layout = QVBoxLayout(self.plugin_dock_container)
        self.plugin_dock_layout.setContentsMargins(0, 8, 0, 6)
        self.plugin_dock_layout.setSpacing(6)

        # حفظ QSpacerItem میانی جهت جدا نگه داشتن بخش بالا (آزمون و مدیریت افزونه) از بخش پایین (داک و تنظیمات)
        self.activity_bar_spacer = QSpacerItem(
            0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding
        )
        self.plugin_dock_layout.addItem(self.activity_bar_spacer)

        self.plugin_dock_scroll.setWidget(self.plugin_dock_container)
        layout.addWidget(self.plugin_dock_scroll, stretch=1)

        # ۵. دکمه چرخ‌دنده تنظیمات در پایین‌ترین نقطه نوار عمودی سمت چپ
        self.btn_settings_toggle = QPushButton()
        self.btn_settings_toggle.setObjectName("settingsToggleBtn")
        self.btn_settings_toggle.setProperty("active", "false")
        self.btn_settings_toggle.setFixedSize(self.ACTIVITY_BAR_WIDTH, 48)
        self.btn_settings_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings_toggle.setIconSize(QSize(24, 24))
        self.btn_settings_toggle.setToolTip("تنظیمات برنامه (Ctrl+Alt+S)")
        self.btn_settings_toggle.clicked.connect(lambda: self.toggle_left_drawer("settings"))
        layout.addWidget(self.btn_settings_toggle, alignment=Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)

        return bar

    def _build_left_drawer_host(self) -> QFrame:
        """
        ساخت میزبان کشویی واحد سمت چپ (`QStackedWidget`) برای تجمیع `settings_panel`،
        `plugins_panel` و ویجت‌های `sidebar_panel` افزونه‌های فعال با عرض پویا.
        """
        host = QFrame()
        host.setObjectName("leftDrawerHost")
        host.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        host.setMinimumWidth(0)
        host.setMaximumWidth(0)
        host.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        host.hide()

        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(0)

        self.left_drawer_stack = QStackedWidget()
        self.left_drawer_stack.setObjectName("leftDrawerStack")
        self.left_drawer_stack.setMinimumWidth(0)
        self.left_drawer_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # صفحه ۰: پنل تنظیمات (SettingsDrawer در حالت تعبیه‌شده درون میزبان کشویی واحد)
        self.settings_drawer = SettingsDrawer(self.available_fonts)
        self.settings_panel = self.settings_drawer  # نام معادل جهت سازگاری کامل با مستندات فنی و ShortcutManager
        self.settings_drawer.collapsed_widget.hide()
        self.settings_drawer.expanded_widget.show()
        self.settings_drawer.setMinimumWidth(0)
        self.settings_drawer.setMaximumWidth(16777215)
        self.settings_drawer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # اتصال دکمه بستن و متدهای کنترلی SettingsDrawer به میزبان کشویی واحد (حفظ سازگاری ۱۰۰٪ با ShortcutManager)
        try:
            self.settings_drawer.btn_close.clicked.disconnect()
        except Exception:
            pass
        self.settings_drawer.btn_close.clicked.connect(self.close_left_drawer)
        self.settings_drawer.toggle_drawer = lambda *args, **kwargs: self.toggle_left_drawer("settings")
        self.settings_drawer.open_panel = lambda *args, **kwargs: self.open_left_drawer("settings", parent_width=self.width())
        self.settings_drawer.close_panel = lambda *args, **kwargs: self.close_left_drawer()
        self.settings_drawer.is_expanded = lambda: self.is_left_drawer_open("settings")
        self.settings_drawer.sync_width = lambda pw: self._sync_left_drawer_width(pw)

        # صفحه ۱: پنل مدیریت افزونه‌های پایتونی
        self.plugins_panel = PluginsPanel(self.plugin_manager)
        self.plugins_panel.close_requested.connect(self.close_left_drawer)
        self.plugins_panel.open_plugin_panel_requested.connect(
            lambda pid: self.open_left_drawer(f"plugin:{pid}", parent_width=self.width())
        )
        self.plugins_panel.status_message.connect(self._on_plugins_panel_status_message)

        # صفحه ۲: پنل به‌روزرسانی آفلاین برنامه
        self.update_panel = UpdatePanel(
            app_root=self._app_root,
            current_version=get_current_app_version(),
        )
        self.update_panel.close_requested.connect(self.close_left_drawer)
        self.update_panel.update_apply_requested.connect(self._on_update_apply_requested)

        self.left_drawer_stack.addWidget(self.settings_drawer)  # Index 0
        self.left_drawer_stack.addWidget(self.plugins_panel)    # Index 1
        self.left_drawer_stack.addWidget(self.update_panel)     # Index 2

        host_layout.addWidget(self.left_drawer_stack)
        return host

    def _build_ui(self):
        self.main_container = QFrame(self)
        self.main_container.setObjectName("mainContainer")
        self.main_container.setAttribute(Qt.WA_StyledBackground, True)

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.addWidget(self.main_container)

        container_layout = QVBoxLayout(self.main_container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self)
        container_layout.addWidget(self.title_bar)

        body_widget = QWidget()
        body_layout = QHBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        # ======================================================================
        # دکمه بازگشت هوشمند (فقط وقتی سایدبار بسته است نمایش داده می‌شود)
        # ======================================================================
        self.sidebar_toggle_btn = QPushButton()
        self.sidebar_toggle_btn.setObjectName("sidebarToggleBtn")
        self.sidebar_toggle_btn.setFixedWidth(6)
        self.sidebar_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.sidebar_toggle_btn.hide()
        self.sidebar_toggle_btn.clicked.connect(self._restore_sidebar)

        content_layout.addWidget(self.sidebar_toggle_btn)

        # تنظیمات سایدبار
        self.sidebar = SidebarWidget()
        self.sidebar_panel = self.sidebar  # نام معادل جهت سازگاری کامل با مستندات فنی
        sidebar_wrapper = QWidget()
        sidebar_wrapper.setMinimumWidth(0)

        sidebar_layout = QVBoxLayout(sidebar_wrapper)
        sidebar_layout.setContentsMargins(0, 10, 20, 15)
        sidebar_layout.addWidget(self.sidebar)

        # تنظیمات پنل چت
        self.chat_panel = ChatWidget()
        self.chat_wrapper = QWidget()
        self.chat_wrapper.setMinimumWidth(0)
        self.chat_wrapper.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        chat_layout = QVBoxLayout(self.chat_wrapper)
        chat_layout.setContentsMargins(20, 10, 20, 15)
        chat_layout.addWidget(self.chat_panel)

        # تنظیمات پنل آزمون هوشمند تعیین سطح و کارنامه مهارتی
        self.assessment_panel = AssessmentPanel()
        self.assessment_panel.setMinimumWidth(0)
        self.assessment_panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)

        # قرار دادن ChatPanel و AssessmentPanel داخل QStackedWidget مرکزی
        # تنظیم سیاست افقی Ignored و حداقل عرض کنترل‌شده مانع از فشار آوردن QStackedWidget به سایدبار هنگام باز شدن کشو می‌شود
        self.central_stack = QStackedWidget()
        self.central_stack.setObjectName("centralWorkspaceStack")
        self.central_stack.setMinimumWidth(300)
        self.central_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.central_stack.addWidget(self.chat_wrapper)      # Index 0: نمای گفتگو
        self.central_stack.addWidget(self.assessment_panel)  # Index 1: نمای تمام‌عرض آزمون تعیین سطح

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setObjectName("mainSplitter")
        self.splitter.setHandleWidth(6)

        # ابتدا ویجت‌ها به اسپلیتر اضافه می‌شوند و سپس ویژگی setCollapsible روی ایندکس‌های معتبر اعمال می‌گردد
        self.splitter.addWidget(sidebar_wrapper)
        self.splitter.addWidget(self.central_stack)
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setSizes([self._last_sidebar_size, 730])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        content_layout.addWidget(self.splitter, stretch=1)

        # میزبان کشویی واحد سمت چپ (Settings + Plugins Manager + Plugin Sidebar Panels) و Activity Bar سمت چپ
        self.left_drawer_host = self._build_left_drawer_host()
        self.activity_bar = self._build_activity_bar()

        # در چیدمان RTL: ترتیب از راست به چپ -> ناحیه گفتگو و سایدبار، سپس کشوی سمت چپ، سپس نوار عمودی Activity Bar
        body_layout.addWidget(content_widget, stretch=1)
        body_layout.addWidget(self.left_drawer_host, stretch=0)
        body_layout.addWidget(self.activity_bar, stretch=0)

        container_layout.addWidget(body_widget, stretch=1)

    def _connect_signals(self):
        self.sidebar.chat_selected.connect(self._on_sidebar_chat_selected)
        self.sidebar.new_chat_requested.connect(self._on_new_chat_requested)
        self.sidebar.chat_deleted.connect(self._on_chat_deleted)
        if hasattr(self.sidebar_panel, "pin_chat_requested"):
            self.sidebar_panel.pin_chat_requested.connect(self._on_toggle_chat_pin)
        if hasattr(self.sidebar_panel, "search_requested"):
            self.sidebar_panel.search_requested.connect(self._open_search_dialog)

        self.chat_panel.chat_created.connect(self.sidebar.add_new_chat)
        # اتصال سیگنال حذف خودکار گفتگوهای خالی و رهاشده به متد حذف آنی آیتم در سایدبار
        self.chat_panel.chat_discarded.connect(self.sidebar.remove_chat_item)
        self.chat_panel.title_generated.connect(
            lambda chat_id, title: self.sidebar.update_chat_metadata(chat_id, title=title)
        )
        self.chat_panel.color_generated.connect(
            lambda chat_id, color: self.sidebar.update_chat_metadata(chat_id, color_hex=color)
        )
        # اتصال سیگنال ویرایش پیام کاربر و بازتولید پاسخ (Edit & Resend)
        if hasattr(self.chat_panel, "edit_message_requested"):
            self.chat_panel.edit_message_requested.connect(self._on_edit_message_requested)

        # اتصال سیگنال‌های خروجی مارک‌داون غنی‌شده و همگام‌سازی پوشه مشترک خروجی‌ها (PDF و Markdown)
        if hasattr(self.chat_panel, "export_markdown_requested"):
            self.chat_panel.export_markdown_requested.connect(self._on_export_markdown_requested)
        if hasattr(self.chat_panel, "export_dir_changed"):
            self.chat_panel.export_dir_changed.connect(self._on_export_dir_changed)
        self.markdown_exporter.export_finished.connect(self._on_markdown_export_finished)

        # اتصال سیگنال تغییر وضعیت ارسال نتایج آزمون به مدل جهت ذخیره و نمایش بازخورد
        if hasattr(self.chat_panel, "skill_profile_toggled"):
            self.chat_panel.skill_profile_toggled.connect(self._on_chat_skill_profile_toggled)

        # اتصال سیگنال تغییر وضعیت اختصاصی حافظه میان‌چتی هر گفتگو جهت ثبت در جدول chats
        if hasattr(self.chat_panel, "chat_memory_toggled"):
            self.chat_panel.chat_memory_toggled.connect(self._on_chat_memory_toggled)

        # اتصال تریگرهای خودکار حافظه بلندمدت میان‌چتی از ChatPanel به MemorySyncWorker
        if hasattr(self.chat_panel, "memory_sync_requested"):
            self.chat_panel.memory_sync_requested.connect(self._on_memory_sync_requested)

        # اتصال سیگنال‌های موتور افزونه‌ها به بازسازی داک سبز و مدیریت خطا
        self.plugin_manager.plugins_changed.connect(self._on_plugins_changed)
        self.plugin_manager.plugin_error_occurred.connect(self._on_plugin_error_occurred)

        # اتصال سیگنال باز کردن پنل تنظیمات به هندلر میزبان کشویی واحد
        if hasattr(self.settings_drawer, "open_requested"):
            self.settings_drawer.open_requested.connect(self._on_settings_open_requested)

        # اتصال سیگنال‌های ناوبری بین محیط گفتگو و صفحه آزمون تعیین سطح
        self.settings_drawer.assessment_requested.connect(self._toggle_assessment_view)
        self.assessment_panel.back_to_chat_requested.connect(self._show_chat_view)
        self.assessment_panel.profile_updated.connect(self._on_skill_profile_updated)

        # اتصال سیگنال‌های بخش مدیریت حافظه بلندمدت میان‌چتی در SettingsDrawer
        if hasattr(self.settings_drawer, "memory_enabled_changed"):
            self.settings_drawer.memory_enabled_changed.connect(self._on_memory_enabled_changed)
        if hasattr(self.settings_drawer, "memory_manual_sync_requested"):
            self.settings_drawer.memory_manual_sync_requested.connect(self._on_memory_manual_sync_requested)
        if hasattr(self.settings_drawer, "memory_manual_saved"):
            self.settings_drawer.memory_manual_saved.connect(self._on_memory_manual_saved)
        if hasattr(self.settings_drawer, "memory_cleared"):
            self.settings_drawer.memory_cleared.connect(self._on_memory_cleared)

        self.settings_drawer.ui_font_changed.connect(lambda _: self._update_global_font())
        self.settings_drawer.ui_font_size_changed.connect(lambda _: self._update_global_font())
        self.settings_drawer.theme_mode_changed.connect(lambda _: self._update_global_font())
        self.settings_drawer.accent_color_changed.connect(lambda _: self._update_global_font())
        self.settings_drawer.chat_font_changed.connect(lambda _: self._update_global_font())
        self.settings_drawer.chat_font_size_changed.connect(lambda _: self._update_global_font())

        # اتصال سیگنال آپدیت کلیدهای API به هسته شبکه جهت ریست کلاینت‌ها در لحظه
        self.settings_drawer.api_keys_updated.connect(init_clients)

        # تشخیص حرکت جداکننده
        self.splitter.splitterMoved.connect(self._on_splitter_moved)

    def _toggle_assessment_view(self):
        """جابه‌جایی روان بین نمای گفتگو و صفحه تمام‌عرض آزمون تعیین سطح با کلیک روی آیکون بالای نوار چپ"""
        if self.central_stack.currentWidget() == self.assessment_panel:
            self._show_chat_view()
        else:
            self._show_assessment_view()

    def _set_assessment_btn_active(self, active: bool):
        if hasattr(self, "btn_assessment"):
            self.btn_assessment.setProperty("active", "true" if active else "false")
            self.btn_assessment.style().unpolish(self.btn_assessment)
            self.btn_assessment.style().polish(self.btn_assessment)
        if hasattr(self, "settings_drawer"):
            self.settings_drawer.set_assessment_active(active)

    def _show_assessment_view(self):
        """نمایش صفحه آزمون تعیین سطح و فعال‌سازی نشانگر خطی آیکون آن"""
        self.central_stack.setCurrentWidget(self.assessment_panel)
        self._set_assessment_btn_active(True)

    def _show_chat_view(self):
        """بازگشت به محیط اصلی گفتگو و غیرفعال‌سازی نشانگر خطی آیکون آزمون"""
        self.central_stack.setCurrentWidget(self.chat_wrapper)
        self._set_assessment_btn_active(False)

    def _on_sidebar_chat_selected(self, chat_dict: dict):
        """
        وقتی کاربر از سایدبار یک گفتگوی قبلی را انتخاب می‌کند:
        ۱. در صورت باز بودن صفحه آزمون به محیط گفتگو برمی‌گردیم.
        ۲. چت را بارگذاری کرده و وضعیت اختصاصی حافظه (`use_memory`) همان گفتگو را
           از SQLite خوانده و روی دکمه کنترل حافظه در ChatPanel اعمال می‌کنیم.
        """
        if self.central_stack.currentWidget() != self.chat_wrapper:
            self._show_chat_view()
        self.chat_panel.set_chat(chat_dict)

        try:
            chat_id = str(chat_dict.get("id", "") or "") if isinstance(chat_dict, dict) else ""
            if chat_id and hasattr(self.chat_panel, "set_chat_memory_enabled"):
                chat_mem_enabled = (
                    storage.get_chat_memory_enabled(chat_id)
                    if hasattr(storage, "get_chat_memory_enabled")
                    else bool(chat_dict.get("use_memory", 1))
                )
                self.chat_panel.set_chat_memory_enabled(chat_mem_enabled)
        except Exception:
            traceback.print_exc()

    def _on_skill_profile_updated(self, profile_data: dict):
        """
        بلافاصله پس از تکمیل آزمون در AssessmentPanel:
        ۱. دکمه کنترل ارسال نتایج آزمون در ChatPanel بدون نیاز به راه‌اندازی مجدد برنامه فعال و همگام می‌شود.
        ۲. پیام تایید شناور (Toast) به کاربر نمایش داده می‌شود.
        """
        if hasattr(self, "chat_panel") and hasattr(self.chat_panel, "refresh_skill_profile_state"):
            self.chat_panel.refresh_skill_profile_state(True)

        if hasattr(self, "toast") and self.toast:
            lvl = profile_data.get("overall_level", "")
            score = profile_data.get("overall_score", "")
            self.toast.show_message(f"پروفایل مهارتی شما ({lvl} - امتیاز {score}) ذخیره و فعال شد!")

    def _on_chat_skill_profile_toggled(self, enabled: bool):
        """ذخیره ماندگار انتخاب کاربر و نمایش بازخورد کوتاه پس از تغییر وضعیت دکمه ارسال نتایج آزمون در چت."""
        if hasattr(storage, "set_use_skill_profile_in_chat"):
            storage.set_use_skill_profile_in_chat(enabled)
        else:
            storage.set_setting("use_skill_profile_in_chat", "1" if enabled else "0")

        if hasattr(self, "toast") and self.toast:
            if enabled:
                self.toast.show_message("ارسال نتایج آزمون به مدل روشن شد (پاسخ‌ها متناسب با سطح شما شخصی‌سازی می‌شوند)")
            else:
                self.toast.show_message("ارسال نتایج آزمون به مدل خاموش شد")

    def _on_chat_memory_toggled(self, enabled: bool):
        """
        ذخیره ماندگار وضعیت اختصاصی استفاده از حافظه میان‌چتی (`use_memory`) برای گفتگوی فعال
        در جدول chats دیتابیس SQLite و نمایش بازخورد کوتاه به کاربر.
        """
        is_enabled = bool(enabled)
        try:
            current_chat = getattr(self.chat_panel, "current_chat", None)
            if isinstance(current_chat, dict) and current_chat.get("id"):
                current_chat_id = str(current_chat["id"])
                current_chat["use_memory"] = 1 if is_enabled else 0
                if hasattr(storage, "set_chat_memory_enabled"):
                    storage.set_chat_memory_enabled(current_chat_id, is_enabled)
        except Exception:
            traceback.print_exc()

        if hasattr(self, "toast") and self.toast:
            if is_enabled:
                self.toast.show_message("حافظه میان‌چتی برای این گفتگو روشن شد")
            else:
                self.toast.show_message("حافظه میان‌چتی برای این گفتگو خاموش شد")

    def get_effective_include_memory(self) -> bool:
        """
        محاسبه وضعیت نهایی و موثر تزریق حافظه میان‌چتی (`effective_include_memory`):
        ترکیب منطقی تنظیم سراسری حافظه در دیتابیس و وضعیت لحظه‌ای دکمه اختصاصی گفتگوی فعال.
        """
        global_memory_enabled = (
            storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
        )
        chat_memory_enabled = (
            self.chat_panel.is_chat_memory_enabled()
            if hasattr(self, "chat_panel") and hasattr(self.chat_panel, "is_chat_memory_enabled")
            else True
        )
        return bool(global_memory_enabled and chat_memory_enabled)

    def _on_splitter_moved(self, pos, index):
        """
        مدیریت هوشمند بسته شدن:
        وقتی عرض به صفر می‌رسد، دستگیره معمولی مخفی و دکمه بازگشت نمایش داده می‌شود.
        """
        if self._syncing_splitter:
            return

        sizes = self.splitter.sizes()
        is_collapsed = (sizes[0] == 0)

        if is_collapsed:
            self._sidebar_user_collapsed = True
            if self.sidebar_toggle_btn.isHidden():
                self.sidebar_toggle_btn.show()
                self.splitter.setHandleWidth(0)
        else:
            self._sidebar_user_collapsed = False
            if not self.sidebar_toggle_btn.isHidden():
                self.sidebar_toggle_btn.hide()
                self.splitter.setHandleWidth(6)
            if sizes[0] >= 180:
                self._last_sidebar_size = sizes[0]

    def _restore_sidebar(self):
        """این متد با کلیک روی نوار رنگی اجرا می‌شود و سایدبار را دوباره باز می‌کند."""
        self._sidebar_user_collapsed = False
        self.sidebar_toggle_btn.hide()
        self.splitter.setHandleWidth(6)

        restore_size = getattr(self, '_last_sidebar_size', 250)
        if restore_size < 100:
            restore_size = 250

        current_sizes = self.splitter.sizes()
        total_width = sum(current_sizes)

        if total_width < restore_size:
            restore_size = total_width // 3

        self._syncing_splitter = True
        try:
            self.splitter.setSizes([restore_size, total_width - restore_size])
        finally:
            self._syncing_splitter = False

    def _on_new_chat_requested(self):
        if hasattr(self, "central_stack") and self.central_stack.currentWidget() != self.chat_wrapper:
            self._show_chat_view()
        self.sidebar.deselect_all()
        self.chat_panel.clear_for_new_chat()

        # بازنشانی دکمه حافظه میان‌چتی به وضعیت پیش‌فرض تنظیم سراسری برای گفتگوی جدید
        try:
            global_enabled = storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
            if hasattr(self.chat_panel, "set_global_memory_available"):
                self.chat_panel.set_global_memory_available(global_enabled)
            if hasattr(self.chat_panel, "set_chat_memory_enabled"):
                self.chat_panel.set_chat_memory_enabled(global_enabled)
        except Exception:
            traceback.print_exc()

    def _on_chat_deleted(self, deleted_chat_id: str):
        if self.chat_panel.current_chat and self.chat_panel.current_chat["id"] == deleted_chat_id:
            self._on_new_chat_requested()

    @property
    def current_chat_id(self) -> Optional[str]:
        """شناسه گفتگوی فعال فعلی در پنل گفتگو (در حالت گفتگوی جدید None برمی‌گرداند)."""
        if hasattr(self, "chat_panel") and self.chat_panel is not None:
            cid = getattr(self.chat_panel, "current_chat_id", "")
            if cid:
                return str(cid)
            curr = getattr(self.chat_panel, "current_chat", None)
            if isinstance(curr, dict) and curr.get("id"):
                return str(curr["id"])
        return None

    def _on_toggle_chat_pin(self, chat_id: str) -> None:
        """
        اتصال ایمن رویداد پین/برداشتن پین از سایدبار به دیتابیس و بازچینی فهرست بدون ایجاد اختلال
        در گفتگوی فعال یا استریم جاری هوش مصنوعی:
        ۱. ذخیره شناسه گفتگوی باز فعلی (`active_id`) پیش از هر تغییر.
        ۲. فراخوانی `storage.toggle_chat_pin(chat_id)` درون بلوک `try/except`.
        ۳. همگام‌سازی متادیتای پین در حافظه گفتگوی باز (در صورت تطابق شناسه) بدون بازبارگذاری `chat_panel`.
        ۴. بازخوانی فهرست سایدبار از دیتابیس و حفظ دقیق Highlight روی `active_id`.
        """
        clean_id = str(chat_id or "").strip()
        if not clean_id:
            return

        # ۱. ذخیره شناسه گفتگوی فعال فعلی پیش از تغییر وضعیت پین
        active_id = self.current_chat_id

        # ۲. ثبت اتمی وضعیت جدید پین در دیتابیس SQLite
        try:
            new_state = storage.toggle_chat_pin(clean_id)
        except Exception as exc:
            traceback.print_exc()
            if hasattr(self, "toast") and self.toast is not None:
                self.toast.show_message(f"⚠️ خطا در تغییر وضعیت پین گفتگو: {exc}")
            return

        # ۳. همگام‌سازی متادیتای حافظه چت فعال بدون بازبارگذاری محتوا یا قطع استریم جاری
        try:
            fresh_chat = storage.get_chat_by_id(clean_id)
            if (
                active_id
                and active_id == clean_id
                and hasattr(self, "chat_panel")
                and isinstance(self.chat_panel.current_chat, dict)
            ):
                self.chat_panel.current_chat["is_pinned"] = bool(new_state)
                self.chat_panel.current_chat["pinned_at"] = (
                    fresh_chat.get("pinned_at") if isinstance(fresh_chat, dict) else None
                )
        except Exception:
            traceback.print_exc()

        # ۴. بازچینی فهرست سایدبار از دیتابیس و بازاعمال دقیق انتخاب بصری روی گفتگوی فعال
        try:
            if hasattr(self.sidebar_panel, "reload_chats"):
                self.sidebar_panel.reload_chats(select_chat_id=active_id or "")
            else:
                self.sidebar_panel.chats = storage.load_chats()
                self.sidebar_panel.refresh_list(select_chat_id=active_id or "")

            if active_id:
                self.sidebar_panel.select_chat(active_id)
            else:
                self.sidebar_panel.deselect_all()
        except Exception:
            traceback.print_exc()

        if hasattr(self, "toast") and self.toast is not None:
            if new_state:
                self.toast.show_message("📌 گفتگو در بالای فهرست پین شد")
            else:
                self.toast.show_message("پین گفتگو برداشته شد")

    def _on_edit_message_requested(self, message_id: int, new_text: str) -> None:
        """
        مدیریت درخواست ویرایش پیام ارسال‌شده توسط کاربر و بازتولید پاسخ هوش مصنوعی (Edit & Resend):
        ۱. کنترل‌های ایمنی اولیه (عدم اجرا هنگام استریم فعال یا آپدیت، اعتبارسنجی chat_id و message_id،
           و بررسی خالی نبودن متن مگر آنکه پیام در دیتابیس دارای پیوست باشد).
        ۲. سیاست تایید هوشمند برای پیام‌های میانی (`user_turns_after > 0`) با دیالوگ RTL بدون مزاحمت برای آخرین پیام.
        ۳. به‌روزرسانی اتمیک متن پیام و حذف پیام‌های بعدی در دیتابیس (`storage.update_user_message_and_truncate`).
        ۴. به‌روزرسانی فوری نمای گفتگو، قفل حالت تولید (`set_generating_state(True)`) و اجرای خط لوله کامل
           تولید پاسخ (حافظه میان‌چتی، پروفایل آزمون، هوک‌ها و ابزارهای افزونه‌ها و پیوست‌های حفظ‌شده).
        ۵. همگام‌سازی سایدبار با حفظ قطعی `current_chat_id`، وضعیت پین و عنوان فعلی گفتگو.
        """
        if self._is_updating:
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            return

        chat_id = self.current_chat_id
        if not chat_id:
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            return

        # ۱. جلوگیری از تداخل تردها در صورت فعال بودن استریم پاسخ هوش مصنوعی
        if hasattr(self.chat_panel, "is_chat_processing") and self.chat_panel.is_chat_processing(chat_id):
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            if hasattr(self, "toast") and self.toast is not None:
                self.toast.show_message("⚠️ در حین تولید پاسخ هوش مصنوعی امکان ویرایش پیام وجود ندارد.")
            return

        try:
            msg_id = int(message_id)
        except (TypeError, ValueError):
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            return

        if msg_id <= 0:
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            return

        cleaned_text = str(new_text or "").strip()

        # بررسی وجود پیام در دیتابیس (با تبدیل ایمن شناسه و مسیر جایگزین از حافظه چت فعال)
        target_msg = None
        try:
            chat_messages = (
                storage.get_chat_messages(chat_id)
                if hasattr(storage, "get_chat_messages")
                else (storage.get_chat_by_id(chat_id) or {}).get("messages", [])
            )
            for m in chat_messages:
                if not isinstance(m, dict):
                    continue
                raw_mid = m.get("id")
                try:
                    parsed_mid = int(raw_mid) if (raw_mid is not None and not isinstance(raw_mid, bool)) else 0
                except (TypeError, ValueError):
                    parsed_mid = 0
                if parsed_mid == msg_id:
                    target_msg = m
                    break

            # مسیر جایگزین: اگر چت فعال در حافظه شناسه‌ها را دارد اما هنوز در دیتابیس همگام نشده است
            if target_msg is None and isinstance(getattr(self.chat_panel, "current_chat", None), dict):
                mem_msgs = self.chat_panel.current_chat.get("messages", [])
                for idx_m, m in enumerate(mem_msgs):
                    if not isinstance(m, dict):
                        continue
                    raw_mid = m.get("id")
                    try:
                        parsed_mid = int(raw_mid) if (raw_mid is not None and not isinstance(raw_mid, bool)) else 0
                    except (TypeError, ValueError):
                        parsed_mid = 0
                    if parsed_mid == msg_id:
                        target_msg = m
                        storage.update_chat(self.chat_panel.current_chat)
                        break
                    if target_msg is None and (idx_m + 1) == msg_id and str(m.get("role", "")).lower() == "user":
                        m["id"] = msg_id
                        target_msg = m
                        storage.update_chat(self.chat_panel.current_chat)
                        break
        except Exception:
            traceback.print_exc()
            target_msg = None

        if target_msg is None:
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            if hasattr(self, "toast") and self.toast is not None:
                self.toast.show_message("⚠️ پیام مورد نظر یافت نشد.")
            return

        has_attachments = bool(target_msg.get("attachments")) or (
            "<attached_file" in str(target_msg.get("content", "") or "").lower()
        )
        if not cleaned_text and not has_attachments:
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            return

        # ۲. سیاست تایید هوشمند: فقط هنگام ویرایش پیام‌های میانی گفتگو دیالوگ تایید نمایش داده می‌شود
        try:
            trailing = (
                storage.get_trailing_messages_info(chat_id, msg_id)
                if hasattr(storage, "get_trailing_messages_info")
                else {"total_after": 0, "user_turns_after": 0}
            )
            user_turns_after = int(trailing.get("user_turns_after", 0) or 0)
        except Exception:
            user_turns_after = 0

        if user_turns_after > 0:
            confirm_box = QMessageBox(self)
            confirm_box.setWindowTitle("ویرایش پیام")
            confirm_box.setIcon(QMessageBox.Icon.Question)
            confirm_box.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            confirm_box.setText(
                "با ویرایش این پیام، پاسخ و پیام‌های بعدی این گفتگو حذف شده و پاسخ جدید تولید می‌شود. آیا ادامه می‌دهید؟"
            )
            btn_yes = confirm_box.addButton("بله، ویرایش و ارسال", QMessageBox.ButtonRole.YesRole)
            btn_no = confirm_box.addButton("خیر", QMessageBox.ButtonRole.NoRole)
            confirm_box.setDefaultButton(btn_no)
            confirm_box.exec()

            if confirm_box.clickedButton() != btn_yes:
                if hasattr(self.chat_panel, "cancel_active_edit"):
                    self.chat_panel.cancel_active_edit()
                return

        # ۳. به‌روزرسانی اتمیک پیام کاربر و کوتاه‌سازی تاریخچه در دیتابیس SQLite
        try:
            storage.update_user_message_and_truncate(chat_id, msg_id, cleaned_text)
        except Exception as exc:
            traceback.print_exc()
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            if hasattr(self, "toast") and self.toast is not None:
                self.toast.show_message(f"⚠️ خطا در ذخیره ویرایش پیام: {exc}")
            return

        # ۴. بازخوانی گفتگوی به‌روزشده و راه‌اندازی فوری نمای چت + خط لوله کامل تولید پاسخ
        updated_chat = storage.get_chat_by_id(chat_id)
        if not updated_chat:
            if hasattr(self.chat_panel, "cancel_active_edit"):
                self.chat_panel.cancel_active_edit()
            return

        if hasattr(self.chat_panel, "start_response_after_edit"):
            self.chat_panel.start_response_after_edit(updated_chat)
        else:
            self.chat_panel.set_chat(updated_chat)

        # ۵. همگام‌سازی سایدبار با حفظ دقیق current_chat_id، وضعیت پین و عنوان فعلی گفتگو
        try:
            if hasattr(self.sidebar_panel, "reload_chats"):
                self.sidebar_panel.reload_chats(select_chat_id=chat_id)
            else:
                self.sidebar_panel.chats = storage.load_chats()
                self.sidebar_panel.refresh_list(select_chat_id=chat_id)
            self.sidebar_panel.select_chat(chat_id)
        except Exception:
            traceback.print_exc()

    def _on_export_dir_changed(self, dir_path: str) -> None:
        """همگام‌سازی فوری مسیر پوشه مشترک خروجی‌ها (PDF و Markdown) با پنل تنظیمات و پنل چت."""
        cleaned = str(dir_path or "").strip()
        if not cleaned:
            return
        if hasattr(self, "chat_panel") and self.chat_panel is not None:
            self.chat_panel.pdf_export_dir = cleaned
        if hasattr(self, "settings_drawer") and self.settings_drawer is not None:
            if hasattr(self.settings_drawer, "refresh_export_path"):
                self.settings_drawer.refresh_export_path(cleaned)
            elif hasattr(self.settings_drawer, "pdf_path_input"):
                self.settings_drawer.pdf_path_input.setText(cleaned)

    def _resolve_shared_export_dir(self) -> str:
        """
        دریافت پوشه مشترک ذخیره خروجی‌ها (PDF و Markdown) از کلید `pdf_export_path`:
        - اگر مسیر قبلاً ذخیره شده و روی دیسک موجود باشد، همان مسیر بدون پرسش مجدد برگردانده می‌شود.
        - اگر مسیر خالی باشد یا پوشه روی دیسک حذف شده باشد، `QFileDialog` باز شده و پس از انتخاب
          کاربر در `storage` ثبت و با `SettingsDrawer` همگام می‌گردد.
        """
        saved_dir = str(storage.get_setting("pdf_export_path", "") or "").strip()
        if saved_dir and os.path.isdir(saved_dir):
            return saved_dir

        selected_dir = QFileDialog.getExistingDirectory(
            self,
            "انتخاب پوشه ذخیره خروجی‌ها (PDF و Markdown)",
        )
        if not selected_dir:
            return ""

        storage.set_setting("pdf_export_path", selected_dir)
        self._on_export_dir_changed(selected_dir)
        return selected_dir

    def _on_export_markdown_requested(self, msg_idx: int) -> None:
        """
        مدیریت درخواست ذخیره پیام به فرمت مارک‌داون غنی‌شده (`.md`):
        ۱. دریافت پوشه مشترک خروجی (یا درخواست انتخاب آن در اولین اجرا / نبود پوشه روی دیسک).
        ۲. استخراج متن خام پیام، متادیتای کامل گفتگو و وضعیت تیک چک‌لیست‌ها از `chat_panel`.
        ۳. ساخت نام فایل ایمن و یکتا با `build_safe_markdown_filename` و اجرا از طریق `MarkdownExporter`.
        """
        if self._is_updating:
            return

        try:
            payload = (
                self.chat_panel.get_message_export_payload(msg_idx)
                if hasattr(self.chat_panel, "get_message_export_payload")
                else None
            )
            if not payload:
                curr_chat = getattr(self.chat_panel, "current_chat", None)
                if not isinstance(curr_chat, dict):
                    return
                msgs = curr_chat.get("messages", [])
                if msg_idx < 0 or msg_idx >= len(msgs):
                    return
                msg_obj = msgs[msg_idx]
                payload = {
                    "raw_content": str(msg_obj.get("content", "") or ""),
                    "title": str(curr_chat.get("title") or "گفتگوی CCR"),
                    "language": str(curr_chat.get("language") or ""),
                    "model": str(curr_chat.get("model") or ""),
                    "ui_data": msg_obj.get("ui_data", {}),
                    "ui_state": msg_obj.get("ui_state", {}),
                    "docs": msg_obj.get("docs", []),
                    "checklist_items": [],
                }

            export_dir = self._resolve_shared_export_dir()
            if not export_dir:
                return

            chat_title = str(payload.get("title") or "گفتگوی CCR")
            full_path = build_safe_markdown_filename(chat_title, export_dir)

            metadata = {
                "title": chat_title,
                "language": str(payload.get("language") or ""),
                "model": str(payload.get("model") or ""),
                "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "source": EXPORT_SOURCE_NAME,
                "ui_data": payload.get("ui_data", {}),
                "ui_state": payload.get("ui_state", {}),
                "docs": payload.get("docs", []),
            }

            self.markdown_exporter.export_message(
                message_content=str(payload.get("raw_content") or ""),
                file_path=str(full_path),
                metadata=metadata,
                checklist_items=payload.get("checklist_items") or None,
            )
        except Exception as exc:
            traceback.print_exc()
            self._on_markdown_export_finished(False, f"خطا در آماده‌سازی فایل مارک‌داون:\n{exc}")

    def _on_markdown_export_finished(self, success: bool, result_path_or_err: str) -> None:
        """نمایش بازخورد نتیجه ذخیره فایل مارک‌داون از طریق اعلان شناور و دکمه چت بدون کرش."""
        if hasattr(self, "chat_panel") and hasattr(self.chat_panel, "notify_markdown_export_result"):
            self.chat_panel.notify_markdown_export_result(bool(success))

        if success:
            file_name = Path(str(result_path_or_err)).name if result_path_or_err else "file.md"
            if hasattr(self, "toast") and self.toast is not None:
                self.toast.show_message(f"✅ فایل مارک‌داون ذخیره شد: {file_name}")
        else:
            if hasattr(self, "toast") and self.toast is not None:
                self.toast.show_message("❌ خطا در ذخیره فایل مارک‌داون")
            QMessageBox.critical(
                self,
                "خطا در ذخیره فایل مارک‌داون",
                str(result_path_or_err or "مشکلی در ذخیره‌سازی فایل مارک‌داون رخ داد."),
            )

    def _open_search_dialog(self) -> None:
        """
        باز کردن پنجره مدال جستجوی پیشرفته گفتگوها (`SearchDialog`) از طریق کلیک روی دکمه ذره‌بین
        یا فشردن میان‌بر سراسری `Ctrl+K` با تزریق گزینه‌های فیلتر و تم فعال برنامه.
        """
        if self._is_updating:
            return

        try:
            filter_options = (
                storage.get_search_filter_options()
                if hasattr(storage, "get_search_filter_options")
                else None
            )
            effective_theme, accent_color = storage.get_effective_theme_settings()

            dialog = SearchDialog(
                parent=self,
                storage_backend=storage,
                filter_options=filter_options,
                theme_mode=effective_theme,
                accent_color=accent_color,
            )
            dialog.chat_selected.connect(self._navigate_to_searched_chat)
            dialog.exec()
            dialog.deleteLater()
        except Exception as exc:
            traceback.print_exc()
            if hasattr(self, "toast") and self.toast is not None:
                self.toast.show_message(f"⚠️ خطا در باز کردن پنجره جستجو: {exc}")

    def _navigate_to_searched_chat(self, chat_id: Any) -> None:
        """
        هدایت ایمن کاربر به گفتگوی انتخاب‌شده از پنجره جستجوی پیشرفته:
        ۱. واکشی آخرین وضعیت گفتگو از دیتابیس SQLite جهت همگام‌سازی کامل با نشست‌های پس‌زمینه.
        ۲. حفظ کامل ایمنی تردها هنگام فعال بودن استریم پاسخ هوش مصنوعی (Multi-Session Safe).
        ۳. بازآوری فهرست سایدبار در صورت نبود کارت در کش فعلی، اعمال Highlight و اسکرول خودکار به کارت هدف.
        """
        clean_id = str(chat_id or "").strip()
        if not clean_id:
            return

        try:
            fresh_chat = storage.get_chat_by_id(clean_id)
            if not fresh_chat:
                if hasattr(self, "toast") and self.toast is not None:
                    self.toast.show_message("⚠️ گفتگوی انتخاب‌شده یافت نشد یا حذف شده است.")
                return

            # همگام‌سازی کش داخلی سایدبار و اطمینان از حضور و نمایش کارت هدف
            found_in_sidebar = False
            for idx, existing_chat in enumerate(getattr(self.sidebar_panel, "chats", [])):
                if str(existing_chat.get("id", "")) == clean_id:
                    self.sidebar_panel.chats[idx] = fresh_chat
                    found_in_sidebar = True
                    break

            if not found_in_sidebar and hasattr(self.sidebar_panel, "reload_chats"):
                self.sidebar_panel.reload_chats(select_chat_id=clean_id)

            # اگر گفتگوی انتخاب‌شده هم‌اکنون باز است، بدون بازبارگذاری غیرضروری فقط به نمای چت برگرد
            if self.current_chat_id == clean_id:
                if self.central_stack.currentWidget() != self.chat_wrapper:
                    self._show_chat_view()
            else:
                # بارگذاری ایمن گفتگو دقیقاً مطابق جریان استاندارد کلیک روی سایدبار (سازگار با استریم جاری)
                self._on_sidebar_chat_selected(fresh_chat)

            # انتخاب بصری و اسکرول خودکار فهرست سایدبار تا نمایش کارت گفتگوی هدف
            if hasattr(self.sidebar_panel, "select_and_scroll_to_chat"):
                self.sidebar_panel.select_and_scroll_to_chat(clean_id)
            else:
                self.sidebar_panel.select_chat(clean_id)
        except Exception as exc:
            traceback.print_exc()
            if hasattr(self, "toast") and self.toast is not None:
                self.toast.show_message(f"⚠️ خطا در باز کردن گفتگوی انتخاب‌شده: {exc}")

    def _get_current_font_settings(self):
        actual_font_name, slider_val = storage.get_ui_font()
        px_size = 8 + (slider_val * 2)
        return actual_font_name, px_size

    def _update_global_font(self):
        actual_font_name, px_size = self._get_current_font_settings()
        pt_size = max(9, px_size - 3)

        custom_font = _create_valid_app_font(actual_font_name, pt_size)
        app = QApplication.instance()
        if app:
            app.setFont(custom_font)
        self.setFont(custom_font)

        self._apply_styles(actual_font_name, px_size, custom_font)

    def _update_activity_bar_icons(self, theme_mode: str, accent_hex: str) -> None:
        """به‌روزرسانی پویا و لحظه‌ای تمام آیکون‌های Activity Bar (آزمون، مدیریت افزونه‌ها، آپدیت، داک سبز و تنظیمات)."""
        resolved_mode = storage.resolve_theme(theme_mode)
        if hasattr(self, "btn_assessment"):
            self.btn_assessment.setIcon(get_theme_icon("assessment.svg", resolved_mode))
        if hasattr(self, "btn_plugins_manager"):
            self.btn_plugins_manager.setIcon(_get_plugins_manager_icon(resolved_mode))
        if hasattr(self, "update_nav_btn"):
            self.update_nav_btn.setIcon(_get_update_nav_icon(resolved_mode))
        if hasattr(self, "btn_settings_toggle"):
            self.btn_settings_toggle.setIcon(get_theme_icon("Settings.svg", resolved_mode))

        for pid, btn in self._plugin_dock_buttons.items():
            rec = self.plugin_manager.get_plugin(pid)
            if rec is not None:
                btn.setIcon(load_plugin_record_icon(rec, accent_hex, size=24))

    def _apply_styles(self, font_family: str, px_size: int, base_font: QFont = None):
        # دریافت مستقیم تم نهایی (dark یا light) و رنگ مکمل از تابع متمرکز در storage
        actual_theme, accent_color = storage.get_effective_theme_settings()
        self._last_applied_effective_theme = actual_theme

        th = THEMES.get(actual_theme, THEMES["dark"])
        ac = ACCENTS.get(accent_color, ACCENTS["red"])

        self.title_bar.update_icons(actual_theme)
        if hasattr(self, 'sidebar'):
            self.sidebar.update_icons(actual_theme)
        if hasattr(self, 'settings_drawer'):
            self.settings_drawer.update_icons(actual_theme)
        self._update_activity_bar_icons(actual_theme, ac["base"])

        base_stylesheet = build_stylesheet(font_family, px_size, actual_theme, accent_color)

        extra_stylesheet = f"""
            QFrame#mainContainer {{
                background-color: {th['bg']};
                border: 1px solid {th['border']};
                border-radius: 8px;
            }}

            QFrame#customTitleBar {{
                background-color: {th['panel']};
                border-bottom: 1px solid {th['border']};
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }}

            QPushButton#windowControlBtn {{
                background-color: transparent;
                color: {th['muted']};
                border: none;
                border-radius: 0px;
            }}
            QPushButton#windowControlBtn:hover {{
                background-color: {th['hover']};
            }}

            QPushButton#closeBtn {{
                background-color: transparent;
                border: none;
                border-top-left-radius: 8px;
                border-bottom-left-radius: 0px;
                border-top-right-radius: 0px;
                border-bottom-right-radius: 0px;
            }}
            QPushButton#closeBtn:hover {{
                background-color: #e81123;
                border-top-left-radius: 8px;
            }}

            /* نوار عمودی سمت چپ (Activity Bar) */
            QFrame#activityBar {{
                background-color: {th['bg']};
                border: none;
                border-right: 1px solid {th['border']};
                border-bottom-left-radius: 8px;
            }}

            /* میزبان کشویی واحد سمت چپ بدون محدودیت min-width یا max-width ثابت جهت رشد پویا */
            QFrame#leftDrawerHost {{
                background-color: {th['bg']};
                border: none;
                border-right: 1px solid {th['border']};
                border-radius: 0px;
            }}

            QFrame#settingsPanel,
            QFrame#pluginsPanel,
            QFrame#updatePanel,
            QFrame#pluginHostPage {{
                background-color: transparent;
                border: none;
            }}

            QFrame#settingsPanel > QWidget {{
                background-color: transparent;
            }}

            QPushButton#settingsToggleBtn,
            QPushButton#assessmentToggleBtn,
            QPushButton#pluginsManagerBtn,
            QPushButton#updateNavBtn,
            QPushButton#pluginDockBtn {{
                background-color: transparent;
                color: {th['muted']};
                font-size: 20px;
                border: none;
                border-radius: 0px;
            }}
            QPushButton#settingsToggleBtn:hover,
            QPushButton#assessmentToggleBtn:hover,
            QPushButton#pluginsManagerBtn:hover,
            QPushButton#updateNavBtn:hover,
            QPushButton#pluginDockBtn:hover {{
                background-color: {th['hover']};
            }}
            QPushButton#settingsToggleBtn[active="true"],
            QPushButton#assessmentToggleBtn[active="true"],
            QPushButton#pluginsManagerBtn[active="true"],
            QPushButton#updateNavBtn[active="true"],
            QPushButton#pluginDockBtn[active="true"] {{
                background-color: {th['hover']};
                border-left: 3px solid {ac['base']};
            }}

            /* ========================================================
               استایل نوار رنگیِ دکمه بازگشت (در زمان بسته بودن سایدبار)
               ======================================================== */
            QPushButton#sidebarToggleBtn {{
                background-color: {ac['base']};
                border: none;
                border-radius: 0px;
            }}
            QPushButton#sidebarToggleBtn:hover {{
                background-color: {ac['hover']};
            }}

            /* ========================================================
               استایل خط جداکننده و دستگیره موس (در زمان باز بودن)
               ======================================================== */
            QSplitter#mainSplitter::handle {{
                background-color: transparent;
                border-right: 2px solid {th['border']};
                margin: 0px;
            }}
            QSplitter#mainSplitter::handle:hover {{
                background-color: {th['hover']};
                border-right: 2px solid {ac['base']};
            }}
        """
        self.setStyleSheet(base_stylesheet + extra_stylesheet)

        # اطمینان از اینکه تمامی کمبوباکس‌ها و لیست‌های بازشونده دارای pointSize معتبر هستند
        if base_font is not None:
            for combo in self.findChildren(QComboBox):
                combo.setFont(base_font)
                if combo.view():
                    combo.view().setFont(base_font)

        # پس از تغییر اندازه فونت یا تم، در صورت باز بودن کشوی سمت چپ عرض پویا را مجدداً هماهنگ کن
        if self.is_left_drawer_open():
            self._sync_left_drawer_width(self.width())

        if hasattr(self, 'chat_panel'):
            self.chat_panel.reload_chat_settings()
        if hasattr(self, 'assessment_panel'):
            self.assessment_panel.reload_theme()
        if hasattr(self, 'plugins_panel'):
            self.plugins_panel.reload_theme()
        if hasattr(self, 'update_panel'):
            self.update_panel.apply_theme()

        # اطلاع‌رسانی تغییر تم و رنگ اصلی به تمام افزونه‌های فعال
        if hasattr(self, "plugin_manager") and self.plugin_manager is not None:
            self.plugin_manager.notify_theme_changed(self._get_plugin_theme_tokens())

    def closeEvent(self, event: QCloseEvent):
        """
        توقف ایمن تایمرها، لغو درخواست‌های شبکه فعال (از جمله MemorySyncWorker)،
        تخلیه مرتب تمام افزونه‌های پایتونی و اجرای جاروبگر نهایی گفتگوهای بدون پیام هنگام خروج.
        در حالت خروج برای اعمال به‌روزرسانی آفلاین، از باز شدن مجدد SQLite جلوگیری می‌شود.
        """
        # جلوگیری از بسته شدن تصادفی پنجره هنگام مراحل بکاپ‌گیری و Staging پیش از پرتاب اسکریپت آپدیت
        if self._is_updating and not self._update_launching_exit:
            event.ignore()
            return

        if self._update_launching_exit:
            try:
                if _ACTIVE_PLUGIN_MANAGER is self.plugin_manager:
                    _set_global_plugin_manager(None)
                if hasattr(api_client, "set_active_plugin_manager"):
                    api_client.set_active_plugin_manager(None)
            except Exception:
                pass
            super().closeEvent(event)
            return

        try:
            if hasattr(self, "theme_timer") and self.theme_timer.isActive():
                self.theme_timer.stop()
            if hasattr(self, "chat_panel"):
                for job in list(getattr(self.chat_panel, "_bg_jobs", [])):
                    if hasattr(job, "cancel"):
                        job.cancel()
            if hasattr(self, "assessment_panel"):
                active_w = getattr(self.assessment_panel, "_active_worker", None)
                if active_w is not None and hasattr(active_w, "cancel"):
                    active_w.cancel()
            if self._memory_sync_worker is not None:
                self._memory_sync_worker.cancel()
                if self._memory_sync_worker.isRunning():
                    self._memory_sync_worker.wait(250)
                    if self._memory_sync_worker.isRunning():
                        self._memory_sync_worker.setParent(None)
            # تخلیه ایمن تمام افزونه‌های فعال پیش از بسته شدن پنجره
            if hasattr(self, "plugin_manager") and self.plugin_manager is not None:
                self.plugin_manager.unload_all_plugins()
                if _ACTIVE_PLUGIN_MANAGER is self.plugin_manager:
                    _set_global_plugin_manager(None)
                if hasattr(api_client, "set_active_plugin_manager"):
                    api_client.set_active_plugin_manager(None)
            # پاکسازی تمام رکوردهای بدون پیام باقی‌مانده در دیتابیس تا در اجرای بعدی سایدبار کاملاً تمیز بارگذاری شود
            storage.cleanup_empty_chats()
        except Exception:
            pass
        super().closeEvent(event)


def main():
    _install_global_exception_hook()

    # ثبت شناسه یکتای برنامه در تسک‌بار ویندوز پیش از ساخت QApplication جهت نمایش آیکون رسمی CCR
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("CCR")
    app.setApplicationDisplayName("اتاق فرمان برنامه‌نویسی")
    app.setLayoutDirection(Qt.RightToLeft)

    # تولید/بررسی فایل چندسایزه logo.ico و اعمال سراسری آیکون رسمی روی کل برنامه و دیالوگ‌ها
    app_icon = load_app_icon(APP_ROOT)
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    # ساخت یا ارتقای خودکار شورتکات دسکتاپ پس از آماده‌سازی QApplication و فایل logo.ico
    create_desktop_shortcut()

    # پاکسازی اولیه گفتگوهای خالی احتمالی باقی‌مانده از نشست‌های قبلی پیش از بارگذاری سایدبار
    try:
        storage.cleanup_empty_chats()
    except Exception:
        pass

    # بارگذاری فونت‌ها و تنظیم فونت پایه معتبر قبل از ایجاد هر ویجت (از جمله Splash و Onboarding)
    loaded_fonts = _load_app_fonts()
    actual_font_name, slider_val = storage.get_ui_font()
    initial_pt_size = max(9, (8 + (slider_val * 2)) - 3)
    custom_font = _create_valid_app_font(actual_font_name, initial_pt_size)
    app.setFont(custom_font)

    # ===================================================================
    # نمایش فوری اسپلش اسکرین در میلی‌ثانیه‌های اولیه اجرای برنامه
    # ===================================================================
    splash = SplashScreen() if SplashScreen is not None else None
    if splash is not None:
        splash.show()
        app.processEvents()

    # ===================================================================
    # بررسی اولین اجرای برنامه و نمایش ویزارد راه‌اندازی (Onboarding)
    # ===================================================================
    if storage.get_setting("is_first_run", "True") == "True":
        if splash is not None:
            splash.hide()

        wizard = OnboardingWindow()
        wizard.setFont(custom_font)
        wizard.exec()
        init_clients()

        if splash is not None:
            splash.show()
            app.processEvents()

    # ساخت پنجره مرکزی با تمام تنظیمات و اعمال قطعی آیکون رسمی برای تسک‌بار و Alt+Tab
    window = MainWindow(available_fonts=loaded_fonts)
    if not app_icon.isNull():
        window.setWindowIcon(app_icon)

    # اتمام کار اسپلش اسکرین و نمایش پنجره نهایی
    if splash is not None:
        splash.close()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()