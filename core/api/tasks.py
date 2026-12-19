"""
لایه هسته و منطق برنامه (Core Layer) - وظایف غیرچتی و ساب‌ایجنت‌های کمکی
(مسیر: core/api/tasks.py)

مسئولیت‌ها (بدون هیچ وابستگی به PySide6):
۱. تولید عنوان خودکار گفتگو (`generate_chat_title`) با Fallback خودکار روی Groq.
۲. تشخیص رنگ موضوعی پروژه (`detect_project_color`) با Fallback خودکار روی Groq.
۳. ساب‌ایجنت تصمیم‌گیرنده مستندات (`check_if_docs_needed`) از طریق TypeSafe Jev.
۴. ساب‌ایجنت محقق مستندات وب (`fetch_documentation_links`) با اتصال به `utils/search_tool.py`.
۵. بازصادرات یکپارچه `update_user_memory` و `evaluate_skill_assessment` برای دسترسی واحد به وظایف غیرچتی.
"""

from __future__ import annotations

import json
import re

import requests

from core.api.assessment_evaluator import evaluate_skill_assessment
from core.api.errors import mask_sensitive_text
from core.api.memory_tasks import update_user_memory
from core.api.models_registry import (
    get_cheap_model_name,
    get_groq_model_name,
    get_researcher_model_name,
    get_router_config,
    resolve_api_credentials,
)
from core.api.providers import get_cheap_client, get_groq_client, get_main_client
from core.api.stream_parser import parse_generative_ui
from core.prompts import (
    COLOR_SYSTEM_PROMPT,
    RESEARCHER_SYSTEM_PROMPT,
    TITLE_SYSTEM_PROMPT,
)
from utils.search_tool import SEARCH_TOOL_SCHEMA, load_approved_sites, perform_site_search

try:
    from utils.file_processor import strip_attached_file_tags_for_display
except ImportError:
    strip_attached_file_tags_for_display = None


def _clean_generated_title(raw_text: str) -> str:
    """خروجی خام مدل را پردازش و از تگ‌های تفکر پاکسازی می‌کند."""
    if not raw_text:
        return ""

    raw_text = re.sub(r"<think>.*?</think>", "", str(raw_text), flags=re.DOTALL | re.IGNORECASE)
    lines = [ln.strip() for ln in raw_text.strip().splitlines() if ln.strip()]
    if not lines:
        return ""

    title = lines[-1]
    title = re.sub(r"^(thought|reasoning|analysis|فکر|تفکر|عنوان)\s*[:،\-]?\s*", "", title, flags=re.IGNORECASE)
    title = title.replace('"', "").replace("'", "").replace("*", "").strip()

    if len(title) > 60:
        title = title[:60].strip()

    return title


