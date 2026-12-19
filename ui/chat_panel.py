"""
کامپوننت پنل گفتگوی مرکزی (Chat Panel) - معماری لایه‌بندی شده (مسیر: ui/chat_panel.py)
مسئولیت‌ها:
۱. مدیریت رابط کاربری چت و اتصال به موتور وب.
۲. انیمیشن نرم برای فوکوس و تغییر حالت چت.
۳. مدیریت هوشمند منوی راست‌کلیک با قابلیت هماهنگی با تم روشن/تاریک (آیکون‌های پویا).
۴. ارتباط با لایه‌های core، utils و data به جای وارد کردن مستقیم.
۵. پشتیبانی از ذخیره خودکار فایل‌های PDF در مسیر از پیش تعیین شده کاربر.
۶. اتصال به سیستم نوتفیکیشن در زمان آماده شدن پاسخ هوش مصنوعی.
۷. پشتیبانی از ساب‌ایجنت‌ها (RAG ناهمگام) برای جستجوی مستندات وب با سیستم روتر هوشمند (TypeSafe).
۸. استفاده از انیمیشن مدرن دکمه‌ها و Fade & Slide-Down از فایل animations.
۹. پشتیبانی از تاریخچه نسخه‌های پیام (Variants) با طراحی مدرن در نوار ابزار پایینی.
۱۰. پشتیبانی کامل از «پردازش موازی» (Multi-Session): امکان چت همزمان در تب‌های مختلف بدون قفل شدن رابط کاربری.
۱۱. معماری بومی Generative UI (۹ کامپوننت تعاملی و تحلیلی) با طراحی شیشه‌ای (Glassmorphism):
    - ۴ کامپوننت پایه: کارت‌های بصری، چک‌لیست تعاملی، فرم انتخاب تکنولوژی و Action Chips.
    - ۵ کامپوننت تحلیلی جدید: درخت معماری پروژه، نمودار میله‌ای بنچمارک، نمودار رادار امنیت، ماتریس تصمیم‌گیری و کارنامه کیفیت کد.
۱۲. اجرای مستقیم ورکرهای مبتنی بر QThread (بدون moveToThread) و بارگذاری سبک فایل HTML محلی با setUrl به جای setHtml سنگین.
۱۳. پشتیبانی کامل از بارگذاری و ارسال فایل‌های چندوجهی (Multimodal File Upload):
    - دکمه سنجاق و انتخاب چندگانه فایل (QFileDialog)، کشیدن و رها کردن (Drag & Drop) و چسباندن تصویر از کلیپ‌بورد (Ctrl+V).
    - نوار پیش‌نمایش شیشه‌ای بالای کادر ورودی (Input Attachment Bar) و رندر کارت‌های فایل داخل حباب پیام در محیط وب.
۱۴. مکانیزم پاکسازی خودکار گفتگوهای خالی و رهاشده (Lazy Cleanup on Context Switch) همراه با سیگنال chat_discarded.
۱۵. سیستم بازتولید پاسخ ۵ حالته (Multi-Mode Regeneration: normal, longer, shorter, creative, focused)
    با پشتیبانی از QUrlQuery و منوی بازشوی شیشه‌ای.
۱۶. دکمه کنترل ارسال نتایج آزمون تعیین سطح به مدل (self.skill_profile_btn) در کادر ورودی پیام
    همراه با ذخیره وضعیت در SQLite و ارسال شرطی پروفایل در چت عادی، ارسال مجدد و پردازش مجدد.
۱۷. پشتیبانی کامل از حافظه بلندمدت میان‌چتی (Cross-Chat Memory) و کنترل اختصاصی به ازای هر گفتگو:
    - دکمه دوحالته `self.memory_toggle_btn` با آیکون مغز در سمت راست دکمه نتایج آزمون (بین فیلد متنی و کلاه فارغ‌التحصیلی).
    - استقلال وضعیت هر گفتگو (`use_memory`)، تبعیت از قفل سراسری تنظیمات (`set_global_memory_available`) و سیگنال `chat_memory_toggled`.
    - انتقال صریح وضعیت `include_memory=self.is_chat_memory_enabled()` در تمام مسیرهای ارسال پیام جدید، ارسال مجدد و پردازش مجدد (Regenerate).
    - صدور غیرمسدودکننده سیگنال `memory_sync_requested(chat_id)` در تریگرهای تعویض چت، ایجاد گفتگوی جدید
      و رسیدن پیام‌های همگام‌نشده چت فعال به آستانه ۶ پیام.
۱۸. پشتیبانی کامل از قابلیت ویرایش پیام کاربر پس از ارسال و بازتولید پاسخ (Edit & Resend):
    - رندر دکمه دایره‌ای مداد در هاور سمت چپ حباب پیام کاربر و ذخیره متن خام اصلی پیام در `window.__ccrUserMessages`.
    - سیگنال `edit_message_requested(int, str)`، پل ارتباطی `ChatWebBridge` و همگام‌سازی حالت تولید (`set_generating_state`).
۱۹. پشتیبانی از خروجی مارک‌داون غنی‌شده (Markdown Export) در کنار خروجی PDF:
    - افزودن دکمه «دانلود MD» با آیکون `Markdown.svg` میان «دانلود PDF» و «شاخه جدید» و در منوی راست‌کلیک.
    - انتشار سیگنال `export_markdown_requested(int)`، استخراج متادیتا و وضعیت چک‌لیست (`get_message_export_payload`)
      و همگام‌سازی پوشه ذخیره مشترک خروجی‌ها (PDF و Markdown).
۲۰. پشتیبانی کامل از کپی مطمئن بلوک‌های کد با `QWebChannel` و هدر چسبان (Sticky Code Block Header):
    - اتصال رسمی `QWebChannel` روی `InteractiveWebPage` جهت در دسترس قرار دادن `window.ccrBridge` و `window.bridge`.
    - استخراج و تزریق ایمن `qwebchannel.js` به قالب وب و فوروارد سیگنال `code_copied` پس از کپی در کلیپ‌بورد سیستم.
"""

import os
import sys
import re
import json
import html
import ctypes
import traceback
from typing import Optional
from urllib.parse import unquote
import markdown

# تنظیم مسیر ریشه پروژه برای دسترسی به سایر پوشه‌ها
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)

from PySide6.QtCore import (
    Qt, Signal, Slot, QObject, QThread, QEvent, QUrl, QUrlQuery, QTimer, Property,
    QPropertyAnimation, QEasingCurve, QSize, QByteArray, QFile, QIODevice
)
from PySide6.QtGui import (
    QResizeEvent, QAction, QIcon, QDesktopServices, QPixmap,
    QImage, QPainter, QPainterPath, QColor, QKeySequence
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QTextEdit, QPushButton, QFrame, QMessageBox, QFileDialog,
    QApplication, QScrollArea, QSizePolicy, QMenu, QToolTip
)

from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
try:
    from PySide6.QtWebChannel import QWebChannel
except ImportError:
    QWebChannel = None

# ===================================================================
# ایمپورت‌ها بر اساس معماری ۵ پوشه‌ای جدید
# ===================================================================
from core.prompts import SYSTEM_PROMPTS
from core import config
from core import api_client
from core.workers import SuggestionWorker, TitleWorker, ColorWorker, DocSearchWorker, DocDecisionWorker
from data import storage

from ui import widgets as ui_widgets
from ui.widgets import RIGHT, force_rtl, THEMES, ACCENTS, get_theme_icon, hex_to_rgb_str
from ui.web_engine import CustomWebPage, WebEngineBridge
from utils.template import HTML_TEMPLATE
from utils.font_manager import ensure_local_assets, get_uninstalled_fonts
from utils.pdf_exporter import PdfExporter
from utils.file_processor import (
    ProcessedAttachment,
    process_file_attachment,
    process_qimage_attachment,
    get_file_dialog_filter,
    shorten_filename,
    build_prompt_with_text_attachments,
    build_multimodal_message_content,
    strip_attached_file_tags_for_display,
    MAX_ATTACHMENTS_PER_MESSAGE,
)

from ui.animations import get_web_message_animation_js, ButtonSpinner


# ===================================================================
# الگوهای Regex برای استخراج ۵ تگ نشانه‌گذاری تحلیلی جدید و بلوک‌های JSON
# ===================================================================
_ANALYTICAL_TAG_SPECS = [
    ("architecture_tree", re.compile(r"<architecture-tree>\s*(.*?)\s*</architecture-tree>", re.DOTALL | re.IGNORECASE)),
    ("benchmark_chart", re.compile(r"<benchmark-chart>\s*(.*?)\s*</benchmark-chart>", re.DOTALL | re.IGNORECASE)),
    ("radar_chart", re.compile(r"<radar-chart>\s*(.*?)\s*</radar-chart>", re.DOTALL | re.IGNORECASE)),
    ("tradeoff_matrix", re.compile(r"<tradeoff-matrix>\s*(.*?)\s*</tradeoff-matrix>", re.DOTALL | re.IGNORECASE)),
    ("code_scorecard", re.compile(r"<code-scorecard>\s*(.*?)\s*</code-scorecard>", re.DOTALL | re.IGNORECASE)),
]

_INLINE_GEN_UI_FENCE_RE = re.compile(
    r"\x60{3}(?:gen-ui|gen_ui|generative-ui)\s*\n?(.*?)\x60{3}",
    re.DOTALL | re.IGNORECASE
)


class _FallbackAttachmentChipWidget(QFrame):
    """
    ویجت چیپ کپسولی شیشه‌ای برای نمایش هر فایل پیوست در نوار پیش‌نمایش بالای کادر تایپ.
    اگر کلاس AttachmentChipWidget در ui/widgets.py تعریف شده باشد از آن استفاده می‌شود و این کلاس
    تضمین می‌کند حتی پیش از بازنویسی ui/widgets.py، برنامه بدون هیچ خطایی اجرا شود.
    """
    remove_requested = Signal(str)

    def __init__(self, attachment: ProcessedAttachment, parent=None):
        super().__init__(parent)
        self.attachment_id = attachment.id
        self.setObjectName("attachmentChip")
        self.setLayoutDirection(Qt.RightToLeft)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.setFixedHeight(40)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 8, 4)
        layout.setSpacing(8)

        # ۱. آیکون نوع فایل یا بندانگشتی (Thumbnail) مربعی برای تصاویر
        icon_lbl = QLabel()
        icon_lbl.setFixedSize(28, 28)
        icon_lbl.setAlignment(Qt.AlignCenter)

        if attachment.category == "image" and attachment.thumbnail_data_url:
            pixmap = self._data_url_to_pixmap(attachment.thumbnail_data_url, 28)
            if not pixmap.isNull():
                icon_lbl.setPixmap(pixmap)
                icon_lbl.setStyleSheet("border-radius: 6px; background: rgba(0,0,0,0.18);")
            else:
                icon_lbl.setText("🖼️")
        else:
            ext_badge, badge_color = self._get_category_badge(attachment)
            icon_lbl.setText(ext_badge)
            icon_lbl.setStyleSheet(
                f"background-color: {badge_color}22; color: {badge_color}; "
                f"border: 1px solid {badge_color}55; border-radius: 6px; "
                f"font-family: Consolas, monospace; font-size: 10px; font-weight: bold;"
            )

        # ۲. نام کوتاه‌شده و حجم فایل
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        name_lbl = QLabel(shorten_filename(attachment.name, 20))
        name_lbl.setObjectName("attachmentChipName")
        name_lbl.setToolTip(f"{attachment.name} ({attachment.size_label})")
        name_lbl.setStyleSheet("font-size: 12px; font-weight: bold; background: transparent; border: none;")

        meta_str = attachment.size_label
        if attachment.category == "pdf" and attachment.page_count > 0:
            meta_str = f"{attachment.page_count} صفحه • {meta_str}"
        size_lbl = QLabel(meta_str)
        size_lbl.setObjectName("attachmentChipMeta")
        size_lbl.setStyleSheet("font-size: 10px; opacity: 0.75; background: transparent; border: none;")

        text_col.addWidget(name_lbl)
        text_col.addWidget(size_lbl)

        # ۳. دکمه حذف دایره‌ای (×)
        remove_btn = QPushButton("×")
        remove_btn.setObjectName("attachmentChipRemoveBtn")
        remove_btn.setFixedSize(20, 20)
        remove_btn.setCursor(Qt.PointingHandCursor)
        remove_btn.setToolTip("حذف پیوست")
        remove_btn.clicked.connect(lambda: self.remove_requested.emit(self.attachment_id))

        layout.addWidget(icon_lbl)
        layout.addLayout(text_col)
        layout.addWidget(remove_btn)

        self.apply_theme_style()

    @staticmethod
    def _data_url_to_pixmap(data_url: str, size: int) -> QPixmap:
        try:
            if "," in data_url:
                b64_part = data_url.split(",", 1)[1]
                raw = QByteArray.fromBase64(b64_part.encode("ascii"))
                img = QImage.fromData(raw)
                if not img.isNull():
                    return QPixmap.fromImage(
                        img.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                    )
        except Exception:
            pass
        return QPixmap()

    @staticmethod
    def _get_category_badge(att: ProcessedAttachment) -> tuple:
        if att.category == "pdf":
            return "PDF", "#ef4444"
        if att.category == "image":
            return "IMG", "#10b981"
        ext = (att.extension or "").lstrip(".").upper()
        color_map = {
            "PY": "#3b82f6",
            "JS": "#eab308",
            "TS": "#2563eb",
            "CPP": "#0284c7",
            "C": "#06b6d4",
            "RS": "#f97316",
            "JAVA": "#ef4444",
            "HTML": "#f97316",
            "CSS": "#8b5cf6",
            "JSON": "#10b981",
            "SQL": "#ec4899",
        }
        badge = ext[:4] if ext else "TXT"
        return badge, color_map.get(ext, "#9a9aa5")

    def apply_theme_style(self):
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        panel_rgb = th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40")
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")

        self.setStyleSheet(f"""
            QFrame#attachmentChip {{
                background-color: rgba({panel_rgb}, 0.85);
                border: 1px solid rgba({text_rgb}, 0.14);
                border-radius: 20px;
            }}
            QFrame#attachmentChip:hover {{
                border: 1px solid {ac['base']};
            }}
            QLabel#attachmentChipName {{
                color: {th['text']};
            }}
            QLabel#attachmentChipMeta {{
                color: {th['muted']};
            }}
            QPushButton#attachmentChipRemoveBtn {{
                background-color: rgba({text_rgb}, 0.08);
                color: {th['muted']};
                border: none;
                border-radius: 10px;
                font-size: 13px;
                font-weight: bold;
                padding: 0px;
            }}
            QPushButton#attachmentChipRemoveBtn:hover {{
                background-color: #ef4444;
                color: #ffffff;
            }}
        """)


class InteractiveWebPage(CustomWebPage):
    """
    گسترش کلاس CustomWebPage برای پشتیبانی از:
    ۱. درخواست‌های بازتولید ۵ حالته (http://app.action/regenerate?idx=<message_index>&mode=<selected_mode>) با QUrlQuery
    ۲. درخواست‌های استاندارد نوار ابزار (http://app.action/<action>/<idx>)
    ۳. درخواست‌های تعاملی Generative UI و ویرایش پیام دارای Payload جیسون (http://app.action/<action>/<idx>/<encoded_json>)
    """
    interactive_action_requested = Signal(str, int, dict)
    regenerate_mode_requested = Signal(int, str)  # (msg_idx, regen_mode)

    def acceptNavigationRequest(self, url: QUrl, _type: QWebEnginePage.NavigationType, isMainFrame: bool) -> bool:
        if url.scheme() in ("http", "https", "app.action") and (url.host() == "app.action" or url.scheme() == "app.action"):
            # استفاده از مسیر کدگذاری‌شده (FullyEncoded) تا کاراکترهای /, //, #, ? و % درون متن کد ویرایش‌شده آسیب نبینند
            encoded_path = url.path(QUrl.ComponentFormattingOption.FullyEncoded)
            path_parts = [p for p in encoded_path.strip("/").split("/") if p]
            if url.scheme() == "app.action" and url.host():
                path_parts = [url.host()] + path_parts

            query = QUrlQuery(url)

            # ۱. بررسی مسیرهای بازتولید چندحالته (regenerate?idx=...&mode=...)
            if (path_parts and path_parts[0] in ("regenerate", "regen")) and (
                query.hasQueryItem("idx") or query.hasQueryItem("mode")
            ):
                idx_str = query.queryItemValue("idx")
                if not idx_str and len(path_parts) >= 2:
                    idx_str = path_parts[1]
                try:
                    idx = int(idx_str)
                except (ValueError, TypeError):
                    idx = -1

                mode = (query.queryItemValue("mode") or "normal").strip().lower()
                if mode not in ("normal", "longer", "shorter", "creative", "focused"):
                    mode = "normal"

                if idx >= 0:
                    self.regenerate_mode_requested.emit(idx, mode)
                return False

            # ۲. بررسی مسیرهای کلاسیک و تعاملی مبتنی بر Path
            if len(path_parts) >= 2:
                action = path_parts[0]
                try:
                    idx = int(path_parts[1])
                except ValueError:
                    idx = -1

                # اگر بخش سوم وجود داشت، یعنی رویداد مربوط به کامپوننت‌های تعاملی (چک‌لیست، فرم، چیپ‌ها یا کپی درخت معماری) است
                if len(path_parts) >= 3:
                    raw_payload = "/".join(path_parts[2:])
                    try:
                        decoded_str = unquote(raw_payload)
                        payload_dict = json.loads(decoded_str)
                        if not isinstance(payload_dict, dict):
                            payload_dict = {"value": payload_dict}
                    except Exception:
                        payload_dict = {}
                    self.interactive_action_requested.emit(action, idx, payload_dict)
                else:
                    # اکشن‌های کلاسیک نوار ابزار پیام (copy, regen, pdf, markdown, branch, prev_var, next_var)
                    norm_action = action.strip().lower()
                    if norm_action in self._MARKDOWN_ACTIONS:
                        if idx >= 0:
                            self.export_markdown_requested.emit(idx)
                    else:
                        self.action_requested.emit(action, idx)
            return False

        # هدایت لینک‌های خارجی (مانند کارت‌های مستندات) به مرورگر پیش‌فرض سیستم‌عامل
        if _type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked and url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
            return False

        return super().acceptNavigationRequest(url, _type, isMainFrame)


class ChatWebView(QWebEngineView):
    """مرورگر شخصی‌سازی شده برای مدیریت منوی راست‌کلیک، افزودن گزینه‌های هوشمند و هدایت Drag & Drop فایل به پنل چت"""
    
    custom_action_requested = Signal(str, str, int)
    files_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData() and event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData() and event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData() and event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.files_dropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        if not menu:
            return
            
        # استفاده از تم نهایی محاسبه‌شده تا در حالت adaptive و system نیز رنگ صحیح اعمال شود
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
            
        menu_css = f"""
            QMenu {{
                background-color: {th['panel']};
                color: {th['text']};
                border: 1px solid {th['border']};
                border-radius: 8px;
                padding: 6px 0px;
            }}
            QMenu::item {{
                padding: 8px 35px 8px 35px;
                border-radius: 4px;
                margin: 2px 8px;
            }}
            QMenu::item:selected {{
                background-color: {ac['base']};
                color: white;
            }}
            QMenu::icon {{
                padding: 0px 10px;
            }}
            QMenu::separator {{
                height: 1px;
                background-color: {th['border']};
                margin: 4px 15px;
            }}
        """
        menu.setStyleSheet(menu_css)
            
        unwanted_actions = [
            QWebEnginePage.WebAction.Back,
            QWebEnginePage.WebAction.Forward,
            QWebEnginePage.WebAction.SavePage,
            QWebEnginePage.WebAction.ViewSource
        ]
        
        for action_type in unwanted_actions:
            action = self.page().action(action_type)
            if action:
                menu.removeAction(action)
                
        title = self.page().title()
        ctx_type = "none"
        ctx_idx = -1
        
        if title.startswith("CTX:"):
            parts = title.split(":")
            if len(parts) >= 3:
                ctx_type = parts[1]
                try:
                    ctx_idx = int(parts[2])
                except ValueError:
                    pass
                    
        if ctx_type in ["ai", "user"]:
            menu.addSeparator()
            
            if ctx_type == "ai":
                copy_act = QAction(get_theme_icon("Copy.svg", theme_mode), "کپی متن", self)
                copy_act.triggered.connect(lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("copy", "ai", x))
                menu.addAction(copy_act)
                
                regen_icon = get_theme_icon("Reprocessing.svg", theme_mode)
                regen_act = QAction(regen_icon, "پردازش مجدد (معمولی)", self)
                regen_act.triggered.connect(lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("regen:normal", "ai", x))
                menu.addAction(regen_act)

                # زیرمنوی حالت‌های پیشرفته بازتولید در منوی راست‌کلیک
                regen_submenu = QMenu("پردازش مجدد پیشرفته", menu)
                regen_submenu.setLayoutDirection(Qt.RightToLeft)
                regen_submenu.setIcon(regen_icon)
                regen_submenu.setStyleSheet(menu_css)
                for mode_key, mode_label in [
                    ("longer", "طول بیشتر (مفصل‌تر)"),
                    ("shorter", "طول کمتر (خلاصه و تیتروار)"),
                    ("creative", "خلاقیت بیشتر (نوآورانه)"),
                    ("focused", "خلاقیت کمتر (دقیق و استاندارد)"),
                ]:
                    sub_act = QAction(mode_label, regen_submenu)
                    sub_act.triggered.connect(
                        lambda checked=False, m=mode_key, x=ctx_idx: self.custom_action_requested.emit(f"regen:{m}", "ai", x)
                    )
                    regen_submenu.addAction(sub_act)
                menu.addMenu(regen_submenu)
                
                pdf_act = QAction(get_theme_icon("File-down.svg", theme_mode), "دانلود PDF", self)
                pdf_act.triggered.connect(lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("pdf", "ai", x))
                menu.addAction(pdf_act)

                md_icon_file = (
                    "Markdown.svg"
                    if os.path.exists(os.path.join(PROJECT_ROOT, "resources", "icons", "Markdown.svg"))
                    else "File-down.svg"
                )
                md_act = QAction(get_theme_icon(md_icon_file, theme_mode), "دانلود MD", self)
                md_act.triggered.connect(lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("markdown", "ai", x))
                menu.addAction(md_act)

                branch_act = QAction(get_theme_icon("branch.svg", theme_mode), "شاخه جدید", self)
                branch_act.triggered.connect(lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("branch", "ai", x))
                menu.addAction(branch_act)
                
            elif ctx_type == "user":
                copy_act = QAction(get_theme_icon("Copy.svg", theme_mode), "کپی متن", self)
                copy_act.triggered.connect(lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("copy", "user", x))
                menu.addAction(copy_act)

                edit_act = QAction(get_theme_icon("Reprocessing.svg", theme_mode), "ویرایش پیام", self)
                edit_act.triggered.connect(lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("edit", "user", x))
                menu.addAction(edit_act)
                
                resend_act = QAction(get_theme_icon("Reprocessing.svg", theme_mode), "ارسال مجدد", self)
                resend_act.triggered.connect(lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("resend", "user", x))
                menu.addAction(resend_act)
                
        menu.exec(event.globalPos())
        menu.deleteLater()


