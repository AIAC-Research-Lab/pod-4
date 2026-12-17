"""Claim lifecycle, document upload, status, and assessment endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile, status

from app.api.dependencies import (
    get_agent_runners,
    get_claim_repository,
    get_storage_backend,
)
from app.agents.document_intelligence.runner import (
    create_document_intelligence_runner,
)
from app.agents.medical_verification.runner import (
    create_medical_verification_runner,
)
from app.api.schemas import (
    AssessmentRunResponse,
    ClaimCreateRequest,
    ClaimListResponse,
    ClaimStatusResponse,
    DocumentUploadResponse,
)
from app.core.exceptions import ErrorResponse
from app.database import ClaimRepository, DocumentStorageBackend
from app.graph import AgentRunner, run_claim_assessment
from app.schemas import (
    AgentName,
    AssessmentReport,
    Claim,
    ClaimStatus,
    Document,
    DocumentType,
)

router = APIRouter(prefix="/claims", tags=["Claims"])

_LOCAL_PERSISTENCE_NOTICE = (
    "Stored in temporary local development storage outside frontend/. "
    "Not durable production persistence; Supabase Storage will be used when enabled."
)


@router.post(
    "",
    response_model=Claim,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new synthetic claim",
    responses={409: {"model": ErrorResponse}},
)
async def create_claim(
    payload: ClaimCreateRequest,
    repository: ClaimRepository = Depends(get_claim_repository),
) -> Claim:
    claim = Claim(
        claim_number=payload.claim_number,
        policy_number=payload.policy_number,
        patient_reference=payload.patient_reference,
        hospital_name=payload.hospital_name,
        admission_date=payload.admission_date,
        discharge_date=payload.discharge_date,
        claimed_amount=payload.claimed_amount,
        currency=payload.currency,
        metadata=payload.metadata,
    )
    return repository.create_claim(claim)


@router.get(
    "",
    response_model=ClaimListResponse,
    summary="List claims",
)
async def list_claims(
    repository: ClaimRepository = Depends(get_claim_repository),
) -> ClaimListResponse:
    items = repository.list_claims()
    return ClaimListResponse(items=items, total=len(items))


@router.get(
    "/{claim_id}",
    response_model=Claim,
    summary="Retrieve a claim by ID",
    responses={404: {"model": ErrorResponse}},
)
async def get_claim(
    claim_id: UUID,
    repository: ClaimRepository = Depends(get_claim_repository),
) -> Claim:
    return repository.get_claim(claim_id)


@router.post(
    "/{claim_id}/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and register a claim document",
    description=(
        "Validates file extension, MIME type, binary magic signature, and max size, "
        "sanitizes the filename, and writes raw bytes to temporary local storage "
        "without executing file contents."
    ),
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        415: {"model": ErrorResponse},
    },
)
async def upload_claim_document(
    claim_id: UUID,
    document_type: DocumentType = Form(...),
    file: UploadFile = File(...),
    repository: ClaimRepository = Depends(get_claim_repository),
    storage: DocumentStorageBackend = Depends(get_storage_backend),
) -> DocumentUploadResponse:
    repository.get_claim(claim_id)

    content = await file.read()
    stored = storage.save_document(
        claim_id=claim_id,
        original_filename=file.filename,
        content_type=file.content_type,
        content=content,
    )

    document = Document(
        claim_id=claim_id,
        document_type=document_type,
        file_name=stored.safe_file_name,
        storage_bucket=stored.storage_bucket,
        storage_path=stored.storage_path,
        mime_type=stored.mime_type,
    )
    saved_doc = repository.add_document(document)
    return DocumentUploadResponse(
        document=saved_doc,
        storage_mode=stored.storage_mode,
        persistence_notice=_LOCAL_PERSISTENCE_NOTICE,
    )


@router.get(
    "/{claim_id}/documents",
    response_model=list[Document],
    summary="List documents registered for a claim",
    responses={404: {"model": ErrorResponse}},
)
async def list_claim_documents(
    claim_id: UUID,
    repository: ClaimRepository = Depends(get_claim_repository),
) -> list[Document]:
    return repository.list_documents(claim_id)


@router.post(
    "/{claim_id}/assess",
    response_model=AssessmentRunResponse,
    summary="Run the LangGraph claim assessment pipeline",
    description=(
        "Executes the approved LangGraph pipeline in mock/placeholder or configured "
        "agent mode and produces an advisory AssessmentReport pending human review."
    ),
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def assess_claim(
    claim_id: UUID,
    repository: ClaimRepository = Depends(get_claim_repository),
    storage: DocumentStorageBackend = Depends(get_storage_backend),
    agent_runners: dict[AgentName, AgentRunner] | None = Depends(get_agent_runners),
) -> AssessmentRunResponse:
    processing_claim = repository.acquire_processing_lock(claim_id)
    documents = repository.list_documents(claim_id)

    try:
        configured_runners = dict(agent_runners or {})

        configured_runners.setdefault(
            AgentName.DOCUMENT_INTELLIGENCE,
            create_document_intelligence_runner(storage),
        )

        configured_runners.setdefault(
            AgentName.MEDICAL_VERIFICATION,
            create_medical_verification_runner(),
        )

        updated_claim, final_state = await run_claim_assessment(
            processing_claim,
            documents,
            agent_runners=configured_runners,
        )
    except Exception:
        repository.update_claim(
            processing_claim.model_copy(update={"status": ClaimStatus.FAILED})
        )
        raise

    saved_claim = repository.update_claim(updated_claim)
    repository.save_assessment_state(claim_id, final_state)

    report = final_state["assessment_report"]
    assert report is not None

    return AssessmentRunResponse(
        claim=saved_claim,
        report=report,
        agent_statuses=dict(final_state.get("agent_statuses", {})),
        warnings=list(final_state.get("warnings", [])),
        errors=list(final_state.get("errors", [])),
    )


@router.get(
    "/{claim_id}/status",
    response_model=ClaimStatusResponse,
    summary="Retrieve claim processing and agent execution status",
    responses={404: {"model": ErrorResponse}},
)
async def get_claim_status(
    claim_id: UUID,
    repository: ClaimRepository = Depends(get_claim_repository),
) -> ClaimStatusResponse:
    claim = repository.get_claim(claim_id)
    state = repository.get_assessment_state(claim_id)

    if state is None:
        return ClaimStatusResponse(
            claim_id=claim.claim_id,
            claim_number=claim.claim_number,
            claim_status=claim.status,
            agent_statuses={},
            warnings=[],
            errors=[],
            report_available=False,
        )

    report = state.get("assessment_report")
    return ClaimStatusResponse(
        claim_id=claim.claim_id,
        claim_number=claim.claim_number,
        claim_status=claim.status,
        assessment_outcome=report.assessment_outcome if report else None,
        financial_calculation_status=(
            report.financial_calculation_status if report else None
        ),
        agent_statuses=dict(state.get("agent_statuses", {})),
        warnings=list(state.get("warnings", [])),
        errors=list(state.get("errors", [])),
        report_available=report is not None,
    )


@router.get(
    "/{claim_id}/report",
    response_model=AssessmentReport,
    summary="Retrieve the structured AssessmentReport for human review",
    responses={404: {"model": ErrorResponse}},
)
async def get_claim_report(
    claim_id: UUID,
    repository: ClaimRepository = Depends(get_claim_repository),
) -> AssessmentReport:
    return repository.get_assessment_report(claim_id)
