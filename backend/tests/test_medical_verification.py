
"""Tests for the Medical Verification agent."""

import unittest
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

from app.agents.medical_verification.runner import (
    create_medical_verification_runner,
)


def make_field(value, document_id, page=1):
    """Create a parser-style extracted field with evidence."""
    return {
        "value": value,
        "status": "extracted",
        "raw_text": str(value),
        "evidence": [
            {
                "document_id": str(document_id),
                "document_name": "test_document.pdf",
                "page_number": page,
                "section": "Test section",
                "quote": str(value),
                "bounding_box": None,
            }
        ],
    }


def make_entry(value, document_id, page=1):
    """Create a parser-style diagnosis or medication entry."""
    return {
        "name": make_field(value, document_id, page),
        "raw_line": str(value),
        "evidence": {
            "document_id": str(document_id),
            "document_name": "test_document.pdf",
            "page_number": page,
            "section": "Clinical section",
            "quote": str(value),
            "bounding_box": None,
        },
    }


def make_document(
    document_id,
    document_type,
    *,
    hospital=None,
    admission_date=None,
    discharge_date=None,
    diagnoses=None,
    medications=None,
    status="parsed",
):
    """Create a simplified Document Intelligence output."""
    return {
        "document_type": document_type,
        "file_name": f"{document_type}.pdf",
        "status": status,
        "hospital": (
            {"name": make_field(hospital, document_id)}
            if hospital is not None
            else {}
        ),
        "stay_dates": {
            "admission_date": (
                make_field(admission_date, document_id)
                if admission_date is not None
                else {"status": "missing", "value": None, "evidence": []}
            ),
            "discharge_date": (
                make_field(discharge_date, document_id)
                if discharge_date is not None
                else {"status": "missing", "value": None, "evidence": []}
            ),
        },
        "diagnoses": diagnoses or [],
        "medications": medications or [],
    }


def make_claim(
    hospital_name="City Hospital",
    admission_date=date(2026, 12, 1),
    discharge_date=date(2026, 12, 5),
):
    """Create the claim attributes used by Medical Verification."""
    return SimpleNamespace(
        hospital_name=hospital_name,
        admission_date=admission_date,
        discharge_date=discharge_date,
    )


class TestMedicalVerification(unittest.IsolatedAsyncioTestCase):

    async def test_hospital_name_mismatch_creates_finding(self):
        document_id = uuid4()

        extracted_documents = {
            str(document_id): make_document(
                document_id,
                "discharge_summary",
                hospital="Different Hospital",
                admission_date="2026-12-01",
                discharge_date="2026-12-05",
            )
        }

        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": extracted_documents,
            }
        )

        findings = result["medical_verification"]["findings"]

        self.assertTrue(
            any(
                finding["category"] == "hospital_name_mismatch"
                for finding in findings
            )
        )

    async def test_admission_date_mismatch_creates_finding(self):
        document_id = uuid4()

        extracted_documents = {
            str(document_id): make_document(
                document_id,
                "discharge_summary",
                hospital="City Hospital",
                admission_date="2026-12-02",
                discharge_date="2026-12-05",
            )
        }

        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": extracted_documents,
            }
        )

        findings = result["medical_verification"]["findings"]

        self.assertTrue(
            any(
                finding["category"] == "admission_date_mismatch"
                for finding in findings
            )
        )

    async def test_discharge_date_mismatch_creates_finding(self):
        document_id = uuid4()

        extracted_documents = {
            str(document_id): make_document(
                document_id,
                "discharge_summary",
                hospital="City Hospital",
                admission_date="2026-12-01",
                discharge_date="2026-12-06",
            )
        }

        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": extracted_documents,
            }
        )

        findings = result["medical_verification"]["findings"]

        self.assertTrue(
            any(
                finding["category"] == "discharge_date_mismatch"
                for finding in findings
            )
        )

    async def test_matching_hospital_and_dates_create_no_findings(self):
        document_id = uuid4()

        extracted_documents = {
            str(document_id): make_document(
                document_id,
                "discharge_summary",
                hospital="City Hospital",
                admission_date="2026-12-01",
                discharge_date="2026-12-05",
            )
        }

        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": extracted_documents,
            }
        )

        findings = result["medical_verification"]["findings"]

        self.assertFalse(
            any(
                finding["category"]
                in {
                    "hospital_name_mismatch",
                    "admission_date_mismatch",
                    "discharge_date_mismatch",
                }
                for finding in findings
            )
        )

    async def test_diagnosis_difference_creates_finding(self):
        diagnostic_id = uuid4()
        discharge_id = uuid4()

        extracted_documents = {
            str(diagnostic_id): make_document(
                diagnostic_id,
                "diagnostic_report",
                diagnoses=[
                    make_entry("Pneumonia", diagnostic_id)
                ],
            ),
            str(discharge_id): make_document(
                discharge_id,
                "discharge_summary",
                diagnoses=[
                    make_entry("Bronchitis", discharge_id)
                ],
            ),
        }

        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": extracted_documents,
            }
        )

        findings = result["medical_verification"]["findings"]

        diagnosis_findings = [
            finding
            for finding in findings
            if finding["category"]
            == "diagnosis_documentation_difference"
        ]

        self.assertEqual(len(diagnosis_findings), 2)

    async def test_medication_difference_creates_finding(self):
        prescription_id = uuid4()
        discharge_id = uuid4()

        extracted_documents = {
            str(prescription_id): make_document(
                prescription_id,
                "prescription",
                medications=[
                    make_entry("Paracetamol", prescription_id)
                ],
            ),
            str(discharge_id): make_document(
                discharge_id,
                "discharge_summary",
                medications=[
                    make_entry("Ibuprofen", discharge_id)
                ],
            ),
        }

        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": extracted_documents,
            }
        )

        findings = result["medical_verification"]["findings"]

        medication_findings = [
            finding
            for finding in findings
            if finding["category"]
            == "medication_documentation_difference"
        ]

        self.assertEqual(len(medication_findings), 2)

    async def test_missing_extracted_documents_returns_warning(self):
        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": {},
            }
        )

        verification = result["medical_verification"]

        self.assertEqual(
            verification["data"]["verification_status"],
            "completed_with_limitations",
        )
        self.assertTrue(result["warnings"])

    async def test_unreadable_document_is_not_reviewed(self):
        document_id = uuid4()

        extracted_documents = {
            str(document_id): make_document(
                document_id,
                "discharge_summary",
                status="unreadable",
            )
        }

        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": extracted_documents,
            }
        )

        verification = result["medical_verification"]

        self.assertEqual(
            verification["data"]["documents_reviewed"],
            0,
        )
        self.assertTrue(result["warnings"])

    async def test_findings_preserve_document_and_page_evidence(self):
        document_id = uuid4()

        extracted_documents = {
            str(document_id): make_document(
                document_id,
                "discharge_summary",
                hospital="Different Hospital",
            )
        }

        runner = create_medical_verification_runner()

        result = await runner(
            {
                "claim": make_claim(),
                "extracted_documents": extracted_documents,
            }
        )

        findings = result["medical_verification"]["findings"]

        hospital_finding = next(
            finding
            for finding in findings
            if finding["category"] == "hospital_name_mismatch"
        )

        evidence = hospital_finding["supporting_evidence"]

        self.assertTrue(evidence)
        self.assertEqual(
            evidence[0]["document_id"],
            str(document_id),
        )
        self.assertEqual(evidence[0]["page_number"], 1)
        self.assertEqual(
            hospital_finding["source_document_id"],
            str(document_id),
        )


if __name__ == "__main__":
    unittest.main()
