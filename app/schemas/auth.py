from __future__ import annotations

import base64
import binascii
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def _b64_len(value: str) -> int:
    try:
        return len(base64.b64decode(value, validate=True))
    except (binascii.Error, ValueError) as exc:
        raise ValueError("must be valid base64") from exc


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=1024)
    kdf_salt: str
    kdf_alg: str = "argon2id13"
    kdf_opslimit: int = Field(default=3, ge=1, le=10)
    kdf_memlimit_kib: int = Field(default=65536, ge=8192, le=1_048_576)
    wrapped_master_key: str
    wrapped_master_key_nonce: str

    @field_validator("kdf_salt")
    @classmethod
    def _salt(cls, v: str) -> str:
        if _b64_len(v) < 16:
            raise ValueError("kdf_salt must be >=16 bytes of base64")
        return v

    @field_validator("wrapped_master_key_nonce")
    @classmethod
    def _nonce(cls, v: str) -> str:
        if _b64_len(v) < 12:
            raise ValueError("nonce must be >=12 bytes of base64")
        return v

    @field_validator("wrapped_master_key")
    @classmethod
    def _wrapped(cls, v: str) -> str:
        if _b64_len(v) < 32:
            raise ValueError("wrapped_master_key must be >=32 bytes of base64")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)


class TokenPair(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_token: str
    refresh_token_expires_at: datetime


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=512)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=512)
