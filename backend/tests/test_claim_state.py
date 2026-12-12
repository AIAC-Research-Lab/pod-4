"""Unit and LangGraph integration tests for ClaimState."""

import unittest
from datetime import date
from decimal import Decimal

from langgraph.graph import END, START, StateGraph

from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    AssessmentReport,
    Claim,
    ClaimState,
    Document,
    DocumentType,
    FinancialCalculationStatus,
    create_initial_claim_state,
    merge_agent_statuses,
    merge_messages,
    validate_agent_state_update,
)


def _sample_claim() -> Claim:
    return Claim(
        claim_number="SYN-CLM-101",
        policy_number="SYN-POL-2001",
        patient_reference="SYN-PAT-3001",
        hospital_name="Synthetic Care Clinic",
        admission_date=date(2026, 11, 1),
        discharge_date=date(2026, 11, 3),
        claimed_amount=Decimal("18000.00"),
    )


class TestClaimStateHelpers(unittest.TestCase):
    def test_create_initial_claim_state_contains_all_required_keys(self) -> None:
        claim = _sample_claim()
        doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.DISCHARGE_SUMMARY,
            file_name="synthetic_discharge.pdf",
            storage_path=f"claims/{claim.claim_id}/synthetic_discharge.pdf",
        )
        state = create_initial_claim_state(claim=claim, documents=[doc])

        expected_keys = {
            "claim",
            "documents",
            "extracted_documents",
            "policy_interpretation",
            "medical_verification",
            "anomaly_detection",
            "expense_assessment",
            "agent_statuses",
            "warnings",
            "errors",
            "assessment_report",
        }
        self.assertEqual(set(state.keys()), expected_keys)
        self.assertEqual(state["claim"].claim_id, claim.claim_id)
        self.assertEqual(len(state["documents"]), 1)
        self.assertIsNone(state["assessment_report"])

    def test_merge_agent_statuses_and_messages(self) -> None:
        first = AgentResult(
            agent_name=AgentName.DOCUMENT_INTELLIGENCE,
            status=AgentExecutionStatus.COMPLETED,
            summary="Parsed 1 document.",
        )
        second = AgentResult(
            agent_name=AgentName.MEDICAL_VERIFICATION,
            status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
            summary="Verified stay dates with minor note.",
            warnings=["Discharge time missing on page 1."],
        )

        merged = merge_agent_statuses({AgentName.DOCUMENT_INTELLIGENCE: first}, {
            "medical_verification": second.model_dump()
        })
        self.assertEqual(set(merged.keys()), {
            AgentName.DOCUMENT_INTELLIGENCE,
            AgentName.MEDICAL_VERIFICATION,
        })

        with self.assertRaises(ValueError):
            merge_agent_statuses(merged, {AgentName.ANOMALY_DETECTION: second})

        combined_warnings = merge_messages(["Initial note"], ["  ", "Second note"])
        self.assertEqual(combined_warnings, ["Initial note", "Second note"])

    def test_validate_agent_state_update_enforces_boundaries(self) -> None:
        valid_result = AgentResult(
            agent_name=AgentName.POLICY_INTERPRETATION,
            status=AgentExecutionStatus.COMPLETED,
            summary="Policy limits extracted.",
        )
        validated = validate_agent_state_update(
            AgentName.POLICY_INTERPRETATION,
            {
                "policy_interpretation": {"co_pay_percent": 10},
                "agent_statuses": {AgentName.POLICY_INTERPRETATION: valid_result},
                "warnings": [],
            },
        )
        self.assertIn(AgentName.POLICY_INTERPRETATION, validated["agent_statuses"])

        # Unauthorized key for this agent
        with self.assertRaises(ValueError):
            validate_agent_state_update(
                AgentName.POLICY_INTERPRETATION,
                {
                    "expense_assessment": {"tampered": True},
                    "agent_statuses": {AgentName.POLICY_INTERPRETATION: valid_result},
                },
            )

        # Updating another agent's status
        other_result = AgentResult(
            agent_name=AgentName.EXPENSE_ASSESSMENT,
            status=AgentExecutionStatus.COMPLETED,
            summary="Unauthorized.",
        )
        with self.assertRaises(ValueError):
            validate_agent_state_update(
                AgentName.POLICY_INTERPRETATION,
                {
                    "policy_interpretation": {},
                    "agent_statuses": {AgentName.EXPENSE_ASSESSMENT: other_result},
                },
            )


