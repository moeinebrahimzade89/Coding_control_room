"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/pdf_exporter.py)

مسئولیت: دریافت محتوای مارک‌داون، تبدیل آن به HTML، تنظیم فونت‌های اختصاصی و خروجی گرفتن به صورت فایل PDF.
این کلاس از QWebEnginePage به صورت مخفی (Headless) برای رندر و چاپ PDF استفاده می‌کند.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QMarginsF, QObject, Signal
from PySide6.QtGui import QPageLayout, QPageSize
from PySide6.QtWebEngineCore import QWebEnginePage

import markdown

from data import storage
from utils.template import PDF_HTML_TEMPLATE


class PdfExporter(QObject):
    # سیگنال برای اطلاع به رابط کاربری پس از اتمام کار (وضعیت موفقیت، مسیر فایل یا پیام خطا)
    export_finished = Signal(bool, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        # نگهداری نمونه صفحه وب برای جلوگیری از حذف شدن توسط زباله‌روب (Garbage Collector)
        self._pdf_page: Optional[QWebEnginePage] = None

    def _release_pdf_page(self) -> None:
        """آزادسازی ایمن نمونه قبلی QWebEnginePage جهت جلوگیری از نشت حافظه."""
        if self._pdf_page is not None:
            try:
                self._pdf_page.deleteLater()
            except RuntimeError:
                pass
            self._pdf_page = None

    def export_message(self, message_content: str, file_path: str) -> None:
        """دریافت متن پیام و مسیر فایل، و شروع فرآیند تولید PDF."""
        try:
            # آزادسازی ایمن صفحه وب قبلی در صورت باقی ماندن از یک تلاش ناتمام
            self._release_pdf_page()

            # ۱. تبدیل مارک‌داون به HTML
            parsed_html = markdown.markdown(
                message_content,
                extensions=["fenced_code", "tables", "nl2br", "sane_lists"],
            )

            # ۲. دریافت نام فنی فونت و مقدار اسلایدر از دیتابیس (هماهنگ با سیستم جدید storage)
            font_family, slider_val = storage.get_chat_font()
            size_map = {1: 13, 2: 15, 3: 17, 4: 20, 5: 24}
            font_size = size_map.get(slider_val, 17)

            # ۳. جایگذاری متغیرها در قالب HTML آماده
            pdf_html = (
                PDF_HTML_TEMPLATE.replace("/*PDF_FONT*/", font_family)
                .replace("/*PDF_SIZE*/", str(font_size))
                .replace("/*PARSED_HTML*/", parsed_html)
            )

            # ۴. ایجاد صفحه وب مخفی برای تولید PDF
            page = QWebEnginePage(self)
            self._pdf_page = page

            # تابع داخلی: وقتی محتوای HTML کاملاً بارگذاری شد
            def on_load_finished(ok: bool) -> None:
                if ok and self._pdf_page is page:
                    try:
                        # تنظیمات حاشیه و ابعاد کاغذ A4 با Enumهای استاندارد Qt 6
                        layout = QPageLayout(
                            QPageSize(QPageSize.PageSizeId.A4),
                            QPageLayout.Orientation.Portrait,
                            QMarginsF(15, 15, 15, 15),
                            QPageLayout.Unit.Millimeter,
                        )
                        page.printToPdf(file_path, layout)
                    except Exception:
                        # پشتیبان (Fallback) در صورت عدم پشتیبانی از تنظیمات Layout
                        page.printToPdf(file_path)
                else:
                    if self._pdf_page is page:
                        self._release_pdf_page()
                    self.export_finished.emit(False, "خطا در بارگذاری موتور وب برای تولید PDF.")

            # تابع داخلی: وقتی چاپ PDF تمام شد
            def on_pdf_finished(filepath: str, success: bool) -> None:
                if self._pdf_page is page:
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