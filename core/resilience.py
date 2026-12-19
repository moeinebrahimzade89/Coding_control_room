"""
لایه هسته و منطق برنامه (Core Layer) - لایه تاب‌آوری و ایزولاسیون خطا (مسیر: core/resilience.py)

مسئولیت‌ها (۱۰۰٪ مبتنی بر کتابخانه استاندارد پایتون در زمان ایمپورت؛ ایمپورت تنبل PySide6):
۱. لاگر چرخشی مقاوم (`logs/ccr_resilience.log` با پشتیبان خودکار `%TEMP%/ccr_logs`) برای ثبت خطاها.
۲. رجیستری مرکزی و Thread-Safe وضعیت سلامت قابلیت‌ها (`FeatureHealthRecord`) و صف اعلان‌های استارتاپ.
۳. فیوز قطع‌کن سبک (`CircuitBreaker`) و پوشش‌های ایزوله‌کننده `safe_import` و `safe_call`.
۴. اشیای خنثی هوشمند (`NullSignal`، `NullFeature` و `NullPluginManager`) برای جایگزینی بدون کرش سرویس‌های مفقود.
۵. گارد کرش استارتاپ (`StartupCrashGuard`) و فعال‌سازی خودکار حالت امن (`Safe Mode`) + `--disable-gpu`
   پس از دو کرش پیاپی در زمان راه‌اندازی.
۶. خودترمیمی ایمن پایگاه داده SQLite (`ensure_sqlite_db_healthy`) پیش از ایمپورت `data.storage`.
۷. سازنده ویجت جایگزین فارسی و استاندارد Qt 6 (`create_degraded_feature_widget`) با ایمپورت تنبل `PySide6`.
"""

from __future__ import annotations

import importlib
import json
import logging
import logging.handlers
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


# ===================================================================
# ۱. ثابت‌های پیکربندی و قفل سراسری Thread-Safe
# ===================================================================

RESILIENCE_LOGGER_NAME: str = "ccr.resilience"
RESILIENCE_LOG_FILENAME: str = "ccr_resilience.log"
STARTUP_GUARD_FILENAME: str = "startup_guard.json"

DEFAULT_CIRCUIT_BREAKER_THRESHOLD: int = 3
AUTO_SAFE_MODE_CRASH_THRESHOLD: int = 2

_LOCK = threading.RLock()
_LOGGER_LOCK = threading.RLock()

_LOGGER_INITIALIZED: bool = False
_ACTIVE_LOG_FILE: Optional[Path] = None

_SAFE_MODE_ACTIVE: bool = False
_SAFE_MODE_REASON: str = ""

_DEGRADED_WIDGET_CLASS: Optional[type] = None

# پسوندهای استاندارد نام سیگنال‌های PySide6 جهت تشخیص هوشمند در NullFeature
_NULL_SIGNAL_SUFFIXES: Tuple[str, ...] = (
    "_requested",
    "_changed",
    "_updated",
    "_occurred",
    "_started",
    "_finished",
    "_toggled",
    "_clicked",
    "_selected",
    "_deleted",
    "_generated",
    "_discarded",
    "_copied",
)


