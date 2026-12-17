"""Deterministic-first policy clause interpreter with guarded optional LLM support."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Any
import urllib.request

from app.agents.policy_interpretation.schemas import (
    CopaymentRule,
    CoverageRule,
    DeductibleRule,
    ExclusionRule,
    PolicyRuleCategory,
    PolicySectionChunk,
    RetrievedClause,
    RoomRentRule,
    RuleConfidenceSource,
    SubLimitRule,
    WaitingPeriodRule,
)
from app.core.config import Settings, get_settings
from app.schemas.agent import EvidenceReference, Finding
from app.schemas.enums import AgentName, FindingSeverity

_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:(INR|RS\.?|USD|\$|₹)\s*)(\d[\d,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_DURATION_RE = re.compile(r"\b(\d+)\s*(days?|months?|years?)\b", re.IGNORECASE)
_AGE_RE = re.compile(
    r"(?:age(?:d)?\s*(?:above|over|>=|of)?\s*|above\s+age\s+|senior\s+citizen[s]?\s*\(?\s*)(\d{2})\s*(?:\+|years?|yrs?)?",
    re.IGNORECASE,
)

_SYMBOL_TO_ISO: dict[str, str] = {
    "INR": "INR",
    "RS": "INR",
    "RS.": "INR",
    "₹": "INR",
    "USD": "USD",
    "$": "USD",
}

_KNOWN_SUBLIMIT_PROCEDURES: tuple[tuple[str, str], ...] = (
    ("cataract", "Cataract surgery"),
    ("maternity", "Maternity expenses"),
    ("joint replacement", "Joint replacement"),
    ("knee replacement", "Knee replacement"),
    ("hernia", "Hernia repair"),
    ("dialysis", "Dialysis"),
    ("modern treatment", "Modern treatments"),
    ("robotic", "Robotic surgery"),
    ("angioplasty", "Angioplasty"),
    ("appendectomy", "Appendectomy"),
)


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _parse_decimal(raw_number: str) -> Decimal | None:
    cleaned = raw_number.replace(",", "").strip()
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None


def _extract_first_amount(
    text: str, default_currency: str
) -> tuple[Decimal | None, str | None]:
    match = _CURRENCY_AMOUNT_RE.search(text)
    if not match:
        return None, None
    raw_symbol = match.group(1).upper().strip()
    currency = _SYMBOL_TO_ISO.get(raw_symbol, default_currency)
    amount = _parse_decimal(match.group(2))
    return amount, currency


def _extract_first_percent(text: str) -> Decimal | None:
    match = _PERCENT_RE.search(text)
    if not match:
        return None
    val = _parse_decimal(match.group(1))
    if val is not None and Decimal("0") <= val <= Decimal("100"):
        return val
    return None


def _build_evidence_list(
    chunk: PolicySectionChunk, *, scoped_quote: str | None = None
) -> list[EvidenceReference]:
    quote_text = scoped_quote.strip() if scoped_quote and scoped_quote.strip() else chunk.text
    if chunk.evidence is not None:
        return [chunk.evidence.model_copy(update={"quote": quote_text})]
    return [
        EvidenceReference(
            document_id=chunk.document_id,
            document_name=chunk.document_name,
            page_number=chunk.page_number,
            section=chunk.section_title,
            quote=quote_text,
        )
    ]


def _chunk_confidence(chunk: PolicySectionChunk, base: float = 0.85) -> float:
    if chunk.ocr_confidence is not None:
        return round(min(base, max(0.3, chunk.ocr_confidence)), 2)
    return base


def _interpret_coverage_chunk(
    chunk: PolicySectionChunk, index: int, default_currency: str
) -> tuple[CoverageRule, list[str]]:
    text = chunk.text
    lower = text.lower()
    sum_insured = None
    currency = None

    si_match = re.search(
        r"(?<!of\s)(?:sum\s+insured(?:\s+(?:is|of|limit))?|coverage\s+(?:up\s+to|limit)|maximum\s+liability)"
        r"\s*[:\-=]?\s*(?:(INR|RS\.?|USD|\$|₹)\s*)(\d[\d,]*(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if si_match:
        currency = _SYMBOL_TO_ISO.get(si_match.group(1).upper().strip(), default_currency)
        sum_insured = _parse_decimal(si_match.group(2))
    elif ("sum insured" in lower and "of sum insured" not in lower) or "covered" in lower:
        sum_insured, currency = _extract_first_amount(text, default_currency)

    conditions: list[str] = []
    if "medically necessary" in lower:
        conditions.append("Treatment must be medically necessary")
    if "24 hours" in lower or "24 hrs" in lower:
        conditions.append("Minimum 24 hours inpatient hospitalisation")
    if "pre-hospitalisation" in lower or "pre-hospitalization" in lower:
        conditions.append("Pre-hospitalisation expenses covered per policy terms")
    if "post-hospitalisation" in lower or "post-hospitalization" in lower:
        conditions.append("Post-hospitalisation expenses covered per policy terms")
    if "day care" in lower:
        conditions.append("Day care procedures covered per schedule")

    rule = CoverageRule(
        rule_id=f"cov-{index}",
        title=chunk.section_title or "Inpatient Coverage Condition",
        clause_text=text,
        evidence=_build_evidence_list(chunk),
        confidence=_chunk_confidence(chunk, 0.88 if sum_insured is not None else 0.78),
        conditions=conditions,
        sum_insured=sum_insured,
        currency=currency,
        applicability_notes=(
            f"Sum Insured identified as {currency} {sum_insured}."
            if sum_insured is not None
            else "Coverage condition identified without explicit Sum Insured figure in this clause."
        ),
    )
    return rule, []


def _interpret_waiting_period_chunk(
    chunk: PolicySectionChunk, index: int
) -> tuple[WaitingPeriodRule, list[str]]:
    text = chunk.text
    lower = text.lower()

    if "pre-existing" in lower or re.search(r"\bped\b", lower):
        waiting_type = "pre_existing_disease"
    elif "initial" in lower or "inception" in lower:
        waiting_type = "initial"
    elif "specific" in lower:
        waiting_type = "specific_disease"
    else:
        waiting_type = "general"

    duration_value: int | None = None
    duration_unit: str | None = None
    dur_match = _DURATION_RE.search(text)
    if dur_match:
        duration_value = int(dur_match.group(1))
        raw_unit = dur_match.group(2).lower()
        if raw_unit.startswith("day"):
            duration_unit = "days"
        elif raw_unit.startswith("month"):
            duration_unit = "months"
        elif raw_unit.startswith("year"):
            duration_unit = "years"

    ambiguous: list[str] = []
    uncertainty = None
    if duration_value is None:
        uncertainty = (
            "Waiting period clause detected, but no explicit duration (days/months/years) "
            "was found in the extracted text."
        )
        ambiguous.append(
            f"Waiting period duration unclear in '{chunk.document_name}' "
            f"(page {chunk.page_number or 'unknown'})."
        )

    applies_to = [waiting_type.replace("_", " ")]
    rule = WaitingPeriodRule(
        rule_id=f"wait-{index}",
        title=chunk.section_title or f"Waiting Period ({waiting_type})",
        clause_text=text,
        evidence=_build_evidence_list(chunk),
        confidence=_chunk_confidence(chunk, 0.9 if duration_value is not None else 0.6),
        uncertainty_note=uncertainty,
        waiting_type=waiting_type,
        duration_value=duration_value,
        duration_unit=duration_unit,  # type: ignore[arg-type]
        applies_to_conditions=applies_to,
        applicability_notes=(
            f"{duration_value} {duration_unit} waiting period ({waiting_type})."
            if duration_value is not None
            else "Requires human verification of waiting period duration."
        ),
    )
    return rule, ambiguous


def _interpret_exclusion_chunk(
    chunk: PolicySectionChunk, index: int
) -> tuple[ExclusionRule, list[str]]:
    text = chunk.text
    scoped = _extract_scoped_segments(
        text,
        (
            "exclusion",
            "exclusions",
            "excluded",
            "not covered",
            "not payable",
            "cosmetic",
            "elective",
            "outpatient",
            "outside the policy period",
        ),
    )
    lower = scoped.lower()
    excluded_items: list[str] = []

    for candidate in (
        "cosmetic surgery",
        "cosmetic",
        "elective procedures",
        "experimental treatment",
        "experimental",
        "unproven",
        "dental",
        "obesity",
        "self-inflicted",
        "war",
        "substance abuse",
        "congenital",
        "non-payable",
        "outpatient",
        "outside the policy period",
    ):
        if candidate in lower and candidate not in excluded_items:
            excluded_items.append(candidate)

    if not excluded_items:
        first_sentence = re.split(r"[.;\n]", scoped)[0].strip()
        if first_sentence:
            excluded_items.append(first_sentence[:140])

    is_permanent = not any(
        marker in lower for marker in ("unless", "except when", "first year", "waiting")
    )

    rule = ExclusionRule(
        rule_id=f"excl-{index}",
        title=chunk.section_title or "Policy Exclusion Clause",
        clause_text=scoped if len(scoped) < len(text) else text,
        evidence=_build_evidence_list(chunk, scoped_quote=scoped),
        confidence=_chunk_confidence(chunk, 0.85),
        excluded_items_or_conditions=excluded_items,
        is_permanent_exclusion=is_permanent,
        applicability_notes=(
            "Unverified policy exclusion clause; check billed items and clinical records "
            "before treating as a claim-level exclusion."
        ),
    )
    return rule, []


_DEDUCTIBLE_NEGATION_RE = re.compile(
    r"\b(?:(?:no|zero)\s+(?:per[- ]?claim\s+|annual\s+|aggregate\s+|compulsory\s+)?(?:deductible|excess)|"
    r"without\s+(?:any\s+)?(?:deductible|excess)|"
    r"(?:deductible|excess)\s*(?:[:\-]|is|are)?\s*(?:nil|none|zero|not\s+applicable|n/?a)\b|"
    r"(?:deductible|excess)\s+(?:does\s+not|doesn't|will\s+not|shall\s+not)\s+apply)\b",
    re.IGNORECASE,
)


def _extract_scoped_segments(text: str, keywords: tuple[str, ...]) -> str:
    """Return sentences/line-pairs in `text` that match `keywords`, avoiding unrelated clauses."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    matched_parts: list[str] = []
    seen: set[str] = set()

    for idx, line in enumerate(lines):
        lower_line = line.lower()
        if any(kw in lower_line for kw in keywords):
            # If the line is a short heading/label without punctuation/numbers, include the following line too
            if len(line) <= 60 and not re.search(r"[.!?]$", line) and idx + 1 < len(lines):
                pair = f"{line} {lines[idx + 1]}"
                if pair not in seen:
                    seen.add(pair)
                    matched_parts.append(pair)
            elif line not in seen:
                seen.add(line)
                matched_parts.append(line)

    if matched_parts:
        return " ".join(matched_parts)

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    matched_sentences = [
        s for s in sentences if any(kw in s.lower() for kw in keywords)
    ]
    return " ".join(matched_sentences) if matched_sentences else text


