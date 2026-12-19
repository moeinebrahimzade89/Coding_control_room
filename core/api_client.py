"""
لایه هسته و منطق برنامه (Core Layer) - معماری لایه‌بندی شده (مسیر: core/api_client.py)

ارتباط با سرویس‌های هوش مصنوعی، پشتیبانی از ساختار چندوجهی (Multimodal File & Image Payload)،
پردازش مجدد چندحالته (Multi-Mode Regeneration: normal, longer, shorter, creative, focused)،
کنترل شرطی تزریق پروفایل مهارتی ۵ سطحی (include_skill_profile) و حافظه بلندمدت میان‌چتی (include_memory)،
اعمال ایمن هوک‌های گفتگو (`chat_hook`: modify_system_prompt, on_before_send, on_after_response) و
تجمیع و اجرای ابزارهای هوش مصنوعی (`ai_tool`) افزونه‌های پایتونی از طریق `plugin_manager`،
موتور ساب‌ایجنت حافظه بلندمدت میان‌چتی (_sanitize_messages_for_memory, update_user_memory, MemorySyncWorker با صف‌بندی ایمن)،
موتور ارزیاب آزمون هوشمند تعیین سطح ۵ سطحی (evaluate_skill_assessment و AssessmentWorker)
همراه با اعتبارسنجی ظرفیت (حداکثر ۱ زبان، حداکثر ۳ مهارت، سقف ۲۵ سوال)، فشرده‌سازی Payload
و راستی‌آزمایی ریاضی پس از پاسخ مدل با compute_deterministic_score،
و پارسر اختصاصی معماری Generative UI.
"""

import os
import re
import json
import threading
import traceback
from collections import deque
from datetime import datetime
from typing import Tuple, Dict, Any, List, Optional

import requests
from PySide6.QtCore import QThread, Signal

# ایمپورت تنظیمات، پرامپت‌های متمرکز و دیتابیس
from core import config
from core.prompts import (
    RESEARCHER_SYSTEM_PROMPT,
    TITLE_SYSTEM_PROMPT,
    COLOR_SYSTEM_PROMPT,
    REGENERATE_MODIFIERS,
    ASSESSMENT_EVALUATOR_PROMPT,
    MEMORY_CONSOLIDATOR_PROMPT,
    format_skill_profile_block,
    strip_skill_profile_from_prompt,
    format_user_memory_block,
    strip_user_memory_from_prompt,
    apply_plugin_system_prompt_hooks,
)
from data import storage

# ایمپورت ایمن منبع واحد حقیقت برای قوانین ظرفیت، نرمال‌سازی و محاسبه قطعی امتیاز آزمون
try:
    from data import question_bank
except ImportError:
    question_bank = None

# ایمپورت ابزارهای ساب‌ایجنت محقق (پشتیبانی از ساختار آرایه‌ای چنددامنه‌ای)
from utils.search_tool import load_approved_sites, perform_site_search, SEARCH_TOOL_SCHEMA

# ایمپورت ایمن توابع کمکی پردازشگر فایل برای پاکسازی و نرمال‌سازی پیام‌های چندوجهی
try:
    from utils.file_processor import build_multimodal_message_content, strip_attached_file_tags_for_display
except ImportError:
    build_multimodal_message_content = None
    strip_attached_file_tags_for_display = None

# ---------------------------------------------------------
# ۱. ایمپورت ایمن کتابخانه‌ها (جلوگیری از کرش در صورت عدم نصب)
# ---------------------------------------------------------
try:
    from openai import OpenAI
    _has_openai = True
except ImportError:
    _has_openai = False

try:
    from groq import Groq
    _has_groq = True
except ImportError:
    _has_groq = False


# ---------------------------------------------------------
# ۲. ساخت کلاینت‌ها با زره محافظتی و قابلیت بازنشانی (Reload)
# ---------------------------------------------------------
_main_client = None
_cheap_client = None
_groq_client = None

# رفرنس فعال PluginManager ثبت‌شده توسط MainWindow برای اعمال خودکار هوک‌ها و ابزارها در چت
_active_plugin_manager: Optional[Any] = None
_MAX_PLUGIN_TOOL_ROUNDS: int = 4


def set_active_plugin_manager(plugin_manager: Optional[Any]) -> None:
    """ثبت یا حذف نمونه فعال `PluginManager` جهت استفاده پیش‌فرض در درخواست‌های گفتگو."""
    global _active_plugin_manager
    _active_plugin_manager = plugin_manager


def get_active_plugin_manager() -> Optional[Any]:
    """واکشی نمونه فعال `PluginManager` ثبت‌شده در لایه API."""
    return _active_plugin_manager


def init_clients():
    """
    راه‌اندازی یا بروزرسانی کلاینت‌های اتصال به هوش مصنوعی.
    این تابع ابتدا کلیدهای ذخیره شده توسط کاربر را بررسی می‌کند و در صورت عدم وجود،
    از مقادیر پیش‌فرض فایل config استفاده می‌کند.
    با هر بار تغییر کلیدها در تنظیمات، این تابع می‌تواند مجدداً فراخوانی شود.
    """
    global _main_client, _cheap_client, _groq_client

    _main_client = None
    _cheap_client = None
    _groq_client = None

    # خواندن کلیدهای شخصی کاربر از دیتابیس
    user_main_key = storage.get_setting("user_main_api_key", "").strip()
    user_groq_key = storage.get_setting("user_groq_api_key", "").strip()

    # تعیین کلید نهایی (اولویت با کاربر، سپس پیش‌فرض کانفیگ)
    final_main_key = user_main_key if user_main_key else getattr(config, "API_KEY", "")
    final_groq_key = user_groq_key if user_groq_key else getattr(config, "GROQ_API_KEY", "")

    if _has_openai:
        try:
            if final_main_key:
                _main_client = OpenAI(
                    api_key=final_main_key,
                    base_url=getattr(config, "BASE_URL", "https://api.gapgpt.app/v1"),
                    timeout=35.0,   # زمان کافی برای ارسال Payloadهای حاوی فایل یا تصویر Base64
                    max_retries=1,  # جلوگیری از قفل شدن طولانی ترد در صورت اختلال شبکه
                )

            # برای کلاینت ارزان، اگر کلید اختصاصی در کانفیگ نبود، از کلید اصلی استفاده می‌کنیم
            cheap_key = getattr(config, "CHEAP_API_KEY", "")
            if not cheap_key:
                cheap_key = final_main_key

            if cheap_key:
                _cheap_client = OpenAI(
                    api_key=cheap_key,
                    base_url=getattr(config, "CHEAP_BASE_URL", "https://api.gapgpt.app/v1"),
                    timeout=8.0,    # زمان انتظار کوتاه برای انتقال سریع به Groq در زمان قطعی
                    max_retries=0,  # بدون تکرار اضافی تا بلافاصله به سراغ Fallback برود
                )
        except Exception as e:
            print(f"OpenAI Init Error: {e}")

    if _has_groq:
        try:
            if final_groq_key and final_groq_key != "YOUR_GROQ_API_KEY_HERE":
                _groq_client = Groq(
                    api_key=final_groq_key,
                    timeout=15.0,
                    max_retries=0,  # جلوگیری از فریز شدن چند دقیقه‌ای در صورت فیلتر بودن Groq
                )
            elif os.environ.get("GROQ_API_KEY"):
                _groq_client = Groq(
                    timeout=15.0,
                    max_retries=0,
                )
        except Exception as e:
            print(f"Groq Init Error: {e}")


# مقداردهی اولیه کلاینت‌ها در زمان لود شدن ماژول
init_clients()


# ===================================================================
# ۳. پارسر اختصاصی JSON و معماری Generative UI (کارت، چک‌لیست، فرم، چیپ و ۵ تگ تحلیلی)
# ===================================================================

_GEN_UI_FENCE_RE = re.compile(
    r"```(?:gen-ui|gen_ui|generative-ui)\s*\n?(.*?)```",
    re.DOTALL | re.IGNORECASE
)

_GEN_UI_UNCLOSED_FENCE_RE = re.compile(
    r"```(?:gen-ui|gen_ui|generative-ui)\s*\n?.*$",
    re.DOTALL | re.IGNORECASE
)

_ANALYTICAL_TAG_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("architecture_tree", re.compile(r"<architecture-tree\b[^>]*>\s*(.*?)\s*</architecture-tree>", re.DOTALL | re.IGNORECASE)),
    ("benchmark_chart", re.compile(r"<benchmark-chart\b[^>]*>\s*(.*?)\s*</benchmark-chart>", re.DOTALL | re.IGNORECASE)),
    ("radar_chart", re.compile(r"<radar-chart\b[^>]*>\s*(.*?)\s*</radar-chart>", re.DOTALL | re.IGNORECASE)),
    ("tradeoff_matrix", re.compile(r"<tradeoff-matrix\b[^>]*>\s*(.*?)\s*</tradeoff-matrix>", re.DOTALL | re.IGNORECASE)),
    ("code_scorecard", re.compile(r"<code-scorecard\b[^>]*>\s*(.*?)\s*</code-scorecard>", re.DOTALL | re.IGNORECASE)),
]

_ANALYTICAL_UNCLOSED_TAG_RE = re.compile(
    r"<(?:architecture-tree|benchmark-chart|radar-chart|tradeoff-matrix|code-scorecard)\b[^>]*>.*$",
    re.DOTALL | re.IGNORECASE
)


