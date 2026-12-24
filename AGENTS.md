# AGENTS.md — MotherGPT handover guide

This file is the first thing a new agent should read in this folder, together with `Progress.md` and `context.md`.

## Read order

1. `context.md` — original requirements for the project.
2. `Progress.md` — current state, decisions made, what was verified, and what is left.
3. `basic-ai-chatbot/README.md` — user-facing setup and environment variable reference.
4. This file — architecture, rules, and environment gotchas.

## Deliverable

`basic-ai-chatbot/` contains the complete project:

- `backend/` — Python 3.13 / FastAPI API (`POST /api/chat`, `POST /api/upload`, `GET /api/library`, `GET /api/source-preview`, `GET /api/source-file`, `DELETE /api/rag`; uploads saved to `backend/uploads/`; PDFs read with PyMuPDF + RapidOCR fallback for scanned pages; images normalized with Pillow and sent as Gemini/OpenAI-style vision inputs; PDF/image text is chunked, embedded via the same AI provider's embeddings API (Gemini `gemini-embedding-001` by default), stored in local ChromaDB `backend/chroma_db/`, and retrieved for chat answers; PDF pages and images are rendered/served as source previews and PDFs are served inline for an embedded viewer).
- `frontend/` — React 19 + Vite 8 single-page chat UI (plain CSS, Fetch API).
- `README.md` — step-by-step local setup and API/env documentation.

The rest of `/mnt/c/Users/Sumit` is the Windows user profile tracked (untracked) by a root git repo. **Never run `git add -A`, `git commit`, `git clean`, or `git checkout .` from `/mnt/c/Users/Sumit`.** The `MotherGPT/` folder itself has its own git repo (`.git`, branch `master`, no commits yet) with a root `.gitignore`; scope any git operations explicitly to `MotherGPT/` or `basic-ai-chatbot/` and never commit the real `.env`.

The project root also has `requirements.txt`, which only contains `-r basic-ai-chatbot/backend/requirements.txt`. It is a convenience entry point so `pip install -r requirements.txt` works from the repo root; the pinned list in `basic-ai-chatbot/backend/requirements.txt` stays the single source of truth and the root file follows it automatically.

## Architecture and data flow

```
Browser (React state only, no storage)
  App.jsx -> sendMessage() in frontend/src/services/chatService.js
  fetch POST ${VITE_API_URL:-http://localhost:8000}/api/chat  { "message": "...", "files": ["saved.pdf"] }
    -> backend/app/main.py (CORS for FRONTEND_ORIGIN)
    -> backend/app/routes/chat.py (POST /api/chat)
    -> backend/app/schemas/chat.py (ChatRequest: 1-4000 chars, trimmed, non-blank; files optional safe basenames, max 20)
    -> backend/app/services/ai_service.py
       -> backend/app/services/rag_service.py (ensure attached files indexed; retrieve top chunks; grounded QA generation)
          -> backend/app/services/vector_store.py (ChromaDB persistent collection in backend/chroma_db/)
          -> backend/app/services/embedding_service.py (question embedding via Gemini/OpenAI-compatible embeddings API)
       -> backend/app/services/image_service.py (Pillow normalizes attached images to base64 data URLs)
    -> HTTPX POST to AI_API_URL (retrieved chunks + image_url parts + question in user content)
    -> external OpenAI-compatible Chat Completions API
  <- { "reply": "...", "sources": ["saved.pdf"], "source_previews": [{"filename": "saved.pdf", "page": 2, "kind": "pdf"}], "show_inline_source": false }  -> assistant bubble + clickable source line + preview thumbnails, or inline PDF/image viewer when show_inline_source is true, or error bubble from thrown Error

Upload flow:
  ChatInput paperclip button -> hidden file input (multiple) -> staged as removable chips above input (pendingFiles state, no upload yet)
  Enter/Send -> App.handleSendMessage(text, files)
    -> uploadFile() in frontend/src/services/chatService.js for each staged file
    -> fetch POST ${VITE_API_URL:-http://localhost:8000}/api/upload  FormData field "file"
      -> backend/app/routes/uploads.py (POST /api/upload)
      -> saves to backend/uploads/<sanitized unique name> (max 10 MB, dir auto-created, gitignored)
      -> best-effort asyncio.to_thread(rag_service.ingest_file, saved name):
           PDF -> pdf_service.extract_pdf_pages (PyMuPDF + RapidOCR, per-page text)
           image -> image_service.extract_attached_images + vision_service.extract_image_information (Gemini vision)
           -> chunking_service.chunk_text (each PDF page chunked separately; page number tracked) -> embedding_service.embed_texts -> vector_store.replace_file_chunks (ChromaDB)
    <- { "message": "File uploaded successfully: <name>", "filename": "<name>" } -> assistant bubble, or error bubble
  -> if text was also typed (or images were uploaded), sendMessage(prompt, uploadedFilenames) -> user bubble, then AI reply after uploads finish
```

- Chat requests send a system prompt plus the current user message, optionally with attached images as vision inputs and retrieved excerpts from ChromaDB. No prior chat messages, no browser storage; only uploaded files + ChromaDB vector store persist on the backend.
- Chat responses include `sources` (unique filenames), `source_previews` (unique `{filename, page, kind}` entries; PDF `page` is 1-based and may be `null` in older metadata where the frontend/backend falls back to page 1; image `page` is `null` and `kind` is `"image"`), and `show_inline_source` (bool). Backend: `rag_service.retrieve_context_with_source_previews` / `answer_question_with_source_previews` and `ai_service.generate_reply_with_source_previews` return `(reply, sources, previews)`; `ai_service.generate_reply_with_source_details` returns the 4-tuple with `show_inline_source`; reply/source-only wrappers remain for compatibility. `ChatResponse` has `sources`, `source_previews`, and `show_inline_source: bool = False`; route returns all four fields. Frontend `sendMessage()` returns `{reply, sources, sourcePreviews, showInlineSource}`, `App.jsx` stores them on assistant answer messages; `Message.jsx` renders a small muted `Source:`/`Sources:` line above the assistant bubble (or `Source: General response (no document source)` when no sources), with clickable source links and preview thumbnails below the bubble; clicking either opens `SourcePreviewModal.jsx` (viewport-fixed maximized lightbox via portal: main preview, left/right arrow buttons, bottom thumbnail strip, keyboard ArrowLeft/ArrowRight/Escape, backdrop click closes, body scroll locked) fed by `GET /api/source-preview` (`chatService.getSourcePreviewUrl`). Images attached in chat use the same preview/gallery flow. When `show_inline_source` is true, `Message.jsx` renders `InlineSourcePreview.jsx` instead of the thumbnail grid: PDFs are embedded in an interactive browser PDF viewer iframe via `GET /api/source-file` (with `#page=<n>`), images render directly inline, with previous/next arrows and a bottom thumbnail strip for multiple sources, plus Open PDF/image and Maximize actions (modal gallery).
- **Library flow:** App header tabs (`Chat` / `Library`, `role="tablist"`) switch the main panel; the chat tab contains `ChatWindow` and `ChatInput`, the library tab mounts `LibraryView.jsx`. `GET /api/library` → `app/routes/library.py` → `library_service.list_library_documents()` (worker thread) scans `backend/uploads/` files sorted case-insensitively and returns `{documents: [{filename, kind: "pdf"|"image"|"file", page_count, size_bytes}]}`; PDF page counts come from `pdf_service.get_pdf_page_count` (corrupt PDFs get `page_count: 0`), image kind from `image_service.is_image_filename`. `chatService.listLibraryDocuments()` validates/dedupes entries. `LibraryView` shows loading/error/empty states, a **Refresh** button, and a card grid; each card is a single button showing only its preview thumbnail, filename, and type/size/page count. Clicking a previewable card opens `LibraryDocumentModal.jsx` (portal dialog, Esc/backdrop close, body scroll locked, close button focused), which shows the full document: PDFs in an embedded full multi-page PDF viewer iframe via `GET /api/source-file`, images at full size via `getSourcePreviewUrl`. The modal header has an **Open PDF in new tab**/**Open image in new tab** link (`getSourceFileUrl`/`getSourcePreviewUrl`) and close button. Non-previewable files are disabled cards with "No preview available". Clear-RAG success switches back to the Chat tab.
- **Clear RAG flow:** App header **Remove RAG data** button opens `ClearRagDialog.jsx` (React portal `alertdialog`, body scroll locked, Esc/backdrop cancel unless clearing) requiring two explicit confirmations (`Confirmation 1 of 2` Continue → `Confirmation 2 of 2` Yes, remove everything). `chatService.clearRag()` sends `DELETE /api/rag` → `app/routes/rag.py` → `rag_service.clear_rag_information()` (in a worker thread) → `vector_store.clear_all_chunks()` (deletes/recreates the `documents` collection; returns deleted count) and deletes every entry in `backend/uploads/` (returns removed file count). Response `{message, cleared_chunks, removed_files}`; on success App clears the conversation, bumps `inputKey` (resets composer/staged files), shows the confirmation bubble, and closes the dialog; errors show an error bubble. Deleting the entire `chroma_db` directory manually also works after stopping the backend, but the endpoint avoids needing a restart.
- **RAG pipeline (user-requested override of the original no-RAG rule):**
  - `chunking_service.py`: normalizes whitespace and splits text into ~1,000-character chunks with 200-character overlap (splits at paragraph/newline/sentence boundaries when possible).
  - `embedding_service.py`: calls the OpenAI-compatible embeddings endpoint (`AI_EMBEDDING_URL`, derived from `AI_API_URL` by replacing `/chat/completions` with `/embeddings`; model `AI_EMBEDDING_MODEL`, default `gemini-embedding-001` for Gemini or `text-embedding-3-small` for OpenAI) with the same `AI_API_KEY`; batches 16 inputs per request; sorts returned items by their integer `index` field when every item has one (otherwise keeps response order); 60 s timeout; error mapping (503/504/502).
  - `vector_store.py`: `chromadb.PersistentClient` at `backend/chroma_db/` (gitignored, telemetry disabled, collection `documents`, cosine space). Always passes precomputed embeddings to Chroma (`add`/`query` with `embeddings`/`query_embeddings`), so Chroma's default local ONNX embedding function is never invoked. Metadata: `filename`, `chunk_index`, `source_type`, plus optional `page` (1-based PDF page; omitted for images/old chunks); IDs `<filename>::<index>`; `has_file` checks by metadata; `replace_file_chunks(filename, source_type, chunks, embeddings, pages=None)` deletes old chunks then adds and validates page list length; `query_chunks` supports a `where` filter, returns `source_type` and `page`, and handles zero matches; `clear_all_chunks()` under the client lock deletes and recreates the collection (returns previous chunk count; creates nothing if no client/dir exists).
  - `vision_service.py`: for image ingestion, sends the normalized image to `AI_MODEL` with a prompt to transcribe all visible text and describe key visual information as plain text; that text is chunked/embedded/stored. Attached images are still also sent directly as vision inputs for the current question.
  - `rag_service.py`: `ingest_file(filename)` validates safe basename/existence, skips if already in ChromaDB, extracts PDF page-by-page text via `extract_pdf_pages` (each page chunked separately with its 1-based page number) or image text via vision, chunks, embeds, stores; returns chunk count. `ensure_files_ingested(filenames)` loops. `clear_rag_information()` clears all Chroma chunks then removes every file/directory entry under `UPLOAD_DIR` and returns `(cleared_chunks, removed_files)` (500 with readable detail on Chroma or filesystem failure). `retrieve_context_with_source_previews(query, filenames=None)` embeds the question once, retrieves `TOP_K = 10` chunks capped at `MAX_RETRIEVED_CHARS = 12,000`, filters Chroma `where={"filename": {"$in": filenames}}` when files are attached (otherwise all indexed docs), and returns `(formatted_context, ordered_unique_source_filenames, ordered_unique_source_previews)` for chunks actually included; `_source_preview` derives kind from `source_type`/`.pdf` and page from metadata (defaults to 1 for old PDF chunks); `retrieve_context_with_sources()` returns `(context, sources)`, `retrieve_context()` returns just the context string. Grounded QA pipeline: `answer_question_with_source_previews(question, filenames=None)` retrieves context+sources+previews then `generate_grounded_answer(question, context)` sends the question and excerpts to the configured chat model via `request_chat_completion` with `QA_SYSTEM_PROMPT` (document questions answered only from context; acknowledge when uploaded documents don't contain the answer; general questions still allowed); empty context returns `(NO_CONTEXT_ANSWER, [], [])` without calling the model; `answer_question_with_sources()` returns `(reply, sources)`; `answer_question()` returns just the reply string.
  - `ai_service.generate_reply_with_source_details()` uses `generate_grounded_answer` for text-only chat with retrieved context and returns `(reply, retrieved_sources, retrieved_previews, show_inline_source)`, merges attached image filenames/previews (`kind: "image"`, `page: null`) into sources/previews for multimodal chat, and falls back to plain chat with `sources=[]`/`previews=[]` when no context is retrieved. `is_show_source_request(message)` matches show/display/open/view/give + sources/citations/pdf/image/document requests (e.g. `show me the source`); when true, the service skips the chat model, returns `SHOW_SOURCE_REPLY` with merged previews (or `SHOW_SOURCE_UNAVAILABLE_REPLY` when none exist), and sets `show_inline_source` true only when previews are available. `generate_reply_with_source_previews()` returns the 3-tuple `(reply, sources, previews)` wrapper; `generate_reply_with_sources()` returns `(reply, sources)`; `generate_reply()` returns just the reply. Ingestion timing: `POST /api/upload` runs `ingest_file` in a worker thread after saving; failures are logged as warnings and upload still returns 200 (chat retries indexing when the file is attached). Chat calls `ensure_files_ingested` for attached `files` before retrieval (covers files uploaded before the feature or failed upload-time indexing). PDF-only uploads without text are now indexed (no chat reply still).
  - Retrieval is not a separate endpoint: `POST /api/chat` automatically retrieves context whenever ChromaDB has indexed chunks (or attached files are ingested); general questions still work when unrelated docs exist.
  - Changing `AI_EMBEDDING_MODEL` changes vector dimensions; delete `backend/chroma_db/` to reset the index if dimension mismatch errors occur.
- **Uploads:** `backend/app/routes/uploads.py` handles one file per request; `ChatInput` stages selected files in `pendingFiles` and only submits them on Enter/Send, and `App.handleSendMessage(text, files)` uploads them sequentially, appending a success or error bubble for each, then sends any typed text (with the saved filenames of successful uploads) to the AI. Filenames are reduced to a safe basename (`_safe_filename`), duplicates get `_1`, `_2`, ... (`_unique_destination`), max 10 MB per file, empty files rejected. `python-multipart` is required by FastAPI for multipart form parsing.
- **PDF extraction:** `backend/app/services/pdf_service.py` uses PyMuPDF (`pymupdf`) to extract digital text from `.pdf` files in `backend/uploads/` (safe basenames only), capped at 30,000 characters per call. Pages with fewer than 20 characters of digital text are OCR'd with RapidOCR (`rapidocr`) on PyMuPDF-rendered 150 DPI page images (max 20 OCR pages); the OCR engine is a lazy module singleton and OCR errors fall back to digital text. `extract_pdf_pages(filename)` returns `[(page_number, text), ...]` for page-aware ingestion; `extract_attached_files_text` remains available and returns flattened text with `--- filename ---` headers/truncation marker. `render_pdf_page(filename, page_number, dpi=144)` renders a PDF page to PNG for `GET /api/source-preview`; `get_pdf_page_count(filename)` validates a safe basename/existing PDF (400 on invalid/missing/non-PDF/unreadable) and returns page count for `GET /api/library`. `rag_service.py` chunks each page separately for ChromaDB; scanned PDFs take several seconds per page (a 10-page scan took ~57 s locally). Old indexed PDF chunks without `page` metadata preview as page 1; rebuild the index to get exact pages for them.
- **Image extraction (Gemini vision):** `backend/app/services/image_service.py` handles `.jpg`/`.jpeg`/`.jfif`/`.jpe`, `.png`/`.apng`, `.webp`, `.gif`, `.bmp`, `.tif`/`.tiff`, `.heic`/`.heif`/`.hif` (via `pillow-heif`), `.avif`, `.ico`, `.tga`, `.ppm`/`.pgm`/`.pbm`, `.pcx`, and any other file Pillow can open (unknown extension but valid image data). It applies EXIF orientation, resizes to max 2048 px, passes JPEG/PNG/WebP through when already within limits, otherwise converts to PNG (alpha) or JPEG (quality 85); corrupt known image extensions return 400. `get_image_preview(filename)` returns normalized `(bytes, mime_type)` for `GET /api/source-preview`; `is_image_filename(filename)` checks known image extensions for `GET /api/library`. Limits: max 5 images per message, 4 MB per normalized image, 14 MB total. Images become base64 `data:<mime>;base64,...` URLs; `ai_service.py` sends `content` as a list of `{type: "text"}` and `{type: "image_url", image_url: {url}}` parts alongside retrieved excerpts, and `vision_service.py` extracts image text/information for ChromaDB indexing. The configured model must support vision input. Image extraction also runs via `asyncio.to_thread(...)`.
- **Auto image prompt:** `App.jsx` has `isImageFilename()` (matching the same image extensions); when only images are submitted with no typed text, it sends `"Extract all information from the attached image(s)."` automatically. PDF-only submissions without text just upload/index (no chat reply).
- **Preview endpoints (`previews.py`):** `GET /api/source-preview?filename=<safe-name>&page=<n>` returns `image/png` for PDFs (PyMuPDF render at 144 DPI; `page` defaults to 1, must be >=1) and normalized PNG/JPEG for images, with `Cache-Control: private, max-age=300`. Invalid/missing filename, nonexistent PDF page, corrupt PDF, or unreadable image return 400 with a readable detail message. `GET /api/source-file?filename=<safe-name>` returns the saved PDF itself as `application/pdf` with `Content-Disposition: inline` (same cache header) for the inline PDF iframe; invalid/missing/non-PDF filenames return 400 (`Invalid attachment filename.` / `Attached file not found: <name>.` / `Not a PDF file: <name>.`).
- **Library endpoint (`library.py`):** `GET /api/library` calls `library_service.list_library_documents()` in `asyncio.to_thread`, returning `200 { "documents": [{ "filename": "...", "kind": "pdf"|"image"|"file", "page_count": <n|null>, "size_bytes": <n> }] }` sorted by filename (empty list when no upload dir/files); schema `LibraryDocument`/`LibraryResponse` in `app/schemas/library.py`; router registered in `main.py`. Corrupt/unreadable PDFs are listed with `page_count: 0`; listing failures map to 500 `Could not read the document library. Please try again.`
- **Clear-RAG endpoint (`rag.py`):** `DELETE /api/rag` calls `rag_service.clear_rag_information()` in `asyncio.to_thread`, returning `200 { "message": "All information was removed from RAG.", "cleared_chunks": <n>, "removed_files": <n> }`; idempotent (zeros when already empty). Schema `ClearRagResponse` in `app/schemas/rag.py`; router registered in `main.py`. New uploads work normally afterward (ChromaDB directory/collection auto-recreate).
- `backend/app/config.py` loads `backend/.env` via `python-dotenv` and exposes `AI_API_KEY`, `AI_API_URL`, `AI_MODEL`, `AI_EMBEDDING_URL` (derived), `AI_EMBEDDING_MODEL` (derived), `FRONTEND_ORIGIN`, `BASE_DIR`, `UPLOAD_DIR`, and `CHROMA_DIR` (with defaults when unset/blank, except `AI_API_KEY`).
- AI calls and upstream error mapping live in `backend/app/services/ai_client.py` (chat/vision, used by `ai_service.py` and `vision_service.py`), `embedding_service.py` (embeddings), and `rag_service.py`/`vector_store.py` (document errors); route handlers stay thin.
- Frontend error handling: `chatService.js` turns network errors, non-2xx `detail` responses, and malformed payloads into `Error` messages that `App.jsx` renders as error bubbles.

### Error mapping in `ai_client.py` / `embedding_service.py` / `rag_service.py`

| Condition | Backend response |
| --- | --- |
| `AI_API_KEY` empty | 503 with setup hint |
| Chat/vision HTTPX timeout (60 s total, 10 s connect) | 504 |
| Embedding HTTPX timeout (60 s total, 10 s connect) | 504 "The AI embedding service took too long..." |
| HTTPX connection/request error | 502 "Could not reach the AI service..." / "Could not reach the AI embedding service..." |
| Upstream 401/403 | 502 "rejected the API key" (chat or embedding service) |
| Upstream 429 | 502 "rate-limited or out of quota" (chat or embedding service) |
| Other upstream error | 502 with upstream status code |
| Invalid JSON / missing `choices[0].message.content` | 502 "unexpected response" |
| Empty or non-string content | 502 "empty response" |
| Embedding response missing/mismatched/empty vectors | 502 "unexpected response" or "inconsistent embedding sizes" |
| Invalid request body (bad message or unsafe/too many `files`) | FastAPI 422 (Pydantic) |
| Attached file not found in `backend/uploads/` | 400 "Attached file not found: <name>." |
| PDF unreadable/corrupt | 400 "Could not read the PDF file: <name>." |
| PDF has no extractable text even after OCR | 400 "No readable text was found in the PDF file: <name>." |
| Image corrupt/unreadable | 400 "Could not read the image file: <name>." |
| More than 5 images in one request | 400 "Too many image attachments. Maximum is 5 images per message." |
| Attached images exceed 14 MB total after normalization | 400 "The attached images are too large in total. Maximum total size is 14 MB." |
| `GET /api/source-preview` invalid/missing filename, PDF page out of range, or unreadable/corrupt file | 400 "Invalid attachment filename." / "Attached file not found: <name>." / "Page <n> does not exist in <name>." / "Could not read the PDF file: <name>." / "Could not read the image file: <name>." |
| `GET /api/source-file` invalid/missing filename, missing file, or non-PDF file | 400 "Invalid attachment filename." / "Attached file not found: <name>." / "Not a PDF file: <name>." |
| ChromaDB write failure during ingestion | 500 "Could not store the document for retrieval. Please try again." |
| `GET /api/library` upload folder listing failure | 500 "Could not read the document library. Please try again." |
| ChromaDB read/query failure | 500 "Could not search the uploaded documents. Please try again." |
| `DELETE /api/rag` Chroma clear failure | 500 "Could not remove information from RAG. Please try again." |
| `DELETE /api/rag` upload folder removal failure | 500 "Could not remove all uploaded files from the system. Please try again." |

### Upload endpoint (`uploads.py`)

| Condition | Backend response |
| --- | --- |
| Saved successfully (PDF/image indexed best-effort) | 200 `{"message": "File uploaded successfully: <saved-name>", "filename": "<saved-name>"}` |
| Indexing fails after save (OCR/vision/embedding/Chroma error) | Upload still 200; warning logged; chat retries ingestion when the file is attached |
| Empty file | 400 "The uploaded file is empty." |
| Missing/invalid filename after sanitizing | 400 "The uploaded file has an invalid name." |
| File over 10 MB | 413 "The file is too large. Maximum size is 10 MB." |
| Disk/save error | 500 "Could not save the uploaded file." (partial file removed) |
| Missing `file` form field | FastAPI 422 |

## Frontend notes

- State lives entirely in `App.jsx`: `messages`, `isLoading`, `isUploading`, `isClearingRag`, `isClearRagDialogOpen`, `inputKey`, `activeTab` (`"chat"`/`"library"`), `theme`. No `localStorage`/`sessionStorage`.
- **Dark mode:** `theme` starts from the OS `prefers-color-scheme` (light fallback), a header toggle button switches it, and a `useEffect` sets `document.documentElement.dataset.theme`. `App.css` keeps all colors in `:root` variables and overrides them under `:root[data-theme='dark']` (including `color-scheme: dark`). Preference is session-only by design; it resets on refresh.
- **New Chat** switches to the Chat tab, clears `messages` and bumps `inputKey` to remount `ChatInput` (clears draft and refocuses). **Clear conversation** only clears `messages`. **Remove RAG data** opens `ClearRagDialog` with two required confirmation steps (calls `DELETE /api/rag` only after the second); on success it replaces `messages` with the server's confirmation bubble, bumps `inputKey`, switches to the Chat tab, and closes the dialog; on failure it appends an error bubble. Action buttons, Send, and the upload button are disabled while `isLoading`, `isUploading`, or clearing RAG to avoid in-flight response races.
- `ChatWindow.jsx` shows empty state, message list, typing indicator bubble (`isLoading`), and scrolls to bottom via `scrollIntoView`.
- `ChatInput.jsx` is a controlled textarea (max 4000 chars) with auto-resize, Enter to send, Shift+Enter for newline, IME-composition guard, plus a paperclip attach button (`📎`, `⏳` while uploading) backed by a hidden `<input type="file" multiple>`. Selected files are kept in local `pendingFiles` state and rendered as removable chips (name + formatted size) above the input row; selecting files resets the hidden input and focuses the textarea. Nothing is uploaded until submit, when `onSend(text, pendingFiles)` is called and the composer clears. Enter also submits when only attachments are staged.
- `chatService.js` reads `import.meta.env.VITE_API_URL` (optional, default `http://localhost:8000`) and strips trailing slashes; exports `listLibraryDocuments()` (`GET /api/library`, validates/dedupes documents into `{filename, kind, pageCount, sizeBytes}`), `clearRag()` (`DELETE /api/rag`, returns confirmation message string, errors mapped to readable `Error`), `sendMessage(message, files)` (`POST /api/chat` with `{ message, files }`; returns `{ reply, sources, sourcePreviews, showInlineSource }` after deduplicating/validating source strings, `{filename, page, kind}` preview entries, and boolean `show_inline_source`), `getSourcePreviewUrl(preview)` (builds `${API_BASE_URL}/api/source-preview?filename=...&page=...`), `getSourceFileUrl(preview)` (builds `${API_BASE_URL}/api/source-file?filename=...`, appending `#page=<n>` for PDFs), and `uploadFile()` (`POST /api/upload`, `FormData` with field `file`, no manual `Content-Type`; returns `{ message, filename }`). All map network/non-OK/malformed responses to readable `Error`s rendered as error bubbles. `App.handleSendMessage` collects `filename`s from successful uploads and passes them to `sendMessage` when text was also typed, or automatically when uploaded images are present (prompt: "Extract all information from the attached image(s)."). Assistant answer messages store `sources`, `sourcePreviews`, and `showInlineSource`; `Message.jsx` shows a small muted `Source:`/`Sources:` line above the assistant bubble (or `Source: General response (no document source)` when the list is empty), clickable filename links, and preview thumbnail cards below the bubble; clicking either opens `SourcePreviewModal.jsx` (React portal lightbox: maximized image, left/right arrows, bottom thumbnail strip, keyboard ArrowLeft/ArrowRight/Escape, backdrop click closes, body scroll lock, focus-visible styles; `App.css` includes `.source-link`, `.source-preview-*`, `.source-modal-*` and mobile/reduced-motion rules). For show-source requests (`showInlineSource` true), `Message.jsx` renders `InlineSourcePreview.jsx`: PDF iframe through `/api/source-file` (interactive browser viewer; `#page=<n>`), inline image (`getSourcePreviewUrl`), previous/next source arrows and bottom thumbnail strip for multiple previews, plus open-in-new-tab and maximize (modal) actions; `App.css` includes `.inline-source*` styles with mobile/reduced-motion adjustments. `ClearRagDialog.jsx` renders the two-step portal confirmation dialog (`Confirmation 1 of 2` / `Confirmation 2 of 2`, Cancel/Continue/Yes remove everything, focus/scroll-lock/Escape behavior); `LibraryView.jsx` renders the Library tab preview grid with loading/error/empty states, Refresh, and simplified preview cards (thumbnails, filenames, meta) that open `LibraryDocumentModal.jsx` (full PDF iframe from `/api/source-file` or full image, Open in new tab, Esc/backdrop/close button); `App.css` includes `.button--danger`, danger CSS variables, `.clear-rag-*`, `.view-tabs`/`.view-tab`/`.chat-panel`/`.library-*` styles and mobile/reduced-motion handling.
- `vite.config.js` pins port `5173` with `strictPort: true` so it matches backend default `FRONTEND_ORIGIN`. If you change the port/config, update `FRONTEND_ORIGIN`/`VITE_API_URL` docs too.
- No icon/animation libraries; CSS uses plain variables in `App.css` with a small pulse animation for the loading dots and a `prefers-reduced-motion` fallback.

## Project rules (from `context.md` — keep following these)

- Basic chatbot only; do not overengineer; no unnecessary abstractions, files, or folders.
- The user explicitly overrode the original no-RAG rule: RAG, embeddings, and a vector DB (ChromaDB) are now required. Do not add a general database, chat-history persistence, authentication, agents, MCP, or locally hosted LLMs.
- Do not move AI API logic into FastAPI route handlers.
- Frontend and backend stay independent; communication is only via the REST endpoint.
- Follow basic Python and React best practices; handle errors explicitly.
- Do not install dependencies without a reason. Backend direct deps are exactly the eleven in `basic-ai-chatbot/backend/requirements.txt` (`fastapi`, `uvicorn[standard]`, `httpx`, `python-dotenv`, `pydantic`, `python-multipart`, `pymupdf`, `rapidocr`, `pillow`, `pillow-heif`, `chromadb`); frontend adds only React, Vite, and the React Vite plugin. `rapidocr` brings transitive OCR/image packages (`onnxruntime`, `opencv-python-headless`, `Shapely`, etc.) and bundles its ONNX models in the wheel; `pillow-heif` bundles libheif for HEIC/HEIF decoding; `chromadb` brings transitive vector-store/HTTP packages (`hnswlib`/internal index, `tokenizers`, `aiohttp`, etc.) but its default ONNX embedding function is never called (we always pass Gemini-precomputed embeddings).
- **Keep requirements updated every time:** whenever a backend dependency is added, removed, or upgraded, update `basic-ai-chatbot/backend/requirements.txt` (pinned versions) and reinstall it. The root `requirements.txt` includes that file, so it updates automatically — do not duplicate the package list there.
- Keep `README.md` accurate about APIs/env variables and where they live **other than `.env`** (`.env.example`, `app/config.py`, `app/main.py`, `chatService.js`).
- Never put a real API key in `.env.example`, docs, source, or commits. `backend/.env` is gitignored and currently holds the user's Google Gemini API key (never copy or print it).
- **Current local provider config (in `backend/.env`):** Google Gemini via its OpenAI-compatible endpoint (`AI_API_URL=https://generativelanguage.googleapis.com/v1beta/openai/chat/completions`) with `AI_MODEL=gemini-3.5-flash-lite`. The code defaults in `app/config.py` remain OpenAI. Other Gemini models tested on 2026-12-21: `gemini-4-hydrogen` and `gemini-4-helium` intermittently returned upstream HTTP 503 high-demand; `gemini-2.5-flash`/`gemini-2.5-flash-lite`/`gemini-4-argon` returned 404 (no longer available to new users); `gemini-4-carbon`/`gemini-4-neon`/`gemini-3.1-pro-preview`/`gemini-pro-latest` returned 429 quota errors.
- **PDF OCR note:** The user's sample PDFs in `basic-ai-chatbot/documents/` (`CaseSummary_Fortis.pdf`, `LAMA_Discharge_Fortis.pdf`) are scanned image-only PDFs (0 chars of digital text), so the RapidOCR fallback is required for them. `rapidocr` is configured with `Global.log_level: error` to keep its logs quiet; models are bundled locally, no network download at runtime.
- **Vision note:** Image attachments are sent to the same `AI_API_URL`/`AI_MODEL` in OpenAI-compatible `image_url` format (`data:image/...;base64,...`). Verified with `gemini-3.5-flash-lite` on PNG, JPEG, WebP, GIF, BMP, TIFF, HEIC, and AVIF images; vision requires a vision-capable model. `image_service.py` converts HEIC/HEIF, GIF, BMP, TIFF, AVIF, ICO, TGA, PPM/PGM/PBM, PCX, and unknown-extension images to JPEG/PNG with Pillow before sending, resizing to max 2048 px and applying EXIF orientation.
- **RAG/ChromaDB note:** Embeddings are generated through Gemini's OpenAI-compatible embeddings endpoint (`AI_EMBEDDING_URL` derived from `AI_API_URL`, default model `gemini-embedding-001`, 3072 dimensions, same `AI_API_KEY`) — no local embedding model. ChromaDB stores chunks at `backend/chroma_db/` (gitignored). Verified live: PDF text ingestion, image vision ingestion, attached-file filtered retrieval, global follow-up retrieval, general chat with docs present, scanned-PDF OCR ingestion/retrieval. Changing `AI_EMBEDDING_MODEL` requires deleting `backend/chroma_db/` to avoid dimension mismatches. Previously uploaded files from before this feature are indexed the next time they are attached in chat.

## Local tooling in this environment (WSL2 on Windows)

- Repo files live on the Windows drive: `/mnt/c/Users/Sumit/Desktop/MotherGPT`, visible to Windows Python/Node as `C:\Users\Sumit\Desktop\MotherGPT`.
- `basic-ai-chatbot/backend/venv` was created with **Windows Python 3.13.9** (`python.exe -m venv venv`). It contains `venv/Scripts/python.exe` and `pip.exe` (not `bin/`). Run backend commands with `venv/Scripts/python.exe -m ...` from WSL, or after activating in Windows PowerShell/cmd.
- Bare `node`/`python` are not on WSL PATH. `node.exe`, `python.exe`, `npm`, `npx`, `curl.exe`, `netstat.exe`, `taskkill.exe` work from WSL.
- Windows processes use Windows networking. A server bound to `127.0.0.1` by Windows Python is **not** reachable from WSL `curl`; use `curl.exe` (Windows curl) for testing. Check `/tmp/opencode` logs if needed.
- To pass environment overrides to a Windows executable launched from WSL, list them in `WSLENV`, e.g.:
  `WSLENV=AI_API_KEY:AI_API_URL:AI_MODEL AI_API_KEY=test AI_API_URL=http://127.0.0.1:9011/v1/chat/completions venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8012`
  (`load_dotenv` does not override process env vars.)
- Starting `npm run dev` from WSL spawns a Windows `node.exe`; killing the WSL shell job may leave it alive. Find the listener with `netstat.exe -ano | grep :5173` and stop it with `taskkill.exe /PID <pid> /T /F`. Do not kill unrelated `node.exe`/`python.exe` processes.
- `MotherGPT/.gitignore` covers `.env`/`.env.*` (with `!.env.example`), Python caches/venvs (`__pycache__/`, `venv/`, etc.), Node/build output (`node_modules/`, `dist/`, `.vite/`, logs), local `documents/` folders (e.g. `basic-ai-chatbot/documents/`), `uploads/` folders (`backend/uploads/`), `chroma_db/` (ChromaDB vector store), and OS/editor files. The nested `backend/.gitignore` (now also `uploads/`, `chroma_db/`) and `frontend/.gitignore` remain as a second layer. The outer Windows user-profile repo still has no `.gitignore`.

## Useful commands

Run from the repo root (`MotherGPT/`):

```bash
basic-ai-chatbot/backend/venv/Scripts/python.exe -m pip install -r requirements.txt
```

Run from `basic-ai-chatbot/backend`:

```bash
venv/Scripts/python.exe -m pip install -r requirements.txt
venv/Scripts/python.exe -c "from app.main import app; print(list(app.openapi()['paths']))"
venv/Scripts/python.exe -m unittest discover -s tests -p "test_*.py" -v
venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```

Run from `basic-ai-chatbot/frontend`:

```bash
npm install
npm run dev      # http://localhost:5173
npm run build    # verifies JSX/CSS production bundle
```

See `Progress.md` for the exact verification already performed (including mock AI server checks) so you do not need to repeat all of it unless code changes.

## Handover protocol

- After any meaningful change, update `Progress.md` (what changed, why, verification results, remaining work) and keep this `AGENTS.md` and `basic-ai-chatbot/README.md` in sync with the code.
- Whenever dependencies change, update `basic-ai-chatbot/backend/requirements.txt` (the root `requirements.txt` follows it) and record the change in `Progress.md`.
- Keep `context.md` unmodified unless the user changes requirements.
- Before finishing, remove temporary test servers/files and `frontend/dist` build output if not needed; do not leave background processes running.
