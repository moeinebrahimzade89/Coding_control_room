"""
لایه مدیریت داده‌ها (Data Layer) - معماری لایه‌بندی شده (مسیر: data/storage.py)

ذخیره‌سازی تاریخچه گفتگوها، وضعیت تعاملی پیام‌ها (Generative UI State)، متادیتای سبک فایل‌های پیوست (Multimodal Attachments)،
پروفایل مهارتی ۵ سطحی تجمیعی کاربر حاصل از آزمون هوشمند تعیین سطح (Cumulative Skill Assessment Profile با منطق ادغام نوبت‌های مختلف)،
ماندگاری کلید کنترل ارسال نتایج آزمون در چت (use_skill_profile_in_chat)،
زیرساخت حافظه بلندمدت میان‌چتی (Cross-Chat Memory: user_memory_summary, memory_enabled, last_memory_msg_id, use_memory)،
پشتیبانی از پین کردن گفتگوها (Pin / Unpin Chats: is_pinned, pinned_at, set_chat_pinned, toggle_chat_pin)،
موتور جستجوی پیشرفته و فیلتردار گفتگوها (Advanced Search: _normalize_search_text, search_chats, get_search_filter_options)،
پشتیبانی از ویرایش پیام کاربر و بازتولید پاسخ (Edit & Resend: شناسه پایدار پیام، get_trailing_messages_info، update_user_message_and_truncate)،
پشتیبانی از پوشه خروجی مشترک PDF و Markdown (با حفظ کامل کلید `pdf_export_path`) و استخراج وضعیت چک‌لیست پیام‌ها از دیتابیس،
وضعیت و تنظیمات ایزوله افزونه‌های پایتونی (plugins_state, plugin_settings, crash_guard_loading_plugin)،
آماده‌سازی ایمن دیتابیس برای به‌روزرسانی آفلاین (`prepare_for_update` با WAL checkpoint و آزادسازی قفل فایل)
و تنظیمات برنامه در دیتابیس SQLite برای سرعت و کارایی بالا.
هر گفتگو (chat) به عنوان یک ردیف ذخیره شده و پیام‌ها به صورت JSON در یک ستون نگهداری می‌شوند.
جدول settings نیز تنظیمات دلخواه کاربر (مانند فونت‌های مجزا، تم روشن/تاریک، رنگ مکمل، پروفایل مهارتی و حافظه میان‌چتی) را حفظ می‌کند.
"""

import gc
import re
import sqlite3
import json
import os
import threading
import uuid
import weakref
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

# ===================================================================
# تنظیمات مسیردهی و نقشه فونت‌ها
# ===================================================================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)

# فایل دیتابیس اکنون به صورت مرتب در پوشه data ساخته و نگهداری می‌شود
DB_FILE = os.path.join(CURRENT_DIR, "chat_history.db")

# کلید استاندارد تنظیم وضعیت ارسال نتایج آزمون به مدل در چت‌ها ("1" روشن / "0" خاموش)
USE_SKILL_PROFILE_SETTING_KEY = "use_skill_profile_in_chat"

# کلیدهای استاندارد حافظه بلندمدت میان‌چتی (Cross-Chat Memory)
USER_MEMORY_SUMMARY_KEY = "user_memory_summary"
MEMORY_ENABLED_SETTING_KEY = "memory_enabled"
USER_MEMORY_UPDATED_AT_KEY = "user_memory_updated_at"

# کلید محافظ حلقه کرش استارتاپ برای سیستم افزونه‌های پایتونی در جدول settings
CRASH_GUARD_LOADING_PLUGIN_KEY = "crash_guard_loading_plugin"

# کلید مشترک و سازگار با نسخه‌های قبلی برای مسیر پوشه ذخیره خروجی‌ها (PDF و Markdown)
EXPORT_DIR_SETTING_KEY = "pdf_export_path"

# کش داخلی برای نگهداری نگاشت نام نمایشی فونت‌ها به نام فنی آن‌ها در سیستم‌عامل
_FONT_MAP = {"سیستم (پیش‌فرض)": "Segoe UI"}

# ردیابی سبک و ایمن کانکشن‌های باز SQLite جهت بستن قطعی آن‌ها پیش از بکاپ و آپدیت آفلاین
_CONN_LOCK = threading.RLock()
_OPEN_CONNECTIONS: "weakref.WeakSet[_ManagedConnection]" = weakref.WeakSet()

# ===================================================================
# ثابت‌های نرمال‌سازی جستجو و نگاشت استاندارد موضوعات رنگی پروژه
# ===================================================================
_SEARCH_CHAR_NORM_MAP: Dict[str, str] = {
    "ي": "ی",
    "ى": "ی",
    "ئ": "ی",
    "ك": "ک",
    "ة": "ه",
    "ۀ": "ه",
    "\u200c": " ",  # یکپارچه‌سازی نیم‌فاصله جهت تطابق انعطاف‌پذیر در جستجوی فارسی
}

_TOPIC_COLORS: Dict[str, str] = {
    "بازی‌سازی": "#e5383b",
    "طراحی سایت": "#ffc300",
    "اپلیکیشن موبایل": "#fd8c04",
    "هوش مصنوعی و یادگیری ماشین": "#023e8a",
    "برنامه‌نویسی و نرم‌افزار": "#00b4d8",
    "طراحی گرافیک و UI/UX": "#9d4edd",
    "تولید محتوا و ویدئو": "#ffb5a7",
    "داده و علم داده": "#a7c957",
    "امنیت سایبری و شبکه": "#386641",
    "سخت‌افزار و IoT": "#8b4513",
    "نامشخص / عمومی": "#808080",
}

_COLOR_TO_TOPIC: Dict[str, str] = {
    hex_code.strip().lower(): topic_name
    for topic_name, hex_code in _TOPIC_COLORS.items()
}

# الگوی استخراج بلوک‌های <attached_file> جهت حفظ خودکار پیوست‌های متنی/کد/PDF هنگام ویرایش پیام کاربر
_ATTACHED_FILE_BLOCK_RE = re.compile(
    r"<attached_file\b[^>]*>.*?</attached_file>",
    re.DOTALL | re.IGNORECASE,
)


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


class _ManagedConnection(sqlite3.Connection):
    """
    زیرکلاس سبک `sqlite3.Connection` با پشتیبانی کامل از weakref در تمام نسخه‌های پایتون
    جهت ردیابی و بستن بدون نشت حافظه کانکشن‌های فعال هنگام `prepare_for_update()`.
    """
    pass


def register_fonts(font_map: dict) -> None:
    """ثبت دیکشنری فونت‌های بارگذاری‌شده تا نام فنی فونت در بخش وب و PDF در دسترس باشد."""
    if font_map:
        _FONT_MAP.update(font_map)


def resolve_font_family(font_key: str) -> str:
    """تبدیل نام نمایشی فونت (مثلاً نام پوشه) به نام فنی واقعی فونت."""
    return _FONT_MAP.get(font_key, font_key)


def _get_connection():
    """
    ایجاد و بازگرداندن اتصال به دیتابیس همراه با ثبت تابع سفارشی `ccr_norm`
    برای جستجوی دقیق فارسی/انگلیسی و ثبت سبک اتصال جهت آزادسازی ایمن در زمان آپدیت.
    """
    conn = sqlite3.connect(DB_FILE, factory=_ManagedConnection)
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


def init_db():
    """
    ساخت جداول در صورت عدم وجود، اجرای مهاجرت ایمن ستون‌های جدید (ALTER TABLE)
    و انتقال خودکار اطلاعات از JSON قدیمی.
    """
    with _get_connection() as conn:
        # ۱. ایجاد جدول چت‌ها (همراه با ستون‌های حافظه میان‌چتی، پین کردن گفتگوها و زمان به‌روزرسانی)
        conn.execute('''
            CREATE TABLE IF NOT EXISTS chats (
                id TEXT PRIMARY KEY,
                language TEXT,
                model TEXT,
                title TEXT,
                color TEXT,
                created_at TEXT,
                messages TEXT,
                last_memory_msg_id INTEGER DEFAULT 0,
                use_memory INTEGER DEFAULT 1,
                is_pinned INTEGER NOT NULL DEFAULT 0,
                pinned_at TEXT DEFAULT NULL,
                updated_at TEXT DEFAULT NULL
            )
        ''')

        # مهاجرت ایمن و غیرمخرب برای دیتابیس‌های موجود جهت افزودن ستون‌های جدید بدون از دست رفتن داده‌ها
        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(chats)").fetchall()
        }
        if "last_memory_msg_id" not in existing_cols:
            conn.execute("ALTER TABLE chats ADD COLUMN last_memory_msg_id INTEGER DEFAULT 0")
        if "use_memory" not in existing_cols:
            conn.execute("ALTER TABLE chats ADD COLUMN use_memory INTEGER DEFAULT 1")
        if "is_pinned" not in existing_cols:
            conn.execute("ALTER TABLE chats ADD COLUMN is_pinned INTEGER NOT NULL DEFAULT 0")
        if "pinned_at" not in existing_cols:
            conn.execute("ALTER TABLE chats ADD COLUMN pinned_at TEXT DEFAULT NULL")
        if "updated_at" not in existing_cols:
            conn.execute("ALTER TABLE chats ADD COLUMN updated_at TEXT DEFAULT NULL")

        # ایندکس ترکیبی غیرمخرب برای بهبود سرعت مرتب‌سازی گفتگوهای پین‌شده در تاریخچه‌های طولانی
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chats_pin_sort ON chats(is_pinned DESC, pinned_at DESC)"
        )

        # ۲. ایجاد جدول تنظیمات برنامه
        conn.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')

        # ۳. ایجاد جدول وضعیت افزونه‌های پایتونی (plugins_state)
        conn.execute('''
            CREATE TABLE IF NOT EXISTS plugins_state (
                plugin_id TEXT PRIMARY KEY,
                enabled INTEGER DEFAULT 1,
                status TEXT DEFAULT 'ok',
                last_error TEXT DEFAULT '',
                installed_at TEXT
            )
        ''')

        # ۴. ایجاد جدول تنظیمات اختصاصی و ایزوله هر افزونه (plugin_settings)
        conn.execute('''
            CREATE TABLE IF NOT EXISTS plugin_settings (
                plugin_id TEXT,
                key TEXT,
                value TEXT,
                PRIMARY KEY (plugin_id, key)
            )
        ''')

        # اسکریپت مهاجرت (Migration) از JSON قدیمی (جستجو در ریشه پروژه)
        cursor = conn.execute("SELECT COUNT(*) FROM chats")
        if cursor.fetchone()[0] == 0:
            old_json = os.path.join(PROJECT_ROOT, "chat_history.json")
            if os.path.exists(old_json):
                try:
                    with open(old_json, "r", encoding="utf-8") as f:
                        old_chats = json.load(f)

                    for c in old_chats:
                        raw_use_mem = c.get("use_memory", 1)
                        use_mem_val = 1 if (raw_use_mem is None or bool(raw_use_mem)) else 0
                        is_pinned_val = 1 if c.get("is_pinned") else 0
                        pinned_at_val = c.get("pinned_at") if is_pinned_val else None
                        conn.execute(
                            "INSERT INTO chats (id, language, model, title, color, created_at, messages, last_memory_msg_id, use_memory, is_pinned, pinned_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                c.get("id", str(uuid.uuid4())),
                                c.get("language", "Unknown"),
                                c.get("model", "Deepseek"),
                                c.get("title", "بدون عنوان"),
                                c.get("color", "#808080"),
                                c.get("created_at", datetime.now().isoformat(timespec="seconds")),
                                json.dumps(c.get("messages", []), ensure_ascii=False),
                                int(c.get("last_memory_msg_id", 0) or 0),
                                use_mem_val,
                                is_pinned_val,
                                pinned_at_val,
                            )
                        )
                    # تغییر نام فایل قدیمی برای جلوگیری از اجرای مجدد مهاجرت
                    os.rename(old_json, old_json + ".backup")
                except Exception:
                    pass


# اجرای ساختار دیتابیس در زمان ایمپورت شدن
init_db()


# ===================================================================
# بخش اول: مدیریت تنظیمات برنامه (Settings)
# ===================================================================

def get_setting(key: str, default_value: str = "") -> str:
    """یک تنظیم خاص را از دیتابیس می‌خواند؛ اگر وجود نداشت مقدار پیش‌فرض را برمی‌گرداند."""
    try:
        with _get_connection() as conn:
            cursor = conn.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = cursor.fetchone()
            if row:
                return row["value"]
    except sqlite3.Error:
        pass
    return default_value


