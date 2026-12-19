"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/search_tool.py)

ابزار جستجوی وب برای ساب‌ایجنت محقق (RAG) — کاملاً مستقل از PySide6 و لایه UI.
معماری ۴ لایه‌ای ضدقطعی (Anti-Freeze 4-Layer Hybrid):
۱. لایه اول: جستجوی اولیه با Tavily API (سریع و دقیق برای AI)
۲. لایه دوم: جستجوی جایگزین با Serper.dev API (پایدار بر پایه موتور گوگل)
۳. لایه سوم: جستجوی پشتیبان با DDGS در ترد `daemon=True` با تایم‌اوت ۶ ثانیه‌ای بدون مسدود کردن خروج برنامه
۴. لایه چهارم: جستجوی موازی SearxNG با تردهای `daemon=True`، خروج زودهنگام واقعی (Early Exit) و تایم‌اوت سراسری ۸ ثانیه‌ای

* پشتیبانی از جستجوی ترتیبی در چندین دامنه دلخواه به صورت آرایه یا رشته.
* کنترل سراسری: محدود کردن خروجی نهایی به حداکثر ۵ لینک با مکانیزم خروج زودهنگام.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urlparse

import requests

from core import config

# ایمپورت ایمن برای ابزار پشتیبان (لایه ۳)
try:
    from ddgs import DDGS
    _has_ddgs = True
except ImportError:
    DDGS = None  # type: ignore[assignment, misc]
    _has_ddgs = False

# ایمپورت ایمن برای لایه چهارم (جعل TLS و استخراج HTML)
try:
    from bs4 import BeautifulSoup
    from curl_cffi import requests as curl_requests
    _has_curl_bs4 = True
except ImportError:
    curl_requests = None  # type: ignore[assignment]
    BeautifulSoup = None  # type: ignore[assignment, misc]
    _has_curl_bs4 = False


def _extract_clean_domain(raw_entry: str) -> str:
    """تبدیل آدرس کامل وب (مثلاً https://stackoverflow.com/) به نام دامنه خالص."""
    entry = raw_entry.strip()
    if not entry:
        return ""
    if "://" in entry:
        parsed = urlparse(entry)
        domain = parsed.netloc
    else:
        domain = entry.split("/")[0]
    if domain.startswith("www."):
        domain = domain[4:]
    return domain.strip().lower()


def _resolve_data_file_candidates(filename: str) -> List[str]:
    """فهرست مسیرهای مجاز برای فایل‌های پوشه data/ در هر دو حالت سورس و PyInstaller."""
    candidates: List[str] = []
    if getattr(sys, "frozen", False):
        exe_root = os.path.dirname(os.path.abspath(sys.executable))
        candidates.append(os.path.join(exe_root, "data", filename))
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = os.path.join(str(meipass), "data", filename)
            if bundled not in candidates:
                candidates.append(bundled)
    else:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        project_root = os.path.dirname(current_dir)
        candidates.append(os.path.join(project_root, "data", filename))
    return candidates


def load_approved_sites() -> List[str]:
    """بارگذاری لیست دامنه‌های معتبر برای جستجو از فایل data/site.txt (با پشتیبانی از JSON و لیست پیش‌فرض)."""
    default_sites = [
        "stackoverflow.com",
        "github.com",
        "docs.python.org",
        "developer.mozilla.org",
        "geeksforgeeks.org",
        "w3schools.com",
    ]

    # ۱. اولویت اول: خواندن از فایل متنی data/site.txt و پاکسازی آدرس‌ها
    for site_txt_path in _resolve_data_file_candidates("site.txt"):
        try:
            if os.path.isfile(site_txt_path):
                sites: List[str] = []
                with open(site_txt_path, "r", encoding="utf-8") as f:
                    for line in f:
                        domain = _extract_clean_domain(line)
                        if domain and domain not in sites:
                            sites.append(domain)
                if sites:
                    return sites
        except Exception:
            continue

    # ۲. اولویت دوم (پشتیبانی سازگار): خواندن از approved_sites.json در صورت وجود
    for json_path in _resolve_data_file_candidates("approved_sites.json"):
        try:
            if os.path.isfile(json_path):
                with open(json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    raw_list = data.get("sites", [])
                    sites = [_extract_clean_domain(s) for s in raw_list if _extract_clean_domain(s)]
                    if sites:
                        return sites
        except Exception:
            continue

    return default_sites


# ساختار استاندارد ابزار (Function Calling Schema) - ارتقا یافته برای پشتیبانی از لیست دامنه‌ها
SEARCH_TOOL_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "perform_site_search",
        "description": "جستجوی عبارت در یک یا چند سایت خاص برای یافتن مستندات دقیق",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "عبارت کلیدی کوتاه برای جستجو (به زبان انگلیسی)",
                },
                "site_domains": {
                    "type": "array",
                    "items": {
                        "type": "string",
                    },
                    "description": "لیست دامنه‌های سایت‌های هدف برای جستجو (مثلاً ['stackoverflow.com', 'github.com', 'docs.python.org'])",
                },
            },
            "required": ["query", "site_domains"],
        },
    },
}


