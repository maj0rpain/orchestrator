# Sharing `state_write`'s value coercion with the test fixture

This project did not remove the copy of `state_write`'s jq coercion from
the `state_fixture` helper in `scripts/test/orch_test.sh`, a file since
deleted with the bash test machinery. The coercion stored `"null"` as null
and an all-digit value as a number.

## Why this is out of scope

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
