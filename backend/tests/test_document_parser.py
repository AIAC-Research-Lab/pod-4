
"""Unit tests for deterministic Document Intelligence parsing."""

from datetime import date
from decimal import Decimal
import math
import unittest
from uuid import uuid4
from app.core.exceptions import DocumentValidationError

from pydantic import ValidationError

from app.agents.document_intelligence.parser import (
    NormalizedPageInput,
    parse_document,
)
from app.schemas.enums import DocumentType


def make_page(
    page_number: int,
    text: str,
    method: str = "pymupdf",
    confidence: float | None = None,
) -> NormalizedPageInput:
    return NormalizedPageInput(
        page_number=page_number,
        text=text,
        extraction_method=method,
        confidence=confidence,
    )


def parse_sample(
    document_type: DocumentType,
    pages: list[NormalizedPageInput],
):
    return parse_document(
        document_id=uuid4(),
        file_name="synthetic_sample.pdf",
        document_type=document_type,
        pages=pages,
    )


class TestDocumentParser(unittest.TestCase):

    def test_extracts_hospital_name_and_preserves_page_evidence(self):
        result = parse_sample(
            DocumentType.HOSPITAL_BILL,
            [
                make_page(
                    1,
                    "Hospital: Sunrise Medical Centre\n"
                    "Description | Qty | Rate | Amount\n"
                    "Room Charges | 2 | 1500 | 3000\n"
                    "Grand Total: INR 3000",
                )
            ],
        )

        self.assertEqual(result.hospital.name.status, "extracted")
        self.assertEqual(
            result.hospital.name.value,
            "Sunrise Medical Centre",
        )
        self.assertEqual(
            result.hospital.name.evidence[0].page_number,
            1,
        )

    def test_extracts_admission_and_discharge_dates(self):
        result = parse_sample(
            DocumentType.DISCHARGE_SUMMARY,
            [
                make_page(
                    1,
                    "Hospital: Sunrise Medical Centre\n"
                    "Admission Date: 2026-08-10\n"
                    "Discharge Date: 2026-08-14\n"
                    "Diagnosis: Acute gastritis",
                )
            ],
        )

        self.assertEqual(
            result.stay_dates.admission_date.value,
            date(2026, 8, 10),
        )
        self.assertEqual(
            result.stay_dates.discharge_date.value,
            date(2026, 8, 14),
        )

    def test_ambiguous_numeric_date_is_not_guessed(self):
        result = parse_sample(
            DocumentType.DISCHARGE_SUMMARY,
            [
                make_page(
                    1,
                    "Admission Date: 03/04/2026",
                )
            ],
        )

        self.assertEqual(
            result.stay_dates.admission_date.status,
            "ambiguous",
        )
        self.assertIsNone(
            result.stay_dates.admission_date.value,
        )

    def test_invalid_calendar_date_is_not_extracted(self):
        result = parse_sample(
            DocumentType.DISCHARGE_SUMMARY,
            [
                make_page(
                    1,
                    "Admission Date: 2026-02-30",
                )
            ],
        )

        self.assertNotEqual(
            result.stay_dates.admission_date.status,
            "extracted",
        )

    def test_doctor_details_do_not_cross_page_boundaries(self):
        result = parse_sample(
            DocumentType.DISCHARGE_SUMMARY,
            [
                make_page(
                    1,
                    "Doctor: Dr. Asha Rao",
                ),
                make_page(
                    2,
                    "Specialty: Cardiology\n"
                    "Doctor Registration No: KMC12345",
                ),
            ],
        )

        self.assertEqual(len(result.doctors), 1)
        self.assertEqual(
            result.doctors[0].specialty.status,
            "missing",
        )
        self.assertEqual(
            result.doctors[0].registration_number.status,
            "missing",
        )

    def test_policy_clause_preserves_internal_line_breaks(self):
        result = parse_sample(
            DocumentType.POLICY_DOCUMENT,
            [
                make_page(
                    1,
                    "Section 4: Room Rent Limit\n"
                    "Room rent is limited to INR 5000 per day.\n"
                    "Additional room charges are not payable.",
                )
            ],
        )

        self.assertGreaterEqual(len(result.policy_clauses), 1)

        clause = result.policy_clauses[0].clause_text
        self.assertIn("Room rent is limited", clause)
        self.assertIn("Additional room charges", clause)
        self.assertIn("\n", clause)

        evidence_quote = result.policy_clauses[0].evidence.quote
        self.assertIn("\n", evidence_quote)

    def test_blank_document_is_marked_unreadable(self):
        result = parse_sample(
            DocumentType.HOSPITAL_BILL,
            [
                make_page(1, ""),
                make_page(2, "   "),
            ],
        )

        self.assertEqual(result.status, "unreadable")
        self.assertEqual(result.pages_with_text, 0)
        self.assertGreater(len(result.missing_expected_fields), 0)

    def test_ocr_low_confidence_generates_quality_warning(self):
        result = parse_sample(
            DocumentType.DISCHARGE_SUMMARY,
            [
                make_page(
                    1,
                    "Diagnosis: Acute gastritis",
                    method="tesseract_ocr",
                    confidence=0.40,
                )
            ],
        )

        self.assertTrue(
            any("confidence" in warning.lower()
                or "ocr" in warning.lower()
                for warning in result.warnings)
        )

        # OCR confidence is a quality signal, not proof that a fact is false.
        self.assertGreaterEqual(result.pages_with_text, 1)

    def test_out_of_order_pages_are_rejected(self):
        with self.assertRaises(DocumentValidationError):
            parse_sample(
                DocumentType.OTHER,
                [
                    make_page(2, "Second page"),
                    make_page(1, "First page"),
                ],
            )

    def test_nan_and_infinite_confidence_thresholds_are_rejected(self):
        invalid_thresholds = [
            math.nan,
            math.inf,
            -math.inf,
        ]

        for threshold in invalid_thresholds:
            with self.subTest(threshold=threshold):
                with self.assertRaises(ValueError):
                    parse_document(
                        document_id=uuid4(),
                        file_name="synthetic.pdf",
                        document_type=DocumentType.OTHER,
                        pages=[make_page(1, "Synthetic text")],
                        low_confidence_threshold=threshold,
                    )

    def test_boolean_threshold_is_rejected(self):
        with self.assertRaises(TypeError):
            parse_document(
                document_id=uuid4(),
                file_name="synthetic.pdf",
                document_type=DocumentType.OTHER,
                pages=[make_page(1, "Synthetic text")],
                low_confidence_threshold=True,
            )

    def test_threshold_boundaries_are_accepted(self):
        for threshold in (0.0, 1.0):
            with self.subTest(threshold=threshold):
                result = parse_document(
                    document_id=uuid4(),
                    file_name="synthetic.pdf",
                    document_type=DocumentType.OTHER,
                    pages=[make_page(1, "Synthetic document text")],
                    low_confidence_threshold=threshold,
                )
                self.assertIsNotNone(result)

    def test_decimal_values_are_json_serializable(self):
        result = parse_sample(
            DocumentType.HOSPITAL_BILL,
            [
                make_page(
                    1,
                    "Description | Qty | Rate | Amount\n"
                    "Room Charges | 2 | 1500 | 3000\n"
                    "Grand Total: INR 3000",
                )
            ],
        )

        serialized = result.to_state_dict()

        self.assertIsInstance(serialized, dict)
        self.assertIsInstance(serialized["document_id"], str)
        self.assertIsInstance(serialized["bill_totals"], dict)


if __name__ == "__main__":
    unittest.main()
