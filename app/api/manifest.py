"""Encrypted manifest endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.deps import CurrentUser, SessionDep
from app.schemas.storage import ManifestIn, ManifestOut
from app.services import manifest as manifest_service

router = APIRouter(prefix="/manifest", tags=["manifest"])


@router.get("", response_model=ManifestOut)
async def get_manifest(db: SessionDep, user: CurrentUser) -> ManifestOut:
    return await manifest_service.get_manifest(db, user.id)


@router.put("", response_model=ManifestOut)
async def put_manifest(payload: ManifestIn, db: SessionDep, user: CurrentUser) -> ManifestOut:
    return await manifest_service.put_manifest(db, user.id, payload)
