"""Deterministic, evidence-grounded document parser for Document Intelligence."""

from collections.abc import Callable, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import math
import re
from typing import Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator

from app.agents.document_intelligence.extractor import ExtractedPdfPage
from app.agents.document_intelligence.ocr import OcrPageResult
from app.core.exceptions import DocumentValidationError
from app.schemas.agent import EvidenceReference
from app.schemas.enums import DocumentType

T = TypeVar("T")
ExtractionMethod = Literal["pymupdf", "tesseract_ocr"]
FieldStatus = Literal["extracted", "missing", "ambiguous"]
DocumentParseStatus = Literal["parsed", "parsed_with_warnings", "unreadable"]

_MONTH_DATE_FORMATS = (
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%B-%Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
)

_CURRENCY_PREFIX_RE = re.compile(
    r"^(?:INR|RS\.?|USD|\$|₹)\s*",
    re.IGNORECASE,
)
_STRICT_DECIMAL_RE = re.compile(
    r"^(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3}|\d+)(?:\.\d+)?$"
)
_NUMERIC_DATE_RE = re.compile(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")

_HOSPITAL_NAME_RE = re.compile(
    r"^(?:hospital(?:\s+name)?|clinic(?:\s+name)?|medical\s+cent(?:er|re)|"
    r"diagnostic\s+cent(?:er|re)|lab(?:oratory)?(?:\s+name)?|facility)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_HOSPITAL_ADDR_RE = re.compile(
    r"^(?:hospital\s+address|clinic\s+address|address)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_HOSPITAL_REG_RE = re.compile(
    r"^(?:hospital\s+reg(?:istration)?(?:\s*no\.?|\s*id)?|facility\s+id|rohini\s+id)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_STANDALONE_HOSPITAL_RE = re.compile(
    r"^[A-Za-z0-9&.,'()/\-\s]{3,80}$"
)
_HOSPITAL_KEYWORD_RE = re.compile(
    r"\b(?:hospital|medical\s+cent(?:er|re)|clinic|healthcare|health\s+care|"
    r"infirmary|nursing\s+home|institute\s+of\s+medical|diagnostic\s+cent(?:er|re))\b",
    re.IGNORECASE,
)
_HOSPITAL_NON_NAME_RE = re.compile(
    r"\b(?:bill|invoice|receipt|summary|statement|seal|signatory|synthetic|sample|"
    r"fictional|testing|disclaimer|valid|insurance|medical\s+use|record|page)\b",
    re.IGNORECASE,
)
_HOSPITAL_LABEL_ONLY_RE = re.compile(
    r"^(?:hospital(?:\s+name)?|clinic(?:\s+name)?|medical\s+cent(?:er|re)|"
    r"diagnostic\s+cent(?:er|re)|lab(?:oratory)?(?:\s+name)?|facility)\s*[:\-]?$",
    re.IGNORECASE,
)
_ADMISSION_LABEL_ONLY_RE = re.compile(
    r"^(?:date\s+of\s+admission|admission\s+date|admitted\s+on|doa)\s*[:\-]?$",
    re.IGNORECASE,
)
_DISCHARGE_LABEL_ONLY_RE = re.compile(
    r"^(?:date\s+of\s+discharge|discharge\s+date|discharged\s+on|dod)\s*[:\-]?$",
    re.IGNORECASE,
)

_DOCTOR_LABELED_RE = re.compile(
    r"^(?:treating\s+doctor|attending\s+doctor|doctor(?:\s+name)?|"
    r"physician|consultant|prescribed\s+by|referred\s+by|dr\.?\s+name)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_DOCTOR_PREFIX_RE = re.compile(r"^(Dr\.?\s+[A-Za-z][A-Za-z.\s'-]{1,80})$")
_DOCTOR_SPECIALTY_RE = re.compile(
    r"^(?:special(?:ty|isation|ization)|department)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_DOCTOR_REG_RE = re.compile(
    r"^(?:doctor\s+reg(?:istration)?(?:\s*no\.?|\s*id)?|"
    r"reg(?:istration)?\s*(?:no\.?|number|id)|mci\s*(?:no\.?|id)|kmc\s*(?:no\.?|id))\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_INLINE_REG_RE = re.compile(
    r"(?:\(|,|\s)\s*(?:reg(?:istration)?\.?\s*(?:no\.?|number|id)?\s*[:\-]?\s*([A-Z0-9/-]{3,30}))\)?",
    re.IGNORECASE,
)

_ADMISSION_DATE_RE = re.compile(
    r"^(?:date\s+of\s+admission|admission\s+date|admitted\s+on|doa)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_DISCHARGE_DATE_RE = re.compile(
    r"^(?:date\s+of\s+discharge|discharge\s+date|discharged\s+on|dod)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)

_DIAGNOSIS_LABELED_RE = re.compile(
    r"^(?:(primary|final|provisional|secondary)\s+)?diagnos(?:is|es)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_IMPRESSION_LABELED_RE = re.compile(
    r"^(?:impression|clinical\s+impression|conclusion|assessment)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_ICD_RE = re.compile(r"\bICD(?:-?10)?\s*[:\-]?\s*([A-TV-Z][0-9][0-9A-Z](?:\.[0-9A-Z]{1,4})?)\b", re.IGNORECASE)

_MEDICATION_LABELED_RE = re.compile(
    r"^(?:medications?|drugs?|rx|prescribed\s+medications?)\s*[:\-]\s*(.+)$",
    re.IGNORECASE,
)
_MEDICATION_PREFIX_RE = re.compile(
    r"^(?:Tab\.?|Cap\.?|Syp\.?|Inj\.?|Oint\.?|Drop\.?|Drops|Susp\.?|Rx)\s+(.+)$",
    re.IGNORECASE,
)
_DOSAGE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|g|gm|ml|iu|units?|%))\b",
    re.IGNORECASE,
)
_FREQUENCY_RE = re.compile(
    r"\b(\d-\d-\d(?:-\d)?|once\s+daily|twice\s+daily|thrice\s+daily|"
    r"every\s+\d+\s+hours?|q\d+h|OD|BD|BID|TID|TDS|QID|HS|PRN|SOS|STAT)\b",
    re.IGNORECASE,
)
_DURATION_RE = re.compile(
    r"\b(?:for\s+|x\s+)?(\d+\s*(?:days?|weeks?|wks?|months?))\b",
    re.IGNORECASE,
)

_BILL_TOTAL_RE = re.compile(
    r"^(grand\s+total|net\s+payable|total\s+amount|bill\s+total|"
    r"sub\s*-?\s*total|amount\s+paid|balance\s+due|discount|gst|tax|total)\s*[:\-]?\s*(.+)$",
    re.IGNORECASE,
)
_BILL_TOTAL_LABEL_ONLY_RE = re.compile(
    r"^(grand\s+total|net\s+payable|total\s+amount|bill\s+total|"
    r"sub\s*-?\s*total|amount\s+paid|balance\s+due|discount|gst|tax|total)\s*[:\-]?$",
    re.IGNORECASE,
)
_BILL_HEADER_RE = re.compile(
    r"^(?:sr\.?\s*no\.?|s\.?\s*no\.?|item|particulars|description|service)"
    r".*(?:qty|quantity|rate|unit\s*price|amount|total|charges)\b",
    re.IGNORECASE,
)
_BILL_SINGLE_COLUMN_HEADER_RE = re.compile(
    r"^(?:sr\.?\s*no\.?|s\.?\s*no\.?|item|particulars|description|service|"
    r"qty|quantity|rate(?:\s*\([^)]+\))?|unit\s*price(?:\s*\([^)]+\))?|"
    r"amount(?:\s*\([^)]+\))?|total(?:\s*\([^)]+\))?|charges(?:\s*\([^)]+\))?)$",
    re.IGNORECASE,
)
_BILL_AMOUNT_CELL_RE = re.compile(
    r"^(?:(?:INR|RS\.?|USD|\$|₹)\s*)?"
    r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3}|\d+)(?:\.\d{1,2})?$",
    re.IGNORECASE,
)
_BILL_QTY_CELL_RE = re.compile(
    r"^(\d+(?:\.\d+)?)(?:\s+[A-Za-z][A-Za-z./\-]{0,20})?$"
)
_BILL_SECTION_STOP_RE = re.compile(
    r"^(?:discharge\s+summary|authorized\s+signatory|hospital\s+seal|"
    r"notes?\s*[:\-]|terms\s+and\s+conditions|all\s+names|this\s+is\s+not)",
    re.IGNORECASE,
)
_BILL_IGNORE_LINE_RE = re.compile(
    r"^(?:page\s+\d+(?:\s+of\s+\d+)?|patient(?:\s+name|\s+id|\s+ref)?\s*[:\-]|"
    r"claim\s*(?:no|number|id)\s*[:\-]|policy\s*(?:no|number|id)\s*[:\-]|"
    r"bill\s*(?:no|number|date)\s*[:\-]|invoice\s*(?:no|number|date)\s*[:\-]|"
    r"date\s*[:\-]|gstin\s*[:\-]|phone\s*[:\-]|tel\s*[:\-])",
    re.IGNORECASE,
)
_BILL_ROW_MARKER_RE = re.compile(
    r"(?:^\d+[.)]\s+|(?:INR|RS\.?|USD|\$|₹)\s*\S+|\s\d[\d,./]*$)",
    re.IGNORECASE,
)

_POLICY_SECTION_RE = re.compile(
    r"^(?:section|clause|article)\s+[A-Za-z0-9.\-]+(?:\s*[:\-]\s*.*)?$|"
    r"^\d+(?:\.\d+)*[.)]\s+[A-Z][A-Za-z0-9\s,&()/\-]{2,80}$",
)
_POLICY_NUMERIC_RE = re.compile(
    r"(?:INR|RS\.?|USD|\$|₹)\s*\d[\d,]*(?:\.\d+)?|\b\d+(?:\.\d+)?\s*%|\b\d+\s*(?:days?|months?|years?)\b",
    re.IGNORECASE,
)
_POLICY_CLAUSE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("room_rent_limit", ("room rent", "icu limit", "icu charges", "room category", "single private room")),
    ("copayment", ("co-pay", "copay", "co payment", "copayment")),
    ("deductible", ("deductible", "excess clause")),
    ("waiting_period", ("waiting period", "pre-existing disease", "ped waiting")),
    ("exclusion", ("exclusion", "excluded", "not covered", "not payable", "shall not be liable")),
    ("sub_limit", ("sub-limit", "sublimit", "capping", "maximum payable", "capped at")),
)

