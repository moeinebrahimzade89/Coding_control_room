"""
لایه هسته و منطق برنامه (Core Layer) - معماری لایه‌بندی شده (مسیر: core/workers.py)

لایه‌ی متمرکز پردازش پس‌زمینه (PySide6 QThread Workers).
تمامی ورکرهای ناهمگام مبتنی بر `QThread` در این ماژول متمرکز شده‌اند تا:
۱. پکیج `core/api/` به‌طور ۱۰۰ درصدی مستقل از `PySide6` و پوشه `ui/` باقی بماند.
۲. تمام وابستگی‌ها به‌صورت یک‌طرفه از `core.api.*` خوانده شوند (ممنوعیت قطعی Circular Import
   میان `core.workers` و Facade `core.api_client`).
۳. باگ‌های مدیریت حافظه الگوی `QObject + moveToThread` در `PySide6` به طور کامل حذف شوند.

ورکرهای شامل‌شده:
- `SuggestionWorker` (با Alias سازگار `ChatWorker`): دریافت پاسخ اصلی گفتگو با پشتیبانی از
  `regen_mode`، `include_skill_profile`، `include_memory`، `plugin_manager`، `chat_id`
  و لغو همکاری‌جویانه (`cancel` / `isInterruptionRequested`).
- `MemorySyncWorker`: همگام‌سازی صف‌بندی‌شده و Thread-Safe حافظه بلندمدت میان‌چتی.
- `AssessmentWorker`: اجرای ناهمگام ارزیابی ۵ سطحی آزمون تعیین سطح.
- `TitleWorker`، `ColorWorker`، `DocDecisionWorker` و `DocSearchWorker`: وظایف کمکی و ساب‌ایجنت‌ها.
"""

from __future__ import annotations

import threading
import traceback
from collections import deque
from typing import Any, Dict, Optional

from PySide6.QtCore import QThread, Signal

# ایمپورت یک‌طرفه و مستقیم از پکیج داخلی core.api.* (هرگز از core.api_client ایمپورت نمی‌شود)
from core.api.assessment_evaluator import evaluate_skill_assessment
from core.api.client import get_chat_response
from core.api.memory_tasks import (
    _MEMORY_SYNC_MUTEX,
    sync_all_unsynced_chats_memory,
    sync_single_chat_memory,
)
from core.api.tasks import (
    check_if_docs_needed,
    detect_project_color,
    fetch_documentation_links,
    generate_chat_title,
)
from data import storage


class SuggestionWorker(QThread):
    """
    پاسخ اصلی (پیشنهاد پروژه یا بررسی راه‌حل) را از مدل انتخاب‌شده می‌گیرد.
    پشتیبانی کامل از بازتولید ۵ حالته (`regen_mode`)، ارسال شرطی کارنامه آزمون (`include_skill_profile`)،
    ارسال شرطی حافظه بلندمدت میان‌چتی (`include_memory`)، عبور مستقیم `plugin_manager` و ثبت `chat_id`.
    """

    result_ready = Signal(bool, str)  # (success, content_or_error)

    def __init__(
        self,
        messages: list,
        model_id: str,
        parent=None,
        regen_mode: str = "normal",
        include_skill_profile: bool = True,
        include_memory: bool = True,
        plugin_manager: Optional[Any] = None,
        chat_id: str = "",
    ) -> None:
        super().__init__(parent)
        # کپی سطحی از لیست پیام‌ها برای جلوگیری از تغییر همزمان بین ترد رابط کاربری و ترد شبکه
        self.messages = [dict(m) for m in messages] if messages else []
        self.model_id = str(model_id or "")
        self.regen_mode = str(regen_mode or "normal").strip().lower()
        self.include_skill_profile = bool(include_skill_profile)
        self.include_memory = bool(include_memory)
        self.plugin_manager = plugin_manager
        self.chat_id = str(chat_id or "")
        self._is_cancelled = False

    def cancel(self) -> None:
        """علامت‌گذاری ورکر به عنوان لغوشده تا نتیجه آن پس از بازگشت از شبکه نادیده گرفته شود."""
        self._is_cancelled = True
        self.requestInterruption()

    def _is_aborted(self) -> bool:
        return self._is_cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_aborted():
            return
        try:
            success, content = get_chat_response(
                self.messages,
                self.model_id,
                regen_mode=self.regen_mode,
                include_skill_profile=self.include_skill_profile,
                include_memory=self.include_memory,
                plugin_manager=self.plugin_manager,
                cancel_check=self._is_aborted,
            )
        except Exception as e:
            traceback.print_exc()
            success, content = False, f"خطا در دریافت پاسخ از سرویس:\nخطای داخلی برنامه: {str(e)}"

        if not self._is_aborted():
            self.result_ready.emit(bool(success), str(content or ""))


