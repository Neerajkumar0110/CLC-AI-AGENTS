FACTOR_WEIGHTS = {
    "program_interest": 25,
    "joining_readiness": 25,
    "career_motivation": 15,
    "program_readiness": 10,
    "joining_intent_signals": 25,
}

MANUAL_REVIEW_COVERAGE_THRESHOLD = 60

LABEL_THRESHOLDS = [
    (80, "High Intent"),
    (65, "Interested"),
    (45, "Moderate Intent"),
    (0, "Low Intent"),
]

RULESET_VERSION = "1.0"
