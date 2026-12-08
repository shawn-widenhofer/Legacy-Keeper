"""Regression tests for the mixed-profile "Save review" bug.

Root cause: imported notes carry the full field set (STAR fields,
unverified), interview notes carry only topic/text/quote/session/review.
st.data_editor builds one table from the union of keys, so interview
rows come back with missing values (None from Streamlit, NaN from a
pandas round-trip) in the STAR/unverified columns. merge_review_edits()
copied those missing values into the stored notes, and validate_notes()
then rejected every note. Nothing on disk was corrupted — validation
raises before save_json.

These tests must FAIL on the unpatched merge_review_edits and PASS on
the patched one.
"""
import math

import pytest

import legacy_keeper_common as lkc

INTERVIEW_NOTE = {
    "topic": "Denials",
    "text": "Always check the payer portal first thing in the morning.",
    "quote": "Check the portal first.",
    "session": "20261203-154949-b302cf31",
    "review": "pending",
}
IMPORTED_NOTE = {
    "topic": "Appeals",
    "text": "File the appeal within thirty days of the denial letter.",
    "quote": "",
    "session": "import",
    "review": "pending",
    "unverified": False,
    "situation": "",
    "task": "",
    "action": "",
    "result": "",
    "tried_first": "",
    "signal_for_junior": "",
    "who_else": "",
}
STAR_KEYS = (
    "situation", "task", "action", "result",
    "tried_first", "signal_for_junior", "who_else",
)


def _mixed_notes():
    return [dict(INTERVIEW_NOTE), dict(IMPORTED_NOTE)]


def _assert_no_missing(note):
    for key, value in note.items():
        assert value is not None, f"{key} is None"
        assert not (isinstance(value, float) and math.isnan(value)), (
            f"{key} is NaN"
        )


def test_pandas_round_trip_mixed_profile_validates():
    """The exact editor round-trip: DataFrame fills missing cells with NaN."""
    pd = pytest.importorskip("pandas")
    edited = pd.DataFrame(_mixed_notes()).to_dict("records")
    merged = lkc.merge_review_edits(_mixed_notes(), edited)
    validated = lkc.validate_notes(merged)  # must not raise
    assert len(validated) == 2
    for note in merged:
        _assert_no_missing(note)
    # The interview note must not gain STAR keys from missing values.
    assert not any(key in merged[0] for key in STAR_KEYS)
    assert "unverified" not in merged[0]
    assert merged[0]["review"] == "pending"


def test_none_values_simulating_streamlit_editor_validates():
    """Same failure with None, which is what real Streamlit returns."""
    edited = []
    for note in _mixed_notes():
        row = dict(note)
        for key in STAR_KEYS:
            row.setdefault(key, None)
        row.setdefault("unverified", None)
        edited.append(row)
    merged = lkc.merge_review_edits(_mixed_notes(), edited)
    lkc.validate_notes(merged)  # must not raise
    for note in merged:
        _assert_no_missing(note)
    assert not any(key in merged[0] for key in STAR_KEYS)


def test_nan_values_are_missing_too():
    edited = []
    for note in _mixed_notes():
        row = dict(note)
        for key in STAR_KEYS:
            row.setdefault(key, float("nan"))
        row.setdefault("unverified", float("nan"))
        edited.append(row)
    merged = lkc.merge_review_edits(_mixed_notes(), edited)
    lkc.validate_notes(merged)  # must not raise
    for note in merged:
        _assert_no_missing(note)


def test_missing_quote_keeps_original_quote():
    edited = [dict(INTERVIEW_NOTE), dict(IMPORTED_NOTE)]
    edited[0]["quote"] = None
    merged = lkc.merge_review_edits(_mixed_notes(), edited)
    assert merged[0]["quote"] == INTERVIEW_NOTE["quote"]
    lkc.validate_notes(merged)


def test_missing_review_and_text_keep_originals():
    edited = [dict(INTERVIEW_NOTE), dict(IMPORTED_NOTE)]
    edited[0]["review"] = None
    edited[0]["text"] = None
    merged = lkc.merge_review_edits(_mixed_notes(), edited)
    assert merged[0]["review"] == "pending"
    assert merged[0]["text"] == INTERVIEW_NOTE["text"]
    lkc.validate_notes(merged)


def test_real_edits_still_apply():
    edited = [dict(INTERVIEW_NOTE), dict(IMPORTED_NOTE)]
    edited[0]["review"] = "confirmed"
    edited[0]["text"] = "Always check the payer portal first, every morning."
    edited[0]["quote"] = "Portal first, every morning."
    merged = lkc.merge_review_edits(_mixed_notes(), edited)
    assert merged[0]["review"] == "confirmed"
    assert merged[0]["text"] == edited[0]["text"]
    assert merged[0]["quote"] == edited[0]["quote"]
    lkc.validate_notes(merged)


def test_genuinely_new_non_empty_column_is_still_added():
    edited = [dict(INTERVIEW_NOTE), dict(IMPORTED_NOTE)]
    edited[0]["situation"] = "Payer denied the claim on a Friday."
    merged = lkc.merge_review_edits(_mixed_notes(), edited)
    assert merged[0]["situation"] == "Payer denied the claim on a Friday."
    lkc.validate_notes(merged)


def test_identity_match_path_skips_missing_values():
    """Different row count (a row deleted in the editor) takes the
    identity-match path — missing values must be skipped there too."""
    original = _mixed_notes()
    edited = [dict(IMPORTED_NOTE)]
    for key in STAR_KEYS:
        edited[0].setdefault(key, None)
    edited[0].setdefault("unverified", None)
    edited[0]["review"] = "confirmed"
    merged = lkc.merge_review_edits(original, edited)
    assert len(merged) == 1
    assert merged[0]["review"] == "confirmed"
    _assert_no_missing(merged[0])
    lkc.validate_notes(merged)
