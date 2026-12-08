"""Notification routes: list, unread counts, and mark read."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from backend.database import get_db
from backend.decorators import get_current_user, require_auth, require_owner
from backend.models import Notification, User

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


@router.get("")
@require_auth
async def list_notifications(
    current_user: User = Depends(get_current_user),
) -> dict:
    """List the user's notifications and unread count concurrently."""

    async def _fetch_items() -> list[dict]:
        async with get_db() as db:
            cursor = await db.execute(
                """
                SELECT n.*, u.username AS actor_username, u.full_name AS actor_full_name
                FROM notifications n
                JOIN users u ON u.id = n.actor_id
                WHERE n.user_id = ?
                ORDER BY n.created_at DESC, n.id DESC
                LIMIT 100
                """,
                (current_user.id,),
            )
            rows = await cursor.fetchall()
            return [Notification.from_row(r).to_dict() for r in rows]

    async def _fetch_unread() -> int:
        async with get_db() as db:
            cursor = await db.execute(
                "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
                (current_user.id,),
            )
            row = await cursor.fetchone()
            return int(row["cnt"])

    items, unread_count = await asyncio.gather(_fetch_items(), _fetch_unread())
    return {"items": items, "unread_count": unread_count}


@router.post("/{notification_id}/read")
@require_auth
@require_owner("notifications", "notification_id", owner_column="user_id")
async def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Mark a single notification owned by the user as read."""
    async with get_db() as db:
        await db.execute(
            "UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
            (notification_id, current_user.id),
        )
        await db.commit()
    return {"message": "Notification marked as read", "notification_id": notification_id}


@router.post("/read-all")
@require_auth
async def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
) -> dict:
    """Mark all notifications for the current user as read."""
    async with get_db() as db:
        await db.execute(
            "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
            (current_user.id,),
        )
        await db.commit()
    return {"message": "All notifications marked as read"}
