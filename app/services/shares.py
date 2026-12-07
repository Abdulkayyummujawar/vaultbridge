"""Share links: create, list, revoke, and gated public access.

Security model
--------------
* A share link is a bearer token that names one file and carries a *re-wrapped*
  copy of the file key (``wrapped_key``) — the owner re-wraps the file key for
  the share password/recipient before creating the link.
* The wrapped key is only returned after **all** gates pass:
  not revoked, not expired, download quota not exhausted, and (if set) the
  password verifies with Argon2id.
* ``download_count`` is incremented atomically **before** returning the key so
  concurrent requests cannot exceed ``max_downloads``.
"""

from __future__ import annotations

import base64
import binascii
import secrets
import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequest, Forbidden, NotFound, UnprocessableEntity
from app.core.security import hash_password, verify_password
from app.core.time import ensure_utc, utcnow
from app.models.base import FileStatus
from app.models.file import File
from app.models.manifest import ShareLink
from app.schemas.storage import (
    FileOut,
    ShareCreateRequest,
    ShareListOut,
    ShareOut,
    SharePublicInfo,
    ShareUnlockOut,
    serialize_share,
)


def _b64decode(value: str, field: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise UnprocessableEntity(f"{field} must be valid base64") from exc


def _url_path(token: str) -> str:
    return f"/api/v1/shares/public/{token}"


async def create_share(db: AsyncSession, owner_id: uuid.UUID, payload: ShareCreateRequest) -> ShareOut:
    try:
        file_id = uuid.UUID(payload.file_id)
    except ValueError as exc:
        raise BadRequest("file_id must be a UUID", code="bad_id") from exc

    file = await db.get(File, file_id)
    if file is None or file.owner_id != owner_id:
        raise NotFound("File not found")
    if file.status != FileStatus.READY or file.deleted_at is not None:
        raise BadRequest("Only ready, non-trashed files can be shared", code="file_not_ready")

    if payload.expires_at is not None and ensure_utc(payload.expires_at) <= utcnow():
        raise BadRequest("expires_at must be in the future", code="bad_expiry")

    token = payload.token or secrets.token_urlsafe(32)
    if len(token) < 16:
        raise BadRequest("token too short", code="bad_token")

    share = ShareLink(
        token=token,
        file_id=file_id,
        created_by=owner_id,
        wrapped_key=_b64decode(payload.wrapped_key, "wrapped_key"),
        wrapped_key_nonce=_b64decode(payload.wrapped_key_nonce, "wrapped_key_nonce"),
        password_hash=hash_password(payload.password) if payload.password else None,
        expires_at=payload.expires_at,
        max_downloads=payload.max_downloads,
        download_count=0,
        revoked=False,
    )
    db.add(share)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise BadRequest("token already exists", code="token_taken") from None
    await db.refresh(share)
    return serialize_share(share, url_path=_url_path(share.token))


async def list_shares(db: AsyncSession, owner_id: uuid.UUID) -> ShareListOut:
    stmt = select(ShareLink).where(ShareLink.created_by == owner_id).order_by(ShareLink.created_at.desc())
    shares = list((await db.execute(stmt)).scalars().all())
    return ShareListOut(items=[serialize_share(s, url_path=_url_path(s.token)) for s in shares])


async def revoke_share(db: AsyncSession, share_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    share = await db.get(ShareLink, share_id)
    if share is None or share.created_by != owner_id:
        raise NotFound("Share not found")
    share.revoked = True
    await db.commit()


async def get_public_info(db: AsyncSession, token: str) -> SharePublicInfo:
    share = await _load_share(db, token)
    file = await db.get(File, share.file_id)
    if file is None:
        raise NotFound("File not found")
    _assert_not_expired(share)
    return SharePublicInfo(
        token=share.token,
        file_id=str(file.id),
        size=file.size,
        chunk_count=file.chunk_count,
        chunk_size=file.chunk_size,
        has_password=bool(share.password_hash),
        expires_at=share.expires_at,
        max_downloads=share.max_downloads,
        download_count=share.download_count,
        is_locked=bool(share.password_hash),
    )


async def unlock_share(db: AsyncSession, token: str, password: str | None) -> ShareUnlockOut:
    share = await _load_share(db, token)
    _assert_not_expired(share)

    if share.password_hash:
        if not password or not verify_password(password, share.password_hash):
            raise Forbidden("Invalid share password", code="share_password_incorrect")

    file = await db.get(File, share.file_id)
    if file is None or file.deleted_at is not None:
        raise NotFound("File not found")

    # Atomically consume one download, enforcing the quota in the same UPDATE
    # so two concurrent unlocks cannot both pass when only one remains.
    stmt = (
        update(ShareLink)
        .where(
            ShareLink.id == share.id,
            ShareLink.revoked.is_(False),
            (ShareLink.max_downloads.is_(None))
            | (ShareLink.download_count < ShareLink.max_downloads),
        )
        .values(download_count=ShareLink.download_count + 1)
    )
    result = await db.execute(stmt)
    if result.rowcount != 1:
        await db.rollback()
        raise Forbidden("Share download limit reached or link revoked", code="share_exhausted")
    await db.commit()
    await db.refresh(share)

    return ShareUnlockOut(
        file=FileOut(
            id=str(file.id),
            size=file.size,
            chunk_count=file.chunk_count,
            chunk_size=file.chunk_size,
            status=file.status,
            created_at=file.created_at,
            deleted_at=file.deleted_at,
        ),
        wrapped_key=base64.b64encode(share.wrapped_key).decode(),
        wrapped_key_nonce=base64.b64encode(share.wrapped_key_nonce).decode(),
        download_count=share.download_count,
        max_downloads=share.max_downloads,
    )


async def check_share_access(db: AsyncSession, token: str) -> ShareLink:
    """Validate a share for chunk streaming (no download-count consumption).

    Chunk fetches happen after the /unlock call that already consumed a
    download; this only re-checks revoked/expiry so a link revoked mid-stream
    stops working on the next chunk request.
    """
    share = await _load_share(db, token)
    _assert_not_expired(share)
    return share


async def _load_share(db: AsyncSession, token: str) -> ShareLink:
    stmt = select(ShareLink).where(ShareLink.token == token)
    share = (await db.execute(stmt)).scalar_one_or_none()
    if share is None:
        raise NotFound("Share not found")
    if share.revoked:
        raise Forbidden("Share link revoked", code="share_revoked")
    return share


def _assert_not_expired(share: ShareLink) -> None:
    if share.expires_at is not None and ensure_utc(share.expires_at) <= utcnow():
        raise Forbidden("Share link expired", code="share_expired")
    if share.max_downloads is not None and share.download_count >= share.max_downloads:
        raise Forbidden("Share download limit reached", code="share_exhausted")


__all__ = [
    "check_share_access",
    "create_share",
    "get_public_info",
    "list_shares",
    "revoke_share",
    "unlock_share",
]
