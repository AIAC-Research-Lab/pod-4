"""Deterministic bill item categorisation for Expense Assessment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.agents.anomaly_detection.rules import (
    NormalizedLineItem,
    normalize_documents_for_anomalies,
    normalize_text_key,
    parse_iso_date,
)
from app.schemas import ClaimState

EXPENSE_CATEGORIES: tuple[str, ...] = (
    "room_rent",
    "icu_charges",
    "surgery_procedures",
    "doctor_consultation",
    "diagnostics",
    "medicines_consumables",
    "non_medical_excluded",
    "other",
)

_CATEGORY_ALIASES: dict[str, str] = {
    "room": "room_rent",
    "room_rent": "room_rent",
    "room_boarding": "room_rent",
    "ward": "room_rent",
    "bed": "room_rent",
    "accommodation": "room_rent",
    "icu": "icu_charges",
    "icu_charges": "icu_charges",
    "critical_care": "icu_charges",
    "nic_u": "icu_charges",
    "surgery": "surgery_procedures",
    "surgery_procedures": "surgery_procedures",
    "procedure": "surgery_procedures",
    "ot": "surgery_procedures",
    "implant": "surgery_procedures",
    "doctor": "doctor_consultation",
    "doctor_consultation": "doctor_consultation",
    "consultation": "doctor_consultation",
    "surgeon": "doctor_consultation",
    "visit": "doctor_consultation",
    "diagnostics": "diagnostics",
    "diagnostic": "diagnostics",
    "lab": "diagnostics",
    "pathology": "diagnostics",
    "radiology": "diagnostics",
    "imaging": "diagnostics",
    "medicines": "medicines_consumables",
    "medicines_consumables": "medicines_consumables",
    "pharmacy": "medicines_consumables",
    "medication": "medicines_consumables",
    "consumables": "medicines_consumables",
    "non_medical": "non_medical_excluded",
    "non_medical_excluded": "non_medical_excluded",
    "non_payable": "non_medical_excluded",
    "excluded": "non_medical_excluded",
    "other": "other",
}

_KEYWORD_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "non_medical_excluded",
        (
            "toiletries",
            "registration fee",
            "admission kit",
            "attendant food",
            "visitor pass",
            "guest meal",
            "non medical",
            "non payable",
            "laundry",
            "telephone",
        ),
    ),
    (
        "icu_charges",
        ("icu", "intensive care", "ccu", "nicu", "picu", "critical care"),
    ),
    (
        "room_rent",
        ("room rent", "ward", "bed charge", "deluxe room", "private room", "twin sharing", "room & boarding"),
    ),
    (
        "surgery_procedures",
        ("surgery", "surgical", "operation theatre", "ot charge", "anesthesia", "anaesthesia", "implant", "stent", "procedure"),
    ),
    (
        "doctor_consultation",
        ("consultation", "doctor fee", "surgeon fee", "physician", "specialist visit", "round fee"),
    ),
    (
        "diagnostics",
        ("lab", "pathology", "cbc", "blood test", "x ray", "xray", "mri", "ct scan", "ultrasound", "ecg", "diagnostic", "biopsy"),
    ),
    (
        "medicines_consumables",
        ("pharmacy", "medicine", "medication", "tablet", "injection", "iv fluid", "syringe", "consumable", "bandage", "saline"),
    ),
)


@dataclass(frozen=True)
class CategorizedExpenseItem:
    """Normalized bill line item assigned to a deterministic billing category."""

    item_id: str
    description: str
    normalized_description: str
    category: str
    amount: Decimal
    quantity: Decimal | None
    unit_price: Decimal | None
    service_date: date | None
    invoice_number: str | None
    document_id: UUID | None
    document_name: str
    page_number: int | None
    section: str | None
    quote: str


@dataclass(frozen=True)
class CategorizedClaimInputs:
    """Normalized inputs extracted from ClaimState for deterministic expense math."""

    items: tuple[CategorizedExpenseItem, ...]
    stay_days: int | None
    parse_warnings: tuple[str, ...]
    has_mock_upstream: bool


def classify_line_item_category(
    description: str,
    explicit_category: Any = None,
) -> str:
    """Classify a line item deterministically using explicit category or keywords."""
    if isinstance(explicit_category, str) and explicit_category.strip():
        alias_key = normalize_text_key(explicit_category).replace(" ", "_")
        if alias_key in _CATEGORY_ALIASES:
            return _CATEGORY_ALIASES[alias_key]

    norm_desc = normalize_text_key(description)
    for category, keywords in _KEYWORD_RULES:
        if any(kw in norm_desc for kw in keywords):
            return category

    return "other"


def _resolve_stay_days(state: ClaimState) -> int | None:
    claim = state["claim"]
    med = state.get("medical_verification") or {}

    if isinstance(med.get("stay_days"), int) and med["stay_days"] >= 1:
        return int(med["stay_days"])

    adm = claim.admission_date or parse_iso_date(med.get("admission_date"))
    dis = claim.discharge_date or parse_iso_date(med.get("discharge_date"))
    if adm is not None and dis is not None and dis >= adm:
        return max(1, (dis - adm).days)
    return None


def _build_explicit_category_map(
    extracted_documents: dict[str, Any],
) -> dict[tuple[str, str], str]:
    """Extract optional upstream line-item category tags keyed by description+amount."""
    mapping: dict[tuple[str, str], str] = {}

    def _scan_list(raw_items: Any) -> None:
        if not isinstance(raw_items, list):
            return
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            cat = item.get("category")
            desc = item.get("description") or item.get("item_name") or item.get("name")
            amt = item.get("amount") or item.get("total_amount") or item.get("total")
            if cat and desc:
                mapping[(normalize_text_key(str(desc)), str(amt or "").strip())] = str(
                    cat
                )

    _scan_list(extracted_documents.get("line_items"))
    _scan_list(extracted_documents.get("bill_items"))
    for doc_entry in (extracted_documents.get("documents") or []):
        if isinstance(doc_entry, dict):
            _scan_list(doc_entry.get("line_items"))
            _scan_list(doc_entry.get("bill_items"))

    for key, value in extracted_documents.items():
        if isinstance(value, dict) and key not in {"documents", "line_items", "bill_items"}:
            _scan_list(value.get("line_items"))
            _scan_list(value.get("bill_items"))
            for inv in value.get("invoices") or []:
                if isinstance(inv, dict):
                    _scan_list(inv.get("line_items"))

    return mapping


def categorize_claim_expenses(state: ClaimState) -> CategorizedClaimInputs:
    """Extract, normalize, and categorize hospital bill items from ClaimState."""
    claim = state["claim"]
    documents = list(state.get("documents", []))
    extracted_documents = dict(state.get("extracted_documents") or {})

    records = normalize_documents_for_anomalies(
        claim=claim,
        documents=documents,
        extracted_documents=extracted_documents,
    )
    explicit_categories = _build_explicit_category_map(extracted_documents)

    categorized: list[CategorizedExpenseItem] = []
    parse_warnings: list[str] = []

    for rec in records:
        parse_warnings.extend(rec.parse_warnings)
        for item in rec.line_items:
            if item.amount is None:
                continue
            explicit_cat = explicit_categories.get(
                (item.normalized_description, str(item.amount))
            ) or explicit_categories.get((item.normalized_description, ""))
            category = classify_line_item_category(item.description, explicit_cat)
            categorized.append(
                CategorizedExpenseItem(
                    item_id=item.item_id,
                    description=item.description,
                    normalized_description=item.normalized_description,
                    category=category,
                    amount=item.amount,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    service_date=item.service_date,
                    invoice_number=item.invoice_number,
                    document_id=item.document_id,
                    document_name=item.document_name,
                    page_number=item.page_number,
                    section=item.section,
                    quote=item.quote,
                )
            )

    return CategorizedClaimInputs(
        items=tuple(categorized),
        stay_days=_resolve_stay_days(state),
        parse_warnings=tuple(dict.fromkeys(parse_warnings)),
        has_mock_upstream=bool(extracted_documents.get("mock_mode")),
    )
