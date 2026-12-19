"""
لایه ابزارهای کمکی (Utils Layer) - معماری لایه‌بندی شده (مسیر: utils/icon_converter.py)

ماژول مستقل تبدیل فرمت آیکون برنامه از `.png` به `.ico` چندسایزه استاندارد ویندوز (PNG-in-ICO)
و بارگذاری ایمن شیء `QIcon` بدون نیاز به هیچ کتابخانه خارجی (مانند Pillow).

این ماژول صرفاً از کتابخانه استاندارد پایتون (`struct`، `os`، `sys`، `pathlib`، `argparse`)
و کلاس‌های موجود در `PySide6` (`QImage`، `QPainter`، `QIcon`، `QBuffer`، `QIODevice`، `Qt`)
استفاده می‌کند و به‌صورت مستقل از منطق شورتکات و رابط کاربری پنجره اصلی طراحی شده است.

مسئولیت‌ها:
۱. رزولوشن دقیق مسیر فایل‌های `resources/log/logo.png` و `resources/log/logo.ico` در هر دو حالت
   اجرای سورس پایتون و بسته اجرایی `PyInstaller` (`get_icon_paths`).
۲. تبدیل چندسایزه `logo.png` به `logo.ico` با کش هوشمند مبتنی بر زمان تغییر فایل (`mtime`)،
   مرکزچینی شفاف برای لوگوهای غیرمربعی و نوشتن اتمیک (`convert_png_to_ico`).
۳. پوشش ایمن بدون کرش جهت تضمین آمادگی فایل `.ico` هنگام استارتاپ (`ensure_app_ico`).
۴. بارگذاری `QIcon` رسمی برنامه با مسیر جایگزین خودکار (`load_app_icon`).
۵. پشتیبانی از اجرای مستقیم از خط فرمان (`python utils/icon_converter.py`) برای ساخت دستی `.ico`.
"""

from __future__ import annotations

import argparse
import logging
import os
import struct
import sys
from pathlib import Path
from typing import Optional, Sequence, Tuple, Union

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QImage, QPainter

logger = logging.getLogger("ccr.icon_converter")


# ===================================================================
# ۱. ثابت‌های پیش‌فرض مسیر آیکون و ابعاد استاندارد فریم‌های ICO ویندوز
# ===================================================================

# مسیرهای نسبی پیش‌فرض (در صورت تعریف در core/config.py از آنجا خوانده می‌شوند)
DEFAULT_APP_ICON_PNG_REL: str = os.path.join("resources", "logo", "logo.png")
DEFAULT_APP_ICON_ICO_REL: str = os.path.join("resources", "logo", "logo.ico")

# مجموعه سایزهای استاندارد ویندوز (از آیکون‌های کوچک تا نمایشگرهای HiDPI 256×256)
DEFAULT_ICO_SIZES: Tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)

# ثابت‌های باینری ساختار هدر استاندارد ICO ویندوز
_ICO_RESERVED: int = 0
_ICO_TYPE_ICON: int = 1
_ICO_COLOR_PLANES: int = 1
_ICO_BITS_PER_PIXEL: int = 32
_ICONDIR_HEADER_SIZE: int = 6
_ICONDIRENTRY_SIZE: int = 16


# ===================================================================
# ۲. رزولوشن مسیرهای فایل آیکون (سازگار با سورس پایتون و PyInstaller)
# ===================================================================

def _get_configured_icon_rel_paths() -> Tuple[str, str]:
    """
    خواندن مسیرهای نسبی `APP_ICON_PNG_REL` و `APP_ICON_ICO_REL` از `core/config.py`
    (یا `config.py` در ریشه پروژه) با بازگشت ایمن به مقادیر پیش‌فرض.
    """
    png_rel = ""
    ico_rel = ""

    for mod_name in ("core.config", "config"):
        try:
            mod = __import__(mod_name, fromlist=["APP_ICON_PNG_REL", "APP_ICON_ICO_REL"])
            cfg_png = str(getattr(mod, "APP_ICON_PNG_REL", "") or "").strip()
            cfg_ico = str(getattr(mod, "APP_ICON_ICO_REL", "") or "").strip()
            if cfg_png:
                png_rel = cfg_png
            if cfg_ico:
                ico_rel = cfg_ico
            if png_rel and ico_rel:
                break
        except Exception:
            continue

    return (
        png_rel or DEFAULT_APP_ICON_PNG_REL,
        ico_rel or DEFAULT_APP_ICON_ICO_REL,
    )


