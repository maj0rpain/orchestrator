# An ADR keeps the names and places it was written with

Amends ADR-0014: its exception for old names covers every ADR, not only the
ADRs written before it, and covers a place as well as a name.

ADR-0014 renamed every skill and excepted the ADRs: "Earlier ADRs are the
exception: they record decisions at a point in time, so they keep the names
they were written with." Read literally, that covers ADR-0001 to ADR-0013
only. The old-names lint has always applied it to every ADR: it scans no file
under `docs/adr/`. The docs audit did not, and reported each ADR passage
naming something since renamed or moved as a decision item (#6299).

Decision: an ADR records a decision at a point in time, whenever it was
written. It keeps the name it was written with for each thing it names -
a skill, command, file, step, function, flag or config key, say - and the
place it says each one is defined in. A rename or a move alone leaves the
decision standing, so it is no contradiction between the ADR and the code: the
ADR needs no amending ADR and no note, and the docs audit and the
doc-agreement check raise nothing for it. The exception goes no further: a
passage the code contradicts in any other way, as when the code no longer
follows the decision it records, is still a decision for a human: a new ADR
amending it, or a change to the code.

A note an ADR already carries for a rename alone, as ADR-0008's on the spec
review, stays as it is; it is not a pattern to follow.

The four moves #6299 found, none of which changed a decision; the ADRs name
other things that have since moved, and this list leaves them out:

- The review pass's one definition is its own skill, `orch-review-pass`, and
  `orch-review` holds the review loop only (#1138). ADR-0029, and ADR-0021's
  note, say `orch-review`.
- The planning entry point is `orch-interview`, `/orchestrator:interview`,
  since 3.0.0 (#373). ADR-0028 says `orch-plan`.
- The glossary is `GLOSSARY.md`, and its map `GLOSSARY-MAP.md` (#461).
  ADR-0008's base-branch note, ADR-0022 and ADR-0025 say `CONTEXT.md`, and
  ADR-0022 `CONTEXT-MAP.md`.
- The implement phase's dispatch step is step 3 of
  `skills/orch-flow/phase-implement.md` (#4054), and its loop is
  `docs/driver-loop.md` (#901). ADR-0010 says `skills/orch-flow/SKILL.md`'s
  Phase: implement step 3.

This list is not kept up: look in the CHANGELOG for any other move, made
before this ADR or after it.

## Considered Options

- **A new ADR, or a note, for each ADR that names something moved.** Rejected:
  every rename would then amend each ADR naming the old name, for no change of
  decision, and the ADRs already name many files that have since moved.
- **Put each name or place back.** Rejected: each one reverses a deliberate
  change - the review pass's own skill (#1138), the 3.0.0 rename (#373), the
  upstream glossary rename (#461) - and the implement phase's steps no longer
  fit `skills/orch-flow/SKILL.md` under the 24000-byte cap on a SKILL.md body.
- **Leave ADR-0014 as written and record nothing.** Rejected: the lint and
  ADR-0014's own words disagree, and each docs audit reports the same passages
  again.
