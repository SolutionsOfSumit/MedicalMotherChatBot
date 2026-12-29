from pathlib import Path

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    files: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        cleaned_value = value.strip()
        if not cleaned_value:
            raise ValueError("Message must not be empty.")
        return cleaned_value

    @field_validator("files")
    @classmethod
    def files_must_be_safe_names(cls, value: list[str]) -> list[str]:
        cleaned_files = []
        for filename in value:
            name = filename.strip()
            if (
                not name
                or len(name) > 255
                or name in {".", ".."}
                or "/" in name
                or "\\" in name
                or "\x00" in name
                or Path(name).name != name
            ):
                raise ValueError("Invalid attachment filename.")
            cleaned_files.append(name)
        return cleaned_files


class SourcePreview(BaseModel):
    filename: str
    page: int | None = None
    kind: str


class ChatResponse(BaseModel):
    reply: str
    sources: list[str] = Field(default_factory=list)
    source_previews: list[SourcePreview] = Field(default_factory=list)
    show_inline_source: bool = False
    warnings: list[str] = Field(default_factory=list)
