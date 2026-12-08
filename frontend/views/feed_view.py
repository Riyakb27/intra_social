"""Dashboard Feed view: create, edit, delete posts, likes, comments, and pagination."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.api_client import APIError, IntraSocialClient, run_async


def render_post_card(
    post: dict[str, Any],
    client: IntraSocialClient,
    current_user: dict[str, Any],
    key_prefix: str = "feed",
) -> None:
    """Render an individual post card with like, comment, edit, and delete controls."""
    post_id = post["id"]
    is_owner = post["author_id"] == current_user["id"]
    dept = f" | {html.escape(post['author_department'])}" if post.get("author_department") else ""
    created_short = post["created_at"][:19].replace("T", " ")

    with st.container(border=True):
        header_col, action_col = st.columns([4, 1])
        with header_col:
            st.markdown(
                f"""
                <div class="post-header">
                    <span class="post-author">{html.escape(post['author_full_name'])}</span>
                    <span class="post-meta">@{html.escape(post['author_username'])}{dept} &middot; {html.escape(created_short)} UTC</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with action_col:
            if st.button(
                "Profile",
                key=f"{key_prefix}_prof_{post_id}",
                use_container_width=True,
            ):
                st.session_state["selected_profile_id"] = post["author_id"]
                st.session_state["nav_page"] = "Profile"
                st.rerun()

        edit_key = f"editing_post_{key_prefix}"
        if st.session_state.get(edit_key) == post_id and is_owner:
            with st.form(f"{key_prefix}_edit_form_{post_id}"):
                new_content = st.text_area(
                    "Edit Post",
                    value=post["content"],
                    max_chars=2000,
                    height=100,
                    label_visibility="collapsed",
                )
                save_col, cancel_col = st.columns(2)
                save_clicked = save_col.form_submit_button(
                    "Save Changes", type="primary", use_container_width=True
                )
                cancel_clicked = cancel_col.form_submit_button(
                    "Cancel", use_container_width=True
                )
            if save_clicked:
                try:
                    run_async(client.update_post(post_id, new_content))
                    st.session_state[edit_key] = None
                    st.rerun()
                except APIError as exc:
                    st.error(exc.args[0])
            elif cancel_clicked:
                st.session_state[edit_key] = None
                st.rerun()
        else:
            st.markdown(
                f"<div class='post-body'>{html.escape(post['content']).replace(chr(10), '<br>')}</div>",
                unsafe_allow_html=True,
            )

        btn_cols = st.columns([1.2, 1.2, 1, 1] if is_owner else [1.2, 2.8])
        like_label = (
            f"Unlike ({post['like_count']})"
            if post.get("liked_by_me")
            else f"Like ({post['like_count']})"
        )
        if btn_cols[0].button(like_label, key=f"{key_prefix}_like_{post_id}", use_container_width=True):
            try:
                run_async(client.toggle_like(post_id))
                st.rerun()
            except APIError as exc:
                st.error(exc.args[0])

        comments = post.get("comments", [])
        btn_cols[1].markdown(
            f"<div class='comment-count-label'>Comments ({len(comments)})</div>",
            unsafe_allow_html=True,
        )

        if is_owner:
            if btn_cols[2].button("Edit", key=f"{key_prefix}_edit_{post_id}", use_container_width=True):
                st.session_state[edit_key] = post_id
                st.rerun()
            if btn_cols[3].button("Delete", key=f"{key_prefix}_del_{post_id}", use_container_width=True):
                try:
                    run_async(client.delete_post(post_id))
                    st.rerun()
                except APIError as exc:
                    st.error(exc.args[0])

        with st.expander(f"View & Add Comments ({len(comments)})", expanded=False):
            if not comments:
                st.caption("No comments yet.")
            for c in comments:
                c_col, del_col = st.columns([5, 1])
                c_time = c["created_at"][:19].replace("T", " ")
                with c_col:
                    st.markdown(
                        f"""
                        <div class="comment-item">
                            <strong>{html.escape(c['author_full_name'])}</strong>
                            <span class="post-meta">@{html.escape(c['author_username'])} &middot; {html.escape(c_time)} UTC</span><br>
                            <span>{html.escape(c['content'])}</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with del_col:
                    if c["author_id"] == current_user["id"]:
                        if st.button(
                            "Remove",
                            key=f"{key_prefix}_del_c_{post_id}_{c['id']}",
                            use_container_width=True,
                        ):
                            try:
                                run_async(client.delete_comment(post_id, c["id"]))
                                st.rerun()
                            except APIError as exc:
                                st.error(exc.args[0])

            with st.form(f"{key_prefix}_comment_form_{post_id}", clear_on_submit=True):
                comment_text = st.text_input(
                    "Write a comment",
                    placeholder="Add a comment...",
                    label_visibility="collapsed",
                )
                c_submit = st.form_submit_button("Post Comment", use_container_width=True)
            if c_submit:
                if not comment_text.strip():
                    st.warning("Comment cannot be empty.")
                else:
                    try:
                        run_async(client.add_comment(post_id, comment_text.strip()))
                        st.rerun()
                    except APIError as exc:
                        st.error(exc.args[0])


def render_feed_view(client: IntraSocialClient, current_user: dict[str, Any]) -> None:
    """Render dashboard metrics, post composer, and generator-paginated feed."""
    st.markdown("<h2 class='page-title'>Team Feed</h2>", unsafe_allow_html=True)

    page = st.session_state.get("feed_page", 1)
    page_size = 8

    try:
        bundle = run_async(client.fetch_dashboard_bundle(page=page, page_size=page_size))
    except APIError as exc:
        st.error(exc.args[0])
        return

    summary = bundle["summary"]
    feed = bundle["feed"]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Posts", summary["total_posts"])
    m2.metric("Team Members", summary["total_users"])
    m3.metric("Unread Messages", summary["unread_messages"])
    m4.metric("Unread Notifications", summary["unread_notifications"])

    with st.container(border=True):
        with st.form("create_post_form", clear_on_submit=True):
            post_text = st.text_area(
                "Share an update with your network",
                placeholder="Write an announcement, update, or question for your team...",
                max_chars=2000,
                height=100,
            )
            submit_col, _ = st.columns([1, 3])
            published = submit_col.form_submit_button(
                "Publish Post", type="primary", use_container_width=True
            )
        if published:
            if not post_text.strip():
                st.warning("Please write something before publishing.")
            else:
                try:
                    run_async(client.create_post(post_text.strip()))
                    st.session_state["feed_page"] = 1
                    st.rerun()
                except APIError as exc:
                    st.error(exc.args[0])

    items = feed.get("items", [])
    total = feed.get("total", 0)
    has_more = feed.get("has_more", False)

    if not items:
        st.info("No posts yet. Publish the first update above.")
        return

    for post in items:
        render_post_card(post, client, current_user, key_prefix="feed")

    total_pages = max(1, (total + page_size - 1) // page_size)
    nav_prev, nav_info, nav_next = st.columns([1, 2, 1])
    with nav_prev:
        if st.button("Previous Page", disabled=(page <= 1), use_container_width=True):
            st.session_state["feed_page"] = max(1, page - 1)
            st.rerun()
    with nav_info:
        st.markdown(
            f"<div class='pagination-info'>Page {page} of {total_pages} ({total} total posts)</div>",
            unsafe_allow_html=True,
        )
    with nav_next:
        if st.button("Next Page", disabled=(not has_more), use_container_width=True):
            st.session_state["feed_page"] = page + 1
            st.rerun()
