"""Object-oriented domain models for IntraSocial."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class User:
    """Represents a registered IntraSocial user."""

    id: int
    username: str
    email: str
    full_name: str
    department: str = ""
    bio: str = ""
    password_hash: str = field(default="", repr=False)
    public_key: str = ""
    encrypted_private_key: str = field(default="", repr=False)
    key_salt: str = field(default="", repr=False)
    key_nonce: str = field(default="", repr=False)
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_row(cls, row: Any) -> User:
        """Construct a User instance from a database row."""
        data = dict(row)
        return cls(
            id=data["id"],
            username=data["username"],
            email=data["email"],
            full_name=data["full_name"],
            department=data.get("department", ""),
            bio=data.get("bio", ""),
            password_hash=data.get("password_hash", ""),
            public_key=data.get("public_key", ""),
            encrypted_private_key=data.get("encrypted_private_key", ""),
            key_salt=data.get("key_salt", ""),
            key_nonce=data.get("key_nonce", ""),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
        )

    def display_label(self) -> str:
        """Return formatted display string for UI presentation."""
        return f"{self.full_name} (@{self.username})"

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize public user attributes without secret credentials."""
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "full_name": self.full_name,
            "department": self.department,
            "bio": self.bio,
            "public_key": self.public_key,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class Comment:
    """Represents a comment attached to a post."""

    id: int
    post_id: int
    author_id: int
    content: str
    created_at: str
    author_username: str = ""
    author_full_name: str = ""

    @classmethod
    def from_row(cls, row: Any) -> Comment:
        """Construct a Comment instance from a database row."""
        data = dict(row)
        return cls(
            id=data["id"],
            post_id=data["post_id"],
            author_id=data["author_id"],
            content=data["content"],
            created_at=data["created_at"],
            author_username=data.get("author_username", ""),
            author_full_name=data.get("author_full_name", ""),
        )

    def is_owned_by(self, user_id: int) -> bool:
        """Return True if the given user authored this comment."""
        return self.author_id == user_id

    def to_dict(self) -> dict[str, Any]:
        """Serialize comment attributes."""
        return {
            "id": self.id,
            "post_id": self.post_id,
            "author_id": self.author_id,
            "author_username": self.author_username,
            "author_full_name": self.author_full_name,
            "content": self.content,
            "created_at": self.created_at,
        }


@dataclass
class Post:
    """Represents a user post in the IntraSocial feed."""

    id: int
    author_id: int
    content: str
    created_at: str
    updated_at: str
    author_username: str = ""
    author_full_name: str = ""
    author_department: str = ""
    like_count: int = 0
    comment_count: int = 0
    liked_by_me: bool = False
    comments: list[Comment] = field(default_factory=list)

    @classmethod
    def from_row(cls, row: Any, comments: list[Comment] | None = None) -> Post:
        """Construct a Post instance from a joined database row."""
        data = dict(row)
        return cls(
            id=data["id"],
            author_id=data["author_id"],
            content=data["content"],
            created_at=data["created_at"],
            updated_at=data["updated_at"],
            author_username=data.get("author_username", ""),
            author_full_name=data.get("author_full_name", ""),
            author_department=data.get("author_department", ""),
            like_count=int(data.get("like_count", 0)),
            comment_count=int(data.get("comment_count", 0)),
            liked_by_me=bool(data.get("liked_by_me", False)),
            comments=comments or [],
        )

    def is_owned_by(self, user_id: int) -> bool:
        """Return True if the given user authored this post."""
        return self.author_id == user_id

    def to_dict(self) -> dict[str, Any]:
        """Serialize post attributes including nested comments."""
        return {
            "id": self.id,
            "author_id": self.author_id,
            "author_username": self.author_username,
            "author_full_name": self.author_full_name,
            "author_department": self.author_department,
            "content": self.content,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "like_count": self.like_count,
            "comment_count": self.comment_count,
            "liked_by_me": self.liked_by_me,
            "comments": [c.to_dict() for c in self.comments],
        }


@dataclass
class Message:
    """Represents an end-to-end encrypted private message."""

    id: int
    sender_id: int
    recipient_id: int
    ciphertext: str
    nonce: str
    sender_copy_ciphertext: str
    sender_copy_nonce: str
    is_read: bool
    created_at: str
    sender_username: str = ""
    recipient_username: str = ""

    @classmethod
    def from_row(cls, row: Any) -> Message:
        """Construct a Message instance from a database row."""
        data = dict(row)
        return cls(
            id=data["id"],
            sender_id=data["sender_id"],
            recipient_id=data["recipient_id"],
            ciphertext=data["ciphertext"],
            nonce=data["nonce"],
            sender_copy_ciphertext=data["sender_copy_ciphertext"],
            sender_copy_nonce=data["sender_copy_nonce"],
            is_read=bool(data.get("is_read", 0)),
            created_at=data["created_at"],
            sender_username=data.get("sender_username", ""),
            recipient_username=data.get("recipient_username", ""),
        )

    def is_participant(self, user_id: int) -> bool:
        """Return True if the user is either sender or recipient."""
        return user_id in (self.sender_id, self.recipient_id)

    def to_dict(self) -> dict[str, Any]:
        """Serialize encrypted message payload without server-side plaintext."""
        return {
            "id": self.id,
            "sender_id": self.sender_id,
            "recipient_id": self.recipient_id,
            "sender_username": self.sender_username,
            "recipient_username": self.recipient_username,
            "ciphertext": self.ciphertext,
            "nonce": self.nonce,
            "sender_copy_ciphertext": self.sender_copy_ciphertext,
            "sender_copy_nonce": self.sender_copy_nonce,
            "is_read": self.is_read,
            "created_at": self.created_at,
        }


@dataclass
class Notification:
    """Represents a user activity notification."""

    id: int
    user_id: int
    actor_id: int
    type: str
    reference_id: int | None
    message: str
    is_read: bool
    created_at: str
    actor_username: str = ""
    actor_full_name: str = ""

    @classmethod
    def from_row(cls, row: Any) -> Notification:
        """Construct a Notification instance from a database row."""
        data = dict(row)
        return cls(
            id=data["id"],
            user_id=data["user_id"],
            actor_id=data["actor_id"],
            type=data["type"],
            reference_id=data.get("reference_id"),
            message=data["message"],
            is_read=bool(data.get("is_read", 0)),
            created_at=data["created_at"],
            actor_username=data.get("actor_username", ""),
            actor_full_name=data.get("actor_full_name", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize notification attributes."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "actor_id": self.actor_id,
            "actor_username": self.actor_username,
            "actor_full_name": self.actor_full_name,
            "type": self.type,
            "reference_id": self.reference_id,
            "message": self.message,
            "is_read": self.is_read,
            "created_at": self.created_at,
        }
