"""
لایه مدیریت داده‌ها (Data Layer) - ریپازیتوری پروفایل مهارتی آزمون تعیین سطح (مسیر: data/repositories/assessments_repo.py)

مسئولیت‌ها:
۱. استانداردسازی، ارتقای خودکار کارنامه‌های قدیمی ۳ سطحی به ساختار ۵ سطحی و ادغام هوشمند (Merge)
   نتایج نوبت‌های مختلف آزمون تعیین سطح جهت حفظ تاریخچه تمام زبان‌ها و مهارت‌ها.
۲. ذخیره، بازیابی، بررسی وجود و پاک‌سازی پروفایل مهارتی در جدول `settings` SQLite
   (`save_skill_profile`، `get_skill_profile`، `has_skill_profile`، `clear_skill_profile`).
۳. مدیریت ماندگار کلید کنترل ارسال نتایج آزمون در چت‌ها (`use_skill_profile_in_chat`).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from data.repositories.connection import _get_connection
from data.repositories.settings_repo import get_setting, set_setting


# کلید استاندارد تنظیم وضعیت ارسال نتایج آزمون به مدل در چت‌ها ("1" روشن / "0" خاموش)
USE_SKILL_PROFILE_SETTING_KEY: str = "use_skill_profile_in_chat"

_FIVE_TIER_VALID_KEYS = ("novice", "beginner", "intermediate", "advanced", "expert")

_FIVE_TIER_FA_LABELS: Dict[str, str] = {
    "novice": "تازه‌کار",
    "beginner": "مبتدی",
    "intermediate": "متوسط",
    "advanced": "پیشرفته",
    "expert": "متخصص",
}

_CATEGORY_CANONICAL_ALIASES: Dict[str, str] = {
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
    "جاوااسکریپت": "javascript",
    "جاوا اسکریپت": "javascript",
    "java": "java",
    "جاوا": "java",
    "html": "html_css",
    "css": "html_css",
    "html/css": "html_css",
    "html / css": "html_css",
    "html & css": "html_css",
    "html-css": "html_css",
    "html_css": "html_css",
    "rust": "rust",
    "rs": "rust",
    "راست": "rust",
    "git": "git",
    "گیت": "git",
    "github": "github",
    "gh": "github",
    "گیت‌هاب": "github",
    "گیتهاب": "github",
    "docker": "docker",
    "داکر": "docker",
}

_CANONICAL_DISPLAY_NAMES: Dict[str, str] = {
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


# ===================================================================
# ۱. توابع کمکی نرمال‌سازی، ارتقا و ادغام تجمیعی پروفایل ۵ سطحی
# ===================================================================

def _canonical_category_key(raw_name: Any, raw_category: Any = None) -> str:
    """
    تبدیل نام زبان یا مهارت به کلید یکتا و استاندارد برای جلوگیری از ایجاد رکوردهای تکراری
    هنگام ادغام نتایج نوبت‌های مختلف آزمون (مثلاً ادغام 'HTML / CSS' با 'HTML' یا 'html_css').
    """
    for candidate in (raw_category, raw_name):
        if candidate is None:
            continue
        cleaned = str(candidate).strip().lower()
        if not cleaned:
            continue
        if cleaned in _CATEGORY_CANONICAL_ALIASES:
            return _CATEGORY_CANONICAL_ALIASES[cleaned]
    return str(raw_name or raw_category or "").strip().lower()


def _normalize_storage_tier_key(raw_level: Any, fallback_score: Optional[float] = None) -> str:
    """
    تبدیل ایمن نام سطح (انگلیسی یا فارسی، ۵ سطحی جدید یا ۳ سطحی قدیمی) به کلید استاندارد ۵ سطحی.
    در صورت ابهام، از امتیاز عددی (`fallback_score`) برای تعیین دقیق سطح استفاده می‌کند.
    """
    if raw_level:
        val = str(raw_level).strip().lower()
        if val in _FIVE_TIER_VALID_KEYS:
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
        for fa_k, en_v in fa_map.items():
            if fa_k in val:
                return en_v

    if fallback_score is not None:
        try:
            sc = float(fallback_score)
            if sc >= 85:
                return "expert"
            if sc >= 70:
                return "advanced"
            if sc >= 50:
                return "intermediate"
            if sc >= 30:
                return "beginner"
            return "novice"
        except (ValueError, TypeError):
            pass

    return "intermediate"


def _compute_storage_tier_recommendation(score: float, target_tier: str) -> str:
    """محاسبه وضعیت صعود/تثبیت/نزول (promote بالای ۸۵، demote زیر ۳۰، stay بین ۳۰ تا ۸۵)."""
    norm_tier = _normalize_storage_tier_key(target_tier, score)
    if score > 85 and norm_tier != "expert":
        return "promote"
    if score < 30 and norm_tier != "novice":
        return "demote"
    return "stay"


def _get_storage_adjacent_tier(target_tier: str, rec: str) -> str:
    """محاسبه کلید سطح بعدی/قبلی بر اساس وضعیت promote یا demote."""
    norm_tier = _normalize_storage_tier_key(target_tier)
    idx = _FIVE_TIER_VALID_KEYS.index(norm_tier)
    rec_clean = str(rec or "stay").strip().lower()
    if rec_clean == "promote" and idx < len(_FIVE_TIER_VALID_KEYS) - 1:
        return _FIVE_TIER_VALID_KEYS[idx + 1]
    if rec_clean == "demote" and idx > 0:
        return _FIVE_TIER_VALID_KEYS[idx - 1]
    return norm_tier


def _normalize_score_item(
    item: Dict[str, Any],
    default_score: int,
    default_tier: str,
    default_evaluated_at: str,
) -> Optional[Dict[str, Any]]:
    """استانداردسازی یک رکورد زبان یا مهارت همراه با حفظ کامل فیلدهای وزنی و زمان ارزیابی."""
    if not isinstance(item, dict) or not (item.get("name") or item.get("category")):
        return None

    canon_key = _canonical_category_key(item.get("name"), item.get("category"))
    display_name = _CANONICAL_DISPLAY_NAMES.get(canon_key, str(item.get("name") or canon_key))

    try:
        sc = int(round(float(item.get("score", default_score))))
    except (ValueError, TypeError):
        sc = default_score
    sc = max(0, min(100, sc))

    item_tier = _normalize_storage_tier_key(
        item.get("target_level") or item.get("claimed") or item.get("verified_level") or default_tier,
        fallback_score=sc,
    )
    item_tier_fa = _FIVE_TIER_FA_LABELS.get(item_tier, "متوسط")
    item_rec = str(item.get("tier_recommendation", "")).strip().lower()
    if item_rec not in ("promote", "stay", "demote"):
        item_rec = _compute_storage_tier_recommendation(sc, item_tier)

    rec_next = str(item.get("recommended_level") or "").strip().lower()
    if rec_next not in _FIVE_TIER_VALID_KEYS:
        rec_next = _get_storage_adjacent_tier(item_tier, item_rec)

    normalized: Dict[str, Any] = {
        "name": display_name,
        "category": canon_key,
        "target_level": item_tier,
        "claimed": str(item.get("claimed") or item_tier_fa),
        "score": sc,
        "verified_level": str(item.get("verified_level") or item_tier_fa),
        "tier_recommendation": item_rec,
        "recommended_level": rec_next,
        "evaluated_at": str(item.get("evaluated_at") or default_evaluated_at),
    }

    # حفظ امتیاز خام وزنی در صورت وجود (مثلاً 13.5 از 15.0 یا 6.0 از 7.5)
    for raw_k in ("raw_earned", "raw_max"):
        if raw_k in item and item[raw_k] is not None:
            try:
                normalized[raw_k] = round(float(item[raw_k]), 2)
            except (ValueError, TypeError):
                pass

    return normalized


def _upgrade_and_normalize_skill_profile(raw_profile: Dict[str, Any]) -> Dict[str, Any]:
    """
    استانداردسازی ساختار پروفایل مهارتی ۵ سطحی و تضمین سازگاری معکوس (Backward Compatibility)
    با کارنامه‌های قدیمی ۳ سطحی ذخیره‌شده در SQLite.
    """
    if not isinstance(raw_profile, dict) or not raw_profile:
        return {}

    profile = dict(raw_profile)

    if not profile.get("evaluated_at"):
        profile["evaluated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    eval_ts = str(profile["evaluated_at"])

    try:
        overall_score = int(round(float(profile.get("overall_score", 70))))
    except (ValueError, TypeError):
        overall_score = 70
    overall_score = max(0, min(100, overall_score))
    profile["overall_score"] = overall_score

    target_tier = _normalize_storage_tier_key(
        profile.get("target_level") or profile.get("overall_level"),
        fallback_score=overall_score,
    )
    profile["target_level"] = target_tier
    profile["overall_level"] = str(profile.get("overall_level") or _FIVE_TIER_FA_LABELS.get(target_tier, "متوسط"))

    raw_rec = str(profile.get("tier_recommendation", "")).strip().lower()
    if raw_rec not in ("promote", "stay", "demote"):
        raw_rec = _compute_storage_tier_recommendation(overall_score, target_tier)
    profile["tier_recommendation"] = raw_rec

    next_lvl = str(profile.get("recommended_next_level") or "").strip().lower()
    if next_lvl not in _FIVE_TIER_VALID_KEYS:
        next_lvl = _get_storage_adjacent_tier(target_tier, raw_rec)
    profile["recommended_next_level"] = next_lvl

    # استانداردسازی لیست امتیازات زبان‌ها و مهارت‌ها (همراه با حذف تکراری‌های احتمالی با کلید یکسان)
    for list_key in ("language_scores", "skill_scores"):
        raw_items = profile.get(list_key)
        deduped: Dict[str, Dict[str, Any]] = {}
        if isinstance(raw_items, list):
            for item in raw_items:
                norm_item = _normalize_score_item(item, overall_score, target_tier, eval_ts)
                if norm_item is not None:
                    deduped[norm_item["category"]] = norm_item
        profile[list_key] = list(deduped.values())

    # استانداردسازی فهرست دسته‌های آزمون‌داده‌شده در نوبت جاری (برای رندر دقیق بنر تغییر سطح)
    if "tested_languages" in profile and isinstance(profile["tested_languages"], list):
        profile["tested_languages"] = [
            _CANONICAL_DISPLAY_NAMES.get(_canonical_category_key(x), str(x))
            for x in profile["tested_languages"]
            if str(x).strip()
        ]
    else:
        profile["tested_languages"] = [it["name"] for it in profile["language_scores"]]

    if "tested_skills" in profile and isinstance(profile["tested_skills"], list):
        profile["tested_skills"] = [
            _CANONICAL_DISPLAY_NAMES.get(_canonical_category_key(x), str(x))
            for x in profile["tested_skills"]
            if str(x).strip()
        ]
    else:
        profile["tested_skills"] = [it["name"] for it in profile["skill_scores"]]

    profile.setdefault("assessment_version", "5-tier-isolated-v2")
    return profile


def _merge_score_lists(
    existing_items: List[Dict[str, Any]],
    incoming_items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    ادغام تجمیعی لیست نمرات زبان‌ها یا مهارت‌ها:
    - آیتم‌های آزمون‌داده‌شده در نوبت‌های قبلی حفظ می‌شوند.
    - آیتم‌های آزمون‌داده‌شده در نوبت جدید، رکورد قبلی همان زبان/مهارت را به‌روزرسانی کرده
      یا به عنوان دسته جدید به پروفایل کاربر اضافه می‌شوند.
    """
    merged_map: Dict[str, Dict[str, Any]] = {}

    for item in existing_items or []:
        if isinstance(item, dict) and (item.get("category") or item.get("name")):
            c_key = _canonical_category_key(item.get("name"), item.get("category"))
            merged_map[c_key] = dict(item)

    for item in incoming_items or []:
        if isinstance(item, dict) and (item.get("category") or item.get("name")):
            c_key = _canonical_category_key(item.get("name"), item.get("category"))
            merged_map[c_key] = dict(item)

    return list(merged_map.values())


