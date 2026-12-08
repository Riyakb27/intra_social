"""End-to-end encrypted private messaging routes."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.database import get_db
from backend.decorators import get_current_user, require_auth
from backend.generators import chunk_items
from backend.models import Message, User
from backend.schemas import MessageCreateRequest
from backend.security import utc_now_iso

router = APIRouter(prefix="/api/messages", tags=["Messages"])


@router.get("/unread-count")
@require_auth
async def unread_messages_count(
    current_user: User = Depends(get_current_user),
) -> dict:
    """Return total count of unread incoming private messages."""
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS cnt FROM messages WHERE recipient_id = ? AND is_read = 0",
            (current_user.id,),
        )
        row = await cursor.fetchone()
    return {"unread_count": int(row["cnt"])}


@router.get("/conversations")
@require_auth
async def list_conversations(
    current_user: User = Depends(get_current_user),
) -> dict:
    """List all other users alongside conversation activity and unread counts."""

    async def _fetch_peers() -> list[User]:
        async with get_db() as db:
            cursor = await db.execute(
                "SELECT * FROM users WHERE id != ? ORDER BY full_name ASC, username ASC",
                (current_user.id,),
            )
            rows = await cursor.fetchall()
            return [User.from_row(r) for r in rows]

    async def _fetch_unread_by_sender() -> dict[int, int]:
        async with get_db() as db:
            cursor = await db.execute(
                """
                SELECT sender_id, COUNT(*) AS cnt
                FROM messages
                WHERE recipient_id = ? AND is_read = 0
                GROUP BY sender_id
                """,
                (current_user.id,),
            )
            rows = await cursor.fetchall()
            return {int(r["sender_id"]): int(r["cnt"]) for r in rows}

    async def _fetch_last_timestamps() -> dict[int, str]:
        async with get_db() as db:
            cursor = await db.execute(
                """
                SELECT
                    CASE WHEN sender_id = ? THEN recipient_id ELSE sender_id END AS peer_id,
                    MAX(created_at) AS last_at
                FROM messages
                WHERE sender_id = ? OR recipient_id = ?
                GROUP BY peer_id
                """,
                (current_user.id, current_user.id, current_user.id),
            )
            rows = await cursor.fetchall()
            return {int(r["peer_id"]): str(r["last_at"]) for r in rows}

    peers, unread_map, last_map = await asyncio.gather(
        _fetch_peers(), _fetch_unread_by_sender(), _fetch_last_timestamps()
    )

    conversations = []
    for peer in peers:
        conversations.append(
            {
                "peer": peer.to_public_dict(),
                "unread_count": unread_map.get(peer.id, 0),
                "last_message_at": last_map.get(peer.id),
            }
        )

    conversations.sort(
        key=lambda item: (item["last_message_at"] is not None, item["last_message_at"] or ""),
        reverse=True,
    )
    return {"conversations": conversations}


@router.get("/{peer_id}")
@require_auth
async def get_conversation_thread(
    peer_id: int,
    page_size: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Fetch encrypted message history with a peer and mark incoming messages read."""
    async with get_db() as db:
        peer_cur = await db.execute("SELECT * FROM users WHERE id = ?", (peer_id,))
        peer_row = await peer_cur.fetchone()
        if peer_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Recipient not found"
            )
        peer = User.from_row(peer_row)

        await db.execute(
            """
            UPDATE messages
            SET is_read = 1
            WHERE sender_id = ? AND recipient_id = ? AND is_read = 0
            """,
            (peer_id, current_user.id),
        )
        await db.commit()

        msg_cur = await db.execute(
            """
            SELECT
                m.*,
                su.username AS sender_username,
                ru.username AS recipient_username
            FROM messages m
            JOIN users su ON su.id = m.sender_id
            JOIN users ru ON ru.id = m.recipient_id
            WHERE (m.sender_id = ? AND m.recipient_id = ?)
               OR (m.sender_id = ? AND m.recipient_id = ?)
            ORDER BY m.created_at ASC, m.id ASC
            """,
            (current_user.id, peer_id, peer_id, current_user.id),
        )
        rows = await msg_cur.fetchall()

    messages = [Message.from_row(r).to_dict() for r in rows]
    # Keep most recent page_size messages via generator chunking when history grows large
    batched = list(chunk_items(messages, page_size))
    recent_messages = batched[-1] if batched else []
    return {"peer": peer.to_public_dict(), "messages": recent_messages}


@router.post("", status_code=status.HTTP_201_CREATED)
@require_auth
async def send_encrypted_message(
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Persist an E2EE private message (ciphertext only) and notify the recipient."""
    now = utc_now_iso()
    async with get_db() as db:
        peer_cur = await db.execute(
            "SELECT id FROM users WHERE id = ?", (payload.recipient_id,)
        )
        if await peer_cur.fetchone() is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Recipient not found"
            )

        cursor = await db.execute(
            """
            INSERT INTO messages (
                sender_id, recipient_id, ciphertext, nonce,
                sender_copy_ciphertext, sender_copy_nonce, is_read, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                current_user.id,
                payload.recipient_id,
                payload.ciphertext,
                payload.nonce,
                payload.sender_copy_ciphertext,
                payload.sender_copy_nonce,
                now,
            ),
        )
        msg_id = cursor.lastrowid

        if payload.recipient_id != current_user.id:
            await db.execute(
                """
                INSERT INTO notifications (
                    user_id, actor_id, type, reference_id, message, is_read, created_at
                ) VALUES (?, ?, 'message', ?, ?, 0, ?)
                """,
                (
                    payload.recipient_id,
                    current_user.id,
                    msg_id,
                    f"{current_user.full_name} (@{current_user.username}) sent you a private message.",
                    now,
                ),
            )
        await db.commit()

        row_cur = await db.execute(
            """
            SELECT m.*, su.username AS sender_username, ru.username AS recipient_username
            FROM messages m
            JOIN users su ON su.id = m.sender_id
            JOIN users ru ON ru.id = m.recipient_id
            WHERE m.id = ?
            """,
            (msg_id,),
        )
        message = Message.from_row(await row_cur.fetchone())

    return {"message": message.to_dict()}
