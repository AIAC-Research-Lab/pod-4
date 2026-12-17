
"""Document Intelligence runner with injected document storage."""

import asyncio
from typing import Any

from app.database import DocumentStorageBackend
from app.core.exceptions import MediClaimError
from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    ClaimState,
    EvidenceReference,
    Finding,
    FindingSeverity,
)
from app.agents.document_intelligence.extractor import (
    ExtractedPdfPage,
    extract_pdf_pages,
)
from app.agents.document_intelligence.ocr import (
    OcrExecutionError,
    OcrPageResult,
    ocr_pdf_page,
)
from app.agents.document_intelligence.parser import parse_document


def create_document_intelligence_runner(
    storage: DocumentStorageBackend,
):
    """Create a Document Intelligence runner bound to a storage backend."""

    async def run(state: ClaimState) -> dict[str, Any]:
        extracted_documents: dict[str, Any] = {}
        warnings: list[str] = []
        document_errors: list[str] = []
        findings: list[Finding] = []

        documents = state["documents"]

        if not documents:
            warning = "No documents were supplied for Document Intelligence."
            result = AgentResult(
                agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
                summary="No documents were available for extraction.",
                warnings=[warning],
                data={
                    "document_count": 0,
                    "processed_document_count": 0,
                    "failed_document_count": 0,
                },
            )
            return {
                "extracted_documents": {},
                "agent_statuses": {
                    AgentName.DOCUMENT_INTELLIGENCE: result
                },
                "warnings": [warning],
                "errors": [],
            }

        for document in documents:
            document_key = str(document.document_id)

            try:
                pdf_bytes = await asyncio.to_thread(
                    storage.read_document,
                    storage_bucket=document.storage_bucket,
                    storage_path=document.storage_path,
                )

                pdf_pages = await asyncio.to_thread(
                    extract_pdf_pages,
                    pdf_bytes,
                )

                parsed_pages: list[ExtractedPdfPage | OcrPageResult] = []
                page_records: list[dict[str, Any]] = []
                document_warnings: list[str] = []

                for pdf_page in pdf_pages:
                    page_result: ExtractedPdfPage | OcrPageResult = pdf_page

                    if not pdf_page.text.strip():
                        try:
                            page_result = await asyncio.to_thread(
                                ocr_pdf_page,
                                pdf_bytes,
                                pdf_page.page_number,
                            )
                        except OcrExecutionError as exc:
                            message = (
                                f"{document.file_name}, page "
                                f"{pdf_page.page_number}: OCR could not be "
                                f"completed: {exc.detail}"
                            )
                            document_warnings.append(message)
                            warnings.append(message)

                    parsed_pages.append(page_result)

                    page_records.append(
                        {
                            "page_number": page_result.page_number,
                            "text": page_result.text,
                            "extraction_method": page_result.extraction_method,
                            "confidence": getattr(
                                page_result, "confidence", None
                            ),
                        }
                    )

                parsed_result = await asyncio.to_thread(
                    parse_document,
                    document_id=document.document_id,
                    file_name=document.file_name,
                    document_type=document.document_type,
                    pages=parsed_pages,
                )

                parsed_data = parsed_result.to_state_dict()

                for message in parsed_result.warnings:
                    warning = f"{document.file_name}: {message}"
                    document_warnings.append(warning)
                    warnings.append(warning)

                for message in parsed_result.parse_errors:
                    warning = (
                        f"{document.file_name}: Parsing issue: {message}"
                    )
                    document_warnings.append(warning)
                    warnings.append(warning)

                for message in parsed_result.unresolved_items:
                    warning = (
                        f"{document.file_name}: Unresolved item: {message}"
                    )
                    document_warnings.append(warning)
                    warnings.append(warning)

                if parsed_result.status == "unreadable":
                    warning = (
                        f"{document.file_name}: The document was unreadable "
                        "or contained no extractable text."
                    )
                    document_warnings.append(warning)
                    warnings.append(warning)

                parsed_data["pages"] = page_records
                parsed_data["processing_warnings"] = document_warnings

                extracted_documents[document_key] = parsed_data

            except Exception as exc:
                message = (
                    f"Could not process document '{document.file_name}': "
                    f"{type(exc).__name__}: {exc}"
                )
                document_errors.append(message)

                extracted_documents[document_key] = {
                    "document_id": document_key,
                    "file_name": document.file_name,
                    "document_type": document.document_type.value,
                    "status": "failed",
                    "processing_errors": [message],
                }

                findings.append(
                    Finding(
                        agent_name=AgentName.DOCUMENT_INTELLIGENCE,
                        category="document_processing_failure",
                        description=(
                            f"Document '{document.file_name}' could not be "
                            "processed. Its contents were not treated as "
                            "verified extracted information."
                        ),
                        severity=FindingSeverity.MEDIUM,
                        source_document=document.file_name,
                        source_document_id=document.document_id,
                        uncertainty_note=(
                            "Document processing failed; its contents "
                            "could not be reliably extracted."
                        ),
                    )
                )

        processed_count = len(documents) - len(document_errors)
        failed_count = len(document_errors)

        if processed_count == 0:
            status = AgentExecutionStatus.FAILED
            result_warnings = warnings
            result_errors = document_errors
            summary = "Document Intelligence could not process any documents."
        elif warnings or failed_count:
            status = AgentExecutionStatus.COMPLETED_WITH_WARNINGS
            result_warnings = warnings + document_errors
            result_errors = []
            summary = (
                f"Processed {processed_count} of {len(documents)} documents "
                "with extraction or processing warnings."
            )
        else:
            status = AgentExecutionStatus.COMPLETED
            result_warnings = []
            result_errors = []
            summary = (
                f"Successfully processed all {processed_count} documents."
            )

        result = AgentResult(
            agent_name=AgentName.DOCUMENT_INTELLIGENCE,
            status=status,
            summary=summary,
            findings=findings,
            warnings=result_warnings,
            errors=result_errors,
            data={
                "document_count": len(documents),
                "processed_document_count": processed_count,
                "failed_document_count": failed_count,
            },
        )

        return {
            "extracted_documents": extracted_documents,
            "agent_statuses": {
                AgentName.DOCUMENT_INTELLIGENCE: result
            },
            "warnings": result_warnings,
            "errors": result_errors,
        }

    return run
