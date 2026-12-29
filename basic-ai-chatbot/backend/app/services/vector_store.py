import logging
import threading

import chromadb
from chromadb.config import Settings

from app.config import CHROMA_DIR

COLLECTION_NAME = "documents"

logging.getLogger("chromadb").setLevel(logging.WARNING)

_client = None
_lock = threading.Lock()


def _get_client():
    global _client
    if _client is None:
        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=str(CHROMA_DIR),
            settings=Settings(anonymized_telemetry=False),
        )
    return _client


def _get_collection():
    with _lock:
        return _get_client().get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )


def count_chunks() -> int:
    return _get_collection().count()


def clear_all_chunks() -> int:
    global _client
    with _lock:
        if _client is None and not CHROMA_DIR.exists():
            return 0
        client = _get_client()
        collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        count = collection.count()
        if count:
            client.delete_collection(COLLECTION_NAME)
            client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
        return count


def delete_file_chunks(filename: str) -> int:
    with _lock:
        if _client is None and not CHROMA_DIR.exists():
            return 0
        client = _get_client()
        collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        matching = collection.get(
            where={"filename": filename},
            include=["metadatas"],
        )
        count = len(matching.get("ids") or [])
        if count:
            collection.delete(where={"filename": filename})
        return count


def has_file(filename: str) -> bool:
    result = _get_collection().get(
        where={"filename": filename},
        limit=1,
        include=["metadatas"],
    )
    return bool(result.get("ids"))


def get_all_file_texts() -> dict[str, str]:
    """Join each indexed document's chunks in chunk order."""
    if _client is None and not CHROMA_DIR.exists():
        return {}
    collection = _get_collection()
    if collection.count() == 0:
        return {}
    result = collection.get(include=["documents", "metadatas"])
    documents = result.get("documents") or []
    metadatas = result.get("metadatas") or []
    chunks_by_file: dict[str, list[tuple[int, str]]] = {}
    for document, metadata in zip(documents, metadatas):
        metadata = metadata or {}
        filename = metadata.get("filename")
        if not isinstance(filename, str) or not filename:
            continue
        try:
            chunk_index = int(metadata.get("chunk_index", 0))
        except (TypeError, ValueError):
            chunk_index = 0
        chunks_by_file.setdefault(filename, []).append(
            (chunk_index, document or "")
        )

    texts: dict[str, str] = {}
    for filename, chunks in chunks_by_file.items():
        chunks.sort(key=lambda item: item[0])
        texts[filename] = "\n".join(text for _, text in chunks if text)
    return texts


def replace_file_chunks(
    filename: str,
    source_type: str,
    chunks: list[str],
    embeddings: list[list[float]],
    pages: list[int | None] | None = None,
    extras: list[dict] | None = None,
) -> None:
    if pages is not None and len(pages) != len(chunks):
        raise ValueError("pages must match chunks length")
    if extras is not None and len(extras) != len(chunks):
        raise ValueError("extras must match chunks length")

    metadatas = []
    for index in range(len(chunks)):
        metadata = {
            "filename": filename,
            "chunk_index": index,
            "source_type": source_type,
        }
        if pages is not None and pages[index] is not None:
            metadata["page"] = int(pages[index])
        if extras is not None:
            extra = extras[index] or {}
            for key in ("uncertain", "verified"):
                if key in extra and extra[key] is not None:
                    metadata[key] = int(bool(extra[key]))
            if extra.get("extraction_method"):
                metadata["extraction_method"] = str(extra["extraction_method"])[:32]
        metadatas.append(metadata)

    collection = _get_collection()
    collection.delete(where={"filename": filename})
    collection.add(
        ids=[f"{filename}::{index}" for index in range(len(chunks))],
        documents=chunks,
        embeddings=embeddings,
        metadatas=metadatas,
    )


def query_chunks(
    embedding: list[float],
    top_k: int,
    where: dict | None = None,
) -> list[dict]:
    collection = _get_collection()
    if where is None:
        available = collection.count()
    else:
        matching = collection.get(where=where, include=["metadatas"])
        available = len(matching.get("ids", []))

    if available == 0:
        return []

    result = collection.query(
        query_embeddings=[embedding],
        n_results=min(top_k, available),
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    documents = (result.get("documents") or [[]])[0]
    metadatas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]

    return [
        {
            "text": document,
            "filename": metadata.get("filename", ""),
            "chunk_index": metadata.get("chunk_index", 0),
            "source_type": metadata.get("source_type", ""),
            "page": metadata.get("page"),
            "uncertain": bool(metadata.get("uncertain")),
            "verified": bool(metadata.get("verified")),
            "extraction_method": metadata.get("extraction_method", ""),
            "distance": distance,
        }
        for document, metadata, distance in zip(documents, metadatas, distances)
    ]
