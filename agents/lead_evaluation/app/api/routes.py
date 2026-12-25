
import logging

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
)
from sqlalchemy.orm import Session

from app.ai.ai_evaluator import AIEvaluator
from app.database.session import get_db
from app.schemas.lead import LeadEvaluationRequest
from app.schemas.response import LeadEvaluationResponse
from app.scoring.calculator import NoEvaluableFactorsError
from app.services.lead_service import evaluate_lead

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1",
    tags=["Lead Evaluation"],
)


@router.post(
    "/evaluate",
    response_model=LeadEvaluationResponse,
)
def evaluate_candidate(
    lead: LeadEvaluationRequest,
    request: Request,
    db: Session = Depends(get_db),
):

    evaluator: AIEvaluator = request.app.state.ai_evaluator

    if evaluator.provider is None:
        raise HTTPException(
            status_code=503,
            detail="AI evaluation provider is not configured.",
        )

    try:
        return evaluate_lead(
            lead=lead,
            evaluator=evaluator,
            db=db,
        )

    except NoEvaluableFactorsError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except Exception:
        logger.exception("Lead evaluation API failed.")

        raise HTTPException(
            status_code=502,
            detail="Lead evaluation could not be completed.",
        ) from None
