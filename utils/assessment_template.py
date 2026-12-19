"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/assessment_template.py)

مسئولیت: آماده‌سازی داده‌ها و سرهم‌سازی داشبورد نموداری کارنامه آزمون تعیین سطح ۵ سطحی
(`build_assessment_results_html`) از روی فایل‌های قالب جداشده در `resources/templates/assessment/`:
  - `results.html`
  - `results.css`
  - `results.js`

ویژگی‌ها:
- اتکای یکپارچه به منبع واحد حقیقت `data/question_bank.py` برای سطوح ۵ گانه، رنگ‌ها و آستانه صعود/نزول.
- بررسی وجود و غیرخالی بودن تمام فایل‌های قالب جهت جلوگیری قطعی از رندر صفحه سفید.
- پشتیبانی از مسیرهای حالت سورس پایتون و حالت بسته‌بندی‌شده (`PyInstaller`).
- جایگذاری صرفاً با `.replace()` و تزریق داده‌های JS از طریق `json.dumps` بدون تداخل آکولاد.
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from data.question_bank import (
    LEVEL_METADATA,
    SKILL_CATEGORIES,
    VALID_LEVELS,
    canonical_category_key,
    compute_tier_recommendation,
    get_adjacent_level,
    normalize_level,
)


# ===================================================================
# مسیر پوشه قالب‌های ارزیابی و ثابت‌های استاندارد ۵ سطحی (متصل به SSOT)
# ===================================================================

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent


def _resolve_assessment_templates_dir() -> Path:
    """
    تشخیص مسیر دقیق پوشه `resources/templates/assessment/` در هر دو حالت سورس پایتون
    و فایل اجرایی بسته‌بندی‌شده (`PyInstaller` با `sys._MEIPASS`).
    """
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent / "resources" / "templates" / "assessment"
        if exe_dir.is_dir():
            return exe_dir
        meipass_raw = getattr(sys, "_MEIPASS", None)
        if meipass_raw:
            bundled_dir = Path(meipass_raw).resolve() / "resources" / "templates" / "assessment"
            if bundled_dir.is_dir():
                return bundled_dir
        return exe_dir
    return PROJECT_ROOT / "resources" / "templates" / "assessment"


ASSESSMENT_TEMPLATES_DIR: Path = _resolve_assessment_templates_dir()

# ساخت یکپارچه پالت ۵ سطحی از منبع واحد حقیقت در data/question_bank.py
FIVE_TIER_PALETTE_META = [
    (
        lvl,
        str(LEVEL_METADATA[lvl]["title_fa"]),
        str(LEVEL_METADATA[lvl]["badge_color"]),
    )
    for lvl in VALID_LEVELS
]

FIVE_TIER_LABELS_MAP: Dict[str, str] = {k: lbl for k, lbl, _ in FIVE_TIER_PALETTE_META}
FIVE_TIER_COLOR_MAP: Dict[str, str] = {k: col for k, _, col in FIVE_TIER_PALETTE_META}
FIVE_TIER_ORDER: List[str] = list(VALID_LEVELS)

_TEMPLATE_SKILL_KEYS = set(SKILL_CATEGORIES)


def _read_assessment_asset(filename: str) -> str:
    """
    خواندن ایمن فایل قالب از پوشه `resources/templates/assessment/` با انکودینگ UTF-8.
    در صورت نبود فایل یا خالی بودن محتوای آن، استثنا پرتاب می‌کند تا Fallback فعال شود
    و هرگز صفحه سفید رندر نگردد.
    """
    target = ASSESSMENT_TEMPLATES_DIR / filename
    if not target.is_file():
        raise FileNotFoundError(
            f"فایل قالب کارنامه آزمون یافت نشد: {target}"
        )
    content = target.read_text(encoding="utf-8")
    if not content.strip():
        raise ValueError(
            f"فایل قالب کارنامه آزمون خالی است و نمی‌تواند رندر شود: {target}"
        )
    return content


