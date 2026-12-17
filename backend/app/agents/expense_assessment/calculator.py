"""Deterministic Python (Decimal) expense assessment engine."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.agents.anomaly_detection.rules import normalize_text_key, parse_decimal
from app.agents.expense_assessment.categorizer import (
    EXPENSE_CATEGORIES,
    CategorizedClaimInputs,
    CategorizedExpenseItem,
    classify_line_item_category,
)
from app.schemas import ClaimState

_TWO_DP = Decimal("0.01")


def _q(value: Decimal) -> Decimal:
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PolicyExpenseRules:
    """Deterministic policy caps, deductibles, co-pay, and exclusions."""

    copay_percent: Decimal = Decimal("0.00")
    deductible_amount: Decimal = Decimal("0.00")
    room_rent_limit_per_day: Decimal | None = None
    proportionate_deduction_enabled: bool = False
    category_sublimits: dict[str, Decimal] = field(default_factory=dict)
    exclusions: tuple[str, ...] = ()
    sum_insured: Decimal | None = None
    waiting_period_excluded: bool = False
    policy_document_name: str | None = None
    policy_page_reference: int | None = None
    has_policy_rules: bool = False

    @classmethod
    def from_state(cls, state: ClaimState) -> tuple["PolicyExpenseRules", list[str]]:
        """Parse and validate policy rules from state['policy_interpretation']."""
        raw = dict(state.get("policy_interpretation") or {})
        errors: list[str] = []

        if not raw or raw.get("mock_mode") or raw.get("coverage_rules_interpreted") is False:
            return cls(has_policy_rules=False), errors

        rules_block = raw.get("rules") if isinstance(raw.get("rules"), dict) else raw
        if not isinstance(rules_block, dict):
            rules_block = raw

        def _read_dec(keys: tuple[str, ...]) -> Decimal | None:
            for k in keys:
                if k in rules_block and rules_block[k] is not None:
                    parsed = parse_decimal(rules_block[k])
                    if parsed is None:
                        errors.append(
                            f"Policy field '{k}' contains non-numeric value: {rules_block[k]!r}."
                        )
                        return None
                    return parsed
                if k in raw and raw[k] is not None:
                    parsed = parse_decimal(raw[k])
                    if parsed is None:
                        errors.append(
                            f"Policy field '{k}' contains non-numeric value: {raw[k]!r}."
                        )
                        return None
                    return parsed
            return None

        sum_insured = _read_dec(("sum_insured", "coverage_limit", "annual_limit"))
        if sum_insured is not None and sum_insured < Decimal("0.00"):
            errors.append("Policy sum_insured cannot be negative.")

        copay = _read_dec(
            ("copay_percent", "copay_pct", "co_payment_percent", "co_payment_percentage")
        )
        if copay is None:
            copay = Decimal("0.00")
        elif copay < Decimal("0.00") or copay > Decimal("100.00"):
            errors.append(f"Invalid co-payment percentage '{copay}' (must be 0-100).")

        deductible = _read_dec(("deductible_amount", "deductible"))
        if deductible is None:
            deductible = Decimal("0.00")
        elif deductible < Decimal("0.00"):
            errors.append(f"Invalid negative deductible amount '{deductible}'.")

        room_limit = _read_dec(
            ("room_rent_limit_per_day", "room_rent_daily_limit", "room_rent_limit")
        )
        if room_limit is None:
            room_pct = _read_dec(("room_rent_limit_pct", "room_rent_percentage"))
            if room_pct is not None:
                if room_pct < Decimal("0.00"):
                    errors.append(f"Invalid negative room_rent_limit_pct '{room_pct}'.")
                elif sum_insured is not None:
                    room_limit = _q(sum_insured * (room_pct / Decimal("100")))
        elif room_limit < Decimal("0.00"):
            errors.append(f"Invalid negative room_rent_limit_per_day '{room_limit}'.")

        raw_sublimits = (
            rules_block.get("category_sublimits")
            or rules_block.get("sublimits")
            or raw.get("category_sublimits")
            or raw.get("sublimits")
            or {}
        )
        sublimits: dict[str, Decimal] = {}
        if isinstance(raw_sublimits, dict):
            for raw_cat, raw_cap in raw_sublimits.items():
                cap = parse_decimal(raw_cap)
                if cap is None:
                    errors.append(
                        f"Policy sublimit for '{raw_cat}' is non-numeric: {raw_cap!r}."
                    )
                    continue
                if cap < Decimal("0.00"):
                    errors.append(
                        f"Policy sublimit for '{raw_cat}' cannot be negative: {cap}."
                    )
                    continue
                canonical_cat = classify_line_item_category("", str(raw_cat))
                if canonical_cat == "other" and str(raw_cat).strip().lower() in EXPENSE_CATEGORIES:
                    canonical_cat = str(raw_cat).strip().lower()
                sublimits[canonical_cat] = _q(cap)

        raw_exclusions = rules_block.get("exclusions") or raw.get("exclusions") or []
        exclusions: list[str] = []
        if isinstance(raw_exclusions, list):
            for entry in raw_exclusions:
                if isinstance(entry, dict):
                    term = entry.get("item") or entry.get("name") or entry.get("category")
                    if term:
                        exclusions.append(normalize_text_key(str(term)))
                elif isinstance(entry, str) and entry.strip():
                    exclusions.append(normalize_text_key(entry))

        waiting_excluded = bool(
            rules_block.get("waiting_period_excluded")
            or raw.get("waiting_period_excluded")
            or False
        )
        prop_deduction = bool(
            rules_block.get("proportionate_deduction_enabled")
            or raw.get("proportionate_deduction_enabled")
            or False
        )

        policy_doc = rules_block.get("source_document") or raw.get("source_document")
        policy_page = rules_block.get("page_reference") or raw.get("page_reference")
        page_int = int(policy_page) if isinstance(policy_page, int) and policy_page >= 1 else None

        has_rules = bool(
            copay > Decimal("0.00")
            or deductible > Decimal("0.00")
            or room_limit is not None
            or sublimits
            or exclusions
            or sum_insured is not None
            or waiting_excluded
            or raw.get("coverage_rules_interpreted") is True
            or rules_block.get("coverage_verified") is True
        )

        return (
            cls(
                copay_percent=_q(copay),
                deductible_amount=_q(deductible),
                room_rent_limit_per_day=_q(room_limit) if room_limit is not None else None,
                proportionate_deduction_enabled=prop_deduction,
                category_sublimits=sublimits,
                exclusions=tuple(dict.fromkeys(e for e in exclusions if e)),
                sum_insured=_q(sum_insured) if sum_insured is not None else None,
                waiting_period_excluded=waiting_excluded,
                policy_document_name=str(policy_doc).strip() if policy_doc else None,
                policy_page_reference=page_int,
                has_policy_rules=has_rules,
            ),
            errors,
        )


@dataclass(frozen=True)
class ExpenseDeduction:
    """Single deterministic deduction applied during expense assessment."""

    rule: str
    category: str
    amount: Decimal
    reason: str
    document_name: str | None = None
    page_number: int | None = None
    quote: str | None = None
    requires_human_review: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "category": self.category,
            "amount": f"{_q(self.amount):.2f}",
            "reason": self.reason,
            "document_name": self.document_name,
            "page_number": self.page_number,
            "quote": self.quote,
            "requires_human_review": self.requires_human_review,
        }


@dataclass(frozen=True)
class ExpenseCalculationOutcome:
    """Complete deterministic financial calculation output."""

    calculation_status: str  # "calculated" | "not_calculated" | "failed"
    provisional_eligible_amount: Decimal | None
    gross_billed_amount: Decimal
    total_deductions: Decimal
    gross_by_category: dict[str, Decimal]
    eligible_by_category: dict[str, Decimal]
    deductions: tuple[ExpenseDeduction, ...]
    duplicate_items_deducted: tuple[CategorizedExpenseItem, ...]
    excluded_items: tuple[CategorizedExpenseItem, ...]
    unresolved_items: tuple[str, ...]
    warnings: tuple[str, ...]
    errors: tuple[str, ...]


def calculate_provisional_expenses(
    inputs: CategorizedClaimInputs,
    rules: PolicyExpenseRules,
    rule_errors: list[str],
) -> ExpenseCalculationOutcome:
    """Compute provisional eligible amount deterministically with Decimal arithmetic."""
    if rule_errors:
        return ExpenseCalculationOutcome(
            calculation_status="failed",
            provisional_eligible_amount=None,
            gross_billed_amount=Decimal("0.00"),
            total_deductions=Decimal("0.00"),
            gross_by_category={},
            eligible_by_category={},
            deductions=(),
            duplicate_items_deducted=(),
            excluded_items=(),
            unresolved_items=tuple(rule_errors),
            warnings=(),
            errors=tuple(rule_errors),
        )

    if inputs.has_mock_upstream or not inputs.items:
        unresolved = [
            "Itemized hospital bill line items were not available; provisional eligible "
            "expense was not calculated."
        ]
        unresolved.extend(inputs.parse_warnings)
        return ExpenseCalculationOutcome(
            calculation_status="not_calculated",
            provisional_eligible_amount=None,
            gross_billed_amount=Decimal("0.00"),
            total_deductions=Decimal("0.00"),
            gross_by_category={},
            eligible_by_category={},
            deductions=(),
            duplicate_items_deducted=(),
            excluded_items=(),
            unresolved_items=tuple(dict.fromkeys(unresolved)),
            warnings=tuple(dict.fromkeys(unresolved)),
            errors=(),
        )

    negative_items = [item for item in inputs.items if item.amount < Decimal("0.00")]
    if negative_items:
        err_msgs = tuple(
            f"Cannot compute deterministic eligible amount because line item "
            f"'{item.description}' has negative amount ({item.amount})."
            for item in negative_items
        )
        return ExpenseCalculationOutcome(
            calculation_status="failed",
            provisional_eligible_amount=None,
            gross_billed_amount=Decimal("0.00"),
            total_deductions=Decimal("0.00"),
            gross_by_category={},
            eligible_by_category={},
            deductions=(),
            duplicate_items_deducted=(),
            excluded_items=(),
            unresolved_items=err_msgs,
            warnings=(),
            errors=err_msgs,
        )

    gross_by_category: dict[str, Decimal] = {cat: Decimal("0.00") for cat in EXPENSE_CATEGORIES}
    eligible_by_category: dict[str, Decimal] = {cat: Decimal("0.00") for cat in EXPENSE_CATEGORIES}

    deductions: list[ExpenseDeduction] = []
    duplicate_items: list[CategorizedExpenseItem] = []
    excluded_items: list[CategorizedExpenseItem] = []
    warnings: list[str] = list(inputs.parse_warnings)
    unresolved: list[str] = list(inputs.parse_warnings)

    if not rules.has_policy_rules:
        msg = (
            "Policy terms (room rent limits, sub-limits, deductible, co-payment) were "
            "not provided by policy_interpretation; calculation uses gross covered items only."
        )
        warnings.append(msg)
        unresolved.append(msg)

    # 1. Gross category totals & duplicate line-item deduplication
    seen_item_keys: set[tuple[str, str, str]] = set()
    active_items: list[CategorizedExpenseItem] = []

    for item in inputs.items:
        amt = _q(item.amount)
        gross_by_category[item.category] = _q(gross_by_category[item.category] + amt)

        date_key = item.service_date.isoformat() if item.service_date else "undated"
        dedup_key = (item.normalized_description, date_key, f"{amt:.2f}")
        if item.normalized_description and amt > Decimal("0.00") and dedup_key in seen_item_keys:
            duplicate_items.append(item)
            deductions.append(
                ExpenseDeduction(
                    rule="duplicate_line_item",
                    category=item.category,
                    amount=amt,
                    reason=(
                        f"Duplicate occurrence of '{item.description}' ({amt:.2f}) "
                        "deducted pending human confirmation."
                    ),
                    document_name=item.document_name,
                    page_number=item.page_number,
                    quote=item.quote,
                    requires_human_review=True,
                )
            )
            continue

        seen_item_keys.add(dedup_key)
        active_items.append(item)

    # 2. Non-medical items and policy exclusions
    for item in active_items:
        amt = _q(item.amount)
        matched_exclusion = next(
            (
                excl
                for excl in rules.exclusions
                if excl == item.category
                or excl in item.normalized_description
                or excl == normalize_text_key(item.category)
            ),
            None,
        )
        if item.category == "non_medical_excluded":
            excluded_items.append(item)
            deductions.append(
                ExpenseDeduction(
                    rule="non_medical_item",
                    category=item.category,
                    amount=amt,
                    reason=f"Non-medical/non-payable line item '{item.description}' excluded.",
                    document_name=item.document_name,
                    page_number=item.page_number,
                    quote=item.quote,
                    requires_human_review=True,
                )
            )
            continue

        if matched_exclusion is not None:
            excluded_items.append(item)
            deductions.append(
                ExpenseDeduction(
                    rule="policy_exclusion",
                    category=item.category,
                    amount=amt,
                    reason=(
                        f"Line item '{item.description}' matched policy exclusion "
                        f"'{matched_exclusion}'."
                    ),
                    document_name=item.document_name,
                    page_number=item.page_number,
                    quote=item.quote,
                    requires_human_review=True,
                )
            )
            continue

        eligible_by_category[item.category] = _q(
            eligible_by_category[item.category] + amt
        )

    # 3. Whole-claim waiting period exclusion flag (advisory deduction; never rejects)
    if rules.waiting_period_excluded:
        for cat in EXPENSE_CATEGORIES:
            cat_amt = eligible_by_category[cat]
            if cat_amt > Decimal("0.00"):
                deductions.append(
                    ExpenseDeduction(
                        rule="waiting_period_exclusion",
                        category=cat,
                        amount=cat_amt,
                        reason=(
                            "Policy waiting period exclusion flagged by policy_interpretation; "
                            "provisional eligible expense reduced pending examiner review."
                        ),
                        document_name=rules.policy_document_name,
                        page_number=rules.policy_page_reference,
                        requires_human_review=True,
                    )
                )
                eligible_by_category[cat] = Decimal("0.00")

    # 4. Room rent daily cap (and optional proportionate deduction)
    if (
        rules.room_rent_limit_per_day is not None
        and eligible_by_category["room_rent"] > Decimal("0.00")
    ):
        stay_days = inputs.stay_days
        if stay_days is None:
            room_qty_sum = sum(
                (
                    item.quantity
                    for item in active_items
                    if item.category == "room_rent"
                    and item not in excluded_items
                    and item.quantity is not None
                    and item.quantity > Decimal("0")
                ),
                Decimal("0"),
            )
            if room_qty_sum > Decimal("0"):
                stay_days = int(room_qty_sum)

        if stay_days is None:
            msg = (
                "Room rent daily limit is specified in policy, but admission/discharge "
                "stay duration is missing; room rent cap could not be applied."
            )
            warnings.append(msg)
            unresolved.append(msg)
        else:
            allowed_room = _q(rules.room_rent_limit_per_day * Decimal(stay_days))
            billed_room = eligible_by_category["room_rent"]
            if billed_room > allowed_room:
                excess = _q(billed_room - allowed_room)
                eligible_by_category["room_rent"] = allowed_room
                deductions.append(
                    ExpenseDeduction(
                        rule="room_rent_limit",
                        category="room_rent",
                        amount=excess,
                        reason=(
                            f"Room rent ({billed_room:.2f}) exceeded daily cap "
                            f"({rules.room_rent_limit_per_day:.2f} x {stay_days} day(s) = "
                            f"{allowed_room:.2f})."
                        ),
                        document_name=rules.policy_document_name,
                        page_number=rules.policy_page_reference,
                        requires_human_review=True,
                    )
                )

                if rules.proportionate_deduction_enabled and billed_room > Decimal("0.00"):
                    ratio = allowed_room / billed_room
                    for assoc_cat in (
                        "surgery_procedures",
                        "doctor_consultation",
                        "diagnostics",
                        "other",
                    ):
                        cat_val = eligible_by_category[assoc_cat]
                        if cat_val > Decimal("0.00"):
                            capped_assoc = _q(cat_val * ratio)
                            prop_cut = _q(cat_val - capped_assoc)
                            if prop_cut > Decimal("0.00"):
                                eligible_by_category[assoc_cat] = capped_assoc
                                deductions.append(
                                    ExpenseDeduction(
                                        rule="proportionate_room_rent_deduction",
                                        category=assoc_cat,
                                        amount=prop_cut,
                                        reason=(
                                            f"Proportionate deduction ({(Decimal('1') - ratio) * Decimal('100'):.2f}%) "
                                            f"applied to '{assoc_cat}' due to room rent cap breach."
                                        ),
                                        document_name=rules.policy_document_name,
                                        page_number=rules.policy_page_reference,
                                        requires_human_review=True,
                                    )
                                )

    # 5. Category sub-limits
    for cat, sublimit in sorted(rules.category_sublimits.items()):
        current_cat_amt = eligible_by_category.get(cat, Decimal("0.00"))
        if current_cat_amt > sublimit:
            cut = _q(current_cat_amt - sublimit)
            eligible_by_category[cat] = sublimit
            deductions.append(
                ExpenseDeduction(
                    rule="category_sublimit",
                    category=cat,
                    amount=cut,
                    reason=(
                        f"Category '{cat}' subtotal ({current_cat_amt:.2f}) exceeded "
                        f"policy sub-limit ({sublimit:.2f})."
                    ),
                    document_name=rules.policy_document_name,
                    page_number=rules.policy_page_reference,
                    requires_human_review=True,
                )
            )

    gross_total = _q(sum(gross_by_category.values(), Decimal("0.00")))
    running_eligible = _q(sum(eligible_by_category.values(), Decimal("0.00")))

    # 6. Policy deductible
    if rules.deductible_amount > Decimal("0.00") and running_eligible > Decimal("0.00"):
        deductible_cut = min(running_eligible, rules.deductible_amount)
        running_eligible = _q(running_eligible - deductible_cut)
        deductions.append(
            ExpenseDeduction(
                rule="deductible",
                category="policy_level",
                amount=deductible_cut,
                reason=f"Applied policy deductible of {deductible_cut:.2f}.",
                document_name=rules.policy_document_name,
                page_number=rules.policy_page_reference,
                requires_human_review=False,
            )
        )

    # 7. Policy co-payment percentage
    if rules.copay_percent > Decimal("0.00") and running_eligible > Decimal("0.00"):
        copay_cut = _q(running_eligible * (rules.copay_percent / Decimal("100")))
        running_eligible = _q(max(Decimal("0.00"), running_eligible - copay_cut))
        deductions.append(
            ExpenseDeduction(
                rule="co_payment",
                category="policy_level",
                amount=copay_cut,
                reason=f"Applied {rules.copay_percent:.2f}% policy co-payment.",
                document_name=rules.policy_document_name,
                page_number=rules.policy_page_reference,
                requires_human_review=False,
            )
        )

    # 8. Overall sum-insured cap
    if rules.sum_insured is not None and running_eligible > rules.sum_insured:
        cap_cut = _q(running_eligible - rules.sum_insured)
        running_eligible = rules.sum_insured
        deductions.append(
            ExpenseDeduction(
                rule="sum_insured_limit",
                category="policy_level",
                amount=cap_cut,
                reason=f"Capped provisional eligible amount at sum insured ({rules.sum_insured:.2f}).",
                document_name=rules.policy_document_name,
                page_number=rules.policy_page_reference,
                requires_human_review=True,
            )
        )

    provisional_eligible = _q(max(Decimal("0.00"), running_eligible))
    total_deductions = _q(gross_total - provisional_eligible)

    # Filter non-zero categories cleanly while preserving full auditability
    nonzero_gross = {k: v for k, v in gross_by_category.items() if v > Decimal("0.00")}
    nonzero_eligible = {
        k: v for k, v in eligible_by_category.items() if v > Decimal("0.00")
    }

    return ExpenseCalculationOutcome(
        calculation_status="calculated",
        provisional_eligible_amount=provisional_eligible,
        gross_billed_amount=gross_total,
        total_deductions=total_deductions,
        gross_by_category=nonzero_gross,
        eligible_by_category=nonzero_eligible,
        deductions=tuple(deductions),
        duplicate_items_deducted=tuple(duplicate_items),
        excluded_items=tuple(excluded_items),
        unresolved_items=tuple(dict.fromkeys(unresolved)),
        warnings=tuple(dict.fromkeys(warnings)),
        errors=(),
    )
