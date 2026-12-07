"""Shared column mixins and enum types."""

from __future__ import annotations

import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


class UUIDPrimaryKeyMixin:
    """Client-visible opaque identifiers.

    ``files`` uses a client-chosen UUID (opaque id). Everything else is a
    server-generated UUID used only internally or for ordering.
    """

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    return [member.value for member in enum_cls]


class FileStatus(str, enum.Enum):
    UPLOADING = "uploading"   # chunks being accepted
    ASSEMBLING = "assembling"  # Celery pushing chunks to provider
    READY = "ready"            # all chunks stored at provider
    FAILED = "failed"
    DELETED = "deleted"        # soft-deleted (trash)


class ChunkStatus(str, enum.Enum):
    PENDING = "pending"        # accepted (staged) but not yet at provider
    UPLOADING = "uploading"    # being pushed to provider
    STORED = "stored"          # present at provider
    FAILED = "failed"          # gave up after retries


class ProviderName(str, enum.Enum):
    TELEGRAM = "telegram"
    LOCAL = "local"
