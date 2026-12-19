"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/file_processor.py)

مسئولیت: پردازش، اعتبارسنجی و آماده‌سازی فایل‌های پیوست چندوجهی (Multimodal File Upload).
شامل سه استراتژی تفکیک‌شده:
۱. فایل‌های کد و متنی: تشخیص ایمن انکودینگ و تزریق در قالب تگ‌های <attached_file name="..." lang="...">.
۲. تصاویر و اسکرین‌شات‌ها (از فایل یا کلیپ‌بورد): تغییر اندازه هوشمند برای بهینه‌سازی مصرف توکن و تبدیل به Base64 Data URL.
۳. اسناد PDF: استخراج متن صفحات سند همراه با شماره صفحه و مدیریت سقف کاراکتر.
همچنین تولید متادیتای سبک (بدون ذخیره Base64 سنگین) جهت ثبت بهینه در دیتابیس SQLite.
"""

from __future__ import annotations

import base64
import html
import os
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

# ایمپورت ایمن کتابخانه‌های استخراج متن PDF (پشتیبانی چندگانه از کتابخانه‌های رایج پایتون)
_PDF_BACKEND: Optional[str] = None
fitz: Any = None
pypdf: Any = None
PyPDF2: Any = None

try:
    import fitz  # type: ignore[import-not-found, no-redef]
    _PDF_BACKEND = "pymupdf"
except ImportError:
    try:
        import pypdf  # type: ignore[import-not-found, no-redef]
        _PDF_BACKEND = "pypdf"
    except ImportError:
        try:
            import PyPDF2  # type: ignore[import-not-found, no-redef]
            _PDF_BACKEND = "pypdf2"
        except ImportError:
            _PDF_BACKEND = None


# ===================================================================
# ۱. ثابت‌ها، محدودیت‌ها، الگوی پیش‌کامپایل‌شده و نگاشت پسوند فایل‌ها
# ===================================================================

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # سقف حجم هر فایل: ۱۰ مگابایت
MAX_ATTACHMENTS_PER_MESSAGE = 5         # حداکثر تعداد فایل همزمان در یک پیام
MAX_TEXT_CHARS_PER_FILE = 60_000        # سقف کاراکتر متنی هر فایل برای جلوگیری از سرریز توکن
MAX_IMAGE_DIMENSION = 1280              # حداکثر عرض/ارتفاع تصویر پس از فشرده‌سازی هوشمند
THUMBNAIL_DIMENSION = 64                # ابعاد بندانگشتی (Thumbnail) برای چیپ‌های رابط کاربری

# الگوی پیش‌کامپایل‌شده جهت حذف بلوک‌های <attached_file> از متن نمایشی حباب پیام کاربر
_ATTACHED_FILE_DISPLAY_RE: re.Pattern[str] = re.compile(
    r"\s*<attached_file\b[^>]*>.*?</attached_file>\s*",
    flags=re.DOTALL | re.IGNORECASE,
)

# نگاشت پسوند فایل‌های کد و متنی به شناسه زبان استاندارد
CODE_AND_TEXT_EXTENSIONS: Dict[str, str] = {
    ".py": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hxx": "cpp",
    ".java": "java",
    ".rs": "rust",
    ".go": "go",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".swift": "swift",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".sass": "sass",
    ".json": "json",
    ".xml": "xml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".conf": "ini",
    ".env": "dotenv",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".log": "log",
    ".sql": "sql",
    ".csv": "csv",
    ".tsv": "tsv",
    ".sh": "bash",
    ".bash": "bash",
    ".bat": "batch",
    ".ps1": "powershell",
    ".dockerfile": "dockerfile",
    ".gitignore": "gitignore",
    ".cmake": "cmake",
    ".makefile": "makefile",
}

# پسوندهای مجاز تصویر
IMAGE_EXTENSIONS: Dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}

# پسوندهای مجاز اسناد
PDF_EXTENSIONS = {".pdf"}

# لیست پسوندهای باینری، اجرایی و مخرب که صراحتاً مسدود می‌شوند
BLOCKED_BINARY_EXTENSIONS = {
    ".exe", ".dll", ".so", ".dylib", ".bin", ".msi", ".com", ".scr",
    ".vbs", ".pif", ".cmd", ".sys", ".drv", ".iso", ".img", ".dmg",
    ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz",
    ".mp3", ".mp4", ".mkv", ".avi", ".mov", ".wav", ".flac",
    ".pyc", ".pyo", ".pyd", ".class", ".o", ".obj", ".lib", ".a",
}


# ===================================================================
# ۲. مدل داده پیوست پردازش‌شده (ProcessedAttachment)
# ===================================================================

@dataclass
class ProcessedAttachment:
    """
    نگهدارنده اطلاعات کامل یک فایل پردازش‌شده در حافظه موقت (قبل از ارسال پیام).
    فیلدهای سنگین (مثل data_url و extracted_text) فقط برای ارسال به API استفاده می‌شوند
    و متد to_db_metadata() صرفاً متادیتای سبک را برای ذخیره در SQLite خروجی می‌دهد.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    filepath: str = ""
    extension: str = ""           # مانند '.py' یا '.png'
    category: str = "code"        # 'code' | 'text' | 'image' | 'pdf'
    language: str = "text"        # شناسه زبان برنامه‌نویسی یا نوع فایل
    size_bytes: int = 0
    size_label: str = "0 KB"
    mime_type: str = "text/plain"
    extracted_text: str = ""      # محتوای متنی استخراج‌شده برای فایل‌های کد/متن/PDF
    data_url: str = ""            # رشته Base64 Data URL برای ارسال تصاویر به API
    thumbnail_data_url: str = ""  # بندانگشتی کوچک Base64 برای نمایش در چیپ‌ها و حباب چت
    page_count: int = 0           # تعداد صفحات (ویژه اسناد PDF)
    truncated: bool = False       # آیا متن به دلیل طولانی بودن کوتاه شده است؟

    def to_db_metadata(self) -> Dict[str, Any]:
        """
        تولید دیکشنری متادیتای سبک برای ذخیره در ستون messages دیتابیس SQLite.
        رشته‌های سنگین Base64 اصلی و متن کامل فایل در دیتابیس ذخیره نمی‌شوند تا
        حجم chat_history.db کوچک و سرعت بارگذاری بالا بماند.
        """
        meta: Dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "extension": self.extension,
            "category": self.category,
            "language": self.language,
            "size_bytes": self.size_bytes,
            "size_label": self.size_label,
            "mime_type": self.mime_type,
        }
        if self.page_count > 0:
            meta["page_count"] = self.page_count
        if self.truncated:
            meta["truncated"] = True
        # برای تصاویر، فقط یک بندانگشتی بسیار کوچک (چند کیلوبایت) نگه می‌داریم تا در تاریخچه وب نمایش داده شود
        if self.category == "image" and self.thumbnail_data_url:
            meta["thumbnail"] = self.thumbnail_data_url
        return meta


