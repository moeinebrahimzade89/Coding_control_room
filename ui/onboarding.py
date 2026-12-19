"""
کامپوننت راه‌اندازی اولیه (Onboarding Wizard)
مسیر: ui/onboarding.py
---------------------------------------------------
این پنجره در اولین اجرای برنامه باز می‌شود تا تنظیمات پایه (تم، رنگ، کلیدهای API)
را از کاربر بگیرد و یک آموزش کوتاه تصویری ارائه دهد.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from data import storage


class CustomWarningBox(QDialog):
    """یک دیالوگ خطای سفارشی و مدرن برای جایگزینی QMessageBox پیش‌فرض"""

    def __init__(
        self,
        title: str,
        message: str,
        parent: Optional[QWidget] = None,
        *,
        theme_mode: str = "dark",
        accent_hex: str = "#e5383b",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(350)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # حذف حاشیه‌های ویندوز و شفاف کردن پس‌زمینه دیالوگ
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        resolved_mode = storage.resolve_theme(theme_mode)
        is_dark = resolved_mode == "dark"
        accent_q = QColor(accent_hex)
        if not accent_q.isValid():
            accent_q = QColor("#e5383b")
        accent_base = accent_q.name()
        accent_hover = accent_q.darker(115).name()

        bg_color = "#2a2a2a" if is_dark else "#ffffff"
        text_color = "#ffffff" if is_dark else "#1f2937"
        title_color = "#ffc300" if is_dark else "#b45309"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)

        frame = QFrame(self)
        frame.setStyleSheet(f"""
            QFrame {{
                background-color: {bg_color};
                border: 2px solid {accent_base};
                border-radius: 10px;
            }}
            QLabel {{
                color: {text_color};
                font-size: 14px;
                border: none;
            }}
            QPushButton {{
                background-color: {accent_base};
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 25px;
                font-weight: bold;
                font-size: 14px;
            }}
            QPushButton:hover {{
                background-color: {accent_hover};
            }}
        """)

        # اضافه کردن سایه
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(15)
        shadow.setColor(QColor(0, 0, 0, 150))
        shadow.setOffset(0, 4)
        frame.setGraphicsEffect(shadow)

        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(20, 20, 20, 20)

        title_lbl = QLabel(f"⚠️ {title}")
        title_lbl.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {title_color};")

        msg_lbl = QLabel(message)
        msg_lbl.setWordWrap(True)
        msg_lbl.setStyleSheet("padding: 2px 0px;")

        btn_ok = QPushButton("متوجه شدم")
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(self.accept)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch(1)
        btn_layout.addWidget(btn_ok)

        frame_layout.addWidget(title_lbl)
        frame_layout.addSpacing(10)
        frame_layout.addWidget(msg_lbl)
        frame_layout.addSpacing(15)
        frame_layout.addLayout(btn_layout)

        layout.addWidget(frame)


class OnboardingWindow(QDialog):
    _ONBOARDING_COLORS: Tuple[Tuple[str, str, str], ...] = (
        ("قرمز", "red", "#e5383b"),
        ("آبی", "blue", "#3b82f6"),
        ("سبز", "green", "#10b981"),
        ("نارنجی", "orange", "#f97316"),
        ("زرد", "yellow", "#eab308"),
        ("بنفش", "purple", "#a855f7"),
        ("صورتی", "pink", "#ec4899"),
        ("مشکی", "black", "#3f3f46"),
        ("قهوه‌ای", "brown", "#92400e"),
        ("سرمه‌ای", "navy", "#1e3a8a"),
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("خوش آمدید")
        self.resize(750, 500)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # حذف حاشیه‌های پیش‌فرض ویندوز برای طراحی مدرن‌تر
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # متغیرهای موقت برای ذخیره انتخاب‌های کاربر
        self.selected_theme: str = "dark"
        self.selected_color: str = "red"
        self._color_hex_map: Dict[str, str] = {
            key: hex_code for _, key, hex_code in self._ONBOARDING_COLORS
        }
        self._tutorial_header_labels: List[QLabel] = []
        self._tutorial_desc_labels: List[QLabel] = []

        self._build_ui()
        # اعمال یک‌باره تم و رنگ اولیه پس از ساخت تمام اسلایدها
        self._apply_theme_style()

    def _get_selected_accent_pair(self) -> Tuple[str, str]:
        base = self._color_hex_map.get(self.selected_color, "#e5383b")
        c = QColor(base)
        if not c.isValid():
            c = QColor("#e5383b")
        return c.name(), c.darker(115).name()

    def _refresh_theme_buttons_style(self) -> None:
        if not hasattr(self, "btn_dark"):
            return
        accent_base, _ = self._get_selected_accent_pair()
        theme_buttons = (
            ("dark", self.btn_dark, "#2a2a2a", "#ffffff"),
            ("light", self.btn_light, "#f0f0f0", "#111111"),
            ("system", self.btn_system, "#2a2a2a", "#ffffff"),
            ("adaptive", self.btn_adaptive, "#2a2a2a", "#ffffff"),
        )
        for btn_mode, btn, bg_hex, fg_hex in theme_buttons:
            border_css = f"2px solid {accent_base}" if self.selected_theme == btn_mode else "2px solid transparent"
            btn.setStyleSheet(
                f"font-size: 16px; background-color: {bg_hex}; color: {fg_hex}; "
                f"border: {border_css}; border-radius: 10px;"
            )

    def _refresh_color_buttons_style(self, resolved_mode: Optional[str] = None) -> None:
        if not hasattr(self, "color_btns"):
            return
        eff_mode = resolved_mode or storage.resolve_theme(self.selected_theme)
        active_border_color = "#ffffff" if eff_mode == "dark" else "#111827"
        for k, btn in self.color_btns.items():
            hex_code = self._color_hex_map.get(k, "#e5383b")
            border_css = f"3px solid {active_border_color}" if k == self.selected_color else "3px solid transparent"
            btn.setStyleSheet(
                f"background-color: {hex_code}; color: #ffffff; font-size: 16px; "
                f"border: {border_css}; border-radius: 6px;"
            )

    def _apply_theme_style(self, mode: Optional[str] = None) -> None:
        """اعمال پویا و لحظه‌ای استایل بر اساس تم و رنگ انتخابی کاربر"""
        resolved_mode = storage.resolve_theme(mode if mode is not None else self.selected_theme)
        accent_base, accent_hover = self._get_selected_accent_pair()

        if resolved_mode == "dark":
            bg_color = "#1e1e1e"
            panel_color = "#2a2a2a"
            text_color = "#ffffff"
            subtext_color = "#aaaaaa"
            border_color = "#444444"
        else:
            bg_color = "#f5f5f5"
            panel_color = "#ffffff"
            text_color = "#111111"
            subtext_color = "#555555"
            border_color = "#cccccc"

        self.setStyleSheet(f"""
            QDialog {{ background: transparent; }}
            QFrame#mainFrame {{
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-radius: 12px;
            }}
            QLabel {{
                color: {text_color};
                font-size: 14px;
            }}
            QLabel#titleLabel {{
                font-size: 22px;
                font-weight: bold;
                color: {text_color};
                margin-bottom: 10px;
            }}
            QLabel#subtitleLabel {{
                font-size: 14px;
                color: {subtext_color};
                margin-bottom: 20px;
            }}
            QPushButton {{
                background-color: {panel_color};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 6px;
                padding: 8px 15px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {border_color};
            }}
            QPushButton#primaryBtn {{
                background-color: {accent_base};
                color: white;
                border: none;
            }}
            QPushButton#primaryBtn:hover {{
                background-color: {accent_hover};
            }}
            QLineEdit {{
                background-color: {panel_color};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 6px;
                padding: 10px;
                font-size: 14px;
            }}
            QLineEdit:focus {{
                border: 1px solid {accent_base};
            }}
        """)

        for h_lbl in self._tutorial_header_labels:
            h_lbl.setStyleSheet(f"font-weight: bold; font-size: 16px; color: {accent_base};")
        for d_lbl in self._tutorial_desc_labels:
            d_lbl.setStyleSheet(f"color: {subtext_color}; font-size: 14px;")

        self._refresh_theme_buttons_style()
        self._refresh_color_buttons_style(resolved_mode)

    @staticmethod
    def _center_widget(inner_widget: QWidget) -> QHBoxLayout:
        """متد کمکی برای وسط‌چین کردن افقی ویجت‌ها در اسلایدها (جلوگیری از تکرار کد)"""
        h_layout = QHBoxLayout()
        h_layout.addStretch(1)
        h_layout.addWidget(inner_widget)
        h_layout.addStretch(1)
        return h_layout

    def _build_ui(self) -> None:
        # فریم اصلی با گوشه‌های گرد و سایه
        self.main_frame = QFrame(self)
        self.main_frame.setObjectName("mainFrame")

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(20)
        shadow.setColor(QColor(0, 0, 0, 150))
        shadow.setOffset(0, 5)
        self.main_frame.setGraphicsEffect(shadow)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.addWidget(self.main_frame)

        frame_layout = QVBoxLayout(self.main_frame)
        frame_layout.setContentsMargins(30, 30, 30, 20)

        # استک برای اسلایدها
        self.stack = QStackedWidget()
        frame_layout.addWidget(self.stack)

        # ساخت اسلایدها
        self.stack.addWidget(self._build_theme_slide())
        self.stack.addWidget(self._build_color_slide())
        self.stack.addWidget(self._build_api_slide())
        self.stack.addWidget(self._build_tutorial_slide())

        # نوار پایین (دکمه‌های ناوبری)
        nav_layout = QHBoxLayout()

        self.btn_prev = QPushButton("مرحله قبل")
        self.btn_prev.clicked.connect(self._prev_slide)
        self.btn_prev.hide()  # در اسلاید اول مخفی است

        self.btn_skip = QPushButton("رد کردن")
        self.btn_skip.clicked.connect(self._skip_slide)

        self.btn_next = QPushButton("مرحله بعد")
        self.btn_next.setObjectName("primaryBtn")
        self.btn_next.clicked.connect(self._next_slide)

        nav_layout.addWidget(self.btn_prev)
        nav_layout.addStretch(1)
        nav_layout.addWidget(self.btn_skip)
        nav_layout.addWidget(self.btn_next)

        frame_layout.addLayout(nav_layout)

        self.stack.currentChanged.connect(self._update_nav_buttons)

    # ==========================================
    # اسلاید ۱: انتخاب تم
    # ==========================================
    def _build_theme_slide(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        title = QLabel("قدم اول: انتخاب پوسته")
        title.setObjectName("titleLabel")
        subtitle = QLabel("ترجیح می‌دهید در چه محیطی کار کنید؟ (بعداً قابل تغییر است)")
        subtitle.setObjectName("subtitleLabel")

        layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)

        grid = QGridLayout()
        grid.setSpacing(20)

        self.btn_dark = QPushButton("🌙 محیط تاریک")
        self.btn_dark.setFixedSize(180, 110)

        self.btn_light = QPushButton("☀️ محیط روشن")
        self.btn_light.setFixedSize(180, 110)

        self.btn_system = QPushButton("💻 سیستمی")
        self.btn_system.setFixedSize(180, 110)

        self.btn_adaptive = QPushButton("⏳ تطبیقی (ساعت)")
        self.btn_adaptive.setFixedSize(180, 110)

        self.btn_dark.clicked.connect(lambda: self._select_theme("dark"))
        self.btn_light.clicked.connect(lambda: self._select_theme("light"))
        self.btn_system.clicked.connect(lambda: self._select_theme("system"))
        self.btn_adaptive.clicked.connect(lambda: self._select_theme("adaptive"))

        grid.addWidget(self.btn_dark, 0, 0)
        grid.addWidget(self.btn_light, 0, 1)
        grid.addWidget(self.btn_system, 1, 0)
        grid.addWidget(self.btn_adaptive, 1, 1)

        grid_widget = QWidget()
        grid_widget.setLayout(grid)

        layout.addLayout(self._center_widget(grid_widget))
        layout.addStretch(1)

        # مقداردهی اولیه استایل دکمه‌ها
        self._select_theme("dark")
        return widget

    def _select_theme(self, mode: str) -> None:
        self.selected_theme = mode

        # استفاده از تابع متمرکز در storage برای محاسبه تم واقعی (حذف کد تکراری)
        preview_mode = storage.resolve_theme(mode)
        self._apply_theme_style(preview_mode)  # تغییر زنده استایل کل پنجره

        theme_buttons = (
            ("dark", self.btn_dark, "#2a2a2a", "#ffffff"),
            ("light", self.btn_light, "#f0f0f0", "#111111"),
            ("system", self.btn_system, "#2a2a2a", "#ffffff"),
            ("adaptive", self.btn_adaptive, "#2a2a2a", "#ffffff"),
        )
        for btn_mode, btn, bg_hex, fg_hex in theme_buttons:
            border_css = "2px solid #e5383b" if mode == btn_mode else "2px solid transparent"
            btn.setStyleSheet(
                f"font-size: 16px; background-color: {bg_hex}; color: {fg_hex}; "
                f"border: {border_css}; border-radius: 10px;"
            )

    # ==========================================
    # اسلاید ۲: انتخاب رنگ سیستم
    # ==========================================
    def _build_color_slide(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        title = QLabel("قدم دوم: رنگ سیستم")
        title.setObjectName("titleLabel")
        subtitle = QLabel("رنگ اصلی دکمه‌ها و المان‌های برنامه را انتخاب کنید.")
        subtitle.setObjectName("subtitleLabel")

        layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)

        grid = QGridLayout()
        grid.setSpacing(10)

        # رنگ‌ها با کدهای HEX مدرن
        colors = [
            ("قرمز", "red", "#e5383b"), ("آبی", "blue", "#3b82f6"),
            ("سبز", "green", "#10b981"), ("نارنجی", "orange", "#fb923c"),
            ("زرد", "yellow", "#eab308"), ("بنفش", "purple", "#a855f7"),
            ("صورتی", "pink", "#ec4899"), ("مشکی", "black", "#3f3f46"),
            ("قهوه‌ای", "brown", "#92400e"), ("سرمه‌ای", "navy", "#1e3a8a"),
        ]

        self.color_btns: Dict[str, QPushButton] = {}
        self._color_hex_map = {}
        row, col = 0, 0
        for name, key, hex_code in colors:
            btn = QPushButton(name)
            btn.setFixedSize(110, 55)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._color_hex_map[key] = hex_code
            btn.clicked.connect(lambda checked=False, k=key, b=btn: self._select_color(k, b))
            grid.addWidget(btn, row, col)
            self.color_btns[key] = btn

            col += 1
            if col > 4:  # تنظیم برای ۵ ستون و ۲ ردیف
                col = 0
                row += 1

        # انتخاب پیش‌فرض
        self._select_color("red", self.color_btns["red"])

        grid_widget = QWidget()
        grid_widget.setLayout(grid)

        layout.addLayout(self._center_widget(grid_widget))
        layout.addStretch(1)
        return widget

    def _select_theme(self, mode: str) -> None:
        self.selected_theme = mode
        # استفاده از تابع متمرکز در storage برای محاسبه تم واقعی (حذف کد تکراری)
        preview_mode = storage.resolve_theme(mode)
        self._apply_theme_style(preview_mode)

    # ==========================================
    # اسلاید ۲: انتخاب رنگ سیستم
    # ==========================================
    def _build_color_slide(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        title = QLabel("قدم دوم: رنگ سیستم")
        title.setObjectName("titleLabel")
        subtitle = QLabel("رنگ اصلی دکمه‌ها و المان‌های برنامه را انتخاب کنید.")
        subtitle.setObjectName("subtitleLabel")

        layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)

        grid = QGridLayout()
        grid.setSpacing(10)

        self.color_btns: Dict[str, QPushButton] = {}
        row, col = 0, 0
        for name, key, hex_code in self._ONBOARDING_COLORS:
            btn = QPushButton(name)
            btn.setFixedSize(110, 55)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._color_hex_map[key] = hex_code
            btn.clicked.connect(lambda checked=False, k=key, b=btn: self._select_color(k, b))
            grid.addWidget(btn, row, col)
            self.color_btns[key] = btn

            col += 1
            if col > 4:  # تنظیم برای ۵ ستون و ۲ ردیف
                col = 0
                row += 1

        grid_widget = QWidget()
        grid_widget.setLayout(grid)

        layout.addLayout(self._center_widget(grid_widget))
        layout.addStretch(1)
        return widget

    def _select_color(self, key: str, active_btn: Optional[QPushButton] = None) -> None:
        _ = active_btn
        self.selected_color = key
        self._apply_theme_style()

    # ==========================================
    # اسلاید ۳: کلیدهای API
    # ==========================================
    def _build_api_slide(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        title = QLabel("قدم سوم: اتصال به هوش مصنوعی")
        title.setObjectName("titleLabel")
        subtitle = QLabel("کلیدهای API خود را وارد کنید. (اگر کلید ندارید، دکمه «رد کردن» را بزنید)")
        subtitle.setObjectName("subtitleLabel")

        layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)

        form_layout = QVBoxLayout()
        form_layout.setSpacing(15)

        lbl_main = QLabel("کلید اصلی (OpenAI / Deepseek / ...):")
        self.api_main = QLineEdit()
        self.api_main.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_main.setPlaceholderText("sk-...")
        self.api_main.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

        lbl_groq = QLabel("کلید جایگزین (Groq API):")
        self.api_groq = QLineEdit()
        self.api_groq.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_groq.setPlaceholderText("gsk_...")
        self.api_groq.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

        form_layout.addWidget(lbl_main)
        form_layout.addWidget(self.api_main)
        form_layout.addWidget(lbl_groq)
        form_layout.addWidget(self.api_groq)

        form_container = QWidget()
        form_container.setLayout(form_layout)
        form_container.setFixedWidth(400)

        layout.addLayout(self._center_widget(form_container))
        layout.addStretch(1)
        return widget

    # ==========================================
    # اسلاید ۴: آموزش سریع
    # ==========================================
    def _build_tutorial_slide(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)

        title = QLabel("آموزش سریع و کاربردی 🚀")
        title.setObjectName("titleLabel")
        layout.addWidget(title, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addSpacing(20)

        grid = QGridLayout()
        grid.setSpacing(20)

        tutorials = [
            ("🧠 انتخاب مدل", "از منوی کشویی بالای صفحه می‌توانید مدل‌های مختلف (مثل Claude یا Groq) را انتخاب کنید."),
            ("💻 زبان برنامه‌نویسی", "زبان پروژه خود را از منوی بالا انتخاب کنید تا هوش مصنوعی پاسخ را متناسب با آن تنظیم کند."),
            ("📚 پنل گفتگوها (سایدبار)", "با کلیک روی نوار سمت راست یا فشردن Ctrl+Alt+H تاریخچه چت‌های خود را ببینید."),
            ("⚙️ تنظیمات پیشرفته", "آیکون چرخ‌دنده در پایین صفحه (یا Ctrl+Alt+S) برای تغییر فونت، تم و مسیر ذخیره فایل‌ها است."),
        ]

        row = 0
        for header, desc in tutorials:
            h_lbl = QLabel(header)
            d_lbl = QLabel(desc)
            d_lbl.setWordWrap(True)

            self._tutorial_header_labels.append(h_lbl)
            self._tutorial_desc_labels.append(d_lbl)

            grid.addWidget(
                h_lbl,
                row,
                0,
                alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
            )
            grid.addWidget(d_lbl, row, 1, alignment=Qt.AlignmentFlag.AlignTop)
            row += 1

        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addStretch(1)
        return widget

    # ==========================================
    # منطق ناوبری و ذخیره‌سازی
    # ==========================================
    def _update_nav_buttons(self, index: int) -> None:
        self.btn_prev.setVisible(index > 0)

        if index == self.stack.count() - 1:
            self.btn_next.setText("شروع کار با برنامه ✔️")
            self.btn_skip.hide()
        else:
            self.btn_next.setText("مرحله بعد")
            self.btn_skip.show()

    def _prev_slide(self) -> None:
        current = self.stack.currentIndex()
        if current > 0:
            self.stack.setCurrentIndex(current - 1)

    def _skip_slide(self) -> None:
        """بدون اعتبارسنجی مستقیماً به اسلاید بعد می‌رود"""
        current = self.stack.currentIndex()
        if current < self.stack.count() - 1:
            self.stack.setCurrentIndex(current + 1)
        else:
            self._save_all_and_finish()

    def _next_slide(self) -> None:
        current = self.stack.currentIndex()

        # استفاده از دیالوگ سفارشی به جای QMessageBox پیش‌فرض
        if current == 2:
            main_key = self.api_main.text().strip()
            if not main_key:
                accent_base, _ = self._get_selected_accent_pair()
                warning_box = CustomWarningBox(
                    "اخطار اعتبارسنجی",
                    "لطفاً کلید API خود را وارد کنید.\n\nاگر در حال حاضر کلیدی ندارید، می‌توانید به جای «مرحله بعد» دکمه‌ی «رد کردن» را بزنید تا تنظیمات را بعداً انجام دهید.",
                    self,
                    theme_mode=storage.resolve_theme(self.selected_theme),
                    accent_hex=accent_base,
                )
                warning_box.exec()
                return

        # ذخیره اطلاعات در مرحله آخر
        if current == self.stack.count() - 1:
            self._save_all_and_finish()
        else:
            self.stack.setCurrentIndex(current + 1)

    def _save_all_and_finish(self) -> None:
        """ذخیره تمام اطلاعات در دیتابیس و بستن دیالوگ"""
        # ذخیره تم و رنگ
        storage.set_theme_settings(self.selected_theme, self.selected_color)

        # ذخیره کلیدهای API (اگر وارد شده باشند)
        main_key = self.api_main.text().strip()
        groq_key = self.api_groq.text().strip()

        if main_key:
            storage.set_setting("user_main_api_key", main_key)
        if groq_key:
            storage.set_setting("user_groq_api_key", groq_key)

        # ثبت اینکه Onboarding انجام شده است
        storage.set_setting("is_first_run", "False")

        self.accept()