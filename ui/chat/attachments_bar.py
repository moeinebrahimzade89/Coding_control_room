"""
لایه رابط کاربری (Presentation Layer) - نوار پیوست فایل و تصویر (مسیر: ui/chat/attachments_bar.py)

مسئولیت‌ها:
۱. نگهداری لیست فایل‌های پیوست آماده ارسال (`ProcessedAttachment`) و نمایش چیپ‌های شیشه‌ای با دکمه حذف.
۲. باز کردن پنجره انتخاب چندگانه فایل (`open_file_dialog`) و اعتبارسنجی پیوست‌ها از طریق `utils/file_processor.py`.
۳. پردازش فایل‌های کشیده‌شده (`add_files`) و پیست مستقیم تصویر یا فایل از کلیپ‌بورد (`handle_clipboard_paste`).
۴. مخفی شدن خودکار هنگام خالی بودن لیست پیوست‌ها و انتشار سیگنال `attachments_changed(list)`.
"""

from __future__ import annotations

import os
from typing import List, Optional

from PySide6.QtCore import QByteArray, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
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

from ui import widgets as ui_widgets
from ui.chat.styles import build_attachment_chip_stylesheet
from utils.file_processor import (
    MAX_ATTACHMENTS_PER_MESSAGE,
    ProcessedAttachment,
    get_file_dialog_filter,
    process_file_attachment,
    process_qimage_attachment,
    shorten_filename,
)


class _FallbackAttachmentChipWidget(QFrame):
    """
    ویجت چیپ کپسولی شیشه‌ای برای نمایش هر فایل پیوست در نوار پیش‌نمایش بالای کادر تایپ.
    در صورت وجود `AttachmentChipWidget` در `ui/widgets.py` از آن استفاده می‌شود و این کلاس
    تضمین می‌کند برنامه در هر شرایطی بدون خطا اجرا گردد.
    """

    remove_requested = Signal(str)

    def __init__(self, attachment: ProcessedAttachment, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.attachment_id = attachment.id
        self.setObjectName("attachmentChip")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(40)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 8, 4)
        layout.setSpacing(8)

        # ۱. آیکون نوع فایل یا بندانگشتی (Thumbnail) مربعی برای تصاویر
        icon_lbl = QLabel()
        icon_lbl.setFixedSize(28, 28)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        if attachment.category == "image" and attachment.thumbnail_data_url:
            pixmap = self._data_url_to_pixmap(attachment.thumbnail_data_url, 28)
            if not pixmap.isNull():
                icon_lbl.setPixmap(pixmap)
                icon_lbl.setStyleSheet("border-radius: 6px; background: rgba(0,0,0,0.18);")
            else:
                icon_lbl.setText("🖼️")
        else:
            ext_badge, badge_color = self._get_category_badge(attachment)
            icon_lbl.setText(ext_badge)
            icon_lbl.setStyleSheet(
                f"background-color: {badge_color}22; color: {badge_color}; "
                f"border: 1px solid {badge_color}55; border-radius: 6px; "
                f"font-family: Consolas, monospace; font-size: 10px; font-weight: bold;"
            )

        # ۲. نام کوتاه‌شده و حجم فایل
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        name_lbl = QLabel(shorten_filename(attachment.name, 20))
        name_lbl.setObjectName("attachmentChipName")
        name_lbl.setToolTip(f"{attachment.name} ({attachment.size_label})")
        name_lbl.setStyleSheet("font-size: 12px; font-weight: bold; background: transparent; border: none;")

        meta_str = attachment.size_label
        if attachment.category == "pdf" and attachment.page_count > 0:
            meta_str = f"{attachment.page_count} صفحه • {meta_str}"
        size_lbl = QLabel(meta_str)
        size_lbl.setObjectName("attachmentChipMeta")
        size_lbl.setStyleSheet("font-size: 10px; opacity: 0.75; background: transparent; border: none;")

        text_col.addWidget(name_lbl)
        text_col.addWidget(size_lbl)

        # ۳. دکمه حذف دایره‌ای (×)
        remove_btn = QPushButton("×")
        remove_btn.setObjectName("attachmentChipRemoveBtn")
        remove_btn.setFixedSize(20, 20)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.setToolTip("حذف پیوست")
        remove_btn.clicked.connect(lambda: self.remove_requested.emit(self.attachment_id))

        layout.addWidget(icon_lbl)
        layout.addLayout(text_col)
        layout.addWidget(remove_btn)

        self.apply_theme_style()

    @staticmethod
    def _data_url_to_pixmap(data_url: str, size: int) -> QPixmap:
        try:
            if "," in data_url:
                b64_part = data_url.split(",", 1)[1]
                raw = QByteArray.fromBase64(b64_part.encode("ascii"))
                img = QImage.fromData(raw)
                if not img.isNull():
                    return QPixmap.fromImage(
                        img.scaled(
                            size,
                            size,
                            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
        except Exception:
            pass
        return QPixmap()

    @staticmethod
    def _get_category_badge(att: ProcessedAttachment) -> tuple:
        if att.category == "pdf":
            return "PDF", "#ef4444"
        if att.category == "image":
            return "IMG", "#10b981"
        ext = (att.extension or "").lstrip(".").upper()
        color_map = {
            "PY": "#3b82f6",
            "JS": "#eab308",
            "TS": "#2563eb",
            "CPP": "#0284c7",
            "C": "#06b6d4",
            "RS": "#f97316",
            "JAVA": "#ef4444",
            "HTML": "#f97316",
            "CSS": "#8b5cf6",
            "JSON": "#10b981",
            "SQL": "#ec4899",
        }
        badge = ext[:4] if ext else "TXT"
        return badge, color_map.get(ext, "#9a9aa5")

    def apply_theme_style(self) -> None:
        self.setStyleSheet(build_attachment_chip_stylesheet())


class ChatAttachmentsBar(QWidget):
    """نوار افقی اسکرول‌پذیر مدیریت و پیش‌نمایش فایل‌های پیوست در بالای کادر تایپ."""

    attachments_changed = Signal(list)
    files_added = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pending_attachments: List[ProcessedAttachment] = []
        self._chip_widgets: List[QWidget] = []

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

        chip_cls = getattr(ui_widgets, "AttachmentChipWidget", _FallbackAttachmentChipWidget)
        for att in self._pending_attachments:
            try:
                chip = chip_cls(att, self.attachment_chips_container)
            except TypeError:
                chip = _FallbackAttachmentChipWidget(att, self.attachment_chips_container)
            if hasattr(chip, "remove_requested"):
                chip.remove_requested.connect(self.remove_attachment)
            self.attachment_chips_layout.insertWidget(self.attachment_chips_layout.count() - 1, chip)
            self._chip_widgets.append(chip)

        self.attachment_scroll_area.show()
        self.show()
        self.attachments_changed.emit(list(self._pending_attachments))

    def apply_theme(self) -> None:
        for chip in self._chip_widgets:
            if hasattr(chip, "apply_theme_style"):
                chip.apply_theme_style()


__all__ = [
    "_FallbackAttachmentChipWidget",
    "ChatAttachmentsBar",
]