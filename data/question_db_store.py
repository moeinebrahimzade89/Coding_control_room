"""
لایه ذخیره‌سازی مستقل بانک سوالات آزمون (مسیر: data/question_db_store.py)

مسئولیت‌ها (کاملاً مستقل — صرفاً کتابخانه استاندارد پایتون، بدون PySide6 و بدون هیچ وابستگی به
`data/storage.py`، `data/repositories/*`، `core/*` یا `ui/*`):
۱. تعریف اسکیمای اختصاصی SQLite برای `resources/questions.db` (`schema_meta`، `questions` و ۳ ایندکس).
۲. مدیریت اتصال‌های جداگانه فقط‌خواندنی (`open_readonly_connection` با `mode=ro`) برای برنامه اصلی CCR
   و خواندن/نوشتن (`open_readwrite_connection`) برای اسکریپت ایمپورت و ابزار گرافیکی مدیریت سوالات.
۳. پشتیبانی کامل از مسیرهای اجرای سورس پایتون و نسخه بسته‌بندی‌شده `PyInstaller` (`sys.frozen` / `sys._MEIPASS`).
۴. اعتبارسنجی، محاسبه هش محتوایی (`content_hash`) جهت جلوگیری از تکرار، حفظ کلیدهای اضافه در `extra_json`
   (Zero Data Loss)، عملیات کامل CRUD، ماتریس پوشش ۱۰×۵، فشرده‌سازی تک‌فایل (`VACUUM`) و خروجی پشتیبان JSON.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple, Union


# ===================================================================
# ۱. ثابت‌های استاندارد بانک سوالات، ۱۰ دسته و ۵ سطح
# ===================================================================

SCHEMA_VERSION: str = "1"
DEFAULT_DB_FILENAME: str = "questions.db"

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

VALID_LEVELS: Tuple[str, ...] = (
    "novice",
    "beginner",
    "intermediate",
    "advanced",
    "expert",
)

VALID_SUB_DIFFICULTIES: Tuple[str, ...] = (
    "easy",
    "medium",
    "hard",
)

SUB_DIFFICULTY_WEIGHTS: Dict[str, float] = {
    "easy": 1.0,
    "medium": 1.5,
    "hard": 2.0,
}

OBJECTIVE_QUESTION_TYPES: Tuple[str, ...] = (
    "mcq",
    "bug_trap",
    "code_output",
)

VALID_QUESTION_TYPES: Tuple[str, ...] = (
    "mcq",
    "bug_trap",
    "short_answer",
    "code_output",
)

QUESTIONS_PER_LANGUAGE: int = 10
QUESTIONS_PER_SKILL: int = 5

CATEGORY_QUOTAS: Dict[str, int] = {
    **{lang: QUESTIONS_PER_LANGUAGE for lang in LANGUAGE_CATEGORIES},
    **{skill: QUESTIONS_PER_SKILL for skill in SKILL_CATEGORIES},
}

CATEGORY_DISPLAY_NAMES: Dict[str, str] = {
    "python": "Python",
    "c": "C",
    "cpp": "C++",
    "javascript": "JavaScript",
    "java": "Java",
    "html_css": "HTML",
    "rust": "Rust",
    "git": "Git",
    "github": "GitHub",
    "docker": "Docker",
}

CATEGORY_TITLES_FA: Dict[str, str] = {
    "python": "زبان برنامه‌نویسی Python",
    "c": "زبان برنامه‌نویسی C",
    "cpp": "زبان برنامه‌نویسی C++",
    "javascript": "زبان برنامه‌نویسی JavaScript",
    "java": "زبان برنامه‌نویسی Java",
    "html_css": "زبان نشانه‌گذاری و استایل‌دهی HTML & CSS",
    "rust": "زبان برنامه‌نویسی Rust",
    "git": "کنترل نسخه Git",
    "github": "همکاری و جریان کار GitHub",
    "docker": "کانتینرسازی Docker",
}

LEVEL_LABELS_FA: Dict[str, str] = {
    "novice": "تازه‌کار",
    "beginner": "مبتدی",
    "intermediate": "متوسط",
    "advanced": "پیشرفته",
    "expert": "متخصص",
}

SUB_DIFFICULTY_LABELS_FA: Dict[str, str] = {
    "easy": "آسان",
    "medium": "متوسط",
    "hard": "سخت",
}

QUESTION_TYPE_LABELS_FA: Dict[str, str] = {
    "mcq": "چهارگزینه‌ای (MCQ)",
    "bug_trap": "شکار باگ (Bug Trap)",
    "short_answer": "تشریحی کوتاه",
    "code_output": "خروجی کد",
}

CATEGORY_ALIASES: Dict[str, str] = {
    "py": "python",
    "python": "python",
    "python3": "python",
    "پایتون": "python",
    "c": "c",
    "c_lang": "c",
    "سی": "c",
    "cpp": "cpp",
    "c++": "cpp",
    "cxx": "cpp",
    "سی پلاس پلاس": "cpp",
    "سی‌پلاس‌پلاس": "cpp",
    "js": "javascript",
    "javascript": "javascript",
    "ts": "javascript",
    "javascript/typescript": "javascript",
    "جاوااسکریپت": "javascript",
    "جاوا اسکریپت": "javascript",
    "java": "java",
    "جاوا": "java",
    "html": "html_css",
    "css": "html_css",
    "html & css": "html_css",
    "html/css": "html_css",
    "html / css": "html_css",
    "html-css": "html_css",
    "html_css": "html_css",
    "اچ تی ام ال و سی اس اس": "html_css",
    "rust": "rust",
    "rs": "rust",
    "راست": "rust",
    "git": "git",
    "گیت": "git",
    "github": "github",
    "gh": "github",
    "گیتهاب": "github",
    "گیت‌هاب": "github",
    "docker": "docker",
    "داکر": "docker",
}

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
    "مبتدی": "beginner",
    "پایه": "beginner",
    "3": "intermediate",
    "intermediate": "intermediate",
    "medium": "intermediate",
    "mid": "intermediate",
    "متوسط": "intermediate",
    "4": "advanced",
    "advanced": "advanced",
    "senior": "advanced",
    "پیشرفته": "advanced",
    "5": "expert",
    "expert": "expert",
    "master": "expert",
    "principal": "expert",
    "متخصص": "expert",
    "ارشد": "expert",
}

# مجموعه کلیدهای شناخته‌شده که ستون مستقیم در جدول دارند (باقی کلیدها در extra_json حفظ می‌شوند)
_CANONICAL_RECORD_KEYS = frozenset({
    "pk",
    "id",
    "question_uid",
    "content_hash",
    "category_group",
    "category",
    "target_level",
    "level",
    "sub_difficulty",
    "difficulty",
    "weight",
    "type",
    "question_type",
    "topic",
    "question",
    "prompt",
    "question_text",
    "code",
    "code_snippet",
    "options",
    "choices",
    "options_json",
    "correct_answer",
    "correct_option",
    "correct_index",
    "answer_index",
    "ai_rubric",
    "rubric",
    "explanation",
    "extra_json",
    "extra",
    "is_active",
    "created_at",
    "updated_at",
})


# ===================================================================
# ۲. اسکیمای SQLite و رزولوشن مسیر سازگار با PyInstaller
# ===================================================================

_SCHEMA_SQL: str = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS questions (
    pk              INTEGER PRIMARY KEY AUTOINCREMENT,
    question_uid    TEXT UNIQUE NOT NULL,
    content_hash    TEXT UNIQUE NOT NULL,
    category_group  TEXT NOT NULL CHECK(category_group IN ('language', 'skill')),
    category        TEXT NOT NULL,
    target_level    TEXT NOT NULL CHECK(target_level IN ('novice', 'beginner', 'intermediate', 'advanced', 'expert')),
    sub_difficulty  TEXT NOT NULL DEFAULT 'medium' CHECK(sub_difficulty IN ('easy', 'medium', 'hard')),
    weight          REAL NOT NULL DEFAULT 1.5,
    question_type   TEXT NOT NULL DEFAULT 'mcq',
    topic           TEXT NOT NULL DEFAULT '',
    question_text   TEXT NOT NULL,
    code_snippet    TEXT NOT NULL DEFAULT '',
    options_json    TEXT NOT NULL DEFAULT '[]',
    correct_answer  TEXT NOT NULL DEFAULT '',
    correct_index   INTEGER DEFAULT NULL,
    ai_rubric       TEXT NOT NULL DEFAULT '',
    explanation     TEXT NOT NULL DEFAULT '',
    extra_json      TEXT NOT NULL DEFAULT '{}',
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_questions_exam_lookup
    ON questions(category, target_level, is_active);

CREATE INDEX IF NOT EXISTS idx_questions_group_diff
    ON questions(category_group, category, sub_difficulty, is_active);

CREATE INDEX IF NOT EXISTS idx_questions_type
    ON questions(question_type, is_active);
"""


