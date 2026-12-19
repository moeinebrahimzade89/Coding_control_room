from __future__ import annotations

import datetime as dt
import json
import time
import uuid
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.plugin_api import BasePlugin, PluginContext

PREFS_KEY = "time_coach_prefs"
USAGE_KEY = "time_coach_usage"
TIMERS_KEY = "time_coach_timers"

DEFAULT_PREFS: Dict[str, Any] = {
    "track_enabled": True,
    "daily_limit_minutes": 120,
    "break_reminder_minutes": 45,
    "alert_cooldown_minutes": 30,
    "notifications_enabled": True,
    "last_limit_alert_ts": 0.0,
}

FA_WEEKDAYS: Dict[int, str] = {
    0: "دوشنبه",
    1: "سه‌شنبه",
    2: "چهارشنبه",
    3: "پنجشنبه",
    4: "جمعه",
    5: "شنبه",
    6: "یکشنبه",
}

PERIOD_NAMES: List[str] = ["صبح", "ظهر", "بعدازظهر", "عصر", "شب"]


def _safe_int(value: Any, default: int = 0, minimum: Optional[int] = None, maximum: Optional[int] = None) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    if minimum is not None and number < minimum:
        number = minimum
    if maximum is not None and number > maximum:
        number = maximum
    return number


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _format_duration(seconds: Any) -> str:
    total = _safe_int(seconds, 0, 0)
    if total < 60:
        return f"{total} ثانیه"
    minutes = total // 60
    hours = minutes // 60
    remaining_minutes = minutes % 60
    if hours > 0 and remaining_minutes > 0:
        return f"{hours} ساعت و {remaining_minutes} دقیقه"
    if hours > 0:
        return f"{hours} ساعت"
    return f"{remaining_minutes} دقیقه"


def _period_name(hour: int) -> str:
    if 5 <= hour < 11:
        return "صبح"
    if 11 <= hour < 14:
        return "ظهر"
    if 14 <= hour < 18:
        return "بعدازظهر"
    if 18 <= hour < 22:
        return "عصر"
    return "شب"


def _date_key(date_value: dt.date) -> str:
    return date_value.strftime("%Y-%m-%d")


def _weekday_fa(date_key: str) -> str:
    try:
        parsed = dt.datetime.strptime(date_key, "%Y-%m-%d").date()
        return FA_WEEKDAYS.get(parsed.weekday(), date_key)
    except Exception:
        return date_key


