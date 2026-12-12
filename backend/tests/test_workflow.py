"""Comprehensive Stage 4 tests for LangGraph workflow hardening and mock agents."""

import asyncio
from datetime import date
from decimal import Decimal
import unittest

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
    EvidenceReference,
    FinancialCalculationStatus,
    Finding,
    FindingSeverity,
)


def _sample_claim() -> Claim:
    return Claim(
        claim_number="SYN-WF-001",
        policy_number="SYN-POL-777",
        patient_reference="SYN-PAT-777",
        hospital_name="Synthetic Metro Hospital",
        admission_date=date(2026, 10, 10),
        discharge_date=date(2026, 10, 14),
        claimed_amount=Decimal("52000.00"),
        currency="INR",
    )


def _sample_documents(claim: Claim) -> list[Document]:
    return [
        Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.HOSPITAL_BILL,
            file_name="synthetic_bill.pdf",
            storage_path=f"{claim.claim_id}/synthetic_bill.pdf",
        ),
        Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.POLICY_DOCUMENT,
            file_name="synthetic_policy.pdf",
            storage_path=f"{claim.claim_id}/synthetic_policy.pdf",
        ),
    ]


class TestStage4WorkflowAndMocks(unittest.IsolatedAsyncioTestCase):
    async def test_default_mock_agents_label_synthetic_data_and_do_not_fabricate(
        self,
    ) -> None:
        claim = _sample_claim()
        docs = _sample_documents(claim)

        updated_claim, final_state = await run_claim_assessment(claim, docs)
        report = final_state["assessment_report"]
        assert report is not None

        self.assertEqual(updated_claim.status, ClaimStatus.PENDING_HUMAN_REVIEW)
        self.assertEqual(report.assessment_outcome, AssessmentOutcome.COMPLETED)
        self.assertEqual(
            report.financial_calculation_status,
            FinancialCalculationStatus.NOT_CALCULATED,
        )
        # Uncalculated amount must be None, never 0.00
        self.assertIsNone(report.provisional_eligible_amount)
        self.assertEqual(report.findings, [])
        self.assertTrue(report.requires_human_review)
        self.assertEqual(report.advisory_status, "pending_human_review")
        self.assertTrue(report.unresolved_items)

        for agent_name in AgentName:
            self.assertIn(agent_name, final_state["agent_statuses"])
            res = final_state["agent_statuses"][agent_name]
            self.assertTrue(res.data.get("mock_mode"))
            self.assertTrue(res.data.get("synthetic_fixture"))

    async def test_execution_order_and_parallel_state_merge_without_overwrite(
        self,
    ) -> None:
        claim = _sample_claim()
        docs = _sample_documents(claim)
        events: list[tuple[str, str]] = []
        active_parallel: set[str] = set()
        saw_concurrent_overlap = False

        async def doc_runner(state: ClaimState) -> dict:
            events.append(("start", "document_intelligence"))
            events.append(("end", "document_intelligence"))
            return {
                "extracted_documents": {"doc_ids": [str(d.document_id) for d in state["documents"]]},
                "agent_statuses": {
                    AgentName.DOCUMENT_INTELLIGENCE: AgentResult(
                        agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Extracted docs.",
                    )
                },
                "warnings": ["doc_warning"],
            }

        async def policy_runner(_state: ClaimState) -> dict:
            nonlocal saw_concurrent_overlap
            events.append(("start", "policy_interpretation"))
            active_parallel.add("policy_interpretation")
            await asyncio.sleep(0.03)
            if "medical_verification" in active_parallel:
                saw_concurrent_overlap = True
            active_parallel.discard("policy_interpretation")
            events.append(("end", "policy_interpretation"))
            return {
                "policy_interpretation": {"copay_pct": 10},
                "agent_statuses": {
                    AgentName.POLICY_INTERPRETATION: AgentResult(
                        agent_name=AgentName.POLICY_INTERPRETATION,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Policy interpreted.",
                    )
                },
                "warnings": ["policy_warning"],
            }

        async def medical_runner(_state: ClaimState) -> dict:
            nonlocal saw_concurrent_overlap
            events.append(("start", "medical_verification"))
            active_parallel.add("medical_verification")
            await asyncio.sleep(0.03)
            if "policy_interpretation" in active_parallel:
                saw_concurrent_overlap = True
            active_parallel.discard("medical_verification")
            events.append(("end", "medical_verification"))
            return {
                "medical_verification": {"stay_days": 4},
                "agent_statuses": {
                    AgentName.MEDICAL_VERIFICATION: AgentResult(
                        agent_name=AgentName.MEDICAL_VERIFICATION,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Medical verified.",
                    )
                },
                "warnings": ["medical_warning"],
            }

        async def anomaly_runner(state: ClaimState) -> dict:
            events.append(("start", "anomaly_detection"))
            # Both parallel branches must already be merged before anomaly runs
            self.assertEqual(state["policy_interpretation"], {"copay_pct": 10})
            self.assertEqual(state["medical_verification"], {"stay_days": 4})
            events.append(("end", "anomaly_detection"))
            return {
                "anomaly_detection": {"anomalies_checked": True},
                "agent_statuses": {
                    AgentName.ANOMALY_DETECTION: AgentResult(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Anomaly scan complete.",
                    )
                },
            }

        async def expense_runner(_state: ClaimState) -> dict:
            events.append(("start", "expense_assessment"))
            events.append(("end", "expense_assessment"))
            return {
                "expense_assessment": {
                    "calculation_status": "calculated",
                    "provisional_eligible_amount": "46800.00",
                },
                "agent_statuses": {
                    AgentName.EXPENSE_ASSESSMENT: AgentResult(
                        agent_name=AgentName.EXPENSE_ASSESSMENT,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Deterministic calculation complete.",
                    )
                },
            }

        updated_claim, final_state = await run_claim_assessment(
            claim,
            docs,
            agent_runners={
                AgentName.DOCUMENT_INTELLIGENCE: doc_runner,
                AgentName.POLICY_INTERPRETATION: policy_runner,
                AgentName.MEDICAL_VERIFICATION: medical_runner,
                AgentName.ANOMALY_DETECTION: anomaly_runner,
                AgentName.EXPENSE_ASSESSMENT: expense_runner,
            },
        )

        self.assertTrue(saw_concurrent_overlap)
        doc_end = events.index(("end", "document_intelligence"))
        pol_start = events.index(("start", "policy_interpretation"))
        med_start = events.index(("start", "medical_verification"))
        pol_end = events.index(("end", "policy_interpretation"))
        med_end = events.index(("end", "medical_verification"))
        anom_start = events.index(("start", "anomaly_detection"))
        anom_end = events.index(("end", "anomaly_detection"))
        exp_start = events.index(("start", "expense_assessment"))

        self.assertLess(doc_end, pol_start)
        self.assertLess(doc_end, med_start)
        self.assertLess(pol_end, anom_start)
        self.assertLess(med_end, anom_start)
        self.assertLess(anom_end, exp_start)

        # Parallel warnings and agent_statuses were both merged without overwrite
        self.assertEqual(
            set(final_state["warnings"]),
            {"doc_warning", "policy_warning", "medical_warning"},
        )
        self.assertEqual(set(final_state["agent_statuses"].keys()), set(AgentName))
        self.assertEqual(updated_claim.status, ClaimStatus.PENDING_HUMAN_REVIEW)
        self.assertEqual(
            final_state["assessment_report"].provisional_eligible_amount,
            Decimal("46800.00"),
        )
        self.assertEqual(
            final_state["assessment_report"].financial_calculation_status,
            FinancialCalculationStatus.CALCULATED,
        )

    async def test_root_dependency_failure_blocks_downstream_and_marks_failed(
        self,
    ) -> None:
        claim = _sample_claim()
        docs = _sample_documents(claim)

        async def broken_doc_agent(_state: ClaimState) -> dict:
            raise RuntimeError("PDF parser crashed on corrupt input")

        downstream_called = False

        async def downstream_spy(_state: ClaimState) -> dict:
            nonlocal downstream_called
            downstream_called = True
            return {}

        updated_claim, final_state = await run_claim_assessment(
            claim,
            docs,
            agent_runners={
                AgentName.DOCUMENT_INTELLIGENCE: broken_doc_agent,
                AgentName.POLICY_INTERPRETATION: downstream_spy,
                AgentName.MEDICAL_VERIFICATION: downstream_spy,
                AgentName.ANOMALY_DETECTION: downstream_spy,
                AgentName.EXPENSE_ASSESSMENT: downstream_spy,
            },
        )

        self.assertFalse(downstream_called)
        self.assertEqual(updated_claim.status, ClaimStatus.FAILED)

        report = final_state["assessment_report"]
        assert report is not None
        self.assertEqual(report.assessment_outcome, AssessmentOutcome.FAILED)
        self.assertEqual(
            report.financial_calculation_status,
            FinancialCalculationStatus.NOT_CALCULATED,
        )
        self.assertIsNone(report.provisional_eligible_amount)
        self.assertEqual(
            final_state["agent_statuses"][AgentName.DOCUMENT_INTELLIGENCE].status,
            AgentExecutionStatus.FAILED,
        )
        for downstream in (
            AgentName.POLICY_INTERPRETATION,
            AgentName.MEDICAL_VERIFICATION,
            AgentName.ANOMALY_DETECTION,
            AgentName.EXPENSE_ASSESSMENT,
        ):
            res = final_state["agent_statuses"][downstream]
            self.assertEqual(res.status, AgentExecutionStatus.SKIPPED)
            self.assertTrue(res.errors)

    async def test_partial_failure_preserves_successful_results_and_evidence(
        self,
    ) -> None:
        claim = _sample_claim()
        docs = _sample_documents(claim)
        policy_doc_id = docs[1].document_id

        policy_finding = Finding(
            agent_name=AgentName.POLICY_INTERPRETATION,
            category="copay_clause",
            description="Policy specifies a 10% co-pay on general ward charges.",
            severity=FindingSeverity.LOW,
            supporting_evidence=[
                EvidenceReference(
                    document_id=policy_doc_id,
                    document_name="synthetic_policy.pdf",
                    page_number=3,
                    section="Co-Payment",
                    quote="Insured bears 10% co-payment per eligible claim.",
                )
            ],
            source_document="synthetic_policy.pdf",
            source_document_id=policy_doc_id,
            page_reference=3,
            confidence=0.95,
        )

        async def policy_with_finding(_state: ClaimState) -> dict:
            return {
                "policy_interpretation": {"copay_pct": 10},
                "agent_statuses": {
                    AgentName.POLICY_INTERPRETATION: AgentResult(
                        agent_name=AgentName.POLICY_INTERPRETATION,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Extracted co-pay rule with evidence.",
                        findings=[policy_finding],
                        confidence=0.95,
                    )
                },
            }

        async def failing_medical(_state: ClaimState) -> dict:
            raise ValueError("Missing discharge summary text")

        updated_claim, final_state = await run_claim_assessment(
            claim,
            docs,
            agent_runners={
                AgentName.POLICY_INTERPRETATION: policy_with_finding,
                AgentName.MEDICAL_VERIFICATION: failing_medical,
            },
        )

        # Essential agent failed -> claim is not completed
        self.assertEqual(updated_claim.status, ClaimStatus.FAILED)

        report = final_state["assessment_report"]
        assert report is not None
        self.assertEqual(
            report.assessment_outcome, AssessmentOutcome.PARTIALLY_COMPLETED
        )
        self.assertEqual(
            report.financial_calculation_status,
            FinancialCalculationStatus.NOT_CALCULATED,
        )
        self.assertIsNone(report.provisional_eligible_amount)

        # Successful policy finding and its EvidenceReference are preserved
        self.assertEqual(len(report.findings), 1)
        self.assertEqual(report.findings[0].supporting_evidence[0].page_number, 3)
        self.assertEqual(
            report.agent_results[AgentName.POLICY_INTERPRETATION].status,
            AgentExecutionStatus.COMPLETED,
        )
        self.assertEqual(
            report.agent_results[AgentName.MEDICAL_VERIFICATION].status,
            AgentExecutionStatus.FAILED,
        )
        # Downstream agents explicitly blocked with dependency errors
        self.assertEqual(
            report.agent_results[AgentName.ANOMALY_DETECTION].status,
            AgentExecutionStatus.SKIPPED,
        )
        self.assertEqual(
            report.agent_results[AgentName.EXPENSE_ASSESSMENT].status,
            AgentExecutionStatus.SKIPPED,
        )
        self.assertTrue(report.unresolved_items)
        self.assertTrue(report.errors)

    async def test_report_aggregation_preserves_evidence_warnings_and_no_fraud_inference(
        self,
    ) -> None:
        claim = _sample_claim()
        docs = _sample_documents(claim)
        bill_doc_id = docs[0].document_id

        anomaly_finding = Finding(
            agent_name=AgentName.ANOMALY_DETECTION,
            category="duplicate_charge_signal",
            description="Two identically priced pathology charges appear on the same date.",
            severity=FindingSeverity.MEDIUM,
            supporting_evidence=[
                EvidenceReference(
                    document_id=bill_doc_id,
                    document_name="synthetic_bill.pdf",
                    page_number=2,
                    section="Lab Charges",
                    quote="CBC Panel - 1200.00 (listed twice on 2026-10-11)",
                )
            ],
            source_document="synthetic_bill.pdf",
            source_document_id=bill_doc_id,
            page_reference=2,
            uncertainty_note="Could be two legitimate repeat tests ordered on the same day.",
        )

        async def anomaly_with_signal(_state: ClaimState) -> dict:
            return {
                "anomaly_detection": {
                    "signals_count": 1,
                    "unresolved_items": ["Confirm with lab log whether repeat CBC was ordered."],
                },
                "agent_statuses": {
                    AgentName.ANOMALY_DETECTION: AgentResult(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
                        summary="Flagged 1 explainable billing signal for human review.",
                        findings=[anomaly_finding],
                        data={
                            "unresolved_items": [
                                "Confirm with lab log whether repeat CBC was ordered."
                            ]
                        },
                        warnings=["Repeat lab charge requires human verification."],
                    )
                },
                "warnings": ["Repeat lab charge requires human verification."],
            }

        async def calculated_expense(_state: ClaimState) -> dict:
            return {
                "expense_assessment": {
                    "calculation_status": "calculated",
                    "provisional_eligible_amount": "45000.00",
                    "deductions": [{"reason": "Co-pay", "amount": "7000.00"}],
                },
                "agent_statuses": {
                    AgentName.EXPENSE_ASSESSMENT: AgentResult(
                        agent_name=AgentName.EXPENSE_ASSESSMENT,
                        status=AgentExecutionStatus.COMPLETED,
                        summary="Calculated deterministic provisional eligible expense.",
                        data={"provisional_eligible_amount": "45000.00"},
                    )
                },
            }

        updated_claim, final_state = await run_claim_assessment(
            claim,
            docs,
            agent_runners={
                AgentName.ANOMALY_DETECTION: anomaly_with_signal,
                AgentName.EXPENSE_ASSESSMENT: calculated_expense,
            },
        )

        self.assertEqual(updated_claim.status, ClaimStatus.PENDING_HUMAN_REVIEW)
        report = final_state["assessment_report"]
        assert report is not None
        self.assertEqual(report.assessment_outcome, AssessmentOutcome.COMPLETED)
        self.assertEqual(
            report.financial_calculation_status,
            FinancialCalculationStatus.CALCULATED,
        )
        self.assertEqual(report.provisional_eligible_amount, Decimal("45000.00"))
        self.assertTrue(report.requires_human_review)
        self.assertEqual(report.advisory_status, "pending_human_review")
        self.assertIn("never constitute a fraud determination", report.executive_summary.lower())
        self.assertEqual(len(report.findings), 1)
        self.assertEqual(
            report.findings[0].supporting_evidence[0].quote,
            "CBC Panel - 1200.00 (listed twice on 2026-10-11)",
        )
        self.assertIn("Repeat lab charge requires human verification.", report.warnings)
        self.assertTrue(
            any("repeat cbc" in item.lower() for item in report.unresolved_items)
        )
        self.assertTrue(
            any("repeat tests" in item.lower() for item in report.unresolved_items)
        )

    async def test_duplicate_workflow_executions_remain_isolated(self) -> None:
        claim = _sample_claim()
        docs = _sample_documents(claim)

        _, first_state = await run_claim_assessment(claim, docs)
        _, second_state = await run_claim_assessment(claim, docs)

        first_report = first_state["assessment_report"]
        second_report = second_state["assessment_report"]
        assert first_report is not None and second_report is not None

        self.assertEqual(len(first_report.warnings), len(second_report.warnings))
        self.assertEqual(
            len(first_report.unresolved_items), len(second_report.unresolved_items)
        )
        self.assertEqual(first_report.findings, second_report.findings)

    async def test_expense_failure_marks_financial_failed_and_preserves_upstream(
        self,
    ) -> None:
        claim = _sample_claim()
        docs = _sample_documents(claim)

        async def failing_expense(_state: ClaimState) -> dict:
            raise RuntimeError("Deterministic calculator error")

        updated_claim, final_state = await run_claim_assessment(
            claim,
            docs,
            agent_runners={AgentName.EXPENSE_ASSESSMENT: failing_expense},
        )

        self.assertEqual(updated_claim.status, ClaimStatus.FAILED)
        report = final_state["assessment_report"]
        assert report is not None
        self.assertEqual(
            report.assessment_outcome, AssessmentOutcome.PARTIALLY_COMPLETED
        )
        self.assertEqual(
            report.financial_calculation_status, FinancialCalculationStatus.FAILED
        )
        self.assertIsNone(report.provisional_eligible_amount)
        for upstream in (
            AgentName.DOCUMENT_INTELLIGENCE,
            AgentName.POLICY_INTERPRETATION,
            AgentName.MEDICAL_VERIFICATION,
            AgentName.ANOMALY_DETECTION,
        ):
            self.assertEqual(
                report.agent_results[upstream].status,
                AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
            )
        self.assertEqual(
            report.agent_results[AgentName.EXPENSE_ASSESSMENT].status,
            AgentExecutionStatus.FAILED,
        )


if __name__ == "__main__":
    unittest.main()
