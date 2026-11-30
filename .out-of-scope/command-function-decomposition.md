# Splitting long verbs that validate and then run a transaction

This project does not split a converted noun's verb that validates its
preconditions and then runs its steps into smaller functions, even when the
verb runs past what might read as "long" in isolation - among them
`orch.spec_review_apply`'s `apply_answer` and the issue noun's `triage`.

## Why this is out of scope

Each converted noun is a module of verbs and the helpers they call. A verb
that checks its preconditions and then runs its steps top-to-bottom stays one
function, so the whole transaction reads in one place: a verb shows its whole
precondition check in place, and the entire effect of running the command is
visible without following calls across functions. A long verb in this shape
isn't a deviation to fix. Splitting one out only makes it harder to see the
whole transaction at a glance, for the sake of a line count that isn't itself
a documented standard.

## Prior requests

- #64: "cmd_redo_review is a long method combining validation and a five-step transaction" - filed by the review loop as a Standards-axis nit against PR #56, with the reviewing sub-agent itself flagging that this looked in-pattern for the file. It named bash `cmd_redo_review` when this was filed; the redo noun's `review` verb (`orch.redo`'s `review`) is that verb now.
