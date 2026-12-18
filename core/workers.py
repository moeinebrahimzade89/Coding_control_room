"""
لایه هسته و منطق برنامه (Core Layer) - معماری لایه‌بندی شده (مسیر: core/workers.py)

لایه‌ی پردازش پس‌زمینه (Workers).
هر کلاس مستقیماً از QThread ارث‌بری می‌کند تا باگ‌های مدیریت حافظه و کرش سطح C++
ناشی از الگوی QObject + moveToThread در PySide6 به طور کامل حذف شوند.
پشتیبانی کامل از:
- حالت‌های بازتولید ۵ گانه پاسخ (`regen_mode`)
- کنترل شرطی ارسال نتایج آزمون تعیین سطح به مدل (`include_skill_profile`)
- کنترل شرطی تزریق حافظه بلندمدت میان‌چتی (`include_memory`)
- دسترسی یکپارچه به `MemorySyncWorker` (ورکر صف‌بندی‌شده همگام‌سازی حافظه میان‌چتی)
"""

import traceback
from PySide6.QtCore import QThread, Signal

from core.api_client import (
    get_chat_response,
    generate_chat_title,
    detect_project_color,
    fetch_documentation_links,
    check_if_docs_needed,
    MemorySyncWorker,
)


class SuggestionWorker(QThread):
    """
    پاسخ اصلی (پیشنهاد پروژه یا بررسی راه‌حل) را از مدل انتخاب‌شده می‌گیرد.
    پشتیبانی کامل از بازتولید ۵ حالته (`regen_mode`)، ارسال شرطی کارنامه آزمون (`include_skill_profile`)
    و ارسال شرطی حافظه بلندمدت میان‌چتی (`include_memory`).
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
    ):
        super().__init__(parent)
        # کپی سطحی از لیست پیام‌ها برای جلوگیری از تغییر همزمان بین ترد رابط کاربری و ترد شبکه
        self.messages = [dict(m) for m in messages] if messages else []
        self.model_id = str(model_id or "")
        self.regen_mode = str(regen_mode or "normal").strip().lower()
        self.include_skill_profile = bool(include_skill_profile)
        self.include_memory = bool(include_memory)
        self._is_cancelled = False

    def cancel(self):
        """علامت‌گذاری ورکر به عنوان لغوشده تا نتیجه آن پس از بازگشت از شبکه نادیده گرفته شود."""
        self._is_cancelled = True

    def run(self):
        if self._is_cancelled:
            return
        try:
            success, content = get_chat_response(
                self.messages,
                self.model_id,
                regen_mode=self.regen_mode,
                include_skill_profile=self.include_skill_profile,
                include_memory=self.include_memory,
            )
        except Exception as e:
            traceback.print_exc()
            success, content = False, f"خطا در دریافت پاسخ از سرویس:\nخطای داخلی برنامه: {str(e)}"

        if not self._is_cancelled:
            self.result_ready.emit(bool(success), str(content or ""))


class TitleWorker(QThread):
    """یک عنوان کوتاه برای گفتگوی تازه‌ساخته‌شده تولید می‌کند."""

    result_ready = Signal(str, str)  # (title, chat_id)

    def __init__(self, user_message: str, chat_id: str, parent=None):
        super().__init__(parent)
        self.user_message = str(user_message or "")
        self.chat_id = str(chat_id or "")

    def run(self):
        try:
            if not self.user_message.strip():
                return
            title = generate_chat_title(self.user_message)
            if title and str(title).strip():
                self.result_ready.emit(str(title).strip(), self.chat_id)
        except Exception:
            traceback.print_exc()


class ColorWorker(QThread):
    """موضوع پروژه را تشخیص داده و یک کد رنگ HEX برمی‌گرداند."""

    result_ready = Signal(str, str)  # (color_hex, chat_id)

    def __init__(self, project_text: str, chat_id: str, parent=None):
        super().__init__(parent)
        self.project_text = str(project_text or "")
        self.chat_id = str(chat_id or "")

    def run(self):
        try:
            if not self.project_text.strip():
                return
            color_hex = detect_project_color(self.project_text)
            if color_hex and str(color_hex).strip():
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

    def __init__(self, ai_response: str, chat_id: str, msg_idx: int, parent=None):
        super().__init__(parent)
        self.ai_response = str(ai_response or "")
        self.chat_id = str(chat_id or "")
        self.msg_idx = int(msg_idx)

    def run(self):
        try:
            if not self.ai_response.strip():
                self.result_ready.emit(self.chat_id, self.msg_idx, False)
                return
            is_needed = bool(check_if_docs_needed(self.ai_response))
            self.result_ready.emit(self.chat_id, self.msg_idx, is_needed)
        except Exception:
            traceback.print_exc()
            self.result_ready.emit(self.chat_id, self.msg_idx, False)


class DocSearchWorker(QThread):
    """
    ساب‌ایجنت محقق در پس‌زمینه:
    پاسخ هوش مصنوعی را تحلیل کرده و بدون فریز کردن رابط کاربری،
    لینک‌های مرتبط را از سایت‌های معتبر استخراج می‌کند.
    """

    result_ready = Signal(str, int, list)  # (chat_id, message_index, list_of_results)

    def __init__(self, ai_response: str, chat_id: str, msg_idx: int, parent=None):
        super().__init__(parent)
        self.ai_response = str(ai_response or "")
        self.chat_id = str(chat_id or "")
        self.msg_idx = int(msg_idx)

    def run(self):
        try:
            if not self.ai_response.strip():
                self.result_ready.emit(self.chat_id, self.msg_idx, [])
                return
            results = fetch_documentation_links(self.ai_response)
            if isinstance(results, list):
                self.result_ready.emit(self.chat_id, self.msg_idx, results)
            else:
                self.result_ready.emit(self.chat_id, self.msg_idx, [])
        except Exception:
            traceback.print_exc()
            self.result_ready.emit(self.chat_id, self.msg_idx, [])


__all__ = [
    "SuggestionWorker",
    "TitleWorker",
    "ColorWorker",
    "DocDecisionWorker",
    "DocSearchWorker",
    "MemorySyncWorker",
]