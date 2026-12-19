"""
لایه رابط کاربری (Presentation Layer) - کنترلر نمای وب گفتگو (مسیر: ui/chat/view_controller.py)

مسئولیت‌ها:
۱. میزبانی `ChatWebView` (`QWebEngineView`)، `InteractiveWebPage` (`CustomWebPage`)،
   پل ارتباطی `ChatWebBridge` (`WebEngineBridge`) و کانال `QWebChannel`.
۲. تولید و بارگذاری امن فایل موقت `%TEMP%/ccr_runtime/_chat_view_runtime.html` از `utils/template.py`
   با تزریق `<base href>` به پوشه `resources/` و استخراج ایمن `qwebchannel.js` بدون نوشتن در `resources/`.
۳. نگهداری صف دستورات جاوااسکریپت پیش از `loadFinished` (`_pending_js_queue`)
   تا هیچ فراخوانی `runJavaScript` (تم، وضعیت تولید، رندر پیام‌ها و...) گم نشود.
۴. ایزولاسیون کامل دستورات جاوااسکریپت در IIFE جهت جلوگیری از تداخل اسکوپ و `SyntaxError`.
۵. مدیریت منوی راست‌کلیک هوشمند هماهنگ با تم و هدایت تمام رویدادهای وب از طریق سیگنال‌های `PySide6`.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import unquote

from PySide6.QtCore import QFile, QIODevice, Qt, QUrl, QUrlQuery, Signal
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QMenu, QVBoxLayout, QWidget

try:
    from PySide6.QtWebChannel import QWebChannel
except ImportError:
    QWebChannel = None

from ui.animations import get_web_message_animation_js
from ui.chat.styles import (
    WEB_EXTRA_STYLES_CSS,
    build_context_menu_stylesheet,
    build_skeleton_html,
    build_web_dynamic_theme_css,
    get_chat_theme_tokens,
)
from ui.web_engine import CustomWebPage, WebEngineBridge
from ui.widgets import get_theme_icon
from utils.template import HTML_TEMPLATE


def _resolve_project_root() -> str:
    """تشخیص مسیر ریشه پروژه در هر دو حالت اجرای سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _resolve_resources_dir() -> str:
    """تشخیص مسیر پوشه `resources/` سازگار با `sys.frozen` و `sys._MEIPASS`."""
    primary = os.path.join(_resolve_project_root(), "resources")
    if getattr(sys, "frozen", False):
        if os.path.isdir(os.path.join(primary, "assets")) or os.path.isdir(os.path.join(primary, "icons")):
            return primary
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = os.path.join(str(meipass), "resources")
            if os.path.isdir(bundled):
                return bundled
    return primary


def _resolve_runtime_dir() -> Path:
    """مسیر امن و قابل نوشتن فایل‌های HTML/JS موقت زمان اجرا درون `%TEMP%/ccr_runtime`."""
    runtime_dir = Path(tempfile.gettempdir()) / "ccr_runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    return runtime_dir


def _inject_base_href(html_content: str, resources_dir: str) -> str:
    """
    تزریق ایمن تگ `<base href="file:///.../resources/">` بلافاصله پس از `<head>`
    تا فایل‌های runtime داخل `%TEMP%` تمام فایل‌های `assets/*` و `icons/*` را از `resources/` بخوانند.
    """
    if not html_content or re.search(r"<base\b", html_content, flags=re.IGNORECASE):
        return html_content
    base_uri = Path(resources_dir).resolve().as_uri().rstrip("/") + "/"
    base_tag = f'\n    <base href="{html.escape(base_uri, quote=True)}">'
    replaced, count = re.subn(
        r"(<head\b[^>]*>)",
        lambda m: m.group(1) + base_tag,
        html_content,
        count=1,
        flags=re.IGNORECASE,
    )
    return replaced if count > 0 else (base_tag + html_content)


_PROJECT_ROOT: str = _resolve_project_root()


def _safe_js_json(value: Any) -> str:
    """سریال‌سازی ایمن JSON برای تزریق درون جاوااسکریپت بدون شکست تگ‌ها یا جداکننده‌های خط یونیکد."""
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


