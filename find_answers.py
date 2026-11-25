import json
import re
from collections import Counter

import streamlit as st
import streamlit.components.v1 as components

from legacy_keeper_common import (
    ask_folder,
    dictation_input,
    log_qa_feedback,
    log_qa_miss,
    published_knowledge_bases,
)

SEARCHING_SAYINGS = (
    "Asking the documents nicely. They respond better than printers.",
    "Consulting the tiny librarians in the knowledge base...",
    "Untangling the answer from a very determined pile of notes...",
    "Checking the facts before they put on their confident voice...",
    "Searching faster than someone saying, “I know I saved that file.”",
    "Convincing the relevant paragraph to come out of hiding...",
    "Counting the clues. The clues have requested a recount.",
    "Looking for wisdom between the headings and the coffee stains...",
    "Asking the search index to use its inside voice...",
    "Separating useful details from the thrilling world of metadata...",
    "Following the breadcrumbs. No snacks have been found yet.",
    "Giving the knowledge base a friendly little nudge...",
    "Checking the notes so you don't have to play document detective...",
    "Searching every nook, cranny, and suspiciously named folder...",
    "The answer is in here somewhere. Probably not behind the printer.",
    "Reviewing the evidence with our finest imaginary magnifying glass...",
    "Looking for the right note, not just one with impressive punctuation...",
    "Asking the files to please form an orderly queue...",
    "Searching the knowledge base. It promised to be brief.",
    "Checking the sources before the answer gets carried away...",
    "Retrieving practical wisdom at a very official-looking pace...",
    "Finding the note that remembers where it put its keys...",
    "Consulting the archive. The archive is putting on its glasses...",
    "Sorting the helpful facts from the “see attached” mysteries...",
    "Looking for an answer with receipts...",
    "Searching carefully. The fast answer was wearing a fake mustache.",
    "Checking the files for wisdom, not just excellent file names...",
    "Calling all relevant paragraphs. Please report to the search box.",
    "The knowledge base is thinking. We told it there would be no quiz.",
    "Cross-checking the notes. Their stories are remarkably consistent...",
)

GENERIC_QUERY_WORDS = frozenset({
    "a", "an", "and", "any", "been", "can", "could", "did", "do", "does",
    "end", "for", "from", "have", "help", "how", "i", "if", "in", "is", "it",
    "last", "look", "my", "night", "no", "not", "of", "on", "or", "our", "please",
    "problem", "recently", "receive", "received", "receiving", "reported",
    "reporting", "should", "the", "to", "troubleshoot", "troubleshooting",
    "user", "we", "what", "when", "where", "which", "who", "why", "with",
    "would", "you", "your", "yet",
})