def _tavily_search(query: str, site_domain: str, max_results: int) -> List[Dict[str, Any]]:
    """لایه اول: جستجو از طریق سرور پایدار Tavily"""
    api_key = getattr(config, "TAVILY_API_KEY", "")

    if not api_key or api_key == "YOUR_TAVILY_API_KEY_HERE":
        raise ValueError("کلید API مربوط به Tavily تنظیم نشده است.")

    url = "https://api.tavily.com/search"
    payload = {
        "api_key": api_key,
        "query": f"{query} site:{site_domain}",
        "search_depth": "basic",
        "include_answer": False,
        "max_results": max_results,
    }

    response = requests.post(url, json=payload, timeout=5.0)
    response.raise_for_status()

    data = response.json()
    results: List[Dict[str, Any]] = []

    for res in data.get("results", []):
        results.append({
            "title": res.get("title", "بدون عنوان"),
            "href": res.get("url", "#"),
            "body": res.get("content", "")[:150] + "...",
            "source_domain": site_domain,
        })

    return results


def _serper_search(query: str, site_domain: str, max_results: int) -> List[Dict[str, Any]]:
    """لایه دوم: جستجو از طریق سرور پایدار Serper.dev بر پایه گوگل"""
    api_key = getattr(config, "SERPER_API_KEY", "")

    if not api_key or api_key == "YOUR_SERPER_API_KEY_HERE":
        raise ValueError("کلید API مربوط به Serper.dev تنظیم نشده است.")

    url = "https://google.serper.dev/search"
    payload = json.dumps({
        "q": f"{query} site:{site_domain}",
        "num": max_results,
    })
    headers = {
        "X-API-KEY": api_key,
        "Content-Type": "application/json",
    }

    response = requests.post(url, headers=headers, data=payload, timeout=5.0)
    response.raise_for_status()

    data = response.json()
    results: List[Dict[str, Any]] = []

    organic_results = data.get("organic", [])
    for res in organic_results[:max_results]:
        results.append({
            "title": res.get("title", "بدون عنوان"),
            "href": res.get("link", "#"),
            "body": res.get("snippet", "")[:150] + "...",
            "source_domain": site_domain,
        })

    return results


def _ddgs_search_sync(query: str, site_domain: str, max_results: int) -> List[Dict[str, Any]]:
    """هسته لایه سوم: جستجو در DuckDuckGo مجهز به سیستم تغییر بک‌اند بومی"""
    if not _has_ddgs or DDGS is None:
        return []

    try:
        with DDGS() as ddgs:
            search_query = f"{query} site:{site_domain}"
            ddgs_results = list(ddgs.text(search_query, max_results=max_results))

            if not ddgs_results:
                ddgs_results = list(ddgs.text(query, max_results=max_results))

            results: List[Dict[str, Any]] = []
            for res in ddgs_results:
                results.append({
                    "title": res.get("title", "بدون عنوان"),
                    "href": res.get("href", "#"),
                    "body": res.get("body", "")[:150] + "...",
                    "source_domain": site_domain,
                })
            return results

    except Exception as e:
        print(f"[Search Engine] DDGS default API backend blocked ({e}), switching to HTML backend...")
        try:
            with DDGS() as ddgs:
                search_query = f"{query} site:{site_domain}"
                ddgs_results = list(ddgs.text(search_query, backend="html", max_results=max_results))

                if not ddgs_results:
                    ddgs_results = list(ddgs.text(query, backend="html", max_results=max_results))

                results = []
                for res in ddgs_results:
                    results.append({
                        "title": res.get("title", "بدون عنوان"),
                        "href": res.get("href", "#"),
                        "body": res.get("body", "")[:150] + "...",
                        "source_domain": site_domain,
                    })
                return results
        except Exception as html_err:
            print(f"[Search Engine] DDGS HTML backend also failed: {html_err}")
            return []