_EXPECTED_FIELDS_BY_TYPE: dict[DocumentType, tuple[str, ...]] = {
    DocumentType.HOSPITAL_BILL: ("hospital.name", "bill_line_items", "bill_totals"),
    DocumentType.DISCHARGE_SUMMARY: (
        "hospital.name",
        "doctors",
        "stay_dates.admission_date",
        "stay_dates.discharge_date",
        "diagnoses",
    ),
    DocumentType.PRESCRIPTION: ("doctors", "medications"),
    DocumentType.POLICY_DOCUMENT: ("policy_clauses",),
    DocumentType.DIAGNOSTIC_REPORT: ("hospital.name", "diagnoses"),
    DocumentType.OTHER: (),
}


class NormalizedPageInput(BaseModel):
    """Binary-agnostic normalized page input produced by PDF extraction or OCR."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(..., ge=1)
    text: str
    extraction_method: ExtractionMethod
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class ExtractionProvenance(BaseModel):
    """Extraction-quality provenance; ocr_confidence reflects OCR quality only, never factual validity."""

    model_config = ConfigDict(frozen=True)

    extraction_method: ExtractionMethod
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class PageExtractionSummary(BaseModel):
    """Ordered per-page extraction metadata preserved on ParsedDocumentResult."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(..., ge=1)
    extraction_method: ExtractionMethod
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    has_text: bool


class ExtractedValue(BaseModel, Generic[T]):
    """Reusable field wrapper preserving value, raw text, evidence, provenance, and uncertainty."""

    model_config = ConfigDict(frozen=True)

    value: T | None = None
    raw_text: str | None = None
    status: FieldStatus = "missing"
    evidence: list[EvidenceReference] = Field(default_factory=list)
    provenance: ExtractionProvenance | None = None
    uncertainty_note: str | None = None

    @field_serializer("value", when_used="json")
    def serialize_value(self, value: T | None) -> Any:
        if isinstance(value, Decimal):
            return str(value)
        return value

    @model_validator(mode="after")
    def validate_status_invariants(self) -> "ExtractedValue[T]":
        if self.status == "missing":
            if self.value is not None:
                raise ValueError(
                    "ExtractedValue with status 'missing' must have value=None."
                )
            if self.evidence:
                raise ValueError(
                    "ExtractedValue with status 'missing' must not have evidence."
                )
        elif self.status == "extracted":
            if self.value is None:
                raise ValueError(
                    "ExtractedValue with status 'extracted' must provide a value."
                )
            if not self.evidence:
                raise ValueError(
                    "ExtractedValue with status 'extracted' must provide supporting evidence."
                )
            if self.provenance is None:
                raise ValueError(
                    "ExtractedValue with status 'extracted' must provide provenance."
                )
        elif self.status == "ambiguous":
            if self.value is not None:
                raise ValueError(
                    "ExtractedValue with status 'ambiguous' must have value=None."
                )
            if not self.raw_text or not self.raw_text.strip():
                raise ValueError(
                    "ExtractedValue with status 'ambiguous' must preserve raw_text."
                )
            if not self.evidence:
                raise ValueError(
                    "ExtractedValue with status 'ambiguous' must provide supporting evidence."
                )
            if self.provenance is None:
                raise ValueError(
                    "ExtractedValue with status 'ambiguous' must provide provenance."
                )
            if not self.uncertainty_note or not self.uncertainty_note.strip():
                raise ValueError(
                    "ExtractedValue with status 'ambiguous' must provide uncertainty_note."
                )
        return self


class HospitalDetails(BaseModel):
    """Field-level traced hospital metadata."""

    model_config = ConfigDict(frozen=True)

    name: ExtractedValue[str]
    address: ExtractedValue[str]
    registration_id: ExtractedValue[str]


class DoctorDetails(BaseModel):
    """Field-level traced clinician metadata."""

    model_config = ConfigDict(frozen=True)

    name: ExtractedValue[str]
    specialty: ExtractedValue[str]
    registration_number: ExtractedValue[str]


class StayDates(BaseModel):
    """Field-level traced hospitalisation dates."""

    model_config = ConfigDict(frozen=True)

    admission_date: ExtractedValue[date]
    discharge_date: ExtractedValue[date]


class DiagnosisEntry(BaseModel):
    """Extracted diagnosis or clinical impression with field-level provenance."""

    model_config = ConfigDict(frozen=True)

    name: ExtractedValue[str]
    icd_code: ExtractedValue[str]
    is_primary: bool | None = None
    raw_line: str = Field(..., min_length=1)
    evidence: EvidenceReference
    provenance: ExtractionProvenance
    uncertainty_note: str | None = None


class MedicationEntry(BaseModel):
    """Extracted medication item; unstated dosage, frequency, or duration stay missing."""

    model_config = ConfigDict(frozen=True)

    name: ExtractedValue[str]
    dosage: ExtractedValue[str]
    frequency: ExtractedValue[str]
    duration: ExtractedValue[str]
    raw_line: str = Field(..., min_length=1)
    evidence: EvidenceReference
    provenance: ExtractionProvenance
    uncertainty_note: str | None = None


class BillLineItem(BaseModel):
    """Extracted itemized hospital charge with Decimal-safe fields and raw line trace."""

    model_config = ConfigDict(frozen=True)

    description: ExtractedValue[str]
    quantity: ExtractedValue[Decimal]
    unit_price: ExtractedValue[Decimal]
    amount: ExtractedValue[Decimal]
    raw_line: str = Field(..., min_length=1)
    evidence: EvidenceReference
    provenance: ExtractionProvenance
    uncertainty_note: str | None = None


class PolicyClauseEntry(BaseModel):
    """Verbatim extracted policy clause with section title and raw numeric mentions."""

    model_config = ConfigDict(frozen=True)

    clause_type: str = Field(..., min_length=1)
    section_title: ExtractedValue[str]
    clause_text: str = Field(..., min_length=1)
    numeric_values_raw: list[str] = Field(default_factory=list)
    evidence: EvidenceReference
    provenance: ExtractionProvenance
    uncertainty_note: str | None = None


