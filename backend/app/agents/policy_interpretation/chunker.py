"""Document Intelligence adapter and page/section-preserving policy text chunker.

All knowledge of Document Intelligence's `extracted_documents` payload shape is
isolated in `adapt_extracted_documents` so upstream schema updates require editing
only that adapter layer.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
import re
from typing import Any
from uuid import UUID

from app.agents.policy_interpretation.schemas import PolicySectionChunk
from app.schemas.agent import EvidenceReference
from app.schemas.claim import Document
from app.schemas.enums import DocumentType

DEFAULT_MAX_CHUNK_CHARS = 1200

_POLICY_SECTION_RE = re.compile(
    r"^(?:section|clause|article|part|schedule)\s+[A-Za-z0-9.\-]+(?:\s*[:\-]\s*.*)?$|"
    r"^\d+(?:\.\d+)*[.)]\s+[A-Z][A-Za-z0-9\s,&()/\-]{2,100}$",
    re.IGNORECASE,
)

_NUMERIC_MENTION_RE = re.compile(
    r"(?:INR|RS\.?|USD|\$|₹)\s*\d[\d,]*(?:\.\d+)?|"
    r"\b\d+(?:\.\d+)?\s*%|"
    r"\b\d+\s*(?:days?|months?|years?)\b",
    re.IGNORECASE,
)


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _parse_optional_uuid(raw_value: Any) -> UUID | None:
    if isinstance(raw_value, UUID):
        return raw_value
    if not raw_value:
        return None
    try:
        return UUID(str(raw_value))
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_optional_page_number(raw_value: Any) -> int | None:
    if isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, int) and raw_value >= 1:
        return raw_value
    if isinstance(raw_value, str) and raw_value.strip().isdigit():
        parsed = int(raw_value.strip())
        return parsed if parsed >= 1 else None
    return None


def _parse_optional_confidence(raw_value: Any) -> float | None:
    if isinstance(raw_value, bool) or raw_value is None:
        return None
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return None
    if 0.0 <= value <= 1.0:
        return value
    return None


@dataclass(frozen=True)
class AdaptedPolicyClause:
    """Normalized pre-extracted policy clause from upstream extraction."""

    clause_type: str | None
    section_title: str | None
    clause_text: str
    page_number: int | None
    numeric_values_raw: tuple[str, ...] = ()
    evidence: EvidenceReference | None = None
    ocr_confidence: float | None = None


@dataclass(frozen=True)
class AdaptedPolicyPage:
    """Normalized single page of extracted policy text."""

    page_number: int | None
    text: str
    extraction_method: str | None = None
    ocr_confidence: float | None = None


@dataclass(frozen=True)
class AdaptedPolicyDocument:
    """Normalized policy document produced by the upstream extraction adapter."""

    document_id: UUID | None
    file_name: str
    status: str
    pages: tuple[AdaptedPolicyPage, ...] = ()
    policy_clauses: tuple[AdaptedPolicyClause, ...] = ()
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    unresolved_items: tuple[str, ...] = ()


@dataclass
class AdaptedPolicyCollection:
    """Result of adapting `extracted_documents` for Policy Interpretation."""

    policy_documents: list[AdaptedPolicyDocument] = field(default_factory=list)
    missing_policy_document: bool = False
    unreadable_policy_documents: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Document Intelligence Adapter (keep all upstream format coupling here)
# ---------------------------------------------------------------------------


def _extract_value_field(raw_field: Any) -> str | None:
    """Read Document Intelligence's ExtractedValue dict only when status == 'extracted'."""
    if isinstance(raw_field, str):
        cleaned = raw_field.strip()
        return cleaned or None
    if not isinstance(raw_field, dict):
        return None
    if raw_field.get("status") == "extracted":
        value = raw_field.get("value")
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
    return None


def _adapt_evidence_dict(
    raw_evidence: Any,
    *,
    fallback_document_id: UUID | None,
    fallback_document_name: str,
    fallback_page_number: int | None,
    fallback_section: str | None,
    fallback_quote: str,
) -> EvidenceReference:
    if isinstance(raw_evidence, EvidenceReference):
        return raw_evidence

    if isinstance(raw_evidence, dict):
        doc_id = _parse_optional_uuid(raw_evidence.get("document_id")) or fallback_document_id
        doc_name = str(raw_evidence.get("document_name") or "").strip() or fallback_document_name
        page_num = _parse_optional_page_number(raw_evidence.get("page_number")) or fallback_page_number
        section = str(raw_evidence.get("section") or "").strip() or fallback_section
        quote = str(raw_evidence.get("quote") or "").strip() or fallback_quote
        bbox = raw_evidence.get("bounding_box") if isinstance(raw_evidence.get("bounding_box"), dict) else None
        return EvidenceReference(
            document_id=doc_id,
            document_name=doc_name,
            page_number=page_num,
            section=section,
            quote=quote,
            bounding_box=bbox,
        )

    return EvidenceReference(
        document_id=fallback_document_id,
        document_name=fallback_document_name,
        page_number=fallback_page_number,
        section=fallback_section,
        quote=fallback_quote,
    )