def _merge_skill_profiles(
    existing_profile: Optional[Dict[str, Any]],
    incoming_profile: Dict[str, Any],
) -> Dict[str, Any]:
    """
    ادغام (Merge) نتایج آزمون جدید با پروفایل قبلی ذخیره‌شده در SQLite:
    - چون کاربر در هر نوبت حداکثر ۱ زبان و ۰ تا ۳ مهارت را ارزیابی می‌کند،
      نتایج زبان‌ها و مهارت‌های نوبت‌های پیشین هرگز پاک نمی‌شوند.
    - آمار و بنر وضعیت صعود/نزول مربوط به آخرین آزمون به‌روزرسانی می‌گردد.
    """
    if not existing_profile or not isinstance(existing_profile, dict):
        result = dict(incoming_profile)
        result["latest_language_scores"] = list(incoming_profile.get("language_scores", []))
        result["latest_skill_scores"] = list(incoming_profile.get("skill_scores", []))
        result["exam_history_count"] = int(result.get("exam_history_count", 1) or 1)
        return result

    merged = dict(incoming_profile)

    # ۱. حفظ دقیق نتایج نوبت جاری (برای تفکیک بصری در کارنامه و بنر تغییر سطح)
    merged["latest_language_scores"] = list(incoming_profile.get("language_scores", []))
    merged["latest_skill_scores"] = list(incoming_profile.get("skill_scores", []))

    # ۲. ادغام تجمیعی زبان‌ها و مهارت‌ها با سوابق قبلی SQLite
    merged["language_scores"] = _merge_score_lists(
        existing_profile.get("language_scores", []),
        incoming_profile.get("language_scores", []),
    )
    merged["skill_scores"] = _merge_score_lists(
        existing_profile.get("skill_scores", []),
        incoming_profile.get("skill_scores", []),
    )

    # ۳. ثبت شمارنده تعداد آزمون‌های انجام‌شده و میانگین تجمیعی کل پروفایل
    prev_count = int(existing_profile.get("exam_history_count", 1) or 1)
    merged["exam_history_count"] = prev_count + 1

    all_merged_items = merged["language_scores"] + merged["skill_scores"]
    if all_merged_items:
        avg_all = sum(float(it.get("score", 0)) for it in all_merged_items) / len(all_merged_items)
        merged["cumulative_overall_score"] = int(round(avg_all))
    else:
        merged["cumulative_overall_score"] = merged.get("overall_score", 0)

    # ۴. حفظ لیست دقیق دسته‌های آزمون‌داده‌شده در همین نوبت جاری
    merged["tested_languages"] = list(incoming_profile.get("tested_languages", []))
    merged["tested_skills"] = list(incoming_profile.get("tested_skills", []))

    return merged


