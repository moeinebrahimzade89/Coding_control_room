"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/pdf_exporter.py)

مسئولیت: دریافت محتوای مارک‌داون (یا HTML ازپیش‌رندرشده)، تنظیم فونت‌های اختصاصی و خروجی گرفتن
به صورت فایل PDF از طریق QWebEnginePage مخفی (Headless).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QMarginsF, QObject, Signal
from PySide6.QtGui import QPageLayout, QPageSize
from PySide6.QtWebEngineCore import QWebEnginePage

import markdown

from data import storage
from utils.template import PDF_HTML_TEMPLATE


# نشانگر صریح HTML ازپیش‌رندرشده جهت جلوگیری از عبور مجدد HTML از پارسر مارک‌داون
PDF_PRERENDERED_HTML_MARKER: str = "<!-- CCR_PDF_PRERENDERED_HTML -->"


def render_pdf_body_html(message_content: str, *, is_html: bool = False) -> str:
    """
    تبدیل ایمن محتوای ورودی به بدنه HTML چاپ PDF:
    - اگر `is_html=True` باشد یا متن با نشانگر `PDF_PRERENDERED_HTML_MARKER` آغاز شود،
      HTML ازپیش‌رندرشده بدون اجرای مجدد `markdown.markdown` (و بدون تزریق `<br />` اضافه)
      مستقیماً برگردانده می‌شود.
    - در غیر این صورت (ورودی مارک‌داون خام)، تبدیل استاندارد مارک‌داون به HTML انجام می‌گردد.
    """
    raw = str(message_content or "")
    stripped_left = raw.lstrip()

    if stripped_left.startswith(PDF_PRERENDERED_HTML_MARKER):
        return stripped_left[len(PDF_PRERENDERED_HTML_MARKER):].lstrip("\r\n")

    if is_html:
        return raw

    return markdown.markdown(
        raw,
        extensions=["fenced_code", "tables", "nl2br", "sane_lists"],
    )


class PdfExporter(QObject):
    """اکسپورتر استاندارد پیام‌ها به فایل PDF با استفاده از موتور کرومیوم (QWebEnginePage)."""

    # سیگنال برای اطلاع به رابط کاربری پس از اتمام کار (وضعیت موفقیت، مسیر فایل یا پیام خطا)
    export_finished = Signal(bool, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        # نگهداری نمونه صفحه وب برای جلوگیری از حذف شدن توسط زباله‌روب (Garbage Collector)
        self._pdf_page: Optional[QWebEnginePage] = None

    def _release_pdf_page(self) -> None:
        """آزادسازی ایمن نمونه قبلی QWebEnginePage جهت جلوگیری از نشت حافظه."""
        if self._pdf_page is not None:
            old_page = self._pdf_page
            self._pdf_page = None
            try:
                old_page.deleteLater()
            except RuntimeError:
                pass

    def export_message(
        self,
        message_content: str,
        file_path: str,
        *,
        is_html: bool = False,
    ) -> None:
        """دریافت متن پیام (مارک‌داون خام یا HTML ازپیش‌رندرشده) و مسیر فایل، و شروع فرآیند تولید PDF."""
        try:
            clean_file_path = str(file_path or "").strip()
            if not clean_file_path:
                raise ValueError("مسیر ذخیره فایل PDF نمی‌تواند خالی باشد.")

            # آزادسازی ایمن صفحه وب قبلی در صورت باقی ماندن از یک تلاش ناتمام
            self._release_pdf_page()

            # ۱. تبدیل مارک‌داون به HTML (یا عبور مستقیم HTML ازپیش‌رندرشده بدون رندر دوگانه)
            parsed_html = render_pdf_body_html(message_content, is_html=is_html)

            # ۲. دریافت نام فنی فونت و مقدار اسلایدر از دیتابیس (هماهنگ با سیستم جدید storage)
            font_family, slider_val = storage.get_chat_font()
            safe_font_family = (
                str(font_family or "Tahoma").replace('"', "").replace("\n", " ").strip() or "Tahoma"
            )
            try:
                slider_int = int(slider_val)
            except (TypeError, ValueError):
                slider_int = 3

            size_map = {1: 13, 2: 15, 3: 17, 4: 20, 5: 24}
            font_size = size_map.get(slider_int, 17)

            # ۳. جایگذاری متغیرها در قالب HTML آماده
            pdf_html = (
                PDF_HTML_TEMPLATE.replace("/*PDF_FONT*/", safe_font_family)
                .replace("/*PDF_SIZE*/", str(font_size))
                .replace("/*PARSED_HTML*/", parsed_html)
            )

            # ۴. ایجاد صفحه وب مخفی برای تولید PDF
            page = QWebEnginePage(self)
            self._pdf_page = page

            # تابع داخلی: وقتی محتوای HTML کاملاً بارگذاری شد
            def on_load_finished(ok: bool) -> None:
                if self._pdf_page is not page:
                    return
                if not ok:
                    self._release_pdf_page()
                    self.export_finished.emit(False, "خطا در بارگذاری موتور وب برای تولید PDF.")
                    return

                try:
                    # تنظیمات حاشیه و ابعاد کاغذ A4 با Enumهای استاندارد Qt 6
                    layout = QPageLayout(
                        QPageSize(QPageSize.PageSizeId.A4),
                        QPageLayout.Orientation.Portrait,
                        QMarginsF(15, 15, 15, 15),
                        QPageLayout.Unit.Millimeter,
                    )
                    page.printToPdf(clean_file_path, layout)
                except Exception:
                    try:
                        # پشتیبان (Fallback) در صورت عدم پشتیبانی از تنظیمات Layout
                        page.printToPdf(clean_file_path)
                    except Exception as print_err:
                        self._release_pdf_page()
                        self.export_finished.emit(False, f"خطا در شروع چاپ PDF:\n{print_err}")

            # تابع داخلی: وقتی چاپ PDF تمام شد
            def on_pdf_finished(filepath: str, success: bool) -> None:
                if self._pdf_page is not page:
                    return
                self._release_pdf_page()
                self.export_finished.emit(success, filepath)

            # ۵. اتصال سیگنال‌های صفحه وب به توابع داخلی
            page.loadFinished.connect(on_load_finished)
            page.pdfPrintingFinished.connect(on_pdf_finished)

            # ۶. تزریق HTML نهایی برای شروع رندر
            page.setHtml(pdf_html)

        except Exception as e:
            self._release_pdf_page()
            self.export_finished.emit(False, f"آماده‌سازی فایل با خطا مواجه شد:\n{str(e)}")


__all__ = [
    "PDF_PRERENDERED_HTML_MARKER",
    "render_pdf_body_html",
    "PdfExporter",
]