def _adapt_policy_clauses(
    raw_clauses: Any,
    *,
    document_id: UUID | None,
    file_name: str,
) -> list[AdaptedPolicyClause]:
    if not isinstance(raw_clauses, list):
        return []

    adapted: list[AdaptedPolicyClause] = []
    for item in raw_clauses:
        if not isinstance(item, dict):
            continue
        clause_text = str(item.get("clause_text") or "").strip()
        if not clause_text:
            continue

        section_title = _extract_value_field(item.get("section_title"))
        raw_ev = item.get("evidence")
        ev_page = (
            _parse_optional_page_number(raw_ev.get("page_number"))
            if isinstance(raw_ev, dict)
            else None
        )
        page_number = ev_page or _parse_optional_page_number(item.get("page_number"))
        ev_section = (
            str(raw_ev.get("section") or "").strip() or None
            if isinstance(raw_ev, dict)
            else None
        )
        resolved_section = section_title or ev_section

        evidence = _adapt_evidence_dict(
            raw_ev,
            fallback_document_id=document_id,
            fallback_document_name=file_name,
            fallback_page_number=page_number,
            fallback_section=resolved_section,
            fallback_quote=clause_text,
        )

        provenance = item.get("provenance")
        ocr_confidence = (
            _parse_optional_confidence(provenance.get("ocr_confidence"))
            if isinstance(provenance, dict)
            else None
        )

        raw_nums = item.get("numeric_values_raw")
        numeric_values = (
            tuple(str(n).strip() for n in raw_nums if str(n).strip())
            if isinstance(raw_nums, list)
            else ()
        )

        clause_type_raw = item.get("clause_type")
        clause_type = str(clause_type_raw).strip() if clause_type_raw else None

        adapted.append(
            AdaptedPolicyClause(
                clause_type=clause_type,
                section_title=resolved_section,
                clause_text=clause_text,
                page_number=page_number,
                numeric_values_raw=numeric_values,
                evidence=evidence,
                ocr_confidence=ocr_confidence,
            )
        )
    return adapted


def _adapt_pages(raw_doc: dict[str, Any]) -> list[AdaptedPolicyPage]:
    """Adapt Document Intelligence `pages` list or simple fallback text fields."""
    pages: list[AdaptedPolicyPage] = []
    raw_pages = raw_doc.get("pages")

    if isinstance(raw_pages, list):
        for idx, page_item in enumerate(raw_pages, start=1):
            if isinstance(page_item, str):
                text = page_item.strip()
                if text:
                    pages.append(AdaptedPolicyPage(page_number=idx, text=text))
                continue
            if not isinstance(page_item, dict):
                continue
            text = str(page_item.get("text") or "").strip()
            if not text:
                continue
            page_number = _parse_optional_page_number(page_item.get("page_number")) or idx
            method = page_item.get("extraction_method")
            confidence = _parse_optional_confidence(
                page_item.get("confidence", page_item.get("ocr_confidence"))
            )
            pages.append(
                AdaptedPolicyPage(
                    page_number=page_number,
                    text=text,
                    extraction_method=str(method) if method else None,
                    ocr_confidence=confidence,
                )
            )
        if pages:
            return pages

    # Simple fallback when upstream provides flat `text` or `raw_text`
    for fallback_key in ("text", "raw_text", "content"):
        raw_text = raw_doc.get(fallback_key)
        if isinstance(raw_text, str) and raw_text.strip():
            pages.append(AdaptedPolicyPage(page_number=1, text=raw_text.strip()))
            return pages

    return pages


def _is_policy_doc_entry(
    key: str,
    entry: dict[str, Any],
    policy_doc_lookup: dict[str, Document],
) -> bool:
    doc_type = str(entry.get("document_type") or "").strip().lower()
    if doc_type == DocumentType.POLICY_DOCUMENT.value:
        return True
    entry_doc_id = str(entry.get("document_id") or key)
    if entry_doc_id in policy_doc_lookup:
        return True
    return False


