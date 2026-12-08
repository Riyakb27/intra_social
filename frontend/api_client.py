"""AsyncIO HTTP client connecting the Streamlit frontend to the FastAPI backend."""

from __future__ import annotations

import asyncio
import concurrent.futures
import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_API_URL = os.getenv("FRONTEND_API_URL", "http://127.0.0.1:8000").rstrip("/")
_SSL_VERIFY_RAW = os.getenv("SSL_VERIFY", "false").strip().lower()
SSL_VERIFY: bool | str = True if _SSL_VERIFY_RAW == "true" else False


class APIError(Exception):
    """Raised when the backend API returns an error or cannot be reached."""

    def __init__(self, message: str, status_code: int = 0):
        super().__init__(message)
        self.status_code = status_code


def run_async(coro):
    """Execute an async coroutine safely from synchronous Streamlit callbacks."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class IntraSocialClient:
    """Async REST client for IntraSocial."""

    def __init__(self, base_url: str = DEFAULT_API_URL, token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.token = token

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(verify=SSL_VERIFY, timeout=15.0) as client:
                response = await client.request(
                    method,
                    url,
                    headers=self._headers(),
                    json=json,
                    params=params,
                )
        except httpx.RequestError as exc:
            raise APIError(f"Cannot reach backend at {self.base_url}: {exc}") from exc

        if response.status_code >= 400:
            detail = "Request failed"
            try:
                body = response.json()
                raw_detail = body.get("detail", detail)
                if isinstance(raw_detail, list):
                    detail = "; ".join(
                        str(err.get("msg", err)) for err in raw_detail
                    )
                else:
                    detail = str(raw_detail)
            except Exception:
                detail = response.text or detail
            raise APIError(detail, status_code=response.status_code)

        return response.json()

    # --- Auth ---
    async def register(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/api/auth/register", json=payload)

    async def login(self, username_or_email: str, password: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/api/auth/login",
            json={"username_or_email": username_or_email, "password": password},
        )

    async def logout(self) -> dict[str, Any]:
        return await self._request("POST", "/api/auth/logout")

    # --- Dashboard Concurrent Fetch ---
    async def fetch_dashboard_bundle(self, page: int = 1, page_size: int = 10) -> dict[str, Any]:
        """Concurrently fetch dashboard summary and paginated feed."""
        summary, feed = await asyncio.gather(
            self._request("GET", "/api/dashboard/summary"),
            self._request("GET", "/api/posts", params={"page": page, "page_size": page_size}),
        )
        return {"summary": summary, "feed": feed}

    async def fetch_summary(self) -> dict[str, Any]:
        return await self._request("GET", "/api/dashboard/summary")

    # --- Posts ---
    async def get_posts(
        self,
        page: int = 1,
        page_size: int = 10,
        q: str | None = None,
        author_id: int | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"page": page, "page_size": page_size}
        if q:
            params["q"] = q
        if author_id is not None:
            params["author_id"] = author_id
        return await self._request("GET", "/api/posts", params=params)

    async def create_post(self, content: str) -> dict[str, Any]:
        return await self._request("POST", "/api/posts", json={"content": content})

    async def update_post(self, post_id: int, content: str) -> dict[str, Any]:
        return await self._request("PUT", f"/api/posts/{post_id}", json={"content": content})

    async def delete_post(self, post_id: int) -> dict[str, Any]:
        return await self._request("DELETE", f"/api/posts/{post_id}")

    async def toggle_like(self, post_id: int) -> dict[str, Any]:
        return await self._request("POST", f"/api/posts/{post_id}/like")

    async def add_comment(self, post_id: int, content: str) -> dict[str, Any]:
        return await self._request(
            "POST", f"/api/posts/{post_id}/comments", json={"content": content}
        )

    async def delete_comment(self, post_id: int, comment_id: int) -> dict[str, Any]:
        return await self._request("DELETE", f"/api/posts/{post_id}/comments/{comment_id}")

    # --- Users / Profiles ---
    async def list_users(self, q: str | None = None) -> dict[str, Any]:
        params = {"q": q} if q else None
        return await self._request("GET", "/api/users", params=params)

    async def get_profile_bundle(self, user_id: int) -> dict[str, Any]:
        """Concurrently fetch user profile details and their recent posts."""
        profile, posts = await asyncio.gather(
            self._request("GET", f"/api/users/{user_id}"),
            self.get_posts(page=1, page_size=20, author_id=user_id),
        )
        return {"profile": profile, "posts": posts}

    async def update_profile(
        self, full_name: str, department: str, bio: str
    ) -> dict[str, Any]:
        return await self._request(
            "PUT",
            "/api/users/me",
            json={"full_name": full_name, "department": department, "bio": bio},
        )

    # --- Private Messages ---
    async def get_conversations(self) -> dict[str, Any]:
        return await self._request("GET", "/api/messages/conversations")

    async def get_thread(self, peer_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/api/messages/{peer_id}")

    async def send_message(
        self,
        recipient_id: int,
        ciphertext: str,
        nonce: str,
        sender_copy_ciphertext: str,
        sender_copy_nonce: str,
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/api/messages",
            json={
                "recipient_id": recipient_id,
                "ciphertext": ciphertext,
                "nonce": nonce,
                "sender_copy_ciphertext": sender_copy_ciphertext,
                "sender_copy_nonce": sender_copy_nonce,
            },
        )

    # --- Notifications ---
    async def get_notifications(self) -> dict[str, Any]:
        return await self._request("GET", "/api/notifications")

    async def mark_notification_read(self, notification_id: int) -> dict[str, Any]:
        return await self._request("POST", f"/api/notifications/{notification_id}/read")

    async def mark_all_notifications_read(self) -> dict[str, Any]:
        return await self._request("POST", "/api/notifications/read-all")

    # --- Search ---
    async def search_all(self, query: str) -> dict[str, Any]:
        """Concurrently search both users and posts."""
        users, posts = await asyncio.gather(
            self.list_users(q=query),
            self.get_posts(page=1, page_size=20, q=query),
        )
        return {"users": users, "posts": posts}
