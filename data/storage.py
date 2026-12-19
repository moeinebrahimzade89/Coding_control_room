"""
لایه مدیریت داده‌ها (Data Layer) - لایه نما (Facade) (مسیر: data/storage.py)

این ماژول صرفاً نقش Facade سبک و سازگار با عقب (Backward-Compatible) را بر عهده دارد و
تمامی ثابت‌ها، توابع و زیرساخت دسترسی به پایگاه داده SQLite را از پکیج `data.repositories`
به‌صورت یکپارچه بازصادر (Re-export) می‌کند تا هیچ `import` یا فراخوانی در کل پروژه
(`main.py`، `ui/`، `core/`، `utils/`) نیازمند تغییر نباشد.
"""

from __future__ import annotations

from data.repositories.assessments_repo import (
    USE_SKILL_PROFILE_SETTING_KEY,
    _CANONICAL_DISPLAY_NAMES,
    _CATEGORY_CANONICAL_ALIASES,
    _FIVE_TIER_FA_LABELS,
    _FIVE_TIER_VALID_KEYS,
    _canonical_category_key,
    _compute_storage_tier_recommendation,
    _get_storage_adjacent_tier,
    _merge_score_lists,
    _merge_skill_profiles,
    _normalize_score_item,
    _normalize_storage_tier_key,
    _upgrade_and_normalize_skill_profile,
    clear_skill_profile,
    get_skill_profile,
    get_use_skill_profile_in_chat,
    has_skill_profile,
    save_skill_profile,
    set_use_skill_profile_in_chat,
)
from data.repositories.chats_repo import (
    _normalize_chat_row,
    cleanup_empty_chats,
    create_chat,
    delete_chat,
    get_chat_by_id,
    load_chats,
    set_chat_pinned,
    toggle_chat_pin,
    update_chat,
)
from data.repositories.connection import (
    CURRENT_DIR,
    DATA_DIR,
    DB_FILE,
    DB_PATH,
    PROJECT_ROOT,
    _CONN_LOCK,
    _OPEN_CONNECTIONS,
    _SEARCH_CHAR_NORM_MAP,
    _ManagedConnection,
    _get_connection,
    _normalize_search_text,
    _normalize_search_text_with_map,
    get_connection,
    get_db_generation,
    get_db_path,
    normalize_search_text,
    prepare_for_update,
    set_db_path,
)
from data.repositories.memory_repo import (
    MEMORY_ENABLED_SETTING_KEY,
    USER_MEMORY_REVISION_KEY,
    USER_MEMORY_SUMMARY_KEY,
    USER_MEMORY_UPDATED_AT_KEY,
    clear_user_memory,
    get_all_unsynced_chats,
    get_chat_memory_enabled,
    get_memory_enabled,
    get_unsynced_message_count,
    get_unsynced_messages,
    get_user_memory,
    get_user_memory_revision,
    get_user_memory_updated_at,
    is_memory_enabled,
    mark_chat_memory_synced,
    reset_all_chat_memory_sync,
    save_user_memory,
    set_chat_memory_enabled,
    set_memory_enabled,
    update_user_memory_manual,
)
from data.repositories.messages_repo import (
    _ATTACHED_FILE_BLOCK_RE,
    _ensure_message_ids,
    _find_message_index_by_id,
    _merge_edited_text_with_existing_attached_files,
    _normalize_loaded_messages,
    _parse_positive_int_id,
    _sanitize_messages_for_storage,
    add_message,
    get_chat_messages,
    get_message_attachments,
    get_message_checklist_items,
    get_message_ui_data,
    get_message_ui_state,
    get_messages,
    get_trailing_messages_info,
    sanitize_attachment_metadata,
    save_message,
    update_message_attachments,
    update_message_ui_data,
    update_message_ui_state,
    update_user_message_and_truncate,
)
from data.repositories.migrations import init_db
from data.repositories.plugins_repo import (
    CRASH_GUARD_LOADING_PLUGIN_KEY,
    delete_plugin_data,
    get_all_plugin_states,
    get_crash_guard_loading_plugin,
    get_plugin_setting,
    set_crash_guard_loading_plugin,
    set_plugin_setting,
    upsert_plugin_state,
)
from data.repositories.search_repo import (
    _COLOR_TO_TOPIC,
    _TOPIC_COLORS,
    _build_matched_snippet,
    _extract_message_plain_text,
    _match_text_with_position,
    _matches_topic_filter,
    _resolve_chat_topic_name,
    get_search_filter_options,
    search_chats,
)
from data.repositories.settings_repo import (
    EXPORT_DIR_SETTING_KEY,
    _FONT_MAP,
    get_chat_font,
    get_effective_theme_settings,
    get_export_dir,
    get_pdf_export_path,
    get_setting,
    get_theme_settings,
    get_ui_font,
    invalidate_setting_cache,
    register_fonts,
    resolve_font_family,
    resolve_theme,
    set_export_dir,
    set_pdf_export_path,
    set_setting,
    set_theme_settings,
)

