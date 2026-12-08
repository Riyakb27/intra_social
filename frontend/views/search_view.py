"""Search view for finding users and posts concurrently."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.api_client import APIError, IntraSocialClient, run_async
from frontend.views.feed_view import render_post_card


def render_search_view(client: IntraSocialClient, current_user: dict[str, Any]) -> None:
    """Search users and posts simultaneously using asyncio.gather."""
    st.markdown("<h2 class='page-title'>Search Network</h2>", unsafe_allow_html=True)

    with st.form("search_form"):
        col_input, col_btn = st.columns([4, 1])
        query = col_input.text_input(
            "Search query",
            value=st.session_state.get("last_search_query", ""),
            placeholder="Search by name, @username, department, or post keywords...",
            label_visibility="collapsed",
        )
        submitted = col_btn.form_submit_button("Search", type="primary", use_container_width=True)

    if submitted:
        st.session_state["last_search_query"] = query.strip()

    active_query = st.session_state.get("last_search_query", "")
    if not active_query:
        st.info("Enter a keyword above to search across team members and posts.")
        return

    try:
        results = run_async(client.search_all(active_query))
    except APIError as exc:
        st.error(exc.args[0])
        return

    users = results["users"].get("users", [])
    posts = results["posts"].get("items", [])

    users_tab, posts_tab = st.tabs([f"Users ({len(users)})", f"Posts ({len(posts)})"])

    with users_tab:
        if not users:
            st.info("No matching users found.")
        for user in users:
            with st.container(border=True):
                u_col, act_col = st.columns([3.5, 1.5])
                dept = f" | {html.escape(user['department'])}" if user.get("department") else ""
                with u_col:
                    st.markdown(
                        f"""
                        <div>
                            <strong>{html.escape(user['full_name'])}</strong>
                            <span class="post-meta">@{html.escape(user['username'])}{dept}</span>
                            <div class="post-meta">{html.escape(user.get('bio') or '')}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with act_col:
                    b1, b2 = st.columns(2)
                    if b1.button("Profile", key=f"search_prof_{user['id']}", use_container_width=True):
                        st.session_state["selected_profile_id"] = user["id"]
                        st.session_state["nav_page"] = "Profile"
                        st.rerun()
                    if user["id"] != current_user["id"]:
                        if b2.button("Message", key=f"search_msg_{user['id']}", use_container_width=True):
                            st.session_state["selected_chat_peer_id"] = user["id"]
                            st.session_state["nav_page"] = "Messages"
                            st.rerun()

    with posts_tab:
        if not posts:
            st.info("No matching posts found.")
        for post in posts:
            render_post_card(post, client, current_user, key_prefix="search")
