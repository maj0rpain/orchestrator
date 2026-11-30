# Merging the two phase-membership checks

This project does not merge the check a phase write makes on the phase it is
about to record with the check `phase advance` makes on the phase it read from
`state.json`, nor gives the two one message. The first is
`orch.flow_state`'s `_phase_pairs`, which dies "not a flow phase: <p> (want
one of: ...)"; the second is in `orch.phase`'s `advance`, which dies "not a
flow phase: '<p>' - run orch.sh doctor --flow" when `phase_next` finds no
successor.

## Why this is out of scope

The two checks guard different values. A phase write checks the phase its
caller is about to record, so a bad value is the caller's error, and the
message lists the phases it could have passed. `phase advance` checks the
phase it read from `state.json`, so a bad value means the state is corrupt,
not that the caller made an error, and the message points the user at
`doctor --flow`. Different values call for different messages, and a shared
check would need a mode to pick between them - the case coding-standards
section 1 keeps as duplication.

The single phase table #306 asked for now exists in the Python port as
`orch.handoff`'s `PHASE_TABLE`; this record does not decline it.

## Prior requests

- #314: "phase_write and phase advance both check phase membership with different messages" (filed by the review loop as a Standards-axis nit against PR #303)
