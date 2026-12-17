"""Expense Assessment agent package.

Contract: expose `async def run(state: ClaimState) -> dict` with deterministic
Python financial arithmetic (`decimal.Decimal`).
"""

from app.agents.expense_assessment.agent import run
from app.agents.expense_assessment.calculator import (
    PolicyExpenseRules,
    calculate_provisional_expenses,
)
from app.agents.expense_assessment.categorizer import (
    EXPENSE_CATEGORIES,
    categorize_claim_expenses,
    classify_line_item_category,
)

__all__ = [
    "EXPENSE_CATEGORIES",
    "PolicyExpenseRules",
    "calculate_provisional_expenses",
    "categorize_claim_expenses",
    "classify_line_item_category",
    "run",
]
