"""Anomaly Detection agent entrypoint (Owner: Member 5)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.agents.anomaly_detection.detectors import (
    detect_amount_validation_anomalies,
    detect_conflicting_invoice_totals,
    detect_date_inconsistencies,
    detect_duplicate_document_hashes,
    detect_repeated_bill_items,
    detect_repeated_invoice_numbers,
)
from app.agents.anomaly_detection.rules import (
    AnomalyDetectionConfig,
    normalize_documents_for_anomalies,
)
from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    ClaimState,
    Finding,
    validate_agent_state_update,
)


async def run(state: ClaimState) -> dict[str, Any]:
    """Execute explainable deterministic anomaly checks against ClaimState."""
    claim = state["claim"]
    documents = list(state.get("documents", []))
    extracted_documents = dict(state.get("extracted_documents") or {})
    medical_verification = dict(state.get("medical_verification") or {})
    config = AnomalyDetectionConfig.from_state(state)

    records = normalize_documents_for_anomalies(
        claim=claim,
        documents=documents,
        extracted_documents=extracted_documents,
    )

    findings: list[Finding] = []
    warnings: list[str] = []
    unresolved_items: list[str] = []

    hash_findings, duplicate_hashes = detect_duplicate_document_hashes(records)
    inv_findings, repeated_invoices = detect_repeated_invoice_numbers(records)
    total_findings = detect_conflicting_invoice_totals(claim, records, config)
    date_findings = detect_date_inconsistencies(
        claim, records, medical_verification, config
    )
    item_findings, flagged_line_items = detect_repeated_bill_items(claim, records)
    amount_findings = detect_amount_validation_anomalies(claim, records, config)

    findings.extend(hash_findings)
    findings.extend(inv_findings)
    findings.extend(total_findings)
    findings.extend(date_findings)
    findings.extend(item_findings)
    findings.extend(amount_findings)

    for rec in records:
        for parse_warning in rec.parse_warnings:
            warnings.append(parse_warning)
            unresolved_items.append(parse_warning)

    has_mock_upstream = bool(extracted_documents.get("mock_mode"))
    total_line_items = sum(len(r.line_items) for r in records)
    numeric_line_items = sum(
        1 for r in records for item in r.line_items if item.amount is not None
    )
    hashed_docs = sum(1 for r in records if r.file_hash)

    if not records:
        msg = "No documents or extracted billing records were available for anomaly screening."
        warnings.append(msg)
        unresolved_items.append(msg)
    elif has_mock_upstream or numeric_line_items == 0:
        msg = (
            "Extracted itemized hospital bill line items were not available; "
            "item-level and invoice-total anomaly checks are incomplete."
        )
        warnings.append(msg)
        unresolved_items.append(msg)

    if records and hashed_docs == 0:
        unresolved_items.append(
            "Document SHA-256 hashes were not provided in metadata; duplicate file hash "
            "comparison could not run."
        )

    if findings:
        warnings.append(
            f"Anomaly detection flagged {len(findings)} explainable review signal(s); "
            "human examiner confirmation is required (no fraud determination made)."
        )

    category_counts = dict(Counter(f.category for f in findings))
    status = (
        AgentExecutionStatus.COMPLETED_WITH_WARNINGS
        if warnings
        else AgentExecutionStatus.COMPLETED
    )

    summary = (
        f"Screened {len(records)} document(s) and {total_line_items} line item(s); "
        f"surfaced {len(findings)} explainable review signal(s) for human review."
    )

    payload: dict[str, Any] = {
        "anomaly_scan_executed": True,
        "fraud_determination": "prohibited_human_review_only",
        "documents_inspected": len(records),
        "line_items_inspected": total_line_items,
        "signals_count": len(findings),
        "signals_by_category": category_counts,
        "duplicate_hashes": duplicate_hashes,
        "repeated_invoice_numbers": repeated_invoices,
        "flagged_line_items": flagged_line_items,
        "unresolved_items": unresolved_items,
    }

    result = AgentResult(
        agent_name=AgentName.ANOMALY_DETECTION,
        status=status,
        summary=summary,
        findings=findings,
        data=payload,
        confidence=0.9 if (records and total_line_items > 0) else 0.5,
        warnings=warnings,
    )

    return validate_agent_state_update(
        AgentName.ANOMALY_DETECTION,
        {
            "anomaly_detection": payload,
            "agent_statuses": {AgentName.ANOMALY_DETECTION: result},
            "warnings": warnings,
        },
    )
