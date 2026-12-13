"""PDF text extraction using PyMuPDF for the Document Intelligence agent."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
import pymupdf as fitz

from app.core.exceptions import DocumentValidationError

_PYMUPDF_OPEN_ERRORS = (
    fitz.EmptyFileError,
    fitz.FileDataError,
    RuntimeError,
    ValueError,
)
_PYMUPDF_PAGE_ERRORS = (
    fitz.FileDataError,
    RuntimeError,
    ValueError,
)


class ExtractedPdfPage(BaseModel):
    """Structured text extracted from a single PDF page without OCR."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(..., ge=1)
    text: str
    extraction_method: Literal["pymupdf"] = "pymupdf"


def extract_pdf_pages(pdf_bytes: bytes) -> list[ExtractedPdfPage]:
    """Extract per-page text from an in-memory PDF document using PyMuPDF.

    Args:
        pdf_bytes: Raw PDF document bytes. File paths and non-bytes inputs are
            rejected with TypeError.

    Returns:
        A list of ExtractedPdfPage models ordered by 1-based page_number.
        Pages without embedded text return an empty string without inference.

    Raises:
        TypeError: If pdf_bytes is not a bytes instance.
        DocumentValidationError: If the PDF is empty, invalid, corrupted,
            password-protected, or contains zero pages.
    """
    if not isinstance(pdf_bytes, bytes):
        raise TypeError(
            f"pdf_bytes must be bytes, got {type(pdf_bytes).__name__}."
        )

    if not pdf_bytes:
        raise DocumentValidationError("PDF content is empty.")

    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            if not doc.is_pdf:
                raise DocumentValidationError(
                    "Uploaded content is not a valid PDF document."
                )

            if doc.needs_pass:
                raise DocumentValidationError(
                    "PDF document is password-protected and cannot be extracted without a password."
                )

            if doc.page_count == 0:
                raise DocumentValidationError("PDF document contains no pages.")

            pages: list[ExtractedPdfPage] = []
            for page_number, page in enumerate(doc, start=1):
                try:
                    page_text = page.get_text("text")
                except _PYMUPDF_PAGE_ERRORS as exc:
                    raise DocumentValidationError(
                        f"Failed to extract text from PDF page {page_number}: corrupted or unreadable page data."
                    ) from exc

                pages.append(
                    ExtractedPdfPage(
                        page_number=page_number,
                        text=page_text,
                        extraction_method="pymupdf",
                    )
                )

            return pages
    except DocumentValidationError:
        raise
    except _PYMUPDF_OPEN_ERRORS as exc:
        raise DocumentValidationError(
            "PDF content is invalid or corrupted and could not be opened."
        ) from exc
