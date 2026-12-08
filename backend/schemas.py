"""Pydantic v2 request and response validation schemas."""

from __future__ import annotations

import base64
import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_-]{3,32}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_base64_str(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} cannot be empty")
    try:
        base64.b64decode(cleaned, validate=True)
    except Exception as exc:
        raise ValueError(f"{field_name} must be valid base64") from exc
    return cleaned


class RegisterRequest(BaseModel):
    """User registration payload."""

    username: str = Field(..., min_length=3, max_length=32)
    email: str = Field(..., min_length=5, max_length=120)
    full_name: str = Field(..., min_length=1, max_length=80)
    department: str = Field(default="", max_length=60)
    bio: str = Field(default="", max_length=300)
    password: str = Field(..., min_length=8, max_length=128)
    public_key: Optional[str] = None
    encrypted_private_key: Optional[str] = None
    key_salt: Optional[str] = None
    key_nonce: Optional[str] = None

    @field_validator("username")
    @classmethod
    def check_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not _USERNAME_RE.match(cleaned):
            raise ValueError(
                "Username must be 3-32 characters using letters, numbers, underscores, or hyphens"
            )
        return cleaned

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address format")
        return cleaned

    @field_validator("full_name")
    @classmethod
    def check_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name cannot be empty")
        return cleaned

    @field_validator("department", "bio")
    @classmethod
    def strip_optional_text(cls, value: str) -> str:
        return value.strip()


class LoginRequest(BaseModel):
    """User login payload."""

    username_or_email: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("username_or_email")
    @classmethod
    def strip_identifier(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username or email is required")
        return cleaned


class ProfileUpdateRequest(BaseModel):
    """Editable profile attributes."""

    full_name: str = Field(..., min_length=1, max_length=80)
    department: str = Field(default="", max_length=60)
    bio: str = Field(default="", max_length=300)

    @field_validator("full_name")
    @classmethod
    def check_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name cannot be empty")
        return cleaned

    @field_validator("department", "bio")
    @classmethod
    def strip_optional_text(cls, value: str) -> str:
        return value.strip()


class PostCreateRequest(BaseModel):
    """New post payload."""

    content: str = Field(..., min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def check_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Post content cannot be empty")
        return cleaned


class PostUpdateRequest(PostCreateRequest):
    """Edit post payload."""


class CommentCreateRequest(BaseModel):
    """New comment payload."""

    content: str = Field(..., min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def check_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment cannot be empty")
        return cleaned


class MessageCreateRequest(BaseModel):
    """End-to-end encrypted private message payload."""

    recipient_id: int = Field(..., gt=0)
    ciphertext: str = Field(..., min_length=1)
    nonce: str = Field(..., min_length=1)
    sender_copy_ciphertext: str = Field(..., min_length=1)
    sender_copy_nonce: str = Field(..., min_length=1)

    @field_validator("ciphertext", "nonce", "sender_copy_ciphertext", "sender_copy_nonce")
    @classmethod
    def check_b64(cls, value: str, info) -> str:
        return _validate_base64_str(value, info.field_name)
