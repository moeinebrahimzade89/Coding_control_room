"""
لایه رابط کاربری (Presentation Layer) - کنترلر یکپارچه‌سازی‌ها، افزونه‌ها، تنظیمات، آزمون و آپدیتر
(مسیر: ui/main_window/integrations_controller.py)

مسئولیت‌ها:
۱. مدیریت قلاب خطای سراسری با ایزولاسیون خودکار استثناهای افزونه‌ها (`install_global_exception_hook`).
۲. مالکیت `PluginManager`، تزریق کال‌بک‌های امن `PluginContext`، ساخت صفحات کشویی افزونه‌ها
   (`_plugin_drawer_pages`) و داک آیکون‌های سبز سمت چپ (`_plugin_dock_buttons`).
۳. اتصال و هماهنگی پنل‌های `PluginsPanel`، `SettingsDrawer`، `AssessmentPanel`، `UpdatePanel`
   و میان‌برهای سراسری (`ShortcutManager` و `Ctrl+K`) همراه با مسیر سبک تغییر فونت محیط گفتگو.
۴. اجرای توالی ایمن ۸ مرحله‌ای به‌روزرسانی آفلاین (`on_update_apply_requested`)،
   بررسی نتیجه پس از ری‌استارت (`check_post_update_result`) و توقف ایمن پنل آزمون و افزونه‌ها در `shutdown()`.
"""

from __future__ import annotations

import shutil
import sys
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Optional

from PySide6.QtCore import QObject, QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core import api_client
from core.api_client import init_clients
from core.plugin_manager import PluginManager, PluginRecord
from core.updater import (
    consume_update_result,
    create_user_data_backup,
    get_app_root,
    get_current_app_version,
    inspect_update_zip,
    launch_detached_updater,
    stage_update_package,
)
from data import storage
from ui.main_window.styles import get_plugin_theme_tokens
from ui.plugins_panel import load_plugin_record_icon
from utils.shortcut_manager import ShortcutManager

if TYPE_CHECKING:
    from ui.main_window.window import MainWindow


# ===================================================================
# ۱. قلاب خطای سراسری با ایزولاسیون افزونه‌ها (مستقل از main.py جهت جلوگیری از چرخه ایمپورت)
# ===================================================================

_ACTIVE_PLUGIN_MANAGER: Optional[PluginManager] = None


def set_global_plugin_manager(manager: Optional[PluginManager]) -> None:
    """ثبت یا حذف رفرنس فعال `PluginManager` برای رهگیری استثناهای مدیریت‌نشده در `sys.excepthook`."""
    global _ACTIVE_PLUGIN_MANAGER
    _ACTIVE_PLUGIN_MANAGER = manager


def install_global_exception_hook() -> None:
    """
    نصب قلاب سراسری خطا (Global Exception Hook) با لایه ایزولاسیون افزونه‌ها:
    ۱. ابتدا بررسی می‌کند آیا استثنای مدیریت‌نشده متعلق به یک افزونه پایتونی است؛ در صورت تعلق،
       `PluginManager` آن افزونه را بلافاصله قرنطینه کرده و هسته CCR را محافظت می‌کند.
    ۲. در غیر این صورت، استثنا را لاگ کرده و مانع بسته شدن ناگهانی برنامه می‌شود.
    """
    def _excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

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


# ===================================================================
# ۲. کنترلر یکپارچه‌سازی‌ها (Plugins, Settings, Assessment, Updater, Shortcuts)
# ===================================================================

