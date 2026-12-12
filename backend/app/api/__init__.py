"""API router package for MediClaim AI."""

from fastapi import APIRouter

from app.api.routes.claims import router as claims_router
from app.api.routes.health import router as health_router


def build_api_v1_router() -> APIRouter:
    """Create the versioned /api/v1 router."""
    router = APIRouter()
    router.include_router(claims_router)
    return router


__all__ = ["build_api_v1_router", "claims_router", "health_router"]