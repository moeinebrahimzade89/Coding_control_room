"""
لایه هسته و منطق برنامه (Core Layer) - معماری لایه‌بندی شده (مسیر: core/updater.py)

موتور به‌روزرسانی آفلاین برنامه «اتاق فرمان برنامه‌نویسی (CCR)» از طریق بسته `.zip`
با معماری Staging + اسکریپت کمکی جداشده (Detached Updater) و بازگشت خودکار (Rollback).

ویژگی‌های معماری و امنیتی:
۱. وابستگی صرفاً به کتابخانه استاندارد پایتون (بدون نیاز به هیچ کتابخانه خارجی جدید).
۲. سازگاری کامل با هر دو حالت اجرای سورس پایتون (`python.exe` / `pythonw.exe`) و نسخه بسته‌بندی‌شده (`PyInstaller`).
۳. دفاع چندلایه در برابر Zip Slip، Symlink Attack و Zip Bomb (سقف ۲۰۰ مگابایت و ۵۰۰۰ فایل + شمارش واقعی بایت‌ها).
۴. تفکیک هوشمند بسته آپدیت برنامه (`update_manifest.json` با `package_type == "ccr_app_update"`) از بسته افزونه (`manifest.json`).
۵. حفاظت قطعی از ۱۰۰٪ داده‌های کاربر (دیتابیس SQLite، تاریخچه پیام‌ها، حافظه میان‌چتی، کارنامه آزمون،
   تنظیمات، کلیدهای API و پوشه افزونه‌های نصب‌شده) هم در مرحله پاک‌سازی Staging و هم در اسکریپت جایگزینی.
۶. پشتیبانی کامل از مسیرهای حاوی حروف فارسی و فاصله از طریق فایل پیکربندی UTF-8 (`update_job.json`)
   و اسکریپت PowerShell با انکودینگ UTF-8 BOM در ویندوز (و اسکریپت `.sh` در لینوکس/مک).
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

def resolve_restart_command(app_root: Path) -> List[str]:
    """
    تعیین دقیق دستور راه‌اندازی مجدد برنامه پس از پایان جایگزینی فایل‌ها:
    - در حالت فایل اجرایی بسته‌بندی‌شده (`PyInstaller`): `[sys.executable]`
    - در حالت اجرای سورس پایتون: `[sys.executable, str(app_root / "main.py")]`
      (با حفظ `pythonw.exe` روی ویندوز جهت جلوگیری از باز شدن پنجره کنسول سیاه).
    """
    root_path = Path(app_root).resolve()
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve())]

    main_script = root_path / "main.py"
    return [sys.executable, str(main_script)]


# ===================================================================
# ۸. تولید و پرتاب اسکریپت کمکی جداشده (`launch_detached_updater`)
# ===================================================================

def _build_windows_powershell_script() -> str:
    """
    تولید اسکریپت مستقل PowerShell (`apply_ccr_update.ps1`) با پشتیبانی ۱۰۰٪ از مسیرهای یونیکد/فارسی،
    خواندن `update_job.json` با `ConvertFrom-Json`، انتظار برای بسته شدن PID، اسنپ‌شات کد فعلی،
    جایگزینی ایمن با استثنا کردن قطعی مسیرهای کاربر، Rollback خودکار در صورت خطای I/O،
    نوشتن `update_result.json`، پاک‌سازی فایل‌های موقت و راه‌اندازی مجدد برنامه.
    """
    return r'''param(
    [Parameter(Mandatory=$true)]
    [string]$JobPath
)

$ErrorActionPreference = "Stop"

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

function Copy-UnprotectedTree {
    param(
        [string]$SourceRoot,
        [string]$DestRoot,
        [string[]]$ProtectedPatterns,
        [bool]$SkipPyCache = $false
    )
    if (-not (Test-Path -LiteralPath $SourceRoot)) { return }

    $queue = New-Object System.Collections.Generic.Queue[string]
    $queue.Enqueue($SourceRoot)

    while ($queue.Count -gt 0) {
        $currDir = $queue.Dequeue()
        $entries = Get-ChildItem -LiteralPath $currDir -Force -ErrorAction Stop

        foreach ($entry in $entries) {
            $rel = Get-RelativePathCompat -BaseDir $SourceRoot -FullPath $entry.FullName
            $relPosix = Normalize-RelPath $rel

            if ($relPosix -eq "update_result.json" -or $relPosix -eq "update_manifest.json") {
                continue
            }
            if ($SkipPyCache -and ($entry.Name -eq "__pycache__")) {
                continue
            }
            if (Test-IsProtectedPath -RelPath $relPosix -Patterns $ProtectedPatterns) {
                continue
            }

            $destPath = Join-Path $DestRoot $rel
            if ($entry.PSIsContainer) {
                if (-not (Test-Path -LiteralPath $destPath)) {
                    New-Item -ItemType Directory -Path $destPath -Force | Out-Null
                }
                $queue.Enqueue($entry.FullName)
            } else {
                $destParent = Split-Path -Path $destPath -Parent
                if ($destParent -and (-not (Test-Path -LiteralPath $destParent))) {
                    New-Item -ItemType Directory -Path $destParent -Force | Out-Null
                }
                Copy-Item -LiteralPath $entry.FullName -Destination $destPath -Force -ErrorAction Stop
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
}

function Format-CommandArg {
    param([string]$Arg)
    if ($null -eq $Arg) { return '""' }
    $escaped = $Arg -replace '(\\*)"', '$1$1\"'
    $escaped = $escaped -replace '(\\+)$', '$1$1'
    return '"' + $escaped + '"'
}

$job = $null
$stagingDir = ""
$rollbackDir = ""
$appRoot = ""

try {
    if (-not (Test-Path -LiteralPath $JobPath)) {
        exit 1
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

    # گام ۱: انتظار تا بسته شدن کامل PID فعلی برنامه (حداکثر ۳۰ ثانیه با بررسی هر ۳۰۰ میلی‌ثانیه)
    if ($targetPid -gt 0) {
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
    }
    # مکث کوتاه ۵۰۰ میلی‌ثانیه‌ای برای آزادسازی کامل قفل فایل‌ها توسط ویندوز
    Start-Sleep -Milliseconds 500

    # گام ۲: ساخت اسنپ‌شات موقت از کدهای فعلی (به‌جز مسیرهای محافظت‌شده) برای Rollback اضطراری
    if (Test-Path -LiteralPath $rollbackDir) {
        Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    New-Item -ItemType Directory -Path $rollbackDir -Force | Out-Null
    Copy-UnprotectedTree -SourceRoot $appRoot -DestRoot $rollbackDir -ProtectedPatterns $protectedPatterns -SkipPyCache $true

    # گام ۳ و ۴: جایگزینی فایل‌های نسخه جدید با محافظت قطعی و Rollback خودکار در صورت خطا
    try {
        Copy-UnprotectedTree -SourceRoot $stagingDir -DestRoot $appRoot -ProtectedPatterns $protectedPatterns -SkipPyCache $false
        # گام ۵ (موفقیت): ثبت نتیجه موفق در update_result.json
        Write-ResultJson -ResultFile $resultFile -Status "success" -FromVersion $fromVersion -ToVersion $toVersion -ErrorMessage ""
    } catch {
        $applyError = $_.Exception.Message
        $rollbackNote = ""
        try {
            Copy-UnprotectedTree -SourceRoot $rollbackDir -DestRoot $appRoot -ProtectedPatterns $protectedPatterns -SkipPyCache $false
        } catch {
            $rollbackNote = " | خطا در بازگردانی: " + $_.Exception.Message
        }
        Write-ResultJson -ResultFile $resultFile -Status "rolled_back" -FromVersion $fromVersion -ToVersion $toVersion -ErrorMessage ($applyError + $rollbackNote)
    }

    # گام ۶: پاک‌سازی پوشه‌های موقت و راه‌اندازی مجدد برنامه در WorkingDirectory اصلی
    if ($stagingDir -and (Test-Path -LiteralPath $stagingDir)) {
        Remove-Item -LiteralPath $stagingDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($rollbackDir -and (Test-Path -LiteralPath $rollbackDir)) {
        Remove-Item -LiteralPath $rollbackDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($JobPath -and (Test-Path -LiteralPath $JobPath)) {
        Remove-Item -LiteralPath $JobPath -Force -ErrorAction SilentlyContinue
    }

    if ($restartCmd.Count -gt 0) {
        $exePath = [string]$restartCmd[0]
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
    }
} catch {
    if ($appRoot -and (Test-Path -LiteralPath $appRoot)) {
        try {
            $fallbackResult = Join-Path $appRoot "update_result.json"
            Write-ResultJson -ResultFile $fallbackResult -Status "rolled_back" -FromVersion ([string]$job.from_version) -ToVersion ([string]$job.to_version) -ErrorMessage $_.Exception.Message
        } catch {}
    }
} finally {
    # خودحذف‌سازی فایل اسکریپت موقت
    try {
        $selfPath = $MyInvocation.MyCommand.Path
        if ($selfPath -and (Test-Path -LiteralPath $selfPath)) {
            Remove-Item -LiteralPath $selfPath -Force -ErrorAction SilentlyContinue
        }
    } catch {}
}
'''


def _build_posix_shell_script() -> str:
    """
    تولید اسکریپت مستقل POSIX (`apply_ccr_update.sh`) ویژه لینوکس و macOS با پشتیبانی از
    مسیرهای یونیکد/فارسی، Rollback خودکار و راه‌اندازی مجدد برنامه.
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
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

