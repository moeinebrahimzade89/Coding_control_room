"""
لایه رابط کاربری (Presentation Layer) - پوسته پنجره اصلی برنامه (مسیر: ui/main_window/window.py)

مسئولیت‌ها:
۱. اسکلت و چیدمان پنجره اصلی (`MainWindow`) شامل هدر سفارشی (`CustomTitleBar`)،
   هویت پنجره بومی ویندوز (`nativeEvent` با پشتیبانی کامل از Snap Assist و High DPI)،
   سایدبار تاریخچه، `QStackedWidget` مرکزی (چت و آزمون)، میزبان کشویی واحد سمت چپ و Activity Bar.
۲. نمونه‌سازی و هماهنگی چهار کنترلر تخصصی (`IntegrationsController`، `ChatController`،
   `SidebarController` و `ExportController`) با حفظ دقیق ترتیب مقداردهی اولیه.
۳. اعمال یکپارچه تم، فونت و آیکون‌ها در کل برنامه و همگام‌سازی زنده عرض کشو و سایدبار در `resizeEvent`.
۴. خروج کاملاً ایمن در `closeEvent` با فراخوانی `shutdown()` هر چهار کنترلر و پاک‌سازی چت‌های خالی.
"""

from __future__ import annotations

import ctypes
import os
import sys
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QCloseEvent, QCursor, QFont, QMouseEvent, QResizeEvent, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

try:
    from ctypes.wintypes import MSG
except ImportError:
    MSG = None

from core.updater import get_current_app_version
from data import storage
from ui.assessment_panel import AssessmentPanel
from ui.chat_panel import ChatWidget
from ui.main_window.chat_controller import ChatController
from ui.main_window.export_controller import ExportController
from ui.main_window.integrations_controller import IntegrationsController
from ui.main_window.sidebar_controller import SidebarController
from ui.main_window.styles import (
    build_main_window_full_stylesheet,
    create_valid_app_font,
    get_plugins_manager_icon,
    get_tour_help_icon,
    get_update_nav_icon,
)
from ui.plugins_panel import PluginsPanel
from ui.settings_panel import SettingsDrawer
from ui.sidebar_panel import SidebarWidget
from ui.toast import ToastNotification
from ui.tour_callout import TourController, TourStep
from ui.update_panel import UpdatePanel
from ui.widgets import ACCENTS, get_theme_icon
from utils.notification_manager import NotificationManager


_PROJECT_ROOT: str = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ===================================================================
# ۱. اسکرول‌اریای باریک بدون اسکرول‌بار ویژه داک آیکون افزونه‌ها
# ===================================================================

