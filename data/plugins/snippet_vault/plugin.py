"""
افزونه رسمی «بانک پرامپت‌ها و قطعه کدها» (snippet_vault) برای اتاق فرمان برنامه‌نویسی (CCR)

این فایل شامل کل منطق و رابط کاربری افزونه بدون نیاز به هیچ کتابخانه خارجی اضافی است:
۱. مدل داده و لایه ذخیره‌سازی پایدار و ایزوله از طریق PluginContext (جدول plugin_settings در SQLite).
۲. داده‌های نمونه اولیه (Starter Seed) تنها در اولین اجرای افزونه.
۳. رابط کاربری واکنش‌گرا و دوصفحه‌ای (QStackedWidget) شامل نمای مرور/جستجو (ListPage) و نمای ویرایشگر (EditorPage).
۴. هماهنگی کامل با تم تاریک/روشن و رنگ تاکیدی CCR، جهت راست‌به‌چپ (RTL) و حذف قطعی اسکرول افقی.
۵. منطق درج هوشمند در کادر گفتگو (بسته‌بندی خودکار بلوک کد مارک‌داون)، کپی به کلیپ‌بورد و کلاس SnippetVaultPlugin.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

# اولویت با PySide6 (موتور رابط کاربری رسمی CCR) و پشتیبانی سازگار از PyQt6 در صورت نیاز
try:
    from PySide6.QtCore import Qt, Signal, QTimer
    from PySide6.QtGui import QFont, QFontMetrics
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QStackedWidget,
        QVBoxLayout,
        QWidget,
    )
except ImportError:  # pragma: no cover
    from PyQt6.QtCore import Qt, pyqtSignal as Signal, QTimer  # type: ignore[no-redef]
    from PyQt6.QtGui import QFont, QFontMetrics  # type: ignore[no-redef]
    from PyQt6.QtWidgets import (  # type: ignore[no-redef]
        QApplication,
        QCheckBox,
        QComboBox,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QStackedWidget,
        QVBoxLayout,
        QWidget,
    )

from core.plugin_api import BasePlugin, PluginContext


# ===================================================================
# ۱. ثابت‌های کلید ذخیره‌سازی، دسته‌بندی‌ها و مقادیر پیش‌فرض تم
# ===================================================================

STORAGE_ITEMS_KEY: str = "vault_items_v1"
STORAGE_SEEDED_KEY: str = "vault_seeded_v1"

TYPE_PROMPT: str = "prompt"
TYPE_CODE: str = "code"

VALID_TYPES: Tuple[str, ...] = (TYPE_PROMPT, TYPE_CODE)

STANDARD_CATEGORIES: Tuple[str, ...] = (
    "پرامپت‌ها",
    "قطعه کدها",
    "دیباگ و ریفکتور",
    "تست و مستندسازی",
    "سایر",
)

ALL_CATEGORIES_LABEL: str = "همه دسته‌ها"
CODE_FENCE: str = "`" * 3

# مقادیر پیش‌فرض ایمن مطابق تم تیره CCR در صورت نبود برخی کلیدها در get_theme_tokens()
DEFAULT_THEME_FALLBACK: Dict[str, str] = {
    "bg": "#18181B",
    "panel": "#232329",
    "border": "#32323C",
    "text": "#F4F4F5",
    "muted": "#A1A1AA",
    "hover": "#2B2B33",
    "accent": "#EC4899",
    "accent_hover": "#F472B6",
    "accent_pressed": "#DB2777",
}


def _utc_now_iso() -> str:
    """تولید برچسب زمانی استاندارد ISO-8601 بدون ریزثانیه برای ثبت و مرتب‌سازی دقیق."""
    return datetime.now().isoformat(timespec="seconds")


def _build_starter_seed_items() -> List[Dict[str, Any]]:
    """ساخت چهار آیتم نمونه کاربردی و مهندسی‌شده برای اولین اجرای افزونه."""
    now_iso = _utc_now_iso()
    return [
        {
            "id": str(uuid.uuid4()),
            "title": "ریفکتور و تحلیل پیچیدگی کد",
            "type": TYPE_PROMPT,
            "category": "دیباگ و ریفکتور",
            "language": "",
            "content": (
                "کد زیر را از نظر خوانایی، ساختار معماری، اصول Clean Code و پیچیدگی زمانی/فضایی بررسی کن؛ "
                "سپس نقاط ضعف کلیدی و پیشنهادهای بهینه‌سازی را به صورت ساختاریافته و مرحله‌به‌مرحله بیان کن:"
            ),
            "is_pinned": True,
            "usage_count": 0,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
        {
            "id": str(uuid.uuid4()),
            "title": "نوشتن تست واحد با pytest",
            "type": TYPE_PROMPT,
            "category": "تست و مستندسازی",
            "language": "",
            "content": (
                "برای ماژول یا تابع زیر سناریوهای تست واحد جامع با pytest طراحی کن. "
                "حتماً حالت‌های عادی (Happy Path)، ورودی‌های مرزی (Edge Cases) و مدیریت خطاها/استثناها را پوشش بده:"
            ),
            "is_pinned": False,
            "usage_count": 0,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
        {
            "id": str(uuid.uuid4()),
            "title": "توضیح خط‌به‌خط ارور و علت ریشه‌ای",
            "type": TYPE_PROMPT,
            "category": "دیباگ و ریفکتور",
            "language": "",
            "content": (
                "پیام خطا و Traceback زیر را خط‌به‌خط تحلیل کن؛ علت ریشه‌ای بروز آن را به زبان ساده توضیح بده "
                "و مسیر دقیق دیباگ و راه‌حل استاندارد جلوگیری از تکرار آن را مشخص کن:"
            ),
            "is_pinned": False,
            "usage_count": 0,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
        {
            "id": str(uuid.uuid4()),
            "title": "الگوی ایمن QThread با مدیریت خطا در پایتون",
            "type": TYPE_CODE,
            "category": "قطعه کدها",
            "language": "python",
            "content": (
                "import traceback\n"
                "from PySide6.QtCore import QThread, Signal\n\n\n"
                "class SafeTaskWorker(QThread):\n"
                "    finished_ok = Signal(object)\n"
                "    failed = Signal(str)\n\n"
                "    def __init__(self, task_fn, *args, parent=None, **kwargs):\n"
                "        super().__init__(parent)\n"
                "        self._task_fn = task_fn\n"
                "        self._args = args\n"
                "        self._kwargs = kwargs\n"
                "        self._cancelled = False\n\n"
                "    def cancel(self):\n"
                "        self._cancelled = True\n\n"
                "    def run(self):\n"
                "        if self._cancelled:\n"
                "            return\n"
                "        try:\n"
                "            result = self._task_fn(*self._args, **self._kwargs)\n"
                "            if not self._cancelled:\n"
                "                self.finished_ok.emit(result)\n"
                "        except Exception:\n"
                "            if not self._cancelled:\n"
                "                self.failed.emit(traceback.format_exc())\n"
            ),
            "is_pinned": True,
            "usage_count": 0,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
    ]


# ===================================================================
# ۲. لایه مدیریت داده و ذخیره‌سازی پایدار (VaultRepository)
# ===================================================================

class VaultRepository:
    """
    لایه دسترسی داده کاملاً ایزوله روی `PluginContext.get_setting` / `set_setting`.
    هیچ فایل جداگانه‌ای روی دیسک نمی‌سازد و در برابر خرابی JSON کاملاً مقاوم است.
    """

    def __init__(self, context: PluginContext) -> None:
        self._context = context

    @staticmethod
    def _normalize_item(raw: Any) -> Optional[Dict[str, Any]]:
        """اعتبارسنجی و نرمال‌سازی ساختار یک آیتم جهت جلوگیری از کرش در برابر داده‌های ناقص."""
        if not isinstance(raw, dict):
            return None

        title = str(raw.get("title", "")).strip()
        content = str(raw.get("content", ""))
        if not title or not content.strip():
            return None

        item_type = str(raw.get("type", TYPE_PROMPT)).strip().lower()
        if item_type not in VALID_TYPES:
            item_type = TYPE_PROMPT

        category = str(raw.get("category", "")).strip()
        if category not in STANDARD_CATEGORIES:
            category = "قطعه کدها" if item_type == TYPE_CODE else "پرامپت‌ها"

        language = str(raw.get("language", "") or "").strip().lower() if item_type == TYPE_CODE else ""
        item_id = str(raw.get("id", "")).strip() or str(uuid.uuid4())

        try:
            usage_count = max(0, int(raw.get("usage_count", 0) or 0))
        except (TypeError, ValueError):
            usage_count = 0

        now_iso = _utc_now_iso()
        created_at = str(raw.get("created_at", "")).strip() or now_iso
        updated_at = str(raw.get("updated_at", "")).strip() or created_at

        return {
            "id": item_id,
            "title": title,
            "type": item_type,
            "category": category,
            "language": language,
            "content": content,
            "is_pinned": bool(raw.get("is_pinned", False)),
            "usage_count": usage_count,
            "created_at": created_at,
            "updated_at": updated_at,
        }

    def ensure_seeded(self) -> None:
        """
        تنها در اولین اجرای افزونه (زمانی که `vault_seeded_v1` برابر `"1"` نباشد)
        چهار آیتم نمونه اولیه را ذخیره و پرچم را روی `"1"` تنظیم می‌کند.
        """
        raw_seeded = self._context.get_setting(STORAGE_SEEDED_KEY, "0")
        is_seeded = str(raw_seeded or "0").strip().lower() in ("1", "true", "yes")
        if is_seeded:
            return

        existing = self.load_items()
        if not existing:
            self.save_items(_build_starter_seed_items())
        self._context.set_setting(STORAGE_SEEDED_KEY, "1")

    def load_items(self) -> List[Dict[str, Any]]:
        """
        بارگذاری ایمن لیست آیتم‌ها از کلید `vault_items_v1`:
        در صورت خرابی JSON یا نوع داده نامعتبر، خطا را با `context.log_error` ثبت کرده
        و لیست خالی برمی‌گرداند تا رابط کاربری بدون کرش ادامه یابد.
        """
        raw_val = self._context.get_setting(STORAGE_ITEMS_KEY, "")
        if raw_val in (None, ""):
            return []

        parsed: Any = raw_val
        if isinstance(raw_val, str):
            stripped = raw_val.strip()
            if not stripped:
                return []
            try:
                parsed = json.loads(stripped)
            except Exception as exc:
                self._context.log_error(f"خرابی داده JSON در {STORAGE_ITEMS_KEY}: {exc}")
                return []

        if not isinstance(parsed, list):
            self._context.log_error(
                f"نوع داده نامعتبر در {STORAGE_ITEMS_KEY} (انتظار list، دریافت {type(parsed).__name__})."
            )
            return []

        items: List[Dict[str, Any]] = []
        for entry in parsed:
            clean_item = self._normalize_item(entry)
            if clean_item is not None:
                items.append(clean_item)
        return items

    def save_items(self, items: List[Dict[str, Any]]) -> bool:
        """ذخیره‌سازی لیست آیتم‌ها به‌صورت رشته JSON استاندارد در جدول `plugin_settings`."""
        normalized: List[Dict[str, Any]] = []
        for entry in items:
            clean_item = self._normalize_item(entry)
            if clean_item is not None:
                normalized.append(clean_item)

        try:
            serialized = json.dumps(normalized, ensure_ascii=False)
            return self._context.set_setting(STORAGE_ITEMS_KEY, serialized)
        except Exception as exc:
            self._context.log_error(f"خطا در ذخیره‌سازی {STORAGE_ITEMS_KEY}: {exc}")
            return False

    def create_item(
        self,
        *,
        title: str,
        item_type: str,
        category: str,
        language: str,
        content: str,
        is_pinned: bool,
    ) -> Dict[str, Any]:
        """ایجاد و ثبت یک آیتم جدید در مخزن."""
        now_iso = _utc_now_iso()
        new_item = self._normalize_item(
            {
                "id": str(uuid.uuid4()),
                "title": title,
                "type": item_type,
                "category": category,
                "language": language,
                "content": content,
                "is_pinned": is_pinned,
                "usage_count": 0,
                "created_at": now_iso,
                "updated_at": now_iso,
            }
        )
        assert new_item is not None
        items = self.load_items()
        items.append(new_item)
        self.save_items(items)
        return new_item

    def update_item(
        self,
        item_id: str,
        *,
        title: str,
        item_type: str,
        category: str,
        language: str,
        content: str,
        is_pinned: bool,
    ) -> Optional[Dict[str, Any]]:
        """ویرایش و ثبت تغییرات یک آیتم موجود بر اساس شناسه."""
        items = self.load_items()
        updated_record: Optional[Dict[str, Any]] = None
        for idx, item in enumerate(items):
            if item["id"] == item_id:
                candidate = self._normalize_item(
                    {
                        "id": item_id,
                        "title": title,
                        "type": item_type,
                        "category": category,
                        "language": language,
                        "content": content,
                        "is_pinned": is_pinned,
                        "usage_count": item.get("usage_count", 0),
                        "created_at": item.get("created_at", _utc_now_iso()),
                        "updated_at": _utc_now_iso(),
                    }
                )
                if candidate is not None:
                    items[idx] = candidate
                    updated_record = candidate
                break

        if updated_record is not None:
            self.save_items(items)
        return updated_record

    def toggle_pin(self, item_id: str) -> Optional[bool]:
        """تغییر وضعیت سنجاق (Pin/Unpin) یک آیتم و ثبت آن در دیتابیس."""
        items = self.load_items()
        new_state: Optional[bool] = None
        for item in items:
            if item["id"] == item_id:
                new_state = not bool(item.get("is_pinned", False))
                item["is_pinned"] = new_state
                item["updated_at"] = _utc_now_iso()
                break
        if new_state is not None:
            self.save_items(items)
        return new_state

    def increment_usage(self, item_id: str) -> int:
        """افزایش شمارنده استفاده (`usage_count`) پس از درج در چت."""
        items = self.load_items()
        new_count = 0
        found = False
        for item in items:
            if item["id"] == item_id:
                new_count = int(item.get("usage_count", 0) or 0) + 1
                item["usage_count"] = new_count
                found = True
                break
        if found:
            self.save_items(items)
        return new_count

    def delete_item(self, item_id: str) -> bool:
        """حذف قطعی یک آیتم از مخزن."""
        items = self.load_items()
        filtered = [it for it in items if it["id"] != item_id]
        if len(filtered) == len(items):
            return False
        return self.save_items(filtered)


# ===================================================================
# ۳. توابع کمکی فرمت‌دهی متن و جلوگیری از سرریز افقی
# ===================================================================

def _resolve_theme_tokens(
    context: PluginContext,
    override_tokens: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """استخراج ایمن کلیدهای رنگی تم فعال از Context با پوشش کامل مقادیر پیش‌فرض."""
    raw = override_tokens if isinstance(override_tokens, dict) else context.get_theme_tokens()
    if not isinstance(raw, dict):
        raw = {}

    resolved: Dict[str, str] = {}
    for key, fallback in DEFAULT_THEME_FALLBACK.items():
        val = raw.get(key)
        resolved[key] = str(val).strip() if isinstance(val, str) and val.strip() else fallback
    return resolved


def _format_text_for_chat_insert(item: Dict[str, Any]) -> str:
    """
    آماده‌سازی هوشمند متن جهت درج در کادر گفتگوی CCR:
    - در حالت `"code"`: اگر متن از قبل با بلوک کد مارک‌داون شروع نشده باشد، در قالب
      ```<language> ... ``` بسته‌بندی می‌شود.
    - در حالت `"prompt"`: متن خام برگردانده می‌شود.
    """
    content = str(item.get("content", ""))
    if item.get("type") == TYPE_CODE:
        stripped = content.lstrip()
        if not stripped.startswith(CODE_FENCE):
            lang = str(item.get("language", "") or "").strip()
            clean_body = content.rstrip("\n")
            return f"{CODE_FENCE}{lang}\n{clean_body}\n{CODE_FENCE}"
    return content


def _make_safe_preview_text(content: str, max_chars: int = 140) -> str:
    """
    ساخت پیش‌نمایش فشرده و تمیز حداکثر ۳ خطی و تا سقف ۱۴۰ کاراکتر.
    برای رشته‌های بسیار طولانی بدون فاصله (مانند لینک‌ها یا توکن‌ها) برش ایمن اعمال می‌شود
    تا عرض کارت هرگز منفجر نشود.
    """
    raw_lines = [ln.strip() for ln in str(content or "").splitlines() if ln.strip()]
    if not raw_lines:
        return ""

    joined = " ".join(raw_lines)
    if len(joined) > max_chars:
        joined = joined[: max_chars - 1].rstrip() + "…"

    # شکستن کلمات/لینک‌های غیرمنقطع بسیار بلند با فاصله بدون عرض تا WordWrap همواره کار کند
    safe_words: List[str] = []
    for word in joined.split(" "):
        if len(word) > 32:
            chunks = [word[i : i + 28] for i in range(0, len(word), 28)]
            safe_words.append("\u200b".join(chunks))
        else:
            safe_words.append(word)
    return " ".join(safe_words)


class _SafeElidingLabel(QLabel):
    """
    برچسب مقاوم در برابر رشته‌های طولانی بدون فاصله:
    متن تک‌خطی یا چندخطی را با `QFontMetrics.elidedText` متناسب با عرض لحظه‌ای محدود می‌کند
    تا هرگز حداقل عرض کارت را بیش از عرض پنل بزرگ نکند.
    """

    def __init__(
        self,
        text: str = "",
        *,
        max_lines: int = 2,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._full_text = str(text or "")
        self._max_lines = max(1, int(max_lines))
        self.setMinimumWidth(0)
        self.setWordWrap(self._max_lines > 1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._apply_elide()

    def set_full_text(self, text: str) -> None:
        self._full_text = str(text or "")
        self._apply_elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        if not self._full_text:
            super().setText("")
            return

        avail_w = max(120, self.width() - 4)
        metrics = QFontMetrics(self.font())

        if self._max_lines == 1:
            elided = metrics.elidedText(self._full_text, Qt.TextElideMode.ElideRight, avail_w)
            super().setText(elided)
            return

        # برای متن‌های چندخطی، اگر یک توکن منفرد بزرگ‌تر از عرض موجود باشد، آن را برش می‌دهیم
        max_total_width = avail_w * self._max_lines
        if metrics.horizontalAdvance(self._full_text) > max_total_width:
            elided = metrics.elidedText(self._full_text, Qt.TextElideMode.ElideRight, max_total_width)
            super().setText(elided)
        else:
            super().setText(self._full_text)


# ===================================================================
# ۴. ویجت کارت هر آیتم در صفحه لیست (SnippetCard)
# ===================================================================

class SnippetCard(QFrame):
    """
    کارت واکنش‌گرا برای نمایش یک پرامپت یا قطعه کد در صفحه لیست:
    - ردیف اول: عنوان بولد، نشانگر نوع/دسته/زبان و دکمه سنجاق (Pin/Unpin).
    - ردیف دوم: پیش‌نمایش کوتاه ۲ تا ۳ خطی بدون سرریز افقی.
    - ردیف سوم: دکمه‌های «درج در چت»، «کپی»، «ویرایش» و «حذف».
    """

    insert_requested = Signal(str)
    copy_requested = Signal(str)
    edit_requested = Signal(str)
    delete_requested = Signal(str)
    pin_toggled = Signal(str)

    def __init__(
        self,
        item: Dict[str, Any],
        tokens: Dict[str, str],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self.item_id: str = str(item["id"])
        self._tokens = tokens

        self.setObjectName("vaultCard")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        self._build_ui()
        self.apply_theme(tokens)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(11, 10, 11, 10)
        root.setSpacing(7)

        # ۱. ردیف اول: عنوان + دکمه سنجاق
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self.title_label = _SafeElidingLabel(self.item["title"], max_lines=2)
        self.title_label.setObjectName("vaultCardTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.title_label.setToolTip(self.item["title"])

        is_pinned = bool(self.item.get("is_pinned", False))
        self.btn_pin = QPushButton("📌")
        self.btn_pin.setObjectName("vaultPinBtn")
        self.btn_pin.setCheckable(True)
        self.btn_pin.setChecked(is_pinned)
        self.btn_pin.setFixedSize(26, 26)
        self.btn_pin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pin.setToolTip("برداشتن سنجاق" if is_pinned else "سنجاق کردن در بالای لیست")
        self.btn_pin.clicked.connect(lambda: self.pin_toggled.emit(self.item_id))

        top_row.addWidget(self.title_label, stretch=1)
        top_row.addWidget(self.btn_pin, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(top_row)

        # ۱.۵. ردیف برچسب‌ها (Badge نوع، دسته‌بندی، زبان کد و تعداد استفاده)
        badges_row = QHBoxLayout()
        badges_row.setContentsMargins(0, 0, 0, 0)
        badges_row.setSpacing(5)

        is_code = self.item.get("type") == TYPE_CODE
        type_text = "قطعه کد" if is_code else "پرامپت"
        self.type_badge = QLabel(type_text)
        self.type_badge.setObjectName("vaultTypeBadgeCode" if is_code else "vaultTypeBadgePrompt")
        self.type_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        badges_row.addWidget(self.type_badge)

        self.cat_badge = QLabel(str(self.item.get("category", "سایر")))
        self.cat_badge.setObjectName("vaultMetaBadge")
        self.cat_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        badges_row.addWidget(self.cat_badge)

        lang_str = str(self.item.get("language", "") or "").strip()
        self.lang_badge: Optional[QLabel] = None
        if is_code and lang_str:
            self.lang_badge = QLabel(lang_str)
            self.lang_badge.setObjectName("vaultLangBadge")
            self.lang_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            badges_row.addWidget(self.lang_badge)

        badges_row.addStretch(1)

        usage_count = int(self.item.get("usage_count", 0) or 0)
        if usage_count > 0:
            self.usage_label = QLabel(f"استفاده: {usage_count}")
            self.usage_label.setObjectName("vaultUsageLabel")
            badges_row.addWidget(self.usage_label)

        root.addLayout(badges_row)

        # ۲. ردیف دوم: پیش‌نمایش کوتاه ۲ تا ۳ خطی از محتوا
        preview_text = _make_safe_preview_text(self.item.get("content", ""), max_chars=140)
        self.preview_label = _SafeElidingLabel(preview_text, max_lines=3)
        self.preview_label.setObjectName("vaultCardPreview")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        if is_code:
            mono = QFont("Consolas")
            mono.setStyleHint(QFont.StyleHint.Monospace)
            mono.setPointSize(9)
            self.preview_label.setFont(mono)
        root.addWidget(self.preview_label)

        # ۳. ردیف سوم: نوار دکمه‌های عملیات (درج در چت، کپی، ویرایش، حذف)
        actions_row = QHBoxLayout()
        actions_row.setContentsMargins(0, 2, 0, 0)
        actions_row.setSpacing(5)

        self.btn_insert = QPushButton("درج در چت")
        self.btn_insert.setObjectName("vaultPrimaryBtn")
        self.btn_insert.setMinimumWidth(0)
        self.btn_insert.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_insert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_insert.setToolTip("درج فوری در کادر ورودی گفتگوی فعال")
        self.btn_insert.clicked.connect(lambda: self.insert_requested.emit(self.item_id))

        self.btn_copy = QPushButton("کپی")
        self.btn_copy.setObjectName("vaultSecondaryBtn")
        self.btn_copy.setMinimumWidth(0)
        self.btn_copy.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.setToolTip("کپی متن در کلیپ‌بورد")
        self.btn_copy.clicked.connect(lambda: self.copy_requested.emit(self.item_id))

        self.btn_edit = QPushButton("ویرایش")
        self.btn_edit.setObjectName("vaultSecondaryBtn")
        self.btn_edit.setMinimumWidth(0)
        self.btn_edit.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.setToolTip("ویرایش این مورد")
        self.btn_edit.clicked.connect(lambda: self.edit_requested.emit(self.item_id))

        self.btn_delete = QPushButton("حذف")
        self.btn_delete.setObjectName("vaultDangerBtn")
        self.btn_delete.setMinimumWidth(0)
        self.btn_delete.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setToolTip("حذف این مورد از بانک")
        self.btn_delete.clicked.connect(lambda: self.delete_requested.emit(self.item_id))

        actions_row.addWidget(self.btn_insert, stretch=2)
        actions_row.addWidget(self.btn_copy, stretch=1)
        actions_row.addWidget(self.btn_edit, stretch=1)
        actions_row.addWidget(self.btn_delete, stretch=1)
        root.addLayout(actions_row)

    def apply_theme(self, tokens: Dict[str, str]) -> None:
        self._tokens = tokens
        is_pinned = bool(self.item.get("is_pinned", False))
        card_border = tokens["accent"] if is_pinned else tokens["border"]

        self.setStyleSheet(f"""
            QFrame#vaultCard {{
                background-color: {tokens['panel']};
                border: 1px solid {card_border};
                border-radius: 10px;
            }}
            QLabel#vaultCardTitle {{
                color: {tokens['text']};
                font-size: 12.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#vaultCardPreview {{
                color: {tokens['muted']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
            QLabel#vaultUsageLabel {{
                color: {tokens['muted']};
                font-size: 10px;
                background: transparent;
                border: none;
            }}
            QLabel#vaultTypeBadgePrompt {{
                background-color: rgba(59, 130, 246, 0.16);
                color: #60A5FA;
                border: 1px solid rgba(59, 130, 246, 0.40);
                border-radius: 7px;
                padding: 1px 7px;
                font-size: 10px;
                font-weight: bold;
            }}
            QLabel#vaultTypeBadgeCode {{
                background-color: rgba(16, 185, 129, 0.16);
                color: #34D399;
                border: 1px solid rgba(16, 185, 129, 0.40);
                border-radius: 7px;
                padding: 1px 7px;
                font-size: 10px;
                font-weight: bold;
            }}
            QLabel#vaultMetaBadge {{
                background-color: rgba(148, 163, 184, 0.12);
                color: {tokens['muted']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 1px 7px;
                font-size: 10px;
            }}
            QLabel#vaultLangBadge {{
                background-color: rgba(245, 158, 11, 0.16);
                color: #FBBF24;
                border: 1px solid rgba(245, 158, 11, 0.38);
                border-radius: 7px;
                padding: 1px 7px;
                font-size: 10px;
                font-weight: bold;
            }}
            QPushButton#vaultPinBtn {{
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 6px;
                font-size: 12px;
                padding: 0px;
                opacity: 0.65;
            }}
            QPushButton#vaultPinBtn:hover {{
                background-color: {tokens['hover']};
                border: 1px solid {tokens['border']};
            }}
            QPushButton#vaultPinBtn:checked {{
                background-color: rgba(236, 72, 153, 0.18);
                border: 1px solid {tokens['accent']};
            }}
            QPushButton#vaultPrimaryBtn {{
                background-color: {tokens['accent']};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 5px 8px;
                font-size: 11px;
                font-weight: bold;
            }}
            QPushButton#vaultPrimaryBtn:hover {{
                background-color: {tokens['accent_hover']};
            }}
            QPushButton#vaultPrimaryBtn:pressed {{
                background-color: {tokens['accent_pressed']};
            }}
            QPushButton#vaultSecondaryBtn {{
                background-color: rgba(148, 163, 184, 0.12);
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                border-radius: 6px;
                padding: 5px 6px;
                font-size: 11px;
            }}
            QPushButton#vaultSecondaryBtn:hover {{
                background-color: {tokens['hover']};
                border: 1px solid {tokens['accent']};
            }}
            QPushButton#vaultDangerBtn {{
                background-color: rgba(239, 68, 68, 0.12);
                color: #EF4444;
                border: 1px solid rgba(239, 68, 68, 0.35);
                border-radius: 6px;
                padding: 5px 6px;
                font-size: 11px;
                font-weight: bold;
            }}
            QPushButton#vaultDangerBtn:hover {{
                background-color: #EF4444;
                color: #FFFFFF;
                border: 1px solid #EF4444;
            }}
        """)


# ===================================================================
# ۵. ویجت اصلی دوصفحه‌ای افزونه (SnippetVaultWidget)
# ===================================================================

class SnippetVaultWidget(QWidget):
    """
    ویجت اصلی افزونه «بانک پرامپت‌ها و قطعه کدها» مبتنی بر `QStackedWidget`:
    - صفحه ۰ (`ListPage`): جستجوی زنده، فیلتر دسته‌بندی، فیلتر سنجاق‌شده‌ها و لیست کارت‌ها.
    - صفحه ۱ (`EditorPage`): فرم ایجاد و ویرایش آیتم همراه با اعتبارسنجی درون‌فرمی.
    """

    PAGE_LIST = 0
    PAGE_EDITOR = 1

    def __init__(self, context: PluginContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.context = context
        self.repo = VaultRepository(context)
        self._tokens: Dict[str, str] = _resolve_theme_tokens(context)

        self._items: List[Dict[str, Any]] = []
        self._cards: List[SnippetCard] = []
        self._editing_item_id: Optional[str] = None

        self.setObjectName("snippetVaultRoot")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._build_ui()
        self._apply_theme()
        self.reload_items()

    # ---------------------------------------------------------------
    # ساخت ساختار دوصفحه‌ای (ListPage + EditorPage)
    # ---------------------------------------------------------------

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.setMinimumWidth(0)
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.list_page = self._build_list_page()
        self.editor_page = self._build_editor_page()

        self.stack.addWidget(self.list_page)    # Index 0
        self.stack.addWidget(self.editor_page)  # Index 1
        outer.addWidget(self.stack)

    def _build_list_page(self) -> QWidget:
        page = QWidget()
        page.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        page.setMinimumWidth(0)
        page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 4)
        layout.setSpacing(9)

        # ۱. هدر بالای صفحه لیست
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self.list_title_lbl = QLabel("بانک پرامپت و کد")
        self.list_title_lbl.setObjectName("vaultHeaderTitle")
        self.list_title_lbl.setMinimumWidth(0)
        self.list_title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self.btn_add_new = QPushButton("+ افزودن جدید")
        self.btn_add_new.setObjectName("vaultAddBtn")
        self.btn_add_new.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_new.setMinimumWidth(0)
        self.btn_add_new.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.btn_add_new.clicked.connect(self._open_create_editor)

        header_row.addWidget(self.list_title_lbl, stretch=1)
        header_row.addWidget(self.btn_add_new)
        layout.addLayout(header_row)

        # ۲. فیلد جستجوی زنده با دکمه پاک‌سازی
        self.search_input = QLineEdit()
        self.search_input.setObjectName("vaultInput")
        self.search_input.setPlaceholderText("جستجو در عنوان، متن یا زبان...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(0)
        self.search_input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.search_input.textChanged.connect(self._render_filtered_cards)
        layout.addWidget(self.search_input)

        # ۳. نوار فیلتر دسته‌بندی + دکمه دوحالته فقط سنجاق‌شده‌ها
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(6)

        self.category_filter_combo = QComboBox()
        self.category_filter_combo.setObjectName("vaultCombo")
        self.category_filter_combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.category_filter_combo.setMinimumWidth(0)
        self.category_filter_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.category_filter_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.category_filter_combo.addItem(ALL_CATEGORIES_LABEL)
        self.category_filter_combo.addItems(list(STANDARD_CATEGORIES))
        self.category_filter_combo.currentTextChanged.connect(self._render_filtered_cards)

        self.btn_pinned_only = QPushButton("📌 سنجاق‌شده")
        self.btn_pinned_only.setObjectName("vaultFilterToggle")
        self.btn_pinned_only.setCheckable(True)
        self.btn_pinned_only.setMinimumWidth(0)
        self.btn_pinned_only.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.btn_pinned_only.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pinned_only.setToolTip("نمایش فقط موارد سنجاق‌شده")
        self.btn_pinned_only.toggled.connect(self._render_filtered_cards)

        filter_row.addWidget(self.category_filter_combo, stretch=1)
        filter_row.addWidget(self.btn_pinned_only)
        layout.addLayout(filter_row)

        # برچسب شمارش نتایج
        self.count_label = QLabel("")
        self.count_label.setObjectName("vaultSubtleLabel")
        self.count_label.setMinimumWidth(0)
        layout.addWidget(self.count_label)

        # ۴. ناحیه اسکرول عمودی کارت‌ها (بدون اسکرول افقی قطعی)
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_scroll.setStyleSheet("background: transparent;")

        self.cards_host = QWidget()
        self.cards_host.setMinimumWidth(0)
        self.cards_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.cards_host.setStyleSheet("background: transparent;")

        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(4, 2, 2, 8)
        self.cards_layout.setSpacing(8)

        # ویجت حالت خالی (Empty State)
        self.empty_frame = QFrame()
        self.empty_frame.setObjectName("vaultEmptyFrame")
        self.empty_frame.setMinimumWidth(0)
        self.empty_frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        empty_layout = QVBoxLayout(self.empty_frame)
        empty_layout.setContentsMargins(14, 22, 14, 22)
        empty_layout.setSpacing(8)

        empty_icon = QLabel("🔖")
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon.setStyleSheet("font-size: 26px; background: transparent; border: none;")

        self.empty_title_lbl = QLabel("هیچ موردی یافت نشد")
        self.empty_title_lbl.setObjectName("vaultEmptyTitle")
        self.empty_title_lbl.setWordWrap(True)
        self.empty_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_hint_lbl = QLabel(
            "می‌توانید اولین پرامپت یا قطعه کد پرکاربرد خود را ذخیره کنید تا همیشه با یک کلیک در دسترس باشد."
        )
        self.empty_hint_lbl.setObjectName("vaultEmptyHint")
        self.empty_hint_lbl.setWordWrap(True)
        self.empty_hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_empty_create = QPushButton("+ ساخت اولین مورد")
        self.btn_empty_create.setObjectName("vaultAddBtn")
        self.btn_empty_create.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_empty_create.clicked.connect(self._open_create_editor)

        empty_layout.addWidget(empty_icon)
        empty_layout.addWidget(self.empty_title_lbl)
        empty_layout.addWidget(self.empty_hint_lbl)
        empty_layout.addWidget(self.btn_empty_create, alignment=Qt.AlignmentFlag.AlignCenter)

        self.cards_layout.addWidget(self.empty_frame)
        self.cards_layout.addStretch(1)

        self.list_scroll.setWidget(self.cards_host)
        layout.addWidget(self.list_scroll, stretch=1)
        return page

    def _build_editor_page(self) -> QWidget:
        page = QWidget()
        page.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        page.setMinimumWidth(0)
        page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 4)
        layout.setSpacing(10)

        # ۱. هدر صفحه ویرایشگر
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        self.btn_back_list = QPushButton("← بازگشت به لیست")
        self.btn_back_list.setObjectName("vaultSecondaryBtn")
        self.btn_back_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back_list.clicked.connect(self._return_to_list)

        self.editor_title_lbl = QLabel("افزودن مورد جدید")
        self.editor_title_lbl.setObjectName("vaultHeaderTitle")
        self.editor_title_lbl.setMinimumWidth(0)
        self.editor_title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.editor_title_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        header_row.addWidget(self.editor_title_lbl, stretch=1)
        header_row.addWidget(self.btn_back_list)
        layout.addLayout(header_row)

        # ۲. فرم داخل QScrollArea بدون اسکرول افقی
        editor_scroll = QScrollArea()
        editor_scroll.setWidgetResizable(True)
        editor_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        editor_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        editor_scroll.setFrameShape(QFrame.Shape.NoFrame)
        editor_scroll.setStyleSheet("background: transparent;")

        form_host = QWidget()
        form_host.setMinimumWidth(0)
        form_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        form_host.setStyleSheet("background: transparent;")

        form_layout = QVBoxLayout(form_host)
        form_layout.setContentsMargins(4, 2, 2, 8)
        form_layout.setSpacing(9)

        # عنوان
        lbl_title = QLabel("عنوان *:")
        lbl_title.setObjectName("vaultFieldLabel")
        self.ed_title = QLineEdit()
        self.ed_title.setObjectName("vaultInput")
        self.ed_title.setPlaceholderText("مثلاً: ریفکتور و تحلیل پیچیدگی کد")
        self.ed_title.setMinimumWidth(0)
        self.ed_title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.ed_title.textChanged.connect(self._clear_editor_error)
        form_layout.addWidget(lbl_title)
        form_layout.addWidget(self.ed_title)

        # نوع و دسته‌بندی
        type_cat_row = QHBoxLayout()
        type_cat_row.setContentsMargins(0, 0, 0, 0)
        type_cat_row.setSpacing(8)

        type_col = QVBoxLayout()
        type_col.setSpacing(4)
        lbl_type = QLabel("نوع آیتم:")
        lbl_type.setObjectName("vaultFieldLabel")
        self.ed_type_combo = QComboBox()
        self.ed_type_combo.setObjectName("vaultCombo")
        self.ed_type_combo.setMinimumWidth(0)
        self.ed_type_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.ed_type_combo.addItem("پرامپت آماده", TYPE_PROMPT)
        self.ed_type_combo.addItem("قطعه کد", TYPE_CODE)
        self.ed_type_combo.currentIndexChanged.connect(self._on_editor_type_changed)
        type_col.addWidget(lbl_type)
        type_col.addWidget(self.ed_type_combo)

        cat_col = QVBoxLayout()
        cat_col.setSpacing(4)
        lbl_cat = QLabel("دسته‌بندی:")
        lbl_cat.setObjectName("vaultFieldLabel")
        self.ed_category_combo = QComboBox()
        self.ed_category_combo.setObjectName("vaultCombo")
        self.ed_category_combo.setMinimumWidth(0)
        self.ed_category_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.ed_category_combo.addItems(list(STANDARD_CATEGORIES))
        cat_col.addWidget(lbl_cat)
        cat_col.addWidget(self.ed_category_combo)

        type_cat_row.addLayout(type_col, stretch=1)
        type_cat_row.addLayout(cat_col, stretch=1)
        form_layout.addLayout(type_cat_row)

        # فیلد اختیاری زبان برنامه‌نویسی (فقط در حالت قطعه کد نمایش داده می‌شود)
        self.lang_field_container = QWidget()
        self.lang_field_container.setStyleSheet("background: transparent;")
        lang_col = QVBoxLayout(self.lang_field_container)
        lang_col.setContentsMargins(0, 0, 0, 0)
        lang_col.setSpacing(4)

        lbl_lang = QLabel("زبان برنامه‌نویسی (اختیاری):")
        lbl_lang.setObjectName("vaultFieldLabel")
        self.ed_language = QLineEdit()
        self.ed_language.setObjectName("vaultInput")
        self.ed_language.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.ed_language.setPlaceholderText("python, sql, cpp, javascript, bash")
        self.ed_language.setMinimumWidth(0)
        self.ed_language.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lang_col.addWidget(lbl_lang)
        lang_col.addWidget(self.ed_language)
        form_layout.addWidget(self.lang_field_container)

        # ویرایشگر محتوای اصلی
        lbl_content = QLabel("متن پرامپت یا قطعه کد *:")
        lbl_content.setObjectName("vaultFieldLabel")
        self.ed_content = QPlainTextEdit()
        self.ed_content.setObjectName("vaultTextArea")
        self.ed_content.setMinimumHeight(180)
        self.ed_content.setMinimumWidth(0)
        self.ed_content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.ed_content.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.ed_content.setPlaceholderText("متن کامل پرامپت یا قطعه کد را اینجا بنویسید...")
        self.ed_content.textChanged.connect(self._clear_editor_error)
        form_layout.addWidget(lbl_content)
        form_layout.addWidget(self.ed_content, stretch=1)

        # چک‌باکس سنجاق شدن
        self.ed_pinned_check = QCheckBox("سنجاق شدن در بالای لیست")
        self.ed_pinned_check.setObjectName("vaultCheckBox")
        self.ed_pinned_check.setCursor(Qt.CursorShape.PointingHandCursor)
        form_layout.addWidget(self.ed_pinned_check)

        # برچسب هشدار خطای اعتبارسنجی درون‌فرمی
        self.ed_error_label = QLabel("")
        self.ed_error_label.setObjectName("vaultFormError")
        self.ed_error_label.setWordWrap(True)
        self.ed_error_label.hide()
        form_layout.addWidget(self.ed_error_label)

        editor_scroll.setWidget(form_host)
        layout.addWidget(editor_scroll, stretch=1)

        # ۳. دکمه‌های پایین فرم (ذخیره / انصراف)
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(8)

        self.btn_save = QPushButton("💾 ذخیره")
        self.btn_save.setObjectName("vaultAddBtn")
        self.btn_save.setMinimumWidth(0)
        self.btn_save.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._on_save_clicked)

        self.btn_cancel = QPushButton("انصراف")
        self.btn_cancel.setObjectName("vaultSecondaryBtn")
        self.btn_cancel.setMinimumWidth(0)
        self.btn_cancel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._return_to_list)

        btn_row.addWidget(self.btn_save, stretch=2)
        btn_row.addWidget(self.btn_cancel, stretch=1)
        layout.addLayout(btn_row)

        self._on_editor_type_changed()
        return page

    # ---------------------------------------------------------------
    # بارگذاری، فیلتر، مرتب‌سازی هوشمند و رندر کارت‌ها
    # ---------------------------------------------------------------

    def reload_items(self) -> None:
        """بارگذاری مجدد لیست آیتم‌ها از SQLite و رندر کارت‌ها."""
        self._items = self.repo.load_items()
        self._render_filtered_cards()

    def _get_filtered_sorted_items(self) -> List[Dict[str, Any]]:
        """
        فیلتر زنده بر اساس متن جستجو، دسته‌بندی و سنجاق‌شده‌ها، سپس مرتب‌سازی هوشمند:
        ۱. آیتم‌های `is_pinned = True` همواره در بالای لیست قرار می‌گیرند.
        ۲. درون هر گروه، بر اساس جدیدترین `updated_at` و سپس بیشترین `usage_count`.
        """
        query = self.search_input.text().strip().lower()
        selected_cat = self.category_filter_combo.currentText()
        pinned_only = self.btn_pinned_only.isChecked()

        filtered: List[Dict[str, Any]] = []
        for item in self._items:
            if pinned_only and not item.get("is_pinned", False):
                continue
            if selected_cat != ALL_CATEGORIES_LABEL and item.get("category") != selected_cat:
                continue
            if query:
                haystack = " ".join(
                    [
                        str(item.get("title", "")),
                        str(item.get("content", "")),
                        str(item.get("language", "")),
                        str(item.get("category", "")),
                    ]
                ).lower()
                if query not in haystack:
                    continue
            filtered.append(item)

        filtered.sort(
            key=lambda it: (
                1 if it.get("is_pinned", False) else 0,
                str(it.get("updated_at", "")),
                int(it.get("usage_count", 0) or 0),
            ),
            reverse=True,
        )
        return filtered

    def _render_filtered_cards(self) -> None:
        """بازسازی لیست کارت‌های نمایشی متناسب با فیلتر لحظه‌ای کاربر."""
        for card in self._cards:
            self.cards_layout.removeWidget(card)
            card.deleteLater()
        self._cards.clear()

        visible_items = self._get_filtered_sorted_items()
        total_count = len(self._items)

        if total_count == 0:
            self.count_label.setText("تعداد موارد ذخیره‌شده: ۰")
        elif len(visible_items) == total_count:
            self.count_label.setText(f"تعداد موارد: {total_count}")
        else:
            self.count_label.setText(f"نمایش {len(visible_items)} از {total_count} مورد")

        if not visible_items:
            if total_count == 0:
                self.empty_title_lbl.setText("بانک شما هنوز خالی است")
                self.empty_hint_lbl.setText(
                    "پرامپت‌های تکراری یا قطعه کدهای پرکاربرد خود را ذخیره کنید تا با یک کلیک در گفتگو درج شوند."
                )
            else:
                self.empty_title_lbl.setText("نتیجه‌ای با این فیلتر یافت نشد")
                self.empty_hint_lbl.setText(
                    "عبارت جستجو یا دسته‌بندی را تغییر دهید، یا یک مورد جدید اضافه کنید."
                )
            self.empty_frame.show()
            return

        self.empty_frame.hide()

        insert_pos = 1  # اندیس 0 متعلق به empty_frame است
        for item in visible_items:
            card = SnippetCard(item, self._tokens, parent=self.cards_host)
            card.insert_requested.connect(self._on_insert_to_chat)
            card.copy_requested.connect(self._on_copy_item)
            card.edit_requested.connect(self._open_edit_editor)
            card.delete_requested.connect(self._on_delete_item)
            card.pin_toggled.connect(self._on_toggle_pin)

            self.cards_layout.insertWidget(insert_pos, card)
            insert_pos += 1
            self._cards.append(card)

    # ---------------------------------------------------------------
    # عملیات CRUD، درج در چت و کپی به کلیپ‌بورد
    # ---------------------------------------------------------------

    def _find_item(self, item_id: str) -> Optional[Dict[str, Any]]:
        for item in self._items:
            if item["id"] == item_id:
                return item
        return None

    def _on_insert_to_chat(self, item_id: str) -> None:
        item = self._find_item(item_id)
        if item is None:
            return

        formatted = _format_text_for_chat_insert(item)
        inserted = self.context.insert_chat_input(formatted)
        if inserted:
            self.repo.increment_usage(item_id)
            self.reload_items()
            self.context.notify("در کادر گفتگو درج شد.", "info")
        else:
            self.context.notify("امکان درج در کادر گفتگو وجود نداشت.", "warning")

    def _on_copy_item(self, item_id: str) -> None:
        item = self._find_item(item_id)
        if item is None:
            return

        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(str(item.get("content", "")))
            self.context.notify("در کلیپ‌بورد کپی شد.", "info")

    def _on_toggle_pin(self, item_id: str) -> None:
        new_state = self.repo.toggle_pin(item_id)
        if new_state is not None:
            self.reload_items()

    def _on_delete_item(self, item_id: str) -> None:
        item = self._find_item(item_id)
        if item is None:
            return

        reply = QMessageBox.question(
            self,
            "تایید حذف مورد",
            f"آیا از حذف «{item['title']}» از بانک پرامپت‌ها و قطعه کدها مطمئن هستید؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        if self.repo.delete_item(item_id):
            self.reload_items()
            self.context.notify("مورد با موفقیت حذف شد.", "info")

    # ---------------------------------------------------------------
    # منطق صفحه ویرایشگر (ایجاد و ویرایش)
    # ---------------------------------------------------------------

    def _open_create_editor(self) -> None:
        self._editing_item_id = None
        self.editor_title_lbl.setText("افزودن مورد جدید")
        self.ed_title.clear()
        self.ed_type_combo.setCurrentIndex(0)
        self.ed_category_combo.setCurrentText(STANDARD_CATEGORIES[0])
        self.ed_language.clear()
        self.ed_content.clear()
        self.ed_pinned_check.setChecked(False)
        self._clear_editor_error()
        self._on_editor_type_changed()
        self.stack.setCurrentIndex(self.PAGE_EDITOR)
        self.ed_title.setFocus()

    def _open_edit_editor(self, item_id: str) -> None:
        item = self._find_item(item_id)
        if item is None:
            return

        self._editing_item_id = item_id
        self.editor_title_lbl.setText("ویرایش مورد")
        self.ed_title.setText(str(item.get("title", "")))

        type_idx = self.ed_type_combo.findData(item.get("type", TYPE_PROMPT))
        self.ed_type_combo.setCurrentIndex(type_idx if type_idx >= 0 else 0)

        cat_idx = self.ed_category_combo.findText(str(item.get("category", STANDARD_CATEGORIES[0])))
        self.ed_category_combo.setCurrentIndex(cat_idx if cat_idx >= 0 else 0)

        self.ed_language.setText(str(item.get("language", "") or ""))
        self.ed_content.setPlainText(str(item.get("content", "")))
        self.ed_pinned_check.setChecked(bool(item.get("is_pinned", False)))

        self._clear_editor_error()
        self._on_editor_type_changed()
        self.stack.setCurrentIndex(self.PAGE_EDITOR)
        self.ed_title.setFocus()

    def _on_editor_type_changed(self) -> None:
        """نمایش/مخفی‌سازی فیلد زبان و تغییر فونت ویرایشگر به Monospace در حالت قطعه کد."""
        selected_type = self.ed_type_combo.currentData()
        is_code = selected_type == TYPE_CODE

        self.lang_field_container.setVisible(is_code)

        if is_code:
            mono_font = QFont("Consolas")
            mono_font.setStyleHint(QFont.StyleHint.Monospace)
            mono_font.setPointSize(10)
            self.ed_content.setFont(mono_font)
            self.ed_content.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        else:
            self.ed_content.setFont(self.font())
            self.ed_content.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    def _show_editor_error(self, message: str) -> None:
        self.ed_error_label.setText(f"⚠️ {message}")
        self.ed_error_label.show()

    def _clear_editor_error(self) -> None:
        if self.ed_error_label.isVisible():
            self.ed_error_label.clear()
            self.ed_error_label.hide()

    def _on_save_clicked(self) -> None:
        title = self.ed_title.text().strip()
        raw_content = self.ed_content.toPlainText()
        if not title:
            self._show_editor_error("لطفاً عنوان را وارد کنید (عنوان نمی‌تواند خالی باشد).")
            self.ed_title.setFocus()
            return

        if not raw_content.strip():
            self._show_editor_error("لطفاً متن پرامپت یا قطعه کد را وارد کنید (محتوا نمی‌تواند خالی باشد).")
            self.ed_content.setFocus()
            return

        item_type = str(self.ed_type_combo.currentData() or TYPE_PROMPT)
        category = self.ed_category_combo.currentText() or STANDARD_CATEGORIES[0]
        language = self.ed_language.text().strip().lower() if item_type == TYPE_CODE else ""
        is_pinned = self.ed_pinned_check.isChecked()

        if self._editing_item_id is None:
            self.repo.create_item(
                title=title,
                item_type=item_type,
                category=category,
                language=language,
                content=raw_content,
                is_pinned=is_pinned,
            )
            self.context.notify("مورد جدید با موفقیت ذخیره شد.", "success")
        else:
            self.repo.update_item(
                self._editing_item_id,
                title=title,
                item_type=item_type,
                category=category,
                language=language,
                content=raw_content,
                is_pinned=is_pinned,
            )
            self.context.notify("تغییرات با موفقیت ذخیره شد.", "success")

        self.reload_items()
        self._return_to_list()

    def _return_to_list(self) -> None:
        self._editing_item_id = None
        self._clear_editor_error()
        self.stack.setCurrentIndex(self.PAGE_LIST)

    # ---------------------------------------------------------------
    # هماهنگی زنده با تم تاریک/روشن و رنگ تاکیدی CCR
    # ---------------------------------------------------------------

    def _apply_theme(self, theme_tokens: Optional[Dict[str, Any]] = None) -> None:
        tokens = _resolve_theme_tokens(self.context, theme_tokens)
        self._tokens = tokens

        self.setStyleSheet(f"""
            QWidget#snippetVaultRoot {{
                background-color: transparent;
                color: {tokens['text']};
            }}
            QLabel#vaultHeaderTitle {{
                color: {tokens['text']};
                font-size: 13.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#vaultFieldLabel {{
                color: {tokens['text']};
                font-size: 11.5px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#vaultSubtleLabel {{
                color: {tokens['muted']};
                font-size: 11px;
                background: transparent;
                border: none;
            }}
            QLabel#vaultFormError {{
                color: #EF4444;
                background-color: rgba(239, 68, 68, 0.12);
                border: 1px solid rgba(239, 68, 68, 0.42);
                border-radius: 7px;
                padding: 7px 9px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QLineEdit#vaultInput,
            QPlainTextEdit#vaultTextArea {{
                background-color: {tokens['panel']};
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 6px 8px;
                font-size: 12px;
                selection-background-color: {tokens['accent']};
            }}
            QLineEdit#vaultInput:focus,
            QPlainTextEdit#vaultTextArea:focus {{
                border: 1px solid {tokens['accent']};
            }}
            QComboBox#vaultCombo {{
                background-color: {tokens['panel']};
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 5px 8px;
                font-size: 11.5px;
            }}
            QComboBox#vaultCombo:focus {{
                border: 1px solid {tokens['accent']};
            }}
            QComboBox#vaultCombo QAbstractItemView {{
                background-color: {tokens['panel']};
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                selection-background-color: {tokens['accent']};
                selection-color: #FFFFFF;
            }}
            QPushButton#vaultAddBtn {{
                background-color: {tokens['accent']};
                color: #FFFFFF;
                border: none;
                border-radius: 7px;
                padding: 6px 12px;
                font-size: 11.5px;
                font-weight: bold;
            }}
            QPushButton#vaultAddBtn:hover {{
                background-color: {tokens['accent_hover']};
            }}
            QPushButton#vaultAddBtn:pressed {{
                background-color: {tokens['accent_pressed']};
            }}
            QPushButton#vaultSecondaryBtn {{
                background-color: rgba(148, 163, 184, 0.12);
                color: {tokens['text']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 6px 10px;
                font-size: 11.5px;
            }}
            QPushButton#vaultSecondaryBtn:hover {{
                background-color: {tokens['hover']};
                border: 1px solid {tokens['accent']};
            }}
            QPushButton#vaultFilterToggle {{
                background-color: {tokens['panel']};
                color: {tokens['muted']};
                border: 1px solid {tokens['border']};
                border-radius: 7px;
                padding: 5px 9px;
                font-size: 11px;
            }}
            QPushButton#vaultFilterToggle:hover {{
                border: 1px solid {tokens['accent']};
                color: {tokens['text']};
            }}
            QPushButton#vaultFilterToggle:checked {{
                background-color: rgba(236, 72, 153, 0.18);
                color: {tokens['text']};
                border: 1px solid {tokens['accent']};
                font-weight: bold;
            }}
            QCheckBox#vaultCheckBox {{
                color: {tokens['text']};
                font-size: 12px;
                spacing: 8px;
                background: transparent;
            }}
            QFrame#vaultEmptyFrame {{
                background-color: {tokens['panel']};
                border: 1px dashed {tokens['border']};
                border-radius: 10px;
            }}
            QLabel#vaultEmptyTitle {{
                color: {tokens['text']};
                font-size: 13px;
                font-weight: bold;
                background: transparent;
                border: none;
            }}
            QLabel#vaultEmptyHint {{
                color: {tokens['muted']};
                font-size: 11.5px;
                background: transparent;
                border: none;
            }}
        """)

        for card in self._cards:
            card.apply_theme(tokens)


# ===================================================================
# ۶. کلاس اصلی افزونه و مدیریت چرخه حیات (SnippetVaultPlugin)
# ===================================================================

class SnippetVaultPlugin(BasePlugin):
    """
    کلاس ورودی رسمی افزونه `snippet_vault` مطابق قرارداد `BasePlugin` در CCR.
    """

    def __init__(self) -> None:
        super().__init__()
        self._widget: Optional[SnippetVaultWidget] = None

    def on_load(self, context: PluginContext) -> None:
        """اعتبارسنجی اولیه داده‌ها و تزریق ۴ مورد نمونه در اولین اجرای افزونه."""
        super().on_load(context)
        self._context = context
        repo = VaultRepository(context)
        repo.ensure_seeded()
        # بررسی سلامت بارگذاری اولیه تا در صورت خرابی JSON، لاگ ثبت و سیستم پایدار بماند
        repo.load_items()

    def create_widget(self, context: PluginContext) -> Optional[QWidget]:
        """ساخت و بازگرداندن ویجت پنل کناری افزونه برای نمایش در میزبان کشویی سمت چپ."""
        self._context = context
        self._widget = SnippetVaultWidget(context)
        return self._widget

    def on_theme_changed(self, theme_tokens: Dict[str, Any]) -> None:
        """اعمال لحظه‌ای تغییرات تم تاریک/روشن و رنگ تاکیدی برنامه روی ویجت فعال افزونه."""
        if self._widget is not None:
            try:
                self._widget._apply_theme(theme_tokens)
            except RuntimeError:
                self._widget = None

    def on_unload(self) -> None:
        """پاک‌سازی امن رفرنس‌ها هنگام غیرفعال‌سازی، حذف یا بستن برنامه."""
        self._widget = None
        super().on_unload()