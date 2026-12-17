"""Unit tests for deterministic and guarded-LLM policy clause interpreter."""

from decimal import Decimal
import json
import unittest
from uuid import uuid4

from app.agents.policy_interpretation.interpreter import interpret_retrieved_clauses
from app.agents.policy_interpretation.schemas import (
    PolicyRuleCategory,
    PolicySectionChunk,
    RetrievedClause,
    RuleConfidenceSource,
)
from app.core.config import Settings
from app.schemas.enums import AgentName


def _chunk(
    cid: str,
    page: int | None,
    section: str,
    text: str,
) -> RetrievedClause:
    doc_id = uuid4()
    return RetrievedClause(
        chunk=PolicySectionChunk(
            chunk_id=cid,
            document_id=doc_id,
            document_name="synthetic_policy.pdf",
            page_number=page,
            section_title=section,
            text=text,
        ),
        category=PolicyRuleCategory.COVERAGE,
        matched_keywords=["test"],
        relevance_score=1.0,
    )


class TestPolicyInterpreter(unittest.IsolatedAsyncioTestCase):
    async def test_deterministic_interpretation_across_all_categories(self) -> None:
        retrieved = {
            PolicyRuleCategory.COVERAGE: [
                _chunk(
                    "c1",
                    1,
                    "Section 1: Coverage",
                    "Covers medically necessary inpatient hospitalisation for minimum 24 hours up to Sum Insured INR 5,00,000.00.",
                )
            ],
            PolicyRuleCategory.WAITING_PERIOD: [
                _chunk(
                    "c2",
                    2,
                    "Section 2: Waiting Period",
                    "Pre-existing disease waiting period is 36 months from policy inception.",
                )
            ],
            PolicyRuleCategory.EXCLUSION: [
                _chunk(
                    "c3",
                    3,
                    "Section 3: Exclusions",
                    "Cosmetic surgery and experimental treatment are permanently excluded.",
                )
            ],
            PolicyRuleCategory.ROOM_RENT_LIMIT: [
                _chunk(
                    "c4",
                    4,
                    "Section 4: Room Rent",
                    "Single private room capped at 1% of Sum Insured per day (INR 5,000); ICU at 2% (INR 10,000) with proportionate deduction.",
                )
            ],
            PolicyRuleCategory.COPAYMENT: [
                _chunk(
                    "c5",
                    5,
                    "Section 5: Co-payment",
                    "20% co-payment applies for senior citizen aged 61+ on all admissible claims.",
                )
            ],
            PolicyRuleCategory.DEDUCTIBLE: [
                _chunk(
                    "c6",
                    6,
                    "Section 6: Deductible",
                    "A compulsory deductible of INR 2,500.00 applies per claim.",
                )
            ],
            PolicyRuleCategory.SUB_LIMIT: [
                _chunk(
                    "c7",
                    7,
                    "Section 7: Sub-limits",
                    "Cataract surgery is capped at INR 40,000 per eye.",
                )
            ],
        }

        unconfigured_settings = Settings(llm_api_key="", llm_model="")
        out = await interpret_retrieved_clauses(
            retrieved, settings=unconfigured_settings
        )

        self.assertFalse(out["llm_assisted"])
        self.assertEqual(out["warnings"], [])
        self.assertEqual(out["missing_or_ambiguous_clauses"], [])

        self.assertEqual(out["coverage_rules"][0].sum_insured, Decimal("500000.00"))
        self.assertEqual(out["coverage_rules"][0].currency, "INR")
        self.assertEqual(out["waiting_periods"][0].waiting_type, "pre_existing_disease")
        self.assertEqual(out["waiting_periods"][0].duration_value, 36)
        self.assertEqual(out["waiting_periods"][0].duration_unit, "months")
        self.assertTrue(out["exclusions"][0].is_permanent_exclusion)

        room = out["room_rent_limits"][0]
        self.assertEqual(room.room_category, "single_private")
        self.assertEqual(room.daily_limit_amount, Decimal("5000"))
        self.assertEqual(room.daily_limit_percent_of_sum_insured, Decimal("1"))
        self.assertEqual(room.icu_daily_limit_amount, Decimal("10000"))
        self.assertEqual(room.icu_limit_percent_of_sum_insured, Decimal("2"))
        self.assertTrue(room.proportionate_deduction_applicable)

        self.assertEqual(out["copayments"][0].percentage, Decimal("20"))
        self.assertEqual(out["copayments"][0].age_threshold, 61)
        self.assertEqual(out["deductibles"][0].amount, Decimal("2500.00"))
        self.assertEqual(out["deductibles"][0].deductible_type, "per_claim")
        self.assertEqual(out["sub_limits"][0].item_or_procedure, "Cataract surgery")
        self.assertEqual(out["sub_limits"][0].max_amount, Decimal("40000"))

        self.assertEqual(len(out["findings"]), 7)
        for finding in out["findings"]:
            self.assertEqual(finding.agent_name, AgentName.POLICY_INTERPRETATION)
            self.assertTrue(finding.supporting_evidence)
            self.assertIsNotNone(finding.page_reference)
            self.assertIsNotNone(finding.supporting_evidence[0].quote)

    async def test_guarded_llm_enrichment_rejects_hallucinations(self) -> None:
        retrieved = {
            PolicyRuleCategory.COPAYMENT: [
                _chunk(
                    "c-copay",
                    3,
                    "Section 3: Co-pay",
                    "10% co-payment applies to all admissible claims.",
                )
            ]
        }
        llm_settings = Settings(
            llm_provider="openai_compatible",
            llm_api_key="test-key",
            llm_model="test-model",
            llm_base_url="https://mock-llm.local/v1",
        )

        # 1. Valid grounded quote + hallucinated number + ungrounded quote
        async def requester_mixed(
            _endpoint: str, _headers: dict[str, str], _payload: dict, _timeout: int
        ) -> dict:
            content = json.dumps(
                {
                    "annotations": [
                        {
                            "chunk_id": "c-copay",
                            "quote": "10% co-payment applies to all admissible claims.",
                            "applicability_note": "Applies across all admissible expenses.",
                            "referenced_numbers": [10],
                        },
                        {
                            "chunk_id": "c-copay",
                            "quote": "10% co-payment applies to all admissible claims.",
                            "applicability_note": "Actually 99% applies.",
                            "referenced_numbers": [99],
                        },
                        {
                            "chunk_id": "c-copay",
                            "quote": "Invented clause never in policy.",
                            "applicability_note": "Fabricated.",
                            "referenced_numbers": [],
                        },
                    ]
                }
            )
            return {"choices": [{"message": {"content": content}}]}

        out = await interpret_retrieved_clauses(
            retrieved, settings=llm_settings, llm_requester=requester_mixed
        )

        self.assertTrue(out["llm_assisted"])
        self.assertEqual(out["copayments"][0].percentage, Decimal("10"))
        self.assertEqual(
            out["copayments"][0].source_method, RuleConfidenceSource.HYBRID
        )
        self.assertIn("Applies across all admissible expenses.", out["copayments"][0].applicability_notes)
        self.assertNotIn("99%", out["copayments"][0].applicability_notes)
        self.assertEqual(len(out["warnings"]), 2)

        # 2. LLM error degrades gracefully to deterministic rules
        async def requester_error(
            _endpoint: str, _headers: dict[str, str], _payload: dict, _timeout: int
        ) -> dict:
            raise TimeoutError("Simulated timeout")

        err_out = await interpret_retrieved_clauses(
            retrieved, settings=llm_settings, llm_requester=requester_error
        )

        self.assertFalse(err_out["llm_assisted"])
        self.assertEqual(err_out["copayments"][0].percentage, Decimal("10"))
        self.assertTrue(
            any("Optional LLM policy interpretation failed" in w for w in err_out["warnings"])
        )

    async def test_edge_cases_ambiguous_values_missing_page_and_empty_input(
        self,
    ) -> None:
        empty_out = await interpret_retrieved_clauses(
            {}, settings=Settings(llm_api_key="", llm_model="")
        )
        self.assertEqual(empty_out["findings"], [])
        self.assertEqual(empty_out["coverage_rules"], [])

        retrieved = {
            PolicyRuleCategory.COPAYMENT: [
                _chunk(
                    "c-amb-1",
                    None,
                    "Co-pay",
                    "Co-payment applies as per schedule.",
                )
            ],
            PolicyRuleCategory.WAITING_PERIOD: [
                _chunk(
                    "c-amb-2",
                    2,
                    "Waiting Period",
                    "Specific disease waiting period applies.",
                )
            ],
        }
        out = await interpret_retrieved_clauses(
            retrieved, settings=Settings(llm_api_key="", llm_model="")
        )

        self.assertIsNone(out["copayments"][0].percentage)
        self.assertIsNotNone(out["copayments"][0].uncertainty_note)
        self.assertIsNone(out["waiting_periods"][0].duration_value)
        self.assertIsNotNone(out["waiting_periods"][0].uncertainty_note)
        self.assertEqual(len(out["missing_or_ambiguous_clauses"]), 2)
        for finding in out["findings"]:
            self.assertIsNotNone(finding.uncertainty_note)

    async def test_room_rent_percent_of_sum_insured_not_misparsed_as_coverage_or_sublimit(
        self,
    ) -> None:
        room_clause = _chunk(
            "c-room-si",
            1,
            "Section 1: Room Rent Limit",
            "Single private room rent is capped at 1% of Sum Insured per day (INR 5,000); ICU at INR 10,000 per day.",
        )
        out = await interpret_retrieved_clauses(
            {
                PolicyRuleCategory.COVERAGE: [room_clause],
                PolicyRuleCategory.ROOM_RENT_LIMIT: [room_clause],
                PolicyRuleCategory.SUB_LIMIT: [room_clause],
            },
            settings=Settings(llm_api_key="", llm_model=""),
        )
        self.assertEqual(out["coverage_rules"], [])
        self.assertEqual(out["sub_limits"], [])
        self.assertEqual(len(out["room_rent_limits"]), 1)
        self.assertEqual(out["room_rent_limits"][0].daily_limit_amount, Decimal("5000"))
        self.assertEqual(out["room_rent_limits"][0].icu_daily_limit_amount, Decimal("10000"))

    async def test_negated_deductible_not_confused_with_sum_insured(self) -> None:
        from app.schemas.enums import FindingSeverity

        combined_clause = _chunk(
            "c-neg-ded",
            1,
            "Policy Schedule",
            "Sum Insured\nINR 500,000 (Five lakh)\n"
            "Room rent limit\nRoom rent is covered up to INR 3,000 per day.\n"
            "Co-payment\nThe insured bears 10% of otherwise eligible expenses.\n"
            "Deductible\nNo per-claim deductible applies under this sample policy.",
        )
        out = await interpret_retrieved_clauses(
            {
                PolicyRuleCategory.COVERAGE: [combined_clause],
                PolicyRuleCategory.ROOM_RENT_LIMIT: [combined_clause],
                PolicyRuleCategory.COPAYMENT: [combined_clause],
                PolicyRuleCategory.DEDUCTIBLE: [combined_clause],
            },
            settings=Settings(llm_api_key="", llm_model=""),
        )
        self.assertEqual(len(out["deductibles"]), 1)
        ded = out["deductibles"][0]
        self.assertEqual(ded.amount, Decimal("0.00"))
        self.assertEqual(ded.deductible_type, "per_claim")
        self.assertIsNone(ded.uncertainty_note)
        self.assertIn("No per claim deductible applies", ded.applicability_notes or "")

        self.assertEqual(out["room_rent_limits"][0].daily_limit_amount, Decimal("3000"))
        self.assertEqual(out["copayments"][0].percentage, Decimal("10"))

        ded_findings = [f for f in out["findings"] if f.category == "deductible"]
        self.assertEqual(len(ded_findings), 1)
        self.assertEqual(ded_findings[0].severity, FindingSeverity.INFO)
        self.assertNotIn("500000", ded_findings[0].description)

    async def test_deductible_negation_variants(self) -> None:
        for idx, wording in enumerate(
            [
                "Deductible: Nil",
                "Zero deductible applies to inpatient claims.",
                "Deductible does not apply under this plan.",
                "Claim settled without any deductible.",
            ],
            start=1,
        ):
            clause = _chunk(f"c-neg-{idx}", 1, "Deductible", wording)
            out = await interpret_retrieved_clauses(
                {PolicyRuleCategory.DEDUCTIBLE: [clause]},
                settings=Settings(llm_api_key="", llm_model=""),
            )
            self.assertEqual(out["deductibles"][0].amount, Decimal("0.00"), msg=wording)
            self.assertIsNone(out["deductibles"][0].uncertainty_note, msg=wording)
