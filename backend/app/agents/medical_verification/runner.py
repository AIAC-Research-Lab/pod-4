
from __future__ import annotations

import re
from datetime import date
from typing import Any
from uuid import UUID

from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    EvidenceReference,
    Finding,
    FindingSeverity,
)
from app.schemas.state import ClaimState


def _normalized_text(value: Any) -> str:
    """Normalize text for case-insensitive comparisons."""
    if value is None:
        return ""

    return re.sub(r"\s+", " ", str(value)).strip().casefold()


def _extracted_value(value: Any) -> Any:
    """
    Return a field's value only when the parser marked it as extracted.

    Missing and ambiguous values must not be treated as verified facts.
    """
    if not isinstance(value, dict):
        return None

    if value.get("status") != "extracted":
        return None

    return value.get("value")


def _evidence_from_value(
    value: Any,
    document_id: str,
    document_name: str,
) -> list[EvidenceReference]:
    """Convert parser evidence dictionaries into shared evidence models."""
    if not isinstance(value, dict):
        return []

    raw_evidence = value.get("evidence", [])

    if not isinstance(raw_evidence, list):
        return []

    evidence_items: list[EvidenceReference] = []

    for item in raw_evidence:
        if not isinstance(item, dict):
            continue

        raw_document_id = item.get("document_id") or document_id

        try:
            parsed_document_id = (
                UUID(str(raw_document_id))
                if raw_document_id
                else None
            )
        except (ValueError, TypeError, AttributeError):
            parsed_document_id = None

        page_number = item.get("page_number")

        if not isinstance(page_number, int) or page_number < 1:
            page_number = None

        evidence_items.append(
            EvidenceReference(
                document_id=parsed_document_id,
                document_name=(
                    item.get("document_name")
                    or document_name
                ),
                page_number=page_number,
                section=item.get("section"),
                quote=str(item.get("quote") or ""),
                bounding_box=item.get("bounding_box"),
            )
        )

    return evidence_items


def _create_finding(
    *,
    category: str,
    description: str,
    severity: FindingSeverity,
    document_id: str,
    document_name: str,
    evidence: list[EvidenceReference],
    uncertainty_note: str | None = None,
) -> Finding | None:
    """Create a finding with traceable supporting evidence."""
    if not evidence and not uncertainty_note:
        return None

    try:
        parsed_document_id = UUID(str(document_id))
    except (ValueError, TypeError, AttributeError):
        parsed_document_id = None

    return Finding(
        agent_name=AgentName.MEDICAL_VERIFICATION,
        category=category,
        description=description,
        severity=severity,
        supporting_evidence=evidence,
        source_document=document_name,
        source_document_id=parsed_document_id,
        page_reference=(
            evidence[0].page_number if evidence else None
        ),
        uncertainty_note=uncertainty_note,
    )


def _parse_date(value: Any) -> date | None:
    """Parse an ISO-formatted date without guessing ambiguous formats."""
    if isinstance(value, date):
        return value

    if not isinstance(value, str):
        return None

    cleaned = value.strip()

    if not cleaned:
        return None

    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None


