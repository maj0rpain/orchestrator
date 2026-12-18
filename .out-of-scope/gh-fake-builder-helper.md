# A shared builder for the tests' gh fakes

This project does not extract a shared builder that makes the tests' gh fakes
by fake class, environment, pin and sleep, even though the pytest suite builds
a gh fake by hand in many places. Each test builds its own fake in one line,
or calls the conftest's existing `fake(seed)` (`scripts/orch_py/tests/conftest.py`)
when it needs the plain one.

## Why this is out of scope

Each build is one line, so a helper would replace a single line with a single
call. Coding-standards section 1 keeps the duplication in that case: the
call site would show no less than the build it replaced, plus a lookup to
learn what the inline form already shows.

```python
# what a test that needs more than the plain fake carries - the class, store,
# environment, pin and sleep in one place
CountingGh(seed.store, {}, pin=RepoPin({}, git), sleep=lambda _: None)
```

The builds are also not alike. They differ in fake class (`FakeGh`,
`CountingGh` and test-local subclasses), environment, pin and clock, so one
helper for them all would need a mode argument choosing among them, which the
same section rules out.

The plain case is already served: the conftest's `fake(seed)` builds the
unpinned `FakeGh` over an empty environment with a sleep that waits for
nothing, and every test that needs only that calls it.

Reconsider if the builds come to share one shape beyond a single line - a
fixed pin and clock every caller repeats across several lines. Keeping many
copies of that in step would then cost more than the lookup does.

## Prior requests

- #5788: "Fake gh construction is repeated in three test_base.py tests" - filed as a test-cost review nit; it added a local `fake_gh` helper to the base module's tests.
- #5831: "The new fake_gh helper duplicates conftest's fake shape and the hand-written gh builds across the suite" - filed by the review loop as a Standards-axis major, asking for the helper to be folded into the conftest's `fake` and every same-shape build moved onto it.
- #5832: "The fake_gh helper replaces one line with one call at each site, which coding standard 1 keeps duplicated" - filed by the review loop as a Standards-axis nit. Settled in #5847, which removed the helper.
