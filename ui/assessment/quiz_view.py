"""
لایه رابط کاربری (Presentation Layer) - صفحه برگزاری ویزارد آزمون (نمای ۱)
(مسیر: ui/assessment/quiz_view.py)

مسئولیت‌ها:
۱. پیاده‌سازی کارت رادیویی بزرگ برای گزینه‌های چهارگزینه‌ای (`RadioOptionCard`) با کش توکن‌های تم.
۲. پیاده‌سازی صفحه ویزارد مرحله‌ای آزمون (`AssessmentQuizView`) شامل کارت مرکزی شناور،
   نوار پیشرفت زنده، نوار ناوبری عددی تا ۲۵ دکمه در گرید متوازن (با کش وضعیت دکمه‌ها جهت حذف
   بازنویسی‌های تکراری QSS هنگام تایپ پاسخ تشریحی)، نمایش کد Monospace، گزینه‌های رادیویی،
   کادر پاسخ تشریحی و دکمه‌های ناوبری قبلی/بعدی/پایان/انصراف.
۳. ارتباط کاملاً مستقل از طریق سیگنال‌ها بدون وابستگی مستقیم به سایر صفحات یا دیتابیس.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.assessment import styles as assessment_styles
from ui.assessment.engine import (
    SUB_DIFFICULTY_META,
    TIER_SHORT_LABELS,
    normalize_tier_key,
)
from ui.assessment.styles import (
    build_nav_button_stylesheet,
    build_radio_option_styles,
    build_weight_badge_stylesheet,
)
from ui.widgets import RIGHT, force_rtl


class RadioOptionCard(QFrame):
    """کارت رادیویی بزرگ با فیدبک لمسی برای گزینه‌های چهارگزینه‌ای در ویزارد آزمون."""

    clicked_option = Signal(int)

    def __init__(
        self,
        option_index: int,
        option_text: str,
        parent: Optional[QWidget] = None,
        tokens: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(parent)
        self.option_index = option_index
        self.option_text = option_text
        self.is_checked = False
        self._theme_tokens: Optional[Dict[str, Any]] = tokens

        self.setObjectName("radioOptionCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        self.radio_circle = QLabel()
        self.radio_circle.setFixedSize(22, 22)
        self.radio_circle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.text_label = QLabel(option_text)
        self.text_label.setWordWrap(True)
        self.text_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.text_label.setAlignment(RIGHT | Qt.AlignmentFlag.AlignVCenter)

        layout.addWidget(self.radio_circle)
        layout.addWidget(self.text_label, stretch=1)

        self._refresh_styles()

    def set_checked(self, checked: bool) -> None:
        new_state = bool(checked)
        if self.is_checked == new_state:
            return
        self.is_checked = new_state
        self._refresh_styles()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked_option.emit(self.option_index)
            event.accept()
            return
        super().mousePressEvent(event)

    def _refresh_styles(self) -> None:
        """اعمال استایل گزینه با تکیه بر توکن‌های کش‌شده بدون کوئری تکراری."""
        if self._theme_tokens is None:
            self._theme_tokens = assessment_styles.get_assessment_theme_tokens()
        styles = build_radio_option_styles(self.is_checked, tokens=self._theme_tokens)
        self.setStyleSheet(styles["card"])
        self.radio_circle.setText("●" if self.is_checked else "")
        self.radio_circle.setStyleSheet(styles["circle"])
        self.text_label.setStyleSheet(styles["label"])

    def apply_theme(self, tokens: Optional[Dict[str, Any]] = None) -> None:
        """به‌روزرسانی توکن‌های تم گزینه و اعمال استایل‌های جدید."""
        self._theme_tokens = (
            tokens if tokens is not None else assessment_styles.get_assessment_theme_tokens()
        )
        self._refresh_styles()


class AssessmentQuizView(QWidget):
    """نمای ۱ آزمون: ویزارد مرحله‌ای پاسخ‌گویی به سوالات وزنی با نوار ناوبری ۲۵ دکمه‌ای."""

    option_selected = Signal(int)
    short_answer_changed = Signal(str)
    jump_requested = Signal(int)
    prev_requested = Signal()
    next_or_finish_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        self.question_nav_buttons: List[QPushButton] = []
        self._nav_btn_states: List[Optional[tuple]] = []
        self._theme_tokens: Optional[Dict[str, Any]] = None
        self._total_questions: int = 0
        self._current_index: int = 0
        self._answered_checker: Optional[Callable[[int], bool]] = None
        self._progress_timer = QTimer(self)
        self._progress_timer.setSingleShot(True)
        self._progress_timer.timeout.connect(self.update_progress_bar)

        self._build_ui()

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(32, 8, 32, 8)
        outer_layout.setSpacing(12)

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

        # نوار پیشرفت باریک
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

        # نوار ناوبری عددی سوالات (تا ۲۵ دکمه در چیدمان گرید متوازن)
        self.question_nav_frame = QFrame()
        self.question_nav_frame.setObjectName("questionNavFrame")
        nav_frame_outer = QVBoxLayout(self.question_nav_frame)
        nav_frame_outer.setContentsMargins(10, 7, 10, 7)
        nav_frame_outer.setSpacing(4)

        self.question_nav_grid = QGridLayout()
        self.question_nav_grid.setContentsMargins(0, 0, 0, 0)
        self.question_nav_grid.setHorizontalSpacing(5)
        self.question_nav_grid.setVerticalSpacing(5)
        self.question_nav_grid.setAlignment(Qt.AlignmentFlag.AlignCenter)

        nav_frame_outer.addLayout(self.question_nav_grid)
        card_layout.addWidget(self.question_nav_frame)

        # اسکرول داخلی متن سوال، قطعه کد و گزینه‌ها
        q_scroll = QScrollArea()
        q_scroll.setWidgetResizable(True)
        q_scroll.setFrameShape(QFrame.Shape.NoFrame)
        q_scroll.setStyleSheet("background: transparent;")

        q_body = QWidget()
        q_body.setStyleSheet("background: transparent;")
        self.q_body_layout = QVBoxLayout(q_body)
        self.q_body_layout.setContentsMargins(4, 6, 8, 6)
        self.q_body_layout.setSpacing(14)

        self.q_prompt_lbl = QLabel("")
        self.q_prompt_lbl.setWordWrap(True)
        self.q_prompt_lbl.setAlignment(RIGHT | Qt.AlignmentFlag.AlignTop)
        self.q_prompt_lbl.setObjectName("wizardQuestionPrompt")
        self.q_body_layout.addWidget(self.q_prompt_lbl)

        self.q_code_box = QTextEdit()
        self.q_code_box.setReadOnly(True)
        self.q_code_box.setObjectName("wizardCodeBox")
        self.q_code_box.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.q_code_box.setMinimumHeight(120)
        self.q_code_box.setMaximumHeight(210)
        self.q_code_box.hide()
        self.q_body_layout.addWidget(self.q_code_box)

        self.options_container = QWidget()
        self.options_container.setStyleSheet("background: transparent;")
        self.options_layout = QVBoxLayout(self.options_container)
        self.options_layout.setContentsMargins(0, 0, 0, 0)
        self.options_layout.setSpacing(10)
        self.q_body_layout.addWidget(self.options_container)

        self.short_answer_box = QTextEdit()
        self.short_answer_box.setObjectName("wizardShortAnswer")
        self.short_answer_box.setPlaceholderText(
            "پاسخ فنی، تحلیل یا راه‌حل خود را در چند سطر بنویسید (موتور هوش مصنوعی منطق پاسخ شما را بر اساس معیار ارزیابی و ضریب سوال بررسی می‌کند)..."
        )
        force_rtl(self.short_answer_box)
        self.short_answer_box.setMinimumHeight(110)
        self.short_answer_box.setMaximumHeight(210)
        self.short_answer_box.textChanged.connect(
            lambda: self.short_answer_changed.emit(self.short_answer_box.toPlainText().strip())
        )
        self.short_answer_box.hide()
        self.q_body_layout.addWidget(self.short_answer_box)

        self.q_body_layout.addStretch(1)
        q_scroll.setWidget(q_body)
        card_layout.addWidget(q_scroll, stretch=1)

        # نوار دکمه‌های ناوبری پایین ویزارد
        nav_row = QHBoxLayout()
        nav_row.setSpacing(10)

        self.btn_cancel_exam = QPushButton("انصراف و تغییر تخصص‌ها")
        self.btn_cancel_exam.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel_exam.clicked.connect(self.cancel_requested.emit)

        self.btn_prev_q = QPushButton("➔ سوال قبلی")
        self.btn_prev_q.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev_q.clicked.connect(self.prev_requested.emit)

        self.btn_next_q = QPushButton("سوال بعدی ⬅")
        self.btn_next_q.setObjectName("submitBtn")
        self.btn_next_q.setFixedSize(195, 38)
        self.btn_next_q.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next_q.clicked.connect(self.next_or_finish_requested.emit)

        nav_row.addWidget(self.btn_cancel_exam)
        nav_row.addStretch(1)
        nav_row.addWidget(self.btn_prev_q)
        nav_row.addWidget(self.btn_next_q)
        card_layout.addLayout(nav_row)

        outer_layout.addWidget(self.wizard_card, stretch=1)

    # ---------------------------------------------------------------
    # متدهای عمومی کنترل نوار ناوبری و رندر سوال فعلی
    # ---------------------------------------------------------------

    def rebuild_nav_bar(
        self,
        questions: List[Dict[str, Any]],
        answered_checker: Callable[[int], bool],
    ) -> None:
        """ساخت مجدد نوار ناوبری عددی متوازن (تا ۱۳ دکمه در هر ردیف؛ ۲ ردیف برای ۱۵ تا ۲۵ سوال)."""
        while self.question_nav_grid.count():
            item = self.question_nav_grid.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        self.question_nav_buttons.clear()
        self._nav_btn_states.clear()

        self._answered_checker = answered_checker
        self._total_questions = len(questions)
        if self._total_questions <= 0:
            self.question_nav_frame.hide()
            return

        self.question_nav_frame.show()
        max_cols = 13
        cols_per_row = (
            self._total_questions if self._total_questions <= max_cols else math.ceil(self._total_questions / 2.0)
        )

        for idx, q in enumerate(questions):
            btn = QPushButton(str(idx + 1))
            btn.setFixedSize(30, 26)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            sub_lbl = SUB_DIFFICULTY_META.get(q.get("sub_difficulty", "medium"), ("متوسط", 1.5, ""))[0]
            btn.setToolTip(f"سوال {idx + 1}: {q['topic']} ({sub_lbl})")
            btn.clicked.connect(lambda checked=False, i=idx: self.jump_requested.emit(i))

            row, col = divmod(idx, cols_per_row)
            self.question_nav_grid.addWidget(btn, row, col)
            self.question_nav_buttons.append(btn)

        self._nav_btn_states = [None] * self._total_questions
        self.refresh_nav_styles()

    def refresh_nav_styles(self, tokens: Optional[Dict[str, Any]] = None) -> None:
        """به‌روزرسانی هوشمند و تفاضلی استایل دکمه‌های نوار ناوبری بدون بازنویسی تکراری QSS."""
        if not self.question_nav_buttons:
            return

        if tokens is not None:
            self._theme_tokens = tokens
        elif self._theme_tokens is None:
            self._theme_tokens = assessment_styles.get_assessment_theme_tokens()
        t = self._theme_tokens

        theme_sig = (t.get("theme_mode"), t.get("accent"), t.get("text_rgb"), t.get("muted"))
        style_curr = build_nav_button_stylesheet(True, False, tokens=t)
        style_ans = build_nav_button_stylesheet(False, True, tokens=t)
        style_idle = build_nav_button_stylesheet(False, False, tokens=t)

        if len(self._nav_btn_states) != len(self.question_nav_buttons):
            self._nav_btn_states = [None] * len(self.question_nav_buttons)

        for idx, btn in enumerate(self.question_nav_buttons):
            is_current = idx == self._current_index
            is_answered = bool(self._answered_checker(idx)) if self._answered_checker else False
            new_state = (is_current, is_answered, theme_sig)
            if self._nav_btn_states[idx] == new_state:
                continue

            if is_current:
                btn.setStyleSheet(style_curr)
            elif is_answered:
                btn.setStyleSheet(style_ans)
            else:
                btn.setStyleSheet(style_idle)
            self._nav_btn_states[idx] = new_state

    def render_question(
        self,
        question: Dict[str, Any],
        q_index: int,
        total: int,
        answered_count: int,
        saved_answer: Any,
    ) -> None:
        self._current_index = q_index
        self._total_questions = total
        q_num = q_index + 1

        topic_text = f"📌 {question['topic']}"
        if question.get("sub_topic"):
            topic_text += f" • {question['sub_topic']}"
        self.q_topic_badge.setText(topic_text)

        target_lvl_key = normalize_tier_key(question.get("target_level", "intermediate"))
        self.q_tier_badge.setText(f"سطح: {TIER_SHORT_LABELS.get(target_lvl_key, 'متوسط')}")

        type_titles = {
            "mcq": "چهارگزینه‌ای سناریومحور",
            "bug_trap": "🐞 شکار باگ در کد",
            "bug_hunt": "🐞 شکار باگ در کد",
            "short_answer": "✍️ تشریحی کوتاه",
        }
        self.q_type_badge.setText(type_titles.get(question["type"], "سوال فنی"))

        sub_diff_key = str(question.get("sub_difficulty", "medium")).lower()
        sub_label, default_w, sub_color = SUB_DIFFICULTY_META.get(sub_diff_key, ("متوسط", 1.5, "#f59e0b"))
        weight_val = question.get("weight", default_w)
        self.q_weight_badge.setText(f"⚖️ دشواری: {sub_label} (ضریب {weight_val:g})")
        self.q_weight_badge.setStyleSheet(build_weight_badge_stylesheet(sub_color))

        self.update_counter(q_num, total, answered_count)
        self._progress_timer.start(10)
        self.refresh_nav_styles()

        self.q_prompt_lbl.setText(question["prompt"])

        code_snippet = (question.get("code") or "").strip()
        if code_snippet:
            self.q_code_box.setPlainText(code_snippet)
            self.q_code_box.show()
        else:
            self.q_code_box.clear()
            self.q_code_box.hide()

        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        if question["type"] in ("mcq", "bug_trap", "bug_hunt") and question.get("options"):
            if self._theme_tokens is None:
                self._theme_tokens = assessment_styles.get_assessment_theme_tokens()
            t = self._theme_tokens

            self.short_answer_box.hide()
            self.options_container.show()
            for opt_i, opt_text in enumerate(question["options"]):
                opt_card = RadioOptionCard(opt_i, opt_text, self.options_container, tokens=t)
                opt_card.set_checked(saved_answer == opt_i)
                opt_card.clicked_option.connect(self._on_option_clicked)
                self.options_layout.addWidget(opt_card)
        else:
            self.options_container.hide()
            self.short_answer_box.blockSignals(True)
            self.short_answer_box.setPlainText(str(saved_answer or ""))
            self.short_answer_box.blockSignals(False)
            self.short_answer_box.show()

        self.btn_prev_q.setEnabled(q_index > 0)
        self.btn_next_q.setText("✅ پایان و تحلیل هوش مصنوعی" if q_index == total - 1 else "سوال بعدی ⬅")

    def _on_option_clicked(self, option_idx: int) -> None:
        for i in range(self.options_layout.count()):
            item = self.options_layout.itemAt(i)
            w = item.widget() if item is not None else None
            if isinstance(w, RadioOptionCard):
                w.set_checked(w.option_index == option_idx)
        self.option_selected.emit(option_idx)

    def update_counter(self, q_num: int, total: int, answered_count: int) -> None:
        self.q_counter_lbl.setText(f"سوال {q_num} از {total} (پاسخ‌داده‌شده: {answered_count})")

    def update_progress_bar(self) -> None:
        total = max(1, self._total_questions)
        ratio = float(self._current_index + 1) / float(total)
        track_w = max(40, self.progress_track.width())
        self.progress_fill.setFixedWidth(int(track_w * ratio))

    def stop_timer(self) -> None:
        """توقف ایمن تایمرهای داخلی ویزارد هنگام خروج از آزمون یا بستن برنامه."""
        if self._progress_timer.isActive():
            self._progress_timer.stop()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.update_progress_bar()

    def apply_theme(self, tokens: Optional[Dict[str, Any]] = None) -> None:
        """به‌روزرسانی یک‌باره توکن‌های تم و انتشار آن به نوار ناوبری و کارت‌های گزینه‌ها."""
        t = tokens if tokens is not None else assessment_styles.get_assessment_theme_tokens()
        self._theme_tokens = t
        self.refresh_nav_styles(t)
        for i in range(self.options_layout.count()):
            item = self.options_layout.itemAt(i)
            w = item.widget() if item is not None else None
            if isinstance(w, RadioOptionCard):
                w.apply_theme(t)


__all__ = [
    "RadioOptionCard",
    "AssessmentQuizView",
]