"""Authentication routes: register, login, logout, and session check."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.database import get_db
from backend.decorators import get_current_user, require_auth
from backend.models import User
from backend.schemas import LoginRequest, RegisterRequest
from backend.security import (
    generate_encrypted_keypair,
    generate_session_token,
    hash_password,
    hash_session_token,
    needs_rehash,
    utc_now_iso,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
_bearer_scheme = HTTPBearer(auto_error=False)


def _key_bundle_from_user(user: User) -> dict[str, str]:
    return {
        "public_key": user.public_key,
        "encrypted_private_key": user.encrypted_private_key,
        "key_salt": user.key_salt,
        "key_nonce": user.key_nonce,
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest) -> dict:
    """Register a new user account, store E2EE key bundle, and return an active session."""
    now = utc_now_iso()
    password_hash = hash_password(payload.password)

    if (
        payload.public_key
        and payload.encrypted_private_key
        and payload.key_salt
        and payload.key_nonce
    ):
        key_bundle = {
            "public_key": payload.public_key,
            "encrypted_private_key": payload.encrypted_private_key,
            "key_salt": payload.key_salt,
            "key_nonce": payload.key_nonce,
        }
    else:
        key_bundle = generate_encrypted_keypair(payload.password)

    async with get_db() as db:
        existing_cursor = await db.execute(
            "SELECT id FROM users WHERE username = ? OR email = ?",
            (payload.username, payload.email),
        )
        if await existing_cursor.fetchone() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username or email is already registered",
            )

        cursor = await db.execute(
            """
            INSERT INTO users (
                username, email, full_name, department, bio, password_hash,
                public_key, encrypted_private_key, key_salt, key_nonce,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.username,
                payload.email,
                payload.full_name,
                payload.department,
                payload.bio,
                password_hash,
                key_bundle["public_key"],
                key_bundle["encrypted_private_key"],
                key_bundle["key_salt"],
                key_bundle["key_nonce"],
                now,
                now,
            ),
        )
        user_id = cursor.lastrowid
        raw_token, token_hash, expires_at = generate_session_token()
        await db.execute(
            """
            INSERT INTO sessions (token_hash, user_id, expires_at, created_at, revoked)
            VALUES (?, ?, ?, ?, 0)
            """,
            (token_hash, user_id, expires_at, now),
        )
        await db.commit()

        user_cursor = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        user = User.from_row(await user_cursor.fetchone())

    return {
        "access_token": raw_token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": user.to_public_dict(),
        "key_bundle": _key_bundle_from_user(user),
    }


@router.post("/login")
async def login(payload: LoginRequest) -> dict:
    """Authenticate an existing user with Argon2 and issue a new session token."""
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT * FROM users WHERE username = ? OR email = ?",
            (payload.username_or_email, payload.username_or_email.lower()),
        )
        row = await cursor.fetchone()
        if row is None or not verify_password(row["password_hash"], payload.password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username/email or password",
            )

        user = User.from_row(row)
        now = utc_now_iso()
        if needs_rehash(user.password_hash):
            new_hash = hash_password(payload.password)
            await db.execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                (new_hash, now, user.id),
            )

        raw_token, token_hash, expires_at = generate_session_token()
        await db.execute(
            """
            INSERT INTO sessions (token_hash, user_id, expires_at, created_at, revoked)
            VALUES (?, ?, ?, ?, 0)
            """,
            (token_hash, user.id, expires_at, now),
        )
        await db.commit()

    return {
        "access_token": raw_token,
        "token_type": "bearer",
        "expires_at": expires_at,
        "user": user.to_public_dict(),
        "key_bundle": _key_bundle_from_user(user),
    }


@router.post("/logout")
@require_auth
async def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Revoke the active session token."""
    if credentials and credentials.credentials:
        token_hash = hash_session_token(credentials.credentials)
        async with get_db() as db:
            await db.execute(
                "UPDATE sessions SET revoked = 1 WHERE token_hash = ? AND user_id = ?",
                (token_hash, current_user.id),
            )
            await db.commit()
    return {"message": "Logged out successfully"}


@router.get("/me")
@require_auth
async def me(current_user: User = Depends(get_current_user)) -> dict:
    """Return the authenticated user's profile and encrypted key bundle."""
    return {
        "user": current_user.to_public_dict(),
        "key_bundle": _key_bundle_from_user(current_user),
    }
