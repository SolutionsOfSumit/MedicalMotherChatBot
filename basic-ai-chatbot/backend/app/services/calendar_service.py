import logging
import re
from datetime import date

from fastapi import HTTPException

from app.services.library_service import list_library_documents
from app.services.vector_store import get_all_file_texts

logger = logging.getLogger(__name__)

MONTH_NUMBERS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

_MONTH_PATTERN = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)"
)
_ISO_DATE_PATTERN = re.compile(
    r"(?<!\d)(?P<year>(?:19|20)\d{2})[-/.](?P<month>0?[1-9]|1[0-2])"
    r"[-/.](?P<day>0?[1-9]|[12]\d|3[01])(?!\d)"
)
_NUMERIC_DATE_PATTERN = re.compile(
    r"(?<!\d)(?P<first>0?[1-9]|[12]\d|3[01])[/.-]"
    r"(?P<second>0?[1-9]|[12]\d|3[01])[/.-](?P<year>\d{4}|\d{2})(?!\d)"
)
_MONTH_FIRST_PATTERN = re.compile(
    rf"\b(?P<month>{_MONTH_PATTERN})\.?\s+(?P<day>\d{{1,2}})"
    r"(?:st|nd|rd|th)?(?:\s*,\s*|\s+)(?P<year>\d{4}|\d{2})\b",
    re.IGNORECASE,
)
_DAY_FIRST_PATTERN = re.compile(
    rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?[\s./-]+(?P<month>{_MONTH_PATTERN})"
    r"\.?[\s,./-]+(?P<year>\d{4}|\d{2})\b",
    re.IGNORECASE,
)

_DOB_PATTERN = re.compile(
    r"\b(?:dob|d\.?o\.?b\.?|date of birth|birth\s*date|born(?:\s+on)?)\b",
    re.IGNORECASE,
)
_LABEL_RULES = [
    (_DOB_PATTERN, None),
    (
        re.compile(
            r"\b(?:discharge date|date of discharge|discharged on|discharge)\b",
            re.IGNORECASE,
        ),
        6,
    ),
    (
        re.compile(
            r"\b(?:report date|document date|date of report|date of document|"
            r"dated|issued on|issue date|date of issue|invoice date|"
            r"receipt date|statement date|record date)\b",
            re.IGNORECASE,
        ),
        6,
    ),
    (
        re.compile(
            r"\b(?:admission date|date of admission|admitted on|admission|"
            r"visit date|date of visit|service date|date of service|"
            r"consultation date|exam date|test date|summary date|"
            r"case summary date)\b",
            re.IGNORECASE,
        ),
        5,
    ),
    (
        re.compile(
            r"\b(?:follow[\s-]?up date|date of follow[\s-]?up|next visit|"
            r"next appointment|review date)\b",
            re.IGNORECASE,
        ),
        -1,
    ),
    (
        re.compile(
            r"\b(?:due date|payment due|valid until|valid till|valid through|"
            r"expiry date|expiration date|expires? on|expiry|expiration)\b",
            re.IGNORECASE,
        ),
        -4,
    ),
    (re.compile(r"\bdate\b", re.IGNORECASE), 3),
]


def _parse_year(raw_year: str) -> int | None:
    year = int(raw_year)
    if len(raw_year) == 2:
        year += 2000 if year <= 69 else 1900
    if 1900 <= year <= 2100:
        return year
    return None


def _make_date(raw_year: str, month: int | None, day: int) -> date | None:
    year = _parse_year(raw_year)
    if year is None or month is None:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _month_number(raw_month: str) -> int | None:
    return MONTH_NUMBERS.get(raw_month.lower().rstrip(".")[:3])


def _collect_candidates(text: str) -> list[tuple[date, int, int]]:
    candidates: list[tuple[date, int, int]] = []

    for match in _ISO_DATE_PATTERN.finditer(text):
        parsed = _make_date(
            match["year"], int(match["month"]), int(match["day"])
        )
        if parsed is not None:
            candidates.append((parsed, match.start(), match.end()))

    for pattern in (_MONTH_FIRST_PATTERN, _DAY_FIRST_PATTERN):
        for match in pattern.finditer(text):
            parsed = _make_date(
                match["year"],
                _month_number(match["month"]),
                int(match["day"]),
            )
            if parsed is not None:
                candidates.append((parsed, match.start(), match.end()))

    numeric_matches = list(_NUMERIC_DATE_PATTERN.finditer(text))
    day_first_clue = False
    month_first_clue = False
    for match in numeric_matches:
        first = int(match["first"])
        second = int(match["second"])
        if first > 12 and second <= 12:
            day_first_clue = True
        elif second > 12 and first <= 12:
            month_first_clue = True

    prefer_day_first = day_first_clue or not month_first_clue
    for match in numeric_matches:
        first = int(match["first"])
        second = int(match["second"])
        if prefer_day_first:
            parsed = _make_date(match["year"], second, first)
            if parsed is None:
                parsed = _make_date(match["year"], first, second)
        else:
            parsed = _make_date(match["year"], first, second)
            if parsed is None:
                parsed = _make_date(match["year"], second, first)
        if parsed is not None:
            candidates.append((parsed, match.start(), match.end()))

    return candidates


def _label_score(text: str, start: int, end: int) -> int | None:
    prefix = text[max(0, start - 40) : start]
    best_key = None
    best_weight: int | None = 0
    for pattern, weight in _LABEL_RULES:
        for match in pattern.finditer(prefix):
            key = (match.end(), -match.start())
            if best_key is None or key > best_key:
                best_key = key
                best_weight = weight

    if best_weight is None:
        return None

    suffix = text[end : end + 14]
    if _DOB_PATTERN.search(suffix):
        return None
    return best_weight if best_key is not None else 0


def extract_document_date(text: str | None) -> str | None:
    if not text or not text.strip():
        return None

    best: tuple[tuple[int, int, int], date] | None = None
    for parsed, start, end in _collect_candidates(text):
        score = _label_score(text, start, end)
        if score is None:
            continue
        key = (score, parsed.toordinal(), -start)
        if best is None or key > best[0]:
            best = (key, parsed)
    return best[1].isoformat() if best is not None else None


def list_calendar_documents() -> list[dict]:
    documents = list_library_documents()
    if not documents:
        return []

    try:
        texts_by_file = get_all_file_texts()
    except Exception as exc:
        logger.exception("Could not read indexed document text for the calendar")
        raise HTTPException(
            status_code=500,
            detail="Could not read the document calendar. Please try again.",
        ) from exc

    enriched = []
    for document in documents:
        text = texts_by_file.get(document["filename"], "")
        enriched.append(
            {
                **document,
                "document_date": extract_document_date(text),
            }
        )

    dated = [item for item in enriched if item["document_date"] is not None]
    undated = [item for item in enriched if item["document_date"] is None]
    dated.sort(key=lambda item: item["filename"].lower())
    dated.sort(key=lambda item: item["document_date"], reverse=True)
    undated.sort(key=lambda item: item["filename"].lower())
    return dated + undated
