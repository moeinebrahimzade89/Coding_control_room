"""
لایه هسته و منطق برنامه (Core Layer) - موتور ارزیاب آزمون تعیین سطح ۵ سطحی
(مسیر: core/api/assessment_evaluator.py)

مسئولیت‌ها (کاملاً بدون وابستگی به PySide6 و متصل به منبع واحد حقیقت در data/question_bank.py):
۱. اعتبارسنجی قطعی ظرفیت آزمون (۰-۱ زبان، ۰-۳ مهارت، سقف ۲۵ سوال) و نرمال‌سازی Payload
   (`validate_and_normalize_exam_payload`) بر پایه `data.question_bank`.
۲. فشرده‌سازی هوشمند Payload آزمون پیش از ارسال به مدل ارزیاب (`_build_compressed_evaluator_payload`).
۳. فراخوانی مدل ارزیاب با دمای پایین (0.2) و Fallback خودکار میان سرور اصلی و Groq (`evaluate_skill_assessment`).
۴. پارس ایمن خروجی مدل از طریق `safe_parse_json_block` و راستی‌آزمایی ریاضی پس از دریافت پاسخ
   با `data.question_bank.compute_deterministic_score` جهت تضمین ۱۰۰٪ یکپارچگی امتیاز و آستانه صعود/نزول.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from core.api.errors import mask_sensitive_text
from core.api.models_registry import get_groq_model_name, resolve_model_id
from core.api.providers import get_groq_client, get_main_client
from core.api.stream_parser import safe_parse_json_block
from core.prompts import ASSESSMENT_EVALUATOR_PROMPT
from data.question_bank import (
    ALL_CATEGORIES,
    CATEGORY_DISPLAY_NAMES,
    DEMOTE_THRESHOLD,
    FIVE_TIER_FA_LABELS,
    LANGUAGE_CATEGORIES,
    MAX_LANGUAGES_PER_EXAM,
    MAX_RAW_SCORE_PER_LANGUAGE,
    MAX_RAW_SCORE_PER_SKILL,
    MAX_SKILLS_PER_EXAM,
    MAX_TOTAL_QUESTIONS_PER_EXAM,
    MAX_TOTAL_RAW_SCORE_PER_EXAM,
    OBJECTIVE_QUESTION_TYPES,
    PROMOTE_THRESHOLD,
    QUESTIONS_PER_LANGUAGE,
    QUESTIONS_PER_SKILL,
    SKILL_CATEGORIES,
    SUB_DIFFICULTY_WEIGHTS,
    VALID_LEVELS,
    canonical_category_key,
    compute_deterministic_score,
    compute_tier_recommendation,
    get_adjacent_level,
    normalize_category,
    normalize_level,
    validate_exam_selection,
)


# ===================================================================
# ۱. نام‌های معادل سازگار با Facade (`core/api_client.py` و `core/api/__init__.py`)
#    تمامی مقادیر مستقیماً از منبع واحد حقیقت (`data/question_bank.py`) تامین می‌شوند.
# ===================================================================

VALID_ASSESSMENT_TIERS: Tuple[str, ...] = VALID_LEVELS
_LANGUAGE_CATEGORY_KEYS: Tuple[str, ...] = LANGUAGE_CATEGORIES
_SKILL_CATEGORY_KEYS: Tuple[str, ...] = SKILL_CATEGORIES
_CATEGORY_TO_DISPLAY_NAME: Dict[str, str] = CATEGORY_DISPLAY_NAMES
_CLAIM_FA_MAP: Dict[str, str] = FIVE_TIER_FA_LABELS
_SUB_DIFF_WEIGHT_FALLBACK: Dict[str, float] = SUB_DIFFICULTY_WEIGHTS


# ===================================================================
# ۲. توابع Wrapper سبک روی SSOT، اعتبارسنجی ظرفیت و فشرده‌سازی Payload
# ===================================================================

def _normalize_category_key(raw_name: Any, raw_category: Any = None) -> str:
    """تبدیل نام نمایشی یا کلید زبان/مهارت به کلید استاندارد ۱۰ گانه از طریق `data.question_bank`."""
    return canonical_category_key(raw_name, raw_category)


def _normalize_tier_key(
    raw_level: Any,
    default_tier: str = "intermediate",
    fallback_score: Optional[float] = None,
) -> str:
    """نرمال‌سازی نام انگلیسی/فارسی سطح به یکی از ۵ کلید استاندارد از طریق `data.question_bank`."""
    return normalize_level(raw_level, default=default_tier, fallback_score=fallback_score)


def _compute_tier_recommendation(score: float, target_level: str) -> str:
    """محاسبه قطعی قانون آستانه صعود و نزول (`promote` / `stay` / `demote`) از طریق `data.question_bank`."""
    return compute_tier_recommendation(score, target_level)


def _get_adjacent_tier(current_tier: str, recommendation: str) -> str:
    """یافتن کلید سطح بعدی/قبلی بر اساس پیشنهاد promote/demote (در حالت stay همان سطح برگردانده می‌شود)."""
    return get_adjacent_level(current_tier, recommendation) or normalize_level(current_tier)


def _unify_question_type(raw_type: Any) -> str:
    """یکسان‌سازی نوع سوال (پشتیبانی کامل از mcq، bug_trap، code_output و short_answer)."""
    q_type = str(raw_type or "mcq").strip().lower()
    if q_type in ("multiple_choice", "choice"):
        return "mcq"
    if q_type in ("bug_trap", "bug_hunt", "bug", "bughunt", "code_bug", "debug"):
        return "bug_trap"
    if q_type in ("code_output", "output", "trace"):
        return "code_output"
    if q_type in ("short_answer", "short", "descriptive", "open", "text", "essay"):
        return "short_answer"
    return "mcq"


def validate_and_normalize_exam_payload(exam_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    اعتبارسنجی قطعی قوانین ظرفیت آزمون (حداکثر ۱ زبان، حداکثر ۳ مهارت، سقف ۲۵ سوال)
    بر پایه `data.question_bank.validate_exam_selection` و نرمال‌سازی کامل ساختار Payload
    پیش از ارسال به مدل ارزیاب.
    """
    if not isinstance(exam_payload, dict):
        raise ValueError("ساختار داده‌های آزمون نامعتبر است.")

    raw_responses = exam_payload.get("responses")
    if not isinstance(raw_responses, list) or len(raw_responses) == 0:
        raise ValueError("لیست پاسخ‌های آزمون خالی است و امکان ارزیابی وجود ندارد.")

    if len(raw_responses) > MAX_TOTAL_QUESTIONS_PER_EXAM:
        raise ValueError(
            f"تعداد کل سوالات ارسالی ({len(raw_responses)}) از سقف مجاز آزمون "
            f"({MAX_TOTAL_QUESTIONS_PER_EXAM} سوال) بیشتر است."
        )

    raw_sel_langs = exam_payload.get("selected_languages") or {}
    raw_sel_skills = exam_payload.get("selected_skills") or {}

    declared_lang_keys: List[str] = (
        list(raw_sel_langs.keys()) if isinstance(raw_sel_langs, dict) else list(raw_sel_langs)
    )
    declared_skill_keys: List[str] = (
        list(raw_sel_skills.keys()) if isinstance(raw_sel_skills, dict) else list(raw_sel_skills)
    )

    claimed_levels_by_cat: Dict[str, str] = {}
    if isinstance(raw_sel_langs, dict):
        for k, v in raw_sel_langs.items():
            ck = normalize_category(k)
            if ck:
                claimed_levels_by_cat[ck] = normalize_level(v)
    if isinstance(raw_sel_skills, dict):
        for k, v in raw_sel_skills.items():
            ck = normalize_category(k)
            if ck:
                claimed_levels_by_cat[ck] = normalize_level(v)

    inferred_langs: List[str] = []
    inferred_skills: List[str] = []
    per_cat_counts: Dict[str, int] = {}
    normalized_responses: List[Dict[str, Any]] = []

    for idx, q in enumerate(raw_responses):
        if not isinstance(q, dict):
            continue

        # اولویت تشخیص دسته با کلید استاندارد category (نه عنوان فارسی topic)
        cat_key = canonical_category_key(q.get("topic"), q.get("category"))
        if cat_key not in ALL_CATEGORIES:
            alt_cat = normalize_category(q.get("topic") or "")
            if alt_cat in ALL_CATEGORIES:
                cat_key = alt_cat
            else:
                raw_label = q.get("category") or q.get("topic") or ""
                raise ValueError(
                    f"دسته‌بندی سوال شماره {idx + 1} («{raw_label}») در فهرست استاندارد سیستم معتبر نیست."
                )

        if cat_key in LANGUAGE_CATEGORIES and cat_key not in inferred_langs:
            inferred_langs.append(cat_key)
        elif cat_key in SKILL_CATEGORIES and cat_key not in inferred_skills:
            inferred_skills.append(cat_key)

        per_cat_counts[cat_key] = per_cat_counts.get(cat_key, 0) + 1

        display_topic = CATEGORY_DISPLAY_NAMES.get(cat_key, str(q.get("topic") or cat_key))
        target_lvl = normalize_level(
            q.get("target_level")
            or q.get("difficulty")
            or claimed_levels_by_cat.get(cat_key)
            or exam_payload.get("target_level")
        )
        claimed_levels_by_cat.setdefault(cat_key, target_lvl)

        sub_diff = str(q.get("sub_difficulty") or "medium").strip().lower()
        if sub_diff not in SUB_DIFFICULTY_WEIGHTS:
            sub_diff = "medium"

        default_w = SUB_DIFFICULTY_WEIGHTS[sub_diff]
        try:
            weight = float(q.get("weight", default_w) or default_w)
        except (ValueError, TypeError):
            weight = default_w
        if weight <= 0:
            weight = default_w

        q_type = _unify_question_type(q.get("type"))
        options = q.get("options") if isinstance(q.get("options"), list) else []
        options_str = [str(o) for o in options]

        user_ans = q.get("user_answer")
        user_ans_text = str(q.get("user_answer_text") or "").strip()
        if not user_ans_text:
            if q_type in OBJECTIVE_QUESTION_TYPES and isinstance(user_ans, int) and 0 <= user_ans < len(options_str):
                user_ans_text = options_str[user_ans]
            elif user_ans is not None:
                user_ans_text = str(user_ans).strip()

        correct_answer = str(q.get("correct_answer") or "").strip()
        correct_option = q.get("correct_option")
        if options_str:
            if not correct_answer and isinstance(correct_option, int) and 0 <= correct_option < len(options_str):
                correct_answer = options_str[correct_option]
            elif correct_answer and correct_option is None and correct_answer in options_str:
                correct_option = options_str.index(correct_answer)

        normalized_responses.append({
            "id": str(q.get("id") or f"{cat_key}_{target_lvl}_q_{idx + 1}"),
            "category": cat_key,
            "topic": display_topic,
            "sub_topic": str(q.get("sub_topic") or "").strip(),
            "target_level": target_lvl,
            "sub_difficulty": sub_diff,
            "weight": weight,
            "type": q_type,
            "prompt": str(q.get("prompt") or q.get("question") or "").strip(),
            "code": str(q.get("code") or "").strip(),
            "options": options_str,
            "correct_option": correct_option,
            "correct_answer": correct_answer,
            "user_answer": user_ans,
            "user_answer_text": user_ans_text,
            "ai_rubric": str(q.get("ai_rubric") or "").strip(),
        })

    # اعتبارسنجی قطعی ظرفیت (۰-۱ زبان، ۰-۳ مهارت، حداقل ۱ دسته) از منبع واحد حقیقت
    all_langs_to_check = list(dict.fromkeys(declared_lang_keys + inferred_langs))
    all_skills_to_check = list(dict.fromkeys(declared_skill_keys + inferred_skills))
    valid_lang_cats, valid_skill_cats = validate_exam_selection(
        all_langs_to_check, all_skills_to_check
    )

    for cat_key, q_count in per_cat_counts.items():
        if cat_key in LANGUAGE_CATEGORIES and q_count > QUESTIONS_PER_LANGUAGE:
            disp = CATEGORY_DISPLAY_NAMES.get(cat_key, cat_key)
            raise ValueError(
                f"تعداد سوالات زبان {disp} ({q_count} سوال) بیش از سهمیه استاندارد ({QUESTIONS_PER_LANGUAGE} سوال) است."
            )
        if cat_key in SKILL_CATEGORIES and q_count > QUESTIONS_PER_SKILL:
            disp = CATEGORY_DISPLAY_NAMES.get(cat_key, cat_key)
            raise ValueError(
                f"تعداد سوالات مهارت {disp} ({q_count} سوال) بیش از سهمیه استاندارد ({QUESTIONS_PER_SKILL} سوال) است."
            )

    selected_langs_display: Dict[str, str] = {
        CATEGORY_DISPLAY_NAMES.get(c_key, c_key): claimed_levels_by_cat.get(c_key, "intermediate")
        for c_key in valid_lang_cats[:MAX_LANGUAGES_PER_EXAM]
    }
    selected_skills_display: Dict[str, str] = {
        CATEGORY_DISPLAY_NAMES.get(c_key, c_key): claimed_levels_by_cat.get(c_key, "intermediate")
        for c_key in valid_skill_cats[:MAX_SKILLS_PER_EXAM]
    }

    all_targets = list(selected_langs_display.values()) + list(selected_skills_display.values())
    primary_target = normalize_level(
        exam_payload.get("target_level") or (all_targets[0] if all_targets else "intermediate")
    )

    return {
        "assessment_version": "5-tier-isolated-v2",
        "target_level": primary_target,
        "selected_languages": selected_langs_display,
        "selected_skills": selected_skills_display,
        "tested_language_keys": valid_lang_cats[:MAX_LANGUAGES_PER_EXAM],
        "tested_skill_keys": valid_skill_cats[:MAX_SKILLS_PER_EXAM],
        "tested_languages": list(selected_langs_display.keys()),
        "tested_skills": list(selected_skills_display.keys()),
        "total_questions": len(normalized_responses),
        "responses": normalized_responses[:MAX_TOTAL_QUESTIONS_PER_EXAM],
    }


