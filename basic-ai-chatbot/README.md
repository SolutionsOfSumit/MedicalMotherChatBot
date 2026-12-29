# Basic AI Chatbot (MotherGPT)

A minimal, stateless AI chatbot.

- **Frontend:** React + Vite (JavaScript, plain CSS, Fetch API; XMLHttpRequest for upload progress/cancel)
- **Backend:** Python + FastAPI (Uvicorn, HTTPX, python-dotenv, Pydantic, python-multipart, PyMuPDF, RapidOCR, Pillow, pillow-heif, ChromaDB)
- **AI provider:** any OpenAI-compatible Chat Completions API (OpenAI by default), with Gemini/OpenAI-compatible embeddings for document search

The browser sends a question to `POST /api/chat`. The FastAPI backend calls the external AI API with HTTPX and returns the reply together with the source filename(s), page/image preview details, and unverified-extraction warnings used from indexed documents or attached images. Files selected with the paperclip button are staged above the input box and sent to `POST /api/upload` only when you press Enter/Send; they are saved in `backend/uploads/`. While files upload, a loading screen shows a progress bar with percentage and a Cancel button, and your chat message is held until the uploads finish (or discarded if you cancel). If a filename already exists, the app warns you and asks whether to proceed; confirming saves a numbered copy (`name_1.ext`). Uploaded PDFs and images go through a hybrid document pipeline: digital PDF pages are read directly with PyMuPDF; scanned or handwritten PDF pages are rendered to images and transcribed with Gemini Vision (with a flagged RapidOCR fallback); standalone images are transcribed with Gemini Vision. Extraction returns structured text plus flagged uncertain segments, never guesses illegible values, and only applies safe non-critical corrections (every applied or blocked correction is recorded). Extracted text is stored separately from the original upload in `backend/extracted/<filename>.json` (gitignored) with per-page method, uncertainty flags, validation state, and manual verification; the original PDF/image is never modified. The extracted text is chunked (PDF pages keep their page number and chunks from unverified uncertain pages carry an explicit warning), embedded through the same AI provider's embeddings API (`gemini-embedding-001` for Gemini), and stored in a local ChromaDB database (`backend/chroma_db/`). When you ask a question, the backend embeds the question, retrieves the most relevant chunks from ChromaDB, and includes them in the prompt so the AI can answer from your uploaded documents; answers citing unverified/uncertain pages include a verification warning and the prompt forbids guessing medication names, dosages, dates, or INR values. In the **Library** tab, **Review text** opens the extracted text for manual editing and verification, then saves and re-indexes it. Attached images are also sent directly to the vision model when attached. The **Calendar** tab lists uploaded documents sorted by a date extracted from each document's indexed text (undated documents appear last) and shows a compact GitHub-style side calendar coloring days that have documents. The conversation itself lives only in React state and disappears on refresh; each question is answered independently (previous messages are not sent to the AI).

## Project structure

```
basic-ai-chatbot/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py          # loads .env and exposes settings
│   │   ├── main.py            # FastAPI app + CORS + router mounting
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── chat.py        # POST /api/chat
│   │   │   ├── calendar.py    # GET /api/calendar (date-sorted documents + activity dates)
│   │   │   ├── documents.py   # GET/PUT /api/documents/{filename}/extraction
│   │   │   ├── library.py     # GET /api/library + DELETE /api/library/{filename}
│   │   │   ├── previews.py    # GET /api/source-preview + GET /api/source-file
│   │   │   ├── rag.py         # DELETE /api/rag (clear all RAG data)
│   │   │   └── uploads.py     # POST /api/upload
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── ai_client.py      # HTTPX call to the AI chat/vision API
│   │   │   ├── ai_service.py     # chat prompt building + retrieval
│   │   │   ├── calendar_service.py # extracts document dates from indexed text and sorts documents
│   │   │   ├── chunking_service.py # splits extracted text into overlapping chunks
│   │   │   ├── document_pipeline.py # hybrid PyMuPDF/Gemini Vision/OCR extraction, page chunks, warnings
│   │   │   ├── embedding_service.py # Gemini/OpenAI-compatible embeddings API
│   │   │   ├── extraction_store.py # per-document extracted-text JSON store in backend/extracted/
│   │   │   ├── image_service.py  # Pillow image normalization for vision
│   │   │   ├── library_service.py # lists and individually deletes uploaded documents
│   │   │   ├── pdf_service.py    # PyMuPDF digital text/pages + RapidOCR fallback for scanned PDFs
│   │   │   ├── rag_service.py    # ingest files, retrieve context, grounded document QA pipeline
│   │   │   ├── validation_service.py # critical-value detection and correction safeguards
│   │   │   ├── vector_store.py   # ChromaDB persistent storage
│   │   │   └── vision_service.py # Gemini vision structured page transcription for indexing
│   │   └── schemas/
│   │       ├── __init__.py
│   │       ├── calendar.py    # calendar document/date response models
│   │       ├── chat.py        # Pydantic request/response models
│   │       ├── documents.py   # extraction review/update request/response models
│   │       ├── library.py     # library document list/delete models
│   │       ├── rag.py         # clear-RAG response model
│   │       └── upload.py      # upload response model
│   ├── chroma_db/             # ChromaDB vector store (auto-created, gitignored)
│   ├── extracted/             # extracted text records (auto-created, gitignored)
│   ├── uploads/               # uploaded files (auto-created, gitignored)
│   ├── venv/                  # local virtual environment (gitignored)
│   ├── .env                   # local settings/secrets (gitignored)
│   ├── .env.example           # template for .env
│   ├── .gitignore
│   ├── requirements.txt
│   ├── run.py                 # local Uvicorn launcher using BACKEND_HOST/BACKEND_PORT
│   └── tests/
│       ├── test_rag_pipeline.py # offline RAG unit/API tests (temp storage, fake embeddings/chat)
│       └── test_hybrid_pipeline.py # offline hybrid extraction/validation/review tests
├── frontend/
│   ├── public/
│   │   └── favicon.svg
│   ├── src/
│   │   ├── components/
│   │   │   ├── ChatWindow.jsx
│   │   │   ├── Message.jsx
│   │   │   ├── ExtractionReviewModal.jsx
│   │   │   ├── ClearRagDialog.jsx
│   │   │   ├── DuplicateFileDialog.jsx
│   │   │   ├── UploadProgressDialog.jsx
│   │   │   ├── CalendarView.jsx
│   │   │   ├── LibraryView.jsx
│   │   │   ├── LibraryDocumentModal.jsx
│   │   │   └── ChatInput.jsx
│   │   ├── services/
│   │   │   └── chatService.js
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   └── App.css
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   ├── .env                   # local frontend settings (gitignored)
│   ├── .env.example           # template for frontend URL/ports
│   └── .gitignore
└── README.md
```