class TimeCoachPlugin(BasePlugin):
    def __init__(self) -> None:
        super().__init__()
        self._context: Optional[PluginContext] = None
        self._widget: Optional[QWidget] = None
        self._settings_widget: Optional[QWidget] = None
        self._usage_timer: Optional[QTimer] = None
        self._ui_timer: Optional[QTimer] = None
        self._prefs: Dict[str, Any] = dict(DEFAULT_PREFS)
        self._usage: Dict[str, Any] = {}
        self._timers: List[Dict[str, Any]] = []
        self._dirty = False
        self._last_save = 0.0
        self._ui_tick_count = 0
        self._session_start_ts: Optional[float] = None
        self._last_break_alert_ts = 0.0
        self._timer_labels: Dict[str, QLabel] = {}
        self._timer_list_layout: Optional[QVBoxLayout] = None
        self._today_label: Optional[QLabel] = None
        self._active_label: Optional[QLabel] = None
        self._alert_label: Optional[QLabel] = None
        self._report_label: Optional[QLabel] = None
        self._progress: Optional[QProgressBar] = None
        self._timer_name_edit: Optional[QLineEdit] = None
        self._timer_minutes: Optional[QSpinBox] = None
        self._settings_track: Optional[QCheckBox] = None
        self._settings_limit: Optional[QSpinBox] = None
        self._settings_break: Optional[QSpinBox] = None
        self._settings_cooldown: Optional[QSpinBox] = None
        self._settings_notify: Optional[QCheckBox] = None

    def on_load(self, context: PluginContext) -> None:
        try:
            self.context = context
            self._context = context
            self._load_state()
            self._tick_timers(allow_notify=True)
            self._start_timers()
        except Exception as exc:
            try:
                context.log_error(f"TimeCoach on_load failed: {exc}")
            except Exception:
                return

    def on_unload(self) -> None:
        try:
            self._save_state()
        except Exception as exc:
            if self._context is not None:
                try:
                    self._context.log_error(f"TimeCoach on_unload save failed: {exc}")
                except Exception:
                    self._context = None
        for timer in (self._usage_timer, self._ui_timer):
            if timer is not None:
                try:
                    timer.stop()
                except Exception:
                    timer = None
        self._usage_timer = None
        self._ui_timer = None
        self._widget = None
        self._settings_widget = None
        self._context = None
        self.context = None

    def _start_timers(self) -> None:
        if self._usage_timer is None:
            self._usage_timer = QTimer()
            self._usage_timer.setInterval(1000)
            self._usage_timer.timeout.connect(self._on_usage_tick)
            self._usage_timer.start()
        if self._ui_timer is None:
            self._ui_timer = QTimer()
            self._ui_timer.setInterval(1000)
            self._ui_timer.timeout.connect(self._on_ui_tick)
            self._ui_timer.start()

    def _load_state(self) -> None:
        if self._context is None:
            return

        raw_prefs = self._context.get_setting(PREFS_KEY, {})
        prefs = dict(DEFAULT_PREFS)
        if isinstance(raw_prefs, dict):
            prefs["track_enabled"] = _safe_bool(raw_prefs.get("track_enabled"), True)
            prefs["daily_limit_minutes"] = _safe_int(raw_prefs.get("daily_limit_minutes"), 120, 0, 1440)
            prefs["break_reminder_minutes"] = _safe_int(raw_prefs.get("break_reminder_minutes"), 45, 0, 240)
            prefs["alert_cooldown_minutes"] = _safe_int(raw_prefs.get("alert_cooldown_minutes"), 30, 1, 240)
            prefs["notifications_enabled"] = _safe_bool(raw_prefs.get("notifications_enabled"), True)
            prefs["last_limit_alert_ts"] = _safe_float(raw_prefs.get("last_limit_alert_ts"), 0.0)
        self._prefs = prefs

        raw_usage = self._context.get_setting(USAGE_KEY, {})
        usage: Dict[str, Any] = {}
        if isinstance(raw_usage, dict):
            for key, value in raw_usage.items():
                if not isinstance(key, str) or not isinstance(value, dict):
                    continue
                total = _safe_int(value.get("total"), 0, 0)
                raw_hours = value.get("hours", [])
                hours: List[int] = []
                for index in range(24):
                    if isinstance(raw_hours, list) and index < len(raw_hours):
                        hours.append(_safe_int(raw_hours[index], 0, 0))
                    else:
                        hours.append(0)
                usage[key] = {"total": total, "hours": hours}
        self._usage = usage

        raw_timers = self._context.get_setting(TIMERS_KEY, [])
        timers: List[Dict[str, Any]] = []
        if isinstance(raw_timers, list):
            for item in raw_timers[:100]:
                if not isinstance(item, dict):
                    continue
                duration = _safe_int(item.get("duration_seconds"), 25 * 60, 1, 86400)
                remaining = _safe_int(item.get("remaining_seconds"), duration, 0, duration)
                running = _safe_bool(item.get("running"), False)
                if running and remaining <= 0:
                    running = False
                timers.append(
                    {
                        "id": str(item.get("id") or uuid.uuid4().hex),
                        "name": str(item.get("name") or "تایمر")[:60],
                        "duration_seconds": duration,
                        "remaining_seconds": remaining,
                        "running": running,
                        "last_tick": _safe_float(item.get("last_tick"), time.time()),
                        "created_ts": _safe_float(item.get("created_ts"), time.time()),
                        "notified": _safe_bool(item.get("notified"), False),
                    }
                )
        self._timers = timers
        self._dirty = False
        self._last_save = time.time()

    def _on_usage_tick(self) -> None:
        try:
            self._tick_usage()
            self._maybe_save_periodic()
        except Exception as exc:
            if self._context is not None:
                try:
                    self._context.log_error(f"TimeCoach usage tick failed: {exc}")
                except Exception:
                    return

    def _on_ui_tick(self) -> None:
        try:
            self._tick_timers(allow_notify=True)
            self._ui_tick_count += 1
            self._update_ui()
            self._update_timer_labels()
            if self._ui_tick_count % 10 == 0:
                self._refresh_report()
            self._maybe_save_periodic()
        except Exception as exc:
            if self._context is not None:
                try:
                    self._context.log_error(f"TimeCoach UI tick failed: {exc}")
                except Exception:
                    return

    def _tick_usage(self) -> None:
        if not _safe_bool(self._prefs.get("track_enabled"), True):
            return
        app = QApplication.instance()
        if app is not None and app.applicationState() != Qt.ApplicationState.ApplicationActive:
            self._session_start_ts = None
            return

        now_dt = dt.datetime.now()
        key = _date_key(now_dt.date())
        day = self._ensure_day(key)
        day["total"] = _safe_int(day.get("total"), 0, 0) + 1
        hours = day.get("hours")
        if not isinstance(hours, list) or len(hours) < 24:
            hours = [0] * 24
            day["hours"] = hours
        hour_index = now_dt.hour
        hours[hour_index] = _safe_int(hours[hour_index], 0, 0) + 1
        self._dirty = True

        now_ts = time.time()
        if self._session_start_ts is None:
            self._session_start_ts = now_ts

        break_minutes = _safe_int(self._prefs.get("break_reminder_minutes"), 45, 0, 240)
        if (
            break_minutes > 0
            and now_ts - self._session_start_ts >= break_minutes * 60
            and now_ts - self._last_break_alert_ts >= break_minutes * 60
        ):
            if _safe_bool(self._prefs.get("notifications_enabled"), True) and self._context is not None:
                self._context.notify(
                    f"زمان استراحت رسیده است. {break_minutes} دقیقه از جلسه فعال گذشته است.",
                    "info",
                )
            self._last_break_alert_ts = now_ts
            self._session_start_ts = now_ts

        self._maybe_limit_alert()

    def _maybe_limit_alert(self) -> None:
        limit_minutes = _safe_int(self._prefs.get("daily_limit_minutes"), 120, 0, 1440)
        if limit_minutes <= 0 or not _safe_bool(self._prefs.get("notifications_enabled"), True):
            return
        if self._today_total() < limit_minutes * 60:
            return
        now_ts = time.time()
        last_alert = _safe_float(self._prefs.get("last_limit_alert_ts"), 0.0)
        cooldown_minutes = _safe_int(self._prefs.get("alert_cooldown_minutes"), 30, 1, 240)
        if now_ts - last_alert < cooldown_minutes * 60:
            return
        if self._context is not None:
            self._context.notify(
                f"به سقف روزانه {_format_duration(limit_minutes * 60)} رسیده‌اید. بهتر است استراحت کنید.",
                "warning",
            )
        self._prefs["last_limit_alert_ts"] = now_ts
        self._dirty = True

    def _tick_timers(self, allow_notify: bool = True) -> None:
        now_ts = time.time()
        changed = False
        for timer in self._timers:
            if not isinstance(timer, dict):
                continue
            if not _safe_bool(timer.get("running"), False):
                continue
            last_tick = _safe_float(timer.get("last_tick"), now_ts)
            delta = max(0, int(now_ts - last_tick))
            if delta <= 0:
                timer["last_tick"] = now_ts
                continue
            remaining = _safe_int(timer.get("remaining_seconds"), 0, 0) - delta
            if remaining <= 0:
                remaining = 0
                timer["running"] = False
                if not _safe_bool(timer.get("notified"), False):
                    timer["notified"] = True
                    if (
                        allow_notify
                        and self._context is not None
                        and _safe_bool(self._prefs.get("notifications_enabled"), True)
                    ):
                        self._context.notify(
                            f"تایمر «{str(timer.get('name') or 'تایمر')}» به پایان رسید.",
                            "success",
                        )
            timer["remaining_seconds"] = remaining
            timer["last_tick"] = now_ts
            changed = True
        if changed:
            self._dirty = True

    def _maybe_save_periodic(self) -> None:
        if self._dirty and self._context is not None and time.time() - self._last_save >= 30:
            self._save_state()

    def _save_state(self) -> None:
        if self._context is None:
            return
        try:
            self._prune_usage()
        except Exception as exc:
            self._context.log_error(f"TimeCoach prune failed: {exc}")
        try:
            if not self._context.set_setting(PREFS_KEY, self._prefs):
                self._context.log_error("TimeCoach prefs save returned false.")
        except Exception as exc:
            self._context.log_error(f"TimeCoach prefs save failed: {exc}")
        try:
            if not self._context.set_setting(USAGE_KEY, self._usage):
                self._context.log_error("TimeCoach usage save returned false.")
        except Exception as exc:
            self._context.log_error(f"TimeCoach usage save failed: {exc}")
        try:
            if not self._context.set_setting(TIMERS_KEY, self._timers):
                self._context.log_error("TimeCoach timers save returned false.")
        except Exception as exc:
            self._context.log_error(f"TimeCoach timers save failed: {exc}")
        self._dirty = False
        self._last_save = time.time()

    def _prune_usage(self) -> None:
        cutoff = dt.date.today() - dt.timedelta(days=120)
        for key in list(self._usage.keys()):
            try:
                parsed = dt.datetime.strptime(key, "%Y-%m-%d").date()
            except Exception:
                self._usage.pop(key, None)
                continue
            if parsed < cutoff:
                self._usage.pop(key, None)

    def _ensure_day(self, key: str) -> Dict[str, Any]:
        day = self._usage.get(key)
        if not isinstance(day, dict):
            day = {"total": 0, "hours": [0] * 24}
            self._usage[key] = day
            return day
        day["total"] = _safe_int(day.get("total"), 0, 0)
        raw_hours = day.get("hours")
        hours: List[int] = []
        for index in range(24):
            if isinstance(raw_hours, list) and index < len(raw_hours):
                hours.append(_safe_int(raw_hours[index], 0, 0))
            else:
                hours.append(0)
        day["hours"] = hours
        return day

    def _get_day_total(self, key: str) -> int:
        day = self._usage.get(key)
        if not isinstance(day, dict):
            return 0
        return _safe_int(day.get("total"), 0, 0)

    def _today_total(self) -> int:
        return _safe_int(self._ensure_day(_date_key(dt.date.today())).get("total"), 0, 0)

    def _get_last_days(self, count: int) -> List[str]:
        today = dt.date.today()
        result: List[str] = []
        for offset in range(count - 1, -1, -1):
            result.append(_date_key(today - dt.timedelta(days=offset)))
        return result

    def _aggregate_hours(self, keys: List[str]) -> List[int]:
        result = [0] * 24
        for key in keys:
            day = self._usage.get(key)
            if not isinstance(day, dict):
                continue
            hours = day.get("hours")
            if not isinstance(hours, list):
                continue
            for index in range(min(24, len(hours))):
                result[index] += _safe_int(hours[index], 0, 0)
        return result

    def _peak_period_from_hours(self, hours: List[int]) -> str:
        totals = {name: 0 for name in PERIOD_NAMES}
        for index in range(24):
            value = _safe_int(hours[index], 0, 0) if index < len(hours) else 0
            totals[_period_name(index)] += value
        if max(totals.values(), default=0) <= 0:
            return "نامشخص"
        return max(totals, key=lambda name: totals[name])

    def _period_totals_for_keys(self, keys: List[str]) -> Dict[str, int]:
        totals = {name: 0 for name in PERIOD_NAMES}
        hours = self._aggregate_hours(keys)
        for index in range(24):
            totals[_period_name(index)] += _safe_int(hours[index], 0, 0)
        return totals

    def _format_period_totals(self, totals: Dict[str, int]) -> str:
        parts: List[str] = []
        for name in PERIOD_NAMES:
            parts.append(f"{name}: {_format_duration(totals.get(name, 0))}")
        return "، ".join(parts)

    def _build_report_text(self) -> str:
        today_key = _date_key(dt.date.today())
        week_keys = self._get_last_days(7)
        today_total = self._get_day_total(today_key)
        week_total = sum(self._get_day_total(key) for key in week_keys)
        max_key: Optional[str] = None
        max_total = 0
        for key in week_keys:
            total = self._get_day_total(key)
            if total > max_total:
                max_total = total
                max_key = key
        today_hours = self._ensure_day(today_key).get("hours", [0] * 24)
        week_hours = self._aggregate_hours(week_keys)
        today_peak = self._peak_period_from_hours(today_hours if isinstance(today_hours, list) else [0] * 24)
        week_peak = self._peak_period_from_hours(week_hours)
        lines: List[str] = [
            f"گزارش امروز: {_format_duration(today_total)}",
            f"گزارش ۷ روز اخیر: {_format_duration(week_total)}",
            f"پرکارترین بازه امروز: {today_peak}",
            f"پرکارترین بازه ۷ روز اخیر: {week_peak}",
            f"الگوی امروز: {self._format_period_totals(self._period_totals_for_keys([today_key]))}",
            f"الگوی ۷ روز اخیر: {self._format_period_totals(self._period_totals_for_keys(week_keys))}",
        ]
        if max_key is not None and max_total > 0:
            lines.insert(
                2,
                f"بیشترین استفاده در ۷ روز: {_weekday_fa(max_key)} ({max_key}) با {_format_duration(max_total)}",
            )
        active_count = sum(1 for item in self._timers if isinstance(item, dict) and _safe_bool(item.get("running"), False))
        lines.append(f"تایمرهای در حال اجرا: {active_count}")
        return "\n".join(lines)

    def _get_usage_summary_dict(self) -> Dict[str, Any]:
        today_key = _date_key(dt.date.today())
        week_keys = self._get_last_days(7)
        today_total = self._get_day_total(today_key)
        week_total = sum(self._get_day_total(key) for key in week_keys)
        last_days: List[Dict[str, Any]] = []
        for key in week_keys:
            total = self._get_day_total(key)
            last_days.append(
                {
                    "date": key,
                    "weekday": _weekday_fa(key),
                    "seconds": total,
                    "human": _format_duration(total),
                }
            )
        timer_items: List[Dict[str, Any]] = []
        for item in self._timers:
            if not isinstance(item, dict):
                continue
            timer_items.append(
                {
                    "name": str(item.get("name") or "تایمر"),
                    "remaining_seconds": _safe_int(item.get("remaining_seconds"), 0, 0),
                    "remaining_human": _format_duration(item.get("remaining_seconds")),
                    "running": _safe_bool(item.get("running"), False),
                }
            )
        return {
            "today": {"seconds": today_total, "human": _format_duration(today_total)},
            "week": {"seconds": week_total, "human": _format_duration(week_total)},
            "last_7_days": last_days,
            "peak_period_today": self._peak_period_from_hours(
                self._ensure_day(today_key).get("hours", [0] * 24)
            ),
            "peak_period_week": self._peak_period_from_hours(self._aggregate_hours(week_keys)),
            "pattern_today": self._period_totals_for_keys([today_key]),
            "pattern_week": self._period_totals_for_keys(week_keys),
            "daily_limit_minutes": _safe_int(self._prefs.get("daily_limit_minutes"), 120, 0, 1440),
            "timers": timer_items,
        }

    def _build_ai_context_text(self) -> str:
        summary = self._get_usage_summary_dict()
        return (
            "وضعیت مصرف زمان کاربر در CCR برای هماهنگی مربی هوش مصنوعی:\n"
            + json.dumps(summary, ensure_ascii=False, indent=2)
            + "\nدر صورت نیاز می‌توانی با ابزارهای time_coach_* گزارش بگیری یا تایمر بسازی."
        )

    def _make_label(self, text: str, object_name: str = "") -> QLabel:
        label = QLabel(text)
        if object_name:
            label.setObjectName(object_name)
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return label

    def create_widget(self, context: PluginContext) -> Optional[QWidget]:
        try:
            self.context = context
            self._context = context
            root = QWidget()
            root.setObjectName("timeCoachRoot")
            root.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            root.setMinimumWidth(0)
            root.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

            layout = QVBoxLayout(root)
            layout.setContentsMargins(6, 6, 6, 6)
            layout.setSpacing(8)

            layout.addWidget(self._make_label("مربی زمان CCR", "titleLabel"))
            layout.addWidget(
                self._make_label(
                    "مصرف CCR، تایمرها، گزارش روزانه و هفتگی و هماهنگی با مربی هوش مصنوعی.",
                    "mutedLabel",
                )
            )

            card = QFrame()
            card.setObjectName("card")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 8, 8, 8)
            card_layout.setSpacing(6)

            self._today_label = self._make_label("امروز: 0 ثانیه")
            self._active_label = self._make_label("تایمر فعال: 0", "mutedLabel")
            self._progress = QProgressBar()
            self._progress.setMinimumWidth(0)
            self._progress.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._progress.setMaximum(1)
            self._progress.setValue(0)
            self._progress.setFormat("%p%")
            self._alert_label = self._make_label("", "alertLabel")
            self._alert_label.setVisible(False)

            card_layout.addWidget(self._today_label)
            card_layout.addWidget(self._active_label)
            card_layout.addWidget(self._progress)
            card_layout.addWidget(self._alert_label)
            layout.addWidget(card)

            layout.addWidget(self._make_label("تایمرها", "sectionLabel"))

            self._timer_name_edit = QLineEdit()
            self._timer_name_edit.setPlaceholderText("نام تایمر، مثلاً تمرکز ۲۵ دقیقه")
            self._timer_name_edit.setMinimumWidth(0)
            self._timer_name_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            layout.addWidget(self._timer_name_edit)

            timer_form = QHBoxLayout()
            timer_form.setSpacing(6)
            self._timer_minutes = QSpinBox()
            self._timer_minutes.setRange(1, 1440)
            self._timer_minutes.setValue(25)
            self._timer_minutes.setSuffix(" دقیقه")
            self._timer_minutes.setMinimumWidth(0)
            self._timer_minutes.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            add_timer_btn = QPushButton("افزودن")
            add_timer_btn.setObjectName("primaryButton")
            add_timer_btn.setMinimumWidth(0)
            add_timer_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            add_timer_btn.clicked.connect(self._on_add_timer_clicked)
            timer_form.addWidget(self._timer_minutes, 1)
            timer_form.addWidget(add_timer_btn, 1)
            layout.addLayout(timer_form)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setMinimumHeight(80)
            scroll.setMaximumHeight(220)
            scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            timer_container = QWidget()
            timer_container.setObjectName("timerContainer")
            self._timer_list_layout = QVBoxLayout(timer_container)
            self._timer_list_layout.setContentsMargins(0, 0, 0, 0)
            self._timer_list_layout.setSpacing(6)
            scroll.setWidget(timer_container)
            layout.addWidget(scroll)

            layout.addWidget(self._make_label("گزارش‌ها", "sectionLabel"))
            self._report_label = self._make_label("", "reportLabel")
            layout.addWidget(self._report_label)

            refresh_btn = QPushButton("به‌روزرسانی گزارش")
            refresh_btn.setMinimumWidth(0)
            refresh_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            refresh_btn.clicked.connect(self._on_refresh_report_clicked)
            layout.addWidget(refresh_btn)

            ai_report_btn = QPushButton("درج گزارش برای هوش مصنوعی")
            ai_report_btn.setObjectName("primaryButton")
            ai_report_btn.setMinimumWidth(0)
            ai_report_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            ai_report_btn.clicked.connect(self._on_insert_ai_report_clicked)
            layout.addWidget(ai_report_btn)

            ai_plan_btn = QPushButton("درخواست برنامه از مربی")
            ai_plan_btn.setMinimumWidth(0)
            ai_plan_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            ai_plan_btn.clicked.connect(self._on_insert_ai_plan_clicked)
            layout.addWidget(ai_plan_btn)

            layout.addStretch(1)

            self._widget = root
            self._refresh_timer_rows()
            self._update_ui()
            self._refresh_report()
            self._apply_theme_to_all(context.get_theme_tokens())
            return root
        except Exception as exc:
            try:
                context.log_error(f"TimeCoach create_widget failed: {exc}")
                context.notify("خطا در ساخت پنل مربی زمان.", "error")
            except Exception:
                return None
            return None

    def create_settings_widget(self, context: PluginContext) -> Optional[QWidget]:
        try:
            self.context = context
            self._context = context
            root = QWidget()
            root.setObjectName("timeCoachSettingsRoot")
            root.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            root.setMinimumWidth(0)
            root.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

            layout = QVBoxLayout(root)
            layout.setContentsMargins(8, 8, 8, 8)
            layout.setSpacing(8)

            layout.addWidget(self._make_label("تنظیمات مربی زمان", "titleLabel"))
            layout.addWidget(
                self._make_label(
                    "سقف روزانه، یادآور استراحت و اعلان‌ها را تنظیم کنید. داده‌ها در فضای ایزوله افزونه ذخیره می‌شوند.",
                    "mutedLabel",
                )
            )

            self._settings_track = QCheckBox("فعال بودن ثبت زمان استفاده")
            self._settings_track.setMinimumWidth(0)
            layout.addWidget(self._settings_track)

            layout.addWidget(self._make_label("سقف روزانه", "mutedLabel"))
            self._settings_limit = QSpinBox()
            self._settings_limit.setRange(0, 1440)
            self._settings_limit.setSuffix(" دقیقه")
            self._settings_limit.setSpecialValueText("بدون محدودیت")
            self._settings_limit.setMinimumWidth(0)
            self._settings_limit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            layout.addWidget(self._settings_limit)

            layout.addWidget(self._make_label("یادآور استراحت پس از", "mutedLabel"))
            self._settings_break = QSpinBox()
            self._settings_break.setRange(0, 240)
            self._settings_break.setSuffix(" دقیقه")
            self._settings_break.setSpecialValueText("غیرفعال")
            self._settings_break.setMinimumWidth(0)
            self._settings_break.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            layout.addWidget(self._settings_break)

            layout.addWidget(self._make_label("فاصله زمانی تکرار اعلان سقف", "mutedLabel"))
            self._settings_cooldown = QSpinBox()
            self._settings_cooldown.setRange(1, 240)
            self._settings_cooldown.setSuffix(" دقیقه")
            self._settings_cooldown.setMinimumWidth(0)
            self._settings_cooldown.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            layout.addWidget(self._settings_cooldown)

            self._settings_notify = QCheckBox("نمایش اعلان سقف روزانه و استراحت")
            self._settings_notify.setMinimumWidth(0)
            layout.addWidget(self._settings_notify)

            save_btn = QPushButton("ذخیره تنظیمات")
            save_btn.setObjectName("primaryButton")
            save_btn.setMinimumWidth(0)
            save_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            save_btn.clicked.connect(self._on_save_settings_clicked)
            layout.addWidget(save_btn)

            reset_btn = QPushButton("پاک کردن داده‌های مصرف")
            reset_btn.setObjectName("dangerButton")
            reset_btn.setMinimumWidth(0)
            reset_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            reset_btn.clicked.connect(self._on_reset_usage_clicked)
            layout.addWidget(reset_btn)

            layout.addStretch(1)

            self._settings_widget = root
            self._load_prefs_into_settings()
            self._apply_theme_to_all(context.get_theme_tokens())
            return root
        except Exception as exc:
            try:
                context.log_error(f"TimeCoach create_settings_widget failed: {exc}")
                context.notify("خطا در ساخت تنظیمات مربی زمان.", "error")
            except Exception:
                return None
            return None

    def _load_prefs_into_settings(self) -> None:
        try:
            if self._settings_track is not None:
                self._settings_track.setChecked(_safe_bool(self._prefs.get("track_enabled"), True))
            if self._settings_limit is not None:
                self._settings_limit.setValue(_safe_int(self._prefs.get("daily_limit_minutes"), 120, 0, 1440))
            if self._settings_break is not None:
                self._settings_break.setValue(_safe_int(self._prefs.get("break_reminder_minutes"), 45, 0, 240))
            if self._settings_cooldown is not None:
                self._settings_cooldown.setValue(_safe_int(self._prefs.get("alert_cooldown_minutes"), 30, 1, 240))
            if self._settings_notify is not None:
                self._settings_notify.setChecked(_safe_bool(self._prefs.get("notifications_enabled"), True))
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach load settings UI failed: {exc}")

    def _on_save_settings_clicked(self) -> None:
        try:
            if self._context is None:
                return
            self._prefs["track_enabled"] = (
                self._settings_track.isChecked() if self._settings_track is not None else True
            )
            self._prefs["daily_limit_minutes"] = (
                _safe_int(self._settings_limit.value(), 120, 0, 1440)
                if self._settings_limit is not None
                else 120
            )
            self._prefs["break_reminder_minutes"] = (
                _safe_int(self._settings_break.value(), 45, 0, 240)
                if self._settings_break is not None
                else 45
            )
            self._prefs["alert_cooldown_minutes"] = (
                _safe_int(self._settings_cooldown.value(), 30, 1, 240)
                if self._settings_cooldown is not None
                else 30
            )
            self._prefs["notifications_enabled"] = (
                self._settings_notify.isChecked() if self._settings_notify is not None else True
            )
            self._dirty = True
            self._save_state()
            self._update_ui()
            self._refresh_report()
            self._context.notify("تنظیمات ذخیره شد.", "success")
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach save settings failed: {exc}")
                self._context.notify("خطا در ذخیره تنظیمات.", "error")

    def _on_reset_usage_clicked(self) -> None:
        try:
            if self._context is None:
                return
            answer = QMessageBox.question(
                self._settings_widget,
                "پاک کردن داده‌ها",
                "همه داده‌های مصرف زمان پاک شود؟ این عمل قابل بازگشت نیست.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self._usage = {}
            self._dirty = True
            self._save_state()
            self._update_ui()
            self._refresh_report()
            self._context.notify("داده‌های مصرف پاک شد.", "success")
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach reset usage failed: {exc}")
                self._context.notify("خطا در پاک کردن داده‌ها.", "error")

    def _on_add_timer_clicked(self) -> None:
        try:
            if self._context is None or self._timer_name_edit is None or self._timer_minutes is None:
                return
            name = self._timer_name_edit.text().strip()
            if not name:
                self._context.notify("نام تایمر را وارد کنید.", "warning")
                return
            minutes = _safe_int(self._timer_minutes.value(), 25, 1, 1440)
            created = self._create_timer(name, minutes, auto_start=False, notify=True)
            if created is not None:
                self._timer_name_edit.clear()
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach add timer failed: {exc}")
                self._context.notify("خطا در افزودن تایمر.", "error")

    def _create_timer(
        self,
        name: str,
        duration_minutes: int,
        auto_start: bool = False,
        notify: bool = True,
    ) -> Optional[Dict[str, Any]]:
        try:
            if self._context is None:
                return None
            clean_name = str(name).strip()[:60]
            if not clean_name:
                clean_name = "تایمر"
            minutes = _safe_int(duration_minutes, 25, 1, 1440)
            seconds = minutes * 60
            now_ts = time.time()
            timer = {
                "id": uuid.uuid4().hex,
                "name": clean_name,
                "duration_seconds": seconds,
                "remaining_seconds": seconds,
                "running": bool(auto_start),
                "last_tick": now_ts,
                "created_ts": now_ts,
                "notified": False,
            }
            self._timers.append(timer)
            self._dirty = True
            self._save_state()
            self._refresh_timer_rows()
            self._update_ui()
            if notify and _safe_bool(self._prefs.get("notifications_enabled"), True):
                self._context.notify(f"تایمر «{clean_name}» ساخته شد.", "success")
            return timer
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach create timer failed: {exc}")
                self._context.notify("خطا در ساخت تایمر.", "error")
            return None

    def _toggle_timer(self, timer_id: str) -> None:
        try:
            for timer in self._timers:
                if not isinstance(timer, dict) or str(timer.get("id")) != timer_id:
                    continue
                now_ts = time.time()
                if _safe_bool(timer.get("running"), False):
                    last_tick = _safe_float(timer.get("last_tick"), now_ts)
                    delta = max(0, int(now_ts - last_tick))
                    remaining = max(0, _safe_int(timer.get("remaining_seconds"), 0, 0) - delta)
                    timer["remaining_seconds"] = remaining
                    timer["running"] = False
                else:
                    remaining = _safe_int(timer.get("remaining_seconds"), 0, 0)
                    if remaining <= 0:
                        remaining = _safe_int(timer.get("duration_seconds"), 25 * 60, 1, 86400)
                        timer["notified"] = False
                    timer["remaining_seconds"] = remaining
                    timer["running"] = True
                    timer["last_tick"] = now_ts
                self._dirty = True
                self._save_state()
                self._refresh_timer_rows()
                self._update_ui()
                return
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach toggle timer failed: {exc}")
                self._context.notify("خطا در تغییر وضعیت تایمر.", "error")

    def _reset_timer(self, timer_id: str) -> None:
        try:
            for timer in self._timers:
                if not isinstance(timer, dict) or str(timer.get("id")) != timer_id:
                    continue
                timer["remaining_seconds"] = _safe_int(timer.get("duration_seconds"), 25 * 60, 1, 86400)
                timer["running"] = False
                timer["notified"] = False
                timer["last_tick"] = time.time()
                self._dirty = True
                self._save_state()
                self._refresh_timer_rows()
                self._update_ui()
                return
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach reset timer failed: {exc}")
                self._context.notify("خطا در بازنشانی تایمر.", "error")

    def _delete_timer(self, timer_id: str) -> None:
        try:
            self._timers = [
                item
                for item in self._timers
                if not (isinstance(item, dict) and str(item.get("id")) == timer_id)
            ]
            self._dirty = True
            self._save_state()
            self._refresh_timer_rows()
            self._update_ui()
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach delete timer failed: {exc}")
                self._context.notify("خطا در حذف تایمر.", "error")

    def _clear_layout(self, layout: Any) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            child = item.layout()
            if child is not None:
                self._clear_layout(child)

    def _refresh_timer_rows(self) -> None:
        try:
            if self._timer_list_layout is None:
                return
            self._clear_layout(self._timer_list_layout)
            self._timer_labels = {}
            if not self._timers:
                self._timer_list_layout.addWidget(self._make_label("هنوز تایمری اضافه نشده است.", "mutedLabel"))
                self._timer_list_layout.addStretch(1)
                return

            for timer in self._timers:
                if not isinstance(timer, dict):
                    continue
                timer_id = str(timer.get("id", ""))
                row = QFrame()
                row.setObjectName("timerRow")
                row_layout = QVBoxLayout(row)
                row_layout.setContentsMargins(8, 8, 8, 8)
                row_layout.setSpacing(4)

                name_label = self._make_label(str(timer.get("name") or "تایمر"), "timerName")
                time_label = self._make_label("", "timerTime")
                self._timer_labels[timer_id] = time_label
                row_layout.addWidget(name_label)
                row_layout.addWidget(time_label)

                buttons = QHBoxLayout()
                buttons.setSpacing(4)
                running = _safe_bool(timer.get("running"), False)
                toggle_btn = QPushButton("توقف" if running else "شروع")
                toggle_btn.setMinimumWidth(0)
                toggle_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                toggle_btn.clicked.connect(lambda checked=False, tid=timer_id: self._toggle_timer(tid))

                reset_btn = QPushButton("بازنشانی")
                reset_btn.setMinimumWidth(0)
                reset_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                reset_btn.clicked.connect(lambda checked=False, tid=timer_id: self._reset_timer(tid))

                delete_btn = QPushButton("حذف")
                delete_btn.setObjectName("dangerButton")
                delete_btn.setMinimumWidth(0)
                delete_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                delete_btn.clicked.connect(lambda checked=False, tid=timer_id: self._delete_timer(tid))

                buttons.addWidget(toggle_btn)
                buttons.addWidget(reset_btn)
                buttons.addWidget(delete_btn)
                row_layout.addLayout(buttons)
                self._timer_list_layout.addWidget(row)

            self._timer_list_layout.addStretch(1)
            self._update_timer_labels()
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach refresh timer rows failed: {exc}")

    def _update_timer_labels(self) -> None:
        try:
            if not self._timer_labels:
                return
            for timer in self._timers:
                if not isinstance(timer, dict):
                    continue
                label = self._timer_labels.get(str(timer.get("id")))
                if label is None:
                    continue
                remaining = _safe_int(timer.get("remaining_seconds"), 0, 0)
                running = _safe_bool(timer.get("running"), False)
                status = "در حال اجرا" if running else "متوقف"
                label.setText(f"زمان باقی‌مانده: {_format_duration(remaining)} • {status}")
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach update timer labels failed: {exc}")

    def _update_ui(self) -> None:
        try:
            today_total = self._today_total()
            active_count = sum(
                1 for item in self._timers if isinstance(item, dict) and _safe_bool(item.get("running"), False)
            )
            if self._today_label is not None:
                self._today_label.setText(f"امروز: {_format_duration(today_total)}")
            if self._active_label is not None:
                self._active_label.setText(f"تایمر فعال: {active_count}")

            limit_minutes = _safe_int(self._prefs.get("daily_limit_minutes"), 120, 0, 1440)
            notifications_enabled = _safe_bool(self._prefs.get("notifications_enabled"), True)
            if self._progress is not None:
                if limit_minutes > 0:
                    max_seconds = limit_minutes * 60
                    self._progress.setMaximum(max_seconds)
                    self._progress.setValue(min(today_total, max_seconds))
                    self._progress.setFormat("%p%")
                else:
                    self._progress.setMaximum(1)
                    self._progress.setValue(0)
                    self._progress.setFormat("بدون سقف")

            if self._alert_label is not None:
                if limit_minutes > 0 and today_total >= limit_minutes * 60 and notifications_enabled:
                    self._alert_label.setText(
                        f"سقف روزانه {_format_duration(limit_minutes * 60)} تکمیل شده است. استراحت کنید."
                    )
                    self._alert_label.setVisible(True)
                else:
                    self._alert_label.setVisible(False)
            self._update_timer_labels()
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach update UI failed: {exc}")

    def _on_refresh_report_clicked(self) -> None:
        try:
            self._refresh_report()
            if self._context is not None:
                self._context.notify("گزارش به‌روزرسانی شد.", "info")
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach refresh report click failed: {exc}")
                self._context.notify("خطا در به‌روزرسانی گزارش.", "error")

    def _refresh_report(self) -> None:
        try:
            if self._report_label is not None:
                self._report_label.setText(self._build_report_text())
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach refresh report failed: {exc}")

    def _on_insert_ai_report_clicked(self) -> None:
        try:
            if self._context is None:
                return
            prompt = (
                "سلام. لطفاً به عنوان مربی زمان، گزارش مصرف CCR من را تحلیل کن و برنامه‌ای واقع‌بینانه "
                "شامل تمرکز، استراحت و اولویت‌ها پیشنهاد بده.\n\n"
                + self._build_report_text()
                + "\n\nاگر لازم است تایمر بسازی، از ابزار time_coach_apply_schedule استفاده کن."
            )
            if self._context.insert_chat_input(prompt):
                self._context.notify("گزارش برای هوش مصنوعی درج شد.", "success")
            else:
                self._context.notify("درج گزارش در کادر گفتگو انجام نشد.", "warning")
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach insert AI report failed: {exc}")
                self._context.notify("خطا در درج گزارش هوش مصنوعی.", "error")

    def _on_insert_ai_plan_clicked(self) -> None:
        try:
            if self._context is None:
                return
            prompt = (
                "لطفاً بر اساس گزارش زیر یک برنامه روزانه کوتاه و عملی برای من بساز. "
                "برای هر بلوک تمرکز و استراحت، تایمر مناسب تعیین کن و با ابزار time_coach_apply_schedule "
                "تایمرها را ایجاد کن.\n\n"
                + self._build_report_text()
                + "\n\nبرنامه باید با الگوی استفاده من هماهنگ باشد و از بیش‌کاری جلوگیری کند."
            )
            if self._context.insert_chat_input(prompt):
                self._context.notify("درخواست برنامه برای مربی درج شد.", "success")
            else:
                self._context.notify("درج درخواست برنامه انجام نشد.", "warning")
        except Exception as exc:
            if self._context is not None:
                self._context.log_error(f"TimeCoach insert AI plan failed: {exc}")
                self._context.notify("خطا در درج درخواست برنامه.", "error")

    def modify_system_prompt(self, prompt: str, context: PluginContext) -> str:
        try:
            block = "\n\n<time_coach_context>\n" + self._build_ai_context_text() + "\n</time_coach_context>\n"
            return str(prompt) + block
        except Exception as exc:
            try:
                context.log_error(f"TimeCoach modify_system_prompt failed: {exc}")
            except Exception:
                return str(prompt)
            return str(prompt)

    def get_ai_tools(self, context: PluginContext) -> List[Dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "time_coach_get_usage_report",
                    "description": "دریافت گزارش مصرف زمان CCR شامل امروز، هفت روز اخیر، الگوی ساعتی و تایمرها.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "period": {
                                "type": "string",
                                "enum": ["today", "week", "all"],
                                "description": "بازه گزارش. پیش‌فرض week است.",
                            }
                        },
                        "required": [],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "time_coach_create_timer",
                    "description": "ساخت یک تایمر جدید در افزونه مربی زمان CCR.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "نام تایمر."},
                            "duration_minutes": {
                                "type": "integer",
                                "minimum": 1,
                                "maximum": 1440,
                                "description": "مدت تایمر به دقیقه.",
                            },
                            "auto_start": {
                                "type": "boolean",
                                "description": "آیا تایمر بلافاصله شروع شود؟",
                            },
                        },
                        "required": ["name", "duration_minutes"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "time_coach_apply_schedule",
                    "description": "ایجاد چند تایمر روزانه به صورت یکجا بر اساس برنامه مربی هوش مصنوعی.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "schedule": {
                                "type": "array",
                                "maxItems": 20,
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "title": {"type": "string", "description": "عنوان بلوک یا تایمر."},
                                        "duration_minutes": {
                                            "type": "integer",
                                            "minimum": 1,
                                            "maximum": 1440,
                                            "description": "مدت بلوک به دقیقه.",
                                        },
                                        "auto_start": {
                                            "type": "boolean",
                                            "description": "آیا این تایمر بلافاصله شروع شود؟",
                                        },
                                    },
                                    "required": ["title", "duration_minutes"],
                                },
                            }
                        },
                        "required": ["schedule"],
                    },
                },
            },
        ]

    def execute_tool(self, name: str, args: Dict[str, Any], context: PluginContext) -> str:
        try:
            if not isinstance(args, dict):
                args = {}
            if name == "time_coach_get_usage_report":
                period = str(args.get("period", "week"))
                summary = self._get_usage_summary_dict()
                if period == "today":
                    payload = {
                        "period": "today",
                        "today": summary.get("today"),
                        "peak_period_today": summary.get("peak_period_today"),
                        "pattern_today": summary.get("pattern_today"),
                        "timers": summary.get("timers"),
                    }
                elif period == "all":
                    payload = summary
                else:
                    payload = summary
                return json.dumps(payload, ensure_ascii=False)
            if name == "time_coach_create_timer":
                timer_name = str(args.get("name", "")).strip()
                if not timer_name:
                    return "خطا: نام تایمر الزامی است."
                duration = _safe_int(args.get("duration_minutes"), 25, 1, 1440)
                auto_start = _safe_bool(args.get("auto_start"), False)
                created = self._create_timer(timer_name, duration, auto_start=auto_start, notify=True)
                if created is None:
                    return "خطا: ساخت تایمر انجام نشد."
                return (
                    f"تایمر «{created.get('name')}» با مدت {_format_duration(created.get('duration_seconds'))} "
                    f"ساخته شد. وضعیت: {'در حال اجرا' if _safe_bool(created.get('running'), False) else 'متوقف'}"
                )
            if name == "time_coach_apply_schedule":
                schedule = args.get("schedule")
                if not isinstance(schedule, list):
                    return "خطا: schedule باید آرایه باشد."
                created_count = 0
                lines: List[str] = []
                for item in schedule[:20]:
                    if not isinstance(item, dict):
                        continue
                    title = str(item.get("title", "")).strip()
                    if not title:
                        continue
                    minutes = _safe_int(item.get("duration_minutes"), 25, 1, 1440)
                    auto_start = _safe_bool(item.get("auto_start"), False)
                    created = self._create_timer(title, minutes, auto_start=auto_start, notify=False)
                    if created is not None:
                        created_count += 1
                        lines.append(f"• {created.get('name')}: {_format_duration(created.get('duration_seconds'))}")
                if created_count <= 0:
                    return "هیچ تایمری ساخته نشد. ورودی schedule معتبر نبود."
                if _safe_bool(self._prefs.get("notifications_enabled"), True):
                    context.notify(f"{created_count} تایمر از برنامه مربی ساخته شد.", "success")
                return f"{created_count} تایمر ساخته شد:\n" + "\n".join(lines)
            return f"خطا: ابزار ناشناخته {name}"
        except Exception as exc:
            try:
                context.log_error(f"TimeCoach execute_tool failed: {exc}")
            except Exception:
                return f"خطا در اجرای ابزار: {exc}"
            return f"خطا در اجرای ابزار: {exc}"

    def on_theme_changed(self, theme_tokens: Dict[str, Any]) -> None:
        self._apply_theme_to_all(theme_tokens)

    def _apply_theme_to_all(self, tokens: Dict[str, Any]) -> None:
        if not isinstance(tokens, dict):
            tokens = {}
        if self._widget is not None:
            try:
                self._widget.setStyleSheet(self._build_qss("timeCoachRoot", tokens))
            except Exception as exc:
                if self._context is not None:
                    self._context.log_error(f"TimeCoach panel theme failed: {exc}")
        if self._settings_widget is not None:
            try:
                self._settings_widget.setStyleSheet(self._build_qss("timeCoachSettingsRoot", tokens))
            except Exception as exc:
                if self._context is not None:
                    self._context.log_error(f"TimeCoach settings theme failed: {exc}")

    def _build_qss(self, root_name: str, tokens: Dict[str, Any]) -> str:
        panel = tokens.get("panel", "#212128")
        border = tokens.get("border", "#33333d")
        text = tokens.get("text", "#f1f1f1")
        muted = tokens.get("muted", "#9a9aa5")
        hover = tokens.get("hover", "#2c2c36")
        accent = tokens.get("accent", "#e5383b")
        accent_hover = tokens.get("accent_hover", "#f05255")
        accent_pressed = tokens.get("accent_pressed", "#c72d30")
        return f"""
QWidget#{root_name} {{
    background: transparent;
    color: {text};
}}
QWidget#{root_name} QLabel {{
    color: {text};
    background: transparent;
}}
QWidget#{root_name} QLabel#mutedLabel {{
    color: {muted};
}}
QWidget#{root_name} QLabel#titleLabel {{
    font-size: 16px;
    font-weight: 700;
}}
QWidget#{root_name} QLabel#sectionLabel {{
    font-weight: 600;
    margin-top: 4px;
}}
QWidget#{root_name} QLabel#alertLabel {{
    color: #f59e0b;
    font-weight: 600;
}}
QWidget#{root_name} QLabel#reportLabel {{
    background: {panel};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 8px;
}}
QWidget#{root_name} QFrame#card, QWidget#{root_name} QFrame#timerRow {{
    background: {panel};
    border: 1px solid {border};
    border-radius: 8px;
}}
QWidget#{root_name} QPushButton {{
    background: {panel};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 6px 8px;
}}
QWidget#{root_name} QPushButton:hover {{
    background: {hover};
}}
QWidget#{root_name} QPushButton#primaryButton {{
    background: {accent};
    color: #ffffff;
    border: 1px solid {accent};
}}
QWidget#{root_name} QPushButton#primaryButton:hover {{
    background: {accent_hover};
}}
QWidget#{root_name} QPushButton#primaryButton:pressed {{
    background: {accent_pressed};
}}
QWidget#{root_name} QPushButton#dangerButton {{
    color: {accent};
    border: 1px solid {accent};
}}
QWidget#{root_name} QLineEdit, QWidget#{root_name} QSpinBox {{
    background: {panel};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 5px;
    selection-background-color: {accent};
}}
QWidget#{root_name} QCheckBox {{
    color: {text};
    spacing: 6px;
}}
QWidget#{root_name} QProgressBar {{
    background: {panel};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    text-align: center;
    min-height: 18px;
}}
QWidget#{root_name} QProgressBar::chunk {{
    background: {accent};
    border-radius: 5px;
}}
QWidget#{root_name} QScrollArea {{
    background: transparent;
    border: none;
}}
QWidget#{root_name} QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0px;
}}
QWidget#{root_name} QScrollBar::handle:vertical {{
    background: {border};
    border-radius: 4px;
    min-height: 24px;
}}
QWidget#{root_name} QScrollBar::add-line:vertical, QWidget#{root_name} QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""