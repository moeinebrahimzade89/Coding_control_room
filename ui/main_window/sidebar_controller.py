"""
لایه رابط کاربری (Presentation Layer) - کنترلر سایدبار، تاریخچه گفتگوها و جستجوی پیشرفته
(مسیر: ui/main_window/sidebar_controller.py)

مسئولیت‌ها:
۱. اتصال رویدادهای `SidebarWidget` و همگام‌سازی متادیتا (عنوان، رنگ، ساخت و حذف گفتگوهای خالی).
۲. مدیریت انتخاب و بارگذاری گفتگوها (همراه با همگام‌سازی وضعیت اختصاصی حافظه `use_memory`).
۳. مدیریت ساخت گفتگوی جدید (`+ گفتگوی جدید`) و پاک‌سازی ایمن پنل چت هنگام حذف گفتگوی باز.
۴. مدیریت پین/برداشتن پین گفتگوها (`on_toggle_chat_pin`) بدون قطع استریم جاری و با حفظ Highlight.
۵. مدیریت باز کردن پنجره جستجوی پیشرفته (`SearchDialog` با دکمه ذره‌بین یا `Ctrl+K`)
   و هدایت ایمن به گفتگوی انتخاب‌شده همراه با اسکرول خودکار در سایدبار.
"""

from __future__ import annotations

import traceback
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QObject

from data import storage
from ui.search_dialog import SearchDialog

if TYPE_CHECKING:
    from ui.main_window.window import MainWindow