def _interpret_room_rent_chunk(
    chunk: PolicySectionChunk, index: int, default_currency: str
) -> tuple[RoomRentRule, list[str]]:
    text = chunk.text
    scoped = _extract_scoped_segments(
        text, ("room rent", "room charge", "room", "icu", "intensive care", "ward", "bed", "proportionate")
    )
    lower = scoped.lower()

    # Split ICU portion from standard room portion when both are mentioned.
    icu_segment = ""
    room_segment = scoped
    icu_split = re.search(r"(?:^|[.;,\n])\s*(icu[^.;\n]*|intensive\s+care[^.;\n]*)", scoped, re.IGNORECASE)
    if icu_split:
        icu_segment = icu_split.group(1)
        room_segment = scoped.replace(icu_segment, " ").strip()

    daily_amount, currency = _extract_first_amount(room_segment, default_currency)
    daily_pct = _extract_first_percent(room_segment)

    icu_amount: Decimal | None = None
    icu_pct: Decimal | None = None
    icu_currency: str | None = None
    if icu_segment:
        icu_amount, icu_currency = _extract_first_amount(icu_segment, default_currency)
        icu_pct = _extract_first_percent(icu_segment)
    elif "icu" in lower or "intensive care" in lower:
        icu_amount, icu_currency = daily_amount, currency
        icu_pct = daily_pct
        daily_amount, daily_pct = None, None

    if "single private" in lower:
        room_category = "single_private"
    elif "twin" in lower or "semi-private" in lower:
        room_category = "semi_private"
    elif "general ward" in lower:
        room_category = "general_ward"
    elif (icu_amount is not None or icu_pct is not None) and daily_amount is None and daily_pct is None:
        room_category = "icu"
    else:
        room_category = "standard"

    proportionate: bool | None = None
    if "proportionate deduction" in lower:
        proportionate = "no proportionate" not in lower

    ambiguous: list[str] = []
    uncertainty = None
    if (
        daily_amount is None
        and daily_pct is None
        and icu_amount is None
        and icu_pct is None
    ):
        uncertainty = (
            "Room rent or ICU limit clause found, but no explicit daily monetary cap "
            "or Sum Insured percentage could be extracted."
        )
        ambiguous.append(
            f"Room rent/ICU numeric limit unclear in '{chunk.document_name}' "
            f"(page {chunk.page_number or 'unknown'})."
        )

    rule = RoomRentRule(
        rule_id=f"room-{index}",
        title=chunk.section_title or "Room Rent & ICU Limit",
        clause_text=scoped if len(scoped) < len(text) else text,
        evidence=_build_evidence_list(chunk, scoped_quote=scoped),
        confidence=_chunk_confidence(chunk, 0.9 if uncertainty is None else 0.58),
        uncertainty_note=uncertainty,
        room_category=room_category,
        daily_limit_amount=daily_amount,
        daily_limit_percent_of_sum_insured=daily_pct,
        icu_daily_limit_amount=icu_amount,
        icu_limit_percent_of_sum_insured=icu_pct,
        currency=currency or icu_currency,
        proportionate_deduction_applicable=proportionate,
        applicability_notes="Compare billed room category and daily tariff against policy cap.",
    )
    return rule, ambiguous


