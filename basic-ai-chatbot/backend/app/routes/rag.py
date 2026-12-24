import asyncio

from fastapi import APIRouter

from app.schemas.rag import ClearRagResponse
from app.services.rag_service import clear_rag_information

router = APIRouter(tags=["rag"])


@router.delete("/rag", response_model=ClearRagResponse)
async def clear_rag() -> ClearRagResponse:
    cleared_chunks, removed_files = await asyncio.to_thread(clear_rag_information)
    return ClearRagResponse(
        message="All information was removed from RAG.",
        cleared_chunks=cleared_chunks,
        removed_files=removed_files,
    )
