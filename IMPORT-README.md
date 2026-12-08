# Legacy Keeper — Import notes

Updated Dec 8, 2026: PDF support added (pypdf), review-save bug fixed,
and document title used as the import subject. The Import notes feature
is included in this repository; this guide describes setup and usage.

## What it does

"Import notes" lets you upload someone's typed notes as a `.txt`, `.md`,
`.docx` or `.pdf` file — for example notes left on a desk — with no
interview. It pulls the text out, splits it into notes by heading and
blank line, runs the same PHI scrub as interview notes, and saves the
notes as **pending** for the usual human review. Nothing is published by
importing: review them in Capture > Review notes, then publish to
Matcha exactly as you would interview notes.

## Implementation

The feature is implemented in `import_notes.py`, surfaced from
`interviewer_matcha.py`, and uses the existing note storage and review
workflow. Its import behavior and the review-save regression fix are
covered by `tests/test_import_notes.py` and `tests/test_review_merge.py`.

## Setup and tests

1. Install the import dependencies:
   `python -m pip install python-docx==1.2.0 pypdf==7.3.1`
   (or `python -m pip install -r requirements.txt` to reinstall
   everything pinned.)
2. Run the app as usual (`run_legacy_keeper.ps1` or
   `python -m streamlit run interviewer_matcha.py`). On the home
   page there is now a third button, **Import notes**, next to
   Capture Knowledge and Find Answers.
3. Run the tests: `python -m pytest tests/ -q` — expect 107 tests to
   pass (62 original, 37 import tests, 8 review-merge regression
   tests).

## How to use it

1. Home page > **Import notes**.
2. Choose the file (.txt, .md, .docx or .pdf).
3. Pick an existing profile, or create a new one (name + role).
4. Check the **Document subject** — taken from the file's title,
   first heading, or Word header/footer (see below). You can edit
   it; it becomes the topic for notes that have no heading of their
   own.
5. Check the preview: the detected notes are listed with their
   topic. **Edit any topic** in the table before importing.
6. Click **Import notes**. The notes are saved as pending, with a
   note saying how many identifiers the scrub removed.
7. Go to Capture > Review notes, confirm or reject each note, then
   publish as usual.

## What happens under the hood

- **Extraction:** `.txt`/`.md` are read as text (UTF-8, falling back
  to Latin-1). `.docx` is read with python-docx: Word headings become
  Markdown headings, paragraphs and tables become text. `.pdf` is
  read with pypdf, page by page (pages are joined with blank lines
  so the splitter works the same way). A PDF that needs a password
  is rejected unless it opens with an empty password; a PDF with no
  text on any page is rejected as a likely scan (see Limitations).
- **Document subject (title):** the import reads the document's
  title to use as the subject for notes without a heading. Checked
  in this order — `.docx`: the file's title property, then the first
  Heading paragraph, then the first header paragraph, then the first
  footer paragraph, then the first non-empty line; `.pdf`: the
  title in the file's metadata, then the first line of page 1;
  `.txt`/`.md`: the first Markdown heading, then the first
  non-empty line. A placeholder title of "untitled" is ignored.
  If nothing is found the subject is "Imported". You can edit the
  subject in the preview before importing.
- **Splitting:** text is split on Markdown headings and blank lines.
  Each block is one note; its topic is the nearest heading above it,
  or the document subject if there is no heading. Fragments under 4
  words (a lone "Thanks.") are dropped.
- **Scrub:** every note's text is run through the existing PHI
  tripwire (`scrub_text`) *before* it is saved. This is the same
  tripwire as interviews: it catches SSNs, phone numbers, emails,
  MRN-style numbers and full dates, but it cannot reliably catch a
  patient name written out in plain words. Check the notes in Review
  before publishing.
- **Storage:** notes are appended to `interview_data/<slug>/notes.json`
  with `review="pending"` and `session="import"`, validated with the
  existing Note model. Existing notes are never overwritten. New
  topics are added to the profile as "untouched", the same as when
  an interview first mentions a topic.
- **Import log:** because the Note model drops fields it does not
  define, the source filename and import time are *not* stored on
  the notes themselves. They are written to
  `interview_data/<slug>/imports.jsonl` (one line per import: file
  name, time, notes imported, scrub counts).
- **No model calls, no Matcha calls** during import.

## Dec 8 fix: "Could not save review" after importing

Reviewing a profile failed with `Invalid notes, refusing to publish`
on every note once imported notes sat next to interview notes.
Cause: interview notes only store a few fields (topic, text, quote,
session, review), while imported notes carry the full set (STAR
fields, unverified). The review table is built from the union of
those fields, so interview-note rows came back with empty values in
the extra columns, and the save step wrote those empties into the
notes — which the app's own checker then rejected. The fix is in
`legacy_keeper_common.py` (`merge_review_edits`): an empty editor
value now never reaches a stored note — the original value is kept
for review/text/quote, and an empty value never creates a new field.
Real edits still save normally. No data was lost: the checker
refused the save before anything was written, so `notes.json` on
disk was never changed. Covered by `tests/test_review_merge.py`,
which fails on the old code and passes on the new code.

## Limitations

- **Legacy binary `.doc` is not supported.** python-docx cannot read
  it. The app rejects `.doc` with a message telling the user to open
  it in Word and Save As `.docx` first. The same goes for any other
  extension — only `.txt`, `.md`, `.docx` and `.pdf` are accepted.
- **Scanned PDFs do not work (no OCR).** A PDF whose pages are
  images — a scan, or a photo of a page — has no text layer, so
  there is nothing to extract. The app rejects it with a message
  saying so. Use a PDF with a text layer, or a `.txt`/`.docx`
  export, instead. Scanned paper or photos of handwritten notes
  are the same: typed files only for now.
- **Password-protected PDFs.** The app tries an empty password once.
  If the PDF is still locked, it is rejected with a message telling
  the user to remove the password (or save an unprotected copy)
  first.
- **No follow-up questions.** An import cannot ask "what did you mean
  here?" the way an interview can, so imported notes keep whatever
  gaps they have. The coverage check in the interview can still flag
  thin topics afterwards.
- **Large files:** very long files produce many notes at once; review
  them in batches in Review notes.