def _interpret_copayment_chunk(
    chunk: PolicySectionChunk, index: int
) -> tuple[CopaymentRule, list[str]]:
    text = chunk.text
    scoped = _extract_scoped_segments(text, ("co-pay", "copay", "co-payment", "copayment", "co pay"))
    lower = scoped.lower()
    percentage = _extract_first_percent(scoped)

    age_threshold: int | None = None
    age_match = _AGE_RE.search(scoped)
    if age_match:
        age_val = int(age_match.group(1))
        if 18 <= age_val <= 120:
            age_threshold = age_val

    if "non-network" in lower or "non network" in lower:
        applies_to = "non_network_hospital_claims"
    elif "senior" in lower or age_threshold is not None:
        applies_to = "senior_citizen_claims"
    else:
        applies_to = "all_admissible_expenses"

    ambiguous: list[str] = []
    uncertainty = None
    if percentage is None:
        uncertainty = (
            "Co-payment clause identified, but no explicit co-payment percentage "
            "was found in the extracted text."
        )
        ambiguous.append(
            f"Co-payment percentage unclear in '{chunk.document_name}' "
            f"(page {chunk.page_number or 'unknown'})."
        )

    rule = CopaymentRule(
        rule_id=f"copay-{index}",
        title=chunk.section_title or "Co-payment Clause",
        clause_text=scoped if len(scoped) < len(text) else text,
        evidence=_build_evidence_list(chunk, scoped_quote=scoped),
        confidence=_chunk_confidence(chunk, 0.9 if percentage is not None else 0.58),
        uncertainty_note=uncertainty,
        percentage=percentage,
        applies_to=applies_to,
        age_threshold=age_threshold,
        applicability_notes=(
            f"{percentage}% co-payment applies to {applies_to.replace('_', ' ')}."
            if percentage is not None
            else "Requires human verification of co-payment percentage."
        ),
    )
    return rule, ambiguous


