"""
کامپوننت پنجره جستجوی پیشرفته گفتگوها (Advanced Search Dialog) - معماری لایه‌بندی شده (مسیر: ui/search_dialog.py)

مسئولیت‌ها:
۱. ارائه پنجره مدال و واکنش‌گرا (`SearchDialog`) برای جستجوی سریع در عنوان و متن پیام‌های گفتگوها.
۲. نوار ورودی جستجو با آیکون ذره‌بین، دکمه پاک‌سازی سریع، فوکوس خودکار هنگام نمایش و مکانیزم Debounce (۱۸۰ میلی‌ثانیه).
۳. نوار فیلترهای کامل شامل انتخابگر دامنه سه‌حالته (همه / فقط عنوان / فقط متن گفتگو)، فیلتر زبان برنامه‌نویسی،
   فیلتر موضوع (همراه با نشانگر رنگی موضوعات پروژه) و دکمه «پاک کردن فیلترها».
۴. رندر کارت‌های خوانا برای نتایج جستجو (بدون اسکرول افقی) با نشانگر پین، برچسب زبان، رنگ موضوع،
   پیش‌نمایش خلاصه پیام (`matched_snippet`)، شمارنده تطابق‌ها و برجسته‌سازی ایمن کلمه کلیدی (با `html.escape`
   و پشتیبانی کامل از یکسان‌سازی حروف فارسی/عربی و حساس‌نبودن به حروف بزرگ/کوچک انگلیسی).
۵. ناوبری کامل کیبورد (`↑` / `↓`، `Enter`، `Esc`) بدون خروج فوکوس از کادر جستجو و هماهنگی آنی با تم تاریک/روشن و رنگ تاکیدی برنامه.
"""

from __future__ import annotations

import html
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeyEvent, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from data import storage
from ui.widgets import (
    ACCENTS,
    PROJECT_COLORS,
    THEMES,
    create_color_icon,
    hex_to_rgb_str,
)


# ===================================================================
# ۱. نگاشت معکوس رنگ به نام موضوع و توابع کمکی آیکون و برجسته‌سازی ایمن
# ===================================================================

# نگاشت کد رنگ HEX (حروف کوچک) به نام فارسی موضوع پروژه برای نمایش روی کارت‌های نتیجه
_HEX_TO_TOPIC_NAME: Dict[str, str] = {
    hex_code.strip().lower(): topic_name
    for topic_name, hex_code in PROJECT_COLORS.items()
}

# جدول نرمال‌سازی تک‌به‌تک حروف فارسی/عربی جهت تطبیق دقیق کلمه کلیدی هنگام برجسته‌سازی
_PERSIAN_CHAR_NORM_MAP: Dict[str, str] = {
    "ي": "ی",
    "ى": "ی",
    "ئ": "ی",
    "ك": "ک",
    "ة": "ه",
    "ۀ": "ه",
    "\u200c": " ",  # نیم‌فاصله -> فاصله برای انعطاف در تطابق تایپی
}

_SEARCH_DEBOUNCE_MS: int = 180
_DEFAULT_RESULT_LIMIT: int = 100


