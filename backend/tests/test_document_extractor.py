"""Unit tests for PyMuPDF-based PDF text extraction."""

from pathlib import Path
import unittest

from pydantic import ValidationError
import pymupdf

from app.agents.document_intelligence.extractor import (
    ExtractedPdfPage,
    extract_pdf_pages,
)
from app.core.exceptions import DocumentValidationError


def _build_pdf_bytes(page_texts: list[str | None]) -> bytes:
    """Create an in-memory synthetic PDF where None yields a blank page."""
    with pymupdf.open() as doc:
        for content in page_texts:
            page = doc.new_page()
            if content is not None:
                page.insert_text((72, 72), content)
        return doc.tobytes()


def _build_encrypted_pdf_bytes(text: str, user_password: str) -> bytes:
    """Create an in-memory password-protected PDF."""
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), text)
        return doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw=user_password,
            owner_pw=f"owner-{user_password}",
        )


class TestPdfExtractor(unittest.TestCase):
    def test_extracts_multipage_pdf_with_1_based_page_numbers(self) -> None:
        pdf_bytes = _build_pdf_bytes(
            [
                "Synthetic Hospital Bill - Page 1",
                "Synthetic Itemized Pharmacy Charges - Page 2",
                "Synthetic Discharge Summary - Page 3",
            ]
        )

        pages = extract_pdf_pages(pdf_bytes)

        self.assertEqual(len(pages), 3)
        self.assertTrue(all(isinstance(page, ExtractedPdfPage) for page in pages))
        self.assertEqual([page.page_number for page in pages], [1, 2, 3])
        self.assertIn("Synthetic Hospital Bill - Page 1", pages[0].text)
        self.assertNotIn("Page 2", pages[0].text)
        self.assertIn("Synthetic Itemized Pharmacy Charges - Page 2", pages[1].text)
        self.assertIn("Synthetic Discharge Summary - Page 3", pages[2].text)
        self.assertTrue(
            all(page.extraction_method == "pymupdf" for page in pages)
        )

    def test_page_without_embedded_text_returns_empty_string(self) -> None:
        pdf_bytes = _build_pdf_bytes(
            [
                "Synthetic Header Page 1",
                None,
                "Synthetic Footer Page 3",
            ]
        )

        pages = extract_pdf_pages(pdf_bytes)

        self.assertEqual(len(pages), 3)
        self.assertEqual(pages[1].page_number, 2)
        self.assertEqual(pages[1].text, "")
        self.assertEqual(pages[1].extraction_method, "pymupdf")
        self.assertIn("Synthetic Header Page 1", pages[0].text)
        self.assertIn("Synthetic Footer Page 3", pages[2].text)

    def test_empty_and_invalid_pdf_bytes_raise_document_validation_error(self) -> None:
        valid_pdf = _build_pdf_bytes(["Synthetic Valid Page"])
        invalid_cases = [
            ("empty_bytes", b""),
            ("plain_text", b"not a valid pdf document"),
            ("corrupted_header", b"%PDF-1.4\ncorrupted-payload"),
            ("truncated_pdf", valid_pdf[:40]),
        ]

        for label, payload in invalid_cases:
            with self.subTest(case=label):
                with self.assertRaises(DocumentValidationError):
                    extract_pdf_pages(payload)

    def test_password_protected_pdf_raises_document_validation_error(self) -> None:
        encrypted_pdf = _build_encrypted_pdf_bytes(
            "Confidential Synthetic Claim",
            user_password="test-password",
        )

        with self.assertRaises(DocumentValidationError) as ctx:
            extract_pdf_pages(encrypted_pdf)

        self.assertIn("password-protected", ctx.exception.detail.lower())

    def test_non_bytes_inputs_raise_type_error(self) -> None:
        valid_pdf = _build_pdf_bytes(["Synthetic Page"])
        non_bytes_inputs = [
            ("str_path", "backend/tmp/uploads/sample.pdf"),
            ("pathlib_path", Path("backend/tmp/uploads/sample.pdf")),
            ("bytearray", bytearray(valid_pdf)),
            ("none", None),
        ]

        for label, invalid_input in non_bytes_inputs:
            with self.subTest(case=label):
                with self.assertRaises(TypeError):
                    extract_pdf_pages(invalid_input)  # type: ignore[arg-type]

    def test_extracted_pdf_page_is_immutable(self) -> None:
        pdf_bytes = _build_pdf_bytes(["Immutable Synthetic Page"])
        page = extract_pdf_pages(pdf_bytes)[0]

        with self.assertRaises(ValidationError):
            page.page_number = 2  # type: ignore[misc]

        with self.assertRaises(ValidationError):
            page.text = "tampered"  # type: ignore[misc]

        with self.assertRaises(ValidationError):
            page.extraction_method = "ocr"  # type: ignore[misc,assignment]


if __name__ == "__main__":
    unittest.main()
