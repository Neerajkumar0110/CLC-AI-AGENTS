
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LeadEvaluationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=0, le=100)
    label: Literal[
        "High Intent",
        "Interested",
        "Moderate Intent",
        "Low Intent",
    ]
