"""HTTP Range parsing and a chunk-aware async byte stream.

Downloads stream **chunk by chunk**, never assembling the whole file in memory.
Each provider fetch returns at most one chunk (<=19 MB for Telegram); only the
chunks overlapping the requested range are fetched.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.core.errors import BadRequest

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


@dataclass(frozen=True)
class ByteRange:
    start: int
    end: int  # inclusive

    @property
    def length(self) -> int:
        return self.end - self.start + 1


def parse_range(header: str | None, total: int) -> ByteRange | None:
    """Parse a single-range header. Returns None when absent (whole file).

    Multi-range requests and malformed headers raise 400/416-style errors;
    we collapse to a single range for simplicity (clients rarely multi-range).
    """
    if not header:
        return None
    if "," in header:
        raise BadRequest("multiple ranges not supported", code="range_unsupported")
    match = _RANGE_RE.match(header.strip())
    if not match:
        raise BadRequest("invalid Range header", code="bad_range")
    start_s, end_s = match.group(1), match.group(2)
    if start_s == "" and end_s == "":
        raise BadRequest("invalid Range header", code="bad_range")

    if start_s == "":
        # suffix range: last N bytes
        suffix = int(end_s)
        if suffix == 0:
            raise BadRequest("invalid Range header", code="bad_range")
        start = max(0, total - suffix)
        end = total - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else total - 1
        if end >= total:
            end = total - 1

    if start > end or start >= total:
        raise BadRequest("range not satisfiable", code="range_not_satisfiable")
    return ByteRange(start=start, end=end)


def slice_chunk(chunk_start: int, data: bytes, rng: ByteRange) -> bytes:
    """Return the part of a full chunk (starting at file offset ``chunk_start``)
    that overlaps ``rng``."""
    chunk_end = chunk_start + len(data)  # exclusive
    lo = max(rng.start, chunk_start)
    hi = min(rng.end + 1, chunk_end)
    if lo >= hi:
        return b""
    return data[lo - chunk_start : hi - chunk_start]


async def iter_file_bytes(
    chunks: list[tuple[int, int, str]],  # (index, file_offset, provider_file_id)
    fetch,
    rng: ByteRange | None,
    chunk_size: int,
) -> AsyncIterator[bytes]:
    """Yield file bytes in chunk order, applying ``rng`` if present.

    ``fetch`` is an async callable ``(provider_file_id) -> bytes``.
    """
    for _index, offset, provider_file_id in chunks:
        lo = rng.start if rng else 0
        hi = rng.end if rng else 10**18 - 1
        if offset + chunk_size <= lo:
            continue  # whole chunk before the range
        if offset > hi:
            break  # past the range
        data = await fetch(provider_file_id)
        piece = data if rng is None else slice_chunk(offset, data, rng)
        if piece:
            yield piece
