"""
لایه هسته و منطق برنامه (Core Layer) - منطق ترکیب، قالب‌بندی و پاک‌سازی پرامپت‌ها
(مسیر: core/prompt_library/builder.py)

مسئولیت:
- پاک‌سازی شرطی بلوک‌های `<user_skill_profile>` و `<user_memory>` از متن پرامپت سیستم
- قالب‌بندی ساختاریافته حافظه میان‌چتی (`format_user_memory_block`) و پروفایل مهارتی ۵ سطحی (`format_skill_profile_block`)
- اعمال ایمن هوک‌های `modify_system_prompt` افزونه‌های پایتونی (`apply_plugin_system_prompt_hooks`)
- ساخت یکپارچه System Prompt نهایی چت‌ها (`get_system_prompt_with_profile` و `build_chat_system_prompt`)
"""

import re
from typing import Any, Dict, Optional

from core.prompt_library.assessment_prompts import (
    FIVE_TIER_MENTOR_GUIDELINES,
    FIVE_TIER_NAMES_FA,
)
from core.prompt_library.languages import SYSTEM_PROMPTS

# ===================================================================
# الگوهای Regex برای پاک‌سازی کامل تگ‌های شخصی‌سازی
# ===================================================================

_USER_SKILL_PROFILE_TAG_RE = re.compile(
    r"\s*<user_skill_profile\b[^>]*>.*?</user_skill_profile>\s*|\s*</?user_skill_profile\b[^>]*>\s*",
    re.DOTALL | re.IGNORECASE,
)

_USER_MEMORY_TAG_RE = re.compile(
    r"\s*<user_memory\b[^>]*>.*?</user_memory>\s*|\s*</?user_memory\b[^>]*>\s*",
    re.DOTALL | re.IGNORECASE,
)


def strip_skill_profile_from_prompt(prompt_text: str) -> str:
    """
    حذف کامل تگ `<user_skill_profile>` (از جمله هرگونه تگ خالی یا بازمانده) و بندهای
    آموزشی وابسته به نتایج آزمون از متن پرامپت سیستم در حالت خاموش.
    """
    if not prompt_text:
        return ""
    if "user_skill_profile" not in prompt_text.lower():
        return prompt_text
    return _USER_SKILL_PROFILE_TAG_RE.sub("\n", prompt_text).strip()


def strip_user_memory_from_prompt(prompt_text: str) -> str:
    """
    حذف کامل تگ `<user_memory>` (از جمله هرگونه تگ خالی یا بازمانده) و تمامی دستورالعمل‌های
    مرتبط با حافظه میان‌چتی از متن پرامپت سیستم در حالت خاموش.
    """
    if not prompt_text:
        return ""
    if "user_memory" not in prompt_text.lower():
        return prompt_text
    return _USER_MEMORY_TAG_RE.sub("\n", prompt_text).strip()


def format_user_memory_block(memory_summary: Optional[str]) -> str:
    """
    تبدیل متن تجمیعی حافظه بلندمدت میان‌چتی (`user_memory_summary`) به بلوک ساختاریافته
    `<user_memory>...</user_memory>` جهت تزریق به System Prompt چت اصلی.
    - کاملاً مستقل از `<user_skill_profile>` است و هیچ اشاره‌ای به سطح یا نمره آزمون ندارد.
    - در صورت `None` بودن یا خالی بودن متن، رشته کاملاً خالی `""` برمی‌گرداند تا هیچ تگ
      یا دستورالعمل مرتبط با حافظه به پرامپت اضافه نشود.
    """
    if memory_summary is None or not isinstance(memory_summary, str):
        return ""

    cleaned = strip_user_memory_from_prompt(memory_summary).strip()
    if not cleaned:
        return ""

    lines = [
        "\n\n<user_memory>",
        "[حافظه بلندمدت میان‌چتی کاربر — شناخت انباشته از گفتگوهای پیشین (مستقل از کارنامه آزمون)]:",
        cleaned,
        "",
        "دستورالعمل استفاده از حافظه میان‌چتی:",
        "- از این شناخت برای تداوم طبیعی مکالمه، همخوانی پیشنهادها با ابزارها و پروژه‌های قبلی کاربر و رعایت سبک پاسخ مورد پسند او استفاده کن.",
        "- بدون اینکه به وجود «حافظه» یا متن بالا اشاره مستقیم کنی، پاسخ‌ها را هوشمندانه با زمینه کاری کاربر هماهنگ ساز.",
        "- اگر کاربر در پیام جدید ترجیح یا ابزار تازه‌ای اعلام کرد، اولویت همواره با پیام فعلی کاربر است.",
        "</user_memory>",
    ]
    return "\n".join(lines)


