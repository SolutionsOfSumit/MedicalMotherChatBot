import json
import logging
import os
from pathlib import Path

from app.config import EXTRACTED_DIR

logger = logging.getLogger(__name__)


def _is_safe_filename(filename: str) -> bool:
    return bool(filename) and Path(filename).name == filename


def extraction_path(filename: str) -> Path | None:
    if not _is_safe_filename(filename):
        return None
    return EXTRACTED_DIR / f"{filename}.json"


def save_extraction_record(record: dict) -> None:
    filename = str(record.get("filename") or "")
    path = extraction_path(filename)
    if path is None:
        raise ValueError("Invalid extraction filename.")
    EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.tmp")
    payload = json.dumps(record, ensure_ascii=False, indent=2)
    temporary_path.write_text(payload, encoding="utf-8")
    os.replace(temporary_path, path)


def load_extraction_record(filename: str) -> dict | None:
    path = extraction_path(filename)
    if path is None or not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("Could not read extracted text for %s", filename)
        return None
    if not isinstance(record, dict):
        return None
    return record


def delete_extraction_record(filename: str) -> bool:
    path = extraction_path(filename)
    if path is None or not path.exists():
        return False
    try:
        path.unlink()
        return True
    except OSError:
        logger.warning("Could not delete extracted text for %s", filename)
        return False


def clear_extraction_records() -> int:
    if not EXTRACTED_DIR.exists():
        return 0
    removed = 0
    for entry in list(EXTRACTED_DIR.iterdir()):
        try:
            if entry.is_dir() and not entry.is_symlink():
                import shutil

                shutil.rmtree(entry)
            else:
                entry.unlink(missing_ok=True)
            removed += 1
        except OSError:
            logger.warning("Could not delete extracted text entry %s", entry.name)
    return removed
