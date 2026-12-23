from fastapi import APIRouter

from app.schemas.chat import ChatRequest, ChatResponse
from app.services.ai_service import generate_reply_with_sources

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    reply, sources = await generate_reply_with_sources(request.message, request.files)
    return ChatResponse(reply=reply, sources=sources)