class ParsedDocumentResult(BaseModel):
    """Single-document structured extraction output ready for agent assembly by document_id."""

    model_config = ConfigDict(frozen=True)

    document_id: UUID
    file_name: str = Field(..., min_length=1, max_length=255)
    document_type: DocumentType
    status: DocumentParseStatus
    page_count: int = Field(..., ge=0)
    pages_with_text: int = Field(..., ge=0)
    ocr_applied: bool
    extraction_methods_used: list[ExtractionMethod] = Field(default_factory=list)
    page_provenance: list[PageExtractionSummary] = Field(default_factory=list)
    hospital: HospitalDetails
    doctors: list[DoctorDetails] = Field(default_factory=list)
    stay_dates: StayDates
    diagnoses: list[DiagnosisEntry] = Field(default_factory=list)
    medications: list[MedicationEntry] = Field(default_factory=list)
    bill_line_items: list[BillLineItem] = Field(default_factory=list)
    bill_totals: dict[str, ExtractedValue[Decimal]] = Field(default_factory=dict)
    policy_clauses: list[PolicyClauseEntry] = Field(default_factory=list)
    missing_expected_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    parse_errors: list[str] = Field(default_factory=list)
    unresolved_items: list[str] = Field(default_factory=list)

    def to_state_dict(self) -> dict[str, Any]:
        """Serialize cleanly (Decimal as str, UUID/date/Enum as JSON primitives) for ClaimState."""
        return self.model_dump(mode="json")


class _DocumentContext:
    """Mutable parsing accumulator converted into an immutable ParsedDocumentResult."""

    def __init__(
        self,
        *,
        document_id: UUID,
        file_name: str,
        document_type: DocumentType,
        pages: list[NormalizedPageInput],
        low_confidence_threshold: float,
    ) -> None:
        self.document_id = document_id
        self.file_name = file_name
        self.document_type = document_type
        self.pages = pages
        self.low_confidence_threshold = low_confidence_threshold

        self.hospital_name: ExtractedValue[str] = _missing_field(
            "Hospital or facility name was not found in extracted text."
        )
        self.hospital_address: ExtractedValue[str] = _missing_field(
            "Hospital or facility address was not found in extracted text."
        )
        self.hospital_reg_id: ExtractedValue[str] = _missing_field(
            "Hospital registration ID was not found in extracted text."
        )

        self.admission_date: ExtractedValue[date] = _missing_field(
            "Admission date was not found in extracted text."
        )
        self.discharge_date: ExtractedValue[date] = _missing_field(
            "Discharge date was not found in extracted text."
        )

        self.doctors: list[DoctorDetails] = []
        self.diagnoses: list[DiagnosisEntry] = []
        self.medications: list[MedicationEntry] = []
        self.bill_line_items: list[BillLineItem] = []
        self.bill_totals: dict[str, ExtractedValue[Decimal]] = {}
        self.policy_clauses: list[PolicyClauseEntry] = []

        self.warnings: list[str] = []
        self.parse_errors: list[str] = []
        self.unresolved_items: list[str] = []

    def make_evidence(
        self,
        page: NormalizedPageInput,
        quote: str,
        *,
        section: str | None = None,
    ) -> EvidenceReference:
        return EvidenceReference(
            document_id=self.document_id,
            document_name=self.file_name,
            page_number=page.page_number,
            section=section,
            quote=quote.strip(),
        )

    def make_provenance(self, page: NormalizedPageInput) -> ExtractionProvenance:
        return ExtractionProvenance(
            extraction_method=page.extraction_method,
            ocr_confidence=page.confidence,
        )

    def quality_note(self, page: NormalizedPageInput) -> str | None:
        if page.extraction_method != "tesseract_ocr":
            return None
        if page.confidence is None:
            return (
                "Extracted via Tesseract OCR without token confidence score; "
                "OCR quality is unverified."
            )
        if page.confidence < self.low_confidence_threshold:
            return (
                f"Extracted via low-confidence Tesseract OCR ({page.confidence:.2f}); "
                "requires visual verification."
            )
        return None


def _missing_field(note: str) -> ExtractedValue[Any]:
    return ExtractedValue(value=None, status="missing", uncertainty_note=note)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _normalize_pages(
    pages: Sequence[NormalizedPageInput | ExtractedPdfPage | OcrPageResult],
) -> list[NormalizedPageInput]:
    if isinstance(pages, (str, bytes, bytearray)) or not isinstance(pages, Sequence):
        raise TypeError("pages must be a sequence of normalized or extracted page objects.")

    normalized: list[NormalizedPageInput] = []
    prev_page_number = 0

    for item in pages:
        if isinstance(item, NormalizedPageInput):
            page = item
        elif isinstance(item, ExtractedPdfPage):
            page = NormalizedPageInput(
                page_number=item.page_number,
                text=item.text,
                extraction_method=item.extraction_method,
                confidence=None,
            )
        elif isinstance(item, OcrPageResult):
            page = NormalizedPageInput(
                page_number=item.page_number,
                text=item.text,
                extraction_method=item.extraction_method,
                confidence=item.confidence,
            )
        else:
            raise TypeError(
                "Each page must be NormalizedPageInput, ExtractedPdfPage, or OcrPageResult, "
                f"got {type(item).__name__}."
            )

        if page.page_number <= prev_page_number:
            raise DocumentValidationError(
                f"Page numbers must be strictly increasing and positive; "
                f"got page {page.page_number} after page {prev_page_number}."
            )
        prev_page_number = page.page_number
        normalized.append(page)

    return normalized


def _parse_date_field(
    raw_value: str,
    *,
    ctx: _DocumentContext,
    page: NormalizedPageInput,
    raw_line: str,
    section: str,
    field_label: str,
) -> ExtractedValue[date]:
    cleaned = raw_value.strip().rstrip(".")
    evidence = [ctx.make_evidence(page, raw_line, section=section)]
    provenance = ctx.make_provenance(page)
    quality_note = ctx.quality_note(page)

    if not cleaned:
        return _missing_field(f"{field_label} label had no value on page {page.page_number}.")

    iso_match = _ISO_DATE_RE.match(cleaned)
    if iso_match:
        year, month, day = (int(part) for part in iso_match.groups())
        try:
            parsed = date(year, month, day)
            return ExtractedValue[date](
                value=parsed,
                raw_text=cleaned,
                status="extracted",
                evidence=evidence,
                provenance=provenance,
                uncertainty_note=quality_note,
            )
        except ValueError:
            note = f"Invalid calendar date '{cleaned}' for {field_label} on page {page.page_number}."
            ctx.unresolved_items.append(note)
            return ExtractedValue[date](
                value=None,
                raw_text=cleaned,
                status="ambiguous",
                evidence=evidence,
                provenance=provenance,
                uncertainty_note=note,
            )

    for fmt in _MONTH_DATE_FORMATS:
        try:
            parsed = datetime.strptime(cleaned, fmt).date()
            return ExtractedValue[date](
                value=parsed,
                raw_text=cleaned,
                status="extracted",
                evidence=evidence,
                provenance=provenance,
                uncertainty_note=quality_note,
            )
        except ValueError:
            continue

    num_match = _NUMERIC_DATE_RE.match(cleaned)
    if num_match:
        first, second, year = (int(part) for part in num_match.groups())
        if first > 12 and second <= 12:
            candidate: tuple[int, int, int] | None = (year, second, first)
        elif first <= 12 and second > 12:
            candidate = (year, first, second)
        elif first == second and first <= 12:
            candidate = (year, first, second)
        else:
            note = (
                f"Ambiguous numeric date '{cleaned}' for {field_label} on page {page.page_number} "
                "(could represent DD/MM or MM/DD)."
            )
            ctx.unresolved_items.append(note)
            return ExtractedValue[date](
                value=None,
                raw_text=cleaned,
                status="ambiguous",
                evidence=evidence,
                provenance=provenance,
                uncertainty_note=note,
            )

        try:
            parsed = date(*candidate)
            return ExtractedValue[date](
                value=parsed,
                raw_text=cleaned,
                status="extracted",
                evidence=evidence,
                provenance=provenance,
                uncertainty_note=quality_note,
            )
        except ValueError:
            note = f"Invalid calendar date '{cleaned}' for {field_label} on page {page.page_number}."
            ctx.unresolved_items.append(note)
            return ExtractedValue[date](
                value=None,
                raw_text=cleaned,
                status="ambiguous",
                evidence=evidence,
                provenance=provenance,
                uncertainty_note=note,
            )

    note = f"Unrecognized date format '{cleaned}' for {field_label} on page {page.page_number}."
    ctx.unresolved_items.append(note)
    return ExtractedValue[date](
        value=None,
        raw_text=cleaned,
        status="ambiguous",
        evidence=evidence,
        provenance=provenance,
        uncertainty_note=note,
    )


