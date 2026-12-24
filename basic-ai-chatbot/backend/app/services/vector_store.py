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


def replace_file_chunks(
    filename: str,
    source_type: str,
    chunks: list[str],
    embeddings: list[list[float]],
    pages: list[int | None] | None = None,
) -> None:
    if pages is not None and len(pages) != len(chunks):
        raise ValueError("pages must match chunks length")

    metadatas = []
    for index in range(len(chunks)):
        metadata = {
            "filename": filename,
            "chunk_index": index,
            "source_type": source_type,
        }
        if pages is not None and pages[index] is not None:
            metadata["page"] = int(pages[index])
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
            "distance": distance,
        }
        for document, metadata, distance in zip(documents, metadatas, distances)
    ]
