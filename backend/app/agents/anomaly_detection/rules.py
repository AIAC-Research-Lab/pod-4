"""Configurable validation rules and input normalization for Anomaly Detection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Any
from uuid import UUID

from app.schemas import Claim, ClaimState, Document


@dataclass(frozen=True)
class AnomalyDetectionConfig:
    """Thresholds controlling deterministic anomaly screening rules."""

    total_mismatch_tolerance: Decimal = Decimal("1.00")
    line_math_tolerance: Decimal = Decimal("1.00")
    high_value_item_threshold: Decimal = Decimal("50000.00")
    max_single_item_share_of_claim: Decimal = Decimal("0.85")
    max_line_item_quantity: Decimal = Decimal("100")
    allow_zero_amount_items: bool = False
    date_grace_days: int = 0

    @classmethod
    def from_state(cls, state: ClaimState) -> "AnomalyDetectionConfig":
        """Build configuration from claim metadata or policy_interpretation overrides."""
        defaults = cls()
        claim = state["claim"]
        policy_data = state.get("policy_interpretation") or {}

        raw_overrides: dict[str, Any] = {}
        if isinstance(policy_data.get("anomaly_rules"), dict):
            raw_overrides.update(policy_data["anomaly_rules"])
        if isinstance(claim.metadata.get("anomaly_rules"), dict):
            raw_overrides.update(claim.metadata["anomaly_rules"])

        if not raw_overrides:
            return defaults

        def _dec(key: str, fallback: Decimal) -> Decimal:
            val = raw_overrides.get(key)
            if val is None:
                return fallback
            parsed = parse_decimal(val)
            return parsed if parsed is not None else fallback

        def _bool(key: str, fallback: bool) -> bool:
            val = raw_overrides.get(key)
            return val if isinstance(val, bool) else fallback

        def _int(key: str, fallback: int) -> int:
            val = raw_overrides.get(key)
            return val if isinstance(val, int) and val >= 0 else fallback

        return cls(
            total_mismatch_tolerance=_dec(
                "total_mismatch_tolerance", defaults.total_mismatch_tolerance
            ),
            line_math_tolerance=_dec(
                "line_math_tolerance", defaults.line_math_tolerance
            ),
            high_value_item_threshold=_dec(
                "high_value_item_threshold", defaults.high_value_item_threshold
            ),
            max_single_item_share_of_claim=_dec(
                "max_single_item_share_of_claim", defaults.max_single_item_share_of_claim
            ),
            max_line_item_quantity=_dec(
                "max_line_item_quantity", defaults.max_line_item_quantity
            ),
            allow_zero_amount_items=_bool(
                "allow_zero_amount_items", defaults.allow_zero_amount_items
            ),
            date_grace_days=_int("date_grace_days", defaults.date_grace_days),
        )


@dataclass(frozen=True)
class NormalizedLineItem:
    """Normalized bill line item extracted from state payloads."""

    item_id: str
    description: str
    normalized_description: str
    amount: Decimal | None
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
class NormalizedDocumentRecord:
    """Normalized extracted document entry used by anomaly detectors."""

    document_id: UUID | None
    document_name: str
    document_type: str
    file_hash: str | None
    invoice_numbers: tuple[str, ...]
    stated_total: Decimal | None
    invoice_date: date | None
    admission_date: date | None
    discharge_date: date | None
    line_items: tuple[NormalizedLineItem, ...]
    page_number: int | None
    raw_payload: dict[str, Any]
    parse_warnings: tuple[str, ...] = ()


def parse_decimal(value: Any) -> Decimal | None:
    """Parse numeric or formatted currency strings into Decimal safely."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, (int, float)):
        try:
            d = Decimal(str(value))
            return d if d.is_finite() else None
        except InvalidOperation:
            return None
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d.\-]", "", value.strip())
        if not cleaned or cleaned in {"-", ".", "-."}:
            return None
        try:
            d = Decimal(cleaned)
            return d if d.is_finite() else None
        except InvalidOperation:
            return None
    return None


def parse_iso_date(value: Any) -> date | None:
    """Parse date, datetime, or ISO/common date strings into a date object."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None

    text = value.strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def normalize_text_key(text: str) -> str:
    """Normalize whitespace and punctuation for deterministic comparison."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", text.lower())).strip()


