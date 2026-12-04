import csv
import hmac
import io
import os

import streamlit as st

from legacy_keeper_common import (
    DATA_DIR,
    delete_local_profile,
    interview_usage_report,
    load_json,
    slug,
)


def _attempt_login():
    supplied = st.session_state.pop("admin_password_input", "")
    configured = os.getenv("LEGACY_KEEPER_ADMIN_PASSWORD", "")
    if configured and hmac.compare_digest(
        supplied.encode("utf-8"), configured.encode("utf-8")
    ):
        st.session_state.admin_authenticated = True
        st.session_state.admin_login_error = False
    else:
        st.session_state.admin_login_error = True


def _profile_options():
    if not DATA_DIR.exists():
        return []

    profiles = []
    for path in sorted(DATA_DIR.iterdir()):
        if not path.is_dir():
            continue
        profile = load_json(path / "profile.json", None)
        if isinstance(profile, dict):
            profiles.append((path.name, profile.get("name") or path.name))
    return profiles


def _render_profile_management():
    st.warning(
        "Deleting a profile permanently removes its local profile, notes, and "
        "interview sessions. It does not remove knowledge already published to Matcha."
    )
    if st.session_state.session is not None:
        st.error("Pause or end the active interview before deleting local data.")
        return

    profiles = _profile_options()
    if not profiles:
        st.info("There are no local profiles to manage.")
        return

    labels = {key: name for key, name in profiles}
    profile_key = st.selectbox(
        "Local profiles",
        options=list(labels),
        format_func=lambda key: labels[key],
        key="admin-profile",
    )
    profile_name = labels[profile_key]
    confirmation_key = f"admin-delete-confirmation-{profile_key}"
    st.text_input(
        f"Type DELETE to permanently remove {profile_name}",
        key=confirmation_key,
    )
    if st.button(
        "Delete local profile and interview data",
        type="primary",
        disabled=st.session_state.get(confirmation_key) != "DELETE",
        key="admin-delete-profile",
    ):
        try:
            delete_local_profile(profile_key)
        except (OSError, ValueError) as exc:
            st.error(f"Could not delete the local profile: {exc}")
        else:
            current_profile = st.session_state.profile
            if (
                isinstance(current_profile, dict)
                and slug(current_profile.get("name", "")) == profile_key
            ):
                st.session_state.profile = None
            st.session_state.session = None
            st.success(f"Deleted local data for {profile_name}.")
            st.rerun()


def _render_usage_report():
    st.caption(
        "Times use the server's local timezone. The report includes profile and "
        "session metadata only—no transcript or question text, and no operator identity."
    )
    rows = interview_usage_report()
    if not rows:
        st.info("There are no saved interviews to report.")
        return

    completed = sum(row["status"] == "Completed" for row in rows)
    total_notes = sum(row["notes_captured"] for row in rows)
    total_minutes = sum(row["duration_minutes"] for row in rows)
    metric_cols = st.columns(4)
    metric_cols[0].metric("Recorded interviews", len(rows))
    metric_cols[1].metric("Completed", completed)
    metric_cols[2].metric("Notes captured", total_notes)
    metric_cols[3].metric("Interview time", f"{total_minutes:.1f} min")

    st.dataframe(rows, use_container_width=True, hide_index=True)
    output = io.StringIO(newline="")
    columns = [
        "person",
        "session_id",
        "started_at",
        "ended_at",
        "status",
        "duration_minutes",
        "notes_captured",
    ]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    st.download_button(
        "Download CSV report",
        data=output.getvalue(),
        file_name="interview-usage.csv",
        mime="text/csv",
        key="admin-usage-csv",
    )
    st.caption(
        "The report is based on local session files. Deleting a profile also "
        "deletes its interview history from future reports."
    )


def render():
    with st.sidebar:
        if st.button("← Main menu", key="admin-main-menu"):
            st.session_state.app_area = "home"
            st.rerun()
        if st.session_state.get("admin_authenticated"):
            if st.button("Lock Admin", key="admin-lock"):
                st.session_state.admin_authenticated = False
                st.session_state.capture_view = "Interview"
                st.rerun()

    st.title("Admin")
    st.caption("Manage local profiles and their interview data.")

    configured = os.getenv("LEGACY_KEEPER_ADMIN_PASSWORD", "")
    if not configured:
        st.error(
            "Admin access is disabled. Set LEGACY_KEEPER_ADMIN_PASSWORD in your "
            ".env file, then restart the app."
        )
        return

    if not st.session_state.get("admin_authenticated", False):
        with st.form("admin-login"):
            st.text_input(
                "Admin password",
                type="password",
                key="admin_password_input",
            )
            st.form_submit_button(
                "Unlock Admin",
                type="primary",
                on_click=_attempt_login,
            )
        if st.session_state.get("admin_login_error"):
            st.error("Incorrect admin password.")
        return

    manage_tab, report_tab = st.tabs(["Manage local data", "Usage report"])
    with manage_tab:
        _render_profile_management()
    with report_tab:
        _render_usage_report()
