import asyncio

from fastapi import APIRouter

from app.schemas.documents import (
    ExtractionResponse,
    ExtractionUpdateRequest,
    ExtractionUpdateResponse,
)
from app.services.rag_service import (
    get_document_extraction,
    update_document_extraction,
)

router = APIRouter(tags=["documents"])


@router.get(
    "/documents/{filename}/extraction",
    response_model=ExtractionResponse,
)
async def get_extraction_endpoint(filename: str) -> ExtractionResponse:
    record = await asyncio.to_thread(get_document_extraction, filename)
    return ExtractionResponse(**record)


@router.put(
    "/documents/{filename}/extraction",
    response_model=ExtractionUpdateResponse,
)
async def update_extraction_endpoint(
    filename: str, request: ExtractionUpdateRequest
) -> ExtractionUpdateResponse:
    page_updates = [page.model_dump() for page in request.pages]
    record, reindexed_chunks = await asyncio.to_thread(
        update_document_extraction, filename, page_updates
    )
    message = (
        f"Extracted text saved and re-indexed ({reindexed_chunks} chunks)."
    )
    return ExtractionUpdateResponse(
        message=message, reindexed_chunks=reindexed_chunks, **record
    )
