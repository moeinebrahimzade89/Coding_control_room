"""
لایه هسته و منطق برنامه (Core Layer) - معماری لایه‌بندی شده (مسیر: core/plugin_manager.py)

موتور مرکزی مدیریت چرخه حیات، امنیت نصب، ایزولاسیون خطا و توزیع هوک‌های افزونه‌های پایتونی CCR.
این ماژول صرفاً از کتابخانه استاندارد پایتون و کتابخانه‌های موجود پروژه (PySide6 و sqlite3)
استفاده می‌کند و هیچ وابستگی خارجی جدیدی اضافه نمی‌نماید.

مسئولیت‌های کلیدی:
۱. ساختار داده `PluginRecord` جهت نگهداری وضعیت زنده، مانیفست، ماژول، ویجت و آخرین خطای هر افزونه.
۲. نصب امن از فایل `.zip` با دفاع کامل در برابر Zip Slip (تزریق مسیر)، Symlink Attack و Zip Bomb
   (سقف ۱۵ مگابایت استخراج‌شده واقعی و حداکثر ۲۰۰ فایل) و اعتبارسنجی دقیق `manifest.json`.
۳. بارگذاری و تخلیه پویا بدون آلوده کردن `sys.path` با `importlib.util.spec_from_file_location`
   و پاک‌سازی کامل `sys.modules` و ویجت‌های Qt هنگام تخلیه.
۴. پوشش ایزوله‌کننده `safe_call` و قرنطینه خودکار (`quarantine_plugin`) ایمن در برابر چندنخی (Thread-Safe).
۵. رهگیری خطاهای مدیریت‌نشده زمان اجرا (`handle_unhandled_exception`) برای اسلات‌های PySide6.
۶. محافظ حلقه کرش در استارتاپ (`crash_guard_loading_plugin`) جهت جلوگیری از کرش مکرر در اجرای بعدی.
۷. توزیع امن هوک‌های گفتگو (`chat_hook`) و ابزارهای مدل (`ai_tool`) میان افزونه‌های فعال.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import logging
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import traceback
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Type

from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtWidgets import QWidget

from core.plugin_api import (
    BasePlugin,
    CAP_AI_TOOL,
    CAP_CHAT_HOOK,
    CAP_SETTINGS_WIDGET,
    CAP_SIDEBAR_PANEL,
    PluginContext,
    PluginError,
    PluginManifest,
    PluginSecurityError,
    PluginValidationError,
    is_valid_ai_tool_schema,
)
from data import storage

logger = logging.getLogger("ccr.plugins.manager")

# ===================================================================
# ۱. ثابت‌های امنیتی، مسیرها و وضعیت‌های رسمی افزونه
# ===================================================================


def _resolve_project_root() -> Path:
    """تشخیص مسیر پایدار ریشه برنامه در هر دو حالت سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


PROJECT_ROOT: Path = _resolve_project_root()
DEFAULT_PLUGINS_DIR: Path = PROJECT_ROOT / "data" / "plugins"

# محدودیت‌های امنیتی دفاع در برابر Zip Bomb
MAX_ZIP_UNCOMPRESSED_BYTES: int = 15 * 1024 * 1024  # ۱۵ مگابایت
MAX_ZIP_MEMBER_COUNT: int = 200                      # حداکثر ۲۰۰ عضو درون آرشیو
_ZIP_READ_CHUNK_SIZE: int = 64 * 1024                # ۶۴ کیلوبایت برای استخراج جریانی ایمن

# کلید محافظ حلقه کرش در جدول settings دیتابیس SQLite
CRASH_GUARD_SETTING_KEY: str = "crash_guard_loading_plugin"

# وضعیت‌های استاندارد PluginRecord
STATUS_ENABLED: str = "enabled"
STATUS_DISABLED: str = "disabled"
STATUS_ERROR: str = "error"

# پیشوند یکتای نام ماژول افزونه‌ها در sys.modules
PLUGIN_MODULE_PREFIX: str = "ccr_plugin_"

# الگوی تشخیص درایو ویندوزی یا مسیر نامعتبر در نام اعضای ZIP
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")


def _clear_readonly_and_retry(func: Callable[..., Any], path: str, _exc_info: Any = None) -> None:
    """رفع ویژگی ReadOnly روی فایل‌ها/پوشه‌های ویندوز و تلاش مجدد هنگام حذف پوشه افزونه."""
    try:
        mode = stat.S_IRWXU if os.path.isdir(path) else (stat.S_IWRITE | stat.S_IREAD)
        os.chmod(path, mode)
        func(path)
    except OSError:
        pass


def _rmtree_force(target_dir: Path, *, ignore_errors: bool = False) -> None:
    """حذف ایمن پوشه حتی در صورت وجود فایل‌های ReadOnly (سازگار با Python 3.10 تا 3.13+)."""
    if not target_dir.exists():
        return
    try:
        if sys.version_info >= (3, 12):
            shutil.rmtree(target_dir, onexc=_clear_readonly_and_retry)
        else:
            shutil.rmtree(target_dir, onerror=_clear_readonly_and_retry)
    except Exception:
        if not ignore_errors:
            raise


# ===================================================================
# ۲. ساختار داده نگهداری وضعیت هر افزونه (PluginRecord)
# ===================================================================

@dataclass
class PluginRecord:
    """نگهدارنده متادیتا، وضعیت چرخه حیات، نمونه اجرایی و ویجت هر افزونه نصب‌شده."""
    manifest: PluginManifest
    plugin_dir: Path
    status: str = STATUS_DISABLED          # "enabled" | "disabled" | "error"
    enabled: bool = False
    module_name: str = ""
    instance: Optional[BasePlugin] = None
    context: Optional[PluginContext] = None
    widget: Optional[QWidget] = None
    last_error: str = ""
    installed_at: str = ""

    @property
    def plugin_id(self) -> str:
        return self.manifest.id

    @property
    def name(self) -> str:
        return self.manifest.name

    @property
    def is_loaded(self) -> bool:
        return self.instance is not None and self.status == STATUS_ENABLED

    @property
    def icon_path(self) -> Optional[Path]:
        """بازگرداندن مسیر امن فایل آیکون افزونه در صورت تعریف و وجود فیزیکی درون پوشه افزونه."""
        if not self.manifest.icon:
            return None
        try:
            root = self.plugin_dir.resolve()
            candidate = (root / self.manifest.icon).resolve()
            candidate.relative_to(root)
            if candidate.is_file():
                return candidate
        except Exception:
            pass
        return None


# ===================================================================
# ۳. کلاس مرکزی مدیریت افزونه‌ها (PluginManager)
# ===================================================================

