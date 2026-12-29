import threading
from pathlib import Path

import pymupdf
from fastapi import HTTPException

from app.config import UPLOAD_DIR

OCR_DPI = 150
PREVIEW_DPI = 144
MIN_DIGITAL_TEXT_CHARS = 20

_ocr_engine = None
_ocr_lock = threading.Lock()


def _get_ocr_engine():
    global _ocr_engine
    with _ocr_lock:
        if _ocr_engine is None:
            from rapidocr import RapidOCR

            _ocr_engine = RapidOCR(params={"Global.log_level": "error"})
    return _ocr_engine


def _validate_pdf_path(filename: str, missing_message: str | None = None) -> Path:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")
    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(
            status_code=400,
            detail=missing_message or f"Attached file not found: {filename}.",
        )
    return path


def extract_pdf_digital_pages(filename: str) -> list[tuple[int, str]]:
    """Return (1-based page number, digital text) for every page without OCR."""
    path = _validate_pdf_path(filename)
    if path.suffix.lower() != ".pdf":
        return []
    try:
        with pymupdf.open(str(path)) as document:
            return [
                (page_number, page.get_text("text").strip())
                for page_number, page in enumerate(document, start=1)
            ]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read the PDF file: {filename}.",
        ) from exc


def ocr_pdf_page(filename: str, page_number: int, dpi: int = OCR_DPI) -> str:
    """Render one PDF page and run the local RapidOCR fallback engine."""
    path = _validate_pdf_path(filename)
    if path.suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=400, detail=f"Not a PDF file: {filename}."
        )
    try:
        with pymupdf.open(str(path)) as document:
            if page_number < 1 or page_number > len(document):
                raise HTTPException(
                    status_code=400,
                    detail=f"Page {page_number} does not exist in {filename}.",
                )
            page = document[page_number - 1]
            pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            result = _get_ocr_engine()(pixmap.tobytes("png"))
            return "\n".join(result.txts or []).strip()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read the PDF file: {filename}.",
        ) from exc


def get_pdf_page_count(filename: str) -> int:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")

    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
    if path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail=f"Not a PDF file: {filename}.")

    try:
        with pymupdf.open(str(path)) as document:
            return len(document)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read the PDF file: {filename}.",
        ) from exc


def render_pdf_page(filename: str, page_number: int, dpi: int = PREVIEW_DPI) -> bytes:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")

    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
    if path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail=f"Not a PDF file: {filename}.")

    try:
        with pymupdf.open(str(path)) as document:
            if page_number < 1 or page_number > len(document):
                raise HTTPException(
                    status_code=400,
                    detail=f"Page {page_number} does not exist in {filename}.",
                )
            page = document[page_number - 1]
            pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            return pixmap.tobytes("png")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read the PDF file: {filename}.",
        ) from exc
