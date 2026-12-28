"""Image validation and thumbnail generation using Pillow."""

from dataclasses import dataclass
from io import BytesIO
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 3 * 1024 * 1024  # 3 MiB
MAX_IMAGE_PIXELS = 25_000_000       # 25 megapixels (decompression-bomb guard)
MAX_IMAGE_DIMENSION = 10_000        # 10,000 px max width or height
THUMBNAIL_MAX_SIZE = (300, 300)
JPEG_THUMBNAIL_QUALITY = 85

ALLOWED_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
}

# Enforce Pillow's decompression-bomb limit as a hard error.
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class ImageValidationError(Exception):
    """Raised when an uploaded file fails validation."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ProcessedImage:
    """Validated original image and its generated thumbnail."""

    original_bytes: bytes
    thumbnail_bytes: bytes
    content_type: str
    image_format: str
    original_width: int
    original_height: int
    thumbnail_width: int
    thumbnail_height: int


def process_image(raw_bytes: bytes) -> ProcessedImage:
    """Validate raw image bytes and generate a thumbnail.

    The original bytes are preserved unchanged. The thumbnail respects
    EXIF orientation, keeps the original aspect ratio within 300x300,
    and preserves transparency for PNG images.
    """
    if not raw_bytes:
        raise ImageValidationError("Image payload is empty.", status_code=400)

    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ImageValidationError(
            f"Image exceeds the maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB.",
            status_code=413,
        )

    # Reject decompression bombs strictly instead of only warning.
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(BytesIO(raw_bytes)) as img:
                image_format = (img.format or "").upper()
                if image_format not in ALLOWED_FORMATS:
                    raise ImageValidationError(
                        "Unsupported image format. Only JPEG and PNG are allowed.",
                        status_code=415,
                    )

                width, height = img.size
                if width <= 0 or height <= 0:
                    raise ImageValidationError("Invalid image dimensions.", status_code=400)

                if width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
                    raise ImageValidationError(
                        f"Image dimensions exceed the maximum of {MAX_IMAGE_DIMENSION}x{MAX_IMAGE_DIMENSION} pixels.",
                        status_code=400,
                    )

                if width * height > MAX_IMAGE_PIXELS:
                    raise ImageValidationError(
                        "Image has too many pixels to process safely.",
                        status_code=400,
                    )

                # Decode full pixel data to catch truncated or corrupted files.
                img.load()

                content_type = ALLOWED_FORMATS[image_format]
                thumbnail_bytes, thumb_w, thumb_h = _generate_thumbnail(img, image_format)

                return ProcessedImage(
                    original_bytes=raw_bytes,
                    thumbnail_bytes=thumbnail_bytes,
                    content_type=content_type,
                    image_format=image_format,
                    original_width=width,
                    original_height=height,
                    thumbnail_width=thumb_w,
                    thumbnail_height=thumb_h,
                )
        except ImageValidationError:
            raise
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise ImageValidationError(
                "Image exceeds safe pixel limits (possible decompression bomb).",
                status_code=400,
            )
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
            raise ImageValidationError(
                "Invalid or corrupted image file.",
                status_code=400,
            )


def _generate_thumbnail(img: Image.Image, image_format: str) -> tuple[bytes, int, int]:
    """Create a thumbnail within THUMBNAIL_MAX_SIZE while keeping aspect ratio."""
    thumb = ImageOps.exif_transpose(img.copy())
    thumb.thumbnail(THUMBNAIL_MAX_SIZE, Image.Resampling.LANCZOS)

    output = BytesIO()
    if image_format == "PNG":
        # Preserve transparency for RGBA/LA/palette PNGs.
        if thumb.mode == "P" and "transparency" in thumb.info:
            thumb = thumb.convert("RGBA")
        elif thumb.mode not in ("RGB", "RGBA", "L", "LA"):
            thumb = thumb.convert("RGBA")
        thumb.save(output, format="PNG", optimize=True)
    else:
        # JPEG does not support alpha channels or palette mode.
        if thumb.mode != "RGB":
            thumb = thumb.convert("RGB")
        thumb.save(output, format="JPEG", quality=JPEG_THUMBNAIL_QUALITY, optimize=True)

    return output.getvalue(), thumb.width, thumb.height
