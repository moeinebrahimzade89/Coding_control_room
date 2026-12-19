"""
لایه مدیریت داده‌ها (Data Layer) - ریپازیتوری جستجوی پیشرفته گفتگوها (مسیر: data/repositories/search_repo.py)

مسئولیت‌ها:
۱. نگاشت استاندارد رنگ موضوعات پروژه (`_TOPIC_COLORS`، `_COLOR_TO_TOPIC`).
۲. جستجوی ترکیبی و غیرحساس به حروف بزرگ/کوچک و یکسان‌سازی فارسی/عربی (`search_chats`)
   در سه دامنه (`all`، `title`، `content`) به همراه فیلتر زبان و موضوع و بهینه‌سازی
   عدم بارگذاری و پارس ستون `messages` در حالت‌های غیرضروری.
۳. شمارش پیام‌های منطبق (`match_count`)، تولید پیش‌نمایش خوانای حدود ۱۰۰ کاراکتر (`matched_snippet`)
   و رتبه‌بندی هوشمند نتایج منطبق با انتظار `ui/search_dialog.py`.
۴. استخراج گزینه‌های فیلتر زبان و موضوع از دیتابیس (`get_search_filter_options`).
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from data.repositories.connection import (
    _get_connection,
    _normalize_search_text,
    _normalize_search_text_with_map,
)
from data.repositories.messages_repo import _normalize_loaded_messages


# ===================================================================
# ۱. نگاشت استاندارد موضوعات رنگی پروژه
# ===================================================================

_TOPIC_COLORS: Dict[str, str] = {
    "بازی‌سازی": "#e5383b",
    "طراحی سایت": "#ffc300",
    "اپلیکیشن موبایل": "#fd8c04",
    "هوش مصنوعی و یادگیری ماشین": "#023e8a",
    "برنامه‌نویسی و نرم‌افزار": "#00b4d8",
    "طراحی گرافیک و UI/UX": "#9d4edd",
    "تولید محتوا و ویدئو": "#ffb5a7",
    "داده و علم داده": "#a7c957",
    "امنیت سایبری و شبکه": "#386641",
    "سخت‌افزار و IoT": "#8b4513",
    "نامشخص / عمومی": "#808080",
}

_COLOR_TO_TOPIC: Dict[str, str] = {
    hex_code.strip().lower(): topic_name
    for topic_name, hex_code in _TOPIC_COLORS.items()
}


# ===================================================================
# ۲. توابع کمکی تطبیق، استخراج متن و ساخت خلاصه تطابق (Snippet)
# ===================================================================

def _resolve_chat_topic_name(color_hex: Any) -> str:
    """تبدیل کد رنگ ذخیره‌شده گفتگو به نام فارسی موضوع متناظر."""
    cleaned = str(color_hex or "").strip().lower()
    if not cleaned:
        return "نامشخص / عمومی"
    return _COLOR_TO_TOPIC.get(cleaned, "نامشخص / عمومی")


def _extract_message_plain_text(msg: Dict[str, Any]) -> str:
    """استخراج ایمن متن قابل جستجو از یک دیکشنری پیام (متنی یا چندوجهی)."""
    content = msg.get("content", "")
    if isinstance(content, list):
        parts = [
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        return "\n".join(p for p in parts if p)
    return str(content or "")


def _match_text_with_position(
    raw_text: str,
    norm_query: str,
) -> Tuple[bool, int]:
    """
    بررسی تطابق یک متن با عبارت جستجوی نرمال‌شده و بازگرداندن `(is_match, orig_start_pos)`.
    ابتدا تطابق دقیق عبارت کامل بررسی می‌شود؛ در صورت عبارت چندکلمه‌ای، اگر تمام کلمات
    عبارت در متن وجود داشته باشند نیز به‌عنوان تطابق معتبر پذیرفته می‌شود.
    """
    if not raw_text or not norm_query:
        return False, -1

    norm_text, idx_map = _normalize_search_text_with_map(raw_text)
    if not norm_text or not idx_map:
        return False, -1

    pos = norm_text.find(norm_query)
    if pos != -1:
        orig_pos = idx_map[pos] if pos < len(idx_map) else 0
        return True, orig_pos

    if " " in norm_query:
        tokens = [tok for tok in norm_query.split(" ") if tok]
        if len(tokens) > 1 and all(tok in norm_text for tok in tokens):
            first_pos = min(norm_text.find(tok) for tok in tokens)
            orig_pos = idx_map[first_pos] if 0 <= first_pos < len(idx_map) else 0
            return True, orig_pos

    return False, -1


def _build_matched_snippet(
    raw_text: str,
    match_pos: int,
    query_len: int,
    max_chars: int = 100,
) -> str:
    """
    ساخت خلاصه خوانا حدود ۱۰۰ کاراکتر پیرامون اولین موقعیت تطابق در متن پیام
    با حفظ یکپارچگی کاراکترها و حذف خطوط خالی مزاحم.
    """
    if not raw_text:
        return ""

    safe_pos = max(0, min(match_pos, max(0, len(raw_text) - 1)))
    before_ctx = 36
    after_ctx = max(max_chars - before_ctx, query_len + 24)

    start_idx = max(0, safe_pos - before_ctx)
    end_idx = min(len(raw_text), safe_pos + max(1, query_len) + after_ctx)

    # تنظیم ملایم ابتدای برش به مرز کلمه در صورت نزدیک بودن فاصله
    if start_idx > 0:
        space_after = raw_text.find(" ", start_idx, safe_pos)
        if space_after != -1 and (space_after - start_idx) <= 14:
            start_idx = space_after + 1

    raw_slice = raw_text[start_idx:end_idx]
    compact_slice = re.sub(r"\s+", " ", raw_slice).strip()

    if len(compact_slice) > max_chars + 15:
        compact_slice = compact_slice[: max_chars + 12].rstrip()

    prefix = "..." if start_idx > 0 else ""
    suffix = "..." if end_idx < len(raw_text) else ""
    return f"{prefix}{compact_slice}{suffix}"


def _matches_topic_filter(chat_color: str, topic_filter: str) -> bool:
    """بررسی انطباق رنگ/موضوع یک گفتگو با فیلتر موضوع انتخاب‌شده توسط کاربر."""
    clean_filter = str(topic_filter or "").strip()
    if not clean_filter:
        return True

    norm_filter = _normalize_search_text(clean_filter)
    chat_color_low = str(chat_color or "#808080").strip().lower()
    chat_topic_name = _resolve_chat_topic_name(chat_color_low)

    # ۱. تطابق مستقیم بر اساس نام فارسی موضوع
    if _normalize_search_text(chat_topic_name) == norm_filter:
        return True

    # ۲. تطابق بر اساس کد رنگ متناظر با نام موضوع یا کد رنگ مستقیم
    if clean_filter.lower() == chat_color_low:
        return True

    mapped_hex = _TOPIC_COLORS.get(clean_filter, "").lower()
    if not mapped_hex:
        for t_name, t_hex in _TOPIC_COLORS.items():
            if _normalize_search_text(t_name) == norm_filter:
                mapped_hex = t_hex.lower()
                break

    if mapped_hex and chat_color_low == mapped_hex:
        return True

    return False


# ===================================================================
# ۳. موتور جستجوی ترکیبی و استخراج گزینه‌های فیلتر
# ===================================================================

def search_chats(
    query: str = "",
    scope: str = "all",
    language: Optional[str] = None,
    topic: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """
    موتور جستجوی پیشرفته و ترکیبی گفتگوها در جدول `chats` و پیام‌های JSON داخل آن:
    - پشتیبانی از فیلتر زبان و موضوع حتی زمانی که `query` خالی باشد (بدون خواندن ستون سنگین `messages`).
    - پشتیبانی از سه دامنه: `"all"` (عنوان و متن)، `"title"` (فقط عنوان) و `"content"` (فقط متن پیام‌ها).
    - نرمال‌سازی فارسی/عربی و انگلیسی (غیرحساس به بزرگی و کوچکی حروف).
    - حذف تکرار گفتگوها همراه با شمارش پیام‌های منطبق (`match_count`) و استخراج خلاصه ~۱۰۰ کاراکتری (`matched_snippet`).
    - رتبه‌بندی هوشمند: ۱. تطابق عنوان، ۲. تعداد تطابق در متن، ۳. وضعیت پین، ۴. جدیدترین زمان.
    """
    clean_scope = str(scope or "all").strip().lower()
    if clean_scope not in ("all", "title", "content"):
        clean_scope = "all"

    clean_query = str(query or "").strip()
    norm_query = _normalize_search_text(clean_query)
    clean_lang = str(language or "").strip()
    clean_topic = str(topic or "").strip()

    try:
        safe_limit = max(1, int(limit or 100))
    except (ValueError, TypeError):
        safe_limit = 100

    # ستون حجیم messages صرفاً زمانی خوانده و پارس می‌شود که جستجوی متنی در محتوا فعال باشد
    need_messages = bool(norm_query and clean_scope in ("all", "content"))
    results: List[Dict[str, Any]] = []

    try:
        where_clauses: List[str] = []
        params: List[Any] = []

        if clean_lang:
            where_clauses.append("ccr_norm(COALESCE(language, '')) = ?")
            params.append(_normalize_search_text(clean_lang))

        # پیش‌فیلتر سریع در سطح SQLite برای دامنه «فقط عنوان» در عبارت‌های تک‌کلمه‌ای
        if norm_query and clean_scope == "title" and " " not in norm_query:
            where_clauses.append("INSTR(ccr_norm(COALESCE(title, '')), ?) > 0")
            params.append(norm_query)

        select_cols = (
            "id, title, language, color, is_pinned, pinned_at, created_at, updated_at, messages"
            if need_messages
            else "id, title, language, color, is_pinned, pinned_at, created_at, updated_at"
        )
        sql = f"SELECT {select_cols} FROM chats"
        if where_clauses:
            sql += " WHERE " + " AND ".join(where_clauses)
        sql += " ORDER BY is_pinned DESC, pinned_at DESC, COALESCE(updated_at, created_at) DESC"

        with _get_connection() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()

        for row in rows:
            chat_color = str(row["color"] or "#808080")

            # اعمال فیلتر سبک موضوع پیش از هرگونه پارس JSON پیام‌ها
            if clean_topic and not _matches_topic_filter(chat_color, clean_topic):
                continue

            chat_title = str(row["title"] or "بدون عنوان")
            chat_lang = str(row["language"] or "")
            chat_topic = _resolve_chat_topic_name(chat_color)

            raw_pinned = row["is_pinned"]
            try:
                is_pinned = bool(int(raw_pinned or 0))
            except (ValueError, TypeError):
                is_pinned = bool(raw_pinned)

            raw_pinned_at = row["pinned_at"]
            pinned_at = str(raw_pinned_at) if (is_pinned and raw_pinned_at) else None

            raw_updated_at = row["updated_at"]
            updated_at = str(raw_updated_at) if raw_updated_at else str(row["created_at"] or "")

            match_in_title = False
            match_count = 0
            matched_snippet = ""
            matched_message_id: Optional[int] = None

            if norm_query:
                if clean_scope in ("all", "title"):
                    match_in_title, _ = _match_text_with_position(chat_title, norm_query)

                if need_messages:
                    messages = _normalize_loaded_messages(row["messages"] or "")
                    for msg_idx, msg in enumerate(messages):
                        if not isinstance(msg, dict):
                            continue
                        msg_role = str(msg.get("role", "")).strip().lower()
                        if msg_role not in ("user", "assistant"):
                            continue

                        msg_text = _extract_message_plain_text(msg)
                        if not msg_text:
                            continue

                        is_msg_match, match_pos = _match_text_with_position(msg_text, norm_query)
                        if is_msg_match:
                            match_count += 1
                            if not matched_snippet:
                                matched_snippet = _build_matched_snippet(
                                    msg_text,
                                    match_pos,
                                    len(clean_query),
                                    max_chars=100,
                                )
                                matched_message_id = msg_idx

                if not match_in_title and match_count == 0:
                    continue

            results.append({
                "chat_id": row["id"],
                "title": chat_title,
                "language": chat_lang,
                "topic": chat_topic,
                "color": chat_color,
                "is_pinned": is_pinned,
                "pinned_at": pinned_at,
                "updated_at": updated_at,
                "match_in_title": match_in_title,
                "match_count": match_count,
                "matched_snippet": matched_snippet,
                "matched_message_id": matched_message_id,
            })

    except sqlite3.Error:
        return []

    # رتبه‌بندی هوشمند نتایج: ۱. تطابق عنوان، ۲. تعداد تطابق متن، ۳. وضعیت پین، ۴. جدیدترین زمان
    results.sort(
        key=lambda r: (
            1 if r["match_in_title"] else 0,
            int(r["match_count"]),
            1 if r["is_pinned"] else 0,
            str(r.get("pinned_at") or "") if r["is_pinned"] else "",
            str(r.get("updated_at") or ""),
        ),
        reverse=True,
    )

    return results[:safe_limit]


def get_search_filter_options() -> Dict[str, Any]:
    """
    استخراج فهرست یکتا و مرتب زبان‌های برنامه‌نویسی موجود در دیتابیس و فهرست موضوعات
    استاندارد پروژه (ترکیب‌شده با رنگ‌های موجود در دیتابیس) برای پر کردن منوهای فیلتر پنجره جستجو.
    """
    languages_map: Dict[str, str] = {}
    extra_colors: List[str] = []

    try:
        with _get_connection() as conn:
            lang_rows = conn.execute(
                "SELECT DISTINCT language FROM chats WHERE language IS NOT NULL AND TRIM(language) != ''"
            ).fetchall()
            for r in lang_rows:
                raw_lang = str(r["language"] or "").strip()
                if raw_lang:
                    norm_key = raw_lang.lower()
                    if norm_key not in languages_map:
                        languages_map[norm_key] = raw_lang

            color_rows = conn.execute(
                "SELECT DISTINCT color FROM chats WHERE color IS NOT NULL AND TRIM(color) != ''"
            ).fetchall()
            for r in color_rows:
                raw_color = str(r["color"] or "").strip().lower()
                if raw_color and raw_color not in _COLOR_TO_TOPIC and raw_color not in extra_colors:
                    extra_colors.append(raw_color)
    except sqlite3.Error:
        pass

    sorted_languages = sorted(languages_map.values(), key=lambda s: s.lower())

    topics: List[Dict[str, str]] = [
        {"name": topic_name, "color": hex_code, "value": topic_name}
        for topic_name, hex_code in _TOPIC_COLORS.items()
    ]
    for custom_hex in extra_colors:
        topics.append({"name": custom_hex, "color": custom_hex, "value": custom_hex})

    return {
        "languages": sorted_languages,
        "topics": topics,
    }


__all__ = [
    "_TOPIC_COLORS",
    "_COLOR_TO_TOPIC",
    "_resolve_chat_topic_name",
    "_extract_message_plain_text",
    "_match_text_with_position",
    "_build_matched_snippet",
    "_matches_topic_filter",
    "search_chats",
    "get_search_filter_options",
]