# ===================================================================
# ۲. عملیات عمومی ذخیره، بازیابی و تنظیم وضعیت استفاده در چت
# ===================================================================

def save_skill_profile(profile_data: dict, merge_with_existing: bool = True) -> bool:
    """
    ذخیره‌سازی ماندگار و تجمیعی پروفایل مهارتی ۵ سطحی کاربر در پایگاه داده SQLite:
    - در حالت پیش‌فرض (`merge_with_existing=True`)، پروفایل قبلی پاک نمی‌شود؛ بلکه نتایج جدید
      با داده‌های قبلی SQLite ادغام (Merge) می‌گردند.
    - در صورت ثبت اولین کارنامه و نبود کلید `use_skill_profile_in_chat` در دیتابیس،
      مقدار پیش‌فرض `"1"` ثبت می‌شود.
    """
    if not isinstance(profile_data, dict) or not profile_data:
        return False

    try:
        normalized_incoming = _upgrade_and_normalize_skill_profile(profile_data)
        if not normalized_incoming:
            return False

        if merge_with_existing:
            existing = get_skill_profile()
            payload = _merge_skill_profiles(existing, normalized_incoming)
        else:
            payload = normalized_incoming

        serialized = json.dumps(payload, ensure_ascii=False)
        with _get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                ("user_skill_profile", serialized),
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                ("user_skill_profile_updated_at", str(payload["evaluated_at"])),
            )
            # ثبت مقدار پیش‌فرض "1" فقط اگر کاربر قبلاً کلید use_skill_profile_in_chat را تعیین نکرده باشد
            cursor = conn.execute(
                "SELECT value FROM settings WHERE key = ?",
                (USE_SKILL_PROFILE_SETTING_KEY,),
            )
            if cursor.fetchone() is None:
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?)",
                    (USE_SKILL_PROFILE_SETTING_KEY, "1"),
                )
        return True
    except (sqlite3.Error, TypeError, ValueError):
        return False