def get_icon_paths(project_root: Union[Path, str]) -> Tuple[Path, Path]:
    """
    محاسبه مسیرهای مطلق `(png_path, ico_path)` نسبت به `project_root`.

    رفتار در حالت بسته‌بندی‌شده (`PyInstaller` با `sys.frozen` و `sys._MEIPASS`):
    - برای فایل منبع `logo.png`: ابتدا کنار `project_root` (پوشه برنامه) بررسی می‌شود و
      در صورت نبود آن، از مسیر استخراج موقت `sys._MEIPASS` خوانده می‌شود.
    - برای فایل خروجی `logo.ico`: جهت ماندگاری مسیر شورتکات دسکتاپ ویندوز، همواره مسیر پایدار
      `project_root / APP_ICON_ICO_REL` ترجیح داده می‌شود؛ اما اگر فایل از قبل درون `_MEIPASS`
      بسته‌بندی شده و پوشه برنامه قابل نوشتن نباشد، مسیر `_MEIPASS` بازگردانده می‌شود.
    """
    root_path = Path(project_root).resolve()
    png_rel, ico_rel = _get_configured_icon_rel_paths()

    png_path = (root_path / png_rel).resolve()
    ico_path = (root_path / ico_rel).resolve()

    if getattr(sys, "frozen", False):
        meipass_raw = getattr(sys, "_MEIPASS", None)
        if meipass_raw:
            meipass_root = Path(meipass_raw).resolve()
            bundled_png = (meipass_root / png_rel).resolve()
            bundled_ico = (meipass_root / ico_rel).resolve()

            if not png_path.is_file() and bundled_png.is_file():
                png_path = bundled_png

            # اگر مسیر پایدار کنار exe هنوز وجود ندارد اما فایل ico در بسته هست و پوشه exe فقط‌خواندنی است
            if not ico_path.is_file() and bundled_ico.is_file():
                target_parent = ico_path.parent
                check_dir = target_parent if target_parent.exists() else root_path
                if not os.access(str(check_dir), os.W_OK):
                    ico_path = bundled_ico

    return png_path, ico_path


# ===================================================================
# ۳. موتور تبدیل PNG به ICO چندسایزه باینری (PNG-in-ICO) و نوشتن اتمیک
# ===================================================================

def _normalize_ico_sizes(sizes: Sequence[int]) -> Tuple[int, ...]:
    """اعتبارسنجی، حذف تکرار و مرتب‌سازی ابعاد درخواستی فریم‌های آیکون (در بازه مجاز ۱ تا ۲۵۶ پیکسل)."""
    cleaned = []
    for raw_s in sizes:
        try:
            val = int(raw_s)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"اندازه نامعتبر برای فریم آیکون: {raw_s!r}") from exc
        if val < 1 or val > 256:
            raise ValueError(f"ابعاد هر فریم ICO باید بین ۱ تا ۲۵۶ پیکسل باشد (مقدار دریافتی: {val}).")
        if val not in cleaned:
            cleaned.append(val)

    if not cleaned:
        raise ValueError("لیست ابعاد برای ساخت فایل .ico نمی‌تواند خالی باشد.")

    return tuple(sorted(cleaned))


def _render_square_png_frame(source_image: QImage, size: int) -> bytes:
    """
    مقیاس‌دهی نرم تصویر منبع با حفظ نسبت ابعاد (`KeepAspectRatio` و `SmoothTransformation`)
    و مرکزچینی آن روی یک بوم مربعی شفاف (`Format_ARGB32`) و خروجی گرفتن به‌صورت بایت‌های PNG.
    """
    scaled = source_image.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    if scaled.isNull():
        raise ValueError(f"خطا در مقیاس‌دهی تصویر آیکون به ابعاد {size}×{size}.")

    canvas = QImage(size, size, QImage.Format.Format_ARGB32)
    canvas.fill(Qt.GlobalColor.transparent)

    painter = QPainter()
    if not painter.begin(canvas):
        raise RuntimeError(f"امکان شروع QPainter برای رسم فریم {size}×{size} وجود ندارد.")
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        offset_x = (size - scaled.width()) // 2
        offset_y = (size - scaled.height()) // 2
        painter.drawImage(offset_x, offset_y, scaled)
    finally:
        painter.end()

    buf = QBuffer()
    if not buf.open(QIODevice.OpenModeFlag.WriteOnly):
        raise RuntimeError("امکان باز کردن QBuffer برای کدگذاری PNG وجود ندارد.")
    try:
        saved_ok = canvas.save(buf, "PNG")
        png_bytes = bytes(buf.data())
    finally:
        buf.close()

    if not saved_ok or not png_bytes:
        raise ValueError(f"تبدیل فریم {size}×{size} به بایت‌های PNG ناموفق بود.")

    return png_bytes


