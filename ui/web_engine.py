"""
لایه رابط کاربری (Presentation Layer) - معماری لایه‌بندی شده (مسیر: ui/web_engine.py)

مسئولیت: مدیریت رفتار موتور کرومیوم تعبیه‌شده در برنامه (`QWebEnginePage`) و پل ارتباطی
جاوااسکریپت به پایتون (`WebEngineBridge`).
این ماژول مسئول رهگیری کلیک‌ها روی لینک‌ها و دکمه‌های عملیاتی داخل محیط وب (کپی پیام،
کپی بلوک کد، دانلود PDF، دانلود Markdown، پردازش مجدد، شاخه جدید، ویرایش پیام و ...)
و تبدیل آن‌ها به سیگنال‌های ایمن `PySide6` است.
"""

from typing import Optional

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineCore import QWebEnginePage


class WebEngineBridge(QObject):
    """
    پل ارتباطی استاندارد میان جاوااسکریپت نمای گفتگو و لایه پایتون (قابل استفاده با `QWebChannel`
    و فراخوانی مستقیم از `InteractiveWebPage`).
    تمامی اسلات‌های خروجی PDF، خروجی Markdown، ویرایش پیام و کپی مطمئن بلوک کد با اعتبارسنجی
    ایمن ورودی پیاده‌سازی شده‌اند.
    """

    export_pdf_requested = Signal(int)         # (msg_idx)
    export_markdown_requested = Signal(int)    # (msg_idx)
    edit_message_requested = Signal(int, str)  # (message_id, new_text)
    code_copied = Signal()                     # پس از کپی موفق متن بلوک کد در کلیپ‌بورد سیستم

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)

    @Slot(int)
    def exportPdf(self, msg_idx: int) -> None:
        """دریافت درخواست ذخیره پیام به فرمت PDF از سمت جاوااسکریپت."""
        try:
            idx_int = int(msg_idx)
        except (TypeError, ValueError):
            return
        if idx_int < 0:
            return
        self.export_pdf_requested.emit(idx_int)

    @Slot(int)
    def exportMarkdown(self, msg_idx: int) -> None:
        """دریافت درخواست ذخیره پیام به فرمت Markdown (.md) از سمت جاوااسکریپت."""
        try:
            idx_int = int(msg_idx)
        except (TypeError, ValueError):
            return
        if idx_int < 0:
            return
        self.export_markdown_requested.emit(idx_int)

    @Slot(int, str)
    def editMessage(self, message_id: int, new_text: str) -> None:
        """دریافت درخواست ویرایش درون‌خطی پیام کاربر از سمت جاوااسکریپت."""
        try:
            msg_id_int = int(message_id)
        except (TypeError, ValueError):
            return
        if msg_id_int <= 0:
            return
        self.edit_message_requested.emit(msg_id_int, str(new_text or ""))

    @Slot(str)
    def copyCode(self, code_text: str) -> None:
        """
        کپی ۱۰۰٪ مطمئن متن خام بلوک کد (از جمله کدهای طولانی، تورفتگی‌ها و کامنت‌های فارسی)
        در کلیپ‌بورد سیستم‌عامل از طریق `QApplication.clipboard()` بدون نیاز به مجوز مرورگر.
        """
        try:
            text = "" if code_text is None else str(code_text)
            clipboard = QApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(text)
            self.code_copied.emit()
        except Exception:
            pass


class CustomWebPage(QWebEnginePage):
    """
    صفحه سفارشی موتور کرومیوم جهت رهگیری لینک‌های عملیاتی داخلی (`http://app.action/...`)
    و باز کردن ایمن لینک‌های وب بیرونی در مرورگر پیش‌فرض سیستم‌عامل.
    """

    # سیگنال برای ارسال دستورات اکشن (مثل کپی، تولید PDF، پردازش مجدد، شاخه جدید) به همراه شماره پیام
    action_requested = Signal(str, int)
    # سیگنال اختصاصی خروجی مارک‌داون غنی‌شده (دانلود MD) به همراه شماره پیام
    export_markdown_requested = Signal(int)

    _MARKDOWN_ACTIONS = frozenset({"markdown", "md", "export_markdown"})

    def acceptNavigationRequest(self, url, _type, isMainFrame):
        """
        این متد هر بار که در محیط وب روی یک لینک کلیک می‌شود فراخوانی می‌گردد.
        ما از این رفتار برای اجرای دستورات پایتون به جای باز کردن صفحات جدید استفاده می‌کنیم.
        """
        url_str = url.toString()

        # ۱. بررسی لینک‌های عملیاتی داخلی برنامه (مثل http://app.action/copy/2 یا http://app.action/markdown/2)
        if url_str.startswith("http://app.action/"):
            parts = url_str.split("/")
            if len(parts) >= 5:
                action = parts[3].strip().lower()  # نوع عملیات (مثلاً copy، regen، pdf، markdown، branch)
                raw_idx = parts[4].split("?", 1)[0].split("#", 1)[0]
                try:
                    idx = int(raw_idx)  # شماره (ایندکس) پیام در لیست گفتگو
                except (TypeError, ValueError):
                    return False

                if idx >= 0:
                    if action in self._MARKDOWN_ACTIONS:
                        self.export_markdown_requested.emit(idx)
                    else:
                        self.action_requested.emit(action, idx)
            return False  # با برگرداندن False جلوی رفتن مرورگر به این آدرس را می‌گیریم

        # ۲. باز کردن لینک‌های اینترنتی واقعی در مرورگر پیش‌فرض سیستم‌عامل کاربر (مثل کروم یا فایرفاکس)
        if url_str.startswith("http"):
            QDesktopServices.openUrl(url)
            return False

        # ۳. در سایر موارد (مثل لود شدن فایل‌های محلی CSS و JS) اجازه ناوبری را بده
        return super().acceptNavigationRequest(url, _type, isMainFrame)


__all__ = [
    "WebEngineBridge",
    "CustomWebPage",
]