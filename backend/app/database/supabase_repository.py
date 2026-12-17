"""Supabase PostgreSQL ClaimRepository implementation and backend factories."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import logging
from typing import Any
from uuid import UUID

from app.core.config import Settings
from app.core.exceptions import (
    AssessmentConflictError,
    AssessmentReportNotFoundError,
    ClaimNotFoundError,
    DuplicateClaimError,
    MediClaimError,
)
from app.database.repository import ClaimRepository, InMemoryClaimRepository
from app.database.storage import (
    DocumentStorageBackend,
    LocalTemporaryStorage,
    SupabaseDocumentStorage,
)
from app.schemas import (
    AGENT_STATE_DATA_KEYS,
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    AssessmentReport,
    Claim,
    ClaimState,
    ClaimStatus,
    Document,
    DocumentType,
    EvidenceReference,
    Finding,
    FindingSeverity,
    create_initial_claim_state,
)

logger = logging.getLogger(__name__)


def create_supabase_client(settings: Settings) -> Any:
    """Create a configured Supabase client from environment settings.

    Requires the server-side service role key for privileged backend operations
    and never falls back to the anonymous key or logs credentials.
    """
    supabase_url = settings.supabase_url.strip()
    supabase_key = settings.supabase_service_role_key.strip()
    if not supabase_url or not supabase_key:
        raise MediClaimError(
            "Supabase is enabled but SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is missing.",
            status_code=503,
            error_code="supabase_not_configured",
        )

    from supabase import create_client

    return create_client(supabase_url, supabase_key)


def _is_unique_violation(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if str(code) == "23505":
        return True
    text = str(exc).lower()
    return "23505" in text or "duplicate key" in text or "unique constraint" in text


def _serialize_date(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _row_to_claim(row: dict[str, Any]) -> Claim:
    return Claim.model_validate(
        {
            "claim_id": row["id"],
            "claim_number": row["claim_number"],
            "policy_number": row["policy_number"],
            "patient_reference": row["patient_reference"],
            "hospital_name": row.get("hospital_name"),
            "admission_date": row.get("admission_date"),
            "discharge_date": row.get("discharge_date"),
            "claimed_amount": row.get("claimed_amount", "0.00"),
            "currency": row.get("currency", "INR"),
            "status": row.get("status", ClaimStatus.SUBMITTED.value),
            "metadata": row.get("metadata") or {},
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
    )


def _row_to_document(row: dict[str, Any]) -> Document:
    extracted = dict(row.get("extracted_payload") or {})
    file_hash = row.get("file_hash") or extracted.get("file_hash")
    size_bytes = row.get("size_bytes")
    if size_bytes is None and isinstance(extracted.get("size_bytes"), int):
        size_bytes = extracted.get("size_bytes")
    if file_hash and "file_hash" not in extracted:
        extracted["file_hash"] = file_hash
    if size_bytes is not None and "size_bytes" not in extracted:
        extracted["size_bytes"] = size_bytes

    return Document.model_validate(
        {
            "document_id": row["id"],
            "claim_id": row["claim_id"],
            "document_type": DocumentType(row["document_type"]),
            "file_name": row["file_name"],
            "storage_bucket": row.get("storage_bucket", "claim-documents"),
            "storage_path": row["storage_path"],
            "mime_type": row.get("mime_type", "application/pdf"),
            "file_hash": str(file_hash) if file_hash else None,
            "size_bytes": int(size_bytes) if isinstance(size_bytes, int) else None,
            "page_count": row.get("page_count"),
            "ocr_applied": bool(row.get("ocr_applied", False)),
            "extracted_payload": extracted,
            "created_at": row["created_at"],
        }
    )


def _row_to_finding(row: dict[str, Any]) -> Finding:
    raw_evidence = row.get("supporting_evidence") or []
    evidence = [EvidenceReference.model_validate(item) for item in raw_evidence]
    confidence_val = row.get("confidence")
    return Finding(
        finding_id=row["id"],
        agent_name=AgentName(row["agent_name"]),
        category=row["category"],
        description=row["description"],
        severity=FindingSeverity(row["severity"]),
        supporting_evidence=evidence,
        source_document=row["source_document_name"],
        source_document_id=row.get("source_document_id"),
        page_reference=row.get("page_reference"),
        confidence=float(confidence_val) if confidence_val is not None else None,
        uncertainty_note=row.get("uncertainty_note"),
    )


class SupabaseClaimRepository:
    """PostgreSQL-backed ClaimRepository using the official Supabase Python client."""

    def __init__(self, settings: Settings, *, client: Any | None = None) -> None:
        self._settings = settings
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = create_supabase_client(self._settings)
        return self._client

    def create_claim(self, claim: Claim) -> Claim:
        payload = {
            "id": str(claim.claim_id),
            "claim_number": claim.claim_number,
            "policy_number": claim.policy_number,
            "patient_reference": claim.patient_reference,
            "hospital_name": claim.hospital_name,
            "admission_date": _serialize_date(claim.admission_date),
            "discharge_date": _serialize_date(claim.discharge_date),
            "claimed_amount": str(claim.claimed_amount),
            "currency": claim.currency,
            "status": claim.status.value,
            "metadata": claim.metadata,
            "created_at": claim.created_at.isoformat(),
            "updated_at": claim.updated_at.isoformat(),
        }
        client = self._get_client()
        try:
            response = client.table("claims").insert(payload).execute()
        except MediClaimError:
            raise
        except Exception as exc:
            if _is_unique_violation(exc):
                raise DuplicateClaimError(claim.claim_number) from exc
            raise MediClaimError(
                f"Failed to create claim in Supabase: {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc

        rows = response.data or []
        if not rows:
            return claim.model_copy(deep=True)
        return _row_to_claim(rows[0])

    def list_claims(self) -> list[Claim]:
        client = self._get_client()
        try:
            response = (
                client.table("claims")
                .select("*")
                .order("created_at", desc=True)
                .execute()
            )
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to list claims from Supabase: {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc
        return [_row_to_claim(row) for row in (response.data or [])]

    def get_claim(self, claim_id: UUID) -> Claim:
        client = self._get_client()
        try:
            response = (
                client.table("claims")
                .select("*")
                .eq("id", str(claim_id))
                .execute()
            )
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to retrieve claim '{claim_id}' from Supabase: {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc

        rows = response.data or []
        if not rows:
            raise ClaimNotFoundError(claim_id)
        return _row_to_claim(rows[0])

    def update_claim(self, claim: Claim) -> Claim:
        now_iso = datetime.now(timezone.utc).isoformat()
        payload = {
            "policy_number": claim.policy_number,
            "patient_reference": claim.patient_reference,
            "hospital_name": claim.hospital_name,
            "admission_date": _serialize_date(claim.admission_date),
            "discharge_date": _serialize_date(claim.discharge_date),
            "claimed_amount": str(claim.claimed_amount),
            "currency": claim.currency,
            "status": claim.status.value,
            "metadata": claim.metadata,
            "updated_at": now_iso,
        }
        client = self._get_client()
        try:
            response = (
                client.table("claims")
                .update(payload)
                .eq("id", str(claim.claim_id))
                .execute()
            )
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to update claim '{claim.claim_id}' in Supabase: {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc

        rows = response.data or []
        if not rows:
            raise ClaimNotFoundError(claim.claim_id)
        return _row_to_claim(rows[0])

    def acquire_processing_lock(self, claim_id: UUID) -> Claim:
        """Atomically transition a non-processing claim to PROCESSING."""
        now_iso = datetime.now(timezone.utc).isoformat()
        client = self._get_client()
        try:
            response = (
                client.table("claims")
                .update(
                    {
                        "status": ClaimStatus.PROCESSING.value,
                        "updated_at": now_iso,
                    }
                )
                .eq("id", str(claim_id))
                .neq("status", ClaimStatus.PROCESSING.value)
                .execute()
            )
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to lock claim '{claim_id}' for processing: {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc

        rows = response.data or []
        if rows:
            return _row_to_claim(rows[0])

        # Distinguishes missing claim (404) from active processing lock (409)
        self.get_claim(claim_id)
        raise AssessmentConflictError(claim_id)

    def add_document(self, document: Document) -> Document:
        self.get_claim(document.claim_id)
        extracted = dict(document.extracted_payload)
        raw_hash = document.file_hash or extracted.get("file_hash")
        raw_size = (
            document.size_bytes
            if document.size_bytes is not None
            else extracted.get("size_bytes")
        )
        if raw_hash and "file_hash" not in extracted:
            extracted["file_hash"] = str(raw_hash)
        if isinstance(raw_size, int) and "size_bytes" not in extracted:
            extracted["size_bytes"] = raw_size

        payload: dict[str, Any] = {
            "id": str(document.document_id),
            "claim_id": str(document.claim_id),
            "document_type": document.document_type.value,
            "file_name": document.file_name,
            "storage_bucket": document.storage_bucket,
            "storage_path": document.storage_path,
            "mime_type": document.mime_type,
            "file_hash": str(raw_hash) if raw_hash else None,
            "size_bytes": int(raw_size) if isinstance(raw_size, int) else None,
            "page_count": document.page_count,
            "ocr_applied": document.ocr_applied,
            "extracted_payload": extracted,
            "created_at": document.created_at.isoformat(),
        }
        client = self._get_client()
        try:
            response = client.table("documents").insert(payload).execute()
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to register document in Supabase: {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc

        rows = response.data or []
        if not rows:
            return document.model_copy(deep=True)
        return _row_to_document(rows[0])

    def list_documents(self, claim_id: UUID) -> list[Document]:
        self.get_claim(claim_id)
        client = self._get_client()
        try:
            response = (
                client.table("documents")
                .select("*")
                .eq("claim_id", str(claim_id))
                .order("created_at", desc=False)
                .execute()
            )
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to list documents for claim '{claim_id}' from Supabase: {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc
        return [_row_to_document(row) for row in (response.data or [])]

    def save_assessment_state(self, claim_id: UUID, state: ClaimState) -> None:
        self.get_claim(claim_id)
        client = self._get_client()
        agent_statuses = state.get("agent_statuses", {})

        try:
            for agent_name, agent_result in agent_statuses.items():
                run_row = {
                    "claim_id": str(claim_id),
                    "agent_name": agent_name.value,
                    "status": agent_result.status.value,
                    "summary": agent_result.summary,
                    "confidence": agent_result.confidence,
                    "output_payload": agent_result.data,
                    "errors": agent_result.errors,
                    "warnings": agent_result.warnings,
                    "completed_at": agent_result.executed_at.isoformat(),
                }
                run_resp = client.table("agent_runs").insert(run_row).execute()
                inserted_runs = run_resp.data or []
                agent_run_id = inserted_runs[0]["id"] if inserted_runs else None

                if agent_result.findings:
                    finding_rows = [
                        {
                            "id": str(finding.finding_id),
                            "claim_id": str(claim_id),
                            "agent_run_id": agent_run_id,
                            "agent_name": finding.agent_name.value,
                            "category": finding.category,
                            "description": finding.description,
                            "severity": finding.severity.value,
                            "confidence": finding.confidence,
                            "uncertainty_note": finding.uncertainty_note,
                            "source_document_id": (
                                str(finding.source_document_id)
                                if finding.source_document_id is not None
                                else None
                            ),
                            "source_document_name": finding.source_document,
                            "page_reference": finding.page_reference,
                            "supporting_evidence": [
                                ev.model_dump(mode="json")
                                for ev in finding.supporting_evidence
                            ],
                        }
                        for finding in agent_result.findings
                    ]
                    client.table("findings").insert(finding_rows).execute()

            report = state.get("assessment_report")
            if report is not None:
                state_snapshot = {
                    data_key: state.get(data_key, {})
                    for data_key in AGENT_STATE_DATA_KEYS.values()
                }
                state_snapshot["warnings"] = list(state.get("warnings", []))
                state_snapshot["errors"] = list(state.get("errors", []))

                report_row = {
                    "report_id": str(report.report_id),
                    "claim_id": str(claim_id),
                    "claim_number": report.claim_number,
                    "requires_human_review": report.requires_human_review,
                    "advisory_status": report.advisory_status,
                    "assessment_outcome": report.assessment_outcome.value,
                    "financial_calculation_status": report.financial_calculation_status.value,
                    "claimed_amount": str(report.claimed_amount),
                    "provisional_eligible_amount": (
                        str(report.provisional_eligible_amount)
                        if report.provisional_eligible_amount is not None
                        else None
                    ),
                    "currency": report.currency,
                    "executive_summary": report.executive_summary,
                    "expense_breakdown": report.expense_breakdown,
                    "unresolved_items": report.unresolved_items,
                    "warnings": report.warnings,
                    "errors": report.errors,
                    "report_payload": report.model_dump(mode="json"),
                    "state_payload": state_snapshot,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                client.table("assessment_reports").upsert(
                    report_row, on_conflict="claim_id"
                ).execute()
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to persist assessment state for claim '{claim_id}': {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc

    def get_assessment_state(self, claim_id: UUID) -> ClaimState | None:
        claim = self.get_claim(claim_id)
        documents = self.list_documents(claim_id)
        client = self._get_client()

        try:
            report_resp = (
                client.table("assessment_reports")
                .select("*")
                .eq("claim_id", str(claim_id))
                .execute()
            )
            runs_resp = (
                client.table("agent_runs")
                .select("*")
                .eq("claim_id", str(claim_id))
                .order("created_at", desc=True)
                .execute()
            )
        except Exception as exc:
            raise MediClaimError(
                f"Failed to fetch assessment state for claim '{claim_id}': {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc

        report_rows = report_resp.data or []
        run_rows = runs_resp.data or []
        if not report_rows and not run_rows:
            return None

        state = create_initial_claim_state(claim=claim, documents=documents)

        if report_rows:
            report_row = report_rows[0]
            report = self._hydrate_report(report_row)
            state["assessment_report"] = report
            state["agent_statuses"] = dict(report.agent_results)

            snapshot = report_row.get("state_payload") or {}
            for data_key in AGENT_STATE_DATA_KEYS.values():
                if isinstance(snapshot.get(data_key), dict):
                    state[data_key] = dict(snapshot[data_key])  # type: ignore[literal-required]
            state["warnings"] = list(snapshot.get("warnings") or report.warnings)
            state["errors"] = list(snapshot.get("errors") or report.errors)
            return state

        # Fallback reconstruction when agent_runs exist before report aggregation
        try:
            findings_resp = (
                client.table("findings")
                .select("*")
                .eq("claim_id", str(claim_id))
                .execute()
            )
        except Exception as exc:
            raise MediClaimError(
                f"Failed to fetch findings for claim '{claim_id}': {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc
        findings_by_run: dict[str, list[Finding]] = {}
        for f_row in findings_resp.data or []:
            run_id = str(f_row.get("agent_run_id") or "")
            findings_by_run.setdefault(run_id, []).append(_row_to_finding(f_row))

        latest_statuses: dict[AgentName, AgentResult] = {}
        for r_row in run_rows:
            agent_name = AgentName(r_row["agent_name"])
            if agent_name in latest_statuses:
                continue
            run_id = str(r_row["id"])
            conf = r_row.get("confidence")
            result = AgentResult(
                agent_name=agent_name,
                status=AgentExecutionStatus(r_row["status"]),
                summary=r_row.get("summary") or f"{agent_name.value} run recorded.",
                findings=findings_by_run.get(run_id, []),
                data=dict(r_row.get("output_payload") or {}),
                confidence=float(conf) if conf is not None else None,
                warnings=list(r_row.get("warnings") or []),
                errors=list(r_row.get("errors") or []),
                executed_at=r_row.get("completed_at") or r_row["created_at"],
            )
            latest_statuses[agent_name] = result
            data_key = AGENT_STATE_DATA_KEYS[agent_name]
            state[data_key] = dict(result.data)  # type: ignore[literal-required]

        state["agent_statuses"] = latest_statuses
        return state

    def get_assessment_report(self, claim_id: UUID) -> AssessmentReport:
        self.get_claim(claim_id)
        client = self._get_client()
        try:
            response = (
                client.table("assessment_reports")
                .select("*")
                .eq("claim_id", str(claim_id))
                .execute()
            )
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to retrieve assessment report for claim '{claim_id}': {exc}",
                status_code=502,
                error_code="supabase_database_error",
            ) from exc

        rows = response.data or []
        if not rows:
            raise AssessmentReportNotFoundError(claim_id)
        return self._hydrate_report(rows[0])

    @staticmethod
    def _hydrate_report(row: dict[str, Any]) -> AssessmentReport:
        payload = row.get("report_payload")
        if isinstance(payload, dict) and payload:
            return AssessmentReport.model_validate(payload)

        raw_eligible = row.get("provisional_eligible_amount")
        return AssessmentReport.model_validate(
            {
                "report_id": row.get("report_id") or row["id"],
                "claim_id": row["claim_id"],
                "claim_number": row.get("claim_number") or str(row["claim_id"]),
                "requires_human_review": row.get("requires_human_review", True),
                "advisory_status": row.get("advisory_status", "pending_human_review"),
                "assessment_outcome": row.get("assessment_outcome", "completed"),
                "financial_calculation_status": row.get(
                    "financial_calculation_status", "not_calculated"
                ),
                "executive_summary": row["executive_summary"],
                "claimed_amount": Decimal(str(row.get("claimed_amount", "0.00"))),
                "provisional_eligible_amount": (
                    Decimal(str(raw_eligible)) if raw_eligible is not None else None
                ),
                "currency": row.get("currency", "INR"),
                "expense_breakdown": row.get("expense_breakdown") or {},
                "unresolved_items": row.get("unresolved_items") or [],
                "warnings": row.get("warnings") or [],
                "errors": row.get("errors") or [],
            }
        )


def create_repository(
    settings: Settings,
    *,
    client: Any | None = None,
) -> ClaimRepository:
    """Select SupabaseClaimRepository when enabled, otherwise InMemoryClaimRepository."""
    if settings.enable_supabase:
        return SupabaseClaimRepository(settings, client=client)
    return InMemoryClaimRepository()


def create_storage_backend(
    settings: Settings,
    *,
    client: Any | None = None,
) -> DocumentStorageBackend:
    """Select SupabaseDocumentStorage when enabled, otherwise LocalTemporaryStorage."""
    if settings.enable_supabase:
        return SupabaseDocumentStorage(settings, client=client)
    return LocalTemporaryStorage(settings)
