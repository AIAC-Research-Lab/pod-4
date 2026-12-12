"""Environment-based application configuration for MediClaim AI."""

from functools import lru_cache
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOCAL_UPLOAD_DIR = BACKEND_ROOT / "tmp" / "uploads"
DEFAULT_ENV_FILE = BACKEND_ROOT / ".env"


def _parse_env_file(env_path: Path) -> dict[str, str]:
    """Read key=value pairs from a .env file without external dependencies."""
    if not env_path.is_file():
        return {}

    values: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        val = raw_val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def _parse_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return default
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean configuration value: {value!r}")


class Settings(BaseModel):
    """Typed application settings loaded from environment variables and .env."""

    # Application settings
    app_name: str = "MediClaim AI"
    app_env: str = "development"
    debug: bool = True
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    # Execution mode toggles (enables local execution without external services)
    use_mock_agents: bool = True
    enable_supabase: bool = False

    # Supabase PostgreSQL & Storage (optional when enable_supabase=False)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "claim-documents"

    # Common LLM Provider (single configurable provider)
    llm_provider: str = "openai_compatible"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_timeout_seconds: int = Field(default=60, ge=1)

    # Document processing & temporary local upload settings
    tesseract_cmd: str = "tesseract"
    max_upload_size_mb: int = Field(default=25, ge=1, le=200)
    local_upload_dir: Path = DEFAULT_LOCAL_UPLOAD_DIR
    allowed_upload_extensions: tuple[str, ...] = (".pdf", ".png", ".jpg", ".jpeg")
    allowed_upload_mime_types: tuple[str, ...] = (
        "application/pdf",
        "image/png",
        "image/jpeg",
    )

    @field_validator("api_v1_prefix")
    @classmethod
    def normalize_api_prefix(cls, value: str) -> str:
        cleaned = value.strip() or "/api/v1"
        if not cleaned.startswith("/"):
            cleaned = f"/{cleaned}"
        return cleaned.rstrip("/")

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Settings":
        """Load configuration from process environment with optional .env fallback."""
        file_values = _parse_env_file(env_file or DEFAULT_ENV_FILE)

        def get_raw(key: str, default: str = "") -> str:
            if key in os.environ:
                return os.environ[key]
            return file_values.get(key, default)

        raw_upload_dir = get_raw("LOCAL_UPLOAD_DIR", "").strip()
        upload_dir = (
            Path(raw_upload_dir).resolve()
            if raw_upload_dir
            else DEFAULT_LOCAL_UPLOAD_DIR.resolve()
        )

        return cls(
            app_name=get_raw("APP_NAME", "MediClaim AI"),
            app_env=get_raw("APP_ENV", "development"),
            debug=_parse_bool(get_raw("DEBUG", ""), True),
            log_level=get_raw("LOG_LEVEL", "INFO").upper(),
            api_v1_prefix=get_raw("API_V1_PREFIX", "/api/v1"),
            use_mock_agents=_parse_bool(get_raw("USE_MOCK_AGENTS", ""), True),
            enable_supabase=_parse_bool(get_raw("ENABLE_SUPABASE", ""), False),
            supabase_url=get_raw("SUPABASE_URL", ""),
            supabase_anon_key=get_raw("SUPABASE_ANON_KEY", ""),
            supabase_service_role_key=get_raw("SUPABASE_SERVICE_ROLE_KEY", ""),
            supabase_storage_bucket=get_raw(
                "SUPABASE_STORAGE_BUCKET", "claim-documents"
            ),
            llm_provider=get_raw("LLM_PROVIDER", "openai_compatible"),
            llm_model=get_raw("LLM_MODEL", ""),
            llm_api_key=get_raw("LLM_API_KEY", ""),
            llm_base_url=get_raw("LLM_BASE_URL", ""),
            llm_temperature=float(get_raw("LLM_TEMPERATURE", "0.0") or "0.0"),
            llm_timeout_seconds=int(get_raw("LLM_TIMEOUT_SECONDS", "60") or "60"),
            tesseract_cmd=get_raw("TESSERACT_CMD", "tesseract"),
            max_upload_size_mb=int(get_raw("MAX_UPLOAD_SIZE_MB", "25") or "25"),
            local_upload_dir=upload_dir,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings.from_env()