def _parse_uuid(value: Any) -> UUID | None:
    if isinstance(value, UUID):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return UUID(value.strip())
        except ValueError:
            return None
    return None


def _parse_page(value: Any) -> int | None:
    if isinstance(value, int) and value >= 1:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        num = int(value.strip())
        return num if num >= 1 else None
    return None


def _collect_raw_doc_entries(
    documents: list[Document],
    extracted_documents: dict[str, Any],
) -> list[tuple[Document | None, dict[str, Any]]]:
    """Combine ClaimState.documents with extracted_documents payloads cleanly."""
    doc_by_id: dict[str, Document] = {str(doc.document_id): doc for doc in documents}
    matched_ids: set[str] = set()
    entries: list[tuple[Document | None, dict[str, Any]]] = []

    raw_docs_list = extracted_documents.get("documents")
    if isinstance(raw_docs_list, list):
        for item in raw_docs_list:
            if not isinstance(item, dict):
                continue
            doc_id_str = str(item.get("document_id") or "")
            doc_obj = doc_by_id.get(doc_id_str)
            if doc_obj is not None:
                matched_ids.add(doc_id_str)
            entries.append((doc_obj, item))

    # Also inspect keyed entries (e.g., extracted_documents[doc_id] = {...})
    reserved_keys = {
        "mock_mode",
        "synthetic_fixture",
        "claim_number",
        "source_document_count",
        "documents",
        "unresolved_items",
        "line_items",
        "bill_items",
        "invoices",
        "summary",
    }
    for key, value in extracted_documents.items():
        if key in reserved_keys or not isinstance(value, dict):
            continue
        doc_obj = doc_by_id.get(key) or doc_by_id.get(str(value.get("document_id") or ""))
        if doc_obj is not None:
            matched_ids.add(str(doc_obj.document_id))
        entries.append((doc_obj, value))

    # Include any ClaimState.documents not present in extracted_documents
    for doc in documents:
        if str(doc.document_id) not in matched_ids:
            entries.append((doc, dict(doc.extracted_payload or {})))

    # Support top-level standalone line_items/invoices if upstream emits them flat
    top_level_items = extracted_documents.get("line_items") or extracted_documents.get(
        "bill_items"
    )
    top_level_invoices = extracted_documents.get("invoices")
    if isinstance(top_level_items, list) or isinstance(top_level_invoices, list):
        entries.append(
            (
                None,
                {
                    "document_name": "extracted_documents",
                    "document_type": "hospital_bill",
                    "line_items": top_level_items or [],
                    "invoices": top_level_invoices or [],
                },
            )
        )

    return entries


def _unwrap_extracted_value(raw: Any) -> Any:
    """Unwrap Member 3 ExtractedValue dicts only when status == 'extracted'."""
    if isinstance(raw, dict) and "status" in raw and "value" in raw:
        return raw.get("value") if raw.get("status") == "extracted" else None
    return raw


def _normalize_line_item(
    raw: dict[str, Any],
    *,
    idx: int,
    default_doc_id: UUID | None,
    default_doc_name: str,
    default_invoice: str | None,
) -> NormalizedLineItem:
    raw_desc = _unwrap_extracted_value(
        raw.get("description")
        or raw.get("item_name")
        or raw.get("name")
        or raw.get("title")
    )
    description = str(raw_desc or f"Line item {idx + 1}").strip()

    raw_amount = (
        raw.get("amount")
        if raw.get("amount") is not None
        else raw.get("total_amount", raw.get("total", raw.get("billed_amount")))
    )
    amount = parse_decimal(_unwrap_extracted_value(raw_amount))
    quantity = parse_decimal(
        _unwrap_extracted_value(raw.get("quantity", raw.get("qty")))
    )
    unit_price = parse_decimal(
        _unwrap_extracted_value(raw.get("unit_price", raw.get("rate")))
    )
    service_date = parse_iso_date(
        _unwrap_extracted_value(
            raw.get("service_date") or raw.get("date") or raw.get("billed_date")
        )
    )
    invoice_raw = (
        _unwrap_extracted_value(raw.get("invoice_number") or raw.get("bill_number"))
        or default_invoice
    )
    invoice_number = str(invoice_raw).strip() if invoice_raw else None

    evidence = raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}
    doc_id = (
        _parse_uuid(raw.get("document_id"))
        or _parse_uuid(evidence.get("document_id"))
        or default_doc_id
    )
    doc_name = str(
        raw.get("source_document")
        or raw.get("document_name")
        or evidence.get("document_name")
        or default_doc_name
    ).strip()
    page_number = _parse_page(
        raw.get("page_number") or raw.get("page") or evidence.get("page_number")
    )
    raw_section = raw.get("section") or evidence.get("section")
    section = str(raw_section).strip() if raw_section else None

    default_quote = f"{description}: {amount}" if amount is not None else description
    quote = str(
        raw.get("quote")
        or evidence.get("quote")
        or raw.get("raw_line")
        or raw.get("raw_text")
        or default_quote
    ).strip()

    return NormalizedLineItem(
        item_id=str(raw.get("item_id") or f"{doc_name}#item-{idx + 1}"),
        description=description,
        normalized_description=normalize_text_key(description),
        amount=amount,
        quantity=quantity,
        unit_price=unit_price,
        service_date=service_date,
        invoice_number=invoice_number,
        document_id=doc_id,
        document_name=doc_name,
        page_number=page_number,
        section=section,
        quote=quote,
    )