class SidebarController(QObject):
    """کنترلر تخصصی مدیریت فهرست تاریخچه گفتگوها، عملیات پین و پنجره جستجوی پیشرفته."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window if isinstance(window, QObject) else None)
        self.window = window

    def connect_signals(self) -> None:
        """اتصال تمام سیگنال‌های میان سایدبار و پنل گفتگو."""
        sidebar = self.window.sidebar
        chat_panel = self.window.chat_panel

        sidebar.chat_selected.connect(self.on_sidebar_chat_selected)
        sidebar.new_chat_requested.connect(self.on_new_chat_requested)
        sidebar.chat_deleted.connect(self.on_chat_deleted)
        if hasattr(sidebar, "pin_chat_requested"):
            sidebar.pin_chat_requested.connect(self.on_toggle_chat_pin)
        if hasattr(sidebar, "search_requested"):
            sidebar.search_requested.connect(self.open_search_dialog)
        if hasattr(sidebar, "chat_renamed"):
            sidebar.chat_renamed.connect(self.on_chat_renamed)
        if hasattr(sidebar, "chat_color_changed"):
            sidebar.chat_color_changed.connect(self.on_chat_color_changed)

        chat_panel.chat_created.connect(sidebar.add_new_chat)
        chat_panel.chat_discarded.connect(sidebar.remove_chat_item)
        chat_panel.title_generated.connect(
            lambda chat_id, title: sidebar.update_chat_metadata(chat_id, title=title)
        )
        chat_panel.color_generated.connect(
            lambda chat_id, color: sidebar.update_chat_metadata(chat_id, color_hex=color)
        )
        if hasattr(chat_panel, "chat_activity_updated"):
            chat_panel.chat_activity_updated.connect(
                lambda chat_id, updated_at: sidebar.update_chat_metadata(
                    chat_id, updated_at=updated_at
                )
            )

    def refresh_chats(self, select_chat_id: Optional[str] = None) -> None:
        """بازخوانی فهرست سایدبار از SQLite با حفظ انتخاب بصری روی گفتگوی فعال."""
        try:
            sidebar = self.window.sidebar
            target_id = select_chat_id if select_chat_id is not None else (self.window.current_chat_id or "")
            if hasattr(sidebar, "reload_chats"):
                sidebar.reload_chats(select_chat_id=target_id)
            else:
                sidebar.chats = storage.load_chats()
                sidebar.refresh_list(select_chat_id=target_id)

            if target_id:
                sidebar.select_chat(target_id)
            else:
                sidebar.deselect_all()
        except Exception:
            traceback.print_exc()

    def on_sidebar_chat_selected(self, chat_dict: dict) -> None:
        """
        بارگذاری یک گفتگوی قبلی از سایدبار:
        ۱. بازگشت خودکار به نمای گفتگو در صورت باز بودن صفحه آزمون.
        ۲. بارگذاری چت و همگام‌سازی وضعیت اختصاصی حافظه (`use_memory`) همان گفتگو از SQLite.
        """
        if self.window.central_stack.currentWidget() != self.window.chat_wrapper:
            self.window._show_chat_view()
        self.window.chat_panel.set_chat(chat_dict)

        try:
            chat_id = str(chat_dict.get("id", "") or "") if isinstance(chat_dict, dict) else ""
            if chat_id and hasattr(self.window.chat_panel, "set_chat_memory_enabled"):
                chat_mem_enabled = (
                    storage.get_chat_memory_enabled(chat_id)
                    if hasattr(storage, "get_chat_memory_enabled")
                    else bool(chat_dict.get("use_memory", 1))
                )
                self.window.chat_panel.set_chat_memory_enabled(chat_mem_enabled)
        except Exception:
            traceback.print_exc()

    def on_new_chat_requested(self) -> None:
        """شروع گفتگوی جدید، لغو انتخاب سایدبار و بازنشانی دکمه حافظه به وضعیت تنظیم سراسری."""
        if (
            hasattr(self.window, "central_stack")
            and self.window.central_stack.currentWidget() != self.window.chat_wrapper
        ):
            self.window._show_chat_view()

        self.window.sidebar.deselect_all()
        self.window.chat_panel.clear_for_new_chat()

        try:
            global_enabled = storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
            if hasattr(self.window.chat_panel, "set_global_memory_available"):
                self.window.chat_panel.set_global_memory_available(global_enabled)
            if hasattr(self.window.chat_panel, "set_chat_memory_enabled"):
                self.window.chat_panel.set_chat_memory_enabled(global_enabled)
        except Exception:
            traceback.print_exc()

    def on_chat_deleted(self, deleted_chat_id: str) -> None:
        """لغو ایمن ورکرها و پاک‌سازی کش گفتگوی حذف‌شده (فعال یا پس‌زمینه) و تخلیه پنل در صورت باز بودن."""
        chat_panel = getattr(self.window, "chat_panel", None)
        if chat_panel is not None and hasattr(chat_panel, "cleanup_deleted_chat"):
            chat_panel.cleanup_deleted_chat(deleted_chat_id)

        curr_chat = getattr(chat_panel, "current_chat", None) if chat_panel is not None else None
        if isinstance(curr_chat, dict) and str(curr_chat.get("id", "")) == str(deleted_chat_id):
            self.on_new_chat_requested()

    def on_chat_renamed(self, chat_id: str, new_title: str) -> None:
        """
        همگام‌سازی فوری عنوان دستی ویرایش‌شده در سایدبار با `chat_panel.current_chat`
        تا هنگام ارسال پیام بعدی یا خروجی PDF/MD، عنوان قدیمی بازنویسی نشود.
        """
        clean_id = str(chat_id or "").strip()
        clean_title = str(new_title or "").strip()
        if not clean_id or not clean_title:
            return

        chat_panel = getattr(self.window, "chat_panel", None)
        curr_chat = getattr(chat_panel, "current_chat", None) if chat_panel is not None else None
        if isinstance(curr_chat, dict) and str(curr_chat.get("id", "")) == clean_id:
            curr_chat["title"] = clean_title
            if curr_chat.get("needs_new_title"):
                curr_chat["needs_new_title"] = False

    def on_chat_color_changed(self, chat_id: str, new_color_hex: str) -> None:
        """
        همگام‌سازی فوری رنگ موضوع تغییریافته در سایدبار با `chat_panel.current_chat`
        تا هنگام ارسال پیام بعدی یا شاخه‌سازی، رنگ قدیمی بازنویسی نشود.
        """
        clean_id = str(chat_id or "").strip()
        clean_color = str(new_color_hex or "").strip()
        if not clean_id or not clean_color:
            return

        chat_panel = getattr(self.window, "chat_panel", None)
        curr_chat = getattr(chat_panel, "current_chat", None) if chat_panel is not None else None
        if isinstance(curr_chat, dict) and str(curr_chat.get("id", "")) == clean_id:
            curr_chat["color"] = clean_color

    def on_toggle_chat_pin(self, chat_id: str) -> None:
        """
        تغییر اتمی وضعیت پین یک گفتگو در SQLite و بازچینی سایدبار بدون هیچ اختلالی
        در گفتگوی باز فعلی یا استریم جاری هوش مصنوعی.
        """
        clean_id = str(chat_id or "").strip()
        if not clean_id:
            return

        active_id = self.window.current_chat_id

        try:
            new_state = storage.toggle_chat_pin(clean_id)
        except Exception as exc:
            traceback.print_exc()
            self.window.show_toast(f"⚠️ خطا در تغییر وضعیت پین گفتگو: {exc}")
            return

        # همگام‌سازی متادیتای حافظه چت فعال بدون بازبارگذاری محتوا یا قطع استریم جاری
        try:
            fresh_chat = storage.get_chat_by_id(clean_id)
            if (
                active_id
                and active_id == clean_id
                and isinstance(self.window.chat_panel.current_chat, dict)
            ):
                self.window.chat_panel.current_chat["is_pinned"] = bool(new_state)
                self.window.chat_panel.current_chat["pinned_at"] = (
                    fresh_chat.get("pinned_at") if isinstance(fresh_chat, dict) else None
                )
        except Exception:
            traceback.print_exc()

        self.refresh_chats(select_chat_id=active_id or "")

        if new_state:
            self.window.show_toast("📌 گفتگو در بالای فهرست پین شد")
        else:
            self.window.show_toast("پین گفتگو برداشته شد")

    def open_search_dialog(self) -> None:
        """باز کردن پنجره مدال جستجوی پیشرفته (`SearchDialog`) از طریق دکمه ذره‌بین یا میان‌بر `Ctrl+K`."""
        if self.window._is_updating:
            return

        try:
            filter_options = (
                storage.get_search_filter_options()
                if hasattr(storage, "get_search_filter_options")
                else None
            )
            effective_theme, accent_color = storage.get_effective_theme_settings()

            dialog = SearchDialog(
                parent=self.window,
                storage_backend=storage,
                filter_options=filter_options,
                theme_mode=effective_theme,
                accent_color=accent_color,
            )
            dialog.chat_selected.connect(self.navigate_to_searched_chat)
            dialog.exec()
            dialog.deleteLater()
        except Exception as exc:
            traceback.print_exc()
            self.window.show_toast(f"⚠️ خطا در باز کردن پنجره جستجو: {exc}")

    def navigate_to_searched_chat(self, chat_id: Any) -> None:
        """
        هدایت ایمن کاربر به گفتگوی انتخاب‌شده از نتایج جستجو (سازگار با Multi-Session)
        همراه با به‌روزرسانی کش سایدبار، اعمال Highlight و اسکرول خودکار به کارت هدف.
        """
        clean_id = str(chat_id or "").strip()
        if not clean_id:
            return

        try:
            fresh_chat = storage.get_chat_by_id(clean_id)
            if not fresh_chat:
                self.window.show_toast("⚠️ گفتگوی انتخاب‌شده یافت نشد یا حذف شده است.")
                return

            sidebar = self.window.sidebar
            found_in_sidebar = False
            for idx, existing_chat in enumerate(getattr(sidebar, "chats", [])):
                if str(existing_chat.get("id", "")) == clean_id:
                    sidebar.chats[idx] = fresh_chat
                    found_in_sidebar = True
                    break

            if not found_in_sidebar and hasattr(sidebar, "reload_chats"):
                sidebar.reload_chats(select_chat_id=clean_id)

            if self.window.current_chat_id == clean_id:
                if self.window.central_stack.currentWidget() != self.window.chat_wrapper:
                    self.window._show_chat_view()
            else:
                self.on_sidebar_chat_selected(fresh_chat)

            if hasattr(sidebar, "select_and_scroll_to_chat"):
                sidebar.select_and_scroll_to_chat(clean_id)
            else:
                sidebar.select_chat(clean_id)
        except Exception as exc:
            traceback.print_exc()
            self.window.show_toast(f"⚠️ خطا در باز کردن گفتگوی انتخاب‌شده: {exc}")

    def shutdown(self) -> None:
        """قلاب استاندارد بستن تمیز کنترلر هنگام خروج از برنامه."""
        return None


__all__ = ["SidebarController"]