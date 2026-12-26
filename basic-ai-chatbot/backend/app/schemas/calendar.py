from pydantic import BaseModel, Field


class CalendarDocument(BaseModel):
    filename: str
    kind: str
    page_count: int | None = None
    size_bytes: int
    document_date: str | None = None


class CalendarResponse(BaseModel):
    documents: list[CalendarDocument] = Field(default_factory=list)
