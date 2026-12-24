import asyncio

from fastapi import APIRouter

from app.schemas.library import LibraryDocument, LibraryResponse
from app.services.library_service import list_library_documents

router = APIRouter(tags=["library"])


@router.get("/library", response_model=LibraryResponse)
async def get_library() -> LibraryResponse:
    documents = await asyncio.to_thread(list_library_documents)
    return LibraryResponse(
        documents=[LibraryDocument(**document) for document in documents]
    )
