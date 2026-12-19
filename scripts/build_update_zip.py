"""
اسکریپت خط فرمان ساخت بسته به‌روزرسانی آفلاین CCR (مسیر: scripts/build_update_zip.py)

مسئولیت‌ها:
۱. تولید خودکار و معتبر `update_manifest.json` در ریشه آرشیو `.zip` با ساختار استاندارد
   (`package_type: "ccr_app_update"`, `version`, `release_date`, `min_supported_version`, `changelog`).
۲. بسته‌بندی تمام فایل‌های اجرایی و منابع پروژه (از جمله پایگاه داده محتوایی `resources/questions.db`)
   با حذف قطعی مسیرهای حساس کاربر و ابزارهای توسعه (`data/*.db*`، `data/*.sqlite*`، `data/plugins/`،
   `tools/`، `scripts/`، `backups/`، `.git/`، `__pycache__/`، `*.pyc`، `*.zip`، `venv/`، `.venv/`،
   `.env`، `dist/`، `build/`، `code_parts/` و فایل‌های موقت توسعه/ممیزی).
۳. جلوگیری از افزودن لینک‌های نمادین (Symlink) و بررسی سقف تعداد فایل‌ها و حجم غیرفشرده.
۴. راستی‌آزمایی خودکار بسته ساخته‌شده با `core.updater.inspect_update_zip` برای اطمینان ۱۰۰٪
   از سازگاری کامل آن با پنل به‌روزرسانی CCR پیش از انتشار.

نمونه اجرا:
    python scripts/build_update_zip.py --version 2.1.0 --notes "افزودن قابلیت به‌روزرسانی آفلاین" "بهبود سرعت رابط کاربری"
    python scripts/build_update_zip.py --version 2.1.0 --min-version 2.0.0 --notes-file release_notes.txt --output dist/ccr_2.1.0.zip
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import sys
import tempfile
import zipfile
from datetime import date
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

# افزودن ریشه پروژه به sys.path برای دسترسی مستقیم به core.updater هنگام اجرا از هر دایرکتوری
SCRIPT_PATH = Path(__file__).resolve()
DEFAULT_PROJECT_ROOT = SCRIPT_PATH.parent.parent
if str(DEFAULT_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(DEFAULT_PROJECT_ROOT))

try:
    from core.updater import (
        DEFAULT_PROTECTED_UPDATE_PATHS,
        MAX_UPDATE_FILE_COUNT,
        MAX_UPDATE_UNCOMPRESSED_BYTES,
        UPDATE_MANIFEST_FILENAME,
        UPDATE_PACKAGE_TYPE,
        UPDATE_RESULT_FILENAME,
        get_current_app_version,
        get_protected_update_paths,
        inspect_update_zip,
        is_protected_path,
    )
    _HAS_UPDATER = True
except Exception:
    _HAS_UPDATER = False
    UPDATE_PACKAGE_TYPE = "ccr_app_update"
    UPDATE_MANIFEST_FILENAME = "update_manifest.json"
    UPDATE_RESULT_FILENAME = "update_result.json"
    MAX_UPDATE_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
    MAX_UPDATE_FILE_COUNT = 5000
    DEFAULT_PROTECTED_UPDATE_PATHS = (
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


# ===================================================================
# ۱. الگوهای قطعی حذف فایل‌ها و پوشه‌های ممنوعه از بسته آپدیت
# ===================================================================

# پوشه‌هایی که در هر عمقی از پروژه باید به‌طور کامل از بسته حذف شوند
EXCLUDED_DIR_NAMES: Tuple[str, ...] = (
    "__pycache__",
    ".git",
    ".svn",
    ".hg",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "venv",
    ".venv",
    "env",
    "dist",
    "build",
    "backups",
    "node_modules",
    ".eggs",
    "code_parts",
    "tools",
    "scripts",
)

# الگوهای نام فایل‌هایی که در هر عمقی باید حذف شوند
EXCLUDED_FILE_PATTERNS: Tuple[str, ...] = (
    "*.pyc",
    "*.pyo",
    "*.pyd",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite",
    "*.sqlite3",
    "*.log",
    "*.tmp",
    "*.bak",
    "*.backup",
    "*.zip",
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
)

# مسیرهای نسبی محتوایی مجاز که باید علی‌رغم الگوهای کلی نام فایل (مانند *.db) در بسته انتشار قرار گیرند
# (دیتابیس کاربر data/chat_history.db همچنان ۱۰۰٪ محافظت‌شده و حذف‌شده باقی می‌ماند)
INCLUDED_EXPLICIT_RELATIVE_PATHS: Tuple[str, ...] = (
    "resources/questions.db",
)

# مسیرهای نسبی مشخص (نسبت به ریشه پروژه) که نباید وارد بسته شوند
EXCLUDED_RELATIVE_PATHS: Tuple[str, ...] = (
    ".env",
    ".env.*",
    "data/plugins",
    "data/plugins/*",
    "backups",
    "backups/*",
    "dist",
    "dist/*",
    "build",
    "build/*",
    "venv",
    "venv/*",
    ".venv",
    ".venv/*",
    ".git",
    ".git/*",
    "code_parts",
    "code_parts/*",
    "scripts",
    "scripts/*",
    "tools",
    "tools/*",
    "resources/questions",
    "resources/questions/*",
    "project_structure.txt",
    "full_project_code.txt",
    "export_project_code.py",
    "export_for_ai.py",
    "check_health.py",
    "project_stats.py",
    "verify_hotfix_4bugs.py",
    "split_export.py",
    "ccr_master_audit_and_fix_blueprint.md",
    "step_*_technical_spec.md",
    "*_spec.md",
    "*_blueprint.md",
    "*_audit_report.md",
    "fix_*.md",
    "update_restart_diagnosis.md",
    "assessment_constraints_spec.md",
    "chat_history.json",
    "chat_history.json.backup",
    "resources/_chat_view_runtime.html",
    "resources/_assessment_results_runtime.html",
    UPDATE_MANIFEST_FILENAME,
    UPDATE_RESULT_FILENAME,
)


# ===================================================================
# ۲. توابع کمکی فیلتر مسیر، فرمت حجم و اعتبارسنجی
# ===================================================================

def _configure_console_utf8() -> None:
    """تنظیم ایمن انکودینگ خروجی کنسول روی ویندوز برای نمایش درست پیام‌های فارسی."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _format_size(num_bytes: int) -> str:
    """تبدیل حجم بایتی به رشته خوانا."""
    size = max(0, int(num_bytes))
    if size < 1024:
        return f"{size} B"
    kb = size / 1024.0
    if kb < 1024.0:
        return f"{kb:.1f} KB"
    mb = kb / 1024.0
    return f"{mb:.2f} MB"


