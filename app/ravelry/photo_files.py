"""Prepare photos from the local photos folder for publishing on Ravelry."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from app.ravelry.constants import (
    JPEG_QUALITY,
    MAX_LISTED_PHOTO_NAMES,
    MAX_PHOTO_BYTES,
)
from app.ravelry.errors import RavelryValidationError

register_heif_opener()

# JPEG includes MPO, the variant with several pictures that some phones write.
_READABLE_FORMATS = ("JPEG", "PNG", "HEIF")


@dataclass(frozen=True)
class PreparedPhoto:
    """An image ready to upload, without any metadata of the original."""

    filename: str
    content: bytes
    content_type: str


def prepare_photo(photos_dir: Path, filename: str) -> PreparedPhoto:
    """Read a photo and return a clean copy; the original is never changed.

    The format is detected from the content, so the file extension is irrelevant.
    PNG stays PNG and everything else becomes JPEG.
    """
    path = _find_photo(photos_dir, filename)
    try:
        if path.stat().st_size > MAX_PHOTO_BYTES:
            raise _too_large(filename)
        with Image.open(path, formats=_READABLE_FORMATS) as original:
            save_as_png = original.format == "PNG"
            content = _encode(original, save_as_png=save_as_png)
    except UnidentifiedImageError as exc:
        raise RavelryValidationError(
            f"{filename!r} is not a JPG, PNG or HEIC image."
        ) from exc
    except Image.DecompressionBombError as exc:
        raise RavelryValidationError(
            f"{filename!r} has too many pixels. Reduce it and try again."
        ) from exc
    except (OSError, SyntaxError, ValueError, RuntimeError, EOFError) as exc:
        raise RavelryValidationError(
            f"{filename!r} could not be read. It may be damaged, or use a variant "
            "of its format that is not supported."
        ) from exc
    if len(content) > MAX_PHOTO_BYTES:
        raise _too_large(filename)
    # The original name can be private too, so Ravelry gets a neutral one.
    return PreparedPhoto(
        filename="photo.png" if save_as_png else "photo.jpg",
        content=content,
        content_type="image/png" if save_as_png else "image/jpeg",
    )


def _encode(original: Image.Image, *, save_as_png: bool) -> bytes:
    """Rotate the pixels as the camera asked and keep only the color profile."""
    upright = ImageOps.exif_transpose(original)
    icc_profile = original.info.get("icc_profile")
    if not save_as_png and upright.mode.startswith("I;16"):
        # Black and white with more than 8 bits: JPEG needs the 0 to 255 range.
        upright = upright.point(lambda value: value * (1 / 256)).convert("L")
    if not save_as_png and upright.mode not in ("RGB", "L", "CMYK"):
        upright = upright.convert("RGB")
    # Pillow copies some metadata from here into the saved file. In a PNG it
    # also holds the transparent color, which is part of the picture.
    transparency = upright.info.get("transparency")
    upright.info = {}
    options = {"icc_profile": icc_profile} if icc_profile else {}
    if save_as_png and transparency is not None:
        options["transparency"] = transparency
    output = BytesIO()
    if save_as_png:
        upright.save(output, "PNG", **options)
    else:
        upright.save(output, "JPEG", quality=JPEG_QUALITY, **options)
    return output.getvalue()


def _find_photo(photos_dir: Path, filename: str) -> Path:
    """Resolve a name inside the photos folder, never outside of it."""
    try:
        root = photos_dir.resolve(strict=True)
        available = sorted(
            entry.name
            for entry in root.iterdir()
            if entry.is_file() and not entry.name.startswith(".")
        )
    except OSError as exc:
        raise RavelryValidationError(
            f"The photos folder {photos_dir} does not exist or cannot be read. "
            "Create it or fix its permissions, put the photo in it and try again."
        ) from exc
    try:
        path = (root / filename).resolve()
        is_photo = path.is_relative_to(root) and path.is_file()
    except (OSError, ValueError):
        is_photo = False
    if not is_photo:
        raise RavelryValidationError(
            f"There is no file {filename!r} in the photos folder. "
            f"{_describe(available)}"
        )
    return path


def _describe(names: list[str]) -> str:
    if not names:
        return "The folder is empty."
    listed = ", ".join(names[:MAX_LISTED_PHOTO_NAMES])
    remaining = len(names) - MAX_LISTED_PHOTO_NAMES
    return f"Available: {listed}{f' and {remaining} more' if remaining > 0 else ''}."


def _too_large(filename: str) -> RavelryValidationError:
    limit = MAX_PHOTO_BYTES // 1_000_000
    return RavelryValidationError(
        f"{filename!r} is larger than the {limit} MB that Ravelry accepts."
    )
