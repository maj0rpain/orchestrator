"""The open-issue read beside the gh adapter's state reads: one read of an
issue's labels, and its body when asked, and a failed read naming the issue
as given - messages as the bash open_issue_read worded them. Its refusal of
an issue that is not open, and its unhinted failed read, are checked through
the finding-triage noun's scan."""
from __future__ import annotations

import pytest

from orch.gh import open_issue_read

from conftest import GH_502, died_of, fake

NOT_OPEN = "issue #5 is not open - finding triage takes open filed findings only"


def test_an_open_issue_answers_its_labels_and_its_body_when_asked(seed):
    seed.issue(5, "open", "review:nit", "needs-triage")
    seed.body(5, "The finding.\n\n")
    gh = fake(seed)

    assert open_issue_read(gh, "5", NOT_OPEN) == (["review:nit", "needs-triage"], "")
    assert open_issue_read(gh, "5", NOT_OPEN, body=True) == (
        ["review:nit", "needs-triage"], "The finding.")


@pytest.mark.parametrize("body, operation", [
    (False, "adapter_issue_state_labels"), (True, "adapter_issue_state_labels_body"),
])
def test_a_failed_read_dies_naming_the_issue_as_given_and_the_hint(seed, capsys, body, operation):
    seed.issue(47, "open")
    seed.fail(operation, GH_502)

    assert died_of(capsys, lambda: open_issue_read(fake(seed), "047", NOT_OPEN, body=body,
                                                   hint="no member was touched")) == (
        1, "", "orch: gh could not read issue #047: HTTP 502: Bad Gateway"
               " - no member was touched\n")
