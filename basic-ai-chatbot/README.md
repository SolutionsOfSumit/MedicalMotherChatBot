# Basic AI Chatbot (MotherGPT)

A minimal, stateless AI chatbot.

- **Frontend:** React + Vite (JavaScript, plain CSS, Fetch API)
- **Backend:** Python + FastAPI (Uvicorn, HTTPX, python-dotenv, Pydantic, python-multipart)
- **AI provider:** any OpenAI-compatible Chat Completions API (OpenAI by default)

The browser sends a question to `POST /api/chat`. The FastAPI backend calls the external AI API with HTTPX and returns the reply. Files selected with the paperclip button are sent to `POST /api/upload` and saved in `backend/uploads/`. The conversation itself lives only in React state and disappears on refresh; each question is answered independently (previous messages are not sent to the AI).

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
│   │   │   └── uploads.py     # POST /api/upload
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   └── ai_service.py  # HTTPX call to the AI API
│   │   └── schemas/
│   │       ├── __init__.py
│   │       ├── chat.py        # Pydantic request/response models
│   │       └── upload.py      # upload response model
│   ├── uploads/               # uploaded files (auto-created, gitignored)
│   ├── venv/                  # local virtual environment (gitignored)
│   ├── .env                   # local secrets (gitignored)
│   ├── .env.example           # template for .env
│   ├── .gitignore
│   └── requirements.txt
├── frontend/
│   ├── public/
│   │   └── favicon.svg
│   ├── src/
│   │   ├── components/
│   │   │   ├── ChatWindow.jsx
│   │   │   ├── Message.jsx
│   │   │   └── ChatInput.jsx
│   │   ├── services/
│   │   │   └── chatService.js
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   └── App.css
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   └── .gitignore
└── README.md
```

## Prerequisites

- Python 3.10+ (tested with Python 3.13)
- Node.js 20.19+ and npm (tested with Node 24 and npm 11)
- An API key for an OpenAI-compatible Chat Completions API (for example, an OpenAI API key)

## APIs and environment variables

### API used

- **OpenAI Chat Completions API:** `POST https://api.openai.com/v1/chat/completions`
  - Called only by the backend, in `backend/app/services/ai_service.py`, using HTTPX.
  - The API key never reaches the browser.
  - Any OpenAI-compatible Chat Completions endpoint can be used instead by changing `AI_API_URL` and `AI_MODEL`.

### Local backend endpoints

- **`POST /api/chat`** — JSON body `{ "message": "..." }` (1–4000 chars), returns `{ "reply": "..." }`.
- **`POST /api/upload`** — multipart form field `file` (one or more files can be selected in the UI; each is sent in its own request).
  - Saves files to `basic-ai-chatbot/backend/uploads/` (created automatically, gitignored). Filenames are sanitized; duplicates get `_1`, `_2`, ... suffixes. Max size is 10 MB per file.
  - Success: `200 { "message": "File uploaded successfully: <saved-name>" }`. Errors use FastAPI's `{ "detail": "..." }` with 400 (empty/invalid name), 413 (too large), 422 (missing file), or 500 (save failure).
  - Uploaded files are only stored; they are not sent to the AI.

### Backend environment variables

Template: `backend/.env.example`. Local values (gitignored): `backend/.env`.
They are loaded with `python-dotenv` and read in `backend/app/config.py`.

| Variable | Required | Default | Where it is used | Purpose |
| --- | --- | --- | --- | --- |
| `AI_API_KEY` | **Yes** | none (empty) | `backend/app/config.py` -> `backend/app/services/ai_service.py` | Sent as `Authorization: Bearer <key>` to the AI API. If empty, the API responds with HTTP 503 and a clear message. |
| `AI_API_URL` | No | `https://api.openai.com/v1/chat/completions` | `backend/app/config.py` -> `backend/app/services/ai_service.py` | Full URL of the Chat Completions endpoint. |
| `AI_MODEL` | No | `gpt-4o-mini` | `backend/app/config.py` -> `backend/app/services/ai_service.py` | Model name sent in the request body. |
| `FRONTEND_ORIGIN` | No | `http://localhost:5173` | `backend/app/config.py` -> `backend/app/main.py` | Origin allowed by CORS (`CORSMiddleware`). |

