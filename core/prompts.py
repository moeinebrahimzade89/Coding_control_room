"""
لایه هسته و منطق برنامه (Core Layer) - لایه نما (Facade) پرامپت‌های سیستم
(مسیر: core/prompts.py)

مسئولیت: بازصادرات (Re-export) ۱۰۰ درصدی تمام ثابت‌ها، دیکشنری‌ها و توابع سازنده پرامپت از
پکیج ماژولار `core.prompt_library` تا تمامی ایمپورت‌های پروژه (`core/api_client.py`،
`ui/chat/`، `ui/assessment_panel.py`، `core/plugin_prompt_builder.py` و افزونه‌ها)
بدون تغییر حتی یک خط و با خروجی کاملاً یکسان (Byte-for-Byte Identical) کار کنند.
"""

from core.prompt_library import (
    ANALYTICAL_COMPONENTS_DIRECTIVE,
    ASSESSMENT_EVALUATOR_PROMPT,
    ATTACHED_FILES_DIRECTIVE,
    COLOR_SYSTEM_PROMPT,
    FIVE_TIER_MENTOR_GUIDELINES,
    FIVE_TIER_NAMES_FA,
    FULL_INTERACTIVE_UI_DIRECTIVE,
    GENERATIVE_UI_DIRECTIVE,
    MEMORY_CONSOLIDATOR_PROMPT,
    REGENERATE_MODIFIERS,
    RESEARCHER_SYSTEM_PROMPT,
    SYSTEM_PROMPTS,
    TITLE_SYSTEM_PROMPT,
    _USER_MEMORY_TAG_RE,
    _USER_SKILL_PROFILE_TAG_RE,
    _resolve_tier_key_from_profile,
    apply_plugin_system_prompt_hooks,
    build_chat_system_prompt,
    format_skill_profile_block,
    format_user_memory_block,
    get_system_prompt_with_profile,
    strip_skill_profile_from_prompt,
    strip_user_memory_from_prompt,
)

__all__ = [
    "GENERATIVE_UI_DIRECTIVE",
    "ANALYTICAL_COMPONENTS_DIRECTIVE",
    "ATTACHED_FILES_DIRECTIVE",
    "FULL_INTERACTIVE_UI_DIRECTIVE",
    "REGENERATE_MODIFIERS",
    "FIVE_TIER_NAMES_FA",
    "FIVE_TIER_MENTOR_GUIDELINES",
    "ASSESSMENT_EVALUATOR_PROMPT",
    "SYSTEM_PROMPTS",
    "MEMORY_CONSOLIDATOR_PROMPT",
    "RESEARCHER_SYSTEM_PROMPT",
    "TITLE_SYSTEM_PROMPT",
    "COLOR_SYSTEM_PROMPT",
    "strip_skill_profile_from_prompt",
    "strip_user_memory_from_prompt",
    "format_user_memory_block",
    "format_skill_profile_block",
    "apply_plugin_system_prompt_hooks",
    "get_system_prompt_with_profile",
    "build_chat_system_prompt",
]