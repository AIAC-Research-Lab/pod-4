"""Simple deterministic keyword and section-based policy clause retriever."""

from collections.abc import Sequence
import re

from app.agents.policy_interpretation.schemas import (
    PolicyRuleCategory,
    PolicySectionChunk,
    RetrievedClause,
)

# Maps Document Intelligence `clause_type` hints to PolicyRuleCategory.
_CLAUSE_TYPE_HINT_MAP: dict[str, PolicyRuleCategory] = {
    "coverage": PolicyRuleCategory.COVERAGE,
    "waiting_period": PolicyRuleCategory.WAITING_PERIOD,
    "exclusion": PolicyRuleCategory.EXCLUSION,
    "room_rent_limit": PolicyRuleCategory.ROOM_RENT_LIMIT,
    "copayment": PolicyRuleCategory.COPAYMENT,
    "deductible": PolicyRuleCategory.DEDUCTIBLE,
    "sub_limit": PolicyRuleCategory.SUB_LIMIT,
}

# Deterministic keyword sets per policy rule category.
CATEGORY_KEYWORDS: dict[PolicyRuleCategory, tuple[str, ...]] = {
    PolicyRuleCategory.COVERAGE: (
        "coverage",
        "covered",
        "inpatient",
        "hospitalisation",
        "hospitalization",
        "sum insured",
        "indemnity",
        "pre-hospitalisation",
        "pre-hospitalization",
        "post-hospitalisation",
        "post-hospitalization",
        "day care",
        "medically necessary",
        "schedule of benefits",
    ),
    PolicyRuleCategory.WAITING_PERIOD: (
        "waiting period",
        "pre-existing disease",
        "pre-existing condition",
        "ped",
        "initial waiting",
        "specific disease",
        "specific ailment",
        "continuous coverage",
        "policy inception",
    ),
    PolicyRuleCategory.EXCLUSION: (
        "exclusion",
        "exclusions",
        "excluded",
        "not covered",
        "not payable",
        "non-payable",
        "non payable",
        "shall not be liable",
        "permanent exclusion",
        "cosmetic",
        "experimental",
        "unproven",
    ),
    PolicyRuleCategory.ROOM_RENT_LIMIT: (
        "room rent",
        "room category",
        "icu",
        "intensive care",
        "single private room",
        "twin sharing",
        "general ward",
        "nursing charges",
        "proportionate deduction",
    ),
    PolicyRuleCategory.COPAYMENT: (
        "co-pay",
        "copay",
        "co-payment",
        "co payment",
        "copayment",
        "senior citizen",
        "voluntary co-pay",
    ),
    PolicyRuleCategory.DEDUCTIBLE: (
        "deductible",
        "excess clause",
        "compulsory excess",
        "aggregate deductible",
        "per claim deductible",
    ),
    PolicyRuleCategory.SUB_LIMIT: (
        "sub-limit",
        "sublimit",
        "sub limit",
        "capping",
        "capped at",
        "maximum payable",
        "cataract",
        "maternity",
        "joint replacement",
        "hernia",
        "dialysis",
        "modern treatment",
    ),
}

_TARGET_CATEGORIES: tuple[PolicyRuleCategory, ...] = (
    PolicyRuleCategory.COVERAGE,
    PolicyRuleCategory.WAITING_PERIOD,
    PolicyRuleCategory.EXCLUSION,
    PolicyRuleCategory.ROOM_RENT_LIMIT,
    PolicyRuleCategory.COPAYMENT,
    PolicyRuleCategory.DEDUCTIBLE,
    PolicyRuleCategory.SUB_LIMIT,
)


def _keyword_matches(haystack: str, keyword: str) -> bool:
    """Match a keyword/phrase safely without partial-word false positives."""
    pattern = r"(?<![a-z0-9])" + re.escape(keyword.lower()) + r"(?![a-z0-9])"
    return re.search(pattern, haystack) is not None


def _score_chunk_for_category(
    chunk: PolicySectionChunk,
    category: PolicyRuleCategory,
    *,
    query_terms: Sequence[str] = (),
) -> tuple[float, list[str]]:
    """Compute a transparent deterministic score and matched keywords for one chunk."""
    score = 0.0
    matched: list[str] = []

    hint_category = (
        _CLAUSE_TYPE_HINT_MAP.get(chunk.clause_type_hint.lower())
        if chunk.clause_type_hint
        else None
    )
    if hint_category == category:
        score += 2.0
        matched.append(f"hint:{chunk.clause_type_hint}")

    section_lower = (chunk.section_title or "").lower()
    text_lower = chunk.text.lower()

    for keyword in CATEGORY_KEYWORDS.get(category, ()):
        in_section = bool(section_lower) and _keyword_matches(section_lower, keyword)
        in_text = _keyword_matches(text_lower, keyword)
        if in_section:
            score += 1.5
        if in_text:
            score += 1.0
        if in_section or in_text:
            matched.append(keyword)

    # Apply claim/clinical query term boost only when the chunk already has
    # category relevance, so irrelevant clauses aren't promoted solely by a diagnosis.
    if score > 0.0 and query_terms:
        combined_lower = f"{section_lower}\n{text_lower}"
        for raw_term in query_terms:
            term = str(raw_term).strip().lower()
            if len(term) < 3:
                continue
            if _keyword_matches(combined_lower, term):
                score += 0.5
                matched.append(f"query:{term}")

    return score, list(dict.fromkeys(matched))


def retrieve_clauses_for_category(
    chunks: Sequence[PolicySectionChunk],
    category: PolicyRuleCategory,
    *,
    query_terms: Sequence[str] = (),
    top_k: int | None = 10,
    min_score: float = 1.0,
) -> list[RetrievedClause]:
    """Retrieve and rank policy chunks relevant to a single PolicyRuleCategory."""
    if top_k is not None and top_k < 1:
        raise ValueError("top_k must be >= 1 when specified.")
    if min_score < 0.0:
        raise ValueError("min_score must be >= 0.0.")
    if not chunks:
        return []

    scored: list[RetrievedClause] = []
    for chunk in chunks:
        score, matched = _score_chunk_for_category(
            chunk, category, query_terms=query_terms
        )
        if score >= min_score:
            scored.append(
                RetrievedClause(
                    chunk=chunk,
                    category=category,
                    matched_keywords=matched,
                    relevance_score=score,
                )
            )

    scored.sort(
        key=lambda item: (
            -item.relevance_score,
            item.chunk.page_number if item.chunk.page_number is not None else 999999,
            item.chunk.chunk_id,
        )
    )
    if top_k is not None:
        return scored[:top_k]
    return scored


def retrieve_all_clauses(
    chunks: Sequence[PolicySectionChunk],
    *,
    categories: Sequence[PolicyRuleCategory] = _TARGET_CATEGORIES,
    query_terms: Sequence[str] = (),
    top_k_per_category: int | None = 10,
    min_score: float = 1.0,
) -> dict[PolicyRuleCategory, list[RetrievedClause]]:
    """Retrieve ranked candidate chunks across all requested policy rule categories."""
    return {
        category: retrieve_clauses_for_category(
            chunks,
            category,
            query_terms=query_terms,
            top_k=top_k_per_category,
            min_score=min_score,
        )
        for category in categories
    }
