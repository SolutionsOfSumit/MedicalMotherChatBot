import logging
import shutil
from pathlib import Path

from fastapi import HTTPException

from app.config import UPLOAD_DIR
from app.services.ai_client import request_chat_completion
from app.services.document_pipeline import (
    _now_iso,
    build_chunks_from_record,
    collect_source_warnings,
    compute_document_status,
    ensure_extraction_record,
)
from app.services.embedding_service import embed_texts
from app.services.extraction_store import (
    clear_extraction_records,
    save_extraction_record,
)
from app.services.vector_store import (
    clear_all_chunks,
    count_chunks,
    delete_file_chunks,
    has_file,
    query_chunks,
    replace_file_chunks,
)

TOP_K = 10
MAX_RETRIEVED_CHARS = 12000

QA_SYSTEM_PROMPT = (
    "You are a helpful document question-answering assistant. "
    "Answer questions about the uploaded documents using only the retrieved document context below, "
    "and do not invent details that are not supported by it. "
    "If the question is about the uploaded documents and the context does not contain the answer, "
    "explicitly acknowledge that the uploaded documents do not contain the answer. "
    "If an excerpt contains unverified or uncertain text (for example flagged handwriting), "
    "say clearly that the value is unverified and must be checked manually; never guess or "
    "silently correct medication names, dosages, dates, or INR values. "
    "For general questions unrelated to the documents, answer normally."
)
NO_CONTEXT_ANSWER = (
    "I could not find any relevant information in the uploaded documents to answer that question."
)

logger = logging.getLogger(__name__)


def _validate_filename(filename: str) -> None:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")


def index_extraction_record(filename: str, record: dict) -> int:
    source_type, chunks, pages, extras = build_chunks_from_record(record)
    if not chunks:
        try:
            delete_file_chunks(filename)
        except Exception as exc:
            logger.exception("Could not clear chunks for %s", filename)
            raise HTTPException(
                status_code=500,
                detail="Could not store the document for retrieval. Please try again.",
            ) from exc
        return 0

    embeddings = embed_texts(chunks)
    try:
        replace_file_chunks(
            filename, source_type, chunks, embeddings, pages=pages, extras=extras
        )
    except Exception as exc:
        logger.exception("Could not store chunks for %s", filename)
        raise HTTPException(
            status_code=500,
            detail="Could not store the document for retrieval. Please try again.",
        ) from exc
    return len(chunks)


def ingest_file(filename: str) -> int:
    _validate_filename(filename)
    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
    if has_file(filename):
        return 0

    record = ensure_extraction_record(filename)
    if record is None:
        return 0
    return index_extraction_record(filename, record)


def ensure_files_ingested(filenames: list[str]) -> None:
    for filename in filenames:
        ingest_file(filename)


def get_document_extraction(filename: str) -> dict:
    _validate_filename(filename)
    record = ensure_extraction_record(filename)
    if record is None:
        raise HTTPException(
            status_code=400,
            detail="Text extraction is only available for PDF and image files.",
        )
    return record


def update_document_extraction(filename: str, page_updates: list[dict]) -> tuple[dict, int]:
    _validate_filename(filename)
    record = ensure_extraction_record(filename)
    if record is None:
        raise HTTPException(
            status_code=400,
            detail="Text extraction is only available for PDF and image files.",
        )

    pages = record.get("pages") or []
    pages_by_key = {page.get("page"): page for page in pages}
    seen_keys: set = set()
    for update in page_updates:
        target_page = update.get("page")
        if target_page in seen_keys:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate update for page {target_page}.",
            )
        seen_keys.add(target_page)
        page = pages_by_key.get(target_page)
        if page is None:
            raise HTTPException(
                status_code=400,
                detail=f"Page {target_page} does not exist in {filename}.",
            )

        new_text = (
            str(update.get("text") or "")
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .strip()
        )
        verified = bool(update.get("verified"))
        previous_text = str(page.get("text") or "")
        previous_verified = bool(page.get("verified"))
        if new_text != previous_text or verified != previous_verified:
            record.setdefault("manual_edits", []).append(
                {
                    "page": page.get("page"),
                    "edited_at": _now_iso(),
                    "previous_text": previous_text,
                    "new_text": new_text,
                    "verified": verified,
                }
            )
            page["text"] = new_text
            page["verified"] = verified
            page["verified_at"] = _now_iso() if verified else None
            if verified:
                page["needs_review"] = False
            else:
                page["needs_review"] = bool(page.get("uncertain_segments"))

    record["status"] = compute_document_status(pages)
    record["updated_at"] = _now_iso()

    save_extraction_record(record)
    try:
        reindexed_chunks = index_extraction_record(filename, record)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Could not re-index %s after extraction update", filename)
        raise HTTPException(
            status_code=500,
            detail="Could not update the document search index. Please try again.",
        ) from exc
    return record, reindexed_chunks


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

    try:
        clear_extraction_records()
    except Exception as exc:
        logger.exception("Could not clear extracted text store")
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


def _section_page(result: dict) -> int | None:
    source_type = str(result.get("source_type") or "").strip().lower()
    filename = str(result.get("filename") or "").strip()
    if source_type != "pdf" and not filename.lower().endswith(".pdf"):
        return None
    raw_page = result.get("page")
    try:
        return max(int(raw_page), 1) if raw_page is not None else 1
    except (TypeError, ValueError):
        return 1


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
        page = _section_page(result)
        if page is not None:
            header = f"--- {filename} (page {page}, chunk {result['chunk_index']}) ---"
        else:
            header = f"--- {filename} (chunk {result['chunk_index']}) ---"
        sections.append(f"{header}\n{text}")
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