class IntegrationsController(QObject):
    """کنترلر تخصصی مدیریت افزونه‌ها، پنل‌های جانبی، تنظیمات سراسری، آپدیت آفلاین و میان‌برها."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window)
        self.window = window

        self._app_root: Path = get_app_root()
        self._is_updating: bool = False
        self._update_launching_exit: bool = False

        # نگاشت صفحات کشویی و دکمه‌های داک افزونه‌های فعال دارای sidebar_panel
        self._plugin_drawer_pages: Dict[str, QWidget] = {}
        self._plugin_hosted_widgets: Dict[str, QWidget] = {}
        self._plugin_dock_buttons: Dict[str, QPushButton] = {}

        self.shortcut_manager: Optional[ShortcutManager] = None
        self.search_shortcut: Optional[QShortcut] = None

        # ساخت موتور مرکزی مدیریت افزونه‌های پایتونی با کال‌بک‌های امن PluginContext
        self.plugin_manager = PluginManager(
            get_theme_tokens_cb=self.get_plugin_theme_tokens,
            insert_chat_input_cb=self.insert_text_into_chat_input,
            notify_cb=self.on_plugin_notify,
            parent=self,
        )
        set_global_plugin_manager(self.plugin_manager)
        if hasattr(api_client, "set_active_plugin_manager"):
            api_client.set_active_plugin_manager(self.plugin_manager)

    @property
    def app_root(self) -> Path:
        return self._app_root

    @property
    def is_updating(self) -> bool:
        return self._is_updating

    @property
    def update_launching_exit(self) -> bool:
        return self._update_launching_exit

    def connect_signals(self) -> None:
        """اتصال سیگنال‌های موتور افزونه‌ها، پنل مدیریت افزونه‌ها، آپدیتر، تنظیمات و آزمون."""
        self.plugin_manager.plugins_changed.connect(self.on_plugins_changed)
        self.plugin_manager.plugin_error_occurred.connect(self.on_plugin_error_occurred)

        # اتصال رفرنس PluginManager به ChatPanel جهت عبور به لایه API و هوک‌های گفتگو
        if hasattr(self.window.chat_panel, "set_plugin_manager"):
            self.window.chat_panel.set_plugin_manager(self.plugin_manager)
        else:
            self.window.chat_panel.plugin_manager = self.plugin_manager

        # پنل مدیریت افزونه‌ها
        self.window.plugins_panel.close_requested.connect(self.window.close_left_drawer)
        self.window.plugins_panel.open_plugin_panel_requested.connect(
            lambda pid: self.window.open_left_drawer(f"plugin:{pid}", parent_width=self.window.width())
        )
        self.window.plugins_panel.status_message.connect(self.on_plugins_panel_status_message)

        # پنل به‌روزرسانی آفلاین
        self.window.update_panel.close_requested.connect(self.window.close_left_drawer)
        self.window.update_panel.update_apply_requested.connect(self.on_update_apply_requested)

        # پنل تنظیمات و صفحه آزمون تعیین سطح
        settings_drawer = self.window.settings_drawer
        if hasattr(settings_drawer, "open_requested"):
            settings_drawer.open_requested.connect(self.window._on_settings_open_requested)
        if hasattr(settings_drawer, "close_requested"):
            settings_drawer.close_requested.connect(self.window.close_left_drawer)
        settings_drawer.assessment_requested.connect(self.window._toggle_assessment_view)
        self.window.assessment_panel.back_to_chat_requested.connect(self.window._show_chat_view)
        self.window.assessment_panel.profile_updated.connect(
            self.window.chat_controller.on_skill_profile_updated
        )

        # تغییرات سراسری رابط کاربری و تم -> بازسازی استایل پنجره اصلی
        settings_drawer.ui_font_changed.connect(lambda _: self.window._update_global_font())
        settings_drawer.ui_font_size_changed.connect(lambda _: self.window._update_global_font())
        settings_drawer.theme_mode_changed.connect(lambda _: self.window._update_global_font())
        settings_drawer.accent_color_changed.connect(lambda _: self.window._update_global_font())

        # تغییرات فونت/سایز محیط گفتگو -> مسیر سبک صرفاً روی نمای وب گفتگو و کارنامه باز
        settings_drawer.chat_font_changed.connect(self.on_chat_font_settings_changed)
        settings_drawer.chat_font_size_changed.connect(self.on_chat_font_settings_changed)
        settings_drawer.api_keys_updated.connect(init_clients)

    def on_chat_font_settings_changed(self, _value: Any = None) -> None:
        """
        به‌روزرسانی سریع و سبک فونت و اندازه فونت محیط گفتگو بدون بازسازی QSS کل پنجره اصلی:
        ۱. تزریق مجدد متغیرهای CSS روی نمای وب گفتگو (`chat_panel.view_controller.apply_theme`).
        ۲. در صورتی که داشبورد کارنامه آزمون هم‌اکنون در نمای نتایج باز باشد، بازرندر سبک آن.
        """
        try:
            chat_panel = getattr(self.window, "chat_panel", None)
            if chat_panel is not None:
                view_controller = getattr(chat_panel, "view_controller", None)
                if view_controller is not None and hasattr(view_controller, "apply_theme"):
                    view_controller.apply_theme()
                elif hasattr(chat_panel, "reload_chat_settings"):
                    chat_panel.reload_chat_settings()

            assessment_panel = getattr(self.window, "assessment_panel", None)
            if assessment_panel is not None:
                stack = getattr(assessment_panel, "stack", None)
                view_results_idx = getattr(assessment_panel, "VIEW_RESULTS", 3)
                engine = getattr(assessment_panel, "engine", None)
                current_profile = (
                    getattr(engine, "current_profile", None)
                    if engine is not None
                    else getattr(assessment_panel, "current_profile", None)
                )
                if (
                    stack is not None
                    and stack.currentIndex() == view_results_idx
                    and isinstance(current_profile, dict)
                    and current_profile
                ):
                    results_view = getattr(assessment_panel, "results_view", None)
                    if results_view is not None and hasattr(results_view, "render_dashboard"):
                        results_view.render_dashboard(current_profile)
        except Exception:
            traceback.print_exc()

    def setup_shortcuts(self) -> None:
        """ثبت میان‌برهای سراسری برنامه و میان‌بر جستجوی پیشرفته (`Ctrl+K`)."""
        self.shortcut_manager = ShortcutManager(self.window)
        self.search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self.window)
        self.search_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self.search_shortcut.activated.connect(self.window.sidebar_controller.open_search_dialog)

    def load_startup_plugins(self) -> None:
        """بارگذاری افزونه‌های فعال در استارتاپ همراه با Crash-Loop Guard."""
        self.plugin_manager.load_all_enabled_plugins()

    # ---------------------------------------------------------------
    # کال‌بک‌های امن PluginContext و مدیریت داک افزونه‌ها
    # ---------------------------------------------------------------

    def get_plugin_theme_tokens(self) -> Dict[str, Any]:
        return get_plugin_theme_tokens()

    def insert_text_into_chat_input(self, text: str) -> None:
        """درج ایمن متن یا کد از طرف یک افزونه درون کادر ورودی گفتگوی فعال."""
        if not text or not hasattr(self.window, "chat_panel"):
            return
        try:
            if (
                hasattr(self.window, "central_stack")
                and self.window.central_stack.currentWidget() != self.window.chat_wrapper
            ):
                self.window._show_chat_view()
            desc_edit = getattr(self.window.chat_panel, "desc_text", None)
            if desc_edit is not None:
                cursor = desc_edit.textCursor()
                cursor.insertText(str(text))
                desc_edit.setTextCursor(cursor)
                desc_edit.setFocus()
                if hasattr(self.window.chat_panel, "_adjust_input_height"):
                    self.window.chat_panel._adjust_input_height()
        except Exception:
            traceback.print_exc()

    def on_plugin_notify(self, plugin_id: str, message: str, level: str = "info") -> None:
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
        self.window.show_toast(f"{prefix}{message}")

    def on_plugins_panel_status_message(self, message: str, level: str) -> None:
        self.on_plugin_notify("plugins_panel", message, level)

    def on_plugin_error_occurred(self, plugin_id: str, error_summary: str) -> None:
        """واکنش فوری UI هنگام خطا و قرنطینه یک افزونه (بستن پنل آن و نمایش Toast)."""
        if self.window._active_drawer_key == f"plugin:{plugin_id}":
            self.window.close_left_drawer()

        rec = self.plugin_manager.get_plugin(plugin_id)
        plugin_name = rec.name if rec is not None else plugin_id
        self.window.show_toast(
            f"⚠️ افزونه «{plugin_name}» دچار خطا شد و برای حفظ پایداری برنامه قرنطینه گردید."
        )

    def get_plugin_drawer_page(self, plugin_id: str) -> Optional[QWidget]:
        return self._plugin_drawer_pages.get(plugin_id)

    def create_plugin_drawer_page(self, record: PluginRecord) -> QWidget:
        """ساخت صفحه میزبان استاندارد و واکنش‌گرا برای ویجت `sidebar_panel` یک افزونه."""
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
        btn_close.clicked.connect(self.window.close_left_drawer)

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

    def on_plugins_changed(self) -> None:
        """بازسازی ایمن داک آیکون‌های افزونه‌های فعال و همگام‌سازی صفحات `left_drawer_stack`."""
        sidebar_records = self.plugin_manager.get_sidebar_plugins()
        active_map: Dict[str, PluginRecord] = {rec.plugin_id: rec for rec in sidebar_records}

        if self.window._active_drawer_key and self.window._active_drawer_key.startswith("plugin:"):
            open_pid = self.window._active_drawer_key.split(":", 1)[1]
            if open_pid not in active_map:
                self.window.close_left_drawer()

        for pid in list(self._plugin_drawer_pages.keys()):
            rec = active_map.get(pid)
            hosted_w = self._plugin_hosted_widgets.get(pid)
            if rec is None or rec.widget is not hosted_w:
                old_page = self._plugin_drawer_pages.pop(pid, None)
                self._plugin_hosted_widgets.pop(pid, None)
                if old_page is not None:
                    self.window.left_drawer_stack.removeWidget(old_page)
                    old_page.deleteLater()

        for rec in sidebar_records:
            pid = rec.plugin_id
            if pid not in self._plugin_drawer_pages and rec.widget is not None:
                page = self.create_plugin_drawer_page(rec)
                self.window.left_drawer_stack.addWidget(page)
                self._plugin_drawer_pages[pid] = page
                self._plugin_hosted_widgets[pid] = rec.widget

        for btn in self._plugin_dock_buttons.values():
            self.window.plugin_dock_layout.removeWidget(btn)
            btn.deleteLater()
        self._plugin_dock_buttons.clear()

        accent_hex = self.get_plugin_theme_tokens()["accent"]

        for rec in sidebar_records:
            pid = rec.plugin_id
            btn = QPushButton()
            btn.setObjectName("pluginDockBtn")
            btn.setProperty("active", "false")
            btn.setFixedSize(self.window.ACTIVITY_BAR_WIDTH, 44)
            btn.setIconSize(QSize(22, 22))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"{rec.name} (v{rec.manifest.version})")
            btn.setIcon(load_plugin_record_icon(rec, accent_hex, size=24))
            btn.clicked.connect(lambda checked=False, p=pid: self.window.toggle_left_drawer(f"plugin:{p}"))

            self.window.plugin_dock_layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)
            self._plugin_dock_buttons[pid] = btn

        self.window._update_activity_bar_active_states()

    def update_plugin_dock_icons(self, accent_hex: str) -> None:
        for pid, btn in self._plugin_dock_buttons.items():
            rec = self.plugin_manager.get_plugin(pid)
            if rec is not None:
                btn.setIcon(load_plugin_record_icon(rec, accent_hex, size=24))

    def notify_plugins_theme_changed(self) -> None:
        if self.plugin_manager is not None:
            self.plugin_manager.notify_theme_changed(self.get_plugin_theme_tokens())

    # ---------------------------------------------------------------
    # توالی ایمن ۸ مرحله‌ای به‌روزرسانی آفلاین و گزارش پس از ری‌استارت
    # ---------------------------------------------------------------

    def set_update_ui_lock(self, locked: bool) -> None:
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
            w = getattr(self.window, widget_attr, None)
            if w is not None:
                w.setEnabled(enabled)

        for dock_btn in self._plugin_dock_buttons.values():
            dock_btn.setEnabled(enabled)

        if hasattr(self.window, "title_bar") and hasattr(self.window.title_bar, "btn_close"):
            self.window.title_bar.btn_close.setEnabled(enabled)

    def stop_all_background_workers_for_update(self) -> None:
        """توقف ایمن تمام تایمرها، انیمیشن‌ها و تردهای پس‌زمینه (چت، حافظه و آزمون) پیش از فلاش SQLite."""
        if hasattr(self.window, "theme_timer") and self.window.theme_timer.isActive():
            self.window.theme_timer.stop()

        assessment_panel = getattr(self.window, "assessment_panel", None)
        if assessment_panel is not None and hasattr(assessment_panel, "shutdown"):
            assessment_panel.shutdown()

        workers_to_wait = list(self.window.chat_controller.collect_and_cancel_workers())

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

    def on_update_apply_requested(self, zip_path: str, create_backup: bool) -> None:
        """اجرای توالی ایمن و ۸ مرحله‌ای نصب بسته به‌روزرسانی آفلاین و راه‌اندازی مجدد."""
        if self._is_updating:
            return

        app = QApplication.instance()
        prev_version = get_current_app_version()
        staging_dir: Optional[Path] = None
        plugins_unloaded = False
        db_prepared = False
        update_panel = self.window.update_panel

        self._is_updating = True
        self.set_update_ui_lock(True)
        update_panel.clear_error()
        update_panel.set_busy(True, "در حال اعتبارسنجی بسته به‌روزرسانی...", 15)
        if app is not None:
            app.processEvents()

        try:
            info = inspect_update_zip(zip_path, prev_version)

            update_panel.set_busy(True, "در حال توقف سرویس‌های پس‌زمینه و تخلیه افزونه‌ها...", 25)
            if app is not None:
                app.processEvents()

            self.stop_all_background_workers_for_update()

            if self.plugin_manager is not None:
                self.plugin_manager.unload_all_plugins()
                plugins_unloaded = True

            update_panel.set_busy(True, "در حال ذخیره‌سازی و بستن ایمن پایگاه داده...", 32)
            if app is not None:
                app.processEvents()

            if hasattr(storage, "prepare_for_update"):
                storage.prepare_for_update()
                db_prepared = True

            if create_backup:
                update_panel.set_busy(True, "در حال پشتیبان‌گیری از تاریخچه، تنظیمات و افزونه‌ها...", 40)
                if app is not None:
                    app.processEvents()
                create_user_data_backup(self._app_root, previous_version=prev_version)

            update_panel.set_busy(True, "در حال استخراج امن فایل‌های نسخه جدید...", 70)
            if app is not None:
                app.processEvents()
            staging_dir = stage_update_package(zip_path, info)

            update_panel.set_busy(True, "در حال اجرای نصب‌کننده و راه‌اندازی مجدد برنامه...", 95)
            if app is not None:
                app.processEvents()

            launch_detached_updater(
                app_root=self._app_root,
                staging_dir=staging_dir,
                target_version=info.version,
                prev_version=prev_version,
            )

            self._update_launching_exit = True
            update_panel.set_busy(True, "در حال بستن برنامه برای اعمال به‌روزرسانی...", 100)

            # مخفی‌سازی فوری آیکون System Tray جهت جلوگیری از باقی ماندن آیکون شبح در ویندوز
            notif_mgr = getattr(self.window, "notification_manager", None)
            tray_icon = getattr(notif_mgr, "tray_icon", None) if notif_mgr is not None else None
            if tray_icon is not None:
                try:
                    tray_icon.hide()
                except Exception:
                    pass

            if app is not None:
                app.processEvents()

            # عبور قطعی از MainWindow.closeEvent جهت اجرای shutdown(is_update_exit=True)
            self.window.close()

            if app is not None:
                app.processEvents()
                app.quit()

        except Exception as exc:
            traceback.print_exc()

            if staging_dir is not None and staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)

            try:
                if db_prepared:
                    storage.init_db()
                if plugins_unloaded and self.plugin_manager is not None:
                    self.plugin_manager.load_all_enabled_plugins()
                if hasattr(self.window, "theme_timer") and not self.window.theme_timer.isActive():
                    self.window.theme_timer.start(60000)
                self.window.chat_controller.init_memory_sync_worker()
            except Exception:
                traceback.print_exc()

            self._is_updating = False
            self._update_launching_exit = False
            self.set_update_ui_lock(False)
            update_panel.set_busy(False)
            update_panel.show_error(str(exc))

            QMessageBox.critical(
                self.window,
                "خطا در آماده‌سازی به‌روزرسانی",
                f"فرآیند به‌روزرسانی پیش از تغییر فایل‌ها متوقف شد و تمام داده‌های شما سالم هستند:\n\n{exc}",
            )

    def check_post_update_result(self) -> None:
        """بررسی و مصرف فایل `update_result.json` در استارتاپ برنامه جدید و نمایش گزارش نتیجه."""
        try:
            result = consume_update_result(self._app_root)
            if not result or not isinstance(result, dict):
                return

            status = str(result.get("status", "") or "").strip().lower()
            from_ver = str(result.get("from_version", "") or "").strip() or "قبلی"
            to_ver = str(result.get("to_version", "") or "").strip() or get_current_app_version()
            err_detail = str(result.get("error", "") or "").strip()

            if hasattr(self.window, "update_panel") and self.window.update_panel is not None:
                self.window.update_panel.refresh_current_version_info()

            if status == "success":
                self.window.show_toast(
                    f"✅ برنامه با موفقیت از نسخه {from_ver} به نسخه {to_ver} به‌روزرسانی شد."
                )
            elif status == "rolled_back":
                warn_msg = (
                    f"به‌روزرسانی از نسخه {from_ver} به نسخه {to_ver} با خطا مواجه شد و برنامه به‌صورت خودکار "
                    "و ایمن به نسخه قبلی بازگردانده شد (تاریخچه و تنظیمات شما دست‌نخورده باقی مانده‌اند)."
                )
                if err_detail:
                    warn_msg += f"\n\nعلت خطا:\n{err_detail}"
                self.window.show_toast("⚠️ به‌روزرسانی ناموفق بود؛ نسخه قبلی به‌صورت امن بازیابی شد.")
                QMessageBox.warning(self.window, "بازگشت خودکار به نسخه قبلی (Rollback)", warn_msg)
        except Exception:
            traceback.print_exc()

    def shutdown(self, *, is_update_exit: bool = False) -> None:
        """توقف ایمن پنل آزمون، تخلیه مرتب افزونه‌ها و آزادسازی رفرنس‌های سراسری هنگام خروج."""
        try:
            assessment_panel = getattr(self.window, "assessment_panel", None)
            if not is_update_exit and assessment_panel is not None and hasattr(assessment_panel, "shutdown"):
                assessment_panel.shutdown()

            if self.plugin_manager is not None:
                if not is_update_exit:
                    self.plugin_manager.unload_all_plugins()
                if _ACTIVE_PLUGIN_MANAGER is self.plugin_manager:
                    set_global_plugin_manager(None)
                if hasattr(api_client, "set_active_plugin_manager"):
                    api_client.set_active_plugin_manager(None)
        except Exception:
            pass


__all__ = [
    "set_global_plugin_manager",
    "install_global_exception_hook",
    "IntegrationsController",
]