"""FastAPI dependency providers backed by app.state."""

from fastapi import Request

from app.core.config import Settings
from app.database import ClaimRepository, DocumentStorageBackend
from app.graph import AgentRunner
from app.schemas import AgentName


def get_app_settings(request: Request) -> Settings:
    """Return active Settings bound to the FastAPI application."""
    return request.app.state.settings


def get_claim_repository(request: Request) -> ClaimRepository:
    """Return active ClaimRepository bound to the FastAPI application."""
    return request.app.state.repository


def get_storage_backend(request: Request) -> DocumentStorageBackend:
    """Return active DocumentStorageBackend bound to the FastAPI application."""
    return request.app.state.storage


def get_agent_runners(request: Request) -> dict[AgentName, AgentRunner] | None:
    """Return optional injected agent runners (used for real agents or tests)."""
    return getattr(request.app.state, "agent_runners", None)
