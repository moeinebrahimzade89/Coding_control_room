"""
پکیج کتابخانه و سازنده پرامپت‌های CCR (مسیر: core/prompt_library/__init__.py)

مسئولیت: اکسپورت تمیز تمامی ثابت‌ها، دیکشنری‌ها و توابع سازنده پرامپت از زیرماژول‌های
تخصصی بدون اجرای هیچ منطق جانبی در زمان ایمپورت.
"""

from core.prompt_library.assessment_prompts import (
    ASSESSMENT_EVALUATOR_PROMPT,
    FIVE_TIER_MENTOR_GUIDELINES,
    FIVE_TIER_NAMES_FA,
)
from core.prompt_library.builder import (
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
from core.prompt_library.features import (
    ANALYTICAL_COMPONENTS_DIRECTIVE,
    ATTACHED_FILES_DIRECTIVE,
    COLOR_SYSTEM_PROMPT,
    FULL_INTERACTIVE_UI_DIRECTIVE,
    GENERATIVE_UI_DIRECTIVE,
    TITLE_SYSTEM_PROMPT,
)
from core.prompt_library.languages import SYSTEM_PROMPTS
from core.prompt_library.memory_prompts import MEMORY_CONSOLIDATOR_PROMPT
from core.prompt_library.modes import (
    REGENERATE_MODIFIERS,
    RESEARCHER_SYSTEM_PROMPT,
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
    "_USER_SKILL_PROFILE_TAG_RE",
    "_USER_MEMORY_TAG_RE",
    "_resolve_tier_key_from_profile",
    "strip_skill_profile_from_prompt",
    "strip_user_memory_from_prompt",
    "format_user_memory_block",
    "format_skill_profile_block",
    "apply_plugin_system_prompt_hooks",
    "get_system_prompt_with_profile",
    "build_chat_system_prompt",
]