def set_setting(key: str, value: str) -> None:
    """یک تنظیم را در دیتابیس ذخیره یا به‌روزرسانی می‌کند."""
    try:
        with _get_connection() as conn:
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    except sqlite3.Error:
        pass


# --- توابع کمکی برای مدیریت فونت‌ها ---

def get_ui_font() -> tuple:
    """فونت رابط کاربری را برمی‌گرداند. خروجی: (نام فنی فونت, مقدار اسلایدر ۱ تا ۵)"""
    font_key = get_setting("ui_font_family", "سیستم (پیش‌فرض)")
    family = resolve_font_family(font_key)
    try:
        size = int(get_setting("ui_font_size", "3"))
    except ValueError:
        size = 3
    return family, size


def get_chat_font() -> tuple:
    """فونت محیط گفتگو (وب و PDF) را برمی‌گرداند. خروجی: (نام فنی فونت, مقدار اسلایدر ۱ تا ۵)"""
    ui_font_key = get_setting("ui_font_family", "سیستم (پیش‌فرض)")
    chat_font_key = get_setting("chat_font_family", ui_font_key)
    family = resolve_font_family(chat_font_key)
    try:
        size = int(get_setting("chat_font_size", "3"))
    except ValueError:
        size = 3
    return family, size


# --- توابع کمکی برای مدیریت تم و رنگ مکمل ---

def resolve_theme(mode: str) -> str:
    """
    ترجمه متمرکز حالت‌های هوشمند تم (adaptive و system) به تم نهایی (dark یا light).
    این تابع از تکرار کد در ماژول‌های مختلف رابط کاربری جلوگیری می‌کند.
    """
    if mode == "adaptive":
        hour = datetime.now().hour
        return "light" if 6 <= hour < 18 else "dark"
    elif mode == "system":
        try:
            app = QApplication.instance()
            if app:
                scheme = app.styleHints().colorScheme()
                return "dark" if scheme == Qt.ColorScheme.Dark else "light"
        except Exception:
            pass
        return "dark"
    return mode if mode in ("dark", "light") else "dark"


def get_theme_settings() -> tuple:
    """تم خام و رنگ مکمل ذخیره‌شده در دیتابیس را برمی‌گرداند. خروجی: (حالت تم خام, رنگ مکمل)"""
    theme_mode = get_setting("theme_mode", "dark")
    accent_color = get_setting("accent_color", "red")
    return theme_mode, accent_color


def get_effective_theme_settings() -> tuple:
    """تم نهاییِ محاسبه‌شده (dark/light) و رنگ مکمل را برمی‌گرداند. خروجی: (تم نهایی, رنگ مکمل)"""
    raw_mode, accent_color = get_theme_settings()
    return resolve_theme(raw_mode), accent_color


def set_theme_settings(theme_mode: str, accent_color: str) -> None:
    """تم و رنگ مکمل برنامه را ذخیره می‌کند."""
    set_setting("theme_mode", theme_mode)
    set_setting("accent_color", accent_color)


# --- توابع کمکی برای مدیریت پوشه مشترک خروجی‌ها (PDF و Markdown) ---

def get_export_dir() -> str:
    """
    خواندن مسیر پوشه مشترک ذخیره فایل‌های خروجی (PDF و Markdown) از جدول settings.
    از همان کلید `pdf_export_path` استفاده می‌کند تا تنظیمات کاربران فعلی بدون تغییر حفظ شود.
    """
    return get_setting(EXPORT_DIR_SETTING_KEY, "").strip()


def set_export_dir(dir_path: str) -> None:
    """
    ذخیره مسیر پوشه مشترک ذخیره فایل‌های خروجی (PDF و Markdown) تحت کلید `pdf_export_path`.
    """
    set_setting(EXPORT_DIR_SETTING_KEY, str(dir_path or "").strip())


# نام‌های معادل جهت سازگاری کامل با کدهای موجود
get_pdf_export_path = get_export_dir
set_pdf_export_path = set_export_dir


# ===================================================================
# بخش دوم: مدیریت پروفایل مهارتی ۵ سطحی تجمیعی آزمون تعیین سطح (Skill Profile)
# - ادغام هوشمند (Merge) نوبت‌های مختلف آزمون تا تاریخچه زبان‌ها و مهارت‌های قبلی پاک نشود.
# - سازگاری معکوس کامل (Backward Compatibility) با کارنامه‌های قدیمی ۳ سطحی در SQLite.
# - مدیریت ماندگار کلید use_skill_profile_in_chat ("1" روشن / "0" خاموش).
# ===================================================================

_FIVE_TIER_VALID_KEYS = ("novice", "beginner", "intermediate", "advanced", "expert")

_FIVE_TIER_FA_LABELS: Dict[str, str] = {
    "novice": "تازه‌کار",
    "beginner": "مبتدی",
    "intermediate": "متوسط",
    "advanced": "پیشرفته",
    "expert": "متخصص",
}

_CATEGORY_CANONICAL_ALIASES: Dict[str, str] = {
    "py": "python",
    "python": "python",
    "python3": "python",
    "پایتون": "python",
    "c": "c",
    "c_lang": "c",
    "سی": "c",
    "cpp": "cpp",
    "c++": "cpp",
    "cxx": "cpp",
    "سی پلاس پلاس": "cpp",
    "سی‌پلاس‌پلاس": "cpp",
    "js": "javascript",
    "javascript": "javascript",
    "جاوااسکریپت": "javascript",
    "جاوا اسکریپت": "javascript",
    "java": "java",
    "جاوا": "java",
    "html": "html_css",
    "css": "html_css",
    "html/css": "html_css",
    "html / css": "html_css",
    "html & css": "html_css",
    "html-css": "html_css",
    "html_css": "html_css",
    "rust": "rust",
    "rs": "rust",
    "راست": "rust",
    "git": "git",
    "گیت": "git",
    "github": "github",
    "gh": "github",
    "گیت‌هاب": "github",
    "گیتهاب": "github",
    "docker": "docker",
    "داکر": "docker",
}

