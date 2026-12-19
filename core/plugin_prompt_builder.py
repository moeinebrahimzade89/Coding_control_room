"""
لایه هسته و منطق برنامه (Core Layer) - معماری لایه‌بندی شده (مسیر: core/plugin_prompt_builder.py)

منبع یکتا و مستقل از رابط کاربری برای نگهداری و تولید پرامپت مهندسی‌شده انگلیسی
جهت ساخت افزونه‌های پایتونی استاندارد و آماده نصب (`.zip`) برای نرم‌افزار «اتاق فرمان برنامه‌نویسی (CCR)».

ویژگی‌های معماری:
۱. وابستگی صرفاً به کتابخانه استاندارد پایتون (`typing`) جهت امکان تست مستقل از Qt و نگهداری آسان.
۲. همگام‌سازی ۱۰۰٪ دقیق با کد واقعی `core/plugin_api.py`، `core/plugin_manager.py` و محیط `PySide6` برنامه
   (شامل امضای دقیق متدهای `BasePlugin` و `PluginContext`، کلیدهای `get_theme_tokens()` و محدودیت‌های `.zip`).
۳. پویاسازی ساختاریافته پرامپت بر اساس ایده اختیاری کاربر، قابلیت‌های انتخاب‌شده و گزینه اسکریپت بسته‌بندی `.zip`.
۴. ارائه تابع `get_prompt_stats` برای محاسبه تعداد کاراکتر، کلمه و برآورد تقریبی توکن در پیش‌نمایش UI.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple


# ===================================================================
# ۱. نسخه قالب پرامپت و فهرست سفید کتابخانه‌های محیط اجرایی CCR
# ===================================================================

PROMPT_SCHEMA_VERSION: str = "1.0.0"

# فهرست پرکاربردترین ماژول‌های کتابخانه استاندارد پایتون (بدون نیاز به نصب خارجی)
ALLOWED_STDLIB_MODULES: Tuple[str, ...] = (
    "base64",
    "calendar",
    "collections",
    "csv",
    "dataclasses",
    "datetime",
    "decimal",
    "difflib",
    "enum",
    "functools",
    "hashlib",
    "hmac",
    "html",
    "io",
    "itertools",
    "json",
    "logging",
    "math",
    "os",
    "pathlib",
    "random",
    "re",
    "secrets",
    "statistics",
    "string",
    "textwrap",
    "time",
    "typing",
    "urllib.error",
    "urllib.parse",
    "urllib.request",
    "uuid",
    "zipfile",
)

# کتابخانه‌های واقعی و تاییدشده موجود در محیط اجرایی CCR (بدون نیاز به pip install)
ALLOWED_APP_LIBRARIES: Tuple[str, ...] = (
    "PySide6.QtWidgets",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "core.plugin_api",
    "requests",
    "markdown",
)


# ===================================================================
# ۲. مشخصات مرجع چهار قابلیت مجاز افزونه (CAPABILITY_SPECS)
#    کاملاً منطبق بر ثابت‌های core/plugin_api.py
# ===================================================================

CAPABILITY_SPECS: Dict[str, Dict[str, str]] = {
    "sidebar_panel": {
        "label_fa": "پنل کناری",
        "short_desc_fa": "افزودن آیکون در نوار سمت چپ و نمایش ویجت اختصاصی درون کشو",
        "prompt_instruction_en": (
            "`sidebar_panel`: Register `\"sidebar_panel\"` in `manifest.json`, provide a clean minimal "
            "`icon.svg` file, and implement `create_widget(self, context: PluginContext) -> Optional[QWidget]` "
            "returning a responsive RTL `PySide6.QtWidgets.QWidget` suited for CCR's left drawer."
        ),
    },
    "chat_hook": {
        "label_fa": "هوک گفتگو",
        "short_desc_fa": "مداخله کنترل‌شده در System Prompt، پیام کاربر و پاسخ نهایی مدل",
        "prompt_instruction_en": (
            "`chat_hook`: Register `\"chat_hook\"` in `manifest.json` and override only the needed hook(s) "
            "among `modify_system_prompt(self, prompt: str, context: PluginContext) -> str`, "
            "`on_before_send(self, user_text: str, context: PluginContext) -> str`, and "
            "`on_after_response(self, response_text: str, context: PluginContext) -> str`, "
            "always preserving existing XML tags such as `<user_skill_profile>` and `<user_memory>`."
        ),
    },
    "ai_tool": {
        "label_fa": "ابزار هوش مصنوعی",
        "short_desc_fa": "ثبت ابزار قابل فراخوانی توسط مدل هوش مصنوعی (Function Calling)",
        "prompt_instruction_en": (
            "`ai_tool`: Register `\"ai_tool\"` in `manifest.json` and implement both "
            "`get_ai_tools(self, context: PluginContext) -> List[Dict[str, Any]]` (strict OpenAI function "
            "calling schema with tool name matching `^[a-zA-Z0-9_-]{1,64}$`) and "
            "`execute_tool(self, name: str, args: Dict[str, Any], context: PluginContext) -> str` "
            "returning a safe string result without raising uncaught exceptions."
        ),
    },
    "settings_widget": {
        "label_fa": "ویجت تنظیمات",
        "short_desc_fa": "ارائه بخش تنظیمات اختصاصی افزونه درون پنل مدیریت افزونه‌ها",
        "prompt_instruction_en": (
            "`settings_widget`: Register `\"settings_widget\"` in `manifest.json` and implement "
            "`create_settings_widget(self, context: PluginContext) -> Optional[QWidget]` returning a "
            "clean RTL settings `QWidget` that loads and saves all preferences via "
            "`context.get_setting(...)` and `context.set_setting(...)`."
        ),
    },
}

_VALID_CAPABILITY_KEYS: Tuple[str, ...] = tuple(CAPABILITY_SPECS.keys())


# ===================================================================
# ۳. قالب اصلی پرامپت مهندسی‌شده انگلیسی (BASE_PLUGIN_CREATOR_PROMPT)
#    شامل هر ۸ بخش الزامی و همسان با core/plugin_api.py و core/plugin_manager.py
# ===================================================================

BASE_PLUGIN_CREATOR_PROMPT: str = """# Role & Objective
You are a Senior Python and PySide6 (Qt 6) Desktop Software Engineer. Your task is to design and implement a **complete, production-ready, zero-crash Python plugin** for the desktop application **CCR (Code Command Room / اتاق فرمان برنامه‌نویسی)**, ready to be packaged as a `.zip` file and installed immediately through CCR's Plugin Manager.

