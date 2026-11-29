"""Recursively convert PNG/BMP images to JPEG and shrink existing JPEGs.

Usage:
    python convert_to_jpeg.py <target_folder> [--quality 70] [--min-saving 10]
                              [--mode all|convert|recompress] [--dry-run]

Behavior (see 2026-09-27-png-bmp-to-jpeg-conversion.md for details):
    - Recurses into all sub-folders of <target_folder>.
    - convert:    every .png / .bmp -> .jpg at the given quality; the source
                  is deleted only after the JPEG is written and verified.
                  If a .jpg with the same base name exists, the file is
                  skipped (not overwritten).
    - recompress: every .jpg / .jpeg is re-encoded at the given quality to a
                  temp file; the original is replaced only if the new file is
                  verified AND at least --min-saving percent smaller.
                  Otherwise the original is kept untouched.
    - EXIF, ICC profile and the file's modification time are preserved.
    - --dry-run encodes in memory and reports what would happen; nothing on
      disk is written, replaced or deleted.
"""

import argparse
import io
import os
import shutil
import sys
from pathlib import Path

from PIL import Image

DEFAULT_QUALITY = 70
DEFAULT_MIN_SAVING_PCT = 10.0
CONVERT_EXTENSIONS = {".png", ".bmp"}
JPEG_EXTENSIONS = {".jpg", ".jpeg"}
TEMP_SUFFIX = ".recompress-tmp.jpg"
JPEG_NATIVE_MODES = {"RGB", "L", "CMYK"}


def norm_ext(path: Path) -> str:
    return path.suffix.strip().lower()


def kb(n_bytes: int) -> float:
    return round(n_bytes / 1024, 2)


def mb(n_bytes: int) -> float:
    return round(n_bytes / 1024 / 1024, 2)


def to_jpeg_compatible(img: Image.Image) -> Image.Image:
    """Return an image in a mode JPEG can store (RGB / L / CMYK)."""
    if img.mode in JPEG_NATIVE_MODES:
        return img
    if img.mode.startswith("I;16") or img.mode == "I":
        # 16-bit / 32-bit grayscale: scale down to 8-bit instead of clipping.
        return img.convert("I").point(lambda p: p / 256).convert("L")
    has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
    if has_alpha:
        # Flatten transparency onto a white background.
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img.convert("RGB")


def encode_jpeg(src_path: Path, quality: int) -> bytes:
    """Encode the image at src_path to JPEG bytes, keeping EXIF / ICC."""
    with Image.open(src_path) as img:
        img.load()
        save_kwargs = {
            "format": "JPEG",
            "quality": quality,
            "optimize": True,
            "progressive": True,
        }
        exif = img.info.get("exif")
        icc = img.info.get("icc_profile")
        if exif:
            save_kwargs["exif"] = exif
        if icc:
            save_kwargs["icc_profile"] = icc
        out = io.BytesIO()
        to_jpeg_compatible(img).save(out, **save_kwargs)
    return out.getvalue()


def verify_jpeg_bytes(data: bytes) -> None:
    with Image.open(io.BytesIO(data)) as check:
        check.verify()
    with Image.open(io.BytesIO(data)) as check:
        check.load()


def write_verified(dst_path: Path, data: bytes, mtime_source: Path) -> None:
    """Write data to dst_path, verify it from disk, copy mtime from source."""
    dst_path.write_bytes(data)
    try:
        with Image.open(dst_path) as check:
            check.verify()
        with Image.open(dst_path) as check:
            check.load()
        shutil.copystat(mtime_source, dst_path)
    except Exception:
        dst_path.unlink(missing_ok=True)
        raise


def convert_image(src_path: Path, quality: int, dry_run: bool) -> tuple[str, int, int, str]:
    """PNG/BMP -> JPEG. Returns (status, bytes_before, bytes_after, message)."""
    dst_path = src_path.with_suffix(".jpg")
    src_size = src_path.stat().st_size

    if dst_path.exists():
        return "SKIPPED", 0, 0, f"SKIPPED (target already exists): {dst_path}"

    try:
        data = encode_jpeg(src_path, quality)
        verify_jpeg_bytes(data)
        if not dry_run:
            write_verified(dst_path, data, src_path)
    except Exception as exc:
        return "FAILED", 0, 0, f"FAILED: {src_path} ({exc})"

    if not dry_run:
        src_path.unlink()
    tag = "WOULD CONVERT" if dry_run else "CONVERTED"
    msg = f"{tag}: {src_path} -> {dst_path.name} ({kb(src_size)} KB -> {kb(len(data))} KB)"
    return "CONVERTED", src_size, len(data), msg


