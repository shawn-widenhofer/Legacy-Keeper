"""Legacy Keeper patched-copy tests. No network, no Streamlit UI, no MatchaOS.

Run from the patched folder:  python -m pytest tests/ -q
"""
import json

import pytest

import admin
import legacy_keeper_common as lkc
import find_answers
from interview import capture_view_options


def test_capture_view_options_require_admin_authentication():
    assert capture_view_options(False) == ["Interview"]
    assert capture_view_options(True) == [
        "Interview",
        "Review notes",
        "Publish to Matcha",
        "Export",
    ]


# ------------------------------------------------------------------ item 1: scrub
def test_scrub_text_redacts_identifiers():
    text = (
        "Call me at 412-555-0134, SSN 123-45-6789, email jane@example.com, "
        "MRN 987654, born 01/02/1970."
    )
    cleaned = lkc.scrub_text(text)
    assert "412-555-0134" not in cleaned and "[REDACTED PHONE]" in cleaned
    assert "123-45-6789" not in cleaned and "[REDACTED SSN]" in cleaned
    assert "jane@example.com" not in cleaned and "[REDACTED EMAIL]" in cleaned
    assert "987654" not in cleaned and "[REDACTED MRN]" in cleaned
    assert "01/02/1970" not in cleaned and "[REDACTED DATE]" in cleaned


def test_scrub_text_labelled_dob_and_written_date():
    cleaned, counts = lkc.scrub_text_with_counts("DOB: March 4, 1980, and 2026-11-17.")
    assert "March 4, 1980" not in cleaned
    assert "2026-11-17" not in cleaned
    assert counts == {"dates": 2}


def test_scrub_counts():
    _, counts = lkc.scrub_text_with_counts(
        "Call 412-555-0134 or 412-555-0199, born 01/02/1970."
    )
    assert counts == {"phone numbers": 2, "dates": 1}
    assert lkc.format_scrub_counts(counts) == "2 phone numbers, 1 date"
    assert lkc.format_scrub_counts({}) == "none"


def test_scrub_leaves_plain_text_alone():
    text = "Check the denial letter and call the payer."
    cleaned, counts = lkc.scrub_text_with_counts(text)
    assert cleaned == text
    assert counts == {}


# ------------------------------------------------------------------ item 4: topics
def test_normalize_topic_key():
    assert lkc.normalize_topic_key("Denials") == lkc.normalize_topic_key("denials") == "denials"
    assert lkc.normalize_topic_key("Payer Contracts") == "payer-contracts"
    assert lkc.normalize_topic_key("  ") == "other"


def test_group_notes_by_topic_merges_case_variants():
    notes = lkc.validate_notes([
        {"topic": "Denials", "text": "First denial note."},
        {"topic": "denials", "text": "Second denial note."},
        {"topic": "Payer Contracts", "text": "Payer note."},
    ])
    grouped = lkc.group_notes_by_topic(notes)
    assert set(grouped) == {"denials", "payer-contracts"}
    assert len(grouped["denials"]["notes"]) == 2
    assert grouped["denials"]["label"] == "Denials"  # first-seen display label


def test_canonical_topic_reuses_existing_label():
    profile = {"topics": {"Denials": "thin", "Payer Contracts": "covered"}}
    assert lkc.canonical_topic(profile, "denials") == "Denials"
    assert lkc.canonical_topic(profile, "New Topic") == "New Topic"
    assert lkc.canonical_topic(profile, "  ") is None
    assert lkc.canonical_topic(profile, "Not chosen yet") is None


# ------------------------------------------------------------------ item 3: validation
def test_validate_notes_rejects_empty_text_and_topic():
    with pytest.raises(ValueError):
        lkc.validate_notes([{"topic": "Denials", "text": "  "}])
    with pytest.raises(ValueError):
        lkc.validate_notes([{"topic": "", "text": "Something."}])
    with pytest.raises(ValueError):
        lkc.validate_notes([{"topic": "Denials", "text": "OK."}, {"text": "No topic."}])


def test_validate_notes_accepts_star_and_plain_notes():
    notes = lkc.validate_notes([
        {"topic": "Denials", "text": "Appeal within 30 days.", "review": "confirmed"},
        {"topic": "Denials", "text": "STAR note.", "situation": "Claim denied.",
         "action": "Called the payer.", "result": "Paid."},
    ])
    assert len(notes) == 2
    assert notes[1].has_star
    assert not notes[0].has_star


def test_merge_review_edits_preserves_hidden_fields():
    original = [{
        "topic": "Denials", "text": "Old text.", "quote": "Their words.",
        "session": "s1", "review": "pending", "situation": "Claim denied.",
        "unverified": True,
    }]
    edited = [{
        "topic": "Denials", "text": "Edited text.", "quote": "Their words.",
        "session": "s1", "review": "confirmed",
    }]
    merged = lkc.merge_review_edits(original, edited)
    assert merged[0]["text"] == "Edited text."
    assert merged[0]["review"] == "confirmed"
    assert merged[0]["session"] == "s1"          # not shown in the editor
    assert merged[0]["situation"] == "Claim denied."  # STAR field preserved
    assert merged[0]["unverified"] is True


def test_update_note_reviews_rejects_only_selected_notes():
    notes = [
        {"text": "One", "review": "pending"},
        {"text": "Two", "review": "confirmed"},
    ]
    updated = lkc.update_note_reviews(notes, [0], "rejected")
    assert updated[0]["review"] == "rejected"
    assert updated[1]["review"] == "confirmed"


