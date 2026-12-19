"""
پکیج ریپازیتوری‌های لایه داده CCR (مسیر: data/repositories/__init__.py)

تجمیع و اکسپورت تمیز ماژول‌های تخصصی دسترسی به پایگاه داده SQLite.
توجه: این فایل هیچ منطق سنگین یا فراخوانی خودکار `init_db()` در زمان ایمپورت ندارد؛
راه‌اندازی اولیه جداول همانند نسخه قبلی در لایه Facade (`data/storage.py`) انجام می‌شود.
"""

from data.repositories import (
    assessments_repo,
    chats_repo,
    connection,
    memory_repo,
    messages_repo,
    migrations,
    plugins_repo,
    search_repo,
    settings_repo,
)

__all__ = [
    "connection",
    "migrations",
    "settings_repo",
    "chats_repo",
    "messages_repo",
    "search_repo",
    "memory_repo",
    "assessments_repo",
    "plugins_repo",
]