from app.ai.prompts import PROMPT_VERSION, SYSTEM_PROMPT


def test_prompt_has_explicit_nontechnical_and_class_12_fairness_rules():
    prompt = SYSTEM_PROMPT.lower()

    assert PROMPT_VERSION == "1.5"
    assert "never assign a low score solely because a candidate is non-technical" in prompt
    assert "class 12" in prompt
    assert "not_evaluated rather than guessing" in prompt


def test_prompt_does_not_use_employment_or_career_break_as_motivation_proxy():
    prompt = SYSTEM_PROMPT.lower()

    assert "do not infer weak motivation from being unemployed" in prompt
    assert "career-break length" in prompt
    assert "use not_evaluated instead of making assumptions" in prompt



def test_prompt_requires_specific_preparation_evidence_not_degree_label():
    prompt = SYSTEM_PROMPT.lower()

    assert PROMPT_VERSION == "1.5"
    assert "a degree title" in prompt
    assert "must not determine" in prompt
    assert "specific evidence of relevant" in prompt
    assert "program_readiness not_evaluated rather than guessing" in prompt


def test_prompt_does_not_award_high_career_motivation_from_goal_category_alone():
    prompt = SYSTEM_PROMPT.lower()

    assert "do not assign 10 or 8 based on main_goal alone" in prompt
    assert "explicit, strong motivation evidence" in prompt
    assert "main_goal field is a selected category" in prompt


def test_prompt_requires_strict_readiness_evidence_gate_for_all_qualifications():
    prompt = SYSTEM_PROMPT.lower()

    assert "strict gate" in prompt
    assert "program_readiness must be" in prompt
    assert "do not treat completion of a technical degree as proof" in prompt


def test_prompt_separates_joining_intent_from_career_motivation():
    prompt = SYSTEM_PROMPT.lower()

    assert "it is not career" in prompt
    assert "do not reuse joining-intent evidence as career-motivation evidence" in prompt