# اجرای ساختار و مهاجرت‌های غیرمخرب دیتابیس در زمان ایمپورت (دقیقاً مطابق رفتار نسخه قبلی)
init_db()

__all__ = [
    # زیرساخت اتصال، مسیر دیتابیس و آماده‌سازی آپدیت
    "DATA_DIR", "CURRENT_DIR", "PROJECT_ROOT", "DB_FILE", "DB_PATH",
    "get_db_generation", "get_db_path", "set_db_path", "get_connection", "_get_connection",
    "normalize_search_text", "_normalize_search_text", "_normalize_search_text_with_map",
    "init_db", "prepare_for_update",
    # تنظیمات برنامه، فونت، تم و پوشه خروجی مشترک
    "EXPORT_DIR_SETTING_KEY", "register_fonts", "resolve_font_family",
    "invalidate_setting_cache", "get_setting", "set_setting", "get_ui_font", "get_chat_font",
    "resolve_theme", "get_theme_settings", "get_effective_theme_settings",
    "set_theme_settings", "get_export_dir", "set_export_dir",
    "get_pdf_export_path", "set_pdf_export_path",
    # پروفایل مهارتی ۵ سطحی آزمون تعیین سطح
    "USE_SKILL_PROFILE_SETTING_KEY", "save_skill_profile", "get_skill_profile",
    "has_skill_profile", "get_use_skill_profile_in_chat",
    "set_use_skill_profile_in_chat", "clear_skill_profile",
    # حافظه بلندمدت میان‌چتی
    "USER_MEMORY_SUMMARY_KEY", "MEMORY_ENABLED_SETTING_KEY", "USER_MEMORY_UPDATED_AT_KEY",
    "USER_MEMORY_REVISION_KEY",
    "get_memory_enabled", "is_memory_enabled", "set_memory_enabled",
    "get_user_memory", "get_user_memory_updated_at", "get_user_memory_revision", "save_user_memory",
    "update_user_memory_manual", "clear_user_memory", "reset_all_chat_memory_sync",
    "get_chat_memory_enabled", "set_chat_memory_enabled", "get_unsynced_messages",
    "get_unsynced_message_count", "mark_chat_memory_synced", "get_all_unsynced_chats",
    # گفتگوها و پین کردن
    "_normalize_chat_row", "load_chats", "get_chat_by_id", "set_chat_pinned", "toggle_chat_pin",
    "create_chat", "update_chat", "delete_chat", "cleanup_empty_chats",
    # پیام‌ها، پیوست‌ها، ویرایش درون‌خطی و وضعیت تعاملی UI
    "sanitize_attachment_metadata", "get_chat_messages", "get_messages",
    "add_message", "save_message", "get_trailing_messages_info",
    "update_user_message_and_truncate", "get_message_attachments",
    "update_message_attachments", "get_message_ui_state", "get_message_ui_data",
    "get_message_checklist_items", "update_message_ui_state", "update_message_ui_data",
    # موتور جستجوی پیشرفته
    "search_chats", "get_search_filter_options",
    # وضعیت و تنظیمات ایزوله افزونه‌ها
    "CRASH_GUARD_LOADING_PLUGIN_KEY", "get_all_plugin_states", "upsert_plugin_state",
    "delete_plugin_data", "get_plugin_setting", "set_plugin_setting",
    "get_crash_guard_loading_plugin", "set_crash_guard_loading_plugin",
]