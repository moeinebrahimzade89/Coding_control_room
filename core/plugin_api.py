"""
لایه هسته و منطق برنامه (Core Layer) - معماری لایه‌بندی شده (مسیر: core/plugin_api.py)

قرارداد رسمی و امن میان هسته نرم‌افزار «اتاق فرمان برنامه‌نویسی (CCR)» و افزونه‌های پایتونی.
این ماژول صرفاً از کتابخانه استاندارد پایتون و کتابخانه رابط کاربری موجود برنامه (PySide6)
استفاده می‌کند و هیچ وابستگی جدیدی به پروژه اضافه نمی‌کند.

مسئولیت‌ها:
۱. تعریف ثابت‌های استاندارد قابلیت‌های افزونه (Capabilities)، قوانین اعتبارسنجی شناسه و نسخه API.
۲. تعریف ساختار داده استاندارد `PluginManifest` برای بازنمایی و اعتبارسنجی فایل `manifest.json`.
۳. تعریف سلسله‌مراتب استثناهای اختصاصی افزونه (`PluginError`, `PluginValidationError`, `PluginSecurityError`).
۴. پیاده‌سازی کلاس واسط و ایزوله `PluginContext` تا افزونه‌ها بدون دسترسی مستقیم به
   `MainWindow` یا کانکشن خام دیتابیس SQLite بتوانند با برنامه تعامل امن داشته باشند.
۵. تعریف کلاس پایه `BasePlugin` که تمامی افزونه‌های پایتونی باید از آن ارث‌بری کنند.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

# ایمپورت ایمن QWidget از PySide6 (هماهنگ با کل رابط کاربری CCR)
try:
    from PySide6.QtWidgets import QWidget
except ImportError:  # pragma: no cover - پشتیبانی ایمن در محیط‌های تست بدون GUI
    QWidget = Any  # type: ignore[misc, assignment]

logger = logging.getLogger("ccr.plugins")


# ===================================================================
# ۱. ثابت‌های نسخه API، قابلیت‌های مجاز و قوانین مانیفست
# ===================================================================

PLUGIN_API_VERSION: str = "1.0"

# چهار قابلیت رسمی مجاز برای افزونه‌های پایتونی
CAP_SIDEBAR_PANEL: str = "sidebar_panel"
CAP_CHAT_HOOK: str = "chat_hook"
CAP_AI_TOOL: str = "ai_tool"
CAP_SETTINGS_WIDGET: str = "settings_widget"

VALID_CAPABILITIES: FrozenSet[str] = frozenset({
    CAP_SIDEBAR_PANEL,
    CAP_CHAT_HOOK,
    CAP_AI_TOOL,
    CAP_SETTINGS_WIDGET,
})

# برچسب‌های فارسی خوانا جهت نمایش در پنل مدیریت افزونه‌ها و پیام‌های خطا
CAPABILITY_LABELS_FA: Dict[str, str] = {
    CAP_SIDEBAR_PANEL: "پنل کناری",
    CAP_CHAT_HOOK: "هوک گفتگو",
    CAP_AI_TOOL: "ابزار هوش مصنوعی",
    CAP_SETTINGS_WIDGET: "تنظیمات اختصاصی",
}

# الگوی اجباری شناسه یکتای افزونه: حروف کوچک انگلیسی، اعداد و زیرخط بین ۳ تا ۴۰ کاراکتر
PLUGIN_ID_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9_]{3,40}$")

# فیلدهای اجباری فایل manifest.json
REQUIRED_MANIFEST_FIELDS: Tuple[str, ...] = (
    "id",
    "name",
    "version",
    "author",
    "description",
    "entry",
    "capabilities",
)

# سطوح مجاز اعلان (Notification) از سمت افزونه به رابط کاربری
VALID_NOTIFY_LEVELS: FrozenSet[str] = frozenset({"info", "success", "warning", "error"})

# توکن‌های پیش‌فرض تم (پشتیبان ایمن در صورتی که کال‌بک تم هنوز به Context متصل نشده باشد)
_DEFAULT_THEME_TOKENS: Dict[str, Any] = {
    "theme_mode": "dark",
    "bg": "#17171c",
    "panel": "#212128",
    "border": "#33333d",
    "text": "#f1f1f1",
    "muted": "#9a9aa5",
    "hover": "#2a2a35",
    "accent": "#e5383b",
    "accent_hover": "#ff4d4f",
    "accent_pressed": "#b3252a",
    "panel_rgb": "33, 33, 40",
    "text_rgb": "241, 241, 241",
    "accent_rgb": "229, 56, 59",
}


# ===================================================================
# ۲. سلسله‌مراتب استثناهای اختصاصی سیستم افزونه
# ===================================================================

class PluginError(Exception):
    """کلاس پایه برای تمام خطاهای مرتبط با مدیریت و اجرای افزونه‌ها."""


class PluginValidationError(PluginError):
    """خطای اعتبارسنجی ساختار بسته، فایل manifest.json یا قرارداد کلاس افزونه."""


class PluginSecurityError(PluginError):
    """خطای امنیتی هنگام نصب یا اجرای افزونه (مانند Zip Slip، Zip Bomb یا خروج از پوشه مجاز)."""


# ===================================================================
# ۳. ساختار داده مانیفست افزونه (PluginManifest)
# ===================================================================

@dataclass(frozen=True)
class PluginManifest:
    """
    بازنمایی ساخت‌یافته و تغییرناپذیر فایل `manifest.json` هر افزونه پایتونی.
    """
    id: str
    name: str
    version: str
    author: str
    description: str
    entry: str
    capabilities: Tuple[str, ...] = field(default_factory=tuple)
    icon: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PluginManifest":
        """
        اعتبارسنجی دقیق دیکشنری خوانده‌شده از `manifest.json` و ساخت نمونه `PluginManifest`.
        در صورت ناقص یا نامعتبر بودن هر فیلد، `PluginValidationError` با پیام فارسی شفاف پرتاب می‌کند.
        """
        if not isinstance(data, dict):
            raise PluginValidationError("ساختار فایل manifest.json باید یک شیء JSON معتبر باشد.")

        missing = [f for f in REQUIRED_MANIFEST_FIELDS if f not in data]
        if missing:
            raise PluginValidationError(
                f"فیلدهای اجباری زیر در manifest.json وجود ندارند: {', '.join(missing)}"
            )

        plugin_id = str(data.get("id", "")).strip()
        if not PLUGIN_ID_PATTERN.match(plugin_id):
            raise PluginValidationError(
                "شناسه افزونه (id) نامعتبر است. شناسه باید بین ۳ تا ۴۰ کاراکتر و فقط شامل "
                "حروف کوچک انگلیسی، عدد و زیرخط (_) باشد (الگو: ^[a-z0-9_]{3,40}$)."
            )

        name = str(data.get("name", "")).strip()
        version = str(data.get("version", "")).strip()
        author = str(data.get("author", "")).strip()
        description = str(data.get("description", "")).strip()
        entry = str(data.get("entry", "")).strip()
        icon = str(data.get("icon", "") or "").strip()

        if not name:
            raise PluginValidationError("فیلد name در manifest.json نمی‌تواند خالی باشد.")
        if not version:
            raise PluginValidationError("فیلد version در manifest.json نمی‌تواند خالی باشد.")
        if not author:
            raise PluginValidationError("فیلد author در manifest.json نمی‌تواند خالی باشد.")
        if not description:
            raise PluginValidationError("فیلد description در manifest.json نمی‌تواند خالی باشد.")
        if not entry or not entry.lower().endswith(".py"):
            raise PluginValidationError("فیلد entry در manifest.json باید مسیر یک فایل پایتونی (.py) باشد.")

        # جلوگیری از مسیرهای نسبی مخرب در فیلدهای entry و icon
        for field_label, rel_val in (("entry", entry), ("icon", icon)):
            if not rel_val:
                continue
            normalized_rel = rel_val.replace("\\", "/")
            if (
                normalized_rel.startswith("/")
                or ".." in normalized_rel.split("/")
                or ":" in normalized_rel
            ):
                raise PluginSecurityError(
                    f"مسیر نامعتبر و ناامن در فیلد {field_label} فایل manifest.json: {rel_val}"
                )

        raw_caps = data.get("capabilities")
        if not isinstance(raw_caps, list):
            raise PluginValidationError("فیلد capabilities در manifest.json باید یک آرایه (لیست) باشد.")

        cleaned_caps: List[str] = []
        unknown_caps: List[str] = []
        for cap in raw_caps:
            cap_str = str(cap).strip()
            if not cap_str:
                continue
            if cap_str not in VALID_CAPABILITIES:
                unknown_caps.append(cap_str)
            elif cap_str not in cleaned_caps:
                cleaned_caps.append(cap_str)

        if unknown_caps:
            raise PluginValidationError(
                f"قابلیت‌های ناشناخته در manifest.json: {', '.join(unknown_caps)}. "
                f"مقادیر مجاز: {', '.join(sorted(VALID_CAPABILITIES))}"
            )

        return cls(
            id=plugin_id,
            name=name,
            version=version,
            author=author,
            description=description,
            entry=entry.replace("\\", "/"),
            capabilities=tuple(cleaned_caps),
            icon=icon.replace("\\", "/"),
        )

    def has_capability(self, capability: str) -> bool:
        """بررسی وجود یک قابلیت مشخص در مانیفست این افزونه."""
        return capability in self.capabilities

    def to_dict(self) -> Dict[str, Any]:
        """تبدیل مانیفست به دیکشنری استاندارد JSON-serializable."""
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "author": self.author,
            "description": self.description,
            "entry": self.entry,
            "icon": self.icon,
            "capabilities": list(self.capabilities),
        }


# ===================================================================
# ۴. واسط امن و ایزوله ارتباط با هسته برنامه (PluginContext)
# ===================================================================

class PluginContext:
    """
    شیء واسط اختصاصی برای هر `plugin_id` که توسط `PluginManager` ساخته و به متدهای افزونه
    پاس داده می‌شود. افزونه هیچ دسترسی مستقیمی به `MainWindow` یا کانکشن خام SQLite ندارد
    و تمام تعاملات آن از طریق متدهای کنترل‌شده این کلاس انجام می‌گیرد.
    """

    def __init__(
        self,
        plugin_id: str,
        plugin_dir: Optional[Path] = None,
        manifest: Optional[PluginManifest] = None,
        *,
        get_setting_cb: Optional[Callable[[str, str, Any], Any]] = None,
        set_setting_cb: Optional[Callable[[str, str, Any], None]] = None,
        get_theme_tokens_cb: Optional[Callable[[], Dict[str, Any]]] = None,
        insert_chat_input_cb: Optional[Callable[[str], None]] = None,
        notify_cb: Optional[Callable[[str, str, str], None]] = None,
        log_error_cb: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self._plugin_id: str = str(plugin_id).strip()
        self._plugin_dir: Optional[Path] = Path(plugin_dir).resolve() if plugin_dir else None
        self._manifest: Optional[PluginManifest] = manifest

        # کال‌بک‌های خصوصی تزریق‌شده از هسته برنامه (ایزوله از دسترسی مستقیم افزونه)
        self._get_setting_cb = get_setting_cb
        self._set_setting_cb = set_setting_cb
        self._get_theme_tokens_cb = get_theme_tokens_cb
        self._insert_chat_input_cb = insert_chat_input_cb
        self._notify_cb = notify_cb
        self._log_error_cb = log_error_cb

    @property
    def plugin_id(self) -> str:
        """شناسه یکتای افزونه مالک این Context."""
        return self._plugin_id

    @property
    def api_version(self) -> str:
        """نسخه فعلی قرارداد Plugin API در CCR."""
        return PLUGIN_API_VERSION

    @property
    def plugin_dir(self) -> Optional[Path]:
        """مسیر پوشه اختصاصی نصب‌شده این افزونه (`data/plugins/<plugin_id>`)."""
        return self._plugin_dir

    @property
    def manifest(self) -> Optional[PluginManifest]:
        """متادیتای فقط‌خواندنی مانیفست این افزونه."""
        return self._manifest

    def get_resource_path(self, relative_path: str) -> Path:
        """
        دریافت ایمن مسیر یک فایل داخلی (مانند آیکون یا فایل قالب) درون پوشه خود افزونه.
        هرگونه تلاش برای خروج از پوشه افزونه (`..`) با `PluginSecurityError` مسدود می‌شود.
        """
        if self._plugin_dir is None:
            raise PluginError("مسیر پوشه افزونه در PluginContext مقداردهی نشده است.")

        rel = str(relative_path or "").strip()
        if not rel:
            raise PluginValidationError("مسیر نسبی فایل نمی‌تواند خالی باشد.")

        candidate = (self._plugin_dir / rel).resolve()
        try:
            candidate.relative_to(self._plugin_dir)
        except ValueError as exc:
            raise PluginSecurityError(
                f"دسترسی به مسیر خارج از پوشه افزونه ({relative_path}) مجاز نیست."
            ) from exc
        return candidate

    def get_setting(self, key: str, default: Any = None) -> Any:
        """
        خواندن یک کلید تنظیمات اختصاصی و ایزوله از جدول `plugin_settings` در SQLite.
        هر افزونه فقط به فضای نام `plugin_id` خودش دسترسی دارد.
        """
        clean_key = str(key or "").strip()
        if not clean_key:
            return default
        if self._get_setting_cb is None:
            return default
        try:
            return self._get_setting_cb(self._plugin_id, clean_key, default)
        except Exception as exc:
            self.log_error(f"خطا در خواندن تنظیم '{clean_key}': {exc}")
            return default

    def set_setting(self, key: str, value: Any) -> bool:
        """
        ذخیره یک کلید تنظیمات اختصاصی و ایزوله در جدول `plugin_settings` در SQLite.
        خروجی در صورت ثبت موفق `True` و در غیر این صورت `False` است.
        """
        clean_key = str(key or "").strip()
        if not clean_key or self._set_setting_cb is None:
            return False
        try:
            self._set_setting_cb(self._plugin_id, clean_key, value)
            return True
        except Exception as exc:
            self.log_error(f"خطا در ذخیره تنظیم '{clean_key}': {exc}")
            return False

    def get_theme_tokens(self) -> Dict[str, Any]:
        """
        دریافت یک کپی ایمن از توکن‌های رنگی و تم فعال برنامه (پس‌زمینه، پنل، متن، حاشیه و رنگ تاکیدی)
        جهت هماهنگی بصری کامل ویجت‌های افزونه با تم تاریک، روشن و رنگ‌های سفارشی CCR.
        """
        tokens = dict(_DEFAULT_THEME_TOKENS)
        if self._get_theme_tokens_cb is not None:
            try:
                live_tokens = self._get_theme_tokens_cb()
                if isinstance(live_tokens, dict):
                    tokens.update(live_tokens)
            except Exception as exc:
                self.log_error(f"خطا در دریافت توکن‌های تم فعال: {exc}")
        return tokens

    def insert_chat_input(self, text: str) -> bool:
        """
        درج ایمن متن یا قطعه کد درون کادر ورودی گفتگوی فعال برنامه.
        """
        if text is None:
            return False
        text_str = str(text)
        if not text_str or self._insert_chat_input_cb is None:
            return False
        try:
            self._insert_chat_input_cb(text_str)
            return True
        except Exception as exc:
            self.log_error(f"خطا در درج متن در کادر ورودی گفتگو: {exc}")
            return False

    def notify(self, message: str, level: str = "info") -> None:
        """
        نمایش یک اعلان کوتاه و غیرمسدودکننده (Toast) در رابط کاربری برنامه.
        سطوح مجاز `level`: `"info"`، `"success"`، `"warning"`، `"error"`.
        """
        clean_msg = str(message or "").strip()
        if not clean_msg:
            return
        norm_level = str(level or "info").strip().lower()
        if norm_level not in VALID_NOTIFY_LEVELS:
            norm_level = "info"

        if self._notify_cb is not None:
            try:
                self._notify_cb(self._plugin_id, clean_msg, norm_level)
                return
            except Exception as exc:
                logger.warning("[Plugin:%s] Notify callback failed: %s", self._plugin_id, exc)

        logger.info("[Plugin:%s][%s] %s", self._plugin_id, norm_level.upper(), clean_msg)

    def log_error(self, message: str) -> None:
        """
        ثبت ایمن پیام خطای افزونه در سیستم لاگ هسته برنامه.
        """
        clean_msg = str(message or "").strip()
        if not clean_msg:
            return

        logger.error("[Plugin:%s] %s", self._plugin_id, clean_msg)
        if self._log_error_cb is not None:
            try:
                self._log_error_cb(self._plugin_id, clean_msg)
            except Exception:
                pass


# ===================================================================
# ۵. کلاس پایه تمام افزونه‌های پایتونی (BasePlugin)
# ===================================================================

class BasePlugin:
    """
    کلاس پایه رسمی برای تمام افزونه‌های پایتونی در CCR.
    هر افزونه باید در فایل ورودی مشخص‌شده در `manifest.json` (`entry`) دقیقاً یک کلاس
    مشتق‌شده از `BasePlugin` تعریف کند و صرفاً متدهای متناظر با قابلیت‌های خود را بازنویسی (Override) نماید.

    توجه: تمامی فراخوانی‌های این متدها توسط `PluginManager.safe_call` ایزوله می‌شوند تا
    بروز هرگونه خطای زمان اجرا در افزونه باعث کرش یا توقف هسته برنامه نشود.
    """

    def __init__(self) -> None:
        # رفرنس اختیاری به Context که پس از لود شدن توسط PluginManager نیز قابل استفاده است
        self._context: Optional[PluginContext] = None

    @property
    def context(self) -> Optional[PluginContext]:
        """دسترسی به آخرین `PluginContext` تزریق‌شده هنگام بارگذاری."""
        return self._context

    @context.setter
    def context(self, value: Optional[PluginContext]) -> None:
        """امکان مقداردهی ایمن `self.context = context` درون زیرکلاس‌های افزونه."""
        self._context = value

    # ---------------------------------------------------------------
    # الف) چرخه حیات افزونه (Lifecycle Hooks)
    # ---------------------------------------------------------------

    def on_load(self, context: PluginContext) -> None:
        """
        بلافاصله پس از نمونه‌سازی و فعال‌شدن افزونه فراخوانی می‌شود.
        برای مقداردهی اولیه وضعیت داخلی یا خواندن تنظیمات از `context` از این متد استفاده کنید.
        """
        self._context = context

    def on_unload(self) -> None:
        """
        پیش از غیرفعال‌سازی، تخلیه، به‌روزرسانی، حذف یا خروج از برنامه فراخوانی می‌شود.
        برای آزادسازی تایمرها، فایل‌ها یا منابع داخلی افزونه این متد را بازنویسی کنید.
        """
        self._context = None

    # ---------------------------------------------------------------
    # ب) قابلیت‌های رابط کاربری (sidebar_panel & settings_widget)
    # ---------------------------------------------------------------

    def create_widget(self, context: PluginContext) -> Optional[QWidget]:
        """
        ساخت و بازگرداندن ویجت اختصاصی پنل کناری افزونه (مربوط به قابلیت `sidebar_panel`).
        در صورت عدم استفاده از پنل کناری، `None` برگردانید.
        """
        return None

    def create_settings_widget(self, context: PluginContext) -> Optional[QWidget]:
        """
        ساخت و بازگرداندن ویجت تنظیمات اختصاصی افزونه برای نمایش درون پنل مدیریت افزونه‌ها
        (مربوط به قابلیت `settings_widget`). در صورت عدم نیاز، `None` برگردانید.
        """
        return None

    def on_theme_changed(self, theme_tokens: Dict[str, Any]) -> None:
        """
        متد اختیاری جهت اطلاع‌رسانی تغییر زنده تم یا رنگ اصلی برنامه به ویجت‌های افزونه.
        """
        return None

    # ---------------------------------------------------------------
    # ج) قابلیت هوک‌های گفتگو (chat_hook)
    # ---------------------------------------------------------------

    def modify_system_prompt(self, prompt: str, context: PluginContext) -> str:
        """
        مداخله کنترل‌شده در System Prompt پیش از ارسال گفتگو به مدل هوش مصنوعی.
        ورودی `prompt` متن فعلی پرامپت سیستم است و باید رشته جدید را برگردانید.
        """
        return prompt

    def on_before_send(self, user_text: str, context: PluginContext) -> str:
        """
        مداخله کنترل‌شده در متن پیام کاربر پیش از ارسال درخواست به مدل هوش مصنوعی.
        """
        return user_text

    def on_after_response(self, response_text: str, context: PluginContext) -> str:
        """
        مداخله کنترل‌شده در متن پاسخ نهایی دریافت‌شده از مدل پیش از تحویل به رابط کاربری.
        """
        return response_text

    # ---------------------------------------------------------------
    # د) قابلیت ثبت و اجرای ابزارهای هوش مصنوعی (ai_tool)
    # ---------------------------------------------------------------

    def get_ai_tools(self, context: PluginContext) -> List[Dict[str, Any]]:
        """
        بازگرداندن لیست تعاریف ابزارهای قابل فراخوانی توسط مدل هوش مصنوعی
        در قالب استاندارد OpenAI Function Calling Schema:
        [
            {
                "type": "function",
                "function": {
                    "name": "my_tool_name",
                    "description": "توضیح شفاف عملکرد ابزار برای مدل",
                    "parameters": {
                        "type": "object",
                        "properties": {...},
                        "required": [...]
                    }
                }
            }
        ]
        """
        return []

    def execute_tool(self, name: str, args: Dict[str, Any], context: PluginContext) -> str:
        """
        اجرای منطق ابزار فراخوانی‌شده توسط مدل هوش مصنوعی و بازگرداندن نتیجه به‌صورت رشته متنی.
        """
        raise NotImplementedError(
            f"ابزار '{name}' در کلاس افزونه '{self.__class__.__name__}' پیاده‌سازی نشده است."
        )


# ===================================================================
# ۶. تابع کمکی اعتبارسنجی اسکیمای ابزارهای هوش مصنوعی افزونه‌ها
# ===================================================================

def is_valid_ai_tool_schema(tool_def: Any) -> bool:
    """
    بررسی ساختار پایه یک تعریف ابزار `ai_tool` مطابق با فرمت OpenAI Function Calling
    پیش از ارسال آن به API مدل، تا ابزار ناقص یک افزونه باعث رد شدن درخواست کل چت نشود.
    """
    if not isinstance(tool_def, dict):
        return False
    if tool_def.get("type") != "function":
        return False
    func_obj = tool_def.get("function")
    if not isinstance(func_obj, dict):
        return False
    name = str(func_obj.get("name", "")).strip()
    if not name or not re.match(r"^[a-zA-Z0-9_-]{1,64}$", name):
        return False
    params = func_obj.get("parameters")
    if params is not None and not isinstance(params, dict):
        return False
    return True


__all__ = [
    "PLUGIN_API_VERSION",
    "CAP_SIDEBAR_PANEL",
    "CAP_CHAT_HOOK",
    "CAP_AI_TOOL",
    "CAP_SETTINGS_WIDGET",
    "VALID_CAPABILITIES",
    "CAPABILITY_LABELS_FA",
    "PLUGIN_ID_PATTERN",
    "REQUIRED_MANIFEST_FIELDS",
    "VALID_NOTIFY_LEVELS",
    "PluginError",
    "PluginValidationError",
    "PluginSecurityError",
    "PluginManifest",
    "PluginContext",
    "BasePlugin",
    "is_valid_ai_tool_schema",
]