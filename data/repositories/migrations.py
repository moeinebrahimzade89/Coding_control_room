"""
لایه مدیریت داده‌ها (Data Layer) - تعریف اسکیما و مهاجرت‌ها (مسیر: data/repositories/migrations.py)

مسئولیت‌ها:
۱. ایجاد تکرارپذیر (Idempotent) تمامی جداول دیتابیس SQLite (`chats`، `settings`،
   `plugins_state` و `plugin_settings`) و ایندکس‌های کارایی (`idx_chats_pin_sort`).
۲. اجرای مهاجرت‌های غیرمخرب ستون‌های جدید (`ALTER TABLE`) روی دیتابیس کاربران نسخه‌های قبلی
   بدون هیچ‌گونه تغییر یا حذف داده‌های موجود.
۳. انتقال خودکار و یک‌باره تاریخچه قدیمی `chat_history.json` به SQLite در صورت خالی بودن جدول `chats`.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime

from data.repositories.connection import PROJECT_ROOT, _get_connection


def init_db() -> None:
    """
    ساخت جداول در صورت عدم وجود، اجرای مهاجرت ایمن ستون‌های جدید (ALTER TABLE)
    و انتقال خودکار اطلاعات از JSON قدیمی.
    اجرای مکرر این تابع ۱۰۰٪ ایمن و تکرارپذیر (Idempotent) است.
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

        # ۵. اسکریپت مهاجرت (Migration) از JSON قدیمی (جستجو در ریشه پروژه)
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
                            """
                            INSERT INTO chats (
                                id, language, model, title, color, created_at,
                                messages, last_memory_msg_id, use_memory, is_pinned, pinned_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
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
                            ),
                        )
                    # تغییر نام فایل قدیمی برای جلوگیری از اجرای مجدد مهاجرت
                    os.rename(old_json, old_json + ".backup")
                except Exception:
                    pass


__all__ = [
    "init_db",
]