from pydantic import BaseModel


class ClearRagResponse(BaseModel):
    message: str
    cleared_chunks: int
    removed_files: int
