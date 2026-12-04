# A test case the spec names outranks the Standards axis's test-cost check

The Standards reviewer's Duplicated coverage and Expensive seam smells propose
cheaper tests. In #4056's review loop (PR #4504) they proposed deleting tests of
cases the spec's Testing Decisions name. The fixer deleted them, the Spec
reviewer flagged the gap one iteration later, and the loop spent an iteration
restoring them; its final iteration then filed three more as issues.

A case the Testing Decisions name - a specific behaviour, input or failure, at
the seam they give for it - outranks a test-cost finding. Review-loop triage
demotes a finding whose fix would leave no test asserting a named case at its
seam to a recorded note, neither fixed nor filed, in every iteration, the final
one included. A review pass declines it. A finding against a test of a named
case names the test that keeps the case asserted, and one that names none is
demoted. Merging, parametrizing, sharing setup, or moving the test to another
seam the spec agreed for the case keeps it asserted, and is ranked normally.

The Testing Decisions record what a human agreed when the seams were agreed. A
reviewer chasing suite cost would overturn that with less context, the same
reasoning as ADR-0002. The case is protected, not the test function, so cheaper
rewrites stay open.

## Consequences

A spec that lists overlapping cases on purpose keeps paying for them; the fix
for that is to change the spec, not the loop. Demoted findings are not known
items, so a reviewer may raise one again; the reviewer's own rule keeps that
rare.
