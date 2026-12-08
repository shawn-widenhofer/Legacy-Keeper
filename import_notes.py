"""Import someone's typed notes straight into Legacy Keeper — no interview.

A user uploads a .txt, .md, .docx or .pdf file (for example notes someone
left on their desk). The text is extracted, split into notes by
heading/topic, run through the same PHI scrub tripwire as interview
notes, and saved as ``review="pending"`` notes in the profile's
``notes.json``. Nothing is published by importing: the existing human
review gate (Review notes > Publish to Matcha) still applies, exactly
as for interview notes.

No model calls and no Matcha calls happen during import.

Legacy binary .doc is NOT supported by python-docx, so it is rejected
with a message telling the user to open it in Word and Save As .docx.

PDFs are read with pypdf. A password-protected PDF is rejected unless
it opens with an empty password, and a PDF with no text layer (a scan
or photo of a page) is rejected — OCR is not supported.
"""
import io
import json
import re
from datetime import datetime
from pathlib import Path

import streamlit as st

from legacy_keeper_common import (
    DATA_DIR,
    format_scrub_counts,
    load_json,
    merge_scrub_counts,
    save_json,
    scrub_text_with_counts,
    slug,
    validate_notes,
)

SUPPORTED_EXTENSIONS = (".txt", ".md", ".docx", ".pdf")
MIN_BLOCK_WORDS = 4
DEFAULT_TOPIC = "Imported"
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_WORD_RE = re.compile(r"\S+")


def _extension(filename: str) -> str:
    return Path(str(filename or "")).suffix.lower()


def _extract_txt(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_docx(data: bytes) -> str:
    # Imported lazily: the pure text paths work even if python-docx is absent.
    from docx import Document

    document = Document(io.BytesIO(data))
    lines = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = paragraph.style.name if paragraph.style is not None else ""
        if style.startswith("Heading"):
            level = "".join(ch for ch in style if ch.isdigit()) or "1"
            lines.append(f"{'#' * int(level)} {text}")
        else:
            lines.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    return "\n\n".join(lines)


def _extract_pdf(data: bytes) -> str:
    # Imported lazily: the pure text paths work even if pypdf is absent.
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ValueError(
            "Could not read this PDF — the file may be corrupt. Check it "
            "opens in a PDF reader and try again."
        ) from exc
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception:
            unlocked = 0
        if not unlocked:
            raise ValueError(
                "This PDF is password-protected. Remove the password (or "
                "unlock it) and save an unprotected copy, then import that."
            )
    pages = []
    try:
        for page in reader.pages:
            text = page.extract_text() or ""
            if text.strip():
                pages.append(text.strip())
    except Exception as exc:
        raise ValueError(
            "Could not read this PDF — the file may be corrupt. Check it "
            "opens in a PDF reader and try again."
        ) from exc
    if not pages:
        raise ValueError(
            "This PDF has no extractable text — it looks like a scan or a "
            "photo of pages. OCR is not supported yet, so import a PDF "
            "with a text layer instead, or a .txt or .docx export."
        )
    return "\n\n".join(pages)


def extract_text_from_upload(filename: str, data: bytes) -> str:
    """Extract plain text from an uploaded .txt, .md, .docx or .pdf file.

    Raises ValueError with a user-facing message for unsupported files
    (including legacy binary .doc), for password-protected PDFs, for
    PDFs with no text layer, and for files with no readable text.
    """
    ext = _extension(filename)
    if ext == ".doc":
        raise ValueError(
            "Legacy .doc files are not supported. Open the file in Word "
            "and use Save As to save it as .docx, then import the .docx."
        )
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{ext or '(none)'}'. Import .txt, .md, "
            ".docx or .pdf files."
        )
    if not data:
        raise ValueError(f"'{filename}' is empty — nothing to import.")
    if ext == ".pdf":
        text = _extract_pdf(data)
    elif ext == ".docx":
        text = _extract_docx(data)
    else:
        text = _extract_txt(data)
    if not text.strip():
        raise ValueError(f"'{filename}' has no readable text — nothing to import.")
    return text


def _first_non_empty_line(text: str) -> str:
    for line in (text or "").splitlines():
        cleaned = line.strip().lstrip("#").strip()
        if cleaned:
            return cleaned
    return ""


