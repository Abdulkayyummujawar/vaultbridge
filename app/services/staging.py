"""Local staging for resumable uploads.

Incoming ciphertext chunks are written to a per-upload directory on disk
*before* the Celery worker pushes them to the provider. This decouples the
client's (slow, flaky) PUT from the provider's (rate-limited) upload and is
what makes resume-after-interruption work: a chunk already staged and marked
``pending`` just needs the worker to run again.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

from app.core.config import settings


def staging_root() -> Path:
    root = Path(settings.staging_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def upload_dir(file_id: uuid.UUID) -> Path:
    path = staging_root() / str(file_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def chunk_path(file_id: uuid.UUID, index: int) -> Path:
    return upload_dir(file_id) / f"{index:08d}.chunk"


def write_chunk(file_id: uuid.UUID, index: int, data: bytes) -> tuple[Path, str]:
    """Atomically write a chunk to staging (temp file + rename). Returns
    (path, sha256-hex) where the checksum is over the ciphertext bytes."""
    path = chunk_path(file_id, index)
    tmp = path.with_suffix(".part")
    digest = hashlib.sha256(data).hexdigest()
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    return path, digest


def read_chunk(path: str | Path) -> bytes:
    return Path(path).read_bytes()


def remove_chunk(path: str | Path) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def remove_upload(file_id: uuid.UUID) -> None:
    directory = staging_root() / str(file_id)
    if directory.exists():
        for child in directory.iterdir():
            try:
                child.unlink()
            except OSError:
                pass
        try:
            directory.rmdir()
        except OSError:
            pass