def _interpret_deductible_chunk(
    chunk: PolicySectionChunk, index: int, default_currency: str
) -> tuple[DeductibleRule, list[str]]:
    text = chunk.text
    scoped = _extract_scoped_segments(text, ("deductible", "excess"))
    lower = scoped.lower()

    if re.search(r"\b(?:per[- ]claim|each\s+claim|every\s+claim)\b", lower):
        deductible_type = "per_claim"
    elif "aggregate" in lower or "policy year" in lower or "annual" in lower:
        deductible_type = "annual_aggregate"
    else:
        deductible_type = "unspecified"

    ambiguous: list[str] = []
    uncertainty = None

    if _DEDUCTIBLE_NEGATION_RE.search(scoped):
        amount: Decimal | None = Decimal("0.00")
        currency = default_currency
        applicability_notes = (
            f"No {deductible_type.replace('_', ' ')} deductible applies (0.00)."
            if deductible_type != "unspecified"
            else "No deductible applies (0.00)."
        )
    else:
        amount, currency = _extract_first_amount(scoped, default_currency)
        if amount is None:
            uncertainty = (
                "Deductible or excess clause identified, but no explicit monetary "
                "deductible amount was extracted."
            )
            ambiguous.append(
                f"Deductible amount unclear in '{chunk.document_name}' "
                f"(page {chunk.page_number or 'unknown'})."
            )
            applicability_notes = "Requires human verification of deductible amount."
        else:
            applicability_notes = (
                f"Deductible of {currency} {amount} ({deductible_type.replace('_', ' ')})."
            )

    rule = DeductibleRule(
        rule_id=f"ded-{index}",
        title=chunk.section_title or "Deductible / Excess Clause",
        clause_text=scoped if len(scoped) < len(text) else text,
        evidence=_build_evidence_list(chunk, scoped_quote=scoped),
        confidence=_chunk_confidence(chunk, 0.9 if amount is not None else 0.58),
        uncertainty_note=uncertainty,
        amount=amount,
        currency=currency,
        deductible_type=deductible_type,  # type: ignore[arg-type]
        applicability_notes=applicability_notes,
    )
    return rule, ambiguous