# ===================================================================
# ۳. توابع کمکی فرمت‌دهی، فیلتر فایل و اعتبارسنجی
# ===================================================================

def format_file_size(size_bytes: int) -> str:
    """تبدیل حجم فایل بر حسب بایت به رشته خوانا (B, KB, MB)."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    kb = size_bytes / 1024.0
    if kb < 1024:
        return f"{kb:.1f} KB" if kb < 10 else f"{int(round(kb))} KB"
    mb = kb / 1024.0
    return f"{mb:.2f} MB"


def shorten_filename(filename: str, max_length: int = 24) -> str:
    """کوتاه‌سازی هوشمند نام فایل‌های طولانی با حفظ نام پسوند."""
    if not filename or len(filename) <= max_length:
        return filename
    base, ext = os.path.splitext(filename)
    keep = max(6, max_length - len(ext) - 3)
    head = keep // 2 + (keep % 2)
    tail = keep // 2
    return f"{base[:head]}…{base[-tail:]}{ext}"


def get_file_dialog_filter() -> str:
    """رشته فیلتر استاندارد برای پنجره انتخاب فایل (QFileDialog)."""
    code_exts = " ".join(f"*{ext}" for ext in sorted(CODE_AND_TEXT_EXTENSIONS.keys()))
    img_exts = " ".join(f"*{ext}" for ext in sorted(IMAGE_EXTENSIONS.keys()))
    return (
        f"همه فایل‌های مجاز ({code_exts} {img_exts} *.pdf);;"
        f"فایل‌های کد و متن ({code_exts});;"
        f"تصاویر و اسکرین‌شات ({img_exts});;"
        f"اسناد PDF (*.pdf)"
    )


def _is_binary_stream(sample_bytes: bytes) -> bool:
    """بررسی بایت‌های ابتدایی فایل برای تشخیص فایل‌های باینری ناشناخته (وجود Null Byte)."""
    if not sample_bytes:
        return False
    if b"\x00" in sample_bytes:
        return True
    return False


def validate_file_before_processing(
    filepath: str,
    current_attachments_count: int = 0,
) -> Tuple[bool, str]:
    """
    اعتبارسنجی کامل فایل پیش از پردازش:
    ۱. بررسی محدودیت تعداد فایل همزمان.
    ۲. بررسی وجود فایل و دسترسی خواندن.
    ۳. بررسی سقف حجم ۱۰ مگابایت.
    ۴. فیلتر پسوندهای باینری مخرب و غیرمجاز.
    """
    if current_attachments_count >= MAX_ATTACHMENTS_PER_MESSAGE:
        return False, f"حداکثر {MAX_ATTACHMENTS_PER_MESSAGE} فایل را می‌توانید به صورت همزمان در یک پیام پیوست کنید."

    if not filepath or not os.path.exists(filepath) or not os.path.isfile(filepath):
        return False, "فایل انتخاب‌شده یافت نشد یا معتبر نیست."

    filename = os.path.basename(filepath)
    _, ext = os.path.splitext(filename.lower())

    # بررسی فایل‌های بدون پسوند معروف مانند Dockerfile یا Makefile
    lower_name = filename.lower()
    if not ext and lower_name in ("dockerfile", "makefile"):
        ext = f".{lower_name}"

    if ext in BLOCKED_BINARY_EXTENSIONS:
        return False, f"پیوست فایل‌های باینری، اجرایی یا فشرده ({ext}) به دلایل امنیتی مجاز نیست."

    try:
        file_size = os.path.getsize(filepath)
    except OSError:
        return False, f"امکان خواندن اطلاعات فایل «{filename}» وجود ندارد."

    if file_size <= 0:
        return False, f"فایل «{filename}» خالی (۰ بایت) است."

    if file_size > MAX_FILE_SIZE_BYTES:
        size_str = format_file_size(file_size)
        return False, f"حجم فایل «{filename}» ({size_str}) بیشتر از سقف مجاز ۱۰ مگابایت است."

    is_known_ext = (
        ext in CODE_AND_TEXT_EXTENSIONS
        or ext in IMAGE_EXTENSIONS
        or ext in PDF_EXTENSIONS
    )

    if not is_known_ext:
        # اگر پسوند ناشناخته بود، بررسی می‌کنیم آیا یک فایل متنی ساده است یا باینری
        try:
            with open(filepath, "rb") as f:
                head = f.read(4096)
            if _is_binary_stream(head):
                return False, f"فرمت فایل «{filename}» پشتیبانی نمی‌شود (فایل باینری غیرمجاز)."
        except Exception:
            return False, f"امکان بررسی محتوای فایل «{filename}» وجود ندارد."

    return True, ""


# ===================================================================
# ۴. پردازشگرهای تخصصی (کد/متن، تصویر، PDF و کلیپ‌بورد)
# ===================================================================

def read_text_file_safely(filepath: str, max_chars: int = MAX_TEXT_CHARS_PER_FILE) -> Tuple[str, bool]:
    """
    خواندن ایمن فایل‌های کد و متنی با تشخیص خودکار انکودینگ
    (UTF-8، UTF-8-SIG، UTF-16، CP1256 فارسی و Latin-1).
    خروجی: (متن استخراج‌شده, آیا_متن_کوتاه_شده_است)
    """
    with open(filepath, "rb") as f:
        raw_bytes = f.read(MAX_FILE_SIZE_BYTES + 1)

    if _is_binary_stream(raw_bytes[:2048]):
        # بررسی استثنا برای UTF-16 که دارای بایت صفر است ولی BOM دارد
        if not (raw_bytes.startswith(b"\xff\xfe") or raw_bytes.startswith(b"\xfe\xff")):
            raise ValueError("این فایل حاوی داده‌های باینری است و به عنوان کد یا متن قابل خواندن نیست.")

    decoded_text: Optional[str] = None
    encodings_to_try = ("utf-8-sig", "utf-8", "utf-16", "cp1256", "windows-1252", "latin-1")

    for enc in encodings_to_try:
        try:
            decoded_text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue

    if decoded_text is None:
        decoded_text = raw_bytes.decode("utf-8", errors="replace")

    # نرمال‌سازی کاراکترهای پایان خط
    decoded_text = decoded_text.replace("\r\n", "\n").replace("\r", "\n")

    truncated = False
    if len(decoded_text) > max_chars:
        decoded_text = (
            decoded_text[:max_chars]
            + f"\n\n... [ادامه فایل به دلیل طولانی بودن بیش از {max_chars:,} کاراکتر خلاصه‌سازی شد] ..."
        )
        truncated = True

    return decoded_text, truncated


def extract_pdf_text_safely(filepath: str, max_chars: int = MAX_TEXT_CHARS_PER_FILE) -> Tuple[str, int, bool]:
    """
    استخراج ساختاریافته متن صفحات سند PDF به همراه شماره هر صفحه.
    از PyMuPDF (fitz)، pypdf یا PyPDF2 در صورت نصب بودن استفاده می‌کند.
    خروجی: (متن استخراج‌شده با شماره صفحات, تعداد کل صفحات, آیا_کوتاه_شده_است)
    """
    if _PDF_BACKEND is None:
        raise RuntimeError(
            "برای استخراج متن اسناد PDF، لطفاً یکی از کتابخانه‌های سبک `pypdf` یا `PyMuPDF` را نصب کنید:\n"
            "pip install pypdf"
        )

    pages_output: List[str] = []
    total_pages = 0
    accumulated_chars = 0
    truncated = False

    if _PDF_BACKEND == "pymupdf" and fitz is not None:
        doc = fitz.open(filepath)
        try:
            total_pages = len(doc)
            for idx, page in enumerate(doc, start=1):
                page_text = (page.get_text("text") or "").strip()
                if page_text:
                    formatted_page = f"--- [صفحه {idx} از {total_pages}] ---\n{page_text}"
                    pages_output.append(formatted_page)
                    accumulated_chars += len(formatted_page)
                    if accumulated_chars >= max_chars:
                        truncated = True
                        break
        finally:
            doc.close()

    elif _PDF_BACKEND in ("pypdf", "pypdf2"):
        reader_cls = pypdf.PdfReader if (_PDF_BACKEND == "pypdf" and pypdf is not None) else PyPDF2.PdfReader
        reader = reader_cls(filepath)
        total_pages = len(reader.pages)
        for idx, page in enumerate(reader.pages, start=1):
            try:
                page_text = (page.extract_text() or "").strip()
            except Exception:
                page_text = ""
            if page_text:
                formatted_page = f"--- [صفحه {idx} از {total_pages}] ---\n{page_text}"
                pages_output.append(formatted_page)
                accumulated_chars += len(formatted_page)
                if accumulated_chars >= max_chars:
                    truncated = True
                    break

    full_text = "\n\n".join(pages_output).strip()
    if not full_text:
        raise ValueError(
            "متن قابل استخراجی در این فایل PDF یافت نشد (احتمالاً فایل به صورت تصویر اسکن‌شده است)."
        )

    if len(full_text) > max_chars:
        full_text = (
            full_text[:max_chars]
            + f"\n\n... [ادامه سند PDF پس از {max_chars:,} کاراکتر خلاصه‌سازی شد] ..."
        )
        truncated = True

    return full_text, total_pages, truncated


def _qimage_to_data_url(image: QImage, max_dim: int, quality: int = 85) -> Tuple[str, str, int]:
    """
    تغییر اندازه هوشمند QImage با حفظ نسبت ابعاد (Aspect Ratio) و تبدیل به رشته Base64 Data URL.
    خروجی: (data_url, mime_type, encoded_byte_size)
    """
    if image.isNull():
        raise ValueError("تصویر نامعتبر است یا قابل رمزگشایی نیست.")

    scaled = image
    if image.width() > max_dim or image.height() > max_dim:
        scaled = image.scaled(
            max_dim,
            max_dim,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    # اگر تصویر دارای کانال شفافیت (Alpha) باشد از PNG و در غیر این صورت از JPEG بهینه استفاده می‌کنیم
    has_alpha = scaled.hasAlphaChannel()
    fmt = "PNG" if has_alpha else "JPEG"
    mime_type = "image/png" if has_alpha else "image/jpeg"

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    scaled.save(buffer, fmt, quality if fmt == "JPEG" else -1)
    raw_bytes = bytes(buffer.data())
    buffer.close()

    # اگر حجم PNG خیلی زیاد شد، آن را روی پس‌زمینه سفید/تیره به JPEG فشرده تبدیل می‌کنیم تا توکن کمتری مصرف شود
    if fmt == "PNG" and len(raw_bytes) > 1.5 * 1024 * 1024:
        rgb_image = scaled.convertToFormat(QImage.Format.Format_RGB888)
        buffer_jpg = QBuffer()
        buffer_jpg.open(QIODevice.OpenModeFlag.WriteOnly)
        rgb_image.save(buffer_jpg, "JPEG", quality)
        raw_bytes = bytes(buffer_jpg.data())
        buffer_jpg.close()
        mime_type = "image/jpeg"

    b64_str = base64.b64encode(raw_bytes).decode("ascii")
    data_url = f"data:{mime_type};base64,{b64_str}"
    return data_url, mime_type, len(raw_bytes)


def process_qimage_attachment(
    qimage: QImage,
    custom_name: str = "clipboard_screenshot.png",
    current_attachments_count: int = 0,
) -> Tuple[Optional[ProcessedAttachment], str]:
    """
    پردازش مستقیم تصویر دریافت‌شده از کلیپ‌بورد (Ctrl+V) بدون نیاز به ذخیره فایل روی دیسک.
    خروجی: (ProcessedAttachment یا None, پیام خطا در صورت وجود)
    """
    if current_attachments_count >= MAX_ATTACHMENTS_PER_MESSAGE:
        return None, f"حداکثر {MAX_ATTACHMENTS_PER_MESSAGE} فایل را می‌توانید به صورت همزمان پیوست کنید."

    if qimage is None or qimage.isNull():
        return None, "تصویری در کلیپ‌بورد یافت نشد."

    try:
        data_url, mime_type, byte_len = _qimage_to_data_url(qimage, MAX_IMAGE_DIMENSION, quality=85)
        thumb_url, _, _ = _qimage_to_data_url(qimage, THUMBNAIL_DIMENSION, quality=75)

        ext = ".png" if mime_type == "image/png" else ".jpg"
        if not custom_name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            custom_name = f"{custom_name}{ext}"

        attachment = ProcessedAttachment(
            name=custom_name,
            filepath="<clipboard>",
            extension=ext,
            category="image",
            language="image",
            size_bytes=byte_len,
            size_label=format_file_size(byte_len),
            mime_type=mime_type,
            data_url=data_url,
            thumbnail_data_url=thumb_url,
        )
        return attachment, ""
    except Exception as e:
        return None, f"خطا در پردازش تصویر کلیپ‌بورد: {str(e)}"


def process_file_attachment(
    filepath: str,
    current_attachments_count: int = 0,
) -> Tuple[Optional[ProcessedAttachment], str]:
    """
    نقطه ورود اصلی برای پردازش یک فایل از مسیر دیسک (انتخاب‌شده از دیالوگ یا Drag & Drop).
    بر اساس پسوند فایل، یکی از سه استراتژی (کد/متن، تصویر، یا سند PDF) را اجرا می‌کند.
    خروجی: (ProcessedAttachment یا None, پیام خطا در صورت وجود)
    """
    is_valid, err_msg = validate_file_before_processing(filepath, current_attachments_count)
    if not is_valid:
        return None, err_msg

    filename = os.path.basename(filepath)
    file_size = os.path.getsize(filepath)
    _, ext = os.path.splitext(filename.lower())
    if not ext and filename.lower() in ("dockerfile", "makefile"):
        ext = f".{filename.lower()}"

    # ۱. استراتژی اول: تصاویر و اسکرین‌شات‌ها (.png, .jpg, .jpeg, .webp)
    if ext in IMAGE_EXTENSIONS:
        try:
            qimg = QImage(filepath)
            if qimg.isNull():
                return None, f"فایل تصویر «{filename}» آسیب دیده یا قابل بارگذاری نیست."

            data_url, mime_type, _ = _qimage_to_data_url(qimg, MAX_IMAGE_DIMENSION, quality=85)
            thumb_url, _, _ = _qimage_to_data_url(qimg, THUMBNAIL_DIMENSION, quality=75)

            return ProcessedAttachment(
                name=filename,
                filepath=filepath,
                extension=ext,
                category="image",
                language="image",
                size_bytes=file_size,
                size_label=format_file_size(file_size),
                mime_type=mime_type,
                data_url=data_url,
                thumbnail_data_url=thumb_url,
            ), ""
        except Exception as e:
            return None, f"خطا در پردازش تصویر «{filename}»: {str(e)}"

    # ۲. استراتژی دوم: اسناد PDF (.pdf)
    if ext in PDF_EXTENSIONS:
        try:
            pdf_text, page_count, is_trunc = extract_pdf_text_safely(filepath)
            return ProcessedAttachment(
                name=filename,
                filepath=filepath,
                extension=".pdf",
                category="pdf",
                language="pdf",
                size_bytes=file_size,
                size_label=format_file_size(file_size),
                mime_type="application/pdf",
                extracted_text=pdf_text,
                page_count=page_count,
                truncated=is_trunc,
            ), ""
        except Exception as e:
            return None, f"خطا در خواندن سند PDF «{filename}»:\n{str(e)}"

    # ۳. استراتژی سوم: فایل‌های کد و متنی (.py, .js, .cpp, .html, .json, .md, .sql, .csv و ...)
    try:
        text_content, is_trunc = read_text_file_safely(filepath)
        lang = CODE_AND_TEXT_EXTENSIONS.get(ext, "text")
        category = "text" if lang in ("text", "markdown", "log", "csv", "tsv") else "code"

        return ProcessedAttachment(
            name=filename,
            filepath=filepath,
            extension=ext or ".txt",
            category=category,
            language=lang,
            size_bytes=file_size,
            size_label=format_file_size(file_size),
            mime_type="text/plain",
            extracted_text=text_content,
            truncated=is_trunc,
        ), ""
    except Exception as e:
        return None, f"خطا در خواندن فایل متنی «{filename}»:\n{str(e)}"


# ===================================================================
# ۵. توابع ساخت Payload چندوجهی (Multimodal) و فرمت‌دهی تگ‌های پیوست
# ===================================================================

def build_prompt_with_text_attachments(
    user_text: str,
    attachments: List[ProcessedAttachment],
) -> str:
    """
    تزریق فایل‌های کد، متنی و متون استخراج‌شده از PDF در قالب تگ‌های ساختاریافته
    <attached_file name="..." lang="..."> به متن پیام کاربر.
    این خروجی برای ارسال به مدل هوش مصنوعی استفاده می‌شود.
    """
    if not attachments:
        return user_text.strip()

    attached_blocks: List[str] = []
    for att in attachments:
        if att.category in ("code", "text") and att.extracted_text:
            safe_name = html.escape(att.name, quote=True)
            safe_lang = html.escape(att.language or "text", quote=True)
            attached_blocks.append(
                f'<attached_file name="{safe_name}" lang="{safe_lang}">\n'
                f"{att.extracted_text}\n"
                f"</attached_file>"
            )
        elif att.category == "pdf" and att.extracted_text:
            safe_name = html.escape(att.name, quote=True)
            pages_attr = f' pages="{att.page_count}"' if att.page_count > 0 else ""
            attached_blocks.append(
                f'<attached_file name="{safe_name}" lang="pdf"{pages_attr}>\n'
                f"{att.extracted_text}\n"
                f"</attached_file>"
            )

    if not attached_blocks:
        return user_text.strip()

    files_section = "\n\n".join(attached_blocks)
    clean_user = user_text.strip()
    if clean_user:
        return f"{clean_user}\n\n{files_section}"
    return f"لطفاً فایل(های) پیوست‌شده زیر را بررسی کن:\n\n{files_section}"


def build_multimodal_message_content(
    combined_text: str,
    image_data_urls: List[str],
) -> Any:
    """
    ساخت محتوای استاندارد پیام (content) مطابق با اسکیمای OpenAI-Compatible Multimodal API.
    - اگر تصویری وجود نداشته باشد، یک رشته متنی ساده (str) برمی‌گرداند تا با ۱۰۰٪ مدل‌ها سازگار باشد.
    - اگر تصویر وجود داشته باشد، یک آرایه از آبجکت‌های `text` و `image_url` برمی‌گرداند.
    """
    valid_urls = [u for u in (image_data_urls or []) if isinstance(u, str) and u.startswith("data:image/")]
    if not valid_urls:
        return combined_text

    content_array: List[Dict[str, Any]] = []
    if combined_text and combined_text.strip():
        content_array.append({
            "type": "text",
            "text": combined_text.strip(),
        })
    else:
        content_array.append({
            "type": "text",
            "text": "لطفاً تصویر(های) پیوست‌شده را تحلیل و بررسی کن.",
        })

    for url in valid_urls:
        content_array.append({
            "type": "image_url",
            "image_url": {
                "url": url,
            },
        })

    return content_array


def strip_attached_file_tags_for_display(text: str) -> str:
    """
    حذف بلوک‌های <attached_file ...>...</attached_file> از متن نمایشی حباب پیام کاربر در WebEngine
    تا محتوای طولانی فایل‌های کد یا PDF داخل حباب پیام تکرار نشود و فقط کارت‌های شیشه‌ای فایل‌ها
    در بالای حباب نمایش یابند.
    """
    if not text or "<attached_file" not in text.lower():
        return text

    return _ATTACHED_FILE_DISPLAY_RE.sub("\n", text).strip()