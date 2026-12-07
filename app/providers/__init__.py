"""Provider registry / factory.

Providers are looked up by name (persisted on each chunk so multiple backends
can coexist). A single shared client is reused per process; Celery workers
create their own instance and close it at task teardown.
"""

from __future__ import annotations

from app.core.config import settings
from app.core.errors import BadRequest
from app.models.base import ProviderName
from app.providers.base import StorageProvider
from app.providers.local import LocalProvider
from app.providers.telegram import TelegramProvider

_registry: dict[str, StorageProvider] = {}

_FACTORIES = {
    ProviderName.TELEGRAM.value: TelegramProvider,
    ProviderName.LOCAL.value: LocalProvider,
}


def get_provider(name: str | None = None) -> StorageProvider:
    name = name or settings.default_provider
    if name not in _registry:
        factory = _FACTORIES.get(name)
        if factory is None:
            raise BadRequest(f"unknown provider: {name}", code="unknown_provider")
        _registry[name] = factory()
    return _registry[name]


async def close_providers() -> None:
    for provider in _registry.values():
        await provider.close()
    _registry.clear()