class _PluginDockScrollArea(QScrollArea):
    """کانتینر اسکرول‌پذیر عمودی باریک برای ناحیه داک آیکون افزونه‌های فعال (بالای چرخ‌دنده تنظیمات)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("pluginDockScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("background: transparent; border: none;")

    def wheelEvent(self, event: QWheelEvent) -> None:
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
# ۲. نوار عنوان سفارشی (Custom Title Bar)
# ===================================================================

class CustomTitleBar(QFrame):
    """نوار عنوان سفارشی پنجره با دکمه‌های کمینه، تمام‌صفحه/بازیابی و بستن و آیکون‌های SVG پویا."""

    def __init__(self, parent: "MainWindow") -> None:
        super().__init__(parent)
        self.parent_window = parent
        self._start_pos: Optional[QPoint] = None
        self.setObjectName("customTitleBar")
        self.setFixedHeight(45)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        right_spacer = QLabel()
        right_spacer.setFixedWidth(135)
        right_spacer.setStyleSheet("background: transparent;")

        self.title_label = QLabel("اتاق فرمان برنامه نویسی")
        self.title_label.setObjectName("title")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet("background: transparent;")

        self.btn_minimize = QPushButton()
        self.btn_maximize = QPushButton()
        self.btn_close = QPushButton()
        self.btn_close.setObjectName("closeBtn")

        self.update_icons("dark")

        layout.addWidget(right_spacer)
        layout.addWidget(self.title_label, stretch=1)

        for btn in (self.btn_minimize, self.btn_maximize, self.btn_close):
            if btn != self.btn_close:
                btn.setObjectName("windowControlBtn")
            btn.setFixedSize(46, 45)
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.CursorShape.ArrowCursor)
            layout.addWidget(btn)

        self.btn_close.clicked.connect(self.parent_window.close)
        self.btn_maximize.clicked.connect(self.toggle_maximize)
        self.btn_minimize.clicked.connect(self.parent_window.showMinimized)

    def update_icons(self, theme_mode: str) -> None:
        resolved_mode = storage.resolve_theme(theme_mode)
        self.icon_close = get_theme_icon("Close.svg", resolved_mode)
        self.icon_maximize = get_theme_icon("Fullscreen.svg", resolved_mode)
        self.icon_restore = get_theme_icon("Exit-Fullscreen.svg", resolved_mode)
        self.icon_minimize = get_theme_icon("Minimize.svg", resolved_mode)

        self.btn_close.setIcon(self.icon_close)
        self.btn_minimize.setIcon(self.icon_minimize)
        self.btn_maximize.setIcon(
            self.icon_restore if self.parent_window.isMaximized() else self.icon_maximize
        )

    def toggle_maximize(self) -> None:
        if self.parent_window.isMaximized():
            self.parent_window.showNormal()
            self.btn_maximize.setIcon(self.icon_maximize)
        else:
            self.parent_window.showMaximized()
            self.btn_maximize.setIcon(self.icon_restore)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and sys.platform != "win32":
            self._start_pos = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if sys.platform != "win32" and self._start_pos is not None:
            delta = event.globalPosition().toPoint() - self._start_pos
            self.parent_window.move(self.parent_window.pos() + delta)
            self._start_pos = event.globalPosition().toPoint()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if sys.platform != "win32":
            self._start_pos = None

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_maximize()


# ===================================================================
# ۳. پوسته پنجره اصلی برنامه (MainWindow Shell & Coordinator)
# ===================================================================

class MainWindow(QWidget):
    """پنجره اصلی نرم‌افزار CCR؛ هماهنگ‌کننده پوسته بصری و چهار کنترلر تخصصی."""

    ACTIVITY_BAR_WIDTH = 50
    DRAWER_MIN_WIDTH = 300
    DRAWER_MAX_WIDTH = 390
    DRAWER_WIDTH_RATIO = 0.21
    DRAWER_MAX_WINDOW_RATIO = 0.30
    DRAWER_CONTENT_MARGIN = 22

    def __init__(self, available_fonts: dict) -> None:
        super().__init__()
        self.available_fonts = available_fonts

        self.setWindowFlags(Qt.WindowType.Window)
        self.setWindowTitle("پیشنهاددهنده پروژه برنامه‌نویسی")
        self.resize(980, 720)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # وضعیت سایدبار و اسپلیتر
        self._last_sidebar_size: int = 250
        self._sidebar_user_collapsed: bool = False
        self._syncing_splitter: bool = False

        # وضعیت میزبان کشویی واحد سمت چپ
        self._active_drawer_key: Optional[str] = None
        self._drawer_is_open: bool = False
        self._drawer_is_closing: bool = False
        self._drawer_anim_group: Optional[QParallelAnimationGroup] = None
        self._drawer_anim_min: Optional[QPropertyAnimation] = None
        self._drawer_anim_max: Optional[QPropertyAnimation] = None
        self._drawer_anim_on_finished: Optional[Callable[[], None]] = None
        self._last_applied_effective_theme: Optional[str] = None

        # ساخت چهار کنترلر تخصصی با مالکیت شفاف و Parent=self
        self.integrations_controller = IntegrationsController(self)
        self.chat_controller = ChatController(self)
        self.sidebar_controller = SidebarController(self)
        self.export_controller = ExportController(self)

        # ساخت رابط کاربری، مقداردهی ورکر حافظه و اتصال سیگنال‌ها با حفظ ترتیب دقیق استارتاپ
        self._build_ui()
        self.tour_controller = TourController(self, self._build_tour_steps)
        self.tour_controller.tour_started.connect(lambda: self._set_tour_btn_active(True))
        self.tour_controller.tour_finished.connect(lambda: self._set_tour_btn_active(False))
        self.chat_controller.init_memory_sync_worker()
        self._connect_signals()
        self.chat_controller.sync_initial_states()

        # راه‌اندازی پیام شناور و سیستم نوتیفیکیشن پیش از لود افزونه‌ها
        self.toast = ToastNotification(self)
        self.notification_manager = NotificationManager(self)

        self._update_global_font()

        # تایمر هوشمند بررسی تغییر تم سیستمی/تطبیقی هر ۱ دقیقه
        self.theme_timer = QTimer(self)
        self.theme_timer.timeout.connect(self._check_dynamic_theme)
        self.theme_timer.start(60000)

        # ثبت میان‌برهای سراسری و بارگذاری افزونه‌های فعال
        self.integrations_controller.setup_shortcuts()
        self.integrations_controller.load_startup_plugins()

        # Bootstrapping غیرمسدودکننده حافظه و بررسی گزارش پس از آپدیت آفلاین
        QTimer.singleShot(2500, self.chat_controller.maybe_bootstrap_memory)
        QTimer.singleShot(400, self.integrations_controller.check_post_update_result)
        # اجرای خودکار راهنمای تعاملی شناور در اولین ورود کاربر
        QTimer.singleShot(900, self, lambda: self.start_tour(force=False))

    # ---------------------------------------------------------------
    # خواص سازگار با نسخه قبل و دسترسی‌های یکپارچه (Single Source of Truth)
    # ---------------------------------------------------------------

    @property
    def current_chat_id(self) -> Optional[str]:
        """منبع واحد حقیقت برای شناسه گفتگوی باز فعلی در کل برنامه."""
        if hasattr(self, "chat_panel") and self.chat_panel is not None:
            cid = getattr(self.chat_panel, "current_chat_id", "")
            if cid:
                return str(cid)
            curr = getattr(self.chat_panel, "current_chat", None)
            if isinstance(curr, dict) and curr.get("id"):
                return str(curr["id"])
        return None

    @property
    def plugin_manager(self):
        return self.integrations_controller.plugin_manager

    @property
    def markdown_exporter(self):
        return self.export_controller.markdown_exporter

    @property
    def shortcut_manager(self):
        return self.integrations_controller.shortcut_manager

    @property
    def search_shortcut(self):
        return self.integrations_controller.search_shortcut

    @property
    def _plugin_drawer_pages(self) -> Dict[str, QWidget]:
        return self.integrations_controller._plugin_drawer_pages

    @property
    def _plugin_dock_buttons(self) -> Dict[str, QPushButton]:
        return self.integrations_controller._plugin_dock_buttons

    @property
    def _app_root(self) -> Path:
        return self.integrations_controller.app_root

    @property
    def _is_updating(self) -> bool:
        return self.integrations_controller.is_updating

    @property
    def _update_launching_exit(self) -> bool:
        return self.integrations_controller.update_launching_exit

    @property
    def _memory_sync_worker(self):
        return self.chat_controller._memory_sync_worker

    def show_toast(self, message: str) -> None:
        """نمایش یکپارچه اعلان شناور (Toast) در صورت آماده بودن ویجت."""
        if message and hasattr(self, "toast") and self.toast is not None:
            self.toast.show_message(str(message))

    # ---------------------------------------------------------------
    # ساخت ساختار بصری پنجره، Activity Bar و میزبان کشویی واحد سمت چپ
    # ---------------------------------------------------------------

    def _build_activity_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("activityBar")
        bar.setFixedWidth(self.ACTIVITY_BAR_WIDTH)
        bar.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        bar.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        layout = QVBoxLayout(bar)
        layout.setContentsMargins(0, 12, 0, 16)
        layout.setSpacing(6)

        self.btn_assessment = QPushButton()
        self.btn_assessment.setObjectName("assessmentToggleBtn")
        self.btn_assessment.setProperty("active", "false")
        self.btn_assessment.setFixedSize(self.ACTIVITY_BAR_WIDTH, 46)
        self.btn_assessment.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_assessment.setIconSize(QSize(24, 24))
        self.btn_assessment.setToolTip("آزمون هوشمند تعیین سطح و کارنامه مهارتی")
        self.btn_assessment.clicked.connect(self._toggle_assessment_view)
        layout.addWidget(self.btn_assessment, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self.btn_plugins_manager = QPushButton()
        self.btn_plugins_manager.setObjectName("pluginsManagerBtn")
        self.btn_plugins_manager.setProperty("active", "false")
        self.btn_plugins_manager.setFixedSize(self.ACTIVITY_BAR_WIDTH, 46)
        self.btn_plugins_manager.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plugins_manager.setIconSize(QSize(22, 22))
        self.btn_plugins_manager.setToolTip("مدیریت و نصب افزونه‌های پایتونی (.zip)")
        self.btn_plugins_manager.clicked.connect(lambda: self.toggle_left_drawer("plugins"))
        layout.addWidget(self.btn_plugins_manager, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self.update_nav_btn = QPushButton()
        self.update_nav_btn.setObjectName("updateNavBtn")
        self.update_nav_btn.setProperty("active", "false")
        self.update_nav_btn.setFixedSize(self.ACTIVITY_BAR_WIDTH, 46)
        self.update_nav_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_nav_btn.setIconSize(QSize(22, 22))
        self.update_nav_btn.setToolTip("به‌روزرسانی برنامه با فایل فشرده (.zip)")
        self.update_nav_btn.clicked.connect(lambda: self.toggle_left_drawer("update"))
        layout.addWidget(self.update_nav_btn, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self.plugin_dock_scroll = _PluginDockScrollArea(bar)
        self.plugin_dock_scroll.setFixedWidth(self.ACTIVITY_BAR_WIDTH)
        self.plugin_dock_scroll.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

        self.plugin_dock_container = QWidget()
        self.plugin_dock_container.setObjectName("pluginDockContainer")
        self.plugin_dock_container.setStyleSheet("background: transparent;")
        self.plugin_dock_layout = QVBoxLayout(self.plugin_dock_container)
        self.plugin_dock_layout.setContentsMargins(0, 8, 0, 6)
        self.plugin_dock_layout.setSpacing(6)

        self.activity_bar_spacer = QSpacerItem(
            0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding
        )
        self.plugin_dock_layout.addItem(self.activity_bar_spacer)

        self.plugin_dock_scroll.setWidget(self.plugin_dock_container)
        layout.addWidget(self.plugin_dock_scroll, stretch=1)

        self.btn_tour_help = QPushButton()
        self.btn_tour_help.setObjectName("tourHelpBtn")
        self.btn_tour_help.setProperty("active", "false")
        self.btn_tour_help.setFixedSize(self.ACTIVITY_BAR_WIDTH, 44)
        self.btn_tour_help.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tour_help.setIconSize(QSize(22, 22))
        self.btn_tour_help.setToolTip("راهنمای تعاملی برنامه (F1)")
        self.btn_tour_help.clicked.connect(lambda: self.start_tour(force=True))
        layout.addWidget(self.btn_tour_help, alignment=Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)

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

        # صفحه ۰: پنل تنظیمات تعبیه‌شده درون میزبان کشویی واحد (سیگنال close_requested در IntegrationsController متصل می‌شود)
        self.settings_drawer = SettingsDrawer(self.available_fonts)
        self.settings_panel = self.settings_drawer

        # صفحه ۱: پنل مدیریت افزونه‌ها
        self.plugins_panel = PluginsPanel(self.plugin_manager)

        # صفحه ۲: پنل به‌روزرسانی آفلاین برنامه
        self.update_panel = UpdatePanel(
            app_root=self._app_root,
            current_version=get_current_app_version(),
        )

        self.left_drawer_stack.addWidget(self.settings_drawer)
        self.left_drawer_stack.addWidget(self.plugins_panel)
        self.left_drawer_stack.addWidget(self.update_panel)

        host_layout.addWidget(self.left_drawer_stack)
        return host

    def _build_ui(self) -> None:
        self.main_container = QFrame(self)
        self.main_container.setObjectName("mainContainer")
        self.main_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(0, 0, 0, 0)
        self._outer_layout.addWidget(self.main_container)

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

        self.sidebar_toggle_btn = QPushButton()
        self.sidebar_toggle_btn.setObjectName("sidebarToggleBtn")
        self.sidebar_toggle_btn.setFixedWidth(6)
        self.sidebar_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_toggle_btn.hide()
        self.sidebar_toggle_btn.clicked.connect(self._restore_sidebar)
        content_layout.addWidget(self.sidebar_toggle_btn)

        self.sidebar = SidebarWidget()
        self.sidebar_panel = self.sidebar
        sidebar_wrapper = QWidget()
        sidebar_wrapper.setMinimumWidth(0)
        sidebar_layout = QVBoxLayout(sidebar_wrapper)
        sidebar_layout.setContentsMargins(0, 10, 20, 15)
        sidebar_layout.addWidget(self.sidebar)

        self.chat_panel = ChatWidget()
        self.chat_wrapper = QWidget()
        self.chat_wrapper.setMinimumWidth(0)
        self.chat_wrapper.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        chat_layout = QVBoxLayout(self.chat_wrapper)
        chat_layout.setContentsMargins(20, 10, 20, 15)
        chat_layout.addWidget(self.chat_panel)

        self.assessment_panel = AssessmentPanel()
        self.assessment_panel.setMinimumWidth(0)
        self.assessment_panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)

        self.central_stack = QStackedWidget()
        self.central_stack.setObjectName("centralWorkspaceStack")
        self.central_stack.setMinimumWidth(300)
        self.central_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.central_stack.addWidget(self.chat_wrapper)
        self.central_stack.addWidget(self.assessment_panel)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("mainSplitter")
        self.splitter.setHandleWidth(6)
        self.splitter.addWidget(sidebar_wrapper)
        self.splitter.addWidget(self.central_stack)
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setSizes([self._last_sidebar_size, 730])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        content_layout.addWidget(self.splitter, stretch=1)

        self.left_drawer_host = self._build_left_drawer_host()
        self.activity_bar = self._build_activity_bar()

        body_layout.addWidget(content_widget, stretch=1)
        body_layout.addWidget(self.left_drawer_host, stretch=0)
        body_layout.addWidget(self.activity_bar, stretch=0)

        container_layout.addWidget(body_widget, stretch=1)

    def _connect_signals(self) -> None:
        self.sidebar_controller.connect_signals()
        self.chat_controller.connect_signals()
        self.export_controller.connect_signals()
        self.integrations_controller.connect_signals()
        if hasattr(self.settings_drawer, "tour_requested"):
            self.settings_drawer.tour_requested.connect(lambda: self.start_tour(force=True))
        self.splitter.splitterMoved.connect(self._on_splitter_moved)

    # ---------------------------------------------------------------
    # راهنمای تعاملی شناور ۷ مرحله‌ای (Floating Callout Tour)
    # ---------------------------------------------------------------

    def _set_tour_btn_active(self, active: bool) -> None:
        if hasattr(self, "btn_tour_help"):
            val = "true" if active else "false"
            if self.btn_tour_help.property("active") != val:
                self.btn_tour_help.setProperty("active", val)
                self.btn_tour_help.style().unpolish(self.btn_tour_help)
                self.btn_tour_help.style().polish(self.btn_tour_help)

    def _build_tour_steps(self) -> List[TourStep]:
        """تعریف ۱۲ مرحله کامل راهنمای تعاملی شناور (سایدبار، فضای گفتگو و نوار Activity Bar)."""

        def _ensure_sidebar_open() -> None:
            if hasattr(self, "splitter") and (
                self._sidebar_user_collapsed or self.splitter.sizes()[0] == 0
            ):
                self._restore_sidebar()

        def _ensure_chat_view() -> None:
            if (
                hasattr(self, "central_stack")
                and self.central_stack.currentWidget() != self.chat_wrapper
            ):
                self._show_chat_view()

        return [
            TourStep(
                step_id="new_chat",
                target_getter=lambda: self.sidebar.new_chat_btn,
                title="شروع گفتگوی جدید",
                description=(
                    "برای شروع یک مکالمه تازه روی این دکمه کلیک کنید؛ "
                    "تمام گفتگوهای قبلی شما به‌صورت خودکار در تاریخچه ذخیره می‌مانند."
                ),
                preferred_side="left",
                before_show=_ensure_sidebar_open,
            ),
            TourStep(
                step_id="search_chats",
                target_getter=lambda: self.sidebar.btn_search,
                title="جستجوی پیشرفته (Ctrl+K)",
                description=(
                    "با این دکمه یا میان‌بر Ctrl+K می‌توانید در عنوان و متن تمام گفتگوها "
                    "با فیلتر زبان، موضوع و دامنه جستجو کنید."
                ),
                preferred_side="left",
                before_show=_ensure_sidebar_open,
            ),
            TourStep(
                step_id="sort_lang",
                target_getter=lambda: self.sidebar.btn_sort_lang,
                title="مرتب‌سازی بر اساس زبان",
                description=(
                    "گفتگوها را بر پایه زبان برنامه‌نویسی هر چت مرتب می‌کند؛ "
                    "گفتگوهای پین‌شده در تمام حالت‌ها در بالای فهرست باقی می‌مانند."
                ),
                preferred_side="left",
                before_show=_ensure_sidebar_open,
            ),
            TourStep(
                step_id="sort_color",
                target_getter=lambda: self.sidebar.btn_sort_color,
                title="مرتب‌سازی بر اساس موضوع و رنگ",
                description=(
                    "گفتگوها را بر اساس رنگ موضوع پروژه (بازی‌سازی، وب، هوش مصنوعی و...) "
                    "گروه‌بندی می‌کند تا پروژه‌های هم‌موضوع کنار هم قرار بگیرند."
                ),
                preferred_side="left",
                before_show=_ensure_sidebar_open,
            ),
            TourStep(
                step_id="sort_time",
                target_getter=lambda: self.sidebar.btn_sort_time,
                title="مرتب‌سازی بر اساس زمان",
                description=(
                    "فهرست گفتگوها را بر اساس جدیدترین فعالیت مرتب می‌کند؛ "
                    "با کلیک مجدد روی همین دکمه جهت مرتب‌سازی (نزولی/صعودی) معکوس می‌شود."
                ),
                preferred_side="left",
                before_show=_ensure_sidebar_open,
            ),
            TourStep(
                step_id="history_list",
                target_getter=lambda: self.sidebar.history_list,
                title="پنل گفتگوهای قبلی و منطق رنگ‌بندی",
                description=(
                    "از اینجا به تمام مکالمات قبلی دسترسی دارید و با کلیک راست یا دکمه ⋮ روی هر کارت "
                    "می‌توانید آن را پین، تغییر نام یا حذف کنید. نوار عمودی رنگی در لبه راست هر کارت، "
                    "موضوع پروژه را نشان می‌دهد که پس از اولین پاسخ به‌صورت خودکار توسط هوش مصنوعی "
                    "تشخیص داده می‌شود و از گزینه «تغییر موضوع و رنگ» نیز قابل ویرایش دستی است."
                ),
                preferred_side="left",
                before_show=_ensure_sidebar_open,
            ),
            TourStep(
                step_id="chat_header",
                target_getter=lambda: self.chat_panel.header_bar,
                title="انتخاب زبان و مدل هوش مصنوعی",
                description=(
                    "پیش از شروع هر گفتگوی جدید، زبان برنامه‌نویسی و مدل هوش مصنوعی پاسخ‌گو "
                    "را از این نوار انتخاب کنید."
                ),
                preferred_side="bottom",
                before_show=_ensure_chat_view,
            ),
            TourStep(
                step_id="chat_input",
                target_getter=lambda: self.chat_panel.input_bar,
                title="کادر پیام، منوی + و بزرگ‌نمایی",
                description=(
                    "پیام خود را اینجا بنویسید؛ از دکمه + برای پیوست فایل/تصویر، کنترل حافظه میان‌چتی "
                    "و نتایج آزمون استفاده کنید و در متن‌های چندخطی با دکمه بزرگ‌نمایی کادر را بازتر کنید."
                ),
                preferred_side="top",
                before_show=_ensure_chat_view,
            ),
            TourStep(
                step_id="assessment",
                target_getter=lambda: self.btn_assessment,
                title="آزمون تعیین سطح ۵ مرحله‌ای",
                description=(
                    "مهارت خود در زبان‌ها و ابزارهای توسعه را ارزیابی کنید تا سطح دشواری "
                    "پروژه‌های پیشنهادی به‌صورت خودکار با دانش واقعی شما تنظیم شود."
                ),
                preferred_side="right",
                before_show=None,
            ),
            TourStep(
                step_id="plugins",
                target_getter=lambda: self.btn_plugins_manager,
                title="مدیریت و ساخت افزونه‌ها",
                description=(
                    "افزونه‌های پایتونی .zip را نصب، فعال یا غیرفعال کنید و از بخش "
                    "«ساخت افزونه با AI» پرامپت استاندارد برای تولید افزونه جدید بسازید."
                ),
                preferred_side="right",
                before_show=None,
            ),
            TourStep(
                step_id="app_update",
                target_getter=lambda: self.update_nav_btn,
                title="به‌روزرسانی آفلاین برنامه",
                description=(
                    "نسخه جدید نرم‌افزار را از طریق بسته .zip نصب کنید؛ پشتیبان‌گیری خودکار انجام شده "
                    "و تمام گفتگوها، حافظه، تنظیمات و افزونه‌ها حفظ می‌شوند."
                ),
                preferred_side="right",
                before_show=None,
            ),
            TourStep(
                step_id="settings",
                target_getter=lambda: self.btn_settings_toggle,
                title="تنظیمات و اجرای مجدد آموزش",
                description=(
                    "تم، رنگ، فونت، حافظه میان‌چتی و کلیدهای API را از اینجا مدیریت کنید؛ "
                    "هر زمان خواستید این راهنما را دوباره ببینید، روی آیکون ? کلیک کنید یا کلید F1 را بزنید."
                ),
                preferred_side="right",
                before_show=None,
            ),
        ]

    def start_tour(self, force: bool = True) -> bool:
        """آغاز یا بازپخش راهنمای تعاملی شناور ۱۲ مرحله‌ای."""
        if hasattr(self, "tour_controller") and self.tour_controller is not None:
            return self.tour_controller.start(force=force)
        return False

    # ---------------------------------------------------------------
    # مدیریت میزبان کشویی سمت چپ، نمای آزمون و اسپلیتر سایدبار
    # ---------------------------------------------------------------

    def _compute_left_drawer_target_width(self, parent_width: Optional[int] = None) -> int:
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
        max_allowed_width = max(
            self.DRAWER_MIN_WIDTH,
            min(int(safe_parent_w * self.DRAWER_MAX_WINDOW_RATIO), self.DRAWER_MAX_WIDTH),
        )
        preferred_width = int(safe_parent_w * self.DRAWER_WIDTH_RATIO)
        target_width = min(max(content_min_width, preferred_width), max_allowed_width)
        return max(self.DRAWER_MIN_WIDTH, int(target_width))

    def is_left_drawer_open(self, panel_key: Optional[str] = None) -> bool:
        if not (self._drawer_is_open and not self._drawer_is_closing):
            return False
        if panel_key is not None:
            return self._active_drawer_key == panel_key
        return True

    def _ensure_left_drawer_animation(self) -> QParallelAnimationGroup:
        """ساخت یک‌باره و قابل استفاده مجدد گروه انیمیشن کشوی سمت چپ برای جلوگیری از نشت حافظه."""
        if self._drawer_anim_group is not None:
            return self._drawer_anim_group

        group = QParallelAnimationGroup(self)
        anim_min = QPropertyAnimation(self.left_drawer_host, b"minimumWidth", group)
        anim_max = QPropertyAnimation(self.left_drawer_host, b"maximumWidth", group)

        for anim in (anim_min, anim_max):
            anim.setDuration(240)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        anim_max.valueChanged.connect(self._on_settings_width_changed)
        group.addAnimation(anim_min)
        group.addAnimation(anim_max)
        group.finished.connect(self._on_left_drawer_anim_finished)

        self._drawer_anim_group = group
        self._drawer_anim_min = anim_min
        self._drawer_anim_max = anim_max
        return group

    def _on_left_drawer_anim_finished(self) -> None:
        """اجرای ایمن و مقاوم در برابر Re-entrancy کال‌بک پایان انیمیشن کشوی سمت چپ."""
        callback = self._drawer_anim_on_finished
        self._drawer_anim_on_finished = None
        if callback is not None:
            callback()

    def _stop_left_drawer_animation(self) -> None:
        """توقف ایمن انیمیشن در حال اجرا و ابطال کال‌بک معلق بدون حذف و بازسازی گروه انیمیشن."""
        self._drawer_anim_on_finished = None
        if self._drawer_anim_group is not None:
            try:
                if self._drawer_anim_group.state() == QParallelAnimationGroup.State.Running:
                    self._drawer_anim_group.stop()
            except RuntimeError:
                self._drawer_anim_group = None
                self._drawer_anim_min = None
                self._drawer_anim_max = None

    def _run_left_drawer_animation(
        self,
        start_w: int,
        target_w: int,
        on_finished: Optional[Callable[[], None]] = None,
    ) -> None:
        self._stop_left_drawer_animation()
        group = self._ensure_left_drawer_animation()

        start_val = int(start_w)
        end_val = int(target_w)
        if self._drawer_anim_min is not None:
            self._drawer_anim_min.setStartValue(start_val)
            self._drawer_anim_min.setEndValue(end_val)
        if self._drawer_anim_max is not None:
            self._drawer_anim_max.setStartValue(start_val)
            self._drawer_anim_max.setEndValue(end_val)

        self._drawer_anim_on_finished = on_finished
        group.start()

    def _resolve_drawer_page(self, panel_key: str) -> Optional[QWidget]:
        if panel_key == "settings":
            return self.settings_drawer
        if panel_key == "plugins":
            return self.plugins_panel
        if panel_key == "update":
            return self.update_panel
        if panel_key.startswith("plugin:"):
            pid = panel_key.split(":", 1)[1]
            return self.integrations_controller.get_plugin_drawer_page(pid)
        return None

    def _update_activity_bar_active_states(self) -> None:
        active_key = self._active_drawer_key if self._drawer_is_open else None

        nav_buttons = (
            ("plugins", getattr(self, "btn_plugins_manager", None)),
            ("update", getattr(self, "update_nav_btn", None)),
            ("settings", getattr(self, "btn_settings_toggle", None)),
        )
        for key, btn in nav_buttons:
            if btn is not None:
                is_active = "true" if active_key == key else "false"
                if btn.property("active") != is_active:
                    btn.setProperty("active", is_active)
                    btn.style().unpolish(btn)
                    btn.style().polish(btn)

        for pid, btn in self._plugin_dock_buttons.items():
            if btn is not None:
                is_active = "true" if active_key == f"plugin:{pid}" else "false"
                if btn.property("active") != is_active:
                    btn.setProperty("active", is_active)
                    btn.style().unpolish(btn)
                    btn.style().polish(btn)

    def open_left_drawer(self, panel_key: str, parent_width: Optional[int] = None) -> None:
        if self._is_updating:
            return

        target_page = self._resolve_drawer_page(panel_key)
        if target_page is None:
            return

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
            self._sync_left_drawer_width(parent_width or self.width())
            return

        start_w = max(0, self.left_drawer_host.width())
        self._run_left_drawer_animation(
            start_w,
            target_w,
            on_finished=lambda: self._on_settings_drawer_toggled(True),
        )

    def close_left_drawer(self) -> None:
        if self._is_updating:
            return
        if not self._drawer_is_open and not self._drawer_is_closing and self.left_drawer_host.width() == 0:
            return

        self._drawer_is_closing = True
        self._drawer_is_open = False
        self._active_drawer_key = None
        self._update_activity_bar_active_states()

        start_w = max(0, self.left_drawer_host.width())

        def _on_close_done() -> None:
            self._drawer_is_closing = False
            self.left_drawer_host.setMinimumWidth(0)
            self.left_drawer_host.setMaximumWidth(0)
            self.left_drawer_host.hide()
            self._on_settings_drawer_toggled(False)

        self._run_left_drawer_animation(start_w, 0, on_finished=_on_close_done)

    def toggle_left_drawer(self, panel_key: str) -> None:
        if self._is_updating:
            return
        if self.is_left_drawer_open(panel_key):
            self.close_left_drawer()
        else:
            self.open_left_drawer(panel_key, parent_width=self.width())

    def _sync_left_drawer_width(self, parent_width: int) -> None:
        if not self.is_left_drawer_open():
            return
        self._stop_left_drawer_animation()
        target_w = self._compute_left_drawer_target_width(parent_width)
        self.left_drawer_host.setMinimumWidth(target_w)
        self.left_drawer_host.setMaximumWidth(target_w)
        self._preserve_sidebar_width()

    def _on_settings_open_requested(self) -> None:
        self.open_left_drawer("settings", parent_width=self.width())

    def _preserve_sidebar_width(self) -> None:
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
        self._preserve_sidebar_width()

    def _on_settings_drawer_toggled(self, _is_open: bool) -> None:
        QTimer.singleShot(0, self._preserve_sidebar_width)

    def _on_splitter_moved(self, _pos: int, _index: int) -> None:
        if self._syncing_splitter:
            return
        sizes = self.splitter.sizes()
        is_collapsed = sizes[0] == 0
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

        if hasattr(self, "tour_controller") and self.tour_controller is not None:
            self.tour_controller.reposition()

    def _restore_sidebar(self) -> None:
        self._sidebar_user_collapsed = False
        self.sidebar_toggle_btn.hide()
        self.splitter.setHandleWidth(6)

        restore_size = max(100, int(getattr(self, "_last_sidebar_size", 250)))
        if restore_size < 100:
            restore_size = 250

        total_width = sum(self.splitter.sizes())
        if total_width < restore_size:
            restore_size = total_width // 3

        self._syncing_splitter = True
        try:
            self.splitter.setSizes([restore_size, total_width - restore_size])
        finally:
            self._syncing_splitter = False

        if hasattr(self, "tour_controller") and self.tour_controller is not None:
            QTimer.singleShot(0, self, self.tour_controller.reposition)

    def _toggle_assessment_view(self) -> None:
        if self.central_stack.currentWidget() == self.assessment_panel:
            self._show_chat_view()
        else:
            self._show_assessment_view()

    def _set_assessment_btn_active(self, active: bool) -> None:
        if hasattr(self, "btn_assessment"):
            self.btn_assessment.setProperty("active", "true" if active else "false")
            self.btn_assessment.style().unpolish(self.btn_assessment)
            self.btn_assessment.style().polish(self.btn_assessment)
        if hasattr(self, "settings_drawer"):
            self.settings_drawer.set_assessment_active(active)

    def _show_assessment_view(self) -> None:
        self.central_stack.setCurrentWidget(self.assessment_panel)
        self._set_assessment_btn_active(True)

    def _show_chat_view(self) -> None:
        self.central_stack.setCurrentWidget(self.chat_wrapper)
        self._set_assessment_btn_active(False)

    # ---------------------------------------------------------------
    # متدهای Delegation سازگار با نسخه قبل و ShortcutManager / PluginAPI
    # ---------------------------------------------------------------

    def get_effective_include_memory(self) -> bool:
        return self.chat_controller.get_effective_include_memory()

    def _on_new_chat_requested(self) -> None:
        self.sidebar_controller.on_new_chat_requested()

    def _on_sidebar_chat_selected(self, chat_dict: dict) -> None:
        self.sidebar_controller.on_sidebar_chat_selected(chat_dict)

    def _on_chat_deleted(self, deleted_chat_id: str) -> None:
        self.sidebar_controller.on_chat_deleted(deleted_chat_id)

    def _on_toggle_chat_pin(self, chat_id: str) -> None:
        self.sidebar_controller.on_toggle_chat_pin(chat_id)

    def _open_search_dialog(self) -> None:
        self.sidebar_controller.open_search_dialog()

    def _navigate_to_searched_chat(self, chat_id: Any) -> None:
        self.sidebar_controller.navigate_to_searched_chat(chat_id)

    def _on_edit_message_requested(self, message_id: int, new_text: str) -> None:
        self.chat_controller.on_edit_message_requested(message_id, new_text)

    def _on_export_markdown_requested(self, msg_idx: int) -> None:
        self.export_controller.on_export_markdown_requested(msg_idx)

    def _on_export_dir_changed(self, dir_path: str) -> None:
        self.export_controller.on_export_dir_changed(dir_path)

    # ---------------------------------------------------------------
    # اعمال یکپارچه تم، فونت، آیکون‌ها و رویدادهای بومی پنجره
    # ---------------------------------------------------------------

    def _check_dynamic_theme(self) -> None:
        try:
            raw_mode, _ = storage.get_theme_settings()
            if raw_mode not in ("adaptive", "system"):
                return
            effective_theme, _ = storage.get_effective_theme_settings()
            if effective_theme != self._last_applied_effective_theme:
                self._update_global_font()
        except Exception:
            traceback.print_exc()

    def _get_current_font_settings(self) -> tuple[str, int]:
        actual_font_name, slider_val = storage.get_ui_font()
        px_size = 8 + (slider_val * 2)
        return actual_font_name, px_size

    def _update_global_font(self) -> None:
        actual_font_name, px_size = self._get_current_font_settings()
        pt_size = max(9, px_size - 3)

        custom_font = create_valid_app_font(actual_font_name, pt_size)
        app = QApplication.instance()
        if app:
            app.setFont(custom_font)
        self.setFont(custom_font)
        self._apply_styles(actual_font_name, px_size, custom_font)

    def _update_activity_bar_icons(self, theme_mode: str, accent_hex: str) -> None:
        resolved_mode = storage.resolve_theme(theme_mode)
        if hasattr(self, "btn_assessment"):
            self.btn_assessment.setIcon(get_theme_icon("assessment.svg", resolved_mode))
        if hasattr(self, "btn_plugins_manager"):
            self.btn_plugins_manager.setIcon(get_plugins_manager_icon(_PROJECT_ROOT, resolved_mode))
        if hasattr(self, "update_nav_btn"):
            self.update_nav_btn.setIcon(get_update_nav_icon(_PROJECT_ROOT, resolved_mode))
        if hasattr(self, "btn_tour_help"):
            self.btn_tour_help.setIcon(get_tour_help_icon(_PROJECT_ROOT, resolved_mode))
        if hasattr(self, "btn_settings_toggle"):
            self.btn_settings_toggle.setIcon(get_theme_icon("Settings.svg", resolved_mode))
        self.integrations_controller.update_plugin_dock_icons(accent_hex)

    def _apply_styles(self, font_family: str, px_size: int, base_font: Optional[QFont] = None) -> None:
        actual_theme, accent_color = storage.get_effective_theme_settings()
        self._last_applied_effective_theme = actual_theme
        ac = ACCENTS.get(accent_color, ACCENTS["red"])

        self.title_bar.update_icons(actual_theme)
        if hasattr(self, "sidebar"):
            self.sidebar.update_icons(actual_theme)
        self._update_activity_bar_icons(actual_theme, ac["base"])

        full_qss = build_main_window_full_stylesheet(font_family, px_size, actual_theme, accent_color)
        self.setStyleSheet(full_qss)

        if base_font is not None:
            for combo in self.findChildren(QComboBox):
                combo.setFont(base_font)
                if combo.view():
                    combo.view().setFont(base_font)

        if self.is_left_drawer_open():
            self._sync_left_drawer_width(self.width())

        if hasattr(self, "chat_panel"):
            self.chat_panel.reload_chat_settings()
        if hasattr(self, "assessment_panel"):
            self.assessment_panel.reload_theme()
        if hasattr(self, "settings_drawer"):
            self.settings_drawer.apply_theme()
        if hasattr(self, "plugins_panel"):
            self.plugins_panel.reload_theme()
        if hasattr(self, "update_panel"):
            self.update_panel.apply_theme()
        if hasattr(self, "tour_controller") and self.tour_controller is not None:
            self.tour_controller.apply_theme()

        self.integrations_controller.notify_plugins_theme_changed()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.is_left_drawer_open():
            self._sync_left_drawer_width(self.width())
        self._preserve_sidebar_width()

    def _get_windows_maximized_margin(self) -> int:
        """
        محاسبه دقیق حاشیه جبرانی (در مقیاس پیکسل منطقی Qt) برای جلوگیری از بریدگی ~۸ پیکسلی
        لبه‌های پنجره در حالت Maximized روی ویندوز هنگام حذف قاب استاندارد در WM_NCCALCSIZE.
        """
        if sys.platform != "win32":
            return 0
        try:
            windll = getattr(ctypes, "windll", None)
            if windll is None:
                return 8
            user32 = windll.user32
            # SM_CXSIZEFRAME (32) + SM_CXPADDEDBORDER (92)
            physical_px = int(user32.GetSystemMetrics(32)) + int(user32.GetSystemMetrics(92))
            if physical_px <= 0:
                physical_px = 8
            dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))
            return max(4, min(16, int(round(physical_px / dpr))))
        except Exception:
            return 8

    def _sync_maximized_frame_margins(self) -> None:
        """اعمال یا حذف حاشیه جبرانی قاب پنجره متناسب با وضعیت Maximized در ویندوز."""
        if not hasattr(self, "_outer_layout") or self._outer_layout is None:
            return
        if sys.platform == "win32" and self.isMaximized():
            m = self._get_windows_maximized_margin()
            self._outer_layout.setContentsMargins(m, m, m, m)
        else:
            self._outer_layout.setContentsMargins(0, 0, 0, 0)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_maximized_frame_margins()
            if hasattr(self, "title_bar"):
                actual_theme, _ = storage.get_effective_theme_settings()
                self.title_bar.update_icons(actual_theme)
        super().changeEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_maximized_frame_margins()

    def nativeEvent(self, eventType, message):
        """حفظ هویت پنجره بومی ویندوز (Snap Assist، جابه‌جایی با هدر سفارشی و تغییر اندازه لبه‌ها)."""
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
                            return True, 13
                        if top and right:
                            return True, 14
                        if bottom and left:
                            return True, 16
                        if bottom and right:
                            return True, 17
                        if left:
                            return True, 10
                        if right:
                            return True, 11
                        if top:
                            return True, 12
                        if bottom:
                            return True, 15

                    if hasattr(self, "title_bar"):
                        tb_pos = self.title_bar.mapFrom(self, local_pos)
                        if self.title_bar.rect().contains(tb_pos):
                            child = self.title_bar.childAt(tb_pos)
                            if not isinstance(child, QPushButton):
                                return True, 2
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    def closeEvent(self, event: QCloseEvent) -> None:
        """خروج ایمن با فراخوانی منظم `shutdown()` هر چهار کنترلر جهت رفع قطعی هشدارهای QThread."""
        if self._is_updating and not self._update_launching_exit:
            event.ignore()
            return

        if self._update_launching_exit:
            if hasattr(self, "tour_controller") and self.tour_controller is not None:
                self.tour_controller.stop(mark_completed=False)
            self._stop_left_drawer_animation()
            self.integrations_controller.shutdown(is_update_exit=True)
            super().closeEvent(event)
            return

        try:
            if hasattr(self, "tour_controller") and self.tour_controller is not None:
                self.tour_controller.stop(mark_completed=False)
            if hasattr(self, "theme_timer") and self.theme_timer.isActive():
                self.theme_timer.stop()
            self._stop_left_drawer_animation()

            self.export_controller.shutdown()
            self.chat_controller.shutdown()
            self.sidebar_controller.shutdown()
            self.integrations_controller.shutdown(is_update_exit=False)

            storage.cleanup_empty_chats()
        except Exception:
            pass
        super().closeEvent(event)


__all__ = [
    "CustomTitleBar",
    "MainWindow",
]