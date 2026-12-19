"""
پکیج ماژولار بخش آزمون هوشمند تعیین سطح و کارنامه مهارتی CCR (مسیر: ui/assessment/__init__.py)

اکسپورت تمیز موتور خالص، صفحات سه‌گانه رابط کاربری، رندرر کارنامه، ورکر و استایل‌ها
بدون اجرای هیچ منطق جانبی در زمان ایمپورت.
"""

from ui.assessment.engine import (
    CLAIM_LEVELS,
    CLAIM_LEVEL_LABELS,
    DEV_SKILLS_META,
    DISPLAY_ID_TO_JSON_KEY,
    JSON_KEY_TO_DISPLAY_ID,
    MAX_LANGUAGES_PER_EXAM,
    MAX_RAW_SCORE_PER_LANGUAGE,
    MAX_RAW_SCORE_PER_SKILL,
    MAX_SKILLS_PER_EXAM,
    MAX_TOTAL_QUESTIONS_PER_EXAM,
    PROGRAMMING_LANGUAGES_META,
    PROJECT_ROOT,
    QUESTIONS_PER_LANGUAGE,
    QUESTIONS_PER_SKILL,
    SUB_DIFFICULTY_META,
    TIER_KNOWLEDGE_SCOPE,
    TIER_ORDER,
    TIER_SHORT_LABELS,
    AssessmentEngine,
    compute_deterministic_weighted_scores,
    compute_tier_recommendation,
    ensure_five_tier_fields,
    get_adjacent_tier,
    normalize_tier_key,
    parse_and_normalize_ai_evaluation,
    resolve_recommended_tier_action,
)
from ui.assessment.quiz_view import AssessmentQuizView, RadioOptionCard
from ui.assessment.results_renderer import (
    build_fallback_results_html,
    render_assessment_results_html,
    write_results_runtime_html,
)
from ui.assessment.results_view import (
    AssessmentLoadingView,
    AssessmentResultsView,
    AssessmentResultsWebPage,
    AssessmentShimmerWidget,
)
from ui.assessment.setup_view import AssessmentSetupView, SkillSelectorCard
from ui.assessment.styles import (
    build_panel_stylesheet,
    get_assessment_theme_tokens,
)
from ui.assessment.workers import (
    _LocalAssessmentEvalWorker,
    create_assessment_eval_worker,
)

__all__ = [
    "PROJECT_ROOT",
    "MAX_LANGUAGES_PER_EXAM",
    "MAX_SKILLS_PER_EXAM",
    "QUESTIONS_PER_LANGUAGE",
    "QUESTIONS_PER_SKILL",
    "MAX_TOTAL_QUESTIONS_PER_EXAM",
    "MAX_RAW_SCORE_PER_LANGUAGE",
    "MAX_RAW_SCORE_PER_SKILL",
    "PROGRAMMING_LANGUAGES_META",
    "DEV_SKILLS_META",
    "DISPLAY_ID_TO_JSON_KEY",
    "JSON_KEY_TO_DISPLAY_ID",
    "TIER_ORDER",
    "CLAIM_LEVELS",
    "CLAIM_LEVEL_LABELS",
    "TIER_SHORT_LABELS",
    "TIER_KNOWLEDGE_SCOPE",
    "SUB_DIFFICULTY_META",
    "normalize_tier_key",
    "get_adjacent_tier",
    "compute_tier_recommendation",
    "compute_deterministic_weighted_scores",
    "ensure_five_tier_fields",
    "parse_and_normalize_ai_evaluation",
    "resolve_recommended_tier_action",
    "AssessmentEngine",
    "SkillSelectorCard",
    "AssessmentSetupView",
    "RadioOptionCard",
    "AssessmentQuizView",
    "AssessmentResultsWebPage",
    "AssessmentShimmerWidget",
    "AssessmentLoadingView",
    "AssessmentResultsView",
    "build_fallback_results_html",
    "render_assessment_results_html",
    "write_results_runtime_html",
    "build_panel_stylesheet",
    "get_assessment_theme_tokens",
    "_LocalAssessmentEvalWorker",
    "create_assessment_eval_worker",
]