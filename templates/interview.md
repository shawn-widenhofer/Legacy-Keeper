# Interview knowledge file — template

Drop this into the repo as `templates/interview.md` (or copy the frontmatter +
sections into your writer). It matches the best-practices shape from the
Nov 9 review: YAML frontmatter + clean sections, STAR extraction, a human
review gate before `published`, and section-based chunking for the junior Q&A.

## Frontmatter

```yaml
---
id: INT-2026-001
interviewee:
  name: ""            # pseudonymize if the file will be shared outside the team
  role: ""
  department: ""
  tenure_years: null
interviewer: ""
date: 2026-11-09
status: draft         # draft | reviewed | published — Q&A reads published only
topics: []            # e.g. [revenue-cycle, denials, payer-contracts]
tags: []
source_transcript: "" # path/ref to the raw transcript — never indexed by Q&A
reviewed_by: ""
reviewed_date: null
---
```

## Body

```markdown
# Interview: <role> — <date>

## Summary
2–4 sentences: what this person knew that nobody else did.

## Key situations
One block per critical incident. Extract STAR from the transcript —
don't force the interviewee to speak in STAR.

### <Short incident title>
- **Situation:** what was happening, and what tipped them off
- **Task:** what they were responsible for
- **Action:** what they actually did, in order — including what they tried
  first that didn't work
- **Result:** what happened, with numbers if they gave any
- **Do differently next time:** their words, not your gloss
- **Signal for a junior:** how to tell you're heading the same way
- **Who else needs to know:** names/roles for handoff

## Rules of thumb / playbooks
- Short, testable rules. One line each. No generalities.

## Pitfalls and watch-outs
- Things that look right and go wrong, with the incident id if there is one.

## Systems, people, processes
- System / contact / process — and what it's actually for.

## Unverified / anecdotal
- Anything the interviewee wasn't sure about, flagged clearly.
  The Q&A side must say "anecdotal" when it cites this section.
```

## Validation sketch (Pydantic, on write — reject, don't publish)

```python
from pydantic import BaseModel, Field
from typing import Literal

class InterviewFile(BaseModel):
    id: str
    status: Literal["draft", "reviewed", "published"]
    date: str
    topics: list[str] = Field(default_factory=list)
    # body sections required before status can become "published"
    summary: str
    situations: list[dict] = Field(default_factory=list)

# Writer rule: parse frontmatter + sections, validate, then write.
# If it doesn't parse, it doesn't get published. Git-version the files
# so a correction is a PR, not an overwrite.
```

## Interviewer flow (state machine phases)

1. Role / history — what they owned, how long, who depended on it
2. Critical incidents — max 2 follow-ups per incident, then move on
3. Lessons learned — rules of thumb, pitfalls
4. Handoffs / contacts — who else needs to know, where the docs live
5. Wrap-up — "anything I didn't ask that a junior will wish they knew?"

Save partial progress after every phase — retiring folks pause, correct
themselves, and come back to a story later. End with a human review step
before anything is marked `published`.

## Q&A retrieval notes

- Chunk by section (keep heading + file name in metadata), not arbitrary
  token slices. Top 5–8 chunks per question.
- Answer only from retrieved chunks, cite file + section, say
  "not in the knowledge base" when retrieval is weak.
- Flag anecdotal vs policy in every answer. Log thumbs-down misses —
  that's the backlog for the next interview.
- PHI rule (Altera work): scrub/tokenize before anything is embedded or
  prompted. Raw transcripts stay separate, access-limited, never indexed.
