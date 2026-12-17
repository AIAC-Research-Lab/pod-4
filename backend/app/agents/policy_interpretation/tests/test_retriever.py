"""Unit tests for deterministic keyword/section policy clause retriever."""

import unittest

from app.agents.policy_interpretation.retriever import (
    retrieve_all_clauses,
    retrieve_clauses_for_category,
)
from app.agents.policy_interpretation.schemas import (
    PolicyRuleCategory,
    PolicySectionChunk,
)


def _make_chunks() -> list[PolicySectionChunk]:
    return [
        PolicySectionChunk(
            chunk_id="pol-1-1",
            document_name="synthetic_policy.pdf",
            page_number=1,
            section_title="Section 1: Inpatient Coverage",
            text="Covers medically necessary inpatient hospitalisation up to Sum Insured INR 500,000.",
        ),
        PolicySectionChunk(
            chunk_id="pol-1-2",
            document_name="synthetic_policy.pdf",
            page_number=2,
            section_title="Section 2: Waiting Period",
            text="Pre-existing disease waiting period of 36 months applies from policy inception.",
        ),
        PolicySectionChunk(
            chunk_id="pol-1-3",
            document_name="synthetic_policy.pdf",
            page_number=3,
            section_title="Section 3: Room Rent",
            clause_type_hint="room_rent_limit",
            text="Single private room capped at 1% of Sum Insured per day; ICU at 2%.",
        ),
        PolicySectionChunk(
            chunk_id="pol-1-4",
            document_name="synthetic_policy.pdf",
            page_number=4,
            section_title="Section 4: Co-payment & Deductible",
            text="A 10% co-payment and per claim deductible of INR 2,000 apply.",
        ),
        PolicySectionChunk(
            chunk_id="pol-1-5",
            document_name="synthetic_policy.pdf",
            page_number=5,
            section_title="Section 5: Sub-limits",
            text="Cataract surgery is capped at INR 40,000 per eye.",
        ),
        PolicySectionChunk(
            chunk_id="pol-1-6",
            document_name="synthetic_policy.pdf",
            page_number=5,
            section_title="Section 5: General Sub-limits",
            text="Hernia repair is capped at INR 50,000 per policy year.",
        ),
        PolicySectionChunk(
            chunk_id="pol-1-7",
            document_name="synthetic_policy.pdf",
            page_number=6,
            section_title="Section 6: Exclusions",
            text="Cosmetic surgery and experimental treatments are permanently excluded.",
        ),
    ]


class TestPolicyRetriever(unittest.TestCase):
    def test_retrieves_relevant_clauses_across_all_categories(self) -> None:
        chunks = _make_chunks()
        results = retrieve_all_clauses(chunks)

        self.assertEqual(
            results[PolicyRuleCategory.COVERAGE][0].chunk.chunk_id, "pol-1-1"
        )
        self.assertEqual(
            results[PolicyRuleCategory.WAITING_PERIOD][0].chunk.chunk_id, "pol-1-2"
        )
        self.assertEqual(
            results[PolicyRuleCategory.ROOM_RENT_LIMIT][0].chunk.chunk_id, "pol-1-3"
        )
        self.assertEqual(
            results[PolicyRuleCategory.COPAYMENT][0].chunk.chunk_id, "pol-1-4"
        )
        self.assertEqual(
            results[PolicyRuleCategory.DEDUCTIBLE][0].chunk.chunk_id, "pol-1-4"
        )
        self.assertEqual(
            results[PolicyRuleCategory.EXCLUSION][0].chunk.chunk_id, "pol-1-7"
        )
        sub_limit_ids = [r.chunk.chunk_id for r in results[PolicyRuleCategory.SUB_LIMIT]]
        self.assertIn("pol-1-5", sub_limit_ids)
        self.assertIn("pol-1-6", sub_limit_ids)

    def test_invalid_parameters_rejected(self) -> None:
        chunks = _make_chunks()
        with self.assertRaises(ValueError):
            retrieve_clauses_for_category(
                chunks, PolicyRuleCategory.COVERAGE, top_k=0
            )
        with self.assertRaises(ValueError):
            retrieve_clauses_for_category(
                chunks, PolicyRuleCategory.COVERAGE, min_score=-0.5
            )

    def test_edge_cases_empty_chunks_query_boost_and_top_k_tie_breaking(self) -> None:
        self.assertEqual(
            retrieve_clauses_for_category([], PolicyRuleCategory.COVERAGE), []
        )

        chunks = _make_chunks()
        # Query term boosts the hernia sub-limit chunk above cataract
        boosted = retrieve_clauses_for_category(
            chunks,
            PolicyRuleCategory.SUB_LIMIT,
            query_terms=["hernia", "xy"],
            top_k=1,
        )
        self.assertEqual(len(boosted), 1)
        self.assertEqual(boosted[0].chunk.chunk_id, "pol-1-6")
        self.assertIn("query:hernia", boosted[0].matched_keywords)

        # Partial word 'pediatric' must NOT match 'ped' waiting period keyword
        unrelated = [
            PolicySectionChunk(
                chunk_id="pol-x-1",
                document_name="synthetic_policy.pdf",
                page_number=1,
                text="Pediatric ward amenities and visitor guidelines.",
            )
        ]
        self.assertEqual(
            retrieve_clauses_for_category(
                unrelated, PolicyRuleCategory.WAITING_PERIOD
            ),
            [],
        )