job_path = Path(sys.argv[1])
job = json.loads(job_path.read_text(encoding="utf-8"))

target_pid = int(job.get("pid", 0) or 0)
app_root = Path(job["app_root"]).resolve()
staging_dir = Path(job["staging_dir"]).resolve()
rollback_dir = Path(job["rollback_dir"]).resolve()
result_file = Path(job["result_file"]).resolve()
from_version = str(job.get("from_version", ""))
to_version = str(job.get("to_version", ""))
protected_patterns = list(job.get("protected_paths", []))
restart_cmd = list(job.get("restart_cmd", []))

def is_protected(rel_posix: str) -> bool:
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

def copy_unprotected_tree(src_root: Path, dst_root: Path, skip_pycache: bool = False) -> None:
    if not src_root.is_dir():
        return
    for current_dir, dirnames, filenames in os.walk(src_root):
        curr = Path(current_dir)
        kept_dirs = []
        for d in dirnames:
            if skip_pycache and d == "__pycache__":
                continue
            rel = (curr / d).relative_to(src_root).as_posix()
            if is_protected(rel):
                continue
            (dst_root / rel).mkdir(parents=True, exist_ok=True)
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for f in filenames:
            rel = (curr / f).relative_to(src_root).as_posix()
            if rel in ("update_result.json", "update_manifest.json"):
                continue
            if is_protected(rel):
                continue
            target = dst_root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(curr / f, target)

