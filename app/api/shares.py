"""Share link endpoints: owner management + public gated access."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import StreamingResponse

from app.core.deps import CurrentUser, SessionDep
from app.core.errors import BadRequest, Conflict, NotFound
from app.models.base import FileStatus
from app.models.file import File
from app.providers import get_provider
from app.schemas.storage import (
    ShareCreateRequest,
    ShareListOut,
    ShareOut,
    SharePublicInfo,
    ShareUnlockOut,
    ShareUnlockRequest,
)
from app.services import files as files_service
from app.services import shares as shares_service
from app.services.streaming import iter_file_bytes, parse_range

router = APIRouter(prefix="/shares", tags=["shares"])


def _uid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise BadRequest("id must be a UUID", code="bad_id") from exc


# --- Owner management ----------------------------------------------------

@router.post("", response_model=ShareOut, status_code=status.HTTP_201_CREATED)
async def create_share(payload: ShareCreateRequest, db: SessionDep, user: CurrentUser) -> ShareOut:
    return await shares_service.create_share(db, user.id, payload)


@router.get("", response_model=ShareListOut)
async def list_shares(db: SessionDep, user: CurrentUser) -> ShareListOut:
    return await shares_service.list_shares(db, user.id)


@router.delete("/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_share(share_id: str, db: SessionDep, user: CurrentUser) -> None:
    await shares_service.revoke_share(db, _uid(share_id), user.id)


# --- Public access -------------------------------------------------------

@router.get("/public/{token}", response_model=SharePublicInfo)
async def public_info(token: str, db: SessionDep) -> SharePublicInfo:
    return await shares_service.get_public_info(db, token)


@router.post("/public/{token}/unlock", response_model=ShareUnlockOut)
async def unlock(token: str, payload: ShareUnlockRequest, db: SessionDep) -> ShareUnlockOut:
    return await shares_service.unlock_share(db, token, payload.password)


async def _shared_file_plan(db, token: str):
    share = await shares_service.check_share_access(db, token)
    file = await db.get(File, share.file_id)
    if file is None or file.deleted_at is not None:
        raise NotFound("File not found")
    if file.status != FileStatus.READY:
        raise Conflict(f"File is {file.status.value}", code="file_not_ready")
    chunks = await files_service.list_stored_chunks(db, file)
    return file, files_service.chunk_plan(chunks, file.chunk_size)


@router.get("/public/{token}/chunks/{index}")
async def public_chunk(token: str, index: int, db: SessionDep):
    share = await shares_service.check_share_access(db, token)
    file = await db.get(File, share.file_id)
    if file is None:
        raise NotFound("File not found")
    chunk = await files_service.get_chunk(db, file.id, index, file.owner_id)
    if not chunk.provider_file_id:
        raise NotFound("Chunk unavailable")
    provider = get_provider(chunk.provider)
    data = await provider.download_chunk(chunk.provider_file_id)
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="chunk-{index}.bin"'},
    )


@router.get("/public/{token}/download")
async def public_download(token: str, request: Request, db: SessionDep) -> StreamingResponse:
    file, plan = await _shared_file_plan(db, token)
    if not plan:
        raise NotFound("File has no stored chunks")
    rng = parse_range(request.headers.get("range"), file.size)
    provider = get_provider()

    async def fetch(provider_file_id: str) -> bytes:
        return await provider.download_chunk(provider_file_id)

    body_len = rng.length if rng else file.size
    start = rng.start if rng else 0
    end = rng.end if rng else file.size - 1
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(body_len),
        "Content-Disposition": 'attachment; filename="shared.bin"',
    }
    status_code = 200
    if rng is not None:
        status_code = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{file.size}"
    return StreamingResponse(
        iter_file_bytes(plan, fetch, rng, file.chunk_size),
        status_code=status_code,
        media_type="application/octet-stream",
        headers=headers,
    )
