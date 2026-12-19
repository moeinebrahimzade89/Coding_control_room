"""
لایه هسته و منطق برنامه (Core Layer) - فکتوری انتخاب آداپتور ارائه‌دهنده هوش مصنوعی
(مسیر: core/api/providers/__init__.py)

مسئولیت: ارائه رابط یکپارچه `get_provider` و `get_provider_for_model` برای مسیریابی
تمیز درخواست‌ها به آداپتور مناسب (بدون اجرای هیچ تماس شبکه در زمان ایمپورت).
"""

from __future__ import annotations

from typing import Dict

from core.api.models_registry import resolve_provider_key_for_model
from core.api.providers.base import BaseProvider
from core.api.providers.openai_compat import (
    CHEAP_PROVIDER,
    GROQ_PROVIDER,
    MAIN_PROVIDER,
    OpenAICompatProvider,
    _has_groq,
    _has_openai,
    get_cheap_client,
    get_groq_client,
    get_main_client,
    init_clients,
)

_PROVIDER_REGISTRY: Dict[str, BaseProvider] = {
    "main": MAIN_PROVIDER,
    "cheap": CHEAP_PROVIDER,
    "groq": GROQ_PROVIDER,
}


def get_provider(provider_name: str) -> BaseProvider:
    """دریافت آداپتور ارائه‌دهنده بر اساس نام کلید (`main`، `cheap` یا `groq`)."""
    key = str(provider_name or "main").strip().lower()
    return _PROVIDER_REGISTRY.get(key, MAIN_PROVIDER)


def get_provider_for_model(model_id: str) -> BaseProvider:
    """انتخاب خودکار آداپتور ارائه‌دهنده متناسب با شناسه مدل انتخاب‌شده."""
    provider_key = resolve_provider_key_for_model(model_id)
    return get_provider(provider_key)


__all__ = [
    "BaseProvider",
    "OpenAICompatProvider",
    "MAIN_PROVIDER",
    "CHEAP_PROVIDER",
    "GROQ_PROVIDER",
    "_has_openai",
    "_has_groq",
    "init_clients",
    "get_main_client",
    "get_cheap_client",
    "get_groq_client",
    "get_provider",
    "get_provider_for_model",
]