def _resolve_project_root() -> Path:
    """تشخیص مسیر ریشه برنامه در هر دو حالت اجرای سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resolve_questions_db_path(custom_path: Optional[Union[str, Path]] = None) -> Path:
    """
    تشخیص مسیر دقیق فایل پایگاه داده بانک سوالات (`resources/questions.db`):
    - اگر `custom_path` ارسال شده باشد، دقیقاً همان مسیر برگردانده می‌شود.
    - در حالت `sys.frozen` (PyInstaller): ابتدا کنار فایل اجرایی (`<exe_dir>/resources/questions.db`)
      و در صورت نبود آن، مسیر درون `sys._MEIPASS` بررسی می‌شود.
    - در حالت اجرای سورس پایتون: `<project_root>/resources/questions.db`.
    """
    if custom_path is not None and str(custom_path).strip():
        return Path(custom_path).expanduser().resolve()

    primary = _resolve_project_root() / "resources" / DEFAULT_DB_FILENAME
    if getattr(sys, "frozen", False):
        if primary.is_file():
            return primary
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = Path(str(meipass)).resolve() / "resources" / DEFAULT_DB_FILENAME
            if bundled.is_file():
                return bundled
    return primary


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ===================================================================
# ۳. مدیریت اتصال‌های فقط‌خواندنی (RO) و خواندن/نوشتن (RW)
# ===================================================================

@contextlib.contextmanager
def open_readonly_connection(
    db_path: Optional[Union[str, Path]] = None,
) -> Iterator[sqlite3.Connection]:
    """
    باز کردن اتصال فقط‌خواندنی (`?mode=ro`) به `resources/questions.db` برای مصرف در برنامه اصلی CCR.
    اتصال در خروج از بلوک `with` به‌صورت قطعی بسته می‌شود تا هیچ قفل فایلی در ویندوز باقی نماند.
    """
    resolved = resolve_questions_db_path(db_path)
    if not resolved.is_file():
        raise FileNotFoundError(f"فایل پایگاه داده بانک سوالات یافت نشد: {resolved}")

    uri = f"{resolved.as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:
            pass


@contextlib.contextmanager
def open_readwrite_connection(
    db_path: Optional[Union[str, Path]] = None,
) -> Iterator[sqlite3.Connection]:
    """
    باز کردن اتصال خواندن/نوشتن برای اسکریپت ایمپورت و ابزار مدیریت گرافیکی سوالات:
    پوشه والد را در صورت نبود ایجاد می‌کند، تراکنش را مدیریت کرده و اتصال را در `finally` می‌بندد.
    """
    resolved = resolve_questions_db_path(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(resolved), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


def init_questions_db(db_path: Optional[Union[str, Path]] = None) -> Path:
    """ایجاد تکرارپذیر (Idempotent) جداول، ایندکس‌ها و متادیتای `schema_meta` در پایگاه داده سوالات."""
    resolved = resolve_questions_db_path(db_path)
    now_str = _now_iso()
    with open_readwrite_connection(resolved) as conn:
        conn.executescript(_SCHEMA_SQL)
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
            ("schema_version", SCHEMA_VERSION),
        )
        conn.execute(
            "INSERT OR IGNORE INTO schema_meta (key, value) VALUES (?, ?)",
            ("created_at", now_str),
        )
    return resolved


def set_schema_meta(
    key: str,
    value: str,
    db_path: Optional[Union[str, Path]] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    """ثبت یا به‌روزرسانی یک کلید در جدول `schema_meta`."""
    if conn is not None:
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
            (str(key), str(value)),
        )
        return
    with open_readwrite_connection(db_path) as local_conn:
        local_conn.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
            (str(key), str(value)),
        )


def compact_questions_db(db_path: Optional[Union[str, Path]] = None) -> None:
    """
    تبدیل ژورنال دیتابیس به حالت تک‌فایل `DELETE` و اجرای `VACUUM` جهت انتشار تمیز
    بدون فایل‌های جانبی `-wal` و `-shm`.
    """
    resolved = resolve_questions_db_path(db_path)
    if not resolved.is_file():
        return
    conn = sqlite3.connect(str(resolved), timeout=15.0, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode = DELETE;")
        conn.execute("VACUUM;")
    finally:
        try:
            conn.close()
        except Exception:
            pass


# ===================================================================
# ۴. توابع نرمال‌سازی، هش محتوایی، اعتبارسنجی و تبدیل رکورد
# ===================================================================

def normalize_category(raw_category: Any) -> str:
    """تبدیل نام زبان یا مهارت به یکی از ۱۰ کلید استاندارد."""
    if raw_category is None:
        return ""
    cleaned = str(raw_category).strip().lower()
    if not cleaned:
        return ""
    return CATEGORY_ALIASES.get(cleaned, cleaned)


def get_category_group(category: str) -> str:
    """تعیین گروه دسته (`language` یا `skill`)."""
    norm = normalize_category(category)
    if norm in SKILL_CATEGORIES:
        return "skill"
    return "language"


def normalize_level(raw_level: Any, default: str = "") -> str:
    """نرمال‌سازی نام انگلیسی یا فارسی سطح به یکی از ۵ کلید استاندارد."""
    if raw_level is None:
        return default
    cleaned = str(raw_level).strip().lower()
    if not cleaned:
        return default
    mapped = LEVEL_ALIASES.get(cleaned, cleaned)
    if mapped in VALID_LEVELS:
        return mapped
    return default


def normalize_sub_difficulty(raw_diff: Any, default: str = "medium") -> str:
    cleaned = str(raw_diff or "").strip().lower()
    if cleaned in VALID_SUB_DIFFICULTIES:
        return cleaned
    return default


def normalize_question_type(raw_type: Any) -> str:
    """یکسان‌سازی نوع سوال (پشتیبانی از نام‌های رایج و معادل‌های قدیمی)."""
    cleaned = str(raw_type or "mcq").strip().lower()
    if cleaned in ("mcq", "multiple_choice", "choice"):
        return "mcq"
    if cleaned in ("bug_trap", "bug_hunt", "bug", "bughunt", "code_bug", "debug"):
        return "bug_trap"
    if cleaned in ("short_answer", "short", "descriptive", "open", "text", "essay"):
        return "short_answer"
    if cleaned in ("code_output", "output", "trace"):
        return "code_output"
    return cleaned or "mcq"


def compute_question_hash(
    category: str,
    target_level: str,
    question_text: str,
    code_snippet: str = "",
) -> str:
    """محاسبه هش قطعی SHA-256 برای جلوگیری از درج سوال تکراری در اجراهای متعدد."""
    norm_cat = normalize_category(category)
    norm_lvl = normalize_level(target_level, default=str(target_level or "").strip().lower())
    q_txt = str(question_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    c_txt = str(code_snippet or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    canonical = f"{norm_cat}|{norm_lvl}|{q_txt}|{c_txt}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_options_field(raw_options: Any) -> List[str]:
    """تبدیل ایمن فیلد گزینه‌ها (لیست یا رشته JSON) به لیست رشته‌های تمیز."""
    if raw_options is None:
        return []
    if isinstance(raw_options, str):
        stripped = raw_options.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, list):
                return [str(o).strip() for o in parsed if str(o).strip()]
        except Exception:
            return []
        return []
    if isinstance(raw_options, (list, tuple)):
        return [str(o).strip() for o in raw_options if str(o).strip()]
    return []


def _extract_normalized_fields(record: Dict[str, Any]) -> Dict[str, Any]:
    """استخراج و یکسان‌سازی تمام فیلدهای یک رکورد سوال از فرم UI یا فایل JSON مبدأ."""
    category = normalize_category(record.get("category"))
    category_group = str(record.get("category_group") or "").strip().lower()
    if category_group not in ("language", "skill"):
        category_group = get_category_group(category)

    target_level = normalize_level(record.get("target_level") or record.get("level"), default="")
    sub_difficulty = normalize_sub_difficulty(
        record.get("sub_difficulty") or record.get("difficulty"),
        default="medium",
    )

    default_weight = SUB_DIFFICULTY_WEIGHTS.get(sub_difficulty, 1.5)
    raw_weight = record.get("weight")
    try:
        weight = float(raw_weight) if raw_weight is not None else default_weight
    except (TypeError, ValueError):
        weight = default_weight
    if weight <= 0:
        weight = default_weight

    question_type = normalize_question_type(record.get("question_type") or record.get("type"))
    topic = str(record.get("topic") or "").strip()

    question_text = str(
        record.get("question_text")
        if record.get("question_text") is not None
        else (
            record.get("question")
            if record.get("question") is not None
            else (record.get("prompt") or "")
        )
    ).strip()

    raw_code = (
        record.get("code_snippet")
        if record.get("code_snippet") is not None
        else record.get("code")
    )
    code_snippet = "" if raw_code is None else str(raw_code).replace("\r\n", "\n").replace("\r", "\n")

    raw_options = (
        record.get("options")
        if "options" in record
        else (
            record.get("choices")
            if "choices" in record
            else record.get("options_json")
        )
    )
    options = _parse_options_field(raw_options)

    correct_answer = str(record.get("correct_answer") or "").strip()
    raw_idx = (
        record.get("correct_index")
        if record.get("correct_index") is not None
        else (
            record.get("correct_option")
            if record.get("correct_option") is not None
            else record.get("answer_index")
        )
    )
    correct_index: Optional[int] = None
    if raw_idx is not None and not isinstance(raw_idx, bool) and str(raw_idx).strip() != "":
        try:
            correct_index = int(raw_idx)
        except (TypeError, ValueError):
            correct_index = None

    # همگام‌سازی دوطرفه میان correct_answer و correct_index برای سوالات چندگزینه‌ای
    if question_type in OBJECTIVE_QUESTION_TYPES:
        if options:
            if correct_index is not None and 0 <= correct_index < len(options):
                if not correct_answer:
                    correct_answer = options[correct_index]
            elif correct_answer:
                if correct_answer in options:
                    correct_index = options.index(correct_answer)
                else:
                    # تطبیق با حذف فاصله‌های اضافی ابتدا و انتها
                    for i, opt in enumerate(options):
                        if opt.strip() == correct_answer.strip():
                            correct_index = i
                            correct_answer = opt
                            break
    else:
        options = []
        correct_index = None

    ai_rubric = str(
        record.get("ai_rubric")
        if record.get("ai_rubric") is not None
        else (record.get("rubric") or "")
    ).strip()
    explanation = str(record.get("explanation") or "").strip()

    raw_uid = str(record.get("question_uid") or record.get("id") or "").strip()
    if not raw_uid:
        cat_prefix = category or "q"
        lvl_prefix = target_level[:3] if target_level else "gen"
        raw_uid = f"{cat_prefix}_{lvl_prefix}_{uuid.uuid4().hex[:8]}"

    # جمع‌آوری کلیدهای اضافی جهت جلوگیری از هرگونه اتلاف داده (Zero Data Loss)
    extra_dict: Dict[str, Any] = {}
    raw_extra = record.get("extra_json") or record.get("extra")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed_extra = json.loads(raw_extra)
            if isinstance(parsed_extra, dict):
                extra_dict.update(parsed_extra)
        except Exception:
            pass
    elif isinstance(raw_extra, dict):
        extra_dict.update(raw_extra)

    for k, v in record.items():
        if k not in _CANONICAL_RECORD_KEYS and v is not None:
            extra_dict[str(k)] = v

    raw_active = record.get("is_active", 1)
    if isinstance(raw_active, bool):
        is_active = 1 if raw_active else 0
    elif isinstance(raw_active, str):
        is_active = 0 if raw_active.strip().lower() in ("0", "false", "no", "off") else 1
    else:
        try:
            is_active = 1 if int(raw_active) != 0 else 0
        except (TypeError, ValueError):
            is_active = 1

    content_hash = compute_question_hash(category, target_level, question_text, code_snippet)

    return {
        "question_uid": raw_uid,
        "content_hash": content_hash,
        "category_group": category_group,
        "category": category,
        "target_level": target_level,
        "sub_difficulty": sub_difficulty,
        "weight": round(float(weight), 2),
        "question_type": question_type,
        "topic": topic,
        "question_text": question_text,
        "code_snippet": code_snippet,
        "options": options,
        "options_json": json.dumps(options, ensure_ascii=False),
        "correct_answer": correct_answer,
        "correct_index": correct_index,
        "ai_rubric": ai_rubric,
        "explanation": explanation,
        "extra_json": json.dumps(extra_dict, ensure_ascii=False),
        "is_active": is_active,
    }


def validate_question_record(record: Dict[str, Any]) -> Tuple[bool, str]:
    """
    اعتبارسنجی جامع یک رکورد سوال پیش از ثبت در SQLite:
    - بررسی دسته معتبر، سطح معتبر، دشواری معتبر، غیرخالی بودن متن سوال.
    - برای سوالات عینی (`mcq`، `bug_trap`، `code_output`): حداقل ۲ گزینه و تطابق دقیق پاسخ صحیح با یکی از گزینه‌ها.
    - برای سوالات تشریحی (`short_answer`): وجود ساختار معتبر (بدون گزینه‌های متناقض و وجود معیار یا پاسخ نمونه).
    """
    if not isinstance(record, dict):
        return False, "ساختار رکورد سوال باید یک دیکشنری معتبر باشد."

    norm = _extract_normalized_fields(record)

    if norm["category"] not in ALL_CATEGORIES:
        return False, f"دسته‌بندی نامعتبر است: «{record.get('category', '')}»"

    if norm["target_level"] not in VALID_LEVELS:
        return False, f"سطح هدف نامعتبر است: «{record.get('target_level') or record.get('level') or ''}»"

    if norm["sub_difficulty"] not in VALID_SUB_DIFFICULTIES:
        return False, f"دشواری فرعی نامعتبر است: «{norm['sub_difficulty']}»"

    if norm["weight"] <= 0:
        return False, "ضریب وزنی سوال باید عددی مثبت باشد."

    if not norm["question_text"]:
        return False, "متن سوال نمی‌تواند خالی باشد."

    q_type = norm["question_type"]
    if q_type not in VALID_QUESTION_TYPES:
        return False, f"نوع سوال پشتیبانی نمی‌شود: «{q_type}»"

    if q_type in OBJECTIVE_QUESTION_TYPES:
        opts = norm["options"]
        if len(opts) < 2:
            return False, "سوالات چندگزینه‌ای و شکار باگ باید حداقل ۲ گزینه غیرخالی داشته باشند."
        c_idx = norm["correct_index"]
        c_ans = norm["correct_answer"]
        if c_idx is None or not (0 <= c_idx < len(opts)):
            return False, "پاسخ صحیح باید دقیقاً با یکی از گزینه‌های تعریف‌شده منطبق باشد."
        if not c_ans or opts[c_idx].strip() != c_ans.strip():
            return False, "عدم تطابق بین اندیس پاسخ صحیح و متن گزینه انتخاب‌شده."
    elif q_type == "short_answer":
        if not norm["ai_rubric"] and not norm["correct_answer"]:
            return False, "برای سوال تشریحی کوتاه، تکمیل حداقل یکی از فیلدهای «معیار تصحیح (ai_rubric)» یا «پاسخ نمونه» الزامی است."

    return True, ""


def row_to_question_dict(row: sqlite3.Row) -> Dict[str, Any]:
    """
    تبدیل دقیق یک ردیف جدول `questions` به دیکشنری استاندارد سازگار با `data/question_bank.py`،
    `ui/assessment/engine.py` و ابزار گرافیکی مدیریت سوالات (همراه با ادغام `extra_json`).
    """
    result: Dict[str, Any] = {}
    parsed_extra: Dict[str, Any] = {}

    # ابتدا کلیدهای اضافی extra_json ادغام می‌شوند تا هرگز روی فیلدهای اصلی ننشینند
    raw_extra = row["extra_json"] if "extra_json" in row.keys() else "{}"
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            loaded_extra = json.loads(raw_extra)
            if isinstance(loaded_extra, dict):
                parsed_extra = loaded_extra
                result.update(parsed_extra)
        except Exception:
            pass

    q_type = normalize_question_type(row["question_type"])
    options = _parse_options_field(row["options_json"])
    clean_options: Optional[List[str]] = options if (q_type in OBJECTIVE_QUESTION_TYPES and options) else None

    c_idx = row["correct_index"]
    if c_idx is not None:
        try:
            c_idx = int(c_idx)
        except (TypeError, ValueError):
            c_idx = None

    c_ans = str(row["correct_answer"] or "")
    if clean_options and c_idx is None and c_ans in clean_options:
        c_idx = clean_options.index(c_ans)

    code_val = str(row["code_snippet"] or "")
    target_level = str(row["target_level"])
    sub_diff = str(row["sub_difficulty"] or "medium")

    result.update({
        "pk": int(row["pk"]),
        "id": str(row["question_uid"]),
        "question_uid": str(row["question_uid"]),
        "content_hash": str(row["content_hash"]),
        "category_group": str(row["category_group"]),
        "category": str(row["category"]),
        "target_level": target_level,
        "sub_difficulty": sub_diff,
        "difficulty": sub_diff,
        "weight": float(row["weight"]),
        "type": q_type,
        "question_type": q_type,
        "topic": str(row["topic"] or "مفاهیم هسته"),
        "question": str(row["question_text"] or ""),
        "question_text": str(row["question_text"] or ""),
        "code": code_val if code_val else None,
        "code_snippet": code_val,
        "options": clean_options,
        "correct_answer": c_ans,
        "correct_option": c_idx,
        "correct_index": c_idx,
        "ai_rubric": str(row["ai_rubric"] or ""),
        "explanation": str(row["explanation"] or ""),
        "extra": dict(parsed_extra),
        "is_active": bool(int(row["is_active"])),
        "created_at": str(row["created_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    })
    return result


# ===================================================================
# ۵. عملیات خواندن، جستجو، CRUD و گزارش پوشش
# ===================================================================

def fetch_active_questions(
    category: str,
    target_level: Optional[str] = None,
    db_path: Optional[Union[str, Path]] = None,
) -> List[Dict[str, Any]]:
    """
    واکشی سریع سوالات فعال (`is_active = 1`) از طریق اتصال فقط‌خواندنی (`mode=ro`)
    و ایندکس `idx_questions_exam_lookup` جهت استفاده در موتور آزمون برنامه اصلی.
    """
    norm_cat = normalize_category(category)
    if norm_cat not in ALL_CATEGORIES:
        return []

    with open_readonly_connection(db_path) as conn:
        if target_level is not None and str(target_level).strip():
            norm_lvl = normalize_level(target_level)
            if norm_lvl not in VALID_LEVELS:
                return []
            rows = conn.execute(
                """
                SELECT * FROM questions
                WHERE category = ? AND target_level = ? AND is_active = 1
                ORDER BY pk ASC
                """,
                (norm_cat, norm_lvl),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM questions
                WHERE category = ? AND is_active = 1
                ORDER BY pk ASC
                """,
                (norm_cat,),
            ).fetchall()

    return [row_to_question_dict(r) for r in rows]


