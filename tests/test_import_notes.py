"""Import notes tests. No network, no Streamlit UI, no MatchaOS.

Run from the repo root:  python -m pytest tests/test_import_notes.py -q

The .docx tests build their file in-test with python-docx and the .pdf
tests build theirs in-test with reportlab and pypdf, so no binary
fixture is committed.
"""
import io

import pytest
from docx import Document
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

import import_notes
import legacy_keeper_common as lkc


def _docx_bytes(build):
    document = Document()
    build(document)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(lkc, "DATA_DIR", tmp_path)
    monkeypatch.setattr(import_notes, "DATA_DIR", tmp_path)


# ---------------------------------------------------------------- extraction
def test_extract_txt_round_trips():
    text = "# Denials\n\nAlways check the payer portal first.\n"
    assert import_notes.extract_text_from_upload("notes.txt", text.encode()) == text


def test_extract_md_round_trips():
    text = "## Appeals\n\nFile within 30 days.\n"
    assert import_notes.extract_text_from_upload("notes.md", text.encode()) == text


def test_extract_txt_accepts_latin1_bytes():
    text = "Café notes - check the portal.\n\nSecond block of text here too."
    out = import_notes.extract_text_from_upload("notes.txt", text.encode("latin-1"))
    assert "Caf" in out


def test_extract_docx_reads_headings_paragraphs_and_tables():
    def build(doc):
        doc.add_heading("Denials", level=1)
        doc.add_paragraph("Always check the payer portal first.")
        doc.add_heading("Appeals", level=2)
        doc.add_paragraph("File within 30 days of the denial.")
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "Payer"
        table.rows[0].cells[1].text = "Portal"

    text = import_notes.extract_text_from_upload("notes.docx", _docx_bytes(build))
    assert "# Denials" in text
    assert "Always check the payer portal first." in text
    assert "## Appeals" in text
    assert "Payer | Portal" in text


def test_extract_docx_rejects_legacy_doc():
    with pytest.raises(ValueError, match="Save As.*\\.docx"):
        import_notes.extract_text_from_upload("notes.doc", b"not a real doc")


def test_extract_rejects_other_extensions():
    for filename in ("notes.rtf", "notes.xls", "notes.png", "notes"):
        with pytest.raises(ValueError, match="Unsupported file type"):
            import_notes.extract_text_from_upload(filename, b"some text here")


def test_extract_rejects_empty_file():
    with pytest.raises(ValueError, match="empty"):
        import_notes.extract_text_from_upload("notes.txt", b"")


def test_extract_rejects_file_with_no_readable_text():
    with pytest.raises(ValueError, match="no readable text"):
        import_notes.extract_text_from_upload("notes.txt", b"   \n\n  ")


