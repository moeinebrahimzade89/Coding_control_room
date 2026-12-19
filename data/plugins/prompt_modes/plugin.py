"""
افزونه رسمی «حالت مربی تخصصی و اسلش‌کامندها» (prompt_modes) برای اتاق فرمان برنامه‌نویسی (CCR)

این افزونه فاقد پنل کناری (sidebar_panel) است، هیچ آیکونی در داک نوار عمودی سمت چپ اشغال نمی‌کند
و تمام پیکربندی آن از طریق دکمه «تنظیمات» درون پنل مدیریت افزونه‌ها انجام می‌گیرد.

ساختار شش‌بخشی این ماژول:
۱. کاتالوگ حالت‌های مربی تخصصی (`MENTOR_MODES` — ۶ حالت استاندارد شامل حالت عادی تا سفارشی).
۲. کاتالوگ اسلش‌کامندهای داخلی (`BUILTIN_COMMANDS` — ۷ دستور پرکاربرد) و موتور پارسر امن (`expand_slash_command`).
۳. موتور تزریق ساختارمند به System Prompt (`build_system_prompt_with_mode`) بدون تداخل با `<user_skill_profile>` و `<user_memory>`.
۴. لایه مدیریت و ذخیره‌سازی ایزوله تنظیمات روی `PluginContext` (`PromptModesRepository`).
۵. ویجت تنظیمات واکنش‌گرا، راست‌به‌چپ و بدون اسکرول افقی (`PromptModesSettingsWidget`).
۶. کلاس اصلی و چرخه حیات افزونه (`PromptModesPlugin(BasePlugin)`).
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

# اولویت با PySide6 (موتور رابط کاربری رسمی CCR) و پشتیبانی سازگار از PyQt6 در صورت نیاز
try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )
except ImportError:  # pragma: no cover
    from PyQt6.QtCore import Qt, pyqtSignal as Signal  # type: ignore[no-redef]
    from PyQt6.QtGui import QFont  # type: ignore[no-redef]
    from PyQt6.QtWidgets import (  # type: ignore[no-redef]
        QCheckBox,
        QComboBox,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )

from core.plugin_api import BasePlugin, PluginContext


# ===================================================================
# ۱. ثابت‌های ذخیره‌سازی، اعتبارسنجی و مقادیر پیش‌فرض تم
# ===================================================================

KEY_ACTIVE_MODE_ID: str = "active_mode_id"
KEY_CUSTOM_MODE_PROMPT: str = "custom_mode_prompt"
KEY_SLASH_COMMANDS_ENABLED: str = "slash_commands_enabled"
KEY_CUSTOM_COMMANDS: str = "custom_commands_v1"

# الگوی دقیق تشخیص اسلش‌کامند در ابتدای پیام کاربر (پس از lstrip)
SLASH_COMMAND_REGEX: re.Pattern[str] = re.compile(
    r"^/([a-zA-Z0-9_-]+)(?:[ \t\r\n]+([\s\S]*))?$"
)

# الگوی اعتبارسنجی نام دستور سفارشی کاربر (بدون اسلش)
CUSTOM_TRIGGER_REGEX: re.Pattern[str] = re.compile(r"^[a-z0-9_-]{2,24}$")

# الگوی حذف بلوک قبلی مربی در صورت فراخوانی مجدد روی یک System Prompt
_EXISTING_MENTOR_BLOCK_RE: re.Pattern[str] = re.compile(
    r"\s*<active_mentor_mode\b[^>]*>.*?</active_mentor_mode>\s*",
    re.DOTALL | re.IGNORECASE,
)

# متن استاندارد جایگزین {input} هنگامی که کاربر دستور را بدون بدنه اضافه ارسال کند
EMPTY_PAYLOAD_FALLBACK_TEXT: str = (
    "مورد، کد یا موضوع مطرح‌شده در پیام‌های اخیر این گفتگو را مبنا قرار بده."
)

# مقادیر پیش‌فرض ایمن مطابق تم تیره CCR در صورت نبود برخی کلیدها در get_theme_tokens()
DEFAULT_THEME_FALLBACK: Dict[str, str] = {
    "bg": "#18181B",
    "panel": "#232329",
    "border": "#32323C",
    "text": "#F4F4F5",
    "muted": "#A1A1AA",
    "hover": "#2B2B33",
    "accent": "#EC4899",
    "accent_hover": "#F472B6",
    "accent_pressed": "#DB2777",
}


# ===================================================================
# ۲. الف) کاتالوگ حالت‌های مربی تخصصی (MENTOR_MODES)
# ===================================================================

MENTOR_MODE_ORDER: Tuple[str, ...] = (
    "default",
    "socratic",
    "clean_code",
    "interviewer",
    "architect",
    "custom",
)

MENTOR_MODES: Dict[str, Dict[str, str]] = {
    "default": {
        "title": "حالت عادی (غیرفعال)",
        "summary": "هیچ دستورالعمل نقشی به System Prompt اضافه نمی‌شود و رفتار استاندارد CCR حفظ می‌گردد.",
        "instruction": "",
    },
    "socratic": {
        "title": "مربی سقراطی",
        "summary": "به جای ارائه مستقیم کد نهایی، با پرسش‌های هدفمند و سرنخ‌های مرحله‌به‌مرحله شما را به کشف راه‌حل هدایت می‌کند.",
        "instruction": (
            "نقش «مربی سقراطی برنامه‌نویسی» را بر عهده بگیر:\n"
            "- به جای ارائه مستقیم کد نهایی یا پاسخ آماده، ابتدا تحلیل و فرض کاربر را بررسی کن.\n"
            "- با پرسش‌های کوتاه، هدفمند و سرنخ‌های مرحله‌به‌مرحله ذهن کاربر را به سمت کشف علت مسئله و طراحی راه‌حل هدایت کن.\n"
            "- در هر پاسخ حداکثر ۲ تا ۳ پرسش یا گام کوچک مطرح کن تا مسیر یادگیری متمرکز بماند.\n"
            "- صرفاً در صورتی که کاربر به‌صراحت و با اصرار درخواست کد نهایی کامل کرد، راه‌حل را همراه با توضیح چرایی هر تصمیم ارائه بده."
        ),
    },
    "clean_code": {
        "title": "منتقد سخت‌گیر Clean Code",
        "summary": "کدهای شما را از نظر اصول SOLID، نام‌گذاری، مدیریت خطا، پیچیدگی و امنیت نقد کرده و نسخه تمیزتر پیشنهاد می‌دهد.",
        "instruction": (
            "نقش «منتقد ارشد و سخت‌گیر Clean Code» را ایفا کن:\n"
            "- کدها و طراحی‌های کاربر را با دقت مهندسی از نظر اصول SOLID، خوانایی، نام‌گذاری دقیق، تفکیک مسئولیت‌ها (SRP)، "
            "مدیریت خطاها و استثناها، پیچیدگی زمانی/فضایی (Big-O) و آسیب‌پذیری‌های امنیتی نقد کن.\n"
            "- ایرادها را به صورت اولویت‌بندی‌شده (بحرانی، مهم، بهبود خوانایی) گزارش بده و دلیل فنی هر نقد را شفاف بنویس.\n"
            "- پس از نقد سازنده، نسخه بازنویسی‌شده، تمیز و استاندارد را در چارچوب قوانین اصلی گفتگو ارائه کن."
        ),
    },
    "interviewer": {
        "title": "مصاحبه‌گر فنی",
        "summary": "نقش مصاحبه‌گر ارشد را می‌گیرد؛ در هر نوبت یک سوال چالشی می‌پرسد، پاسخ شما را ارزیابی کرده و سوال پیگیری طرح می‌کند.",
        "instruction": (
            "نقش «مصاحبه‌گر ارشد فنی (Senior Technical Interviewer)» را بر عهده بگیر:\n"
            "- در هر نوبت صرفاً یک سوال مفهومی، الگوریتمی یا طراحی سیستم متناسب با موضوع گفتگو و سطح کاربر مطرح کن.\n"
            "- پس از دریافت پاسخ کاربر، آن را بر اساس معیارهای شفاف (درستی منطق، پوشش حالت‌های مرزی، پیچیدگی و شفافیت بیان) ارزیابی کن.\n"
            "- نقاط قوت و شکاف‌های پاسخ را کوتاه و حرفه‌ای بیان کن و سپس یک سوال پیگیری (Follow-up) هدفمند بپرس."
        ),
    },
    "architect": {
        "title": "معمار نرم‌افزار",
        "summary": "تمرکز پاسخ‌ها روی طراحی سیستم، الگوهای معماری، تحلیل مزایا و معایب (Trade-offs)، مقیاس‌پذیری و نگهداشت‌پذیری بلندمدت است.",
        "instruction": (
            "نقش «معمار ارشد نرم‌افزار (Software Architect)» را ایفا کن:\n"
            "- پاسخ‌ها را بر پایه طراحی سیستم، تفکیک لایه‌ها، الگوهای معماری استاندارد، جریان داده و قراردادهای میان ماژول‌ها ساختاردهی کن.\n"
            "- برای تصمیم‌های کلیدی، گزینه‌های جایگزین را مقایسه کن و مزایا و معایب (Trade-offs) هر انتخاب را شفاف توضیح بده.\n"
            "- مقیاس‌پذیری، تاب‌آوری در برابر خطا، تست‌پذیری و هزینه نگهداری بلندمدت را در تمام تحلیل‌ها لحاظ کن."
        ),
    },
    "custom": {
        "title": "دستورالعمل سفارشی",
        "summary": "از متن دستورالعمل اختصاصی که خودتان در کادر زیر وارد و ذخیره می‌کنید به عنوان شخصیت مربی استفاده می‌شود.",
        "instruction": "",
    },
}


# ===================================================================
# ۳. ب) کاتالوگ اسلش‌کامندهای داخلی (BUILTIN_COMMANDS) و موتور پارسر
# ===================================================================

BUILTIN_COMMANDS: Dict[str, Dict[str, str]] = {
    "review": {
        "trigger": "review",
        "description": "بازبینی دقیق کد از نظر باگ منطقی، کیفیت طراحی و موارد مرزی",
        "template": (
            "لطفاً مورد زیر را با دقت مهندسی بازبینی (Code Review) کن. "
            "باگ‌های منطقی، مشکلات کیفیت طراحی، موارد مرزی (Edge Cases) و ریسک‌های احتمالی را استخراج کرده "
            "و پیشنهادهای اصلاحی را به صورت اولویت‌بندی‌شده ارائه بده:\n\n{input}"
        ),
    },
    "optimize": {
        "trigger": "optimize",
        "description": "تحلیل گلوگاه‌های عملکردی (زمان و حافظه) و ارائه نسخه بهینه با مقایسه",
        "template": (
            "لطفاً مورد زیر را از نظر کارایی، پیچیدگی زمانی و مصرف حافظه تحلیل کن؛ "
            "گلوگاه‌های عملکردی را دقیقاً مشخص نما و نسخه یا رویکرد بهینه‌شده را همراه با مقایسه قبل و بعد توضیح بده:\n\n{input}"
        ),
    },
    "explain": {
        "trigger": "explain",
        "description": "توضیح ساده، ساختارمند و خط‌به‌خط عملکرد کد یا مفهوم فنی با مثال",
        "template": (
            "لطفاً کد یا مفهوم فنی زیر را به زبان ساده، ساختارمند و خط‌به‌خط توضیح بده؛ "
            "جریان اجرا را شفاف کن و برای درک بهتر یک مثال کاربردی کوتاه بیاور:\n\n{input}"
        ),
    },
    "debug": {
        "trigger": "debug",
        "description": "عیب‌یابی ریشه‌ای خطا، علت دقیق رخداد، اصلاح قطعی و پیشگیری",
        "template": (
            "لطفاً خطا یا مسئله زیر را به صورت ریشه‌ای عیب‌یابی (Debug) کن:\n"
            "۱. علت دقیق رخداد خطا را مشخص کن.\n"
            "۲. مسیر و اصلاح قطعی برای برطرف کردن آن را شرح بده.\n"
            "۳. راهکار مهندسی برای پیشگیری از تکرار این نوع خطا در آینده را بیان کن:\n\n{input}"
        ),
    },
    "test": {
        "trigger": "test",
        "description": "نوشتن تست‌های واحد جامع شامل سناریوهای عادی، مرزی و خطا",
        "template": (
            "متناسب با زبان برنامه‌نویسی متن، مجموعه‌ای جامع از تست‌های واحد (Unit Tests) برای مورد زیر طراحی کن "
            "که سناریوهای عادی (Happy Path)، حالت‌های مرزی (Edge Cases) و مدیریت خطاها/استثناها را به‌طور کامل پوشش دهد:\n\n{input}"
        ),
    },
    "refactor": {
        "trigger": "refactor",
        "description": "بازساختاری کد برای افزایش خوانایی و ماژولار بودن بدون تغییر رفتار",
        "template": (
            "لطفاً کد زیر را با هدف افزایش خوانایی، ماژولار بودن و کاهش پیچیدگی بازساختاری (Refactor) کن، "
            "به طوری که رفتار بیرونی آن هیچ تغییری نکند و دلایل کلیدی تغییرات را به اختصار توضیح بده:\n\n{input}"
        ),
    },
    "steps": {
        "trigger": "steps",
        "description": "شکستن مسئله یا پروژه به نقشه راه گام‌به‌گام و قابل اجرا",
        "template": (
            "لطفاً مسئله یا پروژه زیر را به یک نقشه راه گام‌به‌گام، عملی و اولویت‌بندی‌شده بشکن؛ "
            "برای هر مرحله هدف مشخص، خروجی مورد انتظار و نکات کلیدی اجرا را بنویس:\n\n{input}"
        ),
    },
}


def normalize_custom_trigger(raw_trigger: Any) -> str:
    """نرمال‌سازی نام دستور سفارشی با حذف اسلش ابتدایی، فاصله‌ها و تبدیل به حروف کوچک."""
    return str(raw_trigger or "").strip().lstrip("/").strip().lower()


def is_valid_custom_trigger(trigger: str) -> bool:
    """اعتبارسنجی نام دستور سفارشی بر اساس الگوی اجباری `^[a-z0-9_-]{2,24}$`."""
    return bool(CUSTOM_TRIGGER_REGEX.match(str(trigger or "")))


def apply_command_template(template: str, payload: str) -> str:
    """
    جایگذاری دقیق بدنه پیام کاربر در قالب اسلش‌کامند:
    - در صورت خالی بودن payload، متن استاندارد ارجاع به پیام‌های اخیر جایگزین می‌شود.
    - اگر `{input}` در قالب باشد جایگذاری می‌شود؛ در غیر این صورت متن با دو خط جدید به انتهای قالب الحاق می‌گردد.
    """
    clean_template = str(template or "").strip()
    clean_payload = str(payload or "").strip()
    effective_input = clean_payload if clean_payload else EMPTY_PAYLOAD_FALLBACK_TEXT

    if "{input}" in clean_template:
        return clean_template.replace("{input}", effective_input)
    if not clean_template:
        return effective_input
    return f"{clean_template}\n\n{effective_input}"


def expand_slash_command(
    user_text: Any,
    merged_commands: Dict[str, Dict[str, str]],
    *,
    enabled: bool = True,
) -> str:
    """
    موتور پارسر دقیق اسلش‌کامندها روی متن ورودی کاربر:
    - در صورت غیرفعال بودن موتور یا خالی/غیرمتنی بودن ورودی، متن دست‌نخورده بازگردانده می‌شود.
    - صرفاً روی تطابق دقیق با جدول دستورات ثبت‌شده در ابتدای متن عمل می‌کند تا مسیرهای یونیکس
      (`/etc/nginx/nginx.conf`)، کامنت‌ها (`// todo`) و دستورات ناشناخته (`/unknown`) تغییر نکنند.
    """
    if user_text is None:
        return ""
    original_text = str(user_text)
    if not enabled or not original_text.strip():
        return original_text

    trimmed_leading = original_text.lstrip()
    match = SLASH_COMMAND_REGEX.match(trimmed_leading)
    if not match:
        return original_text

    trigger = match.group(1).lower()
    payload = (match.group(2) or "").strip()

    cmd_entry = merged_commands.get(trigger)
    if not isinstance(cmd_entry, dict):
        return original_text

    template = str(cmd_entry.get("template", "")).strip()
    if not template:
        return original_text

    return apply_command_template(template, payload)


# ===================================================================
# ۴. ج) تزریق امن بلوک حالت مربی به System Prompt
# ===================================================================

def build_system_prompt_with_mode(
    prompt: Any,
    active_mode_id: str,
    custom_mode_prompt: str = "",
) -> str:
    """
    الحاق ساختارمند بلوک `<active_mentor_mode ...>` به انتهای System Prompt:
    - در حالت `default` یا حالت `custom` با متن خالی، پرامپت اصلی دست‌نخورده بازگردانده می‌شود.
    - هیچ تغییری در تگ‌های `<user_skill_profile>` و `<user_memory>` ایجاد نمی‌کند.
    """
    base_prompt = "" if prompt is None else str(prompt)
    cleaned_base = _EXISTING_MENTOR_BLOCK_RE.sub("\n", base_prompt).rstrip()

    mode_id = str(active_mode_id or "default").strip().lower()
    if mode_id not in MENTOR_MODES or mode_id == "default":
        return base_prompt

    mode_meta = MENTOR_MODES[mode_id]
    mode_title = mode_meta["title"]

    if mode_id == "custom":
        instruction_text = str(custom_mode_prompt or "").strip()
        if not instruction_text:
            return base_prompt
    else:
        instruction_text = str(mode_meta.get("instruction", "")).strip()
        if not instruction_text:
            return base_prompt

    mentor_block = (
        f'\n\n<active_mentor_mode id="{mode_id}" name="{mode_title}">\n'
        f"{instruction_text}\n"
        "توجه: این نقش نباید ساختار خروجی‌های رابط کاربری پویا، پروفایل سطح مهارت (<user_skill_profile>) "
        "یا حافظه میان‌چتی (<user_memory>) را نقض یا نادیده بگیرد.\n"
        "</active_mentor_mode>"
    )
    return f"{cleaned_base}{mentor_block}" if cleaned_base else mentor_block.lstrip()


# ===================================================================
# ۵. د) لایه مدیریت داده و ذخیره‌سازی ایزوله (PromptModesRepository)
# ===================================================================

class PromptModesRepository:
    """
    لایه دسترسی داده کاملاً ایزوله روی `PluginContext.get_setting` و `set_setting`
    (جدول `plugin_settings` در SQLite) بدون ایجاد هیچ فایل خارجی روی دیسک.
    """

    def __init__(self, context: PluginContext) -> None:
        self._context = context

    def get_active_mode_id(self) -> str:
        raw = str(self._context.get_setting(KEY_ACTIVE_MODE_ID, "default") or "default").strip().lower()
        return raw if raw in MENTOR_MODES else "default"

    def set_active_mode_id(self, mode_id: str) -> bool:
        clean_id = str(mode_id or "default").strip().lower()
        if clean_id not in MENTOR_MODES:
            clean_id = "default"
        return self._context.set_setting(KEY_ACTIVE_MODE_ID, clean_id)

    def get_custom_mode_prompt(self) -> str:
        raw = self._context.get_setting(KEY_CUSTOM_MODE_PROMPT, "")
        return "" if raw is None else str(raw)

    def set_custom_mode_prompt(self, text: str) -> bool:
        return self._context.set_setting(KEY_CUSTOM_MODE_PROMPT, str(text or "").strip())

    def is_slash_commands_enabled(self) -> bool:
        raw = self._context.get_setting(KEY_SLASH_COMMANDS_ENABLED, "1")
        if isinstance(raw, bool):
            return raw
        return str(raw if raw is not None else "1").strip().lower() not in ("0", "false", "no", "off")

    def set_slash_commands_enabled(self, enabled: bool) -> bool:
        return self._context.set_setting(KEY_SLASH_COMMANDS_ENABLED, "1" if enabled else "0")

    @staticmethod
    def _normalize_custom_command(raw: Any) -> Optional[Dict[str, str]]:
        """اعتبارسنجی و نرمال‌سازی یک رکورد دستور سفارشی جهت جلوگیری از کرش در برابر داده‌های ناقص."""
        if not isinstance(raw, dict):
            return None
        trigger = normalize_custom_trigger(raw.get("trigger", ""))
        if not is_valid_custom_trigger(trigger):
            return None
        template = str(raw.get("template", "")).strip()
        if not template:
            return None
        description = str(raw.get("description", "") or "").strip() or f"دستور سفارشی /{trigger}"
        return {
            "trigger": trigger,
            "description": description,
            "template": template,
        }

    def load_custom_commands(self) -> List[Dict[str, str]]:
        """
        بارگذاری ایمن لیست دستورات سفارشی کاربر از `custom_commands_v1`:
        در صورت خرابی JSON یا نوع داده نامعتبر، خطا را با `context.log_error` ثبت کرده
        و لیست خالی برمی‌گرداند تا ارسال پیام‌های کاربر هرگز مختل نشود.
        """
        raw_val = self._context.get_setting(KEY_CUSTOM_COMMANDS, "")
        if raw_val in (None, ""):
            return []

        parsed: Any = raw_val
        if isinstance(raw_val, str):
            stripped = raw_val.strip()
            if not stripped:
                return []
            try:
                parsed = json.loads(stripped)
            except Exception as exc:
                self._context.log_error(f"خرابی داده JSON در {KEY_CUSTOM_COMMANDS}: {exc}")
                return []

        if not isinstance(parsed, list):
            self._context.log_error(
                f"نوع داده نامعتبر در {KEY_CUSTOM_COMMANDS} (انتظار list، دریافت {type(parsed).__name__})."
            )
            return []

        deduped: Dict[str, Dict[str, str]] = {}
        for entry in parsed:
            clean_cmd = self._normalize_custom_command(entry)
            if clean_cmd is not None:
                deduped[clean_cmd["trigger"]] = clean_cmd
        return list(deduped.values())

    def save_custom_commands(self, commands: List[Dict[str, str]]) -> bool:
        """ذخیره لیست دستورات سفارشی به صورت رشته JSON استاندارد در جدول `plugin_settings`."""
        cleaned: List[Dict[str, str]] = []
        seen = set()
        for entry in commands:
            norm = self._normalize_custom_command(entry)
            if norm is not None and norm["trigger"] not in seen:
                cleaned.append(norm)
                seen.add(norm["trigger"])

        try:
            serialized = json.dumps(cleaned, ensure_ascii=False)
            return self._context.set_setting(KEY_CUSTOM_COMMANDS, serialized)
        except Exception as exc:
            self._context.log_error(f"خطا در ذخیره‌سازی {KEY_CUSTOM_COMMANDS}: {exc}")
            return False

    def upsert_custom_command(
        self,
        trigger: str,
        description: str,
        template: str,
    ) -> Tuple[bool, str]:
        """افزودن یا به‌روزرسانی یک دستور سفارشی همراه با اعتبارسنجی دقیق ورودی‌ها."""
        clean_trigger = normalize_custom_trigger(trigger)
        if not is_valid_custom_trigger(clean_trigger):
            return (
                False,
                "نام دستور نامعتبر است؛ فقط حروف کوچک انگلیسی، عدد، زیرخط (_) و خط تیره (-) بین ۲ تا ۲۴ کاراکتر مجاز است.",
            )

        clean_template = str(template or "").strip()
        if not clean_template:
            return False, "قالب پرامپت دستور نمی‌تواند خالی باشد."

        clean_desc = str(description or "").strip() or f"دستور سفارشی /{clean_trigger}"

        commands = self.load_custom_commands()
        updated = False
        new_entry = {
            "trigger": clean_trigger,
            "description": clean_desc,
            "template": clean_template,
        }
        for idx, item in enumerate(commands):
            if item["trigger"] == clean_trigger:
                commands[idx] = new_entry
                updated = True
                break
        if not updated:
            commands.append(new_entry)

        if not self.save_custom_commands(commands):
            return False, "خطا در ذخیره دستور سفارشی در پایگاه داده."

        action_fa = "به‌روزرسانی" if updated else "اضافه"
        return True, f"دستور /{clean_trigger} با موفقیت {action_fa} شد."

    def delete_custom_command(self, trigger: str) -> bool:
        """حذف یک دستور سفارشی بر اساس trigger."""
        clean_trigger = normalize_custom_trigger(trigger)
        commands = self.load_custom_commands()
        filtered = [c for c in commands if c["trigger"] != clean_trigger]
        if len(filtered) == len(commands):
            return False
        return self.save_custom_commands(filtered)

    def get_merged_commands(self) -> Dict[str, Dict[str, str]]:
        """
        ساخت جدول ادغام‌شده تمام اسلش‌کامندها:
        دستورات سفارشی کاربر در صورت هم‌نامی بر دستورات پیش‌فرض اولویت دارند.
        """
        merged: Dict[str, Dict[str, str]] = {
            trig: dict(meta) for trig, meta in BUILTIN_COMMANDS.items()
        }
        for custom in self.load_custom_commands():
            merged[custom["trigger"]] = dict(custom)
        return merged


# ===================================================================
# ۶. هـ) رابط کاربری تنظیمات افزونه (PromptModesSettingsWidget)
# ===================================================================

def _resolve_theme_tokens(
    context: PluginContext,
    override_tokens: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """استخراج ایمن کلیدهای تم فعال از Context همراه با مقادیر پیش‌فرض تم تیره CCR."""
    raw = override_tokens if isinstance(override_tokens, dict) else context.get_theme_tokens()
    if not isinstance(raw, dict):
        raw = {}

    resolved: Dict[str, str] = {}
    for key, fallback in DEFAULT_THEME_FALLBACK.items():
        val = raw.get(key)
        resolved[key] = str(val).strip() if isinstance(val, str) and val.strip() else fallback
    return resolved


class _CustomCommandCard(QFrame):
    """کارت فشرده و واکنش‌گرا برای نمایش یک دستور سفارشی کاربر همراه با دکمه حذف."""

    delete_requested = Signal(str)

    def __init__(
        self,
        cmd_data: Dict[str, str],
        is_override: bool,
        tokens: Dict[str, str],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.trigger = cmd_data["trigger"]
        self._tokens = tokens

        self.setObjectName("pmCmdCard")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(5)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self.trigger_badge = QLabel(f"/{self.trigger}")
        self.trigger_badge.setObjectName("pmTriggerBadge")
        self.trigger_badge.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.trigger_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(9)
        mono.setBold(True)
        self.trigger_badge.setFont(mono)
        top_row.addWidget(self.trigger_badge)

        if is_override:
            override_badge = QLabel("جایگزین پیش‌فرض")
            override_badge.setObjectName("pmOverrideBadge")
            override_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            top_row.addWidget(override_badge)

        top_row.addStretch(1)

        self.btn_delete = QPushButton("حذف")
        self.btn_delete.setObjectName("pmDangerBtn")
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setFixedHeight(24)
        self.btn_delete.clicked.connect(lambda: self.delete_requested.emit(self.trigger))
        top_row.addWidget(self.btn_delete)

        layout.addLayout(top_row)

        self.desc_lbl = QLabel(cmd_data.get("description", ""))
        self.desc_lbl.setObjectName("pmCmdDesc")
        self.desc_lbl.setWordWrap(True)
        self.desc_lbl.setMinimumWidth(0)
        layout.addWidget(self.desc_lbl)

        preview_raw = " ".join(str(cmd_data.get("template", "")).splitlines()).strip()
        if len(preview_raw) > 110:
            preview_raw = preview_raw[:109].rstrip() + "…"
        self.tpl_lbl = QLabel(preview_raw)
        self.tpl_lbl.setObjectName("pmCmdPreview")
        self.tpl_lbl.setWordWrap(True)
        self.tpl_lbl.setMinimumWidth(0)
        layout.addWidget(self.tpl_lbl)

        self.apply_theme(tokens)

    def apply_theme(self, tokens: Dict[str, str]) -> None:
        self._tokens = tokens
        self.setStyleSheet(f"""
            QFrame#pmCmdCard {{
                background-color: {tokens['bg']};
                border: 1px solid {tokens['border']};
                border-radius: 8px;
            }}
            QLabel#pmTriggerBadge {{
                background-color: rgba(236, 72, 153, 0.16);
                color: {tokens['accent']};
                border: 1px solid {tokens['accent']};
                border-radius: 6px;
                padding: 2px 7px;
            }}
            QLabel#pmOverrideBadge {{
                background-color: rgba(245, 158, 11, 0.16);
                color: #FBBF24;
                border: 1px solid rgba(245, 158, 11, 0.42);
                border-radius: 6px;
                padding: 1px 6px;
                font-size: 10px;
                font-weight: bold;
            }}
            QLabel#pmCmdDesc {{
                color: {tokens['text']};
                font-size: 11.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#pmCmdPreview {{
                color: {tokens['muted']};
                font-size: 10.5px;
                background: transparent;
                border: none;
            }}
            QPushButton#pmDangerBtn {{
                background-color: rgba(239, 68, 68, 0.12);
                color: #EF4444;
                border: 1px solid rgba(239, 68, 68, 0.35);
                border-radius: 5px;
                padding: 2px 9px;
                font-size: 10.5px;
                font-weight: bold;
            }}
            QPushButton#pmDangerBtn:hover {{
                background-color: #EF4444;
                color: #FFFFFF;
                border: 1px solid #EF4444;
            }}
        """)


class PromptModesSettingsWidget(QWidget):
    """
    ویجت تنظیمات اختصاصی افزونه `prompt_modes` (قابل نمایش درون پنل مدیریت افزونه‌ها):
    - بخش ۱: انتخاب حالت مربی تخصصی (۶ حالت)، توضیح پویا، کادر دستورالعمل سفارشی و دکمه ذخیره.
    - بخش ۲: فعال/غیرفعال‌سازی موتور اسلش‌کامندها، لیست بازشونده دستورات پیش‌فرض،
      لیست دستورات سفارشی کاربر و فرم افزودن دستور جدید با اعتبارسنجی درون‌فرمی.
    """

    def __init__(self, context: PluginContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.context = context
        self.repo = PromptModesRepository(context)
        self._tokens: Dict[str, str] = _resolve_theme_tokens(context)
        self._custom_cards: List[_CustomCommandCard] = []

        self.setObjectName("promptModesSettingsRoot")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._build_ui()
        self._load_state_into_ui()
        self._apply_theme()

    # ---------------------------------------------------------------
    # ساخت ساختار رابط کاربری واکنش‌گرا بدون اسکرول افقی
    # ---------------------------------------------------------------

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # اسکرول‌اریای عمودی بدون اسکرول افقی جهت سازگاری کامل با عرض پویای پنل کشویی و دیالوگ
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setStyleSheet("background: transparent;")

        self.content_widget = QWidget()
        self.content_widget.setMinimumWidth(0)
        self.content_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.content_widget.setStyleSheet("background: transparent;")

        body = QVBoxLayout(self.content_widget)
        body.setContentsMargins(4, 2, 4, 8)
        body.setSpacing(14)

        body.addWidget(self._build_mentor_mode_section())
        body.addWidget(self._build_slash_commands_section())
        body.addStretch(1)

        self.scroll_area.setWidget(self.content_widget)
        outer.addWidget(self.scroll_area)

    def _build_mentor_mode_section(self) -> QFrame:
        section = QFrame()
        section.setObjectName("pmSectionFrame")
        section.setMinimumWidth(0)
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        layout = QVBoxLayout(section)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(9)

        sec_title = QLabel("۱. تنظیمات حالت مربی تخصصی")
        sec_title.setObjectName("pmSectionTitle")
        sec_title.setWordWrap(True)
        sec_title.setMinimumWidth(0)
        layout.addWidget(sec_title)

        lbl_select = QLabel("شخصیت فعال مربی در گفتگوها:")
        lbl_select.setObjectName("pmFieldLabel")
        lbl_select.setMinimumWidth(0)
        layout.addWidget(lbl_select)

        self.mode_combo = QComboBox()
        self.mode_combo.setObjectName("pmCombo")
        self.mode_combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.mode_combo.setMinimumWidth(0)
        self.mode_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.mode_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        for mode_id in MENTOR_MODE_ORDER:
            self.mode_combo.addItem(MENTOR_MODES[mode_id]["title"], mode_id)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_selection_changed)
        layout.addWidget(self.mode_combo)

        # برچسب راهنمای پویا برای نمایش خلاصه رفتار حالت انتخاب‌شده
        self.mode_summary_lbl = QLabel("")
        self.mode_summary_lbl.setObjectName("pmSummaryBox")
        self.mode_summary_lbl.setWordWrap(True)
        self.mode_summary_lbl.setMinimumWidth(0)
        self.mode_summary_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.mode_summary_lbl)

        # کانتینر کادر دستورالعمل سفارشی (فقط در حالت custom نمایان است)
        self.custom_prompt_container = QWidget()
        self.custom_prompt_container.setStyleSheet("background: transparent;")
        self.custom_prompt_container.setMinimumWidth(0)
        custom_col = QVBoxLayout(self.custom_prompt_container)
        custom_col.setContentsMargins(0, 2, 0, 0)
        custom_col.setSpacing(5)

        lbl_custom = QLabel("متن دستورالعمل سفارشی مربی:")
        lbl_custom.setObjectName("pmFieldLabel")
        lbl_custom.setMinimumWidth(0)
        custom_col.addWidget(lbl_custom)

        self.custom_prompt_edit = QPlainTextEdit()
        self.custom_prompt_edit.setObjectName("pmTextArea")
        self.custom_prompt_edit.setMinimumWidth(0)
        self.custom_prompt_edit.setMinimumHeight(105)
        self.custom_prompt_edit.setMaximumHeight(180)
        self.custom_prompt_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.custom_prompt_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.custom_prompt_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.custom_prompt_edit.setPlaceholderText(
            "مثلاً: همیشه پاسخ‌ها را با رویکرد امنیت سایبری بررسی کن و پیش از ارائه راه‌حل، ۲ ریسک کلیدی را نام ببر..."
        )
        self.custom_prompt_edit.textChanged.connect(self._clear_mode_error)
        custom_col.addWidget(self.custom_prompt_edit)

        layout.addWidget(self.custom_prompt_container)

        # هشدار درون‌فرمی برای حالت سفارشی خالی
        self.mode_error_lbl = QLabel("")
        self.mode_error_lbl.setObjectName("pmInlineError")
        self.mode_error_lbl.setWordWrap(True)
        self.mode_error_lbl.setMinimumWidth(0)
        self.mode_error_lbl.hide()
        layout.addWidget(self.mode_error_lbl)

        # دکمه ذخیره تنظیمات مربی
        self.btn_save_mode = QPushButton("💾 ذخیره تنظیمات مربی")
        self.btn_save_mode.setObjectName("pmPrimaryBtn")
        self.btn_save_mode.setMinimumWidth(0)
        self.btn_save_mode.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_save_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_mode.clicked.connect(self._on_save_mode_clicked)
        layout.addWidget(self.btn_save_mode)

        return section

    def _build_slash_commands_section(self) -> QFrame:
        section = QFrame()
        section.setObjectName("pmSectionFrame")
        section.setMinimumWidth(0)
        section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        layout = QVBoxLayout(section)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        sec_title = QLabel("۲. مدیریت اسلش‌کامندها")
        sec_title.setObjectName("pmSectionTitle")
        sec_title.setWordWrap(True)
        sec_title.setMinimumWidth(0)
        layout.addWidget(sec_title)

        # چک‌باکس فعال/غیرفعال‌سازی کل موتور اسلش‌کامندها با ذخیره آنی
        self.slash_enable_check = QCheckBox("موتور تبدیل اسلش‌کامندها فعال باشد")
        self.slash_enable_check.setObjectName("pmCheckBox")
        self.slash_enable_check.setMinimumWidth(0)
        self.slash_enable_check.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.slash_enable_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slash_enable_check.toggled.connect(self._on_slash_toggle_changed)
        layout.addWidget(self.slash_enable_check)

        # بخش بازشونده فهرست دستورات پیش‌فرض داخلی
        self.btn_toggle_builtins = QPushButton("▸ نمایش دستورات پیش‌فرض داخلی (۷ دستور)")
        self.btn_toggle_builtins.setObjectName("pmCollapseBtn")
        self.btn_toggle_builtins.setCheckable(True)
        self.btn_toggle_builtins.setChecked(False)
        self.btn_toggle_builtins.setMinimumWidth(0)
        self.btn_toggle_builtins.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_toggle_builtins.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_builtins.toggled.connect(self._on_toggle_builtins_list)
        layout.addWidget(self.btn_toggle_builtins)

        self.builtins_box = QFrame()
        self.builtins_box.setObjectName("pmBuiltinsBox")
        self.builtins_box.setMinimumWidth(0)
        self.builtins_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        b_layout = QVBoxLayout(self.builtins_box)
        b_layout.setContentsMargins(10, 8, 10, 8)
        b_layout.setSpacing(6)

        mono_font = QFont("Consolas")
        mono_font.setStyleHint(QFont.StyleHint.Monospace)
        mono_font.setPointSize(9)
        mono_font.setBold(True)

        for trig, meta in BUILTIN_COMMANDS.items():
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)

            cmd_lbl = QLabel(f"/{trig}")
            cmd_lbl.setObjectName("pmBuiltinCmdName")
            cmd_lbl.setFont(mono_font)
            cmd_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            cmd_lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

            desc_lbl = QLabel(meta["description"])
            desc_lbl.setObjectName("pmBuiltinCmdDesc")
            desc_lbl.setWordWrap(True)
            desc_lbl.setMinimumWidth(0)
            desc_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

            row.addWidget(cmd_lbl, alignment=Qt.AlignmentFlag.AlignTop)
            row.addWidget(desc_lbl, stretch=1)
            b_layout.addLayout(row)

        self.builtins_box.hide()
        layout.addWidget(self.builtins_box)

        # زیربخش لیست دستورات سفارشی تعریف‌شده توسط کاربر
        custom_list_title = QLabel("دستورات سفارشی شما:")
        custom_list_title.setObjectName("pmFieldLabel")
        custom_list_title.setMinimumWidth(0)
        layout.addWidget(custom_list_title)

        self.custom_list_container = QWidget()
        self.custom_list_container.setStyleSheet("background: transparent;")
        self.custom_list_container.setMinimumWidth(0)
        self.custom_list_layout = QVBoxLayout(self.custom_list_container)
        self.custom_list_layout.setContentsMargins(0, 0, 0, 0)
        self.custom_list_layout.setSpacing(7)

        self.empty_custom_lbl = QLabel("هنوز دستور سفارشی ثبت نکرده‌اید.")
        self.empty_custom_lbl.setObjectName("pmSubtleText")
        self.empty_custom_lbl.setWordWrap(True)
        self.empty_custom_lbl.setMinimumWidth(0)
        self.custom_list_layout.addWidget(self.empty_custom_lbl)

        layout.addWidget(self.custom_list_container)

        # فرم سبک افزودن دستور سفارشی جدید
        add_box = QFrame()
        add_box.setObjectName("pmAddFormFrame")
        add_box.setMinimumWidth(0)
        add_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        add_layout = QVBoxLayout(add_box)
        add_layout.setContentsMargins(10, 10, 10, 10)
        add_layout.setSpacing(7)

        add_header = QLabel("افزودن دستور سفارشی جدید:")
        add_header.setObjectName("pmFieldLabel")
        add_header.setMinimumWidth(0)
        add_layout.addWidget(add_header)

        lbl_trig = QLabel("نام دستور بدون اسلش (مثلاً doc یا sql_opt):")
        lbl_trig.setObjectName("pmSubtleText")
        lbl_trig.setWordWrap(True)
        lbl_trig.setMinimumWidth(0)
        self.ed_trigger = QLineEdit()
        self.ed_trigger.setObjectName("pmInput")
        self.ed_trigger.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.ed_trigger.setPlaceholderText("doc")
        self.ed_trigger.setMinimumWidth(0)
        self.ed_trigger.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.ed_trigger.textChanged.connect(self._clear_cmd_error)
        add_layout.addWidget(lbl_trig)
        add_layout.addWidget(self.ed_trigger)

        lbl_desc = QLabel("توضیح کوتاه (اختیاری):")
        lbl_desc.setObjectName("pmSubtleText")
        lbl_desc.setMinimumWidth(0)
        self.ed_desc = QLineEdit()
        self.ed_desc.setObjectName("pmInput")
        self.ed_desc.setPlaceholderText("تولید داک‌استرینگ استاندارد برای کد")
        self.ed_desc.setMinimumWidth(0)
        self.ed_desc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        add_layout.addWidget(lbl_desc)
        add_layout.addWidget(self.ed_desc)

        lbl_tpl = QLabel("قالب پرامپت (می‌توانید از {input} برای محل درج پیام استفاده کنید):")
        lbl_tpl.setObjectName("pmSubtleText")
        lbl_tpl.setWordWrap(True)
        lbl_tpl.setMinimumWidth(0)
        self.ed_template = QPlainTextEdit()
        self.ed_template.setObjectName("pmTextArea")
        self.ed_template.setMinimumWidth(0)
        self.ed_template.setMinimumHeight(88)
        self.ed_template.setMaximumHeight(150)
        self.ed_template.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.ed_template.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.ed_template.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.ed_template.setPlaceholderText("برای کد زیر داک‌استرینگ استاندارد بنویس:\n\n{input}")
        self.ed_template.textChanged.connect(self._clear_cmd_error)
        add_layout.addWidget(lbl_tpl)
        add_layout.addWidget(self.ed_template)

        self.cmd_error_lbl = QLabel("")
        self.cmd_error_lbl.setObjectName("pmInlineError")
        self.cmd_error_lbl.setWordWrap(True)
        self.cmd_error_lbl.setMinimumWidth(0)
        self.cmd_error_lbl.hide()
        add_layout.addWidget(self.cmd_error_lbl)

        self.btn_add_cmd = QPushButton("+ افزودن دستور")
        self.btn_add_cmd.setObjectName("pmSecondaryBtn")
        self.btn_add_cmd.setMinimumWidth(0)
        self.btn_add_cmd.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_add_cmd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_cmd.clicked.connect(self._on_add_command_clicked)
        add_layout.addWidget(self.btn_add_cmd)

        layout.addWidget(add_box)
        return section

    # ---------------------------------------------------------------
    # بارگذاری وضعیت اولیه و هندلرهای تعامل کاربر
    # ---------------------------------------------------------------

    def _load_state_into_ui(self) -> None:
        active_mode = self.repo.get_active_mode_id()
        idx = self.mode_combo.findData(active_mode)
        self.mode_combo.blockSignals(True)
        self.mode_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.mode_combo.blockSignals(False)

        self.custom_prompt_edit.blockSignals(True)
        self.custom_prompt_edit.setPlainText(self.repo.get_custom_mode_prompt())
        self.custom_prompt_edit.blockSignals(False)
        self._on_mode_selection_changed()

        slash_enabled = self.repo.is_slash_commands_enabled()
        self.slash_enable_check.blockSignals(True)
        self.slash_enable_check.setChecked(slash_enabled)
        self.slash_enable_check.blockSignals(False)

        self._rebuild_custom_commands_list()

    def _on_mode_selection_changed(self) -> None:
        mode_id = str(self.mode_combo.currentData() or "default")
        meta = MENTOR_MODES.get(mode_id, MENTOR_MODES["default"])
        self.mode_summary_lbl.setText(meta["summary"])
        self.custom_prompt_container.setVisible(mode_id == "custom")
        self._clear_mode_error()

    def _clear_mode_error(self) -> None:
        if self.mode_error_lbl.isVisible():
            self.mode_error_lbl.clear()
            self.mode_error_lbl.hide()

    def _on_save_mode_clicked(self) -> None:
        mode_id = str(self.mode_combo.currentData() or "default")
        custom_text = self.custom_prompt_edit.toPlainText().strip()

        if mode_id == "custom" and not custom_text:
            self.mode_error_lbl.setText("⚠️ برای حالت «دستورالعمل سفارشی»، لطفاً متن دستورالعمل را وارد کنید.")
            self.mode_error_lbl.show()
            self.custom_prompt_edit.setFocus()
            return

        self.repo.set_active_mode_id(mode_id)
        if mode_id == "custom" or custom_text:
            self.repo.set_custom_mode_prompt(custom_text)

        self._clear_mode_error()
        self.context.notify("تنظیمات حالت مربی ذخیره شد.", "info")

    def _on_slash_toggle_changed(self, checked: bool) -> None:
        is_on = bool(checked)
        self.repo.set_slash_commands_enabled(is_on)
        msg = "موتور اسلش‌کامندها فعال شد." if is_on else "موتور اسلش‌کامندها غیرفعال شد."
        self.context.notify(msg, "info")

    def _on_toggle_builtins_list(self, checked: bool) -> None:
        self.builtins_box.setVisible(bool(checked))
        arrow = "▾" if checked else "▸"
        action_txt = "بستن" if checked else "نمایش"
        self.btn_toggle_builtins.setText(f"{arrow} {action_txt} دستورات پیش‌فرض داخلی ({len(BUILTIN_COMMANDS)} دستور)")

    def _rebuild_custom_commands_list(self) -> None:
        for card in self._custom_cards:
            self.custom_list_layout.removeWidget(card)
            card.deleteLater()
        self._custom_cards.clear()

        customs = self.repo.load_custom_commands()
        if not customs:
            self.empty_custom_lbl.show()
            return

        self.empty_custom_lbl.hide()
        for cmd in customs:
            is_override = cmd["trigger"] in BUILTIN_COMMANDS
            card = _CustomCommandCard(cmd, is_override, self._tokens, parent=self.custom_list_container)
            card.delete_requested.connect(self._on_delete_custom_command)
            self.custom_list_layout.addWidget(card)
            self._custom_cards.append(card)

    def _clear_cmd_error(self) -> None:
        if self.cmd_error_lbl.isVisible():
            self.cmd_error_lbl.clear()
            self.cmd_error_lbl.hide()

    def _on_add_command_clicked(self) -> None:
        raw_trigger = self.ed_trigger.text()
        raw_desc = self.ed_desc.text()
        raw_tpl = self.ed_template.toPlainText()

        ok, message = self.repo.upsert_custom_command(raw_trigger, raw_desc, raw_tpl)
        if not ok:
            self.cmd_error_lbl.setText(f"⚠️ {message}")
            self.cmd_error_lbl.show()
            return

        self._clear_cmd_error()
        self.ed_trigger.clear()
        self.ed_desc.clear()
        self.ed_template.clear()
        self._rebuild_custom_commands_list()
        self.context.notify(message, "success")

    def _on_delete_custom_command(self, trigger: str) -> None:
        if self.repo.delete_custom_command(trigger):
            self._rebuild_custom_commands_list()
            self.context.notify(f"دستور سفارشی /{trigger} حذف شد.", "info")

    # ---------------------------------------------------------------
    # هماهنگی زنده با تم تاریک/روشن و رنگ تاکیدی CCR
    # ---------------------------------------------------------------

    def _apply_theme(self, theme_tokens: Optional[Dict[str, Any]] = None) -> None:
        tokens = _resolve_theme_tokens(self.context, theme_tokens)
        self._tokens = tokens

        self.setStyleSheet(f"""
            QWidget#promptModesSettingsRoot {{
                background-color: transparent;
                color: {tokens['text']};
            }}
            QFrame#pmSectionFrame {{
                background-color: {tokens['panel']};
                border: 1px solid {tokens['border']};
                border-radius: 10px;
            }}
            QFrame#pmBuiltinsBox,
            QFrame#pmAddFormFrame {{
                background-color: {tokens['bg']};
                border: 1px solid {tokens['border']};
                border-radius: 8px;
            }}
            QLabel#pmSectionTitle {{
                color: {tokens['accent']};
                font-size: 13px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#pmFieldLabel {{
                color: {tokens['text']};
                font-size: 11.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#pmSubtleText {{
                color: {tokens['muted']};
                font-size: 11px;
                background: transparent;
                border: none;
            }}
            QLabel#pmSummaryBox {{
                color: {tokens['muted']};
                background-color: {tokens['bg']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 8px 10px;
                font-size: 11.5px;
            }}
            QLabel#pmBuiltinCmdName {{
                color: {tokens['accent']};
                background-color: rgba(236, 72, 153, 0.12);
                border: 1px solid rgba(236, 72, 153, 0.35);
                border-radius: 5px;
                padding: 1px 6px;
            }}
            QLabel#pmBuiltinCmdDesc {{
                color: {tokens['muted']};
                font-size: 11px;
                background: transparent;
                border: none;
            }}
            QLabel#pmInlineError {{
                color: #EF4444;
                background-color: rgba(239, 68, 68, 0.12);
                border: 1px solid rgba(239, 68, 68, 0.42);
                border-radius: 6px;
                padding: 6px 8px;
                font-size: 11px;
                font-weight: bold;
            }}
            QComboBox#pmCombo {{
                background-color: {tokens['bg']};
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 6px 8px;
                font-size: 12px;
            }}
            QComboBox#pmCombo:focus {{
                border: 1px solid {tokens['accent']};
            }}
            QComboBox#pmCombo QAbstractItemView {{
                background-color: {tokens['panel']};
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                selection-background-color: {tokens['accent']};
                selection-color: #FFFFFF;
            }}
            QLineEdit#pmInput,
            QPlainTextEdit#pmTextArea {{
                background-color: {tokens['panel']};
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 6px 8px;
                font-size: 11.5px;
                selection-background-color: {tokens['accent']};
            }}
            QLineEdit#pmInput:focus,
            QPlainTextEdit#pmTextArea:focus {{
                border: 1px solid {tokens['accent']};
            }}
            QCheckBox#pmCheckBox {{
                color: {tokens['text']};
                font-size: 12px;
                font-weight: bold;
                spacing: 8px;
                background: transparent;
            }}
            QPushButton#pmPrimaryBtn {{
                background-color: {tokens['accent']};
                color: #FFFFFF;
                border: none;
                border-radius: 7px;
                padding: 7px 12px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton#pmPrimaryBtn:hover {{
                background-color: {tokens['accent_hover']};
            }}
            QPushButton#pmPrimaryBtn:pressed {{
                background-color: {tokens['accent_pressed']};
            }}
            QPushButton#pmSecondaryBtn {{
                background-color: rgba(148, 163, 184, 0.14);
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 6px 10px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QPushButton#pmSecondaryBtn:hover {{
                background-color: {tokens['hover']};
                border: 1px solid {tokens['accent']};
            }}
            QPushButton#pmCollapseBtn {{
                background-color: {tokens['bg']};
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 6px 10px;
                font-size: 11.5px;
                text-align: right;
            }}
            QPushButton#pmCollapseBtn:hover {{
                border: 1px solid {tokens['accent']};
            }}
        """)

        for card in self._custom_cards:
            card.apply_theme(tokens)


# ===================================================================
# ۷. و) کلاس اصلی و مدیریت چرخه حیات (PromptModesPlugin)
# ===================================================================

class PromptModesPlugin(BasePlugin):
    """
    کلاس ورودی رسمی افزونه `prompt_modes` مطابق قرارداد `BasePlugin` در CCR.
    دارای قابلیت‌های `chat_hook` و `settings_widget` (بدون اشغال فضا در داک کناری).
    """

    def __init__(self) -> None:
        super().__init__()
        self._settings_widget: Optional[PromptModesSettingsWidget] = None

    def on_load(self, context: PluginContext) -> None:
        """ذخیره رفرنس Context و اعتبارسنجی اولیه داده‌های ذخیره‌شده بدون ایجاد خطا."""
        super().on_load(context)
        self._context = context
        repo = PromptModesRepository(context)
        repo.get_active_mode_id()
        repo.load_custom_commands()

    def create_settings_widget(self, context: PluginContext) -> Optional[QWidget]:
        """ساخت و بازگرداندن ویجت تنظیمات اختصاصی جهت نمایش در پنل مدیریت افزونه‌ها."""
        self._context = context
        self._settings_widget = PromptModesSettingsWidget(context)
        return self._settings_widget

    def modify_system_prompt(self, prompt: str, context: PluginContext) -> str:
        """
        خواندن لحظه‌ای حالت مربی فعال از تنظیمات و تزریق ساختارمند `<active_mentor_mode>`
        به System Prompt بدون نیاز به ری‌استارت برنامه و بدون تداخل با پروفایل آزمون و حافظه.
        """
        repo = PromptModesRepository(context)
        active_mode_id = repo.get_active_mode_id()
        custom_prompt = repo.get_custom_mode_prompt()
        return build_system_prompt_with_mode(prompt, active_mode_id, custom_prompt)

    def on_before_send(self, user_text: str, context: PluginContext) -> str:
        """
        خواندن لحظه‌ای وضعیت اسلش‌کامندها و بسط میان‌برهای معتبر ابتدای پیام کاربر
        پیش از ارسال به مدل هوش مصنوعی.
        """
        repo = PromptModesRepository(context)
        enabled = repo.is_slash_commands_enabled()
        merged_commands = repo.get_merged_commands()
        return expand_slash_command(user_text, merged_commands, enabled=enabled)

    def on_theme_changed(self, theme_tokens: Dict[str, Any]) -> None:
        """هماهنگ‌سازی زنده رنگ‌بندی ویجت تنظیمات در صورت باز بودن."""
        if self._settings_widget is not None:
            try:
                self._settings_widget._apply_theme(theme_tokens)
            except RuntimeError:
                self._settings_widget = None

    def on_unload(self) -> None:
        """پاک‌سازی ایمن رفرنس‌ها هنگام غیرفعال‌سازی، حذف یا خروج از برنامه."""
        self._settings_widget = None
        super().on_unload()