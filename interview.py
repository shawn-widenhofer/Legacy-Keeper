import time

import streamlit as st

from legacy_keeper_common import (
    DATA_DIR,
    DEFAULT_MISSION,
    STATUS_ICON,
    all_notes,
    delete_notes,
    dictation_input,
    end_session,
    format_scrub_counts,
    list_missions,
    list_sessions,
    load_json,
    merge_review_edits,
    pause_session,
    persist_session,
    publish,
    cancel_session,
    rdir,
    render_export_markdown,
    run_turn,
    resume_session,
    save_json,
    save_profile,
    session_elapsed_seconds,
    slug,
    start_session,
    update_note_reviews,
    validate_notes,
)


def capture_view_options(admin_authenticated):
    options = ["Interview"]
    if admin_authenticated:
        options.extend(["Review notes", "Publish to Matcha", "Export"])
    return options


def _render_cancel_interview():
    with st.expander("Cancel interview"):
        st.warning(
            "This discards this interview and its unsaved session notes. "
            "Notes already saved by a previous completed session are not removed."
        )
        cancel_confirmed = st.checkbox(
            "I confirm that I want to discard this interview",
            key="confirm_cancel_interview",
        )
        if st.button(
            "Cancel and discard interview",
            type="secondary",
            disabled=not cancel_confirmed,
        ):
            try:
                cancel_session()
            except Exception as exc:
                st.error(f"Could not cancel the interview: {exc}")
            else:
                st.success("Interview discarded.")
                st.rerun()


