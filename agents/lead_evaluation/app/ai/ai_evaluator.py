
import logging
from typing import Optional

from app.ai.prompts import SYSTEM_PROMPT
from app.ai.provider import LLMProvider
from app.schemas.evaluation import AIEvaluationResult

logger = logging.getLogger(__name__)


class AIEvaluator:
    def __init__(self, provider: Optional[LLMProvider]):
        self.provider = provider

    def evaluate_candidate(
        self,
        candidate_data: dict,
    ) -> AIEvaluationResult:

        if self.provider is None:
            raise RuntimeError("AI provider is not configured.")

        try:
            result = self.provider.evaluate(
                candidate_data=candidate_data,
                prompt=SYSTEM_PROMPT,
            )

            return AIEvaluationResult.model_validate(result)

        except Exception:
            logger.exception("AI candidate evaluation failed.")
            raise