def test_delete_notes_removes_only_selected_indexes():
    notes = [
        {"text": "One"},
        {"text": "Two"},
        {"text": "Three"},
    ]
    remaining = lkc.delete_notes(notes, [1])
    assert [note["text"] for note in remaining] == ["One", "Three"]


def test_cancel_session_removes_saved_session_and_new_topic(tmp_path, monkeypatch):
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)
    lkc.st.session_state.profile = {
        "name": "Jane Doe",
        "topics": {"Accidental topic": "untouched"},
        "current_topic": "Accidental topic",
    }
    session_dir = tmp_path / "jane-doe" / "sessions"
    session_dir.mkdir(parents=True)
    session = {
        "id": "cancel-me",
        "created_topics": ["Accidental topic"],
    }
    lkc.save_json(session_dir / "cancel-me.json", session)
    lkc.st.session_state.session = session

    lkc.cancel_session()

    assert lkc.st.session_state.session is None
    assert not (session_dir / "cancel-me.json").exists()
    assert "Accidental topic" not in lkc.st.session_state.profile["topics"]


def test_cancel_session_removes_placeholder_topic(tmp_path, monkeypatch):
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)
    lkc.st.session_state.profile = {
        "name": "Jane Doe",
        "topics": {"Not chosen yet": "untouched", "Real topic": "covered"},
        "current_topic": None,
    }
    lkc.st.session_state.session = {
        "id": "cancel-placeholder",
        "existing_topics": ["Not chosen yet", "Real topic"],
        "created_topics": ["Not chosen yet"],
    }

    lkc.cancel_session()

    assert "Not chosen yet" not in lkc.st.session_state.profile["topics"]
    assert "Real topic" in lkc.st.session_state.profile["topics"]


def test_cancel_session_removes_topics_added_by_switch(tmp_path, monkeypatch):
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)
    lkc.st.session_state.profile = {
        "name": "Jane Doe",
        "topics": {
            "Existing topic": "covered",
            "Initial topic": "untouched",
            "Switched topic": "untouched",
        },
        "current_topic": "Switched topic",
    }
    session_dir = tmp_path / "jane-doe" / "sessions"
    session_dir.mkdir(parents=True)
    lkc.st.session_state.session = {
        "id": "cancel-switch",
        "existing_topics": ["Existing topic"],
        "created_topics": ["Initial topic", "Switched topic"],
        "initial_topic": "Initial topic",
        "current_topic": "Switched topic",
    }

    lkc.cancel_session()

    assert "Initial topic" not in lkc.st.session_state.profile["topics"]
    assert "Switched topic" not in lkc.st.session_state.profile["topics"]
    assert "Existing topic" in lkc.st.session_state.profile["topics"]
    assert lkc.st.session_state.profile["current_topic"] is None


# ------------------------------------------------------------------ item 3: strict JSON
def test_parse_turn_strict_accepts_valid():
    turn = lkc.parse_turn_strict('{"say": "What happened next?", "notes": ["x"]}')
    assert turn["say"] == "What happened next?"
    assert turn["notes"] == ["x"]


def test_parse_turn_strict_rejects_malformed_and_missing_say():
    with pytest.raises(ValueError):
        lkc.parse_turn_strict("not json at all")
    with pytest.raises(ValueError):
        lkc.parse_turn_strict('{"say": "unterminated')
    with pytest.raises(ValueError):
        lkc.parse_turn_strict('{"notes": ["no say here"]}')
    with pytest.raises(ValueError):
        lkc.parse_turn_strict('{"say": "   "}')


def test_parse_coverage_strict():
    result = lkc.parse_coverage_strict(
        '{"statuses": {"Denials": "thin"}, "gaps": ["Ask about appeals."]}')
    assert result["statuses"] == {"Denials": "thin"}
    with pytest.raises(ValueError):
        lkc.parse_coverage_strict('{"say": "wrong shape for coverage"}')
    with pytest.raises(ValueError):
        lkc.parse_coverage_strict("no json")


# ------------------------------------------------------------------ item 2: one writer
def _sample_notes():
    return lkc.validate_notes([
        {"topic": "Denials", "text": "Appeal within 30 days of the denial.",
         "quote": "You have 30 days, call 412-555-0134.", "session": "s1",
         "review": "confirmed", "situation": "Claim denied for missing auth.",
         "task": "Get the claim paid.", "action": "Called the payer with the auth.",
         "result": "Paid in full.", "tried_first": "Rebilled as-is.",
         "signal_for_junior": "Denial code CO-197.", "who_else": "Utilization review."},
        {"topic": "Denials", "text": "Keep the denial letter with the claim.",
         "session": "s1", "review": "confirmed"},
        {"topic": "Denials", "text": "I think the payer changed the fax number.",
         "session": "s1", "review": "pending", "unverified": True},
    ])


def test_render_topic_file():
    profile = {"name": "Jane Doe", "role": "Billing Lead", "months": 3}
    output = lkc.render_topic_file(profile, "Denials", _sample_notes())
    assert output.startswith("---\n")
    assert 'id: "jane-doe-denials"' in output
    assert 'person: "Jane Doe"' in output
    assert 'status: "published"' in output
    assert "## Key situations" in output
    assert "## Captured notes" in output
    assert "## Unverified / anecdotal" in output
    assert "Status: confirmed" in output
    assert "Status: unreviewed" in output
    assert "412-555-0134" not in output  # scrubbed in the rendered quote
    assert "[REDACTED PHONE]" in output
    assert "Claim denied for missing auth." in output


def test_render_export_uses_same_writer():
    profile = {"name": "Jane Doe", "role": "Billing Lead", "months": 3,
               "topics": {"Denials": "covered"}}
    output = lkc.render_export_markdown(profile, _sample_notes())
    assert "# Knowledge base overview: Jane Doe" in output
    assert "# Denials" in output
    assert "## Key situations" in output


