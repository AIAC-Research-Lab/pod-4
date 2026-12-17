"""Unit tests for Policy Interpretation internal schemas."""

from decimal import Decimal
import unittest
from uuid import uuid4

from pydantic import ValidationError

from app.agents.policy_interpretation.schemas import (
    CopaymentRule,
    CoverageRule,
    DeductibleRule,
    ExclusionRule,
    InterpretationStatus,
    PolicyInterpretationPayload,
    PolicyRuleCategory,
    PolicySectionChunk,
    RetrievedClause,
    RoomRentRule,
    RuleConfidenceSource,
    SubLimitRule,
    WaitingPeriodRule,
)
from app.schemas.agent import EvidenceReference


def _sample_evidence() -> EvidenceReference:
    return EvidenceReference(
        document_id=uuid4(),
        document_name="synthetic_policy.pdf",
        page_number=3,
        section="Section 4.1 Room Rent",
        quote="Room rent is capped at 1% of Sum Insured per day or INR 5,000.",
    )


class TestPolicyInterpretationSchemas(unittest.TestCase):
    def test_valid_rules_and_payload_state_serialization(self) -> None:
        ev = _sample_evidence()
        doc_id = ev.document_id
        assert doc_id is not None

        coverage = CoverageRule(
            rule_id="cov-1",
            title="Inpatient Hospitalisation Coverage",
            clause_text="Covers medically necessary inpatient hospitalisation up to INR 500,000.00.",
            evidence=[ev],
            sum_insured=Decimal("500000.00"),
            currency="inr",
            conditions=["Minimum 24 hours inpatient admission"],
            confidence=0.95,
        )
        waiting = WaitingPeriodRule(
            rule_id="wait-1",
            title="Pre-Existing Disease Waiting Period",
            clause_text="Pre-existing diseases are covered after 36 months of continuous coverage.",
            evidence=[ev],
            waiting_type="pre_existing_disease",
            duration_value=36,
            duration_unit="months",
            applies_to_conditions=["Pre-existing diseases"],
        )
        exclusion = ExclusionRule(
            rule_id="excl-1",
            title="Cosmetic Surgery Exclusion",
            clause_text="Cosmetic or aesthetic procedures are permanently excluded unless reconstructive.",
            evidence=[ev],
            excluded_items_or_conditions=["Cosmetic surgery"],
            is_permanent_exclusion=True,
        )
        room_rent = RoomRentRule(
            rule_id="room-1",
            title="Room Rent & ICU Limit",
            clause_text="Room rent capped at INR 5000.00/day (1% of SI); ICU capped at INR 10000.00/day.",
            evidence=[ev],
            room_category="single_private",
            daily_limit_amount=Decimal("5000.00"),
            daily_limit_percent_of_sum_insured=Decimal("1.0"),
            icu_daily_limit_amount=Decimal("10000.00"),
            currency="INR",
            proportionate_deduction_applicable=True,
        )
        copay = CopaymentRule(
            rule_id="copay-1",
            title="Senior Citizen Co-payment",
            clause_text="20% co-payment applicable on all admissible claim expenses for age 61+.",
            evidence=[ev],
            percentage=Decimal("20.00"),
            age_threshold=61,
        )
        deductible = DeductibleRule(
            rule_id="ded-1",
            title="Per-Claim Deductible",
            clause_text="A compulsory deductible of INR 2500.00 applies per claim.",
            evidence=[ev],
            amount=Decimal("2500.00"),
            currency="INR",
            deductible_type="per_claim",
        )
        sub_limit = SubLimitRule(
            rule_id="sub-1",
            title="Cataract Sub-limit",
            clause_text="Cataract surgery capped at INR 40000.00 per eye per policy year.",
            evidence=[ev],
            item_or_procedure="Cataract surgery",
            max_amount=Decimal("40000.00"),
            currency="INR",
            limit_basis="per_policy_year",
        )

        payload = PolicyInterpretationPayload(
            policy_number="SYN-POL-1001",
            interpretation_status=InterpretationStatus.INTERPRETED,
            coverage_rules_interpreted=True,
            source_policy_document_ids=[doc_id],
            source_policy_document_names=["synthetic_policy.pdf"],
            total_chunks_examined=12,
            coverage_rules=[coverage],
            waiting_periods=[waiting],
            exclusions=[exclusion],
            room_rent_limits=[room_rent],
            copayments=[copay],
            deductibles=[deductible],
            sub_limits=[sub_limit],
        )

        state_dict = payload.to_state_dict()
        self.assertEqual(state_dict["policy_number"], "SYN-POL-1001")
        self.assertEqual(state_dict["interpretation_status"], "interpreted")
        self.assertEqual(state_dict["coverage_rules"][0]["currency"], "INR")
        self.assertEqual(state_dict["coverage_rules"][0]["sum_insured"], "500000.00")
        self.assertEqual(
            state_dict["room_rent_limits"][0]["daily_limit_amount"], "5000.00"
        )
        self.assertEqual(state_dict["copayments"][0]["percentage"], "20.00")
        self.assertEqual(state_dict["deductibles"][0]["amount"], "2500.00")
        self.assertEqual(state_dict["sub_limits"][0]["max_amount"], "40000.00")
        self.assertEqual(
            state_dict["source_policy_document_ids"], [str(doc_id)]
        )

    def test_invalid_inputs_rejected(self) -> None:
        ev = _sample_evidence()

        # Rule without evidence must provide a clear uncertainty_note (>= 10 chars)
        with self.assertRaises(ValidationError):
            ExclusionRule(
                rule_id="excl-no-ev",
                title="Missing Evidence Exclusion",
                clause_text="Clause text without evidence or uncertainty.",
                evidence=[],
                uncertainty_note="too short",
            )

        # WaitingPeriodRule with duration_value requires duration_unit
        with self.assertRaises(ValidationError):
            WaitingPeriodRule(
                rule_id="wait-bad",
                title="Bad Waiting Period",
                clause_text="30 waiting period.",
                evidence=[ev],
                duration_value=30,
                duration_unit=None,
            )

        # Copayment percentage cannot exceed 100 or be negative
        with self.assertRaises(ValidationError):
            CopaymentRule(
                rule_id="copay-bad",
                title="Invalid Co-pay",
                clause_text="120% co-payment",
                evidence=[ev],
                percentage=Decimal("120"),
            )

        # Currency must be 3 alphabetic letters
        with self.assertRaises(ValidationError):
            DeductibleRule(
                rule_id="ded-bad",
                title="Invalid Currency",
                clause_text="Deductible 1000",
                evidence=[ev],
                amount=Decimal("1000.00"),
                currency="12$",
            )

        # Blank required text rejected
        with self.assertRaises(ValidationError):
            PolicySectionChunk(
                chunk_id="   ",
                document_name="synthetic_policy.pdf",
                text="Some text",
            )

    def test_edge_cases_uncertainty_rule_and_chunk_retrieval_models(self) -> None:
        # Rule without evidence is permitted when uncertainty_note is explicit (>= 10 chars)
        uncertain_rule = CopaymentRule(
            rule_id="copay-uncertain",
            title="Unverified Co-payment Mention",
            clause_text="Co-payment percentage blurred in scanned text.",
            evidence=[],
            percentage=None,
            uncertainty_note="Policy page scan was partially illegible; co-pay value could not be verified.",
            source_method=RuleConfidenceSource.DETERMINISTIC,
        )
        self.assertIsNone(uncertain_rule.percentage)
        self.assertEqual(uncertain_rule.evidence, [])

        chunk = PolicySectionChunk(
            chunk_id="chunk-1",
            document_name="synthetic_policy.pdf",
            page_number=2,
            section_title="  ",
            text="Standard room rent limit is 1% of Sum Insured.",
            numeric_mentions=["1%"],
        )
        self.assertIsNone(chunk.section_title)

        retrieved = RetrievedClause(
            chunk=chunk,
            category=PolicyRuleCategory.ROOM_RENT_LIMIT,
            matched_keywords=["room rent"],
            relevance_score=1.5,
        )
        self.assertEqual(retrieved.category, PolicyRuleCategory.ROOM_RENT_LIMIT)
        self.assertEqual(retrieved.matched_keywords, ["room rent"])