def _matches_any_pattern(rel_posix: str, patterns: Sequence[str]) -> bool:
    """بررسی انطباق مسیر نسبی (فایل یا پوشه) با لیست الگوها (Case-Insensitive)."""
    norm = rel_posix.replace("\\", "/").strip("/")
    if not norm:
        return False
    norm_low = norm.lower()

    for raw_pat in patterns:
        pat = str(raw_pat or "").replace("\\", "/").strip("/").lower()
        if not pat:
            continue
        if fnmatch.fnmatchcase(norm_low, pat):
            return True
        base_dir = pat[:-2] if pat.endswith("/*") else pat
        if base_dir and "*" not in base_dir and "?" not in base_dir:
            if norm_low == base_dir or norm_low.startswith(base_dir + "/"):
                return True
    return False


def should_exclude_path(
    rel_posix: str,
    is_dir: bool,
    protected_patterns: Sequence[str],
    extra_excludes: Sequence[str] = (),
) -> bool:
    """
    بررسی جامع اینکه آیا یک فایل یا پوشه باید از بسته خروجی `.zip` حذف شود یا خیر.
    """
    norm = rel_posix.replace("\\", "/").strip("/")
    if not norm:
        return True

    parts = norm.split("/")
    leaf = parts[-1]
    leaf_low = leaf.lower()

    # ۱. بررسی نام پوشه‌های ممنوعه در هر سطحی از مسیر
    excluded_dir_set = {d.lower() for d in EXCLUDED_DIR_NAMES}
    dir_parts_to_check = parts if is_dir else parts[:-1]
    for seg in dir_parts_to_check:
        seg_low = seg.lower()
        if seg_low in excluded_dir_set or seg_low.endswith(".egg-info"):
            return True

    # ۲. بررسی الگوهای نام فایل‌های ممنوعه (مانند *.pyc، *.db و *.zip)
    #    با استثنای صریح برای پایگاه داده محتوایی بانک سوالات (resources/questions.db)
    norm_low = norm.lower()
    explicitly_allowed_file = (
        not is_dir
        and norm_low in {p.replace("\\", "/").strip("/").lower() for p in INCLUDED_EXPLICIT_RELATIVE_PATHS}
    )
    if not is_dir and not explicitly_allowed_file:
        for pat in EXCLUDED_FILE_PATTERNS:
            if fnmatch.fnmatchcase(leaf_low, pat.lower()):
                return True

    # ۳. بررسی مسیرهای نسبی ممنوعه و مسیرهای محافظت‌شده CCR
    if _matches_any_pattern(norm, EXCLUDED_RELATIVE_PATHS):
        return True

    if _HAS_UPDATER:
        if is_protected_path(norm, protected_patterns):
            return True
    elif _matches_any_pattern(norm, protected_patterns):
        return True

    # ۴. بررسی الگوهای حذفی اضافی ارسال‌شده از خط فرمان
    if extra_excludes and _matches_any_pattern(norm, extra_excludes):
        return True

    return False


