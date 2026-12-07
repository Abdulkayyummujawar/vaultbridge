"""Local-disk storage provider.

Development stand-in for a real remote backend: encrypted chunks are written
under ``settings.local_storage_dir`` and addressed by a generated filename.
The payload is treated as opaque ciphertext exactly like any other provider,
so switching to Telegram in production changes nothing above this layer.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from app.core.config import settings
from app.providers.base import ProviderUploadResult, StorageProvider


class LocalProvider(StorageProvider):
    name = "local"

    def __init__(self, root: str | Path | None = None) -> None:
        self._root = Path(root or settings.local_storage_dir)

    def _dir(self) -> Path:
        self._root.mkdir(parents=True, exist_ok=True)
        return self._root

    def _path(self, provider_file_id: str) -> Path:
        # Guard against path traversal from a tampered handle.
        return self._dir() / Path(provider_file_id).name

    async def upload_chunk(
        self, data: bytes, *, index: int, filename: str | None = None
    ) -> ProviderUploadResult:
        name = f"{uuid.uuid4().hex}.chunk"
        self._path(name).write_bytes(data)
        return ProviderUploadResult(provider_file_id=name)

    async def download_chunk(self, provider_file_id: str) -> bytes:
        return self._path(provider_file_id).read_bytes()

    async def delete_chunk(self, provider_file_id: str, *, message_id: str | None = None) -> None:
        self._path(provider_file_id).unlink(missing_ok=True)
