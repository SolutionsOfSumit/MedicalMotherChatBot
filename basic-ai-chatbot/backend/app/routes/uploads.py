import asyncio
import logging
import re
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from app.config import UPLOAD_DIR
from app.schemas.upload import UploadResponse
from app.services.extraction_store import delete_extraction_record
from app.services.rag_service import ingest_file
from app.services.vector_store import delete_file_chunks

router = APIRouter(tags=["uploads"])
logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
INGESTION_POLL_INTERVAL = 0.25
UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _safe_filename(filename: str | None) -> str:
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = UNSAFE_FILENAME_CHARS.sub("_", name).strip(" .")
    if not name:
        raise HTTPException(status_code=400, detail="The uploaded file has an invalid name.")
    return name[:200]


def _unique_destination(filename: str) -> Path:
    destination = UPLOAD_DIR / filename
    stem = destination.stem or "file"
    suffix = destination.suffix
    counter = 1
    while destination.exists():
        destination = UPLOAD_DIR / f"{stem}_{counter}{suffix}"
        counter += 1
    return destination


async def _discard_cancelled_upload(filename: str) -> None:
    try:
        await asyncio.to_thread(delete_file_chunks, filename)
    except Exception:
        logger.warning("Could not remove chunks for cancelled upload %s", filename)
    try:
        (UPLOAD_DIR / filename).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove cancelled uploaded file %s", filename)
    delete_extraction_record(filename)


def _consume_task_exception(task: asyncio.Task) -> None:
    if not task.cancelled():
        task.exception()


async def _ingest_upload(request: Request, filename: str) -> bool:
    """Index an upload, discarding it when the client cancels mid-request."""
    if await request.is_disconnected():
        await _discard_cancelled_upload(filename)
        return False

    task = asyncio.create_task(asyncio.to_thread(ingest_file, filename))
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=INGESTION_POLL_INTERVAL)
            if not task.done() and await request.is_disconnected():
                try:
                    await task
                except Exception:
                    pass
                await _discard_cancelled_upload(filename)
                return False

        try:
            task.result()
        except Exception as exc:
            logger.warning("Could not index uploaded file %s: %s", filename, exc)
        return True
    finally:
        if not task.done():
            task.add_done_callback(_consume_task_exception)


@router.post("/upload", response_model=UploadResponse)
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    allow_duplicate: bool = Form(default=False),
) -> UploadResponse:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_filename = _safe_filename(file.filename)
    existing_path = UPLOAD_DIR / safe_filename

    if existing_path.exists() and not allow_duplicate:
        suggested_filename = _unique_destination(safe_filename).name
        await file.close()
        raise HTTPException(
            status_code=409,
            detail={
                "code": "duplicate_file",
                "message": (
                    f'A file named "{safe_filename}" already exists in the database.'
                ),
                "filename": safe_filename,
                "suggested_filename": suggested_filename,
            },
        )

    destination = _unique_destination(safe_filename)
    size = 0

    try:
        with destination.open("wb") as output:
            while chunk := await file.read(CHUNK_SIZE):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=(
                            "The file is too large. "
                            f"Maximum size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
                        ),
                    )
                output.write(chunk)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=500,
            detail="Could not save the uploaded file.",
        ) from exc
    finally:
        await file.close()

    if size == 0:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    try:
        await _ingest_upload(request, destination.name)
    except Exception as exc:
        logger.warning("Could not index uploaded file %s: %s", destination.name, exc)

    return UploadResponse(
        message=f"File uploaded successfully: {destination.name}",
        filename=destination.name,
    )
