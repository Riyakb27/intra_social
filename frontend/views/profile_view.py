"""User Profile and Profile Editing view."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.api_client import APIError, IntraSocialClient, run_async
from frontend.views.feed_view import render_post_card


def render_profile_view(client: IntraSocialClient, current_user: dict[str, Any]) -> None:
    """Render selected user profile, stats, edit form (for self), and their posts."""
    target_id = st.session_state.get("selected_profile_id") or current_user["id"]
    is_own = target_id == current_user["id"]

    if not is_own:
        if st.button("Back to My Profile"):
            st.session_state["selected_profile_id"] = current_user["id"]
            st.rerun()

    try:
        bundle = run_async(client.get_profile_bundle(target_id))
    except APIError as exc:
        st.error(exc.args[0])
        return

    user = bundle["profile"]["user"]
    stats = bundle["profile"]["stats"]
    posts = bundle["posts"].get("items", [])

    st.markdown("<h2 class='page-title'>User Profile</h2>", unsafe_allow_html=True)

    with st.container(border=True):
        dept = user["department"] if user.get("department") else "No department set"
        bio = user["bio"] if user.get("bio") else "No bio provided."
        st.markdown(
            f"""
            <div class="profile-card">
                <div class="profile-name">{html.escape(user['full_name'])}</div>
                <div class="profile-meta">@{html.escape(user['username'])} &middot; {html.escape(user['email'])} &middot; {html.escape(dept)}</div>
                <div class="profile-bio">{html.escape(bio)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        s1, s2, s3 = st.columns(3)
        s1.metric("Posts", stats["posts_count"])
        s2.metric("Comments", stats["comments_count"])
        s3.metric("Likes Received", stats["likes_received"])

        if not is_own:
            if st.button("Send Private Message", type="primary"):
                st.session_state["selected_chat_peer_id"] = user["id"]
                st.session_state["nav_page"] = "Messages"
                st.rerun()

    if is_own:
        with st.expander("Edit My Profile", expanded=False):
            with st.form("edit_profile_form"):
                new_name = st.text_input("Full Name", value=user["full_name"], max_chars=80)
                new_dept = st.text_input("Department", value=user.get("department", ""), max_chars=60)
                new_bio = st.text_area("Bio", value=user.get("bio", ""), max_chars=300, height=90)
                saved = st.form_submit_button("Save Profile", type="primary")
            if saved:
                try:
                    res = run_async(
                        client.update_profile(new_name.strip(), new_dept.strip(), new_bio.strip())
                    )
                    st.session_state["user"] = res["user"]
                    st.success("Profile updated.")
                    st.rerun()
                except APIError as exc:
                    st.error(exc.args[0])

    st.markdown("<h3 class='section-title'>Recent Posts</h3>", unsafe_allow_html=True)
    if not posts:
        st.info("This user has not published any posts yet.")
    else:
        for post in posts:
            render_post_card(post, client, current_user, key_prefix="profile")