def list_questions(
    *,
    category_group: Optional[str] = None,
    category: Optional[str] = None,
    target_level: Optional[str] = None,
    question_type: Optional[str] = None,
    is_active: Optional[bool] = None,
    search_query: str = "",
    db_path: Optional[Union[str, Path]] = None,
) -> List[Dict[str, Any]]:
    """جستجو و فیلتر چندگانه سوالات برای ابزار گرافیکی مدیریت و گزارش‌گیری."""
    resolved = resolve_questions_db_path(db_path)
    if not resolved.is_file():
        return []

    clauses: List[str] = []
    params: List[Any] = []

    if category_group and str(category_group).strip().lower() in ("language", "skill"):
        clauses.append("category_group = ?")
        params.append(str(category_group).strip().lower())

    if category and str(category).strip():
        clauses.append("category = ?")
        params.append(normalize_category(category))

    if target_level and str(target_level).strip():
        norm_lvl = normalize_level(target_level)
        if norm_lvl:
            clauses.append("target_level = ?")
            params.append(norm_lvl)

    if question_type and str(question_type).strip():
        clauses.append("question_type = ?")
        params.append(normalize_question_type(question_type))

    if is_active is not None:
        clauses.append("is_active = ?")
        params.append(1 if bool(is_active) else 0)

    q_str = str(search_query or "").strip()
    if q_str:
        like_pat = f"%{q_str}%"
        clauses.append(
            "(question_text LIKE ? OR code_snippet LIKE ? OR topic LIKE ? OR question_uid LIKE ?)"
        )
        params.extend([like_pat, like_pat, like_pat, like_pat])

    sql = "SELECT * FROM questions"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY category ASC, target_level ASC, pk ASC"

    with open_readonly_connection(resolved) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()

    return [row_to_question_dict(r) for r in rows]


