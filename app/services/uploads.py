"""Upload lifecycle: init, accept chunk, status (resume), complete.

State machine (files.status):
  uploading  -> chunks accepted to staging (status PENDING)
  assembling -> worker pushing staged chunks to provider
  ready      -> all chunks STORED at provider
  failed     -> a chunk exhausted retries
  deleted    -> soft-deleted to trash

Chunk rows are created up front as PENDING so ``status`` is always a complete
map of index -> state; a received chunk is one whose staged file exists and
whose row is at least PENDING.
"""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import (
    BadRequest,
    Conflict,
    NotFound,
    PayloadTooLarge,
    UnprocessableEntity,
)
from app.models.base import ChunkStatus, FileStatus
from app.models.file import Chunk, File
from app.schemas.storage import (
    ChunkAckOut,
    ChunkStatusOut,
    UploadCompleteOut,
    UploadInitOut,
    UploadInitRequest,
    UploadStatusOut,
)
from app.services import staging


def _b64(value: str | None, field: str) -> bytes | None:
    if value is None:
        return None
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise UnprocessableEntity(f"{field} must be valid base64") from exc


def _validate_geometry(size: int, chunk_count: int, chunk_size: int) -> None:
    if chunk_size <= 0 or chunk_size > settings.max_chunk_bytes:
        raise BadRequest(
            f"chunk_size must be between 1 and {settings.max_chunk_bytes}", code="bad_chunk_size"
        )
    if chunk_count < 1:
        raise BadRequest("chunk_count must be >= 1")
    if size > chunk_count * chunk_size:
        raise BadRequest("size exceeds chunk_count * chunk_size", code="bad_geometry")


def chunk_length(size: int, chunk_size: int, index: int) -> int:
    """Byte length of chunk ``index`` for a file of ``size`` bytes.

    Full ``chunk_size`` for every chunk except possibly the last, which holds
    the remainder (and is a full chunk when size is an exact multiple).
    """
    remaining = size - chunk_size * index
    return max(0, min(chunk_size, remaining))


async def init_upload(db: AsyncSession, owner_id: uuid.UUID, payload: UploadInitRequest) -> UploadInitOut:
    try:
        file_id = uuid.UUID(payload.id)
    except ValueError as exc:
        raise BadRequest("id must be a UUID", code="bad_id") from exc

    _validate_geometry(payload.size, payload.chunk_count, payload.chunk_size)

    existing = await db.get(File, file_id)
    if existing is not None:
        if existing.owner_id != owner_id:
            raise Conflict("Upload id already in use", code="upload_exists")
        # Idempotent re-init: return current state without clobbering chunks.
        return UploadInitOut(
            upload_id=str(existing.id),
            file_id=str(existing.id),
            chunk_size=existing.chunk_size,
            chunk_count=existing.chunk_count,
            status=existing.status,
        )

    file = File(
        id=file_id,
        owner_id=owner_id,
        size=payload.size,
        chunk_count=payload.chunk_count,
        chunk_size=payload.chunk_size,
        status=FileStatus.UPLOADING,
        wrapped_file_key=_b64(payload.wrapped_file_key, "wrapped_file_key") or b"",
        wrapped_file_key_nonce=_b64(payload.wrapped_file_key_nonce, "wrapped_file_key_nonce") or b"",
        ciphertext_checksum=_b64(payload.ciphertext_checksum, "ciphertext_checksum"),
        created_at=datetime.now(UTC),
    )
    db.add(file)
    # Flush the parent first so chunk inserts satisfy the FK on PostgreSQL.
    await db.flush()
    # Pre-create every chunk row as PENDING for a complete status map.
    for index in range(payload.chunk_count):
        db.add(
            Chunk(
                file_id=file_id,
                index=index,
                size=chunk_length(payload.size, payload.chunk_size, index),
                provider=settings.default_provider,
                status=ChunkStatus.PENDING,
            )
        )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        # Lost a race on the same id; treat as idempotent conflict.
        raise Conflict("Upload id already in use", code="upload_exists") from None

    return UploadInitOut(
        upload_id=str(file_id),
        file_id=str(file_id),
        chunk_size=payload.chunk_size,
        chunk_count=payload.chunk_count,
        status=FileStatus.UPLOADING,
    )


async def _get_owned_file(db: AsyncSession, upload_id: uuid.UUID, owner_id: uuid.UUID) -> File:
    file = await db.get(File, upload_id)
    if file is None or file.owner_id != owner_id:
        raise NotFound("Upload not found")
    return file


