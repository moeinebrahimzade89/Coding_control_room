"""
اسکریپت مستقل ایمپورت بانک سوالات از JSON به SQLite و خروجی پشتیبان معکوس
(مسیر: tools/import_questions_json.py)

مسئولیت‌ها (کاملاً مستقل از `ui/*`، `core/*` و `data/storage.py`):
۱. خواندن و پارس هوشمند فایل‌های JSON پوشه `resources/questions/` در هر سه ساختار رایج:
   - دیکشنری سطوح ۵ گانه (`levels` یا `tiers` یا کلیدهای مستقیم `novice..expert`)
   - دیکشنری دارای کلید `questions`
   - لیست تخت `[ {...}, {...} ]`
۲. اعتبارسنجی تک‌تک سوالات، ثبت دقیق خطاهای نحوی/منطقی (نام فایل، خط/ستون یا شناسه سوال)
   بدون کرش کردن کل فرآیند ایمپورت و بدون دست‌کاری یا حذف فایل‌های JSON مبدأ.
۳. پشتیبانی از سه حالت `upsert` (پیش‌فرض)، `insert-only` و `rebuild`، به‌علاوه `--dry-run`
   و `--export-json <dir>`.
۴. فشرده‌سازی خودکار فایل نهایی (`compact_questions_db`) و چاپ ماتریس پوشش ۱۰×۵ با نشانگر `[!]`
   برای سلول‌های کمتر از نصاب آزمون (`< 10` برای زبان‌ها و `< 5` برای مهارت‌ها).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

# افزودن خودکار ریشه پروژه به sys.path تا اسکریپت از هر دایرکتوری قابل اجرا باشد
_SCRIPT_PATH = Path(__file__).resolve()
_PROJECT_ROOT = _SCRIPT_PATH.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from data.question_db_store import (
    ALL_CATEGORIES,
    CATEGORY_DISPLAY_NAMES,
    CATEGORY_QUOTAS,
    VALID_LEVELS,
    compact_questions_db,
    export_db_to_json_dir,
    get_coverage_matrix,
    init_questions_db,
    normalize_category,
    normalize_level,
    open_readwrite_connection,
    resolve_questions_db_path,
    set_schema_meta,
    upsert_question,
    validate_question_record,
)


@dataclass
class ImportReport:
    """گزارش کامل نتیجه عملیات ایمپورت از پوشه JSON به SQLite."""

    source_dir: str
    db_path: str
    mode: str
    dry_run: bool = False
    files_processed: int = 0
    files_with_parse_errors: int = 0
    total_candidates: int = 0
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    invalid_questions: int = 0
    errors: List[str] = field(default_factory=list)
    coverage_matrix: Dict[str, Dict[str, int]] = field(default_factory=dict)

    @property
    def has_errors(self) -> bool:
        return self.files_with_parse_errors > 0 or self.invalid_questions > 0 or len(self.errors) > 0


def _configure_console_utf8() -> None:
    """تنظیم ایمن انکودینگ خروجی کنسول در ویندوز جهت نمایش صحیح حروف فارسی."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _extract_questions_from_parsed_json(
    parsed_data: Any,
    fallback_category: str,
) -> List[Dict[str, Any]]:
    """
    استخراج یکنواخت لیست رکوردهای سوال از هر سه قالب متداول فایل JSON:
    ۱. `{"category": "...", "levels": {"novice": [...], ...}}` یا `"tiers"` یا کلیدهای سطح در ریشه.
    ۲. `{"category": "...", "questions": [...]}`.
    ۳. `[ {...}, {...} ]`.
    """
    extracted: List[Dict[str, Any]] = []

    def _enrich(raw_q: Dict[str, Any], cat_hint: str, lvl_hint: str) -> Dict[str, Any]:
        item = dict(raw_q)
        if not item.get("category"):
            item["category"] = cat_hint
        if not (item.get("target_level") or item.get("level")) and lvl_hint:
            item["target_level"] = lvl_hint
        return item

    if isinstance(parsed_data, list):
        for entry in parsed_data:
            if isinstance(entry, dict):
                extracted.append(_enrich(entry, fallback_category, ""))
        return extracted

    if not isinstance(parsed_data, dict):
        return extracted

    # تشخیص دسته از فایل (با اولویت نام فایل اگر دسته درون فایل به اشتباه چیز دیگری نبود، ولی در حالت عادی کلید فایل)
    root_cat = normalize_category(parsed_data.get("category") or fallback_category)
    if root_cat not in ALL_CATEGORIES:
        root_cat = fallback_category

    # اگر نام فایل به یکی از ۱۰ دسته استاندارد اشاره دارد ولی فیلد category داخل فایل ناهماهنگ است،
    # برای جلوگیری از آلوده شدن دسته دیگر، به نام فایل اعتماد نکنیم مگر آنکه با دسته فایل یکی باشد یا root_cat نامعتبر باشد.
    effective_cat = root_cat if root_cat in ALL_CATEGORIES else fallback_category

    # قالب ۱: وجود کلید levels یا tiers یا کلیدهای مستقیم novice..expert در ریشه
    levels_container: Optional[Dict[str, Any]] = None
    if isinstance(parsed_data.get("levels"), dict):
        levels_container = parsed_data["levels"]
    elif isinstance(parsed_data.get("tiers"), dict):
        levels_container = parsed_data["tiers"]
    elif any(lvl in parsed_data for lvl in VALID_LEVELS):
        levels_container = parsed_data

    if levels_container is not None:
        for raw_lvl_key, raw_list in levels_container.items():
            norm_lvl = normalize_level(raw_lvl_key, default="")
            if not norm_lvl or not isinstance(raw_list, list):
                continue
            for entry in raw_list:
                if isinstance(entry, dict):
                    extracted.append(_enrich(entry, effective_cat, norm_lvl))
        return extracted

    # قالب ۲: کلید questions در ریشه
    if isinstance(parsed_data.get("questions"), list):
        for entry in parsed_data["questions"]:
            if isinstance(entry, dict):
                extracted.append(_enrich(entry, effective_cat, ""))
        return extracted

    return extracted