def get_question_by_pk(
    pk: int,
    db_path: Optional[Union[str, Path]] = None,
) -> Optional[Dict[str, Any]]:
    """واکشی کامل یک سوال بر اساس کلید اصلی عددی `pk`."""
    resolved = resolve_questions_db_path(db_path)
    if not resolved.is_file():
        return None
    with open_readonly_connection(resolved) as conn:
        row = conn.execute("SELECT * FROM questions WHERE pk = ?", (int(pk),)).fetchone()
    return row_to_question_dict(row) if row is not None else None


def upsert_question(
    data: Dict[str, Any],
    *,
    mode: str = "upsert",
    conn: Optional[sqlite3.Connection] = None,
    db_path: Optional[Union[str, Path]] = None,
) -> str:
    """
    درج یا به‌روزرسانی بدون‌تکرار (Idempotent) یک سوال در جدول `questions`:
    - `mode="upsert"`: در صورت وجود `question_uid` یا `content_hash` آن را به‌روز می‌کند (`"updated"`).
    - `mode="insert-only"`: در صورت وجود قبلی، بدون تغییر رد می‌کند (`"skipped"`).
    - در صورت جدید بودن، درج کرده و `"inserted"` برمی‌گرداند.
    """
    valid, err = validate_question_record(data)
    if not valid:
        raise ValueError(err)

    norm = _extract_normalized_fields(data)
    now_str = _now_iso()

    def _run(c: sqlite3.Connection) -> str:
        by_uid = c.execute(
            "SELECT pk, content_hash, created_at FROM questions WHERE question_uid = ?",
            (norm["question_uid"],),
        ).fetchone()
        by_hash = c.execute(
            "SELECT pk, question_uid, created_at FROM questions WHERE content_hash = ?",
            (norm["content_hash"],),
        ).fetchone()

        existing = by_uid if by_uid is not None else by_hash
        if existing is not None:
            if mode == "insert-only":
                return "skipped"

            target_pk = int(existing["pk"])
            # اگر هم‌زمان دو ردیف مجزا یکی با uid و دیگری با hash وجود داشته باشند، از تداخل UNIQUE جلوگیری کن
            if by_uid is not None and by_hash is not None and int(by_uid["pk"]) != int(by_hash["pk"]):
                return "skipped"

            c.execute(
                """
                UPDATE questions
                SET question_uid = ?,
                    content_hash = ?,
                    category_group = ?,
                    category = ?,
                    target_level = ?,
                    sub_difficulty = ?,
                    weight = ?,
                    question_type = ?,
                    topic = ?,
                    question_text = ?,
                    code_snippet = ?,
                    options_json = ?,
                    correct_answer = ?,
                    correct_index = ?,
                    ai_rubric = ?,
                    explanation = ?,
                    extra_json = ?,
                    is_active = ?,
                    updated_at = ?
                WHERE pk = ?
                """,
                (
                    norm["question_uid"],
                    norm["content_hash"],
                    norm["category_group"],
                    norm["category"],
                    norm["target_level"],
                    norm["sub_difficulty"],
                    norm["weight"],
                    norm["question_type"],
                    norm["topic"],
                    norm["question_text"],
                    norm["code_snippet"],
                    norm["options_json"],
                    norm["correct_answer"],
                    norm["correct_index"],
                    norm["ai_rubric"],
                    norm["explanation"],
                    norm["extra_json"],
                    norm["is_active"],
                    now_str,
                    target_pk,
                ),
            )
            return "updated"

        c.execute(
            """
            INSERT INTO questions (
                question_uid, content_hash, category_group, category, target_level,
                sub_difficulty, weight, question_type, topic, question_text,
                code_snippet, options_json, correct_answer, correct_index,
                ai_rubric, explanation, extra_json, is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                norm["question_uid"],
                norm["content_hash"],
                norm["category_group"],
                norm["category"],
                norm["target_level"],
                norm["sub_difficulty"],
                norm["weight"],
                norm["question_type"],
                norm["topic"],
                norm["question_text"],
                norm["code_snippet"],
                norm["options_json"],
                norm["correct_answer"],
                norm["correct_index"],
                norm["ai_rubric"],
                norm["explanation"],
                norm["extra_json"],
                norm["is_active"],
                now_str,
                now_str,
            ),
        )
        return "inserted"

    if conn is not None:
        return _run(conn)

    init_questions_db(db_path)
    with open_readwrite_connection(db_path) as local_conn:
        return _run(local_conn)


def create_question(
    data: Dict[str, Any],
    db_path: Optional[Union[str, Path]] = None,
) -> Tuple[bool, Union[int, str]]:
    """ایجاد سوال جدید در پایگاه داده و بازگرداندن `(True, pk)` یا `(False, پیام خطا)`."""
    valid, err = validate_question_record(data)
    if not valid:
        return False, err

    norm = _extract_normalized_fields(data)
    now_str = _now_iso()

    try:
        init_questions_db(db_path)
        with open_readwrite_connection(db_path) as conn:
            dup_uid = conn.execute(
                "SELECT pk FROM questions WHERE question_uid = ?",
                (norm["question_uid"],),
            ).fetchone()
            if dup_uid is not None:
                return False, f"شناسه سوال «{norm['question_uid']}» قبلاً در پایگاه داده ثبت شده است."

            dup_hash = conn.execute(
                "SELECT question_uid FROM questions WHERE content_hash = ?",
                (norm["content_hash"],),
            ).fetchone()
            if dup_hash is not None:
                return (
                    False,
                    f"سوالی با دقیقاً همین متن و کد در این دسته و سطح قبلاً وجود دارد (شناسه: {dup_hash['question_uid']}).",
                )

            cursor = conn.execute(
                """
                INSERT INTO questions (
                    question_uid, content_hash, category_group, category, target_level,
                    sub_difficulty, weight, question_type, topic, question_text,
                    code_snippet, options_json, correct_answer, correct_index,
                    ai_rubric, explanation, extra_json, is_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    norm["question_uid"],
                    norm["content_hash"],
                    norm["category_group"],
                    norm["category"],
                    norm["target_level"],
                    norm["sub_difficulty"],
                    norm["weight"],
                    norm["question_type"],
                    norm["topic"],
                    norm["question_text"],
                    norm["code_snippet"],
                    norm["options_json"],
                    norm["correct_answer"],
                    norm["correct_index"],
                    norm["ai_rubric"],
                    norm["explanation"],
                    norm["extra_json"],
                    norm["is_active"],
                    now_str,
                    now_str,
                ),
            )
            return True, int(cursor.lastrowid or 0)
    except sqlite3.Error as exc:
        return False, f"خطای پایگاه داده هنگام ثبت سوال: {exc}"


