from __future__ import annotations

import copy
import json
import logging
import random
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

# ==============================================================================
# مسیر پوشه سوالات ماژولار (۱۰ فایل JSON: ۷ زبان + ۳ مهارت)
# ==============================================================================
QUESTIONS_DIR: Path = Path(__file__).resolve().parent / "questions"

# ==============================================================================
# ثابت‌های قطعی ظرفیت و سهمیه سوالات آزمون تعیین سطح (Single Source of Truth)
# ==============================================================================
MAX_LANGUAGES_PER_EXAM: int = 1
MAX_SKILLS_PER_EXAM: int = 3
QUESTIONS_PER_LANGUAGE: int = 10
QUESTIONS_PER_SKILL: int = 5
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
# تعاریف استاندارد ۵ سطح ایزوله، ضرایب سختی درون‌سطحی و دسته‌بندی‌ها
# ==============================================================================
VALID_LEVELS: Tuple[str, ...] = (
    "novice",
    "beginner",
    "intermediate",
    "advanced",
    "expert",
)

LANGUAGE_CATEGORIES: Tuple[str, ...] = (
    "python",
    "c",
    "cpp",
    "javascript",
    "java",
    "html_css",
    "rust",
)

SKILL_CATEGORIES: Tuple[str, ...] = (
    "git",
    "github",
    "docker",
)

ALL_CATEGORIES: Tuple[str, ...] = LANGUAGE_CATEGORIES + SKILL_CATEGORIES

# سهمیه استاندارد هر آزمون در هر سطح (بدون اختلاط سطوح)
CATEGORY_QUOTAS: Dict[str, int] = {
    **{lang: QUESTIONS_PER_LANGUAGE for lang in LANGUAGE_CATEGORIES},
    **{skill: QUESTIONS_PER_SKILL for skill in SKILL_CATEGORIES},
}

# ضرایب استاندارد زیرسطح‌های دشواری درون هر سطح
SUB_DIFFICULTY_WEIGHTS: Dict[str, float] = {
    "easy": 1.0,
    "medium": 1.5,
    "hard": 2.0,
}

SUB_DIFFICULTY_ORDER: Dict[str, int] = {
    "easy": 0,
    "medium": 1,
    "hard": 2,
}

# متادیتای کامل ۵ سطح برای استفاده در رابط کاربری، کارنامه و پرامپت‌ها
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

# آستانه‌های تصمیم‌گیری برای پیشنهاد ارتقا یا تنزل سطح در کارنامه
PROMOTE_THRESHOLD: float = 85.0
DEMOTE_THRESHOLD: float = 30.0

# نگاشت نام‌های جایگزین دسته‌ها و سطوح (انگلیسی و فارسی)
CATEGORY_ALIASES: Dict[str, str] = {
    "py": "python",
    "python3": "python",
    "پایتون": "python",
    "سی": "c",
    "c_lang": "c",
    "c++": "cpp",
    "cxx": "cpp",
    "سی پلاس پلاس": "cpp",
    "سی‌پلاس‌پلاس": "cpp",
    "js": "javascript",
    "ts": "javascript",
    "javascript/typescript": "javascript",
    "جاوااسکریپت": "javascript",
    "جاوا اسکریپت": "javascript",
    "جاوا": "java",
    "html": "html_css",
    "css": "html_css",
    "html & css": "html_css",
    "html/css": "html_css",
    "html-css": "html_css",
    "اچ تی ام ال و سی اس اس": "html_css",
    "راست": "rust",
    "rs": "rust",
    "گیت": "git",
    "گیتهاب": "github",
    "گیت‌هاب": "github",
    "gh": "github",
    "داکر": "docker",
}

LEVEL_ALIASES: Dict[str, str] = {
    "0": "novice",
    "1": "novice",
    "novice": "novice",
    "starter": "novice",
    "تازه کار": "novice",
    "تازه‌کار": "novice",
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

# کش درون‌حافظه‌ای برای جلوگیری از خواندن تکراری فایل‌های JSON از دیسک
_CATEGORY_CACHE: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}


# ==============================================================================
# توابع نرمال‌سازی نام دسته‌ها، سطوح و اعتبارسنجی ظرفیت آزمون
# ==============================================================================
def normalize_category(name: str) -> str:
    """نام زبان یا مهارت را به کلید استاندارد ۱۰ گانه سیستم تبدیل می‌کند."""
    if not isinstance(name, str):
        return ""
    key = name.strip().lower()
    return CATEGORY_ALIASES.get(key, key)


