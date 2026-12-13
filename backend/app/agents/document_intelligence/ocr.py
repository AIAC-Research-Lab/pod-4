"""Tesseract OCR fallback for rendered PDF pages in Document Intelligence."""

from collections.abc import Mapping
import math
import threading
from typing import Any, Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field
import pymupdf as fitz
import pytesseract

from app.core.config import Settings, get_settings
from app.core.exceptions import DocumentValidationError, MediClaimError

_MIN_DPI = 72
_MAX_DPI = 600
_MAX_RENDERED_PIXELS = 40_000_000
_REQUIRED_OCR_KEYS = ("text", "conf", "block_num", "par_num", "line_num")
_TESSERACT_LOCK = threading.Lock()

_PYMUPDF_ERRORS = (
    fitz.EmptyFileError,
    fitz.FileDataError,
    RuntimeError,
    ValueError,
)


class OcrExecutionError(MediClaimError):
    """Raised when Tesseract OCR is unavailable or fails during execution."""

    def __init__(
        self,
        detail: str,
        *,
        status_code: int = 503,
        error_code: str = "ocr_execution_failed",
        details: Any = None,
    ) -> None:
        super().__init__(
            detail=detail,
            status_code=status_code,
            error_code=error_code,
            details=details,
        )


class OcrPageResult(BaseModel):
    """Structured OCR result for a single rendered PDF page."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(..., ge=1)
    text: str
    extraction_method: Literal["tesseract_ocr"] = "tesseract_ocr"
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


def _render_pdf_page_image(
    pdf_bytes: bytes,
    page_number: int,
    *,
    dpi: int,
) -> Image.Image:
    """Validate PDF bytes/page bounds and render the requested page as an RGB Pillow image."""
    try:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            if not doc.is_pdf:
                raise DocumentValidationError(
                    "Uploaded content is not a valid PDF document."
                )

            if doc.needs_pass:
                raise DocumentValidationError(
                    "PDF document is password-protected and cannot be OCR-processed without a password."
                )

            if doc.page_count == 0:
                raise DocumentValidationError("PDF document contains no pages.")

            if page_number > doc.page_count:
                raise DocumentValidationError(
                    f"Requested page {page_number} is out of range for PDF with {doc.page_count} page(s)."
                )

            page = doc.load_page(page_number - 1)
            pixmap = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB, alpha=False)
            pixel_count = pixmap.width * pixmap.height
            if pixel_count > _MAX_RENDERED_PIXELS:
                raise DocumentValidationError(
                    f"Rendered page {page_number} exceeds the maximum allowed size "
                    f"({pixel_count} pixels > {_MAX_RENDERED_PIXELS} pixels)."
                )
            return Image.frombytes(
                "RGB",
                (pixmap.width, pixmap.height),
                pixmap.samples,
            )
    except DocumentValidationError:
        raise
    except _PYMUPDF_ERRORS as exc:
        raise DocumentValidationError(
            "PDF content is invalid or corrupted and could not be rendered for OCR."
        ) from exc


def _extract_text_and_confidence(
    ocr_data: Mapping[str, Any],
) -> tuple[str, float | None]:
    """Reconstruct verbatim recognized lines and normalized mean confidence from Tesseract data."""
    if not isinstance(ocr_data, Mapping):
        raise OcrExecutionError(
            "Unexpected OCR output structure returned by Tesseract.",
            status_code=500,
            error_code="ocr_execution_failed",
        )

    columns: dict[str, list[Any]] = {}
    for key in _REQUIRED_OCR_KEYS:
        value = ocr_data.get(key)
        if not isinstance(value, list):
            raise OcrExecutionError(
                f"Unexpected OCR output: missing or invalid '{key}' list.",
                status_code=500,
                error_code="ocr_execution_failed",
            )
        columns[key] = value

    expected_length = len(columns["text"])
    if any(len(column) != expected_length for column in columns.values()):
        raise OcrExecutionError(
            "Unexpected OCR output: Tesseract data columns must have equal lengths.",
            status_code=500,
            error_code="ocr_execution_failed",
        )

    raw_texts = columns["text"]
    confs = columns["conf"]
    blocks = columns["block_num"]
    pars = columns["par_num"]
    lines = columns["line_num"]

    grouped_lines: dict[tuple[Any, Any, Any], list[str]] = {}
    valid_confidences: list[float] = []

    for idx, raw_token in enumerate(raw_texts):
        word = ("" if raw_token is None else str(raw_token)).strip()
        if not word:
            continue

        line_key = (blocks[idx], pars[idx], lines[idx])
        grouped_lines.setdefault(line_key, []).append(word)

        try:
            conf_value = float(confs[idx])
        except (TypeError, ValueError):
            continue
        if not math.isnan(conf_value) and not math.isinf(conf_value):
            if 0.0 <= conf_value <= 100.0:
                valid_confidences.append(conf_value)

    recognized_text = "\n".join(
        " ".join(tokens) for tokens in grouped_lines.values() if tokens
    )

    if not valid_confidences:
        return recognized_text, None

    mean_confidence = sum(valid_confidences) / len(valid_confidences) / 100.0
    normalized_confidence = min(1.0, max(0.0, round(mean_confidence, 4)))
    return recognized_text, normalized_confidence


def ocr_pdf_page(
    pdf_bytes: bytes,
    page_number: int,
    *,
    settings: Settings | None = None,
    dpi: int = 300,
) -> OcrPageResult:
    """Render a single 1-based PDF page from memory and run Tesseract OCR.

    Args:
        pdf_bytes: Raw PDF document bytes. Non-bytes inputs raise TypeError.
        page_number: 1-based page number to render and OCR.
        settings: Optional Settings override; defaults to get_settings().
        dpi: Rendering resolution in dots per inch (between 72 and 600).

    Returns:
        OcrPageResult with 1-based page_number, recognized text (without
        inventing or correcting missing text), extraction_method='tesseract_ocr',
        and normalized confidence in [0.0, 1.0] when available.

    Raises:
        TypeError: If pdf_bytes is not bytes, or page_number/dpi is not an int.
        ValueError: If dpi is outside [72, 600].
        DocumentValidationError: If the PDF is empty, invalid, corrupted,
            password-protected, has zero pages, or page_number is out of range.
        OcrExecutionError: If Tesseract is not installed/configured or OCR fails.
    """
    if not isinstance(pdf_bytes, bytes):
        raise TypeError(
            f"pdf_bytes must be bytes, got {type(pdf_bytes).__name__}."
        )

    if isinstance(page_number, bool) or not isinstance(page_number, int):
        raise TypeError(
            f"page_number must be an int, got {type(page_number).__name__}."
        )

    if isinstance(dpi, bool) or not isinstance(dpi, int):
        raise TypeError(f"dpi must be an int, got {type(dpi).__name__}.")

    if dpi < _MIN_DPI or dpi > _MAX_DPI:
        raise ValueError(
            f"dpi must be between {_MIN_DPI} and {_MAX_DPI}, got {dpi}."
        )

    if page_number < 1:
        raise DocumentValidationError(
            f"page_number must be >= 1, got {page_number}."
        )

    if not pdf_bytes:
        raise DocumentValidationError("PDF content is empty.")

    active_settings = settings or get_settings()
    tesseract_cmd = active_settings.tesseract_cmd.strip()
    if not tesseract_cmd:
        raise OcrExecutionError(
            "Tesseract executable path (Settings.tesseract_cmd) is empty.",
            status_code=503,
            error_code="ocr_unavailable",
        )

    image = _render_pdf_page_image(pdf_bytes, page_number, dpi=dpi)
    try:
        try:
            with _TESSERACT_LOCK:
                previous_cmd = pytesseract.pytesseract.tesseract_cmd
                pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
                try:
                    ocr_data = pytesseract.image_to_data(
                        image,
                        output_type=pytesseract.Output.DICT,
                    )
                finally:
                    pytesseract.pytesseract.tesseract_cmd = previous_cmd
        except (pytesseract.TesseractNotFoundError, FileNotFoundError) as exc:
            raise OcrExecutionError(
                f"Tesseract executable '{tesseract_cmd}' was not found. "
                "Install Tesseract OCR or configure TESSERACT_CMD.",
                status_code=503,
                error_code="ocr_unavailable",
            ) from exc
        except (pytesseract.TesseractError, OSError, RuntimeError) as exc:
            raise OcrExecutionError(
                "Tesseract OCR execution failed on the rendered PDF page.",
                status_code=500,
                error_code="ocr_execution_failed",
            ) from exc
    finally:
        image.close()

    recognized_text, confidence = _extract_text_and_confidence(ocr_data)
    return OcrPageResult(
        page_number=page_number,
        text=recognized_text,
        extraction_method="tesseract_ocr",
        confidence=confidence,
    )