def extract_document_title(filename: str, data: bytes, text: str) -> str:
    """Best-effort document title, used as the subject (topic) of notes
    that have no heading of their own. Checked in this order:

    - .docx: core-properties title; else first Heading paragraph; else
      first header paragraph of any section; else first footer paragraph;
      else first non-empty body line.
    - .pdf: reader metadata title; else first non-empty line of page 1.
      (No repeated-line header/footer heuristics for PDF.)
    - .txt/.md: first Markdown heading; else first non-empty line.

    Returns "" when nothing is found; the caller falls back to "Imported".
    A placeholder title of "untitled" (what some tools write by default)
    is treated as no title.
    """
    ext = _extension(filename)
    if ext == ".docx":
        document = None
        try:
            from docx import Document

            document = Document(io.BytesIO(data or b""))
        except Exception:
            document = None
        if document is not None:
            title = (document.core_properties.title or "").strip()
            if title and title.casefold() != "untitled":
                return title
            for paragraph in document.paragraphs:
                style = (
                    paragraph.style.name
                    if paragraph.style is not None else ""
                )
                if style.startswith("Heading") and paragraph.text.strip():
                    return paragraph.text.strip()
            for section in document.sections:
                for paragraph in section.header.paragraphs:
                    if paragraph.text.strip():
                        return paragraph.text.strip()
            for section in document.sections:
                for paragraph in section.footer.paragraphs:
                    if paragraph.text.strip():
                        return paragraph.text.strip()
        return _first_non_empty_line(text)
    if ext == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data or b""))
            metadata = reader.metadata
            title = (metadata.title or "").strip() if metadata else ""
            if title and title.casefold() != "untitled":
                return title
            if reader.pages:
                return _first_non_empty_line(
                    reader.pages[0].extract_text() or ""
                )
        except Exception:
            pass
        return _first_non_empty_line(text)
    for line in (text or "").splitlines():
        heading = _HEADING_RE.match(line.strip())
        if heading and heading.group(2).strip():
            return heading.group(2).strip()
    return _first_non_empty_line(text)


def split_into_notes(text: str, default_topic: str = DEFAULT_TOPIC) -> list[dict]:
    """Split text into notes by Markdown heading and blank-line block.

    Each block becomes one note. The topic is the nearest preceding
    Markdown heading, or ``default_topic`` (the document title when
    one was found, else "Imported") when there is none. Heading lines
    themselves are not note content. Fragments under MIN_BLOCK_WORDS
    words (stray lines such as a lone sign-off) are dropped.
    """
    default_topic = (default_topic or "").strip() or DEFAULT_TOPIC
    notes: list[dict] = []
    topic = default_topic
    block: list[str] = []

    def flush():
        nonlocal block
        joined = " ".join(line.strip() for line in block if line.strip())
        if len(_WORD_RE.findall(joined)) >= MIN_BLOCK_WORDS:
            notes.append({"topic": topic, "text": joined})
        block = []

    for line in (text or "").splitlines():
        heading = _HEADING_RE.match(line.strip())
        if heading:
            flush()
            topic = heading.group(2).strip() or default_topic
            continue
        if not line.strip():
            flush()
            continue
        block.append(line)
    flush()
    return notes


def _load_profile(profile_name: str) -> dict | None:
    profile = load_json(DATA_DIR / slug(profile_name) / "profile.json", None)
    return profile if isinstance(profile, dict) else None


def _write_import_log(profile_dir: Path, entry: dict) -> None:
    """Append one import record. Kept separate from notes.json because the
    Note model drops fields it does not define, so source file and import
    time would be silently lost if stored on the notes themselves."""
    log_path = profile_dir / "imports.jsonl"
    try:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def import_notes(
    profile_name: str,
    notes: list[dict],
    source_filename: str = "",
    role: str = "",
) -> dict:
    """Validate, scrub and save imported notes for a profile.

    ``notes`` is a list of {"topic": ..., "text": ...} dicts, as returned
    by split_into_notes() (topics may have been edited in the UI first).
    Every note is validated with the existing Note model, scrubbed with
    the PHI tripwire BEFORE storage, and saved with review="pending" so
    the existing human review gate applies. Notes are appended to any
    notes already stored for the profile; nothing already saved is
    overwritten. A new profile is created when the name is unknown.

    Returns a summary dict: profile, imported count, total note count,
    topics, and scrub counts.
    """
    name = (profile_name or "").strip()
    if not name:
        raise ValueError("Enter a profile name before importing.")
    if not notes:
        raise ValueError("Nothing to import — no notes were detected.")

    raw = []
    for note in notes:
        if not isinstance(note, dict):
            raise ValueError("Invalid notes, refusing to import: note is not an object.")
        raw.append({
            "topic": (note.get("topic") or "").strip() or DEFAULT_TOPIC,
            "text": (note.get("text") or "").strip(),
        })
    validated = validate_notes(raw)

    profile_dir = DATA_DIR / slug(name)
    profile = _load_profile(name)
    if profile is None:
        profile = {
            "name": name,
            "role": (role or "").strip(),
            "product": "",
            "months": 0,
            "minutes": 10,
            "topics": {},
            "current_topic": None,
            "last_gaps": [],
            "publish": None,
        }
    if not isinstance(profile.get("topics"), dict):
        profile["topics"] = {}
    for note in validated:
        if note.topic not in profile["topics"]:
            profile["topics"][note.topic] = "untouched"

    existing = load_json(profile_dir / "notes.json", [])
    if not isinstance(existing, list):
        existing = []
    scrub_counts: dict = {}
    stored = []
    for note in validated:
        cleaned, counts = scrub_text_with_counts(note.text)
        merge_scrub_counts(scrub_counts, counts)
        stored.append({
            "topic": note.topic,
            "text": cleaned,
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
        })
    # Validate the exact rows about to be stored, scrubbed text included.
    validate_notes(stored)
    save_json(profile_dir / "notes.json", existing + stored)
    save_json(profile_dir / "profile.json", profile)
    _write_import_log(profile_dir, {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "source_filename": source_filename or "",
        "notes_imported": len(stored),
        "note_topics": sorted({note["topic"] for note in stored}),
        "scrub_counts": scrub_counts,
    })
    return {
        "profile": name,
        "imported": len(stored),
        "total": len(existing) + len(stored),
        "topics": sorted({note["topic"] for note in stored}),
        "scrub_counts": scrub_counts,
    }