def _canonical_template_cat(raw_name: Any, raw_category: Any = None) -> str:
    """تبدیل نام دسته به کلید یکتا از طریق `data.question_bank.canonical_category_key`."""
    return canonical_category_key(raw_name, raw_category)


def _resolve_template_tier_key(raw_val: Any, fallback: str = "intermediate") -> str:
    """تشخیص کلید استاندارد ۵ سطحی (novice تا expert) از طریق `data.question_bank.normalize_level`."""
    return normalize_level(raw_val, default=fallback)


def _get_template_adjacent_tier(curr_tier: str, rec: str) -> str:
    """دریافت کلید سطح مجاور برای promote/demote (یا رشته خالی در حالت stay)."""
    return get_adjacent_level(curr_tier, rec) or ""


def _normalize_dashboard_score_entry(
    item: Dict[str, Any],
    fallback_score: int,
    fallback_tier: str,
    accent_color: str,
    is_current_turn: bool,
    is_skill_hint: bool = False,
) -> Dict[str, Any]:
    """نرمال‌سازی یک ردیف امتیاز زبان یا مهارت برای رندر یکپارچه در کارت‌های واکنش‌گرا و نمودار میله‌ای."""
    try:
        sc = max(0, min(100, int(round(float(item.get("score", fallback_score))))))
    except (ValueError, TypeError):
        sc = fallback_score

    canon_key = _canonical_template_cat(item.get("name"), item.get("category"))
    is_skill = is_skill_hint or (canon_key in _TEMPLATE_SKILL_KEYS)

    it_tier = _resolve_template_tier_key(item.get("target_level") or item.get("claimed"), fallback_tier)
    it_tier_fa = FIVE_TIER_LABELS_MAP.get(it_tier, str(item.get("claimed", "متوسط")))
    it_col = FIVE_TIER_COLOR_MAP.get(it_tier, accent_color)
    it_rec = str(item.get("tier_recommendation", "")).strip().lower()
    if it_rec not in ("promote", "stay", "demote"):
        it_rec = compute_tier_recommendation(sc, it_tier)

    adj_lvl = str(item.get("recommended_level") or "").strip().lower()
    if adj_lvl not in FIVE_TIER_LABELS_MAP or adj_lvl == it_tier:
        adj_lvl = _get_template_adjacent_tier(it_tier, it_rec)

    raw_earned = item.get("raw_earned")
    raw_max = item.get("raw_max")
    raw_label = ""
    if raw_earned is not None and raw_max is not None:
        try:
            raw_label = f"{float(raw_earned):g} از {float(raw_max):g}"
        except (ValueError, TypeError):
            raw_label = ""

    return {
        "name": str(item.get("name", "")),
        "category": canon_key,
        "is_skill": is_skill,
        "kind_label": "مهارت (۵ سوال)" if is_skill else "زبان برنامه‌نویسی (۱۰ سوال)",
        "score": sc,
        "target_level": it_tier,
        "claimed": it_tier_fa,
        "verified": str(item.get("verified_level") or it_tier_fa),
        "tier_color": it_col,
        "tier_recommendation": it_rec,
        "recommended_level": adj_lvl,
        "raw_label": raw_label,
        "is_current_turn": is_current_turn,
    }


