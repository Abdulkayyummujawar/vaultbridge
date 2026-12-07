"""Auth endpoints: register, login, refresh, logout, me."""

from __future__ import annotations

from fastapi import APIRouter, Request, status

from app.core.config import settings
from app.core.deps import CurrentUser, RateLimiterDep, SessionDep, client_ip
from app.core.errors import Unauthorized
from app.core.redis import enforce_rate_limit
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


async def _limit(limiter: RateLimiterDep, request: Request, bucket: str) -> None:
    ip = client_ip(request)
    await enforce_rate_limit(
        limiter,
        f"auth:{bucket}:{ip}",
        limit=settings.auth_rate_limit,
        window=settings.auth_rate_window_seconds,
    )


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    db: SessionDep,
    limiter: RateLimiterDep,
    request: Request,
) -> TokenPair:
    await _limit(limiter, request, "register")
    user = await auth_service.register_user(db, payload)
    return await auth_service.issue_tokens(db, user)


@router.post("/login", response_model=TokenPair)
async def login(
    payload: LoginRequest,
    db: SessionDep,
    limiter: RateLimiterDep,
    request: Request,
) -> TokenPair:
    await _limit(limiter, request, "login")
    user = await auth_service.authenticate(db, payload.email, payload.password)
    return await auth_service.issue_tokens(db, user)


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    payload: RefreshRequest,
    db: SessionDep,
    limiter: RateLimiterDep,
    request: Request,
) -> TokenPair:
    await _limit(limiter, request, "refresh")
    return await auth_service.refresh_tokens(db, payload.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(payload: LogoutRequest, db: SessionDep) -> None:
    await auth_service.logout(db, payload.refresh_token)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut(id=str(user.id), email=user.email)


@router.get("/kdf-params", tags=["auth"])
async def kdf_defaults() -> dict[str, object]:
    """Advertised defaults for clients that haven't chosen KDF parameters."""
    return {
        "kdf_alg": settings.kdf_alg,
        "kdf_opslimit": settings.kdf_opslimit,
        "kdf_memlimit_kib": settings.kdf_memlimit_kib,
    }