{{USER_IDEA_SECTION}}

{{CAPABILITIES_SECTION}}

---

## 1. Strict Output & Completeness Contract
- Deliver **100% complete, runnable code** with ZERO placeholders, ZERO `TODO` comments, ZERO ellipsis (`...`), and ZERO stub methods (`pass` in place of real logic).
- Provide every required file in its own clearly labeled fenced code block in this exact order:
  1. `manifest.json` (valid JSON, no comments, no trailing commas)
  2. `icon.svg` (ONLY if `"sidebar_panel"` is included in `capabilities`; omit otherwise)
  3. `plugin.py` (put ALL plugin logic, helper classes, and widgets cleanly inside this single Python file so it works cleanly with `importlib.util.spec_from_file_location` without relying on `sys.path`)
  4. `build_zip.py` (ONLY if requested in the packaging section below)
- Keep explanations concise and practical. Focus on producing flawless, install-ready files.

---

## 2. Strict Library Whitelist & Forbidden Third-Party Dependencies
CCR's plugin runtime does **NOT** run `pip install` for plugins. Importing any unapproved third-party package will fail immediately and quarantine the plugin.

- **CRITICAL GUI FRAMEWORK RULE:** CCR runs on **PySide6** (Qt 6), **NOT** `PyQt6` and **NOT** `PyQt5`.
  - ALWAYS import Qt classes from `PySide6.QtWidgets`, `PySide6.QtCore`, and `PySide6.QtGui`.
  - ALWAYS use `Signal` and `Slot` from `PySide6.QtCore` (NEVER `pyqtSignal` or `pyqtSlot`).
  - NEVER import `PyQt6` or `PyQt5` — doing so will cause `ModuleNotFoundError` or `QWidget` type-check quarantine.
