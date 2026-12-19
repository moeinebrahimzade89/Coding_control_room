"""
لایه هسته و منطق برنامه (Core Layer) - معماری لایه‌بندی شده (مسیر: core/updater.py)

موتور به‌روزرسانی آفلاین برنامه «اتاق فرمان برنامه‌نویسی (CCR)» از طریق بسته `.zip`
با معماری Staging + اسکریپت کمکی جداشده (Detached Updater)، اسنپ‌شات انتخابی Rollback
و ثبت لاگ تشخیصی در `%TEMP%\\ccr_updater_last.log`.

ویژگی‌های معماری و امنیتی:
۱. وابستگی صرفاً به کتابخانه استاندارد پایتون (بدون نیاز به هیچ کتابخانه خارجی جدید).
۲. راهبرد دوگانه روی ویندوز:
   - حالت اجرای سورس پایتون: تولید اسکریپت کمکی مستقل پایتون (`apply_ccr_update_<id>.py`)
     و اجرا با `pythonw.exe` (بدون وابستگی به PowerShell و بدون تعارض پرچم‌های Win32).
   - حالت فایل اجرایی بسته‌بندی‌شده (`PyInstaller`): تولید اسکریپت اصلاح‌شده PowerShell
     (`apply_ccr_update_<id>.ps1`) با `-InputFormat None` و بدون پرچم متعارض `DETACHED_PROCESS`.
۳. دفاع چندلایه در برابر Zip Slip، Symlink Attack و Zip Bomb (سقف ۲۰۰ مگابایت و ۵۰۰۰ فایل + شمارش واقعی بایت‌ها).
۴. تفکیک هوشمند بسته آپدیت برنامه (`update_manifest.json` با `package_type == "ccr_app_update"`) از بسته افزونه (`manifest.json`).
۵. حفاظت قطعی از ۱۰۰٪ داده‌های کاربر (دیتابیس SQLite، تاریخچه پیام‌ها، حافظه میان‌چتی، کارنامه آزمون،
   تنظیمات، کلیدهای API و پوشه افزونه‌های نصب‌شده) هم در مرحله پاک‌سازی Staging و هم در اسکریپت جایگزینی.
۶. اسنپ‌شات انتخابی (Selective Rollback) صرفاً روی فایل‌های موجود در `staging_dir`، رفع ویژگی `ReadOnly`
   و تلاش مجدد در برابر قفل موقت آنتی‌ویروس، و تضمین راه‌اندازی مجدد برنامه در بلوک `finally` در تمام سناریوها.
"""

from __future__ import annotations

import fnmatch
import json
import logging
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger("ccr.updater")


# ===================================================================
# ۱. ثابت‌های امنیتی، مسیرهای محافظت‌شده و ساختار داده بسته آپدیت
# ===================================================================

UPDATE_PACKAGE_TYPE: str = "ccr_app_update"
UPDATE_MANIFEST_FILENAME: str = "update_manifest.json"
PLUGIN_MANIFEST_FILENAME: str = "manifest.json"
UPDATE_RESULT_FILENAME: str = "update_result.json"
UPDATER_LOG_FILENAME: str = "ccr_updater_last.log"

# سقف‌های امنیتی دفاع در برابر Zip Bomb
MAX_UPDATE_UNCOMPRESSED_BYTES: int = 200 * 1024 * 1024  # ۲۰۰ مگابایت
MAX_UPDATE_FILE_COUNT: int = 5000                        # حداکثر ۵۰۰۰ عضو درون آرشیو
_EXTRACT_CHUNK_SIZE: int = 64 * 1024                     # استخراج جریانی در بلوک‌های ۶۴ کیلوبایتی

# الگوهای پیش‌فرض مسیرهای محافظت‌شده (در صورت تعریف در core/config.py از آن خوانده می‌شود)
DEFAULT_PROTECTED_UPDATE_PATHS: Tuple[str, ...] = (
    "data/*.db",
    "data/*.db-wal",
    "data/*.db-shm",
    "data/*.sqlite",
    "data/*.sqlite3",
    "data/plugins",
    "data/plugins/*",
    "backups",
    "backups/*",
    ".env",
    "venv",
    "venv/*",
    ".venv",
    ".venv/*",
    ".git",
    ".git/*",
)

# الگوی تشخیص نام درایو ویندوزی در مسیر اعضای ZIP
_WINDOWS_DRIVE_RE: re.Pattern[str] = re.compile(r"^[a-zA-Z]:")
# الگوی استخراج بخش‌های عددی از رشته نسخه (مانند 2.1.0 یا v2.1.0-beta.1)
_VERSION_INT_RE: re.Pattern[str] = re.compile(r"\d+")


@dataclass
class UpdatePackageInfo:
    """بازنمایی اعتبارسنجی‌شده یک بسته به‌روزرسانی `.zip` پیش از استخراج و نصب."""
    zip_path: str
    version: str
    release_date: str
    min_supported_version: str
    changelog: List[str] = field(default_factory=list)
    file_count: int = 0
    total_size_bytes: int = 0
    comparison: str = "upgrade"     # "upgrade" | "same" | "downgrade"
    strip_root_prefix: str = ""     # نام پوشه ریشه واحد در صورت وجود (در غیر این صورت "")


# ===================================================================
# ۲. توابع کمکی دسترسی به پیکربندی نسخه، مسیر ریشه و مسیرهای محافظت‌شده
# ===================================================================

