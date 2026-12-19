"""
لایه رابط کاربری (Presentation Layer) - سازنده خالص Payload پیام‌ها و کامپوننت‌های Generative UI
(مسیر: ui/chat/message_payload.py)

مسئولیت‌ها (کاملاً خالص و بدون هیچ وابستگی به QWidget یا QWebEngineView):
۱. استخراج یکپارچه تگ‌های تحلیلی ۵ گانه و بلوک‌های ```gen-ui از متن خام پیام.
۲. تبدیل متن مارک‌داون پیام‌ها و هر ۹ کامپوننت تعاملی/تحلیلی به HTML امن و آماده رندر در WebView یا چاپ PDF.
۳. ساخت کارت‌های پیوست داخل حباب پیام کاربر (`build_in_chat_attachments_html`) و کارت‌های مستندات (`build_docs_html`).
۴. ساخت Payload کامل تاریخچه گفتگو برای تابع جاوااسکریپت `initChat` همراه با نقشه متن خام پیام‌های کاربر
   (`user_messages_meta`) جهت ویرایش درون‌خطی بدون اتکا به `innerText`.
۵. ساخت Payload خروجی مارک‌داون غنی‌شده (`build_message_export_payload`)، خروجی PDF (`build_pdf_export_content`)
   و آرایه پیام‌های چندوجهی API (`build_api_messages_payload`).
"""

from __future__ import annotations

import html
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import markdown

from core import api_client
from core.prompts import SYSTEM_PROMPTS
from utils.file_processor import (
    build_multimodal_message_content,
    shorten_filename,
    strip_attached_file_tags_for_display,
)


# ===================================================================
# ۱. الگوهای Regex برای استخراج ۵ تگ نشانه‌گذاری تحلیلی و بلوک‌های JSON
# ===================================================================

_ANALYTICAL_TAG_SPECS = [
    ("architecture_tree", re.compile(r"<architecture-tree>\s*(.*?)\s*</architecture-tree>", re.DOTALL | re.IGNORECASE)),
    ("benchmark_chart", re.compile(r"<benchmark-chart>\s*(.*?)\s*</benchmark-chart>", re.DOTALL | re.IGNORECASE)),
    ("radar_chart", re.compile(r"<radar-chart>\s*(.*?)\s*</radar-chart>", re.DOTALL | re.IGNORECASE)),
    ("tradeoff_matrix", re.compile(r"<tradeoff-matrix>\s*(.*?)\s*</tradeoff-matrix>", re.DOTALL | re.IGNORECASE)),
    ("code_scorecard", re.compile(r"<code-scorecard>\s*(.*?)\s*</code-scorecard>", re.DOTALL | re.IGNORECASE)),
]

_INLINE_GEN_UI_FENCE_RE = re.compile(
    r"\x60{3}(?:gen-ui|gen_ui|generative-ui)\s*\n?(.*?)\x60{3}",
    re.DOTALL | re.IGNORECASE,
)


# ===================================================================
# ۲. پارسر امن JSON و استخراج‌کننده یکپارچه بلوک‌های Generative UI
# ===================================================================

