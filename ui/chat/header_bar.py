"""
لایه رابط کاربری (Presentation Layer) - نوار بالایی پنل گفتگو (مسیر: ui/chat/header_bar.py)

مسئولیت‌ها:
۱. نمایش برچسب عنوان/وضعیت گفتگو («گفتگوی جدید» یا «ادامه گفتگو — ...»).
۲. نمایش انتخابگر زبان برنامه‌نویسی (`lang_combo`) و مدل هوش مصنوعی (`model_combo`)
   همراه با آیکون‌های متناظر از `resources/icon_png/`.
۳. انتشار سیگنال‌های `language_changed(str)` و `model_changed(str)` و به‌روزرسانی استایل
   کومبوباکس‌ها هنگام تغییر تم (بدون هیچ وابستگی به دیتابیس یا منطق استریم).
"""

from __future__ import annotations

import os
import sys
from typing import Dict, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core import config
from core.prompts import SYSTEM_PROMPTS
from ui.chat.styles import build_combo_stylesheet
from ui.widgets import RIGHT


_PROJECT_ROOT: str = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_ICON_MAP = {
    "Python": "python.png",
    "C": "C.png",
    "C++": "c++.png",
    "JavaScript": "javascript.png",
    "Java": "java.png",
    "HTML": "html.png",
    "Rust": "rust.png",
    "Deepseek": "deepseek.png",
    "GPT": "chatgpt.png",
    "Gemma": "Gemma.png",
    "Gemini": "gemin.png",
    "Qwen": "qwen.png",
    "Grok": "grok.png",
    "Claude": "claude.png",
    "GPT OSS 120": "chatgpt.png",
}


def _resolve_icon_dir() -> str:
    """یافتن مسیر پوشه `resources/icon_png` در هر دو حالت سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.join(os.path.dirname(sys.executable), "resources", "icon_png")
        if os.path.isdir(exe_dir):
            return exe_dir
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled_dir = os.path.join(str(meipass), "resources", "icon_png")
            if os.path.isdir(bundled_dir):
                return bundled_dir
        return exe_dir
    return os.path.join(_PROJECT_ROOT, "resources", "icon_png")


class ChatHeaderBar(QWidget):
    """ویجت نوار بالایی گفتگو شامل عنوان وضعیت و انتخابگرهای زبان و مدل هوش مصنوعی."""

    language_changed = Signal(str)
    model_changed = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.apply_theme()

    @staticmethod
    def _make_label(text: str, object_name: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(object_name)
        label.setAlignment(RIGHT)
        return label

    def _populate_combo(self, combo: QComboBox, items, icon_dir: str) -> None:
        combo.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        combo.view().setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        combo.setIconSize(QSize(18, 18))

        align_flags = int(
            Qt.AlignmentFlag.AlignAbsolute
            | Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignVCenter
        )
        for i, item_name in enumerate(items):
            icon_file = _ICON_MAP.get(item_name)
            icon_path = os.path.join(icon_dir, icon_file) if icon_file else ""
            if icon_path and os.path.exists(icon_path):
                combo.addItem(QIcon(icon_path), item_name)
            else:
                combo.addItem(item_name)
            combo.setItemData(i, align_flags, Qt.ItemDataRole.TextAlignmentRole)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.active_chat_label = self._make_label("گفتگوی جدید", "activeChatLabel")
        layout.addWidget(self.active_chat_label)

        options_row = QHBoxLayout()
        options_row.setContentsMargins(0, 0, 0, 0)
        options_row.setSpacing(15)

        icon_dir = _resolve_icon_dir()

        options_row.addWidget(self._make_label("زبان برنامه‌نویسی:", "fieldLabel"))
        self.lang_combo = QComboBox()
        self._populate_combo(self.lang_combo, SYSTEM_PROMPTS.keys(), icon_dir)
        self.lang_combo.currentTextChanged.connect(self.language_changed.emit)
        options_row.addWidget(self.lang_combo)

        options_row.addWidget(self._make_label("مدل هوش مصنوعی:", "fieldLabel"))
        self.model_combo = QComboBox()
        self._populate_combo(self.model_combo, config.AVAILABLE_MODELS.keys(), icon_dir)
        self.model_combo.currentTextChanged.connect(self.model_changed.emit)
        options_row.addWidget(self.model_combo)

        options_row.addStretch(1)
        layout.addLayout(options_row)

    # ---------------------------------------------------------------
    # متدهای عمومی کنترل وضعیت نوار بالا
    # ---------------------------------------------------------------

    def set_title(self, text: str) -> None:
        self.active_chat_label.setText(str(text or ""))

    def set_language(self, language: str) -> None:
        idx = self.lang_combo.findText(str(language or ""))
        if idx >= 0:
            self.lang_combo.blockSignals(True)
            try:
                self.lang_combo.setCurrentIndex(idx)
            finally:
                self.lang_combo.blockSignals(False)

    def set_model(self, model_name: str) -> None:
        idx = self.model_combo.findText(str(model_name or ""))
        if idx >= 0:
            self.model_combo.blockSignals(True)
            try:
                self.model_combo.setCurrentIndex(idx)
            finally:
                self.model_combo.blockSignals(False)

    def get_language(self) -> str:
        return self.lang_combo.currentText()

    def get_model(self) -> str:
        return self.model_combo.currentText()

    def set_selectors_enabled(self, enabled: bool) -> None:
        flag = bool(enabled)
        self.lang_combo.setEnabled(flag)
        self.model_combo.setEnabled(flag)

    def set_active_chat_mode(self, language: str, model_name: str) -> None:
        """تنظیم هدر برای حالت ادامه یک گفتگوی موجود (قفل انتخابگرها و نمایش عنوان)."""
        self.set_title(f"ادامه گفتگو — {language} ({model_name})")
        self.set_language(language)
        self.set_model(model_name)
        self.set_selectors_enabled(False)

    def set_new_chat_mode(self) -> None:
        """بازگرداندن هدر به حالت گفتگوی جدید (باز شدن انتخابگرهای زبان و مدل)."""
        self.set_title("گفتگوی جدید")
        self.set_selectors_enabled(True)

    def apply_theme(self, tokens: Optional[Dict[str, str]] = None) -> None:
        """اعمال استایل به‌روز کومبوباکس‌ها متناسب با تم و رنگ مکمل فعال."""
        combo_css = build_combo_stylesheet(tokens)
        self.lang_combo.setStyleSheet(combo_css)
        self.model_combo.setStyleSheet(combo_css)


__all__ = ["ChatHeaderBar"]