"""
لایه هسته و منطق برنامه (Core Layer) - آداپتور سرویس‌های سازگار با OpenAI و Groq
(مسیر: core/api/providers/openai_compat.py)

مسئولیت‌ها:
۱. ایمپورت ایمن SDKهای `openai` و `groq` بدون کرش در صورت نبود یکی از آن‌ها.
۲. مقداردهی و بازنشانی مرکزی کلاینت‌های `_main_client`، `_cheap_client` و `_groq_client` (`init_clients`).
۳. همگام‌سازی خودکار رفرنس‌های `_main_client`، `_cheap_client` و `_groq_client` با `core.api_client`
   جهت حفظ سازگاری ۱۰۰ درصدی با تست‌ها یا کدهایی که مستقیم به این ویژگی‌ها دسترسی دارند.
۴. پیاده‌سازی `OpenAICompatProvider` با پشتیبانی از `with_options(timeout=...)`، بررسی `cancel_check`
   و بستن قطعی شیء پاسخ استریم در بلوک `finally`.
"""

from __future__ import annotations

import sys
import threading
from typing import Any, Callable, Dict, Iterator, Optional

from core.api.errors import ApiAuthError
from core.api.models_registry import resolve_api_credentials
from core.api.providers.base import BaseProvider


try:
    from openai import OpenAI
    _has_openai = True
except ImportError:
    OpenAI = None  # type: ignore[assignment, misc]
    _has_openai = False

try:
    from groq import Groq
    _has_groq = True
except ImportError:
    Groq = None  # type: ignore[assignment, misc]
    _has_groq = False


_CLIENT_LOCK = threading.RLock()
_clients_initialized: bool = False
_main_client: Optional[Any] = None
_cheap_client: Optional[Any] = None
_groq_client: Optional[Any] = None


def _sync_facade_client_globals() -> None:
    """همگام‌سازی متغیرهای کلاینت در ماژول Facade (`core.api_client`) در صورت بارگذاری در sys.modules."""
    facade_mod = sys.modules.get("core.api_client")
    if facade_mod is not None:
        try:
            setattr(facade_mod, "_main_client", _main_client)
            setattr(facade_mod, "_cheap_client", _cheap_client)
            setattr(facade_mod, "_groq_client", _groq_client)
        except Exception:
            pass


def init_clients() -> None:
    """
    راه‌اندازی یا بروزرسانی کلاینت‌های اتصال به هوش مصنوعی.
    ابتدا کلیدهای ذخیره شده توسط کاربر در دیتابیس بررسی شده و در صورت عدم وجود،
    از مقادیر پیش‌فرض `core/config.py` استفاده می‌شود.
    """
    global _main_client, _cheap_client, _groq_client, _clients_initialized

    with _CLIENT_LOCK:
        _main_client = None
        _cheap_client = None
        _groq_client = None

        creds = resolve_api_credentials()
        final_main_key = creds["main_api_key"]
        final_groq_key = creds["groq_api_key"]
        cheap_key = creds["cheap_api_key"]

        if _has_openai and OpenAI is not None:
            try:
                if final_main_key:
                    _main_client = OpenAI(
                        api_key=final_main_key,
                        base_url=creds["main_base_url"],
                        timeout=35.0,   # زمان کافی برای ارسال Payloadهای حاوی فایل یا تصویر Base64
                        max_retries=0,  # مدیریت یکپارچه Retry/Backoff همراه با cancel_check در core/api/client.py
                    )

                if cheap_key:
                    _cheap_client = OpenAI(
                        api_key=cheap_key,
                        base_url=creds["cheap_base_url"],
                        timeout=8.0,    # زمان انتظار کوتاه برای انتقال سریع به Groq در زمان قطعی
                        max_retries=0,  # بدون تکرار اضافی تا بلافاصله به سراغ Fallback برود
                    )
            except Exception as e:
                print(f"OpenAI Init Error: {e}")

        if _has_groq and Groq is not None:
            try:
                if final_groq_key:
                    _groq_client = Groq(
                        api_key=final_groq_key,
                        timeout=15.0,
                        max_retries=0,  # جلوگیری از فریز شدن چند دقیقه‌ای در صورت فیلتر بودن Groq
                    )
            except Exception as e:
                print(f"Groq Init Error: {e}")

        _clients_initialized = True
        _sync_facade_client_globals()


def _ensure_initialized() -> None:
    if not _clients_initialized:
        init_clients()


def get_main_client() -> Optional[Any]:
    """واکشی کلاینت سرور اصلی (با مقداردهی تنبل در صورت عدم فراخوانی قبلی `init_clients`)."""
    _ensure_initialized()
    return _main_client


def get_cheap_client() -> Optional[Any]:
    """واکشی کلاینت سریع و اقتصادی."""
    _ensure_initialized()
    return _cheap_client


def get_groq_client() -> Optional[Any]:
    """واکشی کلاینت Groq."""
    _ensure_initialized()
    return _groq_client


class OpenAICompatProvider(BaseProvider):
    """آداپتور استاندارد برای کلاینت‌های سازگار با رابط `chat.completions.create` (GapGPT Main/Cheap و Groq)."""

    def __init__(self, provider_name: str, client_getter: Callable[[], Optional[Any]]) -> None:
        self.provider_name = provider_name
        self._client_getter = client_getter

    def is_available(self) -> bool:
        return self._client_getter() is not None

    def get_raw_client(self) -> Optional[Any]:
        return self._client_getter()

    def _resolve_active_client(self, timeout_override: Optional[float] = None) -> Any:
        client = self._client_getter()
        if client is None:
            raise ApiAuthError(f"کلاینت '{self.provider_name}' تنظیم یا فعال نشده است.")
        if timeout_override is not None and hasattr(client, "with_options"):
            return client.with_options(timeout=float(timeout_override))
        return client

    def create_completion(
        self,
        request_kwargs: Dict[str, Any],
        *,
        timeout_override: Optional[float] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Any:
        if cancel_check is not None and cancel_check():
            return None
        active_client = self._resolve_active_client(timeout_override=timeout_override)
        return active_client.chat.completions.create(**request_kwargs)

    def stream_completion(
        self,
        request_kwargs: Dict[str, Any],
        *,
        timeout_override: Optional[float] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Iterator[Any]:
        if cancel_check is not None and cancel_check():
            return
        active_client = self._resolve_active_client(timeout_override=timeout_override)
        stream_kwargs = dict(request_kwargs)
        stream_kwargs["stream"] = True

        stream_resp = active_client.chat.completions.create(**stream_kwargs)
        try:
            for chunk in stream_resp:
                if cancel_check is not None and cancel_check():
                    break
                yield chunk
        finally:
            close_fn = getattr(stream_resp, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass


MAIN_PROVIDER = OpenAICompatProvider("main", get_main_client)
CHEAP_PROVIDER = OpenAICompatProvider("cheap", get_cheap_client)
GROQ_PROVIDER = OpenAICompatProvider("groq", get_groq_client)


__all__ = [
    "_has_openai",
    "_has_groq",
    "_main_client",
    "_cheap_client",
    "_groq_client",
    "init_clients",
    "get_main_client",
    "get_cheap_client",
    "get_groq_client",
    "OpenAICompatProvider",
    "MAIN_PROVIDER",
    "CHEAP_PROVIDER",
    "GROQ_PROVIDER",
]