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
۶. محافظت سراسری در برابر استثناها (Global Exception Hook & Faulthandler) برای جلوگیری از بسته شدن ناگهانی برنامه.
۷. اتصال سیگنال حذف خودکار چت‌های خالی (chat_discarded) به سایدبار و اجرای جاروبگر نهایی هنگام خروج (cleanup_empty_chats).
۸. مدیریت QStackedWidget مرکزی جهت جابه‌جایی روان بین محیط گفتگو (ChatPanel) و صفحه آزمون تعیین سطح (AssessmentPanel).
۹. هماهنگی وضعیت دکمه ارسال نتایج آزمون به مدل میان storage، ChatPanel و AssessmentPanel در زمان شروع و پس از پایان آزمون.
۱۰. مدیریت ناهمگام حافظه بلندمدت میان‌چتی (Cross-Chat Memory) از طریق MemorySyncWorker:
    - اتصال تریگرهای تعویض چت، ایجاد گفتگوی جدید و حد نصاب ۶ پیام به صف ایمن ورکر پس‌زمینه.
    - همگام‌سازی اولیه تاریخچه قدیمی (Bootstrapping) بدون کندی راه‌اندازی برنامه.
    - هماهنگی دوطرفه با بخش «مدیریت حافظه میان‌چتی» در SettingsDrawer و وضعیت memory_enabled در ChatPanel.
    - هماهنگی چرخه حیات دکمه اختصاصی حافظه هر گفتگو (`use_memory`) در زمان بارگذاری چت، گفتگوی جدید و قفل سراسری.