def _pack_png_frames_to_ico_bytes(frames: Sequence[Tuple[int, bytes]]) -> bytes:
    """
    بسته‌بندی فریم‌های PNG به ساختار باینری استاندارد ویندوز (PNG-in-ICO):
    - هدر `ICONDIR` (۶ بایت): `<HHH` -> `(0, 1, count)`
    - جدول `ICONDIRENTRY` (۱۶ بایت به ازای هر فریم): `<BBBBHHII`
      (مطابق استاندارد ویندوز، بعد `256` به‌صورت بایت `0` ذخیره می‌شود).
    - بدنه داده‌های PNG پشت سر هم.
    """
    count = len(frames)
    header = struct.pack("<HHH", _ICO_RESERVED, _ICO_TYPE_ICON, count)

    data_offset = _ICONDIR_HEADER_SIZE + (_ICONDIRENTRY_SIZE * count)
    entries: list[bytes] = []
    payloads: list[bytes] = []

    for size, png_data in frames:
        dim_byte = 0 if size >= 256 else size
        entry = struct.pack(
            "<BBBBHHII",
            dim_byte,            # bWidth (0 به معنای 256 پیکسل)
            dim_byte,            # bHeight (0 به معنای 256 پیکسل)
            0,                   # bColorCount (0 برای تصاویر TrueColor/PNG)
            0,                   # bReserved
            _ICO_COLOR_PLANES,   # wPlanes
            _ICO_BITS_PER_PIXEL, # wBitCount (32-bit ARGB)
            len(png_data),       # dwBytesInRes
            data_offset,         # dwImageOffset
        )
        entries.append(entry)
        payloads.append(png_data)
        data_offset += len(png_data)

    return b"".join([header, *entries, *payloads])


def convert_png_to_ico(
    png_path: Union[Path, str],
    ico_path: Union[Path, str],
    sizes: Tuple[int, ...] = DEFAULT_ICO_SIZES,
    *,
    force: bool = False,
) -> Path:
    """
    تبدیل فایل `.png` به فایل `.ico` چندسایزه استاندارد ویندوز با کش هوشمند و نوشتن اتمیک:
    - اگر `ico_path` از قبل موجود، غیرخالی و به‌روزتر از `png_path` باشد (`mtime >= png_mtime`)
      و `force=False` باشد، بدون بازنویسی تکراری همان مسیر را برمی‌گرداند.
    - در صورت نامعتبر بودن یا خراب بودن تصویر منبع، `ValueError` پرتاب می‌کند.
    - خروجی ابتدا در `logo.ico.tmp` نوشته شده و با `os.replace` به شکل اتمیک جایگزین می‌شود.
    """
    src_png = Path(png_path).resolve()
    dst_ico = Path(ico_path).resolve()

    if not src_png.is_file():
        raise FileNotFoundError(f"فایل تصویر آیکون منبع یافت نشد: {src_png}")

    # کش هوشمند مبتنی بر زمان آخرین تغییر (mtime) جهت جلوگیری از پردازش تکراری در اجراهای بعدی
    if not force and dst_ico.is_file():
        try:
            ico_stat = dst_ico.stat()
            png_stat = src_png.stat()
            if ico_stat.st_size > 0 and ico_stat.st_mtime >= png_stat.st_mtime:
                return dst_ico
        except OSError:
            pass

    valid_sizes = _normalize_ico_sizes(sizes)

    source_image = QImage(str(src_png))
    if source_image.isNull():
        raise ValueError(f"فایل تصویر آیکون نامعتبر یا خراب است و قابل خواندن نیست: {src_png}")

    if source_image.format() != QImage.Format.Format_ARGB32:
        source_image = source_image.convertToFormat(QImage.Format.Format_ARGB32)

    frames = [(sz, _render_square_png_frame(source_image, sz)) for sz in valid_sizes]
    ico_bytes = _pack_png_frames_to_ico_bytes(frames)

    # نوشتن اتمیک در فایل موقت هم‌مسیر (logo.ico.tmp) و جایگزینی امن با os.replace
    dst_ico.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_ico.parent / f"{dst_ico.name}.tmp"

    try:
        with open(tmp_path, "wb") as fp:
            fp.write(ico_bytes)
            fp.flush()
            try:
                os.fsync(fp.fileno())
            except OSError:
                pass
        os.replace(str(tmp_path), str(dst_ico))
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise

    logger.info("Generated multi-size app icon at %s (%d frames).", dst_ico, len(frames))
    return dst_ico


# ===================================================================
# ۴. توابع سطح بالا و ایمن برای مصرف در main.py و utils/shortcut.py
# ===================================================================