def collect_project_files(
    source_root: Path,
    output_zip_path: Path,
    extra_excludes: Sequence[str] = (),
) -> Tuple[List[Tuple[Path, str, int]], int]:
    """
    پویش ایمن ریشه پروژه و جمع‌آوری فهرست فایل‌های مجاز برای قرارگیری در بسته آپدیت:
    - لینک‌های نمادین (Symlink) به‌طور کامل نادیده گرفته می‌شوند.
    - فایل `.zip` خروجی (در صورتی که داخل ریشه پروژه ساخته شود) به‌طور خودکار مستثنا می‌گردد.
    خروجی: `(list_of_(abs_path, rel_posix, file_size), total_uncompressed_bytes)`
    """
    root_resolved = source_root.resolve()
    out_resolved = output_zip_path.resolve()
    protected_patterns = (
        get_protected_update_paths() if _HAS_UPDATER else DEFAULT_PROTECTED_UPDATE_PATHS
    )

    collected: List[Tuple[Path, str, int]] = []
    total_bytes = 0

    for current_dir, dirnames, filenames in os.walk(root_resolved, followlinks=False):
        curr_path = Path(current_dir)

        # هرس پوشه‌های ممنوعه و Symlinkها پیش از ورود به آن‌ها برای سرعت بالا
        kept_dirs: List[str] = []
        for dname in sorted(dirnames):
            dpath = curr_path / dname
            if dpath.is_symlink():
                continue
            rel_dir = dpath.relative_to(root_resolved).as_posix()
            if should_exclude_path(rel_dir, True, protected_patterns, extra_excludes):
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = curr_path / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            if fpath.resolve() == out_resolved:
                continue

            rel_file = fpath.relative_to(root_resolved).as_posix()
            if should_exclude_path(rel_file, False, protected_patterns, extra_excludes):
                continue

            fsize = fpath.stat().st_size
            collected.append((fpath, rel_file, fsize))
            total_bytes += fsize

    return collected, total_bytes


def collect_update_files(
    source_root: Optional[Path] = None,
    output_zip_path: Optional[Path] = None,
    extra_excludes: Sequence[str] = (),
) -> List[Tuple[Path, str]]:
    """واسط کوتاه و خوانا برای جمع‌آوری `(abs_path, rel_posix)` فایل‌های مجاز بسته به‌روزرسانی."""
    root = Path(source_root).resolve() if source_root is not None else DEFAULT_PROJECT_ROOT.resolve()
    out_zip = (
        Path(output_zip_path).resolve()
        if output_zip_path is not None
        else (root / "dist" / "__update_filter_check__.zip")
    )
    files, _ = collect_project_files(
        source_root=root,
        output_zip_path=out_zip,
        extra_excludes=extra_excludes,
    )
    return [(abs_path, rel_posix) for abs_path, rel_posix, _ in files]


# ===================================================================
# ۳. ساخت مانیفست و ایجاد اتمی فایل `.zip` به‌روزرسانی
# ===================================================================

def build_update_manifest(
    version: str,
    changelog: Sequence[str],
    release_date: Optional[str] = None,
    min_supported_version: str = "",
) -> dict:
    """ساخت دیکشنری استاندارد `update_manifest.json` مطابق قرارداد `core/updater.py`."""
    clean_version = str(version or "").strip()
    if not clean_version:
        raise ValueError("شماره نسخه (--version) نمی‌تواند خالی باشد.")

    clean_date = str(release_date or date.today().isoformat()).strip()
    clean_min_ver = str(min_supported_version or "").strip()
    clean_notes = [str(n).strip() for n in (changelog or []) if str(n).strip()]

    manifest = {
        "package_type": UPDATE_PACKAGE_TYPE,
        "version": clean_version,
        "release_date": clean_date,
        "min_supported_version": clean_min_ver,
        "changelog": clean_notes,
    }
    return manifest


