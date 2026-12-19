"""
لایه هسته و منطق برنامه (Core Layer) - مدیریت خطاها، ماسک امنیتی کلید API و سیاست Retry
(مسیر: core/api/errors.py)

مسئولیت‌ها:
۱. تعریف سلسله‌مراتب استثناهای استاندارد لایه API (`ApiClientError` و زیرکلاس‌ها).
۲. حذف و ماسک کردن هرگونه کلید API یا توکن `Authorization` پیش از نمایش یا ثبت خطاها.
۳. ترجمه کدهای وضعیت HTTP و خطاهای شبکه/تصویر به پیام‌های شفاف و فارسی.
۴. تشخیص خطاهای قابل تلاش مجدد (`is_retryable_error`) و محاسبه زمان انتظار نمایی (`compute_backoff_delay`).
"""

from __future__ import annotations

import re
from typing import Any, Optional


# الگوهای تشخیص کلیدهای API و توکن‌های احراز هویت جهت جلوگیری قطعی از نشت در پیام‌های خطا
_SENSITIVE_TOKEN_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._\-]+|sk-[A-Za-z0-9_\-]{8,}|gsk_[A-Za-z0-9_\-]{8,})",
    re.IGNORECASE,
)

# نگاشت استاندارد کدهای خطای HTTP به پیام‌های خوانای فارسی
_HTTP_STATUS_MESSAGES_FA = {
    400: "درخواست ارسالی نامعتبر بود (400). لطفاً ساختار ورودی یا مدل انتخاب‌شده را بررسی کنید.",
    401: "احراز هویت ناموفق بود (401). لطفاً کلید API خود را در بخش تنظیمات بررسی کنید.",
    402: "اعتبار حساب API کافی نیست (402). لطفاً موجودی کلید دسترسی خود را بررسی نمایید.",
    403: "دسترسی به این مدل یا سرویس مجاز نیست (403).",
    404: "مدل یا آدرس سرویس درخواستی یافت نشد (404).",
    429: "تعداد درخواست‌ها بیش از حد مجاز بوده است (429). لطفاً چند لحظه بعد دوباره تلاش کنید.",
    500: "خطای داخلی در سرور هوش مصنوعی رخ داده است (500).",
    502: "درگاه ارتباطی سرور هوش مصنوعی پاسخ نداد (502).",
    503: "سرویس هوش مصنوعی موقتاً در دسترس نیست (503).",
    504: "زمان انتظار برای پاسخ سرور هوش مصنوعی به پایان رسید (504).",
}

_RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})


class ApiClientError(Exception):
    """کلاس پایه خطاهای لایه ارتباط با سرویس‌دهندگان هوش مصنوعی."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(mask_sensitive_text(message))
        self.status_code = status_code


class ApiAuthError(ApiClientError):
    """خطای نبود یا نامعتبر بودن کلید API."""


class ApiRateLimitError(ApiClientError):
    """خطای محدودیت نرخ درخواست (HTTP 429)."""


class ApiVisionUnsupportedError(ApiClientError):
    """خطای عدم پشتیبانی مدل انتخاب‌شده از ورودی تصویر."""


class ApiNetworkError(ApiClientError):
    """خطای اتصال شبکه، تایم‌اوت یا SSL."""


def mask_sensitive_text(text: Any) -> str:
    """حذف و مخفی‌سازی قطعی کلیدهای API و هدر Authorization از هر پیام خطا یا لاگ."""
    raw = str(text or "")
    if not raw:
        return ""
    return _SENSITIVE_TOKEN_RE.sub("[API_KEY_REDACTED]", raw)


def extract_status_code(error: Exception) -> Optional[int]:
    """استخراج ایمن کد وضعیت HTTP از اشیای استثنای OpenAI، Groq یا requests."""
    for attr in ("status_code", "http_status"):
        val = getattr(error, attr, None)
        if isinstance(val, int):
            return val
    resp = getattr(error, "response", None)
    if resp is not None:
        code = getattr(resp, "status_code", None)
        if isinstance(code, int):
            return code
    return None


def is_vision_unsupported_error(error: Any) -> bool:
    """تشخیص اینکه آیا خطای دریافتی ناشی از عدم پشتیبانی مدل از تحلیل تصویر است."""
    lower_err = str(error or "").lower()
    return any(
        tok in lower_err
        for tok in ("image_url", "vision", "multimodal", "does not support image")
    )


def is_tool_unsupported_error(error: Any) -> bool:
    """تشخیص اینکه آیا مدل فعلی از Function Calling / پارامتر tools پشتیبانی نمی‌کند."""
    lower_err = str(error or "").lower()
    return any(
        tok in lower_err
        for tok in ("tool", "function", "tool_choice", "not supported", "unsupported")
    )


def is_retryable_error(error: Exception) -> bool:
    """تشخیص خطاهای گذرای شبکه یا سرور که امکان تلاش مجدد امن دارند."""
    code = extract_status_code(error)
    if code is not None:
        return code in _RETRYABLE_STATUS_CODES

    lower_err = str(error).lower()
    return any(
        tok in lower_err
        for tok in (
            "timeout",
            "timed out",
            "connection reset",
            "temporarily unavailable",
            "rate limit",
            "server error",
            "bad gateway",
            "service unavailable",
        )
    )


def compute_backoff_delay(attempt: int, base_delay: float = 0.75, max_delay: float = 6.0) -> float:
    """محاسبه زمان انتظار نمایی (Exponential Backoff) میان تلاش‌های مجدد."""
    safe_attempt = max(0, int(attempt))
    delay = float(base_delay) * (2 ** safe_attempt)
    return min(float(max_delay), delay)


def format_chat_error_message(error: Exception) -> str:
    """تبدیل استثنای دریافتی در گفتگوی اصلی به پیام خطای شفاف فارسی (بدون افشای کلید API)."""
    safe_err = mask_sensitive_text(str(error)).strip()
    if is_vision_unsupported_error(safe_err):
        return (
            "مدل هوش مصنوعی انتخاب‌شده از ورودی تصویر پشتیبانی نمی‌کند.\n"
            "لطفاً مدل را به یکی از گزینه‌های پشتیبان تصویر (مانند GPT، Gemini یا Claude) تغییر دهید و دوباره تلاش کنید."
        )

    code = extract_status_code(error)
    if code in _HTTP_STATUS_MESSAGES_FA:
        fa_msg = _HTTP_STATUS_MESSAGES_FA[code]
        if not safe_err:
            return fa_msg
        detail = safe_err if len(safe_err) <= 280 else (safe_err[:277].rstrip() + "...")
        return f"{fa_msg}\n\nجزئیات فنی: {detail}"

    if not safe_err:
        return "خطای نامشخص در دریافت پاسخ از سرویس هوش مصنوعی رخ داد."

    return f"خطا در دریافت پاسخ از سرویس هوش مصنوعی:\n{safe_err}"


__all__ = [
    "ApiClientError",
    "ApiAuthError",
    "ApiRateLimitError",
    "ApiVisionUnsupportedError",
    "ApiNetworkError",
    "mask_sensitive_text",
    "extract_status_code",
    "is_vision_unsupported_error",
    "is_tool_unsupported_error",
    "is_retryable_error",
    "compute_backoff_delay",
    "format_chat_error_message",
]