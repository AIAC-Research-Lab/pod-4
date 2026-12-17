"""Document storage abstraction, temporary local storage, and Supabase Storage backend.

IMPORTANT: LocalTemporaryStorage is strictly for local development and testing.
Uploaded files are stored temporarily outside the public frontend directory
(under backend/tmp/uploads) and are NOT durable production persistence.
Production deployments should use Supabase Storage via SupabaseDocumentStorage.
"""

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.core.config import Settings
from app.core.exceptions import (
    DocumentTooLargeError,
    DocumentValidationError,
    MediClaimError,
    UnsupportedDocumentTypeError,
)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")

_MAGIC_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF-",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
}

_EXT_TO_MIME: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


@dataclass(frozen=True)
class StoredDocumentResult:
    """Metadata returned after persisting an uploaded document."""

    safe_file_name: str
    storage_bucket: str
    storage_path: str
    mime_type: str
    size_bytes: int
    storage_mode: str
    file_hash: str = ""


def compute_sha256(content: bytes) -> str:
    """Return the lowercase SHA-256 hex digest of raw document bytes."""
    return hashlib.sha256(content).hexdigest()


class DocumentStorageBackend(Protocol):
    """Storage interface compatible with local temporary files and Supabase Storage."""

    def save_document(
        self,
        *,
        claim_id: UUID,
        original_filename: str | None,
        content_type: str | None,
        content: bytes,
    ) -> StoredDocumentResult:
        ...

    def read_document(
        self,
        storage_path: str,
        *,
        storage_bucket: str | None = None,
    ) -> bytes:
        ...


def sanitize_filename(original_filename: str | None) -> tuple[str, str]:
    """Return a safe filename and lowercase extension, rejecting invalid names."""
    if not original_filename:
        raise DocumentValidationError("Uploaded file must include a valid filename.")

    base_name = Path(original_filename).name.strip()
    if not base_name or base_name in {".", ".."}:
        raise DocumentValidationError("Uploaded filename is invalid.")

    suffix = Path(base_name).suffix.lower()
    stem = Path(base_name).stem
    safe_stem = _SAFE_NAME_RE.sub("_", stem).strip("._-") or "document"
    safe_name = f"{safe_stem[:80]}{suffix}"
    return safe_name, suffix


def validate_uploaded_document(
    *,
    original_filename: str | None,
    content_type: str | None,
    content: bytes,
    settings: Settings,
) -> tuple[str, str]:
    """Validate extension, MIME type, magic signature, and file size without executing bytes."""
    if not content:
        raise DocumentValidationError("Uploaded file is empty.")

    if len(content) > settings.max_upload_size_bytes:
        raise DocumentTooLargeError(settings.max_upload_size_mb)

    safe_name, suffix = sanitize_filename(original_filename)
    if suffix not in settings.allowed_upload_extensions:
        allowed = ", ".join(settings.allowed_upload_extensions)
        raise UnsupportedDocumentTypeError(
            f"Unsupported file extension '{suffix or 'none'}'. Allowed: {allowed}."
        )

    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()
    expected_mime = _EXT_TO_MIME[suffix]
    if normalized_mime and normalized_mime not in settings.allowed_upload_mime_types:
        raise UnsupportedDocumentTypeError(
            f"Unsupported content type '{normalized_mime}'."
        )

    if normalized_mime and normalized_mime != expected_mime:
        raise UnsupportedDocumentTypeError(
            f"Content type '{normalized_mime}' does not match file extension '{suffix}'."
        )

    valid_signatures = _MAGIC_SIGNATURES[suffix]
    if not any(content.startswith(sig) for sig in valid_signatures):
        raise UnsupportedDocumentTypeError(
            f"File contents do not match a valid {suffix.lstrip('.').upper()} signature."
        )

    return safe_name, expected_mime


