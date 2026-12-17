"""End-to-end and cross-module integration tests for MediClaim AI."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
import pymupdf

from app.agents.anomaly_detection.rules import normalize_documents_for_anomalies
from app.agents.expense_assessment.calculator import (
    PolicyExpenseRules,
    calculate_provisional_expenses,
)
from app.agents.expense_assessment.categorizer import categorize_claim_expenses
from app.core.config import Settings
from app.core.exceptions import DocumentValidationError, MediClaimError
from app.database import LocalTemporaryStorage, compute_sha256
from app.database.supabase_repository import create_supabase_client
from app.main import create_app
from app.schemas import Claim, ClaimStatus, create_initial_claim_state


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


class TestIntegrationFixes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self._tmp_dir.name) / "uploads"

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_storage_read_document_supports_positional_and_keyword_contracts(self) -> None:
        settings = Settings(local_upload_dir=self.upload_dir)
        storage = LocalTemporaryStorage(settings)
        pdf_bytes = _make_pdf("Synthetic Care Hospital\nBill Total: 5000")
        stored = storage.save_document(
            claim_id=uuid4(),
            original_filename="bill.pdf",
            content_type="application/pdf",
            content=pdf_bytes,
        )

        # Positional call (Member 5 style)
        self.assertEqual(storage.read_document(stored.storage_path), pdf_bytes)
        # Keyword call with storage_bucket (Member 3 style)
        self.assertEqual(
            storage.read_document(
                storage_bucket=stored.storage_bucket,
                storage_path=stored.storage_path,
            ),
            pdf_bytes,
        )
        with self.assertRaises(DocumentValidationError):
            storage.read_document(
                storage_bucket="wrong-bucket",
                storage_path=stored.storage_path,
            )

    def test_supabase_client_requires_service_role_key_no_anon_fallback(self) -> None:
        settings = Settings(
            enable_supabase=True,
            supabase_url="https://example.supabase.co",
            supabase_anon_key="anon-only-key",
            supabase_service_role_key="",
        )
        with self.assertRaises(MediClaimError) as ctx:
            create_supabase_client(settings)
        self.assertEqual(ctx.exception.error_code, "supabase_not_configured")

    def test_mock_mode_flag_controls_runners_strictly(self) -> None:
        mock_app = create_app(
            settings=Settings(local_upload_dir=self.upload_dir, use_mock_agents=True)
        )
        self.assertIsNone(mock_app.state.agent_runners)

        real_app = create_app(
            settings=Settings(local_upload_dir=self.upload_dir, use_mock_agents=False)
        )
        self.assertIsNotNone(real_app.state.agent_runners)
        self.assertEqual(len(real_app.state.agent_runners), 5)

    def test_policy_to_expense_adapter_preserves_structured_rules_and_unresolved(self) -> None:
        claim = Claim(
            claim_number="SYN-POL-EXP-1",
            policy_number="POL-SYN-100",
            patient_reference="SYN-PAT-100",
            claimed_amount=Decimal("10000.00"),
            currency="INR",
        )
        state = create_initial_claim_state(claim=claim, documents=[])
        state["policy_interpretation"] = {
            "policy_number": "POL-SYN-100",
            "interpretation_status": "partial",
            "coverage_rules_interpreted": True,
            "source_policy_document_names": ["policy.pdf"],
            "coverage_rules": [
                {"title": "Sum Insured", "sum_insured": "500000", "currency": "INR"}
            ],
            "copayments": [
                {"title": "Standard Co-pay", "percentage": "10", "applies_to": "all_admissible_expenses"},
                {"title": "Senior Co-pay", "percentage": "20", "age_threshold": 60, "applies_to": "all_admissible_expenses"},
            ],
            "deductibles": [
                {"title": "Per Claim Deductible", "amount": "1000", "currency": "INR", "deductible_type": "per_claim"}
            ],
            "room_rent_limits": [
                {"title": "Room Limit", "daily_limit_amount": "2000", "currency": "INR", "proportionate_deduction_applicable": True}
            ],
            "sub_limits": [
                {"title": "Diagnostics Cap", "item_or_procedure": "diagnostics", "max_amount": "1500", "currency": "INR"}
            ],
            "exclusions": [
                {"title": "Cosmetic", "excluded_items_or_conditions": ["toiletries"]}
            ],
            "waiting_periods": [
                {"title": "Initial 30 day waiting period"}
            ],
            "unresolved_items": ["Room category not stated in bill."],
        }

        rules, rule_errors = PolicyExpenseRules.from_state(state)
        self.assertEqual(rule_errors, [])
        self.assertTrue(rules.has_policy_rules)
        self.assertEqual(rules.sum_insured, Decimal("500000.00"))
        self.assertEqual(rules.copay_percent, Decimal("10.00"))
        self.assertEqual(rules.deductible_amount, Decimal("1000.00"))
        self.assertEqual(rules.room_rent_limit_per_day, Decimal("2000.00"))
        self.assertTrue(rules.proportionate_deduction_enabled)
        self.assertEqual(rules.category_sublimits.get("diagnostics"), Decimal("1500.00"))
        self.assertIn("toiletries", rules.exclusions)
        # Age-conditional copay and waiting period must be preserved as unresolved
        joined_unresolved = " ".join(rules.unresolved_constraints).lower()
        self.assertIn("age", joined_unresolved)
        self.assertIn("waiting period", joined_unresolved)

        state["extracted_documents"] = {
            "doc-1": {
                "file_name": "bill.pdf",
                "bill_line_items": [
                    {
                        "description": {"status": "extracted", "value": "Diagnostic Blood Test"},
                        "amount": {"status": "extracted", "value": "2000.00"},
                        "evidence": {"document_name": "bill.pdf", "page_number": 1, "quote": "Diagnostic Blood Test 2000.00"},
                    },
                    {
                        "description": {"status": "extracted", "value": "Doctor Consultation"},
                        "amount": {"status": "extracted", "value": "3000.00"},
                        "evidence": {"document_name": "bill.pdf", "page_number": 1, "quote": "Doctor Consultation 3000.00"},
                    },
                ],
            }
        }

        inputs = categorize_claim_expenses(state)
        outcome = calculate_provisional_expenses(inputs, rules, rule_errors)
        self.assertEqual(outcome.calculation_status, "calculated")
        # Gross = 5000; diagnostics capped at 1500 (-500) -> 4500; deductible 1000 -> 3500; 10% copay (-350) -> 3150.00
        self.assertEqual(outcome.provisional_eligible_amount, Decimal("3150.00"))
        self.assertTrue(any("waiting period" in u.lower() for u in outcome.unresolved_items))

    def test_end_to_end_real_pipeline_with_upload_hash_and_report(self) -> None:
        settings = Settings(local_upload_dir=self.upload_dir, use_mock_agents=False)
        app = create_app(settings=settings)
        client = TestClient(app)

        create_resp = client.post(
            "/api/v1/claims",
            json={
                "claim_number": "SYN-E2E-001",
                "policy_number": "SYN-POL-E2E",
                "patient_reference": "SYN-PAT-E2E",
                "hospital_name": "Synthetic General Hospital",
                "admission_date": "2026-03-01",
                "discharge_date": "2026-03-03",
                "claimed_amount": "5500.00",
                "currency": "INR",
            },
        )
        self.assertEqual(create_resp.status_code, 201, create_resp.text)
        claim_id = create_resp.json()["claim_id"]

        bill_pdf = _make_pdf(
            "Synthetic General Hospital\n"
            "Patient: SYN-PAT-E2E\n"
            "Admission Date: 2026-03-01\n"
            "Discharge Date: 2026-03-03\n"
            "1. Room Rent 2 days 2000.00 4000.00\n"
            "2. Blood Test Lab 1500.00\n"
            "Grand Total: 5500.00\n"
        )
        policy_pdf = _make_pdf(
            "Health Policy Terms\n"
            "Sum Insured: INR 500000\n"
            "Co-payment: 10% on all admissible expenses\n"
            "Deductible: INR 500 per claim\n"
            "Room Rent Limit: INR 2500 per day\n"
        )

        up_bill = client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "hospital_bill"},
            files={"file": ("hospital_bill.pdf", bill_pdf, "application/pdf")},
        )
        self.assertEqual(up_bill.status_code, 201, up_bill.text)
        bill_doc = up_bill.json()["document"]
        self.assertEqual(bill_doc["file_hash"], compute_sha256(bill_pdf))
        self.assertEqual(bill_doc["size_bytes"], len(bill_pdf))

        up_pol = client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "policy_document"},
            files={"file": ("policy.pdf", policy_pdf, "application/pdf")},
        )
        self.assertEqual(up_pol.status_code, 201, up_pol.text)

        assess_resp = client.post(f"/api/v1/claims/{claim_id}/assess")
        self.assertEqual(assess_resp.status_code, 200, assess_resp.text)
        assess_body = assess_resp.json()

        self.assertEqual(assess_body["claim"]["status"], ClaimStatus.PENDING_HUMAN_REVIEW.value)
        for agent_key in (
            "document_intelligence",
            "medical_verification",
            "policy_interpretation",
            "anomaly_detection",
            "expense_assessment",
        ):
            self.assertIn(agent_key, assess_body["agent_statuses"])

        report = assess_body["report"]
        self.assertTrue(report["requires_human_review"])
        self.assertEqual(report["advisory_status"], "pending_human_review")
        self.assertEqual(report["assessment_outcome"], "completed")

        # Verify status and report endpoints match
        status_resp = client.get(f"/api/v1/claims/{claim_id}/status")
        self.assertEqual(status_resp.status_code, 200)
        self.assertTrue(status_resp.json()["report_available"])

        report_resp = client.get(f"/api/v1/claims/{claim_id}/report")
        self.assertEqual(report_resp.status_code, 200)
        self.assertEqual(report_resp.json()["report_id"], report["report_id"])