class ChatWebBridge(WebEngineBridge):
    """
    پل ارتباطی استاندارد میان نمای وب گفتگو و لایه پایتون جهت دریافت درخواست‌های
    ویرایش درون‌خطی پیام کاربر (`editMessage`)، خروجی PDF (`exportPdf`)،
    خروجی مارک‌داون غنی‌شده (`exportMarkdown`) و کپی مطمئن بلوک کد (`copyCode`).
    """
    pass


class ChatWidget(QWidget):
    chat_created = Signal(dict)            
    title_generated = Signal(str, str)     
    color_generated = Signal(str, str)     
    chat_discarded = Signal(str)           # سیگنال اختصاصی اطلاع‌رسانی حذف خودکار گفتگوی خالی و رهاشده
    skill_profile_toggled = Signal(bool)   # سیگنال تغییر وضعیت ارسال نتایج آزمون تعیین سطح به مدل
    memory_sync_requested = Signal(str)    # سیگنال درخواست همگام‌سازی ناهمگام حافظه میان‌چتی برای یک chat_id
    chat_memory_toggled = Signal(bool)     # سیگنال تغییر وضعیت اختصاصی استفاده از حافظه میان‌چتی در گفتگوی فعلی
    edit_message_requested = Signal(int, str)  # سیگنال درخواست ویرایش پیام کاربر و ارسال مجدد: (message_id, new_text)
    export_markdown_requested = Signal(int)    # سیگنال درخواست خروجی مارک‌داون غنی‌شده (.md) برای پیام مشخص‌شده
    export_dir_changed = Signal(str)           # سیگنال اطلاع‌رسانی تغییر پوشه مشترک خروجی‌ها (PDF و Markdown)
    code_copied = Signal()                     # سیگنال اطلاع‌رسانی کپی موفق متن بلوک کد در کلیپ‌بورد سیستم

    # حد نصاب پیام‌های همگام‌نشده چت فعال برای اجرای خودکار ساب‌ایجنت حافظه در پس‌زمینه
    MEMORY_SYNC_MESSAGE_THRESHOLD = 6

    @property
    def current_chat_id(self) -> str:
        """دسترسی یکپارچه به شناسه چت فعال فعلی"""
        if isinstance(self.current_chat, dict):
            return str(self.current_chat.get("id", "") or "")
        return ""

    def get_focus_progress(self):
        return self._focus_progress

    def set_focus_progress(self, val):
        self._focus_progress = val
        self._update_input_margins()

    focusProgress = Property(float, get_focus_progress, set_focus_progress)

    def get_chat_state_progress(self):
        return self._chat_state_progress

    def set_chat_state_progress(self, val):
        self._chat_state_progress = val
        self._update_input_margins()

    chatStateProgress = Property(float, get_chat_state_progress, set_chat_state_progress)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("chatPanel")
        self.setAcceptDrops(True)
        
        self.current_chat = None
        self.pdf_export_dir = None
        
        self._page_loaded = False
        self._pending_render = False
        self._skeleton_loaders = {}
        self._is_generating_ui = False
        # پل ارتباطی یکپارچه ویرایش پیام کاربر، خروجی‌های PDF / Markdown و کپی مطمئن بلوک کد
        self.web_bridge = ChatWebBridge(self)
        self.web_bridge.edit_message_requested.connect(self.edit_message_requested.emit)
        self.web_bridge.export_pdf_requested.connect(self._export_pdf_chromium)
        self.web_bridge.export_markdown_requested.connect(self._request_markdown_export)
        self.web_bridge.code_copied.connect(self._on_code_copied)
        self.web_channel = None
        
        # لیست فایل‌های پیوست آماده ارسال در پیام جاری و کش موقت تصاویر جلسه فعلی برای ارسال به API
        self._pending_attachments: list[ProcessedAttachment] = []
        self._chip_widgets: list[QWidget] = []
        self._session_multimodal_cache: dict[tuple, list[str]] = {}
        self._has_skill_profile: bool = False
        self._global_memory_available: bool = (
            storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
        )
        self._memory_enabled: bool = self._global_memory_available
        self._chat_memory_preference: bool = self._global_memory_available
        
        # =================================================================
        # معماری مدیریت وضعیت چندگانه (Multi-Session State Manager)
        # =================================================================
        self._chat_states = {} 
        self._orphaned_threads = []
        self._bg_jobs = []  # نگهداری مستقیم نمونه‌های QThread پس‌زمینه تا پایان کامل اجرای آن‌ها در سطح C++
        
        self._focus_progress = 0.0
        self.focus_anim = QPropertyAnimation(self, b"focusProgress")
        self.focus_anim.setDuration(250)
        self.focus_anim.setEasingCurve(QEasingCurve.OutCubic)
        
        self._chat_state_progress = 1.0 
        self.state_anim = QPropertyAnimation(self, b"chatStateProgress")
        self.state_anim.setDuration(600)  
        self.state_anim.setEasingCurve(QEasingCurve.InOutCubic)

        ensure_local_assets()
        self._build_ui()
        QTimer.singleShot(1000, self._check_and_request_admin_for_fonts)

    def _get_state(self, chat_id: str) -> dict:
        """بررسی و تولید یک وضعیت پردازشی مجزا برای هر چت به صورت داینامیک"""
        if chat_id not in self._chat_states:
            self._chat_states[chat_id] = {
                'is_processing': False,
                'is_edit_resend': False,
                'regen_idx': -1,
                'regen_mode': 'normal',
                'backup_messages': None,
                'worker': None,
                'thread': None
            }
        return self._chat_states[chat_id]

    def set_plugin_manager(self, plugin_manager) -> None:
        """ثبت رفرنس PluginManager جهت استفاده هماهنگ در جریان گفتگو."""
        self.plugin_manager = plugin_manager

    def _on_code_copied(self) -> None:
        """انتشار سیگنال کپی موفق متن بلوک کد به لایه هماهنگی برنامه."""
        self.code_copied.emit()

    @staticmethod
    def _prepare_webchannel_scripts(resources_dir: str) -> str:
        """
        آماده‌سازی فایل `qwebchannel.js` از منابع داخلی Qt درون `resources/assets/`
        (جهت جلوگیری از محدودیت امنیتی `qrc://` روی صفحات محلی `file://`) و تولید
        اسکریپت مقداردهی `window.ccrBridge` و `window.bridge` برای اتصال مستقیم به پایتون.
        """
        if QWebChannel is None:
            return ""

        script_tag = ""
        try:
            qfile = QFile(":/qtwebchannel/qwebchannel.js")
            if qfile.open(QIODevice.OpenModeFlag.ReadOnly):
                raw_bytes = bytes(qfile.readAll())
                qfile.close()
                if raw_bytes:
                    assets_dir = os.path.join(resources_dir, "assets")
                    os.makedirs(assets_dir, exist_ok=True)
                    target_js = os.path.join(assets_dir, "qwebchannel.js")
                    if not os.path.exists(target_js) or os.path.getsize(target_js) != len(raw_bytes):
                        with open(target_js, "wb") as fp:
                            fp.write(raw_bytes)
                    script_tag = '<script src="assets/qwebchannel.js"></script>'
        except Exception:
            script_tag = ""

        if not script_tag:
            script_tag = '<script src="qrc:///qtwebchannel/qwebchannel.js"></script>'

        init_script = """
    <script>
        (function initCcrWebChannel() {
            function attachBridge() {
                if (typeof QWebChannel === 'undefined' || typeof qt === 'undefined' || !qt.webChannelTransport) {
                    return;
                }
                try {
                    new QWebChannel(qt.webChannelTransport, function(channel) {
                        if (channel && channel.objects) {
                            window.ccrBridge = channel.objects.ccrBridge || channel.objects.bridge || null;
                            window.bridge = window.ccrBridge;
                        }
                    });
                } catch (_) {}
            }
            if (document.readyState === 'loading') {
                document.addEventListener('DOMContentLoaded', attachBridge);
            } else {
                attachBridge();
            }
        })();
    </script>
"""
        return f"    {script_tag}{init_script}"

    def is_chat_processing(self, chat_id: Optional[str] = None) -> bool:
        """بررسی اینکه آیا گفتگوی مشخص‌شده (یا گفتگوی فعال فعلی) در حال دریافت پاسخ از مدل است."""
        target_cid = str(chat_id or self.current_chat_id or "").strip()
        if not target_cid:
            return False
        state = self._chat_states.get(target_cid)
        return bool(state and state.get("is_processing"))

    def set_generating_state(self, is_generating: bool) -> None:
        """
        همگام‌سازی کلاس `body.is-generating` در نمای وب گفتگو جهت مخفی و غیرفعال کردن
        خودکار تمام دکمه‌های مداد ویرایش هنگام تولید پاسخ مدل هوش مصنوعی.
        """
        self._is_generating_ui = bool(is_generating)
        if self._page_loaded and hasattr(self, "web_view"):
            flag_js = "true" if self._is_generating_ui else "false"
            self.web_view.page().runJavaScript(
                f"if(typeof window.setGeneratingState === 'function') window.setGeneratingState({flag_js});"
            )

    def cancel_active_edit(self) -> None:
        """بستن کارت ویرایش درون‌خطی فعال و بازگرداندن حباب پیام اصلی کاربر بدون تغییر."""
        if self._page_loaded and hasattr(self, "web_view"):
            self.web_view.page().runJavaScript(
                "if(typeof window.cancelActiveUserEdit === 'function') window.cancelActiveUserEdit();"
            )

    def _start_inline_edit_by_index(self, idx: int) -> None:
        """باز کردن کارت ویرایش درون‌خطی برای یک پیام کاربر از طریق اندیس آن (منوی راست‌کلیک)."""
        if not self.current_chat or not self._page_loaded:
            return
        chat_id = self.current_chat.get("id", "")
        if self.is_chat_processing(chat_id):
            return
        messages = self.current_chat.get("messages", [])
        if idx < 0 or idx >= len(messages):
            return
        msg = messages[idx]
        if msg.get("role") != "user":
            return
        msg_id = msg.get("id")
        if isinstance(msg_id, int) and msg_id > 0:
            self.web_view.page().runJavaScript(
                f"if(typeof startUserMessageEdit === 'function') startUserMessageEdit(null, {msg_id});"
            )

    def start_response_after_edit(self, updated_chat: dict) -> None:
        """
        به‌روزرسانی فوری نمای گفتگو پس از ویرایش اتمیک یک پیام کاربر در دیتابیس و راه‌اندازی
        خط لوله کامل تولید پاسخ (شامل پروفایل آزمون، حافظه میان‌چتی، هوک‌ها/ابزارهای افزونه‌ها و پیوست‌های حفظ‌شده).
        """
        if not isinstance(updated_chat, dict) or not updated_chat.get("id"):
            return

        chat_id = str(updated_chat["id"])
        state = self._get_state(chat_id)
        if state.get("is_processing"):
            self.cancel_active_edit()
            return

        # پاک‌سازی کش موقت تصاویر فقط برای پیام‌های حذف‌شده پس از پیام ویرایش‌شده (حفظ تصویر خود پیام ویرایش‌شده)
        remaining_count = len(updated_chat.get("messages", []) or [])
        stale_cache_keys = [
            key for key in list(self._session_multimodal_cache.keys())
            if isinstance(key, tuple) and len(key) == 2 and key[0] == chat_id and key[1] >= remaining_count
        ]
        for key in stale_cache_keys:
            self._session_multimodal_cache.pop(key, None)

        self.current_chat = updated_chat
        state["backup_messages"] = None
        state["regen_idx"] = -1
        state["regen_mode"] = "normal"
        state["is_edit_resend"] = True

        self.set_generating_state(True)
        self._render_transcript(is_loading=True)
        self._dispatch_api_request(
            chat_id,
            include_skill_profile=self.is_skill_profile_enabled(),
            include_memory=self.is_chat_memory_enabled(),
        )

    def _has_active_worker_for_chat(self, chat_id: str) -> bool:
        """
        بررسی می‌کند آیا هیچ ورکر یا پردازش فعالی در پس‌زمینه (در _chat_states یا _bg_jobs)
        متصل به شناسه گفتگوی داده شده در حال اجرا هست یا خیر.
        """
        if not chat_id:
            return False

        state = self._chat_states.get(chat_id)
        if state:
            if state.get("is_processing"):
                return True
            main_worker = state.get("worker")
            if main_worker is not None and hasattr(main_worker, "isRunning") and main_worker.isRunning():
                return True

        for job in list(self._bg_jobs):
            try:
                job_cid = getattr(job, "chat_id", None)
                if job_cid == chat_id and hasattr(job, "isRunning") and job.isRunning():
                    return True
            except RuntimeError:
                continue

        return False

    def _cleanup_abandoned_chat(self, old_chat_id: str):
        """
        پاکسازی تأخیری هنگام تغییر زمینه (Lazy Cleanup on Context Switch):
        بررسی می‌کند اگر گفتگوی قبلی در دیتابیس فاقد هرگونه پیام است (مثلاً پس از Rollback خطای API یا لغو درخواست)
        و هیچ ورکر فعالی نیز برای آن در حال اجرا نیست، رکورد خالی را از SQLite حذف کرده و سیگنال chat_discarded صادر می‌کند.
        """
        if not old_chat_id:
            return

        try:
            # لایه دوم محافظتی: اطمینان از عدم وجود پردازش موازی فعال برای این گفتگو
            if self._has_active_worker_for_chat(old_chat_id):
                return

            chat_record = storage.get_chat_by_id(old_chat_id)
            if chat_record is not None:
                messages = chat_record.get("messages", [])
                if not messages:
                    storage.delete_chat(old_chat_id)
                    self._chat_states.pop(old_chat_id, None)
                    self.chat_discarded.emit(old_chat_id)
        except Exception:
            traceback.print_exc()

    @staticmethod
    def _configure_web_engine_font_settings(web_view: QWebEngineView):
        """
        تنظیم مقادیر پیش‌فرض و مثبت برای اندازه فونت در QWebEngineSettings.
        این کار هشدار QFont::setPointSize: Point size <= 0 (-1) که از موتور داخلی کرومیوم صادر می‌شود را حذف می‌کند.
        """
        try:
            settings = web_view.settings()
            settings.setFontSize(QWebEngineSettings.FontSize.DefaultFontSize, 15)
            settings.setFontSize(QWebEngineSettings.FontSize.DefaultFixedFontSize, 13)
            settings.setFontSize(QWebEngineSettings.FontSize.MinimumFontSize, 10)
            settings.setFontSize(QWebEngineSettings.FontSize.MinimumLogicalFontSize, 10)
        except Exception:
            pass

    @staticmethod
    def _get_attach_button_icon(theme_mode: str) -> QIcon:
        """
        بارگذاری آیکون سنجاق (attach.svg) از پوشه resources/icons با رنگ متناسب با تم؛
        در صورتی که فایل attach.svg هنوز ایجاد نشده باشد، یک آیکون برداری سنجاق در حافظه رسم می‌کند.
        """
        icons_dir = os.path.join(PROJECT_ROOT, "resources", "icons")
        svg_path = os.path.join(icons_dir, "attach.svg")
        if os.path.exists(svg_path):
            return get_theme_icon("attach.svg", theme_mode)

        # رسم برداری آیکون سنجاق به عنوان پشتیبان ایمن
        icon_color = QColor("#f1f1f1" if theme_mode == "dark" else "#1f2937")
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = painter.pen()
        pen.setColor(icon_color)
        pen.setWidthF(2.0)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawArc(7, 4, 10, 10, 0 * 16, 180 * 16)
        painter.drawLine(7, 9, 7, 17)
        painter.drawArc(7, 13, 8, 8, 180 * 16, 180 * 16)
        painter.drawLine(15, 17, 15, 9)
        painter.drawArc(9, 7, 6, 6, 0 * 16, 180 * 16)
        painter.drawLine(9, 10, 9, 16)
        painter.end()
        return QIcon(pixmap)

    @staticmethod
    def _get_skill_profile_icon(theme_mode: str, is_checked: bool, accent_hex: str) -> QIcon:
        """
        بارگذاری آیکون کلاه فارغ‌التحصیلی (assessment.svg) هماهنگ با آیکون آزمون در نوار چپ.
        در حالت روشن (checked)، رنگ آیکون با رنگ برجسته (Accent) تم رنگ‌آمیزی می‌شود
        و در حالت خاموش (unchecked)، رنگ خنثی متناسب با تم تاریک/روشن می‌گیرد.
        """
        icons_dir = os.path.join(PROJECT_ROOT, "resources", "icons")
        svg_path = os.path.join(icons_dir, "assessment.svg")

        target_color = accent_hex if is_checked else ("#f1f1f1" if theme_mode == "dark" else "#1f2937")

        if os.path.exists(svg_path):
            pixmap = QIcon(svg_path).pixmap(24, 24)
            if not pixmap.isNull():
                painter = QPainter(pixmap)
                painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
                painter.fillRect(pixmap.rect(), QColor(target_color))
                painter.end()
                return QIcon(pixmap)

        # پشتیبان برداری کلاه فارغ‌التحصیلی در صورت نبود فایل SVG
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = painter.pen()
        pen.setColor(QColor(target_color))
        pen.setWidthF(2.0)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawLine(2, 10, 12, 5)
        painter.drawLine(12, 5, 22, 10)
        painter.drawLine(22, 10, 12, 15)
        painter.drawLine(12, 15, 2, 10)
        painter.drawLine(22, 10, 22, 16)
        painter.drawArc(6, 12, 12, 7, 180 * 16, 180 * 16)
        painter.end()
        return QIcon(pixmap)

    @staticmethod
    def _get_memory_toggle_icon(theme_mode: str, is_checked: bool, is_available: bool, active_hex: str = "#10b981") -> QIcon:
        """
        بارگذاری آیکون مغز/حافظه (memory.svg یا brain.svg در صورت وجود) یا رسم برداری تمیز آن در حافظه
        با ابعاد و ضخامت خط هم‌تراز با آیکون‌های سنجاق و کلاه فارغ‌التحصیلی.
        """
        icons_dir = os.path.join(PROJECT_ROOT, "resources", "icons")

        if not is_available:
            target_color = QColor("#6b7280" if theme_mode == "dark" else "#9ca3af")
            target_color.setAlpha(155)
        elif is_checked:
            target_color = QColor(active_hex)
        else:
            target_color = QColor("#f1f1f1" if theme_mode == "dark" else "#1f2937")

        for candidate in ("memory.svg", "brain.svg"):
            svg_path = os.path.join(icons_dir, candidate)
            if os.path.exists(svg_path):
                pixmap = QIcon(svg_path).pixmap(24, 24)
                if not pixmap.isNull():
                    painter = QPainter(pixmap)
                    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
                    painter.fillRect(pixmap.rect(), target_color)
                    painter.end()
                    return QIcon(pixmap)

        # رسم برداری مینیمال و شفاف آیکون مغز (دو نیم‌کره متقارن + شیارهای عصبی)
        pixmap = QPixmap(24, 24)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = painter.pen()
        pen.setColor(target_color)
        pen.setWidthF(1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)

        # خط میانی جداکننده دو نیم‌کره
        painter.drawLine(12, 5, 12, 19)

        # نیم‌کره چپ
        left_path = QPainterPath()
        left_path.moveTo(12.0, 6.0)
        left_path.cubicTo(10.5, 4.0, 6.8, 4.4, 6.6, 7.6)
        left_path.cubicTo(4.0, 8.2, 3.8, 12.2, 5.8, 13.5)
        left_path.cubicTo(4.6, 15.8, 6.4, 19.2, 9.6, 18.8)
        left_path.cubicTo(10.7, 19.6, 11.7, 19.4, 12.0, 18.6)
        painter.drawPath(left_path)

        # نیم‌کره راست
        right_path = QPainterPath()
        right_path.moveTo(12.0, 6.0)
        right_path.cubicTo(13.5, 4.0, 17.2, 4.4, 17.4, 7.6)
        right_path.cubicTo(20.0, 8.2, 20.2, 12.2, 18.2, 13.5)
        right_path.cubicTo(19.4, 15.8, 17.6, 19.2, 14.4, 18.8)
        right_path.cubicTo(13.3, 19.6, 12.3, 19.4, 12.0, 18.6)
        painter.drawPath(right_path)

        # شیارهای ظریف داخلی نیم‌کره‌ها
        painter.drawArc(7, 8, 4, 4, 30 * 16, 160 * 16)
        painter.drawArc(13, 8, 4, 4, -10 * 16, 160 * 16)
        painter.drawArc(7, 13, 4, 3, 190 * 16, 140 * 16)
        painter.drawArc(13, 13, 4, 3, 210 * 16, 140 * 16)

        painter.end()
        return QIcon(pixmap)

    # =================================================================
    # مدیریت دکمه کنترل ارسال نتایج آزمون تعیین سطح به مدل (Skill Profile Toggle)
    # =================================================================

    def refresh_skill_profile_state(
        self,
        has_profile: Optional[bool] = None,
        enabled: Optional[bool] = None
    ):
        """
        به‌روزرسانی منطقی و ظاهری دکمه ارسال نتایج آزمون بر اساس وجود کارنامه و تنظیم ذخیره‌شده:
        - اگر کارنامه‌ای ثبت نشده باشد، دکمه در حالت خاموش نگه داشته می‌شود.
        - اگر کارنامه موجود باشد، آخرین انتخاب کاربر از کلید `use_skill_profile_in_chat` بازیابی و اعمال می‌گردد.
        """
        if has_profile is None:
            try:
                has_profile = bool(storage.get_skill_profile()) if hasattr(storage, "get_skill_profile") else False
            except Exception:
                has_profile = False

        self._has_skill_profile = bool(has_profile)

        if not hasattr(self, "skill_profile_btn"):
            return

        if not self._has_skill_profile:
            target_checked = False
        elif enabled is not None:
            target_checked = bool(enabled)
        else:
            saved_pref = storage.get_setting("use_skill_profile_in_chat", "").strip()
            if saved_pref == "0":
                target_checked = False
            elif saved_pref == "1":
                target_checked = True
            else:
                # پیش‌فرض در صورت وجود کارنامه و نبود کلید قبلی: روشن ("1")
                target_checked = True

        self.skill_profile_btn.blockSignals(True)
        self.skill_profile_btn.setChecked(target_checked)
        self.skill_profile_btn.blockSignals(False)
        self._update_skill_profile_btn_ui()

    def is_skill_profile_enabled(self) -> bool:
        """برگرداندن وضعیت بولی ارسال نتایج آزمون به مدل (صرفاً در صورت وجود کارنامه و روشن بودن دکمه)."""
        if not self._has_skill_profile or not hasattr(self, "skill_profile_btn"):
            return False
        return bool(self.skill_profile_btn.isChecked())

    # =================================================================
    # مدیریت وضعیت و تریگرهای حافظه بلندمدت میان‌چتی (Cross-Chat Memory)
    # =================================================================

    def is_global_memory_available(self) -> bool:
        """بررسی فعال بودن تنظیم سراسری حافظه میان‌چتی در تنظیمات اصلی برنامه."""
        try:
            if hasattr(storage, "get_memory_enabled"):
                self._global_memory_available = bool(storage.get_memory_enabled())
                self._memory_enabled = self._global_memory_available
        except Exception:
            pass
        return bool(self._global_memory_available)

    def is_chat_memory_enabled(self) -> bool:
        """
        برگرداندن وضعیت بولی نهایی استفاده از حافظه میان‌چتی برای گفتگوی فعلی:
        فقط زمانی True است که هم حافظه در تنظیمات سراسری روشن باشد و هم دکمه درون چت فعال باشد.
        """
        if not self._global_memory_available or not hasattr(self, "memory_toggle_btn"):
            return False
        return bool(self.memory_toggle_btn.isChecked())

    def set_chat_memory_enabled(self, enabled: bool) -> None:
        """
        اعمال وضعیت اختصاصی دکمه حافظه میان‌چتی برای گفتگوی فعلی با مسدودسازی سیگنال‌ها
        (blockSignals) جهت جلوگیری از نوشتن ناخواسته در دیتابیس هنگام تعویض چت یا ایجاد گفتگوی جدید.
        """
        self._chat_memory_preference = bool(enabled)
        if not hasattr(self, "memory_toggle_btn"):
            return

        effective_checked = bool(self._chat_memory_preference) if self._global_memory_available else False
        self.memory_toggle_btn.blockSignals(True)
        self.memory_toggle_btn.setChecked(effective_checked)
        self.memory_toggle_btn.blockSignals(False)
        self._update_memory_toggle_btn_ui()

    def set_global_memory_available(self, enabled: bool) -> None:
        """
        اعمال وضعیت سوییچ سراسری حافظه میان‌چتی (SettingsDrawer) روی دکمه درون کادر ورودی:
        - در حالت خاموش: دکمه درون چت غیرفعال (Disabled) و خاموش قفل شده و Tooltip دلیل آن را اطلاع می‌دهد.
        - در حالت روشن: دکمه آزاد شده و مطابق وضعیت اختصاصی چت فعال (یا پیش‌فرض گفتگوی جدید) تنظیم می‌گردد.
        """
        self._global_memory_available = bool(enabled)
        self._memory_enabled = self._global_memory_available

        if not hasattr(self, "memory_toggle_btn"):
            return

        if not self._global_memory_available:
            self.memory_toggle_btn.blockSignals(True)
            self.memory_toggle_btn.setChecked(False)
            self.memory_toggle_btn.setEnabled(False)
            self.memory_toggle_btn.blockSignals(False)
        else:
            if isinstance(self.current_chat, dict) and self.current_chat.get("id"):
                cid = str(self.current_chat["id"])
                if hasattr(storage, "get_chat_memory_enabled"):
                    target_checked = bool(storage.get_chat_memory_enabled(cid))
                else:
                    target_checked = bool(self.current_chat.get("use_memory", 1))
                self._chat_memory_preference = target_checked
            else:
                # در صفحه گفتگوی جدید، با فعال شدن حافظه سراسری وضعیت دکمه از تنظیم سراسری گرفته می‌شود
                self._chat_memory_preference = True
                target_checked = True

            self.memory_toggle_btn.blockSignals(True)
            self.memory_toggle_btn.setEnabled(True)
            self.memory_toggle_btn.setChecked(target_checked)
            self.memory_toggle_btn.blockSignals(False)

        self._update_memory_toggle_btn_ui()

    def is_memory_enabled(self) -> bool:
        """بررسی وضعیت موثر ارسال حافظه میان‌چتی در گفتگوی فعلی (سازگار با فراخوانی‌های قبلی)."""
        return self.is_chat_memory_enabled()

    def set_memory_enabled(self, enabled: bool) -> None:
        """همگام‌سازی وضعیت سراسری حافظه میان‌چتی هنگام تغییر سوییچ در پنل تنظیمات (سازگار با فراخوانی‌های قبلی)."""
        self.set_global_memory_available(bool(enabled))

    def _on_memory_toggle_btn_clicked(self, checked: bool) -> None:
        """مدیریت کلیک کاربر روی دکمه اختصاصی حافظه میان‌چتی، ذخیره برای چت فعال و انتشار سیگنال."""
        if not self._global_memory_available:
            self.memory_toggle_btn.blockSignals(True)
            self.memory_toggle_btn.setChecked(False)
            self.memory_toggle_btn.blockSignals(False)
            self._update_memory_toggle_btn_ui()
            return

        new_state = bool(checked)
        self._chat_memory_preference = new_state

        if isinstance(self.current_chat, dict) and self.current_chat.get("id"):
            self.current_chat["use_memory"] = 1 if new_state else 0
            if hasattr(storage, "set_chat_memory_enabled"):
                storage.set_chat_memory_enabled(str(self.current_chat["id"]), new_state)

        self._update_memory_toggle_btn_ui()
        self.chat_memory_toggled.emit(new_state)

    def _update_memory_toggle_btn_ui(self) -> None:
        """تنظیم استایل دوحالته (QSS)، آیکون مغز و Tooltip دکمه حافظه میان‌چتی هماهنگ با تم و وضعیت سراسری."""
        if not hasattr(self, "memory_toggle_btn"):
            return

        theme_mode, _ = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")

        emerald_base = "#10b981"
        emerald_hover = "#34d399"
        emerald_rgb = "16, 185, 129"

        is_avail = bool(self._global_memory_available)
        is_on = is_avail and bool(self.memory_toggle_btn.isChecked())

        if not is_avail:
            self.memory_toggle_btn.setEnabled(False)
            self.memory_toggle_btn.setCursor(Qt.ArrowCursor)
            self.memory_toggle_btn.setToolTip(
                "حافظه میان‌چتی در تنظیمات اصلی خاموش است؛ برای استفاده، ابتدا آن را از تنظیمات فعال کنید."
            )
            self.memory_toggle_btn.setStyleSheet(f"""
                QPushButton#memoryToggleBtn {{
                    background-color: rgba({text_rgb}, 0.03);
                    border: 1px solid rgba({text_rgb}, 0.08);
                    border-radius: 8px;
                    padding: 4px;
                }}
            """)
        elif is_on:
            self.memory_toggle_btn.setEnabled(True)
            self.memory_toggle_btn.setCursor(Qt.PointingHandCursor)
            self.memory_toggle_btn.setToolTip("استفاده از حافظه میان‌چتی در این گفتگو: روشن")
            self.memory_toggle_btn.setStyleSheet(f"""
                QPushButton#memoryToggleBtn {{
                    background-color: rgba({emerald_rgb}, 0.20);
                    border: 1.5px solid {emerald_base};
                    border-radius: 8px;
                    padding: 4px;
                }}
                QPushButton#memoryToggleBtn:hover {{
                    background-color: rgba({emerald_rgb}, 0.30);
                    border: 1.5px solid {emerald_hover};
                }}
                QPushButton#memoryToggleBtn:pressed {{
                    background-color: {emerald_base};
                }}
            """)
        else:
            self.memory_toggle_btn.setEnabled(True)
            self.memory_toggle_btn.setCursor(Qt.PointingHandCursor)
            self.memory_toggle_btn.setToolTip("استفاده از حافظه میان‌چتی در این گفتگو: خاموش")
            self.memory_toggle_btn.setStyleSheet(f"""
                QPushButton#memoryToggleBtn {{
                    background-color: rgba({text_rgb}, 0.06);
                    border: 1px solid rgba({text_rgb}, 0.14);
                    border-radius: 8px;
                    padding: 4px;
                }}
                QPushButton#memoryToggleBtn:hover {{
                    background-color: rgba({text_rgb}, 0.12);
                    border: 1px solid {emerald_base};
                }}
                QPushButton#memoryToggleBtn:pressed {{
                    background-color: rgba({emerald_rgb}, 0.22);
                }}
            """)

        self.memory_toggle_btn.setIcon(
            self._get_memory_toggle_icon(theme_mode, is_on, is_avail, emerald_base)
        )

    def _maybe_request_memory_sync(self, chat_id: str, min_unsynced: int = 1) -> None:
        """
        بررسی غیرمسدودکننده شرایط همگام‌سازی حافظه میان‌چتی و ارسال سیگنال به MainWindow:
        - فقط هنگام فعال بودن حافظه میان‌چتی در تنظیمات سراسری (`memory_enabled`) اجرا می‌شود.
        - در صورت در حال پردازش بودن پاسخ اصلی این چت، همگام‌سازی به پس از پایان پاسخ موکول می‌شود.
        - صرفاً اگر تعداد پیام‌های همگام‌نشده چت به حداقل مشخص‌شده (`min_unsynced`) رسیده باشد،
          سیگنال `memory_sync_requested(chat_id)` صادر می‌گردد.
        """
        if not chat_id or not self.is_global_memory_available():
            return

        try:
            state = self._chat_states.get(chat_id)
            if state and state.get("is_processing"):
                return

            if hasattr(storage, "get_unsynced_message_count"):
                unsynced_count = storage.get_unsynced_message_count(chat_id)
            else:
                unsynced_count = 0

            if unsynced_count >= max(1, int(min_unsynced)):
                self.memory_sync_requested.emit(chat_id)
        except Exception:
            traceback.print_exc()

    def _show_no_profile_notice(self):
        """نمایش پیام کوتاه (Toast یا Tooltip) در صورت کلیک کاربر پیش از ثبت اولین نتیجه آزمون."""
        notice_text = "هنوز نتیجه آزمونی ثبت نشده است؛ ابتدا در آزمون تعیین سطح شرکت کنید"
        try:
            win = self.window()
            if win is not None and hasattr(win, "toast") and win.toast is not None:
                win.toast.show_message(notice_text)
        except Exception:
            pass

        if hasattr(self, "skill_profile_btn"):
            global_pos = self.skill_profile_btn.mapToGlobal(self.skill_profile_btn.rect().topRight())
            QToolTip.showText(global_pos, notice_text, self.skill_profile_btn)

    def _on_skill_profile_btn_clicked(self, checked: bool):
        """مدیریت کلیک روی دکمه دوحالته ارسال نتایج آزمون و ذخیره ماندگار انتخاب در SQLite."""
        # بررسی مجدد دیتابیس در صورتی که کاربر به‌تازگی آزمونی را تکمیل کرده باشد
        if not self._has_skill_profile:
            try:
                if hasattr(storage, "get_skill_profile") and storage.get_skill_profile():
                    self._has_skill_profile = True
            except Exception:
                pass

        if not self._has_skill_profile:
            # جلوگیری از روشن شدن کاذب دکمه در نبود کارنامه و نمایش پیام راهنما
            self.skill_profile_btn.blockSignals(True)
            self.skill_profile_btn.setChecked(False)
            self.skill_profile_btn.blockSignals(False)
            self._update_skill_profile_btn_ui()
            self._show_no_profile_notice()
            return

        new_state = bool(checked)
        storage.set_setting("use_skill_profile_in_chat", "1" if new_state else "0")
        self._update_skill_profile_btn_ui()
        self.skill_profile_toggled.emit(new_state)

    def _update_skill_profile_btn_ui(self):
        """تنظیم استایل QSS، رنگ آیکون و راهنمای متنی (Tooltip) دکمه بر اساس حالت روشن/خاموش و تم فعال."""
        if not hasattr(self, "skill_profile_btn"):
            return

        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")
        accent_rgb = ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59")

        is_on = self.is_skill_profile_enabled()

        if is_on:
            self.skill_profile_btn.setToolTip(
                "ارسال نتایج آزمون به مدل: روشن (شخصی‌سازی پاسخ بر اساس سطح شما)"
            )
            self.skill_profile_btn.setStyleSheet(f"""
                QPushButton#skillProfileBtn {{
                    background-color: rgba({accent_rgb}, 0.20);
                    border: 1.5px solid {ac['base']};
                    border-radius: 8px;
                    padding: 4px;
                }}
                QPushButton#skillProfileBtn:hover {{
                    background-color: rgba({accent_rgb}, 0.30);
                    border: 1.5px solid {ac['hover']};
                }}
                QPushButton#skillProfileBtn:pressed {{
                    background-color: {ac['base']};
                }}
            """)
        else:
            if not self._has_skill_profile:
                self.skill_profile_btn.setToolTip(
                    "ارسال نتایج آزمون به مدل: خاموش (هنوز نتیجه آزمونی ثبت نشده است)"
                )
            else:
                self.skill_profile_btn.setToolTip("ارسال نتایج آزمون به مدل: خاموش")

            self.skill_profile_btn.setStyleSheet(f"""
                QPushButton#skillProfileBtn {{
                    background-color: rgba({text_rgb}, 0.06);
                    border: 1px solid rgba({text_rgb}, 0.14);
                    border-radius: 8px;
                    padding: 4px;
                }}
                QPushButton#skillProfileBtn:hover {{
                    background-color: rgba({text_rgb}, 0.12);
                    border: 1px solid {ac['base']};
                }}
                QPushButton#skillProfileBtn:pressed {{
                    background-color: rgba({accent_rgb}, 0.22);
                }}
            """)

        self.skill_profile_btn.setIcon(
            self._get_skill_profile_icon(theme_mode, is_on, ac["base"])
        )

    # =================================================================
    # مدیریت فایل‌های پیوست (Attachment Bar, File Dialog, Drag & Drop, Ctrl+V)
    # =================================================================

    def _on_attach_button_clicked(self):
        """باز کردن پنجره انتخاب چندگانه فایل (QFileDialog) هنگام کلیک روی دکمه سنجاق."""
        if len(self._pending_attachments) >= MAX_ATTACHMENTS_PER_MESSAGE:
            QMessageBox.warning(
                self,
                "محدودیت تعداد فایل",
                f"حداکثر {MAX_ATTACHMENTS_PER_MESSAGE} فایل را می‌توانید به صورت همزمان در یک پیام پیوست کنید."
            )
            return

        file_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "انتخاب فایل برای پیوست به پیام",
            "",
            get_file_dialog_filter()
        )
        if file_paths:
            self._add_files_from_paths(file_paths)

    def _add_files_from_paths(self, file_paths: list):
        """پردازش و افزودن لیستی از مسیر فایل‌ها به نوار پیش‌نمایش بالای کادر ورودی."""
        if not file_paths:
            return

        errors = []
        added_any = False

        for path in file_paths:
            if len(self._pending_attachments) >= MAX_ATTACHMENTS_PER_MESSAGE:
                errors.append(f"سقف مجاز ({MAX_ATTACHMENTS_PER_MESSAGE} فایل همزمان) تکمیل شد.")
                break

            # جلوگیری از افزودن فایل تکراری از یک مسیر یکسان
            norm_path = os.path.normcase(os.path.abspath(path))
            if any(
                att.filepath not in ("", "<clipboard>") and os.path.normcase(os.path.abspath(att.filepath)) == norm_path
                for att in self._pending_attachments
            ):
                continue

            processed, err_msg = process_file_attachment(path, len(self._pending_attachments))
            if processed is not None:
                self._pending_attachments.append(processed)
                added_any = True
            elif err_msg:
                errors.append(err_msg)

        if added_any:
            self._refresh_attachment_preview_bar()
            self.desc_text.setFocus()

        if errors:
            QMessageBox.warning(self, "خطا در افزودن فایل", "\n\n".join(errors))

    def _handle_clipboard_image_paste(self) -> bool:
        """
        بررسی کلیپ‌بورد هنگام فشردن Ctrl+V در کادر متن؛
        اگر تصویر یا اسکرین‌شات یا فایل کپی‌شده در کلیپ‌بورد باشد، آن را به عنوان پیوست اضافه می‌کند.
        """
        clipboard = QApplication.clipboard()
        mime_data = clipboard.mimeData()
        if not mime_data:
            return False

        # ۱. اگر فایل(هایی) از ویندوز اکسپلورر کپی شده باشند
        if mime_data.hasUrls():
            local_files = [u.toLocalFile() for u in mime_data.urls() if u.isLocalFile()]
            if local_files:
                self._add_files_from_paths(local_files)
                return True

        # ۲. اگر تصویر یا اسکرین‌شات مستقیماً در کلیپ‌بورد باشد
        if mime_data.hasImage():
            qimage = clipboard.image()
            if not qimage.isNull():
                shot_num = sum(1 for a in self._pending_attachments if a.filepath == "<clipboard>") + 1
                processed, err_msg = process_qimage_attachment(
                    qimage,
                    custom_name=f"screenshot_{shot_num}.png",
                    current_attachments_count=len(self._pending_attachments)
                )
                if processed is not None:
                    self._pending_attachments.append(processed)
                    self._refresh_attachment_preview_bar()
                    return True
                elif err_msg:
                    QMessageBox.warning(self, "محدودیت پیوست تصویر", err_msg)
                    return True

        return False

    def _remove_pending_attachment(self, attachment_id: str):
        """حذف یک فایل از لیست پیوست‌های آماده ارسال بر اساس شناسه."""
        self._pending_attachments = [a for a in self._pending_attachments if a.id != attachment_id]
        self._refresh_attachment_preview_bar()

    def _clear_pending_attachments(self):
        """پاکسازی کامل لیست فایل‌های آماده ارسال و بستن نوار پیش‌نمایش."""
        self._pending_attachments.clear()
        self._refresh_attachment_preview_bar()

    def _refresh_attachment_preview_bar(self):
        """بازسازی چیپ‌های شیشه‌ای در نوار پیش‌نمایش بالای کادر تایپ (Input Attachment Bar)."""
        if not hasattr(self, "attachment_chips_layout"):
            return

        # پاکسازی ویجت‌های قبلی
        for w in self._chip_widgets:
            self.attachment_chips_layout.removeWidget(w)
            w.deleteLater()
        self._chip_widgets.clear()

        if not self._pending_attachments:
            self.attachment_scroll_area.hide()
            self._adjust_input_height()
            return

        chip_cls = getattr(ui_widgets, "AttachmentChipWidget", _FallbackAttachmentChipWidget)
        for att in self._pending_attachments:
            try:
                chip = chip_cls(att, self.attachment_chips_container)
            except TypeError:
                chip = _FallbackAttachmentChipWidget(att, self.attachment_chips_container)
            if hasattr(chip, "remove_requested"):
                chip.remove_requested.connect(self._remove_pending_attachment)
            self.attachment_chips_layout.insertWidget(self.attachment_chips_layout.count() - 1, chip)
            self._chip_widgets.append(chip)

        self.attachment_scroll_area.show()
        self._adjust_input_height()

    def dragEnterEvent(self, event):
        if event.mimeData() and event.mimeData().hasUrls():
            if any(u.isLocalFile() for u in event.mimeData().urls()):
                event.acceptProposedAction()
                return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData() and event.mimeData().hasUrls():
            if any(u.isLocalFile() for u in event.mimeData().urls()):
                event.acceptProposedAction()
                return
        super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData() and event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self._add_files_from_paths(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    @staticmethod
    def _build_in_chat_attachments_html(attachments_meta: list) -> str:
        """
        ساخت کدهای HTML برای کارت‌های فایل داخل حباب پیام کاربر در محیط وب (In-Chat File Badges).
        این کارت‌ها در بالای حباب پیام کاربر با استایل شیشه‌ای و مینیمال رندر می‌شوند.
        """
        if not attachments_meta or not isinstance(attachments_meta, list):
            return ""

        cards_html = []
        for att in attachments_meta:
            if not isinstance(att, dict):
                continue
            name = html.escape(str(att.get("name", "file")))
            short_name = html.escape(shorten_filename(str(att.get("name", "file")), 26))
            size_label = html.escape(str(att.get("size_label", "")))
            category = str(att.get("category", "code")).lower()
            ext = str(att.get("extension", "")).lstrip(".").upper() or "FILE"
            thumb = str(att.get("thumbnail", ""))
            pages = att.get("page_count", 0)

            meta_parts = [p for p in [ext, (f"{pages} صفحه" if pages else ""), size_label] if p]
            meta_text = " • ".join(meta_parts)

            if category == "image" and thumb.startswith("data:image/"):
                safe_thumb = html.escape(thumb, quote=True)
                visual_el = f'<img src="{safe_thumb}" class="msg-attachment-thumb" alt="{name}">'
            else:
                icon_char = "📕" if category == "pdf" else ("🖼️" if category == "image" else "📄")
                visual_el = f'<span class="msg-attachment-icon">{icon_char}</span>'

            cards_html.append(
                f'<div class="msg-attachment-badge" title="{name}">'
                f'{visual_el}'
                f'<div class="msg-attachment-info">'
                f'<span class="msg-attachment-name">{short_name}</span>'
                f'<span class="msg-attachment-meta">{meta_text}</span>'
                f'</div>'
                f'</div>'
            )

        if not cards_html:
            return ""
        return f'<div class="msg-attachments-row">{"".join(cards_html)}</div>'

    @staticmethod
    def _build_docs_html(docs: list, idx: int = None) -> str:
        """متد کمکی متمرکز برای تولید HTML کارت‌های مستندات (جلوگیری از تکرار کد در رندر چت و خروجی PDF)."""
        if not docs:
            return ""
        id_attr = f' id="docs-container-{idx}"' if idx is not None else ""
        docs_html = f'<div class="docs-container"{id_attr}><div class="docs-header">📚 مستندات پیشنهادی برای مطالعه بیشتر:</div>'
        for doc in docs:
            if isinstance(doc, dict) and not doc.get("error"):
                safe_href = html.escape(str(doc.get("href", "#")), quote=True)
                safe_title = html.escape(str(doc.get("title", "")))
                safe_body = html.escape(str(doc.get("body", "")))
                docs_html += (
                    f'<a href="{safe_href}" class="doc-card">'
                    f'<div class="doc-title">{safe_title}</div>'
                    f'<div class="doc-body">{safe_body}</div>'
                    f'<div class="doc-link">{safe_href}</div>'
                    f'</a>'
                )
        docs_html += '</div>'
        return docs_html

    # =================================================================
    # پارسر و استخراج‌کننده یکپارچه ۹ کامپوننت تعاملی و تحلیلی
    # =================================================================

    @staticmethod
    def _safe_parse_json_block(raw_str: str) -> dict:
        """تبدیل ایمن رشته JSON درون تگ‌های تحلیلی به دیکشنری پایتون با تحمل خطاهای سینتکسی رایج."""
        if not raw_str or not str(raw_str).strip():
            return {}
        cleaned = str(raw_str).strip()
        # حذف بک‌تیک‌های احتمالی اگر مدل داخل تگ XML بلوک کد گذاشته باشد
        cleaned = re.sub(r"^\x60{3}(?:json)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\x60{3}\s*$", "", cleaned)
        cleaned = cleaned.strip()

        for candidate in (cleaned, re.sub(r",\s*([\]}])", r"\1", cleaned)):
            try:
                parsed = json.loads(candidate, strict=False)
                if isinstance(parsed, dict):
                    return parsed
                if isinstance(parsed, list):
                    return {"items": parsed}
            except Exception:
                pass

        start_i = cleaned.find("{")
        end_i = cleaned.rfind("}")
        if start_i != -1 and end_i != -1 and end_i > start_i:
            sub = re.sub(r",\s*([\]}])", r"\1", cleaned[start_i:end_i + 1])
            try:
                parsed = json.loads(sub, strict=False)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
        return {}

    def _parse_all_interactive_blocks(self, raw_text: str) -> tuple:
        """
        استخراج همزمان تگ‌های تحلیلی جدید (<architecture-tree>, <benchmark-chart>, <radar-chart>,
        <tradeoff-matrix>, <code-scorecard>) و بلوک‌های ```gen-ui از متن پیام.
        خروجی: (متن مارک‌داون تمیز, دیکشنری کامل ui_data)
        """
        if not raw_text:
            return "", {}

        working_text = str(raw_text)
        combined_ui = {}

        # ۱. استخراج ۵ تگ نشانه‌گذاری تحلیلی اختصاصی (<architecture-tree> و ...)
        for key_name, pattern in _ANALYTICAL_TAG_SPECS:
            for match in pattern.finditer(working_text):
                parsed_obj = self._safe_parse_json_block(match.group(1))
                if parsed_obj:
                    combined_ui[key_name] = parsed_obj
            working_text = pattern.sub("", working_text)

        # پاکسازی تگ‌های بازمانده یا ناقص احتمالی در انتهای پیام
        working_text = re.sub(
            r"<(?:architecture-tree|benchmark-chart|radar-chart|tradeoff-matrix|code-scorecard)>.*$",
            "",
            working_text,
            flags=re.DOTALL | re.IGNORECASE
        )

        # ۲. استخراج بلوک‌های ```gen-ui با بررسی مستقیم JSON برای حفظ هر ۵ کلید تحلیلی در صورت قرارگیری داخل gen-ui
        for match in _INLINE_GEN_UI_FENCE_RE.finditer(working_text):
            raw_json_dict = self._safe_parse_json_block(match.group(1))
            if isinstance(raw_json_dict, dict):
                for analytic_key in ("architecture_tree", "benchmark_chart", "radar_chart", "tradeoff_matrix", "code_scorecard"):
                    alt_key = analytic_key.replace("_", "-")
                    val = raw_json_dict.get(analytic_key) or raw_json_dict.get(alt_key)
                    if isinstance(val, dict) and analytic_key not in combined_ui:
                        combined_ui[analytic_key] = val

        # ۳. فراخوانی پارسر اصلی core.api_client برای استخراج و نرمال‌سازی ۴ کامپوننت پایه (cards, checklist, forms, chips)
        clean_markdown = working_text
        if hasattr(api_client, "parse_generative_ui"):
            try:
                clean_markdown, base_ui = api_client.parse_generative_ui(working_text)
                if isinstance(base_ui, dict):
                    for k, v in base_ui.items():
                        if v and k not in combined_ui:
                            combined_ui[k] = v
            except Exception:
                clean_markdown = working_text.strip()

        return clean_markdown.strip(), combined_ui

    def _extract_and_render_message_content(self, msg: dict, idx: int, include_chips: bool = True) -> str:
        """
        تفکیک تگ‌های رابط تعاملی و تحلیلی از متن اصلی پیام و تبدیل آن‌ها به HTML تعاملی.
        در پیام‌های کاربر، تگ‌های داخلی <attached_file ...> از متن نمایشی حباب حذف می‌شوند تا فقط کارت‌های پیوست نمایش داده شوند.
        """
        raw_content = str(msg.get("content", "") or "")

        if msg.get("role") == "user":
            display_user_text = strip_attached_file_tags_for_display(raw_content)
            try:
                parsed_user_html = markdown.markdown(
                    display_user_text,
                    extensions=['fenced_code', 'tables', 'nl2br', 'sane_lists']
                )
            except Exception:
                parsed_user_html = f"<p>{html.escape(display_user_text)}</p>"
            return parsed_user_html

        saved_ui_data = msg.get("ui_data", {})
        if not isinstance(saved_ui_data, dict):
            saved_ui_data = {}

        clean_markdown, newly_extracted_ui = self._parse_all_interactive_blocks(raw_content)

        # ادغام داده‌های ذخیره شده قبلی با داده‌های استخراج شده
        ui_data = dict(newly_extracted_ui)
        for k, v in saved_ui_data.items():
            if v:
                ui_data[k] = v

        try:
            parsed_html = markdown.markdown(
                clean_markdown,
                extensions=['fenced_code', 'tables', 'nl2br', 'sane_lists']
            )
        except Exception:
            parsed_html = f"<p>{html.escape(clean_markdown)}</p>"

        ui_state = msg.get("ui_state", {})
        gen_ui_html = self._build_generative_ui_html(idx, ui_data, ui_state, include_chips=include_chips)
        return parsed_html + gen_ui_html

    # =================================================================
    # متدهای سازنده HTML برای ۵ کامپوننت تحلیلی و بصری جدید
    # =================================================================

    @staticmethod
    def _get_file_extension_badge(filename: str) -> tuple:
        """تعیین رنگ و برچسب آیکون فایل بر اساس پسوند برای درخت معماری پروژه."""
        ext = os.path.splitext(str(filename).lower())[1].lstrip(".")
        ext_map = {
            "py": ("#3b82f6", "PY"),
            "js": ("#eab308", "JS"),
            "ts": ("#2563eb", "TS"),
            "rs": ("#f97316", "RS"),
            "c": ("#06b6d4", "C"),
            "cpp": ("#0284c7", "C++"),
            "h": ("#0891b2", "H"),
            "hpp": ("#0891b2", "HPP"),
            "java": ("#ef4444", "JV"),
            "html": ("#f97316", "HTML"),
            "css": ("#8b5cf6", "CSS"),
            "json": ("#10b981", "JSON"),
            "toml": ("#14b8a6", "TOML"),
            "yaml": ("#14b8a6", "YML"),
            "yml": ("#14b8a6", "YML"),
            "sql": ("#ec4899", "SQL"),
            "md": ("#9a9aa5", "MD"),
            "sh": ("#22c55e", "SH"),
        }
        return ext_map.get(ext, ("#9a9aa5", (ext[:3].upper() if ext else "FILE")))

    def _build_architecture_tree_html(self, idx: int, tree_data: dict) -> str:
        """
        ۱. ساخت HTML درخت بصری و تعاملی معماری پروژه (.tree-card)
        با قابلیت باز/بسته کردن پوشه‌ها، نمایش وظیفه فایل در هاور و کپی سریع مسیر یا کل ساختار.
        """
        if not isinstance(tree_data, dict):
            return ""

        root_node = tree_data.get("root") if isinstance(tree_data.get("root"), dict) else tree_data
        card_title = html.escape(str(tree_data.get("title", "🏗️ معماری و ساختار دایرکتوری پروژه")))

        ascii_lines = []

        def _build_ascii(node: dict, prefix: str = "", is_last: bool = True, is_root: bool = False):
            name = str(node.get("name", "project"))
            node_type = str(node.get("type", "folder" if "children" in node else "file")).lower()
            if is_root:
                ascii_lines.append(f"{name}/")
            else:
                connector = "└── " if is_last else "├── "
                suffix = "/" if node_type in ("folder", "dir", "directory") else ""
                ascii_lines.append(f"{prefix}{connector}{name}{suffix}")

            children = node.get("children", [])
            if isinstance(children, list) and children:
                next_prefix = "" if is_root else (prefix + ("    " if is_last else "│   "))
                for i, child in enumerate(children):
                    if isinstance(child, dict):
                        _build_ascii(child, next_prefix, i == len(children) - 1, False)

        _build_ascii(root_node, is_root=True)
        full_ascii_tree = "\n".join(ascii_lines)
        js_full_ascii = html.escape(json.dumps(full_ascii_tree, ensure_ascii=False), quote=True)

        def _render_node_html(node: dict, current_path: str = "", depth: int = 0) -> str:
            name = str(node.get("name", "item")).strip()
            safe_name = html.escape(name)
            children = node.get("children", [])
            has_children = isinstance(children, list) and len(children) > 0
            node_type = str(node.get("type", "folder" if has_children else "file")).lower()
            is_folder = node_type in ("folder", "dir", "directory") or has_children

            node_path = f"{current_path}/{name}" if current_path else name
            desc = str(node.get("description", node.get("role", node.get("desc", "")))).strip()
            safe_desc = html.escape(desc, quote=True)
            tooltip_attr = f' data-tooltip="{safe_desc}" title="{safe_desc}"' if safe_desc else ''
            js_path = html.escape(json.dumps(node_path, ensure_ascii=False), quote=True)

            if is_folder:
                folder_svg = (
                    '<svg class="tree-folder-icon" viewBox="0 0 24 24" width="16" height="16" fill="none" '
                    'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                    '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>'
                )
                children_html = "".join(
                    _render_node_html(ch, node_path, depth + 1)
                    for ch in children if isinstance(ch, dict)
                )
                desc_badge = f'<span class="tree-item-desc">{html.escape(desc)}</span>' if desc else ''
                return (
                    f'<div class="tree-node folder-node expanded">'
                    f'<div class="tree-item-row"{tooltip_attr} onclick="toggleTreeFolder(this)">'
                    f'<span class="tree-caret">▾</span>'
                    f'{folder_svg}'
                    f'<span class="tree-item-name folder-name">{safe_name}/</span>'
                    f'{desc_badge}'
                    f'<button type="button" class="tree-path-copy-btn" '
                    f'onclick="event.stopPropagation(); copyArchitectureText({idx}, {js_path}, this)">کپی مسیر</button>'
                    f'</div>'
                    f'<div class="tree-children">{children_html}</div>'
                    f'</div>'
                )
            else:
                ext_color, ext_label = self._get_file_extension_badge(name)
                file_svg = (
                    f'<span class="tree-file-badge" style="color:{ext_color}; border-color:{ext_color}44; '
                    f'background:{ext_color}18;">{html.escape(ext_label)}</span>'
                )
                desc_badge = f'<span class="tree-item-desc">{html.escape(desc)}</span>' if desc else ''
                return (
                    f'<div class="tree-node file-node">'
                    f'<div class="tree-item-row"{tooltip_attr}>'
                    f'<span class="tree-caret-placeholder"></span>'
                    f'{file_svg}'
                    f'<span class="tree-item-name file-name">{safe_name}</span>'
                    f'{desc_badge}'
                    f'<button type="button" class="tree-path-copy-btn" '
                    f'onclick="event.stopPropagation(); copyArchitectureText({idx}, {js_path}, this)">کپی مسیر</button>'
                    f'</div>'
                    f'</div>'
                )

        tree_body_html = _render_node_html(root_node)
        return (
            f'<div class="copilot-card tree-card">'
            f'<div class="copilot-card-header tree-card-header">'
            f'<div class="copilot-card-title-group">'
            f'<span class="copilot-card-icon">🗂️</span>'
            f'<span>{card_title}</span>'
            f'</div>'
            f'<button type="button" class="action-chip tree-copy-all-btn" '
            f'onclick="copyArchitectureText({idx}, {js_full_ascii}, this)">📋 کپی ساختار</button>'
            f'</div>'
            f'<div class="tree-canvas-container" dir="ltr">{tree_body_html}</div>'
            f'</div>'
        )

    def _build_benchmark_chart_html(self, idx: int, bench_data: dict, for_pdf: bool = False) -> str:
        """
        ۲. ساخت HTML نمودار میله‌ای مقایسه کارایی (Performance Benchmark Bar Chart)
        همراه با تنظیمات Chart.js و میله‌های گرادیانت مجهز به Tooltip شناور.
        """
        if not isinstance(bench_data, dict):
            return ""

        title = html.escape(str(bench_data.get("title", "⚡ مقایسه بنچمارک و کارایی")))
        metric = html.escape(str(bench_data.get("metric", bench_data.get("unit", "ms"))))
        items = bench_data.get("items", bench_data.get("data", []))

        # پشتیبانی از فرمت labels + values در صورت ارسال توسط مدل
        if not items and isinstance(bench_data.get("labels"), list) and isinstance(bench_data.get("values"), list):
            items = [
                {"label": str(lbl), "value": val}
                for lbl, val in zip(bench_data["labels"], bench_data["values"])
            ]

        if not isinstance(items, list) or not items:
            return ""

        parsed_items = []
        max_val = 0.0
        for it in items:
            if not isinstance(it, dict):
                continue
            lbl = str(it.get("label", it.get("name", "Option")))
            try:
                val = float(it.get("value", it.get("score", 0)))
            except (ValueError, TypeError):
                val = 0.0
            note = str(it.get("tooltip", it.get("note", it.get("description", ""))))
            max_val = max(max_val, val)
            parsed_items.append({"label": lbl, "value": val, "note": note})

        if not parsed_items:
            return ""

        # ساخت ردیف‌های بصری با میله‌های افقی گرد (هم به عنوان نمایشگر فوری/PDF و هم مکمل بوم Chart.js)
        bars_html = []
        for item in parsed_items:
            pct = int(round((item["value"] / max_val) * 100)) if max_val > 0 else 0
            pct = max(6, min(100, pct))
            safe_lbl = html.escape(item["label"])
            val_str = f'{item["value"]:g} {metric}'.strip()
            tooltip_text = item["note"] if item["note"] else f'{item["label"]}: {val_str}'
            safe_tooltip = html.escape(tooltip_text, quote=True)

            bars_html.append(
                f'<div class="benchmark-row" data-tooltip="{safe_tooltip}" title="{safe_tooltip}">'
                f'<div class="benchmark-row-meta">'
                f'<span class="benchmark-label">{safe_lbl}</span>'
                f'<span class="benchmark-val">{html.escape(val_str)}</span>'
                f'</div>'
                f'<div class="benchmark-track">'
                f'<div class="benchmark-fill" style="width: {pct}%;"></div>'
                f'</div>'
                f'</div>'
            )

        canvas_id = f"bench-canvas-{idx}"
        chart_config_json = html.escape(
            json.dumps({"metric": metric, "items": parsed_items}, ensure_ascii=False),
            quote=True
        )
        canvas_block = (
            f'<div class="chart-canvas-wrap" style="height: {max(160, len(parsed_items) * 44)}px;">'
            f'<canvas id="{canvas_id}" class="ccr-chart-canvas" data-chart-type="benchmark" '
            f'data-chart-config="{chart_config_json}"></canvas>'
            f'</div>'
        ) if not for_pdf else ""

        fallback_cls = " benchmark-Dom-fallback" if not for_pdf else ""
        return (
            f'<div class="copilot-card benchmark-card">'
            f'<div class="copilot-card-header">'
            f'<div class="copilot-card-title-group">'
            f'<span class="copilot-card-icon">📊</span>'
            f'<span>{title}</span>'
            f'</div>'
            f'<span class="copilot-badge">{metric}</span>'
            f'</div>'
            f'{canvas_block}'
            f'<div class="benchmark-bars-list{fallback_cls}">{"".join(bars_html)}</div>'
            f'</div>'
        )

    def _build_radar_chart_html(self, idx: int, radar_data: dict, for_pdf: bool = False) -> str:
        """
        ۳. ساخت HTML نمودار رادار امنیت و پایداری (Security & Resilience Radar Chart)
        بر پایه ۵ شاخص استاندارد: امنیت، تست‌پذیری، پایداری، سهولت توسعه و مقیاس‌پذیری.
        """
        if not isinstance(radar_data, dict):
            return ""

        title = html.escape(str(radar_data.get("title", "🛡️ نمودار رادار امنیت و پایداری معماری")))
        default_axes = ["امنیت", "تست‌پذیری", "پایداری", "سهولت توسعه", "مقیاس‌پذیری"]
        labels = radar_data.get("labels", radar_data.get("axes", default_axes))
        if not isinstance(labels, list) or len(labels) < 3:
            labels = default_axes

        datasets = radar_data.get("datasets", [])
        if not isinstance(datasets, list) or not datasets:
            # پشتیبانی از کلیدهای recommended / alternative مستقیم
            rec = radar_data.get("recommended")
            alt = radar_data.get("competitor", radar_data.get("alternative"))
            datasets = []
            if isinstance(rec, dict):
                datasets.append({
                    "label": rec.get("label", "رویکرد پیشنهادی"),
                    "data": rec.get("data", rec.get("scores", [85, 80, 90, 75, 85])),
                    "role": "recommended"
                })
            if isinstance(alt, dict):
                datasets.append({
                    "label": alt.get("label", "رویکرد جایگزین"),
                    "data": alt.get("data", alt.get("scores", [65, 70, 68, 80, 60])),
                    "role": "competitor"
                })

        if not datasets:
            return ""

        normalized_datasets = []
        for d_i, ds in enumerate(datasets[:2]):
            if not isinstance(ds, dict):
                continue
            ds_label = str(ds.get("label", "رویکرد پیشنهادی" if d_i == 0 else "رویکرد رقیب"))
            raw_vals = ds.get("data", ds.get("scores", []))
            vals = []
            if isinstance(raw_vals, list):
                for v in raw_vals[:len(labels)]:
                    try:
                        vals.append(float(v))
                    except (ValueError, TypeError):
                        vals.append(50.0)
            while len(vals) < len(labels):
                vals.append(70.0)
            normalized_datasets.append({
                "label": ds_label,
                "data": vals,
                "role": "recommended" if d_i == 0 else "competitor"
            })

        if not normalized_datasets:
            return ""

        # جدول خلاصه امتیازهای چندبعدی (برای خوانایی سریع و پشتیبانی در خروجی PDF)
        summary_rows = []
        for ax_idx, ax_name in enumerate(labels):
            cells = [f'<td class="radar-axis-name">{html.escape(str(ax_name))}</td>']
            for ds in normalized_datasets:
                sc = ds["data"][ax_idx] if ax_idx < len(ds["data"]) else 0
                badge_cls = "radar-score-rec" if ds["role"] == "recommended" else "radar-score-alt"
                cells.append(f'<td><span class="{badge_cls}">{sc:g}</span></td>')
            summary_rows.append(f'<tr>{"".join(cells)}</tr>')

        headers_html = "<th>شاخص ارزیابی</th>" + "".join(
            f'<th>{html.escape(ds["label"])}</th>' for ds in normalized_datasets
        )
        summary_table = (
            f'<table class="radar-summary-table">'
            f'<thead><tr>{headers_html}</tr></thead>'
            f'<tbody>{"".join(summary_rows)}</tbody>'
            f'</table>'
        )

        canvas_id = f"radar-canvas-{idx}"
        radar_config_json = html.escape(
            json.dumps({"labels": [str(l) for l in labels], "datasets": normalized_datasets}, ensure_ascii=False),
            quote=True
        )
        canvas_block = (
            f'<div class="chart-canvas-wrap radar-canvas-wrap" style="height: 270px;">'
            f'<canvas id="{canvas_id}" class="ccr-chart-canvas" data-chart-type="radar" '
            f'data-chart-config="{radar_config_json}"></canvas>'
            f'</div>'
        ) if not for_pdf else ""

        return (
            f'<div class="copilot-card radar-card">'
            f'<div class="copilot-card-header">'
            f'<div class="copilot-card-title-group">'
            f'<span class="copilot-card-icon">🕸️</span>'
            f'<span>{title}</span>'
            f'</div>'
            f'<span class="copilot-badge">۵ شاخص کلیدی</span>'
            f'</div>'
            f'{canvas_block}'
            f'{summary_table}'
            f'</div>'
        )

    def _build_tradeoff_matrix_html(self, matrix_data: dict) -> str:
        """
        ۴. ساخت HTML ماتریس تعاملی ارزیابی مزایا و معایب (.matrix-table)
        همراه با نشانگرهای وضعیت نقطه‌ای (سبز نئونی و نارنجی خنثی) و برچسب براق «گزینه پیشنهادی».
        """
        if not isinstance(matrix_data, dict):
            return ""

        title = html.escape(str(matrix_data.get("title", "⚖️ ماتریس تصمیم‌گیری و مقایسه معماری")))
        options = matrix_data.get("options", matrix_data.get("technologies", ["گزینه اول", "گزینه دوم"]))
        if not isinstance(options, list) or len(options) < 2:
            options = [
                str(matrix_data.get("option_a", "گزینه اول")),
                str(matrix_data.get("option_b", "گزینه دوم"))
            ]
        opt_a, opt_b = str(options[0]), str(options[1])
        recommended = str(matrix_data.get("recommended", matrix_data.get("winner", opt_a))).strip()

        rec_a_badge = '<span class="matrix-recommended-badge">★ گزینه پیشنهادی</span>' if recommended == opt_a else ''
        rec_b_badge = '<span class="matrix-recommended-badge">★ گزینه پیشنهادی</span>' if recommended == opt_b else ''

        rows = matrix_data.get("criteria", matrix_data.get("rows", []))
        if not isinstance(rows, list) or not rows:
            return ""

        body_rows_html = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            crit_name = html.escape(str(r.get("criterion", r.get("metric", r.get("name", "معیار")))))

            vals = r.get("values")
            if isinstance(vals, list) and len(vals) >= 2:
                val_a, val_b = str(vals[0]), str(vals[1])
            else:
                val_a = str(r.get("option_a", r.get(opt_a, r.get("a", "-"))))
                val_b = str(r.get("option_b", r.get(opt_b, r.get("b", "-"))))

            row_winner = str(r.get("winner", r.get("better", ""))).strip().lower()
            a_is_win = row_winner in ("a", "0", "option_a", opt_a.lower())
            b_is_win = row_winner in ("b", "1", "option_b", opt_b.lower())
            if not a_is_win and not b_is_win:
                a_is_win = (recommended == opt_a)
                b_is_win = (recommended == opt_b)

            dot_a = "status-dot-neon" if a_is_win else "status-dot-amber"
            dot_b = "status-dot-neon" if b_is_win else "status-dot-amber"
            col_a_cls = " class=\"matrix-winner-col\"" if recommended == opt_a else ""
            col_b_cls = " class=\"matrix-winner-col\"" if recommended == opt_b else ""

            body_rows_html.append(
                f'<tr>'
                f'<td class="matrix-crit-cell"><span class="matrix-mono">{crit_name}</span></td>'
                f'<td{col_a_cls}><span class="status-dot {dot_a}"></span><span>{html.escape(val_a)}</span></td>'
                f'<td{col_b_cls}><span class="status-dot {dot_b}"></span><span>{html.escape(val_b)}</span></td>'
                f'</tr>'
            )

        if not body_rows_html:
            return ""

        return (
            f'<div class="copilot-card matrix-card">'
            f'<div class="copilot-card-header">'
            f'<div class="copilot-card-title-group">'
            f'<span class="copilot-card-icon">⚖️</span>'
            f'<span>{title}</span>'
            f'</div>'
            f'<span class="copilot-badge">مقایسه سر‌به‌سر</span>'
            f'</div>'
            f'<div class="matrix-table-wrapper">'
            f'<table class="matrix-table">'
            f'<thead><tr>'
            f'<th>معیار معماری</th>'
            f'<th class="{"matrix-winner-head" if recommended == opt_a else ""}">'
            f'<div class="matrix-th-inner"><span class="matrix-mono">{html.escape(opt_a)}</span>{rec_a_badge}</div>'
            f'</th>'
            f'<th class="{"matrix-winner-head" if recommended == opt_b else ""}">'
            f'<div class="matrix-th-inner"><span class="matrix-mono">{html.escape(opt_b)}</span>{rec_b_badge}</div>'
            f'</th>'
            f'</tr></thead>'
            f'<tbody>{"".join(body_rows_html)}</tbody>'
            f'</table>'
            f'</div>'
            f'</div>'
        )

    def _build_code_scorecard_html(self, score_data: dict) -> str:
        """
        ۵. ساخت HTML کارنامه کیفیت و استاندارد کد (.scorecard-widget)
        شامل گیج دایره‌ای امتیاز کل (SVG Circular Progress)، نوارهای خطی شاخص‌ها و جعبه‌های راهنمایی تاشو (Spoiler Hints).
        """
        if not isinstance(score_data, dict):
            return ""

        title = html.escape(str(score_data.get("title", "🏅 کارنامه کیفیت و استاندارد کد")))
        try:
            overall = int(round(float(score_data.get("overall_score", score_data.get("score", 80)))))
        except (ValueError, TypeError):
            overall = 80
        overall = max(0, min(100, overall))

        summary_text = html.escape(str(score_data.get("summary", score_data.get("verdict", "ارزیابی ساختار و کیفیت کد ارسالی شما:"))))

        # محاسبه محیط دایره برای گیج SVG (شعاع 38 -> محیط ~ 238.76)
        circumference = 238.76
        dash_offset = round(circumference * (1.0 - (overall / 100.0)), 2)
        if overall >= 80:
            gauge_color = "#10b981"
            grade_badge = "عالی و استاندارد"
        elif overall >= 60:
            gauge_color = "#f59e0b"
            grade_badge = "قابل قبول (نیازمند بهبود)"
        else:
            gauge_color = "#ef4444"
            grade_badge = "نیازمند بازطراحی"

        metrics = score_data.get("metrics", score_data.get("criteria", []))
        if not isinstance(metrics, list) or not metrics:
            metrics = [
                {"name": "خوانایی و نام‌گذاری", "score": overall},
                {"name": "ماژولار بودن و معماری", "score": max(50, overall - 5)},
                {"name": "مدیریت خطاها", "score": max(45, overall - 10)},
                {"name": "استانداردهای زبان", "score": min(100, overall + 5)},
            ]

        metrics_html = []
        for m in metrics:
            if not isinstance(m, dict):
                continue
            m_name = html.escape(str(m.get("name", m.get("label", "شاخص"))))
            try:
                m_score = int(round(float(m.get("score", m.get("value", 75)))))
            except (ValueError, TypeError):
                m_score = 75
            m_score = max(0, min(100, m_score))
            metrics_html.append(
                f'<div class="scorecard-metric-row">'
                f'<div class="scorecard-metric-header">'
                f'<span class="scorecard-metric-name">{m_name}</span>'
                f'<span class="scorecard-metric-val">{m_score}%</span>'
                f'</div>'
                f'<div class="progress-bar scorecard-bar-bg">'
                f'<div class="progress-bar-fill scorecard-bar-fill" style="width: {m_score}%;"></div>'
                f'</div>'
                f'</div>'
            )

        hints = score_data.get("hints", score_data.get("feedback", []))
        spoilers_html = []
        if isinstance(hints, list):
            for h_i, h_item in enumerate(hints):
                if isinstance(h_item, dict):
                    h_title = str(h_item.get("title", f"💡 نکته بهبود شماره {h_i + 1} (برای مشاهده کلیک کنید)"))
                    h_body = str(h_item.get("content", h_item.get("hint", h_item.get("text", ""))))
                else:
                    h_title = f"💡 سرنخ و نکته بازخورد شماره {h_i + 1} (بدون لو دادن کد)"
                    h_body = str(h_item)
                if not h_body.strip():
                    continue
                spoilers_html.append(
                    f'<div class="scorecard-spoiler" onclick="toggleScorecardSpoiler(this)">'
                    f'<div class="scorecard-spoiler-header">'
                    f'<span>{html.escape(h_title)}</span>'
                    f'<span class="scorecard-spoiler-chevron">❮</span>'
                    f'</div>'
                    f'<div class="scorecard-spoiler-body">{html.escape(h_body)}</div>'
                    f'</div>'
                )

        spoilers_block = (
            f'<div class="scorecard-spoilers-wrap">'
            f'<div class="scorecard-spoilers-title">🔍 نکات بازخورد و سرنخ‌های ارتقای کد (قانون +۱۰٪):</div>'
            f'{"".join(spoilers_html)}'
            f'</div>'
        ) if spoilers_html else ""

        return (
            f'<div class="copilot-card scorecard-widget">'
            f'<div class="copilot-card-header">'
            f'<div class="copilot-card-title-group">'
            f'<span class="copilot-card-icon">🎯</span>'
            f'<span>{title}</span>'
            f'</div>'
            f'<span class="copilot-badge">{grade_badge}</span>'
            f'</div>'
            f'<div class="scorecard-main-grid">'
            f'<div class="scorecard-gauge-box">'
            f'<svg class="scorecard-circular-svg" viewBox="0 0 96 96">'
            f'<circle class="scorecard-circle-bg" cx="48" cy="48" r="38"></circle>'
            f'<circle class="scorecard-circle-fg" cx="48" cy="48" r="38" '
            f'style="stroke: {gauge_color}; stroke-dasharray: {circumference}; stroke-dashoffset: {dash_offset};"></circle>'
            f'</svg>'
            f'<div class="scorecard-gauge-Number">'
            f'<span class="scorecard-big-num">{overall}</span>'
            f'<span class="scorecard-num-sub">از ۱۰۰</span>'
            f'</div>'
            f'</div>'
            f'<div class="scorecard-metrics-col">'
            f'<div class="scorecard-summary-text">{summary_text}</div>'
            f'{"".join(metrics_html)}'
            f'</div>'
            f'</div>'
            f'{spoilers_block}'
            f'</div>'
        )

    def _build_generative_ui_html(self, idx: int, ui_data: dict, ui_state: dict, include_chips: bool = True) -> str:
        """
        ساخت کدهای HTML نسل جدید (Glassmorphism) برای هر ۹ کامپوننت تعاملی و تحلیلی:
        - ۴ کامپوننت پایه: کارت‌های شیشه‌ای (.copilot-card)، چک‌لیست برداری (.custom-checkbox)، فرم تکنولوژی و Action Chips.
        - ۵ کامپوننت تحلیلی جدید: درخت معماری (.tree-card)، نمودار بنچمارک، نمودار رادار، ماتریس تصمیم‌گیری (.matrix-table) و کارنامه کد (.scorecard-widget).
        """
        if not ui_data or not isinstance(ui_data, dict):
            return ""
        if not isinstance(ui_state, dict):
            ui_state = {}

        for_pdf = not include_chips
        parts = []

        # ۱. رندر کارت‌های شیشه‌ای چندلایه (Glassmorphic Copilot Cards & Callouts)
        cards = ui_data.get("cards", [])
        if isinstance(cards, list):
            type_meta_map = {
                "hint": ("hint-card", "💡", "سرنخ"),
                "challenge": ("challenge-card", "🔥", "چالش"),
                "skill": ("skill-card", "🎯", "مهارت"),
                "arch": ("arch-card", "🏗️", "معماری")
            }
            for card in cards:
                if not isinstance(card, dict):
                    continue
                card_type = str(card.get("type", "skill")).lower().strip()  # skill | challenge | hint | arch
                card_class, card_icon, default_badge = type_meta_map.get(card_type, ("skill-card", "🎯", "نکته"))
                title = html.escape(str(card.get("title", "نکته آموزشی")))
                badge = html.escape(str(card.get("badge") or default_badge))
                body_md = str(card.get("content", card.get("body", "")))
                try:
                    body_html = markdown.markdown(body_md, extensions=['fenced_code', 'nl2br', 'sane_lists'])
                except Exception:
                    body_html = html.escape(body_md)

                badge_html = f'<span class="copilot-badge gen-card-badge">{badge}</span>' if badge else ""
                parts.append(
                    f'<div class="copilot-card gen-card {card_class}">'
                    f'<div class="copilot-card-header gen-card-header">'
                    f'<div class="copilot-card-title-group">'
                    f'<span class="copilot-card-icon">{card_icon}</span>'
                    f'<span>{title}</span>'
                    f'</div>'
                    f'{badge_html}'
                    f'</div>'
                    f'<div class="copilot-card-body gen-card-body">{body_html}</div>'
                    f'</div>'
                )

        # ۲. رندر ۵ کامپوننت تحلیلی و بصری جدید (در صورت وجود در پاسخ مدل)
        arch_tree = ui_data.get("architecture_tree") or ui_data.get("architecture-tree")
        if isinstance(arch_tree, dict):
            tree_html = self._build_architecture_tree_html(idx, arch_tree)
            if tree_html:
                parts.append(tree_html)

        bench_chart = ui_data.get("benchmark_chart") or ui_data.get("benchmark-chart")
        if isinstance(bench_chart, dict):
            bench_html = self._build_benchmark_chart_html(idx, bench_chart, for_pdf=for_pdf)
            if bench_html:
                parts.append(bench_html)

        radar_chart = ui_data.get("radar_chart") or ui_data.get("radar-chart")
        if isinstance(radar_chart, dict):
            radar_html = self._build_radar_chart_html(idx, radar_chart, for_pdf=for_pdf)
            if radar_html:
                parts.append(radar_html)

        tradeoff_matrix = ui_data.get("tradeoff_matrix") or ui_data.get("tradeoff-matrix")
        if isinstance(tradeoff_matrix, dict):
            matrix_html = self._build_tradeoff_matrix_html(tradeoff_matrix)
            if matrix_html:
                parts.append(matrix_html)

        code_scorecard = ui_data.get("code_scorecard") or ui_data.get("code-scorecard")
        if isinstance(code_scorecard, dict):
            scorecard_html = self._build_code_scorecard_html(code_scorecard)
            if scorecard_html:
                parts.append(scorecard_html)

        # ۳. رندر چک‌لیست تعاملی پروژه با چک‌باکس برداری (SVG) و نوار پیشرفت زنده
        checklist = ui_data.get("checklist", [])
        if checklist and isinstance(checklist, list):
            checked_ids = set(ui_state.get("checked_tasks", []))
            total_tasks = len(checklist)
            done_tasks = 0

            tasks_html_list = []
            for t_i, task in enumerate(checklist):
                if isinstance(task, dict):
                    task_id = str(task.get("id", f"task_{t_i}"))
                    task_title = str(task.get("title", task.get("text", "")))
                    default_checked = bool(task.get("checked", False))
                else:
                    task_id = f"task_{t_i}"
                    task_title = str(task)
                    default_checked = False

                is_checked = (task_id in checked_ids) or (default_checked and "checked_tasks" not in ui_state)
                if is_checked:
                    done_tasks += 1

                completed_cls = " completed" if is_checked else ""
                checked_attr = " checked" if is_checked else ""
                js_task_id = html.escape(json.dumps(task_id, ensure_ascii=False), quote=True)
                safe_task_label = html.escape(task_title)

                tasks_html_list.append(
                    f'<label class="gen-task-item{completed_cls}">'
                    f'<input type="checkbox"{checked_attr} style="display:none;" '
                    f'onchange="onChecklistToggle({idx}, {js_task_id}, this)">'
                    f'<span class="custom-checkbox">'
                    f'<svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg>'
                    f'</span>'
                    f'<span class="gen-task-label">{safe_task_label}</span>'
                    f'</label>'
                )

            percent = int(round((done_tasks / total_tasks) * 100)) if total_tasks > 0 else 0
            parts.append(
                f'<div class="gen-checklist">'
                f'<div class="gen-checklist-header">'
                f'<span>✅ چک‌لیست مراحل انجام پروژه</span>'
                f'<span class="gen-progress-text">{done_tasks} / {total_tasks} ({percent}%)</span>'
                f'</div>'
                f'<div class="progress-bar gen-progress-bar-bg">'
                f'<div class="progress-bar-fill gen-progress-bar-fill" style="width: {percent}%;"></div>'
                f'</div>'
                f'{"".join(tasks_html_list)}'
                f'</div>'
            )

        # ۴. رندر فرم‌های تعاملی انتخاب تکنولوژی (Interactive Tech Stack Form)
        forms = ui_data.get("forms", [])
        if isinstance(ui_data.get("form"), dict):
            forms = [ui_data["form"]]

        saved_forms_state = ui_state.get("submitted_forms", {})
        if not isinstance(saved_forms_state, dict):
            saved_forms_state = {}

        if isinstance(forms, list):
            for f_i, form_obj in enumerate(forms):
                if not isinstance(form_obj, dict):
                    continue
                form_id = str(form_obj.get("id", f"form_{f_i}"))
                form_title = html.escape(str(form_obj.get("title", "⚙️ تنظیمات و انتخاب تکنولوژی‌های پروژه")))
                fields = form_obj.get("fields", [])
                if not isinstance(fields, list):
                    continue

                saved_values = saved_forms_state.get(form_id)
                is_submitted = saved_values is not None
                submitted_attr = ' data-submitted="true"' if is_submitted else ''
                disabled_attr = ' disabled' if is_submitted else ''

                fields_html = []
                for field in fields:
                    if not isinstance(field, dict):
                        continue
                    raw_field_name = str(field.get("name", field.get("id", "field")))
                    f_name = html.escape(raw_field_name, quote=True)
                    f_label = html.escape(str(field.get("label", raw_field_name)))
                    f_type = str(field.get("type", "select")).lower()
                    options = field.get("options", [])
                    if not isinstance(options, list):
                        options = []
                    saved_val = saved_values.get(raw_field_name) if isinstance(saved_values, dict) else None

                    if f_type == "select":
                        opts_html = []
                        for opt in options:
                            opt_val = html.escape(str(opt), quote=True)
                            sel_attr = ' selected' if (saved_val is not None and str(saved_val) == str(opt)) else ''
                            opts_html.append(f'<option value="{opt_val}"{sel_attr}>{html.escape(str(opt))}</option>')
                        fields_html.append(
                            f'<div class="gen-form-group">'
                            f'<label class="gen-form-label">{f_label}</label>'
                            f'<select class="gen-form-select" data-field-name="{f_name}"{disabled_attr}>'
                            f'{"".join(opts_html)}'
                            f'</select></div>'
                        )
                    elif f_type in ("pills", "multiselect", "checkboxes"):
                        selected_list = saved_val if isinstance(saved_val, list) else []
                        pills_html = []
                        for opt in options:
                            opt_str = str(opt)
                            opt_escaped = html.escape(opt_str, quote=True)
                            sel_cls = " selected" if opt_str in selected_list else ""
                            pills_html.append(
                                f'<span class="gen-option-pill{sel_cls}" data-value="{opt_escaped}" '
                                f'onclick="onTechPillToggle(this)">{html.escape(opt_str)}</span>'
                            )
                        fields_html.append(
                            f'<div class="gen-form-group" data-pill-group="{f_name}">'
                            f'<label class="gen-form-label">{f_label}</label>'
                            f'<div class="gen-form-options">{"".join(pills_html)}</div>'
                            f'</div>'
                        )
                    else:
                        val_attr = html.escape(str(saved_val or ""), quote=True)
                        placeholder = html.escape(str(field.get("placeholder", "")), quote=True)
                        fields_html.append(
                            f'<div class="gen-form-group">'
                            f'<label class="gen-form-label">{f_label}</label>'
                            f'<input type="text" class="gen-form-input" data-field-name="{f_name}" '
                            f'value="{val_attr}" placeholder="{placeholder}"{disabled_attr}>'
                            f'</div>'
                        )

                btn_text = "✅ انتخاب‌ها ثبت و ارسال شد" if is_submitted else html.escape(str(form_obj.get("submit_label", "ثبت و طراحی پروژه")))
                js_form_id = html.escape(json.dumps(form_id, ensure_ascii=False), quote=True)
                parts.append(
                    f'<div class="gen-form-card"{submitted_attr}>'
                    f'<div class="gen-form-title">{form_title}</div>'
                    f'{"".join(fields_html)}'
                    f'<button type="button" class="gen-form-submit"{disabled_attr} '
                    f'onclick="onInteractiveFormSubmit({idx}, {js_form_id}, this)">{btn_text}</button>'
                    f'</div>'
                )

        # ۵. رندر دکمه‌های پیشنهاد هوشمند کپسولی (Capsule Action Chips with Accent Glow)
        if include_chips:
            chips = ui_data.get("chips", [])
            if chips and isinstance(chips, list):
                chips_html = []
                for chip in chips:
                    if isinstance(chip, dict):
                        c_label = str(chip.get("label", chip.get("text", "")))
                        c_prompt = str(chip.get("prompt", c_label))
                    else:
                        c_label = str(chip)
                        c_prompt = c_label

                    if not c_label:
                        continue

                    js_label = html.escape(json.dumps(c_label, ensure_ascii=False), quote=True)
                    js_prompt = html.escape(json.dumps(c_prompt, ensure_ascii=False), quote=True)
                    chips_html.append(
                        f'<a class="action-chip gen-chip" onclick="onActionChipClick({idx}, {js_label}, {js_prompt})">'
                        f'<span>✨</span><span>{html.escape(c_label)}</span>'
                        f'</a>'
                    )
                if chips_html:
                    parts.append(f'<div class="gen-chips-container">{"".join(chips_html)}</div>')

        if not parts:
            return ""

        return f'<div class="gen-ui-wrapper">{"".join(parts)}</div>'

    def _on_interactive_action(self, action: str, idx: int, payload: dict):
        """
        مدیریت رویدادهای ارسالی از کامپوننت‌های تعاملی و تحلیلی در WebView:
        - copy_text / copy_path / copy_tree: کپی فوری مسیر فایل یا کل ساختار درخت معماری در کلیپ‌بورد سیستم
        - edit_message: ارسال درخواست ویرایش پیام کاربر به پل ارتباطی (`edit_message_requested`)
        - toggle_task: ذخیره آنی وضعیت تیک چک‌لیست در دیتابیس بدون رفرش صفحه
        - submit_form: ذخیره انتخاب‌های فرم تکنولوژی و ارسال خودکار نیازمندی‌ها به مدل هوش مصنوعی
        - chip_click: ارسال فوری پرامپت مربوط به دکمه پیشنهاد هوشمند (Action Chip)
        """
        try:
            # ۰. اکشن کپی سریع از درخت معماری پروژه یا بلوک کد (پشتیبان ایمن)
            if action in ("copy_text", "copy_path", "copy_tree", "copy_code"):
                text_to_copy = str(payload.get("text") or payload.get("path") or payload.get("value") or "")
                if text_to_copy:
                    QApplication.clipboard().setText(text_to_copy)
                    if action == "copy_code":
                        self.code_copied.emit()
                    else:
                        self.btn_spinner.trigger_success("✅ کپی شد")
                return

            if not self.current_chat:
                return

            chat_id = self.current_chat["id"]

            # ۰-ب. اکشن ویرایش درون‌خطی پیام کاربر (در اینجا idx برابر شناسه message_id است نه اندیس آرایه)
            if action == "edit_message":
                if self.is_chat_processing(chat_id):
                    self.cancel_active_edit()
                    return
                raw_msg_id = payload.get("message_id", idx)
                try:
                    msg_id = int(raw_msg_id)
                except (TypeError, ValueError):
                    self.cancel_active_edit()
                    return
                new_text = str(payload.get("new_text", "") or "")
                self.web_bridge.editMessage(msg_id, new_text)
                return

            messages = self.current_chat.get("messages", [])
            if idx < 0 or idx >= len(messages):
                return

            msg = messages[idx]
            if "ui_state" not in msg or not isinstance(msg["ui_state"], dict):
                msg["ui_state"] = {}

            # ۱. تغییر وضعیت تیک چک‌لیست پروژه
            if action == "toggle_task":
                task_id = str(payload.get("task_id", ""))
                is_checked = bool(payload.get("checked", False))
                if not task_id:
                    return

                checked_list = list(msg["ui_state"].get("checked_tasks", []))
                if is_checked and task_id not in checked_list:
                    checked_list.append(task_id)
                elif not is_checked and task_id in checked_list:
                    checked_list.remove(task_id)

                msg["ui_state"]["checked_tasks"] = checked_list

                # همگام‌سازی با نسخه (Variant) فعال پیام
                if "variants" in msg and isinstance(msg["variants"], list):
                    curr_v = msg.get("current_variant_idx", 0)
                    if 0 <= curr_v < len(msg["variants"]):
                        if "ui_state" not in msg["variants"][curr_v] or not isinstance(msg["variants"][curr_v]["ui_state"], dict):
                            msg["variants"][curr_v]["ui_state"] = {}
                        msg["variants"][curr_v]["ui_state"]["checked_tasks"] = checked_list

                if hasattr(storage, "update_message_ui_state"):
                    storage.update_message_ui_state(chat_id, idx, msg["ui_state"])
                else:
                    storage.update_chat(self.current_chat)

            # ۲. ثبت فرم تعاملی انتخاب تکنولوژی
            elif action == "submit_form":
                state = self._get_state(chat_id)
                if state['is_processing']:
                    return

                form_id = str(payload.get("form_id", "default_form"))
                values = payload.get("values", {})
                if not isinstance(values, dict):
                    values = {}

                if "submitted_forms" not in msg["ui_state"] or not isinstance(msg["ui_state"]["submitted_forms"], dict):
                    msg["ui_state"]["submitted_forms"] = {}
                msg["ui_state"]["submitted_forms"][form_id] = values

                if "variants" in msg and isinstance(msg["variants"], list):
                    curr_v = msg.get("current_variant_idx", 0)
                    if 0 <= curr_v < len(msg["variants"]):
                        if "ui_state" not in msg["variants"][curr_v] or not isinstance(msg["variants"][curr_v]["ui_state"], dict):
                            msg["variants"][curr_v]["ui_state"] = {}
                        if "submitted_forms" not in msg["variants"][curr_v]["ui_state"]:
                            msg["variants"][curr_v]["ui_state"]["submitted_forms"] = {}
                        msg["variants"][curr_v]["ui_state"]["submitted_forms"][form_id] = values

                if hasattr(storage, "update_message_ui_state"):
                    storage.update_message_ui_state(chat_id, idx, msg["ui_state"])
                else:
                    storage.update_chat(self.current_chat)

                # تبدیل انتخاب‌های فرم به یک پیام ساختاریافته و ارسال خودکار به مدل
                summary_lines = ["تنظیمات و تکنولوژی‌های انتخابی من برای شروع پروژه:"]
                for field_name, field_val in values.items():
                    if isinstance(field_val, list):
                        val_str = "، ".join(str(v) for v in field_val) if field_val else "پیش‌فرض"
                    else:
                        val_str = str(field_val) if field_val else "پیش‌فرض"
                    summary_lines.append(f"- **{field_name}**: {val_str}")

                formatted_prompt = "\n".join(summary_lines)
                QTimer.singleShot(0, lambda p=formatted_prompt: self._send_automated_user_prompt(p))

            # ۳. کلیک روی دکمه‌های پیشنهاد هوشمند (Action Chips)
            elif action == "chip_click":
                state = self._get_state(chat_id)
                if state['is_processing']:
                    return

                prompt_text = str(payload.get("prompt") or payload.get("label") or "").strip()
                if prompt_text:
                    QTimer.singleShot(0, lambda p=prompt_text: self._send_automated_user_prompt(p))
        except Exception:
            traceback.print_exc()

    def _send_automated_user_prompt(self, prompt_text: str):
        """ارسال مستقیم پیام تولید شده توسط المان‌های تعاملی (فرم یا Action Chip) به هسته چت."""
        if not prompt_text or not self.current_chat:
            return
        chat_id = self.current_chat["id"]
        if self._get_state(chat_id)['is_processing']:
            return

        self.desc_text.setPlainText(prompt_text)
        self.on_submit()

    def _update_input_margins(self):
        if not hasattr(self, 'input_wrapper_layout'):
            return
            
        base_bottom = 10 + int(15 * self._focus_progress)
        
        if self.window() and self.window().isMaximized():
            base_side = int(self.width() * 0.075)
        else:
            base_side = 0
            
        input_h = self.input_container.height() if hasattr(self, 'input_container') else 135
        center_bottom_offset = max(0, (self.height() - input_h) // 2)
        center_side_offset = int(self.width() * 0.15) 
        
        final_bottom = base_bottom + int(center_bottom_offset * self._chat_state_progress)
        final_side = base_side + int(center_side_offset * self._chat_state_progress)
        
        self.input_wrapper_layout.setContentsMargins(final_side, 5, final_side, final_bottom)

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        self._update_input_margins()

    def _check_and_request_admin_for_fonts(self):
        uninstalled = get_uninstalled_fonts()
        if not uninstalled:
            return  

        msg = QMessageBox(self)
        msg.setWindowTitle("نصب فونت‌های برنامه")
        msg.setText("برای نمایش زیبای محیط گفتگو و خروجی فایل‌های PDF، فونت‌های برنامه روی سیستم شما نصب خواهند شد.\n\nاین عملیات در پس‌زمینه انجام می‌شود و نیازمند دسترسی ادمین (Administrator) است.\nآیا مایلید فونت‌ها اکنون نصب شوند؟")
        msg.setIcon(QMessageBox.Information)
        
        yes_btn = msg.addButton("بله، نصب فونت‌ها", QMessageBox.YesRole)
        msg.addButton("خیر", QMessageBox.NoRole)
        msg.setLayoutDirection(Qt.RightToLeft)
        
        msg.exec()
        
        if msg.clickedButton() == yes_btn:
            if getattr(sys, 'frozen', False):
                base_dir = os.path.dirname(sys.executable)
                installer_path = os.path.join(base_dir, "utils", "font_installer.py")
            else:
                installer_path = os.path.join(PROJECT_ROOT, "utils", "font_installer.py")
            
            if os.path.exists(installer_path):
                executable = "python" if not getattr(sys, 'frozen', False) else sys.executable
                params = f'"{installer_path}"'
                
                ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, params, None, 1)
                QTimer.singleShot(4000, self.reload_chat_settings)
            else:
                QMessageBox.warning(self, "خطا", f"فایل font_installer.py در مسیر یافت نشد:\n{installer_path}")

    def reload_chat_settings(self):
        self._update_web_theme()
        self._update_attach_ui_styles()

    def _update_attach_ui_styles(self):
        """به‌روزرسانی استایل دکمه سنجاق و چیپ‌های پیوست بر اساس تم و رنگ مکمل فعال."""
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")

        if hasattr(self, "attach_btn"):
            self.attach_btn.setIcon(self._get_attach_button_icon(theme_mode))
            self.attach_btn.setStyleSheet(f"""
                QPushButton#attachBtn {{
                    background-color: rgba({text_rgb}, 0.06);
                    border: 1px solid rgba({text_rgb}, 0.14);
                    border-radius: 8px;
                    padding: 4px;
                }}
                QPushButton#attachBtn:hover {{
                    background-color: rgba({text_rgb}, 0.12);
                    border: 1px solid {ac['base']};
                }}
                QPushButton#attachBtn:pressed {{
                    background-color: {ac['base']};
                }}
            """)

        for chip in self._chip_widgets:
            if hasattr(chip, "apply_theme_style"):
                chip.apply_theme_style()

        self._update_skill_profile_btn_ui()
        self._update_memory_toggle_btn_ui()

    def _update_combo_styles(self):
        if not hasattr(self, 'lang_combo') or not hasattr(self, 'model_combo'):
            return
            
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        
        combo_css = f"""
            QComboBox {{
                background-color: {th['panel']};
                color: {th['text']};
                border: 1px solid {th['border']};
                border-radius: 8px;
                padding: 4px 24px 4px 6px; 
                text-align: left;
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px; 
                border: none;
                background-color: transparent;
            }}
            QComboBox QAbstractItemView {{
                background-color: {th['panel']};
                color: {th['text']};
                border: 1px solid {th['border']};
                border-radius: 4px; 
                selection-background-color: {ac['base']};
                outline: none;
            }}
            QComboBox QAbstractItemView::item {{
                min-height: 24px;
                padding: 6px 10px;
                background-color: {th['panel']};
                color: {th['text']};
            }}
            QComboBox QAbstractItemView::item:selected {{
                background-color: {ac['base']};
                color: white;
            }}
            QComboBox QAbstractItemView::item:hover {{
                background-color: {th['hover']};
                color: {th['text']};
            }}
            QComboBox:focus {{
                border: 1px solid {ac['base']};
            }}
        """
        self.lang_combo.setStyleSheet(combo_css)
        self.model_combo.setStyleSheet(combo_css)

    def _update_web_theme(self):
        """
        ارسال فونت، سایز و توکن‌های رنگی تم (همراه با مقادیر تفکیک‌شده RGB، سطوح شیشه‌ای Glassmorphism
        و توکن‌های مخصوص نمودارهای رادار/بنچمارک و ماتریس تصمیم‌گیری) به تمپلیت وب.
        """
        ff, slider_val = storage.get_chat_font()
        size_map = {1: 13, 2: 15, 3: 17, 4: 20, 5: 24}
        fs = size_map.get(slider_val, 17)
        
        theme_mode, accent = storage.get_effective_theme_settings()
        th = THEMES.get(theme_mode, THEMES["dark"])
        ac = ACCENTS.get(accent, ACCENTS["red"])
        
        panel_rgb = th.get("panel_rgb") or hex_to_rgb_str(th["panel"], "33, 33, 40")
        text_rgb = th.get("text_rgb") or hex_to_rgb_str(th["text"], "241, 241, 241")
        border_rgb = th.get("border_rgb") or hex_to_rgb_str(th["border"], "51, 51, 61")
        muted_rgb = th.get("muted_rgb") or hex_to_rgb_str(th["muted"], "154, 154, 165")
        accent_rgb = ac.get("rgb") or hex_to_rgb_str(ac["base"], "229, 56, 59")
        glass_bg = th.get("glass_bg", f"rgba({panel_rgb}, 0.72)")
        glass_border = th.get("glass_border", f"rgba({text_rgb}, 0.08)")
        glass_highlight = th.get("glass_highlight", "rgba(255, 255, 255, 0.05)")
        card_shadow = th.get("card_shadow", "0 10px 30px -10px rgba(0, 0, 0, 0.35)")
        accent_glow = ac.get("glow", f"rgba({accent_rgb}, 0.16)")
        accent_soft = ac.get("soft", f"rgba({accent_rgb}, 0.12)")
        chart_grid = th.get("chart_grid", f"rgba({text_rgb}, 0.08)")
        radar_alt_fill = th.get("radar_alt_fill", f"rgba({muted_rgb}, 0.18)")
        radar_alt_border = th.get("radar_alt_border", f"rgba({muted_rgb}, 0.65)")
        status_success = th.get("status_success", "#10b981")
        status_warning = th.get("status_warning", "#f59e0b")

        self._update_combo_styles()
        self._update_attach_ui_styles()
        
        css = f"""
            :root {{
                --chat-font: "{ff}";
                --chat-size: {fs}px;
                --bg-color: transparent;
                --text-color: {th['text']};
                --panel-color: {th['panel']};
                --border-color: {th['border']};
                --muted-color: {th['muted']};
                --accent-color: {ac['base']};
                --panel-rgb: {panel_rgb};
                --text-rgb: {text_rgb};
                --border-rgb: {border_rgb};
                --muted-rgb: {muted_rgb};
                --accent-rgb: {accent_rgb};
                --glass-bg: {glass_bg};
                --glass-border: {glass_border};
                --glass-highlight: {glass_highlight};
                --card-shadow: {card_shadow};
                --accent-glow: {accent_glow};
                --accent-soft: {accent_soft};
                --chart-grid: {chart_grid};
                --radar-alt-fill: {radar_alt_fill};
                --radar-alt-border: {radar_alt_border};
                --status-success: {status_success};
                --status-warning: {status_warning};
            }}
        """
        if self._page_loaded:
            js_code = (
                f"var df = document.getElementById('dynamic-font'); "
                f"if(df) df.innerHTML = {json.dumps(css)}; "
                f"if(typeof window.refreshAllChartsTheme === 'function') window.refreshAllChartsTheme();"
            )
            self.web_view.page().runJavaScript(js_code)
        return css

    def changeEvent(self, event):
        if event.type() in [QEvent.FontChange, QEvent.ApplicationFontChange]:
            self._update_web_theme()
        super().changeEvent(event)

    def _make_label(self, text: str, object_name: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(object_name)
        label.setAlignment(RIGHT)
        return label

    def _adjust_input_height(self, _=None):
        if not hasattr(self, 'desc_text') or not hasattr(self, 'input_container'):
            return
            
        font_metrics = self.desc_text.fontMetrics()
        line_height = font_metrics.lineSpacing()
        doc_margin = int(self.desc_text.document().documentMargin())
        
        safe_margin = 5
        internal_padding = (doc_margin * 2) + safe_margin
        
        min_height = (line_height * 2) + internal_padding
        max_height = (line_height * 7) + internal_padding
        
        actual_text_height = int(self.desc_text.document().size().height()) + safe_margin
        target_text_height = max(min_height, min(actual_text_height, max_height))
        container_margins = 18

        attachment_bar_height = 52 if (hasattr(self, "attachment_scroll_area") and self.attachment_scroll_area.isVisible()) else 0
        
        self.input_container.setFixedHeight(target_text_height + container_margins + attachment_bar_height)
        self._update_input_margins()

    def _load_base_html_safely(self, final_html: str, resources_dir: str):
        """
        بارگذاری سبک و ایمن قالب پایه HTML از طریق یک فایل کش محلی (setUrl) به جای setHtml سنگین.
        این کار محدودیت ۲ مگابایت کانال IPC در کرومیوم را دور زده و از کرش پروسه رندرر جلوگیری می‌کند.
        """
        cache_file = os.path.join(resources_dir, "_chat_view_runtime.html")
        try:
            os.makedirs(resources_dir, exist_ok=True)
            with open(cache_file, "w", encoding="utf-8") as f:
                f.write(final_html)
            self.web_view.setUrl(QUrl.fromLocalFile(cache_file))
        except Exception:
            base_url = QUrl.fromLocalFile(resources_dir + "/")
            self.web_view.setHtml(final_html, base_url)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(10)

        self.active_chat_label = self._make_label("گفتگوی جدید", "activeChatLabel")
        layout.addWidget(self.active_chat_label)

        options_row = QHBoxLayout()
        options_row.setSpacing(15)

        icon_dir = os.path.join(PROJECT_ROOT, "resources", "icon_png")
        
        ICON_MAP = {
            "Python": "python.png",
            "C": "c.png",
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
            "GPT OSS 120": "chatgpt.png"    
        }

        options_row.addWidget(self._make_label("زبان برنامه‌نویسی:", "fieldLabel"))
        self.lang_combo = QComboBox()
        self.lang_combo.setLayoutDirection(Qt.LeftToRight)
        self.lang_combo.view().setLayoutDirection(Qt.LeftToRight)
        self.lang_combo.setIconSize(QSize(18, 18))
        
        for i, lang in enumerate(SYSTEM_PROMPTS.keys()):
            icon_file = ICON_MAP.get(lang)
            if icon_file:
                icon_path = os.path.join(icon_dir, icon_file)
                if os.path.exists(icon_path):
                    self.lang_combo.addItem(QIcon(icon_path), lang)
                else:
                    self.lang_combo.addItem(lang)
            else:
                self.lang_combo.addItem(lang)
                
            self.lang_combo.setItemData(i, int(Qt.AlignAbsolute | Qt.AlignLeft | Qt.AlignVCenter), Qt.TextAlignmentRole)
            
        options_row.addWidget(self.lang_combo)

        options_row.addWidget(self._make_label("مدل هوش مصنوعی:", "fieldLabel"))
        self.model_combo = QComboBox()
        self.model_combo.setLayoutDirection(Qt.LeftToRight)
        self.model_combo.view().setLayoutDirection(Qt.LeftToRight)
        self.model_combo.setIconSize(QSize(18, 18))
        
        for i, model in enumerate(config.AVAILABLE_MODELS.keys()):
            icon_file = ICON_MAP.get(model)
            if icon_file:
                icon_path = os.path.join(icon_dir, icon_file)
                if os.path.exists(icon_path):
                    self.model_combo.addItem(QIcon(icon_path), model)
                else:
                    self.model_combo.addItem(model)
            else:
                self.model_combo.addItem(model)
                
            self.model_combo.setItemData(i, int(Qt.AlignAbsolute | Qt.AlignLeft | Qt.AlignVCenter), Qt.TextAlignmentRole)
            
        options_row.addWidget(self.model_combo)

        options_row.addStretch(1)
        layout.addLayout(options_row)

        self._update_combo_styles()

        self.web_view = ChatWebView(self)
        self._configure_web_engine_font_settings(self.web_view)

        self.web_page = InteractiveWebPage(self.web_view)
        self.web_page.action_requested.connect(self.on_transcript_action)
        self.web_page.export_markdown_requested.connect(self._request_markdown_export)
        self.web_page.interactive_action_requested.connect(self._on_interactive_action)
        self.web_page.regenerate_mode_requested.connect(self._regenerate_response)
        self.web_view.custom_action_requested.connect(self._on_custom_context_action)
        self.web_view.files_dropped.connect(self._add_files_from_paths)
        
        self.web_page.setBackgroundColor(Qt.transparent)
        if QWebChannel is not None:
            self.web_channel = QWebChannel(self.web_page)
            self.web_channel.registerObject("ccrBridge", self.web_bridge)
            self.web_channel.registerObject("bridge", self.web_bridge)
            self.web_page.setWebChannel(self.web_channel)
        self.web_view.setPage(self.web_page)
        
        self.web_view.loadFinished.connect(self._on_load_finished)
        
        resources_dir = os.path.join(PROJECT_ROOT, "resources")
        
        modified_template = HTML_TEMPLATE.replace("</style>", """
        .actions {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
        }
        .actions a {
            outline: none !important;
            -webkit-user-drag: none;
            user-select: none;
        }
        .actions a:focus {
            outline: none !important;
        }
        .var-btn {
            display: flex;
            align-items: center;
            justify-content: center;
            width: 26px;
            height: 26px;
            border-radius: 6px;
            background-color: transparent;
            border: 1px solid var(--border-color);
            color: var(--text-color);
            font-size: 11px;
            transition: all 0.2s ease;
            text-decoration: none !important;
            padding: 0 !important;
            margin: 0 !important;
        }
        .var-btn:hover {
            background-color: var(--accent-color) !important;
            color: #ffffff !important;
            border-color: var(--accent-color) !important;
        }
        .var-text {
            font-size: 12px;
            color: var(--muted-color);
            font-weight: 600;
            user-select: none;
            min-width: 35px;
            text-align: center;
        }
        /* استایل کارت‌های فایل پیوست در بالای حباب پیام کاربر */
        .msg-attachments-row {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 8px;
            max-width: 85%;
        }
        .msg-attachment-badge {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 6px 12px;
            border-radius: 12px;
            background: rgba(var(--panel-rgb), 0.78);
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            border: 1px solid var(--glass-border);
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.14);
        }
        .msg-attachment-thumb {
            width: 32px;
            height: 32px;
            border-radius: 6px;
            object-fit: cover;
            border: 1px solid rgba(255, 255, 255, 0.18);
        }
        .msg-attachment-icon {
            font-size: 18px;
            line-height: 1;
        }
        .msg-attachment-info {
            display: flex;
            flex-direction: column;
            gap: 2px;
        }
        .msg-attachment-name {
            font-size: 12px;
            font-weight: 700;
            color: var(--text-color);
            direction: ltr;
            text-align: left;
        }
        .msg-attachment-meta {
            font-size: 10.5px;
            color: var(--muted-color);
            direction: ltr;
            text-align: left;
        }
        </style>
        """)
        
        initial_font_css = self._update_web_theme()
        final_html = modified_template.replace("/*DYNAMIC_FONT*/", initial_font_css)

        webchannel_head_scripts = self._prepare_webchannel_scripts(resources_dir)
        if webchannel_head_scripts and "</head>" in final_html:
            final_html = final_html.replace("</head>", webchannel_head_scripts + "\n</head>", 1)
        
        # بارگذاری امن و سبک قالب پایه از طریق فایل محلی
        self._load_base_html_safely(final_html, resources_dir)
        
        layout.addWidget(self.web_view, stretch=1)

        self.input_container = QFrame()
        self.input_container.setObjectName("inputContainer")

        container_outer_layout = QVBoxLayout(self.input_container)
        container_outer_layout.setContentsMargins(15, 8, 15, 8)
        container_outer_layout.setSpacing(6)

        # ۱. نوار افقی پیش‌نمایش فایل‌های پیوست در بالای کادر تایپ (Input Attachment Bar)
        self.attachment_scroll_area = QScrollArea()
        self.attachment_scroll_area.setObjectName("attachmentScrollArea")
        self.attachment_scroll_area.setWidgetResizable(True)
        self.attachment_scroll_area.setFrameShape(QFrame.NoFrame)
        self.attachment_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.attachment_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.attachment_scroll_area.setFixedHeight(46)
        self.attachment_scroll_area.setStyleSheet("background: transparent; border: none;")

        self.attachment_chips_container = QWidget()
        self.attachment_chips_container.setStyleSheet("background: transparent;")
        self.attachment_chips_layout = QHBoxLayout(self.attachment_chips_container)
        self.attachment_chips_layout.setContentsMargins(0, 2, 0, 2)
        self.attachment_chips_layout.setSpacing(8)
        self.attachment_chips_layout.addStretch(1)

        self.attachment_scroll_area.setWidget(self.attachment_chips_container)
        self.attachment_scroll_area.hide()
        container_outer_layout.addWidget(self.attachment_scroll_area)

        # ۲. ردیف اصلی تایپ، دکمه سنجاق و دکمه ارسال
        container_layout = QHBoxLayout()
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(10)

        self.desc_text = QTextEdit()
        self.desc_text.setObjectName("descText")
        self.desc_text.setPlaceholderText("مثلاً: مبتدی هستم و به پردازش تصویر علاقه دارم... (یا فایل/تصویر پیوست کنید)")
        self.desc_text.setLineWrapMode(QTextEdit.WidgetWidth)
        force_rtl(self.desc_text)
        self.desc_text.installEventFilter(self)
        container_layout.addWidget(self.desc_text, stretch=1)
        
        self.desc_text.document().documentLayout().documentSizeChanged.connect(self._adjust_input_height)

        btn_column = QVBoxLayout()
        btn_column.setContentsMargins(0, 0, 0, 0)
        btn_column.addStretch(1)

        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(8)

        # دکمه دوحالته کنترل اختصاصی حافظه میان‌چتی (در چیدمان RTL دقیقاً بین فیلد متنی و دکمه کلاه فارغ‌التحصیلی قرار می‌گیرد)
        self.memory_toggle_btn = QPushButton()
        self.memory_toggle_btn.setObjectName("memoryToggleBtn")
        self.memory_toggle_btn.setCheckable(True)
        self.memory_toggle_btn.setFixedSize(36, 36)
        self.memory_toggle_btn.setIconSize(QSize(18, 18))
        self.memory_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.memory_toggle_btn.clicked.connect(self._on_memory_toggle_btn_clicked)
        controls_row.addWidget(self.memory_toggle_btn)

        # دکمه دوحالته کنترل ارسال نتایج آزمون تعیین سطح (در چیدمان RTL دقیقاً بین دکمه حافظه و دکمه سنجاق قرار می‌گیرد)
        self.skill_profile_btn = QPushButton()
        self.skill_profile_btn.setObjectName("skillProfileBtn")
        self.skill_profile_btn.setCheckable(True)
        self.skill_profile_btn.setFixedSize(36, 36)
        self.skill_profile_btn.setIconSize(QSize(18, 18))
        self.skill_profile_btn.setCursor(Qt.PointingHandCursor)
        self.skill_profile_btn.clicked.connect(self._on_skill_profile_btn_clicked)
        controls_row.addWidget(self.skill_profile_btn)

        # دکمه سنجاق (پیوست فایل چندوجهی)
        self.attach_btn = QPushButton()
        self.attach_btn.setObjectName("attachBtn")
        self.attach_btn.setFixedSize(36, 36)
        self.attach_btn.setIconSize(QSize(18, 18))
        self.attach_btn.setCursor(Qt.PointingHandCursor)
        self.attach_btn.setToolTip("پیوست فایل کد، متن، PDF یا تصویر (یا کشیدن و رها کردن / Ctrl+V)")
        self.attach_btn.clicked.connect(self._on_attach_button_clicked)
        controls_row.addWidget(self.attach_btn)

        self.submit_btn = QPushButton("ارسال")
        self.submit_btn.setObjectName("submitBtn")
        self.submit_btn.setFixedSize(90, 36)
        self.submit_btn.setCursor(Qt.PointingHandCursor)
        self.submit_btn.clicked.connect(self.on_submit)
        controls_row.addWidget(self.submit_btn)

        btn_column.addLayout(controls_row)
        btn_column.addStretch(1)
        
        self.btn_spinner = ButtonSpinner(self.submit_btn, "ارسال")

        container_layout.addLayout(btn_column)
        container_outer_layout.addLayout(container_layout)
        
        self.input_wrapper = QWidget()
        self.input_wrapper_layout = QHBoxLayout(self.input_wrapper)
        self.input_wrapper_layout.addWidget(self.input_container)
        self._update_input_margins()
        
        layout.addWidget(self.input_wrapper)
        self.refresh_skill_profile_state()
        self.set_global_memory_available(self._global_memory_available)
        self._update_attach_ui_styles()
        self._adjust_input_height()

    def eventFilter(self, obj, event):
        if obj == self.desc_text:
            if event.type() == QEvent.FocusIn:
                self.focus_anim.stop()
                self.focus_anim.setEndValue(1.0)
                self.focus_anim.start()
            elif event.type() == QEvent.FocusOut:
                self.focus_anim.stop()
                self.focus_anim.setEndValue(0.0)
                self.focus_anim.start()
            elif event.type() == QEvent.KeyPress:
                # رهگیری Ctrl+V برای دریافت مستقیم اسکرین‌شات یا فایل از کلیپ‌بورد
                if event.matches(QKeySequence.Paste):
                    if self._handle_clipboard_image_paste():
                        return True
        return super().eventFilter(obj, event)

    def _on_load_finished(self, ok):
        self._page_loaded = True
        self._update_web_theme()
        
        tracker_script = """
            document.addEventListener('contextmenu', function(e) {
                let u = e.target.closest('.user-msg-container');
                let a = e.target.closest('.ai-msg-container');
                if (u) {
                    document.title = "CTX:user:" + u.getAttribute('data-idx');
                } else if (a) {
                    document.title = "CTX:ai:" + a.getAttribute('data-idx');
                } else {
                    document.title = "CTX:none:-1";
                }
            }, true);
        """
        self.web_view.page().runJavaScript(tracker_script)
        
        if self._pending_render:
            self._pending_render = False
            self._render_transcript()
        else:
            self.set_generating_state(self._is_generating_ui)

    def set_chat(self, chat_dict: dict):
        if not isinstance(chat_dict, dict):
            return

        new_chat_id = str(chat_dict.get("id", "") or "")
        old_chat_id = self.current_chat_id

        # لایه اول پاکسازی و تریگر تعویض چت: بررسی خالی بودن چت قبلی و در غیر این صورت همگام‌سازی حافظه آن در پس‌زمینه
        if old_chat_id and old_chat_id != new_chat_id:
            self._cleanup_abandoned_chat(old_chat_id)
            self._maybe_request_memory_sync(old_chat_id, min_unsynced=1)

        self.current_chat = chat_dict
        chat_id = new_chat_id

        # همگام‌سازی دکمه اختصاصی حافظه میان‌چتی با وضعیت ذخیره‌شده همین گفتگو در SQLite (بدون تریگر نوشتن مجدد)
        if hasattr(storage, "get_chat_memory_enabled") and chat_id:
            chat_mem_enabled = bool(storage.get_chat_memory_enabled(chat_id))
        else:
            raw_use_mem = chat_dict.get("use_memory", 1)
            chat_mem_enabled = True if raw_use_mem is None else bool(int(raw_use_mem))
        self.current_chat["use_memory"] = 1 if chat_mem_enabled else 0
        self.set_chat_memory_enabled(chat_mem_enabled)
        
        model_name = chat_dict.get("model", "Deepseek")
        self.active_chat_label.setText(f'ادامه گفتگو — {chat_dict["language"]} ({model_name})')

        lang_idx = self.lang_combo.findText(chat_dict["language"])
        if lang_idx >= 0:
            self.lang_combo.setCurrentIndex(lang_idx)
        self.lang_combo.setEnabled(False)

        model_idx = self.model_combo.findText(model_name)
        if model_idx >= 0:
            self.model_combo.setCurrentIndex(model_idx)
        self.model_combo.setEnabled(False)

        # بررسی وضعیت پردازشیِ مختص به همین چت
        state = self._get_state(chat_id)
        if state['is_processing']:
            _, accent = storage.get_effective_theme_settings()
            ac = ACCENTS.get(accent, ACCENTS["red"])
            self.btn_spinner.start("توقف", ac['base'])
            self.set_generating_state(True)
            self._render_transcript(is_loading=True)
        else:
            self.btn_spinner.stop()
            self.set_generating_state(False)
            self._render_transcript(is_loading=False)
        
        if self._chat_state_progress > 0:
            self.state_anim.stop()
            self.state_anim.setEndValue(0.0)
            self.state_anim.start()

    def load_chat(self, chat_dict: dict):
        """نام معادل استاندارد برای بارگذاری یک گفتگو همراه با پاکسازی خودکار چت رهاشده قبلی."""
        self.set_chat(chat_dict)

    def clear_for_new_chat(self):
        # لایه اول پاکسازی و تریگر گفتگوی جدید: حذف چت خالی یا همگام‌سازی حافظه چت قبلی در پس‌زمینه
        old_chat_id = self.current_chat_id
        if old_chat_id:
            self._cleanup_abandoned_chat(old_chat_id)
            self._maybe_request_memory_sync(old_chat_id, min_unsynced=1)

        self.current_chat = None
        self.active_chat_label.setText("گفتگوی جدید")
        self.lang_combo.setEnabled(True)
        self.model_combo.setEnabled(True)
        self.desc_text.clear()
        self._clear_pending_attachments()

        # در حالت گفتگوی جدید، وضعیت اولیه دکمه حافظه از تنظیم سراسری گرفته می‌شود
        self.set_chat_memory_enabled(self.is_global_memory_available())
        
        self.btn_spinner.stop()
        self.set_generating_state(False)
        self._adjust_input_height()
        
        if self._page_loaded:
            self.web_view.page().runJavaScript("initChat([], {});")
            
        self.state_anim.stop()
        self.state_anim.setEndValue(1.0)
        self.state_anim.start()

    def new_chat(self):
        """نام معادل استاندارد برای شروع گفتگوی جدید همراه با پاکسازی خودکار چت رهاشده قبلی."""
        self.clear_for_new_chat()

    def _render_transcript(self, is_loading=False, animate_last=False):
        if not self._page_loaded:
            self._pending_render = True
            return

        try:
            if not self.current_chat or not self.current_chat.get("messages"):
                self.web_view.page().runJavaScript("initChat([], {});")
                self.set_generating_state(False)
                return

            current_chat_id = self.current_chat["id"]
            messages_list = self.current_chat["messages"]

            # تضمین وجود شناسه یکتای عددی پایدار (id) روی تمام پیام‌های موجود در حافظه
            max_seen_id = 0
            for m in messages_list:
                if isinstance(m, dict):
                    raw_mid = m.get("id")
                    if isinstance(raw_mid, int) and not isinstance(raw_mid, bool) and raw_mid > max_seen_id:
                        max_seen_id = raw_mid

            html_parts = []
            user_messages_meta = {}
            
            for idx, msg in enumerate(messages_list):
                raw_mid = msg.get("id")
                if isinstance(raw_mid, int) and not isinstance(raw_mid, bool) and raw_mid > 0:
                    msg_id = raw_mid
                else:
                    max_seen_id += 1
                    msg_id = max_seen_id
                    msg["id"] = msg_id

                rendered_body = self._extract_and_render_message_content(msg, idx, include_chips=True)
                
                if msg.get("role") == "user":
                    raw_full_content = str(msg.get("content", "") or "")
                    raw_editable_text = strip_attached_file_tags_for_display(raw_full_content)
                    has_attachment = bool(msg.get("attachments")) or ("<attached_file" in raw_full_content.lower())
                    user_messages_meta[str(msg_id)] = {
                        "rawText": raw_editable_text,
                        "hasAttachment": has_attachment,
                    }

                    attachments_html = self._build_in_chat_attachments_html(msg.get("attachments", []))
                    edit_btn_html = (
                        f'<div class="user-msg-actions">'
                        f'<button type="button" class="user-edit-btn" title="ویرایش پیام" aria-label="ویرایش پیام" '
                        f'onclick="startUserMessageEdit(event, {msg_id})">'
                        f'<svg viewBox="0 0 24 24">'
                        f'<path d="M12 20h9"></path>'
                        f'<path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path>'
                        f'</svg>'
                        f'</button>'
                        f'</div>'
                    )
                    html_parts.append(
                        f'<div class="user-msg-container" data-idx="{idx}" data-msg-id="{msg_id}">'
                        f'{attachments_html}'
                        f'<div class="user-msg-row">'
                        f'<div class="user-msg-bubble">{rendered_body}</div>'
                        f'{edit_btn_html}'
                        f'</div>'
                        f'</div>'
                    )
                else:
                    is_last_ai = (animate_last and idx == len(messages_list) - 1)
                    msg_class = "ai-msg-content animate-msg" if is_last_ai else "ai-msg-content"
                    
                    variants_html = ""
                    if "variants" in msg and isinstance(msg["variants"], list) and len(msg["variants"]) > 1:
                        total = len(msg["variants"])
                        curr = msg.get("current_variant_idx", 0) + 1
                        
                        prev_disabled = 'pointer-events: none; opacity: 0.3;' if curr <= 1 else ''
                        next_disabled = 'pointer-events: none; opacity: 0.3;' if curr >= total else ''
                        
                        variants_html = f'''
                        <div class="variant-controls" style="margin-right: auto; display: flex; align-items: center; gap: 8px; direction: ltr;">
                            <a href="http://app.action/prev_var/{idx}" class="var-btn" style="{prev_disabled}">❮</a>
                            <span class="var-text">{curr} / {total}</span>
                            <a href="http://app.action/next_var/{idx}" class="var-btn" style="{next_disabled}">❯</a>
                        </div>
                        '''
                    
                    docs_html = self._build_docs_html(msg.get("docs", []), idx)

                    html_parts.append(
                        f'<div class="ai-msg-container" data-idx="{idx}" data-msg-id="{msg_id}">'
                        f'<div class="{msg_class}">{rendered_body}'
                        f'<div id="skeleton-placeholder-{idx}"></div>'
                        f'{docs_html}</div>'
                        f'<div class="actions">'
                        f'<a href="http://app.action/copy/{idx}"><div class="action-icon icon-copy"></div> کپی متن</a>'
                        f'<a href="http://app.action/regen/{idx}"><div class="action-icon icon-regen"></div> پردازش مجدد</a>'
                        f'<a href="http://app.action/pdf/{idx}"><div class="action-icon icon-pdf"></div> دانلود PDF</a>'
                        f'<a href="http://app.action/markdown/{idx}" class="md-export-btn" '
                        f'title="ذخیره پیام به فرمت Markdown (.md)" '
                        f'onclick="onExportMarkdownClick(event, {idx})">'
                        f'<div class="action-icon icon-md"></div> دانلود MD</a>'
                        f'<a href="http://app.action/branch/{idx}"><div class="action-icon icon-branch"></div> شاخه جدید</a>'
                        f'{variants_html}'
                        f'</div></div>'
                    )

            if is_loading:
                html_parts.append(
                    '<div class="ai-msg-container">'
                    '<div class="typing-indicator"><span></span><span></span><span></span></div>'
                    '</div>'
                )

            js_payload = json.dumps(html_parts, ensure_ascii=False)
            js_user_meta = json.dumps(user_messages_meta, ensure_ascii=False)
            is_gen_now = bool(is_loading or self.is_chat_processing(current_chat_id))
            self._is_generating_ui = is_gen_now
            gen_flag_js = "true" if is_gen_now else "false"

            js_code = (
                f"initChat({js_payload}, {js_user_meta}); "
                f"if(typeof window.setGeneratingState === 'function') window.setGeneratingState({gen_flag_js}); "
                f"if(typeof window.renderAllAnalyticalCharts === 'function') window.renderAllAnalyticalCharts();"
            )
            
            if animate_last:
                js_code += get_web_message_animation_js()
                
            self.web_view.page().runJavaScript(js_code)
            
            for (cid, msg_idx) in list(self._skeleton_loaders.keys()):
                if cid == current_chat_id:
                    self._inject_skeleton_into_webview(msg_idx)
        except Exception:
            traceback.print_exc()

    def _inject_skeleton_into_webview(self, msg_idx: int):
        if not self._page_loaded:
            return
        
        actual_theme, _ = storage.get_effective_theme_settings()
        is_dark = (actual_theme == "dark")
        
        base_color = "#2d2d30" if is_dark else "#e6e6e6"
        high_color = "#3e3e42" if is_dark else "#f5f5f5"
        line_color = "rgba(255, 255, 255, 0.04)" if is_dark else "rgba(0, 0, 0, 0.08)"
        
        skeleton_html = f"""
        <div id="subagent-loading-{msg_idx}" style="
            width: 100%; 
            height: 120px; 
            border-radius: 8px; 
            margin-top: 15px;
            background: linear-gradient(90deg, {base_color} 25%, {high_color} 50%, {base_color} 75%);
            background-size: 200% 100%;
            animation: skeletonShimmer 1.5s infinite linear;
            position: relative;
            overflow: hidden;
        ">
            <style>
                @keyframes skeletonShimmer {{
                    0% {{ background-position: 200% 0; }}
                    100% {{ background-position: -200% 0; }}
                }}
            </style>
            <div style="position:absolute; top:20px; right:20px; width:40%; height:15px; border-radius:4px; background:{line_color};"></div>
            <div style="position:absolute; top:50px; right:20px; width:80%; height:12px; border-radius:4px; background:{line_color};"></div>
            <div style="position:absolute; top:75px; right:20px; width:65%; height:12px; border-radius:4px; background:{line_color};"></div>
        </div>
        """
        
        js_code = f"""
            var placeholder = document.getElementById('skeleton-placeholder-{msg_idx}');
            if(placeholder) {{
                placeholder.innerHTML = {json.dumps(skeleton_html)};
                placeholder.style.opacity = 0;
                placeholder.style.transition = "opacity 0.4s ease";
                setTimeout(() => {{ placeholder.style.opacity = 1; }}, 50);
            }}
        """
        self.web_view.page().runJavaScript(js_code)

    def _remove_skeleton_loading(self, chat_id: str, msg_idx: int):
        self._skeleton_loaders.pop((chat_id, msg_idx), None)
        
        if not self._page_loaded or not self.current_chat or self.current_chat["id"] != chat_id:
            return
            
        js_code = f"""
            var placeholder = document.getElementById('skeleton-placeholder-{msg_idx}');
            if(placeholder) {{
                placeholder.style.opacity = 0;
                setTimeout(() => {{ placeholder.innerHTML = ""; }}, 400);
            }}
        """
        self.web_view.page().runJavaScript(js_code)

    def _on_custom_context_action(self, action: str, role: str, idx: int):
        if not self.submit_btn.isEnabled():
            return
            
        if role == "ai":
            if action.startswith("regen:"):
                mode = action.split(":", 1)[1] or "normal"
                self._regenerate_response(idx, mode=mode)
            else:
                self.on_transcript_action(action, idx)
        elif role == "user":
            if action == "copy":
                self._copy_action(idx)
            elif action == "edit":
                self._start_inline_edit_by_index(idx)
            elif action == "resend":
                self._resend_user_message(idx)

    def on_transcript_action(self, action: str, idx: int):
        if not self.submit_btn.isEnabled() and action not in ["prev_var", "next_var"]:
            return
            
        if action == "copy":
            self._copy_action(idx)
        elif action in ("regen", "regenerate"):
            self._regenerate_response(idx, mode="normal")
        elif action == "pdf":
            self._export_pdf_chromium(idx)
        elif action in ("markdown", "md", "export_markdown"):
            self._request_markdown_export(idx)
        elif action == "branch":
            self._branch_chat(idx)
        elif action == "prev_var":
            self._switch_variant(idx, -1)
        elif action == "next_var":
            self._switch_variant(idx, 1)

    def _request_markdown_export(self, idx: int) -> None:
        """اعتبارسنجی ایمن درخواست ذخیره مارک‌داون و انتشار سیگنال `export_markdown_requested` به `main.py`."""
        if not self.current_chat:
            return
        chat_id = str(self.current_chat.get("id", "") or "")
        if self.is_chat_processing(chat_id):
            return
        messages = self.current_chat.get("messages", [])
        if idx < 0 or idx >= len(messages):
            return
        self.export_markdown_requested.emit(int(idx))

    def get_message_export_payload(self, idx: int) -> Optional[dict]:
        """
        استخراج کامل و ایمن داده‌های یک پیام برای تولید خروجی مارک‌داون غنی‌شده در `main.py`:
        شامل متن خام، عنوان گفتگوی فعال، زبان، مدل، `ui_data`، `docs` و لیست استاندارد
        آیتم‌های چک‌لیست همراه با وضعیت واقعی تیک‌خوردگی از حافظه/دیتابیس SQLite.
        """
        if not self.current_chat:
            return None
        messages = self.current_chat.get("messages", [])
        if idx < 0 or idx >= len(messages):
            return None

        msg_data = messages[idx]
        if not isinstance(msg_data, dict):
            return None

        chat_id = str(self.current_chat.get("id", "") or "")
        raw_content = str(msg_data.get("content", "") or "")

        _, extracted_ui = self._parse_all_interactive_blocks(raw_content)
        ui_data = dict(extracted_ui)
        saved_ui_data = msg_data.get("ui_data", {})
        if isinstance(saved_ui_data, dict):
            for k, v in saved_ui_data.items():
                if v:
                    ui_data[k] = v

        # خواندن تازه‌ترین وضعیت تعاملی (از جمله تیک‌های چک‌لیست) از SQLite با پشتیبان حافظه جاری
        ui_state = dict(msg_data.get("ui_state", {})) if isinstance(msg_data.get("ui_state"), dict) else {}
        if chat_id and hasattr(storage, "get_message_ui_state"):
            try:
                db_ui_state = storage.get_message_ui_state(chat_id, idx)
                if isinstance(db_ui_state, dict) and db_ui_state:
                    ui_state.update(db_ui_state)
            except Exception:
                pass

        # ساخت لیست استاندارد آیتم‌های چک‌لیست با وضعیت دقیق تیک‌خوردگی
        checklist_items = []
        raw_checklist = ui_data.get("checklist", [])
        if isinstance(raw_checklist, list) and raw_checklist:
            has_state_key = "checked_tasks" in ui_state and isinstance(ui_state.get("checked_tasks"), list)
            checked_ids = set(str(cid) for cid in ui_state.get("checked_tasks", [])) if has_state_key else set()
            for t_i, task in enumerate(raw_checklist):
                if isinstance(task, dict):
                    task_id = str(task.get("id", f"task_{t_i}"))
                    task_title = str(task.get("title") or task.get("text") or "").strip()
                    default_checked = bool(task.get("checked", False))
                else:
                    task_id = f"task_{t_i}"
                    task_title = str(task or "").strip()
                    default_checked = False

                if not task_title:
                    continue
                is_checked = (task_id in checked_ids) if has_state_key else default_checked
                checklist_items.append({
                    "id": task_id,
                    "title": task_title,
                    "checked": is_checked,
                })

        return {
            "chat_id": chat_id,
            "msg_idx": int(idx),
            "raw_content": raw_content,
            "title": str(self.current_chat.get("title") or "گفتگوی CCR"),
            "language": str(self.current_chat.get("language") or ""),
            "model": str(self.current_chat.get("model") or ""),
            "ui_data": ui_data,
            "ui_state": ui_state,
            "docs": list(msg_data.get("docs", [])) if isinstance(msg_data.get("docs"), list) else [],
            "checklist_items": checklist_items,
        }

    def notify_markdown_export_result(self, success: bool) -> None:
        """نمایش بازخورد سریع روی دکمه ارسال (هم‌الگو با کپی و PDF) در صورت عدم پردازش فعال چت."""
        if not self.current_chat:
            return
        chat_id = str(self.current_chat.get("id", "") or "")
        state = self._get_state(chat_id)
        if not state.get("is_processing"):
            if success:
                self.btn_spinner.trigger_success("✅ MD ذخیره شد")
            else:
                self.btn_spinner.trigger_success("❌ خطا در MD")

    def _switch_variant(self, idx: int, direction: int):
        if not self.current_chat: return
        
        state = self._get_state(self.current_chat["id"])
        if state['is_processing']: return
        
        messages = self.current_chat["messages"]
        if idx < 0 or idx >= len(messages): return
        
        msg = messages[idx]
        if "variants" not in msg: return
        
        current = msg.get("current_variant_idx", 0)
        new_idx = current + direction
        
        if 0 <= new_idx < len(msg["variants"]):
            msg["current_variant_idx"] = new_idx
            target_variant = msg["variants"][new_idx]
            msg["content"] = target_variant["content"]
            
            if "docs" in target_variant:
                msg["docs"] = target_variant["docs"]
            elif "docs" in msg:
                del msg["docs"]

            if "ui_data" in target_variant:
                msg["ui_data"] = target_variant["ui_data"]
            elif "ui_data" in msg:
                del msg["ui_data"]

            if "ui_state" in target_variant:
                msg["ui_state"] = target_variant["ui_state"]
            else:
                msg["ui_state"] = {}
                
            storage.update_chat(self.current_chat)
            self._render_transcript(is_loading=False, animate_last=False)

    def _copy_action(self, idx: int):
        if not self.current_chat or idx < 0 or idx >= len(self.current_chat["messages"]):
            return
        msg_obj = self.current_chat["messages"][idx]
        raw_text, _ = self._parse_all_interactive_blocks(msg_obj.get("content", ""))
        if msg_obj.get("role") == "user":
            raw_text = strip_attached_file_tags_for_display(raw_text)
        QApplication.clipboard().setText(raw_text)
        self.btn_spinner.trigger_success("✅ کپی شد")

    def _branch_chat(self, idx: int):
        if not self.current_chat: return
        messages = self.current_chat["messages"]
        if idx < 0 or idx >= len(messages): return

        branch_messages = messages[:idx+1].copy()
        language = self.current_chat["language"]
        model_name = self.current_chat.get("model", "Deepseek")
        parent_color = self.current_chat.get("color", "#808080")
        parent_title = self.current_chat["title"]

        temp_title = f"شاخه: {parent_title}"
        if len(temp_title) > 30:
            temp_title = temp_title[:27] + "..."

        parent_use_memory = 1 if self.is_chat_memory_enabled() else 0
        try:
            new_chat = storage.create_chat(language, model_name, title=temp_title, use_memory=parent_use_memory)
        except TypeError:
            new_chat = storage.create_chat(language, model_name, title=temp_title)
        new_chat["messages"] = branch_messages
        new_chat["color"] = parent_color
        new_chat["use_memory"] = parent_use_memory
        new_chat["needs_new_title"] = True 
        
        storage.update_chat(new_chat)
        
        self.chat_created.emit(new_chat)
        self.set_chat(new_chat)

    def _export_pdf_chromium(self, idx: int):
        if not self.current_chat: return
        state = self._get_state(self.current_chat["id"])
        
        msg_data = self.current_chat["messages"][idx]
        saved_pdf_path = storage.get_setting("pdf_export_path", "")
        
        if saved_pdf_path and os.path.isdir(saved_pdf_path):
            self.pdf_export_dir = saved_pdf_path
        elif not getattr(self, 'pdf_export_dir', None) or not os.path.isdir(self.pdf_export_dir):
            dir_path = QFileDialog.getExistingDirectory(
                self, "انتخاب پوشه ذخیره خروجی‌ها (PDF و Markdown)"
            )
            if not dir_path: return  
            self.pdf_export_dir = dir_path
            storage.set_setting("pdf_export_path", dir_path)
            self.export_dir_changed.emit(dir_path)

        safe_title = "".join([c for c in self.current_chat["title"] if c.isalpha() or c.isdigit() or c == ' ']).strip().replace(' ', '_')
        if not safe_title: safe_title = "Chat_Export"
            
        msg_number = sum(1 for m in self.current_chat["messages"][:idx+1] if m.get("role") == "assistant")
        file_name = f"{safe_title}_{msg_number}.pdf"
        file_path = os.path.join(self.pdf_export_dir, file_name)

        _, accent = storage.get_effective_theme_settings()
        ac = ACCENTS.get(accent, ACCENTS["red"])
        
        if not state['is_processing']:
            self.btn_spinner.start("ساخت PDF", ac['base'])

        self.pdf_exporter = PdfExporter(self)
        self.pdf_exporter.export_finished.connect(self._finish_pdf_export)
        
        # آماده‌سازی متن تمیز به همراه کارت‌های تحلیلی و چک‌لیست برای خروجی PDF (بدون دکمه‌های Action Chip)
        raw_content = msg_data.get("content", "")
        saved_ui_data = msg_data.get("ui_data", {})
        clean_content, extracted_ui = self._parse_all_interactive_blocks(raw_content)
        ui_data = dict(extracted_ui)
        if isinstance(saved_ui_data, dict):
            for k, v in saved_ui_data.items():
                if v:
                    ui_data[k] = v

        export_content = clean_content
        gen_ui_pdf_html = self._build_generative_ui_html(idx, ui_data, msg_data.get("ui_state", {}), include_chips=False)
        if gen_ui_pdf_html:
            export_content += f"\n\n{gen_ui_pdf_html}"

        if "docs" in msg_data and msg_data["docs"]:
            docs_html = self._build_docs_html(msg_data["docs"])
            export_content += f"\n\n{docs_html}"

        self.pdf_exporter.export_message(export_content, file_path)

    def _finish_pdf_export(self, success: bool, filepath_or_error: str):
        if not self.current_chat: return
        state = self._get_state(self.current_chat["id"])
        
        if not state['is_processing']:
            if success:
                self.btn_spinner.stop(end_text="✅ ذخیره شد")
            else:
                self.btn_spinner.stop(end_text="❌ خطا در PDF")
                QTimer.singleShot(
                    0,
                    lambda err=filepath_or_error: QMessageBox.critical(
                        self, "خطا", f"مشکلی در تولید فایل پیش آمد:\n{err}"
                    )
                )
        
        if hasattr(self, 'pdf_exporter'):
            self.pdf_exporter.deleteLater()
            del self.pdf_exporter

    def _resend_user_message(self, idx: int):
        if not self.current_chat: return
        chat_id = self.current_chat["id"]
        state = self._get_state(chat_id)
        
        if state['is_processing']: return
        
        messages = self.current_chat["messages"]
        if idx < 0 or idx >= len(messages) or messages[idx]["role"] != "user": return

        state['backup_messages'] = messages.copy()
        self.current_chat["messages"] = messages[:idx+1]
        storage.update_chat(self.current_chat)
        
        self._render_transcript(is_loading=True)
        self._dispatch_api_request(
            chat_id,
            include_skill_profile=self.is_skill_profile_enabled(),
            include_memory=self.is_chat_memory_enabled()
        )

    def _regenerate_response(self, idx: int, mode: str = "normal"):
        """
        بازتولید پاسخ هوش مصنوعی با پشتیبانی از ۵ حالت:
        normal (معمولی)، longer (طول بیشتر)، shorter (طول کمتر)، creative (خلاقیت بیشتر) و focused (خلاقیت کمتر).
        """
        if not self.current_chat:
            return
        chat_id = self.current_chat["id"]
        state = self._get_state(chat_id)
        
        if state['is_processing']:
            return
        
        messages = self.current_chat["messages"]
        if idx <= 0 or idx >= len(messages) or messages[idx]["role"] != "assistant":
            return

        selected_mode = str(mode or "normal").strip().lower()
        if selected_mode not in ("normal", "longer", "shorter", "creative", "focused"):
            selected_mode = "normal"

        state['regen_idx'] = idx
        state['regen_mode'] = selected_mode
        msgs_to_send = messages[:idx]
        
        self._render_transcript(is_loading=True)
        self._dispatch_api_request(
            chat_id,
            custom_messages=msgs_to_send,
            regen_mode=selected_mode,
            include_skill_profile=self.is_skill_profile_enabled(),
            include_memory=self.is_chat_memory_enabled()
        )

    def _cancel_request(self):
        """قطع ارتباط ایمن با ترد پردازشی یک چت خاص بدون مسدود کردن کل سیستم یا نابود کردن زودهنگام ترد"""
        if not self.current_chat: return
        chat_id = self.current_chat["id"]
        state = self._get_state(chat_id)
        
        state['is_processing'] = False
        self.btn_spinner.stop()
        
        worker = state.get('worker')
        if worker is not None:
            if hasattr(worker, "cancel"):
                worker.cancel()
            if worker.isRunning() and worker not in self._orphaned_threads:
                self._orphaned_threads.append(worker)
            self._orphaned_threads = [t for t in self._orphaned_threads if t.isRunning()]
            
        state['worker'] = None
        state['thread'] = None

        if state['backup_messages'] is not None:
            self.current_chat["messages"] = state['backup_messages'].copy()
            state['backup_messages'] = None
            storage.update_chat(self.current_chat)
        elif state.get('is_edit_resend'):
            # پیام ویرایش‌شده قبلاً به‌صورت اتمیک ذخیره شده؛ هنگام لغو درخواست آن را حذف نمی‌کنیم
            state['is_edit_resend'] = False
        else:
            if self.current_chat["messages"] and self.current_chat["messages"][-1]["role"] == "user":
                if state['regen_idx'] == -1:
                    popped = self.current_chat["messages"].pop()
                    failed_msg = strip_attached_file_tags_for_display(popped.get("content", ""))
                    self.desc_text.setText(failed_msg)
                    storage.update_chat(self.current_chat)

        state['regen_idx'] = -1
        state['regen_mode'] = 'normal'
        self.set_generating_state(False)
        self._render_transcript(is_loading=False)

    def on_submit(self):
        # بررسی می‌کنیم آیا چتِ در حالِ نمایش، در حال پردازش است؟
        if self.current_chat:
            chat_id = self.current_chat["id"]
            if self._get_state(chat_id)['is_processing']:
                self._cancel_request()
                return
            
        desc = self.desc_text.toPlainText().strip()
        has_attachments = len(self._pending_attachments) > 0

        if not desc and not has_attachments:
            QMessageBox.warning(self, "هشدار", "لطفاً پیام خود را وارد کنید یا فایلی پیوست نمایید.")
            return

        is_new_chat = False
        if self.current_chat is None:
            language = self.lang_combo.currentText()
            model_name = self.model_combo.currentText()

            if not language:
                QMessageBox.warning(self, "هشدار", "لطفاً یک زبان برنامه‌نویسی انتخاب کنید.")
                return
            if not model_name:
                QMessageBox.warning(self, "هشدار", "لطفاً مدل هوش مصنوعی را انتخاب کنید.")
                return

            chat_use_memory_flag = 1 if self.is_chat_memory_enabled() else 0
            try:
                self.current_chat = storage.create_chat(language, model_name, use_memory=chat_use_memory_flag)
            except TypeError:
                self.current_chat = storage.create_chat(language, model_name)
                self.current_chat["use_memory"] = chat_use_memory_flag
            is_new_chat = True

        # آماده‌سازی محتوای متنی (شامل تگ‌های <attached_file ...> برای فایل‌های کد/متن/PDF) و متادیتای سبک دیتابیس
        combined_prompt_text = build_prompt_with_text_attachments(desc, self._pending_attachments)
        db_attachments_meta = [att.to_db_metadata() for att in self._pending_attachments]
        image_data_urls = [
            att.data_url for att in self._pending_attachments
            if att.category == "image" and att.data_url
        ]

        user_msg_record = {
            "role": "user",
            "content": combined_prompt_text,
        }
        if db_attachments_meta:
            user_msg_record["attachments"] = db_attachments_meta

        self.current_chat["messages"].append(user_msg_record)
        chat_id = self.current_chat["id"]
        user_msg_idx = len(self.current_chat["messages"]) - 1

        # ذخیره رشته Base64 باکیفیت تصاویر فقط در حافظه موقت جلسه فعلی (برای ارسال به API بدون سنگین کردن SQLite)
        if image_data_urls:
            self._session_multimodal_cache[(chat_id, user_msg_idx)] = image_data_urls
        
        trigger_title_worker = False
        if is_new_chat:
            trigger_title_worker = True
        elif self.current_chat.get("needs_new_title"):
            trigger_title_worker = True
            self.current_chat["needs_new_title"] = False
            
        storage.update_chat(self.current_chat)
        
        if is_new_chat:
            self.chat_created.emit(self.current_chat)
            self.set_chat(self.current_chat)
            
        self._render_transcript(is_loading=True)
            
        self.desc_text.clear()
        self._clear_pending_attachments()
        self._adjust_input_height()
        
        if self._chat_state_progress > 0:
            self.state_anim.stop()
            self.state_anim.setEndValue(0.0)
            self.state_anim.start()

        if trigger_title_worker:
            title_seed = desc if desc else (
                f"بررسی فایل {db_attachments_meta[0].get('name', '')}" if db_attachments_meta else "گفتگوی جدید"
            )
            self._run_worker(TitleWorker(title_seed, chat_id, self), self.on_title_ready)

        self._dispatch_api_request(
            chat_id,
            include_skill_profile=self.is_skill_profile_enabled(),
            include_memory=self.is_chat_memory_enabled()
        )

    def _dispatch_api_request(
        self,
        chat_id: str,
        custom_messages=None,
        regen_mode: str = "normal",
        include_skill_profile: Optional[bool] = None,
        include_memory: Optional[bool] = None
    ):
        """
        اجرای مستقیم SuggestionWorker (که اکنون زیرکلاس مستقیم QThread است)
        همراه با ساخت Payload چندوجهی استاندارد (متن + تصاویر Base64 در صورت وجود)،
        انتقال پارامتر regen_mode برای بازتولید ۵ حالته و انتقال وضعیت لحظه‌ای
        دکمه ارسال نتایج آزمون (include_skill_profile) و وضعیت اختصاصی حافظه میان‌چتی این گفتگو (include_memory).
        """
        if include_skill_profile is None:
            include_skill_profile = self.is_skill_profile_enabled()
        if include_memory is None:
            include_memory = self.is_chat_memory_enabled()

        state = self._get_state(chat_id)
        state['is_processing'] = True
        state['include_skill_profile'] = bool(include_skill_profile)
        state['include_memory'] = bool(include_memory)
        
        is_active_chat = (self.current_chat and self.current_chat["id"] == chat_id)
        
        if is_active_chat:
            _, accent = storage.get_effective_theme_settings()
            ac = ACCENTS.get(accent, ACCENTS["red"])
            self.btn_spinner.start("توقف", ac['base'])
            self.set_generating_state(True)

        target_chat = storage.get_chat_by_id(chat_id)
        if not target_chat:
            state['is_processing'] = False
            state['is_edit_resend'] = False
            if is_active_chat:
                self.btn_spinner.stop()
                self.set_generating_state(False)
            return

        system_prompt = SYSTEM_PROMPTS.get(target_chat["language"], SYSTEM_PROMPTS["Python"])
        api_messages = [{"role": "system", "content": system_prompt}]
        
        msgs_to_send = custom_messages if custom_messages is not None else target_chat["messages"]
        for m_idx, m in enumerate(msgs_to_send):
            role = m.get("role", "user")
            raw_content = m.get("content", "")

            if role == "user":
                # بررسی وجود تصویر برای این پیام (ابتدا از کش باکیفیت جلسه فعلی، و در صورت عدم وجود از بندانگشتی متادیتا)
                img_urls = self._session_multimodal_cache.get((chat_id, m_idx), [])
                if not img_urls and isinstance(m.get("attachments"), list):
                    img_urls = [
                        att.get("thumbnail")
                        for att in m["attachments"]
                        if isinstance(att, dict) and att.get("category") == "image" and att.get("thumbnail")
                    ]
                payload_content = build_multimodal_message_content(raw_content, img_urls)
                msg_entry = {"role": "user", "content": payload_content}
                if isinstance(m.get("attachments"), list) and m["attachments"]:
                    msg_entry["attachments"] = m["attachments"]
                api_messages.append(msg_entry)
            else:
                api_messages.append({
                    "role": role,
                    "content": raw_content
                })

        current_model_name = target_chat.get("model", "Deepseek")
        actual_model_id = config.AVAILABLE_MODELS.get(current_model_name, config.AVAILABLE_MODELS["Deepseek"])

        try:
            worker = SuggestionWorker(
                api_messages,
                actual_model_id,
                self,
                regen_mode=regen_mode,
                include_skill_profile=bool(include_skill_profile),
                include_memory=bool(include_memory)
            )
        except TypeError:
            # سازگاری معکوس تا پیش از به‌روزرسانی امضای SuggestionWorker در core/workers.py
            try:
                worker = SuggestionWorker(
                    api_messages,
                    actual_model_id,
                    self,
                    regen_mode=regen_mode,
                    include_skill_profile=bool(include_skill_profile)
                )
            except TypeError:
                worker = SuggestionWorker(api_messages, actual_model_id, self, regen_mode=regen_mode)
                worker.include_skill_profile = bool(include_skill_profile)
            worker.include_memory = bool(include_memory)

        worker.chat_id = chat_id
        self._bg_jobs.append(worker)

        def _handle_worker_result(s: bool, r: str, cid: str = chat_id, w=worker):
            if self._get_state(cid).get('worker') is w:
                QTimer.singleShot(0, lambda: self.on_result_ready(s, r, cid))

        worker.result_ready.connect(_handle_worker_result)
        
        def _cleanup_main_job(w=worker, cid=chat_id):
            if w in self._bg_jobs:
                self._bg_jobs.remove(w)
            if w in self._orphaned_threads:
                self._orphaned_threads.remove(w)
            st = self._chat_states.get(cid)
            if st and st.get('worker') is w:
                st['worker'] = None
                st['thread'] = None
            w.deleteLater()

        # سیگنال بومی QThread.finished دقیقاً زمانی صادر می‌شود که متد run به طور کامل در C++ خاتمه یافته است
        worker.finished.connect(_cleanup_main_job)
        
        state['worker'] = worker
        state['thread'] = worker
        
        worker.start()

    def _run_worker(self, worker: QThread, on_finished) -> QThread:
        """
        اجرای مستقیم و ایمن ورکرهای پس‌زمینه مبتنی بر QThread (عنوان، رنگ، روتر تصمیم‌گیرنده و جستجوگر مستندات).
        رفرنس هر ورکر در لیست _bg_jobs نگهداری و صرفاً پس از سیگنال بومی QThread.finished پاکسازی می‌شود.
        """
        self._bg_jobs.append(worker)

        def _safe_callback(*args):
            QTimer.singleShot(0, lambda a=args: on_finished(*a))

        worker.result_ready.connect(_safe_callback)
        
        def _cleanup_job(w=worker):
            if w in self._bg_jobs:
                self._bg_jobs.remove(w)
            w.deleteLater()
                
        worker.finished.connect(_cleanup_job)
        worker.start()
        return worker

    def on_title_ready(self, title: str, chat_id: str):
        try:
            chat = storage.get_chat_by_id(chat_id)
            if chat:
                chat["title"] = title
                storage.update_chat(chat) 
                
                if self.current_chat and self.current_chat["id"] == chat_id:
                    self.current_chat["title"] = title
                    
                self.title_generated.emit(chat_id, title)
        except Exception:
            traceback.print_exc()

    def on_color_ready(self, color_hex: str, chat_id: str):
        try:
            chat = storage.get_chat_by_id(chat_id)
            if chat:
                chat["color"] = color_hex
                storage.update_chat(chat)
                
                if self.current_chat and self.current_chat["id"] == chat_id:
                    self.current_chat["color"] = color_hex
                    
                self.color_generated.emit(chat_id, color_hex)
        except Exception:
            traceback.print_exc()

    def on_doc_decision_ready(self, chat_id: str, msg_idx: int, is_needed: bool):
        try:
            if is_needed:
                ai_response = ""
                if self.current_chat and self.current_chat["id"] == chat_id:
                    if 0 <= msg_idx < len(self.current_chat["messages"]):
                        ai_response = self.current_chat["messages"][msg_idx]["content"]
                else:
                    chat = storage.get_chat_by_id(chat_id)
                    if chat and 0 <= msg_idx < len(chat["messages"]):
                        ai_response = chat["messages"][msg_idx]["content"]
                
                if ai_response:
                    self._run_worker(DocSearchWorker(ai_response, chat_id, msg_idx, self), self.on_docs_ready)
                else:
                    self._remove_skeleton_loading(chat_id, msg_idx)
            else:
                self._remove_skeleton_loading(chat_id, msg_idx)
        except Exception:
            traceback.print_exc()
            self._remove_skeleton_loading(chat_id, msg_idx)

    def on_docs_ready(self, chat_id: str, msg_idx: int, results: list):
        try:
            self._remove_skeleton_loading(chat_id, msg_idx)
            
            if not results:
                return

            chat = storage.get_chat_by_id(chat_id)
            if chat and 0 <= msg_idx < len(chat["messages"]):
                chat["messages"][msg_idx]["docs"] = results
                
                if "variants" in chat["messages"][msg_idx]:
                    curr = chat["messages"][msg_idx].get("current_variant_idx", 0)
                    if 0 <= curr < len(chat["messages"][msg_idx]["variants"]):
                        chat["messages"][msg_idx]["variants"][curr]["docs"] = results
                        
                storage.update_chat(chat) 
                
                is_active = (self.current_chat and self.current_chat["id"] == chat_id)
                if is_active and self._page_loaded:
                    self.current_chat["messages"][msg_idx] = chat["messages"][msg_idx]
                    results_json = json.dumps(results, ensure_ascii=False)
                    
                    js_code = f"""
                        let existing = document.getElementById('docs-container-{msg_idx}');
                        if (existing) existing.remove();
                        
                        appendDocsToMessage({msg_idx}, {results_json});
                        
                        let newDocs = document.querySelector('.ai-msg-container[data-idx="{msg_idx}"] .docs-container');
                        if(newDocs) {{
                            newDocs.style.opacity = 0;
                            newDocs.style.transition = "opacity 0.6s ease-in-out";
                            setTimeout(() => {{ newDocs.style.opacity = 1; }}, 100);
                        }}
                    """
                    self.web_view.page().runJavaScript(js_code)
        except Exception:
            traceback.print_exc()

    def on_result_ready(self, success: bool, result: str, chat_id: str):
        try:
            state = self._get_state(chat_id)
            if not state['is_processing']:
                return
                
            state['is_processing'] = False
            is_active = (self.current_chat and self.current_chat["id"] == chat_id)
            
            target_chat = storage.get_chat_by_id(chat_id)
            if not target_chat:
                return
            
            if success:
                state['backup_messages'] = None 
                state['is_edit_resend'] = False
                regen_idx = state['regen_idx']
                used_regen_mode = state.get('regen_mode', 'normal')

                # استخراج همزمان ۴ کامپوننت پایه و ۵ کامپوننت تحلیلی جدید در لحظه دریافت پاسخ
                clean_text, extracted_ui = self._parse_all_interactive_blocks(result)
                
                if regen_idx >= 0 and regen_idx < len(target_chat["messages"]):
                    msg = target_chat["messages"][regen_idx]
                    if "variants" not in msg:
                        msg["variants"] = [{
                            "content": msg["content"],
                            "docs": msg.get("docs", []),
                            "ui_data": msg.get("ui_data", {}),
                            "ui_state": msg.get("ui_state", {}),
                            "regen_mode": "normal"
                        }]
                        msg["current_variant_idx"] = 0
                        
                    msg["variants"].append({
                        "content": clean_text,
                        "docs": [],
                        "ui_data": extracted_ui,
                        "ui_state": {},
                        "regen_mode": used_regen_mode
                    })
                    msg["current_variant_idx"] = len(msg["variants"]) - 1
                    msg["content"] = clean_text
                    msg["docs"] = [] 
                    msg["ui_data"] = extracted_ui
                    msg["ui_state"] = {}
                    
                    state['regen_idx'] = -1
                    state['regen_mode'] = 'normal'
                    msg_idx = regen_idx
                else:
                    target_chat["messages"].append({
                        "role": "assistant", 
                        "content": clean_text,
                        "ui_data": extracted_ui,
                        "ui_state": {},
                        "variants": [{
                            "content": clean_text,
                            "docs": [],
                            "ui_data": extracted_ui,
                            "ui_state": {},
                            "regen_mode": "normal"
                        }],
                        "current_variant_idx": 0
                    })
                    msg_idx = len(target_chat["messages"]) - 1
                    
                storage.update_chat(target_chat) 

                # تریگر خودکار حافظه میان‌چتی:
                # - در چت فعال: هنگام رسیدن پیام‌های همگام‌نشده به آستانه ۶ پیام (MEMORY_SYNC_MESSAGE_THRESHOLD)
                # - در چتی که کاربر قبلاً از آن خارج شده (پردازش موازی): همگام‌سازی فوری پیام جدید
                sync_threshold = self.MEMORY_SYNC_MESSAGE_THRESHOLD if is_active else 1
                self._maybe_request_memory_sync(chat_id, min_unsynced=sync_threshold)
                
                ai_msg_count = sum(1 for m in target_chat["messages"] if m.get("role") == "assistant")

                if target_chat.get("color", "#808080") == "#808080":
                    self._run_worker(ColorWorker(clean_text, chat_id, self), self.on_color_ready)

                # ثبت وضعیت لودینگ اسکلتی برای این پیام و چت
                self._skeleton_loaders[(chat_id, msg_idx)] = True

                # ساب‌ایجنت‌ها بدون در نظر گرفتن اینکه در کدام چت هستید به صورت ایمن اجرا می‌شوند
                if ai_msg_count <= 1:
                    self._run_worker(DocSearchWorker(clean_text, chat_id, msg_idx, self), self.on_docs_ready)
                else:
                    self._run_worker(DocDecisionWorker(clean_text, chat_id, msg_idx, self), self.on_doc_decision_ready)

                # آپدیت رابط کاربری فقط در صورتی که کاربر در حال مشاهده این چت باشد
                if is_active:
                    self.current_chat = target_chat
                    self.set_generating_state(False)
                    self._render_transcript(is_loading=False, animate_last=True)
                    self.btn_spinner.stop()
                    
                if hasattr(self.window(), 'notification_manager'):
                    self.window().notification_manager.notify_if_minimized(
                        "اتاق فرمان برنامه‌نویسی",
                        "پاسخ جدید هوش مصنوعی آماده است!"
                    )

            else:
                if state['backup_messages'] is not None:
                    target_chat["messages"] = state['backup_messages'].copy()
                    state['backup_messages'] = None
                    storage.update_chat(target_chat)
                elif state.get('is_edit_resend'):
                    # در صورت خطای ارتباط پس از ویرایش، متن ویرایش‌شده کاربر حفظ می‌شود تا بتواند مجدداً تلاش کند
                    state['is_edit_resend'] = False
                else:
                    if target_chat["messages"] and target_chat["messages"][-1]["role"] == "user":
                        if state['regen_idx'] == -1:
                            popped = target_chat["messages"].pop()
                            failed_msg = strip_attached_file_tags_for_display(popped.get("content", ""))
                            storage.update_chat(target_chat)
                            if is_active:
                                self.desc_text.setText(failed_msg)

                state['regen_idx'] = -1
                state['regen_mode'] = 'normal'
                
                if is_active:
                    self.current_chat = target_chat
                    self.set_generating_state(False)
                    self._render_transcript(is_loading=False)
                    self.btn_spinner.stop()
                    QTimer.singleShot(
                        50,
                        lambda err=result: QMessageBox.critical(
                            self, "خطای ارتباط", "ارتباط با سرور در یکی از چت‌ها برقرار نشد.\n\n" + str(err)
                        )
                    )
                else:
                    # اگر خطای شبکه در چتی رخ داده که کاربر قبلاً از آن خارج شده است و اکنون خالی مانده، فوراً پاکسازی شود
                    if not target_chat.get("messages"):
                        self._cleanup_abandoned_chat(chat_id)
        except Exception:
            traceback.print_exc()


# نام معادل برای سازگاری کامل با مستندات فنی (ChatPanel / ChatWidget)
ChatPanel = ChatWidget