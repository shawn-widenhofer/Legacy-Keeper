# Legacy Keeper

Legacy Keeper is a Streamlit app for capturing, reviewing, and publishing
knowledge from experienced or retiring colleagues.

## Run locally

Use Python 3.11 or newer. From this folder, create and activate a virtual
environment, install dependencies, and configure the required MatchaOS settings:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set your MatchaOS API key and other required values. Never
commit `.env` or share its contents. Then start the app. The launcher clears
stale Legacy Keeper Streamlit processes on port 8501; it leaves unrecognized
processes alone and reports an error if another app owns that port. It uses the
project virtual environment when available.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_legacy_keeper.ps1
```

Open the local URL printed by Streamlit, usually `http://localhost:8501`.

## Documentation

See [USER_GUIDE.md](./USER_GUIDE.md) for interview workflows, review and
publishing steps, privacy notes, and Windows server pilot deployment guidance.
See [TECHNICAL_GUIDE.md](./TECHNICAL_GUIDE.md) for architecture, model prompt
behavior, data storage, publishing, and technical operations.

## Local data and privacy

Profiles, interview sessions, and notes are stored in the local
`interview_data` folder. This folder and local secrets are excluded from Git.
Back up this data securely; do not commit real interview data or API
credentials. Interview content is sent to the configured MatchaOS API for
processing.

The current app is intended for a controlled pilot. It does not provide
application-level user authentication or per-user authorization. Review the
deployment and privacy guidance in the user guide before sharing access.

## Patched copy — 2026-11-17

This folder is the patched copy implementing all 8 recommended changes from
the Nov 10 review; see [CHANGES.md](./CHANGES.md) for the full list. In
brief: an automatic PHI scrub runs before text reaches the AI and before
publish (a tripwire, not a guarantee — human review still applies); one
Markdown writer with YAML frontmatter and STAR sections serves both publish
and export; notes are validated with Pydantic and publishing is refused on
invalid notes; topics are case-normalised ("Denials" = "denials"); Find
Answers withholds per folder instead of globally, shows each source's
section and confirmed/unreviewed status, and logs unanswered questions to
`interview_data/qa_misses.jsonl` and "didn't help" feedback to
`interview_data/qa_feedback.jsonl`. Retrieval uses `max_hits: 6` with a
score threshold (`MATCHAOS_MIN_SOURCE_SCORE`, default 0.30). Tests:
`python -m pip install -r requirements-dev.txt`, then
`python -m pytest tests/ -q` from this folder.
`components/dictation_input/`, `.env.example`, `.gitignore`, and
`.streamlit/config.toml` were not in the upload, so they are not in this
folder — copy them from the real repo when adopting the patch.
