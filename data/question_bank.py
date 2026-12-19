"""
لایه مدیریت داده‌ها (Data Layer) - منبع واحد حقیقت بانک سوالات و منطق آزمون ۵ سطحی
(مسیر: data/question_bank.py)

مسئولیت‌ها (Single Source of Truth — کاملاً مستقل و بدون وابستگی به GUI):
۱. تعیین مسیر مطلق پایگاه داده بانک سوالات (`resources/questions.db`) و پوشه پشتیبان
   (`resources/questions/`) با پشتیبانی از هر دو حالت اجرای سورس پایتون و `PyInstaller` (`sys._MEIPASS`).
۲. نگهداری ثابت‌های قطعی ظرفیت آزمون (حداکثر ۱ زبان، حداکثر ۳ مهارت، سقف ۲۵ سوال)،
   تعاریف ۵ سطح ایزوله، نام‌های نمایشی دسته‌ها و نگاشت‌های فارسی/انگلیسی.
۳. ارائه توابع مرجع و واحد نرمال‌سازی دسته (`normalize_category`، `canonical_category_key`)،
   نرمال‌سازی سطح با پشتیبانی از تطبیق زیررشته‌ای فارسی و امتیاز عددی (`normalize_level`)،
   قانون آستانه صعود/نزول (`compute_tier_recommendation`، `get_adjacent_level`، `get_tier_recommendation`)
   و محاسبه‌گر قطعی امتیاز وزنی (`compute_deterministic_score`).
۴. بارگذاری تنبل (Lazy Loading) با کش نسخه‌مند درون‌حافظه‌ای با اولویت خواندن فقط‌خواندنی (`mode=ro`)
   از پایگاه داده SQLite (`data/question_db_store.py`) و مسیر پشتیبان ایمن JSON جهت ساخت آزمون استاندارد.
"""

from __future__ import annotations

import copy
import json
import logging
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from data.question_db_store import (
    ALL_CATEGORIES,
    CATEGORY_ALIASES,
    CATEGORY_DISPLAY_NAMES,
    CATEGORY_QUOTAS,
    LANGUAGE_CATEGORIES,
    OBJECTIVE_QUESTION_TYPES,
    QUESTIONS_PER_LANGUAGE,
    QUESTIONS_PER_SKILL,
    SKILL_CATEGORIES,
    SUB_DIFFICULTY_WEIGHTS,
    VALID_LEVELS,
    VALID_QUESTION_TYPES,
    fetch_active_questions as _db_fetch_active_questions,
    resolve_questions_db_path,
)

logger = logging.getLogger(__name__)


# ==============================================================================
# مسیر پایگاه داده SQLite و پوشه پشتیبان سوالات (resources/questions.db و resources/questions/)
# ==============================================================================
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent


def _resolve_questions_dir() -> Path:
    """
    تشخیص دقیق و مستقل از Working Directory برای پوشه `resources/questions/`
    در هر دو حالت اجرای سورس پایتون و فایل اجرایی بسته‌بندی‌شده (`PyInstaller`).
    """
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent / "resources" / "questions"
        if exe_dir.is_dir():
            return exe_dir
        meipass_raw = getattr(sys, "_MEIPASS", None)
        if meipass_raw:
            bundled_dir = Path(meipass_raw).resolve() / "resources" / "questions"
            if bundled_dir.is_dir():
                return bundled_dir
        return exe_dir
    return PROJECT_ROOT / "resources" / "questions"


QUESTIONS_DIR: Path = _resolve_questions_dir()
QUESTIONS_DB_PATH: Path = resolve_questions_db_path()


# ==============================================================================
# ثابت‌های قطعی ظرفیت و سهمیه سوالات آزمون تعیین سطح (Single Source of Truth)
# ==============================================================================
MAX_LANGUAGES_PER_EXAM: int = 1
MAX_SKILLS_PER_EXAM: int = 3
MAX_TOTAL_QUESTIONS_PER_EXAM: int = (
    MAX_LANGUAGES_PER_EXAM * QUESTIONS_PER_LANGUAGE
    + MAX_SKILLS_PER_EXAM * QUESTIONS_PER_SKILL
)  # 25 سوال

# سقف امتیاز خام وزنی بر اساس ضرایب (زبان: 3×1.0 + 4×1.5 + 3×2.0 = 15.0 | مهارت: 1×1.0 + 3×1.5 + 1×2.0 = 7.5)
MAX_RAW_SCORE_PER_LANGUAGE: float = 15.0
MAX_RAW_SCORE_PER_SKILL: float = 7.5
MAX_TOTAL_RAW_SCORE_PER_EXAM: float = (
    MAX_LANGUAGES_PER_EXAM * MAX_RAW_SCORE_PER_LANGUAGE
    + MAX_SKILLS_PER_EXAM * MAX_RAW_SCORE_PER_SKILL
)  # 37.5 امتیاز خام


# ==============================================================================
# ترتیب زیرسطح‌های دشواری، متادیتای ۵ سطح و آستانه‌های صعود/نزول
# (ثابت‌های پایه دسته/سطح/سهمیه/ضریب مستقیماً از data.question_db_store تامین می‌شوند)
# ==============================================================================
SUB_DIFFICULTY_ORDER: Dict[str, int] = {
    "easy": 0,
    "medium": 1,
    "hard": 2,
}

