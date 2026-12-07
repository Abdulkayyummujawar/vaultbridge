from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.base import ChunkStatus, FileStatus, TimestampMixin, enum_values


class File(Base, TimestampMixin):
    """A user's encrypted file. The id is client-chosen and carries no meaning.

    No plaintext filename, mimetype, or path is ever stored here — those live
    only inside the encrypted manifest blob.
    """

    __tablename__ = "files"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[FileStatus] = mapped_column(
        Enum(FileStatus, name="file_status", values_callable=enum_values),
        nullable=False,
        default=FileStatus.UPLOADING,
        index=True,
    )

    # Client-encrypted per-file symmetric key, wrapped with the master key.
    wrapped_file_key: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    wrapped_file_key_nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    ciphertext_checksum: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    chunks: Mapped[list[Chunk]] = relationship(
        back_populates="file",
        cascade="all, delete-orphan",
        lazy="noload",
        order_by="Chunk.index",
    )


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        # One row per (file, index); the core of idempotent resume.
        UniqueConstraint("file_id", "index", name="uq_chunks_file_id_index"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("files.id", ondelete="CASCADE"), index=True, nullable=False
    )
    index: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="telegram")
    provider_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[ChunkStatus] = mapped_column(
        Enum(ChunkStatus, name="chunk_status", values_callable=enum_values),
        nullable=False,
        default=ChunkStatus.PENDING,
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    staged_path: Mapped[str | None] = mapped_column(String(500), nullable=True)

    file: Mapped[File] = relationship(back_populates="chunks", lazy="noload")
