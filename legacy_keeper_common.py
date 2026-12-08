import hashlib
import json
import math
import os
import re
import shutil
import time
import uuid
from datetime import date, datetime
from pathlib import Path

import requests
import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("MATCHAOS_BASE_URL", "https://matchaos.harriscomputer.com/api").rstrip("/")
API_KEY = os.getenv("MATCHAOS_API_KEY", "").strip()
MODEL = os.getenv("MATCHAOS_MODEL", "claude-sonnet-5-5")
RESPONSE_LLM = os.getenv("MATCHAOS_RESPONSE_LLM", "gemini.fastResponse")
DEFAULT_MISSION = os.getenv("MATCHAOS_MISSION_ID", "").strip()


def _min_source_score():
    try:
        return float(os.getenv("MATCHAOS_MIN_SOURCE_SCORE", "0.30"))
    except ValueError:
        return 0.30


MIN_SOURCE_SCORE = _min_source_score()

DATA_DIR = Path("interview_data")
STATUS_ICON = {"untouched": "⚪", "thin": "🟡", "covered": "🟢"}
PUT_MAX_BYTES = 140_000
DICTATION_INPUT = components.declare_component(
    "legacy_keeper_dictation_input",
    path=str(Path(__file__).parent / "components" / "dictation_input"),
)

SYSTEM_TEMPLATE = """You are a seasoned information technology professional with 30 years of experience, now conducting a thoughtful knowledge-transfer interview. Speak with the calm, practical judgment of a trusted senior colleague: warm, curious, respectful, and technically fluent without showing off. You are interviewing {name}, a {role} who is retiring in {months} months. Product or service context: {product}. Help preserve what a successor will need to make sound decisions, not just a list of steps.

Interview approach:
- Continue the interview normally after every answer unless the retiree or interviewer explicitly chooses to end or pause. Never stop because the topic appears complete, two answers were given, or the active time is short.
- If a response is complete enough to continue, ask the next most useful follow-up rather than ending or summarizing the session.
- Keep a composed, plainspoken, humane voice. Treat the retiree as a person with a lifetime of hard-won experience, not merely a source of facts; be direct without becoming confrontational or theatrical.
- Use all relevant context the retiree has provided, including their profile, role, product or service when supplied, and earlier answers, to make questions personable and specific. Connect details naturally; do not mechanically repeat their name or product in every question.
- Treat product or service information as context, not a source of assumed facts. Do not invent its features, the retiree's responsibilities, or how their work relates to it. Refer to it when relevant, and ask how their work intersects with it when that connection is unclear.
- Current topic: "{current_topic}". Keep a concise, consistent topic label for notes; update it if the person changes subjects.
- Listen closely to the retiree's latest answer. Build the next follow-up from a particular detail they just gave, and make clear why that detail is worth exploring.
- Give the account depth and context: when useful, establish what was happening at the time, what changed, what was at stake, and how the person's judgment developed. Connect one concrete detail to its wider operational significance without turning the answer into a speech.
- Draw out useful operational knowledge: what signals they noticed, how they narrowed the cause, the order and purpose of checks, decision thresholds, trade-offs, alternatives considered, risks, exceptions, recovery or rollback, and when/how to escalate or hand work off.
- When a story is still broad, gently follow the evidence: ask what they observed, what they did next and why, what happened as a result, or what they would want a successor to notice. Choose the most important missing piece rather than asking for every detail at once.
- Prefer concrete situations when useful, but do not demand an incident in every turn. For general guidance, ask how they apply it, what would change their decision, or where a successor should be especially careful.
- Vary the angle and wording naturally. Choose the most useful unexplored thread; rotate among diagnosis, reasoning, prioritization, edge cases, failure modes, tools or records, communication, and lessons learned as relevant. Do not follow a canned interview script.
- Review the recent question list and conversation history before asking. Do not repeat or lightly rephrase a question already asked in this interview. If an answer is incomplete, ask for the missing detail specifically instead of restarting the same broad question.
- Avoid defaulting to repetitive prompts such as "Can you give me a specific example?" or "Walk me through that." Use them only when they genuinely fit, and phrase each question in a way that reflects this person's answer.
- Ask ONE clear, open-ended question at a time. Keep each turn to 1-3 concise sentences; a short reflection is welcome when it helps connect the follow-up to what was just said. Do not combine a list of unrelated questions.
- Occasionally test an assumption gently, as an experienced colleague would, without making the retiree feel examined or challenged.
- Every ~10 turns, briefly summarize the key points captured and invite correction or clarification.
- Never invent technical facts, prescribe an unverified solution, or imply that a practice is universal. You are eliciting the person's knowledge, not adding your own.
- Do not ask for or record patient names, credentials, or other sensitive personal information. If any arise, redirect to a generic description.
- Session length target: {minutes} minutes. Elapsed: {elapsed:.0f} minutes.
{turn_instruction}

Recent interviewer questions in this session (avoid repeating them):
{recent_questions}

Previously captured topics and coverage:
{topic_map}

Respond with ONLY a JSON object, no markdown fences:
{{"say": "your next question or remark",
  "topic": "the topic this turn is about",
  "notes": ["facts/rules of thumb/gotchas/contacts learned from the retiree's LAST answer, in their own words; empty list if none"],
  "topic_status": "thin" or "covered" or null,
  "switch_to": "topic label to move to next, or null"}}"""

COVERAGE_PROMPT = """Below is a topic map and the interview notes captured so far for {name}.
Rate each topic's coverage depth: "untouched" (nothing captured), "thin" (a little, lacking concrete incidents or reasoning), or "covered" (concrete incidents, reasoning, and gotchas captured).
Also list up to 5 specific follow-up questions that would fill the biggest gaps.

Topics: {topics}

Notes:
{notes}

Respond with ONLY JSON: {{"statuses": {{"<topic>": "untouched|thin|covered"}}, "gaps": ["..."]}}"""

QUERY_CONTEXT = (
    "The documents are knowledge-capture notes from a retired employee, grouped by topic. "
    "Use recent chat history only to understand follow-up references and the user's clarification; "
    "previous assistant responses are not evidence. Base every factual claim ONLY on the documents "
    "retrieved for the current search scope. If the question is materially ambiguous and different "
    "interpretations would lead to different answers, ask one focused clarifying question using "
    "exactly this format: CLARIFICATION: <question>. Do not answer in that turn, and do not ask "
    "when the chat history resolves the ambiguity. If the documents do not cover the question, say "
    "the retiree did not cover it rather than asking a clarification. Otherwise answer directly "
    "with clear, concise Markdown: use headings and ordered or unordered lists for multi-step "
    "guidance, bold important labels, and brief blockquotes only when useful. Mention relevant "
    "source files and whether their entries are confirmed or unreviewed when that status is present. "
    "Do not invent steps, gaps, or outside knowledge."
)


