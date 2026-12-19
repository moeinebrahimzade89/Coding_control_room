"""
کامپوننت پنل به‌روزرسانی آفلاین برنامه (App Update Panel) - معماری لایه‌بندی شده (مسیر: ui/update_panel.py)

مسئولیت‌ها:
۱. نمایش وضعیت نسخه فعلی نرم‌افزار (`APP_VERSION`) و مسیر پوشه بکاپ‌های خودکار (`backups/`).
۲. انتخاب بسته به‌روزرسانی `.zip` از طریق `QFileDialog` یا کشیدن و رها کردن مستقیم (Drag & Drop).
۳. بازرسی و اعتبارسنجی بدون استخراج آرشیو از طریق `core.updater.inspect_update_zip` و نمایش خطای شفاف
   درون‌صفحه‌ای در صورت نامعتبر بودن بسته (مانند انتخاب اشتباهی بسته افزونه، Zip Slip یا فایل خراب).
۴. نمایش کارت پیش‌نمایش بسته معتبر شامل شماره نسخه جدید، برچسب رنگی وضعیت مقایسه
   (`upgrade` / `same` / `downgrade`)، تاریخ انتشار، تعداد فایل‌ها، حجم غیرفشرده و فهرست تغییرات (`changelog`).
۵. مدیریت چک‌باکس پشتیبان‌گیری خودکار، نوار پیشرفت مرحله‌ای (`set_busy`)، دیالوگ تاییدیه و انتشار سیگنال
   `update_apply_requested(zip_path: str, create_backup: bool)` به `main.py`.
۶. واکنش‌گرایی کامل بدون اسکرول افقی و همگام‌سازی آنی با تم تاریک/روشن و رنگ تاکیدی برنامه (`apply_theme`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.updater import (
    UpdatePackageInfo,
    get_app_root,
    get_current_app_version,
    inspect_update_zip,
)
from data import storage
from ui.widgets import ACCENTS, RIGHT, THEMES, hex_to_rgb_str


# ===================================================================
# ۱. توابع کمکی پالت رنگی، فرمت‌دهی حجم و ساخت ویجت‌های واکنش‌گرا
# ===================================================================

def _get_theme_palette() -> Dict[str, str]:
    """استخراج توکن‌های رنگی تم فعال و رنگ مکمل برنامه برای هماهنگی کامل با سایر پنل‌ها."""
    theme_mode, accent_key = storage.get_effective_theme_settings()
    th = THEMES.get(theme_mode, THEMES["dark"])
    ac = ACCENTS.get(accent_key, ACCENTS["red"])
    return {
        "theme_mode": theme_mode,
        "bg": th["bg"],
        "panel": th["panel"],
        "border": th["border"],
        "text": th["text"],
        "muted": th["muted"],
        "hover": th["hover"],
        "panel_rgb": th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40"),
        "text_rgb": th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241"),
        "accent": ac["base"],
        "accent_hover": ac["hover"],
        "accent_pressed": ac["pressed"],
        "accent_rgb": ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59"),
    }


def _format_size_bytes(size_bytes: int) -> str:
    """تبدیل حجم بر حسب بایت به رشته خوانا (B / KB / MB)."""
    safe_bytes = max(0, int(size_bytes or 0))
    if safe_bytes < 1024:
        return f"{safe_bytes} B"
    kb = safe_bytes / 1024.0
    if kb < 1024.0:
        return f"{kb:.1f} KB" if kb < 10.0 else f"{int(round(kb))} KB"
    mb = kb / 1024.0
    return f"{mb:.2f} MB"


def _make_responsive_label(
    text: str,
    object_name: str = "",
    word_wrap: bool = True,
) -> QLabel:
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
    """حذف عرض ثابت از دکمه‌ها و اعمال سیاست Expanding برای پر کردن یکنواخت عرض پویای پنل."""
    button.setMinimumWidth(0)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    button.setCursor(Qt.CursorShape.PointingHandCursor)


# ===================================================================
# ۲. کلاس اصلی پنل کشویی به‌روزرسانی برنامه (UpdatePanel)
# ===================================================================

class UpdatePanel(QFrame):
    """
    پنل کشویی به‌روزرسانی آفلاین برنامه CCR از طریق بسته `.zip`.
    درون میزبان کشویی واحد سمت چپ (`left_drawer_stack`) کنار پنل تنظیمات و مدیریت افزونه‌ها قرار می‌گیرد.
    """

    # سیگنال اجرای فرآیند به‌روزرسانی به main.py: (zip_path, create_backup)
    update_apply_requested = Signal(str, bool)
    # سیگنال بستن کشوی سمت چپ
    close_requested = Signal()

    def __init__(
        self,
        app_root: Optional[Path] = None,
        current_version: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._app_root: Path = Path(app_root).resolve() if app_root else get_app_root()
        self._current_version: str = (
            str(current_version).strip() if current_version else get_current_app_version()
        )
        self._selected_package: Optional[UpdatePackageInfo] = None
        self._is_busy: bool = False
        self._is_drag_hover: bool = False
        self._changelog_labels: List[QLabel] = []

        self.setObjectName("updatePanel")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAcceptDrops(True)

        self._init_ui()
        self.apply_theme()
        self.refresh_current_version_info()

    # ---------------------------------------------------------------
    # الف) ساخت ساختار رابط کاربری پنل (کاملاً واکنش‌گرا و بدون اسکرول افقی)
    # ---------------------------------------------------------------

    def _init_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(10, 14, 10, 14)
        root_layout.setSpacing(10)

        # ۱. هدر پنل: عنوان «به‌روزرسانی برنامه»، دکمه بستن کشو و زیرعنوان کوتاه
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self.title_label = _make_responsive_label(
            "به‌روزرسانی برنامه",
            "activeChatLabel",
            word_wrap=False,
        )

        self.btn_close = QPushButton("✖")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setObjectName("sortBtn")
        self.btn_close.setToolTip("بستن پنل به‌روزرسانی")
        self.btn_close.clicked.connect(self._on_close_clicked)

        header_row.addWidget(self.title_label, stretch=1)
        header_row.addWidget(self.btn_close)
        root_layout.addLayout(header_row)

        self.subtitle_label = _make_responsive_label(
            "نصب آفلاین نسخه جدید CCR از طریق فایل فشرده (.zip) با حفظ کامل تاریخچه و تنظیمات.",
            "updateSubtitleLabel",
            word_wrap=True,
        )
        root_layout.addWidget(self.subtitle_label)

        divider_top = QFrame()
        divider_top.setObjectName("divider")
        root_layout.addWidget(divider_top)

        # ناحیه اسکرول عمودی با حذف قطعی نوار اسکرول افقی
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setStyleSheet("background: transparent;")

        self.content_widget = QWidget()
        self.content_widget.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.content_widget.setMinimumWidth(0)
        self.content_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.content_widget.setStyleSheet("background: transparent;")

        content_layout = QVBoxLayout(self.content_widget)
        # حاشیه سمت چپ (۸ پیکسل) جهت فاصله از نوار اسکرول عمودی در چیدمان RTL
        content_layout.setContentsMargins(8, 2, 2, 12)
        content_layout.setSpacing(11)

        # ۲. کارت وضعیت نسخه فعلی و مسیر پوشه بکاپ‌ها
        self.current_info_card = QFrame()
        self.current_info_card.setObjectName("updateCurrentCard")
        self.current_info_card.setMinimumWidth(0)
        self.current_info_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        curr_layout = QVBoxLayout(self.current_info_card)
        curr_layout.setContentsMargins(12, 11, 12, 11)
        curr_layout.setSpacing(6)

        curr_ver_row = QHBoxLayout()
        curr_ver_row.setContentsMargins(0, 0, 0, 0)
        curr_ver_row.setSpacing(8)

        curr_ver_title = _make_responsive_label("نسخه فعلی برنامه:", "fieldLabel", word_wrap=False)
        self.current_version_badge = QLabel(f"v{self._current_version}")
        self.current_version_badge.setObjectName("currentVersionBadge")
        self.current_version_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        curr_ver_row.addWidget(curr_ver_title, stretch=1)
        curr_ver_row.addWidget(self.current_version_badge)
        curr_layout.addLayout(curr_ver_row)

        backup_title = _make_responsive_label("مسیر بکاپ‌های خودکار:", "updateMutedLabel", word_wrap=True)
        self.backup_path_label = _make_responsive_label(
            str(self._app_root / "backups"),
            "updatePathLabel",
            word_wrap=True,
        )
        self.backup_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        curr_layout.addWidget(backup_title)
        curr_layout.addWidget(self.backup_path_label)
        content_layout.addWidget(self.current_info_card)

        # ۳. بخش انتخاب بسته .zip (دکمه انتخاب + کادر Drag & Drop + پیام خطای درون‌صفحه‌ای)
        self.drop_zone_card = QFrame()
        self.drop_zone_card.setObjectName("updateDropZone")
        self.drop_zone_card.setProperty("dragHover", "false")
        self.drop_zone_card.setMinimumWidth(0)
        self.drop_zone_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        drop_layout = QVBoxLayout(self.drop_zone_card)
        drop_layout.setContentsMargins(12, 12, 12, 12)
        drop_layout.setSpacing(8)

        self.btn_select_zip = QPushButton("📦 انتخاب فایل به‌روزرسانی (.zip)")
        self.btn_select_zip.setObjectName("selectUpdateZipBtn")
        self.btn_select_zip.setFixedHeight(38)
        _configure_responsive_button(self.btn_select_zip)
        self.btn_select_zip.setToolTip(
            "انتخاب بسته به‌روزرسانی برنامه CCR با فرمت .zip (حاوی update_manifest.json)"
        )
        self.btn_select_zip.clicked.connect(self._on_select_zip_clicked)
        drop_layout.addWidget(self.btn_select_zip)

        self.drop_hint_label = _make_responsive_label(
            "یا فایل .zip نسخه جدید را بکشید و در این کادر رها کنید.",
            "updateDropHint",
            word_wrap=True,
        )
        self.drop_hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(self.drop_hint_label)

        self.error_label = _make_responsive_label("", "updateErrorBanner", word_wrap=True)
        self.error_label.hide()
        drop_layout.addWidget(self.error_label)

        content_layout.addWidget(self.drop_zone_card)

        # ۴. کارت پیش‌نمایش بسته انتخاب‌شده (مخفی تا پیش از انتخاب یک فایل .zip معتبر)
        self.preview_card = QFrame()
        self.preview_card.setObjectName("updatePreviewCard")
        self.preview_card.setMinimumWidth(0)
        self.preview_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        preview_layout = QVBoxLayout(self.preview_card)
        preview_layout.setContentsMargins(12, 12, 12, 12)
        preview_layout.setSpacing(8)

        prev_header_row = QHBoxLayout()
        prev_header_row.setContentsMargins(0, 0, 0, 0)
        prev_header_row.setSpacing(6)

        self.preview_version_label = _make_responsive_label(
            "نسخه بسته: -",
            "updatePreviewVersion",
            word_wrap=True,
        )
        self.comparison_badge = QLabel("")
        self.comparison_badge.setObjectName("updateBadge_upgrade")
        self.comparison_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        prev_header_row.addWidget(self.preview_version_label, stretch=1)
        prev_header_row.addWidget(self.comparison_badge)
        preview_layout.addLayout(prev_header_row)

        self.preview_file_label = _make_responsive_label("", "updateMutedLabel", word_wrap=True)
        self.preview_meta_label = _make_responsive_label("", "updateMutedLabel", word_wrap=True)
        preview_layout.addWidget(self.preview_file_label)
        preview_layout.addWidget(self.preview_meta_label)

        prev_divider = QFrame()
        prev_divider.setObjectName("divider")
        preview_layout.addWidget(prev_divider)

        changelog_title = _make_responsive_label("تغییرات این نسخه:", "fieldLabel", word_wrap=True)
        preview_layout.addWidget(changelog_title)

        self.changelog_container = QWidget()
        self.changelog_container.setMinimumWidth(0)
        self.changelog_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.changelog_container.setStyleSheet("background: transparent;")
        self.changelog_layout = QVBoxLayout(self.changelog_container)
        self.changelog_layout.setContentsMargins(0, 0, 0, 0)
        self.changelog_layout.setSpacing(4)
        preview_layout.addWidget(self.changelog_container)

        self.btn_clear_selection = QPushButton("تغییر یا لغو بسته انتخاب‌شده")
        self.btn_clear_selection.setObjectName("updateSecondaryBtn")
        self.btn_clear_selection.setFixedHeight(30)
        _configure_responsive_button(self.btn_clear_selection)
        self.btn_clear_selection.clicked.connect(self.reset_selection)
        preview_layout.addWidget(self.btn_clear_selection)

        self.preview_card.hide()
        content_layout.addWidget(self.preview_card)

        # ۵. بخش تنظیمات پشتیبان‌گیری، کادر اطمینان‌بخشی، نوار پیشرفت و دکمه اجرا
        self.action_card = QFrame()
        self.action_card.setObjectName("updateActionCard")
        self.action_card.setMinimumWidth(0)
        self.action_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        action_layout = QVBoxLayout(self.action_card)
        action_layout.setContentsMargins(12, 12, 12, 12)
        action_layout.setSpacing(10)

        self.chk_auto_backup = QCheckBox(
            "پشتیبان‌گیری خودکار از تاریخچه پیام‌ها، حافظه، تنظیمات و افزونه‌ها"
        )
        self.chk_auto_backup.setObjectName("updateBackupCheckBox")
        self.chk_auto_backup.setChecked(True)
        self.chk_auto_backup.setMinimumWidth(0)
        self.chk_auto_backup.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.chk_auto_backup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_backup.setToolTip(
            "پیش از جایگزینی فایل‌ها، یک نسخه پشتیبان تاریخ‌دار از دیتابیس و افزونه‌های شما در پوشه backups ذخیره می‌شود."
        )
        action_layout.addWidget(self.chk_auto_backup)

        # کادر اطلاع‌رسانی و اطمینان‌بخشی درباره حفظ داده‌های کاربر و راه‌اندازی مجدد خودکار
        self.safety_note_frame = QFrame()
        self.safety_note_frame.setObjectName("updateSafetyNote")
        self.safety_note_frame.setMinimumWidth(0)
        self.safety_note_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        safety_layout = QVBoxLayout(self.safety_note_frame)
        safety_layout.setContentsMargins(10, 9, 10, 9)
        safety_layout.setSpacing(4)

        self.safety_note_label = _make_responsive_label(
            "🛡️ تمام پیام‌های ذخیره‌شده، تاریخچه گفتگوها، حافظه میان‌چتی، کارنامه آزمون، "
            "کلیدهای API، تنظیمات ظاهری و افزونه‌های نصب‌شده شما ۱۰۰٪ حفظ می‌شوند. "
            "پس از اتمام نصب، برنامه به‌صورت خودکار مجدداً اجرا خواهد شد.",
            "updateSafetyText",
            word_wrap=True,
        )
        safety_layout.addWidget(self.safety_note_label)
        action_layout.addWidget(self.safety_note_frame)

        # نوار پیشرفت و برچسب وضعیت مرحله‌ای (مخفی تا شروع عملیات)
        self.progress_container = QWidget()
        self.progress_container.setMinimumWidth(0)
        self.progress_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.progress_container.setStyleSheet("background: transparent;")
        prog_layout = QVBoxLayout(self.progress_container)
        prog_layout.setContentsMargins(0, 2, 0, 2)
        prog_layout.setSpacing(5)

        self.status_step_label = _make_responsive_label("", "updateStepStatus", word_wrap=True)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("updateProgressBar")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(16)
        self.progress_bar.setMinimumWidth(0)
        self.progress_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        prog_layout.addWidget(self.status_step_label)
        prog_layout.addWidget(self.progress_bar)
        self.progress_container.hide()
        action_layout.addWidget(self.progress_container)

        # دکمه اصلی نصب و راه‌اندازی مجدد (غیرفعال تا زمان تایید یک بسته معتبر)
        self.btn_apply_update = QPushButton("🚀 نصب و راه‌اندازی مجدد")
        self.btn_apply_update.setObjectName("applyUpdateBtn")
        self.btn_apply_update.setFixedHeight(40)
        self.btn_apply_update.setEnabled(False)
        _configure_responsive_button(self.btn_apply_update)
        self.btn_apply_update.setToolTip(
            "ابتدا یک بسته به‌روزرسانی معتبر (.zip) انتخاب کنید."
        )
        self.btn_apply_update.clicked.connect(self._on_apply_update_clicked)
        action_layout.addWidget(self.btn_apply_update)

        content_layout.addWidget(self.action_card)
        content_layout.addStretch(1)

        self.scroll_area.setWidget(self.content_widget)
        root_layout.addWidget(self.scroll_area, stretch=1)

    # ---------------------------------------------------------------
    # ب) انتخاب فایل، پشتیبانی Drag & Drop و اعتبارسنجی بسته .zip
    # ---------------------------------------------------------------

    def _on_close_clicked(self) -> None:
        if not self._is_busy:
            self.close_requested.emit()

    def _on_select_zip_clicked(self) -> None:
        if self._is_busy:
            return
        zip_path, _ = QFileDialog.getOpenFileName(
            self,
            "انتخاب بسته به‌روزرسانی برنامه CCR",
            "",
            "فایل‌های فشرده (*.zip)",
        )
        if zip_path:
            self.load_update_zip(zip_path)

    def load_update_zip(self, zip_path: str) -> bool:
        """
        بازرسی امن فایل `.zip` انتخاب‌شده بدون استخراج روی دیسک و به‌روزرسانی کارت پیش‌نمایش
        یا نمایش پیام خطای دقیق درون‌صفحه‌ای.
        """
        if self._is_busy:
            return False

        self.clear_error()
        self._current_version = get_current_app_version()
        self.refresh_current_version_info()

        try:
            info = inspect_update_zip(zip_path, self._current_version)
        except Exception as exc:
            self._selected_package = None
            self.preview_card.hide()
            self.btn_apply_update.setEnabled(False)
            self.btn_apply_update.setToolTip("ابتدا یک بسته به‌روزرسانی معتبر (.zip) انتخاب کنید.")
            self.show_error(str(exc))
            return False

        self._selected_package = info
        self._populate_preview_card(info)
        self.preview_card.show()
        self.btn_apply_update.setEnabled(True)
        self.btn_apply_update.setToolTip(
            f"نصب نسخه {info.version} و راه‌اندازی مجدد خودکار برنامه"
        )
        return True

    def _populate_preview_card(self, info: UpdatePackageInfo) -> None:
        """پر کردن فیلدهای کارت پیش‌نمایش بر اساس متادیتای اعتبارسنجی‌شده بسته."""
        self.preview_version_label.setText(f"نسخه جدید: v{info.version}")

        badge_meta = {
            "upgrade": ("ارتقا به نسخه جدید", "upgrade"),
            "same": ("نصب مجدد همین نسخه", "same"),
            "downgrade": ("بازگشت به نسخه قدیمی‌تر", "downgrade"),
        }
        badge_text, badge_key = badge_meta.get(info.comparison, ("بسته معتبر", "upgrade"))
        self.comparison_badge.setText(badge_text)
        self.comparison_badge.setObjectName(f"updateBadge_{badge_key}")
        self.comparison_badge.style().unpolish(self.comparison_badge)
        self.comparison_badge.style().polish(self.comparison_badge)

        file_name = Path(info.zip_path).name
        self.preview_file_label.setText(f"فایل انتخاب‌شده: {file_name}")

        meta_parts: List[str] = []
        if info.release_date:
            meta_parts.append(f"تاریخ انتشار: {info.release_date}")
        meta_parts.append(f"تعداد فایل‌ها: {info.file_count:,}")
        meta_parts.append(f"حجم غیرفشرده: {_format_size_bytes(info.total_size_bytes)}")
        self.preview_meta_label.setText("  •  ".join(meta_parts))

        # بازسازی فهرست بولت‌دار تغییرات (changelog) با شکستن خودکار خطوط
        for lbl in self._changelog_labels:
            self.changelog_layout.removeWidget(lbl)
            lbl.deleteLater()
        self._changelog_labels.clear()

        notes = info.changelog if info.changelog else ["توضیحی برای تغییرات این نسخه ثبت نشده است."]
        for note in notes:
            item_lbl = _make_responsive_label(f"• {note}", "updateChangelogItem", word_wrap=True)
            self.changelog_layout.addWidget(item_lbl)
            self._changelog_labels.append(item_lbl)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if not self._is_busy:
            mime = event.mimeData()
            if mime and mime.hasUrls():
                for url in mime.urls():
                    if url.isLocalFile() and url.toLocalFile().lower().endswith(".zip"):
                        self._set_drag_hover(True)
                        event.acceptProposedAction()
                        return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_drag_hover(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_hover(False)
        if not self._is_busy:
            mime = event.mimeData()
            if mime and mime.hasUrls():
                for url in mime.urls():
                    if url.isLocalFile() and url.toLocalFile().lower().endswith(".zip"):
                        event.acceptProposedAction()
                        self.load_update_zip(url.toLocalFile())
                        return
        super().dropEvent(event)

    def _set_drag_hover(self, active: bool) -> None:
        if self._is_drag_hover == active:
            return
        self._is_drag_hover = active
        self.drop_zone_card.setProperty("dragHover", "true" if active else "false")
        self.drop_zone_card.style().unpolish(self.drop_zone_card)
        self.drop_zone_card.style().polish(self.drop_zone_card)

    # ---------------------------------------------------------------
    # ج) تاییدیه نهایی کاربر و انتشار سیگنال اعمال به‌روزرسانی
    # ---------------------------------------------------------------

    def _on_apply_update_clicked(self) -> None:
        if self._is_busy or self._selected_package is None:
            return

        info = self._selected_package
        create_backup = self.chk_auto_backup.isChecked()

        extra_notice = ""
        if info.comparison == "downgrade":
            extra_notice = (
                "\n⚠️ هشدار: نسخه انتخاب‌شده قدیمی‌تر از نسخه فعلی شماست. "
                "آیا از بازگشت به نسخه قدیمی‌تر مطمئن هستید؟\n"
            )
        elif info.comparison == "same":
            extra_notice = "\nℹ️ نسخه انتخاب‌شده با نسخه فعلی یکسان است و فایل‌های برنامه مجدداً نصب خواهند شد.\n"

        backup_line = (
            "• پشتیبان‌گیری خودکار در پوشه backups انجام خواهد شد."
            if create_backup
            else "• پشتیبان‌گیری خودکار غیرفعال شده است (با این حال داده‌های کاربر دست‌نخورده می‌مانند)."
        )

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("تایید نصب به‌روزرسانی برنامه")
        msg_box.setIcon(
            QMessageBox.Icon.Warning
            if info.comparison == "downgrade"
            else QMessageBox.Icon.Question
        )
        msg_box.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        msg_box.setText(
            f"آیا مایلید برنامه از نسخه v{self._current_version} به نسخه v{info.version} به‌روزرسانی شود؟"
            f"{extra_notice}\n"
            f"{backup_line}\n"
            "• برنامه به‌طور موقت بسته شده، فایل‌های نسخه جدید جایگزین می‌شوند و سپس برنامه به‌صورت خودکار مجدداً اجرا می‌گردد."
        )
        btn_confirm = msg_box.addButton("بله، نصب و راه‌اندازی مجدد", QMessageBox.ButtonRole.AcceptRole)
        msg_box.addButton("انصراف", QMessageBox.ButtonRole.RejectRole)
        msg_box.setDefaultButton(btn_confirm)
        msg_box.exec()

        if msg_box.clickedButton() != btn_confirm:
            return

        self.update_apply_requested.emit(info.zip_path, create_backup)

    # ---------------------------------------------------------------
    # د) متدهای عمومی کنترل وضعیت، خطا و همگام‌سازی تم
    # ---------------------------------------------------------------

    def set_busy(self, busy: bool, status_text: str = "", progress: int = 0) -> None:
        """
        نمایش حالت انتظار و مراحل پیشرفت آماده‌سازی به‌روزرسانی از `main.py`
        و قفل کردن کنترل‌های پنل تا پایان عملیات یا بازیابی پس از خطا.
        """
        self._is_busy = bool(busy)
        safe_progress = max(0, min(100, int(progress or 0)))

        self.btn_select_zip.setEnabled(not self._is_busy)
        self.btn_clear_selection.setEnabled(not self._is_busy)
        self.chk_auto_backup.setEnabled(not self._is_busy)
        self.btn_close.setEnabled(not self._is_busy)
        self.btn_apply_update.setEnabled((not self._is_busy) and (self._selected_package is not None))

        if self._is_busy:
            self.btn_apply_update.setText("⏳ در حال آماده‌سازی به‌روزرسانی...")
            self.status_step_label.setText(status_text or "در حال آماده‌سازی...")
            self.progress_bar.setValue(safe_progress)
            self.progress_container.show()
        else:
            self.btn_apply_update.setText("🚀 نصب و راه‌اندازی مجدد")
            self.progress_bar.setValue(0)
            self.status_step_label.setText("")
            self.progress_container.hide()

    def show_error(self, message: str) -> None:
        """نمایش پیام خطای خوانا درون کادر خطای صفحه."""
        clean_msg = str(message or "").strip()
        if not clean_msg:
            self.clear_error()
            return
        self.error_label.setText(f"⚠️ {clean_msg}")
        self.error_label.show()

    def clear_error(self) -> None:
        """مخفی کردن پیام خطای درون‌صفحه‌ای."""
        self.error_label.clear()
        self.error_label.hide()

    def reset_selection(self) -> None:
        """پاک کردن بسته انتخاب‌شده و بازگشت به حالت اولیه انتخاب فایل."""
        if self._is_busy:
            return
        self._selected_package = None
        self.preview_card.hide()
        self.clear_error()
        self.btn_apply_update.setEnabled(False)
        self.btn_apply_update.setToolTip("ابتدا یک بسته به‌روزرسانی معتبر (.zip) انتخاب کنید.")

    def refresh_current_version_info(self) -> None:
        """به‌روزرسانی نمایش نسخه فعلی و مسیر پوشه بکاپ‌ها."""
        self._current_version = get_current_app_version()
        self.current_version_badge.setText(f"v{self._current_version}")
        self.backup_path_label.setText(str(self._app_root / "backups"))

    def apply_theme(self, *_args, **_kwargs) -> None:
        """به‌روزرسانی کامل استایل‌های پنل متناسب با تم تاریک/روشن و رنگ تاکیدی فعال برنامه."""
        pal = _get_theme_palette()
        self.setStyleSheet(f"""
            QFrame#updatePanel {{
                background-color: transparent;
                border: none;
            }}
            QLabel#updateSubtitleLabel,
            QLabel#updateMutedLabel,
            QLabel#updateDropHint {{
                color: {pal['muted']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
            QLabel#updatePathLabel {{
                color: {pal['text']};
                background-color: rgba({pal['text_rgb']}, 0.05);
                border: 1px solid {pal['border']};
                border-radius: 6px;
                padding: 5px 8px;
                font-family: Consolas, "Courier New", monospace;
                font-size: 10.5px;
            }}
            QLabel#currentVersionBadge {{
                background-color: rgba({pal['accent_rgb']}, 0.16);
                color: {pal['accent']};
                border: 1px solid rgba({pal['accent_rgb']}, 0.42);
                border-radius: 9px;
                padding: 2px 10px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QFrame#updateCurrentCard,
            QFrame#updatePreviewCard,
            QFrame#updateActionCard {{
                background-color: rgba({pal['panel_rgb']}, 0.82);
                border: 1px solid {pal['border']};
                border-radius: 10px;
            }}
            QFrame#updateDropZone {{
                background-color: rgba({pal['panel_rgb']}, 0.65);
                border: 1.5px dashed {pal['border']};
                border-radius: 10px;
            }}
            QFrame#updateDropZone[dragHover="true"] {{
                background-color: rgba({pal['accent_rgb']}, 0.12);
                border: 1.5px dashed {pal['accent']};
            }}
            QPushButton#selectUpdateZipBtn,
            QPushButton#applyUpdateBtn {{
                background-color: {pal['accent']};
                color: #ffffff;
                border: none;
                border-radius: 8px;
                padding: 7px 12px;
                font-size: 12.5px;
                font-weight: bold;
            }}
            QPushButton#selectUpdateZipBtn:hover:enabled,
            QPushButton#applyUpdateBtn:hover:enabled {{
                background-color: {pal['accent_hover']};
            }}
            QPushButton#selectUpdateZipBtn:pressed:enabled,
            QPushButton#applyUpdateBtn:pressed:enabled {{
                background-color: {pal['accent_pressed']};
            }}
            QPushButton#selectUpdateZipBtn:disabled,
            QPushButton#applyUpdateBtn:disabled {{
                background-color: rgba({pal['text_rgb']}, 0.12);
                color: {pal['muted']};
            }}
            QPushButton#updateSecondaryBtn {{
                background-color: rgba({pal['text_rgb']}, 0.07);
                color: {pal['text']};
                border: 1px solid {pal['border']};
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 11.5px;
            }}
            QPushButton#updateSecondaryBtn:hover:enabled {{
                background-color: rgba({pal['text_rgb']}, 0.13);
                border: 1px solid {pal['accent']};
            }}
            QLabel#updateErrorBanner {{
                color: #ef4444;
                background-color: rgba(239, 68, 68, 0.12);
                border: 1px solid rgba(239, 68, 68, 0.42);
                border-radius: 7px;
                padding: 7px 9px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QLabel#updatePreviewVersion {{
                color: {pal['text']};
                font-size: 13px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#updateBadge_upgrade {{
                background-color: rgba(16, 185, 129, 0.16);
                color: #10b981;
                border: 1px solid rgba(16, 185, 129, 0.45);
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QLabel#updateBadge_same {{
                background-color: rgba(59, 130, 246, 0.16);
                color: #3b82f6;
                border: 1px solid rgba(59, 130, 246, 0.42);
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QLabel#updateBadge_downgrade {{
                background-color: rgba(245, 158, 11, 0.18);
                color: #f59e0b;
                border: 1px solid rgba(245, 158, 11, 0.48);
                border-radius: 9px;
                padding: 2px 8px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QLabel#updateChangelogItem {{
                color: {pal['text']};
                font-size: 11.5px;
                line-height: 1.5;
                background: transparent;
                border: none;
            }}
            QCheckBox#updateBackupCheckBox {{
                color: {pal['text']};
                font-size: 11.5px;
                font-weight: bold;
                spacing: 7px;
                background: transparent;
            }}
            QCheckBox#updateBackupCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid rgba({pal['text_rgb']}, 0.34);
                background-color: rgba({pal['panel_rgb']}, 0.92);
            }}
            QCheckBox#updateBackupCheckBox::indicator:checked {{
                background-color: #10b981;
                border: 1px solid #10b981;
            }}
            QFrame#updateSafetyNote {{
                background-color: rgba(16, 185, 129, 0.09);
                border: 1px solid rgba(16, 185, 129, 0.32);
                border-radius: 8px;
            }}
            QLabel#updateSafetyText {{
                color: {pal['text']};
                font-size: 11px;
                line-height: 1.5;
                background: transparent;
                border: none;
            }}
            QLabel#updateStepStatus {{
                color: {pal['accent']};
                font-size: 11.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QProgressBar#updateProgressBar {{
                background-color: rgba({pal['text_rgb']}, 0.08);
                border: 1px solid {pal['border']};
                border-radius: 7px;
                color: {pal['text']};
                text-align: center;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QProgressBar#updateProgressBar::chunk {{
                background-color: {pal['accent']};
                border-radius: 6px;
            }}
        """)

    def reload_theme(self) -> None:
        """نام معادل جهت همخوانی با سایر پنل‌های رابط کاربری در `MainWindow._apply_styles`."""
        self.apply_theme()


__all__ = [
    "UpdatePanel",
]