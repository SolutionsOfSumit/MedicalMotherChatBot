from pydantic import BaseModel, Field


class LibraryDocument(BaseModel):
    filename: str
    kind: str
    page_count: int | None = None
    size_bytes: int


class LibraryResponse(BaseModel):
    documents: list[LibraryDocument] = Field(default_factory=list)
