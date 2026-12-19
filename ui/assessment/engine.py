"""
لایه رابط کاربری / هسته آزمون (مسیر: ui/assessment/engine.py)

موتور خالص منطق آزمون هوشمند تعیین سطح ۵ سطحی ایزوله (کاملاً بدون وابستگی به ابزارهای گرافیکی).
مسئولیت‌ها:
۱. نگهداری ثابت‌های ظرفیت آزمون، مشخصات ۷ زبان برنامه‌نویسی، ۳ مهارت توسعه و ۵ سطح ایزوله.
۲. نرمال‌سازی سطوح، محاسبه سطح مجاور (`promote` / `demote`) و قانون آستانه صعود و نزول.
۳. استخراج و نرمال‌سازی سوالات از `data/question_bank.py`، پوشه `data/questions/` یا سوالات پشتیبان.
۴. مدیریت وضعیت جلسه فعال آزمون (سوالات، پاسخ‌های کاربر، شمارش پاسخ‌داده‌شده‌ها، ساخت Payload ارزیابی).
۵. محاسبه قطعی امتیاز وزنی (`compute_deterministic_weighted_scores`)، استانداردسازی فیلدهای ۵ سطحی
   (`ensure_five_tier_fields`) و پارس پاسخ JSON مدل ارزیاب (`parse_and_normalize_ai_evaluation`).
۶. ذخیره و بازیابی ماندگار کارنامه از طریق لایه `data/storage.py`.
"""

from __future__ import annotations

import json
import os
import re
import traceback
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

try:
    from data import question_bank
except ImportError:
    question_bank = None


PROJECT_ROOT: str = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ===================================================================
# ۱. ثابت‌های ظرفیت و سهمیه سوالات آزمون (Single Source of Truth)
# ===================================================================

MAX_LANGUAGES_PER_EXAM: int = getattr(question_bank, "MAX_LANGUAGES_PER_EXAM", 1)
MAX_SKILLS_PER_EXAM: int = getattr(question_bank, "MAX_SKILLS_PER_EXAM", 3)
QUESTIONS_PER_LANGUAGE: int = getattr(question_bank, "QUESTIONS_PER_LANGUAGE", 10)
QUESTIONS_PER_SKILL: int = getattr(question_bank, "QUESTIONS_PER_SKILL", 5)
MAX_TOTAL_QUESTIONS_PER_EXAM: int = getattr(question_bank, "MAX_TOTAL_QUESTIONS_PER_EXAM", 25)
MAX_RAW_SCORE_PER_LANGUAGE: float = getattr(question_bank, "MAX_RAW_SCORE_PER_LANGUAGE", 15.0)
MAX_RAW_SCORE_PER_SKILL: float = getattr(question_bank, "MAX_RAW_SCORE_PER_SKILL", 7.5)


# ===================================================================
# ۲. مشخصات استاندارد ۷ زبان برنامه‌نویسی، ۳ مهارت عملیاتی و ۵ سطح ایزوله
# ===================================================================

PROGRAMMING_LANGUAGES_META: List[Dict[str, str]] = [
    {"id": "Python",     "json_key": "python",     "title": "Python",      "subtitle": "هوش مصنوعی، وب و اسکریپت‌نویسی", "icon": "python.png",     "badge": "PY"},
    {"id": "C",          "json_key": "c",          "title": "C",           "subtitle": "مدیریت حافظه، اشاره‌گر و سیستم",  "icon": "c.png",          "badge": "C"},
    {"id": "C++",        "json_key": "cpp",        "title": "C++",         "subtitle": "شی‌گرایی مدرن، STL و کارایی بالا", "icon": "c++.png",        "badge": "C++"},
    {"id": "JavaScript", "json_key": "javascript", "title": "JavaScript",  "subtitle": "DOM، Async/Await و فول‌استک وب",  "icon": "javascript.png", "badge": "JS"},
    {"id": "Java",       "json_key": "java",       "title": "Java",        "subtitle": "معماری سازمانی، OOP و همزمانی",   "icon": "java.png",       "badge": "JV"},
    {"id": "HTML",       "json_key": "html_css",   "title": "HTML / CSS",  "subtitle": "تگ‌های معنایی، چیدمان و وب مدرن",  "icon": "html.png",       "badge": "WEB"},
    {"id": "Rust",       "json_key": "rust",       "title": "Rust",        "subtitle": "Ownership، ایمنی حافظه و سیستم",  "icon": "rust.png",       "badge": "RS"},
]

DEV_SKILLS_META: List[Dict[str, str]] = [
    {"id": "Git",    "json_key": "git",    "title": "Git",    "subtitle": "کنترل نسخه، Branching و حل Conflict", "badge": "GIT", "emoji": "🌿"},
    {"id": "GitHub", "json_key": "github", "title": "GitHub", "subtitle": "Pull Request، Code Review و CI/CD",   "badge": "GH",  "emoji": "🐙"},
    {"id": "Docker", "json_key": "docker", "title": "Docker", "subtitle": "کانتینرسازی، Dockerfile و Compose",    "badge": "DKR", "emoji": "🐳"},
]

