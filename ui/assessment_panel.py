"""
کامپوننت پنل آزمون هوشمند تعیین سطح و پروفایل مهارتی ۵ سطحی ایزوله (Skill Assessment Panel)
معماری لایه‌بندی شده (مسیر: ui/assessment_panel.py)
---------------------------------------------------------------------------
مسئولیت‌ها:
۱. پیاده‌سازی کلاس AssessmentPanel مبتنی بر QStackedWidget شامل چهار نمای داخلی:
   - نمای ۰ (Selection View): خوداظهاری تخصص‌ها با اعمال قوانین قطعی ظرفیت آزمون:
     * انتخاب انحصاری حداکثر ۱ زبان برنامه‌نویسی از میان ۷ زبان (Exclusive Toggle / رادیویی قابل لغو)
       تا امکان برگزاری آزمون صرفاً مهارتی نیز وجود داشته باشد.
     * انتخاب چندگانه تا سقف ۳ مهارت توسعه (Git، GitHub، Docker).
     * انتخاب سطح از میان ۵ سطح ایزوله («تازه‌کار»، «مبتدی»، «متوسط»، «پیشرفته»، «متخصص»)
       به همراه توضیح کوتاه محدوده دانش هر سطح و شمارنده زنده تعداد سوالات (۵ تا ۲۵ سوال).
   - نمای ۱ (Exam Wizard View): ویزارد مرحله‌ای اجرای آزمون ایزوله با کارت مرکزی شناور،
     نوار پیشرفت زنده، نوار ناوبری دکمه‌ای (پشتیبانی کامل از ۲۵ سوال در چیدمان متوازن بدون شکستگی)،
     نمایش سطح هدف (target_level)، دشواری درون‌سطحی (sub_difficulty) و ضریب سوال (weight)،
     باکس کد Monospace، کارت‌های رادیویی چهارگزینه‌ای و کادر تشریحی با ارتفاع پویا.
   - نمای ۲ (Loading Skeleton View): انیمیشن شیمر و مراحل تحلیل عمیق وزنی پاسخ‌ها توسط مدل هوش مصنوعی.
   - نمای ۳ (Results Dashboard View): داشبورد کارنامه تحلیلی ۵ سطحی مبتنی بر QWebEngineView و Chart.js
     همراه با دکمه عملیاتی هوشمند برای آغاز مستقیم آزمون سطح بالاتر یا پایین‌تر در صورت دریافت پیشنهاد
     صعود (promote) یا نزول (demote) در tier_recommendation.
۲. ارتباط ایمن و غیرمسدودکننده با بانک سوالات ۵ سطحی (data.question_bank)، لایه هوش مصنوعی (core.api_client)
   و پایگاه داده SQLite (data.storage) جهت ذخیره ماندگار پروفایل و تزریق خودکار به چت‌های عادی.
۳. تطبیق آنی تمامی استایل‌های بومی و نمودارهای WebEngine با تغییر تم تاریک/روشن و رنگ Accent برنامه.
"""

import os
import json
import html
import math
import traceback
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple

from PySide6.QtCore import (
    Qt, Signal, QThread, QUrl, QUrlQuery, QTimer, QSize, QVariantAnimation
)
from PySide6.QtGui import (
    QIcon, QFont, QColor, QPainter, QLinearGradient
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QStackedWidget,
    QLabel, QPushButton, QFrame, QScrollArea, QTextEdit, QComboBox,
    QSizePolicy, QMessageBox, QGraphicsDropShadowEffect
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from core import config
from core import api_client
from data import storage
from ui.widgets import RIGHT, force_rtl, THEMES, ACCENTS, hex_to_rgb_str
from utils import template as utils_template
from utils.font_manager import ensure_local_assets

# ایمپورت ایمن بانک سوالات (منبع واحد حقیقت برای ثابت‌های ظرفیت و سهمیه سوالات)
try:
    from data import question_bank
except ImportError:
    question_bank = None

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)

# ===================================================================
# ثابت‌های ظرفیت آزمون (خوانده‌شده از data/question_bank.py با مقادیر پشتیبان ایمن)
# ===================================================================
MAX_LANGUAGES_PER_EXAM: int = getattr(question_bank, "MAX_LANGUAGES_PER_EXAM", 1)
MAX_SKILLS_PER_EXAM: int = getattr(question_bank, "MAX_SKILLS_PER_EXAM", 3)
QUESTIONS_PER_LANGUAGE: int = getattr(question_bank, "QUESTIONS_PER_LANGUAGE", 10)
QUESTIONS_PER_SKILL: int = getattr(question_bank, "QUESTIONS_PER_SKILL", 5)
MAX_TOTAL_QUESTIONS_PER_EXAM: int = getattr(question_bank, "MAX_TOTAL_QUESTIONS_PER_EXAM", 25)
MAX_RAW_SCORE_PER_LANGUAGE: float = getattr(question_bank, "MAX_RAW_SCORE_PER_LANGUAGE", 15.0)
MAX_RAW_SCORE_PER_SKILL: float = getattr(question_bank, "MAX_RAW_SCORE_PER_SKILL", 7.5)


# ===================================================================
# ۱. مشخصات استاندارد ۷ زبان برنامه‌نویسی، ۳ مهارت عملیاتی و ۵ سطح ایزوله
# ===================================================================

PROGRAMMING_LANGUAGES_META = [
    {"id": "Python",     "json_key": "python",     "title": "Python",      "subtitle": "هوش مصنوعی، وب و اسکریپت‌نویسی", "icon": "python.png",     "badge": "PY"},
    {"id": "C",          "json_key": "c",          "title": "C",           "subtitle": "مدیریت حافظه، اشاره‌گر و سیستم",  "icon": "c.png",          "badge": "C"},
    {"id": "C++",        "json_key": "cpp",        "title": "C++",         "subtitle": "شی‌گرایی مدرن، STL و کارایی بالا", "icon": "c++.png",        "badge": "C++"},
    {"id": "JavaScript", "json_key": "javascript", "title": "JavaScript",  "subtitle": "DOM، Async/Await و فول‌استک وب",  "icon": "javascript.png", "badge": "JS"},
    {"id": "Java",       "json_key": "java",       "title": "Java",        "subtitle": "معماری سازمانی، OOP و همزمانی",   "icon": "java.png",       "badge": "JV"},
    {"id": "HTML",       "json_key": "html_css",   "title": "HTML / CSS",  "subtitle": "تگ‌های معنایی، چیدمان و وب مدرن",  "icon": "html.png",       "badge": "WEB"},
    {"id": "Rust",       "json_key": "rust",       "title": "Rust",        "subtitle": "Ownership، ایمنی حافظه و سیستم",  "icon": "rust.png",       "badge": "RS"},
]

DEV_SKILLS_META = [
    {"id": "Git",    "json_key": "git",    "title": "Git",    "subtitle": "کنترل نسخه، Branching و حل Conflict", "badge": "GIT", "emoji": "🌿"},
    {"id": "GitHub", "json_key": "github", "title": "GitHub", "subtitle": "Pull Request، Code Review و CI/CD",   "badge": "GH",  "emoji": "🐙"},
    {"id": "Docker", "json_key": "docker", "title": "Docker", "subtitle": "کانتینرسازی، Dockerfile و Compose",    "badge": "DKR", "emoji": "🐳"},
]

# نگاشت دوطرفه بین کلید فایل JSON (مانند html_css) و شناسه نمایشی کارت (مانند HTML)
DISPLAY_ID_TO_JSON_KEY: Dict[str, str] = {
    m["id"]: m["json_key"] for m in (PROGRAMMING_LANGUAGES_META + DEV_SKILLS_META)
}
JSON_KEY_TO_DISPLAY_ID: Dict[str, str] = {
    m["json_key"]: m["id"] for m in (PROGRAMMING_LANGUAGES_META + DEV_SKILLS_META)
}

# تعریف استاندارد ۵ سطح ایزوله آزمون تعیین سطح به همراه نام فارسی و توضیح محدوده دانش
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
    قانون آستانه صعود و نزول (tier_recommendation):
    - امتیاز بالای ۸۵: promote (پیشنهاد شرکت در سطح بالاتر - در صورتی که در سطح expert نباشد)
    - امتیاز زیر ۳۰: demote (پیشنهاد ارزیابی در سطح پایین‌تر - در صورتی که در سطح novice نباشد)
    - بازه ۳۰ تا ۸۵: stay (تثبیت جایگاه در همان سطح)
    """
    norm_lvl = normalize_tier_key(target_level)
    if score > 85 and norm_lvl != "expert":
        return "promote"
    if score < 30 and norm_lvl != "novice":
        return "demote"
    return "stay"


class AssessmentResultsWebPage(QWebEnginePage):
    """
    صفحه وب سفارشی کارنامه برای رهگیری کلیک روی لینک‌های عملیاتی داخل داشبورد وب
    (مانند شروع مستقیم آزمون سطح پیشنهادی از داخل بنر HTML کارنامه).
    """
    tier_action_clicked = Signal(str, str)  # (action_type, target_level)

    def acceptNavigationRequest(self, url: QUrl, _type: QWebEnginePage.NavigationType, isMainFrame: bool) -> bool:
        if url.scheme() in ("http", "https", "app.action") and (url.host() == "app.action" or url.scheme() == "app.action"):
            query = QUrlQuery(url)
            target_lvl = query.queryItemValue("level") or "intermediate"
            action_name = url.path().strip("/") or url.host()
            self.tier_action_clicked.emit(action_name, normalize_tier_key(target_lvl))
            return False
        return super().acceptNavigationRequest(url, _type, isMainFrame)


# ===================================================================
# ۲. ویجت‌های سفارشی (کارت انتخاب تخصص ۵ سطحی، گزینه رادیویی و شیمر لودینگ)
# ===================================================================

class SkillSelectorCard(QFrame):
    """
    کارت کپسولی شیشه‌ای (Glassmorphic Skill Card) برای انتخاب هر زبان یا مهارت
    به همراه ۵ چیپ انتخابی تعاملی («تازه‌کار»، «مبتدی»، «متوسط»، «پیشرفته»، «متخصص»)،
    نمایش توضیح کوتاه محدوده دانش هر سطح و هاله نوری Accent.
    برای کارت‌های زبان، نشانگر انتخاب رادیویی (دایره‌ای) و برای مهارت‌ها نشانگر چک‌باکسی نمایش داده می‌شود.
    """
    selection_changed = Signal()
    card_toggled = Signal(str, bool)  # (item_id, is_selected)

    def __init__(self, item_meta: dict, is_language: bool = True, parent=None):
        super().__init__(parent)
        self.item_id = item_meta["id"]
        self.json_key = item_meta.get("json_key", self.item_id.lower())
        self.item_title = item_meta["title"]
        self.item_subtitle = item_meta.get("subtitle", "")
        self.item_icon = item_meta.get("icon", "")
        self.item_badge = item_meta.get("badge", "")
        self.item_emoji = item_meta.get("emoji", "")
        self.is_language = is_language

        self.is_selected = False
        self.claimed_level = "intermediate"

        self.setObjectName("skillSelectorCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setMinimumHeight(138)

        self._build_ui()
        self.apply_theme()

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 12, 14, 12)
        main_layout.setSpacing(8)

        # ردیف بالا: آیکون/بج + عنوان و توضیح کوتاه + نشانگر انتخاب (رادیویی برای زبان / تیک برای مهارت)
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(36, 36)
        self.icon_label.setAlignment(Qt.AlignCenter)

        icon_loaded = False
        if self.item_icon:
            icon_path = os.path.join(PROJECT_ROOT, "resources", "icon_png", self.item_icon)
            if os.path.exists(icon_path):
                pix = QIcon(icon_path).pixmap(26, 26)
                if not pix.isNull():
                    self.icon_label.setPixmap(pix)
                    icon_loaded = True

        if not icon_loaded:
            display_txt = self.item_emoji if self.item_emoji else self.item_badge
            self.icon_label.setText(display_txt)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.title_lbl = QLabel(self.item_title)
        self.title_lbl.setObjectName("skillCardTitle")

        self.sub_lbl = QLabel(self.item_subtitle)
        self.sub_lbl.setObjectName("skillCardSub")
        self.sub_lbl.setWordWrap(True)

        text_col.addWidget(self.title_lbl)
        text_col.addWidget(self.sub_lbl)

        self.check_badge = QLabel("●" if self.is_language else "✓")
        self.check_badge.setFixedSize(22, 22)
        self.check_badge.setAlignment(Qt.AlignCenter)
        self.check_badge.setObjectName("skillCheckBadge")

        top_row.addWidget(self.icon_label)
        top_row.addLayout(text_col, stretch=1)
        top_row.addWidget(self.check_badge, alignment=Qt.AlignTop)

        main_layout.addLayout(top_row)

        # بخش پایین: ۵ چیپ انتخابی تعاملی سطح + توضیح کوتاه محدوده دانش هر سطح
        self.level_container = QWidget()
        self.level_container.setStyleSheet("background: transparent;")
        level_outer = QVBoxLayout(self.level_container)
        level_outer.setContentsMargins(0, 4, 0, 0)
        level_outer.setSpacing(5)

        chips_row = QHBoxLayout()
        chips_row.setContentsMargins(0, 0, 0, 0)
        chips_row.setSpacing(4)

        self.level_buttons: Dict[str, QPushButton] = {}
        for lvl_key in TIER_ORDER:
            short_title = TIER_SHORT_LABELS[lvl_key]
            btn = QPushButton(short_title)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(24)
            btn.setToolTip(CLAIM_LEVEL_LABELS.get(lvl_key, short_title))
            btn.clicked.connect(lambda checked=False, k=lvl_key: self._on_level_btn_clicked(k))
            self.level_buttons[lvl_key] = btn
            chips_row.addWidget(btn)

        level_outer.addLayout(chips_row)

        # برچسب توضیح محدوده دانش سطح انتخاب‌شده
        self.scope_hint_lbl = QLabel(TIER_KNOWLEDGE_SCOPE.get(self.claimed_level, ""))
        self.scope_hint_lbl.setObjectName("skillScopeHint")
        self.scope_hint_lbl.setWordWrap(True)
        level_outer.addWidget(self.scope_hint_lbl)

        main_layout.addWidget(self.level_container)
        self.level_container.setVisible(self.is_selected)

    def _on_level_btn_clicked(self, level_key: str):
        self.claimed_level = normalize_tier_key(level_key)
        self.scope_hint_lbl.setText(TIER_KNOWLEDGE_SCOPE.get(self.claimed_level, ""))
        was_selected = self.is_selected
        if not self.is_selected:
            self.is_selected = True
            self.level_container.setVisible(True)
        self.apply_theme()
        if not was_selected:
            self.card_toggled.emit(self.item_id, True)
        self.selection_changed.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.set_selected(not self.is_selected, emit_signal=True)
            event.accept()
            return
        super().mousePressEvent(event)

    def set_selected(self, selected: bool, level: Optional[str] = None, emit_signal: bool = True):
        self.is_selected = bool(selected)
        if level:
            self.claimed_level = normalize_tier_key(level)
        self.scope_hint_lbl.setText(TIER_KNOWLEDGE_SCOPE.get(self.claimed_level, ""))
        self.level_container.setVisible(self.is_selected)
        self.apply_theme()
        if emit_signal:
            self.card_toggled.emit(self.item_id, self.is_selected)
            self.selection_changed.emit()

    def apply_theme(self):
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        panel_rgb = th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40")
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")
        accent_rgb = ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59")

        if self.is_selected:
            card_bg = f"rgba({accent_rgb}, 0.12)"
            card_border = f"1.5px solid {ac['base']}"
            badge_bg = ac["base"]
            badge_color = "#ffffff"
        else:
            card_bg = f"rgba({panel_rgb}, 0.72)"
            card_border = f"1px solid rgba({text_rgb}, 0.10)"
            badge_bg = f"rgba({text_rgb}, 0.06)"
            badge_color = "transparent"

        badge_radius = "11px" if self.is_language else "6px"

        self.setStyleSheet(f"""
            QFrame#skillSelectorCard {{
                background-color: {card_bg};
                border: {card_border};
                border-radius: 14px;
            }}
            QFrame#skillSelectorCard:hover {{
                border: 1.5px solid rgba({accent_rgb}, 0.65);
                background-color: rgba({accent_rgb}, 0.08);
            }}
            QLabel#skillCardTitle {{
                color: {th['text']};
                font-size: 14px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#skillCardSub {{
                color: {th['muted']};
                font-size: 11px;
                background: transparent;
                border: none;
            }}
            QLabel#skillCheckBadge {{
                background-color: {badge_bg};
                color: {badge_color};
                border-radius: {badge_radius};
                font-size: 11px;
                font-weight: bold;
                border: 1px solid rgba({text_rgb}, 0.18);
            }}
            QLabel#skillScopeHint {{
                color: {th['muted']};
                font-size: 10.5px;
                background: transparent;
                border: none;
                padding-top: 2px;
            }}
        """)

        self.icon_label.setStyleSheet(
            f"background-color: rgba({text_rgb}, 0.06); "
            f"border: 1px solid rgba({text_rgb}, 0.10); "
            f"border-radius: 10px; color: {ac['base']}; font-weight: bold; font-size: 13px;"
        )

        for lvl_key, btn in self.level_buttons.items():
            is_active = (lvl_key == self.claimed_level)
            if is_active:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {ac['base']};
                        color: #ffffff;
                        border: none;
                        border-radius: 11px;
                        padding: 2px 7px;
                        font-size: 10.5px;
                        font-weight: bold;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: rgba({text_rgb}, 0.06);
                        color: {th['text']};
                        border: 1px solid rgba({text_rgb}, 0.12);
                        border-radius: 11px;
                        padding: 2px 7px;
                        font-size: 10.5px;
                    }}
                    QPushButton:hover {{
                        border: 1px solid {ac['base']};
                    }}
                """)


