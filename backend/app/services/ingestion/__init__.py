"""Unified Multi-Format Ingestion Gateway package."""

from .gateway import SUPPORTED_EXTENSIONS, ingest_attachment
from .store import (
    MAX_ATTACHMENT_BYTES,
    MAX_TOTAL_CACHE_BYTES,
    AttachmentAccessError,
    AttachmentNotFoundError,
    AttachmentRejectedError,
    IngestedAttachmentSummary,
    cache_stats,
    cleanup_store,
    get_attachment_summary,
    get_attachments_for_user,
    read_attachment_bytes,
    save_attachment,
)

__all__ = [
    "AttachmentAccessError",
    "AttachmentNotFoundError",
    "AttachmentRejectedError",
    "IngestedAttachmentSummary",
    "MAX_ATTACHMENT_BYTES",
    "MAX_TOTAL_CACHE_BYTES",
    "SUPPORTED_EXTENSIONS",
    "cache_stats",
    "cleanup_store",
    "get_attachment_summary",
    "get_attachments_for_user",
    "ingest_attachment",
    "read_attachment_bytes",
    "save_attachment",
]
