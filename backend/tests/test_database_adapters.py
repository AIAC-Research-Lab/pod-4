"""Unit tests for Member 5 Supabase repository, storage adapters, and schema rules."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from app.core.config import Settings
from app.core.exceptions import (
    AssessmentConflictError,
    AssessmentReportNotFoundError,
    ClaimNotFoundError,
    DocumentValidationError,
    DuplicateClaimError,
    MediClaimError,
    UnsupportedDocumentTypeError,
)
from app.database import (
    InMemoryClaimRepository,
    LocalTemporaryStorage,
    SupabaseClaimRepository,
    SupabaseDocumentStorage,
    compute_sha256,
    create_repository,
    create_storage_backend,
)
from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    AssessmentOutcome,
    AssessmentReport,
    Claim,
    ClaimStatus,
    Document,
    DocumentType,
    EvidenceReference,
    FinancialCalculationStatus,
    Finding,
    FindingSeverity,
    create_initial_claim_state,
)


class _FakeExecuteResult:
    def __init__(self, data: list[dict] | None = None) -> None:
        self.data = data or []


class _FakeTableQuery:
    def __init__(self, fake_client: "_FakeSupabaseClient", table_name: str) -> None:
        self._client = fake_client
        self._table = table_name
        self._op = "select"
        self._payload: dict | list[dict] | None = None
        self._filters: list[tuple[str, str, object]] = []
        self._order_col: str | None = None
        self._order_desc: bool = False
        self._on_conflict: str = ""

    def select(self, *_cols: str) -> "_FakeTableQuery":
        self._op = "select"
        return self

    def insert(self, payload: dict | list[dict]) -> "_FakeTableQuery":
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict) -> "_FakeTableQuery":
        self._op = "update"
        self._payload = payload
        return self

    def upsert(self, payload: dict, *, on_conflict: str = "") -> "_FakeTableQuery":
        self._op = "upsert"
        self._payload = payload
        self._on_conflict = on_conflict
        return self

    def eq(self, col: str, val: object) -> "_FakeTableQuery":
        self._filters.append(("eq", col, val))
        return self

    def neq(self, col: str, val: object) -> "_FakeTableQuery":
        self._filters.append(("neq", col, val))
        return self

    def order(self, col: str, *, desc: bool = False) -> "_FakeTableQuery":
        self._order_col = col
        self._order_desc = desc
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            if op == "eq" and str(row.get(col)) != str(val):
                return False
            if op == "neq" and str(row.get(col)) == str(val):
                return False
        return True

    def execute(self) -> _FakeExecuteResult:
        rows = self._client.tables.setdefault(self._table, [])
        now_iso = datetime.now(timezone.utc).isoformat()

        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted: list[dict] = []
            for raw in items:
                assert isinstance(raw, dict)
                row = dict(raw)
                row.setdefault("id", str(uuid4()))
                row.setdefault("created_at", now_iso)
                row.setdefault("updated_at", now_iso)
                if self._table == "claims":
                    if any(r["claim_number"] == row["claim_number"] for r in rows):
                        raise RuntimeError(
                            'duplicate key value violates unique constraint "claims_claim_number_key" (23505)'
                        )
                rows.append(row)
                inserted.append(dict(row))
            return _FakeExecuteResult(inserted)

        if self._op == "select":
            matched = [dict(r) for r in rows if self._matches(r)]
            if self._order_col:
                matched.sort(
                    key=lambda r: str(r.get(self._order_col, "")),
                    reverse=self._order_desc,
                )
            return _FakeExecuteResult(matched)

        if self._op == "update":
            assert isinstance(self._payload, dict)
            updated: list[dict] = []
            for row in rows:
                if self._matches(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return _FakeExecuteResult(updated)

        if self._op == "upsert":
            assert isinstance(self._payload, dict)
            row = dict(self._payload)
            row.setdefault("id", str(uuid4()))
            row.setdefault("created_at", now_iso)
            conflict_key = self._on_conflict or "id"
            for idx, existing in enumerate(rows):
                if str(existing.get(conflict_key)) == str(row.get(conflict_key)):
                    merged = dict(existing)
                    merged.update(row)
                    rows[idx] = merged
                    return _FakeExecuteResult([dict(merged)])
            rows.append(row)
            return _FakeExecuteResult([dict(row)])

        return _FakeExecuteResult([])


class _FakeStorageBucket:
    def __init__(self, store: dict[str, bytes]) -> None:
        self._store = store

    def upload(self, *, path: str, file: bytes, file_options: dict | None = None) -> dict:
        if path in self._store:
            raise RuntimeError("Object already exists")
        self._store[path] = bytes(file)
        return {"path": path, "options": file_options or {}}

    def download(self, path: str) -> bytes:
        if path not in self._store:
            raise RuntimeError("Object not found")
        return self._store[path]


class _FakeStorageClient:
    def __init__(self) -> None:
        self.buckets: dict[str, dict[str, bytes]] = {}

    def from_(self, bucket: str) -> _FakeStorageBucket:
        return _FakeStorageBucket(self.buckets.setdefault(bucket, {}))


class _FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict]] = {}
        self.storage = _FakeStorageClient()

    def table(self, name: str) -> _FakeTableQuery:
        return _FakeTableQuery(self, name)


def _supabase_settings() -> Settings:
    return Settings(
        enable_supabase=True,
        supabase_url="https://synthetic-example.supabase.co",
        supabase_service_role_key="synthetic-service-key",
        supabase_storage_bucket="claim-documents",
        max_upload_size_mb=1,
    )


class TestDatabaseAdapters(unittest.TestCase):
    def test_factory_selection_respects_enable_supabase_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            local_settings = Settings(
                enable_supabase=False,
                local_upload_dir=Path(tmp_dir) / "uploads",
            )
            self.assertIsInstance(
                create_repository(local_settings), InMemoryClaimRepository
            )
            self.assertIsInstance(
                create_storage_backend(local_settings), LocalTemporaryStorage
            )

        sb_settings = _supabase_settings()
        fake_client = _FakeSupabaseClient()
        self.assertIsInstance(
            create_repository(sb_settings, client=fake_client),
            SupabaseClaimRepository,
        )
        self.assertIsInstance(
            create_storage_backend(sb_settings, client=fake_client),
            SupabaseDocumentStorage,
        )

    def test_supabase_repository_full_lifecycle_and_state_roundtrip(self) -> None:
        fake_client = _FakeSupabaseClient()
        repo = SupabaseClaimRepository(_supabase_settings(), client=fake_client)

        claim = Claim(
            claim_number="SYN-SB-001",
            policy_number="SYN-POL-500",
            patient_reference="SYN-PAT-500",
            hospital_name="Synthetic Bay Hospital",
            admission_date=date(2026, 10, 1),
            discharge_date=date(2026, 10, 4),
            claimed_amount=Decimal("42500.00"),
            currency="INR",
        )
        created = repo.create_claim(claim)
        self.assertEqual(created.claim_number, "SYN-SB-001")
        self.assertEqual(len(repo.list_claims()), 1)

        # Atomic processing lock succeeds once, then raises conflict
        locked = repo.acquire_processing_lock(claim.claim_id)
        self.assertEqual(locked.status, ClaimStatus.PROCESSING)
        with self.assertRaises(AssessmentConflictError):
            repo.acquire_processing_lock(claim.claim_id)

        # Document persistence retains SHA-256 file_hash metadata
        doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.HOSPITAL_BILL,
            file_name="bill.pdf",
            storage_bucket="claim-documents",
            storage_path=f"{claim.claim_id}/bill.pdf",
            extracted_payload={"file_hash": "abc123", "size_bytes": 256},
        )
        saved_doc = repo.add_document(doc)
        self.assertEqual(saved_doc.extracted_payload["file_hash"], "abc123")
        self.assertEqual(len(repo.list_documents(claim.claim_id)), 1)

        # Save assessment state with findings and calculated Decimal report
        finding = Finding(
            agent_name=AgentName.ANOMALY_DETECTION,
            category="duplicate_line_item",
            description="Repeated CBC line item detected on page 1.",
            severity=FindingSeverity.MEDIUM,
            supporting_evidence=[
                EvidenceReference(
                    document_id=doc.document_id,
                    document_name="bill.pdf",
                    page_number=1,
                    quote="CBC Panel - 800.00 (x2)",
                )
            ],
            source_document="bill.pdf",
            source_document_id=doc.document_id,
            page_reference=1,
            confidence=0.9,
        )
        agent_res = AgentResult(
            agent_name=AgentName.ANOMALY_DETECTION,
            status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
            summary="Flagged 1 explainable anomaly.",
            findings=[finding],
            warnings=["Confirm duplicate lab charge with clinical chart."],
        )
        report = AssessmentReport(
            claim_id=claim.claim_id,
            claim_number=claim.claim_number,
            assessment_outcome=AssessmentOutcome.COMPLETED,
            financial_calculation_status=FinancialCalculationStatus.CALCULATED,
            executive_summary="Advisory report ready for human examiner.",
            agent_results={AgentName.ANOMALY_DETECTION: agent_res},
            findings=[finding],
            claimed_amount=Decimal("42500.00"),
            provisional_eligible_amount=Decimal("36000.00"),
            currency="INR",
            warnings=["Confirm duplicate lab charge with clinical chart."],
        )

        state = create_initial_claim_state(claim=locked, documents=[saved_doc])
        state["anomaly_detection"] = {"signals_count": 1}
        state["agent_statuses"] = {AgentName.ANOMALY_DETECTION: agent_res}
        state["warnings"] = ["Confirm duplicate lab charge with clinical chart."]
        state["assessment_report"] = report

        repo.save_assessment_state(claim.claim_id, state)

        restored_state = repo.get_assessment_state(claim.claim_id)
        self.assertIsNotNone(restored_state)
        assert restored_state is not None
        self.assertEqual(restored_state["anomaly_detection"]["signals_count"], 1)
        self.assertIsNotNone(restored_state["assessment_report"])
        assert restored_state["assessment_report"] is not None
        self.assertEqual(
            restored_state["assessment_report"].provisional_eligible_amount,
            Decimal("36000.00"),
        )
        fetched_report = repo.get_assessment_report(claim.claim_id)
        self.assertEqual(fetched_report.report_id, report.report_id)
        self.assertTrue(fetched_report.requires_human_review)

    def test_supabase_repository_error_and_null_report_edge_cases(self) -> None:
        fake_client = _FakeSupabaseClient()
        repo = SupabaseClaimRepository(_supabase_settings(), client=fake_client)

        claim = Claim(
            claim_number="SYN-SB-ERR",
            policy_number="SYN-POL-501",
            patient_reference="SYN-PAT-501",
        )
        repo.create_claim(claim)

        # Duplicate claim number -> DuplicateClaimError
        with self.assertRaises(DuplicateClaimError):
            repo.create_claim(
                Claim(
                    claim_number="SYN-SB-ERR",
                    policy_number="SYN-POL-501",
                    patient_reference="SYN-PAT-501",
                )
            )

        # Missing claim -> ClaimNotFoundError
        with self.assertRaises(ClaimNotFoundError):
            repo.get_claim(uuid4())

        # Missing report -> AssessmentReportNotFoundError
        with self.assertRaises(AssessmentReportNotFoundError):
            repo.get_assessment_report(claim.claim_id)

        # Partial state (agent_runs without report) restores cleanly and keeps report=None
        state = create_initial_claim_state(claim=claim)
        state["agent_statuses"] = {
            AgentName.DOCUMENT_INTELLIGENCE: AgentResult(
                agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                status=AgentExecutionStatus.FAILED,
                summary="Simulated failure.",
                errors=["OCR binary missing."],
            )
        }
        repo.save_assessment_state(claim.claim_id, state)
        partial = repo.get_assessment_state(claim.claim_id)
        self.assertIsNotNone(partial)
        assert partial is not None
        self.assertIsNone(partial["assessment_report"])
        self.assertEqual(
            partial["agent_statuses"][AgentName.DOCUMENT_INTELLIGENCE].status,
            AgentExecutionStatus.FAILED,
        )

        # Missing Supabase credentials raise clear 503 MediClaimError
        unconfigured = SupabaseClaimRepository(Settings(enable_supabase=True))
        with self.assertRaises(MediClaimError) as ctx:
            unconfigured.list_claims()
        self.assertEqual(ctx.exception.error_code, "supabase_not_configured")

    def test_supabase_and_local_storage_hashing_and_validation(self) -> None:
        pdf_bytes = b"%PDF-1.4\n%Synthetic claim PDF\n"
        expected_hash = compute_sha256(pdf_bytes)
        claim_id = uuid4()

        fake_client = _FakeSupabaseClient()
        sb_storage = SupabaseDocumentStorage(_supabase_settings(), client=fake_client)
        stored = sb_storage.save_document(
            claim_id=claim_id,
            original_filename="../../evil bill.pdf",
            content_type="application/pdf",
            content=pdf_bytes,
        )
        self.assertEqual(stored.storage_mode, "supabase_storage")
        self.assertEqual(stored.safe_file_name, "evil_bill.pdf")
        self.assertEqual(stored.file_hash, expected_hash)
        self.assertEqual(sb_storage.read_document(stored.storage_path), pdf_bytes)

        # Invalid path traversal on read -> DocumentValidationError
        with self.assertRaises(DocumentValidationError):
            sb_storage.read_document("../secret.pdf")

        # Invalid MIME/signature on upload -> UnsupportedDocumentTypeError
        with self.assertRaises(UnsupportedDocumentTypeError):
            sb_storage.save_document(
                claim_id=claim_id,
                original_filename="bad.pdf",
                content_type="application/pdf",
                content=b"not a pdf",
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            local_storage = LocalTemporaryStorage(
                Settings(local_upload_dir=Path(tmp_dir) / "uploads")
            )
            local_res = local_storage.save_document(
                claim_id=claim_id,
                original_filename="bill.pdf",
                content_type="application/pdf",
                content=pdf_bytes,
            )
            self.assertEqual(local_res.file_hash, expected_hash)
            self.assertEqual(local_storage.read_document(local_res.storage_path), pdf_bytes)


if __name__ == "__main__":
    unittest.main()
