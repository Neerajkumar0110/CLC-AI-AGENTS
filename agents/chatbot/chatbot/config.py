"""Settings for the website chatbot, read from environment variables / .env."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent

PLACEHOLDER_KEYS = {
    "your_gemini_api_key_here", "YOUR_ACTUAL_GEMINI_API_KEY",
    "your_claude_api_key_here", "YOUR_ANTHROPIC_API_KEY",
}
DEFAULT_MODELS = {
    "claude": ("claude-opus-5-5", ""),
    "gemini": ("gemini-3.8-flash", "gemini-3.7-flash,gemini-3.5-flash,gemini-3.5-flash-lite"),
}

# Common local frontend dev servers (Vite, Create React App / Next.js), for testing.
DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"
)


def real_key(value: str | None) -> bool:
    return bool(value and value.strip()) and value.strip() not in PLACEHOLDER_KEYS


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str | None
    model: str  # the model of whichever provider is active
    fallback_models: tuple[str, ...]
    site_name: str
    avatar_name: str
    suggestions: tuple[str, ...]
    sites: tuple[str, ...]
    max_pages: int
    host: str
    port: int
    specimen_dir: Path
    # Storage, admin and integrations (all optional).
    db_path: Path = PROJECT_ROOT / "chatbot" / "data" / "chatbot.db"
    admin_api_key: str | None = None
    anthropic_api_key: str | None = None  # when set, Claude is used instead of Gemini
    effort: str = "medium"  # Claude only: low | medium | high | xhigh | max
    max_tokens: int = 16000  # Claude only
    embed_model: str | None = "gemini-embedding-001"  # None turns meaning-based search off
    webhook_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    notify_email: str | None = None
    timezone: str = "Asia/Kolkata"
    call_hours: tuple[int, int] = (10, 18)  # bookable hours, local time, start inclusive
    call_minutes: int = 30
    fact_check: bool = True
    # Websites (origins) allowed to call the API from a browser, e.g. the frontend's
    # domain. "*" allows any site. Empty means same-origin only.
    cors_origins: tuple[str, ...] = ()

    @property
    def provider(self) -> str:
        """Claude when ANTHROPIC_API_KEY is set, otherwise Gemini."""
        return "claude" if real_key(self.anthropic_api_key) else "gemini"

    @property
    def key_configured(self) -> bool:
        return real_key(self.anthropic_api_key) or real_key(self.gemini_api_key)

    @property
    def gemini_key_configured(self) -> bool:
        return real_key(self.gemini_api_key)


def load_settings() -> Settings:
    port = int(os.getenv("CHATBOT_PORT", "8100"))
    host = os.getenv("CHATBOT_HOST", "127.0.0.1")
    # The bot is built for Career Lab Consulting; CHATBOT_SITES points it elsewhere.
    default_site = "https://www.careerlabconsulting.com/"
    sites = tuple(
        url.strip()
        for url in os.getenv("CHATBOT_SITES", default_site).split(",")
        if url.strip()
    )
    anthropic_api_key = os.getenv("ANTHROPIC_API_KEY")
    provider = "claude" if real_key(anthropic_api_key) else "gemini"
    prefix = provider.upper()  # CLAUDE_MODEL / GEMINI_MODEL, CLAUDE_FALLBACK_MODELS / ...
    default_model, default_fallbacks = DEFAULT_MODELS[provider]
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY"),
        anthropic_api_key=anthropic_api_key,
        model=os.getenv(f"{prefix}_MODEL") or default_model,
        fallback_models=tuple(
            m.strip()
            for m in os.getenv(f"{prefix}_FALLBACK_MODELS", default_fallbacks).split(",")
            if m.strip()
        ),
        effort=os.getenv("CLAUDE_EFFORT", "medium").strip().lower() or "medium",
        max_tokens=int(os.getenv("CLAUDE_MAX_TOKENS", "16000")),
        site_name=os.getenv("CHATBOT_SITE_NAME", "Career Lab Consulting"),
        avatar_name=os.getenv("CHATBOT_AVATAR_NAME", "Pip"),
        suggestions=tuple(
            q.strip()
            for q in os.getenv(
                "CHATBOT_SUGGESTIONS",
                "🤖 What AI services do you offer?|🧠 Tell me about your custom LLM work|"
                "📈 Do you have case studies?|💸 What is your refund policy?|"
                "📅 Can I book a call with the team?",
            ).split("|")
            if q.strip()
        ),
        sites=sites,
        max_pages=int(os.getenv("CHATBOT_MAX_PAGES", "50")),
        host=host,
        port=port,
        specimen_dir=Path(os.getenv("CHATBOT_SPECIMEN_DIR", PROJECT_ROOT / "site")),
        db_path=Path(os.getenv("CHATBOT_DB_PATH", PROJECT_ROOT / "chatbot" / "data" / "chatbot.db")),
        admin_api_key=os.getenv("ADMIN_API_KEY") or None,
        embed_model=(os.getenv("CHATBOT_EMBED_MODEL", "gemini-embedding-001").strip() or None)
        if os.getenv("CHATBOT_EMBED_MODEL", "").lower() not in ("off", "none")
        else None,
        webhook_url=os.getenv("CHATBOT_WEBHOOK_URL") or os.getenv("CHATBOT_HANDOFF_WEBHOOK_URL") or None,
        smtp_host=os.getenv("CHATBOT_SMTP_HOST") or None,
        smtp_port=int(os.getenv("CHATBOT_SMTP_PORT", "587")),
        smtp_user=os.getenv("CHATBOT_SMTP_USER") or None,
        smtp_password=os.getenv("CHATBOT_SMTP_PASSWORD") or None,
        notify_email=os.getenv("CHATBOT_NOTIFY_EMAIL") or None,
        timezone=os.getenv("CHATBOT_TIMEZONE", "Asia/Kolkata"),
        call_hours=_hours(os.getenv("CHATBOT_CALL_HOURS", "10-18")),
        call_minutes=int(os.getenv("CHATBOT_CALL_MINUTES", "30")),
        fact_check=os.getenv("CHATBOT_FACT_CHECK", "on").lower() not in ("off", "0", "false"),
        cors_origins=tuple(
            o.strip().rstrip("/")
            for o in os.getenv("CHATBOT_CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
            if o.strip()
        ),
    )


def _hours(value: str) -> tuple[int, int]:
    start, _, end = value.partition("-")
    return int(start), int(end)