def _parse_decimal_field(
    raw_value: str,
    *,
    ctx: _DocumentContext,
    page: NormalizedPageInput,
    raw_line: str,
    section: str,
    field_label: str,
    allow_zero: bool = True,
) -> ExtractedValue[Decimal]:
    cleaned = raw_value.strip()
    evidence = [ctx.make_evidence(page, raw_line, section=section)]
    provenance = ctx.make_provenance(page)
    quality_note = ctx.quality_note(page)

    without_currency = _CURRENCY_PREFIX_RE.sub("", cleaned).strip()
    if not without_currency:
        return _missing_field(f"{field_label} had no numeric value on page {page.page_number}.")

    if not _STRICT_DECIMAL_RE.match(without_currency):
        note = (
            f"Ambiguous or malformed numeric value '{cleaned}' for {field_label} "
            f"on page {page.page_number}."
        )
        ctx.unresolved_items.append(note)
        return ExtractedValue[Decimal](
            value=None,
            raw_text=cleaned,
            status="ambiguous",
            evidence=evidence,
            provenance=provenance,
            uncertainty_note=note,
        )

    try:
        parsed = Decimal(without_currency.replace(",", ""))
    except InvalidOperation:
        note = f"Failed to parse Decimal value '{cleaned}' for {field_label} on page {page.page_number}."
        ctx.unresolved_items.append(note)
        return ExtractedValue[Decimal](
            value=None,
            raw_text=cleaned,
            status="ambiguous",
            evidence=evidence,
            provenance=provenance,
            uncertainty_note=note,
        )

    if not allow_zero and parsed <= Decimal("0"):
        note = f"Non-positive value '{cleaned}' for {field_label} on page {page.page_number}."
        ctx.unresolved_items.append(note)
        return ExtractedValue[Decimal](
            value=None,
            raw_text=cleaned,
            status="ambiguous",
            evidence=evidence,
            provenance=provenance,
            uncertainty_note=note,
        )

    return ExtractedValue[Decimal](
        value=parsed,
        raw_text=cleaned,
        status="extracted",
        evidence=evidence,
        provenance=provenance,
        uncertainty_note=quality_note,
    )


def _make_text_field(
    value: str,
    *,
    ctx: _DocumentContext,
    page: NormalizedPageInput,
    raw_line: str,
    section: str,
) -> ExtractedValue[str]:
    cleaned = value.strip()
    return ExtractedValue[str](
        value=cleaned,
        raw_text=cleaned,
        status="extracted",
        evidence=[ctx.make_evidence(page, raw_line, section=section)],
        provenance=ctx.make_provenance(page),
        uncertainty_note=ctx.quality_note(page),
    )


def _looks_like_standalone_hospital_name(line: str) -> bool:
    if not _STANDALONE_HOSPITAL_RE.match(line):
        return False
    if line.endswith(".") or ":" in line:
        return False
    if _HOSPITAL_NON_NAME_RE.search(line):
        return False
    return bool(_HOSPITAL_KEYWORD_RE.search(line))


def _extract_common_hospital_and_dates(ctx: _DocumentContext) -> None:
    """Extract hospital fields, doctors, and stay dates independently per field."""
    for page in ctx.pages:
        active_doctor_idx: int | None = None
        lines = [raw.strip() for raw in page.text.splitlines() if raw.strip()]
        idx = 0
        while idx < len(lines):
            line = lines[idx]
            next_line = lines[idx + 1] if idx + 1 < len(lines) else None

            if ctx.hospital_name.status == "missing":
                match = _HOSPITAL_NAME_RE.match(line)
                if match and match.group(1).strip():
                    ctx.hospital_name = _make_text_field(
                        match.group(1),
                        ctx=ctx,
                        page=page,
                        raw_line=line,
                        section="Hospital Details",
                    )
                    idx += 1
                    continue
                if _HOSPITAL_LABEL_ONLY_RE.match(line) and next_line:
                    ctx.hospital_name = _make_text_field(
                        next_line,
                        ctx=ctx,
                        page=page,
                        raw_line=f"{line}: {next_line}",
                        section="Hospital Details",
                    )
                    idx += 2
                    continue
                if _looks_like_standalone_hospital_name(line):
                    ctx.hospital_name = _make_text_field(
                        line,
                        ctx=ctx,
                        page=page,
                        raw_line=line,
                        section="Hospital Details",
                    )
                    idx += 1
                    continue

            if ctx.hospital_address.status == "missing":
                match = _HOSPITAL_ADDR_RE.match(line)
                if match and match.group(1).strip():
                    ctx.hospital_address = _make_text_field(
                        match.group(1),
                        ctx=ctx,
                        page=page,
                        raw_line=line,
                        section="Hospital Details",
                    )
                    idx += 1
                    continue

            if ctx.hospital_reg_id.status == "missing":
                match = _HOSPITAL_REG_RE.match(line)
                if match and match.group(1).strip():
                    ctx.hospital_reg_id = _make_text_field(
                        match.group(1),
                        ctx=ctx,
                        page=page,
                        raw_line=line,
                        section="Hospital Details",
                    )
                    idx += 1
                    continue

            if ctx.admission_date.status == "missing":
                match = _ADMISSION_DATE_RE.match(line)
                if match:
                    ctx.admission_date = _parse_date_field(
                        match.group(1),
                        ctx=ctx,
                        page=page,
                        raw_line=line,
                        section="Stay Dates",
                        field_label="admission_date",
                    )
                    idx += 1
                    continue
                if _ADMISSION_LABEL_ONLY_RE.match(line) and next_line:
                    parsed_adm = _parse_date_field(
                        next_line,
                        ctx=ctx,
                        page=page,
                        raw_line=f"{line}: {next_line}",
                        section="Stay Dates",
                        field_label="admission_date",
                    )
                    if parsed_adm.status == "extracted":
                        ctx.admission_date = parsed_adm
                        idx += 2
                        continue

            if ctx.discharge_date.status == "missing":
                match = _DISCHARGE_DATE_RE.match(line)
                if match:
                    ctx.discharge_date = _parse_date_field(
                        match.group(1),
                        ctx=ctx,
                        page=page,
                        raw_line=line,
                        section="Stay Dates",
                        field_label="discharge_date",
                    )
                    idx += 1
                    continue
                if _DISCHARGE_LABEL_ONLY_RE.match(line) and next_line:
                    parsed_dis = _parse_date_field(
                        next_line,
                        ctx=ctx,
                        page=page,
                        raw_line=f"{line}: {next_line}",
                        section="Stay Dates",
                        field_label="discharge_date",
                    )
                    if parsed_dis.status == "extracted":
                        ctx.discharge_date = parsed_dis
                        idx += 2
                        continue

            doc_match = _DOCTOR_LABELED_RE.match(line) or _DOCTOR_PREFIX_RE.match(line)
            if doc_match:
                raw_doc_text = doc_match.group(1).strip()
                reg_field: ExtractedValue[str] = _missing_field(
                    "Doctor registration number was not stated."
                )
                spec_field: ExtractedValue[str] = _missing_field(
                    "Doctor specialty was not stated."
                )

                inline_reg = _INLINE_REG_RE.search(raw_doc_text)
                clean_name = raw_doc_text
                if inline_reg:
                    reg_val = inline_reg.group(1).strip()
                    reg_field = _make_text_field(
                        reg_val,
                        ctx=ctx,
                        page=page,
                        raw_line=line,
                        section="Doctor Details",
                    )
                    clean_name = _INLINE_REG_RE.sub("", raw_doc_text).strip(" ,;-")

                if "," in clean_name:
                    name_part, maybe_spec = [part.strip() for part in clean_name.split(",", 1)]
                    if name_part:
                        clean_name = name_part
                    if maybe_spec and not _INLINE_REG_RE.search(maybe_spec):
                        spec_field = _make_text_field(
                            maybe_spec,
                            ctx=ctx,
                            page=page,
                            raw_line=line,
                            section="Doctor Details",
                        )

                if clean_name:
                    doctor = DoctorDetails(
                        name=_make_text_field(
                            clean_name,
                            ctx=ctx,
                            page=page,
                            raw_line=line,
                            section="Doctor Details",
                        ),
                        specialty=spec_field,
                        registration_number=reg_field,
                    )
                    ctx.doctors.append(doctor)
                    active_doctor_idx = len(ctx.doctors) - 1
                idx += 1
                continue

            if active_doctor_idx is not None:
                active_doc = ctx.doctors[active_doctor_idx]
                spec_match = _DOCTOR_SPECIALTY_RE.match(line)
                if spec_match and active_doc.specialty.status == "missing" and spec_match.group(1).strip():
                    ctx.doctors[active_doctor_idx] = active_doc.model_copy(
                        update={
                            "specialty": _make_text_field(
                                spec_match.group(1),
                                ctx=ctx,
                                page=page,
                                raw_line=line,
                                section="Doctor Details",
                            )
                        }
                    )
                    idx += 1
                    continue

                reg_match = _DOCTOR_REG_RE.match(line)
                if (
                    reg_match
                    and active_doc.registration_number.status == "missing"
                    and reg_match.group(1).strip()
                ):
                    ctx.doctors[active_doctor_idx] = active_doc.model_copy(
                        update={
                            "registration_number": _make_text_field(
                                reg_match.group(1),
                                ctx=ctx,
                                page=page,
                                raw_line=line,
                                section="Doctor Details",
                            )
                        }
                    )
                    idx += 1
                    continue

            idx += 1


