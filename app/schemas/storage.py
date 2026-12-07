"""Pydantic schemas for files, chunks, uploads, manifests, shares."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.base import ChunkStatus, FileStatus


# --- Files ---------------------------------------------------------------

class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    size: int
    chunk_count: int
    chunk_size: int
    status: FileStatus
    created_at: datetime
    deleted_at: datetime | None = None


class FileListOut(BaseModel):
    items: list[FileOut]
    total: int


# --- Uploads -------------------------------------------------------------

class UploadInitRequest(BaseModel):
    id: str = Field(description="Client-generated opaque UUID for the file")
    size: int = Field(ge=0)
    chunk_count: int = Field(ge=1)
    chunk_size: int = Field(ge=1)
    wrapped_file_key: str  # base64
    wrapped_file_key_nonce: str  # base64
    ciphertext_checksum: str | None = None  # base64


class UploadInitOut(BaseModel):
    upload_id: str
    file_id: str
    chunk_size: int
    chunk_count: int
    status: FileStatus


class ChunkStatusOut(BaseModel):
    index: int
    status: ChunkStatus
    size: int
    received: bool


class UploadStatusOut(BaseModel):
    upload_id: str
    file_id: str
    status: FileStatus
    chunk_size: int
    chunk_count: int
    chunks: list[ChunkStatusOut]
    missing: list[int]


class UploadCompleteOut(BaseModel):
    file_id: str
    status: FileStatus
    task_id: str | None = None


class ChunkAckOut(BaseModel):
    index: int
    status: ChunkStatus
    size: int


# --- Manifest ------------------------------------------------------------

class ManifestIn(BaseModel):
    encrypted_blob: str  # base64
    nonce: str  # base64
    version: int = Field(description="Client's expected current version; must match")


class ManifestOut(BaseModel):
    encrypted_blob: str
    nonce: str
    version: int
    size: int
    updated_at: datetime


# --- Shares --------------------------------------------------------------

class ShareCreateRequest(BaseModel):
    file_id: str
    wrapped_key: str  # base64, key re-wrapped for the recipient
    wrapped_key_nonce: str  # base64
    password: str | None = None
    expires_at: datetime | None = None
    max_downloads: int | None = Field(default=None, ge=1)
    token: str | None = None


class ShareOut(BaseModel):
    id: str
    token: str
    file_id: str
    url_path: str
    expires_at: datetime | None
    max_downloads: int | None
    download_count: int
    has_password: bool
    revoked: bool
    created_at: datetime


class ShareListOut(BaseModel):
    items: list[ShareOut]


class ShareUnlockRequest(BaseModel):
    password: str | None = None


class ShareUnlockOut(BaseModel):
    file: FileOut
    wrapped_key: str
    wrapped_key_nonce: str
    download_count: int
    max_downloads: int | None


class SharePublicInfo(BaseModel):
    """Non-secret info a recipient can see before unlocking."""

    token: str
    file_id: str
    size: int
    chunk_count: int
    chunk_size: int
    has_password: bool
    expires_at: datetime | None
    max_downloads: int | None
    download_count: int
    is_locked: bool


class ShareChunkOut(BaseModel):
    index: int
    size: int


def serialize_share(share, *, url_path: str) -> ShareOut:
    return ShareOut(
        id=str(share.id),
        token=share.token,
        file_id=str(share.file_id),
        url_path=url_path,
        expires_at=share.expires_at,
        max_downloads=share.max_downloads,
        download_count=share.download_count,
        has_password=bool(share.password_hash),
        revoked=share.revoked,
        created_at=share.created_at,
    )


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()
