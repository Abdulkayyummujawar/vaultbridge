"""Email normalisation helpers.

Emails are validated with pydantic's ``EmailStr`` (backed by email-validator)
at the schema boundary and normalised to lowercase for storage/lookup.
"""

from __future__ import annotations


def normalise_email(value: str) -> str:
    return str(value).strip().lower()
