"""Auth business logic: registration, login, refresh rotation, logout."""

from __future__ import annotations

import base64
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import Conflict, Unauthorized
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_opaque_token,
    needs_rehash,
    verify_password,
)
from app.core.time import ensure_utc, utcnow
from app.core.validators import normalise_email
from app.models.user import RefreshToken, User
from app.schemas.auth import RegisterRequest, TokenPair


def _now() -> datetime:
    return utcnow()


async def register_user(db: AsyncSession, payload: RegisterRequest) -> User:
    user = User(
        email=normalise_email(str(payload.email)),
        password_hash=hash_password(payload.password),
        kdf_salt=base64.b64decode(payload.kdf_salt),
        kdf_alg=payload.kdf_alg,
        kdf_opslimit=payload.kdf_opslimit,
        kdf_memlimit_kib=payload.kdf_memlimit_kib,
        wrapped_master_key=base64.b64decode(payload.wrapped_master_key),
        wrapped_master_key_nonce=base64.b64decode(payload.wrapped_master_key_nonce),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise Conflict("Email already registered", code="email_taken") from exc
    await db.refresh(user)
    return user


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    stmt = select(User).where(User.email == normalise_email(email))
    user = (await db.execute(stmt)).scalar_one_or_none()
    # Always verify (against a dummy when the user is missing) to flatten timing.
    valid = verify_password(password, user.password_hash if user else None)
    if user is None or not valid:
        raise Unauthorized("Invalid email or password", code="invalid_credentials")
    if not user.is_active:
        raise Unauthorized("Account disabled", code="account_disabled")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        await db.commit()
    return user


async def _issue_refresh(db: AsyncSession, user: User, family_id: uuid.UUID) -> tuple[str, RefreshToken]:
    raw = new_opaque_token(48)
    token = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw),
        family_id=family_id,
        expires_at=_now() + timedelta(days=settings.refresh_token_days),
    )
    db.add(token)
    await db.flush()
    return raw, token


async def issue_tokens(db: AsyncSession, user: User, family_id: uuid.UUID | None = None) -> TokenPair:
    family = family_id or uuid.uuid4()
    raw_refresh, token = await _issue_refresh(db, user, family)
    await db.commit()
    access, expires_in = create_access_token(str(user.id))
    return TokenPair(
        access_token=access,
        expires_in=expires_in,
        refresh_token=raw_refresh,
        refresh_token_expires_at=token.expires_at,
    )


async def refresh_tokens(db: AsyncSession, raw_refresh: str) -> TokenPair:
    token_hash = hash_token(raw_refresh)
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    token = (await db.execute(stmt)).scalar_one_or_none()
    if token is None:
        raise Unauthorized("Invalid refresh token", code="invalid_refresh")

    now = _now()
    if token.revoked_at is not None:
        # Reuse of a rotated/revoked token: assume compromise, burn the family.
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.commit()
        raise Unauthorized("Refresh token reuse detected", code="refresh_reuse")
    if ensure_utc(token.expires_at) <= now:
        raise Unauthorized("Refresh token expired", code="refresh_expired")
    user = await db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("User not found or inactive")

    # Rotate: revoke old, issue new in same family.
    new_raw, new_token = await _issue_refresh(db, user, token.family_id)
    token.revoked_at = now
    token.replaced_by = new_token.id
    await db.commit()

    access, expires_in = create_access_token(str(user.id))
    return TokenPair(
        access_token=access,
        expires_in=expires_in,
        refresh_token=new_raw,
        refresh_token_expires_at=new_token.expires_at,
    )


async def logout(db: AsyncSession, raw_refresh: str) -> None:
    token_hash = hash_token(raw_refresh)
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    token = (await db.execute(stmt)).scalar_one_or_none()
    if token and token.revoked_at is None:
        token.revoked_at = _now()
        await db.commit()


async def revoke_all_for_user(db: AsyncSession, user_id: uuid.UUID) -> int:
    result = await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    await db.commit()
    return result.rowcount or 0
