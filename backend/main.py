"""FastAPI application entrypoint for IntraSocial."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import settings
from backend.database import get_db, init_db
from backend.decorators import get_current_user, require_auth
from backend.models import User
from backend.routers import auth, messages, notifications, posts, users


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite schema on startup."""
    await init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    description="LAN-Based Internal Social Media Platform REST API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(posts.router)
app.include_router(messages.router)
app.include_router(notifications.router)


@app.get("/api/health", tags=["System"])
async def health_check() -> dict:
    """Lightweight health check endpoint for LAN diagnostics."""
    return {"status": "ok", "app": settings.app_name}


@app.get("/api/dashboard/summary", tags=["System"])
@require_auth
async def dashboard_summary(current_user: User = Depends(get_current_user)) -> dict:
    """Concurrently aggregate unread notification, unread message, and post counts."""

    async def _count(query: str, params: tuple) -> int:
        async with get_db() as db:
            cur = await db.execute(query, params)
            row = await cur.fetchone()
            return int(row["cnt"])

    unread_notifications, unread_messages, total_posts, total_users = await asyncio.gather(
        _count(
            "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
            (current_user.id,),
        ),
        _count(
            "SELECT COUNT(*) AS cnt FROM messages WHERE recipient_id = ? AND is_read = 0",
            (current_user.id,),
        ),
        _count("SELECT COUNT(*) AS cnt FROM posts", ()),
        _count("SELECT COUNT(*) AS cnt FROM users", ()),
    )

    return {
        "unread_notifications": unread_notifications,
        "unread_messages": unread_messages,
        "total_posts": total_posts,
        "total_users": total_users,
    }
