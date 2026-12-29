import asyncio
import gc
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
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
    calendar_service,
    document_pipeline,
    extraction_store,
    image_service,
    library_service,
    pdf_service,
    rag_service,
    vector_store,
)
from app.services.chunking_service import CHUNK_SIZE, chunk_text

BACKEND_DIR = Path(__file__).resolve().parent.parent


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def hash_embed_texts(texts: list[str]) -> list[list[float]]:
    """Small deterministic lexical embedder used to exercise the pipeline offline."""
    vectors = []
    for text in texts:
        values = [0.0] * 64
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            index = int(hashlib.sha256(token.encode("utf-8")).hexdigest(), 16) % 64
            values[index] += 1.0
        norm = math.sqrt(sum(value * value for value in values)) or 1.0
        vectors.append([value / norm for value in values])
    return vectors


class RagPipelineTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="mothergpt_rag_test_"))
        self.upload_dir = self.temp_dir / "uploads"
        self.chroma_dir = self.temp_dir / "chroma"
        self.extracted_dir = self.temp_dir / "extracted"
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

    def write_patient_pdfs(self) -> None:
        self.write_pdf(
            self.upload_dir / "synthetic_patient_a.pdf",
            [
                "SYNTHETIC MEDICAL RECORD - NOT A REAL PATIENT. "
                "Patient: Synthetic Patient A. Age: 54 years. Sex: Female. "
                "Diagnosis: Type 2 diabetes mellitus. "
                "Current medication: Metformin 500 mg twice daily. "
                "Known allergy: Penicillin. Discharge date: 2026-03-12."
            ],
        )
        self.write_pdf(
            self.upload_dir / "synthetic_patient_b.pdf",
            [
                "SYNTHETIC MEDICAL RECORD - NOT A REAL PATIENT. "
                "Patient: Synthetic Patient B. Age: 67 years. Sex: Male. "
                "Diagnosis: Hypertension. "
                "Current medication: Lisinopril 10 mg daily. "
                "Known allergy: None. Follow-up date: 2026-04-02."
            ],
        )

    def test_chunking_limits(self) -> None:
        text = " ".join(
            f"Synthetic sentence {index} describes a sample clinical observation."
            for index in range(120)
        )
        chunks = chunk_text(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(0 < len(chunk) <= CHUNK_SIZE for chunk in chunks))
        self.assertIn("Synthetic sentence 0", chunks[0])
        self.assertIn("Synthetic sentence 119", chunks[-1])

    def test_cosine_distance_order_metadata_and_filters(self) -> None:
        vector_store.replace_file_chunks(
            "a.pdf", "pdf", ["alpha one", "alpha two"], [[1.0, 0.0], [0.7, 0.7]]
        )
        vector_store.replace_file_chunks(
            "b.pdf", "pdf", ["beta one"], [[0.0, 1.0]]
        )
        vector_store.replace_file_chunks(
            "c.pdf", "pdf", ["gamma one"], [[-1.0, 0.0]]
        )

        results = vector_store.query_chunks([1.0, 0.0], 10)
        self.assertEqual(
            [(result["filename"], result["chunk_index"]) for result in results],
            [("a.pdf", 0), ("a.pdf", 1), ("b.pdf", 0), ("c.pdf", 0)],
        )
        expected_distances = [0.0, 1 - math.sqrt(0.5), 1.0, 2.0]
        self.assertEqual(
            [result["text"] for result in results],
            ["alpha one", "alpha two", "beta one", "gamma one"],
        )
        for result, expected in zip(results, expected_distances):
            self.assertAlmostEqual(result["distance"], expected, places=4)
            self.assertIn("text", result)

        self.assertEqual(len(vector_store.query_chunks([1.0, 0.0], 2)), 2)
        filtered = vector_store.query_chunks(
            [1.0, 0.0], 10, {"filename": {"$in": ["b.pdf"]}}
        )
        self.assertEqual([result["filename"] for result in filtered], ["b.pdf"])
        self.assertEqual(
            vector_store.query_chunks(
                [1.0, 0.0], 10, {"filename": {"$in": ["missing.pdf"]}}
            ),
            [],
        )
        self.assertEqual(vector_store.count_chunks(), 4)
        self.assertTrue(vector_store.has_file("a.pdf"))
        self.assertFalse(vector_store.has_file("missing.pdf"))

        # Replacing an existing file removes its old chunks instead of duplicating them.
        vector_store.replace_file_chunks(
            "a.pdf", "pdf", ["alpha updated"], [[1.0, 0.0]]
        )
        self.assertEqual(vector_store.count_chunks(), 3)
        alpha_results = vector_store.query_chunks(
            [1.0, 0.0], 10, {"filename": {"$in": ["a.pdf"]}}
        )
        self.assertEqual([result["text"] for result in alpha_results], ["alpha updated"])

    def test_exact_fact_retrieval_and_grounded_prompt(self) -> None:
        self.write_patient_pdfs()
        self.assertEqual(rag_service.ingest_file("synthetic_patient_a.pdf"), 1)
        self.assertEqual(rag_service.ingest_file("synthetic_patient_b.pdf"), 1)

        context = normalize_ws(
            rag_service.retrieve_context(
                "What is Synthetic Patient A's diagnosis and current medication?"
            )
        )
        self.assertIn("--- synthetic_patient_a.pdf (page 1, chunk 0) ---", context)
        self.assertIn("Type 2 diabetes mellitus", context)
        self.assertIn("Metformin 500 mg twice daily", context)

        _, sources, previews = rag_service.retrieve_context_with_source_previews(
            "What is Synthetic Patient A's diagnosis and current medication?"
        )
        self.assertIn("synthetic_patient_a.pdf", sources)
        self.assertIn(
            {"filename": "synthetic_patient_a.pdf", "page": 1, "kind": "pdf"},
            previews,
        )

        with patch.object(
            rag_service, "request_chat_completion", return_value="Grounded test answer."
        ) as chat:
            answer = rag_service.answer_question(
                "What is Synthetic Patient A's diagnosis and current medication?"
            )
        self.assertEqual(answer, "Grounded test answer.")
        messages = chat.call_args.args[0]
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("retrieved document context", messages[0]["content"])
        self.assertIn("do not contain the answer", messages[0]["content"])
        self.assertIn("synthetic_patient_a.pdf", messages[1]["content"])
        self.assertIn("Metformin 500 mg twice daily", normalize_ws(messages[1]["content"]))

    def test_paraphrased_question_retrieves_relevant_document(self) -> None:
        self.write_patient_pdfs()
        rag_service.ingest_file("synthetic_patient_a.pdf")
        rag_service.ingest_file("synthetic_patient_b.pdf")

        context = normalize_ws(
            rag_service.retrieve_context(
                "Which drug is the 54-year-old synthetic patient taking for diabetes?"
            )
        )
        self.assertIn("Metformin 500 mg twice daily", context)
        self.assertIn("synthetic_patient_a.pdf", context)

    def test_multi_chunk_question_retrieves_all_needed_chunks(self) -> None:
        filler = (
            "The synthetic patient attended a routine outpatient review and reported "
            "stable sleep, adequate hydration, and no new acute complaints. "
        )
        self.write_pdf(
            self.upload_dir / "synthetic_long_note.pdf",
            [
                "SYNTHETIC LONG CLINICAL NOTE - NOT A REAL PATIENT. "
                "Patient: Synthetic Patient C. Baseline laboratory assessment on "
                "2026-01-10 showed hemoglobin A1c (HbA1c) of 7.4 percent and fasting "
                "glucose of 148 mg/dL. " + filler * 4,
                "Interval review for Synthetic Patient C: routine monitoring continued. "
                + filler * 4,
                "Three-month follow-up for Synthetic Patient C on 2026-04-10: repeat "
                "HbA1c was 6.2 percent and fasting glucose was 112 mg/dL. " + filler * 4,
            ],
        )
        distractor_pages = [
            f"SYNTHETIC ADMINISTRATIVE NOTE {index} - NOT A REAL PATIENT. "
            f"Facility checklist item {index} was completed by the facilities team. "
            + ("Synthetic facilities inventory check completed. " * 18)
            for index in range(1, 11)
        ]
        self.write_pdf(
            self.upload_dir / "synthetic_facilities_notes.pdf", distractor_pages
        )

        long_chunk_count = rag_service.ingest_file("synthetic_long_note.pdf")
        rag_service.ingest_file("synthetic_facilities_notes.pdf")
        self.assertGreaterEqual(long_chunk_count, 3)
        self.assertGreater(vector_store.count_chunks(), rag_service.TOP_K)

        context = normalize_ws(
            rag_service.retrieve_context(
                "What was Synthetic Patient C's HbA1c at baseline and at the 3-month follow-up?"
            )
        )
        self.assertIn("synthetic_long_note.pdf", context)
        self.assertIn("7.4 percent", context)
        self.assertIn("6.2 percent", context)

    def test_multiple_documents_and_filename_restriction(self) -> None:
        self.write_patient_pdfs()
        rag_service.ingest_file("synthetic_patient_a.pdf")
        rag_service.ingest_file("synthetic_patient_b.pdf")

        context, sources = rag_service.retrieve_context_with_sources(
            "Compare the diagnoses and medications of Synthetic Patient A and Synthetic Patient B."
        )
        context = normalize_ws(context)
        self.assertCountEqual(
            sources, ["synthetic_patient_a.pdf", "synthetic_patient_b.pdf"]
        )
        self.assertIn("synthetic_patient_a.pdf", context)
        self.assertIn("Type 2 diabetes mellitus", context)
        self.assertIn("Metformin 500 mg twice daily", context)
        self.assertIn("synthetic_patient_b.pdf", context)
        self.assertIn("Hypertension", context)
        self.assertIn("Lisinopril 10 mg daily", context)

        with patch.object(
            rag_service, "request_chat_completion", return_value="Filtered answer."
        ) as chat:
            answer, answer_sources = rag_service.answer_question_with_sources(
                "What is the current medication?", ["synthetic_patient_a.pdf"]
            )
        self.assertEqual(answer, "Filtered answer.")
        self.assertEqual(answer_sources, ["synthetic_patient_a.pdf"])
        user_prompt = normalize_ws(chat.call_args.args[0][1]["content"])
        self.assertIn("synthetic_patient_a.pdf", user_prompt)
        self.assertIn("Metformin 500 mg twice daily", user_prompt)
        self.assertNotIn("synthetic_patient_b.pdf", user_prompt)
        self.assertNotIn("Lisinopril 10 mg daily", user_prompt)

        with patch.object(
            rag_service, "request_chat_completion", return_value="Filtered B answer."
        ) as chat:
            answer, answer_sources = rag_service.answer_question_with_sources(
                "What is the current medication?", ["synthetic_patient_b.pdf"]
            )
        self.assertEqual(answer, "Filtered B answer.")
        self.assertEqual(answer_sources, ["synthetic_patient_b.pdf"])
        user_prompt = normalize_ws(chat.call_args.args[0][1]["content"])
        self.assertIn("synthetic_patient_b.pdf", user_prompt)
        self.assertIn("Lisinopril 10 mg daily", user_prompt)
        self.assertNotIn("synthetic_patient_a.pdf", user_prompt)
        self.assertNotIn("Metformin 500 mg twice daily", user_prompt)

        with patch.object(
            rag_service,
            "request_chat_completion",
            side_effect=AssertionError("Chat must not be called without context."),
        ):
            self.assertEqual(
                rag_service.answer_question_with_sources(
                    "Anything?", ["unknown_document.pdf"]
                ),
                (rag_service.NO_CONTEXT_ANSWER, []),
            )

    def test_empty_and_irrelevant_retrieval(self) -> None:
        with patch.object(
            rag_service,
            "embed_texts",
            side_effect=AssertionError("Embedding must not be called with no chunks."),
        ):
            self.assertEqual(rag_service.retrieve_context("Any question?"), "")
            self.assertEqual(
                rag_service.retrieve_context_with_sources("Any question?"), ("", [])
            )

        with patch.object(
            rag_service,
            "request_chat_completion",
            side_effect=AssertionError("Chat must not be called without context."),
        ):
            self.assertEqual(
                rag_service.answer_question("Any question?"),
                rag_service.NO_CONTEXT_ANSWER,
            )
            self.assertEqual(
                rag_service.answer_question_with_sources("Any question?"),
                (rag_service.NO_CONTEXT_ANSWER, []),
            )
            self.assertEqual(
                rag_service.generate_grounded_answer("Any question?", "   "),
                rag_service.NO_CONTEXT_ANSWER,
            )

        # With documents indexed, an unrelated question still passes retrieved
        # chunks to the grounded prompt, which instructs the model to acknowledge
        # when the answer is absent from the documents.
        self.write_patient_pdfs()
        rag_service.ingest_file("synthetic_patient_a.pdf")
        with patch.object(
            rag_service, "request_chat_completion", return_value="Not found in documents."
        ) as chat:
            answer = rag_service.answer_question(
                "What is Synthetic Patient A's blood type?"
            )
        self.assertEqual(answer, "Not found in documents.")
        prompt = normalize_ws(chat.call_args.args[0][1]["content"])
        self.assertIn("blood type", prompt)
        self.assertIn("synthetic_patient_a.pdf", prompt)
        self.assertIn(
            "acknowledge that the uploaded documents do not contain the answer",
            chat.call_args.args[0][0]["content"],
        )

    def test_duplicate_document_uploads(self) -> None:
        source = self.write_pdf(
            self.temp_dir / "source.pdf",
            [
                "SYNTHETIC DUPLICATE RECORD - NOT A REAL PATIENT. "
                "Patient: Synthetic Patient D. Diagnosis: Asthma. "
                "Medication: Salbutamol inhaler as needed."
            ],
        )
        data = source.read_bytes()

        with TestClient(app) as client:
            first = client.post(
                "/api/upload",
                files={"file": ("duplicate.pdf", data, "application/pdf")},
            )
            blocked = client.post(
                "/api/upload",
                files={"file": ("duplicate.pdf", data, "application/pdf")},
            )
            self.assertEqual(
                sorted(path.name for path in self.upload_dir.iterdir()),
                ["duplicate.pdf"],
            )
            self.assertEqual(vector_store.count_chunks(), 1)
            confirmed = client.post(
                "/api/upload",
                files={"file": ("duplicate.pdf", data, "application/pdf")},
                data={"allow_duplicate": "true"},
            )
            blocked_again = client.post(
                "/api/upload",
                files={"file": ("duplicate.pdf", data, "application/pdf")},
            )

        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["filename"], "duplicate.pdf")

        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(
            blocked.json(),
            {
                "detail": {
                    "code": "duplicate_file",
                    "message": (
                        'A file named "duplicate.pdf" already exists in the database.'
                    ),
                    "filename": "duplicate.pdf",
                    "suggested_filename": "duplicate_1.pdf",
                }
            },
        )

        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        self.assertEqual(confirmed.json()["filename"], "duplicate_1.pdf")
        self.assertTrue(vector_store.has_file("duplicate.pdf"))
        self.assertTrue(vector_store.has_file("duplicate_1.pdf"))
        self.assertEqual(vector_store.count_chunks(), 2)

        self.assertEqual(blocked_again.status_code, 409, blocked_again.text)
        self.assertEqual(
            blocked_again.json()["detail"]["suggested_filename"],
            "duplicate_2.pdf",
        )
        self.assertEqual(
            sorted(path.name for path in self.upload_dir.iterdir()),
            ["duplicate.pdf", "duplicate_1.pdf"],
        )

        for filename in ("duplicate.pdf", "duplicate_1.pdf"):
            context = normalize_ws(
                rag_service.retrieve_context(
                    "What medication is used for asthma?", [filename]
                )
            )
            self.assertIn(filename, context)
            self.assertIn("Salbutamol inhaler as needed", context)

        # Re-ingesting the same stored filename is idempotent.
        self.assertEqual(rag_service.ingest_file("duplicate.pdf"), 0)
        self.assertEqual(vector_store.count_chunks(), 2)

    def test_cancelled_upload_is_cleaned_up(self) -> None:
        self.write_pdf(
            self.upload_dir / "cancelled.pdf",
            [
                "SYNTHETIC CANCELLED RECORD - NOT A REAL PATIENT. "
                "Patient: Synthetic Patient C. Diagnosis: Migraine."
            ],
        )
        original_ingest = uploads_route.ingest_file
        calls = []

        def slow_ingest(filename: str) -> int:
            calls.append(filename)
            time.sleep(0.05)
            return original_ingest(filename)

        class DisconnectingRequest:
            def __init__(self) -> None:
                self.checks = 0

            async def is_disconnected(self) -> bool:
                self.checks += 1
                return self.checks > 1

        request = DisconnectingRequest()
        with (
            patch.object(uploads_route, "ingest_file", side_effect=slow_ingest),
            patch.object(uploads_route, "INGESTION_POLL_INTERVAL", 0.005),
        ):
            completed = asyncio.run(
                uploads_route._ingest_upload(request, "cancelled.pdf")
            )

        self.assertFalse(completed)
        self.assertGreaterEqual(request.checks, 2)
        self.assertEqual(calls, ["cancelled.pdf"])
        self.assertFalse((self.upload_dir / "cancelled.pdf").exists())
        self.assertEqual(vector_store.count_chunks(), 0)

    def test_index_persists_across_backend_restart(self) -> None:
        writer = (
            "import sys\n"
            "from pathlib import Path\n"
            "from app.services import vector_store\n"
            "vector_store.CHROMA_DIR = Path(sys.argv[1])\n"
            "vector_store._client = None\n"
            "vector_store.replace_file_chunks(\n"
            "    'persisted.pdf', 'pdf', ['Synthetic persistent fact PERSIST-42.'],\n"
            "    [[1.0, 0.0, 0.0]],\n"
            ")\n"
            "print(vector_store.count_chunks())\n"
        )
        reader = (
            "import json, sys\n"
            "from pathlib import Path\n"
            "from app.services import vector_store\n"
            "vector_store.CHROMA_DIR = Path(sys.argv[1])\n"
            "vector_store._client = None\n"
            "print(json.dumps({\n"
            "    'count': vector_store.count_chunks(),\n"
            "    'results': vector_store.query_chunks([1.0, 0.0, 0.0], 10),\n"
            "}))\n"
        )
        write_result = subprocess.run(
            [sys.executable, "-c", writer, str(self.chroma_dir)],
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(write_result.stdout.strip().splitlines()[-1], "1")
        read_result = subprocess.run(
            [sys.executable, "-c", reader, str(self.chroma_dir)],
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(read_result.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["count"], 1)
        self.assertEqual(len(payload["results"]), 1)
        persisted = payload["results"][0]
        self.assertEqual(persisted["filename"], "persisted.pdf")
        self.assertEqual(persisted["chunk_index"], 0)
        self.assertEqual(persisted["text"], "Synthetic persistent fact PERSIST-42.")
        self.assertAlmostEqual(persisted["distance"], 0.0, places=4)

    def test_invalid_and_unsupported_attachments(self) -> None:
        with TestClient(app) as client:
            empty = client.post(
                "/api/upload", files={"file": ("empty.pdf", b"", "application/pdf")}
            )
            self.assertEqual(empty.status_code, 400)
            self.assertIn("empty", empty.json()["detail"].lower())

            text_upload = client.post(
                "/api/upload",
                files={"file": ("notes.txt", b"synthetic notes", "text/plain")},
            )
            self.assertEqual(text_upload.status_code, 200, text_upload.text)
            self.assertEqual(vector_store.count_chunks(), 0)
            self.assertFalse(vector_store.has_file("notes.txt"))

            bad_pdf_upload = client.post(
                "/api/upload",
                files={"file": ("bad.pdf", b"not a real pdf", "application/pdf")},
            )
            self.assertEqual(bad_pdf_upload.status_code, 200, bad_pdf_upload.text)
            self.assertEqual(vector_store.count_chunks(), 0)

            bad_png_upload = client.post(
                "/api/upload",
                files={"file": ("bad.png", b"not a real image", "image/png")},
            )
            self.assertEqual(bad_png_upload.status_code, 200, bad_png_upload.text)
            self.assertEqual(vector_store.count_chunks(), 0)

            with patch.object(ai_service, "AI_API_KEY", "test-key"):
                missing_chat = client.post(
                    "/api/chat",
                    json={"message": "Read this", "files": ["missing.pdf"]},
                )
                bad_pdf_chat = client.post(
                    "/api/chat",
                    json={"message": "Read this", "files": ["bad.pdf"]},
                )
                bad_png_chat = client.post(
                    "/api/chat",
                    json={"message": "Read this", "files": ["bad.png"]},
                )
                unsafe_chat = client.post(
                    "/api/chat",
                    json={"message": "Read this", "files": ["../bad.pdf"]},
                )

        self.assertEqual(missing_chat.status_code, 400)
        self.assertEqual(
            missing_chat.json()["detail"], "Attached file not found: missing.pdf."
        )
        self.assertEqual(bad_pdf_chat.status_code, 400)
        self.assertEqual(
            bad_pdf_chat.json()["detail"], "Could not read the PDF file: bad.pdf."
        )
        self.assertEqual(bad_png_chat.status_code, 400)
        self.assertEqual(
            bad_png_chat.json()["detail"], "Could not read the image file: bad.png."
        )
        self.assertEqual(unsafe_chat.status_code, 422)

    def test_chat_endpoint_uses_grounded_context(self) -> None:
        self.write_patient_pdfs()
        rag_service.ingest_file("synthetic_patient_a.pdf")

        with patch.object(ai_service, "AI_API_KEY", "test-key"), patch.object(
            rag_service, "request_chat_completion", return_value="Grounded API reply."
        ) as chat:
            with TestClient(app) as client:
                response = client.post(
                    "/api/chat",
                    json={
                        "message": "What medication is Synthetic Patient A taking?"
                    },
                )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json(),
            {
                "reply": "Grounded API reply.",
                "sources": ["synthetic_patient_a.pdf"],
                "source_previews": [
                    {
                        "filename": "synthetic_patient_a.pdf",
                        "page": 1,
                        "kind": "pdf",
                    }
                ],
                "show_inline_source": False,
                "warnings": [],
            },
        )
        messages = chat.call_args.args[0]
        self.assertEqual(messages[0]["content"], rag_service.QA_SYSTEM_PROMPT)
        user_prompt = normalize_ws(messages[1]["content"])
        self.assertIn("Retrieved document context:", user_prompt)
        self.assertIn("synthetic_patient_a.pdf", user_prompt)
        self.assertIn("Metformin 500 mg twice daily", user_prompt)
        self.assertIn("What medication is Synthetic Patient A taking?", user_prompt)

    def test_chat_endpoint_general_fallback_without_documents(self) -> None:
        with patch.object(ai_service, "AI_API_KEY", "test-key"), patch.object(
            ai_service, "request_chat_completion", return_value="General reply."
        ) as chat:
            with TestClient(app) as client:
                response = client.post(
                    "/api/chat", json={"message": "What is the capital of France?"}
                )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json(),
            {
                "reply": "General reply.",
                "sources": [],
                "source_previews": [],
                "show_inline_source": False,
                "warnings": [],
            },
        )
        messages = chat.call_args.args[0]
        self.assertEqual(messages[0]["content"], ai_service.SYSTEM_PROMPT)
        self.assertEqual(messages[1]["content"], "What is the capital of France?")

    def test_image_and_document_source_attribution(self) -> None:
        image = {"filename": "photo.png", "data_url": "data:image/png;base64,AAAA"}
        with patch.object(ai_service, "ensure_files_ingested"), patch.object(
            ai_service, "extract_attached_images", return_value=[image]
        ), patch.object(
            ai_service,
            "retrieve_context_with_source_previews",
            return_value=(
                "--- doc.pdf (chunk 0) ---\ndoc text",
                ["doc.pdf"],
                [{"filename": "doc.pdf", "page": 2, "kind": "pdf"}],
            ),
        ), patch.object(
            ai_service, "request_chat_completion", return_value="Image and doc answer."
        ):
            reply, sources, previews = asyncio.run(
                ai_service.generate_reply_with_source_previews(
                    "What does this show?", ["photo.png", "doc.pdf"]
                )
            )
        self.assertEqual(reply, "Image and doc answer.")
        self.assertEqual(sources, ["photo.png", "doc.pdf"])
        self.assertEqual(
            previews,
            [
                {"filename": "photo.png", "page": None, "kind": "image"},
                {"filename": "doc.pdf", "page": 2, "kind": "pdf"},
            ],
        )

        with patch.object(ai_service, "ensure_files_ingested"), patch.object(
            ai_service, "extract_attached_images", return_value=[image]
        ), patch.object(
            ai_service, "retrieve_context_with_source_previews", return_value=("", [], [])
        ), patch.object(
            ai_service, "request_chat_completion", return_value="Image only answer."
        ):
            reply, sources, previews = asyncio.run(
                ai_service.generate_reply_with_source_previews(
                    "What does this show?", ["photo.png"]
                )
            )
        self.assertEqual(reply, "Image only answer.")
        self.assertEqual(sources, ["photo.png"])
        self.assertEqual(
            previews, [{"filename": "photo.png", "page": None, "kind": "image"}]
        )

    def test_chat_endpoint_returns_image_source_preview(self) -> None:
        image = {"filename": "synthetic_image.png", "data_url": "data:image/png;base64,AAAA"}
        with patch.object(ai_service, "AI_API_KEY", "test-key"), patch.object(
            ai_service, "ensure_files_ingested"
        ), patch.object(
            ai_service, "extract_attached_images", return_value=[image]
        ), patch.object(
            ai_service,
            "retrieve_context_with_source_previews",
            return_value=("", [], []),
        ), patch.object(
            ai_service, "request_chat_completion", return_value="Image API reply."
        ):
            with TestClient(app) as client:
                response = client.post(
                    "/api/chat",
                    json={
                        "message": "What does this image show?",
                        "files": ["synthetic_image.png"],
                    },
                )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json(),
            {
                "reply": "Image API reply.",
                "sources": ["synthetic_image.png"],
                "source_previews": [
                    {
                        "filename": "synthetic_image.png",
                        "page": None,
                        "kind": "image",
                    }
                ],
                "show_inline_source": False,
                "warnings": [],
            },
        )

    def test_show_source_request_returns_inline_preview(self) -> None:
        for message in (
            "show me the source",
            "Can you show me the source please?",
            "display the sources",
            "open the pdf",
        ):
            self.assertTrue(ai_service.is_show_source_request(message))
        for message in (
            "What does the source say about medication?",
            "What does this image show?",
            "Summarize the uploaded document.",
        ):
            self.assertFalse(ai_service.is_show_source_request(message))

        preview = [
            {"filename": "synthetic_patient_a.pdf", "page": 2, "kind": "pdf"}
        ]
        with patch.object(
            ai_service, "extract_attached_images", return_value=[]
        ), patch.object(
            ai_service,
            "retrieve_context_with_source_previews",
            return_value=(
                "--- synthetic_patient_a.pdf (chunk 0) ---\ntext",
                ["synthetic_patient_a.pdf"],
                preview,
            ),
        ), patch.object(
            ai_service,
            "request_chat_completion",
            side_effect=AssertionError("Chat must not be called for show-source requests."),
        ):
            reply, sources, previews, show_inline_source, warnings = asyncio.run(
                ai_service.generate_reply_with_source_details("show me the source")
            )
        self.assertEqual(reply, ai_service.SHOW_SOURCE_REPLY)
        self.assertEqual(sources, ["synthetic_patient_a.pdf"])
        self.assertEqual(previews, preview)
        self.assertTrue(show_inline_source)
        self.assertEqual(warnings, [])

        image = {"filename": "synthetic_image.png", "data_url": "data:image/png;base64,AAAA"}
        with patch.object(ai_service, "AI_API_KEY", "test-key"), patch.object(
            ai_service, "ensure_files_ingested"
        ), patch.object(
            ai_service, "extract_attached_images", return_value=[image]
        ), patch.object(
            ai_service,
            "retrieve_context_with_source_previews",
            return_value=("", [], []),
        ), patch.object(
            ai_service,
            "request_chat_completion",
            side_effect=AssertionError("Chat must not be called for show-source requests."),
        ):
            with TestClient(app) as client:
                response = client.post(
                    "/api/chat",
                    json={
                        "message": "Show me the source",
                        "files": ["synthetic_image.png"],
                    },
                )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json(),
            {
                "reply": ai_service.SHOW_SOURCE_REPLY,
                "sources": ["synthetic_image.png"],
                "source_previews": [
                    {
                        "filename": "synthetic_image.png",
                        "page": None,
                        "kind": "image",
                    }
                ],
                "show_inline_source": True,
                "warnings": [],
            },
        )

        with patch.object(
            ai_service, "extract_attached_images", return_value=[]
        ), patch.object(
            ai_service,
            "retrieve_context_with_source_previews",
            return_value=("", [], []),
        ), patch.object(
            ai_service,
            "request_chat_completion",
            side_effect=AssertionError("Chat must not be called for show-source requests."),
        ):
            reply, sources, previews, show_inline_source, warnings = asyncio.run(
                ai_service.generate_reply_with_source_details("show me the source")
            )
        self.assertEqual(reply, ai_service.SHOW_SOURCE_UNAVAILABLE_REPLY)
        self.assertEqual(sources, [])
        self.assertEqual(previews, [])
        self.assertFalse(show_inline_source)
        self.assertEqual(warnings, [])

    def test_pdf_page_metadata_and_source_preview_endpoint(self) -> None:
        from PIL import Image

        self.write_pdf(
            self.upload_dir / "synthetic_multipage.pdf",
            [
                "SYNTHETIC MULTIPAGE RECORD - NOT A REAL PATIENT. "
                "Page one: Patient E has a diagnosis of asthma and uses a "
                "salbutamol inhaler as needed.",
                "SYNTHETIC MULTIPAGE RECORD - NOT A REAL PATIENT. "
                "Page two: Patient E reports a known allergy to penicillin "
                "and no other allergies.",
            ],
        )
        self.assertEqual(rag_service.ingest_file("synthetic_multipage.pdf"), 2)

        query_embedding = hash_embed_texts(["Patient E allergy penicillin"])[0]
        results = vector_store.query_chunks(query_embedding, 10)
        page_by_text = {result["text"]: result["page"] for result in results}
        page_one_text = next(text for text in page_by_text if "Page one" in text)
        page_two_text = next(text for text in page_by_text if "Page two" in text)
        self.assertEqual(page_by_text[page_one_text], 1)
        self.assertEqual(page_by_text[page_two_text], 2)

        context, sources, previews = rag_service.retrieve_context_with_source_previews(
            "What allergy does Patient E report on page two?"
        )
        self.assertEqual(sources, ["synthetic_multipage.pdf"])
        self.assertEqual(
            {(preview["filename"], preview["page"], preview["kind"]) for preview in previews},
            {
                ("synthetic_multipage.pdf", 1, "pdf"),
                ("synthetic_multipage.pdf", 2, "pdf"),
            },
        )
        self.assertIn("Page one", context)
        self.assertIn("Page two", context)

        image_path = self.upload_dir / "synthetic_photo.png"
        Image.new("RGB", (64, 48), (120, 180, 220)).save(image_path)
        (self.upload_dir / "broken.pdf").write_bytes(b"not a pdf")

        with TestClient(app) as client:
            page_one = client.get(
                "/api/source-preview",
                params={"filename": "synthetic_multipage.pdf", "page": 1},
            )
            page_two = client.get(
                "/api/source-preview",
                params={"filename": "synthetic_multipage.pdf", "page": 2},
            )
            default_page = client.get(
                "/api/source-preview",
                params={"filename": "synthetic_multipage.pdf"},
            )
            missing_page = client.get(
                "/api/source-preview",
                params={"filename": "synthetic_multipage.pdf", "page": 3},
            )
            image_preview = client.get(
                "/api/source-preview",
                params={"filename": "synthetic_photo.png"},
            )
            source_pdf_file = client.get(
                "/api/source-file",
                params={"filename": "synthetic_multipage.pdf"},
            )
            source_image_file = client.get(
                "/api/source-file",
                params={"filename": "synthetic_photo.png"},
            )
            missing_preview = client.get(
                "/api/source-preview",
                params={"filename": "missing.pdf", "page": 1},
            )
            broken_preview = client.get(
                "/api/source-preview",
                params={"filename": "broken.pdf", "page": 1},
            )
            unsafe_preview = client.get(
                "/api/source-preview",
                params={"filename": "../source.pdf", "page": 1},
            )

        for response in (page_one, page_two, default_page):
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["content-type"], "image/png")
            self.assertTrue(response.content.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(image_preview.status_code, 200, image_preview.text)
        self.assertEqual(image_preview.headers["content-type"], "image/png")
        self.assertTrue(image_preview.content.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(source_pdf_file.status_code, 200, source_pdf_file.text)
        self.assertEqual(source_pdf_file.headers["content-type"], "application/pdf")
        self.assertEqual(
            source_pdf_file.headers["content-disposition"], "inline"
        )
        self.assertEqual(
            source_pdf_file.content,
            (self.upload_dir / "synthetic_multipage.pdf").read_bytes(),
        )
        self.assertEqual(source_image_file.status_code, 400)
        self.assertEqual(
            source_image_file.json()["detail"],
            "Not a PDF file: synthetic_photo.png.",
        )
        self.assertEqual(missing_page.status_code, 400)
        self.assertIn("Page 3 does not exist", missing_page.json()["detail"])
        self.assertEqual(missing_preview.status_code, 400)
        self.assertEqual(
            missing_preview.json()["detail"],
            "Attached file not found: missing.pdf.",
        )
        self.assertEqual(broken_preview.status_code, 400)
        self.assertEqual(
            broken_preview.json()["detail"],
            "Could not read the PDF file: broken.pdf.",
        )
        self.assertEqual(unsafe_preview.status_code, 400)
        self.assertEqual(unsafe_preview.json()["detail"], "Invalid attachment filename.")

    def test_clear_rag_removes_chunks_and_uploads_and_allows_new_upload(self) -> None:
        from PIL import Image

        self.write_patient_pdfs()
        chunk_count = rag_service.ingest_file("synthetic_patient_a.pdf")
        self.assertGreater(chunk_count, 0)
        Image.new("RGB", (32, 24), (90, 140, 200)).save(
            self.upload_dir / "synthetic_extra.png"
        )
        upload_count = len(list(self.upload_dir.iterdir()))
        self.assertEqual(upload_count, 3)

        with TestClient(app) as client:
            cleared = client.delete("/api/rag")
            cleared_again = client.delete("/api/rag")

        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertEqual(
            cleared.json(),
            {
                "message": "All information was removed from RAG.",
                "cleared_chunks": chunk_count,
                "removed_files": upload_count,
            },
        )
        self.assertEqual(vector_store.count_chunks(), 0)
        self.assertFalse(vector_store.has_file("synthetic_patient_a.pdf"))
        self.assertEqual(list(self.upload_dir.iterdir()), [])

        self.assertEqual(cleared_again.status_code, 200, cleared_again.text)
        self.assertEqual(cleared_again.json()["cleared_chunks"], 0)
        self.assertEqual(cleared_again.json()["removed_files"], 0)

        new_pdf = self.write_pdf(
            self.temp_dir / "new_source.pdf",
            [
                "SYNTHETIC NEW RECORD - NOT A REAL PATIENT. "
                "Unique marker: NEW-RAG-FACT-99."
            ],
        )
        with TestClient(app) as client:
            upload = client.post(
                "/api/upload",
                files={
                    "file": (
                        "new_after_clear.pdf",
                        new_pdf.read_bytes(),
                        "application/pdf",
                    )
                },
            )
        self.assertEqual(upload.status_code, 200, upload.text)
        self.assertTrue(vector_store.has_file("new_after_clear.pdf"))
        self.assertEqual(vector_store.count_chunks(), 1)
        context = rag_service.retrieve_context("What is the unique marker?")
        self.assertIn("NEW-RAG-FACT-99", context)

    def test_library_lists_uploaded_documents(self) -> None:
        from PIL import Image

        self.write_pdf(
            self.upload_dir / "synthetic_multipage.pdf",
            [
                "SYNTHETIC PAGE ONE - NOT A REAL PATIENT.",
                "SYNTHETIC PAGE TWO - NOT A REAL PATIENT.",
            ],
        )
        Image.new("RGB", (32, 24), (10, 20, 30)).save(
            self.upload_dir / "synthetic_photo.png"
        )
        (self.upload_dir / "synthetic_notes.txt").write_text(
            "Synthetic notes.", encoding="utf-8"
        )
        (self.upload_dir / "synthetic_broken.pdf").write_bytes(b"not a pdf")

        with TestClient(app) as client:
            response = client.get("/api/library")

        self.assertEqual(response.status_code, 200, response.text)
        documents = response.json()["documents"]
        self.assertEqual(
            [document["filename"] for document in documents],
            [
                "synthetic_broken.pdf",
                "synthetic_multipage.pdf",
                "synthetic_notes.txt",
                "synthetic_photo.png",
            ],
        )
        by_name = {document["filename"]: document for document in documents}
        self.assertEqual(
            by_name["synthetic_multipage.pdf"],
            {
                "filename": "synthetic_multipage.pdf",
                "kind": "pdf",
                "page_count": 2,
                "size_bytes": (self.upload_dir / "synthetic_multipage.pdf")
                .stat()
                .st_size,
                "extraction_status": None,
                "uncertain_pages": [],
            },
        )
        self.assertEqual(
            by_name["synthetic_photo.png"],
            {
                "filename": "synthetic_photo.png",
                "kind": "image",
                "page_count": None,
                "size_bytes": (self.upload_dir / "synthetic_photo.png")
                .stat()
                .st_size,
                "extraction_status": None,
                "uncertain_pages": [],
            },
        )
        self.assertEqual(by_name["synthetic_notes.txt"]["kind"], "file")
        self.assertIsNone(by_name["synthetic_notes.txt"]["page_count"])
        self.assertEqual(by_name["synthetic_broken.pdf"]["kind"], "pdf")
        self.assertEqual(by_name["synthetic_broken.pdf"]["page_count"], 0)

        with TestClient(app) as client:
            cleared = client.delete("/api/rag")
            empty_library = client.get("/api/library")
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertEqual(empty_library.status_code, 200, empty_library.text)
        self.assertEqual(empty_library.json(), {"documents": []})

    def test_delete_single_library_document_removes_file_and_chunks(self) -> None:
        self.write_patient_pdfs()
        chunks_a = rag_service.ingest_file("synthetic_patient_a.pdf")
        chunks_b = rag_service.ingest_file("synthetic_patient_b.pdf")
        self.assertGreater(chunks_a, 0)
        self.assertGreater(chunks_b, 0)
        self.assertEqual(vector_store.count_chunks(), chunks_a + chunks_b)

        with TestClient(app) as client:
            deleted = client.delete("/api/library/synthetic_patient_a.pdf")
            missing = client.delete("/api/library/synthetic_patient_a.pdf")
            library = client.get("/api/library")

        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(
            deleted.json(),
            {
                "message": "File deleted successfully: synthetic_patient_a.pdf",
                "filename": "synthetic_patient_a.pdf",
                "removed_chunks": chunks_a,
            },
        )
        self.assertFalse((self.upload_dir / "synthetic_patient_a.pdf").exists())
        self.assertTrue((self.upload_dir / "synthetic_patient_b.pdf").is_file())
        self.assertFalse(vector_store.has_file("synthetic_patient_a.pdf"))
        self.assertTrue(vector_store.has_file("synthetic_patient_b.pdf"))
        self.assertEqual(vector_store.count_chunks(), chunks_b)
        self.assertEqual(
            [document["filename"] for document in library.json()["documents"]],
            ["synthetic_patient_b.pdf"],
        )

        self.assertEqual(missing.status_code, 400)
        self.assertEqual(
            missing.json()["detail"],
            "Attached file not found: synthetic_patient_a.pdf.",
        )

        with self.assertRaises(HTTPException) as invalid_context:
            library_service.delete_library_document("../synthetic_patient_b.pdf")
        self.assertEqual(invalid_context.exception.status_code, 400)
        self.assertEqual(invalid_context.exception.detail, "Invalid attachment filename.")
        self.assertTrue((self.upload_dir / "synthetic_patient_b.pdf").is_file())
        self.assertEqual(vector_store.count_chunks(), chunks_b)

    def test_calendar_extracts_document_dates_and_sorts_documents(self) -> None:
        for text, expected in (
            ("Discharge date: 2026-03-12", "2026-03-12"),
            ("Report date: 12/25/2025", "2025-12-25"),
            ("Dated 5th March, 2025", "2025-03-05"),
            ("Date of admission: 12/03/2025", "2025-03-12"),
            ("Date of birth: 01/02/1980", None),
            ("01/01/1980 (DOB)", None),
            ("No dates are mentioned here.", None),
        ):
            self.assertEqual(calendar_service.extract_document_date(text), expected)

        self.write_pdf(
            self.upload_dir / "synthetic_old_report.pdf",
            [
                "SYNTHETIC OLD REPORT - NOT A REAL PATIENT. "
                "Report date: 2024-11-03. Diagnosis: Synthetic condition."
            ],
        )
        self.write_pdf(
            self.upload_dir / "synthetic_newer_discharge.pdf",
            [
                "SYNTHETIC DISCHARGE RECORD - NOT A REAL PATIENT. "
                "DOB: 01/01/1980. Admission date: 10/03/2025. "
                "Discharge date: 15/03/2025."
            ],
        )
        self.write_pdf(
            self.upload_dir / "synthetic_undated.pdf",
            ["SYNTHETIC UNDATED RECORD - NOT A REAL PATIENT. No dates here."],
        )
        self.write_pdf(
            self.upload_dir / "synthetic_dob_only.pdf",
            [
                "SYNTHETIC BIRTH RECORD - NOT A REAL PATIENT. "
                "Date of birth: 01/02/1980."
            ],
        )
        (self.upload_dir / "synthetic_notes.txt").write_text(
            "Synthetic notes with a date: 2025-01-09.", encoding="utf-8"
        )

        for filename in (
            "synthetic_old_report.pdf",
            "synthetic_newer_discharge.pdf",
            "synthetic_undated.pdf",
            "synthetic_dob_only.pdf",
        ):
            self.assertGreaterEqual(rag_service.ingest_file(filename), 0)

        with TestClient(app) as client:
            response = client.get("/api/calendar")

        self.assertEqual(response.status_code, 200, response.text)
        documents = response.json()["documents"]
        self.assertEqual(
            [document["filename"] for document in documents],
            [
                "synthetic_newer_discharge.pdf",
                "synthetic_old_report.pdf",
                "synthetic_dob_only.pdf",
                "synthetic_notes.txt",
                "synthetic_undated.pdf",
            ],
        )
        by_name = {document["filename"]: document for document in documents}
        self.assertEqual(
            by_name["synthetic_newer_discharge.pdf"]["document_date"],
            "2025-03-15",
        )
        self.assertEqual(
            by_name["synthetic_old_report.pdf"]["document_date"], "2024-11-03"
        )
        self.assertIsNone(by_name["synthetic_dob_only.pdf"]["document_date"])
        self.assertIsNone(by_name["synthetic_notes.txt"]["document_date"])
        self.assertIsNone(by_name["synthetic_undated.pdf"]["document_date"])
        for document in documents:
            self.assertIn("kind", document)
            self.assertIn("page_count", document)
            self.assertIn("size_bytes", document)

        with patch.object(
            calendar_service,
            "get_all_file_texts",
            side_effect=RuntimeError("synthetic index failure"),
        ):
            with TestClient(app) as client:
                failed = client.get("/api/calendar")
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(
            failed.json()["detail"],
            "Could not read the document calendar. Please try again.",
        )

        with TestClient(app) as client:
            cleared = client.delete("/api/rag")
            empty = client.get("/api/calendar")
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertEqual(empty.status_code, 200, empty.text)
        self.assertEqual(empty.json(), {"documents": []})


if __name__ == "__main__":
    unittest.main()
