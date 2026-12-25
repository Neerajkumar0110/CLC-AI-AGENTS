import pytest
from pydantic import ValidationError

from app.schemas.lead import (
    CandidateGoals,
    EducationWork,
    LeadEvaluationRequest,
    MainGoal,
    InterestedProgram,
    JoiningTimeline,
)


def test_valid_candidate_goals():
    goals = CandidateGoals(
        main_goal=MainGoal.GET_JOB_IN_AI_DATA,
        interested_program=InterestedProgram.GENERATIVE_AI_LLMS,
        joining_timeline=JoiningTimeline.IMMEDIATELY,
    )

    assert goals.joining_timeline == "immediately"


def test_missing_required_goal_is_rejected():
    with pytest.raises(ValidationError):
        CandidateGoals(
            main_goal=MainGoal.GET_JOB_IN_AI_DATA,
            interested_program=InterestedProgram.DATA_SCIENCE_AI,
        )


def test_age_is_not_required():
    lead = LeadEvaluationRequest(
        candidate_goals={
            "main_goal": "learn_new_skill",
            "interested_program": "python_with_ai",
            "joining_timeline": "within_1_month",
        }
    )

    assert lead.candidate_goals.main_goal == "learn_new_skill"


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        CandidateGoals(
            main_goal="learn_new_skill",
            interested_program="python_with_ai",
            joining_timeline="immediately",
            unknown_field="invalid",
        )


def test_interested_program_is_single_value():
    with pytest.raises(ValidationError):
        CandidateGoals(
            main_goal="learn_new_skill",
            interested_program=[
                "python_with_ai",
                "data_analytics",
            ],
            joining_timeline="immediately",
        )


def test_only_one_education_work_branch_is_allowed():
    with pytest.raises(ValidationError):
        EducationWork(
            student_fresher={"stream": "technical"},
            working_professional={"work_category": "technical"},
        )


def test_one_education_work_branch_is_valid():
    education = EducationWork(
        homemaker_career_restart={
            "highest_qualification": "not_a_graduate",
            "career_break": "5_plus_years",
        }
    )

    assert education.homemaker_career_restart is not None


def test_empty_additional_question_is_allowed():
    lead = LeadEvaluationRequest(
        candidate_goals={
            "main_goal": "learn_new_skill",
            "interested_program": "python_with_ai",
            "joining_timeline": "just_exploring",
            "additional_question": "",
        }
    )

    assert lead.candidate_goals.additional_question == ""