# ------------------------------------------------------------------ pause/resume math
def test_session_elapsed_seconds_paused_time_excluded():
    paused = {"started": 1000.0, "active_seconds": 120.0, "active_started_at": None}
    assert lkc.session_elapsed_seconds(paused, now=9999.0) == 120.0
    active = {"started": 1000.0, "active_seconds": 120.0, "active_started_at": 1000.0}
    assert lkc.session_elapsed_seconds(active, now=1060.0) == 180.0
    legacy = {"started": 1000.0, "active_seconds": None}
    assert lkc.session_elapsed_seconds(legacy, now=1100.0) == 100.0


@pytest.mark.parametrize(
    "product, expected_product_context",
    [("Claims Portal", "Claims Portal"), (None, "not provided")],
)
def test_run_turn_uses_product_and_interview_context(
    tmp_path, monkeypatch, product, expected_product_context
):
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)
    profile = {
        "name": "Jane Doe",
        "role": "Billing Lead",
        "months": 6,
        "minutes": 10,
        "topics": {"Claims": "thin"},
        "current_topic": "Claims",
    }
    if product is not None:
        profile["product"] = product
    session = {
        "id": "session-context",
        "started": 1000,
        "active_seconds": 0,
        "active_started_at": 1000,
        "history": [{"role": "user", "content": "We handle appeals every Friday."}],
        "notes": [],
        "notes_saved_count": 0,
        "current_topic": "Claims",
    }
    lkc.st.session_state.profile = profile
    lkc.st.session_state.session = session
    captured = {}

    def fake_call_model(system, messages, max_tokens):
        captured["system"] = system
        captured["messages"] = messages
        return '{"say":"What changed in the claims workflow?","topic":"Claims","notes":[]}'

    monkeypatch.setattr(lkc, "call_model", fake_call_model)

    lkc.run_turn("We changed the review process last year.")

    assert "Jane Doe" in captured["system"]
    assert "Billing Lead" in captured["system"]
    assert expected_product_context in captured["system"]
    assert "Use all relevant context" in captured["system"]
    assert any(
        "We handle appeals every Friday." in message["content"]
        for message in captured["messages"]
    )


# ------------------------------------------------------------------ dashboard stats
def test_capture_statistics_counts_published_artifacts(tmp_path, monkeypatch):
    person_dir = tmp_path / "jane-doe"
    person_dir.mkdir()
    published_note = {
        "topic": "Denials",
        "text": "Published note.",
        "review": "confirmed",
    }
    another_published_note = {
        "topic": "Denials",
        "text": "Another published note.",
        "review": "confirmed",
    }
    pending_note = {
        "topic": "Denials",
        "text": "Not yet published.",
        "review": "pending",
    }
    other_topic_note = {
        "topic": "Appeals",
        "text": "Published appeal note.",
        "review": "confirmed",
    }
    (person_dir / "profile.json").write_text(json.dumps({
        "name": "Jane Doe",
        "publish": {
            "folder_id": "folder-1",
            "note_signatures": [
                lkc.note_publication_signature(published_note),
                lkc.note_publication_signature(another_published_note),
                lkc.note_publication_signature(other_topic_note),
            ],
        },
    }))
    (person_dir / "notes.json").write_text(json.dumps([
        published_note, another_published_note, pending_note, other_topic_note,
    ]))
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)

    stats = lkc.capture_statistics()

    assert stats["artifacts_published"] == 2
    assert stats["notes_waiting_to_publish"] == 1


def test_capture_statistics_uses_published_topic_metadata(tmp_path, monkeypatch):
    person_dir = tmp_path / "jane-doe"
    person_dir.mkdir()
    (person_dir / "profile.json").write_text(json.dumps({
        "name": "Jane Doe",
        "publish": {
            "folder_id": "folder-1",
            "note_signatures": ["a", "b", "c"],
            "published_topics": ["denials", "denials", "appeals"],
        },
    }))
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)

    assert lkc.capture_statistics()["artifacts_published"] == 2


def test_published_knowledge_bases_expose_published_topic_labels(
    tmp_path, monkeypatch
):
    person_dir = tmp_path / "jane-doe"
    person_dir.mkdir()
    (person_dir / "profile.json").write_text(json.dumps({
        "name": "Jane Doe",
        "topics": {
            "Denials": "covered",
            "Unpublished topic": "covered",
        },
        "publish": {
            "folder_id": "folder-1",
            "published_topics": ["denials", "appeals"],
        },
    }))
    (person_dir / "notes.json").write_text(json.dumps([
        {"topic": "Appeals", "text": "Published appeal note."},
    ]))
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)

    bases = lkc.published_knowledge_bases()

    assert bases[0]["topics"] == ["Appeals", "Denials"]


def test_published_knowledge_bases_reconstruct_topics_from_published_notes(
    tmp_path, monkeypatch
):
    person_dir = tmp_path / "jane-doe"
    person_dir.mkdir()
    published_note = {"topic": "Payer Contracts", "text": "Published note."}
    unpublished_note = {"topic": "Appeals", "text": "Local-only note."}
    (person_dir / "profile.json").write_text(json.dumps({
        "name": "Jane Doe",
        "publish": {
            "folder_id": "folder-1",
            "note_signatures": [
                lkc.note_publication_signature(published_note),
            ],
        },
    }))
    (person_dir / "notes.json").write_text(json.dumps([
        published_note, unpublished_note,
    ]))
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)

    bases = lkc.published_knowledge_bases()

    assert bases[0]["topics"] == ["Payer Contracts"]