Example for Google Gemini (OpenAI-compatible endpoint) in `backend/.env`:

```env
AI_API_URL=https://generativelanguage.googleapis.com/v1beta/openai/chat/completions
AI_MODEL=gemini-3.5-flash-lite
```

### Frontend environment variable

Read in `frontend/src/services/chatService.js` through `import.meta.env.VITE_API_URL`.

| Variable | Required | Default | Where it is read | Purpose |
| --- | --- | --- | --- | --- |
| `VITE_API_URL` | No | `http://localhost:8000` | `frontend/src/services/chatService.js` | Base URL of the backend API. Needed only if the backend does not run at `http://localhost:8000`. Set it in a local `frontend/.env.local` (not created by default) and restart `npm run dev`. |

Nothing else is required in a frontend `.env`; the default above works for local development.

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

Optional variables (`AI_API_URL`, `AI_MODEL`, `FRONTEND_ORIGIN`) already have working defaults. Restart the backend after any change to `.env`.

Start the API server from the `backend/` directory (with the virtual environment active):

```bash
uvicorn app.main:app --reload --port 8000
```

Backend URL: `http://localhost:8000` (interactive API docs: `http://localhost:8000/docs`).

### 2. Start the frontend

Open a second terminal:

```bash
cd basic-ai-chatbot/frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite is configured to always use port `5173` (`frontend/vite.config.js`), which matches the backend's default `FRONTEND_ORIGIN`.

### 3. Use the chatbot

- Type a question and press **Enter** (or click **Send**). Use **Shift + Enter** for a new line.
- Click the paperclip button to upload one or more files. Each file is saved on the backend and a success or error message appears in the conversation.
- A typing indicator appears while the AI response is loading.
- **New Chat** clears the conversation and the input box and focuses the input.
- **Clear conversation** empties the conversation.
- The moon/sun button in the header switches between light and dark mode. It starts from your system color preference; the choice is not saved across page refreshes.
- Refreshing the page clears everything; there is no chat history.

## Production build (optional)

```bash
cd basic-ai-chatbot/frontend
npm run build
npm run preview
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Frontend shows "AI service is not configured..." (HTTP 503) | `AI_API_KEY` is empty in `backend/.env`. Add your key and restart Uvicorn. |
| Frontend shows "The AI service returned an error (HTTP 503)" or "rate-limited or out of quota" | The configured AI model is overloaded or unavailable on the provider's free tier. Try again, or set `AI_MODEL` in `backend/.env` to another available model and restart Uvicorn. |
| Frontend shows "The AI service rejected the API key..." | The key is invalid or lacks access to `AI_MODEL`. Check both values and restart the backend. |
| Frontend shows "Cannot reach the server..." | The backend is not running at `http://localhost:8000`. Start it, or set `VITE_API_URL` in `frontend/.env.local` to the correct URL and restart `npm run dev`. |
| Upload fails with "The file is too large..." | Each file must be 10 MB or smaller. |
| Upload fails with "The uploaded file is empty." or "invalid name" | Select a non-empty file with a normal filename. |
| Backend fails to start with a `python-multipart` error | Reinstall backend dependencies: `pip install -r requirements.txt` (in `backend/` or the repo root). |
| Browser console reports a CORS error | Make sure you opened the app at `http://localhost:5173` (not `127.0.0.1` or another port) or update `FRONTEND_ORIGIN` in `backend/.env` and restart Uvicorn. |
| Port 5173 is already in use | Vite is set to fail instead of switching ports so CORS stays correct. Free port 5173, or change `server.port` in `frontend/vite.config.js` and `FRONTEND_ORIGIN` in `backend/.env` together. |

## Behaviour notes

- Request limit: 1 to 4000 characters per message.
- Upload limit: 10 MB per file, any file type; files are stored in `backend/uploads/` and are not analyzed by the AI. Filename is sanitized and de-duplicated; uploads are ignored by git.
- The backend times out AI API calls after 30 seconds and returns a readable error message instead of crashing.
- No database, authentication, chat history, RAG, agents, or local LLM hosting is used.