class PluginManager(QObject):
    """
    موتور مرکزی مدیریت افزونه‌های پایتونی CCR با ایزولاسیون کامل خطا، قرنطینه خودکار،
    پشتیبانی از نصب/به‌روزرسانی/حذف زنده بدون نیاز به ری‌استارت و محافظت استارتاپ.
    """

    # سیگنال‌های عمومی برای همگام‌سازی رابط کاربری (داک سبز، کشوی سمت چپ و پنل مدیریت افزونه‌ها)
    plugins_changed = Signal()
    plugin_error_occurred = Signal(str, str)  # (plugin_id, error_summary)

    # سیگنال داخلی جهت انتقال ایمن عملیات تخلیه ویجت‌های Qt از تردهای پس‌زمینه به ترد اصلی GUI
    _quarantine_gui_requested = Signal(str, str)

    def __init__(
        self,
        plugins_dir: Optional[Path] = None,
        *,
        get_theme_tokens_cb: Optional[Callable[[], Dict[str, Any]]] = None,
        insert_chat_input_cb: Optional[Callable[[str], None]] = None,
        notify_cb: Optional[Callable[[str, str, str], None]] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)

        self.plugins_dir: Path = Path(plugins_dir).resolve() if plugins_dir else DEFAULT_PLUGINS_DIR.resolve()
        self.plugins_dir.mkdir(parents=True, exist_ok=True)

        # کال‌بک‌های تزریق‌شده از هسته برنامه جهت ساخت PluginContext ایزوله
        self._get_theme_tokens_cb = get_theme_tokens_cb
        self._insert_chat_input_cb = insert_chat_input_cb
        self._notify_cb = notify_cb

        # قفل بازگشتی برای ایمنی دسترسی هم‌زمان بین ترد GUI و ورکرهای شبکه API
        self._lock = threading.RLock()
        self._records: Dict[str, PluginRecord] = {}
        # نگاشت نام ابزار هوش مصنوعی -> شناسه افزونه مالک ابزار
        self._tool_owner_map: Dict[str, str] = {}

        # اتصال سیگنال داخلی برای قرنطینه ایمن در ترد GUI
        self._quarantine_gui_requested.connect(self._finalize_quarantine_on_gui_thread)

    # ---------------------------------------------------------------
    # الف) تنظیم کال‌بک‌های هسته و سازنده PluginContext اختصاصی
    # ---------------------------------------------------------------

    def configure_host_callbacks(
        self,
        *,
        get_theme_tokens_cb: Optional[Callable[[], Dict[str, Any]]] = None,
        insert_chat_input_cb: Optional[Callable[[str], None]] = None,
        notify_cb: Optional[Callable[[str, str, str], None]] = None,
    ) -> None:
        """به‌روزرسانی یا تزریق تاخیری کال‌بک‌های میزبان (مفید هنگام راه‌اندازی مرحله‌ای MainWindow)."""
        if get_theme_tokens_cb is not None:
            self._get_theme_tokens_cb = get_theme_tokens_cb
        if insert_chat_input_cb is not None:
            self._insert_chat_input_cb = insert_chat_input_cb
        if notify_cb is not None:
            self._notify_cb = notify_cb

    def _create_context(self, manifest: PluginManifest, plugin_dir: Path) -> PluginContext:
        """ساخت یک شیء PluginContext کاملاً ایزوله و مقید به فضای نام همین `plugin_id`."""
        return PluginContext(
            plugin_id=manifest.id,
            plugin_dir=plugin_dir,
            manifest=manifest,
            get_setting_cb=self._storage_get_plugin_setting,
            set_setting_cb=self._storage_set_plugin_setting,
            get_theme_tokens_cb=self._get_theme_tokens_cb,
            insert_chat_input_cb=self._insert_chat_input_cb,
            notify_cb=self._notify_cb,
            log_error_cb=self._on_plugin_context_log_error,
        )

    def _on_plugin_context_log_error(self, plugin_id: str, message: str) -> None:
        logger.error("[Plugin:%s] %s", plugin_id, message)

    # ---------------------------------------------------------------
    # ب) لایه انتزاعی سازگار با data/storage.py (با پشتیبان ایمن)
    # ---------------------------------------------------------------

    @staticmethod
    def _storage_get_all_states() -> Dict[str, Dict[str, Any]]:
        """خواندن وضعیت تمام افزونه‌ها از SQLite (سازگار با متدهای جدید storage و پشتیبان تنظیمات)."""
        if hasattr(storage, "get_all_plugin_states"):
            try:
                states = storage.get_all_plugin_states()
                if isinstance(states, dict):
                    return states
            except Exception as exc:
                logger.warning("Failed to read plugins_state table: %s", exc)
        # پشتیبان ایمن در صورت اجرا پیش از به‌روزرسانی data/storage.py
        raw = storage.get_setting("_fallback_plugins_state", "{}")
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    @staticmethod
    def _storage_upsert_state(
        plugin_id: str,
        enabled: bool,
        status: str,
        last_error: str = "",
        installed_at: Optional[str] = None,
    ) -> None:
        db_status = "error" if status == STATUS_ERROR else "ok"
        if hasattr(storage, "upsert_plugin_state"):
            try:
                storage.upsert_plugin_state(
                    plugin_id=plugin_id,
                    enabled=bool(enabled),
                    status=db_status,
                    last_error=str(last_error or ""),
                    installed_at=installed_at,
                )
                return
            except TypeError:
                try:
                    storage.upsert_plugin_state(plugin_id, bool(enabled), db_status, str(last_error or ""))
                    return
                except Exception as exc:
                    logger.warning("Failed to upsert plugin state: %s", exc)
            except Exception as exc:
                logger.warning("Failed to upsert plugin state: %s", exc)

        # پشتیبان ایمن
        states = PluginManager._storage_get_all_states()
        prev = states.get(plugin_id, {})
        states[plugin_id] = {
            "plugin_id": plugin_id,
            "enabled": 1 if enabled else 0,
            "status": db_status,
            "last_error": str(last_error or ""),
            "installed_at": installed_at or prev.get("installed_at") or datetime.now().isoformat(timespec="seconds"),
        }
        storage.set_setting("_fallback_plugins_state", json.dumps(states, ensure_ascii=False))

    @staticmethod
    def _storage_delete_plugin_data(plugin_id: str) -> None:
        if hasattr(storage, "delete_plugin_data"):
            try:
                storage.delete_plugin_data(plugin_id)
                return
            except Exception as exc:
                logger.warning("Failed to delete plugin data from SQLite: %s", exc)

        states = PluginManager._storage_get_all_states()
        if plugin_id in states:
            states.pop(plugin_id, None)
            storage.set_setting("_fallback_plugins_state", json.dumps(states, ensure_ascii=False))

    @staticmethod
    def _storage_get_plugin_setting(plugin_id: str, key: str, default: Any = None) -> Any:
        if hasattr(storage, "get_plugin_setting"):
            try:
                return storage.get_plugin_setting(plugin_id, key, default)
            except Exception as exc:
                logger.warning("Failed to read plugin setting (%s.%s): %s", plugin_id, key, exc)
                return default
        raw = storage.get_setting(f"_plugin_cfg_{plugin_id}_{key}", "")
        if not raw:
            return default
        try:
            return json.loads(raw)
        except Exception:
            return raw

    @staticmethod
    def _storage_set_plugin_setting(plugin_id: str, key: str, value: Any) -> None:
        if hasattr(storage, "set_plugin_setting"):
            try:
                storage.set_plugin_setting(plugin_id, key, value)
                return
            except Exception as exc:
                logger.warning("Failed to save plugin setting (%s.%s): %s", plugin_id, key, exc)
                return
        try:
            serialized = json.dumps(value, ensure_ascii=False)
        except TypeError:
            serialized = json.dumps(str(value), ensure_ascii=False)
        storage.set_setting(f"_plugin_cfg_{plugin_id}_{key}", serialized)

    @staticmethod
    def _storage_get_crash_guard() -> str:
        if hasattr(storage, "get_crash_guard_loading_plugin"):
            try:
                return str(storage.get_crash_guard_loading_plugin() or "").strip()
            except Exception:
                pass
        return str(storage.get_setting(CRASH_GUARD_SETTING_KEY, "") or "").strip()

    @staticmethod
    def _storage_set_crash_guard(plugin_id: str) -> None:
        if hasattr(storage, "set_crash_guard_loading_plugin"):
            try:
                storage.set_crash_guard_loading_plugin(str(plugin_id or "").strip())
                return
            except Exception:
                pass
        storage.set_setting(CRASH_GUARD_SETTING_KEY, str(plugin_id or "").strip())

    # ---------------------------------------------------------------
    # ج) کوئری‌ها و دسترسی خواندنی به لیست افزونه‌ها
    # ---------------------------------------------------------------

    def get_all_plugins(self) -> List[PluginRecord]:
        """بازگرداندن لیست مرتب‌شده تمام افزونه‌های نصب‌شده برای نمایش در UI."""
        with self._lock:
            return sorted(
                self._records.values(),
                key=lambda r: (r.manifest.name.lower(), r.manifest.id),
            )

    def get_plugin(self, plugin_id: str) -> Optional[PluginRecord]:
        with self._lock:
            return self._records.get(plugin_id)

    def get_sidebar_plugins(self) -> List[PluginRecord]:
        """
        بازگرداندن لیست افزونه‌های فعالِ دارای قابلیت `sidebar_panel` که ویجت سالم دارند،
        مرتب‌شده به صورت قطعی برای رندر دکمه‌های داک سبز در نوار سمت چپ.
        """
        with self._lock:
            result = [
                rec
                for rec in self._records.values()
                if rec.status == STATUS_ENABLED
                and rec.enabled
                and rec.instance is not None
                and rec.widget is not None
                and rec.manifest.has_capability(CAP_SIDEBAR_PANEL)
            ]
            return sorted(result, key=lambda r: (r.installed_at or "", r.manifest.name.lower(), r.manifest.id))

    # ---------------------------------------------------------------
    # د) کشف افزونه‌های نصب‌شده و محافظ حلقه کرش در استارتاپ
    # ---------------------------------------------------------------

    def discover_plugins(self) -> List[PluginRecord]:
        """
        پویش پوشه `data/plugins/`، اعتبارسنجی فایل `manifest.json` هر پوشه و همگام‌سازی اولیه
        با جدول `plugins_state` در SQLite (بدون اجرای کد پایتون افزونه‌ها).
        """
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        db_states = self._storage_get_all_states()

        with self._lock:
            discovered_ids = set()

            for child in sorted(self.plugins_dir.iterdir(), key=lambda p: p.name.lower()):
                if not child.is_dir():
                    continue
                if child.name.startswith(".") or child.name == "__pycache__":
                    continue

                manifest_path = child / "manifest.json"
                if not manifest_path.is_file():
                    continue

                try:
                    raw_data = json.loads(manifest_path.read_text(encoding="utf-8"))
                    manifest = PluginManifest.from_dict(raw_data)
                except Exception as exc:
                    logger.warning("Skipping invalid plugin directory '%s': %s", child.name, exc)
                    continue

                pid = manifest.id
                discovered_ids.add(pid)
                db_row = db_states.get(pid, {})

                # اگر قبلاً این رکورد در حافظه است و لود شده، رفرنس زنده آن را حفظ کن
                if pid in self._records:
                    rec = self._records[pid]
                    rec.manifest = manifest
                    rec.plugin_dir = child.resolve()
                    # اگر افزونه هم‌اکنون در حافظه بارگذاری نشده (مثلاً پس از unload_all_plugins در Rollback آپدیت)،
                    # وضعیت enabled/error آن را با حقیقت پایدار SQLite همگام کن
                    if rec.instance is None and pid in db_states:
                        raw_en = db_row.get("enabled", 1)
                        db_en = bool(int(raw_en)) if raw_en is not None else True
                        db_st = str(db_row.get("status", "ok") or "ok").strip().lower()
                        if db_st == STATUS_ERROR:
                            rec.status = STATUS_ERROR
                            rec.enabled = False
                            rec.last_error = str(db_row.get("last_error", "") or "")
                        else:
                            rec.status = STATUS_DISABLED
                            rec.enabled = db_en
                    continue

                raw_enabled = db_row.get("enabled", 1)
                is_enabled = bool(int(raw_enabled)) if raw_enabled is not None else True
                db_status = str(db_row.get("status", "ok") or "ok").strip().lower()
                last_error = str(db_row.get("last_error", "") or "")
                installed_at = str(
                    db_row.get("installed_at") or datetime.now().isoformat(timespec="seconds")
                )

                if db_status == STATUS_ERROR:
                    rec_status = STATUS_ERROR
                    is_enabled = False
                elif is_enabled:
                    rec_status = STATUS_DISABLED  # تا پیش از اتمام موفق load_plugin
                else:
                    rec_status = STATUS_DISABLED

                self._records[pid] = PluginRecord(
                    manifest=manifest,
                    plugin_dir=child.resolve(),
                    status=rec_status,
                    enabled=is_enabled,
                    last_error=last_error,
                    installed_at=installed_at,
                )

                if pid not in db_states:
                    self._storage_upsert_state(
                        pid,
                        enabled=is_enabled,
                        status=rec_status,
                        last_error=last_error,
                        installed_at=installed_at,
                    )

            # حذف رکوردهای بدون پوشه فیزیکی از حافظه (اگر کاربر پوشه‌ای را دستی پاک کرده باشد)
            stale_ids = [pid for pid in list(self._records.keys()) if pid not in discovered_ids]
            for stale_id in stale_ids:
                self._records.pop(stale_id, None)

        return self.get_all_plugins()

    def load_all_enabled_plugins(self) -> None:
        """
        راه‌اندازی افزونه‌های فعال در استارتاپ همراه با محافظ حلقه کرش (Crash-Loop Guard):
        ۱. اگر کلید `crash_guard_loading_plugin` در SQLite از اجرای قبلی باقی مانده باشد،
           یعنی آن افزونه باعث کرش سخت (سطح C یا Qt) شده است؛ بنابراین همان ابتدا قرنطینه
           و از بارگذاری آن صرف‌نظر می‌شود.
        ۲. پیش از لود هر افزونه فعال، شناسه آن در کلید محافظ نوشته و پس از پایان لود پاک می‌شود.
        """
        self.discover_plugins()

        # ۱. بررسی و اعمال محافظ حلقه کرش استارتاپ
        crashed_plugin_id = self._storage_get_crash_guard()
        if crashed_plugin_id:
            self._storage_set_crash_guard("")
            crash_msg = (
                "محافظ کرش استارتاپ (Crash-Loop Guard): این افزونه در اجرای قبلی برنامه "
                "هنگام بارگذاری باعث بسته شدن ناگهانی (کرش سطح پایین C/Qt) شد و به‌صورت خودکار "
                "قرنطینه گردید. پس از بررسی یا به‌روزرسانی افزونه می‌توانید دوباره تلاش کنید."
            )
            logger.error("[Crash-Loop Guard] Quarantining plugin '%s' after hard crash.", crashed_plugin_id)
            with self._lock:
                rec = self._records.get(crashed_plugin_id)
                if rec is not None:
                    rec.status = STATUS_ERROR
                    rec.enabled = False
                    rec.last_error = crash_msg
            self._storage_upsert_state(
                crashed_plugin_id,
                enabled=False,
                status=STATUS_ERROR,
                last_error=crash_msg,
            )
            self.plugin_error_occurred.emit(crashed_plugin_id, crash_msg)

        # ۲. بارگذاری افزونه‌های فعالِ سالم
        candidates = [
            rec.plugin_id
            for rec in self.get_all_plugins()
            if rec.enabled and rec.status != STATUS_ERROR
        ]

        for pid in candidates:
            self._storage_set_crash_guard(pid)
            try:
                self.load_plugin(pid, emit_signal=False)
            finally:
                self._storage_set_crash_guard("")

        self.plugins_changed.emit()

    # ---------------------------------------------------------------
    # هـ) نصب امن از فایل فشرده (.zip) با دفاع Zip Slip و Zip Bomb
    # ---------------------------------------------------------------

    @staticmethod
    def _validate_zip_member_path(raw_name: str) -> List[str]:
        """
        اعتبارسنجی سخت‌گیرانه مسیر یک عضو داخل آرشیو ZIP برای جلوگیری کامل از Zip Slip:
        هرگونه مسیر مطلق، درایو ویندوزی، کاراکتر Null یا بخش `..` باعث پرتاب `PluginSecurityError` می‌شود.
        """
        if not raw_name or "\x00" in raw_name:
            raise PluginSecurityError("آرشیو ZIP حاوی نام فایل نامعتبر یا کاراکتر مخرب است.")

        normalized = raw_name.replace("\\", "/")
        if normalized.startswith("/") or _WINDOWS_DRIVE_RE.match(normalized) or ":" in normalized:
            raise PluginSecurityError(
                f"خطای امنیتی (Zip Slip): مسیر مطلق یا درایو در آرشیو مجاز نیست ({raw_name})."
            )

        parts = [p for p in normalized.split("/") if p not in ("", ".")]
        for part in parts:
            if part == "..":
                raise PluginSecurityError(
                    f"خطای امنیتی (Zip Slip): مسیر بازگشتی '..' در آرشیو شناسایی و مسدود شد ({raw_name})."
                )
        return parts

    @staticmethod
    def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
        """تشخیص لینک‌های نمادین (Symbolic Links) مخرب درون آرشیو ZIP."""
        unix_mode = (info.external_attr >> 16) & 0o170000
        return unix_mode == 0o120000

    @classmethod
    def _inspect_and_extract_zip_safely(cls, zip_path: Path, dest_dir: Path) -> Tuple[Path, PluginManifest]:
        """
        بازبینی امنیتی کامل، استخراج جریانی محافظت‌شده در برابر Zip Bomb و اعتبارسنجی مانیفست:
        خروجی: `(plugin_root_in_temp, validated_manifest)`
        """
        if not zip_path.is_file():
            raise PluginValidationError("فایل انتخاب‌شده یافت نشد.")

        if not zipfile.is_zipfile(zip_path):
            raise PluginValidationError("فایل انتخاب‌شده یک آرشیو فشرده معتبر (.zip) نیست.")

        dest_resolved = dest_dir.resolve()

        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if not infos:
                raise PluginValidationError("آرشیو ZIP انتخاب‌شده خالی است.")

            # حذف پوشه سیستمی __MACOSX از پردازش (در عین حفظ شمارش امنیتی)
            if len(infos) > MAX_ZIP_MEMBER_COUNT:
                raise PluginSecurityError(
                    f"خطای امنیتی (Zip Bomb): تعداد فایل‌های داخل آرشیو ({len(infos)}) "
                    f"بیش از سقف مجاز ({MAX_ZIP_MEMBER_COUNT} فایل) است."
                )

            declared_total_size = 0
            valid_entries: List[Tuple[zipfile.ZipInfo, List[str]]] = []

            # گام ۱: بازبینی کل اعضا پیش از نوشتن حتی یک بایت روی دیسک
            for info in infos:
                parts = cls._validate_zip_member_path(info.filename)
                if not parts:
                    continue
                if parts[0] == "__MACOSX":
                    continue
                if cls._is_zip_symlink(info):
                    raise PluginSecurityError(
                        f"خطای امنیتی: وجود لینک نمادین (Symlink) درون بسته افزونه مجاز نیست ({info.filename})."
                    )

                if not info.is_dir():
                    if info.file_size < 0:
                        raise PluginSecurityError("اندازه نامعتبر فایل درون هدر آرشیو ZIP شناسایی شد.")
                    declared_total_size += info.file_size
                    if declared_total_size > MAX_ZIP_UNCOMPRESSED_BYTES:
                        raise PluginSecurityError(
                            f"خطای امنیتی (Zip Bomb): حجم کل غیرفشرده بسته افزونه از سقف مجاز "
                            f"{MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} مگابایت بیشتر است."
                        )

                valid_entries.append((info, parts))

            if not valid_entries:
                raise PluginValidationError("هیچ فایل معتبری درون آرشیو ZIP یافت نشد.")

            # گام ۲: شناسایی ریشه بسته (ریشه مستقیم آرشیو یا یک پوشه ریشه واحد)
            top_level_names = {parts[0] for _, parts in valid_entries}
            has_root_manifest = any(
                (not info.is_dir()) and parts == ["manifest.json"]
                for info, parts in valid_entries
            )

            strip_prefix: Optional[str] = None
            if not has_root_manifest and len(top_level_names) == 1:
                single_root = next(iter(top_level_names))
                has_nested_manifest = any(
                    (not info.is_dir()) and parts == [single_root, "manifest.json"]
                    for info, parts in valid_entries
                )
                if has_nested_manifest:
                    strip_prefix = single_root

            # گام ۳: استخراج جریانی با شمارش واقعی بایت‌ها (مقابله با هدر جعلی Zip Bomb)
            extracted_bytes = 0
            for info, parts in valid_entries:
                rel_parts = parts[1:] if (strip_prefix and parts[0] == strip_prefix) else parts
                if not rel_parts:
                    continue

                target_path = (dest_resolved / Path(*rel_parts)).resolve()
                try:
                    target_path.relative_to(dest_resolved)
                except ValueError as exc:
                    raise PluginSecurityError(
                        f"خطای امنیتی (Zip Slip): تلاش برای استخراج خارج از مسیر مقصد ({info.filename})."
                    ) from exc

                if info.is_dir():
                    target_path.mkdir(parents=True, exist_ok=True)
                    continue

                target_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                    while True:
                        chunk = src.read(_ZIP_READ_CHUNK_SIZE)
                        if not chunk:
                            break
                        extracted_bytes += len(chunk)
                        if extracted_bytes > MAX_ZIP_UNCOMPRESSED_BYTES:
                            raise PluginSecurityError(
                                f"خطای امنیتی (Zip Bomb): حجم واقعی فایل‌های استخراج‌شده از سقف "
                                f"{MAX_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} مگابایت فراتر رفت."
                            )
                        dst.write(chunk)

        # گام ۴: اعتبارسنجی فایل manifest.json و وجود فیزیکی entry (و icon در صورت تعریف)
        manifest_file = dest_resolved / "manifest.json"
        if not manifest_file.is_file():
            raise PluginValidationError(
                "فایل manifest.json در ریشه آرشیو (یا پوشه ریشه واحد آن) یافت نشد."
            )

        try:
            manifest_raw = json.loads(manifest_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise PluginValidationError(f"فایل manifest.json دارای خطای نگارشی JSON است: {exc}") from exc

        manifest = PluginManifest.from_dict(manifest_raw)

        entry_file = (dest_resolved / manifest.entry).resolve()
        try:
            entry_file.relative_to(dest_resolved)
        except ValueError as exc:
            raise PluginSecurityError("مسیر فایل entry خارج از پوشه افزونه است.") from exc

        if not entry_file.is_file():
            raise PluginValidationError(
                f"فایل ورودی پایتون مشخص‌شده در manifest.json ('{manifest.entry}') درون بسته یافت نشد."
            )

        if manifest.icon:
            icon_file = (dest_resolved / manifest.icon).resolve()
            try:
                icon_file.relative_to(dest_resolved)
            except ValueError as exc:
                raise PluginSecurityError("مسیر فایل آیکون خارج از پوشه افزونه است.") from exc
            if not icon_file.is_file():
                raise PluginValidationError(
                    f"فایل آیکون مشخص‌شده در manifest.json ('{manifest.icon}') درون بسته یافت نشد."
                )

        return dest_resolved, manifest

    def install_from_zip(self, zip_path: str) -> Tuple[bool, str]:
        """
        نصب یا به‌روزرسانی ایمن یک افزونه پایتونی از فایل `.zip`:
        - استخراج و اعتبارسنجی در پوشه موقت، سپس انتقال اتمی/ایمن به `data/plugins/<plugin_id>/`.
        - در صورت وجود نسخه قبلی، ابتدا افزونه قدیمی به‌طور کامل تخلیه (`unload_plugin`) و با
          امکان بازگشت (Rollback) در صورت خطای سیستم‌فایل جایگزین می‌شود.
        - پس از نصب، افزونه بلافاصله فعال و بارگذاری می‌شود.
        خروجی: `(success: bool, message: str)`
        """
        src_zip = Path(str(zip_path or "").strip())
        self.plugins_dir.mkdir(parents=True, exist_ok=True)

        try:
            with tempfile.TemporaryDirectory(prefix="ccr_plugin_stage_") as tmp_dir_str:
                tmp_root = Path(tmp_dir_str)
                staged_dir, manifest = self._inspect_and_extract_zip_safely(src_zip, tmp_root)

                pid = manifest.id
                final_dir = (self.plugins_dir / pid).resolve()
                is_upgrade = final_dir.exists() or (pid in self._records)

                # اگر نسخه قبلی در حال اجرا است، ابتدا آن را کاملاً تخلیه کن
                if pid in self._records:
                    self.unload_plugin(pid, emit_signal=False)

                backup_dir: Optional[Path] = None
                if final_dir.exists():
                    backup_dir = self.plugins_dir / f".backup_{pid}_{int(datetime.now().timestamp())}"
                    shutil.move(str(final_dir), str(backup_dir))

                try:
                    shutil.copytree(str(staged_dir), str(final_dir))
                except Exception as copy_err:
                    # بازگردانی نسخه قبلی در صورت بروز خطای نوشتن روی دیسک
                    if final_dir.exists():
                        _rmtree_force(final_dir, ignore_errors=True)
                    if backup_dir and backup_dir.exists():
                        shutil.move(str(backup_dir), str(final_dir))
                    raise PluginError(f"خطا در کپی فایل‌های افزونه به مسیر نهایی: {copy_err}") from copy_err
                else:
                    if backup_dir and backup_dir.exists():
                        _rmtree_force(backup_dir, ignore_errors=True)

                now_iso = datetime.now().isoformat(timespec="seconds")
                with self._lock:
                    self._records[pid] = PluginRecord(
                        manifest=manifest,
                        plugin_dir=final_dir,
                        status=STATUS_DISABLED,
                        enabled=True,
                        last_error="",
                        installed_at=now_iso,
                    )

                self._storage_upsert_state(
                    pid,
                    enabled=True,
                    status=STATUS_ENABLED,
                    last_error="",
                    installed_at=now_iso,
                )

                # بارگذاری فوری افزونه تازه نصب‌شده (همراه با محافظ کرش)
                self._storage_set_crash_guard(pid)
                try:
                    loaded_ok = self.load_plugin(pid, emit_signal=False)
                finally:
                    self._storage_set_crash_guard("")

                self.plugins_changed.emit()

                action_fa = "به‌روزرسانی" if is_upgrade else "نصب"
                if loaded_ok:
                    return True, f"افزونه «{manifest.name}» (نسخه {manifest.version}) با موفقیت {action_fa} و فعال شد."

                rec = self.get_plugin(pid)
                err_hint = self._summarize_error(rec.last_error if rec else "")
                return (
                    False,
                    f"افزونه «{manifest.name}» {action_fa} شد اما هنگام بارگذاری با خطا مواجه و قرنطینه گردید:\n{err_hint}",
                )

        except (PluginSecurityError, PluginValidationError, PluginError) as exc:
            return False, str(exc)
        except Exception as exc:
            logger.exception("Unexpected error during plugin zip installation: %s", exc)
            return False, f"خطای غیرمنتظره هنگام نصب بسته افزونه:\n{exc}"

    # ---------------------------------------------------------------
    # و) بارگذاری، تخلیه، فعال/غیرفعال‌سازی، تلاش مجدد و حذف کامل
    # ---------------------------------------------------------------

    @staticmethod
    def _find_plugin_class(module: Any, module_name: str) -> Type[BasePlugin]:
        """یافتن اولین زیرکلاس واقعی `BasePlugin` تعریف‌شده در فایل ورودی افزونه."""
        preferred: List[Type[BasePlugin]] = []
        fallback: List[Type[BasePlugin]] = []

        for _, obj in inspect.getmembers(module, inspect.isclass):
            if issubclass(obj, BasePlugin) and obj is not BasePlugin:
                if getattr(obj, "__module__", "") == module_name:
                    preferred.append(obj)
                else:
                    fallback.append(obj)

        candidates = preferred or fallback
        if not candidates:
            raise PluginValidationError(
                "هیچ کلاس مشتق‌شده از BasePlugin در فایل ورودی افزونه یافت نشد."
            )
        return candidates[0]

    def load_plugin(self, plugin_id: str, *, emit_signal: bool = True) -> bool:
        """
        بارگذاری پویا و ایزوله یک افزونه بدون تغییر در `sys.path`:
        ۱. ایمپورت از طریق `importlib.util.spec_from_file_location(f"ccr_plugin_{plugin_id}", entry_path)`.
        ۲. نمونه‌سازی از اولین زیرکلاس `BasePlugin` و اجرای `on_load(context)` از طریق `safe_call`.
        ۳. در صورت داشتن قابلیت `sidebar_panel`، ساخت ویجت پنل کناری از طریق `safe_call`.
        ۴. در صورت بروز هر خطایی در هر مرحله، اجرای قرنطینه خودکار بدون اثر بر هسته برنامه.
        """
        with self._lock:
            rec = self._records.get(plugin_id)
            if rec is None:
                return False
            if rec.is_loaded:
                return True

        # اطمینان از پاک بودن بقایای ماژول قبلی در sys.modules
        module_name = f"{PLUGIN_MODULE_PREFIX}{plugin_id}"
        self._purge_plugin_modules(module_name)

        entry_path = (rec.plugin_dir / rec.manifest.entry).resolve()
        try:
            entry_path.relative_to(rec.plugin_dir.resolve())
        except ValueError:
            self.quarantine_plugin(
                plugin_id,
                f"خطای امنیتی: مسیر فایل ورودی افزونه خارج از پوشه مجاز است ({rec.manifest.entry}).",
            )
            return False

        if not entry_path.is_file():
            self.quarantine_plugin(
                plugin_id,
                f"فایل ورودی افزونه یافت نشد: {entry_path}",
            )
            return False

        # ۱. بارگذاری ماژول پایتونی بدون آلوده کردن sys.path
        try:
            spec = importlib.util.spec_from_file_location(module_name, str(entry_path))
            if spec is None or spec.loader is None:
                raise PluginError(f"امکان ساخت ModuleSpec برای فایل {entry_path.name} وجود ندارد.")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            plugin_cls = self._find_plugin_class(module, module_name)
        except Exception:
            self._purge_plugin_modules(module_name)
            self.quarantine_plugin(plugin_id, traceback.format_exc())
            return False

        # ۲. ساخت PluginContext و نمونه‌سازی کلاس افزونه
        context = self._create_context(rec.manifest, rec.plugin_dir)
        with self._lock:
            rec.module_name = module_name
            rec.context = context

        sentinel = object()
        instance = self.safe_call(plugin_id, plugin_cls, default=sentinel)
        if instance is sentinel or not isinstance(instance, BasePlugin):
            if instance is not sentinel:
                self.quarantine_plugin(
                    plugin_id,
                    "کلاس افزونه نمونه معتبری از BasePlugin ایجاد نکرد.",
                )
            return False

        # تزریق رفرنس داخلی Context پیش از اجرای on_load
        instance._context = context
        with self._lock:
            rec.instance = instance

        # ۳. اجرای متد on_load(context) در پوشش ایمن
        load_res = self.safe_call(plugin_id, instance.on_load, context, default=sentinel)
        if load_res is sentinel:
            return False

        # ۴. ساخت ویجت پنل کناری در صورت وجود قابلیت sidebar_panel
        sidebar_widget: Optional[QWidget] = None
        if rec.manifest.has_capability(CAP_SIDEBAR_PANEL):
            widget_res = self.safe_call(plugin_id, instance.create_widget, context, default=sentinel)
            if widget_res is sentinel:
                return False
            if widget_res is not None:
                if isinstance(widget_res, QWidget):
                    sidebar_widget = widget_res
                else:
                    self.quarantine_plugin(
                        plugin_id,
                        f"متد create_widget باید یک نمونه QWidget یا None برگرداند (مقدار دریافتی: {type(widget_res).__name__}).",
                    )
                    return False

        with self._lock:
            rec.widget = sidebar_widget
            rec.status = STATUS_ENABLED
            rec.enabled = True
            rec.last_error = ""

        self._storage_upsert_state(
            plugin_id,
            enabled=True,
            status=STATUS_ENABLED,
            last_error="",
            installed_at=rec.installed_at,
        )

        # به‌روزرسانی فهرست ابزارهای AI در صورت داشتن قابلیت ai_tool
        if rec.manifest.has_capability(CAP_AI_TOOL):
            self.collect_ai_tools()

        if emit_signal:
            self.plugins_changed.emit()

        logger.info("Plugin '%s' (v%s) loaded successfully.", plugin_id, rec.manifest.version)
        return True

    def unload_plugin(
        self,
        plugin_id: str,
        *,
        target_status: str = STATUS_DISABLED,
        keep_error: bool = False,
        emit_signal: bool = True,
        preserve_enabled: bool = False,
    ) -> bool:
        """
        تخلیه کامل یک افزونه از حافظه:
        - فراخوانی ایمن `on_unload()`.
        - جداسازی و آزادسازی ویجت پنل کناری از طریق `deleteLater()`.
        - پاک‌سازی ماژول و زیرماژول‌های آن از `sys.modules`.
        """
        with self._lock:
            rec = self._records.get(plugin_id)
            if rec is None:
                return False
            instance = rec.instance
            widget = rec.widget
            module_name = rec.module_name or f"{PLUGIN_MODULE_PREFIX}{plugin_id}"

            # ابتدا رفرنس‌های فعال را جدا می‌کنیم تا در طول unload هیچ هوک جدیدی صدا زده نشود
            rec.instance = None
            rec.widget = None
            rec.context = None
            rec.module_name = ""
            rec.status = target_status
            if not preserve_enabled:
                rec.enabled = False
            if not keep_error:
                rec.last_error = ""

            # حذف ابزارهای ثبت‌شده این افزونه از نقشه ابزارها
            owned_tools = [t_name for t_name, owner in self._tool_owner_map.items() if owner == plugin_id]
            for t_name in owned_tools:
                self._tool_owner_map.pop(t_name, None)

        # ۱. اجرای on_unload در پوشش ایمن بدون ایجاد حلقه قرنطینه مجدد
        if instance is not None:
            self.safe_call(plugin_id, instance.on_unload, quarantine_on_error=False)

        # ۲. آزادسازی ایمن ویجت Qt (فقط در ترد GUI یا از طریق deleteLater)
        if widget is not None:
            try:
                if QThread.currentThread() == self.thread():
                    widget.hide()
                    widget.setParent(None)
                widget.deleteLater()
            except RuntimeError:
                pass
            except Exception as exc:
                logger.warning("Widget cleanup warning for plugin '%s': %s", plugin_id, exc)

        # ۳. حذف ماژول از sys.modules
        self._purge_plugin_modules(module_name)

        if emit_signal:
            self.plugins_changed.emit()

        return True

    def enable_plugin(self, plugin_id: str) -> bool:
        """فعال‌سازی زنده یک افزونه نصب‌شده (بدون نیاز به ری‌استارت برنامه)."""
        with self._lock:
            rec = self._records.get(plugin_id)
            if rec is None:
                return False
            rec.enabled = True
            rec.last_error = ""
            if rec.status == STATUS_ERROR:
                rec.status = STATUS_DISABLED

        self._storage_set_crash_guard(plugin_id)
        try:
            ok = self.load_plugin(plugin_id, emit_signal=True)
        finally:
            self._storage_set_crash_guard("")
        return ok

    def disable_plugin(self, plugin_id: str) -> bool:
        """غیرفعال‌سازی زنده یک افزونه بدون حذف فایل‌ها و تنظیمات آن."""
        with self._lock:
            rec = self._records.get(plugin_id)
            if rec is None:
                return False
            installed_at = rec.installed_at

        self.unload_plugin(plugin_id, target_status=STATUS_DISABLED, keep_error=False, emit_signal=False)
        self._storage_upsert_state(
            plugin_id,
            enabled=False,
            status=STATUS_DISABLED,
            last_error="",
            installed_at=installed_at,
        )
        self.plugins_changed.emit()
        return True

    def retry_plugin(self, plugin_id: str) -> bool:
        """پاک کردن قرنطینه و تلاش مجدد برای بارگذاری یک افزونه پس از اصلاح خطا."""
        return self.enable_plugin(plugin_id)

    def uninstall_plugin(self, plugin_id: str) -> Tuple[bool, str]:
        """
        حذف کامل یک افزونه:
        ۱. تخلیه از حافظه و آزادسازی ویجت.
        ۲. حذف پوشه فایل‌های افزونه از `data/plugins/<plugin_id>/`.
        ۳. حذف کامل رکوردهای وضعیت و تنظیمات از دیتابیس SQLite (`delete_plugin_data`).
        """
        with self._lock:
            rec = self._records.get(plugin_id)
            if rec is None:
                return False, "افزونه مورد نظر یافت نشد."
            plugin_name = rec.manifest.name
            plugin_dir = rec.plugin_dir

        self.unload_plugin(plugin_id, target_status=STATUS_DISABLED, keep_error=False, emit_signal=False)

        # حذف پوشه فیزیکی روی دیسک با بررسی امنیتی قرار داشتن داخل plugins_dir
        try:
            resolved_dir = plugin_dir.resolve()
            resolved_dir.relative_to(self.plugins_dir.resolve())
            if resolved_dir.exists() and resolved_dir.is_dir():
                _rmtree_force(resolved_dir, ignore_errors=False)
        except Exception as exc:
            logger.error("Failed to remove plugin directory '%s': %s", plugin_dir, exc)
            return False, f"خطا در حذف پوشه فایل‌های افزونه «{plugin_name}»:\n{exc}"

        self._storage_delete_plugin_data(plugin_id)

        with self._lock:
            self._records.pop(plugin_id, None)

        self.plugins_changed.emit()
        return True, f"افزونه «{plugin_name}» به‌طور کامل حذف شد."

    def unload_all_plugins(self) -> None:
        """تخلیه مرتب تمام افزونه‌های فعال هنگام خروج از برنامه یا آماده‌سازی آپدیت."""
        with self._lock:
            pids = list(self._records.keys())
        for pid in pids:
            try:
                rec = self.get_plugin(pid)
                if rec and rec.instance is not None:
                    next_status = STATUS_ERROR if rec.status == STATUS_ERROR else STATUS_DISABLED
                    self.unload_plugin(
                        pid,
                        target_status=next_status,
                        keep_error=True,
                        emit_signal=False,
                        preserve_enabled=True,
                    )
            except Exception:
                pass

    @staticmethod
    def _purge_plugin_modules(module_name: str) -> None:
        """حذف ماژول اصلی افزونه و هر زیرماژول وابسته به آن از `sys.modules`."""
        if not module_name:
            return
        prefix = f"{module_name}."
        to_remove = [
            key for key in list(sys.modules.keys())
            if key == module_name or key.startswith(prefix)
        ]
        for key in to_remove:
            sys.modules.pop(key, None)

    # ---------------------------------------------------------------
    # ز) ایزولاسیون خطا (`safe_call`)، قرنطینه (`quarantine_plugin`) و رهگیری استک
    # ---------------------------------------------------------------

    @staticmethod
    def _summarize_error(error_traceback: str) -> str:
        """استخراج آخرین خط معنادار خطا برای نمایش در اعلان کوتاه (Toast)."""
        lines = [ln.strip() for ln in str(error_traceback or "").splitlines() if ln.strip()]
        if not lines:
            return "خطای ناشناخته هنگام اجرای افزونه رخ داد."
        return lines[-1][:220]

    def safe_call(
        self,
        plugin_id: str,
        func: Callable[..., Any],
        *args: Any,
        default: Any = None,
        quarantine_on_error: bool = True,
        **kwargs: Any,
    ) -> Any:
        """
        پوشش محافظ قطعی برای اجرای تمامی متدهای افزونه (چرخه حیات، ساخت ویجت، هوک‌ها و ابزارهای AI).
        هیچ استثنایی از کد افزونه اجازه خروج و اختلال در هسته CCR را ندارد.
        """
        try:
            return func(*args, **kwargs)
        except Exception:
            tb_text = traceback.format_exc()
            logger.error("[Plugin:%s] Exception caught in safe_call:\n%s", plugin_id, tb_text)
            if quarantine_on_error:
                self.quarantine_plugin(plugin_id, tb_text)
            return default

    def quarantine_plugin(self, plugin_id: str, error_traceback: str) -> None:
        """
        قرنطینه فوری و ایمن یک افزونه خطادار (Thread-Safe):
        - ثبت متن کامل خطا (`last_error`) و وضعیت `error` در دیتابیس SQLite.
        - تخلیه افزونه و حذف ویجت آن از داک سمت چپ (در صورت فراخوانی از ترد پس‌زمینه،
          آزادسازی ویجت Qt به‌صورت خودکار به ترد اصلی GUI هدایت می‌شود).
        - انتشار سیگنال‌های `plugin_error_occurred` و `plugins_changed`.
        """
        clean_tb = str(error_traceback or "خطای زمان اجرا در افزونه").strip()

        with self._lock:
            rec = self._records.get(plugin_id)
            installed_at = rec.installed_at if rec else None
            if rec is not None:
                rec.status = STATUS_ERROR
                rec.enabled = False
                rec.last_error = clean_tb

        # ثبت فوری در SQLite (حتی اگر از ترد پس‌زمینه فراخوانی شده باشد)
        self._storage_upsert_state(
            plugin_id,
            enabled=False,
            status=STATUS_ERROR,
            last_error=clean_tb,
            installed_at=installed_at,
        )

        # اگر روی ترد پس‌زمینه هستیم، تخلیه ویجت Qt و انتشار سیگنال‌های UI را به ترد اصلی بسپار
        if QThread.currentThread() != self.thread():
            self._quarantine_gui_requested.emit(plugin_id, clean_tb)
            return

        self._finalize_quarantine_on_gui_thread(plugin_id, clean_tb)

    @Slot(str, str)
    def _finalize_quarantine_on_gui_thread(self, plugin_id: str, clean_tb: str) -> None:
        """تکمیل فرآیند قرنطینه، تخلیه ایمن ویجت و انتشار سیگنال‌ها روی ترد اصلی GUI."""
        self.unload_plugin(plugin_id, target_status=STATUS_ERROR, keep_error=True, emit_signal=False)

        with self._lock:
            rec = self._records.get(plugin_id)
            if rec is not None:
                rec.status = STATUS_ERROR
                rec.enabled = False
                rec.last_error = clean_tb

        short_msg = self._summarize_error(clean_tb)
        self.plugin_error_occurred.emit(plugin_id, short_msg)
        self.plugins_changed.emit()

    def _identify_plugin_from_traceback(self, exc_tb: Any) -> Optional[str]:
        """
        تحلیل فریم‌های استک خطای مدیریت‌نشده جهت تشخیص اینکه آیا خطا درون فایل‌های یک افزونه
        (`data/plugins/<plugin_id>/...`) یا ماژول `ccr_plugin_<plugin_id>` رخ داده است یا خیر.
        """
        if exc_tb is None:
            return None

        plugins_root = self.plugins_dir.resolve()
        matched_ids: List[str] = []

        tb = exc_tb
        while tb is not None:
            frame = tb.tb_frame
            code = frame.f_code

            # ۱. بررسی مسیر فایل سورس فریم
            filename = code.co_filename
            if filename:
                try:
                    resolved = Path(filename).resolve()
                    rel = resolved.relative_to(plugins_root)
                    if rel.parts:
                        candidate_dir = rel.parts[0]
                        matched_ids.append(candidate_dir)
                except (ValueError, OSError):
                    pass

            # ۲. بررسی نام ماژول در گلوبال‌های فریم (`ccr_plugin_<plugin_id>`)
            mod_name = str(frame.f_globals.get("__name__", "") or "")
            if mod_name.startswith(PLUGIN_MODULE_PREFIX):
                rest = mod_name[len(PLUGIN_MODULE_PREFIX):]
                candidate_id = rest.split(".", 1)[0]
                if candidate_id:
                    matched_ids.append(candidate_id)

            tb = tb.tb_next

        # اولویت با عمیق‌ترین (آخرین) فریم متعلق به یک افزونه ثبت‌شده در رجیستری
        with self._lock:
            for cid in reversed(matched_ids):
                if cid in self._records:
                    return cid

            # تطبیق بر اساس نام پوشه فیزیکی افزونه در صورت تفاوت نام پوشه و id
            for cid in reversed(matched_ids):
                for pid, rec in self._records.items():
                    if rec.plugin_dir.name == cid:
                        return pid

        return None

    def handle_unhandled_exception(self, exc_type: Any, exc_value: Any, exc_tb: Any) -> bool:
        """
        قلاب ایزولاسیون برای `sys.excepthook` در `main.py`:
        اگر استثنای مدیریت‌نشده (به‌ویژه در اسلات‌های کلیک ویجت یک افزونه در PySide6) به یکی
        از افزونه‌ها تعلق داشته باشد، همان افزونه را بلافاصله قرنطینه کرده و `True` برمی‌گرداند
        تا هسته CCR بدون کرش به کار خود ادامه دهد.
        """
        plugin_id = self._identify_plugin_from_traceback(exc_tb)
        if not plugin_id:
            return False

        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.error(
            "[Unhandled Plugin Exception Isolated] Plugin '%s' quarantined:\n%s",
            plugin_id,
            tb_text,
        )
        self.quarantine_plugin(plugin_id, tb_text)
        return True

    # ---------------------------------------------------------------
    # ح) ساخت ویجت تنظیمات و اطلاع‌رسانی تغییر تم
    # ---------------------------------------------------------------

    def create_plugin_settings_widget(self, plugin_id: str) -> Optional[QWidget]:
        """
        ساخت ایمن ویجت تنظیمات اختصاصی یک افزونه از طریق `safe_call`
        برای نمایش درون پنل مدیریت افزونه‌ها (`ui/plugins_panel.py`).
        """
        with self._lock:
            rec = self._records.get(plugin_id)
            if (
                rec is None
                or not rec.is_loaded
                or rec.instance is None
                or rec.context is None
                or not rec.manifest.has_capability(CAP_SETTINGS_WIDGET)
            ):
                return None
            instance = rec.instance
            context = rec.context

        widget = self.safe_call(plugin_id, instance.create_settings_widget, context, default=None)
        if widget is not None and not isinstance(widget, QWidget):
            self.quarantine_plugin(
                plugin_id,
                f"متد create_settings_widget باید QWidget یا None برگرداند (دریافت‌شده: {type(widget).__name__}).",
            )
            return None
        return widget

    def notify_theme_changed(self, theme_tokens: Dict[str, Any]) -> None:
        """اطلاع‌رسانی ایمن تغییر تم یا رنگ اصلی برنامه به تمامی افزونه‌های فعال."""
        if not isinstance(theme_tokens, dict):
            return
        active_items = self._snapshot_active_plugins()
        for pid, instance, _ in active_items:
            self.safe_call(pid, instance.on_theme_changed, dict(theme_tokens), default=None)

    # ---------------------------------------------------------------
    # ط) توزیع‌کننده‌های امن هوک‌های گفتگو (`chat_hook`) و ابزارها (`ai_tool`)
    # ---------------------------------------------------------------

    def _snapshot_active_plugins(
        self,
        required_capability: Optional[str] = None,
    ) -> List[Tuple[str, BasePlugin, PluginContext]]:
        """تهیه اسنپ‌شات ایمن (Thread-Safe) از افزونه‌های فعال با قابلیت مشخص."""
        with self._lock:
            snapshot: List[Tuple[str, BasePlugin, PluginContext]] = []
            ordered = sorted(
                self._records.values(),
                key=lambda r: (r.installed_at or "", r.manifest.id),
            )
            for rec in ordered:
                if (
                    rec.status == STATUS_ENABLED
                    and rec.enabled
                    and rec.instance is not None
                    and rec.context is not None
                ):
                    if required_capability is None or rec.manifest.has_capability(required_capability):
                        snapshot.append((rec.plugin_id, rec.instance, rec.context))
            return snapshot

    def apply_system_prompt_hooks(self, system_prompt: str) -> str:
        """
        اعمال زنجیره‌ای و ایزوله `modify_system_prompt` از تمامی افزونه‌های فعالِ دارای `chat_hook`.
        خروجی نامعتبر (غیر رشته‌ای یا خالیِ تصادفی در برابر ورودی غیرخالی) نادیده گرفته می‌شود
        تا ساختار اصلی System Prompt و تگ‌های `<user_skill_profile>` و `<user_memory>` آسیب نبینند.
        """
        current_prompt = str(system_prompt or "")
        for pid, instance, context in self._snapshot_active_plugins(CAP_CHAT_HOOK):
            res = self.safe_call(
                pid,
                instance.modify_system_prompt,
                current_prompt,
                context,
                default=current_prompt,
            )
            if isinstance(res, str) and res.strip():
                current_prompt = res
        return current_prompt

    def apply_before_send_hooks(self, user_text: str) -> str:
        """اعمال زنجیره‌ای و ایزوله `on_before_send` پیش از ارسال پیام کاربر به مدل هوش مصنوعی."""
        current_text = str(user_text or "")
        for pid, instance, context in self._snapshot_active_plugins(CAP_CHAT_HOOK):
            res = self.safe_call(
                pid,
                instance.on_before_send,
                current_text,
                context,
                default=current_text,
            )
            if isinstance(res, str):
                current_text = res
        return current_text

    def apply_after_response_hooks(self, response_text: str) -> str:
        """اعمال زنجیره‌ای و ایزوله `on_after_response` روی پاسخ نهایی مدل پیش از تحویل به UI."""
        current_text = str(response_text or "")
        for pid, instance, context in self._snapshot_active_plugins(CAP_CHAT_HOOK):
            res = self.safe_call(
                pid,
                instance.on_after_response,
                current_text,
                context,
                default=current_text,
            )
            if isinstance(res, str):
                current_text = res
        return current_text

    def collect_ai_tools(self) -> List[Dict[str, Any]]:
        """
        تجمیع و اعتبارسنجی تعاریف ابزارهای `ai_tool` از تمامی افزونه‌های فعال در قالب استاندارد
        OpenAI Function Calling و به‌روزرسانی نقشه مسیریابی نام ابزار -> `plugin_id`.
        """
        collected_tools: List[Dict[str, Any]] = []
        new_owner_map: Dict[str, str] = {}

        for pid, instance, context in self._snapshot_active_plugins(CAP_AI_TOOL):
            raw_tools = self.safe_call(pid, instance.get_ai_tools, context, default=[])
            if not isinstance(raw_tools, list):
                continue

            for tool_def in raw_tools:
                if not is_valid_ai_tool_schema(tool_def):
                    logger.warning("[Plugin:%s] Skipped invalid ai_tool schema: %r", pid, tool_def)
                    continue

                tool_name = str(tool_def["function"]["name"]).strip()
                if tool_name in new_owner_map:
                    logger.warning(
                        "[Plugin:%s] Duplicate ai_tool name '%s' ignored (already owned by '%s').",
                        pid,
                        tool_name,
                        new_owner_map[tool_name],
                    )
                    continue

                new_owner_map[tool_name] = pid
                collected_tools.append(tool_def)

        with self._lock:
            self._tool_owner_map = new_owner_map

        return collected_tools

    def has_ai_tool(self, tool_name: str) -> bool:
        """بررسی تعلق یک نام ابزار به یکی از افزونه‌های فعال."""
        clean_name = str(tool_name or "").strip()
        with self._lock:
            return clean_name in self._tool_owner_map

    def execute_ai_tool(self, name: str, args: Optional[Dict[str, Any]] = None) -> str:
        """
        مسیریابی و اجرای ایمن ابزار فراخوانی‌شده توسط مدل هوش مصنوعی.
        در صورت نبود ابزار یا بروز خطا درون افزونه، به‌جای توقف چت، یک پیام متنی امن
        برای تحویل به مدل برمی‌گرداند و افزونه خطادار را قرنطینه می‌کند.
        """
        tool_name = str(name or "").strip()
        safe_args: Dict[str, Any] = args if isinstance(args, dict) else {}

        with self._lock:
            owner_pid = self._tool_owner_map.get(tool_name)
            rec = self._records.get(owner_pid) if owner_pid else None
            if (
                rec is None
                or not rec.is_loaded
                or rec.instance is None
                or rec.context is None
                or not rec.manifest.has_capability(CAP_AI_TOOL)
            ):
                return f"خطا: ابزار '{tool_name}' در حال حاضر در دسترس نیست یا افزونه مالک آن غیرفعال شده است."
            instance = rec.instance
            context = rec.context

        sentinel = object()
        result = self.safe_call(
            owner_pid,
            instance.execute_tool,
            tool_name,
            safe_args,
            context,
            default=sentinel,
        )
        if result is sentinel:
            return f"خطا در اجرای ابزار '{tool_name}': افزونه به دلیل بروز خطای زمان اجرا قرنطینه شد."

        if result is None:
            return ""
        if isinstance(result, (dict, list)):
            try:
                return json.dumps(result, ensure_ascii=False)
            except Exception:
                return str(result)
        return str(result)


__all__ = [
    "DEFAULT_PLUGINS_DIR",
    "MAX_ZIP_UNCOMPRESSED_BYTES",
    "MAX_ZIP_MEMBER_COUNT",
    "CRASH_GUARD_SETTING_KEY",
    "STATUS_ENABLED",
    "STATUS_DISABLED",
    "STATUS_ERROR",
    "PLUGIN_MODULE_PREFIX",
    "PluginRecord",
    "PluginManager",
]