"""UTC time helpers that tolerate naive datetimes from SQLite.

Postgres ``timestamptz`` round-trips as timezone-aware; SQLite drops the tz
info. Always compare through :func:`ensure_utc` so the same code works on both
(the test suite runs on SQLite, production on Postgres).
"""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