def _sanitize_and_parse_json(raw_text: str) -> Dict[str, Any]:
    """
    پاکسازی هوشمند و تبدیل رشته خروجی مدل (حاوی تگ‌های تفکر، بلوک‌های کد یا کاماهای اضافی)
    به دیکشنری معتبر پایتون بدون بروز خطا.
    """
    if not raw_text or not str(raw_text).strip():
        return {}

    cleaned = str(raw_text).strip()
    # حذف بلوک‌های تفکر مدل‌های استدلالی
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL | re.IGNORECASE).strip()
    # حذف فنس‌های کد اطراف JSON در صورت وجود
    cleaned = re.sub(r"^```(?:json|gen-ui|gen_ui|generative-ui)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"```\s*$", "", cleaned).strip()

    candidates = [
        cleaned,
        re.sub(r",\s*([\]}])", r"\1", cleaned),
    ]
    for cand in candidates:
        try:
            parsed = json.loads(cand, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

    # استخراج داخلی‌ترین شیء JSON از اولین '{' تا آخرین '}'
    start_idx = cleaned.find("{")
    end_idx = cleaned.rfind("}")
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        sub = cleaned[start_idx:end_idx + 1]
        for cand in (sub, re.sub(r",\s*([\]}])", r"\1", sub)):
            try:
                parsed = json.loads(cand, strict=False)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass

    return {}


def parse_generative_ui(raw_text: str) -> Tuple[str, Dict[str, Any]]:
    """
    جداسازی کامل متن اصلی پاسخ هوش مصنوعی از تمام بلوک‌های رابط کاربری پویا (Generative UI):
    - استخراج و حذف بلوک‌های ```gen-ui ... ``` (شامل کارت‌ها، چک‌لیست پیشرفت، فرم‌های تعاملی و دکمه‌های چیپ).
    - استخراج و حذف ۵ تگ تحلیلی/نموداری (<architecture-tree>, <benchmark-chart>, <radar-chart>,
      <tradeoff-matrix>, <code-scorecard>).
    خروجی: `(clean_text, ui_data_dict)`
    """
    if not raw_text:
        return "", {}

    working_text = str(raw_text)
    ui_data: Dict[str, Any] = {}

    # ۱. استخراج ۵ تگ تحلیلی و نموداری و حذف آن‌ها از متن
    for key_name, pattern in _ANALYTICAL_TAG_PATTERNS:
        for match in pattern.finditer(working_text):
            parsed_tag = _sanitize_and_parse_json(match.group(1))
            if parsed_tag:
                ui_data[key_name] = parsed_tag
        working_text = pattern.sub("", working_text)

    # حذف تگ‌های تحلیلی ناقص یا بسته‌نشده در انتهای متن
    working_text = _ANALYTICAL_UNCLOSED_TAG_RE.sub("", working_text)

    # ۲. استخراج و حذف بلوک‌های فنس‌شده ```gen-ui ... ```
    for match in _GEN_UI_FENCE_RE.finditer(working_text):
        parsed_block = _sanitize_and_parse_json(match.group(1))
        if isinstance(parsed_block, dict):
            for k, v in parsed_block.items():
                if v:
                    ui_data[k] = v

    working_text = _GEN_UI_FENCE_RE.sub("", working_text)
    working_text = _GEN_UI_UNCLOSED_FENCE_RE.sub("", working_text)

    # ۳. نرمال‌سازی کلیدهای پایه در صورت وجود
    if "form" in ui_data and isinstance(ui_data["form"], dict) and "forms" not in ui_data:
        ui_data["forms"] = [ui_data["form"]]

    clean_text = re.sub(r"\n{3,}", "\n\n", working_text).strip()
    return clean_text, ui_data


# ===================================================================
# ۴. پردازش مجدد ۵ حالته، تزریق شرطی پروفایل مهارتی و حافظه میان‌چتی در چت اصلی
# ===================================================================

def _strip_skill_profile_block(text: str) -> str:
    """حذف کامل هرگونه بلوک `<user_skill_profile>` از متن پرامپت سیستم هنگام خاموش بودن ارسال نتایج آزمون."""
    return strip_skill_profile_from_prompt(text)


def _strip_user_memory_block(text: str) -> str:
    """حذف کامل هرگونه بلوک `<user_memory>` از متن پرامپت سیستم هنگام خاموش بودن حافظه میان‌چتی."""
    return strip_user_memory_from_prompt(text)


def _apply_regeneration_mode(
    messages: List[Dict[str, Any]],
    regen_mode: str = "normal"
) -> Tuple[List[Dict[str, Any]], Optional[float]]:
    """
    اعمال پویا و موقت (Ephemeral) حالت بازتولید پاسخ روی درخواست HTTP:
    - در حالت `creative`: دمای مدل به 0.95 افزایش می‌یابد.
    - در حالت `focused`: دمای مدل به 0.15 کاهش می‌یابد.
    - برای تمام حالت‌های غیر از `normal`، دستورالعمل متناظر از `REGENERATE_MODIFIERS`
      فقط به انتهای آرایه `messages` ارسالی اضافه می‌شود و در دیتابیس SQLite ذخیره نمی‌گردد.
    - نکته معماری: پارامتر `max_tokens` در حالت `shorter` محدود نمی‌شود تا JSONها دچار برش نشوند.
    """
    mode = str(regen_mode or "normal").strip().lower()
    if mode not in REGENERATE_MODIFIERS:
        mode = "normal"

    outgoing_messages = [dict(m) for m in (messages or [])]
    temperature: Optional[float] = None

    if mode == "creative":
        temperature = 0.95
    elif mode == "focused":
        temperature = 0.15

    modifier_text = str(REGENERATE_MODIFIERS.get(mode, "") or "").strip()
    if mode != "normal" and modifier_text:
        outgoing_messages.append({
            "role": "system",
            "content": modifier_text,
        })

    return outgoing_messages, temperature


def _inject_saved_skill_profile_into_messages(
    messages: List[Dict[str, Any]],
    include_skill_profile: bool = True
) -> List[Dict[str, Any]]:
    """
    اعمال شرط صریح تزریق یا پاکسازی پروفایل مهارتی ۵ سطحی کاربر در پرامپت سیستم چت‌های عادی:
    - اگر `include_skill_profile is True` باشد: پروفایل ۵ سطحی کاربر از `storage` خوانده شده و از طریق
      `format_skill_profile_block(skill_profile)` به انتهای اولین پیام سیستمی تزریق می‌شود.
    - اگر `include_skill_profile is False` باشد: هیچ داده‌ای از `storage` خوانده یا ارسال نمی‌شود،
      مقدار `skill_profile=None` به لایه پرامپت تحویل داده شده و هرگونه تگ `<user_skill_profile>`
      احتمالی از پیام‌های سیستمی پاکسازی می‌گردد.
    """
    if not messages:
        return []

    updated = [dict(m) for m in messages]

    if include_skill_profile is not True:
        # حالت خاموش: عدم خواندن پروفایل از دیتابیس و اطمینان از پاک بودن کامل System Prompt
        _ = format_skill_profile_block(None)
        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                msg["content"] = _strip_skill_profile_block(curr_content)
        return updated

    try:
        skill_profile = storage.get_skill_profile() if hasattr(storage, "get_skill_profile") else None
        profile_block = format_skill_profile_block(skill_profile)
        if not profile_block:
            return updated

        # تزریق به اولین پیام سیستمی (در صورت عدم وجود قبلی بلوک در متن)
        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                if "<user_skill_profile>" not in curr_content:
                    msg["content"] = curr_content + profile_block
                break
    except Exception:
        pass

    return updated


def _inject_saved_memory_into_messages(
    messages: List[Dict[str, Any]],
    include_memory: bool = True
) -> List[Dict[str, Any]]:
    """
    اعمال شرط صریح تزریق یا پاکسازی حافظه بلندمدت میان‌چتی (`<user_memory>`) در پرامپت سیستم چت‌های عادی،
    کاملاً مستقل از `<user_skill_profile>` و با اولویت قطعی پارامتر `include_memory`:
    - اگر `include_memory` برابر `False` باشد: هیچ داده‌ای از حافظه خوانده/ارسال نمی‌شود،
      مقدار `user_memory=None` به لایه `core/prompts.py` تحویل داده شده و هرگونه تگ `<user_memory>`
      و دستورالعمل‌های وابسته به‌طور کامل از پیام‌های سیستمی حذف می‌گردند (بدون تاثیر بر `<user_skill_profile>`).
    - اگر `include_memory` برابر `True` باشد و متن حافظه در دیتابیس غیرخالی باشد:
      بلوک تمیز و به‌روز `<user_memory>` به انتهای اولین پیام سیستمی تزریق می‌شود.
    """
    if not messages:
        return []

    updated = [dict(m) for m in messages]

    # اولویت قطعی با پارامتر include_memory (کنترل اختصاصی هر گفتگو؛ مستقل از خواندن صرف تنظیم سراسری)
    if include_memory is not True:
        user_memory = None
        _ = format_user_memory_block(user_memory)
        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                msg["content"] = _strip_user_memory_block(curr_content)
        return updated

    try:
        user_memory = storage.get_user_memory() if hasattr(storage, "get_user_memory") else None
        memory_block = format_user_memory_block(user_memory if user_memory else None)

        # پاکسازی هرگونه تگ خالی یا قدیمی <user_memory> پیش از تزریق نسخه به‌روز (بدون دست زدن به <user_skill_profile>)
        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                msg["content"] = _strip_user_memory_block(curr_content)

        if not memory_block:
            return updated

        for msg in updated:
            if msg.get("role") == "system":
                curr_content = str(msg.get("content", "") or "")
                msg["content"] = curr_content + memory_block
                break
    except Exception:
        pass

    return updated


def _prepare_messages_for_api(messages: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], bool]:
    """
    پاکسازی کلیدهای داخلی رابط کاربری (مثل attachments، docs، variants) پیش از ارسال به API
    و تشخیص وجود ورودی تصویر (Multimodal Vision Payload).
    """
    api_ready: List[Dict[str, Any]] = []
    has_images = False

    for msg in messages or []:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role", "user"))
        content = msg.get("content", "")

        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    has_images = True
            api_ready.append({"role": role, "content": content})
        else:
            api_ready.append({"role": role, "content": str(content or "")})

    return api_ready, has_images


def _resolve_plugin_manager(plugin_manager: Optional[Any]) -> Optional[Any]:
    """تعیین نمونه معتبر `PluginManager` (اولویت با آرگومان صریح؛ در صورت None استفاده از نمونه فعال ثبت‌شده)."""
    if plugin_manager is False:
        return None
    if plugin_manager is not None:
        return plugin_manager
    return _active_plugin_manager


def _apply_plugin_system_prompt_to_messages(
    messages: List[Dict[str, Any]],
    plugin_manager: Optional[Any]
) -> List[Dict[str, Any]]:
    """
    اعمال ایمن هوک‌های `modify_system_prompt` افزونه‌های فعال روی اولین پیام سیستمی گفتگو،
    پس از ترکیب دستورالعمل پایه، `<user_skill_profile>` و `<user_memory>`.
    """
    if not messages or plugin_manager is None:
        return messages

    updated = [dict(m) for m in messages]
    for msg in updated:
        if msg.get("role") == "system":
            curr_content = str(msg.get("content", "") or "")
            msg["content"] = apply_plugin_system_prompt_hooks(curr_content, plugin_manager)
            break
    return updated


def _apply_plugin_before_send_to_messages(
    messages: List[Dict[str, Any]],
    plugin_manager: Optional[Any]
) -> List[Dict[str, Any]]:
    """
    عبور آخرین پیام کاربر در آرایه درخواست (چه متنی و چه چندوجهی) از `plugin_manager.apply_before_send_hooks`
    پیش از ارسال نهایی به مدل هوش مصنوعی، با محافظت کامل در برابر خطا.
    """
    if not messages or plugin_manager is None or not hasattr(plugin_manager, "apply_before_send_hooks"):
        return messages

    updated = [dict(m) for m in messages]
    for idx in range(len(updated) - 1, -1, -1):
        msg = updated[idx]
        if msg.get("role") != "user":
            continue

        content = msg.get("content", "")
        try:
            if isinstance(content, list):
                new_parts = []
                hook_applied = False
                for part in content:
                    if (
                        not hook_applied
                        and isinstance(part, dict)
                        and part.get("type") == "text"
                    ):
                        part_copy = dict(part)
                        orig_text = str(part_copy.get("text", "") or "")
                        modified_text = plugin_manager.apply_before_send_hooks(orig_text)
                        part_copy["text"] = modified_text if isinstance(modified_text, str) else orig_text
                        new_parts.append(part_copy)
                        hook_applied = True
                    else:
                        new_parts.append(dict(part) if isinstance(part, dict) else part)
                msg["content"] = new_parts
            else:
                orig_text = str(content or "")
                modified_text = plugin_manager.apply_before_send_hooks(orig_text)
                msg["content"] = modified_text if isinstance(modified_text, str) else orig_text
        except Exception:
            traceback.print_exc()
        break

    return updated


def _apply_plugin_after_response(
    response_text: str,
    plugin_manager: Optional[Any]
) -> str:
    """عبور پاسخ نهایی مدل از `plugin_manager.apply_after_response_hooks` پیش از تحویل به رابط کاربری."""
    base_text = str(response_text or "")
    if plugin_manager is None or not hasattr(plugin_manager, "apply_after_response_hooks"):
        return base_text
    try:
        modified = plugin_manager.apply_after_response_hooks(base_text)
        if isinstance(modified, str):
            return modified
    except Exception:
        traceback.print_exc()
    return base_text


def _collect_plugin_ai_tools(plugin_manager: Optional[Any]) -> List[Dict[str, Any]]:
    """دریافت ایمن تعاریف ابزارهای `ai_tool` از افزونه‌های فعال برای الحاق به درخواست مدل."""
    if plugin_manager is None or not hasattr(plugin_manager, "collect_ai_tools"):
        return []
    try:
        tools = plugin_manager.collect_ai_tools()
        if isinstance(tools, list):
            return [t for t in tools if isinstance(t, dict)]
    except Exception:
        traceback.print_exc()
    return []


def _execute_plugin_ai_tool_safely(
    plugin_manager: Optional[Any],
    tool_name: str,
    raw_arguments: Any
) -> str:
    """
    پارس ایمن آرگومان‌های ابزار و مسیریابی اجرای آن به `plugin_manager.execute_ai_tool`.
    در صورت هرگونه خطا، به‌جای متوقف کردن گفتگو یک پیام خطای متنی ایمن برای بازگشت به مدل تولید می‌کند.
    """
    clean_name = str(tool_name or "").strip()
    if not clean_name:
        return "خطا: نام ابزار فراخوانی‌شده توسط مدل نامعتبر است."

    parsed_args: Dict[str, Any] = {}
    if isinstance(raw_arguments, dict):
        parsed_args = raw_arguments
    elif isinstance(raw_arguments, str) and raw_arguments.strip():
        try:
            loaded = json.loads(raw_arguments)
            parsed_args = loaded if isinstance(loaded, dict) else {"value": loaded}
        except Exception as parse_err:
            return f"خطا در تفسیر آرگومان‌های JSON ابزار '{clean_name}': {parse_err}"

    if plugin_manager is None or not hasattr(plugin_manager, "execute_ai_tool"):
        return f"خطا: ابزار '{clean_name}' در دسترس نیست."

    try:
        if hasattr(plugin_manager, "has_ai_tool") and not plugin_manager.has_ai_tool(clean_name):
            return f"خطا: ابزار '{clean_name}' در میان افزونه‌های فعال ثبت نشده است."
        result = plugin_manager.execute_ai_tool(clean_name, parsed_args)
        return str(result if result is not None else "")
    except Exception as exc:
        traceback.print_exc()
        return f"خطای کنترل‌شده هنگام اجرای ابزار '{clean_name}': {exc}"


def _serialize_tool_calls_for_message(tool_calls: Any) -> List[Dict[str, Any]]:
    """تبدیل اشیای `tool_calls` پاسخ OpenAI/Groq به دیکشنری‌های استاندارد قابل ارسال در دور بعدی مکالمه."""
    serialized: List[Dict[str, Any]] = []
    for idx, tc in enumerate(tool_calls or []):
        tc_id = str(getattr(tc, "id", "") or f"plugin_call_{idx}")
        tc_type = str(getattr(tc, "type", "function") or "function")
        func_obj = getattr(tc, "function", None)
        func_name = str(getattr(func_obj, "name", "") or "")
        func_args = getattr(func_obj, "arguments", "{}")
        if not isinstance(func_args, str):
            try:
                func_args = json.dumps(func_args, ensure_ascii=False)
            except Exception:
                func_args = "{}"
        serialized.append({
            "id": tc_id,
            "type": tc_type,
            "function": {
                "name": func_name,
                "arguments": func_args,
            },
        })
    return serialized


def _execute_completion_with_plugin_tools(
    client: Any,
    request_kwargs: Dict[str, Any],
    plugin_manager: Optional[Any],
    plugin_tools: List[Dict[str, Any]],
) -> str:
    """
    ارسال درخواست تکمیل گفتگو با پشتیبانی کامل و تاب‌آور از فراخوانی ابزارهای `ai_tool` افزونه‌ها:
    - در صورت نبود ابزار افزونه، درخواست استاندارد بدون پارامتر `tools` ارسال می‌شود.
    - در صورت عدم پشتیبانی مدل انتخاب‌شده از Function Calling، به‌صورت خودکار بدون ابزار تکرار می‌گردد.
    - هنگام دریافت `tool_calls` از مدل، ابزارهای افزونه تا سقف `_MAX_PLUGIN_TOOL_ROUNDS` دور
      به‌صورت ایزوله اجرا شده و خروجی (یا پیام خطای متنی ایمن) برای تکمیل پاسخ به مدل برگردانده می‌شود.
    """
    if not plugin_tools:
        response = client.chat.completions.create(**request_kwargs)
        return response.choices[0].message.content or ""

    conversation_msgs: List[Dict[str, Any]] = list(request_kwargs.get("messages", []))
    tool_kwargs = dict(request_kwargs)
    tool_kwargs["messages"] = conversation_msgs
    tool_kwargs["tools"] = plugin_tools
    tool_kwargs["tool_choice"] = "auto"

    try:
        response = client.chat.completions.create(**tool_kwargs)
    except Exception as first_err:
        err_lower = str(first_err).lower()
        # پشتیبان ایمن: اگر مدل فعلی از Function Calling / tools پشتیبانی نمی‌کند، چت بدون ابزار ادامه یابد
        if any(tok in err_lower for tok in ("tool", "function", "tool_choice", "not supported", "unsupported")):
            fallback_kwargs = dict(request_kwargs)
            fallback_kwargs["messages"] = conversation_msgs
            response = client.chat.completions.create(**fallback_kwargs)
            return response.choices[0].message.content or ""
        raise

    assistant_msg = response.choices[0].message
    rounds = 0

    while getattr(assistant_msg, "tool_calls", None) and rounds < _MAX_PLUGIN_TOOL_ROUNDS:
        tool_calls = assistant_msg.tool_calls
        serialized_calls = _serialize_tool_calls_for_message(tool_calls)

        conversation_msgs.append({
            "role": "assistant",
            "content": assistant_msg.content or "",
            "tool_calls": serialized_calls,
        })

        for call_dict in serialized_calls:
            call_id = call_dict["id"]
            tool_name = call_dict["function"]["name"]
            raw_args = call_dict["function"]["arguments"]

            tool_output = _execute_plugin_ai_tool_safely(plugin_manager, tool_name, raw_args)
            conversation_msgs.append({
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": tool_output,
            })

        rounds += 1
        next_kwargs = dict(request_kwargs)
        next_kwargs["messages"] = conversation_msgs
        if rounds < _MAX_PLUGIN_TOOL_ROUNDS:
            next_kwargs["tools"] = plugin_tools
            next_kwargs["tool_choice"] = "auto"

        response = client.chat.completions.create(**next_kwargs)
        assistant_msg = response.choices[0].message

    return assistant_msg.content or ""


def get_chat_response(
    messages: list,
    model_id: str,
    regen_mode: str = "normal",
    include_skill_profile: bool = True,
    include_memory: bool = True,
    plugin_manager: Optional[Any] = None,
) -> Tuple[bool, str]:
    """
    ارسال مکالمه به مدل انتخاب‌شده با مسیریابی هوشمند (سرور اصلی vs Groq)،
    تزریق شرطی و مستقل `<user_skill_profile>` (`include_skill_profile`) و
    حافظه بلندمدت میان‌چتی `<user_memory>` با اولویت قطعی پارامتر `include_memory`
    برای هر دو جریان پیام جدید و بازتولید پاسخ (Regenerate)،
    اعمال ایمن هوک‌های گفتگو (`modify_system_prompt`، `on_before_send`، `on_after_response`)
    و تجمیع/اجرای ابزارهای `ai_tool` افزونه‌های فعال از طریق `plugin_manager`،
    پشتیبانی از پیام‌های چندوجهی (تصویر و فایل)
    و اعمال پویای حالت پردازش مجدد ۵ حالته (`regen_mode`).
    """
    try:
        active_pm = _resolve_plugin_manager(plugin_manager)

        # ۱. اعمال شرط صریح تزریق یا پاکسازی پروفایل آزمون تعیین سطح (<user_skill_profile>)
        enriched_msgs = _inject_saved_skill_profile_into_messages(
            messages,
            include_skill_profile=(include_skill_profile is True)
        )

        # ۲. اعمال شرط صریح تزریق یا پاکسازی حافظه بلندمدت میان‌چتی (<user_memory>) با اولویت قطعی include_memory
        enriched_msgs = _inject_saved_memory_into_messages(
            enriched_msgs,
            include_memory=(include_memory is True)
        )

        # ۳. اعمال ایمن هوک‌های modify_system_prompt و on_before_send افزونه‌های فعال (chat_hook)
        if active_pm is not None:
            enriched_msgs = _apply_plugin_system_prompt_to_messages(enriched_msgs, active_pm)
            enriched_msgs = _apply_plugin_before_send_to_messages(enriched_msgs, active_pm)

        # ۴. اعمال حالت پردازش مجدد ۵ حالته و پاکسازی نهایی Payload
        final_msgs, dynamic_temp = _apply_regeneration_mode(enriched_msgs, regen_mode=regen_mode)
        clean_msgs, has_images = _prepare_messages_for_api(final_msgs)

        # ۵. تجمیع ابزارهای ai_tool افزونه‌های فعال (در صورت وجود)
        plugin_tools = _collect_plugin_ai_tools(active_pm)

        # حفظ سقف کامل 4096 توکن در تمامی حالت‌ها (از جمله shorter) برای حفظ سلامت JSONهای Generative UI
        request_kwargs: Dict[str, Any] = {
            "model": model_id,
            "messages": clean_msgs,
            "max_tokens": 4096,
        }
        if dynamic_temp is not None:
            request_kwargs["temperature"] = dynamic_temp

        groq_target_model = getattr(config, "GROQ_MODEL_NAME", "openai/gpt-oss-120b")

        # مسیریابی به کلاینت Groq برای مدل GPT OSS 120
        if model_id == groq_target_model:
            if not _groq_client:
                return False, "کلاینت Groq فعال نیست. لطفاً کلید API مربوط به Groq را در تنظیمات وارد کنید."
            if has_images:
                return False, (
                    "مدل انتخاب‌شده (GPT OSS 120 روی Groq) از تحلیل مستقیم تصویر پشتیبانی نمی‌کند.\n"
                    "لطفاً برای ارسال تصویر یا اسکرین‌شات، یکی از مدل‌های چندوجهی مانند GPT، Gemini یا Claude را انتخاب کنید."
                )
            content = _execute_completion_with_plugin_tools(
                _groq_client, request_kwargs, active_pm, plugin_tools
            )
            content = _apply_plugin_after_response(content, active_pm)
            return True, content

        # مسیریابی به سرور اصلی (GapGPT / OpenAI-Compatible)
        if not _main_client:
            return False, "کلید API سرور اصلی تنظیم نشده است. لطفاً از بخش تنظیمات کلید دسترسی خود را وارد کنید."

        content = _execute_completion_with_plugin_tools(
            _main_client, request_kwargs, active_pm, plugin_tools
        )
        content = _apply_plugin_after_response(content, active_pm)
        return True, content

    except Exception as e:
        err_str = str(e)
        lower_err = err_str.lower()
        if any(tok in lower_err for tok in ("image_url", "vision", "multimodal", "does not support image")):
            return False, (
                "مدل هوش مصنوعی انتخاب‌شده از ورودی تصویر پشتیبانی نمی‌کند.\n"
                "لطفاً مدل را به یکی از گزینه‌های پشتیبان تصویر (مانند GPT، Gemini یا Claude) تغییر دهید و دوباره تلاش کنید."
            )
        return False, f"خطا در دریافت پاسخ از سرویس هوش مصنوعی:\n{err_str}"


class ChatWorker(QThread):
    """
    ورکر استاندارد پردازش گفتگوی عادی در پس‌زمینه با پشتیبانی از پارامترهای
    `regen_mode`، `include_skill_profile: bool = True`، `include_memory: bool = True`
    و `plugin_manager=None` (با اولویت قطعی کنترل اختصاصی حافظه هر گفتگو و حفظ کامل سازگاری معکوس).
    """
    result_ready = Signal(bool, str)  # (success, content_or_error)

    def __init__(
        self,
        messages: list,
        model_id: str,
        parent=None,
        regen_mode: str = "normal",
        include_skill_profile: bool = True,
        include_memory: bool = True,
        plugin_manager: Optional[Any] = None,
    ):
        super().__init__(parent)
        self.messages = [dict(m) for m in messages] if messages else []
        self.model_id = str(model_id or "")
        self.regen_mode = str(regen_mode or "normal").strip().lower()
        self.include_skill_profile = bool(include_skill_profile)
        self.include_memory = bool(include_memory)
        self.plugin_manager = plugin_manager
        self._is_cancelled = False

    def cancel(self):
        """علامت‌گذاری ورکر به عنوان لغوشده تا نتیجه آن پس از بازگشت از شبکه نادیده گرفته شود."""
        self._is_cancelled = True

    def run(self):
        if self._is_cancelled:
            return
        try:
            success, content = get_chat_response(
                self.messages,
                self.model_id,
                regen_mode=self.regen_mode,
                include_skill_profile=self.include_skill_profile,
                include_memory=self.include_memory,
                plugin_manager=self.plugin_manager,
            )
        except Exception as e:
            traceback.print_exc()
            success, content = False, f"خطا در دریافت پاسخ از سرویس:\nخطای داخلی برنامه: {str(e)}"

        if not self._is_cancelled:
            self.result_ready.emit(bool(success), str(content or ""))


# ===================================================================
# ۵. موتور حافظه بلندمدت میان‌چتی مبتنی بر ساب‌ایجنت (Cross-Chat Memory Engine)
#    - پاک‌سازی قطعی پیام‌ها از کدها و اجزای Generative UI (_sanitize_messages_for_memory)
#    - تجمیع تدریجی روی مدل اقتصادی با دمای پایین (update_user_memory)
#    - ورکر صف‌بندی‌شده ایمن با قفل Mutex برای جلوگیری از تداخل هم‌زمان (MemorySyncWorker)
# ===================================================================

# الگوهای پاک‌سازی قطعی کدهای فنس‌شده و تگ‌های غیرمتنی پیش از ارسال به ساب‌ایجنت حافظه
_FENCED_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~", re.MULTILINE)
_UNCLOSED_FENCED_CODE_RE = re.compile(r"(?:```|~~~)[\s\S]*$", re.MULTILINE)
_ATTACHED_FILE_TAG_RE = re.compile(r"<attached_file\b[^>]*>.*?</attached_file>", re.DOTALL | re.IGNORECASE)
_THINK_TAG_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_EXTRA_GEN_UI_XML_RE = re.compile(
    r"<(?:gen-ui|gen_ui|interactive-form|checklist|cards|quiz|chart)\b[^>]*>.*?</(?:gen-ui|gen_ui|interactive-form|checklist|cards|quiz|chart)>",
    re.DOTALL | re.IGNORECASE
)

