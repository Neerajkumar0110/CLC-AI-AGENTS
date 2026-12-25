
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EvaluationStatus(str, Enum):
    EVALUATED = "evaluated"
    NOT_EVALUATED = "not_evaluated"
    UNCERTAIN = "uncertain"


class FactorEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: EvaluationStatus
    score: Optional[float] = Field(default=None, ge=0, le=10)
    reason: str
    evidence: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_score_status(self):
        if self.status == EvaluationStatus.EVALUATED:
            if self.score is None:
                raise ValueError(
                    "Evaluated factor must contain a score."
                )
        else:
            if self.score is not None:
                raise ValueError(
                    "Non-evaluated factor must have null score."
                )

        return self


class AIEvaluationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    program_interest: FactorEvaluation
    joining_readiness: FactorEvaluation
    career_motivation: FactorEvaluation
    program_readiness: FactorEvaluation
    joining_intent_signals: FactorEvaluation

    contradictions: list[str] = Field(default_factory=list)
    manual_review_recommended: bool = False
