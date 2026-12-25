"""Local test server for the website chatbot.

Run:  python -m chatbot.server     then open http://127.0.0.1:8100
"""

import hmac
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from chatbot.agent import AgentConfigurationError, AgentError, ChatAgent
from chatbot.config import Settings, load_settings
from chatbot.embeddings import Embedder
from chatbot.knowledge import KnowledgeBase
from chatbot.notify import Notifier
from chatbot.store import Store

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=4000)

    @field_validator("session_id", "message")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("cannot be empty")
        return value


class ResetRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)


def _index_with_retry(kb: KnowledgeBase, attempts: int = 10) -> None:
    # A local test site (CHATBOT_SPECIMEN_DIR, served at /site) is only reachable once
    # this server finishes starting, and sites can be slow, so retry a few times.
    for attempt in range(attempts):
        time.sleep(0.5 if attempt == 0 else 1.0)
        kb.build()
        if kb.status()["pages"]:
            return


def create_app(
    settings: Settings | None = None,
    kb: KnowledgeBase | None = None,
    agent: ChatAgent | None = None,
    index_on_startup: bool = True,
) -> FastAPI:
    settings = settings or load_settings()
    store = agent.store if agent else Store(settings.db_path)
    if kb is None:
        embedder = None
        # Meaning-based search uses Gemini embeddings, so it needs a Gemini key
        # (even when Claude writes the answers).
        if settings.embed_model and settings.gemini_key_configured:
            embedder = Embedder(settings.embed_model, store, api_key=settings.gemini_api_key)
        kb = KnowledgeBase(settings.sites, settings.max_pages, embedder=embedder)
    agent = agent or ChatAgent(kb, settings, store=store, notifier=Notifier(settings))

    def require_admin(key: str | None) -> None:
        if not settings.admin_api_key:
            raise HTTPException(status_code=503, detail="Set ADMIN_API_KEY in .env to use admin endpoints.")
        if not key or not hmac.compare_digest(key, settings.admin_api_key):
            raise HTTPException(status_code=401, detail="Missing or wrong X-Admin-Key header.")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if index_on_startup:
            threading.Thread(target=_index_with_retry, args=(kb,), daemon=True).start()
        yield

    app = FastAPI(title="Website Chatbot (local test)", lifespan=lifespan)
    if settings.cors_origins:
        # Lets a frontend on another domain call the API from the browser.
        # No cookies are used, so credentials stay off.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "X-Admin-Key"],
            allow_credentials=False,
            max_age=600,
        )
    app.state.kb, app.state.agent, app.state.settings = kb, agent, settings

    if settings.specimen_dir.is_dir():
        app.mount("/site", StaticFiles(directory=settings.specimen_dir, html=True), name="site")

    @app.get("/", include_in_schema=False)
    def chat_page():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/admin", include_in_schema=False)
    def admin_page():
        # The page itself holds no data; it asks for the admin key and calls /api/admin/*.
        return FileResponse(STATIC_DIR / "admin.html", headers={"X-Robots-Tag": "noindex", "Cache-Control": "no-store"})

    @app.get("/api/status")
    def status():
        return {
            **kb.status(),
            "site_name": settings.site_name,
            "avatar_name": settings.avatar_name,
            "suggestions": list(settings.suggestions),
            "provider": settings.provider,
            "model": settings.model,
            "fallback_models": list(settings.fallback_models),
            "api_key_configured": settings.key_configured,
        }

    @app.post("/api/chat")
    def chat(payload: ChatRequest):
        try:
            result = agent.chat(payload.session_id, payload.message)
        except AgentConfigurationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except AgentError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"reply": result.reply, "model": result.model, "followups": result.followups, "sources": result.sources,
                "tool_calls": result.tool_calls, "events": result.events, "verification": result.verification}

    @app.post("/api/reset")
    def reset(payload: ResetRequest):
        agent.reset(payload.session_id)
        return {"ok": True}

    @app.post("/api/reindex", status_code=202)
    def reindex():
        threading.Thread(target=kb.build, daemon=True).start()
        return {"ok": True, "message": "Re-indexing started."}

    @app.get("/api/search")
    def search(q: str = Query(min_length=1, max_length=200), k: int = Query(5, ge=1, le=20)):
        return {
            "results": [
                {"score": round(score, 3), "url": c.url, "title": c.title, "section": c.heading, "text": c.text}
                for score, c in kb.search(q, k)
            ]
        }

    # ----- admin (team) endpoints: need the X-Admin-Key header ----------------
    @app.get("/api/admin/leads", tags=["Admin"])
    def admin_leads(x_admin_key: str | None = Header(default=None), all_sites: bool = False):
        require_admin(x_admin_key)
        return {"leads": store.list_leads(None if all_sites else settings.site_name)}

    @app.get("/api/admin/bookings", tags=["Admin"])
    def admin_bookings(x_admin_key: str | None = Header(default=None), all_sites: bool = False):
        require_admin(x_admin_key)
        return {"bookings": store.list_bookings(None if all_sites else settings.site_name)}

    return app


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    _settings = load_settings()
    uvicorn.run(create_app(_settings), host=_settings.host, port=_settings.port)