def _resolve_default_app_root() -> Path:
    """تشخیص مسیر ریشه برنامه در هر دو حالت سورس پایتون و بسته PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _now_iso() -> str:
    """برگرداندن برچسب زمانی فعلی در قالب ISO بدون ریزثانیه."""
    return datetime.now().isoformat(timespec="seconds")


# ===================================================================
# ۲. ردیابی مسیر لاگ و لاگر چرخشی مقاوم (`logs/ccr_resilience.log`)
# ===================================================================

def _is_dir_writable(dir_path: Path) -> bool:
    """آزمایش عملی امکان ساخت پوشه و نوشتن فایل درون مسیر مشخص بدون پرتاب استثنا."""
    try:
        dir_path.mkdir(parents=True, exist_ok=True)
        probe_fd, probe_name = tempfile.mkstemp(prefix=".ccr_probe_", dir=str(dir_path))
        os.close(probe_fd)
        try:
            os.unlink(probe_name)
        except OSError:
            pass
        return True
    except OSError:
        return False


def _resolve_writable_log_dir(app_root: Optional[Path] = None) -> Path:
    """
    یافتن پوشه قابل نوشتن برای لاگ‌های تاب‌آوری:
    - اولویت اول: `<app_root>/logs`
    - مسیر پشتیبان خودکار در صورت فقط‌خواندنی بودن مسیر نصب (مانند Program Files): `%TEMP%/ccr_logs`
    """
    root_path = Path(app_root).resolve() if app_root is not None else _resolve_default_app_root()
    primary_dir = root_path / "logs"
    if _is_dir_writable(primary_dir):
        return primary_dir

    fallback_dir = Path(tempfile.gettempdir()) / "ccr_logs"
    try:
        fallback_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return fallback_dir


def get_resilience_log_path(app_root: Optional[Path] = None) -> Path:
    """بازگرداندن مسیر فایل لاگ فعال لایه تاب‌آوری."""
    with _LOGGER_LOCK:
        if _ACTIVE_LOG_FILE is not None:
            return _ACTIVE_LOG_FILE
    return _resolve_writable_log_dir(app_root) / RESILIENCE_LOG_FILENAME


def _get_resilience_logger(app_root: Optional[Path] = None) -> logging.Logger:
    """پیکربندی تنبل لاگر چرخشی `ccr.resilience` با حداکثر حجم ۱ مگابایت و ۲ نسخه پشتیبان."""
    global _LOGGER_INITIALIZED, _ACTIVE_LOG_FILE

    logger = logging.getLogger(RESILIENCE_LOGGER_NAME)
    with _LOGGER_LOCK:
        if _LOGGER_INITIALIZED:
            return logger

        logger.setLevel(logging.INFO)
        logger.propagate = False

        if not logger.handlers:
            try:
                log_dir = _resolve_writable_log_dir(app_root)
                log_file = log_dir / RESILIENCE_LOG_FILENAME
                handler = logging.handlers.RotatingFileHandler(
                    filename=str(log_file),
                    maxBytes=1_048_576,
                    backupCount=2,
                    encoding="utf-8",
                )
                formatter = logging.Formatter(
                    fmt="%(asctime)s | %(levelname)s | %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
                handler.setFormatter(formatter)
                logger.addHandler(handler)
                _ACTIVE_LOG_FILE = log_file
            except Exception:
                logger.addHandler(logging.NullHandler())

        _LOGGER_INITIALIZED = True
        return logger


def log_resilience_error(
    feature_id: str,
    message: str,
    exc: Optional[BaseException] = None,
    tb_text: str = "",
) -> None:
    """ثبت ایمن و بدون پرتاب استثنای خطای یک قابلیت در فایل لاگ چرخشی `ccr_resilience.log`."""
    try:
        logger = _get_resilience_logger()
        fid = str(feature_id or "unknown").strip() or "unknown"
        msg = str(message or "").strip()

        resolved_tb = str(tb_text or "").strip()
        if not resolved_tb and exc is not None:
            resolved_tb = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            ).strip()

        if resolved_tb:
            logger.error("[%s] %s\n%s", fid, msg, resolved_tb)
        else:
            logger.error("[%s] %s", fid, msg)
    except Exception:
        pass


# ===================================================================
# ۳. رجیستری مرکزی سلامت قابلیت‌ها و صف اعلان‌های استارتاپ (Thread-Safe)
# ===================================================================

@dataclass
class FeatureHealthRecord:
    """گزارش وضعیت سلامت و آمار خطاهای یک قابلیت در نشست جاری."""

    feature_id: str
    display_name: str
    status: str = "ok"          # "ok" | "degraded" | "safe_mode_disabled"
    error_summary: str = ""
    traceback_text: str = ""
    failure_count: int = 0
    updated_at: str = ""


_HEALTH_REGISTRY: Dict[str, FeatureHealthRecord] = {}
_STARTUP_NOTICES: List[str] = []


def _format_error_summary(exc_or_msg: Any) -> str:
    """استخراج یک خلاصه خوانا و کوتاه از استثنا یا پیام متنی خطا."""
    if isinstance(exc_or_msg, BaseException):
        err_body = str(exc_or_msg).strip()
        cls_name = type(exc_or_msg).__name__
        return f"{cls_name}: {err_body}" if err_body else cls_name
    return str(exc_or_msg or "خطای نامشخص").strip()


def _extract_traceback_text(exc_or_msg: Any, explicit_tb: str = "") -> str:
    """استخراج ایمن متن کامل Traceback از آرگومان صریح، شیء استثنا یا استک فعال."""
    cleaned = str(explicit_tb or "").strip()
    if cleaned:
        return cleaned

    if isinstance(exc_or_msg, BaseException):
        formatted = "".join(
            traceback.format_exception(type(exc_or_msg), exc_or_msg, exc_or_msg.__traceback__)
        ).strip()
        if formatted:
            return formatted

    active_exc = sys.exc_info()[1]
    if active_exc is not None:
        return traceback.format_exc().strip()

    return ""


def record_feature_ok(feature_id: str, display_name: str = "") -> None:
    """ثبت وضعیت سالم (`ok`) برای یک قابلیت و بازنشانی شمارنده خطاهای آن."""
    fid = str(feature_id or "").strip()
    if not fid:
        return
    with _LOCK:
        prev = _HEALTH_REGISTRY.get(fid)
        resolved_name = (
            str(display_name or "").strip()
            or (prev.display_name if prev is not None else fid)
        )
        _HEALTH_REGISTRY[fid] = FeatureHealthRecord(
            feature_id=fid,
            display_name=resolved_name,
            status="ok",
            error_summary="",
            traceback_text="",
            failure_count=0,
            updated_at=_now_iso(),
        )


def record_feature_error(
    feature_id: str,
    exc_or_msg: Any,
    *,
    display_name: str = "",
    tb_text: str = "",
) -> FeatureHealthRecord:
    """
    ثبت خطا و وضعیت `degraded` برای یک قابلیت در رجیستری مرکزی،
    افزایش شمارنده خطاها برای فیوز قطع‌کن و ثبت جزئیات در لاگ چرخشی.
    """
    fid = str(feature_id or "unknown").strip() or "unknown"
    summary = _format_error_summary(exc_or_msg)
    full_tb = _extract_traceback_text(exc_or_msg, explicit_tb=tb_text)
    now_str = _now_iso()

    with _LOCK:
        prev = _HEALTH_REGISTRY.get(fid)
        prev_count = prev.failure_count if prev is not None else 0
        resolved_name = (
            str(display_name or "").strip()
            or (prev.display_name if prev is not None else fid)
        )
        record = FeatureHealthRecord(
            feature_id=fid,
            display_name=resolved_name,
            status="degraded",
            error_summary=summary,
            traceback_text=full_tb,
            failure_count=prev_count + 1,
            updated_at=now_str,
        )
        _HEALTH_REGISTRY[fid] = record

    exc_obj = exc_or_msg if isinstance(exc_or_msg, BaseException) else None
    log_resilience_error(fid, summary, exc=exc_obj, tb_text=full_tb)
    return record


def record_feature_safe_mode_disabled(
    feature_id: str,
    display_name: str = "",
    reason: str = "",
) -> None:
    """ثبت غیرفعال‌سازی عمدی یک قابلیت در حالت امن (`safe_mode_disabled`)."""
    fid = str(feature_id or "").strip()
    if not fid:
        return
    clean_reason = str(reason or "غیرفعال موقت در حالت امن (Safe Mode)").strip()
    with _LOCK:
        prev = _HEALTH_REGISTRY.get(fid)
        resolved_name = (
            str(display_name or "").strip()
            or (prev.display_name if prev is not None else fid)
        )
        _HEALTH_REGISTRY[fid] = FeatureHealthRecord(
            feature_id=fid,
            display_name=resolved_name,
            status="safe_mode_disabled",
            error_summary=clean_reason,
            traceback_text="",
            failure_count=0,
            updated_at=_now_iso(),
        )


def is_feature_healthy(feature_id: str) -> bool:
    """بررسی سالم بودن وضعیت ثبت‌شده یک قابلیت (قابلیت‌های ثبت‌نشده سالم فرض می‌شوند)."""
    fid = str(feature_id or "").strip()
    with _LOCK:
        rec = _HEALTH_REGISTRY.get(fid)
        return rec is None or rec.status == "ok"


def get_feature_record(feature_id: str) -> Optional[FeatureHealthRecord]:
    """واکشی رکورد سلامت یک قابلیت مشخص (یا `None` در صورت نبود)."""
    fid = str(feature_id or "").strip()
    with _LOCK:
        rec = _HEALTH_REGISTRY.get(fid)
        if rec is None:
            return None
        return FeatureHealthRecord(
            feature_id=rec.feature_id,
            display_name=rec.display_name,
            status=rec.status,
            error_summary=rec.error_summary,
            traceback_text=rec.traceback_text,
            failure_count=rec.failure_count,
            updated_at=rec.updated_at,
        )


def get_degraded_features() -> List[FeatureHealthRecord]:
    """بازگرداندن فهرست تمام قابلیت‌هایی که در وضعیت آسیب‌دیده (`degraded`) قرار گرفته‌اند."""
    with _LOCK:
        return [
            FeatureHealthRecord(
                feature_id=r.feature_id,
                display_name=r.display_name,
                status=r.status,
                error_summary=r.error_summary,
                traceback_text=r.traceback_text,
                failure_count=r.failure_count,
                updated_at=r.updated_at,
            )
            for r in _HEALTH_REGISTRY.values()
            if r.status == "degraded"
        ]


def get_health_summary_text() -> str:
    """تولید گزارش متنی جامع وضعیت سلامت قابلیت‌ها آماده کپی جهت عیب‌یابی از راه دور."""
    with _LOCK:
        records = list(_HEALTH_REGISTRY.values())
        safe_mode = _SAFE_MODE_ACTIVE
        safe_reason = _SAFE_MODE_REASON

    log_path = get_resilience_log_path()
    lines: List[str] = [
        "=== گزارش سلامت لایه تاب‌آوری CCR ===",
        f"زمان گزارش: {_now_iso()}",
        f"حالت امن (Safe Mode): {'فعال' if safe_mode else 'غیرفعال'}"
        + (f" ({safe_reason})" if safe_mode and safe_reason else ""),
        f"مسیر فایل لاگ: {log_path}",
    ]

    if not records:
        lines.append("وضعیت قابلیت‌ها: تمام بخش‌های بررسی‌شده سالم هستند (بدون خطای ثبت‌شده).")
        return "\n".join(lines)

    lines.append("وضعیت قابلیت‌های ثبت‌شده:")
    for rec in sorted(records, key=lambda item: item.feature_id):
        line = f"- [{rec.status}] {rec.display_name} ({rec.feature_id})"
        if rec.failure_count > 0:
            line += f" | خطاها: {rec.failure_count}"
        if rec.error_summary:
            line += f" | علت: {rec.error_summary}"
        lines.append(line)

    return "\n".join(lines)


def add_startup_notice(message: str) -> None:
    """افزودن یک پیام اطلاع‌رسانی مهم به صف استارتاپ برای نمایش پس از باز شدن `MainWindow`."""
    cleaned = str(message or "").strip()
    if not cleaned:
        return
    with _LOCK:
        if cleaned not in _STARTUP_NOTICES:
            _STARTUP_NOTICES.append(cleaned)


def consume_startup_notices() -> List[str]:
    """واکشی و تخلیه اتمیک صف پیام‌های اطلاع‌رسانی استارتاپ."""
    with _LOCK:
        notices = list(_STARTUP_NOTICES)
        _STARTUP_NOTICES.clear()
        return notices


# ===================================================================
# ۴. فیوز قطع‌کن سبک (`CircuitBreaker`) و پوشش‌های `safe_import` / `safe_call`
# ===================================================================

class CircuitBreaker:
    """
    فیوز قطع‌کن سبک برای جلوگیری از تکرار بی‌نهایت خطای یک قابلیت غیرحیاتی در نشست جاری:
    پس از رسیدن تعداد خطاهای یک قابلیت به آستانه `threshold` (پیش‌فرض ۳)، فیوز باز شده
    و فراخوانی‌های بعدی بدون اجرای مجدد و بدون پر کردن فایل لاگ، مقدار پشتیبان را برمی‌گردانند.
    """

    def __init__(self, threshold: int = DEFAULT_CIRCUIT_BREAKER_THRESHOLD) -> None:
        self.threshold: int = max(1, int(threshold))

    def is_open(self, feature_id: str) -> bool:
        """بررسی باز بودن فیوز برای `feature_id` بر اساس شمارنده خطای رجیستری مرکزی."""
        fid = str(feature_id or "").strip()
        if not fid:
            return False
        with _LOCK:
            rec = _HEALTH_REGISTRY.get(fid)
            return bool(rec is not None and rec.failure_count >= self.threshold)

    def reset(self, feature_id: str) -> None:
        """بستن مجدد فیوز برای یک قابلیت پس از بازیابی."""
        record_feature_ok(feature_id)


_DEFAULT_CIRCUIT_BREAKER = CircuitBreaker(DEFAULT_CIRCUIT_BREAKER_THRESHOLD)


def safe_import(
    feature_id: str,
    module_path: str,
    attr_name: Optional[str] = None,
    *,
    display_name: str = "",
    default: Any = None,
) -> Any:
    """
    بارگذاری ایمن یک ماژول یا صفت درون آن:
    در صورت نبود فایل، خطای سینتکسی، نبود کتابخانه جانبی یا هرگونه استثنا، خطا را در
    رجیستری و لاگ ثبت کرده و بدون متوقف کردن برنامه، `default` را برمی‌گرداند.
    """
    try:
        module = importlib.import_module(module_path)
        if attr_name:
            return getattr(module, attr_name)
        return module
    except Exception as exc:
        record_feature_error(
            feature_id,
            exc,
            display_name=display_name or feature_id,
        )
        return default


def safe_call(
    feature_id: str,
    func: Optional[Callable[..., Any]],
    *args: Any,
    default: Any = None,
    display_name: str = "",
    circuit_break: bool = False,
    **kwargs: Any,
) -> Any:
    """
    اجرای ایمن یک تابع یا متد درون بلوک ایزولاسیون:
    - در صورت `func is None` یا غیرقابل‌فراخوانی بودن، بدون خطا `default` برمی‌گرداند.
    - در صورت فعال بودن `circuit_break=True` و باز بودن فیوز (`failure_count >= 3`)،
      فوراً بدون اجرای مجدد تابع و بدون تکرار لاگ، `default` را برمی‌گرداند.
    """
    if func is None or not callable(func):
        return default

    if circuit_break and _DEFAULT_CIRCUIT_BREAKER.is_open(feature_id):
        return default

    try:
        return func(*args, **kwargs)
    except Exception as exc:
        record_feature_error(
            feature_id,
            exc,
            display_name=display_name or feature_id,
        )
        return default


# ===================================================================
# ۵. اشیای خنثی هوشمند (`NullSignal`، `NullFeature` و `NullPluginManager`)
# ===================================================================

class NullSignal:
    """شیء سیگنال خنثی سازگار با متدهای `connect`، `disconnect` و `emit` در PySide6."""

    def connect(self, *args: Any, **kwargs: Any) -> None:
        return None

    def disconnect(self, *args: Any, **kwargs: Any) -> None:
        return None

    def emit(self, *args: Any, **kwargs: Any) -> None:
        return None

    def __bool__(self) -> bool:
        return False


class _NullTrayIcon:
    """شیء خنثی سازگار با `QSystemTrayIcon` جهت پشتیبانی امن از نبود `NotificationManager`."""

    def __init__(self) -> None:
        self.messageClicked = NullSignal()

    def hide(self, *args: Any, **kwargs: Any) -> None:
        return None

    def show(self, *args: Any, **kwargs: Any) -> None:
        return None

    def showMessage(self, *args: Any, **kwargs: Any) -> None:
        return None

    def setIcon(self, *args: Any, **kwargs: Any) -> None:
        return None

    def setContextMenu(self, *args: Any, **kwargs: Any) -> None:
        return None

    def __bool__(self) -> bool:
        return False


def _noop(*_args: Any, **_kwargs: Any) -> None:
    """تابع خنثی مشترک برای متدهای غیرفعال روی `NullFeature`."""
    return None


class NullFeature:
    """
    شیء خنثی هوشمند (Null Object Pattern) برای جایگزینی سرویس‌های غیرحیاتی مانند
    `TourController`، `NotificationManager`، `ToastNotification` و `ShortcutManager`.
    """

    def __init__(self, feature_id: str = "", reason: str = "") -> None:
        self.feature_id: str = str(feature_id or "")
        self.reason: str = str(reason or "")
        self.is_active: bool = False
        self.is_updating: bool = False
        self.is_loaded: bool = False
        self.tray_icon: _NullTrayIcon = _NullTrayIcon()

    def __bool__(self) -> bool:
        return False

    def __call__(self, *args: Any, **kwargs: Any) -> None:
        return None

    def __getattr__(self, name: str) -> Any:
        # حفظ کامل سازگاری با inspect، copy، pickle و متادیتای PySide6
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        if name == "status_message" or name.endswith(_NULL_SIGNAL_SUFFIXES):
            return NullSignal()
        return _noop


class NullPluginManager(NullFeature):
    """
    جایگزین کاملاً سازگار با قرارداد `PluginManager` هنگام خرابی ماژول افزونه‌ها یا فعال بودن Safe Mode.
    تضمین می‌کند هوک‌های گفتگو متن ورودی را دست‌نخورده عبور دهند و هیچ خطایی در لایه API/UI رخ ندهد.
    """

    def __init__(self, feature_id: str = "plugins_engine", reason: str = "") -> None:
        super().__init__(feature_id=feature_id, reason=reason)
        self.plugins_changed = NullSignal()
        self.plugin_error_occurred = NullSignal()

    def get_all_plugins(self) -> List[Any]:
        return []

    def get_sidebar_plugins(self) -> List[Any]:
        return []

    def get_plugin(self, plugin_id: str) -> None:
        _ = plugin_id
        return None

    def discover_plugins(self) -> List[Any]:
        return []

    def load_all_enabled_plugins(self) -> None:
        return None

    def unload_all_plugins(self) -> None:
        return None

    def notify_theme_changed(self, tokens: Any) -> None:
        _ = tokens
        return None

    def handle_unhandled_exception(self, *args: Any) -> bool:
        _ = args
        return False

    def apply_system_prompt_hooks(self, prompt: str) -> str:
        return "" if prompt is None else str(prompt)

    def apply_before_send_hooks(self, user_text: str) -> str:
        return "" if user_text is None else str(user_text)

    def apply_after_response_hooks(self, response_text: str) -> str:
        return "" if response_text is None else str(response_text)

    def collect_ai_tools(self) -> List[Any]:
        return []

    def has_ai_tool(self, tool_name: str) -> bool:
        _ = tool_name
        return False

    def execute_ai_tool(self, name: str, args: Any = None) -> str:
        _ = (name, args)
        return "سیستم افزونه‌ها موقتاً غیرفعال است."

    def create_plugin_settings_widget(self, plugin_id: str) -> None:
        _ = plugin_id
        return None

    def install_from_zip(self, zip_path: str) -> Tuple[bool, str]:
        _ = zip_path
        return False, "سیستم افزونه‌ها موقتاً غیرفعال است."

    def uninstall_plugin(self, plugin_id: str) -> Tuple[bool, str]:
        _ = plugin_id
        return False, "سیستم افزونه‌ها موقتاً غیرفعال است."

    def enable_plugin(self, plugin_id: str) -> bool:
        _ = plugin_id
        return False

    def disable_plugin(self, plugin_id: str) -> bool:
        _ = plugin_id
        return False

    def retry_plugin(self, plugin_id: str) -> bool:
        _ = plugin_id
        return False


# ===================================================================
# ۶. گارد کرش استارتاپ و فعال‌سازی خودکار حالت امن (`StartupCrashGuard`)
# ===================================================================

def _default_startup_guard_file() -> Path:
    """مسیر همیشه قابل‌نوشتن فایل وضعیت گارد استارتاپ درون `%TEMP%/ccr_runtime`."""
    return Path(tempfile.gettempdir()) / "ccr_runtime" / STARTUP_GUARD_FILENAME


def _read_guard_state(path: Path) -> Dict[str, Any]:
    """خواندن ایمن فایل JSON وضعیت گارد استارتاپ؛ در صورت نبود یا خرابی، وضعیت پاک برمی‌گرداند."""
    if not path.is_file():
        return {"in_progress": False, "consecutive_failures": 0}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except Exception:
        pass
    return {"in_progress": False, "consecutive_failures": 0}


def _write_guard_state_atomic(path: Path, payload: Dict[str, Any]) -> None:
    """نوشتن اتمیک فایل وضعیت گارد استارتاپ جهت جلوگیری از خرابی فایل حین کرش ناگهانی."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".ccr_guard_",
            suffix=".tmp",
            dir=str(path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fp:
                fp.write(serialized)
                fp.flush()
            os.replace(tmp_name, str(path))
        except Exception:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            except OSError:
                pass
            path.write_text(serialized, encoding="utf-8")
    except Exception:
        pass


def _inject_disable_gpu_flag() -> None:
    """افزودن ایمن `--disable-gpu` به `QTWEBENGINE_CHROMIUM_FLAGS` بدون پاک کردن فلگ‌های قبلی."""
    current = str(os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "") or "").strip()
    tokens = current.split() if current else []
    if "--disable-gpu" not in tokens:
        tokens.append("--disable-gpu")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(tokens)


