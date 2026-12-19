"""
لایه هسته و منطق برنامه (Core Layer) - لایه نما (Facade) ارتباط با هوش مصنوعی
(مسیر: core/api_client.py)

مسئولیت: بازصادرات (Re-export) ۱۰۰ درصدی تمام ثابت‌ها، توابع و ورکرهای قبلی از پکیج
ماژولار `core.api` (کاملاً عاری از PySide6) و `core.workers` (گراف وابستگی یک‌طرفه
`core.api_client -> core.workers -> core.api.*` بدون Circular Import)، همراه با مقداردهی
اولیه کلاینت‌ها در زمان بارگذاری ماژول جهت حفظ سازگاری کامل با `main.py`، `ui/main_window/`،
`ui/chat/`، `ui/settings_panel.py` و `ui/assessment_panel.py`.
"""

from core.api.assessment_evaluator import (
    MAX_LANGUAGES_PER_EXAM,
    MAX_SKILLS_PER_EXAM,
    MAX_TOTAL_QUESTIONS_PER_EXAM,
    QUESTIONS_PER_LANGUAGE,
    QUESTIONS_PER_SKILL,
    VALID_ASSESSMENT_TIERS,
    _CATEGORY_TO_DISPLAY_NAME,
    _CLAIM_FA_MAP,
    _LANGUAGE_CATEGORY_KEYS,
    _SKILL_CATEGORY_KEYS,
    _SUB_DIFF_WEIGHT_FALLBACK,
    _build_compressed_evaluator_payload,
    _compute_tier_recommendation,
    _extract_short_answer_scores_from_ai,
    _finalize_profile_with_deterministic_math,
    _get_adjacent_tier,
    _normalize_category_key,
    _normalize_tier_key,
    _run_python_deterministic_score,
    _unify_question_type,
    evaluate_skill_assessment,
    validate_and_normalize_exam_payload,
)
from core.api.client import (
    ApiClient,
    _active_plugin_manager,
    _resolve_plugin_manager,
    get_active_plugin_manager,
    get_chat_response,
    set_active_plugin_manager,
)
from core.api.memory_tasks import (
    _ATTACHED_FILE_TAG_RE,
    _EXTRA_GEN_UI_XML_RE,
    _FENCED_CODE_BLOCK_RE,
    _MEMORY_BATCH_MAX_CHARS,
    _MEMORY_SYNC_MUTEX,
    _THINK_TAG_RE,
    _UNCLOSED_FENCED_CODE_RE,
    _call_memory_consolidator_llm,
    _chunk_sanitized_messages,
    _clean_memory_subagent_output,
    _format_sanitized_messages_transcript,
    _sanitize_messages_for_memory,
    update_user_memory,
)
from core.api.payload_builder import (
    _apply_plugin_after_response,
    _apply_plugin_before_send_to_messages,
    _apply_plugin_system_prompt_to_messages,
    _apply_regeneration_mode,
    _inject_saved_memory_into_messages,
    _inject_saved_skill_profile_into_messages,
    _prepare_messages_for_api,
    _strip_skill_profile_block,
    _strip_user_memory_block,
)
from core.api.providers import (
    _has_groq,
    _has_openai,
    get_cheap_client,
    get_groq_client,
    get_main_client,
    init_clients,
)
from core.api.stream_parser import (
    _ANALYTICAL_TAG_PATTERNS,
    _ANALYTICAL_UNCLOSED_TAG_RE,
    _GEN_UI_FENCE_RE,
    _GEN_UI_UNCLOSED_FENCE_RE,
    _sanitize_and_parse_json,
    parse_generative_ui,
)
from core.api.tasks import (
    _clean_generated_title,
    check_if_docs_needed,
    detect_project_color,
    fetch_documentation_links,
    generate_chat_title,
)
from core.api.tool_executor import (
    _MAX_PLUGIN_TOOL_ROUNDS,
    _collect_plugin_ai_tools,
    _execute_completion_with_plugin_tools,
    _execute_plugin_ai_tool_safely,
    _serialize_tool_calls_for_message,
)
from core.workers import (
    AssessmentWorker,
    ChatWorker,
    MemorySyncWorker,
)

# مقداردهی اولیه کلاینت‌ها در زمان لود شدن ماژول (دقیقاً مطابق رفتار نسخه قبل)
_main_client = None
_cheap_client = None
_groq_client = None
init_clients()

__all__ = [
    "ApiClient",
    "init_clients",
    "get_main_client",
    "get_cheap_client",
    "get_groq_client",
    "set_active_plugin_manager",
    "get_active_plugin_manager",
    "parse_generative_ui",
    "get_chat_response",
    "ChatWorker",
    "update_user_memory",
    "MemorySyncWorker",
    "MAX_LANGUAGES_PER_EXAM",
    "MAX_SKILLS_PER_EXAM",
    "QUESTIONS_PER_LANGUAGE",
    "QUESTIONS_PER_SKILL",
    "MAX_TOTAL_QUESTIONS_PER_EXAM",
    "VALID_ASSESSMENT_TIERS",
    "validate_and_normalize_exam_payload",
    "evaluate_skill_assessment",
    "AssessmentWorker",
    "generate_chat_title",
    "detect_project_color",
    "check_if_docs_needed",
    "fetch_documentation_links",
]