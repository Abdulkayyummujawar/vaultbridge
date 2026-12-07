"""Resumable upload endpoints (init, chunk PUT, status, complete, cancel)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Request, status

from app.core.deps import CurrentUser, SessionDep
from app.core.errors import BadRequest, PayloadTooLarge
from app.schemas.storage import (
    ChunkAckOut,
    UploadCompleteOut,
    UploadInitOut,
    UploadInitRequest,
    UploadStatusOut,
)
from app.services import uploads as uploads_service

router = APIRouter(prefix="/uploads", tags=["uploads"])


def _uid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise BadRequest("upload id must be a UUID", code="bad_id") from exc


@router.post("/init", response_model=UploadInitOut, status_code=status.HTTP_201_CREATED)
async def init_upload(payload: UploadInitRequest, db: SessionDep, user: CurrentUser) -> UploadInitOut:
    return await uploads_service.init_upload(db, user.id, payload)


@router.put("/{upload_id}/chunks/{index}", response_model=ChunkAckOut)
async def put_chunk(
    upload_id: str,
    index: int,
    request: Request,
    db: SessionDep,
    user: CurrentUser,
    body: Annotated[bytes, Body(media_type="application/octet-stream")],
) -> ChunkAckOut:
    from app.core.config import settings

    if len(body) > settings.max_chunk_bytes:
        raise PayloadTooLarge("Chunk exceeds maximum size")
    return await uploads_service.accept_chunk(db, _uid(upload_id), index, user.id, body)


@router.get("/{upload_id}/status", response_model=UploadStatusOut)
async def get_status(upload_id: str, db: SessionDep, user: CurrentUser) -> UploadStatusOut:
    return await uploads_service.get_status(db, _uid(upload_id), user.id)


@router.post("/{upload_id}/complete", response_model=UploadCompleteOut)
async def complete(upload_id: str, db: SessionDep, user: CurrentUser) -> UploadCompleteOut:
    return await uploads_service.complete_upload(db, _uid(upload_id), user.id)


@router.delete("/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel(upload_id: str, db: SessionDep, user: CurrentUser) -> None:
    await uploads_service.cancel_upload(db, _uid(upload_id), user.id)
