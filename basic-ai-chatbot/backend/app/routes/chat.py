from fastapi import APIRouter

from app.schemas.chat import ChatRequest, ChatResponse
from app.services.ai_service import generate_reply_with_source_details

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    reply, sources, source_previews, show_inline_source, warnings = (
        await generate_reply_with_source_details(request.message, request.files)
    )
    return ChatResponse(
        reply=reply,
        sources=sources,
        source_previews=source_previews,
        show_inline_source=show_inline_source,
        warnings=warnings,
    )