def recompress_jpeg(
    src_path: Path, quality: int, min_saving_pct: float, dry_run: bool
) -> tuple[str, int, int, str]:
    """JPEG -> smaller JPEG in place. Returns (status, bytes_before, bytes_after, message)."""
    src_size = src_path.stat().st_size
    tmp_path = src_path.with_name(src_path.name + TEMP_SUFFIX)

    if tmp_path.exists():
        return "SKIPPED", 0, 0, f"SKIPPED (leftover temp file, check manually): {tmp_path}"

    try:
        data = encode_jpeg(src_path, quality)
        verify_jpeg_bytes(data)
    except Exception as exc:
        return "FAILED", 0, 0, f"FAILED: {src_path} ({exc})"

    new_size = len(data)
    saving_pct = round((1 - new_size / src_size) * 100, 2) if src_size else 0.0
    if saving_pct < min_saving_pct:
        msg = (
            f"KEPT (saving {saving_pct}% < {min_saving_pct}%): {src_path} "
            f"({kb(src_size)} KB, re-encoded would be {kb(new_size)} KB)"
        )
        return "KEPT", 0, 0, msg

    if not dry_run:
        try:
            write_verified(tmp_path, data, src_path)
            os.replace(tmp_path, src_path)
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            return "FAILED", 0, 0, f"FAILED: {src_path} ({exc}); original kept"

    tag = "WOULD SHRINK" if dry_run else "SHRUNK"
    msg = f"{tag}: {src_path} ({kb(src_size)} KB -> {kb(new_size)} KB, -{saving_pct}%)"
    return "SHRUNK", src_size, new_size, msg


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target_folder", type=Path)
    parser.add_argument("--quality", type=int, default=DEFAULT_QUALITY,
                        help=f"JPEG quality 1-95 (default {DEFAULT_QUALITY})")
    parser.add_argument("--min-saving", type=float, default=DEFAULT_MIN_SAVING_PCT,
                        help="only replace an existing JPEG if it shrinks by at least "
                             f"this percent (default {DEFAULT_MIN_SAVING_PCT})")
    parser.add_argument("--mode", choices=["all", "convert", "recompress"], default="all",
                        help="all (default): both; convert: PNG/BMP only; "
                             "recompress: existing JPEGs only")
    parser.add_argument("--dry-run", action="store_true",
                        help="report only; do not write, replace or delete anything")
    args = parser.parse_args()
    args.mode = args.mode.strip().lower()
    if not 1 <= args.quality <= 95:
        parser.error("--quality must be between 1 and 95")
    if not args.target_folder.is_dir():
        parser.error(f"not a folder: {args.target_folder}")
    return args


def main() -> None:
    args = parse_args()
    do_convert = args.mode in ("all", "convert")
    do_recompress = args.mode in ("all", "recompress")

    counts = {"CONVERTED": 0, "SHRUNK": 0, "KEPT": 0, "SKIPPED": 0, "FAILED": 0}
    bytes_before = 0
    bytes_after = 0

    for path in sorted(args.target_folder.rglob("*")):
        if not path.is_file() or path.name.lower().endswith(TEMP_SUFFIX):
            continue
        ext = norm_ext(path)
        if do_convert and ext in CONVERT_EXTENSIONS:
            status, before, after, message = convert_image(path, args.quality, args.dry_run)
        elif do_recompress and ext in JPEG_EXTENSIONS:
            status, before, after, message = recompress_jpeg(
                path, args.quality, args.min_saving, args.dry_run
            )
        else:
            continue

        print(message)
        counts[status] += 1
        bytes_before += before
        bytes_after += after

    print(f"\n--- Summary{' (DRY RUN, nothing changed)' if args.dry_run else ''} ---")
    print(f"Quality:   {args.quality}   Mode: {args.mode}   Min saving: {args.min_saving}%")
    print(f"Converted (PNG/BMP -> JPEG): {counts['CONVERTED']}")
    print(f"Shrunk (existing JPEG):      {counts['SHRUNK']}")
    print(f"Kept (saving too small):     {counts['KEPT']}")
    print(f"Skipped:                     {counts['SKIPPED']}")
    print(f"Failed:                      {counts['FAILED']}")
    saved = bytes_before - bytes_after
    pct = round(saved / bytes_before * 100, 2) if bytes_before else 0.0
    print(f"Size of changed files: {mb(bytes_before)} MB -> {mb(bytes_after)} MB "
          f"(saved {mb(saved)} MB, {pct}%)")

    if counts["FAILED"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