async def accept_chunk(
    db: AsyncSession, upload_id: uuid.UUID, index: int, owner_id: uuid.UUID, data: bytes
) -> ChunkAckOut:
    file = await _get_owned_file(db, upload_id, owner_id)
    if file.status not in (FileStatus.UPLOADING,):
        raise Conflict(f"Upload is {file.status.value}, cannot accept chunks", code="upload_closed")
    if index < 0 or index >= file.chunk_count:
        raise BadRequest("chunk index out of range", code="bad_chunk_index")
    if len(data) > settings.max_chunk_bytes:
        raise PayloadTooLarge("Chunk exceeds maximum size")

    stmt = select(Chunk).where(Chunk.file_id == upload_id, Chunk.index == index)
    chunk = (await db.execute(stmt)).scalar_one_or_none()
    if chunk is None:
        raise NotFound("Chunk slot not found")
    if chunk.status in (ChunkStatus.UPLOADING, ChunkStatus.STORED):
        # Already pushed (or being pushed): accept idempotently, don't rewrite.
        return ChunkAckOut(index=index, status=chunk.status, size=chunk.size)

    # Expected size (last chunk may be short).
    expected = chunk_length(file.size, file.chunk_size, index)
    if len(data) != expected:
        raise BadRequest(
            f"chunk {index} expected {expected} bytes, got {len(data)}", code="chunk_size_mismatch"
        )

    path, digest = staging.write_chunk(upload_id, index, data)
    chunk.staged_path = str(path)
    chunk.size = len(data)
    chunk.checksum = digest
    chunk.status = ChunkStatus.PENDING
    chunk.attempts = 0
    chunk.last_error = None
    await db.commit()
    return ChunkAckOut(index=index, status=chunk.status, size=chunk.size)


async def get_status(db: AsyncSession, upload_id: uuid.UUID, owner_id: uuid.UUID) -> UploadStatusOut:
    file = await _get_owned_file(db, upload_id, owner_id)
    stmt = select(Chunk).where(Chunk.file_id == upload_id).order_by(Chunk.index)
    chunks = list((await db.execute(stmt)).scalars().all())
    received = {c.index for c in chunks if c.status != ChunkStatus.PENDING or c.staged_path}
    missing = [c.index for c in chunks if c.index not in received]
    return UploadStatusOut(
        upload_id=str(upload_id),
        file_id=str(upload_id),
        status=file.status,
        chunk_size=file.chunk_size,
        chunk_count=file.chunk_count,
        chunks=[
            ChunkStatusOut(
                index=c.index,
                status=c.status,
                size=c.size,
                received=c.index in received,
            )
            for c in chunks
        ],
        missing=missing,
    )


async def complete_upload(
    db: AsyncSession, upload_id: uuid.UUID, owner_id: uuid.UUID
) -> UploadCompleteOut:
    file = await _get_owned_file(db, upload_id, owner_id)
    if file.status == FileStatus.READY:
        return UploadCompleteOut(file_id=str(upload_id), status=FileStatus.READY)
    if file.status not in (FileStatus.UPLOADING, FileStatus.ASSEMBLING):
        raise Conflict(f"Upload is {file.status.value}", code="upload_closed")

    stmt = select(Chunk).where(Chunk.file_id == upload_id)
    chunks = list((await db.execute(stmt)).scalars().all())
    missing = [c.index for c in chunks if c.status == ChunkStatus.PENDING and not c.staged_path]
    if missing:
        raise Conflict(
            "Upload incomplete", code="upload_incomplete", details={"missing": missing}
        )

    file.status = FileStatus.ASSEMBLING
    await db.commit()

    if settings.inline_assembly:
        # Local/dev mode: push staged chunks now instead of waiting for a
        # broker + worker, so the upload completes within the request.
        from app.workers.tasks import assemble_upload_core

        await assemble_upload_core(db, upload_id)
        await db.refresh(file)
        return UploadCompleteOut(file_id=str(upload_id), status=file.status)

    task_id: str | None = None
    try:
        from app.workers.tasks import assemble_upload

        task = assemble_upload.delay(str(upload_id))
        task_id = task.id
    except Exception:  # noqa: BLE001 - broker may be down; worker/beat retries
        from app.core.logging import get_logger

        get_logger("vaultbridge.uploads").warning(
            "assemble_dispatch_failed", extra={"file_id": str(upload_id)}
        )

    return UploadCompleteOut(file_id=str(upload_id), status=FileStatus.ASSEMBLING, task_id=task_id)


async def cancel_upload(db: AsyncSession, upload_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    """Abort an in-flight upload and drop staged bytes."""
    file = await _get_owned_file(db, upload_id, owner_id)
    if file.status == FileStatus.READY:
        raise Conflict("Cannot cancel a completed upload", code="upload_ready")
    await db.execute(
        update(File).where(File.id == upload_id).values(status=FileStatus.FAILED, deleted_at=datetime.now(UTC))
    )
    await db.commit()
    staging.remove_upload(upload_id)
