import asyncio
import re

from fastapi import HTTPException, status

from app.config import AI_API_KEY
from app.services.ai_client import request_chat_completion
from app.services.image_service import extract_attached_images
from app.services.rag_service import (
    collect_source_warnings,
    ensure_files_ingested,
    generate_grounded_answer,
    retrieve_context_with_source_previews,
)

SYSTEM_PROMPT = (
    "You are a helpful, friendly assistant. "
    "Answer the user's question clearly and concisely."
)
SYSTEM_PROMPT_WITH_FILES = (
    "You are a helpful, friendly assistant. "
    "Answer the user's question clearly and concisely using the attached images and "
    "the retrieved excerpts from uploaded documents when they are relevant. "
    "For attached images, carefully read all visible text, numbers, labels, and visual details. "
    "For retrieved excerpts, rely only on the provided text and do not invent details. "
    "If the question is about the uploaded documents and the answer is not in the provided "
    "excerpts or images, say that the information was not found in the uploaded documents."
)
SHOW_SOURCE_PATTERN = re.compile(
    r"\b(?:show|display|open|view|give)\b(?:\s+\w+){0,4}\s+"
    r"(?:sources?|citations?|pdf|image|document)\b",
    re.IGNORECASE,
)
SHOW_SOURCE_REPLY = "Here is the source from the uploaded documents."
SHOW_SOURCE_UNAVAILABLE_REPLY = (
    "No uploaded document source is available to show yet. Upload a PDF or image first."
)


def is_show_source_request(message: str) -> bool:
    return bool(SHOW_SOURCE_PATTERN.search(message or ""))


def _merge_sources(*source_groups: list[str]) -> list[str]:
    sources = []
    seen = set()
    for group in source_groups:
        for filename in group:
            if filename and filename not in seen:
                seen.add(filename)
                sources.append(filename)
    return sources


def _merge_previews(*preview_groups: list[dict]) -> list[dict]:
    previews = []
    seen = set()
    for group in preview_groups:
        for preview in group:
            if not preview:
                continue
            filename = str(preview.get("filename") or "").strip()
            if not filename:
                continue
            kind = str(preview.get("kind") or "pdf").strip().lower()
            page = None
            if kind == "pdf":
                try:
                    page = int(preview.get("page") or 1)
                except (TypeError, ValueError):
                    page = 1
                page = max(page, 1)
            else:
                kind = "image"
            key = (filename, page, kind)
            if key in seen:
                continue
            seen.add(key)
            previews.append({"filename": filename, "page": page, "kind": kind})
    return previews


async def generate_reply_with_source_details(
    message: str, files: list[str] | None = None
) -> tuple[str, list[str], list[dict], bool, list[str]]:
    if not AI_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured. Set AI_API_KEY in backend/.env and restart the server.",
        )

    attached_files = files or []
    if attached_files:
        await asyncio.to_thread(ensure_files_ingested, attached_files)

    attached_images = await asyncio.to_thread(extract_attached_images, attached_files)
    retrieved_context, retrieved_sources, retrieved_previews = await asyncio.to_thread(
        retrieve_context_with_source_previews, message, attached_files
    )

    if is_show_source_request(message):
        image_previews = [
            {"filename": image["filename"], "page": None, "kind": "image"}
            for image in attached_images
        ]
        sources = _merge_sources(
            [image["filename"] for image in attached_images], retrieved_sources
        )
        previews = _merge_previews(image_previews, retrieved_previews)
        warnings = await asyncio.to_thread(collect_source_warnings, previews)
        if previews:
            return SHOW_SOURCE_REPLY, sources, previews, True, warnings
        return SHOW_SOURCE_UNAVAILABLE_REPLY, sources, previews, False, warnings

    if attached_images:
        image_previews = [
            {"filename": image["filename"], "page": None, "kind": "image"}
            for image in attached_images
        ]
        sources = _merge_sources(
            [image["filename"] for image in attached_images], retrieved_sources
        )
        previews = _merge_previews(image_previews, retrieved_previews)
        warnings = await asyncio.to_thread(collect_source_warnings, previews)
        system_prompt = SYSTEM_PROMPT_WITH_FILES
        content_parts = []
        if retrieved_context:
            content_parts.append(
                {
                    "type": "text",
                    "text": f"Retrieved excerpts from uploaded documents:\n\n{retrieved_context}",
                }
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
    elif retrieved_context:
        warnings = await asyncio.to_thread(
            collect_source_warnings, retrieved_previews
        )
        reply = await asyncio.to_thread(
            generate_grounded_answer, message, retrieved_context
        )
        return reply, retrieved_sources, retrieved_previews, False, warnings
    else:
        sources = []
        previews = []
        warnings = []
        system_prompt = SYSTEM_PROMPT
        user_content = message

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    reply = await asyncio.to_thread(request_chat_completion, messages)
    return reply, sources, previews, False, warnings


async def generate_reply_with_source_previews(
    message: str, files: list[str] | None = None
) -> tuple[str, list[str], list[dict]]:
    reply, sources, previews, _, _ = await generate_reply_with_source_details(
        message, files
    )
    return reply, sources, previews


async def generate_reply_with_sources(
    message: str, files: list[str] | None = None
) -> tuple[str, list[str]]:
    reply, sources, _, _, _ = await generate_reply_with_source_details(message, files)
    return reply, sources


async def generate_reply(message: str, files: list[str] | None = None) -> str:
    reply, _ = await generate_reply_with_sources(message, files)
    return reply
