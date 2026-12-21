import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
load_dotenv(BASE_DIR / ".env")

AI_API_URL = (
    os.getenv("AI_API_URL", "").strip() or "https://api.openai.com/v1/chat/completions"
)
AI_API_KEY = os.getenv("AI_API_KEY", "").strip()
AI_MODEL = os.getenv("AI_MODEL", "").strip() or "gpt-4o-mini"
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "").strip() or "http://localhost:5173"
