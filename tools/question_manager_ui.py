"""
ابزار گرافیکی کاملاً مستقل مدیریت بانک سوالات CCR (مسیر: tools/question_manager_ui.py)

اجرای مستقل:
    python tools/question_manager_ui.py

اصول معماری و ایزولاسیون:
- صفر وابستگی به رابط کاربری اصلی CCR (`ui/*`)، لایه هسته (`core/*`) و دیتابیس کاربر (`data/storage.py`).
- کارکرد مستقیم با پایگاه داده اختصاصی بانک سوالات (`resources/questions.db`) از طریق `data/question_db_store.py`.
- چیدمان استاندارد Master-Detail راست‌به‌چپ (RTL) همراه با کادر کد چپ‌چین Monospace،
  پشتیبانی از تم تاریک/روشن، ماتریس پوشش ۱۰×۵ تعاملی، ایمپورت/اکسپورت JSON، فشرده‌سازی VACUUM،
  میان‌برهای `Ctrl+N`، `Ctrl+S`، `Delete`، حفظ کامل فراداده `extra_json` و محافظت کامل در برابر تغییرات ذخیره‌نشده.
- پایبندی ۱۰۰٪ به استاندارد Qt 6 (Enumهای کامل و QSS بدون ویژگی‌های نامعتبر).
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

# افزودن خودکار ریشه پروژه به sys.path برای اجرای مستقل از هر دایرکتوری
_SCRIPT_PATH = Path(__file__).resolve()
_PROJECT_ROOT = _SCRIPT_PATH.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from data.question_db_store import (
    ALL_CATEGORIES,
    CATEGORY_DISPLAY_NAMES,
    CATEGORY_QUOTAS,
    LANGUAGE_CATEGORIES,
    LEVEL_LABELS_FA,
    OBJECTIVE_QUESTION_TYPES,
    QUESTION_TYPE_LABELS_FA,
    SKILL_CATEGORIES,
    SUB_DIFFICULTY_LABELS_FA,
    SUB_DIFFICULTY_WEIGHTS,
    VALID_LEVELS,
    VALID_QUESTION_TYPES,
    VALID_SUB_DIFFICULTIES,
    compact_questions_db,
    create_question,
    delete_question,
    export_db_to_json_dir,
    get_coverage_matrix,
    get_question_by_pk,
    init_questions_db,
    list_questions,
    resolve_questions_db_path,
    set_question_active,
    update_question,
)
from tools.import_questions_json import import_json_directory


# ===================================================================
# ۱. استایل‌شیت کاملاً مستقل Qt 6 و توابع ایمن‌سازی فونت (بدون Point size <= 0)
# ===================================================================

def _make_safe_font(
    family: str = "Segoe UI",
    point_size: int = 10,
    *,
    monospace: bool = False,
) -> QFont:
    """ساخت شیء QFont با تضمین مقدار مثبت برای pointSize جهت حذف قطعی هشدار Point size <= 0 (-1)."""
    safe_pt = point_size if isinstance(point_size, int) and point_size > 0 else 10
    font = QFont()
    font.setFamily(family or ("Consolas" if monospace else "Segoe UI"))
    if monospace:
        font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSize(safe_pt)
    return font


def _ensure_positive_point_size(target: Union[QWidget, QApplication], default_pt: int = 10) -> None:
    """در صورت منفی یا صفر بودن pointSize فونت فعلی، مقدار پیش‌فرض مثبت را روی آن تنظیم می‌کند."""
    safe_default = default_pt if isinstance(default_pt, int) and default_pt > 0 else 10
    font = target.font()
    if font.pointSize() <= 0:
        font.setPointSize(safe_default)
        target.setFont(font)


def build_manager_stylesheet(dark_mode: bool = True) -> str:
    """تولید QSS استاندارد و مدرن برای تم تاریک و روشن بدون ویژگی نامعتبر و با واحد pt جهت حفظ pointSize مثبت."""
    if dark_mode:
        bg = "#15171e"
        panel = "#1e212b"
        elevated = "#262a37"
        border = "#33384a"
        text = "#f3f4f6"
        muted = "#9ca3af"
        hover = "#2d3242"
        accent = "#3b82f6"
        accent_hover = "#60a5fa"
        accent_pressed = "#2563eb"
        danger = "#ef4444"
        danger_hover = "#dc2626"
        code_bg = "#11131a"
        selection_bg = "rgba(59, 130, 246, 0.28)"
    else:
        bg = "#f3f4f6"
        panel = "#ffffff"
        elevated = "#f9fafb"
        border = "#d1d5db"
        text = "#111827"
        muted = "#6b7280"
        hover = "#e5e7eb"
        accent = "#2563eb"
        accent_hover = "#3b82f6"
        accent_pressed = "#1d4ed8"
        danger = "#dc2626"
        danger_hover = "#b91c1c"
        code_bg = "#f8fafc"
        selection_bg = "rgba(37, 99, 235, 0.16)"

    return f"""
        QMainWindow, QDialog {{
            background-color: {bg};
            color: {text};
        }}
        QWidget {{
            color: {text};
            font-family: "Segoe UI", "Tahoma", sans-serif;
            font-size: 10pt;
        }}
        QToolBar {{
            background-color: {panel};
            border-bottom: 1px solid {border};
            spacing: 6px;
            padding: 6px 10px;
        }}
        QToolBar QToolButton {{
            background-color: {elevated};
            color: {text};
            border: 1px solid {border};
            border-radius: 7px;
            padding: 6px 11px;
            font-weight: bold;
        }}
        QToolBar QToolButton:hover {{
            background-color: {hover};
            border: 1px solid {accent};
        }}
        QFrame#filterBarFrame, QFrame#masterCard, QFrame#detailCard, QFrame#optionsGroupFrame {{
            background-color: {panel};
            border: 1px solid {border};
            border-radius: 10px;
        }}
        QLabel {{
            background: transparent;
            border: none;
        }}
        QLabel#dbPathLabel {{
            color: {muted};
            font-family: Consolas, "Courier New", monospace;
            font-size: 8.5pt;
            padding: 2px 8px;
            background-color: {elevated};
            border: 1px solid {border};
            border-radius: 6px;
        }}
        QLabel#sectionHeader {{
            color: {accent};
            font-size: 10.5pt;
            font-weight: bold;
        }}
        QLabel#mutedHint {{
            color: {muted};
            font-size: 9pt;
        }}
        QLabel#quotaOkBanner {{
            color: #10b981;
            background-color: rgba(16, 185, 129, 0.12);
            border: 1px solid rgba(16, 185, 129, 0.35);
            border-radius: 7px;
            padding: 4px 10px;
            font-size: 9pt;
            font-weight: bold;
        }}
        QLabel#quotaWarnBanner {{
            color: #f59e0b;
            background-color: rgba(245, 158, 11, 0.14);
            border: 1px solid rgba(245, 158, 11, 0.40);
            border-radius: 7px;
            padding: 4px 10px;
            font-size: 9pt;
            font-weight: bold;
        }}
        QLineEdit, QPlainTextEdit, QComboBox, QDoubleSpinBox {{
            background-color: {elevated};
            color: {text};
            border: 1px solid {border};
            border-radius: 7px;
            padding: 6px 8px;
            selection-background-color: {accent};
            selection-color: #ffffff;
        }}
        QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{
            border: 1.5px solid {accent};
        }}
        QPlainTextEdit#codeSnippetEdit {{
            background-color: {code_bg};
            font-family: Consolas, "Courier New", monospace;
            font-size: 9.5pt;
        }}
        QComboBox QAbstractItemView {{
            background-color: {panel};
            color: {text};
            border: 1px solid {border};
            selection-background-color: {accent};
            selection-color: #ffffff;
        }}
        QPushButton {{
            background-color: {elevated};
            color: {text};
            border: 1px solid {border};
            border-radius: 7px;
            padding: 6px 12px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {hover};
            border: 1px solid {accent};
        }}
        QPushButton:disabled {{
            color: {muted};
            border: 1px solid {border};
        }}
        QPushButton#primaryBtn {{
            background-color: {accent};
            color: #ffffff;
            border: none;
        }}
        QPushButton#primaryBtn:hover {{
            background-color: {accent_hover};
        }}
        QPushButton#primaryBtn:pressed {{
            background-color: {accent_pressed};
        }}
        QPushButton#dangerBtn {{
            background-color: rgba(239, 68, 68, 0.14);
            color: {danger};
            border: 1px solid rgba(239, 68, 68, 0.40);
        }}
        QPushButton#dangerBtn:hover {{
            background-color: {danger_hover};
            color: #ffffff;
            border: 1px solid {danger_hover};
        }}
        QTableWidget {{
            background-color: {elevated};
            alternate-background-color: {panel};
            color: {text};
            border: 1px solid {border};
            border-radius: 8px;
            gridline-color: {border};
            selection-background-color: {selection_bg};
            selection-color: {text};
            outline: none;
        }}
        QHeaderView::section {{
            background-color: {panel};
            color: {muted};
            border: none;
            border-bottom: 1px solid {border};
            border-left: 1px solid {border};
            padding: 7px 8px;
            font-weight: bold;
            font-size: 9pt;
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QStatusBar {{
            background-color: {panel};
            color: {muted};
            border-top: 1px solid {border};
        }}
        QSplitter::handle {{
            background-color: {border};
            width: 3px;
        }}
    """


# ===================================================================
# ۲. دیالوگ ماتریس پوشش ۱۰×۵ (CoverageMatrixDialog)
# ===================================================================

class CoverageMatrixDialog(QDialog):
    """نمایش ماتریس تعاملی پوشش سوالات فعال (۱۰ دسته × ۵ سطح)؛ کلیک روی هر سلول فیلتر اصلی را اعمال می‌کند."""

    cell_filter_selected = Signal(str, str)  # (category, target_level)

    def __init__(
        self,
        matrix: Dict[str, Dict[str, int]],
        dark_mode: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("ماتریس پوشش بانک سوالات (۱۰ دسته × ۵ سطح)")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(780, 460)
        _ensure_positive_point_size(self, 10)
        self.setStyleSheet(build_manager_stylesheet(dark_mode))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        hint = QLabel(
            "سبز = تکمیل نصاب آزمون (۱۰ سوال برای زبان‌ها / ۵ سوال برای مهارت‌ها)  •  "
            "نارنجی = کمتر از نصاب  •  قرمز = بدون سوال فعال  •  "
            "برای فیلتر سریع، روی هر سلول کلیک کنید."
        )
        hint.setObjectName("mutedHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.table = QTableWidget(len(ALL_CATEGORIES), len(VALID_LEVELS) + 1, self)
        self.table.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

        headers = ["نصاب"] + [LEVEL_LABELS_FA[lvl] for lvl in VALID_LEVELS]
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setVerticalHeaderLabels([CATEGORY_DISPLAY_NAMES[c] for c in ALL_CATEGORIES])

        h_header = self.table.horizontalHeader()
        if h_header is not None:
            h_header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        for r_idx, cat in enumerate(ALL_CATEGORIES):
            quota = CATEGORY_QUOTAS[cat]
            q_item = QTableWidgetItem(f"{quota} سوال")
            q_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(r_idx, 0, q_item)

            for c_idx, lvl in enumerate(VALID_LEVELS, start=1):
                cnt = int(matrix.get(cat, {}).get(lvl, 0))
                cell_item = QTableWidgetItem(f"{cnt} / {quota}")
                cell_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                cell_item.setData(Qt.ItemDataRole.UserRole, (cat, lvl))

                if cnt >= quota:
                    cell_item.setBackground(QColor(16, 185, 129, 75))
                elif cnt > 0:
                    cell_item.setBackground(QColor(245, 158, 11, 80))
                else:
                    cell_item.setBackground(QColor(239, 68, 68, 85))

                self.table.setItem(r_idx, c_idx, cell_item)

        self.table.cellClicked.connect(self._on_cell_clicked)
        layout.addWidget(self.table, stretch=1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        btn_close = QPushButton("بستن")
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        layout.addLayout(footer)

    def _on_cell_clicked(self, row: int, col: int) -> None:
        if col <= 0:
            return
        item = self.table.item(row, col)
        if item is None:
            return
        meta = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(meta, tuple) and len(meta) == 2:
            self.cell_filter_selected.emit(str(meta[0]), str(meta[1]))
            self.accept()


# ===================================================================
# ۳. پنجره اصلی ابزار مدیریت بانک سوالات (QuestionManagerWindow)
# ===================================================================

class QuestionManagerWindow(QMainWindow):
    """
    پنجره اصلی مستقل مدیریت بانک سوالات SQLite با چیدمان Master-Detail:
    - نوار ابزار عملیات فایل/ایمپورت/اکسپورت/پوشش/فشرده‌سازی/تم
    - نوار فیلتر زنده با Debounce و نمایشگر وضعیت نصاب آزمون
    - ستون راست: جدول سوالات و دکمه‌های جدید/کپی/فعال‌سازی/حذف
    - ستون چپ: فرم ویرایشگر کامل با بخش پویا برای سوالات چندگزینه‌ای و تشریحی
    """

    def __init__(
        self,
        db_path: Optional[Union[str, Path]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._db_path: Path = resolve_questions_db_path(db_path)
        self._dark_mode: bool = True
        self._current_pk: Optional[int] = None
        self._current_extra_fields: Dict[str, Any] = {}
        self._is_new_mode: bool = False
        self._is_dirty: bool = False
        self._loading_form: bool = False
        self._option_rows: List[Tuple[QWidget, QRadioButton, QLineEdit, QPushButton]] = []
        self._option_radio_group = QButtonGroup(self)
        self._option_radio_group.setExclusive(True)

        self.setWindowTitle("مدیریت مستقل بانک سوالات آزمون CCR (SQLite)")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(1280, 780)
        self.setMinimumSize(940, 620)

        app_inst = QApplication.instance()
        if isinstance(app_inst, QApplication):
            _ensure_positive_point_size(app_inst, 10)
        _ensure_positive_point_size(self, 10)

        init_questions_db(self._db_path)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self.reload_table)

        self._build_toolbar()
        self._build_central_ui()
        self._build_status_bar()
        self._register_shortcuts()

        self.apply_theme()
        self._sync_db_path_display()
        self.reload_table()

        if self.table.rowCount() > 0:
            self.table.selectRow(0)
        else:
            self.start_new_question(confirm_dirty=False)

    # ---------------------------------------------------------------
    # الف) ساخت نوار ابزار، نوار فیلتر، جدول Master و فرم Detail
    # ---------------------------------------------------------------

    def _build_toolbar(self) -> None:
        tb = QToolBar("ابزارها", self)
        tb.setMovable(False)
        tb.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        self.db_path_label = QLabel("")
        self.db_path_label.setObjectName("dbPathLabel")
        self.db_path_label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        tb.addWidget(self.db_path_label)

        act_open_db = QAction("📂 باز کردن DB دیگر", self)
        act_open_db.triggered.connect(self._on_open_other_db)
        tb.addAction(act_open_db)

        tb.addSeparator()

        act_import = QAction("📥 ایمپورت از پوشه JSON", self)
        act_import.triggered.connect(self._on_import_json_dir)
        tb.addAction(act_import)

        act_export = QAction("📤 خروجی پشتیبان JSON", self)
        act_export.triggered.connect(self._on_export_json_dir)
        tb.addAction(act_export)

        tb.addSeparator()

        act_matrix = QAction("📊 ماتریس پوشش", self)
        act_matrix.triggered.connect(self._on_show_coverage_matrix)
        tb.addAction(act_matrix)

        act_vacuum = QAction("🗜️ فشرده‌سازی (VACUUM)", self)
        act_vacuum.triggered.connect(self._on_vacuum_db)
        tb.addAction(act_vacuum)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        self.act_theme = QAction("🌓 تغییر تم", self)
        self.act_theme.triggered.connect(self.toggle_theme)
        tb.addAction(self.act_theme)

    def _build_central_ui(self) -> None:
        central = QWidget(self)
        central.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setCentralWidget(central)

        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(12, 10, 12, 10)
        root_layout.setSpacing(10)

        # ۱. نوار فیلتر و جستجوی زنده
        filter_frame = QFrame(central)
        filter_frame.setObjectName("filterBarFrame")
        filter_outer = QVBoxLayout(filter_frame)
        filter_outer.setContentsMargins(12, 10, 12, 10)
        filter_outer.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(8)

        self.filter_group_combo = QComboBox()
        self.filter_group_combo.addItem("همه گروه‌ها", None)
        self.filter_group_combo.addItem("زبان‌های برنامه‌نویسی", "language")
        self.filter_group_combo.addItem("مهارت‌های توسعه", "skill")
        self.filter_group_combo.currentIndexChanged.connect(self._on_group_filter_changed)

        self.filter_category_combo = QComboBox()
        self._populate_filter_categories(None)
        self.filter_category_combo.currentIndexChanged.connect(self.reload_table)

        self.filter_level_combo = QComboBox()
        self.filter_level_combo.addItem("همه سطوح", None)
        for lvl in VALID_LEVELS:
            self.filter_level_combo.addItem(f"{LEVEL_LABELS_FA[lvl]} ({lvl})", lvl)
        self.filter_level_combo.currentIndexChanged.connect(self.reload_table)

        self.filter_type_combo = QComboBox()
        self.filter_type_combo.addItem("همه انواع", None)
        for q_type in VALID_QUESTION_TYPES:
            self.filter_type_combo.addItem(QUESTION_TYPE_LABELS_FA.get(q_type, q_type), q_type)
        self.filter_type_combo.currentIndexChanged.connect(self.reload_table)

        self.filter_status_combo = QComboBox()
        self.filter_status_combo.addItem("همه وضعیت‌ها", None)
        self.filter_status_combo.addItem("فعال", True)
        self.filter_status_combo.addItem("غیرفعال", False)
        self.filter_status_combo.currentIndexChanged.connect(self.reload_table)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 جستجو در متن سوال، کد، موضوع خرد یا شناسه...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(lambda _: self._search_timer.start())

        btn_reset_filters = QPushButton("پاک کردن فیلترها")
        btn_reset_filters.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset_filters.clicked.connect(self.reset_filters)

        row1.addWidget(QLabel("گروه:"))
        row1.addWidget(self.filter_group_combo)
        row1.addWidget(QLabel("دسته:"))
        row1.addWidget(self.filter_category_combo)
        row1.addWidget(QLabel("سطح:"))
        row1.addWidget(self.filter_level_combo)
        row1.addWidget(QLabel("نوع:"))
        row1.addWidget(self.filter_type_combo)
        row1.addWidget(QLabel("وضعیت:"))
        row1.addWidget(self.filter_status_combo)
        row1.addWidget(self.search_input, stretch=1)
        row1.addWidget(btn_reset_filters)
        filter_outer.addLayout(row1)

        # نوار آمار زنده و هشدار نصاب
        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.count_banner = QLabel("تعداد سوالات نمایش‌داده‌شده: ۰")
        self.count_banner.setObjectName("mutedHint")

        self.quota_banner = QLabel("")
        self.quota_banner.setObjectName("quotaOkBanner")
        self.quota_banner.hide()

        row2.addWidget(self.count_banner)
        row2.addStretch(1)
        row2.addWidget(self.quota_banner)
        filter_outer.addLayout(row2)

        root_layout.addWidget(filter_frame)

        # ۲. تقسیم‌کننده افقی Master (راست) و Detail (چپ)
        splitter = QSplitter(Qt.Orientation.Horizontal, central)
        splitter.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        master_card = self._build_master_pane()
        detail_card = self._build_detail_pane()

        splitter.addWidget(master_card)
        splitter.addWidget(detail_card)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        splitter.setSizes([580, 660])

        root_layout.addWidget(splitter, stretch=1)

    def _build_master_pane(self) -> QFrame:
        card = QFrame()
        card.setObjectName("masterCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # نوار دکمه‌های مدیریت ردیف‌ها
        actions_row = QHBoxLayout()
        actions_row.setSpacing(6)

        self.btn_new = QPushButton("➕ سوال جدید")
        self.btn_new.setObjectName("primaryBtn")
        self.btn_new.setToolTip("ایجاد سوال جدید (Ctrl+N)")
        self.btn_new.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new.clicked.connect(lambda: self.start_new_question(confirm_dirty=True))

        self.btn_duplicate = QPushButton("📄 کپی سوال")
        self.btn_duplicate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_duplicate.clicked.connect(self.duplicate_selected_question)

        self.btn_toggle_active = QPushButton("👁️ فعال/غیرفعال")
        self.btn_toggle_active.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_active.clicked.connect(self.toggle_selected_active)

        self.btn_delete = QPushButton("🗑️ حذف")
        self.btn_delete.setObjectName("dangerBtn")
        self.btn_delete.setToolTip("حذف سوال انتخاب‌شده (Delete)")
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.clicked.connect(self.delete_selected_question)

        actions_row.addWidget(self.btn_new)
        actions_row.addWidget(self.btn_duplicate)
        actions_row.addWidget(self.btn_toggle_active)
        actions_row.addWidget(self.btn_delete)
        actions_row.addStretch(1)
        layout.addLayout(actions_row)

        # جدول سوالات
        self.table = QTableWidget(0, 7, card)
        self.table.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setHorizontalHeaderLabels(
            ["وضعیت", "دسته", "سطح", "دشواری", "نوع", "موضوع خرد", "خلاصه متن سوال"]
        )
        v_header = self.table.verticalHeader()
        if v_header is not None:
            v_header.setVisible(False)
            v_header.setDefaultSectionSize(32)

        h_header = self.table.horizontalHeader()
        if h_header is not None:
            h_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            h_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            h_header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
            h_header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
            h_header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
            h_header.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
            h_header.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
            self.table.setColumnWidth(5, 130)

        self.table.itemSelectionChanged.connect(self._on_table_selection_changed)
        layout.addWidget(self.table, stretch=1)

        return card

    def _build_detail_pane(self) -> QFrame:
        card = QFrame()
        card.setObjectName("detailCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        top_row = QHBoxLayout()
        self.editor_title_lbl = QLabel("ویرایشگر سوال")
        self.editor_title_lbl.setObjectName("sectionHeader")
        self.dirty_badge = QLabel("● ذخیره نشده")
        self.dirty_badge.setObjectName("quotaWarnBanner")
        self.dirty_badge.hide()

        top_row.addWidget(self.editor_title_lbl)
        top_row.addStretch(1)
        top_row.addWidget(self.dirty_badge)
        outer.addLayout(top_row)

        scroll = QScrollArea(card)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        form_host = QWidget()
        form_host.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        form_layout = QVBoxLayout(form_host)
        form_layout.setContentsMargins(6, 4, 6, 8)
        form_layout.setSpacing(10)

        # فیلدهای متادیتا در دو ردیف تمیز
        meta_grid = QFormLayout()
        meta_grid.setSpacing(8)
        meta_grid.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        cat_lvl_row = QHBoxLayout()
        cat_lvl_row.setSpacing(8)
        self.ed_category = QComboBox()
        for cat in ALL_CATEGORIES:
            self.ed_category.addItem(f"{CATEGORY_DISPLAY_NAMES[cat]} ({cat})", cat)
        self.ed_category.currentIndexChanged.connect(self._mark_dirty)

        self.ed_level = QComboBox()
        for lvl in VALID_LEVELS:
            self.ed_level.addItem(f"{LEVEL_LABELS_FA[lvl]} ({lvl})", lvl)
        self.ed_level.currentIndexChanged.connect(self._mark_dirty)

        cat_lvl_row.addWidget(self.ed_category, stretch=1)
        cat_lvl_row.addWidget(QLabel("سطح:"))
        cat_lvl_row.addWidget(self.ed_level, stretch=1)
        meta_grid.addRow("دسته‌بندی:", cat_lvl_row)

        diff_weight_row = QHBoxLayout()
        diff_weight_row.setSpacing(8)
        self.ed_sub_diff = QComboBox()
        for sd in VALID_SUB_DIFFICULTIES:
            self.ed_sub_diff.addItem(
                f"{SUB_DIFFICULTY_LABELS_FA[sd]} ({SUB_DIFFICULTY_WEIGHTS[sd]:g})", sd
            )
        self.ed_sub_diff.currentIndexChanged.connect(self._on_sub_diff_changed)

        self.ed_weight = QDoubleSpinBox()
        self.ed_weight.setRange(0.5, 10.0)
        self.ed_weight.setSingleStep(0.5)
        self.ed_weight.setDecimals(1)
        self.ed_weight.setValue(1.5)
        self.ed_weight.valueChanged.connect(self._mark_dirty)

        self.ed_type = QComboBox()
        for qt in VALID_QUESTION_TYPES:
            self.ed_type.addItem(QUESTION_TYPE_LABELS_FA.get(qt, qt), qt)
        self.ed_type.currentIndexChanged.connect(self._on_question_type_changed)

        diff_weight_row.addWidget(self.ed_sub_diff, stretch=1)
        diff_weight_row.addWidget(QLabel("ضریب:"))
        diff_weight_row.addWidget(self.ed_weight)
        diff_weight_row.addWidget(QLabel("نوع:"))
        diff_weight_row.addWidget(self.ed_type, stretch=1)
        meta_grid.addRow("دشواری:", diff_weight_row)

        uid_topic_row = QHBoxLayout()
        uid_topic_row.setSpacing(8)
        self.ed_topic = QLineEdit()
        self.ed_topic.setPlaceholderText("مثلاً: مدیریت حافظه، حلقه for، Merge Conflict")
        self.ed_topic.textChanged.connect(self._mark_dirty)

        self.ed_uid = QLineEdit()
        self.ed_uid.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.ed_uid.setPlaceholderText("تولید خودکار در صورت خالی بودن")
        self.ed_uid.textChanged.connect(self._mark_dirty)

        self.ed_active = QCheckBox("فعال در آزمون")
        self.ed_active.setChecked(True)
        self.ed_active.toggled.connect(self._mark_dirty)

        uid_topic_row.addWidget(self.ed_topic, stretch=2)
        uid_topic_row.addWidget(QLabel("شناسه:"))
        uid_topic_row.addWidget(self.ed_uid, stretch=1)
        uid_topic_row.addWidget(self.ed_active)
        meta_grid.addRow("موضوع خرد:", uid_topic_row)

        form_layout.addLayout(meta_grid)

        # متن سوال
        form_layout.addWidget(QLabel("متن سوال *:"))
        self.ed_question_text = QPlainTextEdit()
        self.ed_question_text.setPlaceholderText("صورت کامل سوال را اینجا وارد کنید...")
        self.ed_question_text.setMinimumHeight(88)
        self.ed_question_text.setMaximumHeight(160)
        self.ed_question_text.textChanged.connect(self._mark_dirty)
        form_layout.addWidget(self.ed_question_text)

        # قطعه کد (چپ‌چین + Monospace)
        form_layout.addWidget(QLabel("قطعه کد مرتبط (اختیاری — چپ‌چین):"))
        self.ed_code_snippet = QPlainTextEdit()
        self.ed_code_snippet.setObjectName("codeSnippetEdit")
        self.ed_code_snippet.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.ed_code_snippet.setPlaceholderText("# optional code snippet...")
        self.ed_code_snippet.setMinimumHeight(85)
        self.ed_code_snippet.setMaximumHeight(170)
        self.ed_code_snippet.setFont(_make_safe_font("Consolas", 10, monospace=True))
        self.ed_code_snippet.textChanged.connect(self._mark_dirty)
        form_layout.addWidget(self.ed_code_snippet)

        # بخش پویا بر اساس نوع سوال (چندگزینه‌ای در برابر تشریحی)
        self.answer_stack = QStackedWidget()

        # صفحه ۰: گزینه‌های سوال عینی
        obj_page = QFrame()
        obj_page.setObjectName("optionsGroupFrame")
        obj_layout = QVBoxLayout(obj_page)
        obj_layout.setContentsMargins(10, 10, 10, 10)
        obj_layout.setSpacing(8)

        opt_head = QHBoxLayout()
        opt_head.addWidget(QLabel("گزینه‌ها (گزینه صحیح را با دایره انتخاب کنید):"))
        opt_head.addStretch(1)
        btn_add_opt = QPushButton("+ افزودن گزینه")
        btn_add_opt.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add_opt.clicked.connect(lambda: self._add_option_row("", checked=False, mark_dirty=True))
        opt_head.addWidget(btn_add_opt)
        obj_layout.addLayout(opt_head)

        self.options_rows_layout = QVBoxLayout()
        self.options_rows_layout.setSpacing(6)
        obj_layout.addLayout(self.options_rows_layout)

        # معیار کوتاه برای تحلیلگر AI در سوالات عینی (اختیاری)
        obj_layout.addWidget(QLabel("یادداشت / معیار ارزیاب AI (اختیاری):"))
        self.ed_obj_rubric = QLineEdit()
        self.ed_obj_rubric.setPlaceholderText("هدف آموزشی این سوال برای گزارش کارنامه...")
        self.ed_obj_rubric.textChanged.connect(self._mark_dirty)
        obj_layout.addWidget(self.ed_obj_rubric)

        # صفحه ۱: سوال تشریحی کوتاه
        subj_page = QFrame()
        subj_page.setObjectName("optionsGroupFrame")
        subj_layout = QVBoxLayout(subj_page)
        subj_layout.setContentsMargins(10, 10, 10, 10)
        subj_layout.setSpacing(8)

        subj_layout.addWidget(QLabel("معیار تصحیح هوش مصنوعی (ai_rubric) *:"))
        self.ed_subj_rubric = QPlainTextEdit()
        self.ed_subj_rubric.setPlaceholderText("نکات کلیدی که مدل ارزیاب باید در پاسخ تشریحی کاربر بررسی کند...")
        self.ed_subj_rubric.setMinimumHeight(76)
        self.ed_subj_rubric.setMaximumHeight(130)
        self.ed_subj_rubric.textChanged.connect(self._mark_dirty)
        subj_layout.addWidget(self.ed_subj_rubric)

        subj_layout.addWidget(QLabel("پاسخ نمونه / کلیدی (correct_answer):"))
        self.ed_subj_answer = QPlainTextEdit()
        self.ed_subj_answer.setPlaceholderText("پاسخ مرجع و استاندارد این سوال تشریحی...")
        self.ed_subj_answer.setMinimumHeight(76)
        self.ed_subj_answer.setMaximumHeight(130)
        self.ed_subj_answer.textChanged.connect(self._mark_dirty)
        subj_layout.addWidget(self.ed_subj_answer)

        self.answer_stack.addWidget(obj_page)   # Index 0
        self.answer_stack.addWidget(subj_page)  # Index 1
        form_layout.addWidget(self.answer_stack)

        # توضیحات آموزشی
        form_layout.addWidget(QLabel("توضیحات آموزشی تکمیلی (explanation — اختیاری):"))
        self.ed_explanation = QPlainTextEdit()
        self.ed_explanation.setPlaceholderText("توضیح اختیاری درباره چرایی پاسخ صحیح...")
        self.ed_explanation.setMinimumHeight(60)
        self.ed_explanation.setMaximumHeight(110)
        self.ed_explanation.textChanged.connect(self._mark_dirty)
        form_layout.addWidget(self.ed_explanation)

        form_layout.addStretch(1)
        scroll.setWidget(form_host)
        outer.addWidget(scroll, stretch=1)

        # دکمه‌های پایین فرم ویرایشگر
        footer = QHBoxLayout()
        footer.setSpacing(8)

        self.btn_save = QPushButton("💾 ذخیره تغییرات")
        self.btn_save.setObjectName("primaryBtn")
        self.btn_save.setToolTip("ذخیره سوال در پایگاه داده (Ctrl+S)")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self.save_current_question)

        self.btn_revert = QPushButton("↩️ بازگردانی")
        self.btn_revert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_revert.clicked.connect(self.revert_current_form)

        footer.addWidget(self.btn_save)
        footer.addWidget(self.btn_revert)
        footer.addStretch(1)
        outer.addLayout(footer)

        return card

    def _build_status_bar(self) -> None:
        sb = QStatusBar(self)
        self.setStatusBar(sb)
        sb.showMessage("آماده مدیریت بانک سوالات SQLite")

    def _register_shortcuts(self) -> None:
        sc_save = QShortcut(QKeySequence("Ctrl+S"), self)
        sc_save.setContext(Qt.ShortcutContext.WindowShortcut)
        sc_save.activated.connect(self.save_current_question)

        sc_new = QShortcut(QKeySequence("Ctrl+N"), self)
        sc_new.setContext(Qt.ShortcutContext.WindowShortcut)
        sc_new.activated.connect(lambda: self.start_new_question(confirm_dirty=True))

        sc_del = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table)
        sc_del.setContext(Qt.ShortcutContext.WidgetShortcut)
        sc_del.activated.connect(self.delete_selected_question)

    # ---------------------------------------------------------------
    # ب) مدیریت فیلترها، جدول Master و بنر نصاب
    # ---------------------------------------------------------------

    def _populate_filter_categories(self, group: Optional[str]) -> None:
        prev_cat = self.filter_category_combo.currentData()
        self.filter_category_combo.blockSignals(True)
        self.filter_category_combo.clear()
        self.filter_category_combo.addItem("همه دسته‌ها", None)

        cats = (
            LANGUAGE_CATEGORIES
            if group == "language"
            else (SKILL_CATEGORIES if group == "skill" else ALL_CATEGORIES)
        )
        for cat in cats:
            self.filter_category_combo.addItem(f"{CATEGORY_DISPLAY_NAMES[cat]} ({cat})", cat)

        if prev_cat is not None:
            idx = self.filter_category_combo.findData(prev_cat)
            if idx >= 0:
                self.filter_category_combo.setCurrentIndex(idx)
        self.filter_category_combo.blockSignals(False)

    def _on_group_filter_changed(self) -> None:
        grp = self.filter_group_combo.currentData()
        self._populate_filter_categories(grp)
        self.reload_table()

    def reset_filters(self) -> None:
        self.filter_group_combo.blockSignals(True)
        self.filter_category_combo.blockSignals(True)
        self.filter_level_combo.blockSignals(True)
        self.filter_type_combo.blockSignals(True)
        self.filter_status_combo.blockSignals(True)
        self.search_input.blockSignals(True)

        self.filter_group_combo.setCurrentIndex(0)
        self._populate_filter_categories(None)
        self.filter_category_combo.setCurrentIndex(0)
        self.filter_level_combo.setCurrentIndex(0)
        self.filter_type_combo.setCurrentIndex(0)
        self.filter_status_combo.setCurrentIndex(0)
        self.search_input.clear()

        self.filter_group_combo.blockSignals(False)
        self.filter_category_combo.blockSignals(False)
        self.filter_level_combo.blockSignals(False)
        self.filter_type_combo.blockSignals(False)
        self.filter_status_combo.blockSignals(False)
        self.search_input.blockSignals(False)
        self.reload_table()

    def reload_table(self, select_pk: Optional[int] = None) -> None:
        """بازخوانی لیست سوالات فیلترشده از SQLite و به‌روزرسانی جدول و بنر نصاب."""
        target_pk = select_pk if select_pk is not None else self._current_pk

        rows = list_questions(
            category_group=self.filter_group_combo.currentData(),
            category=self.filter_category_combo.currentData(),
            target_level=self.filter_level_combo.currentData(),
            question_type=self.filter_type_combo.currentData(),
            is_active=self.filter_status_combo.currentData(),
            search_query=self.search_input.text().strip(),
            db_path=self._db_path,
        )

        self.table.blockSignals(True)
        self.table.setRowCount(0)
        target_row_index = -1

        for r_idx, q in enumerate(rows):
            self.table.insertRow(r_idx)
            pk = int(q["pk"])
            if target_pk is not None and pk == target_pk:
                target_row_index = r_idx

            status_txt = "فعال" if q["is_active"] else "غیرفعال"
            cat_txt = CATEGORY_DISPLAY_NAMES.get(q["category"], q["category"])
            lvl_txt = LEVEL_LABELS_FA.get(q["target_level"], q["target_level"])
            diff_txt = f"{SUB_DIFFICULTY_LABELS_FA.get(q['sub_difficulty'], q['sub_difficulty'])} ({q['weight']:g})"
            type_txt = QUESTION_TYPE_LABELS_FA.get(q["question_type"], q["question_type"])
            topic_txt = q["topic"]
            summary_txt = " ".join(q["question_text"].splitlines()).strip()
            if len(summary_txt) > 95:
                summary_txt = summary_txt[:94].rstrip() + "…"

            values = [status_txt, cat_txt, lvl_txt, diff_txt, type_txt, topic_txt, summary_txt]
            for c_idx, val in enumerate(values):
                item = QTableWidgetItem(val)
                if c_idx == 0:
                    item.setData(Qt.ItemDataRole.UserRole, pk)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setForeground(QColor("#10b981" if q["is_active"] else "#ef4444"))
                elif c_idx in (1, 2, 3, 4):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(r_idx, c_idx, item)

        self.table.blockSignals(False)

        self.count_banner.setText(f"تعداد سوالات نمایش‌داده‌شده: {len(rows)}")
        self._update_quota_banner()

        if target_row_index >= 0:
            self.table.selectRow(target_row_index)
        else:
            self.table.blockSignals(True)
            self.table.clearSelection()
            self.table.setCurrentCell(-1, -1)
            self.table.blockSignals(False)
        self._sync_row_buttons_enabled()

    def _update_quota_banner(self) -> None:
        sel_cat = self.filter_category_combo.currentData()
        sel_lvl = self.filter_level_combo.currentData()
        if sel_cat and sel_lvl:
            matrix = get_coverage_matrix(self._db_path)
            active_cnt = int(matrix.get(sel_cat, {}).get(sel_lvl, 0))
            quota = CATEGORY_QUOTAS.get(sel_cat, 10)
            cat_disp = CATEGORY_DISPLAY_NAMES.get(sel_cat, sel_cat)
            lvl_disp = LEVEL_LABELS_FA.get(sel_lvl, sel_lvl)
            if active_cnt < quota:
                self.quota_banner.setObjectName("quotaWarnBanner")
                self.quota_banner.setText(
                    f"⚠️ کمبود سوال فعال در {cat_disp} / {lvl_disp}: {active_cnt} از {quota} سوال"
                )
            else:
                self.quota_banner.setObjectName("quotaOkBanner")
                self.quota_banner.setText(
                    f"✅ نصاب {cat_disp} / {lvl_disp} تکمیل است: {active_cnt} از {quota} سوال فعال"
                )
            style = self.quota_banner.style()
            if style is not None:
                style.unpolish(self.quota_banner)
                style.polish(self.quota_banner)
            self.quota_banner.show()
        else:
            self.quota_banner.hide()

    def _selected_row_pk(self) -> Optional[int]:
        """استخراج شناسه `pk` ردیف انتخاب‌شده واقعی در جدول (سازگار با انتخاب ماوسی و `selectRow`)."""
        row = -1
        sel_model = self.table.selectionModel()
        if sel_model is not None:
            selected_rows = sel_model.selectedRows()
            if selected_rows:
                row = selected_rows[0].row()
        if row < 0:
            selected_items = self.table.selectedItems()
            if selected_items:
                row = selected_items[0].row()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        pk_val = item.data(Qt.ItemDataRole.UserRole)
        return int(pk_val) if pk_val is not None else None

    def _find_row_by_pk(self, pk: Optional[int]) -> int:
        """یافتن شماره ردیف متناظر با `pk` در جدول فعلی (یا -1 در صورت نبود)."""
        if pk is None:
            return -1
        target = int(pk)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it is not None and it.data(Qt.ItemDataRole.UserRole) == target:
                return r
        return -1

    def _sync_row_buttons_enabled(self) -> None:
        has_sel = self._selected_row_pk() is not None
        self.btn_duplicate.setEnabled(has_sel)
        self.btn_toggle_active.setEnabled(has_sel)
        self.btn_delete.setEnabled(has_sel)

    # ---------------------------------------------------------------
    # ج) مدیریت ویرایشگر Detail، گزینه‌های پویا و وضعیت _is_dirty
    # ---------------------------------------------------------------

    def _set_dirty(self, dirty: bool) -> None:
        self._is_dirty = bool(dirty)
        self.dirty_badge.setVisible(self._is_dirty)

    def _mark_dirty(self, *_args) -> None:
        if not self._loading_form:
            self._set_dirty(True)

    def _clear_option_rows(self) -> None:
        for row_widget, radio, _edit, _btn in self._option_rows:
            self._option_radio_group.removeButton(radio)
            self.options_rows_layout.removeWidget(row_widget)
            row_widget.deleteLater()
        self._option_rows.clear()

    def _add_option_row(
        self,
        text: str = "",
        *,
        checked: bool = False,
        mark_dirty: bool = False,
    ) -> None:
        row_w = QWidget()
        row_l = QHBoxLayout(row_w)
        row_l.setContentsMargins(0, 0, 0, 0)
        row_l.setSpacing(6)

        radio = QRadioButton()
        radio.setToolTip("انتخاب به‌عنوان پاسخ صحیح")
        radio.toggled.connect(self._mark_dirty)
        self._option_radio_group.addButton(radio)

        edit = QLineEdit()
        edit.setText(str(text or ""))
        edit.setPlaceholderText(f"متن گزینه {len(self._option_rows) + 1}...")
        edit.textChanged.connect(self._mark_dirty)

        btn_rem = QPushButton("✖")
        btn_rem.setFixedSize(28, 28)
        btn_rem.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rem.setToolTip("حذف این گزینه")
        btn_rem.clicked.connect(lambda _c=False, w=row_w: self._remove_option_row(w))

        row_l.addWidget(radio)
        row_l.addWidget(edit, stretch=1)
        row_l.addWidget(btn_rem)

        self.options_rows_layout.addWidget(row_w)
        self._option_rows.append((row_w, radio, edit, btn_rem))

        if checked:
            radio.setChecked(True)
        if mark_dirty:
            self._mark_dirty()

    def _remove_option_row(self, target_widget: QWidget) -> None:
        if len(self._option_rows) <= 2:
            self.statusBar().showMessage("حداقل ۲ گزینه برای سوالات چندگزینه‌ای لازم است.", 3000)
            return
        for idx, (rw, radio, edit, btn) in enumerate(self._option_rows):
            if rw is target_widget:
                was_checked = radio.isChecked()
                self._option_radio_group.removeButton(radio)
                self.options_rows_layout.removeWidget(rw)
                rw.deleteLater()
                self._option_rows.pop(idx)
                if was_checked and self._option_rows:
                    self._option_rows[0][1].setChecked(True)
                self._mark_dirty()
                break

    def _on_sub_diff_changed(self) -> None:
        if self._loading_form:
            return
        sd = str(self.ed_sub_diff.currentData() or "medium")
        self.ed_weight.blockSignals(True)
        self.ed_weight.setValue(SUB_DIFFICULTY_WEIGHTS.get(sd, 1.5))
        self.ed_weight.blockSignals(False)
        self._mark_dirty()

    def _on_question_type_changed(self) -> None:
        q_type = str(self.ed_type.currentData() or "mcq")
        if q_type in OBJECTIVE_QUESTION_TYPES:
            self.answer_stack.setCurrentIndex(0)
            if len(self._option_rows) < 2:
                self._clear_option_rows()
                for i in range(4):
                    self._add_option_row("", checked=(i == 0), mark_dirty=False)
        else:
            self.answer_stack.setCurrentIndex(1)
        self._mark_dirty()

    def _confirm_discard_dirty(self) -> bool:
        """در صورت وجود تغییرات ذخیره‌نشده، از کاربر تایید می‌گیرد."""
        if not self._is_dirty:
            return True
        ans = QMessageBox.question(
            self,
            "تغییرات ذخیره‌نشده",
            "تغییرات فعلی هنوز ذخیره نشده‌اند. آیا مایل به صرف‌نظر از آن‌ها هستید؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return ans == QMessageBox.StandardButton.Yes

    def _on_table_selection_changed(self) -> None:
        self._sync_row_buttons_enabled()
        pk = self._selected_row_pk()
        if pk is None:
            return
        if pk == self._current_pk and not self._is_new_mode:
            return
        if self._is_dirty and not self._confirm_discard_dirty():
            # بازگرداندن انتخاب جدول به ردیف قبلی یا پاک‌سازی انتخاب در صورت نبود ردیف قبلی در فیلتر
            self.table.blockSignals(True)
            prev_row = self._find_row_by_pk(self._current_pk)
            if prev_row >= 0:
                self.table.selectRow(prev_row)
            else:
                self.table.clearSelection()
                self.table.setCurrentCell(-1, -1)
            self.table.blockSignals(False)
            self._sync_row_buttons_enabled()
            return

        rec = get_question_by_pk(pk, db_path=self._db_path)
        if rec is not None:
            self.load_question_into_form(rec)

    def load_question_into_form(self, rec: Dict[str, Any]) -> None:
        """بارگذاری کامل فیلدهای یک سوال (همراه با فراداده‌های اضافی `extra`) در فرم ویرایشگر Detail."""
        self._loading_form = True
        try:
            self._current_pk = int(rec["pk"]) if rec.get("pk") is not None else None
            self._is_new_mode = self._current_pk is None
            self.editor_title_lbl.setText(
                f"ویرایش سوال #{self._current_pk} ({rec.get('question_uid', '')})"
                if not self._is_new_mode
                else "➕ ایجاد سوال جدید"
            )

            cat_idx = self.ed_category.findData(rec.get("category"))
            if cat_idx >= 0:
                self.ed_category.setCurrentIndex(cat_idx)

            lvl_idx = self.ed_level.findData(rec.get("target_level"))
            if lvl_idx >= 0:
                self.ed_level.setCurrentIndex(lvl_idx)

            sd_idx = self.ed_sub_diff.findData(rec.get("sub_difficulty", "medium"))
            if sd_idx >= 0:
                self.ed_sub_diff.setCurrentIndex(sd_idx)

            self.ed_weight.setValue(float(rec.get("weight", 1.5)))

            q_type = str(rec.get("question_type") or rec.get("type") or "mcq")
            type_idx = self.ed_type.findData(q_type)
            if type_idx >= 0:
                self.ed_type.setCurrentIndex(type_idx)

            self.ed_topic.setText(str(rec.get("topic") or ""))
            self.ed_uid.setText(str(rec.get("question_uid") or ""))
            self.ed_active.setChecked(bool(rec.get("is_active", True)))
            self.ed_question_text.setPlainText(str(rec.get("question_text") or rec.get("question") or ""))
            self.ed_code_snippet.setPlainText(str(rec.get("code_snippet") or rec.get("code") or ""))
            self.ed_explanation.setPlainText(str(rec.get("explanation") or ""))

            if q_type in OBJECTIVE_QUESTION_TYPES:
                self.answer_stack.setCurrentIndex(0)
                self._clear_option_rows()
                opts = list(rec.get("options") or [])
                while len(opts) < 4:
                    opts.append("")
                c_idx = rec.get("correct_index")
                if c_idx is None:
                    c_ans = str(rec.get("correct_answer") or "")
                    c_idx = opts.index(c_ans) if c_ans in opts else 0
                for idx, opt_text in enumerate(opts):
                    self._add_option_row(opt_text, checked=(idx == c_idx), mark_dirty=False)
                self.ed_obj_rubric.setText(str(rec.get("ai_rubric") or ""))
                self.ed_subj_rubric.clear()
                self.ed_subj_answer.clear()
            else:
                self.answer_stack.setCurrentIndex(1)
                self._clear_option_rows()
                self.ed_obj_rubric.clear()
                self.ed_subj_rubric.setPlainText(str(rec.get("ai_rubric") or ""))
                self.ed_subj_answer.setPlainText(str(rec.get("correct_answer") or ""))

            # حفظ کامل فراداده‌های اضافی غیرکانونیکال (Zero Data Loss) برای بازگردانی هنگام ذخیره
            extracted_extra: Dict[str, Any] = {}
            raw_extra = rec.get("extra")
            if isinstance(raw_extra, dict):
                extracted_extra.update(raw_extra)
            else:
                raw_extra_json = rec.get("extra_json")
                if isinstance(raw_extra_json, str) and raw_extra_json.strip():
                    try:
                        parsed_ex = json.loads(raw_extra_json)
                        if isinstance(parsed_ex, dict):
                            extracted_extra.update(parsed_ex)
                    except Exception:
                        pass
            self._current_extra_fields = extracted_extra

            self._set_dirty(False)
        finally:
            self._loading_form = False

    def collect_form_data(self) -> Dict[str, Any]:
        """استخراج دیکشنری استاندارد سوال از فیلدهای فرم ویرایشگر همراه با فراداده‌های حفظ‌شده `extra`."""
        q_type = str(self.ed_type.currentData() or "mcq")
        data: Dict[str, Any] = {
            "category": str(self.ed_category.currentData() or "python"),
            "target_level": str(self.ed_level.currentData() or "intermediate"),
            "sub_difficulty": str(self.ed_sub_diff.currentData() or "medium"),
            "weight": float(self.ed_weight.value()),
            "question_type": q_type,
            "topic": self.ed_topic.text().strip(),
            "question_uid": self.ed_uid.text().strip(),
            "is_active": self.ed_active.isChecked(),
            "question_text": self.ed_question_text.toPlainText().strip(),
            "code_snippet": self.ed_code_snippet.toPlainText(),
            "explanation": self.ed_explanation.toPlainText().strip(),
            "extra": dict(self._current_extra_fields),
        }

        if q_type in OBJECTIVE_QUESTION_TYPES:
            opts: List[str] = []
            selected_idx: Optional[int] = None
            for _rw, radio, edit, _btn in self._option_rows:
                txt = edit.text().strip()
                if not txt:
                    continue
                if radio.isChecked():
                    selected_idx = len(opts)
                opts.append(txt)
            data["options"] = opts
            data["correct_index"] = selected_idx
            data["correct_answer"] = (
                opts[selected_idx]
                if (selected_idx is not None and 0 <= selected_idx < len(opts))
                else ""
            )
            data["ai_rubric"] = self.ed_obj_rubric.text().strip()
        else:
            data["options"] = []
            data["correct_index"] = None
            data["ai_rubric"] = self.ed_subj_rubric.toPlainText().strip()
            data["correct_answer"] = self.ed_subj_answer.toPlainText().strip()

        return data

    # ---------------------------------------------------------------
    # د) عملیات CRUD (ایجاد، ذخیره، کپی، فعال/غیرفعال، حذف، بازگردانی)
    # ---------------------------------------------------------------

    def start_new_question(self, *, confirm_dirty: bool = True) -> None:
        if confirm_dirty and not self._confirm_discard_dirty():
            return

        default_cat = str(self.filter_category_combo.currentData() or "python")
        default_lvl = str(self.filter_level_combo.currentData() or "intermediate")
        default_type = str(self.filter_type_combo.currentData() or "mcq")

        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)

        blank_record: Dict[str, Any] = {
            "pk": None,
            "question_uid": "",
            "category": default_cat,
            "target_level": default_lvl,
            "sub_difficulty": "medium",
            "weight": 1.5,
            "question_type": default_type,
            "topic": "",
            "question_text": "",
            "code_snippet": "",
            "options": ["", "", "", ""] if default_type in OBJECTIVE_QUESTION_TYPES else [],
            "correct_index": 0 if default_type in OBJECTIVE_QUESTION_TYPES else None,
            "correct_answer": "",
            "ai_rubric": "",
            "explanation": "",
            "extra": {},
            "is_active": True,
        }
        self.load_question_into_form(blank_record)
        self._sync_row_buttons_enabled()
        self.ed_question_text.setFocus()

    def save_current_question(self) -> bool:
        """اعتبارسنجی و ذخیره سوال جدید یا ویرایش‌شده در پایگاه داده SQLite با اطلاع‌رسانی شفاف خارج از فیلتر."""
        data = self.collect_form_data()

        if self._is_new_mode or self._current_pk is None:
            ok, res = create_question(data, db_path=self._db_path)
            if not ok:
                QMessageBox.warning(self, "خطای اعتبارسنجی", str(res))
                return False
            saved_pk = int(res)
            self._current_pk = saved_pk
            self._is_new_mode = False
            self._set_dirty(False)
            self.reload_table(select_pk=saved_pk)
            fresh = get_question_by_pk(saved_pk, db_path=self._db_path)
            if fresh is not None:
                self.load_question_into_form(fresh)

            in_current_filter = self._find_row_by_pk(saved_pk) >= 0
            if not in_current_filter:
                uid_str = fresh.get("question_uid", "") if fresh is not None else ""
                self.editor_title_lbl.setText(
                    f"ویرایش سوال #{saved_pk} ({uid_str}) — خارج از فیلتر فعلی"
                )
                self.statusBar().showMessage(
                    f"✅ سوال #{saved_pk} ذخیره شد، اما با فیلتر فعلی جدول منطبق نیست (برای مشاهده، فیلتر را پاک کنید).",
                    5500,
                )
            else:
                self.statusBar().showMessage(f"✅ سوال جدید (#{saved_pk}) با موفقیت ثبت شد.", 3500)
            return True

        saved_pk = self._current_pk
        ok, msg = update_question(saved_pk, data, db_path=self._db_path)
        if not ok:
            QMessageBox.warning(self, "خطای ذخیره تغییرات", msg)
            return False

        self._set_dirty(False)
        self.reload_table(select_pk=saved_pk)
        fresh = get_question_by_pk(saved_pk, db_path=self._db_path)
        if fresh is not None:
            self.load_question_into_form(fresh)

        in_current_filter = self._find_row_by_pk(saved_pk) >= 0
        if not in_current_filter:
            uid_str = fresh.get("question_uid", "") if fresh is not None else ""
            self.editor_title_lbl.setText(
                f"ویرایش سوال #{saved_pk} ({uid_str}) — خارج از فیلتر فعلی"
            )
            self.statusBar().showMessage(
                f"✅ سوال #{saved_pk} ذخیره شد، اما با فیلتر فعلی جدول منطبق نیست (برای مشاهده، فیلتر را پاک کنید).",
                5500,
            )
        else:
            self.statusBar().showMessage(f"✅ {msg}", 3500)
        return True

    def revert_current_form(self) -> None:
        if self._is_new_mode or self._current_pk is None:
            self.start_new_question(confirm_dirty=False)
            return
        rec = get_question_by_pk(self._current_pk, db_path=self._db_path)
        if rec is not None:
            self.load_question_into_form(rec)
            self.statusBar().showMessage("تغییرات فرم بازگردانی شد.", 2500)

    def duplicate_selected_question(self) -> None:
        pk = self._selected_row_pk()
        if pk is None:
            return
        if not self._confirm_discard_dirty():
            return
        rec = get_question_by_pk(pk, db_path=self._db_path)
        if rec is None:
            return

        cloned = dict(rec)
        cloned["pk"] = None
        cloned["question_uid"] = f"{rec['category']}_{rec['target_level'][:3]}_{uuid.uuid4().hex[:6]}"
        cloned["question_text"] = f"{rec['question_text']} (کپی)"
        self.load_question_into_form(cloned)
        self._set_dirty(True)
        self.editor_title_lbl.setText("📄 کپی سوال (آماده ویرایش و ذخیره)")
        self.statusBar().showMessage("کپی سوال در فرم بارگذاری شد؛ پس از ویرایش ذخیره کنید.", 3500)

    def toggle_selected_active(self) -> None:
        pk = self._selected_row_pk()
        if pk is None:
            return
        rec = get_question_by_pk(pk, db_path=self._db_path)
        if rec is None:
            return
        new_active = not bool(rec["is_active"])
        if set_question_active(pk, new_active, db_path=self._db_path):
            self.reload_table(select_pk=pk)
            if self._current_pk == pk:
                self._loading_form = True
                self.ed_active.setChecked(new_active)
                self._loading_form = False
            label = "فعال" if new_active else "غیرفعال"
            self.statusBar().showMessage(f"وضعیت سوال #{pk} به «{label}» تغییر یافت.", 3000)

    def delete_selected_question(self, *, confirm: bool = True) -> bool:
        pk = self._selected_row_pk()
        if pk is None:
            return False

        if confirm:
            ans = QMessageBox.question(
                self,
                "تایید حذف سوال",
                f"آیا از حذف دائمی سوال #{pk} از پایگاه داده مطمئن هستید؟",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return False

        if not delete_question(pk, db_path=self._db_path):
            return False

        if self._current_pk == pk:
            self._current_pk = None
            self._set_dirty(False)

        self.reload_table(select_pk=None)
        if self.table.rowCount() > 0:
            self.table.selectRow(0)
        else:
            self.start_new_question(confirm_dirty=False)
        self.statusBar().showMessage(f"🗑️ سوال #{pk} با موفقیت حذف شد.", 3000)
        return True

    # ---------------------------------------------------------------
    # هـ) عملیات نوار ابزار (تغییر DB، ایمپورت، اکسپورت، ماتریس، VACUUM، تم)
    # ---------------------------------------------------------------

    def _sync_db_path_display(self) -> None:
        self.db_path_label.setText(str(self._db_path))
        self.db_path_label.setToolTip(f"مسیر پایگاه داده فعال:\n{self._db_path}")

    def _on_open_other_db(self) -> None:
        if not self._confirm_discard_dirty():
            return
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "انتخاب فایل پایگاه داده بانک سوالات (SQLite)",
            str(self._db_path.parent),
            "SQLite Databases (*.db *.sqlite *.sqlite3);;All Files (*.*)",
        )
        if not chosen:
            return
        self._db_path = Path(chosen).resolve()
        init_questions_db(self._db_path)
        self._current_pk = None
        self._set_dirty(False)
        self._sync_db_path_display()
        self.reload_table()
        if self.table.rowCount() > 0:
            self.table.selectRow(0)
        else:
            self.start_new_question(confirm_dirty=False)
        self.statusBar().showMessage(f"پایگاه داده تغییر کرد: {self._db_path.name}", 3500)

    def _on_import_json_dir(self) -> None:
        if not self._confirm_discard_dirty():
            return
        default_dir = str(_PROJECT_ROOT / "resources" / "questions")
        chosen_dir = QFileDialog.getExistingDirectory(
            self,
            "انتخاب پوشه فایل‌های JSON سوالات برای ایمپورت",
            default_dir,
        )
        if not chosen_dir:
            return

        report = import_json_directory(Path(chosen_dir), db_path=self._db_path, mode="upsert")
        self.reload_table()

        summary = (
            f"فایل‌های بررسی‌شده: {report.files_processed}\n"
            f"درج‌شده: {report.inserted}\n"
            f"به‌روزشده: {report.updated}\n"
            f"ردشده: {report.skipped}\n"
            f"خطاها: {len(report.errors)}"
        )
        if report.errors:
            preview_errs = "\n".join(f"• {e}" for e in report.errors[:8])
            summary += f"\n\nنمونه خطاها:\n{preview_errs}"
            QMessageBox.warning(self, "نتیجه ایمپورت JSON (همراه با خطا)", summary)
        else:
            QMessageBox.information(self, "ایمپورت موفق JSON", summary)

    def _on_export_json_dir(self) -> None:
        chosen_dir = QFileDialog.getExistingDirectory(
            self,
            "انتخاب پوشه مقصد برای خروجی پشتیبان JSON",
            str(_PROJECT_ROOT / "resources"),
        )
        if not chosen_dir:
            return
        try:
            counts = export_db_to_json_dir(chosen_dir, db_path=self._db_path)
            total = sum(counts.values())
            QMessageBox.information(
                self,
                "خروجی پشتیبان JSON",
                f"تعداد {total} سوال در {len(counts)} فایل JSON با موفقیت ذخیره شد:\n{chosen_dir}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "خطا در خروجی JSON", str(exc))

    def _on_show_coverage_matrix(self) -> None:
        matrix = get_coverage_matrix(self._db_path)
        dlg = CoverageMatrixDialog(matrix, dark_mode=self._dark_mode, parent=self)
        dlg.cell_filter_selected.connect(self._apply_matrix_filter)
        dlg.exec()
        dlg.deleteLater()

    def _apply_matrix_filter(self, category: str, level: str) -> None:
        self.filter_group_combo.blockSignals(True)
        self.filter_group_combo.setCurrentIndex(0)
        self.filter_group_combo.blockSignals(False)
        self._populate_filter_categories(None)

        self.filter_category_combo.blockSignals(True)
        self.filter_level_combo.blockSignals(True)
        c_idx = self.filter_category_combo.findData(category)
        if c_idx >= 0:
            self.filter_category_combo.setCurrentIndex(c_idx)
        l_idx = self.filter_level_combo.findData(level)
        if l_idx >= 0:
            self.filter_level_combo.setCurrentIndex(l_idx)
        self.filter_category_combo.blockSignals(False)
        self.filter_level_combo.blockSignals(False)
        self.reload_table()

    def _on_vacuum_db(self) -> None:
        try:
            compact_questions_db(self._db_path)
            self.statusBar().showMessage("✅ پایگاه داده با موفقیت فشرده‌سازی (VACUUM) شد.", 3500)
        except Exception as exc:
            QMessageBox.critical(self, "خطا در فشرده‌سازی", str(exc))

    def toggle_theme(self) -> None:
        self._dark_mode = not self._dark_mode
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(build_manager_stylesheet(self._dark_mode))

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._confirm_discard_dirty():
            event.ignore()
            return
        if self._search_timer.isActive():
            self._search_timer.stop()
        super().closeEvent(event)


def main() -> int:
    app = QApplication.instance()
    owns_app = app is None
    if app is None:
        app = QApplication(sys.argv)
    if isinstance(app, QApplication):
        _ensure_positive_point_size(app, 10)
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    custom_db = sys.argv[1] if len(sys.argv) > 1 else None
    win = QuestionManagerWindow(db_path=custom_db)
    win.show()

    if owns_app:
        return int(app.exec())
    return 0


__all__ = [
    "build_manager_stylesheet",
    "CoverageMatrixDialog",
    "QuestionManagerWindow",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())