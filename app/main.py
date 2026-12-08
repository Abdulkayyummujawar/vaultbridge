"""FastAPI application factory: middleware, handlers, routers."""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app import __version__
from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import configure_logging, get_logger, request_id_ctx

logger = get_logger("vaultbridge.api")

STATIC_DIR = Path(__file__).parent / "static"


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a request id, log timing, and honour X-Request-ID."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_ctx.set(rid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = rid
        logger.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": elapsed_ms,
            },
        )
        return response


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject oversized bodies up front via Content-Length.

    Streaming chunk uploads without Content-Length fall back to the provider
    chunk-size check inside the upload endpoint.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    return JSONResponse(
                        {"error": {"code": "payload_too_large", "message": "Request body too large"}},
                        status_code=413,
                    )
            except ValueError:
                return JSONResponse(
                    {"error": {"code": "bad_request", "message": "Invalid Content-Length"}},
                    status_code=400,
                )
        return await call_next(request)


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
            status_code=exc.status_code,
            headers=exc.headers or None,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed",
                    "details": {"errors": _jsonable_errors(exc.errors())},
                }
            },
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": "http_error", "message": str(exc.detail)}},
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", extra={"path": request.url.path})
        return JSONResponse(
            {"error": {"code": "internal_error", "message": "Internal server error"}},
            status_code=500,
        )


def _jsonable_errors(errors: list[dict]) -> list[dict]:
    out = []
    for err in errors:
        out.append({k: v for k, v in err.items() if k != "ctx" or isinstance(v, dict)})
    return out


def create_app() -> FastAPI:
    configure_logging(settings.log_level, json_logs=settings.environment != "development")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if settings.auto_create_tables:
            import app.models  # noqa: F401 - register mappers before create_all
            from app.core.db import Base, engine

            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            logger.info("tables_ready")

        yield
        from app.core.redis import close_redis
        from app.providers import close_providers

        await close_providers()
        await close_redis()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Privacy-first universal cloud storage gateway. Zero-knowledge: "
            "all file content, names, and keys are encrypted client-side."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_body_bytes)
    app.add_middleware(RequestContextMiddleware)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Requested-With"],
            expose_headers=["X-Request-ID", "Content-Range", "Accept-Ranges"],
            max_age=600,
        )

    _register_exception_handlers(app)

    from app.api import auth, files, health, manifest, shares, uploads

    app.include_router(health.router)
    api = "/api/v1"
    app.include_router(auth.router, prefix=api)
    app.include_router(uploads.router, prefix=api)
    app.include_router(files.router, prefix=api)
    app.include_router(manifest.router, prefix=api)
    app.include_router(shares.router, prefix=api)

    @app.get("/api/info", include_in_schema=False)
    async def info() -> dict[str, str]:
        return {"service": settings.app_name, "version": __version__, "docs": "/docs"}

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

        spa_index = STATIC_DIR / "spa" / "index.html"
        console_index = STATIC_DIR / "index.html"

        @app.get("/", include_in_schema=False)
        async def index() -> FileResponse:
            # Serve the built React auth UI; fall back to the dev console.
            return FileResponse(spa_index if spa_index.is_file() else console_index)

        @app.get("/app", include_in_schema=False)
        async def console() -> FileResponse:
            # Post-authentication dashboard, themed to match the auth UI.
            return FileResponse(console_index)

    return app


app = create_app()