def build_assessment_results_html(profile_data: Dict[str, Any], theme_tokens: Dict[str, Any]) -> str:
    """
    تولید کامل HTML/CSS/JS برای صفحه کارنامه تحلیلی آزمون تعیین سطح ۵ سطحی ایزوله با استفاده از
    کتابخانه محلی `assets/chart.umd.min.js`، فایل‌های قالب `resources/templates/assessment/`
    و کدهای رنگی RGB تم فعال برنامه.
    """
    profile = profile_data if isinstance(profile_data, dict) else {}
    tokens = theme_tokens if isinstance(theme_tokens, dict) else {}

    font_family = str(tokens.get("font_family", "Tahoma")).replace('"', "")
    font_size = int(tokens.get("font_size", 15) or 15)
    text_color = str(tokens.get("text", "#f1f1f1"))
    muted_color = str(tokens.get("muted", "#9a9aa5"))
    panel_rgb = str(tokens.get("panel_rgb", "33, 33, 40"))
    text_rgb = str(tokens.get("text_rgb", "241, 241, 241"))
    muted_rgb = str(tokens.get("muted_rgb", "154, 154, 165"))
    accent_color = str(tokens.get("accent", "#e5383b"))
    accent_rgb = str(tokens.get("accent_rgb", "229, 56, 59"))
    chart_grid = str(tokens.get("chart_grid", f"rgba({text_rgb}, 0.08)"))

    try:
        overall_score = int(round(float(profile.get("overall_score", 75))))
    except (ValueError, TypeError):
        overall_score = 75
    overall_score = max(0, min(100, overall_score))

    target_tier_key = _resolve_template_tier_key(
        profile.get("target_level") or profile.get("overall_level"),
        fallback="intermediate",
    )
    target_tier_fa = FIVE_TIER_LABELS_MAP.get(target_tier_key, "متوسط")
    target_tier_color = FIVE_TIER_COLOR_MAP.get(target_tier_key, accent_color)

    overall_level = html.escape(str(profile.get("overall_level") or target_tier_fa))
    evaluated_at = html.escape(str(profile.get("evaluated_at", "")))
    mentor_summary = html.escape(str(profile.get("mentor_summary") or profile.get("summary") or ""))

    # =========================================================================
    # ۱. تفکیک دقیق دسته‌های نوبت جاری (۱ تا ۴ دسته) از سوابق ادغام‌شده قبلی
    # =========================================================================
    has_tested_keys = ("tested_languages" in profile) or ("tested_skills" in profile)
    tested_lang_keys = {
        _canonical_template_cat(x)
        for x in (profile.get("tested_languages") or [])
        if str(x).strip()
    }
    tested_skill_keys = {
        _canonical_template_cat(x)
        for x in (profile.get("tested_skills") or [])
        if str(x).strip()
    }
    tested_all_keys = tested_lang_keys | tested_skill_keys

    latest_langs_raw = profile.get("latest_language_scores")
    latest_skills_raw = profile.get("latest_skill_scores")
    has_latest_split = isinstance(latest_langs_raw, list) or isinstance(latest_skills_raw, list)

    current_turn_items: List[Dict[str, Any]] = []
    current_turn_cat_set = set()

    if has_latest_split:
        for item in (latest_langs_raw or []):
            if isinstance(item, dict) and item.get("name"):
                entry = _normalize_dashboard_score_entry(
                    item, overall_score, target_tier_key, accent_color, is_current_turn=True, is_skill_hint=False
                )
                if entry["category"] not in current_turn_cat_set:
                    current_turn_items.append(entry)
                    current_turn_cat_set.add(entry["category"])
        for item in (latest_skills_raw or []):
            if isinstance(item, dict) and item.get("name"):
                entry = _normalize_dashboard_score_entry(
                    item, overall_score, target_tier_key, accent_color, is_current_turn=True, is_skill_hint=True
                )
                if entry["category"] not in current_turn_cat_set:
                    current_turn_items.append(entry)
                    current_turn_cat_set.add(entry["category"])

    all_merged_items: List[Dict[str, Any]] = []
    seen_all_cats = set()

    for list_key, is_sk in (("language_scores", False), ("skill_scores", True)):
        for item in (profile.get(list_key) or []):
            if not isinstance(item, dict) or not item.get("name"):
                continue
            c_key = _canonical_template_cat(item.get("name"), item.get("category"))
            if c_key in seen_all_cats:
                continue
            seen_all_cats.add(c_key)

            if has_latest_split:
                is_curr = c_key in current_turn_cat_set
            elif has_tested_keys:
                is_curr = c_key in tested_all_keys
            else:
                is_curr = True

            entry = _normalize_dashboard_score_entry(
                item, overall_score, target_tier_key, accent_color, is_current_turn=is_curr, is_skill_hint=is_sk
            )
            all_merged_items.append(entry)
            if not has_latest_split and is_curr and c_key not in current_turn_cat_set:
                current_turn_items.append(entry)
                current_turn_cat_set.add(c_key)

    if not current_turn_items and all_merged_items:
        current_turn_items = all_merged_items[:4]
        for it in current_turn_items:
            it["is_current_turn"] = True
            current_turn_cat_set.add(it["category"])

    current_turn_items = current_turn_items[:4]
    previous_history_items = [it for it in all_merged_items if it["category"] not in current_turn_cat_set]
    ordered_bars = current_turn_items + previous_history_items

    current_lang_count = sum(1 for it in current_turn_items if not it["is_skill"])
    current_skill_count = sum(1 for it in current_turn_items if it["is_skill"])
    if current_lang_count and current_skill_count:
        exam_mode_badge = f"🧩 آزمون ترکیبی ({current_lang_count} زبان + {current_skill_count} مهارت)"
    elif current_lang_count:
        exam_mode_badge = f"💻 آزمون تخصصی زبان ({current_lang_count * 10} سوال)"
    elif current_skill_count:
        exam_mode_badge = f"🛠️ آزمون صرفاً مهارتی ({current_skill_count * 5} سوال)"
    else:
        exam_mode_badge = "⚖️ آزمون ۵ سطحی ایزوله"

    raw_score_pill = ""
    if profile.get("raw_earned") is not None and profile.get("raw_max") is not None:
        try:
            r_e = float(profile["raw_earned"])
            r_m = float(profile["raw_max"])
            if r_m > 0:
                raw_score_pill = f'<span class="weighted-tag">⚖️ امتیاز خام وزنی: {r_e:g} از {r_m:g}</span>'
        except (ValueError, TypeError):
            pass

    # =========================================================================
    # ۲. تعیین وضعیت آستانه صعود و نزول و ساخت بنر دقیقاً برای دسته‌های نوبت جاری
    # =========================================================================
    raw_rec = str(profile.get("tier_recommendation", "")).strip().lower()
    if raw_rec not in ("promote", "stay", "demote"):
        raw_rec = compute_tier_recommendation(overall_score, target_tier_key)

    adjacent_tier_key = str(profile.get("recommended_next_level") or "").strip().lower()
    if adjacent_tier_key not in FIVE_TIER_LABELS_MAP or adjacent_tier_key == target_tier_key:
        adjacent_tier_key = _get_template_adjacent_tier(target_tier_key, raw_rec)

    current_names_str = "، ".join(it["name"] for it in current_turn_items) or "آزمون جاری"
    per_cat_rec_chips = []
    rec_status_tags = {
        "promote": ("⬆️ صعود به سطح بالاتر", "#10b981"),
        "stay":    ("✓ تثبیت در این سطح",   "#3b82f6"),
        "demote":  ("⬇️ نیازمند تقویت پایه", "#f59e0b"),
    }

    actionable_item = None
    for it in current_turn_items:
        it_rec = it["tier_recommendation"]
        it_adj = it["recommended_level"]
        if it_rec in ("promote", "demote") and it_adj and actionable_item is None:
            actionable_item = it
        if len(current_turn_items) > 1:
            lbl_short, col_hex = rec_status_tags.get(it_rec, ("✓ تثبیت", "#3b82f6"))
            adj_hint = ""
            if it_rec in ("promote", "demote") and it_adj:
                adj_hint = f" ← {FIVE_TIER_LABELS_MAP.get(it_adj, it_adj)}"
            per_cat_rec_chips.append(
                f'<span class="banner-cat-chip" style="border-color:{col_hex}55; background:{col_hex}18; color:{col_hex};">'
                f'{html.escape(it["name"])}: {it["score"]}% ({lbl_short}{html.escape(adj_hint)})'
                f'</span>'
            )

    per_cat_chips_html = (
        f'<div class="banner-cat-chips">{"".join(per_cat_rec_chips)}</div>'
        if per_cat_rec_chips else ""
    )

    banner_rec = raw_rec
    banner_adj_tier = adjacent_tier_key
    if banner_rec == "stay" and actionable_item is not None:
        banner_rec = actionable_item["tier_recommendation"]
        banner_adj_tier = actionable_item["recommended_level"]

    curr_tier_idx = FIVE_TIER_ORDER.index(target_tier_key) if target_tier_key in FIVE_TIER_ORDER else 2
    stepper_nodes_html = []
    for idx_t, (t_key, t_label, t_col) in enumerate(FIVE_TIER_PALETTE_META):
        if idx_t < curr_tier_idx:
            step_cls = "tier-step passed"
            step_icon = "✓ "
        elif idx_t == curr_tier_idx:
            step_cls = "tier-step current"
            step_icon = "🎯 "
        else:
            step_cls = "tier-step upcoming"
            step_icon = f"{idx_t + 1}. "

        is_recommended_next = (banner_adj_tier == t_key and banner_rec in ("promote", "demote"))
        if is_recommended_next:
            step_cls += " recommended-next"

        stepper_nodes_html.append(
            f'<div class="{step_cls}" style="--tier-col: {t_col};">'
            f'<span class="tier-step-label">{step_icon}{html.escape(t_label)}</span>'
            f'</div>'
        )

    if banner_rec == "promote" and banner_adj_tier:
        next_fa = html.escape(FIVE_TIER_LABELS_MAP.get(banner_adj_tier, banner_adj_tier))
        rec_banner_html = (
            f'<div class="tier-rec-banner promote-banner">'
            f'<div class="tier-rec-content">'
            f'<div class="tier-rec-text">'
            f'<span class="tier-rec-icon">🚀</span>'
            f'<div>'
            f'<b>پیشنهاد صعود برای دسته‌های نوبت جاری ({html.escape(current_names_str)}):</b> '
            f'عملکرد شما در سطح «{html.escape(target_tier_fa)}» فراتر از آستانه ۸۵ درصد است و آمادگی کامل برای سنجش در سطح <b>«{next_fa}»</b> را دارید.'
            f'</div>'
            f'</div>'
            f'{per_cat_chips_html}'
            f'</div>'
            f'<a href="http://app.action/start_tier?level={banner_adj_tier}" class="tier-rec-cta promote-cta">'
            f'شروع آزمون سطح «{next_fa}» ⬅'
            f'</a>'
            f'</div>'
        )
    elif banner_rec == "demote" and banner_adj_tier:
        prev_fa = html.escape(FIVE_TIER_LABELS_MAP.get(banner_adj_tier, banner_adj_tier))
        rec_banner_html = (
            f'<div class="tier-rec-banner demote-banner">'
            f'<div class="tier-rec-content">'
            f'<div class="tier-rec-text">'
            f'<span class="tier-rec-icon">🧭</span>'
            f'<div>'
            f'<b>پیشنهاد تثبیت پایه برای دسته‌های نوبت جاری ({html.escape(current_names_str)}):</b> '
            f'برای شناسایی دقیق‌تر نقاط قوت و کالیبراسیون قانون +۱۰٪، پیشنهاد می‌شود ابتدا در آزمون سطح <b>«{prev_fa}»</b> شرکت کنید.'
            f'</div>'
            f'</div>'
            f'{per_cat_chips_html}'
            f'</div>'
            f'<a href="http://app.action/start_tier?level={banner_adj_tier}" class="tier-rec-cta demote-cta">'
            f'ارزیابی در سطح «{prev_fa}» ⬅'
            f'</a>'
            f'</div>'
        )
    else:
        rec_banner_html = (
            f'<div class="tier-rec-banner stay-banner">'
            f'<div class="tier-rec-content">'
            f'<div class="tier-rec-text">'
            f'<span class="tier-rec-icon">✅</span>'
            f'<div>'
            f'<b>تثبیت جایگاه در سطح «{html.escape(target_tier_fa)}» برای ({html.escape(current_names_str)}):</b> '
            f'امتیاز وزنی ({overall_score}/100) نشان‌دهنده انطباق دقیق این سطح با دانش فعلی شماست و مربی هوش مصنوعی پروژه‌های بعدی را +۱۰٪ بالاتر از همین سطح طراحی می‌کند.'
            f'</div>'
            f'</div>'
            f'{per_cat_chips_html}'
            f'</div>'
            f'</div>'
        )

    # =========================================================================
    # ۳. ساخت کارت‌های واکنش‌گرا برای ۱ تا ۴ دسته نوبت جاری
    # =========================================================================
    curr_count = max(1, min(4, len(current_turn_items)))
    spotlight_cards_html = []
    for it in current_turn_items:
        safe_name = html.escape(it["name"])
        safe_kind = html.escape(it["kind_label"])
        safe_tier_fa = html.escape(it["claimed"])
        t_col = it["tier_color"]
        sc = it["score"]
        rec_lbl, rec_col = rec_status_tags.get(it["tier_recommendation"], ("✓ تثبیت", "#3b82f6"))
        raw_sub = f'<span class="cat-raw-score">امتیاز خام: {html.escape(it["raw_label"])}</span>' if it["raw_label"] else ""

        spotlight_cards_html.append(
            f'<div class="cat-spotlight-card" style="border-top: 3px solid {t_col};">'
            f'<div class="cat-spotlight-head">'
            f'<div>'
            f'<div class="cat-spotlight-name">{safe_name}</div>'
            f'<div class="cat-spotlight-kind">{safe_kind}</div>'
            f'</div>'
            f'<div class="cat-spotlight-score" style="color:{t_col};">{sc}<span class="cat-score-unit">%</span></div>'
            f'</div>'
            f'<div class="bar-track" style="margin: 10px 0 8px 0;">'
            f'<div class="bar-fill" style="width: {sc}%; background: linear-gradient(90deg, {t_col} 0%, var(--accent-color) 100%);"></div>'
            f'</div>'
            f'<div class="cat-spotlight-footer">'
            f'<span class="badge-tier" style="color:{t_col}; border-color:{t_col}55; background:{t_col}18;">سطح: {safe_tier_fa}</span>'
            f'<span class="badge-rec" style="color:{rec_col}; border-color:{rec_col}44; background:{rec_col}15;">{rec_lbl}</span>'
            f'{raw_sub}'
            f'</div>'
            f'</div>'
        )

    current_turn_section_html = ""
    if spotlight_cards_html:
        current_turn_section_html = (
            f'<div class="glass-card full-span">'
            f'<div class="card-title">'
            f'<span>🎯 تفکیک نتایج دسته‌های نوبت جاری</span>'
            f'<span class="card-badge-sub">{len(current_turn_items)} دسته ارزیابی‌شده</span>'
            f'</div>'
            f'<div class="current-session-grid count-{curr_count}">'
            f'{"".join(spotlight_cards_html)}'
            f'</div>'
            f'</div>'
        )

    circumference = 276.46
    dash_offset = round(circumference * (1.0 - (overall_score / 100.0)), 2)
    if overall_score > 85:
        gauge_color = "#10b981"
    elif overall_score >= 30:
        gauge_color = target_tier_color
    else:
        gauge_color = "#ef4444"

    # ۴. داده‌های نمودار رادار ۵ بعدی
    raw_radar = profile.get("radar_metrics")
    if isinstance(raw_radar, dict) and len(raw_radar) >= 3:
        radar_labels = [str(k) for k in raw_radar.keys()]
        radar_values = []
        for k in raw_radar.keys():
            try:
                radar_values.append(max(0, min(100, int(round(float(raw_radar[k]))))))
            except (ValueError, TypeError):
                radar_values.append(overall_score)
    else:
        radar_labels = [
            "تسلط سینتکس و مفاهیم",
            "حل مسئله و الگوریتم",
            "دیباگ و شکار باگ",
            "معماری و استاندارد کد",
            "ابزارها و عملیات (DevOps/Git)",
        ]
        radar_values = [
            overall_score,
            max(15, overall_score - 3),
            max(15, overall_score - 4),
            max(15, overall_score - 2),
            overall_score,
        ]

    # ۵. ردیف‌های تفکیکی نمودار میله‌ای
    comparison_rows_html = []
    for b in ordered_bars:
        safe_name = html.escape(b["name"])
        safe_claimed = html.escape(b["claimed"])
        sc = b["score"]
        t_col = b["tier_color"]
        rec_lbl, rec_col = rec_status_tags.get(b["tier_recommendation"], ("✓ تثبیت", "#3b82f6"))
        turn_tag = (
            '<span class="badge-turn-current">نوبت جاری</span>'
            if b["is_current_turn"]
            else '<span class="badge-turn-history">سابقه ذخیره‌شده</span>'
        )
        row_cls = "bar-row" if b["is_current_turn"] else "bar-row history-row"

        comparison_rows_html.append(
            f'<div class="{row_cls}">'
            f'<div class="bar-meta">'
            f'<span class="bar-name">{safe_name} {turn_tag}</span>'
            f'<span class="bar-badges">'
            f'<span class="badge-tier" style="color:{t_col}; border-color:{t_col}55; background:{t_col}18;">سطح: {safe_claimed}</span> '
            f'<span class="badge-verified">{sc}%</span> '
            f'<span class="badge-rec" style="color:{rec_col}; border-color:{rec_col}44; background:{rec_col}15;">{rec_lbl}</span>'
            f'</span>'
            f'</div>'
            f'<div class="bar-track"><div class="bar-fill" style="width: {sc}%; background: linear-gradient(90deg, {t_col} 0%, var(--accent-color) 100%);"></div></div>'
            f'</div>'
        )

    bar_chart_height = max(115, min(300, len(ordered_bars) * 42 + 38))
    bar_card_sub = (
        f"تجمیعی ({len(current_turn_items)} جاری + {len(previous_history_items)} سابقه)"
        if previous_history_items
        else f"نوبت جاری ({len(current_turn_items)} دسته)"
    )

    # ۶. لیست نقاط قوت، نقاط ضعف و موضوعات پیشنهادی
    strengths_list = profile.get("strengths") if isinstance(profile.get("strengths"), list) else []
    strengths_html = "".join(
        f"<li>{html.escape(str(s))}</li>" for s in strengths_list if str(s).strip()
    ) or "<li>درک ساختارمند از مفاهیم سطح هدف و تشخیص صحیح منطق کد</li>"

    weaknesses_list = profile.get("weaknesses") if isinstance(profile.get("weaknesses"), list) else []
    weaknesses_html = "".join(
        f"<li>{html.escape(str(w))}</li>" for w in weaknesses_list if str(w).strip()
    ) or "<li>نیاز به تمرین بیشتر در سوالات سخت (ضریب ۲.۰) و مدیریت حالت‌های لبه (Edge Cases)</li>"

    topics_list = profile.get("recommended_topics") if isinstance(profile.get("recommended_topics"), list) else []
    topics_html = "".join(
        f'<span class="topic-pill">✨ {html.escape(str(t))}</span>'
        for t in topics_list if str(t).strip()
    )

    # ۷. سرهم‌سازی ایمن قالب از فایل‌های جداگانه بدون f-string و بدون .format()
    root_vars_css = "\n".join([
        f'            --font-family: "{font_family}", Tahoma, sans-serif;',
        f"            --font-size: {font_size}px;",
        f"            --text-color: {text_color};",
        f"            --muted-color: {muted_color};",
        f"            --panel-rgb: {panel_rgb};",
        f"            --text-rgb: {text_rgb};",
        f"            --muted-rgb: {muted_rgb};",
        f"            --accent-color: {accent_color};",
        f"            --accent-rgb: {accent_rgb};",
        f"            --chart-grid: {chart_grid};",
        "            --glass-border: rgba(var(--text-rgb), 0.10);",
        "            --glass-highlight: rgba(255, 255, 255, 0.05);",
        f"            --target-tier-color: {target_tier_color};",
        f"            --target-tier-bg: {target_tier_color}22;",
        f"            --target-tier-border: {target_tier_color}66;",
        f"            --gauge-color: {gauge_color};",
        f"            --gauge-glow: {gauge_color}55;",
        f"            --gauge-circumference: {circumference};",
        f"            --gauge-dash-offset: {dash_offset};",
        f"            --bar-chart-height: {bar_chart_height}px;",
    ])
    root_vars_block = f":root {{\n{root_vars_css}\n        }}"

    assessment_data_json = (
        json.dumps(
            {
                "radar": {"labels": radar_labels, "values": radar_values},
                "bars": ordered_bars,
            },
            ensure_ascii=False,
        )
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    assessment_data_init = f"window.__ASSESSMENT_DATA__ = {assessment_data_json};"

    base_html = _read_assessment_asset("results.html")
    css_text = _read_assessment_asset("results.css")
    js_text = _read_assessment_asset("results.js")

    replacements = {
        "/* __ASSESSMENT_ROOT_VARS_BLOCK__ */": root_vars_block,
        "/* __ASSESSMENT_ROOT_VARS__ */": root_vars_css,
        "/* __ASSESSMENT_STYLE__ */": css_text,
        "__OVERALL_SCORE__": str(overall_score),
        "__OVERALL_LEVEL__": overall_level,
        "__EXAM_MODE_BADGE__": html.escape(exam_mode_badge),
        "<!-- __RAW_SCORE_PILL__ -->": raw_score_pill,
        "__EVALUATED_AT__": evaluated_at,
        "<!-- __STEPPER_NODES_HTML__ -->": "".join(stepper_nodes_html),
        "__MENTOR_SUMMARY__": mentor_summary,
        "<!-- __TOPICS_HTML__ -->": topics_html,
        "<!-- __REC_BANNER_HTML__ -->": rec_banner_html,
        "<!-- __CURRENT_TURN_SECTION_HTML__ -->": current_turn_section_html,
        "__BAR_CARD_SUB__": html.escape(bar_card_sub),
        "__BAR_CHART_HEIGHT__": str(bar_chart_height),
        "<!-- __COMPARISON_ROWS_HTML__ -->": "".join(comparison_rows_html),
        "<!-- __STRENGTHS_HTML__ -->": strengths_html,
        "<!-- __WEAKNESSES_HTML__ -->": weaknesses_html,
        "/* __ASSESSMENT_DATA_INIT__ */": assessment_data_init,
        "/* __ASSESSMENT_DATA_JSON__ */": assessment_data_json,
        "/* __ASSESSMENT_SCRIPT__ */": js_text,
    }

    assembled = base_html
    for placeholder, value in replacements.items():
        assembled = assembled.replace(placeholder, value)

    return assembled


__all__ = [
    "FIVE_TIER_PALETTE_META",
    "FIVE_TIER_LABELS_MAP",
    "FIVE_TIER_COLOR_MAP",
    "FIVE_TIER_ORDER",
    "build_assessment_results_html",
]