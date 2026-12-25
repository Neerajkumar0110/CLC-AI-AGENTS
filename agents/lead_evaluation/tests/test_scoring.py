import pytest

from app.scoring.calculator import calculate_score


def test_all_factors_evaluated():
    evaluations = {
        "program_interest": {"status": "evaluated", "score": 10},
        "joining_readiness": {"status": "evaluated", "score": 8},
        "career_motivation": {"status": "evaluated", "score": 8},
        "program_readiness": {"status": "evaluated", "score": 6},
        "joining_intent_signals": {"status": "evaluated", "score": 10},
    }

    result = calculate_score(evaluations)

    assert result.score == 88.0
    assert result.label == "High Intent"
    assert result.coverage == 100.0
    assert result.manual_review_required is False


def test_missing_factors_are_not_zero():
    evaluations = {
        "program_interest": {"status": "evaluated", "score": 8},
        "joining_readiness": {"status": "evaluated", "score": 10},
        "career_motivation": {"status": "not_evaluated", "score": None},
        "program_readiness": {"status": "not_evaluated", "score": None},
        "joining_intent_signals": {"status": "not_evaluated", "score": None},
    }

    result = calculate_score(evaluations)

    assert result.score == 90.0
    assert result.coverage == 50.0
    assert result.manual_review_required is True


def test_uncertain_factors_are_excluded():
    evaluations = {
        "program_interest": {"status": "evaluated", "score": 8},
        "joining_readiness": {"status": "uncertain", "score": None},
        "career_motivation": {"status": "evaluated", "score": 6},
        "program_readiness": {"status": "not_evaluated", "score": None},
        "joining_intent_signals": {"status": "evaluated", "score": 10},
    }

    result = calculate_score(evaluations)

    assert result.coverage == 65.0
    assert result.score == 83.1
    assert result.manual_review_required is False


def test_no_evaluated_factors_raises_error():
    evaluations = {
        "program_interest": {"status": "not_evaluated", "score": None},
        "joining_readiness": {"status": "not_evaluated", "score": None},
        "career_motivation": {"status": "uncertain", "score": None},
        "program_readiness": {"status": "not_evaluated", "score": None},
        "joining_intent_signals": {"status": "not_evaluated", "score": None},
    }

    with pytest.raises(ValueError):
        calculate_score(evaluations)


@pytest.mark.parametrize(
    ("score", "expected_label"),
    [
        (80, "High Intent"),
        (79.9, "Interested"),
        (65, "Interested"),
        (64.9, "Moderate Intent"),
        (45, "Moderate Intent"),
        (44.9, "Low Intent"),
    ],
)
def test_score_boundary_labels(score, expected_label):
    evaluations = {
        factor: {"status": "evaluated", "score": score / 10}
        for factor in (
            "program_interest",
            "joining_readiness",
            "career_motivation",
            "program_readiness",
            "joining_intent_signals",
        )
    }

    result = calculate_score(evaluations)

    assert result.score == score
    assert result.label == expected_label


def test_exactly_sixty_percent_coverage_does_not_trigger_manual_review():
    evaluations = {
        "program_interest": {"status": "evaluated", "score": 8},
        "joining_readiness": {"status": "evaluated", "score": 8},
        "career_motivation": {"status": "not_evaluated", "score": None},
        "program_readiness": {"status": "evaluated", "score": 8},
        "joining_intent_signals": {"status": "not_evaluated", "score": None},
    }

    result = calculate_score(evaluations)

    assert result.coverage == 60.0
    assert result.manual_review_required is False


def test_out_of_range_factor_score_is_rejected():
    evaluations = {
        "program_interest": {"status": "evaluated", "score": 10.1},
    }

    with pytest.raises(ValueError, match="Invalid score"):
        calculate_score(evaluations)


def test_zero_factor_score_is_valid_evidence_not_missing_data():
    evaluations = {
        "program_interest": {"status": "evaluated", "score": 0},
    }

    result = calculate_score(evaluations)

    assert result.score == 0.0
    assert result.label == "Low Intent"
    assert result.coverage == 25.0
    assert result.manual_review_required is True


def test_evaluated_factor_without_score_is_rejected():
    evaluations = {
        "program_interest": {"status": "evaluated", "score": None},
    }

    with pytest.raises(ValueError, match="missing a score"):
        calculate_score(evaluations)


def test_decimal_factor_scores_are_weighted_and_rounded():
    evaluations = {
        "program_interest": {"status": "evaluated", "score": 8.5},
        "joining_readiness": {"status": "evaluated", "score": 7.5},
    }

    result = calculate_score(evaluations)

    assert result.score == 80.0
    assert result.coverage == 50.0
    assert result.manual_review_required is True


@pytest.mark.parametrize("invalid_score", [-0.1, 10.1, float("nan"), float("inf"), True, "8"])
def test_invalid_factor_score_types_and_ranges_are_rejected(invalid_score):
    evaluations = {
        "program_interest": {"status": "evaluated", "score": invalid_score},
    }

    with pytest.raises(ValueError, match="Invalid score"):
        calculate_score(evaluations)
