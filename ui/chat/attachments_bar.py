"""
لایه رابط کاربری (Presentation Layer) - نوار پیوست فایل و تصویر (مسیر: ui/chat/attachments_bar.py)

مسئولیت‌ها:
۱. نگهداری لیست فایل‌های پیوست آماده ارسال (`ProcessedAttachment`) و نمایش چیپ‌های شیشه‌ای
   با استفاده مستقیم از کلاس مرجع `AttachmentChipWidget` در `ui/widgets.py`.
۲. باز کردن پنجره انتخاب چندگانه فایل (`open_file_dialog`) و اعتبارسنجی پیوست‌ها از طریق `utils/file_processor.py`.
۳. پردازش فایل‌های کشیده‌شده (`add_files`) و پیست مستقیم تصویر یا فایل از کلیپ‌بورد (`handle_clipboard_paste`).
۴. مخفی شدن خودکار هنگام خالی بودن لیست پیوست‌ها و انتشار سیگنال `attachments_changed(list)`.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ui.widgets import AttachmentChipWidget, get_theme_palette
from utils.file_processor import (
    MAX_ATTACHMENTS_PER_MESSAGE,
    ProcessedAttachment,
    get_file_dialog_filter,
    process_file_attachment,
    process_qimage_attachment,
)

# حفظ Alias سازگار با ui/chat/__init__.py و ui/chat_panel.py بدون تکرار کلاس
_FallbackAttachmentChipWidget = AttachmentChipWidget


class ChatAttachmentsBar(QWidget):
    """نوار افقی اسکرول‌پذیر مدیریت و پیش‌نمایش فایل‌های پیوست در بالای کادر تایپ."""

    attachments_changed = Signal(list)
    files_added = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pending_attachments: List[ProcessedAttachment] = []
        self._chip_widgets: List[AttachmentChipWidget] = []

        self.setStyleSheet("background: transparent; border: none;")
        self._build_ui()
        self.hide()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.attachment_scroll_area = QScrollArea(self)
        self.attachment_scroll_area.setObjectName("attachmentScrollArea")
        self.attachment_scroll_area.setWidgetResizable(True)
        self.attachment_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.attachment_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.attachment_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.attachment_scroll_area.setFixedHeight(46)
        self.attachment_scroll_area.setStyleSheet("background: transparent; border: none;")

        self.attachment_chips_container = QWidget()
        self.attachment_chips_container.setStyleSheet("background: transparent;")
        self.attachment_chips_layout = QHBoxLayout(self.attachment_chips_container)
        self.attachment_chips_layout.setContentsMargins(0, 2, 0, 2)
        self.attachment_chips_layout.setSpacing(8)
        self.attachment_chips_layout.addStretch(1)

        self.attachment_scroll_area.setWidget(self.attachment_chips_container)
        outer.addWidget(self.attachment_scroll_area)

    # ---------------------------------------------------------------
    # متدهای عمومی مدیریت پیوست‌ها
    # ---------------------------------------------------------------

    def get_attachments(self) -> List[ProcessedAttachment]:
        return list(self._pending_attachments)

    def has_attachments(self) -> bool:
        return len(self._pending_attachments) > 0

    def open_file_dialog(self) -> None:
        """باز کردن پنجره انتخاب چندگانه فایل و افزودن فایل‌های انتخاب‌شده."""
        if len(self._pending_attachments) >= MAX_ATTACHMENTS_PER_MESSAGE:
            QMessageBox.warning(
                self,
                "محدودیت تعداد فایل",
                f"حداکثر {MAX_ATTACHMENTS_PER_MESSAGE} فایل را می‌توانید به صورت همزمان در یک پیام پیوست کنید.",
            )
            return

        file_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "انتخاب فایل برای پیوست به پیام",
            "",
            get_file_dialog_filter(),
        )
        if file_paths:
            self.add_files(file_paths)

    def add_files(self, file_paths: list) -> bool:
        """پردازش و افزودن لیستی از مسیر فایل‌ها به نوار پیش‌نمایش؛ در صورت افزودن مورد جدید True برمی‌گرداند."""
        if not file_paths:
            return False

        errors: List[str] = []
        added_any = False

        for path in file_paths:
            if len(self._pending_attachments) >= MAX_ATTACHMENTS_PER_MESSAGE:
                errors.append(f"سقف مجاز ({MAX_ATTACHMENTS_PER_MESSAGE} فایل همزمان) تکمیل شد.")
                break

            norm_path = os.path.normcase(os.path.abspath(path))
            if any(
                att.filepath not in ("", "<clipboard>")
                and os.path.normcase(os.path.abspath(att.filepath)) == norm_path
                for att in self._pending_attachments
            ):
                continue

            processed, err_msg = process_file_attachment(path, len(self._pending_attachments))
            if processed is not None:
                self._pending_attachments.append(processed)
                added_any = True
            elif err_msg:
                errors.append(err_msg)

        if added_any:
            self._refresh_preview_bar()
            self.files_added.emit()

        if errors:
            QMessageBox.warning(self, "خطا در افزودن فایل", "\n\n".join(errors))

        return added_any

    def handle_clipboard_paste(self) -> bool:
        """بررسی کلیپ‌بورد برای پیست مستقیم فایل یا تصویر/اسکرین‌شات؛ در صورت مصرف رویداد True برمی‌گرداند."""
        clipboard = QApplication.clipboard()
        mime_data = clipboard.mimeData() if clipboard is not None else None
        if not mime_data:
            return False

        if mime_data.hasUrls():
            local_files = [u.toLocalFile() for u in mime_data.urls() if u.isLocalFile()]
            if local_files:
                self.add_files(local_files)
                return True

        if mime_data.hasImage():
            qimage = clipboard.image()
            if not qimage.isNull():
                shot_num = sum(1 for a in self._pending_attachments if a.filepath == "<clipboard>") + 1
                processed, err_msg = process_qimage_attachment(
                    qimage,
                    custom_name=f"screenshot_{shot_num}.png",
                    current_attachments_count=len(self._pending_attachments),
                )
                if processed is not None:
                    self._pending_attachments.append(processed)
                    self._refresh_preview_bar()
                    self.files_added.emit()
                    return True
                if err_msg:
                    QMessageBox.warning(self, "محدودیت پیوست تصویر", err_msg)
                    return True

        return False

    def remove_attachment(self, attachment_id: str) -> None:
        self._pending_attachments = [a for a in self._pending_attachments if a.id != attachment_id]
        self._refresh_preview_bar()

    def clear(self) -> None:
        self._pending_attachments.clear()
        self._refresh_preview_bar()

    def _refresh_preview_bar(self) -> None:
        for w in self._chip_widgets:
            self.attachment_chips_layout.removeWidget(w)
            w.deleteLater()
        self._chip_widgets.clear()

        if not self._pending_attachments:
            self.attachment_scroll_area.hide()
            self.hide()
            self.attachments_changed.emit([])
            return

        pal = get_theme_palette()
        for att in self._pending_attachments:
            chip = AttachmentChipWidget(att, self.attachment_chips_container)
            chip.apply_theme_style(pal)
            chip.remove_requested.connect(self.remove_attachment)
            self.attachment_chips_layout.insertWidget(self.attachment_chips_layout.count() - 1, chip)
            self._chip_widgets.append(chip)

        self.attachment_scroll_area.show()
        self.show()
        self.attachments_changed.emit(list(self._pending_attachments))

    def apply_theme(self, palette: Optional[Dict[str, str]] = None) -> None:
        """به‌روزرسانی همگام استایل تمام چیپ‌های پیوست با یک بار واکشی پالت تم."""
        pal = palette if isinstance(palette, dict) else get_theme_palette()
        for chip in self._chip_widgets:
            chip.apply_theme_style(pal)


__all__ = [
    "AttachmentChipWidget",
    "_FallbackAttachmentChipWidget",
    "ChatAttachmentsBar",
]