class RadioOptionCard(QFrame):
    """کارت رادیویی بزرگ با فیدبک لمسی برای گزینه‌های چهارگزینه‌ای در ویزارد آزمون."""
    clicked_option = Signal(int)

    def __init__(self, option_index: int, option_text: str, parent=None):
        super().__init__(parent)
        self.option_index = option_index
        self.option_text = option_text
        self.is_checked = False

        self.setObjectName("radioOptionCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setLayoutDirection(Qt.RightToLeft)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        self.radio_circle = QLabel()
        self.radio_circle.setFixedSize(22, 22)
        self.radio_circle.setAlignment(Qt.AlignCenter)

        self.text_label = QLabel(option_text)
        self.text_label.setWordWrap(True)
        self.text_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.text_label.setAlignment(RIGHT | Qt.AlignVCenter)

        layout.addWidget(self.radio_circle)
        layout.addWidget(self.text_label, stretch=1)

        self.apply_theme()

    def set_checked(self, checked: bool):
        self.is_checked = bool(checked)
        self.apply_theme()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked_option.emit(self.option_index)
            event.accept()
            return
        super().mousePressEvent(event)

    def apply_theme(self):
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        panel_rgb = th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40")
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")
        accent_rgb = ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59")

        if self.is_checked:
            bg = f"rgba({accent_rgb}, 0.14)"
            border = f"2px solid {ac['base']}"
            circle_bg = ac["base"]
            circle_txt = "●"
        else:
            bg = f"rgba({panel_rgb}, 0.65)"
            border = f"1px solid rgba({text_rgb}, 0.12)"
            circle_bg = "transparent"
            circle_txt = ""

        self.setStyleSheet(f"""
            QFrame#radioOptionCard {{
                background-color: {bg};
                border: {border};
                border-radius: 12px;
            }}
            QFrame#radioOptionCard:hover {{
                border: 1.5px solid {ac['base']};
                background-color: rgba({accent_rgb}, 0.08);
            }}
        """)
        self.radio_circle.setText(circle_txt)
        self.radio_circle.setStyleSheet(
            f"background-color: {circle_bg}; color: #ffffff; "
            f"border: 2px solid {ac['base'] if self.is_checked else th['muted']}; "
            f"border-radius: 11px; font-size: 10px;"
        )
        self.text_label.setStyleSheet(
            f"color: {th['text']}; font-size: 14px; font-weight: {'bold' if self.is_checked else 'normal'}; "
            f"background: transparent; border: none;"
        )


class AssessmentShimmerWidget(QWidget):
    """ویجت انیمیشن شیمر اسکلتی برای صفحه انتظار تحلیل هوش مصنوعی."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(210)
        self._offset = 0.0
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(1400)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setLoopCount(-1)
        self.anim.valueChanged.connect(self._on_anim_step)

    def start(self):
        if self.anim.state() != QVariantAnimation.Running:
            self.anim.start()

    def stop(self):
        self.anim.stop()

    def _on_anim_step(self, val):
        self._offset = float(val)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        theme_mode, accent = storage.get_effective_theme_settings()
        is_dark = (theme_mode == "dark")
        ac = ACCENTS.get(accent, ACCENTS["red"])

        base_c = QColor("#25252d" if is_dark else "#e5e7eb")
        hi_c = QColor(ac["base"])
        hi_c.setAlpha(65 if is_dark else 45)

        w = self.width()
        grad = QLinearGradient(0, 0, w, 0)
        pos = self._offset
        grad.setColorAt(max(0.0, pos - 0.3), base_c)
        grad.setColorAt(pos, hi_c)
        grad.setColorAt(min(1.0, pos + 0.3), base_c)

        painter.setPen(Qt.NoPen)
        painter.setBrush(grad)

        painter.drawRoundedRect(20, 12, w - 40, 38, 10, 10)
        half_w = (w - 56) // 2
        painter.drawRoundedRect(20, 64, half_w, 130, 12, 12)
        painter.drawRoundedRect(36 + half_w, 64, half_w, 130, 12, 12)
        painter.end()


# ===================================================================
# ۳. ورکر پس‌زمینه ارزیابی وزنی ۵ سطحی توسط هوش مصنوعی (Fallback ایمن)
# ===================================================================

class _LocalAssessmentEvalWorker(QThread):
    """
    ورکر پس‌زمینه مبتنی بر QThread برای ارسال سوالات، سطح هدف (target_level)، ضرایب وزنی (weight)،
    پاسخ‌های کاربر و ai_rubric به مدل هوش مصنوعی.
    محاسبه امتیاز وزنی ۰ تا ۱۰۰ و قانون آستانه صعود و نزول (tier_recommendation: promote / stay / demote)
    را راستی‌آزمایی می‌کند.
    """
    result_ready = Signal(bool, dict, str)  # (success, profile_data_dict, error_message)

    def __init__(self, exam_payload: dict, model_id: str, parent=None):
        super().__init__(parent)
        self.exam_payload = dict(exam_payload or {})
        self.model_id = str(model_id or "")
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        if self._is_cancelled:
            return
        try:
            # ۱. اولویت اول: استفاده از تابع اختصاصی evaluate_skill_assessment در core.api_client
            if hasattr(api_client, "evaluate_skill_assessment"):
                res = api_client.evaluate_skill_assessment(self.exam_payload, model_id=self.model_id)
                if self._is_cancelled:
                    return
                if isinstance(res, tuple) and len(res) >= 2:
                    ok, data_or_err = res[0], res[1]
                    if ok and isinstance(data_or_err, dict):
                        ensured = self._ensure_five_tier_fields(data_or_err, self.exam_payload)
                        self.result_ready.emit(True, ensured, "")
                    else:
                        self.result_ready.emit(False, {}, str(data_or_err))
                    return
                elif isinstance(res, dict):
                    ensured = self._ensure_five_tier_fields(res, self.exam_payload)
                    self.result_ready.emit(True, ensured, "")
                    return

            # ۲. پشتیبان مستقیم: ارزیابی با پرامپت سیستم ASSESSMENT_EVALUATOR_PROMPT و دمای 0.2
            from core import prompts as core_prompts
            eval_system_prompt = getattr(
                core_prompts,
                "ASSESSMENT_EVALUATOR_PROMPT",
                self._default_evaluator_prompt()
            )
            user_json_str = json.dumps(self.exam_payload, ensure_ascii=False, indent=2)
            messages = [
                {"role": "system", "content": eval_system_prompt},
                {"role": "user", "content": f"داده‌های آزمون ۵ سطحی، ضرایب وزنی (weight) و پاسخ‌های کاربر جهت تحلیل:\n{user_json_str}"}
            ]

            ok, raw_reply = api_client.get_chat_response(messages, self.model_id, regen_mode="focused")
            if self._is_cancelled:
                return
            if not ok:
                self.result_ready.emit(False, {}, str(raw_reply))
                return

            parsed_profile = self._parse_and_normalize_ai_evaluation(raw_reply, self.exam_payload)
            self.result_ready.emit(True, parsed_profile, "")
        except Exception as e:
            traceback.print_exc()
            if not self._is_cancelled:
                self.result_ready.emit(False, {}, f"خطا در تحلیل آزمون تعیین سطح:\n{str(e)}")

    @staticmethod
    def _default_evaluator_prompt() -> str:
        return (
            "تو یک ارزیاب ارشد مهندسی نرم‌افزار هستی. سوالات آزمون ۵ سطحی (novice, beginner, intermediate, advanced, expert)، "
            "ضرایب وزنی هر سوال (weight: 1.0, 1.5, 2.0)، معیارهای تصحیح (ai_rubric) و پاسخ‌های کاربر را بررسی کن "
            "و فقط یک JSON معتبر با ساختار زیر برگردان:\n"
            "{\n"
            "  \"overall_score\": 0-100,\n"
            "  \"overall_level\": \"تازه‌کار | مبتدی | متوسط | پیشرفته | متخصص\",\n"
            "  \"target_level\": \"novice | beginner | intermediate | advanced | expert\",\n"
            "  \"tier_recommendation\": \"promote | stay | demote\",\n"
            "  \"radar_metrics\": {\n"
            "    \"تسلط سینتکس و مفاهیم\": 0-100,\n"
            "    \"حل مسئله و الگوریتم\": 0-100,\n"
            "    \"دیباگ و شکار باگ\": 0-100,\n"
            "    \"معماری و استاندارد کد\": 0-100,\n"
            "    \"ابزارها و عملیات (DevOps/Git)\": 0-100\n"
            "  },\n"
            "  \"language_scores\": [{\"name\": \"Python\", \"target_level\": \"intermediate\", \"claimed\": \"متوسط\", \"score\": 78, \"verified_level\": \"متوسط\", \"tier_recommendation\": \"stay\"}],\n"
            "  \"skill_scores\": [{\"name\": \"Git\", \"target_level\": \"intermediate\", \"claimed\": \"متوسط\", \"score\": 80, \"verified_level\": \"متوسط\", \"tier_recommendation\": \"stay\"}],\n"
            "  \"strengths\": [\"نقطه قوت ۱\", \"نقطه قوت ۲\"],\n"
            "  \"weaknesses\": [\"نقطه قابل بهبود ۱\", \"نقطه قابل بهبود ۲\"],\n"
            "  \"recommended_topics\": [\"موضوع پیشنهادی ۱\", \"موضوع پیشنهادی ۲\"],\n"
            "  \"mentor_summary\": \"تحلیل متنی جامع و دقیق از سطح واقعی کاربر برای تزریق مستقیم به سیستم پرامپت مربی هوش مصنوعی.\"\n"
            "}"
        )

    @classmethod
    def _compute_deterministic_weighted_scores(cls, payload: dict) -> Tuple[int, Dict[str, int]]:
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

    @classmethod
    def _ensure_five_tier_fields(cls, profile: dict, payload: dict) -> dict:
        """تکمیل و استانداردسازی فیلدهای ۵ سطحی (target_level، weight، tier_recommendation) روی خروجی ارزیاب."""
        out = dict(profile or {})
        det_overall, det_topics = cls._compute_deterministic_weighted_scores(payload)

        try:
            overall_score = int(round(float(out.get("overall_score", det_overall))))
        except (ValueError, TypeError):
            overall_score = det_overall
        overall_score = max(0, min(100, overall_score))
        out["overall_score"] = overall_score

        selected_langs = payload.get("selected_languages", {}) if isinstance(payload, dict) else {}
        selected_skills = payload.get("selected_skills", {}) if isinstance(payload, dict) else {}
        all_targets = list(selected_langs.values()) + list(selected_skills.values())
        primary_target = normalize_tier_key(out.get("target_level") or (all_targets[0] if all_targets else "intermediate"))
        out["target_level"] = primary_target

        # ثبت دقیق دسته‌های ارزیابی‌شده در نوبت جاری (جهت رندر بنر و ادغام ایمن در دیتابیس)
        out["tested_languages"] = list(selected_langs.keys())
        out["tested_skills"] = list(selected_skills.keys())

        # تعیین وضعیت صعود / تثبیت / نزول سراسری
        raw_rec = str(out.get("tier_recommendation", "")).strip().lower()
        if raw_rec not in ("promote", "stay", "demote"):
            raw_rec = compute_tier_recommendation(overall_score, primary_target)
        out["tier_recommendation"] = raw_rec
        out["recommended_next_level"] = get_adjacent_tier(primary_target, raw_rec) or primary_target

        if not out.get("overall_level"):
            out["overall_level"] = TIER_SHORT_LABELS.get(primary_target, "متوسط")

        # تکمیل اطلاعات سطح و پیشنهاد صعود/نزول برای هر زبان
        lang_scores = out.get("language_scores")
        if isinstance(lang_scores, list):
            for item in lang_scores:
                if isinstance(item, dict) and item.get("name"):
                    name = str(item["name"])
                    t_lvl = normalize_tier_key(item.get("target_level") or selected_langs.get(name, primary_target))
                    sc = int(item.get("score", det_topics.get(name, overall_score)))
                    item["target_level"] = t_lvl
                    item["claimed"] = TIER_SHORT_LABELS.get(t_lvl, item.get("claimed", "متوسط"))
                    item["tier_recommendation"] = item.get("tier_recommendation") or compute_tier_recommendation(sc, t_lvl)
                    if not item.get("verified_level"):
                        item["verified_level"] = TIER_SHORT_LABELS.get(t_lvl, "متوسط")

        skill_scores = out.get("skill_scores")
        if isinstance(skill_scores, list):
            for item in skill_scores:
                if isinstance(item, dict) and item.get("name"):
                    name = str(item["name"])
                    t_lvl = normalize_tier_key(item.get("target_level") or selected_skills.get(name, primary_target))
                    sc = int(item.get("score", det_topics.get(name, overall_score)))
                    item["target_level"] = t_lvl
                    item["claimed"] = TIER_SHORT_LABELS.get(t_lvl, item.get("claimed", "متوسط"))
                    item["tier_recommendation"] = item.get("tier_recommendation") or compute_tier_recommendation(sc, t_lvl)
                    if not item.get("verified_level"):
                        item["verified_level"] = TIER_SHORT_LABELS.get(t_lvl, "متوسط")

        return out

    @classmethod
    def _parse_and_normalize_ai_evaluation(cls, raw_text: str, payload: dict) -> dict:
        cleaned = str(raw_text or "").strip()
        import re
        cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL | re.IGNORECASE).strip()

        parsed = {}
        if hasattr(api_client, "_sanitize_and_parse_json"):
            parsed = api_client._sanitize_and_parse_json(cleaned)

        if not parsed:
            start_i = cleaned.find("{")
            end_i = cleaned.rfind("}")
            if start_i != -1 and end_i != -1 and end_i > start_i:
                try:
                    parsed = json.loads(cleaned[start_i:end_i + 1], strict=False)
                except Exception:
                    parsed = {}

        det_overall, det_topics = cls._compute_deterministic_weighted_scores(payload)
        overall_score = int(parsed.get("overall_score", det_overall))
        overall_score = max(0, min(100, overall_score))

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
            "strengths": parsed.get("strengths") if isinstance(parsed.get("strengths"), list) else ["درک مناسب مفاهیم و منطق برنامه‌نویسی در سطح هدف"],
            "weaknesses": parsed.get("weaknesses") if isinstance(parsed.get("weaknesses"), list) else ["نیاز به تمرین بیشتر در سوالات با ضریب سختی بالا (2.0) و سناریوهای لبه"],
            "recommended_topics": parsed.get("recommended_topics") if isinstance(parsed.get("recommended_topics"), list) else ["طراحی پروژه‌های عملی با رعایت اصول Clean Code"],
            "mentor_summary": mentor_summary,
            "evaluated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        return cls._ensure_five_tier_fields(base_result, payload)


# ===================================================================
# ۴. کلاس اصلی AssessmentPanel (مبتنی بر QStackedWidget چهارحالته ۵ سطحی)
# ===================================================================

class AssessmentPanel(QWidget):
    """
    پنل تمام‌عرض آزمون تعیین سطح ۵ سطحی ایزوله و کارنامه مهارتی با محدودیت ظرفیت قطعی:
      - حداکثر ۱ زبان برنامه‌نویسی (۱۰ سوال) — انتخاب انحصاری رادیویی قابل لغو
      - حداکثر ۳ مهارت توسعه (هر کدام ۵ سوال) — انتخاب چندگانه آزاد تا سقف ۳ مورد
      - مجموع کل آزمون: ۵ تا ۲۵ سوال (سقف سخت ۲۵ سوال)
    شامل ۴ صفحه داخلی در QStackedWidget:
      0: صفحه انتخاب زبان، مهارت‌ها و سطح هدف از میان ۵ سطح (تازه‌کار تا متخصص)
      1: ویزارد مرحله‌ای پاسخ‌گویی به سوالات وزنی (همراه با نوار ناوبری ۲۵ دکمه‌ای بدون شکستگی)
      2: صفحه انیمیشن اسکلت لودینگ حین تحلیل هوش مصنوعی
      3: نمای WebEngine داشبورد نموداری کارنامه ۵ سطحی همراه با دکمه عملیاتی ارتقا/بازارزیابی سطح
    """
    back_to_chat_requested = Signal()
    profile_updated = Signal(dict)

    VIEW_SELECTION = 0
    VIEW_WIZARD = 1
    VIEW_LOADING = 2
    VIEW_RESULTS = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("assessmentPanel")
        self.setLayoutDirection(Qt.RightToLeft)

        # وضعیت داخلی آزمون جاری
        self.language_cards: Dict[str, SkillSelectorCard] = {}
        self.skill_cards: Dict[str, SkillSelectorCard] = {}
        self.question_nav_buttons: List[QPushButton] = []
        self.exam_questions: List[Dict[str, Any]] = []
        self.user_answers: Dict[int, Any] = {}
        self.current_q_index: int = 0
        self.current_profile: Optional[dict] = None
        self._pending_recommended_tier: Optional[str] = None
        self._last_exam_selection: Tuple[Dict[str, str], Dict[str, str]] = ({}, {})

        self._active_worker: Optional[QThread] = None
        self._results_web_loaded = False

        ensure_local_assets()
        self._build_ui()
        self._load_existing_profile_on_init()
        self.reload_theme()

    # -----------------------------------------------------------------
    # ساخت رابط کاربری و نوار هدر مشترک + ۴ نمای داخلی
    # -----------------------------------------------------------------

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(20, 10, 20, 15)
        root_layout.setSpacing(12)

        # هدر بالای صفحه آزمون (عنوان، دکمه مشاهده کارنامه قبلی، انتخاب مدل ارزیاب و دکمه بازگشت به چت)
        self.header_frame = QFrame()
        self.header_frame.setObjectName("assessmentHeaderFrame")
        header_layout = QHBoxLayout(self.header_frame)
        header_layout.setContentsMargins(16, 10, 16, 10)
        header_layout.setSpacing(12)

        self.header_title_lbl = QLabel("🎯 آزمون هوشمند تعیین سطح ۵ مرحله‌ای و پروفایل مهارتی")
        self.header_title_lbl.setObjectName("activeChatLabel")

        header_layout.addWidget(self.header_title_lbl)
        header_layout.addStretch(1)

        model_lbl = QLabel("مدل ارزیاب:")
        model_lbl.setObjectName("fieldLabel")
        header_layout.addWidget(model_lbl)

        self.eval_model_combo = QComboBox()
        self.eval_model_combo.setLayoutDirection(Qt.LeftToRight)
        self.eval_model_combo.setMinimumWidth(135)
        for m_name in config.AVAILABLE_MODELS.keys():
            self.eval_model_combo.addItem(m_name)
        header_layout.addWidget(self.eval_model_combo)

        self.btn_view_saved_profile = QPushButton("📊 مشاهده آخرین کارنامه")
        self.btn_view_saved_profile.setCursor(Qt.PointingHandCursor)
        self.btn_view_saved_profile.clicked.connect(self._show_saved_profile_view)
        self.btn_view_saved_profile.hide()
        header_layout.addWidget(self.btn_view_saved_profile)

        self.btn_back_to_chat = QPushButton(" بازگشت به محیط گفتگو ↩")
        self.btn_back_to_chat.setObjectName("newChatBtn")
        self.btn_back_to_chat.setCursor(Qt.PointingHandCursor)
        self.btn_back_to_chat.clicked.connect(self._on_back_to_chat_clicked)
        header_layout.addWidget(self.btn_back_to_chat)

        root_layout.addWidget(self.header_frame)

        # استک مرکزی ۴ حالته
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_selection_view())   # Index 0
        self.stack.addWidget(self._build_wizard_view())      # Index 1
        self.stack.addWidget(self._build_loading_view())     # Index 2
        self.stack.addWidget(self._build_results_view())     # Index 3

        root_layout.addWidget(self.stack, stretch=1)

    # -----------------------------------------------------------------
    # نمای ۰: صفحه خوداظهاری تخصص‌ها با محدودیت ۱ زبان + ۳ مهارت (Selection View)
    # -----------------------------------------------------------------

    def _build_selection_view(self) -> QWidget:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(6, 4, 12, 10)
        c_layout.setSpacing(16)

        # بنر راهنمای بالای صفحه انتخاب + توضیح دقیق قانون ظرفیت (۱ زبان + ۳ مهارت = ۵ تا ۲۵ سوال)
        self.intro_banner = QFrame()
        self.intro_banner.setObjectName("assessmentIntroBanner")
        banner_layout = QVBoxLayout(self.intro_banner)
        banner_layout.setContentsMargins(18, 14, 18, 14)
        banner_layout.setSpacing(8)

        self.intro_title = QLabel("تخصص‌ها و سطح هدف خود را از میان ۵ سطح استاندارد انتخاب کنید")
        self.intro_title.setStyleSheet("font-size: 15px; font-weight: bold; background: transparent; border: none;")

        self.intro_desc = QLabel(
            f"برای حفظ تمرکز و حداکثر دقت ارزیابی، در هر نوبت آزمون می‌توانید حداکثر {MAX_LANGUAGES_PER_EXAM} زبان برنامه‌نویسی "
            f"({QUESTIONS_PER_LANGUAGE} سوال، سقف ۱۵ امتیاز خام) و ۰ تا {MAX_SKILLS_PER_EXAM} مهارت توسعه "
            f"(هر مهارت {QUESTIONS_PER_SKILL} سوال، سقف ۷.۵ امتیاز خام) — در مجموع ۵ تا {MAX_TOTAL_QUESTIONS_PER_EXAM} سوال ایزوله — انتخاب کنید. "
            "نتایج زبان‌های آزمون‌داده‌شده در نوبت‌های مختلف به‌صورت خودکار در پروفایل شما ادغام و حفظ می‌شوند."
        )
        self.intro_desc.setWordWrap(True)
        self.intro_desc.setStyleSheet("font-size: 12.5px; background: transparent; border: none;")

        # نوار راهنمای سریع ۵ سطح ایزوله
        tiers_guide_row = QHBoxLayout()
        tiers_guide_row.setSpacing(8)
        self.tier_guide_badges: List[QLabel] = []
        for t_key in TIER_ORDER:
            lbl = QLabel(f"• {TIER_SHORT_LABELS[t_key]}: {TIER_KNOWLEDGE_SCOPE[t_key].replace('محدوده دانش: ', '')}")
            lbl.setObjectName("tierGuideChip")
            lbl.setWordWrap(True)
            self.tier_guide_badges.append(lbl)
            tiers_guide_row.addWidget(lbl, stretch=1)

        banner_layout.addWidget(self.intro_title)
        banner_layout.addWidget(self.intro_desc)
        banner_layout.addLayout(tiers_guide_row)
        c_layout.addWidget(self.intro_banner)

        # بخش اول: ۷ زبان برنامه‌نویسی استاندارد (انتخاب انحصاری حداکثر ۱ مورد - رادیویی قابل لغو)
        lang_header_row = QHBoxLayout()
        lang_header_row.setSpacing(10)
        lang_header = QLabel(
            f"۱. زبان برنامه‌نویسی (انتخاب انحصاری ۰ یا {MAX_LANGUAGES_PER_EXAM} زبان — {QUESTIONS_PER_LANGUAGE} سوال ایزوله | کلیک مجدد برای لغو):"
        )
        lang_header.setObjectName("sectionTitle")
        self.lang_count_badge = QLabel(f"۰ / {MAX_LANGUAGES_PER_EXAM} زبان")
        self.lang_count_badge.setObjectName("selectionCountBadge")
        lang_header_row.addWidget(lang_header)
        lang_header_row.addStretch(1)
        lang_header_row.addWidget(self.lang_count_badge)
        c_layout.addLayout(lang_header_row)

        lang_grid = QGridLayout()
        lang_grid.setSpacing(12)
        for idx, lang_meta in enumerate(PROGRAMMING_LANGUAGES_META):
            card = SkillSelectorCard(lang_meta, is_language=True)
            card.card_toggled.connect(self._on_language_card_toggled)
            card.selection_changed.connect(self._update_selection_summary)
            self.language_cards[lang_meta["id"]] = card
            row, col = divmod(idx, 3)
            lang_grid.addWidget(card, row, col)
        c_layout.addLayout(lang_grid)

        # بخش دوم: ۳ مهارت عملیاتی توسعه (Git, GitHub, Docker - انتخاب چندگانه تا ۳ مورد)
        skill_header_row = QHBoxLayout()
        skill_header_row.setSpacing(10)
        skill_header = QLabel(
            f"۲. مهارت‌های توسعه و استقرار (انتخاب چندگانه ۰ تا {MAX_SKILLS_PER_EXAM} مهارت — هر مهارت {QUESTIONS_PER_SKILL} سوال ایزوله):"
        )
        skill_header.setObjectName("sectionTitle")
        self.skill_count_badge = QLabel(f"۰ / {MAX_SKILLS_PER_EXAM} مهارت")
        self.skill_count_badge.setObjectName("selectionCountBadge")
        skill_header_row.addWidget(skill_header)
        skill_header_row.addStretch(1)
        skill_header_row.addWidget(self.skill_count_badge)
        c_layout.addLayout(skill_header_row)

        skill_grid = QGridLayout()
        skill_grid.setSpacing(12)
        for idx, sk_meta in enumerate(DEV_SKILLS_META):
            card = SkillSelectorCard(sk_meta, is_language=False)
            card.card_toggled.connect(self._on_skill_card_toggled)
            card.selection_changed.connect(self._update_selection_summary)
            self.skill_cards[sk_meta["id"]] = card
            skill_grid.addWidget(card, 0, idx)
        c_layout.addLayout(skill_grid)

        c_layout.addStretch(1)
        scroll.setWidget(container)
        page_layout.addWidget(scroll, stretch=1)

        # نوار پایینی شروع آزمون با شمارنده زنده ۵ تا ۲۵ سوال
        self.selection_footer = QFrame()
        self.selection_footer.setObjectName("assessmentFooterBar")
        footer_layout = QHBoxLayout(self.selection_footer)
        footer_layout.setContentsMargins(18, 12, 18, 12)
        footer_layout.setSpacing(12)

        summary_col = QVBoxLayout()
        summary_col.setContentsMargins(0, 0, 0, 0)
        summary_col.setSpacing(2)

        self.live_question_counter_lbl = QLabel(f"۰ از {MAX_TOTAL_QUESTIONS_PER_EXAM} سوال")
        self.live_question_counter_lbl.setObjectName("liveQuestionCounter")

        self.selection_summary_lbl = QLabel("برای شروع آزمون، یک زبان برنامه‌نویسی یا حداقل یک مهارت توسعه را انتخاب کنید.")
        self.selection_summary_lbl.setObjectName("selectionSummarySub")

        summary_col.addWidget(self.live_question_counter_lbl)
        summary_col.addWidget(self.selection_summary_lbl)

        self.btn_start_exam = QPushButton("🚀 شروع آزمون تعیین سطح")
        self.btn_start_exam.setObjectName("submitBtn")
        self.btn_start_exam.setFixedSize(220, 42)
        self.btn_start_exam.setCursor(Qt.PointingHandCursor)
        self.btn_start_exam.clicked.connect(self.start_assessment_exam)

        footer_layout.addLayout(summary_col, stretch=1)
        footer_layout.addWidget(self.btn_start_exam)

        page_layout.addWidget(self.selection_footer)

        # انتخاب پیش‌فرض Python در سطح متوسط برای راحتی کاربر در شروع اولیه (قابل لغو با کلیک مجدد)
        if "Python" in self.language_cards:
            self.language_cards["Python"].set_selected(True, "intermediate", emit_signal=False)
        self._update_selection_summary()

        return page

    # -----------------------------------------------------------------
    # نمای ۱: ویزارد مرحله‌ای اجرای آزمون ایزوله + نوار ناوبری ۲۵ دکمه‌ای (Exam Wizard View)
    # -----------------------------------------------------------------

    def _build_wizard_view(self) -> QWidget:
        page = QWidget()
        outer_layout = QVBoxLayout(page)
        outer_layout.setContentsMargins(32, 8, 32, 8)
        outer_layout.setSpacing(12)

        # کارت مرکزی شناور سوال با سایه عمیق
        self.wizard_card = QFrame()
        self.wizard_card.setObjectName("wizardCentralCard")

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setColor(QColor(0, 0, 0, 110))
        shadow.setOffset(0, 8)
        self.wizard_card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.wizard_card)
        card_layout.setContentsMargins(24, 18, 24, 18)
        card_layout.setSpacing(12)

        # نوار بالای کارت: بج موضوع + سطح هدف + نوع سوال + ضریب وزنی + شمارنده سوال
        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)

        self.q_topic_badge = QLabel("Python")
        self.q_topic_badge.setObjectName("wizardTopicBadge")

        self.q_tier_badge = QLabel("سطح: متوسط")
        self.q_tier_badge.setObjectName("wizardTierBadge")

        self.q_type_badge = QLabel("چهارگزینه‌ای سناریومحور")
        self.q_type_badge.setObjectName("wizardTypeBadge")

        self.q_weight_badge = QLabel("ضریب: ۱.۵ (متوسط)")
        self.q_weight_badge.setObjectName("wizardWeightBadge")

        self.q_counter_lbl = QLabel("سوال ۱ از ۱۰")
        self.q_counter_lbl.setObjectName("wizardCounterLabel")

        meta_row.addWidget(self.q_topic_badge)
        meta_row.addWidget(self.q_tier_badge)
        meta_row.addWidget(self.q_type_badge)
        meta_row.addWidget(self.q_weight_badge)
        meta_row.addStretch(1)
        meta_row.addWidget(self.q_counter_lbl)
        card_layout.addLayout(meta_row)

        # نوار پیشرفت باریک (Progress Bar)
        self.progress_track = QFrame()
        self.progress_track.setFixedHeight(7)
        self.progress_track.setObjectName("wizardProgressTrack")
        track_layout = QHBoxLayout(self.progress_track)
        track_layout.setContentsMargins(0, 0, 0, 0)

        self.progress_fill = QFrame()
        self.progress_fill.setFixedHeight(7)
        self.progress_fill.setObjectName("wizardProgressFill")
        track_layout.addWidget(self.progress_fill)
        track_layout.addStretch(1)
        card_layout.addWidget(self.progress_track)

        # نوار ناوبری عددی سوالات (پشتیبانی کامل تا ۲۵ دکمه در چیدمان گرید متوازن بدون شکستگی)
        self.question_nav_frame = QFrame()
        self.question_nav_frame.setObjectName("questionNavFrame")
        nav_frame_outer = QVBoxLayout(self.question_nav_frame)
        nav_frame_outer.setContentsMargins(10, 7, 10, 7)
        nav_frame_outer.setSpacing(4)

        self.question_nav_grid = QGridLayout()
        self.question_nav_grid.setContentsMargins(0, 0, 0, 0)
        self.question_nav_grid.setHorizontalSpacing(5)
        self.question_nav_grid.setVerticalSpacing(5)
        self.question_nav_grid.setAlignment(Qt.AlignCenter)

        nav_frame_outer.addLayout(self.question_nav_grid)
        card_layout.addWidget(self.question_nav_frame)

        # اسکرول داخلی برای متن سوال، قطعه کد و گزینه‌ها
        q_scroll = QScrollArea()
        q_scroll.setWidgetResizable(True)
        q_scroll.setFrameShape(QFrame.NoFrame)
        q_scroll.setStyleSheet("background: transparent;")

        q_body = QWidget()
        q_body.setStyleSheet("background: transparent;")
        self.q_body_layout = QVBoxLayout(q_body)
        self.q_body_layout.setContentsMargins(4, 6, 8, 6)
        self.q_body_layout.setSpacing(14)

        # صورت سوال
        self.q_prompt_lbl = QLabel("")
        self.q_prompt_lbl.setWordWrap(True)
        self.q_prompt_lbl.setAlignment(RIGHT | Qt.AlignTop)
        self.q_prompt_lbl.setObjectName("wizardQuestionPrompt")
        self.q_body_layout.addWidget(self.q_prompt_lbl)

        # باکس نمایش کد با فونت Monospace (مخصوص سوالات شکار باگ یا تحلیل کد)
        self.q_code_box = QTextEdit()
        self.q_code_box.setReadOnly(True)
        self.q_code_box.setObjectName("wizardCodeBox")
        self.q_code_box.setLayoutDirection(Qt.LeftToRight)
        self.q_code_box.setMinimumHeight(120)
        self.q_code_box.setMaximumHeight(210)
        self.q_code_box.hide()
        self.q_body_layout.addWidget(self.q_code_box)

        # نگهدارنده کارت‌های رادیویی چهارگزینه‌ای
        self.options_container = QWidget()
        self.options_container.setStyleSheet("background: transparent;")
        self.options_layout = QVBoxLayout(self.options_container)
        self.options_layout.setContentsMargins(0, 0, 0, 0)
        self.options_layout.setSpacing(10)
        self.q_body_layout.addWidget(self.options_container)

        # کادر پاسخ تشریحی کوتاه با ارتفاع پویا و Focus Ring
        self.short_answer_box = QTextEdit()
        self.short_answer_box.setObjectName("wizardShortAnswer")
        self.short_answer_box.setPlaceholderText(
            "پاسخ فنی، تحلیل یا راه‌حل خود را در چند سطر بنویسید (موتور هوش مصنوعی منطق پاسخ شما را بر اساس معیار ارزیابی و ضریب سوال بررسی می‌کند)..."
        )
        force_rtl(self.short_answer_box)
        self.short_answer_box.setMinimumHeight(110)
        self.short_answer_box.setMaximumHeight(210)
        self.short_answer_box.textChanged.connect(self._on_short_answer_changed)
        self.short_answer_box.hide()
        self.q_body_layout.addWidget(self.short_answer_box)

        self.q_body_layout.addStretch(1)
        q_scroll.setWidget(q_body)
        card_layout.addWidget(q_scroll, stretch=1)

        # نوار دکمه‌های ناوبری ویزارد (سوال قبلی، انصراف، سوال بعدی / ثبت نهایی)
        nav_row = QHBoxLayout()
        nav_row.setSpacing(10)

        self.btn_cancel_exam = QPushButton("انصراف و تغییر تخصص‌ها")
        self.btn_cancel_exam.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_exam.clicked.connect(self._cancel_active_exam)

        self.btn_prev_q = QPushButton("➔ سوال قبلی")
        self.btn_prev_q.setCursor(Qt.PointingHandCursor)
        self.btn_prev_q.clicked.connect(self._go_prev_question)

        self.btn_next_q = QPushButton("سوال بعدی ⬅")
        self.btn_next_q.setObjectName("submitBtn")
        self.btn_next_q.setFixedSize(195, 38)
        self.btn_next_q.setCursor(Qt.PointingHandCursor)
        self.btn_next_q.clicked.connect(self._go_next_or_finish_exam)

        nav_row.addWidget(self.btn_cancel_exam)
        nav_row.addStretch(1)
        nav_row.addWidget(self.btn_prev_q)
        nav_row.addWidget(self.btn_next_q)
        card_layout.addLayout(nav_row)

        outer_layout.addWidget(self.wizard_card, stretch=1)
        return page

    # -----------------------------------------------------------------
    # نمای ۲: صفحه انیمیشن اسکلت لودینگ حین تحلیل مدل (Loading View)
    # -----------------------------------------------------------------

    def _build_loading_view(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(60, 40, 60, 40)
        layout.setSpacing(18)
        layout.addStretch(1)

        self.loading_card = QFrame()
        self.loading_card.setObjectName("assessmentLoadingCard")
        c_layout = QVBoxLayout(self.loading_card)
        c_layout.setContentsMargins(30, 28, 30, 28)
        c_layout.setSpacing(16)

        self.loading_title_lbl = QLabel("🧠 هوش مصنوعی در حال تصحیح وزنی و ترسیم کارنامه ۵ سطحی شماست...")
        self.loading_title_lbl.setAlignment(Qt.AlignCenter)
        self.loading_title_lbl.setStyleSheet("font-size: 17px; font-weight: bold; background: transparent; border: none;")

        self.loading_sub_lbl = QLabel(
            "پاسخ‌های چهارگزینه‌ای، شکار باگ و تشریحی شما بر اساس ضرایب سختی (۱.۰، ۱.۵ و ۲.۰) و معیارهای مهندسی (ai_rubric) "
            "در حال ارزیابی و نرمال‌سازی به مقیاس ۰ تا ۱۰۰ هستند.\nلطفاً چند ثانیه صبر کنید..."
        )
        self.loading_sub_lbl.setAlignment(Qt.AlignCenter)
        self.loading_sub_lbl.setWordWrap(True)
        self.loading_sub_lbl.setStyleSheet("font-size: 13px; background: transparent; border: none;")

        self.shimmer_widget = AssessmentShimmerWidget(self.loading_card)

        c_layout.addWidget(self.loading_title_lbl)
        c_layout.addWidget(self.loading_sub_lbl)
        c_layout.addWidget(self.shimmer_widget)

        layout.addWidget(self.loading_card)
        layout.addStretch(1)
        return page

    # -----------------------------------------------------------------
    # نمای ۳: داشبورد نموداری کارنامه ۵ سطحی در WebEngine (Results View)
    # -----------------------------------------------------------------

    def _build_results_view(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.results_web_view = QWebEngineView(page)
        try:
            settings = self.results_web_view.settings()
            settings.setFontSize(QWebEngineSettings.FontSize.DefaultFontSize, 15)
            settings.setFontSize(QWebEngineSettings.FontSize.DefaultFixedFontSize, 13)
            settings.setFontSize(QWebEngineSettings.FontSize.MinimumFontSize, 10)
        except Exception:
            pass

        self.results_web_page = AssessmentResultsWebPage(self.results_web_view)
        self.results_web_page.setBackgroundColor(Qt.transparent)
        self.results_web_page.tier_action_clicked.connect(self._on_web_tier_action_clicked)
        self.results_web_view.setPage(self.results_web_page)
        self.results_web_view.loadFinished.connect(self._on_results_web_loaded)

        layout.addWidget(self.results_web_view, stretch=1)

        # نوار عملیات پایین کارنامه (شامل دکمه هوشمند صعود/نزول سطح، آزمون مجدد و بازگشت به چت)
        self.results_footer = QFrame()
        self.results_footer.setObjectName("assessmentFooterBar")
        f_layout = QHBoxLayout(self.results_footer)
        f_layout.setContentsMargins(18, 10, 18, 10)
        f_layout.setSpacing(10)

        self.saved_status_lbl = QLabel(
            "✅ این پروفایل مهارتی در پایگاه داده ذخیره و با تاریخچه زبان‌های قبلی شما ادغام شده است."
        )
        self.saved_status_lbl.setObjectName("fieldLabel")

        # دکمه عملیاتی هوشمند برای آغاز مستقیم آزمون سطح پیشنهادی (در صورت دریافت promote یا demote)
        self.btn_recommended_tier_exam = QPushButton("🚀 شرکت در آزمون سطح پیشنهادی")
        self.btn_recommended_tier_exam.setObjectName("recommendedTierBtn")
        self.btn_recommended_tier_exam.setFixedHeight(38)
        self.btn_recommended_tier_exam.setCursor(Qt.PointingHandCursor)
        self.btn_recommended_tier_exam.clicked.connect(self._start_recommended_tier_exam)
        self.btn_recommended_tier_exam.hide()

        self.btn_retake_exam = QPushButton("🔄 ویرایش تخصص‌ها / آزمون مجدد")
        self.btn_retake_exam.setCursor(Qt.PointingHandCursor)
        self.btn_retake_exam.clicked.connect(self._switch_to_selection_view)

        self.btn_finish_to_chat = QPushButton("💬 شروع گفتگو با پروفایل جدید")
        self.btn_finish_to_chat.setObjectName("submitBtn")
        self.btn_finish_to_chat.setFixedSize(205, 38)
        self.btn_finish_to_chat.setCursor(Qt.PointingHandCursor)
        self.btn_finish_to_chat.clicked.connect(self._on_back_to_chat_clicked)

        f_layout.addWidget(self.saved_status_lbl)
        f_layout.addStretch(1)
        f_layout.addWidget(self.btn_recommended_tier_exam)
        f_layout.addWidget(self.btn_retake_exam)
        f_layout.addWidget(self.btn_finish_to_chat)

        layout.addWidget(self.results_footer)
        return page

    # -----------------------------------------------------------------
    # منطق محدودیت انتخاب در UI (انتخاب انحصاری زبان + انتخاب چندگانه تا ۳ مهارت)
    # -----------------------------------------------------------------

    def _on_language_card_toggled(self, item_id: str, is_selected: bool):
        """
        اعمال رفتار رادیویی قابل لغو (Exclusive Toggle) برای ۷ زبان برنامه‌نویسی:
        - با انتخاب یک زبان جدید، زبان فعال قبلی به‌صورت خودکار لغو می‌شود (حداکثر MAX_LANGUAGES_PER_EXAM = 1).
        - کلیک مجدد روی زبان فعال آن را از انتخاب خارج می‌کند تا امکان برگزاری آزمون صرفاً مهارتی وجود داشته باشد.
        """
        if is_selected:
            selected_langs = [cid for cid, card in self.language_cards.items() if card.is_selected]
            if len(selected_langs) > MAX_LANGUAGES_PER_EXAM:
                for cid, card in self.language_cards.items():
                    if cid != item_id and card.is_selected:
                        card.set_selected(False, emit_signal=False)
        self._update_selection_summary()

    def _on_skill_card_toggled(self, item_id: str, is_selected: bool):
        """اعمال سقف انتخاب هم‌زمان مهارت‌ها تا حداکثر MAX_SKILLS_PER_EXAM (۳ مهارت)."""
        if is_selected:
            selected_skills = [cid for cid, card in self.skill_cards.items() if card.is_selected]
            if len(selected_skills) > MAX_SKILLS_PER_EXAM:
                target_card = self.skill_cards.get(item_id)
                if target_card:
                    target_card.set_selected(False, emit_signal=False)
                QMessageBox.information(
                    self,
                    "سقف انتخاب مهارت",
                    f"در هر نوبت آزمون می‌توانید حداکثر {MAX_SKILLS_PER_EXAM} مهارت توسعه را به‌صورت هم‌زمان انتخاب کنید."
                )
        self._update_selection_summary()

    def _get_selected_specialties(self) -> Tuple[Dict[str, str], Dict[str, str]]:
        """خروجی: (دیکشنری زبان انتخاب‌شده [۰ یا ۱ مورد], دیکشنری مهارت‌های انتخاب‌شده [۰ تا ۳ مورد])"""
        langs = {
            cid: normalize_tier_key(card.claimed_level)
            for cid, card in self.language_cards.items()
            if card.is_selected
        }
        skills = {
            cid: normalize_tier_key(card.claimed_level)
            for cid, card in self.skill_cards.items()
            if card.is_selected
        }
        return langs, skills

    def _update_selection_summary(self):
        """به‌روزرسانی شمارنده زنده تعداد سوالات (۵ تا ۲۵)، نشانگرهای بخش‌ها و وضعیت دکمه شروع آزمون."""
        langs, skills = self._get_selected_specialties()
        lang_count = len(langs)
        skill_count = len(skills)
        total_items = lang_count + skill_count

        expected_q_count = (lang_count * QUESTIONS_PER_LANGUAGE) + (skill_count * QUESTIONS_PER_SKILL)
        expected_raw_score = (lang_count * MAX_RAW_SCORE_PER_LANGUAGE) + (skill_count * MAX_RAW_SCORE_PER_SKILL)

        if hasattr(self, "lang_count_badge"):
            self.lang_count_badge.setText(f"{lang_count} / {MAX_LANGUAGES_PER_EXAM} زبان")
        if hasattr(self, "skill_count_badge"):
            self.skill_count_badge.setText(f"{skill_count} / {MAX_SKILLS_PER_EXAM} مهارت")

        if total_items == 0:
            self.live_question_counter_lbl.setText(f"تعداد سوالات آزمون: ۰ از {MAX_TOTAL_QUESTIONS_PER_EXAM} سوال")
            self.selection_summary_lbl.setText("برای شروع آزمون، حداقل یک زبان برنامه‌نویسی یا یک مهارت توسعه انتخاب کنید.")
            self.btn_start_exam.setEnabled(False)
            self.btn_start_exam.setText("🚀 شروع آزمون تعیین سطح")
        else:
            parts = []
            for k, lvl in langs.items():
                parts.append(f"{k} ({TIER_SHORT_LABELS.get(lvl, lvl)} • {QUESTIONS_PER_LANGUAGE} سوال)")
            for k, lvl in skills.items():
                parts.append(f"{k} ({TIER_SHORT_LABELS.get(lvl, lvl)} • {QUESTIONS_PER_SKILL} سوال)")

            mode_label = "آزمون ترکیبی زبان + مهارت" if (lang_count and skill_count) else (
                "آزمون تخصصی زبان" if lang_count else "آزمون صرفاً مهارتی"
            )
            self.live_question_counter_lbl.setText(
                f"📊 {mode_label}: {expected_q_count} از {MAX_TOTAL_QUESTIONS_PER_EXAM} سوال (سقف امتیاز خام: {expected_raw_score:g})"
            )
            self.selection_summary_lbl.setText("انتخاب فعلی: " + "  |  ".join(parts))
            self.btn_start_exam.setEnabled(True)
            self.btn_start_exam.setText(f"🚀 شروع آزمون ({expected_q_count} سوال)")

    # -----------------------------------------------------------------
    # استخراج ایزوله سوالات از بانک ۵ سطحی (دقیقاً ۱۰ سوال زبان / ۵ سوال مهارت)
    # -----------------------------------------------------------------

    def _fetch_isolated_tier_questions(self, selected_langs: Dict[str, str], selected_skills: Dict[str, str]) -> List[Dict[str, Any]]:
        """
        فراخوانی تابع build_assessment_exam از ماژول data/question_bank.py (همراه با اعتبارسنجی ظرفیت)
        برای استخراج دقیقاً ۱۰ سوال برای زبان و ۵ سوال برای هر مهارت منحصراً از مخزن سطح هدف.
        """
        combined_claims: Dict[str, str] = {}
        combined_claims.update(selected_langs)
        combined_claims.update(selected_skills)

        # ۱. اولویت اول: فراخوانی مستقیم موتور استاندارد data/question_bank.py
        if question_bank is not None and hasattr(question_bank, "build_assessment_exam"):
            # نگاشت کلیدهای نمایشی (مانند HTML) به کلیدهای استاندارد JSON (مانند html_css)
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
                return self._normalize_questions_list(result, combined_claims)

        # ۲. تلاش دوم: بارگذاری تنبل (Lazy Loading) مستقیم از پوشه data/questions/<category>.json در صورت وجود
        questions_from_json = self._lazy_load_from_questions_dir(selected_langs, selected_skills)
        if questions_from_json:
            return self._normalize_questions_list(questions_from_json, combined_claims)

        # ۳. پشتیبان ایمن داخلی (تولید سهمیه دقیق ۱۰ سوال زبان و ۵ سوال مهارت در نبود فایل‌های JSON)
        return self._generate_fallback_questions(selected_langs, selected_skills)

    @staticmethod
    def _lazy_load_from_questions_dir(selected_langs: Dict[str, str], selected_skills: Dict[str, str]) -> List[Dict[str, Any]]:
        """بارگذاری تنبل مستقیم از فایل‌های JSON در پوشه data/questions/ در صورت وجود."""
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
    def _normalize_questions_list(raw_questions: list, claims_map: Dict[str, str]) -> List[Dict[str, Any]]:
        """
        نرمال‌سازی کامل ساختار سوالات دریافتی از question_bank.py یا فایل‌های JSON:
        - یکسان‌سازی کلید `category` (کلید استاندارد JSON) و `topic` (نام نمایشی زبان/مهارت برای UI و کارنامه)
        - حفظ کلید `sub_topic` (مبحث جزئی سوال) و یکسان‌سازی نوع سوال `bug_trap`
        - همگام‌سازی قطعی `correct_answer` (رشته گزینه صحیح) و `correct_option` (ایندکس عددی در لیست options)
        """
        normalized = []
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
                "ai_rubric": str(q.get("ai_rubric", q.get("rubric", "بررسی دقت فنی، درک مفاهیم و تحلیل مهندسی پاسخ کاربر."))),
            })
        return normalized[:MAX_TOTAL_QUESTIONS_PER_EXAM]

    @staticmethod
    def _generate_fallback_questions(selected_langs: Dict[str, str], selected_skills: Dict[str, str]) -> List[Dict[str, Any]]:
        """
        تولید سوالات استاندارد پشتیبان در نبود فایل‌های JSON با رعایت دقیق سهمیه و ضرایب:
          - هر زبان: ۱۰ سوال (۳ آسان × ۱.۰، ۴ متوسط × ۱.۵، ۳ سخت × ۲.۰ | ۶ mcq، ۲ bug_trap، ۲ short_answer)
          - هر مهارت: ۵ سوال (۱ آسان × ۱.۰، ۳ متوسط × ۱.۵، ۱ سخت × ۲.۰ | ۳ mcq، ۱ bug_trap، ۱ short_answer)
        """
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
                        "توقف فوری کل برنامه بدون ثبت لاگ در اولین خطای ورودی"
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
                        "ai_rubric": f"سنجش درک اصول مهندسی در {topic} برای سطح {t_fa}."
                    })
                elif q_type == "bug_trap":
                    opts = [
                        "عدم آزادسازی قطعی منابع در مسیرهای خروج زودهنگام یا بروز استثنا",
                        "طولانی بودن نام متغیرهای محلی",
                        "نوشتن کامنت در بالای توابع اصلی",
                        "مقداردهی اولیه متغیرها پیش از حلقه"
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
                        "ai_rubric": f"سنجش مهارت شکار باگ در {topic} (ضریب {w:g})."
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
                        "ai_rubric": f"بررسی عمق تسلط عملی و انطباق استدلال با سطح {t_fa} (ضریب {w:g})."
                    })

        return questions[:MAX_TOTAL_QUESTIONS_PER_EXAM]

    # -----------------------------------------------------------------
    # ساخت و بروزرسانی نوار ناوبری ۲۵ دکمه‌ای صفحه آزمون بدون شکستگی چیدمان
    # -----------------------------------------------------------------

    def _rebuild_question_nav_bar(self):
        """
        ساخت نوار ناوبری عددی سوالات (۵ تا ۲۵ دکمه) با چیدمان گرید متوازن:
        - برای ۵ یا ۱۰ سوال: یک ردیف تمیز و وسط‌چین.
        - برای ۱۵، ۲۰ یا ۲۵ سوال: حداکثر ۱۳ دکمه در هر ردیف (۲ ردیف منظم) تا در هیچ عرض پنجره‌ای
          چیدمان نشکند و اسکرول افقی مزاحم ایجاد نشود.
        """
        while self.question_nav_grid.count():
            item = self.question_nav_grid.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        self.question_nav_buttons.clear()

        total = len(self.exam_questions)
        if total <= 0:
            self.question_nav_frame.hide()
            return

        self.question_nav_frame.show()
        # محاسبه تعداد ستون متوازن (حداکثر ۱۳ دکمه در هر ردیف برای جا شدن کامل در عرض پنل)
        max_cols = 13
        if total <= max_cols:
            cols_per_row = total
        else:
            cols_per_row = math.ceil(total / 2.0)

        for idx in range(total):
            q = self.exam_questions[idx]
            btn = QPushButton(str(idx + 1))
            btn.setFixedSize(30, 26)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f"سوال {idx + 1}: {q['topic']} ({SUB_DIFFICULTY_META.get(q.get('sub_difficulty', 'medium'), ('متوسط', 1.5, ''))[0]})")
            btn.clicked.connect(lambda checked=False, i=idx: self._jump_to_question(i))

            row = idx // cols_per_row
            col = idx % cols_per_row
            self.question_nav_grid.addWidget(btn, row, col)
            self.question_nav_buttons.append(btn)

        self._refresh_question_nav_styles()

    def _is_question_answered(self, idx: int) -> bool:
        if idx < 0 or idx >= len(self.exam_questions):
            return False
        q = self.exam_questions[idx]
        ans = self.user_answers.get(idx)
        if q["type"] in ("mcq", "bug_trap", "bug_hunt") and q.get("options"):
            return ans is not None
        return bool(str(ans or "").strip())

    def _refresh_question_nav_styles(self):
        """به‌روزرسانی آنی رنگ دکمه‌های نوار ناوبری (سوال فعلی، پاسخ‌داده‌شده، پاسخ‌داده‌نشده)."""
        if not self.question_nav_buttons:
            return

        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")

        for idx, btn in enumerate(self.question_nav_buttons):
            is_current = (idx == self.current_q_index)
            is_answered = self._is_question_answered(idx)

            if is_current:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {ac['base']};
                        color: #ffffff;
                        border: 1.5px solid {ac['base']};
                        border-radius: 7px;
                        font-size: 11.5px;
                        font-weight: bold;
                        padding: 0px;
                    }}
                """)
            elif is_answered:
                btn.setStyleSheet("""
                    QPushButton {
                        background-color: rgba(16, 185, 129, 0.18);
                        color: #10b981;
                        border: 1px solid rgba(16, 185, 129, 0.55);
                        border-radius: 7px;
                        font-size: 11.5px;
                        font-weight: bold;
                        padding: 0px;
                    }
                    QPushButton:hover {
                        background-color: rgba(16, 185, 129, 0.30);
                    }
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: rgba({text_rgb}, 0.05);
                        color: {th['muted']};
                        border: 1px solid rgba({text_rgb}, 0.12);
                        border-radius: 7px;
                        font-size: 11.5px;
                        padding: 0px;
                    }}
                    QPushButton:hover {{
                        border: 1px solid {ac['base']};
                        color: {th['text']};
                    }}
                """)

    def _jump_to_question(self, target_idx: int):
        if 0 <= target_idx < len(self.exam_questions):
            self.current_q_index = target_idx
            self._render_current_question()

    # -----------------------------------------------------------------
    # اجرای ویزارد مرحله‌ای آزمون ۵ سطحی
    # -----------------------------------------------------------------

    def start_assessment_exam(self):
        langs, skills = self._get_selected_specialties()

        # اعتبارسنجی قطعی ظرفیت پیش از تولید سوالات (پرتاب خطا در حالت ۰ انتخاب یا بیش از سقف)
        if question_bank is not None and hasattr(question_bank, "validate_exam_selection"):
            try:
                question_bank.validate_exam_selection(list(langs.keys()), list(skills.keys()))
            except ValueError as err:
                QMessageBox.warning(self, "محدودیت انتخاب آزمون", str(err))
                return
        elif not langs and not skills:
            QMessageBox.warning(self, "انتخاب تخصص", "لطفاً حداقل یک زبان برنامه‌نویسی یا مهارت را انتخاب نمایید.")
            return

        try:
            self.exam_questions = self._fetch_isolated_tier_questions(langs, skills)
        except ValueError as err:
            QMessageBox.warning(self, "محدودیت ظرفیت آزمون", str(err))
            return

        if not self.exam_questions:
            QMessageBox.warning(self, "خطا", "سوالی برای ترکیب انتخاب‌شده یافت نشد.")
            return

        self._last_exam_selection = (dict(langs), dict(skills))
        self.user_answers.clear()
        self.current_q_index = 0
        self._rebuild_question_nav_bar()
        self.stack.setCurrentIndex(self.VIEW_WIZARD)
        self._render_current_question()

    def _render_current_question(self):
        total = len(self.exam_questions)
        if total == 0 or not (0 <= self.current_q_index < total):
            return

        q = self.exam_questions[self.current_q_index]
        q_num = self.current_q_index + 1

        # ۱. بروزرسانی هدر کارت: موضوع + مبحث جزئی، سطح هدف، نوع سوال، ضریب وزنی و شمارنده
        topic_text = f"📌 {q['topic']}"
        if q.get("sub_topic"):
            topic_text += f" • {q['sub_topic']}"
        self.q_topic_badge.setText(topic_text)

        target_lvl_key = normalize_tier_key(q.get("target_level", "intermediate"))
        self.q_tier_badge.setText(f"سطح: {TIER_SHORT_LABELS.get(target_lvl_key, 'متوسط')}")

        type_titles = {
            "mcq": "چهارگزینه‌ای سناریومحور",
            "bug_trap": "🐞 شکار باگ در کد",
            "bug_hunt": "🐞 شکار باگ در کد",
            "short_answer": "✍️ تشریحی کوتاه",
        }
        self.q_type_badge.setText(type_titles.get(q["type"], "سوال فنی"))

        sub_diff_key = str(q.get("sub_difficulty", "medium")).lower()
        sub_label, default_w, sub_color = SUB_DIFFICULTY_META.get(sub_diff_key, ("متوسط", 1.5, "#f59e0b"))
        weight_val = q.get("weight", default_w)
        self.q_weight_badge.setText(f"⚖️ دشواری: {sub_label} (ضریب {weight_val:g})")
        self.q_weight_badge.setStyleSheet(
            f"background-color: {sub_color}22; color: {sub_color}; "
            f"border: 1px solid {sub_color}55; border-radius: 10px; padding: 4px 10px; font-size: 11.5px; font-weight: bold;"
        )

        answered_count = sum(1 for i in range(total) if self._is_question_answered(i))
        self.q_counter_lbl.setText(f"سوال {q_num} از {total} (پاسخ‌داده‌شده: {answered_count})")

        # محاسبه عرض نوار پیشرفت و بروزرسانی رنگ دکمه‌های نوار ناوبری
        QTimer.singleShot(10, self._update_wizard_progress_bar)
        self._refresh_question_nav_styles()

        # ۲. متن صورت سوال
        self.q_prompt_lbl.setText(q["prompt"])

        # ۳. قطعه کد در صورت وجود
        code_snippet = (q.get("code") or "").strip()
        if code_snippet:
            self.q_code_box.setPlainText(code_snippet)
            self.q_code_box.show()
        else:
            self.q_code_box.clear()
            self.q_code_box.hide()

        # ۴. پاکسازی گزینه‌های قبلی
        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        saved_ans = self.user_answers.get(self.current_q_index)

        # ۵. نمایش گزینه‌های رادیویی یا کادر تشریحی بر اساس نوع سوال
        if q["type"] in ("mcq", "bug_trap", "bug_hunt") and q.get("options"):
            self.short_answer_box.hide()
            self.options_container.show()
            for opt_i, opt_text in enumerate(q["options"]):
                opt_card = RadioOptionCard(opt_i, opt_text, self.options_container)
                opt_card.set_checked(saved_ans == opt_i)
                opt_card.clicked_option.connect(self._on_option_card_selected)
                self.options_layout.addWidget(opt_card)
        else:
            self.options_container.hide()
            self.short_answer_box.blockSignals(True)
            self.short_answer_box.setPlainText(str(saved_ans or ""))
            self.short_answer_box.blockSignals(False)
            self.short_answer_box.show()

        # ۶. تنظیم وضعیت دکمه‌های قبلی / بعدی
        self.btn_prev_q.setEnabled(self.current_q_index > 0)
        if self.current_q_index == total - 1:
            self.btn_next_q.setText("✅ پایان و تحلیل هوش مصنوعی")
        else:
            self.btn_next_q.setText("سوال بعدی ⬅")

    def _update_wizard_progress_bar(self):
        total = max(1, len(self.exam_questions))
        ratio = float(self.current_q_index + 1) / float(total)
        track_w = max(40, self.progress_track.width())
        self.progress_fill.setFixedWidth(int(track_w * ratio))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.stack.currentIndex() == self.VIEW_WIZARD:
            self._update_wizard_progress_bar()

    def _on_option_card_selected(self, option_idx: int):
        self.user_answers[self.current_q_index] = option_idx
        for i in range(self.options_layout.count()):
            w = self.options_layout.itemAt(i).widget()
            if isinstance(w, RadioOptionCard):
                w.set_checked(w.option_index == option_idx)
        self._refresh_question_nav_styles()
        total = len(self.exam_questions)
        answered_count = sum(1 for i in range(total) if self._is_question_answered(i))
        self.q_counter_lbl.setText(f"سوال {self.current_q_index + 1} از {total} (پاسخ‌داده‌شده: {answered_count})")

    def _on_short_answer_changed(self):
        if self.stack.currentIndex() == self.VIEW_WIZARD:
            self.user_answers[self.current_q_index] = self.short_answer_box.toPlainText().strip()
            self._refresh_question_nav_styles()

    def _go_prev_question(self):
        if self.current_q_index > 0:
            self.current_q_index -= 1
            self._render_current_question()

    def _go_next_or_finish_exam(self):
        if not self._is_question_answered(self.current_q_index):
            q = self.exam_questions[self.current_q_index]
            if q["type"] in ("mcq", "bug_trap", "bug_hunt") and q.get("options"):
                QMessageBox.information(self, "انتخاب گزینه", "لطفاً پیش از رفتن به مرحله بعد، یکی از گزینه‌ها را انتخاب کنید.")
            else:
                QMessageBox.information(self, "ثبت پاسخ", "لطفاً پاسخ کوتاه خود را در کادر متنی بنویسید.")
            return

        if self.current_q_index < len(self.exam_questions) - 1:
            self.current_q_index += 1
            self._render_current_question()
        else:
            # بررسی پاسخ‌گویی به تمام سوالات پیش از ارسال نهایی (در صورت پرش کاربر با نوار ناوبری)
            for idx in range(len(self.exam_questions)):
                if not self._is_question_answered(idx):
                    QMessageBox.information(
                        self,
                        "سوال بی‌پاسخ",
                        f"سوال شماره {idx + 1} هنوز بدون پاسخ است. لطفاً پیش از ثبت نهایی، به آن پاسخ دهید."
                    )
                    self._jump_to_question(idx)
                    return
            self._submit_exam_for_ai_evaluation()

    def _cancel_active_exam(self):
        self.stack.setCurrentIndex(self.VIEW_SELECTION)

    # -----------------------------------------------------------------
    # ارسال بسته آزمون ۵ سطحی (همراه با category، target_level و weight) به هوش مصنوعی
    # -----------------------------------------------------------------

    def _submit_exam_for_ai_evaluation(self):
        langs, skills = self._last_exam_selection
        if not langs and not skills:
            langs, skills = self._get_selected_specialties()

        responses_list = []
        for idx, q in enumerate(self.exam_questions):
            ans = self.user_answers.get(idx)
            selected_option_text = ""
            if q["type"] in ("mcq", "bug_trap", "bug_hunt") and isinstance(ans, int) and 0 <= ans < len(q.get("options", [])):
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

        exam_payload = {
            "assessment_version": "5-tier-isolated-v2",
            "target_level": primary_target_level,
            "selected_languages": langs,
            "selected_skills": skills,
            "total_questions": len(responses_list),
            "responses": responses_list,
        }

        # نمایش صفحه اسکلت لودینگ
        self.stack.setCurrentIndex(self.VIEW_LOADING)
        self.shimmer_widget.start()
        self.btn_back_to_chat.setEnabled(False)

        model_display = self.eval_model_combo.currentText() or "GPT"
        model_id = config.AVAILABLE_MODELS.get(model_display, config.AVAILABLE_MODELS.get("GPT", "gpt-6-luna"))

        worker_cls = getattr(api_client, "AssessmentWorker", _LocalAssessmentEvalWorker)
        try:
            worker = worker_cls(exam_payload, model_id, self)
        except TypeError:
            worker = _LocalAssessmentEvalWorker(exam_payload, model_id, self)

        self._active_worker = worker
        worker.result_ready.connect(self._on_ai_evaluation_ready)
        worker.finished.connect(self._cleanup_worker)
        worker.start()

    def _cleanup_worker(self):
        if self._active_worker is not None:
            self._active_worker.deleteLater()
            self._active_worker = None

    def _on_ai_evaluation_ready(self, success: bool, profile_data: dict, error_msg: str):
        self.shimmer_widget.stop()
        self.btn_back_to_chat.setEnabled(True)

        if not success or not isinstance(profile_data, dict) or not profile_data:
            QMessageBox.critical(
                self,
                "خطا در تحلیل آزمون",
                f"ارتباط با مدل هوش مصنوعی برای تحلیل آزمون برقرار نشد:\n\n{error_msg}"
            )
            self.stack.setCurrentIndex(self.VIEW_WIZARD)
            return

        langs, skills = self._last_exam_selection
        if not langs and not skills:
            langs, skills = self._get_selected_specialties()

        dummy_payload = {
            "selected_languages": langs,
            "selected_skills": skills,
            "responses": [
                {
                    "topic": q["topic"],
                    "weight": q.get("weight", 1.0),
                    "type": q["type"],
                    "correct_option": q.get("correct_option"),
                    "correct_answer": q.get("correct_answer", ""),
                    "user_answer": self.user_answers.get(i),
                    "user_answer_text": (
                        q["options"][self.user_answers.get(i)]
                        if (q["type"] in ("mcq", "bug_trap", "bug_hunt")
                            and isinstance(self.user_answers.get(i), int)
                            and 0 <= self.user_answers.get(i) < len(q.get("options", [])))
                        else str(self.user_answers.get(i) or "")
                    ),
                }
                for i, q in enumerate(self.exam_questions)
            ],
        }
        profile_data = _LocalAssessmentEvalWorker._ensure_five_tier_fields(profile_data, dummy_payload)

        # ذخیره (با قابلیت ادغام در data/storage.py) و خواندن نسخه ادغام‌شده در صورت وجود
        self._save_profile_to_storage(profile_data)
        merged_profile = self._load_profile_from_storage()
        if isinstance(merged_profile, dict) and merged_profile:
            # حفظ لیست دسته‌های نوبت جاری برای نمایش دقیق بنر تغییر سطح
            merged_profile["tested_languages"] = profile_data.get("tested_languages", list(langs.keys()))
            merged_profile["tested_skills"] = profile_data.get("tested_skills", list(skills.keys()))
            self.current_profile = merged_profile
        else:
            self.current_profile = profile_data

        self.btn_view_saved_profile.show()
        self.profile_updated.emit(self.current_profile)

        self._update_tier_recommendation_action_button(self.current_profile)
        self._render_results_dashboard(self.current_profile)
        self.stack.setCurrentIndex(self.VIEW_RESULTS)

    # -----------------------------------------------------------------
    # مدیریت دکمه عملیاتی ارتقا (Promote) یا بازارزیابی سطح پایین‌تر (Demote)
    # -----------------------------------------------------------------

    def _update_tier_recommendation_action_button(self, profile_data: dict):
        """
        بررسی فیلد tier_recommendation در کارنامه؛
        در صورت وجود پیشنهاد promote (امتیاز بالای ۸۵) یا demote (امتیاز زیر ۳۰)،
        دکمه عملیاتی شروع مستقیم آزمون سطح پیشنهادی را فعال می‌کند.
        """
        if not isinstance(profile_data, dict):
            self.btn_recommended_tier_exam.hide()
            self._pending_recommended_tier = None
            return

        target_lvl = normalize_tier_key(profile_data.get("target_level", "intermediate"))
        overall_score = int(profile_data.get("overall_score", 70))
        rec = str(profile_data.get("tier_recommendation") or compute_tier_recommendation(overall_score, target_lvl)).lower()

        next_tier = get_adjacent_tier(target_lvl, rec)
        if not next_tier:
            tested_set = set(profile_data.get("tested_languages") or []) | set(profile_data.get("tested_skills") or [])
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
            self._pending_recommended_tier = next_tier
            next_fa = TIER_SHORT_LABELS.get(next_tier, next_tier)
            if rec == "promote":
                self.btn_recommended_tier_exam.setText(f"🚀 ارتقا: شروع مستقیم آزمون سطح «{next_fa}»")
                self.btn_recommended_tier_exam.setToolTip(
                    f"امتیاز شما بالای ۸۵ است! برای سنجش در سطح بالاتر ({next_fa}) کلیک کنید."
                )
            else:
                self.btn_recommended_tier_exam.setText(f"🎯 تثبیت پایه: شروع آزمون سطح «{next_fa}»")
                self.btn_recommended_tier_exam.setToolTip(
                    f"پیشنهاد می‌شود ابتدا تسلط خود را در سطح «{next_fa}» ارزیابی و تثبیت کنید."
                )
            self.btn_recommended_tier_exam.show()
        else:
            self._pending_recommended_tier = None
            self.btn_recommended_tier_exam.hide()

    def _start_recommended_tier_exam(self):
        """
        آغاز مستقیم آزمون در سطح پیشنهادی (Promote / Demote) با رعایت دقیق محدودیت ظرفیت
        (حداکثر ۱ زبان برنامه‌نویسی و حداکثر ۳ مهارت توسعه).
        """
        if not self._pending_recommended_tier:
            return
        new_tier = normalize_tier_key(self._pending_recommended_tier)

        # ابتدا تمام کارت‌ها را غیرفعال کرده و فقط دسته‌های معتبر نوبت اخیر را با رعایت سقف انتخاب می‌کنیم
        selected_lang_ids: List[str] = []
        selected_skill_ids: List[str] = []

        # اولویت اول: انتخاب فعلی در کارت‌ها
        for cid, card in self.language_cards.items():
            if card.is_selected and len(selected_lang_ids) < MAX_LANGUAGES_PER_EXAM:
                selected_lang_ids.append(cid)
        for cid, card in self.skill_cards.items():
            if card.is_selected and len(selected_skill_ids) < MAX_SKILLS_PER_EXAM:
                selected_skill_ids.append(cid)

        # اولویت دوم: اگر از کارنامه ذخیره‌شده آمده، از دسته‌های نوبت جاری در کارنامه استفاده کن
        if not selected_lang_ids and not selected_skill_ids and isinstance(self.current_profile, dict):
            tested_langs = self.current_profile.get("tested_languages") or [
                item.get("name") for item in (self.current_profile.get("language_scores") or []) if isinstance(item, dict)
            ]
            tested_skills = self.current_profile.get("tested_skills") or [
                item.get("name") for item in (self.current_profile.get("skill_scores") or []) if isinstance(item, dict)
            ]
            for name in tested_langs:
                if name in self.language_cards and len(selected_lang_ids) < MAX_LANGUAGES_PER_EXAM:
                    selected_lang_ids.append(name)
            for name in tested_skills:
                if name in self.skill_cards and len(selected_skill_ids) < MAX_SKILLS_PER_EXAM:
                    selected_skill_ids.append(name)

        if not selected_lang_ids and not selected_skill_ids and "Python" in self.language_cards:
            selected_lang_ids.append("Python")

        for cid, card in self.language_cards.items():
            card.set_selected(cid in selected_lang_ids, new_tier if cid in selected_lang_ids else None, emit_signal=False)
        for cid, card in self.skill_cards.items():
            card.set_selected(cid in selected_skill_ids, new_tier if cid in selected_skill_ids else None, emit_signal=False)

        self._update_selection_summary()
        self.start_assessment_exam()

    def _on_web_tier_action_clicked(self, action_name: str, target_level: str):
        """پاسخ به کلیک کاربر روی دکمه بنر پیشنهاد صعود/نزول در داخل WebEngine کارنامه."""
        if target_level in TIER_ORDER:
            self._pending_recommended_tier = target_level
            self._start_recommended_tier_exam()

    # -----------------------------------------------------------------
    # ذخیره‌سازی در SQLite و رندر داشبورد نموداری کارنامه در WebEngine
    # -----------------------------------------------------------------

    @staticmethod
    def _save_profile_to_storage(profile_data: dict):
        try:
            if hasattr(storage, "save_skill_profile"):
                storage.save_skill_profile(profile_data)
            else:
                storage.set_setting("user_skill_profile", json.dumps(profile_data, ensure_ascii=False))
        except Exception:
            traceback.print_exc()

    @staticmethod
    def _load_profile_from_storage() -> Optional[dict]:
        try:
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

    def _load_existing_profile_on_init(self):
        saved = self._load_profile_from_storage()
        if saved:
            self.current_profile = saved
            self.btn_view_saved_profile.show()
            self._update_tier_recommendation_action_button(saved)

    def _show_saved_profile_view(self):
        if self.current_profile:
            self._update_tier_recommendation_action_button(self.current_profile)
            self._render_results_dashboard(self.current_profile)
            self.stack.setCurrentIndex(self.VIEW_RESULTS)

    def _switch_to_selection_view(self):
        self.stack.setCurrentIndex(self.VIEW_SELECTION)

    def _on_back_to_chat_clicked(self):
        if self._active_worker is not None and self._active_worker.isRunning():
            return
        self.back_to_chat_requested.emit()

    def _get_current_theme_tokens(self) -> dict:
        ff, slider_val = storage.get_chat_font()
        size_map = {1: 13, 2: 15, 3: 17, 4: 20, 5: 24}
        fs = size_map.get(slider_val, 15)

        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])

        return {
            "theme_mode": theme_mode,
            "font_family": ff,
            "font_size": fs,
            "bg": th["bg"],
            "panel": th["panel"],
            "border": th["border"],
            "text": th["text"],
            "muted": th["muted"],
            "panel_rgb": th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40"),
            "text_rgb": th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241"),
            "muted_rgb": th.get("muted_rgb") or hex_to_rgb_str(th["muted"], "154, 154, 165"),
            "accent": ac["base"],
            "accent_hover": ac["hover"],
            "accent_rgb": ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59"),
            "chart_grid": th.get("chart_grid", "rgba(241, 241, 241, 0.08)"),
        }

    def _render_results_dashboard(self, profile_data: dict):
        tokens = self._get_current_theme_tokens()

        if hasattr(utils_template, "build_assessment_results_html"):
            dashboard_html = utils_template.build_assessment_results_html(profile_data, tokens)
        else:
            dashboard_html = self._build_fallback_results_html(profile_data, tokens)

        resources_dir = os.path.join(PROJECT_ROOT, "resources")
        cache_file = os.path.join(resources_dir, "_assessment_results_runtime.html")
        try:
            os.makedirs(resources_dir, exist_ok=True)
            with open(cache_file, "w", encoding="utf-8") as f:
                f.write(dashboard_html)
            self.results_web_view.setUrl(QUrl.fromLocalFile(cache_file))
        except Exception:
            base_url = QUrl.fromLocalFile(resources_dir + "/")
            self.results_web_view.setHtml(dashboard_html, base_url)

    def _on_results_web_loaded(self, ok: bool):
        self._results_web_loaded = bool(ok)

    @staticmethod
    def _build_fallback_results_html(profile: dict, tokens: dict) -> str:
        """قالب پشتیبان داخلی ۵ سطحی با پشتیبانی از نوار پلکانی ۵ مرحله‌ای و بنر پیشنهاد صعود/نزول."""
        overall_score = max(0, min(100, int(profile.get("overall_score", 75))))
        overall_level = html.escape(str(profile.get("overall_level", "متوسط")))
        target_lvl = normalize_tier_key(profile.get("target_level", "intermediate"))
        tier_rec = str(profile.get("tier_recommendation", compute_tier_recommendation(overall_score, target_lvl))).lower()
        evaluated_at = html.escape(str(profile.get("evaluated_at", "")))
        mentor_summary = html.escape(str(profile.get("mentor_summary", "")))

        circumference = 276.46
        dash_offset = round(circumference * (1.0 - overall_score / 100.0), 2)
        gauge_color = "#10b981" if overall_score >= 75 else ("#f59e0b" if overall_score >= 50 else "#ef4444")

        steps_html = []
        for t_key in TIER_ORDER:
            is_curr = (t_key == target_lvl)
            cls_name = "tier-step active" if is_curr else "tier-step"
            steps_html.append(f'<div class="{cls_name}">{html.escape(TIER_SHORT_LABELS[t_key])}</div>')

        rec_banner_html = ""
        adj_tier = get_adjacent_tier(target_lvl, tier_rec)
        if adj_tier and tier_rec == "promote":
            adj_fa = html.escape(TIER_SHORT_LABELS[adj_tier])
            rec_banner_html = (
                f'<div class="tier-rec-banner promote">'
                f'<span>🌟 تبریک! امتیاز وزنی شما بالای ۸۵ است و صلاحیت صعود به سطح <b>«{adj_fa}»</b> را دارید.</span>'
                f'<a href="http://app.action/start_tier?level={adj_tier}" class="tier-rec-link">شروع آزمون سطح {adj_fa} ⬅</a>'
                f'</div>'
            )
        elif adj_tier and tier_rec == "demote":
            adj_fa = html.escape(TIER_SHORT_LABELS[adj_tier])
            rec_banner_html = (
                f'<div class="tier-rec-banner demote">'
                f'<span>💡 پیشنهاد مربی: برای تثبیت مفاهیم پایه، ابتدا در آزمون سطح <b>«{adj_fa}»</b> شرکت کنید.</span>'
                f'<a href="http://app.action/start_tier?level={adj_tier}" class="tier-rec-link">آزمون سطح {adj_fa} ⬅</a>'
                f'</div>'
            )

        radar_dict = profile.get("radar_metrics") or {}
        radar_labels = list(radar_dict.keys()) or [
            "تسلط سینتکس و مفاهیم", "حل مسئله و الگوریتم", "دیباگ و شکار باگ", "معماری و استاندارد کد", "ابزارها و عملیات"
        ]
        radar_values = [int(radar_dict.get(k, overall_score)) for k in radar_labels]

        combined_bars = []
        for item in (profile.get("language_scores") or []) + (profile.get("skill_scores") or []):
            if isinstance(item, dict) and item.get("name"):
                combined_bars.append({
                    "name": str(item.get("name")),
                    "score": max(0, min(100, int(item.get("score", overall_score)))),
                    "claimed": str(item.get("claimed", "")),
                    "verified": str(item.get("verified_level", "")),
                })

        strengths_html = "".join(f"<li>{html.escape(str(s))}</li>" for s in (profile.get("strengths") or []))
        weaknesses_html = "".join(f"<li>{html.escape(str(w))}</li>" for w in (profile.get("weaknesses") or []))
        topics_html = "".join(f'<span class="topic-pill">✨ {html.escape(str(t))}</span>' for t in (profile.get("recommended_topics") or []))

        radar_json = json.dumps({"labels": radar_labels, "values": radar_values}, ensure_ascii=False)
        bars_json = json.dumps(combined_bars, ensure_ascii=False)

        return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="UTF-8">
