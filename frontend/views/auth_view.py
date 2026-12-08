"""Authentication views: Sign In and Create Account."""

from __future__ import annotations

import streamlit as st

from frontend.api_client import APIError, IntraSocialClient, run_async
from frontend.crypto_client import create_key_bundle, unlock_private_key


def render_auth_view(api_url: str) -> None:
    """Render centered login and registration tabs."""
    _, center_col, _ = st.columns([1, 2, 1])
    with center_col:
        st.markdown(
            """
            <div class="intra-hero">
                <div class="intra-brand">IntraSocial</div>
                <div class="intra-subtitle">Internal LAN Social Media &amp; Messaging</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        sign_in_tab, register_tab = st.tabs(["Sign In", "Create Account"])

        with sign_in_tab:
            with st.form("login_form", clear_on_submit=False):
                identifier = st.text_input("Username or Email", placeholder="alex or alex@company.local")
                password = st.text_input("Password", type="password")
                submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)

            if submitted:
                if not identifier.strip() or not password:
                    st.error("Please enter both your username/email and password.")
                else:
                    client = IntraSocialClient(base_url=api_url)
                    try:
                        data = run_async(client.login(identifier.strip(), password))
                        priv_key = unlock_private_key(password, data["key_bundle"])
                        st.session_state["token"] = data["access_token"]
                        st.session_state["user"] = data["user"]
                        st.session_state["private_key_b64"] = priv_key
                        st.session_state["nav_page"] = "Feed"
                        st.session_state["selected_profile_id"] = data["user"]["id"]
                        st.rerun()
                    except APIError as exc:
                        st.error(exc.args[0])
                    except Exception as exc:
                        st.error(f"Could not unlock encryption keys: {exc}")

        with register_tab:
            with st.form("register_form", clear_on_submit=False):
                username = st.text_input("Username", placeholder="3-32 letters, numbers, _ or -")
                email = st.text_input("Email", placeholder="name@company.local")
                full_name = st.text_input("Full Name", placeholder="Alex Morgan")
                department = st.text_input("Department (optional)", placeholder="Engineering")
                bio = st.text_area("Short Bio (optional)", max_chars=300, height=80)
                password = st.text_input("Password (minimum 8 characters)", type="password")
                confirm_password = st.text_input("Confirm Password", type="password")
                reg_submitted = st.form_submit_button(
                    "Create Account", type="primary", use_container_width=True
                )

            if reg_submitted:
                if password != confirm_password:
                    st.error("Passwords do not match.")
                elif len(password) < 8:
                    st.error("Password must be at least 8 characters long.")
                else:
                    try:
                        key_bundle, priv_key = create_key_bundle(password)
                        payload = {
                            "username": username.strip(),
                            "email": email.strip(),
                            "full_name": full_name.strip(),
                            "department": department.strip(),
                            "bio": bio.strip(),
                            "password": password,
                            **key_bundle,
                        }
                        client = IntraSocialClient(base_url=api_url)
                        data = run_async(client.register(payload))
                        st.session_state["token"] = data["access_token"]
                        st.session_state["user"] = data["user"]
                        st.session_state["private_key_b64"] = priv_key
                        st.session_state["nav_page"] = "Feed"
                        st.session_state["selected_profile_id"] = data["user"]["id"]
                        st.rerun()
                    except APIError as exc:
                        st.error(exc.args[0])
                    except Exception as exc:
                        st.error(f"Registration failed: {exc}")