def _run_python_deterministic_score(
    responses: List[Dict[str, Any]],
    short_answer_ai_scores: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    تفویض مستقیم محاسبه قطعی امتیاز وزنی به `data.question_bank.compute_deterministic_score`
    (حذف کامل تکرار الگوریتم امتیازدهی و یکسان‌سازی ۱۰۰٪ فرمول تخمین پاسخ کوتاه).
    """
    return compute_deterministic_score(
        responses,
        short_answer_ai_scores=short_answer_ai_scores,
    )


def _build_compressed_evaluator_payload(normalized_payload: Dict[str, Any]) -> Dict[str, Any]:
    """فشرده‌سازی هوشمند Payload آزمون (تا سقف ۲۵ سوال) پیش از ارسال به مدل ارزیاب."""
    responses = normalized_payload["responses"]
    pre_det = _run_python_deterministic_score(responses, short_answer_ai_scores={})

    objective_compact: List[Dict[str, Any]] = []
    short_answers_full: List[Dict[str, Any]] = []

    for q in responses:
        q_type = q["type"]
        if q_type in OBJECTIVE_QUESTION_TYPES:
            correct_txt = q.get("correct_answer", "")
            user_txt = q.get("user_answer_text", "")
            is_correct = False
            if correct_txt and user_txt:
                is_correct = user_txt == correct_txt
            elif q.get("correct_option") is not None and q.get("user_answer") == q.get("correct_option"):
                is_correct = True

            compact_item: Dict[str, Any] = {
                "id": q["id"],
                "category": q["category"],
                "topic": q["topic"],
                "target_level": q["target_level"],
                "type": q_type,
                "sub_difficulty": q["sub_difficulty"],
                "weight": q["weight"],
                "is_correct": is_correct,
                "earned_weight": q["weight"] if is_correct else 0.0,
            }
            if q.get("sub_topic"):
                compact_item["sub_topic"] = q["sub_topic"]
            else:
                compact_item["prompt_brief"] = q["prompt"][:110]
            objective_compact.append(compact_item)
        else:
            short_entry: Dict[str, Any] = {
                "id": q["id"],
                "category": q["category"],
                "topic": q["topic"],
                "target_level": q["target_level"],
                "sub_difficulty": q["sub_difficulty"],
                "weight": q["weight"],
                "prompt": q["prompt"],
                "user_answer_text": q.get("user_answer_text", ""),
                "ai_rubric": q.get("ai_rubric", ""),
            }
            if q.get("code"):
                short_entry["code"] = q["code"]
            short_answers_full.append(short_entry)

    return {
        "assessment_version": normalized_payload["assessment_version"],
        "target_level": normalized_payload["target_level"],
        "selected_languages": normalized_payload["selected_languages"],
        "selected_skills": normalized_payload["selected_skills"],
        "total_questions": normalized_payload["total_questions"],
        "python_objective_summary": pre_det.get("categories", {}),
        "objective_questions_summary": objective_compact,
        "short_answer_questions": short_answers_full,
    }


def _extract_short_answer_scores_from_ai(
    parsed_json: Dict[str, Any],
    normalized_payload: Dict[str, Any],
) -> Dict[str, float]:
    """
    استخراج ضرایب تصحیح سوالات تشریحی (0.0 تا 1.0) از خروجی JSON مدل ارزیاب.
    برای سوالاتی که مدل ضریب صریح یا نمره دسته برنگردانده باشد، کلید آن‌ها در خروجی درج نمی‌شود
    تا فرمول یکپارچه `data.question_bank.compute_deterministic_score` اعمال گردد.
    """
    short_qs = [q for q in normalized_payload["responses"] if q["type"] == "short_answer"]
    if not short_qs:
        return {}

    extracted: Dict[str, float] = {}
    raw_map = parsed_json.get("short_answer_scores")
    if isinstance(raw_map, dict):
        for k, v in raw_map.items():
            try:
                val = float(v)
                if val > 1.0:
                    val = val / 100.0
                extracted[str(k)] = max(0.0, min(1.0, val))
            except (ValueError, TypeError):
                continue

    missing_qs = [q for q in short_qs if q["id"] not in extracted]
    if missing_qs:
        ai_cat_scores: Dict[str, float] = {}
        for list_key in ("language_scores", "skill_scores"):
            items = parsed_json.get(list_key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("name") and "score" in item:
                        ck = canonical_category_key(item.get("name"), item.get("category"))
                        try:
                            ai_cat_scores[ck] = max(0.0, min(100.0, float(item["score"])))
                        except (ValueError, TypeError):
                            pass

        pre_det = _run_python_deterministic_score(normalized_payload["responses"], short_answer_ai_scores={})
        pre_cats = pre_det.get("categories", {})

        for q in missing_qs:
            cat = q["category"]
            ans_txt = str(q.get("user_answer_text") or "").strip()
            if not ans_txt:
                extracted[q["id"]] = 0.0
                continue

            if cat in ai_cat_scores and cat in pre_cats:
                cat_info = pre_cats[cat]
                raw_max = float(cat_info.get("raw_max", 0.0))
                obj_earned = float(cat_info.get("objective_earned", 0.0))
                subj_max = float(cat_info.get("subjective_max", 0.0))
                if raw_max > 0 and subj_max > 0:
                    target_total_earned = (ai_cat_scores[cat] / 100.0) * raw_max
                    inferred_subj_earned = max(0.0, min(subj_max, target_total_earned - obj_earned))
                    extracted[q["id"]] = round(inferred_subj_earned / subj_max, 3)

    return extracted


def _finalize_profile_with_deterministic_math(
    parsed_json: Dict[str, Any],
    normalized_payload: Dict[str, Any],
) -> Dict[str, Any]:
    """راستی‌آزمایی ریاضی پس از پاسخ مدل از طریق `data.question_bank` و ساخت دیکشنری نهایی کارنامه."""
    short_scores = _extract_short_answer_scores_from_ai(parsed_json, normalized_payload)
    det_result = _run_python_deterministic_score(
        normalized_payload["responses"],
        short_answer_ai_scores=short_scores,
    )

    overall_score = max(0, min(100, int(round(float(det_result.get("overall_score", 0.0))))))
    det_cats: Dict[str, Dict[str, Any]] = det_result.get("categories", {})

    primary_target_tier = normalized_payload["target_level"]
    primary_tier_fa = FIVE_TIER_FA_LABELS.get(primary_target_tier, "متوسط")

    tier_recommendation = compute_tier_recommendation(overall_score, primary_target_tier)
    recommended_next_level = _get_adjacent_tier(primary_target_tier, tier_recommendation)

    default_radar = {
        "تسلط سینتکس و مفاهیم": overall_score,
        "حل مسئله و الگوریتم": max(15, min(100, overall_score - 3)),
        "دیباگ و شکار باگ": max(15, min(100, overall_score - 4)),
        "معماری و استاندارد کد": max(15, min(100, overall_score - 2)),
        "ابزارها و عملیات (DevOps/Git)": max(15, min(100, overall_score)),
    }
    raw_radar = parsed_json.get("radar_metrics")
    radar_metrics: Dict[str, int] = {}
    if isinstance(raw_radar, dict) and len(raw_radar) >= 3:
        for k, v in raw_radar.items():
            try:
                radar_metrics[str(k)] = max(0, min(100, int(round(float(v)))))
            except (ValueError, TypeError):
                radar_metrics[str(k)] = overall_score
    else:
        radar_metrics = default_radar

    language_scores: List[Dict[str, Any]] = []
    for cat_key in normalized_payload["tested_language_keys"][:MAX_LANGUAGES_PER_EXAM]:
        disp_name = CATEGORY_DISPLAY_NAMES.get(cat_key, cat_key)
        c_info = det_cats.get(cat_key, {})
        c_score = max(0, min(100, int(round(float(c_info.get("score", overall_score))))))
        c_tier = normalize_level(
            c_info.get("tested_level")
            or normalized_payload["selected_languages"].get(disp_name)
            or primary_target_tier
        )
        c_tier_fa = FIVE_TIER_FA_LABELS.get(c_tier, "متوسط")
        c_rec = str(c_info.get("tier_recommendation") or compute_tier_recommendation(c_score, c_tier))
        c_next = str(c_info.get("recommended_level") or _get_adjacent_tier(c_tier, c_rec))

        language_scores.append({
            "name": disp_name,
            "category": cat_key,
            "target_level": c_tier,
            "claimed": c_tier_fa,
            "score": c_score,
            "raw_earned": c_info.get("raw_earned", 0.0),
            "raw_max": c_info.get("raw_max", MAX_RAW_SCORE_PER_LANGUAGE),
            "verified_level": c_tier_fa,
            "tier_recommendation": c_rec,
            "recommended_level": c_next,
        })

    skill_scores: List[Dict[str, Any]] = []
    for cat_key in normalized_payload["tested_skill_keys"][:MAX_SKILLS_PER_EXAM]:
        disp_name = CATEGORY_DISPLAY_NAMES.get(cat_key, cat_key)
        c_info = det_cats.get(cat_key, {})
        c_score = max(0, min(100, int(round(float(c_info.get("score", overall_score))))))
        c_tier = normalize_level(
            c_info.get("tested_level")
            or normalized_payload["selected_skills"].get(disp_name)
            or primary_target_tier
        )
        c_tier_fa = FIVE_TIER_FA_LABELS.get(c_tier, "متوسط")
        c_rec = str(c_info.get("tier_recommendation") or compute_tier_recommendation(c_score, c_tier))
        c_next = str(c_info.get("recommended_level") or _get_adjacent_tier(c_tier, c_rec))

        skill_scores.append({
            "name": disp_name,
            "category": cat_key,
            "target_level": c_tier,
            "claimed": c_tier_fa,
            "score": c_score,
            "raw_earned": c_info.get("raw_earned", 0.0),
            "raw_max": c_info.get("raw_max", MAX_RAW_SCORE_PER_SKILL),
            "verified_level": c_tier_fa,
            "tier_recommendation": c_rec,
            "recommended_level": c_next,
        })

    raw_strengths = parsed_json.get("strengths")
    strengths = [str(s).strip() for s in raw_strengths if str(s).strip()] if isinstance(raw_strengths, list) else []
    if not strengths:
        strengths = [
            f"عملکرد ساختارمند در سوالات سطح «{primary_tier_fa}» و تحلیل منطقی کد",
            "تشخیص دقیق سناریوهای عملی و شکار باگ",
        ]

    raw_weaknesses = parsed_json.get("weaknesses")
    weaknesses = [str(w).strip() for w in raw_weaknesses if str(w).strip()] if isinstance(raw_weaknesses, list) else []
    if not weaknesses:
        weaknesses = [
            "نیاز به تمرین عمیق‌تر در سوالات با ضریب سختی بالا (۲.۰) و مدیریت حالت‌های لبه (Edge Cases)",
            "تقویت ساختاردهی ماژولار و اصول مهندسی در پروژه‌های واقعی",
        ]

    raw_topics = parsed_json.get("recommended_topics")
    recommended_topics = [str(t).strip() for t in raw_topics if str(t).strip()] if isinstance(raw_topics, list) else []
    if not recommended_topics:
        recommended_topics = [
            "طراحی پروژه‌های عملی با رعایت اصول Clean Architecture",
            "دیباگ سیستماتیک و مدیریت استثناها",
        ]

    mentor_summary = str(parsed_json.get("mentor_summary") or parsed_json.get("summary") or "").strip()
    if not mentor_summary:
        tested_names = normalized_payload["tested_languages"] + normalized_payload["tested_skills"]
        names_str = "، ".join(tested_names) if tested_names else "برنامه‌نویسی"
        rec_fa = (
            "واجد شرایط صعود به سطح بالاتر (promote)"
            if tier_recommendation == "promote"
            else (
                "نیازمند تثبیت در سطح پایین‌تر (demote)"
                if tier_recommendation == "demote"
                else "تثبیت‌شده در همین سطح (stay)"
            )
        )
        mentor_summary = (
            f"کاربر در آزمون ۵ سطحی ایزوله (سطح هدف: {primary_tier_fa}) برای ({names_str}) شرکت کرده و امتیاز وزنی قطعی "
            f"{overall_score} از ۱۰۰ ({rec_fa}) را کسب نموده است. "
            f"در طراحی پروژه‌های بعدی، مرزهای آموزشی سطح «{primary_tier_fa}» را رعایت کرده و چالش‌ها را حدود ۱۰ درصد بالاتر از سطح فعلی او تنظیم کن."
        )

    return {
        "assessment_version": "5-tier-isolated-v2",
        "overall_score": overall_score,
        "overall_level": primary_tier_fa,
        "target_level": primary_target_tier,
        "tier_recommendation": tier_recommendation,
        "recommended_next_level": recommended_next_level,
        "raw_earned": det_result.get("raw_earned", 0.0),
        "raw_max": det_result.get("raw_max", 0.0),
        "tested_languages": normalized_payload["tested_languages"],
        "tested_skills": normalized_payload["tested_skills"],
        "radar_metrics": radar_metrics,
        "language_scores": language_scores,
        "skill_scores": skill_scores,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "recommended_topics": recommended_topics,
        "mentor_summary": mentor_summary,
        "evaluated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def evaluate_skill_assessment(
    exam_payload: Dict[str, Any],
    model_id: Optional[str] = None,
) -> Tuple[bool, Any]:
    """
    چرخه‌ی کامل و ایمن ارزیابی آزمون تعیین سطح ۵ سطحی در لایه API:
    ۱. راستی‌آزمایی ظرفیت و نرمال‌سازی Payload از طریق `data.question_bank`.
    ۲. فشرده‌سازی Payload تا سقف ۲۵ سوال.
    ۳. فراخوانی مدل ارزیاب با دمای پایین (0.2) و Fallback ایمن.
    ۴. استخراج JSON با `safe_parse_json_block` و اجرای قطعی `compute_deterministic_score`.
    """
    try:
        normalized_payload = validate_and_normalize_exam_payload(exam_payload)
    except ValueError as val_err:
        return False, str(val_err)

    target_model = resolve_model_id(model_id or "", default_display="GPT")
    compressed_payload = _build_compressed_evaluator_payload(normalized_payload)
    compressed_json_str = json.dumps(compressed_payload, ensure_ascii=False, indent=2)

    messages = [
        {"role": "system", "content": ASSESSMENT_EVALUATOR_PROMPT},
        {
            "role": "user",
            "content": (
                "داده‌های فشرده‌شده آزمون ۵ سطحی ایزوله (حداکثر ۱ زبان و ۳ مهارت، تا سقف ۲۵ سوال) در ادامه آمده است.\n"
                "امتیاز سوالات چهارگزینه‌ای (`mcq`) و شکار باگ (`bug_trap`) قبلاً به‌صورت قطعی در `python_objective_summary` محاسبه شده است.\n"
                "وظیفه تو:\n"
                "۱. پاسخ هر سوال تشریحی در `short_answer_questions` را دقیقاً بر اساس `ai_rubric` بررسی کن و نمره هر سوال را به صورت عدد اعشاری بین `0.0` تا `1.0` در فیلد `\"short_answer_scores\": {\"<question_id>\": 0.8}` برگردان.\n"
                "۲. صرفاً درباره زبان و مهارت‌های موجود در همین نوبت قضاوت کن و هیچ زبان انتخاب‌نشده‌ای را صفر نکن یا به کارنامه اضافه نکن.\n"
                "۳. خروجی را فقط و فقط به صورت یک شیء JSON استاندارد و کامل (شامل `short_answer_scores`، `overall_score`، `target_level`، `tier_recommendation`، `radar_metrics`، `language_scores`، `skill_scores`، `strengths`، `weaknesses`، `recommended_topics` و `mentor_summary`) برگردان:\n\n"
                f"{compressed_json_str}"
            ),
        },
    ]

    request_kwargs: Dict[str, Any] = {
        "model": target_model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 3500,
    }

    groq_target_model = get_groq_model_name()
    main_client = get_main_client()
    groq_client = get_groq_client()
    raw_reply = ""

    if target_model == groq_target_model:
        if not groq_client:
            return False, "کلاینت Groq نصب نشده یا کلید API آن در تنظیمات وارد نشده است."
        try:
            response = groq_client.chat.completions.create(**request_kwargs)
            raw_reply = response.choices[0].message.content or ""
        except Exception as e:
            return False, f"خطا در تحلیل آزمون توسط سرویس Groq:\n{mask_sensitive_text(e)}"
    else:
        if not main_client and not groq_client:
            return False, "کلید API تنظیم نشده است. لطفاً از بخش تنظیمات کلید ارتباطی را وارد کنید."
        try:
            if main_client:
                response = main_client.chat.completions.create(**request_kwargs)
                raw_reply = response.choices[0].message.content or ""
            elif groq_client:
                request_kwargs["model"] = groq_target_model
                response = groq_client.chat.completions.create(**request_kwargs)
                raw_reply = response.choices[0].message.content or ""
        except Exception as primary_err:
            if groq_client:
                try:
                    request_kwargs["model"] = groq_target_model
                    response = groq_client.chat.completions.create(**request_kwargs)
                    raw_reply = response.choices[0].message.content or ""
                except Exception:
                    return False, f"خطا در دریافت تحلیل آزمون از سرور اصلی:\n{mask_sensitive_text(primary_err)}"
            else:
                return False, f"خطا در دریافت تحلیل آزمون از سرور اصلی:\n{mask_sensitive_text(primary_err)}"

    if not raw_reply or not raw_reply.strip():
        return False, "پاسخ خالی از مدل هوش مصنوعی دریافت شد."

    parsed_dict = safe_parse_json_block(raw_reply)
    final_profile = _finalize_profile_with_deterministic_math(parsed_dict, normalized_payload)
    return True, final_profile


__all__ = [
    "MAX_LANGUAGES_PER_EXAM",
    "MAX_SKILLS_PER_EXAM",
    "QUESTIONS_PER_LANGUAGE",
    "QUESTIONS_PER_SKILL",
    "MAX_TOTAL_QUESTIONS_PER_EXAM",
    "MAX_RAW_SCORE_PER_LANGUAGE",
    "MAX_RAW_SCORE_PER_SKILL",
    "MAX_TOTAL_RAW_SCORE_PER_EXAM",
    "PROMOTE_THRESHOLD",
    "DEMOTE_THRESHOLD",
    "VALID_ASSESSMENT_TIERS",
    "_LANGUAGE_CATEGORY_KEYS",
    "_SKILL_CATEGORY_KEYS",
    "_CATEGORY_TO_DISPLAY_NAME",
    "_CLAIM_FA_MAP",
    "_SUB_DIFF_WEIGHT_FALLBACK",
    "_normalize_category_key",
    "_normalize_tier_key",
    "_compute_tier_recommendation",
    "_get_adjacent_tier",
    "_unify_question_type",
    "validate_and_normalize_exam_payload",
    "_run_python_deterministic_score",
    "_build_compressed_evaluator_payload",
    "_extract_short_answer_scores_from_ai",
    "_finalize_profile_with_deterministic_math",
    "evaluate_skill_assessment",
]