def _split_bill_columns(line: str) -> list[str]:
    if "|" in line:
        return [part.strip() for part in line.split("|") if part.strip()]
    if "\t" in line:
        return [part.strip() for part in line.split("\t") if part.strip()]
    return [part.strip() for part in re.split(r"\s{2,}", line) if part.strip()]


def _normalize_bill_total_key(label_raw: str) -> str:
    normalized = re.sub(r"[\s-]+", "_", label_raw.strip().lower())
    if normalized == "sub_total":
        return "subtotal"
    return normalized


def _parse_quantity_field(
    raw_qty: str,
    *,
    ctx: _DocumentContext,
    page: NormalizedPageInput,
    raw_line: str,
) -> ExtractedValue[Decimal]:
    cleaned = raw_qty.strip()
    qty_match = _BILL_QTY_CELL_RE.match(cleaned)
    numeric_part = qty_match.group(1) if qty_match else cleaned
    parsed = _parse_decimal_field(
        numeric_part,
        ctx=ctx,
        page=page,
        raw_line=raw_line,
        section="Hospital Bill Line Items",
        field_label="line_item.quantity",
        allow_zero=False,
    )
    if parsed.raw_text != cleaned:
        return parsed.model_copy(update={"raw_text": cleaned})
    return parsed


def _is_amount_cell(line: str) -> bool:
    return bool(_BILL_AMOUNT_CELL_RE.match(line.strip()))


def _is_quantity_cell(line: str) -> bool:
    return bool(_BILL_QTY_CELL_RE.match(line.strip()))


def _build_multiline_bill_item(
    row_buffer: list[str],
    *,
    has_qty_rate_columns: bool,
    ctx: _DocumentContext,
    page: NormalizedPageInput,
) -> BillLineItem | None:
    if has_qty_rate_columns and len(row_buffer) >= 4:
        qty_raw = row_buffer[-3]
        unit_raw = row_buffer[-2]
        amount_raw = row_buffer[-1]
        if _is_quantity_cell(qty_raw) and _is_amount_cell(unit_raw) and _is_amount_cell(amount_raw):
            desc_parts = row_buffer[:-3]
            if desc_parts and re.match(r"^\d+\.?$", desc_parts[0]):
                desc_parts = desc_parts[1:]
            desc_raw = " ".join(part.strip() for part in desc_parts if part.strip()).strip()
            if desc_raw:
                raw_line = " | ".join(row_buffer)
                qty_field = _parse_quantity_field(qty_raw, ctx=ctx, page=page, raw_line=raw_line)
                unit_field = _parse_decimal_field(
                    unit_raw,
                    ctx=ctx,
                    page=page,
                    raw_line=raw_line,
                    section="Hospital Bill Line Items",
                    field_label="line_item.unit_price",
                )
                amount_field = _parse_decimal_field(
                    amount_raw,
                    ctx=ctx,
                    page=page,
                    raw_line=raw_line,
                    section="Hospital Bill Line Items",
                    field_label="line_item.amount",
                )
                if amount_field.status == "extracted":
                    return BillLineItem(
                        description=_make_text_field(
                            desc_raw,
                            ctx=ctx,
                            page=page,
                            raw_line=raw_line,
                            section="Hospital Bill Line Items",
                        ),
                        quantity=qty_field,
                        unit_price=unit_field,
                        amount=amount_field,
                        raw_line=raw_line,
                        evidence=ctx.make_evidence(
                            page, raw_line, section="Hospital Bill Line Items"
                        ),
                        provenance=ctx.make_provenance(page),
                        uncertainty_note=ctx.quality_note(page),
                    )
    elif not has_qty_rate_columns and len(row_buffer) >= 2:
        amount_raw = row_buffer[-1]
        if _is_amount_cell(amount_raw):
            desc_parts = row_buffer[:-1]
            if desc_parts and re.match(r"^\d+\.?$", desc_parts[0]):
                desc_parts = desc_parts[1:]
            desc_raw = " ".join(part.strip() for part in desc_parts if part.strip()).strip()
            if desc_raw:
                raw_line = " | ".join(row_buffer)
                amount_field = _parse_decimal_field(
                    amount_raw,
                    ctx=ctx,
                    page=page,
                    raw_line=raw_line,
                    section="Hospital Bill Line Items",
                    field_label="line_item.amount",
                )
                if amount_field.status == "extracted":
                    return BillLineItem(
                        description=_make_text_field(
                            desc_raw,
                            ctx=ctx,
                            page=page,
                            raw_line=raw_line,
                            section="Hospital Bill Line Items",
                        ),
                        quantity=_missing_field("Quantity was not specified for this bill line item."),
                        unit_price=_missing_field("Unit price was not specified for this bill line item."),
                        amount=amount_field,
                        raw_line=raw_line,
                        evidence=ctx.make_evidence(
                            page, raw_line, section="Hospital Bill Line Items"
                        ),
                        provenance=ctx.make_provenance(page),
                        uncertainty_note=ctx.quality_note(page),
                    )
    return None