## Prerequisites

- Python 3.10+ (tested with Python 3.13)
- Node.js 20.19+ and npm (tested with Node 24 and npm 11)
- An API key for an OpenAI-compatible Chat Completions API (for example, an OpenAI API key)

## APIs and environment variables

### API used

- **OpenAI-compatible Chat Completions API:** `POST https://api.openai.com/v1/chat/completions`
  - Called only by the backend, in `backend/app/services/ai_client.py` (via `ai_service.py` for chat and `vision_service.py` for image indexing), using HTTPX.
  - The API key never reaches the browser.
  - Any OpenAI-compatible Chat Completions endpoint can be used instead by changing `AI_API_URL` and `AI_MODEL`.
- **Embeddings API:** derived from `AI_API_URL` (for Gemini: `https://generativelanguage.googleapis.com/v1beta/openai/embeddings`), called in `backend/app/services/embedding_service.py` using the same `AI_API_KEY`. Default embedding model is `gemini-embedding-001` for Gemini endpoints and `text-embedding-3-small` for OpenAI; override with `AI_EMBEDDING_MODEL`/`AI_EMBEDDING_URL`. No local embedding model is used.

### Local backend endpoints

- **`POST /api/chat`** — JSON body `{ "message": "...", "files": ["saved-name.pdf"] }` (`message` 1–4000 chars; `files` optional, max 20 saved filenames from `/api/upload`), returns `{ "reply": "...", "sources": ["saved-name.pdf"], "source_previews": [{ "filename": "saved-name.pdf", "page": 2, "kind": "pdf" }], "show_inline_source": false, "warnings": [] }`. `sources` lists the unique filenames whose retrieved chunks were included in the grounded context (plus directly attached image filenames); it is `[]` when the answer was a general response with no document context. `source_previews` lists the unique source pages used (`page` is 1-based for PDFs and `null` for images; `kind` is `"pdf"` or `"image"`). `warnings` lists human-readable verification warnings for cited pages/images whose stored extraction is unverified and still has flagged uncertain text (for example unverified critical medical values); it is `[]` when all cited passages are verified or have no uncertainty. When the user asks to show the source (for example `show me the source`, `display the sources`, `open the pdf`), the backend returns a short fixed reply, the document/image previews, and `"show_inline_source": true` without calling the chat model; if no uploaded source preview exists it returns a short notice with `false`. The frontend shows a **Source**/**Sources** list under each assistant answer bubble (or `Source: General response (no document source)` when there are no sources), plus a highlighted **Verify before relying on this answer** warning panel when `warnings` is non-empty. Each list item shows the filename and, for PDFs, the page number; clicking an item opens the full document in a viewer at that exact page (PDF iframe via `/api/source-file` with `#page=<n>`, or the full image via `/api/source-preview`). Chat answers do not show preview thumbnails, lightbox galleries, or inline PDF/image previews; that full-document preview flow lives in the **Library** tab. `show_inline_source` remains in the API response for compatibility but the frontend does not render inline previews.
  - If `files` are listed, any PDFs/images not already indexed are ingested first (hybrid extraction, chunking, embedding, ChromaDB storage). The hybrid pipeline in `document_pipeline.py`: digital PDF pages with at least 20 characters of PyMuPDF text use that text directly (`method: "digital"`); scanned or handwritten pages are rendered to PNG at 150 DPI and transcribed by Gemini Vision using a strict JSON prompt (`method: "vision"`), up to 20 vision pages per PDF and 30,000 extracted characters per document. If Gemini Vision fails, the page falls back to local RapidOCR (`method: "ocr"`) and is flagged for manual review. Standalone images (`.jpg`/`.jpeg`, `.png`, `.webp`, `.gif`, `.bmp`, `.tif`/`.tiff`, `.heic`/`.heif`/`.hif`, `.avif`, `.ico`, `.tga`, `.ppm`/`.pgm`/`.pbm`, `.pcx`, or image data with another/unknown extension) are normalized with Pillow (EXIF orientation, max 2048 px, converted to JPEG/PNG when needed; max 5 images per message, 4 MB each, 14 MB total), sent to the vision model as `image_url` parts, and transcribed with the same structured JSON prompt for indexing. Vision extraction returns `page_text`, `is_handwritten`, `has_uncertain_text`, `uncertain_segments` (`text`, `reason`, `categories`: `handwriting`/`medication`/`dosage`/`date`/`inr`/`other`), and `suggested_corrections`. `validation_service.py` marks uncertain segments as `critical` when they overlap medication names, dosages, dates, or INR values; it applies only non-critical corrections (each applied correction is recorded in `corrections`) and blocks/records any correction touching medication names, dosages, dates, or INR values in `rejected_corrections` while flagging them for manual review. Uncertain text is never guessed: the vision prompt instructs the model to write `[illegible]` instead. Extracted text is stored separately from the upload in `backend/extracted/<filename>.json` (per-page method, text, raw_text, handwritten flag, uncertain_segments, corrections, rejected_corrections, needs_review, verified/verified_at, plus document status `needs_review`/`ready`/`verified`, timestamps, and source size/SHA-256); the original PDF/image is never modified.
  - Retrieval: the question is embedded with the configured embedding model and the top 10 matching chunks (max 12,000 characters) are retrieved from ChromaDB and added to the prompt. Each retrieved section header includes the filename and page number (for PDFs). Chunks from unverified pages with flagged uncertain text include an explicit `[Unverified uncertain text on this page — verify manually, do not guess: ...]` footer; chunk metadata also records `uncertain`, `verified`, and `extraction_method`. When `files` are attached, retrieval is filtered to those files; without attachments, retrieval searches all indexed uploaded documents. Chunks are 1,000 characters with 200-character overlap. When relevant document context is present, the grounded QA pipeline in `rag_service.py` sends the question and excerpts to the configured AI model (Gemini) with instructions to answer document questions only from that context, acknowledge when the uploaded documents do not contain the answer, and never guess or silently correct medication names, dosages, dates, or INR values (general questions can still be answered normally).
  - Other file types are ignored for answering. The configured chat model must support image input (the current `gemini-3.5-flash-lite` does).
- **`GET /api/source-preview?filename=<saved-name>&page=<n>`** — returns an image preview for a saved upload: PDFs are rendered to PNG for the requested 1-based page (default page 1) with PyMuPDF at 144 DPI; images are normalized to browser-safe PNG/JPEG with Pillow (EXIF orientation applied). Returns `400 { "detail": "..." }` for invalid/missing filenames, missing pages, or unreadable/corrupt files. Responses carry `Cache-Control: private, max-age=300`.
- **`GET /api/source-file?filename=<saved-name>`** — returns the original PDF with `Content-Type: application/pdf` and `Content-Disposition: inline` so the frontend can embed it in an interactive PDF viewer (the Library/chat source document viewer opens it at `#page=<n>`); supports the same safe-filename checks and returns `400` for missing/non-PDF/unsafe filenames.
- **`GET /api/library`** — lists every file in `backend/uploads/`: returns `{ "documents": [{ "filename": "...", "kind": "pdf"|"image"|"file", "page_count": <n or null>, "size_bytes": <n>, "extraction_status": "needs_review"|"ready"|"verified"|null, "uncertain_pages": [<n>, ...] }] }` sorted by filename. PDF page counts are read with PyMuPDF (unreadable PDFs get `page_count: 0`); image types are detected by extension. `extraction_status`/`uncertain_pages` come from the stored extraction record (`null`/`[]` if the file has not been extracted yet); `uncertain_pages` lists 1-based PDF pages that are not verified and still have flagged uncertain text. Used by the frontend **Library** tab.
- **`GET /api/documents/{filename}/extraction`** — returns the stored extraction record for a PDF or image (`{ "filename", "kind", "page_count", "status", "extracted_at", "updated_at", "truncated", "pages": [{ "page", "method", "text", "handwritten", "uncertain_segments": [{ "text", "reason", "critical", "categories" }], "corrections": [{ "original", "corrected", "reason" }], "rejected_corrections": [{ ..., "blocked_categories" }], "needs_review", "verified", "verified_at", "extraction_error", "truncated" }], "manual_edits": [...] }`). If the file exists but has no stored record yet, it is extracted on demand and stored. Returns `400` for invalid/missing files (`Invalid attachment filename.` / `Attached file not found: <name>.`), non-PDF/non-image files (`Text extraction is only available for PDF and image files.`), or unreadable/empty-text PDFs (`No readable text was found in the PDF file: <name>.`).
- **`PUT /api/documents/{filename}/extraction`** — body `{ "pages": [{ "page": 1, "text": "...", "verified": true }] }` (1–100 page updates; `page` is the 1-based PDF page or `null` for an image; `text` max 100,000 chars). Updates the stored page text/verification flag (each change is appended to `manual_edits` with timestamps), recomputes the document `status`, saves the extraction JSON, and re-indexes the document's chunks in ChromaDB (embeddings regenerated; verified pages drop uncertainty footers/metadata). Returns the updated record plus `{ "message": "Extracted text saved and re-indexed (<n> chunks).", "reindexed_chunks": <n> }`. Returns `400` for invalid/missing files, non-extractable file types, or unknown/duplicate page numbers (`Page <n> does not exist in <name>.` / `Duplicate update for page <n>.`), and `500` if re-indexing fails. The original uploaded PDF/image is never changed.
- **`DELETE /api/library/{filename}`** — deletes a single uploaded document from the library: removes only that file's chunks from ChromaDB, deletes just that file from `backend/uploads/`, and deletes its stored extraction record from `backend/extracted/`, leaving other documents and their index entries untouched. Returns `{ "message": "File deleted successfully: <name>", "filename": "<name>", "removed_chunks": <n> }`. Returns `400 { "detail": "..." }` for invalid/missing filenames (`Invalid attachment filename.` / `Attached file not found: <name>.`) and `500` if the ChromaDB chunks or the file could not be removed. Used by each row's **Delete** button in the **Library** tab; upload the file again to re-add it.
- **`GET /api/calendar`** — returns every file in `backend/uploads/` enriched with a best-effort date extracted from its indexed text: `{ "documents": [{ "filename": "...", "kind": "pdf"|"image"|"file", "page_count": <n or null>, "size_bytes": <n>, "document_date": "YYYY-MM-DD" | null }] }`. Dated documents are sorted newest-first (same-date files alphabetically), followed by undated files alphabetically. Date extraction reads the file's indexed ChromaDB chunks and recognizes ISO, textual-month (`12 Mar 2025`, `12/Dec/2026`), and numeric day/month/year dates, preferring report/document/invoice/issue/discharge labels over admission/visit dates and ignoring dates of birth; files not indexed (for example `.txt`) or without a recognizable date get `document_date: null`. ChromaDB read failures return `500 { "detail": "Could not read the document calendar. Please try again." }`. No AI model call or new indexing is performed by this endpoint. Used by the frontend **Calendar** tab and its activity heatmap.
- **`DELETE /api/rag`** — removes all RAG information from the system: deletes every chunk from the ChromaDB collection (recreating it empty), deletes all saved files from `backend/uploads/`, and clears the extracted-text records in `backend/extracted/`. Returns `{ "message": "All information was removed from RAG.", "cleared_chunks": <n>, "removed_files": <n> }`; it is idempotent and returns zeros when already empty. New uploads are indexed normally afterward. The **Remove RAG data** header button opens a two-step confirmation dialog (Confirmation 1 of 2, then Confirmation 2 of 2) before calling this endpoint; confirming clears the current chat and shows the result message.
- **`POST /api/upload`** — multipart form field `file` plus optional `allow_duplicate` field (files selected in the UI are staged above the input and sent one per request when you press Enter/Send).
  - While uploading, the frontend shows a **loading screen** (`UploadProgressDialog.jsx`) with a progress bar, percentage, current filename/count, and a **Cancel upload** button. The request uses XMLHttpRequest so the percentage follows actual upload bytes (then switches to “Processing on the server...” while the backend indexes the file, capped at 99% until done). Chat messages are held until all uploads finish, and no `/api/chat` request is sent while uploading.
  - Cancelling aborts the current request, skips remaining files, and prevents the typed chat message from being sent; the app shows an “Upload cancelled...” notice (completed uploads, if any, remain). If the backend detects the client disconnect before or during ingestion, it waits for the ingestion worker and removes that cancelled file plus its ChromaDB chunks.
  - Duplicate check: if the sanitized filename already exists in `backend/uploads/` and `allow_duplicate` is not `true`, returns `409` with `{ "detail": { "code": "duplicate_file", "message": "A file named \"<name>\" already exists in the database.", "filename": "<name>", "suggested_filename": "<next free numbered name>" } }` and saves or indexes nothing. The frontend shows a **File already exists** dialog; **Upload anyway** resends the file with `allow_duplicate: "true"`, saving it with a numbered suffix (`<stem>_1<suffix>`, `<stem>_2<suffix>`, ...), while **Cancel** skips that file.
  - Saves files to `basic-ai-chatbot/backend/uploads/` (created automatically, gitignored). Filenames are sanitized; confirmed duplicates get `_1`, `_2`, ... suffixes via `_unique_destination`. Max size is 10 MB per file.
  - After saving, PDFs and images go through the hybrid extraction pipeline (digital PDF pages via PyMuPDF; scanned/handwritten pages via rendered Gemini Vision JSON, falling back to RapidOCR flagged for review; images via Gemini Vision) and the validated result is stored in `backend/extracted/<filename>.json` (auto-created, gitignored) with page numbers, methods, uncertainty flags, and still makes the original file available for preview. The extracted text is chunked (PDF pages chunked separately with 1-based page numbers; unverified uncertain pages get a warning footer), embedded via the embeddings API, and stored in ChromaDB (`backend/chroma_db/`, auto-created, gitignored) with filename/chunk/page/source-type/uncertain/verified/extraction-method metadata. Indexing is best-effort at upload time; if it fails, the upload still succeeds and chat retries indexing when the file is attached. Non-PDF/non-image files are stored only. If the browser cancels/disconnects, the backend discards the saved file, its chunks, and its extraction record after the ingestion worker finishes.
  - Success: `200 { "message": "File uploaded successfully: <saved-name>", "filename": "<saved-name>" }`. Errors use FastAPI's `{ "detail": "..." }` (or the structured duplicate object above) with 400 (empty/invalid name), 409 (duplicate filename), 413 (too large), 422 (missing file), or 500 (save failure).
  - Indexed PDF/image data is read during chat/retrieval. Scanned or handwritten pages are transcribed by Gemini Vision and flagged uncertain text is marked for manual review instead of being guessed; if no text can be extracted even after vision/OCR fallback (for example, a blank PDF), chat returns a 400 error (`No readable text was found...`). Corrupt images, more than 5 images, or images over the total size limit return a readable 400 error in chat.

### Backend environment variables

Template: `backend/.env.example`. Local values (gitignored): `backend/.env`.
They are loaded with `python-dotenv` and read in `backend/app/config.py`.

| Variable | Required | Default | Where it is used | Purpose |
| --- | --- | --- | --- | --- |
| `AI_API_KEY` | **Yes** | none (empty) | `backend/app/config.py` -> `backend/app/services/ai_client.py`, `embedding_service.py` | Sent as `Authorization: Bearer <key>` to the chat/vision API and the embeddings API. If empty, the API responds with HTTP 503 and a clear message. |
| `AI_API_URL` | No | `https://api.openai.com/v1/chat/completions` | `backend/app/config.py` -> `backend/app/services/ai_client.py` | Full URL of the Chat Completions endpoint. Also used to derive the default embeddings URL by replacing `/chat/completions` with `/embeddings`. |
| `AI_MODEL` | No | `gpt-4o-mini` | `backend/app/config.py` -> `backend/app/services/ai_client.py` | Chat/vision model name sent in the request body. |
| `AI_EMBEDDING_URL` | No | derived from `AI_API_URL` (OpenAI fallback: `https://api.openai.com/v1/embeddings`) | `backend/app/config.py` -> `backend/app/services/embedding_service.py` | Full URL of the embeddings endpoint used for ChromaDB ingestion/retrieval. |
| `AI_EMBEDDING_MODEL` | No | `gemini-embedding-001` when `AI_API_URL` is a `generativelanguage.googleapis.com` URL, otherwise `text-embedding-3-small` | `backend/app/config.py` -> `backend/app/services/embedding_service.py` | Embedding model name sent in the request body. |
| `FRONTEND_ORIGIN` | No | `http://localhost:5173` | `backend/app/config.py` -> `backend/app/main.py` | Origin(s) allowed by CORS (`CORSMiddleware`). Comma-separate multiple origins (for example a Vercel URL and `http://localhost:5173`); trailing slashes are ignored. |
| `BACKEND_HOST` | No | `127.0.0.1` | `backend/app/config.py` -> `backend/run.py` | Host used by the local `python run.py` launcher. Render ignores it and uses its own `--host 0.0.0.0`. |
| `BACKEND_PORT` | No | `8000` | `backend/app/config.py` -> `backend/run.py` | Port used by the local `python run.py` launcher. On Render, use the platform's `$PORT` in the start command. |

Example for Google Gemini (OpenAI-compatible endpoint) in `backend/.env`:

```env
AI_API_URL=https://generativelanguage.googleapis.com/v1beta/openai/chat/completions
AI_MODEL=gemini-3.5-flash-lite
```

With that URL, the embeddings endpoint (`.../v1beta/openai/embeddings`) and model (`gemini-embedding-001`) are derived automatically using the same `AI_API_KEY`; no extra key or local embedding model is needed. Optional overrides are documented in `backend/.env.example`.

### Frontend environment variables

Template: `frontend/.env.example`. Local values (gitignored): `frontend/.env`.
All frontend URLs and ports live in `frontend/.env`; Vite reads them from there, and in production Vercel supplies them as Project Settings -> Environment Variables. Restart `npm run dev`, or redeploy on Vercel, after changing them (Vite embeds `VITE_*` values at build time).

| Variable | Required | Default | Where it is read | Purpose |
| --- | --- | --- | --- | --- |
| `VITE_API_URL` | **Yes** (local `.env` and Vercel) | none — the app shows a configuration error if empty | `frontend/src/services/chatService.js` | Base URL of the backend API without a trailing slash or `/api` suffix (for example `http://localhost:8000` locally or `https://your-backend.onrender.com` on Vercel). |
| `VITE_PORT` | No | `5173` | `frontend/vite.config.js` | Vite dev server port (`npm run dev`). Keep it in sync with `FRONTEND_ORIGIN` in `backend/.env` locally. |
| `VITE_PREVIEW_PORT` | No | `4173` | `frontend/vite.config.js` | Vite preview server port (`npm run preview`). |

For a local checkout, create `frontend/.env` from the template (`copy .env.example .env` on Windows, `cp .env.example .env` on macOS/Linux). The local template already points at `http://localhost:8000` and ports `5173`/`4173`.

## Run locally

> A Windows `backend/venv/` with the requirements already installed and `frontend/node_modules/` already exist in this working copy. On a fresh copy, follow every step below.

### 1. Start the backend

```bash
cd basic-ai-chatbot/backend
```

Create and activate the virtual environment, then install dependencies.

**Windows (PowerShell):**

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks script activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` for the current session, or use `venv\Scripts\activate.bat` from Command Prompt (`cmd.exe`) instead.

**macOS / Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

If you are in the `MotherGPT/` repo root, `pip install -r requirements.txt` installs the same list: that root file forwards to `basic-ai-chatbot/backend/requirements.txt`, which remains the single source of truth.

Configure the environment file. In this workspace `backend/.env` already exists; just open it and fill in `AI_API_KEY`. On a fresh copy, create it from the template first:

```bat
:: Windows Command Prompt
copy .env.example .env
```

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Open `backend/.env` and set at least:

```env
AI_API_KEY=your_real_api_key_here
```

Optional variables (`AI_API_URL`, `AI_MODEL`, `FRONTEND_ORIGIN`, `BACKEND_HOST`, `BACKEND_PORT`) already have working defaults. Restart the backend after any change to `.env`.

Start the API server from the `backend/` directory (with the virtual environment active):

```bash
python run.py
```

`run.py` starts Uvicorn with auto-reload on the `BACKEND_HOST`/`BACKEND_PORT` from `backend/.env` (defaults `127.0.0.1:8000`). Without `.env` host/port variables you can also run Uvicorn directly:

```bash
uvicorn app.main:app --reload --port 8000
```

Backend URL: `http://localhost:8000` (interactive API docs: `http://localhost:8000/docs`).

### 2. Start the frontend

Create `frontend/.env` from `frontend/.env.example` if it does not exist yet (this workspace already has one), then open a second terminal:

```bash
cd basic-ai-chatbot/frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite uses `VITE_PORT` from `frontend/.env` (`strictPort: true`), and the app calls `VITE_API_URL` from the same file, so the defaults match the backend's `FRONTEND_ORIGIN`.

### 3. Use the chatbot

- Type a question and press **Enter** (or click **Send**). Use **Shift + Enter** for a new line.
- Click the paperclip button to attach one or more files. Attached files appear as chips above the input box; you can remove them, add more, and type an optional message. Nothing is uploaded until you press **Enter** or **Send**.
- When you submit with attachments, a **loading screen** appears with a progress bar, percentage, current filename, and a **Cancel upload** button; your typed message is not sent to the chatbot until all files finish uploading. Cancelling stops the current upload and remaining files and does not send the message. Each completed file shows a success or error message once the uploads finish. If an attached filename already exists in the database, a **File already exists** dialog appears: choose **Cancel** to skip that file, or **Upload anyway** to save it with a numbered suffix such as `name_1.pdf` (`_2`, ... for further duplicates). Confirmed duplicates are indexed normally. Uploading a PDF or image also runs the hybrid extraction pipeline (digital PDF pages with PyMuPDF; scanned/handwritten pages with Gemini Vision, falling back to RapidOCR flagged for review; images with Gemini Vision), stores the validated per-page text and uncertainty flags separately in `backend/extracted/`, chunks it with page references, embeds it, and stores it in ChromaDB for retrieval (scanned/handwritten pages take longer per page while the vision call runs). If you also typed a message, it is sent to the AI after the uploads finish; the relevant chunks retrieved from ChromaDB (and any attached images directly) are used to answer your question.
- After a PDF or image has been uploaded/indexed, you can ask follow-up questions about it without attaching it again; chat retrieves relevant chunks from all indexed uploaded documents.
- Attaching images without typing a question automatically asks the AI to extract all information from the attached image(s). Attaching a PDF without typing a question only uploads/indexes the file (no chat reply). Other non-PDF, non-image attachments are stored but not read for answering.
- A typing indicator appears while the AI response is loading. Each assistant answer shows a **Source**/**Sources** list below its bubble naming the document pages/files used, or `Source: General response (no document source)` for general answers without document context. Each item shows the filename and, for PDFs, the page it came from. If the answer cites an unverified page/image whose extraction still has flagged uncertain text, a highlighted **Verify before relying on this answer** panel appears below the source list listing each unverified uncertain value (critical medical values such as medication names, dosages, dates, or INR values are called out explicitly). Click an item to open the original document in a viewer at that exact page: PDFs open in an embedded multi-page PDF viewer starting at that page and images appear at full size, with an **Open PDF in new tab**/**Open image in new tab** link and **Esc**/backdrop/close button. Chat answers do not show preview thumbnails, a gallery lightbox, or an inline PDF/image viewer. When you ask `show me the source` (or similar), the assistant answers with the source list and clicking an item opens the document page. To wipe all RAG data, click **Remove RAG data** in the header: you must confirm twice (first **Continue**, then **Yes, remove everything**) before all uploaded files, extracted-text records, and indexed chunks are permanently deleted from the backend; the current chat is cleared and a confirmation message is shown.
- Use the **Chat**, **Library**, and **Calendar** tabs below the header to switch views. The **Chat** tab is where you upload files and chat. The **Library** tab lists uploaded documents as rows without preview images (document icon, filename, type/size/page count). Documents with a stored extraction show a status badge (**Needs review**, **Extracted**, or **Verified**) and, for PDFs with flagged pages, a hint like **Check pages 1, 2**. Only the first 2 documents are shown; if there are more, a **Show N more documents** toggle expands the rest (and **Show fewer documents** collapses them again). Clicking a document opens the full document in a viewer: PDFs open in an embedded full multi-page PDF viewer and images appear at full size, with an **Open PDF in new tab**/**Open image in new tab** link. Each previewable row also has a **Review text** button: it opens the extracted-text review modal showing each page's extraction method (**Digital text**, **Gemini Vision**, **OCR fallback**), handwritten/unverified/needs-review badges, flagged uncertain text highlighted with its reason and whether it is a critical medical value, safe corrections that were applied, and blocked corrections for critical medical values. You can edit the extracted text, mark pages as manually verified, use **Verify all pages**, then click **Save & re-index** to store the edits (each change is logged in the extraction record) and refresh that document's ChromaDB chunks; editing text clears the page's verified checkbox until you re-verify it. The original PDF/image is never modified. Each document row also has its own **Delete** button: click it to reveal **Confirm delete** and **Cancel**, then confirm to permanently remove just that document, its indexed chunks, and its extraction record from RAG (other documents stay). If deletion fails, an error appears above the list with a **Dismiss** button and the document remains. Use **Refresh** to reload the list after changes. Non-PDF/non-image or unreadable files are listed without opening (their Delete button still works). The **Calendar** tab lists all uploaded documents sorted by the date mentioned in each document's indexed text (newest first; documents with no detected date appear last as **No date found**). Clicking a previewable row opens the same full-document viewer. Beside the list, a compact GitHub-style activity calendar colors days by how many documents belong to that date; use the year dropdown when documents span multiple years, and hover a day to see the filenames. **Refresh** reloads newly uploaded or deleted documents; files without indexed text (for example `.txt`) show **No date found**.
- **New Chat** clears the conversation and the input box and focuses the input.
- **Clear conversation** empties the conversation.
- The moon/sun button in the header switches between light and dark mode. It starts from your system color preference; the choice is not saved across page refreshes.
- On phones and narrow windows, the interface adapts edge-to-edge with safe-area padding, a compact two-row header, touch-friendly buttons and tabs, and a composer that stays visible when the on-screen keyboard opens. The Library and Calendar tabs stack their content, the Calendar heatmap scrolls horizontally inside its card, and document/dialog overlays scroll on short screens. The textarea uses `enterKeyHint="send"` and 16px font to avoid browser zoom; pressing Enter on the phone keyboard sends the message.
- Refreshing the page clears everything; there is no chat history.

## Backend tests (optional)

The backend test suite is offline (temporary uploads/ChromaDB, deterministic local embeddings, mocked chat completions) and does not touch `backend/uploads/`, `backend/chroma_db/`, or the AI API:

```bash
cd basic-ai-chatbot/backend
python -m unittest discover -s tests -p "test_*.py" -v
```

## Production build (optional)

```bash
cd basic-ai-chatbot/frontend
npm run build
npm run preview
```

The build uses `VITE_API_URL` from `frontend/.env` (or the shell/Vercel environment). `npm run preview` uses `VITE_PREVIEW_PORT` (default `4173`).

## Deploying frontend on Vercel and backend on Render

All settings stay in `.env` files locally; on Render/Vercel, add the same variables in each service's dashboard (do not upload `.env`).

**Backend — Render Web Service**

- Root Directory: `basic-ai-chatbot/backend`
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Environment variables: `PYTHON_VERSION` (for example `3.13.9`), `AI_API_KEY`, `AI_API_URL`, `AI_MODEL`, `AI_EMBEDDING_MODEL`, and `FRONTEND_ORIGIN` set to your Vercel URL (comma-separate additional origins such as `http://localhost:5173` or Vercel preview URLs).
- Render's filesystem is ephemeral: `backend/uploads/`, `backend/extracted/`, and `backend/chroma_db/` are lost on restarts/redeploys/spin-downs unless you attach a persistent disk (and update `UPLOAD_DIR`/`EXTRACTED_DIR`/`CHROMA_DIR` in `backend/app/config.py` to point to it). ChromaDB, RapidOCR, and Gemini Vision extraction also need more than a small free-tier memory limit.

**Frontend — Vercel Static Site**

- Root Directory: `basic-ai-chatbot/frontend`
- Framework Preset: Vite; Build Command: `npm run build`; Output Directory: `dist`
- Environment variable: `VITE_API_URL` set to your deployed backend URL (for example `https://your-backend.onrender.com`) for the environments you deploy (Production/Preview). Redeploy after changing it so Vite rebuilds with the new URL.
- The frontend talks to the backend directly; no proxy is needed. Make sure the backend's `FRONTEND_ORIGIN` includes the Vercel origin.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Frontend shows "AI service is not configured..." (HTTP 503) | `AI_API_KEY` is empty in `backend/.env`. Add your key and restart Uvicorn. |
| Frontend shows "The AI service returned an error (HTTP 503)" or "rate-limited or out of quota" | The configured AI model is overloaded or unavailable on the provider's free tier. Try again, or set `AI_MODEL` in `backend/.env` to another available model and restart Uvicorn. |
| Frontend shows "The AI service rejected the API key..." | The key is invalid or lacks access to `AI_MODEL`. Check both values and restart the backend. |
| Frontend shows "Cannot reach the server..." | The backend is not running at the URL in `VITE_API_URL` (`frontend/.env`). Start the backend, or set the correct backend URL in `frontend/.env` and restart `npm run dev` (on Vercel, set `VITE_API_URL` in Project Settings and redeploy). |
| Frontend shows "Backend URL is not configured..." | `VITE_API_URL` is missing/empty in `frontend/.env` locally or in Vercel Environment Variables. Add it and restart `npm run dev` or redeploy. |
| Upload fails with "The file is too large..." | Each file must be 10 MB or smaller. |
| Upload fails with "The uploaded file is empty." or "invalid name" | Select a non-empty file with a normal filename. |
| "File already exists" dialog appears | A file with the same name is already stored in `backend/uploads/`. Choose **Cancel** to skip it, or **Upload anyway** to save a numbered copy (for example `name_1.pdf`). To replace the original instead, delete it in the **Library** tab first. |
| Chat with a PDF shows "No readable text was found in the PDF file..." | The PDF has no extractable text even after OCR (for example, a blank page or an unreadable scan). Use a clearer PDF or one with selectable text. |
| Chat with a PDF shows "Could not read the PDF file..." or "Attached file not found..." | The file is corrupt, password-protected, or no longer in `backend/uploads/`. Re-attach and upload it again. |
| Scanned PDF uploads/answers take a long time | Image-only or handwritten PDF pages are rendered and transcribed with Gemini Vision (up to 20 pages, 30,000 extracted characters), which takes a few seconds per page, with RapidOCR fallback if vision fails; embedding chunks also adds a small delay. |
| A page shows **Needs review** or values are marked **Critical medical value** | The extraction flagged uncertain text (for example unclear handwriting) and did not guess. Open **Library → Review text**, compare against the original document, correct the text if needed, check **I manually verified…**, and click **Save & re-index**. |
| Chat with an image shows "Could not read the image file..." | The file is corrupt or not actually a supported image. Re-export it as JPEG/PNG and try again. |
| Chat with images shows "Too many image attachments..." or "too large in total" | Send at most 5 images per message; images are resized to max 2048 px and converted when needed, with a 14 MB total limit per message. |
| Image questions fail with an AI service error | The configured `AI_MODEL` must support vision/image inputs. Use a vision-capable model (for example, the current Gemini model) in `backend/.env`. |
| Embedding/search errors mention "embedding service" or "uploaded documents" | Check `AI_API_KEY`, `AI_EMBEDDING_URL`, and `AI_EMBEDDING_MODEL` in `backend/.env` (defaults derive from `AI_API_URL`). If you changed embedding models and see dimension errors, delete `backend/chroma_db/` to reset the index and re-upload documents. |
| Calendar tab shows "Could not read the document calendar..." | The backend could not read indexed document text from ChromaDB. Check that `backend/chroma_db/` is accessible and click **Refresh** or **Try again**. If a document shows "No date found", make sure it was indexed (PDF/image uploaded successfully) and contains a recognizable date in its text. |
| Library tab shows "Could not read the document library..." | The backend could not list `backend/uploads/`. Check folder permissions/disk access and click **Refresh** or **Try again**. |
| Library shows a PDF with "unreadable" or no preview | That PDF is corrupt or unreadable by PyMuPDF; re-upload a valid PDF. |
| Deleting a library document fails | The backend could not remove that file's ChromaDB chunks or delete the file from `backend/uploads/` (check folder permissions and ChromaDB access, then try again). Other documents are unaffected; if the file remains, you can retry or use **Remove RAG data** to clear everything. |
| Follow-up question without attachments says information was not found | Make sure the document was uploaded/indexed successfully; attach it again to retry indexing. Previously uploaded files from before this feature are indexed the next time they are attached in chat. |
| PDF page preview is wrong for an older upload | PDFs indexed before page metadata was added fall back to page 1 in sources/previews. Delete `backend/chroma_db/` and re-upload the PDF to rebuild a page-aware index (this clears the existing vector index). |
| Backend fails to start with a `python-multipart`, `pymupdf`, `rapidocr`, `PIL`, `pillow_heif`, or `chromadb` error | Reinstall backend dependencies: `pip install -r requirements.txt` (in `backend/` or the repo root). |
| Browser console reports a CORS error | Make sure you opened the app at the origin listed in `FRONTEND_ORIGIN` in `backend/.env` (default `http://localhost:5173`, not `127.0.0.1` or another port). For a Vercel frontend, add its URL to `FRONTEND_ORIGIN` (comma-separate multiple origins) and restart Uvicorn/Render. |
| Port 5173 is already in use | Vite is set to fail instead of switching ports so CORS stays correct. Free the port, or change `VITE_PORT` in `frontend/.env` and `FRONTEND_ORIGIN` in `backend/.env` together. |

## Behaviour notes

- Request limit: 1 to 4000 characters per message.
- Upload limit: 10 MB per file, any file type; files are staged in the composer and stored in `backend/uploads/` only when submitted. A loading overlay shows upload progress/percentage and offers a Cancel button; chat messages are paused until uploads finish and are not sent if cancelled. Filename is sanitized; duplicate filenames trigger a confirmation dialog and are saved with `_1`, `_2`, ... suffixes only if you choose **Upload anyway**; uploads are ignored by git.
- Document retrieval pipeline (RAG): uploads of PDFs/images go through the hybrid extraction pipeline (digital PDF pages via PyMuPDF; scanned/handwritten pages via rendered Gemini Vision JSON with a flagged RapidOCR fallback; standalone images via Gemini Vision). Validation in `validation_service.py` detects medication names, dosages, dates, and INR values; uncertain segments overlapping them are marked critical, and automatic corrections touching any of those categories are blocked and recorded (`rejected_corrections`) instead of applied; safe formatting corrections are applied and recorded (`corrections`). Extracted text is stored separately per document in `backend/extracted/<filename>.json` (never altering the original upload), then chunked (1,000 characters with 200-character overlap; PDF pages are chunked separately so every chunk stores its 1-based page number; unverified pages with flagged uncertainty get an explicit warning footer in each chunk), embedded through the configured embeddings API (Gemini `gemini-embedding-001` by default for the Gemini endpoint, using the same `AI_API_KEY`), and stored in `backend/chroma_db/` (ChromaDB, persistent, gitignored) with `uncertain`/`verified`/`extraction_method` metadata. Chat embeds the question and retrieves the top 10 chunks (max 12,000 characters); retrieval is filtered to attached files when `files` are provided and searches all indexed documents otherwise. When context is retrieved, `rag_service.py` builds the grounded Gemini prompt (including page numbers and a rule never to guess or silently correct medication names, dosages, dates, or INR values) and returns the answer plus the unique source filenames, unique source preview entries (`filename`, `page`, `kind`), and verification `warnings` for cited unverified uncertain pages/images; if the retrieved context does not answer the question, the model is instructed to say the uploaded documents do not contain the answer. The frontend displays a **Source**/**Sources** list below each assistant answer bubble (and the warning panel when `warnings` is non-empty); clicking a list item opens the original document at the page the information came from (PDF viewer via `/api/source-file`, or full image via `/api/source-preview`). No separate/local embedding model is used.
- Calendar tab: `backend/app/services/calendar_service.py` reads stored ChromaDB chunk text via `vector_store.get_all_file_texts()` (no new AI/embedding calls) and applies a label-weighted regex date extractor: ISO dates, textual month dates, and numeric day/month/year dates are considered; report/document/invoice/issue and discharge dates rank highest, admission/visit/summary dates next, generic `date` lower, while follow-up/due/expiry labels are penalized and DOB/date-of-birth values are excluded. Numeric dates default to day-first and switch to month-first when values above 12 make the order unambiguous. Documents are sorted newest-first by extracted date (filename order breaks ties) with undated documents last; the frontend renders that list with the date (or **No date found**) and a GitHub-style year heatmap on the side, coloring days by document count (5 levels) with a year selector when dates span multiple years.
- Hybrid PDF/image extraction: `backend/app/services/pdf_service.py` provides PyMuPDF digital page text/rendering and the RapidOCR fallback; `document_pipeline.py` chooses digital text for pages with ≥20 characters, otherwise renders the page at 150 DPI and sends it to Gemini Vision via `vision_service.py` (strict JSON prompt; 20-page vision cap, 30,000-character cap per document, 60 s timeout per request) and falls back to flagged RapidOCR if vision fails. Standalone images use the same structured vision prompt (page `null`). Each page is validated by `validation_service.py` and stored in `backend/extracted/<filename>.json` via `extraction_store.py`; `GET/PUT /api/documents/{filename}/extraction` exposes review/edit/verify and re-indexing. Missing/corrupt/empty-text PDFs return a readable 400 error shown in the chat. The same PDF service renders individual pages to PNG at 144 DPI for `GET /api/source-preview`. Older ChromaDB chunks created before this pipeline lack `uncertain`/`verified`/`extraction_method` metadata; delete `backend/chroma_db/` and re-upload to rebuild them.
- Image answering (Gemini vision): `backend/app/services/image_service.py` reads images (JPEG, PNG, WebP, HEIC/HEIF, GIF, BMP, TIFF, AVIF, ICO, TGA, PPM/PGM/PBM, PCX), applies EXIF orientation, resizes to max 2048 px, converts to JPEG/PNG as needed. `vision_service.py` transcribes images with the structured JSON prompt for indexing; attached images are also sent directly as base64 `image_url` content parts to the configured OpenAI-compatible model (max 5 images, 4 MB each, 14 MB total). Submitting images with no typed text automatically asks the AI to extract all information from them.
- The backend times out AI API calls after 60 seconds and returns a readable error message instead of crashing.
- Responsive phone layout: `frontend/index.html` sets `viewport-fit=cover, interactive-widget=resizes-content`; `App.jsx` tracks `window.visualViewport.height` (when not pinch-zoomed) into the `--app-height` CSS variable so the app resizes with mobile browser chrome and the on-screen keyboard (with `100dvh` fallback); `App.css` uses safe-area insets and adapts at `<=720px` width (compact header grid, 42px+ touch targets, 16px textarea/select text, full-width modal actions, horizontally scrolling heatmap, single-column Calendar layout), `<=380px` width (tighter header actions so all three fit in one row at 320px), and `<=520px` height (compact landscape padding, hidden input hint). The file input behind the paperclip button is visually clipped rather than `display: none` for mobile file-picker compatibility.
- No authentication, chat history, agents, or local LLM hosting is used. The local ChromaDB vector store is the only persistent data beyond uploaded files; delete `backend/chroma_db/` to reset the document index.