def test_capture_statistics_returns_zero_published_without_data(tmp_path, monkeypatch):
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path / "missing")

    assert lkc.capture_statistics()["artifacts_published"] == 0


def test_delete_local_profile_removes_profile_notes_and_sessions(tmp_path, monkeypatch):
    profile_dir = tmp_path / "jane-doe"
    sessions_dir = profile_dir / "sessions"
    sessions_dir.mkdir(parents=True)
    (profile_dir / "profile.json").write_text(json.dumps({"name": "Jane Doe"}))
    (profile_dir / "notes.json").write_text("[]")
    (sessions_dir / "session-1.json").write_text("{}")
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)

    lkc.delete_local_profile("jane-doe")

    assert not profile_dir.exists()


def test_delete_local_profile_rejects_path_traversal(tmp_path, monkeypatch):
    outside_dir = tmp_path / "outside-profile"
    outside_dir.mkdir()
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path / "interview_data")

    with pytest.raises(ValueError, match="Invalid local profile key"):
        lkc.delete_local_profile("../outside-profile")

    assert outside_dir.is_dir()


def test_interview_usage_report_shows_start_end_duration_and_counts(
    tmp_path, monkeypatch
):
    profile_dir = tmp_path / "jane-doe"
    sessions_dir = profile_dir / "sessions"
    sessions_dir.mkdir(parents=True)
    (profile_dir / "profile.json").write_text(json.dumps({"name": "Jane Doe"}))
    (sessions_dir / "completed.json").write_text(json.dumps({
        "id": "completed",
        "started": 1_700_000_000,
        "ended": 1_700_000_100,
        "active_seconds": 75,
        "notes": [{"text": "not included in report"}],
    }))
    (sessions_dir / "active.json").write_text(json.dumps({
        "id": "active",
        "started": 1_700_000_200,
        "active_seconds": 60,
        "active_started_at": 1_700_000_240,
        "phase": "interview",
        "notes": [{}, {}],
    }))
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)

    report = lkc.interview_usage_report(now=1_700_000_300)

    assert [row["session_id"] for row in report] == ["active", "completed"]
    assert report[0]["status"] == "In progress / saved"
    assert report[0]["duration_minutes"] == 1.0
    assert report[0]["notes_captured"] == 2
    assert report[1]["person"] == "Jane Doe"
    assert report[1]["started_at"]
    assert report[1]["ended_at"]
    assert report[1]["status"] == "Completed"
    assert report[1]["duration_minutes"] == 1.2
    assert set(report[1]) == {
        "person", "session_id", "started_at", "ended_at", "status",
        "duration_minutes", "notes_captured",
    }


def test_interview_usage_report_omits_untracked_duration_for_saved_sessions(
    tmp_path, monkeypatch
):
    profile_dir = tmp_path / "jane-doe"
    sessions_dir = profile_dir / "sessions"
    sessions_dir.mkdir(parents=True)
    (profile_dir / "profile.json").write_text(json.dumps({"name": "Jane Doe"}))
    (sessions_dir / "legacy.json").write_text(json.dumps({
        "id": "legacy",
        "started": 1_700_000_000,
        "active_started_at": 1_700_000_240,
        "phase": "paused",
    }))
    (sessions_dir / "stale.json").write_text(json.dumps({
        "id": "stale",
        "started": 1_700_000_000,
        "active_seconds": 0,
        "active_started_at": 1_700_000_240,
        "phase": "interview",
    }))
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)

    report = lkc.interview_usage_report(now=1_900_000_000)

    by_id = {row["session_id"]: row for row in report}
    assert by_id["legacy"]["status"] == "Paused"
    assert by_id["legacy"]["duration_minutes"] is None
    assert by_id["stale"]["duration_minutes"] is None


def test_persist_session_checkpoints_active_time(monkeypatch, tmp_path):
    session = {
        "id": "active",
        "started": 1000,
        "active_seconds": 60,
        "active_started_at": 1000,
    }
    monkeypatch.setattr(
        lkc.st, "session_state",
        type("SessionState", (), {
            "session": session,
            "profile": {"name": "Jane Doe"},
        })(),
    )
    saved = {}
    monkeypatch.setattr(
        lkc, "time",
        type("Clock", (), {"time": staticmethod(lambda: 1060)})(),
    )
    monkeypatch.setattr(lkc, "save_json", lambda path, data: saved.update(data))
    monkeypatch.setattr(lkc, "rdir", lambda name: tmp_path)

    lkc.persist_session()

    assert session["active_seconds"] == 120
    assert session["active_started_at"] == 1060
    assert saved["active_seconds"] == 120


# ------------------------------------------------------------------ item 6: score threshold
def test_filter_sources_by_score():
    sources = [
        {"file_name": "a.md", "score": 0.9},
        {"file_name": "b.md", "score": 0.1},
        {"file_name": "c.md"},  # no score: kept
    ]
    kept = lkc._filter_sources_by_score(sources)
    assert [s["file_name"] for s in kept] == ["a.md", "c.md"]


def test_filter_sources_skipped_on_0_100_scale():
    sources = [{"file_name": "a.md", "score": 90}, {"file_name": "b.md", "score": 10}]
    assert lkc._filter_sources_by_score(sources) == sources


