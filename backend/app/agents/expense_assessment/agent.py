"""Expense Assessment agent entrypoint (Owner: Member 5 / Handbook)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.agents.expense_assessment.calculator import (
    ExpenseCalculationOutcome,
    PolicyExpenseRules,
    calculate_provisional_expenses,
)
from app.agents.expense_assessment.categorizer import (
    CategorizedClaimInputs,
    categorize_claim_expenses,
)
from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    ClaimState,
    EvidenceReference,
    Finding,
    FindingSeverity,
    validate_agent_state_update,
)


def _build_findings(
    *,
    currency: str,
    inputs: CategorizedClaimInputs,
    rules: PolicyExpenseRules,
    outcome: ExpenseCalculationOutcome,
) -> list[Finding]:
    """Generate grounded Finding objects from deterministic calculations."""
    if outcome.calculation_status != "calculated" or outcome.provisional_eligible_amount is None:
        return []

    findings: list[Finding] = []
    first_item = inputs.items[0]

    # 1. Summary finding for deterministic subtotal & provisional calculation
    summary_evidence = [
        EvidenceReference(
            document_id=item.document_id,
            document_name=item.document_name,
            page_number=item.page_number or 1,
            section=item.section or item.category,
            quote=item.quote,
        )
        for item in inputs.items[:5]
    ]
    findings.append(
        Finding(
            agent_name=AgentName.EXPENSE_ASSESSMENT,
            category="provisional_expense_summary",
            description=(
                f"Categorized {len(inputs.items)} billed line item(s) totaling "
                f"{outcome.gross_billed_amount:.2f} {currency}; deterministic deductions "
                f"total {outcome.total_deductions:.2f} {currency}, yielding provisional "
                f"eligible amount {outcome.provisional_eligible_amount:.2f} {currency}."
            ),
            severity=FindingSeverity.INFO,
            supporting_evidence=summary_evidence,
            source_document=first_item.document_name,
            source_document_id=first_item.document_id,
            page_reference=first_item.page_number or 1,
            confidence=0.95 if rules.has_policy_rules else 0.7,
            uncertainty_note=(
                None
                if rules.has_policy_rules
                else "Policy terms were incomplete; deductions exclude policy-level limits not supplied upstream."
            ),
        )
    )

    # 2. Itemized deduction findings
    for ded in outcome.deductions:
        evidence: list[EvidenceReference] = []
        if ded.document_name and ded.quote:
            evidence.append(
                EvidenceReference(
                    document_name=ded.document_name,
                    page_number=ded.page_number or 1,
                    section=ded.category,
                    quote=ded.quote,
                )
            )

        findings.append(
            Finding(
                agent_name=AgentName.EXPENSE_ASSESSMENT,
                category=ded.rule,
                description=f"{ded.reason} Deduction: {ded.amount:.2f} {currency}.",
                severity=(
                    FindingSeverity.MEDIUM
                    if ded.requires_human_review
                    else FindingSeverity.LOW
                ),
                supporting_evidence=evidence,
                source_document=ded.document_name or "policy_interpretation",
                page_reference=ded.page_number,
                confidence=0.92 if evidence else 0.85,
                uncertainty_note=(
                    None
                    if evidence
                    else (
                        "Calculated deterministically from policy_interpretation rules; "
                        "verify exact clause wording in the source policy document."
                    )
                ),
            )
        )

    cmp = outcome.room_rent_comparison
    if cmp and cmp.get("within_limit"):
        room_items = [item for item in inputs.items if item.category == "room_rent"]
        room_ev = [
            EvidenceReference(
                document_id=item.document_id,
                document_name=item.document_name,
                page_number=item.page_number or 1,
                section=item.section or "room_rent",
                quote=item.quote,
            )
            for item in room_items[:2]
        ]
        src_doc = (
            room_items[0].document_name
            if room_items
            else (rules.policy_document_name or first_item.document_name)
        )
        findings.append(
            Finding(
                agent_name=AgentName.EXPENSE_ASSESSMENT,
                category="room_rent_within_limit",
                description=(
                    f"Daily room rent ({cmp['effective_daily_rate']} {currency}/day across "
                    f"{cmp['stay_days']} day(s) = {cmp['billed_total']} {currency}) is within "
                    f"the policy daily limit ({cmp['policy_daily_limit']} {currency}/day = "
                    f"{cmp['allowed_total']} {currency}); no room rent deduction applied."
                ),
                severity=FindingSeverity.INFO,
                supporting_evidence=room_ev,
                source_document=src_doc,
                source_document_id=room_items[0].document_id if room_items else None,
                page_reference=room_items[0].page_number if room_items else rules.policy_page_reference,
                confidence=0.95,
            )
        )

    return findings


async def run(state: ClaimState) -> dict[str, Any]:
    """Categorize bills and compute deterministic provisional eligible expenses."""
    claim = state["claim"]
    inputs = categorize_claim_expenses(state)
    rules, rule_errors = PolicyExpenseRules.from_state(state)
    outcome = calculate_provisional_expenses(inputs, rules, rule_errors)

    if outcome.calculation_status == "failed":
        error_list = list(outcome.errors) or ["Expense assessment validation failed."]
        payload: dict[str, Any] = {
            "calculation_status": "failed",
            "provisional_eligible_amount": None,
            "claimed_amount": f"{claim.claimed_amount:.2f}",
            "currency": claim.currency,
            "gross_billed_amount": "0.00",
            "total_deductions": "0.00",
            "category_subtotals": {},
            "eligible_by_category": {},
            "deductions": [],
            "unresolved_items": list(outcome.unresolved_items),
        }
        result = AgentResult(
            agent_name=AgentName.EXPENSE_ASSESSMENT,
            status=AgentExecutionStatus.FAILED,
            summary="Deterministic expense assessment failed due to invalid financial or policy inputs.",
            findings=[],
            data=payload,
            errors=error_list,
        )
        return validate_agent_state_update(
            AgentName.EXPENSE_ASSESSMENT,
            {
                "expense_assessment": payload,
                "agent_statuses": {AgentName.EXPENSE_ASSESSMENT: result},
                "errors": error_list,
            },
        )

    if outcome.calculation_status == "not_calculated":
        warnings = list(outcome.warnings)
        payload = {
            "calculation_status": "not_calculated",
            "provisional_eligible_amount": None,
            "claimed_amount": f"{claim.claimed_amount:.2f}",
            "currency": claim.currency,
            "gross_billed_amount": "0.00",
            "total_deductions": "0.00",
            "category_subtotals": {},
            "eligible_by_category": {},
            "deductions": [],
            "line_item_count": 0,
            "unresolved_items": list(outcome.unresolved_items),
        }
        result = AgentResult(
            agent_name=AgentName.EXPENSE_ASSESSMENT,
            status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
            summary=(
                "Expense assessment did not compute an eligible amount because itemized "
                "hospital bill line items were unavailable."
            ),
            findings=[],
            data=payload,
            confidence=0.4,
            warnings=warnings,
        )
        return validate_agent_state_update(
            AgentName.EXPENSE_ASSESSMENT,
            {
                "expense_assessment": payload,
                "agent_statuses": {AgentName.EXPENSE_ASSESSMENT: result},
                "warnings": warnings,
            },
        )

    assert outcome.provisional_eligible_amount is not None
    findings = _build_findings(
        currency=claim.currency,
        inputs=inputs,
        rules=rules,
        outcome=outcome,
    )
    warnings = list(outcome.warnings)
    if outcome.deductions and not warnings:
        warnings.append(
            f"Applied {len(outcome.deductions)} deterministic deduction(s); human "
            "examiner verification is required."
        )

    status = (
        AgentExecutionStatus.COMPLETED_WITH_WARNINGS
        if warnings
        else AgentExecutionStatus.COMPLETED
    )

    payload = {
        "calculation_status": "calculated",
        "provisional_eligible_amount": f"{outcome.provisional_eligible_amount:.2f}",
        "claimed_amount": f"{claim.claimed_amount:.2f}",
        "currency": claim.currency,
        "gross_billed_amount": f"{outcome.gross_billed_amount:.2f}",
        "total_deductions": f"{outcome.total_deductions:.2f}",
        "stay_days": inputs.stay_days,
        "policy_rules_applied": rules.has_policy_rules,
        "category_subtotals": {
            cat: f"{amt:.2f}" for cat, amt in outcome.gross_by_category.items()
        },
        "eligible_by_category": {
            cat: f"{amt:.2f}" for cat, amt in outcome.eligible_by_category.items()
        },
        "deductions": [ded.to_dict() for ded in outcome.deductions],
        "room_rent_comparison": outcome.room_rent_comparison,
        "duplicate_items_deducted_count": len(outcome.duplicate_items_deducted),
        "excluded_items_count": len(outcome.excluded_items),
        "line_item_count": len(inputs.items),
        "unresolved_items": list(outcome.unresolved_items),
    }

    result = AgentResult(
        agent_name=AgentName.EXPENSE_ASSESSMENT,
        status=status,
        summary=(
            f"Deterministically assessed {len(inputs.items)} bill item(s): gross "
            f"{outcome.gross_billed_amount:.2f} {claim.currency}, provisional eligible "
            f"{outcome.provisional_eligible_amount:.2f} {claim.currency}."
        ),
        findings=findings,
        data=payload,
        confidence=0.95 if rules.has_policy_rules else 0.7,
        warnings=warnings,
    )

    return validate_agent_state_update(
        AgentName.EXPENSE_ASSESSMENT,
        {
            "expense_assessment": payload,
            "agent_statuses": {AgentName.EXPENSE_ASSESSMENT: result},
            "warnings": warnings,
        },
    )