# متادیتای کامل ۵ سطح برای استفاده یکپارچه در رابط کاربری، کارنامه و پرامپت‌ها
LEVEL_METADATA: Dict[str, Dict[str, Any]] = {
    "novice": {
        "index": 0,
        "key": "novice",
        "title_fa": "تازه‌کار",
        "title_en": "Novice",
        "badge_color": "#38bdf8",
        "score_range": (0, 20),
        "description_fa": "آشنایی اولیه با سینتکس، متغیرها، عملگرهای پایه و ورودی/خروجی ساده.",
    },
    "beginner": {
        "index": 1,
        "key": "beginner",
        "title_fa": "مبتدی",
        "title_en": "Beginner",
        "badge_color": "#22c55e",
        "score_range": (21, 40),
        "description_fa": "تسلط بر شرط‌ها، حلقه‌های تکرار، توابع پایه، آرایه‌ها/لیست‌ها و رشته‌ها.",
    },
    "intermediate": {
        "index": 2,
        "key": "intermediate",
        "title_fa": "متوسط",
        "title_en": "Intermediate",
        "badge_color": "#eab308",
        "score_range": (41, 65),
        "description_fa": "تسلط بر شیءگرایی، مدیریت استثناها، ساختارهای داده استاندارد و اشاره‌گرها/مراجع پایه.",
    },
    "advanced": {
        "index": 3,
        "key": "advanced",
        "title_fa": "پیشرفته",
        "title_en": "Advanced",
        "badge_color": "#f97316",
        "score_range": (66, 85),
        "description_fa": "مدیریت عمیق حافظه، الگوهای طراحی، بهینه‌سازی ساختارها، امنیت کد و ژنراتورها.",
    },
    "expert": {
        "index": 4,
        "key": "expert",
        "title_fa": "متخصص",
        "title_en": "Expert",
        "badge_color": "#a855f7",
        "score_range": (86, 100),
        "description_fa": "همزمانی سطح بالا، معماری مقیاس‌پذیر، بهینه‌سازی کامپایلر/رندر و رفتارهای سطح پایین.",
    },
}

# نگاشت سریع کلید هر سطح ۵ گانه به عنوان فارسی کوتاه آن
FIVE_TIER_FA_LABELS: Dict[str, str] = {
    lvl: str(LEVEL_METADATA[lvl]["title_fa"]) for lvl in VALID_LEVELS
}

# آستانه‌های تصمیم‌گیری برای پیشنهاد ارتقا یا تنزل سطح در کارنامه
PROMOTE_THRESHOLD: float = 85.0
DEMOTE_THRESHOLD: float = 30.0

LEVEL_ALIASES: Dict[str, str] = {
    "0": "novice",
    "1": "novice",
    "novice": "novice",
    "starter": "novice",
    "تازه کار": "novice",
    "تازه‌کار": "novice",
    "مقدماتی": "novice",
    "2": "beginner",
    "beginner": "beginner",
    "elementary": "beginner",
    "easy": "beginner",
    "مبتدی": "beginner",
    "پایه": "beginner",
    "3": "intermediate",
    "intermediate": "intermediate",
    "medium": "intermediate",
    "mid": "intermediate",
    "متوسط": "intermediate",
    "متوسط رو به بالا": "intermediate",
    "4": "advanced",
    "advanced": "advanced",
    "hard": "advanced",
    "senior": "advanced",
    "پیشرفته": "advanced",
    "5": "expert",
    "expert": "expert",
    "master": "expert",
    "principal": "expert",
    "متخصص": "expert",
    "ارشد": "expert",
}

# ترتیب تطبیق زیررشته‌ای فارسی برای عناوین توصیفی (عبارات بلندتر در اولویت قرار دارند)
_PERSIAN_LEVEL_SUBSTRINGS: Tuple[Tuple[str, str], ...] = (
    ("تازه کار", "novice"),
    ("تازه‌کار", "novice"),
    ("مقدماتی", "novice"),
    ("مبتدی", "beginner"),
    ("متوسط رو به بالا", "intermediate"),
    ("متوسط", "intermediate"),
    ("پیشرفته", "advanced"),
    ("متخصص", "expert"),
    ("ارشد", "expert"),
)
# کش درون‌حافظه‌ای با امضای فایل جهت جلوگیری از خواندن تکراری از SQLite/JSON و تازه‌سازی خودکار پس از تغییر فایل
_CATEGORY_CACHE: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
_CATEGORY_CACHE_SIG: Dict[str, Tuple[Any, ...]] = {}


# ==============================================================================
# توابع مرجع نرمال‌سازی نام دسته‌ها، سطوح و قوانین آستانه (SSOT)
# ==============================================================================

def normalize_category(name: Any) -> str:
    """نام زبان یا مهارت را به کلید استاندارد ۱۰ گانه سیستم تبدیل می‌کند."""
    if name is None:
        return ""
    key = str(name).strip().lower()
    if not key:
        return ""
    return CATEGORY_ALIASES.get(key, key)


def canonical_category_key(raw_name: Any, raw_category: Any = None) -> str:
    """
    تبدیل نام نمایشی یا کلید دسته به کلید یکتای استاندارد برای جلوگیری از ایجاد رکوردهای تکراری
    (اولویت بررسی ابتدا با `raw_category` و سپس با `raw_name`).
    """
    for candidate in (raw_category, raw_name):
        if candidate is None:
            continue
        cleaned = str(candidate).strip()
        if cleaned:
            return normalize_category(cleaned)
    return ""