def _create_search_magnifier_icon(color_hex: str, size: int = 18) -> QIcon:
    """تولید آیکون برداری شفاف ذره‌بین با QPainter هماهنگ با سبک آیکون‌های CCR."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    color = QColor(color_hex)
    if not color.isValid():
        color = QColor("#9a9aa5")

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale = size / 24.0
    painter.scale(scale, scale)

    pen = QPen(color)
    pen.setWidthF(2.1)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    painter.drawEllipse(QRectF(3.5, 3.5, 13.0, 13.0))
    painter.drawLine(QPointF(14.8, 14.8), QPointF(20.5, 20.5))

    painter.end()
    return QIcon(pixmap)


def _create_mini_pin_icon(color_hex: str, size: int = 14) -> QIcon:
    """تولید آیکون کوچک سنجاق برای نمایش وضعیت پین در کارت‌های نتایج جستجو."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    color = QColor(color_hex)
    if not color.isValid():
        color = QColor("#e5383b")

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale = size / 24.0
    painter.scale(scale, scale)

    pen = QPen(color)
    pen.setWidthF(2.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawLine(QPointF(12.0, 17.0), QPointF(12.0, 22.0))

    body = QPainterPath()
    body.moveTo(9.0, 10.76)
    body.lineTo(9.0, 4.0)
    body.lineTo(7.5, 4.0)
    body.lineTo(16.5, 4.0)
    body.lineTo(15.0, 4.0)
    body.lineTo(15.0, 10.76)
    body.lineTo(18.0, 14.5)
    body.lineTo(18.0, 17.0)
    body.lineTo(6.0, 17.0)
    body.lineTo(6.0, 14.5)
    body.closeSubpath()

    fill_c = QColor(color)
    fill_c.setAlpha(60)
    painter.setBrush(fill_c)
    painter.drawPath(body)
    painter.end()
    return QIcon(pixmap)


def _normalize_with_index_map(text: str) -> Tuple[str, List[int]]:
    """
    نرمال‌سازی یک رشته همراه با نگهداری نگاشت دقیق هر کاراکتر نرمال‌شده به اندیس کاراکتر
    متناظر در رشته اصلی. این روش باعث می‌شود:
    - حروف فارسی/عربی (`ي`/`ی`، `ك`/`ک`، `ة`/`ه`) و حروف بزرگ/کوچک انگلیسی به‌درستی تطبیق یابند.
    - هنگام برجسته‌سازی، متن اصلی بدون تغییر و پس از `html.escape()` نمایش داده شود.
    """
    norm_chars: List[str] = []
    index_map: List[int] = []
    prev_was_space = False

    for orig_idx, ch in enumerate(text):
        mapped = _PERSIAN_CHAR_NORM_MAP.get(ch, ch)
        if mapped.isspace():
            if not prev_was_space:
                norm_chars.append(" ")
                index_map.append(orig_idx)
                prev_was_space = True
            continue

        prev_was_space = False
        folded = mapped.casefold()
        for f_ch in folded:
            norm_chars.append(f_ch)
            index_map.append(orig_idx)

    return "".join(norm_chars), index_map


def _normalize_query_text(query: str) -> str:
    """نرمال‌سازی ساده رشته جستجو هماهنگ با `_normalize_with_index_map`."""
    norm_str, _ = _normalize_with_index_map(str(query or ""))
    return norm_str.strip()


def _merge_intervals(intervals: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    """ادغام بازه‌های هم‌پوشان یا چسبیده جهت جلوگیری از تولید تگ‌های تو در تو."""
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda pair: (pair[0], pair[1]))
    merged: List[Tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def highlight_search_terms_html(
    text: str,
    query: str,
    accent_hex: str,
    accent_rgb: str,
) -> str:
    """
    برجسته‌سازی ایمن کلمه یا عبارت جستجوشده درون متن برای نمایش در `QLabel` با فرمت `RichText`:
    - ابتدا بازه‌های تطابق با نرمال‌سازی فارسی/عربی و بدون حساسیت به حروف بزرگ/کوچک پیدا می‌شوند.
    - تمام بخش‌های متن (اعم از کد حاوی `<`, `>`, `&`) پیش از ترکیب با تگ `<span>` از طریق `html.escape`
      پاک‌سازی می‌شوند تا ساختار RichText هرگز دچار شکستگی یا تزریق ناخواسته نشود.
    """
    raw_text = str(text or "")
    if not raw_text:
        return ""

    norm_query = _normalize_query_text(query)
    if not norm_query:
        return html.escape(raw_text)

    norm_text, idx_map = _normalize_with_index_map(raw_text)
    if not norm_text or not idx_map:
        return html.escape(raw_text)

    # ابتدا کل عبارت جستجو را می‌یابیم؛ اگر نبود، تک‌تک توکن‌های معنادار عبارت را برجسته می‌کنیم
    search_terms: List[str] = [norm_query]
    if norm_query not in norm_text and " " in norm_query:
        tokens = [tok for tok in norm_query.split(" ") if len(tok) >= 2]
        if tokens:
            search_terms = tokens

    orig_spans: List[Tuple[int, int]] = []
    for term in search_terms:
        if not term:
            continue
        search_from = 0
        term_len = len(term)
        while True:
            pos = norm_text.find(term, search_from)
            if pos == -1:
                break
            end_norm = pos + term_len - 1
            if pos < len(idx_map) and end_norm < len(idx_map):
                orig_start = idx_map[pos]
                orig_end = idx_map[end_norm] + 1
                if orig_start < orig_end:
                    orig_spans.append((orig_start, orig_end))
            search_from = pos + term_len

    if not orig_spans:
        return html.escape(raw_text)

    merged_spans = _merge_intervals(orig_spans)
    span_style = (
        f"background-color: rgba({accent_rgb}, 0.28); "
        f"color: {accent_hex}; "
        f"font-weight: 700;"
    )

    parts: List[str] = []
    cursor = 0
    for start, end in merged_spans:
        if start > cursor:
            parts.append(html.escape(raw_text[cursor:start]))
        matched_escaped = html.escape(raw_text[start:end])
        parts.append(f'<span style="{span_style}">{matched_escaped}</span>')
        cursor = end

    if cursor < len(raw_text):
        parts.append(html.escape(raw_text[cursor:]))

    return "".join(parts)


def _format_display_date(raw_iso: str) -> str:
    """نمایش کوتاه و خوانا از تاریخ/زمان ISO گفتگو."""
    cleaned = str(raw_iso or "").strip()
    if not cleaned:
        return ""
    if "T" in cleaned:
        date_part, time_part = cleaned.split("T", 1)
        return f"{date_part} {time_part[:5]}"
    return cleaned[:16]


def _resolve_topic_display(result: Dict[str, Any]) -> Tuple[str, str]:
    """
    استخراج نام موضوع و کد رنگ HEX متناظر از دیکشنری نتیجه جستجو
    (سازگار با هر دو حالت ارسال صریح `topic` یا ارسال `color`).
    """
    raw_color = str(result.get("color") or "").strip()
    raw_topic = str(result.get("topic") or "").strip()

    if raw_topic and raw_topic in PROJECT_COLORS:
        return raw_topic, raw_color or PROJECT_COLORS[raw_topic]

    if raw_color:
        mapped_name = _HEX_TO_TOPIC_NAME.get(raw_color.lower(), "")
        if mapped_name:
            return mapped_name, raw_color

    if raw_topic:
        return raw_topic, raw_color or "#808080"

    return "نامشخص / عمومی", raw_color or "#808080"


# ===================================================================
# ۲. ویجت کارت هر نتیجه در لیست جستجو (_SearchResultCardWidget)
# ===================================================================

class _SearchResultCardWidget(QFrame):
    """
    کارت نمایشی هر گفتگوی یافت‌شده درون `QListWidget`:
    - نوار عمودی رنگی باریک در لبه راست نشانگر موضوع گفتگو.
    - ردیف بالا: عنوان گفتگو (با برجسته‌سازی ایمن RichText)، نشانگر پین، برچسب زبان و موضوع.
    - ردیف پایین (در صورت وجود تطابق متنی): پیش‌نمایش خلاصه پیام (`matched_snippet`) با برجسته‌سازی
      کلمه کلیدی و نشانگر تعداد تطابق‌ها (مثلاً «۳ مورد در متن»).
    """

    def __init__(
        self,
        result: Dict[str, Any],
        query: str,
        theme_tokens: Dict[str, str],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.result = result
        self.chat_id = result.get("chat_id", result.get("id"))
        self._query = query
        self._tokens = theme_tokens
        self._selected = False

        self.setObjectName("searchResultCard")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._build_ui()
        self._apply_card_style()

    def _build_ui(self) -> None:
        topic_name, topic_color = _resolve_topic_display(self.result)
        self._topic_color = topic_color

        raw_title = str(self.result.get("title") or "بدون عنوان").strip()
        language = str(self.result.get("language") or "").strip()
        is_pinned = bool(self.result.get("is_pinned", False))
        match_in_title = bool(self.result.get("match_in_title", False))
        match_count = int(self.result.get("match_count", 0) or 0)
        snippet = str(self.result.get("matched_snippet") or "").strip()
        updated_str = _format_display_date(
            str(self.result.get("updated_at") or self.result.get("created_at") or "")
        )

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 8, 8, 8)
        outer.setSpacing(10)

        # نوار عمودی رنگی در سمت راست (هماهنگ با ChatItemDelegate سایدبار)
        self.color_strip = QFrame()
        self.color_strip.setFixedWidth(4)
        self.color_strip.setStyleSheet(
            f"background-color: {topic_color}; border: none; border-radius: 2px;"
        )
        self.color_strip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        outer.addWidget(self.color_strip)

        # ستون محتوای اصلی کارت
        content_col = QVBoxLayout()
        content_col.setContentsMargins(0, 0, 0, 0)
        content_col.setSpacing(5)

        # ردیف بالا: عنوان گفتگو + نشانگر پین + برچسب زبان + برچسب موضوع
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self.title_label = QLabel()
        self.title_label.setObjectName("searchCardTitle")
        self.title_label.setTextFormat(Qt.TextFormat.RichText)
        self.title_label.setWordWrap(False)
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.title_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        if self._query and match_in_title:
            title_html = highlight_search_terms_html(
                raw_title,
                self._query,
                self._tokens["accent"],
                self._tokens["accent_rgb"],
            )
        else:
            title_html = html.escape(raw_title)
        self.title_label.setText(title_html)
        top_row.addWidget(self.title_label, stretch=1)

        # آیکون سنجاق در صورت پین بودن گفتگو
        if is_pinned:
            pin_lbl = QLabel()
            pin_lbl.setFixedSize(16, 16)
            pin_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pin_lbl.setPixmap(_create_mini_pin_icon(self._tokens["accent"], size=14).pixmap(14, 14))
            pin_lbl.setStyleSheet("background: transparent; border: none;")
            pin_lbl.setToolTip("گفتگوی پین‌شده")
            pin_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            top_row.addWidget(pin_lbl)

        # برچسب زبان برنامه‌نویسی
        if language:
            lang_badge = QLabel(language)
            lang_badge.setObjectName("searchLangBadge")
            lang_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            lang_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            top_row.addWidget(lang_badge)

        # نشانگر موضوع همراه با دایره رنگی
        topic_badge = QWidget()
        topic_badge.setObjectName("searchTopicPill")
        topic_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        topic_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        tb_layout = QHBoxLayout(topic_badge)
        tb_layout.setContentsMargins(6, 2, 6, 2)
        tb_layout.setSpacing(4)

        dot_lbl = QLabel()
        dot_lbl.setFixedSize(8, 8)
        dot_lbl.setStyleSheet(
            f"background-color: {topic_color}; border: none; border-radius: 4px;"
        )
        dot_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        topic_text_lbl = QLabel(topic_name)
        topic_text_lbl.setObjectName("searchTopicText")
        topic_text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        tb_layout.addWidget(dot_lbl)
        tb_layout.addWidget(topic_text_lbl)
        top_row.addWidget(topic_badge)

        content_col.addLayout(top_row)

        # ردیف پایین: پیش‌نمایش پیام منطبق + شمارنده تطابق‌ها و تاریخ
        has_snippet_row = bool(snippet) or (match_count > 0) or bool(updated_str)
        if has_snippet_row:
            bottom_row = QHBoxLayout()
            bottom_row.setContentsMargins(0, 0, 0, 0)
            bottom_row.setSpacing(8)

            self.snippet_label = QLabel()
            self.snippet_label.setObjectName("searchCardSnippet")
            self.snippet_label.setTextFormat(Qt.TextFormat.RichText)
            self.snippet_label.setWordWrap(False)
            self.snippet_label.setMinimumWidth(0)
            self.snippet_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            self.snippet_label.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
            )
            self.snippet_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

            if snippet:
                compact_snippet = re.sub(r"\s+", " ", snippet).strip()
                if len(compact_snippet) > 115:
                    compact_snippet = compact_snippet[:112].rstrip() + "..."
                snippet_html = highlight_search_terms_html(
                    compact_snippet,
                    self._query,
                    self._tokens["accent"],
                    self._tokens["accent_rgb"],
                )
                self.snippet_label.setText(snippet_html)
            elif match_in_title:
                self.snippet_label.setText(html.escape("تطابق در عنوان گفتگو"))
            else:
                self.snippet_label.setText(html.escape("گفتگو"))

            bottom_row.addWidget(self.snippet_label, stretch=1)

            if match_count > 0:
                count_lbl = QLabel(f"{match_count} مورد در متن")
                count_lbl.setObjectName("searchMatchCountBadge")
                count_lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
                count_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                bottom_row.addWidget(count_lbl)

            if updated_str:
                date_lbl = QLabel(updated_str)
                date_lbl.setObjectName("searchDateLabel")
                date_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
                date_lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
                date_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                bottom_row.addWidget(date_lbl)

            content_col.addLayout(bottom_row)

        outer.addLayout(content_col, stretch=1)

    def set_selected(self, selected: bool) -> None:
        if self._selected == bool(selected):
            return
        self._selected = bool(selected)
        self._apply_card_style()

    def _apply_card_style(self) -> None:
        t = self._tokens
        if self._selected:
            bg = f"rgba({t['accent_rgb']}, 0.16)"
            border = f"1px solid {t['accent']}"
        else:
            bg = f"rgba({t['panel_rgb']}, 0.78)"
            border = f"1px solid rgba({t['text_rgb']}, 0.08)"

        self.setStyleSheet(f"""
            QFrame#searchResultCard {{
                background-color: {bg};
                border: {border};
                border-radius: 9px;
            }}
            QFrame#searchResultCard:hover {{
                background-color: rgba({t['accent_rgb']}, 0.12);
                border: 1px solid rgba({t['accent_rgb']}, 0.55);
            }}
            QLabel#searchCardTitle {{
                color: {t['text']};
                font-size: 13px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#searchCardSnippet {{
                color: {t['muted']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
            QLabel#searchLangBadge {{
                background-color: rgba({t['text_rgb']}, 0.08);
                color: {t['text']};
                border: 1px solid rgba({t['text_rgb']}, 0.14);
                border-radius: 6px;
                padding: 2px 7px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QWidget#searchTopicPill {{
                background-color: rgba({t['text_rgb']}, 0.05);
                border: 1px solid rgba({t['text_rgb']}, 0.10);
                border-radius: 6px;
            }}
            QLabel#searchTopicText {{
                color: {t['muted']};
                font-size: 10.5px;
                background: transparent;
                border: none;
            }}
            QLabel#searchMatchCountBadge {{
                background-color: rgba({t['accent_rgb']}, 0.15);
                color: {t['accent']};
                border: 1px solid rgba({t['accent_rgb']}, 0.35);
                border-radius: 8px;
                padding: 1px 7px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QLabel#searchDateLabel {{
                color: {t['muted']};
                font-size: 10px;
                background: transparent;
                border: none;
            }}
        """)

    def mousePressEvent(self, event) -> None:
        # انتقال رویداد کلیک به QListWidget برای انتخاب و باز کردن مستقیم ردیف
        event.ignore()
        super().mousePressEvent(event)


# ===================================================================
# ۳. پنجره اصلی جستجوی پیشرفته گفتگوها (SearchDialog)
# ===================================================================

class SearchDialog(QDialog):
    """
    پنجره شناور مدال جستجوی پیشرفته در گفتگوهای CCR:
    - جستجو با Debounce در عنوان، متن پیام‌ها یا هر دو به‌طور هم‌زمان
    - فیلتر بر اساس زبان برنامه‌نویسی و موضوع (با آیکون رنگی)
    - نمایش پیش‌نمایش برجسته‌سازی‌شده ایمن (`html.escape` + RichText)
    - ناوبری کامل کیبورد (`↑`/`↓`, `Enter`, `Esc`) و انتشار سیگنال `chat_selected(chat_id)`
    """

    chat_selected = Signal(object)  # شناسه گفتگوی انتخاب‌شده (chat_id)

    SCOPE_ALL = "all"
    SCOPE_TITLE = "title"
    SCOPE_CONTENT = "content"

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        storage_backend: Optional[Any] = None,
        search_fn: Optional[Callable[..., List[Dict[str, Any]]]] = None,
        filter_options: Optional[Dict[str, Any]] = None,
        theme_mode: Optional[str] = None,
        accent_color: Optional[str] = None,
    ) -> None:
        super().__init__(parent)

        self._storage = storage_backend if storage_backend is not None else storage
        self._search_fn = search_fn
        self._external_filter_options = filter_options
        self._theme_mode_override = theme_mode
        self._accent_color_override = accent_color

        self._current_scope: str = self.SCOPE_ALL
        self._selection_emitted: bool = False
        self._theme_tokens: Dict[str, str] = {}
        self._result_cards: List[_SearchResultCardWidget] = []

        self.setObjectName("advancedSearchDialog")
        self.setWindowTitle("جستجوی پیشرفته گفتگوها")
        self.setModal(True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(480, 380)
        self.resize(660, 540)

        # تایمر Debounce برای جلوگیری از اجرای کوئری‌های پی‌درپی هنگام تایپ سریع
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(_SEARCH_DEBOUNCE_MS)
        self._debounce_timer.timeout.connect(self._execute_search)

        self._build_ui()
        self._populate_filter_options()
        self.apply_theme(self._theme_mode_override, self._accent_color_override)

        # بارگذاری اولیه نتایج (نمایش گفتگوها با فیلترهای پیش‌فرض)
        self._execute_search()

    # ---------------------------------------------------------------
    # الف) ساخت چیدمان ۴ بخشی پنجره
    # ---------------------------------------------------------------

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(16, 16, 16, 12)
        root_layout.setSpacing(10)

        # بخش ۱: نوار ورودی جستجو (آیکون ذره‌بین + فیلد QLineEdit + دکمه پاک‌سازی ×)
        self.search_bar_frame = QFrame()
        self.search_bar_frame.setObjectName("searchBarFrame")
        self.search_bar_frame.setFixedHeight(44)
        bar_layout = QHBoxLayout(self.search_bar_frame)
        bar_layout.setContentsMargins(12, 4, 12, 4)
        bar_layout.setSpacing(8)

        self.search_icon_label = QLabel()
        self.search_icon_label.setFixedSize(20, 20)
        self.search_icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.search_icon_label.setStyleSheet("background: transparent; border: none;")

        self.search_input = QLineEdit()
        self.search_input.setObjectName("advancedSearchInput")
        self.search_input.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.search_input.setPlaceholderText("جستجو در عنوان یا متن گفتگوها...")
        self.search_input.setMinimumWidth(0)
        self.search_input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.search_input.installEventFilter(self)
        self.search_input.textChanged.connect(self._on_search_text_changed)

        self.btn_clear_query = QPushButton("×")
        self.btn_clear_query.setObjectName("clearQueryBtn")
        self.btn_clear_query.setFixedSize(24, 24)
        self.btn_clear_query.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_query.setToolTip("پاک کردن متن جستجو")
        self.btn_clear_query.hide()
        self.btn_clear_query.clicked.connect(self._on_clear_query_clicked)

        bar_layout.addWidget(self.search_icon_label)
        bar_layout.addWidget(self.search_input, stretch=1)
        bar_layout.addWidget(self.btn_clear_query)
        root_layout.addWidget(self.search_bar_frame)

        # بخش ۲: نوار فیلترها (دامنه جستجو + زبان + موضوع + پاک کردن فیلترها)
        self.filters_frame = QFrame()
        self.filters_frame.setObjectName("searchFiltersFrame")
        filters_outer = QVBoxLayout(self.filters_frame)
        filters_outer.setContentsMargins(10, 8, 10, 8)
        filters_outer.setSpacing(8)

        # ردیف اول فیلترها: دکمه‌های Segmented انتخاب دامنه + دکمه پاک کردن فیلترها
        scope_row = QHBoxLayout()
        scope_row.setContentsMargins(0, 0, 0, 0)
        scope_row.setSpacing(8)

        scope_title = QLabel("دامنه:")
        scope_title.setObjectName("searchFilterLabel")
        scope_title.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        self.scope_segmented = QFrame()
        self.scope_segmented.setObjectName("scopeSegmentedBar")
        seg_layout = QHBoxLayout(self.scope_segmented)
        seg_layout.setContentsMargins(3, 3, 3, 3)
        seg_layout.setSpacing(4)

        self.scope_button_group = QButtonGroup(self)
        self.scope_button_group.setExclusive(True)

        self._scope_buttons: Dict[str, QPushButton] = {}
        for idx, (scope_key, label_fa) in enumerate((
            (self.SCOPE_ALL, "همه"),
            (self.SCOPE_TITLE, "فقط عنوان"),
            (self.SCOPE_CONTENT, "فقط متن گفتگو"),
        )):
            btn = QPushButton(label_fa)
            btn.setObjectName("scopeSegBtn")
            btn.setCheckable(True)
            btn.setChecked(scope_key == self.SCOPE_ALL)
            btn.setFixedHeight(26)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("scopeKey", scope_key)
            self.scope_button_group.addButton(btn, idx)
            self._scope_buttons[scope_key] = btn
            seg_layout.addWidget(btn)

        self.scope_button_group.buttonClicked.connect(self._on_scope_button_clicked)

        self.btn_reset_filters = QPushButton("پاک کردن فیلترها")
        self.btn_reset_filters.setObjectName("resetFiltersBtn")
        self.btn_reset_filters.setFixedHeight(28)
        self.btn_reset_filters.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_filters.setToolTip("بازگرداندن دامنه و تمام فیلترها به حالت پیش‌فرض")
        self.btn_reset_filters.clicked.connect(self._on_reset_filters_clicked)

        scope_row.addWidget(scope_title)
        scope_row.addWidget(self.scope_segmented)
        scope_row.addStretch(1)
        scope_row.addWidget(self.btn_reset_filters)
        filters_outer.addLayout(scope_row)

        # ردیف دوم فیلترها: فیلتر زبان برنامه‌نویسی و فیلتر موضوع
        combos_row = QHBoxLayout()
        combos_row.setContentsMargins(0, 0, 0, 0)
        combos_row.setSpacing(10)

        lang_lbl = QLabel("زبان:")
        lang_lbl.setObjectName("searchFilterLabel")
        lang_lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        self.lang_combo = QComboBox()
        self.lang_combo.setObjectName("searchFilterCombo")
        self.lang_combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.lang_combo.setMinimumWidth(0)
        self.lang_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.lang_combo.setFixedHeight(32)
        self.lang_combo.currentIndexChanged.connect(self._on_filter_changed)

        topic_lbl = QLabel("موضوع:")
        topic_lbl.setObjectName("searchFilterLabel")
        topic_lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        self.topic_combo = QComboBox()
        self.topic_combo.setObjectName("searchFilterCombo")
        self.topic_combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.topic_combo.setMinimumWidth(0)
        self.topic_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.topic_combo.setFixedHeight(32)
        self.topic_combo.setIconSize(QSize(14, 14))
        self.topic_combo.currentIndexChanged.connect(self._on_filter_changed)

        combos_row.addWidget(lang_lbl)
        combos_row.addWidget(self.lang_combo, stretch=1)
        combos_row.addWidget(topic_lbl)
        combos_row.addWidget(self.topic_combo, stretch=1)
        filters_outer.addLayout(combos_row)

        root_layout.addWidget(self.filters_frame)

        # بخش ۳: نوار وضعیت تعداد نتایج + لیست نتایج (QListWidget) + حالت خالی (Empty State)
        status_row = QHBoxLayout()
        status_row.setContentsMargins(4, 0, 4, 0)
        self.status_count_label = QLabel("")
        self.status_count_label.setObjectName("searchStatusLabel")
        self.status_count_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute
        )
        status_row.addWidget(self.status_count_label)
        status_row.addStretch(1)
        root_layout.addLayout(status_row)

        self.results_list = QListWidget()
        self.results_list.setObjectName("searchResultsList")
        self.results_list.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.results_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.results_list.setSpacing(4)
        self.results_list.setUniformItemSizes(False)
        self.results_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.results_list.currentRowChanged.connect(self._on_current_row_changed)
        self.results_list.itemClicked.connect(self._on_result_item_activated)
        self.results_list.itemDoubleClicked.connect(self._on_result_item_activated)
        root_layout.addWidget(self.results_list, stretch=1)

        # ویجت حالت خالی (Empty State)
        self.empty_state_frame = QFrame()
        self.empty_state_frame.setObjectName("searchEmptyState")
        self.empty_state_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        empty_layout = QVBoxLayout(self.empty_state_frame)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setContentsMargins(24, 32, 24, 32)
        empty_layout.setSpacing(8)

        self.empty_icon_label = QLabel()
        self.empty_icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_icon_label.setFixedSize(44, 44)
        self.empty_icon_label.setStyleSheet("background: transparent; border: none;")

        self.empty_title_label = QLabel("گفتگویی با این مشخصات یافت نشد")
        self.empty_title_label.setObjectName("searchEmptyTitle")
        self.empty_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_hint_label = QLabel(
            "عبارت جستجو را تغییر دهید یا فیلترهای زبان، موضوع و دامنه را پاک کنید."
        )
        self.empty_hint_label.setObjectName("searchEmptyHint")
        self.empty_hint_label.setWordWrap(True)
        self.empty_hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_layout.addWidget(self.empty_icon_label, alignment=Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_title_label)
        empty_layout.addWidget(self.empty_hint_label)
        self.empty_state_frame.hide()
        root_layout.addWidget(self.empty_state_frame, stretch=1)

        # بخش ۴: فوتر باریک راهنمای کلیدهای میان‌بر
        self.footer_frame = QFrame()
        self.footer_frame.setObjectName("searchFooterFrame")
        footer_layout = QHBoxLayout(self.footer_frame)
        footer_layout.setContentsMargins(8, 6, 8, 2)
        footer_layout.setSpacing(14)

        for hint_text in ("↑↓ جابه‌جایی", "Enter باز کردن گفتگو", "Esc بستن"):
            hint_lbl = QLabel(hint_text)
            hint_lbl.setObjectName("searchShortcutHint")
            footer_layout.addWidget(hint_lbl)

        footer_layout.addStretch(1)
        root_layout.addWidget(self.footer_frame)

    # ---------------------------------------------------------------
    # ب) بارگذاری گزینه‌های فیلتر و اجرای موتور جستجو
    # ---------------------------------------------------------------

    def _get_filter_options_data(self) -> Dict[str, Any]:
        if isinstance(self._external_filter_options, dict):
            return self._external_filter_options

        if self._storage is not None and hasattr(self._storage, "get_search_filter_options"):
            try:
                opts = self._storage.get_search_filter_options()
                if isinstance(opts, dict):
                    return opts
            except Exception:
                pass

        # پشتیبان ایمن از روی چت‌های فعلی و PROJECT_COLORS در صورت اجرا پیش از به‌روزرسانی storage.py
        langs_set = set()
        try:
            if self._storage is not None and hasattr(self._storage, "load_chats"):
                for chat in self._storage.load_chats():
                    lang = str(chat.get("language") or "").strip()
                    if lang:
                        langs_set.add(lang)
        except Exception:
            pass

        topics_list = [
            {"name": name, "color": hex_code}
            for name, hex_code in PROJECT_COLORS.items()
        ]
        return {
            "languages": sorted(langs_set, key=lambda s: s.lower()),
            "topics": topics_list,
        }

    def _populate_filter_options(self) -> None:
        options = self._get_filter_options_data()

        self.lang_combo.blockSignals(True)
        self.lang_combo.clear()
        self.lang_combo.addItem("همه زبان‌ها", None)
        for lang in options.get("languages", []):
            lang_str = str(lang or "").strip()
            if lang_str:
                self.lang_combo.addItem(lang_str, lang_str)
        self.lang_combo.blockSignals(False)

        self.topic_combo.blockSignals(True)
        self.topic_combo.clear()
        self.topic_combo.addItem("همه موضوعات", None)

        seen_topics = set()
        for raw_topic in options.get("topics", []):
            if isinstance(raw_topic, dict):
                t_name = str(raw_topic.get("name") or raw_topic.get("label") or "").strip()
                t_color = str(raw_topic.get("color") or PROJECT_COLORS.get(t_name, "")).strip()
                t_value = raw_topic.get("value", t_name)
            else:
                t_name = str(raw_topic or "").strip()
                t_color = PROJECT_COLORS.get(t_name, "")
                t_value = t_name

            if not t_name or t_name in seen_topics:
                continue
            seen_topics.add(t_name)

            if t_color:
                self.topic_combo.addItem(create_color_icon(t_color), t_name, t_value)
            else:
                self.topic_combo.addItem(t_name, t_value)

        self.topic_combo.blockSignals(False)

    def _run_backend_search(
        self,
        query: str,
        scope: str,
        language: Optional[str],
        topic: Optional[str],
    ) -> List[Dict[str, Any]]:
        """فراخوانی متد جستجوی تزریق‌شده یا `storage.search_chats` همراه با پشتیبان ایمن."""
        if callable(self._search_fn):
            return list(
                self._search_fn(
                    query=query,
                    scope=scope,
                    language=language,
                    topic=topic,
                    limit=_DEFAULT_RESULT_LIMIT,
                )
                or []
            )

        if self._storage is not None and hasattr(self._storage, "search_chats"):
            return list(
                self._storage.search_chats(
                    query=query,
                    scope=scope,
                    language=language,
                    topic=topic,
                    limit=_DEFAULT_RESULT_LIMIT,
                )
                or []
            )

        # پشتیبان سبک در حافظه در صورت فراخوانی مستقل پیش از افزودن search_chats به storage.py
        return self._fallback_in_memory_search(query, scope, language, topic)

    def _fallback_in_memory_search(
        self,
        query: str,
        scope: str,
        language: Optional[str],
        topic: Optional[str],
    ) -> List[Dict[str, Any]]:
        chats: List[Dict[str, Any]] = []
        try:
            if self._storage is not None and hasattr(self._storage, "load_chats"):
                chats = list(self._storage.load_chats() or [])
        except Exception:
            chats = []

        norm_q = _normalize_query_text(query)
        target_topic_color = PROJECT_COLORS.get(str(topic or ""), str(topic or "")).lower()
        results: List[Dict[str, Any]] = []

        for chat in chats:
            c_lang = str(chat.get("language") or "")
            c_color = str(chat.get("color") or "#808080")
            c_topic_name = _HEX_TO_TOPIC_NAME.get(c_color.lower(), "نامشخص / عمومی")

            if language and c_lang.lower() != language.lower():
                continue
            if topic:
                if (
                    c_topic_name.lower() != str(topic).lower()
                    and c_color.lower() != target_topic_color
                ):
                    continue

            c_title = str(chat.get("title") or "بدون عنوان")
            match_in_title = False
            match_count = 0
            matched_snippet = ""
            matched_message_id: Optional[int] = None

            if norm_q:
                if scope in (self.SCOPE_ALL, self.SCOPE_TITLE):
                    match_in_title = norm_q in _normalize_query_text(c_title)

                if scope in (self.SCOPE_ALL, self.SCOPE_CONTENT):
                    for idx, msg in enumerate(chat.get("messages") or []):
                        if not isinstance(msg, dict):
                            continue
                        content = str(msg.get("content") or "")
                        norm_content, idx_map = _normalize_with_index_map(content)
                        pos = norm_content.find(norm_q)
                        if pos != -1:
                            match_count += 1
                            if not matched_snippet and pos < len(idx_map):
                                orig_pos = idx_map[pos]
                                start_s = max(0, orig_pos - 40)
                                end_s = min(len(content), orig_pos + len(query) + 60)
                                prefix = "..." if start_s > 0 else ""
                                suffix = "..." if end_s < len(content) else ""
                                matched_snippet = f"{prefix}{content[start_s:end_s].strip()}{suffix}"
                                matched_message_id = idx

                if not match_in_title and match_count == 0:
                    continue

            results.append({
                "chat_id": chat.get("id"),
                "title": c_title,
                "language": c_lang,
                "topic": c_topic_name,
                "color": c_color,
                "is_pinned": bool(chat.get("is_pinned", False)),
                "updated_at": str(chat.get("created_at") or ""),
                "match_in_title": match_in_title,
                "match_count": match_count,
                "matched_snippet": matched_snippet,
                "matched_message_id": matched_message_id,
            })

        results.sort(
            key=lambda r: (
                bool(r.get("match_in_title")),
                int(r.get("match_count") or 0),
                bool(r.get("is_pinned")),
                str(r.get("updated_at") or ""),
            ),
            reverse=True,
        )
        return results[:_DEFAULT_RESULT_LIMIT]

    def _execute_search(self) -> None:
        query = self.search_input.text().strip()
        language = self.lang_combo.currentData()
        topic = self.topic_combo.currentData()

        try:
            results = self._run_backend_search(
                query=query,
                scope=self._current_scope,
                language=str(language) if language else None,
                topic=str(topic) if topic else None,
            )
        except Exception:
            results = []

        self._render_results(results, query)

    def _render_results(self, results: List[Dict[str, Any]], query: str) -> None:
        self.results_list.blockSignals(True)
        self.results_list.clear()
        self._result_cards.clear()

        total = len(results)
        if total == 0:
            self.status_count_label.setText("۰ گفتگو یافت شد")
            self.results_list.hide()
            self.empty_state_frame.show()
            self.results_list.blockSignals(False)
            return

        self.empty_state_frame.hide()
        self.results_list.show()
        self.status_count_label.setText(f"{total} گفتگو یافت شد")

        for res in results:
            chat_id = res.get("chat_id", res.get("id"))
            if chat_id is None:
                continue

            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, chat_id)

            card = _SearchResultCardWidget(
                result=res,
                query=query,
                theme_tokens=self._theme_tokens,
                parent=self.results_list,
            )
            has_second_row = bool(res.get("matched_snippet")) or int(res.get("match_count") or 0) > 0 or bool(
                res.get("updated_at") or res.get("created_at")
            )
            item_height = 68 if has_second_row else 46
            item.setSizeHint(QSize(0, item_height))

            self.results_list.addItem(item)
            self.results_list.setItemWidget(item, card)
            self._result_cards.append(card)

        self.results_list.blockSignals(False)

        if self.results_list.count() > 0:
            self.results_list.setCurrentRow(0)
            self._sync_selected_card_styles(0)

    # ---------------------------------------------------------------
    # ج) رویدادهای ورودی، فیلترها، کلیک و ناوبری کیبورد
    # ---------------------------------------------------------------

    def _on_search_text_changed(self, text: str) -> None:
        self.btn_clear_query.setVisible(bool(text))
        self._debounce_timer.start()

    def _on_clear_query_clicked(self) -> None:
        self.search_input.clear()
        self.search_input.setFocus()
        self._debounce_timer.stop()
        self._execute_search()

    def _on_scope_button_clicked(self, button: QPushButton) -> None:
        scope_key = str(button.property("scopeKey") or self.SCOPE_ALL)
        if scope_key != self._current_scope:
            self._current_scope = scope_key
        self._debounce_timer.stop()
        self._execute_search()
        self.search_input.setFocus()

    def _on_filter_changed(self, _index: int) -> None:
        self._debounce_timer.stop()
        self._execute_search()
        self.search_input.setFocus()

    def _on_reset_filters_clicked(self) -> None:
        self._debounce_timer.stop()
        self._current_scope = self.SCOPE_ALL
        if self.SCOPE_ALL in self._scope_buttons:
            self._scope_buttons[self.SCOPE_ALL].setChecked(True)

        self.lang_combo.blockSignals(True)
        self.lang_combo.setCurrentIndex(0)
        self.lang_combo.blockSignals(False)

        self.topic_combo.blockSignals(True)
        self.topic_combo.setCurrentIndex(0)
        self.topic_combo.blockSignals(False)

        self._execute_search()
        self.search_input.setFocus()

    def _sync_selected_card_styles(self, current_row: int) -> None:
        for idx, card in enumerate(self._result_cards):
            card.set_selected(idx == current_row)

    def _on_current_row_changed(self, current_row: int) -> None:
        self._sync_selected_card_styles(current_row)

    def _activate_row(self, row: int) -> None:
        if self._selection_emitted:
            return
        if row < 0 or row >= self.results_list.count():
            return
        item = self.results_list.item(row)
        if item is None:
            return
        chat_id = item.data(Qt.ItemDataRole.UserRole)
        if chat_id is None:
            return
        self._selection_emitted = True
        self.chat_selected.emit(chat_id)
        self.accept()

    def _on_result_item_activated(self, item: QListWidgetItem) -> None:
        if item is None:
            return
        row = self.results_list.row(item)
        self._activate_row(row)

    def _move_selection(self, delta: int) -> None:
        count = self.results_list.count()
        if count <= 0:
            return
        curr = self.results_list.currentRow()
        if curr < 0:
            next_row = 0 if delta >= 0 else count - 1
        else:
            next_row = (curr + delta) % count
        self.results_list.setCurrentRow(next_row)
        target_item = self.results_list.item(next_row)
        if target_item is not None:
            self.results_list.scrollToItem(target_item)

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if watched is self.search_input and event.type() == QEvent.Type.KeyPress:
            key_event: QKeyEvent = event  # type: ignore[assignment]
            key = key_event.key()
            if key == Qt.Key.Key_Down:
                self._move_selection(1)
                return True
            if key == Qt.Key.Key_Up:
                self._move_selection(-1)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self._debounce_timer.isActive():
                    self._debounce_timer.stop()
                    self._execute_search()
                if self.results_list.count() > 0:
                    row = self.results_list.currentRow()
                    self._activate_row(row if row >= 0 else 0)
                return True
            if key == Qt.Key.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Down:
            self._move_selection(1)
            event.accept()
            return
        if key == Qt.Key.Key_Up:
            self._move_selection(-1)
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.results_list.count() > 0:
                row = self.results_list.currentRow()
                self._activate_row(row if row >= 0 else 0)
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._selection_emitted = False
        self.search_input.setFocus()
        self.search_input.selectAll()
        QTimer.singleShot(0, self.search_input.setFocus)

    # ---------------------------------------------------------------
    # د) هماهنگی کامل با تم تاریک/روشن و رنگ تاکیدی فعال برنامه
    # ---------------------------------------------------------------

    def apply_theme(
        self,
        theme_mode: Optional[str] = None,
        accent_color: Optional[str] = None,
    ) -> None:
        """اعمال کامل استایل پنجره، آیکون‌ها و کارت‌های نتایج بر اساس تم تاریک/روشن و رنگ Accent."""
        eff_theme, eff_accent = storage.get_effective_theme_settings()
        resolved_theme = storage.resolve_theme(theme_mode) if theme_mode else eff_theme
        resolved_accent = accent_color if (accent_color and accent_color in ACCENTS) else eff_accent

        th = THEMES.get(resolved_theme, THEMES["dark"])
        ac = ACCENTS.get(resolved_accent, ACCENTS["red"])

        self._theme_tokens = {
            "theme_mode": resolved_theme,
            "bg": th["bg"],
            "panel": th["panel"],
            "border": th["border"],
            "text": th["text"],
            "muted": th["muted"],
            "hover": th["hover"],
            "panel_rgb": th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40"),
            "text_rgb": th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241"),
            "accent": ac["base"],
            "accent_hover": ac["hover"],
            "accent_pressed": ac["pressed"],
            "accent_rgb": ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59"),
        }
        t = self._theme_tokens

        # به‌روزرسانی آیکون ذره‌بین در نوار جستجو و حالت خالی
        self.search_icon_label.setPixmap(
            _create_search_magnifier_icon(t["muted"], size=18).pixmap(18, 18)
        )
        self.empty_icon_label.setPixmap(
            _create_search_magnifier_icon(t["muted"], size=36).pixmap(36, 36)
        )

        self.setStyleSheet(f"""
            QDialog#advancedSearchDialog {{
                background-color: {t['bg']};
                color: {t['text']};
            }}
            QFrame#searchBarFrame {{
                background-color: {t['panel']};
                border: 1.5px solid {t['border']};
                border-radius: 10px;
            }}
            QFrame#searchBarFrame:focus-within {{
                border: 1.5px solid {t['accent']};
            }}
            QLineEdit#advancedSearchInput {{
                background: transparent;
                border: none;
                color: {t['text']};
                font-size: 13.5px;
                selection-background-color: {t['accent']};
                selection-color: #ffffff;
            }}
            QPushButton#clearQueryBtn {{
                background-color: rgba({t['text_rgb']}, 0.08);
                color: {t['muted']};
                border: none;
                border-radius: 12px;
                font-size: 15px;
                font-weight: bold;
                padding: 0px;
            }}
            QPushButton#clearQueryBtn:hover {{
                background-color: rgba({t['accent_rgb']}, 0.22);
                color: {t['text']};
            }}
            QFrame#searchFiltersFrame {{
                background-color: rgba({t['panel_rgb']}, 0.72);
                border: 1px solid {t['border']};
                border-radius: 10px;
            }}
            QLabel#searchFilterLabel {{
                color: {t['muted']};
                font-size: 11.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QFrame#scopeSegmentedBar {{
                background-color: rgba({t['text_rgb']}, 0.06);
                border: 1px solid {t['border']};
                border-radius: 8px;
            }}
            QPushButton#scopeSegBtn {{
                background-color: transparent;
                color: {t['muted']};
                border: none;
                border-radius: 6px;
                padding: 3px 11px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QPushButton#scopeSegBtn:hover:!checked {{
                color: {t['text']};
                background-color: rgba({t['text_rgb']}, 0.06);
            }}
            QPushButton#scopeSegBtn:checked {{
                background-color: {t['accent']};
                color: #ffffff;
            }}
            QPushButton#resetFiltersBtn {{
                background-color: rgba({t['text_rgb']}, 0.06);
                color: {t['muted']};
                border: 1px solid {t['border']};
                border-radius: 7px;
                padding: 3px 10px;
                font-size: 11px;
                font-weight: bold;
            }}
            QPushButton#resetFiltersBtn:hover {{
                color: {t['text']};
                border: 1px solid {t['accent']};
                background-color: rgba({t['accent_rgb']}, 0.12);
            }}
            QComboBox#searchFilterCombo {{
                background-color: {t['panel']};
                color: {t['text']};
                border: 1px solid {t['border']};
                border-radius: 7px;
                padding: 4px 10px 4px 22px;
                font-size: 12px;
            }}
            QComboBox#searchFilterCombo:hover,
            QComboBox#searchFilterCombo:focus {{
                border: 1px solid {t['accent']};
            }}
            QComboBox#searchFilterCombo::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top left;
                width: 24px;
                border: none;
                background: transparent;
            }}
            QComboBox#searchFilterCombo QAbstractItemView {{
                background-color: {t['panel']};
                color: {t['text']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                selection-background-color: {t['accent']};
                selection-color: #ffffff;
                outline: none;
            }}
            QLabel#searchStatusLabel {{
                color: {t['muted']};
                font-size: 11.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QListWidget#searchResultsList {{
                background-color: transparent;
                border: none;
                outline: none;
                padding: 2px 0px;
            }}
            QListWidget#searchResultsList::item {{
                background: transparent;
                border: none;
                padding: 0px;
                margin: 2px 0px;
            }}
            QListWidget#searchResultsList::item:selected {{
                background: transparent;
            }}
            QFrame#searchEmptyState {{
                background-color: rgba({t['panel_rgb']}, 0.50);
                border: 1px dashed {t['border']};
                border-radius: 10px;
            }}
            QLabel#searchEmptyTitle {{
                color: {t['text']};
                font-size: 13.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#searchEmptyHint {{
                color: {t['muted']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
            QFrame#searchFooterFrame {{
                background-color: transparent;
                border-top: 1px solid {t['border']};
            }}
            QLabel#searchShortcutHint {{
                color: {t['muted']};
                font-size: 10.5px;
                background: transparent;
                border: none;
            }}
        """)

        # همگام‌سازی استایل کارت‌های فعلی در صورت تغییر تم پس از رندر
        if self._result_cards:
            curr_row = self.results_list.currentRow()
            for idx, card in enumerate(self._result_cards):
                card._tokens = self._theme_tokens
                card._selected = (idx == curr_row)
                card._apply_card_style()


__all__ = [
    "SearchDialog",
    "highlight_search_terms_html",
]