def get_app_root() -> Path:
    """تشخیص دقیق مسیر ریشه برنامه در هر دو حالت اجرای سورس پایتون و فایل اجرایی PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_current_app_version() -> str:
    """خواندن شماره نسخه فعلی برنامه از `core/config.py` (با پشتیبان ایمن)."""
    try:
        from core import config as app_config
        ver = str(getattr(app_config, "APP_VERSION", "") or "").strip()
        if ver:
            return ver
    except Exception:
        pass
    try:
        import config as root_config  # type: ignore[import-not-found]
        ver = str(getattr(root_config, "APP_VERSION", "") or "").strip()
        if ver:
            return ver
    except Exception:
        pass
    return "2.0.0"


def get_protected_update_paths() -> Tuple[str, ...]:
    """
    دریافت تاپل مسیرهای محافظت‌شده از `core/config.py` با تضمین وجود تمام مسیرهای حیاتی کاربر.
    """
    configured: Sequence[str] = ()
    try:
        from core import config as app_config
        cfg_val = getattr(app_config, "PROTECTED_UPDATE_PATHS", None)
        if isinstance(cfg_val, (list, tuple)):
            configured = tuple(str(p).strip() for p in cfg_val if str(p).strip())
    except Exception:
        pass

    if not configured:
        try:
            import config as root_config  # type: ignore[import-not-found]
            cfg_val = getattr(root_config, "PROTECTED_UPDATE_PATHS", None)
            if isinstance(cfg_val, (list, tuple)):
                configured = tuple(str(p).strip() for p in cfg_val if str(p).strip())
        except Exception:
            pass

    # ادغام بدون تکرار برای تضمین اینکه حتی در صورت ناقص بودن کانفیگ، مسیرهای حیاتی کاربر همیشه مصون بمانند
    merged: List[str] = []
    for p in list(configured) + list(DEFAULT_PROTECTED_UPDATE_PATHS):
        norm_p = p.replace("\\", "/").strip("/")
        if norm_p and norm_p not in merged:
            merged.append(norm_p)
    return tuple(merged)


def is_protected_path(
    rel_path: str,
    protected_patterns: Optional[Iterable[str]] = None,
) -> bool:
    """
    بررسی دقیق اینکه آیا یک مسیر نسبی (فایل یا پوشه) جزو مسیرهای محافظت‌شده کاربر است یا خیر.
    از تطبیق الگو (`fnmatch`) و همچنین بررسی پیشوند پوشه‌ها (به‌صورت Case-Insensitive روی ویندوز)
    استفاده می‌کند تا هیچ فایل زیرمجموعه‌ای درون پوشه‌های محافظت‌شده (مانند `data/plugins/...`)
    تحت هیچ شرایطی بازنویسی یا حذف نشود.
    """
    norm_rel = str(rel_path or "").replace("\\", "/").strip("/")
    if not norm_rel:
        return False

    patterns = tuple(protected_patterns) if protected_patterns is not None else get_protected_update_paths()
    rel_cmp = norm_rel.lower() if os.name == "nt" else norm_rel

    for raw_pattern in patterns:
        norm_pat = str(raw_pattern or "").replace("\\", "/").strip("/")
        if not norm_pat:
            continue
        pat_cmp = norm_pat.lower() if os.name == "nt" else norm_pat

        # ۱. تطبیق مستقیم الگو (مانند data/*.db یا data/plugins/*)
        if fnmatch.fnmatchcase(rel_cmp, pat_cmp):
            return True

        # ۲. تطبیق پوشه و تمام زیرمجموعه‌های تودرتوی آن (مانند data/plugins و data/plugins/a/b.py)
        base_dir = pat_cmp[:-2] if pat_cmp.endswith("/*") else pat_cmp
        if base_dir and "*" not in base_dir and "?" not in base_dir:
            if rel_cmp == base_dir or rel_cmp.startswith(base_dir + "/"):
                return True

    return False


# ===================================================================
# ۳. مقایسه نسخه‌ها (SemVer / Numeric Tuple Comparison)
# ===================================================================

def _parse_version_tuple(version_str: str) -> Tuple[int, ...]:
    """
    تبدیل رشته نسخه (مانند `"2.1.0"` یا `"v2.1"`) به تاپل عددی `(2, 1, 0)`
    بدون نیاز به کتابخانه خارجی `packaging`.
    """
    cleaned = str(version_str or "").strip()
    if cleaned.lower().startswith("v"):
        cleaned = cleaned[1:].strip()

    # جدا کردن پسوندهای احتمالی مانند -beta یا +build
    main_part = re.split(r"[-+]", cleaned, maxsplit=1)[0]
    nums = [int(match) for match in _VERSION_INT_RE.findall(main_part)]
    return tuple(nums) if nums else (0,)


def compare_versions(v1: str, v2: str) -> int:
    """
    مقایسه دو رشته نسخه:
    - خروجی `1`  اگر `v1 > v2`
    - خروجی `0`  اگر `v1 == v2`
    - خروجی `-1` اگر `v1 < v2`
    """
    t1 = _parse_version_tuple(v1)
    t2 = _parse_version_tuple(v2)

    max_len = max(len(t1), len(t2))
    p1 = t1 + (0,) * (max_len - len(t1))
    p2 = t2 + (0,) * (max_len - len(t2))

    if p1 > p2:
        return 1
    if p1 < p2:
        return -1
    return 0


# ===================================================================
# ۴. اعتبارسنجی امن و بازرسی بسته به‌روزرسانی (`inspect_update_zip`)
# ===================================================================

def _validate_zip_member_path(raw_name: str) -> List[str]:
    """
    بررسی سخت‌گیرانه مسیر یک عضو داخل آرشیو ZIP برای دفاع قطعی در برابر Zip Slip:
    هرگونه کاراکتر Null، مسیر مطلق (`/` یا `\\`)، درایو ویندوزی (`C:`) یا بخش `..`
    فوراً با `ValueError` رد می‌شود.
    """
    if not raw_name or "\x00" in raw_name:
        raise ValueError("فایل فشرده حاوی نام مسیر نامعتبر یا کاراکتر مخرب است.")

    if raw_name.startswith(("/", "\\")):
        raise ValueError(
            f"خطای امنیتی (Zip Slip): مسیر مطلق درون بسته به‌روزرسانی مجاز نیست ({raw_name})."
        )

    normalized = raw_name.replace("\\", "/")
    if _WINDOWS_DRIVE_RE.match(normalized) or ":" in normalized:
        raise ValueError(
            f"خطای امنیتی (Zip Slip): مسیر حاوی نام درایو درون بسته به‌روزرسانی مجاز نیست ({raw_name})."
        )

    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    for part in parts:
        if part == "..":
            raise ValueError(
                f"خطای امنیتی (Zip Slip): مسیر بازگشتی '..' درون آرشیو شناسایی و مسدود شد ({raw_name})."
            )
    return parts


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    """تشخیص لینک‌های نمادین (Symbolic Links) درون آرشیو ZIP."""
    unix_mode = (info.external_attr >> 16) & 0o170000
    return unix_mode == 0o120000


def inspect_update_zip(zip_path: str, current_version: str) -> UpdatePackageInfo:
    """
    بازرسی کامل و بدون استخراج فایل `.zip` به‌روزرسانی:
    ۱. بررسی اعتبار آرشیو ZIP.
    ۲. دفاع در برابر Zip Slip و لینک‌های نمادین.
    ۳. دفاع در برابر Zip Bomb (کنترل تعداد فایل‌ها و حجم کل غیرفشرده).
    ۴. شناسایی `update_manifest.json` در ریشه یا پوشه ریشه واحد، تفکیک از بسته‌های افزونه
       (`manifest.json`)، بررسی `package_type == "ccr_app_update"` و اعتبارسنجی `min_supported_version`.
    ۵. تعیین وضعیت مقایسه نسخه (`"upgrade"`، `"same"` یا `"downgrade"`).
    """
    path_obj = Path(str(zip_path or "").strip())
    if not path_obj.is_file():
        raise ValueError("فایل به‌روزرسانی انتخاب‌شده یافت نشد.")

    if not zipfile.is_zipfile(path_obj):
        raise ValueError("فایل انتخاب‌شده یک آرشیو فشرده معتبر (.zip) نیست.")

    with zipfile.ZipFile(path_obj, "r") as zf:
        infos = zf.infolist()
        if not infos:
            raise ValueError("آرشیو انتخاب‌شده خالی است.")

        if len(infos) > MAX_UPDATE_FILE_COUNT:
            raise ValueError(
                f"خطای امنیتی (Zip Bomb): تعداد اعضای فایل فشرده ({len(infos)}) "
                f"بیش از سقف مجاز ({MAX_UPDATE_FILE_COUNT} فایل) است."
            )

        total_uncompressed_bytes = 0
        file_count = 0
        valid_entries: List[Tuple[zipfile.ZipInfo, List[str]]] = []

        for info in infos:
            parts = _validate_zip_member_path(info.filename)
            if not parts:
                continue
            if parts[0] == "__MACOSX":
                continue
            if _is_zip_symlink(info):
                raise ValueError(
                    f"خطای امنیتی: وجود لینک نمادین (Symlink) درون بسته به‌روزرسانی مجاز نیست ({info.filename})."
                )

            if not info.is_dir():
                if info.file_size < 0:
                    raise ValueError("اندازه نامعتبر فایل در هدر آرشیو ZIP شناسایی شد.")
                total_uncompressed_bytes += info.file_size
                file_count += 1
                if total_uncompressed_bytes > MAX_UPDATE_UNCOMPRESSED_BYTES:
                    max_mb = MAX_UPDATE_UNCOMPRESSED_BYTES // (1024 * 1024)
                    raise ValueError(
                        f"خطای امنیتی (Zip Bomb): حجم کل غیرفشرده بسته از سقف مجاز ({max_mb} مگابایت) بیشتر است."
                    )

            valid_entries.append((info, parts))

        if file_count == 0:
            raise ValueError("هیچ فایل معتبری درون آرشیو ZIP یافت نشد.")

        # تشخیص ریشه بسته (مستقیماً در ریشه یا درون یک پوشه ریشه واحد)
        top_level_names = {parts[0] for _, parts in valid_entries}

        def _find_entry(target_parts: List[str]) -> Optional[zipfile.ZipInfo]:
            for info, parts in valid_entries:
                if (not info.is_dir()) and parts == target_parts:
                    return info
            return None

        strip_root_prefix = ""
        manifest_info = _find_entry([UPDATE_MANIFEST_FILENAME])

        if manifest_info is None and len(top_level_names) == 1:
            single_root = next(iter(top_level_names))
            nested_manifest = _find_entry([single_root, UPDATE_MANIFEST_FILENAME])
            if nested_manifest is not None:
                manifest_info = nested_manifest
                strip_root_prefix = single_root

        # تفکیک هوشمند بسته افزونه از بسته به‌روزرسانی برنامه
        if manifest_info is None:
            has_plugin_manifest = _find_entry([PLUGIN_MANIFEST_FILENAME]) is not None
            if not has_plugin_manifest and len(top_level_names) == 1:
                single_root = next(iter(top_level_names))
                has_plugin_manifest = _find_entry([single_root, PLUGIN_MANIFEST_FILENAME]) is not None

            if has_plugin_manifest:
                raise ValueError(
                    "این فایل بسته به‌روزرسانی برنامه CCR نیست؛ برای نصب افزونه از بخش مدیریت افزونه‌ها استفاده کنید."
                )
            raise ValueError(
                f"فایل {UPDATE_MANIFEST_FILENAME} در بسته انتخاب‌شده یافت نشد. "
                "این آرشیو یک بسته معتبر به‌روزرسانی برنامه CCR نیست."
            )

        # خواندن و اعتبارسنجی JSON فایل update_manifest.json
        try:
            raw_manifest_bytes = zf.read(manifest_info)
            manifest_data = json.loads(raw_manifest_bytes.decode("utf-8-sig"))
        except Exception as exc:
            raise ValueError(
                f"فایل {UPDATE_MANIFEST_FILENAME} معتبر نیست یا ساختار JSON آن آسیب دیده است: {exc}"
            ) from exc

        if not isinstance(manifest_data, dict):
            raise ValueError(f"محتوای {UPDATE_MANIFEST_FILENAME} باید یک شیء JSON معتبر باشد.")

        pkg_type = str(manifest_data.get("package_type", "") or "").strip()
        if pkg_type != UPDATE_PACKAGE_TYPE:
            if "capabilities" in manifest_data or "entry" in manifest_data:
                raise ValueError(
                    "این فایل بسته به‌روزرسانی برنامه CCR نیست؛ برای نصب افزونه از بخش مدیریت افزونه‌ها استفاده کنید."
                )
            raise ValueError(
                f"نوع بسته در {UPDATE_MANIFEST_FILENAME} نامعتبر است "
                f"(مقدار مورد انتظار: '{UPDATE_PACKAGE_TYPE}')."
            )

        target_version = str(manifest_data.get("version", "") or "").strip()
        if not target_version:
            raise ValueError(f"فیلد 'version' در {UPDATE_MANIFEST_FILENAME} نمی‌تواند خالی باشد.")

        release_date = str(manifest_data.get("release_date", "") or "").strip()
        min_supported = str(manifest_data.get("min_supported_version", "") or "").strip()

        # بررسی حداقل نسخه پشتیبانی‌شده برای ارتقا
        if min_supported and current_version:
            if compare_versions(current_version, min_supported) < 0:
                raise ValueError(
                    f"این بسته برای ارتقا نیازمند حداقل نسخه {min_supported} است "
                    f"(نسخه فعلی شما: {current_version})."
                )

        raw_changelog = manifest_data.get("changelog", [])
        if isinstance(raw_changelog, str):
            changelog = [ln.strip() for ln in raw_changelog.splitlines() if ln.strip()]
        elif isinstance(raw_changelog, list):
            changelog = [str(item).strip() for item in raw_changelog if str(item).strip()]
        else:
            changelog = []

        cmp_val = compare_versions(target_version, current_version)
        if cmp_val > 0:
            comparison = "upgrade"
        elif cmp_val < 0:
            comparison = "downgrade"
        else:
            comparison = "same"

        return UpdatePackageInfo(
            zip_path=str(path_obj.resolve()),
            version=target_version,
            release_date=release_date,
            min_supported_version=min_supported,
            changelog=changelog,
            file_count=file_count,
            total_size_bytes=total_uncompressed_bytes,
            comparison=comparison,
            strip_root_prefix=strip_root_prefix,
        )


# ===================================================================
# ۵. پشتیبان‌گیری خودکار از داده‌های کاربر (`create_user_data_backup`)
# ===================================================================

def _cleanup_old_backups(backups_root: Path, keep_last: int) -> None:
    """حذف خودکار پوشه‌های بکاپ قدیمی‌تر با حفظ دقیق `keep_last` بکاپ اخیر."""
    safe_keep = max(1, int(keep_last))
    if not backups_root.is_dir():
        return

    backup_dirs = [
        p for p in backups_root.iterdir()
        if p.is_dir() and p.name.startswith("pre_update_")
    ]
    # مرتب‌سازی بر اساس نام تاریخ‌دار و زمان تغییر (جدیدترین اول)
    backup_dirs.sort(key=lambda p: (p.name, p.stat().st_mtime), reverse=True)

    for stale_dir in backup_dirs[safe_keep:]:
        try:
            shutil.rmtree(stale_dir, ignore_errors=True)
        except Exception as exc:
            logger.warning("Could not prune old backup '%s': %s", stale_dir, exc)


def create_user_data_backup(
    app_root: Path,
    keep_last: int = 3,
    previous_version: Optional[str] = None,
) -> Path:
    """
    ساخت نسخه پشتیبان تاریخ‌دار از تمام داده‌های حساس کاربر در `app_root/backups/pre_update_YYYYMMDD_HHMMSS/`:
    - تمامی فایل‌های دیتابیس SQLite موجود در `data/` (`*.db`, `*.db-wal`, `*.db-shm`, `*.sqlite*`)
    - کل پوشه افزونه‌های نصب‌شده کاربر (`data/plugins/`) در صورت وجود
    - فایل `.env` در صورت وجود
    - ثبت فایل `backup_meta.json` حاوی نسخه قبلی، زمان بکاپ و فهرست موارد پشتیبان‌گیری‌شده
    - نگهداری خودکار `keep_last` بکاپ اخیر و پاک‌سازی بکاپ‌های قدیمی‌تر.
    """
    root_path = Path(app_root).resolve()
    backups_root = root_path / "backups"
    backups_root.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = backups_root / f"pre_update_{timestamp}"
    if backup_dir.exists():
        backup_dir = backups_root / f"pre_update_{timestamp}_{secrets.token_hex(2)}"
    backup_dir.mkdir(parents=True, exist_ok=True)

    backed_up_items: List[str] = []

    # ۱. کپی تمام فایل‌های دیتابیس موجود در پوشه data/
    data_dir = root_path / "data"
    if data_dir.is_dir():
        db_globs = ("*.db", "*.db-wal", "*.db-shm", "*.sqlite", "*.sqlite3")
        seen_db_files = set()
        for pattern in db_globs:
            for db_file in data_dir.glob(pattern):
                if db_file.is_file() and db_file.name not in seen_db_files:
                    seen_db_files.add(db_file.name)
                    target_file = backup_dir / "data" / db_file.name
                    target_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(db_file, target_file)
                    backed_up_items.append(f"data/{db_file.name}")

        # ۲. کپی کل پوشه افزونه‌های کاربر (data/plugins/) در صورت وجود
        plugins_dir = data_dir / "plugins"
        if plugins_dir.is_dir():
            target_plugins = backup_dir / "data" / "plugins"
            shutil.copytree(plugins_dir, target_plugins, dirs_exist_ok=True)
            backed_up_items.append("data/plugins/")

    # ۳. کپی فایل .env در صورت وجود
    env_file = root_path / ".env"
    if env_file.is_file():
        shutil.copy2(env_file, backup_dir / ".env")
        backed_up_items.append(".env")

    # ۴. ثبت متادیتای بکاپ در backup_meta.json
    meta = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "previous_version": str(previous_version or get_current_app_version()),
        "app_root": str(root_path),
        "backed_up_items": backed_up_items,
    }
    (backup_dir / "backup_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # ۵. پاک‌سازی بکاپ‌های قدیمی‌تر از سقف keep_last
    _cleanup_old_backups(backups_root, keep_last=keep_last)

    logger.info("User data backup created at: %s", backup_dir)
    return backup_dir


# ===================================================================
# ۶. استخراج امن در فضای موقت و پاک‌سازی حفاظتی (`stage_update_package`)
# ===================================================================

def _purge_protected_from_staging(staging_dir: Path, protected_patterns: Sequence[str]) -> None:
    """
    پاک‌سازی حفاظتی (Defense-in-Depth):
    حذف قطعی هر فایل یا پوشه درون Staging که با `PROTECTED_UPDATE_PATHS` منطبق است
    (به همراه `update_result.json` و `update_manifest.json`) تا حتی اگر توسعه‌دهنده سهواً
    فایل دیتابیس یا افزونه‌ای را درون `.zip` قرار داده باشد، هیچ شانسی برای بازنویسی داده‌های کاربر نباشد.
    """
    staging_root = staging_dir.resolve()

    # حذف فایل‌های کنترل داخلی از Staging تا ریشه برنامه تمیز بماند
    for meta_name in (UPDATE_RESULT_FILENAME, UPDATE_MANIFEST_FILENAME):
        meta_path = staging_root / meta_name
        if meta_path.is_file():
            try:
                meta_path.unlink()
            except OSError:
                pass

    # پیمایش از پایین به بالا جهت حذف امن هم‌زمان فایل‌ها و پوشه‌های محافظت‌شده
    for current_dir, dirnames, filenames in os.walk(staging_root, topdown=False):
        curr_path = Path(current_dir)
        for fname in filenames:
            fpath = curr_path / fname
            rel = fpath.relative_to(staging_root).as_posix()
            if is_protected_path(rel, protected_patterns):
                try:
                    fpath.unlink()
                    logger.info("Stripped protected file from staging: %s", rel)
                except OSError:
                    pass

        for dname in dirnames:
            dpath = curr_path / dname
            rel = dpath.relative_to(staging_root).as_posix()
            if is_protected_path(rel, protected_patterns):
                try:
                    shutil.rmtree(dpath, ignore_errors=True)
                    logger.info("Stripped protected directory from staging: %s", rel)
                except OSError:
                    pass


def stage_update_package(zip_path: str, info: UpdatePackageInfo) -> Path:
    """
    استخراج امن فایل `.zip` درون یک پوشه موقت یکتا در `%TEMP%` با حذف `strip_root_prefix`،
    شمارش واقعی بایت‌های استخراج‌شده (مقابله با هدر جعلی Zip Bomb) و پاک‌سازی حفاظتی مسیرهای کاربر.
    """
    src_zip = Path(str(zip_path or info.zip_path)).resolve()
    if not src_zip.is_file() or not zipfile.is_zipfile(src_zip):
        raise ValueError("فایل فشرده به‌روزرسانی معتبر نیست یا در دسترس نمی‌باشد.")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    staging_dir = (
        Path(tempfile.gettempdir())
        / f"ccr_update_staging_{timestamp}_{os.getpid()}_{secrets.token_hex(3)}"
    ).resolve()
    staging_dir.mkdir(parents=True, exist_ok=True)

    protected_patterns = get_protected_update_paths()
    strip_prefix = str(info.strip_root_prefix or "").strip("/")

    try:
        extracted_bytes = 0
        extracted_files = 0

        with zipfile.ZipFile(src_zip, "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_UPDATE_FILE_COUNT:
                raise ValueError("تعداد فایل‌های درون بسته بیش از سقف مجاز است.")

            for member in infos:
                parts = _validate_zip_member_path(member.filename)
                if not parts or parts[0] == "__MACOSX":
                    continue
                if _is_zip_symlink(member):
                    raise ValueError(f"وجود Symlink درون آرشیو مجاز نیست ({member.filename}).")

                rel_parts = parts[1:] if (strip_prefix and parts[0] == strip_prefix) else parts
                if not rel_parts:
                    continue

                rel_posix = "/".join(rel_parts)

                # رد کردن پیشگیرانه فایل‌های محافظت‌شده و متافایل‌های کنترل حتی پیش از نوشتن روی دیسک
                if rel_posix in (UPDATE_MANIFEST_FILENAME, UPDATE_RESULT_FILENAME):
                    continue
                if is_protected_path(rel_posix, protected_patterns):
                    logger.info("Skipped extracting protected path from update zip: %s", rel_posix)
                    continue

                target_path = (staging_dir / Path(*rel_parts)).resolve()
                try:
                    target_path.relative_to(staging_dir)
                except ValueError as exc:
                    raise ValueError(
                        f"خطای امنیتی (Zip Slip): مسیر استخراج خارج از پوشه موقت ({member.filename})."
                    ) from exc

                if member.is_dir():
                    target_path.mkdir(parents=True, exist_ok=True)
                    continue

                extracted_files += 1
                if extracted_files > MAX_UPDATE_FILE_COUNT:
                    raise ValueError("تعداد فایل‌های استخراج‌شده از سقف مجاز فراتر رفت.")

                target_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src_stream, open(target_path, "wb") as dst_stream:
                    while True:
                        chunk = src_stream.read(_EXTRACT_CHUNK_SIZE)
                        if not chunk:
                            break
                        extracted_bytes += len(chunk)
                        if extracted_bytes > MAX_UPDATE_UNCOMPRESSED_BYTES:
                            raise ValueError(
                                "خطای امنیتی (Zip Bomb): حجم واقعی فایل‌های استخراج‌شده از سقف ۲۰۰ مگابایت فراتر رفت."
                            )
                        dst_stream.write(chunk)

        # گام دفاع در عمق: بازبینی و حذف مجدد هر مسیر محافظت‌شده احتمالی از پوشه Staging
        _purge_protected_from_staging(staging_dir, protected_patterns)
        return staging_dir

    except Exception:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise


# ===================================================================
# ۷. تعیین دستور راه‌اندازی مجدد (`resolve_restart_command`)
# ===================================================================

def _is_windows_platform() -> bool:
    """تشخیص دقیق محیط ویندوز."""
    return platform.system().lower().startswith("win") or sys.platform == "win32"


def _resolve_windows_python_executable(prefer_windowless: bool = True) -> str:
    """
    تبدیل هوشمند `python.exe` به `pythonw.exe` روی ویندوز در صورت وجود فایل `pythonw.exe`
    در کنار مفسر فعلی، جهت جلوگیری از باز شدن پنجره سیاه کنسول هنگام اجرای آپدیتر یا راه‌اندازی مجدد CCR.
    """
    exe_path = Path(sys.executable).resolve()
    if prefer_windowless and _is_windows_platform():
        if exe_path.name.lower() == "python.exe":
            pythonw_path = exe_path.with_name("pythonw.exe")
            if pythonw_path.is_file():
                return str(pythonw_path)
    return str(exe_path)


def resolve_restart_command(app_root: Path) -> List[str]:
    """
    تعیین دقیق دستور راه‌اندازی مجدد برنامه پس از پایان جایگزینی فایل‌ها:
    - در حالت فایل اجرایی بسته‌بندی‌شده (`PyInstaller`): `[sys.executable]`
    - در حالت اجرای سورس پایتون روی ویندوز: انتخاب `pythonw.exe` در کنار `python.exe` (در صورت وجود)
      برای جلوگیری از باز شدن پنجره کنسول سیاه، به همراه بررسی وجود `app_root / "main.py"`
      (با مسیر جایگزین `app_root / "ui" / "main.py"`).
    """
    root_path = Path(app_root).resolve()
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve())]

    python_exe = _resolve_windows_python_executable(prefer_windowless=True)

    main_script = root_path / "main.py"
    if not main_script.is_file():
        fallback_script = root_path / "ui" / "main.py"
        if fallback_script.is_file():
            main_script = fallback_script

    return [python_exe, str(main_script)]


# ===================================================================
# ۸. تولید و پرتاب اسکریپت‌های کمکی جداشده (`launch_detached_updater`)
# ===================================================================

def _build_windows_python_helper_script() -> str:
    """
    تولید اسکریپت کمکی مستقل پایتون (`apply_ccr_update_<id>.py`) ویژه اجرای سورس پایتون روی ویندوز:
    - صرفاً با کتابخانه استاندارد پایتون و بدون وابستگی به PowerShell یا سیاست‌های اجرایی ویندوز.
    - انتظار دقیق برای خروج `PID` برنامه والد از طریق `OpenProcess(SYNCHRONIZE)` و `WaitForSingleObject`
      با تعریف کامل `argtypes`/`restype` برای ایمنی ۱۰۰٪ در ویندوز ۶۴ بیتی + مکث ۴۰۰ میلی‌ثانیه‌ای.
    - اسنپ‌شات انتخابی (Selective Rollback Snapshot) منحصراً روی فایل‌های موجود در `staging_dir`.
    - رفع ویژگی `ReadOnly` و تلاش مجدد کوتاه (۳ بار × ۲۵۰ میلی‌ثانیه) در برابر قفل‌های موقت آنتی‌ویروس.
    - بلوک واحد `try / except / finally` با ثبت لاگ مرحله‌به‌مرحله، Rollback کامل در خطا،
      پاک‌سازی `%TEMP%`، تضمین قطعی راه‌اندازی مجدد برنامه با `CREATE_NEW_PROCESS_GROUP` (بدون `CREATE_NO_WINDOW`)
      و خودحذف‌سازی اسکریپت به‌عنوان آخرین گام.
    """
    return r'''#!/usr/bin/env python3
"""Detached CCR offline updater helper (Windows Python source mode)."""

from __future__ import annotations

import ctypes
import fnmatch
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import List, Optional

SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
CREATE_NEW_PROCESS_GROUP = 0x00000200

_LOG_FILE_FALLBACK: Optional[Path] = None


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def log(message: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {message}"
    try:
        if sys.stdout is not None:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
            return
    except Exception:
        pass

    if _LOG_FILE_FALLBACK is not None:
        try:
            with open(_LOG_FILE_FALLBACK, "a", encoding="utf-8", errors="replace") as fp:
                fp.write(line + "\n")
        except Exception:
            pass


def normalize_rel(rel_path: str) -> str:
    return str(rel_path or "").replace("\\", "/").strip("/")


def is_protected(rel_posix: str, protected_patterns: List[str]) -> bool:
    norm = normalize_rel(rel_posix)
    if not norm:
        return False
    norm_low = norm.lower()
    for raw_pat in protected_patterns:
        pat = normalize_rel(raw_pat).lower()
        if not pat:
            continue
        if fnmatch.fnmatchcase(norm_low, pat):
            return True
        base_dir = pat[:-2] if pat.endswith("/*") else pat
        if base_dir and "*" not in base_dir and "?" not in base_dir:
            if norm_low == base_dir or norm_low.startswith(base_dir + "/"):
                return True
    return False


def clear_readonly(path: Path) -> None:
    try:
        if path.exists():
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def safe_copy_file(src: Path, dst: Path, retries: int = 3, delay_sec: float = 0.25) -> None:
    os.makedirs(dst.parent, exist_ok=True)
    last_err: Optional[Exception] = None
    for attempt in range(1, max(1, retries) + 1):
        try:
            if dst.exists():
                clear_readonly(dst)
            shutil.copy2(src, dst)
            return
        except (PermissionError, OSError) as exc:
            last_err = exc
            log(f"Retry {attempt}/{retries} copying '{src.name}' -> '{dst}': {exc}")
            if attempt < retries:
                time.sleep(delay_sec)
    if last_err is not None:
        raise last_err


def safe_unlink_file(path: Path, retries: int = 3, delay_sec: float = 0.25) -> None:
    if not path.exists():
        return
    for attempt in range(1, max(1, retries) + 1):
        try:
            clear_readonly(path)
            path.unlink()
            return
        except (PermissionError, OSError) as exc:
            log(f"Retry {attempt}/{retries} deleting '{path}': {exc}")
            if attempt < retries:
                time.sleep(delay_sec)


def wait_for_parent_exit(pid: int, timeout_ms: int = 30000) -> None:
    if pid <= 0:
        return
    log(f"Waiting for parent process PID={pid} to exit (timeout={timeout_ms}ms)...")
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_uint32]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_bool

        handle = kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
        if not handle:
            log(f"Parent PID={pid} already exited or handle unavailable.")
        else:
            try:
                wait_res = kernel32.WaitForSingleObject(handle, int(timeout_ms))
                if wait_res == WAIT_OBJECT_0:
                    log(f"Parent PID={pid} exited cleanly.")
                elif wait_res == WAIT_TIMEOUT:
                    log(f"Warning: wait timed out after {timeout_ms}ms for PID={pid}.")
                else:
                    log(f"WaitForSingleObject returned code {wait_res} for PID={pid}.")
            finally:
                kernel32.CloseHandle(handle)
    except Exception as exc:
        log(f"OpenProcess/WaitForSingleObject fallback triggered: {exc}")
        time.sleep(1.5)

    # مکث کوتاه ۴۰۰ میلی‌ثانیه‌ای برای آزادسازی کامل قفل فایل‌ها توسط ویندوز
    time.sleep(0.4)


def write_result_json(
    result_file: Path,
    status: str,
    from_version: str,
    to_version: str,
    error_message: str = "",
) -> None:
    payload = {
        "status": status,
        "from_version": from_version,
        "to_version": to_version,
        "error": error_message,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }
    os.makedirs(result_file.parent, exist_ok=True)
    result_file.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    log(f"Wrote update_result.json with status='{status}'.")


def _on_rmtree_error(func, path, _exc_info) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except Exception:
        pass


def main() -> int:
    global _LOG_FILE_FALLBACK
    _configure_stdio_utf8()

    script_path = Path(__file__).resolve()
    if len(sys.argv) < 2:
        log("Error: Missing job JSON path argument.")
        return 1

    job_path = Path(sys.argv[1]).resolve()
    app_root: Optional[Path] = None
    staging_dir: Optional[Path] = None
    rollback_dir: Optional[Path] = None
    result_file: Optional[Path] = None
    from_version = ""
    to_version = ""
    protected_patterns: List[str] = []
    restart_cmd: List[str] = []

    backed_up_files: List[str] = []
    created_files: List[str] = []

    try:
        if not job_path.is_file():
            raise FileNotFoundError(f"Job file not found: {job_path}")

        job = json.loads(job_path.read_text(encoding="utf-8-sig"))
        if job.get("log_file"):
            _LOG_FILE_FALLBACK = Path(str(job["log_file"])).resolve()

        target_pid = int(job.get("pid", 0) or 0)
        app_root = Path(str(job["app_root"])).resolve()
        staging_dir = Path(str(job["staging_dir"])).resolve()
        rollback_dir = Path(str(job["rollback_dir"])).resolve()
        result_file = Path(str(job["result_file"])).resolve()
        from_version = str(job.get("from_version", "") or "")
        to_version = str(job.get("to_version", "") or "")
        protected_patterns = [str(p) for p in job.get("protected_paths", []) if str(p).strip()]
        restart_cmd = [str(c) for c in job.get("restart_cmd", []) if str(c).strip()]

        log(f"CCR Python Updater started | {from_version} -> {to_version}")
        log(f"app_root={app_root} | staging_dir={staging_dir}")

        # ۱. انتظار برای بسته شدن کامل فرآیند والد
        wait_for_parent_exit(target_pid, timeout_ms=30000)

        if not staging_dir.is_dir():
            raise FileNotFoundError(f"Staging directory missing: {staging_dir}")

        # ۲. جمع‌آوری فایل‌های غیرمحافظت‌شده داخل staging_dir
        staging_files: List[str] = []
        for curr_dir, dirnames, filenames in os.walk(staging_dir):
            curr_path = Path(curr_dir)
            kept_dirs = []
            for dname in dirnames:
                rel_d = (curr_path / dname).relative_to(staging_dir).as_posix()
                if not is_protected(rel_d, protected_patterns):
                    kept_dirs.append(dname)
            dirnames[:] = kept_dirs

            for fname in filenames:
                rel_f = (curr_path / fname).relative_to(staging_dir).as_posix()
                if rel_f in ("update_result.json", "update_manifest.json"):
                    continue
                if is_protected(rel_f, protected_patterns):
                    continue
                staging_files.append(rel_f)

        log(f"Collected {len(staging_files)} staged file(s) for selective snapshot & apply.")

        # ۳. اسنپ‌شات انتخابی Rollback (فقط فایل‌های موجود در staging_dir که در app_root وجود دارند)
        if rollback_dir.exists():
            shutil.rmtree(rollback_dir, onerror=_on_rmtree_error)
        os.makedirs(rollback_dir, exist_ok=True)

        for rel_f in staging_files:
            dst_file = app_root / Path(*rel_f.split("/"))
            if dst_file.is_file():
                rb_file = rollback_dir / Path(*rel_f.split("/"))
                safe_copy_file(dst_file, rb_file)
                backed_up_files.append(rel_f)
            else:
                created_files.append(rel_f)

        log(
            f"Selective rollback snapshot ready: {len(backed_up_files)} existing backed up, "
            f"{len(created_files)} new file(s) tracked."
        )

        # ۴. جایگزینی ایمن فایل‌های نسخه جدید با رفع ReadOnly و تلاش مجدد
        for rel_f in staging_files:
            src_file = staging_dir / Path(*rel_f.split("/"))
            dst_file = app_root / Path(*rel_f.split("/"))
            safe_copy_file(src_file, dst_file)

        log(f"Successfully applied {len(staging_files)} file(s) to app_root.")

        # ۵. ثبت وضعیت موفقیت
        write_result_json(result_file, "success", from_version, to_version, "")

    except Exception as exc:
        err_msg = str(exc)
        log("Update failed! Traceback follows:\n" + traceback.format_exc())

        # Rollback کامل: بازگردانی فایل‌های قبلی و حذف فایل‌های تازه ایجادشده
        rollback_errors: List[str] = []
        if app_root is not None:
            log("Starting automatic Rollback...")
            if rollback_dir is not None and rollback_dir.is_dir():
                for rel_f in backed_up_files:
                    if is_protected(rel_f, protected_patterns):
                        continue
                    rb_file = rollback_dir / Path(*rel_f.split("/"))
                    dst_file = app_root / Path(*rel_f.split("/"))
                    if rb_file.is_file():
                        try:
                            safe_copy_file(rb_file, dst_file)
                        except Exception as rb_exc:
                            rollback_errors.append(f"{rel_f}: {rb_exc}")

            for rel_f in created_files:
                if is_protected(rel_f, protected_patterns):
                    continue
                dst_file = app_root / Path(*rel_f.split("/"))
                if dst_file.is_file():
                    try:
                        safe_unlink_file(dst_file)
                    except Exception as del_exc:
                        rollback_errors.append(f"del {rel_f}: {del_exc}")

            if rollback_errors:
                err_msg = f"{err_msg} | خطاهای جزئی در بازگردانی: {'; '.join(rollback_errors[:5])}"
            log("Automatic Rollback completed.")

            try:
                target_res = result_file if result_file is not None else (app_root / "update_result.json")
                write_result_json(target_res, "rolled_back", from_version, to_version, err_msg)
            except Exception as res_exc:
                log(f"Failed to write rolled_back update_result.json: {res_exc}")

    finally:
        # ۶. پاک‌سازی پوشه‌های موقت و فایل job (بدون مسدود کردن راه‌اندازی مجدد)
        log("Cleaning up temporary staging, rollback, and job files...")
        for tmp_dir in (staging_dir, rollback_dir):
            if tmp_dir is not None and tmp_dir.exists():
                try:
                    shutil.rmtree(tmp_dir, onerror=_on_rmtree_error)
                except Exception as clean_exc:
                    log(f"Warning: could not remove '{tmp_dir}': {clean_exc}")

        if job_path.exists():
            try:
                safe_unlink_file(job_path)
            except Exception as clean_exc:
                log(f"Warning: could not remove '{job_path}': {clean_exc}")

        # ۷. راه‌اندازی مجدد تضمین‌شده برنامه در cwd=app_root (بدون CREATE_NO_WINDOW تا پنجره GUI باز شود)
        if restart_cmd and app_root is not None and app_root.is_dir():
            try:
                log(f"Relaunching CCR: {restart_cmd} (cwd={app_root})")
                subprocess.Popen(
                    restart_cmd,
                    cwd=str(app_root),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                    creationflags=CREATE_NEW_PROCESS_GROUP,
                )
                log("CCR relaunch command dispatched successfully.")
            except Exception as launch_exc:
                log(f"CRITICAL: Failed to relaunch CCR: {launch_exc}\n{traceback.format_exc()}")
        else:
            log("Warning: restart_cmd or app_root is empty; cannot relaunch CCR.")

        # ۸. خودحذف‌سازی اسکریپت کمکی به عنوان آخرین خط پس از پرتاب فرآیند جدید
        try:
            if script_path.is_file():
                clear_readonly(script_path)
                script_path.unlink()
        except Exception as self_exc:
            log(f"Warning: could not self-delete helper script: {self_exc}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _build_windows_powershell_script() -> str:
    """
    تولید اسکریپت اصلاح‌شده PowerShell (`apply_ccr_update_<id>.ps1`) ویژه نسخه‌های `.exe` (`PyInstaller`):
    - پشتیبانی ۱۰۰٪ از مسیرهای یونیکد/فارسی و کاراکترهای `[` و `]` با `[System.IO.Directory]::CreateDirectory`.
    - اسنپ‌شات انتخابی Rollback صرفاً روی فایل‌های `staging_dir` و ثبت `createdFiles`.
    - رفع ویژگی `ReadOnly` و تلاش مجدد ۳ مرحله‌ای (۲۵۰ میلی‌ثانیه) هنگام کپی و حذف.
    - بلوک واحد `try / catch / finally` با ثبت لاگ مرحله‌به‌مرحله در خروجی استاندارد (هدایت‌شده به `ccr_updater_last.log`)،
      Rollback خودکار و تضمین قطعی راه‌اندازی مجدد برنامه در `finally`.
    """
    return r'''param(
    [Parameter(Mandatory=$true)]
    [string]$JobPath
)

$ErrorActionPreference = "Stop"
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

function Write-UpdaterLog {
    param([string]$Message)
    $ts = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    Write-Output "[$ts] $Message"
}

function Normalize-RelPath {
    param([string]$RelPath)
    if ([string]::IsNullOrWhiteSpace($RelPath)) { return "" }
    return ($RelPath -replace '\\', '/').Trim('/')
}

function Test-IsProtectedPath {
    param(
        [string]$RelPath,
        [string[]]$Patterns
    )
    $norm = Normalize-RelPath $RelPath
    if ([string]::IsNullOrEmpty($norm)) { return $false }
    $normLower = $norm.ToLowerInvariant()

    foreach ($rawPat in $Patterns) {
        if ([string]::IsNullOrWhiteSpace($rawPat)) { continue }
        $pat = (Normalize-RelPath $rawPat).ToLowerInvariant()

        if ($normLower -like $pat) {
            return $true
        }

        $baseDir = $pat
        if ($baseDir.EndsWith("/*")) {
            $baseDir = $baseDir.Substring(0, $baseDir.Length - 2)
        }
        if ($baseDir -and ($baseDir -notmatch '[\*\?]')) {
            if ($normLower -eq $baseDir -or $normLower.StartsWith($baseDir + "/")) {
                return $true
            }
        }
    }
    return $false
}

function Get-RelativePathCompat {
    param(
        [string]$BaseDir,
        [string]$FullPath
    )
    $baseNormalized = [System.IO.Path]::GetFullPath($BaseDir).TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar
    $fullNormalized = [System.IO.Path]::GetFullPath($FullPath)
    if ($fullNormalized.StartsWith($baseNormalized, [System.StringComparison]::OrdinalIgnoreCase)) {
        return $fullNormalized.Substring($baseNormalized.Length)
    }
    return [System.IO.Path]::GetFileName($fullNormalized)
}

function Clear-ReadOnlyAttr {
    param([string]$FilePath)
    try {
        if ([System.IO.File]::Exists($FilePath)) {
            $attrs = [System.IO.File]::GetAttributes($FilePath)
            if (($attrs -band [System.IO.FileAttributes]::ReadOnly) -ne 0) {
                [System.IO.File]::SetAttributes($FilePath, ($attrs -band (-bnot [System.IO.FileAttributes]::ReadOnly)))
            }
        }
    } catch {}
}

function Copy-FileWithRetry {
    param(
        [string]$SourceFile,
        [string]$DestFile,
        [int]$Retries = 3,
        [int]$DelayMs = 250
    )
    $destParent = [System.IO.Path]::GetDirectoryName($DestFile)
    if (-not [string]::IsNullOrEmpty($destParent)) {
        [System.IO.Directory]::CreateDirectory($destParent) | Out-Null
    }

    for ($attempt = 1; $attempt -le $Retries; $attempt++) {
        try {
            Clear-ReadOnlyAttr -FilePath $DestFile
            [System.IO.File]::Copy($SourceFile, $DestFile, $true)
            return
        } catch {
            Write-UpdaterLog ("Retry {0}/{1} copying '{2}': {3}" -f $attempt, $Retries, $DestFile, $_.Exception.Message)
            if ($attempt -ge $Retries) {
                throw
            }
            Start-Sleep -Milliseconds $DelayMs
        }
    }
}

function Remove-FileWithRetry {
    param(
        [string]$FilePath,
        [int]$Retries = 3,
        [int]$DelayMs = 250
    )
    if (-not [System.IO.File]::Exists($FilePath)) { return }
    for ($attempt = 1; $attempt -le $Retries; $attempt++) {
        try {
            Clear-ReadOnlyAttr -FilePath $FilePath
            [System.IO.File]::Delete($FilePath)
            return
        } catch {
            Write-UpdaterLog ("Retry {0}/{1} deleting '{2}': {3}" -f $attempt, $Retries, $FilePath, $_.Exception.Message)
            if ($attempt -lt $Retries) {
                Start-Sleep -Milliseconds $DelayMs
            }
        }
    }
}

function Write-ResultJson {
    param(
        [string]$ResultFile,
        [string]$Status,
        [string]$FromVersion,
        [string]$ToVersion,
        [string]$ErrorMessage
    )
    $resParent = [System.IO.Path]::GetDirectoryName($ResultFile)
    if (-not [string]::IsNullOrEmpty($resParent)) {
        [System.IO.Directory]::CreateDirectory($resParent) | Out-Null
    }
    $payload = [ordered]@{
        status       = $Status
        from_version = $FromVersion
        to_version   = $ToVersion
        error        = $ErrorMessage
        timestamp    = (Get-Date).ToString("yyyy-MM-ddTHH:mm:ss")
    }
    $jsonText = $payload | ConvertTo-Json -Depth 4
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($ResultFile, $jsonText, $utf8NoBom)
    Write-UpdaterLog "Wrote update_result.json with status='$Status'."
}

function Format-CommandArg {
    param([string]$Arg)
    if ($null -eq $Arg) { return '""' }
    $escaped = $Arg -replace '(\\*)"', '$1$1\"'
    $escaped = $escaped -replace '(\\+)$', '$1$1'
    return '"' + $escaped + '"'
}

$appRoot = ""
$stagingDir = ""
$rollbackDir = ""
$resultFile = ""
$fromVersion = ""
$toVersion = ""
$protectedPatterns = @()
$restartCmd = @()

$backedUpFiles = New-Object System.Collections.Generic.List[string]
$createdFiles  = New-Object System.Collections.Generic.List[string]

try {
    if (-not [System.IO.File]::Exists($JobPath)) {
        throw "Job file not found: $JobPath"
    }

    $rawJson = [System.IO.File]::ReadAllText($JobPath, [System.Text.Encoding]::UTF8)
    $job = $rawJson | ConvertFrom-Json

    $targetPid         = [int]$job.pid
    $appRoot           = [string]$job.app_root
    $stagingDir        = [string]$job.staging_dir
    $rollbackDir       = [string]$job.rollback_dir
    $resultFile        = [string]$job.result_file
    $fromVersion       = [string]$job.from_version
    $toVersion         = [string]$job.to_version
    $protectedPatterns = @($job.protected_paths)
    $restartCmd        = @($job.restart_cmd)

    Write-UpdaterLog "CCR PowerShell Updater started | $fromVersion -> $toVersion"
    Write-UpdaterLog "app_root=$appRoot | staging_dir=$stagingDir"

    # گام ۱: انتظار تا بسته شدن کامل PID فعلی برنامه (حداکثر ۳۰ ثانیه با بررسی هر ۳۰۰ میلی‌ثانیه)
    if ($targetPid -gt 0) {
        Write-UpdaterLog "Waiting for parent PID=$targetPid to exit..."
        $waitedMs = 0
        $maxWaitMs = 30000
        while ($waitedMs -lt $maxWaitMs) {
            $proc = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
            if ($null -eq $proc) {
                break
            }
            Start-Sleep -Milliseconds 300
            $waitedMs += 300
        }
        Write-UpdaterLog "Parent PID wait finished after ${waitedMs}ms."
    }
    Start-Sleep -Milliseconds 400

    if (-not [System.IO.Directory]::Exists($stagingDir)) {
        throw "Staging directory missing: $stagingDir"
    }

    # گام ۲: جمع‌آوری لیست فایل‌های موجود در staging_dir (با حذف مسیرهای محافظت‌شده)
    $stagingFiles = New-Object System.Collections.Generic.List[string]
    $queue = New-Object System.Collections.Generic.Queue[string]
    $queue.Enqueue($stagingDir)

    while ($queue.Count -gt 0) {
        $currDir = $queue.Dequeue()
        $entries = Get-ChildItem -LiteralPath $currDir -Force -ErrorAction Stop
        foreach ($entry in $entries) {
            $rel = Get-RelativePathCompat -BaseDir $stagingDir -FullPath $entry.FullName
            $relPosix = Normalize-RelPath $rel

            if ($relPosix -eq "update_result.json" -or $relPosix -eq "update_manifest.json") {
                continue
            }
            if (Test-IsProtectedPath -RelPath $relPosix -Patterns $protectedPatterns) {
                continue
            }

            if ($entry.PSIsContainer) {
                $queue.Enqueue($entry.FullName)
            } else {
                $stagingFiles.Add($rel) | Out-Null
            }
        }
    }

    Write-UpdaterLog ("Collected {0} staged file(s) for selective snapshot & apply." -f $stagingFiles.Count)

    # گام ۳: اسنپ‌شات انتخابی Rollback (فقط فایل‌های متناظر با staging_dir)
    if ([System.IO.Directory]::Exists($rollbackDir)) {
        Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    [System.IO.Directory]::CreateDirectory($rollbackDir) | Out-Null

    foreach ($rel in $stagingFiles) {
        $dstPath = Join-Path $appRoot $rel
        if ([System.IO.File]::Exists($dstPath)) {
            $rbPath = Join-Path $rollbackDir $rel
            Copy-FileWithRetry -SourceFile $dstPath -DestFile $rbPath
            $backedUpFiles.Add($rel) | Out-Null
        } else {
            $createdFiles.Add($rel) | Out-Null
        }
    }

    Write-UpdaterLog ("Selective rollback snapshot ready: {0} backed up, {1} new file(s)." -f $backedUpFiles.Count, $createdFiles.Count)

    # گام ۴: جایگزینی فایل‌های جدید با رفع ReadOnly و تلاش مجدد
    foreach ($rel in $stagingFiles) {
        $srcPath = Join-Path $stagingDir $rel
        $dstPath = Join-Path $appRoot $rel
        Copy-FileWithRetry -SourceFile $srcPath -DestFile $dstPath
    }

    Write-UpdaterLog ("Successfully applied {0} file(s)." -f $stagingFiles.Count)

    # گام ۵: ثبت نتیجه موفق در update_result.json
    Write-ResultJson -ResultFile $resultFile -Status "success" -FromVersion $fromVersion -ToVersion $toVersion -ErrorMessage ""
} catch {
    $applyError = $_.Exception.Message
    Write-UpdaterLog ("Update failed: " + $applyError)
    if ($_.ScriptStackTrace) {
        Write-UpdaterLog $_.ScriptStackTrace
    }

    $rollbackNotes = New-Object System.Collections.Generic.List[string]
    if (-not [string]::IsNullOrEmpty($appRoot)) {
        Write-UpdaterLog "Starting automatic Rollback..."
        foreach ($rel in $backedUpFiles) {
            $relPosix = Normalize-RelPath $rel
            if (Test-IsProtectedPath -RelPath $relPosix -Patterns $protectedPatterns) { continue }
            $rbPath = Join-Path $rollbackDir $rel
            $dstPath = Join-Path $appRoot $rel
            if ([System.IO.File]::Exists($rbPath)) {
                try {
                    Copy-FileWithRetry -SourceFile $rbPath -DestFile $dstPath
                } catch {
                    $rollbackNotes.Add("${rel}: " + $_.Exception.Message) | Out-Null
                }
            }
        }
        foreach ($rel in $createdFiles) {
            $relPosix = Normalize-RelPath $rel
            if (Test-IsProtectedPath -RelPath $relPosix -Patterns $protectedPatterns) { continue }
            $dstPath = Join-Path $appRoot $rel
            if ([System.IO.File]::Exists($dstPath)) {
                try {
                    Remove-FileWithRetry -FilePath $dstPath
                } catch {
                    $rollbackNotes.Add("del ${rel}: " + $_.Exception.Message) | Out-Null
                }
            }
        }
        Write-UpdaterLog "Automatic Rollback finished."

        $finalErr = $applyError
        if ($rollbackNotes.Count -gt 0) {
            $finalErr = $finalErr + " | خطا در بازگردانی: " + (($rollbackNotes | Select-Object -First 5) -join "; ")
        }
        try {
            $targetRes = if (-not [string]::IsNullOrEmpty($resultFile)) { $resultFile } else { Join-Path $appRoot "update_result.json" }
            Write-ResultJson -ResultFile $targetRes -Status "rolled_back" -FromVersion $fromVersion -ToVersion $toVersion -ErrorMessage $finalErr
        } catch {
            Write-UpdaterLog ("Failed to write rolled_back update_result.json: " + $_.Exception.Message)
        }
    }
} finally {
    # گام ۶: پاک‌سازی پوشه‌های موقت و فایل job
    Write-UpdaterLog "Cleaning up temporary staging, rollback, and job files..."
    if ($stagingDir -and [System.IO.Directory]::Exists($stagingDir)) {
        Remove-Item -LiteralPath $stagingDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($rollbackDir -and [System.IO.Directory]::Exists($rollbackDir)) {
        Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($JobPath -and [System.IO.File]::Exists($JobPath)) {
        Remove-Item -LiteralPath $JobPath -Force -ErrorAction SilentlyContinue
    }

    # گام ۷: راه‌اندازی مجدد تضمین‌شده برنامه در تمام سناریوها
    if ($restartCmd.Count -gt 0 -and (-not [string]::IsNullOrEmpty($appRoot)) -and [System.IO.Directory]::Exists($appRoot)) {
        try {
            $exePath = [string]$restartCmd[0]
            Write-UpdaterLog "Relaunching CCR: $exePath (cwd=$appRoot)"
            if ($restartCmd.Count -gt 1) {
                $quotedArgs = @()
                for ($i = 1; $i -lt $restartCmd.Count; $i++) {
                    $quotedArgs += (Format-CommandArg ([string]$restartCmd[$i]))
                }
                $argString = ($quotedArgs -join " ")
                Start-Process -FilePath $exePath -ArgumentList $argString -WorkingDirectory $appRoot
            } else {
                Start-Process -FilePath $exePath -WorkingDirectory $appRoot
            }
            Write-UpdaterLog "CCR relaunch dispatched successfully."
        } catch {
            Write-UpdaterLog ("CRITICAL: Failed to relaunch CCR: " + $_.Exception.Message)
        }
    } else {
        Write-UpdaterLog "Warning: restart_cmd or app_root missing; cannot relaunch CCR."
    }

    # گام ۸: خودحذف‌سازی فایل اسکریپت موقت
    try {
        $selfPath = $MyInvocation.MyCommand.Path
        if ($selfPath -and [System.IO.File]::Exists($selfPath)) {
            Remove-Item -LiteralPath $selfPath -Force -ErrorAction SilentlyContinue
        }
    } catch {}
}
'''


def _build_posix_shell_script() -> str:
    """
    تولید اسکریپت مستقل POSIX (`apply_ccr_update_<id>.sh`) ویژه لینوکس و macOS با
    اسنپ‌شات انتخابی Rollback، رفع ReadOnly با تلاش مجدد، ثبت لاگ و تضمین راه‌اندازی مجدد در `finally`.
    """
    return r'''#!/usr/bin/env bash
set -u

JOB_PATH="${1:-}"
SCRIPT_PATH="$0"

if [ -z "$JOB_PATH" ] || [ ! -f "$JOB_PATH" ]; then
    exit 1
fi

PY_BIN="$(command -v python3 || command -v python || true)"
if [ -n "$PY_BIN" ]; then
"$PY_BIN" - "$JOB_PATH" <<'PYEOF'
import fnmatch
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

def log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)

def is_protected(rel_posix: str, protected_patterns) -> bool:
    norm = rel_posix.replace("\\", "/").strip("/")
    if not norm:
        return False
    for raw_pat in protected_patterns:
        pat = str(raw_pat).replace("\\", "/").strip("/")
        if not pat:
            continue
        if fnmatch.fnmatchcase(norm, pat):
            return True
        base_dir = pat[:-2] if pat.endswith("/*") else pat
        if base_dir and "*" not in base_dir and "?" not in base_dir:
            if norm == base_dir or norm.startswith(base_dir + "/"):
                return True
    return False

def safe_copy_file(src: Path, dst: Path, retries: int = 3, delay_sec: float = 0.25) -> None:
    os.makedirs(dst.parent, exist_ok=True)
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            if dst.exists():
                try:
                    os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
            shutil.copy2(src, dst)
            return
        except (PermissionError, OSError) as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(delay_sec)
    if last_err is not None:
        raise last_err

def write_result(result_file: Path, status: str, from_ver: str, to_ver: str, err: str = "") -> None:
    payload = {
        "status": status,
        "from_version": from_ver,
        "to_version": to_ver,
        "error": err,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }
    os.makedirs(result_file.parent, exist_ok=True)
    result_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

job_path = Path(sys.argv[1]).resolve()
app_root = None
staging_dir = None
rollback_dir = None
result_file = None
from_version = ""
to_version = ""
protected_patterns = []
restart_cmd = []
backed_up_files = []
created_files = []

try:
    job = json.loads(job_path.read_text(encoding="utf-8-sig"))
    target_pid = int(job.get("pid", 0) or 0)
    app_root = Path(job["app_root"]).resolve()
    staging_dir = Path(job["staging_dir"]).resolve()
    rollback_dir = Path(job["rollback_dir"]).resolve()
    result_file = Path(job["result_file"]).resolve()
    from_version = str(job.get("from_version", ""))
    to_version = str(job.get("to_version", ""))
    protected_patterns = list(job.get("protected_paths", []))
    restart_cmd = list(job.get("restart_cmd", []))

    log(f"CCR POSIX Updater started | {from_version} -> {to_version}")

    # ۱. انتظار تا بسته شدن کامل PID فعلی
    if target_pid > 0:
        waited = 0.0
        while waited < 30.0:
            try:
                os.kill(target_pid, 0)
            except ProcessLookupError:
                break
            except PermissionError:
                pass
            time.sleep(0.3)
            waited += 0.3
    time.sleep(0.4)

    # ۲. جمع‌آوری فایل‌های staging_dir و ساخت اسنپ‌شات انتخابی
    staging_files = []
    for current_dir, dirnames, filenames in os.walk(staging_dir):
        curr = Path(current_dir)
        dirnames[:] = [
            d for d in dirnames
            if not is_protected((curr / d).relative_to(staging_dir).as_posix(), protected_patterns)
        ]
        for f in filenames:
            rel = (curr / f).relative_to(staging_dir).as_posix()
            if rel in ("update_result.json", "update_manifest.json"):
                continue
            if not is_protected(rel, protected_patterns):
                staging_files.append(rel)

    if rollback_dir.exists():
        shutil.rmtree(rollback_dir, ignore_errors=True)
    os.makedirs(rollback_dir, exist_ok=True)

    for rel in staging_files:
        dst_file = app_root / Path(*rel.split("/"))
        if dst_file.is_file():
            safe_copy_file(dst_file, rollback_dir / Path(*rel.split("/")))
            backed_up_files.append(rel)
        else:
            created_files.append(rel)

    # ۳. جایگزینی فایل‌های جدید
    for rel in staging_files:
        safe_copy_file(staging_dir / Path(*rel.split("/")), app_root / Path(*rel.split("/")))

    write_result(result_file, "success", from_version, to_version, "")
    log(f"Update succeeded ({len(staging_files)} files).")

except Exception as apply_exc:
    log("Update failed:\n" + traceback.format_exc())
    rb_errors = []
    if app_root is not None:
        for rel in backed_up_files:
            if is_protected(rel, protected_patterns):
                continue
            rb_file = rollback_dir / Path(*rel.split("/"))
            if rb_file.is_file():
                try:
                    safe_copy_file(rb_file, app_root / Path(*rel.split("/")))
                except Exception as exc:
                    rb_errors.append(f"{rel}: {exc}")
        for rel in created_files:
            if is_protected(rel, protected_patterns):
                continue
            dst_file = app_root / Path(*rel.split("/"))
            if dst_file.is_file():
                try:
                    dst_file.unlink()
                except Exception as exc:
                    rb_errors.append(f"del {rel}: {exc}")
        err_str = str(apply_exc)
        if rb_errors:
            err_str += " | خطا در بازگردانی: " + "; ".join(rb_errors[:5])
        try:
            target_res = result_file if result_file is not None else (app_root / "update_result.json")
            write_result(target_res, "rolled_back", from_version, to_version, err_str)
        except Exception:
            pass
finally:
    for d in (staging_dir, rollback_dir):
        if d is not None and d.exists():
            shutil.rmtree(d, ignore_errors=True)
    try:
        if job_path.exists():
            job_path.unlink()
    except OSError:
        pass

    if restart_cmd and app_root is not None and app_root.is_dir():
        try:
            log(f"Relaunching CCR: {restart_cmd}")
            subprocess.Popen(
                restart_cmd,
                cwd=str(app_root),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
        except Exception as launch_exc:
            log(f"Failed to relaunch CCR: {launch_exc}")
PYEOF
fi

rm -f "$JOB_PATH" "$SCRIPT_PATH" >/dev/null 2>&1 || true
'''


def launch_detached_updater(
    app_root: Path,
    staging_dir: Path,
    target_version: str,
    prev_version: str,
) -> None:
    """
    تولید فایل پیکربندی UTF-8 (`ccr_update_job_<id>.json`)، آماده‌سازی فایل لاگ تشخیصی
    `%TEMP%\\ccr_updater_last.log` و اجرای اسکریپت کمکی جداشده:
    - در ویندوز (اجرای سورس پایتون): تولید `apply_ccr_update_<id>.py` و اجرا با `pythonw.exe`
      و پرچم‌های `CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW` (بدون پرچم متعارض `DETACHED_PROCESS`).
    - در ویندوز (فایل اجرایی `.exe` / `PyInstaller`): تولید `apply_ccr_update_<id>.ps1` (UTF-8 BOM)
      و اجرا با `powershell.exe -NoProfile -ExecutionPolicy Bypass -InputFormat None -WindowStyle Hidden`
      و پرچم‌های `CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW`.
    - در لینوکس/مک: تولید `apply_ccr_update_<id>.sh` و اجرا در نشست مستقل (`start_new_session=True`).
    """
    root_path = Path(app_root).resolve()
    staging_path = Path(staging_dir).resolve()
    if not staging_path.is_dir():
        raise ValueError("پوشه موقت به‌روزرسانی (Staging) یافت نشد.")

    temp_root = Path(tempfile.gettempdir()).resolve()
    run_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}"

    job_file = temp_root / f"ccr_update_job_{run_id}.json"
    rollback_dir = temp_root / f"ccr_rollback_{run_id}"
    log_file = temp_root / UPDATER_LOG_FILENAME
    result_file = root_path / UPDATE_RESULT_FILENAME

    restart_cmd = resolve_restart_command(root_path)

    job_payload: Dict[str, Any] = {
        "pid": os.getpid(),
        "app_root": str(root_path),
        "staging_dir": str(staging_path),
        "rollback_dir": str(rollback_dir),
        "result_file": str(result_file),
        "log_file": str(log_file),
        "from_version": str(prev_version or get_current_app_version()),
        "to_version": str(target_version or ""),
        "protected_paths": list(get_protected_update_paths()),
        "restart_cmd": restart_cmd,
    }

    # ذخیره فایل پیکربندی با UTF-8 جهت پشتیبانی کامل از مسیرهای فارسی و فاصله‌دار
    job_file.write_text(
        json.dumps(job_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    is_windows = _is_windows_platform()
    is_frozen = bool(getattr(sys, "frozen", False))

    # باز کردن فایل لاگ تشخیصی در حالت بازنویسی و هدایت stdout/stderr آپدیتر به آن
    log_fp = open(log_file, "w", encoding="utf-8", errors="replace")
    try:
        start_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_fp.write(
            f"[{start_ts}] Launching detached updater | "
            f"platform={platform.system()} | frozen={is_frozen} | "
            f"{job_payload['from_version']} -> {job_payload['to_version']}\n"
        )
        log_fp.flush()

        if is_windows:
            # پرچم‌های سازگار ویندوز (حذف قطعی DETACHED_PROCESS جهت رفع تعارض Win32)
            creation_flags = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            )

            if not is_frozen:
                # حالت اول: اجرای سورس پایتون -> اسکریپت کمکی مستقل پایتون با pythonw.exe
                script_path = temp_root / f"apply_ccr_update_{run_id}.py"
                script_path.write_text(_build_windows_python_helper_script(), encoding="utf-8")

                helper_python = _resolve_windows_python_executable(prefer_windowless=True)
                cmd = [helper_python, str(script_path), str(job_file)]
            else:
                # حالت دوم: نسخه بسته‌بندی‌شده PyInstaller (.exe) -> اسکریپت اصلاح‌شده PowerShell
                script_path = temp_root / f"apply_ccr_update_{run_id}.ps1"
                script_path.write_text(_build_windows_powershell_script(), encoding="utf-8-sig")

                powershell_exe = shutil.which("powershell.exe") or shutil.which("powershell") or "powershell.exe"
                cmd = [
                    powershell_exe,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-InputFormat",
                    "None",
                    "-WindowStyle",
                    "Hidden",
                    "-File",
                    str(script_path),
                    "-JobPath",
                    str(job_file),
                ]

            log_fp.write(f"[{start_ts}] Helper command: {cmd}\n")
            log_fp.flush()

            subprocess.Popen(
                cmd,
                cwd=str(temp_root),
                stdin=subprocess.DEVNULL,
                stdout=log_fp,
                stderr=subprocess.STDOUT,
                creationflags=creation_flags,
                close_fds=True,
            )
        else:
            script_path = temp_root / f"apply_ccr_update_{run_id}.sh"
            script_path.write_text(_build_posix_shell_script(), encoding="utf-8", newline="\n")
            current_mode = script_path.stat().st_mode
            script_path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            cmd = ["/bin/bash", str(script_path), str(job_file)]
            log_fp.write(f"[{start_ts}] Helper command: {cmd}\n")
            log_fp.flush()

            subprocess.Popen(
                cmd,
                cwd=str(temp_root),
                stdin=subprocess.DEVNULL,
                stdout=log_fp,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
    finally:
        # بستن فوری هندل فایل لاگ در فرآیند والد پس از پرتاب فرآیند فرزند
        try:
            log_fp.close()
        except Exception:
            pass

    logger.info(
        "Detached updater launched (%s) for target version %s. Log: %s",
        script_path.name,
        target_version,
        log_file,
    )


# ===================================================================
# ۹. خواندن و مصرف گزارش نتیجه پس از راه‌اندازی مجدد (`consume_update_result`)
# ===================================================================

def consume_update_result(app_root: Path) -> Optional[Dict[str, Any]]:
    """
    خواندن فایل موقت `update_result.json` در استارتاپ برنامه جدید،
    حذف فوری آن فایل پس از خواندن و بازگرداندن دیکشنری نتیجه.
    """
    result_path = Path(app_root).resolve() / UPDATE_RESULT_FILENAME
    if not result_path.is_file():
        return None

    parsed: Optional[Dict[str, Any]] = None
    try:
        raw_text = result_path.read_text(encoding="utf-8-sig")
        data = json.loads(raw_text)
        if isinstance(data, dict):
            parsed = data
    except Exception as exc:
        logger.warning("Failed to parse %s: %s", result_path, exc)
    finally:
        try:
            result_path.unlink()
        except OSError:
            pass

    return parsed


__all__ = [
    "UPDATE_PACKAGE_TYPE",
    "UPDATE_MANIFEST_FILENAME",
    "UPDATE_RESULT_FILENAME",
    "UPDATER_LOG_FILENAME",
    "MAX_UPDATE_UNCOMPRESSED_BYTES",
    "MAX_UPDATE_FILE_COUNT",
    "DEFAULT_PROTECTED_UPDATE_PATHS",
    "UpdatePackageInfo",
    "get_app_root",
    "get_current_app_version",
    "get_protected_update_paths",
    "is_protected_path",
    "compare_versions",
    "inspect_update_zip",
    "create_user_data_backup",
    "stage_update_package",
    "resolve_restart_command",
    "launch_detached_updater",
    "consume_update_result",
]