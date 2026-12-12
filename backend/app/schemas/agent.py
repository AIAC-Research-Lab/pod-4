"""Evidence, Finding, and standardized AgentResult schemas."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.enums import AgentExecutionStatus, AgentName, FindingSeverity


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_non_empty(value: str, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty or whitespace.")
    return stripped


class EvidenceReference(BaseModel):
    """Grounding pointer tying a finding to a specific source document and page."""

    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: UUID | None = None
    document_name: str = Field(..., min_length=1, max_length=255)
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=200)
    quote: str = Field(..., min_length=1)
    bounding_box: dict[str, float] | None = None

    @field_validator("document_name", "quote")
    @classmethod
    def validate_required_text(cls, value: str, info: Any) -> str:
        return _require_non_empty(value, info.field_name)


class Finding(BaseModel):
    """Standardized finding produced by any of the five MediClaim AI agents."""

    model_config = ConfigDict(str_strip_whitespace=True)

    finding_id: UUID = Field(default_factory=uuid4)
    agent_name: AgentName
    category: str = Field(..., min_length=1, max_length=120)
    description: str = Field(..., min_length=1)
    severity: FindingSeverity
    supporting_evidence: list[EvidenceReference] = Field(default_factory=list)
    source_document: str = Field(..., min_length=1, max_length=255)
    source_document_id: UUID | None = None
    page_reference: int | None = Field(default=None, ge=1)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    uncertainty_note: str | None = Field(default=None, max_length=1000)

    @field_validator("category", "description", "source_document")
    @classmethod
    def validate_required_text(cls, value: str, info: Any) -> str:
        return _require_non_empty(value, info.field_name)

    @field_validator("uncertainty_note")
    @classmethod
    def normalize_uncertainty_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def validate_grounding_and_uncertainty(self) -> "Finding":
        if not self.supporting_evidence:
            if self.uncertainty_note is None or len(self.uncertainty_note) < 10:
                raise ValueError(
                    "Finding without supporting_evidence must provide a clear "
                    "uncertainty_note (at least 10 characters) explaining why "
                    "evidence is unavailable."
                )
        return self


class AgentResult(BaseModel):
    """Uniform output envelope returned by every agent."""

    model_config = ConfigDict(str_strip_whitespace=True)

    agent_name: AgentName
    status: AgentExecutionStatus
    summary: str = Field(..., min_length=1)
    findings: list[Finding] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    executed_at: datetime = Field(default_factory=_utc_now)

    @field_validator("summary")
    @classmethod
    def validate_summary(cls, value: str) -> str:
        return _require_non_empty(value, "summary")

    @model_validator(mode="after")
    def validate_consistency(self) -> "AgentResult":
        for finding in self.findings:
            if finding.agent_name != self.agent_name:
                raise ValueError(
                    f"Finding agent_name '{finding.agent_name.value}' does not match "
                    f"AgentResult agent_name '{self.agent_name.value}'."
                )

        if self.status == AgentExecutionStatus.FAILED and not self.errors:
            raise ValueError(
                "AgentResult with status 'failed' must include at least one error."
            )

        if (
            self.status == AgentExecutionStatus.COMPLETED_WITH_WARNINGS
            and not self.warnings
        ):
            raise ValueError(
                "AgentResult with status 'completed_with_warnings' must include at least one warning."
            )

        return self
