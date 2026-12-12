"""Health check endpoint."""

from fastapi import APIRouter, Depends

from app.api.dependencies import get_app_settings
from app.api.schemas import HealthResponse
from app.core.config import Settings

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
    description="Returns service availability and active runtime mode flags.",
)
async def health_check(
    settings: Settings = Depends(get_app_settings),
) -> HealthResponse:
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        mock_agents=settings.use_mock_agents,
        supabase_enabled=settings.enable_supabase,
    )
