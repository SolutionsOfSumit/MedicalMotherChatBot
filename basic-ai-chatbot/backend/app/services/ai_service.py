import asyncio

import httpx
from fastapi import HTTPException, status

from app.config import AI_API_KEY, AI_API_URL, AI_MODEL
from app.services.image_service import extract_attached_images
from app.services.pdf_service import extract_attached_files_text

SYSTEM_PROMPT = (
    "You are a helpful, friendly assistant. "
    "Answer the user's question clearly and concisely."
)
SYSTEM_PROMPT_WITH_FILES = (
    "You are a helpful, friendly assistant. "
    "Answer the user's question clearly and concisely using the attached PDF content and images when relevant. "
    "For images, carefully read all visible text, numbers, labels, and visual details. "
    "If the answer is not in the attached files, say that the information was not found in the attached files."
)
REQUEST_TIMEOUT = httpx.Timeout(60.0, connect=10.0)


async def generate_reply(message: str, files: list[str] | None = None) -> str:
    if not AI_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured. Set AI_API_KEY in backend/.env and restart the server.",
        )

    attached_files = files or []
    attached_text = await asyncio.to_thread(extract_attached_files_text, attached_files)
    attached_images = await asyncio.to_thread(extract_attached_images, attached_files)

    if attached_images:
        system_prompt = SYSTEM_PROMPT_WITH_FILES
        content_parts = []
        if attached_text:
            content_parts.append(
                {"type": "text", "text": f"Attached PDF content:\n\n{attached_text}"}
            )
        for image in attached_images:
            content_parts.append(
                {"type": "text", "text": f"Attached image: {image['filename']}"}
            )
            content_parts.append(
                {"type": "image_url", "image_url": {"url": image["data_url"]}}
            )
        content_parts.append({"type": "text", "text": f"User question: {message}"})
        user_content = content_parts
    elif attached_text:
        system_prompt = SYSTEM_PROMPT_WITH_FILES
        user_content = (
            "Attached PDF content:\n\n"
            f"{attached_text}\n\n"
            f"User question: {message}"
        )
    else:
        system_prompt = SYSTEM_PROMPT
        user_content = message

    payload = {
        "model": AI_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    headers = {
        "Authorization": f"Bearer {AI_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            response = await client.post(AI_API_URL, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The AI service took too long to respond. Please try again.",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not reach the AI service. Please try again.",
        ) from exc

    if response.status_code in (401, 403):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI service rejected the API key. Check AI_API_KEY in backend/.env.",
        )

    if response.status_code == 429:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI service is rate-limited or out of quota. Please try again later.",
        )

    if response.is_error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"The AI service returned an error (HTTP {response.status_code}).",
        )

    try:
        reply = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI service returned an unexpected response.",
        ) from exc

    if not isinstance(reply, str) or not reply.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI service returned an empty response. Please try again.",
        )

    return reply.strip()