# ------------------------------------------------------------------ item 5: per-folder withholding
def test_query_withholds_only_warned_folder(monkeypatch):
    def fake_ask(folder_id, question, history):
        if folder_id == "f-bad":
            return ("bad answer",
                    [{"file_name": "bad.md", "score": 0.9, "contents": "bad"}],
                    "indexing warning")
        return ("good answer",
                [{"file_name": "good.md", "score": 0.9,
                  "contents": "## Captured notes\n- note\n  - Status: confirmed"}],
                "")

    monkeypatch.setattr(find_answers, "ask_folder", fake_ask)
    bases = [
        {"name": "Alice", "folder_id": "f-bad"},
        {"name": "Bob", "folder_id": "f-good"},
    ]
    answer, sources, warnings = find_answers.query_entire_knowledge_base(
        "How do I appeal?", [], bases)
    assert "good answer" in answer
    assert "bad answer" not in answer
    assert [s["file_name"] for s in sources] == ["good.md"]
    assert warnings == ["Alice: indexing warning"]


def test_query_withholds_all_when_no_good_sources(monkeypatch):
    def fake_ask(folder_id, question, history):
        return ("", [], "indexing warning")

    monkeypatch.setattr(find_answers, "ask_folder", fake_ask)
    answer, sources, warnings = find_answers.query_entire_knowledge_base(
        "How do I appeal?", [], [{"name": "Alice", "folder_id": "f-bad"}])
    assert answer == ""
    assert sources == []
    assert warnings == ["Alice: indexing warning"]


def test_query_returns_clarification_when_model_requests_one(monkeypatch):
    monkeypatch.setattr(
        find_answers,
        "ask_folder",
        lambda folder_id, question, history: (
            "CLARIFICATION: Are you asking about cron or an individual job?",
            [],
            "",
        ),
    )

    answer, sources, warnings = find_answers.query_entire_knowledge_base(
        "How do I fix it?",
        [],
        [{"name": "Shawn", "folder_id": "shawn"}],
    )

    assert answer == (
        "CLARIFICATION: Are you asking about cron or an individual job?"
    )
    assert sources == []
    assert warnings == []


def test_query_forwards_conversation_history_to_each_folder(monkeypatch):
    history = [
        {"role": "user", "content": "How do I troubleshoot SQL email?"},
        {"role": "assistant", "content": "Check email.log."},
    ]
    received = []
    monkeypatch.setattr(
        find_answers,
        "ask_folder",
        lambda folder_id, question, chat_history: (
            received.append(chat_history)
            or (
                "Check whether cron is running.",
                [{"file_name": "email.md", "score": 0.9}],
                "",
            )
        ),
    )

    find_answers.query_entire_knowledge_base(
        "What if the log is old?",
        history,
        [{"name": "Shawn", "folder_id": "shawn"}],
    )

    assert received == [history]


def test_ask_folder_sends_recent_chat_history(monkeypatch):
    class Response:
        status_code = 200
        headers = {}
        text = ""

        @staticmethod
        def json():
            return {"status": "success", "output": [], "sources": []}

    captured = {}

    def fake_request(method, path, **kwargs):
        captured.update(kwargs)
        return Response()

    monkeypatch.setattr(lkc, "request", fake_request)
    history = [
        {"role": "user", "content": "Earlier question."},
        {"role": "assistant", "content": "Earlier answer."},
    ]

    lkc.ask_folder("folder-1", "What about the log?", history)

    assert captured["json"]["input"] == "What about the log?"
    assert captured["json"]["chat_history"] == history


# ------------------------------------------------------------------ item 5: source display
def test_describe_source():
    contents = (
        "## Key situations\n- note\n  - Status: confirmed\n"
        "## Unverified / anecdotal\n- a rumour"
    )
    desc = find_answers.describe_source({"contents": contents})
    assert desc["section"] == "Unverified / anecdotal"
    assert desc["status"] == "confirmed"
    assert desc["unverified"] is True
    assert find_answers.describe_source({"contents": "no headings"})["section"] == "Unknown section"


def test_answer_text_for_display_unwraps_interviewer_json():
    answer = '{"say":"The retiree did not cover this topic.","topic":"SQL","notes":[]}'
    assert find_answers.answer_text_for_display(answer) == (
        "The retiree did not cover this topic."
    )
    assert find_answers.answer_text_for_display(
        "```json\n" + answer + "\n```"
    ) == "The retiree did not cover this topic."
    assert find_answers.answer_text_for_display("A regular answer.") == (
        "A regular answer."
    )


def test_one_citation_per_retiree_keeps_best_source():
    sources = [
        {"knowledge_base": "Rushi", "file_name": "first.md", "score": "0.61"},
        {"knowledge_base": "Shawn", "file_name": "shawn.md", "score": "0.72"},
        {"knowledge_base": "Rushi", "file_name": "best.md", "score": "67%"},
    ]
    citations = find_answers.one_citation_per_retiree(sources)
    assert [(source["knowledge_base"], source["file_name"]) for source in citations] == [
        ("Rushi", "best.md"),
        ("Shawn", "shawn.md"),
    ]


def test_chat_messages_for_component_include_citations_and_feedback_state():
    messages = [
        {"role": "user", "text": "How do I troubleshoot SQL?"},
        {
            "role": "assistant",
            "text": "Check the queue status.",
            "sources": [
                {
                    "knowledge_base": "Shawn",
                    "file_name": "older.md",
                    "contents": "## Overview\nStatus: confirmed",
                    "score": 0.6,
                },
                {
                    "knowledge_base": "Shawn",
                    "file_name": "best.md",
                    "contents": "## Key situations\nStatus: confirmed",
                    "score": 0.9,
                },
            ],
        },
    ]

    rendered = find_answers.chat_messages_for_component(messages)

    assert rendered[0]["text"] == messages[0]["text"]
    assert rendered[1]["feedback_available"] is True
    assert rendered[1]["feedback_index"] == 1
    assert rendered[1]["citations"] == [{
        "knowledge_base": "Shawn",
        "file_name": "best.md",
        "score": 0.9,
        "section": "Key situations",
        "status": "confirmed",
        "unverified": False,
        "contents": "## Key situations\nStatus: confirmed",
    }]


