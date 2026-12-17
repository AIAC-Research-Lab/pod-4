"""Unit tests for Member 5 Anomaly Detection agent."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import unittest

from app.agents.anomaly_detection import run as anomaly_run
from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    Claim,
    Document,
    DocumentType,
    create_initial_claim_state,
)


def _sample_claim(claimed_amount: Decimal = Decimal("25000.00")) -> Claim:
    return Claim(
        claim_number="SYN-ANOM-001",
        policy_number="SYN-POL-900",
        patient_reference="SYN-PAT-900",
        hospital_name="Synthetic City Hospital",
        admission_date=date(2026, 10, 1),
        discharge_date=date(2026, 10, 4),
        claimed_amount=claimed_amount,
        currency="INR",
    )


class TestAnomalyDetectionAgent(unittest.IsolatedAsyncioTestCase):
    async def test_clean_claim_passes_without_anomalies(self) -> None:
        claim = _sample_claim(Decimal("15200.00"))
        bill_doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.HOSPITAL_BILL,
            file_name="bill_clean.pdf",
            storage_path=f"{claim.claim_id}/bill_clean.pdf",
            extracted_payload={"file_hash": "hash-bill-001"},
        )
        summary_doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.DISCHARGE_SUMMARY,
            file_name="discharge_clean.pdf",
            storage_path=f"{claim.claim_id}/discharge_clean.pdf",
            extracted_payload={"file_hash": "hash-discharge-001"},
        )
        state = create_initial_claim_state(claim=claim, documents=[bill_doc, summary_doc])
        state["extracted_documents"] = {
            str(bill_doc.document_id): {
                "invoice_number": "INV-2026-100",
                "stated_total": "15200.00",
                "admission_date": "2026-10-01",
                "discharge_date": "2026-10-04",
                "page_number": 1,
                "line_items": [
                    {
                        "description": "General Ward Room Rent",
                        "quantity": 3,
                        "unit_price": "3000.00",
                        "amount": "9000.00",
                        "service_date": "2026-10-02",
                        "page_number": 1,
                    },
                    {
                        "description": "CBC Lab Panel",
                        "quantity": 1,
                        "unit_price": "1200.00",
                        "amount": "1200.00",
                        "service_date": "2026-10-02",
                        "page_number": 1,
                    },
                    {
                        "description": "Physician Consultation",
                        "quantity": 2,
                        "unit_price": "2500.00",
                        "amount": "5000.00",
                        "service_date": "2026-10-03",
                        "page_number": 1,
                    },
                ],
            }
        }

        update = await anomaly_run(state)
        result = update["agent_statuses"][AgentName.ANOMALY_DETECTION]

        self.assertEqual(result.status, AgentExecutionStatus.COMPLETED)
        self.assertEqual(result.findings, [])
        self.assertEqual(update["anomaly_detection"]["signals_count"], 0)
        self.assertEqual(
            update["anomaly_detection"]["fraud_determination"],
            "prohibited_human_review_only",
        )

    async def test_detects_all_six_anomaly_categories_with_evidence(self) -> None:
        claim = _sample_claim(Decimal("30000.00"))
        doc1 = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.HOSPITAL_BILL,
            file_name="bill_part1.pdf",
            storage_path=f"{claim.claim_id}/bill_part1.pdf",
            extracted_payload={"file_hash": "sha256-identical"},
        )
        doc2 = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.HOSPITAL_BILL,
            file_name="bill_part2.pdf",
            storage_path=f"{claim.claim_id}/bill_part2.pdf",
            extracted_payload={"file_hash": "sha256-identical"},
        )
        state = create_initial_claim_state(claim=claim, documents=[doc1, doc2])
        state["extracted_documents"] = {
            str(doc1.document_id): {
                "invoice_number": "INV-DUP-99",
                "stated_total": "20000.00",
                "admission_date": "2026-09-29",  # Conflicts with claim 2026-10-01
                "page_number": 1,
                "line_items": [
                    {
                        "description": "CBC Panel",
                        "quantity": 1,
                        "unit_price": "1200.00",
                        "amount": "1200.00",
                        "service_date": "2026-10-02",
                        "page_number": 1,
                    },
                    {
                        "description": "CBC Panel",
                        "quantity": 1,
                        "unit_price": "1200.00",
                        "amount": "1200.00",
                        "service_date": "2026-10-02",
                        "page_number": 1,
                    },
                    {
                        "description": "Pharmacy Kit",
                        "quantity": 2,
                        "unit_price": "500.00",
                        "amount": "1500.00",  # qty*unit_price=1000 != 1500
                        "service_date": "2026-10-08",  # Outside discharge_date 2026-10-04
                        "page_number": 2,
                    },
                    {
                        "description": "Credit Adjustment",
                        "amount": "-200.00",  # Negative amount
                        "service_date": "2026-10-02",
                        "page_number": 2,
                    },
                ],
            },
            str(doc2.document_id): {
                "invoice_number": "INV-DUP-99",  # Repeated invoice number
                "stated_total": "5000.00",
                "page_number": 1,
                "line_items": [
                    {
                        "description": "Ward Charges",
                        "amount": "5000.00",
                        "service_date": "2026-10-02",
                        "page_number": 1,
                    }
                ],
            },
        }

        update = await anomaly_run(state)
        result = update["agent_statuses"][AgentName.ANOMALY_DETECTION]
        categories = {f.category for f in result.findings}

        self.assertEqual(result.status, AgentExecutionStatus.COMPLETED_WITH_WARNINGS)
        self.assertIn("duplicate_document_hash", categories)
        self.assertIn("repeated_invoice_number", categories)
        self.assertIn("conflicting_invoice_total", categories)
        self.assertIn("date_inconsistency", categories)
        self.assertIn("repeated_bill_item", categories)
        self.assertIn("amount_validation_rule", categories)

        # Ensure every finding respects evidence grounding & never declares fraud
        for finding in result.findings:
            self.assertTrue(
                finding.supporting_evidence or (finding.uncertainty_note and len(finding.uncertainty_note) >= 10)
            )
            self.assertNotIn("confirmed fraud", finding.description.lower())

        self.assertEqual(
            update["anomaly_detection"]["fraud_determination"],
            "prohibited_human_review_only",
        )
        self.assertEqual(
            update["anomaly_detection"]["repeated_invoice_numbers"], ["INV-DUP-99"]
        )
        self.assertEqual(len(update["anomaly_detection"]["duplicate_hashes"]), 1)

    async def test_invalid_and_malformed_inputs_do_not_crash(self) -> None:
        claim = _sample_claim(Decimal("10000.00"))
        doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.HOSPITAL_BILL,
            file_name="noisy_ocr.pdf",
            storage_path=f"{claim.claim_id}/noisy_ocr.pdf",
        )
        state = create_initial_claim_state(claim=claim, documents=[doc])
        state["extracted_documents"] = {
            str(doc.document_id): {
                "stated_total": "not-a-number",
                "admission_date": "invalid-date",
                "line_items": [
                    "malformed-entry",
                    {
                        "description": "Ambiguous Item",
                        "amount": "N/A",
                        "quantity": "bad",
                        "service_date": "99-99-9999",
                    },
                ],
            }
        }

        update = await anomaly_run(state)
        result = update["agent_statuses"][AgentName.ANOMALY_DETECTION]
        self.assertEqual(result.status, AgentExecutionStatus.COMPLETED_WITH_WARNINGS)
        self.assertTrue(update["anomaly_detection"]["unresolved_items"])

    async def test_empty_and_mock_upstream_edge_case_marks_unresolved(self) -> None:
        claim = _sample_claim()
        state = create_initial_claim_state(claim=claim, documents=[])
        state["extracted_documents"] = {"mock_mode": True, "documents": []}

        update = await anomaly_run(state)
        result = update["agent_statuses"][AgentName.ANOMALY_DETECTION]
        self.assertEqual(result.status, AgentExecutionStatus.COMPLETED_WITH_WARNINGS)
        self.assertEqual(result.findings, [])
        self.assertTrue(update["anomaly_detection"]["unresolved_items"])


if __name__ == "__main__":
    unittest.main()
