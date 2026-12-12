"""Final structured AssessmentReport schema for human review."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.schemas.agent import AgentResult, Finding
from app.schemas.enums import (
    AgentName,
    AssessmentOutcome,
    FinancialCalculationStatus,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AssessmentReport(BaseModel):
    """Consolidated advisory assessment report produced for human reviewers.

    Guardrail: `requires_human_review` is locked to True and `advisory_status`
    cannot represent an autonomous approval or rejection.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    report_id: UUID = Field(default_factory=uuid4)
    claim_id: UUID
    claim_number: str = Field(..., min_length=1, max_length=100)
    requires_human_review: Literal[True] = True
    advisory_status: Literal["pending_human_review"] = "pending_human_review"
    assessment_outcome: AssessmentOutcome = AssessmentOutcome.COMPLETED
    financial_calculation_status: FinancialCalculationStatus = (
        FinancialCalculationStatus.NOT_CALCULATED
    )
    executive_summary: str = Field(..., min_length=1)
    agent_results: dict[AgentName, AgentResult] = Field(default_factory=dict)
    findings: list[Finding] = Field(default_factory=list)
    claimed_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    provisional_eligible_amount: Decimal | None = Field(
        default=None, ge=Decimal("0")
    )
    currency: str = Field(default="INR", min_length=3, max_length=3)
    expense_breakdown: dict[str, Any] = Field(default_factory=dict)
    unresolved_items: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=_utc_now)

    @field_validator("claim_number", "executive_summary")
    @classmethod
    def validate_required_text(cls, value: str, info: Any) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError(f"{info.field_name} must not be empty or whitespace.")
        return stripped

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency must be a 3-letter ISO alphabetic code.")
        return cleaned

    @field_serializer("claimed_amount", "provisional_eligible_amount", when_used="json")
    def serialize_monetary_amounts(self, value: Decimal | None) -> str | None:
        if value is None:
            return None
        return str(value)

    @model_validator(mode="after")
    def validate_report_consistency(self) -> "AssessmentReport":
        for agent_key, result in self.agent_results.items():
            if agent_key != result.agent_name:
                raise ValueError(
                    f"agent_results key '{agent_key.value}' does not match "
                    f"AgentResult.agent_name '{result.agent_name.value}'."
                )

        if (
            self.financial_calculation_status == FinancialCalculationStatus.CALCULATED
            and self.provisional_eligible_amount is None
        ):
            raise ValueError(
                "provisional_eligible_amount must be provided when "
                "financial_calculation_status is 'calculated'."
            )

        if (
            self.financial_calculation_status != FinancialCalculationStatus.CALCULATED
            and self.provisional_eligible_amount is not None
        ):
            raise ValueError(
                "provisional_eligible_amount must be None unless "
                "financial_calculation_status is 'calculated'."
            )

        return self