- **Approved Imports ONLY:**
  1. **Python Standard Library:** `{stdlib_list}` (and other built-in Python 3.10+ standard library modules).
  2. **CCR Core Plugin Contract:** `core.plugin_api` (`BasePlugin`, `PluginContext`, `CAP_SIDEBAR_PANEL`, `CAP_CHAT_HOOK`, `CAP_AI_TOOL`, `CAP_SETTINGS_WIDGET`).
  3. **Approved Runtime Libraries Already Installed in CCR:** `PySide6` (`PySide6.QtWidgets`, `PySide6.QtCore`, `PySide6.QtGui`), `requests` (optional, always with a short `timeout`), and `markdown` (optional).
- **Strictly Forbidden Third-Party Libraries:** Do NOT import `PyQt6`, `PyQt5`, `pandas`, `numpy`, `scipy`, `matplotlib`, `qtawesome`, `PIL`/`Pillow`, `aiohttp`, `httpx`, `pydantic`, `colorama`, `rich`, `jdatetime`, or any other external package. If a feature like Jalali/Gregorian date conversion or syntax formatting is needed, implement the algorithm cleanly in pure Python using the standard library.

---

## 3. Exact CCR Plugin API Contract (`core/plugin_api.py` v1.0)
Your entry file (`plugin.py`) MUST define **one concrete subclass of `BasePlugin`** imported from `core.plugin_api`. `PluginManager` loads the entry module dynamically via `importlib.util.spec_from_file_location("ccr_plugin_<id>", entry_path)` and instantiates the first subclass of `BasePlugin` it finds.

### 3.1. `BasePlugin` Methods & Exact Signatures
Override ONLY the methods relevant to your declared `capabilities`:
```python
from core.plugin_api import (
    BasePlugin,
    PluginContext,
    CAP_SIDEBAR_PANEL,
    CAP_CHAT_HOOK,
    CAP_AI_TOOL,
    CAP_SETTINGS_WIDGET,
)

class BasePlugin:
    # Property `self.context` (getter & setter) holds the injected PluginContext.

    # Lifecycle
    def on_load(self, context: PluginContext) -> None: ...
    def on_unload(self) -> None: ...

    # UI Capabilities
    def create_widget(self, context: PluginContext) -> Optional[QWidget]: ...
    def create_settings_widget(self, context: PluginContext) -> Optional[QWidget]: ...
    def on_theme_changed(self, theme_tokens: Dict[str, Any]) -> None: ...  # Optional live theme sync

    # Chat Hooks (requires "chat_hook")
    def modify_system_prompt(self, prompt: str, context: PluginContext) -> str: ...
    def on_before_send(self, user_text: str, context: PluginContext) -> str: ...
    def on_after_response(self, response_text: str, context: PluginContext) -> str: ...

    # AI Function-Calling Tools (requires "ai_tool")
    def get_ai_tools(self, context: PluginContext) -> List[Dict[str, Any]]: ...
    def execute_tool(self, name: str, args: Dict[str, Any], context: PluginContext) -> str: ...
```

