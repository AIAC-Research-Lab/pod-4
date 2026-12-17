"""Unit and LangGraph integration tests for Member 5 Expense Assessment agent."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import unittest

from app.agents.anomaly_detection import run as anomaly_run
from app.agents.expense_assessment import run as expense_run
from app.graph import run_claim_assessment
from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    AssessmentOutcome,
    Claim,
    ClaimState,
    ClaimStatus,
    Document,
    DocumentType,
    FinancialCalculationStatus,
    create_initial_claim_state,
)


def _sample_claim(claimed_amount: Decimal = Decimal("50000.00")) -> Claim:
    return Claim(
        claim_number="SYN-EXP-001",
        policy_number="SYN-POL-2026",
        patient_reference="SYN-PAT-2026",
        hospital_name="Synthetic Care Hospital",
        admission_date=date(2026, 10, 1),
        discharge_date=date(2026, 10, 4),  # 3 days
        claimed_amount=claimed_amount,
        currency="INR",
    )


def _sample_bill_doc(claim: Claim) -> Document:
    return Document(
        claim_id=claim.claim_id,
        document_type=DocumentType.HOSPITAL_BILL,
        file_name="hospital_bill.pdf",
        storage_path=f"{claim.claim_id}/hospital_bill.pdf",
        extracted_payload={"file_hash": "hash-exp-bill-01"},
    )


class TestExpenseAssessmentAgent(unittest.IsolatedAsyncioTestCase):
    async def test_deterministic_expense_calculation_with_rules_and_deductions(
        self,
    ) -> None:
        claim = _sample_claim(Decimal("49000.00"))
        doc = _sample_bill_doc(claim)
        state = create_initial_claim_state(claim=claim, documents=[doc])
        state["extracted_documents"] = {
            str(doc.document_id): {
                "page_number": 1,
                "line_items": [
                    # Room rent: 15000 billed; 3 days * 3000/day = 9000 allowed -> -6000
                    {
                        "description": "Deluxe Private Room Rent",
                        "amount": "15000.00",
                        "quantity": 3,
                        "unit_price": "5000.00",
                        "service_date": "2026-10-01",
                        "page_number": 1,
                    },
                    # Diagnostics: 5000 + duplicate 2000 -> -2000 dup; sublimit 4000 -> -1000
                    {
                        "description": "MRI Brain Scan",
                        "amount": "3000.00",
                        "service_date": "2026-10-02",
                        "page_number": 1,
                    },
                    {
                        "description": "CBC & Liver Panel",
                        "amount": "2000.00",
                        "service_date": "2026-10-02",
                        "page_number": 1,
                    },
                    {
                        "description": "CBC & Liver Panel",
                        "amount": "2000.00",
                        "service_date": "2026-10-02",
                        "page_number": 1,
                    },
                    # Surgery: 20000 allowed
                    {
                        "description": "Laparoscopic Surgery Procedure",
                        "amount": "20000.00",
                        "service_date": "2026-10-02",
                        "page_number": 2,
                    },
                    # Policy exclusion keyword: cosmetic -> -5000
                    {
                        "description": "Optional Cosmetic Dressing",
                        "amount": "5000.00",
                        "service_date": "2026-10-03",
                        "page_number": 2,
                    },
                    # Non-medical excluded -> -2000
                    {
                        "description": "Admission Kit & Toiletries",
                        "amount": "2000.00",
                        "service_date": "2026-10-01",
                        "page_number": 2,
                    },
                ],
            }
        }
        state["policy_interpretation"] = {
            "source_document": "policy_schedule.pdf",
            "page_reference": 3,
            "room_rent_limit_per_day": "3000.00",
            "category_sublimits": {"diagnostics": "4000.00"},
            "exclusions": ["cosmetic"],
            "deductible_amount": "2000.00",
            "copay_percent": "10",
            "sum_insured": "300000.00",
        }

        # Math trace:
        # Gross = 15000 + 3000 + 2000 + 2000 + 20000 + 5000 + 2000 = 49000.00
        # Duplicate CBC (-2000) -> 47000
        # Non-medical (-2000) + Cosmetic exclusion (-5000) -> 40000
        # Room rent cap (9000 allowed vs 15000 -> -6000) -> 34000
        # Diagnostics sublimit (5000 eligible vs 4000 cap -> -1000) -> 33000
        # Deductible (-2000) -> 31000
        # Co-payment 10% of 31000 (-3100) -> 27900.00
        update = await expense_run(state)
        exp_data = update["expense_assessment"]
        result = update["agent_statuses"][AgentName.EXPENSE_ASSESSMENT]

        self.assertEqual(exp_data["calculation_status"], "calculated")
        self.assertEqual(exp_data["gross_billed_amount"], "49000.00")
        self.assertEqual(exp_data["provisional_eligible_amount"], "27900.00")
        self.assertEqual(exp_data["total_deductions"], "21100.00")
        self.assertEqual(exp_data["duplicate_items_deducted_count"], 1)
        self.assertEqual(exp_data["excluded_items_count"], 2)
        self.assertEqual(exp_data["stay_days"], 3)
        self.assertEqual(result.status, AgentExecutionStatus.COMPLETED_WITH_WARNINGS)
        self.assertGreaterEqual(len(result.findings), 6)

    async def test_proportionate_deduction_and_waiting_period_exclusion(self) -> None:
        claim = _sample_claim(Decimal("30000.00"))
        doc = _sample_bill_doc(claim)
        state = create_initial_claim_state(claim=claim, documents=[doc])
        state["extracted_documents"] = {
            str(doc.document_id): {
                "line_items": [
                    {"description": "Private Room Rent", "amount": "12000.00"},
                    {"description": "Surgeon Consultation", "amount": "8000.00"},
                ]
            }
        }
        state["policy_interpretation"] = {
            "room_rent_limit_per_day": "2000.00",  # 3 days * 2000 = 6000 (50% ratio)
            "proportionate_deduction_enabled": True,
        }

        update = await expense_run(state)
        # Room: 12000 -> 6000; Consultation: 8000 * 0.5 = 4000 -> total 10000.00
        self.assertEqual(
            update["expense_assessment"]["provisional_eligible_amount"], "10000.00"
        )

        # Waiting period exclusion brings eligible to 0.00 while preserving breakdown
        state["policy_interpretation"]["waiting_period_excluded"] = True
        waiting_update = await expense_run(state)
        self.assertEqual(
            waiting_update["expense_assessment"]["provisional_eligible_amount"], "0.00"
        )

    async def test_invalid_policy_and_negative_line_item_fail_cleanly(self) -> None:
        claim = _sample_claim(Decimal("5000.00"))
        doc = _sample_bill_doc(claim)
        state = create_initial_claim_state(claim=claim, documents=[doc])
        state["extracted_documents"] = {
            str(doc.document_id): {
                "line_items": [{"description": "Ward Rent", "amount": "5000.00"}]
            }
        }
        state["policy_interpretation"] = {"copay_percent": "150"}  # Invalid > 100%

        bad_policy_update = await expense_run(state)
        bad_res = bad_policy_update["agent_statuses"][AgentName.EXPENSE_ASSESSMENT]
        self.assertEqual(bad_res.status, AgentExecutionStatus.FAILED)
        self.assertEqual(
            bad_policy_update["expense_assessment"]["calculation_status"], "failed"
        )
        self.assertIsNone(
            bad_policy_update["expense_assessment"]["provisional_eligible_amount"]
        )

        # Negative line item -> failed calculation rather than bogus math
        state["policy_interpretation"] = {"copay_percent": "10"}
        state["extracted_documents"] = {
            str(doc.document_id): {
                "line_items": [{"description": "Refund Line", "amount": "-500.00"}]
            }
        }
        neg_update = await expense_run(state)
        self.assertEqual(
            neg_update["agent_statuses"][AgentName.EXPENSE_ASSESSMENT].status,
            AgentExecutionStatus.FAILED,
        )
        self.assertIsNone(
            neg_update["expense_assessment"]["provisional_eligible_amount"]
        )

    async def test_missing_items_and_incomplete_policy_edge_cases(self) -> None:
        claim = _sample_claim(Decimal("12000.00"))
        doc = _sample_bill_doc(claim)

        # Edge 1: Mock / missing line items -> not_calculated and None (never 0.00)
        empty_state = create_initial_claim_state(claim=claim, documents=[doc])
        empty_state["extracted_documents"] = {"mock_mode": True, "documents": []}
        empty_update = await expense_run(empty_state)
        self.assertEqual(
            empty_update["expense_assessment"]["calculation_status"], "not_calculated"
        )
        self.assertIsNone(
            empty_update["expense_assessment"]["provisional_eligible_amount"]
        )

        # Edge 2: Incomplete policy interpretation -> calculates gross covered items with warning
        partial_state = create_initial_claim_state(claim=claim, documents=[doc])
        partial_state["extracted_documents"] = {
            str(doc.document_id): {
                "line_items": [
                    {"description": "Diagnostic Lab Test", "amount": "4500.00"},
                    {"description": "Pharmacy Medicines", "amount": "7500.00"},
                ]
            }
        }
        partial_state["policy_interpretation"] = {}
        partial_update = await expense_run(partial_state)
        self.assertEqual(
            partial_update["expense_assessment"]["provisional_eligible_amount"],
            "12000.00",
        )
        self.assertTrue(partial_update["expense_assessment"]["unresolved_items"])

    async def test_langgraph_end_to_end_with_real_member5_agents(self) -> None:
        claim = _sample_claim(Decimal("22000.00"))
        doc = _sample_bill_doc(claim)

        async def doc_agent(_state: ClaimState) -> dict:
            return {
                "extracted_documents": {
                    str(doc.document_id): {
                        "invoice_number": "INV-SYN-2026",
                        "stated_total": "22000.00",
                        "page_number": 1,
                        "line_items": [
                            {
                                "description": "General Ward Bed",
                                "amount": "12000.00",
                                "service_date": "2026-10-02",
                                "page_number": 1,
                            },
                            {
                                "description": "Pathology Blood Test",
                                "amount": "5000.00",
                                "service_date": "2026-10-02",
                                "page_number": 1,
                            },
                            {
                                "description": "Pathology Blood Test",
                                "amount": "5000.00",
                                "service_date": "2026-10-02",
                                "page_number": 1,
                            },
                        ],
                    }
                },
                "agent_statuses": {
                    AgentName.DOCUMENT_INTELLIGENCE: AgentResult(
                        agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Extracted synthetic bill items.",
                    )
                },
            }

        async def policy_agent(_state: ClaimState) -> dict:
            return {
                "policy_interpretation": {
                    "room_rent_limit_per_day": "3000.00",
                    "copay_percent": "10",
                },
                "agent_statuses": {
                    AgentName.POLICY_INTERPRETATION: AgentResult(
                        agent_name=AgentName.POLICY_INTERPRETATION,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Extracted room cap and co-pay.",
                    )
                },
            }

        async def medical_agent(_state: ClaimState) -> dict:
            return {
                "medical_verification": {
                    "admission_date": "2026-10-01",
                    "discharge_date": "2026-10-04",
                    "stay_days": 3,
                },
                "agent_statuses": {
                    AgentName.MEDICAL_VERIFICATION: AgentResult(
                        agent_name=AgentName.MEDICAL_VERIFICATION,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Verified stay dates.",
                    )
                },
            }

        updated_claim, final_state = await run_claim_assessment(
            claim,
            [doc],
            agent_runners={
                AgentName.DOCUMENT_INTELLIGENCE: doc_agent,
                AgentName.POLICY_INTERPRETATION: policy_agent,
                AgentName.MEDICAL_VERIFICATION: medical_agent,
                AgentName.ANOMALY_DETECTION: anomaly_run,
                AgentName.EXPENSE_ASSESSMENT: expense_run,
            },
        )

        # Room: 12000 -> 9000 (-3000); Duplicate lab (-5000) -> 5000; Subtotal = 14000; 10% copay (-1400) = 12600.00
        self.assertEqual(updated_claim.status, ClaimStatus.PENDING_HUMAN_REVIEW)
        report = final_state["assessment_report"]
        assert report is not None
        self.assertEqual(report.assessment_outcome, AssessmentOutcome.COMPLETED)
        self.assertEqual(
            report.financial_calculation_status, FinancialCalculationStatus.CALCULATED
        )
        self.assertEqual(report.provisional_eligible_amount, Decimal("12600.00"))
        self.assertTrue(report.requires_human_review)
        self.assertTrue(
            any(f.agent_name == AgentName.ANOMALY_DETECTION for f in report.findings)
        )
        self.assertTrue(
            any(f.agent_name == AgentName.EXPENSE_ASSESSMENT for f in report.findings)
        )


if __name__ == "__main__":
    unittest.main()