def _parse_hospital_bill(ctx: _DocumentContext) -> None:
    _extract_common_hospital_and_dates(ctx)

    for page in ctx.pages:
        lines = [raw.strip() for raw in page.text.splitlines() if raw.strip()]
        in_items_section = False
        multiline_table = False
        has_qty_rate_columns = False
        row_buffer: list[str] = []

        def flush_unresolved_buffer() -> None:
            if row_buffer:
                ctx.unresolved_items.append(
                    f"Page {page.page_number}: unparseable hospital bill row preserved verbatim: {' | '.join(row_buffer)}"
                )
                row_buffer.clear()

        idx = 0
        while idx < len(lines):
            line = lines[idx]
            next_line = lines[idx + 1] if idx + 1 < len(lines) else None

            if (
                _HOSPITAL_NAME_RE.match(line)
                or _HOSPITAL_ADDR_RE.match(line)
                or _HOSPITAL_REG_RE.match(line)
                or _ADMISSION_DATE_RE.match(line)
                or _DISCHARGE_DATE_RE.match(line)
                or _DOCTOR_LABELED_RE.match(line)
                or _DOCTOR_PREFIX_RE.match(line)
                or _DOCTOR_SPECIALTY_RE.match(line)
                or _DOCTOR_REG_RE.match(line)
            ):
                idx += 1
                continue

            if _BILL_HEADER_RE.match(line):
                flush_unresolved_buffer()
                in_items_section = True
                multiline_table = False
                has_qty_rate_columns = bool(
                    re.search(r"\b(?:qty|quantity)\b", line, re.IGNORECASE)
                    and re.search(r"\b(?:rate|unit\s*price)\b", line, re.IGNORECASE)
                )
                idx += 1
                continue

            # Detect multi-line table header sequence (e.g., Description / Quantity / Rate / Amount on separate lines)
            if _BILL_SINGLE_COLUMN_HEADER_RE.match(line):
                header_lines = [line]
                look = idx + 1
                while look < len(lines) and len(header_lines) < 5 and _BILL_SINGLE_COLUMN_HEADER_RE.match(lines[look]):
                    header_lines.append(lines[look])
                    look += 1
                joined_headers = " ".join(header_lines)
                if len(header_lines) >= 2 and re.search(
                    r"\b(?:amount|total|charges)\b", joined_headers, re.IGNORECASE
                ):
                    flush_unresolved_buffer()
                    in_items_section = True
                    multiline_table = True
                    has_qty_rate_columns = bool(
                        re.search(r"\b(?:qty|quantity)\b", joined_headers, re.IGNORECASE)
                        and re.search(r"\b(?:rate|unit\s*price)\b", joined_headers, re.IGNORECASE)
                    )
                    idx = look
                    continue

            total_label_only = _BILL_TOTAL_LABEL_ONLY_RE.match(line)
            if total_label_only and next_line and _is_amount_cell(next_line):
                flush_unresolved_buffer()
                normalized_key = _normalize_bill_total_key(total_label_only.group(1))
                parsed_total = _parse_decimal_field(
                    next_line,
                    ctx=ctx,
                    page=page,
                    raw_line=f"{line}: {next_line}",
                    section="Bill Totals",
                    field_label=normalized_key,
                )
                if normalized_key not in ctx.bill_totals:
                    ctx.bill_totals[normalized_key] = parsed_total
                in_items_section = False
                multiline_table = False
                idx += 2
                continue

            total_match = _BILL_TOTAL_RE.match(line)
            if total_match and _is_amount_cell(total_match.group(2)):
                flush_unresolved_buffer()
                label_raw, amount_raw = total_match.group(1), total_match.group(2)
                normalized_key = _normalize_bill_total_key(label_raw)
                parsed_total = _parse_decimal_field(
                    amount_raw,
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                    section="Bill Totals",
                    field_label=normalized_key,
                )
                if normalized_key not in ctx.bill_totals:
                    ctx.bill_totals[normalized_key] = parsed_total
                in_items_section = False
                multiline_table = False
                idx += 1
                continue

            if in_items_section and _BILL_SECTION_STOP_RE.match(line):
                flush_unresolved_buffer()
                in_items_section = False
                multiline_table = False
                idx += 1
                continue

            if _BILL_IGNORE_LINE_RE.match(line):
                idx += 1
                continue

            columns = _split_bill_columns(line)
            if len(columns) >= 2 and (in_items_section or bool(_BILL_ROW_MARKER_RE.search(line))):
                item = _parse_bill_columns(columns, ctx=ctx, page=page, raw_line=line)
                if item is not None:
                    flush_unresolved_buffer()
                    ctx.bill_line_items.append(item)
                    idx += 1
                    continue

            if in_items_section and multiline_table:
                row_buffer.append(line)
                item = _build_multiline_bill_item(
                    row_buffer,
                    has_qty_rate_columns=has_qty_rate_columns,
                    ctx=ctx,
                    page=page,
                )
                if item is not None:
                    ctx.bill_line_items.append(item)
                    row_buffer.clear()
                idx += 1
                continue

            looks_like_bill_row = in_items_section or bool(_BILL_ROW_MARKER_RE.search(line))
            if not looks_like_bill_row:
                idx += 1
                continue

            item = _parse_bill_columns(columns, ctx=ctx, page=page, raw_line=line)
            if item is not None:
                ctx.bill_line_items.append(item)
            else:
                ctx.unresolved_items.append(
                    f"Page {page.page_number}: unparseable hospital bill row preserved verbatim: {line}"
                )
            idx += 1

        flush_unresolved_buffer()


def _parse_bill_columns(
    columns: list[str],
    *,
    ctx: _DocumentContext,
    page: NormalizedPageInput,
    raw_line: str,
) -> BillLineItem | None:
    if len(columns) == 1:
        dash_match = re.match(
            r"^(.+?)\s*[-:]\s*((?:INR|RS\.?|USD|\$|₹)?\s*[\d,]+(?:\.\d+)?)$",
            columns[0],
            re.IGNORECASE,
        )
        if not dash_match:
            return None
        columns = [dash_match.group(1).strip(), dash_match.group(2).strip()]

    # Strip leading serial column such as "1" or "1." when at least 3 columns exist
    if len(columns) >= 3 and re.match(r"^\d+\.?$", columns[0]):
        columns = columns[1:]

    evidence = ctx.make_evidence(page, raw_line, section="Hospital Bill Line Items")
    provenance = ctx.make_provenance(page)
    quality_note = ctx.quality_note(page)

    if len(columns) == 2:
        desc_raw, amount_raw = columns
        if not desc_raw:
            return None
        amount_field = _parse_decimal_field(
            amount_raw,
            ctx=ctx,
            page=page,
            raw_line=raw_line,
            section="Hospital Bill Line Items",
            field_label="line_item.amount",
        )
        if amount_field.status != "extracted":
            return None
        return BillLineItem(
            description=_make_text_field(
                desc_raw,
                ctx=ctx,
                page=page,
                raw_line=raw_line,
                section="Hospital Bill Line Items",
            ),
            quantity=_missing_field("Quantity was not specified for this bill line item."),
            unit_price=_missing_field("Unit price was not specified for this bill line item."),
            amount=amount_field,
            raw_line=raw_line,
            evidence=evidence,
            provenance=provenance,
            uncertainty_note=quality_note,
        )

    if len(columns) == 4:
        desc_raw, qty_raw, unit_raw, amount_raw = columns
        if not desc_raw:
            return None
        qty_field = _parse_quantity_field(
            qty_raw,
            ctx=ctx,
            page=page,
            raw_line=raw_line,
        )
        unit_field = _parse_decimal_field(
            unit_raw,
            ctx=ctx,
            page=page,
            raw_line=raw_line,
            section="Hospital Bill Line Items",
            field_label="line_item.unit_price",
        )
        amount_field = _parse_decimal_field(
            amount_raw,
            ctx=ctx,
            page=page,
            raw_line=raw_line,
            section="Hospital Bill Line Items",
            field_label="line_item.amount",
        )
        if amount_field.status != "extracted":
            return None
        return BillLineItem(
            description=_make_text_field(
                desc_raw,
                ctx=ctx,
                page=page,
                raw_line=raw_line,
                section="Hospital Bill Line Items",
            ),
            quantity=qty_field,
            unit_price=unit_field,
            amount=amount_field,
            raw_line=raw_line,
            evidence=evidence,
            provenance=provenance,
            uncertainty_note=quality_note,
        )

    return None


