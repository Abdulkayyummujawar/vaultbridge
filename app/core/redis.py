"""Redis client and atomic-window rate limiting.

Rate limits use a fixed-window counter (INCR + EXPIRE). This is cheap and
good enough for auth throttling; a sliding log could be added later without
changing call sites.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Protocol

from redis.asyncio import Redis

from app.core.config import settings
from app.core.errors import RateLimited


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)


async def close_redis() -> None:
    client = get_redis()
    await client.aclose()
    get_redis.cache_clear()


class RateLimiter(Protocol):
    async def hit(self, key: str, *, limit: int, window: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        ...


class RedisRateLimiter:
    def __init__(self, client: Redis) -> None:
        self._redis = client

    async def hit(self, key: str, *, limit: int, window: int) -> tuple[bool, int]:
        redis_key = f"ratelimit:{key}"
        pipe = self._redis.pipeline()
        pipe.incr(redis_key)
        pipe.ttl(redis_key)
        count, ttl = await pipe.execute()
        if ttl is None or int(ttl) < 0:
            await self._redis.expire(redis_key, window)
            ttl = window
        if int(count) > limit:
            return False, max(1, int(ttl))
        return True, 0


async def enforce_rate_limit(limiter: RateLimiter, key: str, *, limit: int, window: int) -> None:
    if not settings.rate_limit_enabled:
        return
    allowed, retry_after = await limiter.hit(key, limit=limit, window=window)
    if not allowed:
        raise RateLimited("Too many requests, slow down", retry_after=retry_after)
