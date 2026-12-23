import httpx
from fastapi import HTTPException, status

from app.config import AI_API_KEY, AI_EMBEDDING_MODEL, AI_EMBEDDING_URL

EMBEDDING_TIMEOUT = httpx.Timeout(60.0, connect=10.0)
EMBEDDING_BATCH_SIZE = 16


def _request_embeddings(texts: list[str]) -> list[list[float]]:
    headers = {
        "Authorization": f"Bearer {AI_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {"model": AI_EMBEDDING_MODEL, "input": texts}

    try:
        with httpx.Client(timeout=EMBEDDING_TIMEOUT) as client:
            response = client.post(AI_EMBEDDING_URL, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The AI embedding service took too long to respond. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach the AI embedding service. Please try again.",
        ) from exc

    if response.status_code in (401, 403):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI embedding service rejected the API key. Check AI_API_KEY in backend/.env.",
        )

    if response.status_code == 429:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI embedding service is rate-limited or out of quota. Please try again later.",
        )

    if response.is_error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"The AI embedding service returned an error (HTTP {response.status_code}).",
        )

    try:
        data = response.json()["data"]
        if not isinstance(data, list):
            raise TypeError
        if all(
            isinstance(item, dict) and isinstance(item.get("index"), int)
            for item in data
        ):
            data = sorted(data, key=lambda item: item["index"])
        embeddings = [item["embedding"] for item in data]
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI embedding service returned an unexpected response.",
        ) from exc

    if (
        not isinstance(embeddings, list)
        or len(embeddings) != len(texts)
        or not all(
            isinstance(vector, list)
            and vector
            and all(
                isinstance(value, (int, float)) and not isinstance(value, bool)
                for value in vector
            )
            for vector in embeddings
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI embedding service returned an unexpected response.",
        )

    dimensions = len(embeddings[0])
    if any(len(vector) != dimensions for vector in embeddings):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI embedding service returned inconsistent embedding sizes.",
        )

    return embeddings


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if not AI_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured. Set AI_API_KEY in backend/.env and restart the server.",
        )

    embeddings = []
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[start : start + EMBEDDING_BATCH_SIZE]
        embeddings.extend(_request_embeddings(batch))
    return embeddings