def _verify_hospital_and_dates(
    claim: Any,
    extracted_documents: dict[str, Any],
) -> tuple[list[Finding], list[dict[str, Any]], list[str]]:
    """Compare hospital names and stay dates against claim information."""
    findings: list[Finding] = []
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    claim_hospital = _normalized_text(
        getattr(claim, "hospital_name", None)
    )

    claim_admission_date = getattr(
        claim, "admission_date", None
    )

    claim_discharge_date = getattr(
        claim, "discharge_date", None
    )

    for document_id, document_data in extracted_documents.items():
        if not isinstance(document_data, dict):
            continue

        document_type = document_data.get("document_type")
        document_name = (
            document_data.get("file_name")
            or str(document_id)
        )

        if document_data.get("status") not in {
            "parsed",
            "parsed_with_warnings",
        }:
            continue

        hospital_field = document_data.get("hospital")
        hospital_name = (
            _extracted_value(hospital_field.get("name"))
            if isinstance(hospital_field, dict)
            else None
        )

        if hospital_name:
            checks.append(
                {
                    "check": "hospital_name",
                    "document": document_name,
                    "status": (
                        "compared"
                        if claim_hospital
                        else "insufficient_evidence"
                    ),
                }
            )

            extracted_hospital = _normalized_text(hospital_name)

            if claim_hospital and extracted_hospital != claim_hospital:
                evidence = _evidence_from_value(
                    hospital_field.get("name"),
                    document_id,
                    document_name,
                )

                finding = _create_finding(
                    category="hospital_name_mismatch",
                    description=(
                        f"The hospital name extracted from "
                        f"{document_name} does not match the "
                        f"hospital recorded in the claim."
                    ),
                    severity=FindingSeverity.MEDIUM,
                    document_id=document_id,
                    document_name=document_name,
                    evidence=evidence,
                )

                if finding:
                    findings.append(finding)

        else:
            checks.append(
                {
                    "check": "hospital_name",
                    "document": document_name,
                    "status": "insufficient_evidence",
                }
            )

        if document_type != "discharge_summary":
            continue

        stay_dates = document_data.get("stay_dates")

        if not isinstance(stay_dates, dict):
            stay_dates = {}

        extracted_admission = _extracted_value(
            stay_dates.get("admission_date")
        )

        extracted_discharge = _extracted_value(
            stay_dates.get("discharge_date")
        )

        date_comparisons = [
            (
                "admission_date",
                extracted_admission,
                claim_admission_date,
                stay_dates.get("admission_date"),
            ),
            (
                "discharge_date",
                extracted_discharge,
                claim_discharge_date,
                stay_dates.get("discharge_date"),
            ),
        ]

        for field_name, extracted_date, claim_date, raw_field in date_comparisons:
            parsed_extracted_date = _parse_date(extracted_date)
            parsed_claim_date = _parse_date(claim_date)

            if parsed_extracted_date is None or parsed_claim_date is None:
                checks.append(
                    {
                        "check": field_name,
                        "document": document_name,
                        "status": "insufficient_evidence",
                    }
                )

                warnings.append(
                    f"Could not reliably compare {field_name} "
                    f"for {document_name}."
                )
                continue

            checks.append(
                {
                    "check": field_name,
                    "document": document_name,
                    "status": (
                        "matched"
                        if parsed_extracted_date == parsed_claim_date
                        else "mismatch"
                    ),
                }
            )

            if parsed_extracted_date != parsed_claim_date:
                evidence = _evidence_from_value(
                    raw_field,
                    document_id,
                    document_name,
                )

                finding = _create_finding(
                    category=f"{field_name}_mismatch",
                    description=(
                        f"The {field_name.replace('_', ' ')} "
                        f"recorded in {document_name} differs "
                        f"from the date recorded in the claim."
                    ),
                    severity=FindingSeverity.MEDIUM,
                    document_id=document_id,
                    document_name=document_name,
                    evidence=evidence,
                )

                if finding:
                    findings.append(finding)

    return findings, checks, warnings


def _entry_text(entry: Any, possible_fields: tuple[str, ...]) -> str:
    """Extract a normalized text value from a parsed list entry."""
    if not isinstance(entry, dict):
        return ""

    for field_name in possible_fields:
        value = _extracted_value(entry.get(field_name))

        if value:
            return str(value)

    return ""



def _entry_evidence(
    entry: Any,
    document_id: str,
    document_name: str,
) -> list[EvidenceReference]:
    """Convert the entry's direct parser evidence into a shared evidence model."""
    if not isinstance(entry, dict):
        return []

    raw_evidence = entry.get("evidence")

    if not isinstance(raw_evidence, dict):
        return []

    raw_document_id = raw_evidence.get("document_id") or document_id

    try:
        parsed_document_id = (
            UUID(str(raw_document_id))
            if raw_document_id
            else None
        )
    except (ValueError, TypeError, AttributeError):
        parsed_document_id = None

    page_number = raw_evidence.get("page_number")

    if not isinstance(page_number, int) or page_number < 1:
        page_number = None

    evidence = EvidenceReference(
        document_id=parsed_document_id,
        document_name=(
            raw_evidence.get("document_name")
            or document_name
        ),
        page_number=page_number,
        section=raw_evidence.get("section"),
        quote=str(raw_evidence.get("quote") or ""),
        bounding_box=raw_evidence.get("bounding_box"),
    )

    return [evidence]