def _resolve_tier_key_from_profile(profile_data: Dict[str, Any]) -> str:
    """تشخیص کلید استاندارد ۵ سطحی (novice تا expert) از روی داده‌های پروفایل مهارتی (با سازگاری عقب‌رو)."""
    raw_target = str(profile_data.get("target_level") or "").strip().lower()
    if raw_target in FIVE_TIER_NAMES_FA:
        return raw_target

    overall_lvl = str(profile_data.get("overall_level") or "").strip()
    for k, fa_name in FIVE_TIER_NAMES_FA.items():
        if fa_name in overall_lvl or k in overall_lvl.lower():
            return k

    try:
        sc = float(profile_data.get("overall_score", 60))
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
        return "intermediate"


def format_skill_profile_block(profile_data: Optional[Dict[str, Any]]) -> str:
    """
    تبدیل دیکشنری پروفایل مهارتی ۵ سطحی کاربر (حاصل از آزمون تعیین سطح ایزوله) به یک بلوک ساختاریافته
    `<user_skill_profile>...</user_skill_profile>` همراه با قوانین مربی‌گری اختصاصی همان سطح
    جهت تزریق به انتهای پرامپت سیستم چت‌های عادی.
    در صورت `None` بودن یا خالی بودن دیکشنری، رشته کاملاً خالی `""` برمی‌گرداند تا هیچ تگ
    یا بند آموزشی وابسته به نتایج آزمون تولید نشود.
    """
    if profile_data is None or not isinstance(profile_data, dict) or not profile_data:
        return ""

    overall_score = profile_data.get("overall_score")
    overall_level = profile_data.get("overall_level", "")
    mentor_summary = str(profile_data.get("mentor_summary") or profile_data.get("summary") or "").strip()
    has_lang_scores = isinstance(profile_data.get("language_scores"), list) and len(profile_data["language_scores"]) > 0
    has_skill_scores = isinstance(profile_data.get("skill_scores"), list) and len(profile_data["skill_scores"]) > 0

    # اگر هیچ اطلاعات معناداری در پروفایل نبود، هیچ تگ یا متن مرتبط با آزمون تولید نکن
    if overall_score is None and not mentor_summary and not has_lang_scores and not has_skill_scores:
        return ""

    tier_key = _resolve_tier_key_from_profile(profile_data)
    tier_fa = FIVE_TIER_NAMES_FA.get(tier_key, overall_level or "متوسط")
    tier_rec = str(profile_data.get("tier_recommendation", "stay")).strip().lower()
    rec_labels = {
        "promote": "واجد شرایط صعود به سطح بالاتر (Promote)",
        "stay": "تثبیت‌شده در همین سطح (Stay)",
        "demote": "نیازمند تقویت و تثبیت سطح پایه پایین‌تر (Demote)",
    }

    lines = [
        "\n\n<user_skill_profile>",
        "[پروفایل مهارتی ۵ سطحی تاییدشده کاربر در آزمون تعیین سطح — مبنای کالیبراسیون قانون +۱۰٪]:",
        f"- جایگاه در سیستم ۵ سطحی: «{tier_fa} ({tier_key})» | امتیاز وزنی کل: {overall_score if overall_score is not None else '-'} از ۱۰۰ | وضعیت آستانه: {rec_labels.get(tier_rec, tier_rec)}",
    ]

    lang_scores = profile_data.get("language_scores")
    if isinstance(lang_scores, list) and lang_scores:
        lang_parts = []
        for ls in lang_scores:
            if isinstance(ls, dict) and ls.get("name"):
                name = ls["name"]
                score = ls.get("score", "-")
                t_lvl = ls.get("target_level") or ""
                v_lvl = ls.get("verified_level") or FIVE_TIER_NAMES_FA.get(str(t_lvl).lower(), "")
                l_rec = ls.get("tier_recommendation", "")
                detail = f"{name}: {score}/100"
                if v_lvl:
                    detail += f" (سطح آزمون: {v_lvl}"
                    if l_rec:
                        detail += f"، وضعیت: {l_rec})"
                    else:
                        detail += ")"
                lang_parts.append(detail)
        if lang_parts:
            lines.append("- نمرات وزنی زبان‌های برنامه‌نویسی: " + " | ".join(lang_parts))

    skill_scores = profile_data.get("skill_scores")
    if isinstance(skill_scores, list) and skill_scores:
        sk_parts = []
        for sk in skill_scores:
            if isinstance(sk, dict) and sk.get("name"):
                sk_name = sk["name"]
                sk_score = sk.get("score", "-")
                sk_lvl = sk.get("verified_level") or FIVE_TIER_NAMES_FA.get(str(sk.get("target_level", "")).lower(), "")
                sk_parts.append(f"{sk_name}: {sk_score}/100 ({sk_lvl})")
        if sk_parts:
            lines.append("- مهارت‌های توسعه و استقرار (Git/GitHub/Docker): " + " | ".join(sk_parts))

    radar = profile_data.get("radar_metrics")
    if isinstance(radar, dict) and radar:
        radar_parts = [f"{k}: {v}/100" for k, v in radar.items()]
        lines.append("- شاخص‌های ۵ بعدی رادار مهارتی: " + " ، ".join(radar_parts))

    strengths = profile_data.get("strengths")
    if isinstance(strengths, list) and strengths:
        lines.append("- نقاط قوت تاییدشده: " + " ؛ ".join(str(s) for s in strengths[:4] if s))

    weaknesses = profile_data.get("weaknesses")
    if isinstance(weaknesses, list) and weaknesses:
        lines.append("- نقاط نیازمند تقویت (اهداف آموزشی +۱۰٪): " + " ؛ ".join(str(w) for w in weaknesses[:4] if w))

    if mentor_summary:
        lines.append(f"- تحلیل جامع ارزیاب هوش مصنوعی: {mentor_summary}")

    # دستورالعمل اختصاصی رفتار مربی بر اساس جایگاه کاربر در یکی از ۵ سطح
    tier_guideline = FIVE_TIER_MENTOR_GUIDELINES.get(tier_key, FIVE_TIER_MENTOR_GUIDELINES["intermediate"])
    lines.append(f"- قانون مربی‌گری سطح «{tier_fa}»: {tier_guideline}")
    lines.append(
        "- نکته تجمیعی پروفایل: فقط زبان‌ها و مهارت‌هایی که تاکنون در آزمون تعیین سطح ارزیابی شده‌اند در لیست بالا ثبت شده‌اند؛ "
        "نبودن یک زبان در این فهرست به معنای صفر بودن دانش کاربر در آن زبان نیست (برای زبان‌های ارزیابی‌نشده طبق تحلیل گفتگو عمل کن)."
    )
    lines.append(
        "- دستورالعمل اجرایی: برای زبان‌ها و مهارت‌های موجود در این پروفایل، بدون پرسش مجدد درباره سطح پایه کاربر، "
        "مستقیماً این پروفایل ۵ سطحی را مبنا قرار بده و پروژه‌ها و سرنخ‌ها را دقیقاً ۱۰ درصد بالاتر از سطح فعلی او "
        "(با رعایت کامل ممنوعیت لو دادن کد کامل) تنظیم کن."
    )
    lines.append("</user_skill_profile>")
    return "\n".join(lines)


