"""
مدیر میانبرهای کیبورد (Shortcut Manager)
مسیر: utils/shortcut_manager.py
---------------------------------------------------
وظیفه این کلاس شنود و مدیریت تمامی میانبرهای کیبورد برنامه است.
این فایل با الگوی Dependency Injection طراحی شده و پنجره اصلی (MainWindow)
را به عنوان ورودی می‌گیرد تا بتواند دستورات را مستقیماً به بخش‌های مختلف ارسال کند.

در این نسخه:
- تمام Enumها به استاندارد سخت‌گیرانه Qt 6 (PySide6) ارتقا یافته‌اند.
- کلید Enter صفحه کلید عددی (Numpad) با حذف پرچم KeypadModifier به شکل یکسان پشتیبانی می‌شود.
- اسکرول کیبوردی (PageUp / PageDown) به کنترلر جدید `view_controller.is_loaded` و کانتینر واقعی
  اسکرول `#scroll-container` متصل شده است.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication


class ShortcutManager(QObject):
    def __init__(self, main_window: Any) -> None:
        super().__init__(main_window)
        self.mw = main_window

        # ۱. راه‌اندازی فیلترهای رویداد (برای محیط تایپ پیام)
        self._install_event_filters()

        # ۲. راه‌اندازی میانبرهای ترکیبی (Global Shortcuts)
        self._register_global_shortcuts()

    def _install_event_filters(self) -> None:
        """فیلتر کردن رویدادهای کیبورد اختصاصی برای کادر متنی پیام‌ها"""
        if hasattr(self.mw, "chat_panel") and hasattr(self.mw.chat_panel, "desc_text"):
            self.mw.chat_panel.desc_text.installEventFilter(self)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """پردازش کلیدهای Enter (اصلی و Numpad) و Shift+Enter در زمان تایپ"""
        if hasattr(self.mw, "chat_panel") and obj == self.mw.chat_panel.desc_text:
            if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
                # بررسی فشرده شدن کلید Enter (صفحه کلید اصلی یا بخش عددی Numpad)
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    # حذف بیت KeypadModifier تا Enter بخش عددی دقیقاً مانند Return عمل کند
                    mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier

                    # اگر Shift نگه داشته شده بود (Shift + Enter) -> ایجاد خط جدید
                    if mods == Qt.KeyboardModifier.ShiftModifier:
                        return False  # اجازه می‌دهیم خود QTextEdit خط جدید را بسازد

                    # اگر فقط Enter زده شد -> ارسال پیام (صرفاً وقتی آپدیت یا تولید پاسخ در جریان نباشد)
                    if mods == Qt.KeyboardModifier.NoModifier:
                        if getattr(self.mw, "_is_updating", False) or self._is_chat_processing():
                            return True  # مصرف رویداد بدون لغو پاسخ فعال و بدون پاک کردن متن کاربر
                        if self.mw.chat_panel.submit_btn.isEnabled():
                            self.mw.chat_panel.on_submit()
                        return True  # مصرف رویداد (جلوگیری از ایجاد خط جدید)

        return super().eventFilter(obj, event)

    def _register_global_shortcuts(self) -> None:
        """ثبت تمام میانبرهای ترکیبی در یک دیکشنری برای توسعه‌پذیری بالا"""
        shortcuts = {
            "Ctrl+Alt+C": self.copy_last_ai_msg,
            "Ctrl+Alt+R": self.regen_last_ai_msg,
            "Ctrl+Alt+P": self.pdf_last_ai_msg,
            "Ctrl+Alt+B": self.branch_last_ai_msg,
            "Ctrl+Alt+S": self.toggle_settings,
            "Ctrl+Alt+T": self.toggle_theme_mode,
            "Ctrl+Alt+D": lambda: self.set_theme("dark"),
            "Ctrl+Alt+L": lambda: self.set_theme("light"),
            "Ctrl+Alt+=": lambda: self.adjust_ui_font(1),
            "Ctrl+Alt+-": lambda: self.adjust_ui_font(-1),
            "Ctrl+Alt+]": lambda: self.adjust_chat_font(1),
            "Ctrl+Alt+[": lambda: self.adjust_chat_font(-1),
            "Ctrl+Alt+H": self.toggle_sidebar,
            "PageUp": self.scroll_up,
            "PageDown": self.scroll_down,
            "F1": self.start_tour,
        }

        for key_combo, func in shortcuts.items():
            shortcut = QShortcut(QKeySequence(key_combo), self.mw)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(func)

    # =========================================================
    # گاردهای مرکزی و توابع کمکی منطق اجرایی میانبرها
    # =========================================================

    def _is_chat_view_active(self) -> bool:
        """بررسی نمایش فعال نمای گفتگو (و نه صفحه آزمون تعیین سطح)."""
        central_stack = getattr(self.mw, "central_stack", None)
        chat_wrapper = getattr(self.mw, "chat_wrapper", None)
        if central_stack is not None and chat_wrapper is not None:
            return central_stack.currentWidget() is chat_wrapper
        return True

    def _is_chat_processing(self) -> bool:
        """بررسی در حال تولید بودن پاسخ هوش مصنوعی در گفتگوی فعال."""
        chat_panel = getattr(self.mw, "chat_panel", None)
        if chat_panel is not None and hasattr(chat_panel, "is_chat_processing"):
            return bool(chat_panel.is_chat_processing())
        return False

    def _can_run_shortcut(
        self,
        *,
        require_chat_view: bool = False,
        allow_during_generation: bool = True,
    ) -> bool:
        """گارد متمرکز جهت جلوگیری از اجرای میان‌برها روی پنجره‌های مدال، حین آپدیت یا نمای غیرمرتبط."""
        if self.mw is None:
            return False
        if getattr(self.mw, "_is_updating", False):
            return False
        if QApplication.instance() is not None and QApplication.activeModalWidget() is not None:
            return False
        if require_chat_view and not self._is_chat_view_active():
            return False
        if not allow_during_generation and self._is_chat_processing():
            return False
        return True

    def _get_last_ai_index(self) -> int:
        """پیدا کردن ایندکس آخرین پیام هوش مصنوعی در چت فعلی"""
        if not hasattr(self.mw, "chat_panel") or not self.mw.chat_panel.current_chat:
            return -1

        messages = self.mw.chat_panel.current_chat.get("messages", [])
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].get("role") == "assistant":
                return i
        return -1

    def copy_last_ai_msg(self) -> None:
        if not self._can_run_shortcut(require_chat_view=True, allow_during_generation=True):
            return
        idx = self._get_last_ai_index()
        if idx != -1:
            self.mw.chat_panel._copy_action(idx)
            if hasattr(self.mw, "toast") and self.mw.toast is not None:
                self.mw.toast.show_message("آخرین پیام کپی شد!")

    def regen_last_ai_msg(self) -> None:
        if not self._can_run_shortcut(require_chat_view=True, allow_during_generation=False):
            return
        idx = self._get_last_ai_index()
        if idx > 0:
            self.mw.chat_panel._regenerate_response(idx)
            if (
                self._is_chat_processing()
                and hasattr(self.mw, "toast")
                and self.mw.toast is not None
            ):
                self.mw.toast.show_message("در حال پردازش مجدد پیام...")

    def pdf_last_ai_msg(self) -> None:
        if not self._can_run_shortcut(require_chat_view=True, allow_during_generation=False):
            return
        idx = self._get_last_ai_index()
        if idx != -1:
            prev_exporter = getattr(self.mw.chat_panel, "pdf_exporter", None)
            self.mw.chat_panel._export_pdf_chromium(idx)
            curr_exporter = getattr(self.mw.chat_panel, "pdf_exporter", None)
            if (
                curr_exporter is not None
                and curr_exporter is not prev_exporter
                and hasattr(self.mw, "toast")
                and self.mw.toast is not None
            ):
                self.mw.toast.show_message("در حال تهیه خروجی PDF...")

    def branch_last_ai_msg(self) -> None:
        if not self._can_run_shortcut(require_chat_view=True, allow_during_generation=False):
            return
        idx = self._get_last_ai_index()
        if idx != -1:
            prev_cid = getattr(self.mw.chat_panel, "current_chat_id", "")
            self.mw.chat_panel._branch_chat(idx)
            curr_cid = getattr(self.mw.chat_panel, "current_chat_id", "")
            if (
                curr_cid != prev_cid
                and hasattr(self.mw, "toast")
                and self.mw.toast is not None
            ):
                self.mw.toast.show_message("شاخه جدید با موفقیت ایجاد شد!")

    def toggle_settings(self) -> None:
        if not self._can_run_shortcut(require_chat_view=False, allow_during_generation=True):
            return
        if hasattr(self.mw, "settings_drawer"):
            self.mw.settings_drawer.toggle_drawer()

    def start_tour(self) -> None:
        """اجرای مجدد راهنمای تعاملی شناور برنامه با کلید F1."""
        if not self._can_run_shortcut(require_chat_view=False, allow_during_generation=True):
            return
        if hasattr(self.mw, "start_tour"):
            self.mw.start_tour(force=True)

    # ---------------------------------------------------------
    # توابع هدایت درخواست‌های ظاهری به سمت پنل تنظیمات
    # ---------------------------------------------------------

    def set_theme(self, mode_name: str) -> None:
        """ارسال دستور تغییر مستقیم تم به پنل تنظیمات"""
        if not self._can_run_shortcut(require_chat_view=False, allow_during_generation=True):
            return
        if hasattr(self.mw, "settings_drawer"):
            self.mw.settings_drawer.set_theme_from_shortcut(mode_name)

    def toggle_theme_mode(self) -> None:
        """ارسال دستور چرخش تم به پنل تنظیمات"""
        if not self._can_run_shortcut(require_chat_view=False, allow_during_generation=True):
            return
        if hasattr(self.mw, "settings_drawer"):
            self.mw.settings_drawer.toggle_theme_from_shortcut()

    def adjust_ui_font(self, step: int) -> None:
        """ارسال دستور حرکت دادن اسلایدر فونت UI به پنل تنظیمات"""
        if not self._can_run_shortcut(require_chat_view=False, allow_during_generation=True):
            return
        if hasattr(self.mw, "settings_drawer"):
            self.mw.settings_drawer.step_ui_font(step)

    def adjust_chat_font(self, step: int) -> None:
        """ارسال دستور حرکت دادن اسلایدر فونت چت به پنل تنظیمات"""
        if not self._can_run_shortcut(require_chat_view=False, allow_during_generation=True):
            return
        if hasattr(self.mw, "settings_drawer"):
            self.mw.settings_drawer.step_chat_font(step)

    # ---------------------------------------------------------
    # مدیریت سایدبار و اسکرول کیبوردی صفحه گفتگو
    # ---------------------------------------------------------

    def toggle_sidebar(self) -> None:
        """باز و بسته کردن سایدبار (لیست گفتگوها)"""
        if not self._can_run_shortcut(require_chat_view=False, allow_during_generation=True):
            return
        if not hasattr(self.mw, "splitter"):
            return

        sizes = self.mw.splitter.sizes()
        if sizes[0] == 0:
            self.mw._restore_sidebar()
        else:
            total = sum(sizes)
            self.mw.splitter.setSizes([0, total])
            # فراخوانی دستی متد برای بروزرسانی استایل نوار رنگی
            self.mw._on_splitter_moved(0, 1)

    def _is_chat_page_loaded(self) -> bool:
        """بررسی امن آماده بودن نمای وب گفتگو (سازگار با ChatViewController جدید و پشتیبان تست‌ها)"""
        chat_panel = getattr(self.mw, "chat_panel", None)
        if chat_panel is None:
            return False

        view_ctrl = getattr(chat_panel, "view_controller", None)
        if view_ctrl is not None:
            return bool(getattr(view_ctrl, "is_loaded", False))

        return bool(getattr(chat_panel, "_page_loaded", False))

    def _scroll_chat_by(self, delta_y: int) -> None:
        """اسکرول نرم روی کانتینر واقعی `#scroll-container` با پشتیبان `window.scrollBy`"""
        if not self._can_run_shortcut(require_chat_view=True, allow_during_generation=True):
            return
        if not self._is_chat_page_loaded():
            return

        chat_panel = getattr(self.mw, "chat_panel", None)
        web_view = getattr(chat_panel, "web_view", None) if chat_panel is not None else None
        if web_view is None:
            return

        page = web_view.page()
        if page is None:
            return

        step = int(delta_y)
        js_code = (
            "(() => {"
            " const c = document.getElementById('scroll-container');"
            f" if (c) {{ c.scrollBy({{ top: {step}, behavior: 'smooth' }}); }}"
            f" else {{ window.scrollBy(0, {step}); }}"
            "})();"
        )
        page.runJavaScript(js_code)

    def scroll_up(self) -> None:
        """اسکرول سریع به بالا در صفحه چت"""
        self._scroll_chat_by(-500)

    def scroll_down(self) -> None:
        """اسکرول سریع به پایین در صفحه چت"""
        self._scroll_chat_by(500)