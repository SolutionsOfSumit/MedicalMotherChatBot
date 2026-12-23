import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
CHROMA_DIR = BASE_DIR / "chroma_db"
load_dotenv(BASE_DIR / ".env")

AI_API_URL = (
    os.getenv("AI_API_URL", "").strip() or "https://api.openai.com/v1/chat/completions"
)
AI_API_KEY = os.getenv("AI_API_KEY", "").strip()
AI_MODEL = os.getenv("AI_MODEL", "").strip() or "gpt-4o-mini"


def _default_embedding_url(chat_url: str) -> str:
    if chat_url.endswith("/chat/completions"):
        return chat_url[: -len("/chat/completions")] + "/embeddings"
    return "https://api.openai.com/v1/embeddings"


AI_EMBEDDING_URL = os.getenv("AI_EMBEDDING_URL", "").strip() or _default_embedding_url(
    AI_API_URL
)
AI_EMBEDDING_MODEL = os.getenv("AI_EMBEDDING_MODEL", "").strip() or (
    "gemini-embedding-001"
    if "generativelanguage.googleapis.com" in AI_API_URL
    else "text-embedding-3-small"
)
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "").strip() or "http://localhost:5173"
