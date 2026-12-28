"""Unit tests for src/image_processor.py."""

from io import BytesIO
from pathlib import Path
import sys

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from image_processor import (  # noqa: E402
    MAX_IMAGE_DIMENSION,
    MAX_UPLOAD_BYTES,
    THUMBNAIL_MAX_SIZE,
    ImageValidationError,
    process_image,
)


def _make_image_bytes(
    fmt: str = "JPEG",
    size: tuple[int, int] = (800, 400),
    mode: str = "RGB",
    color=(30, 120, 200),
) -> bytes:
    buf = BytesIO()
    img = Image.new(mode, size, color)
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_valid_jpeg_preserves_original_and_creates_thumbnail():
    raw = _make_image_bytes("JPEG", (1200, 600))
    result = process_image(raw)

    assert result.original_bytes == raw
    assert result.content_type == "image/jpeg"
    assert result.original_width == 1200
    assert result.original_height == 600
    assert result.thumbnail_width == 300
    assert result.thumbnail_height == 150
    assert result.thumbnail_width <= THUMBNAIL_MAX_SIZE[0]
    assert result.thumbnail_height <= THUMBNAIL_MAX_SIZE[1]


def test_valid_png_with_transparency_preserves_alpha():
    raw = _make_image_bytes("PNG", (600, 600), mode="RGBA", color=(255, 0, 0, 128))
    result = process_image(raw)

    assert result.original_bytes == raw
    assert result.content_type == "image/png"
    assert (result.thumbnail_width, result.thumbnail_height) == (300, 300)

    with Image.open(BytesIO(result.thumbnail_bytes)) as thumb:
        assert thumb.format == "PNG"
        assert thumb.mode == "RGBA"


def test_small_image_does_not_upscale_thumbnail():
    raw = _make_image_bytes("PNG", (120, 80))
    result = process_image(raw)

    assert (result.thumbnail_width, result.thumbnail_height) == (120, 80)


def test_empty_upload_rejected():
    with pytest.raises(ImageValidationError) as exc:
        process_image(b"")
    assert exc.value.status_code == 400


def test_oversized_upload_rejected():
    raw = b"\xff" * (MAX_UPLOAD_BYTES + 1)
    with pytest.raises(ImageValidationError) as exc:
        process_image(raw)
    assert exc.value.status_code == 413


def test_corrupted_image_rejected():
    with pytest.raises(ImageValidationError) as exc:
        process_image(b"not-a-valid-image-at-all")
    assert exc.value.status_code == 400


def test_unsupported_format_gif_rejected():
    raw = _make_image_bytes("GIF", (200, 200), mode="RGB")
    with pytest.raises(ImageValidationError) as exc:
        process_image(raw)
    assert exc.value.status_code == 415


def test_excessive_pixel_dimensions_rejected():
    raw = _make_image_bytes("PNG", (MAX_IMAGE_DIMENSION + 1, 10), mode="1", color=0)
    with pytest.raises(ImageValidationError) as exc:
        process_image(raw)
    assert exc.value.status_code == 400
