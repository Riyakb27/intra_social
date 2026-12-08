"""Authentication and ownership access-control decorators and FastAPI dependencies."""

from __future__ import annotations

import datetime
import functools
from typing import Any, Callable, Coroutine

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.database import get_db
from backend.models import User
from backend.security import hash_session_token

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> User:
    """Resolve and validate the currently authenticated user from a Bearer token."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    token_hash = hash_session_token(credentials.credentials)
    async with get_db() as db:
        cursor = await db.execute(
            """
            SELECT u.*, s.expires_at, s.revoked
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        )
        row = await cursor.fetchone()
    if row is None or row["revoked"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked session",
        )
    expires_at = datetime.datetime.fromisoformat(row["expires_at"])
    if expires_at <= datetime.datetime.now(datetime.timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired",
        )
    return User.from_row(row)


def require_auth(
    func: Callable[..., Coroutine[Any, Any, Any]],
) -> Callable[..., Coroutine[Any, Any, Any]]:
    """Decorator enforcing that a valid authenticated User is present on the call."""

    @functools.wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        current_user = kwargs.get("current_user")
        if current_user is None or not isinstance(current_user, User) or current_user.id <= 0:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )
        return await func(*args, **kwargs)

    return wrapper


_ALLOWED_TABLES = {
    "posts": "author_id",
    "comments": "author_id",
    "notifications": "user_id",
}


def require_owner(
    table_name: str,
    id_param: str = "post_id",
    owner_column: str | None = None,
) -> Callable[
    [Callable[..., Coroutine[Any, Any, Any]]],
    Callable[..., Coroutine[Any, Any, Any]],
]:
    """Decorator factory verifying resource existence and ownership before executing handler."""
    if table_name not in _ALLOWED_TABLES:
        raise ValueError(f"Unsupported resource table for ownership check: {table_name}")
    resolved_owner_col = owner_column or _ALLOWED_TABLES[table_name]

    def decorator(
        func: Callable[..., Coroutine[Any, Any, Any]],
    ) -> Callable[..., Coroutine[Any, Any, Any]]:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            current_user: User | None = kwargs.get("current_user")
            if current_user is None or not isinstance(current_user, User):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Authentication required",
                )
            resource_id = kwargs.get(id_param)
            if resource_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Missing resource identifier: {id_param}",
                )

            async with get_db() as db:
                cursor = await db.execute(
                    f"SELECT id, {resolved_owner_col} AS owner_id FROM {table_name} WHERE id = ?",
                    (resource_id,),
                )
                row = await cursor.fetchone()

            if row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Resource not found",
                )
            if int(row["owner_id"]) != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: you do not own this resource",
                )
            return await func(*args, **kwargs)

        return wrapper

    return decorator