def normalize_level(level: Optional[str], default: str = "intermediate") -> str:
    """نام سطح (انگلیسی یا فارسی) را به یکی از ۵ کلید استاندارد تبدیل می‌کند."""
    if not isinstance(level, str) or not level.strip():
        return default
    key = level.strip().lower()
    normalized = LEVEL_ALIASES.get(key, key)
    return normalized if normalized in VALID_LEVELS else default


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
            # در صورت ارسال اشتباه یک مهارت در لیست زبان‌ها، به دسته مهارت‌ها هدایت می‌شود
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
    ساختار یک سوال خوانده‌شده از JSON را استانداردسازی و تکمیل می‌کند تا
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

    q_type = str(raw_q.get("type", "mcq")).strip().lower()
    if q_type in ("bug_hunt", "bug", "bughunt", "code_bug", "debug"):
        q_type = "bug_trap"
    elif q_type not in ("mcq", "bug_trap", "short_answer"):
        q_type = "mcq"

    options = raw_q.get("options")
    if q_type in ("mcq", "bug_trap") and isinstance(options, list):
        clean_options: Optional[List[str]] = [str(opt) for opt in options]
    else:
        clean_options = None

    correct_answer = str(raw_q.get("correct_answer", ""))
    correct_option: Optional[int] = None
    if clean_options and correct_answer in clean_options:
        correct_option = clean_options.index(correct_answer)

    return {
        "id": str(raw_q.get("id", f"{category}_{target_level}_q")),
        "category": category,
        "target_level": target_level,
        "type": q_type,
        "sub_difficulty": sub_diff,
        "difficulty": sub_diff,  # حفظ کلید difficulty برای سازگاری کامل با UI قبلی
        "weight": weight,
        "topic": str(raw_q.get("topic", "مفاهیم هسته")),
        "question": str(raw_q.get("question", "")),
        "code": raw_q.get("code") if raw_q.get("code") else None,
        "options": clean_options,
        "correct_answer": correct_answer,
        "correct_option": correct_option,
        "ai_rubric": str(
            raw_q.get(
                "ai_rubric",
                f"ارزیابی دقت علمی پاسخ در سطح {LEVEL_METADATA[target_level]['title_fa']}.",
            )
        ),
    }