def get_skill_profile() -> Optional[dict]:
    """
    واکشی آخرین پروفایل مهارتی تجمیعی ذخیره‌شده کاربر از پایگاه داده SQLite.
    اگر کارنامه ذخیره‌شده مربوط به نسخه قدیمی سه‌سطحی باشد، به صورت خودکار و بدون بروز خطا
    به ساختار استاندارد ۵ سطحی ارتقا یافته و بازگردانده می‌شود.
    """
    raw_value = get_setting("user_skill_profile", "").strip()
    if not raw_value:
        return None

    try:
        parsed = json.loads(raw_value)
        if isinstance(parsed, dict) and parsed:
            if not parsed.get("evaluated_at"):
                saved_time = get_setting("user_skill_profile_updated_at", "").strip()
                if saved_time:
                    parsed["evaluated_at"] = saved_time
            return _upgrade_and_normalize_skill_profile(parsed)
    except (json.JSONDecodeError, TypeError):
        pass
    return None


def has_skill_profile() -> bool:
    """بررسی سریع وجود کارنامه معتبر آزمون تعیین سطح در پایگاه داده SQLite."""
    return get_skill_profile() is not None


def get_use_skill_profile_in_chat(require_profile: bool = True) -> bool:
    """
    بازیابی وضعیت روشن/خاموش بودن ارسال نتایج آزمون تعیین سطح به مدل در چت‌ها از جدول settings:
    - از کلید `use_skill_profile_in_chat` با مقادیر `"1"` (روشن) و `"0"` (خاموش) استفاده می‌کند.
    - اگر کارنامه‌ای ثبت نشده باشد و `require_profile=True` باشد، همواره `False` برمی‌گرداند.
    """
    profile_exists = has_skill_profile()
    if require_profile and not profile_exists:
        return False

    raw_pref = get_setting(USE_SKILL_PROFILE_SETTING_KEY, "").strip().lower()
    if raw_pref in ("0", "false", "no", "off"):
        return False
    if raw_pref in ("1", "true", "yes", "on"):
        return True

    return profile_exists


