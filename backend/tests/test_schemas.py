"""Unit tests for shared MediClaim AI Pydantic schemas."""

import json
import unittest
from datetime import date
from decimal import Decimal
from uuid import uuid4

from pydantic import ValidationError

from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    AssessmentReport,
    Claim,
    ClaimStatus,
    Document,
    DocumentType,
    EvidenceReference,
    FinancialCalculationStatus,
    Finding,
    FindingSeverity,
)


def _sample_claim() -> Claim:
    return Claim(
        claim_number="SYN-CLM-001",
        policy_number="SYN-POL-1001",
        patient_reference="SYN-PAT-9001",
        hospital_name="Synthetic General Hospital",
        admission_date=date(2026, 10, 1),
        discharge_date=date(2026, 10, 5),
        claimed_amount=Decimal("42500.00"),
        currency="inr",
    )


def _sample_evidence(doc_id=None) -> EvidenceReference:
    return EvidenceReference(
        document_id=doc_id,
        document_name="synthetic_bill.pdf",
        page_number=2,
        section="Room & Boarding",
        quote="ICU Room Charges - 2 days @ 8000.00",
    )


class TestClaimAndDocumentSchemas(unittest.TestCase):
    def test_valid_claim_normalizes_currency(self) -> None:
        claim = _sample_claim()
        self.assertEqual(claim.currency, "INR")
        self.assertEqual(claim.status, ClaimStatus.SUBMITTED)
        self.assertEqual(claim.claimed_amount, Decimal("42500.00"))

    def test_claim_rejects_invalid_dates_and_amounts(self) -> None:
        with self.assertRaises(ValidationError):
            Claim(
                claim_number="SYN-CLM-002",
                policy_number="SYN-POL-1001",
                patient_reference="SYN-PAT-9002",
                admission_date=date(2026, 10, 10),
                discharge_date=date(2026, 10, 5),
            )

        with self.assertRaises(ValidationError):
            Claim(
                claim_number="SYN-CLM-003",
                policy_number="SYN-POL-1001",
                patient_reference="SYN-PAT-9003",
                claimed_amount=Decimal("-10.00"),
            )

        with self.assertRaises(ValidationError):
            Claim(
                claim_number="   ",
                policy_number="SYN-POL-1001",
                patient_reference="SYN-PAT-9003",
            )

        with self.assertRaises(ValidationError):
            Claim(
                claim_number="SYN-CLM-004",
                policy_number="SYN-POL-1001",
                patient_reference="SYN-PAT-9004",
                currency="12A",
            )

    def test_claim_status_excludes_autonomous_decisions(self) -> None:
        with self.assertRaises(ValidationError):
            Claim(
                claim_number="SYN-CLM-005",
                policy_number="SYN-POL-1001",
                patient_reference="SYN-PAT-9005",
                status="approved",  # type: ignore[arg-type]
            )

    def test_document_validation(self) -> None:
        claim = _sample_claim()
        doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.HOSPITAL_BILL,
            file_name="synthetic_bill.pdf",
            storage_path=f"claims/{claim.claim_id}/synthetic_bill.pdf",
            page_count=3,
        )
        self.assertEqual(doc.document_type, DocumentType.HOSPITAL_BILL)
        self.assertFalse(doc.ocr_applied)

        with self.assertRaises(ValidationError):
            Document(
                claim_id=claim.claim_id,
                document_type=DocumentType.HOSPITAL_BILL,
                file_name="synthetic_bill.pdf",
                storage_path="claims/1/bill.pdf",
                page_count=0,
            )


