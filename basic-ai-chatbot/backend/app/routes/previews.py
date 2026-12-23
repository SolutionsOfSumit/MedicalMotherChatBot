import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response

from app.config import UPLOAD_DIR
from app.services.image_service import get_image_preview
from app.services.pdf_service import render_pdf_page

router = APIRouter(tags=["previews"])

PREVIEW_CACHE_HEADERS = {"Cache-Control": "private, max-age=300"}


@router.get("/source-preview")
async def source_preview(
    filename: str = Query(..., min_length=1),
    page: int | None = Query(default=None, ge=1),
) -> Response:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")

    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")

    if path.suffix.lower() == ".pdf":
        content = await asyncio.to_thread(render_pdf_page, filename, page or 1)
        return Response(
            content=content,
            media_type="image/png",
            headers=PREVIEW_CACHE_HEADERS,
        )

    image_bytes, mime_type = await asyncio.to_thread(get_image_preview, filename)
    return Response(
        content=image_bytes,
        media_type=mime_type,
        headers=PREVIEW_CACHE_HEADERS,
    )


@router.get("/source-file")
async def source_file(filename: str = Query(..., min_length=1)) -> FileResponse:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid attachment filename.")

    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Attached file not found: {filename}.")
    if path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail=f"Not a PDF file: {filename}.")

    return FileResponse(
        path,
        media_type="application/pdf",
        headers={
            **PREVIEW_CACHE_HEADERS,
            "Content-Disposition": "inline",
        },
    )