def _verify_clinical_documentation(
    extracted_documents: dict[str, Any],
) -> tuple[list[Finding], list[dict[str, Any]], list[str]]:
    """
    Compare diagnoses and medications documented across clinical records.

    This checks documentation consistency only. It does not determine
    whether a diagnosis or medication is medically appropriate.
    """
    findings: list[Finding] = []
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    discharge_diagnoses: list[tuple[str, str, str, Any]] = []
    diagnostic_diagnoses: list[tuple[str, str, str, Any]] = []

    discharge_medications: list[tuple[str, str, str, Any]] = []
    prescription_medications: list[tuple[str, str, str, Any]] = []

    for document_id, document_data in extracted_documents.items():
        if not isinstance(document_data, dict):
            continue

        if document_data.get("status") not in {
            "parsed",
            "parsed_with_warnings",
        }:
            continue

        document_type = document_data.get("document_type")
        document_name = (
            document_data.get("file_name")
            or str(document_id)
        )

        if document_type == "discharge_summary":
            diagnosis_entries = document_data.get("diagnoses", [])

            if isinstance(diagnosis_entries, list):
                for entry in diagnosis_entries:
                    name = _entry_text(
                        entry,
                        ("diagnosis_name", "name", "diagnosis"),
                    )

                    if name:
                        discharge_diagnoses.append(
                            (name, document_id, document_name, entry)
                        )

            medication_entries = document_data.get("medications", [])

            if isinstance(medication_entries, list):
                for entry in medication_entries:
                    name = _entry_text(
                        entry,
                        ("medication_name", "name", "medicine_name"),
                    )

                    if name:
                        discharge_medications.append(
                            (name, document_id, document_name, entry)
                        )

        elif document_type == "diagnostic_report":
            diagnosis_entries = document_data.get("diagnoses", [])

            if isinstance(diagnosis_entries, list):
                for entry in diagnosis_entries:
                    name = _entry_text(
                        entry,
                        ("diagnosis_name", "name", "diagnosis"),
                    )

                    if name:
                        diagnostic_diagnoses.append(
                            (name, document_id, document_name, entry)
                        )

        elif document_type == "prescription":
            medication_entries = document_data.get("medications", [])

            if isinstance(medication_entries, list):
                for entry in medication_entries:
                    name = _entry_text(
                        entry,
                        ("medication_name", "name", "medicine_name"),
                    )

                    if name:
                        prescription_medications.append(
                            (name, document_id, document_name, entry)
                        )

    # Compare diagnoses in diagnostic reports and discharge summaries.
    if diagnostic_diagnoses and discharge_diagnoses:
        discharge_names = {
            _normalized_text(item[0])
            for item in discharge_diagnoses
        }

        diagnostic_names = {
            _normalized_text(item[0])
            for item in diagnostic_diagnoses
        }

        checks.append(
            {
                "check": "diagnosis_consistency",
                "status": (
                    "matched"
                    if diagnostic_names == discharge_names
                    else "documentation_difference"
                ),
            }
        )

        for name, document_id, document_name, entry in diagnostic_diagnoses:
            if _normalized_text(name) not in discharge_names:
                evidence = _entry_evidence(
                    entry,
                    document_id,
                    document_name,
                )

                finding = _create_finding(
                    category="diagnosis_documentation_difference",
                    description=(
                        f"Diagnosis '{name}' appears in "
                        f"{document_name}, but was not found among "
                        f"the reliably extracted diagnoses in the "
                        f"available discharge summary."
                    ),
                    severity=FindingSeverity.LOW,
                    document_id=document_id,
                    document_name=document_name,
                    evidence=evidence,
                    uncertainty_note=(
                        "This is a difference in extracted documentation, "
                        "not confirmation that the diagnosis is incorrect "
                        "or clinically inconsistent."
                    ),
                )

                if finding:
                    findings.append(finding)

        for name, document_id, document_name, entry in discharge_diagnoses:
            if _normalized_text(name) not in diagnostic_names:
                evidence = _entry_evidence(
                    entry,
                    document_id,
                    document_name,
                )

                finding = _create_finding(
                    category="diagnosis_documentation_difference",
                    description=(
                        f"Diagnosis '{name}' appears in "
                        f"{document_name}, but was not found among "
                        f"the reliably extracted diagnoses in the "
                        f"available diagnostic report."
                    ),
                    severity=FindingSeverity.LOW,
                    document_id=document_id,
                    document_name=document_name,
                    evidence=evidence,
                    uncertainty_note=(
                        "This is a difference in extracted documentation, "
                        "not confirmation that the diagnosis is incorrect "
                        "or clinically inconsistent."
                    ),
                )

                if finding:
                    findings.append(finding)

    else:
        if discharge_diagnoses:
            diag_names = ", ".join(item[0] for item in discharge_diagnoses)
            diag_evidence = _entry_evidence(
                discharge_diagnoses[0][3],
                discharge_diagnoses[0][1],
                discharge_diagnoses[0][2],
            )
            checks.append(
                {
                    "check": "discharge_diagnosis_extracted",
                    "status": "extracted",
                    "diagnoses": [item[0] for item in discharge_diagnoses],
                }
            )
            finding = _create_finding(
                category="discharge_diagnosis_documented",
                description=(
                    f"Extracted diagnosis from {discharge_diagnoses[0][2]}: {diag_names}. "
                    "Cross-document diagnosis consistency could not be checked because no "
                    "diagnostic report with extracted diagnoses was available."
                ),
                severity=FindingSeverity.INFO,
                document_id=discharge_diagnoses[0][1],
                document_name=discharge_diagnoses[0][2],
                evidence=diag_evidence,
                uncertainty_note=(
                    "Cross-document comparison requires a diagnostic report; this finding "
                    "records only what was extracted from the discharge summary."
                ),
            )
            if finding:
                findings.append(finding)
            warnings.append(
                f"Diagnosis extracted from discharge summary ({diag_names}), but "
                "cross-document diagnosis consistency could not be checked because "
                "no diagnostic report was uploaded."
            )
        else:
            warnings.append(
                "Diagnosis consistency could not be checked because "
                "both a diagnostic report and discharge summary with "
                "reliably extracted diagnoses were not available."
            )

        checks.append(
            {
                "check": "diagnosis_consistency",
                "status": "insufficient_evidence",
            }
        )

    # Compare medications in prescriptions and discharge summaries.
    if prescription_medications and discharge_medications:
        discharge_names = {
            _normalized_text(item[0])
            for item in discharge_medications
        }

        prescription_names = {
            _normalized_text(item[0])
            for item in prescription_medications
        }

        checks.append(
            {
                "check": "medication_consistency",
                "status": (
                    "matched"
                    if prescription_names == discharge_names
                    else "documentation_difference"
                ),
            }
        )

        for name, document_id, document_name, entry in prescription_medications:
            if _normalized_text(name) not in discharge_names:
                evidence = _entry_evidence(
                    entry,
                    document_id,
                    document_name,
                )

                finding = _create_finding(
                    category="medication_documentation_difference",
                    description=(
                        f"Medication '{name}' appears in "
                        f"{document_name}, but was not found among "
                        f"the reliably extracted medications in the "
                        f"available discharge summary."
                    ),
                    severity=FindingSeverity.LOW,
                    document_id=document_id,
                    document_name=document_name,
                    evidence=evidence,
                    uncertainty_note=(
                        "This is a difference in extracted documentation, "
                        "not confirmation that the medication is "
                        "inappropriate or was not administered."
                    ),
                )

                if finding:
                    findings.append(finding)

        for name, document_id, document_name, entry in discharge_medications:
            if _normalized_text(name) not in prescription_names:
                evidence = _entry_evidence(
                    entry,
                    document_id,
                    document_name,
                )

                finding = _create_finding(
                    category="medication_documentation_difference",
                    description=(
                        f"Medication '{name}' appears in "
                        f"{document_name}, but was not found among "
                        f"the reliably extracted medications in the "
                        f"available prescription."
                    ),
                    severity=FindingSeverity.LOW,
                    document_id=document_id,
                    document_name=document_name,
                    evidence=evidence,
                    uncertainty_note=(
                        "This is a difference in extracted documentation, "
                        "not confirmation that the medication is "
                        "inappropriate or was not administered."
                    ),
                )

                if finding:
                    findings.append(finding)

    else:
        if discharge_medications:
            med_names = ", ".join(item[0] for item in discharge_medications)
            med_evidence: list[EvidenceReference] = []
            for item in discharge_medications:
                med_evidence.extend(_entry_evidence(item[3], item[1], item[2]))
            checks.append(
                {
                    "check": "discharge_medications_extracted",
                    "status": "extracted",
                    "medications": [item[0] for item in discharge_medications],
                }
            )
            finding = _create_finding(
                category="discharge_medications_documented",
                description=(
                    f"Extracted {len(discharge_medications)} medication(s) from "
                    f"{discharge_medications[0][2]}: {med_names}. "
                    "Cross-document medication consistency could not be checked because no "
                    "prescription document was available."
                ),
                severity=FindingSeverity.INFO,
                document_id=discharge_medications[0][1],
                document_name=discharge_medications[0][2],
                evidence=med_evidence,
                uncertainty_note=(
                    "Cross-document comparison requires a prescription document; this finding "
                    "records only what was extracted from the discharge summary."
                ),
            )
            if finding:
                findings.append(finding)
            warnings.append(
                f"Medications extracted from discharge summary ({med_names}), but "
                "cross-document medication consistency could not be checked because "
                "no prescription document was uploaded."
            )
        else:
            warnings.append(
                "Medication consistency could not be checked because "
                "both a prescription and discharge summary with "
                "reliably extracted medications were not available."
            )

        checks.append(
            {
                "check": "medication_consistency",
                "status": "insufficient_evidence",
            }
        )

    return findings, checks, warnings


