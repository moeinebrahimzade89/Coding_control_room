"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/template.py)

مسئولیت: نگهداری قالب‌های پایه HTML، CSS و جاوا اسکریپت برای رندر کردن محیط گفتگو،
پشتیبانی از دکمه ویرایش درون‌خطی پیام‌های کاربر (Edit & Resend با هاور نرم و حفظ متن خام)،
پشتیبانی از دکمه خروجی مارک‌داون غنی‌شده (دانلود MD با آیکون Markdown.svg کنار دانلود PDF)،
پشتیبانی از هدر بلوک کد و دکمه «کپی کد» با رفتار Sticky و آیکون Copy.svg،
داشبورد نموداری کارنامه آزمون تعیین سطح ۵ سطحی با رندر واکنش‌گرا برای ۱ تا ۴ دسته (build_assessment_results_html)
و خروجی فایل‌های PDF.
با این کار، فایل‌های منطقی پایتون از کدهای طولانی سمت وب پاکسازی می‌شوند.
توجه: مسیرهای نسبی استفاده شده در این فایل (مثل assets و icons) توسط QUrl در chat_panel.py و assessment_panel.py مدیریت شده
و مستقیماً از پوشه resources خوانده می‌شوند.
"""

import json
import html
import re
from pathlib import Path
from typing import Dict, Any, List


# ===================================================================
# ابزار کمکی خواندن ایمن آیکون‌های SVG از resources/icons جهت تزریق به قالب وب
# ===================================================================

_FALLBACK_COPY_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="14" height="14" '
    'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>'
    '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>'
    '</svg>'
)

_CCR_CHECK_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="14" height="14" '
    'fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
    '<polyline points="20 6 9 17 4 12"></polyline>'
    '</svg>'
)


def _serialize_svg_for_js(svg_str: str) -> str:
    """
    حذف قطعی هرگونه خط جدید (\r / \n) از رشته SVG و سریال‌سازی ایمن آن با `json.dumps`
    جهت تزریق مستقیم در کد جاوااسکریپت (بدون قرارگیری درون تک‌کوتیشن و با ایمن‌سازی `</`).
    """
    single_line = re.sub(r"[\r\n]+", " ", str(svg_str or "")).strip()
    return json.dumps(single_line, ensure_ascii=True).replace("</", "<\\/")


def _load_safe_svg_icon(icon_filename: str, fallback_svg: str, size: int = 14) -> str:
    """
    خواندن ایمن یک فایل SVG از پوشه `resources/icons/` جهت تزریق امن از طریق `json.dumps`:
    - حذف هدر `<?xml ...?>`، `<!DOCTYPE ...>`، کامنت‌ها و بلوک‌های `<style>...</style>`.
    - نرمال‌سازی رنگ‌های ثابت به `currentColor` و تنظیم ابعاد یکسان (`14px × 14px`)
      برای هماهنگی کامل با تم تاریک، روشن، هاور و حالت «کپی شد».
    """
    try:
        icons_dir = Path(__file__).resolve().parent.parent / "resources" / "icons"
        svg_path = icons_dir / icon_filename
        if not svg_path.is_file():
            return fallback_svg

        raw = svg_path.read_text(encoding="utf-8", errors="ignore")
        cleaned = re.sub(r"<\?xml[^>]*\?>", "", raw, flags=re.IGNORECASE)
        cleaned = re.sub(r"<!DOCTYPE[^>]*>", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<!--.*?-->", "", cleaned, flags=re.DOTALL)
        cleaned = re.sub(r"<style\b[^>]*>.*?</style>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        svg_match = re.search(r"<svg\b[^>]*>.*?</svg>", cleaned, flags=re.DOTALL | re.IGNORECASE)
        if not svg_match:
            return fallback_svg

        svg_str = svg_match.group(0)

        def _normalize_color_attr(match: re.Match) -> str:
            attr = match.group(1)
            quote = match.group(2)
            val = match.group(3).strip()
            if val.lower() in ("none", "transparent", "currentcolor"):
                return match.group(0)
            return f"{attr}={quote}currentColor{quote}"

        svg_str = re.sub(
            r'\b(stroke|fill)\s*=\s*(["\'])([^"\']+)\2',
            _normalize_color_attr,
            svg_str,
            flags=re.IGNORECASE,
        )

        if not re.search(r"\b(?:stroke|fill)\s*=", svg_str, flags=re.IGNORECASE):
            svg_str = re.sub(r"<svg\b", '<svg fill="currentColor"', svg_str, count=1, flags=re.IGNORECASE)

        def _normalize_svg_open_tag(match: re.Match) -> str:
            tag = match.group(0)
            tag = re.sub(r'\s+width\s*=\s*(["\'])[^"\']*\1', "", tag, flags=re.IGNORECASE)
            tag = re.sub(r'\s+height\s*=\s*(["\'])[^"\']*\1', "", tag, flags=re.IGNORECASE)
            return tag[:-1] + f' width="{size}" height="{size}">'

        svg_str = re.sub(r"<svg\b[^>]*>", _normalize_svg_open_tag, svg_str, count=1, flags=re.IGNORECASE)
        return svg_str
    except Exception:
        return fallback_svg


def get_copy_icon_svg(size: int = 14) -> str:
    """واکشی ایمن رشته SVG آیکون `resources/icons/Copy.svg` آماده تزریق در قالب وب."""
    return _load_safe_svg_icon("Copy.svg", _FALLBACK_COPY_ICON_SVG, size=size)


_CCR_COPY_ICON_SVG = get_copy_icon_svg(14)


# ===================================================================
# ۱. قالب HTML/CSS/JS برای موتور کرومیوم (محیط اصلی چت)
# ===================================================================
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <link rel="stylesheet" href="assets/atom-one-dark.min.css">
    <script src="assets/highlight.min.js"></script>
    <script src="assets/chart.umd.min.js"></script>
    <style>
        :root {
            /* این مقادیر پیش‌فرض هستند و با تغییر تم برنامه، بازنویسی می‌شوند */
            --chat-font: Tahoma, sans-serif;
            --chat-size: 15px;
            --bg-color: transparent;
            --text-color: #f1f1f1;
            --panel-color: #212128;
            --border-color: #33333d;
            --muted-color: #9a9aa5;
            --accent-color: #e5383b;

            /* متغیرهای پیشرفته Glassmorphism، RGB و انیمیشن‌های نسل جدید برای کامپوننت‌های تعاملی و تحلیلی */
            --panel-rgb: 33, 33, 40;
            --text-rgb: 241, 241, 241;
            --border-rgb: 51, 51, 61;
            --muted-rgb: 154, 154, 165;
            --accent-rgb: 229, 56, 59;
            --glass-bg: rgba(var(--panel-rgb), 0.68);
            --glass-border: rgba(var(--text-rgb), 0.08);
            --glass-highlight: rgba(255, 255, 255, 0.04);
            --card-shadow: 0 10px 30px -10px rgba(0, 0, 0, 0.35), 0 4px 12px -2px rgba(0, 0, 0, 0.2);
            --card-hover-shadow: 0 16px 36px -8px rgba(0, 0, 0, 0.42), 0 0 20px -4px rgba(var(--accent-rgb), 0.22);
            --accent-glow: rgba(var(--accent-rgb), 0.16);
            --accent-soft: rgba(var(--accent-rgb), 0.12);
            --chart-grid: rgba(var(--text-rgb), 0.07);
            --radar-alt-fill: rgba(var(--muted-rgb), 0.18);
            --radar-alt-border: rgba(var(--muted-rgb), 0.65);
            --status-success: #10b981;
            --status-warning: #f59e0b;
            --ease-spring: cubic-bezier(0.34, 1.56, 0.64, 1);
            --ease-smooth: cubic-bezier(0.16, 1, 0.3, 1);
        }

        body {
            background-color: transparent; 
            margin: 0;
            padding: 0;
            overflow: hidden; 
            font-family: var(--chat-font), Tahoma, sans-serif !important;
            font-size: var(--chat-size) !important;
        }
        
        #chat-content, table, th, td, p, div, span, li, ul, ol, h1, h2, h3, h4, h5, h6 {
            font-family: var(--chat-font), Tahoma, sans-serif;
        }

        #scroll-container {
            height: 100vh;
            overflow-y: auto;
            overflow-x: hidden;
            direction: rtl;
            padding: 0;
            box-sizing: border-box;
        }

        #loading-indicator {
            text-align: center;
            color: var(--muted-color);
            font-size: 13px;
            padding: 12px 25px 0 25px;
            display: none;
        }

        #chat-content {
            color: var(--text-color);
            line-height: 1.7;
            padding: 20px 25px;
            box-sizing: border-box;
        }
        
        table {
            border-collapse: separate;
            border-spacing: 0;
            width: 100%;
            border: 1px solid var(--border-color);
            border-radius: 8px;
            overflow: hidden;
            margin: 20px 0;
        }
        th, td {
            padding: 12px 16px;
            border-bottom: 1px solid var(--border-color);
            border-left: 1px solid var(--border-color);
        }
        th:last-child, td:last-child {
            border-left: none;
        }
        tr:last-child td {
            border-bottom: none;
        }
        th {
            background-color: var(--panel-color);
            font-weight: bold;
            text-align: right;
        }

        pre, code, pre *, code * {
            font-family: Consolas, "Courier New", monospace !important;
        }
        
        pre {
            background-color: var(--panel-color);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 15px;
            direction: ltr; 
            text-align: left;
            overflow-x: auto;
        }
        code {
            background-color: rgba(128, 128, 128, 0.15);
            padding: 2px 5px;
            border-radius: 4px;
        }
        pre code {
            background-color: transparent;
            padding: 0;
        }

        /* ========================================================================= */
        /* --- استایل هدر بلوک کد و دکمه «کپی کد» با رفتار Sticky (.ccr-code-*) --- */
        /* ========================================================================= */
        .ccr-code-block {
            position: relative;
            margin: 16px 0;
            direction: ltr;
            text-align: left;
            color: var(--text-color);
            /* هرگز overflow: hidden یا auto روی والد قرار نگیرد تا position: sticky هدر فعال بماند */
            overflow: visible;
        }

        .ccr-code-header {
            position: sticky;
            top: 0;
            z-index: 3;
            display: flex;
            flex-direction: row;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            min-height: 36px;
            padding: 5px 12px;
            box-sizing: border-box;
            background-color: var(--panel-color);
            background-image: linear-gradient(
                rgba(var(--text-rgb), 0.055),
                rgba(var(--text-rgb), 0.055)
            );
            border: 1px solid var(--border-color);
            border-bottom: 1px solid rgba(var(--text-rgb), 0.10);
            border-radius: 10px 10px 0 0;
            user-select: none;
        }

        .ccr-code-header.is-stuck {
            border-top-left-radius: 0;
            border-top-right-radius: 0;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.22);
        }

        .ccr-copy-code-btn {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            min-width: 86px;
            padding: 4px 10px;
            border-radius: 6px;
            border: 1px solid transparent;
            background-color: transparent;
            color: var(--muted-color);
            font-family: var(--chat-font), Tahoma, sans-serif !important;
            font-size: 12px;
            font-weight: 600;
            line-height: 1.3;
            cursor: pointer;
            outline: none;
            transition: background-color 0.16s ease, color 0.16s ease, border-color 0.16s ease, transform 0.12s ease;
        }

        .ccr-copy-code-btn:hover,
        .ccr-copy-code-btn:focus-visible {
            color: var(--text-color);
            background-color: rgba(var(--text-rgb), 0.10);
            border-color: rgba(var(--text-rgb), 0.14);
        }

        .ccr-copy-code-btn:active {
            transform: scale(0.96);
        }

        .ccr-copy-code-btn.is-copied {
            color: var(--status-success, #10b981);
            background-color: rgba(16, 185, 129, 0.14);
            border-color: rgba(16, 185, 129, 0.36);
        }

        .ccr-copy-icon {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 14px;
            height: 14px;
            flex-shrink: 0;
        }

        .ccr-copy-icon svg {
            width: 14px;
            height: 14px;
            display: block;
        }

        .ccr-copy-label {
            font-family: var(--chat-font), Tahoma, sans-serif !important;
            white-space: nowrap;
        }

        .ccr-code-lang {
            font-family: Consolas, "Courier New", var(--chat-font), monospace !important;
            font-size: 11.5px;
            font-weight: 700;
            color: var(--muted-color);
            letter-spacing: 0.3px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            max-width: 55%;
            user-select: none;
        }

        pre.ccr-code-pre {
            margin: 0 !important;
            background-color: var(--panel-color);
            border: 1px solid var(--border-color);
            border-top: none;
            border-radius: 0 0 10px 10px;
            padding: 15px;
            direction: ltr;
            text-align: left;
            overflow-x: auto;
        }

        pre.ccr-code-pre code {
            background-color: transparent;
            padding: 0;
        }

        ul, ol {
            padding-right: 25px;
        }
        
        ::-webkit-scrollbar {
            width: 6px;
            background-color: transparent;
        }
        ::-webkit-scrollbar-track {
            background-color: transparent;
        }
        ::-webkit-scrollbar-thumb {
            background-color: var(--accent-color);
            border-radius: 3px;
            min-height: 30px;
        }
        ::-webkit-scrollbar-thumb:hover {
            opacity: 0.8;
        }

        /* --- استایل حبابی پیام کاربر و اکشن ویرایش درون‌خطی (Inline Edit) --- */
        .user-msg-container {
            display: flex;
            flex-direction: column;
            align-items: flex-start;
            margin-bottom: 30px;
            width: 100%;
        }

        .user-msg-row {
            display: flex;
            flex-direction: row;
            align-items: center;
            justify-content: flex-start;
            gap: 8px;
            width: 100%;
        }

        .user-msg-container.is-editing .user-msg-row {
            display: none;
        }
        
        .user-msg-bubble {
            background-color: var(--accent-color);
            color: #ffffff;
            padding: 12px 20px;
            border-radius: 16px;
            border-top-right-radius: 4px;
            max-width: min(85%, calc(100% - 40px));
            box-shadow: 0 4px 10px rgba(0, 0, 0, 0.15);
            overflow-wrap: break-word;
            word-break: break-word;
        }
        
        .user-msg-bubble p:first-child { margin-top: 0; }
        .user-msg-bubble p:last-child { margin-bottom: 0; }

        /* نوار اکشن ثابت در سمت چپ حباب کاربر (بدون پرش چیدمان هنگام هاور) */
        .user-msg-actions {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }

        .user-edit-btn {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 30px;
            height: 30px;
            padding: 0;
            border-radius: 50%;
            border: 1px solid transparent;
            background-color: transparent;
            color: var(--muted-color);
            cursor: pointer;
            outline: none;
            opacity: 0;
            pointer-events: none;
            transform: translateX(4px);
            transition: opacity 0.18s ease, transform 0.18s ease, background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
        }

        .user-edit-btn svg {
            width: 15px;
            height: 15px;
            stroke: currentColor;
            stroke-width: 1.8;
            fill: none;
            stroke-linecap: round;
            stroke-linejoin: round;
        }

        .user-msg-container:hover .user-edit-btn,
        .user-msg-container:focus-within .user-edit-btn {
            opacity: 1;
            pointer-events: auto;
            transform: translateX(0);
        }

        .user-edit-btn:hover,
        .user-edit-btn:focus-visible {
            background-color: rgba(var(--text-rgb), 0.10);
            border-color: rgba(var(--accent-rgb), 0.42);
            color: var(--accent-color);
        }

        .user-edit-btn:active {
            transform: scale(0.92);
            background-color: rgba(var(--accent-rgb), 0.18);
        }

        /* مخفی‌سازی و غیرفعال‌سازی قطعی دکمه‌های ویرایش هنگام استریم یا تولید پاسخ مدل */
        body.is-generating .user-edit-btn,
        body.is-generating .user-msg-actions {
            opacity: 0 !important;
            pointer-events: none !important;
            visibility: hidden !important;
        }

        /* کارت ویرایش درون‌خطی پیام کاربر (Inline Edit Card) */
        @keyframes inlineEditFadeIn {
            from {
                opacity: 0;
                transform: translateY(-3px) scale(0.99);
            }
            to {
                opacity: 1;
                transform: translateY(0) scale(1);
            }
        }

        .user-inline-edit-card {
            width: min(100%, 720px);
            background: linear-gradient(
                145deg,
                rgba(var(--panel-rgb), 0.96) 0%,
                rgba(var(--panel-rgb), 0.86) 100%
            );
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border: 1.5px solid var(--accent-color);
            border-radius: 14px;
            padding: 12px 14px;
            box-sizing: border-box;
            box-shadow: 0 10px 28px -8px rgba(0, 0, 0, 0.34), 0 0 0 3px rgba(var(--accent-rgb), 0.12);
            display: flex;
            flex-direction: column;
            gap: 10px;
            animation: inlineEditFadeIn 0.18s var(--ease-smooth);
        }

        .user-inline-edit-card.is-submitting {
            opacity: 0.72;
            pointer-events: none;
        }

        .inline-edit-textarea {
            width: 100%;
            min-height: 52px;
            max-height: 260px;
            box-sizing: border-box;
            background-color: rgba(var(--text-rgb), 0.04);
            color: var(--text-color);
            border: 1px solid rgba(var(--text-rgb), 0.10);
            border-radius: 10px;
            padding: 10px 12px;
            font-family: var(--chat-font), Tahoma, sans-serif !important;
            font-size: var(--chat-size) !important;
            line-height: 1.7;
            direction: rtl;
            resize: none;
            overflow-x: hidden;
            overflow-y: hidden;
            outline: none;
            transition: border-color 0.18s ease, background-color 0.18s ease;
        }

        .inline-edit-textarea:focus {
            border-color: rgba(var(--accent-rgb), 0.65);
            background-color: rgba(var(--text-rgb), 0.06);
        }

        .inline-edit-attachment-chip {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            align-self: flex-start;
            padding: 4px 10px;
            border-radius: 9999px;
            background-color: rgba(var(--accent-rgb), 0.12);
            border: 1px solid rgba(var(--accent-rgb), 0.32);
            color: var(--text-color);
            font-size: 11.5px;
            font-weight: 600;
            user-select: none;
        }

        .inline-edit-footer {
            display: flex;
            flex-direction: row;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            flex-wrap: wrap;
        }

        .inline-edit-hint {
            font-size: 11.5px;
            color: var(--muted-color);
            opacity: 0.85;
            user-select: none;
        }

        .inline-edit-buttons {
            display: inline-flex;
            align-items: center;
            gap: 8px;
        }

        .inline-edit-cancel-btn,
        .inline-edit-submit-btn {
            font-family: var(--chat-font), Tahoma, sans-serif !important;
            font-size: 12.5px;
            font-weight: 700;
            padding: 6px 14px;
            border-radius: 8px;
            cursor: pointer;
            outline: none;
            transition: background-color 0.16s ease, border-color 0.16s ease, color 0.16s ease, opacity 0.16s ease, transform 0.14s ease;
        }

        .inline-edit-cancel-btn {
            background-color: transparent;
            color: var(--muted-color);
            border: 1px solid var(--border-color);
        }

        .inline-edit-cancel-btn:hover:not(:disabled) {
            background-color: rgba(var(--text-rgb), 0.08);
            color: var(--text-color);
            border-color: rgba(var(--text-rgb), 0.25);
        }

        .inline-edit-submit-btn {
            background-color: var(--accent-color);
            color: #ffffff;
            border: 1px solid var(--accent-color);
            box-shadow: 0 3px 10px rgba(var(--accent-rgb), 0.28);
        }

        .inline-edit-submit-btn:hover:not(:disabled) {
            filter: brightness(1.08);
            transform: translateY(-1px);
        }

        .inline-edit-submit-btn:active:not(:disabled) {
            transform: translateY(0) scale(0.97);
        }

        .inline-edit-submit-btn:disabled,
        .inline-edit-cancel-btn:disabled {
            opacity: 0.45;
            cursor: not-allowed;
            box-shadow: none;
            transform: none;
        }

        /* --- کارت‌های فایل پیوست در بالای حباب پیام کاربر (In-Chat File Badges) --- */
        .msg-attachments-row {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 8px;
            max-width: 85%;
        }

        .msg-attachment-badge {
            display: inline-flex;
            align-items: center;
            gap: 10px;
            padding: 7px 13px;
            border-radius: 12px;
            background: linear-gradient(
                145deg,
                rgba(var(--panel-rgb), 0.88) 0%,
                rgba(var(--panel-rgb), 0.65) 100%
            );
            backdrop-filter: blur(12px);
            -webkit-backdrop-filter: blur(12px);
            border: 1px solid var(--glass-border);
            box-shadow: 0 4px 14px rgba(0, 0, 0, 0.16), inset 0 1px 0 var(--glass-highlight);
            transition: transform 0.22s var(--ease-smooth), border-color 0.22s ease, box-shadow 0.22s ease;
            user-select: none;
        }

        .msg-attachment-badge:hover {
            transform: translateY(-2px);
            border-color: rgba(var(--accent-rgb), 0.45);
            box-shadow: 0 6px 18px rgba(0, 0, 0, 0.22), 0 0 10px rgba(var(--accent-rgb), 0.16);
        }

        .msg-attachment-thumb {
            width: 34px;
            height: 34px;
            border-radius: 7px;
            object-fit: cover;
            border: 1px solid rgba(var(--text-rgb), 0.18);
            flex-shrink: 0;
            background-color: rgba(0, 0, 0, 0.2);
        }

        .msg-attachment-icon {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 32px;
            height: 32px;
            border-radius: 8px;
            background: rgba(var(--accent-rgb), 0.14);
            border: 1px solid rgba(var(--accent-rgb), 0.28);
            font-size: 16px;
            line-height: 1;
            flex-shrink: 0;
        }

        .msg-attachment-info {
            display: flex;
            flex-direction: column;
            gap: 2px;
            min-width: 0;
        }

        .msg-attachment-name {
            font-family: Consolas, "Courier New", var(--chat-font), monospace !important;
            font-size: 12.5px;
            font-weight: 700;
            color: var(--text-color);
            direction: ltr;
            text-align: left;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            max-width: 220px;
        }

        .msg-attachment-meta {
            font-size: 10.5px;
            color: var(--muted-color);
            direction: ltr;
            text-align: left;
            font-weight: 600;
        }

        /* --- استایل پیام هوش مصنوعی --- */
        .ai-msg-container {
            margin-bottom: 40px;
        }

        /* --- انیمیشن در حال نوشتن (Typing Indicator) --- */
        .typing-indicator {
            display: flex;
            align-items: center;
            gap: 5px;
            padding: 16px 20px;
            background-color: var(--panel-color);
            border: 1px solid var(--border-color);
            border-radius: 16px;
            border-top-right-radius: 4px;
            width: fit-content;
            margin-bottom: 40px;
            box-shadow: 0 4px 10px rgba(0, 0, 0, 0.05);
        }
        
        .typing-indicator span {
            display: block;
            width: 8px;
            height: 8px;
            background-color: var(--muted-color);
            border-radius: 50%;
            animation: typing 1.4s infinite ease-in-out both;
        }
        
        .typing-indicator span:nth-child(1) { animation-delay: -0.32s; }
        .typing-indicator span:nth-child(2) { animation-delay: -0.16s; }
        
        @keyframes typing {
            0%, 80%, 100% { transform: scale(0); opacity: 0.4; }
            40% { transform: scale(1); opacity: 1; }
        }

        /* --- استایل دکمه‌های آیکون‌دار نوار ابزار پیام --- */
        .actions {
            margin-top: 15px;
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 10px 14px;
            font-size: 13px;
            font-family: Tahoma, sans-serif; 
        }
        
        .actions a {
            display: flex;
            align-items: center;
            gap: 6px;
            color: var(--muted-color);
            text-decoration: none;
            font-weight: bold;
            padding: 6px 12px;
            border-radius: 6px;
            background-color: transparent;
            transition: all 0.2s ease;
            outline: none !important;
            -webkit-user-drag: none;
            user-select: none;
        }
        
        .actions a:hover {
            color: var(--text-color);
            background-color: rgba(128, 128, 128, 0.1);
        }
        
        .action-icon {
            width: 16px;
            height: 16px;
            background-color: var(--muted-color);
            -webkit-mask-size: contain;
            -webkit-mask-repeat: no-repeat;
            -webkit-mask-position: center;
            mask-size: contain;
            mask-repeat: no-repeat;
            mask-position: center;
            transition: background-color 0.2s ease;
        }
        
        .actions a:hover .action-icon {
            background-color: var(--text-color);
        }
        
        .icon-copy   { -webkit-mask-image: url('icons/Copy.svg'); mask-image: url('icons/Copy.svg'); }
        .icon-regen  { -webkit-mask-image: url('icons/Reprocessing.svg'); mask-image: url('icons/Reprocessing.svg'); }
        .icon-pdf    { -webkit-mask-image: url('icons/File-down.svg'); mask-image: url('icons/File-down.svg'); }
        .icon-md     { -webkit-mask-image: url('icons/Markdown.svg'); mask-image: url('icons/Markdown.svg'); }
        .icon-branch { -webkit-mask-image: url('icons/branch.svg'); mask-image: url('icons/branch.svg'); }

        /* غیرفعال‌سازی دکمه‌های خروجی PDF و Markdown در حین تولید پاسخ مدل */
        body.is-generating .actions a.md-export-btn,
        body.is-generating .actions a[href*="/markdown/"],
        body.is-generating .actions a[href*="/pdf/"] {
            opacity: 0.42;
            pointer-events: none;
        }

        /* ========================================================================= */
        /* --- استایل دکمه ترکیبی و منوی شناور شیشه‌ای بازتولید ۵ حالته (Split Regen) --- */
        /* ========================================================================= */

        .regen-split-group {
            position: relative;
            display: inline-flex;
            align-items: stretch;
            border-radius: 8px;
            border: 1px solid transparent;
            transition: border-color 0.2s ease, background-color 0.2s ease;
        }
        .regen-split-group:hover,
        .regen-split-group.open {
            background-color: rgba(var(--text-rgb), 0.05);
            border-color: var(--glass-border);
        }

        .actions a.regen-main-btn {
            border-top-right-radius: 7px;
            border-bottom-right-radius: 7px;
            border-top-left-radius: 0;
            border-bottom-left-radius: 0;
            padding: 6px 10px 6px 8px;
            margin: 0;
        }
        .actions a.regen-main-btn:hover {
            background-color: rgba(var(--text-rgb), 0.08);
        }

        .regen-dropdown-toggle {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            padding: 0 7px;
            background: transparent;
            border: none;
            border-right: 1px solid rgba(var(--text-rgb), 0.1);
            border-top-left-radius: 7px;
            border-bottom-left-radius: 7px;
            color: var(--muted-color);
            cursor: pointer;
            outline: none;
            transition: background-color 0.2s ease, color 0.2s ease;
        }
        .regen-dropdown-toggle:hover,
        .regen-split-group.open .regen-dropdown-toggle {
            color: var(--text-color);
            background-color: rgba(var(--text-rgb), 0.1);
        }

        .regen-caret-svg {
            width: 12px;
            height: 12px;
            stroke: currentColor;
            stroke-width: 2.4;
            fill: none;
            stroke-linecap: round;
            stroke-linejoin: round;
            transition: transform 0.24s var(--ease-smooth);
        }
        .regen-split-group.open .regen-caret-svg {
            transform: rotate(180deg);
            color: var(--accent-color);
        }

        /* منوی بازشوی شیشه‌ای (Glassmorphic Popover) */
        .regen-popover {
            position: absolute;
            right: 0;
            top: calc(100% + 8px);
            min-width: 215px;
            padding: 6px;
            border-radius: 12px;
            background: linear-gradient(
                145deg,
                rgba(var(--panel-rgb), 0.96) 0%,
                rgba(var(--panel-rgb), 0.86) 100%
            );
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            border: 1px solid var(--glass-border);
            box-shadow: 0 14px 34px -6px rgba(0, 0, 0, 0.48), 0 4px 14px -2px rgba(0, 0, 0, 0.26), inset 0 1px 0 var(--glass-highlight);
            z-index: 9500;
            opacity: 0;
            visibility: hidden;
            pointer-events: none;
            transform: translateY(-6px) scale(0.96);
            transform-origin: top right;
            transition: opacity 0.2s var(--ease-smooth), transform 0.22s var(--ease-spring), visibility 0.2s;
            display: flex;
            flex-direction: column;
            gap: 2px;
        }

        /* باز شدن به سمت بالا برای آخرین پیام چت جهت جلوگیری از بریده شدن در لبه پایین صفحه */
        .regen-popover.drop-up {
            top: auto;
            bottom: calc(100% + 8px);
            transform: translateY(6px) scale(0.96);
            transform-origin: bottom right;
        }

        .regen-split-group.open .regen-popover {
            opacity: 1;
            visibility: visible;
            pointer-events: auto;
            transform: translateY(0) scale(1);
        }

        .regen-popover-header {
            font-size: 11px;
            font-weight: 700;
            color: var(--muted-color);
            padding: 5px 10px 4px 10px;
            border-bottom: 1px solid rgba(var(--text-rgb), 0.07);
            margin-bottom: 3px;
            user-select: none;
        }

        .actions .regen-popover a.regen-menu-item {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 8px 10px;
            border-radius: 8px;
            font-family: var(--chat-font), Tahoma, sans-serif !important;
            font-size: 12.5px;
            font-weight: 600;
            color: var(--text-color);
            background: transparent;
            text-decoration: none !important;
            transition: background-color 0.18s ease, color 0.18s ease, transform 0.18s ease;
            white-space: nowrap;
        }
        .actions .regen-popover a.regen-menu-item:hover {
            background: linear-gradient(90deg, rgba(var(--accent-rgb), 0.14) 0%, rgba(var(--accent-rgb), 0.24) 100%);
            color: var(--text-color);
            transform: translateX(-2px);
        }

        .regen-item-icon {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 24px;
            height: 24px;
            border-radius: 6px;
            background: rgba(var(--text-rgb), 0.06);
            border: 1px solid rgba(var(--text-rgb), 0.08);
            color: var(--accent-color);
            flex-shrink: 0;
            transition: background-color 0.18s ease, color 0.18s ease, border-color 0.18s ease;
        }
        .actions .regen-popover a.regen-menu-item:hover .regen-item-icon {
            background: var(--accent-color);
            border-color: var(--accent-color);
            color: #ffffff;
        }
        .regen-item-icon svg {
            width: 14px;
            height: 14px;
            stroke: currentColor;
            stroke-width: 2.1;
            fill: none;
            stroke-linecap: round;
            stroke-linejoin: round;
        }

        .regen-item-text {
            display: flex;
            flex-direction: column;
            gap: 1px;
            line-height: 1.3;
        }
        .regen-item-sub {
            font-size: 10.5px;
            color: var(--muted-color);
            font-weight: 500;
        }

        /* ========================================================= */
        /* --- استایل‌های مربوط به کارت‌های مستندات ساب‌ایجنت --- */
        /* ========================================================= */

        .docs-container {
            margin-top: 20px;
            display: flex;
            flex-direction: column;
            gap: 10px;
            border-top: 1px dashed var(--border-color);
            padding-top: 15px;
        }
        .docs-header {
            font-size: 14px;
            color: var(--text-color);
            font-weight: bold;
            margin-bottom: 5px;
            display: flex;
            align-items: center;
            gap: 5px;
        }
        .doc-card {
            background-color: rgba(128, 128, 128, 0.05);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 12px 15px;
            text-decoration: none;
            transition: all 0.2s ease;
            display: flex;
            flex-direction: column;
            gap: 6px;
        }
        .doc-card:hover {
            background-color: rgba(128, 128, 128, 0.1);
            border-color: var(--accent-color);
            transform: translateY(-2px);
        }
        .doc-title {
            color: var(--accent-color);
            font-weight: bold;
            font-size: 15px;
        }
        .doc-body {
            color: var(--muted-color);
            font-size: 13px;
            line-height: 1.6;
            display: -webkit-box;
            -webkit-line-clamp: 2;
            -webkit-box-orient: vertical;
            overflow: hidden;
        }
        .doc-link {
            color: var(--text-color);
            font-size: 11px;
            opacity: 0.6;
            direction: ltr;
            text-align: left;
            margin-top: 4px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }

        /* ========================================================================= */
        /* --- استایل‌های نسل جدید Generative UI (Glassmorphism & Interactive UI) --- */
        /* ========================================================================= */

        .gen-ui-wrapper {
            margin-top: 22px;
            display: flex;
            flex-direction: column;
            gap: 16px;
        }

        /* ۱. کارت‌های شیشه‌ای چندلایه (Glassmorphic Copilot Cards & Callouts) */
        .copilot-card, .gen-card {
            position: relative;
            background: linear-gradient(
                145deg,
                rgba(var(--panel-rgb), 0.85) 0%,
                rgba(var(--panel-rgb), 0.55) 100%
            );
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border: 1px solid var(--glass-border);
            border-right: 4px solid var(--accent-color);
            border-radius: 14px;
            padding: 16px 20px;
            box-shadow: var(--card-shadow), inset 0 1px 0 var(--glass-highlight);
            transition: transform 0.28s var(--ease-smooth), box-shadow 0.28s var(--ease-smooth), border-color 0.28s var(--ease-smooth);
            overflow: hidden;
        }
        .copilot-card::before, .gen-card::before {
            content: "";
            position: absolute;
            top: 0;
            right: 0;
            width: 120px;
            height: 120px;
            background: radial-gradient(circle at top right, var(--accent-glow), transparent 70%);
            pointer-events: none;
            opacity: 0.7;
        }
        .copilot-card:hover, .gen-card:hover {
            transform: translateY(-2px);
            box-shadow: var(--card-hover-shadow), inset 0 1px 0 var(--glass-highlight);
            border-color: rgba(var(--accent-rgb), 0.35);
        }

        .copilot-card.hint-card, .gen-card.hint-card {
            border-right-color: #f59e0b;
            --accent-glow: rgba(245, 158, 11, 0.14);
        }
        .copilot-card.challenge-card, .gen-card.challenge-card {
            border-right-color: #ef4444;
            --accent-glow: rgba(239, 68, 68, 0.14);
        }
        .copilot-card.skill-card, .gen-card.skill-card {
            border-right-color: #10b981;
            --accent-glow: rgba(16, 185, 129, 0.14);
        }
        .copilot-card.arch-card, .gen-card.arch-card {
            border-right-color: #3b82f6;
            --accent-glow: rgba(59, 130, 246, 0.14);
        }

        .copilot-card-header, .gen-card-header {
            font-weight: 700;
            font-size: 15px;
            color: var(--text-color);
            margin-bottom: 10px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            position: relative;
            z-index: 1;
        }
        .copilot-card-title-group {
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .copilot-card-icon {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 26px;
            height: 26px;
            border-radius: 8px;
            background: rgba(var(--text-rgb), 0.06);
            border: 1px solid var(--glass-border);
            font-size: 14px;
        }

        /* برچسب‌های وضعیت متالیک (Metallic Status Badges) */
        .copilot-badge, .gen-card-badge {
            font-size: 11px;
            font-weight: 600;
            padding: 3px 10px;
            border-radius: 9999px;
            background: linear-gradient(135deg, rgba(var(--text-rgb), 0.12) 0%, rgba(var(--text-rgb), 0.04) 100%);
            border: 1px solid rgba(var(--text-rgb), 0.14);
            color: var(--text-color);
            letter-spacing: 0.2px;
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.1);
            white-space: nowrap;
        }
        .copilot-card.hint-card .copilot-badge, .gen-card.hint-card .gen-card-badge {
            color: #fbbf24;
            border-color: rgba(245, 158, 11, 0.35);
            background: rgba(245, 158, 11, 0.12);
        }
        .copilot-card.challenge-card .copilot-badge, .gen-card.challenge-card .gen-card-badge {
            color: #f87171;
            border-color: rgba(239, 68, 68, 0.35);
            background: rgba(239, 68, 68, 0.12);
        }
        .copilot-card.skill-card .copilot-badge, .gen-card.skill-card .gen-card-badge {
            color: #34d399;
            border-color: rgba(16, 185, 129, 0.35);
            background: rgba(16, 185, 129, 0.12);
        }
        .copilot-card.arch-card .copilot-badge, .gen-card.arch-card .gen-card-badge {
            color: #60a5fa;
            border-color: rgba(59, 130, 246, 0.35);
            background: rgba(59, 130, 246, 0.12);
        }

        .copilot-card-body, .gen-card-body {
            font-size: 14px;
            color: var(--text-color);
            opacity: 0.92;
            line-height: 1.75;
            position: relative;
            z-index: 1;
        }
        .copilot-card-body p:first-child, .gen-card-body p:first-child { margin-top: 0; }
        .copilot-card-body p:last-child, .gen-card-body p:last-child { margin-bottom: 0; }

        /* ۲. چک‌لیست تعاملی پروژه با چک‌باکس برداری (SVG) و نوار پیشرفت زنده */
        .gen-checklist {
            background: linear-gradient(
                145deg,
                rgba(var(--panel-rgb), 0.88) 0%,
                rgba(var(--panel-rgb), 0.62) 100%
            );
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border: 1px solid var(--glass-border);
            border-radius: 14px;
            padding: 18px 20px;
            box-shadow: var(--card-shadow), inset 0 1px 0 var(--glass-highlight);
        }
        .gen-checklist-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
            font-weight: 700;
            font-size: 14px;
            color: var(--text-color);
        }
        .gen-progress-text {
            font-size: 12px;
            color: var(--accent-color);
            font-weight: 700;
            direction: ltr;
            padding: 2px 10px;
            border-radius: 9999px;
            background: var(--accent-soft);
            border: 1px solid rgba(var(--accent-rgb), 0.25);
            transition: transform 0.25s var(--ease-spring), background-color 0.25s ease;
        }
        .gen-progress-text.pulse {
            transform: scale(1.08);
        }

        /* نوار پیشرفت مدرن (Progress Bar) */
        .progress-bar, .gen-progress-bar-bg {
            width: 100%;
            height: 7px;
            background-color: rgba(var(--text-rgb), 0.08);
            border-radius: 9999px;
            overflow: hidden;
            margin-bottom: 16px;
            position: relative;
            box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.2);
        }
        .progress-bar-fill, .gen-progress-bar-fill {
            height: 100%;
            background: linear-gradient(90deg, var(--accent-color) 0%, rgba(var(--accent-rgb), 0.75) 100%);
            border-radius: 9999px;
            width: 0%;
            transition: width 0.55s var(--ease-smooth);
            box-shadow: 0 0 12px rgba(var(--accent-rgb), 0.55);
        }

        .gen-task-item {
            display: flex;
            align-items: flex-start;
            gap: 12px;
            padding: 10px 12px;
            margin-bottom: 4px;
            border-radius: 10px;
            border: 1px solid transparent;
            cursor: pointer;
            transition: background-color 0.2s var(--ease-smooth), border-color 0.2s var(--ease-smooth), transform 0.15s ease;
            user-select: none;
            position: relative;
        }
        .gen-task-item:last-child {
            margin-bottom: 0;
        }
        .gen-task-item:hover {
            background-color: rgba(var(--text-rgb), 0.04);
            border-color: rgba(var(--text-rgb), 0.06);
        }
        .gen-task-item:active {
            transform: scale(0.995);
        }

        /* چک‌باکس سفارشی برداری (Custom Vector SVG Checkbox) با انیمیشن فنری */
        .gen-task-item input[type="checkbox"] {
            appearance: none;
            -webkit-appearance: none;
            width: 20px;
            height: 20px;
            border: 2px solid rgba(var(--text-rgb), 0.28);
            border-radius: 6px;
            margin-top: 2px;
            cursor: pointer;
            position: relative;
            flex-shrink: 0;
            background-color: rgba(var(--panel-rgb), 0.5);
            transition: background-color 0.25s var(--ease-smooth), border-color 0.25s var(--ease-smooth), transform 0.3s var(--ease-spring), box-shadow 0.25s ease;
        }
        .gen-task-item:hover input[type="checkbox"]:not(:checked) {
            border-color: var(--accent-color);
            box-shadow: 0 0 0 3px rgba(var(--accent-rgb), 0.12);
        }
        .gen-task-item input[type="checkbox"]:checked {
            background-color: var(--accent-color);
            border-color: var(--accent-color);
            transform: scale(1.06);
            box-shadow: 0 3px 10px rgba(var(--accent-rgb), 0.4);
        }
        .gen-task-item input[type="checkbox"]::after {
            content: "";
            position: absolute;
            inset: 0;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='3.2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='20 6 9 17 4 12'%3E%3C/polyline%3E%3C/svg%3E");
            background-size: 13px 13px;
            background-position: center;
            background-repeat: no-repeat;
            transform: scale(0) rotate(-12deg);
            opacity: 0;
            transition: transform 0.28s var(--ease-spring), opacity 0.2s ease;
        }
        .gen-task-item input[type="checkbox"]:checked::after {
            transform: scale(1) rotate(0deg);
            opacity: 1;
        }

        /* پشتیبانی از المان SVG صریح در صورت رندر از سمت chat_panel */
        .custom-checkbox {
            width: 20px;
            height: 20px;
            border: 2px solid rgba(var(--text-rgb), 0.28);
            border-radius: 6px;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
            margin-top: 2px;
            background-color: rgba(var(--panel-rgb), 0.5);
            transition: all 0.28s var(--ease-spring);
            pointer-events: none;
        }
        .custom-checkbox svg {
            width: 13px;
            height: 13px;
            stroke: #ffffff;
            stroke-width: 3.2;
            fill: none;
            stroke-linecap: round;
            stroke-linejoin: round;
            transform: scale(0);
            opacity: 0;
            transition: transform 0.28s var(--ease-spring), opacity 0.2s ease;
        }
        .gen-task-item.completed .custom-checkbox,
        .gen-task-item input[type="checkbox"]:checked + .custom-checkbox {
            background-color: var(--accent-color);
            border-color: var(--accent-color);
            box-shadow: 0 3px 10px rgba(var(--accent-rgb), 0.4);
        }
        .gen-task-item.completed .custom-checkbox svg,
        .gen-task-item input[type="checkbox"]:checked + .custom-checkbox svg {
            transform: scale(1);
            opacity: 1;
        }

        .gen-task-label {
            font-size: 14px;
            color: var(--text-color);
            line-height: 1.65;
            transition: color 0.28s ease, opacity 0.28s ease, transform 0.28s ease;
            flex: 1;
        }
        .gen-task-item.completed .gen-task-label {
            text-decoration: line-through;
            color: var(--muted-color);
            opacity: 0.55;
        }

        /* ۳. فرم‌های تعاملی انتخاب تکنولوژی (Modern Interactive Tech Stack Form) */
        .gen-form-card {
            background: linear-gradient(
                145deg,
                rgba(var(--panel-rgb), 0.88) 0%,
                rgba(var(--panel-rgb), 0.62) 100%
            );
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border: 1px solid var(--glass-border);
            border-radius: 14px;
            padding: 18px 20px;
            display: flex;
            flex-direction: column;
            gap: 14px;
            box-shadow: var(--card-shadow), inset 0 1px 0 var(--glass-highlight);
        }
        .gen-form-title {
            font-weight: 700;
            font-size: 15px;
            color: var(--text-color);
            display: flex;
            align-items: center;
            gap: 8px;
            padding-bottom: 8px;
            border-bottom: 1px solid var(--glass-border);
        }
        .gen-form-group {
            display: flex;
            flex-direction: column;
            gap: 8px;
        }
        .gen-form-label {
            font-size: 13px;
            color: var(--muted-color);
            font-weight: 600;
        }
        .gen-form-select, .gen-form-input {
            background-color: rgba(var(--text-rgb), 0.05);
            color: var(--text-color);
            border: 1px solid rgba(var(--text-rgb), 0.12);
            border-radius: 10px;
            padding: 10px 14px;
            font-family: var(--chat-font), Tahoma, sans-serif;
            font-size: 13px;
            outline: none;
            transition: border-color 0.22s ease, box-shadow 0.22s ease, background-color 0.22s ease;
        }
        .gen-form-select option {
            background-color: var(--panel-color);
            color: var(--text-color);
        }
        .gen-form-select:hover:not(:disabled), .gen-form-input:hover:not(:disabled) {
            border-color: rgba(var(--text-rgb), 0.24);
        }
        .gen-form-select:focus, .gen-form-input:focus {
            border-color: var(--accent-color);
            box-shadow: 0 0 0 3px rgba(var(--accent-rgb), 0.18);
            background-color: rgba(var(--panel-rgb), 0.9);
        }
        .gen-form-options {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
        }

        /* چیپ‌های گزینش مدرن (Tag/Chip Selectors) */
        .gen-option-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 6px 14px;
            background-color: rgba(var(--text-rgb), 0.04);
            color: var(--text-color);
            border: 1px solid rgba(var(--text-rgb), 0.12);
            border-radius: 9999px;
            font-size: 12.5px;
            font-weight: 600;
            cursor: pointer;
            user-select: none;
            transition: all 0.22s var(--ease-spring);
        }
        .gen-option-pill:hover {
            border-color: rgba(var(--accent-rgb), 0.5);
            background-color: rgba(var(--accent-rgb), 0.08);
            transform: translateY(-1px);
        }
        .gen-option-pill.selected {
            background: linear-gradient(135deg, var(--accent-color) 0%, rgba(var(--accent-rgb), 0.82) 100%);
            color: #ffffff;
            border-color: var(--accent-color);
            box-shadow: 0 4px 12px rgba(var(--accent-rgb), 0.32);
            transform: translateY(-1px);
        }

        /* دکمه ارسال فرم با گرادیانت ظریف و ترنزیشن پویا */
        .gen-form-submit {
            align-self: flex-start;
            background: linear-gradient(135deg, var(--accent-color) 0%, rgba(var(--accent-rgb), 0.82) 100%);
            color: #ffffff;
            border: 1px solid rgba(255, 255, 255, 0.14);
            border-radius: 10px;
            padding: 9px 22px;
            font-family: var(--chat-font), Tahoma, sans-serif;
            font-size: 13px;
            font-weight: 700;
            cursor: pointer;
            box-shadow: 0 4px 14px rgba(var(--accent-rgb), 0.3);
            transition: transform 0.2s var(--ease-spring), box-shadow 0.2s ease, opacity 0.2s ease;
            margin-top: 6px;
        }
        .gen-form-submit:hover:not(:disabled) {
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(var(--accent-rgb), 0.45);
        }
        .gen-form-submit:active:not(:disabled) {
            transform: translateY(0) scale(0.97);
        }
        .gen-form-submit:disabled {
            opacity: 0.65;
            cursor: default;
            box-shadow: none;
        }

        /* ۴. دکمه‌های پیشنهاد هوشمند کپسولی (Capsule Action Chips with Accent Glow) */
        .gen-chips-container {
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            margin-top: 14px;
        }
        .action-chip, .gen-chip {
            display: inline-flex;
            align-items: center;
            gap: 7px;
            background: linear-gradient(
                135deg,
                rgba(var(--panel-rgb), 0.85) 0%,
                rgba(var(--panel-rgb), 0.6) 100%
            );
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            color: var(--text-color);
            border: 1px solid rgba(var(--text-rgb), 0.12);
            border-radius: 9999px;
            padding: 7px 16px;
            font-family: var(--chat-font), Tahoma, sans-serif;
            font-size: 12.5px;
            font-weight: 600;
            text-decoration: none !important;
            cursor: pointer;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.12), inset 0 1px 0 var(--glass-highlight);
            transition: transform 0.24s var(--ease-spring), box-shadow 0.24s var(--ease-smooth), background 0.24s ease, border-color 0.24s ease, color 0.2s ease;
            user-select: none;
        }
        .action-chip:hover, .gen-chip:hover {
            background: linear-gradient(135deg, var(--accent-color) 0%, rgba(var(--accent-rgb), 0.85) 100%);
            color: #ffffff !important;
            border-color: var(--accent-color);
            transform: translateY(-2px);
            box-shadow: 0 6px 18px rgba(var(--accent-rgb), 0.38), 0 0 12px rgba(var(--accent-rgb), 0.25);
        }
        .action-chip:active, .gen-chip:active {
            transform: translateY(0) scale(0.96);
            box-shadow: 0 2px 6px rgba(var(--accent-rgb), 0.25);
        }

        /* ========================================================================= */
        /* --- استایل‌های ۵ کامپوننت تحلیلی و بصری جدید (Analytical & Visual UI) --- */
        /* ========================================================================= */

        /* ۵. درخت بصری و تعاملی معماری پروژه (.tree-card) */
        .tree-card {
            border-right-color: #3b82f6;
            --accent-glow: rgba(59, 130, 246, 0.16);
        }
        .tree-copy-all-btn {
            padding: 5px 14px !important;
            font-size: 12px !important;
        }
        .tree-canvas-container {
            direction: ltr;
            text-align: left;
            background: rgba(0, 0, 0, 0.16);
            border: 1px solid var(--glass-border);
            border-radius: 10px;
            padding: 12px 14px;
            margin-top: 8px;
            overflow-x: auto;
            font-family: Consolas, "Courier New", monospace !important;
        }
        .tree-node {
            position: relative;
        }
        .tree-children {
            margin-left: 19px;
            padding-left: 12px;
            border-left: 1px dashed rgba(var(--text-rgb), 0.15);
            overflow: hidden;
            transition: max-height 0.25s var(--ease-smooth), opacity 0.2s ease;
        }
        .folder-node.collapsed > .tree-children {
            display: none;
        }
        .tree-item-row {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 5px 8px;
            border-radius: 7px;
            cursor: pointer;
            transition: background-color 0.18s ease;
            position: relative;
        }
        .tree-item-row:hover {
            background-color: rgba(var(--text-rgb), 0.06);
        }
        .tree-caret {
            display: inline-block;
            width: 14px;
            text-align: center;
            color: var(--muted-color);
            font-size: 12px;
            transition: transform 0.2s ease;
            user-select: none;
        }
        .folder-node.collapsed > .tree-item-row .tree-caret {
            transform: rotate(-90deg);
        }
        .tree-caret-placeholder {
            display: inline-block;
            width: 14px;
        }
        .tree-folder-icon {
            color: #fbbf24;
            flex-shrink: 0;
        }
        .tree-file-badge {
            font-size: 10px;
            font-weight: 700;
            padding: 1px 6px;
            border-radius: 4px;
            border: 1px solid;
            font-family: Consolas, monospace !important;
            flex-shrink: 0;
        }
        .tree-item-name {
            font-family: Consolas, "Courier New", monospace !important;
            font-size: 13px;
            color: var(--text-color);
            font-weight: 600;
        }
        .folder-name {
            color: #60a5fa;
        }
        .tree-item-desc {
            font-family: var(--chat-font), Tahoma, sans-serif !important;
            font-size: 11.5px;
            color: var(--muted-color);
            margin-left: 8px;
            direction: rtl;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            max-width: 280px;
        }
        .tree-path-copy-btn {
            margin-left: auto;
            opacity: 0;
            background: rgba(var(--accent-rgb), 0.15);
            color: var(--text-color);
            border: 1px solid rgba(var(--accent-rgb), 0.35);
            border-radius: 9999px;
            padding: 2px 10px;
            font-family: var(--chat-font), Tahoma, sans-serif !important;
            font-size: 11px;
            cursor: pointer;
            transition: opacity 0.18s ease, background-color 0.18s ease, transform 0.18s ease;
        }
        .tree-item-row:hover .tree-path-copy-btn {
            opacity: 1;
        }
        .tree-path-copy-btn:hover {
            background: var(--accent-color);
            color: #ffffff;
            transform: scale(1.04);
        }

        /* ۶ و ۷. بوم‌های نمودار Chart.js (Benchmark Bar Chart & Security Radar Chart) */
        .chart-canvas-wrap {
            position: relative;
            width: 100%;
            margin: 10px 0 6px 0;
            padding: 8px;
            box-sizing: border-box;
            background: rgba(0, 0, 0, 0.1);
            border: 1px solid var(--glass-border);
            border-radius: 12px;
        }
        .benchmark-bars-list {
            display: flex;
            flex-direction: column;
            gap: 10px;
            margin-top: 8px;
        }
        .benchmark-bars-list.chart-js-active {
            display: none;
        }
        .benchmark-row {
            display: flex;
            flex-direction: column;
            gap: 5px;
            padding: 6px 8px;
            border-radius: 8px;
            transition: background-color 0.2s ease;
        }
        .benchmark-row:hover {
            background-color: rgba(var(--text-rgb), 0.04);
        }
        .benchmark-row-meta {
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 13px;
        }
        .benchmark-label {
            font-weight: 600;
            color: var(--text-color);
            font-family: Consolas, var(--chat-font), monospace;
        }
        .benchmark-val {
            font-size: 12px;
            color: var(--accent-color);
            font-weight: 700;
            direction: ltr;
        }
        .benchmark-track {
            width: 100%;
            height: 10px;
            background: rgba(var(--text-rgb), 0.07);
            border-radius: 6px;
            overflow: hidden;
        }
        .benchmark-fill {
            height: 100%;
            border-radius: 6px;
            background: linear-gradient(90deg, var(--accent-color) 0%, rgba(var(--accent-rgb), 0.65) 100%);
            box-shadow: 0 0 10px rgba(var(--accent-rgb), 0.35);
            transition: width 0.6s var(--ease-smooth);
        }

        .radar-summary-table {
            margin: 10px 0 0 0 !important;
            font-size: 12.5px;
            border-radius: 10px;
        }
        .radar-summary-table th, .radar-summary-table td {
            padding: 8px 12px !important;
        }
        .radar-score-rec {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 9999px;
            background: var(--accent-soft);
            color: var(--accent-color);
            border: 1px solid rgba(var(--accent-rgb), 0.3);
            font-weight: 700;
            direction: ltr;
        }
        .radar-score-alt {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 9999px;
            background: rgba(var(--muted-rgb), 0.14);
            color: var(--muted-color);
            font-weight: 600;
            direction: ltr;
        }

        /* ۸. ماتریس تعاملی ارزیابی مزایا و معایب (.matrix-table) */
        .matrix-table-wrapper {
            overflow-x: auto;
            margin-top: 8px;
            border-radius: 10px;
        }
        .matrix-table {
            margin: 0 !important;
            border: 1px solid var(--glass-border) !important;
            background: rgba(0, 0, 0, 0.12);
        }
        .matrix-table tbody tr:nth-child(even) {
            background-color: rgba(var(--text-rgb), 0.025);
        }
        .matrix-table tbody tr:hover {
            background-color: rgba(var(--text-rgb), 0.05);
        }
        .matrix-th-inner {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            flex-wrap: wrap;
        }
        .matrix-winner-head {
            background: linear-gradient(135deg, rgba(var(--accent-rgb), 0.18) 0%, rgba(var(--panel-rgb), 0.9) 100%) !important;
            border-bottom: 2px solid var(--accent-color) !important;
        }
        .matrix-winner-col {
            background-color: rgba(var(--accent-rgb), 0.045);
        }
        .matrix-recommended-badge {
            font-size: 10.5px;
            font-weight: 700;
            padding: 2px 9px;
            border-radius: 9999px;
            background: linear-gradient(135deg, var(--accent-color) 0%, rgba(var(--accent-rgb), 0.8) 100%);
            color: #ffffff;
            box-shadow: 0 2px 8px rgba(var(--accent-rgb), 0.35);
            white-space: nowrap;
        }
        .matrix-mono {
            font-family: Consolas, "Courier New", var(--chat-font), monospace !important;
            font-weight: 700;
            font-size: 13px;
        }
        .status-dot {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            margin-left: 8px;
            vertical-align: middle;
        }
        .status-dot-neon {
            background-color: var(--status-success);
            box-shadow: 0 0 8px var(--status-success);
        }
        .status-dot-amber {
            background-color: var(--status-warning);
            box-shadow: 0 0 6px rgba(245, 158, 11, 0.45);
        }

        /* ۹. کارنامه کیفیت و استاندارد کد (.scorecard-widget) */
        .scorecard-widget {
            border-right-color: #10b981;
        }
        .scorecard-main-grid {
            display: flex;
            align-items: center;
            gap: 22px;
            margin-top: 8px;
            flex-wrap: wrap;
        }
        .scorecard-gauge-box {
            position: relative;
            width: 104px;
            height: 104px;
            flex-shrink: 0;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .scorecard-circular-svg {
            width: 104px;
            height: 104px;
            transform: rotate(-90deg);
        }
        .scorecard-circle-bg {
            fill: none;
            stroke: rgba(var(--text-rgb), 0.1);
            stroke-width: 8;
        }
        .scorecard-circle-fg {
            fill: none;
            stroke-width: 8;
            stroke-linecap: round;
            transition: stroke-dashoffset 0.8s var(--ease-smooth);
            filter: drop-shadow(0 0 6px rgba(16, 185, 129, 0.35));
        }
        .scorecard-gauge-Number {
            position: absolute;
            inset: 0;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            direction: ltr;
        }
        .scorecard-big-num {
            font-size: 22px;
            font-weight: 800;
            color: var(--text-color);
            line-height: 1.1;
        }
        .scorecard-num-sub {
            font-size: 10px;
            color: var(--muted-color);
        }
        .scorecard-metrics-col {
            flex: 1;
            min-width: 220px;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        .scorecard-summary-text {
            font-size: 13.5px;
            color: var(--text-color);
            opacity: 0.9;
            margin-bottom: 2px;
        }
        .scorecard-metric-row {
            display: flex;
            flex-direction: column;
            gap: 4px;
        }
        .scorecard-metric-header {
            display: flex;
            justify-content: space-between;
            font-size: 12.5px;
            font-weight: 600;
        }
        .scorecard-metric-val {
            color: var(--accent-color);
            direction: ltr;
            font-weight: 700;
        }
        .scorecard-bar-bg {
            margin-bottom: 0 !important;
            height: 6px !important;
        }

        /* جعبه‌های راهنمایی آکاردئونی تاشو (Spoiler Hints) در کارنامه کد */
        .scorecard-spoilers-wrap {
            margin-top: 16px;
            padding-top: 12px;
            border-top: 1px dashed var(--glass-border);
            display: flex;
            flex-direction: column;
            gap: 8px;
        }
        .scorecard-spoilers-title {
            font-size: 13px;
            font-weight: 700;
            color: var(--muted-color);
            margin-bottom: 2px;
        }
        .scorecard-spoiler {
            background: rgba(var(--text-rgb), 0.035);
            border: 1px solid var(--glass-border);
            border-radius: 10px;
            padding: 10px 14px;
            cursor: pointer;
            transition: background-color 0.2s ease, border-color 0.2s ease;
            user-select: none;
        }
        .scorecard-spoiler:hover {
            background: rgba(var(--text-rgb), 0.06);
            border-color: rgba(var(--accent-rgb), 0.35);
        }
        .scorecard-spoiler-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 13px;
            font-weight: 600;
            color: var(--text-color);
        }
        .scorecard-spoiler-chevron {
            font-size: 11px;
            color: var(--muted-color);
            transition: transform 0.25s var(--ease-smooth);
        }
        .scorecard-spoiler.open .scorecard-spoiler-chevron {
            transform: rotate(-90deg);
            color: var(--accent-color);
        }
        .scorecard-spoiler-body {
            display: none;
            margin-top: 8px;
            padding-top: 8px;
            border-top: 1px solid rgba(var(--text-rgb), 0.06);
            font-size: 13px;
            color: var(--text-color);
            opacity: 0.9;
            line-height: 1.7;
        }
        .scorecard-spoiler.open .scorecard-spoiler-body {
            display: block;
        }

        /* پنجره اطلاعاتی شناور سفارشی (Floating Glass Tooltip) */
        #ccr-floating-tooltip {
            position: fixed;
            z-index: 9999;
            pointer-events: none;
            background: rgba(18, 18, 24, 0.94);
            color: #f8fafc;
            border: 1px solid rgba(255, 255, 255, 0.14);
            border-radius: 8px;
            padding: 6px 12px;
            font-size: 12px;
            line-height: 1.5;
            max-width: 300px;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
            opacity: 0;
            transform: translateY(4px);
            transition: opacity 0.15s ease, transform 0.15s ease;
        }
        #ccr-floating-tooltip.visible {
            opacity: 1;
            transform: translateY(0);
        }

    </style>
    
    <!-- متغیرهای پویای پایتون در اینجا تزریق می‌شوند تا اولویت بالاتری داشته باشند -->
    <style id="dynamic-font">
        /*DYNAMIC_FONT*/
    </style>
</head>
<body>
    <div id="scroll-container">
        <div id="loading-indicator">⏳ در حال بارگذاری پیام‌های قدیمی...</div>
        <div id="chat-content"></div>
    </div>
    <div id="ccr-floating-tooltip"></div>

    <script>
        let allMessages = [];
        let renderIndex = 0;
        const BATCH_SIZE = 10;
        let scrollContainer = document.getElementById('scroll-container');
        let chatContent = document.getElementById('chat-content');
        let floatingTooltip = document.getElementById('ccr-floating-tooltip');
        let isLoading = false;
        window._ccrChartInstances = {};

        // مخزن امن نگهداری متن خام اصلی و وضعیت پیوست پیام‌های کاربر (بدون خواندن از innerText)
        window.__ccrUserMessages = new Map();
        let activeEditMsgId = null;

        // آیکون‌های برداری کپی کد (تزریق ایمن از resources/icons/Copy.svg در پایتون) و آیکون تیک تایید
        const CCR_COPY_ICON_SVG = __CCR_COPY_ICON_SVG_JSON__;
        const CCR_CHECK_ICON_SVG = __CCR_CHECK_ICON_SVG_JSON__;

        const CCR_CODE_LANG_MAP = {
            py: 'Python',
            python: 'Python',
            python3: 'Python',
            js: 'JavaScript',
            javascript: 'JavaScript',
            mjs: 'JavaScript',
            cjs: 'JavaScript',
            ts: 'TypeScript',
            typescript: 'TypeScript',
            jsx: 'JSX',
            tsx: 'TSX',
            cpp: 'C++',
            'c++': 'C++',
            cc: 'C++',
            cxx: 'C++',
            hpp: 'C++',
            c: 'C',
            h: 'C',
            cs: 'C#',
            csharp: 'C#',
            'c#': 'C#',
            java: 'Java',
            rs: 'Rust',
            rust: 'Rust',
            go: 'Go',
            golang: 'Go',
            sh: 'Bash',
            bash: 'Bash',
            shell: 'Bash',
            zsh: 'Bash',
            ps1: 'PowerShell',
            powershell: 'PowerShell',
            pwsh: 'PowerShell',
            bat: 'Batch',
            cmd: 'Batch',
            html: 'HTML',
            htm: 'HTML',
            xml: 'XML',
            svg: 'SVG',
            css: 'CSS',
            scss: 'SCSS',
            sass: 'SASS',
            less: 'LESS',
            json: 'JSON',
            jsonc: 'JSON',
            yaml: 'YAML',
            yml: 'YAML',
            toml: 'TOML',
            ini: 'INI',
            sql: 'SQL',
            sqlite: 'SQL',
            postgresql: 'SQL',
            postgres: 'SQL',
            mysql: 'SQL',
            md: 'Markdown',
            markdown: 'Markdown',
            php: 'PHP',
            rb: 'Ruby',
            ruby: 'Ruby',
            kt: 'Kotlin',
            kotlin: 'Kotlin',
            swift: 'Swift',
            dart: 'Dart',
            dockerfile: 'Dockerfile',
            docker: 'Dockerfile',
            diff: 'Diff',
            plaintext: 'Text',
            text: 'Text',
            txt: 'Text'
        };

        function ccrEscapeHtml(str) {
            return String(str ?? '')
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;');
        }

        function ccrFormatCodeLangLabel(rawLang) {
            const firstToken = String(rawLang || '').trim().split(/\\s+/)[0] || '';
            const cleaned = firstToken.replace(/^language-|^lang-/i, '').trim();
            if (!cleaned) return 'Code';
            const lower = cleaned.toLowerCase();
            if (Object.prototype.hasOwnProperty.call(CCR_CODE_LANG_MAP, lower)) {
                return CCR_CODE_LANG_MAP[lower];
            }
            const safeToken = cleaned.replace(/[^a-zA-Z0-9_+#.-]/g, '').slice(0, 24);
            if (!safeToken) return 'Code';
            return safeToken.charAt(0).toUpperCase() + safeToken.slice(1);
        }

        function ccrExtractCodeLangFromElement(codeEl) {
            if (!codeEl) return '';
            const cls = String(codeEl.className || '');
            const match = cls.match(/(?:^|\\s)(?:language-|lang-)([^\\s]+)/i);
            if (match && match[1]) {
                return match[1];
            }
            const dataLang = codeEl.getAttribute('data-lang') || codeEl.getAttribute('data-language');
            if (dataLang) return dataLang;
            if (codeEl.result && codeEl.result.language) {
                return codeEl.result.language;
            }
            return '';
        }

        function buildCcrCodeBlockHtml(codeHtml, rawLang) {
            const langToken = String(rawLang || '').trim().split(/\\s+/)[0].replace(/[^a-zA-Z0-9_+#.-]/g, '');
            const displayLang = ccrEscapeHtml(ccrFormatCodeLangLabel(langToken));
            const langClass = langToken ? ` language-${ccrEscapeHtml(langToken.toLowerCase())}` : '';
            return (
                `<div class="ccr-code-block" dir="ltr">` +
                    `<div class="ccr-code-header">` +
                        `<button type="button" class="ccr-copy-code-btn" dir="rtl" title="کپی کد" aria-label="کپی کد">` +
                            `<span class="ccr-copy-icon">${CCR_COPY_ICON_SVG}</span>` +
                            `<span class="ccr-copy-label">کپی کد</span>` +
                        `</button>` +
                        `<span class="ccr-code-lang">${displayLang}</span>` +
                    `</div>` +
                    `<pre class="ccr-code-pre"><code class="hljs${langClass}">${codeHtml}</code></pre>` +
                `</div>`
            );
        }

        // پیکربندی دفاعی renderer.code در صورت وجود marked.js (پشتیبانی هم‌زمان از امضای جدید و کلاسیک)
        if (typeof marked !== 'undefined') {
            try {
                const ccrRenderer = typeof marked.Renderer === 'function' ? new marked.Renderer() : {};
                ccrRenderer.code = function(codeOrToken, infostring) {
                    const isTokenObj = (codeOrToken !== null && typeof codeOrToken === 'object');
                    const rawCode = isTokenObj ? String(codeOrToken.text ?? '') : String(codeOrToken ?? '');
                    const rawLang = isTokenObj ? String(codeOrToken.lang ?? '') : String(infostring ?? '');
                    const langToken = rawLang.trim().split(/\\s+/)[0] || '';
                    let renderedCode = ccrEscapeHtml(rawCode);
                    if (typeof hljs !== 'undefined') {
                        try {
                            if (langToken && typeof hljs.getLanguage === 'function' && hljs.getLanguage(langToken)) {
                                renderedCode = hljs.highlight(rawCode, { language: langToken, ignoreIllegals: true }).value;
                            }
                        } catch (_) {
                            renderedCode = ccrEscapeHtml(rawCode);
                        }
                    }
                    return buildCcrCodeBlockHtml(renderedCode, langToken);
                };
                if (typeof marked.use === 'function') {
                    marked.use({ renderer: ccrRenderer });
                } else if (typeof marked.setOptions === 'function') {
                    marked.setOptions({ renderer: ccrRenderer });
                }
            } catch (_) {}
        }

        function highlightAll() {
            if (typeof hljs !== 'undefined') {
                document.querySelectorAll('pre code').forEach((block) => {
                    if (block.dataset && block.dataset.highlighted === 'yes') return;
                    hljs.highlightElement(block);
                });
            }
        }

        // تابع تکرارپذیر (Idempotent) برای پیچیدن بلوک‌های <pre><code> در هدر .ccr-code-block بدون ایجاد هدر تکراری
        window.enhanceCodeBlocks = function(rootEl) {
            const scope = rootEl || chatContent;
            if (!scope || typeof scope.querySelectorAll !== 'function') return;

            scope.querySelectorAll('pre').forEach((preEl) => {
                if (preEl.closest('.ccr-code-block')) return;
                if (preEl.closest('.tree-canvas-container') || preEl.closest('.user-inline-edit-card')) return;

                const codeEl = preEl.querySelector('code');
                if (!codeEl) return;

                const rawLang = ccrExtractCodeLangFromElement(codeEl);
                const displayLang = ccrFormatCodeLangLabel(rawLang);

                const wrapper = document.createElement('div');
                wrapper.className = 'ccr-code-block';
                wrapper.setAttribute('dir', 'ltr');

                const header = document.createElement('div');
                header.className = 'ccr-code-header';

                const copyBtn = document.createElement('button');
                copyBtn.type = 'button';
                copyBtn.className = 'ccr-copy-code-btn';
                copyBtn.setAttribute('dir', 'rtl');
                copyBtn.setAttribute('title', 'کپی کد');
                copyBtn.setAttribute('aria-label', 'کپی کد');

                const iconSpan = document.createElement('span');
                iconSpan.className = 'ccr-copy-icon';
                iconSpan.innerHTML = CCR_COPY_ICON_SVG;

                const labelSpan = document.createElement('span');
                labelSpan.className = 'ccr-copy-label';
                labelSpan.textContent = 'کپی کد';

                copyBtn.appendChild(iconSpan);
                copyBtn.appendChild(labelSpan);

                const langSpan = document.createElement('span');
                langSpan.className = 'ccr-code-lang';
                langSpan.textContent = displayLang;

                header.appendChild(copyBtn);
                header.appendChild(langSpan);

                preEl.classList.add('ccr-code-pre');
                if (preEl.parentNode) {
                    preEl.parentNode.insertBefore(wrapper, preEl);
                }
                wrapper.appendChild(header);
                wrapper.appendChild(preEl);
            });
        };

        // راهبرد کپی ترکیبی: اولویت ۱ پل پایتون QWebChannel، پشتیبان ۱ Clipboard API، پشتیبان ۲ textarea موقت
        async function copyCodeText(text) {
            const payload = String(text ?? '');

            // ۱. اولویت اول: پل ارتباطی پایتون (QWebChannel) برای کپی ۱۰۰٪ مطمئن در کلیپ‌بورد سیستم
            const activeBridge = window.ccrBridge || window.bridge;
            if (activeBridge && typeof activeBridge.copyCode === 'function') {
                try {
                    activeBridge.copyCode(payload);
                    return true;
                } catch (_) {}
            }

            // ۲. پشتیبان اول: navigator.clipboard.writeText
            if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
                try {
                    await navigator.clipboard.writeText(payload);
                    return true;
                } catch (_) {}
            }

            // ۳. پشتیبان دوم: textarea موقت خارج از دید + document.execCommand('copy')
            try {
                const ta = document.createElement('textarea');
                ta.value = payload;
                ta.setAttribute('readonly', '');
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                ta.style.pointerEvents = 'none';
                ta.style.left = '-9999px';
                ta.style.top = '0';
                document.body.appendChild(ta);
                ta.focus();
                ta.select();
                const ok = document.execCommand('copy');
                document.body.removeChild(ta);
                if (ok) return true;
            } catch (_) {}

            // ۴. پشتیبان نهایی در صورت محدودیت مرورگر پیش از اتصال QWebChannel
            try {
                if (payload.length <= 32000 && typeof triggerPythonAction === 'function') {
                    triggerPythonAction('copy_text', 0, { text: payload });
                    return true;
                }
            } catch (_) {}

            return false;
        }

        function _showCodeCopiedFeedback(btnEl) {
            if (!btnEl) return;
            if (btnEl._copyResetTimer) {
                clearTimeout(btnEl._copyResetTimer);
                btnEl._copyResetTimer = null;
            }

            const iconSpan = btnEl.querySelector('.ccr-copy-icon');
            const labelSpan = btnEl.querySelector('.ccr-copy-label');

            btnEl.classList.add('is-copied');
            if (iconSpan) iconSpan.innerHTML = CCR_CHECK_ICON_SVG;
            if (labelSpan) labelSpan.textContent = 'کپی شد';

            btnEl._copyResetTimer = setTimeout(() => {
                btnEl.classList.remove('is-copied');
                const curIcon = btnEl.querySelector('.ccr-copy-icon');
                const curLabel = btnEl.querySelector('.ccr-copy-label');
                if (curIcon) curIcon.innerHTML = CCR_COPY_ICON_SVG;
                if (curLabel) curLabel.textContent = 'کپی کد';
                btnEl._copyResetTimer = null;
            }, 1800);
        }

        // Event Delegation واحد روی کل سند جهت مدیریت پایدار کلیک دکمه‌های «کپی کد» بدون onclick درون‌خطی
        document.addEventListener('click', function(e) {
            const copyBtn = e.target.closest('.ccr-copy-code-btn');
            if (!copyBtn) return;

            e.preventDefault();
            e.stopPropagation();

            const block = copyBtn.closest('.ccr-code-block');
            const codeEl = block ? block.querySelector('.ccr-code-pre code, pre code') : null;
            if (!codeEl) return;

            let rawCode = codeEl.textContent || '';
            // حذف ایمن یک خط جدید اضافه انتهای رندر بدون دست زدن به تورفتگی‌ها
            if (rawCode.endsWith('\\r\\n')) {
                rawCode = rawCode.slice(0, -2);
            } else if (rawCode.endsWith('\\n') || rawCode.endsWith('\\r')) {
                rawCode = rawCode.slice(0, -1);
            }

            copyCodeText(rawCode).then((copied) => {
                if (copied) {
                    _showCodeCopiedFeedback(copyBtn);
                }
            });
        });

        // =================================================================
        // ساخت و مدیریت دکمه ترکیبی بازتولید ۵ حالته (Split Dropdown Button)
        // =================================================================

        function buildSplitRegenMarkup(msgIdx) {
            return `
                <div class="regen-split-group" data-msg-idx="${msgIdx}">
                    <a href="http://app.action/regenerate?idx=${msgIdx}&mode=normal"
                       class="regen-main-btn"
                       onclick="onRegenOptionSelect(event, ${msgIdx}, 'normal')"
                       title="پردازش مجدد استاندارد (Normal)">
                        <div class="action-icon icon-regen"></div> پردازش مجدد
                    </a>
                    <button type="button"
                            class="regen-dropdown-toggle"
                            onclick="toggleRegenMenu(event, ${msgIdx})"
                            title="گزینه‌های پیشرفته بازتولید پاسخ">
                        <svg class="regen-caret-svg" viewBox="0 0 24 24">
                            <polyline points="6 9 12 15 18 9"></polyline>
                        </svg>
                    </button>
                    <div class="regen-popover" id="regen-popover-${msgIdx}">
                        <div class="regen-popover-header">حالت بازتولید پاسخ را انتخاب کنید:</div>
                        <a href="http://app.action/regenerate?idx=${msgIdx}&mode=longer"
                           class="regen-menu-item"
                           onclick="onRegenOptionSelect(event, ${msgIdx}, 'longer')">
                            <span class="regen-item-icon">
                                <svg viewBox="0 0 24 24">
                                    <line x1="21" y1="10" x2="3" y2="10"></line>
                                    <line x1="21" y1="6" x2="3" y2="6"></line>
                                    <line x1="21" y1="14" x2="3" y2="14"></line>
                                    <line x1="21" y1="18" x2="3" y2="18"></line>
                                </svg>
                            </span>
                            <span class="regen-item-text">
                                <span>طول بیشتر (مفصل‌تر)</span>
                                <span class="regen-item-sub">کالبدشکافی عمیق و بررسی Edge Caseها</span>
                            </span>
                        </a>
                        <a href="http://app.action/regenerate?idx=${msgIdx}&mode=shorter"
                           class="regen-menu-item"
                           onclick="onRegenOptionSelect(event, ${msgIdx}, 'shorter')">
                            <span class="regen-item-icon">
                                <svg viewBox="0 0 24 24">
                                    <polyline points="4 14 10 14 10 20"></polyline>
                                    <polyline points="20 10 14 10 14 4"></polyline>
                                    <line x1="14" y1="10" x2="21" y2="3"></line>
                                    <line x1="3" y1="21" x2="10" y2="14"></line>
                                </svg>
                            </span>
                            <span class="regen-item-text">
                                <span>طول کمتر (خلاصه و تیتروار)</span>
                                <span class="regen-item-sub">حذف حواشی و تمرکز بر نکات کلیدی</span>
                            </span>
                        </a>
                        <a href="http://app.action/regenerate?idx=${msgIdx}&mode=creative"
                           class="regen-menu-item"
                           onclick="onRegenOptionSelect(event, ${msgIdx}, 'creative')">
                            <span class="regen-item-icon">
                                <svg viewBox="0 0 24 24">
                                    <path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83"></path>
                                </svg>
                            </span>
                            <span class="regen-item-text">
                                <span>خلاقیت بیشتر (نوآورانه)</span>
                                <span class="regen-item-sub">معماری‌ها و ایده‌های غیرکلیشه‌ای</span>
                            </span>
                        </a>
                        <a href="http://app.action/regenerate?idx=${msgIdx}&mode=focused"
                           class="regen-menu-item"
                           onclick="onRegenOptionSelect(event, ${msgIdx}, 'focused')">
                            <span class="regen-item-icon">
                                <svg viewBox="0 0 24 24">
                                    <circle cx="12" cy="12" r="10"></circle>
                                    <circle cx="12" cy="12" r="6"></circle>
                                    <circle cx="12" cy="12" r="2"></circle>
                                </svg>
                            </span>
                            <span class="regen-item-text">
                                <span>خلاقیت کمتر (دقیق و استاندارد)</span>
                                <span class="regen-item-sub">پایبندی سخت‌گیرانه به Best Practices</span>
                            </span>
                        </a>
                    </div>
                </div>
            `;
        }

        function upgradeRegenButtons() {
            // تبدیل خودکار لینک‌های ساده regen به دکمه ترکیبی بازشو (اگر از قبل تبدیل نشده باشند)
            document.querySelectorAll('.ai-msg-container').forEach(container => {
                let idx = container.getAttribute('data-idx');
                if (idx === null || idx === undefined) return;
                let actionsDiv = container.querySelector('.actions');
                if (!actionsDiv || actionsDiv.querySelector('.regen-split-group')) return;

                let oldRegenLink = actionsDiv.querySelector(`a[href*="/regen/${idx}"], a[href*="regenerate"]`);
                if (oldRegenLink) {
                    oldRegenLink.outerHTML = buildSplitRegenMarkup(idx);
                }
            });
        }

        function buildMarkdownExportMarkup(msgIdx) {
            return `
                <a href="http://app.action/markdown/${msgIdx}"
                   class="md-export-btn"
                   title="ذخیره پیام به فرمت Markdown (.md)"
                   onclick="onExportMarkdownClick(event, ${msgIdx})">
                    <div class="action-icon icon-md"></div> دانلود MD
                </a>
            `;
        }

        function upgradeMarkdownExportButtons() {
            // افزودن خودکار دکمه «دانلود MD» دقیقاً میان «دانلود PDF» و «شاخه جدید» (در صورت نبود قبلی)
            document.querySelectorAll('.ai-msg-container').forEach(container => {
                let idx = container.getAttribute('data-idx');
                if (idx === null || idx === undefined) return;
                let actionsDiv = container.querySelector('.actions');
                if (!actionsDiv || actionsDiv.querySelector('.md-export-btn, a[href*="/markdown/"]')) return;

                let pdfLink = actionsDiv.querySelector(`a[href*="/pdf/${idx}"], a[href*="/pdf/"]`);
                if (pdfLink) {
                    pdfLink.insertAdjacentHTML('afterend', buildMarkdownExportMarkup(idx));
                }
            });
        }

        function onExportMarkdownClick(event, msgIdx) {
            if (event) {
                event.preventDefault();
                event.stopPropagation();
            }
            if (document.body.classList.contains('is-generating')) {
                return;
            }
            const idxNum = Number(msgIdx);
            if (!Number.isFinite(idxNum) || idxNum < 0) {
                return;
            }
            if (window.ccrBridge && typeof window.ccrBridge.exportMarkdown === 'function') {
                window.ccrBridge.exportMarkdown(idxNum);
            } else {
                window.location.href = `http://app.action/markdown/${idxNum}`;
            }
        }

        function closeAllRegenMenus() {
            document.querySelectorAll('.regen-split-group.open').forEach(grp => {
                grp.classList.remove('open');
            });
        }

        function toggleRegenMenu(event, msgIdx) {
            if (event) {
                event.preventDefault();
                event.stopPropagation();
            }

            let group = document.querySelector(`.regen-split-group[data-msg-idx="${msgIdx}"]`);
            if (!group) return;

            let wasOpen = group.classList.contains('open');
            closeAllRegenMenus();

            if (!wasOpen) {
                let popover = group.querySelector('.regen-popover');
                if (popover) {
                    popover.classList.remove('drop-up');
                    let rect = group.getBoundingClientRect();
                    let spaceBelow = window.innerHeight - rect.bottom;
                    let allAiMsgs = document.querySelectorAll('.ai-msg-container');
                    let isLastAiMsg = (
                        allAiMsgs.length > 0 &&
                        allAiMsgs[allAiMsgs.length - 1].contains(group)
                    );
                    // باز شدن به سمت بالا برای آخرین پیام چت یا زمانی که فضای پایین کمتر از ۲۳۵ پیکسل است
                    if (isLastAiMsg || spaceBelow < 235) {
                        popover.classList.add('drop-up');
                    }
                }
                group.classList.add('open');
            }
        }

        function onRegenOptionSelect(event, msgIdx, mode) {
            if (event) {
                event.preventDefault();
                event.stopPropagation();
            }
            closeAllRegenMenus();
            let selectedMode = mode || 'normal';
            window.location.href = `http://app.action/regenerate?idx=${msgIdx}&mode=${encodeURIComponent(selectedMode)}`;
        }

        // بستن منوی شناور هنگام کلیک در هر نقطه خارج از منو یا هنگام اسکرول صفحه
        document.addEventListener('click', function(e) {
            if (!e.target.closest('.regen-split-group')) {
                closeAllRegenMenus();
            }
        });

        // =================================================================
        // مدیریت وضعیت در حال تولید و ویرایش درون‌خطی پیام‌های کاربر (Edit & Resend)
        // =================================================================

        window.setGeneratingState = function(isGenerating) {
            const active = Boolean(isGenerating);
            document.body.classList.toggle('is-generating', active);
            if (active) {
                window.cancelActiveUserEdit();
            }
        };

        window.setUserMessagesStore = function(entries) {
            window.__ccrUserMessages = new Map();
            if (!entries) return;

            if (Array.isArray(entries)) {
                entries.forEach(item => {
                    if (!item) return;
                    const idNum = Number(item.id ?? item.message_id);
                    if (!Number.isFinite(idNum) || idNum <= 0) return;
                    window.__ccrUserMessages.set(idNum, {
                        rawText: String(item.rawText ?? item.raw_text ?? ''),
                        hasAttachment: Boolean(item.hasAttachment ?? item.has_attachment ?? false)
                    });
                });
            } else if (typeof entries === 'object') {
                Object.keys(entries).forEach(key => {
                    const idNum = Number(key);
                    const item = entries[key];
                    if (!Number.isFinite(idNum) || idNum <= 0 || !item) return;
                    window.__ccrUserMessages.set(idNum, {
                        rawText: String(item.rawText ?? item.raw_text ?? ''),
                        hasAttachment: Boolean(item.hasAttachment ?? item.has_attachment ?? false)
                    });
                });
            }
        };

        window.registerUserMessageMeta = function(msgId, rawText, hasAttachment) {
            const idNum = Number(msgId);
            if (!Number.isFinite(idNum) || idNum <= 0) return;
            window.__ccrUserMessages.set(idNum, {
                rawText: String(rawText ?? ''),
                hasAttachment: Boolean(hasAttachment)
            });
        };

        function buildUserEditButtonMarkup(msgId) {
            const idNum = Number(msgId);
            return `
                <div class="user-msg-actions">
                    <button type="button"
                            class="user-edit-btn"
                            title="ویرایش پیام"
                            aria-label="ویرایش پیام"
                            onclick="startUserMessageEdit(event, ${idNum})">
                        <svg viewBox="0 0 24 24">
                            <path d="M12 20h9"></path>
                            <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path>
                        </svg>
                    </button>
                </div>
            `;
        }

        function upgradeUserEditButtons() {
            document.querySelectorAll('.user-msg-container').forEach(container => {
                const rawId = container.getAttribute('data-msg-id');
                if (!rawId) return;
                const msgId = Number(rawId);
                if (!Number.isFinite(msgId) || msgId <= 0) return;
                if (container.querySelector('.user-edit-btn')) return;

                let row = container.querySelector('.user-msg-row');
                const bubble = container.querySelector('.user-msg-bubble');
                if (!bubble) return;

                if (!row) {
                    row = document.createElement('div');
                    row.className = 'user-msg-row';
                    bubble.parentNode.insertBefore(row, bubble);
                    row.appendChild(bubble);
                }
                row.insertAdjacentHTML('beforeend', buildUserEditButtonMarkup(msgId));
            });
        }

        function _autoResizeInlineEditTextarea(textareaEl) {
            if (!textareaEl) return;
            textareaEl.style.height = 'auto';
            const minH = 52;
            const maxH = 260;
            const scrollH = textareaEl.scrollHeight || minH;
            const targetH = Math.max(minH, Math.min(scrollH, maxH));
            textareaEl.style.height = targetH + 'px';
            textareaEl.style.overflowY = (scrollH > maxH) ? 'auto' : 'hidden';
        }

        window.cancelActiveUserEdit = function() {
            document.querySelectorAll('.user-inline-edit-card').forEach(card => card.remove());
            document.querySelectorAll('.user-msg-container.is-editing').forEach(c => c.classList.remove('is-editing'));
            activeEditMsgId = null;
        };

        window.restoreUserMessageEditState = function() {
            window.cancelActiveUserEdit();
        };

        function startUserMessageEdit(event, msgId) {
            if (event) {
                event.preventDefault();
                event.stopPropagation();
            }
            if (document.body.classList.contains('is-generating')) {
                return;
            }

            const idNum = Number(msgId);
            if (!Number.isFinite(idNum) || idNum <= 0) {
                return;
            }

            // قانون یک ویرایشگر فعال در هر لحظه
            window.cancelActiveUserEdit();

            const container = document.querySelector(`.user-msg-container[data-msg-id="${idNum}"]`);
            if (!container) return;

            const meta = window.__ccrUserMessages.get(idNum);
            if (!meta) return;

            const originalRawText = String(meta.rawText ?? '');
            const hasAttachment = Boolean(meta.hasAttachment);

            activeEditMsgId = idNum;
            container.classList.add('is-editing');

            // ساخت کارت ویرایش درون‌خطی با DOM API جهت حفظ ۱۰۰٪ کاراکترهای کد و Markdown
            const card = document.createElement('div');
            card.className = 'user-inline-edit-card';
            card.setAttribute('data-edit-msg-id', String(idNum));

            const textarea = document.createElement('textarea');
            textarea.className = 'inline-edit-textarea';
            textarea.setAttribute('dir', 'auto');
            textarea.setAttribute('rows', '2');
            textarea.setAttribute('placeholder', 'متن پیام خود را ویرایش کنید...');
            textarea.value = originalRawText;
            card.appendChild(textarea);

            if (hasAttachment) {
                const attChip = document.createElement('div');
                attChip.className = 'inline-edit-attachment-chip';
                attChip.textContent = '📎 فایل پیوست این پیام حفظ می‌شود';
                card.appendChild(attChip);
            }

            const footer = document.createElement('div');
            footer.className = 'inline-edit-footer';

            const hintEl = document.createElement('span');
            hintEl.className = 'inline-edit-hint';
            hintEl.textContent = 'Ctrl+Enter برای ارسال · Esc برای انصراف';

            const btnsWrap = document.createElement('div');
            btnsWrap.className = 'inline-edit-buttons';

            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.className = 'inline-edit-cancel-btn';
            cancelBtn.textContent = 'انصراف';

            const submitBtn = document.createElement('button');
            submitBtn.type = 'button';
            submitBtn.className = 'inline-edit-submit-btn';
            submitBtn.textContent = 'ذخیره و ارسال';

            btnsWrap.appendChild(cancelBtn);
            btnsWrap.appendChild(submitBtn);
            footer.appendChild(hintEl);
            footer.appendChild(btnsWrap);
            card.appendChild(footer);

            container.appendChild(card);

            const updateSubmitEnabled = () => {
                const trimmed = textarea.value.trim();
                submitBtn.disabled = (!trimmed && !hasAttachment);
            };

            const submitEdit = () => {
                if (card.classList.contains('is-submitting')) return;
                const newText = textarea.value.trim();
                if (!newText && !hasAttachment) {
                    return;
                }
                // خروج آرام بدون درخواست تکراری به مدل در صورت نبود هیچ تغییری در متن
                if (newText === originalRawText.trim()) {
                    window.cancelActiveUserEdit();
                    return;
                }

                card.classList.add('is-submitting');
                textarea.disabled = true;
                cancelBtn.disabled = true;
                submitBtn.disabled = true;
                submitBtn.textContent = 'در حال ارسال...';

                if (window.ccrBridge && typeof window.ccrBridge.editMessage === 'function') {
                    window.ccrBridge.editMessage(idNum, newText);
                } else {
                    triggerPythonAction('edit_message', idNum, {
                        message_id: idNum,
                        new_text: newText
                    });
                }
            };

            textarea.addEventListener('input', () => {
                _autoResizeInlineEditTextarea(textarea);
                updateSubmitEnabled();
            });

            textarea.addEventListener('keydown', (e) => {
                if (e.key === 'Escape') {
                    e.preventDefault();
                    e.stopPropagation();
                    window.cancelActiveUserEdit();
                } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                    e.preventDefault();
                    e.stopPropagation();
                    if (!submitBtn.disabled) {
                        submitEdit();
                    }
                }
            });

            cancelBtn.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                window.cancelActiveUserEdit();
            });

            submitBtn.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                submitEdit();
            });

            updateSubmitEnabled();
            _autoResizeInlineEditTextarea(textarea);

            requestAnimationFrame(() => {
                _autoResizeInlineEditTextarea(textarea);
                textarea.focus();
                const endPos = textarea.value.length;
                try {
                    textarea.setSelectionRange(endPos, endPos);
                } catch (_) {}
                card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            });
        }

        function initChat(messagesHtmlArray, userMessagesMeta) {
            window.cancelActiveUserEdit();
            if (userMessagesMeta !== undefined) {
                window.setUserMessagesStore(userMessagesMeta);
            }

            allMessages = messagesHtmlArray;
            renderIndex = Math.max(0, allMessages.length - BATCH_SIZE);
            
            chatContent.innerHTML = allMessages.slice(renderIndex).join('');
            upgradeRegenButtons();
            upgradeMarkdownExportButtons();
            upgradeUserEditButtons();
            highlightAll();
            window.enhanceCodeBlocks(chatContent);
            window.renderAllAnalyticalCharts();
            
            setTimeout(() => {
                scrollContainer.scrollTop = scrollContainer.scrollHeight;
                updateStickyCodeHeaders();
            }, 50);
        }

        function loadOlderMessages() {
            if (renderIndex <= 0 || isLoading) return; 
            
            isLoading = true;
            let indicator = document.getElementById('loading-indicator');
            indicator.style.display = 'block';
            
            setTimeout(() => {
                let oldScrollHeight = scrollContainer.scrollHeight;
                let newRenderIndex = Math.max(0, renderIndex - BATCH_SIZE);
                let htmlToPrepend = allMessages.slice(newRenderIndex, renderIndex).join('');
                renderIndex = newRenderIndex;
                
                chatContent.insertAdjacentHTML('afterbegin', htmlToPrepend);
                upgradeRegenButtons();
                upgradeMarkdownExportButtons();
                upgradeUserEditButtons();
                highlightAll();
                window.enhanceCodeBlocks(chatContent);
                window.renderAllAnalyticalCharts();
                
                let newScrollHeight = scrollContainer.scrollHeight;
                scrollContainer.scrollTop = newScrollHeight - oldScrollHeight;
                
                indicator.style.display = 'none';
                isLoading = false;
            }, 300);
        }

        function updateStickyCodeHeaders() {
            if (!scrollContainer) return;
            const containerTop = scrollContainer.getBoundingClientRect().top;
            document.querySelectorAll('.ccr-code-block').forEach((block) => {
                const header = block.querySelector('.ccr-code-header');
                if (!header) return;
                const blockRect = block.getBoundingClientRect();
                const isStuck = (
                    blockRect.top < containerTop + 1 &&
                    blockRect.bottom > containerTop + header.offsetHeight
                );
                header.classList.toggle('is-stuck', isStuck);
            });
        }

        scrollContainer.addEventListener('scroll', function() {
            closeAllRegenMenus();
            updateStickyCodeHeaders();
            if (this.scrollTop === 0) {
                loadOlderMessages();
            }
        });

        // =================================================================
        // مدیریت پنجره کوچک اطلاعاتی شناور (Tooltip) برای درخت فایل و میله‌ها
        // =================================================================
        document.addEventListener('mouseover', function(e) {
            let target = e.target.closest('[data-tooltip]');
            if (target && floatingTooltip) {
                let text = target.getAttribute('data-tooltip');
                if (text) {
                    floatingTooltip.textContent = text;
                    floatingTooltip.classList.add('visible');
                }
            }
        });
        document.addEventListener('mousemove', function(e) {
            if (floatingTooltip && floatingTooltip.classList.contains('visible')) {
                let x = Math.min(window.innerWidth - 320, Math.max(12, e.clientX + 14));
                let y = Math.min(window.innerHeight - 60, Math.max(12, e.clientY + 14));
                floatingTooltip.style.left = x + 'px';
                floatingTooltip.style.top = y + 'px';
            }
        });
        document.addEventListener('mouseout', function(e) {
            let target = e.target.closest('[data-tooltip]');
            if (target && floatingTooltip) {
                floatingTooltip.classList.remove('visible');
            }
        });

        // =================================================================
        // تابع جاوااسکریپت برای افزودن پویا و زنده کارت‌های مستندات (Sub-Agent)
        // =================================================================

        function appendDocsToMessage(idx, docs) {
            let loadingEl = document.getElementById(`subagent-loading-${idx}`);
            if (loadingEl) loadingEl.remove();

            if (!docs || docs.length === 0) return;
            let contentDiv = document.querySelector(`.ai-msg-container[data-idx="${idx}"] .ai-msg-content`);
            if (!contentDiv) return;

            if (contentDiv.querySelector('.docs-container')) return;

            let docsHtml = `<div class="docs-container" id="docs-container-${idx}">
                <div class="docs-header">📚 مستندات پیشنهادی برای مطالعه بیشتر:</div>`;
            
            docs.forEach(doc => {
                if (doc.error) return;
                docsHtml += `
                    <a href="${doc.href}" class="doc-card">
                        <div class="doc-title">${doc.title}</div>
                        <div class="doc-body">${doc.body}</div>
                        <div class="doc-link">${doc.href}</div>
                    </a>
                `;
            });
            docsHtml += `</div>`;

            contentDiv.insertAdjacentHTML('beforeend', docsHtml);
            
            setTimeout(() => {
                scrollContainer.scrollTop = scrollContainer.scrollHeight;
            }, 50);
        }

        // =================================================================
        // توابع جاوااسکریپت برای مدیریت رویدادهای Generative UI و تعامل با پایتون
        // =================================================================

        function triggerPythonAction(actionType, msgIdx, payloadObj) {
            let encodedPayload = encodeURIComponent(JSON.stringify(payloadObj));
            window.location.href = `http://app.action/${actionType}/${msgIdx}/${encodedPayload}`;
        }

        function onChecklistToggle(msgIdx, taskId, checkboxEl) {
            let itemDiv = checkboxEl.closest('.gen-task-item');
            let isChecked = checkboxEl.checked;
            
            if (itemDiv) {
                if (isChecked) {
                    itemDiv.classList.add('completed');
                } else {
                    itemDiv.classList.remove('completed');
                }
            }

            let checklistContainer = checkboxEl.closest('.gen-checklist');
            if (checklistContainer) {
                let allBoxes = checklistContainer.querySelectorAll('input[type="checkbox"]');
                let checkedBoxes = checklistContainer.querySelectorAll('input[type="checkbox"]:checked');
                let total = allBoxes.length;
                let done = checkedBoxes.length;
                let percent = total > 0 ? Math.round((done / total) * 100) : 0;

                let fillBar = checklistContainer.querySelector('.progress-bar-fill, .gen-progress-bar-fill');
                if (fillBar) {
                    requestAnimationFrame(() => {
                        fillBar.style.width = percent + '%';
                    });
                }

                let progText = checklistContainer.querySelector('.gen-progress-text');
                if (progText) {
                    progText.textContent = `${done} / ${total} (${percent}%)`;
                    progText.classList.add('pulse');
                    setTimeout(() => progText.classList.remove('pulse'), 280);
                }
            }

            triggerPythonAction('toggle_task', msgIdx, {
                task_id: taskId,
                checked: isChecked
            });
        }

        function onTechPillToggle(pillEl) {
            let formCard = pillEl.closest('.gen-form-card');
            if (formCard && formCard.getAttribute('data-submitted') === 'true') return;
            pillEl.classList.toggle('selected');
        }

        function onInteractiveFormSubmit(msgIdx, formId, btnEl) {
            let formCard = btnEl.closest('.gen-form-card');
            if (!formCard) return;

            let selections = {};

            formCard.querySelectorAll('[data-field-name]').forEach(el => {
                let fieldName = el.getAttribute('data-field-name');
                selections[fieldName] = el.value;
                el.disabled = true;
            });

            formCard.querySelectorAll('[data-pill-group]').forEach(groupEl => {
                let groupName = groupEl.getAttribute('data-pill-group');
                let selectedPills = [];
                groupEl.querySelectorAll('.gen-option-pill.selected').forEach(pill => {
                    selectedPills.push(pill.getAttribute('data-value') || pill.textContent.trim());
                });
                selections[groupName] = selectedPills;
            });

            formCard.setAttribute('data-submitted', 'true');
            btnEl.disabled = true;
            btnEl.textContent = '✅ انتخاب‌ها ثبت و ارسال شد';

            triggerPythonAction('submit_form', msgIdx, {
                form_id: formId,
                values: selections
            });
        }

        function onActionChipClick(msgIdx, chipLabel, chipPrompt) {
            triggerPythonAction('chip_click', msgIdx, {
                label: chipLabel,
                prompt: chipPrompt || chipLabel
            });
        }

        // =================================================================
        // توابع تعاملی ۵ کامپوننت تحلیلی جدید (درخت معماری، اسپویلر و Chart.js)
        // =================================================================

        function toggleTreeFolder(rowEl) {
            let folderNode = rowEl.closest('.folder-node');
            if (folderNode) {
                folderNode.classList.toggle('collapsed');
                folderNode.classList.toggle('expanded');
            }
        }

        function copyArchitectureText(msgIdx, textToCopy, btnEl) {
            if (btnEl) {
                let oldText = btnEl.textContent;
                btnEl.textContent = '✓ کپی شد';
                setTimeout(() => { btnEl.textContent = oldText; }, 1600);
            }
            triggerPythonAction('copy_text', msgIdx, { text: textToCopy });
        }

        function toggleScorecardSpoiler(spoilerEl) {
            if (spoilerEl) {
                spoilerEl.classList.toggle('open');
            }
        }

        function _getThemeTokensForChart() {
            let rootStyles = getComputedStyle(document.documentElement);
            return {
                fontFamily: (rootStyles.getPropertyValue('--chat-font') || 'Tahoma').trim().replace(/['"]/g, ''),
                textColor: (rootStyles.getPropertyValue('--text-color') || '#f1f1f1').trim(),
                mutedColor: (rootStyles.getPropertyValue('--muted-color') || '#9a9aa5').trim(),
                accentColor: (rootStyles.getPropertyValue('--accent-color') || '#e5383b').trim(),
                accentRgb: (rootStyles.getPropertyValue('--accent-rgb') || '229, 56, 59').trim(),
                mutedRgb: (rootStyles.getPropertyValue('--muted-rgb') || '154, 154, 165').trim(),
                gridColor: (rootStyles.getPropertyValue('--chart-grid') || 'rgba(255,255,255,0.08)').trim()
            };
        }

        window.renderAllAnalyticalCharts = function(forceRebuild = false) {
            if (typeof Chart === 'undefined') {
                document.querySelectorAll('.chart-canvas-wrap').forEach(w => { w.style.display = 'none'; });
                return;
            }

            let tokens = _getThemeTokensForChart();
            document.querySelectorAll('canvas.ccr-chart-canvas').forEach(canvas => {
                let chartId = canvas.id;
                if (window._ccrChartInstances[chartId]) {
                    if (!forceRebuild) return;
                    try { window._ccrChartInstances[chartId].destroy(); } catch (e) {}
                    delete window._ccrChartInstances[chartId];
                }

                let chartType = canvas.getAttribute('data-chart-type');
                let rawCfg = canvas.getAttribute('data-chart-config');
                if (!rawCfg) return;

                let cfg = {};
                try { cfg = JSON.parse(rawCfg); } catch (e) { return; }

                let ctx = canvas.getContext('2d');
                if (chartType === 'benchmark') {
                    let items = cfg.items || [];
                    let metric = cfg.metric || 'ms';
                    let labels = items.map(it => it.label);
                    let values = items.map(it => it.value);
                    let notes = items.map(it => it.note || '');

                    let grad = ctx.createLinearGradient(0, 0, 420, 0);
                    grad.addColorStop(0, `rgba(${tokens.accentRgb}, 0.45)`);
                    grad.addColorStop(1, `rgba(${tokens.accentRgb}, 0.95)`);

                    window._ccrChartInstances[chartId] = new Chart(ctx, {
                        type: 'bar',
                        data: {
                            labels: labels,
                            datasets: [{
                                label: metric,
                                data: values,
                                backgroundColor: grad,
                                borderColor: tokens.accentColor,
                                borderWidth: 1,
                                borderRadius: 6,
                                barThickness: 20
                            }]
                        },
                        options: {
                            indexAxis: 'y',
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: {
                                legend: { display: false },
                                tooltip: {
                                    backgroundColor: 'rgba(18, 18, 24, 0.95)',
                                    titleColor: '#ffffff',
                                    bodyColor: '#e2e8f0',
                                    borderColor: `rgba(${tokens.accentRgb}, 0.45)`,
                                    borderWidth: 1,
                                    padding: 10,
                                    callbacks: {
                                        label: function(context) {
                                            let idx = context.dataIndex;
                                            let base = `${context.parsed.x} ${metric}`;
                                            return notes[idx] ? `${base} — ${notes[idx]}` : base;
                                        }
                                    }
                                }
                            },
                            scales: {
                                x: {
                                    grid: { color: tokens.gridColor },
                                    ticks: { color: tokens.mutedColor, font: { family: tokens.fontFamily, size: 11 } }
                                },
                                y: {
                                    grid: { display: false },
                                    ticks: { color: tokens.textColor, font: { family: 'Consolas, ' + tokens.fontFamily, size: 12, weight: 'bold' } }
                                }
                            }
                        }
                    });

                    let parentCard = canvas.closest('.benchmark-card');
                    if (parentCard) {
                        let fallbackBars = parentCard.querySelector('.benchmark-bars-list');
                        if (fallbackBars) fallbackBars.classList.add('chart-js-active');
                    }
                } else if (chartType === 'radar') {
                    let labels = cfg.labels || [];
                    let datasets = (cfg.datasets || []).map((ds, idx) => {
                        let isRec = (idx === 0 || ds.role === 'recommended');
                        return {
                            label: ds.label,
                            data: ds.data,
                            backgroundColor: isRec ? `rgba(${tokens.accentRgb}, 0.24)` : `rgba(${tokens.mutedRgb}, 0.16)`,
                            borderColor: isRec ? tokens.accentColor : `rgba(${tokens.mutedRgb}, 0.75)`,
                            pointBackgroundColor: isRec ? tokens.accentColor : tokens.mutedColor,
                            pointBorderColor: '#ffffff',
                            pointHoverRadius: 5,
                            borderWidth: 2
                        };
                    });

                    window._ccrChartInstances[chartId] = new Chart(ctx, {
                        type: 'radar',
                        data: { labels: labels, datasets: datasets },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: {
                                legend: {
                                    position: 'top',
                                    labels: { color: tokens.textColor, font: { family: tokens.fontFamily, size: 12 } }
                                },
                                tooltip: {
                                    backgroundColor: 'rgba(18, 18, 24, 0.95)',
                                    titleColor: '#ffffff',
                                    bodyColor: '#e2e8f0',
                                    borderColor: `rgba(${tokens.accentRgb}, 0.45)`,
                                    borderWidth: 1
                                }
                            },
                            scales: {
                                r: {
                                    min: 0,
                                    max: 100,
                                    angleLines: { color: tokens.gridColor },
                                    grid: { color: tokens.gridColor },
                                    pointLabels: {
                                        color: tokens.textColor,
                                        font: { family: tokens.fontFamily, size: 12, weight: 'bold' }
                                    },
                                    ticks: { display: false, stepSize: 20 }
                                }
                            }
                        }
                    });
                }
            });
        };

        window.refreshAllChartsTheme = function() {
            window.renderAllAnalyticalCharts(true);
        };
    </script>
</body>
</html>"""

