import json
import re

from app.services.ai_client import request_chat_completion

PAGE_TRANSCRIPTION_SYSTEM_PROMPT = (
    "You transcribe document page images for a medical document search pipeline. "
    "Return ONLY a valid JSON object (no markdown, no commentary) with this exact shape:\n"
    "{\n"
    '  "page_text": "verbatim plain-text transcription of every legible part of the page",\n'
    '  "is_handwritten": false,\n'
    '  "has_uncertain_text": false,\n'
    '  "uncertain_segments": [\n'
    '    {"text": "exact text as best read", "reason": "why it is uncertain", '
    '"categories": ["handwriting", "medication", "dosage", "date", "inr", or "other"]}\n'
    "  ],\n"
    '  "suggested_corrections": [\n'
    '    {"original": "exact substring from page_text", "corrected": "safer reading", '
    '"reason": "why this correction is safe"}\n'
    "  ]\n"
    "}\n"
    "Rules:\n"
    "- Transcribe everything visible, preserving reading order, line breaks, numbers, units, and punctuation.\n"
    "- Include short bracketed notes for important non-text visuals only when relevant, e.g. [stamp: ...].\n"
    "- Never guess illegible text, medication names, dosages, dates, or INR values. "
    "Write [illegible] in page_text and list [illegible] in uncertain_segments when text cannot be read.\n"
    "- For uncertain handwriting, transcribe your best reading and put the exact substring in "
    "uncertain_segments with a clear reason and categories; set has_uncertain_text to true. "
    "If you cannot read a handwritten value at all, do not invent it.\n"
    "- Never silently correct medication names, dosages, dates, or INR values. Only use "
    "suggested_corrections for unambiguous transcription artifacts (spacing, line breaks, character splits) "
    "and never for clinical values; uncertain clinical values belong in uncertain_segments.\n"
    "- Return JSON only."
)

_ALLOWED_CATEGORIES = {"handwriting", "medication", "dosage", "date", "inr", "other"}


def _parse_error_result(raw: str, reason: str) -> dict:
    cleaned = (raw or "").strip()
    return {
        "text": cleaned,
        "handwritten": False,
        "has_uncertain_text": True,
        "uncertain_segments": [
            {
                "text": cleaned[:120] or "[unreadable response]",
                "reason": reason,
                "categories": ["other"],
            }
        ],
        "suggested_corrections": [],
        "parse_error": True,
    }


def _extract_json_object(raw: str) -> dict | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def parse_page_transcription(raw: str) -> dict:
    """Parse the vision model's structured JSON response conservatively."""
    parsed = _extract_json_object(raw)
    if parsed is None:
        return _parse_error_result(
            raw,
            "Vision extraction did not return valid JSON; verify this page manually.",
        )

    page_text = parsed.get("page_text", parsed.get("text"))
    if not isinstance(page_text, str):
        return _parse_error_result(
            raw,
            "Vision extraction response was missing page text; verify this page manually.",
        )

    segments = []
    for item in parsed.get("uncertain_segments") or []:
        if not isinstance(item, dict):
            continue
        segment_text = item.get("text")
        if not isinstance(segment_text, str) or not segment_text.strip():
            continue
        raw_categories = item.get("categories") or []
        if isinstance(raw_categories, str):
            raw_categories = [raw_categories]
        categories = [
            str(category).strip().lower()
            for category in raw_categories
            if str(category).strip().lower() in _ALLOWED_CATEGORIES
        ]
        segments.append(
            {
                "text": segment_text.strip(),
                "reason": str(item.get("reason") or "").strip(),
                "categories": categories,
            }
        )

    corrections = []
    for item in parsed.get("suggested_corrections") or []:
        if not isinstance(item, dict):
            continue
        original = item.get("original")
        corrected = item.get("corrected")
        if (
            not isinstance(original, str)
            or not original.strip()
            or not isinstance(corrected, str)
            or not corrected.strip()
        ):
            continue
        corrections.append(
            {
                "original": original,
                "corrected": corrected,
                "reason": str(item.get("reason") or "").strip(),
            }
        )

    return {
        "text": page_text,
        "handwritten": bool(parsed.get("is_handwritten", parsed.get("handwritten", False))),
        "has_uncertain_text": bool(parsed.get("has_uncertain_text", False)),
        "uncertain_segments": segments,
        "suggested_corrections": corrections,
        "parse_error": False,
    }


def extract_page_with_vision(image: dict[str, str]) -> dict:
    """Transcribe a document page image with Gemini Vision and return structured data."""
    messages = [
        {"role": "system", "content": PAGE_TRANSCRIPTION_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Transcribe this document page."},
                {"type": "image_url", "image_url": {"url": image["data_url"]}},
            ],
        },
    ]
    return parse_page_transcription(request_chat_completion(messages))


def extract_image_information(image: dict[str, str]) -> str:
    return extract_page_with_vision(image)["text"]