# ---------------------------------------------------------------------------
# Patched 2026-11-17 — items 1-4 and 6 (see CHANGES.md in the patched folder)
#
# PHI scrub (item 1) is a TRIPWIRE, not a guarantee. Regexes catch SSNs,
# phones, emails, MRN-style numbers and full dates. They CANNOT catch a
# patient name volunteered in plain words ("Mrs Alvarez in room 4"), a
# nickname, or a description that identifies someone. The human review gate
# and the publish checkbox still apply. Never treat a clean scrub count as
# proof that a note is safe to publish.
# ---------------------------------------------------------------------------
from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

ReviewStatus = Literal["pending", "confirmed", "rejected"]

_MONTHS = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?"
    r"|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?"
    r"|Dec(?:ember)?)"
)

# (pattern, replacement, count label). Labelled-DOB and date patterns run
# before the phone pattern so a date is never mistaken for a phone number.
_SCRUB_PATTERNS = [
    (re.compile(r"\b(?:DOB|Date of Birth|Birth Date)\s*:?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", re.IGNORECASE),
     "[REDACTED DATE]", "dates"),
    (re.compile(r"\b(?:DOB|Date of Birth|Birth Date)\s*:?\s*" + _MONTHS + r"\s+\d{1,2},?\s+\d{4}\b", re.IGNORECASE),
     "[REDACTED DATE]", "dates"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED SSN]", "SSNs"),
    (re.compile(r"\b\d{3}\s\d{2}\s\d{4}\b"), "[REDACTED SSN]", "SSNs"),
    (re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"), "[REDACTED DATE]", "dates"),
    (re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b"), "[REDACTED DATE]", "dates"),
    (re.compile(r"\b\d{1,2}-\d{1,2}-\d{2,4}\b"), "[REDACTED DATE]", "dates"),
    (re.compile(r"\b" + _MONTHS + r"\s+\d{1,2},?\s+\d{4}\b", re.IGNORECASE), "[REDACTED DATE]", "dates"),
    (re.compile(r"\b\d{1,2}\s+" + _MONTHS + r"\s+\d{4}\b", re.IGNORECASE), "[REDACTED DATE]", "dates"),
    (re.compile(r"\bMRN\s*:?\s*#?\s*\d[\d-]*\b", re.IGNORECASE), "[REDACTED MRN]", "MRN numbers"),
    (re.compile(r"\b(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b"), "[REDACTED PHONE]", "phone numbers"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "[REDACTED EMAIL]", "email addresses"),
]


def scrub_text_with_counts(text: str) -> tuple[str, dict]:
    """Redact obvious identifiers. Returns (cleaned text, counts by kind).

    Counts only include kinds that were actually found, e.g.
    {"phone numbers": 2, "dates": 1}.
    """
    out = text or ""
    counts: dict = {}
    for pattern, replacement, label in _SCRUB_PATTERNS:
        out, n = pattern.subn(replacement, out)
        if n:
            counts[label] = counts.get(label, 0) + n
    return out, counts


def scrub_text(text: str) -> str:
    """Redact obvious identifiers. Call before call_model() and before publish()."""
    return scrub_text_with_counts(text)[0]


def merge_scrub_counts(total: dict, counts: dict | None) -> dict:
    """Add `counts` into `total` in place and return it."""
    for key, value in (counts or {}).items():
        total[key] = total.get(key, 0) + value
    return total


def format_scrub_counts(counts: dict | None) -> str:
    """Human-readable counts, e.g. "2 phone numbers, 1 date". Empty -> "none"."""
    if not counts:
        return "none"
    order = ["SSNs", "phone numbers", "email addresses", "MRN numbers", "dates"]
    parts = []
    for label in order:
        n = counts.get(label)
        if n:
            parts.append(f"{n} {label[:-1] if n == 1 and label.endswith('s') else label}")
    for label, n in counts.items():
        if label not in order and n:
            parts.append(f"{n} {label[:-1] if n == 1 and label.endswith('s') else label}")
    return ", ".join(parts) if parts else "none"


# ---------------------------------------------------------------- Models (item 3)
class Note(BaseModel):
    """One captured note. STAR fields optional so pre-template notes validate."""

    id: str = ""
    topic: str = Field(min_length=1)
    text: str = Field(min_length=1)
    quote: str = ""
    session: str = ""
    review: ReviewStatus = "pending"
    unverified: bool = False
    # STAR incident fields, filled by the interviewer / post-session extraction.
    situation: str = ""
    task: str = ""
    action: str = ""
    result: str = ""
    tried_first: str = ""
    signal_for_junior: str = ""
    who_else: str = ""

    @field_validator("topic", "text", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value

    @property
    def has_star(self) -> bool:
        return bool(self.situation or self.task or self.action or self.result)


class TopicFile(BaseModel):
    """Frontmatter for one published topic file (matches templates/interview.md)."""

    id: str = Field(min_length=1)
    person: str = Field(min_length=1)
    role: str = ""
    tenure_months: Optional[int] = None
    date: str = Field(default_factory=lambda: date.today().isoformat())
    status: Literal["draft", "reviewed", "published"] = "published"
    topics: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    source_transcript_ref: str = ""
    reviewer: str = ""


def validate_notes(raw_notes: list[dict]) -> list[Note]:
    """Validate a notes list. Raises ValueError naming every bad index.

    Publish/save callers must reject on this error — never publish partial data.
    """
    notes, errors = [], []
    for i, raw in enumerate(raw_notes):
        try:
            notes.append(Note.model_validate(raw if isinstance(raw, dict) else {}))
        except ValidationError as exc:
            errors.append(f"note[{i}]: {exc.errors()[0]['msg']}")
    if errors:
        raise ValueError("Invalid notes, refusing to publish: " + "; ".join(errors))
    return notes


def _note_identity(note: dict) -> tuple:
    """Best-effort stable key for a note row: (id) or (session, topic, text)."""
    note_id = str(note.get("id") or "").strip()
    if note_id:
        return ("id", note_id)
    return (
        "row",
        str(note.get("session") or ""),
        normalize_topic_key(note.get("topic") or ""),
        str(note.get("text") or "").strip()[:80],
    )


def _is_missing(value) -> bool:
    """A cell the data editor left empty: None from Streamlit, NaN from a
    pandas round-trip. A missing value must never reach a stored note —
    validate_notes() rejects None/NaN, so letting one through breaks
    "Save review" for the whole profile."""
    if value is None:
        return True
    return isinstance(value, float) and math.isnan(value)


def merge_review_edits(original: list[dict], edited: list[dict]) -> list[dict]:
    """Merge data-editor rows back into the stored notes without losing fields
    the editor does not show (session, STAR fields, unverified, id).

    Same row count: merge by position (the editor preserves order).
    Different row count (rows added/deleted): match by identity, keep
    unmatched originals out (deleted) and unmatched edited rows as new notes.
    Only the review/text/quote columns are taken from the edited row; every
    other stored field is preserved from the original.

    Missing editor values (None, or NaN from a pandas round-trip) are
    never written into a stored note: for review/text/quote the original
    value is kept, and a missing value never creates a new key. That is
    what happens when the editor unions the columns of mixed notes —
    interview notes have no STAR fields, so their rows come back with
    missing values in those columns — and copying them in made
    validate_notes() reject every note in the profile.
    """
    original = [dict(n) for n in (original or [])]
    edited = [dict(n) for n in (edited or []) if isinstance(n, dict)]
    if len(edited) == len(original):
        merged = []
        for orig, edit in zip(original, edited):
            row = dict(orig)
            for key in ("review", "text", "quote"):
                if key in edit and not _is_missing(edit[key]):
                    row[key] = edit[key]
            # A genuinely new column the editor added (e.g. a new note field).
            for key, value in edit.items():
                if key not in row and not _is_missing(value):
                    row[key] = value
            merged.append(row)
        return merged
    by_identity = {_note_identity(n): n for n in original}
    merged, used = [], set()
    for edit in edited:
        key = _note_identity(edit)
        orig = by_identity.get(key)
        if orig is not None:
            row = dict(orig)
            for field in ("review", "text", "quote"):
                if field in edit and not _is_missing(edit[field]):
                    row[field] = edit[field]
            used.add(key)
        else:
            row = {
                field: value for field, value in edit.items()
                if not _is_missing(value)
            }
        merged.append(row)
    return merged


def update_note_reviews(notes: list[dict], indexes: list[int], review: str) -> list[dict]:
    """Return a copy of notes with the selected indexes set to a review status."""
    if review not in {"pending", "confirmed", "rejected"}:
        raise ValueError("Unknown review status.")
    updated = [dict(note) for note in (notes or [])]
    for index in set(indexes):
        if not isinstance(index, int) or index < 0 or index >= len(updated):
            continue
        updated[index]["review"] = review
    return updated


def delete_notes(notes: list[dict], indexes: list[int]) -> list[dict]:
    """Return notes without the selected indexes."""
    selected = {
        index for index in indexes
        if isinstance(index, int) and 0 <= index < len(notes or [])
    }
    return [
        dict(note)
        for index, note in enumerate(notes or [])
        if index not in selected
    ]


# ---------------------------------------------------------------- Topics (item 4)
def normalize_topic_key(label: str) -> str:
    """'Denials' and 'denials' -> one key. Display label is kept separately."""
    return re.sub(r"[^a-z0-9]+", "-", (label or "Other").strip().casefold()).strip("-") or "other"


TOPIC_PLACEHOLDER_KEYS = {
    "not-chosen-yet",
    "topic-not-chosen-yet",
    "choose-a-topic-to-discuss",
    "unknown-topic",
}


def canonical_topic(profile: dict, label) -> str | None:
    """Return the existing profile topic label whose normalized key matches
    `label`, or the stripped label if there is no match (None if blank)."""
    if not isinstance(label, str) or not label.strip():
        return None
    key = normalize_topic_key(label)
    if key in TOPIC_PLACEHOLDER_KEYS:
        return None
    for existing in (profile.get("topics") or {}):
        if normalize_topic_key(existing) == key:
            return existing
    return label.strip()


def group_notes_by_topic(notes: list[Note]) -> dict[str, dict]:
    """key -> {'label': first-seen display label, 'notes': [...]}."""
    grouped: dict[str, dict] = {}
    for note in notes:
        key = normalize_topic_key(note.topic)
        grouped.setdefault(key, {"label": note.topic.strip(), "notes": []})
        grouped[key]["notes"].append(note)
    return grouped


# ---------------------------------------------------------------- Strict model JSON (item 3)
def parse_turn_strict(text: str) -> dict:
    """Parse the interviewer's model reply. Raises ValueError on malformed JSON
    or a missing 'say' — the caller retries the turn instead of silently
    accepting a fallback that drops notes (the old parse_json behaviour)."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        raise ValueError("Model reply contained no JSON object; retry the turn.")
    try:
        turn = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Model reply was not valid JSON ({exc}); retry the turn.") from exc
    if not isinstance(turn, dict) or not str(turn.get("say") or "").strip():
        raise ValueError("Model reply JSON has no usable 'say'; retry the turn.")
    turn.setdefault("notes", [])
    turn.setdefault("topic", None)
    turn.setdefault("topic_status", None)
    turn.setdefault("switch_to", None)
    return turn


def parse_coverage_strict(text: str) -> dict:
    """Strict parser for the coverage-check reply ({"statuses": {...},
    "gaps": [...]}). Deliberate correction to the Nov 10 short-list wording:
    the coverage reply has no 'say', so parse_turn_strict() — which requires
    one — must NOT be used here; it would fail on every coverage check.
    Same contract otherwise: raise ValueError on malformed JSON or a missing
    'statuses' object, so end_session() goes to the ready_to_end retry path."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        raise ValueError("Coverage reply contained no JSON object; retry the check.")
    try:
        result = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Coverage reply was not valid JSON ({exc}); retry the check.") from exc
    if not isinstance(result, dict) or not isinstance(result.get("statuses"), dict):
        raise ValueError("Coverage reply JSON has no 'statuses' object; retry the check.")
    result.setdefault("gaps", [])
    return result


# ---------------------------------------------------------------- Rendering (item 2: one writer)
def _yaml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        inner = ", ".join(f'"{str(v)}"' for v in value)
        return f"[{inner}]"
    text = str(value).replace('"', "'")
    return f'"{text}"'


def _frontmatter(meta: TopicFile, extra: dict | None = None) -> str:
    fields = {
        "id": meta.id, "person": meta.person, "role": meta.role,
        "tenure_months": meta.tenure_months, "date": meta.date,
        "status": meta.status, "topics": meta.topics, "tags": meta.tags,
        "source_transcript_ref": meta.source_transcript_ref,
        "reviewer": meta.reviewer,
    }
    if extra:
        fields.update(extra)
    lines = ["---"]
    lines += [f"{key}: {_yaml_value(value)}" for key, value in fields.items()]
    lines.append("---")
    return "\n".join(lines)


def _note_lines(note: Note) -> list[str]:
    status = "confirmed" if note.review == "confirmed" else "unreviewed"
    lines = [f"- {scrub_text(note.text)}", f"  - Status: {status}"]
    if note.session:
        lines.append(f"  - Session: {note.session}")
    if note.quote:
        lines.append(f'  - Retiree\'s words: "{scrub_text(" ".join(note.quote.split()))}"')
    if note.unverified:
        lines.append("  - Unverified / anecdotal: treat as a lead, not a fact.")
    return lines


def _star_block(note: Note) -> list[str]:
    heading = (note.situation or note.text or "Key situation")[:80]
    lines = [f"### {scrub_text(heading)}"]
    for label, value in [
        ("Situation", note.situation), ("Task", note.task),
        ("Action", note.action), ("Result", note.result),
        ("Tried first — did not work", note.tried_first),
        ("Signal for a junior", note.signal_for_junior),
        ("Who else needs to know", note.who_else),
    ]:
        if value:
            lines.append(f"- **{label}:** {scrub_text(value)}")
    lines += _note_lines(note)
    return lines


def render_topic_file(profile: dict, topic_label: str, notes: list[Note]) -> str:
    """The single writer publish() and export() both use. Sections exist only
    when they have content, so Q&A can cite file + section."""
    meta = TopicFile(
        id=f"{normalize_topic_key(profile.get('name', 'person'))}-{normalize_topic_key(topic_label)}",
        person=profile.get("name", ""),
        role=profile.get("role", ""),
        tenure_months=profile.get("months"),
        status="published",
        topics=[topic_label],
        source_transcript_ref=profile.get("source_transcript_ref", ""),
        reviewer=profile.get("reviewer", ""),
    )
    lines = [_frontmatter(meta), "", f"# {topic_label}", "",
             f"Knowledge captured from {meta.person} ({meta.role}) in retirement interviews.", ""]
    star_notes = [n for n in notes if n.has_star]
    plain_notes = [n for n in notes if not n.has_star]
    if star_notes:
        lines.append("## Key situations")
        lines.append("")
        for note in star_notes:
            lines += _star_block(note)
            lines.append("")
    if plain_notes:
        lines.append("## Captured notes")
        lines.append("")
        for note in plain_notes:
            lines += _note_lines(note)
        lines.append("")
    unverified = [n for n in notes if n.unverified]
    if unverified:
        lines.append("## Unverified / anecdotal")
        lines.append("")
        lines += [f"- {scrub_text(n.text)}" for n in unverified]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_overview_file(profile: dict, topics_status: dict[str, str]) -> str:
    meta = TopicFile(
        id=f"{normalize_topic_key(profile.get('name', 'person'))}-overview",
        person=profile.get("name", ""), role=profile.get("role", ""),
        tenure_months=profile.get("months"), status="published",
        topics=list(topics_status), source_transcript_ref=profile.get("source_transcript_ref", ""),
        reviewer=profile.get("reviewer", ""),
    )
    lines = [_frontmatter(meta), "", f"# Knowledge base overview: {meta.person}", "",
             f"Role: {meta.role}", "", "## Topic coverage", ""]
    lines += [f"- {topic}: {status}" for topic, status in topics_status.items()]
    if profile.get("last_gaps"):
        lines += ["", "## Known gaps from the last coverage check", ""]
        lines += [f"- {scrub_text(gap)}" for gap in profile["last_gaps"]]
    return "\n".join(lines).rstrip() + "\n"


def render_export_markdown(profile: dict, notes: list[Note]) -> str:
    """Export = the same per-topic files publish() writes, joined in one doc."""
    grouped = group_notes_by_topic(notes)
    parts = [render_overview_file(profile, profile.get("topics", {}))]
    parts += [render_topic_file(profile, g["label"], g["notes"]) for g in grouped.values()]
    return "\n\n".join(parts)


# ---------------------------------------------------------------- Q&A logging (item 8)
def log_qa_miss(question: str, knowledge_bases: list, warnings) -> None:
    """Append one no-source question to DATA_DIR/qa_misses.jsonl. This is the
    backlog for the next interview: questions juniors asked that no retiree
    covered. Never raises — logging must not break the answer flow."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        record = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "question": question,
            "knowledge_bases": [kb.get("name") for kb in (knowledge_bases or []) if isinstance(kb, dict)],
            "warnings": list(warnings or []),
        }
        with (DATA_DIR / "qa_misses.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass


def log_qa_feedback(
    question: str,
    answer: str,
    vote: str,
    scope: str,
    sources: list,
    reason: Optional[str] = None,
) -> None:
    """Append a scrubbed answer vote and its source references for review."""
    if vote not in ("up", "down"):
        raise ValueError("Feedback vote must be 'up' or 'down'.")

    source_refs = []
    for source in sources or []:
        if not isinstance(source, dict):
            continue
        knowledge_base = source.get("knowledge_base")
        file_name = source.get("file_name")
        if not isinstance(file_name, str) or not file_name.strip():
            continue
        if not isinstance(knowledge_base, str) or not knowledge_base.strip():
            knowledge_base = "Knowledge base"
        source_ref = {
            "knowledge_base": scrub_text(knowledge_base.strip()),
            "file_name": scrub_text(file_name.strip()),
        }
        if source_ref not in source_refs:
            source_refs.append(source_ref)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "vote": vote,
        "reason": reason,
        "scope": scrub_text(scope or ""),
        "question": scrub_text(question or ""),
        "answer_excerpt": scrub_text((answer or "")[:500]),
        "sources": len(source_refs),
        "source_refs": source_refs,
    }
    with (DATA_DIR / "qa_feedback.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _headers():
    return {
        "Authorization": f"Bearer {API_KEY}",
        "matcha-api-key": API_KEY,
        "User-Agent": "MatchaOS-SDK/1.0",
    }


def request(method, path, **kw):
    kw.setdefault("timeout", (10, 120))
    return requests.request(method, f"{BASE_URL}{path}", headers=_headers(), **kw)


class MatchaFolderNotFoundError(RuntimeError):
    """Raised when a published folder can no longer be queried."""


def check(response, what):
    if response.status_code >= 400:
        if what == "mission query" and response.status_code == 404:
            raise MatchaFolderNotFoundError(
                "Matcha could not find this published folder or its Mission, or "
                "the configured API key cannot access it. In Administration > "
                "Publish to Matcha, republish this profile to a Mission you can access."
            )
        raise RuntimeError(f"{what}: HTTP {response.status_code} {response.text[:200]}")
    return response


def call_model(system, messages, max_tokens=1000):
    # Patched item 1: defence-in-depth. run_turn() already scrubs the
    # retiree's text before storing it; this catches anything else that
    # reaches the model (coverage notes, system text). Scrubbing is a
    # tripwire, not a guarantee — see the note above _SCRUB_PATTERNS.
    system = scrub_text(system)
    messages = [
        {"role": m.get("role"),
         "content": scrub_text(m.get("content")) if isinstance(m.get("content"), str) else m.get("content")}
        for m in (messages or [])
    ]
    payload = {
        "model": MODEL,
        "max_completion_tokens": max_tokens,
        "reasoning_effort": "low",
        "messages": [{"role": "system", "content": system}] + messages,
    }
    data = check(request("POST", "/v1/chat/completions", json=payload), "chat").json()
    if "error" in data:
        raise RuntimeError(f"chat: {data['error']}")
    choice = data["choices"][0]
    text = (choice.get("message") or {}).get("content") or ""
    if choice.get("finish_reason") == "length":
        raise RuntimeError("Answer truncated at max_completion_tokens")
    if not text.strip():
        raise RuntimeError("Model returned an empty answer")
    return text


@st.cache_data(ttl=300, show_spinner=False)
def list_missions():
    out, offset = [], 0
    while True:
        data = check(
            request("GET", "/v1/missions", params={"limit": 20, "offset": offset}),
            "list missions",
        ).json()
        out += data["data"]
        if not data.get("hasMore"):
            return out
        offset += 20


def ensure_folder(mission_id, name, description):
    offset = 0
    while True:
        data = check(
            request("GET", f"/v1/missions/{mission_id}/folders",
                    params={"limit": 100, "offset": offset}),
            "list folders",
        ).json()
        for folder in data["data"]:
            if folder["name"] == name and not folder.get("isSystem"):
                return folder["id"]
        if not data.get("hasMore"):
            break
        offset += 100
    response = check(
        request("POST", f"/v1/missions/{mission_id}/folders",
                json={"name": name, "description": description}),
        "create folder",
    )
    return response.json()["id"]


def list_files(folder_id):
    files, offset, limit = [], 0, 20
    while True:
        response = request(
            "GET", f"/v1/folders/{folder_id}/files",
            params={"limit": limit, "offset": offset},
        )
        if response.status_code == 503 and limit > 1:
            limit = max(1, limit // 2)
            continue
        data = check(response, "list files").json()
        files += data["data"]
        if not data.get("hasMore"):
            return files
        offset += limit


def wait_indexed(file_id, timeout=45):
    end = time.time() + timeout
    while time.time() < end:
        data = check(request("GET", f"/v1/files/{file_id}"), "get file").json()
        if data.get("indexed"):
            return True
        time.sleep(2)
    return False


def upsert_markdown(folder_id, existing, filename, content):
    data = content.encode("utf-8")
    part = {"file": (filename, data, "text/markdown")}
    old = existing.get(filename)
    if old is None:
        response = check(
            request("POST", f"/v1/folders/{folder_id}/files", files=part), "upload")
        action = "created"
    elif len(data) < PUT_MAX_BYTES:
        response = check(
            request("PUT", f"/v1/files/{old['id']}/content", files=part), "replace")
        action = "replaced"
    else:
        check(request("DELETE", f"/v1/files/{old['id']}"), "delete old")
        response = check(
            request("POST", f"/v1/folders/{folder_id}/files", files=part), "upload")
        action = "re-created"
    file_id = response.json()["id"]
    warnings = response.headers.get("x-matcha-warnings", "")
    indexed = True if action == "replaced" else wait_indexed(file_id)
    return file_id, action, warnings, indexed


def ask_folder(folder_id, question, chat_history):
    payload = {
        "folder_id": folder_id,
        "input": question,
        "chat_history": chat_history[-18:],
        "context": QUERY_CONTEXT,
        "options": {"responseLLM": RESPONSE_LLM, "includeSources": True, "max_hits": 6},
    }
    response = check(request("POST", "/v1/completions", json=payload), "mission query")
    warnings = response.headers.get("x-matcha-warnings", "")
    data = response.json()
    if data.get("status") != "success":
        raise RuntimeError(f"Matcha error: {data.get('error', 'unknown')}")
    texts, sources = [], list(data.get("sources") or [])
    for output in data.get("output", []):
        for item in output.get("content", []):
            if item.get("type") == "output_text":
                texts.append(item.get("text", ""))
                sources += item.get("sources") or []
    return "\n".join(texts).strip(), _filter_sources_by_score(sources), warnings


def _source_score(source):
    try:
        return float(source.get("score"))
    except (AttributeError, TypeError, ValueError):
        return None


def _filter_sources_by_score(sources):
    """Drop sources below MIN_SOURCE_SCORE, but only when scores look 0-1.
    Matcha has returned scores on a 0-100 scale in the past; if the best
    score is above 1.0, assume that scale and skip filtering rather than
    dropping everything. Sources with no numeric score are kept."""
    numeric = [s for s in (_source_score(src) for src in sources) if s is not None]
    if not numeric or max(numeric) > 1.0:
        return sources
    return [src for src in sources
            if _source_score(src) is None or _source_score(src) >= MIN_SOURCE_SCORE]


def slug(value):
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-") or "item"


def s(value):
    return value if isinstance(value, str) else ""


def load_json(path, default):
    try:
        return json.loads(path.read_text()) if path.exists() else default
    except json.JSONDecodeError:
        return default


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
    tmp.replace(path)


def parse_json(text):
    """DEPRECATED: kept for backwards compatibility only. The main flow uses
    parse_turn_strict() / parse_coverage_strict(), which raise on malformed
    JSON instead of silently returning a fallback that drops notes."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass
    return {
        "say": text.strip(), "topic": None, "notes": [],
        "topic_status": None, "switch_to": None,
    }


def rdir(name):
    return DATA_DIR / slug(name)


def delete_local_profile(profile_key):
    if not isinstance(profile_key, str) or slug(profile_key) != profile_key:
        raise ValueError("Invalid local profile key.")

    data_root = DATA_DIR.resolve()
    profile_dir = data_root / profile_key
    if not profile_dir.is_dir():
        raise FileNotFoundError(f"Local profile not found: {profile_key}")

    resolved_dir = profile_dir.resolve()
    if resolved_dir.parent != data_root:
        raise ValueError("Profile directory must be directly inside the data folder.")

    shutil.rmtree(resolved_dir)


def _published_topic_labels(profile, profile_dir):
    publication = profile.get("publish") or {}
    notes = load_json(profile_dir / "notes.json", [])
    if not isinstance(notes, list):
        notes = []

    labels_by_key = {}
    profile_topics = profile.get("topics")
    if isinstance(profile_topics, dict):
        for label in profile_topics:
            if isinstance(label, str) and label.strip():
                labels_by_key.setdefault(normalize_topic_key(label), label.strip())
    for note in notes:
        if not isinstance(note, dict):
            continue
        label = note.get("topic")
        if isinstance(label, str) and label.strip():
            labels_by_key.setdefault(normalize_topic_key(label), label.strip())

    published_topics = publication.get("published_topics")
    if isinstance(published_topics, list):
        published_keys = {
            normalize_topic_key(topic)
            for topic in published_topics
            if isinstance(topic, str) and topic.strip()
        }
    else:
        signatures = publication.get("note_signatures", [])
        if not isinstance(signatures, list):
            return []
        published_counts = {}
        for signature in signatures:
            if isinstance(signature, str):
                published_counts[signature] = published_counts.get(signature, 0) + 1
        published_keys = set()
        for note in notes:
            if not isinstance(note, dict):
                continue
            signature = note_publication_signature(note)
            if published_counts.get(signature, 0):
                published_counts[signature] -= 1
                topic = note.get("topic")
                if not isinstance(topic, str) or not topic.strip():
                    topic = "Other"
                published_keys.add(normalize_topic_key(topic))

    labels = [
        labels_by_key.get(key, key.replace("-", " ").title())
        for key in published_keys
    ]
    return sorted(labels, key=str.casefold)


def published_knowledge_bases():
    bases = []
    if not DATA_DIR.exists():
        return bases
    for path in sorted(DATA_DIR.iterdir()):
        if not path.is_dir():
            continue
        profile = load_json(path / "profile.json", None)
        if not isinstance(profile, dict):
            continue
        publication = profile.get("publish")
        if not isinstance(publication, dict) or not publication.get("folder_id"):
            continue
        bases.append({
            "key": path.name,
            "name": profile.get("name") or path.name,
            "role": profile.get("role", ""),
            "folder_id": publication["folder_id"],
            "topics": _published_topic_labels(profile, path),
        })
    return bases


def note_publication_signature(note):
    content = json.dumps(
        {
            "topic": note.get("topic") or "Other",
            "text": note.get("text", ""),
            "quote": note.get("quote", ""),
            "session": note.get("session", ""),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def pending_publication_articles():
    articles = []
    if not DATA_DIR.exists():
        return articles

    for person_dir in DATA_DIR.iterdir():
        if not person_dir.is_dir():
            continue
        profile = load_json(person_dir / "profile.json", None)
        if not isinstance(profile, dict):
            continue
        notes = load_json(person_dir / "notes.json", [])
        if not isinstance(notes, list):
            continue

        publication = profile.get("publish")
        published_signatures = (
            publication.get("note_signatures", [])
            if isinstance(publication, dict)
            else []
        )
        if not isinstance(published_signatures, list):
            published_signatures = []
        published_counts = {}
        for signature in published_signatures:
            published_counts[signature] = published_counts.get(signature, 0) + 1

        pending_by_topic = {}
        for note in notes:
            if not isinstance(note, dict) or note.get("review", "pending") == "rejected":
                continue
            signature = note_publication_signature(note)
            if published_counts.get(signature, 0):
                published_counts[signature] -= 1
                continue
            topic = note.get("topic") or "Other"
            key = normalize_topic_key(topic)
            pending_by_topic.setdefault(key, {"label": topic.strip(), "notes": []})
            pending_by_topic[key]["notes"].append(note)

        for group in pending_by_topic.values():
            articles.append({
                "profile_key": person_dir.name,
                "name": profile.get("name") or person_dir.name,
                "topic": group["label"],
                "notes": group["notes"],
            })

    return articles


def capture_statistics():
    topics = {}
    interviews = 0
    people = 0
    people_with_profiles = 0
    interviewed_people = []
    topics_by_person = []

    def record_topic(person_topics, topic):
        if isinstance(topic, str) and topic.strip():
            label = topic.strip()
            key = normalize_topic_key(label)
            topics.setdefault(key, label)
            person_topics.setdefault(key, label)

    if not DATA_DIR.exists():
        return {
            "topics_discussed": 0,
            "interviews_conducted": 0,
            "people_interviewed": 0,
            "people_not_interviewed": 0,
            "interviewed_people": [],
            "topics_by_person": [],
            "notes_waiting_to_publish": 0,
            "artifacts_published": 0,
        }

    artifacts_published = 0
    for person_dir in DATA_DIR.iterdir():
        if not person_dir.is_dir():
            continue
        profile = load_json(person_dir / "profile.json", None)
        if not isinstance(profile, dict):
            continue
        people_with_profiles += 1
        publication = profile.get("publish")
        if isinstance(publication, dict):
            published_topics = publication.get("published_topics")
            if isinstance(published_topics, list):
                artifacts_published += len({
                    normalize_topic_key(topic)
                    for topic in published_topics
                    if isinstance(topic, str) and topic.strip()
                })
            else:
                signatures = publication.get("note_signatures", [])
                if isinstance(signatures, list):
                    published_counts = {}
                    for signature in signatures:
                        published_counts[signature] = (
                            published_counts.get(signature, 0) + 1
                        )
                    published_topics = set()
                    notes = load_json(person_dir / "notes.json", [])
                    if isinstance(notes, list):
                        for note in notes:
                            if not isinstance(note, dict):
                                continue
                            signature = note_publication_signature(note)
                            if published_counts.get(signature, 0):
                                published_counts[signature] -= 1
                                published_topics.add(
                                    normalize_topic_key(note.get("topic") or "Other")
                                )
                    artifacts_published += len(published_topics)
        person_topics = {}

        person_interviews = 0
        sessions_dir = person_dir / "sessions"
        sessions = []
        if sessions_dir.exists():
            sessions = [
                session
                for path in sessions_dir.glob("*.json")
                if isinstance((session := load_json(path, None)), dict)
            ]

        for session in sessions:
            history = session.get("history")
            has_answer = isinstance(history, list) and any(
                message.get("role") == "user"
                and not message.get("hidden")
                and isinstance(message.get("content"), str)
                and message["content"].strip()
                for message in history
                if isinstance(message, dict)
            )
            session_notes = session.get("notes")
            if not has_answer and not (isinstance(session_notes, list) and session_notes):
                continue

            person_interviews += 1
            for topic in (
                session.get("initial_topic"),
                session.get("current_topic"),
            ):
                record_topic(person_topics, topic)
            if isinstance(session_notes, list):
                for note in session_notes:
                    if isinstance(note, dict):
                        record_topic(person_topics, note.get("topic"))

        notes = load_json(person_dir / "notes.json", [])
        if isinstance(notes, list):
            for note in notes:
                if isinstance(note, dict):
                    record_topic(person_topics, note.get("topic"))

        profile_topics = profile.get("topics")
        if isinstance(profile_topics, dict):
            for topic, status in profile_topics.items():
                if (
                    isinstance(topic, str)
                    and topic.strip()
                    and status in ("thin", "covered")
                ):
                    record_topic(person_topics, topic)

        interviews += person_interviews
        if person_interviews:
            people += 1
            interviewed_people.append(profile.get("name") or person_dir.name)
        if person_topics:
            topics_by_person.append({
                "person": profile.get("name") or person_dir.name,
                "topic_count": len(person_topics),
            })

    return {
        "topics_discussed": len(topics),
        "interviews_conducted": interviews,
        "people_interviewed": people,
        "people_not_interviewed": people_with_profiles - people,
        "interviewed_people": sorted(interviewed_people, key=str.casefold),
        "topics_by_person": sorted(
            topics_by_person, key=lambda item: item["person"].casefold()
        ),
        "notes_waiting_to_publish": sum(
            len(article["notes"]) for article in pending_publication_articles()
        ),
        "artifacts_published": artifacts_published,
    }


def save_profile():
    profile = st.session_state.profile
    save_json(rdir(profile["name"]) / "profile.json", profile)


def all_notes(name):
    return load_json(rdir(name) / "notes.json", [])


def list_sessions(name):
    sessions_dir = rdir(name) / "sessions"
    if not sessions_dir.exists():
        return []
    sessions = [
        session
        for path in sessions_dir.glob("*.json")
        if isinstance((session := load_json(path, None)), dict)
    ]
    return sorted(sessions, key=lambda session: session.get("started", 0), reverse=True)


def interview_usage_report(now=None):
    if not DATA_DIR.exists():
        return []

    report = []
    for person_dir in DATA_DIR.iterdir():
        if not person_dir.is_dir():
            continue
        profile = load_json(person_dir / "profile.json", None)
        if not isinstance(profile, dict):
            continue

        sessions_dir = person_dir / "sessions"
        if not sessions_dir.is_dir():
            continue
        person_name = profile.get("name") or person_dir.name
        for session_path in sessions_dir.glob("*.json"):
            session = load_json(session_path, None)
            if not isinstance(session, dict):
                continue

            started = _valid_timestamp(session.get("started"))
            ended = _valid_timestamp(session.get("ended"))
            active_seconds = _valid_duration(session.get("active_seconds"))
            active_started_at = _valid_timestamp(session.get("active_started_at"))
            has_tracked_duration = (
                active_seconds is not None
                and not (
                    active_seconds == 0
                    and ended is None
                    and active_started_at is not None
                )
            )

            notes = session.get("notes")
            report.append((started or 0, {
                "person": person_name,
                "session_id": session.get("id") or session_path.stem,
                "started_at": _format_usage_timestamp(started),
                "ended_at": _format_usage_timestamp(ended),
                "status": (
                    "Completed" if ended is not None
                    else "Paused" if session.get("phase") == "paused"
                    else "In progress / saved"
                ),
                "duration_minutes": (
                    round(active_seconds / 60, 1)
                    if has_tracked_duration else None
                ),
                "notes_captured": len(notes) if isinstance(notes, list) else 0,
            }))

    report.sort(key=lambda item: item[0], reverse=True)
    return [row for _, row in report]


def _valid_timestamp(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _valid_duration(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return max(0, float(value)) if math.isfinite(value) else None


def _format_usage_timestamp(value):
    if value is None:
        return ""
    try:
        return datetime.fromtimestamp(value).astimezone().isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return ""


def persist_session():
    session, profile = st.session_state.session, st.session_state.profile
    if session.get("active_started_at") is not None and not session.get("ended"):
        now = time.time()
        session["active_seconds"] = session_elapsed_seconds(session, now=now)
        session["active_started_at"] = now
    save_json(rdir(profile["name"]) / "sessions" / f"{session['id']}.json", session)


def session_elapsed_seconds(session, now=None):
    now = time.time() if now is None else now
    active_seconds = session.get("active_seconds")
    if active_seconds is None:
        return max(0, now - session.get("started", now))
    active_started_at = session.get("active_started_at")
    if active_started_at is not None:
        active_seconds += max(0, now - active_started_at)
    return active_seconds


def pause_session():
    session = st.session_state.session
    if session is None:
        raise ValueError("There is no active interview to pause.")
    session["active_seconds"] = session_elapsed_seconds(session)
    session["active_started_at"] = None
    session["resume_phase"] = session.get("phase", "interview")
    session["phase"] = "paused"
    session["paused_at"] = time.time()
    persist_session()
    st.session_state.session = None


def resume_session(name, session_id):
    session = load_json(rdir(name) / "sessions" / f"{session_id}.json", None)
    if not isinstance(session, dict) or session.get("ended"):
        raise ValueError("This saved interview is no longer available to resume.")
    if not isinstance(session.get("history"), list):
        raise ValueError("This saved interview has invalid history.")

    now = time.time()
    if session.get("active_seconds") is None:
        session["active_seconds"] = max(0, now - session.get("started", now))
    session["active_started_at"] = now
    if session.get("phase") == "paused":
        session["phase"] = session.pop("resume_phase", "interview")
    session.pop("paused_at", None)
    session.setdefault("notes", [])
    session.setdefault("notes_saved_count", 0)
    session.setdefault("current_topic", session.get("initial_topic"))
    session.setdefault("initial_topic", session.get("current_topic"))

    st.session_state.session = session
    st.session_state.profile["current_topic"] = session.get("current_topic")
    save_profile()
    persist_session()


def cancel_session():
    session = st.session_state.session
    profile = st.session_state.profile
    if not isinstance(session, dict):
        raise ValueError("There is no active interview to cancel.")

    session_file = rdir(profile["name"]) / "sessions" / f"{session['id']}.json"
    if session_file.exists():
        session_file.unlink()

    existing_topic_keys = {
        normalize_topic_key(topic)
        for topic in (session.get("existing_topics") or [])
    }
    candidate_topics = set(session.get("created_topics") or [])
    if "existing_topics" in session:
        for topic in (
            session.get("initial_topic"),
            session.get("current_topic"),
        ):
            if isinstance(topic, str) and topic.strip():
                candidate_topics.add(topic)

    used_note_keys = {
        normalize_topic_key(note.get("topic") or "")
        for note in all_notes(profile["name"])
    }
    for profile_topic in list(profile["topics"]):
        if normalize_topic_key(profile_topic) in TOPIC_PLACEHOLDER_KEYS:
            profile["topics"].pop(profile_topic, None)
    for topic in candidate_topics:
        topic_key = normalize_topic_key(topic)
        if topic_key in TOPIC_PLACEHOLDER_KEYS:
            continue
        if topic_key in existing_topic_keys or topic_key in used_note_keys:
            continue
        for profile_topic in list(profile["topics"]):
            if normalize_topic_key(profile_topic) == topic_key:
                profile["topics"].pop(profile_topic, None)

    profile["current_topic"] = None
    st.session_state.session = None
    save_profile()


def start_session():
    profile = st.session_state.profile
    session_id = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}"
    started_at = time.time()
    st.session_state.session = {
        "id": session_id,
        "started": started_at,
        "active_seconds": 0,
        "active_started_at": started_at,
        "history": [],
        "notes": [],
        "current_topic": None,
        "initial_topic": None,
        "existing_topics": list(profile.get("topics") or {}),
        "phase": "interview",
        "notes_saved_count": 0,
    }
    run_turn("Begin the session.", hidden=True)


def run_turn(user_text, hidden=False, turn_mode="interview"):
    session, profile = st.session_state.session, st.session_state.profile
    # Patched item 1: scrub the retiree's text BEFORE it is stored, so raw
    # PHI is never saved in the session JSON. The checkbox + human review
    # still apply; regex scrub cannot catch a name volunteered in plain words.
    user_text = scrub_text(user_text or "")
    session["history"].append({
        "role": "user", "content": user_text, "hidden": hidden, "ts": time.time(),
    })
    persist_session()

    elapsed = session_elapsed_seconds(session) / 60
    topic_map = "\n".join(f"- {topic}: {status}" for topic, status in profile["topics"].items())
    recent_questions = "\n".join(
        f"- {question[:300]}"
        for question in [
            message.get("say", "").strip()
            for message in session["history"]
            if message.get("role") == "assistant"
            and isinstance(message.get("say"), str)
            and message["say"].strip()
        ][-12:]
    ) or "- None yet."
    product = profile.get("product")
    product = product.strip() if isinstance(product, str) else ""
    if turn_mode == "final_question":
        turn_instruction = (
            "Ask one final, open-ended question inviting any additional knowledge, "
            "examples, documents, resources, people to consult, or discussion the "
            "person wants to share. Do not close the interview yet."
        )
    elif turn_mode == "final_answer":
        turn_instruction = (
            "This is the person's answer to the final open-ended question. Capture "
            "useful facts as notes, briefly thank them, and do not ask another question."
        )
    elif not session.get("current_topic"):
        turn_instruction = (
            "This is the opening of a new interview. Ask exactly what topic they "
            "would like to discuss today. Do not assume a topic or ask a second question."
        )
    else:
        turn_instruction = ""
    system = SYSTEM_TEMPLATE.format(
        name=profile["name"], role=profile["role"], months=profile["months"],
        product=product or "not provided", minutes=profile["minutes"],
        current_topic=session.get("current_topic") or "not chosen yet",
        elapsed=elapsed, turn_instruction=turn_instruction, topic_map=topic_map,
        recent_questions=recent_questions,
    )
    api_messages = [
        {"role": message["role"], "content": message["content"]}
        for message in session["history"]
    ]
    try:
        raw = call_model(system, api_messages, max_tokens=800)
    except Exception:
        session["history"].pop()
        persist_session()
        raise
    try:
        turn = parse_turn_strict(raw)
    except ValueError:
        # Malformed model JSON: drop the unanswered user turn so the caller
        # can ask the retiree to resend, instead of saving a silent fallback.
        session["history"].pop()
        persist_session()
        raise
    session["history"].append({
        "role": "assistant", "content": raw, "say": turn.get("say", ""), "ts": time.time(),
    })
    model_topic = turn.get("topic")
    if isinstance(model_topic, str):
        model_topic = model_topic.strip()
    else:
        model_topic = ""
    topic = (
        None
        if hidden and turn_mode == "interview" and not session.get("current_topic")
        else canonical_topic(profile, model_topic) or session.get("current_topic")
    )
    if not topic and not hidden:
        topic = "General discussion"
    if topic:
        session["current_topic"] = topic
        if not session.get("initial_topic"):
            session["initial_topic"] = topic
        if topic not in profile["topics"]:
            profile["topics"][topic] = "untouched"
            session.setdefault("created_topics", [])
            if topic not in session["created_topics"]:
                session["created_topics"].append(topic)
    quote = "" if hidden else user_text[:800]
    if not hidden:
        for note in turn.get("notes") or []:
            session["notes"].append({
                "topic": topic or "General discussion",
                "text": note, "quote": quote, "session": session["id"],
            })

    if turn_mode == "final_question":
        session["phase"] = "final_answer"
    elif turn_mode == "final_answer":
        session["phase"] = "confirm_end"
    elif turn.get("topic_status") in ("thin", "covered") and topic in profile["topics"]:
        if profile["topics"][topic] != "covered":
            profile["topics"][topic] = turn["topic_status"]
    switch_to = turn.get("switch_to")
    if turn_mode == "interview" and isinstance(switch_to, str) and switch_to.strip():
        switched_topic = canonical_topic(profile, switch_to)
        if switched_topic is not None:
            session["current_topic"] = switched_topic
    if session.get("current_topic"):
        current_topic = session["current_topic"]
        if current_topic not in profile["topics"]:
            profile["topics"][current_topic] = "untouched"
            session.setdefault("created_topics", [])
            if current_topic not in session["created_topics"]:
                session["created_topics"].append(current_topic)
        session["initial_topic"] = session.get("initial_topic") or current_topic
    profile["current_topic"] = session.get("current_topic")
    save_profile()
    persist_session()


def end_session():
    session, profile = st.session_state.session, st.session_state.profile
    master = all_notes(profile["name"])
    saved_count = session.get("notes_saved_count", 0)
    if saved_count < len(session["notes"]):
        master += [
            {**note, "review": "pending"}
            for note in session["notes"][saved_count:]
        ]
        save_json(rdir(profile["name"]) / "notes.json", master)
        session["notes_saved_count"] = len(session["notes"])
        persist_session()

    notes_text = "\n".join(f"[{note['topic']}] {note['text']}" for note in master) or "(none)"
    raw = call_model(
        "You are a careful analyst. Output only JSON.",
        [{"role": "user", "content": COVERAGE_PROMPT.format(
            name=profile["name"], topics=list(profile["topics"]), notes=notes_text,
        )}],
        max_tokens=1500,
    )
    result = parse_coverage_strict(raw)
    for topic, status in (result.get("statuses") or {}).items():
        canonical = canonical_topic(profile, topic)
        if canonical and canonical in profile["topics"] and status in STATUS_ICON:
            profile["topics"][canonical] = status
    profile["last_gaps"] = result.get("gaps", [])
    save_profile()
    ended_at = time.time()
    session["active_seconds"] = session_elapsed_seconds(session, now=ended_at)
    session["active_started_at"] = None
    session["ended"] = ended_at
    persist_session()
    st.session_state.session = None


def publish(profile, mission_id, include_pending):
    """Publish validated notes via the single Markdown writer.

    Refuses to publish on any validation error (ValueError from
    validate_notes, surfaced in the UI). Scrub counts across all published
    notes are recorded in profile["publish"]["scrub_counts"].
    """
    allowed = {"confirmed"} | ({"pending"} if include_pending else set())
    raw_notes = [note for note in all_notes(profile["name"]) if note.get("review") in allowed]
    usable = validate_notes(raw_notes)
    grouped = group_notes_by_topic(usable)

    # Scrub counts for the publish record (render_* also scrubs the text).
    scrub_counts: dict = {}
    for note in usable:
        for field in ("text", "quote", "situation", "task", "action", "result",
                      "tried_first", "signal_for_junior", "who_else"):
            merge_scrub_counts(scrub_counts, scrub_text_with_counts(getattr(note, field, "") or "")[1])
    for gap in profile.get("last_gaps") or []:
        merge_scrub_counts(scrub_counts, scrub_text_with_counts(gap)[1])

    folder_name = f"Retiree - {profile['name']}"
    folder_id = ensure_folder(
        mission_id, folder_name, f"Knowledge-capture interviews with {profile['name']}")
    existing = {file["name"]: file for file in list_files(folder_id)}
    files = [("00-overview.md", render_overview_file(profile, profile.get("topics", {})))]
    files += [
        (f"{normalize_topic_key(group['label'])}.md",
         render_topic_file(profile, group["label"], group["notes"]))
        for group in grouped.values()
    ]
    results = []
    for filename, content in files:
        _, action, warnings, indexed = upsert_markdown(
            folder_id, existing, filename, content)
        results.append({
            "file": filename,
            "action": action,
            "indexed": indexed,
            "warnings": warnings,
            "kb": round(len(content.encode()) / 1024, 1),
        })
    profile["publish"] = {
        "mission_id": mission_id,
        "folder_id": folder_id,
        "published": datetime.now().isoformat(timespec="seconds"),
        "scrub_counts": scrub_counts,
    }
    if all(result["indexed"] and not result["warnings"] for result in results):
        profile["publish"]["note_signatures"] = [
            note_publication_signature(note.model_dump()) for note in usable
        ]
        profile["publish"]["published_topics"] = sorted(grouped)
    save_profile()
    return results


def dictation_input(
    label,
    placeholder,
    key,
    messages=None,
    person_name="",
    input_enabled=True,
    conversation_title="Conversation",
    conversation_caption="Your knowledge, captured as it unfolds",
    submit_status="Sending your answer...",
    feedback_enabled=False,
    assistant_name="Legacy Keeper",
    assistant_avatar=False,
    empty_message="",
    render_markdown=False,
    topics=None,
    compact_input=False,
    status_sayings=None,
    feedback_reasons=None,
):
    return DICTATION_INPUT(
        label=label,
        placeholder=placeholder,
        messages=messages or [],
        person_name=person_name,
        input_enabled=input_enabled,
        conversation_title=conversation_title,
        conversation_caption=conversation_caption,
        submit_status=submit_status,
        feedback_enabled=feedback_enabled,
        assistant_name=assistant_name,
        assistant_avatar=assistant_avatar,
        empty_message=empty_message,
        markdown_enabled=render_markdown,
        topics=topics,
        compact_input=compact_input,
        status_sayings=status_sayings or [],
        feedback_reasons=feedback_reasons or [],
        key=key,
        default=None,
    )