DISPLAY_ID_TO_JSON_KEY: Dict[str, str] = {
    m["id"]: m["json_key"] for m in (PROGRAMMING_LANGUAGES_META + DEV_SKILLS_META)
}
JSON_KEY_TO_DISPLAY_ID: Dict[str, str] = {
    m["json_key"]: m["id"] for m in (PROGRAMMING_LANGUAGES_META + DEV_SKILLS_META)
}

TIER_ORDER: List[str] = ["novice", "beginner", "intermediate", "advanced", "expert"]

CLAIM_LEVELS: List[Tuple[str, str]] = [
    ("novice",       "تازه‌کار (آشنایی اولیه با سینتکس، متغیرها و شرط‌های ساده)"),
    ("beginner",     "مبتدی (تسلط بر حلقه‌ها، توابع پایه، ساختمان داده‌های مقدماتی و خطایابی ساده)"),
    ("intermediate", "متوسط (مسلط به شی‌گرایی، ماژول‌بندی، مدیریت خطا و پیاده‌سازی پروژه‌های کاربردی)"),
    ("advanced",     "پیشرفته (مسلط به الگوهای طراحی، همزمانی، بهینه‌سازی حافظه و معماری مقیاس‌پذیر)"),
    ("expert",       "متخصص (تسلط عمیق بر جزئیات سطح پایین، امنیت، کارایی بحرانی و معماری سیستم‌های پیچیده)"),
]

CLAIM_LEVEL_LABELS: Dict[str, str] = dict(CLAIM_LEVELS)

TIER_SHORT_LABELS: Dict[str, str] = {
    "novice":       "تازه‌کار",
    "beginner":     "مبتدی",
    "intermediate": "متوسط",
    "advanced":     "پیشرفته",
    "expert":       "متخصص",
}

TIER_KNOWLEDGE_SCOPE: Dict[str, str] = {
    "novice":       "محدوده دانش: مفاهیم اولیه، متغیرها، انواع داده پایه، شرط‌ها و حلقه‌های ساده",
    "beginner":     "محدوده دانش: توابع، آرایه‌ها/لیست‌ها، کار با رشته‌ها، فایل‌های ساده و منطق پایه",
    "intermediate": "محدوده دانش: شی‌گرایی (OOP)، ساختارهای داده، مدیریت استثناها و ماژولارنویسی",
    "advanced":     "محدوده دانش: همزمانی (Async/Threads)، مدیریت حافظه، الگوهای معماری و تست‌پذیری",
    "expert":       "محدوده دانش: بهینه‌سازی سطح پایین، معماری توزیع‌شده، امنیت و سناریوهای لبه پیچیده",
}

SUB_DIFFICULTY_META: Dict[str, Tuple[str, float, str]] = {
    "easy":   ("آسان",   1.0, "#10b981"),
    "medium": ("متوسط",  1.5, "#f59e0b"),
    "hard":   ("سخت",    2.0, "#ef4444"),
}


# ===================================================================
# ۳. توابع خالص نرمال‌سازی سطح و قانون آستانه صعود/نزول
# ===================================================================

def normalize_tier_key(raw_level: str) -> str:
    """نرمال‌سازی نام انگلیسی یا فارسی سطح به یکی از ۵ کلید استاندارد (novice تا expert)."""
    if not raw_level:
        return "intermediate"
    val = str(raw_level).strip().lower()
    if val in TIER_ORDER:
        return val
    fa_map = {
        "تازه کار": "novice",
        "تازه‌کار": "novice",
        "مقدماتی": "novice",
        "مبتدی": "beginner",
        "متوسط": "intermediate",
        "متوسط رو به بالا": "intermediate",
        "پیشرفته": "advanced",
        "متخصص": "expert",
        "ارشد": "expert",
    }
    for k, v in fa_map.items():
        if k in val:
            return v
    return "intermediate"


def get_adjacent_tier(current_tier: str, recommendation: str) -> Optional[str]:
    """محاسبه سطح بالاتر (promote) یا پایین‌تر (demote) بر اساس ترتیب ۵ سطح ایزوله."""
    norm_curr = normalize_tier_key(current_tier)
    idx = TIER_ORDER.index(norm_curr) if norm_curr in TIER_ORDER else 2
    rec = str(recommendation or "").strip().lower()
    if rec == "promote" and idx < len(TIER_ORDER) - 1:
        return TIER_ORDER[idx + 1]
    if rec == "demote" and idx > 0:
        return TIER_ORDER[idx - 1]
    return None


def compute_tier_recommendation(score: float, target_level: str = "intermediate") -> str:
    """
    قانون آستانه صعود و نزول (`tier_recommendation`):
    - امتیاز بالای ۸۵: promote (در صورتی که در سطح expert نباشد)
    - امتیاز زیر ۳۰: demote (در صورتی که در سطح novice نباشد)
    - بازه ۳۰ تا ۸۵: stay
    """
    norm_lvl = normalize_tier_key(target_level)
    if score > 85 and norm_lvl != "expert":
        return "promote"
    if score < 30 and norm_lvl != "novice":
        return "demote"
    return "stay"


# ===================================================================
# ۴. توابع خالص امتیازدهی وزنی و نرمال‌سازی پروفایل خروجی ارزیاب
# ===================================================================

