# A flow's spec review carries round 1's lens setting into every later round

Amends ADR-0049 (a flow's spec review runs each round in its own session): a
flow's round hands the next three files, not two.

ADR-0049 gave each round of a flow's spec review a session of its own, and said
the only things a round hands the next are the Implementability lens's code map
and the settled file. A spec review reads the `lens` agent setting once, before
its first round, and starts every round's lenses on those values, even if the
setting changes between rounds. With a session per round, each session read the
setting again, so a setting changed between two rounds reached the later one and
one review ran on two settings.

So a flow's round hands the next a third file, the lens setting as round 1 read
it. Round 1 writes its `orch.sh agent get lens` read to `agent-lens` in its
round directory. `orch.sh spec round-dir <k>/<n>` copies round k-1's
`agent-lens` into round k's directory, with the code map and the settled file,
each when it exists. A later round starts its lenses on that file and never
reads the setting again. A later round whose directory holds no `agent-lens`,
because round 1 took the Agent settings host fallback and skipped the read,
starts its lenses as round 1 did, with no setting. A standalone spec review
hands on no such file: it reads the setting once, in its one session.

## Considered Options

- **Each round's session reads the setting itself.** Rejected: a setting
  changed between two sessions splits one review across two settings, which
  the read once per review exists to prevent.