def is_safe_mode() -> bool:
    """بررسی فعال بودن حالت امن (Safe Mode) در اجرای جاری برنامه."""
    with _LOCK:
        return _SAFE_MODE_ACTIVE


def get_safe_mode_reason() -> str:
    """دریافت توضیح فارسی علت فعال شدن حالت امن (در صورت فعال بودن)."""
    with _LOCK:
        return _SAFE_MODE_REASON


def begin_startup_guard(
    argv: Optional[Sequence[str]] = None,
    *,
    state_file: Optional[Path] = None,
) -> bool:
    """
    آغاز ردیابی سلامت استارتاپ (باید در ابتدای `main()` و پیش از ساخت `QApplication` اجرا شود):
    ۱. بررسی درخواست صریح `--safe-mode` یا متغیر محیطی `CCR_SAFE_MODE=1`.
    ۲. بررسی فایل وضعیت قبلی: در صورت باقی ماندن `in_progress == True`، شمارنده `consecutive_failures` افزایش می‌یابد.
    ۳. در صورت رسیدن شمارنده به `2` یا بیشتر، حالت امن خودکار فعال شده، `--disable-gpu` تزریق می‌گردد
       و اعلان اطلاع‌رسانی فارسی در صف استارتاپ ثبت می‌شود.
    خروجی: وضعیت نهایی `is_safe_mode()`.
    """
    global _SAFE_MODE_ACTIVE, _SAFE_MODE_REASON

    args = list(argv) if argv is not None else list(sys.argv[1:])
    target_file = Path(state_file) if state_file is not None else _default_startup_guard_file()

    explicit_safe = ("--safe-mode" in args) or (
        str(os.environ.get("CCR_SAFE_MODE", "") or "").strip() == "1"
    )

    prev_state = _read_guard_state(target_file)
    prev_in_progress = bool(prev_state.get("in_progress", False))
    try:
        failures = max(0, int(prev_state.get("consecutive_failures", 0) or 0))
    except (TypeError, ValueError):
        failures = 0

    if prev_in_progress:
        failures += 1

    auto_safe = failures >= AUTO_SAFE_MODE_CRASH_THRESHOLD
    safe_active = bool(explicit_safe or auto_safe)

    if explicit_safe:
        safe_reason = "اجرا با گزینه حالت امن (--safe-mode / CCR_SAFE_MODE)"
    elif auto_safe:
        safe_reason = f"تشخیص {failures} کرش پیاپی در راه‌اندازی‌های قبلی"
    else:
        safe_reason = ""

    with _LOCK:
        _SAFE_MODE_ACTIVE = safe_active
        _SAFE_MODE_REASON = safe_reason

    if safe_active:
        _inject_disable_gpu_flag()
        add_startup_notice(
            "حالت امن (Safe Mode) فعال شد: شتاب‌دهی گرافیکی وب (--disable-gpu) و بارگذاری خودکار افزونه‌ها موقتاً غیرفعال هستند."
        )
        log_resilience_error("startup_guard", f"Safe Mode activated: {safe_reason}")

    _write_guard_state_atomic(
        target_file,
        {
            "in_progress": True,
            "consecutive_failures": failures,
            "safe_mode": safe_active,
            "pid": os.getpid(),
            "started_at": _now_iso(),
        },
    )
    return safe_active


