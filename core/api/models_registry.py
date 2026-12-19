"""
لایه هسته و منطق برنامه (Core Layer) - کاتالوگ مدل‌ها، Endpointها و کلیدهای دسترسی
(مسیر: core/api/models_registry.py)

مسئولیت‌ها:
۱. ارائه منبع یکپارچه برای شناسه‌های مدل‌ها، نام ارائه‌دهندگان و قابلیت‌های پایه (Vision/Tools).
۲. خواندن کلیدهای API (اولویت با کلید ذخیره‌شده کاربر در SQLite، سپس مقدار `core/config.py` و محیط).
3. تشخیص ارائه‌دهنده متناظر هر `model_id` (`main` در برابر `groq`) و مدل‌های کمکی (ارزان، حافظه، محقق، روتر).
"""

from __future__ import annotations

import os
from typing import Any, Dict, Tuple

from core import config
from data import storage


# مدل‌هایی که روی ارائه‌دهنده Groq اجرا می‌شوند و از ورودی تصویر پشتیبانی نمی‌کنند
_NON_VISION_PROVIDERS = frozenset({"groq"})


def get_available_models() -> Dict[str, str]:
    """واکشی نگاشت نام نمایشی مدل‌ها به شناسه API از `core/config.py`."""
    models = getattr(config, "AVAILABLE_MODELS", None)
    if isinstance(models, dict) and models:
        return dict(models)
    return {
        "Deepseek": "deepseek-v4-flash",
        "GPT": "gpt-6-luna",
    }


def resolve_model_id(model_name_or_id: str, default_display: str = "GPT") -> str:
    """تبدیل نام نمایشی مدل (در صورت وجود در کاتالوگ) به شناسه واقعی API."""
    models = get_available_models()
    raw = str(model_name_or_id or "").strip()
    if not raw:
        return models.get(default_display, "gpt-6-luna")
    return models.get(raw, raw)


def get_groq_model_name() -> str:
    return str(getattr(config, "GROQ_MODEL_NAME", "openai/gpt-oss-120b"))


def get_cheap_model_name() -> str:
    return str(getattr(config, "CHEAP_MODEL_NAME", "gemma-3-27b-it"))


def get_memory_model_name() -> str:
    return str(getattr(config, "MEMORY_MODEL_NAME", "") or get_cheap_model_name())


def get_researcher_model_name() -> str:
    return str(getattr(config, "RESEARCHER_MODEL_NAME", "gpt-6-luna"))


def get_router_config() -> Tuple[str, str]:
    """برگرداندن `(router_url, router_model_name)` برای ساب‌ایجنت تصمیم‌گیرنده مستندات."""
    url = str(getattr(config, "ROUTER_API_URL", "https://api.gapgpt.app/v1/systemone"))
    model = str(getattr(config, "ROUTER_MODEL_NAME", "typesafe/jev-1.13"))
    return url, model


def get_fast_fallback_model_name() -> str:
    """تعیین مدل سریع پشتیبان برای ساب‌ایجنت حافظه روی سرور اصلی."""
    models = get_available_models()
    return str(
        models.get("Gemini")
        or models.get("Deepseek")
        or "gemini-3.1-flash-lite"
    )


def resolve_provider_key_for_model(model_id: str) -> str:
    """تشخیص کلید ارائه‌دهنده مناسب (`groq` یا `main`) بر اساس شناسه مدل."""
    if str(model_id or "").strip() == get_groq_model_name():
        return "groq"
    return "main"


def model_supports_vision(model_id: str) -> bool:
    """بررسی پشتیبانی مدل از ورودی تصویر (مدل Groq فعلی از تحلیل مستقیم تصویر پشتیبانی نمی‌کند)."""
    provider_key = resolve_provider_key_for_model(model_id)
    return provider_key not in _NON_VISION_PROVIDERS


def resolve_api_credentials() -> Dict[str, str]:
    """
    واکشی امن کلیدهای API و آدرس‌های Base URL:
    اولویت اول با کلید شخصی کاربر در `data/storage.py` و سپس مقادیر پیش‌فرض `core/config.py`.
    """
    user_main_key = storage.get_setting("user_main_api_key", "").strip()
    user_groq_key = storage.get_setting("user_groq_api_key", "").strip()

    final_main_key = user_main_key if user_main_key else str(getattr(config, "API_KEY", "") or "")
    final_groq_key = user_groq_key if user_groq_key else str(getattr(config, "GROQ_API_KEY", "") or "")

    if final_groq_key == "YOUR_GROQ_API_KEY_HERE":
        final_groq_key = ""
    if not final_groq_key:
        final_groq_key = str(os.environ.get("GROQ_API_KEY", "") or "").strip()

    cheap_key = str(getattr(config, "CHEAP_API_KEY", "") or "").strip() or final_main_key

    return {
        "main_api_key": final_main_key,
        "main_base_url": str(getattr(config, "BASE_URL", "https://api.gapgpt.app/v1")),
        "cheap_api_key": cheap_key,
        "cheap_base_url": str(getattr(config, "CHEAP_BASE_URL", "https://api.gapgpt.app/v1")),
        "groq_api_key": final_groq_key,
    }


def get_model_capabilities(model_id: str) -> Dict[str, Any]:
    """برگرداندن متادیتای توانمندی‌های یک مدل جهت استفاده در لایه کلاینت و تست‌ها."""
    provider_key = resolve_provider_key_for_model(model_id)
    return {
        "model_id": str(model_id or ""),
        "provider": provider_key,
        "supports_vision": provider_key not in _NON_VISION_PROVIDERS,
        "supports_tools": True,
        "supports_streaming": True,
        "default_max_tokens": 4096,
    }


__all__ = [
    "get_available_models",
    "resolve_model_id",
    "get_groq_model_name",
    "get_cheap_model_name",
    "get_memory_model_name",
    "get_researcher_model_name",
    "get_router_config",
    "get_fast_fallback_model_name",
    "resolve_provider_key_for_model",
    "model_supports_vision",
    "resolve_api_credentials",
    "get_model_capabilities",
]