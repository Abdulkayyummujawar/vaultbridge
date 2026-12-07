from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.base import TimestampMixin


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)

    # Login credential (Argon2id). Never the encryption passphrase.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # Client-side KDF parameters, stored verbatim so any client can re-derive
    # the master key from the passphrase. The server never uses these values.
    kdf_salt: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    kdf_alg: Mapped[str] = mapped_column(String(32), nullable=False, default="argon2id13")
    kdf_opslimit: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    kdf_memlimit_kib: Mapped[int] = mapped_column(Integer, nullable=False, default=65536)

    # Opaque client-wrapped master key blob (AEAD output). Unreadable to the
    # server; only the client can unwrap it with the derived key.
    wrapped_master_key: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    wrapped_master_key_nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="noload"
    )


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # SHA-256 of the opaque refresh token. The raw token is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    family_id: Mapped[uuid.UUID] = mapped_column(index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    user: Mapped[User] = relationship(back_populates="refresh_tokens", lazy="noload")