# ---------------------------------------------------------------------- pdf
def _pdf_bytes(pages):
    """Build a PDF in-test with reportlab; pages is a list of line lists."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for lines in pages:
        y = 750
        for line in lines:
            c.drawString(72, y, line)
            y -= 18
        c.showPage()
    c.save()
    return buf.getvalue()


def _encrypt_pdf(pdf_bytes, user_password, owner_password=None):
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(user_password=user_password, owner_password=owner_password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_extract_pdf_reads_text_across_pages_and_splits_topics():
    data = _pdf_bytes([
        ["# Denials", "", "Always check the payer portal first."],
        ["# Appeals", "", "File within 30 days of the denial letter."],
    ])
    text = import_notes.extract_text_from_upload("notes.pdf", data)
    assert "Always check the payer portal first." in text
    assert "File within 30 days of the denial letter." in text
    notes = import_notes.split_into_notes(text)
    assert [(n["topic"], n["text"]) for n in notes] == [
        ("Denials", "Always check the payer portal first."),
        ("Appeals", "File within 30 days of the denial letter."),
    ]


def test_extract_pdf_rejects_password_protected_pdf():
    data = _encrypt_pdf(
        _pdf_bytes([["# Denials", "", "Always check the payer portal first."]]),
        user_password="secret",
    )
    with pytest.raises(ValueError, match="password-protected"):
        import_notes.extract_text_from_upload("notes.pdf", data)


def test_extract_pdf_opens_with_empty_password():
    data = _encrypt_pdf(
        _pdf_bytes([["# Denials", "", "Always check the payer portal first."]]),
        user_password="", owner_password="owner-secret",
    )
    text = import_notes.extract_text_from_upload("notes.pdf", data)
    assert "Always check the payer portal first." in text


def test_extract_pdf_rejects_pdf_with_no_text():
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    buf = io.BytesIO()
    writer.write(buf)
    with pytest.raises(ValueError, match="no extractable text"):
        import_notes.extract_text_from_upload("notes.pdf", buf.getvalue())


def test_extract_pdf_rejects_corrupt_file():
    with pytest.raises(ValueError, match="Could not read this PDF"):
        import_notes.extract_text_from_upload(
            "notes.pdf", b"this is not a pdf at all"
        )


# ------------------------------------------------------------------- splitting
def test_split_assigns_topic_from_nearest_heading():
    text = (
        "# Denials\n\nAlways check the payer portal first.\n\n"
        "## Appeals\n\nFile within 30 days of the denial letter.\n"
    )
    notes = import_notes.split_into_notes(text)
    assert [(n["topic"], n["text"]) for n in notes] == [
        ("Denials", "Always check the payer portal first."),
        ("Appeals", "File within 30 days of the denial letter."),
    ]


def test_split_defaults_to_imported_without_heading():
    notes = import_notes.split_into_notes(
        "First block of useful knowledge here.\n\nSecond block here as well."
    )
    assert [n["topic"] for n in notes] == ["Imported", "Imported"]


def test_split_drops_tiny_fragments():
    notes = import_notes.split_into_notes(
        "# Denials\n\nAlways check the payer portal first.\n\nThanks.\n\n"
        "See Jane.\n"
    )
    assert len(notes) == 1
    assert notes[0]["topic"] == "Denials"


def test_split_keeps_multi_paragraph_blocks_together():
    notes = import_notes.split_into_notes(
        "# Handover\n\nFirst sentence here.\nSecond sentence follows here.\n"
    )
    assert notes[0]["text"] == "First sentence here. Second sentence follows here."


# --------------------------------------------------------------------- import
def test_import_saves_pending_scrubbed_notes(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    notes = import_notes.split_into_notes(
        "# Denials\n\nCall me at 412-555-0134 about the denial.\n\n"
        "Email jane@example.com for the portal login.\n"
    )
    summary = import_notes.import_notes(
        "Jane Doe", notes, source_filename="notes.txt"
    )
    assert summary["imported"] == 2
    assert summary["total"] == 2
    assert summary["profile"] == "Jane Doe"

    stored = lkc.load_json(tmp_path / "jane-doe" / "notes.json", None)
    assert stored is not None and len(stored) == 2
    assert all(n["review"] == "pending" for n in stored)
    assert all(n["session"] == "import" for n in stored)
    assert all("412-555-0134" not in n["text"] for n in stored)
    assert all("jane@example.com" not in n["text"] for n in stored)
    assert any("[REDACTED PHONE]" in n["text"] for n in stored)
    assert any("[REDACTED EMAIL]" in n["text"] for n in stored)
    # Round-trip: the stored rows validate with the existing Note model.
    lkc.validate_notes(stored)


def test_import_appends_without_overwriting(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    first = [{"topic": "Denials", "text": "First imported note here today."}]
    import_notes.import_notes("Jane Doe", first, source_filename="a.txt")
    second = [{"topic": "Appeals", "text": "Second imported note here today."}]
    summary = import_notes.import_notes("Jane Doe", second, source_filename="b.txt")
    assert summary["imported"] == 1
    assert summary["total"] == 2
    stored = lkc.load_json(tmp_path / "jane-doe" / "notes.json", [])
    assert [n["text"] for n in stored] == [
        "First imported note here today.",
        "Second imported note here today.",
    ]


def test_import_creates_new_profile_and_topics(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    import_notes.import_notes(
        "Jane Doe",
        [{"topic": "Denials", "text": "Check the payer portal first thing."}],
        role="Billing lead",
    )
    profile = lkc.load_json(tmp_path / "jane-doe" / "profile.json", None)
    assert profile["name"] == "Jane Doe"
    assert profile["role"] == "Billing lead"
    assert profile["topics"] == {"Denials": "untouched"}


def test_import_writes_import_log_with_source_filename(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    import_notes.import_notes(
        "Jane Doe",
        [{"topic": "Denials", "text": "Check the payer portal first thing."}],
        source_filename="desk-notes.docx",
    )
    log = (tmp_path / "jane-doe" / "imports.jsonl").read_text(encoding="utf-8")
    assert "desk-notes.docx" in log
    assert '"notes_imported": 1' in log


def test_import_rejects_invalid_note_text(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="Invalid notes"):
        import_notes.import_notes(
            "Jane Doe", [{"topic": "Denials", "text": "   "}]
        )
    assert not (tmp_path / "jane-doe" / "notes.json").exists()


def test_import_requires_profile_name(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="profile name"):
        import_notes.import_notes(
            "  ", [{"topic": "Denials", "text": "Some useful text here."}]
        )


def test_import_rejects_empty_note_list(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="Nothing to import"):
        import_notes.import_notes("Jane Doe", [])


# ---------------------------------------------------------------- document title
def _pdf_with_title(pages, title):
    reader = PdfReader(io.BytesIO(_pdf_bytes(pages)))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_metadata({"/Title": title})
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_title_docx_prefers_core_properties_title():
    def build(doc):
        doc.core_properties.title = "Payer Denials Playbook"
        doc.add_heading("Appeals", level=1)
        doc.add_paragraph("Always check the payer portal first thing.")

    data = _docx_bytes(build)
    text = import_notes.extract_text_from_upload("notes.docx", data)
    assert (
        import_notes.extract_document_title("notes.docx", data, text)
        == "Payer Denials Playbook"
    )


def test_title_docx_falls_back_to_first_heading():
    def build(doc):
        doc.add_heading("Denials Handbook", level=1)
        doc.add_paragraph("Always check the payer portal first thing.")

    data = _docx_bytes(build)
    text = import_notes.extract_text_from_upload("notes.docx", data)
    assert (
        import_notes.extract_document_title("notes.docx", data, text)
        == "Denials Handbook"
    )


def test_title_docx_falls_back_to_header():
    def build(doc):
        doc.sections[0].header.paragraphs[0].text = "Legacy Keeper Notes"
        doc.add_paragraph("Always check the payer portal first thing.")

    data = _docx_bytes(build)
    text = import_notes.extract_text_from_upload("notes.docx", data)
    assert (
        import_notes.extract_document_title("notes.docx", data, text)
        == "Legacy Keeper Notes"
    )


def test_title_docx_falls_back_to_footer_when_no_header():
    def build(doc):
        doc.sections[0].footer.paragraphs[0].text = "Confidential — Team Notes"
        doc.add_paragraph("Always check the payer portal first thing.")

    data = _docx_bytes(build)
    text = import_notes.extract_text_from_upload("notes.docx", data)
    assert (
        import_notes.extract_document_title("notes.docx", data, text)
        == "Confidential — Team Notes"
    )


def test_title_docx_falls_back_to_first_body_line():
    def build(doc):
        doc.add_paragraph("These are my notes about denials and appeals.")

    data = _docx_bytes(build)
    text = import_notes.extract_text_from_upload("notes.docx", data)
    assert (
        import_notes.extract_document_title("notes.docx", data, text)
        == "These are my notes about denials and appeals."
    )


def test_title_pdf_prefers_metadata_title():
    data = _pdf_with_title(
        [["Denials overview", "", "Always check the payer portal first."]],
        "2026 Payer Guide",
    )
    text = import_notes.extract_text_from_upload("guide.pdf", data)
    assert (
        import_notes.extract_document_title("guide.pdf", data, text)
        == "2026 Payer Guide"
    )


def test_title_pdf_falls_back_to_first_line_of_page_one():
    data = _pdf_bytes([
        ["Denials overview", "", "Always check the payer portal first."],
        ["Appeals", "", "File within thirty days of the letter."],
    ])
    text = import_notes.extract_text_from_upload("guide.pdf", data)
    assert (
        import_notes.extract_document_title("guide.pdf", data, text)
        == "Denials overview"
    )


def test_title_txt_prefers_first_heading():
    text = "# Denials Handbook\n\nAlways check the payer portal first."
    assert (
        import_notes.extract_document_title("notes.txt", b"", text)
        == "Denials Handbook"
    )


def test_title_txt_falls_back_to_first_line():
    text = "Notes about denials and appeals.\n\nAlways check the portal."
    assert (
        import_notes.extract_document_title("notes.txt", b"", text)
        == "Notes about denials and appeals."
    )


def test_title_returns_empty_when_nothing_found():
    assert import_notes.extract_document_title("notes.txt", b"", "") == ""
    assert (
        import_notes.extract_document_title("notes.txt", b"", "   \n\n  ") == ""
    )


def test_split_uses_document_title_for_headingless_notes():
    text = (
        "Always check the payer portal first thing in the morning.\n"
        "\n"
        "# Appeals\n"
        "\n"
        "File within thirty days of the denial letter arriving."
    )
    notes = import_notes.split_into_notes(text, default_topic="Denials Handbook")
    assert notes[0]["topic"] == "Denials Handbook"
    assert notes[1]["topic"] == "Appeals"


def test_split_blank_default_topic_falls_back_to_imported():
    text = "Always check the payer portal first thing in the morning."
    notes = import_notes.split_into_notes(text, default_topic="  ")
    assert notes[0]["topic"] == "Imported"


def test_title_untitled_metadata_is_treated_as_no_title():
    data = _pdf_with_title(
        [["Denials overview", "", "Always check the payer portal first."]],
        "Untitled",
    )
    text = import_notes.extract_text_from_upload("guide.pdf", data)
    assert (
        import_notes.extract_document_title("guide.pdf", data, text)
        == "Denials overview"
    )
