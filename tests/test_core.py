"""Unit tests for OOP models, Argon2/E2EE security, decorators, and generators."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from backend.decorators import require_auth
from backend.generators import chunk_items, iter_serialized_posts
from backend.models import Comment, Message, Notification, Post, User
from backend.security import hash_password, verify_password
from frontend.crypto_client import (
    create_key_bundle,
    decrypt_message_text,
    encrypt_message_text,
    unlock_private_key,
)


def test_oop_models_and_serialization():
    user = User(
        id=1,
        username="alice",
        email="alice@lan.local",
        full_name="Alice Smith",
        department="Engineering",
        bio="Backend developer",
        password_hash="secret-hash",
        public_key="pub-b64",
        encrypted_private_key="enc-priv",
        key_salt="salt",
        key_nonce="nonce",
    )
    pub = user.to_public_dict()
    assert pub["username"] == "alice"
    assert "password_hash" not in pub
    assert "encrypted_private_key" not in pub
    assert user.display_label() == "Alice Smith (@alice)"

    comment = Comment(
        id=10,
        post_id=5,
        author_id=1,
        content="Nice update",
        created_at="2026-12-07T10:00:00+00:00",
        author_username="alice",
        author_full_name="Alice Smith",
    )
    assert comment.is_owned_by(1)
    assert not comment.is_owned_by(2)

    post = Post(
        id=5,
        author_id=1,
        content="Hello LAN",
        created_at="2026-12-07T09:55:00+00:00",
        updated_at="2026-12-07T09:55:00+00:00",
        author_username="alice",
        author_full_name="Alice Smith",
        like_count=3,
        comment_count=1,
        liked_by_me=True,
        comments=[comment],
    )
    assert post.is_owned_by(1)
    assert not post.is_owned_by(99)
    assert post.to_dict()["comments"][0]["content"] == "Nice update"

    msg = Message(
        id=2,
        sender_id=1,
        recipient_id=2,
        ciphertext="ct",
        nonce="n1",
        sender_copy_ciphertext="sct",
        sender_copy_nonce="n2",
        is_read=False,
        created_at="2026-12-07T10:01:00+00:00",
    )
    assert msg.is_participant(1)
    assert msg.is_participant(2)
    assert not msg.is_participant(3)

    notif = Notification(
        id=4,
        user_id=1,
        actor_id=2,
        type="like",
        reference_id=5,
        message="Bob liked your post.",
        is_read=False,
        created_at="2026-12-07T10:02:00+00:00",
    )
    assert notif.to_dict()["type"] == "like"


def test_argon2_password_hashing():
    pw = "StrongLanPass!2026"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2")
    assert verify_password(hashed, pw) is True
    assert verify_password(hashed, "wrong-password") is False


def test_e2ee_x25519_aesgcm_roundtrip():
    alice_bundle, alice_priv = create_key_bundle("alice-pass-123")
    bob_bundle, bob_priv = create_key_bundle("bob-pass-456")

    unlocked_alice = unlock_private_key("alice-pass-123", alice_bundle)
    assert unlocked_alice == alice_priv

    secret_text = "Confidential LAN deployment note"
    ct_for_bob, nonce_bob = encrypt_message_text(bob_bundle["public_key"], secret_text)
    ct_for_alice, nonce_alice = encrypt_message_text(alice_bundle["public_key"], secret_text)

    assert secret_text not in ct_for_bob
    assert decrypt_message_text(bob_priv, ct_for_bob, nonce_bob) == secret_text
    assert decrypt_message_text(alice_priv, ct_for_alice, nonce_alice) == secret_text

    # Wrong private key must fail AEAD verification
    with pytest.raises(Exception):
        decrypt_message_text(alice_priv, ct_for_bob, nonce_bob)


@pytest.mark.asyncio
async def test_require_auth_decorator():
    @require_auth
    async def protected_fn(current_user=None):
        return current_user.username

    with pytest.raises(HTTPException) as exc:
        await protected_fn(current_user=None)
    assert exc.value.status_code == 401

    user = User(id=7, username="charlie", email="c@lan.local", full_name="Charlie")
    assert await protected_fn(current_user=user) == "charlie"


def test_generators_pagination():
    batches = list(chunk_items(range(1, 8), page_size=3))
    assert batches == [[1, 2, 3], [4, 5, 6], [7]]

    posts = [
        Post(
            id=i,
            author_id=1,
            content=f"Post {i}",
            created_at="2026-12-07T10:00:00+00:00",
            updated_at="2026-12-07T10:00:00+00:00",
        )
        for i in range(1, 6)
    ]
    serialized = list(iter_serialized_posts(posts, limit=3))
    assert [p["id"] for p in serialized] == [1, 2, 3]