_CANONICAL_DISPLAY_NAMES: Dict[str, str] = {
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


def _canonical_category_key(raw_name: Any, raw_category: Any = None) -> str:
    """
    تبدیل نام زبان یا مهارت به کلید یکتا و استاندارد برای جلوگیری از ایجاد رکوردهای تکراری
    هنگام ادغام نتایج نوبت‌های مختلف آزمون (مثلاً ادغام 'HTML / CSS' با 'HTML' یا 'html_css').
    """
    for candidate in (raw_category, raw_name):
        if candidate is None:
            continue
        cleaned = str(candidate).strip().lower()
        if not cleaned:
            continue
        if cleaned in _CATEGORY_CANONICAL_ALIASES:
            return _CATEGORY_CANONICAL_ALIASES[cleaned]
    return str(raw_name or raw_category or "").strip().lower()


def _normalize_storage_tier_key(raw_level: Any, fallback_score: Optional[float] = None) -> str:
    """
    تبدیل ایمن نام سطح (انگلیسی یا فارسی، ۵ سطحی جدید یا ۳ سطحی قدیمی) به کلید استاندارد ۵ سطحی.
    در صورت ابهام، از امتیاز عددی (`fallback_score`) برای تعیین دقیق سطح استفاده می‌کند.
    """
    if raw_level:
        val = str(raw_level).strip().lower()
        if val in _FIVE_TIER_VALID_KEYS:
            return val
        fa_map = {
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
        for fa_k, en_v in fa_map.items():
            if fa_k in val:
                return en_v

    if fallback_score is not None:
        try:
            sc = float(fallback_score)
            if sc >= 85:
                return "expert"
            if sc >= 70:
                return "advanced"
            if sc >= 50:
                return "intermediate"
            if sc >= 30:
                return "beginner"
            return "novice"
        except (ValueError, TypeError):
            pass

    return "intermediate"


def _compute_storage_tier_recommendation(score: float, target_tier: str) -> str:
    """محاسبه وضعیت صعود/تثبیت/نزول (promote بالای ۸۵، demote زیر ۳۰، stay بین ۳۰ تا ۸۵)."""
    norm_tier = _normalize_storage_tier_key(target_tier, score)
    if score > 85 and norm_tier != "expert":
        return "promote"
    if score < 30 and norm_tier != "novice":
        return "demote"
    return "stay"


def _get_storage_adjacent_tier(target_tier: str, rec: str) -> str:
    """محاسبه کلید سطح بعدی/قبلی بر اساس وضعیت promote یا demote."""
    norm_tier = _normalize_storage_tier_key(target_tier)
    idx = _FIVE_TIER_VALID_KEYS.index(norm_tier)
    rec_clean = str(rec or "stay").strip().lower()
    if rec_clean == "promote" and idx < len(_FIVE_TIER_VALID_KEYS) - 1:
        return _FIVE_TIER_VALID_KEYS[idx + 1]
    if rec_clean == "demote" and idx > 0:
        return _FIVE_TIER_VALID_KEYS[idx - 1]
    return norm_tier


def _normalize_score_item(
    item: Dict[str, Any],
    default_score: int,
    default_tier: str,
    default_evaluated_at: str
) -> Optional[Dict[str, Any]]:
    """استانداردسازی یک رکورد زبان یا مهارت همراه با حفظ کامل فیلدهای وزنی و زمان ارزیابی."""
    if not isinstance(item, dict) or not (item.get("name") or item.get("category")):
        return None

    canon_key = _canonical_category_key(item.get("name"), item.get("category"))
    display_name = _CANONICAL_DISPLAY_NAMES.get(canon_key, str(item.get("name") or canon_key))

    try:
        sc = int(round(float(item.get("score", default_score))))
    except (ValueError, TypeError):
        sc = default_score
    sc = max(0, min(100, sc))

    item_tier = _normalize_storage_tier_key(
        item.get("target_level") or item.get("claimed") or item.get("verified_level") or default_tier,
        fallback_score=sc
    )
    item_tier_fa = _FIVE_TIER_FA_LABELS.get(item_tier, "متوسط")
    item_rec = str(item.get("tier_recommendation", "")).strip().lower()
    if item_rec not in ("promote", "stay", "demote"):
        item_rec = _compute_storage_tier_recommendation(sc, item_tier)

    rec_next = str(item.get("recommended_level") or "").strip().lower()
    if rec_next not in _FIVE_TIER_VALID_KEYS:
        rec_next = _get_storage_adjacent_tier(item_tier, item_rec)

    normalized: Dict[str, Any] = {
        "name": display_name,
        "category": canon_key,
        "target_level": item_tier,
        "claimed": str(item.get("claimed") or item_tier_fa),
        "score": sc,
        "verified_level": str(item.get("verified_level") or item_tier_fa),
        "tier_recommendation": item_rec,
        "recommended_level": rec_next,
        "evaluated_at": str(item.get("evaluated_at") or default_evaluated_at),
    }

    # حفظ امتیاز خام وزنی در صورت وجود (مثلاً 13.5 از 15.0 یا 6.0 از 7.5)
    for raw_k in ("raw_earned", "raw_max"):
        if raw_k in item and item[raw_k] is not None:
            try:
                normalized[raw_k] = round(float(item[raw_k]), 2)
            except (ValueError, TypeError):
                pass

    return normalized


def _upgrade_and_normalize_skill_profile(raw_profile: Dict[str, Any]) -> Dict[str, Any]:
    """
    استانداردسازی ساختار پروفایل مهارتی ۵ سطحی و تضمین سازگاری معکوس (Backward Compatibility)
    با کارنامه‌های قدیمی ۳ سطحی ذخیره‌شده در SQLite:
    - ذخیره عنوان سطح آزمون‌داده‌شده (`target_level`, `claimed`, `verified_level`) و `tier_recommendation`
      در کنار امتیاز عددی (`score`) هر زبان و مهارت.
    """
    if not isinstance(raw_profile, dict) or not raw_profile:
        return {}

    profile = dict(raw_profile)

    if not profile.get("evaluated_at"):
        profile["evaluated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    eval_ts = str(profile["evaluated_at"])

    try:
        overall_score = int(round(float(profile.get("overall_score", 70))))
    except (ValueError, TypeError):
        overall_score = 70
    overall_score = max(0, min(100, overall_score))
    profile["overall_score"] = overall_score

    target_tier = _normalize_storage_tier_key(
        profile.get("target_level") or profile.get("overall_level"),
        fallback_score=overall_score
    )
    profile["target_level"] = target_tier
    profile["overall_level"] = str(profile.get("overall_level") or _FIVE_TIER_FA_LABELS.get(target_tier, "متوسط"))

    raw_rec = str(profile.get("tier_recommendation", "")).strip().lower()
    if raw_rec not in ("promote", "stay", "demote"):
        raw_rec = _compute_storage_tier_recommendation(overall_score, target_tier)
    profile["tier_recommendation"] = raw_rec

    next_lvl = str(profile.get("recommended_next_level") or "").strip().lower()
    if next_lvl not in _FIVE_TIER_VALID_KEYS:
        next_lvl = _get_storage_adjacent_tier(target_tier, raw_rec)
    profile["recommended_next_level"] = next_lvl

    # استانداردسازی لیست امتیازات زبان‌ها و مهارت‌ها (همراه با حذف تکراری‌های احتمالی با کلید یکسان)
    for list_key in ("language_scores", "skill_scores"):
        raw_items = profile.get(list_key)
        deduped: Dict[str, Dict[str, Any]] = {}
        if isinstance(raw_items, list):
            for item in raw_items:
                norm_item = _normalize_score_item(item, overall_score, target_tier, eval_ts)
                if norm_item is not None:
                    deduped[norm_item["category"]] = norm_item
        profile[list_key] = list(deduped.values())

    # استانداردسازی فهرست دسته‌های آزمون‌داده‌شده در نوبت جاری (برای رندر دقیق بنر تغییر سطح)
    if "tested_languages" in profile and isinstance(profile["tested_languages"], list):
        profile["tested_languages"] = [
            _CANONICAL_DISPLAY_NAMES.get(_canonical_category_key(x), str(x))
            for x in profile["tested_languages"]
            if str(x).strip()
        ]
    else:
        profile["tested_languages"] = [it["name"] for it in profile["language_scores"]]

    if "tested_skills" in profile and isinstance(profile["tested_skills"], list):
        profile["tested_skills"] = [
            _CANONICAL_DISPLAY_NAMES.get(_canonical_category_key(x), str(x))
            for x in profile["tested_skills"]
            if str(x).strip()
        ]
    else:
        profile["tested_skills"] = [it["name"] for it in profile["skill_scores"]]

    profile.setdefault("assessment_version", "5-tier-isolated-v2")
    return profile


def _merge_score_lists(
    existing_items: List[Dict[str, Any]],
    incoming_items: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """
    ادغام تجمیعی لیست نمرات زبان‌ها یا مهارت‌ها:
    - آیتم‌های آزمون‌داده‌شده در نوبت‌های قبلی حفظ می‌شوند.
    - آیتم‌های آزمون‌داده‌شده در نوبت جدید، رکورد قبلی همان زبان/مهارت را به‌روزرسانی کرده
      یا به عنوان دسته جدید به پروفایل کاربر اضافه می‌شوند.
    """
    merged_map: Dict[str, Dict[str, Any]] = {}

    for item in existing_items or []:
        if isinstance(item, dict) and (item.get("category") or item.get("name")):
            c_key = _canonical_category_key(item.get("name"), item.get("category"))
            merged_map[c_key] = dict(item)

    for item in incoming_items or []:
        if isinstance(item, dict) and (item.get("category") or item.get("name")):
            c_key = _canonical_category_key(item.get("name"), item.get("category"))
            merged_map[c_key] = dict(item)

    return list(merged_map.values())


def _merge_skill_profiles(
    existing_profile: Optional[Dict[str, Any]],
    incoming_profile: Dict[str, Any]
) -> Dict[str, Any]:
    """
    ادغام (Merge) نتایج آزمون جدید با پروفایل قبلی ذخیره‌شده در SQLite:
    - چون کاربر در هر نوبت حداکثر ۱ زبان و ۰ تا ۳ مهارت را ارزیابی می‌کند،
      نتایج زبان‌ها و مهارت‌های نوبت‌های پیشین هرگز پاک نمی‌شوند.
    - آمار و بنر وضعیت صعود/نزول (`overall_score`, `target_level`, `tier_recommendation`,
      `tested_languages`, `tested_skills`, `mentor_summary`, `radar_metrics`) مربوط به آخرین آزمون
      به‌روزرسانی می‌گردد تا داشبورد و بنر تغییر سطح دقیقاً برای دسته‌های نوبت جاری نمایش داده شود.
    """
    if not existing_profile or not isinstance(existing_profile, dict):
        result = dict(incoming_profile)
        result["latest_language_scores"] = list(incoming_profile.get("language_scores", []))
        result["latest_skill_scores"] = list(incoming_profile.get("skill_scores", []))
        result["exam_history_count"] = int(result.get("exam_history_count", 1) or 1)
        return result

    merged = dict(incoming_profile)

    # ۱. حفظ دقیق نتایج نوبت جاری (برای تفکیک بصری در کارنامه و بنر تغییر سطح)
    merged["latest_language_scores"] = list(incoming_profile.get("language_scores", []))
    merged["latest_skill_scores"] = list(incoming_profile.get("skill_scores", []))

    # ۲. ادغام تجمیعی زبان‌ها و مهارت‌ها با سوابق قبلی SQLite
    merged["language_scores"] = _merge_score_lists(
        existing_profile.get("language_scores", []),
        incoming_profile.get("language_scores", []),
    )
    merged["skill_scores"] = _merge_score_lists(
        existing_profile.get("skill_scores", []),
        incoming_profile.get("skill_scores", []),
    )

    # ۳. ثبت شمارنده تعداد آزمون‌های انجام‌شده و میانگین تجمیعی کل پروفایل
    prev_count = int(existing_profile.get("exam_history_count", 1) or 1)
    merged["exam_history_count"] = prev_count + 1

    all_merged_items = merged["language_scores"] + merged["skill_scores"]
    if all_merged_items:
        avg_all = sum(float(it.get("score", 0)) for it in all_merged_items) / len(all_merged_items)
        merged["cumulative_overall_score"] = int(round(avg_all))
    else:
        merged["cumulative_overall_score"] = merged.get("overall_score", 0)

    # ۴. حفظ لیست دقیق دسته‌های آزمون‌داده‌شده در همین نوبت جاری (حتی اگر آزمون صرفاً مهارتی و tested_languages خالی باشد)
    merged["tested_languages"] = list(incoming_profile.get("tested_languages", []))
    merged["tested_skills"] = list(incoming_profile.get("tested_skills", []))

    return merged


def save_skill_profile(profile_data: dict, merge_with_existing: bool = True) -> bool:
    """
    ذخیره‌سازی ماندگار و تجمیعی پروفایل مهارتی ۵ سطحی کاربر در پایگاه داده SQLite:
    - در حالت پیش‌فرض (`merge_with_existing=True`)، پروفایل قبلی پاک نمی‌شود؛ بلکه نتایج جدید
      با داده‌های قبلی SQLite ادغام (Merge) می‌گردند تا امتیاز زبان‌ها و مهارت‌های آزمون‌داده‌شده
      در نوبت‌های پیشین به‌طور کامل حفظ شود.
    - در صورت ثبت اولین کارنامه و نبود کلید `use_skill_profile_in_chat` در دیتابیس،
      مقدار پیش‌فرض `"1"` ثبت می‌شود تا کاربر بتواند به صورت پیش‌فرض از پروفایل خود بهره ببرد
      (و اگر قبلاً توسط کاربر روی `"0"` تنظیم شده بود، انتخاب او حفظ می‌گردد).
    """
    if not isinstance(profile_data, dict) or not profile_data:
        return False

    try:
        normalized_incoming = _upgrade_and_normalize_skill_profile(profile_data)
        if not normalized_incoming:
            return False

        if merge_with_existing:
            existing = get_skill_profile()
            payload = _merge_skill_profiles(existing, normalized_incoming)
        else:
            payload = normalized_incoming

        serialized = json.dumps(payload, ensure_ascii=False)
        with _get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                ("user_skill_profile", serialized)
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                ("user_skill_profile_updated_at", str(payload["evaluated_at"]))
            )
            # ثبت مقدار پیش‌فرض "1" فقط اگر کاربر قبلاً کلید use_skill_profile_in_chat را تعیین نکرده باشد
            cursor = conn.execute(
                "SELECT value FROM settings WHERE key = ?",
                (USE_SKILL_PROFILE_SETTING_KEY,)
            )
            if cursor.fetchone() is None:
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?)",
                    (USE_SKILL_PROFILE_SETTING_KEY, "1")
                )
        return True
    except (sqlite3.Error, TypeError, ValueError):
        return False


def get_skill_profile() -> Optional[dict]:
    """
    واکشی آخرین پروفایل مهارتی تجمیعی ذخیره‌شده کاربر از پایگاه داده SQLite.
    اگر کارنامه ذخیره‌شده مربوط به نسخه قدیمی سه‌سطحی باشد، به صورت خودکار و بدون بروز خطا
    به ساختار استاندارد ۵ سطحی ارتقا یافته و بازگردانده می‌شود.
    """
    raw_value = get_setting("user_skill_profile", "").strip()
    if not raw_value:
        return None

    try:
        parsed = json.loads(raw_value)
        if isinstance(parsed, dict) and parsed:
            if not parsed.get("evaluated_at"):
                saved_time = get_setting("user_skill_profile_updated_at", "").strip()
                if saved_time:
                    parsed["evaluated_at"] = saved_time
            return _upgrade_and_normalize_skill_profile(parsed)
    except (json.JSONDecodeError, TypeError):
        pass
    return None


def has_skill_profile() -> bool:
    """بررسی سریع وجود کارنامه معتبر آزمون تعیین سطح در پایگاه داده SQLite."""
    return get_skill_profile() is not None


def get_use_skill_profile_in_chat(require_profile: bool = True) -> bool:
    """
    بازیابی وضعیت روشن/خاموش بودن ارسال نتایج آزمون تعیین سطح به مدل در چت‌ها از جدول settings:
    - از کلید `use_skill_profile_in_chat` با مقادیر `"1"` (روشن) و `"0"` (خاموش) استفاده می‌کند.
    - اگر کارنامه‌ای ثبت نشده باشد و `require_profile=True` باشد، همواره `False` برمی‌گرداند.
    - در صورت نبود کلید در دیتابیس، اگر کارنامه موجود باشد پیش‌فرض `True` ("1") و در غیر این صورت `False` ("0") است.
    """
    profile_exists = has_skill_profile()
    if require_profile and not profile_exists:
        return False

    raw_pref = get_setting(USE_SKILL_PROFILE_SETTING_KEY, "").strip().lower()
    if raw_pref in ("0", "false", "no", "off"):
        return False
    if raw_pref in ("1", "true", "yes", "on"):
        return True

    # مقدار پیش‌فرض در صورت نبود کلید در دیتابیس
    return profile_exists


def set_use_skill_profile_in_chat(enabled: bool) -> None:
    """
    ذخیره ماندگار انتخاب کاربر برای ارسال یا عدم ارسال نتایج آزمون به مدل در جدول settings SQLite
    تحت کلید `use_skill_profile_in_chat` با مقادیر استاندارد `"1"` (روشن) و `"0"` (خاموش).
    """
    set_setting(USE_SKILL_PROFILE_SETTING_KEY, "1" if enabled else "0")


def clear_skill_profile() -> None:
    """حذف پروفایل مهارتی ذخیره‌شده و بازنشانی وضعیت ارسال آن در دیتابیس."""
    try:
        with _get_connection() as conn:
            conn.execute(
                "DELETE FROM settings WHERE key IN ('user_skill_profile', 'user_skill_profile_updated_at', ?)",
                (USE_SKILL_PROFILE_SETTING_KEY,)
            )
    except sqlite3.Error:
        pass


# ===================================================================
# بخش سوم: مدیریت حافظه بلندمدت میان‌چتی (Cross-Chat Memory)
# - ذخیره و بازیابی user_memory_summary و memory_enabled در جدول settings.
# - ردیابی دقیق پیام‌های همگام‌نشده هر چت از طریق ستون last_memory_msg_id در جدول chats.
# - ذخیره و بازیابی وضعیت اختصاصی استفاده از حافظه برای هر چت از طریق ستون use_memory در جدول chats.
# - کاملاً مستقل از پروفایل آزمون تعیین سطح (<user_skill_profile>).
# ===================================================================

def get_memory_enabled() -> bool:
    """
    بررسی فعال یا غیرفعال بودن حافظه میان‌چتی از جدول settings (کلید `memory_enabled`).
    مقدار پیش‌فرض در صورت عدم تنظیم قبلی، `"1"` (فعال) است.
    """
    raw_val = get_setting(MEMORY_ENABLED_SETTING_KEY, "1").strip().lower()
    if raw_val in ("0", "false", "no", "off"):
        return False
    return True


def is_memory_enabled() -> bool:
    """نام معادل خوانا برای بررسی فعال بودن حافظه میان‌چتی."""
    return get_memory_enabled()


def set_memory_enabled(enabled: bool) -> None:
    """ذخیره ماندگار وضعیت روشن ("1") یا خاموش ("0") بودن حافظه میان‌چتی در جدول settings."""
    set_setting(MEMORY_ENABLED_SETTING_KEY, "1" if enabled else "0")


def get_user_memory() -> str:
    """واکشی متن تجمیعی حافظه میان‌چتی کاربر (`user_memory_summary`) از جدول settings."""
    return get_setting(USER_MEMORY_SUMMARY_KEY, "").strip()


def get_user_memory_updated_at() -> str:
    """واکشی تاریخ و زمان آخرین به‌روزرسانی حافظه میان‌چتی."""
    return get_setting(USER_MEMORY_UPDATED_AT_KEY, "").strip()


def save_user_memory(summary_text: str) -> bool:
    """
    ذخیره یا ویرایش دستی متن حافظه بلندمدت میان‌چتی (`user_memory_summary`) در جدول settings SQLite
    همراه با ثبت برچسب زمانی آخرین به‌روزرسانی.
    """
    try:
        cleaned = str(summary_text or "").strip()
        updated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        with _get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (USER_MEMORY_SUMMARY_KEY, cleaned)
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (USER_MEMORY_UPDATED_AT_KEY, updated_at)
            )
        return True
    except sqlite3.Error:
        return False


