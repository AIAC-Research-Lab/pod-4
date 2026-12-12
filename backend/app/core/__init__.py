"""Core configuration, logging, and shared error definitions."""

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AssessmentConflictError,
    AssessmentReportNotFoundError,
    ClaimNotFoundError,
    DocumentTooLargeError,
    DocumentValidationError,
    DuplicateClaimError,
    ErrorResponse,
    MediClaimError,
    UnsupportedDocumentTypeError,
    register_exception_handlers,
)
from app.core.logging import configure_logging

__all__ = [
    "AssessmentConflictError",
    "AssessmentReportNotFoundError",
    "ClaimNotFoundError",
    "DocumentTooLargeError",
    "DocumentValidationError",
    "DuplicateClaimError",
    "ErrorResponse",
    "MediClaimError",
    "Settings",
    "UnsupportedDocumentTypeError",
    "configure_logging",
    "get_settings",
    "register_exception_handlers",
]