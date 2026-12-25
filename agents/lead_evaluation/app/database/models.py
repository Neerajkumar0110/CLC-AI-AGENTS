from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Integer,
    JSON,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class LeadEvaluation(Base):
    __tablename__ = "lead_evaluations"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )

    original_input: Mapped[dict] = mapped_column(JSON)

    ai_evaluation: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    final_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    label: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    coverage: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    manual_review_required: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    evaluation_status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        nullable=False,
    )

    provider_name: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    model_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    prompt_version: Mapped[str] = mapped_column(
        String(30),
        default="1.0",
    )

    ruleset_version: Mapped[str] = mapped_column(
        String(30),
        default="1.0",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
