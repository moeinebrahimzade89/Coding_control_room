"""
لایه رابط کاربری (Presentation Layer) - صفحات انتظار تحلیل (نمای ۲) و داشبورد کارنامه (نمای ۳)
(مسیر: ui/assessment/results_view.py)

مسئولیت‌ها:
۱. پیاده‌سازی `AssessmentShimmerWidget` (با کش رنگ‌های تم خارج از `paintEvent` و صفر کوئری در هر فریم)
   و نمای انتظار تحلیل هوش مصنوعی (`AssessmentLoadingView`).
۲. پیاده‌سازی صفحه وب سفارشی `AssessmentResultsWebPage` برای رهگیری لینک‌های عملیاتی کارنامه.
۳. پیاده‌سازی `AssessmentResultsView` شامل `QWebEngineView`، دکمه عملیاتی هوشمند صعود/نزول سطح
   (`promote` / `demote`)، دکمه آزمون مجدد و دکمه بازگشت به چت.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide6.QtCore import QEvent, Qt, QUrl, QUrlQuery, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui import widgets as ui_widgets
from ui.assessment.engine import (
    TIER_SHORT_LABELS,
    normalize_tier_key,
    resolve_recommended_tier_action,
)
from ui.assessment.results_renderer import RESOURCES_DIR, write_results_runtime_html


class AssessmentResultsWebPage(QWebEnginePage):
    """صفحه وب سفارشی کارنامه جهت رهگیری کلیک روی لینک‌های شروع آزمون سطح پیشنهادی."""

    tier_action_clicked = Signal(str, str)  # (action_type, target_level)

    def acceptNavigationRequest(
        self,
        url: QUrl,
        _type: QWebEnginePage.NavigationType,
        isMainFrame: bool,
    ) -> bool:
        if url.scheme() in ("http", "https", "app.action") and (
            url.host() == "app.action" or url.scheme() == "app.action"
        ):
            query = QUrlQuery(url)
            target_lvl = query.queryItemValue("level") or "intermediate"
            action_name = url.path().strip("/") or url.host()
            self.tier_action_clicked.emit(action_name, normalize_tier_key(target_lvl))
            return False
        return super().acceptNavigationRequest(url, _type, isMainFrame)


class AssessmentShimmerWidget(QWidget):
    """ویجت انیمیشن شیمر اسکلتی برای صفحه انتظار تحلیل هوش مصنوعی (بدون کوئری در paintEvent)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(210)
        self._offset = 0.0
        self._base_color: QColor = QColor("#25252d")
        self._highlight_color: QColor = QColor(229, 56, 59, 65)

        self.anim = QVariantAnimation(self)
        self.anim.setDuration(1400)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setLoopCount(-1)
        self.anim.valueChanged.connect(self._on_anim_step)

        self.refresh_theme_colors()

    def refresh_theme_colors(self, palette: Optional[Dict[str, Any]] = None) -> None:
        """به‌روزرسانی و کش رنگ‌های شیمر از پالت واحد تم (خارج از حلقه فریم‌محور paintEvent)."""
        pal = palette if isinstance(palette, dict) else ui_widgets.get_theme_palette()
        is_dark = pal.get("theme_mode", "dark") == "dark"

        self._base_color = QColor("#25252d" if is_dark else "#e5e7eb")
        hi_c = QColor(str(pal.get("accent") or "#e5383b"))
        if not hi_c.isValid():
            hi_c = QColor("#e5383b")
        hi_c.setAlpha(65 if is_dark else 45)
        self._highlight_color = hi_c
        self.update()

    def start(self) -> None:
        self.refresh_theme_colors()
        if self.anim.state() != QVariantAnimation.State.Running:
            self.anim.start()

    def stop(self) -> None:
        self.anim.stop()

    def _on_anim_step(self, val: Any) -> None:
        self._offset = float(val)
        self.update()

    def changeEvent(self, event) -> None:
        if event is not None and event.type() == QEvent.Type.StyleChange:
            self.refresh_theme_colors()
        super().changeEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        grad = QLinearGradient(0, 0, w, 0)
        pos = self._offset
        grad.setColorAt(max(0.0, pos - 0.3), self._base_color)
        grad.setColorAt(pos, self._highlight_color)
        grad.setColorAt(min(1.0, pos + 0.3), self._base_color)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)

        painter.drawRoundedRect(20, 12, w - 40, 38, 10, 10)
        half_w = (w - 56) // 2
        painter.drawRoundedRect(20, 64, half_w, 130, 12, 12)
        painter.drawRoundedRect(36 + half_w, 64, half_w, 130, 12, 12)
        painter.end()


