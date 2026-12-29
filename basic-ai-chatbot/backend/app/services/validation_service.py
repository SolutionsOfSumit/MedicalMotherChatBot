"""Deterministic validation and correction safeguards for extracted text.

Medical documents require conservative handling:
- Only safe formatting/transcription corrections are applied, and every
  applied correction is recorded.
- Proposed corrections that touch medication names, dosages, dates, or INR
  values are blocked and converted into manual-review flags instead.
- Uncertain text (for example unclear handwriting) is flagged, never guessed.
"""

import re

CRITICAL_CATEGORIES = ("medication", "dosage", "date", "inr")
ALLOWED_CATEGORIES = ("handwriting", "medication", "dosage", "date", "inr", "other")

_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)

_INR_PATTERN = re.compile(
    r"\b(?:PT[\s/-]*INR|INR|international\s+normalized\s+ratio)\b"
    r"(?:\s*(?:is|of|value|ratio|result|level|[:=\-]))?\s*"
    r"\d+(?:\.\d+)?(?:\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?)?",
    re.IGNORECASE,
)

_DOSE_WORD = (
    r"(?:mg|mcg|μg|µg|ug|grams?|gm|g|ml|l|iu|units?|u|tablets?|tabs?|"
    r"capsules?|caps?|drops?|puffs?|sprays?|patches?|sachets?|vials?|"
    r"ampoules?|meq|mmol)"
)
_DOSAGE_PATTERN = re.compile(
    r"\b\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?\s*" + _DOSE_WORD + r"\b",
    re.IGNORECASE,
)

_ISO_DATE_PATTERN = re.compile(r"\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b")
_NUMERIC_DATE_PATTERN = re.compile(r"\b\d{1,2}[-/.]\d{1,2}[-/.](?:\d{2}|\d{4})\b")
_TEXTUAL_DATE_PATTERN = re.compile(
    rf"\b(?:\d{{1,2}}(?:st|nd|rd|th)?[\s\-/]*(?:of\s+)?{_MONTH}[a-z]*\.?,?[\s\-/]+\d{{2,4}}"
    rf"|{_MONTH}[a-z]*\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?[\s\-/]+\d{{2,4}}"
    rf"|\d{{1,2}}[-/]{_MONTH}[a-z]*[-/]\d{{2,4}})\b",
    re.IGNORECASE,
)

_MEDICATION_LABEL_PATTERN = re.compile(
    r"\b(?:tab(?:let)?|cap(?:sule)?|inj(?:ection)?|syp|susp(?:ension)?|"
    r"medication|medicine|drug|rx|prescribed|take|start(?:ed)?|continue)"
    r"\b[.:\s]+([A-Za-z][A-Za-z0-9-]{2,})",
    re.IGNORECASE,
)

_DRUG_SUFFIX_PATTERN = re.compile(
    r"\b[A-Za-z][A-Za-z-]{3,}"
    r"(?:cillin|mycin|cycline|prazole|sartan|statin|olol|dipine|floxacin|"
    r"conazole|navir|tegravir|mab|tinib|semide|thiazide|parin|xaban|gatran|"
    r"azepam|zolam|pramine|triptyline|famide|sulfa|thromycin|penem)\b",
    re.IGNORECASE,
)

_DOSE_STOPWORDS = {
    "take",
    "takes",
    "taking",
    "tab",
    "tablet",
    "tablets",
    "cap",
    "capsule",
    "capsules",
    "inj",
    "injection",
    "syp",
    "syrup",
    "suspension",
    "of",
    "and",
    "or",
    "the",
    "a",
    "an",
    "with",
    "without",
    "for",
    "to",
    "daily",
    "once",
    "twice",
    "three",
    "times",
    "day",
    "oral",
    "iv",
    "im",
    "dose",
    "doses",
    "each",
    "every",
    "mg",
    "mcg",
    "ml",
    "g",
    "units",
    "unit",
    "total",
    "patient",
}