# قفل سراسری جهت تضمین عدم تداخل هم‌زمان دو عملیات به‌روزرسانی حافظه در کل فرآیند
_MEMORY_SYNC_MUTEX = threading.Lock()
_MEMORY_BATCH_MAX_CHARS = 18000


def _sanitize_messages_for_memory(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    لایه پاک‌سازی قطعی (Sanitizer) روی پیام‌های همگام‌نشده پیش از ارسال به ساب‌ایجنت حافظه:
    ۱. استخراج صرفاً متن در پیام‌های چندوجهی (حذف کامل تصاویر Base64 و پیوست‌های کد `<attached_file>`).
    ۲. استفاده از منطق پارسر `parse_generative_ui` جهت جداسازی متن مکالمه از تمام ساختارهای
       رابط کاربری پویا (کارت‌ها، چک‌لیست پیشرفت، فرم‌ها/سوالات تعاملی، Action Chips و ۵ تگ نموداری/تحلیلی).
    ۳. حذف کامل تمام بلوک‌های کد فنس‌شده (```...``` و ~~~...~~~) هم در پیام کاربر و هم در پاسخ مدل.
    ۴. حفظ صرفاً متن خالص گفتگو به ترتیب زمانی همراه با عنوان و زبان چت (بدون خلاصه‌سازی پیشینی).
    ۵. نادیده گرفتن پیام‌هایی که پس از حذف کد و اجزای UI فاقد متن معنادار باشند.
    """
    if not isinstance(messages, list) or not messages:
        return []

    sanitized: List[Dict[str, Any]] = []

    for msg in messages:
        if not isinstance(msg, dict):
            continue

        role = str(msg.get("role", "")).strip().lower()
        if role not in ("user", "assistant"):
            continue

        raw_content = msg.get("content", "")
        if isinstance(raw_content, list):
            text_parts = [
                str(part.get("text", ""))
                for part in raw_content
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            text = "\n".join(t for t in text_parts if t)
        else:
            text = str(raw_content or "")

        if not text.strip():
            continue

        # ۱. حذف بلوک‌های تفکر احتمالی و محتوای فایل‌های کد پیوست‌شده (<attached_file>)
        text = _THINK_TAG_RE.sub("", text)
        if "<attached_file" in text:
            if strip_attached_file_tags_for_display is not None:
                text = strip_attached_file_tags_for_display(text)
            else:
                text = _ATTACHED_FILE_TAG_RE.sub("", text)

        # ۲. حذف تمامی اجزای Generative UI (کارت‌ها، چک‌لیست، فرم/سوالات تعاملی، چیپ‌ها و ۵ تگ نموداری/تحلیلی)
        text, _ = parse_generative_ui(text)
        text = _EXTRA_GEN_UI_XML_RE.sub("", text)

        # ۳. حذف کامل تمامی بلوک‌های کد فنس‌شده (```...``` در پیام کاربر یا پاسخ مدل)
        text = _FENCED_CODE_BLOCK_RE.sub("", text)
        text = _UNCLOSED_FENCED_CODE_RE.sub("", text)

        # ۴. پاک‌سازی خطوط خالی اضافی بدون تغییر دادن محتوای متنی مکالمه
        cleaned_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        clean_text = "\n".join(cleaned_lines).strip()

        # ۵. نادیده گرفتن پیام‌هایی که پس از حذف کد و UI فاقد متن معنادار هستند
        meaningful_chars = re.sub(r"[\s\W_]+", "", clean_text, flags=re.UNICODE)
        if len(meaningful_chars) < 2:
            continue

        entry: Dict[str, Any] = {
            "role": role,
            "content": clean_text,
            "chat_title": str(msg.get("chat_title", "بدون عنوان") or "بدون عنوان"),
            "language": str(msg.get("language", "Python") or "Python"),
        }
        if "msg_id" in msg:
            entry["msg_id"] = msg["msg_id"]
        if "chat_id" in msg:
            entry["chat_id"] = msg["chat_id"]

        sanitized.append(entry)

    return sanitized


def _format_sanitized_messages_transcript(sanitized_messages: List[Dict[str, Any]]) -> str:
    """قالب‌بندی پیام‌های پاک‌سازی‌شده به ترتیب زمانی همراه با عنوان و زبان هر چت."""
    blocks: List[str] = []
    current_chat_header: Optional[Tuple[str, str]] = None

    for item in sanitized_messages:
        title = str(item.get("chat_title", "بدون عنوان"))
        lang = str(item.get("language", "Python"))
        header_key = (title, lang)
        if header_key != current_chat_header:
            blocks.append(f"\n--- [گفتگو: «{title}» | زبان: {lang}] ---")
            current_chat_header = header_key

        role_fa = "کاربر" if item.get("role") == "user" else "مربی هوش مصنوعی"
        blocks.append(f"{role_fa}: {item.get('content', '')}")

    return "\n".join(blocks).strip()


def _chunk_sanitized_messages(
    sanitized_messages: List[Dict[str, Any]],
    max_chars: int = _MEMORY_BATCH_MAX_CHARS
) -> List[List[Dict[str, Any]]]:
    """
    تقسیم ایمن پیام‌های پاک‌سازی‌شده به دسته‌های متناسب با پنجره متنی مدل
    (به‌ویژه برای مرحله ساخت اولیه تاریخچه / Bootstrapping روی گفتگوهای قدیمی).
    """
    if not sanitized_messages:
        return []

    batches: List[List[Dict[str, Any]]] = []
    current_batch: List[Dict[str, Any]] = []
    current_len = 0

    for msg in sanitized_messages:
        msg_len = len(str(msg.get("content", ""))) + 64
        if current_batch and (current_len + msg_len > max_chars):
            batches.append(current_batch)
            current_batch = []
            current_len = 0
        current_batch.append(msg)
        current_len += msg_len

    if current_batch:
        batches.append(current_batch)

    return batches


def _clean_memory_subagent_output(raw_output: str) -> str:
    """پاک‌سازی خروجی متنی ساب‌ایجنت حافظه از تگ‌های تفکر یا فنس‌های مارک‌داون اضافی."""
    if not raw_output:
        return ""
    cleaned = _THINK_TAG_RE.sub("", str(raw_output)).strip()
    cleaned = strip_user_memory_from_prompt(cleaned)
    cleaned = strip_skill_profile_from_prompt(cleaned)
    cleaned = re.sub(r"^```(?:markdown|md|text)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"```\s*$", "", cleaned).strip()
    return cleaned


def _call_memory_consolidator_llm(current_summary: str, transcript_text: str) -> Tuple[bool, str]:
    """
    فراخوانی مدل سریع و اقتصادی با دمای پایین (temperature=0.2) برای تجمیع تدریجی حافظه
    همراه با زنجیره Fallback ایمن بین کلاینت سبک/اقتصادی، سرور اصلی و Groq.
    """
    summary_section = (
        current_summary.strip()
        if current_summary and current_summary.strip()
        else "(هنوز هیچ حافظه‌ای برای کاربر ثبت نشده است — این اولین تجمیع است.)"
    )

    user_prompt = (
        "### پروفایل حافظه فعلی کاربر (current_memory_summary):\n"
        f"{summary_section}\n\n"
        "### متن پاک‌سازی‌شده مکالمات جدید (به ترتیب زمانی؛ کدها و اجزای UI حذف شده‌اند):\n"
        f"{transcript_text}\n\n"
        "بر اساس دستورالعمل‌های سیستمی، پروفایل حافظه جدید و یکپارچه کاربر را دقیقاً در قالب ۴ بخشی استاندارد "
        "(حداکثر ۴۰۰ تا ۵۰۰ کلمه و بدون اشاره به سطح/نمره آزمون) تولید کن."
    )

    messages = [
        {"role": "system", "content": MEMORY_CONSOLIDATOR_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    cheap_model = getattr(config, "MEMORY_MODEL_NAME", "") or getattr(config, "CHEAP_MODEL_NAME", "gemma-3-27b-it")
    fast_fallback_model = (
        config.AVAILABLE_MODELS.get("Gemini")
        or config.AVAILABLE_MODELS.get("Deepseek")
        or "gemini-3.1-flash-lite"
    )
    groq_model = getattr(config, "GROQ_MODEL_NAME", "openai/gpt-oss-120b")

    attempts: List[Tuple[str, Any, str, int]] = []
    if _cheap_client:
        attempts.append(("cheap", _cheap_client, cheap_model, 1400))
    if _main_client:
        if cheap_model != fast_fallback_model or not _cheap_client:
            attempts.append(("main_fast", _main_client, fast_fallback_model, 1400))
    if _groq_client:
        attempts.append(("groq", _groq_client, groq_model, 2048))

    if not attempts:
        return False, "هیچ کلید API فعالی برای به‌روزرسانی حافظه میان‌چتی تنظیم نشده است."

    last_error = "خطای نامشخص در ارتباط با ساب‌ایجنت حافظه"

    for label, client, model_name, max_toks in attempts:
        try:
            active_client = client
            if label == "cheap" and hasattr(client, "with_options"):
                # افزایش تایم‌اوت صرفاً برای این درخواست جهت جلوگیری از قطع شدن پاسخ ۴۰۰-۵۰۰ کلمه‌ای
                active_client = client.with_options(timeout=22.0)

            response = active_client.chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=0.2,
                max_tokens=max_toks,
            )
            raw_reply = response.choices[0].message.content or ""
            cleaned_reply = _clean_memory_subagent_output(raw_reply)
            if cleaned_reply and len(cleaned_reply) >= 20:
                return True, cleaned_reply
            last_error = f"پاسخ خالی یا نامعتبر از مدل ({model_name})"
        except Exception as e:
            last_error = str(e)
            print(f"[Memory Sub-Agent] Attempt '{label}' ({model_name}) failed: {e}")

    return False, f"خطا در به‌روزرسانی حافظه میان‌چتی:\n{last_error}"


def update_user_memory(
    current_summary: str,
    unsynced_messages: List[Dict[str, Any]]
) -> Tuple[bool, str]:
    """
    ساب‌ایجنت تجمیع تدریجی حافظه بلندمدت میان‌چتی:
    ۱. پیام‌های ورودی را از طریق `_sanitize_messages_for_memory` از تمام بلوک‌های کد و اجزای Generative UI پاک‌سازی می‌کند.
    ۲. در صورت نبود هیچ متن معنادار پس از پاک‌سازی، بدون هدر دادن توکن `(True, current_summary)` برمی‌گرداند.
    ۳. پیام‌های پاک‌سازی‌شده را (در صورت حجم بالا در دسته‌های متناسب با پنجره متنی) با دمای 0.2
       در کنار `current_summary` به مدل ارسال کرده و پروفایل به‌روزشده را برمی‌گرداند.
    ۴. در صورت بروز خطای شبکه، `(False, error_msg)` برگردانده می‌شود تا نشانگر `last_memory_msg_id`
       تغییر نکند و پیام‌ها در نوبت بعد مجدداً پردازش شوند.
    """
    sanitized_messages = _sanitize_messages_for_memory(unsynced_messages)
    if not sanitized_messages:
        return True, str(current_summary or "").strip()

    batches = _chunk_sanitized_messages(sanitized_messages, max_chars=_MEMORY_BATCH_MAX_CHARS)
    running_summary = str(current_summary or "").strip()

    for batch in batches:
        transcript = _format_sanitized_messages_transcript(batch)
        if not transcript:
            continue
        ok, result_or_err = _call_memory_consolidator_llm(running_summary, transcript)
        if not ok:
            return False, result_or_err
        running_summary = result_or_err

    return True, running_summary


class MemorySyncWorker(QThread):
    """
    ورکر پس‌زمینه ناهمگام (Non-Blocking) جهت همگام‌سازی حافظه بلندمدت میان‌چتی با صف‌بندی ایمن (Queue + Mutex):
    - از تداخل هم‌زمان دو عملیات به‌روزرسانی حافظه در دیتابیس SQLite جلوگیری می‌کند.
    - از همگام‌سازی تک‌چت (هنگام تعویض چت، ایجاد گفتگوی جدید یا رسیدن به آستانه ۶ پیام)
      و همگام‌سازی کامل تمام تاریخچه (Bootstrapping از قدیمی‌ترین به جدیدترین / دکمه دستی) پشتیبانی می‌کند.
    - در صورت خطای شبکه، `last_memory_msg_id` را تغییر نمی‌دهد تا هیچ پیامی از دست نرود.
    """
    sync_started = Signal()
    memory_updated = Signal(str)             # (updated_memory_summary)
    sync_finished = Signal(bool, str, str)   # (success, summary_or_error, status_message)

    def __init__(
        self,
        chat_id: Optional[str] = None,
        sync_all: bool = False,
        force: bool = False,
        parent=None
    ):
        super().__init__(parent)
        self._queue_lock = threading.Lock()
        self._task_queue: deque = deque()
        self._is_cancelled = False

        if chat_id or sync_all:
            self._task_queue.append({
                "chat_id": str(chat_id) if chat_id else None,
                "sync_all": bool(sync_all),
                "force": bool(force),
            })

    def enqueue_task(
        self,
        chat_id: Optional[str] = None,
        sync_all: bool = False,
        force: bool = False
    ) -> None:
        """افزودن ایمن یک درخواست همگام‌سازی جدید به صف داخلی ورکر (با حذف درخواست‌های تکراری متوالی)."""
        task = {
            "chat_id": str(chat_id) if chat_id else None,
            "sync_all": bool(sync_all),
            "force": bool(force),
        }
        with self._queue_lock:
            # جلوگیری از انباشت درخواست‌های تکراری دقیقاً یکسان در صف
            if not any(
                t["chat_id"] == task["chat_id"] and t["sync_all"] == task["sync_all"]
                for t in self._task_queue
            ):
                self._task_queue.append(task)

        if not self.isRunning() and not self._is_cancelled:
            self.start()

    def cancel(self) -> None:
        """علامت‌گذاری ورکر به عنوان لغوشده هنگام خروج از برنامه."""
        self._is_cancelled = True
        with self._queue_lock:
            self._task_queue.clear()

    def _pop_next_task(self) -> Optional[Dict[str, Any]]:
        with self._queue_lock:
            if self._task_queue:
                return self._task_queue.popleft()
            return None

    def _process_single_chat_sync(self, chat_id: str) -> Tuple[bool, str, str, bool]:
        """همگام‌سازی افزایشی یک گفتگو؛ خروجی: (success, summary_or_err, status_msg, did_change)."""
        unsynced = storage.get_unsynced_messages(chat_id)
        if not unsynced:
            return True, storage.get_user_memory(), "پیام جدیدی برای همگام‌سازی در این گفتگو وجود ندارد.", False

        last_msg_id = max(int(m.get("msg_id", 0) or 0) for m in unsynced)
        current_summary = storage.get_user_memory()

        sanitized = _sanitize_messages_for_memory(unsynced)
        if not sanitized:
            # پیام‌های جدید صرفاً شامل کد یا اجزای UI بدون متن معنادار بودند؛ نشانگر جلو برده می‌شود
            storage.mark_chat_memory_synced(chat_id, last_msg_id)
            return True, current_summary, "پیام‌های اخیر فاقد متن جدید برای ثبت در حافظه بودند.", False

        ok, new_summary_or_err = update_user_memory(current_summary, unsynced)
        if not ok:
            # نکته کلیدی معماری: در صورت خطای شبکه، last_memory_msg_id تغییر نمی‌کند
            return False, new_summary_or_err, "خطا در ارتباط با ساب‌ایجنت حافظه؛ پیام‌ها برای تلاش بعدی حفظ شدند.", False

        if self._is_cancelled:
            return False, "عملیات همگام‌سازی لغو شد.", "لغو شد.", False

        storage.save_user_memory(new_summary_or_err)
        storage.mark_chat_memory_synced(chat_id, last_msg_id)
        return True, new_summary_or_err, "حافظه میان‌چتی با موفقیت به‌روزرسانی شد.", True

    def _process_all_unsynced_chats_sync(self) -> Tuple[bool, str, str, bool]:
        """
        ساخت اولیه تاریخچه (Bootstrapping) یا همگام‌سازی دستی کامل:
        پردازش چت‌های همگام‌نشده از قدیمی‌ترین به جدیدترین در دسته‌های متناسب با پنجره متنی مدل.
        پس از موفقیت هر دسته، حافظه و نشانگر `last_memory_msg_id` همان چت‌ها ثبت می‌شود.
        """
        pending_chats = storage.get_all_unsynced_chats()
        current_summary = storage.get_user_memory()

        if not pending_chats:
            return True, current_summary, "تمام گفتگوها پیش‌تر با حافظه میان‌چتی همگام‌سازی شده‌اند.", False

        running_summary = current_summary
        synced_chats_count = 0
        any_changed = False

        # تجمیع چت‌ها در دسته‌های متناسب با پنجره متنی مدل (به ترتیب قدیمی‌ترین به جدیدترین)
        chat_batches: List[List[Tuple[str, int, List[Dict[str, Any]]]]] = []
        curr_batch: List[Tuple[str, int, List[Dict[str, Any]]]] = []
        curr_chars = 0

        for chat_entry in pending_chats:
            if self._is_cancelled:
                return False, "عملیات همگام‌سازی لغو شد.", "لغو شد.", any_changed

            cid = chat_entry["chat_id"]
            latest_id = int(chat_entry["latest_msg_id"])
            sanitized_msgs = _sanitize_messages_for_memory(chat_entry.get("messages", []))

            if not sanitized_msgs:
                # این چت پس از حذف کد و اجزای UI متن معناداری ندارد؛ بلافاصله همگام‌نشده‌اش را ببند
                storage.mark_chat_memory_synced(cid, latest_id)
                continue

            entry_chars = sum(len(str(m.get("content", ""))) + 64 for m in sanitized_msgs)
            if curr_batch and (curr_chars + entry_chars > _MEMORY_BATCH_MAX_CHARS):
                chat_batches.append(curr_batch)
                curr_batch = []
                curr_chars = 0

            curr_batch.append((cid, latest_id, sanitized_msgs))
            curr_chars += entry_chars

        if curr_batch:
            chat_batches.append(curr_batch)

        if not chat_batches:
            return True, running_summary, "پیام متنی جدیدی برای افزودن به حافظه یافت نشد.", False

        for batch in chat_batches:
            if self._is_cancelled:
                return False, "عملیات همگام‌سازی لغو شد.", "لغو شد.", any_changed

            combined_msgs: List[Dict[str, Any]] = []
            for _, _, s_msgs in batch:
                combined_msgs.extend(s_msgs)

            # ارسال دسته به ساب‌ایجنت (با حفظ ایمنی در برابر خطا)
            ok, result_or_err = update_user_memory(running_summary, combined_msgs)
            if not ok:
                # در صورت خطا، چت‌های این دسته و دسته‌های بعدی بدون تغییر last_memory_msg_id باقی می‌مانند
                return False, result_or_err, "خطای شبکه هنگام به‌روزرسانی حافظه؛ داده‌های همگام‌نشده حفظ شدند.", any_changed

            running_summary = result_or_err
            storage.save_user_memory(running_summary)
            for cid, latest_id, _ in batch:
                storage.mark_chat_memory_synced(cid, latest_id)
                synced_chats_count += 1
            any_changed = True

        return (
            True,
            running_summary,
            f"حافظه میان‌چتی با تحلیل {synced_chats_count} گفتگو با موفقیت به‌روزرسانی شد.",
            any_changed,
        )

    def run(self) -> None:
        if self._is_cancelled:
            return

        # قفل سراسری Mutex برای جلوگیری از تداخل هم‌زمان حتی بین چندین نمونه ورکر
        with _MEMORY_SYNC_MUTEX:
            while not self._is_cancelled:
                task = self._pop_next_task()
                if task is None:
                    break

                is_force = bool(task.get("force", False))
                if not is_force and not storage.get_memory_enabled():
                    continue

                self.sync_started.emit()

                try:
                    if task.get("sync_all"):
                        ok, summary_or_err, status_msg, did_change = self._process_all_unsynced_chats_sync()
                    elif task.get("chat_id"):
                        ok, summary_or_err, status_msg, did_change = self._process_single_chat_sync(task["chat_id"])
                    else:
                        ok, summary_or_err, status_msg, did_change = self._process_all_unsynced_chats_sync()

                    if self._is_cancelled:
                        break

                    if ok and did_change:
                        self.memory_updated.emit(summary_or_err)
                    self.sync_finished.emit(bool(ok), str(summary_or_err or ""), str(status_msg or ""))

                except Exception as e:
                    traceback.print_exc()
                    if not self._is_cancelled:
                        err_text = f"خطای داخلی در همگام‌سازی حافظه میان‌چتی:\n{str(e)}"
                        self.sync_finished.emit(False, err_text, "خطا در به‌روزرسانی حافظه")


# ===================================================================
# ۶. موتور ارزیاب آزمون تعیین سطح ۵ سطحی با اعتبارسنجی ظرفیت و فشرده‌سازی Payload
# ===================================================================

MAX_LANGUAGES_PER_EXAM: int = getattr(question_bank, "MAX_LANGUAGES_PER_EXAM", 1)
MAX_SKILLS_PER_EXAM: int = getattr(question_bank, "MAX_SKILLS_PER_EXAM", 3)
QUESTIONS_PER_LANGUAGE: int = getattr(question_bank, "QUESTIONS_PER_LANGUAGE", 10)
QUESTIONS_PER_SKILL: int = getattr(question_bank, "QUESTIONS_PER_SKILL", 5)
MAX_TOTAL_QUESTIONS_PER_EXAM: int = getattr(question_bank, "MAX_TOTAL_QUESTIONS_PER_EXAM", 25)

VALID_ASSESSMENT_TIERS: Tuple[str, ...] = getattr(
    question_bank,
    "VALID_LEVELS",
    ("novice", "beginner", "intermediate", "advanced", "expert"),
)

_LANGUAGE_CATEGORY_KEYS: Tuple[str, ...] = getattr(
    question_bank,
    "LANGUAGE_CATEGORIES",
    ("python", "c", "cpp", "javascript", "java", "html_css", "rust"),
)

_SKILL_CATEGORY_KEYS: Tuple[str, ...] = getattr(
    question_bank,
    "SKILL_CATEGORIES",
    ("git", "github", "docker"),
)

_CATEGORY_TO_DISPLAY_NAME: Dict[str, str] = {
    "python": "Python",
    "c": "C",
    "cpp": "C++",
    "javascript": "JavaScript",
    "java": "Java",
    "html_css": "HTML",
    "rust": "Rust",
    "git": "Git",
    "github": "GitHub",
    "docker": "Docker",
}

_CLAIM_FA_MAP: Dict[str, str] = {
    "novice": "تازه‌کار",
    "beginner": "مبتدی",
    "intermediate": "متوسط",
    "advanced": "پیشرفته",
    "expert": "متخصص",
}

_SUB_DIFF_WEIGHT_FALLBACK: Dict[str, float] = {
    "easy": 1.0,
    "medium": 1.5,
    "hard": 2.0,
}


def _normalize_category_key(raw_name: Any) -> str:
    """تبدیل نام نمایشی یا نام مستعار زبان/مهارت به کلید استاندارد ۱۰ گانه."""
    if question_bank is not None and hasattr(question_bank, "normalize_category"):
        return question_bank.normalize_category(str(raw_name or ""))
    val = str(raw_name or "").strip().lower()
    fallback_aliases = {
        "c++": "cpp",
        "html": "html_css",
        "html/css": "html_css",
        "html & css": "html_css",
        "js": "javascript",
        "py": "python",
    }
    return fallback_aliases.get(val, val)


def _normalize_tier_key(raw_level: Any, default_tier: str = "intermediate") -> str:
    """نرمال‌سازی نام انگلیسی یا فارسی سطح به یکی از ۵ کلید استاندارد (novice تا expert)."""
    if question_bank is not None and hasattr(question_bank, "normalize_level"):
        return question_bank.normalize_level(str(raw_level or ""), default=default_tier)

    if not raw_level:
        return default_tier
    val = str(raw_level).strip().lower()
    if val in VALID_ASSESSMENT_TIERS:
        return val

    fa_to_en = {
        "تازه کار": "novice",
        "تازه‌کار": "novice",
        "مقدماتی": "novice",
        "مبتدی": "beginner",
        "متوسط": "intermediate",
        "متوسط رو به بالا": "intermediate",
        "پیشرفته": "advanced",
        "متخصص": "expert",
        "ارشد": "expert",
    }
    for fa_k, en_v in fa_to_en.items():
        if fa_k in val:
            return en_v
    return default_tier


def _compute_tier_recommendation(score: float, target_level: str) -> str:
    """
    محاسبه قطعی قانون آستانه صعود و نزول (tier_recommendation):
    - امتیاز بالای ۸۵: promote (در صورتی که در سطح expert نباشد)
    - امتیاز زیر ۳۰: demote (در صورتی که در سطح novice نباشد)
    - بازه ۳۰ تا ۸۵: stay
    """
    if question_bank is not None and hasattr(question_bank, "get_tier_recommendation"):
        rec_info = question_bank.get_tier_recommendation(score, target_level)
        return str(rec_info.get("status", "stay"))

    norm_tier = _normalize_tier_key(target_level, "intermediate")
    if score > 85 and norm_tier != "expert":
        return "promote"
    if score < 30 and norm_tier != "novice":
        return "demote"
    return "stay"


def _get_adjacent_tier(current_tier: str, recommendation: str) -> str:
    """یافتن سطح بعدی یا قبلی بر اساس پیشنهاد promote / demote."""
    norm_tier = _normalize_tier_key(current_tier, "intermediate")
    idx = VALID_ASSESSMENT_TIERS.index(norm_tier)
    rec = str(recommendation or "stay").strip().lower()
    if rec == "promote" and idx < len(VALID_ASSESSMENT_TIERS) - 1:
        return VALID_ASSESSMENT_TIERS[idx + 1]
    if rec == "demote" and idx > 0:
        return VALID_ASSESSMENT_TIERS[idx - 1]
    return norm_tier


def _unify_question_type(raw_type: Any) -> str:
    """یکسان‌سازی نوع سوال (تبدیل نام‌های قدیمی bug_hunt / bug / debug به کلید استاندارد bug_trap)."""
    q_type = str(raw_type or "mcq").strip().lower()
    if q_type in ("multiple_choice", "choice"):
        return "mcq"
    if q_type in ("bug_trap", "bug_hunt", "bug", "bughunt", "code_bug", "debug"):
        return "bug_trap"
    if q_type in ("short_answer", "short", "descriptive", "open", "text", "essay"):
        return "short_answer"
    return "mcq"


def validate_and_normalize_exam_payload(exam_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    اعتبارسنجی قطعی قوانین ظرفیت آزمون و نرمال‌سازی ساختار Payload در لایه API
    پیش از ارسال به مدل ارزیاب:
      - حداکثر ۱ زبان برنامه‌نویسی (تا ۱۰ سوال)
      - حداکثر ۳ مهارت توسعه (تا ۵ سوال برای هر مهارت)
      - حداقل ۱ دسته انتخابی و سقف سخت ۲۵ سوال در مجموع
      - یکسان‌سازی کلید `bug_trap`، `category`، `target_level` و `weight` برای تمامی سوالات

    در صورت نقض هر یک از قوانین ظرفیت، `ValueError` با پیام فارسی شفاف پرتاب می‌شود.
    """
    if not isinstance(exam_payload, dict):
        raise ValueError("ساختار داده‌های آزمون نامعتبر است.")

    raw_responses = exam_payload.get("responses")
    if not isinstance(raw_responses, list) or len(raw_responses) == 0:
        raise ValueError("لیست پاسخ‌های آزمون خالی است و امکان ارزیابی وجود ندارد.")

    if len(raw_responses) > MAX_TOTAL_QUESTIONS_PER_EXAM:
        raise ValueError(
            f"تعداد کل سوالات ارسالی ({len(raw_responses)}) از سقف مجاز آزمون "
            f"({MAX_TOTAL_QUESTIONS_PER_EXAM} سوال) بیشتر است."
        )

    # ۱. استخراج و ادغام دسته‌های اعلام‌شده با دسته‌های واقعی موجود در لیست پاسخ‌ها
    raw_sel_langs = exam_payload.get("selected_languages") or {}
    raw_sel_skills = exam_payload.get("selected_skills") or {}

    declared_lang_keys: List[str] = (
        list(raw_sel_langs.keys()) if isinstance(raw_sel_langs, dict) else list(raw_sel_langs)
    )
    declared_skill_keys: List[str] = (
        list(raw_sel_skills.keys()) if isinstance(raw_sel_skills, dict) else list(raw_sel_skills)
    )

    # ثبت سطوح ادعایی بر اساس کلید نرمال‌شده
    claimed_levels_by_cat: Dict[str, str] = {}
    if isinstance(raw_sel_langs, dict):
        for k, v in raw_sel_langs.items():
            ck = _normalize_category_key(k)
            if ck:
                claimed_levels_by_cat[ck] = _normalize_tier_key(v)
    if isinstance(raw_sel_skills, dict):
        for k, v in raw_sel_skills.items():
            ck = _normalize_category_key(k)
            if ck:
                claimed_levels_by_cat[ck] = _normalize_tier_key(v)

    inferred_langs: List[str] = []
    inferred_skills: List[str] = []
    per_cat_counts: Dict[str, int] = {}
    normalized_responses: List[Dict[str, Any]] = []

    for idx, q in enumerate(raw_responses):
        if not isinstance(q, dict):
            continue

        raw_cat = q.get("category") or q.get("topic") or ""
        cat_key = _normalize_category_key(raw_cat)
        if cat_key not in _LANGUAGE_CATEGORY_KEYS and cat_key not in _SKILL_CATEGORY_KEYS:
            # تلاش مجدد با فیلد topic در صورت تفاوت
            alt_cat = _normalize_category_key(q.get("topic") or "")
            if alt_cat in _LANGUAGE_CATEGORY_KEYS or alt_cat in _SKILL_CATEGORY_KEYS:
                cat_key = alt_cat
            else:
                raise ValueError(
                    f"دسته‌بندی سوال شماره {idx + 1} («{raw_cat}») در فهرست استاندارد سیستم معتبر نیست."
                )

        if cat_key in _LANGUAGE_CATEGORY_KEYS and cat_key not in inferred_langs:
            inferred_langs.append(cat_key)
        elif cat_key in _SKILL_CATEGORY_KEYS and cat_key not in inferred_skills:
            inferred_skills.append(cat_key)

        per_cat_counts[cat_key] = per_cat_counts.get(cat_key, 0) + 1

        display_topic = _CATEGORY_TO_DISPLAY_NAME.get(cat_key, str(q.get("topic") or cat_key))
        target_lvl = _normalize_tier_key(
            q.get("target_level") or q.get("difficulty") or claimed_levels_by_cat.get(cat_key) or exam_payload.get("target_level")
        )
        claimed_levels_by_cat.setdefault(cat_key, target_lvl)

        sub_diff = str(q.get("sub_difficulty") or "medium").strip().lower()
        if sub_diff not in _SUB_DIFF_WEIGHT_FALLBACK:
            sub_diff = "medium"

        default_w = _SUB_DIFF_WEIGHT_FALLBACK[sub_diff]
        try:
            weight = float(q.get("weight", default_w) or default_w)
        except (ValueError, TypeError):
            weight = default_w
        if weight <= 0:
            weight = default_w

        q_type = _unify_question_type(q.get("type"))
        options = q.get("options") if isinstance(q.get("options"), list) else []
        options_str = [str(o) for o in options]

        user_ans = q.get("user_answer")
        user_ans_text = str(q.get("user_answer_text") or "").strip()
        if not user_ans_text:
            if q_type in ("mcq", "bug_trap") and isinstance(user_ans, int) and 0 <= user_ans < len(options_str):
                user_ans_text = options_str[user_ans]
            elif user_ans is not None:
                user_ans_text = str(user_ans).strip()

        correct_answer = str(q.get("correct_answer") or "").strip()
        correct_option = q.get("correct_option")
        if options_str:
            if not correct_answer and isinstance(correct_option, int) and 0 <= correct_option < len(options_str):
                correct_answer = options_str[correct_option]
            elif correct_answer and correct_option is None and correct_answer in options_str:
                correct_option = options_str.index(correct_answer)

        normalized_responses.append({
            "id": str(q.get("id") or f"{cat_key}_{target_lvl}_q_{idx + 1}"),
            "category": cat_key,
            "topic": display_topic,
            "sub_topic": str(q.get("sub_topic") or "").strip(),
            "target_level": target_lvl,
            "sub_difficulty": sub_diff,
            "weight": weight,
            "type": q_type,
            "prompt": str(q.get("prompt") or q.get("question") or "").strip(),
            "code": str(q.get("code") or "").strip(),
            "options": options_str,
            "correct_option": correct_option,
            "correct_answer": correct_answer,
            "user_answer": user_ans,
            "user_answer_text": user_ans_text,
            "ai_rubric": str(q.get("ai_rubric") or "").strip(),
        })

    # ۲. راستی‌آزمایی ظرفیت انتخاب‌ها (۱ زبان و ۳ مهارت) از طریق منبع واحد حقیقت (question_bank)
    all_langs_to_check = list(dict.fromkeys(declared_lang_keys + inferred_langs))
    all_skills_to_check = list(dict.fromkeys(declared_skill_keys + inferred_skills))

    if question_bank is not None and hasattr(question_bank, "validate_exam_selection"):
        valid_lang_cats, valid_skill_cats = question_bank.validate_exam_selection(
            all_langs_to_check, all_skills_to_check
        )
    else:
        valid_lang_cats = [c for c in dict.fromkeys(_normalize_category_key(x) for x in all_langs_to_check) if c in _LANGUAGE_CATEGORY_KEYS]
        valid_skill_cats = [c for c in dict.fromkeys(_normalize_category_key(x) for x in all_skills_to_check) if c in _SKILL_CATEGORY_KEYS]
        if len(valid_lang_cats) > MAX_LANGUAGES_PER_EXAM:
            raise ValueError(f"حداکثر {MAX_LANGUAGES_PER_EXAM} زبان برنامه‌نویسی در هر آزمون مجاز است.")
        if len(valid_skill_cats) > MAX_SKILLS_PER_EXAM:
            raise ValueError(f"حداکثر {MAX_SKILLS_PER_EXAM} مهارت توسعه در هر آزمون مجاز است.")
        if not valid_lang_cats and not valid_skill_cats:
            raise ValueError("انتخاب حداقل یک زبان برنامه‌نویسی یا یک مهارت توسعه الزامی است.")

    # ۳. بررسی سهمیه سوال هر دسته (حداکثر ۱۰ سوال برای زبان و ۵ سوال برای هر مهارت)
    for cat_key, q_count in per_cat_counts.items():
        if cat_key in _LANGUAGE_CATEGORY_KEYS and q_count > QUESTIONS_PER_LANGUAGE:
            disp = _CATEGORY_TO_DISPLAY_NAME.get(cat_key, cat_key)
            raise ValueError(
                f"تعداد سوالات زبان {disp} ({q_count} سوال) بیش از سهمیه استاندارد ({QUESTIONS_PER_LANGUAGE} سوال) است."
            )
        if cat_key in _SKILL_CATEGORY_KEYS and q_count > QUESTIONS_PER_SKILL:
            disp = _CATEGORY_TO_DISPLAY_NAME.get(cat_key, cat_key)
            raise ValueError(
                f"تعداد سوالات مهارت {disp} ({q_count} سوال) بیش از سهمیه استاندارد ({QUESTIONS_PER_SKILL} سوال) است."
            )

    selected_langs_display: Dict[str, str] = {}
    for c_key in valid_lang_cats:
        disp = _CATEGORY_TO_DISPLAY_NAME.get(c_key, c_key)
        selected_langs_display[disp] = claimed_levels_by_cat.get(c_key, "intermediate")

    selected_skills_display: Dict[str, str] = {}
    for c_key in valid_skill_cats:
        disp = _CATEGORY_TO_DISPLAY_NAME.get(c_key, c_key)
        selected_skills_display[disp] = claimed_levels_by_cat.get(c_key, "intermediate")

    all_targets = list(selected_langs_display.values()) + list(selected_skills_display.values())
    primary_target = _normalize_tier_key(
        exam_payload.get("target_level") or (all_targets[0] if all_targets else "intermediate")
    )

    return {
        "assessment_version": "5-tier-isolated-v2",
        "target_level": primary_target,
        "selected_languages": selected_langs_display,
        "selected_skills": selected_skills_display,
        "tested_language_keys": valid_lang_cats,
        "tested_skill_keys": valid_skill_cats,
        "tested_languages": list(selected_langs_display.keys()),
        "tested_skills": list(selected_skills_display.keys()),
        "total_questions": len(normalized_responses),
        "responses": normalized_responses,
    }


def _run_python_deterministic_score(
    responses: List[Dict[str, Any]],
    short_answer_ai_scores: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    اجرای محاسبه‌گر قطعی امتیاز وزنی (بر پایه `data.question_bank.compute_deterministic_score`
    با پشتیبان داخلی یکسان برای تضمین عدم وابستگی شکننده).
    """
    if question_bank is not None and hasattr(question_bank, "compute_deterministic_score"):
        return question_bank.compute_deterministic_score(
            responses, short_answer_ai_scores=short_answer_ai_scores
        )

    # پشتیبان داخلی دقیق در صورت نبود ماژول question_bank
    short_scores = short_answer_ai_scores or {}
    buckets: Dict[str, Dict[str, Any]] = {}
    total_earned = 0.0
    total_max = 0.0

    for item in responses:
        q_id = str(item.get("id", ""))
        cat = _normalize_category_key(item.get("category") or item.get("topic") or "python")
        lvl = _normalize_tier_key(item.get("target_level") or "intermediate")
        q_type = _unify_question_type(item.get("type"))
        weight = float(item.get("weight", 1.0) or 1.0)

        b = buckets.setdefault(
            cat,
            {
                "earned": 0.0,
                "max": 0.0,
                "target_level": lvl,
                "objective_earned": 0.0,
                "objective_max": 0.0,
                "subjective_max": 0.0,
            },
        )

        earned = 0.0
        if q_type in ("mcq", "bug_trap"):
            b["objective_max"] += weight
            correct_txt = str(item.get("correct_answer") or "").strip()
            user_txt = str(item.get("user_answer_text") or "").strip()
            is_ok = False
            if correct_txt and user_txt:
                is_ok = (user_txt == correct_txt)
            elif item.get("correct_option") is not None and item.get("user_answer") == item.get("correct_option"):
                is_ok = True
            if is_ok:
                earned = weight
                b["objective_earned"] += weight
        else:
            b["subjective_max"] += weight
            if q_id in short_scores:
                ratio = max(0.0, min(1.0, float(short_scores[q_id])))
                earned = weight * ratio
            else:
                ans_len = len(str(item.get("user_answer_text") or "").strip())
                earned = weight * (0.75 if ans_len >= 40 else (0.5 if ans_len >= 15 else 0.0))

        b["earned"] += earned
        b["max"] += weight
        total_earned += earned
        total_max += weight

    overall_norm = round((total_earned / total_max) * 100.0, 1) if total_max > 0 else 0.0
    per_cat: Dict[str, Dict[str, Any]] = {}
    for cat, data in buckets.items():
        c_norm = round((data["earned"] / data["max"]) * 100.0, 1) if data["max"] > 0 else 0.0
        rec = _compute_tier_recommendation(c_norm, data["target_level"])
        per_cat[cat] = {
            "raw_earned": round(data["earned"], 2),
            "raw_max": round(data["max"], 2),
            "objective_earned": round(data["objective_earned"], 2),
            "objective_max": round(data["objective_max"], 2),
            "subjective_max": round(data["subjective_max"], 2),
            "score": c_norm,
            "tested_level": data["target_level"],
            "tier_recommendation": rec,
            "recommended_level": _get_adjacent_tier(data["target_level"], rec),
        }

    return {
        "overall_score": overall_norm,
        "raw_earned": round(total_earned, 2),
        "raw_max": round(total_max, 2),
        "categories": per_cat,
    }


def _build_compressed_evaluator_payload(normalized_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    فشرده‌سازی هوشمند Payload آزمون (تا سقف ۲۵ سوال) پیش از ارسال به مدل ارزیاب:
    - حذف آرایه طولانی `options` و کدهای تکراری از سوالات چهارگزینه‌ای (`mcq`) و شکار باگ (`bug_trap`)
      برای کاهش چشمگیر مصرف توکن و جلوگیری از برش JSON در خروجی مدل.
    - ارسال خلاصه دقیق امتیازات وزنی محاسبه‌شده در پایتون (`python_objective_summary`).
    - ارسال کامل صورت سوال، پاسخ متنی کاربر و معیار تصحیح (`ai_rubric`) صرفاً برای سوالات تشریحی (`short_answer`).
    """
    responses = normalized_payload["responses"]
    # اجرای اولیه بدون نمره تشریحی برای استخراج دقیق امتیازات قطعی بخش چهارگزینه‌ای و شکار باگ
    pre_det = _run_python_deterministic_score(responses, short_answer_ai_scores={})

    objective_compact: List[Dict[str, Any]] = []
    short_answers_full: List[Dict[str, Any]] = []

    for q in responses:
        q_type = q["type"]
        if q_type in ("mcq", "bug_trap"):
            correct_txt = q.get("correct_answer", "")
            user_txt = q.get("user_answer_text", "")
            is_correct = False
            if correct_txt and user_txt:
                is_correct = (user_txt == correct_txt)
            elif q.get("correct_option") is not None and q.get("user_answer") == q.get("correct_option"):
                is_correct = True

            # نگهداری فقط خلاصه بسیار فشرده (بدون آرایه options و بدون ai_rubric بلند)
            compact_item: Dict[str, Any] = {
                "id": q["id"],
                "category": q["category"],
                "topic": q["topic"],
                "target_level": q["target_level"],
                "type": q_type,
                "sub_difficulty": q["sub_difficulty"],
                "weight": q["weight"],
                "is_correct": is_correct,
                "earned_weight": q["weight"] if is_correct else 0.0,
            }
            if q.get("sub_topic"):
                compact_item["sub_topic"] = q["sub_topic"]
            else:
                compact_item["prompt_brief"] = q["prompt"][:110]
            objective_compact.append(compact_item)
        else:
            # سوالات تشریحی کوتاه: ارسال کامل پاسخ کاربر و ai_rubric برای تصحیح عمیق توسط مدل
            short_entry: Dict[str, Any] = {
                "id": q["id"],
                "category": q["category"],
                "topic": q["topic"],
                "target_level": q["target_level"],
                "sub_difficulty": q["sub_difficulty"],
                "weight": q["weight"],
                "prompt": q["prompt"],
                "user_answer_text": q.get("user_answer_text", ""),
                "ai_rubric": q.get("ai_rubric", ""),
            }
            if q.get("code"):
                short_entry["code"] = q["code"]
            short_answers_full.append(short_entry)

    return {
        "assessment_version": normalized_payload["assessment_version"],
        "target_level": normalized_payload["target_level"],
        "selected_languages": normalized_payload["selected_languages"],
        "selected_skills": normalized_payload["selected_skills"],
        "total_questions": normalized_payload["total_questions"],
        "python_objective_summary": pre_det.get("categories", {}),
        "objective_questions_summary": objective_compact,
        "short_answer_questions": short_answers_full,
    }


def _extract_short_answer_scores_from_ai(
    parsed_json: Dict[str, Any],
    normalized_payload: Dict[str, Any]
) -> Dict[str, float]:
    """
    استخراج ضرایب تصحیح سوالات تشریحی (در بازه 0.0 تا 1.0) از خروجی JSON مدل ارزیاب.
    اگر مدل کلید `short_answer_scores` را برگردانده باشد مستقیم استفاده می‌شود؛
    در غیر این صورت در صورت وجود نمره اعلامی مدل برای همان دسته، نسبت تشریحی سازگار با بازه ریاضی استنتاج می‌گردد.
    """
    short_qs = [q for q in normalized_payload["responses"] if q["type"] == "short_answer"]
    if not short_qs:
        return {}

    extracted: Dict[str, float] = {}
    raw_map = parsed_json.get("short_answer_scores")
    if isinstance(raw_map, dict):
        for k, v in raw_map.items():
            try:
                val = float(v)
                # اگر مدل نمره را در مقیاس ۰ تا ۱۰۰ داده باشد به ۰ تا ۱ نرمال‌سازی کن
                if val > 1.0:
                    val = val / 100.0
                extracted[str(k)] = max(0.0, min(1.0, val))
            except (ValueError, TypeError):
                continue

    # اگر برخی سوالات تشریحی در short_answer_scores نیامده بودند، از امتیاز اعلامی مدل برای آن دسته استنتاج کن
    missing_qs = [q for q in short_qs if q["id"] not in extracted]
    if missing_qs:
        ai_cat_scores: Dict[str, float] = {}
        for list_key in ("language_scores", "skill_scores"):
            items = parsed_json.get(list_key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("name") and "score" in item:
                        ck = _normalize_category_key(item["name"])
                        try:
                            ai_cat_scores[ck] = max(0.0, min(100.0, float(item["score"])))
                        except (ValueError, TypeError):
                            pass

        pre_det = _run_python_deterministic_score(normalized_payload["responses"], short_answer_ai_scores={})
        pre_cats = pre_det.get("categories", {})

        for q in missing_qs:
            cat = q["category"]
            ans_txt = str(q.get("user_answer_text") or "").strip()
            if not ans_txt:
                extracted[q["id"]] = 0.0
                continue

            if cat in ai_cat_scores and cat in pre_cats:
                cat_info = pre_cats[cat]
                raw_max = float(cat_info.get("raw_max", 0.0))
                obj_earned = float(cat_info.get("objective_earned", 0.0))
                subj_max = float(cat_info.get("subjective_max", 0.0))
                if raw_max > 0 and subj_max > 0:
                    target_total_earned = (ai_cat_scores[cat] / 100.0) * raw_max
                    inferred_subj_earned = max(0.0, min(subj_max, target_total_earned - obj_earned))
                    extracted[q["id"]] = round(inferred_subj_earned / subj_max, 3)
                    continue

            # پشتیبان امن بر اساس غنای پاسخ متنی
            if len(ans_txt) >= 55:
                extracted[q["id"]] = 0.80
            elif len(ans_txt) >= 20:
                extracted[q["id"]] = 0.60
            else:
                extracted[q["id"]] = 0.35

    return extracted


def _finalize_profile_with_deterministic_math(
    parsed_json: Dict[str, Any],
    normalized_payload: Dict[str, Any]
) -> Dict[str, Any]:
    """
    اجرای قطعی `compute_deterministic_score` پس از دریافت پاسخ مدل هوش مصنوعی
    جهت تضمین ۱۰۰٪ دقت ریاضی امتیاز ۰ تا ۱۰۰ و وضعیت صعود یا نزول (`promote` / `stay` / `demote`)
    در کنار حفظ تحلیل کیفی (`radar_metrics`, `strengths`, `weaknesses`, `recommended_topics`, `mentor_summary`).
    """
    short_scores = _extract_short_answer_scores_from_ai(parsed_json, normalized_payload)
    det_result = _run_python_deterministic_score(
        normalized_payload["responses"],
        short_answer_ai_scores=short_scores,
    )

    overall_score = max(0, min(100, int(round(float(det_result.get("overall_score", 0.0))))))
    det_cats: Dict[str, Dict[str, Any]] = det_result.get("categories", {})

    primary_target_tier = normalized_payload["target_level"]
    primary_tier_fa = _CLAIM_FA_MAP.get(primary_target_tier, "متوسط")

    tier_recommendation = _compute_tier_recommendation(overall_score, primary_target_tier)
    recommended_next_level = _get_adjacent_tier(primary_target_tier, tier_recommendation)

    # ۱. شاخص‌های ۵ بعدی نمودار رادار (استخراج از تحلیل مدل با fallback متناسب با امتیاز قطعی)
    default_radar = {
        "تسلط سینتکس و مفاهیم": overall_score,
        "حل مسئله و الگوریتم": max(15, min(100, overall_score - 3)),
        "دیباگ و شکار باگ": max(15, min(100, overall_score - 4)),
        "معماری و استاندارد کد": max(15, min(100, overall_score - 2)),
        "ابزارها و عملیات (DevOps/Git)": max(15, min(100, overall_score)),
    }
    raw_radar = parsed_json.get("radar_metrics")
    radar_metrics: Dict[str, int] = {}
    if isinstance(raw_radar, dict) and len(raw_radar) >= 3:
        for k, v in raw_radar.items():
            try:
                radar_metrics[str(k)] = max(0, min(100, int(round(float(v)))))
            except (ValueError, TypeError):
                radar_metrics[str(k)] = overall_score
    else:
        radar_metrics = default_radar

    # ۲. ساخت لیست قطعی امتیازات زبان‌ها (منحصراً برای زبان انتخاب‌شده در نوبت جاری؛ ۰ یا ۱ زبان)
    language_scores: List[Dict[str, Any]] = []
    for cat_key in normalized_payload["tested_language_keys"]:
        disp_name = _CATEGORY_TO_DISPLAY_NAME.get(cat_key, cat_key)
        c_info = det_cats.get(cat_key, {})
        c_score = max(0, min(100, int(round(float(c_info.get("score", overall_score))))))
        c_tier = _normalize_tier_key(
            c_info.get("tested_level") or normalized_payload["selected_languages"].get(disp_name) or primary_target_tier
        )
        c_tier_fa = _CLAIM_FA_MAP.get(c_tier, "متوسط")
        c_rec = str(c_info.get("tier_recommendation") or _compute_tier_recommendation(c_score, c_tier))
        c_next = str(c_info.get("recommended_level") or _get_adjacent_tier(c_tier, c_rec))

        language_scores.append({
            "name": disp_name,
            "category": cat_key,
            "target_level": c_tier,
            "claimed": c_tier_fa,
            "score": c_score,
            "raw_earned": c_info.get("raw_earned", 0.0),
            "raw_max": c_info.get("raw_max", 15.0),
            "verified_level": c_tier_fa,
            "tier_recommendation": c_rec,
            "recommended_level": c_next,
        })

    # ۳. ساخت لیست قطعی امتیازات مهارت‌ها (منحصراً برای مهارت‌های انتخاب‌شده در نوبت جاری؛ ۰ تا ۳ مهارت)
    skill_scores: List[Dict[str, Any]] = []
    for cat_key in normalized_payload["tested_skill_keys"]:
        disp_name = _CATEGORY_TO_DISPLAY_NAME.get(cat_key, cat_key)
        c_info = det_cats.get(cat_key, {})
        c_score = max(0, min(100, int(round(float(c_info.get("score", overall_score))))))
        c_tier = _normalize_tier_key(
            c_info.get("tested_level") or normalized_payload["selected_skills"].get(disp_name) or primary_target_tier
        )
        c_tier_fa = _CLAIM_FA_MAP.get(c_tier, "متوسط")
        c_rec = str(c_info.get("tier_recommendation") or _compute_tier_recommendation(c_score, c_tier))
        c_next = str(c_info.get("recommended_level") or _get_adjacent_tier(c_tier, c_rec))

        skill_scores.append({
            "name": disp_name,
            "category": cat_key,
            "target_level": c_tier,
            "claimed": c_tier_fa,
            "score": c_score,
            "raw_earned": c_info.get("raw_earned", 0.0),
            "raw_max": c_info.get("raw_max", 7.5),
            "verified_level": c_tier_fa,
            "tier_recommendation": c_rec,
            "recommended_level": c_next,
        })

    # ۴. نقاط قوت، نقاط قابل بهبود و موضوعات پیشنهادی
    raw_strengths = parsed_json.get("strengths")
    strengths = [str(s).strip() for s in raw_strengths if str(s).strip()] if isinstance(raw_strengths, list) else []
    if not strengths:
        strengths = [
            f"عملکرد ساختارمند در سوالات سطح «{primary_tier_fa}» و تحلیل منطقی کد",
            "تشخیص دقیق سناریوهای عملی و شکار باگ",
        ]

    raw_weaknesses = parsed_json.get("weaknesses")
    weaknesses = [str(w).strip() for w in raw_weaknesses if str(w).strip()] if isinstance(raw_weaknesses, list) else []
    if not weaknesses:
        weaknesses = [
            "نیاز به تمرین عمیق‌تر در سوالات با ضریب سختی بالا (۲.۰) و مدیریت حالت‌های لبه (Edge Cases)",
            "تقویت ساختاردهی ماژولار و اصول مهندسی در پروژه‌های واقعی",
        ]

    raw_topics = parsed_json.get("recommended_topics")
    recommended_topics = [str(t).strip() for t in raw_topics if str(t).strip()] if isinstance(raw_topics, list) else []
    if not recommended_topics:
        recommended_topics = [
            "طراحی پروژه‌های عملی با رعایت اصول Clean Architecture",
            "دیباگ سیستماتیک و مدیریت استثناها",
        ]

    # ۵. خلاصه تحلیلی مربی (mentor_summary)
    mentor_summary = str(parsed_json.get("mentor_summary") or parsed_json.get("summary") or "").strip()
    if not mentor_summary:
        tested_names = normalized_payload["tested_languages"] + normalized_payload["tested_skills"]
        names_str = "، ".join(tested_names) if tested_names else "برنامه‌نویسی"
        rec_fa = (
            "واجد شرایط صعود به سطح بالاتر (promote)"
            if tier_recommendation == "promote"
            else ("نیازمند تثبیت در سطح پایین‌تر (demote)" if tier_recommendation == "demote" else "تثبیت‌شده در همین سطح (stay)")
        )
        mentor_summary = (
            f"کاربر در آزمون ۵ سطحی ایزوله (سطح هدف: {primary_tier_fa}) برای ({names_str}) شرکت کرده و امتیاز وزنی قطعی "
            f"{overall_score} از ۱۰۰ ({rec_fa}) را کسب نموده است. "
            f"در طراحی پروژه‌های بعدی، مرزهای آموزشی سطح «{primary_tier_fa}» را رعایت کرده و چالش‌ها را حدود ۱۰ درصد بالاتر از سطح فعلی او تنظیم کن."
        )

    return {
        "assessment_version": "5-tier-isolated-v2",
        "overall_score": overall_score,
        "overall_level": primary_tier_fa,
        "target_level": primary_target_tier,
        "tier_recommendation": tier_recommendation,
        "recommended_next_level": recommended_next_level,
        "raw_earned": det_result.get("raw_earned", 0.0),
        "raw_max": det_result.get("raw_max", 0.0),
        "tested_languages": normalized_payload["tested_languages"],
        "tested_skills": normalized_payload["tested_skills"],
        "radar_metrics": radar_metrics,
        "language_scores": language_scores,
        "skill_scores": skill_scores,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "recommended_topics": recommended_topics,
        "mentor_summary": mentor_summary,
        "evaluated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def evaluate_skill_assessment(
    exam_payload: Dict[str, Any],
    model_id: Optional[str] = None
) -> Tuple[bool, Any]:
    """
    چرخه‌ی کامل و ایمن ارزیابی آزمون تعیین سطح ۵ سطحی در لایه API:
    ۱. راستی‌آزمایی ظرفیت (۰-۱ زبان، ۰-۳ مهارت، سقف ۲۵ سوال) و نرمال‌سازی از طریق `validate_and_normalize_exam_payload`.
    ۲. فشرده‌سازی Payload جهت جلوگیری از سرریز توکن و برش JSON در آزمون‌های تا ۲۵ سوال.
    ۳. فراخوانی مدل ارزیاب با دمای پایین (`temperature=0.2`).
    ۴. استخراج JSON و اجرای قطعی `compute_deterministic_score` پس از دریافت پاسخ مدل جهت تضمین دقت ریاضی.

    خروجی: `(True, normalized_profile_dict)` در صورت موفقیت یا `(False, error_message_str)` در صورت خطا.
    """
    try:
        normalized_payload = validate_and_normalize_exam_payload(exam_payload)
    except ValueError as val_err:
        return False, str(val_err)

    target_model = model_id or config.AVAILABLE_MODELS.get("GPT", "gpt-6-luna")
    if target_model in config.AVAILABLE_MODELS:
        target_model = config.AVAILABLE_MODELS[target_model]

    compressed_payload = _build_compressed_evaluator_payload(normalized_payload)
    compressed_json_str = json.dumps(compressed_payload, ensure_ascii=False, indent=2)

    messages = [
        {"role": "system", "content": ASSESSMENT_EVALUATOR_PROMPT},
        {
            "role": "user",
            "content": (
                "داده‌های فشرده‌شده آزمون ۵ سطحی ایزوله (حداکثر ۱ زبان و ۳ مهارت، تا سقف ۲۵ سوال) در ادامه آمده است.\n"
                "امتیاز سوالات چهارگزینه‌ای (`mcq`) و شکار باگ (`bug_trap`) قبلاً به‌صورت قطعی در `python_objective_summary` محاسبه شده است.\n"
                "وظیفه تو:\n"
                "۱. پاسخ هر سوال تشریحی در `short_answer_questions` را دقیقاً بر اساس `ai_rubric` بررسی کن و نمره هر سوال را به صورت عدد اعشاری بین `0.0` تا `1.0` در فیلد `\"short_answer_scores\": {\"<question_id>\": 0.8}` برگردان.\n"
                "۲. صرفاً درباره زبان و مهارت‌های موجود در همین نوبت قضاوت کن و هیچ زبان انتخاب‌نشده‌ای را صفر نکن یا به کارنامه اضافه نکن.\n"
                "۳. خروجی را فقط و فقط به صورت یک شیء JSON استاندارد و کامل (شامل `short_answer_scores`، `overall_score`، `target_level`، `tier_recommendation`، `radar_metrics`، `language_scores`، `skill_scores`، `strengths`، `weaknesses`، `recommended_topics` و `mentor_summary`) برگردان:\n\n"
                f"{compressed_json_str}"
            ),
        },
    ]

    request_kwargs: Dict[str, Any] = {
        "model": target_model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 3500,
    }

    groq_target_model = getattr(config, "GROQ_MODEL_NAME", "openai/gpt-oss-120b")
    raw_reply = ""

    # مسیریابی بر اساس مدل انتخاب‌شده (با Fallback خودکار بین سرور اصلی و Groq)
    if target_model == groq_target_model:
        if not _groq_client:
            return False, "کلاینت Groq نصب نشده یا کلید API آن در تنظیمات وارد نشده است."
        try:
            response = _groq_client.chat.completions.create(**request_kwargs)
            raw_reply = response.choices[0].message.content or ""
        except Exception as e:
            return False, f"خطا در تحلیل آزمون توسط سرویس Groq:\n{str(e)}"
    else:
        if not _main_client and not _groq_client:
            return False, "کلید API تنظیم نشده است. لطفاً از بخش تنظیمات کلید ارتباطی را وارد کنید."
        try:
            if _main_client:
                response = _main_client.chat.completions.create(**request_kwargs)
                raw_reply = response.choices[0].message.content or ""
            elif _groq_client:
                request_kwargs["model"] = groq_target_model
                response = _groq_client.chat.completions.create(**request_kwargs)
                raw_reply = response.choices[0].message.content or ""
        except Exception as primary_err:
            if _groq_client:
                try:
                    request_kwargs["model"] = groq_target_model
                    response = _groq_client.chat.completions.create(**request_kwargs)
                    raw_reply = response.choices[0].message.content or ""
                except Exception:
                    return False, f"خطا در دریافت تحلیل آزمون از سرور اصلی:\n{str(primary_err)}"
            else:
                return False, f"خطا در دریافت تحلیل آزمون از سرور اصلی:\n{str(primary_err)}"

    if not raw_reply or not raw_reply.strip():
        return False, "پاسخ خالی از مدل هوش مصنوعی دریافت شد."

    parsed_dict = _sanitize_and_parse_json(raw_reply)
    final_profile = _finalize_profile_with_deterministic_math(parsed_dict, normalized_payload)
    return True, final_profile


class AssessmentWorker(QThread):
    """
    ورکر غیرجریانی مبتنی بر QThread برای اجرای ناهمگام `evaluate_skill_assessment` در پس‌زمینه
    بدون فریز کردن رابط کاربری. در صورت نقض قوانین ظرفیت یا خطای شبکه، پیام خطای تمیز صادر می‌کند.
    """
    result_ready = Signal(bool, dict, str)  # (success, profile_data_dict, error_message)

    def __init__(self, exam_payload: dict, model_id: str = "", parent=None):
        super().__init__(parent)
        self.exam_payload = dict(exam_payload or {})
        self.model_id = str(model_id or "")
        self._is_cancelled = False

    def cancel(self):
        """علامت‌گذاری ورکر به عنوان لغوشده در صورت بستن برنامه یا انصراف کاربر."""
        self._is_cancelled = True

    def run(self):
        if self._is_cancelled:
            return
        try:
            ok, data_or_err = evaluate_skill_assessment(self.exam_payload, model_id=self.model_id)
            if self._is_cancelled:
                return
            if ok and isinstance(data_or_err, dict):
                self.result_ready.emit(True, data_or_err, "")
            else:
                self.result_ready.emit(False, {}, str(data_or_err or "خطای نامشخص در تحلیل آزمون"))
        except ValueError as val_err:
            if not self._is_cancelled:
                self.result_ready.emit(False, {}, str(val_err))
        except Exception as e:
            traceback.print_exc()
            if not self._is_cancelled:
                self.result_ready.emit(False, {}, f"خطای داخلی در پردازش آزمون:\n{str(e)}")


# ===================================================================
# ۷. تولید عنوان، تشخیص رنگ و ساب‌ایجنت‌های مستندات (Sub-Agents)
# ===================================================================

def _clean_generated_title(raw_text: str) -> str:
    """خروجی خام مدل را پردازش و از تگ‌های تفکر پاکسازی می‌کند."""
    if not raw_text:
        return ""

    # پاک کردن بلوک‌های <think>...</think> در مدل‌های استدلالی
    raw_text = re.sub(r'<think>.*?</think>', '', str(raw_text), flags=re.DOTALL | re.IGNORECASE)

    lines = [ln.strip() for ln in raw_text.strip().splitlines() if ln.strip()]
    if not lines:
        return ""

    title = lines[-1]
    title = re.sub(r'^(thought|reasoning|analysis|فکر|تفکر|عنوان)\s*[:،\-]?\s*', '', title, flags=re.IGNORECASE)
    title = title.replace('"', '').replace("'", '').replace('*', '').strip()

    if len(title) > 60:
        title = title[:60].strip()

    return title


def generate_chat_title(user_message: str) -> str:
    """
    تولید عنوان چت با استفاده از API اول، و در صورت شکست، سوئیچ به API دوم (Groq).
    اگر پیام کاربر حاوی تگ‌های طولانی <attached_file> باشد، ابتدا آن‌ها را خلاصه می‌کند تا توکن اضافی مصرف نشود.
    """
    clean_user_msg = str(user_message or "")
    if "<attached_file" in clean_user_msg:
        file_names = re.findall(r'<attached_file\s+name="([^"]+)"', clean_user_msg)
        if strip_attached_file_tags_for_display is not None:
            clean_user_msg = strip_attached_file_tags_for_display(clean_user_msg)
        else:
            clean_user_msg = re.sub(r"<attached_file\b[^>]*>.*?</attached_file>", "", clean_user_msg, flags=re.DOTALL)
        if not clean_user_msg.strip() and file_names:
            clean_user_msg = f"بررسی و تحلیل فایل {', '.join(file_names[:2])}"

    clean_user_msg = clean_user_msg.strip()[:600] or "گفتگوی برنامه‌نویسی"

    messages = [
        {"role": "system", "content": TITLE_SYSTEM_PROMPT},
        {"role": "user", "content": clean_user_msg}
    ]

    # -------- تلاش اول: API ارزان --------
    if _cheap_client:
        try:
            response = _cheap_client.chat.completions.create(
                model=getattr(config, "CHEAP_MODEL_NAME", "gemma-3-27b-it"),
                messages=messages,
                max_tokens=30,
            )
            content = response.choices[0].message.content or ""
            title = _clean_generated_title(content)
            if title:
                return title
        except Exception as e:
            print(f"[Fallback Triggered] Primary API failed on Title: {e}")

    # -------- تلاش دوم: Fallback به Groq --------
    if _groq_client:
        try:
            response = _groq_client.chat.completions.create(
                model=getattr(config, "GROQ_MODEL_NAME", "openai/gpt-oss-120b"),
                messages=messages,
                max_tokens=1024,  # افزایش توکن برای مدل‌های استدلالی تا تفکرشان قطع نشود
            )
            content = response.choices[0].message.content or ""
            title = _clean_generated_title(content)
            if title:
                return title
        except Exception as e:
            print(f"[Fallback Failed] Groq API error on Title: {e}")

    return "بدون عنوان"


def detect_project_color(project_text: str) -> str:
    """تشخیص رنگ موضوعی با استفاده از API اول، و در صورت شکست، سوئیچ به API دوم (Groq)."""
    try:
        clean_text, _ = parse_generative_ui(project_text)
    except Exception:
        clean_text = str(project_text or "")

    user_content = f"متن پروژه:\n{clean_text[:1000]}"
    messages = [
        {"role": "system", "content": COLOR_SYSTEM_PROMPT},
        {"role": "user", "content": user_content}
    ]

    # -------- تلاش اول: API ارزان --------
    if _cheap_client:
        try:
            response = _cheap_client.chat.completions.create(
                model=getattr(config, "CHEAP_MODEL_NAME", "gemma-3-27b-it"),
                messages=messages,
                max_tokens=15,
            )
            color_code = (response.choices[0].message.content or "").strip()
            match = re.search(r'#(?:[0-9a-fA-F]{3}){1,2}', color_code)
            if match:
                return match.group(0)
        except Exception as e:
            print(f"[Fallback Triggered] Primary API failed on Color: {e}")

    # -------- تلاش دوم: Fallback به Groq --------
    if _groq_client:
        try:
            response = _groq_client.chat.completions.create(
                model=getattr(config, "GROQ_MODEL_NAME", "openai/gpt-oss-120b"),
                messages=messages,
                max_tokens=1024,  # افزایش توکن برای عبور از مرحله تفکر
            )
            color_code = (response.choices[0].message.content or "").strip()

            # حذف بلوک‌های تفکر قبل از استخراج کد رنگ
            color_code = re.sub(r'<think>.*?</think>', '', color_code, flags=re.DOTALL | re.IGNORECASE)

            match = re.search(r'#(?:[0-9a-fA-F]{3}){1,2}', color_code)
            if match:
                return match.group(0)
        except Exception as e:
            print(f"[Fallback Failed] Groq API error on Color: {e}")

    return "#808080"  # خروجی امن


def check_if_docs_needed(ai_response: str) -> bool:
    """
    استفاده از مدل ساختاریافته TypeSafe Jev 1.13 جهت تشخیص متعادل و دقیق
    لزوم اجرای ساب‌ایجنت جستجوگر مستندات وب.
    """
    user_main_key = storage.get_setting("user_main_api_key", "").strip()
    api_key = user_main_key if user_main_key else getattr(config, "API_KEY", "")

    if not api_key:
        return False

    url = getattr(config, "ROUTER_API_URL", "https://api.gapgpt.app/v1/systemone")
    router_model = getattr(config, "ROUTER_MODEL_NAME", "typesafe/jev-1.13")

    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json'
    }

    try:
        clean_response, _ = parse_generative_ui(ai_response)
    except Exception:
        clean_response = str(ai_response or "")
    text_snippet = clean_response[:1200]

    payload = {
        "model": router_model,
        "state": {
            "text": text_snippet
        },
        "questions": {
            "doc_decision": {
                "type": "choice",
                "instructions": [
                    "Should we provide external web documentation links for this AI response?"
                ],
                "criteria": {
                    "yes": "The message introduces a new library, a complex framework architecture, or a major programming concept that requires further external reading.",
                    "no": "The message is mostly conversational, a simple bug fix, basic syntax help, or just a small snippet where external docs are unnecessary."
                }
            }
        }
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=10.0)
        if response.status_code == 200:
            data = response.json()

            answer = data.get("doc_decision")
            if not answer and "answers" in data:
                answer = data["answers"].get("doc_decision")

            if isinstance(answer, str):
                return answer.lower() == "yes"

            data_str = str(data).lower()
            if "'doc_decision': 'yes'" in data_str:
                return True

            return False
        else:
            print(f"TypeSafe Routing Error: {response.status_code} - {response.text}")
            return False

    except Exception as e:
        print(f"TypeSafe Connection Error: {e}")
        return False


def fetch_documentation_links(ai_response: str) -> list:
    """
    ساب‌ایجنت محقق:
    متن پاسخ اصلی را می‌خواند، بر اساس لیست سایت‌های معتبر تصمیم می‌گیرد در کدام دامنه(ها) جستجو کند،
    و با استفاده از ابزار جستجو (Function Calling) نتایج واقعی را به صورت یک لیست برمی‌گرداند.
    """
    if not _main_client:
        return []

    approved_sites = load_approved_sites()
    sites_formatted = "\n- ".join(approved_sites)

    system_content = (
        f"{RESEARCHER_SYSTEM_PROMPT}\n\n"
        f"توجه: دامنه‌های سایت را فقط و فقط از لیست مجاز زیر انتخاب کن:\n- {sites_formatted}"
    )

    try:
        clean_response, _ = parse_generative_ui(ai_response)
    except Exception:
        clean_response = str(ai_response or "")

    # بهینه‌سازی متن: ارسال ۳۰۰ کاراکتر اول و ۲۰۰ کاراکتر آخر برای استخراج بهتر و کاهش هزینه/زمان
    if len(clean_response) > 500:
        optimized_text = clean_response[:300] + "\n...[متن میانی حذف شده]...\n" + clean_response[-200:]
    else:
        optimized_text = clean_response

    user_content = f"متن پاسخ تولید شده برای تحلیل:\n{optimized_text}"

    messages = [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content}
    ]

    researcher_model = getattr(config, "RESEARCHER_MODEL_NAME", "gpt-6-luna")

    try:
        response = _main_client.chat.completions.create(
            model=researcher_model,
            messages=messages,
            tools=[SEARCH_TOOL_SCHEMA],
            tool_choice={"type": "function", "function": {"name": "perform_site_search"}},
            max_tokens=250
        )

        message = response.choices[0].message

        if message.tool_calls:
            tool_call = message.tool_calls[0]
            if tool_call.function.name == "perform_site_search":
                args = json.loads(tool_call.function.arguments)
                query = args.get("query", "")

                site_domains = args.get("site_domains", [])
                if not site_domains and "site_domain" in args:
                    site_domains = [args["site_domain"]]

                valid_domains = [d for d in site_domains if d in approved_sites]

                if not valid_domains and approved_sites:
                    valid_domains = approved_sites[:3]

                if query and valid_domains:
                    results = perform_site_search(
                        query=query,
                        site_domains=valid_domains,
                        max_results=3
                    )
                    return results

    except Exception as e:
        print(f"Sub-Agent Documentation Error: {e}")

    return []