def compute_deterministic_weighted_scores(payload: dict) -> Tuple[int, Dict[str, int]]:
    """محاسبه قطعی امتیاز وزنی (بر اساس weight هر سوال) در پایتون به عنوان مرجع راستی‌آزمایی."""
    responses = payload.get("responses", [])
    total_weight = 0.0
    earned_weight = 0.0
    topic_earned: Dict[str, float] = {}
    topic_max: Dict[str, float] = {}

    for q in responses:
        if not isinstance(q, dict):
            continue
        topic = str(q.get("topic", "General"))
        try:
            w = float(q.get("weight", 1.0) or 1.0)
        except (ValueError, TypeError):
            w = 1.0
        total_weight += w
        topic_max[topic] = topic_max.get(topic, 0.0) + w

        q_type = str(q.get("type", "mcq")).lower()
        q_ratio = 0.0
        if q_type in ("mcq", "bug_trap", "bug_hunt"):
            correct_txt = str(q.get("correct_answer") or "").strip()
            user_txt = str(q.get("user_answer_text") or "").strip()
            if correct_txt and user_txt:
                if user_txt == correct_txt:
                    q_ratio = 1.0
            elif q.get("correct_option") is not None and q.get("user_answer") == q.get("correct_option"):
                q_ratio = 1.0
        elif q_type == "short_answer":
            ans_txt = str(q.get("user_answer_text") or q.get("user_answer") or "").strip()
            q_ratio = 0.8 if len(ans_txt) >= 40 else (0.55 if len(ans_txt) >= 12 else 0.2)

        earned_weight += w * q_ratio
        topic_earned[topic] = topic_earned.get(topic, 0.0) + (w * q_ratio)

    overall_norm = int(round((earned_weight / total_weight) * 100)) if total_weight > 0 else 70
    topic_scores: Dict[str, int] = {}
    for t, m_w in topic_max.items():
        topic_scores[t] = int(round((topic_earned.get(t, 0.0) / m_w) * 100)) if m_w > 0 else overall_norm

    return max(0, min(100, overall_norm)), topic_scores


def ensure_five_tier_fields(profile: dict, payload: dict) -> dict:
    """تکمیل و استانداردسازی فیلدهای ۵ سطحی (target_level، weight، tier_recommendation) روی خروجی ارزیاب."""
    out = dict(profile or {})
    det_overall, det_topics = compute_deterministic_weighted_scores(payload)

    try:
        overall_score = int(round(float(out.get("overall_score", det_overall))))
    except (ValueError, TypeError):
        overall_score = det_overall
    overall_score = max(0, min(100, overall_score))
    out["overall_score"] = overall_score

    selected_langs = payload.get("selected_languages", {}) if isinstance(payload, dict) else {}
    selected_skills = payload.get("selected_skills", {}) if isinstance(payload, dict) else {}
    all_targets = list(selected_langs.values()) + list(selected_skills.values())
    primary_target = normalize_tier_key(
        out.get("target_level") or (all_targets[0] if all_targets else "intermediate")
    )
    out["target_level"] = primary_target

    out["tested_languages"] = list(selected_langs.keys())
    out["tested_skills"] = list(selected_skills.keys())

    raw_rec = str(out.get("tier_recommendation", "")).strip().lower()
    if raw_rec not in ("promote", "stay", "demote"):
        raw_rec = compute_tier_recommendation(overall_score, primary_target)
    out["tier_recommendation"] = raw_rec
    out["recommended_next_level"] = get_adjacent_tier(primary_target, raw_rec) or primary_target

    if not out.get("overall_level"):
        out["overall_level"] = TIER_SHORT_LABELS.get(primary_target, "متوسط")

    for list_key, source_map in (("language_scores", selected_langs), ("skill_scores", selected_skills)):
        scores_list = out.get(list_key)
        if isinstance(scores_list, list):
            for item in scores_list:
                if isinstance(item, dict) and item.get("name"):
                    name = str(item["name"])
                    t_lvl = normalize_tier_key(item.get("target_level") or source_map.get(name, primary_target))
                    sc = int(item.get("score", det_topics.get(name, overall_score)))
                    item["target_level"] = t_lvl
                    item["claimed"] = TIER_SHORT_LABELS.get(t_lvl, item.get("claimed", "متوسط"))
                    item["tier_recommendation"] = (
                        item.get("tier_recommendation") or compute_tier_recommendation(sc, t_lvl)
                    )
                    if not item.get("verified_level"):
                        item["verified_level"] = TIER_SHORT_LABELS.get(t_lvl, "متوسط")

    return out