### 3.2. `PluginContext` Isolated Host API (Exact Properties & Methods)
Interact with CCR **exclusively** through the `context: PluginContext` object:
- `context.plugin_id -> str` (read-only unique plugin ID)
- `context.api_version -> str` (currently `"1.0"`)
- `context.plugin_dir -> Optional[Path]` (resolved path to `data/plugins/<plugin_id>`)
- `context.manifest -> Optional[PluginManifest]` (read-only manifest metadata)
- `context.get_resource_path(relative_path: str) -> Path` (safe path inside plugin folder; raises `PluginSecurityError` on `..`)
- `context.get_setting(key: str, default: Any = None) -> Any` (reads JSON-deserialized value from isolated `plugin_settings` SQLite table)
- `context.set_setting(key: str, value: Any) -> bool` (persists JSON-serializable value to isolated `plugin_settings` SQLite table; returns `True` on success)
- `context.get_theme_tokens() -> Dict[str, Any]` (returns active theme palette dictionary)
- `context.insert_chat_input(text: str) -> bool` (inserts text/code into the active CCR chat input box)
- `context.notify(message: str, level: str = "info") -> None` (`level` must be one of `"info"`, `"success"`, `"warning"`, `"error"`)
- `context.log_error(message: str) -> None` (logs plugin errors to CCR's core logger)

### 3.3. `ai_tool` Schema Requirements (If Using `"ai_tool"`)
Every item returned by `get_ai_tools(self, context)` MUST pass `is_valid_ai_tool_schema`:
- Must be a dict with `"type": "function"` and `"function": {"name": ..., "description": ..., "parameters": {...}}`.
- Tool `name` MUST match `^[a-zA-Z0-9_-]{1,64}$` and be unique (prefix with your plugin ID, e.g. `myplugin_convert`).
- `parameters` MUST be a valid JSON Schema object dict (`{"type": "object", "properties": {...}, "required": [...]}`).
- `execute_tool(self, name, args, context)` MUST return a `str` (even on error, return a clear error string rather than crashing).

### 3.4. Strictly Forbidden Host Access
- NEVER import or touch `MainWindow`, `ChatPanel`, `ChatWidget`, `SettingsDrawer`, `PluginsPanel`, `PluginManager`, `data.storage`, `core.api_client`, or `core.prompts`.
- NEVER open CCR's SQLite database directly or write scattered files outside your plugin directory — store all persistent plugin state via `context.set_setting(key, value)` (JSON-serializable values: `str`, `int`, `float`, `bool`, `list`, `dict`).
- NEVER mutate `sys.path`, override `sys.excepthook`, or apply global stylesheets to `QApplication.instance()`.

---

## 4. Exact `manifest.json` Schema & `.zip` Security Rules
`PluginManager.install_from_zip` enforces strict validation and security checks:
- **Required fields in `manifest.json`:**
  - `id`: string matching **`^[a-z0-9_]{3,40}$`** (lowercase ASCII letters, digits, underscores only, 3–40 chars).
  - `name`: non-empty display name (Persian or bilingual if appropriate).
  - `version`: non-empty SemVer string (e.g. `"1.0.0"`).
  - `author`: non-empty author string.
  - `description`: concise, clear non-empty description.
  - `entry`: relative path to Python entry file ending in `.py` (use `"plugin.py"`). No leading `/`, no `..`, no `:`.
  - `capabilities`: JSON array containing ONLY valid values from `["sidebar_panel", "chat_hook", "ai_tool", "settings_widget"]`.
- **Optional field:**
  - `icon`: relative path to icon file inside the archive (e.g. `"icon.svg"`). If specified, the file MUST physically exist in the `.zip` archive; if not using an icon, set `"icon": ""`.
- **Example valid `manifest.json`:**
```json
{
  "id": "example_helper",
  "name": "دستیار نمونه",
  "version": "1.0.0",
  "author": "CCR Community",
  "description": "توضیح کوتاه و دقیق درباره عملکرد افزونه.",
  "entry": "plugin.py",
  "icon": "icon.svg",
  "capabilities": ["sidebar_panel", "settings_widget"]
}
```
- **`.zip` Archive Constraints:**
  - Place `manifest.json`, `plugin.py`, and (if declared) `icon.svg` directly at the **root** of the `.zip` archive (no extra nested wrapper folders, no `__pycache__/`, no `.pyc` files).
  - Maximum total uncompressed archive size: **15 MB**.
  - Maximum number of files/members in archive: **200**.
  - No `..` path traversal (Zip Slip), no absolute paths, no Windows drive letters, and no symlinks.

---

## 5. Anti-Crash, Quarantine Prevention & Strict Qt 6 (PySide6) Rules
CCR isolates every plugin using `safe_call`, `sys.excepthook`, and a startup Crash-Loop Guard (`crash_guard_loading_plugin`). **Any uncaught exception — including inside a Qt button click slot — immediately quarantines and unloads the plugin.** Follow these rules strictly:
- **Always use fully scoped Qt 6 / PySide6 Enums** (NEVER legacy Qt 5 short enums):
  - `Qt.AlignmentFlag.AlignRight`, `Qt.AlignmentFlag.AlignCenter`, `Qt.AlignmentFlag.AlignTop` (NOT `Qt.AlignRight`)
  - `Qt.LayoutDirection.RightToLeft`, `Qt.LayoutDirection.LeftToRight` (NOT `Qt.RightToLeft`)
  - `Qt.Orientation.Horizontal`, `Qt.Orientation.Vertical` (NOT `Qt.Horizontal`)
  - `Qt.CursorShape.PointingHandCursor` (NOT `Qt.PointingHandCursor`)
  - `Qt.ScrollBarPolicy.ScrollBarAlwaysOff`, `Qt.ScrollBarPolicy.ScrollBarAsNeeded` (NOT `Qt.ScrollBarAlwaysOff`)
  - `QSizePolicy.Policy.Expanding`, `QSizePolicy.Policy.Preferred`, `QSizePolicy.Policy.Fixed`, `QSizePolicy.Policy.Maximum` (NOT `QSizePolicy.Expanding`)
  - `QPlainTextEdit.LineWrapMode.WidgetWidth` (NOT `QPlainTextEdit.WidgetWidth`)
  - `QFrame.Shape.NoFrame` (NOT `QFrame.NoFrame`)
  - `QMessageBox.StandardButton.Yes`, `QMessageBox.StandardButton.No` (NOT `QMessageBox.Yes`)
- **Strict Thread Safety:**
  - NEVER create, read, or mutate any `QWidget` from a `threading.Thread`.
  - For periodic updates use `QTimer`. For background work (such as network requests), subclass `QThread` and communicate with widgets exclusively via `Signal(...)`.
- **Clean Teardown in `on_unload(self)`:**
  - Stop and disconnect all `QTimer` instances.
  - Cancel/request interruption and safely stop any running `QThread` workers.
  - Release internal widget references (`self._widget = None`, `self._context = None`) so no delayed callback ever accesses a deleted C++ widget.
- **Valid Return Types:**
  - `create_widget` and `create_settings_widget` MUST return a `PySide6.QtWidgets.QWidget` instance or `None`.
  - `modify_system_prompt`, `on_before_send`, `on_after_response`, and `execute_tool` MUST always return a `str`.

---

## 6. UI, RTL, Responsive Drawer, Theme Tokens & SVG Icon Standards
- **Language & RTL Layout:**
  - Set `widget.setLayoutDirection(Qt.LayoutDirection.RightToLeft)` on root widgets (and `LeftToRight` only for code/monospace/URL/JSON boxes).
  - Use fluent, natural **Persian** labels, buttons, placeholders, tooltips, and notifications (unless the user's idea explicitly requests English UI).
- **Responsive Left Drawer Compatibility (300px – 600px width, ZERO horizontal scrollbar):**
  - CCR hosts `sidebar_panel` widgets inside a narrow-to-medium dynamic left drawer (typically 300px–390px wide, scaling up to 600px on wide screens).
  - Never hardcode large fixed widths on inner controls. Set `setMinimumWidth(0)` and `QSizePolicy.Policy.Expanding` on inputs, cards, buttons, and containers.
  - Set `setWordWrap(True)` on all descriptive `QLabel` elements.
  - Set `setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)` and `setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)` on text editors.
  - If using an internal `QScrollArea`, always apply `setWidgetResizable(True)` and `setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)`.
- **Theme Token Synchronization (`context.get_theme_tokens()`):**
  - Exact keys provided by CCR: `"theme_mode"` (`"dark"`/`"light"`), `"bg"`, `"panel"`, `"border"`, `"text"`, `"muted"`, `"hover"`, `"accent"`, `"accent_hover"`, `"accent_pressed"`, `"panel_rgb"`, `"text_rgb"`, `"accent_rgb"`.
  - ALWAYS access tokens defensively with `.get(key, fallback)` using safe dark defaults (e.g., `bg = tokens.get("bg", "#17171c")`, `panel = tokens.get("panel", "#212128")`, `border = tokens.get("border", "#33333d")`, `text = tokens.get("text", "#f1f1f1")`, `muted = tokens.get("muted", "#9a9aa5")`, `accent = tokens.get("accent", "#e5383b")`).
  - Scope QSS rules to your widget's unique `objectName` (e.g. `QWidget#myPluginRoot ...`) and optionally implement `on_theme_changed(self, theme_tokens: Dict[str, Any]) -> None` to refresh widget styles live when the user switches dark/light mode or accent color.
- **SVG Icon Rules (`icon.svg` — required when `"sidebar_panel"` is used):**
  - Exact `viewBox="0 0 24 24"`, minimal stroke style (`fill="none"`, `stroke="#E5E7EB"`, `stroke-width="1.8"`, `stroke-linecap="round"`, `stroke-linejoin="round"`).
  - Under 2 KB, pure clean SVG paths/shapes only — NO embedded Base64 images, NO `<style>` external imports, NO external fonts.

---

## 7. Defensive Error Handling & Input Validation
- Wrap every Qt slot, `json.loads`, `re.compile`, numeric/date conversion, and network call (`urllib.request.urlopen(..., timeout=8)` or `requests.get(..., timeout=8)`) inside `try / except Exception as exc:`.
- On handled errors, log technical details via `context.log_error(f"...")` and show a friendly user message via `context.notify("...", "error")` without crashing.
- Validate all user inputs before processing or saving (guard against empty strings, excessively long inputs, invalid numbers, or corrupted/unexpected types previously stored in `context.get_setting(...)`).

---

## 8. Minimal Valid Plugin Skeleton (Follow This Exact Pattern)
```python
from __future__ import annotations

from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from core.plugin_api import BasePlugin, PluginContext


class SampleCCRPlugin(BasePlugin):
    def __init__(self) -> None:
        super().__init__()
        self._widget: Optional[QWidget] = None

    def on_load(self, context: PluginContext) -> None:
        self.context = context

    def create_widget(self, context: PluginContext) -> Optional[QWidget]:
        root = QWidget()
        root.setObjectName("samplePluginRoot")
        root.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        root.setMinimumWidth(0)
        root.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(8)

        label = QLabel("افزونه آماده است.")
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        layout.addWidget(label)

        btn = QPushButton("درج در کادر گفتگو")
        btn.setMinimumWidth(0)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.clicked.connect(lambda: self._on_insert_clicked(context))
        layout.addWidget(btn)
        layout.addStretch(1)

        self._widget = root
        self._apply_theme(context.get_theme_tokens())
        return root

    def _on_insert_clicked(self, context: PluginContext) -> None:
        try:
            context.insert_chat_input("سلام از افزونه!")
            context.notify("متن با موفقیت درج شد.", "success")
        except Exception as exc:
            context.log_error(f"Insert failed: {exc}")
            context.notify("خطا در درج متن.", "error")

    def on_theme_changed(self, theme_tokens: Dict[str, Any]) -> None:
        self._apply_theme(theme_tokens)

    def _apply_theme(self, tokens: Dict[str, Any]) -> None:
        if self._widget is None:
            return
        panel = tokens.get("panel", "#212128")
        border = tokens.get("border", "#33333d")
        text = tokens.get("text", "#f1f1f1")
        self._widget.setStyleSheet(
            f"QWidget#samplePluginRoot {{ background: transparent; color: {text}; }}"
            f"QWidget#samplePluginRoot QPushButton {{ background: {panel}; color: {text}; "
            f"border: 1px solid {border}; border-radius: 6px; padding: 6px; }}"
        )

    def on_unload(self) -> None:
        self._widget = None
        self.context = None
```
{{ZIP_HELPER_SECTION}}"""


# ===================================================================
# ۴. توابع کمکی ساخت بخش‌های پویا و تابع اصلی سازنده پرامپت
# ===================================================================

def _build_user_idea_section(user_idea: str) -> str:
    """تولید بلوک هدف و ایده کاربر در پرامپت (پشتیبانی از حالت خالی و ایده فارسی/انگلیسی)."""
    cleaned_idea = str(user_idea or "").strip()
    if not cleaned_idea:
        return (
            "## Target Plugin Idea\n"
            "[DESCRIBE YOUR DESIRED PLUGIN IDEA HERE IN ENGLISH OR PERSIAN]\n\n"
            "Language Note: If the user's idea above is written in Persian, understand all requirements "
            "thoroughly and build the plugin's entire UI (titles, labels, buttons, placeholders, tooltips, "
            "and notifications) in fluent, natural Persian with Right-to-Left (RTL) layout."
        )

    return (
        "## Target Plugin Idea\n"
        "Implement the exact plugin described inside the `<user_plugin_idea>` block below:\n"
        "<user_plugin_idea>\n"
        f"{cleaned_idea}\n"
        "</user_plugin_idea>\n\n"
        "Language Note: If the idea inside `<user_plugin_idea>` is written in Persian, understand it "
        "completely and build the plugin's UI (titles, labels, buttons, placeholders, tooltips, "
        "and notifications) in natural, fluent Persian with Right-to-Left (RTL) layout unless the user "
        "explicitly requests another UI language."
    )


def _normalize_selected_capabilities(selected_capabilities: Optional[Iterable[str]]) -> List[str]:
    """فیلتر و یکتاسازی کلیدهای قابلیت انتخاب‌شده با حفظ ترتیب معتبر."""
    if not selected_capabilities:
        return []

    cleaned: List[str] = []
    for raw_cap in selected_capabilities:
        cap = str(raw_cap or "").strip()
        if cap in CAPABILITY_SPECS and cap not in cleaned:
            cleaned.append(cap)
    return cleaned


def _build_capabilities_section(selected_capabilities: Optional[Iterable[str]]) -> str:
    """تولید بخش الزامات قابلیت‌ها بر اساس چک‌باکس‌های انتخاب‌شده (یا انتخاب حداقلی هوشمند در حالت خالی)."""
    valid_selected = _normalize_selected_capabilities(selected_capabilities)

    if valid_selected:
        bullet_lines = [
            f"- {CAPABILITY_SPECS[cap]['prompt_instruction_en']}"
            for cap in valid_selected
        ]
        caps_json_preview = ", ".join(f'"{cap}"' for cap in valid_selected)
        return (
            "## Required Plugin Capabilities (Strictly Scoped)\n"
            f"The user explicitly selected ONLY these capabilities: `[{caps_json_preview}]`.\n"
            "Implement and declare **ONLY** these capabilities in `manifest.json` — do NOT add or register "
            "unnecessary extra capabilities:\n"
            + "\n".join(bullet_lines)
        )

    all_bullets = [
        f"- {CAPABILITY_SPECS[cap]['prompt_instruction_en']}"
        for cap in _VALID_CAPABILITY_KEYS
    ]
    return (
        "## Plugin Capabilities Selection\n"
        "No specific capabilities were pre-locked by the user. Analyze the plugin idea and choose the "
        "**minimal necessary subset** from the four allowed CCR capabilities below (do NOT declare unused capabilities):\n"
        + "\n".join(all_bullets)
    )


def _build_zip_helper_section(include_zip_helper: bool) -> str:
    """تولید دستورالعمل اختیاری اسکریپت بسته‌بندی `.zip` صرفاً با کتابخانه استاندارد پایتون."""
    if not include_zip_helper:
        return (
            "\n---\n\n"
            "## 9. Packaging Reminder\n"
            "Do NOT output a `build_zip.py` script. At the end of your response, add a brief 2-line note "
            "reminding the user to compress `manifest.json`, `plugin.py`, and (if present) `icon.svg` "
            "directly at the root of `<plugin_id>.zip` (without a nested wrapper folder)."
        )

    return (
        "\n---\n\n"
        "## 9. Standalone `.zip` Packaging Helper (`build_zip.py`)\n"
        "At the end of your response, also provide a short, self-contained `build_zip.py` script using "
        "ONLY Python's standard library (`zipfile` and `pathlib`). When the user places `manifest.json`, "
        "`plugin.py`, (and `icon.svg` if applicable) in the same folder and runs `python build_zip.py`, "
        "the script must:\n"
        "- Validate that `manifest.json` exists and read the plugin `id` from it.\n"
        "- Create `<plugin_id>.zip` with `manifest.json`, `plugin.py`, and `icon.svg` (only if declared) "
        "placed **directly at the root of the `.zip` archive** (NO nested parent folder, NO `__pycache__`, "
        "and NO `build_zip.py` inside the zip).\n"
        "- Print the final `.zip` path and total size clearly so the user can install it directly in CCR."
    )


def build_plugin_creator_prompt(
    user_idea: str = "",
    selected_capabilities: Optional[List[str]] = None,
    include_zip_helper: bool = True,
) -> str:
    """
    تولید پرامپت کامل و آماده کپی به زبان انگلیسی برای ساخت افزونه پایتونی سازگار با CCR:

    پارامترها:
    - `user_idea`: شرح اختیاری ایده کاربر (به فارسی یا انگلیسی). در صورت خالی بودن، نشانگر راهنما درج می‌شود.
    - `selected_capabilities`: لیست اختیاری کلیدهای قابلیت (`sidebar_panel`، `chat_hook`، `ai_tool`، `settings_widget`).
      در صورت تعیین، مدل ملزم به ثبت صرفاً همین قابلیت‌هاست؛ در غیر این صورت کمترین مجموعه لازم را انتخاب می‌کند.
    - `include_zip_helper`: در صورت `True`، دستور تولید اسکریپت مستقل `build_zip.py` با `zipfile` به پرامپت اضافه می‌شود.
    """
    stdlib_list = ", ".join(f"`{mod}`" for mod in ALLOWED_STDLIB_MODULES)
    template = BASE_PLUGIN_CREATOR_PROMPT.replace("{stdlib_list}", stdlib_list)

    idea_section = _build_user_idea_section(user_idea)
    capabilities_section = _build_capabilities_section(selected_capabilities)
    zip_helper_section = _build_zip_helper_section(bool(include_zip_helper))

    # جایگذاری بخش‌های سیستمی پیش از ایده کاربر تا اگر متن کاربر حاوی رشته مشابه نشانگر بود، تداخل ایجاد نشود
    prompt = template.replace("{{CAPABILITIES_SECTION}}", capabilities_section)
    prompt = prompt.replace("{{ZIP_HELPER_SECTION}}", zip_helper_section)
    prompt = prompt.replace("{{USER_IDEA_SECTION}}", idea_section)

    return prompt.strip()


def get_prompt_stats(prompt_text: str) -> Dict[str, int]:
    """
    محاسبه آمار خلاصه متن پرامپت تولیدشده جهت نمایش اطلاعاتی زیر کادر پیش‌نمایش در UI:
    - `chars`: تعداد کل کاراکترها
    - `words`: تعداد کلمات
    - `estimated_tokens`: برآورد تقریبی توکن (`len(text) // 4`)
    """
    text = str(prompt_text or "")
    char_count = len(text)
    word_count = len(text.split()) if text.strip() else 0
    estimated_tokens = char_count // 4
    return {
        "chars": char_count,
        "words": word_count,
        "estimated_tokens": estimated_tokens,
    }


__all__ = [
    "PROMPT_SCHEMA_VERSION",
    "ALLOWED_STDLIB_MODULES",
    "ALLOWED_APP_LIBRARIES",
    "CAPABILITY_SPECS",
    "BASE_PLUGIN_CREATOR_PROMPT",
    "build_plugin_creator_prompt",
    "get_prompt_stats",
]