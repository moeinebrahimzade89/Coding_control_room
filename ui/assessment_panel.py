"""
کامپوننت پنل آزمون هوشمند تعیین سطح و پروفایل مهارتی ۵ سطحی ایزوله (Facade & Coordinator)
معماری لایه‌بندی شده (مسیر: ui/assessment_panel.py)

مسئولیت: لایه هماهنگ‌کننده و نما (Facade) میان `ui/main_window/` و پکیج تخصصی `ui/assessment/`:
  - `AssessmentEngine` (`ui/assessment/engine.py`): موتور خالص آزمون، امتیازدهی وزنی و ذخیره کارنامه
  - `AssessmentSetupView` (`ui/assessment/setup_view.py`): نمای ۰ — انتخاب تخصص‌ها و سطح هدف
  - `AssessmentQuizView` (`ui/assessment/quiz_view.py`): نمای ۱ — ویزارد مرحله‌ای ۲۵ سوالی
  - `AssessmentLoadingView` (`ui/assessment/results_view.py`): نمای ۲ — اسکلت لودینگ تحلیل AI
  - `AssessmentResultsView` (`ui/assessment/results_view.py`): نمای ۳ — داشبورد کارنامه وب Chart.js

حفظ ۱۰۰ درصدی سازگاری معکوس با تمامی ایمپورت‌ها، سیگنال‌ها، `@property`ها و متدهای عمومی قبلی.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core import config
from ui.assessment import (
    CLAIM_LEVELS,
    CLAIM_LEVEL_LABELS,
    DEV_SKILLS_META,
    DISPLAY_ID_TO_JSON_KEY,
    JSON_KEY_TO_DISPLAY_ID,
    MAX_LANGUAGES_PER_EXAM,
    MAX_RAW_SCORE_PER_LANGUAGE,
    MAX_RAW_SCORE_PER_SKILL,
    MAX_SKILLS_PER_EXAM,
    MAX_TOTAL_QUESTIONS_PER_EXAM,
    PROGRAMMING_LANGUAGES_META,
    PROJECT_ROOT,
    QUESTIONS_PER_LANGUAGE,
    QUESTIONS_PER_SKILL,
    SUB_DIFFICULTY_META,
    TIER_KNOWLEDGE_SCOPE,
    TIER_ORDER,
    TIER_SHORT_LABELS,
    AssessmentEngine,
    AssessmentLoadingView,
    AssessmentQuizView,
    AssessmentResultsView,
    AssessmentResultsWebPage,
    AssessmentSetupView,
    AssessmentShimmerWidget,
    RadioOptionCard,
    SkillSelectorCard,
    _LocalAssessmentEvalWorker,
    build_panel_stylesheet,
    compute_tier_recommendation,
    create_assessment_eval_worker,
    get_adjacent_tier,
    normalize_tier_key,
)
from ui.widgets import populate_icon_combo
from utils.font_manager import ensure_local_assets


CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))


class AssessmentPanel(QWidget):
    """پنل تمام‌عرض آزمون تعیین سطح ۵ سطحی ایزوله و کارنامه مهارتی (لایه Facade سبک)."""

    back_to_chat_requested = Signal()
    profile_updated = Signal(dict)

    VIEW_SELECTION = 0
    VIEW_WIZARD = 1
    VIEW_LOADING = 2
    VIEW_RESULTS = 3

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("assessmentPanel")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        self.engine = AssessmentEngine()
        self._active_worker: Optional[QThread] = None

        ensure_local_assets()
        self._build_ui()
        self._connect_views()
        self._load_existing_profile_on_init()
        self.reload_theme()

    # ---------------------------------------------------------------
    # خواص سازگار با نسخه قبلی (Backward Compatibility)
    # ---------------------------------------------------------------

    @property
    def language_cards(self) -> Dict[str, SkillSelectorCard]:
        return self.setup_view.language_cards

    @property
    def skill_cards(self) -> Dict[str, SkillSelectorCard]:
        return self.setup_view.skill_cards

    @property
    def question_nav_buttons(self) -> List[QPushButton]:
        return self.quiz_view.question_nav_buttons

    @property
    def exam_questions(self) -> List[Dict[str, Any]]:
        return self.engine.exam_questions

    @property
    def user_answers(self) -> Dict[int, Any]:
        return self.engine.user_answers

    @property
    def current_q_index(self) -> int:
        return self.engine.current_q_index

    @current_q_index.setter
    def current_q_index(self, val: int) -> None:
        self.engine.current_q_index = int(val)

    @property
    def current_profile(self) -> Optional[Dict[str, Any]]:
        return self.engine.current_profile

    @current_profile.setter
    def current_profile(self, val: Optional[Dict[str, Any]]) -> None:
        self.engine.current_profile = val

    @property
    def shimmer_widget(self) -> AssessmentShimmerWidget:
        return self.loading_view.shimmer_widget

    @property
    def results_web_view(self):
        return self.results_view.results_web_view

    @property
    def results_web_page(self) -> AssessmentResultsWebPage:
        return self.results_view.results_web_page

    @property
    def btn_recommended_tier_exam(self) -> QPushButton:
        return self.results_view.btn_recommended_tier_exam

    @property
    def btn_retake_exam(self) -> QPushButton:
        return self.results_view.btn_retake_exam

    @property
    def btn_finish_to_chat(self) -> QPushButton:
        return self.results_view.btn_finish_to_chat

    # ---------------------------------------------------------------
    # ساخت پوسته هدر و QStackedWidget چهارنمای داخلی
    # ---------------------------------------------------------------

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(20, 10, 20, 15)
        root_layout.setSpacing(12)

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
        self.eval_model_combo.setObjectName("evalModelCombo")
        self.eval_model_combo.setMinimumWidth(160)
        populate_icon_combo(self.eval_model_combo, config.AVAILABLE_MODELS.keys())
        header_layout.addWidget(self.eval_model_combo)

        self.btn_view_saved_profile = QPushButton("📊 مشاهده آخرین کارنامه")
        self.btn_view_saved_profile.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_view_saved_profile.clicked.connect(self._show_saved_profile_view)
        self.btn_view_saved_profile.hide()
        header_layout.addWidget(self.btn_view_saved_profile)

        self.btn_back_to_chat = QPushButton(" بازگشت به محیط گفتگو ↩")
        self.btn_back_to_chat.setObjectName("newChatBtn")
        self.btn_back_to_chat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back_to_chat.clicked.connect(self._on_back_to_chat_clicked)
        header_layout.addWidget(self.btn_back_to_chat)

        root_layout.addWidget(self.header_frame)

        self.setup_view = AssessmentSetupView(self)
        self.quiz_view = AssessmentQuizView(self)
        self.loading_view = AssessmentLoadingView(self)
        self.results_view = AssessmentResultsView(self)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.setup_view)    # Index 0
        self.stack.addWidget(self.quiz_view)     # Index 1
        self.stack.addWidget(self.loading_view)  # Index 2
        self.stack.addWidget(self.results_view)  # Index 3

        root_layout.addWidget(self.stack, stretch=1)

    def _connect_views(self) -> None:
        self.setup_view.start_exam_requested.connect(self.start_assessment_exam)

        self.quiz_view.option_selected.connect(self._on_option_selected)
        self.quiz_view.short_answer_changed.connect(self._on_short_answer_changed)
        self.quiz_view.jump_requested.connect(self._jump_to_question)
        self.quiz_view.prev_requested.connect(self._go_prev_question)
        self.quiz_view.next_or_finish_requested.connect(self._go_next_or_finish_exam)
        self.quiz_view.cancel_requested.connect(self._cancel_active_exam)

        self.results_view.recommended_tier_requested.connect(self._start_recommended_tier_exam)
        self.results_view.retake_requested.connect(self._switch_to_selection_view)
        self.results_view.back_to_chat_requested.connect(self._on_back_to_chat_clicked)

    # ---------------------------------------------------------------
    # هماهنگی جریان شروع، اجرای سوالات و ارسال برای تحلیل هوش مصنوعی
    # ---------------------------------------------------------------

    def start_assessment_exam(self) -> None:
        langs, skills = self.setup_view.get_selected_specialties()
        try:
            questions = self.engine.start_exam(langs, skills)
        except ValueError as err:
            QMessageBox.warning(self, "محدودیت انتخاب آزمون", str(err))
            return

        self.quiz_view.rebuild_nav_bar(questions, self.engine.is_question_answered)
        self.stack.setCurrentIndex(self.VIEW_WIZARD)
        self._render_current_question()

    def _render_current_question(self) -> None:
        q = self.engine.get_current_question()
        if q is None:
            return
        self.quiz_view.render_question(
            question=q,
            q_index=self.engine.current_q_index,
            total=len(self.engine.exam_questions),
            answered_count=self.engine.get_answered_count(),
            saved_answer=self.engine.user_answers.get(self.engine.current_q_index),
        )

    def _on_option_selected(self, option_idx: int) -> None:
        self.engine.set_answer(self.engine.current_q_index, option_idx)
        self.quiz_view.refresh_nav_styles()
        self.quiz_view.update_counter(
            self.engine.current_q_index + 1,
            len(self.engine.exam_questions),
            self.engine.get_answered_count(),
        )

    def _on_short_answer_changed(self, text: str) -> None:
        if self.stack.currentIndex() == self.VIEW_WIZARD:
            self.engine.set_answer(self.engine.current_q_index, text)
            self.quiz_view.refresh_nav_styles()

    def _jump_to_question(self, target_idx: int) -> None:
        if 0 <= target_idx < len(self.engine.exam_questions):
            self.engine.current_q_index = target_idx
            self._render_current_question()

    def _go_prev_question(self) -> None:
        if self.engine.current_q_index > 0:
            self.engine.current_q_index -= 1
            self._render_current_question()

    def _go_next_or_finish_exam(self) -> None:
        if not self.engine.is_question_answered(self.engine.current_q_index):
            q = self.engine.get_current_question()
            if q and q["type"] in ("mcq", "bug_trap", "bug_hunt") and q.get("options"):
                QMessageBox.information(
                    self, "انتخاب گزینه", "لطفاً پیش از رفتن به مرحله بعد، یکی از گزینه‌ها را انتخاب کنید."
                )
            else:
                QMessageBox.information(
                    self, "ثبت پاسخ", "لطفاً پاسخ کوتاه خود را در کادر متنی بنویسید."
                )
            return

        if self.engine.current_q_index < len(self.engine.exam_questions) - 1:
            self.engine.current_q_index += 1
            self._render_current_question()
            return

        first_unanswered = self.engine.get_first_unanswered_index()
        if first_unanswered is not None:
            QMessageBox.information(
                self,
                "سوال بی‌پاسخ",
                f"سوال شماره {first_unanswered + 1} هنوز بدون پاسخ است. لطفاً پیش از ثبت نهایی، به آن پاسخ دهید.",
            )
            self._jump_to_question(first_unanswered)
            return

        self._submit_exam_for_ai_evaluation()

    def _cancel_active_exam(self) -> None:
        self.quiz_view.stop_timer()
        self.stack.setCurrentIndex(self.VIEW_SELECTION)

    def _submit_exam_for_ai_evaluation(self) -> None:
        self.quiz_view.stop_timer()
        langs, skills = self.setup_view.get_selected_specialties()
        exam_payload = self.engine.build_exam_payload(fallback_langs=langs, fallback_skills=skills)

        self.stack.setCurrentIndex(self.VIEW_LOADING)
        self.loading_view.start_loading()
        self.btn_back_to_chat.setEnabled(False)

        model_display = self.eval_model_combo.currentText() or "GPT"
        model_id = config.AVAILABLE_MODELS.get(model_display, config.AVAILABLE_MODELS.get("GPT", "gpt-6-luna"))

        worker = create_assessment_eval_worker(exam_payload, model_id, self)
        self._active_worker = worker
        worker.result_ready.connect(self._on_ai_evaluation_ready)
        worker.finished.connect(self._cleanup_worker)
        worker.start()

    def _cleanup_worker(self) -> None:
        if self._active_worker is not None:
            self._active_worker.deleteLater()
            self._active_worker = None

    def _on_ai_evaluation_ready(self, success: bool, profile_data: dict, error_msg: str) -> None:
        self.loading_view.stop_loading()
        self.btn_back_to_chat.setEnabled(True)

        if not success or not isinstance(profile_data, dict) or not profile_data:
            QMessageBox.critical(
                self,
                "خطا در تحلیل آزمون",
                f"ارتباط با مدل هوش مصنوعی برای تحلیل آزمون برقرار نشد:\n\n{error_msg}",
            )
            self.stack.setCurrentIndex(self.VIEW_WIZARD)
            return

        langs, skills = self.setup_view.get_selected_specialties()
        final_profile = self.engine.finalize_and_persist_profile(
            profile_data, fallback_langs=langs, fallback_skills=skills
        )

        self.btn_view_saved_profile.show()
        self.profile_updated.emit(final_profile)

        self.results_view.render_dashboard(final_profile)
        self.stack.setCurrentIndex(self.VIEW_RESULTS)

    def _start_recommended_tier_exam(self, target_tier: str) -> None:
        new_tier = normalize_tier_key(target_tier)
        curr_langs, curr_skills = self.setup_view.get_selected_specialties()
        selected_lang_ids = list(curr_langs.keys())[:MAX_LANGUAGES_PER_EXAM]
        selected_skill_ids = list(curr_skills.keys())[:MAX_SKILLS_PER_EXAM]

        if not selected_lang_ids and not selected_skill_ids and isinstance(self.current_profile, dict):
            tested_langs = self.current_profile.get("tested_languages") or [
                item.get("name")
                for item in (self.current_profile.get("language_scores") or [])
                if isinstance(item, dict)
            ]
            tested_skills = self.current_profile.get("tested_skills") or [
                item.get("name")
                for item in (self.current_profile.get("skill_scores") or [])
                if isinstance(item, dict)
            ]
            for name in tested_langs:
                if name in self.setup_view.language_cards and len(selected_lang_ids) < MAX_LANGUAGES_PER_EXAM:
                    selected_lang_ids.append(name)
            for name in tested_skills:
                if name in self.setup_view.skill_cards and len(selected_skill_ids) < MAX_SKILLS_PER_EXAM:
                    selected_skill_ids.append(name)

        if not selected_lang_ids and not selected_skill_ids and "Python" in self.setup_view.language_cards:
            selected_lang_ids.append("Python")

        self.setup_view.apply_selection(selected_lang_ids, selected_skill_ids, new_tier)
        self.start_assessment_exam()

    # ---------------------------------------------------------------
    # مدیریت تاریخچه کارنامه، تم و خروج ایمن (`shutdown`)
    # ---------------------------------------------------------------

    def _load_existing_profile_on_init(self) -> None:
        saved = self.engine.load_profile_from_storage()
        if saved:
            self.engine.current_profile = saved
            self.btn_view_saved_profile.show()
            self.results_view.update_recommended_tier_button(saved)

    def _show_saved_profile_view(self) -> None:
        if self.engine.current_profile:
            self.results_view.render_dashboard(self.engine.current_profile)
            self.stack.setCurrentIndex(self.VIEW_RESULTS)

    def _switch_to_selection_view(self) -> None:
        self.quiz_view.stop_timer()
        self.stack.setCurrentIndex(self.VIEW_SELECTION)

    def _on_back_to_chat_clicked(self) -> None:
        if self._active_worker is not None and self._active_worker.isRunning():
            return
        self.quiz_view.stop_timer()
        self.back_to_chat_requested.emit()

    def reload_theme(self) -> None:
        """آبشار به‌روزرسانی تم به پوسته، کارت‌ها، ویزارد، صفحه انتظار و داشبورد وب کارنامه."""
        self.setStyleSheet(build_panel_stylesheet())
        self.setup_view.apply_theme()
        self.quiz_view.apply_theme()
        self.loading_view.apply_theme()
        if self.stack.currentIndex() == self.VIEW_RESULTS and self.engine.current_profile:
            self.results_view.render_dashboard(self.engine.current_profile)

    apply_theme = reload_theme

    def shutdown(self) -> None:
        """توقف ایمن تایمر، انیمیشن شیمر و ترد تحلیل هوش مصنوعی هنگام بستن برنامه."""
        try:
            self.quiz_view.stop_timer()
            self.loading_view.stop_loading()
            if self._active_worker is not None:
                if hasattr(self._active_worker, "cancel"):
                    self._active_worker.cancel()
                self._active_worker.requestInterruption()
                try:
                    if self._active_worker.isRunning():
                        self._active_worker.wait(2000)
                        if self._active_worker.isRunning():
                            self._active_worker.setParent(None)
                except RuntimeError:
                    pass
        except Exception:
            pass


# نام معادل برای سازگاری کامل
AssessmentWidget = AssessmentPanel

__all__ = [
    "CURRENT_DIR",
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
    "AssessmentResultsWebPage",
    "SkillSelectorCard",
    "RadioOptionCard",
    "AssessmentShimmerWidget",
    "_LocalAssessmentEvalWorker",
    "AssessmentPanel",
    "AssessmentWidget",
]