def test_available_topics_deduplicates_topics_for_search_scope():
    assert find_answers.available_topics([
        {"topics": ["Denials", "Appeals"]},
        {"topics": ["denials", "Payer Contracts", ""]},
    ]) == ["Appeals", "Denials", "Payer Contracts"]


def test_chat_history_for_query_scrubs_and_keeps_grounded_context():
    history = find_answers.chat_history_for_query([
        {"role": "user", "text": "My number is 412-555-0134. How is email sent?"},
        {
            "role": "assistant",
            "text": "Check email.log.",
            "sources": [{"file_name": "email.md"}],
        },
        {"role": "assistant", "text": "Query failed: unavailable"},
        {
            "role": "assistant",
            "text": "Which system are you referring to?",
            "clarification": True,
            "sources": [],
        },
    ])

    assert history == [
        {
            "role": "user",
            "content": "My number is [REDACTED PHONE]. How is email sent?",
        },
        {"role": "assistant", "content": "Check email.log."},
        {"role": "assistant", "content": "Which system are you referring to?"},
    ]


def test_clarification_question_is_recognized_from_model_output():
    assert find_answers.clarification_question_for_display(
        "CLARIFICATION: Are you asking about cron?"
    ) == "Are you asking about cron?"
    assert find_answers.clarification_question_for_display(
        "Here are the documented steps."
    ) is None


def test_answer_feedback_is_logged_only_once(monkeypatch):
    class SessionState(dict):
        __getattr__ = dict.__getitem__

    session_state = SessionState(employee_kb_chat=[
        {"role": "user", "text": "How do I troubleshoot SQL?"},
        {
            "role": "assistant",
            "text": "Check the queue.",
            "sources": [],
            "scope": "Entire knowledge base",
        },
    ])
    feedback = []
    monkeypatch.setattr(find_answers.st, "session_state", session_state)
    monkeypatch.setattr(
        find_answers, "log_qa_feedback",
        lambda **record: feedback.append(record),
    )

    def request_rerun():
        raise RuntimeError("rerun requested")

    monkeypatch.setattr(find_answers.st, "rerun", request_rerun)
    event = {
        "feedback_id": "feedback-1",
        "message_index": 1,
        "vote": "down",
        "reason": "Incomplete",
        "reason": "Incomplete",
    }

    with pytest.raises(RuntimeError, match="rerun requested"):
        find_answers._record_answer_feedback(event)
    find_answers._record_answer_feedback(event)

    assert feedback == [{
        "question": "How do I troubleshoot SQL?",
        "answer": "Check the queue.",
        "vote": "down",
        "scope": "Entire knowledge base",
        "sources": [],
        "reason": "Incomplete",
    }]
    assert session_state.employee_kb_chat[1]["feedback_submitted"] is True
    assert session_state.employee_kb_chat[1]["feedback_vote"] == "down"


def test_chat_messages_for_component_include_citations_and_feedback_state():
    messages = [
        {"role": "user", "text": "How do I troubleshoot SQL?"},
        {
            "role": "assistant",
            "text": "Check the queue status.",
            "sources": [
                {
                    "knowledge_base": "Shawn",
                    "file_name": "older.md",
                    "contents": "## Overview\nStatus: confirmed",
                    "score": 0.6,
                },
                {
                    "knowledge_base": "Shawn",
                    "file_name": "best.md",
                    "contents": "## Key situations\nStatus: confirmed",
                    "score": 0.9,
                },
            ],
        },
    ]

    rendered = find_answers.chat_messages_for_component(messages)

    assert rendered[0]["text"] == messages[0]["text"]
    assert rendered[1]["feedback_available"] is True
    assert rendered[1]["feedback_index"] == 1
    assert rendered[1]["citations"] == [{
        "knowledge_base": "Shawn",
        "file_name": "best.md",
        "score": 0.9,
        "section": "Key situations",
        "status": "confirmed",
        "unverified": False,
        "contents": "## Key situations\nStatus: confirmed",
    }]


def test_chat_messages_for_component_marks_clarifying_question():
    rendered = find_answers.chat_messages_for_component([
        {
            "role": "assistant",
            "text": "Which process do you mean?",
            "clarification": True,
            "sources": [],
        },
    ])

    assert rendered[0]["clarification"] is True
    assert "feedback_available" not in rendered[0]


def test_answer_feedback_is_logged_only_once(monkeypatch):
    class SessionState(dict):
        __getattr__ = dict.__getitem__

    session_state = SessionState(employee_kb_chat=[
        {"role": "user", "text": "How do I troubleshoot SQL?"},
        {
            "role": "assistant",
            "text": "Check the queue.",
            "sources": [],
            "scope": "Entire knowledge base",
        },
    ])
    feedback = []
    monkeypatch.setattr(find_answers.st, "session_state", session_state)
    monkeypatch.setattr(
        find_answers, "log_qa_feedback",
        lambda **record: feedback.append(record),
    )

    def request_rerun():
        raise RuntimeError("rerun requested")

    monkeypatch.setattr(find_answers.st, "rerun", request_rerun)
    event = {
        "feedback_id": "feedback-1",
        "message_index": 1,
        "vote": "down",
        "reason": "Incomplete",
    }

    with pytest.raises(RuntimeError, match="rerun requested"):
        find_answers._record_answer_feedback(event)
    find_answers._record_answer_feedback(event)

    assert feedback == [{
        "question": "How do I troubleshoot SQL?",
        "answer": "Check the queue.",
        "vote": "down",
        "scope": "Entire knowledge base",
        "sources": [],
        "reason": "Incomplete",
    }]
    assert session_state.employee_kb_chat[1]["feedback_submitted"] is True
    assert session_state.employee_kb_chat[1]["feedback_vote"] == "down"