class LocalTemporaryStorage:
    """Stores validated uploads temporarily on local disk outside frontend/.

    Not for production persistence: replaced by Supabase Storage when enabled.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._base_dir = settings.local_upload_dir.resolve()

    def save_document(
        self,
        *,
        claim_id: UUID,
        original_filename: str | None,
        content_type: str | None,
        content: bytes,
    ) -> StoredDocumentResult:
        safe_name, mime_type = validate_uploaded_document(
            original_filename=original_filename,
            content_type=content_type,
            content=content,
            settings=self._settings,
        )

        claim_dir = (self._base_dir / str(claim_id)).resolve()
        if self._base_dir not in claim_dir.parents:
            raise DocumentValidationError("Resolved upload path is invalid.")

        claim_dir.mkdir(parents=True, exist_ok=True)
        unique_name = f"{uuid4().hex}_{safe_name}"
        target_path = (claim_dir / unique_name).resolve()
        if target_path.parent != claim_dir:
            raise DocumentValidationError("Resolved upload file path is invalid.")

        target_path.write_bytes(content)

        return StoredDocumentResult(
            safe_file_name=safe_name,
            storage_bucket="local-temporary",
            storage_path=str(Path(str(claim_id)) / unique_name).replace("\\", "/"),
            mime_type=mime_type,
            size_bytes=len(content),
            storage_mode="local_temporary",
            file_hash=compute_sha256(content),
        )

    def read_document(
        self,
        storage_path: str,
        *,
        storage_bucket: str | None = None,
    ) -> bytes:
        """Read bytes for a previously stored local document safely."""
        if storage_bucket is not None and storage_bucket != "local-temporary":
            raise DocumentValidationError(
                f"Unsupported storage bucket '{storage_bucket}'."
            )

        if not storage_path or not storage_path.strip() or "\x00" in storage_path:
            raise DocumentValidationError("Storage path is invalid.")

        relative_path = Path(storage_path)
        if (
            relative_path.is_absolute()
            or relative_path.drive
            or relative_path.root
            or relative_path.anchor
            or ".." in relative_path.parts
        ):
            raise DocumentValidationError(
                "Storage path must be a relative path without traversal."
            )

        try:
            resolved_path = (self._base_dir / relative_path).resolve()
        except (OSError, ValueError) as exc:
            raise DocumentValidationError("Resolved document path is invalid.") from exc

        if self._base_dir not in resolved_path.parents:
            raise DocumentValidationError(
                "Resolved document path escapes base directory."
            )

        if not resolved_path.exists():
            raise DocumentValidationError("Requested document file was not found.")

        if not resolved_path.is_file():
            raise DocumentValidationError(
                "Requested document path is not a regular file."
            )

        return resolved_path.read_bytes()


class SupabaseDocumentStorage:
    """Durable object storage backend backed by Supabase Storage."""

    def __init__(self, settings: Settings, *, client: Any | None = None) -> None:
        self._settings = settings
        self._bucket = settings.supabase_storage_bucket.strip() or "claim-documents"
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            from app.database.supabase_repository import create_supabase_client

            self._client = create_supabase_client(self._settings)
        return self._client

    @staticmethod
    def _normalize_storage_path(storage_path: str) -> str:
        cleaned = storage_path.strip().lstrip("/")
        if not cleaned or "\x00" in cleaned or ".." in Path(cleaned).parts:
            raise DocumentValidationError("Invalid Supabase storage path.")
        return cleaned

    def save_document(
        self,
        *,
        claim_id: UUID,
        original_filename: str | None,
        content_type: str | None,
        content: bytes,
    ) -> StoredDocumentResult:
        safe_name, mime_type = validate_uploaded_document(
            original_filename=original_filename,
            content_type=content_type,
            content=content,
            settings=self._settings,
        )
        file_hash = compute_sha256(content)
        storage_path = f"{claim_id}/{uuid4().hex}_{safe_name}"

        try:
            client = self._get_client()
            client.storage.from_(self._bucket).upload(
                path=storage_path,
                file=content,
                file_options={"content-type": mime_type, "upsert": "false"},
            )
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to upload document to Supabase Storage: {exc}",
                status_code=502,
                error_code="supabase_storage_error",
            ) from exc

        return StoredDocumentResult(
            safe_file_name=safe_name,
            storage_bucket=self._bucket,
            storage_path=storage_path,
            mime_type=mime_type,
            size_bytes=len(content),
            storage_mode="supabase_storage",
            file_hash=file_hash,
        )

    def read_document(
        self,
        storage_path: str,
        *,
        storage_bucket: str | None = None,
    ) -> bytes:
        """Download raw document bytes from Supabase Storage."""
        target_bucket = storage_bucket or self._bucket
        if target_bucket != self._bucket:
            raise DocumentValidationError(
                f"Unsupported storage bucket '{target_bucket}'."
            )
        normalized_path = self._normalize_storage_path(storage_path)
        try:
            client = self._get_client()
            payload = client.storage.from_(target_bucket).download(normalized_path)
        except MediClaimError:
            raise
        except Exception as exc:
            raise MediClaimError(
                f"Failed to download document '{normalized_path}' from Supabase Storage: {exc}",
                status_code=502,
                error_code="supabase_storage_error",
            ) from exc

        if not isinstance(payload, (bytes, bytearray)):
            raise MediClaimError(
                "Supabase Storage returned unexpected non-bytes payload.",
                status_code=502,
                error_code="supabase_storage_error",
            )
        return bytes(payload)