# تزریق امن رشته‌های SVG آیکون Copy.svg و آیکون تیک از طریق json.dumps جهت جلوگیری از شکستن HTML/JS
HTML_TEMPLATE = (
    HTML_TEMPLATE
    .replace("__CCR_COPY_ICON_SVG_JSON__", _serialize_svg_for_js(_CCR_COPY_ICON_SVG))
    .replace("__CCR_CHECK_ICON_SVG_JSON__", _serialize_svg_for_js(_CCR_CHECK_ICON_SVG))
)


# ===================================================================
# ۲. قالب HTML/CSS اختصاصی برای تولید فایل PDF
# ===================================================================
PDF_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <style>
        @page { 
            size: A4 portrait;
            margin: 15mm !important; 
        }
        :root {
            --pdf-font: "/*PDF_FONT*/", Tahoma, sans-serif;
            --pdf-size: /*PDF_SIZE*/px;
        }
        body {
            font-family: var(--pdf-font) !important;
            font-size: var(--pdf-size) !important;
            line-height: 1.8;
            color: #000;
            background: #fff;
            direction: rtl;
            text-align: right;
            max-width: 100%;
            overflow-x: hidden;
        }
        table, th, td, p, div, span, li, ul, ol, h1, h2, h3, h4, h5, h6 {
            font-family: var(--pdf-font);
        }
        table {
            border-collapse: collapse;
            width: 100%;
            max-width: 100%;
            margin: 20px 0;
            page-break-inside: auto;
        }
        tr {
            page-break-inside: avoid;
            page-break-after: auto;
        }
        th, td {
            border: 1px solid #ddd;
            padding: 12px;
            text-align: right;
            word-break: normal; 
            overflow-wrap: break-word; 
        }
        th {
            background-color: #f5f5f5;
            font-weight: bold;
        }
        pre, code, pre *, code * {
            font-family: Consolas, "Courier New", monospace !important;
        }
        pre {
            background-color: #f8f9fa;
            border: 1px solid #e9ecef;
            border-radius: 6px;
            padding: 15px;
            direction: ltr;
            text-align: left;
            white-space: pre-wrap;
            word-wrap: break-word;
            page-break-inside: avoid;
        }
        code {
            background-color: #f8f9fa;
            padding: 2px 4px;
            border-radius: 4px;
            direction: ltr;
        }
        pre code {
            background-color: transparent;
            padding: 0;
        }
        ul, ol {
            padding-right: 25px;
        }

        /* استایل‌های چاپ کارت‌های پیوست در بالای پیام در خروجی PDF */
        .msg-attachments-row {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 10px;
        }
        .msg-attachment-badge {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 6px 10px;
            border: 1px solid #cccccc;
            border-radius: 8px;
            background-color: #f9f9f9;
            page-break-inside: avoid;
        }
        .msg-attachment-thumb {
            width: 28px;
            height: 28px;
            border-radius: 4px;
            object-fit: cover;
        }
        .msg-attachment-name {
            font-family: Consolas, monospace;
            font-size: calc(var(--pdf-size) - 2px);
            font-weight: bold;
            direction: ltr;
        }
        .msg-attachment-meta {
            font-size: calc(var(--pdf-size) - 4px);
            color: #555555;
            direction: ltr;
        }
        
        /* استایل‌های پایه برای چاپ مستندات ساب‌ایجنت در PDF */
        .docs-container {
            margin-top: 20px;
            padding-top: 15px;
            border-top: 1px dashed #cccccc;
        }
        .docs-header {
            font-size: calc(var(--pdf-size) - 1px);
            font-weight: bold;
            margin-bottom: 10px;
        }
        .doc-card {
            background-color: #fafafa;
            border: 1px solid #e0e0e0;
            border-radius: 6px;
            padding: 10px 15px;
            margin-bottom: 10px;
            text-decoration: none;
            display: block;
            page-break-inside: avoid;
        }
        .doc-title {
            font-weight: bold;
            font-size: calc(var(--pdf-size) + 1px);
            color: #333333;
            margin-bottom: 5px;
        }
        .doc-body {
            color: #555555;
            font-size: calc(var(--pdf-size) - 2px);
            margin-bottom: 5px;
        }
        .doc-link {
            direction: ltr;
            text-align: left;
            color: #0066cc;
            font-size: calc(var(--pdf-size) - 3px);
            text-decoration: underline;
        }

        /* استایل‌های چاپ کامپوننت‌های Generative UI و ۵ کامپوننت تحلیلی در خروجی PDF */
        .gen-ui-wrapper {
            margin-top: 15px;
        }
        .copilot-card, .gen-card, .gen-checklist, .gen-form-card {
            background-color: #fcfcfc;
            border: 1px solid #dddddd;
            border-right: 4px solid #333333;
            border-radius: 8px;
            padding: 12px 15px;
            margin-bottom: 12px;
            page-break-inside: avoid;
        }
        .copilot-card-header, .gen-card-header, .gen-checklist-header, .gen-form-title {
            font-weight: bold;
            margin-bottom: 8px;
            color: #111111;
            display: flex;
            justify-content: space-between;
        }
        .copilot-badge, .gen-card-badge, .matrix-recommended-badge {
            font-size: 11px;
            border: 1px solid #cccccc;
            padding: 2px 8px;
            border-radius: 9999px;
        }
        .gen-task-item {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 4px 0;
        }
        .custom-checkbox svg {
            width: 12px;
            height: 12px;
        }
        .tree-canvas-container {
            direction: ltr;
            text-align: left;
            border: 1px solid #e0e0e0;
            border-radius: 6px;
            padding: 10px;
            font-family: Consolas, monospace;
        }
        .tree-children {
            margin-left: 16px;
            padding-left: 10px;
            border-left: 1px dashed #cccccc;
        }
        .tree-path-copy-btn, .tree-copy-all-btn, .gen-chips-container,
        .user-msg-actions, .user-edit-btn, .user-inline-edit-card {
            display: none !important;
        }
        .benchmark-track, .progress-bar {
            width: 100%;
            height: 8px;
            background: #eeeeee;
            border-radius: 4px;
            overflow: hidden;
            margin: 4px 0 8px 0;
        }
        .benchmark-fill, .progress-bar-fill {
            height: 100%;
            background: #444444;
        }
        .scorecard-main-grid {
            display: flex;
            align-items: center;
            gap: 16px;
        }
        .scorecard-circular-svg {
            width: 80px;
            height: 80px;
        }
        .scorecard-spoiler-body {
            display: block !important;
            margin-top: 6px;
        }
    </style>
