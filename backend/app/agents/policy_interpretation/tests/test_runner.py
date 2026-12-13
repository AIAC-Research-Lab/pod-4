"""Unit tests for the Policy Interpretation agent runner."""

from copy import deepcopy
from datetime import date
from decimal import Decimal
import unittest
from uuid import uuid4

from app.agents.policy_interpretation import (
    create_policy_interpretation_runner,
    run,
)
from app.core.config import Settings
from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    Claim,
    Document,
    DocumentType,
    create_initial_claim_state,
    merge_agent_statuses,
    merge_messages,
    validate_agent_state_update,
)


def _sample_claim() -> Claim:
    return Claim(
        claim_number="SYN-CLM-2026-101",
        policy_number="SYN-POL-500",
        patient_reference="SYN-PAT-500",
        hospital_name="Synthetic Metro Hospital",
        admission_date=date(2026, 10, 1),
        discharge_date=date(2026, 10, 5),
        claimed_amount=Decimal("45000.00"),
        currency="INR",
    )


class TestPolicyInterpretationRunner(unittest.IsolatedAsyncioTestCase):
    async def test_successful_run_does_not_mutate_state_and_passes_contract(
        self,
    ) -> None:
        claim = _sample_claim()
        policy_doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.POLICY_DOCUMENT,
            file_name="synthetic_policy.pdf",
            storage_path=f"{claim.claim_id}/synthetic_policy.pdf",
        )
        bill_doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.HOSPITAL_BILL,
            file_name="synthetic_bill.pdf",
            storage_path=f"{claim.claim_id}/synthetic_bill.pdf",
        )
        state = create_initial_claim_state(claim, [policy_doc, bill_doc])
        state["extracted_documents"] = {
            str(policy_doc.document_id): {
                "document_id": str(policy_doc.document_id),
                "file_name": "synthetic_policy.pdf",
                "document_type": "policy_document",
                "status": "parsed",
                "policy_clauses": [
                    {
                        "clause_type": "room_rent_limit",
                        "section_title": {
                            "value": "Section 3.1: Room Rent",
                            "status": "extracted",
                        },
                        "clause_text": "Single private room rent capped at INR 5,000 per day; ICU at INR 10,000 per day.",
                        "numeric_values_raw": ["INR 5,000", "INR 10,000"],
                        "evidence": {
                            "document_id": str(policy_doc.document_id),
                            "document_name": "synthetic_policy.pdf",
                            "page_number": 2,
                            "section": "Section 3.1: Room Rent",
                            "quote": "Single private room rent capped at INR 5,000 per day; ICU at INR 10,000 per day.",
                        },
                        "provenance": {"extraction_method": "pymupdf", "ocr_confidence": None},
                    },
                    {
                        "clause_type": "copayment",
                        "section_title": {
                            "value": "Section 4.1: Co-payment",
                            "status": "extracted",
                        },
                        "clause_text": "A 10% co-payment applies to all admissible claims.",
                        "numeric_values_raw": ["10%"],
                        "evidence": {
                            "document_id": str(policy_doc.document_id),
                            "document_name": "synthetic_policy.pdf",
                            "page_number": 3,
                            "section": "Section 4.1: Co-payment",
                            "quote": "A 10% co-payment applies to all admissible claims.",
                        },
                        "provenance": {"extraction_method": "pymupdf", "ocr_confidence": None},
                    },
                ],
                "pages": [
                    {
                        "page_number": 1,
                        "text": (
                            "Section 1.1: Coverage\n"
                            "Covers medically necessary inpatient hospitalisation up to Sum Insured INR 500,000."
                        ),
                    }
                ],
            },
            str(bill_doc.document_id): {
                "document_id": str(bill_doc.document_id),
                "file_name": "synthetic_bill.pdf",
                "document_type": "hospital_bill",
                "status": "parsed",
                "diagnoses": [
                    {
                        "name": {"value": "Acute Appendicitis", "status": "extracted"}
                    }
                ],
            },
        }
        snapshot_extracted = deepcopy(state["extracted_documents"])
        snapshot_docs = list(state["documents"])

        runner = create_policy_interpretation_runner(
            settings=Settings(llm_api_key="", llm_model="")
        )
        update = await runner(state)

        # Input state must not be mutated
        self.assertEqual(state["extracted_documents"], snapshot_extracted)
        self.assertEqual(state["documents"], snapshot_docs)
        self.assertEqual(state["policy_interpretation"], {})

        # Only allowed ClaimState keys returned
        self.assertEqual(
            set(update.keys()),
            {"policy_interpretation", "agent_statuses", "warnings", "errors"},
        )
        validate_agent_state_update(AgentName.POLICY_INTERPRETATION, update)

        agent_result = update["agent_statuses"][AgentName.POLICY_INTERPRETATION]
        self.assertEqual(agent_result.status, AgentExecutionStatus.COMPLETED)
        self.assertGreaterEqual(len(agent_result.findings), 3)

        payload = update["policy_interpretation"]
        self.assertEqual(payload["interpretation_status"], "interpreted")
        self.assertTrue(payload["coverage_rules_interpreted"])
        self.assertEqual(payload["room_rent_limits"][0]["daily_limit_amount"], "5000")
        self.assertEqual(payload["copayments"][0]["percentage"], "10")
        self.assertEqual(payload["coverage_rules"][0]["sum_insured"], "500000")

    async def test_invalid_state_missing_claim_returns_failed_result(self) -> None:
        update = await run({})  # type: ignore[arg-type]
        validate_agent_state_update(AgentName.POLICY_INTERPRETATION, update)
        agent_result = update["agent_statuses"][AgentName.POLICY_INTERPRETATION]
        self.assertEqual(agent_result.status, AgentExecutionStatus.FAILED)
        self.assertTrue(agent_result.errors)
        self.assertTrue(update["errors"])

    async def test_edge_cases_missing_unreadable_and_incomplete_policy(self) -> None:
        claim = _sample_claim()
        runner = create_policy_interpretation_runner(
            settings=Settings(llm_api_key="", llm_model="")
        )

        # 1. Missing policy document
        state_missing = create_initial_claim_state(claim, [])
        res_missing = await runner(state_missing)
        validate_agent_state_update(AgentName.POLICY_INTERPRETATION, res_missing)
        self.assertEqual(
            res_missing["policy_interpretation"]["interpretation_status"],
            "missing_policy",
        )
        self.assertFalse(
            res_missing["policy_interpretation"]["coverage_rules_interpreted"]
        )
        status_missing = res_missing["agent_statuses"][AgentName.POLICY_INTERPRETATION]
        self.assertEqual(
            status_missing.status, AgentExecutionStatus.COMPLETED_WITH_WARNINGS
        )
        self.assertTrue(status_missing.findings[0].uncertainty_note)

        # 2. Unreadable policy document
        pol_id = uuid4()
        state_unreadable = create_initial_claim_state(claim, [])
        state_unreadable["extracted_documents"] = {
            str(pol_id): {
                "document_id": str(pol_id),
                "file_name": "blank_scan.pdf",
                "document_type": "policy_document",
                "status": "unreadable",
                "pages": [],
            }
        }
        res_unreadable = await runner(state_unreadable)
        validate_agent_state_update(AgentName.POLICY_INTERPRETATION, res_unreadable)
        self.assertEqual(
            res_unreadable["policy_interpretation"]["interpretation_status"],
            "unreadable_policy",
        )
        self.assertEqual(
            res_unreadable["agent_statuses"][AgentName.POLICY_INTERPRETATION].status,
            AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
        )

        # 3. Incomplete policy text (no matching policy clauses)
        state_incomplete = create_initial_claim_state(claim, [])
        state_incomplete["extracted_documents"] = {
            str(pol_id): {
                "document_id": str(pol_id),
                "file_name": "incomplete_policy.pdf",
                "document_type": "policy_document",
                "status": "parsed",
                "pages": [
                    {
                        "page_number": 1,
                        "text": "Welcome to Synthetic Health Insurance Brochure.",
                    }
                ],
            }
        }
        res_incomplete = await runner(state_incomplete)
        validate_agent_state_update(AgentName.POLICY_INTERPRETATION, res_incomplete)
        self.assertEqual(
            res_incomplete["policy_interpretation"]["interpretation_status"],
            "no_rules_found",
        )
        self.assertTrue(res_incomplete["policy_interpretation"]["unresolved_items"])

    async def test_parallel_state_reducers_merge_without_overwriting_medical_verification(
        self,
    ) -> None:
        claim = _sample_claim()
        policy_doc = Document(
            claim_id=claim.claim_id,
            document_type=DocumentType.POLICY_DOCUMENT,
            file_name="synthetic_policy.pdf",
            storage_path=f"{claim.claim_id}/synthetic_policy.pdf",
        )
        state = create_initial_claim_state(claim, [policy_doc])
        state["extracted_documents"] = {
            str(policy_doc.document_id): {
                "document_id": str(policy_doc.document_id),
                "file_name": "synthetic_policy.pdf",
                "document_type": "policy_document",
                "status": "parsed",
                "pages": [
                    {
                        "page_number": 1,
                        "text": "Section 1: Co-payment\nA 15% co-payment applies to all admissible expenses.",
                    }
                ],
            }
        }

        medical_statuses = {
            AgentName.MEDICAL_VERIFICATION: AgentResult(
                agent_name=AgentName.MEDICAL_VERIFICATION,
                status=AgentExecutionStatus.COMPLETED,
                summary="Medical verification completed.",
            )
        }
        runner = create_policy_interpretation_runner(
            settings=Settings(llm_api_key="", llm_model="")
        )
        policy_update = await runner(state)

        merged_statuses = merge_agent_statuses(
            medical_statuses, policy_update["agent_statuses"]
        )
        merged_warnings = merge_messages(
            ["medical warning"], policy_update["warnings"]
        )
        self.assertIn(AgentName.MEDICAL_VERIFICATION, merged_statuses)
        self.assertIn(AgentName.POLICY_INTERPRETATION, merged_statuses)
        self.assertEqual(merged_warnings, ["medical warning"])
        self.assertEqual(
            policy_update["policy_interpretation"]["copayments"][0]["percentage"], "15"
        )