def _parse_medication_line(
    raw_med: str,
    *,
    ctx: _DocumentContext,
    page: NormalizedPageInput,
    raw_line: str,
) -> MedicationEntry | None:
    cleaned = re.sub(r"^\d+[.)]\s*|^[-*]\s*", "", raw_med).strip()
    if not cleaned:
        return None

    evidence = ctx.make_evidence(page, raw_line, section="Medications")
    provenance = ctx.make_provenance(page)
    quality_note = ctx.quality_note(page)

    dosage_match = _DOSAGE_RE.search(cleaned)
    freq_match = _FREQUENCY_RE.search(cleaned)
    dur_match = _DURATION_RE.search(cleaned)

    dosage_field = (
        _make_text_field(
            dosage_match.group(1),
            ctx=ctx,
            page=page,
            raw_line=raw_line,
            section="Medications",
        )
        if dosage_match
        else _missing_field("Medication dosage was not explicitly stated.")
    )
    freq_field = (
        _make_text_field(
            freq_match.group(1),
            ctx=ctx,
            page=page,
            raw_line=raw_line,
            section="Medications",
        )
        if freq_match
        else _missing_field("Medication frequency was not explicitly stated.")
    )
    dur_field = (
        _make_text_field(
            dur_match.group(1),
            ctx=ctx,
            page=page,
            raw_line=raw_line,
            section="Medications",
        )
        if dur_match
        else _missing_field("Medication duration was not explicitly stated.")
    )

    name_part = cleaned.split("|", 1)[0].strip()
    for match in (dosage_match, freq_match, dur_match):
        if match:
            name_part = name_part.replace(match.group(0), " ")
    name_clean = re.sub(r"\s{2,}", " ", name_part).strip(" ,;-|")
    if not name_clean:
        ctx.unresolved_items.append(
            f"Page {page.page_number}: medication line lacked an identifiable name: {raw_line}"
        )
        return None

    return MedicationEntry(
        name=_make_text_field(
            name_clean,
            ctx=ctx,
            page=page,
            raw_line=raw_line,
            section="Medications",
        ),
        dosage=dosage_field,
        frequency=freq_field,
        duration=dur_field,
        raw_line=raw_line,
        evidence=evidence,
        provenance=provenance,
        uncertainty_note=quality_note,
    )


def _add_diagnosis_entry(
    raw_diag: str,
    *,
    ctx: _DocumentContext,
    page: NormalizedPageInput,
    raw_line: str,
    is_primary: bool | None,
    section: str,
) -> None:
    cleaned = re.sub(r"^\d+[.)]\s*|^[-*]\s*", "", raw_diag).strip()
    if not cleaned:
        return

    icd_match = _ICD_RE.search(cleaned)
    icd_field = (
        _make_text_field(
            icd_match.group(1).upper(),
            ctx=ctx,
            page=page,
            raw_line=raw_line,
            section=section,
        )
        if icd_match
        else _missing_field("ICD code was not stated for diagnosis.")
    )
    diag_text = _ICD_RE.sub("", cleaned).strip(" ()[]-,;") or cleaned

    ctx.diagnoses.append(
        DiagnosisEntry(
            name=_make_text_field(
                diag_text,
                ctx=ctx,
                page=page,
                raw_line=raw_line,
                section=section,
            ),
            icd_code=icd_field,
            is_primary=is_primary,
            raw_line=raw_line,
            evidence=ctx.make_evidence(page, raw_line, section=section),
            provenance=ctx.make_provenance(page),
            uncertainty_note=ctx.quality_note(page),
        )
    )


def _parse_clinical_sections(ctx: _DocumentContext, *, default_section: str) -> None:
    _extract_common_hospital_and_dates(ctx)

    for page in ctx.pages:
        active_section: str | None = None
        for raw_line in page.text.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            if (
                _HOSPITAL_NAME_RE.match(line)
                or _HOSPITAL_ADDR_RE.match(line)
                or _HOSPITAL_REG_RE.match(line)
                or _ADMISSION_DATE_RE.match(line)
                or _DISCHARGE_DATE_RE.match(line)
                or _DOCTOR_LABELED_RE.match(line)
                or _DOCTOR_PREFIX_RE.match(line)
                or _DOCTOR_SPECIALTY_RE.match(line)
                or _DOCTOR_REG_RE.match(line)
            ):
                active_section = None
                continue

            if re.match(r"^(?:diagnos(?:is|es)|final\s+diagnos(?:is|es))\s*[:\-]?$", line, re.IGNORECASE):
                active_section = "diagnoses"
                continue
            if re.match(r"^(?:discharge\s+medications?|medications?|rx)\s*[:\-]?$", line, re.IGNORECASE):
                active_section = "medications"
                continue
            if re.match(r"^(?:impression|findings|clinical\s+summary)\s*[:\-]?$", line, re.IGNORECASE):
                active_section = "impressions"
                continue

            diag_match = _DIAGNOSIS_LABELED_RE.match(line)
            if diag_match:
                qualifier = (diag_match.group(1) or "").strip().lower()
                is_primary: bool | None = (
                    True
                    if qualifier in {"primary", "final"}
                    else False
                    if qualifier == "secondary"
                    else None
                )
                _add_diagnosis_entry(
                    diag_match.group(2),
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                    is_primary=is_primary,
                    section=default_section,
                )
                active_section = None
                continue

            imp_match = _IMPRESSION_LABELED_RE.match(line)
            if imp_match:
                _add_diagnosis_entry(
                    imp_match.group(1),
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                    is_primary=None,
                    section=default_section,
                )
                active_section = None
                continue

            med_labeled = _MEDICATION_LABELED_RE.match(line)
            if med_labeled:
                entry = _parse_medication_line(
                    med_labeled.group(1),
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                )
                if entry is not None:
                    ctx.medications.append(entry)
                active_section = None
                continue

            med_prefixed = _MEDICATION_PREFIX_RE.match(line)
            if med_prefixed:
                entry = _parse_medication_line(
                    line,
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                )
                if entry is not None:
                    ctx.medications.append(entry)
                continue

            if active_section == "diagnoses":
                _add_diagnosis_entry(
                    line,
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                    is_primary=None,
                    section=default_section,
                )
            elif active_section == "medications":
                entry = _parse_medication_line(
                    line,
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                )
                if entry is not None:
                    ctx.medications.append(entry)
            elif active_section == "impressions":
                _add_diagnosis_entry(
                    line,
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                    is_primary=None,
                    section=default_section,
                )


def _parse_discharge_summary(ctx: _DocumentContext) -> None:
    _parse_clinical_sections(ctx, default_section="Discharge Summary")


def _parse_prescription(ctx: _DocumentContext) -> None:
    _parse_clinical_sections(ctx, default_section="Prescription")


def _parse_diagnostic_report(ctx: _DocumentContext) -> None:
    _parse_clinical_sections(ctx, default_section="Diagnostic Report")


def _classify_policy_clause(text: str) -> str:
    lowered = text.lower()
    for clause_type, keywords in _POLICY_CLAUSE_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return clause_type
    return "general_clause"


def _parse_policy_document(ctx: _DocumentContext) -> None:
    _extract_common_hospital_and_dates(ctx)

    for page in ctx.pages:
        current_section_title: ExtractedValue[str] = _missing_field(
            "Policy clause section heading was not explicitly labeled."
        )
        buffer: list[str] = []

        def flush_clause() -> None:
            if not buffer:
                return
            clause_text = "\n".join(buffer).strip()
            buffer.clear()
            if not clause_text:
                return
            clause_type = _classify_policy_clause(clause_text)
            if (
                clause_type == "general_clause"
                and current_section_title.status == "missing"
                and not _POLICY_NUMERIC_RE.search(clause_text)
            ):
                return
            numeric_raw = [
                match.group(0).strip()
                for match in _POLICY_NUMERIC_RE.finditer(clause_text)
            ]
            section_name = (
                current_section_title.value
                if current_section_title.value is not None
                else "Policy Clause"
            )
            ctx.policy_clauses.append(
                PolicyClauseEntry(
                    clause_type=clause_type,
                    section_title=current_section_title,
                    clause_text=clause_text,
                    numeric_values_raw=numeric_raw,
                    evidence=ctx.make_evidence(
                        page,
                        clause_text,
                        section=section_name,
                    ),
                    provenance=ctx.make_provenance(page),
                    uncertainty_note=ctx.quality_note(page),
                )
            )

        for raw_line in page.text.splitlines():
            line = raw_line.strip()
            if not line:
                flush_clause()
                continue

            if _POLICY_SECTION_RE.match(line):
                flush_clause()
                current_section_title = _make_text_field(
                    line,
                    ctx=ctx,
                    page=page,
                    raw_line=line,
                    section="Policy Section Heading",
                )
                continue

            buffer.append(raw_line)

        flush_clause()


def _parse_other(ctx: _DocumentContext) -> None:
    _parse_clinical_sections(ctx, default_section="Other Document")
    ctx.unresolved_items.append(
        "Document is categorized as 'other'; generic extraction ran without "
        "document-type-specific field assumptions."
    )


