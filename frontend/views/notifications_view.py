"""Notifications center view."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.api_client import APIError, IntraSocialClient, run_async


def render_notifications_view(client: IntraSocialClient, current_user: dict[str, Any]) -> None:
    """Display user notifications with individual and bulk mark-read actions."""
    st.markdown("<h2 class='page-title'>Notifications</h2>", unsafe_allow_html=True)

    try:
        res = run_async(client.get_notifications())
    except APIError as exc:
        st.error(exc.args[0])
        return

    items = res.get("items", [])
    unread_count = res.get("unread_count", 0)

    top_left, top_right = st.columns([3, 1])
    with top_left:
        st.caption(f"{unread_count} unread notification(s)")
    with top_right:
        if st.button(
            "Mark All Read",
            disabled=(unread_count == 0),
            type="primary",
            use_container_width=True,
        ):
            try:
                run_async(client.mark_all_notifications_read())
                st.rerun()
            except APIError as exc:
                st.error(exc.args[0])

    if not items:
        st.info("You have no notifications yet.")
        return

    for item in items:
        is_read = bool(item["is_read"])
        status_label = "Read" if is_read else "Unread"
        card_class = "notif-read" if is_read else "notif-unread"
        created_short = item["created_at"][:19].replace("T", " ")

        with st.container(border=True):
            c1, c2 = st.columns([4, 1])
            with c1:
                st.markdown(
                    f"""
                    <div class="{card_class}">
                        <span class="notif-badge">{status_label} &middot; {html.escape(item['type'].upper())}</span>
                        <div class="notif-msg">{html.escape(item['message'])}</div>
                        <div class="post-meta">{html.escape(created_short)} UTC</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c2:
                if not is_read:
                    if st.button(
                        "Mark Read",
                        key=f"mark_notif_{item['id']}",
                        use_container_width=True,
                    ):
                        try:
                            run_async(client.mark_notification_read(item["id"]))
                            st.rerun()
                        except APIError as exc:
                            st.error(exc.args[0])
