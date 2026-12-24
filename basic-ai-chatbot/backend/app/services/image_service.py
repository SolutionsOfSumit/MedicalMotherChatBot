import base64
import io
from pathlib import Path

from fastapi import HTTPException

from app.config import UPLOAD_DIR

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except Exception:
    pass

MAX_IMAGE_ATTACHMENTS = 5
MAX_IMAGE_DIMENSION = 2048
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 14 * 1024 * 1024

KNOWN_IMAGE_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".jfif": "image/jpeg",
    ".jpe": "image/jpeg",
    ".png": "image/png",
    ".apng": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".hif": "image/heif",
    ".avif": "image/avif",
    ".ico": "image/x-icon",
    ".tga": "image/x-tga",
    ".ppm": "image/x-portable-pixmap",
    ".pgm": "image/x-portable-graymap",
    ".pbm": "image/x-portable-bitmap",
    ".pcx": "image/x-pcx",
}


def _normalize_with_pillow(path: Path, original_mime: str | None) -> tuple[bytes, str] | None:
    try:
        from PIL import Image, ImageOps
    except Exception:
        return None

    try:
        with Image.open(path) as opened:
            if getattr(opened, "n_frames", 1) > 1:
                opened.seek(0)
            opened.load()
            exif_orientation = opened.getexif().get(274, 1)
            image = ImageOps.exif_transpose(opened)
            width, height = image.size
            if width <= 0 or height <= 0:
                return None

            original_bytes = path.read_bytes()
            if (
                original_mime in {"image/jpeg", "image/png", "image/webp"}
                and len(original_bytes) <= MAX_IMAGE_BYTES
                and max(width, height) <= MAX_IMAGE_DIMENSION
                and exif_orientation in (None, 1)
            ):
                return original_bytes, original_mime

            if max(width, height) > MAX_IMAGE_DIMENSION:
                image.thumbnail(
                    (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION),
                    Image.Resampling.LANCZOS,
                )

            has_alpha = image.mode in {"RGBA", "LA", "PA"} or (
                image.mode == "P" and "transparency" in image.info
            )
            if image.mode == "P":
                image = image.convert("RGBA" if has_alpha else "RGB")

            buffer = io.BytesIO()
            if has_alpha:
                image.save(buffer, format="PNG", optimize=True)
                return buffer.getvalue(), "image/png"

            if original_mime == "image/png":
                if image.mode != "RGB":
                    image = image.convert("RGB")
                image.save(buffer, format="PNG", optimize=True)
                png_bytes = buffer.getvalue()
                if len(png_bytes) <= MAX_IMAGE_BYTES:
                    return png_bytes, "image/png"
                buffer = io.BytesIO()

            if image.mode != "RGB":
                image = image.convert("RGB")
            image.save(buffer, format="JPEG", quality=85, optimize=True)
            return buffer.getvalue(), "image/jpeg"
    except Exception:
        return None


def is_image_filename(filename: str) -> bool:
    return Path(filename).suffix.lower() in KNOWN_IMAGE_MIME_TYPES


def get_image_preview(filename: str) -> tuple[bytes, str]:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")

    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")

    mime_type = KNOWN_IMAGE_MIME_TYPES.get(path.suffix.lower())
    normalized = _normalize_with_pillow(path, mime_type)
    if normalized is None:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read the image file: {filename}.",
        )
    return normalized


def extract_attached_images(filenames: list[str]) -> list[dict[str, str]]:
    if not filenames:
        return []

    images = []
    total_bytes = 0

    for filename in filenames:
        if not filename or Path(filename).name != filename:
            raise HTTPException(status_code=400, detail="Invalid attachment filename.")

        path = UPLOAD_DIR / filename
        if not path.is_file():
            raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
        if path.suffix.lower() == ".pdf":
            continue

        mime_type = KNOWN_IMAGE_MIME_TYPES.get(path.suffix.lower())
        normalized = _normalize_with_pillow(path, mime_type)
        if normalized is None:
            if mime_type is not None:
                raise HTTPException(
                    status_code=400,
                    detail=f"Could not read the image file: {filename}.",
                )
            continue
        image_bytes, final_mime_type = normalized

        if len(images) >= MAX_IMAGE_ATTACHMENTS:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Too many image attachments. "
                    f"Maximum is {MAX_IMAGE_ATTACHMENTS} images per message."
                ),
            )

        total_bytes += len(image_bytes)
        if total_bytes > MAX_TOTAL_IMAGE_BYTES:
            raise HTTPException(
                status_code=400,
                detail=(
                    "The attached images are too large in total. "
                    f"Maximum total size is {MAX_TOTAL_IMAGE_BYTES // (1024 * 1024)} MB."
                ),
            )

        encoded = base64.b64encode(image_bytes).decode("ascii")
        images.append(
            {
                "filename": filename,
                "mime_type": final_mime_type,
                "data_url": f"data:{final_mime_type};base64,{encoded}",
            }
        )

    return images