def mark_startup_success(*, state_file: Optional[Path] = None) -> None:
    """ثبت پایان موفق و پایدار استارتاپ (بازنشانی `in_progress=False` و `consecutive_failures=0`)."""
    target_file = Path(state_file) if state_file is not None else _default_startup_guard_file()
    _write_guard_state_atomic(
        target_file,
        {
            "in_progress": False,
            "consecutive_failures": 0,
            "safe_mode": is_safe_mode(),
            "pid": os.getpid(),
            "completed_at": _now_iso(),
        },
    )


def mark_clean_exit(*, state_file: Optional[Path] = None) -> None:
    """ثبت خروج تمیز برنامه (`in_progress=False`) برای جلوگیری از شمارش اشتباهی به‌عنوان کرش."""
    target_file = Path(state_file) if state_file is not None else _default_startup_guard_file()
    prev = _read_guard_state(target_file)
    try:
        prev_failures = max(0, int(prev.get("consecutive_failures", 0) or 0))
    except (TypeError, ValueError):
        prev_failures = 0

    _write_guard_state_atomic(
        target_file,
        {
            "in_progress": False,
            "consecutive_failures": prev_failures,
            "safe_mode": is_safe_mode(),
            "pid": os.getpid(),
            "exited_at": _now_iso(),
        },
    )


