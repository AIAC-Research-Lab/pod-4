"""Unit tests for Tesseract OCR fallback in Document Intelligence."""

from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image
import pymupdf
import pytesseract

from app.agents.document_intelligence.ocr import (
    _MAX_RENDERED_PIXELS,
    OcrExecutionError,
    OcrPageResult,
    ocr_pdf_page,
)
from app.core.config import Settings
from app.core.exceptions import DocumentValidationError


def _build_pdf_bytes(
    page_texts: list[str | None],
    *,
    width: float = 612.0,
    height: float = 792.0,
) -> bytes:
    """Create an in-memory synthetic PDF with optional text per page."""
    with pymupdf.open() as doc:
        for content in page_texts:
            page = doc.new_page(width=width, height=height)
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


class TestDocumentOcr(unittest.TestCase):
    def setUp(self) -> None:
        self.pdf_bytes = _build_pdf_bytes(
            ["Synthetic Page 1", "Synthetic Page 2"]
        )
        self.settings = Settings(tesseract_cmd="custom-tesseract-bin")

    def test_successful_ocr_returns_ocr_page_result(self) -> None:
        ocr_payload = {
            "block_num": [1, 1],
            "par_num": [1, 1],
            "line_num": [1, 1],
            "text": ["Hospital", "Bill"],
            "conf": [92, 88],
        }

        with patch(
            "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
            return_value=ocr_payload,
        ):
            result = ocr_pdf_page(
                self.pdf_bytes,
                2,
                settings=self.settings,
                dpi=200,
            )

        self.assertIsInstance(result, OcrPageResult)
        self.assertEqual(result.page_number, 2)
        self.assertEqual(result.text, "Hospital Bill")
        self.assertEqual(result.extraction_method, "tesseract_ocr")
        self.assertEqual(result.confidence, 0.9)

    def test_multiple_tokens_grouped_by_block_paragraph_and_line(self) -> None:
        ocr_payload = {
            "block_num": [1, 1, 1, 1, 2, 2, 2],
            "par_num": [1, 1, 1, 1, 1, 2, 2],
            "line_num": [1, 1, 1, 2, 1, 1, 1],
            "text": ["", "Room", "Charges", "Total", "5000", "Ward", "General"],
            "conf": [-1, 95, 90, 85, 80, 75, 85],
        }

        with patch(
            "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
            return_value=ocr_payload,
        ):
            result = ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)

        self.assertEqual(
            result.text,
            "Room Charges\nTotal\n5000\nWard General",
        )

    def test_confidence_normalized_to_unit_interval(self) -> None:
        ocr_payload = {
            "block_num": [1, 1, 1, 1, 1],
            "par_num": [1, 1, 1, 1, 1],
            "line_num": [1, 1, 1, 1, 1],
            "text": ["", "ICU", "Stay", "Days", "3"],
            "conf": [-1, 100, "75", 50, "invalid"],
        }

        with patch(
            "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
            return_value=ocr_payload,
        ):
            result = ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)

        self.assertIsNotNone(result.confidence)
        assert result.confidence is not None
        self.assertGreaterEqual(result.confidence, 0.0)
        self.assertLessEqual(result.confidence, 1.0)
        self.assertEqual(result.confidence, 0.75)

    def test_blank_ocr_output_returns_empty_text_and_none_confidence(self) -> None:
        ocr_payload = {
            "block_num": [1, 1],
            "par_num": [1, 1],
            "line_num": [1, 1],
            "text": ["", "   "],
            "conf": [-1, -1],
        }

        with patch(
            "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
            return_value=ocr_payload,
        ):
            result = ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)

        self.assertEqual(result.text, "")
        self.assertIsNone(result.confidence)

    def test_malformed_ocr_output_raises_ocr_execution_error(self) -> None:
        malformed_payloads: list[tuple[str, dict]] = [
            (
                "missing_required_keys",
                {"text": ["Bill"], "conf": [90]},
            ),
            (
                "missing_line_num",
                {"text": ["Bill"], "conf": [90], "block_num": [1], "par_num": [1]},
            ),
            (
                "non_list_column",
                {
                    "text": "Bill",
                    "conf": [90],
                    "block_num": [1],
                    "par_num": [1],
                    "line_num": [1],
                },
            ),
            (
                "mismatched_column_lengths",
                {
                    "text": ["Bill", "Total"],
                    "conf": [90],
                    "block_num": [1, 1],
                    "par_num": [1, 1],
                    "line_num": [1, 1],
                },
            ),
        ]

        for label, payload in malformed_payloads:
            with self.subTest(case=label):
                with patch(
                    "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
                    return_value=payload,
                ):
                    with self.assertRaises(OcrExecutionError) as ctx:
                        ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)
                    self.assertEqual(ctx.exception.status_code, 500)
                    self.assertEqual(ctx.exception.error_code, "ocr_execution_failed")

    def test_rendered_page_exceeding_max_pixels_fails_before_pillow_image(self) -> None:
        # 2000pt x 2000pt at 600 DPI renders ~16667 x 16667 (~277M pixels > 40M)
        oversized_pdf = _build_pdf_bytes([None], width=2000.0, height=2000.0)
        self.assertGreater((2000 * 600 / 72) ** 2, _MAX_RENDERED_PIXELS)

        with patch(
            "app.agents.document_intelligence.ocr.Image.frombytes"
        ) as mock_frombytes:
            with self.assertRaises(DocumentValidationError):
                ocr_pdf_page(oversized_pdf, 1, settings=self.settings, dpi=600)
            mock_frombytes.assert_not_called()

    def test_invalid_encrypted_and_out_of_range_pdfs_raise_validation_error(
        self,
    ) -> None:
        encrypted_pdf = _build_encrypted_pdf_bytes("Encrypted Page", "secret")
        invalid_cases = [
            ("empty_bytes", b"", 1),
            ("plain_text", b"not a pdf", 1),
            ("corrupted_pdf", b"%PDF-1.4\ncorrupted", 1),
            ("encrypted_pdf", encrypted_pdf, 1),
            ("page_zero", self.pdf_bytes, 0),
            ("negative_page", self.pdf_bytes, -1),
            ("page_out_of_range", self.pdf_bytes, 3),
        ]

        for label, pdf_input, page_number in invalid_cases:
            with self.subTest(case=label):
                with self.assertRaises(DocumentValidationError):
                    ocr_pdf_page(pdf_input, page_number, settings=self.settings)

    def test_invalid_dpi_and_non_integer_types_raise_expected_exceptions(self) -> None:
        for invalid_dpi in (71, 601):
            with self.subTest(dpi=invalid_dpi):
                with self.assertRaises(ValueError):
                    ocr_pdf_page(
                        self.pdf_bytes,
                        1,
                        settings=self.settings,
                        dpi=invalid_dpi,
                    )

        type_error_cases: list[tuple[str, object, object, object]] = [
            ("str_pdf_bytes", "sample.pdf", 1, 300),
            ("path_pdf_bytes", Path("sample.pdf"), 1, 300),
            ("bytearray_pdf_bytes", bytearray(self.pdf_bytes), 1, 300),
            ("none_pdf_bytes", None, 1, 300),
            ("bool_page_number", self.pdf_bytes, True, 300),
            ("str_page_number", self.pdf_bytes, "1", 300),
            ("float_page_number", self.pdf_bytes, 1.0, 300),
            ("bool_dpi", self.pdf_bytes, 1, True),
            ("str_dpi", self.pdf_bytes, 1, "300"),
            ("float_dpi", self.pdf_bytes, 1, 300.0),
        ]

        for label, pdf_input, page_number, dpi in type_error_cases:
            with self.subTest(case=label):
                with self.assertRaises(TypeError):
                    ocr_pdf_page(
                        pdf_input,  # type: ignore[arg-type]
                        page_number,  # type: ignore[arg-type]
                        settings=self.settings,
                        dpi=dpi,  # type: ignore[arg-type]
                    )

    def test_missing_tesseract_executable_raises_503_ocr_unavailable(self) -> None:
        for label, side_effect in (
            ("tesseract_not_found_error", pytesseract.TesseractNotFoundError()),
            ("file_not_found_error", FileNotFoundError("missing binary")),
        ):
            with self.subTest(case=label):
                with patch(
                    "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
                    side_effect=side_effect,
                ):
                    with self.assertRaises(OcrExecutionError) as ctx:
                        ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)
                    self.assertEqual(ctx.exception.status_code, 503)
                    self.assertEqual(ctx.exception.error_code, "ocr_unavailable")

    def test_tesseract_execution_failure_raises_500_ocr_execution_failed(self) -> None:
        for label, side_effect in (
            ("tesseract_error", pytesseract.TesseractError(1, "ocr crash")),
            ("os_error", OSError("subprocess io failure")),
            ("runtime_error", RuntimeError("unexpected runtime error")),
        ):
            with self.subTest(case=label):
                with patch(
                    "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
                    side_effect=side_effect,
                ):
                    with self.assertRaises(OcrExecutionError) as ctx:
                        ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)
                    self.assertEqual(ctx.exception.status_code, 500)
                    self.assertEqual(ctx.exception.error_code, "ocr_execution_failed")

    def test_tesseract_cmd_is_restored_after_success_and_failure(self) -> None:
        sentinel_cmd = "sentinel-previous-tesseract"
        previous_cmd = pytesseract.pytesseract.tesseract_cmd
        pytesseract.pytesseract.tesseract_cmd = sentinel_cmd
        try:
            valid_payload = {
                "block_num": [1],
                "par_num": [1],
                "line_num": [1],
                "text": ["OK"],
                "conf": [99],
            }

            def assert_configured_during_call(*_args, **_kwargs):
                self.assertEqual(
                    pytesseract.pytesseract.tesseract_cmd,
                    self.settings.tesseract_cmd,
                )
                return valid_payload

            with patch(
                "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
                side_effect=assert_configured_during_call,
            ):
                ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)
            self.assertEqual(pytesseract.pytesseract.tesseract_cmd, sentinel_cmd)

            with patch(
                "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
                side_effect=pytesseract.TesseractError(1, "boom"),
            ):
                with self.assertRaises(OcrExecutionError):
                    ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)
            self.assertEqual(pytesseract.pytesseract.tesseract_cmd, sentinel_cmd)
        finally:
            pytesseract.pytesseract.tesseract_cmd = previous_cmd

    def test_pillow_image_is_closed_after_success_and_failure(self) -> None:
        valid_payload = {
            "block_num": [1],
            "par_num": [1],
            "line_num": [1],
            "text": ["Closed"],
            "conf": [95],
        }

        with patch.object(
            Image.Image,
            "close",
            autospec=True,
            wraps=Image.Image.close,
        ) as mock_close:
            with patch(
                "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
                return_value=valid_payload,
            ):
                ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)
            self.assertEqual(mock_close.call_count, 1)

            with patch(
                "app.agents.document_intelligence.ocr.pytesseract.image_to_data",
                side_effect=pytesseract.TesseractError(1, "failed"),
            ):
                with self.assertRaises(OcrExecutionError):
                    ocr_pdf_page(self.pdf_bytes, 1, settings=self.settings)
            self.assertEqual(mock_close.call_count, 2)


if __name__ == "__main__":
    unittest.main()