def _interpret_sub_limit_chunk(
    chunk: PolicySectionChunk, index: int, default_currency: str
) -> tuple[SubLimitRule, list[str]]:
    text = chunk.text
    lower = text.lower()
    max_amount, currency = _extract_first_amount(text, default_currency)
    max_pct = _extract_first_percent(text)

    item_name = None
    for needle, label in _KNOWN_SUBLIMIT_PROCEDURES:
        if needle in lower:
            item_name = label
            break

    if item_name is None:
        lead_match = re.match(
            r"^\s*([A-Za-z][A-Za-z\s/-]{2,60}?)\s+(?:is\s+)?(?:capped\s+at|sub-?limit|maximum\s+payable)",
            text,
            re.IGNORECASE,
        )
        if lead_match:
            item_name = lead_match.group(1).strip()
        else:
            item_name = chunk.section_title or "Specified Procedure / Treatment"

    if "per day" in lower:
        limit_basis = "per_day"
    elif "per policy year" in lower or "per year" in lower or "annual" in lower:
        limit_basis = "per_policy_year"
    elif "per claim" in lower or "per eye" in lower or "per event" in lower:
        limit_basis = "per_claim"
    else:
        limit_basis = "unspecified"

    ambiguous: list[str] = []
    uncertainty = None
    if max_amount is None and max_pct is None:
        uncertainty = (
            "Sub-limit clause identified, but no explicit monetary cap or "
            "percentage limit was extracted."
        )
        ambiguous.append(
            f"Sub-limit cap unclear for '{item_name}' in '{chunk.document_name}' "
            f"(page {chunk.page_number or 'unknown'})."
        )

    rule = SubLimitRule(
        rule_id=f"sub-{index}",
        title=chunk.section_title or f"Sub-limit: {item_name}",
        clause_text=text,
        evidence=_build_evidence_list(chunk),
        confidence=_chunk_confidence(
            chunk, 0.88 if (max_amount is not None or max_pct is not None) else 0.58
        ),
        uncertainty_note=uncertainty,
        item_or_procedure=item_name[:200],
        max_amount=max_amount,
        max_percentage_of_sum_insured=max_pct,
        currency=currency,
        limit_basis=limit_basis,  # type: ignore[arg-type]
        applicability_notes=(
            f"Cap for {item_name}: "
            + (f"{currency} {max_amount}" if max_amount is not None else f"{max_pct}% of SI")
            if (max_amount is not None or max_pct is not None)
            else f"Requires human verification of sub-limit cap for {item_name}."
        ),
    )
    return rule, ambiguous


# ---------------------------------------------------------------------------
# Guarded Optional LLM Assistance (only when llm_api_key & llm_model are set)
# ---------------------------------------------------------------------------


def _is_llm_configured(settings: Settings) -> bool:
    return bool(settings.llm_api_key.strip() and settings.llm_model.strip())


def _number_token_in_text(number_val: Decimal | int | float, source_text: str) -> bool:
    """Verify every LLM-supplied number literally appears in the source chunk."""
    normalized_source = source_text.replace(",", "")
    raw_str = format(number_val, "f") if isinstance(number_val, Decimal) else str(number_val)
    stripped = raw_str.rstrip("0").rstrip(".") if "." in raw_str else raw_str
    candidates = {raw_str, stripped}
    return any(
        re.search(rf"(?<!\d){re.escape(cand)}(?!\d)", normalized_source) is not None
        for cand in candidates
        if cand
    )


