"""WP-48: Shared file upload/download security utilities.

Provides strict path-traversal defense, Content-Disposition filename sanitization
(CRLF / quote / separator stripping), size caps, extension allowlists, and magic-byte
content validation for all tenant document storage paths.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

FORBIDDEN_EXTENSIONS = frozenset({
    ".exe", ".bat", ".cmd", ".sh", ".ps1", ".js", ".mjs", ".php", ".py", ".rb", ".dll", ".scr", ".vbs", ".html", ".htm", ".svg",
})
DEFAULT_ALLOWED_EXTENSIONS = frozenset({
    ".pdf", ".png", ".jpg", ".jpeg", ".csv", ".txt", ".xlsx", ".docx",
})
DEFAULT_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB

_UNSAFE_FILENAME_RE = re.compile(r'[\r\n\x00-\x1f\x7f"\\/:*?<>|]+')


class FileSecurityError(ValueError):
    """Raised when an uploaded file or download path violates security policy."""


def sanitize_download_filename(filename: str | None, fallback: str = "document.bin") -> str:
    """Produce a safe ASCII/UTF-8 download filename free of CRLF, quotes, or path separators."""
    raw = (filename or "").strip()
    if not raw:
        return fallback
    base = raw.replace("\\", "/").split("/")[-1]
    clean = _UNSAFE_FILENAME_RE.sub("_", base).strip(". ")
    if not clean:
        return fallback
    return clean[:120]


def validate_upload_file(
    filename: str | None,
    data: bytes,
    *,
    allowed_extensions: frozenset[str] = DEFAULT_ALLOWED_EXTENSIONS,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> dict[str, object]:
    """Validate uploaded bytes and metadata against security constraints."""
    if not data:
        raise FileSecurityError("Uploaded file is empty.")
    if len(data) > max_bytes:
        raise FileSecurityError(f"Uploaded file exceeds maximum allowed size ({max_bytes} bytes).")

    safe_name = sanitize_download_filename(filename)
    suffix = Path(safe_name).suffix.lower()
    if not suffix or suffix in FORBIDDEN_EXTENSIONS or suffix not in allowed_extensions:
        raise FileSecurityError(f"Unsupported or disallowed file extension '{suffix or '(none)'}'.")

    # Reject executable/script disguises (e.g. "report.exe.pdf")
    parts = safe_name.lower().split(".")
    if len(parts) > 2 and any(f".{p}" in FORBIDDEN_EXTENSIONS for p in parts[1:-1]):
        raise FileSecurityError("File rejected: contains disallowed embedded executable extension.")

    # Basic magic-byte integrity checks for binary document formats
    if suffix == ".pdf" and not data.startswith(b"%PDF-"):
        raise FileSecurityError("File content does not match PDF signature.")
    if suffix == ".png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise FileSecurityError("File content does not match PNG signature.")
    if suffix in (".jpg", ".jpeg") and not data.startswith(b"\xff\xd8\xff"):
        raise FileSecurityError("File content does not match JPEG signature.")

    return {
        "safe_filename": safe_name,
        "extension": suffix,
        "size_bytes": len(data),
        "sha256_hash": hashlib.sha256(data).hexdigest(),
    }


def resolve_safe_tenant_path(base_dir: Path, storage_key: str) -> Path:
    """Resolve storage_key strictly inside base_dir, blocking traversal or symlinks escaping root."""
    if not storage_key or "\x00" in storage_key or storage_key.startswith(("/", "\\")):
        raise FileSecurityError("Invalid storage key.")
    root = base_dir.resolve()
    candidate = (root / storage_key).resolve()
    if not candidate.is_relative_to(root):
        raise FileSecurityError("Path traversal blocked.")
    return candidate
