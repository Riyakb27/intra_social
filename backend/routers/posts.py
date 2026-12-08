"""Post CRUD, paginated feed, likes, comments, and post search routes."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.database import get_db
from backend.decorators import get_current_user, require_auth, require_owner
from backend.generators import iter_serialized_posts, stream_feed_batches
from backend.models import Comment, Post, User
from backend.schemas import CommentCreateRequest, PostCreateRequest, PostUpdateRequest
from backend.security import utc_now_iso

router = APIRouter(prefix="/api/posts", tags=["Posts"])


async def _fetch_single_post(post_id: int, current_user_id: int) -> Post | None:
    async with get_db() as db:
        cursor = await db.execute(
            """
            SELECT
                p.*,
                u.username AS author_username,
                u.full_name AS author_full_name,
                u.department AS author_department,
                (SELECT COUNT(*) FROM post_likes pl WHERE pl.post_id = p.id) AS like_count,
                (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count,
                EXISTS(
                    SELECT 1 FROM post_likes pl2
                    WHERE pl2.post_id = p.id AND pl2.user_id = ?
                ) AS liked_by_me
            FROM posts p
            JOIN users u ON u.id = p.author_id
            WHERE p.id = ?
            """,
            (current_user_id, post_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        comment_cur = await db.execute(
            """
            SELECT c.*, u.username AS author_username, u.full_name AS author_full_name
            FROM comments c
            JOIN users u ON u.id = c.author_id
            WHERE c.post_id = ?
            ORDER BY c.created_at ASC, c.id ASC
            """,
            (post_id,),
        )
        comment_rows = await comment_cur.fetchall()
    comments = [Comment.from_row(c) for c in comment_rows]
    return Post.from_row(row, comments=comments)


@router.get("")
@require_auth
async def get_feed(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    q: Optional[str] = Query(default=None, max_length=150),
    author_id: Optional[int] = Query(default=None, gt=0),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Return a paginated feed using generator-based batch loading."""
    offset = (page - 1) * page_size
    search = q.strip() if q else ""

    async def _count_posts() -> int:
        async with get_db() as db:
            conditions = []
            params: list = []
            if search:
                conditions.append(
                    "(p.content LIKE ? OR u.username LIKE ? OR u.full_name LIKE ?)"
                )
                term = f"%{search}%"
                params.extend([term, term, term])
            if author_id is not None:
                conditions.append("p.author_id = ?")
                params.append(author_id)
            where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            cursor = await db.execute(
                f"SELECT COUNT(*) AS cnt FROM posts p JOIN users u ON u.id = p.author_id {where_sql}",
                params,
            )
            row = await cursor.fetchone()
            return int(row["cnt"])

    async def _load_page() -> list[dict]:
        async with get_db() as db:
            if author_id is not None:
                # Filter by author_id directly when requested on profile view
                conditions = ["p.author_id = ?"]
                params: list = [current_user.id, author_id]
                if search:
                    conditions.append(
                        "(p.content LIKE ? OR u.username LIKE ? OR u.full_name LIKE ?)"
                    )
                    term = f"%{search}%"
                    params.extend([term, term, term])
                where_sql = f"WHERE {' AND '.join(conditions)}"
                cursor = await db.execute(
                    f"""
                    SELECT
                        p.*,
                        u.username AS author_username,
                        u.full_name AS author_full_name,
                        u.department AS author_department,
                        (SELECT COUNT(*) FROM post_likes pl WHERE pl.post_id = p.id) AS like_count,
                        (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count,
                        EXISTS(
                            SELECT 1 FROM post_likes pl2
                            WHERE pl2.post_id = p.id AND pl2.user_id = ?
                        ) AS liked_by_me
                    FROM posts p
                    JOIN users u ON u.id = p.author_id
                    {where_sql}
                    ORDER BY p.created_at DESC, p.id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (*params, page_size, offset),
                )
                rows = await cursor.fetchall()
                posts: list[Post] = []
                for r in rows:
                    hydrated = await _fetch_single_post(int(r["id"]), current_user.id)
                    if hydrated:
                        posts.append(hydrated)
                return list(iter_serialized_posts(posts, page_size))

            gen = stream_feed_batches(
                db=db,
                current_user_id=current_user.id,
                batch_size=page_size,
                start_offset=offset,
                search_query=search or None,
            )
            try:
                batch = await anext(gen)
            except StopAsyncIteration:
                return []
            finally:
                await gen.aclose()
            return list(iter_serialized_posts(batch, page_size))

    total, items = await asyncio.gather(_count_posts(), _load_page())
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "has_more": (offset + len(items)) < total,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
@require_auth
async def create_post(
    payload: PostCreateRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Create a new post authored by the authenticated user."""
    now = utc_now_iso()
    async with get_db() as db:
        cursor = await db.execute(
            "INSERT INTO posts (author_id, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (current_user.id, payload.content, now, now),
        )
        post_id = cursor.lastrowid
        await db.commit()
    post = await _fetch_single_post(int(post_id), current_user.id)
    return {"post": post.to_dict()}


@router.put("/{post_id}")
@require_auth
@require_owner("posts", "post_id")
async def update_post(
    post_id: int,
    payload: PostUpdateRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Update an existing post owned by the authenticated user."""
    now = utc_now_iso()
    async with get_db() as db:
        await db.execute(
            "UPDATE posts SET content = ?, updated_at = ? WHERE id = ?",
            (payload.content, now, post_id),
        )
        await db.commit()
    post = await _fetch_single_post(post_id, current_user.id)
    return {"post": post.to_dict()}


@router.delete("/{post_id}")
@require_auth
@require_owner("posts", "post_id")
async def delete_post(
    post_id: int,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Delete a post owned by the authenticated user."""
    async with get_db() as db:
        await db.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        await db.commit()
    return {"message": "Post deleted", "post_id": post_id}


@router.post("/{post_id}/like")
@require_auth
async def toggle_like(
    post_id: int,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Toggle like status on a post and notify the author on new likes."""
    now = utc_now_iso()
    async with get_db() as db:
        post_cur = await db.execute(
            "SELECT id, author_id FROM posts WHERE id = ?", (post_id,)
        )
        post_row = await post_cur.fetchone()
        if post_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

        like_cur = await db.execute(
            "SELECT 1 FROM post_likes WHERE post_id = ? AND user_id = ?",
            (post_id, current_user.id),
        )
        existing = await like_cur.fetchone()
        if existing is not None:
            await db.execute(
                "DELETE FROM post_likes WHERE post_id = ? AND user_id = ?",
                (post_id, current_user.id),
            )
            liked = False
        else:
            await db.execute(
                "INSERT INTO post_likes (post_id, user_id, created_at) VALUES (?, ?, ?)",
                (post_id, current_user.id, now),
            )
            liked = True
            if int(post_row["author_id"]) != current_user.id:
                await db.execute(
                    """
                    INSERT INTO notifications (
                        user_id, actor_id, type, reference_id, message, is_read, created_at
                    ) VALUES (?, ?, 'like', ?, ?, 0, ?)
                    """,
                    (
                        int(post_row["author_id"]),
                        current_user.id,
                        post_id,
                        f"{current_user.full_name} (@{current_user.username}) liked your post.",
                        now,
                    ),
                )
        await db.commit()

    updated = await _fetch_single_post(post_id, current_user.id)
    return {"liked": liked, "post": updated.to_dict()}


@router.post("/{post_id}/comments", status_code=status.HTTP_201_CREATED)
@require_auth
async def add_comment(
    post_id: int,
    payload: CommentCreateRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Add a comment to a post and notify the post author."""
    now = utc_now_iso()
    async with get_db() as db:
        post_cur = await db.execute(
            "SELECT id, author_id FROM posts WHERE id = ?", (post_id,)
        )
        post_row = await post_cur.fetchone()
        if post_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

        c_cur = await db.execute(
            "INSERT INTO comments (post_id, author_id, content, created_at) VALUES (?, ?, ?, ?)",
            (post_id, current_user.id, payload.content, now),
        )
        comment_id = c_cur.lastrowid

        if int(post_row["author_id"]) != current_user.id:
            await db.execute(
                """
                INSERT INTO notifications (
                    user_id, actor_id, type, reference_id, message, is_read, created_at
                ) VALUES (?, ?, 'comment', ?, ?, 0, ?)
                """,
                (
                    int(post_row["author_id"]),
                    current_user.id,
                    post_id,
                    f"{current_user.full_name} (@{current_user.username}) commented on your post.",
                    now,
                ),
            )
        await db.commit()

        row_cur = await db.execute(
            """
            SELECT c.*, u.username AS author_username, u.full_name AS author_full_name
            FROM comments c
            JOIN users u ON u.id = c.author_id
            WHERE c.id = ?
            """,
            (comment_id,),
        )
        comment = Comment.from_row(await row_cur.fetchone())

    return {"comment": comment.to_dict()}


@router.delete("/{post_id}/comments/{comment_id}")
@require_auth
@require_owner("comments", "comment_id")
async def delete_comment(
    post_id: int,
    comment_id: int,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Delete a comment owned by the authenticated user."""
    async with get_db() as db:
        await db.execute(
            "DELETE FROM comments WHERE id = ? AND post_id = ?", (comment_id, post_id)
        )
        await db.commit()
    return {"message": "Comment deleted", "comment_id": comment_id}