# ==============================================================================
# موتور بارگذاری تنبل (Lazy Loader) از فایل‌های JSON پوشه data/questions
# ==============================================================================
def load_category_bank(
    category: str,
    force_reload: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    فایل JSON مربوط به یک زبان یا مهارت را از پوشه `data/questions/<category>.json`
    بارگذاری و در کش ذخیره می‌کند. خروجی دیکشنری ۵ کلیدی (`novice` تا `expert`) است.
    """
    norm_cat = normalize_category(category)
    if norm_cat not in ALL_CATEGORIES:
        logger.warning("Requested unknown assessment category: %s", category)
        return {lvl: [] for lvl in VALID_LEVELS}

    if not force_reload and norm_cat in _CATEGORY_CACHE:
        return copy.deepcopy(_CATEGORY_CACHE[norm_cat])

    json_path = QUESTIONS_DIR / f"{norm_cat}.json"
    tiered_bank: Dict[str, List[Dict[str, Any]]] = {lvl: [] for lvl in VALID_LEVELS}

    if not json_path.exists():
        logger.warning(
            "Question file not found at %s. Ensure %s.json is placed in data/questions/.",
            json_path,
            norm_cat,
        )
        return tiered_bank

    try:
        raw_content = json_path.read_text(encoding="utf-8")
        parsed_data = json.loads(raw_content)
    except Exception as exc:
        logger.error("Failed to read/parse question file %s: %s", json_path, exc)
        return tiered_bank

    # پشتیبانی از ساختار استاندارد {"levels": {"novice": [...]}} یا مستقیم {"novice": [...]}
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
    return copy.deepcopy(tiered_bank)


def clear_question_cache() -> None:
    """پاکسازی کش حافظه (مفید هنگام به‌روزرسانی فایل‌های JSON در زمان اجرا)."""
    _CATEGORY_CACHE.clear()


def get_questions_for_tier(
    category: str,
    level: str,
    shuffle_options: bool = True,
    sort_by_difficulty: bool = True,
) -> List[Dict[str, Any]]:
    """
    سوالات یک دسته در یک سطح خاص را به صورت کاملاً ایزوله استخراج می‌کند:
      - برای هر زبان برنامه‌نویسی: دقیقاً QUESTIONS_PER_LANGUAGE (۱۰ سوال)
      - برای هر مهارت توسعه: دقیقاً QUESTIONS_PER_SKILL (۵ سوال)
    گزینه‌های چهارگزینه‌ای بُر زده می‌شوند، ایندکس `correct_option` همگام‌سازی می‌شود
    و سوالات از آسان (1.0) به سخت (2.0) مرتب می‌گردند.
    """
    norm_cat = normalize_category(category)
    norm_lvl = normalize_level(level)

    category_bank = load_category_bank(norm_cat)
    tier_questions = category_bank.get(norm_lvl, [])

    quota = CATEGORY_QUOTAS.get(norm_cat, QUESTIONS_PER_LANGUAGE)
    selected = copy.deepcopy(tier_questions[:quota])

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
) -> List[Dict[str, Any]]:
    """
    بر اساس زبان (۰ یا ۱ مورد)، مهارت‌ها (۰ تا ۳ مورد) و سطح انتخابی کاربر،
    سوالات آزمون را منحصراً از مخزن همان سطح استخراج می‌کند (بدون هیچ سقف مصنوعی زیر ۲۵):
      - هر زبان برنامه‌نویسی: دقیقاً ۱۰ سوال (۶ چهارگزینه‌ای، ۲ شکار باگ، ۲ تشریحی | سقف ۱۵.۰ امتیاز خام)
      - هر مهارت توسعه: دقیقاً ۵ سوال (۳ چهارگزینه‌ای، ۱ شکار باگ، ۱ تشریحی | سقف ۷.۵ امتیاز خام)
      - مجموع کل آزمون: ۵ تا ۲۵ سوال (سقف سخت MAX_TOTAL_QUESTIONS_PER_EXAM = 25)

    نکته سازگاری:
      - `selected_languages` و `selected_skills` می‌توانند لیست (`["python"]`) یا دیکشنری نگاشت
        به سطح (`{"Python": "advanced"}`) باشند.
      - `claimed_level` نیز می‌تواند یک رشته واحد یا دیکشنری اختصاصی به ازای هر دسته باشد.
      - در صورت انتخاب بیش از ۱ زبان، بیش از ۳ مهارت یا صفر مورد، `ValueError` پرتاب می‌شود.
    """
    lang_cats, skill_cats = validate_exam_selection(selected_languages, selected_skills)

    # استخراج نگاشت سطوح در صورت ارسال دیکشنری در پارامترهای انتخابی یا claimed_level
    per_category_levels: Dict[str, str] = {}
    if isinstance(claimed_level, dict):
        for k, v in claimed_level.items():
            norm_k = normalize_category(str(k)) if str(k).lower() != "default" else "default"
            per_category_levels[norm_k] = normalize_level(str(v))
    if isinstance(selected_languages, dict):
        for k, v in selected_languages.items():
            norm_k = normalize_category(str(k))
            if norm_k in ALL_CATEGORIES:
                per_category_levels[norm_k] = normalize_level(str(v))
    if isinstance(selected_skills, dict):
        for k, v in selected_skills.items():
            norm_k = normalize_category(str(k))
            if norm_k in ALL_CATEGORIES:
                per_category_levels[norm_k] = normalize_level(str(v))

    default_level = (
        per_category_levels.get("default", "intermediate")
        if isinstance(claimed_level, dict)
        else normalize_level(claimed_level)
    )

    ordered_categories = lang_cats + skill_cats
    exam_questions: List[Dict[str, Any]] = []

    for cat in ordered_categories:
        cat_level = per_category_levels.get(cat, default_level)
        cat_questions = get_questions_for_tier(
            category=cat,
            level=cat_level,
            shuffle_options=True,
            sort_by_difficulty=True,
        )
        exam_questions.extend(cat_questions)

    # تضمین سقف سخت ۲۵ سوال (حداکثر ۱×۱۰ + ۳×۵) بدون هیچ برش مصنوعی زیر ۲۵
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
    current_idx = LEVEL_METADATA[norm_lvl]["index"]
    current_title = LEVEL_METADATA[norm_lvl]["title_fa"]
    score = max(0.0, min(100.0, float(normalized_score)))

    if score > PROMOTE_THRESHOLD and current_idx < len(VALID_LEVELS) - 1:
        next_lvl = VALID_LEVELS[current_idx + 1]
        next_title = LEVEL_METADATA[next_lvl]["title_fa"]
        return {
            "status": "promote",
            "current_level": norm_lvl,
            "recommended_level": next_lvl,
            "message_fa": (
                f"عملکرد درخشان در سطح «{current_title}» (امتیاز {score:.0f} از ۱۰۰)! "
                f"پیشنهاد می‌شود برای سنجش دقیق‌تر سقف مهارت خود، در آزمون سطح «{next_title}» شرکت کنید."
            ),
        }

    if score < DEMOTE_THRESHOLD and current_idx > 0:
        prev_lvl = VALID_LEVELS[current_idx - 1]
        prev_title = LEVEL_METADATA[prev_lvl]["title_fa"]
        return {
            "status": "demote",
            "current_level": norm_lvl,
            "recommended_level": prev_lvl,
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
    محاسبه‌گر قطعی پشتیبان (Fallback) و راستی‌آزمایی امتیازات وزنی در سمت پایتون:
      - سوالات `mcq` و `bug_trap` (یا نام معادل `bug_hunt`) به صورت دقیق با `correct_answer`
        یا `correct_option` مقایسه شده و در `weight` ضرب می‌شوند.
      - سوالات `short_answer` در صورت وجود نمره هوش مصنوعی (بین 0.0 تا 1.0 در دیکشنری
        `short_answer_ai_scores`) در `weight` ضرب می‌شوند و در غیر این صورت بر اساس طول پاسخ تخمین زده می‌شوند.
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
        if q_type in ("mcq", "bug_trap", "bug_hunt"):
            category_buckets[cat]["objective_max"] += weight
            is_correct = False
            if correct_ans_text and user_ans_text:
                is_correct = (user_ans_text == correct_ans_text)
            elif correct_opt_idx is not None and user_ans_raw is not None:
                try:
                    is_correct = (int(user_ans_raw) == int(correct_opt_idx))
                except (TypeError, ValueError):
                    is_correct = (str(user_ans_raw).strip() == str(correct_opt_idx).strip())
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