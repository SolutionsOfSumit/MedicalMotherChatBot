import asyncio
import gc
import hashlib
import io
import json
import math
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.routes import previews as previews_route
from app.routes import uploads as uploads_route
from app.services import (
    ai_service,
    document_pipeline,
    extraction_store,
    image_service,
    library_service,
    pdf_service,
    rag_service,
    validation_service,
    vector_store,
    vision_service,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent


def hash_embed_texts(texts: list[str]) -> list[list[float]]:
    vectors = []
    for text in texts:
        values = [0.0] * 64
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            index = int(hashlib.sha256(token.encode("utf-8")).hexdigest(), 16) % 64
            values[index] += 1.0
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        vectors.append([value / norm for value in values])
    return vectors


def vision_result(
    text: str,
    *,
    handwritten: bool = True,
    uncertain: list[dict] | None = None,
    corrections: list[dict] | None = None,
    has_uncertain_text: bool | None = None,
) -> dict:
    uncertain = uncertain or []
    return {
        "text": text,
        "handwritten": handwritten,
        "has_uncertain_text": bool(uncertain) if has_uncertain_text is None else has_uncertain_text,
        "uncertain_segments": uncertain,
        "suggested_corrections": corrections or [],
        "parse_error": False,
    }


class HybridPipelineTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="mothergpt_hybrid_test_"))
        self.upload_dir = self.temp_dir / "uploads"
        self.extracted_dir = self.temp_dir / "extracted"
        self.chroma_dir = self.temp_dir / "chroma"
        self.upload_dir.mkdir()
        self._patches = [
            patch.object(rag_service, "UPLOAD_DIR", self.upload_dir),
            patch.object(document_pipeline, "UPLOAD_DIR", self.upload_dir),
            patch.object(extraction_store, "EXTRACTED_DIR", self.extracted_dir),
            patch.object(pdf_service, "UPLOAD_DIR", self.upload_dir),
            patch.object(image_service, "UPLOAD_DIR", self.upload_dir),
            patch.object(previews_route, "UPLOAD_DIR", self.upload_dir),
            patch.object(uploads_route, "UPLOAD_DIR", self.upload_dir),
            patch.object(library_service, "UPLOAD_DIR", self.upload_dir),
            patch.object(vector_store, "CHROMA_DIR", self.chroma_dir),
            patch.object(rag_service, "embed_texts", new=hash_embed_texts),
        ]
        for patcher in self._patches:
            patcher.start()
        vector_store._client = None

    def tearDown(self) -> None:
        vector_store._client = None
        try:
            from chromadb.api.client import SharedSystemClient

            SharedSystemClient.clear_system_cache()
        except Exception:
            pass
        gc.collect()
        for patcher in reversed(self._patches):
            patcher.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_pdf(self, path: Path, pages: list[str]) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        document = pymupdf.open()
        for text in pages:
            page = document.new_page(width=595, height=842)
            remaining = page.insert_textbox(
                pymupdf.Rect(40, 40, 555, 800), text, fontsize=9
            )
            self.assertGreaterEqual(remaining, 0)
        document.save(path)
        document.close()
        return path

    def write_scanned_pdf(self, path: Path, page_count: int = 1) -> Path:
        from PIL import Image

        path.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (600, 800), (250, 250, 250))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        image_bytes = buffer.getvalue()
        document = pymupdf.open()
        for _ in range(page_count):
            page = document.new_page(width=595, height=842)
            page.insert_image(pymupdf.Rect(0, 0, 595, 842), stream=image_bytes)
        document.save(path)
        document.close()
        return path

    def test_digital_pdf_uses_pymupdf_and_stores_extraction_separately(self) -> None:
        path = self.write_pdf(
            self.upload_dir / "synthetic_digital.pdf",
            [
                "SYNTHETIC DIGITAL PAGE ONE - NOT A REAL PATIENT. "
                "Diagnosis: Synthetic hypertension. Medication: Lisinopril 10 mg daily.",
                "SYNTHETIC DIGITAL PAGE TWO - NOT A REAL PATIENT. "
                "Follow-up INR: 2.3. Discharge date: 2026-04-02.",
            ],
        )
        original_bytes = path.read_bytes()

        with patch.object(
            document_pipeline,
            "extract_page_with_vision",
            side_effect=AssertionError("Digital pages must not call Gemini Vision."),
        ):
            chunk_count = rag_service.ingest_file("synthetic_digital.pdf")

        self.assertEqual(chunk_count, 2)
        self.assertEqual(path.read_bytes(), original_bytes)

        record = extraction_store.load_extraction_record("synthetic_digital.pdf")
        self.assertIsNotNone(record)
        self.assertEqual(record["kind"], "pdf")
        self.assertEqual(record["page_count"], 2)
        self.assertEqual(record["status"], "ready")
        self.assertEqual(record["source_sha256"], hashlib.sha256(original_bytes).hexdigest())
        self.assertEqual(
            [(page["page"], page["method"], page["needs_review"]) for page in record["pages"]],
            [(1, "digital", False), (2, "digital", False)],
        )
        self.assertIn("Lisinopril 10 mg", record["pages"][0]["text"])
        self.assertIn("INR: 2.3", record["pages"][1]["text"])
        self.assertTrue((self.extracted_dir / "synthetic_digital.pdf.json").is_file())

        results = vector_store.query_chunks(hash_embed_texts(["INR Lisinopril"])[0], 10)
        self.assertEqual(
            sorted((result["page"], result["extraction_method"], result["uncertain"]) for result in results),
            [(1, "digital", False), (2, "digital", False)],
        )

    def test_scanned_pdf_uses_vision_and_flags_uncertain_critical_values(self) -> None:
        self.write_scanned_pdf(self.upload_dir / "synthetic_scan.pdf")
        text = (
            "SYNTHETIC DISCHARGE SUMMARY - NOT A REAL PATIENT\n"
            "Diagnosis: Atrial fibrillation\n"
            "Medication: Warfarin 5 mg daily\n"
            "INR: 2.4\n"
            "Follow-up date: 12/03/2026\n"
            "[illegible] signature"
        )
        vision_payload = vision_result(
            text,
            uncertain=[
                {
                    "text": "Warfarin 5 mg",
                    "reason": "Handwritten medication name and dose are unclear.",
                    "categories": ["handwriting", "medication", "dosage"],
                },
                {
                    "text": "[illegible]",
                    "reason": "Signature is unreadable.",
                    "categories": ["handwriting"],
                },
            ],
        )

        with patch.object(
            document_pipeline, "extract_page_with_vision", return_value=vision_payload
        ) as vision_call:
            chunk_count = rag_service.ingest_file("synthetic_scan.pdf")

        self.assertEqual(vision_call.call_count, 1)
        self.assertEqual(chunk_count, 1)
        record = extraction_store.load_extraction_record("synthetic_scan.pdf")
        self.assertEqual(record["status"], "needs_review")
        self.assertFalse(record["truncated"])
        page = record["pages"][0]
        self.assertEqual(page["page"], 1)
        self.assertEqual(page["method"], "vision")
        self.assertTrue(page["handwritten"])
        self.assertTrue(page["needs_review"])
        self.assertFalse(page["verified"])
        segments_by_text = {segment["text"]: segment for segment in page["uncertain_segments"]}
        self.assertIn("Warfarin 5 mg", segments_by_text)
        self.assertTrue(segments_by_text["Warfarin 5 mg"]["critical"])
        self.assertIn("medication", segments_by_text["Warfarin 5 mg"]["categories"])
        self.assertIn("dosage", segments_by_text["Warfarin 5 mg"]["categories"])
        self.assertFalse(segments_by_text["[illegible]"]["critical"])
        self.assertIn("[illegible]", segments_by_text)

        results = vector_store.query_chunks(hash_embed_texts(["Warfarin INR"])[0], 10)
        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result["page"], 1)
        self.assertTrue(result["uncertain"])
        self.assertFalse(result["verified"])
        self.assertEqual(result["extraction_method"], "vision")
        self.assertIn("Warfarin 5 mg", result["text"])
        self.assertIn("[Unverified uncertain text on this page", result["text"])
        self.assertIn("critical medical value", result["text"])

    def test_validation_blocks_critical_corrections_and_logs_safe_ones(self) -> None:
        raw_text = (
            "Hba1c 7.4 percent. Medication: Warfarin 2 mg daily. "
            "INR 2.4. Discharge date 12/03/2026. Dr. Smita"
        )
        page = validation_service.validate_page_extraction(
            1,
            raw_text,
            "vision",
            handwritten=True,
            uncertain_segments=[],
            suggested_corrections=[
                {"original": "Hba1c", "corrected": "HbA1c", "reason": "Standard abbreviation."},
                {
                    "original": "Warfarin 2 mg",
                    "corrected": "Warfarin 5 mg",
                    "reason": "Guess at handwritten dose.",
                },
                {"original": "12/03/2026", "corrected": "12/03/2025", "reason": "Guess at year."},
                {"original": "INR 2.4", "corrected": "INR 2.6", "reason": "Guess at INR."},
                {"original": "Dr. Smita", "corrected": "Dr. Smita R.", "reason": "Missing initial."},
            ],
        )

        self.assertEqual(
            [(item["original"], item["corrected"]) for item in page["corrections"]],
            [("Hba1c", "HbA1c"), ("Dr. Smita", "Dr. Smita R.")],
        )
        rejected = {item["original"]: item for item in page["rejected_corrections"]}
        self.assertEqual(set(rejected), {"Warfarin 2 mg", "12/03/2026", "INR 2.4"})
        self.assertIn("medication", rejected["Warfarin 2 mg"]["blocked_categories"])
        self.assertIn("dosage", rejected["Warfarin 2 mg"]["blocked_categories"])
        self.assertIn("date", rejected["12/03/2026"]["blocked_categories"])
        self.assertIn("inr", rejected["INR 2.4"]["blocked_categories"])

        self.assertIn("HbA1c 7.4 percent", page["text"])
        self.assertIn("Dr. Smita R.", page["text"])
        self.assertIn("Warfarin 2 mg daily", page["text"])
        self.assertIn("INR 2.4", page["text"])
        self.assertIn("12/03/2026", page["text"])
        self.assertNotIn("Warfarin 5 mg", page["text"])
        self.assertTrue(page["needs_review"])
        critical_texts = {
            segment["text"] for segment in page["uncertain_segments"] if segment["critical"]
        }
        self.assertTrue({"Warfarin 2 mg", "INR 2.4", "12/03/2026"} <= critical_texts)

    def test_vision_response_parsing_is_conservative(self) -> None:
        raw = (
            "```json\n"
            + json.dumps(
                {
                    "page_text": "Medication: Warfarin 5 mg",
                    "is_handwritten": True,
                    "has_uncertain_text": True,
                    "uncertain_segments": [
                        {
                            "text": "Warfarin 5 mg",
                            "reason": "Unclear digits",
                            "categories": ["handwriting", "dosage", "bogus"],
                        }
                    ],
                    "suggested_corrections": [
                        {"original": "Warfarin 5 mg", "corrected": "Warfarin 6 mg", "reason": "x"}
                    ],
                }
            )
            + "\n```"
        )
        parsed = vision_service.parse_page_transcription(raw)
        self.assertFalse(parsed["parse_error"])
        self.assertEqual(parsed["text"], "Medication: Warfarin 5 mg")
        self.assertTrue(parsed["handwritten"])
        self.assertTrue(parsed["has_uncertain_text"])
        self.assertEqual(parsed["uncertain_segments"][0]["categories"], ["handwriting", "dosage"])
        self.assertEqual(len(parsed["suggested_corrections"]), 1)

        unparseable = vision_service.parse_page_transcription("not valid json at all")
        self.assertTrue(unparseable["parse_error"])
        self.assertTrue(unparseable["has_uncertain_text"])
        self.assertEqual(unparseable["text"], "not valid json at all")
        self.assertIn("verify", unparseable["uncertain_segments"][0]["reason"].lower())

    def test_ocr_fallback_flags_page_for_review(self) -> None:
        self.write_scanned_pdf(self.upload_dir / "synthetic_ocr_fallback.pdf")
        with (
            patch.object(
                document_pipeline,
                "extract_page_with_vision",
                side_effect=RuntimeError("vision unavailable"),
            ),
            patch.object(
                document_pipeline,
                "ocr_pdf_page",
                return_value="Medication: Warfarin 5 mg daily. INR: 2.4.",
            ),
        ):
            chunk_count = rag_service.ingest_file("synthetic_ocr_fallback.pdf")

        self.assertEqual(chunk_count, 1)
        record = extraction_store.load_extraction_record("synthetic_ocr_fallback.pdf")
        page = record["pages"][0]
        self.assertEqual(page["method"], "ocr")
        self.assertEqual(record["status"], "needs_review")
        self.assertTrue(page["needs_review"])
        self.assertTrue(any(segment["critical"] for segment in page["uncertain_segments"]))
        self.assertIn("OCR fallback", json.dumps(page["uncertain_segments"]))

    def test_manual_verification_endpoint_reindexes_updated_text(self) -> None:
        path = self.write_scanned_pdf(self.upload_dir / "synthetic_review.pdf")
        original_bytes = path.read_bytes()
        vision_payload = vision_result(
            "Medication: Warfarin 5 mg daily.\nINR: 2.4",
            uncertain=[
                {
                    "text": "Warfarin 5 mg",
                    "reason": "Handwritten medication name unclear.",
                    "categories": ["handwriting", "medication", "dosage"],
                }
            ],
        )
        with patch.object(
            document_pipeline, "extract_page_with_vision", return_value=vision_payload
        ):
            rag_service.ingest_file("synthetic_review.pdf")

        with TestClient(app) as client:
            fetched = client.get("/api/documents/synthetic_review.pdf/extraction")
            updated = client.put(
                "/api/documents/synthetic_review.pdf/extraction",
                json={
                    "pages": [
                        {
                            "page": 1,
                            "text": (
                                "Medication: Warfarin 5 mg daily.\nINR: 2.4\n"
                                "Verified by Dr. Rao on 2026-04-02."
                            ),
                            "verified": True,
                        }
                    ]
                },
            )
            missing_page = client.put(
                "/api/documents/synthetic_review.pdf/extraction",
                json={"pages": [{"page": 99, "text": "x", "verified": True}]},
            )
            missing_document = client.get("/api/documents/missing.pdf/extraction")

        self.assertEqual(fetched.status_code, 200, fetched.text)
        fetched_body = fetched.json()
        self.assertEqual(fetched_body["status"], "needs_review")
        self.assertEqual(fetched_body["pages"][0]["method"], "vision")
        self.assertTrue(fetched_body["pages"][0]["needs_review"])
        self.assertEqual(
            fetched_body["pages"][0]["uncertain_segments"][0]["text"], "Warfarin 5 mg"
        )

        self.assertEqual(updated.status_code, 200, updated.text)
        updated_body = updated.json()
        self.assertEqual(updated_body["status"], "verified")
        self.assertEqual(updated_body["reindexed_chunks"], 1)
        self.assertIn("saved and re-indexed", updated_body["message"].lower())
        page = updated_body["pages"][0]
        self.assertTrue(page["verified"])
        self.assertFalse(page["needs_review"])
        self.assertIsNotNone(page["verified_at"])
        self.assertIn("Dr. Rao", page["text"])
        self.assertEqual(len(updated_body["manual_edits"]), 1)
        self.assertIn("Warfarin 5 mg", updated_body["manual_edits"][0]["previous_text"])
        self.assertIn("Dr. Rao", updated_body["manual_edits"][0]["new_text"])
        self.assertTrue(updated_body["manual_edits"][0]["verified"])

        self.assertEqual(path.read_bytes(), original_bytes)
        stored = extraction_store.load_extraction_record("synthetic_review.pdf")
        self.assertEqual(stored["status"], "verified")
        self.assertIn("Dr. Rao", stored["pages"][0]["text"])
        self.assertTrue((self.extracted_dir / "synthetic_review.pdf.json").is_file())

        results = vector_store.query_chunks(hash_embed_texts(["Dr. Rao verified"])[0], 10)
        self.assertEqual(len(results), 1)
        self.assertIn("Dr. Rao", results[0]["text"])
        self.assertNotIn("[Unverified uncertain text", results[0]["text"])
        self.assertTrue(results[0]["verified"])
        self.assertFalse(results[0]["uncertain"])
        self.assertEqual(results[0]["page"], 1)

        self.assertEqual(missing_page.status_code, 400)
        self.assertEqual(missing_page.json()["detail"], "Page 99 does not exist in synthetic_review.pdf.")
        self.assertEqual(missing_document.status_code, 400)
        self.assertEqual(
            missing_document.json()["detail"], "Attached file not found: missing.pdf."
        )

    def test_chat_warns_on_unverified_sources_and_clears_after_verification(self) -> None:
        self.write_scanned_pdf(self.upload_dir / "synthetic_warn.pdf")
        vision_payload = vision_result(
            "Medication: Warfarin 5 mg daily.\nINR: 2.4",
            uncertain=[
                {
                    "text": "Warfarin 5 mg",
                    "reason": "Handwritten medication name unclear.",
                    "categories": ["medication", "dosage"],
                }
            ],
        )
        with patch.object(
            document_pipeline, "extract_page_with_vision", return_value=vision_payload
        ):
            rag_service.ingest_file("synthetic_warn.pdf")

        with (
            patch.object(ai_service, "AI_API_KEY", "test-key"),
            patch.object(
                rag_service, "request_chat_completion", return_value="Grounded answer."
            ) as chat,
        ):
            with TestClient(app) as client:
                response = client.post(
                    "/api/chat",
                    json={"message": "What medication and INR are recorded?"},
                )

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["reply"], "Grounded answer.")
        self.assertEqual(body["sources"], ["synthetic_warn.pdf"])
        self.assertEqual(
            body["source_previews"],
            [{"filename": "synthetic_warn.pdf", "page": 1, "kind": "pdf"}],
        )
        self.assertEqual(len(body["warnings"]), 1)
        self.assertIn("synthetic_warn.pdf", body["warnings"][0])
        self.assertIn("Warfarin 5 mg", body["warnings"][0])
        self.assertIn("verify manually", body["warnings"][0])

        system_prompt = chat.call_args.args[0][0]["content"]
        self.assertIn("never guess or silently correct medication names, dosages, dates, or INR values", system_prompt)
        user_prompt = chat.call_args.args[0][1]["content"]
        self.assertIn("(page 1, chunk 0)", user_prompt)
        self.assertIn("[Unverified uncertain text on this page", user_prompt)

        with TestClient(app) as client:
            verified = client.put(
                "/api/documents/synthetic_warn.pdf/extraction",
                json={
                    "pages": [
                        {
                            "page": 1,
                            "text": "Medication: Warfarin 5 mg daily.\nINR: 2.4",
                            "verified": True,
                        }
                    ]
                },
            )
        self.assertEqual(verified.status_code, 200, verified.text)

        with (
            patch.object(ai_service, "AI_API_KEY", "test-key"),
            patch.object(
                rag_service, "request_chat_completion", return_value="Verified answer."
            ),
        ):
            with TestClient(app) as client:
                response_after = client.post(
                    "/api/chat",
                    json={"message": "What medication and INR are recorded?"},
                )
        self.assertEqual(response_after.status_code, 200, response_after.text)
        self.assertEqual(response_after.json()["warnings"], [])

    def test_image_upload_uses_structured_vision_and_stores_extraction(self) -> None:
        from PIL import Image

        image_path = self.upload_dir / "synthetic_note.png"
        Image.new("RGB", (200, 100), (255, 255, 255)).save(image_path)
        vision_payload = vision_result(
            "Patient: Synthetic Patient. INR 3.1.",
            handwritten=True,
            uncertain=[
                {
                    "text": "INR 3.1",
                    "reason": "Handwritten INR value unclear.",
                    "categories": ["handwriting"],
                }
            ],
        )
        with patch.object(
            document_pipeline, "extract_page_with_vision", return_value=vision_payload
        ) as vision_call:
            chunk_count = rag_service.ingest_file("synthetic_note.png")

        self.assertEqual(vision_call.call_count, 1)
        self.assertEqual(chunk_count, 1)
        record = extraction_store.load_extraction_record("synthetic_note.png")
        self.assertEqual(record["kind"], "image")
        self.assertIsNone(record["pages"][0]["page"])
        self.assertEqual(record["status"], "needs_review")
        self.assertTrue(record["pages"][0]["uncertain_segments"][0]["critical"])
        self.assertIn("inr", record["pages"][0]["uncertain_segments"][0]["categories"])
        results = vector_store.query_chunks(hash_embed_texts(["INR"])[0], 10)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source_type"], "image")
        self.assertIsNone(results[0]["page"])
        self.assertTrue(results[0]["uncertain"])

        with TestClient(app) as client:
            library = client.get("/api/library")
        document = library.json()["documents"][0]
        self.assertEqual(document["extraction_status"], "needs_review")
        self.assertEqual(document["uncertain_pages"], [])

    def test_library_status_and_cleanup_of_extracted_text(self) -> None:
        self.write_scanned_pdf(self.upload_dir / "synthetic_two_pages.pdf", page_count=2)
        vision_payloads = [
            vision_result(
                "Page one: Warfarin 5 mg daily.",
                uncertain=[
                    {
                        "text": "Warfarin 5 mg",
                        "reason": "Unclear handwriting.",
                        "categories": ["medication", "dosage"],
                    }
                ],
            ),
            vision_result("Page two: INR 2.4. No uncertainty."),
        ]
        with patch.object(
            document_pipeline,
            "extract_page_with_vision",
            side_effect=vision_payloads,
        ):
            upload_count = rag_service.ingest_file("synthetic_two_pages.pdf")
        self.assertEqual(upload_count, 2)

        with TestClient(app) as client:
            library = client.get("/api/library")
            self.assertEqual(library.status_code, 200, library.text)
            document = library.json()["documents"][0]
            self.assertEqual(document["extraction_status"], "needs_review")
            self.assertEqual(document["uncertain_pages"], [1])

            verify_page_one = client.put(
                "/api/documents/synthetic_two_pages.pdf/extraction",
                json={
                    "pages": [
                        {
                            "page": 1,
                            "text": "Page one: Warfarin 5 mg daily.",
                            "verified": True,
                        }
                    ]
                },
            )
            self.assertEqual(verify_page_one.status_code, 200, verify_page_one.text)
            self.assertEqual(verify_page_one.json()["status"], "ready")
            library_after = client.get("/api/library").json()["documents"][0]
            self.assertEqual(library_after["extraction_status"], "ready")
            self.assertEqual(library_after["uncertain_pages"], [])

            updated = client.put(
                "/api/documents/synthetic_two_pages.pdf/extraction",
                json={
                    "pages": [
                        {"page": 1, "text": "Page one: Warfarin 5 mg daily.", "verified": True},
                        {"page": 2, "text": "Page two: INR 2.4. No uncertainty.", "verified": True},
                    ]
                },
            )
            self.assertEqual(updated.status_code, 200, updated.text)
            self.assertEqual(updated.json()["status"], "verified")

            deleted = client.delete("/api/library/synthetic_two_pages.pdf")

        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertFalse((self.extracted_dir / "synthetic_two_pages.pdf.json").exists())

        self.write_pdf(
            self.upload_dir / "synthetic_after_clear.pdf",
            ["SYNTHETIC RECORD - NOT A REAL PATIENT. Discharge date: 2026-05-01."],
        )
        rag_service.ingest_file("synthetic_after_clear.pdf")
        self.assertTrue((self.extracted_dir / "synthetic_after_clear.pdf.json").is_file())
        with TestClient(app) as client:
            cleared = client.delete("/api/rag")
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertEqual(list(self.extracted_dir.iterdir()), [])

        cancelled_pdf = self.write_pdf(
            self.upload_dir / "synthetic_cancelled.pdf",
            ["SYNTHETIC CANCELLED - NOT A REAL PATIENT."],
        )
        self.assertTrue(cancelled_pdf.is_file())
        extraction_store.save_extraction_record(
            {"filename": "synthetic_cancelled.pdf", "pages": []}
        )
        asyncio.run(uploads_route._discard_cancelled_upload("synthetic_cancelled.pdf"))
        self.assertFalse(cancelled_pdf.exists())
        self.assertFalse((self.extracted_dir / "synthetic_cancelled.pdf.json").exists())

    def test_blank_scanned_pdf_and_non_extractable_files(self) -> None:
        self.write_scanned_pdf(self.upload_dir / "synthetic_blank_scan.pdf")
        blank_result = vision_result("", uncertain=[])
        with (
            patch.object(document_pipeline, "extract_page_with_vision", return_value=blank_result),
            patch.object(document_pipeline, "ocr_pdf_page", return_value=""),
        ):
            with self.assertRaises(HTTPException) as context:
                rag_service.ingest_file("synthetic_blank_scan.pdf")
        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(
            context.exception.detail,
            "No readable text was found in the PDF file: synthetic_blank_scan.pdf.",
        )

        (self.upload_dir / "synthetic_notes.txt").write_text(
            "Synthetic plain text notes.", encoding="utf-8"
        )
        with TestClient(app) as client:
            extraction = client.get("/api/documents/synthetic_notes.txt/extraction")
        self.assertEqual(extraction.status_code, 400)
        self.assertEqual(
            extraction.json()["detail"],
            "Text extraction is only available for PDF and image files.",
        )
        with self.assertRaises(HTTPException) as unsafe:
            rag_service.get_document_extraction("../synthetic_notes.txt")
        self.assertEqual(unsafe.exception.status_code, 400)
        self.assertEqual(unsafe.exception.detail, "Invalid attachment filename.")

    def test_validation_service_detects_critical_values(self) -> None:
        self.assertEqual(
            validation_service.classify_critical_text("Tab. Warfarin 5 mg once daily"),
            ["dosage", "medication"],
        )
        self.assertEqual(validation_service.classify_critical_text("INR: 2.8"), ["inr"])
        self.assertEqual(
            validation_service.classify_critical_text("Discharge date 2026-03-12"),
            ["date"],
        )
        self.assertEqual(
            validation_service.classify_critical_text("Amoxicillin 500 mg"),
            ["dosage", "medication"],
        )
        self.assertEqual(validation_service.classify_critical_text("Patient stable"), [])


if __name__ == "__main__":
    unittest.main()