</head>
<body>
    /*PARSED_HTML*/
</body>
</html>"""


# ===================================================================
# ۳. سازنده داشبورد نموداری کارنامه آزمون تعیین سطح ۵ سطحی (Assessment Dashboard HTML)
#    - پشتیبانی از رندر واکنش‌گرا برای ۱ تا ۴ دسته (۰-۱ زبان + ۰-۳ مهارت)
#    - ساخت بنر پیشنهاد تغییر سطح دقیقاً برای دسته‌های آزمون‌داده‌شده در نوبت جاری
#    - نمایش شفاف سوابق تجمیعی ادغام‌شده از نوبت‌های قبلی در SQLite
# ===================================================================

FIVE_TIER_PALETTE_META = [
    ("novice",       "تازه‌کار", "#06b6d4"),
    ("beginner",     "مبتدی",    "#3b82f6"),
    ("intermediate", "متوسط",    "#10b981"),
    ("advanced",     "پیشرفته",  "#f59e0b"),
    ("expert",       "متخصص",    "#a855f7"),
]

FIVE_TIER_LABELS_MAP = {k: lbl for k, lbl, _ in FIVE_TIER_PALETTE_META}
FIVE_TIER_COLOR_MAP = {k: col for k, _, col in FIVE_TIER_PALETTE_META}
FIVE_TIER_ORDER = [k for k, _, _ in FIVE_TIER_PALETTE_META]

_TEMPLATE_CAT_ALIASES = {
    "py": "python",
    "python": "python",
    "c": "c",
    "cpp": "cpp",
    "c++": "cpp",
    "js": "javascript",
    "javascript": "javascript",
    "java": "java",
    "html": "html_css",
    "html/css": "html_css",
    "html / css": "html_css",
    "html & css": "html_css",
    "html_css": "html_css",
    "rust": "rust",
    "git": "git",
    "github": "github",
    "docker": "docker",
}

_TEMPLATE_SKILL_KEYS = {"git", "github", "docker"}


def _canonical_template_cat(raw_name: Any, raw_category: Any = None) -> str:
    """تبدیل نام دسته به کلید یکتا جهت تفکیک دقیق دسته‌های نوبت جاری از سوابق قبلی."""
    for candidate in (raw_category, raw_name):
        if candidate is None:
            continue
        cleaned = str(candidate).strip().lower()
        if cleaned:
            return _TEMPLATE_CAT_ALIASES.get(cleaned, cleaned)
    return ""


def _resolve_template_tier_key(raw_val: Any, fallback: str = "intermediate") -> str:
    """تشخیص کلید استاندارد ۵ سطحی (novice تا expert) از روی مقدار انگلیسی یا فارسی."""
    if not raw_val:
        return fallback
    val = str(raw_val).strip().lower()
    if val in FIVE_TIER_LABELS_MAP:
        return val
    fa_map = {
        "تازه کار": "novice",
        "تازه‌کار": "novice",
        "مقدماتی": "novice",
        "مبتدی": "beginner",
        "متوسط": "intermediate",
        "پیشرفته": "advanced",
        "متخصص": "expert",
        "ارشد": "expert",
    }
    for fa_k, en_v in fa_map.items():
        if fa_k in val:
            return en_v
    return fallback


def _get_template_adjacent_tier(curr_tier: str, rec: str) -> str:
    norm = _resolve_template_tier_key(curr_tier)
    idx = FIVE_TIER_ORDER.index(norm) if norm in FIVE_TIER_ORDER else 2
    rec_clean = str(rec or "stay").strip().lower()
    if rec_clean == "promote" and idx < len(FIVE_TIER_ORDER) - 1:
        return FIVE_TIER_ORDER[idx + 1]
    if rec_clean == "demote" and idx > 0:
        return FIVE_TIER_ORDER[idx - 1]
    return ""


def _normalize_dashboard_score_entry(
    item: Dict[str, Any],
    fallback_score: int,
    fallback_tier: str,
    accent_color: str,
    is_current_turn: bool,
    is_skill_hint: bool = False
) -> Dict[str, Any]:
    """نرمال‌سازی یک ردیف امتیاز زبان یا مهارت برای رندر یکپارچه در کارت‌های واکنش‌گرا و نمودار میله‌ای."""
    try:
        sc = max(0, min(100, int(round(float(item.get("score", fallback_score))))))
    except (ValueError, TypeError):
        sc = fallback_score

    canon_key = _canonical_template_cat(item.get("name"), item.get("category"))
    is_skill = is_skill_hint or (canon_key in _TEMPLATE_SKILL_KEYS)

    it_tier = _resolve_template_tier_key(item.get("target_level") or item.get("claimed"), fallback_tier)
    it_tier_fa = FIVE_TIER_LABELS_MAP.get(it_tier, str(item.get("claimed", "متوسط")))
    it_col = FIVE_TIER_COLOR_MAP.get(it_tier, accent_color)
    it_rec = str(item.get("tier_recommendation", "")).strip().lower()
    if it_rec not in ("promote", "stay", "demote"):
        it_rec = (
            "promote" if (sc > 85 and it_tier != "expert")
            else ("demote" if (sc < 30 and it_tier != "novice") else "stay")
        )

    adj_lvl = str(item.get("recommended_level") or "").strip().lower()
    if adj_lvl not in FIVE_TIER_LABELS_MAP or adj_lvl == it_tier:
        adj_lvl = _get_template_adjacent_tier(it_tier, it_rec)

    raw_earned = item.get("raw_earned")
    raw_max = item.get("raw_max")
    raw_label = ""
    if raw_earned is not None and raw_max is not None:
        try:
            raw_label = f"{float(raw_earned):g} از {float(raw_max):g}"
        except (ValueError, TypeError):
            raw_label = ""

    return {
        "name": str(item.get("name", "")),
        "category": canon_key,
        "is_skill": is_skill,
        "kind_label": "مهارت (۵ سوال)" if is_skill else "زبان برنامه‌نویسی (۱۰ سوال)",
        "score": sc,
        "target_level": it_tier,
        "claimed": it_tier_fa,
        "verified": str(item.get("verified_level") or it_tier_fa),
        "tier_color": it_col,
        "tier_recommendation": it_rec,
        "recommended_level": adj_lvl,
        "raw_label": raw_label,
        "is_current_turn": is_current_turn,
    }


def build_assessment_results_html(profile_data: Dict[str, Any], theme_tokens: Dict[str, Any]) -> str:
    """
    تولید کامل HTML/CSS/JS برای صفحه کارنامه تحلیلی آزمون تعیین سطح ۵ سطحی ایزوله با استفاده از
    کتابخانه محلی `assets/chart.umd.min.js` و کدهای رنگی RGB تم فعال برنامه.
    ویژگی‌های معماری ظرفیت جدید (۱ زبان + تا ۳ مهارت = ۵ تا ۲۵ سوال):
    ۱. رندر واکنش‌گرا (Responsive 1-to-4 Category Grid) دقیقاً متناسب با تعداد دسته‌های نوبت جاری (۱، ۲، ۳ یا ۴ دسته).
    ۲. ساخت بنر هوشمند پیشنهاد صعود/نزول سطح (`tier_recommendation`) منحصراً برای دسته‌های آزمون‌داده‌شده در نوبت جاری.
    ۳. نمایش تفکیکی نتایج نوبت جاری و سوابق ادغام‌شده از نوبت‌های قبلی در SQLite (حفظ تاریخچه زبان‌های پیشین).
    ۴. تنظیم پویای ارتفاع نمودار میله‌ای و نمایش گیج دایره‌ای، نوار پلکانی ۵ مرحله‌ای، نمودار رادار ۵ بعدی و کارت‌های بازخورد.
    """
    profile = profile_data if isinstance(profile_data, dict) else {}
    tokens = theme_tokens if isinstance(theme_tokens, dict) else {}

    font_family = str(tokens.get("font_family", "Tahoma"))
    font_size = int(tokens.get("font_size", 15) or 15)
    text_color = str(tokens.get("text", "#f1f1f1"))
    muted_color = str(tokens.get("muted", "#9a9aa5"))
    panel_rgb = str(tokens.get("panel_rgb", "33, 33, 40"))
    text_rgb = str(tokens.get("text_rgb", "241, 241, 241"))
    muted_rgb = str(tokens.get("muted_rgb", "154, 154, 165"))
    accent_color = str(tokens.get("accent", "#e5383b"))
    accent_rgb = str(tokens.get("accent_rgb", "229, 56, 59"))
    chart_grid = str(tokens.get("chart_grid", f"rgba({text_rgb}, 0.08)"))

    try:
        overall_score = int(round(float(profile.get("overall_score", 75))))
    except (ValueError, TypeError):
        overall_score = 75
    overall_score = max(0, min(100, overall_score))

    target_tier_key = _resolve_template_tier_key(
        profile.get("target_level") or profile.get("overall_level"),
        fallback="intermediate"
    )
    target_tier_fa = FIVE_TIER_LABELS_MAP.get(target_tier_key, "متوسط")
    target_tier_color = FIVE_TIER_COLOR_MAP.get(target_tier_key, accent_color)

    overall_level = html.escape(str(profile.get("overall_level") or target_tier_fa))
    evaluated_at = html.escape(str(profile.get("evaluated_at", "")))
    mentor_summary = html.escape(str(profile.get("mentor_summary") or profile.get("summary") or ""))

    # =========================================================================
    # ۱. تفکیک دقیق دسته‌های نوبت جاری (۱ تا ۴ دسته) از سوابق ادغام‌شده قبلی
    # =========================================================================
    has_tested_keys = ("tested_languages" in profile) or ("tested_skills" in profile)
    tested_lang_keys = {
        _canonical_template_cat(x)
        for x in (profile.get("tested_languages") or [])
        if str(x).strip()
    }
    tested_skill_keys = {
        _canonical_template_cat(x)
        for x in (profile.get("tested_skills") or [])
        if str(x).strip()
    }
    tested_all_keys = tested_lang_keys | tested_skill_keys

    latest_langs_raw = profile.get("latest_language_scores")
    latest_skills_raw = profile.get("latest_skill_scores")
    has_latest_split = isinstance(latest_langs_raw, list) or isinstance(latest_skills_raw, list)

    current_turn_items: List[Dict[str, Any]] = []
    current_turn_cat_set = set()

    if has_latest_split:
        for item in (latest_langs_raw or []):
            if isinstance(item, dict) and item.get("name"):
                entry = _normalize_dashboard_score_entry(
                    item, overall_score, target_tier_key, accent_color, is_current_turn=True, is_skill_hint=False
                )
                if entry["category"] not in current_turn_cat_set:
                    current_turn_items.append(entry)
                    current_turn_cat_set.add(entry["category"])
        for item in (latest_skills_raw or []):
            if isinstance(item, dict) and item.get("name"):
                entry = _normalize_dashboard_score_entry(
                    item, overall_score, target_tier_key, accent_color, is_current_turn=True, is_skill_hint=True
                )
                if entry["category"] not in current_turn_cat_set:
                    current_turn_items.append(entry)
                    current_turn_cat_set.add(entry["category"])

    all_merged_items: List[Dict[str, Any]] = []
    seen_all_cats = set()

    for list_key, is_sk in (("language_scores", False), ("skill_scores", True)):
        for item in (profile.get(list_key) or []):
            if not isinstance(item, dict) or not item.get("name"):
                continue
            c_key = _canonical_template_cat(item.get("name"), item.get("category"))
            if c_key in seen_all_cats:
                continue
            seen_all_cats.add(c_key)

            if has_latest_split:
                is_curr = c_key in current_turn_cat_set
            elif has_tested_keys:
                is_curr = c_key in tested_all_keys
            else:
                is_curr = True

            entry = _normalize_dashboard_score_entry(
                item, overall_score, target_tier_key, accent_color, is_current_turn=is_curr, is_skill_hint=is_sk
            )
            all_merged_items.append(entry)
            if not has_latest_split and is_curr and c_key not in current_turn_cat_set:
                current_turn_items.append(entry)
                current_turn_cat_set.add(c_key)

    # در صورت خالی ماندن غیرمنتظره دسته‌های جاری (مثلاً پروفایل‌های قدیمی)، همه موارد را جاری در نظر می‌گیریم
    if not current_turn_items and all_merged_items:
        current_turn_items = all_merged_items[:4]
        for it in current_turn_items:
            it["is_current_turn"] = True
            current_turn_cat_set.add(it["category"])

    # محدودسازی رندر کارت‌های ویژه نوبت جاری به سقف ۴ دسته (۱ زبان + ۳ مهارت)
    current_turn_items = current_turn_items[:4]
    previous_history_items = [it for it in all_merged_items if it["category"] not in current_turn_cat_set]

    # چینش لیست نمودار میله‌ای: ابتدا دسته‌های نوبت جاری، سپس سوابق قبلی ادغام‌شده
    ordered_bars = current_turn_items + previous_history_items

    current_lang_count = sum(1 for it in current_turn_items if not it["is_skill"])
    current_skill_count = sum(1 for it in current_turn_items if it["is_skill"])
    if current_lang_count and current_skill_count:
        exam_mode_badge = f"🧩 آزمون ترکیبی ({current_lang_count} زبان + {current_skill_count} مهارت)"
    elif current_lang_count:
        exam_mode_badge = f"💻 آزمون تخصصی زبان ({current_lang_count * 10} سوال)"
    elif current_skill_count:
        exam_mode_badge = f"🛠️ آزمون صرفاً مهارتی ({current_skill_count * 5} سوال)"
    else:
        exam_mode_badge = "⚖️ آزمون ۵ سطحی ایزوله"

    raw_score_pill = ""
    if profile.get("raw_earned") is not None and profile.get("raw_max") is not None:
        try:
            r_e = float(profile["raw_earned"])
            r_m = float(profile["raw_max"])
            if r_m > 0:
                raw_score_pill = f'<span class="weighted-tag">⚖️ امتیاز خام وزنی: {r_e:g} از {r_m:g}</span>'
        except (ValueError, TypeError):
            pass

    # =========================================================================
    # ۲. تعیین وضعیت آستانه صعود و نزول و ساخت بنر دقیقاً برای دسته‌های نوبت جاری
    # =========================================================================
    raw_rec = str(profile.get("tier_recommendation", "")).strip().lower()
    if raw_rec not in ("promote", "stay", "demote"):
        if overall_score > 85 and target_tier_key != "expert":
            raw_rec = "promote"
        elif overall_score < 30 and target_tier_key != "novice":
            raw_rec = "demote"
        else:
            raw_rec = "stay"

    adjacent_tier_key = str(profile.get("recommended_next_level") or "").strip().lower()
    if adjacent_tier_key not in FIVE_TIER_LABELS_MAP or adjacent_tier_key == target_tier_key:
        adjacent_tier_key = _get_template_adjacent_tier(target_tier_key, raw_rec)

    # اگر وضعیت کلی stay است اما یکی از دسته‌های نوبت جاری promote یا demote گرفته باشد،
    # جزئیات تفکیکی همان دسته‌های نوبت جاری را در بنر نمایش می‌دهیم.
    current_names_str = "، ".join(it["name"] for it in current_turn_items) or "آزمون جاری"
    per_cat_rec_chips = []
    rec_status_tags = {
        "promote": ("⬆️ صعود به سطح بالاتر", "#10b981"),
        "stay":    ("✓ تثبیت در این سطح",   "#3b82f6"),
        "demote":  ("⬇️ نیازمند تقویت پایه", "#f59e0b"),
    }

    actionable_item = None
    for it in current_turn_items:
        it_rec = it["tier_recommendation"]
        it_adj = it["recommended_level"]
        if it_rec in ("promote", "demote") and it_adj and actionable_item is None:
            actionable_item = it
        if len(current_turn_items) > 1:
            lbl_short, col_hex = rec_status_tags.get(it_rec, ("✓ تثبیت", "#3b82f6"))
            adj_hint = ""
            if it_rec in ("promote", "demote") and it_adj:
                adj_hint = f" ← {FIVE_TIER_LABELS_MAP.get(it_adj, it_adj)}"
            per_cat_rec_chips.append(
                f'<span class="banner-cat-chip" style="border-color:{col_hex}55; background:{col_hex}18; color:{col_hex};">'
                f'{html.escape(it["name"])}: {it["score"]}% ({lbl_short}{html.escape(adj_hint)})'
                f'</span>'
            )

    per_cat_chips_html = (
        f'<div class="banner-cat-chips">{"".join(per_cat_rec_chips)}</div>'
        if per_cat_rec_chips else ""
    )

    banner_rec = raw_rec
    banner_adj_tier = adjacent_tier_key
    if banner_rec == "stay" and actionable_item is not None:
        banner_rec = actionable_item["tier_recommendation"]
        banner_adj_tier = actionable_item["recommended_level"]

    # ساخت نوار جایگاه پلکانی ۵ مرحله‌ای (5-Tier Stepper Bar)
    curr_tier_idx = FIVE_TIER_ORDER.index(target_tier_key) if target_tier_key in FIVE_TIER_ORDER else 2
    stepper_nodes_html = []
    for idx_t, (t_key, t_label, t_col) in enumerate(FIVE_TIER_PALETTE_META):
        if idx_t < curr_tier_idx:
            step_cls = "tier-step passed"
            step_icon = "✓ "
        elif idx_t == curr_tier_idx:
            step_cls = "tier-step current"
            step_icon = "🎯 "
        else:
            step_cls = "tier-step upcoming"
            step_icon = f"{idx_t + 1}. "

        is_recommended_next = (banner_adj_tier == t_key and banner_rec in ("promote", "demote"))
        if is_recommended_next:
            step_cls += " recommended-next"

        stepper_nodes_html.append(
            f'<div class="{step_cls}" style="--tier-col: {t_col};">'
            f'<span class="tier-step-label">{step_icon}{html.escape(t_label)}</span>'
            f'</div>'
        )

    # ساخت بنر هوشمند تغییر سطح دقیقاً برای دسته‌های نوبت جاری
    if banner_rec == "promote" and banner_adj_tier:
        next_fa = html.escape(FIVE_TIER_LABELS_MAP.get(banner_adj_tier, banner_adj_tier))
        rec_banner_html = (
            f'<div class="tier-rec-banner promote-banner">'
            f'<div class="tier-rec-content">'
            f'<div class="tier-rec-text">'
            f'<span class="tier-rec-icon">🚀</span>'
            f'<div>'
            f'<b>پیشنهاد صعود برای دسته‌های نوبت جاری ({html.escape(current_names_str)}):</b> '
            f'عملکرد شما در سطح «{html.escape(target_tier_fa)}» فراتر از آستانه ۸۵ درصد است و آمادگی کامل برای سنجش در سطح <b>«{next_fa}»</b> را دارید.'
            f'</div>'
            f'</div>'
            f'{per_cat_chips_html}'
            f'</div>'
            f'<a href="http://app.action/start_tier?level={banner_adj_tier}" class="tier-rec-cta promote-cta">'
            f'شروع آزمون سطح «{next_fa}» ⬅'
            f'</a>'
            f'</div>'
        )
    elif banner_rec == "demote" and banner_adj_tier:
        prev_fa = html.escape(FIVE_TIER_LABELS_MAP.get(banner_adj_tier, banner_adj_tier))
        rec_banner_html = (
            f'<div class="tier-rec-banner demote-banner">'
            f'<div class="tier-rec-content">'
            f'<div class="tier-rec-text">'
            f'<span class="tier-rec-icon">🧭</span>'
            f'<div>'
            f'<b>پیشنهاد تثبیت پایه برای دسته‌های نوبت جاری ({html.escape(current_names_str)}):</b> '
            f'برای شناسایی دقیق‌تر نقاط قوت و کالیبراسیون قانون +۱۰٪، پیشنهاد می‌شود ابتدا در آزمون سطح <b>«{prev_fa}»</b> شرکت کنید.'
            f'</div>'
            f'</div>'
            f'{per_cat_chips_html}'
            f'</div>'
            f'<a href="http://app.action/start_tier?level={banner_adj_tier}" class="tier-rec-cta demote-cta">'
            f'ارزیابی در سطح «{prev_fa}» ⬅'
            f'</a>'
            f'</div>'
        )
    else:
        rec_banner_html = (
            f'<div class="tier-rec-banner stay-banner">'
            f'<div class="tier-rec-content">'
            f'<div class="tier-rec-text">'
            f'<span class="tier-rec-icon">✅</span>'
            f'<div>'
            f'<b>تثبیت جایگاه در سطح «{html.escape(target_tier_fa)}» برای ({html.escape(current_names_str)}):</b> '
            f'امتیاز وزنی ({overall_score}/100) نشان‌دهنده انطباق دقیق این سطح با دانش فعلی شماست و مربی هوش مصنوعی پروژه‌های بعدی را +۱۰٪ بالاتر از همین سطح طراحی می‌کند.'
            f'</div>'
            f'</div>'
            f'{per_cat_chips_html}'
            f'</div>'
            f'</div>'
        )

    # =========================================================================
    # ۳. ساخت کارت‌های واکنش‌گرا برای ۱ تا ۴ دسته نوبت جاری (Responsive Category Cards)
    # =========================================================================
    curr_count = max(1, min(4, len(current_turn_items)))
    spotlight_cards_html = []
    for it in current_turn_items:
        safe_name = html.escape(it["name"])
        safe_kind = html.escape(it["kind_label"])
        safe_tier_fa = html.escape(it["claimed"])
        t_col = it["tier_color"]
        sc = it["score"]
        rec_lbl, rec_col = rec_status_tags.get(it["tier_recommendation"], ("✓ تثبیت", "#3b82f6"))
        raw_sub = f'<span class="cat-raw-score">امتیاز خام: {html.escape(it["raw_label"])}</span>' if it["raw_label"] else ""

        spotlight_cards_html.append(
            f'<div class="cat-spotlight-card" style="border-top: 3px solid {t_col};">'
            f'<div class="cat-spotlight-head">'
            f'<div>'
            f'<div class="cat-spotlight-name">{safe_name}</div>'
            f'<div class="cat-spotlight-kind">{safe_kind}</div>'
            f'</div>'
            f'<div class="cat-spotlight-score" style="color:{t_col};">{sc}<span class="cat-score-unit">%</span></div>'
            f'</div>'
            f'<div class="bar-track" style="margin: 10px 0 8px 0;">'
            f'<div class="bar-fill" style="width: {sc}%; background: linear-gradient(90deg, {t_col} 0%, var(--accent-color) 100%);"></div>'
            f'</div>'
            f'<div class="cat-spotlight-footer">'
            f'<span class="badge-tier" style="color:{t_col}; border-color:{t_col}55; background:{t_col}18;">سطح: {safe_tier_fa}</span>'
            f'<span class="badge-rec" style="color:{rec_col}; border-color:{rec_col}44; background:{rec_col}15;">{rec_lbl}</span>'
            f'{raw_sub}'
            f'</div>'
            f'</div>'
        )

    current_turn_section_html = ""
    if spotlight_cards_html:
        current_turn_section_html = (
            f'<div class="glass-card full-span">'
            f'<div class="card-title">'
            f'<span>🎯 تفکیک نتایج دسته‌های نوبت جاری</span>'
            f'<span class="card-badge-sub">{len(current_turn_items)} دسته ارزیابی‌شده</span>'
            f'</div>'
            f'<div class="current-session-grid count-{curr_count}">'
            f'{"".join(spotlight_cards_html)}'
            f'</div>'
            f'</div>'
        )

    # محاسبه پارامترهای گیج دایره‌ای SVG (شعاع 44 -> محیط ~ 276.46)
    circumference = 276.46
    dash_offset = round(circumference * (1.0 - (overall_score / 100.0)), 2)
    if overall_score > 85:
        gauge_color = "#10b981"
    elif overall_score >= 30:
        gauge_color = target_tier_color
    else:
        gauge_color = "#ef4444"

    # ۴. داده‌های نمودار رادار ۵ بعدی
    raw_radar = profile.get("radar_metrics")
    if isinstance(raw_radar, dict) and len(raw_radar) >= 3:
        radar_labels = [str(k) for k in raw_radar.keys()]
        radar_values = []
        for k in raw_radar.keys():
            try:
                radar_values.append(max(0, min(100, int(round(float(raw_radar[k]))))))
            except (ValueError, TypeError):
                radar_values.append(overall_score)
    else:
        radar_labels = [
            "تسلط سینتکس و مفاهیم",
            "حل مسئله و الگوریتم",
            "دیباگ و شکار باگ",
            "معماری و استاندارد کد",
            "ابزارها و عملیات (DevOps/Git)",
        ]
        radar_values = [
            overall_score,
            max(15, overall_score - 3),
            max(15, overall_score - 4),
            max(15, overall_score - 2),
            overall_score,
        ]

    # ۵. ردیف‌های تفکیکی نمودار میله‌ای (دسته‌های نوبت جاری + سوابق ادغام‌شده نوبت‌های قبلی)
    comparison_rows_html = []
    for b in ordered_bars:
        safe_name = html.escape(b["name"])
        safe_claimed = html.escape(b["claimed"])
        sc = b["score"]
        t_col = b["tier_color"]
        rec_lbl, rec_col = rec_status_tags.get(b["tier_recommendation"], ("✓ تثبیت", "#3b82f6"))
        turn_tag = (
            '<span class="badge-turn-current">نوبت جاری</span>'
            if b["is_current_turn"]
            else '<span class="badge-turn-history">سابقه ذخیره‌شده</span>'
        )
        row_cls = "bar-row" if b["is_current_turn"] else "bar-row history-row"

        comparison_rows_html.append(
            f'<div class="{row_cls}">'
            f'<div class="bar-meta">'
            f'<span class="bar-name">{safe_name} {turn_tag}</span>'
            f'<span class="bar-badges">'
            f'<span class="badge-tier" style="color:{t_col}; border-color:{t_col}55; background:{t_col}18;">سطح: {safe_claimed}</span> '
            f'<span class="badge-verified">{sc}%</span> '
            f'<span class="badge-rec" style="color:{rec_col}; border-color:{rec_col}44; background:{rec_col}15;">{rec_lbl}</span>'
            f'</span>'
            f'</div>'
            f'<div class="bar-track"><div class="bar-fill" style="width: {sc}%; background: linear-gradient(90deg, {t_col} 0%, var(--accent-color) 100%);"></div></div>'
            f'</div>'
        )

    bar_chart_height = max(115, min(300, len(ordered_bars) * 42 + 38))
    bar_card_sub = (
        f"تجمیعی ({len(current_turn_items)} جاری + {len(previous_history_items)} سابقه)"
        if previous_history_items
        else f"نوبت جاری ({len(current_turn_items)} دسته)"
    )

    # ۶. لیست نقاط قوت، نقاط ضعف و موضوعات پیشنهادی
    strengths_list = profile.get("strengths") if isinstance(profile.get("strengths"), list) else []
    strengths_html = "".join(
        f"<li>{html.escape(str(s))}</li>" for s in strengths_list if str(s).strip()
    ) or "<li>درک ساختارمند از مفاهیم سطح هدف و تشخیص صحیح منطق کد</li>"

    weaknesses_list = profile.get("weaknesses") if isinstance(profile.get("weaknesses"), list) else []
    weaknesses_html = "".join(
        f"<li>{html.escape(str(w))}</li>" for w in weaknesses_list if str(w).strip()
    ) or "<li>نیاز به تمرین بیشتر در سوالات سخت (ضریب ۲.۰) و مدیریت حالت‌های لبه (Edge Cases)</li>"

    topics_list = profile.get("recommended_topics") if isinstance(profile.get("recommended_topics"), list) else []
    topics_html = "".join(
        f'<span class="topic-pill">✨ {html.escape(str(t))}</span>'
        for t in topics_list if str(t).strip()
    )

    radar_json = json.dumps({"labels": radar_labels, "values": radar_values}, ensure_ascii=False)
    bars_json = json.dumps(ordered_bars, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
    <meta charset="UTF-8">
    <script src="assets/chart.umd.min.js"></script>
    <style>
        :root {{
            --font-family: "{font_family}", Tahoma, sans-serif;
            --font-size: {font_size}px;
            --text-color: {text_color};
            --muted-color: {muted_color};
            --panel-rgb: {panel_rgb};
            --text-rgb: {text_rgb};
            --muted-rgb: {muted_rgb};
            --accent-color: {accent_color};
            --accent-rgb: {accent_rgb};
            --chart-grid: {chart_grid};
            --glass-border: rgba(var(--text-rgb), 0.10);
            --glass-highlight: rgba(255, 255, 255, 0.05);
        }}

        * {{
            box-sizing: border-box;
            font-family: var(--font-family);
        }}

        body {{
            margin: 0;
            padding: 16px 22px 24px 22px;
            background: transparent;
            color: var(--text-color);
            font-size: var(--font-size);
            direction: rtl;
            overflow-x: hidden;
        }}

        ::-webkit-scrollbar {{
            width: 6px;
            background-color: transparent;
        }}
        ::-webkit-scrollbar-thumb {{
            background-color: var(--accent-color);
            border-radius: 3px;
        }}

        .dashboard-grid {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 18px;
        }}

        @media (max-width: 760px) {{
            .dashboard-grid {{
                grid-template-columns: 1fr;
            }}
        }}

        .glass-card {{
            position: relative;
            background: linear-gradient(
                145deg,
                rgba(var(--panel-rgb), 0.88) 0%,
                rgba(var(--panel-rgb), 0.62) 100%
            );
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border: 1px solid var(--glass-border);
            border-radius: 16px;
            padding: 18px 22px;
            box-shadow: 0 10px 28px -10px rgba(0, 0, 0, 0.35), inset 0 1px 0 var(--glass-highlight);
            overflow: hidden;
        }}

        .full-span {{
            grid-column: 1 / -1;
        }}

        /* شبکه واکنش‌گرا برای ۱ تا ۴ دسته ارزیابی‌شده در نوبت جاری */
        .current-session-grid {{
            display: grid;
            gap: 14px;
        }}
        .current-session-grid.count-1 {{
            grid-template-columns: 1fr;
        }}
        .current-session-grid.count-2 {{
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }}
        .current-session-grid.count-3 {{
            grid-template-columns: repeat(3, minmax(0, 1fr));
        }}
        .current-session-grid.count-4 {{
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }}
        @media (min-width: 1180px) {{
            .current-session-grid.count-4 {{
                grid-template-columns: repeat(4, minmax(0, 1fr));
            }}
        }}
        @media (max-width: 820px) {{
            .current-session-grid.count-3 {{
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }}
        }}
        @media (max-width: 600px) {{
            .current-session-grid.count-2,
            .current-session-grid.count-3,
            .current-session-grid.count-4 {{
                grid-template-columns: 1fr;
            }}
        }}

        .cat-spotlight-card {{
            background: rgba(var(--text-rgb), 0.035);
            border: 1px solid rgba(var(--text-rgb), 0.10);
            border-radius: 13px;
            padding: 14px 16px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            transition: transform 0.2s ease, border-color 0.2s ease;
        }}
        .cat-spotlight-card:hover {{
            transform: translateY(-2px);
            border-color: rgba(var(--accent-rgb), 0.45);
        }}
        .cat-spotlight-head {{
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 10px;
        }}
        .cat-spotlight-name {{
            font-size: 16px;
            font-weight: 800;
            font-family: Consolas, "Courier New", var(--font-family), monospace !important;
            color: var(--text-color);
        }}
        .cat-spotlight-kind {{
            font-size: 11px;
            color: var(--muted-color);
            margin-top: 2px;
        }}
        .cat-spotlight-score {{
            font-size: 24px;
            font-weight: 800;
            direction: ltr;
            line-height: 1;
        }}
        .cat-score-unit {{
            font-size: 12px;
            opacity: 0.75;
            margin-left: 1px;
        }}
        .cat-spotlight-footer {{
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 6px;
            font-size: 11px;
        }}
        .cat-raw-score {{
            color: var(--muted-color);
            font-size: 10.5px;
            margin-right: auto;
        }}

        .hero-card {{
            display: flex;
            flex-direction: column;
            gap: 14px;
            border-right: 4px solid {target_tier_color};
        }}

        .hero-top-flex {{
            display: flex;
            align-items: center;
            gap: 24px;
            flex-wrap: wrap;
        }}

        .gauge-wrap {{
            position: relative;
            width: 118px;
            height: 118px;
            flex-shrink: 0;
        }}

        .gauge-svg {{
            width: 118px;
            height: 118px;
            transform: rotate(-90deg);
        }}

        .gauge-bg {{
            fill: none;
            stroke: rgba(var(--text-rgb), 0.10);
            stroke-width: 9;
        }}

        .gauge-fg {{
            fill: none;
            stroke: {gauge_color};
            stroke-width: 9;
            stroke-linecap: round;
            stroke-dasharray: {circumference};
            stroke-dashoffset: {dash_offset};
            filter: drop-shadow(0 0 6px {gauge_color}55);
            transition: stroke-dashoffset 0.8s cubic-bezier(0.16, 1, 0.3, 1);
        }}

        .gauge-center {{
            position: absolute;
            inset: 0;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            direction: ltr;
        }}

        .gauge-num {{
            font-size: 27px;
            font-weight: 800;
            color: var(--text-color);
            line-height: 1;
        }}

        .gauge-sub {{
            font-size: 10.5px;
            color: var(--muted-color);
            margin-top: 4px;
        }}

        .hero-info {{
            flex: 1;
            min-width: 240px;
        }}

        .hero-header-row {{
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
            margin-bottom: 10px;
        }}

        .level-badge {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 4px 14px;
            border-radius: 9999px;
            background: {target_tier_color}22;
            color: {target_tier_color};
            border: 1px solid {target_tier_color}66;
            font-size: 13px;
            font-weight: 700;
        }}

        .weighted-tag {{
            font-size: 11.5px;
            padding: 3px 10px;
            border-radius: 9999px;
            background: rgba(var(--text-rgb), 0.06);
            color: var(--muted-color);
            border: 1px solid rgba(var(--text-rgb), 0.10);
        }}

        .eval-date {{
            font-size: 11.5px;
            color: var(--muted-color);
            direction: ltr;
            margin-right: auto;
        }}

        /* نوار جایگاه پلکانی ۵ مرحله‌ای (5-Tier Stepper Bar) */
        .five-tier-stepper {{
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 8px;
            margin: 10px 0 12px 0;
            padding: 8px;
            background: rgba(0, 0, 0, 0.14);
            border: 1px solid rgba(var(--text-rgb), 0.08);
            border-radius: 12px;
        }}

        .tier-step {{
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 7px 6px;
            border-radius: 9px;
            font-size: 12px;
            font-weight: 600;
            text-align: center;
            transition: all 0.25s ease;
            border: 1px solid transparent;
        }}

        .tier-step.passed {{
            background: rgba(16, 185, 129, 0.12);
            color: #34d399;
            border-color: rgba(16, 185, 129, 0.28);
        }}

        .tier-step.current {{
            background: var(--tier-col, var(--accent-color));
            color: #ffffff;
            font-weight: 800;
            box-shadow: 0 4px 14px rgba(0, 0, 0, 0.28);
            transform: scale(1.03);
        }}

        .tier-step.upcoming {{
            background: rgba(var(--text-rgb), 0.04);
            color: var(--muted-color);
            opacity: 0.72;
        }}

        .tier-step.recommended-next {{
            border: 1.5px dashed var(--tier-col, var(--accent-color));
            opacity: 1;
            color: var(--text-color);
        }}

        /* بنر هوشمند پیشنهاد صعود یا نزول سطح (دقیقاً برای دسته‌های نوبت جاری) */
        .tier-rec-banner {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 14px;
            flex-wrap: wrap;
            padding: 12px 16px;
            border-radius: 12px;
            font-size: 13px;
            line-height: 1.65;
        }}

        .tier-rec-content {{
            display: flex;
            flex-direction: column;
            gap: 8px;
            flex: 1;
            min-width: 240px;
        }}

        .tier-rec-text {{
            display: flex;
            align-items: center;
            gap: 10px;
        }}

        .banner-cat-chips {{
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            padding-right: 30px;
        }}

        .banner-cat-chip {{
            font-size: 11px;
            font-weight: 700;
            padding: 2px 9px;
            border-radius: 8px;
            border: 1px solid;
        }}

        .tier-rec-icon {{
            font-size: 20px;
            flex-shrink: 0;
        }}

        .promote-banner {{
            background: linear-gradient(90deg, rgba(16, 185, 129, 0.16) 0%, rgba(16, 185, 129, 0.06) 100%);
            border: 1px solid rgba(16, 185, 129, 0.40);
        }}

        .demote-banner {{
            background: linear-gradient(90deg, rgba(245, 158, 11, 0.16) 0%, rgba(245, 158, 11, 0.06) 100%);
            border: 1px solid rgba(245, 158, 11, 0.40);
        }}

        .stay-banner {{
            background: linear-gradient(90deg, rgba(59, 130, 246, 0.14) 0%, rgba(59, 130, 246, 0.05) 100%);
            border: 1px solid rgba(59, 130, 246, 0.34);
        }}

        .tier-rec-cta {{
            display: inline-flex;
            align-items: center;
            padding: 7px 16px;
            border-radius: 9px;
            font-size: 12.5px;
            font-weight: 700;
            text-decoration: none !important;
            color: #ffffff;
            white-space: nowrap;
            transition: transform 0.2s ease, opacity 0.2s ease;
        }}
        .tier-rec-cta:hover {{
            transform: translateY(-2px);
            opacity: 0.94;
        }}
        .promote-cta {{
            background: #10b981;
            box-shadow: 0 4px 12px rgba(16, 185, 129, 0.35);
        }}
        .demote-cta {{
            background: #f59e0b;
            box-shadow: 0 4px 12px rgba(245, 158, 11, 0.35);
        }}

        .mentor-summary {{
            line-height: 1.8;
            font-size: 14px;
            color: var(--text-color);
            opacity: 0.94;
            margin: 4px 0 8px 0;
        }}

        .topics-row {{
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-top: 6px;
        }}

        .topic-pill {{
            display: inline-flex;
            align-items: center;
            padding: 5px 12px;
            border-radius: 9999px;
            background: rgba(var(--text-rgb), 0.06);
            border: 1px solid rgba(var(--text-rgb), 0.12);
            font-size: 12px;
            font-weight: 600;
            color: var(--text-color);
        }}

        .card-title {{
            font-size: 15px;
            font-weight: 700;
            color: var(--text-color);
            margin-bottom: 14px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding-bottom: 8px;
            border-bottom: 1px solid rgba(var(--text-rgb), 0.07);
        }}

        .card-badge-sub {{
            font-size: 11px;
            font-weight: 600;
            padding: 2px 9px;
            border-radius: 9999px;
            background: rgba(var(--text-rgb), 0.06);
            color: var(--muted-color);
        }}

        .chart-box {{
            position: relative;
            height: 245px;
            width: 100%;
        }}

        .bars-detail-list {{
            margin-top: 12px;
            padding-top: 10px;
            border-top: 1px dashed rgba(var(--text-rgb), 0.10);
            display: flex;
            flex-direction: column;
            gap: 10px;
        }}

        .bar-row {{
            display: flex;
            flex-direction: column;
            gap: 5px;
        }}

        .bar-row.history-row {{
            opacity: 0.78;
        }}

        .bar-meta {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 12.5px;
            flex-wrap: wrap;
            gap: 6px;
        }}

        .bar-name {{
            font-weight: 700;
            font-family: Consolas, "Courier New", var(--font-family), monospace !important;
            color: var(--text-color);
            display: inline-flex;
            align-items: center;
            gap: 6px;
        }}

        .badge-turn-current {{
            font-family: var(--font-family) !important;
            font-size: 9.5px;
            font-weight: 700;
            padding: 1px 6px;
            border-radius: 9999px;
            background: rgba(var(--accent-rgb), 0.16);
            color: var(--accent-color);
            border: 1px solid rgba(var(--accent-rgb), 0.35);
        }}

        .badge-turn-history {{
            font-family: var(--font-family) !important;
            font-size: 9.5px;
            font-weight: 600;
            padding: 1px 6px;
            border-radius: 9999px;
            background: rgba(var(--text-rgb), 0.06);
            color: var(--muted-color);
            border: 1px solid rgba(var(--text-rgb), 0.12);
        }}

        .bar-badges {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            flex-wrap: wrap;
            font-size: 11.5px;
        }}

        .badge-tier, .badge-rec {{
            padding: 1px 8px;
            border-radius: 6px;
            border: 1px solid;
            font-weight: 600;
        }}

        .badge-verified {{
            padding: 1px 8px;
            border-radius: 6px;
            background: rgba(var(--accent-rgb), 0.15);
            color: var(--accent-color);
            font-weight: 800;
            direction: ltr;
        }}

        .bar-track {{
            height: 7px;
            background: rgba(var(--text-rgb), 0.08);
            border-radius: 9999px;
            overflow: hidden;
        }}

        .bar-fill {{
            height: 100%;
            border-radius: 9999px;
        }}

        ul.feedback-list {{
            margin: 0;
            padding-right: 20px;
            line-height: 1.85;
            font-size: 13.5px;
            color: var(--text-color);
        }}

        ul.feedback-list li {{
            margin-bottom: 6px;
        }}
        ul.feedback-list li:last-child {{
            margin-bottom: 0;
        }}
    </style>
</head>
<body>
    <div class="dashboard-grid">
        <!-- ۱. کارت هدر کارنامه ۵ سطحی: گیج دایره‌ای + نوار پلکانی ۵ مرحله‌ای + بنر صعود/نزول دسته‌های نوبت جاری -->
        <div class="glass-card hero-card full-span">
            <div class="hero-top-flex">
                <div class="gauge-wrap">
                    <svg class="gauge-svg" viewBox="0 0 100 100">
                        <circle class="gauge-bg" cx="50" cy="50" r="44"></circle>
                        <circle class="gauge-fg" cx="50" cy="50" r="44"></circle>
                    </svg>
                    <div class="gauge-center">
                        <span class="gauge-num">{overall_score}</span>
                        <span class="gauge-sub">امتیاز وزنی</span>
                    </div>
                </div>
                <div class="hero-info">
                    <div class="hero-header-row">
                        <span class="level-badge">🏆 سطح آزمون: {overall_level}</span>
                        <span class="weighted-tag">{html.escape(exam_mode_badge)}</span>
                        {raw_score_pill}
                        <span class="eval-date">{evaluated_at}</span>
                    </div>
                    <!-- نوار جایگاه پلکانی ۵ مرحله‌ای -->
                    <div class="five-tier-stepper">
                        {"".join(stepper_nodes_html)}
                    </div>
                    <div class="mentor-summary">{mentor_summary}</div>
                    <div class="topics-row">{topics_html}</div>
                </div>
            </div>
            <!-- بنر هوشمند پیشنهاد صعود یا نزول دقیقاً برای دسته‌های نوبت جاری -->
            {rec_banner_html}
        </div>

        <!-- ۲. کارت‌های واکنش‌گرا برای ۱ تا ۴ دسته ارزیابی‌شده در نوبت جاری -->
        {current_turn_section_html}

        <!-- ۳. نمودار رادار ۵ بعدی مهارت‌ها -->
        <div class="glass-card">
            <div class="card-title">
                <span>🕸️ نمودار رادار ۵ بُعدی مهارت‌ها</span>
                <span class="card-badge-sub">تحلیل چندوجهی</span>
            </div>
            <div class="chart-box">
                <canvas id="assessmentRadarCanvas"></canvas>
            </div>
        </div>

        <!-- ۴. نمودار میله‌ای مقایسه تجمیعی زبان‌ها و مهارت‌ها -->
        <div class="glass-card">
            <div class="card-title">
                <span>📊 پروفایل تجمیعی زبان‌ها و ابزارها</span>
                <span class="card-badge-sub">{html.escape(bar_card_sub)}</span>
            </div>
            <div class="chart-box" id="assessmentBarChartBox" style="height: {bar_chart_height}px;">
                <canvas id="assessmentBarCanvas"></canvas>
            </div>
            <div class="bars-detail-list">
                {"".join(comparison_rows_html)}
            </div>
        </div>

        <!-- ۵. کارت نقاط قوت -->
        <div class="glass-card" style="border-right: 4px solid #10b981;">
            <div class="card-title">
                <span>💪 نقاط قوت تاییدشده شما</span>
                <span class="card-badge-sub" style="color:#10b981;">تسلط فعلی</span>
            </div>
            <ul class="feedback-list">
                {strengths_html}
            </ul>
        </div>

        <!-- ۶. کارت نقاط قابل بهبود (+۱۰٪ چالش بعدی) -->
        <div class="glass-card" style="border-right: 4px solid #f59e0b;">
            <div class="card-title">
                <span>🎯 محورهای تمرکز و ارتقا (+۱۰٪ چالش بعدی)</span>
                <span class="card-badge-sub" style="color:#f59e0b;">هدف‌گذاری مربی</span>
            </div>
            <ul class="feedback-list">
                {weaknesses_html}
            </ul>
        </div>
    </div>

    <script>
        (function() {{
            const radarPayload = {radar_json};
            const barsPayload = {bars_json};

            if (typeof Chart === 'undefined') {{
                const barBox = document.getElementById('assessmentBarChartBox');
                if (barBox) barBox.style.display = 'none';
                return;
            }}

            const rootStyle = getComputedStyle(document.documentElement);
            const fontFamily = (rootStyle.getPropertyValue('--font-family') || 'Tahoma').trim();
            const textColor = (rootStyle.getPropertyValue('--text-color') || '#f1f1f1').trim();
            const mutedColor = (rootStyle.getPropertyValue('--muted-color') || '#9a9aa5').trim();
            const accentColor = (rootStyle.getPropertyValue('--accent-color') || '#e5383b').trim();
            const accentRgb = (rootStyle.getPropertyValue('--accent-rgb') || '229, 56, 59').trim();
            const gridColor = (rootStyle.getPropertyValue('--chart-grid') || 'rgba(255,255,255,0.08)').trim();

            // ۱. رسم نمودار رادار ۵ بعدی
            const radarEl = document.getElementById('assessmentRadarCanvas');
            if (radarEl) {{
                new Chart(radarEl.getContext('2d'), {{
                    type: 'radar',
                    data: {{
                        labels: radarPayload.labels,
                        datasets: [{{
                            label: 'امتیاز وزنی احرازشده',
                            data: radarPayload.values,
                            backgroundColor: `rgba(${{accentRgb}}, 0.24)`,
                            borderColor: accentColor,
                            pointBackgroundColor: accentColor,
                            pointBorderColor: '#ffffff',
                            pointHoverRadius: 5,
                            borderWidth: 2.2
                        }}]
                    }},
                    options: {{
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {{
                            legend: {{ display: false }},
                            tooltip: {{
                                backgroundColor: 'rgba(18, 18, 24, 0.95)',
                                titleColor: '#ffffff',
                                bodyColor: '#e2e8f0',
                                borderColor: `rgba(${{accentRgb}}, 0.45)`,
                                borderWidth: 1
                            }}
                        }},
                        scales: {{
                            r: {{
                                min: 0,
                                max: 100,
                                angleLines: {{ color: gridColor }},
                                grid: {{ color: gridColor }},
                                pointLabels: {{
                                    color: textColor,
                                    font: {{ family: fontFamily, size: 11.5, weight: 'bold' }}
                                }},
                                ticks: {{ display: false, stepSize: 20 }}
                            }}
                        }}
                    }}
                }});
            }}

            // ۲. رسم نمودار میله‌ای افقی با تفکیک دسته‌های نوبت جاری از سوابق ادغام‌شده
            const barEl = document.getElementById('assessmentBarCanvas');
            if (barEl && barsPayload.length > 0) {{
                const bCtx = barEl.getContext('2d');
                const barColors = barsPayload.map(item => {{
                    const base = item.tier_color || accentColor;
                    return item.is_current_turn ? base : (base + '88');
                }});

                new Chart(bCtx, {{
                    type: 'bar',
                    data: {{
                        labels: barsPayload.map(item => item.name),
                        datasets: [{{
                            label: 'امتیاز وزنی (از ۱۰۰)',
                            data: barsPayload.map(item => item.score),
                            backgroundColor: barColors,
                            borderColor: barsPayload.map(item => item.tier_color || accentColor),
                            borderWidth: 1,
                            borderRadius: 6,
                            barThickness: 20
                        }}]
                    }},
                    options: {{
                        indexAxis: 'y',
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {{
                            legend: {{ display: false }},
                            tooltip: {{
                                backgroundColor: 'rgba(18, 18, 24, 0.95)',
                                titleColor: '#ffffff',
                                bodyColor: '#e2e8f0',
                                borderColor: `rgba(${{accentRgb}}, 0.45)`,
                                borderWidth: 1,
                                callbacks: {{
                                    label: function(ctx) {{
                                        const item = barsPayload[ctx.dataIndex];
                                        const tag = item.is_current_turn ? 'نوبت جاری' : 'سابقه ذخیره‌شده';
                                        return `[${{tag}}] امتیاز وزنی: ${{ctx.parsed.x}}/100 (سطح: ${{item.claimed}} | وضعیت: ${{item.tier_recommendation}})`;
                                    }}
                                }}
                            }}
                        }},
                        scales: {{
                            x: {{
                                min: 0,
                                max: 100,
                                grid: {{ color: gridColor }},
                                ticks: {{ color: mutedColor, font: {{ family: fontFamily, size: 11 }} }}
                            }},
                            y: {{
                                grid: {{ display: false }},
                                ticks: {{ color: textColor, font: {{ family: 'Consolas, ' + fontFamily, size: 12, weight: 'bold' }} }}
                            }}
                        }}
                    }}
                }});
            }} else if (barEl) {{
                const barBox = document.getElementById('assessmentBarChartBox');
                if (barBox) barBox.style.display = 'none';
            }}
        }})();
    </script>
</body>
</html>"""