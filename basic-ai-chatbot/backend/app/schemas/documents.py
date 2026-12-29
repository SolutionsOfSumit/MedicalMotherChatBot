from pydantic import BaseModel, Field


class UncertainSegment(BaseModel):
    text: str
    reason: str
    critical: bool = False
    categories: list[str] = Field(default_factory=list)


class Correction(BaseModel):
    original: str
    corrected: str
    reason: str = ""


class RejectedCorrection(Correction):
    blocked_categories: list[str] = Field(default_factory=list)


class ExtractedPage(BaseModel):
    page: int | None = None
    method: str
    text: str
    handwritten: bool = False
    uncertain_segments: list[UncertainSegment] = Field(default_factory=list)
    corrections: list[Correction] = Field(default_factory=list)
    rejected_corrections: list[RejectedCorrection] = Field(default_factory=list)
    needs_review: bool = False
    verified: bool = False
    verified_at: str | None = None
    extraction_error: str | None = None
    truncated: bool = False


class ManualEdit(BaseModel):
    page: int | None = None
    edited_at: str
    previous_text: str
    new_text: str
    verified: bool


class ExtractionResponse(BaseModel):
    filename: str
    kind: str
    page_count: int | None = None
    status: str
    extracted_at: str
    updated_at: str | None = None
    truncated: bool = False
    pages: list[ExtractedPage] = Field(default_factory=list)
    manual_edits: list[ManualEdit] = Field(default_factory=list)


class PageUpdate(BaseModel):
    page: int | None = None
    text: str = Field(default="", max_length=100000)
    verified: bool = False


class ExtractionUpdateRequest(BaseModel):
    pages: list[PageUpdate] = Field(min_length=1, max_length=100)


class ExtractionUpdateResponse(ExtractionResponse):
    message: str
    reindexed_chunks: int = 0