class AssessmentLoadingView(QWidget):
    """نمای ۲ آزمون: صفحه انیمیشن اسکلت لودینگ حین تصحیح وزنی توسط هوش مصنوعی."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(60, 40, 60, 40)
        layout.setSpacing(18)
        layout.addStretch(1)

        self.loading_card = QFrame()
        self.loading_card.setObjectName("assessmentLoadingCard")
        c_layout = QVBoxLayout(self.loading_card)
        c_layout.setContentsMargins(30, 28, 30, 28)
        c_layout.setSpacing(16)

        self.loading_title_lbl = QLabel("🧠 هوش مصنوعی در حال تصحیح وزنی و ترسیم کارنامه ۵ سطحی شماست...")
        self.loading_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading_title_lbl.setStyleSheet(
            "font-size: 17px; font-weight: bold; background: transparent; border: none;"
        )

        self.loading_sub_lbl = QLabel(
            "پاسخ‌های چهارگزینه‌ای، شکار باگ و تشریحی شما بر اساس ضرایب سختی (۱.۰، ۱.۵ و ۲.۰) و معیارهای مهندسی (ai_rubric) "
            "در حال ارزیابی و نرمال‌سازی به مقیاس ۰ تا ۱۰۰ هستند.\nلطفاً چند ثانیه صبر کنید..."
        )
        self.loading_sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading_sub_lbl.setWordWrap(True)
        self.loading_sub_lbl.setStyleSheet("font-size: 13px; background: transparent; border: none;")

        self.shimmer_widget = AssessmentShimmerWidget(self.loading_card)

        c_layout.addWidget(self.loading_title_lbl)
        c_layout.addWidget(self.loading_sub_lbl)
        c_layout.addWidget(self.shimmer_widget)

        layout.addWidget(self.loading_card)
        layout.addStretch(1)

    def start_loading(self) -> None:
        self.shimmer_widget.start()

    def stop_loading(self) -> None:
        self.shimmer_widget.stop()

    def apply_theme(self, palette: Optional[Dict[str, Any]] = None) -> None:
        """همگام‌سازی رنگ‌های شیمر صفحه انتظار با پالت تم فعال."""
        self.shimmer_widget.refresh_theme_colors(palette)

    reload_theme = apply_theme


class AssessmentResultsView(QWidget):
    """نمای ۳ آزمون: داشبورد نموداری کارنامه ۵ سطحی در `QWebEngineView` و نوار عملیات پایینی."""

    recommended_tier_requested = Signal(str)  # target_level
    retake_requested = Signal()
    back_to_chat_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        self._results_web_loaded: bool = False
        self._pending_recommended_tier: Optional[str] = None
        self._last_profile: Optional[Dict[str, Any]] = None

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.results_web_view = QWebEngineView(self)
        try:
            settings = self.results_web_view.settings()
            settings.setFontSize(QWebEngineSettings.FontSize.DefaultFontSize, 15)
            settings.setFontSize(QWebEngineSettings.FontSize.DefaultFixedFontSize, 13)
            settings.setFontSize(QWebEngineSettings.FontSize.MinimumFontSize, 10)
        except Exception:
            pass

        self.results_web_page = AssessmentResultsWebPage(self.results_web_view)
        self.results_web_page.setBackgroundColor(Qt.GlobalColor.transparent)
        self.results_web_page.tier_action_clicked.connect(self._on_web_tier_action_clicked)
        self.results_web_view.setPage(self.results_web_page)
        self.results_web_view.loadFinished.connect(self._on_results_web_loaded)

        layout.addWidget(self.results_web_view, stretch=1)

        self.results_footer = QFrame()
        self.results_footer.setObjectName("assessmentFooterBar")
        f_layout = QHBoxLayout(self.results_footer)
        f_layout.setContentsMargins(18, 10, 18, 10)
        f_layout.setSpacing(10)

        self.saved_status_lbl = QLabel(
            "✅ این پروفایل مهارتی در پایگاه داده ذخیره و با تاریخچه زبان‌های قبلی شما ادغام شده است."
        )
        self.saved_status_lbl.setObjectName("fieldLabel")

        self.btn_recommended_tier_exam = QPushButton("🚀 شرکت در آزمون سطح پیشنهادی")
        self.btn_recommended_tier_exam.setObjectName("recommendedTierBtn")
        self.btn_recommended_tier_exam.setFixedHeight(38)
        self.btn_recommended_tier_exam.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recommended_tier_exam.clicked.connect(self._on_recommended_btn_clicked)
        self.btn_recommended_tier_exam.hide()

        self.btn_retake_exam = QPushButton("🔄 ویرایش تخصص‌ها / آزمون مجدد")
        self.btn_retake_exam.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_retake_exam.clicked.connect(self.retake_requested.emit)

        self.btn_finish_to_chat = QPushButton("💬 شروع گفتگو با پروفایل جدید")
        self.btn_finish_to_chat.setObjectName("submitBtn")
        self.btn_finish_to_chat.setFixedSize(205, 38)
        self.btn_finish_to_chat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_finish_to_chat.clicked.connect(self.back_to_chat_requested.emit)

        f_layout.addWidget(self.saved_status_lbl)
        f_layout.addStretch(1)
        f_layout.addWidget(self.btn_recommended_tier_exam)
        f_layout.addWidget(self.btn_retake_exam)
        f_layout.addWidget(self.btn_finish_to_chat)

        layout.addWidget(self.results_footer)

    @property
    def is_web_loaded(self) -> bool:
        return self._results_web_loaded

    @property
    def pending_recommended_tier(self) -> Optional[str]:
        return self._pending_recommended_tier

    @pending_recommended_tier.setter
    def pending_recommended_tier(self, value: Optional[str]) -> None:
        self._pending_recommended_tier = value

    def _on_results_web_loaded(self, ok: bool) -> None:
        self._results_web_loaded = bool(ok)

    def _on_recommended_btn_clicked(self) -> None:
        if self._pending_recommended_tier:
            self.recommended_tier_requested.emit(self._pending_recommended_tier)

    def _on_web_tier_action_clicked(self, _action_name: str, target_level: str) -> None:
        if target_level:
            self._pending_recommended_tier = target_level
            self.recommended_tier_requested.emit(target_level)

    def update_recommended_tier_button(self, profile_data: Optional[Dict[str, Any]]) -> None:
        """بررسی پیشنهاد صعود/نزول (`promote` / `demote`) و تنظیم دکمه عملیاتی شروع مستقیم."""
        next_tier, rec = resolve_recommended_tier_action(profile_data)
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

    def render_dashboard(self, profile_data: Dict[str, Any]) -> None:
        """تولید فایل runtime کارنامه و بارگذاری سبک آن در `QWebEngineView`."""
        self._last_profile = profile_data
        self.update_recommended_tier_button(profile_data)

        written_path, html_content = write_results_runtime_html(profile_data)
        if written_path is not None and written_path.is_file():
            self.results_web_view.setUrl(QUrl.fromLocalFile(str(written_path)))
        else:
            base_url = QUrl.fromLocalFile(str(RESOURCES_DIR) + "/")
            self.results_web_view.setHtml(html_content, base_url)

    def reload_theme(self) -> None:
        if self._last_profile is not None:
            self.render_dashboard(self._last_profile)


__all__ = [
    "AssessmentResultsWebPage",
    "AssessmentShimmerWidget",
    "AssessmentLoadingView",
    "AssessmentResultsView",
]