class InteractiveWebPage(CustomWebPage):
    """
    گسترش کلاس CustomWebPage برای پشتیبانی از:
    ۱. درخواست‌های بازتولید ۵ حالته (`http://app.action/regenerate?idx=...&mode=...`) با QUrlQuery
    ۲. درخواست‌های استاندارد نوار ابزار (`http://app.action/<action>/<idx>`)
    ۳. درخواست‌های تعاملی Generative UI و ویرایش پیام دارای Payload جیسون
    """

    interactive_action_requested = Signal(str, int, dict)
    regenerate_mode_requested = Signal(int, str)

    def acceptNavigationRequest(
        self,
        url: QUrl,
        _type: QWebEnginePage.NavigationType,
        isMainFrame: bool,
    ) -> bool:
        if url.scheme() in ("http", "https", "app.action") and (
            url.host() == "app.action" or url.scheme() == "app.action"
        ):
            encoded_path = url.path(QUrl.ComponentFormattingOption.FullyEncoded)
            path_parts = [p for p in encoded_path.strip("/").split("/") if p]
            if url.scheme() == "app.action" and url.host():
                path_parts = [url.host()] + path_parts

            query = QUrlQuery(url)

            # ۱. بازتولید چندحالته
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

            # ۲. مسیرهای کلاسیک و تعاملی مبتنی بر Path
            if len(path_parts) >= 2:
                action = path_parts[0]
                try:
                    idx = int(path_parts[1])
                except ValueError:
                    idx = -1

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
                    norm_action = action.strip().lower()
                    if norm_action in self._MARKDOWN_ACTIONS:
                        if idx >= 0:
                            self.export_markdown_requested.emit(idx)
                    else:
                        self.action_requested.emit(action, idx)
            return False

        if _type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked and url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
            return False

        if (
            _type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
            and url.scheme() == "file"
        ):
            return False

        return super().acceptNavigationRequest(url, _type, isMainFrame)


