import json
import logging

from google import genai
from google.genai import types

from app.ai.provider import LLMProvider
from app.core.config import settings
from app.schemas.evaluation import AIEvaluationResult

logger = logging.getLogger(__name__)


# Gemini's API schema subset does not accept Pydantic's
# additionalProperties keyword. Keep this provider schema explicit and
# validate the returned JSON with the canonical Pydantic model afterwards.
FACTOR_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "status": {
            "type": "STRING",
            "enum": ["evaluated", "not_evaluated", "uncertain"],
        },
        "score": {
            "type": "NUMBER",
            "minimum": 0,
            "maximum": 10,
            "nullable": True,
        },
        "reason": {"type": "STRING"},
        "evidence": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
    },
    "required": ["status", "score", "reason", "evidence"],
}

GEMINI_EVALUATION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "program_interest": FACTOR_RESPONSE_SCHEMA,
        "joining_readiness": FACTOR_RESPONSE_SCHEMA,
        "career_motivation": FACTOR_RESPONSE_SCHEMA,
        "program_readiness": FACTOR_RESPONSE_SCHEMA,
        "joining_intent_signals": FACTOR_RESPONSE_SCHEMA,
        "contradictions": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "manual_review_recommended": {"type": "BOOLEAN"},
    },
    "required": [
        "program_interest",
        "joining_readiness",
        "career_motivation",
        "program_readiness",
        "joining_intent_signals",
        "contradictions",
        "manual_review_recommended",
    ],
}


class GeminiProvider(LLMProvider):
    provider_name = "gemini"

    def __init__(self):
        if not settings.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY is missing.")

        if not settings.LLM_MODEL:
            raise ValueError("LLM_MODEL is missing.")

        self.model = settings.LLM_MODEL
        self.client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(
                timeout=settings.LLM_TIMEOUT_SECONDS * 1000,
                retry_options=types.HttpRetryOptions(
                    attempts=3,
                    initial_delay=1,
                    http_status_codes=[500, 502, 503, 504],
                ),
            ),
        )

    def evaluate(
        self,
        candidate_data: dict,
        prompt: str,
    ) -> AIEvaluationResult:
        candidate_json = json.dumps(
            candidate_data,
            ensure_ascii=False,
            separators=(",", ":"),
        )

        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=(
                    "Evaluate this candidate data using the system instructions.\\n"
                    f"CANDIDATE_DATA:\\n{candidate_json}"
                ),
                config=types.GenerateContentConfig(
                    system_instruction=prompt,
                    response_mime_type="application/json",
                    response_schema=GEMINI_EVALUATION_SCHEMA,
                    temperature=0,
                ),
            )

            if not response.text:
                raise RuntimeError("Gemini returned an empty response.")

            parsed = json.loads(response.text)
            return AIEvaluationResult.model_validate(parsed)

        except (ValueError, TypeError):
            # Validation/JSON exceptions may contain model-returned candidate
            # text. Avoid logging exception payloads or response contents.
            logger.error("Gemini returned invalid structured evaluation data.")
            raise RuntimeError(
                "Gemini returned invalid structured evaluation data."
            ) from None

        except Exception as exc:
            # Provider SDK exceptions can include request/response metadata.
            # Log only the error type and status, never the raw details.
            logger.error(
                "Gemini evaluation request failed (%s, status=%s).",
                type(exc).__name__,
                getattr(exc, "code", None),
            )
            raise RuntimeError(
                "Gemini evaluation request failed."
            ) from None
