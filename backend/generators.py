"""Generator utilities for memory-efficient paginated feed and search loading."""

from __future__ import annotations

from typing import Any, AsyncIterator, Iterable, Iterator, Sequence, TypeVar

import aiosqlite

from backend.models import Comment, Post

T = TypeVar("T")


def chunk_items(items: Iterable[T], page_size: int) -> Iterator[list[T]]:
    """Synchronously yield slices of items of length up to page_size."""
    if page_size <= 0:
        raise ValueError("page_size must be positive")
    batch: list[T] = []
    for item in items:
        batch.append(item)
        if len(batch) >= page_size:
            yield batch
            batch = []
    if batch:
        yield batch


def iter_serialized_posts(posts: Sequence[Post], limit: int) -> Iterator[dict[str, Any]]:
    """Yield serialized post dicts lazily up to the requested page limit."""
    yielded = 0
    for post in posts:
        if yielded >= limit:
            break
        yield post.to_dict()
        yielded += 1


async def stream_feed_batches(
    db: aiosqlite.Connection,
    current_user_id: int,
    batch_size: int = 10,
    start_offset: int = 0,
    search_query: str | None = None,
) -> AsyncIterator[list[Post]]:
    """Asynchronously yield hydrated Post batches from SQLite without loading the full table."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    offset = max(0, start_offset)
    normalized_q = search_query.strip() if search_query else ""
    where_clause = ""
    base_params: list[Any] = [current_user_id]
    if normalized_q:
        where_clause = "WHERE p.content LIKE ? OR u.username LIKE ? OR u.full_name LIKE ?"
        like_term = f"%{normalized_q}%"
        base_params.extend([like_term, like_term, like_term])

    while True:
        query = f"""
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
            {where_clause}
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT ? OFFSET ?
        """
        cursor = await db.execute(query, (*base_params, batch_size, offset))
        post_rows = await cursor.fetchall()
        if not post_rows:
            break

        post_ids = [int(row["id"]) for row in post_rows]
        placeholders = ",".join("?" for _ in post_ids)
        comment_cursor = await db.execute(
            f"""
            SELECT c.*, u.username AS author_username, u.full_name AS author_full_name
            FROM comments c
            JOIN users u ON u.id = c.author_id
            WHERE c.post_id IN ({placeholders})
            ORDER BY c.created_at ASC, c.id ASC
            """,
            post_ids,
        )
        comment_rows = await comment_cursor.fetchall()
        comments_by_post: dict[int, list[Comment]] = {pid: [] for pid in post_ids}
        for c_row in comment_rows:
            comment = Comment.from_row(c_row)
            comments_by_post[comment.post_id].append(comment)

        posts = [
            Post.from_row(row, comments=comments_by_post.get(int(row["id"]), []))
            for row in post_rows
        ]
        yield posts

        if len(post_rows) < batch_size:
            break
        offset += len(post_rows)
