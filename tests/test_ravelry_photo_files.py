"""Tests for preparing photos, with images generated on the fly."""

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from app.ravelry import photo_files
from app.ravelry.errors import RavelryValidationError
from app.ravelry.photo_files import prepare_photo

ORIENTATION_TAG = 0x0112
CAMERA_TAG = 0x010F
GPS_IFD = 0x8825
XMP = b"<x:xmpmeta>secret place</x:xmpmeta>"


def make_exif(orientation: int = 1) -> Image.Exif:
    exif = Image.Exif()
    exif[ORIENTATION_TAG] = orientation
    exif[CAMERA_TAG] = "Sample camera"
    exif[GPS_IFD] = {1: "S", 2: (34.0, 36.0, 0.0), 3: "W", 4: (58.0, 22.0, 0.0)}
    return exif


def save_photo(path: Path, file_format: str, **options) -> None:
    """A 40x20 picture whose left half is red and right half is blue."""
    image = Image.new("RGB", (40, 20), "blue")
    image.paste("red", (0, 0, 20, 20))
    image.save(path, file_format, **options)


def reopen(content: bytes) -> Image.Image:
    image = Image.open(BytesIO(content))
    image.load()
    return image


@pytest.mark.parametrize(
    ("file_format", "expected_format", "content_type"),
    [
        ("JPEG", "JPEG", "image/jpeg"),
        ("PNG", "PNG", "image/png"),
        ("HEIF", "JPEG", "image/jpeg"),
    ],
)
def test_location_and_metadata_are_removed(
    tmp_path: Path, file_format: str, expected_format: str, content_type: str
) -> None:
    source = tmp_path / "scarf"  # no extension: the content decides the format
    options = {} if file_format == "PNG" else {"xmp": XMP}
    save_photo(source, file_format, exif=make_exif(), **options)
    original = source.read_bytes()
    with Image.open(source) as image:
        assert image.getexif().get_ifd(GPS_IFD)  # the fixture does have a location

    photo = prepare_photo(tmp_path, "scarf")

    result = reopen(photo.content)
    assert result.format == expected_format
    assert photo.content_type == content_type
    assert result.size == (40, 20)
    assert not result.getexif()
    assert "xmp" not in result.info
    assert b"Sample camera" not in photo.content
    assert b"secret place" not in photo.content
    assert "scarf" not in photo.filename
    assert source.read_bytes() == original


@pytest.mark.parametrize("file_format", ["JPEG", "PNG", "HEIF"])
def test_photo_keeps_its_orientation(tmp_path: Path, file_format: str) -> None:
    # Orientation 6: the camera was turned, so show it rotated 90° clockwise.
    exif = make_exif(orientation=6).tobytes()
    save_photo(tmp_path / "turned", file_format, exif=exif)

    result = reopen(prepare_photo(tmp_path, "turned").content).convert("RGB")

    assert result.size == (20, 40)
    red, _, blue = result.getpixel((10, 5))
    assert red > 200 and blue < 60
    red, _, blue = result.getpixel((10, 35))
    assert blue > 200 and red < 60


def test_phone_photo_with_several_pictures_becomes_plain_jpeg(tmp_path: Path) -> None:
    preview = Image.new("RGB", (4, 4), "green")
    save_photo(tmp_path / "a.jpg", "MPO", save_all=True, append_images=[preview])

    result = reopen(prepare_photo(tmp_path, "a.jpg").content)

    assert result.format == "JPEG"
    assert result.size == (40, 20)


def test_color_profile_is_kept(tmp_path: Path) -> None:
    save_photo(tmp_path / "a.jpg", "JPEG", icc_profile=b"sample profile")

    photo = prepare_photo(tmp_path, "a.jpg")

    assert reopen(photo.content).info["icc_profile"] == b"sample profile"


def test_png_transparency_is_kept(tmp_path: Path) -> None:
    Image.new("RGBA", (4, 4), (10, 20, 30, 0)).save(tmp_path / "rgba.png")
    Image.new("P", (4, 4), 0).save(tmp_path / "palette.png", transparency=0)

    for name in ("rgba.png", "palette.png"):
        result = reopen(prepare_photo(tmp_path, name).content)
        assert result.convert("RGBA").getpixel((0, 0))[3] == 0