def update_question(
    pk: int,
    data: Dict[str, Any],
    db_path: Optional[Union[str, Path]] = None,
) -> Tuple[bool, str]:
    """ویرایش کامل یک سوال موجود بر اساس `pk` و بازگرداندن `(موفقیت, پیام)`."""
    valid, err = validate_question_record(data)
    if not valid:
        return False, err

    norm = _extract_normalized_fields(data)
    now_str = _now_iso()
    target_pk = int(pk)

    try:
        with open_readwrite_connection(db_path) as conn:
            exists = conn.execute(
                "SELECT pk FROM questions WHERE pk = ?",
                (target_pk,),
            ).fetchone()
            if exists is None:
                return False, "سوال مورد نظر در پایگاه داده یافت نشد."

            dup_uid = conn.execute(
                "SELECT pk FROM questions WHERE question_uid = ? AND pk != ?",
                (norm["question_uid"], target_pk),
            ).fetchone()
            if dup_uid is not None:
                return False, f"شناسه «{norm['question_uid']}» متعلق به سوال دیگری است."

            dup_hash = conn.execute(
                "SELECT question_uid FROM questions WHERE content_hash = ? AND pk != ?",
                (norm["content_hash"], target_pk),
            ).fetchone()
            if dup_hash is not None:
                return (
                    False,
                    f"محتوای این سوال با سوال دیگری در همین دسته و سطح تکراری است (شناسه: {dup_hash['question_uid']}).",
                )

            conn.execute(
                """
                UPDATE questions
                SET question_uid = ?,
                    content_hash = ?,
                    category_group = ?,
                    category = ?,
                    target_level = ?,
                    sub_difficulty = ?,
                    weight = ?,
                    question_type = ?,
                    topic = ?,
                    question_text = ?,
                    code_snippet = ?,
                    options_json = ?,
                    correct_answer = ?,
                    correct_index = ?,
                    ai_rubric = ?,
                    explanation = ?,
                    extra_json = ?,
                    is_active = ?,
                    updated_at = ?
                WHERE pk = ?
                """,
                (
                    norm["question_uid"],
                    norm["content_hash"],
                    norm["category_group"],
                    norm["category"],
                    norm["target_level"],
                    norm["sub_difficulty"],
                    norm["weight"],
                    norm["question_type"],
                    norm["topic"],
                    norm["question_text"],
                    norm["code_snippet"],
                    norm["options_json"],
                    norm["correct_answer"],
                    norm["correct_index"],
                    norm["ai_rubric"],
                    norm["explanation"],
                    norm["extra_json"],
                    norm["is_active"],
                    now_str,
                    target_pk,
                ),
            )
            return True, "تغییرات سوال با موفقیت ذخیره شد."
    except sqlite3.Error as exc:
        return False, f"خطای پایگاه داده هنگام ذخیره تغییرات: {exc}"


