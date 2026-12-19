"""
لایه رابط کاربری (Presentation Layer) - کنترلر خروجی‌های PDF و Markdown
(مسیر: ui/main_window/export_controller.py)

مسئولیت‌ها:
۱. مالکیت `MarkdownExporter` و اتصال سیگنال‌های خروجی مارک‌داون از `ChatPanel`.
۲. مدیریت پوشه مشترک خروجی‌ها (PDF و Markdown) با حفظ کامل کلید `pdf_export_path` در `data/storage.py`
   و همگام‌سازی فوری مسیر انتخاب‌شده با `SettingsDrawer` و `ChatPanel`.
۳. جمع‌آوری متادیتای غنی (عنوان، زبان، مدل، تاریخ، `ui_data`، `docs` و وضعیت تیک چک‌لیست‌ها)
   و نمایش بازخورد موفقیت/خطا از طریق `ToastNotification` یا `QMessageBox`.
۴. پاک‌سازی ایمن منابع اکسپورتر (از جمله `QWebEnginePage` هنگام چاپ PDF) در `shutdown()`.
"""

from __future__ import annotations

import os
import traceback
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QFileDialog, QMessageBox

from data import storage
from utils.markdown_exporter import (
    EXPORT_SOURCE_NAME,
    MarkdownExporter,
    build_safe_markdown_filename,
)

if TYPE_CHECKING:
    from ui.main_window.window import MainWindow


class ExportController(QObject):
    """کنترلر تخصصی مدیریت خروجی‌های PDF و Markdown و پوشه مشترک ذخیره فایل‌ها."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window if isinstance(window, QObject) else None)
        self.window = window
        self.markdown_exporter = MarkdownExporter(self)

    def connect_signals(self) -> None:
        """اتصال سیگنال‌های خروجی مارک‌داون و تغییر پوشه مشترک به کنترلر."""
        chat_panel = self.window.chat_panel
        if hasattr(chat_panel, "export_markdown_requested"):
            chat_panel.export_markdown_requested.connect(self.on_export_markdown_requested)
        if hasattr(chat_panel, "export_dir_changed"):
            chat_panel.export_dir_changed.connect(self.on_export_dir_changed)
        self.markdown_exporter.export_finished.connect(self.on_markdown_export_finished)

    def on_export_dir_changed(self, dir_path: str) -> None:
        """همگام‌سازی فوری مسیر پوشه مشترک خروجی‌ها (PDF و Markdown) با پنل تنظیمات و پنل چت."""
        cleaned = str(dir_path or "").strip()
        if not cleaned:
            return
        if hasattr(self.window, "chat_panel") and self.window.chat_panel is not None:
            self.window.chat_panel.pdf_export_dir = cleaned
        if hasattr(self.window, "settings_drawer") and self.window.settings_drawer is not None:
            if hasattr(self.window.settings_drawer, "refresh_export_path"):
                self.window.settings_drawer.refresh_export_path(cleaned)
            elif hasattr(self.window.settings_drawer, "pdf_path_input"):
                self.window.settings_drawer.pdf_path_input.setText(cleaned)

    def resolve_shared_export_dir(self) -> str:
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
            self.window,
            "انتخاب پوشه ذخیره خروجی‌ها (PDF و Markdown)",
        )
        if not selected_dir:
            return ""

        storage.set_setting("pdf_export_path", selected_dir)
        self.on_export_dir_changed(selected_dir)
        return selected_dir

    def on_export_markdown_requested(self, msg_idx: int) -> None:
        """
        مدیریت درخواست ذخیره پیام به فرمت مارک‌داون غنی‌شده (`.md`):
        ۱. دریافت پوشه مشترک خروجی (یا درخواست انتخاب آن در اولین اجرا / نبود پوشه روی دیسک).
        ۲. استخراج متن خام پیام، متادیتای کامل گفتگو و وضعیت تیک چک‌لیست‌ها از `chat_panel`.
        ۳. ساخت نام فایل ایمن و یکتا با `build_safe_markdown_filename` و اجرا از طریق `MarkdownExporter`.
        """
        if self.window._is_updating:
            return

        try:
            chat_panel = self.window.chat_panel
            payload = (
                chat_panel.get_message_export_payload(msg_idx)
                if hasattr(chat_panel, "get_message_export_payload")
                else None
            )
            if not payload:
                curr_chat = getattr(chat_panel, "current_chat", None)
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

            export_dir = self.resolve_shared_export_dir()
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
            self.on_markdown_export_finished(False, f"خطا در آماده‌سازی فایل مارک‌داون:\n{exc}")

    def on_markdown_export_finished(self, success: bool, result_path_or_err: str) -> None:
        """نمایش بازخورد نتیجه ذخیره فایل مارک‌داون از طریق اعلان شناور و دکمه چت بدون کرش."""
        if hasattr(self.window, "chat_panel") and hasattr(self.window.chat_panel, "notify_markdown_export_result"):
            self.window.chat_panel.notify_markdown_export_result(bool(success))

        if success:
            file_name = Path(str(result_path_or_err)).name if result_path_or_err else "file.md"
            self.window.show_toast(f"✅ فایل مارک‌داون ذخیره شد: {file_name}")
        else:
            self.window.show_toast("❌ خطا در ذخیره فایل مارک‌داون")
            QMessageBox.critical(
                self.window,
                "خطا در ذخیره فایل مارک‌داون",
                str(result_path_or_err or "مشکلی در ذخیره‌سازی فایل مارک‌داون رخ داد."),
            )

    def shutdown(self) -> None:
        """آزادسازی ایمن تمام اکسپورترهای فعال PDF و صفحات مخفی QWebEnginePage هنگام بستن برنامه."""
        try:
            chat_panel = getattr(self.window, "chat_panel", None)
            if chat_panel is None:
                return
            if hasattr(chat_panel, "cleanup_pdf_exporters"):
                chat_panel.cleanup_pdf_exporters()
                return

            pdf_exp = getattr(chat_panel, "pdf_exporter", None)
            if pdf_exp is not None:
                try:
                    if hasattr(pdf_exp, "_release_pdf_page"):
                        pdf_exp._release_pdf_page()
                    pdf_exp.deleteLater()
                except RuntimeError:
                    pass
                chat_panel.pdf_exporter = None
        except Exception:
            pass


__all__ = ["ExportController"]