def normalize_level(
    level: Any = None,
    default: str = "intermediate",
    fallback_score: Optional[float] = None,
) -> str:
    """
    نام سطح (انگلیسی، فارسی یا عنوان توصیفی مانند «تازه‌کار (آشنایی اولیه)») را به یکی از
    ۵ کلید استاندارد تبدیل می‌کند. در صورت عدم تشخیص از متن و ارسال `fallback_score`،
    سطح دقیق را از روی امتیاز عددی محاسبه می‌کند.
    """
    if level is not None:
        key = str(level).strip().lower()
        if key:
            # ۱. تطبیق دقیق در کلیدهای استاندارد و نام‌های جایگزین
            normalized = LEVEL_ALIASES.get(key, key)
            if normalized in VALID_LEVELS:
                return normalized

            # ۲. تطبیق زیررشته‌ای فارسی برای عناوین توصیفی و کارنامه‌های قدیمی
            for fa_sub, en_lvl in _PERSIAN_LEVEL_SUBSTRINGS:
                if fa_sub in key:
                    return en_lvl

    # ۳. استنتاج ایمن از امتیاز عددی در صورت ارسال fallback_score
    if fallback_score is not None:
        try:
            sc = float(fallback_score)
            if sc >= 85.0:
                return "expert"
            if sc >= 70.0:
                return "advanced"
            if sc >= 50.0:
                return "intermediate"
            if sc >= 30.0:
                return "beginner"
            return "novice"
        except (ValueError, TypeError):
            pass

    return default


def compute_tier_recommendation(
    normalized_score: float,
    current_level: str = "intermediate",
) -> str:
    """
    محاسبه قطعی قانون آستانه صعود و نزول (`promote` / `stay` / `demote`):
    - امتیاز بالای ۸۵ (`PROMOTE_THRESHOLD`) و غیر از `expert`: `"promote"`
    - امتیاز زیر ۳۰ (`DEMOTE_THRESHOLD`) و غیر از `novice`: `"demote"`
    - بازه ۳۰ تا ۸۵ (یا مرزهای بالا/پایین): `"stay"`
    """
    try:
        score = float(normalized_score)
    except (TypeError, ValueError):
        score = 50.0
    norm_lvl = normalize_level(current_level, fallback_score=score)
    if score > PROMOTE_THRESHOLD and norm_lvl != "expert":
        return "promote"
    if score < DEMOTE_THRESHOLD and norm_lvl != "novice":
        return "demote"
    return "stay"


def get_adjacent_level(
    current_level: str,
    recommendation: str,
) -> Optional[str]:
    """
    محاسبه کلید سطح بعدی/قبلی بر اساس وضعیت `promote` یا `demote`:
    - برای `"promote"`: سطح بعدی در `VALID_LEVELS` (یا `None` در سطح `expert`).
    - برای `"demote"`: سطح قبلی در `VALID_LEVELS` (یا `None` در سطح `novice`).
    - برای `"stay"` یا مقادیر نامعتبر: `None`.
    """
    norm_lvl = normalize_level(current_level)
    idx = VALID_LEVELS.index(norm_lvl)
    rec_clean = str(recommendation or "stay").strip().lower()
    if rec_clean == "promote" and idx < len(VALID_LEVELS) - 1:
        return VALID_LEVELS[idx + 1]
    if rec_clean == "demote" and idx > 0:
        return VALID_LEVELS[idx - 1]
    return None


def get_level_metadata(level: str) -> Dict[str, Any]:
    """اطلاعات نمایشی و بازه امتیازی یک سطح را برمی‌گرداند."""
    norm_lvl = normalize_level(level)
    return copy.deepcopy(LEVEL_METADATA[norm_lvl])


