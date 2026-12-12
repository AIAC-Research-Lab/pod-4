"""Clearly labelled synthetic mock agents for Stage 4 workflow verification.

These mock runners simulate the five-agent pipeline using real ClaimState
inputs and clearly labelled synthetic test metadata without implementing the
domain agents or fabricating patient findings, policy rules, or calculated
monetary amounts.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from app.schemas import (
    AgentExecutionStatus,
    AgentName,
    AgentResult,
    ClaimState,
    FinancialCalculationStatus,
)

MockAgentRunner = Callable[[ClaimState], Awaitable[dict[str, Any]]]


async def mock_document_intelligence(state: ClaimState) -> dict[str, Any]:
    """Mock Document Intelligence returning synthetic document-indexing metadata."""
    claim = state["claim"]
    documents = state["documents"]
    warning_msg = (
        "MOCK_MODE: document_intelligence returned synthetic fixture metadata; "
        "PyMuPDF/Tesseract extraction did not run."
    )
    doc_records = [
        {
            "document_id": str(doc.document_id),
            "document_type": doc.document_type.value,
            "file_name": doc.file_name,
            "mime_type": doc.mime_type,
            "synthetic_fixture": True,
            "extraction_status": "mock_indexed_without_ocr",
            "extracted_sections": [],
        }
        for doc in documents
    ]
    payload: dict[str, Any] = {
        "mock_mode": True,
        "synthetic_fixture": True,
        "claim_number": claim.claim_number,
        "source_document_count": len(documents),
        "documents": doc_records,
        "unresolved_items": (
            ["No documents attached; synthetic extraction fixture is empty."]
            if not documents
            else [
                "Document text and line items were not extracted (mock_document_intelligence)."
            ]
        ),
    }
    result = AgentResult(
        agent_name=AgentName.DOCUMENT_INTELLIGENCE,
        status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
        summary=(
            f"Mock document intelligence indexed {len(documents)} claim document(s) "
            "using clearly labelled synthetic test metadata."
        ),
        findings=[],
        data=payload,
        warnings=[warning_msg],
    )
    return {
        "extracted_documents": payload,
        "agent_statuses": {AgentName.DOCUMENT_INTELLIGENCE: result},
        "warnings": [warning_msg],
    }


async def mock_policy_interpretation(state: ClaimState) -> dict[str, Any]:
    """Mock Policy Interpretation returning synthetic fixture metadata."""
    claim = state["claim"]
    extracted = state.get("extracted_documents", {})
    warning_msg = (
        "MOCK_MODE: policy_interpretation returned synthetic fixture metadata; "
        "real policy clauses were not interpreted."
    )
    payload: dict[str, Any] = {
        "mock_mode": True,
        "synthetic_fixture": True,
        "policy_number": claim.policy_number,
        "upstream_document_count": extracted.get("source_document_count", 0),
        "coverage_rules_interpreted": False,
        "rules": [],
        "unresolved_items": [
            f"Policy clauses for '{claim.policy_number}' require real Policy Interpretation agent."
        ],
    }
    result = AgentResult(
        agent_name=AgentName.POLICY_INTERPRETATION,
        status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
        summary=(
            f"Mock policy interpretation produced synthetic placeholder metadata for "
            f"policy '{claim.policy_number}' without fabricating rules."
        ),
        findings=[],
        data=payload,
        warnings=[warning_msg],
    )
    return {
        "policy_interpretation": payload,
        "agent_statuses": {AgentName.POLICY_INTERPRETATION: result},
        "warnings": [warning_msg],
    }


async def mock_medical_verification(state: ClaimState) -> dict[str, Any]:
    """Mock Medical Verification returning synthetic fixture metadata."""
    claim = state["claim"]
    extracted = state.get("extracted_documents", {})
    warning_msg = (
        "MOCK_MODE: medical_verification returned synthetic fixture metadata; "
        "real clinical verification did not run."
    )
    payload: dict[str, Any] = {
        "mock_mode": True,
        "synthetic_fixture": True,
        "claim_number": claim.claim_number,
        "upstream_document_count": extracted.get("source_document_count", 0),
        "clinical_verification_executed": False,
        "admission_date": claim.admission_date.isoformat() if claim.admission_date else None,
        "discharge_date": claim.discharge_date.isoformat() if claim.discharge_date else None,
        "unresolved_items": [
            "Clinical cross-verification across discharge summary, prescriptions, and bills is pending."
        ],
    }
    result = AgentResult(
        agent_name=AgentName.MEDICAL_VERIFICATION,
        status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
        summary=(
            "Mock medical verification recorded synthetic placeholder metadata "
            "without fabricating patient findings."
        ),
        findings=[],
        data=payload,
        warnings=[warning_msg],
    )
    return {
        "medical_verification": payload,
        "agent_statuses": {AgentName.MEDICAL_VERIFICATION: result},
        "warnings": [warning_msg],
    }


async def mock_anomaly_detection(state: ClaimState) -> dict[str, Any]:
    """Mock Anomaly Detection verifying upstream parallel inputs without fabricating anomalies."""
    policy_data = state.get("policy_interpretation", {})
    medical_data = state.get("medical_verification", {})
    warning_msg = (
        "MOCK_MODE: anomaly_detection returned synthetic fixture metadata; "
        "no anomaly signals were computed."
    )
    upstream_observed = [
        name
        for name, data in (
            ("extracted_documents", state.get("extracted_documents", {})),
            ("policy_interpretation", policy_data),
            ("medical_verification", medical_data),
        )
        if data
    ]
    payload: dict[str, Any] = {
        "mock_mode": True,
        "synthetic_fixture": True,
        "anomaly_scan_executed": False,
        "upstream_inputs_observed": upstream_observed,
        "fraud_determination": "prohibited_human_review_only",
        "unresolved_items": [
            "Explainable anomaly screening is pending real Anomaly Detection implementation."
        ],
    }
    result = AgentResult(
        agent_name=AgentName.ANOMALY_DETECTION,
        status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
        summary=(
            "Mock anomaly detection observed upstream state and produced synthetic "
            "metadata without fabricating anomalies or inferring fraud."
        ),
        findings=[],
        data=payload,
        warnings=[warning_msg],
    )
    return {
        "anomaly_detection": payload,
        "agent_statuses": {AgentName.ANOMALY_DETECTION: result},
        "warnings": [warning_msg],
    }


async def mock_expense_assessment(state: ClaimState) -> dict[str, Any]:
    """Mock Expense Assessment explicitly marking eligible amount as not_calculated."""
    claim = state["claim"]
    warning_msg = (
        "MOCK_MODE: expense_assessment did not calculate eligible expenses; "
        "provisional_eligible_amount remains uncalculated (null)."
    )
    payload: dict[str, Any] = {
        "mock_mode": True,
        "synthetic_fixture": True,
        "calculation_status": FinancialCalculationStatus.NOT_CALCULATED.value,
        "provisional_eligible_amount": None,
        "claimed_amount": str(claim.claimed_amount),
        "currency": claim.currency,
        "line_items": [],
        "deductions": [],
        "reason": "Mock expense assessment does not fabricate financial calculations.",
        "unresolved_items": [
            "Provisional eligible expense has not been calculated yet (mock mode)."
        ],
    }
    result = AgentResult(
        agent_name=AgentName.EXPENSE_ASSESSMENT,
        status=AgentExecutionStatus.COMPLETED_WITH_WARNINGS,
        summary=(
            "Mock expense assessment explicitly marked eligible expenses as "
            "not_calculated rather than returning a fabricated amount."
        ),
        findings=[],
        data=payload,
        warnings=[warning_msg],
    )
    return {
        "expense_assessment": payload,
        "agent_statuses": {AgentName.EXPENSE_ASSESSMENT: result},
        "warnings": [warning_msg],
    }


def get_default_mock_runners() -> dict[AgentName, MockAgentRunner]:
    """Return the default mapping of synthetic mock runners for all five agents."""
    return {
        AgentName.DOCUMENT_INTELLIGENCE: mock_document_intelligence,
        AgentName.POLICY_INTERPRETATION: mock_policy_interpretation,
        AgentName.MEDICAL_VERIFICATION: mock_medical_verification,
        AgentName.ANOMALY_DETECTION: mock_anomaly_detection,
        AgentName.EXPENSE_ASSESSMENT: mock_expense_assessment,
    }