async def run(state: ClaimState) -> dict[str, Any]:
    """Execute the Medical Verification agent."""
    claim = state.get("claim")
    extracted_documents = state.get("extracted_documents", {})

    if not isinstance(extracted_documents, dict):
        extracted_documents = {}

    findings: list[Finding] = []
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    reviewed_documents = [
        document_data
        for document_data in extracted_documents.values()
        if isinstance(document_data, dict)
        and document_data.get("status")
        in {"parsed", "parsed_with_warnings"}
    ]

    if claim is None:
        warnings.append(
            "Claim information was unavailable. "
            "Medical verification could not compare document details "
            "against the claim."
        )
    else:
        hospital_findings, hospital_checks, hospital_warnings = (
            _verify_hospital_and_dates(
                claim,
                extracted_documents,
            )
        )

        clinical_findings, clinical_checks, clinical_warnings = (
            _verify_clinical_documentation(
                extracted_documents
            )
        )

        findings.extend(hospital_findings)
        findings.extend(clinical_findings)

        checks.extend(hospital_checks)
        checks.extend(clinical_checks)

        warnings.extend(hospital_warnings)
        warnings.extend(clinical_warnings)

    if not reviewed_documents:
        warnings.append(
            "No successfully parsed documents were available "
            "for medical verification."
        )

    verification_status = (
        "completed_with_findings"
        if findings
        else (
            "completed_with_limitations"
            if warnings
            else "completed"
        )
    )

    if findings or warnings:
        execution_status = AgentExecutionStatus.COMPLETED_WITH_WARNINGS
    else:
        execution_status = AgentExecutionStatus.COMPLETED

    result = AgentResult(
        agent_name=AgentName.MEDICAL_VERIFICATION,
        status=execution_status,
        summary=(
            f"Medical verification reviewed {len(reviewed_documents)} "
            f"parsed document(s), performed {len(checks)} check(s), "
            f"and identified {len(findings)} documentation finding(s)."
        ),
        findings=findings,
        data={
            "verification_status": verification_status,
            "documents_received": len(extracted_documents),
            "documents_reviewed": len(reviewed_documents),
            "checks_performed": len(checks),
            "findings_count": len(findings),
            "checks": checks,
            "limitations": warnings,
        },
        confidence=None,
        warnings=warnings,
        errors=[],
    )

    return {
        "medical_verification": result.model_dump(mode="json"),
        "agent_statuses": {
            AgentName.MEDICAL_VERIFICATION.value: (
                result.model_dump(mode="json")
            )
        },
        "warnings": warnings,
        "errors": [],
    }


def create_medical_verification_runner():
    """Return the Medical Verification runner."""
    return run