def validate_exam_selection(
    selected_languages: Optional[Union[List[str], Dict[str, str]]] = None,
    selected_skills: Optional[Union[List[str], Dict[str, str]]] = None,
) -> Tuple[List[str], List[str]]:
    """
    ورودی‌های انتخاب‌شده توسط کاربر را نرمال‌سازی و با دسته‌های استاندارد سیستم تطبیق می‌دهد
    و قوانین قطعی ظرفیت آزمون را اعمال می‌کند:
      - حداکثر MAX_LANGUAGES_PER_EXAM (۱) زبان برنامه‌نویسی
      - حداکثر MAX_SKILLS_PER_EXAM (۳) مهارت توسعه
      - حداقل ۱ دسته انتخابی (زبان یا مهارت)

    در صورت نقض هر یک از قوانین، `ValueError` با پیام فارسی شفاف پرتاب می‌شود.
    """
    raw_langs = (
        list(selected_languages.keys())
        if isinstance(selected_languages, dict)
        else list(selected_languages or [])
    )
    raw_skills = (
        list(selected_skills.keys())
        if isinstance(selected_skills, dict)
        else list(selected_skills or [])
    )

    lang_cats: List[str] = []
    skill_cats: List[str] = []
    invalid_entries: List[str] = []

    for item in raw_langs:
        norm = normalize_category(str(item))
        if norm in LANGUAGE_CATEGORIES:
            if norm not in lang_cats:
                lang_cats.append(norm)
        elif norm in SKILL_CATEGORIES:
            if norm not in skill_cats:
                skill_cats.append(norm)
        elif str(item).strip():
            invalid_entries.append(str(item).strip())

    for item in raw_skills:
        norm = normalize_category(str(item))
        if norm in SKILL_CATEGORIES:
            if norm not in skill_cats:
                skill_cats.append(norm)
        elif norm in LANGUAGE_CATEGORIES:
            if norm not in lang_cats:
                lang_cats.append(norm)
        elif str(item).strip():
            invalid_entries.append(str(item).strip())

    if invalid_entries and not lang_cats and not skill_cats:
        raise ValueError(
            f"دسته‌بندی نامعتبر برای آزمون انتخاب شده است: {', '.join(invalid_entries)}."
        )

    if len(lang_cats) > MAX_LANGUAGES_PER_EXAM:
        raise ValueError(
            f"در هر نوبت آزمون تعیین سطح حداکثر می‌توانید {MAX_LANGUAGES_PER_EXAM} زبان برنامه‌نویسی "
            f"انتخاب کنید (تعداد انتخاب‌شده: {len(lang_cats)})."
        )

    if len(skill_cats) > MAX_SKILLS_PER_EXAM:
        raise ValueError(
            f"در هر نوبت آزمون تعیین سطح حداکثر می‌توانید {MAX_SKILLS_PER_EXAM} مهارت توسعه "
            f"انتخاب کنید (تعداد انتخاب‌شده: {len(skill_cats)})."
        )

    if not lang_cats and not skill_cats:
        raise ValueError(
            "برای شروع آزمون تعیین سطح، انتخاب حداقل یک زبان برنامه‌نویسی یا یک مهارت توسعه الزامی است."
        )

    return lang_cats, skill_cats


def get_expected_question_count(
    selected_languages: Optional[Union[List[str], Dict[str, str]]] = None,
    selected_skills: Optional[Union[List[str], Dict[str, str]]] = None,
) -> int:
    """تعداد دقیق سوالات مورد انتظار (بین ۵ تا ۲۵) را بر اساس انتخاب‌های معتبر محاسبه می‌کند."""
    lang_cats, skill_cats = validate_exam_selection(selected_languages, selected_skills)
    total = (
        len(lang_cats) * QUESTIONS_PER_LANGUAGE
        + len(skill_cats) * QUESTIONS_PER_SKILL
    )
    return min(total, MAX_TOTAL_QUESTIONS_PER_EXAM)


def _normalize_question_object(
    raw_q: Dict[str, Any],
    category: str,
    target_level: str,
) -> Dict[str, Any]:
    """
    ساختار یک سوال خوانده‌شده از SQLite یا JSON را استانداردسازی و تکمیل می‌کند تا
    تمامی کلیدهای مورد نیاز UI و API Client تضمین شوند.
    """
    sub_diff = str(
        raw_q.get("sub_difficulty") or raw_q.get("difficulty") or "medium"
    ).strip().lower()
    if sub_diff not in SUB_DIFFICULTY_WEIGHTS:
        sub_diff = "medium"

    default_weight = SUB_DIFFICULTY_WEIGHTS[sub_diff]
    try:
        weight = float(raw_q.get("weight", default_weight))
    except (TypeError, ValueError):
        weight = default_weight

    q_type = str(raw_q.get("type") or raw_q.get("question_type") or "mcq").strip().lower()
    if q_type in ("multiple_choice", "choice"):
        q_type = "mcq"
    elif q_type in ("bug_hunt", "bug", "bughunt", "code_bug", "debug"):
        q_type = "bug_trap"
    elif q_type in ("code_output", "output", "trace"):
        q_type = "code_output"
    elif q_type in ("short", "descriptive", "open", "text", "essay"):
        q_type = "short_answer"
    elif q_type not in VALID_QUESTION_TYPES:
        q_type = "mcq"

    options = raw_q.get("options")
    if q_type in OBJECTIVE_QUESTION_TYPES and isinstance(options, list):
        clean_options: Optional[List[str]] = [str(opt) for opt in options]
    else:
        clean_options = None

    correct_answer = str(raw_q.get("correct_answer", ""))
    correct_option: Optional[int] = None
    if clean_options and correct_answer in clean_options:
        correct_option = clean_options.index(correct_answer)

    raw_code = raw_q.get("code") if raw_q.get("code") is not None else raw_q.get("code_snippet")
    clean_code = str(raw_code) if raw_code else None
    raw_question_text = (
        raw_q.get("question")
        if raw_q.get("question") is not None
        else (raw_q.get("question_text") if raw_q.get("question_text") is not None else raw_q.get("prompt", ""))
    )

    return {
        "id": str(raw_q.get("id") or raw_q.get("question_uid") or f"{category}_{target_level}_q"),
        "category": category,
        "target_level": target_level,
        "type": q_type,
        "sub_difficulty": sub_diff,
        "difficulty": sub_diff,
        "weight": weight,
        "topic": str(raw_q.get("topic") or "مفاهیم هسته"),
        "question": str(raw_question_text or ""),
        "code": clean_code,
        "options": clean_options,
        "correct_answer": correct_answer,
        "correct_option": correct_option,
        "ai_rubric": str(
            raw_q.get("ai_rubric")
            or f"ارزیابی دقت علمی پاسخ در سطح {LEVEL_METADATA[target_level]['title_fa']}."
        ),
    }


