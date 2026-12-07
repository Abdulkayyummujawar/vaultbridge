"""Storage provider interface and shared types."""

from __future__ import annotations

import abc
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderUploadResult:
    provider_file_id: str
    # Some providers address stored objects by a message/record id (Telegram
    # returns the chat message id) which is needed to delete them later.
    provider_message_id: str | None = None


class StorageProvider(abc.ABC):
    """Pluggable remote store for *already-encrypted* chunk bytes.

    Implementations must treat the payload as opaque ciphertext and must never
    transform it. Providers are keyed by ``provider``/``provider_file_id`` in
    the chunk table so several can coexist.
    """

    name: str

    @abc.abstractmethod
    async def upload_chunk(
        self, data: bytes, *, index: int, filename: str | None = None
    ) -> ProviderUploadResult:
        """Store one encrypted chunk; return provider handles to fetch/delete it."""

    @abc.abstractmethod
    async def download_chunk(self, provider_file_id: str) -> bytes:
        """Fetch the raw encrypted bytes for a stored chunk."""

    @abc.abstractmethod
    async def delete_chunk(self, provider_file_id: str, *, message_id: str | None = None) -> None:
        """Best-effort delete. Must be idempotent (missing handle is success)."""

    async def close(self) -> None:  # pragma: no cover - optional cleanup
        return None


class ProviderRateLimited(Exception):
    """Raised when the upstream asks us to back off. ``retry_after`` in seconds."""

    def __init__(self, retry_after: float, message: str = "rate limited") -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ProviderUnavailable(Exception):
    """Transient upstream failure (timeout, 5xx) eligible for retry."""
