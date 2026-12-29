from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import FRONTEND_ORIGINS
from app.routes.calendar import router as calendar_router
from app.routes.chat import router as chat_router
from app.routes.documents import router as documents_router
from app.routes.library import router as library_router
from app.routes.previews import router as previews_router
from app.routes.rag import router as rag_router
from app.routes.uploads import router as uploads_router

app = FastAPI(title="Basic AI Chatbot API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

print("Allowed frontends:", ", ".join(FRONTEND_ORIGINS))
app.include_router(chat_router, prefix="/api")
app.include_router(uploads_router, prefix="/api")
app.include_router(previews_router, prefix="/api")
app.include_router(rag_router, prefix="/api")
app.include_router(library_router, prefix="/api")
app.include_router(calendar_router, prefix="/api")
app.include_router(documents_router, prefix="/api")
