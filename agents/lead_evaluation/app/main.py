from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.ai.ai_evaluator import AIEvaluator
from app.ai.provider_factory import create_ai_provider
from app.api.routes import router
from app.core.config import settings
from app.core.logging_config import configure_logging
from app.database.migrations import migrate_database
from app.database.session import engine
from app.database import models

logger = configure_logging()


class RequestBodyTooLarge(Exception):
    """Raised when streamed request bytes exceed the configured limit."""


class RequestBodyLimitMiddleware:
    """Enforce request size for both Content-Length and streamed bodies."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_content_length = headers.get(b"content-length")
        if raw_content_length is not None:
            try:
                content_length = int(raw_content_length)
            except (TypeError, ValueError):
                response = JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
                await response(scope, receive, send)
                return

            if content_length < 0:
                response = JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
                await response(scope, receive, send)
                return

            if content_length > settings.MAX_REQUEST_BODY_BYTES:
                response = JSONResponse(
                    status_code=413,
                    content={"detail": "Request body is too large."},
                )
                await response(scope, receive, send)
                return

        received_bytes = 0
        response_started = False

        async def limited_receive():
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > settings.MAX_REQUEST_BODY_BYTES:
                    raise RequestBodyTooLarge
            return message

        async def tracked_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except RequestBodyTooLarge:
            if response_started:
                raise
            response = JSONResponse(
                status_code=413,
                content={"detail": "Request body is too large."},
            )
            await response(scope, receive, send)


@asynccontextmanager
async def lifespan(app: FastAPI):
    migrate_database(engine)
    provider = create_ai_provider()
    app.state.ai_evaluator = AIEvaluator(provider)
    logger.info(
        "Application started. Provider: %s",
        settings.LLM_PROVIDER,
    )
    yield
    engine.dispose()
    logger.info("Application shutdown complete.")


app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "AI-powered backend engine for company lead "
        "interest and joining intent evaluation."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    RequestBodyLimitMiddleware,
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )
    return response


app.include_router(router)


@app.get("/")
def root():
    return {
        "message": f"{settings.APP_NAME} API is running",
    }


@app.get("/health")
def health_check():
    """Liveness probe: the API process is running."""
    return {
        "status": "healthy",
    }


@app.get("/ready")
def readiness_check():
    """Readiness probe: database and AI provider are configured."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        logger.error("Readiness check failed: database unavailable.")
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "database_unavailable"},
        )

    evaluator = getattr(app.state, "ai_evaluator", None)
    if evaluator is None or evaluator.provider is None:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "ai_provider_unavailable"},
        )

    return {"status": "ready"}