def update_user_memory_manual(summary_text: str) -> bool:
    """ذخیره ویرایش دستی کاربر روی متن حافظه میان‌چتی در پنل تنظیمات."""
    return save_user_memory(summary_text)


def clear_user_memory(reset_sync_pointers: bool = False) -> bool:
    """
    پاک‌سازی کامل متن حافظه میان‌چتی (`user_memory_summary`) از دیتابیس.
    - اگر `reset_sync_pointers=True` باشد، نشانگر `last_memory_msg_id` در تمامی چت‌ها به `0` بازنشانی می‌شود
      تا در صورت درخواست بازسازی مجدد (Bootstrapping)، تمام تاریخچه دوباره پردازش شود.
    - اگر `reset_sync_pointers=False` باشد، صرفاً متن حافظه پاک شده و پیام‌های قدیمی مجدداً به صورت ناخواسته
      وارد حافظه نمی‌شوند (فقط پیام‌های جدید بعدی همگام‌سازی خواهند شد).
    """
    try:
        with _get_connection() as conn:
            conn.execute(
                "DELETE FROM settings WHERE key IN (?, ?)",
                (USER_MEMORY_SUMMARY_KEY, USER_MEMORY_UPDATED_AT_KEY)
            )
            if reset_sync_pointers:
                conn.execute("UPDATE chats SET last_memory_msg_id = 0")
        return True
    except sqlite3.Error:
        return False


def reset_all_chat_memory_sync() -> bool:
    """بازنشانی نشانگر `last_memory_msg_id` تمام چت‌ها به `0` (مناسب برای بازسازی کامل حافظه از صفر)."""
    try:
        with _get_connection() as conn:
            conn.execute("UPDATE chats SET last_memory_msg_id = 0")
        return True
    except sqlite3.Error:
        return False


def get_chat_memory_enabled(chat_id: str) -> bool:
    """
    خواندن وضعیت اختصاصی استفاده از حافظه میان‌چتی (`use_memory`) برای یک گفتگوی مشخص از جدول chats.
    در صورت عدم وجود گفتگو یا مقدار NULL، پیش‌فرض True (روشن) بازگردانده می‌شود.
    """
    if not chat_id:
        return True
    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT use_memory FROM chats WHERE id = ?",
                (str(chat_id),)
            ).fetchone()
            if row is None:
                return True
            raw_val = row["use_memory"]
            if raw_val is None:
                return True
            return bool(int(raw_val))
    except (sqlite3.Error, ValueError, TypeError):
        return True


def set_chat_memory_enabled(chat_id: str, enabled: bool) -> bool:
    """
    ذخیره ماندگار وضعیت اختصاصی استفاده از حافظه میان‌چتی (`use_memory`: 1 روشن / 0 خاموش)
    برای یک گفتگوی مشخص در جدول chats.
    """
    if not chat_id:
        return False
    try:
        flag = 1 if enabled else 0
        with _get_connection() as conn:
            cursor = conn.execute(
                "UPDATE chats SET use_memory = ? WHERE id = ?",
                (flag, str(chat_id))
            )
            return cursor.rowcount > 0
    except sqlite3.Error:
        return False


def get_unsynced_messages(chat_id: str) -> List[Dict[str, Any]]:
    """
    دریافت لیست پیام‌های همگام‌نشده یک گفتگوی مشخص (پیام‌هایی که شناسه ترتیبی ۱-مبنای آن‌ها
    بزرگ‌تر از `last_memory_msg_id` ثبت‌شده برای آن گفتگو است).
    هر دیکشنری بازگشتی شامل فیلدهای اصلی پیام (`role`, `content`, ...) به همراه متادیتای
    `msg_id`، `chat_id`، `chat_title` و `language` جهت ارسال دقیق و ساختاریافته به ساب‌ایجنت حافظه است.
    """
    if not chat_id:
        return []

    chat = get_chat_by_id(chat_id)
    if not chat:
        return []

    messages = chat.get("messages", [])
    if not isinstance(messages, list) or not messages:
        return []

    try:
        last_synced_id = int(chat.get("last_memory_msg_id") or 0)
    except (ValueError, TypeError):
        last_synced_id = 0

    if last_synced_id < 0:
        last_synced_id = 0

    unsynced: List[Dict[str, Any]] = []
    chat_title = str(chat.get("title", "بدون عنوان") or "بدون عنوان")
    chat_language = str(chat.get("language", "Python") or "Python")

    for idx, msg in enumerate(messages):
        msg_id = idx + 1  # شناسه ترتیبی یکتا (۱-مبنا) درون هر گفتگو؛ مقدار 0 یعنی هیچ پیامی همگام نشده است
        if msg_id > last_synced_id and isinstance(msg, dict):
            msg_copy = dict(msg)
            msg_copy["msg_id"] = msg_id
            msg_copy["chat_id"] = chat_id
            msg_copy["chat_title"] = chat_title
            msg_copy["language"] = chat_language
            unsynced.append(msg_copy)

    return unsynced


def get_unsynced_message_count(chat_id: str) -> int:
    """محاسبه سریع تعداد پیام‌های همگام‌نشده یک چت (برای بررسی آستانه ۶ پیام در چت فعال)."""
    if not chat_id:
        return 0
    chat = get_chat_by_id(chat_id)
    if not chat:
        return 0
    total_msgs = len(chat.get("messages", []) or [])
    try:
        last_synced_id = int(chat.get("last_memory_msg_id") or 0)
    except (ValueError, TypeError):
        last_synced_id = 0
    return max(0, total_msgs - max(0, last_synced_id))


def mark_chat_memory_synced(chat_id: str, last_msg_id: int) -> bool:
    """
    ثبت شناسه آخرین پیام پردازش‌شده (`last_memory_msg_id`) برای یک گفتگو پس از موفقیت‌آمیز بودن
    پاسخ ساب‌ایجنت حافظه. در صورت بروز خطای شبکه، این متد فراخوانی نمی‌شود تا پیام‌ها حفظ شوند.
    """
    if not chat_id:
        return False
    try:
        safe_id = max(0, int(last_msg_id))
        with _get_connection() as conn:
            conn.execute(
                "UPDATE chats SET last_memory_msg_id = ? WHERE id = ?",
                (safe_id, str(chat_id))
            )
        return True
    except (sqlite3.Error, ValueError, TypeError):
        return False


def get_all_unsynced_chats() -> List[Dict[str, Any]]:
    """
    استخراج تمام گفتگوهایی که دارای پیام همگام‌نشده هستند، مرتب‌شده از قدیمی‌ترین به جدیدترین
    (`created_at ASC`) جهت ساخت اولیه تاریخچه (Bootstrapping) یا همگام‌سازی دستی کامل.
    خروجی لیستی از دیکشنری‌ها با کلیدهای `chat_id`، `title`، `language`، `created_at`،
    `last_memory_msg_id`، `latest_msg_id` و `messages` (فقط پیام‌های همگام‌نشده) است.
    """
    pending_chats: List[Dict[str, Any]] = []
    try:
        # مرتب‌سازی صعودی بر اساس زمان ساخت تا صرف‌نظر از وضعیت پین، تجمیع حافظه از قدیمی‌ترین چت پیش برود
        chats = sorted(load_chats(), key=lambda c: str(c.get("created_at") or ""))
        for chat in chats:
            cid = chat.get("id")
            if not cid:
                continue
            messages = chat.get("messages", [])
            if not isinstance(messages, list) or not messages:
                continue

            try:
                last_synced_id = int(chat.get("last_memory_msg_id") or 0)
            except (ValueError, TypeError):
                last_synced_id = 0

            if len(messages) <= last_synced_id:
                continue

            chat_title = str(chat.get("title", "بدون عنوان") or "بدون عنوان")
            chat_language = str(chat.get("language", "Python") or "Python")
            unsynced_slice: List[Dict[str, Any]] = []
            for idx in range(max(0, last_synced_id), len(messages)):
                raw_m = messages[idx]
                if isinstance(raw_m, dict):
                    m_copy = dict(raw_m)
                    m_copy["msg_id"] = idx + 1
                    m_copy["chat_id"] = cid
                    m_copy["chat_title"] = chat_title
                    m_copy["language"] = chat_language
                    unsynced_slice.append(m_copy)

            if unsynced_slice:
                pending_chats.append({
                    "chat_id": cid,
                    "title": chat_title,
                    "language": chat_language,
                    "created_at": chat.get("created_at", ""),
                    "last_memory_msg_id": last_synced_id,
                    "latest_msg_id": len(messages),
                    "messages": unsynced_slice,
                })
    except Exception:
        pass

    return pending_chats


# ===================================================================
# بخش چهارم: بهینه‌سازی و استانداردسازی متادیتای پیوست‌ها (Attachments)
# ===================================================================

def sanitize_attachment_metadata(att: Any) -> Optional[Dict[str, Any]]:
    """
    پاکسازی و سبک‌سازی متادیتای یک فایل پیوست پیش از ذخیره در دیتابیس SQLite:
    - صرفاً فیلدهای سبک (نام، پسوند، حجم، دسته‌بندی، زبان و بندانگشتی کوچک) را نگه می‌دارد.
    - رشته‌های سنگین Base64 اصلی (`data_url`) یا متن خام فایل (`extracted_text`) را حذف می‌کند
      تا از افزایش بی‌رویه حجم `chat_history.db` جلوگیری شود و سرعت بارگذاری بالا بماند.
    """
    if hasattr(att, "to_db_metadata") and callable(att.to_db_metadata):
        return att.to_db_metadata()

    if not isinstance(att, dict):
        return None

    clean_meta: Dict[str, Any] = {
        "id": str(att.get("id") or uuid.uuid4()),
        "name": str(att.get("name", "file")),
        "extension": str(att.get("extension", "")),
        "category": str(att.get("category", "code")),
        "language": str(att.get("language", "text")),
        "size_bytes": int(att.get("size_bytes", 0) or 0),
        "size_label": str(att.get("size_label", "0 B")),
        "mime_type": str(att.get("mime_type", "text/plain")),
    }

    if att.get("page_count"):
        try:
            clean_meta["page_count"] = int(att["page_count"])
        except (ValueError, TypeError):
            pass

    if att.get("truncated"):
        clean_meta["truncated"] = bool(att["truncated"])

    # برای تصاویر، فقط بندانگشتی کوچک (Thumbnail) را در صورت کم‌حجم بودن (زیر ۴۵ کیلوبایت) نگه می‌داریم
    thumb = att.get("thumbnail") or att.get("thumbnail_data_url") or ""
    if clean_meta["category"] == "image" and isinstance(thumb, str) and thumb.startswith("data:image/"):
        if len(thumb) <= 45_000:
            clean_meta["thumbnail"] = thumb

    return clean_meta


def _parse_positive_int_id(raw_id: Any) -> int:
    """تبدیل ایمن شناسه پیام (عددی یا رشته عددی) به عدد صحیح مثبت؛ در غیر این صورت 0 برمی‌گرداند."""
    if isinstance(raw_id, bool) or raw_id is None:
        return 0
    if isinstance(raw_id, int):
        return raw_id if raw_id > 0 else 0
    if isinstance(raw_id, str):
        cleaned = raw_id.strip()
        if cleaned.isdigit():
            val = int(cleaned)
            return val if val > 0 else 0
    return 0


