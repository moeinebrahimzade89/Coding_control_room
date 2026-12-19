"""
کامپوننت پنل گفتگوی مرکزی (Chat Panel - Facade & Coordinator)
معماری لایه‌بندی شده (مسیر: ui/chat_panel.py)

مسئولیت: لایه هماهنگ‌کننده و نما (Facade) میان `main.py` و چهار زیرمجموعه مستقل درون `ui/chat/`:
  - `ChatHeaderBar` (`ui/chat/header_bar.py`): نوار بالای انتخاب زبان و مدل
  - `ChatViewController` (`ui/chat/view_controller.py`): کنترلر نمای وب و پل `QWebChannel`
  - `ChatAttachmentsBar` (`ui/chat/attachments_bar.py`): نوار پیوست فایل/تصویر و Drag & Drop
  - `ChatInputBar` (`ui/chat/input_bar.py`): کادر ورودی چندخطی و دکمه‌های حالت

حفظ ۱۰۰ درصدی سازگاری معکوس با `main.py` و سایر ماژول‌ها:
تمام سیگنال‌ها، متدهای عمومی، `@property`های ویجت‌های فرزند، کلاس‌های بازصادرشده و
منطق Multi-Session / Workers / Export / Memory / Skill Profile بدون هیچ تغییر رفتاری حفظ شده‌اند.
"""

from __future__ import annotations

import copy
import ctypes
import os
import re
import sys
import traceback
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    QThread,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from core import config
from core.workers import (
    ColorWorker,
    DocDecisionWorker,
    DocSearchWorker,
    SuggestionWorker,
    TitleWorker,
)
from data import storage
from ui.chat import (
    ChatAttachmentsBar,
    ChatHeaderBar,
    ChatInputBar,
    ChatViewController,
    ChatWebBridge,
    ChatWebView,
    InteractiveWebPage,
    _FallbackAttachmentChipWidget,
    build_api_messages_payload,
    build_message_export_payload,
    build_pdf_export_content,
    build_transcript_payload,
    parse_all_interactive_blocks,
)
from ui.widgets import get_theme_palette
from utils.file_processor import (
    build_prompt_with_text_attachments,
    strip_attached_file_tags_for_display,
)
from utils.font_manager import ensure_local_assets, get_uninstalled_fonts
from utils.pdf_exporter import PdfExporter


CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)

_PDF_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_PDF_WHITESPACE_RE = re.compile(r"\s+")
_PDF_WINDOWS_RESERVED_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
})