def delete_question(
    pk: int,
    db_path: Optional[Union[str, Path]] = None,
) -> bool:
    """حذف قطعی یک سوال بر اساس کلید اصلی `pk`."""
    try:
        with open_readwrite_connection(db_path) as conn:
            cur = conn.execute("DELETE FROM questions WHERE pk = ?", (int(pk),))
            return cur.rowcount > 0
    except sqlite3.Error:
        return False


def set_question_active(
    pk: int,
    is_active: bool,
    db_path: Optional[Union[str, Path]] = None,
) -> bool:
    """فعال یا غیرفعال کردن حضور یک سوال در آزمون تعیین سطح بدون حذف آن."""
    try:
        with open_readwrite_connection(db_path) as conn:
            cur = conn.execute(
                "UPDATE questions SET is_active = ?, updated_at = ? WHERE pk = ?",
                (1 if bool(is_active) else 0, _now_iso(), int(pk)),
            )
            return cur.rowcount > 0
    except sqlite3.Error:
        return False


def get_coverage_matrix(
    db_path: Optional[Union[str, Path]] = None,
) -> Dict[str, Dict[str, int]]:
    """
    شمارش تعداد سوالات فعال (`is_active = 1`) به تفکیک هر ۱۰ دسته و هر ۵ سطح
    با یک کوئری واحد `GROUP BY category, target_level`.
    """
    matrix: Dict[str, Dict[str, int]] = {
        cat: {lvl: 0 for lvl in VALID_LEVELS}
        for cat in ALL_CATEGORIES
    }

    resolved = resolve_questions_db_path(db_path)
    if not resolved.is_file():
        return matrix

    with open_readonly_connection(resolved) as conn:
        rows = conn.execute(
            """
            SELECT category, target_level, COUNT(*) AS cnt
            FROM questions
            WHERE is_active = 1
            GROUP BY category, target_level
            """
        ).fetchall()

    for row in rows:
        cat = str(row["category"])
        lvl = str(row["target_level"])
        if cat in matrix and lvl in matrix[cat]:
            matrix[cat][lvl] = int(row["cnt"])

    return matrix


