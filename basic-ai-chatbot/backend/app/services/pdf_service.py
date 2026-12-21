import threading
from pathlib import Path

import pymupdf
from fastapi import HTTPException

from app.config import UPLOAD_DIR

MAX_EXTRACTED_CHARS = 30000
OCR_DPI = 150
MIN_DIGITAL_TEXT_CHARS = 20
MAX_OCR_PAGES = 20

_ocr_engine = None
_ocr_lock = threading.Lock()


def _get_ocr_engine():
    global _ocr_engine
    with _ocr_lock:
        if _ocr_engine is None:
            from rapidocr import RapidOCR

            _ocr_engine = RapidOCR(params={"Global.log_level": "error"})
    return _ocr_engine


def _ocr_page(page: pymupdf.Page) -> str:
    pixmap = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csRGB, alpha=False)
    result = _get_ocr_engine()(pixmap.tobytes("png"))
    return "\n".join(result.txts or []).strip()


def _extract_page_text(page: pymupdf.Page, allow_ocr: bool) -> tuple[str, bool, bool]:
    text = page.get_text("text").strip()
    if len(text) >= MIN_DIGITAL_TEXT_CHARS:
        return text, False, False
    if not allow_ocr:
        return text, False, True
    try:
        ocr_text = _ocr_page(page)
    except Exception:
        return text, False, False
    if len(ocr_text) > len(text):
        return ocr_text, True, False
    return text, False, False


def extract_attached_files_text(filenames: list[str]) -> str:
    if not filenames:
        return ""

    sections = []
    remaining_chars = MAX_EXTRACTED_CHARS
    truncated = False
    ocr_pages = 0

    for filename in filenames:
        if not filename or Path(filename).name != filename:
            raise HTTPException(status_code=400, detail="Invalid attachment filename.")

        path = UPLOAD_DIR / filename
        if not path.is_file():
            raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
        if path.suffix.lower() != ".pdf":
            continue
        if remaining_chars <= 0:
            truncated = True
            break

        parts = []
        try:
            with pymupdf.open(str(path)) as document:
                for page in document:
                    if remaining_chars <= 0:
                        truncated = True
                        break
                    text, used_ocr, skipped_ocr = _extract_page_text(
                        page, ocr_pages < MAX_OCR_PAGES
                    )
                    if used_ocr:
                        ocr_pages += 1
                    elif skipped_ocr:
                        truncated = True
                    if not text:
                        continue
                    if len(text) > remaining_chars:
                        text = text[:remaining_chars].rstrip()
                        truncated = True
                    parts.append(text)
                    remaining_chars -= len(text)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Could not read the PDF file: {filename}.",
            ) from exc

        extracted = "\n\n".join(parts).strip()
        if not extracted:
            raise HTTPException(
                status_code=400,
                detail=f"No readable text was found in the PDF file: {filename}.",
            )
        sections.append(f"--- {filename} ---\n{extracted}")

    if not sections:
        return ""

    result = "\n\n".join(sections)
    if truncated:
        result += "\n\n[PDF content truncated]"
    return result