def adapt_extracted_documents(
    extracted_documents: dict[str, Any] | Any,
    documents: Sequence[Document] | None = None,
) -> AdaptedPolicyCollection:
    """Adapt `state['extracted_documents']` into normalized policy documents.

    Supports Document Intelligence's `ParsedDocumentResult.to_state_dict()` keyed by
    `document_id`, as well as simple fallback dictionaries containing `pages` or `text`.
    """
    collection = AdaptedPolicyCollection()
    policy_doc_lookup: dict[str, Document] = {
        str(doc.document_id): doc
        for doc in (documents or ())
        if doc.document_type == DocumentType.POLICY_DOCUMENT
    }

    if not isinstance(extracted_documents, dict) or not extracted_documents:
        collection.missing_policy_document = True
        if policy_doc_lookup:
            collection.warnings.append(
                "Policy document(s) are registered on the claim, but extracted_documents is empty."
            )
        else:
            collection.warnings.append(
                "No policy document was found in extracted_documents."
            )
        return collection

    # Candidate mappings: primary Document Intelligence dict keyed by document_id,
    # or simple single-document fallback if top-level keys look like a document payload.
    candidates: list[tuple[str, Any]] = []
    if (
        "policy_clauses" in extracted_documents
        or "pages" in extracted_documents
        or (
            "document_type" in extracted_documents
            and not isinstance(extracted_documents.get("documents"), list)
        )
    ):
        candidates.append(
            (str(extracted_documents.get("document_id") or "policy"), extracted_documents)
        )
    else:
        for key, raw_entry in extracted_documents.items():
            if key in {
                "mock_mode",
                "synthetic_fixture",
                "claim_number",
                "source_document_count",
                "unresolved_items",
            }:
                continue
            if key == "documents" and isinstance(raw_entry, list):
                for idx, sub_entry in enumerate(raw_entry):
                    sub_key = (
                        str(sub_entry.get("document_id") or idx)
                        if isinstance(sub_entry, dict)
                        else str(idx)
                    )
                    candidates.append((sub_key, sub_entry))
            else:
                candidates.append((str(key), raw_entry))

    for key, raw_entry in candidates:

        if not isinstance(raw_entry, dict):
            collection.warnings.append(
                f"Ignoring malformed extracted_documents entry '{key}' (expected dict)."
            )
            continue

        if not _is_policy_doc_entry(str(key), raw_entry, policy_doc_lookup):
            continue

        matched_doc = policy_doc_lookup.get(str(raw_entry.get("document_id") or key))
        doc_id = _parse_optional_uuid(raw_entry.get("document_id")) or (
            matched_doc.document_id if matched_doc else _parse_optional_uuid(key)
        )
        file_name = (
            str(raw_entry.get("file_name") or "").strip()
            or (matched_doc.file_name if matched_doc else "")
            or f"policy_document_{key}"
        )
        status = str(raw_entry.get("status") or "parsed").strip().lower()

        raw_warnings = [
            str(w).strip()
            for w in (raw_entry.get("warnings") or [])
            if str(w).strip()
        ]
        raw_warnings.extend(
            str(w).strip()
            for w in (raw_entry.get("processing_warnings") or [])
            if str(w).strip()
        )
        raw_errors = [
            str(e).strip()
            for e in (raw_entry.get("processing_errors") or [])
            + (raw_entry.get("parse_errors") or [])
            if str(e).strip()
        ]
        raw_unresolved = [
            str(u).strip()
            for u in (raw_entry.get("unresolved_items") or [])
            if str(u).strip()
        ]

        pages = _adapt_pages(raw_entry)
        clauses = _adapt_policy_clauses(
            raw_entry.get("policy_clauses"),
            document_id=doc_id,
            file_name=file_name,
        )

        adapted_doc = AdaptedPolicyDocument(
            document_id=doc_id,
            file_name=file_name,
            status=status,
            pages=tuple(pages),
            policy_clauses=tuple(clauses),
            warnings=tuple(dict.fromkeys(raw_warnings)),
            errors=tuple(dict.fromkeys(raw_errors)),
            unresolved_items=tuple(dict.fromkeys(raw_unresolved)),
        )
        collection.policy_documents.append(adapted_doc)

        if status in {"failed", "unreadable"} or (not pages and not clauses):
            collection.unreadable_policy_documents.append(file_name)
            if raw_errors:
                collection.warnings.append(
                    f"Policy document '{file_name}' could not be read ({status}): {'; '.join(raw_errors)}"
                )
            else:
                collection.warnings.append(
                    f"Policy document '{file_name}' has no readable text or clauses (status={status})."
                )

    if not collection.policy_documents:
        collection.missing_policy_document = True
        if policy_doc_lookup:
            collection.warnings.append(
                "Policy document(s) registered on claim were not present in extracted_documents."
            )
        else:
            collection.warnings.append(
                "No document of type 'policy_document' was found in extracted_documents."
            )

    return collection