<script src="assets/chart.umd.min.js"></script>
<style>
    :root {{
        --font-family: "{tokens['font_family']}", Tahoma, sans-serif;
        --text-color: {tokens['text']};
        --muted-color: {tokens['muted']};
        --panel-rgb: {tokens['panel_rgb']};
        --text-rgb: {tokens['text_rgb']};
        --accent-color: {tokens['accent']};
        --accent-rgb: {tokens['accent_rgb']};
        --chart-grid: {tokens['chart_grid']};
    }}
    body {{
        margin: 0; padding: 16px 22px; background: transparent;
        color: var(--text-color); font-family: var(--font-family);
        font-size: {tokens['font_size']}px; direction: rtl; overflow-x: hidden;
    }}
    .dashboard-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
    .glass-card {{
        background: linear-gradient(145deg, rgba(var(--panel-rgb), 0.88) 0%, rgba(var(--panel-rgb), 0.62) 100%);
        border: 1px solid rgba(var(--text-rgb), 0.10); border-radius: 16px; padding: 18px 20px;
    }}
    .full-span {{ grid-column: 1 / -1; }}
    .hero-card {{ display: flex; align-items: center; gap: 24px; border-right: 4px solid var(--accent-color); }}
    .gauge-wrap {{ position: relative; width: 112px; height: 112px; flex-shrink: 0; }}
    .gauge-svg {{ width: 112px; height: 112px; transform: rotate(-90deg); }}
    .gauge-bg {{ fill: none; stroke: rgba(var(--text-rgb), 0.10); stroke-width: 9; }}
    .gauge-fg {{ fill: none; stroke: {gauge_color}; stroke-width: 9; stroke-linecap: round; stroke-dasharray: {circumference}; stroke-dashoffset: {dash_offset}; }}
    .gauge-center {{ position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; direction: ltr; }}
    .gauge-num {{ font-size: 26px; font-weight: 800; }}
    .tier-stepper {{ display: flex; gap: 6px; margin: 10px 0; }}
    .tier-step {{ padding: 4px 12px; border-radius: 9999px; font-size: 11.5px; background: rgba(var(--text-rgb), 0.06); color: var(--muted-color); }}
    .tier-step.active {{ background: var(--accent-color); color: #fff; font-weight: bold; }}
    .tier-rec-banner {{ display: flex; justify-content: space-between; align-items: center; padding: 10px 16px; border-radius: 12px; margin-top: 10px; font-size: 13px; }}
    .tier-rec-banner.promote {{ background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.4); }}
    .tier-rec-banner.demote {{ background: rgba(245, 158, 11, 0.14); border: 1px solid rgba(245, 158, 11, 0.4); }}
    .tier-rec-link {{ color: #fff; background: var(--accent-color); padding: 5px 14px; border-radius: 8px; text-decoration: none; font-weight: bold; font-size: 12px; }}
    .chart-box {{ position: relative; height: 240px; width: 100%; }}
    .topic-pill {{ display: inline-block; padding: 4px 10px; border-radius: 9999px; background: rgba(var(--text-rgb), 0.06); font-size: 12px; margin: 2px; }}
</style>
</head>
<body>
    <div class="dashboard-grid">
        <div class="glass-card hero-card full-span">
            <div class="gauge-wrap">
                <svg class="gauge-svg" viewBox="0 0 100 100">
                    <circle class="gauge-bg" cx="50" cy="50" r="44"></circle>
                    <circle class="gauge-fg" cx="50" cy="50" r="44"></circle>
                </svg>
                <div class="gauge-center"><span class="gauge-num">{overall_score}</span><span style="font-size:11px;">از ۱۰۰</span></div>
            </div>
            <div style="flex:1;">
                <div><b>سطح آزمون: {overall_level}</b> <span style="font-size:11px; color:var(--muted-color);">{evaluated_at}</span></div>
                <div class="tier-stepper">{"".join(steps_html)}</div>
                <div style="line-height:1.75; margin:6px 0;">{mentor_summary}</div>
                <div>{topics_html}</div>
                {rec_banner_html}
            </div>
        </div>
        <div class="glass-card"><div style="font-weight:bold; margin-bottom:8px;">🕸️ نمودار رادار ۵ بُعدی</div><div class="chart-box"><canvas id="radarChartCanvas"></canvas></div></div>
        <div class="glass-card"><div style="font-weight:bold; margin-bottom:8px;">📊 امتیاز وزنی زبان‌ها و مهارت‌ها</div><div class="chart-box"><canvas id="barChartCanvas"></canvas></div></div>
        <div class="glass-card"><b>💪 نقاط قوت</b><ul>{strengths_html}</ul></div>
        <div class="glass-card"><b>🎯 محورهای ارتقا (+۱۰٪)</b><ul>{weaknesses_html}</ul></div>
    </div>
<script>
    const radarData = {radar_json};
    const barsData = {bars_json};
    if (typeof Chart !== 'undefined') {{
        new Chart(document.getElementById('radarChartCanvas').getContext('2d'), {{
            type: 'radar',
            data: {{ labels: radarData.labels, datasets: [{{ data: radarData.values, borderColor: '{tokens['accent']}', backgroundColor: 'rgba({tokens['accent_rgb']}, 0.24)' }}] }},
            options: {{ responsive: true, maintainAspectRatio: false, plugins: {{ legend: {{ display: false }} }}, scales: {{ r: {{ min: 0, max: 100, ticks: {{ display: false }} }} }} }}
        }});
        if (barsData.length > 0) {{
            new Chart(document.getElementById('barChartCanvas').getContext('2d'), {{
                type: 'bar',
                data: {{ labels: barsData.map(x => x.name), datasets: [{{ data: barsData.map(x => x.score), backgroundColor: '{tokens['accent']}', borderRadius: 6 }}] }},
                options: {{ indexAxis: 'y', responsive: true, maintainAspectRatio: false, plugins: {{ legend: {{ display: false }} }}, scales: {{ x: {{ min: 0, max: 100 }} }} }}
            }});
        }}
    }}
</script>
</body>
</html>"""

    # -----------------------------------------------------------------
    # همگام‌سازی کامل با تم تاریک/روشن و رنگ Accent برنامه
    # -----------------------------------------------------------------

    def reload_theme(self):
        """بروزرسانی آنی استایل تمام کارت‌های ۵ سطحی، ویزارد آزمون، نوار ناوبری ۲۵ دکمه‌ای و داشبورد نتایج."""
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        panel_rgb = th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40")
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")
        accent_rgb = ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59")

        self.setStyleSheet(f"""
            QFrame#assessmentHeaderFrame,
            QFrame#assessmentFooterBar,
            QFrame#assessmentIntroBanner,
            QFrame#wizardCentralCard,
            QFrame#assessmentLoadingCard {{
                background-color: rgba({panel_rgb}, 0.84);
                border: 1px solid rgba({text_rgb}, 0.10);
                border-radius: 14px;
            }}
            QFrame#questionNavFrame {{
                background-color: rgba({text_rgb}, 0.03);
                border: 1px solid rgba({text_rgb}, 0.08);
                border-radius: 10px;
            }}
            QLabel#selectionCountBadge {{
                background-color: rgba({accent_rgb}, 0.14);
                color: {ac['base']};
                border: 1px solid rgba({accent_rgb}, 0.35);
                border-radius: 9px;
                padding: 3px 10px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QLabel#liveQuestionCounter {{
                color: {th['text']};
                font-size: 13.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#selectionSummarySub {{
                color: {th['muted']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
            QLabel#tierGuideChip {{
                background-color: rgba({text_rgb}, 0.05);
                color: {th['muted']};
                border: 1px solid rgba({text_rgb}, 0.09);
                border-radius: 8px;
                padding: 5px 8px;
                font-size: 11px;
            }}
            QLabel#wizardTopicBadge {{
                background-color: rgba({accent_rgb}, 0.16);
                color: {ac['base']};
                border: 1px solid rgba({accent_rgb}, 0.35);
                border-radius: 10px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: bold;
            }}
            QLabel#wizardTierBadge {{
                background-color: rgba(59, 130, 246, 0.16);
                color: #60a5fa;
                border: 1px solid rgba(59, 130, 246, 0.35);
                border-radius: 10px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: bold;
            }}
            QLabel#wizardTypeBadge {{
                background-color: rgba({text_rgb}, 0.07);
                color: {th['text']};
                border: 1px solid rgba({text_rgb}, 0.12);
                border-radius: 10px;
                padding: 4px 12px;
                font-size: 12px;
            }}
            QLabel#wizardCounterLabel {{
                color: {th['muted']};
                font-size: 12.5px;
                font-weight: bold;
            }}
            QPushButton#recommendedTierBtn {{
                background-color: rgba(16, 185, 129, 0.18);
                color: #10b981;
                border: 1.5px solid #10b981;
                border-radius: 8px;
                padding: 6px 14px;
                font-weight: bold;
                font-size: 12.5px;
            }}
            QPushButton#recommendedTierBtn:hover {{
                background-color: #10b981;
                color: #ffffff;
            }}
            QFrame#wizardProgressTrack {{
                background-color: rgba({text_rgb}, 0.08);
                border-radius: 3px;
            }}
            QFrame#wizardProgressFill {{
                background-color: {ac['base']};
                border-radius: 3px;
            }}
            QLabel#wizardQuestionPrompt {{
                color: {th['text']};
                font-size: 16px;
                font-weight: bold;
                line-height: 1.7;
            }}
            QTextEdit#wizardCodeBox {{
                background-color: #141419;
                color: #e2e8f0;
                border: 1px solid rgba({text_rgb}, 0.16);
                border-radius: 10px;
                padding: 12px;
                font-family: Consolas, "Courier New", monospace;
                font-size: 13px;
            }}
            QTextEdit#wizardShortAnswer {{
                background-color: rgba({text_rgb}, 0.04);
                color: {th['text']};
                border: 1.5px solid rgba({text_rgb}, 0.15);
                border-radius: 12px;
                padding: 12px;
                font-size: 14px;
            }}
            QTextEdit#wizardShortAnswer:focus {{
                border: 1.5px solid {ac['base']};
                background-color: rgba({panel_rgb}, 0.95);
            }}
        """)

        for card in list(self.language_cards.values()) + list(self.skill_cards.values()):
            card.apply_theme()

        self._refresh_question_nav_styles()

        for i in range(self.options_layout.count()):
            w = self.options_layout.itemAt(i).widget()
            if isinstance(w, RadioOptionCard):
                w.apply_theme()

        if self.stack.currentIndex() == self.VIEW_RESULTS and self.current_profile:
            self._render_results_dashboard(self.current_profile)


# نام معادل برای سازگاری کامل
AssessmentWidget = AssessmentPanel