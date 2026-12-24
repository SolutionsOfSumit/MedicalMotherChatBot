import asyncio

from fastapi import APIRouter

from app.schemas.library import (
    DeleteLibraryDocumentResponse,
    LibraryDocument,
    LibraryResponse,
)
from app.services.library_service import (
    delete_library_document,
    list_library_documents,
)

router = APIRouter(tags=["library"])


@router.get("/library", response_model=LibraryResponse)
async def get_library() -> LibraryResponse:
    documents = await asyncio.to_thread(list_library_documents)
    return LibraryResponse(
        documents=[LibraryDocument(**document) for document in documents]
    )


@router.delete("/library/{filename}", response_model=DeleteLibraryDocumentResponse)
async def delete_library_document_endpoint(
    filename: str,
) -> DeleteLibraryDocumentResponse:
    result = await asyncio.to_thread(delete_library_document, filename)
    return DeleteLibraryDocumentResponse(**result)
