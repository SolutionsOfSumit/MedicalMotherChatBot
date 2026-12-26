import asyncio

from fastapi import APIRouter

from app.schemas.calendar import CalendarDocument, CalendarResponse
from app.services.calendar_service import list_calendar_documents

router = APIRouter(tags=["calendar"])


@router.get("/calendar", response_model=CalendarResponse)
async def get_calendar() -> CalendarResponse:
    documents = await asyncio.to_thread(list_calendar_documents)
    return CalendarResponse(
        documents=[CalendarDocument(**document) for document in documents]
    )