def export_db_to_json_dir(
    output_dir: Union[str, Path],
    db_path: Optional[Union[str, Path]] = None,
) -> Dict[str, int]:
    """
    خروجی پشتیبان خوانای انسانی (`UTF-8`، `ensure_ascii=False`، `indent=2`) از کل پایگاه داده
    به تفکیک هر دسته (`<category>.json`) جهت آرشیو متنی یا کنترل نسخه.
    خروجی: دیکشنری `{category: count}` از تعداد سوالات صادرشده در هر فایل.
    """
    out_path = Path(output_dir).expanduser().resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    all_rows = list_questions(db_path=db_path)
    grouped: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        cat: {lvl: [] for lvl in VALID_LEVELS}
        for cat in ALL_CATEGORIES
    }

    for q in all_rows:
        cat = q["category"]
        lvl = q["target_level"]
        if cat not in grouped:
            grouped[cat] = {l_key: [] for l_key in VALID_LEVELS}
        if lvl not in grouped[cat]:
            grouped[cat][lvl] = []

        exported_item: Dict[str, Any] = {
            "id": q["question_uid"],
            "type": q["question_type"],
            "sub_difficulty": q["sub_difficulty"],
            "weight": q["weight"],
            "topic": q["topic"],
            "question": q["question_text"],
            "code": q["code_snippet"] if q["code_snippet"] else None,
            "options": q["options"],
            "correct_answer": q["correct_answer"],
            "ai_rubric": q["ai_rubric"],
        }
        if q.get("explanation"):
            exported_item["explanation"] = q["explanation"]
        if not q.get("is_active", True):
            exported_item["is_active"] = False

        # حفظ کلیدهای اضافی احتمالی که از extra_json بازیابی شده‌اند
        for extra_k, extra_v in q.items():
            if extra_k not in _CANONICAL_RECORD_KEYS and extra_v is not None:
                exported_item[extra_k] = extra_v

        grouped[cat][lvl].append(exported_item)

    counts: Dict[str, int] = {}
    for cat, levels_map in grouped.items():
        cat_total = sum(len(items) for items in levels_map.values())
        if cat_total == 0:
            continue
        payload = {
            "category": cat,
            "title_fa": CATEGORY_TITLES_FA.get(cat, CATEGORY_DISPLAY_NAMES.get(cat, cat)),
            "levels": levels_map,
        }
        target_file = out_path / f"{cat}.json"
        target_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        counts[cat] = cat_total

    return counts