class StartupCrashGuard:
    """واسط شیءگرای سبک روی توابع گارد کرش استارتاپ برای استفاده خوانا در تست‌ها و استارتاپ."""

    def __init__(self, state_file: Optional[Path] = None) -> None:
        self.state_file: Optional[Path] = Path(state_file) if state_file is not None else None

    def begin_startup(self, argv: Optional[Sequence[str]] = None) -> bool:
        return begin_startup_guard(argv, state_file=self.state_file)

    def mark_success(self) -> None:
        mark_startup_success(state_file=self.state_file)

    def mark_clean_exit(self) -> None:
        mark_clean_exit(state_file=self.state_file)


# ===================================================================
# ۷. خودترمیمی پایگاه داده SQLite پیش از ایمپورت `data.storage`
# ===================================================================

def _build_unique_corrupt_path(db_file: Path) -> Path:
    """ساخت مسیر یکتا و تاریخ‌دار برای کنار گذاشتن فایل آسیب‌دیده SQLite بدون بازنویسی قبلی‌ها."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = db_file.with_name(f"{db_file.name}.corrupt_{ts}")
    if not base.exists():
        return base
    counter = 2
    while True:
        candidate = db_file.with_name(f"{db_file.name}.corrupt_{ts}_{counter}")
        if not candidate.exists():
            return candidate
        counter += 1


def _quarantine_corrupt_db_file(target_db: Path, reason: str, exc: Optional[BaseException] = None) -> str:
    """انتقال ایمن فایل خراب SQLite به همراه فایل‌های جانبی `-wal` و `-shm` و ثبت اعلان استارتاپ."""
    corrupt_path = _build_unique_corrupt_path(target_db)
    moved_str = ""

    try:
        shutil.move(str(target_db), str(corrupt_path))
        moved_str = str(corrupt_path)
    except OSError as move_err:
        log_resilience_error("sqlite_db", f"Failed to move corrupt database: {move_err}", exc=move_err)
        return ""

    # انتقال فایل‌های جانبی WAL/SHM به کنار فایل قرنطینه‌شده تا دیتابیس جدید پاک ساخته شود
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{target_db}{suffix}")
        if sidecar.exists():
            try:
                shutil.move(str(sidecar), f"{corrupt_path}{suffix}")
            except OSError:
                try:
                    sidecar.unlink()
                except OSError:
                    pass

    record_feature_error(
        "sqlite_db",
        exc if exc is not None else reason,
        display_name="پایگاه داده گفتگوها",
    )
    add_startup_notice(
        "فایل پایگاه داده آسیب دیده بود؛ نسخه آسیب‌دیده کنار گذاشته شد و پایگاه داده جدید به‌صورت خودکار ساخته شد."
    )
    return moved_str


def ensure_sqlite_db_healthy(
    app_root: Path,
    db_path: Optional[Path] = None,
) -> Tuple[bool, str]:
    """
    بررسی سریع سلامت پایگاه داده `data/chat_history.db` پیش از ایمپورت `data.storage`:
    - اگر فایل هنوز وجود ندارد (اولین اجرا): بازگشت `(True, "")`.
    - اجرای `PRAGMA quick_check(1);` با اتصال کوتاه و بستن قطعی آن در `finally`.
    - در صورت خرابی فایل یا `sqlite3.DatabaseError`:
      فایل آسیب‌دیده به `chat_history.db.corrupt_<timestamp>` منتقل شده و `(False, corrupt_path)` برگردانده می‌شود.
    """
    target_db = (
        Path(db_path).resolve()
        if db_path is not None
        else (Path(app_root).resolve() / "data" / "chat_history.db")
    )

    if not target_db.is_file():
        return True, ""

    is_corrupt = False
    corrupt_reason = ""
    caught_exc: Optional[BaseException] = None
    conn: Optional[sqlite3.Connection] = None

    try:
        conn = sqlite3.connect(str(target_db), timeout=3.0)
        cursor = conn.execute("PRAGMA quick_check(1);")
        row = cursor.fetchone()
        if row is None or str(row[0]).strip().lower() != "ok":
            is_corrupt = True
            corrupt_reason = f"PRAGMA quick_check failed: {row}"
    except sqlite3.OperationalError as op_exc:
        lower_msg = str(op_exc).lower()
        # قفل موقت از فرآیند دیگر به معنای خرابی فایل نیست
        if "locked" in lower_msg or "busy" in lower_msg:
            log_resilience_error("sqlite_db", f"Database busy during startup check: {op_exc}", exc=op_exc)
            return True, ""
        is_corrupt = True
        corrupt_reason = str(op_exc)
        caught_exc = op_exc
    except sqlite3.DatabaseError as db_exc:
        is_corrupt = True
        corrupt_reason = str(db_exc)
        caught_exc = db_exc
    except Exception as exc:
        log_resilience_error("sqlite_db", f"Unexpected error during DB health check: {exc}", exc=exc)
        return True, ""
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    if not is_corrupt:
        return True, ""

    moved_path = _quarantine_corrupt_db_file(target_db, corrupt_reason, exc=caught_exc)
    return False, moved_path


# ===================================================================
# ۸. سازنده ویجت جایگزین فارسی استاندارد Qt 6 (ایمپورت تنبل PySide6)
# ===================================================================

def _get_safe_degraded_palette() -> Dict[str, str]:
    """استخراج ایمن پالت تم فعال از `ui.widgets` با پشتیبان مستقل در صورت آسیب دیدن `ui.widgets`."""
    fallback = {
        "bg": "#18181f",
        "panel": "#212128",
        "border": "#33333d",
        "text": "#f1f1f1",
        "muted": "#9a9aa5",
        "hover": "#2c2c36",
        "accent": "#e5383b",
        "accent_hover": "#ff4d4f",
        "accent_pressed": "#b3252a",
        "panel_rgb": "33, 33, 40",
        "text_rgb": "241, 241, 241",
        "accent_rgb": "229, 56, 59",
    }
    try:
        from ui.widgets import get_theme_palette  # ایمپورت تنبل صرفاً در زمان نمایش ویجت
        pal = get_theme_palette()
        if isinstance(pal, dict):
            merged = dict(fallback)
            merged.update({k: str(v) for k, v in pal.items() if v is not None})
            return merged
    except Exception:
        pass
    return fallback


def _get_degraded_widget_class() -> type:
    """
    تعریف تنبل و تک‌بار کلاس `DegradedFeatureWidget(QFrame)`:
    ایمپورت `PySide6` منحصراً درون این تابع انجام می‌شود تا `core/resilience.py` در زمان ایمپورت
    کاملاً عاری از وابستگی گرافیکی باقی بماند.
    """
    global _DEGRADED_WIDGET_CLASS
    if _DEGRADED_WIDGET_CLASS is not None:
        return _DEGRADED_WIDGET_CLASS

    from PySide6.QtCore import Qt, Signal
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import (
        QFrame,
        QHBoxLayout,
        QLabel,
        QPlainTextEdit,
        QPushButton,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )

    class DegradedFeatureWidget(QFrame):
        """
        کارت راهنمای فارسی جایگزین برای بخش‌های آسیب‌دیده (`AssessmentPanel`، `PluginsPanel`،
        `UpdatePanel` و `SettingsDrawer`) با سازگاری ۱۰۰٪ سیگنال‌ها و متدها.
        """

        # سیگنال‌های سازگار با تمامی ۴ پنل میزبان در MainWindow و کنترلرها
        close_requested = Signal()
        back_to_chat_requested = Signal()
        profile_updated = Signal(dict)
        open_plugin_panel_requested = Signal(str)
        status_message = Signal(str, str)
        update_apply_requested = Signal(str, bool)
        ui_font_changed = Signal(str)
        ui_font_size_changed = Signal(int)
        chat_font_changed = Signal(str)
        chat_font_size_changed = Signal(int)
        theme_mode_changed = Signal(str)
        accent_color_changed = Signal(str)
        api_keys_updated = Signal()
        assessment_requested = Signal()
        tour_requested = Signal()
        open_requested = Signal()
        memory_enabled_changed = Signal(bool)
        memory_manual_sync_requested = Signal()
        memory_manual_saved = Signal(str)
        memory_cleared = Signal()

        def __init__(
            self,
            feature_id: str,
            title_fa: str,
            error_summary: str = "",
            error_detail: str = "",
            parent: Optional[QWidget] = None,
        ) -> None:
            super().__init__(parent)
            self.feature_id: str = str(feature_id or "")
            self.title_fa: str = str(title_fa or feature_id or "این بخش")
            self.error_summary: str = str(error_summary or "").strip()
            self.error_detail: str = str(error_detail or "").strip()

            # صفت سازگار با محاسبه‌گر عرض کشوی سمت چپ در MainWindow
            self.content_widget: QWidget = self

            self.setObjectName("degradedFeaturePanel")
            self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            self.setMinimumWidth(0)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

            self._build_ui()
            self.apply_theme()

        def _build_ui(self) -> None:
            outer_layout = QVBoxLayout(self)
            outer_layout.setContentsMargins(14, 16, 14, 16)
            outer_layout.setSpacing(12)

            self._card = QFrame(self)
            self._card.setObjectName("degradedCard")
            self._card.setMinimumWidth(0)
            self._card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

            card_layout = QVBoxLayout(self._card)
            card_layout.setContentsMargins(16, 18, 16, 16)
            card_layout.setSpacing(10)

            self._icon_label = QLabel("⚠️", self._card)
            self._icon_label.setObjectName("degradedIcon")
            self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(self._icon_label)

            self._title_label = QLabel(f"بخش «{self.title_fa}» موقتاً در دسترس نیست", self._card)
            self._title_label.setObjectName("degradedTitle")
            self._title_label.setWordWrap(True)
            self._title_label.setMinimumWidth(0)
            self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(self._title_label)

            self._desc_label = QLabel(
                "فایل یا وابستگی این بخش دچار مشکل شده است، اما سایر قابلیت‌های برنامه به‌صورت عادی و ایمن کار می‌کنند.",
                self._card,
            )
            self._desc_label.setObjectName("degradedDesc")
            self._desc_label.setWordWrap(True)
            self._desc_label.setMinimumWidth(0)
            self._desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(self._desc_label)

            btn_row = QHBoxLayout()
            btn_row.setContentsMargins(0, 4, 0, 0)
            btn_row.setSpacing(8)

            self._btn_toggle_details = QPushButton("نمایش جزئیات فنی", self._card)
            self._btn_toggle_details.setObjectName("degradedDetailsBtn")
            self._btn_toggle_details.setCheckable(True)
            self._btn_toggle_details.setChecked(False)
            self._btn_toggle_details.setCursor(Qt.CursorShape.PointingHandCursor)
            self._btn_toggle_details.setMinimumWidth(0)
            self._btn_toggle_details.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._btn_toggle_details.toggled.connect(self._on_toggle_details)

            self._btn_close = QPushButton("بستن / بازگشت", self._card)
            self._btn_close.setObjectName("degradedCloseBtn")
            self._btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
            self._btn_close.setMinimumWidth(0)
            self._btn_close.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._btn_close.clicked.connect(self._on_close_or_back)

            btn_row.addWidget(self._btn_toggle_details, stretch=1)
            btn_row.addWidget(self._btn_close, stretch=1)
            card_layout.addLayout(btn_row)

            # کادر جزئیات فنی (چپ‌چین، Monospace، فقط‌خواندنی و به‌صورت پیش‌فرض مخفی)
            self._details_edit = QPlainTextEdit(self._card)
            self._details_edit.setObjectName("degradedDetailsBox")
            self._details_edit.setReadOnly(True)
            self._details_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            self._details_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
            self._details_edit.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._details_edit.setMinimumWidth(0)
            self._details_edit.setMinimumHeight(130)
            self._details_edit.setMaximumHeight(240)
            self._details_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

            mono_font = QFont()
            mono_font.setFamily("Consolas")
            mono_font.setStyleHint(QFont.StyleHint.Monospace)
            mono_font.setPointSize(9)
            self._details_edit.setFont(mono_font)

            detail_parts: List[str] = []
            if self.error_summary:
                detail_parts.append(f"Summary: {self.error_summary}")
            if self.error_detail:
                detail_parts.append(self.error_detail)
            detail_parts.append(f"Log file: {get_resilience_log_path()}")
            self._details_edit.setPlainText("\n\n".join(detail_parts))
            self._details_edit.hide()
            card_layout.addWidget(self._details_edit)

            outer_layout.addWidget(self._card)
            outer_layout.addStretch(1)

        def _on_toggle_details(self, checked: bool) -> None:
            is_open = bool(checked)
            self._details_edit.setVisible(is_open)
            self._btn_toggle_details.setText("مخفی کردن جزئیات فنی" if is_open else "نمایش جزئیات فنی")

        def _on_close_or_back(self) -> None:
            self.close_requested.emit()
            self.back_to_chat_requested.emit()

        def apply_theme(self, *args: Any, **kwargs: Any) -> None:
            """اعمال QSS استاندارد Qt 6 هماهنگ با پالت تم فعال (بدون ویژگی‌های نامعتبر)."""
            _ = kwargs
            pal = args[0] if (args and isinstance(args[0], dict)) else _get_safe_degraded_palette()
            self.setStyleSheet(f"""
                QFrame#degradedFeaturePanel {{
                    background-color: transparent;
                    border: none;
                }}
                QFrame#degradedCard {{
                    background-color: rgba({pal['panel_rgb']}, 0.88);
                    border: 1px solid rgba(245, 158, 11, 0.45);
                    border-radius: 12px;
                }}
                QLabel#degradedIcon {{
                    font-size: 26px;
                    background: transparent;
                    border: none;
                }}
                QLabel#degradedTitle {{
                    color: {pal['text']};
                    font-size: 13.5px;
                    font-weight: bold;
                    background: transparent;
                    border: none;
                }}
                QLabel#degradedDesc {{
                    color: {pal['muted']};
                    font-size: 12px;
                    background: transparent;
                    border: none;
                }}
                QPushButton#degradedDetailsBtn {{
                    background-color: rgba({pal['text_rgb']}, 0.08);
                    color: {pal['text']};
                    border: 1px solid {pal['border']};
                    border-radius: 8px;
                    padding: 7px 10px;
                    font-size: 11.5px;
                    font-weight: bold;
                }}
                QPushButton#degradedDetailsBtn:hover {{
                    background-color: {pal['hover']};
                    border: 1px solid {pal['accent']};
                }}
                QPushButton#degradedCloseBtn {{
                    background-color: {pal['accent']};
                    color: #ffffff;
                    border: none;
                    border-radius: 8px;
                    padding: 7px 10px;
                    font-size: 11.5px;
                    font-weight: bold;
                }}
                QPushButton#degradedCloseBtn:hover {{
                    background-color: {pal['accent_hover']};
                }}
                QPushButton#degradedCloseBtn:pressed {{
                    background-color: {pal['accent_pressed']};
                }}
                QPlainTextEdit#degradedDetailsBox {{
                    background-color: {pal['bg']};
                    color: {pal['text']};
                    border: 1px solid {pal['border']};
                    border-radius: 8px;
                    padding: 8px;
                }}
            """)

        # متدهای سازگار معکوس (No-op ایمن برای هر ۴ پنل جایگزین‌شده)
        def reload_theme(self, *args: Any, **kwargs: Any) -> None:
            self.apply_theme(*args, **kwargs)

        def shutdown(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def refresh_plugins(self) -> None:
            return None

        def refresh_current_version_info(self) -> None:
            return None

        def set_assessment_active(self, active: bool) -> None:
            _ = active

        def refresh_memory_display(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def refresh_export_path(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def set_memory_syncing(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def toggle_drawer(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def open_panel(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def close_panel(self, *args: Any, **kwargs: Any) -> None:
            self.close_requested.emit()

        def is_expanded(self) -> bool:
            return False

        def sync_width(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def update_icons(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def set_theme_from_shortcut(self, *args: Any) -> None:
            _ = args

        def toggle_theme_from_shortcut(self) -> None:
            return None

        def step_ui_font(self, *args: Any) -> None:
            _ = args

        def step_chat_font(self, *args: Any) -> None:
            _ = args

        def set_busy(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def show_error(self, *args: Any) -> None:
            _ = args

        def clear_error(self) -> None:
            return None

    _DEGRADED_WIDGET_CLASS = DegradedFeatureWidget
    return _DEGRADED_WIDGET_CLASS


def create_degraded_feature_widget(
    feature_id: str,
    title_fa: str,
    error_summary: str = "",
    error_detail: str = "",
    parent: Optional[Any] = None,
) -> Any:
    """
    ساخت ایمن یک ویجت جایگزین فارسی (`DegradedFeatureWidget`) برای نمایش به جای پنل‌های آسیب‌دیده.
    ایمپورت `PySide6` به‌صورت تنبل صرفاً در زمان فراخوانی همین تابع انجام می‌شود.
    """
    widget_cls = _get_degraded_widget_class()
    return widget_cls(
        feature_id=feature_id,
        title_fa=title_fa,
        error_summary=error_summary,
        error_detail=error_detail,
        parent=parent,
    )


__all__ = [
    "RESILIENCE_LOGGER_NAME",
    "RESILIENCE_LOG_FILENAME",
    "STARTUP_GUARD_FILENAME",
    "DEFAULT_CIRCUIT_BREAKER_THRESHOLD",
    "AUTO_SAFE_MODE_CRASH_THRESHOLD",
    "FeatureHealthRecord",
    "CircuitBreaker",
    "NullSignal",
    "NullFeature",
    "NullPluginManager",
    "StartupCrashGuard",
    "_resolve_writable_log_dir",
    "get_resilience_log_path",
    "log_resilience_error",
    "record_feature_ok",
    "record_feature_error",
    "record_feature_safe_mode_disabled",
    "is_feature_healthy",
    "get_feature_record",
    "get_degraded_features",
    "get_health_summary_text",
    "add_startup_notice",
    "consume_startup_notices",
    "safe_import",
    "safe_call",
    "is_safe_mode",
    "get_safe_mode_reason",
    "begin_startup_guard",
    "mark_startup_success",
    "mark_clean_exit",
    "ensure_sqlite_db_healthy",
    "create_degraded_feature_widget",
]