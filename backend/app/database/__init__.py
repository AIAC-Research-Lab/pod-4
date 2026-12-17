"""Database repository and document storage adapters."""

from app.database.repository import ClaimRepository, InMemoryClaimRepository
from app.database.storage import (
    DocumentStorageBackend,
    LocalTemporaryStorage,
    StoredDocumentResult,
    SupabaseDocumentStorage,
    compute_sha256,
)
from app.database.supabase_repository import (
    SupabaseClaimRepository,
    create_repository,
    create_storage_backend,
    create_supabase_client,
)

__all__ = [
    "ClaimRepository",
    "DocumentStorageBackend",
    "InMemoryClaimRepository",
    "LocalTemporaryStorage",
    "StoredDocumentResult",
    "SupabaseClaimRepository",
    "SupabaseDocumentStorage",
    "compute_sha256",
    "create_repository",
    "create_storage_backend",
    "create_supabase_client",
]