def test_answer_feedback_ignores_clarification_messages(monkeypatch):
    class SessionState(dict):
        __getattr__ = dict.__getitem__

    session_state = SessionState(employee_kb_chat=[
        {"role": "user", "text": "Which system?"},
        {
            "role": "assistant",
            "text": "Which system are you referring to?",
            "sources": [],
            "clarification": True,
        },
    ])
    feedback = []
    monkeypatch.setattr(find_answers.st, "session_state", session_state)
    monkeypatch.setattr(
        find_answers,
        "log_qa_feedback",
        lambda question, answer, count: feedback.append((question, answer, count)),
    )

    find_answers._record_answer_feedback(
        {"feedback_id": "feedback-clarification", "message_index": 1}
    )

    assert feedback == []
    assert "feedback_submitted" not in session_state.employee_kb_chat[1]


def test_query_omits_retirees_who_did_not_cover_the_topic(monkeypatch):
    def fake_ask(folder_id, question, history):
        if folder_id == "f-no-answer":
            return (
                "The retiree did not cover what to do when SQL output is missing.",
                [{
                    "file_name": "retrofit-analysis-problems.md",
                    "contents": "Specific details are not yet captured.",
                    "score": 0.9,
                }],
                "",
            )
        if folder_id == "f-empty":
            return ("", [], "")
        return (
            "The retiree explained the SQL output troubleshooting steps.",
            [{"file_name": "sql-help.md", "score": 0.8}],
            "",
        )

    monkeypatch.setattr(find_answers, "ask_folder", fake_ask)
    answer, sources, warnings = find_answers.query_entire_knowledge_base(
        "The end user has reported no SQL output from last night. What should we do?",
        [],
        [
            {"name": "Rushi", "folder_id": "f-no-answer"},
            {"name": "Empty answer", "folder_id": "f-empty"},
            {"name": "Shawn", "folder_id": "f-answer"},
        ],
    )
    assert "Rushi" not in answer
    assert "Empty answer" not in answer
    assert "Shawn" in answer
    assert [source["knowledge_base"] for source in sources] == ["Shawn"]
    assert warnings == []


def test_query_continues_when_published_folder_is_missing(monkeypatch):
    def fake_ask(folder_id, question, history):
        if folder_id == "missing":
            raise lkc.MatchaFolderNotFoundError(
                "Republish this profile to a Mission you can access."
            )
        return (
            "The answer is in the saved documents.",
            [{"file_name": "answer.md", "score": 0.9}],
            "",
        )

    monkeypatch.setattr(find_answers, "ask_folder", fake_ask)

    answer, sources, warnings = find_answers.query_entire_knowledge_base(
        "How do I do this?",
        [],
        [
            {"name": "Missing profile", "folder_id": "missing"},
            {"name": "Available profile", "folder_id": "available"},
        ],
    )

    assert "Available profile" in answer
    assert [source["knowledge_base"] for source in sources] == ["Available profile"]
    assert warnings == [
        "Missing profile: Republish this profile to a Mission you can access."
    ]


def test_mission_query_404_gives_republish_guidance():
    class Response:
        status_code = 404
        text = '{"error":"Mission, folder or file not found"}'

    with pytest.raises(
        lkc.MatchaFolderNotFoundError,
        match="Administration > Publish to Matcha",
    ):
        lkc.check(Response(), "mission query")


def test_no_coverage_detection_ignores_later_caveats():
    assert find_answers.retiree_did_not_cover_topic(
        "Based on the documents (topic.md), the retiree did not cover this question."
    )
    assert find_answers.retiree_did_not_cover_topic(
        "The provided documents from the retired Desktop Support Analyst do not "
        "cover missing overnight SQL output, as the retiree only discussed network "
        "connectivity."
    )
    assert not find_answers.retiree_did_not_cover_topic(
        "The documents explain the troubleshooting steps. The retiree did not cover "
        "the separate question about root cause."
    )


def test_query_keeps_matching_sources_when_generated_answer_is_empty(monkeypatch):
    source = {
        "file_name": "halt-query-queue.md",
        "contents": "## Key situations\nThe halt query queue can stop processing.",
        "score": 0.9,
    }
    monkeypatch.setattr(
        find_answers,
        "ask_folder",
        lambda folder_id, question, history: ("", [source], ""),
    )
    answer, sources, warnings = find_answers.query_entire_knowledge_base(
        "How do I troubleshoot the Halt query queue?",
        [],
        [{"name": "Shawn", "folder_id": "shawn"}],
    )
    assert "supporting passages were found" in answer
    assert [item["file_name"] for item in sources] == ["halt-query-queue.md"]
    assert warnings == []