__all__ = [
    "SCHEMA_VERSION",
    "DEFAULT_DB_FILENAME",
    "LANGUAGE_CATEGORIES",
    "SKILL_CATEGORIES",
    "ALL_CATEGORIES",
    "VALID_LEVELS",
    "VALID_SUB_DIFFICULTIES",
    "SUB_DIFFICULTY_WEIGHTS",
    "OBJECTIVE_QUESTION_TYPES",
    "VALID_QUESTION_TYPES",
    "QUESTIONS_PER_LANGUAGE",
    "QUESTIONS_PER_SKILL",
    "CATEGORY_QUOTAS",
    "CATEGORY_DISPLAY_NAMES",
    "CATEGORY_TITLES_FA",
    "LEVEL_LABELS_FA",
    "SUB_DIFFICULTY_LABELS_FA",
    "QUESTION_TYPE_LABELS_FA",
    "CATEGORY_ALIASES",
    "LEVEL_ALIASES",
    "resolve_questions_db_path",
    "open_readonly_connection",
    "open_readwrite_connection",
    "init_questions_db",
    "set_schema_meta",
    "compact_questions_db",
    "normalize_category",
    "get_category_group",
    "normalize_level",
    "normalize_sub_difficulty",
    "normalize_question_type",
    "compute_question_hash",
    "validate_question_record",
    "row_to_question_dict",
    "fetch_active_questions",
    "list_questions",
    "get_question_by_pk",
    "upsert_question",
    "create_question",
    "update_question",
    "delete_question",
    "set_question_active",
    "get_coverage_matrix",
    "export_db_to_json_dir",
]