def import_json_directory(
    source_dir: Path,
    db_path: Optional[Path] = None,
    *,
    mode: str = "upsert",
    dry_run: bool = False,
) -> ImportReport:
    """
    ایمپورت تمام فایل‌های `*.json` از `source_dir` به پایگاه داده SQLite (`db_path`):
    - فایل‌های JSON مبدأ هرگز تغییر یا حذف نمی‌شوند.
    - در حالت `rebuild`، تمام ردیف‌های قبلی در یک تراکنش اتمیک پاک و از نو درج می‌شوند.
    - در پایان حالت نوشتن، `compact_questions_db` اجرا می‌شود تا فایل `.db` تک‌فایل بماند.
    """
    src_path = Path(source_dir).expanduser().resolve()
    target_db = resolve_questions_db_path(db_path)
    clean_mode = str(mode or "upsert").strip().lower()
    if clean_mode not in ("upsert", "insert-only", "rebuild"):
        raise ValueError(f"حالت ایمپورت نامعتبر است: {clean_mode}")

    report = ImportReport(
        source_dir=str(src_path),
        db_path=str(target_db),
        mode=clean_mode,
        dry_run=bool(dry_run),
    )

    if not src_path.is_dir():
        report.errors.append(f"پوشه منبع فایل‌های JSON یافت نشد: {src_path}")
        return report

    json_files = sorted(p for p in src_path.glob("*.json") if p.is_file())
    if not json_files:
        report.errors.append(f"هیچ فایل JSON در پوشه {src_path} یافت نشد.")
        return report

    valid_records: List[Tuple[str, Dict[str, Any]]] = []
    dry_matrix: Dict[str, Dict[str, int]] = {
        cat: {lvl: 0 for lvl in VALID_LEVELS}
        for cat in ALL_CATEGORIES
    }

    for jf in json_files:
        report.files_processed += 1
        stem_cat = normalize_category(jf.stem)

        try:
            raw_text = jf.read_text(encoding="utf-8-sig")
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            report.files_with_parse_errors += 1
            report.errors.append(
                f"خطای نحوی JSON در فایل {jf.name} (خط {exc.lineno}، ستون {exc.colno}): {exc.msg}"
            )
            continue
        except OSError as exc:
            report.files_with_parse_errors += 1
            report.errors.append(f"خطای خواندن فایل {jf.name}: {exc}")
            continue

        candidates = _extract_questions_from_parsed_json(parsed, fallback_category=stem_cat)
        if not candidates:
            report.errors.append(f"فایل {jf.name} فاقد ساختار سوال معتبر بود (۰ سوال استخراج شد).")
            continue

        for idx, rec in enumerate(candidates, start=1):
            report.total_candidates += 1
            ok, err_msg = validate_question_record(rec)
            if not ok:
                report.invalid_questions += 1
                q_id = rec.get("id") or rec.get("question_uid") or f"#{idx}"
                report.errors.append(f"سوال نامعتبر در {jf.name} ({q_id}): {err_msg}")
                continue

            valid_records.append((jf.name, rec))
            c_norm = normalize_category(rec.get("category"))
            l_norm = normalize_level(rec.get("target_level") or rec.get("level"))
            if c_norm in dry_matrix and l_norm in dry_matrix[c_norm]:
                if rec.get("is_active", True):
                    dry_matrix[c_norm][l_norm] += 1

    if dry_run:
        report.inserted = len(valid_records)
        report.coverage_matrix = dry_matrix
        return report

    init_questions_db(target_db)
    upsert_mode = "insert-only" if clean_mode == "insert-only" else "upsert"

    with open_readwrite_connection(target_db) as conn:
        if clean_mode == "rebuild":
            conn.execute("DELETE FROM questions")

        for fname, rec in valid_records:
            try:
                outcome = upsert_question(rec, mode=upsert_mode, conn=conn)
                if outcome == "inserted":
                    report.inserted += 1
                elif outcome == "updated":
                    report.updated += 1
                else:
                    report.skipped += 1
            except Exception as exc:
                report.invalid_questions += 1
                q_id = rec.get("id") or rec.get("question_uid") or "?"
                report.errors.append(f"خطای درج سوال {q_id} از {fname}: {exc}")

        set_schema_meta(
            "last_imported_at",
            datetime.now().isoformat(timespec="seconds"),
            conn=conn,
        )

    compact_questions_db(target_db)
    report.coverage_matrix = get_coverage_matrix(target_db)
    return report