class TestClaimStateWithLangGraph(unittest.IsolatedAsyncioTestCase):
    async def test_langgraph_parallel_fanout_and_join_with_claim_state(self) -> None:
        async def doc_node(state: ClaimState) -> dict:
            res = AgentResult(
                agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                status=AgentExecutionStatus.COMPLETED,
                summary="Extracted synthetic claim documents.",
            )
            return validate_agent_state_update(
                AgentName.DOCUMENT_INTELLIGENCE,
                {
                    "extracted_documents": {"doc_count": len(state["documents"])},
                    "agent_statuses": {AgentName.DOCUMENT_INTELLIGENCE: res},
                },
            )

        async def policy_node(state: ClaimState) -> dict:
            res = AgentResult(
                agent_name=AgentName.POLICY_INTERPRETATION,
                status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
                summary="Policy parsed.",
                warnings=["Sub-limit table uses synthetic defaults."],
            )
            return validate_agent_state_update(
                AgentName.POLICY_INTERPRETATION,
                {
                    "policy_interpretation": {"copay_percent": 10},
                    "agent_statuses": {AgentName.POLICY_INTERPRETATION: res},
                    "warnings": ["Sub-limit table uses synthetic defaults."],
                },
            )

        async def medical_node(state: ClaimState) -> dict:
            res = AgentResult(
                agent_name=AgentName.MEDICAL_VERIFICATION,
                status=AgentExecutionStatus.COMPLETED,
                summary="Clinical consistency verified.",
            )
            return validate_agent_state_update(
                AgentName.MEDICAL_VERIFICATION,
                {
                    "medical_verification": {"dates_consistent": True},
                    "agent_statuses": {AgentName.MEDICAL_VERIFICATION: res},
                    "warnings": ["Minor handwriting note on prescription."],
                },
            )

        async def anomaly_node(state: ClaimState) -> dict:
            has_both = bool(
                state["policy_interpretation"] and state["medical_verification"]
            )
            res = AgentResult(
                agent_name=AgentName.ANOMALY_DETECTION,
                status=AgentExecutionStatus.COMPLETED,
                summary="Checked anomalies after parallel policy & medical steps.",
                data={"upstream_ready": has_both},
            )
            return validate_agent_state_update(
                AgentName.ANOMALY_DETECTION,
                {
                    "anomaly_detection": {"upstream_ready": has_both},
                    "agent_statuses": {AgentName.ANOMALY_DETECTION: res},
                },
            )

        async def expense_node(state: ClaimState) -> dict:
            res = AgentResult(
                agent_name=AgentName.EXPENSE_ASSESSMENT,
                status=AgentExecutionStatus.COMPLETED,
                summary="Computed deterministic provisional eligible amount.",
            )
            return validate_agent_state_update(
                AgentName.EXPENSE_ASSESSMENT,
                {
                    "expense_assessment": {"provisional_eligible_amount": "15000.00"},
                    "agent_statuses": {AgentName.EXPENSE_ASSESSMENT: res},
                },
            )

        async def report_node(state: ClaimState) -> dict:
            claim = state["claim"]
            report = AssessmentReport(
                claim_id=claim.claim_id,
                claim_number=claim.claim_number,
                financial_calculation_status=FinancialCalculationStatus.CALCULATED,
                executive_summary="StateGraph compatibility verified.",
                agent_results=state["agent_statuses"],
                claimed_amount=claim.claimed_amount,
                provisional_eligible_amount=Decimal(
                    state["expense_assessment"]["provisional_eligible_amount"]
                ),
                warnings=state["warnings"],
                errors=state["errors"],
            )
            return {"assessment_report": report}

        builder = StateGraph(ClaimState)
        builder.add_node("document_intelligence", doc_node)
        builder.add_node("policy_interpretation", policy_node)
        builder.add_node("medical_verification", medical_node)
        builder.add_node("anomaly_detection", anomaly_node)
        builder.add_node("expense_assessment", expense_node)
        builder.add_node("report_aggregator", report_node)

        builder.add_edge(START, "document_intelligence")
        builder.add_edge("document_intelligence", "policy_interpretation")
        builder.add_edge("document_intelligence", "medical_verification")
        builder.add_edge("policy_interpretation", "anomaly_detection")
        builder.add_edge("medical_verification", "anomaly_detection")
        builder.add_edge("anomaly_detection", "expense_assessment")
        builder.add_edge("expense_assessment", "report_aggregator")
        builder.add_edge("report_aggregator", END)

        graph = builder.compile()
        initial_state = create_initial_claim_state(claim=_sample_claim())
        final_state = await graph.ainvoke(initial_state)

        self.assertEqual(
            set(final_state["agent_statuses"].keys()),
            {
                AgentName.DOCUMENT_INTELLIGENCE,
                AgentName.POLICY_INTERPRETATION,
                AgentName.MEDICAL_VERIFICATION,
                AgentName.ANOMALY_DETECTION,
                AgentName.EXPENSE_ASSESSMENT,
            },
        )
        self.assertTrue(final_state["anomaly_detection"]["upstream_ready"])
        self.assertEqual(len(final_state["warnings"]), 2)
        self.assertIsNotNone(final_state["assessment_report"])
        self.assertTrue(final_state["assessment_report"].requires_human_review)
        self.assertEqual(
            final_state["assessment_report"].provisional_eligible_amount,
            Decimal("15000.00"),
        )


if __name__ == "__main__":
    unittest.main()
