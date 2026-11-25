# Legacy Keeper — patched copy, 2026-11-17

Patched copy of the app the user uploaded on Nov 10, 2026, implementing all
8 recommended changes from the Nov 10 review. The originals in
`~/workspace/user/files/` were **not** modified. Copy this folder's contents
into the real repo (keeping the files listed under "Not in this folder"
below) to adopt it.

## Files changed / added

| File | Change |
| --- | --- |
| `legacy_keeper_common.py` | Items 1, 2, 3, 4, 6, 8 (see below) |
| `interview.py` | Items 1, 2, 3 (review merge, publish scrub counts, single-writer export) |
| `find_answers.py` | Items 5, 8 (per-folder withholding, source section/status, miss + feedback logs) |
| `requirements.txt` | Item 7 — pinned (pydantic added) |
| `requirements-dev.txt` | Item 7 — new, pytest pinned |
| `README.md`, `TECHNICAL_GUIDE.md` | Documented the patch (this folder only) |
| `CHANGES.md` | This file |
| `SAMPLE-output.md` | Item 2 — sample topic file rendered by `render_topic_file()` |
| `templates/interview.md` | Copied from the Nov 9 template (unchanged) |
| `tests/conftest.py`, `tests/test_legacy_keeper.py` | Item 8 — 22 pytest tests, no network |
| `interviewer_matcha.py`, `USER_GUIDE.md`, `run_legacy_keeper.ps1` | Copied unchanged |

## The 8 changes

