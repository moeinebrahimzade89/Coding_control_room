"""
پکیج اجزای تخصصی پنل گفتگوی مرکزی CCR (مسیر: ui/chat/__init__.py)

تجمیع و اکسپورت تمیز کامپوننت‌های رابط کاربری و ابزارهای کمکی پنل چت.
این فایل فاقد هرگونه منطق اجرایی در زمان ایمپورت است.
"""

from ui.chat.attachments_bar import ChatAttachmentsBar, _FallbackAttachmentChipWidget
from ui.chat.header_bar import ChatHeaderBar
from ui.chat.input_bar import ChatInputBar
from ui.chat.message_payload import (
    build_api_messages_payload,
    build_docs_html,
    build_generative_ui_html,
    build_in_chat_attachments_html,
    build_message_export_payload,
    build_pdf_export_content,
    build_transcript_payload,
    extract_and_render_message_content,
    parse_all_interactive_blocks,
    safe_parse_json_block,
)
from ui.chat.styles import (
    build_attach_btn_stylesheet,
    build_attachment_chip_stylesheet,
    build_combo_stylesheet,
    build_context_menu_stylesheet,
    build_memory_toggle_btn_stylesheet,
    build_skeleton_html,
    build_skill_profile_btn_stylesheet,
    build_tools_menu_btn_stylesheet,
    build_tools_popover_stylesheet,
    build_web_dynamic_theme_css,
    get_chat_theme_tokens,
    get_plus_menu_icon,
)
from ui.chat.tools_menu import ChatToolsPopover
from ui.chat.view_controller import (
    ChatViewController,
    ChatWebBridge,
    ChatWebView,
    InteractiveWebPage,
)

__all__ = [
    "ChatHeaderBar",
    "ChatInputBar",
    "ChatAttachmentsBar",
    "ChatToolsPopover",
    "_FallbackAttachmentChipWidget",
    "ChatViewController",
    "InteractiveWebPage",
    "ChatWebView",
    "ChatWebBridge",
    "safe_parse_json_block",
    "parse_all_interactive_blocks",
    "build_in_chat_attachments_html",
    "build_docs_html",
    "build_generative_ui_html",
    "extract_and_render_message_content",
    "build_transcript_payload",
    "build_pdf_export_content",
    "build_message_export_payload",
    "build_api_messages_payload",
    "get_chat_theme_tokens",
    "build_combo_stylesheet",
    "build_attachment_chip_stylesheet",
    "build_attach_btn_stylesheet",
    "build_tools_menu_btn_stylesheet",
    "build_tools_popover_stylesheet",
    "build_skill_profile_btn_stylesheet",
    "build_memory_toggle_btn_stylesheet",
    "build_context_menu_stylesheet",
    "build_web_dynamic_theme_css",
    "build_skeleton_html",
    "get_plus_menu_icon",
]