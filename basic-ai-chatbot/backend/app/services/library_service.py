from fastapi import HTTPException

from app.config import UPLOAD_DIR
from app.services.image_service import is_image_filename
from app.services.pdf_service import get_pdf_page_count


def list_library_documents() -> list[dict]:
    if not UPLOAD_DIR.exists():
        return []

    try:
        paths = sorted(
            (entry for entry in UPLOAD_DIR.iterdir() if entry.is_file()),
            key=lambda entry: entry.name.lower(),
        )
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not read the document library. Please try again.",
        ) from exc

    documents = []
    for path in paths:
        kind = "file"
        page_count = None
        if path.suffix.lower() == ".pdf":
            kind = "pdf"
            try:
                page_count = get_pdf_page_count(path.name)
            except HTTPException:
                page_count = 0
        elif is_image_filename(path.name):
            kind = "image"

        try:
            size_bytes = path.stat().st_size
        except OSError:
            continue

        documents.append(
            {
                "filename": path.name,
                "kind": kind,
                "page_count": page_count,
                "size_bytes": size_bytes,
            }
        )
    return documents