def ensure_app_ico(project_root: Union[Path, str]) -> Optional[Path]:
    """
    پوشش ایمن روی `convert_png_to_ico` جهت تضمین آماده بودن `logo.ico` بدون ایجاد کرش:
    - در صورت نبود `logo.png`، اگر `logo.ico` از قبل موجود و سالم باشد همان را برمی‌گرداند.
    - در صورت بروز هرگونه خطای خواندن، تبدیل یا نوشتن، پیام هشدار واضحی چاپ کرده و `None` برمی‌گرداند.
    """
    try:
        png_path, ico_path = get_icon_paths(project_root)

        if not png_path.is_file():
            if ico_path.is_file() and ico_path.stat().st_size > 0:
                return ico_path
            warn_msg = f"[IconConverter Warning] فایل آیکون برنامه یافت نشد: {png_path}"
            logger.warning(warn_msg)
            print(warn_msg, file=sys.stderr)
            return None

        return convert_png_to_ico(png_path, ico_path)
    except Exception as exc:
        warn_msg = f"[IconConverter Warning] خطا در تولید یا بررسی آیکون رسمی (.ico): {exc}"
        logger.warning(warn_msg)
        print(warn_msg, file=sys.stderr)
        return None


def load_app_icon(project_root: Union[Path, str]) -> QIcon:
    """
    بارگذاری ایمن آیکون رسمی برنامه برای اعمال روی `QApplication` و `MainWindow`:
    ۱. ابتدا `ensure_app_ico(project_root)` را اجرا کرده و از فایل `.ico` چندسایزه `QIcon` می‌سازد.
    ۲. در صورت عدم موفقیت، به‌صورت خودکار به فایل `logo.png` (Fallback) برمی‌گردد.
    ۳. در صورت نبود هیچ‌یک از فایل‌ها، یک `QIcon()` خالی برمی‌گرداند تا برنامه بدون خطا اجرا شود.
    """
    try:
        ico_path = ensure_app_ico(project_root)
        if ico_path is not None and ico_path.is_file():
            ico_icon = QIcon(str(ico_path))
            if not ico_icon.isNull():
                return ico_icon
    except Exception as exc:
        logger.warning("[IconConverter Warning] بارگذاری logo.ico ناموفق بود: %s", exc)

    try:
        png_path, _ = get_icon_paths(project_root)
        if png_path.is_file():
            png_icon = QIcon(str(png_path))
            if not png_icon.isNull():
                return png_icon
    except Exception as exc:
        logger.warning("[IconConverter Warning] بارگذاری جایگزین logo.png ناموفق بود: %s", exc)

    return QIcon()


# ===================================================================
# ۵. نقطه ورود خط فرمان مستقل (CLI Entrypoint)
# ===================================================================

def _configure_console_utf8() -> None:
    """تنظیم ایمن انکودینگ UTF-8 برای نمایش صحیح پیام‌های فارسی در ترمینال ویندوز."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _cli_main(argv: Optional[Sequence[str]] = None) -> int:
    _configure_console_utf8()

    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        prog="icon_converter.py",
        description="تبدیل مستقل آیکون logo.png برنامه CCR به فایل چندسایزه logo.ico استاندارد ویندوز.",
    )
    parser.add_argument(
        "--root",
        default=str(default_root),
        help="مسیر ریشه پروژه CCR (پیش‌فرض: ریشه پروژه فعلی)",
    )
    parser.add_argument(
        "--png",
        default=None,
        help="مسیر سفارشی فایل ورودی .png (اختیاری)",
    )
    parser.add_argument(
        "--ico",
        default=None,
        help="مسیر سفارشی فایل خروجی .ico (اختیاری)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="بازتولید اجباری فایل .ico حتی در صورت به‌روز بودن کش mtime",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    # ساخت موقت QGuiApplication در صورت نبود نمونه فعال Qt جهت تضمین عملکرد کامل کلاس‌های QtGui
    temp_app: Optional[QGuiApplication] = None
    if QGuiApplication.instance() is None:
        temp_app = QGuiApplication(sys.argv[:1])

    try:
        root_path = Path(args.root).resolve()
        if str(root_path) not in sys.path:
            sys.path.insert(0, str(root_path))

        default_png, default_ico = get_icon_paths(root_path)
        png_path = Path(args.png).resolve() if args.png else default_png
        ico_path = Path(args.ico).resolve() if args.ico else default_ico

        out_path = convert_png_to_ico(png_path, ico_path, force=bool(args.force))
        size_kb = out_path.stat().st_size / 1024.0
        print(f"✅ فایل آیکون رسمی چندسایزه آماده شد: {out_path} ({size_kb:.1f} KB)")
        return 0
    except Exception as exc:
        print(f"❌ خطا در تبدیل آیکون: {exc}", file=sys.stderr)
        return 1
    finally:
        if temp_app is not None:
            temp_app.quit()


__all__ = [
    "DEFAULT_APP_ICON_PNG_REL",
    "DEFAULT_APP_ICON_ICO_REL",
    "DEFAULT_ICO_SIZES",
    "get_icon_paths",
    "convert_png_to_ico",
    "ensure_app_ico",
    "load_app_icon",
]


if __name__ == "__main__":
    raise SystemExit(_cli_main())