import csv
import hmac
import io
import json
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
    total_minutes = sum(
        row["duration_minutes"]
        for row in rows
        if row["duration_minutes"] is not None
    )
    metric_cols = st.columns(4)
    metric_cols[0].metric("Recorded interviews", len(rows))
    metric_cols[1].metric("Completed", completed)
    metric_cols[2].metric("Notes captured", total_notes)
    metric_cols[3].metric("Recorded active time", f"{total_minutes:.1f} min")

    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.caption(
        "Active time stops at the last saved activity checkpoint. Sessions "
        "without tracked active time show a blank duration."
    )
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


def _feedback_vote(record):
    vote = record.get("vote")
    return vote if vote in ("up", "down") else "down"


def _aggregate_feedback_sources(records):
    summary = {}
    for record in records:
        vote = _feedback_vote(record)
        scope = record.get("scope")
        if not isinstance(scope, str) or not scope.strip():
            scope = "Unknown scope"
        for source in record.get("source_refs") or []:
            if not isinstance(source, dict):
                continue
            knowledge_base = source.get("knowledge_base")
            if not isinstance(knowledge_base, str) or not knowledge_base.strip():
                knowledge_base = "Knowledge base"
            file_name = source.get("file_name")
            if not isinstance(file_name, str) or not file_name.strip():
                continue
            key = (scope, knowledge_base, file_name)
            counts = summary.setdefault(key, {"helpful": 0, "not_helpful": 0})
            counts["helpful" if vote == "up" else "not_helpful"] += 1

    return sorted(
        [
            {
                "scope": scope,
                "knowledge_base": knowledge_base,
                "source_file": file_name,
                "helpful_votes": counts["helpful"],
                "not_helpful_votes": counts["not_helpful"],
                "total_votes": counts["helpful"] + counts["not_helpful"],
            }
            for (scope, knowledge_base, file_name), counts in summary.items()
        ],
        key=lambda row: (
            -row["not_helpful_votes"],
            -row["total_votes"],
            row["source_file"].casefold(),
        ),
    )


def _render_qa_feedback_report():
    st.caption(
        "Feedback is a review signal only; it does not automatically change "
        "search rankings or model behavior. Older one-way feedback entries are "
        "counted as not helpful."
    )
    path = DATA_DIR / "qa_feedback.jsonl"
    if not path.exists():
        st.info("No Find Answers feedback has been recorded yet.")
        return

    records = []
    try:
        with path.open("r", encoding="utf-8") as feedback_file:
            for line_number, line in enumerate(feedback_file, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    st.warning(
                        f"Skipping malformed feedback record on line {line_number}."
                    )
                    continue
                if isinstance(record, dict):
                    records.append(record)
    except OSError as exc:
        st.error(f"Could not read the Find Answers feedback log: {exc}")
        return

    if not records:
        st.info("No readable Find Answers feedback records were found.")
        return

    helpful_count = sum(_feedback_vote(record) == "up" for record in records)
    not_helpful_count = len(records) - helpful_count
    metric_cols = st.columns(3)
    metric_cols[0].metric("Helpful", helpful_count)
    metric_cols[1].metric("Not helpful", not_helpful_count)
    metric_cols[2].metric("Total votes", len(records))

    source_rows = _aggregate_feedback_sources(records)
    if source_rows:
        st.subheader("Sources to review")
        st.dataframe(source_rows, use_container_width=True, hide_index=True)
    else:
        st.info("No source files were attached to these feedback records.")

    downvote_reasons = {}
    for record in records:
        reason = record.get("reason")
        if _feedback_vote(record) == "down" and isinstance(reason, str) and reason:
            downvote_reasons[reason] = downvote_reasons.get(reason, 0) + 1
    if downvote_reasons:
        st.subheader("Not-helpful reasons")
        st.dataframe(
            [
                {"reason": reason, "votes": count}
                for reason, count in sorted(
                    downvote_reasons.items(),
                    key=lambda item: (-item[1], item[0].casefold()),
                )
            ],
            use_container_width=True,
            hide_index=True,
        )

    detail_rows = []
    for record in reversed(records):
        source_refs = record.get("source_refs") or []
        if not isinstance(source_refs, list):
            source_refs = []
        detail_rows.append({
            "timestamp": record.get("timestamp", ""),
            "vote": "Helpful" if _feedback_vote(record) == "up" else "Not helpful",
            "reason": record.get("reason") or "",
            "scope": record.get("scope") or "Unknown scope",
            "question": record.get("question", ""),
            "answer_excerpt": record.get("answer_excerpt", ""),
            "sources": "; ".join(
                f"{source.get('knowledge_base', 'Knowledge base')} · "
                f"{source.get('file_name', '?')}"
                for source in source_refs
                if isinstance(source, dict)
            ),
        })
    st.subheader("Recent feedback")
    st.dataframe(detail_rows, use_container_width=True, hide_index=True)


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
    st.caption("Manage local data and review Find Answers feedback.")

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

    manage_tab, report_tab, feedback_tab = st.tabs([
        "Manage local data",
        "Usage report",
        "Find Answers feedback",
    ])
    with manage_tab:
        _render_profile_management()
    with report_tab:
        _render_usage_report()
    with feedback_tab:
        _render_qa_feedback_report()
