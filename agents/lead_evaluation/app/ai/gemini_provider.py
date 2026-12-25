
import json
import logging

from google import genai
from google.genai import types

from app.ai.provider import LLMProvider
from app.core.config import settings
from app.schemas.evaluation import AIEvaluationResult

logger = logging.getLogger(__name__)


class GeminiProvider(LLMProvider):

    def __init__(self):
        if not settings.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY is missing.")

        if not settings.LLM_MODEL:
            raise ValueError("LLM_MODEL is missing.")

        self.client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(
                timeout=settings.LLM_TIMEOUT_SECONDS * 1000
            ),
        )

        self.model = settings.LLM_MODEL

    def evaluate(
        self,
        candidate_data: dict,
        prompt: str,
    ) -> AIEvaluationResult:

        combined_prompt = (
            "Evaluate the following candidate data.\n\n"
            f"Candidate Data:\n"
            f"{json.dumps(candidate_data, ensure_ascii=False, indent=2)}"
        )

        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=combined_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=prompt,
                    response_mime_type="application/json",
                    response_schema=AIEvaluationResult,
                    temperature=0,
                ),
            )

            if not response.text:
                raise ValueError("Gemini returned an empty response.")

            result = json.loads(response.text)

            return AIEvaluationResult.model_validate(result)

        except Exception:
            logger.exception("Gemini evaluation request failed.")
            raise RuntimeError(
                "Gemini evaluation request failed."
            ) from None