_ILLEGIBLE_MARKER_PATTERN = re.compile(r"\[(?:illegible|unclear|unreadable)\]", re.IGNORECASE)


def _find_all_occurrences(text: str, needle: str) -> list[tuple[int, int]]:
    if not needle:
        return []
    spans = []
    start = 0
    while True:
        index = text.find(needle, start)
        if index < 0:
            return spans
        spans.append((index, index + len(needle)))
        start = index + 1


def find_critical_spans(text: str) -> list[dict]:
    """Locate medication names, dosages, dates, and INR values with positions."""
    if not text:
        return []
    spans: list[dict] = []

    for match in _INR_PATTERN.finditer(text):
        spans.append(
            {"category": "inr", "value": match.group(0).strip(), "start": match.start(), "end": match.end()}
        )
    for match in _DOSAGE_PATTERN.finditer(text):
        spans.append(
            {"category": "dosage", "value": match.group(0).strip(), "start": match.start(), "end": match.end()}
        )
    for pattern in (_ISO_DATE_PATTERN, _NUMERIC_DATE_PATTERN, _TEXTUAL_DATE_PATTERN):
        for match in pattern.finditer(text):
            spans.append(
                {"category": "date", "value": match.group(0).strip(), "start": match.start(), "end": match.end()}
            )

    for match in _DOSAGE_PATTERN.finditer(text):
        prefix_start = max(0, match.start() - 80)
        prefix = text[prefix_start : match.start()]
        words = list(re.finditer(r"[A-Za-z][A-Za-z0-9'-]*", prefix))
        if words:
            nearest = words[-1]
            word = nearest.group(0)
            if len(word) >= 3 and word.lower() not in _DOSE_STOPWORDS:
                spans.append(
                    {
                        "category": "medication",
                        "value": word,
                        "start": prefix_start + nearest.start(),
                        "end": prefix_start + nearest.end(),
                    }
                )

    for match in _MEDICATION_LABEL_PATTERN.finditer(text):
        word = match.group(1)
        if len(word) >= 3 and word.lower() not in _DOSE_STOPWORDS:
            spans.append(
                {"category": "medication", "value": word, "start": match.start(1), "end": match.end(1)}
            )

    for match in _DRUG_SUFFIX_PATTERN.finditer(text):
        word = match.group(0)
        if word.lower() not in _DOSE_STOPWORDS:
            spans.append(
                {"category": "medication", "value": word, "start": match.start(), "end": match.end()}
            )

    return spans


def classify_critical_text(text: str) -> list[str]:
    return sorted({span["category"] for span in find_critical_spans(text)})


def _categories_for_span(text: str, start: int, end: int, spans: list[dict] | None = None) -> set[str]:
    categories: set[str] = set()
    if spans is None:
        spans = find_critical_spans(text)
    for span in spans:
        if span["start"] < end and start < span["end"]:
            categories.add(span["category"])
    return categories


def _clean_text(text: str) -> str:
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.replace("\u00a0", " ")
    lines = [line.rstrip() for line in normalized.split("\n")]
    cleaned: list[str] = []
    blank_run = 0
    for line in lines:
        if line.strip() == "":
            blank_run += 1
            if blank_run <= 2:
                cleaned.append("")
        else:
            blank_run = 0
            cleaned.append(line)
    return "\n".join(cleaned).strip()