def write_result(status: str, err: str = "") -> None:
    payload = {
        "status": status,
        "from_version": from_version,
        "to_version": to_version,
        "error": err,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }
    result_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

# ۱. انتظار تا بسته شدن کامل PID فعلی (حداکثر ۳۰ ثانیه با بازه ۳۰۰ میلی‌ثانیه)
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

time.sleep(0.5)

# ۲. اسنپ‌شات کدهای فعلی برای Rollback اضطراری
if rollback_dir.exists():
    shutil.rmtree(rollback_dir, ignore_errors=True)
rollback_dir.mkdir(parents=True, exist_ok=True)

try:
    copy_unprotected_tree(app_root, rollback_dir, skip_pycache=True)
    # ۳. جایگزینی فایل‌های جدید با حفظ مسیرهای محافظت‌شده
    copy_unprotected_tree(staging_dir, app_root, skip_pycache=False)
    write_result("success", "")
except Exception as apply_exc:
    rb_note = ""
    try:
        copy_unprotected_tree(rollback_dir, app_root, skip_pycache=False)
    except Exception as rb_exc:
        rb_note = f" | خطا در بازگردانی: {rb_exc}"
    write_result("rolled_back", f"{apply_exc}{rb_note}")
finally:
    shutil.rmtree(staging_dir, ignore_errors=True)
    shutil.rmtree(rollback_dir, ignore_errors=True)
    try:
        job_path.unlink()
    except OSError:
        pass

