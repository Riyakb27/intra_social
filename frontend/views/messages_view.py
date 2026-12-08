"""Private Messaging view with X25519 + AES-256-GCM encryption."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from frontend.api_client import APIError, IntraSocialClient, run_async
from frontend.crypto_client import decrypt_message_text, encrypt_message_text


def render_messages_view(client: IntraSocialClient, current_user: dict[str, Any]) -> None:
    """Render conversation selector and encrypted private message thread."""
    st.markdown("<h2 class='page-title'>Private Messages</h2>", unsafe_allow_html=True)
    st.caption(
        "Messages are encrypted with X25519 + AES-256-GCM before reaching the backend database."
    )

    private_key_b64 = st.session_state.get("private_key_b64")
    if not private_key_b64:
        st.warning("Encryption key is locked. Please sign out and sign in again to unlock messages.")
        return

    try:
        conv_res = run_async(client.get_conversations())
    except APIError as exc:
        st.error(exc.args[0])
        return

    conversations = conv_res.get("conversations", [])
    if not conversations:
        st.info("No other team members have registered yet.")
        return

    list_col, chat_col = st.columns([1.2, 2.5])

    with list_col:
        st.markdown("<div class='section-title'>Team Members</div>", unsafe_allow_html=True)
        selected_peer_id = st.session_state.get("selected_chat_peer_id")
        if selected_peer_id is None or not any(
            c["peer"]["id"] == selected_peer_id for c in conversations
        ):
            selected_peer_id = conversations[0]["peer"]["id"]
            st.session_state["selected_chat_peer_id"] = selected_peer_id

        for conv in conversations:
            peer = conv["peer"]
            unread = conv["unread_count"]
            label = f"{peer['full_name']} (@{peer['username']})"
            if unread > 0:
                label = f"{label} [{unread} new]"
            btn_type = "primary" if peer["id"] == selected_peer_id else "secondary"
            if st.button(
                label,
                key=f"peer_btn_{peer['id']}",
                type=btn_type,
                use_container_width=True,
            ):
                st.session_state["selected_chat_peer_id"] = peer["id"]
                st.rerun()

    with chat_col:
        try:
            thread = run_async(client.get_thread(selected_peer_id))
        except APIError as exc:
            st.error(exc.args[0])
            return

        peer = thread["peer"]
        messages = thread["messages"]

        header_left, header_right = st.columns([3, 1])
        with header_left:
            st.markdown(
                f"<div class='section-title'>Conversation with {html.escape(peer['full_name'])} (@{html.escape(peer['username'])})</div>",
                unsafe_allow_html=True,
            )
        with header_right:
            if st.button("Refresh", key="refresh_thread_btn", use_container_width=True):
                st.rerun()

        with st.container(border=True):
            if not messages:
                st.info("No messages yet. Start an encrypted conversation below.")
            for msg in messages:
                is_mine = msg["sender_id"] == current_user["id"]
                try:
                    if is_mine:
                        plaintext = decrypt_message_text(
                            private_key_b64,
                            msg["sender_copy_ciphertext"],
                            msg["sender_copy_nonce"],
                        )
                    else:
                        plaintext = decrypt_message_text(
                            private_key_b64,
                            msg["ciphertext"],
                            msg["nonce"],
                        )
                except Exception:
                    plaintext = "[Unable to decrypt message with current key]"

                timestamp = msg["created_at"][:19].replace("T", " ")
                bubble_class = "msg-bubble-mine" if is_mine else "msg-bubble-theirs"
                sender_label = "You" if is_mine else peer["full_name"]
                st.markdown(
                    f"""
                    <div class="{bubble_class}">
                        <div class="msg-meta">{html.escape(sender_label)} &middot; {html.escape(timestamp)} UTC</div>
                        <div>{html.escape(plaintext).replace(chr(10), '<br>')}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        with st.form("send_dm_form", clear_on_submit=True):
            text = st.text_area(
                "Message",
                placeholder=f"Write an encrypted message to {peer['full_name']}...",
                height=80,
                max_chars=2000,
                label_visibility="collapsed",
            )
            sent = st.form_submit_button("Send Encrypted Message", type="primary")

        if sent:
            cleaned = text.strip()
            if not cleaned:
                st.warning("Message cannot be empty.")
            else:
                try:
                    ct_peer, nonce_peer = encrypt_message_text(peer["public_key"], cleaned)
                    ct_self, nonce_self = encrypt_message_text(current_user["public_key"], cleaned)
                    run_async(
                        client.send_message(
                            recipient_id=peer["id"],
                            ciphertext=ct_peer,
                            nonce=nonce_peer,
                            sender_copy_ciphertext=ct_self,
                            sender_copy_nonce=nonce_self,
                        )
                    )
                    st.rerun()
                except APIError as exc:
                    st.error(exc.args[0])
                except Exception as exc:
                    st.error(f"Encryption failed: {exc}")
