"""Explainable deterministic anomaly detectors (never declare fraud)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.agents.anomaly_detection.rules import (
    AnomalyDetectionConfig,
    NormalizedDocumentRecord,
    NormalizedLineItem,
    normalize_text_key,
    parse_decimal,
    parse_iso_date,
)
from app.schemas import (
    AgentName,
    Claim,
    EvidenceReference,
    Finding,
    FindingSeverity,
)


def _evidence(
    *,
    doc_id: Any,
    doc_name: str,
    page_number: int | None,
    quote: str,
    section: str | None = None,
) -> EvidenceReference:
    return EvidenceReference(
        document_id=doc_id,
        document_name=doc_name,
        page_number=page_number,
        section=section,
        quote=quote,
    )


def detect_duplicate_document_hashes(
    records: list[NormalizedDocumentRecord],
) -> tuple[list[Finding], list[dict[str, Any]]]:
    """Flag multiple uploaded documents with identical SHA-256 content hashes."""
    by_hash: dict[str, list[NormalizedDocumentRecord]] = defaultdict(list)
    for rec in records:
        if rec.file_hash:
            by_hash[rec.file_hash].append(rec)

    findings: list[Finding] = []
    duplicate_groups: list[dict[str, Any]] = []

    for file_hash, group in by_hash.items():
        if len(group) < 2:
            continue
        doc_names = [r.document_name for r in group]
        primary = group[0]
        duplicate_groups.append(
            {
                "file_hash": file_hash,
                "document_names": doc_names,
                "document_ids": [
                    str(r.document_id) if r.document_id else None for r in group
                ],
            }
        )
        findings.append(
            Finding(
                agent_name=AgentName.ANOMALY_DETECTION,
                category="duplicate_document_hash",
                description=(
                    f"Identical file hash ({file_hash[:12]}...) detected across "
                    f"{len(group)} uploaded documents: {', '.join(doc_names)}."
                ),
                severity=FindingSeverity.HIGH,
                supporting_evidence=[
                    _evidence(
                        doc_id=r.document_id,
                        doc_name=r.document_name,
                        page_number=r.page_number,
                        section="Document Metadata",
                        quote=f"SHA-256={file_hash}",
                    )
                    for r in group
                ],
                source_document=primary.document_name,
                source_document_id=primary.document_id,
                page_reference=primary.page_number,
                confidence=1.0,
                uncertainty_note=(
                    "Identical uploads can occur accidentally during multi-file submission "
                    "and require examiner confirmation rather than implying intent."
                ),
            )
        )

    return findings, duplicate_groups


def detect_repeated_invoice_numbers(
    records: list[NormalizedDocumentRecord],
) -> tuple[list[Finding], list[str]]:
    """Flag invoice or bill numbers appearing across multiple documents or entries."""
    occurrences: dict[str, list[tuple[NormalizedDocumentRecord, str]]] = defaultdict(list)
    for rec in records:
        for inv in rec.invoice_numbers:
            key = normalize_text_key(inv)
            if key:
                occurrences[key].append((rec, inv))

    findings: list[Finding] = []
    repeated_numbers: list[str] = []

    for _norm_key, hits in occurrences.items():
        if len(hits) < 2:
            continue
        display_num = hits[0][1]
        repeated_numbers.append(display_num)
        primary_rec = hits[0][0]
        findings.append(
            Finding(
                agent_name=AgentName.ANOMALY_DETECTION,
                category="repeated_invoice_number",
                description=(
                    f"Invoice/bill number '{display_num}' appears {len(hits)} times "
                    f"across claim records ({', '.join(r.document_name for r, _ in hits)})."
                ),
                severity=FindingSeverity.HIGH,
                supporting_evidence=[
                    _evidence(
                        doc_id=rec.document_id,
                        doc_name=rec.document_name,
                        page_number=rec.page_number or 1,
                        section="Invoice Header",
                        quote=f"Invoice Number: {raw_inv}",
                    )
                    for rec, raw_inv in hits
                ],
                source_document=primary_rec.document_name,
                source_document_id=primary_rec.document_id,
                page_reference=primary_rec.page_number or 1,
                confidence=0.95,
                uncertainty_note=(
                    "A repeated invoice number may reflect a duplicate upload, revised bill, "
                    "or split summary copy; examiner verification against original hospital "
                    "records is required."
                ),
            )
        )

    return findings, repeated_numbers


def detect_conflicting_invoice_totals(
    claim: Claim,
    records: list[NormalizedDocumentRecord],
    config: AnomalyDetectionConfig,
) -> list[Finding]:
    """Check internal bill line-item sums against stated totals and claim total."""
    findings: list[Finding] = []
    bill_totals_sum = Decimal("0.00")
    bill_evidence: list[EvidenceReference] = []

    for rec in records:
        item_amounts = [
            item.amount for item in rec.line_items if item.amount is not None
        ]
        if rec.stated_total is not None:
            bill_totals_sum += rec.stated_total
            bill_evidence.append(
                _evidence(
                    doc_id=rec.document_id,
                    doc_name=rec.document_name,
                    page_number=rec.page_number or 1,
                    section="Bill Summary",
                    quote=f"Stated invoice total: {rec.stated_total} {claim.currency}",
                )
            )

        if rec.stated_total is not None and item_amounts:
            computed_sum = sum(item_amounts, Decimal("0.00"))
            diff = abs(computed_sum - rec.stated_total)
            if diff > config.total_mismatch_tolerance:
                findings.append(
                    Finding(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        category="conflicting_invoice_total",
                        description=(
                            f"Document '{rec.document_name}' states total "
                            f"{rec.stated_total} {claim.currency}, whereas extracted "
                            f"line items sum to {computed_sum} {claim.currency} "
                            f"(difference: {diff} {claim.currency})."
                        ),
                        severity=FindingSeverity.HIGH,
                        supporting_evidence=[
                            _evidence(
                                doc_id=rec.document_id,
                                doc_name=rec.document_name,
                                page_number=rec.page_number or 1,
                                section="Invoice Total",
                                quote=(
                                    f"Stated total {rec.stated_total} vs line-item sum "
                                    f"{computed_sum} ({len(item_amounts)} items)"
                                ),
                            )
                        ],
                        source_document=rec.document_name,
                        source_document_id=rec.document_id,
                        page_reference=rec.page_number or 1,
                        confidence=0.9,
                        uncertainty_note=(
                            "Discrepancy may stem from unextracted tax/discount lines, "
                            "OCR truncation, or an arithmetic error on the hospital bill."
                        ),
                    )
                )

    if bill_evidence and claim.claimed_amount > Decimal("0.00"):
        claim_diff = abs(bill_totals_sum - claim.claimed_amount)
        if claim_diff > config.total_mismatch_tolerance:
            first_doc = bill_evidence[0]
            findings.append(
                Finding(
                    agent_name=AgentName.ANOMALY_DETECTION,
                    category="conflicting_invoice_total",
                    description=(
                        f"Combined stated invoice totals ({bill_totals_sum} {claim.currency}) "
                        f"differ from submitted claimed_amount ({claim.claimed_amount} "
                        f"{claim.currency}) by {claim_diff} {claim.currency}."
                    ),
                    severity=FindingSeverity.MEDIUM,
                    supporting_evidence=bill_evidence,
                    source_document=first_doc.document_name,
                    source_document_id=first_doc.document_id,
                    page_reference=first_doc.page_number,
                    confidence=0.88,
                    uncertainty_note=(
                        "Claimed amount may exclude non-medical items, pre/post-"
                        "hospitalisation receipts, or include duplicate invoices."
                    ),
                )
            )

    return findings


def detect_date_inconsistencies(
    claim: Claim,
    records: list[NormalizedDocumentRecord],
    medical_verification: dict[str, Any],
    config: AnomalyDetectionConfig,
) -> list[Finding]:
    """Identify date mismatches across claim metadata, documents, and medical verification."""
    findings: list[Finding] = []
    grace = timedelta(days=config.date_grace_days)

    window_start: date | None = (
        claim.admission_date - grace if claim.admission_date else None
    )
    window_end: date | None = (
        claim.discharge_date + grace if claim.discharge_date else None
    )

    for rec in records:
        if (
            rec.admission_date is not None
            and rec.discharge_date is not None
            and rec.discharge_date < rec.admission_date
        ):
            findings.append(
                Finding(
                    agent_name=AgentName.ANOMALY_DETECTION,
                    category="date_inconsistency",
                    description=(
                        f"Document '{rec.document_name}' lists discharge date "
                        f"{rec.discharge_date.isoformat()} earlier than admission date "
                        f"{rec.admission_date.isoformat()}."
                    ),
                    severity=FindingSeverity.HIGH,
                    supporting_evidence=[
                        _evidence(
                            doc_id=rec.document_id,
                            doc_name=rec.document_name,
                            page_number=rec.page_number or 1,
                            section="Admission/Discharge Dates",
                            quote=(
                                f"Admission: {rec.admission_date.isoformat()}, "
                                f"Discharge: {rec.discharge_date.isoformat()}"
                            ),
                        )
                    ],
                    source_document=rec.document_name,
                    source_document_id=rec.document_id,
                    page_reference=rec.page_number or 1,
                    confidence=0.95,
                )
            )

        if (
            claim.admission_date is not None
            and rec.admission_date is not None
            and rec.admission_date != claim.admission_date
        ):
            findings.append(
                Finding(
                    agent_name=AgentName.ANOMALY_DETECTION,
                    category="date_inconsistency",
                    description=(
                        f"Admission date in '{rec.document_name}' "
                        f"({rec.admission_date.isoformat()}) conflicts with claim "
                        f"admission_date ({claim.admission_date.isoformat()})."
                    ),
                    severity=FindingSeverity.MEDIUM,
                    supporting_evidence=[
                        _evidence(
                            doc_id=rec.document_id,
                            doc_name=rec.document_name,
                            page_number=rec.page_number or 1,
                            section="Admission Metadata",
                            quote=f"Document admission_date={rec.admission_date.isoformat()}",
                        )
                    ],
                    source_document=rec.document_name,
                    source_document_id=rec.document_id,
                    page_reference=rec.page_number or 1,
                    confidence=0.9,
                )
            )

        if (
            claim.discharge_date is not None
            and rec.discharge_date is not None
            and rec.discharge_date != claim.discharge_date
        ):
            findings.append(
                Finding(
                    agent_name=AgentName.ANOMALY_DETECTION,
                    category="date_inconsistency",
                    description=(
                        f"Discharge date in '{rec.document_name}' "
                        f"({rec.discharge_date.isoformat()}) conflicts with claim "
                        f"discharge_date ({claim.discharge_date.isoformat()})."
                    ),
                    severity=FindingSeverity.MEDIUM,
                    supporting_evidence=[
                        _evidence(
                            doc_id=rec.document_id,
                            doc_name=rec.document_name,
                            page_number=rec.page_number or 1,
                            section="Discharge Metadata",
                            quote=f"Document discharge_date={rec.discharge_date.isoformat()}",
                        )
                    ],
                    source_document=rec.document_name,
                    source_document_id=rec.document_id,
                    page_reference=rec.page_number or 1,
                    confidence=0.9,
                )
            )

        for item in rec.line_items:
            if item.service_date is None or window_start is None or window_end is None:
                continue
            if item.service_date < window_start or item.service_date > window_end:
                findings.append(
                    Finding(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        category="date_inconsistency",
                        description=(
                            f"Line item '{item.description}' dated "
                            f"{item.service_date.isoformat()} falls outside the claim "
                            f"hospitalisation window ({claim.admission_date.isoformat()} "
                            f"to {claim.discharge_date.isoformat()})."
                        ),
                        severity=FindingSeverity.MEDIUM,
                        supporting_evidence=[
                            _evidence(
                                doc_id=item.document_id,
                                doc_name=item.document_name,
                                page_number=item.page_number or 1,
                                section=item.section or "Itemized Charges",
                                quote=f"{item.service_date.isoformat()} - {item.quote}",
                            )
                        ],
                        source_document=item.document_name,
                        source_document_id=item.document_id,
                        page_reference=item.page_number or 1,
                        confidence=0.88,
                        uncertainty_note=(
                            "Item may represent covered pre- or post-hospitalisation "
                            "care depending on policy terms."
                        ),
                    )
                )

    mv_adm = parse_iso_date(medical_verification.get("admission_date"))
    mv_dis = parse_iso_date(medical_verification.get("discharge_date"))
    if mv_adm and claim.admission_date and mv_adm != claim.admission_date:
        findings.append(
            Finding(
                agent_name=AgentName.ANOMALY_DETECTION,
                category="date_inconsistency",
                description=(
                    f"Medical verification admission date ({mv_adm.isoformat()}) differs "
                    f"from claim admission_date ({claim.admission_date.isoformat()})."
                ),
                severity=FindingSeverity.MEDIUM,
                supporting_evidence=[],
                source_document="medical_verification",
                page_reference=None,
                uncertainty_note=(
                    "Reported by upstream medical_verification payload without "
                    "inline page citation; cross-check discharge summary directly."
                ),
            )
        )
    if mv_dis and claim.discharge_date and mv_dis != claim.discharge_date:
        findings.append(
            Finding(
                agent_name=AgentName.ANOMALY_DETECTION,
                category="date_inconsistency",
                description=(
                    f"Medical verification discharge date ({mv_dis.isoformat()}) differs "
                    f"from claim discharge_date ({claim.discharge_date.isoformat()})."
                ),
                severity=FindingSeverity.MEDIUM,
                supporting_evidence=[],
                source_document="medical_verification",
                page_reference=None,
                uncertainty_note=(
                    "Reported by upstream medical_verification payload without "
                    "inline page citation; cross-check discharge summary directly."
                ),
            )
        )

    return findings


def detect_repeated_bill_items(
    claim: Claim,
    records: list[NormalizedDocumentRecord],
) -> tuple[list[Finding], list[dict[str, Any]]]:
    """Identify repeated line items sharing description, date (if present), and amount."""
    grouped: dict[tuple[str, str, str], list[NormalizedLineItem]] = defaultdict(list)

    for rec in records:
        for item in rec.line_items:
            if not item.normalized_description or item.amount is None:
                continue
            date_key = item.service_date.isoformat() if item.service_date else "undated"
            key = (item.normalized_description, date_key, f"{item.amount:.2f}")
            grouped[key].append(item)

    findings: list[Finding] = []
    flagged_items: list[dict[str, Any]] = []

    for (_desc_key, date_key, amt_key), group in grouped.items():
        if len(group) < 2:
            continue
        first = group[0]
        flagged_items.append(
            {
                "description": first.description,
                "service_date": None if date_key == "undated" else date_key,
                "amount": amt_key,
                "occurrence_count": len(group),
                "item_ids": [item.item_id for item in group],
            }
        )
        findings.append(
            Finding(
                agent_name=AgentName.ANOMALY_DETECTION,
                category="repeated_bill_item",
                description=(
                    f"Bill item '{first.description}' ({amt_key} {claim.currency}"
                    + (f" on {date_key}" if date_key != "undated" else "")
                    + f") appears {len(group)} times."
                ),
                severity=FindingSeverity.MEDIUM,
                supporting_evidence=[
                    _evidence(
                        doc_id=item.document_id,
                        doc_name=item.document_name,
                        page_number=item.page_number or 1,
                        section=item.section or "Itemized Charges",
                        quote=item.quote,
                    )
                    for item in group
                ],
                source_document=first.document_name,
                source_document_id=first.document_id,
                page_reference=first.page_number or 1,
                confidence=0.85,
                uncertainty_note=(
                    "Repeated identically priced entries could reflect legitimate "
                    "multiple administrations/tests or accidental duplicate billing."
                ),
            )
        )

    return findings, flagged_items


def detect_amount_validation_anomalies(
    claim: Claim,
    records: list[NormalizedDocumentRecord],
    config: AnomalyDetectionConfig,
) -> list[Finding]:
    """Apply configurable numeric/amount validation rules to extracted line items."""
    findings: list[Finding] = []

    for rec in records:
        for item in rec.line_items:
            if item.amount is None:
                continue

            if item.amount < Decimal("0.00"):
                findings.append(
                    Finding(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        category="amount_validation_rule",
                        description=(
                            f"Line item '{item.description}' has negative billed amount "
                            f"{item.amount} {claim.currency}."
                        ),
                        severity=FindingSeverity.HIGH,
                        supporting_evidence=[
                            _evidence(
                                doc_id=item.document_id,
                                doc_name=item.document_name,
                                page_number=item.page_number or 1,
                                section=item.section or "Itemized Charges",
                                quote=item.quote,
                            )
                        ],
                        source_document=item.document_name,
                        source_document_id=item.document_id,
                        page_reference=item.page_number or 1,
                        confidence=0.95,
                        uncertainty_note=(
                            "Negative line items may represent credit adjustments or "
                            "refunds that require verification before subtotaling."
                        ),
                    )
                )
            elif item.amount == Decimal("0.00") and not config.allow_zero_amount_items:
                findings.append(
                    Finding(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        category="amount_validation_rule",
                        description=(
                            f"Line item '{item.description}' has zero billed amount "
                            f"(0.00 {claim.currency})."
                        ),
                        severity=FindingSeverity.LOW,
                        supporting_evidence=[
                            _evidence(
                                doc_id=item.document_id,
                                doc_name=item.document_name,
                                page_number=item.page_number or 1,
                                section=item.section or "Itemized Charges",
                                quote=item.quote,
                            )
                        ],
                        source_document=item.document_name,
                        source_document_id=item.document_id,
                        page_reference=item.page_number or 1,
                        confidence=0.9,
                    )
                )

            if item.quantity is not None and item.unit_price is not None:
                expected = item.quantity * item.unit_price
                diff = abs(expected - item.amount)
                if diff > config.line_math_tolerance:
                    findings.append(
                        Finding(
                            agent_name=AgentName.ANOMALY_DETECTION,
                            category="amount_validation_rule",
                            description=(
                                f"Line item '{item.description}' quantity ({item.quantity}) "
                                f"x unit price ({item.unit_price}) = {expected:.2f}, "
                                f"which differs from billed amount {item.amount} by {diff:.2f}."
                            ),
                            severity=FindingSeverity.MEDIUM,
                            supporting_evidence=[
                                _evidence(
                                    doc_id=item.document_id,
                                    doc_name=item.document_name,
                                    page_number=item.page_number or 1,
                                    section=item.section or "Itemized Charges",
                                    quote=item.quote,
                                )
                            ],
                            source_document=item.document_name,
                            source_document_id=item.document_id,
                            page_reference=item.page_number or 1,
                            confidence=0.92,
                            uncertainty_note=(
                                "Difference may reflect applied hospital discounts, GST, "
                                "or package pricing not shown on the line."
                            ),
                        )
                    )

            if (
                item.quantity is not None
                and item.quantity > config.max_line_item_quantity
            ):
                findings.append(
                    Finding(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        category="amount_validation_rule",
                        description=(
                            f"Line item '{item.description}' quantity ({item.quantity}) "
                            f"exceeds configured threshold ({config.max_line_item_quantity})."
                        ),
                        severity=FindingSeverity.MEDIUM,
                        supporting_evidence=[
                            _evidence(
                                doc_id=item.document_id,
                                doc_name=item.document_name,
                                page_number=item.page_number or 1,
                                section=item.section or "Itemized Charges",
                                quote=item.quote,
                            )
                        ],
                        source_document=item.document_name,
                        source_document_id=item.document_id,
                        page_reference=item.page_number or 1,
                        confidence=0.82,
                    )
                )

            if (
                config.high_value_item_threshold > Decimal("0.00")
                and item.amount >= config.high_value_item_threshold
            ):
                findings.append(
                    Finding(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        category="amount_validation_rule",
                        description=(
                            f"High-value line item '{item.description}' "
                            f"({item.amount} {claim.currency}) meets or exceeds configured "
                            f"review threshold ({config.high_value_item_threshold} {claim.currency})."
                        ),
                        severity=FindingSeverity.LOW,
                        supporting_evidence=[
                            _evidence(
                                doc_id=item.document_id,
                                doc_name=item.document_name,
                                page_number=item.page_number or 1,
                                section=item.section or "Itemized Charges",
                                quote=item.quote,
                            )
                        ],
                        source_document=item.document_name,
                        source_document_id=item.document_id,
                        page_reference=item.page_number or 1,
                        confidence=0.9,
                        uncertainty_note=(
                            "High-value surgical or implant charges are common in "
                            "hospitalisation claims and are flagged purely for itemized review."
                        ),
                    )
                )
            elif (
                claim.claimed_amount > Decimal("0.00")
                and config.max_single_item_share_of_claim > Decimal("0.00")
                and (item.amount / claim.claimed_amount)
                > config.max_single_item_share_of_claim
            ):
                pct = ((item.amount / claim.claimed_amount) * Decimal("100")).quantize(
                    Decimal("0.1")
                )
                findings.append(
                    Finding(
                        agent_name=AgentName.ANOMALY_DETECTION,
                        category="amount_validation_rule",
                        description=(
                            f"Single line item '{item.description}' ({item.amount} "
                            f"{claim.currency}) accounts for {pct}% of total claimed_amount."
                        ),
                        severity=FindingSeverity.INFO,
                        supporting_evidence=[
                            _evidence(
                                doc_id=item.document_id,
                                doc_name=item.document_name,
                                page_number=item.page_number or 1,
                                section=item.section or "Itemized Charges",
                                quote=item.quote,
                            )
                        ],
                        source_document=item.document_name,
                        source_document_id=item.document_id,
                        page_reference=item.page_number or 1,
                        confidence=0.85,
                        uncertainty_note=(
                            "Package surgery bills frequently concentrate most charges "
                            "on a single line item."
                        ),
                    )
                )

    return findings
