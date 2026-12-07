"""Encrypted manifest (virtual filesystem) with optimistic locking.

The server stores one opaque ciphertext blob per user and enforces a monotonic
``version``. A PUT must carry the version the client last saw; if it doesn't
match the stored version the request fails with 409 so the client can merge.
The server has no way to inspect folder names, the tree, or any metadata —
those live only inside the blob, encrypted with the user's master key.
"""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import Conflict, NotFound, PayloadTooLarge, UnprocessableEntity
from app.models.manifest import Manifest
from app.schemas.storage import ManifestIn, ManifestOut


def _decode_field(value: str, field: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise UnprocessableEntity(f"{field} must be valid base64") from exc


async def get_manifest(db: AsyncSession, user_id: uuid.UUID) -> ManifestOut:
    manifest = await db.get(Manifest, user_id)
    if manifest is None:
        # Empty initial manifest; version 0 means "nothing stored yet".
        return ManifestOut(
            encrypted_blob="",
            nonce="",
            version=0,
            size=0,
            updated_at=datetime.now(UTC),
        )
    return ManifestOut(
        encrypted_blob=base64.b64encode(manifest.encrypted_blob).decode(),
        nonce=base64.b64encode(manifest.nonce).decode(),
        version=manifest.version,
        size=manifest.size,
        updated_at=manifest.updated_at,
    )


async def put_manifest(db: AsyncSession, user_id: uuid.UUID, payload: ManifestIn) -> ManifestOut:
    blob = _decode_field(payload.encrypted_blob, "encrypted_blob")
    nonce = _decode_field(payload.nonce, "nonce")
    if not blob:
        raise UnprocessableEntity("encrypted_blob must not be empty")
    if len(blob) > settings.manifest_max_bytes:
        raise PayloadTooLarge("Manifest exceeds maximum size")

    existing = await db.get(Manifest, user_id)
    if existing is None:
        # First write: expected version must be 0 (or caller sends 0).
        if payload.version not in (0, 1):
            raise Conflict("Manifest version conflict", code="manifest_conflict",
                           details={"current_version": 0})
        manifest = Manifest(
            user_id=user_id,
            encrypted_blob=blob,
            nonce=nonce,
            size=len(blob),
            version=1,
        )
        db.add(manifest)
        try:
            await db.commit()
        except Exception:  # noqa: BLE001 - concurrent first-write
            await db.rollback()
            raise Conflict("Manifest version conflict", code="manifest_conflict") from None
        return ManifestOut(
            encrypted_blob=base64.b64encode(blob).decode(),
            nonce=base64.b64encode(nonce).decode(),
            version=1,
            size=len(blob),
            updated_at=manifest.updated_at or datetime.now(UTC),
        )

    if payload.version != existing.version:
        raise Conflict(
            "Manifest version conflict",
            code="manifest_conflict",
            details={"current_version": existing.version, "your_version": payload.version},
        )

    new_version = existing.version + 1
    # Atomic compare-and-swap: only update if version is still what we read.
    result = await db.execute(
        update(Manifest)
        .where(Manifest.user_id == user_id, Manifest.version == payload.version)
        .values(
            encrypted_blob=blob,
            nonce=nonce,
            size=len(blob),
            version=new_version,
            updated_at=datetime.now(UTC),
        )
    )
    if result.rowcount != 1:
        await db.rollback()
        raise Conflict("Manifest version conflict", code="manifest_conflict")
    await db.commit()

    return ManifestOut(
        encrypted_blob=base64.b64encode(blob).decode(),
        nonce=base64.b64encode(nonce).decode(),
        version=new_version,
        size=len(blob),
        updated_at=datetime.now(UTC),
    )


async def manifest_exists(db: AsyncSession, user_id: uuid.UUID) -> bool:
    stmt = select(Manifest.version).where(Manifest.user_id == user_id)
    return (await db.execute(stmt)).scalar_one_or_none() is not None
