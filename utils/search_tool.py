"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/search_tool.py)

ابزار جستجوی وب برای ساب‌ایجنت محقق (RAG).
معماری ۴ لایه‌ای ضدقطعی (Anti-Freeze 4-Layer Hybrid):
۱. لایه اول: جستجوی اولیه با Tavily API (سریع و دقیق برای AI)
۲. لایه دوم: جستجوی جایگزین با Serper.dev API (پایدار بر پایه موتور گوگل)
۳. لایه سوم: جستجوی پشتیبان با DDGS (استفاده از متدهای بومی html برای عبور از ضدربات)
۴. لایه چهارم: جستجوی موازی SearxNG (استفاده از curl_cffi برای جعل TLS و BeautifulSoup برای استخراج HTML)

* قابلیت جدید: پشتیبانی از جستجوی همزمان/ترتیبی در چندین دامنه دلخواه به صورت آرایه.
* کنترل سراسری: محدود کردن خروجی نهایی به حداکثر ۵ لینک با مکانیزم خروج زودهنگام (Early Exit).
"""

import os
import json
import requests
import concurrent.futures
from urllib.parse import urlparse

from core import config

# ایمپورت ایمن برای ابزار پشتیبان (لایه ۳)
try:
    from ddgs import DDGS
    _has_ddgs = True
except ImportError:
    _has_ddgs = False

# ایمپورت ایمن برای لایه چهارم (جعل TLS و استخراج HTML)
try:
    from curl_cffi import requests as curl_requests
    from bs4 import BeautifulSoup
    _has_curl_bs4 = True
except ImportError:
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


def load_approved_sites() -> list:
    """بارگذاری لیست دامنه‌های معتبر برای جستجو از فایل data/site.txt (با پشتیبانی از JSON و لیست پیش‌فرض)."""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(current_dir)
    site_txt_path = os.path.join(project_root, "data", "site.txt")
    json_path = os.path.join(project_root, "data", "approved_sites.json")
    
    default_sites = [
        "stackoverflow.com",
        "github.com",
        "docs.python.org",
        "developer.mozilla.org",
        "geeksforgeeks.org",
        "w3schools.com"
    ]
    
    # ۱. اولویت اول: خواندن از فایل متنی data/site.txt و پاکسازی آدرس‌ها
    try:
        if os.path.exists(site_txt_path):
            sites = []
            with open(site_txt_path, "r", encoding="utf-8") as f:
                for line in f:
                    domain = _extract_clean_domain(line)
                    if domain and domain not in sites:
                        sites.append(domain)
            if sites:
                return sites
    except Exception:
        pass

    # ۲. اولویت دوم (پشتیبانی سازگار): خواندن از approved_sites.json در صورت وجود
    try:
        if os.path.exists(json_path):
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                raw_list = data.get("sites", [])
                sites = [_extract_clean_domain(s) for s in raw_list if _extract_clean_domain(s)]
                if sites:
                    return sites
    except Exception:
        pass
        
    return default_sites


# ساختار استاندارد ابزار (Function Calling Schema) - ارتقا یافته برای پشتیبانی از لیست دامنه‌ها
SEARCH_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "perform_site_search",
        "description": "جستجوی عبارت در یک یا چند سایت خاص برای یافتن مستندات دقیق",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "عبارت کلیدی کوتاه برای جستجو (به زبان انگلیسی)"
                },
                "site_domains": {
                    "type": "array",
                    "items": {
                        "type": "string"
                    },
                    "description": "لیست دامنه‌های سایت‌های هدف برای جستجو (مثلاً ['stackoverflow.com', 'github.com', 'docs.python.org'])"
                }
            },
            "required": ["query", "site_domains"]
        }
    }
}


def _tavily_search(query: str, site_domain: str, max_results: int) -> list:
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
        "max_results": max_results
    }
    
    response = requests.post(url, json=payload, timeout=5.0)
    response.raise_for_status()
    
    data = response.json()
    results = []
    
    for res in data.get("results", []):
        results.append({
            "title": res.get("title", "بدون عنوان"),
            "href": res.get("url", "#"),
            "body": res.get("content", "")[:150] + "...",
            "source_domain": site_domain
        })
        
    return results


def _serper_search(query: str, site_domain: str, max_results: int) -> list:
    """لایه دوم: جستجو از طریق سرور پایدار Serper.dev بر پایه گوگل"""
    api_key = getattr(config, "SERPER_API_KEY", "")
    
    if not api_key or api_key == "YOUR_SERPER_API_KEY_HERE":
        raise ValueError("کلید API مربوط به Serper.dev تنظیم نشده است.")

    url = "https://google.serper.dev/search"
    payload = json.dumps({
        "q": f"{query} site:{site_domain}",
        "num": max_results
    })
    headers = {
        'X-API-KEY': api_key,
        'Content-Type': 'application/json'
    }

    response = requests.post(url, headers=headers, data=payload, timeout=5.0)
    response.raise_for_status()
    
    data = response.json()
    results = []
    
    organic_results = data.get("organic", [])
    for res in organic_results[:max_results]:
        results.append({
            "title": res.get("title", "بدون عنوان"),
            "href": res.get("link", "#"),
            "body": res.get("snippet", "")[:150] + "...",
            "source_domain": site_domain
        })
        
    return results


def _ddgs_search_sync(query: str, site_domain: str, max_results: int) -> list:
    """هسته لایه سوم: جستجو در DuckDuckGo مجهز به سیستم تغییر بک‌اند بومی"""
    if not _has_ddgs:
        return []

    try:
        with DDGS() as ddgs:
            search_query = f"{query} site:{site_domain}"
            ddgs_results = list(ddgs.text(search_query, max_results=max_results))
            
            if not ddgs_results:
                ddgs_results = list(ddgs.text(query, max_results=max_results))
                
            results = []
            for res in ddgs_results:
                results.append({
                    "title": res.get("title", "بدون عنوان"),
                    "href": res.get("href", "#"),
                    "body": res.get("body", "")[:150] + "...",
                    "source_domain": site_domain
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
                        "source_domain": site_domain
                    })
                return results
        except Exception as html_err:
            print(f"[Search Engine] DDGS HTML backend also failed: {html_err}")
            return []


def _ddgs_search_async(query: str, site_domain: str, max_results: int) -> list:
    """اجرای لایه سوم در یک رشته مجزا (Thread) با قطع‌کننده ۶ ثانیه‌ای"""
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(_ddgs_search_sync, query, site_domain, max_results)
        try:
            return future.result(timeout=6.0)
        except concurrent.futures.TimeoutError:
            print("[Search Engine] DDGS timeout! Dropping request to save UI performance.")
            return []
        except Exception as e:
            print(f"[Search Engine] DDGS fallback failed: {e}")
            return []


def _parse_searxng_html(html_text: str, site_domain: str, max_results: int) -> list:
    """تابع کمکی برای استخراج لینک‌ها و توضیحات از کدهای HTML سرور SearxNG"""
    soup = BeautifulSoup(html_text, 'html.parser')
    parsed_results = []
    
    for el in soup.find_all(['article', 'div'], class_='result'):
        header = el.find(['h4', 'h3'])
        if not header:
            continue
            
        a_tag = header.find('a')
        if not a_tag:
            continue
            
        title = a_tag.get_text(strip=True)
        href = a_tag.get('href', '#')
        
        content_tag = el.find('p', class_='content')
        body = content_tag.get_text(strip=True) if content_tag else ""
        
        parsed_results.append({
            "title": title,
            "href": href,
            "body": body[:150] + "...",
            "source_domain": site_domain
        })
        
        if len(parsed_results) >= max_results:
            break
            
    return parsed_results


def _fetch_single_searxng(instance: str, query: str, site_domain: str, max_results: int) -> list:
    """تابع کمکی برای ارسال درخواست با جعل TLS مرورگر کروم واقعی و استخراج HTML"""
    if not _has_curl_bs4:
        return []
        
    url = f"{instance.rstrip('/')}/search"
    search_query = f"{query} site:{site_domain}"
    
    try:
        response = curl_requests.get(
            url, 
            params={"q": search_query}, 
            impersonate="chrome120", 
            timeout=7.0
        )
        
        if response.status_code == 200:
            results = _parse_searxng_html(response.text, site_domain, max_results)
            
            if not results:
                response = curl_requests.get(
                    url, 
                    params={"q": query}, 
                    impersonate="chrome120", 
                    timeout=7.0
                )
                if response.status_code == 200:
                    results = _parse_searxng_html(response.text, site_domain, max_results)
                    
            return results
        else:
            print(f"[Search Engine] SearxNG instance {instance} invalid response: Status {response.status_code}")
                
    except Exception as e:
        print(f"[Search Engine] SearxNG instance {instance} internal error: {e}")
        
    return []


def _searxng_search_parallel(query: str, site_domain: str, max_results: int) -> list:
    """لایه چهارم: اجرای موازی روی سرورهای باثبات با مکانیزم Web Scraping و جعل مرورگر"""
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
        "https://searx.dresden.network/"
    ]
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(instances)) as executor:
        future_to_instance = {
            executor.submit(_fetch_single_searxng, inst, query, site_domain, max_results): inst
            for inst in instances
        }
        
        for future in concurrent.futures.as_completed(future_to_instance):
            inst = future_to_instance[future]
            try:
                result = future.result()
                if result:
                    print(f"[Search Engine] SearxNG parallel success with instance: {inst}")
                    return result
            except Exception as e:
                print(f"[Search Engine] SearxNG instance {inst} parallel error: {e}")
                
    return []


def _search_single_domain(query: str, site_domain: str, max_results: int = 3) -> list:
    """
    روتر جستجوی ۴ لایه‌ای (آبشاری) برای یک دامنه مشخص:
    """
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


def perform_site_search(query: str, site_domains: list = None, site_domain: str = None, max_results: int = 3) -> list:
    """
    دریافت لیست دامنه‌ها از هوش مصنوعی، اجرای جستجو برای تک‌تک آن‌ها و تجمیع نتایج.
    محدودیت سراسری: حداکثر ۵ نتیجه کلی (لینک) برای حفظ عملکرد و جلوگیری از شلوغی رابط کاربری.
    """
    domains_to_search = []
    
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
        
    all_combined_results = []
    MAX_TOTAL_RESULTS = 5  # سقف نهایی تعداد لینک‌ها
    
    # جستجو در دامنه‌ها به صورت ترتیبی انجام می‌شود تا از خطای 429 به دلیل ترافیک سنگین
    # در لایه‌های پایین‌تر جلوگیری شود.
    for domain in domains_to_search:
        print(f"\n[Search Engine] === Aggregator: Searching in {domain} ===")
        
        # برای ایجاد تنوع، هر دامنه می‌تواند حداکثر ۳ نتیجه بدهد.
        domain_results = _search_single_domain(query, domain, max_results=max_results)
        all_combined_results.extend(domain_results)
        
        # خروج زودهنگام: اگر تعداد نتایج تجمیع‌شده به مرز ۵ رسید یا عبور کرد، حلقه را بشکن
        if len(all_combined_results) >= MAX_TOTAL_RESULTS:
            print(f"[Search Engine] Reached global limit of {MAX_TOTAL_RESULTS} results. Stopping early.")
            break
            
    # در گام آخر، لیست را دقیقاً روی سقف تنظیم شده (۵ عدد) برش می‌زنیم
    final_results = all_combined_results[:MAX_TOTAL_RESULTS]
    print(f"[Search Engine] Total aggregated results finalized: {len(final_results)}")
    
    return final_results