def normalize_documents_for_anomalies(
    claim: Claim,
    documents: list[Document],
    extracted_documents: dict[str, Any],
) -> list[NormalizedDocumentRecord]:
    """Normalize document metadata, hashes, invoices, dates, and line items."""
    records: list[NormalizedDocumentRecord] = []

    for doc_obj, payload in _collect_raw_doc_entries(documents, extracted_documents):
        merged = dict(doc_obj.extracted_payload or {}) if doc_obj else {}
        merged.update(payload)

        doc_id = (
            doc_obj.document_id
            if doc_obj is not None
            else _parse_uuid(merged.get("document_id"))
        )
        doc_name = (
            doc_obj.file_name
            if doc_obj is not None
            else str(
                merged.get("file_name")
                or merged.get("document_name")
                or f"document_{doc_id or len(records) + 1}"
            ).strip()
        )
        doc_type = (
            doc_obj.document_type.value
            if doc_obj is not None
            else str(merged.get("document_type") or "other").strip()
        )

        raw_hash = (
            getattr(doc_obj, "file_hash", None)
            or merged.get("file_hash")
            or merged.get("sha256")
            or merged.get("document_hash")
        )
        file_hash = str(raw_hash).strip().lower() if raw_hash else None

        invoice_nums: list[str] = []
        for key in ("invoice_number", "bill_number"):
            val = merged.get(key)
            if isinstance(val, str) and val.strip():
                invoice_nums.append(val.strip())

        raw_invoices = merged.get("invoices")
        if isinstance(raw_invoices, list):
            for inv in raw_invoices:
                if isinstance(inv, dict):
                    inv_no = inv.get("invoice_number") or inv.get("bill_number")
                    if inv_no and str(inv_no).strip():
                        invoice_nums.append(str(inv_no).strip())

        # Deduplicate per document unless the document itself has distinct invoice objects
        if not isinstance(raw_invoices, list):
            invoice_nums = list(dict.fromkeys(invoice_nums))

        raw_stated_total = (
            merged.get("stated_total")
            if merged.get("stated_total") is not None
            else merged.get(
                "invoice_total",
                merged.get("total_amount", merged.get("bill_total")),
            )
        )
        if raw_stated_total is None and isinstance(merged.get("bill_totals"), dict):
            bill_totals = merged["bill_totals"]
            for total_key in (
                "grand_total",
                "net_payable",
                "total_amount",
                "total",
                "subtotal",
            ):
                if total_key in bill_totals:
                    candidate_total = _unwrap_extracted_value(bill_totals[total_key])
                    if candidate_total is not None:
                        raw_stated_total = candidate_total
                        break
        stated_total = parse_decimal(_unwrap_extracted_value(raw_stated_total))
        parse_warnings: list[str] = []
        if raw_stated_total is not None and str(raw_stated_total).strip() and stated_total is None:
            parse_warnings.append(
                f"Document '{doc_name}' had unparseable stated total ({raw_stated_total!r})."
            )

        raw_invoice_date = (
            merged.get("invoice_date")
            or merged.get("bill_date")
            or merged.get("document_date")
            or merged.get("service_date")
        )
        invoice_date = parse_iso_date(raw_invoice_date)
        if raw_invoice_date is not None and str(raw_invoice_date).strip() and invoice_date is None:
            parse_warnings.append(
                f"Document '{doc_name}' had unparseable invoice date ({raw_invoice_date!r})."
            )

        stay_dates = (
            merged.get("stay_dates")
            if isinstance(merged.get("stay_dates"), dict)
            else {}
        )
        raw_adm = _unwrap_extracted_value(
            merged.get("admission_date") or stay_dates.get("admission_date")
        )
        admission_date = parse_iso_date(raw_adm)
        if raw_adm is not None and str(raw_adm).strip() and admission_date is None:
            parse_warnings.append(
                f"Document '{doc_name}' had unparseable admission date ({raw_adm!r})."
            )

        raw_dis = _unwrap_extracted_value(
            merged.get("discharge_date") or stay_dates.get("discharge_date")
        )
        discharge_date = parse_iso_date(raw_dis)
        if raw_dis is not None and str(raw_dis).strip() and discharge_date is None:
            parse_warnings.append(
                f"Document '{doc_name}' had unparseable discharge date ({raw_dis!r})."
            )

        doc_page = _parse_page(merged.get("page_number") or merged.get("page"))

        default_inv = invoice_nums[0] if len(invoice_nums) == 1 else None
        raw_items: list[dict[str, Any]] = []
        for list_key in ("line_items", "bill_items", "bill_line_items", "items"):
            candidate = merged.get(list_key)
            if isinstance(candidate, list):
                for entry in candidate:
                    if isinstance(entry, dict):
                        raw_items.append(entry)
                    else:
                        parse_warnings.append(
                            f"Document '{doc_name}' contained a non-object {list_key} entry."
                        )

        if isinstance(raw_invoices, list):
            for inv in raw_invoices:
                if not isinstance(inv, dict):
                    parse_warnings.append(
                        f"Document '{doc_name}' contained a malformed invoice entry."
                    )
                    continue
                inv_no = inv.get("invoice_number") or inv.get("bill_number")
                inv_page = _parse_page(inv.get("page_number") or inv.get("page"))
                inv_date = parse_iso_date(inv.get("invoice_date") or inv.get("date"))
                inv_items = inv.get("line_items") or inv.get("items") or []
                if isinstance(inv_items, list):
                    for item in inv_items:
                        if isinstance(item, dict):
                            enriched = dict(item)
                            if inv_no and not enriched.get("invoice_number"):
                                enriched["invoice_number"] = inv_no
                            if inv_page and not enriched.get("page_number"):
                                enriched["page_number"] = inv_page
                            if inv_date and not enriched.get("service_date"):
                                enriched["service_date"] = inv_date.isoformat()
                            raw_items.append(enriched)
                        else:
                            parse_warnings.append(
                                f"Document '{doc_name}' contained a malformed invoice line item."
                            )

        normalized_items = tuple(
            _normalize_line_item(
                item,
                idx=idx,
                default_doc_id=doc_id,
                default_doc_name=doc_name,
                default_invoice=default_inv,
            )
            for idx, item in enumerate(raw_items)
        )
        for item in normalized_items:
            if item.amount is None:
                parse_warnings.append(
                    f"Line item '{item.description}' in '{doc_name}' had missing or unparseable amount."
                )

        # Avoid duplicating empty top-level synthetic entries if claim has no docs
        if (
            doc_obj is None
            and not file_hash
            and not invoice_nums
            and stated_total is None
            and not normalized_items
            and invoice_date is None
            and admission_date is None
            and discharge_date is None
            and not parse_warnings
        ):
            continue

        records.append(
            NormalizedDocumentRecord(
                document_id=doc_id,
                document_name=doc_name,
                document_type=doc_type,
                file_hash=file_hash,
                invoice_numbers=tuple(invoice_nums),
                stated_total=stated_total,
                invoice_date=invoice_date,
                admission_date=admission_date,
                discharge_date=discharge_date,
                line_items=normalized_items,
                page_number=doc_page,
                raw_payload=merged,
                parse_warnings=tuple(parse_warnings),
            )
        )

    _ = claim  # Kept in signature for future policy/claim-level rule enrichment
    return records
