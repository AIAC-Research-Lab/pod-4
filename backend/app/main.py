"""FastAPI application entry point for MediClaim AI."""

from fastapi import FastAPI

from app.api import build_api_v1_router, health_router
from app.core import Settings, configure_logging, get_settings, register_exception_handlers
from app.database import (
    ClaimRepository,
    DocumentStorageBackend,
    InMemoryClaimRepository,
    LocalTemporaryStorage,
)
from app.graph import AgentRunner
from app.schemas import AgentName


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
    application.state.repository = repository or InMemoryClaimRepository()
    application.state.storage = storage or LocalTemporaryStorage(active_settings)
    application.state.agent_runners = agent_runners

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(
        build_api_v1_router(), prefix=active_settings.api_v1_prefix
    )
    return application


app = create_app()
