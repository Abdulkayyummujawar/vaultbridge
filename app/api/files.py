"""File metadata, listing, trash, chunk fetch, and streaming download."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from app.core.deps import CurrentUser, SessionDep
from app.core.errors import BadRequest, Conflict, NotFound
from app.providers import get_provider
from app.schemas.storage import FileListOut, FileOut
from app.services import files as files_service
from app.services.streaming import iter_file_bytes, parse_range

router = APIRouter(prefix="/files", tags=["files"])


def _uid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise BadRequest("id must be a UUID", code="bad_id") from exc


@router.get("", response_model=FileListOut)
async def list_files(
    db: SessionDep,
    user: CurrentUser,
    trash: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> FileListOut:
    return await files_service.list_files(db, user.id, trash=trash, limit=limit, offset=offset)


@router.get("/{file_id}", response_model=FileOut)
async def get_file(file_id: str, db: SessionDep, user: CurrentUser) -> FileOut:
    file = await files_service.get_file(db, _uid(file_id), user.id)
    return FileOut(
        id=str(file.id),
        size=file.size,
        chunk_count=file.chunk_count,
        chunk_size=file.chunk_size,
        status=file.status,
        created_at=file.created_at,
        deleted_at=file.deleted_at,
    )


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(file_id: str, db: SessionDep, user: CurrentUser) -> None:
    await files_service.soft_delete(db, _uid(file_id), user.id)


@router.post("/{file_id}/restore", response_model=FileOut)
async def restore_file(file_id: str, db: SessionDep, user: CurrentUser) -> FileOut:
    file = await files_service.restore(db, _uid(file_id), user.id)
    return FileOut(
        id=str(file.id),
        size=file.size,
        chunk_count=file.chunk_count,
        chunk_size=file.chunk_size,
        status=file.status,
        created_at=file.created_at,
        deleted_at=file.deleted_at,
    )


@router.get("/{file_id}/chunks/{index}")
async def get_chunk(
    file_id: str, index: int, db: SessionDep, user: CurrentUser
) -> Response:
    """Fetch a single encrypted chunk (raw ciphertext bytes)."""
    chunk = await files_service.get_chunk(db, _uid(file_id), index, user.id)
    if not chunk.provider_file_id:
        raise NotFound("Chunk unavailable")
    provider = get_provider(chunk.provider)
    data = await provider.download_chunk(chunk.provider_file_id)
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="chunk-{index}.bin"',
            "X-Chunk-Index": str(index),
        },
    )


def _stream_response(
    chunks: list[tuple[int, int, str]],
    fetch,
    rng,
    total_size: int,
    chunk_size: int,
) -> StreamingResponse:
    body_len = rng.length if rng else total_size
    start = rng.start if rng else 0
    end = rng.end if rng else total_size - 1
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(body_len),
        "Content-Disposition": 'attachment; filename="file.bin"',
    }
    status_code = 200
    if rng is not None:
        status_code = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{total_size}"
    return StreamingResponse(
        iter_file_bytes(chunks, fetch, rng, chunk_size),
        status_code=status_code,
        media_type="application/octet-stream",
        headers=headers,
    )


@router.get("/{file_id}/download")
async def download(
    file_id: str, request: Request, db: SessionDep, user: CurrentUser
) -> StreamingResponse:
    """Stream the encrypted file with HTTP Range support."""
    file = await files_service.get_file(db, _uid(file_id), user.id)
    if file.deleted_at is not None:
        raise Conflict("File is in trash", code="file_trashed")
    chunks = await files_service.list_stored_chunks(db, file)
    plan = files_service.chunk_plan(chunks, file.chunk_size)
    if not plan:
        raise NotFound("File has no stored chunks")

    rng = parse_range(request.headers.get("range"), file.size)
    provider = get_provider()

    async def fetch(provider_file_id: str) -> bytes:
        return await provider.download_chunk(provider_file_id)

    return _stream_response(plan, fetch, rng, file.size, file.chunk_size)
