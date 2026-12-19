"""
لایه مدیریت داده‌ها (Data Layer) - زیرساخت اتصال SQLite (مسیر: data/repositories/connection.py)

مسئولیت‌ها:
۱. تعیین مسیر مطلق پایگاه داده (`DB_FILE` / `DB_PATH`) بدون وابستگی به دایرکتوری جاری (cwd)
   و پشتیبانی از تغییر پویای مسیر دیتابیس در تست‌ها.
۲. مدیریت ایمن و ردیابی‌شده اتصالات SQLite (`_ManagedConnection` و `get_connection`) همراه با
   ثبت تابع سفارشی `ccr_norm` برای نرمال‌سازی دقیق متون فارسی/عربی و انگلیسی در کوئری‌ها.
۳. آماده‌سازی قطعی دیتابیس پیش از پشتیبان‌گیری و به‌روزرسانی آفلاین (`prepare_for_update`)
   شامل بستن تمام کانکشن‌های باز، اجرای `PRAGMA wal_checkpoint(TRUNCATE)` و آزادسازی قفل فایل در ویندوز.
"""

from __future__ import annotations

import gc
import os
import sqlite3
import sys
import threading
import weakref
from typing import Any, Dict, List, Optional, Tuple


# ===================================================================
# ۱. تعریف مسیرهای مطلق لایه داده و ثابت‌های ردیابی اتصال
# ===================================================================

# پوشه data/ (والد پوشه repositories/) و پوشه ریشه پروژه
DATA_DIR: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CURRENT_DIR: str = DATA_DIR
PROJECT_ROOT: str = os.path.dirname(DATA_DIR)

# مسیر پیش‌فرض فایل دیتابیس SQLite درون پوشه data/
_DEFAULT_DB_FILE: str = os.path.join(DATA_DIR, "chat_history.db")
DB_FILE: str = _DEFAULT_DB_FILE
DB_PATH: str = DB_FILE

# قفل ترد و رجیستری سبک (WeakSet) جهت نگهداری کانکشن‌های باز بدون نشت حافظه
_CONN_LOCK = threading.RLock()
_OPEN_CONNECTIONS: "weakref.WeakSet[_ManagedConnection]" = weakref.WeakSet()

# جدول نرمال‌سازی کاراکترهای فارسی/عربی برای تابع سفارشی ccr_norm در SQLite و موتور جستجو
_SEARCH_CHAR_NORM_MAP: Dict[str, str] = {
    "ي": "ی",
    "ى": "ی",
    "ئ": "ی",
    "ك": "ک",
    "ة": "ه",
    "ۀ": "ه",
    "\u200c": " ",  # یکپارچه‌سازی نیم‌فاصله جهت تطابق انعطاف‌پذیر در جستجوی فارسی
}


# ===================================================================
# ۲. توابع نرمال‌سازی متن فارسی/انگلیسی (مشترک میان SQLite و search_repo)
# ===================================================================

def _normalize_search_text_with_map(text: Any) -> Tuple[str, List[int]]:
    """
    نرمال‌سازی متن فارسی/انگلیسی همراه با نگاشت دقیق هر کاراکتر نرمال‌شده به اندیس کاراکتر اصلی:
    - یکسان‌سازی حروف عربی/فارسی (`ي`/`ى`/`ئ` -> `ی`، `ك` -> `ک`، `ة`/`ۀ` -> `ه`).
    - یکپارچه‌سازی فاصله‌های تکراری و نیم‌فاصله‌ها به تک‌فاصله.
    - کوچک‌سازی حروف انگلیسی با `.casefold()` جهت جستجوی غیرحساس به حروف بزرگ و کوچک.
    """
    if text is None:
        return "", []

    raw = str(text)
    norm_chars: List[str] = []
    index_map: List[int] = []
    prev_was_space = False

    for orig_idx, ch in enumerate(raw):
        mapped = _SEARCH_CHAR_NORM_MAP.get(ch, ch)
        if mapped.isspace():
            if not prev_was_space:
                norm_chars.append(" ")
                index_map.append(orig_idx)
                prev_was_space = True
            continue

        prev_was_space = False
        for folded_ch in mapped.casefold():
            norm_chars.append(folded_ch)
            index_map.append(orig_idx)

    return "".join(norm_chars), index_map


def _normalize_search_text(text: Any) -> str:
    """
    تابع نرمال‌سازی متون فارسی و انگلیسی جهت استفاده در جستجو و ثبت به‌عنوان تابع سفارشی
    `ccr_norm` روی اتصالات SQLite.
    """
    norm_str, _ = _normalize_search_text_with_map(text)
    return norm_str.strip()


# نام عمومی معادل برای استفاده خوانا در سایر ریپازیتوری‌ها
normalize_search_text = _normalize_search_text


# ===================================================================
# ۳. مدیریت اتصال SQLite و آماده‌سازی ایمن برای آپدیت آفلاین
# ===================================================================

