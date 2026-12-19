"""
لایه هسته و منطق برنامه (Core Layer) - هماهنگ‌کننده اصلی خط لوله گفتگوی هوش مصنوعی
(مسیر: core/api/client.py)

مسئولیت‌ها:
۱. نگهداری رفرنس فعال `PluginManager` (`set_active_plugin_manager` / `get_active_plugin_manager`).
۲. یکپارچه‌سازی واقعی کلاس `ApiClient` با لایه `providers` (`get_provider_for_model` /
   `OpenAICompatProvider`) و مکانیزم Retry/Backoff (`is_retryable_error` / `compute_backoff_delay`)
   همراه با لغو همکاری‌جویانه (`_sleep_with_cancel`).
۳. تفویض تمیز توابع سطح ماژول (`get_chat_response` و `init_clients`) به نمونه پیش‌فرض
   `_default_api_client` بدون ایجاد دوپارگی یا تغییر در قرارداد عمومی.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional, Tuple

from core.api.errors import (
    compute_backoff_delay,
    format_chat_error_message,
    is_retryable_error,
)
from core.api.models_registry import model_supports_vision
from core.api.payload_builder import (
    _apply_plugin_after_response,
    build_chat_request_payload,
)
from core.api.providers import (
    BaseProvider,
    get_provider_for_model,
    init_clients as _providers_init_clients,
)
from core.api.tool_executor import (
    _collect_plugin_ai_tools,
    _execute_completion_with_plugin_tools,
)


# سقف تلاش مجدد کنترل‌شده برای خطاهای گذرای شبکه/سرور (جمعاً حداکثر ۳ تلاش)
MAX_TRANSIENT_RETRIES: int = 2

# رفرنس فعال PluginManager ثبت‌شده توسط MainWindow برای اعمال خودکار هوک‌ها و ابزارها در چت
_active_plugin_manager: Optional[Any] = None


class _RequestCancelledError(Exception):
    """استثنای داخلی برای خروج آنی و تمیز در صورت لغو درخواست توسط کاربر."""


def set_active_plugin_manager(plugin_manager: Optional[Any]) -> None:
    """ثبت یا حذف نمونه فعال `PluginManager` جهت استفاده پیش‌فرض در درخواست‌های گفتگو."""
    global _active_plugin_manager
    _active_plugin_manager = plugin_manager


def get_active_plugin_manager() -> Optional[Any]:
    """واکشی نمونه فعال `PluginManager` ثبت‌شده در لایه API."""
    return _active_plugin_manager


def _resolve_plugin_manager(plugin_manager: Optional[Any]) -> Optional[Any]:
    """تعیین نمونه معتبر `PluginManager` (اولویت با آرگومان صریح؛ در صورت None استفاده از نمونه فعال ثبت‌شده)."""
    if plugin_manager is False:
        return None
    if plugin_manager is not None:
        return plugin_manager
    return _active_plugin_manager


def _sleep_with_cancel(
    delay_sec: float,
    cancel_check: Optional[Callable[[], bool]] = None,
    poll_interval: float = 0.1,
) -> bool:
    """
    انتظار کنترل‌شده بین تلاش‌های مجدد با بررسی مداوم `cancel_check` در بازه‌های ۰.۱ ثانیه‌ای.
    در صورت فعال شدن لغو، بلافاصله `False` برمی‌گرداند تا دکمه «توقف» یا بستن برنامه معطل نماند.
    """
    if cancel_check is not None and cancel_check():
        return False

    remaining = max(0.0, float(delay_sec))
    if remaining <= 0.0:
        return True

    deadline = time.monotonic() + remaining
    step = max(0.01, float(poll_interval))
    while True:
        if cancel_check is not None and cancel_check():
            return False
        left = deadline - time.monotonic()
        if left <= 0.0:
            return True
        time.sleep(min(step, left))


def _execute_with_retry(
    request_fn: Callable[[], Any],
    *,
    cancel_check: Optional[Callable[[], bool]] = None,
    max_retries: int = MAX_TRANSIENT_RETRIES,
) -> Any:
    """
    اجرای ایمن یک فراخوانی شبکه با سیاست Retry و Backoff نمایی برای خطاهای گذرا:
    - پیش از هر تلاش و در حین Backoff وضعیت `cancel_check` بررسی می‌شود.
    - خطاهای غیرقابل‌تکرار (مانند ۴۰۱، ۴۰۰ یا خطای ابزار پشتیبانی‌نشده) بلافاصله بدون تکرار بالا می‌روند.
    """
    safe_retries = max(0, int(max_retries))
    attempt = 0

    while True:
        if cancel_check is not None and cancel_check():
            raise _RequestCancelledError("درخواست توسط کاربر لغو شد.")
        try:
            return request_fn()
        except _RequestCancelledError:
            raise
        except Exception as exc:
            if cancel_check is not None and cancel_check():
                raise _RequestCancelledError("درخواست توسط کاربر لغو شد.") from exc
            retryable = isinstance(exc, (TimeoutError, ConnectionError)) or is_retryable_error(exc)
            if attempt >= safe_retries or not retryable:
                raise
            delay = compute_backoff_delay(attempt)
            if not _sleep_with_cancel(delay, cancel_check=cancel_check):
                raise _RequestCancelledError("درخواست توسط کاربر لغو شد.") from exc
            attempt += 1


class _RetryingCompletionsNamespace:
    """واسط سازگار با `client.chat.completions.create` برای عبور تمام درخواست‌ها از Provider و Retry."""

    def __init__(
        self,
        provider: BaseProvider,
        *,
        cancel_check: Optional[Callable[[], bool]] = None,
        max_retries: int = MAX_TRANSIENT_RETRIES,
    ) -> None:
        self._provider = provider
        self._cancel_check = cancel_check
        self._max_retries = max_retries

    def create(self, **request_kwargs: Any) -> Any:
        def _invoke() -> Any:
            resp = self._provider.create_completion(
                request_kwargs,
                cancel_check=self._cancel_check,
            )
            if resp is None and self._cancel_check is not None and self._cancel_check():
                raise _RequestCancelledError("درخواست توسط کاربر لغو شد.")
            return resp

        return _execute_with_retry(
            _invoke,
            cancel_check=self._cancel_check,
            max_retries=self._max_retries,
        )


class _RetryingChatNamespace:
    """بخش میانی `client.chat` جهت سازگاری با `_execute_completion_with_plugin_tools`."""

    def __init__(
        self,
        provider: BaseProvider,
        *,
        cancel_check: Optional[Callable[[], bool]] = None,
        max_retries: int = MAX_TRANSIENT_RETRIES,
    ) -> None:
        self.completions = _RetryingCompletionsNamespace(
            provider,
            cancel_check=cancel_check,
            max_retries=max_retries,
        )


class _RetryingProviderClientAdapter:
    """آداپتور سبک روی `BaseProvider` برای تزریق Retry/Backoff و Cancellation در حلقه تکمیل و ابزارها."""

    def __init__(
        self,
        provider: BaseProvider,
        *,
        cancel_check: Optional[Callable[[], bool]] = None,
        max_retries: int = MAX_TRANSIENT_RETRIES,
    ) -> None:
        self.chat = _RetryingChatNamespace(
            provider,
            cancel_check=cancel_check,
            max_retries=max_retries,
        )


class ApiClient:
    """موتور هماهنگ‌کننده اصلی خط لوله گفتگوی هوش مصنوعی (Payload → Provider → Retry → Tools → Hooks)."""

    def __init__(self, max_retries: int = MAX_TRANSIENT_RETRIES) -> None:
        self.max_retries: int = max(0, int(max_retries))

    def init_clients(self) -> None:
        """مقداردهی یا بازنشانی تمام کلاینت‌های ارائه‌دهنده (Main، Cheap و Groq)."""
        _providers_init_clients()

    def reload(self) -> None:
        """نام معادل خوانا برای بازنشانی کلاینت‌ها پس از تغییر کلید API."""
        self.init_clients()

    def get_chat_response(
        self,
        messages: list,
        model_id: str,
        regen_mode: str = "normal",
        include_skill_profile: bool = True,
        include_memory: bool = True,
        plugin_manager: Optional[Any] = None,
        *,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[bool, str]:
        """
        ارسال مکالمه به مدل انتخاب‌شده از طریق آداپتور Provider متناظر (`main` یا `groq`)
        همراه با تزریق شرطی `<user_skill_profile>` و `<user_memory>`، هوک‌ها و ابزارهای افزونه‌ها،
        پشتیبانی از بازتولید ۵ حالته و Retry/Backoff ایمن در برابر لغو درخواست.
        """
        try:
            if cancel_check is not None and cancel_check():
                return False, "درخواست توسط کاربر لغو شد."

            active_pm = _resolve_plugin_manager(plugin_manager)

            # ۱. ساخت Payload کامل (تزریق شرطی پروفایل آزمون و حافظه، هوک‌ها، حالت بازتولید و پاک‌سازی)
            request_kwargs, has_images = build_chat_request_payload(
                messages,
                model_id,
                regen_mode=regen_mode,
                include_skill_profile=(include_skill_profile is True),
                include_memory=(include_memory is True),
                plugin_manager=active_pm,
                max_tokens=4096,
            )

            # ۲. تجمیع ابزارهای ai_tool افزونه‌های فعال
            plugin_tools = _collect_plugin_ai_tools(active_pm)

            # ۳. انتخاب آداپتور ارائه‌دهنده متناسب با model_id (main یا groq)
            provider = get_provider_for_model(model_id)
            if provider.provider_name == "groq":
                if not provider.is_available():
                    return False, "کلاینت Groq فعال نیست. لطفاً کلید API مربوط به Groq را در تنظیمات وارد کنید."
                if has_images and not model_supports_vision(model_id):
                    return False, (
                        "مدل انتخاب‌شده (GPT OSS 120 روی Groq) از تحلیل مستقیم تصویر پشتیبانی نمی‌کند.\n"
                        "لطفاً برای ارسال تصویر یا اسکرین‌شات، یکی از مدل‌های چندوجهی مانند GPT، Gemini یا Claude را انتخاب کنید."
                    )
            else:
                if not provider.is_available():
                    return False, "کلید API سرور اصلی تنظیم نشده است. لطفاً از بخش تنظیمات کلید دسترسی خود را وارد کنید."

            # ۴. اجرای تکمیل گفتگو و حلقه ابزارها از طریق آداپتور Provider + Retry/Backoff
            retrying_client = _RetryingProviderClientAdapter(
                provider,
                cancel_check=cancel_check,
                max_retries=self.max_retries,
            )
            content = _execute_completion_with_plugin_tools(
                retrying_client,
                request_kwargs,
                active_pm,
                plugin_tools,
                cancel_check=cancel_check,
            )
            if cancel_check is not None and cancel_check():
                return False, "درخواست توسط کاربر لغو شد."

            # ۵. اعمال هوک پس از پاسخ افزونه‌های فعال
            content = _apply_plugin_after_response(content, active_pm)
            return True, content

        except _RequestCancelledError:
            return False, "درخواست توسط کاربر لغو شد."
        except Exception as e:
            return False, format_chat_error_message(e)

    def chat(
        self,
        messages: list,
        model_id: str,
        *,
        regen_mode: str = "normal",
        include_skill_profile: bool = True,
        include_memory: bool = True,
        plugin_manager: Optional[Any] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[bool, str]:
        return self.get_chat_response(
            messages=messages,
            model_id=model_id,
            regen_mode=regen_mode,
            include_skill_profile=include_skill_profile,
            include_memory=include_memory,
            plugin_manager=plugin_manager,
            cancel_check=cancel_check,
        )


# نمونه سراسری واحد جهت تفویض تمیز توابع سطح ماژول (حذف کامل دوپارگی)
_default_api_client = ApiClient()


def init_clients() -> None:
    """مقداردهی یا بازنشانی کلاینت‌های شبکه از طریق نمونه سراسری `_default_api_client`."""
    _default_api_client.init_clients()


def get_chat_response(
    messages: list,
    model_id: str,
    regen_mode: str = "normal",
    include_skill_profile: bool = True,
    include_memory: bool = True,
    plugin_manager: Optional[Any] = None,
    *,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> Tuple[bool, str]:
    """واسط سطح ماژول سازگار با عقب؛ تفویض مستقیم به `_default_api_client.get_chat_response`."""
    return _default_api_client.get_chat_response(
        messages=messages,
        model_id=model_id,
        regen_mode=regen_mode,
        include_skill_profile=include_skill_profile,
        include_memory=include_memory,
        plugin_manager=plugin_manager,
        cancel_check=cancel_check,
    )


__all__ = [
    "MAX_TRANSIENT_RETRIES",
    "_active_plugin_manager",
    "_default_api_client",
    "set_active_plugin_manager",
    "get_active_plugin_manager",
    "_resolve_plugin_manager",
    "_sleep_with_cancel",
    "_execute_with_retry",
    "init_clients",
    "get_chat_response",
    "ApiClient",
]