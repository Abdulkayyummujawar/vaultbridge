"""File listing, metadata, soft-delete (trash) and restore."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound
from app.models.base import ChunkStatus, FileStatus
from app.models.file import Chunk, File
from app.schemas.storage import FileListOut, FileOut


def _to_out(file: File) -> FileOut:
    return FileOut(
        id=str(file.id),
        size=file.size,
        chunk_count=file.chunk_count,
        chunk_size=file.chunk_size,
        status=file.status,
        created_at=file.created_at,
        deleted_at=file.deleted_at,
    )


async def list_files(
    db: AsyncSession, owner_id: uuid.UUID, *, trash: bool = False, limit: int = 100, offset: int = 0
) -> FileListOut:
    if trash:
        condition = File.deleted_at.is_not(None)
    else:
        condition = File.deleted_at.is_(None)
    base = select(File).where(File.owner_id == owner_id, condition)
    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = list(
        (await db.execute(base.order_by(File.created_at.desc()).limit(limit).offset(offset)))
        .scalars()
        .all()
    )
    return FileListOut(items=[_to_out(f) for f in rows], total=total)


async def get_file(db: AsyncSession, file_id: uuid.UUID, owner_id: uuid.UUID) -> File:
    file = await db.get(File, file_id)
    if file is None or file.owner_id != owner_id:
        raise NotFound("File not found")
    return file


async def get_chunk(db: AsyncSession, file_id: uuid.UUID, index: int, owner_id: uuid.UUID) -> Chunk:
    file = await get_file(db, file_id, owner_id)
    if file.status not in (FileStatus.READY,):
        raise Conflict(f"File is {file.status.value}", code="file_not_ready")
    stmt = select(Chunk).where(Chunk.file_id == file.id, Chunk.index == index)
    chunk = (await db.execute(stmt)).scalar_one_or_none()
    if chunk is None or chunk.status != ChunkStatus.STORED:
        raise NotFound("Chunk not found")
    return chunk


async def list_stored_chunks(db: AsyncSession, file: File) -> list[Chunk]:
    stmt = select(Chunk).where(Chunk.file_id == file.id).order_by(Chunk.index)
    return list((await db.execute(stmt)).scalars().all())


def chunk_plan(chunks: list[Chunk], chunk_size: int) -> list[tuple[int, int, str]]:
    """(index, file_offset, provider_file_id) for STORED chunks, in order."""
    plan: list[tuple[int, int, str]] = []
    for chunk in chunks:
        if chunk.status != ChunkStatus.STORED or not chunk.provider_file_id:
            continue
        plan.append((chunk.index, chunk.index * chunk_size, chunk.provider_file_id))
    return plan


async def soft_delete(db: AsyncSession, file_id: uuid.UUID, owner_id: uuid.UUID) -> File:
    file = await get_file(db, file_id, owner_id)
    if file.deleted_at is not None:
        return file
    if file.status not in (FileStatus.READY, FileStatus.FAILED):
        raise Conflict(f"File is {file.status.value}, cannot delete", code="file_busy")
    file.status = FileStatus.DELETED
    file.deleted_at = datetime.now(UTC)
    await db.commit()
    return file


async def restore(db: AsyncSession, file_id: uuid.UUID, owner_id: uuid.UUID) -> File:
    file = await get_file(db, file_id, owner_id)
    if file.deleted_at is None:
        raise Conflict("File is not in trash", code="not_trashed")
    file.deleted_at = None
    # Restored files are READY if their chunks all survived.
    stmt = select(Chunk).where(Chunk.file_id == file.id, Chunk.status != ChunkStatus.STORED)
    remaining = (await db.execute(stmt)).scalars().all()
    file.status = FileStatus.READY if not remaining else FileStatus.FAILED
    await db.commit()
    return file


async def purge_now(db: AsyncSession, file_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    """Immediately schedule a trashed file for purge (skips retention)."""
    file = await get_file(db, file_id, owner_id)
    if file.deleted_at is None:
        raise Conflict("File is not in trash", code="not_trashed")
    # Push the deletion timestamp far enough back to be eligible at next sweep.
    file.deleted_at = datetime(1970, 1, 1, tzinfo=UTC)
    await db.commit()
