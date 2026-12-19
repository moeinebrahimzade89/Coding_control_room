"""
لایه رابط کاربری (Presentation Layer) - صفحه شروع و انتخاب تخصص‌های آزمون (نمای ۰)
(مسیر: ui/assessment/setup_view.py)

مسئولیت‌ها:
۱. پیاده‌سازی ویجت کارت انتخاب تخصص ۵ سطحی (`SkillSelectorCard`) با کش توکن‌های تم
   جهت حذف فراخوانی‌های تکراری دیتابیس/توکن در کلیک‌ها و تغییر سطح‌ها.
۲. پیاده‌سازی صفحه انتخاب تخصص‌ها (`AssessmentSetupView`):
   - انتخاب انحصاری حداکثر ۱ زبان برنامه‌نویسی از ۷ زبان (رادیویی قابل لغو)
   - انتخاب چندگانه ۰ تا ۳ مهارت توسعه (Git، GitHub، Docker)
   - نمایش شمارنده زنده سوالات (۵ تا ۲۵ سوال) و سقف امتیاز خام
   - ارسال یک‌باره توکن‌های تم به تمام ۱۰ کارت هنگام ساخت اولیه و تغییر تم
   - انتشار سیگنال `start_exam_requested()` بدون وابستگی به سایر صفحات یا دیتابیس.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ui.assessment import styles as assessment_styles
from ui.assessment.engine import (
    CLAIM_LEVEL_LABELS,
    DEV_SKILLS_META,
    MAX_LANGUAGES_PER_EXAM,
    MAX_RAW_SCORE_PER_LANGUAGE,
    MAX_RAW_SCORE_PER_SKILL,
    MAX_SKILLS_PER_EXAM,
    MAX_TOTAL_QUESTIONS_PER_EXAM,
    PROGRAMMING_LANGUAGES_META,
    PROJECT_ROOT,
    QUESTIONS_PER_LANGUAGE,
    QUESTIONS_PER_SKILL,
    TIER_KNOWLEDGE_SCOPE,
    TIER_ORDER,
    TIER_SHORT_LABELS,
    normalize_tier_key,
)
from ui.assessment.styles import (
    build_skill_card_stylesheet,
    build_skill_icon_stylesheet,
    build_tier_chip_stylesheet,
)


class SkillSelectorCard(QFrame):
    """
    کارت کپسولی شیشه‌ای برای انتخاب هر زبان یا مهارت به همراه ۵ چیپ انتخابی سطح
    («تازه‌کار»، «مبتدی»، «متوسط»، «پیشرفته»، «متخصص») و توضیح کوتاه محدوده دانش.
    """

    selection_changed = Signal()
    card_toggled = Signal(str, bool)  # (item_id, is_selected)

    def __init__(
        self,
        item_meta: dict,
        is_language: bool = True,
        parent: Optional[QWidget] = None,
        tokens: Optional[Dict[str, Any]] = None,
    ) -> None:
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
        self._theme_tokens: Optional[Dict[str, Any]] = tokens

        self.setObjectName("skillSelectorCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumHeight(138)

        self._build_ui()
        self._refresh_styles()

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 12, 14, 12)
        main_layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(36, 36)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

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
        self.check_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.check_badge.setObjectName("skillCheckBadge")

        top_row.addWidget(self.icon_label)
        top_row.addLayout(text_col, stretch=1)
        top_row.addWidget(self.check_badge, alignment=Qt.AlignmentFlag.AlignTop)

        main_layout.addLayout(top_row)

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
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(24)
            btn.setToolTip(CLAIM_LEVEL_LABELS.get(lvl_key, short_title))
            btn.clicked.connect(lambda checked=False, k=lvl_key: self._on_level_btn_clicked(k))
            self.level_buttons[lvl_key] = btn
            chips_row.addWidget(btn)

        level_outer.addLayout(chips_row)

        self.scope_hint_lbl = QLabel(TIER_KNOWLEDGE_SCOPE.get(self.claimed_level, ""))
        self.scope_hint_lbl.setObjectName("skillScopeHint")
        self.scope_hint_lbl.setWordWrap(True)
        level_outer.addWidget(self.scope_hint_lbl)

        main_layout.addWidget(self.level_container)
        self.level_container.setVisible(self.is_selected)

    def _on_level_btn_clicked(self, level_key: str) -> None:
        self.claimed_level = normalize_tier_key(level_key)
        self.scope_hint_lbl.setText(TIER_KNOWLEDGE_SCOPE.get(self.claimed_level, ""))
        was_selected = self.is_selected
        if not self.is_selected:
            self.is_selected = True
            self.level_container.setVisible(True)
        self._refresh_styles()
        if not was_selected:
            self.card_toggled.emit(self.item_id, True)
        self.selection_changed.emit()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.set_selected(not self.is_selected, emit_signal=True)
            event.accept()
            return
        super().mousePressEvent(event)

    def set_selected(
        self,
        selected: bool,
        level: Optional[str] = None,
        emit_signal: bool = True,
    ) -> None:
        self.is_selected = bool(selected)
        if level:
            self.claimed_level = normalize_tier_key(level)
        self.scope_hint_lbl.setText(TIER_KNOWLEDGE_SCOPE.get(self.claimed_level, ""))
        self.level_container.setVisible(self.is_selected)
        self._refresh_styles()
        if emit_signal:
            self.card_toggled.emit(self.item_id, self.is_selected)
            self.selection_changed.emit()

    def _refresh_styles(self) -> None:
        """بازاعمال استایل کارت و ۵ چیپ سطح با استفاده از توکن‌های کش‌شده (بدون کوئری مجدد)."""
        if self._theme_tokens is None:
            self._theme_tokens = assessment_styles.get_assessment_theme_tokens()
        t = self._theme_tokens

        self.setStyleSheet(build_skill_card_stylesheet(self.is_selected, self.is_language, tokens=t))
        self.icon_label.setStyleSheet(build_skill_icon_stylesheet(tokens=t))

        chip_active_css = build_tier_chip_stylesheet(True, tokens=t)
        chip_inactive_css = build_tier_chip_stylesheet(False, tokens=t)
        for lvl_key, btn in self.level_buttons.items():
            btn.setStyleSheet(chip_active_css if lvl_key == self.claimed_level else chip_inactive_css)

    def apply_theme(self, tokens: Optional[Dict[str, Any]] = None) -> None:
        """به‌روزرسانی توکن‌های تم کارت و اعمال آنی استایل‌ها."""
        self._theme_tokens = (
            tokens if tokens is not None else assessment_styles.get_assessment_theme_tokens()
        )
        self._refresh_styles()


class AssessmentSetupView(QWidget):
    """نمای ۰ آزمون: صفحه خوداظهاری تخصص‌ها با محدودیت ۱ زبان + ۳ مهارت و شمارنده زنده سوالات."""

    start_exam_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        self.language_cards: Dict[str, SkillSelectorCard] = {}
        self.skill_cards: Dict[str, SkillSelectorCard] = {}
        self.tier_guide_badges: List[QLabel] = []

        self._build_ui()

    def _build_ui(self) -> None:
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(6, 4, 12, 10)
        c_layout.setSpacing(16)

        # بنر راهنمای بالای صفحه انتخاب + توضیح قانون ظرفیت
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

        tiers_guide_row = QHBoxLayout()
        tiers_guide_row.setSpacing(8)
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

        # خواندن یک‌باره توکن‌های تم برای پاس‌دهی به تمام ۱۰ کارت زبان و مهارت
        initial_tokens = assessment_styles.get_assessment_theme_tokens()

        # بخش اول: ۷ زبان برنامه‌نویسی (انتخاب انحصاری ۰ یا ۱ مورد)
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
            card = SkillSelectorCard(lang_meta, is_language=True, tokens=initial_tokens)
            card.card_toggled.connect(self._on_language_card_toggled)
            card.selection_changed.connect(self.update_selection_summary)
            self.language_cards[lang_meta["id"]] = card
            row, col = divmod(idx, 3)
            lang_grid.addWidget(card, row, col)
        c_layout.addLayout(lang_grid)

        # بخش دوم: ۳ مهارت توسعه (انتخاب چندگانه ۰ تا ۳ مورد)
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
            card = SkillSelectorCard(sk_meta, is_language=False, tokens=initial_tokens)
            card.card_toggled.connect(self._on_skill_card_toggled)
            card.selection_changed.connect(self.update_selection_summary)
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
        self.btn_start_exam.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_exam.clicked.connect(self.start_exam_requested.emit)

        footer_layout.addLayout(summary_col, stretch=1)
        footer_layout.addWidget(self.btn_start_exam)

        page_layout.addWidget(self.selection_footer)

        # انتخاب پیش‌فرض Python در سطح متوسط (قابل لغو با کلیک مجدد)
        if "Python" in self.language_cards:
            self.language_cards["Python"].set_selected(True, "intermediate", emit_signal=False)
        self.update_selection_summary()

    def _on_language_card_toggled(self, item_id: str, is_selected: bool) -> None:
        if is_selected:
            selected_langs = [cid for cid, card in self.language_cards.items() if card.is_selected]
            if len(selected_langs) > MAX_LANGUAGES_PER_EXAM:
                for cid, card in self.language_cards.items():
                    if cid != item_id and card.is_selected:
                        card.set_selected(False, emit_signal=False)
        self.update_selection_summary()

    def _on_skill_card_toggled(self, item_id: str, is_selected: bool) -> None:
        if is_selected:
            selected_skills = [cid for cid, card in self.skill_cards.items() if card.is_selected]
            if len(selected_skills) > MAX_SKILLS_PER_EXAM:
                target_card = self.skill_cards.get(item_id)
                if target_card:
                    target_card.set_selected(False, emit_signal=False)
                QMessageBox.information(
                    self,
                    "سقف انتخاب مهارت",
                    f"در هر نوبت آزمون می‌توانید حداکثر {MAX_SKILLS_PER_EXAM} مهارت توسعه را به‌صورت هم‌زمان انتخاب کنید.",
                )
        self.update_selection_summary()

    def get_selected_specialties(self) -> Tuple[Dict[str, str], Dict[str, str]]:
        """خروجی: `(دیکشنری زبان انتخاب‌شده [۰ یا ۱ مورد], دیکشنری مهارت‌های انتخاب‌شده [۰ تا ۳ مورد])`."""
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

    def apply_selection(
        self,
        lang_ids: List[str],
        skill_ids: List[str],
        tier_key: str,
    ) -> None:
        """تنظیم برنامه‌ریزی‌شده کارت‌های انتخابی و سطح آن‌ها (مفید برای آغاز آزمون سطح پیشنهادی)."""
        norm_tier = normalize_tier_key(tier_key)
        for cid, card in self.language_cards.items():
            card.set_selected(cid in lang_ids, norm_tier if cid in lang_ids else None, emit_signal=False)
        for cid, card in self.skill_cards.items():
            card.set_selected(cid in skill_ids, norm_tier if cid in skill_ids else None, emit_signal=False)
        self.update_selection_summary()

    def update_selection_summary(self) -> None:
        langs, skills = self.get_selected_specialties()
        lang_count = len(langs)
        skill_count = len(skills)
        total_items = lang_count + skill_count

        expected_q_count = (lang_count * QUESTIONS_PER_LANGUAGE) + (skill_count * QUESTIONS_PER_SKILL)
        expected_raw_score = (lang_count * MAX_RAW_SCORE_PER_LANGUAGE) + (skill_count * MAX_RAW_SCORE_PER_SKILL)

        self.lang_count_badge.setText(f"{lang_count} / {MAX_LANGUAGES_PER_EXAM} زبان")
        self.skill_count_badge.setText(f"{skill_count} / {MAX_SKILLS_PER_EXAM} مهارت")

        if total_items == 0:
            self.live_question_counter_lbl.setText(f"تعداد سوالات آزمون: ۰ از {MAX_TOTAL_QUESTIONS_PER_EXAM} سوال")
            self.selection_summary_lbl.setText(
                "برای شروع آزمون، حداقل یک زبان برنامه‌نویسی یا یک مهارت توسعه انتخاب کنید."
            )
            self.btn_start_exam.setEnabled(False)
            self.btn_start_exam.setText("🚀 شروع آزمون تعیین سطح")
        else:
            parts = [
                f"{k} ({TIER_SHORT_LABELS.get(lvl, lvl)} • {QUESTIONS_PER_LANGUAGE} سوال)"
                for k, lvl in langs.items()
            ] + [
                f"{k} ({TIER_SHORT_LABELS.get(lvl, lvl)} • {QUESTIONS_PER_SKILL} سوال)"
                for k, lvl in skills.items()
            ]
            mode_label = (
                "آزمون ترکیبی زبان + مهارت"
                if (lang_count and skill_count)
                else ("آزمون تخصصی زبان" if lang_count else "آزمون صرفاً مهارتی")
            )
            self.live_question_counter_lbl.setText(
                f"📊 {mode_label}: {expected_q_count} از {MAX_TOTAL_QUESTIONS_PER_EXAM} سوال (سقف امتیاز خام: {expected_raw_score:g})"
            )
            self.selection_summary_lbl.setText("انتخاب فعلی: " + "  |  ".join(parts))
            self.btn_start_exam.setEnabled(True)
            self.btn_start_exam.setText(f"🚀 شروع آزمون ({expected_q_count} سوال)")

    def apply_theme(self, tokens: Optional[Dict[str, Any]] = None) -> None:
        """خواندن یک‌باره توکن‌های تم و توزیع آن میان تمامی کارت‌های زبان و مهارت."""
        t = tokens if tokens is not None else assessment_styles.get_assessment_theme_tokens()
        for card in list(self.language_cards.values()) + list(self.skill_cards.values()):
            card.apply_theme(t)


__all__ = [
    "SkillSelectorCard",
    "AssessmentSetupView",
]