# ---------------------------------------------------------------------------
# Section- & Page-Preserving Chunker
# ---------------------------------------------------------------------------


def _split_long_text(text: str, max_chars: int) -> list[str]:
    """Split oversized paragraphs at sentence or whitespace boundaries."""
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return [cleaned] if cleaned else []

    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    parts: list[str] = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if current:
                parts.append(current)
                current = ""
            words = sentence.split()
            word_buf = ""
            for word in words:
                candidate = f"{word_buf} {word}".strip()
                if len(candidate) <= max_chars:
                    word_buf = candidate
                else:
                    if word_buf:
                        parts.append(word_buf)
                    word_buf = word
            if word_buf:
                parts.append(word_buf)
            continue

        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                parts.append(current)
            current = sentence

    if current:
        parts.append(current)

    return parts


def _split_page_into_sections(page_text: str) -> list[tuple[str | None, str]]:
    """Segment raw page text into (section_title, block_text) tuples."""
    blocks: list[tuple[str | None, str]] = []
    current_section: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        if not buffer:
            return
        joined = "\n".join(buffer).strip()
        buffer.clear()
        if joined:
            blocks.append((current_section, joined))

    for raw_line in page_text.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if _POLICY_SECTION_RE.match(line):
            flush()
            current_section = line
            continue
        buffer.append(line)

    flush()
    return blocks


def chunk_policy_documents(
    collection: AdaptedPolicyCollection,
    *,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
) -> list[PolicySectionChunk]:
    """Convert adapted policy documents into deduplicated, evidence-cited chunks."""
    if max_chunk_chars < 100:
        raise ValueError("max_chunk_chars must be at least 100.")

    chunks: list[PolicySectionChunk] = []

    for doc_idx, doc in enumerate(collection.policy_documents, start=1):
        if doc.status in {"failed", "unreadable"}:
            continue

        seen_normalized_by_page: set[tuple[int | None, str]] = set()
        chunk_counter = 0

        # 1. Preserve pre-extracted policy_clauses from Document Intelligence first.
        for clause in doc.policy_clauses:
            norm_text = _normalize_whitespace(clause.clause_text)
            if not norm_text:
                continue
            seen_normalized_by_page.add((clause.page_number, norm_text))

            for part in _split_long_text(clause.clause_text, max_chunk_chars):
                chunk_counter += 1
                evidence = clause.evidence or EvidenceReference(
                    document_id=doc.document_id,
                    document_name=doc.file_name,
                    page_number=clause.page_number,
                    section=clause.section_title,
                    quote=part,
                )
                chunks.append(
                    PolicySectionChunk(
                        chunk_id=f"pol-{doc_idx}-{chunk_counter}",
                        document_id=doc.document_id,
                        document_name=doc.file_name,
                        page_number=clause.page_number,
                        section_title=clause.section_title,
                        clause_type_hint=clause.clause_type,
                        text=part,
                        numeric_mentions=list(clause.numeric_values_raw)
                        or [m.group(0).strip() for m in _NUMERIC_MENTION_RE.finditer(part)],
                        evidence=evidence,
                        ocr_confidence=clause.ocr_confidence,
                    )
                )

        # 2. Chunk page text to capture clauses/coverage wording omitted by parser filters
        #    and to support fallback page-only inputs, without duplicating exact clauses.
        for page in doc.pages:
            for section_title, block_text in _split_page_into_sections(page.text):
                norm_block = _normalize_whitespace(block_text)
                if not norm_block:
                    continue
                if (page.page_number, norm_block) in seen_normalized_by_page:
                    continue
                if any(
                    page_num == page.page_number
                    and (norm_block in existing or existing in norm_block)
                    for page_num, existing in seen_normalized_by_page
                ):
                    continue

                seen_normalized_by_page.add((page.page_number, norm_block))
                for part in _split_long_text(block_text, max_chunk_chars):
                    chunk_counter += 1
                    chunks.append(
                        PolicySectionChunk(
                            chunk_id=f"pol-{doc_idx}-{chunk_counter}",
                            document_id=doc.document_id,
                            document_name=doc.file_name,
                            page_number=page.page_number,
                            section_title=section_title,
                            clause_type_hint=None,
                            text=part,
                            numeric_mentions=[
                                m.group(0).strip()
                                for m in _NUMERIC_MENTION_RE.finditer(part)
                            ],
                            evidence=EvidenceReference(
                                document_id=doc.document_id,
                                document_name=doc.file_name,
                                page_number=page.page_number,
                                section=section_title,
                                quote=part,
                            ),
                            ocr_confidence=page.ocr_confidence,
                        )
                    )

    return chunks