def format_coverage_table(matrix: Dict[str, Dict[str, int]]) -> str:
    """تولید جدول متنی خوانا از ماتریس پوشش ۱۰×۵ همراه با علامت `[!]` برای سلول‌های زیر نصاب."""
    header = f"{'Category':<14} | {'Quota':>5} | " + " | ".join(f"{lvl[:5]:>7}" for lvl in VALID_LEVELS)
    sep = "-" * len(header)
    lines = [header, sep]

    for cat in ALL_CATEGORIES:
        quota = CATEGORY_QUOTAS.get(cat, 10)
        row_cells: List[str] = []
        for lvl in VALID_LEVELS:
            cnt = int(matrix.get(cat, {}).get(lvl, 0))
            flag = "[!]" if cnt < quota else "   "
            row_cells.append(f"{cnt:>3} {flag}")
        disp = CATEGORY_DISPLAY_NAMES.get(cat, cat)
        lines.append(f"{disp:<14} | {quota:>5} | " + " | ".join(row_cells))

    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_questions_json.py",
        description="ایمپورت بانک سوالات JSON به پایگاه داده SQLite مستقل (resources/questions.db) و پشتیبان معکوس",
    )
    parser.add_argument(
        "--source",
        default=str(_PROJECT_ROOT / "resources" / "questions"),
        help="مسیر پوشه فایل‌های JSON سوالات (پیش‌فرض: resources/questions)",
    )
    parser.add_argument(
        "--db",
        default=str(resolve_questions_db_path()),
        help="مسیر فایل پایگاه داده SQLite (پیش‌فرض: resources/questions.db)",
    )
    parser.add_argument(
        "--mode",
        choices=("upsert", "insert-only", "rebuild"),
        default="upsert",
        help="نحوه درج سوالات: upsert (پیش‌فرض)، insert-only یا rebuild",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="اعتبارسنجی و نمایش گزارش بدون هیچ نوشتنی روی پایگاه داده",
    )
    parser.add_argument(
        "--export-json",
        default=None,
        help="مسیر پوشه مقصد جهت استخراج پشتیبان JSON از پایگاه داده SQLite",
    )
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    _configure_console_utf8()
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    db_path = Path(args.db).expanduser().resolve()

    # حالت معکوس: خروجی پشتیبان JSON از دیتابیس SQLite
    if args.export_json:
        try:
            exported_counts = export_db_to_json_dir(args.export_json, db_path=db_path)
            total = sum(exported_counts.values())
            print(f"✅ خروجی پشتیبان JSON با موفقیت ایجاد شد: {Path(args.export_json).resolve()}")
            print(f"   تعداد فایل‌های ساخته‌شده: {len(exported_counts)} | مجموع سوالات: {total}")
            for cat, cnt in sorted(exported_counts.items()):
                print(f"   - {cat}.json: {cnt} سوال")
            return 0
        except Exception as exc:
            print(f"❌ خطا در استخراج JSON: {exc}", file=sys.stderr)
            return 1

    # حالت اصلی: ایمپورت از پوشه JSON به SQLite
    report = import_json_directory(
        source_dir=Path(args.source),
        db_path=db_path,
        mode=args.mode,
        dry_run=bool(args.dry_run),
    )

    mode_banner = f"{report.mode} (DRY-RUN)" if report.dry_run else report.mode
    print("=" * 72)
    print(f"گزارش ایمپورت بانک سوالات CCR به SQLite | حالت: {mode_banner}")
    print(f"پوشه مبدأ: {report.source_dir}")
    print(f"دیتابیس مقصد: {report.db_path}")
    print("-" * 72)
    print(
        f"فایل‌های بررسی‌شده: {report.files_processed} | "
        f"فایل‌های خطادار: {report.files_with_parse_errors} | "
        f"کل سوالات خوانده‌شده: {report.total_candidates}"
    )
    print(
        f"درج‌شده (inserted): {report.inserted} | "
        f"به‌روزشده (updated): {report.updated} | "
        f"ردشده (skipped): {report.skipped} | "
        f"نامعتبر (errors): {report.invalid_questions}"
    )
    print("-" * 72)
    print("ماتریس پوشش سوالات فعال (۱۰ دسته × ۵ سطح) — علامت [!] یعنی کمتر از نصاب آزمون:")
    print(format_coverage_table(report.coverage_matrix))

    if report.errors:
        print("-" * 72)
        print(f"⚠️ جزئیات خطاها ({len(report.errors)} مورد):")
        for err in report.errors:
            print(f"  - {err}")

    print("=" * 72)
    return 1 if report.has_errors else 0


__all__ = [
    "ImportReport",
    "import_json_directory",
    "format_coverage_table",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())