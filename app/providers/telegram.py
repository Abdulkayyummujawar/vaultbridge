"""Telegram Bot API provider.

Design notes
------------
* Chunks are 19 MB (< the 20 MB ``getFile`` download limit). They are uploaded
  with ``sendDocument`` to the configured chat, which returns a ``file_id``
  we persist as ``provider_file_id``. ``sendDocument`` accepts files well
  beyond 20 MB (up to ~50 MB via the Bot API upload endpoint), which is why
  we stage locally and push in the worker rather than proxy-stream to
  Telegram.
* Telegram is rate-limit heavy and reports ``429`` with a JSON ``retry_after``
  (seconds). We raise :class:`ProviderRateLimited` so callers can honour it
  exactly rather than guessing with backoff.
* Transient network problems / 5xx raise :class:`ProviderUnavailable`; a
  helper :func:`retry_async` provides exponential backoff for those.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

import httpx

from app.core.config import settings
from app.core.errors import BadRequest, ProviderError
from app.core.logging import get_logger
from app.providers.base import (
    ProviderRateLimited,
    ProviderUnavailable,
    ProviderUploadResult,
    StorageProvider,
)

logger = get_logger("vaultbridge.provider.telegram")

T = TypeVar("T")

# Errors that are safe/worth retrying with backoff.
_RETRYABLE = (httpx.TimeoutException, httpx.NetworkError, ProviderUnavailable)


class TelegramProvider(StorageProvider):
    name = "telegram"

    def __init__(
        self,
        bot_token: str | None = None,
        chat_id: str | None = None,
        *,
        api_base: str | None = None,
        timeout: float | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._token = bot_token if bot_token is not None else settings.telegram_bot_token
        self._chat_id = chat_id or settings.telegram_chat_id
        self._api_base = (api_base or settings.telegram_api_base).rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout or settings.telegram_timeout_seconds),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )

    # --- URL helpers -----------------------------------------------------
    def _url(self, method: str) -> str:
        if not self._token:
            raise ProviderError("Telegram bot token not configured", code="provider_unconfigured")
        return f"{self._api_base}/bot{self._token}/{method}"

    def _redacted(self, url: str) -> str:
        if self._token:
            return url.replace(self._token, "***")
        return url

    # --- Core request handling ------------------------------------------
    async def _post(self, method: str, **kwargs: Any) -> dict[str, Any]:
        url = self._url(method)
        try:
            resp = await self._client.post(url, **kwargs)
        except httpx.HTTPError as exc:
            logger.warning("telegram_transport_error", extra={"method": method, "error": str(exc)})
            raise ProviderUnavailable(f"transport error: {exc}") from exc

        if resp.status_code == 429:
            retry_after = _parse_retry_after(resp)
            logger.warning("telegram_rate_limited", extra={"method": method, "retry_after": retry_after})
            raise ProviderRateLimited(retry_after)

        if resp.status_code >= 500:
            raise ProviderUnavailable(f"telegram {resp.status_code}")

        try:
            body = resp.json()
        except ValueError as exc:
            raise ProviderUnavailable("invalid JSON from telegram") from exc

        if not body.get("ok", False):
            description = str(body.get("description") or "unknown error")
            code = body.get("error_code")
            if code == 429:
                raise ProviderRateLimited(_parse_retry_after(resp))
            if code is not None and 400 <= int(code) < 500:
                # Non-retryable client error (bad request, wrong chat, etc.)
                raise BadRequest(f"telegram rejected request: {description}", code="provider_rejected")
            raise ProviderUnavailable(f"telegram error: {description}")

        return body["result"]

    async def _get_file_bytes(self, provider_file_id: str) -> dict[str, Any]:
        return await self._post("getFile", data={"file_id": provider_file_id, "chat_id": self._chat_id})

    # --- StorageProvider API --------------------------------------------
    async def upload_chunk(
        self, data: bytes, *, index: int, filename: str | None = None
    ) -> ProviderUploadResult:
        if len(data) > settings.telegram_chunk_size:
            raise BadRequest(
                f"chunk exceeds telegram chunk size ({len(data)} > {settings.telegram_chunk_size})",
                code="chunk_too_large",
            )
        doc_name = filename or f"chunk-{index}.bin"
        files = {"document": (doc_name, data, "application/octet-stream")}
        form = {"chat_id": self._chat_id}
        result = await self._post("sendDocument", files=files, data=form)
        document = result.get("document") or result.get("video") or {}
        file_id = document.get("file_id")
        if not file_id:
            raise ProviderUnavailable("telegram response missing document.file_id")
        message_id = result.get("message_id")
        return ProviderUploadResult(
            provider_file_id=str(file_id),
            provider_message_id=str(message_id) if message_id is not None else None,
        )

    async def download_chunk(self, provider_file_id: str) -> bytes:
        info = await self._get_file_bytes(provider_file_id)
        file_path = info.get("file_path")
        if not file_path:
            raise ProviderUnavailable("telegram getFile returned no file_path")
        url = f"{self._api_base}/file/bot{self._token}/{file_path}"
        try:
            resp = await self._client.get(url)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"download transport error: {exc}") from exc
        if resp.status_code == 429:
            raise ProviderRateLimited(_parse_retry_after(resp))
        if resp.status_code >= 500:
            raise ProviderUnavailable(f"telegram file {resp.status_code}")
        if resp.status_code != 200:
            raise ProviderUnavailable(f"telegram file fetch failed: {resp.status_code}")
        return resp.content

    async def delete_chunk(self, provider_file_id: str, *, message_id: str | None = None) -> None:
        """Delete the stored chunk's message (and therefore its document).

        Telegram lets a bot delete messages it sent, addressed by chat_id +
        message_id — not by file_id. We persist the message id at upload time.
        If it is missing (older row) there is nothing we can address, so we
        log and treat it as already gone (idempotent).
        """
        if not message_id:
            logger.warning(
                "telegram_delete_skipped_no_message_id",
                extra={"provider_file_id": provider_file_id},
            )
            return
        try:
            await self._post("deleteMessage", data={"chat_id": self._chat_id, "message_id": message_id})
        except BadRequest as exc:
            # "message to delete not found" / "message can't be deleted" => gone.
            if "not found" in exc.message.lower() or "can't be deleted" in exc.message.lower():
                logger.info("telegram_delete_already_gone", extra={"message_id": message_id})
                return
            raise

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _parse_retry_after(resp: httpx.Response) -> float:
    # Prefer JSON ``parameters.retry_after``; fall back to the header.
    try:
        body = resp.json()
        params = body.get("parameters") or {}
        if "retry_after" in params:
            return max(1.0, float(params["retry_after"]))
    except ValueError:
        pass
    header = resp.headers.get("retry-after")
    if header:
        try:
            return max(1.0, float(header))
        except ValueError:
            pass
    return 5.0


async def retry_async(
    fn: Callable[[], Awaitable[T]],
    *,
    max_attempts: int | None = None,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    on_attempt: Callable[[int, Exception], None] | None = None,
) -> T:
    """Retry ``fn`` on rate limits and transient failures with exponential
    backoff + jitter. Non-retryable errors propagate immediately.

    Rate-limited responses sleep the provider-specified ``retry_after``.
    """
    attempts = max_attempts or settings.telegram_max_retries
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return await fn()
        except ProviderRateLimited as exc:
            last_exc = exc
            delay = min(max_delay, exc.retry_after)
        except _RETRYABLE as exc:  # type: ignore[misc]
            last_exc = exc
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            delay += random.uniform(0, delay * 0.1)
        if on_attempt is not None:
            on_attempt(attempt, last_exc)  # type: ignore[arg-type]
        if attempt >= attempts:
            break
        await asyncio.sleep(delay)
    assert last_exc is not None
    raise last_exc
