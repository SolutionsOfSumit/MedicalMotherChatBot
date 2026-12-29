from pydantic import BaseModel, Field


class LibraryDocument(BaseModel):
    filename: str
    kind: str
    page_count: int | None = None
    size_bytes: int
    extraction_status: str | None = None
    uncertain_pages: list[int] = Field(default_factory=list)


class LibraryResponse(BaseModel):
    documents: list[LibraryDocument] = Field(default_factory=list)


class DeleteLibraryDocumentResponse(BaseModel):
    message: str
    filename: str
    removed_chunks: int = 0
