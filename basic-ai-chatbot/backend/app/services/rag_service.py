import logging
import shutil
from pathlib import Path

from fastapi import HTTPException

from app.config import UPLOAD_DIR
from app.services.ai_client import request_chat_completion
from app.services.chunking_service import chunk_text
from app.services.embedding_service import embed_texts
from app.services.image_service import extract_attached_images
from app.services.pdf_service import extract_pdf_pages
from app.services.vector_store import (
    clear_all_chunks,
    count_chunks,
    has_file,
    query_chunks,
    replace_file_chunks,
)
from app.services.vision_service import extract_image_information

TOP_K = 10
MAX_RETRIEVED_CHARS = 12000

QA_SYSTEM_PROMPT = (
    "You are a helpful document question-answering assistant. "
    "Answer questions about the uploaded documents using only the retrieved document context below, "
    "and do not invent details that are not supported by it. "
    "If the question is about the uploaded documents and the context does not contain the answer, "
    "explicitly acknowledge that the uploaded documents do not contain the answer. "
    "For general questions unrelated to the documents, answer normally."
)
NO_CONTEXT_ANSWER = (
    "I could not find any relevant information in the uploaded documents to answer that question."
)

logger = logging.getLogger(__name__)


def _validate_filename(filename: str) -> None:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")


def _extract_pdf_chunks(filename: str) -> tuple[list[str], list[int | None]]:
    chunks: list[str] = []
    pages: list[int | None] = []
    for page_number, page_text in extract_pdf_pages(filename):
        for chunk in chunk_text(page_text):
            chunks.append(chunk)
            pages.append(page_number)
    return chunks, pages


def _extract_file_chunks(
    filename: str,
) -> tuple[str, list[str], list[int | None]] | None:
    path = UPLOAD_DIR / filename
    if path.suffix.lower() == ".pdf":
        chunks, pages = _extract_pdf_chunks(filename)
        return "pdf", chunks, pages

    images = extract_attached_images([filename])
    if not images:
        return None
    text = extract_image_information(images[0]).strip()
    chunks = chunk_text(text)
    return "image", chunks, [None] * len(chunks)


def ingest_file(filename: str) -> int:
    _validate_filename(filename)
    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
    if has_file(filename):
        return 0

    content = _extract_file_chunks(filename)
    if content is None:
        return 0

    source_type, chunks, pages = content
    if not chunks:
        return 0

    embeddings = embed_texts(chunks)
    try:
        replace_file_chunks(
            filename, source_type, chunks, embeddings, pages=pages
        )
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


def clear_rag_information() -> tuple[int, int]:
    try:
        cleared_chunks = clear_all_chunks()
    except Exception as exc:
        logger.exception("Could not clear the vector store")
        raise HTTPException(
            status_code=500,
            detail="Could not remove information from RAG. Please try again.",
        ) from exc

    removed_files = 0
    try:
        if UPLOAD_DIR.exists():
            for entry in list(UPLOAD_DIR.iterdir()):
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry)
                else:
                    entry.unlink(missing_ok=True)
                removed_files += 1
    except OSError as exc:
        logger.exception("Could not remove uploaded files")
        raise HTTPException(
            status_code=500,
            detail="Could not remove all uploaded files from the system. Please try again.",
        ) from exc

    return cleared_chunks, removed_files


def _source_preview(result: dict) -> dict | None:
    filename = str(result.get("filename") or "").strip()
    if not filename:
        return None
    source_type = str(result.get("source_type") or "").strip().lower()
    kind = "pdf" if source_type == "pdf" or filename.lower().endswith(".pdf") else "image"
    if kind != "pdf":
        return {"filename": filename, "page": None, "kind": "image"}
    raw_page = result.get("page")
    try:
        page = int(raw_page) if raw_page is not None else 1
    except (TypeError, ValueError):
        page = 1
    return {"filename": filename, "page": max(page, 1), "kind": "pdf"}


def retrieve_context_with_source_previews(
    query: str, filenames: list[str] | None = None
) -> tuple[str, list[str], list[dict]]:
    try:
        if count_chunks() == 0:
            return "", [], []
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
    sources = []
    previews = []
    seen_previews = set()
    remaining = MAX_RETRIEVED_CHARS
    for result in results:
        text = result["text"].strip()
        if not text:
            continue
        if len(text) > remaining:
            text = text[:remaining].rstrip()
        if not text:
            break
        filename = result["filename"].strip()
        sections.append(f"--- {filename} (chunk {result['chunk_index']}) ---\n{text}")
        if filename and filename not in sources:
            sources.append(filename)
        preview = _source_preview(result)
        if preview is not None:
            key = (preview["filename"], preview["page"], preview["kind"])
            if key not in seen_previews:
                seen_previews.add(key)
                previews.append(preview)
        remaining -= len(text)
        if remaining <= 0:
            break

    return "\n\n".join(sections), sources, previews


def retrieve_context_with_sources(
    query: str, filenames: list[str] | None = None
) -> tuple[str, list[str]]:
    context, sources, _ = retrieve_context_with_source_previews(query, filenames)
    return context, sources


def retrieve_context(query: str, filenames: list[str] | None = None) -> str:
    return retrieve_context_with_sources(query, filenames)[0]


def generate_grounded_answer(question: str, context: str) -> str:
    context = context.strip()
    if not context:
        return NO_CONTEXT_ANSWER

    messages = [
        {"role": "system", "content": QA_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Retrieved document context:\n\n{context}\n\n"
                f"User question: {question}"
            ),
        },
    ]
    return request_chat_completion(messages)


def answer_question_with_source_previews(
    question: str, filenames: list[str] | None = None
) -> tuple[str, list[str], list[dict]]:
    context, sources, previews = retrieve_context_with_source_previews(
        question, filenames
    )
    return generate_grounded_answer(question, context), sources, previews


def answer_question_with_sources(
    question: str, filenames: list[str] | None = None
) -> tuple[str, list[str]]:
    reply, sources, _ = answer_question_with_source_previews(question, filenames)
    return reply, sources


def answer_question(question: str, filenames: list[str] | None = None) -> str:
    return answer_question_with_sources(question, filenames)[0]