_TYPE_PARSERS: dict[DocumentType, Callable[[_DocumentContext], None]] = {
    DocumentType.HOSPITAL_BILL: _parse_hospital_bill,
    DocumentType.DISCHARGE_SUMMARY: _parse_discharge_summary,
    DocumentType.PRESCRIPTION: _parse_prescription,
    DocumentType.POLICY_DOCUMENT: _parse_policy_document,
    DocumentType.DIAGNOSTIC_REPORT: _parse_diagnostic_report,
    DocumentType.OTHER: _parse_other,
}


def _collect_missing_expected_fields(ctx: _DocumentContext) -> list[str]:
    checks: dict[str, bool] = {
        "hospital.name": ctx.hospital_name.status == "extracted",
        "doctors": len(ctx.doctors) > 0,
        "stay_dates.admission_date": ctx.admission_date.status == "extracted",
        "stay_dates.discharge_date": ctx.discharge_date.status == "extracted",
        "diagnoses": len(ctx.diagnoses) > 0,
        "medications": len(ctx.medications) > 0,
        "bill_line_items": len(ctx.bill_line_items) > 0,
        "bill_totals": any(
            field.status == "extracted" for field in ctx.bill_totals.values()
        ),
        "policy_clauses": len(ctx.policy_clauses) > 0,
    }
    expected = _EXPECTED_FIELDS_BY_TYPE[ctx.document_type]
    return [field_name for field_name in expected if not checks[field_name]]


def parse_document(
    *,
    document_id: UUID,
    file_name: str,
    document_type: DocumentType,
    pages: Sequence[NormalizedPageInput | ExtractedPdfPage | OcrPageResult],
    low_confidence_threshold: float = 0.65,
) -> ParsedDocumentResult:
    """Parse normalized extracted/OCR pages for a single document into ParsedDocumentResult.

    Args:
        document_id: Unique identifier of the registered document.
        file_name: Safe original filename used in EvidenceReference records.
        document_type: Shared DocumentType enum controlling parser dispatch and expectations.
        pages: Ordered sequence of 1-based normalized, PyMuPDF, or OCR page results.
        low_confidence_threshold: OCR confidence below this value emits an extraction-quality
            warning only; OCR confidence never proves clinical or factual validity.

    Returns:
        A single immutable ParsedDocumentResult containing field-level evidence,
        page-level provenance, missing expected fields, and unresolved items.

    Raises:
        TypeError: If arguments have invalid Python types.
        ValueError: If low_confidence_threshold is outside [0.0, 1.0].
        DocumentValidationError: If file_name is empty or page numbers are invalid/unordered.
    """
    if not isinstance(document_id, UUID):
        raise TypeError(
            f"document_id must be a UUID, got {type(document_id).__name__}."
        )
    if not isinstance(file_name, str):
        raise TypeError(
            f"file_name must be a str, got {type(file_name).__name__}."
        )
    cleaned_file_name = file_name.strip()
    if not cleaned_file_name:
        raise DocumentValidationError("file_name must not be empty.")
    if not isinstance(document_type, DocumentType):
        raise TypeError(
            f"document_type must be a DocumentType, got {type(document_type).__name__}."
        )
    if isinstance(low_confidence_threshold, bool) or not isinstance(
        low_confidence_threshold, (int, float)
    ):
        raise TypeError("low_confidence_threshold must be a numeric float.")
    threshold_value = float(low_confidence_threshold)
    if not math.isfinite(threshold_value):
        raise ValueError("low_confidence_threshold must be a finite number.")
    if threshold_value < 0.0 or threshold_value > 1.0:
        raise ValueError("low_confidence_threshold must be between 0.0 and 1.0.")

    normalized_pages = _normalize_pages(pages)
    page_summaries = [
        PageExtractionSummary(
            page_number=page.page_number,
            extraction_method=page.extraction_method,
            ocr_confidence=page.confidence,
            has_text=bool(page.text.strip()),
        )
        for page in normalized_pages
    ]
    pages_with_text = sum(1 for summary in page_summaries if summary.has_text)
    methods_used: list[ExtractionMethod] = []
    for page in normalized_pages:
        if page.extraction_method not in methods_used:
            methods_used.append(page.extraction_method)
    ocr_applied = "tesseract_ocr" in methods_used

    ctx = _DocumentContext(
        document_id=document_id,
        file_name=cleaned_file_name,
        document_type=document_type,
        pages=normalized_pages,
        low_confidence_threshold=float(low_confidence_threshold),
    )

    for page in normalized_pages:
        if page.extraction_method == "tesseract_ocr":
            if page.confidence is None:
                ctx.warnings.append(
                    f"Page {page.page_number} used Tesseract OCR without a confidence score "
                    "(extraction-quality indicator only)."
                )
            elif page.confidence < ctx.low_confidence_threshold:
                ctx.warnings.append(
                    f"Page {page.page_number} OCR quality is low "
                    f"({page.confidence:.2f} < {ctx.low_confidence_threshold:.2f}); "
                    "verify extracted text against source image."
                )

    if not normalized_pages or pages_with_text == 0:
        if not normalized_pages:
            ctx.parse_errors.append("Document contains no extracted pages.")
            ctx.unresolved_items.append(
                "Document could not be parsed because zero pages were provided."
            )
        else:
            ctx.parse_errors.append("All document pages have empty extracted text.")
            ctx.unresolved_items.append(
                "No readable text was extracted across any page of this document."
            )
        return _build_result(
            ctx,
            status="unreadable",
            pages_with_text=0,
            ocr_applied=ocr_applied if normalized_pages else False,
            methods_used=methods_used if normalized_pages else [],
            page_summaries=page_summaries,
        )

    try:
        _TYPE_PARSERS[document_type](ctx)
    except Exception as exc:
        ctx.parse_errors.append(f"Unexpected parser error: {exc}")
        ctx.unresolved_items.append(
            f"Parsing failed partially for '{cleaned_file_name}': {exc}"
        )

    missing_fields = _collect_missing_expected_fields(ctx)
    for field_name in missing_fields:
        ctx.warnings.append(
            f"Expected field '{field_name}' for {document_type.value} was not extracted."
        )

    deduped_warnings = _dedupe(ctx.warnings)
    deduped_errors = _dedupe(ctx.parse_errors)
    deduped_unresolved = _dedupe(ctx.unresolved_items)
    parse_status: DocumentParseStatus = (
        "parsed_with_warnings"
        if (deduped_warnings or deduped_errors or deduped_unresolved or missing_fields)
        else "parsed"
    )
    return _build_result(
        ctx,
        status=parse_status,
        pages_with_text=pages_with_text,
        ocr_applied=ocr_applied,
        methods_used=methods_used,
        page_summaries=page_summaries,
        missing_fields=missing_fields,
    )


def _build_result(
    ctx: _DocumentContext,
    *,
    status: DocumentParseStatus,
    pages_with_text: int,
    ocr_applied: bool,
    methods_used: list[ExtractionMethod],
    page_summaries: list[PageExtractionSummary],
    missing_fields: list[str] | None = None,
) -> ParsedDocumentResult:
    resolved_missing = (
        missing_fields
        if missing_fields is not None
        else _collect_missing_expected_fields(ctx)
    )
    return ParsedDocumentResult(
        document_id=ctx.document_id,
        file_name=ctx.file_name,
        document_type=ctx.document_type,
        status=status,
        page_count=len(ctx.pages),
        pages_with_text=pages_with_text,
        ocr_applied=ocr_applied,
        extraction_methods_used=methods_used,
        page_provenance=page_summaries,
        hospital=HospitalDetails(
            name=ctx.hospital_name,
            address=ctx.hospital_address,
            registration_id=ctx.hospital_reg_id,
        ),
        doctors=ctx.doctors,
        stay_dates=StayDates(
            admission_date=ctx.admission_date,
            discharge_date=ctx.discharge_date,
        ),
        diagnoses=ctx.diagnoses,
        medications=ctx.medications,
        bill_line_items=ctx.bill_line_items,
        bill_totals=ctx.bill_totals,
        policy_clauses=ctx.policy_clauses,
        missing_expected_fields=resolved_missing,
        warnings=_dedupe(ctx.warnings),
        parse_errors=_dedupe(ctx.parse_errors),
        unresolved_items=_dedupe(ctx.unresolved_items),
    )
