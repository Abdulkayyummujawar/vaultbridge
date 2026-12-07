"""Celery tasks: chunk assembly, provider push, trash purge, sweeps.

The real logic lives in ``async`` core functions that accept a session. The
Celery task wrappers own a fresh engine + event loop (a worker process cannot
share the web process's loop) and simply drive the same async cores, which
also makes the cores unit-testable without a broker.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.models.base import ChunkStatus, FileStatus
from app.models.file import Chunk, File
from app.models.manifest import TrashPurgeQueue
from app.providers import close_providers, get_provider
from app.providers.base import ProviderRateLimited, ProviderUnavailable, ProviderUploadResult
from app.providers.telegram import retry_async
from app.services import staging
from app.workers.celery_app import celery_app

configure_logging(settings.log_level, json_logs=True)
logger = get_logger("vaultbridge.worker")


def _make_session_factory():
    engine = create_async_engine(
        settings.sqlalchemy_url, pool_pre_ping=True, pool_size=5, max_overflow=5
    )
    return engine, async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


_engine, Session = _make_session_factory()


# --- Async cores ----------------------------------------------------------

async def push_one_chunk(db: AsyncSession, chunk: Chunk) -> ProviderUploadResult:
    """Push a single chunk to its provider and record the handle."""
    if chunk.status == ChunkStatus.STORED:
        return ProviderUploadResult(provider_file_id=chunk.provider_file_id or "")
    if not chunk.staged_path:
        raise RuntimeError(f"chunk {chunk.index} has no staged bytes")

    data = staging.read_chunk(chunk.staged_path)  # load once; retry the network only
    provider = get_provider(chunk.provider)

    chunk.status = ChunkStatus.UPLOADING
    chunk.attempts += 1
    await db.commit()

    async def _do_upload() -> ProviderUploadResult:
        return await provider.upload_chunk(
            data, index=chunk.index, filename=f"{chunk.file_id}-{chunk.index:05d}.bin"
        )

    try:
        result = await retry_async(
            _do_upload,
            max_attempts=settings.telegram_max_retries,
            on_attempt=lambda attempt, exc: logger.warning(
                "chunk_push_retry",
                extra={"file_id": str(chunk.file_id), "index": chunk.index, "attempt": attempt},
            ),
        )
    except (ProviderRateLimited, ProviderUnavailable) as exc:
        chunk.status = ChunkStatus.FAILED
        chunk.last_error = str(exc)[:500]
        await db.commit()
        raise

    chunk.provider_file_id = result.provider_file_id
    chunk.provider_message_id = result.provider_message_id
    chunk.status = ChunkStatus.STORED
    chunk.last_error = None
    await db.commit()

    if chunk.staged_path:
        staging.remove_chunk(chunk.staged_path)
        chunk.staged_path = None
        await db.commit()
    return result


async def assemble_upload_core(db: AsyncSession, file_id: uuid.UUID) -> str:
    """Push all staged chunks for an upload, then flip the file to READY."""
    file = await db.get(File, file_id)
    if file is None:
        return "missing"
    if file.status in (FileStatus.READY, FileStatus.DELETED):
        return file.status.value

    stmt = select(Chunk).where(Chunk.file_id == file.id).order_by(Chunk.index)
    chunks = list((await db.execute(stmt)).scalars().all())

    failed: list[int] = []
    for chunk in chunks:
        if chunk.status == ChunkStatus.STORED:
            continue
        try:
            await push_one_chunk(db, chunk)
        except (ProviderRateLimited, ProviderUnavailable):
            failed.append(chunk.index)

    if failed:
        file.status = FileStatus.FAILED
        await db.commit()
        logger.warning("assemble_failed", extra={"file_id": str(file_id), "failed": failed})
        return FileStatus.FAILED.value

    file.status = FileStatus.READY
    await db.commit()
    staging.remove_upload(file.id)
    logger.info("assemble_ready", extra={"file_id": str(file_id)})
    return FileStatus.READY.value


async def purge_expired_trash_core(db: AsyncSession, *, now=None) -> dict[str, int]:
    from datetime import UTC, datetime

    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=settings.trash_retention_days)
    purged_files = purged_chunks = errors = 0

    stmt = select(File).where(
        File.status == FileStatus.DELETED,
        File.deleted_at.is_not(None),
        File.deleted_at < cutoff,
    )
    for file in (await db.execute(stmt)).scalars().all():
        chunk_stmt = select(Chunk).where(Chunk.file_id == file.id)
        for chunk in (await db.execute(chunk_stmt)).scalars().all():
            if chunk.provider_file_id:
                provider = get_provider(chunk.provider)
                try:
                    await retry_async(
                        lambda c=chunk: provider.delete_chunk(
                            c.provider_file_id or "", message_id=c.provider_message_id
                        ),
                        max_attempts=3,
                    )
                    purged_chunks += 1
                except Exception as exc:  # noqa: BLE001
                    errors += 1
                    logger.warning(
                        "purge_chunk_error",
                        extra={"file_id": str(file.id), "index": chunk.index, "error": str(exc)},
                    )
                    db.add(
                        TrashPurgeQueue(
                            file_id=file.id,
                            chunk_index=chunk.index,
                            provider=chunk.provider,
                            provider_file_id=chunk.provider_file_id,
                            provider_message_id=chunk.provider_message_id,
                        )
                    )
                    continue
            await db.execute(delete(Chunk).where(Chunk.id == chunk.id))
        await db.execute(delete(File).where(File.id == file.id))
        staging.remove_upload(file.id)
        purged_files += 1
    await db.commit()
    return {"files": purged_files, "chunks": purged_chunks, "errors": errors}


async def sweep_stuck_uploads_core(db: AsyncSession, *, now=None) -> dict[str, int]:
    from datetime import UTC, datetime

    now = now or datetime.now(UTC)
    redispatched = failed = drained = 0

    for file in (
        await db.execute(select(File).where(File.status == FileStatus.ASSEMBLING))
    ).scalars().all():
        assemble_upload.delay(str(file.id))
        redispatched += 1

    stale_cutoff = now - timedelta(hours=settings.upload_session_ttl_hours)
    for file in (
        await db.execute(
            select(File).where(File.status == FileStatus.UPLOADING, File.created_at < stale_cutoff)
        )
    ).scalars().all():
        file.status = FileStatus.FAILED
        file.deleted_at = now
        staging.remove_upload(file.id)
        failed += 1

    for item in (await db.execute(select(TrashPurgeQueue))).scalars().all():
        provider = get_provider(item.provider)
        try:
            await provider.delete_chunk(
                item.provider_file_id or "", message_id=item.provider_message_id
            )
            await db.execute(delete(TrashPurgeQueue).where(TrashPurgeQueue.id == item.id))
            drained += 1
        except Exception:  # noqa: BLE001
            item.attempts += 1
    await db.commit()
    return {"redispatched": redispatched, "failed": failed, "drained": drained}


# --- Celery task wrappers -------------------------------------------------

def _run(coro):
    return asyncio.run(coro)


@celery_app.task(name="app.workers.tasks.push_chunk", bind=True, max_retries=3)
def push_chunk(self, file_id: str, index: int) -> None:
    async def _main() -> None:
        async with Session() as db:
            stmt = select(Chunk).where(Chunk.file_id == uuid.UUID(file_id), Chunk.index == index)
            chunk = (await db.execute(stmt)).scalar_one_or_none()
            if chunk is not None:
                await push_one_chunk(db, chunk)

    try:
        _run(_main())
    except (ProviderRateLimited, ProviderUnavailable) as exc:
        raise self.retry(exc=exc, countdown=30 * (self.request.retries + 1)) from exc


@celery_app.task(name="app.workers.tasks.assemble_upload")
def assemble_upload(file_id: str) -> str:
    async def _main() -> str:
        async with Session() as db:
            return await assemble_upload_core(db, uuid.UUID(file_id))

    return _run(_main())


@celery_app.task(name="app.workers.tasks.purge_expired_trash")
def purge_expired_trash() -> dict[str, int]:
    async def _main() -> dict[str, int]:
        async with Session() as db:
            return await purge_expired_trash_core(db)

    return _run(_main())


@celery_app.task(name="app.workers.tasks.sweep_stuck_uploads")
def sweep_stuck_uploads() -> dict[str, int]:
    async def _main() -> dict[str, int]:
        async with Session() as db:
            return await sweep_stuck_uploads_core(db)

    return _run(_main())


@celery_app.task(name="app.workers.tasks.close_provider_clients")
def close_provider_clients() -> None:
    _run(close_providers())