def apply_plugin_system_prompt_hooks(
    system_prompt: str,
    plugin_manager: Optional[Any] = None,
) -> str:
    """
    اعمال ایمن هوک‌های `modify_system_prompt` از افزونه‌های فعالِ دارای قابلیت `chat_hook`
    روی System Prompt نهایی گفتگو بدون آسیب به ساختار تگ‌های `<user_skill_profile>` و `<user_memory>`.
    در صورت نبود `plugin_manager` یا بروز هر خطای پیش‌بینی‌نشده، متن اصلی بدون تغییر بازگردانده می‌شود.
    """
    base_prompt = str(system_prompt or "")
    if plugin_manager is None or not hasattr(plugin_manager, "apply_system_prompt_hooks"):
        return base_prompt

    try:
        modified = plugin_manager.apply_system_prompt_hooks(base_prompt)
        if isinstance(modified, str) and modified.strip():
            return modified
    except Exception:
        pass
    return base_prompt


def get_system_prompt_with_profile(
    language: str,
    profile_data: Optional[Dict[str, Any]] = None,
    *,
    skill_profile: Optional[Dict[str, Any]] = None,
    include_skill_profile: bool = True,
    memory_summary: Optional[str] = None,
    include_memory: bool = True,
    plugin_manager: Optional[Any] = None,
) -> str:
    """
    تابع سازنده پرامپت سیستم برای چت‌های عادی با کنترل مستقل لایه‌های شخصی‌سازی و افزونه‌ها:
    ۱. پروفایل آزمون تعیین سطح (`<user_skill_profile>`)
    ۲. حافظه بلندمدت میان‌چتی (`<user_memory>`)
    ۳. هوک‌های افزونه‌های پایتونی (`chat_hook`)
    """
    raw_base_prompt = SYSTEM_PROMPTS.get(language, SYSTEM_PROMPTS["Python"])
    clean_prompt = strip_user_memory_from_prompt(strip_skill_profile_from_prompt(raw_base_prompt))

    # ۱. تزریق شرطی بلوک مستقل کارنامه آزمون تعیین سطح (<user_skill_profile>)
    active_profile = skill_profile if skill_profile is not None else profile_data
    if include_skill_profile and isinstance(active_profile, dict) and active_profile:
        profile_block = format_skill_profile_block(active_profile)
        if profile_block:
            clean_prompt += profile_block

    # ۲. تزریق شرطی بلوک مستقل حافظه بلندمدت میان‌چتی (<user_memory>)
    if include_memory and isinstance(memory_summary, str) and memory_summary.strip():
        memory_block = format_user_memory_block(memory_summary)
        if memory_block:
            clean_prompt += memory_block

    # ۳. اعمال ایمن هوک‌های modify_system_prompt افزونه‌های فعال (chat_hook)
    if plugin_manager is not None:
        clean_prompt = apply_plugin_system_prompt_hooks(clean_prompt, plugin_manager)

    return clean_prompt


def build_chat_system_prompt(
    language: str,
    skill_profile: Optional[Dict[str, Any]] = None,
    include_skill_profile: bool = True,
    memory_summary: Optional[str] = None,
    include_memory: bool = True,
    plugin_manager: Optional[Any] = None,
) -> str:
    """
    واسط استاندارد و خوانا برای ساخت System Prompt چت‌های عادی با کنترل صریح و مستقل
    پروفایل مهارتی (`<user_skill_profile>`)، حافظه میان‌چتی (`<user_memory>`) و هوک‌های `plugin_manager`.
    """
    return get_system_prompt_with_profile(
        language=language,
        skill_profile=skill_profile,
        include_skill_profile=include_skill_profile,
        memory_summary=memory_summary,
        include_memory=include_memory,
        plugin_manager=plugin_manager,
    )


__all__ = [
    "_USER_SKILL_PROFILE_TAG_RE",
    "_USER_MEMORY_TAG_RE",
    "strip_skill_profile_from_prompt",
    "strip_user_memory_from_prompt",
    "format_user_memory_block",
    "_resolve_tier_key_from_profile",
    "format_skill_profile_block",
    "apply_plugin_system_prompt_hooks",
    "get_system_prompt_with_profile",
    "build_chat_system_prompt",
]