def _find_matching_chunk(
    quote: str, chunks_by_id: dict[str, PolicySectionChunk], chunk_id: str | None
) -> PolicySectionChunk | None:
    norm_quote = _normalize_whitespace(quote)
    if not norm_quote:
        return None
    if chunk_id and chunk_id in chunks_by_id:
        candidate = chunks_by_id[chunk_id]
        if norm_quote in _normalize_whitespace(candidate.text):
            return candidate
    for candidate in chunks_by_id.values():
        if norm_quote in _normalize_whitespace(candidate.text):
            return candidate
    return None


LlmRequester = Callable[[str, dict[str, str], dict[str, Any], int], Awaitable[dict[str, Any]]]


def _post_json_sync(
    endpoint: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_seconds: int,
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


async def _run_optional_llm_enrichment(
    *,
    retrieved_by_category: dict[PolicyRuleCategory, list[RetrievedClause]],
    settings: Settings,
    llm_requester: LlmRequester | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Ask configured LLM to annotate applicability notes strictly from retrieved quotes.

    Returns (validated_annotations, warnings). Never invents numbers or unquoted clauses.
    """
    if not _is_llm_configured(settings):
        return [], []

    if settings.llm_provider.strip().lower() != "openai_compatible":
        return [], [
            f"Unsupported LLM provider '{settings.llm_provider}' for policy_interpretation; "
            "continuing with deterministic rules only."
        ]

    chunks_by_id: dict[str, PolicySectionChunk] = {}
    prompt_chunks: list[dict[str, Any]] = []
    for category, items in retrieved_by_category.items():
        for retrieved in items[:3]:
            c = retrieved.chunk
            if c.chunk_id not in chunks_by_id:
                chunks_by_id[c.chunk_id] = c
                prompt_chunks.append(
                    {
                        "chunk_id": c.chunk_id,
                        "category_hint": category.value,
                        "page_number": c.page_number,
                        "section_title": c.section_title,
                        "text": c.text,
                    }
                )

    if not prompt_chunks:
        return [], []

    base_url = (settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
    endpoint = f"{base_url}/chat/completions"
    system_prompt = (
        "You are a medical insurance policy clause analyzer. "
        "ONLY summarize clauses from the provided JSON chunks. "
        "NEVER invent numbers, percentages, limits, or clauses. "
        "Return strict JSON: {\"annotations\": [{\"chunk_id\": \"...\", "
        "\"quote\": \"exact substring from chunk\", \"applicability_note\": \"...\", "
        "\"referenced_numbers\": []}]}."
    )
    payload = {
        "model": settings.llm_model,
        "temperature": settings.llm_temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(prompt_chunks)},
        ],
    }
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }

    try:
        if llm_requester is not None:
            body = await llm_requester(
                endpoint, headers, payload, settings.llm_timeout_seconds
            )
        else:
            body = await asyncio.to_thread(
                _post_json_sync,
                endpoint,
                headers,
                payload,
                settings.llm_timeout_seconds,
            )
        raw_content = body["choices"][0]["message"]["content"]
        parsed = json.loads(raw_content)
    except Exception as exc:
        return [], [
            f"Optional LLM policy interpretation failed ({type(exc).__name__}); "
            "using deterministic extraction only."
        ]

    raw_annotations = parsed.get("annotations") if isinstance(parsed, dict) else None
    if not isinstance(raw_annotations, list):
        return [], [
            "Optional LLM response did not match expected JSON schema; "
            "using deterministic extraction only."
        ]

    validated: list[dict[str, Any]] = []
    warnings: list[str] = []
    for entry in raw_annotations:
        if not isinstance(entry, dict):
            continue
        quote = str(entry.get("quote") or "").strip()
        note = str(entry.get("applicability_note") or "").strip()
        chunk_id = str(entry.get("chunk_id") or "").strip() or None
        matched_chunk = _find_matching_chunk(quote, chunks_by_id, chunk_id)
        if matched_chunk is None or not note:
            warnings.append(
                "Discarded ungrounded LLM policy annotation whose quote was not found verbatim in source chunks."
            )
            continue

        # Reject any hallucinated numbers not present in the source chunk.
        nums = entry.get("referenced_numbers", [])
        if isinstance(nums, list):
            invalid_number = False
            for num in nums:
                if isinstance(num, (int, float)) and not isinstance(num, bool):
                    if not _number_token_in_text(num, matched_chunk.text):
                        invalid_number = True
                        break
                elif isinstance(num, str):
                    dec = _parse_decimal(num)
                    if dec is not None and not _number_token_in_text(dec, matched_chunk.text):
                        invalid_number = True
                        break
            if invalid_number:
                warnings.append(
                    f"Discarded LLM annotation for chunk '{matched_chunk.chunk_id}' "
                    "because it referenced a number absent from source text."
                )
                continue

        validated.append(
            {
                "chunk_id": matched_chunk.chunk_id,
                "quote": quote,
                "applicability_note": note,
            }
        )

    return validated, warnings


# ---------------------------------------------------------------------------
# Public Interpretation Pipeline & Finding Builder
# ---------------------------------------------------------------------------


def _build_finding_from_rule(rule: Any, severity: FindingSeverity) -> Finding:
    evidence_list: list[EvidenceReference] = list(rule.evidence)
    first_ev = evidence_list[0] if evidence_list else None
    page_ref = first_ev.page_number if first_ev else None
    source_doc = first_ev.document_name if first_ev else "unknown_policy_document"
    source_doc_id = first_ev.document_id if first_ev else None

    uncertainty = rule.uncertainty_note
    if page_ref is None and not uncertainty:
        uncertainty = (
            "Clause extracted without a verified 1-based page number; "
            "confirm exact page location in the source policy document."
        )

    description = f"{rule.title}: {rule.clause_text}"
    if rule.applicability_notes:
        description = f"{description} ({rule.applicability_notes})"

    return Finding(
        agent_name=AgentName.POLICY_INTERPRETATION,
        category=rule.category.value,
        description=description,
        severity=severity,
        supporting_evidence=evidence_list,
        source_document=source_doc,
        source_document_id=source_doc_id,
        page_reference=page_ref,
        confidence=rule.confidence,
        uncertainty_note=uncertainty,
    )


async def interpret_retrieved_clauses(
    retrieved_by_category: dict[PolicyRuleCategory, list[RetrievedClause]],
    *,
    default_currency: str = "INR",
    settings: Settings | None = None,
    llm_requester: LlmRequester | None = None,
) -> dict[str, Any]:
    """Interpret retrieved policy chunks into structured rules and grounded findings."""
    coverage_rules: list[CoverageRule] = []
    waiting_periods: list[WaitingPeriodRule] = []
    exclusions: list[ExclusionRule] = []
    room_rent_limits: list[RoomRentRule] = []
    copayments: list[CopaymentRule] = []
    deductibles: list[DeductibleRule] = []
    sub_limits: list[SubLimitRule] = []

    missing_or_ambiguous: list[str] = []
    findings: list[Finding] = []
    warnings: list[str] = []

    def deduped_chunks(category: PolicyRuleCategory) -> list[PolicySectionChunk]:
        seen: set[str] = set()
        result: list[PolicySectionChunk] = []
        for item in retrieved_by_category.get(category, []):
            cid = item.chunk.chunk_id
            if cid not in seen:
                seen.add(cid)
                result.append(item.chunk)
        return result

    room_rent_chunks = deduped_chunks(PolicyRuleCategory.ROOM_RENT_LIMIT)
    room_rent_chunk_ids = {c.chunk_id for c in room_rent_chunks}

    def _is_pure_room_rent_chunk(chunk: PolicySectionChunk) -> bool:
        if chunk.chunk_id not in room_rent_chunk_ids:
            return False
        lower_text = f"{chunk.section_title or ''} {chunk.text}".lower()
        has_coverage_terms = any(
            kw in lower_text
            for kw in ("inpatient", "hospitalisation", "hospitalization", "medically necessary")
        )
        has_procedure_sublimit = any(
            needle in lower_text for needle, _ in _KNOWN_SUBLIMIT_PROCEDURES
        )
        return not has_coverage_terms and not has_procedure_sublimit

    for idx, chunk in enumerate(deduped_chunks(PolicyRuleCategory.COVERAGE), start=1):
        if _is_pure_room_rent_chunk(chunk):
            continue
        rule, amb = _interpret_coverage_chunk(chunk, idx, default_currency)
        coverage_rules.append(rule)
        missing_or_ambiguous.extend(amb)
        sev = FindingSeverity.LOW if rule.sum_insured is None else FindingSeverity.INFO
        findings.append(_build_finding_from_rule(rule, sev))

    for idx, chunk in enumerate(deduped_chunks(PolicyRuleCategory.WAITING_PERIOD), start=1):
        rule, amb = _interpret_waiting_period_chunk(chunk, idx)
        waiting_periods.append(rule)
        missing_or_ambiguous.extend(amb)
        findings.append(_build_finding_from_rule(rule, FindingSeverity.MEDIUM))

    for idx, chunk in enumerate(deduped_chunks(PolicyRuleCategory.EXCLUSION), start=1):
        rule, amb = _interpret_exclusion_chunk(chunk, idx)
        exclusions.append(rule)
        missing_or_ambiguous.extend(amb)
        findings.append(_build_finding_from_rule(rule, FindingSeverity.INFO))

    for idx, chunk in enumerate(room_rent_chunks, start=1):
        rule, amb = _interpret_room_rent_chunk(chunk, idx, default_currency)
        room_rent_limits.append(rule)
        missing_or_ambiguous.extend(amb)
        sev = FindingSeverity.MEDIUM if rule.uncertainty_note else FindingSeverity.INFO
        findings.append(_build_finding_from_rule(rule, sev))

    for idx, chunk in enumerate(deduped_chunks(PolicyRuleCategory.COPAYMENT), start=1):
        rule, amb = _interpret_copayment_chunk(chunk, idx)
        copayments.append(rule)
        missing_or_ambiguous.extend(amb)
        sev = FindingSeverity.MEDIUM if rule.uncertainty_note else FindingSeverity.INFO
        findings.append(_build_finding_from_rule(rule, sev))

    for idx, chunk in enumerate(deduped_chunks(PolicyRuleCategory.DEDUCTIBLE), start=1):
        rule, amb = _interpret_deductible_chunk(chunk, idx, default_currency)
        deductibles.append(rule)
        missing_or_ambiguous.extend(amb)
        sev = (
            FindingSeverity.INFO
            if rule.amount is not None and rule.amount == Decimal("0.00")
            else FindingSeverity.MEDIUM
        )
        findings.append(_build_finding_from_rule(rule, sev))

    for idx, chunk in enumerate(deduped_chunks(PolicyRuleCategory.SUB_LIMIT), start=1):
        if _is_pure_room_rent_chunk(chunk):
            continue
        rule, amb = _interpret_sub_limit_chunk(chunk, idx, default_currency)
        sub_limits.append(rule)
        missing_or_ambiguous.extend(amb)
        findings.append(_build_finding_from_rule(rule, FindingSeverity.MEDIUM))

    active_settings = settings if settings is not None else get_settings()
    llm_notes, llm_warnings = await _run_optional_llm_enrichment(
        retrieved_by_category=retrieved_by_category,
        settings=active_settings,
        llm_requester=llm_requester,
    )
    warnings.extend(llm_warnings)

    llm_assisted = bool(llm_notes)
    if llm_notes:
        note_by_quote = {
            _normalize_whitespace(n["quote"]): n["applicability_note"]
            for n in llm_notes
        }
        all_rule_lists = (
            coverage_rules,
            waiting_periods,
            exclusions,
            room_rent_limits,
            copayments,
            deductibles,
            sub_limits,
        )
        for rule_list in all_rule_lists:
            for rule in rule_list:
                norm_clause = _normalize_whitespace(rule.clause_text)
                for q, note in note_by_quote.items():
                    if q in norm_clause:
                        rule.source_method = RuleConfidenceSource.HYBRID
                        rule.applicability_notes = (
                            f"{rule.applicability_notes} LLM note: {note}"
                            if rule.applicability_notes
                            else f"LLM note: {note}"
                        )
                        break

    return {
        "coverage_rules": coverage_rules,
        "waiting_periods": waiting_periods,
        "exclusions": exclusions,
        "room_rent_limits": room_rent_limits,
        "copayments": copayments,
        "deductibles": deductibles,
        "sub_limits": sub_limits,
        "missing_or_ambiguous_clauses": list(dict.fromkeys(missing_or_ambiguous)),
        "findings": findings,
        "warnings": list(dict.fromkeys(warnings)),
        "llm_assisted": llm_assisted,
    }
