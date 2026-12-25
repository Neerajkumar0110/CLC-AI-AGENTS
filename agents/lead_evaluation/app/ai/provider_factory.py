from typing import Optional

from app.ai.provider import LLMProvider
from app.core.config import settings


def create_ai_provider() -> Optional[LLMProvider]:
    provider_name = settings.LLM_PROVIDER.lower().strip()

    if provider_name == "none":
        return None

    if provider_name == "gemini":
        from app.ai.providers.gemini_provider import GeminiProvider
        return GeminiProvider()

    if provider_name == "claude":
        raise NotImplementedError(
            "Claude provider integration is planned for a future phase."
        )

    raise ValueError(
        f"Unsupported LLM provider: {provider_name}"
    )