def test_query_uses_concise_message_if_model_denies_matching_source(monkeypatch):
    source = {
        "file_name": "troubleshooting-odbc.md",
        "contents": (
            "When there is no SQL output, orphaned SQL Zero TCP jobs can be cleared "
            "by rebooting the client machine."
        ),
        "score": 0.9,
    }
    monkeypatch.setattr(
        find_answers,
        "ask_folder",
        lambda folder_id, question, history: (
            "The provided documents from the retired Desktop Support Analyst do not "
            "cover missing overnight SQL output, as the retiree only discussed network "
            "connectivity.",
            [source],
            "",
        ),
    )
    answer, sources, warnings = find_answers.query_entire_knowledge_base(
        "The end user has reported no SQL output from last night. What should we do?",
        [],
        [{"name": "Desktop Support Analyst", "folder_id": "desktop-support"}],
    )
    assert "relevant passage" in answer
    assert "SQL Zero TCP jobs can be cleared" not in answer
    assert "do not cover" not in answer
    assert [item["file_name"] for item in sources] == ["troubleshooting-odbc.md"]
    assert warnings == []


def test_searching_sayings_has_thirty_entries():
    assert len(find_answers.SEARCHING_SAYINGS) == 30


# ------------------------------------------------------------------ item 8: miss + feedback logs
def test_log_qa_miss_and_feedback(tmp_path, monkeypatch):
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)
    lkc.log_qa_miss("How do I appeal?", [{"name": "Jane"}], ["Jane: warning"])
    lines = (tmp_path / "qa_misses.jsonl").read_text().strip().splitlines()
    record = json.loads(lines[0])
    assert record["question"] == "How do I appeal?"
    assert record["knowledge_bases"] == ["Jane"]
    assert record["warnings"] == ["Jane: warning"]
    assert record["timestamp"]

    lkc.log_qa_feedback(
        "How do I appeal? Call 412-555-0134.",
        "An answer." * 100,
        vote="down",
        scope="Entire knowledge base",
        sources=[{
            "knowledge_base": "Jane",
            "file_name": "appeals.md",
            "contents": "Passage not stored in feedback.",
        }],
        reason="Incomplete",
    )
    feedback = json.loads((tmp_path / "qa_feedback.jsonl").read_text().strip())
    assert feedback["question"] == "How do I appeal? Call [REDACTED PHONE]."
    assert feedback["vote"] == "down"
    assert feedback["reason"] == "Incomplete"
    assert feedback["scope"] == "Entire knowledge base"
    assert feedback["sources"] == 1
    assert feedback["source_refs"] == [{
        "knowledge_base": "Jane",
        "file_name": "appeals.md",
    }]
    assert len(feedback["answer_excerpt"]) == 500


def test_answer_feedback_upvote_captures_scope_and_source_refs(monkeypatch):
    class SessionState(dict):
        __getattr__ = dict.__getitem__

    session_state = SessionState(employee_kb_chat=[
        {"role": "user", "text": "How do I troubleshoot SQL email?"},
        {
            "role": "assistant",
            "text": "Check email.log.",
            "scope": "Email operations",
            "sources": [{
                "knowledge_base": "Shawn Widenhofer",
                "file_name": "troubleshooting-sql-email.md",
                "contents": "Published note content.",
            }],
        },
    ])
    feedback = []
    monkeypatch.setattr(find_answers.st, "session_state", session_state)
    monkeypatch.setattr(
        find_answers,
        "log_qa_feedback",
        lambda **record: feedback.append(record),
    )
    monkeypatch.setattr(
        find_answers.st,
        "rerun",
        lambda: (_ for _ in ()).throw(RuntimeError("rerun requested")),
    )

    with pytest.raises(RuntimeError, match="rerun requested"):
        find_answers._record_answer_feedback({
            "feedback_id": "feedback-up",
            "message_index": 1,
            "vote": "up",
        })

    assert feedback == [{
        "question": "How do I troubleshoot SQL email?",
        "answer": "Check email.log.",
        "vote": "up",
        "scope": "Email operations",
        "sources": [{
            "knowledge_base": "Shawn Widenhofer",
            "file_name": "troubleshooting-sql-email.md",
            "contents": "Published note content.",
        }],
        "reason": None,
    }]
    assert session_state.employee_kb_chat[1]["feedback_vote"] == "up"


def test_answer_feedback_rejects_invalid_reason_for_upvote(monkeypatch):
    class SessionState(dict):
        __getattr__ = dict.__getitem__

    session_state = SessionState(employee_kb_chat=[
        {"role": "user", "text": "Question"},
        {
            "role": "assistant",
            "text": "Answer",
            "sources": [],
            "scope": "Entire knowledge base",
        },
    ])
    feedback = []
    monkeypatch.setattr(find_answers.st, "session_state", session_state)
    monkeypatch.setattr(
        find_answers,
        "log_qa_feedback",
        lambda **record: feedback.append(record),
    )

    find_answers._record_answer_feedback({
        "feedback_id": "feedback-invalid",
        "message_index": 1,
        "vote": "up",
        "reason": "Incomplete",
    })

    assert feedback == []
    assert "feedback_vote" not in session_state.employee_kb_chat[1]


def test_feedback_source_summary_groups_scope_and_counts_legacy_votes():
    rows = admin._aggregate_feedback_sources([
        {
            "vote": "up",
            "scope": "Entire knowledge base",
            "source_refs": [{
                "knowledge_base": "Shawn",
                "file_name": "email.md",
            }],
        },
        {
            "vote": "down",
            "scope": "Entire knowledge base",
            "source_refs": [{
                "knowledge_base": "Shawn",
                "file_name": "email.md",
            }],
        },
        {
            "scope": "Entire knowledge base",
            "source_refs": [{
                "knowledge_base": "Shawn",
                "file_name": "email.md",
            }],
        },
    ])

    assert rows == [{
        "scope": "Entire knowledge base",
        "knowledge_base": "Shawn",
        "source_file": "email.md",
        "helpful_votes": 1,
        "not_helpful_votes": 2,
        "total_votes": 3,
    }]
