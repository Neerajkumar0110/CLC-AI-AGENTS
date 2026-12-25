import logging

from sqlalchemy.orm import Session

from app.ai.ai_evaluator import AIEvaluator
from app.ai.prompts import PROMPT_VERSION
from app.core.config import settings
from app.database.models import LeadEvaluation
from app.schemas.lead import LeadEvaluationRequest
from app.schemas.response import LeadEvaluationResponse
from app.scoring.calculator import calculate_score
from app.scoring.weights import RULESET_VERSION

logger = logging.getLogger("clc_lead_engine")


def build_evaluator_payload(
    lead: LeadEvaluationRequest,
) -> dict:
    """Return only approved, non-identifying evidence required for scoring."""
    data = lead.model_dump(
        mode="json",
        exclude_none=True,
    )

    raw_education_work = data.get("education_work") or {}
    education_work = {}

    # Explicit allowlists prevent personal identifiers, institution/company
    # names, salary, and unrelated operational fields reaching the LLM.
    student = raw_education_work.get("student_fresher")
    if student is not None:
        education_work["student_fresher"] = {
            key: student[key]
            for key in ("study_status", "stream", "course_degree", "passing_year")
            if key in student
        }

    professional = raw_education_work.get("working_professional")
    if professional is not None:
        education_work["working_professional"] = {
            key: professional[key]
            for key in ("highest_qualification", "work_category", "job_role", "experience")
            if key in professional
        }

    homemaker = raw_education_work.get("homemaker_career_restart")
    if homemaker is not None:
        education_work["homemaker_career_restart"] = {
            key: homemaker[key]
            for key in ("highest_qualification", "career_break")
            if key in homemaker
        }

    freelancer = raw_education_work.get("business_freelancer")
    if freelancer is not None:
        education_work["business_freelancer"] = {
            key: freelancer[key]
            for key in ("work_description", "highest_qualification")
            if key in freelancer
        }

    goals = data.get("candidate_goals") or {}
    scoring_goals = {
        key: goals[key]
        for key in (
            "main_goal",
            "interested_program",
            "joining_timeline",
            "additional_question",
        )
        if key in goals
    }

    return {
        "education_work": education_work,
        "candidate_goals": scoring_goals,
    }


def evaluate_lead(
    lead: LeadEvaluationRequest,
    evaluator: AIEvaluator,
    db: Session,
) -> LeadEvaluationResponse:
    # Persist the same minimized payload used by the evaluator. Do not retain
    # name, phone, email, location, salary, company, or institution identifiers.
    safe_input = build_evaluator_payload(lead)

    provider = evaluator.provider
    record = LeadEvaluation(
        original_input=safe_input,
        evaluation_status="processing",
        provider_name=getattr(provider, "provider_name", settings.LLM_PROVIDER),
        model_name=getattr(provider, "model", settings.LLM_MODEL) or None,
        prompt_version=PROMPT_VERSION,
        ruleset_version=RULESET_VERSION,
    )

    db.add(record)
    db.commit()
    db.refresh(record)
    record_id = record.id

    try:
        ai_result = evaluator.evaluate_candidate(safe_input)

        scoring_result = calculate_score(
            ai_result.model_dump(mode="json")
        )

        record.ai_evaluation = ai_result.model_dump(mode="json")
        record.final_score = scoring_result.score
        record.label = scoring_result.label
        record.coverage = scoring_result.coverage

        record.manual_review_required = (
            scoring_result.manual_review_required
            or ai_result.manual_review_recommended
        )

        record.evaluation_status = "completed"
        db.commit()

        return LeadEvaluationResponse(
            score=scoring_result.score,
            label=scoring_result.label,
        )

    except Exception:
        db.rollback()

        logger.exception(
            "Lead evaluation failed. Record ID: %s",
            record_id,
        )

        failed_record = db.get(LeadEvaluation, record_id)
        if failed_record is not None:
            failed_record.evaluation_status = "failed"
            db.commit()

        raise