def generate_chat_title(user_message: str) -> str:
    """
    تولید عنوان چت با استفاده از API اول، و در صورت شکست، سوئیچ به API دوم (Groq).
    اگر پیام کاربر حاوی تگ‌های طولانی <attached_file> باشد، ابتدا آن‌ها را خلاصه می‌کند.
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
        {"role": "user", "content": clean_user_msg},
    ]

    cheap_client = get_cheap_client()
    if cheap_client:
        try:
            response = cheap_client.chat.completions.create(
                model=get_cheap_model_name(),
                messages=messages,
                max_tokens=30,
            )
            content = response.choices[0].message.content or ""
            title = _clean_generated_title(content)
            if title:
                return title
        except Exception as e:
            print(f"[Fallback Triggered] Primary API failed on Title: {mask_sensitive_text(e)}")

    groq_client = get_groq_client()
    if groq_client:
        try:
            response = groq_client.chat.completions.create(
                model=get_groq_model_name(),
                messages=messages,
                max_tokens=1024,
            )
            content = response.choices[0].message.content or ""
            title = _clean_generated_title(content)
            if title:
                return title
        except Exception as e:
            print(f"[Fallback Failed] Groq API error on Title: {mask_sensitive_text(e)}")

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
        {"role": "user", "content": user_content},
    ]

    cheap_client = get_cheap_client()
    if cheap_client:
        try:
            response = cheap_client.chat.completions.create(
                model=get_cheap_model_name(),
                messages=messages,
                max_tokens=15,
            )
            color_code = (response.choices[0].message.content or "").strip()
            match = re.search(r"#(?:[0-9a-fA-F]{3}){1,2}", color_code)
            if match:
                return match.group(0)
        except Exception as e:
            print(f"[Fallback Triggered] Primary API failed on Color: {mask_sensitive_text(e)}")

    groq_client = get_groq_client()
    if groq_client:
        try:
            response = groq_client.chat.completions.create(
                model=get_groq_model_name(),
                messages=messages,
                max_tokens=1024,
            )
            color_code = (response.choices[0].message.content or "").strip()
            color_code = re.sub(r"<think>.*?</think>", "", color_code, flags=re.DOTALL | re.IGNORECASE)
            match = re.search(r"#(?:[0-9a-fA-F]{3}){1,2}", color_code)
            if match:
                return match.group(0)
        except Exception as e:
            print(f"[Fallback Failed] Groq API error on Color: {mask_sensitive_text(e)}")

    return "#808080"


def check_if_docs_needed(ai_response: str) -> bool:
    """
    استفاده از مدل ساختاریافته TypeSafe Jev 1.13 جهت تشخیص متعادل و دقیق
    لزوم اجرای ساب‌ایجنت جستجوگر مستندات وب.
    """
    creds = resolve_api_credentials()
    api_key = creds["main_api_key"]
    if not api_key:
        return False

    url, router_model = get_router_config()
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        clean_response, _ = parse_generative_ui(ai_response)
    except Exception:
        clean_response = str(ai_response or "")
    text_snippet = clean_response[:1200]

    payload = {
        "model": router_model,
        "state": {"text": text_snippet},
        "questions": {
            "doc_decision": {
                "type": "choice",
                "instructions": [
                    "Should we provide external web documentation links for this AI response?"
                ],
                "criteria": {
                    "yes": "The message introduces a new library, a complex framework architecture, or a major programming concept that requires further external reading.",
                    "no": "The message is mostly conversational, a simple bug fix, basic syntax help, or just a small snippet where external docs are unnecessary.",
                },
            }
        },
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

        print(f"TypeSafe Routing Error: {response.status_code} - {mask_sensitive_text(response.text)}")
        return False
    except Exception as e:
        print(f"TypeSafe Connection Error: {mask_sensitive_text(e)}")
        return False


def fetch_documentation_links(ai_response: str) -> list:
    """
    ساب‌ایجنت محقق:
    متن پاسخ اصلی را می‌خواند، بر اساس لیست سایت‌های معتبر تصمیم می‌گیرد در کدام دامنه(ها) جستجو کند،
    و با استفاده از ابزار جستجو (Function Calling) نتایج واقعی را به صورت یک لیست برمی‌گرداند.
    """
    main_client = get_main_client()
    if not main_client:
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

    if len(clean_response) > 500:
        optimized_text = clean_response[:300] + "\n...[متن میانی حذف شده]...\n" + clean_response[-200:]
    else:
        optimized_text = clean_response

    user_content = f"متن پاسخ تولید شده برای تحلیل:\n{optimized_text}"
    messages = [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content},
    ]

    try:
        response = main_client.chat.completions.create(
            model=get_researcher_model_name(),
            messages=messages,
            tools=[SEARCH_TOOL_SCHEMA],
            tool_choice={"type": "function", "function": {"name": "perform_site_search"}},
            max_tokens=250,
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
                    return perform_site_search(
                        query=query,
                        site_domains=valid_domains,
                        max_results=3,
                    )
    except Exception as e:
        print(f"Sub-Agent Documentation Error: {mask_sensitive_text(e)}")

    return []


__all__ = [
    "_clean_generated_title",
    "generate_chat_title",
    "detect_project_color",
    "check_if_docs_needed",
    "fetch_documentation_links",
    "update_user_memory",
    "evaluate_skill_assessment",
]