def _ensure_message_ids(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    تضمین وجود شناسه عددی یکتا و پایدار (`id`) برای تمامی پیام‌های یک گفتگو:
    - شناسه‌های عددی معتبر (اعم از int یا رشته عددی) و تکراری‌نشده موجود حفظ می‌شوند.
    - به پیام‌های قدیمی یا تازه‌اضافه‌شده که فاقد `id` هستند، به‌صورت صعودی و قطعی شناسه جدید
      (`max_id + 1`) تخصیص داده می‌شود تا قابلیت ویرایش فوری روی پیام‌های قدیمی و جدید دقیق عمل کند.
    """
    if not isinstance(messages, list):
        return []

    max_id = 0
    for msg in messages:
        if isinstance(msg, dict):
            parsed_id = _parse_positive_int_id(msg.get("id"))
            if parsed_id > max_id:
                max_id = parsed_id

    used_ids = set()
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        parsed_id = _parse_positive_int_id(msg.get("id"))
        if parsed_id > 0 and parsed_id not in used_ids:
            msg["id"] = parsed_id
            used_ids.add(parsed_id)
        else:
            max_id += 1
            msg["id"] = max_id
            used_ids.add(max_id)

    return messages


def _sanitize_messages_for_storage(messages: list) -> List[Dict[str, Any]]:
    """
    پاکسازی لیست پیام‌ها پیش از سریال‌سازی JSON در دیتابیس:
    - اطمینان از اینکه فیلد `content` در دیتابیس همیشه به صورت رشته متنی ذخیره می‌شود (نه آرایه سنگین image_url).
    - حذف کلیدهای موقت جلسه (`image_data_urls`، `data_url`) و نگهداری متادیتای سبک در فیلد `attachments`.
    - تضمین وجود شناسه یکتای عددی `id` روی هر پیام جهت پشتیبانی از ویرایش و کوتاه‌سازی تاریخچه.
    """
    if not isinstance(messages, list):
        return []

    sanitized_list: List[Dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue

        msg_copy = dict(msg)

        # ۱. اگر content به صورت آرایه چندوجهی (text + image_url) بود، فقط بخش متنی را برای دیتابیس استخراج کن
        content_val = msg_copy.get("content", "")
        if isinstance(content_val, list):
            text_parts = [
                str(part.get("text", ""))
                for part in content_val
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            msg_copy["content"] = "\n".join(t for t in text_parts if t).strip()
        else:
            msg_copy["content"] = str(content_val or "")

        # ۲. حذف آرایه موقت تصاویر Base64 باکیفیت از دیکشنری پیام
        msg_copy.pop("image_data_urls", None)

        # ۳. استانداردسازی و سبک‌سازی لیست پیوست‌ها (attachments)
        raw_attachments = msg_copy.get("attachments")
        if isinstance(raw_attachments, list):
            clean_attachments = []
            for att in raw_attachments:
                clean_att = sanitize_attachment_metadata(att)
                if clean_att is not None:
                    clean_attachments.append(clean_att)
            if clean_attachments:
                msg_copy["attachments"] = clean_attachments
            else:
                msg_copy.pop("attachments", None)
        elif "attachments" in msg_copy:
            msg_copy.pop("attachments", None)

        sanitized_list.append(msg_copy)

    return _ensure_message_ids(sanitized_list)


def _normalize_loaded_messages(raw_messages_json: str) -> List[Dict[str, Any]]:
    """تبدیل ایمن رشته JSON پیام‌ها از دیتابیس به لیست استاندارد همراه با شناسه `id` و سازگاری عقب‌رو برای پیوست‌ها."""
    if not raw_messages_json:
        return []
    try:
        messages = json.loads(raw_messages_json)
        if not isinstance(messages, list):
            return []
        cleaned_msgs: List[Dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            if "attachments" in msg and not isinstance(msg["attachments"], list):
                msg["attachments"] = []
            cleaned_msgs.append(msg)
        return _ensure_message_ids(cleaned_msgs)
    except (json.JSONDecodeError, TypeError):
        return []


# ===================================================================
# بخش پنجم: مدیریت تاریخچه چت‌ها (Chats) و وضعیت پین گفتگوها
# ===================================================================

def _normalize_chat_row(row: sqlite3.Row) -> dict:
    """تبدیل یک ردیف جدول `chats` به دیکشنری استاندارد همراه با `is_pinned` (bool)، `pinned_at`، `updated_at` و `use_memory`."""
    chat = dict(row)
    chat["messages"] = _normalize_loaded_messages(chat.get("messages", ""))
    try:
        chat["last_memory_msg_id"] = int(chat.get("last_memory_msg_id") or 0)
    except (ValueError, TypeError):
        chat["last_memory_msg_id"] = 0

    raw_use_mem = chat.get("use_memory")
    try:
        chat["use_memory"] = 1 if raw_use_mem is None else (1 if int(raw_use_mem) else 0)
    except (ValueError, TypeError):
        chat["use_memory"] = 1

    raw_pinned = chat.get("is_pinned", 0)
    try:
        chat["is_pinned"] = bool(int(raw_pinned or 0))
    except (ValueError, TypeError):
        chat["is_pinned"] = bool(raw_pinned)

    pinned_at_val = chat.get("pinned_at")
    chat["pinned_at"] = str(pinned_at_val) if (chat["is_pinned"] and pinned_at_val) else None

    updated_at_val = chat.get("updated_at")
    chat["updated_at"] = str(updated_at_val) if updated_at_val else str(chat.get("created_at") or "")
    return chat


def load_chats() -> list:
    """
    تمام گفتگوهای ذخیره‌شده را برمی‌گرداند؛ گفتگوهای پین‌شده همواره در بالاترین بخش لیست
    و بر اساس جدیدترین زمان پین شدن (`pinned_at DESC`) و سپس سایر گفتگوها بر اساس جدیدترین زمان قرار می‌گیرند.
    """
    chats = []
    try:
        with _get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM chats ORDER BY is_pinned DESC, pinned_at DESC, COALESCE(updated_at, created_at) DESC"
            ).fetchall()
            for row in rows:
                chats.append(_normalize_chat_row(row))
    except sqlite3.Error:
        pass
    return chats


def get_chat_by_id(chat_id: str) -> Optional[dict]:
    """
    واکشی سریع و بهینه فقط یک گفتگو بر اساس شناسه (ID) از دیتابیس
    همراه با فیلدهای `is_pinned` (نوع bool) و `pinned_at`.
    جایگزین فراخوانی سنگین load_chats در پردازش‌های پس‌زمینه.
    """
    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if row:
                return _normalize_chat_row(row)
    except sqlite3.Error:
        pass
    return None


def set_chat_pinned(chat_id: str, pinned: bool) -> bool:
    """
    تنظیم وضعیت پین یک گفتگوی مشخص در جدول `chats`:
    - در حالت `pinned=True`: مقدار `is_pinned = 1` و `pinned_at` برابر زمان فعلی ISO ثبت می‌شود.
    - در حالت `pinned=False`: مقدار `is_pinned = 0` و `pinned_at = NULL` ثبت می‌شود.
    - نکته حیاتی: ستون `created_at` به هیچ وجه تغییر نمی‌کند تا هنگام برداشتن پین، گفتگو دقیقاً به
      جایگاه زمانی واقعی خود در لیست برگردد.
    - در صورت وجود ردیف و موفقیت عملیات، وضعیت نهایی (`bool(pinned)`) برگردانده می‌شود.
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return False

    target_state = bool(pinned)
    is_pinned_int = 1 if target_state else 0
    pinned_at_val = datetime.now().isoformat(timespec="seconds") if target_state else None

    try:
        with _get_connection() as conn:
            cursor = conn.execute(
                "UPDATE chats SET is_pinned = ?, pinned_at = ? WHERE id = ?",
                (is_pinned_int, pinned_at_val, clean_id)
            )
            conn.commit()
            if cursor.rowcount > 0:
                return target_state
    except sqlite3.Error:
        pass
    return False


def toggle_chat_pin(chat_id: str) -> bool:
    """
    معکوس‌سازی وضعیت پین یک گفتگو در دیتابیس SQLite و بازگرداندن وضعیت جدید
    (`True` برای پین‌شده و `False` برای غیرپین).
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return False

    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT is_pinned FROM chats WHERE id = ?",
                (clean_id,)
            ).fetchone()
            if row is None:
                return False
            current_pinned = bool(int(row["is_pinned"] or 0))
    except (sqlite3.Error, ValueError, TypeError):
        return False

    return set_chat_pinned(clean_id, not current_pinned)


def create_chat(
    language: str,
    model: str,
    title: str = "در حال تولید نام...",
    use_memory: int = 1
) -> dict:
    """یک گفتگوی جدید ساخته و همراه با وضعیت اختصاصی حافظه (`use_memory`) و پیش‌فرض پین در دیتابیس درج می‌کند."""
    chat_id = str(uuid.uuid4())
    created_at = datetime.now().isoformat(timespec="seconds")
    color = "#808080"
    use_memory_flag = 1 if use_memory else 0

    chat_dict = {
        "id": chat_id,
        "language": language,
        "model": model,
        "title": title,
        "color": color,
        "created_at": created_at,
        "updated_at": created_at,
        "messages": [],
        "last_memory_msg_id": 0,
        "use_memory": use_memory_flag,
        "is_pinned": False,
        "pinned_at": None,
    }

    try:
        with _get_connection() as conn:
            conn.execute(
                "INSERT INTO chats (id, language, model, title, color, created_at, messages, last_memory_msg_id, use_memory, is_pinned, pinned_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (chat_id, language, model, title, color, created_at, "[]", 0, use_memory_flag, 0, None, created_at)
            )
    except sqlite3.Error:
        pass

    return chat_dict


def update_chat(chat: dict) -> None:
    """
    فقط یک گفتگوی خاص را (بدون دست زدن به بقیه تاریخچه و بدون تغییر مقادیر `is_pinned` و `pinned_at`)
    در دیتابیس آپدیت می‌کند.
    - پیش از ذخیره‌سازی، متادیتای پیوست‌ها سبک‌سازی می‌شود تا رشته‌های سنگین Base64 وارد دیتابیس نشوند.
    - در هنگام Rollback خطای API یا ارسال مجدد پیام قبلی که طول لیست پیام‌ها کاهش می‌یابد،
      نشانگر `last_memory_msg_id` به صورت خودکار به سقف طول جدید پیام‌ها محدود می‌شود تا پیام‌های بعدی
      در همگام‌سازی حافظه از دست نروند.
    - در صورت وجود کلید `use_memory` در دیکشنری چت، وضعیت اختصاصی حافظه این گفتگو نیز همگام‌سازی می‌شود.
    """
    if not isinstance(chat, dict) or not chat.get("id"):
        return

    try:
        clean_messages = _sanitize_messages_for_storage(chat.get("messages", []))
        chat["messages"] = clean_messages
        msg_count = len(clean_messages)
        messages_json = "[]" if not clean_messages else json.dumps(clean_messages, ensure_ascii=False)
        has_use_memory = ("use_memory" in chat) and (chat.get("use_memory") is not None)
        with _get_connection() as conn:
            if has_use_memory:
                use_memory_flag = 1 if chat.get("use_memory") else 0
                conn.execute(
                    """
                    UPDATE chats
                    SET title = ?,
                        color = ?,
                        messages = ?,
                        last_memory_msg_id = MIN(COALESCE(last_memory_msg_id, 0), ?),
                        use_memory = ?
                    WHERE id = ?
                    """,
                    (
                        chat.get("title", "بدون عنوان"),
                        chat.get("color", "#808080"),
                        messages_json,
                        msg_count,
                        use_memory_flag,
                        chat["id"]
                    )
                )
            else:
                conn.execute(
                    """
                    UPDATE chats
                    SET title = ?,
                        color = ?,
                        messages = ?,
                        last_memory_msg_id = MIN(COALESCE(last_memory_msg_id, 0), ?)
                    WHERE id = ?
                    """,
                    (
                        chat.get("title", "بدون عنوان"),
                        chat.get("color", "#808080"),
                        messages_json,
                        msg_count,
                        chat["id"]
                    )
                )
    except sqlite3.Error:
        pass


def delete_chat(chat_id: str) -> None:
    """یک گفتگو را بر اساس ID از دیتابیس حذف می‌کند."""
    try:
        with _get_connection() as conn:
            conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
    except sqlite3.Error:
        pass


def cleanup_empty_chats(exclude_id: Optional[str] = None) -> List[str]:
    """
    پاکسازی خودکار تمام گفتگوهای بدون پیام (خالی و رهاشده) از پایگاه داده SQLite.
    - با اجرای کوئری بهینه، رکوردهایی را که مقدار ستون `messages` آن‌ها برابر با آرایه خالی ('[]')،
      رشته خالی یا NULL است شناسایی و حذف می‌کند.
    - پارامتر `exclude_id` تضمین می‌کند گفتگویی که هم‌اکنون در پنجره فعال باز است به اشتباه حذف نشود.
    - خروجی: لیست شناسه‌های (chat_id) حذف‌شده برای همگام‌سازی احتمالی با لایه رابط کاربری.
    """
    deleted_ids: List[str] = []
    try:
        with _get_connection() as conn:
            if exclude_id:
                rows = conn.execute(
                    """
                    SELECT id, messages FROM chats
                    WHERE id != ?
                      AND (messages IS NULL OR TRIM(messages) = '' OR TRIM(messages) = '[]')
                    """,
                    (str(exclude_id),)
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, messages FROM chats
                    WHERE messages IS NULL OR TRIM(messages) = '' OR TRIM(messages) = '[]'
                    """
                ).fetchall()

            for row in rows:
                cid = row["id"]
                if cid:
                    deleted_ids.append(cid)

            if deleted_ids:
                placeholders = ",".join("?" for _ in deleted_ids)
                conn.execute(
                    f"DELETE FROM chats WHERE id IN ({placeholders})",
                    tuple(deleted_ids)
                )
    except sqlite3.Error:
        pass

    return deleted_ids


