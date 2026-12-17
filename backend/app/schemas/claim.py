"""Claim and Document shared Pydantic models."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.schemas.enums import ClaimStatus, DocumentType


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_non_empty(value: str, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty or whitespace.")
    return stripped


class Claim(BaseModel):
    """Core hospitalisation claim metadata shared across API and agents."""

    model_config = ConfigDict(str_strip_whitespace=True)

    claim_id: UUID = Field(default_factory=uuid4)
    claim_number: str = Field(..., min_length=1, max_length=100)
    policy_number: str = Field(..., min_length=1, max_length=100)
    patient_reference: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Synthetic or anonymized patient identifier.",
    )
    hospital_name: str | None = Field(default=None, max_length=255)
    admission_date: date | None = None
    discharge_date: date | None = None
    claimed_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    status: ClaimStatus = Field(default=ClaimStatus.SUBMITTED)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)

    @field_validator("claim_number", "policy_number", "patient_reference")
    @classmethod
    def validate_required_identifiers(cls, value: str, info: Any) -> str:
        return _require_non_empty(value, info.field_name)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        cleaned = _require_non_empty(value, "currency").upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency must be a 3-letter ISO alphabetic code.")
        return cleaned

    @field_serializer("claimed_amount", when_used="json")
    def serialize_claimed_amount(self, value: Decimal) -> str:
        return str(value)

    @model_validator(mode="after")
    def validate_stay_dates(self) -> "Claim":
        if (
            self.admission_date is not None
            and self.discharge_date is not None
            and self.discharge_date < self.admission_date
        ):
            raise ValueError("discharge_date cannot be earlier than admission_date.")
        return self


class Document(BaseModel):
    """Reference to an uploaded claim or policy document."""

    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: UUID = Field(default_factory=uuid4)
    claim_id: UUID
    document_type: DocumentType
    file_name: str = Field(..., min_length=1, max_length=255)
    storage_bucket: str = Field(default="claim-documents", min_length=1, max_length=100)
    storage_path: str = Field(..., min_length=1, max_length=500)
    mime_type: str = Field(default="application/pdf", min_length=1, max_length=120)
    file_hash: str | None = Field(default=None, min_length=1, max_length=128)
    size_bytes: int | None = Field(default=None, ge=0)
    page_count: int | None = Field(default=None, ge=1)
    ocr_applied: bool = False
    extracted_payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utc_now)

    @field_validator("file_name", "storage_bucket", "storage_path", "mime_type")
    @classmethod
    def validate_non_empty_fields(cls, value: str, info: Any) -> str:
        return _require_non_empty(value, info.field_name)
