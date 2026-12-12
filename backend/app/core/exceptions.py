"""Consistent application exceptions and FastAPI error handlers."""

from datetime import datetime, timezone
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ErrorResponse(BaseModel):
    """Standardized API error envelope returned across all endpoints."""

    error_code: str
    detail: str
    details: Any = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MediClaimError(Exception):
    """Base domain exception mapped cleanly to HTTP error responses."""

    def __init__(
        self,
        detail: str,
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: str = "mediclaim_error",
        details: Any = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.error_code = error_code
        self.details = details


class ClaimNotFoundError(MediClaimError):
    """Raised when a requested claim ID does not exist."""

    def __init__(self, claim_id: Any) -> None:
        super().__init__(
            detail=f"Claim '{claim_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="claim_not_found",
        )


class DuplicateClaimError(MediClaimError):
    """Raised when a duplicate synthetic claim_number is submitted."""

    def __init__(self, claim_number: str) -> None:
        super().__init__(
            detail=f"Claim number '{claim_number}' already exists.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="duplicate_claim_number",
        )


class AssessmentReportNotFoundError(MediClaimError):
    """Raised when an assessment report has not yet been generated for a claim."""

    def __init__(self, claim_id: Any) -> None:
        super().__init__(
            detail=f"No assessment report is available yet for claim '{claim_id}'.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="assessment_report_not_found",
        )


class DocumentValidationError(MediClaimError):
    """Raised when an uploaded document fails validation."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code="invalid_document",
        )


class UnsupportedDocumentTypeError(MediClaimError):
    """Raised when an uploaded file has an unsupported type or signature."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            detail=detail,
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            error_code="unsupported_document_type",
        )


class DocumentTooLargeError(MediClaimError):
    """Raised when an uploaded file exceeds the configured size limit."""

    def __init__(self, max_mb: int) -> None:
        super().__init__(
            detail=f"Uploaded file exceeds the maximum allowed size of {max_mb} MB.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            error_code="document_too_large",
        )


class AssessmentConflictError(MediClaimError):
    """Raised when an assessment run is already in progress for a claim."""

    def __init__(self, claim_id: Any) -> None:
        super().__init__(
            detail=f"An assessment run is already in progress for claim '{claim_id}'.",
            status_code=status.HTTP_409_CONFLICT,
            error_code="assessment_in_progress",
        )


def _json_error(
    status_code: int,
    error_code: str,
    detail: str,
    details: Any = None,
) -> JSONResponse:
    payload = ErrorResponse(
        error_code=error_code,
        detail=detail,
        details=details,
    )
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent exception handlers to a FastAPI application."""

    @app.exception_handler(MediClaimError)
    async def handle_domain_error(
        _request: Request, exc: MediClaimError
    ) -> JSONResponse:
        return _json_error(
            status_code=exc.status_code,
            error_code=exc.error_code,
            detail=exc.detail,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        safe_details = jsonable_encoder(
            exc.errors(),
            custom_encoder={Exception: str},
        )
        return _json_error(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code="validation_error",
            detail="Request validation failed.",
            details=safe_details,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(
        _request: Request, exc: HTTPException
    ) -> JSONResponse:
        return _json_error(
            status_code=exc.status_code,
            error_code="http_error",
            detail=str(exc.detail),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", exc)
        return _json_error(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code="internal_server_error",
            detail="An unexpected internal server error occurred.",
        )