1. **PHI scrub (tripwire, not a guarantee).** `scrub_text()` /
   `scrub_text_with_counts(text) -> (cleaned, counts)` in
   `legacy_keeper_common.py` redacts SSNs, phone numbers, email addresses,
   MRN-style numbers, and full dates (MM/DD/YYYY, YYYY-MM-DD, "March 4,
   1980", labelled DOB) to `[REDACTED …]`. Called in exactly three places:
   (a) inside `call_model()` on every message before it goes to MatchaOS,
   (b) at the start of `run_turn()` on the retiree's text, before it is
   stored in session JSON, and (c) in the Markdown renderers before publish.
   `publish()` records the totals in `profile["publish"]["scrub_counts"]`
   and `interview.py` shows them after a successful publish
   ("Scrubbed before publish: 2 phone numbers, 1 date."). The human PHI
   checkbox stays as a second check. **Limit, stated in code and here:
   regex cannot catch a patient name volunteered in plain words, a
   nickname, or a description that identifies someone. Human review still
   applies; a clean scrub count is not proof a note is safe.**
2. **One Markdown writer.** The Nov 11 draft writer was adopted (not just
   copied): `render_topic_file()` / `render_overview_file()` /
   `render_export_markdown()` replaced `topic_markdown()` /
   `overview_markdown()`, with YAML frontmatter, Key situations (STAR,
   optional fields), Captured notes, and Unverified / anecdotal sections.
   `publish()` uses `group_notes_by_topic()` + `render_topic_file()` and
   the Export view uses `render_export_markdown()` — the same file the Q&A
   side reads, by construction.
3. **Pydantic validation + strict JSON.** `Note` / `TopicFile` models and
   `validate_notes()` from the draft (plus an `id` field on `Note`, so a
   note id round-trips). `publish()` refuses to publish on
   `ValidationError` and the error is shown in the UI. "Save review" in
   `interview.py` now merges edits with `merge_review_edits()` (by row
   position, or by id/session/topic/text when rows were added/deleted) and
   validates before saving — it no longer overwrites `notes.json`
   wholesale and lose fields the editor does not show (session, STAR
   fields, `unverified`, `id`). `parse_turn_strict()` replaced
   `parse_json()` in `run_turn()`; on malformed JSON or a missing `say` it
   raises `ValueError`, the unanswered user turn is dropped, and the
   existing "please resend" retry path runs. `parse_json()` is kept only
   as a deprecated helper. **Deliberate correction:** the short list said
   to use `parse_turn_strict()` in `end_session()` too, but the coverage
   reply has no `say`, so that would fail every coverage check.
   `end_session()` instead uses a new `parse_coverage_strict()`, which
   requires a `statuses` object and raises the same way, so the
   `ready_to_end` retry path still runs.
4. **Topic normalization.** `normalize_topic_key()` / `canonical_topic()`
   from the draft. `run_turn()` maps a model topic (and `switch_to`) to
   the existing profile topic with the same normalized key, so "Denials"
   and "denials" are one topic. `end_session()` maps coverage statuses
   the same way. Publish, export, stats, and
   `pending_publication_articles()` all group by normalized key via
   `group_notes_by_topic()` / `normalize_topic_key()`.
5. **Find Answers.** (a) Each source now shows section (last `## ` heading
   in the passage), status (`Status: confirmed/unreviewed` in the
   passage), and an "Unverified / anecdotal" flag, derived in
   `describe_source()`. (b) Withholding is per folder:
   `query_entire_knowledge_base()` returns `(answer, sources, warnings)`
   with warnings as a list; a warning discards only that folder, good
   folders are kept, and the UI names the withheld folder(s). "Answer
   withheld" appears only when there are no good sources at all.
6. **Retrieval.** `ask_folder()` now uses `max_hits: 6` (was 10) and a
   score threshold `MIN_SOURCE_SCORE`, configurable via
   `MATCHAOS_MIN_SOURCE_SCORE` (default 0.30). The threshold is applied
   only when scores look 0–1 (best score ≤ 1.0); if scores are on a 0–100
   scale, filtering is skipped rather than dropping everything. Sources
   with no numeric score are kept.
7. **Requirements + ZIPs.** `requirements.txt` is pinned (verified on
   PyPI with `python -m pip index versions <package>` on 2026-11-17):
   `streamlit==1.67.0`, `requests==2.34.2`, `python-dotenv==1.2.4`,
   `pydantic==2.14.3`. `requirements-dev.txt` adds `pytest==9.2.0`
   (same verification). **Backup ZIPs: the Nov 5 ZIPs listed in
   TECHNICAL_GUIDE.md were NOT in the upload, so they were NOT inspected
   here. Before committing, check they contain no `interview_data/` or
   `.env`, and do not commit them.**
8. **Miss log + tests.** Every no-source question is appended to
   `interview_data/qa_misses.jsonl` (timestamp, question, knowledge bases
   queried, warnings) via `log_qa_miss()`. Assistant answers have a
   "This answer didn't help" button that appends to
   `interview_data/qa_feedback.jsonl` (question, answer excerpt, sources
   count, timestamp). `tests/test_legacy_keeper.py` has 22 pytest tests
   (scrub + counts, topic keys, grouping, validation, strict parsers,
   rendering, pause/resume elapsed math, score filtering, per-folder
   withholding, source display, miss/feedback logs). They stub Streamlit
   in `tests/conftest.py`, need no network and no MatchaOS key.

## Verification (2026-11-17)

- `python -m compileall -q` on all patched `.py` files: passed.
- `python -m pytest tests/ -q` in a venv with the pinned deps:
  `22 passed`.
- All four app modules also import cleanly under real Streamlit 1.67.0
  (bare-mode warnings only, plus Streamlit's own notice that
  `use_container_width` will be removed after 2025-12-31 — the original
  code uses it; not changed here, flag for a later tidy-up).
- `SAMPLE-output.md` was rendered by `render_topic_file()` with one STAR
  note, one plain note, and one unverified note; the phone number in the
  sample quote is scrubbed to `[REDACTED PHONE]`.
- Pinned versions verified on PyPI, 2026-11-17 (see item 7). The
  verification venv lived under `/tmp` for the core deps; `/tmp` here is
  a 512 MB tmpfs and ran out of space installing Streamlit, so the full
  Streamlit venv was built under `/home/hatch/.lk-verify-venv` with
  `TMPDIR` pointed there, then removed after verification. No system
  Python packages were changed.

## What was NOT changed / not verified

- No live MatchaOS test was run (no key, no network calls in tests).
  `ask_folder()` behaviour against a real Mission is unchanged apart
  from `max_hits` and the score filter.
- No auth, database, or framework changes — same Streamlit + JSON files
  design, same single-instance pilot limits.
- The backup ZIPs were not supplied and not inspected (see item 7).
- `components/dictation_input/`, `.env.example`, `.gitignore`, and
  `.streamlit/config.toml` were not in the upload, so they are not in
  this folder — copy them from the real repo when adopting the patch.
- Old `profile["topics"]` dicts that already contain both "Denials" and
  "denials" as separate keys are not merged on load; new topics are
  canonicalised going forward, and grouping by normalized key means
  publish/export treat them as one file.
- The PHI scrub is a tripwire, not a guarantee (see item 1).
- Score scale: the threshold assumes Matcha returns 0–1 scores; if it
  returns 0–100, filtering is skipped by design (see item 6).
