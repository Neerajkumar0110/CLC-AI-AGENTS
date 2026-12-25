from dataclasses import dataclass
import math

from app.scoring.weights import (
    FACTOR_WEIGHTS,
    LABEL_THRESHOLDS,
    MANUAL_REVIEW_COVERAGE_THRESHOLD,
)


class NoEvaluableFactorsError(ValueError):
    """Raised when no factor has sufficient evidence for scoring."""


@dataclass
class ScoringResult:
    score: float
    label: str
    coverage: float
    manual_review_required: bool


def calculate_score(evaluations: dict) -> ScoringResult:

    weighted_score = 0.0
    evaluated_weight = 0

    for factor, weight in FACTOR_WEIGHTS.items():

        evaluation = evaluations.get(factor)

        if not evaluation:
            continue

        status = evaluation.get("status")
        score = evaluation.get("score")

        if status != "evaluated":
            continue

        if score is None:
            raise ValueError(
                f"Evaluated factor is missing a score: {factor}"
            )

        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not math.isfinite(score)
            or not 0 <= score <= 10
        ):
            raise ValueError(
                f"Invalid score for factor: {factor}"
            )

        weighted_score += score * weight
        evaluated_weight += weight

    if evaluated_weight == 0:
        raise NoEvaluableFactorsError(
            "No factors could be evaluated. "
            "A final score and label cannot be generated."
        )

    final_score = round(
        (weighted_score / evaluated_weight) * 10,
        1,
    )

    coverage = round(evaluated_weight, 1)

    label = next(
        label
        for threshold, label in LABEL_THRESHOLDS
        if final_score >= threshold
    )

    return ScoringResult(
        score=final_score,
        label=label,
        coverage=coverage,
        manual_review_required=(
            coverage < MANUAL_REVIEW_COVERAGE_THRESHOLD
        ),
    )
