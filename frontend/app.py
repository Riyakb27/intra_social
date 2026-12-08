"""Main Streamlit application entrypoint for IntraSocial."""

from __future__ import annotations

import html
import sys
from pathlib import Path

import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from frontend.api_client import DEFAULT_API_URL, APIError, IntraSocialClient, run_async
from frontend.views.auth_view import render_auth_view
from frontend.views.feed_view import render_feed_view
from frontend.views.messages_view import render_messages_view
from frontend.views.notifications_view import render_notifications_view
from frontend.views.profile_view import render_profile_view
from frontend.views.search_view import render_search_view

st.set_page_config(
    page_title="IntraSocial",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    :root {
        --navy-primary: #0F294A;
        --navy-accent: #1E3A8A;
        --bg-white: #FFFFFF;
        --bg-subtle: #F8FAFC;
        --border-slate: #E2E8F0;
        --text-main: #0F172A;
        --text-muted: #64748B;
    }

    .stApp {
        background-color: var(--bg-white);
        color: var(--text-main);
    }

    section[data-testid="stSidebar"] {
        background-color: var(--bg-subtle);
        border-right: 1px solid var(--border-slate);
    }

    .intra-hero {
        text-align: center;
        padding: 1.5rem 1rem 1rem 1rem;
        border-bottom: 2px solid var(--navy-primary);
        margin-bottom: 1.25rem;
    }

    .intra-brand {
        font-size: 2rem;
        font-weight: 700;
        color: var(--navy-primary);
        letter-spacing: -0.02em;
    }

    .intra-subtitle {
        font-size: 0.95rem;
        color: var(--text-muted);
        margin-top: 0.25rem;
    }

    .sidebar-brand {
        font-size: 1.4rem;
        font-weight: 700;
        color: var(--navy-primary);
        padding-bottom: 0.5rem;
        border-bottom: 2px solid var(--navy-primary);
        margin-bottom: 0.75rem;
    }

    .sidebar-user {
        background-color: var(--bg-white);
        border: 1px solid var(--border-slate);
        border-radius: 6px;
        padding: 0.75rem;
        margin-bottom: 1rem;
    }

    .sidebar-user-name {
        font-weight: 600;
        color: var(--navy-primary);
        font-size: 0.98rem;
    }

    .sidebar-user-handle {
        color: var(--text-muted);
        font-size: 0.85rem;
    }

    .page-title {
        color: var(--navy-primary);
        font-weight: 700;
        border-bottom: 1px solid var(--border-slate);
        padding-bottom: 0.4rem;
        margin-bottom: 1rem;
    }

    .section-title {
        color: var(--navy-primary);
        font-weight: 600;
        font-size: 1.05rem;
        margin-bottom: 0.6rem;
    }

    .post-header {
        margin-bottom: 0.4rem;
    }

    .post-author {
        font-weight: 600;
        color: var(--navy-primary);
        margin-right: 0.4rem;
    }

    .post-meta {
        font-size: 0.82rem;
        color: var(--text-muted);
    }

    .post-body {
        color: var(--text-main);
        line-height: 1.5;
        margin: 0.5rem 0 0.8rem 0;
        word-break: break-word;
    }

    .comment-count-label {
        padding-top: 0.45rem;
        font-size: 0.88rem;
        color: var(--text-muted);
        font-weight: 500;
    }

    .comment-item {
        background-color: var(--bg-subtle);
        border-left: 3px solid var(--navy-accent);
        padding: 0.5rem 0.75rem;
        margin-bottom: 0.4rem;
        border-radius: 0 4px 4px 0;
    }

    .pagination-info {
        text-align: center;
        padding-top: 0.5rem;
        color: var(--text-muted);
        font-size: 0.9rem;
    }

    .profile-name {
        font-size: 1.35rem;
        font-weight: 700;
        color: var(--navy-primary);
    }

    .profile-meta {
        font-size: 0.9rem;
        color: var(--text-muted);
        margin-bottom: 0.6rem;
    }

    .profile-bio {
        color: var(--text-main);
        margin-bottom: 0.75rem;
    }

    .msg-bubble-mine {
        background-color: #EFF6FF;
        border: 1px solid #BFDBFE;
        border-left: 4px solid var(--navy-primary);
        padding: 0.65rem 0.85rem;
        border-radius: 6px;
        margin-bottom: 0.6rem;
    }

    .msg-bubble-theirs {
        background-color: var(--bg-subtle);
        border: 1px solid var(--border-slate);
        border-left: 4px solid #64748B;
        padding: 0.65rem 0.85rem;
        border-radius: 6px;
        margin-bottom: 0.6rem;
    }

    .msg-meta {
        font-size: 0.78rem;
        color: var(--text-muted);
        margin-bottom: 0.25rem;
    }

    .notif-unread {
        border-left: 4px solid var(--navy-primary);
        padding-left: 0.75rem;
    }

    .notif-read {
        border-left: 4px solid var(--border-slate);
        padding-left: 0.75rem;
        opacity: 0.85;
    }

    .notif-badge {
        font-size: 0.75rem;
        font-weight: 700;
        color: var(--navy-accent);
        letter-spacing: 0.03em;
    }

    .notif-msg {
        margin: 0.25rem 0;
        color: var(--text-main);
    }

    div.stButton > button[kind="primary"] {
        background-color: var(--navy-primary);
        border-color: var(--navy-primary);
        color: #FFFFFF;
    }

    div.stButton > button[kind="primary"]:hover {
        background-color: var(--navy-accent);
        border-color: var(--navy-accent);
    }

    @media (max-width: 768px) {
        .block-container {
            padding-left: 1rem !important;
            padding-right: 1rem !important;
        }
    }
</style>
"""


def _clear_session() -> None:
    for key in [
        "token",
        "user",
        "private_key_b64",
        "nav_page",
        "selected_profile_id",
        "selected_chat_peer_id",
        "feed_page",
        "last_search_query",
    ]:
        st.session_state.pop(key, None)


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

    api_url = st.session_state.get("api_url", DEFAULT_API_URL)
    token = st.session_state.get("token")
    current_user = st.session_state.get("user")

    if not token or not current_user:
        render_auth_view(api_url)
        return

    client = IntraSocialClient(base_url=api_url, token=token)

    try:
        summary = run_async(client.fetch_summary())
    except APIError as exc:
        if exc.status_code == 401:
            _clear_session()
            st.error("Your session has expired. Please sign in again.")
            st.rerun()
        summary = {
            "unread_messages": 0,
            "unread_notifications": 0,
            "total_posts": 0,
            "total_users": 0,
        }

    if "nav_page" not in st.session_state:
        st.session_state["nav_page"] = "Feed"

    with st.sidebar:
        st.markdown("<div class='sidebar-brand'>IntraSocial</div>", unsafe_allow_html=True)
        st.markdown(
            f"""
            <div class="sidebar-user">
                <div class="sidebar-user-name">{html.escape(current_user['full_name'])}</div>
                <div class="sidebar-user-handle">@{html.escape(current_user['username'])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        unread_msg = summary.get("unread_messages", 0)
        unread_notif = summary.get("unread_notifications", 0)

        nav_items = [
            ("Feed", "Feed"),
            ("Messages", f"Messages ({unread_msg})" if unread_msg else "Messages"),
            (
                "Notifications",
                f"Notifications ({unread_notif})" if unread_notif else "Notifications",
            ),
            ("Search", "Search"),
            ("Profile", "Profile"),
        ]

        current_page = st.session_state["nav_page"]
        for page_key, label in nav_items:
            btn_type = "primary" if current_page == page_key else "secondary"
            if st.button(label, key=f"nav_{page_key}", type=btn_type, use_container_width=True):
                st.session_state["nav_page"] = page_key
                if page_key == "Profile":
                    st.session_state["selected_profile_id"] = current_user["id"]
                st.rerun()

        st.divider()
        if st.button("Sign Out", key="logout_btn", use_container_width=True):
            try:
                run_async(client.logout())
            except APIError:
                pass
            _clear_session()
            st.rerun()

    active_page = st.session_state["nav_page"]
    if active_page == "Feed":
        render_feed_view(client, current_user)
    elif active_page == "Messages":
        render_messages_view(client, current_user)
    elif active_page == "Notifications":
        render_notifications_view(client, current_user)
    elif active_page == "Search":
        render_search_view(client, current_user)
    elif active_page == "Profile":
        render_profile_view(client, current_user)


if __name__ == "__main__":
    main()
