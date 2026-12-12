"""Repository abstraction and in-memory implementation for local execution."""

from datetime import datetime, timezone
from threading import RLock
from typing import Protocol
from uuid import UUID

from app.core.exceptions import (
    AssessmentConflictError,
    AssessmentReportNotFoundError,
    ClaimNotFoundError,
    DuplicateClaimError,
)
from app.schemas import AssessmentReport, Claim, ClaimState, ClaimStatus, Document


class ClaimRepository(Protocol):
    """Persistence contract compatible with in-memory and future Supabase adapters."""

    def create_claim(self, claim: Claim) -> Claim:
        ...

    def list_claims(self) -> list[Claim]:
        ...

    def get_claim(self, claim_id: UUID) -> Claim:
        ...

    def update_claim(self, claim: Claim) -> Claim:
        ...

    def acquire_processing_lock(self, claim_id: UUID) -> Claim:
        ...

    def add_document(self, document: Document) -> Document:
        ...

    def list_documents(self, claim_id: UUID) -> list[Document]:
        ...

    def save_assessment_state(self, claim_id: UUID, state: ClaimState) -> None:
        ...

    def get_assessment_state(self, claim_id: UUID) -> ClaimState | None:
        ...

    def get_assessment_report(self, claim_id: UUID) -> AssessmentReport:
        ...


class InMemoryClaimRepository:
    """Thread-safe in-memory repository used when Supabase is disabled."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._claims: dict[UUID, Claim] = {}
        self._claim_numbers: set[str] = set()
        self._documents: dict[UUID, list[Document]] = {}
        self._states: dict[UUID, ClaimState] = {}

    def create_claim(self, claim: Claim) -> Claim:
        with self._lock:
            if claim.claim_number in self._claim_numbers:
                raise DuplicateClaimError(claim.claim_number)
            stored = claim.model_copy(deep=True)
            self._claims[stored.claim_id] = stored
            self._claim_numbers.add(stored.claim_number)
            self._documents[stored.claim_id] = []
            return stored.model_copy(deep=True)

    def list_claims(self) -> list[Claim]:
        with self._lock:
            ordered = sorted(
                self._claims.values(),
                key=lambda item: item.created_at,
                reverse=True,
            )
            return [item.model_copy(deep=True) for item in ordered]

    def get_claim(self, claim_id: UUID) -> Claim:
        with self._lock:
            claim = self._claims.get(claim_id)
            if claim is None:
                raise ClaimNotFoundError(claim_id)
            return claim.model_copy(deep=True)

    def update_claim(self, claim: Claim) -> Claim:
        with self._lock:
            if claim.claim_id not in self._claims:
                raise ClaimNotFoundError(claim.claim_id)
            updated = claim.model_copy(
                update={"updated_at": datetime.now(timezone.utc)},
                deep=True,
            )
            self._claims[updated.claim_id] = updated
            return updated.model_copy(deep=True)

    def acquire_processing_lock(self, claim_id: UUID) -> Claim:
        """Atomically transition a claim to PROCESSING or raise AssessmentConflictError."""
        with self._lock:
            claim = self._claims.get(claim_id)
            if claim is None:
                raise ClaimNotFoundError(claim_id)
            if claim.status == ClaimStatus.PROCESSING:
                raise AssessmentConflictError(claim_id)
            locked = claim.model_copy(
                update={
                    "status": ClaimStatus.PROCESSING,
                    "updated_at": datetime.now(timezone.utc),
                },
                deep=True,
            )
            self._claims[claim_id] = locked
            return locked.model_copy(deep=True)

    def add_document(self, document: Document) -> Document:
        with self._lock:
            if document.claim_id not in self._claims:
                raise ClaimNotFoundError(document.claim_id)
            stored = document.model_copy(deep=True)
            self._documents.setdefault(document.claim_id, []).append(stored)
            return stored.model_copy(deep=True)

    def list_documents(self, claim_id: UUID) -> list[Document]:
        with self._lock:
            if claim_id not in self._claims:
                raise ClaimNotFoundError(claim_id)
            return [
                doc.model_copy(deep=True)
                for doc in self._documents.get(claim_id, [])
            ]

    def save_assessment_state(self, claim_id: UUID, state: ClaimState) -> None:
        with self._lock:
            if claim_id not in self._claims:
                raise ClaimNotFoundError(claim_id)
            self._states[claim_id] = state

    def get_assessment_state(self, claim_id: UUID) -> ClaimState | None:
        with self._lock:
            if claim_id not in self._claims:
                raise ClaimNotFoundError(claim_id)
            return self._states.get(claim_id)

    def get_assessment_report(self, claim_id: UUID) -> AssessmentReport:
        with self._lock:
            if claim_id not in self._claims:
                raise ClaimNotFoundError(claim_id)
            state = self._states.get(claim_id)
            report = state.get("assessment_report") if state else None
            if report is None:
                raise AssessmentReportNotFoundError(claim_id)
            return report.model_copy(deep=True)