def parse_and_normalize_ai_evaluation(raw_text: str, payload: dict) -> dict:
    """پارس ایمن خروجی متنی/JSON مدل ارزیاب و تکمیل تمام فیلدهای کارنامه ۵ سطحی."""
    cleaned = str(raw_text or "").strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL | re.IGNORECASE).strip()

    parsed: Dict[str, Any] = {}
    start_i = cleaned.find("{")
    end_i = cleaned.rfind("}")
    if start_i != -1 and end_i != -1 and end_i > start_i:
        candidate = cleaned[start_i : end_i + 1]
        for cand in (candidate, re.sub(r",\s*([\]}])", r"\1", candidate)):
            try:
                loaded = json.loads(cand, strict=False)
                if isinstance(loaded, dict):
                    parsed = loaded
                    break
            except Exception:
                pass

    det_overall, det_topics = compute_deterministic_weighted_scores(payload)
    overall_score = max(0, min(100, int(parsed.get("overall_score", det_overall))))

    selected_langs = payload.get("selected_languages", {})
    selected_skills = payload.get("selected_skills", {})
    all_targets = list(selected_langs.values()) + list(selected_skills.values())
    primary_target = normalize_tier_key(all_targets[0] if all_targets else "intermediate")
    primary_fa = TIER_SHORT_LABELS.get(primary_target, "متوسط")

    radar_default = {
        "تسلط سینتکس و مفاهیم": overall_score,
        "حل مسئله و الگوریتم": max(15, min(100, overall_score - 3)),
        "دیباگ و شکار باگ": max(15, min(100, overall_score - 4)),
        "معماری و استاندارد کد": max(15, min(100, overall_score - 2)),
        "ابزارها و عملیات (DevOps/Git)": max(15, min(100, overall_score)),
    }
    raw_radar = parsed.get("radar_metrics")
    if isinstance(raw_radar, dict) and len(raw_radar) >= 3:
        radar_metrics = {str(k): max(0, min(100, int(float(v)))) for k, v in raw_radar.items()}
    else:
        radar_metrics = radar_default

    lang_scores = parsed.get("language_scores")
    if not isinstance(lang_scores, list) or not lang_scores:
        lang_scores = []
        for k, v in selected_langs.items():
            t_key = normalize_tier_key(v)
            sc = det_topics.get(k, overall_score)
            lang_scores.append({
                "name": k,
                "target_level": t_key,
                "claimed": TIER_SHORT_LABELS.get(t_key, v),
                "score": sc,
                "verified_level": TIER_SHORT_LABELS.get(t_key, primary_fa),
                "tier_recommendation": compute_tier_recommendation(sc, t_key),
            })

    skill_scores = parsed.get("skill_scores")
    if not isinstance(skill_scores, list) or not skill_scores:
        skill_scores = []
        for k, v in selected_skills.items():
            t_key = normalize_tier_key(v)
            sc = det_topics.get(k, overall_score)
            skill_scores.append({
                "name": k,
                "target_level": t_key,
                "claimed": TIER_SHORT_LABELS.get(t_key, v),
                "score": sc,
                "verified_level": TIER_SHORT_LABELS.get(t_key, primary_fa),
                "tier_recommendation": compute_tier_recommendation(sc, t_key),
            })

    tier_rec = compute_tier_recommendation(overall_score, primary_target)
    mentor_summary = str(parsed.get("mentor_summary") or parsed.get("summary") or "").strip()
    if not mentor_summary:
        tested_names = list(selected_langs.keys()) + list(selected_skills.keys())
        names_str = "، ".join(tested_names) or "برنامه‌نویسی"
        mentor_summary = (
            f"کاربر در آزمون ایزوله سطح «{primary_fa}» برای ({names_str}) شرکت کرده و امتیاز وزنی {overall_score} از ۱۰۰ "
            f"(وضعیت سطح: {tier_rec}) را کسب نموده است. "
            f"پروژه‌ها و چالش‌های بعدی باید متناسب با این سطح و با رعایت قانون +۱۰٪ طراحی شوند."
        )

    base_result = {
        "overall_score": overall_score,
        "overall_level": str(parsed.get("overall_level", primary_fa)),
        "target_level": primary_target,
        "tier_recommendation": str(parsed.get("tier_recommendation", tier_rec)),
        "radar_metrics": radar_metrics,
        "language_scores": lang_scores,
        "skill_scores": skill_scores,
        "strengths": (
            parsed.get("strengths")
            if isinstance(parsed.get("strengths"), list)
            else ["درک مناسب مفاهیم و منطق برنامه‌نویسی در سطح هدف"]
        ),
        "weaknesses": (
            parsed.get("weaknesses")
            if isinstance(parsed.get("weaknesses"), list)
            else ["نیاز به تمرین بیشتر در سوالات با ضریب سختی بالا (2.0) و سناریوهای لبه"]
        ),
        "recommended_topics": (
            parsed.get("recommended_topics")
            if isinstance(parsed.get("recommended_topics"), list)
            else ["طراحی پروژه‌های عملی با رعایت اصول Clean Code"]
        ),
        "mentor_summary": mentor_summary,
        "evaluated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    return ensure_five_tier_fields(base_result, payload)


def resolve_recommended_tier_action(profile_data: Optional[dict]) -> Tuple[Optional[str], str]:
    """
    استخراج سطح پیشنهادی بعدی و نوع آن (`promote` یا `demote`) از داده‌های کارنامه.
    خروجی: `(next_tier_key_or_none, rec_type)`
    """
    if not isinstance(profile_data, dict):
        return None, "stay"

    target_lvl = normalize_tier_key(profile_data.get("target_level", "intermediate"))
    overall_score = int(profile_data.get("overall_score", 70))
    rec = str(
        profile_data.get("tier_recommendation") or compute_tier_recommendation(overall_score, target_lvl)
    ).lower()

    next_tier = get_adjacent_tier(target_lvl, rec)
    if not next_tier:
        tested_set = (
            set(profile_data.get("tested_languages") or [])
            | set(profile_data.get("tested_skills") or [])
        )
        for item in (profile_data.get("language_scores") or []) + (profile_data.get("skill_scores") or []):
            if isinstance(item, dict):
                if tested_set and item.get("name") not in tested_set:
                    continue
                item_lvl = normalize_tier_key(item.get("target_level", target_lvl))
                item_rec = str(item.get("tier_recommendation") or "").lower()
                adj = get_adjacent_tier(item_lvl, item_rec)
                if adj:
                    rec = item_rec
                    next_tier = adj
                    break

    if next_tier and rec in ("promote", "demote"):
        return next_tier, rec
    return None, "stay"


# ===================================================================
# ۵. کلاس موتور خالص مدیریت جلسه آزمون (AssessmentEngine)
# ===================================================================

class AssessmentEngine:
    """
    موتور مستقل مدیریت وضعیت جلسه آزمون تعیین سطح ۵ سطحی، بارگذاری سوالات از بانک سوال،
    ثبت پاسخ‌های کاربر، ساخت Payload ارزیابی و ذخیره‌سازی/بازیابی کارنامه از دیتابیس.
    """

    def __init__(self) -> None:
        self.exam_questions: List[Dict[str, Any]] = []
        self.user_answers: Dict[int, Any] = {}
        self.current_q_index: int = 0
        self.current_profile: Optional[Dict[str, Any]] = None
        self.last_exam_selection: Tuple[Dict[str, str], Dict[str, str]] = ({}, {})

    # ---------------------------------------------------------------
    # الف) اعتبارسنجی، استخراج، نرمال‌سازی و پشتیبان سوالات
    # ---------------------------------------------------------------

    def start_exam(
        self,
        selected_langs: Dict[str, str],
        selected_skills: Dict[str, str],
    ) -> List[Dict[str, Any]]:
        """اعتبارسنجی انتخاب‌ها، بارگذاری سوالات ایزوله و مقداردهی اولیه جلسه جدید آزمون."""
        if question_bank is not None and hasattr(question_bank, "validate_exam_selection"):
            question_bank.validate_exam_selection(list(selected_langs.keys()), list(selected_skills.keys()))
        elif not selected_langs and not selected_skills:
            raise ValueError("لطفاً حداقل یک زبان برنامه‌نویسی یا مهارت را انتخاب نمایید.")

        questions = self.fetch_isolated_tier_questions(selected_langs, selected_skills)
        if not questions:
            raise ValueError("سوالی برای ترکیب انتخاب‌شده یافت نشد.")

        self.exam_questions = questions
        self.last_exam_selection = (dict(selected_langs), dict(selected_skills))
        self.user_answers.clear()
        self.current_q_index = 0
        return self.exam_questions

    def fetch_isolated_tier_questions(
        self,
        selected_langs: Dict[str, str],
        selected_skills: Dict[str, str],
    ) -> List[Dict[str, Any]]:
        """استخراج دقیقاً ۱۰ سوال زبان و ۵ سوال هر مهارت منحصراً از مخزن سطح هدف."""
        combined_claims: Dict[str, str] = {}
        combined_claims.update(selected_langs)
        combined_claims.update(selected_skills)

        if question_bank is not None and hasattr(question_bank, "build_assessment_exam"):
            lang_keys = [DISPLAY_ID_TO_JSON_KEY.get(k, k.lower()) for k in selected_langs.keys()]
            skill_keys = [DISPLAY_ID_TO_JSON_KEY.get(k, k.lower()) for k in selected_skills.keys()]
            claimed_by_json_key = {
                DISPLAY_ID_TO_JSON_KEY.get(k, k.lower()): v for k, v in combined_claims.items()
            }
            result = question_bank.build_assessment_exam(
                selected_languages=lang_keys,
                selected_skills=skill_keys,
                claimed_level=claimed_by_json_key,
            )
            if isinstance(result, list) and len(result) > 0:
                return self.normalize_questions_list(result, combined_claims)

        questions_from_json = self._lazy_load_from_questions_dir(selected_langs, selected_skills)
        if questions_from_json:
            return self.normalize_questions_list(questions_from_json, combined_claims)

        return self._generate_fallback_questions(selected_langs, selected_skills)

    @staticmethod
    def _lazy_load_from_questions_dir(
        selected_langs: Dict[str, str],
        selected_skills: Dict[str, str],
    ) -> List[Dict[str, Any]]:
        """بارگذاری تنبل مستقیم از فایل‌های JSON در پوشه `data/questions/`."""
        q_dir = os.path.join(PROJECT_ROOT, "data", "questions")
        if not os.path.isdir(q_dir):
            return []

        extracted: List[Dict[str, Any]] = []
        for topic_id, target_tier in list(selected_langs.items()) + list(selected_skills.items()):
            is_lang = topic_id in selected_langs
            limit = QUESTIONS_PER_LANGUAGE if is_lang else QUESTIONS_PER_SKILL
            json_name = DISPLAY_ID_TO_JSON_KEY.get(topic_id, topic_id.lower().replace("/", "_").replace(" ", ""))
            file_path = os.path.join(q_dir, f"{json_name}.json")
            if not os.path.exists(file_path):
                continue
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                tier_key = normalize_tier_key(target_tier)
                levels_dict = data.get("levels", data) if isinstance(data, dict) else {}
                tier_pool = levels_dict.get(tier_key, []) if isinstance(levels_dict, dict) else []
                if isinstance(tier_pool, list):
                    for q_item in tier_pool[:limit]:
                        if isinstance(q_item, dict):
                            q_copy = dict(q_item)
                            q_copy["category"] = json_name
                            q_copy["target_level"] = tier_key
                            extracted.append(q_copy)
            except Exception:
                continue

        return extracted[:MAX_TOTAL_QUESTIONS_PER_EXAM]

    @staticmethod
    def normalize_questions_list(raw_questions: list, claims_map: Dict[str, str]) -> List[Dict[str, Any]]:
        """نرمال‌سازی کامل ساختار سوالات دریافتی از question_bank یا فایل‌های JSON."""
        normalized: List[Dict[str, Any]] = []
        default_sub_cycle = ["easy", "medium", "hard"]

        for idx, q in enumerate(raw_questions):
            if not isinstance(q, dict):
                continue

            q_type = str(q.get("type", q.get("question_type", "mcq"))).lower().strip()
            if q_type in ("multiple_choice", "choice"):
                q_type = "mcq"
            elif q_type in ("bug_trap", "bug_hunt", "bug", "bughunt", "code_bug", "debug"):
                q_type = "bug_trap"
            elif q_type in ("short", "descriptive", "open", "text", "essay"):
                q_type = "short_answer"

            raw_cat = str(q.get("category") or q.get("language") or q.get("skill") or "").strip().lower()
            raw_sub_topic = str(q.get("topic") or "").strip()

            if raw_cat in JSON_KEY_TO_DISPLAY_ID:
                display_topic = JSON_KEY_TO_DISPLAY_ID[raw_cat]
                category_key = raw_cat
            elif raw_sub_topic in DISPLAY_ID_TO_JSON_KEY:
                display_topic = raw_sub_topic
                category_key = DISPLAY_ID_TO_JSON_KEY[raw_sub_topic]
                raw_sub_topic = ""
            else:
                norm_cat = raw_cat or raw_sub_topic.lower() or "python"
                category_key = norm_cat
                display_topic = JSON_KEY_TO_DISPLAY_ID.get(norm_cat, raw_sub_topic or "General")

            raw_target = q.get("target_level") or q.get("level") or claims_map.get(display_topic, "intermediate")
            target_level = normalize_tier_key(str(raw_target))

            sub_diff = str(q.get("sub_difficulty") or q.get("difficulty") or "").lower().strip()
            if sub_diff not in SUB_DIFFICULTY_META:
                sub_diff = default_sub_cycle[idx % 3]

            default_w = SUB_DIFFICULTY_META[sub_diff][1]
            try:
                weight = float(q.get("weight", default_w) or default_w)
            except (ValueError, TypeError):
                weight = default_w

            raw_options = q.get("options", q.get("choices", []))
            options = [str(o) for o in raw_options] if isinstance(raw_options, list) else []

            correct_answer = str(q.get("correct_answer", "") or "")
            correct_option = q.get("correct_option", q.get("answer_index"))

            if options:
                if correct_answer and correct_answer in options:
                    correct_option = options.index(correct_answer)
                elif isinstance(correct_option, int) and 0 <= correct_option < len(options) and not correct_answer:
                    correct_answer = options[correct_option]

            normalized.append({
                "id": str(q.get("id", f"q_{idx + 1}")),
                "category": category_key,
                "topic": display_topic,
                "sub_topic": raw_sub_topic if raw_sub_topic and raw_sub_topic != display_topic else "",
                "target_level": target_level,
                "difficulty": target_level,
                "sub_difficulty": sub_diff,
                "weight": weight,
                "type": q_type,
                "prompt": str(q.get("prompt", q.get("question", q.get("text", "")))),
                "code": str(q.get("code", q.get("code_snippet", "")) or ""),
                "options": options,
                "correct_option": correct_option,
                "correct_answer": correct_answer,
                "ai_rubric": str(
                    q.get("ai_rubric", q.get("rubric", "بررسی دقت فنی، درک مفاهیم و تحلیل مهندسی پاسخ کاربر."))
                ),
            })
        return normalized[:MAX_TOTAL_QUESTIONS_PER_EXAM]

    @staticmethod
    def _generate_fallback_questions(
        selected_langs: Dict[str, str],
        selected_skills: Dict[str, str],
    ) -> List[Dict[str, Any]]:
        """تولید سوالات استاندارد پشتیبان در نبود فایل‌های JSON با رعایت سهمیه ۱۰ زبان / ۵ مهارت."""
        questions: List[Dict[str, Any]] = []
        lang_blueprint = [
            ("mcq", "easy", 1.0), ("mcq", "easy", 1.0), ("mcq", "easy", 1.0),
            ("mcq", "medium", 1.5), ("mcq", "medium", 1.5), ("mcq", "medium", 1.5),
            ("bug_trap", "medium", 1.5), ("bug_trap", "hard", 2.0),
            ("short_answer", "hard", 2.0), ("short_answer", "hard", 2.0),
        ]
        skill_blueprint = [
            ("mcq", "easy", 1.0), ("mcq", "medium", 1.5), ("mcq", "medium", 1.5),
            ("bug_trap", "medium", 1.5), ("short_answer", "hard", 2.0),
        ]

        for topic, level in list(selected_langs.items()) + list(selected_skills.items()):
            is_lang = topic in selected_langs
            cat_key = DISPLAY_ID_TO_JSON_KEY.get(topic, topic.lower())
            t_lvl = normalize_tier_key(level)
            t_fa = TIER_SHORT_LABELS.get(t_lvl, "متوسط")
            blueprint = lang_blueprint if is_lang else skill_blueprint

            for i, (q_type, sub_diff, w) in enumerate(blueprint, start=1):
                if q_type == "mcq":
                    opts = [
                        "نادیده گرفتن استثناها با بلوک‌های خالی برای جلوگیری از توقف برنامه",
                        "جداسازی منطق خطا، استفاده از تایپ‌ها/استثناهای مشخص و اعتبارسنجی در مرز ماژول‌ها",
                        "استفاده از متغیرهای سراسری (Global State) برای ذخیره وضعیت خطا در تمام توابع",
                        "توقف فوری کل برنامه بدون ثبت لاگ در اولین خطای ورودی",
                    ]
                    questions.append({
                        "id": f"fb_{cat_key}_{t_lvl}_mcq_{i}",
                        "category": cat_key,
                        "topic": topic,
                        "sub_topic": f"مفاهیم هسته {i}",
                        "target_level": t_lvl,
                        "difficulty": t_lvl,
                        "sub_difficulty": sub_diff,
                        "weight": w,
                        "type": "mcq",
                        "prompt": f"[سوال {i} - سطح {t_fa}] در توسعه با {topic}، کدام رویکرد برای تفکیک مسئولیت‌ها و مدیریت خطا استانداردتر است؟",
                        "code": "",
                        "options": opts,
                        "correct_option": 1,
                        "correct_answer": opts[1],
                        "ai_rubric": f"سنجش درک اصول مهندسی در {topic} برای سطح {t_fa}.",
                    })
                elif q_type == "bug_trap":
                    opts = [
                        "عدم آزادسازی قطعی منابع در مسیرهای خروج زودهنگام یا بروز استثنا",
                        "طولانی بودن نام متغیرهای محلی",
                        "نوشتن کامنت در بالای توابع اصلی",
                        "مقداردهی اولیه متغیرها پیش از حلقه",
                    ]
                    questions.append({
                        "id": f"fb_{cat_key}_{t_lvl}_bug_{i}",
                        "category": cat_key,
                        "topic": topic,
                        "sub_topic": f"شکار باگ {i}",
                        "target_level": t_lvl,
                        "difficulty": t_lvl,
                        "sub_difficulty": sub_diff,
                        "weight": w,
                        "type": "bug_trap",
                        "prompt": f"[شکار باگ {i} - سطح {t_fa}] در سناریوی زیر برای {topic}، محتمل‌ترین علت بروز خطای منطقی یا نشت منابع چیست؟",
                        "code": f"// Scenario #{i} in {topic} ({t_lvl} tier)\n// Resource acquired inside loop without deterministic cleanup on early return",
                        "options": opts,
                        "correct_option": 0,
                        "correct_answer": opts[0],
                        "ai_rubric": f"سنجش مهارت شکار باگ در {topic} (ضریب {w:g}).",
                    })
                else:
                    questions.append({
                        "id": f"fb_{cat_key}_{t_lvl}_short_{i}",
                        "category": cat_key,
                        "topic": topic,
                        "sub_topic": f"تحلیل تشریحی {i}",
                        "target_level": t_lvl,
                        "difficulty": t_lvl,
                        "sub_difficulty": sub_diff,
                        "weight": w,
                        "type": "short_answer",
                        "prompt": f"[تشریحی {i} - سطح {t_fa}] یک چالش فنی، الگوی معماری یا تکنیک بهینه‌سازی کلیدی در {topic} متناسب با سطح «{t_fa}» را شرح دهید.",
                        "code": "",
                        "options": [],
                        "correct_option": None,
                        "correct_answer": "",
                        "ai_rubric": f"بررسی عمق تسلط عملی و انطباق استدلال با سطح {t_fa} (ضریب {w:g}).",
                    })

        return questions[:MAX_TOTAL_QUESTIONS_PER_EXAM]

    # ---------------------------------------------------------------
    # ب) مدیریت پاسخ‌ها و ناوبری سوالات
    # ---------------------------------------------------------------

    def is_question_answered(self, idx: int) -> bool:
        if idx < 0 or idx >= len(self.exam_questions):
            return False
        q = self.exam_questions[idx]
        ans = self.user_answers.get(idx)
        if q["type"] in ("mcq", "bug_trap", "bug_hunt") and q.get("options"):
            return ans is not None
        return bool(str(ans or "").strip())

    def get_answered_count(self) -> int:
        return sum(1 for i in range(len(self.exam_questions)) if self.is_question_answered(i))

    def get_first_unanswered_index(self) -> Optional[int]:
        for i in range(len(self.exam_questions)):
            if not self.is_question_answered(i):
                return i
        return None

    def set_answer(self, idx: int, value: Any) -> None:
        if 0 <= idx < len(self.exam_questions):
            self.user_answers[idx] = value

    def get_current_question(self) -> Optional[Dict[str, Any]]:
        if 0 <= self.current_q_index < len(self.exam_questions):
            return self.exam_questions[self.current_q_index]
        return None

    def build_exam_payload(
        self,
        fallback_langs: Optional[Dict[str, str]] = None,
        fallback_skills: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """ساخت Payload کامل و استاندارد ۵ سطحی برای ارسال به ورکر ارزیاب هوش مصنوعی."""
        langs, skills = self.last_exam_selection
        if not langs and not skills:
            langs = dict(fallback_langs or {})
            skills = dict(fallback_skills or {})

        responses_list: List[Dict[str, Any]] = []
        for idx, q in enumerate(self.exam_questions):
            ans = self.user_answers.get(idx)
            selected_option_text = ""
            if (
                q["type"] in ("mcq", "bug_trap", "bug_hunt")
                and isinstance(ans, int)
                and 0 <= ans < len(q.get("options", []))
            ):
                selected_option_text = q["options"][ans]

            target_lvl = normalize_tier_key(q.get("target_level") or q.get("difficulty") or "intermediate")
            sub_diff = str(q.get("sub_difficulty", "medium")).lower()
            weight_val = float(q.get("weight", SUB_DIFFICULTY_META.get(sub_diff, ("", 1.5, ""))[1]) or 1.5)

            responses_list.append({
                "id": q["id"],
                "category": q.get("category") or DISPLAY_ID_TO_JSON_KEY.get(q["topic"], q["topic"].lower()),
                "topic": q["topic"],
                "sub_topic": q.get("sub_topic", ""),
                "target_level": target_lvl,
                "difficulty": target_lvl,
                "sub_difficulty": sub_diff,
                "weight": weight_val,
                "type": q["type"],
                "prompt": q["prompt"],
                "code": q.get("code", ""),
                "options": q.get("options", []),
                "correct_option": q.get("correct_option"),
                "correct_answer": q.get("correct_answer", ""),
                "user_answer": ans,
                "user_answer_text": selected_option_text if selected_option_text else str(ans or ""),
                "ai_rubric": q.get("ai_rubric", ""),
            })

        all_target_levels = list(langs.values()) + list(skills.values())
        primary_target_level = normalize_tier_key(all_target_levels[0] if all_target_levels else "intermediate")

        return {
            "assessment_version": "5-tier-isolated-v2",
            "target_level": primary_target_level,
            "selected_languages": langs,
            "selected_skills": skills,
            "total_questions": len(responses_list),
            "responses": responses_list,
        }

    # ---------------------------------------------------------------
    # ج) ذخیره، ادغام و بازیابی کارنامه از SQLite (با ایمپورت تنبل storage)
    # ---------------------------------------------------------------

    @staticmethod
    def save_profile_to_storage(profile_data: dict) -> None:
        try:
            from data import storage
            if hasattr(storage, "save_skill_profile"):
                storage.save_skill_profile(profile_data)
            else:
                storage.set_setting("user_skill_profile", json.dumps(profile_data, ensure_ascii=False))
        except Exception:
            traceback.print_exc()

    @staticmethod
    def load_profile_from_storage() -> Optional[dict]:
        try:
            from data import storage
            if hasattr(storage, "get_skill_profile"):
                prof = storage.get_skill_profile()
                if isinstance(prof, dict) and prof:
                    return prof
            raw_json = storage.get_setting("user_skill_profile", "")
            if raw_json:
                parsed = json.loads(raw_json)
                if isinstance(parsed, dict) and parsed:
                    return parsed
        except Exception:
            pass
        return None

    def finalize_and_persist_profile(
        self,
        profile_data: dict,
        fallback_langs: Optional[Dict[str, str]] = None,
        fallback_skills: Optional[Dict[str, str]] = None,
    ) -> dict:
        """تکمیل فیلدهای ۵ سطحی، ذخیره در SQLite، بازخوانی نسخه ادغام‌شده و ثبت روی موتور."""
        payload = self.build_exam_payload(fallback_langs, fallback_skills)
        ensured = ensure_five_tier_fields(profile_data, payload)
        self.save_profile_to_storage(ensured)

        merged = self.load_profile_from_storage()
        if isinstance(merged, dict) and merged:
            merged["tested_languages"] = ensured.get("tested_languages", list(payload["selected_languages"].keys()))
            merged["tested_skills"] = ensured.get("tested_skills", list(payload["selected_skills"].keys()))
            self.current_profile = merged
        else:
            self.current_profile = ensured

        return self.current_profile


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
]