class ChatWebView(QWebEngineView):
    """مرورگر شخصی‌سازی‌شده برای مدیریت منوی راست‌کلیک هوشمند و هدایت Drag & Drop فایل."""

    custom_action_requested = Signal(str, str, int)
    files_dropped = Signal(list)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData() and event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData() and event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData() and event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.files_dropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = self.createStandardContextMenu()
        if not menu:
            return

        tokens = get_chat_theme_tokens()
        theme_mode = tokens["theme_mode"]
        menu_css = build_context_menu_stylesheet(tokens)
        menu.setStyleSheet(menu_css)

        unwanted_actions = [
            QWebEnginePage.WebAction.Back,
            QWebEnginePage.WebAction.Forward,
            QWebEnginePage.WebAction.SavePage,
            QWebEnginePage.WebAction.ViewSource,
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

        if ctx_type in ("ai", "user"):
            menu.addSeparator()

            if ctx_type == "ai":
                copy_act = QAction(get_theme_icon("Copy.svg", theme_mode), "کپی متن", self)
                copy_act.triggered.connect(
                    lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("copy", "ai", x)
                )
                menu.addAction(copy_act)

                regen_icon = get_theme_icon("Reprocessing.svg", theme_mode)
                regen_act = QAction(regen_icon, "پردازش مجدد (معمولی)", self)
                regen_act.triggered.connect(
                    lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("regen:normal", "ai", x)
                )
                menu.addAction(regen_act)

                regen_submenu = QMenu("پردازش مجدد پیشرفته", menu)
                regen_submenu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                regen_submenu.setIcon(regen_icon)
                regen_submenu.setStyleSheet(menu_css)
                for mode_key, mode_label in (
                    ("longer", "طول بیشتر (مفصل‌تر)"),
                    ("shorter", "طول کمتر (خلاصه و تیتروار)"),
                    ("creative", "خلاقیت بیشتر (نوآورانه)"),
                    ("focused", "خلاقیت کمتر (دقیق و استاندارد)"),
                ):
                    sub_act = QAction(mode_label, regen_submenu)
                    sub_act.triggered.connect(
                        lambda checked=False, m=mode_key, x=ctx_idx: self.custom_action_requested.emit(f"regen:{m}", "ai", x)
                    )
                    regen_submenu.addAction(sub_act)
                menu.addMenu(regen_submenu)

                pdf_act = QAction(get_theme_icon("File-down.svg", theme_mode), "دانلود PDF", self)
                pdf_act.triggered.connect(
                    lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("pdf", "ai", x)
                )
                menu.addAction(pdf_act)

                md_icon_file = (
                    "Markdown.svg"
                    if os.path.exists(os.path.join(_resolve_resources_dir(), "icons", "Markdown.svg"))
                    else "File-down.svg"
                )
                md_act = QAction(get_theme_icon(md_icon_file, theme_mode), "دانلود MD", self)
                md_act.triggered.connect(
                    lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("markdown", "ai", x)
                )
                menu.addAction(md_act)

                branch_act = QAction(get_theme_icon("branch.svg", theme_mode), "شاخه جدید", self)
                branch_act.triggered.connect(
                    lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("branch", "ai", x)
                )
                menu.addAction(branch_act)

            elif ctx_type == "user":
                copy_act = QAction(get_theme_icon("Copy.svg", theme_mode), "کپی متن", self)
                copy_act.triggered.connect(
                    lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("copy", "user", x)
                )
                menu.addAction(copy_act)

                edit_act = QAction(get_theme_icon("Reprocessing.svg", theme_mode), "ویرایش پیام", self)
                edit_act.triggered.connect(
                    lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("edit", "user", x)
                )
                menu.addAction(edit_act)

                resend_act = QAction(get_theme_icon("Reprocessing.svg", theme_mode), "ارسال مجدد", self)
                resend_act.triggered.connect(
                    lambda checked=False, x=ctx_idx: self.custom_action_requested.emit("resend", "user", x)
                )
                menu.addAction(resend_act)

        menu.exec(event.globalPos())
        menu.deleteLater()


class ChatWebBridge(WebEngineBridge):
    """پل ارتباطی استاندارد میان نمای وب گفتگو و لایه پایتون."""
    pass


class ChatViewController(QWidget):
    """
    کنترلر یکپارچه نمای وب گفتگو با صف ایمن دستورات پیش از `loadFinished`
    و ترجمه تمامی رویدادهای وب و پل `QWebChannel` به سیگنال‌های `PySide6`.
    """

    page_ready = Signal()
    action_requested = Signal(str, int)
    interactive_action_requested = Signal(str, int, dict)
    regenerate_mode_requested = Signal(int, str)
    custom_context_action_requested = Signal(str, str, int)
    files_dropped = Signal(list)
    edit_message_requested = Signal(int, str)
    export_pdf_requested = Signal(int)
    export_markdown_requested = Signal(int)
    code_copied = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._page_loaded: bool = False
        self._pending_js_queue: List[str] = []
        self._is_generating_ui: bool = False
        self.web_channel = None

        self.web_bridge = ChatWebBridge(self)
        self.web_bridge.edit_message_requested.connect(self.edit_message_requested.emit)
        self.web_bridge.export_pdf_requested.connect(self.export_pdf_requested.emit)
        self.web_bridge.export_markdown_requested.connect(self.export_markdown_requested.emit)
        self.web_bridge.code_copied.connect(self.code_copied.emit)

        self._build_ui()

    @property
    def is_loaded(self) -> bool:
        return self._page_loaded

    @staticmethod
    def _configure_web_engine_font_settings(web_view: QWebEngineView) -> None:
        try:
            settings = web_view.settings()
            settings.setFontSize(QWebEngineSettings.FontSize.DefaultFontSize, 15)
            settings.setFontSize(QWebEngineSettings.FontSize.DefaultFixedFontSize, 13)
            settings.setFontSize(QWebEngineSettings.FontSize.MinimumFontSize, 10)
            settings.setFontSize(QWebEngineSettings.FontSize.MinimumLogicalFontSize, 10)
            settings.setAttribute(
                QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,
                True,
            )
        except Exception:
            pass

    @staticmethod
    def _prepare_webchannel_scripts(resources_dir: str) -> str:
        """
        آماده‌سازی اسکریپت `qwebchannel.js` بدون نوشتن در `resources/`
        (اولویت با فایل موجود در `resources/assets/`، سپس استخراج در `%TEMP%/ccr_runtime/`
        و در نهایت پشتیبان `qrc:///`) و ساخت اسکریپت اتصال `window.ccrBridge`.
        """
        if QWebChannel is None:
            return ""

        script_tag = ""
        bundled_js = Path(resources_dir) / "assets" / "qwebchannel.js"
        try:
            if bundled_js.is_file() and bundled_js.stat().st_size > 0:
                script_tag = '<script src="assets/qwebchannel.js"></script>'
        except OSError:
            script_tag = ""

        if not script_tag:
            try:
                qfile = QFile(":/qtwebchannel/qwebchannel.js")
                if qfile.open(QIODevice.OpenModeFlag.ReadOnly):
                    try:
                        raw_bytes = bytes(qfile.readAll())
                    finally:
                        qfile.close()
                    if raw_bytes:
                        target_js = _resolve_runtime_dir() / "qwebchannel.js"
                        if not target_js.is_file() or target_js.stat().st_size != len(raw_bytes):
                            target_js.write_bytes(raw_bytes)
                        script_uri = html.escape(target_js.resolve().as_uri(), quote=True)
                        script_tag = f'<script src="{script_uri}"></script>'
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

    def _load_base_html_safely(self, final_html: str, resources_dir: str) -> None:
        """بارگذاری قالب پایه از فایل موقت `%TEMP%/ccr_runtime/_chat_view_runtime.html` با `<base href>`."""
        html_with_base = _inject_base_href(final_html, resources_dir)
        try:
            runtime_dir = _resolve_runtime_dir()
            cache_file = runtime_dir / "_chat_view_runtime.html"
            cache_file.write_text(html_with_base, encoding="utf-8")
            self.web_view.setUrl(QUrl.fromLocalFile(str(cache_file)))
        except Exception:
            base_url = QUrl.fromLocalFile(str(Path(resources_dir).resolve()) + os.sep)
            self.web_view.setHtml(final_html, base_url)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.web_view = ChatWebView(self)
        self._configure_web_engine_font_settings(self.web_view)

        self.web_page = InteractiveWebPage(self.web_view)
        self.web_page.action_requested.connect(self.action_requested.emit)
        self.web_page.export_markdown_requested.connect(self.export_markdown_requested.emit)
        self.web_page.interactive_action_requested.connect(self.interactive_action_requested.emit)
        self.web_page.regenerate_mode_requested.connect(self.regenerate_mode_requested.emit)
        self.web_view.custom_action_requested.connect(self.custom_context_action_requested.emit)
        self.web_view.files_dropped.connect(self.files_dropped.emit)

        self.web_page.setBackgroundColor(Qt.GlobalColor.transparent)
        if QWebChannel is not None:
            self.web_channel = QWebChannel(self.web_page)
            self.web_channel.registerObject("ccrBridge", self.web_bridge)
            self.web_channel.registerObject("bridge", self.web_bridge)
            self.web_page.setWebChannel(self.web_channel)
        self.web_view.setPage(self.web_page)
        self.web_view.loadFinished.connect(self._on_load_finished)

        resources_dir = _resolve_resources_dir()
        modified_template = HTML_TEMPLATE.replace("</style>", WEB_EXTRA_STYLES_CSS + "\n</style>", 1)
        initial_font_css = build_web_dynamic_theme_css()
        final_html = modified_template.replace("/*DYNAMIC_FONT*/", initial_font_css)

        webchannel_head_scripts = self._prepare_webchannel_scripts(resources_dir)
        if webchannel_head_scripts and "</head>" in final_html:
            final_html = final_html.replace("</head>", webchannel_head_scripts + "\n</head>", 1)

        self._load_base_html_safely(final_html, resources_dir)
        layout.addWidget(self.web_view, stretch=1)

    def _on_load_finished(self, ok: bool) -> None:
        self._page_loaded = True
        self.apply_theme()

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

        # اجرای ترتیبی تمام دستورات جاوااسکریپت معلق پیش از آماده شدن صفحه
        if self._pending_js_queue:
            queued = list(self._pending_js_queue)
            self._pending_js_queue.clear()
            for js_cmd in queued:
                self.web_view.page().runJavaScript(js_cmd)

        self.set_generating_state(self._is_generating_ui)
        self.page_ready.emit()

    # ---------------------------------------------------------------
    # متدهای عمومی ارسال دستور به نمای وب (با پشتیبانی از صف پیش از لود)
    # ---------------------------------------------------------------

    def run_js(self, js_code: str, *, queue_if_not_loaded: bool = True) -> None:
        if not js_code:
            return
        if self._page_loaded:
            self.web_view.page().runJavaScript(js_code)
        elif queue_if_not_loaded:
            self._pending_js_queue.append(js_code)

    def apply_theme(self) -> str:
        """به‌روزرسانی متغیرهای CSS تم و فونت در صفحه وب و بازرندر رنگ نمودارها درون اسکوپ ایزوله."""
        css = build_web_dynamic_theme_css()
        if self._page_loaded:
            css_json = _safe_js_json(css)
            js_code = (
                "(() => {\n"
                "    const df = document.getElementById('dynamic-font');\n"
                f"    if (df) df.innerHTML = {css_json};\n"
                "    if (typeof window.refreshAllChartsTheme === 'function') window.refreshAllChartsTheme();\n"
                "})();"
            )
            self.web_view.page().runJavaScript(js_code)
        return css

    def set_generating_state(self, is_generating: bool) -> None:
        self._is_generating_ui = bool(is_generating)
        flag_js = "true" if self._is_generating_ui else "false"
        self.run_js(
            f"if(typeof window.setGeneratingState === 'function') window.setGeneratingState({flag_js});",
            queue_if_not_loaded=False,
        )

    def cancel_active_edit(self) -> None:
        self.run_js(
            "if(typeof window.cancelActiveUserEdit === 'function') window.cancelActiveUserEdit();",
            queue_if_not_loaded=False,
        )

    def start_inline_edit_by_msg_id(self, msg_id: int) -> None:
        if msg_id > 0:
            self.run_js(
                f"if(typeof startUserMessageEdit === 'function') startUserMessageEdit(null, {int(msg_id)});",
                queue_if_not_loaded=False,
            )

    def clear_transcript(self) -> None:
        self._pending_js_queue.clear()
        self.run_js("initChat([], {});", queue_if_not_loaded=False)

    def render_transcript(
        self,
        html_parts: List[str],
        user_messages_meta: Dict[str, Dict[str, Any]],
        is_generating: bool,
        animate_last: bool = False,
    ) -> None:
        """ارسال کل تاریخچه رندرشده به تابع `initChat` در نمای وب."""
        self._is_generating_ui = bool(is_generating)
        js_payload = _safe_js_json(html_parts)
        js_user_meta = _safe_js_json(user_messages_meta)
        gen_flag_js = "true" if self._is_generating_ui else "false"

        js_code = (
            f"initChat({js_payload}, {js_user_meta}); "
            f"if(typeof window.setGeneratingState === 'function') window.setGeneratingState({gen_flag_js}); "
            f"if(typeof window.renderAllAnalyticalCharts === 'function') window.renderAllAnalyticalCharts();"
        )
        if animate_last:
            js_code += get_web_message_animation_js()

        if not self._page_loaded:
            # در صورت تکرار رندر پیش از لود، فقط تازه‌ترین initChat را در صف نگه می‌داریم
            self._pending_js_queue = [
                cmd for cmd in self._pending_js_queue if not cmd.startswith("initChat(")
            ]
        self.run_js(js_code, queue_if_not_loaded=True)

    def inject_skeleton(self, msg_idx: int) -> None:
        try:
            safe_idx = int(msg_idx)
        except (TypeError, ValueError):
            return
        if safe_idx < 0:
            return

        skeleton_html = build_skeleton_html(safe_idx)
        skeleton_json = _safe_js_json(skeleton_html)
        js_code = (
            "(() => {\n"
            f"    const placeholder = document.getElementById('skeleton-placeholder-{safe_idx}');\n"
            "    if (placeholder) {\n"
            f"        placeholder.innerHTML = {skeleton_json};\n"
            "        placeholder.style.opacity = 0;\n"
            '        placeholder.style.transition = "opacity 0.4s ease";\n'
            "        setTimeout(() => { placeholder.style.opacity = 1; }, 50);\n"
            "    }\n"
            "})();"
        )
        self.run_js(js_code, queue_if_not_loaded=True)

    def remove_skeleton(self, msg_idx: int) -> None:
        try:
            safe_idx = int(msg_idx)
        except (TypeError, ValueError):
            return
        if safe_idx < 0:
            return

        js_code = (
            "(() => {\n"
            f"    const placeholder = document.getElementById('skeleton-placeholder-{safe_idx}');\n"
            "    if (placeholder) {\n"
            "        placeholder.style.opacity = 0;\n"
            '        setTimeout(() => { placeholder.innerHTML = ""; }, 400);\n'
            "    }\n"
            "})();"
        )
        self.run_js(js_code, queue_if_not_loaded=False)

    def append_docs(self, msg_idx: int, results: List[Dict[str, Any]]) -> None:
        try:
            safe_idx = int(msg_idx)
        except (TypeError, ValueError):
            return
        if safe_idx < 0:
            return

        results_json = _safe_js_json(results)
        js_code = (
            "(() => {\n"
            f"    const existing = document.getElementById('docs-container-{safe_idx}');\n"
            "    if (existing) existing.remove();\n"
            "    if (typeof appendDocsToMessage === 'function') {\n"
            f"        appendDocsToMessage({safe_idx}, {results_json});\n"
            "    }\n"
            f"    const newDocs = document.querySelector('.ai-msg-container[data-idx=\"{safe_idx}\"] .docs-container');\n"
            "    if (newDocs) {\n"
            "        newDocs.style.opacity = 0;\n"
            '        newDocs.style.transition = "opacity 0.6s ease-in-out";\n'
            "        setTimeout(() => { newDocs.style.opacity = 1; }, 100);\n"
            "    }\n"
            "})();"
        )
        self.run_js(js_code, queue_if_not_loaded=False)


__all__ = [
    "InteractiveWebPage",
    "ChatWebView",
    "ChatWebBridge",
    "ChatViewController",
]