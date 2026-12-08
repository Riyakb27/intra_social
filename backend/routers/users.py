"""User profile and user search routes."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.database import get_db
from backend.decorators import get_current_user, require_auth
from backend.models import User
from backend.schemas import ProfileUpdateRequest
from backend.security import utc_now_iso

router = APIRouter(prefix="/api/users", tags=["Users"])


@router.get("")
@require_auth
async def list_or_search_users(
    q: Optional[str] = Query(default=None, max_length=100),
    current_user: User = Depends(get_current_user),
) -> dict:
    """List or search registered users by username, full name, or department."""
    search = q.strip() if q else ""
    async with get_db() as db:
        if search:
            term = f"%{search}%"
            cursor = await db.execute(
                """
                SELECT * FROM users
                WHERE username LIKE ? OR full_name LIKE ? OR department LIKE ?
                ORDER BY full_name ASC, username ASC
                LIMIT 50
                """,
                (term, term, term),
            )
        else:
            cursor = await db.execute(
                "SELECT * FROM users ORDER BY full_name ASC, username ASC LIMIT 100"
            )
        rows = await cursor.fetchall()
    users = [User.from_row(row).to_public_dict() for row in rows]
    return {"users": users, "count": len(users)}


@router.get("/{user_id}")
@require_auth
async def get_user_profile(
    user_id: int,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Retrieve a user's public profile along with activity counts concurrently."""

    async def _fetch_user() -> User | None:
        async with get_db() as db:
            cursor = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            row = await cursor.fetchone()
            return User.from_row(row) if row else None

    async def _fetch_stats() -> dict[str, int]:
        async with get_db() as db:
            post_cur = await db.execute(
                "SELECT COUNT(*) AS cnt FROM posts WHERE author_id = ?", (user_id,)
            )
            comment_cur = await db.execute(
                "SELECT COUNT(*) AS cnt FROM comments WHERE author_id = ?", (user_id,)
            )
            likes_cur = await db.execute(
                """
                SELECT COUNT(*) AS cnt FROM post_likes pl
                JOIN posts p ON p.id = pl.post_id
                WHERE p.author_id = ?
                """,
                (user_id,),
            )
            p_row, c_row, l_row = await asyncio.gather(
                post_cur.fetchone(), comment_cur.fetchone(), likes_cur.fetchone()
            )
            return {
                "posts_count": int(p_row["cnt"]),
                "comments_count": int(c_row["cnt"]),
                "likes_received": int(l_row["cnt"]),
            }

    user, stats = await asyncio.gather(_fetch_user(), _fetch_stats())
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return {"user": user.to_public_dict(), "stats": stats}


@router.put("/me")
@require_auth
async def update_my_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Update the authenticated user's profile fields."""
    now = utc_now_iso()
    async with get_db() as db:
        await db.execute(
            """
            UPDATE users
            SET full_name = ?, department = ?, bio = ?, updated_at = ?
            WHERE id = ?
            """,
            (payload.full_name, payload.department, payload.bio, now, current_user.id),
        )
        await db.commit()
        cursor = await db.execute("SELECT * FROM users WHERE id = ?", (current_user.id,))
        updated = User.from_row(await cursor.fetchone())
    return {"user": updated.to_public_dict()}