# نام معادل سازگار با `core/api_client.py` و سایر ماژول‌ها (حذف تکرار کلاس مجزا)
ChatWorker = SuggestionWorker


class MemorySyncWorker(QThread):
    """
    ورکر پس‌زمینه ناهمگام (Non-Blocking) جهت همگام‌سازی حافظه بلندمدت میان‌چتی با صف‌بندی ایمن (Queue + Mutex).
    - از تداخل هم‌زمان دو عملیات به‌روزرسانی حافظه در دیتابیس SQLite جلوگیری می‌کند.
    - از همگام‌سازی تک‌چت و همگام‌سازی کامل تاریخچه (Bootstrapping / دکمه دستی) پشتیبانی می‌کند.
    """

    sync_started = Signal()
    memory_updated = Signal(str)             # (updated_memory_summary)
    sync_finished = Signal(bool, str, str)   # (success, summary_or_error, status_message)

    def __init__(
        self,
        chat_id: Optional[str] = None,
        sync_all: bool = False,
        force: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._queue_lock = threading.Lock()
        self._task_queue: deque = deque()
        self._is_cancelled = False

        if chat_id or sync_all:
            self._task_queue.append({
                "chat_id": str(chat_id) if chat_id else None,
                "sync_all": bool(sync_all),
                "force": bool(force),
            })

    def enqueue_task(
        self,
        chat_id: Optional[str] = None,
        sync_all: bool = False,
        force: bool = False,
    ) -> None:
        """افزودن ایمن یک درخواست همگام‌سازی جدید به صف داخلی ورکر (با حذف درخواست‌های تکراری متوالی)."""
        task = {
            "chat_id": str(chat_id) if chat_id else None,
            "sync_all": bool(sync_all),
            "force": bool(force),
        }
        with self._queue_lock:
            if not any(
                t["chat_id"] == task["chat_id"] and t["sync_all"] == task["sync_all"]
                for t in self._task_queue
            ):
                self._task_queue.append(task)

        if not self.isRunning() and not self._is_cancelled:
            self.start()

    def cancel(self) -> None:
        """علامت‌گذاری ورکر به عنوان لغوشده هنگام خروج از برنامه."""
        self._is_cancelled = True
        with self._queue_lock:
            self._task_queue.clear()
        self.requestInterruption()

    def _is_aborted(self) -> bool:
        return self._is_cancelled or self.isInterruptionRequested()

    def _pop_next_task(self) -> Optional[Dict[str, Any]]:
        with self._queue_lock:
            if self._task_queue:
                return self._task_queue.popleft()
            return None

    def run(self) -> None:
        if self._is_aborted():
            return

        with _MEMORY_SYNC_MUTEX:
            while not self._is_aborted():
                task = self._pop_next_task()
                if task is None:
                    break

                is_force = bool(task.get("force", False))
                if not is_force and not storage.get_memory_enabled():
                    continue

                self.sync_started.emit()

                try:
                    if task.get("sync_all"):
                        ok, summary_or_err, status_msg, did_change = sync_all_unsynced_chats_memory(self._is_aborted)
                    elif task.get("chat_id"):
                        ok, summary_or_err, status_msg, did_change = sync_single_chat_memory(
                            task["chat_id"], self._is_aborted
                        )
                    else:
                        ok, summary_or_err, status_msg, did_change = sync_all_unsynced_chats_memory(self._is_aborted)

                    if self._is_aborted():
                        break

                    if ok and did_change:
                        self.memory_updated.emit(summary_or_err)
                    self.sync_finished.emit(bool(ok), str(summary_or_err or ""), str(status_msg or ""))

                except Exception as e:
                    traceback.print_exc()
                    if not self._is_aborted():
                        err_text = f"خطای داخلی در همگام‌سازی حافظه میان‌چتی:\n{str(e)}"
                        self.sync_finished.emit(False, err_text, "خطا در به‌روزرسانی حافظه")


class AssessmentWorker(QThread):
    """ورکر غیرجریانی مبتنی بر QThread برای اجرای ناهمگام `evaluate_skill_assessment` در پس‌زمینه."""

    result_ready = Signal(bool, dict, str)  # (success, profile_data_dict, error_message)

    def __init__(self, exam_payload: dict, model_id: str = "", parent=None) -> None:
        super().__init__(parent)
        self.exam_payload = dict(exam_payload or {})
        self.model_id = str(model_id or "")
        self._is_cancelled = False

    def cancel(self) -> None:
        """علامت‌گذاری ورکر به عنوان لغوشده در صورت بستن برنامه یا انصراف کاربر."""
        self._is_cancelled = True
        self.requestInterruption()

    def _is_aborted(self) -> bool:
        return self._is_cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_aborted():
            return
        try:
            ok, data_or_err = evaluate_skill_assessment(self.exam_payload, model_id=self.model_id)
            if self._is_aborted():
                return
            if ok and isinstance(data_or_err, dict):
                self.result_ready.emit(True, data_or_err, "")
            else:
                self.result_ready.emit(False, {}, str(data_or_err or "خطای نامشخص در تحلیل آزمون"))
        except ValueError as val_err:
            if not self._is_aborted():
                self.result_ready.emit(False, {}, str(val_err))
        except Exception as e:
            traceback.print_exc()
            if not self._is_aborted():
                self.result_ready.emit(False, {}, f"خطای داخلی در پردازش آزمون:\n{str(e)}")


class TitleWorker(QThread):
    """یک عنوان کوتاه برای گفتگوی تازه‌ساخته‌شده تولید می‌کند."""

    result_ready = Signal(str, str)  # (title, chat_id)

    def __init__(self, user_message: str, chat_id: str, parent=None) -> None:
        super().__init__(parent)
        self.user_message = str(user_message or "")
        self.chat_id = str(chat_id or "")
        self._is_cancelled: bool = False

    def cancel(self) -> None:
        """علامت‌گذاری ورکر به عنوان لغوشده تا نتیجه کهنه پس از لغو یا خروج منتشر نشود."""
        self._is_cancelled = True
        self.requestInterruption()

    def _is_aborted(self) -> bool:
        return self._is_cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_aborted():
            return
        try:
            if not self.user_message.strip():
                return
            title = generate_chat_title(self.user_message)
            if not self._is_aborted() and title and str(title).strip():
                self.result_ready.emit(str(title).strip(), self.chat_id)
        except Exception:
            traceback.print_exc()


class ColorWorker(QThread):
    """موضوع پروژه را تشخیص داده و یک کد رنگ HEX برمی‌گرداند."""

    result_ready = Signal(str, str)  # (color_hex, chat_id)

    def __init__(self, project_text: str, chat_id: str, parent=None) -> None:
        super().__init__(parent)
        self.project_text = str(project_text or "")
        self.chat_id = str(chat_id or "")
        self._is_cancelled: bool = False

    def cancel(self) -> None:
        """علامت‌گذاری ورکر به عنوان لغوشده تا نتیجه کهنه پس از لغو یا خروج منتشر نشود."""
        self._is_cancelled = True
        self.requestInterruption()

    def _is_aborted(self) -> bool:
        return self._is_cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_aborted():
            return
        try:
            if not self.project_text.strip():
                return
            color_hex = detect_project_color(self.project_text)
            if not self._is_aborted() and color_hex and str(color_hex).strip():
                self.result_ready.emit(str(color_hex).strip(), self.chat_id)
        except Exception:
            traceback.print_exc()


class DocDecisionWorker(QThread):
    """
    ایجنت تصمیم‌گیرنده در پس‌زمینه:
    با استفاده از مدل TypeSafe Jev بررسی می‌کند که آیا پیام فعلی
    نیاز به استخراج مستندات و معرفی منابع خارجی دارد یا خیر.
    """

    result_ready = Signal(str, int, bool)  # (chat_id, message_index, is_needed)

    def __init__(
        self,
        ai_response: str,
        chat_id: str,
        msg_idx: int,
        parent=None,
        *,
        msg_id: int = 0,
        variant_idx: int = -1,
    ) -> None:
        super().__init__(parent)
        self.ai_response = str(ai_response or "")
        self.chat_id = str(chat_id or "")
        self.msg_idx = int(msg_idx)
        self.msg_id = int(msg_id or 0)
        self.variant_idx = int(variant_idx)
        self._is_cancelled: bool = False

    def cancel(self) -> None:
        """علامت‌گذاری ورکر به عنوان لغوشده تا سیگنال کهنه پس از لغو، ویرایش یا خروج منتشر نشود."""
        self._is_cancelled = True
        self.requestInterruption()

    def _is_aborted(self) -> bool:
        return self._is_cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_aborted():
            return
        try:
            if not self.ai_response.strip():
                if not self._is_aborted():
                    self.result_ready.emit(self.chat_id, self.msg_idx, False)
                return
            is_needed = bool(check_if_docs_needed(self.ai_response))
            if not self._is_aborted():
                self.result_ready.emit(self.chat_id, self.msg_idx, is_needed)
        except Exception:
            traceback.print_exc()
            if not self._is_aborted():
                self.result_ready.emit(self.chat_id, self.msg_idx, False)


class DocSearchWorker(QThread):
    """
    ساب‌ایجنت محقق در پس‌زمینه:
    پاسخ هوش مصنوعی را تحلیل کرده و بدون فریز کردن رابط کاربری،
    لینک‌های مرتبط را از سایت‌های معتبر استخراج می‌کند.
    """

    result_ready = Signal(str, int, list)  # (chat_id, message_index, list_of_results)

    def __init__(
        self,
        ai_response: str,
        chat_id: str,
        msg_idx: int,
        parent=None,
        *,
        msg_id: int = 0,
        variant_idx: int = -1,
    ) -> None:
        super().__init__(parent)
        self.ai_response = str(ai_response or "")
        self.chat_id = str(chat_id or "")
        self.msg_idx = int(msg_idx)
        self.msg_id = int(msg_id or 0)
        self.variant_idx = int(variant_idx)
        self._is_cancelled: bool = False

    def cancel(self) -> None:
        """علامت‌گذاری ورکر به عنوان لغوشده تا سیگنال کهنه پس از لغو، ویرایش یا خروج منتشر نشود."""
        self._is_cancelled = True
        self.requestInterruption()

    def _is_aborted(self) -> bool:
        return self._is_cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_aborted():
            return
        try:
            if not self.ai_response.strip():
                if not self._is_aborted():
                    self.result_ready.emit(self.chat_id, self.msg_idx, [])
                return
            results = fetch_documentation_links(self.ai_response)
            if not self._is_aborted():
                if isinstance(results, list):
                    self.result_ready.emit(self.chat_id, self.msg_idx, results)
                else:
                    self.result_ready.emit(self.chat_id, self.msg_idx, [])
        except Exception:
            traceback.print_exc()
            if not self._is_aborted():
                self.result_ready.emit(self.chat_id, self.msg_idx, [])


__all__ = [
    "SuggestionWorker",
    "ChatWorker",
    "MemorySyncWorker",
    "AssessmentWorker",
    "TitleWorker",
    "ColorWorker",
    "DocDecisionWorker",
    "DocSearchWorker",
]