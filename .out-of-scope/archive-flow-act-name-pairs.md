# Bundling archive_flow's act/name path pairs into a type

This project does not bundle the pairs of paths `archive_flow`
(`scripts/orch_py/orch/archive.py`) keeps as locals - the path it acts at and
the path its refusals name it by: `orch`/`named_orch`, `home`/`named_home` and
`dest`/`named_dest` - into a type of their own, and does not move them onto
the bound-checkout handle (`orch.checkout`'s `BoundCheckout`).

## Why this is out of scope

"Data Clumps" is a smell when values that always travel together are passed
around together. These three pairs do not travel: none of them crosses a
function boundary. A fourth pair did, `parent`/`named_parent`, handed to
`_make_archive_dir` only so that the helper could word a refusal. #6215
removed it: the helper gives back the name it tried, and `archive_flow` words
the refusal.

`archive_flow` is the one function where the handle's directory and its root as
given part into these three pairs. It reads and moves the flow in
`.orchestrator/` itself at the directory, `orch`, and its refusals name that
folder under the root, `named_orch`; `home`/`named_home` and
`dest`/`named_dest` part the same way when the archive is made in place. Other
functions act at the directory and name the root too, such as
`archive_refuse_ticket_worktrees` and `review-pass begin`, but each at the
directory itself or at paths below its `.orchestrator/`, and none holds any of
the three pairs. The type that carries the directory and the root together
already exists: it is the handle.

Widening the fix to the three pairs would reach into `orch.checkout`, which
many nouns share, and no refusal text would change for it.

Reconsider if an act/name pair is again passed between functions of the
archive module, or if a second function comes to need any of the same three
pairs: `orch`/`named_orch` (`.orchestrator/` itself, at the directory and under
the root), `home`/`named_home` or `dest`/`named_dest`. A function that only
acts at the directory, or at a path below its `.orchestrator/`, and names the
matching path under the root does not need one of them.

## Prior requests

- #6215: "_make_archive_dir takes the path it acts at and the path it names as two parameters" - filed by the review loop as a Standards-axis major (possible Data Clumps, a judgement call) against PR #6212; the `parent`/`named_parent` pair was removed and the other three were kept.