def test_transparent_heic_becomes_jpeg(tmp_path: Path) -> None:
    Image.new("RGBA", (16, 16), "red").save(tmp_path / "a.heic", "HEIF")

    assert reopen(prepare_photo(tmp_path, "a.heic").content).mode == "RGB"


def test_missing_photo_lists_the_available_ones(tmp_path: Path) -> None:
    (tmp_path / "Hat.JPG").touch()
    (tmp_path / ".hidden").touch()

    with pytest.raises(RavelryValidationError) as error:
        prepare_photo(tmp_path, "hat.jpg")

    assert "Available: Hat.JPG." in str(error.value)


def test_long_folder_listing_is_shortened(tmp_path: Path) -> None:
    for number in range(23):
        (tmp_path / f"{number:02}.jpg").touch()

    with pytest.raises(RavelryValidationError, match="19.jpg and 3 more"):
        prepare_photo(tmp_path, "missing.jpg")


def test_files_outside_the_folder_are_rejected(tmp_path: Path) -> None:
    photos = tmp_path / "photos"
    photos.mkdir()
    secret = tmp_path / "secret.jpg"
    save_photo(secret, "JPEG")
    (photos / "link.jpg").symlink_to(secret)

    for name in ("../secret.jpg", str(secret), "link.jpg", ".", "a\0b"):
        with pytest.raises(RavelryValidationError, match="no file"):
            prepare_photo(photos, name)


def test_missing_folder_is_reported(tmp_path: Path) -> None:
    with pytest.raises(RavelryValidationError, match="does not exist"):
        prepare_photo(tmp_path / "photos", "a.jpg")


def test_unsupported_and_damaged_files_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "notes.jpg").write_text("not an image")
    Image.new("RGB", (4, 4)).save(tmp_path / "animation.gif")
    save_photo(tmp_path / "whole.jpg", "JPEG")
    whole = (tmp_path / "whole.jpg").read_bytes()
    (tmp_path / "cut.jpg").write_bytes(whole[: len(whole) // 2])

    for name in ("notes.jpg", "animation.gif"):
        with pytest.raises(RavelryValidationError, match="not a JPG, PNG or HEIC"):
            prepare_photo(tmp_path, name)
    with pytest.raises(RavelryValidationError, match="damaged"):
        prepare_photo(tmp_path, "cut.jpg")


def test_too_large_files_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_photo(tmp_path / "a.jpg", "JPEG")
    monkeypatch.setattr(photo_files, "MAX_PHOTO_BYTES", 10)
    with pytest.raises(RavelryValidationError, match="larger than"):
        prepare_photo(tmp_path, "a.jpg")

    monkeypatch.undo()
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    with pytest.raises(RavelryValidationError, match="too many pixels"):
        prepare_photo(tmp_path, "a.jpg")


def test_unreadable_folder_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def deny(_: Path) -> None:
        raise PermissionError

    monkeypatch.setattr(Path, "iterdir", deny)
    with pytest.raises(RavelryValidationError, match="permissions"):
        prepare_photo(tmp_path, "a.jpg")


def test_heic_that_cannot_be_decoded_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise RuntimeError("no decoder")

    save_photo(tmp_path / "a.heic", "HEIF")
    monkeypatch.setattr(photo_files.ImageOps, "exif_transpose", fail)
    with pytest.raises(RavelryValidationError, match="not supported"):
        prepare_photo(tmp_path, "a.heic")


def test_deep_grayscale_heic_keeps_its_tones(tmp_path: Path) -> None:
    image = Image.new("I;16", (64, 64), 32768)
    image.save(tmp_path / "a.heic", "HEIF", quality=-1)

    result = reopen(prepare_photo(tmp_path, "a.heic").content)

    assert 120 <= result.convert("L").getpixel((30, 30)) <= 136