def set_use_skill_profile_in_chat(enabled: bool) -> None:
    """
    ذخیره ماندگار انتخاب کاربر برای ارسال یا عدم ارسال نتایج آزمون به مدل در جدول settings SQLite
    تحت کلید `use_skill_profile_in_chat` با مقادیر استاندارد `"1"` (روشن) و `"0"` (خاموش).
    """
    set_setting(USE_SKILL_PROFILE_SETTING_KEY, "1" if enabled else "0")


def clear_skill_profile() -> None:
    """حذف پروفایل مهارتی ذخیره‌شده و بازنشانی وضعیت ارسال آن در دیتابیس."""
    try:
        with _get_connection() as conn:
            conn.execute(
                "DELETE FROM settings WHERE key IN ('user_skill_profile', 'user_skill_profile_updated_at', ?)",
                (USE_SKILL_PROFILE_SETTING_KEY,),
            )
    except sqlite3.Error:
        pass


__all__ = [
    "USE_SKILL_PROFILE_SETTING_KEY",
    "_FIVE_TIER_VALID_KEYS",
    "_FIVE_TIER_FA_LABELS",
    "_CATEGORY_CANONICAL_ALIASES",
    "_CANONICAL_DISPLAY_NAMES",
    "_canonical_category_key",
    "_normalize_storage_tier_key",
    "_compute_storage_tier_recommendation",
    "_get_storage_adjacent_tier",
    "_normalize_score_item",
    "_upgrade_and_normalize_skill_profile",
    "_merge_score_lists",
    "_merge_skill_profiles",
    "save_skill_profile",
    "get_skill_profile",
    "has_skill_profile",
    "get_use_skill_profile_in_chat",
    "set_use_skill_profile_in_chat",
    "clear_skill_profile",
]