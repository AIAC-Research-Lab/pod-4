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

    def test_cell_per_line_hospital_bill_and_negated_deductible_policy_e2e(self) -> None:
        """Regression test for cell-per-line PDF tables, multi-line descriptions, and negated deductibles."""
        settings = Settings(local_upload_dir=self.upload_dir, use_mock_agents=False)
        app = create_app(settings=settings)
        client = TestClient(app)

        create_resp = client.post(
            "/api/v1/claims",
            json={
                "claim_number": "SYN-REG-TABLE-001",
                "policy_number": "SYN-POL-REG-001",
                "patient_reference": "SYN-PAT-REG-001",
                "hospital_name": "APOLLO TEST HOSPITAL",
                "admission_date": "2026-12-10",
                "discharge_date": "2026-12-13",
                "claimed_amount": "45000.00",
                "currency": "INR",
            },
        )
        self.assertEqual(create_resp.status_code, 201, create_resp.text)
        claim_id = create_resp.json()["claim_id"]

        bill_pdf = _make_pdf(
            "SYNTHETIC TEST DOCUMENT — NOT VALID FOR INSURANCE OR MEDICAL USE\n"
            "APOLLO TEST HOSPITAL\n"
            "FINAL HOSPITAL BILL\n"
            "Admission Date\n10-Dec-2026\n"
            "Discharge Date\n13-Dec-2026\n"
            "Description\nQuantity\nRate (INR)\nAmount (INR)\n"
            "Room charges -\nstandard private room\n3 nights\n2,500.00\n7,500.00\n"
            "Consultant / physician visits\n3 visits\n1,500.00\n4,500.00\n"
            "Nursing and hospital services\n3 days\n2,000.00\n6,000.00\n"
            "Diagnostic laboratory tests\n1 package\n5,500.00\n5,500.00\n"
            "Radiology / imaging\n1 study\n4,000.00\n4,000.00\n"
            "Medicines and consumables\n1 package\n8,500.00\n8,500.00\n"
            "Procedure and treatment charges\n1 package\n9,000.00\n9,000.00\n"
            "Subtotal\n45,000.00\n"
            "Discount\n0.00\n"
            "Amount Paid\n45,000.00\n"
            "BALANCE DUE\n0.00\n"
        )
        policy_pdf = _make_pdf(
            "SAMPLE HEALTH INSURANCE POLICY\n"
            "Sum Insured\nINR 500,000 (Five lakh)\n"
            "Room rent limit\nRoom rent is covered up to INR 3,000 per day.\n"
            "Co-payment\nThe insured bears 10% of otherwise eligible expenses.\n"
            "Deductible\nNo per-claim deductible applies under this sample policy.\n"
        )

        up_bill = client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "hospital_bill"},
            files={"file": ("synthetic_bill.pdf", bill_pdf, "application/pdf")},
        )
        self.assertEqual(up_bill.status_code, 201, up_bill.text)
        bill_doc_id = up_bill.json()["document"]["document_id"]

        up_pol = client.post(
            f"/api/v1/claims/{claim_id}/documents",
            data={"document_type": "policy_document"},
            files={"file": ("synthetic_policy.pdf", policy_pdf, "application/pdf")},
        )
        self.assertEqual(up_pol.status_code, 201, up_pol.text)

        assess_resp = client.post(f"/api/v1/claims/{claim_id}/assess")
        self.assertEqual(assess_resp.status_code, 200, assess_resp.text)
        body = assess_resp.json()

        self.assertEqual(body["claim"]["status"], ClaimStatus.PENDING_HUMAN_REVIEW.value)
        report = body["report"]
        self.assertTrue(report["requires_human_review"])
        self.assertEqual(report["financial_calculation_status"], "calculated")
        # 45,000.00 gross, 0 deductible, room rent 2,500 <= 3,000/day, 10% copay = 4,500 -> 40,500.00
        self.assertEqual(report["provisional_eligible_amount"], "40500.00")

        state = app.state.repository.get_assessment_state(create_resp.json()["claim_id"] if False else __import__("uuid").UUID(claim_id))
        self.assertIsNotNone(state)
        bill_extracted = state["extracted_documents"][bill_doc_id]
        self.assertEqual(bill_extracted["hospital"]["name"]["value"], "APOLLO TEST HOSPITAL")
        self.assertEqual(len(bill_extracted["bill_line_items"]), 7)
        self.assertEqual(
            bill_extracted["bill_line_items"][0]["description"]["value"],
            "Room charges - standard private room",
        )
        self.assertEqual(bill_extracted["bill_line_items"][0]["quantity"]["value"], "3")
        self.assertEqual(bill_extracted["bill_line_items"][0]["unit_price"]["value"], "2500.00")
        self.assertEqual(bill_extracted["bill_line_items"][0]["amount"]["value"], "7500.00")
        self.assertEqual(bill_extracted["bill_totals"]["subtotal"]["value"], "45000.00")
        line_sum = sum(Decimal(item["amount"]["value"]) for item in bill_extracted["bill_line_items"])
        self.assertEqual(line_sum, Decimal(bill_extracted["bill_totals"]["subtotal"]["value"]))

        pol_state = state["policy_interpretation"]
        self.assertEqual(pol_state["deductibles"][0]["amount"], "0.00")
        self.assertEqual(pol_state["room_rent_limits"][0]["daily_limit_amount"], "3000")
        self.assertEqual(pol_state["copayments"][0]["percentage"], "10")

    def test_three_document_e2e_medical_verification_exclusion_scoping_and_room_rent_comparison(self) -> None:
        """Verify 3-document E2E with discharge summary, scoped exclusion, and room rent comparison."""
        settings = Settings(local_upload_dir=self.upload_dir, use_mock_agents=False)
        app = create_app(settings=settings)
        client = TestClient(app)

        create_resp = client.post(
            "/api/v1/claims",
            json={
                "claim_number": "SYN-REG-3DOC-001",
                "policy_number": "POL-TEST-001",
                "patient_reference": "PATIENT-001",
                "hospital_name": "APOLLO TEST HOSPITAL",
                "admission_date": "2026-12-10",
                "discharge_date": "2026-12-13",
                "claimed_amount": "45000.00",
                "currency": "INR",
            },
        )
        self.assertEqual(create_resp.status_code, 201, create_resp.text)
        claim_id = create_resp.json()["claim_id"]

        bill_pdf = _make_pdf(
            "APOLLO TEST HOSPITAL\n"
            "Admission Date: 10-Dec-2026\n"
            "Discharge Date: 13-Dec-2026\n"
            "Description | Quantity | Rate (INR) | Amount (INR)\n"
            "Room charges - standard private room | 3 nights | 2,500.00 | 7,500.00\n"
            "Consultant / physician visits | 3 visits | 1,500.00 | 4,500.00\n"
            "Nursing and hospital services | 3 days | 2,000.00 | 6,000.00\n"
            "Diagnostic laboratory tests | 1 package | 5,500.00 | 5,500.00\n"
            "Radiology / imaging | 1 study | 4,000.00 | 4,000.00\n"
            "Medicines and consumables | 1 package | 8,500.00 | 8,500.00\n"
            "Procedure and treatment charges | 1 package | 9,000.00 | 9,000.00\n"
            "Subtotal: 45,000.00\n"
        )
        policy_pdf = _make_pdf(
            "SAMPLE HEALTH INSURANCE POLICY\n"
            "Policy Number: POL-TEST-001\n"
            "Sum Insured: INR 500,000\n"
            "Section 1: Room Rent Limit\n"
            "Room rent is covered up to INR 3,000 per day.\n"
            "Section 2: Co-payment\n"
            "The insured bears 10% of otherwise eligible expenses on all admissible expenses.\n"
            "Section 3: Deductible\n"
            "No per-claim deductible applies under this sample policy.\n"
            "Section 4: Exclusions\n"
            "Cosmetic or elective procedures not related to treatment of an illness are excluded.\n"
        )
        ds_pdf = _make_pdf(
            "APOLLO TEST HOSPITAL\n"
            "DISCHARGE SUMMARY\n"
            "Admission Date: 10-Dec-2026\n"
            "Discharge Date: 13-Dec-2026\n"
            "Treating Doctor: Dr. A. Verma, General Medicine (Reg No: MCI-0001)\n"
            "Primary Diagnosis: Acute gastroenteritis with mild dehydration\n"
            "Medications:\n"
            "Tab. Ondansetron 4 mg - twice daily for 3 days\n"
            "Tab. Ciprofloxacin 500 mg - twice daily for 5 days\n"
        )

        for doc_type, fname, content in (
            ("hospital_bill", "synthetic_hospital_bill.pdf", bill_pdf),
            ("policy_document", "synthetic_insurance_policy.pdf", policy_pdf),
            ("discharge_summary", "synthetic_discharge_summary.pdf", ds_pdf),
        ):
            up = client.post(
                f"/api/v1/claims/{claim_id}/documents",
                data={"document_type": doc_type},
                files={"file": (fname, content, "application/pdf")},
            )
            self.assertEqual(up.status_code, 201, up.text)

        assess_resp = client.post(f"/api/v1/claims/{claim_id}/assess")
        self.assertEqual(assess_resp.status_code, 200, assess_resp.text)
        body = assess_resp.json()
        report = body["report"]

        self.assertTrue(report["requires_human_review"])
        self.assertEqual(report["provisional_eligible_amount"], "40500.00")

        # 1. Medical Verification extracted discharge diagnosis & medications and clearly noted missing docs
        mv_status = body["agent_statuses"]["medical_verification"]
        mv_checks = {c["check"]: c for c in mv_status["data"]["checks"]}
        self.assertEqual(mv_checks["discharge_diagnosis_extracted"]["status"], "extracted")
        self.assertIn("Acute gastroenteritis with mild dehydration", mv_checks["discharge_diagnosis_extracted"]["diagnoses"])
        self.assertEqual(mv_checks["discharge_medications_extracted"]["status"], "extracted")
        self.assertEqual(len(mv_checks["discharge_medications_extracted"]["medications"]), 2)
        self.assertEqual(mv_checks["diagnosis_consistency"]["status"], "insufficient_evidence")
        self.assertEqual(mv_checks["medication_consistency"]["status"], "insufficient_evidence")
        self.assertTrue(any("no diagnostic report was uploaded" in w.lower() for w in mv_status["warnings"]))
        self.assertTrue(any("no prescription document was uploaded" in w.lower() for w in mv_status["warnings"]))

        # 2. Policy findings are scoped to their own clauses, preserve provenance, and are informational
        for cat, expected_substr, forbidden_substr in (
            ("room_rent_limit", "3,000", "No per-claim deductible"),
            ("copayment", "10%", "No per-claim deductible"),
            ("deductible", "No per-claim deductible", "3,000"),
            ("exclusion", "Cosmetic or elective", "SAMPLE HEALTH INSURANCE POLICY"),
        ):
            cat_findings = [f for f in report["findings"] if f["category"] == cat]
            self.assertEqual(len(cat_findings), 1, msg=cat)
            self.assertEqual(cat_findings[0]["severity"], "info", msg=cat)
            self.assertEqual(cat_findings[0]["source_document"], "synthetic_insurance_policy.pdf", msg=cat)
            self.assertEqual(cat_findings[0]["page_reference"], 1, msg=cat)
            self.assertIn(expected_substr, cat_findings[0]["description"], msg=cat)
            self.assertNotIn(forbidden_substr, cat_findings[0]["description"], msg=cat)
            self.assertTrue(cat_findings[0]["supporting_evidence"], msg=cat)
            ev_quote = cat_findings[0]["supporting_evidence"][0]["quote"]
            self.assertIn(expected_substr, ev_quote, msg=cat)
            self.assertNotIn(forbidden_substr, ev_quote, msg=cat)

        # Actual claim-level co-payment deduction (4500.00 INR) remains visible
        copay_deductions = [f for f in report["findings"] if f["category"] == "co_payment"]
        self.assertEqual(len(copay_deductions), 1)
        self.assertIn("4500.00", copay_deductions[0]["description"])

        # 3. Room rent comparison is explicitly recorded and zero deduction applied
        cmp = report["expense_breakdown"]["room_rent_comparison"]
        self.assertTrue(cmp["within_limit"])
        self.assertEqual(cmp["effective_daily_rate"], "2500.00")
        self.assertEqual(cmp["policy_daily_limit"], "3000.00")
        self.assertEqual(cmp["deduction_applied"], "0.00")
        self.assertTrue(
            any(f["category"] == "room_rent_within_limit" and f["severity"] == "info" for f in report["findings"])
        )
