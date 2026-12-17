"""FastAPI application entry point for MediClaim AI."""

from fastapi import FastAPI

from app.agents.anomaly_detection import run as run_anomaly_detection
from app.agents.document_intelligence.runner import create_document_intelligence_runner
from app.agents.expense_assessment import run as run_expense_assessment
from app.agents.medical_verification.runner import create_medical_verification_runner
from app.agents.policy_interpretation import create_policy_interpretation_runner
from app.api import build_api_v1_router, health_router
from app.core import Settings, configure_logging, get_settings, register_exception_handlers
from app.database import (
    ClaimRepository,
    DocumentStorageBackend,
    create_repository,
    create_storage_backend,
)
from app.graph import AgentRunner
from app.schemas import AgentName


def build_configured_agent_runners(
    settings: Settings,
    storage: DocumentStorageBackend,
) -> dict[AgentName, AgentRunner] | None:
    """Return real agent runners when USE_MOCK_AGENTS is false, else None for mock mode."""
    if settings.use_mock_agents:
        return None

    return {
        AgentName.DOCUMENT_INTELLIGENCE: create_document_intelligence_runner(storage),
        AgentName.MEDICAL_VERIFICATION: create_medical_verification_runner(),
        AgentName.POLICY_INTERPRETATION: create_policy_interpretation_runner(
            settings=settings
        ),
        AgentName.ANOMALY_DETECTION: run_anomaly_detection,
        AgentName.EXPENSE_ASSESSMENT: run_expense_assessment,
    }


def create_app(
    *,
    settings: Settings | None = None,
    repository: ClaimRepository | None = None,
    storage: DocumentStorageBackend | None = None,
    agent_runners: dict[AgentName, AgentRunner] | None = None,
) -> FastAPI:
    """Construct and configure the MediClaim AI FastAPI application."""
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_level)

    active_repository = repository or create_repository(active_settings)
    active_storage = storage or create_storage_backend(active_settings)
    active_runners = (
        agent_runners
        if agent_runners is not None
        else build_configured_agent_runners(active_settings, active_storage)
    )

    application = FastAPI(
        title=active_settings.app_name,
        version="0.1.0",
        description=(
            "AI-assisted medical insurance claim assessment API. "
            "Produces structured advisory reports for human review; never "
            "autonomously approves/rejects claims or declares fraud. "
            "Synthetic data only."
        ),
        debug=active_settings.debug,
    )

    application.state.settings = active_settings
    application.state.repository = active_repository
    application.state.storage = active_storage
    application.state.agent_runners = active_runners

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(
        build_api_v1_router(), prefix=active_settings.api_v1_prefix
    )
    return application


app = create_app()
