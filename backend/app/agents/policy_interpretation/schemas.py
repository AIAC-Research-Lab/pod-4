"""Pydantic schemas for Policy Interpretation chunks, rules, and state payload."""

from decimal import Decimal
from enum import Enum
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.schemas.agent import EvidenceReference


def _require_non_empty(value: str, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty or whitespace.")
    return stripped


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _normalize_optional_currency(value: str | None) -> str | None:
    cleaned = _normalize_optional_text(value)
    if cleaned is None:
        return None
    upper = cleaned.upper()
    if len(upper) != 3 or not upper.isalpha():
        raise ValueError("currency must be a 3-letter ISO alphabetic code.")
    return upper


def _serialize_optional_decimal(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value)


class PolicyRuleCategory(str, Enum):
    """Canonical policy rule categories used for retrieval and interpretation."""

    COVERAGE = "coverage"
    WAITING_PERIOD = "waiting_period"
    EXCLUSION = "exclusion"
    ROOM_RENT_LIMIT = "room_rent_limit"
    COPAYMENT = "copayment"
    DEDUCTIBLE = "deductible"
    SUB_LIMIT = "sub_limit"
    GENERAL = "general"


class InterpretationStatus(str, Enum):
    """Execution outcome of policy document interpretation."""

    INTERPRETED = "interpreted"
    PARTIAL = "partial"
    MISSING_POLICY = "missing_policy"
    UNREADABLE_POLICY = "unreadable_policy"
    NO_RULES_FOUND = "no_rules_found"


class RuleConfidenceSource(str, Enum):
    """Indicates how a structured policy rule was derived."""

    DETERMINISTIC = "deterministic"
    LLM_ASSISTED = "llm_assisted"
    HYBRID = "hybrid"


class PolicySectionChunk(BaseModel):
    """Page- and section-indexed chunk of policy wording ready for retrieval."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    chunk_id: str = Field(..., min_length=1, max_length=120)
    document_id: UUID | None = None
    document_name: str = Field(..., min_length=1, max_length=255)
    page_number: int | None = Field(default=None, ge=1)
    section_title: str | None = Field(default=None, max_length=200)
    clause_type_hint: str | None = Field(default=None, max_length=80)
    text: str = Field(..., min_length=1)
    numeric_mentions: list[str] = Field(default_factory=list)
    evidence: EvidenceReference | None = None
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("chunk_id", "document_name", "text")
    @classmethod
    def validate_required_text(cls, value: str, info: Any) -> str:
        return _require_non_empty(value, info.field_name)

    @field_validator("section_title", "clause_type_hint")
    @classmethod
    def normalize_optional_fields(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class RetrievedClause(BaseModel):
    """Candidate policy chunk matched to a target rule category."""

    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    chunk: PolicySectionChunk
    category: PolicyRuleCategory
    matched_keywords: list[str] = Field(default_factory=list)
    relevance_score: float = Field(default=0.0, ge=0.0)


class _PolicyRuleBase(BaseModel):
    """Shared evidence-grounding contract for all structured policy rules."""

    model_config = ConfigDict(str_strip_whitespace=True)

    rule_id: str = Field(..., min_length=1, max_length=120)
    title: str = Field(..., min_length=1, max_length=200)
    clause_text: str = Field(..., min_length=1)
    evidence: list[EvidenceReference] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    uncertainty_note: str | None = Field(default=None, max_length=1000)
    applicability_notes: str | None = Field(default=None, max_length=1000)
    source_method: RuleConfidenceSource = RuleConfidenceSource.DETERMINISTIC

    @field_validator("rule_id", "title", "clause_text")
    @classmethod
    def validate_required_text(cls, value: str, info: Any) -> str:
        return _require_non_empty(value, info.field_name)

    @field_validator("uncertainty_note", "applicability_notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)

    @model_validator(mode="after")
    def validate_evidence_grounding(self) -> "_PolicyRuleBase":
        if not self.evidence:
            if self.uncertainty_note is None or len(self.uncertainty_note) < 10:
                raise ValueError(
                    "Policy rule without evidence must include an uncertainty_note "
                    "of at least 10 characters."
                )
        return self


class CoverageRule(_PolicyRuleBase):
    """Structured policy coverage condition or sum-insured rule."""

    category: Literal[PolicyRuleCategory.COVERAGE] = PolicyRuleCategory.COVERAGE
    covered: bool = True
    conditions: list[str] = Field(default_factory=list)
    sum_insured: Decimal | None = Field(default=None, ge=Decimal("0"))
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        return _normalize_optional_currency(value)

    @field_serializer("sum_insured", when_used="json")
    def serialize_sum_insured(self, value: Decimal | None) -> str | None:
        return _serialize_optional_decimal(value)


class WaitingPeriodRule(_PolicyRuleBase):
    """Structured waiting period clause (initial, PED, or specific ailment)."""

    category: Literal[PolicyRuleCategory.WAITING_PERIOD] = (
        PolicyRuleCategory.WAITING_PERIOD
    )
    waiting_type: str = Field(default="general", min_length=1, max_length=80)
    duration_value: int | None = Field(default=None, ge=0)
    duration_unit: Literal["days", "months", "years"] | None = None
    applies_to_conditions: list[str] = Field(default_factory=list)

    @field_validator("waiting_type")
    @classmethod
    def validate_waiting_type(cls, value: str) -> str:
        return _require_non_empty(value, "waiting_type")

    @model_validator(mode="after")
    def validate_duration_pair(self) -> "WaitingPeriodRule":
        if self.duration_value is not None and self.duration_unit is None:
            raise ValueError(
                "duration_unit is required when duration_value is specified."
            )
        return self


class ExclusionRule(_PolicyRuleBase):
    """Structured policy exclusion or non-payable item rule."""

    category: Literal[PolicyRuleCategory.EXCLUSION] = PolicyRuleCategory.EXCLUSION
    excluded_items_or_conditions: list[str] = Field(default_factory=list)
    is_permanent_exclusion: bool = True


class RoomRentRule(_PolicyRuleBase):
    """Structured room rent and ICU capping rule."""

    category: Literal[PolicyRuleCategory.ROOM_RENT_LIMIT] = (
        PolicyRuleCategory.ROOM_RENT_LIMIT
    )
    room_category: str = Field(default="standard", min_length=1, max_length=80)
    daily_limit_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    daily_limit_percent_of_sum_insured: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("100")
    )
    icu_daily_limit_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    icu_limit_percent_of_sum_insured: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("100")
    )
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    proportionate_deduction_applicable: bool | None = None

    @field_validator("room_category")
    @classmethod
    def validate_room_category(cls, value: str) -> str:
        return _require_non_empty(value, "room_category")

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        return _normalize_optional_currency(value)

    @field_serializer(
        "daily_limit_amount",
        "daily_limit_percent_of_sum_insured",
        "icu_daily_limit_amount",
        "icu_limit_percent_of_sum_insured",
        when_used="json",
    )
    def serialize_limits(self, value: Decimal | None) -> str | None:
        return _serialize_optional_decimal(value)


class CopaymentRule(_PolicyRuleBase):
    """Structured co-payment percentage rule."""

    category: Literal[PolicyRuleCategory.COPAYMENT] = PolicyRuleCategory.COPAYMENT
    percentage: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("100")
    )
    applies_to: str = Field(
        default="all_admissible_expenses", min_length=1, max_length=120
    )
    age_threshold: int | None = Field(default=None, ge=0, le=120)

    @field_validator("applies_to")
    @classmethod
    def validate_applies_to(cls, value: str) -> str:
        return _require_non_empty(value, "applies_to")

    @field_serializer("percentage", when_used="json")
    def serialize_percentage(self, value: Decimal | None) -> str | None:
        return _serialize_optional_decimal(value)


class DeductibleRule(_PolicyRuleBase):
    """Structured deductible / excess clause rule."""

    category: Literal[PolicyRuleCategory.DEDUCTIBLE] = PolicyRuleCategory.DEDUCTIBLE
    amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    deductible_type: Literal["per_claim", "annual_aggregate", "unspecified"] = (
        "unspecified"
    )

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        return _normalize_optional_currency(value)

    @field_serializer("amount", when_used="json")
    def serialize_amount(self, value: Decimal | None) -> str | None:
        return _serialize_optional_decimal(value)


class SubLimitRule(_PolicyRuleBase):
    """Structured disease or procedure sub-limit rule."""

    category: Literal[PolicyRuleCategory.SUB_LIMIT] = PolicyRuleCategory.SUB_LIMIT
    item_or_procedure: str = Field(..., min_length=1, max_length=200)
    max_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    max_percentage_of_sum_insured: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("100")
    )
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    limit_basis: Literal[
        "per_claim", "per_policy_year", "per_day", "unspecified"
    ] = "unspecified"

    @field_validator("item_or_procedure")
    @classmethod
    def validate_item_or_procedure(cls, value: str) -> str:
        return _require_non_empty(value, "item_or_procedure")

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        return _normalize_optional_currency(value)

    @field_serializer(
        "max_amount", "max_percentage_of_sum_insured", when_used="json"
    )
    def serialize_sub_limits(self, value: Decimal | None) -> str | None:
        return _serialize_optional_decimal(value)


class PolicyInterpretationPayload(BaseModel):
    """Machine-readable ClaimState['policy_interpretation'] payload."""

    model_config = ConfigDict(str_strip_whitespace=True)

    policy_number: str = Field(..., min_length=1, max_length=100)
    interpretation_status: InterpretationStatus
    coverage_rules_interpreted: bool = False
    source_policy_document_ids: list[UUID] = Field(default_factory=list)
    source_policy_document_names: list[str] = Field(default_factory=list)
    total_chunks_examined: int = Field(default=0, ge=0)
    coverage_rules: list[CoverageRule] = Field(default_factory=list)
    waiting_periods: list[WaitingPeriodRule] = Field(default_factory=list)
    exclusions: list[ExclusionRule] = Field(default_factory=list)
    room_rent_limits: list[RoomRentRule] = Field(default_factory=list)
    copayments: list[CopaymentRule] = Field(default_factory=list)
    deductibles: list[DeductibleRule] = Field(default_factory=list)
    sub_limits: list[SubLimitRule] = Field(default_factory=list)
    missing_or_ambiguous_clauses: list[str] = Field(default_factory=list)
    unresolved_items: list[str] = Field(default_factory=list)
    llm_assisted: bool = False

    @field_validator("policy_number")
    @classmethod
    def validate_policy_number(cls, value: str) -> str:
        return _require_non_empty(value, "policy_number")

    def to_state_dict(self) -> dict[str, Any]:
        """Serialize cleanly (Decimal as str, UUID/Enum as JSON primitives) for ClaimState."""
        return self.model_dump(mode="json")