if restart_cmd:
    subprocess.Popen(
        restart_cmd,
        cwd=str(app_root),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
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
    تولید فایل پیکربندی UTF-8 (`update_job.json`) و اجرای اسکریپت کمکی جداشده در `%TEMP%`:
    - در ویندوز: تولید `apply_ccr_update.ps1` با انکودینگ UTF-8 with BOM و اجرا با PowerShell مخفی
      با پرچم‌های `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW`.
    - در لینوکس/مک: تولید `apply_ccr_update.sh` (دارای مجوز اجرا) و پرتاب در نشست مستقل (`start_new_session=True`).
    """
    root_path = Path(app_root).resolve()
    staging_path = Path(staging_dir).resolve()
    if not staging_path.is_dir():
        raise ValueError("پوشه موقت به‌روزرسانی (Staging) یافت نشد.")

    temp_root = Path(tempfile.gettempdir()).resolve()
    run_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}"

    job_file = temp_root / f"ccr_update_job_{run_id}.json"
    rollback_dir = temp_root / f"ccr_rollback_{run_id}"
    result_file = root_path / UPDATE_RESULT_FILENAME

    job_payload: Dict[str, Any] = {
        "pid": os.getpid(),
        "app_root": str(root_path),
        "staging_dir": str(staging_path),
        "rollback_dir": str(rollback_dir),
        "result_file": str(result_file),
        "from_version": str(prev_version or get_current_app_version()),
        "to_version": str(target_version or ""),
        "protected_paths": list(get_protected_update_paths()),
        "restart_cmd": resolve_restart_command(root_path),
    }

    # ذخیره update_job.json با UTF-8 جهت پشتیبانی کامل از مسیرهای فارسی و فاصله‌دار
    job_file.write_text(
        json.dumps(job_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    is_windows = platform.system().lower().startswith("win") or sys.platform == "win32"

    if is_windows:
        script_path = temp_root / f"apply_ccr_update_{run_id}.ps1"
        # انکودینگ UTF-8 with BOM برای تفسیر قطعی رشته‌های فارسی در PowerShell ویندوز
        script_path.write_text(_build_windows_powershell_script(), encoding="utf-8-sig")

        powershell_exe = shutil.which("powershell.exe") or shutil.which("powershell") or "powershell.exe"
        cmd = [
            powershell_exe,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script_path),
            "-JobPath",
            str(job_file),
        ]

        creation_flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )

        subprocess.Popen(
            cmd,
            cwd=str(temp_root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
            close_fds=True,
        )
    else:
        script_path = temp_root / f"apply_ccr_update_{run_id}.sh"
        script_path.write_text(_build_posix_shell_script(), encoding="utf-8", newline="\n")
        current_mode = script_path.stat().st_mode
        script_path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        subprocess.Popen(
            ["/bin/bash", str(script_path), str(job_file)],
            cwd=str(temp_root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )

    logger.info("Detached updater launched (%s) for target version %s.", script_path.name, target_version)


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