class _ManagedConnection(sqlite3.Connection):
    """
    زیرکلاس سبک `sqlite3.Connection` با پشتیبانی کامل از weakref در تمام نسخه‌های پایتون
    جهت ردیابی و بستن بدون نشت حافظه کانکشن‌های فعال هنگام `prepare_for_update()`.
    """
    pass


def get_db_path() -> str:
    """
    بازگرداندن مسیر فعال فایل دیتابیس SQLite با پشتیبانی از تغییر پویای `DB_FILE` در تست‌ها
    (بدون ایجاد هیچ‌گونه وابستگی ایمپورتی به `data.storage`).
    """
    if DB_FILE != _DEFAULT_DB_FILE:
        return DB_FILE

    # پشتیبانی ایمن از monkeypatch احتمالی روی data.storage.DB_FILE در تست‌های خودکار
    storage_mod = sys.modules.get("data.storage")
    if storage_mod is not None:
        patched = getattr(storage_mod, "DB_FILE", None)
        if isinstance(patched, str) and patched and patched != _DEFAULT_DB_FILE:
            return patched

    return DB_FILE


def set_db_path(db_path: str) -> None:
    """تنظیم پویا و همگام مسیر فایل دیتابیس SQLite (مفید در تست‌های ایزوله)."""
    global DB_FILE, DB_PATH
    cleaned = str(db_path or _DEFAULT_DB_FILE).strip() or _DEFAULT_DB_FILE
    DB_FILE = cleaned
    DB_PATH = cleaned


def get_connection() -> _ManagedConnection:
    """
    ایجاد و بازگرداندن اتصال به دیتابیس همراه با `row_factory = sqlite3.Row`،
    `timeout` ایمن در برابر دسترسی هم‌زمان تردها، ثبت تابع سفارشی `ccr_norm`
    و ثبت سبک اتصال جهت آزادسازی قطعی در زمان آپدیت آفلاین.
    """
    target_db = get_db_path()
    conn = sqlite3.connect(target_db, timeout=15.0, factory=_ManagedConnection)
    conn.row_factory = sqlite3.Row
    try:
        conn.create_function("ccr_norm", 1, _normalize_search_text)
    except sqlite3.Error:
        pass
    with _CONN_LOCK:
        try:
            _OPEN_CONNECTIONS.add(conn)
        except TypeError:
            pass
    return conn


# نام داخلی سازگار با کدهای قبلی
_get_connection = get_connection


def prepare_for_update() -> None:
    """
    آماده‌سازی قطعی پایگاه داده SQLite پیش از پشتیبان‌گیری و خروج برای نصب نسخه جدید:
    ۱. تمام کانکشن‌های ردیابی‌شده باز را commit و close کرده و از رجیستری آزاد می‌کند.
    ۲. در صورت وجود فایل دیتابیس، دستور `PRAGMA wal_checkpoint(TRUNCATE);` را داخل
       `try/except` اجرا می‌کند تا تمامی پیام‌ها و تراکنش‌های معلق از فایل `-wal` به داخل
       فایل اصلی `chat_history.db` منتقل و فایل‌های جانبی تخلیه شوند.
    ۳. کانکشن موقت را بلافاصله commit و close کرده و با `gc.collect()` اطمینان می‌دهد
       هیچ قفل فایلی روی دیتابیس در سیستم‌عامل ویندوز باقی نماند.
    """
    with _CONN_LOCK:
        active_conns = list(_OPEN_CONNECTIONS)
        _OPEN_CONNECTIONS.clear()

    for conn in active_conns:
        try:
            if getattr(conn, "in_transaction", False):
                conn.commit()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

    target_db = get_db_path()
    if os.path.exists(target_db):
        flush_conn: Optional[sqlite3.Connection] = None
        try:
            flush_conn = sqlite3.connect(target_db, timeout=5.0)
            try:
                flush_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except sqlite3.Error:
                pass
            try:
                flush_conn.commit()
            except sqlite3.Error:
                pass
        except sqlite3.Error:
            pass
        finally:
            if flush_conn is not None:
                try:
                    flush_conn.close()
                except Exception:
                    pass
                flush_conn = None

    # آزادسازی فوری هر رفرنس باقی‌مانده C-level برای رفع قطعی File Lock در ویندوز
    gc.collect()


__all__ = [
    "DATA_DIR",
    "CURRENT_DIR",
    "PROJECT_ROOT",
    "DB_FILE",
    "DB_PATH",
    "_CONN_LOCK",
    "_OPEN_CONNECTIONS",
    "_SEARCH_CHAR_NORM_MAP",
    "_ManagedConnection",
    "_normalize_search_text_with_map",
    "_normalize_search_text",
    "normalize_search_text",
    "get_db_path",
    "set_db_path",
    "get_connection",
    "_get_connection",
    "prepare_for_update",
]