from abc import ABC, abstractmethod

from app.schemas.evaluation import AIEvaluationResult


class LLMProvider(ABC):
    """
    Common interface for all LLM providers.

    Gemini and Claude providers must implement this interface.
    """

    @abstractmethod
    def evaluate(
        self,
        candidate_data: dict,
        prompt: str,
    ) -> AIEvaluationResult:
        """
        Evaluate candidate data using the configured LLM.

        Args:
            candidate_data: Minimized candidate information.
            prompt: Evaluation instructions and scoring rubrics.

        Returns:
            AIEvaluationResult containing validated factor evaluations.

        Raises:
            NotImplementedError: If the provider does not implement evaluation.
            ValueError: If the provider response is invalid.
            RuntimeError: If the provider request fails.
        """
        raise NotImplementedError