# ===================================================================
# بخش پنجم (الف): ویرایش پیام کاربر و کوتاه‌سازی اتمیک تاریخچه (Edit & Resend)
# - تضمین شناسه یکتای هر پیام (`id`) هنگام خواندن و افزودن پیام جدید
# - شمارش دقیق پیام‌های بعدی (`get_trailing_messages_info`) جهت سیاست تایید هوشمند
# - ویرایش اتمیک پیام کاربر و حذف پیام‌های پس از آن (`update_user_message_and_truncate`)
#   با حفظ کامل پیوست‌ها، وضعیت پین، عنوان و رنگ گفتگو
# ===================================================================

def get_chat_messages(chat_id: str) -> List[Dict[str, Any]]:
    """
    واکشی فهرست استاندارد پیام‌های یک گفتگو شامل شناسه یکتای عددی (`id`)، نقش (`role`)،
    متن خام (`content`) و متادیتای پیوست‌ها (`attachments`).
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return []
    chat = get_chat_by_id(clean_id)
    if not chat:
        return []
    messages = chat.get("messages", [])
    return list(messages) if isinstance(messages, list) else []


# نام معادل برای سازگاری کامل با مستندات فنی
get_messages = get_chat_messages


def add_message(chat_id: str, message: Dict[str, Any]) -> int:
    """
    درج اتمیک یک پیام جدید در انتهای فهرست پیام‌های گفتگوی مشخص و بازگرداندن شناسه عددی یکتای
    ساخته‌شده (`message_id`) تا لایه رابط کاربری بلافاصله پس از ارسال پیام به شناسه واقعی آن دسترسی داشته باشد.
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id or not isinstance(message, dict):
        return 0

    now_iso = datetime.now().isoformat(timespec="seconds")
    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT messages FROM chats WHERE id = ?",
                (clean_id,),
            ).fetchone()
            if row is None:
                return 0

            messages = _normalize_loaded_messages(row["messages"])
            next_id = max((int(m.get("id") or 0) for m in messages), default=0) + 1

            new_msg = dict(message)
            new_msg["id"] = next_id
            new_msg.setdefault("created_at", now_iso)
            messages.append(new_msg)

            clean_messages = _sanitize_messages_for_storage(messages)
            assigned_id = int(clean_messages[-1].get("id") or next_id) if clean_messages else 0

            conn.execute(
                "UPDATE chats SET messages = ?, updated_at = ? WHERE id = ?",
                (json.dumps(clean_messages, ensure_ascii=False), now_iso, clean_id),
            )
            return assigned_id
    except sqlite3.Error:
        return 0


# نام معادل برای سازگاری کامل با مستندات فنی
save_message = add_message


def _find_message_index_by_id(messages: List[Dict[str, Any]], message_id: int) -> int:
    """
    یافتن اندیس (۰-مبنا) پیام متناظر با `message_id` در فهرست پیام‌های نرمال‌شده یک گفتگو.
    از تطبیق ایمن با `_parse_positive_int_id` و مسیر جایگزین برای شناسه‌های ترتیبی ۱-مبنا پشتیبانی می‌کند.
    """
    target_id = _parse_positive_int_id(message_id)
    if target_id <= 0 or not isinstance(messages, list):
        return -1

    for idx, msg in enumerate(messages):
        if isinstance(msg, dict) and _parse_positive_int_id(msg.get("id")) == target_id:
            return idx

    # مسیر جایگزین ایمن برای پیام‌های قدیمی که شناسه ترتیبی (۱-مبنا) داشته‌اند
    fallback_idx = target_id - 1
    if 0 <= fallback_idx < len(messages) and isinstance(messages[fallback_idx], dict):
        if _parse_positive_int_id(messages[fallback_idx].get("id")) == 0:
            return fallback_idx

    return -1


def get_trailing_messages_info(chat_id: str, message_id: int) -> Dict[str, int]:
    """
    بررسی پیام‌های ثبت‌شده پس از `message_id` در یک گفتگو برای سیاست تایید هوشمند:
    - `total_after`: تعداد کل پیام‌های پس از این پیام (`id > message_id`).
    - `user_turns_after`: تعداد پیام‌های کاربر (`role == 'user'`) پس از این پیام.
    """
    clean_id = str(chat_id or "").strip()
    if not clean_id:
        return {"total_after": 0, "user_turns_after": 0}

    messages = get_chat_messages(clean_id)
    target_idx = _find_message_index_by_id(messages, message_id)
    if target_idx < 0:
        return {"total_after": 0, "user_turns_after": 0}

    trailing_slice = messages[target_idx + 1 :]
    total_after = len(trailing_slice)
    user_turns_after = sum(
        1
        for m in trailing_slice
        if isinstance(m, dict) and str(m.get("role", "")).strip().lower() == "user"
    )
    return {
        "total_after": total_after,
        "user_turns_after": user_turns_after,
    }


def _merge_edited_text_with_existing_attached_files(
    original_content: str,
    new_user_text: str,
) -> str:
    """
    حفظ خودکار بلوک‌های `<attached_file ...>...</attached_file>` موجود در پیام اصلی کاربر
    هنگام ویرایش متن، تا محتوای فایل‌های کد/متن/PDF پیوست‌شده به آن پیام هرگز در ویرایش از دست نروند.
    """
    cleaned_new = str(new_user_text or "").strip()
    if "<attached_file" in cleaned_new.lower():
        return cleaned_new

    existing_blocks = _ATTACHED_FILE_BLOCK_RE.findall(str(original_content or ""))
    if not existing_blocks:
        return cleaned_new

    files_section = "\n\n".join(b.strip() for b in existing_blocks if b.strip())
    if cleaned_new:
        return f"{cleaned_new}\n\n{files_section}"
    return f"لطفاً فایل(های) پیوست‌شده زیر را بررسی کن:\n\n{files_section}"


