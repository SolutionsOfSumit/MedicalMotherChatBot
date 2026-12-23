import logging
from pathlib import Path

from fastapi import HTTPException

from app.config import UPLOAD_DIR
from app.services.chunking_service import chunk_text
from app.services.embedding_service import embed_texts
from app.services.image_service import extract_attached_images
from app.services.pdf_service import extract_attached_files_text
from app.services.vector_store import (
    count_chunks,
    has_file,
    query_chunks,
    replace_file_chunks,
)
from app.services.vision_service import extract_image_information

TOP_K = 10
MAX_RETRIEVED_CHARS = 12000

logger = logging.getLogger(__name__)


def _validate_filename(filename: str) -> None:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")


def _extract_pdf_text(filename: str) -> str:
    text = extract_attached_files_text([filename])
    header = f"--- {filename} ---\n"
    if text.startswith(header):
        text = text[len(header) :]
    return text.replace("\n\n[PDF content truncated]", "").strip()


def _extract_file_content(filename: str) -> tuple[str, str] | None:
    path = UPLOAD_DIR / filename
    if path.suffix.lower() == ".pdf":
        return _extract_pdf_text(filename), "pdf"

    images = extract_attached_images([filename])
    if not images:
        return None
    return extract_image_information(images[0]).strip(), "image"


def ingest_file(filename: str) -> int:
    _validate_filename(filename)
    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
    if has_file(filename):
        return 0

    content = _extract_file_content(filename)
    if content is None:
        return 0

    text, source_type = content
    chunks = chunk_text(text)
    if not chunks:
        return 0

    embeddings = embed_texts(chunks)
    try:
        replace_file_chunks(filename, source_type, chunks, embeddings)
    except Exception as exc:
        logger.exception("Could not store chunks for %s", filename)
        raise HTTPException(
            status_code=500,
            detail="Could not store the document for retrieval. Please try again.",
        ) from exc
    return len(chunks)


def ensure_files_ingested(filenames: list[str]) -> None:
    for filename in filenames:
        ingest_file(filename)


def retrieve_context(query: str, filenames: list[str] | None = None) -> str:
    try:
        if count_chunks() == 0:
            return ""
    except Exception as exc:
        logger.exception("Could not read the vector store")
        raise HTTPException(
            status_code=500,
            detail="Could not search the uploaded documents. Please try again.",
        ) from exc

    query_embedding = embed_texts([query])[0]
    where = {"filename": {"$in": filenames}} if filenames else None

    try:
        results = query_chunks(query_embedding, TOP_K, where)
    except Exception as exc:
        logger.exception("Could not search the vector store")
        raise HTTPException(
            status_code=500,
            detail="Could not search the uploaded documents. Please try again.",
        ) from exc

    sections = []
    remaining = MAX_RETRIEVED_CHARS
    for result in results:
        text = result["text"].strip()
        if not text:
            continue
        if len(text) > remaining:
            text = text[:remaining].rstrip()
        if not text:
            break
        sections.append(
            f"--- {result['filename']} (chunk {result['chunk_index']}) ---\n{text}"
        )
        remaining -= len(text)
        if remaining <= 0:
            break

    return "\n\n".join(sections)