class TestFindingAndAgentResultSchemas(unittest.TestCase):
    def test_ordinary_factual_finding_allows_optional_confidence(self) -> None:
        doc_id = uuid4()
        # Ordinary factual finding with supporting evidence and no confidence/uncertainty_note
        factual_finding = Finding(
            agent_name=AgentName.MEDICAL_VERIFICATION,
            category="stay_duration_consistency",
            description="Admission and discharge dates match billed stay days.",
            severity=FindingSeverity.INFO,
            supporting_evidence=[_sample_evidence(doc_id)],
            source_document="synthetic_bill.pdf",
            source_document_id=doc_id,
            page_reference=2,
        )
        self.assertEqual(factual_finding.page_reference, 2)
        self.assertIsNone(factual_finding.confidence)
        self.assertIsNone(factual_finding.uncertainty_note)

        # Confidence remains supported when supplied
        scored_finding = Finding(
            agent_name=AgentName.MEDICAL_VERIFICATION,
            category="stay_duration_consistency",
            description="Admission and discharge dates match billed stay days.",
            severity=FindingSeverity.INFO,
            supporting_evidence=[_sample_evidence(doc_id)],
            source_document="synthetic_bill.pdf",
            source_document_id=doc_id,
            page_reference=2,
            confidence=0.92,
        )
        self.assertEqual(scored_finding.confidence, 0.92)

    def test_evidence_free_finding_requires_clear_uncertainty_note(self) -> None:
        # Valid when supporting_evidence is empty and a clear uncertainty_note explains why
        uncertain_finding = Finding(
            agent_name=AgentName.ANOMALY_DETECTION,
            category="missing_prescription_link",
            description="No linked prescription found for billed medication item.",
            severity=FindingSeverity.MEDIUM,
            supporting_evidence=[],
            source_document="synthetic_bill.pdf",
            page_reference=2,
            uncertainty_note="Prescription scan was not included in the submitted claim bundle.",
        )
        self.assertIsNone(uncertain_finding.confidence)

        # Invalid: empty supporting_evidence without uncertainty_note (even with confidence)
        with self.assertRaises(ValidationError):
            Finding(
                agent_name=AgentName.MEDICAL_VERIFICATION,
                category="test",
                description="Missing evidence without explanation.",
                severity=FindingSeverity.LOW,
                supporting_evidence=[],
                source_document="synthetic_bill.pdf",
                page_reference=1,
                confidence=0.75,
            )

        # Invalid: empty supporting_evidence with vague/short placeholder uncertainty_note
        with self.assertRaises(ValidationError):
            Finding(
                agent_name=AgentName.MEDICAL_VERIFICATION,
                category="test",
                description="Missing evidence with vague note.",
                severity=FindingSeverity.LOW,
                supporting_evidence=[],
                source_document="synthetic_bill.pdf",
                page_reference=1,
                uncertainty_note="n/a",
            )

    def test_agent_result_consistency_rules(self) -> None:
        doc_id = uuid4()
        finding = Finding(
            agent_name=AgentName.POLICY_INTERPRETATION,
            category="room_rent_limit",
            description="Room rent capped at 1% of sum insured per day.",
            severity=FindingSeverity.LOW,
            supporting_evidence=[_sample_evidence(doc_id)],
            source_document="synthetic_policy.pdf",
            page_reference=4,
            confidence=0.88,
        )
        result = AgentResult(
            agent_name=AgentName.POLICY_INTERPRETATION,
            status=AgentExecutionStatus.COMPLETED,
            summary="Extracted policy room-rent and co-pay clauses.",
            findings=[finding],
            confidence=0.88,
        )
        self.assertEqual(len(result.findings), 1)

        # Cross-agent finding attribution must fail
        with self.assertRaises(ValidationError):
            AgentResult(
                agent_name=AgentName.EXPENSE_ASSESSMENT,
                status=AgentExecutionStatus.COMPLETED,
                summary="Wrong agent finding attached.",
                findings=[finding],
            )

        # Failed status must include errors
        with self.assertRaises(ValidationError):
            AgentResult(
                agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                status=AgentExecutionStatus.FAILED,
                summary="OCR failed.",
            )

        # completed_with_warnings must include warnings
        with self.assertRaises(ValidationError):
            AgentResult(
                agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
                summary="Low scan DPI.",
            )


