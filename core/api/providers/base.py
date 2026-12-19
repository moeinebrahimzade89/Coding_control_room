"""
لایه هسته و منطق برنامه (Core Layer) - رابط پایه آداپتورهای ارائه‌دهنده هوش مصنوعی
(مسیر: core/api/providers/base.py)

مسئولیت: تعریف قرارداد مشترک `BaseProvider` برای ارسال درخواست‌های تک‌مرحله‌ای و استریم،
پشتیبانی از بررسی لغو همکاری‌جویانه (`cancel_check`) و آزادسازی ایمن منابع شبکه.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, Iterator, Optional


class BaseProvider(ABC):
    """کلاس پایه و استاندارد تمام آداپتورهای ارتباط با سرویس‌دهندگان هوش مصنوعی در CCR."""

    provider_name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """بررسی آماده و مقداردهی‌شده بودن کلاینت این ارائه‌دهنده."""

    @abstractmethod
    def get_raw_client(self) -> Optional[Any]:
        """دسترسی به شیء کلاینت زیربنایی (سازگار با OpenAI/Groq SDK)."""

    @abstractmethod
    def create_completion(
        self,
        request_kwargs: Dict[str, Any],
        *,
        timeout_override: Optional[float] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Any:
        """ارسال درخواست تکمیل گفتگو (غیر‌استریم) همراه با پشتیبانی از Timeout و لغو ایمن."""

    @abstractmethod
    def stream_completion(
        self,
        request_kwargs: Dict[str, Any],
        *,
        timeout_override: Optional[float] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Iterator[Any]:
        """ارسال درخواست استریم و تحویل چانک‌ها همراه با بستن قطعی جریان در بلوک `finally`."""


__all__ = ["BaseProvider"]