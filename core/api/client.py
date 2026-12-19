"""
لایه هسته و منطق برنامه (Core Layer) - هماهنگ‌کننده اصلی خط لوله گفتگوی هوش مصنوعی
(مسیر: core/api/client.py)

مسئولیت‌ها:
۱. نگهداری رفرنس فعال `PluginManager` (`set_active_plugin_manager` / `get_active_plugin_manager`).
۲. اجرای یکپارچه خط لوله گفتگو:
   `models_registry → payload_builder → provider → tool_executor → after_response_hooks`
   از طریق تابع اصلی `get_chat_response` و کلاس `ApiClient`.
۳. حفظ کامل سازگاری با تمام پارامترهای فعلی (`regen_mode`، `include_skill_profile`،
   `include_memory`، `plugin_manager` و پشتیبانی از ورودی‌های چندوجهی).
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Tuple

from core.api.errors import format_chat_error_message
from core.api.models_registry import get_groq_model_name, model_supports_vision
from core.api.payload_builder import (
    _apply_plugin_after_response,
    build_chat_request_payload,
)
from core.api.providers import (
    get_groq_client,
    get_main_client,
    init_clients,
)
from core.api.tool_executor import (
    _collect_plugin_ai_tools,
    _execute_completion_with_plugin_tools,
)


# رفرنس فعال PluginManager ثبت‌شده توسط MainWindow برای اعمال خودکار هوک‌ها و ابزارها در چت
_active_plugin_manager: Optional[Any] = None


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
    """
    ارسال مکالمه به مدل انتخاب‌شده با مسیریابی هوشمند (سرور اصلی vs Groq)،
    تزریق شرطی و مستقل `<user_skill_profile>` (`include_skill_profile`) و
    حافظه بلندمدت میان‌چتی `<user_memory>` با اولویت قطعی پارامتر `include_memory`،
    اعمال ایمن هوک‌های گفتگو (`modify_system_prompt`، `on_before_send`، `on_after_response`)
    و تجمیع/اجرای ابزارهای `ai_tool` افزونه‌های فعال از طریق `plugin_manager`،
    پشتیبانی از پیام‌های چندوجهی (تصویر و فایل) و حالت بازتولید ۵ حالته (`regen_mode`).
    """
    try:
        if cancel_check is not None and cancel_check():
            return False, "درخواست توسط کاربر لغو شد."

        active_pm = _resolve_plugin_manager(plugin_manager)

        # ۱ تا ۴. ساخت Payload کامل (تزریق شرطی پروفایل آزمون و حافظه، هوک‌ها، حالت بازتولید و پاک‌سازی)
        request_kwargs, has_images = build_chat_request_payload(
            messages,
            model_id,
            regen_mode=regen_mode,
            include_skill_profile=(include_skill_profile is True),
            include_memory=(include_memory is True),
            plugin_manager=active_pm,
            max_tokens=4096,
        )

        # ۵. تجمیع ابزارهای ai_tool افزونه‌های فعال (در صورت وجود)
        plugin_tools = _collect_plugin_ai_tools(active_pm)

        groq_target_model = get_groq_model_name()

        # مسیریابی به کلاینت Groq برای مدل GPT OSS 120
        if model_id == groq_target_model:
            groq_client = get_groq_client()
            if not groq_client:
                return False, "کلاینت Groq فعال نیست. لطفاً کلید API مربوط به Groq را در تنظیمات وارد کنید."
            if has_images and not model_supports_vision(model_id):
                return False, (
                    "مدل انتخاب‌شده (GPT OSS 120 روی Groq) از تحلیل مستقیم تصویر پشتیبانی نمی‌کند.\n"
                    "لطفاً برای ارسال تصویر یا اسکرین‌شات، یکی از مدل‌های چندوجهی مانند GPT، Gemini یا Claude را انتخاب کنید."
                )
            content = _execute_completion_with_plugin_tools(
                groq_client,
                request_kwargs,
                active_pm,
                plugin_tools,
                cancel_check=cancel_check,
            )
            content = _apply_plugin_after_response(content, active_pm)
            return True, content

        # مسیریابی به سرور اصلی (GapGPT / OpenAI-Compatible)
        main_client = get_main_client()
        if not main_client:
            return False, "کلید API سرور اصلی تنظیم نشده است. لطفاً از بخش تنظیمات کلید دسترسی خود را وارد کنید."

        content = _execute_completion_with_plugin_tools(
            main_client,
            request_kwargs,
            active_pm,
            plugin_tools,
            cancel_check=cancel_check,
        )
        content = _apply_plugin_after_response(content, active_pm)
        return True, content

    except Exception as e:
        return False, format_chat_error_message(e)


class ApiClient:
    """رابط شیءگرا و تمیز روی خط لوله گفتگوی لایه API برای استفاده توسعه‌پذیر."""

    def reload(self) -> None:
        init_clients()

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
        return get_chat_response(
            messages=messages,
            model_id=model_id,
            regen_mode=regen_mode,
            include_skill_profile=include_skill_profile,
            include_memory=include_memory,
            plugin_manager=plugin_manager,
            cancel_check=cancel_check,
        )


__all__ = [
    "_active_plugin_manager",
    "set_active_plugin_manager",
    "get_active_plugin_manager",
    "_resolve_plugin_manager",
    "get_chat_response",
    "ApiClient",
]