class TestAssessmentReportSchema(unittest.TestCase):
    def test_assessment_report_guardrails(self) -> None:
        claim = _sample_claim()
        agent_result = AgentResult(
            agent_name=AgentName.EXPENSE_ASSESSMENT,
            status=AgentExecutionStatus.COMPLETED,
            summary="Calculated provisional eligible expense deterministically.",
            data={"provisional_eligible_amount": "36000.00"},
            confidence=0.95,
        )
        report = AssessmentReport(
            claim_id=claim.claim_id,
            claim_number=claim.claim_number,
            financial_calculation_status=FinancialCalculationStatus.CALCULATED,
            executive_summary="Advisory assessment ready for human review.",
            agent_results={AgentName.EXPENSE_ASSESSMENT: agent_result},
            claimed_amount=claim.claimed_amount,
            provisional_eligible_amount=Decimal("36000.00"),
            currency=claim.currency,
        )
        self.assertTrue(report.requires_human_review)
        self.assertEqual(report.advisory_status, "pending_human_review")

        # Uncalculated reports cannot present 0.00 as an assessed eligible amount
        with self.assertRaises(ValidationError):
            AssessmentReport(
                claim_id=claim.claim_id,
                claim_number=claim.claim_number,
                financial_calculation_status=FinancialCalculationStatus.NOT_CALCULATED,
                executive_summary="Invalid 0.00 on uncalculated report.",
                provisional_eligible_amount=Decimal("0.00"),
            )

        # Calculated reports must supply a monetary value
        with self.assertRaises(ValidationError):
            AssessmentReport(
                claim_id=claim.claim_id,
                claim_number=claim.claim_number,
                financial_calculation_status=FinancialCalculationStatus.CALCULATED,
                executive_summary="Missing calculated amount.",
                provisional_eligible_amount=None,
            )

        # Cannot disable human review or set autonomous approval
        with self.assertRaises(ValidationError):
            AssessmentReport(
                claim_id=claim.claim_id,
                claim_number=claim.claim_number,
                requires_human_review=False,  # type: ignore[arg-type]
                executive_summary="Invalid autonomous override.",
            )

        with self.assertRaises(ValidationError):
            AssessmentReport(
                claim_id=claim.claim_id,
                claim_number=claim.claim_number,
                advisory_status="approved",  # type: ignore[arg-type]
                executive_summary="Invalid autonomous decision.",
            )

        # Mismatched agent_results key must fail
        with self.assertRaises(ValidationError):
            AssessmentReport(
                claim_id=claim.claim_id,
                claim_number=claim.claim_number,
                executive_summary="Key mismatch.",
                agent_results={AgentName.ANOMALY_DETECTION: agent_result},
            )

    def test_decimal_fields_serialize_as_json_strings(self) -> None:
        claim = _sample_claim()
        claim_json = json.loads(claim.model_dump_json())
        self.assertIsInstance(claim_json["claimed_amount"], str)
        self.assertEqual(claim_json["claimed_amount"], "42500.00")

        report = AssessmentReport(
            claim_id=claim.claim_id,
            claim_number=claim.claim_number,
            financial_calculation_status=FinancialCalculationStatus.CALCULATED,
            executive_summary="Exact decimal JSON serialization check.",
            claimed_amount=claim.claimed_amount,
            provisional_eligible_amount=Decimal("36125.50"),
            currency=claim.currency,
        )
        report_json = json.loads(report.model_dump_json())
        self.assertIsInstance(report_json["claimed_amount"], str)
        self.assertIsInstance(report_json["provisional_eligible_amount"], str)
        self.assertEqual(report_json["claimed_amount"], "42500.00")
        self.assertEqual(report_json["provisional_eligible_amount"], "36125.50")

        uncalculated_report = AssessmentReport(
            claim_id=claim.claim_id,
            claim_number=claim.claim_number,
            financial_calculation_status=FinancialCalculationStatus.NOT_CALCULATED,
            executive_summary="Uncalculated report leaves eligible amount null.",
            claimed_amount=claim.claimed_amount,
            currency=claim.currency,
        )
        uncalc_json = json.loads(uncalculated_report.model_dump_json())
        self.assertIsNone(uncalc_json["provisional_eligible_amount"])
        self.assertEqual(uncalc_json["financial_calculation_status"], "not_calculated")


if __name__ == "__main__":
    unittest.main()