def _ddgs_search_async(query: str, site_domain: str, max_results: int) -> List[Dict[str, Any]]:
    """اجرای لایه سوم در یک ترد daemon با تایم‌اوت ۶ ثانیه‌ای بدون مسدود کردن خروج برنامه."""
    result_holder: List[List[Dict[str, Any]]] = []
    done_event = threading.Event()

    def _worker() -> None:
        try:
            res = _ddgs_search_sync(query, site_domain, max_results)
            result_holder.append(res)
        except Exception as exc:
            print(f"[Search Engine] DDGS fallback failed: {exc}")
        finally:
            done_event.set()

    t = threading.Thread(target=_worker, name="ccr-ddgs-search", daemon=True)
    t.start()

    if not done_event.wait(timeout=6.0):
        print("[Search Engine] DDGS timeout! Dropping request to save UI performance.")
        return []

    return result_holder[0] if result_holder else []


def _parse_searxng_html(html_text: str, site_domain: str, max_results: int) -> List[Dict[str, Any]]:
    """تابع کمکی برای استخراج لینک‌ها و توضیحات از کدهای HTML سرور SearxNG"""
    if not _has_curl_bs4 or BeautifulSoup is None:
        return []

    soup = BeautifulSoup(html_text, "html.parser")
    parsed_results: List[Dict[str, Any]] = []

    for el in soup.find_all(["article", "div"], class_="result"):
        header = el.find(["h4", "h3"])
        if not header:
            continue

        a_tag = header.find("a")
        if not a_tag:
            continue

        title = a_tag.get_text(strip=True)
        raw_href = a_tag.get("href")
        href = str(raw_href) if raw_href else "#"

        content_tag = el.find("p", class_="content")
        body = content_tag.get_text(strip=True) if content_tag else ""

        parsed_results.append({
            "title": title,
            "href": href,
            "body": body[:150] + "...",
            "source_domain": site_domain,
        })

        if len(parsed_results) >= max_results:
            break

    return parsed_results


def _fetch_single_searxng(
    instance: str,
    query: str,
    site_domain: str,
    max_results: int,
    stop_event: Optional[threading.Event] = None,
) -> List[Dict[str, Any]]:
    """تابع کمکی برای ارسال درخواست با جعل TLS مرورگر کروم واقعی و استخراج HTML"""
    if not _has_curl_bs4 or curl_requests is None:
        return []

    if stop_event is not None and stop_event.is_set():
        return []

    url = f"{instance.rstrip('/')}/search"
    search_query = f"{query} site:{site_domain}"

    try:
        response = curl_requests.get(
            url,
            params={"q": search_query},
            impersonate="chrome120",
            timeout=7.0,
        )

        if response.status_code == 200:
            results = _parse_searxng_html(response.text, site_domain, max_results)

            if not results and (stop_event is None or not stop_event.is_set()):
                response = curl_requests.get(
                    url,
                    params={"q": query},
                    impersonate="chrome120",
                    timeout=7.0,
                )
                if response.status_code == 200:
                    results = _parse_searxng_html(response.text, site_domain, max_results)

            return results
        else:
            print(f"[Search Engine] SearxNG instance {instance} invalid response: Status {response.status_code}")

    except Exception as e:
        print(f"[Search Engine] SearxNG instance {instance} internal error: {e}")

    return []


def _searxng_search_parallel(query: str, site_domain: str, max_results: int) -> List[Dict[str, Any]]:
    """لایه چهارم: اجرای موازی با تردهای daemon روی سرورهای SearxNG همراه با خروج زودهنگام واقعی."""
    if not _has_curl_bs4:
        print("[Search Engine] SearxNG layer skipped. Libraries 'curl_cffi' or 'beautifulsoup4' are missing.")
        return []

    instances = [
        "https://searx.linxx.net/",
        "https://searx.oloke.xyz/",
        "https://searxng.website/",
        "https://etsi.me/",
        "https://paulgo.io/",
        "https://search.yuri.llc/",
        "https://search.hbubli.cc/",
        "https://search.pi.vps.pw/",
        "https://searx.mbuf.net/",
        "https://searx.dresden.network/",
    ]

    result_queue: "queue.Queue[tuple[str, List[Dict[str, Any]]]]" = queue.Queue()
    stop_event = threading.Event()

    def _worker(inst: str) -> None:
        res: List[Dict[str, Any]] = []
        try:
            if not stop_event.is_set():
                res = _fetch_single_searxng(inst, query, site_domain, max_results, stop_event=stop_event)
        except Exception as exc:
            print(f"[Search Engine] SearxNG instance {inst} parallel error: {exc}")
        finally:
            result_queue.put((inst, res))

    for idx, inst in enumerate(instances):
        t = threading.Thread(
            target=_worker,
            args=(inst,),
            name=f"ccr-searxng-{idx}",
            daemon=True,
        )
        t.start()

    deadline = time.monotonic() + 8.0
    completed = 0
    total = len(instances)

    try:
        while completed < total:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print("[Search Engine] SearxNG parallel search timed out after 8.0s.")
                break
            try:
                inst, res = result_queue.get(timeout=remaining)
            except queue.Empty:
                print("[Search Engine] SearxNG parallel search timed out after 8.0s.")
                break
            completed += 1
            if res:
                print(f"[Search Engine] SearxNG parallel success with instance: {inst}")
                return res
    finally:
        stop_event.set()

    return []