def _normalize_uncertain_segments(
    text: str, raw_segments: list, has_uncertain_text: bool
) -> list[dict]:
    critical_spans = find_critical_spans(text)
    segments: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add_segment(
        segment_text: str,
        reason: str,
        categories: set[str],
    ) -> None:
        cleaned_text = segment_text.strip()
        cleaned_reason = reason.strip() or "Unclear text flagged during extraction."
        if not cleaned_text:
            return
        merged_categories = set(categories)
        standalone = set(classify_critical_text(cleaned_text))
        merged_categories |= standalone & set(CRITICAL_CATEGORIES)
        for occurrence_start, occurrence_end in _find_all_occurrences(text, cleaned_text):
            merged_categories |= _categories_for_span(
                text, occurrence_start, occurrence_end, critical_spans
            )
        critical = bool(merged_categories & set(CRITICAL_CATEGORIES)) or bool(
            standalone & set(CRITICAL_CATEGORIES)
        )
        if not merged_categories:
            merged_categories = {"handwriting"}
        ordered = [category for category in ALLOWED_CATEGORIES if category in merged_categories]
        for category in sorted(merged_categories - set(ordered)):
            ordered.append(category)
        key = (cleaned_text.lower(), cleaned_reason.lower())
        if key in seen:
            return
        seen.add(key)
        segments.append(
            {
                "text": cleaned_text,
                "reason": cleaned_reason,
                "critical": critical,
                "categories": ordered,
            }
        )

    for item in raw_segments or []:
        if isinstance(item, str):
            segment_text, reason, categories = item, "", set()
        elif isinstance(item, dict):
            segment_text = str(item.get("text") or "")
            reason = str(item.get("reason") or "")
            raw_categories = item.get("categories") or []
            if isinstance(raw_categories, str):
                raw_categories = [raw_categories]
            categories = {
                str(category).strip().lower()
                for category in raw_categories
                if str(category).strip().lower() in ALLOWED_CATEGORIES
            }
        else:
            continue
        add_segment(segment_text, reason, categories)

    for match in _ILLEGIBLE_MARKER_PATTERN.finditer(text):
        add_segment(
            match.group(0),
            "Illegible text was marked by extraction instead of guessing.",
            {"handwriting"},
        )

    if has_uncertain_text and not segments:
        add_segment(
            text[:120],
            "Extraction reported uncertain text; verify this page manually.",
            {"handwriting"},
        )

    return segments


def validate_page_extraction(
    page_number: int | None,
    raw_text: str,
    method: str,
    *,
    handwritten: bool = False,
    has_uncertain_text: bool = False,
    uncertain_segments: list | None = None,
    suggested_corrections: list | None = None,
) -> dict:
    """Validate one extracted page and apply only non-critical corrections."""
    text = _clean_text(raw_text)
    corrections: list[dict] = []
    rejected_corrections: list[dict] = []
    protected_segments: list[dict] = []

    for item in suggested_corrections or []:
        if not isinstance(item, dict):
            continue
        original = str(item.get("original") or "")
        corrected = str(item.get("corrected") or "")
        reason = str(item.get("reason") or "Suggested transcription correction.").strip()
        if not original.strip() or original == corrected:
            continue

        occurrence = text.find(original)
        categories = set(classify_critical_text(original)) | set(
            classify_critical_text(corrected)
        )
        if occurrence >= 0:
            categories |= _categories_for_span(
                text, occurrence, occurrence + len(original)
            )
        if categories:
            blocked = [category for category in ALLOWED_CATEGORIES if category in categories]
            blocked += sorted(categories - set(blocked))
            rejected_corrections.append(
                {
                    "original": original,
                    "corrected": corrected,
                    "reason": reason,
                    "blocked_categories": blocked,
                }
            )
            protected_segments.append(
                {
                    "text": original,
                    "reason": (
                        "Automatic correction blocked to protect a critical medical value "
                        f"({', '.join(blocked)}); verify manually."
                    ),
                    "categories": blocked,
                }
            )
            continue

        if occurrence >= 0:
            text = text[:occurrence] + corrected + text[occurrence + len(original) :]
            corrections.append(
                {"original": original, "corrected": corrected, "reason": reason}
            )

    combined_segments = list(uncertain_segments or []) + protected_segments
    normalized_segments = _normalize_uncertain_segments(
        text, combined_segments, has_uncertain_text
    )

    return {
        "page": page_number,
        "method": method,
        "text": text,
        "raw_text": raw_text,
        "handwritten": bool(handwritten),
        "uncertain_segments": normalized_segments,
        "corrections": corrections,
        "rejected_corrections": rejected_corrections,
        "needs_review": bool(normalized_segments),
        "verified": False,
        "verified_at": None,
    }