def safe_parse_json_block(raw_str: str) -> dict:
    """تبدیل ایمن رشته JSON درون تگ‌های تحلیلی به دیکشنری پایتون با تحمل خطاهای سینتکسی رایج."""
    if not raw_str or not str(raw_str).strip():
        return {}
    cleaned = str(raw_str).strip()
    cleaned = re.sub(r"^\x60{3}(?:json)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\x60{3}\s*$", "", cleaned).strip()

    for candidate in (cleaned, re.sub(r",\s*([\]}])", r"\1", cleaned)):
        try:
            parsed = json.loads(candidate, strict=False)
            if isinstance(parsed, dict):
                return parsed
            if isinstance(parsed, list):
                return {"items": parsed}
        except Exception:
            pass

    start_i = cleaned.find("{")
    end_i = cleaned.rfind("}")
    if start_i != -1 and end_i != -1 and end_i > start_i:
        sub = re.sub(r",\s*([\]}])", r"\1", cleaned[start_i : end_i + 1])
        try:
            parsed = json.loads(sub, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def parse_all_interactive_blocks(raw_text: str) -> Tuple[str, Dict[str, Any]]:
    """
    استخراج همزمان تگ‌های تحلیلی ۵ گانه و بلوک‌های ```gen-ui از متن پیام.
    خروجی: `(متن مارک‌داون تمیز, دیکشنری کامل ui_data)`.
    """
    if not raw_text:
        return "", {}

    working_text = str(raw_text)
    combined_ui: Dict[str, Any] = {}

    for key_name, pattern in _ANALYTICAL_TAG_SPECS:
        for match in pattern.finditer(working_text):
            parsed_obj = safe_parse_json_block(match.group(1))
            if parsed_obj:
                combined_ui[key_name] = parsed_obj
        working_text = pattern.sub("", working_text)

    working_text = re.sub(
        r"<(?:architecture-tree|benchmark-chart|radar-chart|tradeoff-matrix|code-scorecard)>.*$",
        "",
        working_text,
        flags=re.DOTALL | re.IGNORECASE,
    )

    for match in _INLINE_GEN_UI_FENCE_RE.finditer(working_text):
        raw_json_dict = safe_parse_json_block(match.group(1))
        if isinstance(raw_json_dict, dict):
            for analytic_key in (
                "architecture_tree",
                "benchmark_chart",
                "radar_chart",
                "tradeoff_matrix",
                "code_scorecard",
            ):
                alt_key = analytic_key.replace("_", "-")
                val = raw_json_dict.get(analytic_key) or raw_json_dict.get(alt_key)
                if isinstance(val, dict) and analytic_key not in combined_ui:
                    combined_ui[analytic_key] = val

    clean_markdown = working_text
    if hasattr(api_client, "parse_generative_ui"):
        try:
            clean_markdown, base_ui = api_client.parse_generative_ui(working_text)
            if isinstance(base_ui, dict):
                for k, v in base_ui.items():
                    if v and k not in combined_ui:
                        combined_ui[k] = v
        except Exception:
            clean_markdown = working_text.strip()

    return clean_markdown.strip(), combined_ui


# ===================================================================
# ۳. سازنده‌های HTML کارت‌های پیوست، مستندات و ۵ کامپوننت تحلیلی
# ===================================================================

def build_in_chat_attachments_html(attachments_meta: list) -> str:
    """ساخت کدهای HTML برای کارت‌های فایل داخل حباب پیام کاربر در محیط وب (In-Chat File Badges)."""
    if not attachments_meta or not isinstance(attachments_meta, list):
        return ""

    cards_html = []
    for att in attachments_meta:
        if not isinstance(att, dict):
            continue
        name = html.escape(str(att.get("name", "file")))
        short_name = html.escape(shorten_filename(str(att.get("name", "file")), 26))
        size_label = html.escape(str(att.get("size_label", "")))
        category = str(att.get("category", "code")).lower()
        ext = str(att.get("extension", "")).lstrip(".").upper() or "FILE"
        thumb = str(att.get("thumbnail", ""))
        pages = att.get("page_count", 0)

        meta_parts = [p for p in [ext, (f"{pages} صفحه" if pages else ""), size_label] if p]
        meta_text = " • ".join(meta_parts)

        if category == "image" and thumb.startswith("data:image/"):
            safe_thumb = html.escape(thumb, quote=True)
            visual_el = f'<img src="{safe_thumb}" class="msg-attachment-thumb" alt="{name}">'
        else:
            icon_char = "📕" if category == "pdf" else ("🖼️" if category == "image" else "📄")
            visual_el = f'<span class="msg-attachment-icon">{icon_char}</span>'

        cards_html.append(
            f'<div class="msg-attachment-badge" title="{name}">'
            f'{visual_el}'
            f'<div class="msg-attachment-info">'
            f'<span class="msg-attachment-name">{short_name}</span>'
            f'<span class="msg-attachment-meta">{meta_text}</span>'
            f'</div>'
            f'</div>'
        )

    if not cards_html:
        return ""
    return f'<div class="msg-attachments-row">{"".join(cards_html)}</div>'


def build_docs_html(docs: list, idx: Optional[int] = None) -> str:
    """متد متمرکز برای تولید HTML کارت‌های مستندات (در نمای چت و خروجی PDF)."""
    if not docs:
        return ""
    id_attr = f' id="docs-container-{idx}"' if idx is not None else ""
    docs_html = f'<div class="docs-container"{id_attr}><div class="docs-header">📚 مستندات پیشنهادی برای مطالعه بیشتر:</div>'
    for doc in docs:
        if isinstance(doc, dict) and not doc.get("error"):
            safe_href = html.escape(str(doc.get("href", "#")), quote=True)
            safe_title = html.escape(str(doc.get("title", "")))
            safe_body = html.escape(str(doc.get("body", "")))
            docs_html += (
                f'<a href="{safe_href}" class="doc-card">'
                f'<div class="doc-title">{safe_title}</div>'
                f'<div class="doc-body">{safe_body}</div>'
                f'<div class="doc-link">{safe_href}</div>'
                f'</a>'
            )
    docs_html += "</div>"
    return docs_html


def get_file_extension_badge(filename: str) -> Tuple[str, str]:
    """تعیین رنگ و برچسب آیکون فایل بر اساس پسوند برای درخت معماری پروژه."""
    ext = os.path.splitext(str(filename).lower())[1].lstrip(".")
    ext_map = {
        "py": ("#3b82f6", "PY"),
        "js": ("#eab308", "JS"),
        "ts": ("#2563eb", "TS"),
        "rs": ("#f97316", "RS"),
        "c": ("#06b6d4", "C"),
        "cpp": ("#0284c7", "C++"),
        "h": ("#0891b2", "H"),
        "hpp": ("#0891b2", "HPP"),
        "java": ("#ef4444", "JV"),
        "html": ("#f97316", "HTML"),
        "css": ("#8b5cf6", "CSS"),
        "json": ("#10b981", "JSON"),
        "toml": ("#14b8a6", "TOML"),
        "yaml": ("#14b8a6", "YML"),
        "yml": ("#14b8a6", "YML"),
        "sql": ("#ec4899", "SQL"),
        "md": ("#9a9aa5", "MD"),
        "sh": ("#22c55e", "SH"),
    }
    return ext_map.get(ext, ("#9a9aa5", (ext[:3].upper() if ext else "FILE")))


def build_architecture_tree_html(idx: int, tree_data: dict) -> str:
    """ساخت HTML درخت بصری و تعاملی معماری پروژه (.tree-card)."""
    if not isinstance(tree_data, dict):
        return ""

    root_node = tree_data.get("root") if isinstance(tree_data.get("root"), dict) else tree_data
    card_title = html.escape(str(tree_data.get("title", "🏗️ معماری و ساختار دایرکتوری پروژه")))

    ascii_lines: List[str] = []

    def _build_ascii(node: dict, prefix: str = "", is_last: bool = True, is_root: bool = False) -> None:
        name = str(node.get("name", "project"))
        node_type = str(node.get("type", "folder" if "children" in node else "file")).lower()
        if is_root:
            ascii_lines.append(f"{name}/")
        else:
            connector = "└── " if is_last else "├── "
            suffix = "/" if node_type in ("folder", "dir", "directory") else ""
            ascii_lines.append(f"{prefix}{connector}{name}{suffix}")

        children = node.get("children", [])
        if isinstance(children, list) and children:
            next_prefix = "" if is_root else (prefix + ("    " if is_last else "│   "))
            for i, child in enumerate(children):
                if isinstance(child, dict):
                    _build_ascii(child, next_prefix, i == len(children) - 1, False)

    _build_ascii(root_node, is_root=True)
    full_ascii_tree = "\n".join(ascii_lines)
    js_full_ascii = html.escape(json.dumps(full_ascii_tree, ensure_ascii=False), quote=True)

    def _render_node_html(node: dict, current_path: str = "", depth: int = 0) -> str:
        name = str(node.get("name", "item")).strip()
        safe_name = html.escape(name)
        children = node.get("children", [])
        has_children = isinstance(children, list) and len(children) > 0
        node_type = str(node.get("type", "folder" if has_children else "file")).lower()
        is_folder = node_type in ("folder", "dir", "directory") or has_children

        node_path = f"{current_path}/{name}" if current_path else name
        desc = str(node.get("description", node.get("role", node.get("desc", "")))).strip()
        safe_desc = html.escape(desc, quote=True)
        tooltip_attr = f' data-tooltip="{safe_desc}" title="{safe_desc}"' if safe_desc else ""
        js_path = html.escape(json.dumps(node_path, ensure_ascii=False), quote=True)

        if is_folder:
            folder_svg = (
                '<svg class="tree-folder-icon" viewBox="0 0 24 24" width="16" height="16" fill="none" '
                'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>'
            )
            children_html = "".join(
                _render_node_html(ch, node_path, depth + 1)
                for ch in children if isinstance(ch, dict)
            )
            desc_badge = f'<span class="tree-item-desc">{html.escape(desc)}</span>' if desc else ""
            return (
                f'<div class="tree-node folder-node expanded">'
                f'<div class="tree-item-row"{tooltip_attr} onclick="toggleTreeFolder(this)">'
                f'<span class="tree-caret">▾</span>'
                f'{folder_svg}'
                f'<span class="tree-item-name folder-name">{safe_name}/</span>'
                f'{desc_badge}'
                f'<button type="button" class="tree-path-copy-btn" '
                f'onclick="event.stopPropagation(); copyArchitectureText({idx}, {js_path}, this)">کپی مسیر</button>'
                f'</div>'
                f'<div class="tree-children">{children_html}</div>'
                f'</div>'
            )

        ext_color, ext_label = get_file_extension_badge(name)
        file_svg = (
            f'<span class="tree-file-badge" style="color:{ext_color}; border-color:{ext_color}44; '
            f'background:{ext_color}18;">{html.escape(ext_label)}</span>'
        )
        desc_badge = f'<span class="tree-item-desc">{html.escape(desc)}</span>' if desc else ""
        return (
            f'<div class="tree-node file-node">'
            f'<div class="tree-item-row"{tooltip_attr}>'
            f'<span class="tree-caret-placeholder"></span>'
            f'{file_svg}'
            f'<span class="tree-item-name file-name">{safe_name}</span>'
            f'{desc_badge}'
            f'<button type="button" class="tree-path-copy-btn" '
            f'onclick="event.stopPropagation(); copyArchitectureText({idx}, {js_path}, this)">کپی مسیر</button>'
            f'</div>'
            f'</div>'
        )

    tree_body_html = _render_node_html(root_node)
    return (
        f'<div class="copilot-card tree-card">'
        f'<div class="copilot-card-header tree-card-header">'
        f'<div class="copilot-card-title-group">'
        f'<span class="copilot-card-icon">🗂️</span>'
        f'<span>{card_title}</span>'
        f'</div>'
        f'<button type="button" class="action-chip tree-copy-all-btn" '
        f'onclick="copyArchitectureText({idx}, {js_full_ascii}, this)">📋 کپی ساختار</button>'
        f'</div>'
        f'<div class="tree-canvas-container" dir="ltr">{tree_body_html}</div>'
        f'</div>'
    )


def build_benchmark_chart_html(idx: int, bench_data: dict, for_pdf: bool = False) -> str:
    """ساخت HTML نمودار میله‌ای مقایسه کارایی (Performance Benchmark Bar Chart)."""
    if not isinstance(bench_data, dict):
        return ""

    title = html.escape(str(bench_data.get("title", "⚡ مقایسه بنچمارک و کارایی")))
    metric = html.escape(str(bench_data.get("metric", bench_data.get("unit", "ms"))))
    items = bench_data.get("items", bench_data.get("data", []))

    if not items and isinstance(bench_data.get("labels"), list) and isinstance(bench_data.get("values"), list):
        items = [
            {"label": str(lbl), "value": val}
            for lbl, val in zip(bench_data["labels"], bench_data["values"])
        ]

    if not isinstance(items, list) or not items:
        return ""

    parsed_items = []
    max_val = 0.0
    for it in items:
        if not isinstance(it, dict):
            continue
        lbl = str(it.get("label", it.get("name", "Option")))
        try:
            val = float(it.get("value", it.get("score", 0)))
        except (ValueError, TypeError):
            val = 0.0
        note = str(it.get("tooltip", it.get("note", it.get("description", ""))))
        max_val = max(max_val, val)
        parsed_items.append({"label": lbl, "value": val, "note": note})

    if not parsed_items:
        return ""

    bars_html = []
    for item in parsed_items:
        pct = int(round((item["value"] / max_val) * 100)) if max_val > 0 else 0
        pct = max(6, min(100, pct))
        safe_lbl = html.escape(item["label"])
        val_str = f'{item["value"]:g} {metric}'.strip()
        tooltip_text = item["note"] if item["note"] else f'{item["label"]}: {val_str}'
        safe_tooltip = html.escape(tooltip_text, quote=True)

        bars_html.append(
            f'<div class="benchmark-row" data-tooltip="{safe_tooltip}" title="{safe_tooltip}">'
            f'<div class="benchmark-row-meta">'
            f'<span class="benchmark-label">{safe_lbl}</span>'
            f'<span class="benchmark-val">{html.escape(val_str)}</span>'
            f'</div>'
            f'<div class="benchmark-track">'
            f'<div class="benchmark-fill" style="width: {pct}%;"></div>'
            f'</div>'
            f'</div>'
        )

    canvas_id = f"bench-canvas-{idx}"
    chart_config_json = html.escape(
        json.dumps({"metric": metric, "items": parsed_items}, ensure_ascii=False),
        quote=True,
    )
    canvas_block = (
        f'<div class="chart-canvas-wrap" style="height: {max(160, len(parsed_items) * 44)}px;">'
        f'<canvas id="{canvas_id}" class="ccr-chart-canvas" data-chart-type="benchmark" '
        f'data-chart-config="{chart_config_json}"></canvas>'
        f'</div>'
    ) if not for_pdf else ""

    fallback_cls = " benchmark-Dom-fallback" if not for_pdf else ""
    return (
        f'<div class="copilot-card benchmark-card">'
        f'<div class="copilot-card-header">'
        f'<div class="copilot-card-title-group">'
        f'<span class="copilot-card-icon">📊</span>'
        f'<span>{title}</span>'
        f'</div>'
        f'<span class="copilot-badge">{metric}</span>'
        f'</div>'
        f'{canvas_block}'
        f'<div class="benchmark-bars-list{fallback_cls}">{"".join(bars_html)}</div>'
        f'</div>'
    )


def build_radar_chart_html(idx: int, radar_data: dict, for_pdf: bool = False) -> str:
    """ساخت HTML نمودار رادار امنیت و پایداری (Security & Resilience Radar Chart)."""
    if not isinstance(radar_data, dict):
        return ""

    title = html.escape(str(radar_data.get("title", "🛡️ نمودار رادار امنیت و پایداری معماری")))
    default_axes = ["امنیت", "تست‌پذیری", "پایداری", "سهولت توسعه", "مقیاس‌پذیری"]
    labels = radar_data.get("labels", radar_data.get("axes", default_axes))
    if not isinstance(labels, list) or len(labels) < 3:
        labels = default_axes

    datasets = radar_data.get("datasets", [])
    if not isinstance(datasets, list) or not datasets:
        rec = radar_data.get("recommended")
        alt = radar_data.get("competitor", radar_data.get("alternative"))
        datasets = []
        if isinstance(rec, dict):
            datasets.append({
                "label": rec.get("label", "رویکرد پیشنهادی"),
                "data": rec.get("data", rec.get("scores", [85, 80, 90, 75, 85])),
                "role": "recommended",
            })
        if isinstance(alt, dict):
            datasets.append({
                "label": alt.get("label", "رویکرد جایگزین"),
                "data": alt.get("data", alt.get("scores", [65, 70, 68, 80, 60])),
                "role": "competitor",
            })

    if not datasets:
        return ""

    normalized_datasets = []
    for d_i, ds in enumerate(datasets[:2]):
        if not isinstance(ds, dict):
            continue
        ds_label = str(ds.get("label", "رویکرد پیشنهادی" if d_i == 0 else "رویکرد رقیب"))
        raw_vals = ds.get("data", ds.get("scores", []))
        vals = []
        if isinstance(raw_vals, list):
            for v in raw_vals[: len(labels)]:
                try:
                    vals.append(float(v))
                except (ValueError, TypeError):
                    vals.append(50.0)
        while len(vals) < len(labels):
            vals.append(70.0)
        normalized_datasets.append({
            "label": ds_label,
            "data": vals,
            "role": "recommended" if d_i == 0 else "competitor",
        })

    if not normalized_datasets:
        return ""

    summary_rows = []
    for ax_idx, ax_name in enumerate(labels):
        cells = [f'<td class="radar-axis-name">{html.escape(str(ax_name))}</td>']
        for ds in normalized_datasets:
            sc = ds["data"][ax_idx] if ax_idx < len(ds["data"]) else 0
            badge_cls = "radar-score-rec" if ds["role"] == "recommended" else "radar-score-alt"
            cells.append(f'<td><span class="{badge_cls}">{sc:g}</span></td>')
        summary_rows.append(f'<tr>{"".join(cells)}</tr>')

    headers_html = "<th>شاخص ارزیابی</th>" + "".join(
        f'<th>{html.escape(ds["label"])}</th>' for ds in normalized_datasets
    )
    summary_table = (
        f'<table class="radar-summary-table">'
        f'<thead><tr>{headers_html}</tr></thead>'
        f'<tbody>{"".join(summary_rows)}</tbody>'
        f'</table>'
    )

    canvas_id = f"radar-canvas-{idx}"
    radar_config_json = html.escape(
        json.dumps({"labels": [str(l) for l in labels], "datasets": normalized_datasets}, ensure_ascii=False),
        quote=True,
    )
    canvas_block = (
        f'<div class="chart-canvas-wrap radar-canvas-wrap" style="height: 270px;">'
        f'<canvas id="{canvas_id}" class="ccr-chart-canvas" data-chart-type="radar" '
        f'data-chart-config="{radar_config_json}"></canvas>'
        f'</div>'
    ) if not for_pdf else ""

    return (
        f'<div class="copilot-card radar-card">'
        f'<div class="copilot-card-header">'
        f'<div class="copilot-card-title-group">'
        f'<span class="copilot-card-icon">🕸️</span>'
        f'<span>{title}</span>'
        f'</div>'
        f'<span class="copilot-badge">۵ شاخص کلیدی</span>'
        f'</div>'
        f'{canvas_block}'
        f'{summary_table}'
        f'</div>'
    )


def build_tradeoff_matrix_html(matrix_data: dict) -> str:
    """ساخت HTML ماتریس تعاملی ارزیابی مزایا و معایب (.matrix-table)."""
    if not isinstance(matrix_data, dict):
        return ""

    title = html.escape(str(matrix_data.get("title", "⚖️ ماتریس تصمیم‌گیری و مقایسه معماری")))
    options = matrix_data.get("options", matrix_data.get("technologies", ["گزینه اول", "گزینه دوم"]))
    if not isinstance(options, list) or len(options) < 2:
        options = [
            str(matrix_data.get("option_a", "گزینه اول")),
            str(matrix_data.get("option_b", "گزینه دوم")),
        ]
    opt_a, opt_b = str(options[0]), str(options[1])
    recommended = str(matrix_data.get("recommended", matrix_data.get("winner", opt_a))).strip()

    rec_a_badge = '<span class="matrix-recommended-badge">★ گزینه پیشنهادی</span>' if recommended == opt_a else ""
    rec_b_badge = '<span class="matrix-recommended-badge">★ گزینه پیشنهادی</span>' if recommended == opt_b else ""

    rows = matrix_data.get("criteria", matrix_data.get("rows", []))
    if not isinstance(rows, list) or not rows:
        return ""

    body_rows_html = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        crit_name = html.escape(str(r.get("criterion", r.get("metric", r.get("name", "معیار")))))

        vals = r.get("values")
        if isinstance(vals, list) and len(vals) >= 2:
            val_a, val_b = str(vals[0]), str(vals[1])
        else:
            val_a = str(r.get("option_a", r.get(opt_a, r.get("a", "-"))))
            val_b = str(r.get("option_b", r.get(opt_b, r.get("b", "-"))))

        row_winner = str(r.get("winner", r.get("better", ""))).strip().lower()
        a_is_win = row_winner in ("a", "0", "option_a", opt_a.lower())
        b_is_win = row_winner in ("b", "1", "option_b", opt_b.lower())
        if not a_is_win and not b_is_win:
            a_is_win = (recommended == opt_a)
            b_is_win = (recommended == opt_b)

        dot_a = "status-dot-neon" if a_is_win else "status-dot-amber"
        dot_b = "status-dot-neon" if b_is_win else "status-dot-amber"
        col_a_cls = ' class="matrix-winner-col"' if recommended == opt_a else ""
        col_b_cls = ' class="matrix-winner-col"' if recommended == opt_b else ""

        body_rows_html.append(
            f'<tr>'
            f'<td class="matrix-crit-cell"><span class="matrix-mono">{crit_name}</span></td>'
            f'<td{col_a_cls}><span class="status-dot {dot_a}"></span><span>{html.escape(val_a)}</span></td>'
            f'<td{col_b_cls}><span class="status-dot {dot_b}"></span><span>{html.escape(val_b)}</span></td>'
            f'</tr>'
        )

    if not body_rows_html:
        return ""

    return (
        f'<div class="copilot-card matrix-card">'
        f'<div class="copilot-card-header">'
        f'<div class="copilot-card-title-group">'
        f'<span class="copilot-card-icon">⚖️</span>'
        f'<span>{title}</span>'
        f'</div>'
        f'<span class="copilot-badge">مقایسه سر‌به‌سر</span>'
        f'</div>'
        f'<div class="matrix-table-wrapper">'
        f'<table class="matrix-table">'
        f'<thead><tr>'
        f'<th>معیار معماری</th>'
        f'<th class="{"matrix-winner-head" if recommended == opt_a else ""}">'
        f'<div class="matrix-th-inner"><span class="matrix-mono">{html.escape(opt_a)}</span>{rec_a_badge}</div>'
        f'</th>'
        f'<th class="{"matrix-winner-head" if recommended == opt_b else ""}">'
        f'<div class="matrix-th-inner"><span class="matrix-mono">{html.escape(opt_b)}</span>{rec_b_badge}</div>'
        f'</th>'
        f'</tr></thead>'
        f'<tbody>{"".join(body_rows_html)}</tbody>'
        f'</table>'
        f'</div>'
        f'</div>'
    )


def build_code_scorecard_html(score_data: dict) -> str:
    """ساخت HTML کارنامه کیفیت و استاندارد کد (.scorecard-widget)."""
    if not isinstance(score_data, dict):
        return ""

    title = html.escape(str(score_data.get("title", "🏅 کارنامه کیفیت و استاندارد کد")))
    try:
        overall = int(round(float(score_data.get("overall_score", score_data.get("score", 80)))))
    except (ValueError, TypeError):
        overall = 80
    overall = max(0, min(100, overall))

    summary_text = html.escape(
        str(score_data.get("summary", score_data.get("verdict", "ارزیابی ساختار و کیفیت کد ارسالی شما:")))
    )

    circumference = 238.76
    dash_offset = round(circumference * (1.0 - (overall / 100.0)), 2)
    if overall >= 80:
        gauge_color = "#10b981"
        grade_badge = "عالی و استاندارد"
    elif overall >= 60:
        gauge_color = "#f59e0b"
        grade_badge = "قابل قبول (نیازمند بهبود)"
    else:
        gauge_color = "#ef4444"
        grade_badge = "نیازمند بازطراحی"

    metrics = score_data.get("metrics", score_data.get("criteria", []))
    if not isinstance(metrics, list) or not metrics:
        metrics = [
            {"name": "خوانایی و نام‌گذاری", "score": overall},
            {"name": "ماژولار بودن و معماری", "score": max(50, overall - 5)},
            {"name": "مدیریت خطاها", "score": max(45, overall - 10)},
            {"name": "استانداردهای زبان", "score": min(100, overall + 5)},
        ]

    metrics_html = []
    for m in metrics:
        if not isinstance(m, dict):
            continue
        m_name = html.escape(str(m.get("name", m.get("label", "شاخص"))))
        try:
            m_score = int(round(float(m.get("score", m.get("value", 75)))))
        except (ValueError, TypeError):
            m_score = 75
        m_score = max(0, min(100, m_score))
        metrics_html.append(
            f'<div class="scorecard-metric-row">'
            f'<div class="scorecard-metric-header">'
            f'<span class="scorecard-metric-name">{m_name}</span>'
            f'<span class="scorecard-metric-val">{m_score}%</span>'
            f'</div>'
            f'<div class="progress-bar scorecard-bar-bg">'
            f'<div class="progress-bar-fill scorecard-bar-fill" style="width: {m_score}%;"></div>'
            f'</div>'
            f'</div>'
        )

    hints = score_data.get("hints", score_data.get("feedback", []))
    spoilers_html = []
    if isinstance(hints, list):
        for h_i, h_item in enumerate(hints):
            if isinstance(h_item, dict):
                h_title = str(h_item.get("title", f"💡 نکته بهبود شماره {h_i + 1} (برای مشاهده کلیک کنید)"))
                h_body = str(h_item.get("content", h_item.get("hint", h_item.get("text", ""))))
            else:
                h_title = f"💡 سرنخ و نکته بازخورد شماره {h_i + 1} (بدون لو دادن کد)"
                h_body = str(h_item)
            if not h_body.strip():
                continue
            spoilers_html.append(
                f'<div class="scorecard-spoiler" onclick="toggleScorecardSpoiler(this)">'
                f'<div class="scorecard-spoiler-header">'
                f'<span>{html.escape(h_title)}</span>'
                f'<span class="scorecard-spoiler-chevron">❮</span>'
                f'</div>'
                f'<div class="scorecard-spoiler-body">{html.escape(h_body)}</div>'
                f'</div>'
            )

    spoilers_block = (
        f'<div class="scorecard-spoilers-wrap">'
        f'<div class="scorecard-spoilers-title">🔍 نکات بازخورد و سرنخ‌های ارتقای کد (قانون +۱۰٪):</div>'
        f'{"".join(spoilers_html)}'
        f'</div>'
    ) if spoilers_html else ""

    return (
        f'<div class="copilot-card scorecard-widget">'
        f'<div class="copilot-card-header">'
        f'<div class="copilot-card-title-group">'
        f'<span class="copilot-card-icon">🎯</span>'
        f'<span>{title}</span>'
        f'</div>'
        f'<span class="copilot-badge">{grade_badge}</span>'
        f'</div>'
        f'<div class="scorecard-main-grid">'
        f'<div class="scorecard-gauge-box">'
        f'<svg class="scorecard-circular-svg" viewBox="0 0 96 96">'
        f'<circle class="scorecard-circle-bg" cx="48" cy="48" r="38"></circle>'
        f'<circle class="scorecard-circle-fg" cx="48" cy="48" r="38" '
        f'style="stroke: {gauge_color}; stroke-dasharray: {circumference}; stroke-dashoffset: {dash_offset};"></circle>'
        f'</svg>'
        f'<div class="scorecard-gauge-Number">'
        f'<span class="scorecard-big-num">{overall}</span>'
        f'<span class="scorecard-num-sub">از ۱۰۰</span>'
        f'</div>'
        f'</div>'
        f'<div class="scorecard-metrics-col">'
        f'<div class="scorecard-summary-text">{summary_text}</div>'
        f'{"".join(metrics_html)}'
        f'</div>'
        f'</div>'
        f'{spoilers_block}'
        f'</div>'
    )


def build_generative_ui_html(idx: int, ui_data: dict, ui_state: dict, include_chips: bool = True) -> str:
    """ساخت کدهای HTML نسل جدید (Glassmorphism) برای هر ۹ کامپوننت تعاملی و تحلیلی."""
    if not ui_data or not isinstance(ui_data, dict):
        return ""
    if not isinstance(ui_state, dict):
        ui_state = {}

    for_pdf = not include_chips
    parts: List[str] = []

    # ۱. کارت‌های شیشه‌ای چندلایه
    cards = ui_data.get("cards", [])
    if isinstance(cards, list):
        type_meta_map = {
            "hint": ("hint-card", "💡", "سرنخ"),
            "challenge": ("challenge-card", "🔥", "چالش"),
            "skill": ("skill-card", "🎯", "مهارت"),
            "arch": ("arch-card", "🏗️", "معماری"),
        }
        for card in cards:
            if not isinstance(card, dict):
                continue
            card_type = str(card.get("type", "skill")).lower().strip()
            card_class, card_icon, default_badge = type_meta_map.get(card_type, ("skill-card", "🎯", "نکته"))
            title = html.escape(str(card.get("title", "نکته آموزشی")))
            badge = html.escape(str(card.get("badge") or default_badge))
            body_md = str(card.get("content", card.get("body", "")))
            try:
                body_html = markdown.markdown(body_md, extensions=["fenced_code", "nl2br", "sane_lists"])
            except Exception:
                body_html = html.escape(body_md)

            badge_html = f'<span class="copilot-badge gen-card-badge">{badge}</span>' if badge else ""
            parts.append(
                f'<div class="copilot-card gen-card {card_class}">'
                f'<div class="copilot-card-header gen-card-header">'
                f'<div class="copilot-card-title-group">'
                f'<span class="copilot-card-icon">{card_icon}</span>'
                f'<span>{title}</span>'
                f'</div>'
                f'{badge_html}'
                f'</div>'
                f'<div class="copilot-card-body gen-card-body">{body_html}</div>'
                f'</div>'
            )

    # ۲. ۵ کامپوننت تحلیلی و بصری
    arch_tree = ui_data.get("architecture_tree") or ui_data.get("architecture-tree")
    if isinstance(arch_tree, dict):
        tree_html = build_architecture_tree_html(idx, arch_tree)
        if tree_html:
            parts.append(tree_html)

    bench_chart = ui_data.get("benchmark_chart") or ui_data.get("benchmark-chart")
    if isinstance(bench_chart, dict):
        bench_html = build_benchmark_chart_html(idx, bench_chart, for_pdf=for_pdf)
        if bench_html:
            parts.append(bench_html)

    radar_chart = ui_data.get("radar_chart") or ui_data.get("radar-chart")
    if isinstance(radar_chart, dict):
        radar_html = build_radar_chart_html(idx, radar_chart, for_pdf=for_pdf)
        if radar_html:
            parts.append(radar_html)

    tradeoff_matrix = ui_data.get("tradeoff_matrix") or ui_data.get("tradeoff-matrix")
    if isinstance(tradeoff_matrix, dict):
        matrix_html = build_tradeoff_matrix_html(tradeoff_matrix)
        if matrix_html:
            parts.append(matrix_html)

    code_scorecard = ui_data.get("code_scorecard") or ui_data.get("code-scorecard")
    if isinstance(code_scorecard, dict):
        scorecard_html = build_code_scorecard_html(code_scorecard)
        if scorecard_html:
            parts.append(scorecard_html)

    # ۳. چک‌لیست تعاملی پروژه
    checklist = ui_data.get("checklist", [])
    if checklist and isinstance(checklist, list):
        checked_ids = set(ui_state.get("checked_tasks", []))
        total_tasks = len(checklist)
        done_tasks = 0

        tasks_html_list = []
        for t_i, task in enumerate(checklist):
            if isinstance(task, dict):
                task_id = str(task.get("id", f"task_{t_i}"))
                task_title = str(task.get("title", task.get("text", "")))
                default_checked = bool(task.get("checked", False))
            else:
                task_id = f"task_{t_i}"
                task_title = str(task)
                default_checked = False

            is_checked = (task_id in checked_ids) or (default_checked and "checked_tasks" not in ui_state)
            if is_checked:
                done_tasks += 1

            completed_cls = " completed" if is_checked else ""
            checked_attr = " checked" if is_checked else ""
            js_task_id = html.escape(json.dumps(task_id, ensure_ascii=False), quote=True)
            safe_task_label = html.escape(task_title)

            tasks_html_list.append(
                f'<label class="gen-task-item{completed_cls}">'
                f'<input type="checkbox"{checked_attr} style="display:none;" '
                f'onchange="onChecklistToggle({idx}, {js_task_id}, this)">'
                f'<span class="custom-checkbox">'
                f'<svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg>'
                f'</span>'
                f'<span class="gen-task-label">{safe_task_label}</span>'
                f'</label>'
            )

        percent = int(round((done_tasks / total_tasks) * 100)) if total_tasks > 0 else 0
        parts.append(
            f'<div class="gen-checklist">'
            f'<div class="gen-checklist-header">'
            f'<span>✅ چک‌لیست مراحل انجام پروژه</span>'
            f'<span class="gen-progress-text">{done_tasks} / {total_tasks} ({percent}%)</span>'
            f'</div>'
            f'<div class="progress-bar gen-progress-bar-bg">'
            f'<div class="progress-bar-fill gen-progress-bar-fill" style="width: {percent}%;"></div>'
            f'</div>'
            f'{"".join(tasks_html_list)}'
            f'</div>'
        )

    # ۴. فرم‌های تعاملی انتخاب تکنولوژی
    forms = ui_data.get("forms", [])
    if isinstance(ui_data.get("form"), dict):
        forms = [ui_data["form"]]

    saved_forms_state = ui_state.get("submitted_forms", {})
    if not isinstance(saved_forms_state, dict):
        saved_forms_state = {}

    if isinstance(forms, list):
        for f_i, form_obj in enumerate(forms):
            if not isinstance(form_obj, dict):
                continue
            form_id = str(form_obj.get("id", f"form_{f_i}"))
            form_title = html.escape(str(form_obj.get("title", "⚙️ تنظیمات و انتخاب تکنولوژی‌های پروژه")))
            fields = form_obj.get("fields", [])
            if not isinstance(fields, list):
                continue

            saved_values = saved_forms_state.get(form_id)
            is_submitted = saved_values is not None
            submitted_attr = ' data-submitted="true"' if is_submitted else ""
            disabled_attr = " disabled" if is_submitted else ""

            fields_html = []
            for field in fields:
                if not isinstance(field, dict):
                    continue
                raw_field_name = str(field.get("name", field.get("id", "field")))
                f_name = html.escape(raw_field_name, quote=True)
                f_label = html.escape(str(field.get("label", raw_field_name)))
                f_type = str(field.get("type", "select")).lower()
                options = field.get("options", [])
                if not isinstance(options, list):
                    options = []
                saved_val = saved_values.get(raw_field_name) if isinstance(saved_values, dict) else None

                if f_type == "select":
                    opts_html = []
                    for opt in options:
                        opt_val = html.escape(str(opt), quote=True)
                        sel_attr = " selected" if (saved_val is not None and str(saved_val) == str(opt)) else ""
                        opts_html.append(f'<option value="{opt_val}"{sel_attr}>{html.escape(str(opt))}</option>')
                    fields_html.append(
                        f'<div class="gen-form-group">'
                        f'<label class="gen-form-label">{f_label}</label>'
                        f'<select class="gen-form-select" data-field-name="{f_name}"{disabled_attr}>'
                        f'{"".join(opts_html)}'
                        f'</select></div>'
                    )
                elif f_type in ("pills", "multiselect", "checkboxes"):
                    selected_list = saved_val if isinstance(saved_val, list) else []
                    pills_html = []
                    for opt in options:
                        opt_str = str(opt)
                        opt_escaped = html.escape(opt_str, quote=True)
                        sel_cls = " selected" if opt_str in selected_list else ""
                        pills_html.append(
                            f'<span class="gen-option-pill{sel_cls}" data-value="{opt_escaped}" '
                            f'onclick="onTechPillToggle(this)">{html.escape(opt_str)}</span>'
                        )
                    fields_html.append(
                        f'<div class="gen-form-group" data-pill-group="{f_name}">'
                        f'<label class="gen-form-label">{f_label}</label>'
                        f'<div class="gen-form-options">{"".join(pills_html)}</div>'
                        f'</div>'
                    )
                else:
                    val_attr = html.escape(str(saved_val or ""), quote=True)
                    placeholder = html.escape(str(field.get("placeholder", "")), quote=True)
                    fields_html.append(
                        f'<div class="gen-form-group">'
                        f'<label class="gen-form-label">{f_label}</label>'
                        f'<input type="text" class="gen-form-input" data-field-name="{f_name}" '
                        f'value="{val_attr}" placeholder="{placeholder}"{disabled_attr}>'
                        f'</div>'
                    )

            btn_text = (
                "✅ انتخاب‌ها ثبت و ارسال شد"
                if is_submitted
                else html.escape(str(form_obj.get("submit_label", "ثبت و طراحی پروژه")))
            )
            js_form_id = html.escape(json.dumps(form_id, ensure_ascii=False), quote=True)
            parts.append(
                f'<div class="gen-form-card"{submitted_attr}>'
                f'<div class="gen-form-title">{form_title}</div>'
                f'{"".join(fields_html)}'
                f'<button type="button" class="gen-form-submit"{disabled_attr} '
                f'onclick="onInteractiveFormSubmit({idx}, {js_form_id}, this)">{btn_text}</button>'
                f'</div>'
            )

    # ۵. دکمه‌های پیشنهاد هوشمند کپسولی (Action Chips)
    if include_chips:
        chips = ui_data.get("chips", [])
        if chips and isinstance(chips, list):
            chips_html = []
            for chip in chips:
                if isinstance(chip, dict):
                    c_label = str(chip.get("label", chip.get("text", "")))
                    c_prompt = str(chip.get("prompt", c_label))
                else:
                    c_label = str(chip)
                    c_prompt = c_label

                if not c_label:
                    continue

                js_label = html.escape(json.dumps(c_label, ensure_ascii=False), quote=True)
                js_prompt = html.escape(json.dumps(c_prompt, ensure_ascii=False), quote=True)
                chips_html.append(
                    f'<a class="action-chip gen-chip" onclick="onActionChipClick({idx}, {js_label}, {js_prompt})">'
                    f'<span>✨</span><span>{html.escape(c_label)}</span>'
                    f'</a>'
                )
            if chips_html:
                parts.append(f'<div class="gen-chips-container">{"".join(chips_html)}</div>')

    if not parts:
        return ""
    return f'<div class="gen-ui-wrapper">{"".join(parts)}</div>'


def extract_and_render_message_content(msg: dict, idx: int, include_chips: bool = True) -> str:
    """تفکیک تگ‌های رابط تعاملی و تحلیلی از متن اصلی پیام و تبدیل آن‌ها به HTML تعاملی."""
    raw_content = str(msg.get("content", "") or "")

    if msg.get("role") == "user":
        display_user_text = strip_attached_file_tags_for_display(raw_content)
        try:
            return markdown.markdown(
                display_user_text,
                extensions=["fenced_code", "tables", "nl2br", "sane_lists"],
            )
        except Exception:
            return f"<p>{html.escape(display_user_text)}</p>"

    saved_ui_data = msg.get("ui_data", {})
    if not isinstance(saved_ui_data, dict):
        saved_ui_data = {}

    clean_markdown, newly_extracted_ui = parse_all_interactive_blocks(raw_content)

    ui_data = dict(newly_extracted_ui)
    for k, v in saved_ui_data.items():
        if v:
            ui_data[k] = v

    try:
        parsed_html = markdown.markdown(
            clean_markdown,
            extensions=["fenced_code", "tables", "nl2br", "sane_lists"],
        )
    except Exception:
        parsed_html = f"<p>{html.escape(clean_markdown)}</p>"

    ui_state = msg.get("ui_state", {})
    gen_ui_html = build_generative_ui_html(idx, ui_data, ui_state, include_chips=include_chips)
    return parsed_html + gen_ui_html


# ===================================================================
# ۴. سازنده‌های سطح بالا برای رندر کل گفتگو، خروجی PDF/MD و API
# ===================================================================

def build_transcript_payload(
    messages_list: List[Dict[str, Any]],
    is_loading: bool = False,
    animate_last: bool = False,
) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """
    تبدیل فهرست پیام‌های گفتگوی فعال به `(html_parts, user_messages_meta)` برای `initChat`:
    - شناسه یکتای عددی پایدار (`id`) روی تمام پیام‌ها تضمین می‌شود.
    - متن خام پیام‌های کاربر در `user_messages_meta` ذخیره می‌شود تا ویرایش درون‌خطی بدون افت کاراکتر باشد.
    """
    max_seen_id = 0
    for m in messages_list:
        if isinstance(m, dict):
            raw_mid = m.get("id")
            if isinstance(raw_mid, int) and not isinstance(raw_mid, bool) and raw_mid > max_seen_id:
                max_seen_id = raw_mid

    html_parts: List[str] = []
    user_messages_meta: Dict[str, Dict[str, Any]] = {}

    for idx, msg in enumerate(messages_list):
        raw_mid = msg.get("id")
        if isinstance(raw_mid, int) and not isinstance(raw_mid, bool) and raw_mid > 0:
            msg_id = raw_mid
        else:
            max_seen_id += 1
            msg_id = max_seen_id
            msg["id"] = msg_id

        rendered_body = extract_and_render_message_content(msg, idx, include_chips=True)

        if msg.get("role") == "user":
            raw_full_content = str(msg.get("content", "") or "")
            raw_editable_text = strip_attached_file_tags_for_display(raw_full_content)
            has_attachment = bool(msg.get("attachments")) or ("<attached_file" in raw_full_content.lower())
            user_messages_meta[str(msg_id)] = {
                "rawText": raw_editable_text,
                "hasAttachment": has_attachment,
            }

            attachments_html = build_in_chat_attachments_html(msg.get("attachments", []))
            edit_btn_html = (
                f'<div class="user-msg-actions">'
                f'<button type="button" class="user-edit-btn" title="ویرایش پیام" aria-label="ویرایش پیام" '
                f'onclick="startUserMessageEdit(event, {msg_id})">'
                f'<svg viewBox="0 0 24 24">'
                f'<path d="M12 20h9"></path>'
                f'<path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path>'
                f'</svg>'
                f'</button>'
                f'</div>'
            )
            html_parts.append(
                f'<div class="user-msg-container" data-idx="{idx}" data-msg-id="{msg_id}">'
                f'{attachments_html}'
                f'<div class="user-msg-row">'
                f'<div class="user-msg-bubble">{rendered_body}</div>'
                f'{edit_btn_html}'
                f'</div>'
                f'</div>'
            )
        else:
            is_last_ai = animate_last and idx == len(messages_list) - 1
            msg_class = "ai-msg-content animate-msg" if is_last_ai else "ai-msg-content"

            variants_html = ""
            if "variants" in msg and isinstance(msg["variants"], list) and len(msg["variants"]) > 1:
                total = len(msg["variants"])
                curr = msg.get("current_variant_idx", 0) + 1
                prev_disabled = "pointer-events: none; opacity: 0.3;" if curr <= 1 else ""
                next_disabled = "pointer-events: none; opacity: 0.3;" if curr >= total else ""
                variants_html = f'''
                <div class="variant-controls" style="margin-right: auto; display: flex; align-items: center; gap: 8px; direction: ltr;">
                    <a href="http://app.action/prev_var/{idx}" class="var-btn" style="{prev_disabled}">❮</a>
                    <span class="var-text">{curr} / {total}</span>
                    <a href="http://app.action/next_var/{idx}" class="var-btn" style="{next_disabled}">❯</a>
                </div>
                '''

            docs_html = build_docs_html(msg.get("docs", []), idx)
            html_parts.append(
                f'<div class="ai-msg-container" data-idx="{idx}" data-msg-id="{msg_id}">'
                f'<div class="{msg_class}">{rendered_body}'
                f'<div id="skeleton-placeholder-{idx}"></div>'
                f'{docs_html}</div>'
                f'<div class="actions">'
                f'<a href="http://app.action/copy/{idx}"><div class="action-icon icon-copy"></div> کپی متن</a>'
                f'<a href="http://app.action/regen/{idx}"><div class="action-icon icon-regen"></div> پردازش مجدد</a>'
                f'<a href="http://app.action/pdf/{idx}"><div class="action-icon icon-pdf"></div> دانلود PDF</a>'
                f'<a href="http://app.action/markdown/{idx}" class="md-export-btn" '
                f'title="ذخیره پیام به فرمت Markdown (.md)" '
                f'onclick="onExportMarkdownClick(event, {idx})">'
                f'<div class="action-icon icon-md"></div> دانلود MD</a>'
                f'<a href="http://app.action/branch/{idx}"><div class="action-icon icon-branch"></div> شاخه جدید</a>'
                f'{variants_html}'
                f'</div></div>'
            )

    if is_loading:
        html_parts.append(
            '<div class="ai-msg-container">'
            '<div class="typing-indicator"><span></span><span></span><span></span></div>'
            '</div>'
        )

    return html_parts, user_messages_meta


def build_pdf_export_content(msg_data: Dict[str, Any], idx: int) -> str:
    """آماده‌سازی متن تمیز به همراه کارت‌های تحلیلی، چک‌لیست و مستندات برای خروجی PDF (بدون Action Chips)."""
    raw_content = str(msg_data.get("content", "") or "")
    saved_ui_data = msg_data.get("ui_data", {})
    clean_content, extracted_ui = parse_all_interactive_blocks(raw_content)

    ui_data = dict(extracted_ui)
    if isinstance(saved_ui_data, dict):
        for k, v in saved_ui_data.items():
            if v:
                ui_data[k] = v

    export_content = clean_content
    gen_ui_pdf_html = build_generative_ui_html(idx, ui_data, msg_data.get("ui_state", {}), include_chips=False)
    if gen_ui_pdf_html:
        export_content += f"\n\n{gen_ui_pdf_html}"

    if "docs" in msg_data and msg_data["docs"]:
        docs_html = build_docs_html(msg_data["docs"])
        export_content += f"\n\n{docs_html}"

    return export_content


def build_message_export_payload(
    current_chat: Optional[Dict[str, Any]],
    idx: int,
    db_ui_state: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """استخراج کامل داده‌های یک پیام، متادیتای گفتگو و وضعیت دقیق تیک چک‌لیست برای خروجی Markdown."""
    if not isinstance(current_chat, dict):
        return None
    messages = current_chat.get("messages", [])
    if idx < 0 or idx >= len(messages):
        return None

    msg_data = messages[idx]
    if not isinstance(msg_data, dict):
        return None

    chat_id = str(current_chat.get("id", "") or "")
    raw_content = str(msg_data.get("content", "") or "")

    _, extracted_ui = parse_all_interactive_blocks(raw_content)
    ui_data = dict(extracted_ui)
    saved_ui_data = msg_data.get("ui_data", {})
    if isinstance(saved_ui_data, dict):
        for k, v in saved_ui_data.items():
            if v:
                ui_data[k] = v

    ui_state = dict(msg_data.get("ui_state", {})) if isinstance(msg_data.get("ui_state"), dict) else {}
    if isinstance(db_ui_state, dict) and db_ui_state:
        ui_state.update(db_ui_state)

    checklist_items: List[Dict[str, Any]] = []
    raw_checklist = ui_data.get("checklist", [])
    if isinstance(raw_checklist, list) and raw_checklist:
        has_state_key = "checked_tasks" in ui_state and isinstance(ui_state.get("checked_tasks"), list)
        checked_ids = set(str(cid) for cid in ui_state.get("checked_tasks", [])) if has_state_key else set()
        for t_i, task in enumerate(raw_checklist):
            if isinstance(task, dict):
                task_id = str(task.get("id", f"task_{t_i}"))
                task_title = str(task.get("title") or task.get("text") or "").strip()
                default_checked = bool(task.get("checked", False))
            else:
                task_id = f"task_{t_i}"
                task_title = str(task or "").strip()
                default_checked = False

            if not task_title:
                continue
            is_checked = (task_id in checked_ids) if has_state_key else default_checked
            checklist_items.append({
                "id": task_id,
                "title": task_title,
                "checked": is_checked,
            })

    return {
        "chat_id": chat_id,
        "msg_idx": int(idx),
        "raw_content": raw_content,
        "title": str(current_chat.get("title") or "گفتگوی CCR"),
        "language": str(current_chat.get("language") or ""),
        "model": str(current_chat.get("model") or ""),
        "ui_data": ui_data,
        "ui_state": ui_state,
        "docs": list(msg_data.get("docs", [])) if isinstance(msg_data.get("docs"), list) else [],
        "checklist_items": checklist_items,
    }


def build_api_messages_payload(
    target_chat: Dict[str, Any],
    custom_messages: Optional[List[Dict[str, Any]]],
    session_multimodal_cache: Dict[Tuple[str, int], List[str]],
) -> List[Dict[str, Any]]:
    """ساخت آرایه پیام‌های استاندارد (شامل پرامپت سیستم و تصاویر چندوجهی) برای ارسال به API مدل."""
    chat_id = str(target_chat.get("id", "") or "")
    system_prompt = SYSTEM_PROMPTS.get(target_chat.get("language", "Python"), SYSTEM_PROMPTS["Python"])
    api_messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]

    msgs_to_send = custom_messages if custom_messages is not None else target_chat.get("messages", [])
    for m_idx, m in enumerate(msgs_to_send):
        role = m.get("role", "user")
        raw_content = m.get("content", "")

        if role == "user":
            img_urls = session_multimodal_cache.get((chat_id, m_idx), [])
            if not img_urls and isinstance(m.get("attachments"), list):
                img_urls = [
                    att.get("thumbnail")
                    for att in m["attachments"]
                    if isinstance(att, dict) and att.get("category") == "image" and att.get("thumbnail")
                ]
            payload_content = build_multimodal_message_content(raw_content, img_urls)
            msg_entry: Dict[str, Any] = {"role": "user", "content": payload_content}
            if isinstance(m.get("attachments"), list) and m["attachments"]:
                msg_entry["attachments"] = m["attachments"]
            api_messages.append(msg_entry)
        else:
            api_messages.append({"role": role, "content": raw_content})

    return api_messages


__all__ = [
    "safe_parse_json_block",
    "parse_all_interactive_blocks",
    "build_in_chat_attachments_html",
    "build_docs_html",
    "get_file_extension_badge",
    "build_architecture_tree_html",
    "build_benchmark_chart_html",
    "build_radar_chart_html",
    "build_tradeoff_matrix_html",
    "build_code_scorecard_html",
    "build_generative_ui_html",
    "extract_and_render_message_content",
    "build_transcript_payload",
    "build_pdf_export_content",
    "build_message_export_payload",
    "build_api_messages_payload",
]