NOT_COVERED_PATTERN = re.compile(
    r"^\s*(?:(?:based on|according to)\b(?:(?![.!?]\s)[\s\S]){0,300}?\b)?"
    r"(?:"
    r"(?:the\s+)?retiree\s+(?:did not|didn't|never)\s+"
    r"(?:cover|discuss|address|mention)\b"
    r"|(?:the\s+)?(?:provided\s+)?documents?\b"
    r"(?:(?![.!?]\s)[\s\S]){0,180}?"
    r"(?:do not|don't|does not|doesn't|did not|didn't)\s+"
    r"(?:cover|contain|discuss|address|mention)\b"
    r"|no\s+(?:relevant\s+)?(?:information|guidance|steps|procedures)\s+"
    r"(?:was|were|is|are)\s+(?:found|documented|provided|available)\b"
    r")",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Patched 2026-11-17 — items 5 and 8 (see CHANGES.md)
#
# Sources in the published Markdown carry their own status ("Status:
# confirmed/unreviewed") and section ("## Key situations", etc.). Derive
# both from the passage text here, so a junior can see at a glance whether
# an answer was reviewed and which part of the file it came from.
# ---------------------------------------------------------------------------
def source_section(contents: str) -> str:
    """Last '## ' heading in the passage, or 'Unknown section'."""
    headings = re.findall(r"^##\s+(.+)$", contents or "", re.MULTILINE)
    return headings[-1].strip() if headings else "Unknown section"


def source_status(contents: str) -> str:
    """'confirmed' / 'unreviewed' from the passage, or 'unknown'."""
    match = re.search(r"Status:\s*(confirmed|unreviewed)", contents or "", re.IGNORECASE)
    return match.group(1).lower() if match else "unknown"


def source_unverified(contents: str) -> bool:
    return "Unverified / anecdotal" in (contents or "")


def describe_source(source: dict) -> dict:
    contents = source.get("contents", "") or ""
    return {
        "section": source_section(contents),
        "status": source_status(contents),
        "unverified": source_unverified(contents),
    }


def answer_text_for_display(answer: str) -> str:
    """Unwrap interviewer-shaped JSON returned in place of a natural answer."""
    candidate = answer.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", candidate, re.DOTALL | re.IGNORECASE)
    if fenced:
        candidate = fenced.group(1)
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        return answer
    if isinstance(parsed, dict):
        say = parsed.get("say")
        if isinstance(say, str) and say.strip():
            return say.strip()
    return answer


def retiree_did_not_cover_topic(answer: str) -> bool:
    """Only treat a leading no-coverage statement as an unsupported answer."""
    return bool(NOT_COVERED_PATTERN.search(answer or ""))


def matching_source_for_question(question: str, sources):
    """Return a source matching at least two distinctive terms when available."""
    query_terms = {
        term for term in re.findall(r"[a-z0-9]+", question.lower())
        if term not in GENERIC_QUERY_WORDS and len(term) > 1
    }
    if not query_terms:
        return None
    minimum_matches = min(2, len(query_terms))
    for source in sources or []:
        if not isinstance(source, dict):
            continue
        source_text = " ".join(
            (source.get("file_name", ""), source.get("contents", ""))
        ).lower()
        source_terms = set(re.findall(r"[a-z0-9]+", source_text))
        if len(query_terms.intersection(source_terms)) >= minimum_matches:
            return source
    return None


def _citation_score(source: dict):
    try:
        score = float(str(source.get("score", "")).rstrip("%"))
    except (TypeError, ValueError):
        return None
    return score / 100 if str(source.get("score", "")).endswith("%") else score


def one_citation_per_retiree(sources):
    """Keep the highest-scoring source for each retiree, preserving retiree order."""
    citations = {}
    for source in sources:
        retiree = source.get("knowledge_base", "Knowledge base")
        previous = citations.get(retiree)
        if previous is None:
            citations[retiree] = source
            continue
        score = _citation_score(source)
        previous_score = _citation_score(previous)
        if score is not None and (previous_score is None or score > previous_score):
            citations[retiree] = source
    return list(citations.values())


def render_search_progress():
    sayings = json.dumps(SEARCHING_SAYINGS, ensure_ascii=False)
    components.html(
        f"""
        <style>
          body {{
            margin: 0;
            background: transparent;
            color: #ffffff;
            font: 15px sans-serif;
          }}
          .progress {{
            display: flex;
            align-items: center;
            gap: 0.65rem;
            min-height: 36px;
          }}
          #elapsed {{
            margin-left: auto;
            color: rgba(255, 255, 255, 0.75);
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
          }}
          .spinner {{
            width: 18px;
            height: 18px;
            flex: 0 0 18px;
            border: 2px solid rgba(255, 255, 255, 0.35);
            border-top-color: #00bbba;
            border-radius: 50%;
            animation: spin 0.8s linear infinite;
          }}
          @keyframes spin {{ to {{ transform: rotate(360deg); }} }}
        </style>
        <div class="progress" role="status" aria-live="polite">
          <span class="spinner" aria-hidden="true"></span>
          <span id="search-message">{SEARCHING_SAYINGS[0]}</span>
          <span id="elapsed">Elapsed: 0:00</span>
        </div>
        <script>
          const sayings = {sayings};
          const message = document.getElementById("search-message");
          const elapsed = document.getElementById("elapsed");
          let index = Math.floor(Math.random() * sayings.length);
          const startedAt = Date.now();
          message.textContent = sayings[index];
          window.setInterval(() => {{
            index = (index + 1) % sayings.length;
            message.textContent = sayings[index];
          }}, 3000);
          window.setInterval(() => {{
            const seconds = Math.floor((Date.now() - startedAt) / 1000);
            const minutes = Math.floor(seconds / 60);
            const remainder = String(seconds % 60).padStart(2, "0");
            elapsed.textContent = `Elapsed: ${{minutes}}:${{remainder}}`;
          }}, 1000);
        </script>
        """,
        height=42,
        scrolling=False,
    )


def render_source_citations(sources):
    """Render one numbered citation and supporting passage per retiree."""
    st.markdown("**One source per retiree:**")
    for index, source in enumerate(one_citation_per_retiree(sources), start=1):
        desc = describe_source(source)
        flag = " — Unverified / anecdotal" if desc["unverified"] else ""
        knowledge_base = source.get("knowledge_base", "Knowledge base")
        file_name = source.get("file_name", "?")
        score = source.get("score")
        score_text = f" · score {score}" if score not in (None, "") else ""
        st.markdown(
            f"[{index}] **{knowledge_base} · `{file_name}`**"
            f"  \nSection: {desc['section']} · Status: {desc['status']}"
            f"{flag}{score_text}"
        )
        with st.expander(f"Citation [{index}] passage", expanded=False):
            st.caption(source.get("contents", ""))


def query_entire_knowledge_base(question, chat_history, knowledge_bases):
    """Query every published folder. Returns (answer, sources, warnings).

    Patched item 5: withholding is PER FOLDER, not global. A warning in one
    folder discards only that folder's answer/sources; the good folders are
    kept. Warnings are returned as a list of "Name: warning" strings so the
    caller can name the withheld folder(s). Only when there are no good
    sources at all is the answer withheld entirely.
    """
    answers = []
    sources = []
    warnings = []
    queried_folders = set()

    for knowledge_base in knowledge_bases:
        folder_id = knowledge_base["folder_id"]
        if folder_id in queried_folders:
            continue
        queried_folders.add(folder_id)

        answer, folder_sources, folder_warnings = ask_folder(
            folder_id, question, chat_history)
        if folder_warnings:
            warnings.append(f"{knowledge_base['name']}: {folder_warnings}")
            continue
        display_answer = answer_text_for_display(answer)
        if retiree_did_not_cover_topic(display_answer):
            matching_source = matching_source_for_question(question, folder_sources)
            if not matching_source:
                continue
            folder_sources = [matching_source]
            display_answer = (
                "The saved documentation contains a relevant passage; "
                "see the citation below."
            )
        if folder_sources:
            if display_answer:
                answers.append(f"### {knowledge_base['name']}\n{display_answer}")
            sources.extend(
                {**source, "knowledge_base": knowledge_base["name"]}
                for source in folder_sources
                if isinstance(source, dict)
            )

    combined_answer = "\n\n".join(answers) or (
        "Relevant supporting passages were found. See the sources below."
        if sources else ""
    )
    return combined_answer, sources, warnings


def render():
    with st.sidebar:
        if st.button("← Main menu"):
            st.session_state.app_area = "home"
            st.rerun()

    st.title("Find Answers")
    st.caption(
        "Search across all locally published retiree knowledge bases. "
        "Answers are grounded in the saved documents and include sources."
    )
    knowledge_bases = published_knowledge_bases()
    if not knowledge_bases:
        st.info(
            "No published knowledge bases are available yet. "
            "Capture and publish knowledge first."
        )
        return

    name_counts = Counter(kb["name"] for kb in knowledge_bases)
    scope_to_knowledge_bases = {"Entire knowledge base": knowledge_bases}
    for knowledge_base in knowledge_bases:
        name = knowledge_base["name"]
        scope_label = (
            f"{name} — {knowledge_base.get('role') or 'profile'} "
            f"({knowledge_base['key']})"
            if name_counts[name] > 1
            else name
        )
        scope_to_knowledge_bases[scope_label] = [knowledge_base]
    selected_scope = st.selectbox(
        "Search scope",
        options=list(scope_to_knowledge_bases),
        key="employee_kb_scope_v3",
    )
    selected_knowledge_bases = scope_to_knowledge_bases[selected_scope]

    st.caption(
        f"Searching {len(selected_knowledge_bases)} published knowledge base(s)."
    )
    st.caption(
        "Dictation uses your browser's speech service, which may process audio. "
        "Do not dictate sensitive information."
    )
    question_event = dictation_input(
        "Your question",
        "Type your question or use Dictate...",
        key=(
            "employee_question_input-"
            + str(st.session_state.get("last_employee_submission") or "initial")
        ),
    )
    if (
        isinstance(question_event, dict)
        and question_event.get("text", "").strip()
        and question_event.get("submit_id")
        != st.session_state.get("last_employee_submission")
    ):
        question = question_event["text"].strip()
        st.session_state.last_employee_submission = question_event["submit_id"]
        st.session_state.employee_kb_chat = []
        st.session_state.employee_kb_chat.append(
            {"role": "user", "text": question})
        try:
            render_search_progress()
            answer, sources, warnings = query_entire_knowledge_base(
                question, [], selected_knowledge_bases)
        except Exception as exc:
            st.session_state.employee_kb_chat.append(
                {"role": "assistant", "text": f"Query failed: {exc}"})
        else:
            if warnings and not sources:
                # No good sources at all: withhold entirely.
                message = (
                    f"Not grounded in the documents (warning: {'; '.join(warnings)}). "
                    "Answer withheld."
                )
                sources = []
                log_qa_miss(question, selected_knowledge_bases, warnings)
            elif not sources:
                message = (
                    "No supporting passages were found. The requested knowledge "
                    "may not be covered, or this API key may lack access."
                )
                log_qa_miss(question, selected_knowledge_bases, warnings)
            else:
                message = answer
                if warnings:
                    message = (
                        f"{answer}\n\n_Note: answers from {'; '.join(warnings)} "
                        "were withheld because of a query warning._"
                    )
            st.session_state.employee_kb_chat.append({
                "role": "assistant",
                "text": message,
                "sources": sources,
            })
        st.rerun()

    with st.container(height=400, border=True):
        for i, message in enumerate(st.session_state.employee_kb_chat):
            with st.chat_message(message["role"]):
                st.write(message["text"])
                if message.get("sources"):
                    render_source_citations(message["sources"])
                if message["role"] == "assistant" and message.get("sources") is not None:
                    if st.button("This answer didn't help", key=f"qa-feedback-{i}"):
                        question = ""
                        for prior in reversed(st.session_state.employee_kb_chat[:i]):
                            if prior["role"] == "user":
                                question = prior["text"]
                                break
                        log_qa_feedback(question, message["text"], len(message.get("sources") or []))
                        st.info("Thanks — logged for the next interview round.")