def create_update_zip(
    source_root: Path,
    output_zip: Path,
    version: str,
    changelog: Sequence[str],
    release_date: Optional[str] = None,
    min_supported_version: str = "",
    extra_excludes: Sequence[str] = (),
    dry_run: bool = False,
) -> dict:
    """
    جمع‌آوری فایل‌های مجاز پروژه، تولید `update_manifest.json` در ریشه آرشیو،
    نوشتن اتمی بسته `.zip` و راستی‌آزمایی نهایی آن با `inspect_update_zip`.
    """
    src_path = Path(source_root).resolve()
    if not src_path.is_dir():
        raise FileNotFoundError(f"پوشه منبع پروژه یافت نشد: {src_path}")

    out_path = Path(output_zip).resolve()
    manifest = build_update_manifest(
        version=version,
        changelog=changelog,
        release_date=release_date,
        min_supported_version=min_supported_version,
    )
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")

    files, total_bytes = collect_project_files(
        source_root=src_path,
        output_zip_path=out_path,
        extra_excludes=extra_excludes,
    )
    total_file_count = len(files) + 1  # +1 برای update_manifest.json
    total_uncompressed = total_bytes + len(manifest_bytes)

    if len(files) == 0:
        raise ValueError("هیچ فایل معتبری برای بسته‌بندی در مسیر پروژه یافت نشد.")

    if total_file_count > MAX_UPDATE_FILE_COUNT:
        raise ValueError(
            f"تعداد فایل‌های بسته ({total_file_count}) از سقف مجاز ({MAX_UPDATE_FILE_COUNT}) بیشتر است."
        )

    if total_uncompressed > MAX_UPDATE_UNCOMPRESSED_BYTES:
        raise ValueError(
            f"حجم کل غیرفشرده بسته ({_format_size(total_uncompressed)}) از سقف مجاز "
            f"({_format_size(MAX_UPDATE_UNCOMPRESSED_BYTES)}) بیشتر است."
        )

    summary = {
        "output_path": str(out_path),
        "version": manifest["version"],
        "release_date": manifest["release_date"],
        "min_supported_version": manifest["min_supported_version"],
        "changelog_count": len(manifest["changelog"]),
        "file_count": total_file_count,
        "uncompressed_bytes": total_uncompressed,
        "compressed_bytes": 0,
        "verified": False,
        "sample_files": [rel for _, rel, _ in files[:15]],
    }

    if dry_run:
        return summary

    out_path.parent.mkdir(parents=True, exist_ok=True)

    # نوشتن اتمی در فایل موقت در همان پوشه مقصد تا در صورت بروز خطا فایل ناقص باقی نماند
    fd, tmp_name = tempfile.mkstemp(prefix=".ccr_build_", suffix=".zip", dir=str(out_path.parent))
    os.close(fd)
    tmp_zip = Path(tmp_name)

    try:
        with zipfile.ZipFile(
            tmp_zip,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
        ) as zf:
            # ۱. درج update_manifest.json دقیقاً در ریشه آرشیو
            zf.writestr(UPDATE_MANIFEST_FILENAME, manifest_bytes)

            # ۲. افزودن فایل‌های پروژه با مسیرهای استاندارد POSIX در ریشه آرشیو
            for abs_file, rel_posix, _ in files:
                zf.write(abs_file, arcname=rel_posix)

        # جایگزینی اتمی فایل مقصد
        os.replace(str(tmp_zip), str(out_path))
    except Exception:
        try:
            if tmp_zip.exists():
                tmp_zip.unlink()
        except OSError:
            pass
        raise

    summary["compressed_bytes"] = out_path.stat().st_size

    # راستی‌آزمایی نهایی با خود موتور core.updater.inspect_update_zip
    if _HAS_UPDATER:
        # استفاده از min_supported_version (در صورت وجود) یا نسخه فعلی جهت اطمینان از سلامت کامل بسته
        check_base_ver = manifest["min_supported_version"] or get_current_app_version()
        inspect_update_zip(str(out_path), check_base_ver)
        summary["verified"] = True

    return summary


# ===================================================================
# ۴. رابط خط فرمان (CLI)
# ===================================================================

