"""
لایه هسته و منطق برنامه (Core Layer) - تجمیع پرامپت‌های تخصصی زبان‌های برنامه‌نویسی
(مسیر: core/prompt_library/languages/__init__.py)

مسئولیت: ساخت دیکشنری یکپارچه `SYSTEM_PROMPTS` با حفظ دقیق ترتیب کلیدها و الصاق
`FULL_INTERACTIVE_UI_DIRECTIVE` به انتهای پرامپت پایه هر زبان (برابر ۱۰۰ درصدی با نسخه قبل).
"""

from typing import Dict

from core.prompt_library.features import FULL_INTERACTIVE_UI_DIRECTIVE
from core.prompt_library.languages.python_js import (
    JAVASCRIPT_BASE_PROMPT,
    PYTHON_BASE_PROMPT,
)
from core.prompt_library.languages.systems import (
    CPP_BASE_PROMPT,
    C_BASE_PROMPT,
    JAVA_BASE_PROMPT,
    RUST_BASE_PROMPT,
)
from core.prompt_library.languages.web_multi import (
    HTML_BASE_PROMPT,
    MULTI_BASE_PROMPT,
)

# دیکشنری نهایی پرامپت‌های سیستمی هر زبان (با حفظ دقیق نام و ترتیب کلیدها)
SYSTEM_PROMPTS: Dict[str, str] = {
    "Python": PYTHON_BASE_PROMPT + FULL_INTERACTIVE_UI_DIRECTIVE,
    "C": C_BASE_PROMPT + FULL_INTERACTIVE_UI_DIRECTIVE,
    "C++": CPP_BASE_PROMPT + FULL_INTERACTIVE_UI_DIRECTIVE,
    "JavaScript": JAVASCRIPT_BASE_PROMPT + FULL_INTERACTIVE_UI_DIRECTIVE,
    "Java": JAVA_BASE_PROMPT + FULL_INTERACTIVE_UI_DIRECTIVE,
    "HTML": HTML_BASE_PROMPT + FULL_INTERACTIVE_UI_DIRECTIVE,
    "Rust": RUST_BASE_PROMPT + FULL_INTERACTIVE_UI_DIRECTIVE,
    "multi": MULTI_BASE_PROMPT + FULL_INTERACTIVE_UI_DIRECTIVE,
}

__all__ = [
    "PYTHON_BASE_PROMPT",
    "C_BASE_PROMPT",
    "CPP_BASE_PROMPT",
    "JAVASCRIPT_BASE_PROMPT",
    "JAVA_BASE_PROMPT",
    "HTML_BASE_PROMPT",
    "RUST_BASE_PROMPT",
    "MULTI_BASE_PROMPT",
    "SYSTEM_PROMPTS",
]