def _file_cache_signature(source_kind: str, path_obj: Path) -> Tuple[Any, ...]:
    """تولید امضای سبک (نوع منبع، مسیر، زمان تغییر و اندازه فایل) برای اعتبارسنجی کش."""
    try:
        st = path_obj.stat()
        return (source_kind, str(path_obj), st.st_mtime_ns, st.st_size)
    except OSError:
        return (source_kind, str(path_obj), None, None)


# ==============================================================================
# موتور بارگذاری تنبل (Lazy Loader): اولویت اول SQLite فقط‌خواندنی و پشتیبان JSON
# ==============================================================================

def load_category_bank(
    category: str,
    force_reload: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    سوالات فعال یک زبان یا مهارت را در ۵ سطح استاندارد (`novice` تا `expert`) بارگذاری می‌کند:
    ۱. اولویت اول: خواندن فقط‌خواندنی (`mode=ro`) از پایگاه داده مستقل `resources/questions.db`
       از طریق `data.question_db_store.fetch_active_questions`.
    ۲. مسیر پشتیبان ایمن: در صورتی که فایل `resources/questions.db` هنوز ایجاد نشده باشد،
       هشدار واضح در لاگ ثبت شده و فایل پشتیبان `resources/questions/<category>.json` خوانده می‌شود.
    """
    norm_cat = normalize_category(category)
    if norm_cat not in ALL_CATEGORIES:
        logger.warning("Requested unknown assessment category: %s", category)
        return {lvl: [] for lvl in VALID_LEVELS}

    tiered_bank: Dict[str, List[Dict[str, Any]]] = {lvl: [] for lvl in VALID_LEVELS}

    # اولویت اول: خواندن مستقیم و فقط‌خواندنی از پایگاه داده SQLite (`resources/questions.db`)
    db_path = resolve_questions_db_path()
    if db_path.is_file():
        db_sig = _file_cache_signature("sqlite", db_path)
        if (
            not force_reload
            and norm_cat in _CATEGORY_CACHE
            and _CATEGORY_CACHE_SIG.get(norm_cat) == db_sig
        ):
            return copy.deepcopy(_CATEGORY_CACHE[norm_cat])

        try:
            db_rows = _db_fetch_active_questions(norm_cat, target_level=None, db_path=db_path)
            for item in db_rows:
                if not isinstance(item, dict):
                    continue
                lvl_key = normalize_level(item.get("target_level"), default="")
                if lvl_key in tiered_bank:
                    tiered_bank[lvl_key].append(_normalize_question_object(item, norm_cat, lvl_key))

            _CATEGORY_CACHE[norm_cat] = tiered_bank
            _CATEGORY_CACHE_SIG[norm_cat] = db_sig
            return copy.deepcopy(tiered_bank)
        except Exception as exc:
            logger.error(
                "Failed to read category '%s' from SQLite question bank (%s): %s. Falling back to JSON.",
                norm_cat,
                db_path,
                exc,
            )
    else:
        logger.warning(
            "SQLite question bank not found at %s. Falling back to JSON files in %s.",
            db_path,
            QUESTIONS_DIR,
        )

    # مسیر پشتیبان ایمن: بارگذاری از فایل JSON در صورت نبود یا خطای پایگاه داده SQLite
    json_path = QUESTIONS_DIR / f"{norm_cat}.json"
    if not json_path.exists():
        logger.warning(
            "Fallback JSON question file not found at %s.",
            json_path,
        )
        return tiered_bank

    json_sig = _file_cache_signature("json", json_path)
    if (
        not force_reload
        and norm_cat in _CATEGORY_CACHE
        and _CATEGORY_CACHE_SIG.get(norm_cat) == json_sig
    ):
        return copy.deepcopy(_CATEGORY_CACHE[norm_cat])

    try:
        raw_content = json_path.read_text(encoding="utf-8")
        parsed_data = json.loads(raw_content)
    except Exception as exc:
        logger.error("Failed to read/parse fallback JSON question file %s: %s", json_path, exc)
        return tiered_bank

    levels_container = (
        parsed_data.get("levels", parsed_data)
        if isinstance(parsed_data, dict)
        else {}
    )

    if isinstance(levels_container, dict):
        for lvl in VALID_LEVELS:
            raw_list = levels_container.get(lvl, [])
            if isinstance(raw_list, list):
                tiered_bank[lvl] = [
                    _normalize_question_object(item, norm_cat, lvl)
                    for item in raw_list
                    if isinstance(item, dict)
                ]

    _CATEGORY_CACHE[norm_cat] = tiered_bank
    _CATEGORY_CACHE_SIG[norm_cat] = json_sig
    return copy.deepcopy(tiered_bank)


def clear_question_cache() -> None:
    """پاکسازی کش حافظه (مفید هنگام به‌روزرسانی پایگاه داده سوالات یا تست‌ها)."""
    _CATEGORY_CACHE.clear()
    _CATEGORY_CACHE_SIG.clear()


def _select_balanced_questions(
    tier_questions: List[Dict[str, Any]],
    quota: int,
    category: str,
) -> List[Dict[str, Any]]:
    """
    انتخاب تصادفی متوازن به تعداد `quota` از سوالات فعال یک (دسته، سطح):
    - اگر تعداد سوالات `<= quota` باشد، همه سوالات برگردانده می‌شوند.
    - اگر تعداد سوالات `> quota` باشد، با حفظ توزیع دشواری استاندارد
      (زبان: 3 آسان، 4 متوسط، 3 سخت | مهارت: 1 آسان، 3 متوسط، 1 سخت)
      نمونه‌برداری تصادفی بدون تکرار انجام می‌شود تا سوالات جدید افزوده‌شده شانس برابر حضور داشته باشند.
    """
    if quota <= 0 or not tier_questions:
        return []
    if len(tier_questions) <= quota:
        return copy.deepcopy(tier_questions)

    norm_cat = normalize_category(category)
    if norm_cat in LANGUAGE_CATEGORIES and quota == QUESTIONS_PER_LANGUAGE:
        target_counts = {"easy": 3, "medium": 4, "hard": 3}
    elif norm_cat in SKILL_CATEGORIES and quota == QUESTIONS_PER_SKILL:
        target_counts = {"easy": 1, "medium": 3, "hard": 1}
    else:
        return copy.deepcopy(random.sample(tier_questions, quota))

    buckets: Dict[str, List[Dict[str, Any]]] = {"easy": [], "medium": [], "hard": []}
    extras: List[Dict[str, Any]] = []
    for q in tier_questions:
        sd = str(q.get("sub_difficulty") or q.get("difficulty") or "medium").strip().lower()
        if sd in buckets:
            buckets[sd].append(q)
        else:
            extras.append(q)

    chosen: List[Dict[str, Any]] = []
    leftovers: List[Dict[str, Any]] = list(extras)

    for sd in ("easy", "medium", "hard"):
        pool = list(buckets[sd])
        random.shuffle(pool)
        take = min(target_counts[sd], len(pool))
        chosen.extend(pool[:take])
        leftovers.extend(pool[take:])

    remaining = quota - len(chosen)
    if remaining > 0 and leftovers:
        random.shuffle(leftovers)
        chosen.extend(leftovers[:remaining])

    return copy.deepcopy(chosen[:quota])


def get_questions_for_tier(
    category: str,
    level: str,
    shuffle_options: bool = True,
    sort_by_difficulty: bool = True,
) -> List[Dict[str, Any]]:
    """
    سوالات یک دسته در یک سطح خاص را به صورت کاملاً ایزوله از لایه خواندن SQLite (یا پشتیبان JSON) استخراج می‌کند:
      - برای هر زبان برنامه‌نویسی: دقیقاً QUESTIONS_PER_LANGUAGE (۱۰ سوال)
      - برای هر مهارت توسعه: دقیقاً QUESTIONS_PER_SKILL (۵ سوال)
    """
    norm_cat = normalize_category(category)
    norm_lvl = normalize_level(level)

    category_bank = load_category_bank(norm_cat)
    tier_questions = category_bank.get(norm_lvl, [])

    quota = CATEGORY_QUOTAS.get(norm_cat, QUESTIONS_PER_LANGUAGE)
    selected = _select_balanced_questions(tier_questions, quota, norm_cat)

    if sort_by_difficulty:
        selected.sort(
            key=lambda q: SUB_DIFFICULTY_ORDER.get(q.get("sub_difficulty", "medium"), 1)
        )

    if shuffle_options:
        for q in selected:
            if isinstance(q.get("options"), list) and len(q["options"]) > 1:
                opts = list(q["options"])
                random.shuffle(opts)
                q["options"] = opts
                correct_ans = str(q.get("correct_answer", ""))
                if correct_ans in opts:
                    q["correct_option"] = opts.index(correct_ans)
                else:
                    q["correct_option"] = None

    return selected


# ==============================================================================
# تابع اصلی ساخت آزمون استاندارد ۵ سطحی با اعمال محدودیت ظرفیت (۱ زبان + ۳ مهارت)
# ==============================================================================

def build_assessment_exam(
    selected_languages: Optional[Union[List[str], Dict[str, str]]] = None,
    selected_skills: Optional[Union[List[str], Dict[str, str]]] = None,
    claimed_level: Union[str, Dict[str, str]] = "intermediate",
    per_category_levels: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    بر اساس زبان (۰ یا ۱ مورد)، مهارت‌ها (۰ تا ۳ مورد) و سطح انتخابی کاربر،
    سوالات آزمون را منحصراً از مخزن همان سطح استخراج می‌کند (۵ تا ۲۵ سوال).
    """
    lang_cats, skill_cats = validate_exam_selection(selected_languages, selected_skills)

    resolved_levels: Dict[str, str] = {}
    if isinstance(per_category_levels, dict):
        for k, v in per_category_levels.items():
            norm_k = normalize_category(str(k)) if str(k).lower() != "default" else "default"
            resolved_levels[norm_k] = normalize_level(str(v))
    if isinstance(claimed_level, dict):
        for k, v in claimed_level.items():
            norm_k = normalize_category(str(k)) if str(k).lower() != "default" else "default"
            resolved_levels[norm_k] = normalize_level(str(v))
    if isinstance(selected_languages, dict):
        for k, v in selected_languages.items():
            norm_k = normalize_category(str(k))
            if norm_k in ALL_CATEGORIES:
                resolved_levels[norm_k] = normalize_level(str(v))
    if isinstance(selected_skills, dict):
        for k, v in selected_skills.items():
            norm_k = normalize_category(str(k))
            if norm_k in ALL_CATEGORIES:
                resolved_levels[norm_k] = normalize_level(str(v))

    default_level = (
        resolved_levels.get("default", "intermediate")
        if isinstance(claimed_level, dict)
        else normalize_level(claimed_level)
    )

    ordered_categories = lang_cats + skill_cats
    exam_questions: List[Dict[str, Any]] = []

    for cat in ordered_categories:
        cat_level = resolved_levels.get(cat, default_level)
        cat_questions = get_questions_for_tier(
            category=cat,
            level=cat_level,
            shuffle_options=True,
            sort_by_difficulty=True,
        )
        exam_questions.extend(cat_questions)

    return exam_questions[:MAX_TOTAL_QUESTIONS_PER_EXAM]


# ==============================================================================
# توابع محاسبه امتیاز وزنی و منطق آستانه صعود/نزول سطح (برای API و UI)
# ==============================================================================

def calculate_max_raw_score(questions: List[Dict[str, Any]]) -> float:
    """مجموع کل ضرایب وزنی یک لیست از سوالات را محاسبه می‌کند (مثلاً 15.0 برای زبان، 7.5 برای مهارت)."""
    total = 0.0
    for q in questions:
        try:
            total += float(q.get("weight", 1.0))
        except (TypeError, ValueError):
            total += 1.0
    return round(total, 2)


def get_tier_recommendation(
    normalized_score: float,
    current_level: str,
) -> Dict[str, Any]:
    """
    بر اساس امتیاز نرمال‌شده (۰ تا ۱۰۰) و سطح فعلی آزمون، وضعیت پیشنهاد سطح
    (`promote` / `stay` / `demote`)، سطح پیشنهادی بعدی و پیام راهنما را برمی‌گرداند.
    """
    norm_lvl = normalize_level(current_level)
    current_title = LEVEL_METADATA[norm_lvl]["title_fa"]
    score = max(0.0, min(100.0, float(normalized_score)))

    status = compute_tier_recommendation(score, norm_lvl)
    adj_lvl = get_adjacent_level(norm_lvl, status)

    if status == "promote" and adj_lvl is not None:
        next_title = LEVEL_METADATA[adj_lvl]["title_fa"]
        return {
            "status": "promote",
            "current_level": norm_lvl,
            "recommended_level": adj_lvl,
            "message_fa": (
                f"عملکرد درخشان در سطح «{current_title}» (امتیاز {score:.0f} از ۱۰۰)! "
                f"پیشنهاد می‌شود برای سنجش دقیق‌تر سقف مهارت خود، در آزمون سطح «{next_title}» شرکت کنید."
            ),
        }

    if status == "demote" and adj_lvl is not None:
        prev_title = LEVEL_METADATA[adj_lvl]["title_fa"]
        return {
            "status": "demote",
            "current_level": norm_lvl,
            "recommended_level": adj_lvl,
            "message_fa": (
                f"سوالات سطح «{current_title}» بالاتر از مرز فعلی دانش شما در این بخش بود (امتیاز {score:.0f} از ۱۰۰). "
                f"پیشنهاد می‌شود برای شناسایی دقیق نقاط قوت و شروع اصولی، آزمون سطح «{prev_title}» را انجام دهید."
            ),
        }

    return {
        "status": "stay",
        "current_level": norm_lvl,
        "recommended_level": norm_lvl,
        "message_fa": (
            f"سطح «{current_title}» با امتیاز {score:.0f} از ۱۰۰ به درستی جایگاه فعلی شما را نشان می‌دهد."
        ),
    }


def compute_deterministic_score(
    questions_with_answers: List[Dict[str, Any]],
    short_answer_ai_scores: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    محاسبه‌گر قطعی یکپارچه و راستی‌آزمایی امتیازات وزنی در سمت پایتون (Single Source of Truth):
      - سوالات `mcq` و `bug_trap` (یا `bug_hunt`) به صورت دقیق با `correct_answer` یا `correct_option`
        مقایسه شده و در `weight` ضرب می‌شوند.
      - سوالات `short_answer` در صورت وجود نمره هوش مصنوعی (`short_answer_ai_scores`) در `weight` ضرب
        و در غیر این صورت با فرمول یکپارچه (`>=40: 0.75`، `>=15: 0.5`، `>0: 0.2`، خالی `0.0`) تخمین زده می‌شوند.
    """
    short_scores = short_answer_ai_scores or {}
    category_buckets: Dict[str, Dict[str, Any]] = {}

    total_earned = 0.0
    total_max = 0.0

    for item in questions_with_answers:
        q_id = str(item.get("id", ""))
        raw_cat = str(item.get("category") or item.get("topic") or "python")
        cat = normalize_category(raw_cat)
        if cat not in ALL_CATEGORIES:
            cat = raw_cat.strip().lower() or "python"

        lvl = normalize_level(str(item.get("target_level") or item.get("difficulty") or "intermediate"))
        q_type = str(item.get("type", "mcq")).strip().lower()
        try:
            weight = float(item.get("weight", 1.0))
        except (TypeError, ValueError):
            weight = 1.0
        if weight <= 0:
            weight = 1.0

        user_ans_raw = item.get("user_answer")
        user_ans_text = str(item.get("user_answer_text") or "").strip()
        if not user_ans_text and isinstance(user_ans_raw, str):
            user_ans_text = user_ans_raw.strip()

        correct_ans_text = str(item.get("correct_answer") or "").strip()
        correct_opt_idx = item.get("correct_option")

        if cat not in category_buckets:
            category_buckets[cat] = {
                "earned": 0.0,
                "max": 0.0,
                "target_level": lvl,
                "objective_earned": 0.0,
                "objective_max": 0.0,
                "subjective_max": 0.0,
            }

        earned = 0.0
        if q_type in (*OBJECTIVE_QUESTION_TYPES, "bug_hunt"):
            category_buckets[cat]["objective_max"] += weight
            is_correct = False
            if correct_ans_text and user_ans_text:
                is_correct = user_ans_text == correct_ans_text
            elif correct_opt_idx is not None and user_ans_raw is not None:
                try:
                    is_correct = int(user_ans_raw) == int(correct_opt_idx)
                except (TypeError, ValueError):
                    is_correct = str(user_ans_raw).strip() == str(correct_opt_idx).strip()
            if is_correct:
                earned = weight
                category_buckets[cat]["objective_earned"] += weight
        elif q_type == "short_answer":
            category_buckets[cat]["subjective_max"] += weight
            if q_id in short_scores:
                ratio = max(0.0, min(1.0, float(short_scores[q_id])))
                earned = weight * ratio
            elif len(user_ans_text) >= 40:
                earned = weight * 0.75
            elif len(user_ans_text) >= 15:
                earned = weight * 0.5
            elif len(user_ans_text) > 0:
                earned = weight * 0.2

        category_buckets[cat]["earned"] += earned
        category_buckets[cat]["max"] += weight
        total_earned += earned
        total_max += weight

    overall_normalized = (
        round((total_earned / total_max) * 100.0, 1) if total_max > 0 else 0.0
    )

    per_category_results: Dict[str, Dict[str, Any]] = {}
    for cat, data in category_buckets.items():
        cat_max = data["max"]
        cat_norm = round((data["earned"] / cat_max) * 100.0, 1) if cat_max > 0 else 0.0
        rec = get_tier_recommendation(cat_norm, data["target_level"])
        per_category_results[cat] = {
            "raw_earned": round(data["earned"], 2),
            "raw_max": round(cat_max, 2),
            "objective_earned": round(data["objective_earned"], 2),
            "objective_max": round(data["objective_max"], 2),
            "subjective_max": round(data["subjective_max"], 2),
            "score": cat_norm,
            "tested_level": data["target_level"],
            "tier_recommendation": rec["status"],
            "recommended_level": rec["recommended_level"],
            "recommendation_message": rec["message_fa"],
        }

    return {
        "overall_score": overall_normalized,
        "raw_earned": round(total_earned, 2),
        "raw_max": round(total_max, 2),
        "categories": per_category_results,
    }


# ==============================================================================
# لایه سازگاری معکوس برای کدهایی که مستقیماً QUESTION_BANK را ایمپورت می‌کنند
# ==============================================================================

class _LazyQuestionBankMapping(dict):
    """
    واسط دیکشنری تنبل برای سازگاری با کدهایی که عبارت `QUESTION_BANK[category]`
    یا `category in QUESTION_BANK` را فراخوانی می‌کنند.
    """

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        return normalize_category(key) in ALL_CATEGORIES

    def __getitem__(self, key: str) -> Dict[str, List[Dict[str, Any]]]:
        norm_cat = normalize_category(key)
        if norm_cat not in ALL_CATEGORIES:
            raise KeyError(key)
        return load_category_bank(norm_cat)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def keys(self):  # type: ignore[override]
        return ALL_CATEGORIES


QUESTION_BANK: Dict[str, Any] = _LazyQuestionBankMapping()


__all__ = [
    "PROJECT_ROOT",
    "QUESTIONS_DIR",
    "QUESTIONS_DB_PATH",
    "MAX_LANGUAGES_PER_EXAM",
    "MAX_SKILLS_PER_EXAM",
    "QUESTIONS_PER_LANGUAGE",
    "QUESTIONS_PER_SKILL",
    "MAX_TOTAL_QUESTIONS_PER_EXAM",
    "MAX_RAW_SCORE_PER_LANGUAGE",
    "MAX_RAW_SCORE_PER_SKILL",
    "MAX_TOTAL_RAW_SCORE_PER_EXAM",
    "VALID_LEVELS",
    "OBJECTIVE_QUESTION_TYPES",
    "VALID_QUESTION_TYPES",
    "LANGUAGE_CATEGORIES",
    "SKILL_CATEGORIES",
    "ALL_CATEGORIES",
    "CATEGORY_DISPLAY_NAMES",
    "CATEGORY_QUOTAS",
    "SUB_DIFFICULTY_WEIGHTS",
    "SUB_DIFFICULTY_ORDER",
    "LEVEL_METADATA",
    "FIVE_TIER_FA_LABELS",
    "PROMOTE_THRESHOLD",
    "DEMOTE_THRESHOLD",
    "CATEGORY_ALIASES",
    "LEVEL_ALIASES",
    "normalize_category",
    "canonical_category_key",
    "normalize_level",
    "compute_tier_recommendation",
    "get_adjacent_level",
    "get_level_metadata",
    "validate_exam_selection",
    "get_expected_question_count",
    "load_category_bank",
    "clear_question_cache",
    "get_questions_for_tier",
    "build_assessment_exam",
    "calculate_max_raw_score",
    "get_tier_recommendation",
    "compute_deterministic_score",
    "QUESTION_BANK",
]