def render():
    active_session = st.session_state.session is not None
    with st.sidebar:
        if st.button("← Main menu"):
            st.session_state.app_area = "home"
            st.rerun()
        st.divider()
        st.header("Retiree")
        existing_names = (
            sorted(path.name for path in DATA_DIR.glob("*") if path.is_dir())
            if DATA_DIR.exists() else []
        )
        if existing_names:
            pick = st.selectbox(
                "Load existing",
                [""] + existing_names,
                disabled=active_session,
            )
            current = st.session_state.profile
            if pick and (current is None or slug(current["name"]) != pick):
                profile = load_json(DATA_DIR / pick / "profile.json", None)
                if profile:
                    st.session_state.profile = profile
                    st.session_state.session = None

        with st.expander(
            "New / edit profile", expanded=st.session_state.profile is None
        ):
            profile0 = st.session_state.profile or {}
            name = st.text_input("Name", profile0.get("name", ""), disabled=active_session)
            role = st.text_input("Role", profile0.get("role", ""), disabled=active_session)
            product = st.text_input(
                "Product",
                profile0.get("product", ""),
                help="Optional product or service context for interview follow-ups.",
                disabled=active_session,
            )
            months = st.number_input(
                "Months until retirement", 0, 60, profile0.get("months", 6),
                disabled=active_session)
            minutes = st.number_input(
                "Session length (min)", 5, 120, profile0.get("minutes", 10),
                disabled=active_session)
            if st.button("Save profile", disabled=active_session):
                if not name.strip():
                    st.error("Enter a name before saving the profile.")
                else:
                    st.session_state.profile = {
                        "name": name.strip(),
                        "role": role.strip(),
                        "product": product.strip(),
                        "months": int(months),
                        "minutes": int(minutes),
                        "topics": profile0.get("topics", {}),
                        "current_topic": profile0.get("current_topic"),
                        "last_gaps": profile0.get("last_gaps", []),
                        "publish": profile0.get("publish"),
                    }
                    save_profile()
                    st.rerun()

        profile = st.session_state.profile
        if profile:
            st.subheader("Captured topics")
            if profile.get("topics"):
                for topic, status in profile["topics"].items():
                    st.write(f"{STATUS_ICON.get(status, '⚪')} {topic}")
            else:
                st.caption("Topics will be added as they come up in interviews.")

            if st.session_state.session is None:
                if st.button(
                    "▶ Start open-topic interview",
                    type="primary",
                    key="start-open-topic-interview",
                ):
                    try:
                        with st.spinner("Starting..."):
                            start_session()
                    except Exception as exc:
                        st.session_state.session = None
                        st.error(f"Could not start: {exc}")
                    else:
                        st.rerun()

    if st.session_state.session is not None:
        st.caption("Capture Knowledge")
    else:
        st.title("Capture Knowledge")
    profile = st.session_state.profile
    if not profile:
        st.info("Create a retiree profile in the sidebar to begin.")
        return

    view_options = capture_view_options(
        st.session_state.get("admin_authenticated", False)
    )
    if st.session_state.get("capture_view") not in view_options:
        st.session_state.capture_view = "Interview"

    if len(view_options) == 1:
        view = view_options[0]
    else:
        view = st.radio(
            "View",
            view_options,
            horizontal=True,
            label_visibility="collapsed",
            key="capture_view",
        )

    if view == "Interview":
        session = st.session_state.session
        if session is None:
            st.write(f"Ready to interview **{profile['name']}** ({profile['role']}).")
            if profile.get("last_gaps"):
                st.subheader("Suggested follow-ups from the last coverage check")
                for gap in profile["last_gaps"]:
                    st.write(f"- {gap}")
            history = list_sessions(profile["name"])
            resumable_phases = {
                "interview", "final_answer", "confirm_end", "ready_to_end", "paused",
            }
            resumable = [
                saved for saved in history
                if not saved.get("ended")
                and (
                    saved.get("phase") in resumable_phases
                    or "active_seconds" in saved
                )
            ]
            if resumable:
                with st.expander("Resume a saved interview"):
                    for saved in resumable:
                        topic = (
                            saved.get("initial_topic")
                            or saved.get("current_topic")
                            or "Topic not chosen yet"
                        )
                        started = time.strftime(
                            "%Y-%m-%d %H:%M",
                            time.localtime(saved.get("started", 0)),
                        )
                        if saved.get("phase") == "final_answer":
                            status = "Final question asked; answer to finish"
                        elif saved.get("phase") == "confirm_end":
                            status = "Final response saved; confirmation pending"
                        elif saved.get("phase") == "ready_to_end":
                            status = "Saved; coverage check can be retried"
                        elif saved.get("phase") == "paused":
                            status = "Paused"
                        else:
                            status = "In progress / saved"
                        st.caption(f"{status} · {started} · {topic}")
                        if st.button(
                            f"Resume interview · {topic}",
                            key=f"resume-{saved.get('id')}",
                        ):
                            try:
                                resume_session(profile["name"], saved["id"])
                            except Exception as exc:
                                st.error(f"Could not resume interview: {exc}")
                            else:
                                st.rerun()
            if history:
                st.subheader("Interview history")
                for saved in history[:10]:
                    topic = (
                        saved.get("initial_topic")
                        or saved.get("current_topic")
                        or "Unknown topic"
                    )
                    started = time.strftime(
                        "%Y-%m-%d %H:%M",
                        time.localtime(saved.get("started", 0)),
                    )
                    status = "Completed" if saved.get("ended") else "Saved"
                    st.caption(
                        f"{started} · {topic} · "
                        f"{len(saved.get('notes', []))} notes · {status}"
                    )
        else:
            elapsed = session_elapsed_seconds(session) / 60
            topic = session.get("current_topic") or "Choose a topic to discuss"
            st.markdown(f"**Interview with {profile['name']}**")
            profile_context = [
                value for value in (profile.get("role"), profile.get("product"))
                if isinstance(value, str) and value.strip()
            ]
            if profile_context:
                st.caption(" · ".join(profile_context))
            st.caption(
                f"Topic: {topic} · Elapsed: {elapsed:.0f} / "
                f"{profile['minutes']} min · Notes captured: {len(session['notes'])}"
            )
            has_visible_answer = any(
                message.get("role") == "user" and not message.get("hidden")
                for message in session["history"]
            )
            phase = session.get("phase", "interview")
            if phase == "ready_to_end":
                error = session.get("coverage_error")
                if error:
                    st.warning(
                        f"The final response is saved, but the coverage check failed: {error} "
                        "Retry it below."
                    )
                else:
                    st.info("The final response is saved. Retry the coverage check below.")
                if st.button("Retry coverage check and complete", type="primary"):
                    try:
                        with st.spinner("Checking coverage..."):
                            end_session()
                    except Exception as exc:
                        session["coverage_error"] = str(exc)
                        persist_session()
                        st.error(f"Coverage check failed (the session is saved): {exc}")
                    else:
                        st.rerun()
            elif phase == "confirm_end":
                st.info("Review the final response, then confirm to end the interview.")
                confirm_col, continue_col = st.columns(2)
                with confirm_col:
                    if st.button("✓ Confirm and end session", type="primary"):
                        try:
                            with st.spinner("Checking coverage..."):
                                end_session()
                        except Exception as exc:
                            st.session_state.session["phase"] = "ready_to_end"
                            st.session_state.session["coverage_error"] = str(exc)
                            persist_session()
                            st.error(f"Coverage check failed (the session is saved): {exc}")
                        else:
                            st.rerun()
                with continue_col:
                    if st.button("Continue interview"):
                        session["phase"] = "interview"
                        session.pop("coverage_error", None)
                        persist_session()
                        st.rerun()
            elif phase == "final_answer":
                st.info(
                    "End now is in progress: answer the final open-ended question below. "
                    "Then confirm to complete the session, or continue the interview."
                )
                continue_col, pause_col = st.columns(2)
                with continue_col:
                    if st.button("Continue interview"):
                        session["phase"] = "interview"
                        persist_session()
                        st.rerun()
                with pause_col:
                    if st.button("⏸ Pause / save progress"):
                        try:
                            pause_session()
                        except Exception as exc:
                            st.error(f"Could not pause interview: {exc}")
                        else:
                            st.rerun()
            elif phase == "interview":
                action_cols = st.columns(3 if not has_visible_answer else 2)
                end_col, pause_col = action_cols[:2]
                with end_col:
                    if st.button("■ End now", type="primary"):
                        try:
                            with st.spinner("Preparing the final question..."):
                                run_turn(
                                    "The interviewer is ending the session now. Ask one final, open-ended question inviting any additional comments or open discussion, then wait for the answer.",
                                    hidden=True,
                                    turn_mode="final_question",
                                )
                        except Exception as exc:
                            st.error(f"Could not prepare the final question: {exc}")
                        else:
                            st.rerun()
                with pause_col:
                    if st.button("⏸ Pause / save progress"):
                        try:
                            pause_session()
                        except Exception as exc:
                            st.error(f"Could not pause interview: {exc}")
                        else:
                            st.rerun()
                if not has_visible_answer:
                    with action_cols[2]:
                        _render_cancel_interview()

            if not has_visible_answer and phase != "interview":
                _render_cancel_interview()
            answer_event = dictation_input(
                "Your answer",
                "Type a response, or dictate with the microphone button...",
                key=(
                    "interview_answer_input-"
                    + str(st.session_state.get("last_interview_submission") or "initial")
                ),
                messages=[
                    {
                        "role": message["role"],
                        "text": message.get("say") or message.get("content", ""),
                    }
                    for message in session["history"]
                    if not message.get("hidden")
                ],
                person_name=profile["name"],
                input_enabled=phase in ("interview", "final_answer"),
            )
            if (
                phase in ("interview", "final_answer")
                and isinstance(answer_event, dict)
                and answer_event.get("text", "").strip()
                and answer_event.get("submit_id")
                != st.session_state.get("last_interview_submission")
            ):
                prompt = answer_event["text"].strip()
                st.session_state.last_interview_submission = answer_event["submit_id"]
                try:
                    with st.spinner("Processing your answer and preparing the next question..."):
                        run_turn(
                            prompt,
                            turn_mode=(
                                "final_answer"
                                if phase == "final_answer"
                                else "interview"
                            ),
                        )
                except Exception as exc:
                    st.error(f"Model call failed, please resend your answer: {exc}")
                else:
                    st.rerun()

    elif view == "Review notes":
        st.write(
            "Confirm, edit, or reject each note. "
            "Only confirmed notes are published by default."
        )
        notes = all_notes(profile["name"])
        if not notes:
            st.info("No notes yet. End a session to move its notes here.")
        else:
            st.caption(
                "Reject keeps the note in review history but excludes it from publishing "
                "and export. Delete permanently removes it."
            )
            edited = st.data_editor(
                notes,
                num_rows="dynamic",
                column_config={
                    "review": st.column_config.SelectboxColumn(
                        "review", options=["pending", "confirmed", "rejected"]),
                    "text": st.column_config.TextColumn("note", width="large"),
                    "quote": st.column_config.TextColumn(
                        "retiree's words", width="large"),
                },
            )
            if st.button("Save review"):
                if hasattr(edited, "to_dict"):
                    edited = edited.to_dict("records")
                try:
                    merged = merge_review_edits(notes, edited)
                    validate_notes(merged)
                except ValueError as exc:
                    st.error(f"Could not save review: {exc}")
                else:
                    save_json(rdir(profile["name"]) / "notes.json", merged)
                    st.success("Saved.")

            with st.expander("Reject or delete selected notes"):
                selected_indexes = st.multiselect(
                    "Select notes",
                    options=list(range(len(notes))),
                    format_func=lambda index: (
                        f"{notes[index].get('topic') or 'Other'} — "
                        f"{str(notes[index].get('text') or '')[:100]}"
                    ),
                    key="review_selected_notes",
                )
                reject_col, delete_col = st.columns(2)
                with reject_col:
                    if st.button(
                        "Reject selected",
                        disabled=not selected_indexes,
                    ):
                        rejected = update_note_reviews(
                            notes, selected_indexes, "rejected"
                        )
                        save_json(rdir(profile["name"]) / "notes.json", rejected)
                        st.success(
                            f"Rejected {len(selected_indexes)} selected "
                            f"{'note' if len(selected_indexes) == 1 else 'notes'}."
                        )
                        st.rerun()
                with delete_col:
                    delete_confirmed = st.checkbox(
                        "Permanently delete these notes",
                        key="review_delete_confirm",
                    )
                    if st.button(
                        "Delete selected",
                        disabled=not (selected_indexes and delete_confirmed),
                        type="primary",
                    ):
                        remaining = delete_notes(notes, selected_indexes)
                        save_json(rdir(profile["name"]) / "notes.json", remaining)
                        st.success(
                            f"Deleted {len(selected_indexes)} selected "
                            f"{'note' if len(selected_indexes) == 1 else 'notes'}."
                        )
                        st.rerun()

    elif view == "Publish to Matcha":
        st.write(
            "Uploads one markdown file per topic, plus an overview, into a folder "
            "in a MatchaMission. Re-publishing updates the same files."
        )
        st.warning(
            "Publish to a test Mission first, and only with owner approval for production. "
            "Interview content can include sensitive details."
        )
        try:
            missions = [mission for mission in list_missions() if mission.get("canEdit")]
        except Exception as exc:
            st.error(f"Could not list Missions: {exc}")
            return
        if not missions:
            st.info("No Missions where you have edit rights were returned.")
            return
        prior = (profile.get("publish") or {}).get("mission_id") or DEFAULT_MISSION
        ids = [mission["id"] for mission in missions]
        mission_id = st.selectbox(
            "Target Mission",
            ids,
            index=ids.index(prior) if prior in ids else 0,
            format_func=lambda mission_id: next(
                f"{mission['name']} ({mission.get('workspaceName') or 'no workspace'})"
                for mission in missions if mission["id"] == mission_id
            ),
        )
        include_pending = st.checkbox(
            "Also publish notes still marked pending (unreviewed)", value=False)

        notes = all_notes(profile["name"])
        allowed = {"confirmed"} | ({"pending"} if include_pending else set())
        usable = [note for note in notes if note.get("review") in allowed]
        counts = {}
        for note in usable:
            topic = note.get("topic") or "Other"
            counts[topic] = counts.get(topic, 0) + 1
        st.write(
            f"**{len(usable)}** notes will be published across "
            f"**{len(counts)}** topic files."
        )
        for topic, count in counts.items():
            st.write(f"- {topic}: {count}")

        phi_ok = st.checkbox(
            "I reviewed these notes and they contain no PHI/PII or credentials")
        if st.button(
            "Publish", type="primary", disabled=not (phi_ok and usable)
        ):
            try:
                with st.spinner("Uploading and waiting for indexing..."):
                    results = publish(profile, mission_id, include_pending)
            except Exception as exc:
                st.error(f"Publish failed: {exc}")
            else:
                st.success("Published.")
                scrub_counts = (profile.get("publish") or {}).get("scrub_counts") or {}
                if scrub_counts:
                    st.info(
                        f"Scrubbed before publish: {format_scrub_counts(scrub_counts)}. "
                        "Regex scrub is a tripwire, not a guarantee — human review still applies."
                    )
                st.dataframe(results)
                if any(result["warnings"] or not result["indexed"] for result in results):
                    st.warning(
                        "Some files had warnings or were still indexing. "
                        "Check before relying on queries."
                    )

    elif view == "Export":
        # Patched item 2: export is the same writer publish() uses, so the
        # exported file is the file the Q&A side reads, by construction.
        st.write(
            "The export downloads a Markdown knowledge file for this person. "
            "It includes pending and confirmed notes, excludes rejected notes, "
            "and does not upload anything to Matcha."
        )
        notes = [
            note for note in all_notes(profile["name"])
            if note.get("review") != "rejected"
        ]
        try:
            validated = validate_notes(notes)
        except ValueError as exc:
            st.error(f"Export blocked — invalid notes: {exc}")
            return
        output = render_export_markdown(profile, validated)
        st.download_button(
            "Download Markdown",
            output,
            file_name=f"{slug(profile['name'])}-knowledge.md",
        )
        st.markdown(output)
