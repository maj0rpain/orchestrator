# A helper for the plain-issue-number guard

This project does not extract one die-helper for the guard that refuses an
issue number that is not a plain number, even though many converted nouns'
verbs repeat it. The predicate is already shared: `plain_number` in
`orch.common`. What each verb repeats is the two lines that call it and die.

## Why this is out of scope

Each copy is two lines, and a helper would not shorten it. The copies also
differ: each names its own command's usage or context in the message, and
some exit 2 where the rest exit 1. A helper would need a message parameter on
every call, and would replace the two lines with one call that a reader must
look up to learn what the inline form already shows. Coding-standards section
1 rules that out.

```python
# what each verb carries today - the check, the message and the exit in one place
if not plain_number(n):
    die("issue must be a plain issue number, got: " + n)
```

The issue noun's own `issue_number` in `orch.issue` does not contradict this:
it serves only that noun's verbs, which share one usage-message form and each
die naming their usage. Its exit is a value the helper takes - `issue ready`
passes 2, the rest keep 1 - not a mode that changes how a caller reacts, so it
fits coding-standards section 1. The other nouns' guards word their messages
differently, so moving them onto it would bring the message parameter back.

The PR, iteration, redo and ticket-number guards check a different kind of
number and are set apart from these issue-number guards.

This fits `command-function-decomposition.md`: a verb shows its whole
precondition check in place.

Reconsider if the guard grows beyond its two lines, for example into a remedy
hint shared by every caller. Keeping many multi-line copies in step would then
cost more than the lookup does.

## Prior requests

- #773: "the new `fetch)` arm copies the plain-issue-number guard and usage-error die from the `update|comment|comments` arm" - filed by the review loop as a Standards-axis major against PR #742. The duplication between those two arms was removed by merging them; the cross-command helper was declined in #849.