class ChatWidget(QWidget):
    """نمای مرکزی گفتگوی CCR (لایه Facade هماهنگ‌کننده اجزای `ui/chat/` و چرخه Multi-Session)."""

    chat_created = Signal(dict)
    chat_activity_updated = Signal(str, str)  # (chat_id, updated_at)
    title_generated = Signal(str, str)
    color_generated = Signal(str, str)
    chat_discarded = Signal(str)
    skill_profile_toggled = Signal(bool)
    memory_sync_requested = Signal(str)
    chat_memory_toggled = Signal(bool)
    edit_message_requested = Signal(int, str)
    export_markdown_requested = Signal(int)
    export_dir_changed = Signal(str)
    code_copied = Signal()

    MEMORY_SYNC_MESSAGE_THRESHOLD = 6

    # ---------------------------------------------------------------
    # خواص انیمیشن و دسترسی‌های سازگار با نسخه قبلی (Backward Compatibility)
    # ---------------------------------------------------------------

    @property
    def current_chat_id(self) -> str:
        if isinstance(self.current_chat, dict):
            return str(self.current_chat.get("id", "") or "")
        return ""

    @property
    def active_chat_label(self):
        return self.header_bar.active_chat_label

    @property
    def lang_combo(self):
        return self.header_bar.lang_combo

    @property
    def model_combo(self):
        return self.header_bar.model_combo

    @property
    def web_view(self):
        return self.view_controller.web_view

    @property
    def web_page(self):
        return self.view_controller.web_page

    @property
    def web_bridge(self):
        return self.view_controller.web_bridge

    @property
    def web_channel(self):
        return self.view_controller.web_channel

    @property
    def desc_text(self):
        return self.input_bar.desc_text

    @property
    def input_edit(self):
        return self.input_bar.desc_text

    @property
    def submit_btn(self):
        return self.input_bar.submit_btn

    @property
    def send_btn(self):
        return self.input_bar.submit_btn

    @property
    def attach_btn(self):
        return self.input_bar.attach_btn

    @property
    def skill_profile_btn(self):
        return self.input_bar.skill_profile_btn

    @property
    def memory_toggle_btn(self):
        return self.input_bar.memory_toggle_btn

    @property
    def input_container(self):
        return self.input_bar

    @property
    def btn_spinner(self):
        return self.input_bar.btn_spinner

    @property
    def attachment_scroll_area(self):
        return self.attachments_bar.attachment_scroll_area

    def get_focus_progress(self) -> float:
        return self._focus_progress

    def set_focus_progress(self, val: float) -> None:
        self._focus_progress = float(val)
        self._update_input_margins()

    focusProgress = Property(float, get_focus_progress, set_focus_progress)

    def get_chat_state_progress(self) -> float:
        return self._chat_state_progress

    def set_chat_state_progress(self, val: float) -> None:
        self._chat_state_progress = float(val)
        self._update_input_margins()

    chatStateProgress = Property(float, get_chat_state_progress, set_chat_state_progress)

    # ---------------------------------------------------------------
    # سازنده و راه‌اندازی زیرمجموعه‌ها
    # ---------------------------------------------------------------

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatPanel")
        self.setAcceptDrops(True)

        self.current_chat: Optional[Dict[str, Any]] = None
        self.pdf_export_dir: Optional[str] = None
        self.pdf_exporter: Optional[PdfExporter] = None
        self._active_pdf_exporters: List[PdfExporter] = []
        self._active_pdf_paths: Dict[PdfExporter, str] = {}
        self.plugin_manager: Optional[Any] = None

        self._pending_render: bool = False
        self._skeleton_loaders: Dict[tuple, bool] = {}
        self._session_multimodal_cache: Dict[tuple, List[str]] = {}

        self._has_skill_profile: bool = False
        self._global_memory_available: bool = (
            storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
        )
        self._memory_enabled: bool = self._global_memory_available
        self._chat_memory_preference: bool = self._global_memory_available

        # مدیریت وضعیت چندگانه (Multi-Session State Manager)
        self._chat_states: Dict[str, Dict[str, Any]] = {}
        self._orphaned_threads: List[QThread] = []
        self._bg_jobs: List[QThread] = []

        self._focus_progress: float = 0.0
        self.focus_anim = QPropertyAnimation(self, b"focusProgress", self)
        self.focus_anim.setDuration(250)
        self.focus_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._chat_state_progress: float = 1.0
        self.state_anim = QPropertyAnimation(self, b"chatStateProgress", self)
        self.state_anim.setDuration(600)
        self.state_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

        ensure_local_assets()
        self._build_ui()
        self._connect_subcomponents()

        self.refresh_skill_profile_state()
        self.set_global_memory_available(self._global_memory_available)
        self.reload_chat_settings()
        self._adjust_input_height()

        QTimer.singleShot(1000, self, self._check_and_request_admin_for_fonts)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(10)

        self.header_bar = ChatHeaderBar(self)
        layout.addWidget(self.header_bar)

        self.view_controller = ChatViewController(self)
        layout.addWidget(self.view_controller, stretch=1)

        self.input_bar = ChatInputBar(self)
        self.attachments_bar = ChatAttachmentsBar(self.input_bar)
        self.input_bar.set_top_widget(self.attachments_bar)
        self.input_bar.set_paste_handler(self.attachments_bar.handle_clipboard_paste)

        self.input_wrapper = QWidget(self)
        self.input_wrapper_layout = QHBoxLayout(self.input_wrapper)
        self.input_wrapper_layout.addWidget(self.input_bar)
        self._update_input_margins()

        layout.addWidget(self.input_wrapper)
        self._sync_input_expanded_height()

    def _connect_subcomponents(self) -> None:
        # اتصال سیگنال‌های کنترلر نمای وب
        self.view_controller.page_ready.connect(self._on_web_page_ready)
        self.view_controller.action_requested.connect(self.on_transcript_action)
        self.view_controller.interactive_action_requested.connect(self._on_interactive_action)
        self.view_controller.regenerate_mode_requested.connect(self._regenerate_response)
        self.view_controller.custom_context_action_requested.connect(self._on_custom_context_action)
        self.view_controller.files_dropped.connect(self.attachments_bar.add_files)
        self.view_controller.edit_message_requested.connect(self.edit_message_requested.emit)
        self.view_controller.export_pdf_requested.connect(self._export_pdf_chromium)
        self.view_controller.export_markdown_requested.connect(self._request_markdown_export)
        self.view_controller.code_copied.connect(self.code_copied.emit)

        # اتصال سیگنال‌های نوار ورودی و پیوست‌ها
        self.input_bar.submit_requested.connect(self.on_submit)
        self.input_bar.attach_requested.connect(self.attachments_bar.open_file_dialog)
        self.input_bar.skill_profile_clicked.connect(self._on_skill_profile_btn_clicked)
        self.input_bar.memory_toggle_clicked.connect(self._on_memory_toggle_btn_clicked)
        self.input_bar.focus_changed.connect(self._on_input_focus_changed)
        self.input_bar.height_changed.connect(self._update_input_margins)
        self.input_bar.expanded_changed.connect(lambda _: self._update_input_margins())

        self.attachments_bar.attachments_changed.connect(lambda _: self._adjust_input_height())
        self.attachments_bar.files_added.connect(self.input_bar.focus_input)

    # ---------------------------------------------------------------
    # مدیریت چیدمان، انیمیشن، تم و Drag & Drop روی کل سطح پنل
    # ---------------------------------------------------------------

    def _on_input_focus_changed(self, has_focus: bool) -> None:
        self.focus_anim.stop()
        self.focus_anim.setEndValue(1.0 if has_focus else 0.0)
        self.focus_anim.start()

    def _adjust_input_height(self, _=None) -> None:
        if hasattr(self, "input_bar"):
            self.input_bar.adjust_height()

    def _sync_input_expanded_height(self) -> None:
        """محاسبه سقف ارتفاع پویای کادر ورودی در حالت بزرگ‌نمایی متناسب با ارتفاع پنجره."""
        if not hasattr(self, "input_bar") or self.input_bar is None:
            return
        max_h = max(260, min(560, int(self.height() * 0.58)))
        self.input_bar.set_max_expanded_height(max_h)

    def _update_input_margins(self) -> None:
        if not hasattr(self, "input_wrapper_layout"):
            return

        base_bottom = 10 + int(15 * self._focus_progress)
        win = self.window()
        if win is not None and win.isMaximized():
            base_side = int(self.width() * 0.075)
        else:
            base_side = 0

        input_h = self.input_bar.height() if hasattr(self, "input_bar") else 135
        is_expanded = (
            self.input_bar.is_expanded()
            if hasattr(self, "input_bar") and hasattr(self.input_bar, "is_expanded")
            else False
        )
        center_bottom_offset = max(0, (self.height() - input_h) // 2)
        center_side_offset = int(self.width() * (0.05 if is_expanded else 0.15))

        final_bottom = base_bottom + int(center_bottom_offset * self._chat_state_progress)
        final_side = base_side + int(center_side_offset * self._chat_state_progress)
        self.input_wrapper_layout.setContentsMargins(final_side, 5, final_side, final_bottom)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._sync_input_expanded_height()
        self._update_input_margins()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.ApplicationFontChange):
            self.reload_chat_settings()
        super().changeEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData() and event.mimeData().hasUrls():
            if any(u.isLocalFile() for u in event.mimeData().urls()):
                event.acceptProposedAction()
                return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData() and event.mimeData().hasUrls():
            if any(u.isLocalFile() for u in event.mimeData().urls()):
                event.acceptProposedAction()
                return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData() and event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.attachments_bar.add_files(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def reload_chat_settings(self) -> None:
        """آبشار به‌روزرسانی تم و فونت به تمامی زیرمجموعه‌های بومی و نمای وب."""
        pal = get_theme_palette()
        self.header_bar.apply_theme(pal)
        self.attachments_bar.apply_theme(pal)
        self.input_bar.apply_theme()
        self.view_controller.apply_theme()

    # ---------------------------------------------------------------
    # مدیریت وضعیت Multi-Session، پلاگین و وضعیت تولید
    # ---------------------------------------------------------------

    def _get_state(self, chat_id: str) -> Dict[str, Any]:
        if chat_id not in self._chat_states:
            self._chat_states[chat_id] = {
                "is_processing": False,
                "is_edit_resend": False,
                "regen_idx": -1,
                "regen_mode": "normal",
                "backup_messages": None,
                "worker": None,
                "request_token": None,
                "thread": None,
            }
        return self._chat_states[chat_id]

    def set_plugin_manager(self, plugin_manager: Any) -> None:
        self.plugin_manager = plugin_manager

    def is_chat_processing(self, chat_id: Optional[str] = None) -> bool:
        target_cid = str(chat_id or self.current_chat_id or "").strip()
        if not target_cid:
            return False
        state = self._chat_states.get(target_cid)
        return bool(state and state.get("is_processing"))

    def set_generating_state(self, is_generating: bool) -> None:
        self.view_controller.set_generating_state(bool(is_generating))

    def cancel_active_edit(self) -> None:
        self.view_controller.cancel_active_edit()

    def _start_inline_edit_by_index(self, idx: int) -> None:
        if not self.current_chat or not self.view_controller.is_loaded:
            return
        if self.is_chat_processing(self.current_chat_id):
            return
        messages = self.current_chat.get("messages", [])
        if idx < 0 or idx >= len(messages):
            return
        msg = messages[idx]
        if msg.get("role") != "user":
            return
        msg_id = msg.get("id")
        if isinstance(msg_id, int) and msg_id > 0:
            self.view_controller.start_inline_edit_by_msg_id(msg_id)

    def _has_active_worker_for_chat(self, chat_id: str) -> bool:
        if not chat_id:
            return False
        state = self._chat_states.get(chat_id)
        if state:
            if state.get("is_processing"):
                return True
            main_worker = state.get("worker")
            if main_worker is not None and hasattr(main_worker, "isRunning") and main_worker.isRunning():
                return True
        for job in list(self._bg_jobs):
            try:
                if getattr(job, "chat_id", None) == chat_id and hasattr(job, "isRunning") and job.isRunning():
                    return True
            except RuntimeError:
                continue
        return False

    def _clear_multimodal_cache_for_chat(self, chat_id: str, min_msg_idx: int = 0) -> None:
        """پاک‌سازی تصاویر Base64 نگهداری‌شده در کش چندوجهی برای یک گفتگو از اندیس مشخص به بعد."""
        if not chat_id:
            return
        stale_keys = [
            key
            for key in list(self._session_multimodal_cache.keys())
            if isinstance(key, tuple)
            and len(key) == 2
            and key[0] == chat_id
            and key[1] >= min_msg_idx
        ]
        for key in stale_keys:
            self._session_multimodal_cache.pop(key, None)

    def _cancel_doc_workers_for_chat(self, chat_id: str, min_msg_idx: int = 0) -> None:
        """لغو ایمن ورکرهای مستندات (`DocDecisionWorker`/`DocSearchWorker`) و پاک‌سازی اسکلت لودینگ مرتبط."""
        if not chat_id:
            return
        for job in list(self._bg_jobs):
            try:
                if (
                    isinstance(job, (DocDecisionWorker, DocSearchWorker))
                    and getattr(job, "chat_id", "") == chat_id
                    and int(getattr(job, "msg_idx", -1)) >= min_msg_idx
                ):
                    if hasattr(job, "cancel"):
                        job.cancel()
            except (RuntimeError, ValueError, TypeError):
                continue

        is_active = bool(self.current_chat and str(self.current_chat.get("id", "")) == chat_id)
        for key in list(self._skeleton_loaders.keys()):
            if isinstance(key, tuple) and len(key) == 2 and key[0] == chat_id and key[1] >= min_msg_idx:
                self._skeleton_loaders.pop(key, None)
                if is_active:
                    self.view_controller.remove_skeleton(key[1])

    def _cancel_aux_workers_for_chat(self, chat_id: str) -> None:
        """لغو تمام ورکرهای فرعی (عنوان، رنگ و مستندات) متعلق به یک گفتگو و پاک‌سازی اسکلت‌های آن."""
        if not chat_id:
            return
        for job in list(self._bg_jobs):
            try:
                if (
                    isinstance(job, (TitleWorker, ColorWorker, DocDecisionWorker, DocSearchWorker))
                    and getattr(job, "chat_id", "") == chat_id
                ):
                    if hasattr(job, "cancel"):
                        job.cancel()
            except RuntimeError:
                continue

        is_active = bool(self.current_chat and str(self.current_chat.get("id", "")) == chat_id)
        for key in list(self._skeleton_loaders.keys()):
            if isinstance(key, tuple) and len(key) == 2 and key[0] == chat_id:
                self._skeleton_loaders.pop(key, None)
                if is_active:
                    self.view_controller.remove_skeleton(key[1])

    def _reset_empty_active_chat(self, chat_id: str, restored_text: str = "") -> None:
        """بازگرداندن ایمن پنل به حالت گفتگوی جدید هنگام خالی ماندن چت فعال پس از لغو یا خطای پیام اول."""
        self._cancel_aux_workers_for_chat(chat_id)
        self._clear_multimodal_cache_for_chat(chat_id, 0)
        self._chat_states.pop(chat_id, None)
        try:
            storage.delete_chat(chat_id)
        except Exception:
            traceback.print_exc()

        self.current_chat = None
        self.header_bar.set_new_chat_mode()
        self.set_chat_memory_enabled(self.is_global_memory_available())
        self.set_generating_state(False)
        self.input_bar.stop_spinner()
        self.view_controller.clear_transcript()
        if restored_text:
            self.input_bar.set_text(restored_text)
        self._adjust_input_height()

        self.state_anim.stop()
        self.state_anim.setEndValue(1.0)
        self.state_anim.start()
        self.chat_discarded.emit(chat_id)

    def cleanup_deleted_chat(self, chat_id: str) -> None:
        """
        لغو ایمن تمام ورکرهای فعال/فرعی و پاک‌سازی وضعیت و کش تصاویر هنگام حذف یک گفتگو از سایدبار
        (اعم از گفتگوی فعال یا گفتگوی در حال پردازش در پس‌زمینه).
        """
        clean_id = str(chat_id or "").strip()
        if not clean_id:
            return

        state = self._chat_states.pop(clean_id, None)
        if isinstance(state, dict):
            state["is_processing"] = False
            state["request_token"] = None
            worker = state.get("worker")
            state["worker"] = None
            if worker is not None:
                if hasattr(worker, "cancel"):
                    worker.cancel()
                try:
                    if worker.isRunning() and worker not in self._orphaned_threads:
                        self._orphaned_threads.append(worker)
                except RuntimeError:
                    pass

        self._cancel_aux_workers_for_chat(clean_id)
        self._clear_multimodal_cache_for_chat(clean_id, 0)

    def _cleanup_abandoned_chat(self, old_chat_id: str) -> None:
        if not old_chat_id:
            return
        try:
            if self._has_active_worker_for_chat(old_chat_id):
                return
            chat_record = storage.get_chat_by_id(old_chat_id)
            if chat_record is None:
                self._chat_states.pop(old_chat_id, None)
                self._clear_multimodal_cache_for_chat(old_chat_id, 0)
                self._cancel_aux_workers_for_chat(old_chat_id)
                return
            if not chat_record.get("messages"):
                storage.delete_chat(old_chat_id)
                self._chat_states.pop(old_chat_id, None)
                self._clear_multimodal_cache_for_chat(old_chat_id, 0)
                self._cancel_aux_workers_for_chat(old_chat_id)
                self.chat_discarded.emit(old_chat_id)
        except Exception:
            traceback.print_exc()

    # ---------------------------------------------------------------
    # کنترل دکمه‌های نتایج آزمون تعیین سطح و حافظه بلندمدت میان‌چتی
    # ---------------------------------------------------------------

    def refresh_skill_profile_state(
        self,
        has_profile: Optional[bool] = None,
        enabled: Optional[bool] = None,
    ) -> None:
        if has_profile is None:
            try:
                has_profile = bool(storage.get_skill_profile()) if hasattr(storage, "get_skill_profile") else False
            except Exception:
                has_profile = False

        self._has_skill_profile = bool(has_profile)
        if not self._has_skill_profile:
            target_checked = False
        elif enabled is not None:
            target_checked = bool(enabled)
        else:
            saved_pref = storage.get_setting("use_skill_profile_in_chat", "").strip().lower()
            target_checked = False if saved_pref in ("0", "false", "no", "off") else True

        self.input_bar.set_skill_profile_state(self._has_skill_profile, target_checked)

    def is_skill_profile_enabled(self) -> bool:
        return bool(self._has_skill_profile and self.input_bar.skill_profile_btn.isChecked())

    def _on_skill_profile_btn_clicked(self, checked: bool) -> None:
        if not self._has_skill_profile:
            try:
                if hasattr(storage, "get_skill_profile") and storage.get_skill_profile():
                    self._has_skill_profile = True
            except Exception:
                pass

        if not self._has_skill_profile:
            self.input_bar.set_skill_profile_state(False, False)
            notice_text = "هنوز نتیجه آزمونی ثبت نشده است؛ ابتدا در آزمون تعیین سطح شرکت کنید"
            try:
                win = self.window()
                if win is not None and hasattr(win, "toast") and win.toast is not None:
                    win.toast.show_message(notice_text)
            except Exception:
                pass
            self.input_bar.show_no_profile_tooltip(notice_text)
            return

        new_state = bool(checked)
        self.input_bar.set_skill_profile_state(True, new_state)
        self.skill_profile_toggled.emit(new_state)

    def is_global_memory_available(self) -> bool:
        try:
            if hasattr(storage, "get_memory_enabled"):
                self._global_memory_available = bool(storage.get_memory_enabled())
                self._memory_enabled = self._global_memory_available
        except Exception:
            pass
        return bool(self._global_memory_available)

    def is_chat_memory_enabled(self) -> bool:
        if not self._global_memory_available:
            return False
        return bool(self.input_bar.memory_toggle_btn.isChecked())

    def set_chat_memory_enabled(self, enabled: bool) -> None:
        self._chat_memory_preference = bool(enabled)
        self.input_bar.set_memory_state(self._global_memory_available, self._chat_memory_preference)

    def set_global_memory_available(self, enabled: bool) -> None:
        self._global_memory_available = bool(enabled)
        self._memory_enabled = self._global_memory_available

        if not self._global_memory_available:
            self.input_bar.set_memory_state(False, False)
            return

        if isinstance(self.current_chat, dict) and self.current_chat.get("id"):
            cid = str(self.current_chat["id"])
            if hasattr(storage, "get_chat_memory_enabled"):
                target_checked = bool(storage.get_chat_memory_enabled(cid))
            else:
                target_checked = bool(self.current_chat.get("use_memory", 1))
            self._chat_memory_preference = target_checked
        else:
            self._chat_memory_preference = True
            target_checked = True

        self.input_bar.set_memory_state(True, target_checked)

    def is_memory_enabled(self) -> bool:
        return self.is_chat_memory_enabled()

    def set_memory_enabled(self, enabled: bool) -> None:
        self.set_global_memory_available(bool(enabled))

    def _on_memory_toggle_btn_clicked(self, checked: bool) -> None:
        if not self._global_memory_available:
            self.input_bar.set_memory_state(False, False)
            return

        new_state = bool(checked)
        self._chat_memory_preference = new_state
        if isinstance(self.current_chat, dict) and self.current_chat.get("id"):
            self.current_chat["use_memory"] = 1 if new_state else 0

        self.input_bar.set_memory_state(True, new_state)
        self.chat_memory_toggled.emit(new_state)

    def _maybe_request_memory_sync(self, chat_id: str, min_unsynced: int = 1) -> None:
        if not chat_id or not self.is_global_memory_available():
            return
        if hasattr(storage, "get_chat_memory_enabled") and not storage.get_chat_memory_enabled(chat_id):
            return
        try:
            state = self._chat_states.get(chat_id)
            if state and state.get("is_processing"):
                return
            unsynced_count = (
                storage.get_unsynced_message_count(chat_id)
                if hasattr(storage, "get_unsynced_message_count")
                else 0
            )
            if unsynced_count >= max(1, int(min_unsynced)):
                self.memory_sync_requested.emit(chat_id)
        except Exception:
            traceback.print_exc()

    # ---------------------------------------------------------------
    # مدیریت چرخه گفتگو (بارگذاری، گفتگوی جدید، رندر و ویرایش)
    # ---------------------------------------------------------------

    def _on_web_page_ready(self) -> None:
        if self._pending_render:
            self._pending_render = False
            self._render_transcript(is_loading=self.is_chat_processing())

    def set_chat(self, chat_dict: dict) -> None:
        if not isinstance(chat_dict, dict):
            return

        new_chat_id = str(chat_dict.get("id", "") or "")
        old_chat_id = self.current_chat_id

        if old_chat_id and old_chat_id != new_chat_id:
            self._cleanup_abandoned_chat(old_chat_id)
            self._maybe_request_memory_sync(old_chat_id, min_unsynced=1)

        self.current_chat = chat_dict
        chat_id = new_chat_id

        if hasattr(storage, "get_chat_memory_enabled") and chat_id:
            chat_mem_enabled = bool(storage.get_chat_memory_enabled(chat_id))
        else:
            raw_use_mem = chat_dict.get("use_memory", 1)
            chat_mem_enabled = True if raw_use_mem is None else bool(int(raw_use_mem))
        self.current_chat["use_memory"] = 1 if chat_mem_enabled else 0
        self.set_chat_memory_enabled(chat_mem_enabled)

        model_name = chat_dict.get("model", "Deepseek")
        self.header_bar.set_active_chat_mode(chat_dict["language"], model_name)

        state = self._get_state(chat_id)
        if state["is_processing"]:
            accent_hex = get_theme_palette()["accent"]
            self.input_bar.start_spinner("توقف", accent_hex)
            self.set_generating_state(True)
            self._render_transcript(is_loading=True)
        else:
            self.input_bar.stop_spinner()
            self.set_generating_state(False)
            self._render_transcript(is_loading=False)

        if self._chat_state_progress > 0:
            self.state_anim.stop()
            self.state_anim.setEndValue(0.0)
            self.state_anim.start()

    load_chat = set_chat

    def clear_for_new_chat(self) -> None:
        old_chat_id = self.current_chat_id
        if old_chat_id:
            self._cleanup_abandoned_chat(old_chat_id)
            self._maybe_request_memory_sync(old_chat_id, min_unsynced=1)

        self.current_chat = None
        self.header_bar.set_new_chat_mode()
        self.input_bar.clear_text()
        self.attachments_bar.clear()
        self.set_chat_memory_enabled(self.is_global_memory_available())

        self.input_bar.stop_spinner()
        self.set_generating_state(False)
        self._adjust_input_height()
        self.view_controller.clear_transcript()

        self.state_anim.stop()
        self.state_anim.setEndValue(1.0)
        self.state_anim.start()

    new_chat = clear_for_new_chat

    def _render_transcript(self, is_loading: bool = False, animate_last: bool = False) -> None:
        if not self.view_controller.is_loaded:
            self._pending_render = True
            return

        try:
            if not self.current_chat or not self.current_chat.get("messages"):
                self.view_controller.clear_transcript()
                self.set_generating_state(False)
                return

            current_chat_id = str(self.current_chat["id"])
            html_parts, user_messages_meta = build_transcript_payload(
                self.current_chat["messages"],
                is_loading=is_loading,
                animate_last=animate_last,
            )
            is_gen_now = bool(is_loading or self.is_chat_processing(current_chat_id))
            self.view_controller.render_transcript(
                html_parts=html_parts,
                user_messages_meta=user_messages_meta,
                is_generating=is_gen_now,
                animate_last=animate_last,
            )

            for (cid, msg_idx) in list(self._skeleton_loaders.keys()):
                if cid == current_chat_id:
                    self.view_controller.inject_skeleton(msg_idx)
        except Exception:
            traceback.print_exc()

    def start_response_after_edit(self, updated_chat: dict) -> None:
        if not isinstance(updated_chat, dict) or not updated_chat.get("id"):
            return

        chat_id = str(updated_chat["id"])
        state = self._get_state(chat_id)
        if state.get("is_processing"):
            self.cancel_active_edit()
            return

        remaining_count = len(updated_chat.get("messages", []) or [])
        self._clear_multimodal_cache_for_chat(chat_id, remaining_count)
        self._cancel_doc_workers_for_chat(chat_id, remaining_count)

        self.current_chat = updated_chat
        state["backup_messages"] = None
        state["regen_idx"] = -1
        state["regen_mode"] = "normal"
        state["is_edit_resend"] = True

        self.set_generating_state(True)
        self._render_transcript(is_loading=True)
        self._dispatch_api_request(
            chat_id,
            include_skill_profile=self.is_skill_profile_enabled(),
            include_memory=self.is_chat_memory_enabled(),
        )

    # ---------------------------------------------------------------
    # رویدادهای اکشن پیام‌ها، Generative UI، خروجی PDF و خروجی Markdown
    # ---------------------------------------------------------------

    def _on_custom_context_action(self, action: str, role: str, idx: int) -> None:
        if action != "copy" and self.is_chat_processing():
            return
        if role == "ai":
            if action.startswith("regen:"):
                mode = action.split(":", 1)[1] or "normal"
                self._regenerate_response(idx, mode=mode)
            else:
                self.on_transcript_action(action, idx)
        elif role == "user":
            if action == "copy":
                self._copy_action(idx)
            elif action == "edit":
                self._start_inline_edit_by_index(idx)
            elif action == "resend":
                self._resend_user_message(idx)

    def on_transcript_action(self, action: str, idx: int) -> None:
        if action != "copy" and self.is_chat_processing():
            return
        if action == "copy":
            self._copy_action(idx)
        elif action in ("regen", "regenerate"):
            self._regenerate_response(idx, mode="normal")
        elif action == "pdf":
            self._export_pdf_chromium(idx)
        elif action in ("markdown", "md", "export_markdown"):
            self._request_markdown_export(idx)
        elif action == "branch":
            self._branch_chat(idx)
        elif action == "prev_var":
            self._switch_variant(idx, -1)
        elif action == "next_var":
            self._switch_variant(idx, 1)

    def _on_interactive_action(self, action: str, idx: int, payload: dict) -> None:
        try:
            if action in ("copy_text", "copy_path", "copy_tree", "copy_code"):
                text_to_copy = str(payload.get("text") or payload.get("path") or payload.get("value") or "")
                if text_to_copy:
                    clipboard = QApplication.clipboard()
                    if clipboard is not None:
                        clipboard.setText(text_to_copy)
                    if action == "copy_code":
                        self.code_copied.emit()
                    else:
                        self.input_bar.trigger_spinner_success("✅ کپی شد")
                return

            if not self.current_chat:
                return
            chat_id = str(self.current_chat["id"])

            if action == "edit_message":
                if self.is_chat_processing(chat_id):
                    self.cancel_active_edit()
                    return
                try:
                    msg_id = int(payload.get("message_id", idx))
                except (TypeError, ValueError):
                    self.cancel_active_edit()
                    return
                self.web_bridge.editMessage(msg_id, str(payload.get("new_text", "") or ""))
                return

            messages = self.current_chat.get("messages", [])
            if idx < 0 or idx >= len(messages):
                return

            msg = messages[idx]
            if "ui_state" not in msg or not isinstance(msg["ui_state"], dict):
                msg["ui_state"] = {}

            if action == "toggle_task":
                task_id = str(payload.get("task_id", ""))
                is_checked = bool(payload.get("checked", False))
                if not task_id:
                    return
                checked_list = list(msg["ui_state"].get("checked_tasks", []))
                if is_checked and task_id not in checked_list:
                    checked_list.append(task_id)
                elif not is_checked and task_id in checked_list:
                    checked_list.remove(task_id)
                msg["ui_state"]["checked_tasks"] = checked_list
                self._sync_variant_ui_state(msg, "checked_tasks", checked_list)
                self._persist_ui_state(chat_id, idx, msg["ui_state"])

            elif action == "submit_form":
                if self._get_state(chat_id)["is_processing"]:
                    return
                form_id = str(payload.get("form_id", "default_form"))
                values = payload.get("values", {})
                if not isinstance(values, dict):
                    values = {}

                msg["ui_state"].setdefault("submitted_forms", {})[form_id] = values
                self._sync_variant_ui_state(msg, "submitted_forms", msg["ui_state"]["submitted_forms"])
                self._persist_ui_state(chat_id, idx, msg["ui_state"])

                summary_lines = ["تنظیمات و تکنولوژی‌های انتخابی من برای شروع پروژه:"]
                for field_name, field_val in values.items():
                    val_str = (
                        "، ".join(str(v) for v in field_val)
                        if isinstance(field_val, list) and field_val
                        else (str(field_val) if field_val and not isinstance(field_val, list) else "پیش‌فرض")
                    )
                    summary_lines.append(f"- **{field_name}**: {val_str}")
                formatted_prompt = "\n".join(summary_lines)
                QTimer.singleShot(0, self, lambda p=formatted_prompt: self._send_automated_user_prompt(p))

            elif action == "chip_click":
                if self._get_state(chat_id)["is_processing"]:
                    return
                prompt_text = str(payload.get("prompt") or payload.get("label") or "").strip()
                if prompt_text:
                    QTimer.singleShot(0, self, lambda p=prompt_text: self._send_automated_user_prompt(p))
        except Exception:
            traceback.print_exc()

    @staticmethod
    def _sync_variant_ui_state(msg: dict, key: str, value: Any) -> None:
        if "variants" in msg and isinstance(msg["variants"], list):
            curr_v = msg.get("current_variant_idx", 0)
            if 0 <= curr_v < len(msg["variants"]):
                v_state = msg["variants"][curr_v].setdefault("ui_state", {})
                if isinstance(v_state, dict):
                    v_state[key] = value

    def _persist_ui_state(self, chat_id: str, idx: int, ui_state: dict) -> None:
        if hasattr(storage, "update_message_ui_state"):
            storage.update_message_ui_state(chat_id, idx, ui_state)
        elif self.current_chat is not None:
            storage.update_chat(self.current_chat)

    def _send_automated_user_prompt(self, prompt_text: str) -> None:
        clean_prompt = str(prompt_text or "").strip()
        if (
            not clean_prompt
            or not self.current_chat
            or self.is_chat_processing()
            or self._active_pdf_exporters
        ):
            return
        # ارسال مستقیم پرامپت خودکار بدون دست‌کاری پیش‌نویس کاربر و بدون مصرف پیوست‌های منتظر
        self._submit_user_message(clean_prompt, [], clear_inputs=False)

    def _request_markdown_export(self, idx: int) -> None:
        if not self.current_chat or self.is_chat_processing():
            return
        messages = self.current_chat.get("messages", [])
        if 0 <= idx < len(messages):
            self.export_markdown_requested.emit(int(idx))

    def get_message_export_payload(self, idx: int) -> Optional[dict]:
        if not self.current_chat:
            return None
        chat_id = str(self.current_chat.get("id", "") or "")
        db_ui_state = None
        if chat_id and hasattr(storage, "get_message_ui_state"):
            try:
                db_ui_state = storage.get_message_ui_state(chat_id, idx)
            except Exception:
                db_ui_state = None
        return build_message_export_payload(self.current_chat, idx, db_ui_state=db_ui_state)

    def notify_markdown_export_result(self, success: bool) -> None:
        if not self.current_chat:
            return
        if not self.is_chat_processing():
            self.input_bar.trigger_spinner_success("✅ MD ذخیره شد" if success else "❌ خطا در MD")

    def _switch_variant(self, idx: int, direction: int) -> None:
        if not self.current_chat or self.is_chat_processing():
            return
        messages = self.current_chat["messages"]
        if idx < 0 or idx >= len(messages):
            return
        msg = messages[idx]
        if "variants" not in msg:
            return
        new_idx = msg.get("current_variant_idx", 0) + direction
        if 0 <= new_idx < len(msg["variants"]):
            msg["current_variant_idx"] = new_idx
            target_variant = msg["variants"][new_idx]
            msg["content"] = target_variant["content"]
            for field in ("docs", "ui_data"):
                if field in target_variant:
                    msg[field] = target_variant[field]
                else:
                    msg.pop(field, None)
            msg["ui_state"] = target_variant.get("ui_state", {})
            storage.update_chat(self.current_chat)
            self._render_transcript(is_loading=False, animate_last=False)

    def _copy_action(self, idx: int) -> None:
        if not self.current_chat or idx < 0 or idx >= len(self.current_chat["messages"]):
            return
        msg_obj = self.current_chat["messages"][idx]
        raw_text, _ = parse_all_interactive_blocks(msg_obj.get("content", ""))
        if msg_obj.get("role") == "user":
            raw_text = strip_attached_file_tags_for_display(raw_text)
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(raw_text)
        self.input_bar.trigger_spinner_success("✅ کپی شد")

    def _branch_chat(self, idx: int) -> None:
        if not self.current_chat or self.is_chat_processing():
            return
        messages = self.current_chat["messages"]
        if idx < 0 or idx >= len(messages):
            return

        branch_messages = copy.deepcopy(messages[: idx + 1])
        language = self.current_chat["language"]
        model_name = self.current_chat.get("model", "Deepseek")
        parent_color = self.current_chat.get("color", "#808080")
        temp_title = f"شاخه: {self.current_chat['title']}"
        if len(temp_title) > 30:
            temp_title = temp_title[:27] + "..."

        parent_use_memory = 1 if self.is_chat_memory_enabled() else 0
        try:
            new_chat = storage.create_chat(language, model_name, title=temp_title, use_memory=parent_use_memory)
        except TypeError:
            new_chat = storage.create_chat(language, model_name, title=temp_title)
        new_chat["messages"] = branch_messages
        new_chat["color"] = parent_color
        new_chat["use_memory"] = parent_use_memory
        new_chat["needs_new_title"] = True

        storage.update_chat(new_chat)
        self.chat_created.emit(new_chat)
        self.set_chat(new_chat)

    def _build_safe_pdf_filepath(self, export_dir: str, chat_title: str, msg_number: int) -> str:
        """
        ساخت مسیر یکتا و کاملاً سازگار با ویندوز برای فایل خروجی PDF:
        - حذف کاراکترهای غیرمجاز، کوتاه‌سازی به سقف ۶۰ کاراکتر و محافظت در برابر نام‌های رزروشده ویندوز.
        - افزودن شمارنده یکتا (`_2`، `_3`، ...) در صورت وجود فایل روی دیسک یا در حال چاپ بودن همان مسیر.
        """
        raw = str(chat_title or "").strip()
        cleaned = _PDF_INVALID_FILENAME_RE.sub(" ", raw)
        cleaned = _PDF_WHITESPACE_RE.sub("_", cleaned).strip(" ._")
        if len(cleaned) > 60:
            cleaned = cleaned[:60].rstrip(" ._")
        if not cleaned or cleaned.split(".", 1)[0].upper() in _PDF_WINDOWS_RESERVED_NAMES:
            cleaned = "Chat_Export"

        safe_num = max(1, int(msg_number or 1))
        active_norm_paths = {
            os.path.normcase(os.path.abspath(p))
            for p in self._active_pdf_paths.values()
            if p
        }

        base_stem = f"{cleaned}_{safe_num}"
        candidate = os.path.join(export_dir, f"{base_stem}.pdf")
        counter = 2
        while (
            os.path.exists(candidate)
            or os.path.normcase(os.path.abspath(candidate)) in active_norm_paths
        ):
            candidate = os.path.join(export_dir, f"{base_stem}_{counter}.pdf")
            counter += 1
        return candidate

    def _export_pdf_chromium(self, idx: int) -> None:
        if not self.current_chat or self.is_chat_processing():
            return
        messages = self.current_chat.get("messages", [])
        if idx < 0 or idx >= len(messages):
            return

        msg_data = messages[idx]
        saved_pdf_path = storage.get_setting("pdf_export_path", "")
        if saved_pdf_path and os.path.isdir(saved_pdf_path):
            self.pdf_export_dir = saved_pdf_path
        elif not self.pdf_export_dir or not os.path.isdir(self.pdf_export_dir):
            dir_path = QFileDialog.getExistingDirectory(
                self, "انتخاب پوشه ذخیره خروجی‌ها (PDF و Markdown)"
            )
            if not dir_path:
                return
            self.pdf_export_dir = dir_path
            storage.set_setting("pdf_export_path", dir_path)
            self.export_dir_changed.emit(dir_path)

        msg_number = sum(1 for m in messages[: idx + 1] if m.get("role") == "assistant")
        export_dir = str(self.pdf_export_dir or "")
        file_path = self._build_safe_pdf_filepath(
            export_dir,
            str(self.current_chat.get("title") or ""),
            msg_number,
        )
        if not self.is_chat_processing():
            accent_hex = get_theme_palette()["accent"]
            self.input_bar.start_spinner("ساخت PDF", accent_hex)

        exporter = PdfExporter(self)
        self._active_pdf_exporters.append(exporter)
        self._active_pdf_paths[exporter] = file_path
        self.pdf_exporter = exporter
        exporter.export_finished.connect(
            lambda ok, res, exp=exporter: self._finish_pdf_export(ok, res, exp)
        )
        export_content = build_pdf_export_content(msg_data, idx)
        exporter.export_message(export_content, file_path)

    def _finish_pdf_export(
        self,
        success: bool,
        filepath_or_error: str,
        exporter: Optional[PdfExporter] = None,
    ) -> None:
        target_exp = exporter if exporter is not None else self.pdf_exporter
        if target_exp is not None:
            if target_exp in self._active_pdf_exporters:
                self._active_pdf_exporters.remove(target_exp)
            self._active_pdf_paths.pop(target_exp, None)
            try:
                target_exp.deleteLater()
            except RuntimeError:
                pass

        self.pdf_exporter = self._active_pdf_exporters[-1] if self._active_pdf_exporters else None

        if not self._active_pdf_exporters and not self.is_chat_processing():
            if success:
                self.input_bar.stop_spinner(end_text="✅ ذخیره شد")
            else:
                self.input_bar.stop_spinner(end_text="❌ خطا در PDF")

        if not success:
            QTimer.singleShot(
                0,
                self,
                lambda err=filepath_or_error: QMessageBox.critical(
                    self, "خطا", f"مشکلی در تولید فایل پیش آمد:\n{err}"
                ),
            )

    def cleanup_pdf_exporters(self) -> None:
        """آزادسازی ایمن تمام نمونه‌های فعال `PdfExporter` هنگام بستن برنامه بدون حذف صفت `pdf_exporter`."""
        exporters = list(self._active_pdf_exporters)
        self._active_pdf_exporters.clear()
        self._active_pdf_paths.clear()
        if self.pdf_exporter is not None and self.pdf_exporter not in exporters:
            exporters.append(self.pdf_exporter)
        self.pdf_exporter = None

        for exp in exporters:
            try:
                if hasattr(exp, "_release_pdf_page"):
                    exp._release_pdf_page()
                exp.deleteLater()
            except RuntimeError:
                pass

    # ---------------------------------------------------------------
    # ارسال پیام، بازتولید پاسخ، لغو و مدیریت تردهای پس‌زمینه
    # ---------------------------------------------------------------

    def _resend_user_message(self, idx: int) -> None:
        if not self.current_chat or self.is_chat_processing():
            return
        messages = self.current_chat["messages"]
        if idx < 0 or idx >= len(messages) or messages[idx]["role"] != "user":
            return

        chat_id = str(self.current_chat["id"])
        self._cancel_doc_workers_for_chat(chat_id, idx)
        self._get_state(chat_id)["backup_messages"] = copy.deepcopy(messages)
        self.current_chat["messages"] = messages[: idx + 1]
        storage.update_chat(self.current_chat)

        self._render_transcript(is_loading=True)
        self._dispatch_api_request(
            chat_id,
            include_skill_profile=self.is_skill_profile_enabled(),
            include_memory=self.is_chat_memory_enabled(),
        )

    def _regenerate_response(self, idx: int, mode: str = "normal") -> None:
        if not self.current_chat or self.is_chat_processing():
            return
        messages = self.current_chat["messages"]
        if idx <= 0 or idx >= len(messages) or messages[idx]["role"] != "assistant":
            return

        selected_mode = str(mode or "normal").strip().lower()
        if selected_mode not in ("normal", "longer", "shorter", "creative", "focused"):
            selected_mode = "normal"

        chat_id = str(self.current_chat["id"])
        self._cancel_doc_workers_for_chat(chat_id, idx)
        state = self._get_state(chat_id)
        state["regen_idx"] = idx
        state["regen_mode"] = selected_mode

        self._render_transcript(is_loading=True)
        self._dispatch_api_request(
            chat_id,
            custom_messages=messages[:idx],
            regen_mode=selected_mode,
            include_skill_profile=self.is_skill_profile_enabled(),
            include_memory=self.is_chat_memory_enabled(),
        )

    def _cancel_request(self) -> None:
        if not self.current_chat:
            return
        chat_id = str(self.current_chat["id"])
        state = self._get_state(chat_id)

        state["is_processing"] = False
        state["request_token"] = None
        self.input_bar.stop_spinner()

        # گام ۱: لغو و جداسازی ورکر فعال (در صورت وجود)
        worker = state.get("worker")
        state["worker"] = None
        if worker is not None:
            if hasattr(worker, "cancel"):
                worker.cancel()
            try:
                if worker.isRunning() and worker not in self._orphaned_threads:
                    self._orphaned_threads.append(worker)
            except RuntimeError:
                pass

        alive_orphans: List[QThread] = []
        for t in self._orphaned_threads:
            try:
                if t.isRunning():
                    alive_orphans.append(t)
            except RuntimeError:
                continue
        self._orphaned_threads = alive_orphans

        # گام ۲ (مستقل از گام ۱): بازگردانی وضعیت تاریخچه گفتگو
        if state.get("backup_messages") is not None:
            self.current_chat["messages"] = copy.deepcopy(state["backup_messages"])
            state["backup_messages"] = None
            storage.update_chat(self.current_chat)
        elif state.get("is_edit_resend"):
            state["is_edit_resend"] = False
        elif (
            state.get("regen_idx", -1) == -1
            and self.current_chat.get("messages")
            and self.current_chat["messages"][-1].get("role") == "user"
        ):
            popped_idx = len(self.current_chat["messages"]) - 1
            popped = self.current_chat["messages"].pop()
            self._clear_multimodal_cache_for_chat(chat_id, popped_idx)
            failed_msg = strip_attached_file_tags_for_display(popped.get("content", ""))
            if not self.current_chat["messages"]:
                state["regen_idx"] = -1
                state["regen_mode"] = "normal"
                state["is_edit_resend"] = False
                self._reset_empty_active_chat(chat_id, restored_text=failed_msg)
                return
            self.input_bar.set_text(failed_msg)
            storage.update_chat(self.current_chat)

        state["regen_idx"] = -1
        state["regen_mode"] = "normal"
        state["is_edit_resend"] = False
        self.set_generating_state(False)
        self._render_transcript(is_loading=False)

    def _submit_user_message(
        self,
        desc: str,
        pending_attachments: List[Any],
        *,
        clear_inputs: bool = True,
    ) -> None:
        is_new_chat = False
        if self.current_chat is None:
            language = self.header_bar.get_language()
            model_name = self.header_bar.get_model()
            if not language:
                QMessageBox.warning(self, "هشدار", "لطفاً یک زبان برنامه‌نویسی انتخاب کنید.")
                return
            if not model_name:
                QMessageBox.warning(self, "هشدار", "لطفاً مدل هوش مصنوعی را انتخاب کنید.")
                return

            chat_use_memory_flag = 1 if self.is_chat_memory_enabled() else 0
            try:
                self.current_chat = storage.create_chat(language, model_name, use_memory=chat_use_memory_flag)
            except TypeError:
                self.current_chat = storage.create_chat(language, model_name)
                self.current_chat["use_memory"] = chat_use_memory_flag
            is_new_chat = True

        combined_prompt_text = build_prompt_with_text_attachments(desc, pending_attachments)
        db_attachments_meta = [att.to_db_metadata() for att in pending_attachments]
        image_data_urls = [
            att.data_url for att in pending_attachments if att.category == "image" and att.data_url
        ]

        user_msg_record: Dict[str, Any] = {"role": "user", "content": combined_prompt_text}
        if db_attachments_meta:
            user_msg_record["attachments"] = db_attachments_meta

        self.current_chat["messages"].append(user_msg_record)
        chat_id = str(self.current_chat["id"])
        user_msg_idx = len(self.current_chat["messages"]) - 1

        if image_data_urls:
            self._session_multimodal_cache[(chat_id, user_msg_idx)] = image_data_urls

        trigger_title_worker = is_new_chat or bool(self.current_chat.get("needs_new_title"))
        if self.current_chat.get("needs_new_title"):
            self.current_chat["needs_new_title"] = False

        storage.update_chat(self.current_chat)

        if is_new_chat:
            self.header_bar.set_active_chat_mode(
                self.current_chat["language"],
                self.current_chat.get("model", "Deepseek"),
            )
            self.chat_created.emit(self.current_chat)
        else:
            updated_ts = str(self.current_chat.get("updated_at") or "")
            if updated_ts:
                self.chat_activity_updated.emit(chat_id, updated_ts)

        self._render_transcript(is_loading=True)
        if clear_inputs:
            self.input_bar.clear_text()
            self.attachments_bar.clear()
            self._adjust_input_height()

        if self._chat_state_progress > 0:
            self.state_anim.stop()
            self.state_anim.setEndValue(0.0)
            self.state_anim.start()

        if trigger_title_worker:
            title_seed = desc or (
                f"بررسی فایل {db_attachments_meta[0].get('name', '')}" if db_attachments_meta else "گفتگوی جدید"
            )
            self._run_worker(TitleWorker(title_seed, chat_id, self), self.on_title_ready)

        self._dispatch_api_request(
            chat_id,
            include_skill_profile=self.is_skill_profile_enabled(),
            include_memory=self.is_chat_memory_enabled(),
        )

    def on_submit(self) -> None:
        if self.current_chat and self.is_chat_processing():
            self._cancel_request()
            return

        if self._active_pdf_exporters:
            win = self.window()
            if win is not None and hasattr(win, "show_toast"):
                win.show_toast("⏳ در حال تهیه فایل PDF؛ لطفاً تا پایان ساخت فایل صبر کنید.")
            return

        desc = self.input_bar.get_text()
        pending_attachments = self.attachments_bar.get_attachments()
        if not desc and not pending_attachments:
            QMessageBox.warning(self, "هشدار", "لطفاً پیام خود را وارد کنید یا فایلی پیوست نمایید.")
            return

        self._submit_user_message(desc, pending_attachments, clear_inputs=True)

    @staticmethod
    def _is_worker_aborted(wk: Any) -> bool:
        """بررسی ایمن لغو شدن ورکر بدون بروز `RuntimeError` در صورت حذف شیء C++ پس از اتمام عادی."""
        if getattr(wk, "_is_cancelled", False):
            return True
        try:
            if hasattr(wk, "_is_aborted"):
                return bool(wk._is_aborted())
        except RuntimeError:
            return False
        return False

    def _dispatch_api_request(
        self,
        chat_id: str,
        custom_messages: Optional[List[Dict[str, Any]]] = None,
        regen_mode: str = "normal",
        include_skill_profile: Optional[bool] = None,
        include_memory: Optional[bool] = None,
    ) -> None:
        if include_skill_profile is None:
            include_skill_profile = self.is_skill_profile_enabled()
        if include_memory is None:
            include_memory = self.is_chat_memory_enabled()

        state = self._get_state(chat_id)
        is_active = bool(self.current_chat and str(self.current_chat.get("id", "")) == str(chat_id))
        target_chat = (
            self.current_chat
            if is_active
            else storage.get_chat_by_id(chat_id)
        )
        if not target_chat:
            state["is_processing"] = False
            state["request_token"] = None
            if is_active:
                self.input_bar.stop_spinner()
                self.set_generating_state(False)
            return

        req_token = object()
        state["is_processing"] = True
        state["request_token"] = req_token
        state["include_skill_profile"] = bool(include_skill_profile)
        state["include_memory"] = bool(include_memory)

        if is_active:
            accent_hex = get_theme_palette()["accent"]
            self.input_bar.start_spinner("توقف", accent_hex)
            self.set_generating_state(True)

        model_display = str(target_chat.get("model", "Deepseek") or "Deepseek")
        actual_model_id = config.AVAILABLE_MODELS.get(model_display, model_display)
        api_messages = build_api_messages_payload(
            target_chat,
            custom_messages,
            self._session_multimodal_cache,
        )

        worker = SuggestionWorker(
            api_messages,
            actual_model_id,
            self,
            regen_mode=regen_mode,
            include_skill_profile=bool(include_skill_profile),
            include_memory=bool(include_memory),
            plugin_manager=self.plugin_manager,
            chat_id=chat_id,
        )
        state["worker"] = worker

        def _handle_worker_result(
            ok: bool,
            res: str,
            cid: str = chat_id,
            w: SuggestionWorker = worker,
            st: Dict[str, Any] = state,
            token: object = req_token,
        ) -> None:
            if st.get("request_token") is not token or self._is_worker_aborted(w):
                return
            QTimer.singleShot(
                0,
                self,
                lambda s=ok, r=res, c=cid, wk=w, cur_st=st, tok=token: (
                    None
                    if (cur_st.get("request_token") is not tok or self._is_worker_aborted(wk))
                    else self.on_result_ready(s, r, c)
                ),
            )

        def _cleanup_worker(
            w: SuggestionWorker = worker,
            st: Dict[str, Any] = state,
        ) -> None:
            def _finalize_on_gui(wk: SuggestionWorker = w, cur_st: Dict[str, Any] = st) -> None:
                if cur_st.get("worker") is wk:
                    cur_st["worker"] = None
                if wk in self._orphaned_threads:
                    self._orphaned_threads.remove(wk)
                try:
                    wk.deleteLater()
                except RuntimeError:
                    pass

            QTimer.singleShot(0, self, _finalize_on_gui)

        worker.result_ready.connect(_handle_worker_result)
        worker.finished.connect(_cleanup_worker)
        worker.start()

    def _run_worker(self, worker: Any, on_finished: Any) -> Any:
        self._bg_jobs.append(worker)

        def _deliver(*args, w=worker) -> None:
            if self._is_worker_aborted(w):
                return
            QTimer.singleShot(
                0,
                self,
                lambda a=args, wk=w: (
                    None
                    if self._is_worker_aborted(wk)
                    else on_finished(*a)
                ),
            )

        result_signal = getattr(worker, "result_ready", None)
        if result_signal is not None:
            result_signal.connect(_deliver)

        def _cleanup_job(w=worker) -> None:
            def _finalize_job_on_gui(wk=w) -> None:
                if wk in self._bg_jobs:
                    self._bg_jobs.remove(wk)
                try:
                    wk.deleteLater()
                except RuntimeError:
                    pass

            QTimer.singleShot(0, self, _finalize_job_on_gui)

        worker.finished.connect(_cleanup_job)
        worker.start()
        return worker

    def _remove_skeleton_loading(self, chat_id: str, msg_idx: int) -> None:
        self._skeleton_loaders.pop((chat_id, msg_idx), None)
        if self.current_chat and str(self.current_chat.get("id", "")) == str(chat_id):
            self.view_controller.remove_skeleton(msg_idx)

    def on_title_ready(self, title: str, chat_id: str) -> None:
        try:
            clean_title = str(title or "").strip()
            clean_cid = str(chat_id or "").strip()
            if not clean_title or not clean_cid:
                return

            chat = storage.get_chat_by_id(clean_cid)
            if not chat:
                return

            chat["title"] = clean_title
            try:
                storage.update_chat(chat, touch_updated_at=False)
            except TypeError:
                storage.update_chat(chat)

            if self.current_chat and str(self.current_chat.get("id", "")) == clean_cid:
                self.current_chat["title"] = clean_title

            self.title_generated.emit(clean_cid, clean_title)
        except Exception:
            traceback.print_exc()

    def on_color_ready(self, color_hex: str, chat_id: str) -> None:
        try:
            clean_color = str(color_hex or "").strip()
            clean_cid = str(chat_id or "").strip()
            if not clean_color or not clean_cid:
                return

            chat = storage.get_chat_by_id(clean_cid)
            if not chat:
                return

            chat["color"] = clean_color
            try:
                storage.update_chat(chat, touch_updated_at=False)
            except TypeError:
                storage.update_chat(chat)

            if self.current_chat and str(self.current_chat.get("id", "")) == clean_cid:
                self.current_chat["color"] = clean_color

            self.color_generated.emit(clean_cid, clean_color)
        except Exception:
            traceback.print_exc()

    def on_doc_decision_ready(
        self,
        chat_id: str,
        msg_idx: int,
        is_needed: bool,
        *,
        expected_msg_id: int = 0,
        expected_variant_idx: int = -1,
    ) -> None:
        try:
            if not is_needed:
                self._remove_skeleton_loading(chat_id, msg_idx)
                return

            chat = (
                self.current_chat
                if (self.current_chat and self.current_chat["id"] == chat_id)
                else storage.get_chat_by_id(chat_id)
            )
            messages = chat.get("messages", []) if isinstance(chat, dict) else []
            if not (0 <= msg_idx < len(messages)):
                self._remove_skeleton_loading(chat_id, msg_idx)
                return

            msg = messages[msg_idx]
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                self._remove_skeleton_loading(chat_id, msg_idx)
                return

            if expected_msg_id > 0 and int(msg.get("id") or 0) != expected_msg_id:
                self._remove_skeleton_loading(chat_id, msg_idx)
                return

            ai_response = ""
            variants = msg.get("variants")
            if expected_variant_idx >= 0 and isinstance(variants, list):
                if expected_variant_idx >= len(variants):
                    self._remove_skeleton_loading(chat_id, msg_idx)
                    return
                ai_response = str(variants[expected_variant_idx].get("content", "") or "")
            else:
                ai_response = str(msg.get("content", "") or "")

            if ai_response:
                doc_worker = DocSearchWorker(
                    ai_response,
                    chat_id,
                    msg_idx,
                    self,
                    msg_id=expected_msg_id,
                    variant_idx=expected_variant_idx,
                )
                self._run_worker(
                    doc_worker,
                    lambda cid, midx, res, mid=expected_msg_id, vidx=expected_variant_idx: self.on_docs_ready(
                        cid, midx, res, expected_msg_id=mid, expected_variant_idx=vidx
                    ),
                )
            else:
                self._remove_skeleton_loading(chat_id, msg_idx)
        except Exception:
            traceback.print_exc()
            self._remove_skeleton_loading(chat_id, msg_idx)

    def on_docs_ready(
        self,
        chat_id: str,
        msg_idx: int,
        results: list,
        *,
        expected_msg_id: int = 0,
        expected_variant_idx: int = -1,
    ) -> None:
        try:
            self._remove_skeleton_loading(chat_id, msg_idx)
            if not results:
                return

            chat = storage.get_chat_by_id(chat_id)
            if not chat:
                return
            messages = chat.get("messages", [])
            if not (0 <= msg_idx < len(messages)):
                return

            msg = messages[msg_idx]
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                return

            if expected_msg_id > 0 and int(msg.get("id") or 0) != expected_msg_id:
                return

            variants = msg.get("variants")
            if isinstance(variants, list) and variants:
                curr_v = int(msg.get("current_variant_idx", 0))
                if expected_variant_idx >= 0:
                    if expected_variant_idx >= len(variants):
                        return
                    target_v = expected_variant_idx
                else:
                    target_v = curr_v

                if 0 <= target_v < len(variants):
                    variants[target_v]["docs"] = results
                should_render_active_variant = curr_v == target_v
                if should_render_active_variant:
                    msg["docs"] = results
            else:
                msg["docs"] = results
                should_render_active_variant = True

            try:
                storage.update_chat(chat, touch_updated_at=False)
            except TypeError:
                storage.update_chat(chat)

            if self.current_chat and str(self.current_chat.get("id", "")) == str(chat_id):
                if 0 <= msg_idx < len(self.current_chat.get("messages", [])):
                    self.current_chat["messages"][msg_idx] = chat["messages"][msg_idx]
                if should_render_active_variant and self.view_controller.is_loaded:
                    self.view_controller.append_docs(msg_idx, results)
        except Exception:
            traceback.print_exc()

    def on_result_ready(self, success: bool, result: str, chat_id: str) -> None:
        try:
            state = self._get_state(chat_id)
            if not state["is_processing"]:
                return

            state["is_processing"] = False
            state["request_token"] = None
            is_active = bool(self.current_chat and self.current_chat["id"] == chat_id)
            target_chat = storage.get_chat_by_id(chat_id)
            if not target_chat:
                state["backup_messages"] = None
                state["is_edit_resend"] = False
                state["regen_idx"] = -1
                state["regen_mode"] = "normal"
                return

            if success:
                state["backup_messages"] = None
                state["is_edit_resend"] = False
                regen_idx = state["regen_idx"]
                used_regen_mode = state.get("regen_mode", "normal")
                state["regen_idx"] = -1
                state["regen_mode"] = "normal"

                clean_text, extracted_ui = parse_all_interactive_blocks(result)
                new_variant = {
                    "content": clean_text,
                    "docs": [],
                    "ui_data": extracted_ui,
                    "ui_state": {},
                    "regen_mode": used_regen_mode,
                }

                if 0 <= regen_idx < len(target_chat["messages"]):
                    msg = target_chat["messages"][regen_idx]
                    if "variants" not in msg:
                        msg["variants"] = [{
                            "content": msg["content"],
                            "docs": msg.get("docs", []),
                            "ui_data": msg.get("ui_data", {}),
                            "ui_state": msg.get("ui_state", {}),
                            "regen_mode": "normal",
                        }]
                    msg["variants"].append(new_variant)
                    msg["current_variant_idx"] = len(msg["variants"]) - 1
                    msg["content"] = clean_text
                    msg["docs"] = []
                    msg["ui_data"] = extracted_ui
                    msg["ui_state"] = {}
                    msg_idx = regen_idx
                else:
                    target_chat["messages"].append({
                        "role": "assistant",
                        "content": clean_text,
                        "ui_data": extracted_ui,
                        "ui_state": {},
                        "variants": [{**new_variant, "regen_mode": "normal"}],
                        "current_variant_idx": 0,
                    })
                    msg_idx = len(target_chat["messages"]) - 1

                storage.update_chat(target_chat)
                updated_ts = str(target_chat.get("updated_at") or "")
                if updated_ts:
                    self.chat_activity_updated.emit(chat_id, updated_ts)

                saved_msg = target_chat["messages"][msg_idx]
                target_msg_id = int(saved_msg.get("id") or 0)
                target_variant_idx = int(saved_msg.get("current_variant_idx", 0))

                sync_threshold = self.MEMORY_SYNC_MESSAGE_THRESHOLD if is_active else 1
                self._maybe_request_memory_sync(chat_id, min_unsynced=sync_threshold)

                ai_msg_count = sum(1 for m in target_chat["messages"] if m.get("role") == "assistant")
                if target_chat.get("color", "#808080") == "#808080":
                    self._run_worker(ColorWorker(clean_text, chat_id, self), self.on_color_ready)

                self._cancel_doc_workers_for_chat(chat_id, msg_idx)
                self._skeleton_loaders[(chat_id, msg_idx)] = True
                if ai_msg_count <= 1:
                    doc_worker = DocSearchWorker(
                        clean_text,
                        chat_id,
                        msg_idx,
                        self,
                        msg_id=target_msg_id,
                        variant_idx=target_variant_idx,
                    )
                    self._run_worker(
                        doc_worker,
                        lambda cid, midx, res, mid=target_msg_id, vidx=target_variant_idx: self.on_docs_ready(
                            cid, midx, res, expected_msg_id=mid, expected_variant_idx=vidx
                        ),
                    )
                else:
                    dec_worker = DocDecisionWorker(
                        clean_text,
                        chat_id,
                        msg_idx,
                        self,
                        msg_id=target_msg_id,
                        variant_idx=target_variant_idx,
                    )
                    self._run_worker(
                        dec_worker,
                        lambda cid, midx, needed, mid=target_msg_id, vidx=target_variant_idx: self.on_doc_decision_ready(
                            cid, midx, needed, expected_msg_id=mid, expected_variant_idx=vidx
                        ),
                    )

                if is_active:
                    self.current_chat = target_chat
                    self.set_generating_state(False)
                    self._render_transcript(is_loading=False, animate_last=True)
                    self.input_bar.stop_spinner()

                win = self.window()
                notif_mgr = getattr(win, "notification_manager", None)
                if notif_mgr is not None:
                    notif_mgr.notify_if_minimized(
                        "اتاق فرمان برنامه‌نویسی",
                        "پاسخ جدید هوش مصنوعی آماده است!",
                    )
            else:
                failed_msg_to_restore = ""
                popped_user_msg = False
                if state["backup_messages"] is not None:
                    target_chat["messages"] = copy.deepcopy(state["backup_messages"])
                    state["backup_messages"] = None
                    storage.update_chat(target_chat)
                elif state.get("is_edit_resend"):
                    state["is_edit_resend"] = False
                elif target_chat["messages"] and target_chat["messages"][-1]["role"] == "user":
                    if state["regen_idx"] == -1:
                        popped_idx = len(target_chat["messages"]) - 1
                        popped = target_chat["messages"].pop()
                        self._clear_multimodal_cache_for_chat(chat_id, popped_idx)
                        failed_msg_to_restore = strip_attached_file_tags_for_display(popped.get("content", ""))
                        popped_user_msg = True
                        if not (is_active and not target_chat["messages"]):
                            storage.update_chat(target_chat)
                            if is_active:
                                self.input_bar.set_text(failed_msg_to_restore)

                state["regen_idx"] = -1
                state["regen_mode"] = "normal"

                if is_active:
                    if popped_user_msg and not target_chat.get("messages"):
                        self._reset_empty_active_chat(chat_id, restored_text=failed_msg_to_restore)
                    else:
                        self.current_chat = target_chat
                        self.set_generating_state(False)
                        self._render_transcript(is_loading=False)
                        self.input_bar.stop_spinner()
                    QTimer.singleShot(
                        50,
                        self,
                        lambda err=result: QMessageBox.critical(
                            self, "خطای ارتباط", "ارتباط با سرور در یکی از چت‌ها برقرار نشد.\n\n" + str(err)
                        ),
                    )
                elif popped_user_msg and not target_chat.get("messages"):
                    # حذف قطعی گفتگوی پس‌زمینه‌ای که در اولین پیام شکست خورده است (بدون گیر کردن به خاطر TitleWorker)
                    self._cancel_aux_workers_for_chat(chat_id)
                    self._clear_multimodal_cache_for_chat(chat_id, 0)
                    self._chat_states.pop(chat_id, None)
                    try:
                        storage.delete_chat(chat_id)
                    except Exception:
                        traceback.print_exc()
                    self.chat_discarded.emit(chat_id)
                elif not target_chat.get("messages"):
                    self._cleanup_abandoned_chat(chat_id)
        except Exception:
            traceback.print_exc()

    @staticmethod
    def _resolve_font_installer_command() -> Optional[Tuple[str, Optional[str], str]]:
        """
        تعیین ایمن دستور اجرای نصب‌کننده فونت ویندوز بر اساس حالت اجرا:
        - حالت بسته‌بندی‌شده (`frozen`): صرفاً اجرای فایل مستقل `font_installer.exe` در صورت وجود
          (جلوگیری قطعی از اجرای مجدد فایل اجرایی خود CCR با آرگومان `.py`).
        - حالت سورس: استفاده از مفسر دقیق محیط جاری (`sys.executable`) به‌همراه `utils/font_installer.py`.
        خروجی: `(executable, parameters, working_dir)` یا `None` در صورت در دسترس نبودن.
        """
        if getattr(sys, "frozen", False):
            base_dir = os.path.dirname(os.path.abspath(sys.executable))
            for candidate in (
                os.path.join(base_dir, "font_installer.exe"),
                os.path.join(base_dir, "utils", "font_installer.exe"),
            ):
                if os.path.isfile(candidate):
                    return candidate, None, base_dir
            return None

        installer_path = os.path.join(PROJECT_ROOT, "utils", "font_installer.py")
        if os.path.isfile(installer_path):
            return os.path.abspath(sys.executable), f'"{installer_path}"', PROJECT_ROOT
        return None

    def _check_and_request_admin_for_fonts(self) -> None:
        if sys.platform != "win32":
            return

        uninstalled = get_uninstalled_fonts()
        if not uninstalled:
            return

        cmd = self._resolve_font_installer_command()
        if cmd is None:
            return
        exec_target, exec_params, exec_cwd = cmd

        msg = QMessageBox(self)
        msg.setWindowTitle("نصب فونت‌های برنامه")
        msg.setText(
            "برای نمایش زیبای محیط گفتگو و خروجی فایل‌های PDF، فونت‌های برنامه روی سیستم شما نصب خواهند شد.\n\n"
            "این عملیات در پس‌زمینه انجام می‌شود و نیازمند دسترسی ادمین (Administrator) است.\n"
            "آیا مایلید فونت‌ها اکنون نصب شوند؟"
        )
        msg.setIcon(QMessageBox.Icon.Information)
        yes_btn = msg.addButton("بله، نصب فونت‌ها", QMessageBox.ButtonRole.YesRole)
        msg.addButton("خیر", QMessageBox.ButtonRole.NoRole)
        msg.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        msg.exec()

        if msg.clickedButton() == yes_btn:
            try:
                windll = getattr(ctypes, "windll", None)
                if windll is None:
                    return
                ret = windll.shell32.ShellExecuteW(
                    None, "runas", exec_target, exec_params, exec_cwd, 1
                )
                if int(ret) > 32:
                    QTimer.singleShot(4000, self, self.reload_chat_settings)
            except Exception:
                traceback.print_exc()


# نام معادل برای سازگاری کامل با مستندات فنی (ChatPanel / ChatWidget)
ChatPanel = ChatWidget

__all__ = [
    "_FallbackAttachmentChipWidget",
    "InteractiveWebPage",
    "ChatWebView",
    "ChatWebBridge",
    "ChatWidget",
    "ChatPanel",
]