def _search_single_domain(query: str, site_domain: str, max_results: int = 3) -> List[Dict[str, Any]]:
    """روتر جستجوی ۴ لایه‌ای (آبشاری) برای یک دامنه مشخص"""
    # ------------------ تلاش اول: Tavily ------------------
    try:
        results = _tavily_search(query, site_domain, max_results)
        if results:
            return results
    except Exception as e:
        print(f"[Search Engine] Tavily API skip/error for {site_domain}: {e}")

    # ------------------ تلاش دوم: Serper.dev ------------------
    try:
        print(f"[Search Engine] Activating Layer 2 fallback (Serper) for {site_domain}...")
        results = _serper_search(query, site_domain, max_results)
        if results:
            return results
    except Exception as e:
        print(f"[Search Engine] Serper API skip/error for {site_domain}: {e}")

    # ------------------ تلاش سوم: DDGS Parallel ------------------
    print(f"[Search Engine] Activating Layer 3 fallback (DDGS) for {site_domain}...")
    results = _ddgs_search_async(query, site_domain, max_results)
    if results:
        return results

    # ------------------ تلاش چهارم: SearxNG ------------------
    print(f"[Search Engine] Activating Layer 4 fallback (SearxNG Parallel) for {site_domain}...")
    results = _searxng_search_parallel(query, site_domain, max_results)

    return results


def perform_site_search(
    query: str,
    site_domains: Optional[Union[List[str], str]] = None,
    site_domain: Optional[str] = None,
    max_results: int = 3,
) -> List[Dict[str, Any]]:
    """
    دریافت لیست دامنه‌ها از هوش مصنوعی، اجرای جستجو برای تک‌تک آن‌ها و تجمیع نتایج.
    محدودیت سراسری: حداکثر ۵ نتیجه کلی (لینک) برای حفظ عملکرد و جلوگیری از شلوغی رابط کاربری.
    """
    domains_to_search: List[str] = []

    # مدیریت پشتیبانی از هر دو فرمت ارسال آرایه (جدید) و رشته تکی (قدیمی)
    if isinstance(site_domains, list):
        for d in site_domains:
            clean_d = _extract_clean_domain(str(d))
            if clean_d and clean_d not in domains_to_search:
                domains_to_search.append(clean_d)
    elif isinstance(site_domains, str):
        clean_d = _extract_clean_domain(site_domains)
        if clean_d:
            domains_to_search.append(clean_d)

    if isinstance(site_domain, str):
        clean_d = _extract_clean_domain(site_domain)
        if clean_d and clean_d not in domains_to_search:
            domains_to_search.append(clean_d)

    # دامنه پیش‌فرض در صورت خالی بودن
    if not domains_to_search:
        domains_to_search = load_approved_sites()[:3]

    all_combined_results: List[Dict[str, Any]] = []
    MAX_TOTAL_RESULTS = 5  # سقف نهایی تعداد لینک‌ها

    for domain in domains_to_search:
        print(f"\n[Search Engine] === Aggregator: Searching in {domain} ===")

        domain_results = _search_single_domain(query, domain, max_results=max_results)
        all_combined_results.extend(domain_results)

        if len(all_combined_results) >= MAX_TOTAL_RESULTS:
            print(f"[Search Engine] Reached global limit of {MAX_TOTAL_RESULTS} results. Stopping early.")
            break

    final_results = all_combined_results[:MAX_TOTAL_RESULTS]
    print(f"[Search Engine] Total aggregated results finalized: {len(final_results)}")

    return final_results