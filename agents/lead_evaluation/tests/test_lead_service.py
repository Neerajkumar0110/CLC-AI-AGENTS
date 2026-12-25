from app.schemas.lead import LeadEvaluationRequest
from app.services.lead_service import build_evaluator_payload


def test_personal_information_salary_and_operational_fields_excluded():
    lead = LeadEvaluationRequest(
        personal_information={
            "full_name": "Test Candidate",
            "mobile": "9876543210",
            "email": "test@example.com",
            "city": "Agra",
            "gender": "Male",
        },
        education_work={
            "working_professional": {
                "work_category": "technical",
                "job_role": "Developer",
                "current_salary": "50000",
            }
        },
        candidate_goals={
            "main_goal": "get_job_in_ai_data",
            "interested_program": "generative_ai_llms",
            "joining_timeline": "immediately",
            "preferred_language": "Hindi",
            "best_time_to_call": "Evening",
            "contact_consent": True,
        },
    )

    payload = build_evaluator_payload(lead)

    assert "personal_information" not in payload

    professional = payload["education_work"]["working_professional"]
    assert "current_salary" not in professional
    assert professional["job_role"] == "Developer"

    goals = payload["candidate_goals"]
    assert "preferred_language" not in goals
    assert "best_time_to_call" not in goals
    assert "contact_consent" not in goals


def test_candidate_goal_scoring_data_is_preserved():
    lead = LeadEvaluationRequest(
        candidate_goals={
            "main_goal": "learn_new_skill",
            "interested_program": "python_with_ai",
            "joining_timeline": "within_1_month",
            "additional_question": "Please explain the course.",
        }
    )

    payload = build_evaluator_payload(lead)

    assert payload["candidate_goals"]["main_goal"] == "learn_new_skill"
    assert payload["candidate_goals"]["interested_program"] == "python_with_ai"
    assert payload["candidate_goals"]["joining_timeline"] == "within_1_month"
    assert payload["candidate_goals"]["additional_question"] == (
        "Please explain the course."
    )


def test_excluded_personal_and_financial_fields_do_not_change_evaluator_payload():
    base = {
        "candidate_goals": {
            "main_goal": "get_job_in_ai_data",
            "interested_program": "generative_ai_llms",
            "joining_timeline": "immediately",
            "additional_question": "I want to join the upcoming batch.",
        }
    }
    first = LeadEvaluationRequest(
        **base,
        personal_information={
            "full_name": "Candidate A",
            "mobile": "9876543210",
            "city": "Agra",
            "gender": "Male",
        },
        education_work={
            "working_professional": {
                "work_category": "technical",
                "job_role": "Developer",
                "current_salary": "25000",
            }
        },
    )
    second = LeadEvaluationRequest(
        **base,
        personal_information={
            "full_name": "Candidate B",
            "mobile": "9123456780",
            "city": "Delhi",
            "gender": "Female",
        },
        education_work={
            "working_professional": {
                "work_category": "technical",
                "job_role": "Developer",
                "current_salary": "250000",
            }
        },
    )

    assert build_evaluator_payload(first) == build_evaluator_payload(second)


def test_non_technical_and_class_12_candidates_are_not_rejected_by_input_schema():
    lead = LeadEvaluationRequest(
        education_work={
            "student_fresher": {
                "study_status": "graduated",
                "stream": "non_technical",
                "course_degree": "Class 12",
            }
        },
        candidate_goals={
            "main_goal": "get_job_in_ai_data",
            "interested_program": "generative_ai_llms",
            "joining_timeline": "within_1_month",
        },
    )

    payload = build_evaluator_payload(lead)

    assert payload["education_work"]["student_fresher"]["stream"] == "non_technical"
    assert payload["education_work"]["student_fresher"]["course_degree"] == "Class 12"


def test_company_college_and_business_names_are_excluded_from_evaluator_payload():
    lead = LeadEvaluationRequest(
        education_work={
            "student_fresher": {
                "study_status": "graduated",
                "stream": "technical",
                "course_degree": "BSc",
                "passing_year": "2016",
                "college_university": "Private College Name",
            }
        },
        candidate_goals={
            "main_goal": "get_job_in_ai_data",
            "interested_program": "data_science_ai",
            "joining_timeline": "within_1_month",
        },
    )

    payload = build_evaluator_payload(lead)
    student = payload["education_work"]["student_fresher"]

    assert "college_university" not in student
    assert "Private College Name" not in str(payload)