def _existing_profile_names() -> list[str]:
    if not DATA_DIR.exists():
        return []
    return sorted(
        path.name for path in DATA_DIR.glob("*") if path.is_dir()
    )


def render():
    """Streamlit page: upload a file, preview the detected notes, import."""
    with st.sidebar:
        if st.button("← Main menu", key="import-main-menu"):
            st.session_state.app_area = "home"
            st.rerun()

    st.title("Import notes")
    st.caption(
        "Import someone's typed notes directly — no interview. Upload a "
        ".txt, .md, .docx or .pdf file; the notes are scrubbed for obvious "
        "identifiers, saved as pending, and wait for the usual human "
        "review before anything is published."
    )
    st.caption(
        "Legacy .doc files are not supported — open one in Word and Save "
        "As .docx first. Password-protected PDFs need unlocking first, "
        "and scanned PDFs with no text layer cannot be read yet (no OCR). "
        "The PHI scrub is a tripwire, not a guarantee: check the imported "
        "notes in Review notes before publishing."
    )

    uploaded = st.file_uploader(
        "Notes file",
        type=["txt", "md", "docx", "pdf"],
        key="import-file",
    )
    existing_names = _existing_profile_names()
    target = st.radio(
        "Whose notes are these?",
        ["Existing profile", "New profile"],
        key="import-target",
    )
    profile_name = ""
    role = ""
    if target == "Existing profile":
        if not existing_names:
            st.info("No profiles exist yet — create a new profile below.")
            target = "New profile"
        else:
            pick = st.selectbox(
                "Profile",
                existing_names,
                key="import-profile-pick",
            )
            profile = _load_profile(pick)
            profile_name = (profile or {}).get("name") or pick
    if target == "New profile":
        profile_name = st.text_input(
            "Name", key="import-new-name",
            help="The person whose knowledge these notes hold.",
        )
        role = st.text_input("Role", key="import-new-role")

    if uploaded is None:
        st.info("Choose a .txt, .md, .docx or .pdf file to see a preview.")
        return

    try:
        text = extract_text_from_upload(uploaded.name, uploaded.getvalue())
    except ValueError as exc:
        st.error(str(exc))
        return
    document_title = extract_document_title(
        uploaded.name, uploaded.getvalue(), text
    )
    subject = st.text_input(
        "Document subject",
        value=document_title,
        key="import-subject",
        help=(
            "Read from the document title, header or footer when one "
            "could be found. Used as the topic for notes with no heading "
            "of their own — edit it here, or leave it blank to use "
            "'Imported'."
        ),
    )
    default_topic = (subject or "").strip() or DEFAULT_TOPIC
    detected = split_into_notes(text, default_topic=default_topic)
    if not detected:
        st.error(
            "No notes were detected in this file. Add headings or blank "
            "lines between sections, or write at least a few sentences "
            "per note."
        )
        return

    with st.expander("Extracted text preview", expanded=False):
        st.text(text[:4000])

    st.subheader(f"{len(detected)} notes detected — check the topics")
    edited = st.data_editor(
        [{"Topic": note["topic"], "Text": note["text"]} for note in detected],
        column_config={
            "Topic": st.column_config.TextColumn("Topic", help="Edit the topic for this note."),
            "Text": st.column_config.TextColumn("Text", disabled=True),
        },
        hide_index=True,
        use_container_width=True,
        key="import-notes-editor",
    )
    rows = edited.to_dict("records") if hasattr(edited, "to_dict") else None
    if not rows:
        rows = [{"Topic": note["topic"], "Text": note["text"]} for note in detected]
    preview_notes = [
        {"topic": (row.get("Topic") or "").strip() or DEFAULT_TOPIC,
         "text": row.get("Text") or ""}
        for row in rows
    ]

    if st.button("Import notes", type="primary", key="import-run"):
        if not (profile_name or "").strip():
            st.error("Enter a profile name before importing.")
            return
        try:
            summary = import_notes(
                profile_name, preview_notes,
                source_filename=uploaded.name, role=role,
            )
        except ValueError as exc:
            st.error(f"Could not import: {exc}")
            return
        st.success(
            f"Imported {summary['imported']} notes for {summary['profile']} "
            f"({summary['total']} notes in total). Topics: "
            f"{', '.join(summary['topics'])}. "
            f"Scrubbed identifiers: {format_scrub_counts(summary['scrub_counts'])}. "
            "Notes are pending — review them in Capture > Review notes "
            "before publishing."
        )
        st.rerun()
