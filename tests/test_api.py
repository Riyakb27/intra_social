"""End-to-end API integration tests covering all IntraSocial features and multi-user LAN flows."""

from __future__ import annotations

import asyncio

import httpx
import pytest
import pytest_asyncio

from backend.config import settings
from backend.database import get_db, init_db
from backend.main import app
from frontend.crypto_client import (
    create_key_bundle,
    decrypt_message_text,
    encrypt_message_text,
    unlock_private_key,
)


@pytest_asyncio.fixture
async def client(tmp_path):
    """Provide an AsyncClient wired to a fresh temporary SQLite database."""
    db_file = tmp_path / "test_intrasocial.db"
    original_path = settings.database_path
    settings.database_path = str(db_file)
    await init_db(str(db_file))

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac

    settings.database_path = original_path


async def _register_user(
    client: httpx.AsyncClient, username: str, email: str, full_name: str, password: str
) -> dict:
    bundle, priv_key = create_key_bundle(password)
    resp = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "full_name": full_name,
            "department": "Engineering",
            "bio": f"Bio for {username}",
            "password": password,
            **bundle,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    data["private_key_b64"] = priv_key
    return data


@pytest.mark.asyncio
async def test_full_platform_workflow(client: httpx.AsyncClient):
    # 1. Health & unauthenticated protection
    health = await client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    unauth = await client.get("/api/posts")
    assert unauth.status_code == 401

    # 2. Multi-user registration
    alice = await _register_user(
        client, "alice", "alice@lan.local", "Alice Morgan", "AlicePass!123"
    )
    bob = await _register_user(
        client, "bob", "bob@lan.local", "Bob Rivera", "BobPass!456"
    )

    # Duplicate username blocked
    dup = await client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice2@lan.local",
            "full_name": "Duplicate",
            "password": "Password!123",
        },
    )
    assert dup.status_code == 409

    alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}

    # 3. Profile view & edit
    prof_update = await client.put(
        "/api/users/me",
        headers=alice_headers,
        json={
            "full_name": "Alice M. Updated",
            "department": "Platform Security",
            "bio": "Maintaining LAN services",
        },
    )
    assert prof_update.status_code == 200
    assert prof_update.json()["user"]["full_name"] == "Alice M. Updated"

    # 4. Create, paginate, edit, like, comment, and ownership enforcement
    for idx in range(1, 5):
        r = await client.post(
            "/api/posts",
            headers=alice_headers,
            json={"content": f"Announcement #{idx} from Alice"},
        )
        assert r.status_code == 201

    page1 = await client.get("/api/posts?page=1&page_size=2", headers=bob_headers)
    assert page1.status_code == 200
    p1_data = page1.json()
    assert len(p1_data["items"]) == 2
    assert p1_data["total"] == 4
    assert p1_data["has_more"] is True

    page2 = await client.get("/api/posts?page=2&page_size=2", headers=bob_headers)
    assert len(page2.json()["items"]) == 2
    assert page2.json()["has_more"] is False

    target_post_id = p1_data["items"][0]["id"]

    # Bob cannot edit or delete Alice's post
    forbidden_edit = await client.put(
        f"/api/posts/{target_post_id}",
        headers=bob_headers,
        json={"content": "Tampered"},
    )
    assert forbidden_edit.status_code == 403

    forbidden_del = await client.delete(
        f"/api/posts/{target_post_id}", headers=bob_headers
    )
    assert forbidden_del.status_code == 403

    # Alice edits her post
    edited = await client.put(
        f"/api/posts/{target_post_id}",
        headers=alice_headers,
        json={"content": "Updated announcement from Alice"},
    )
    assert edited.status_code == 200
    assert edited.json()["post"]["content"] == "Updated announcement from Alice"

    # Bob likes & comments on Alice's post -> Alice gets notifications
    liked = await client.post(f"/api/posts/{target_post_id}/like", headers=bob_headers)
    assert liked.status_code == 200
    assert liked.json()["liked"] is True
    assert liked.json()["post"]["like_count"] == 1

    commented = await client.post(
        f"/api/posts/{target_post_id}/comments",
        headers=bob_headers,
        json={"content": "Thanks for sharing!"},
    )
    assert commented.status_code == 201
    comment_id = commented.json()["comment"]["id"]

    # 5. End-to-end encrypted private messaging
    secret_dm = "Meet in Conference Room B at 16:00."
    ct_bob, n_bob = encrypt_message_text(bob["user"]["public_key"], secret_dm)
    ct_alice, n_alice = encrypt_message_text(alice["user"]["public_key"], secret_dm)

    sent_dm = await client.post(
        "/api/messages",
        headers=alice_headers,
        json={
            "recipient_id": bob["user"]["id"],
            "ciphertext": ct_bob,
            "nonce": n_bob,
            "sender_copy_ciphertext": ct_alice,
            "sender_copy_nonce": n_alice,
        },
    )
    assert sent_dm.status_code == 201

    # Verify DB stores only ciphertext, never plaintext
    async with get_db() as db:
        cur = await db.execute("SELECT ciphertext, sender_copy_ciphertext FROM messages")
        row = await cur.fetchone()
        assert secret_dm not in row["ciphertext"]
        assert secret_dm not in row["sender_copy_ciphertext"]

    # Bob checks unread count & reads thread
    unread = await client.get("/api/messages/unread-count", headers=bob_headers)
    assert unread.json()["unread_count"] == 1

    bob_thread = await client.get(
        f"/api/messages/{alice['user']['id']}", headers=bob_headers
    )
    assert bob_thread.status_code == 200
    msgs = bob_thread.json()["messages"]
    assert len(msgs) == 1
    decrypted_by_bob = decrypt_message_text(
        bob["private_key_b64"], msgs[0]["ciphertext"], msgs[0]["nonce"]
    )
    assert decrypted_by_bob == secret_dm

    # Alice reads her sent copy
    alice_thread = await client.get(
        f"/api/messages/{bob['user']['id']}", headers=alice_headers
    )
    a_msgs = alice_thread.json()["messages"]
    decrypted_by_alice = decrypt_message_text(
        alice["private_key_b64"],
        a_msgs[0]["sender_copy_ciphertext"],
        a_msgs[0]["sender_copy_nonce"],
    )
    assert decrypted_by_alice == secret_dm

    # 6. Notifications & read marking
    alice_notifs = await client.get("/api/notifications", headers=alice_headers)
    assert alice_notifs.status_code == 200
    assert alice_notifs.json()["unread_count"] == 2  # like + comment
    first_notif_id = alice_notifs.json()["items"][0]["id"]

    mark_one = await client.post(
        f"/api/notifications/{first_notif_id}/read", headers=alice_headers
    )
    assert mark_one.status_code == 200

    mark_all = await client.post("/api/notifications/read-all", headers=alice_headers)
    assert mark_all.status_code == 200

    alice_notifs_after = await client.get("/api/notifications", headers=alice_headers)
    assert alice_notifs_after.json()["unread_count"] == 0

    # 7. Search users & posts
    user_search = await client.get("/api/users?q=Platform", headers=bob_headers)
    assert len(user_search.json()["users"]) == 1
    assert user_search.json()["users"][0]["username"] == "alice"

    post_search = await client.get("/api/posts?q=Updated announcement", headers=bob_headers)
    assert len(post_search.json()["items"]) == 1

    # 8. Concurrent multi-user writes (AsyncIO + SQLite WAL)
    concurrent_results = await asyncio.gather(
        client.post("/api/posts", headers=alice_headers, json={"content": "Concurrent A"}),
        client.post("/api/posts", headers=bob_headers, json={"content": "Concurrent B"}),
        client.get("/api/dashboard/summary", headers=alice_headers),
    )
    assert all(r.status_code in (200, 201) for r in concurrent_results)

    # 9. Delete comment & post, then logout + verify token revocation
    del_c = await client.delete(
        f"/api/posts/{target_post_id}/comments/{comment_id}", headers=bob_headers
    )
    assert del_c.status_code == 200

    del_p = await client.delete(f"/api/posts/{target_post_id}", headers=alice_headers)
    assert del_p.status_code == 200

    # Re-login and unlock keypair check
    relogin = await client.post(
        "/api/auth/login",
        json={"username_or_email": "bob", "password": "BobPass!456"},
    )
    assert relogin.status_code == 200
    assert (
        unlock_private_key("BobPass!456", relogin.json()["key_bundle"])
        == bob["private_key_b64"]
    )

    logout_resp = await client.post("/api/auth/logout", headers=alice_headers)
    assert logout_resp.status_code == 200

    revoked_check = await client.get("/api/auth/me", headers=alice_headers)
    assert revoked_check.status_code == 401
