# Sharing `state_write`'s value coercion with the test fixture

**Retired by #3951.** The bash test suite and its `state_fixture` helper are
gone. The tests are pytest now. The `hold_flow` helper in the pytest conftest
(`scripts/orch_py/tests/conftest.py`) writes a state.json directly and keeps
no copy of the coercion `state set` applies, which is `orch.state`'s
`flow_state_json` (`scripts/orch_py/orch/state.py`); the state writer takes
every value as given and coerces none. The reasoning below rested on a bash
fixture mirroring the writer's four lines of jq, which no longer holds. It is
kept for the record only. Do not cite it to reject a request.

## Former reasoning

This project did not remove the copy of `state_write`'s jq coercion from
the `state_fixture` helper in `scripts/test/orch_test.sh`, a file since
deleted with the bash test machinery. The coercion stored `"null"` as null
and an all-digit value as a number.

### Why it was out of scope

`state_fixture` existed so tests could arrange keys that `state set`
refuses on purpose. Two ways existed to drop the copy, and both would have
cost more than four lines of jq:

- A test-only route into `state_write`: an env knob or a hidden subcommand
  in `orch.sh` whose only job is to let tests bypass the guards that
  `state set` exists to enforce.
- A shared filter file that `orch.sh` and the suite both read: a new
  runtime dependency, located relative to the script, just to save a test
  fixture four lines.

The risk was small and easy to see. Had `state_write`'s coercion changed,
the fixture's comment said it mirrored the writer, and the behaviour tests
that read those keys back through `state get` would have shown any mismatch.

## Prior requests

- #311: "state_fixture copies state_write's jq coercion line for line" (filed by the review loop as a Standards-axis nit against PR #303)
