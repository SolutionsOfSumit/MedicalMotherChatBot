"""Hybrid document extraction pipeline.

Digital PDF pages are read directly with PyMuPDF. Scanned or handwritten
pages are rendered to images and transcribed with Gemini Vision (with a local
RapidOCR fallback flagged for manual review). Standalone images use the same
vision transcription path. Extracted text is validated, stored separately
from the original upload, and later chunked with page references.
"""

import base64
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from app.config import UPLOAD_DIR
from app.services.chunking_service import chunk_text
from app.services.extraction_store import (
    load_extraction_record,
    save_extraction_record,
)
from app.services.image_service import extract_attached_images
from app.services.pdf_service import (
    MIN_DIGITAL_TEXT_CHARS,
    extract_pdf_digital_pages,
    ocr_pdf_page,
    render_pdf_page,
)
from app.services.validation_service import validate_page_extraction
from app.services.vision_service import extract_page_with_vision

logger = logging.getLogger(__name__)

VISION_DPI = 150
MAX_VISION_PAGES = 20
MAX_EXTRACTED_CHARS = 30000


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_filename(filename: str) -> None:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")


def _file_fingerprint(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def compute_document_status(pages: list[dict]) -> str:
    pages_with_text = [page for page in pages if (page.get("text") or "").strip()]
    if not pages_with_text:
        if any(page.get("needs_review") for page in pages):
            return "needs_review"
        return "ready"
    if all(page.get("verified") for page in pages_with_text):
        return "verified"
    if any(
        (page.get("uncertain_segments") or page.get("needs_review"))
        and not page.get("verified")
        for page in pages_with_text
    ):
        return "needs_review"
    return "ready"


def _page_data_url(png_bytes: bytes) -> str:
    encoded = base64.b64encode(png_bytes).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _extract_vision_page(filename: str, page_number: int) -> tuple[str, dict]:
    png_bytes = render_pdf_page(filename, page_number, dpi=VISION_DPI)
    image = {
        "filename": f"{filename}#page={page_number}",
        "mime_type": "image/png",
        "data_url": _page_data_url(png_bytes),
    }
    result = extract_page_with_vision(image)
    return str(result.get("text") or ""), result


def _ocr_fallback(filename: str, page_number: int, exc: Exception) -> tuple[str, dict]:
    logger.warning(
        "Gemini Vision extraction failed for %s page %s (%s); trying local OCR fallback",
        filename,
        page_number,
        exc,
    )
    try:
        ocr_text = ocr_pdf_page(filename, page_number)
    except Exception as ocr_exc:
        logger.warning(
            "Local OCR fallback failed for %s page %s: %s",
            filename,
            page_number,
            ocr_exc,
        )
        return "", {
            "handwritten": False,
            "has_uncertain_text": False,
            "uncertain_segments": [],
            "suggested_corrections": [],
        }
    if not ocr_text.strip():
        return "", {
            "handwritten": False,
            "has_uncertain_text": False,
            "uncertain_segments": [],
            "suggested_corrections": [],
        }
    return ocr_text.strip(), {
        "handwritten": False,
        "has_uncertain_text": True,
        "uncertain_segments": [
            {
                "text": ocr_text.strip()[:120],
                "reason": (
                    "Gemini Vision was unavailable; local OCR fallback used — "
                    "verify manually."
                ),
                "categories": ["handwriting"],
            }
        ],
        "suggested_corrections": [],
    }


def extract_pdf_record(filename: str) -> dict:
    digital_pages = extract_pdf_digital_pages(filename)
    page_count = len(digital_pages)
    pages: list[dict] = []
    remaining_chars = MAX_EXTRACTED_CHARS
    vision_pages_used = 0
    truncated = False

    for page_number, digital_text in digital_pages:
        if remaining_chars <= 0:
            truncated = True
            break

        page_error = None
        if len(digital_text) >= MIN_DIGITAL_TEXT_CHARS:
            page = validate_page_extraction(page_number, digital_text, "digital")
        elif vision_pages_used >= MAX_VISION_PAGES:
            truncated = True
            page_error = (
                "Page was not transcribed because the vision page limit was reached."
            )
            page = validate_page_extraction(page_number, "", "vision")
        else:
            vision_pages_used += 1
            try:
                raw_text, vision_result = _extract_vision_page(filename, page_number)
                method = "vision"
            except Exception as exc:
                raw_text, vision_result = _ocr_fallback(filename, page_number, exc)
                method = "ocr" if raw_text else "vision"
            if not raw_text.strip():
                page_error = (
                    "Could not extract text from this page with Gemini Vision or OCR."
                )
            page = validate_page_extraction(
                page_number,
                raw_text,
                method,
                handwritten=bool(vision_result.get("handwritten")),
                has_uncertain_text=bool(vision_result.get("has_uncertain_text")),
                uncertain_segments=vision_result.get("uncertain_segments") or [],
                suggested_corrections=vision_result.get("suggested_corrections") or [],
            )

        if len(page["text"]) > remaining_chars:
            page["text"] = page["text"][:remaining_chars].rstrip()
            page["truncated"] = True
            truncated = True
        if page_error:
            page["extraction_error"] = page_error
        if page["text"]:
            remaining_chars -= len(page["text"])
        pages.append(page)

    if not any((page.get("text") or "").strip() for page in pages):
        raise HTTPException(
            status_code=400,
            detail=f"No readable text was found in the PDF file: {filename}.",
        )

    return {
        "filename": filename,
        "kind": "pdf",
        "page_count": page_count,
        "extracted_at": _now_iso(),
        "updated_at": None,
        "status": compute_document_status(pages),
        "truncated": truncated,
        "manual_edits": [],
        "pages": pages,
    }


def extract_image_record(filename: str) -> dict | None:
    images = extract_attached_images([filename])
    if not images:
        return None
    vision_result = extract_page_with_vision(images[0])
    page = validate_page_extraction(
        None,
        str(vision_result.get("text") or ""),
        "vision",
        handwritten=bool(vision_result.get("handwritten")),
        has_uncertain_text=bool(vision_result.get("has_uncertain_text")),
        uncertain_segments=vision_result.get("uncertain_segments") or [],
        suggested_corrections=vision_result.get("suggested_corrections") or [],
    )
    pages = [page]
    return {
        "filename": filename,
        "kind": "image",
        "page_count": None,
        "extracted_at": _now_iso(),
        "updated_at": None,
        "status": compute_document_status(pages),
        "truncated": False,
        "manual_edits": [],
        "pages": pages,
    }


def extract_document(filename: str) -> dict | None:
    _validate_filename(filename)
    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
    if path.suffix.lower() == ".pdf":
        return extract_pdf_record(filename)
    return extract_image_record(filename)


def load_current_extraction(filename: str) -> dict | None:
    if not filename or Path(filename).name != filename:
        return None
    path = UPLOAD_DIR / filename
    if not path.is_file():
        return None
    record = load_extraction_record(filename)
    if record is None:
        return None
    try:
        size, digest = _file_fingerprint(path)
    except OSError:
        return None
    if (
        record.get("source_sha256") != digest
        or record.get("source_size") != size
    ):
        return None
    return record


def ensure_extraction_record(filename: str) -> dict | None:
    """Load the stored extraction for a file, extracting and saving it if needed."""
    _validate_filename(filename)
    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")

    record = load_current_extraction(filename)
    if record is not None:
        return record

    record = extract_document(filename)
    if record is None:
        return None
    try:
        size, digest = _file_fingerprint(path)
    except OSError as exc:
        raise HTTPException(
            status_code=400, detail=f"Attached file not found: {filename}."
        ) from exc
    record["source_size"] = size
    record["source_sha256"] = digest
    save_extraction_record(record)
    return record


def _uncertainty_note(page: dict) -> str:
    segments = [
        segment
        for segment in page.get("uncertain_segments") or []
        if str(segment.get("text") or "").strip()
    ]
    if not segments:
        return ""
    parts = []
    for segment in segments[:3]:
        label = f'"{str(segment.get("text") or "")[:80]}"'
        if segment.get("critical"):
            label += " [critical medical value]"
        reason = str(segment.get("reason") or "uncertain").strip()
        parts.append(f"{label} ({reason})")
    return (
        "[Unverified uncertain text on this page — verify manually, do not guess: "
        + "; ".join(parts)
        + "]"
    )


def build_chunks_from_record(record: dict) -> tuple[str, list[str], list[int | None], list[dict]]:
    kind = str(record.get("kind") or "file")
    source_type = "pdf" if kind == "pdf" else "image"
    chunks: list[str] = []
    pages: list[int | None] = []
    extras: list[dict] = []

    for page in record.get("pages") or []:
        text = str(page.get("text") or "").strip()
        if not text:
            continue
        page_number = page.get("page") if kind == "pdf" else None
        uncertain_unverified = bool(page.get("uncertain_segments")) and not page.get("verified")
        note = _uncertainty_note(page) if uncertain_unverified else ""
        for chunk in chunk_text(text):
            if note:
                chunk = f"{chunk}\n\n{note}"
            chunks.append(chunk)
            pages.append(page_number)
            extras.append(
                {
                    "uncertain": 1 if uncertain_unverified else 0,
                    "verified": 1 if page.get("verified") else 0,
                    "extraction_method": str(page.get("method") or ""),
                }
            )
    return source_type, chunks, pages, extras


def collect_source_warnings(previews: list[dict]) -> list[str]:
    warnings: list[str] = []
    seen: set[tuple] = set()
    for preview in previews or []:
        if not isinstance(preview, dict):
            continue
        filename = str(preview.get("filename") or "").strip()
        if not filename:
            continue
        kind = str(preview.get("kind") or "pdf").strip().lower()
        record = load_extraction_record(filename)
        if record is None:
            continue
        for page in record.get("pages") or []:
            if page.get("verified"):
                continue
            if kind == "pdf":
                try:
                    matches = int(page.get("page")) == int(preview.get("page"))
                except (TypeError, ValueError):
                    matches = False
            else:
                matches = page.get("page") is None
            if not matches:
                continue
            segments = page.get("uncertain_segments") or []
            if not segments and not page.get("needs_review"):
                continue
            critical_bits = [
                str(segment.get("text") or "").strip()[:80]
                for segment in segments
                if segment.get("critical") and str(segment.get("text") or "").strip()
            ]
            location = (
                f"page {page.get('page')}"
                if kind == "pdf" and page.get("page")
                else "image"
            )
            if critical_bits:
                quoted = ", ".join(f'"{bit}"' for bit in critical_bits[:3])
                message = (
                    f"{filename} ({location}): unverified critical medical value(s) "
                    f"{quoted} — verify manually before relying on this answer."
                )
            else:
                message = (
                    f"{filename} ({location}): unverified uncertain handwriting/text — "
                    "verify manually before relying on this answer."
                )
            key = (filename, page.get("page"), message)
            if key not in seen:
                seen.add(key)
                warnings.append(message)
    return warnings
