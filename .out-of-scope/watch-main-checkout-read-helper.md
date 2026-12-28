# Moving the watch's main checkout read onto `main_checkout_or_die`

This project does not move the autopilot watch's read of the main checkout
onto `main_checkout_or_die` (`scripts/orch_py/orch/checkout.py`), although the
spec of #6989 named that helper for it. `watch_verb` in
`scripts/orch_py/orch/autopilot.py` keeps its inline read.

## Why this is out of scope

The two share the read but not the reaction to a failed one. The helper dies
at once. The watch first asks whether a stop is recorded, and exits 0 silently
if one is: a Ctrl-C reaches the read's git process too and fails the read, so
the stop is the failure's cause, and an error message would report the human's
own Ctrl-C as a failed checkouts read.

To serve the watch, the helper would need a callback, or a mode argument, that
none of its other callers use. Coding-standards section 1 gives that as the
reason to keep a duplication. What is repeated is small, one read and one
`None` check: the message already has one home, `checkouts_unreadable`, which
the doctor's ticket-worktree check also calls after a read of its own.

```python
# the watch's read as it stands today
main = ap.git.main_checkout()
if main is None:
    if wakeup.sleep(0):
        return 0
    checkouts_unreadable()
```

The other way weighed was to leave the helper unchanged and call it through
`capture` (`orch.common`), which takes the message it dies with, then print
that message or, on a stop, drop it. That was declined too: it takes more steps
than the lines it replaces.

Reconsider if a second caller comes to ask about a stop between a failed
checkouts read and its death: the two would then share both the shape and the
reaction.

## Prior requests

- #7053: "The watch repeats main_checkout_or_die's body inline instead of calling the helper the spec names" - filed by the review loop as a Spec-axis major against PR #7049.