def _load_notes_from_file(notes_file: Optional[str]) -> List[str]:
    if not notes_file:
        return []
    path_obj = Path(notes_file)
    if not path_obj.is_file():
        raise FileNotFoundError(f"فایل یادداشت‌های انتشار یافت نشد: {path_obj}")
    lines = path_obj.read_text(encoding="utf-8-sig").splitlines()
    return [ln.strip().lstrip("-•* ").strip() for ln in lines if ln.strip()]


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="build_update_zip.py",
        description="ساخت تمیز و استاندارد بسته به‌روزرسانی آفلاین (.zip) برای نرم‌افزار CCR",
    )
    parser.add_argument(
        "--version",
        "-v",
        required=True,
        help="شماره نسخه جدید بسته به‌روزرسانی (مثلاً: 2.1.0)",
    )
    parser.add_argument(
        "--notes",
        "-n",
        nargs="+",
        default=[],
        help="فهرست تغییرات این نسخه (می‌توانید چند رشته پشت سر هم وارد کنید)",
    )
    parser.add_argument(
        "--notes-file",
        default=None,
        help="مسیر فایل متنی UTF-8 حاوی فهرست تغییرات (هر خط یک مورد)",
    )
    parser.add_argument(
        "--min-version",
        default="",
        help="حداقل نسخه پشتیبانی‌شده برای ارتقا (اختیاری؛ مثلاً: 2.0.0)",
    )
    parser.add_argument(
        "--release-date",
        default=date.today().isoformat(),
        help="تاریخ انتشار در قالب YYYY-MM-DD (پیش‌فرض: تاریخ امروز)",
    )
    parser.add_argument(
        "--source",
        default=str(DEFAULT_PROJECT_ROOT),
        help="مسیر پوشه ریشه سورس پروژه (پیش‌فرض: ریشه پروژه فعلی)",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="مسیر فایل خروجی .zip (پیش‌فرض: dist/ccr_update_v<version>.zip)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="الگوی مسیر اضافی برای حذف از بسته (قابل تکرار)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="نمایش خلاصه فایل‌های انتخاب‌شده بدون ساخت فایل .zip",
    )
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    _configure_console_utf8()
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        source_root = Path(args.source).resolve()
        clean_version = str(args.version).strip()
        safe_ver_slug = "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in clean_version)

        output_zip = (
            Path(args.output).resolve()
            if args.output
            else (source_root / "dist" / f"ccr_update_v{safe_ver_slug}.zip")
        )

        combined_notes: List[str] = []
        combined_notes.extend(_load_notes_from_file(args.notes_file))
        combined_notes.extend(str(item).strip() for item in (args.notes or []) if str(item).strip())
        if not combined_notes:
            combined_notes = [f"به‌روزرسانی برنامه CCR به نسخه {clean_version}"]

        result = create_update_zip(
            source_root=source_root,
            output_zip=output_zip,
            version=clean_version,
            changelog=combined_notes,
            release_date=args.release_date,
            min_supported_version=args.min_version,
            extra_excludes=args.exclude,
            dry_run=args.dry_run,
        )

        if args.dry_run:
            print("=== حالت آزمایشی (Dry Run) — فایلی ساخته نشد ===")
            print(f"نسخه هدف: {result['version']} | تاریخ انتشار: {result['release_date']}")
            print(f"تعداد فایل‌ها (با مانیفست): {result['file_count']:,}")
            print(f"حجم غیرفشرده: {_format_size(result['uncompressed_bytes'])}")
            print("نمونه فایل‌های شامل‌شده:")
            for sample in result["sample_files"]:
                print(f"  - {sample}")
            return 0

        print("✅ بسته به‌روزرسانی CCR با موفقیت ساخته شد!")
        print(f"   مسیر فایل:       {result['output_path']}")
        print(f"   نسخه بسته:       v{result['version']} (انتشار: {result['release_date']})")
        if result["min_supported_version"]:
            print(f"   حداقل نسخه مجاز: v{result['min_supported_version']}")
        print(f"   تعداد فایل‌ها:   {result['file_count']:,}")
        print(
            f"   حجم:             {_format_size(result['compressed_bytes'])} فشرده "
            f"({_format_size(result['uncompressed_bytes'])} غیرفشرده)"
        )
        if result["verified"]:
            print("   راستی‌آزمایی:    تایید کامل توسط core.updater.inspect_update_zip ✔")
        return 0

    except Exception as exc:
        print(f"❌ خطا در ساخت بسته به‌روزرسانی: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())