۱۱. اتصال ابعاد لحظه‌ای پنجره اصلی به پنل تنظیمات پویا (`open_panel(self.width())` و همگام‌سازی زنده در `resizeEvent` با `sync_width`).
"""

import sys
import os
import traceback
import faulthandler

# فعال‌سازی ردیاب خطاهای سطح پایین (C++ / Segfault) در صورت وجود خروجی استاندارد
try:
    if sys.stderr is not None:
        faulthandler.enable()
except Exception:
    pass

# ===================================================================
# تنظیمات مسیردهی پروژه (تعریف Root Directory)
# ===================================================================
# اکنون که این فایل در ریشه پروژه (کنار ۵ پوشه اصلی) قرار دارد، مسیر جاری همان ریشه پروژه است
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QFont, QFontDatabase, QMouseEvent, QCursor, QCloseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel,
    QSplitter, QPushButton, QComboBox, QStackedWidget, QSizePolicy
)

# کتابخانه‌های لازم برای ارتباط با هسته ویندوز
try:
    from ctypes.wintypes import MSG
except ImportError:
    pass

# ایمپورت ماژول‌ها بر اساس معماری لایه‌بندی شده
from data import storage
from ui.sidebar_panel import SidebarWidget
from ui.chat_panel import ChatWidget
from ui.assessment_panel import AssessmentPanel
from ui.settings_panel import SettingsDrawer

# کلاس‌های کاربردی (میانبرها، پیام شناور، نوتیفیکیشن دسکتاپ و صفحات راه‌اندازی)
from utils.shortcut_manager import ShortcutManager
from ui.toast import ToastNotification
from utils.notification_manager import NotificationManager
from ui.onboarding import OnboardingWindow
from ui.splash_screen import SplashScreen

# ایمپورت ماژول ساخت شورتکات دسکتاپ
from utils.shortcut import create_desktop_shortcut

# ایمپورت پالت‌های تم و سازنده استایل و آیکون پویا
from ui.widgets import build_stylesheet, THEMES, ACCENTS, get_theme_icon

# ایمپورت تابع راه‌اندازی مجدد کلاینت‌ها و ورکر همگام‌سازی حافظه میان‌چتی از هسته شبکه
from core.api_client import init_clients, MemorySyncWorker


def _install_global_exception_hook():
    """
    نصب قلاب سراسری خطا (Global Exception Hook) برای جلوگیری از بسته شدن ناگهانی برنامه (qFatal/abort)
    در صورت رخ دادن استثنای پیش‌بینی‌نشده داخل اسلات‌های PySide6.
    """
    def _excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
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

        # ورکر صف‌بندی‌شده پس‌زمینه برای همگام‌سازی حافظه بلندمدت میان‌چتی
        self._memory_sync_worker: MemorySyncWorker = None
        self._memory_manual_sync_pending: bool = False

        self._build_ui()
        self._init_memory_sync_worker()
        self._connect_signals()
        self._sync_skill_profile_state()
        self._sync_memory_state()

        self._update_global_font()

        # تایمر هوشمند: هر ۱ دقیقه چک می‌کند که آیا ساعت یا تم سیستم تغییر کرده است یا خیر
        self.theme_timer = QTimer(self)
        self.theme_timer.timeout.connect(self._check_dynamic_theme)
        self.theme_timer.start(60000)

        # ===================================================================
        # راه‌اندازی پیام شناور و سیستم نوتیفیکیشن
        # ===================================================================
        self.toast = ToastNotification(self)
        self.notification_manager = NotificationManager(self)

        # ===================================================================
        # اتصال کلاس مدیریت میانبرها به برنامه
        # ===================================================================
        self.shortcut_manager = ShortcutManager(self)

        # اجرای غیرمسدودکننده Bootstrapping اولیه حافظه روی تاریخچه گفتگوهای قدیمی پس از لود کامل UI
        QTimer.singleShot(2500, self._maybe_bootstrap_memory)

    # ===================================================================
    # هماهنگی وضعیت پروفایل آزمون تعیین سطح و حافظه بلندمدت میان‌چتی
    # ===================================================================

    def _sync_skill_profile_state(self):
        """
        بررسی وجود کارنامه آزمون تعیین سطح از طریق storage.get_skill_profile() و
        خواندن کلید use_skill_profile_in_chat برای اعمال وضعیت اولیه روی دکمه کنترل در ChatPanel.
        """
        try:
            has_profile = bool(storage.get_skill_profile())
            if hasattr(storage, "get_use_skill_profile_in_chat"):
                use_in_chat = storage.get_use_skill_profile_in_chat(require_profile=True)
            else:
                raw_pref = storage.get_setting("use_skill_profile_in_chat", "").strip()
                use_in_chat = has_profile and (raw_pref != "0")

            if hasattr(self, "chat_panel") and hasattr(self.chat_panel, "refresh_skill_profile_state"):
                self.chat_panel.refresh_skill_profile_state(
                    has_profile=has_profile,
                    enabled=use_in_chat
                )
        except Exception:
            traceback.print_exc()

    def _sync_memory_state(self):
        """
        همگام‌سازی وضعیت اولیه حافظه بلندمدت میان‌چتی (`memory_enabled` و متن حافظه)
        میان دیتابیس SQLite، دکمه اختصاصی حافظه در `ChatPanel` و پنل تنظیمات (`SettingsDrawer`).
        """
        try:
            mem_enabled = storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
            if hasattr(self, "chat_panel"):
                if hasattr(self.chat_panel, "set_global_memory_available"):
                    self.chat_panel.set_global_memory_available(mem_enabled)
                elif hasattr(self.chat_panel, "set_memory_enabled"):
                    self.chat_panel.set_memory_enabled(mem_enabled)

                # در صورت باز بودن یک گفتگوی ثبت‌شده، وضعیت اختصاصی همان گفتگو را اعمال کن
                current_chat = getattr(self.chat_panel, "current_chat", None)
                if isinstance(current_chat, dict) and current_chat.get("id"):
                    chat_mem = (
                        storage.get_chat_memory_enabled(str(current_chat["id"]))
                        if hasattr(storage, "get_chat_memory_enabled")
                        else bool(current_chat.get("use_memory", 1))
                    )
                    if hasattr(self.chat_panel, "set_chat_memory_enabled"):
                        self.chat_panel.set_chat_memory_enabled(chat_mem)

            if hasattr(self, "settings_drawer") and hasattr(self.settings_drawer, "refresh_memory_display"):
                self.settings_drawer.refresh_memory_display(force=True)
        except Exception:
            traceback.print_exc()

    def _init_memory_sync_worker(self):
        """راه‌اندازی نمونه یکتای MemorySyncWorker با صف داخلی ایمن برای کل چرخه عمر پنجره."""
        self._memory_sync_worker = MemorySyncWorker(parent=self)
        self._memory_sync_worker.sync_started.connect(self._on_memory_sync_started)
        self._memory_sync_worker.memory_updated.connect(self._on_memory_updated)
        self._memory_sync_worker.sync_finished.connect(self._on_memory_sync_finished)

    def _maybe_bootstrap_memory(self):
        """
        ساخت اولیه تاریخچه (Bootstrapping) در پس‌زمینه:
        اگر حافظه میان‌چتی فعال باشد، هنوز متن حافظه‌ای ساخته نشده باشد و گفتگوهای قدیمی
        همگام‌نشده در دیتابیس وجود داشته باشند، آن‌ها از قدیمی‌ترین به جدیدترین به صف ساب‌ایجنت سپرده می‌شوند.
        """
        try:
            if not (hasattr(storage, "get_memory_enabled") and storage.get_memory_enabled()):
                return
            current_mem = storage.get_user_memory() if hasattr(storage, "get_user_memory") else ""
            if current_mem:
                return
            pending = storage.get_all_unsynced_chats() if hasattr(storage, "get_all_unsynced_chats") else []
            if pending and self._memory_sync_worker is not None:
                self._memory_sync_worker.enqueue_task(sync_all=True, force=False)
        except Exception:
            traceback.print_exc()

    def _on_memory_sync_requested(self, chat_id: str):
        """
        دریافت تریگرهای خودکار همگام‌سازی حافظه از ChatPanel (تعویض چت، ایجاد گفتگوی جدید
        یا رسیدن پیام‌های همگام‌نشده چت فعال به آستانه ۶ پیام) و ارسال به صف پس‌زمینه.
        """
        if not chat_id or self._memory_sync_worker is None:
            return
        try:
            if hasattr(storage, "get_memory_enabled") and not storage.get_memory_enabled():
                return
            self._memory_sync_worker.enqueue_task(chat_id=chat_id, sync_all=False, force=False)
        except Exception:
            traceback.print_exc()

    def _on_memory_manual_sync_requested(self):
        """اجرای همگام‌سازی دستی کامل تمام گفتگوهای همگام‌نشده به درخواست کاربر از پنل تنظیمات."""
        if self._memory_sync_worker is None:
            self._init_memory_sync_worker()
        self._memory_manual_sync_pending = True
        if hasattr(self, "settings_drawer"):
            self.settings_drawer.set_memory_syncing(True, "⏳ در حال تحلیل گفتگوها و به‌روزرسانی حافظه...")
        self._memory_sync_worker.enqueue_task(sync_all=True, force=True)

    def _on_memory_enabled_changed(self, enabled: bool):
        """اعمال لحظه‌ای تغییر سوییچ سراسری حافظه میان‌چتی روی دکمه درون ChatPanel و نمایش پیام کوتاه."""
        is_enabled = bool(enabled)
        if hasattr(self, "chat_panel"):
            if hasattr(self.chat_panel, "set_global_memory_available"):
                self.chat_panel.set_global_memory_available(is_enabled)
            elif hasattr(self.chat_panel, "set_memory_enabled"):
                self.chat_panel.set_memory_enabled(is_enabled)
        if hasattr(self, "toast") and self.toast:
            if is_enabled:
                self.toast.show_message("حافظه بلندمدت میان‌چتی فعال شد")
            else:
                self.toast.show_message("حافظه بلندمدت میان‌چتی خاموش شد (دکمه حافظه درون چت قفل شد)")

    def _on_memory_manual_saved(self, summary_text: str):
        """بازخورد کوتاه پس از ذخیره ویرایش دستی متن حافظه توسط کاربر در پنل تنظیمات."""
        if hasattr(self, "toast") and self.toast:
            self.toast.show_message("تغییرات دستی حافظه میان‌چتی با موفقیت ذخیره شد")

    def _on_memory_cleared(self):
        """بازخورد کوتاه پس از پاک‌سازی کامل حافظه میان‌چتی."""
        if hasattr(self, "toast") and self.toast:
            self.toast.show_message("حافظه میان‌چتی به‌طور کامل پاک‌سازی شد")

    def _on_memory_sync_started(self):
        """به‌روزرسانی غیرمزاحم وضعیت بخش حافظه در پنل تنظیمات هنگام شروع پردازش ساب‌ایجنت."""
        if hasattr(self, "settings_drawer"):
            self.settings_drawer.set_memory_syncing(True)

    def _on_memory_updated(self, summary_text: str):
        """به‌روزرسانی آنی کادر QTextEdit حافظه در SettingsDrawer به محض آماده شدن خروجی جدید ساب‌ایجنت."""
        if hasattr(self, "settings_drawer"):
            self.settings_drawer.refresh_memory_display(summary_text=summary_text, force=False)

    def _on_memory_sync_finished(self, success: bool, summary_or_err: str, status_msg: str):
        """اتمام چرخه یک وظیفه همگام‌سازی در MemorySyncWorker و نمایش بازخورد مناسب در حالت دستی."""
        was_manual = self._memory_manual_sync_pending
        self._memory_manual_sync_pending = False

        if hasattr(self, "settings_drawer"):
            if success:
                self.settings_drawer.refresh_memory_display(force=False)
                self.settings_drawer.set_memory_syncing(False)
            else:
                self.settings_drawer.set_memory_syncing(
                    False,
                    status_msg or "خطا در به‌روزرسانی حافظه (پیام‌ها برای تلاش بعدی حفظ شدند)"
                )

        if was_manual and hasattr(self, "toast") and self.toast:
            if success:
                self.toast.show_message(status_msg or "حافظه میان‌چتی با موفقیت به‌روزرسانی شد")
            else:
                self.toast.show_message(status_msg or "خطا در ارتباط با ساب‌ایجنت حافظه؛ پیام‌ها حفظ شدند")

    def _check_dynamic_theme(self):
        """فراخوانی مجدد آپدیت استایل در صورتی که تم روی سیستم یا تطبیقی باشد"""
        raw_mode, _ = storage.get_theme_settings()
        if raw_mode in ("system", "adaptive"):
            self._update_global_font()

    def nativeEvent(self, eventType, message):
        if sys.platform == "win32" and eventType == b"windows_generic_MSG":
            try:
                msg = MSG.from_address(int(message))

                if msg.message == 0x0083 and msg.wParam:
                    return True, 0

                # بخش مدیریت تغییر سایز و کلیک در پنجره‌های Frameless
                if msg.message == 0x0084:
                    # رفع باگ High DPI در مقیاس‌های ۱۵۰٪ ویندوز
                    pos = self.mapFromGlobal(QCursor.pos())

                    w, h = self.width(), self.height()
                    border = 8

                    if pos.x() < border and pos.y() < border: return True, 13
                    if pos.x() > w - border and pos.y() < border: return True, 14
                    if pos.x() < border and pos.y() > h - border: return True, 16
                    if pos.x() > w - border and pos.y() > h - border: return True, 17
                    if pos.x() < border: return True, 10
                    if pos.x() > w - border: return True, 11
                    if pos.y() < border: return True, 12
                    if pos.y() > h - border: return True, 15

                    if hasattr(self, 'title_bar') and pos.y() < self.title_bar.height():
                        child = self.childAt(pos)
                        if isinstance(child, QPushButton):
                            return False, 0
                        return True, 2
            except Exception:
                pass

        return super().nativeEvent(eventType, message)

    def resizeEvent(self, event: QResizeEvent):
        """
        همگام‌سازی زنده عرض پنل تنظیمات با ابعاد لحظه‌ای پنجره اصلی هنگام تغییر اندازه دستی،
        Maximize یا Restore و حفظ عرض سایدبار گفتگوهای قبلی تا از صفحه خارج نشود.
        """
        super().resizeEvent(event)
        try:
            if hasattr(self, "settings_panel") and self.settings_panel is not None:
                if hasattr(self.settings_panel, "is_expanded") and self.settings_panel.is_expanded():
                    self.settings_panel.sync_width(self.width())
            self._preserve_sidebar_width()
        except Exception:
            pass

    def _preserve_sidebar_width(self):
        """
        محافظت از عرض سایدبار گفتگوهای قبلی در QSplitter هنگام باز و بسته شدن پنل تنظیمات یا تغییر ابعاد پنجره:
        - مانع له شدن یا خروج سایدبار به بیرون صفحه می‌شود (فضای مورد نیاز از ناحیه مرکزی چت تأمین می‌گردد).
        - پس از بسته شدن پنل تنظیمات، عرض سایدبار را دقیقاً به آخرین اندازه انتخابی کاربر (_last_sidebar_size) برمی‌گرداند.
        """
        if self._syncing_splitter or self._sidebar_user_collapsed or not hasattr(self, "splitter"):
            return

        total_w = self.splitter.width()
        if total_w <= 0:
            total_w = sum(self.splitter.sizes())
        if total_w <= 0:
            return

        desired_sidebar = max(210, int(self._last_sidebar_size or 250))
        # تضمین فضای کافی برای ناحیه مرکزی گفتگو تا در پنجره‌های بسیار کوچک هم چیدمان نشکند
        max_safe_sidebar = max(180, total_w - 340)
        target_sidebar = min(desired_sidebar, max_safe_sidebar)
        target_central = max(0, total_w - target_sidebar)

        self._syncing_splitter = True
        try:
            if not self.sidebar_toggle_btn.isHidden():
                self.sidebar_toggle_btn.hide()
                self.splitter.setHandleWidth(6)
            self.splitter.setSizes([target_sidebar, target_central])
        finally:
            self._syncing_splitter = False

    def _on_settings_width_changed(self, _new_width: int):
        """همگام‌سازی لحظه‌ای عرض سایدبار در هر فریم از انیمیشن باز یا بسته شدن پنل تنظیمات."""
        self._preserve_sidebar_width()

    def _on_settings_drawer_toggled(self, _is_open: bool):
        """اطمینان قطعی از بازیابی کامل سایدبار به داخل صفحه بلافاصله پس از اتمام انیمیشن باز/بسته شدن."""
        self._preserve_sidebar_width()
        QTimer.singleShot(0, self._preserve_sidebar_width)

    def _on_settings_open_requested(self):
        """باز کردن پنل تنظیمات با پاس دادن عرض لحظه‌ای پنجره اصلی جهت محاسبه عرض پویا."""
        try:
            if hasattr(self, "settings_panel") and self.settings_panel is not None:
                if hasattr(self.settings_panel, "open_panel"):
                    self.settings_panel.open_panel(self.width())
                else:
                    self.settings_panel.toggle_drawer(self.width())
        except Exception:
            traceback.print_exc()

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
        # تنظیم سیاست افقی Ignored و حداقل عرض کنترل‌شده مانع از فشار آوردن QStackedWidget به سایدبار هنگام باز شدن تنظیمات می‌شود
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
        # (رفع قطعی هشدار QSplitter::setCollapsible: Index 0/1 out of range)
        self.splitter.addWidget(sidebar_wrapper)
        self.splitter.addWidget(self.central_stack)
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setSizes([self._last_sidebar_size, 730])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        content_layout.addWidget(self.splitter, stretch=1)

        # پنل تنظیمات کشویی با عرض پویا (بدون setFixedWidth و با ضریب stretch=0 در چیدمان افقی اصلی)
        self.settings_drawer = SettingsDrawer(self.available_fonts)
        self.settings_panel = self.settings_drawer  # نام معادل جهت سازگاری کامل با مستندات فنی

        body_layout.addWidget(content_widget, stretch=1)
        body_layout.addWidget(self.settings_drawer, stretch=0)

        container_layout.addWidget(body_widget, stretch=1)

    def _connect_signals(self):
        self.sidebar.chat_selected.connect(self._on_sidebar_chat_selected)
        self.sidebar.new_chat_requested.connect(self._on_new_chat_requested)
        self.sidebar.chat_deleted.connect(self._on_chat_deleted)

        self.chat_panel.chat_created.connect(self.sidebar.add_new_chat)
        # اتصال سیگنال حذف خودکار گفتگوهای خالی و رهاشده به متد حذف آنی آیتم در سایدبار
        self.chat_panel.chat_discarded.connect(self.sidebar.remove_chat_item)
        self.chat_panel.title_generated.connect(
            lambda chat_id, title: self.sidebar.update_chat_metadata(chat_id, title=title)
        )
        self.chat_panel.color_generated.connect(
            lambda chat_id, color: self.sidebar.update_chat_metadata(chat_id, color_hex=color)
        )
        # اتصال سیگنال تغییر وضعیت ارسال نتایج آزمون به مدل جهت ذخیره و نمایش بازخورد
        if hasattr(self.chat_panel, "skill_profile_toggled"):
            self.chat_panel.skill_profile_toggled.connect(self._on_chat_skill_profile_toggled)

        # اتصال سیگنال تغییر وضعیت اختصاصی حافظه میان‌چتی هر گفتگو جهت ثبت در جدول chats
        if hasattr(self.chat_panel, "chat_memory_toggled"):
            self.chat_panel.chat_memory_toggled.connect(self._on_chat_memory_toggled)

        # اتصال تریگرهای خودکار حافظه بلندمدت میان‌چتی از ChatPanel به MemorySyncWorker
        if hasattr(self.chat_panel, "memory_sync_requested"):
            self.chat_panel.memory_sync_requested.connect(self._on_memory_sync_requested)

        # اتصال سیگنال باز کردن پنل تنظیمات به هندلر ارسال عرض لحظه‌ای پنجره اصلی
        if hasattr(self.settings_drawer, "open_requested"):
            self.settings_drawer.open_requested.connect(self._on_settings_open_requested)
        if hasattr(self.settings_drawer, "width_changed"):
            self.settings_drawer.width_changed.connect(self._on_settings_width_changed)
        if hasattr(self.settings_drawer, "drawer_toggled"):
            self.settings_drawer.drawer_toggled.connect(self._on_settings_drawer_toggled)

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

    def _show_assessment_view(self):
        """نمایش صفحه آزمون تعیین سطح و فعال‌سازی نشانگر خطی آیکون آن"""
        self.central_stack.setCurrentWidget(self.assessment_panel)
        if hasattr(self, "settings_drawer"):
            self.settings_drawer.set_assessment_active(True)

    def _show_chat_view(self):
        """بازگشت به محیط اصلی گفتگو و غیرفعال‌سازی نشانگر خطی آیکون آزمون"""
        self.central_stack.setCurrentWidget(self.chat_wrapper)
        if hasattr(self, "settings_drawer"):
            self.settings_drawer.set_assessment_active(False)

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

    def _apply_styles(self, font_family: str, px_size: int, base_font: QFont = None):
        # دریافت مستقیم تم نهایی (dark یا light) و رنگ مکمل از تابع متمرکز در storage
        actual_theme, accent_color = storage.get_effective_theme_settings()

        self.title_bar.update_icons(actual_theme)
        if hasattr(self, 'sidebar'):
            self.sidebar.update_icons(actual_theme)
        if hasattr(self, 'settings_drawer'):
            self.settings_drawer.update_icons(actual_theme)

        base_stylesheet = build_stylesheet(font_family, px_size, actual_theme, accent_color)

        th = THEMES.get(actual_theme, THEMES["dark"])
        ac = ACCENTS.get(accent_color, ACCENTS["red"])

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

            /* استایل پنل تنظیمات بدون محدودیت min-width یا max-width ثابت جهت رشد پویا */
            QFrame#settingsPanel {{
                background-color: {th['bg']};
                border: none;
                border-right: 1px solid {th['border']};
                border-radius: 0px;
                border-bottom-left-radius: 8px;
            }}

            QFrame#settingsPanel > QWidget {{
                background-color: transparent;
            }}

            QPushButton#settingsToggleBtn,
            QPushButton#assessmentToggleBtn {{
                background-color: transparent;
                color: {th['muted']};
                font-size: 22px;
                border: none;
                border-radius: 0px;
            }}
            QPushButton#settingsToggleBtn:hover,
            QPushButton#assessmentToggleBtn:hover {{
                background-color: {th['hover']};
            }}
            QPushButton#assessmentToggleBtn[active="true"] {{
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
        # (رفع قطعی هشدار QFont::setPointSize: Point size <= 0 (-1) هنگام باز شدن منوهای QComboBox)
        if base_font is not None:
            for combo in self.findChildren(QComboBox):
                combo.setFont(base_font)
                if combo.view():
                    combo.view().setFont(base_font)

        # پس از تغییر اندازه فونت یا تم، در صورت باز بودن پنل تنظیمات عرض پویا را مجدداً هماهنگ کن
        if hasattr(self, "settings_panel") and self.settings_panel is not None:
            if hasattr(self.settings_panel, "is_expanded") and self.settings_panel.is_expanded():
                self.settings_panel.sync_width(self.width())

        if hasattr(self, 'chat_panel'):
            self.chat_panel.reload_chat_settings()
        if hasattr(self, 'assessment_panel'):
            self.assessment_panel.reload_theme()

    def closeEvent(self, event: QCloseEvent):
        """
        توقف ایمن تایمرها، لغو درخواست‌های شبکه فعال (از جمله MemorySyncWorker)
        و اجرای جاروبگر نهایی گفتگوهای بدون پیام هنگام بستن پنجره اصلی برنامه (لایه سوم محافظتی).
        """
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
                    # فرصت کوتاه برای خروج تمیز ترد؛ در صورت در انتظار شبکه بودن، جداسازی ایمن از والد
                    # تا هنگام خروج برنامه کرش QThread: Destroyed while thread is still running رخ ندهد
                    self._memory_sync_worker.wait(250)
                    if self._memory_sync_worker.isRunning():
                        self._memory_sync_worker.setParent(None)
            # پاکسازی تمام رکوردهای بدون پیام باقی‌مانده در دیتابیس تا در اجرای بعدی سایدبار کاملاً تمیز بارگذاری شود
            storage.cleanup_empty_chats()
        except Exception:
            pass
        super().closeEvent(event)


def main():
    _install_global_exception_hook()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)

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
    splash = SplashScreen()
    splash.show()
    app.processEvents()

    # ===================================================================
    # بررسی اولین اجرای برنامه و نمایش ویزارد راه‌اندازی (Onboarding)
    # ===================================================================
    if storage.get_setting("is_first_run", "True") == "True":
        splash.hide()

        wizard = OnboardingWindow()
        wizard.setFont(custom_font)
        wizard.exec()
        init_clients()

        splash.show()
        app.processEvents()

    # ساخت پنجره مرکزی با تمام تنظیمات
    window = MainWindow(available_fonts=loaded_fonts)

    # اتمام کار اسپلش اسکرین و نمایش پنجره نهایی
    splash.close()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    # تلاش برای ساخت یا بروزرسانی شورتکات دسکتاپ
    create_desktop_shortcut()

    main()