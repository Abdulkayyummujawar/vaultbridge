"""Liveness and readiness probes.

``/health`` is shallow (process is up). ``/ready`` checks dependencies
(database, Redis, provider configuration) and is what the orchestrator uses
to decide whether to route traffic.
"""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.core.config import settings
from app.core.deps import SessionDep
from app.core.redis import get_redis

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name}


@router.get("/ready")
async def ready(db: SessionDep, response: Response) -> dict[str, object]:
    checks: dict[str, str] = {}

    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {type(exc).__name__}"

    ready_ok = checks["database"] == "ok"

    # Redis is only part of the stack when rate limiting is enabled.
    if settings.rate_limit_enabled:
        try:
            await get_redis().ping()
            checks["redis"] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks["redis"] = f"error: {type(exc).__name__}"
        ready_ok = ready_ok and checks["redis"] == "ok"

    if settings.default_provider == "telegram":
        checks["provider"] = "ok" if settings.telegram_bot_token else "unconfigured"
    else:
        checks["provider"] = "ok"

    if not ready_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ready" if ready_ok else "not_ready", "checks": checks}
