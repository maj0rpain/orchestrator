# Shared classify-and-describe helper for the review terminal-state classifier's answer

This project does not extract a shared classify-and-describe helper for
the review-terminal-state classifier's answer — even though the messaging
built on top of the resulting word is duplicated across two or three call
sites. The word/detail accessor this note once turned down is settled
differently: since #5506 the classifier itself (`review_terminal` in
`orch/review_record.py`) returns its word, detail and record as fields, so
no caller parses them.

## Why this is out of scope

The classifier itself is already properly deduplicated — call sites don't
recompute it, they each just ask "what to do with the result" differently:
the Python `redo` noun (`_refuse_unstopped` in `orch/redo.py`) decides whether Redo may proceed, `check_flow_review_terminal`
decides what doctor should print, and the flow skill's prose describes the
same three cases in FAQ form for a human reader. A shared "classify and
describe" helper generic enough to serve all three either grows a mode
argument for how each caller wants to react, or leaves the prose copy (which
isn't code at all) out of the shared path regardless. The word/detail split
is no longer a caller's to make: the classifier itself has returned its
word, detail and record as fields since #5506, its own return type changed
with no mode argument and no callback, within the coding standards' reuse
rule, and each caller still reacts to the word in its own way.

This project prefers a few duplicated lines at two or three call sites over
an abstraction that has to grow parameters to fit callers that genuinely
react differently. If a fourth call site appears with the same reaction
shape (not just the same parsing), that's a different weight of evidence —
see "Updating or removing out-of-scope files" in the triage skill.

## Prior requests

- #58: "Terminal-state classification is re-derived independently in three places" — filed by the review loop as a Standards-axis nit against PR #56
- #59: "review_terminal_state's word/detail result is parsed ad hoc instead of via a shared accessor" — filed by the review loop as a Standards-axis nit against PR #56
- #5506: "Architecture deepening: the review terminal-state classification answers as one verb's stdout, which three callers unpack and re-derive" — filed by a code audit, the change that settled the accessor half: the classifier returns its word, detail and record as fields, while the classify-and-describe rejection stands
- #220: "The op list fetch|update|comment is duplicated across cmd_issue and cmd_spec" (review-loop Standards nit against PR #218). Same reasoning: two switches, and `cmd_spec` handles its ops differently (it resolves the issue from state and refuses at `done`).
