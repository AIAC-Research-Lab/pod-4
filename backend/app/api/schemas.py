"""API request and response envelopes reusing shared domain schemas."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas import (
    AgentName,
    AgentResult,
    AssessmentOutcome,
    AssessmentReport,
    Claim,
    ClaimStatus,
    Document,
    FinancialCalculationStatus,
)


class HealthResponse(BaseModel):
    """Service health and runtime mode status."""

    status: str = "ok"
    app_name: str
    environment: str
    mock_agents: bool
    supabase_enabled: bool


class ClaimCreateRequest(BaseModel):
    """Input payload for registering a new synthetic hospitalisation claim."""

    model_config = ConfigDict(str_strip_whitespace=True)

    claim_number: str = Field(..., min_length=1, max_length=100)
    policy_number: str = Field(..., min_length=1, max_length=100)
    patient_reference: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Synthetic or anonymized patient reference.",
    )
    hospital_name: str | None = Field(default=None, max_length=255)
    admission_date: date | None = None
    discharge_date: date | None = None
    claimed_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("claim_number", "policy_number", "patient_reference")
    @classmethod
    def validate_required_identifiers(cls, value: str, info: Any) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f"{info.field_name} must not be empty or whitespace.")
        return cleaned

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency must be a 3-letter ISO alphabetic code.")
        return cleaned

    @model_validator(mode="after")
    def validate_dates(self) -> "ClaimCreateRequest":
        if (
            self.admission_date is not None
            and self.discharge_date is not None
            and self.discharge_date < self.admission_date
        ):
            raise ValueError("discharge_date cannot be earlier than admission_date.")
        return self


class ClaimListResponse(BaseModel):
    """Paginated/listed collection of claims."""

    items: list[Claim]
    total: int


class DocumentUploadResponse(BaseModel):
    """Response returned after validating and staging an uploaded claim document."""

    document: Document
    storage_mode: str
    persistence_notice: str


class ClaimStatusResponse(BaseModel):
    """Current processing status and per-agent execution states for a claim."""

    claim_id: UUID
    claim_number: str
    claim_status: ClaimStatus
    assessment_outcome: AssessmentOutcome | None = None
    financial_calculation_status: FinancialCalculationStatus | None = None
    agent_statuses: dict[AgentName, AgentResult] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    report_available: bool = False


class AssessmentRunResponse(BaseModel):
    """Consolidated response returned after invoking the LangGraph assessment workflow."""

    claim: Claim
    report: AssessmentReport
    agent_statuses: dict[AgentName, AgentResult] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