def update_user_message_and_truncate(
    chat_id: str,
    message_id: int,
    new_content: str,
) -> Dict[str, Any]:
    """
    ویرایش اتمیک متن یک پیام کاربر و حذف کامل پاسخ قبلی و تمامی پیام‌های پس از آن در یک تراکنش SQLite:
    ۱. بررسی وجود پیام در `chat_id` و اطمینان از اینکه نقش آن دقیقاً `user` است (در غیر این صورت `ValueError`).
    ۲. به‌روزرسانی صرفاً متن پیام (`content`) با حفظ کامل پیوست‌های فایل/تصویر (`attachments` و تگ‌های `<attached_file>`)،
       نقش و زمان ایجاد اصلی پیام.
    ۳. حذف تمامی پیام‌های پس از `message_id` (`id > message_id`) و تنظیم ایمن `last_memory_msg_id`
       برای همگام‌سازی مجدد پیام ویرایش‌شده در حافظه میان‌چتی.
    ۴. به‌روزرسانی `updated_at` در جدول `chats` بدون دست زدن به `is_pinned`، `pinned_at`، رنگ یا عنوان دستی گفتگو.
    ۵. بازگرداندن دیکشنری شامل اطلاعات پیام ویرایش‌شده (از جمله پیوست‌های حفظ‌شده) و `deleted_count`.
    """
    clean_chat_id = str(chat_id or "").strip()
    if not clean_chat_id:
        raise ValueError("شناسه گفتگو نامعتبر است.")

    try:
        target_msg_id = int(message_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("شناسه پیام برای ویرایش نامعتبر است.") from exc

    cleaned_text = str(new_content or "").strip()
    now_iso = datetime.now().isoformat(timespec="seconds")

    with _get_connection() as conn:
        row = conn.execute(
            "SELECT id, messages FROM chats WHERE id = ?",
            (clean_chat_id,),
        ).fetchone()
        if row is None:
            raise ValueError("گفتگوی مورد نظر در پایگاه داده یافت نشد.")

        messages = _normalize_loaded_messages(row["messages"])
        target_idx = _find_message_index_by_id(messages, target_msg_id)
        if target_idx < 0:
            raise ValueError("پیام مورد نظر در این گفتگو یافت نشد.")

        target_msg = messages[target_idx]
        if str(target_msg.get("role", "")).strip().lower() != "user":
            raise ValueError("تنها پیام‌های ارسال‌شده توسط کاربر قابل ویرایش هستند.")

        existing_attachments = target_msg.get("attachments")
        has_attachments = isinstance(existing_attachments, list) and len(existing_attachments) > 0
        original_content = str(target_msg.get("content", "") or "")
        has_attached_blocks = bool(_ATTACHED_FILE_BLOCK_RE.search(original_content))

        if not cleaned_text and not has_attachments and not has_attached_blocks:
            raise ValueError("متن پیام نمی‌تواند خالی باشد.")

        final_content = _merge_edited_text_with_existing_attached_files(original_content, cleaned_text)

        # به‌روزرسانی صرفاً ستون/کلید متن پیام با حفظ کامل پیوست‌ها، نقش، شناسه و سایر متادیتای پیام
        edited_msg = dict(target_msg)
        edited_msg["content"] = final_content

        # حذف کامل پاسخ قبلی مدل و تمام پیام‌های بعدی گفتگو
        deleted_count = max(0, len(messages) - (target_idx + 1))
        truncated_messages = messages[:target_idx] + [edited_msg]
        sanitized_messages = _sanitize_messages_for_storage(truncated_messages)
        persisted_edited_msg = dict(sanitized_messages[target_idx])

        # به‌روزرسانی اتمی پیام‌ها، updated_at و محدود کردن نشانگر حافظه میان‌چتی بدون تغییر پین/رنگ/عنوان
        conn.execute(
            """
            UPDATE chats
            SET messages = ?,
                updated_at = ?,
                last_memory_msg_id = MIN(COALESCE(last_memory_msg_id, 0), ?)
            WHERE id = ?
            """,
            (
                json.dumps(sanitized_messages, ensure_ascii=False),
                now_iso,
                target_idx,
                clean_chat_id,
            ),
        )

    return {
        "chat_id": clean_chat_id,
        "message_id": int(persisted_edited_msg.get("id") or target_msg_id),
        "message_index": target_idx,
        "message": persisted_edited_msg,
        "attachments": list(persisted_edited_msg.get("attachments", []))
        if isinstance(persisted_edited_msg.get("attachments"), list)
        else [],
        "deleted_count": deleted_count,
        "remaining_count": len(sanitized_messages),
        "updated_at": now_iso,
    }


# ===================================================================
# بخش پنجم (ب): موتور جستجوی پیشرفته و فیلتردار گفتگوها (Advanced Search)
# - نرمال‌سازی کامل متون فارسی/عربی و انگلیسی (غیرحساس به بزرگی و کوچکی حروف)
# - جستجوی ترکیبی در سه دامنه (all / title / content) بدون تکرار گفتگو در خروجی
# - فیلتر بر اساس زبان برنامه‌نویسی و موضوع (متصل به نگاشت رنگ موضوعات پروژه)
# - استخراج خلاصه تطابق (~۱۰۰ کاراکتر پیرامون اولین تطابق) و رتبه‌بندی هوشمند نتایج
# ===================================================================

def _resolve_chat_topic_name(color_hex: Any) -> str:
    """تبدیل کد رنگ ذخیره‌شده گفتگو به نام فارسی موضوع متناظر."""
    cleaned = str(color_hex or "").strip().lower()
    if not cleaned:
        return "نامشخص / عمومی"
    return _COLOR_TO_TOPIC.get(cleaned, "نامشخص / عمومی")


def _extract_message_plain_text(msg: Dict[str, Any]) -> str:
    """استخراج ایمن متن قابل جستجو از یک دیکشنری پیام (متنی یا چندوجهی)."""
    content = msg.get("content", "")
    if isinstance(content, list):
        parts = [
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        return "\n".join(p for p in parts if p)
    return str(content or "")


def _match_text_with_position(
    raw_text: str,
    norm_query: str,
) -> Tuple[bool, int]:
    """
    بررسی تطابق یک متن با عبارت جستجوی نرمال‌شده و بازگرداندن `(is_match, orig_start_pos)`.
    ابتدا تطابق دقیق عبارت کامل بررسی می‌شود؛ در صورت عبارت چندکلمه‌ای، اگر تمام کلمات
    عبارت در متن وجود داشته باشند نیز به‌عنوان تطابق معتبر پذیرفته می‌شود.
    """
    if not raw_text or not norm_query:
        return False, -1

    norm_text, idx_map = _normalize_search_text_with_map(raw_text)
    if not norm_text or not idx_map:
        return False, -1

    pos = norm_text.find(norm_query)
    if pos != -1:
        orig_pos = idx_map[pos] if pos < len(idx_map) else 0
        return True, orig_pos

    if " " in norm_query:
        tokens = [tok for tok in norm_query.split(" ") if tok]
        if len(tokens) > 1 and all(tok in norm_text for tok in tokens):
            first_pos = min(norm_text.find(tok) for tok in tokens)
            orig_pos = idx_map[first_pos] if 0 <= first_pos < len(idx_map) else 0
            return True, orig_pos

    return False, -1


def _build_matched_snippet(
    raw_text: str,
    match_pos: int,
    query_len: int,
    max_chars: int = 100,
) -> str:
    """
    ساخت خلاصه خوانا حدود ۱۰۰ کاراکتر پیرامون اولین موقعیت تطابق در متن پیام
    با حفظ یکپارچگی کاراکترها و حذف خطوط خالی مزاحم.
    """
    if not raw_text:
        return ""

    safe_pos = max(0, min(match_pos, max(0, len(raw_text) - 1)))
    before_ctx = 36
    after_ctx = max(max_chars - before_ctx, query_len + 24)

    start_idx = max(0, safe_pos - before_ctx)
    end_idx = min(len(raw_text), safe_pos + max(1, query_len) + after_ctx)

    # تنظیم ملایم ابتدای برش به مرز کلمه در صورت نزدیک بودن فاصله
    if start_idx > 0:
        space_after = raw_text.find(" ", start_idx, safe_pos)
        if space_after != -1 and (space_after - start_idx) <= 14:
            start_idx = space_after + 1

    raw_slice = raw_text[start_idx:end_idx]
    compact_slice = re.sub(r"\s+", " ", raw_slice).strip()

    if len(compact_slice) > max_chars + 15:
        compact_slice = compact_slice[: max_chars + 12].rstrip()

    prefix = "..." if start_idx > 0 else ""
    suffix = "..." if end_idx < len(raw_text) else ""
    return f"{prefix}{compact_slice}{suffix}"


def _matches_topic_filter(chat_color: str, topic_filter: str) -> bool:
    """بررسی انطباق رنگ/موضوع یک گفتگو با فیلتر موضوع انتخاب‌شده توسط کاربر."""
    clean_filter = str(topic_filter or "").strip()
    if not clean_filter:
        return True

    norm_filter = _normalize_search_text(clean_filter)
    chat_color_low = str(chat_color or "#808080").strip().lower()
    chat_topic_name = _resolve_chat_topic_name(chat_color_low)

    # ۱. تطابق مستقیم بر اساس نام فارسی موضوع
    if _normalize_search_text(chat_topic_name) == norm_filter:
        return True

    # ۲. تطابق بر اساس کد رنگ متناظر با نام موضوع یا کد رنگ مستقیم
    if clean_filter.lower() == chat_color_low:
        return True

    mapped_hex = _TOPIC_COLORS.get(clean_filter, "").lower()
    if not mapped_hex:
        for t_name, t_hex in _TOPIC_COLORS.items():
            if _normalize_search_text(t_name) == norm_filter:
                mapped_hex = t_hex.lower()
                break

    if mapped_hex and chat_color_low == mapped_hex:
        return True

    return False


def search_chats(
    query: str = "",
    scope: str = "all",
    language: Optional[str] = None,
    topic: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """
    موتور جستجوی پیشرفته و ترکیبی گفتگوها در جدول `chats` و پیام‌های JSON داخل آن:
    - پشتیبانی از فیلتر زبان و موضوع حتی زمانی که `query` خالی باشد.
    - پشتیبانی از سه دامنه: `"all"` (عنوان و متن)، `"title"` (فقط عنوان) و `"content"` (فقط متن پیام‌ها).
    - نرمال‌سازی فارسی/عربی و انگلیسی (غیرحساس به بزرگی و کوچکی حروف).
    - حذف تکرار گفتگوها همراه با شمارش پیام‌های منطبق (`match_count`) و استخراج خلاصه ~۱۰۰ کاراکتری (`matched_snippet`).
    - رتبه‌بندی هوشمند: ۱. تطابق عنوان، ۲. تعداد تطابق در متن، ۳. وضعیت پین، ۴. جدیدترین زمان.
    """
    clean_scope = str(scope or "all").strip().lower()
    if clean_scope not in ("all", "title", "content"):
        clean_scope = "all"

    clean_query = str(query or "").strip()
    norm_query = _normalize_search_text(clean_query)
    clean_lang = str(language or "").strip()
    clean_topic = str(topic or "").strip()

    try:
        safe_limit = max(1, int(limit or 100))
    except (ValueError, TypeError):
        safe_limit = 100

    results: List[Dict[str, Any]] = []

    try:
        where_clauses: List[str] = []
        params: List[Any] = []

        if clean_lang:
            where_clauses.append("ccr_norm(COALESCE(language, '')) = ?")
            params.append(_normalize_search_text(clean_lang))

        # پیش‌فیلتر سریع در سطح SQLite برای دامنه «فقط عنوان» در عبارت‌های تک‌کلمه‌ای
        if norm_query and clean_scope == "title" and " " not in norm_query:
            where_clauses.append("INSTR(ccr_norm(COALESCE(title, '')), ?) > 0")
            params.append(norm_query)

        sql = "SELECT * FROM chats"
        if where_clauses:
            sql += " WHERE " + " AND ".join(where_clauses)
        sql += " ORDER BY is_pinned DESC, pinned_at DESC, COALESCE(updated_at, created_at) DESC"

        with _get_connection() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()

        for row in rows:
            chat = _normalize_chat_row(row)
            chat_color = str(chat.get("color") or "#808080")

            if clean_topic and not _matches_topic_filter(chat_color, clean_topic):
                continue

            chat_title = str(chat.get("title") or "بدون عنوان")
            chat_lang = str(chat.get("language") or "")
            chat_topic = _resolve_chat_topic_name(chat_color)

            match_in_title = False
            match_count = 0
            matched_snippet = ""
            matched_message_id: Optional[int] = None

            if norm_query:
                if clean_scope in ("all", "title"):
                    match_in_title, _ = _match_text_with_position(chat_title, norm_query)

                if clean_scope in ("all", "content"):
                    messages = chat.get("messages", [])
                    for msg_idx, msg in enumerate(messages):
                        if not isinstance(msg, dict):
                            continue
                        msg_role = str(msg.get("role", "")).strip().lower()
                        if msg_role not in ("user", "assistant"):
                            continue

                        msg_text = _extract_message_plain_text(msg)
                        if not msg_text:
                            continue

                        is_msg_match, match_pos = _match_text_with_position(msg_text, norm_query)
                        if is_msg_match:
                            match_count += 1
                            if not matched_snippet:
                                matched_snippet = _build_matched_snippet(
                                    msg_text,
                                    match_pos,
                                    len(clean_query),
                                    max_chars=100,
                                )
                                matched_message_id = msg_idx

                if not match_in_title and match_count == 0:
                    continue

            results.append({
                "chat_id": chat["id"],
                "title": chat_title,
                "language": chat_lang,
                "topic": chat_topic,
                "color": chat_color,
                "is_pinned": bool(chat.get("is_pinned", False)),
                "pinned_at": chat.get("pinned_at"),
                "updated_at": str(chat.get("updated_at") or chat.get("created_at") or ""),
                "match_in_title": match_in_title,
                "match_count": match_count,
                "matched_snippet": matched_snippet,
                "matched_message_id": matched_message_id,
            })

    except sqlite3.Error:
        return []

    # رتبه‌بندی هوشمند نتایج: ۱. تطابق عنوان، ۲. تعداد تطابق متن، ۳. وضعیت پین، ۴. جدیدترین زمان
    results.sort(
        key=lambda r: (
            1 if r["match_in_title"] else 0,
            int(r["match_count"]),
            1 if r["is_pinned"] else 0,
            str(r.get("pinned_at") or "") if r["is_pinned"] else "",
            str(r.get("updated_at") or ""),
        ),
        reverse=True,
    )

    return results[:safe_limit]


def get_search_filter_options() -> Dict[str, Any]:
    """
    استخراج فهرست یکتا و مرتب زبان‌های برنامه‌نویسی موجود در دیتابیس و فهرست موضوعات
    استاندارد پروژه (ترکیب‌شده با رنگ‌های موجود در دیتابیس) برای پر کردن منوهای فیلتر پنجره جستجو.
    """
    languages_map: Dict[str, str] = {}
    extra_colors: List[str] = []

    try:
        with _get_connection() as conn:
            lang_rows = conn.execute(
                "SELECT DISTINCT language FROM chats WHERE language IS NOT NULL AND TRIM(language) != ''"
            ).fetchall()
            for r in lang_rows:
                raw_lang = str(r["language"] or "").strip()
                if raw_lang:
                    norm_key = raw_lang.lower()
                    if norm_key not in languages_map:
                        languages_map[norm_key] = raw_lang

            color_rows = conn.execute(
                "SELECT DISTINCT color FROM chats WHERE color IS NOT NULL AND TRIM(color) != ''"
            ).fetchall()
            for r in color_rows:
                raw_color = str(r["color"] or "").strip().lower()
                if raw_color and raw_color not in _COLOR_TO_TOPIC and raw_color not in extra_colors:
                    extra_colors.append(raw_color)
    except sqlite3.Error:
        pass

    sorted_languages = sorted(languages_map.values(), key=lambda s: s.lower())

    topics: List[Dict[str, str]] = [
        {"name": topic_name, "color": hex_code, "value": topic_name}
        for topic_name, hex_code in _TOPIC_COLORS.items()
    ]
    for custom_hex in extra_colors:
        topics.append({"name": custom_hex, "color": custom_hex, "value": custom_hex})

    return {
        "languages": sorted_languages,
        "topics": topics,
    }


# ===================================================================
# بخش ششم: مدیریت وضعیت تعاملی پیام‌ها و پیوست‌ها (UI State & Attachments)
# ===================================================================

def get_message_attachments(chat_id: str, msg_idx: int) -> List[Dict[str, Any]]:
    """واکشی لیست متادیتای فایل‌های پیوست‌شده به یک پیام خاص از دیتابیس."""
    chat = get_chat_by_id(chat_id)
    if not chat:
        return []
    messages = chat.get("messages", [])
    if 0 <= msg_idx < len(messages):
        attachments = messages[msg_idx].get("attachments", [])
        return attachments if isinstance(attachments, list) else []
    return []


def update_message_attachments(chat_id: str, msg_idx: int, attachments: list) -> bool:
    """ذخیره یا به‌روزرسانی متادیتای سبک فایل‌های پیوست یک پیام خاص در دیتابیس SQLite."""
    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT messages FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if not row:
                return False

            messages = _normalize_loaded_messages(row["messages"])
            if msg_idx < 0 or msg_idx >= len(messages):
                return False

            clean_attachments = [
                c for c in (sanitize_attachment_metadata(a) for a in (attachments or []))
                if c is not None
            ]
            if clean_attachments:
                messages[msg_idx]["attachments"] = clean_attachments
            else:
                messages[msg_idx].pop("attachments", None)

            conn.execute(
                "UPDATE chats SET messages = ? WHERE id = ?",
                (json.dumps(messages, ensure_ascii=False), chat_id)
            )
            return True
    except sqlite3.Error:
        return False


def get_message_ui_state(chat_id: str, msg_idx: int) -> dict:
    """
    خواندن وضعیت تعاملی یک پیام خاص (مانند تسک‌های تیک‌خورده در چک‌لیست یا فرم‌های ارسال‌شده)
    از داخل رکورد پیام در دیتابیس SQLite.
    """
    chat = get_chat_by_id(chat_id)
    if not chat:
        return {}
    messages = chat.get("messages", [])
    if 0 <= msg_idx < len(messages):
        state = messages[msg_idx].get("ui_state", {})
        return state if isinstance(state, dict) else {}
    return {}


def get_message_ui_data(chat_id: str, msg_idx: int) -> dict:
    """
    خواندن ساختار داده‌های Generative UI یک پیام خاص (از جمله چک‌لیست، کارت‌ها و درخت معماری)
    از داخل رکورد پیام در دیتابیس SQLite.
    """
    chat = get_chat_by_id(chat_id)
    if not chat:
        return {}
    messages = chat.get("messages", [])
    if 0 <= msg_idx < len(messages):
        ui_data = messages[msg_idx].get("ui_data", {})
        return ui_data if isinstance(ui_data, dict) else {}
    return {}


def get_message_checklist_items(chat_id: str, msg_idx: int) -> List[Dict[str, Any]]:
    """
    استخراج فهرست استاندارد آیتم‌های چک‌لیست یک پیام به همراه وضعیت دقیق تیک‌خوردگی (`checked`)
    از ترکیب `ui_data["checklist"]` و `ui_state["checked_tasks"]` ذخیره‌شده در SQLite
    جهت استفاده مستقیم در خروجی مارک‌داون غنی‌شده (`.md`).
    """
    chat = get_chat_by_id(chat_id)
    if not chat:
        return []
    messages = chat.get("messages", [])
    if msg_idx < 0 or msg_idx >= len(messages):
        return []

    msg = messages[msg_idx]
    if not isinstance(msg, dict):
        return []

    ui_data = msg.get("ui_data", {})
    if not isinstance(ui_data, dict):
        return []

    raw_checklist = ui_data.get("checklist", [])
    if not isinstance(raw_checklist, list) or not raw_checklist:
        return []

    ui_state = msg.get("ui_state", {})
    if not isinstance(ui_state, dict):
        ui_state = {}

    has_saved_state = "checked_tasks" in ui_state and isinstance(ui_state.get("checked_tasks"), list)
    checked_ids = {str(cid) for cid in ui_state.get("checked_tasks", []) if cid is not None} if has_saved_state else set()

    items: List[Dict[str, Any]] = []
    for idx, task in enumerate(raw_checklist):
        if isinstance(task, dict):
            task_id = str(task.get("id", f"task_{idx}"))
            title = str(task.get("title") or task.get("text") or "").strip()
            default_checked = bool(task.get("checked", False))
        else:
            task_id = f"task_{idx}"
            title = str(task or "").strip()
            default_checked = False

        if not title:
            continue

        is_checked = (task_id in checked_ids) if has_saved_state else default_checked
        items.append({
            "id": task_id,
            "title": title,
            "checked": is_checked,
        })

    return items


def update_message_ui_state(chat_id: str, msg_idx: int, ui_state: dict) -> bool:
    """
    به‌روزرسانی اتمی وضعیت تعاملی یک پیام خاص (و نسخه/Variant فعال آن) در دیتابیس SQLite
    بدون نیاز به ارسال پرامپت جدید یا بازنویسی سایر چت‌ها.
    """
    if not isinstance(ui_state, dict):
        return False

    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT messages FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if not row:
                return False

            messages = json.loads(row["messages"]) if row["messages"] else []
            if msg_idx < 0 or msg_idx >= len(messages):
                return False

            msg = messages[msg_idx]
            msg["ui_state"] = ui_state

            # همگام‌سازی وضعیت تعاملی با نسخه (Variant) فعال پیام
            if "variants" in msg and isinstance(msg["variants"], list):
                curr_v = msg.get("current_variant_idx", 0)
                if 0 <= curr_v < len(msg["variants"]):
                    msg["variants"][curr_v]["ui_state"] = ui_state

            conn.execute(
                "UPDATE chats SET messages = ? WHERE id = ?",
                (json.dumps(messages, ensure_ascii=False), chat_id)
            )
            return True
    except (sqlite3.Error, json.JSONDecodeError):
        return False


def update_message_ui_data(chat_id: str, msg_idx: int, ui_data: dict) -> bool:
    """
    ذخیره یا به‌روزرسانی ساختار خام کامپوننت‌های Generative UI (کارت‌ها، چک‌لیست، فرم و چیپ‌ها)
    در رکورد پیام و نسخه فعال آن داخل دیتابیس.
    """
    if not isinstance(ui_data, dict):
        return False

    try:
        with _get_connection() as conn:
            row = conn.execute("SELECT messages FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if not row:
                return False

            messages = json.loads(row["messages"]) if row["messages"] else []
            if msg_idx < 0 or msg_idx >= len(messages):
                return False

            msg = messages[msg_idx]
            msg["ui_data"] = ui_data

            if "variants" in msg and isinstance(msg["variants"], list):
                curr_v = msg.get("current_variant_idx", 0)
                if 0 <= curr_v < len(msg["variants"]):
                    msg["variants"][curr_v]["ui_data"] = ui_data

            conn.execute(
                "UPDATE chats SET messages = ? WHERE id = ?",
                (json.dumps(messages, ensure_ascii=False), chat_id)
            )
            return True
    except (sqlite3.Error, json.JSONDecodeError):
        return False


# ===================================================================
# بخش هفتم: مدیریت وضعیت، تنظیمات ایزوله و محافظ استارتاپ افزونه‌ها (Plugins)
# - جدول plugins_state برای نگهداری وضعیت فعال/غیرفعال/خطا و متن آخرین خطا
# - جدول plugin_settings برای نگهداری کلید/مقدارهای ایزوله به ازای هر plugin_id
# - کلید crash_guard_loading_plugin در جدول settings برای دفاع در برابر Crash-Loop
# ===================================================================

def get_all_plugin_states() -> Dict[str, Dict[str, Any]]:
    """
    واکشی وضعیت تمامی افزونه‌های ثبت‌شده از جدول `plugins_state`.
    خروجی دیکشنری با کلید `plugin_id` شامل فیلدهای `enabled`، `status`، `last_error` و `installed_at` است.
    """
    states: Dict[str, Dict[str, Any]] = {}
    try:
        with _get_connection() as conn:
            rows = conn.execute(
                "SELECT plugin_id, enabled, status, last_error, installed_at FROM plugins_state"
            ).fetchall()
            for row in rows:
                pid = str(row["plugin_id"] or "").strip()
                if not pid:
                    continue
                raw_enabled = row["enabled"]
                try:
                    enabled_val = 1 if raw_enabled is None else (1 if int(raw_enabled) else 0)
                except (ValueError, TypeError):
                    enabled_val = 1
                states[pid] = {
                    "plugin_id": pid,
                    "enabled": enabled_val,
                    "status": str(row["status"] or "ok"),
                    "last_error": str(row["last_error"] or ""),
                    "installed_at": str(row["installed_at"] or ""),
                }
    except sqlite3.Error:
        pass
    return states


def upsert_plugin_state(
    plugin_id: str,
    enabled: bool = True,
    status: str = "ok",
    last_error: str = "",
    installed_at: Optional[str] = None,
) -> bool:
    """
    ثبت یا به‌روزرسانی اتمی وضعیت یک افزونه در جدول `plugins_state`.
    در صورتی که `installed_at` ارسال نشود، مقدار قبلی (در صورت وجود) حفظ شده و برای رکورد جدید
    زمان فعلی درج می‌گردد.
    """
    clean_pid = str(plugin_id or "").strip()
    if not clean_pid:
        return False

    enabled_flag = 1 if enabled else 0
    clean_status = str(status or "ok").strip().lower() or "ok"
    clean_error = str(last_error or "")

    try:
        with _get_connection() as conn:
            final_installed_at = str(installed_at).strip() if installed_at else ""
            if not final_installed_at:
                existing = conn.execute(
                    "SELECT installed_at FROM plugins_state WHERE plugin_id = ?",
                    (clean_pid,)
                ).fetchone()
                if existing and existing["installed_at"]:
                    final_installed_at = str(existing["installed_at"])
                else:
                    final_installed_at = datetime.now().isoformat(timespec="seconds")

            conn.execute(
                """
                INSERT OR REPLACE INTO plugins_state (plugin_id, enabled, status, last_error, installed_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (clean_pid, enabled_flag, clean_status, clean_error, final_installed_at)
            )
        return True
    except sqlite3.Error:
        return False


def delete_plugin_data(plugin_id: str) -> bool:
    """
    پاک‌سازی کامل و هم‌زمان داده‌های یک افزونه از هر دو جدول `plugins_state` و `plugin_settings`
    (و پاک کردن کلید محافظ استارتاپ در صورت اشاره به همین افزونه).
    """
    clean_pid = str(plugin_id or "").strip()
    if not clean_pid:
        return False

    try:
        with _get_connection() as conn:
            conn.execute("DELETE FROM plugins_state WHERE plugin_id = ?", (clean_pid,))
            conn.execute("DELETE FROM plugin_settings WHERE plugin_id = ?", (clean_pid,))
            conn.execute(
                "DELETE FROM settings WHERE key = ? AND value = ?",
                (CRASH_GUARD_LOADING_PLUGIN_KEY, clean_pid)
            )
        return True
    except sqlite3.Error:
        return False


def get_plugin_setting(plugin_id: str, key: str, default: Any = None) -> Any:
    """
    خواندن یک کلید تنظیمات ایزوله برای افزونه مشخص از جدول `plugin_settings`.
    مقادیر ذخیره‌شده به‌صورت JSON به‌طور خودکار به نوع داده اصلی پایتون (bool, int, dict, list, str)
    تبدیل می‌شوند و در صورت نبود کلید، مقدار `default` برگردانده می‌شود.
    """
    clean_pid = str(plugin_id or "").strip()
    clean_key = str(key or "").strip()
    if not clean_pid or not clean_key:
        return default

    try:
        with _get_connection() as conn:
            row = conn.execute(
                "SELECT value FROM plugin_settings WHERE plugin_id = ? AND key = ?",
                (clean_pid, clean_key)
            ).fetchone()
            if row is None:
                return default
            raw_val = row["value"]
            if raw_val is None:
                return default
            try:
                return json.loads(raw_val)
            except (json.JSONDecodeError, TypeError):
                return raw_val
    except sqlite3.Error:
        return default


def set_plugin_setting(plugin_id: str, key: str, value: Any) -> bool:
    """
    ذخیره یا به‌روزرسانی یک کلید تنظیمات ایزوله برای افزونه مشخص در جدول `plugin_settings`.
    """
    clean_pid = str(plugin_id or "").strip()
    clean_key = str(key or "").strip()
    if not clean_pid or not clean_key:
        return False

    try:
        serialized = json.dumps(value, ensure_ascii=False)
    except TypeError:
        serialized = json.dumps(str(value), ensure_ascii=False)

    try:
        with _get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO plugin_settings (plugin_id, key, value) VALUES (?, ?, ?)",
                (clean_pid, clean_key, serialized)
            )
        return True
    except sqlite3.Error:
        return False


def get_crash_guard_loading_plugin() -> str:
    """خواندن شناسه افزونه‌ای که در لحظه شروع بارگذاری در کلید `crash_guard_loading_plugin` ثبت شده است."""
    return get_setting(CRASH_GUARD_LOADING_PLUGIN_KEY, "").strip()


def set_crash_guard_loading_plugin(plugin_id: str) -> None:
    """
    ثبت یا پاک کردن شناسه افزونه در حال بارگذاری در جدول `settings` تحت کلید
    `crash_guard_loading_plugin` جهت پیشگیری از حلقه کرش در استارتاپ (Crash-Loop Guard).
    """
    set_setting(CRASH_GUARD_LOADING_PLUGIN_KEY, str(plugin_id or "").strip())


# ===================================================================
# بخش هشتم: آماده‌سازی ایمن دیتابیس پیش از به‌روزرسانی آفلاین (Offline Update)
# - یکپارچه‌سازی تراکنش‌های معلق WAL در فایل اصلی .db
# - بستن قطعی تمام کانکشن‌های باز SQLite و آزادسازی قفل فایل‌ها در سیستم‌عامل ویندوز
# ===================================================================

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

    if os.path.exists(DB_FILE):
        flush_conn: Optional[sqlite3.Connection] = None
        try:
            flush_conn = sqlite3.connect(DB_FILE, timeout=5.0)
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