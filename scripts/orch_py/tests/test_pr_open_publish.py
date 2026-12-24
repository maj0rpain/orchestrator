"""The pr noun's `open` and `publish`, run in-process through pr.run in a
FakeGit checkout under tmp_path - or, for open and publish handed a checkout
read from another repository's directory, a real one - against the gh fake on a tmp_path store - the
cases of the bash `pr open` and `pr publish` sections: each guard in order,
the Closes/Refs issue line, the push failure before any create, the create
failure, the branch record and its warning, the state record failing after
the create, the labels read back, the update path (#1609) with its refusals,
base warning and "already written" hints, an open PR on the flow's branch
that state does not record (#5883), recorded and updated rather than opened
again, and its publish counterpart with --draft's hold on the PR it finds,
publish's plain-issue-number
refusal, --draft and --label values, the PR-writing standard's body check
(#1387), the open-tickets refusal (#1734) as a direct call, and every usage
line - the too-few-arguments usage cases and some of each verb's guards and
other cases run in a plain and an autopilot session."""
from __future__ import annotations

import json
import os

import pytest

from conftest import (GH_502, CLAUDE, CountingGh, declined_push, fake, hold_flow, lines, orch_pr,
                      outcome, read_only, run_git, state_json, uat_default_clone)
from orch import pr
from orch.cli import run_context
from orch.git import FakeGit, Git

ORIGIN = "https://github.com/acme/widgets.git"
FLOW_BRANCH = "orch/16-propen"
QUICK_BRANCH = "quick/16-widgets"
# A complete PR body, as the bash suite wrote it.
COMPLETE_BODY = ("## Summary\n\nImplements the thing.\n\nSome detail.\n\n"
                 "## Evidence\n\nmake test - pass\n\n"
                 "## Merge Danger\n\n**Door:** two-way\n**Blast Radius:** the widget module\n")
OPEN_USAGE = "usage: orch.sh pr open <title> <body-file> [--label <name>]..."
PUBLISH_USAGE = ("usage: orch.sh pr publish <issue> <title> <body-file> [--draft]"
                 " [--label <name>]...")
REFUSED = "orch: the PR body does not meet the PR-writing standard - no PR was opened: "
REJECTED = "! [remote rejected] %s -> %s (pre-receive hook declined)"


def refspec(branch):
    return "refs/heads/%s:refs/heads/%s" % (branch, branch)


def checkout_git(root, branch, rejected=False, **config):
    """A FakeGit checkout at <root> with origin on acme/widgets, on <branch>
    (None for a detached HEAD), main and uat valid branch names, whose push
    of <branch> lands - or is rejected under <rejected> with git's reason.
    <config> goes to FakeGit as is."""
    git = FakeGit(toplevel=str(root), remotes={"origin": ORIGIN}, **config)
    git.seed("current_branch", answer=branch)
    for name in ("main", "uat"):
        git.seed("is_branch_name", name, answer=True)
    if branch is not None:
        git.seed("push_set_upstream", "origin", refspec(branch),
                 answer=declined(branch) if rejected else None)
    return git


def declined(branch):
    """git's failure for a push of <branch> origin's hook refused: its ` ! `
    ref line, whose reason is REJECTED, among git's lines."""
    return declined_push(REJECTED % (branch, branch))


def body_file(tmp_path, text=COMPLETE_BODY, name="body.md"):
    path = tmp_path / name
    path.write_text(text)
    return str(path)


# The title and body writes to PR #50 that fail, each with the message
# naming it and the writes that landed before it.
WRITE_FAILURES = [
    pytest.param("adapter_pr_title_edit",
                 "gh could not write the title of PR #50: HTTP 502: Bad Gateway", id="title"),
    pytest.param("adapter_pr_body_edit", "gh could not write the body of PR #50: HTTP 502:"
                 " Bad Gateway - already written: the title", id="body"),
]


def listing_failures(branch):
    """The listings of <branch>'s open PRs GitHub cannot answer, each a
    seeding of the store and the message naming it."""
    return [
        pytest.param(lambda store: store.fail("adapter_prs_open", GH_502),
                     "gh could not list the open PRs from %s: HTTP 502: Bad Gateway" % branch,
                     id="failed"),
        pytest.param(lambda store: store.pr_cross(50, "maybe"),
                     "the open PRs from %s could not be read" % branch, id="unparsed"),
    ]


@pytest.fixture
def github(seed):
    """The repo's default branch main, issues #16 to #25 open, and the next
    PR #23."""
    seed.default_branch("main\n")
    for n in range(16, 26):
        seed.issue(n, "open")
    seed.next_pr(23)
    return seed


# --- pr publish ---------------------------------------------------------------------


def test_publish_opens_a_ready_pr_from_the_current_branch_into_the_default_branch(
        tmp_path, root, github, seed, capsys):
    git = checkout_git(root, QUICK_BRANCH)
    gh = CountingGh(github.store, {}, sleep=lambda _: None)

    assert orch_pr(github, git, "publish", "16", "Title", body_file(tmp_path), env=CLAUDE,
                   gh=gh) == 0

    assert capsys.readouterr() == ("23\n", "")
    assert len(gh.default_asks) == 1
    assert not state_json(root).exists()
    assert (seed.pr_base_of(23), seed.pr_head_of(23), seed.pr_title_of(23)) \
        == ("main", QUICK_BRANCH, "Title")
    assert not seed.draft_of(23)
    assert seed.pr_body_of(23) == "Closes #16\n\n" + COMPLETE_BODY
    assert git.config_value("branch.%s.orchestrator-pr" % QUICK_BRANCH) == "23"


# --- the body check (#1387) ---------------------------------------------------------

# Each line COMPLETE_BODY holds that pr open and pr publish require, and the
# pieces the refusal names without it.
BODY_PIECES = [
    ("## Summary", "no ## Summary heading"),
    # Its Door and Blast Radius lines then sit under ## Evidence.
    ("## Merge Danger", "no ## Merge Danger heading; no **Door:** line under ## Merge Danger;"
     " no **Blast Radius:** line under ## Merge Danger"),
]


def body_without(line):
    """COMPLETE_BODY with every line that is exactly <line> dropped."""
    return "".join(kept + "\n" for kept in COMPLETE_BODY.split("\n")[:-1] if kept != line)


def publish_refused(tmp_path, root, seed, capsys, text):
    """`pr publish 24 Title <a body holding text>` on quick/24-standard,
    whose push origin rejects - so a refusal before the push is told apart:
    (exit code, stdout, stderr)."""
    return publish_outcome(tmp_path, seed, checkout_git(root, "quick/24-standard", rejected=True),
                           capsys, issue="24", text=text)


@pytest.mark.parametrize("piece, named", BODY_PIECES)
def test_a_body_without_a_piece_is_refused_naming_it_before_any_push(
        tmp_path, root, github, seed, capsys, piece, named):
    assert publish_refused(tmp_path, root, github, capsys, body_without(piece)) == (
        1, "", REFUSED + named + "\n")
    assert seed.pr_numbers() == []


def test_a_body_with_no_piece_at_all_names_every_missing_piece_in_one_message(
        tmp_path, root, github, capsys):
    assert publish_refused(tmp_path, root, github, capsys, "Implements the thing.\n") == (
        1, "", REFUSED + "no ## Summary heading; no ## Evidence heading; no ## Merge Danger"
        " heading; no **Door:** line under ## Merge Danger; no **Blast Radius:** line under"
        " ## Merge Danger\n")


@pytest.mark.parametrize("text, named", [
    (lines("## Summary", "", "Did it.", "", "## Evidence", "", "make test - pass", "",
           "## Merge Danger", "", "**Door:** maybe", "**Blast Radius:** the widget module"),
     "**Door:** value 'maybe' is not one-way or two-way"),
    (lines("## Summary", "", "Did it.", "", "## Evidence", "", "make test - pass", "",
           "## Merge Danger", "", "**Door:** one-way", "**Door:** two-way", "**Blast Radius:**"),
     "a second **Door:** line under ## Merge Danger; an empty **Blast Radius:** value"),
    (lines("## Summary", "", "```markdown", "## Evidence", "```", "",
           "**Door:** two-way", "**Blast Radius:** the widget module", "",
           "## Merge Danger", "", "~~~~", "**Door:** two-way", "~~~~"),
     "no ## Evidence heading; no **Door:** line under ## Merge Danger;"
     " no **Blast Radius:** line under ## Merge Danger"),
    (lines("## Summary", "## Evidence", "## Merge Danger", "**Door:**  ",
           "**Blast Radius:** x"),
     "an empty **Door:** value"),
], ids=["door-value", "second-door-empty-blast", "fenced-or-outside", "empty-door"])
def test_a_wrong_or_misplaced_piece_is_refused_naming_it(tmp_path, root, github, capsys, text,
                                                         named):
    assert publish_refused(tmp_path, root, github, capsys, text) == (1, "", REFUSED + named + "\n")


def test_a_body_with_every_piece_in_any_order_and_a_fence_holding_a_longer_run_opens_the_pr(
        tmp_path, root, github, capsys):
    text = lines("## Merge Danger", "", "**Blast Radius:** the widget module",
                 "**Door:** one-way\r", "", "## Evidence", "", "```", "not a fence end: ````",
                 "```", "", "## Summary  ", "", "Did it.")
    github.next_pr(37)

    assert orch_pr(github, checkout_git(root, "quick/24-standard"), "publish", "24",
                   "Title", body_file(tmp_path, text)) == 0

    assert capsys.readouterr() == ("37\n", "")


# --- pr publish: guards, options and failures --------------------------------------


def publish(tmp_path, seed, git, *extra, env=None, issue="16", text=COMPLETE_BODY):
    """`pr publish <issue> Title <a body holding text> <extra>` in <git>:
    its exit code."""
    return orch_pr(seed, git, "publish", issue, "Title", body_file(tmp_path, text), *extra,
                   env=env)


def publish_outcome(tmp_path, seed, git, capsys, *extra, env=None, issue="16",
                    text=COMPLETE_BODY):
    return outcome(capsys, lambda: publish(tmp_path, seed, git, *extra, env=env,
                                           issue=issue, text=text))


def marker_of(git, branch):
    return git.config_value("branch.%s.orchestrator-pr" % branch)


def test_publish_with_too_few_arguments_dies_with_its_usage(root, github, capsys):
    git = checkout_git(root, QUICK_BRANCH)

    assert outcome(capsys, lambda: orch_pr(github, git, "publish", "16", env=CLAUDE)) == (
        1, "", "orch: %s\n" % PUBLISH_USAGE)


@pytest.mark.parametrize("branch, issue, message", [
    (QUICK_BRANCH, "abc", "issue must be a plain issue number, got: abc"),
    (None, "16", "not on a branch (detached HEAD)"),
], ids=["non-numeric-issue", "detached-head"])
def test_publish_refuses_bad_issue_or_detached_head(tmp_path, root, github, capsys, branch, issue,
                                                    message):
    assert publish_outcome(tmp_path, github, checkout_git(root, branch), capsys, env=CLAUDE,
                           issue=issue) == (1, "", "orch: %s\n" % message)


def test_publish_refuses_a_body_file_that_does_not_exist(root, github, capsys):
    git = checkout_git(root, QUICK_BRANCH)

    assert outcome(capsys, lambda: orch_pr(github, git, "publish", "16", "Title",
                                           "/nonexistent/body.md")) == (
        1, "", "orch: body file not found: /nonexistent/body.md\n")


def test_publish_opens_into_the_base_recorded_for_its_branch_with_a_refs_line(
        tmp_path, root, github, seed, capsys):
    git = checkout_git(root, QUICK_BRANCH,
                       local_config={"branch.%s.orchestrator-base" % QUICK_BRANCH: "uat"})

    assert publish(tmp_path, github, git) == 0

    assert capsys.readouterr() == ("23\n", "")
    assert seed.pr_base_of(23) == "uat"
    assert seed.pr_body_of(23) == "Refs #16\n\n" + COMPLETE_BODY


def test_publish_from_another_directory_opens_from_the_handed_checkout_s_branch(
        tmp_path, github, seed, capsys, elsewhere):
    # The process's repository has no origin, so its default branch would be
    # main, and is on an unborn branch with nothing to push.
    root = uat_default_clone(tmp_path)
    run_git(root, "checkout", "-qb", QUICK_BRANCH)

    assert outcome(capsys, lambda: pr.run(
        ["publish", "16", "Title", body_file(tmp_path)], run_context(Git(), CLAUDE, str(root)),
        gh=fake(github))) == (0, "23\n", "")
    pushed = run_git(root, "ls-remote", "origin", QUICK_BRANCH) != ""
    assert (seed.pr_head_of(23), seed.pr_base_of(23), pushed) == (QUICK_BRANCH, "uat", True)


def test_publish_draft_opens_a_draft_recorded_on_the_branch(tmp_path, root, github, seed,
                                                            capsys):
    git = checkout_git(root, QUICK_BRANCH)

    assert publish(tmp_path, github, git, "--draft", env=CLAUDE) == 0

    assert capsys.readouterr() == ("23\n", "")
    assert seed.draft_of(23)
    assert seed.pr_body_of(23).startswith("Closes #16\n\n")
    assert marker_of(git, QUICK_BRANCH) == "23"


def test_publish_with_no_label_reads_no_labels_back(tmp_path, root, github, capsys):
    github.fail("adapter_pr_labels")

    assert publish(tmp_path, github, checkout_git(root, QUICK_BRANCH)) == 0

    assert capsys.readouterr() == ("23\n", "")


@pytest.mark.parametrize("extra, labels, draft", [
    (("--label", "no-version-bump"), ["no-version-bump"], False),
    (("--label", "no-version-bump", "--draft", "--label", "needs review"),
     ["no-version-bump", "needs review"], True),
    (("--draft", "--label", "no-version-bump"), ["no-version-bump"], True),
], ids=["once", "twice-around-draft", "draft-first"])
def test_publish_label_opens_the_pr_carrying_each_label(tmp_path, root, github, seed, capsys,
                                                        extra, labels, draft):
    assert publish(tmp_path, github, checkout_git(root, QUICK_BRANCH), *extra) == 0

    assert capsys.readouterr() == ("23\n", "")
    assert (seed.pr_labels_of(23), seed.draft_of(23)) == (labels, draft)


def test_publish_label_needs_a_label_name(tmp_path, root, github, seed, capsys):
    git = checkout_git(root, QUICK_BRANCH)

    assert publish_outcome(tmp_path, github, git, capsys, "--label") == (
        1, "", "orch: --label needs a label name - %s\n" % PUBLISH_USAGE)
    assert seed.pr_numbers() == []


def test_a_label_that_did_not_land_fails_publish_the_pr_still_recorded(
        tmp_path, root, github, seed, capsys):
    git = checkout_git(root, QUICK_BRANCH)
    seed.pr_label_drops("needs review")

    assert publish_outcome(tmp_path, github, git, capsys, "--label", "no-version-bump",
                           "--label", "needs review", env=CLAUDE) == (
        1, "", "orch: PR #23 is open but lacks the label 'needs review' - add it by hand\n")
    assert marker_of(git, QUICK_BRANCH) == "23"


@pytest.fixture
def spec_with_ticket(github):
    """Issue #61 with an open sub-issue, #810."""
    github.issue(61, "open")
    github.issue(810, "open")
    github.sub_issue(61, 810)
    return github


def test_publish_refuses_while_the_issue_has_open_tickets(
        tmp_path, root, spec_with_ticket, seed, capsys):
    git = checkout_git(root, "quick/61-widgets")

    assert publish_outcome(tmp_path, spec_with_ticket, git, capsys, env=CLAUDE, issue="61") == (
        1, "", "orch: #61 still has open tickets: #810 - run the driver loop (orch.sh ticket"
        " next 61) or close them, then run pr publish again\n")
    assert seed.pr_numbers() == []


def test_publish_passes_once_the_tickets_are_closed(tmp_path, root, spec_with_ticket, capsys):
    spec_with_ticket.issue(810, "closed")

    assert publish(tmp_path, spec_with_ticket, checkout_git(root, "quick/61-widgets"),
                   issue="61") == 0

    assert capsys.readouterr() == ("23\n", "")


# --- pr open: the create path -------------------------------------------------------


def flow(root, **state):
    """A flow at implement on #16 and FLOW_BRANCH into main with no PR, its
    keys overridden by <state> (None for a key dropped): its state file."""
    keys = dict(slug="propen", phase="implement", issue=16, branch=FLOW_BRANCH, base="main",
                pr=None)
    keys.update(state)
    return hold_flow(root, **{k: v for k, v in keys.items() if v is not None or k == "pr"})


def pr_open(tmp_path, seed, git, *extra, env=None, gh=None, text=COMPLETE_BODY,
            title="Title"):
    """`pr open <title> <a body holding text> <extra>` in <git>: its exit
    code."""
    return orch_pr(seed, git, "open", title, body_file(tmp_path, text), *extra, env=env,
                   gh=gh)


def open_outcome(tmp_path, seed, git, capsys, *extra, env=None, text=COMPLETE_BODY,
                 title="Title"):
    return outcome(capsys, lambda: pr_open(tmp_path, seed, git, *extra, env=env,
                                           text=text, title=title))


def recorded_pr(root):
    """The PR the flow's state records, None for none."""
    return json.loads(state_json(root).read_text())["pr"]


def test_open_pushes_opens_a_draft_and_records_it_in_state_and_on_the_branch(
        tmp_path, root, github, seed, capsys):
    flow(root, base=None)
    git = checkout_git(root, FLOW_BRANCH)
    gh = CountingGh(github.store, {}, sleep=lambda _: None)

    assert pr_open(tmp_path, github, git, env=CLAUDE, gh=gh) == 0

    assert capsys.readouterr() == ("23\n", "")
    assert len(gh.default_asks) == 1
    assert recorded_pr(root) == 23
    assert marker_of(git, FLOW_BRANCH) == "23"
    assert seed.draft_of(23)
    assert (seed.pr_base_of(23), seed.pr_head_of(23), seed.pr_title_of(23)) \
        == ("main", FLOW_BRANCH, "Title")
    assert seed.pr_body_of(23) == "Closes #16\n\n" + COMPLETE_BODY


def test_open_into_a_base_other_than_the_default_refers_to_its_issue(tmp_path, root, github,
                                                                      seed, capsys):
    flow(root, base="uat")

    assert pr_open(tmp_path, github, checkout_git(root, FLOW_BRANCH)) == 0

    assert capsys.readouterr() == ("23\n", "")
    assert seed.pr_base_of(23) == "uat"
    assert seed.pr_body_of(23) == "Refs #16\n\n" + COMPLETE_BODY


def test_open_with_no_flow_fails(tmp_path, root, github, capsys):
    code, out, err = open_outcome(tmp_path, github, checkout_git(root, FLOW_BRANCH), capsys)

    assert (code, out) == (1, "")
    assert err.startswith("orch: no active flow (.orchestrator/state.json not found). Run ")


def test_open_with_too_few_arguments_dies_with_its_usage(root, github, capsys):
    flow(root)

    assert outcome(capsys, lambda: orch_pr(github, checkout_git(root, FLOW_BRANCH), "open",
                                           "Title", env=CLAUDE)) == (1, "", "orch: %s\n" % OPEN_USAGE)


@pytest.mark.parametrize("missing, message", [
    ("issue", "no issue recorded in state - the spec phase must publish one first"),
    ("branch", "no branch recorded in state"),
])
def test_open_refuses_missing_issue_or_branch_in_state(tmp_path, root, github, capsys, missing,
                                                       message):
    flow(root, **{missing: ""})

    assert open_outcome(tmp_path, github, checkout_git(root, FLOW_BRANCH), capsys) == (
        1, "", "orch: %s\n" % message)


def test_open_refuses_a_body_file_that_does_not_exist(root, github, capsys):
    flow(root)

    assert outcome(capsys, lambda: orch_pr(github, checkout_git(root, FLOW_BRANCH), "open",
                                           "Title", "/nonexistent/body.md")) == (
        1, "", "orch: body file not found: /nonexistent/body.md\n")


def test_a_refused_body_pushes_creates_and_records_nothing(tmp_path, root, github, seed,
                                                           capsys):
    state = flow(root)
    before = state.read_text()
    git = checkout_git(root, FLOW_BRANCH, rejected=True)

    assert open_outcome(tmp_path, github, git, capsys, text="Implements the thing.\n")[2] \
        .startswith(REFUSED)
    assert seed.pr_numbers() == []
    assert marker_of(git, FLOW_BRANCH) is None
    assert state.read_text() == before


def test_open_refuses_an_unknown_option(tmp_path, root, github, seed, capsys):
    flow(root)

    assert open_outcome(tmp_path, github, checkout_git(root, FLOW_BRANCH), capsys, "--draft") == (
        1, "", "orch: unknown option: --draft - %s\n" % OPEN_USAGE)
    assert seed.pr_numbers() == []


def test_open_label_opens_the_draft_carrying_each_label(tmp_path, root, github, seed, capsys):
    flow(root)

    assert pr_open(tmp_path, github, checkout_git(root, FLOW_BRANCH), "--label",
                   "no-version-bump", "--label", "needs review", env=CLAUDE) == 0

    assert capsys.readouterr() == ("23\n", "")
    assert seed.pr_labels_of(23) == ["no-version-bump", "needs review"]
    assert seed.draft_of(23)


def test_labels_that_did_not_land_fail_open_the_pr_still_recorded(tmp_path, root, github, seed,
                                                                  capsys):
    flow(root)
    git = checkout_git(root, FLOW_BRANCH)
    seed.pr_label_drops("no-version-bump", "needs review")

    assert open_outcome(tmp_path, github, git, capsys, "--label", "no-version-bump",
                        "--label", "needs review", env=CLAUDE) == (
        1, "", "orch: PR #23 is open but lacks the labels 'no-version-bump', 'needs review'"
        " - add them by hand\n")
    assert recorded_pr(root) == 23
    assert marker_of(git, FLOW_BRANCH) == "23"


def test_a_label_landed_in_the_repo_s_casing_is_not_missing(tmp_path, root, github, seed,
                                                            capsys):
    flow(root)
    seed.label("No-Version-Bump", "ffffff", "ours")

    assert pr_open(tmp_path, github, checkout_git(root, FLOW_BRANCH), "--label",
                   "no-version-bump") == 0

    assert capsys.readouterr() == ("23\n", "")
    assert seed.pr_labels_of(23) == ["No-Version-Bump"]


def test_a_failed_label_read_fails_open_the_pr_still_recorded(tmp_path, root, github, capsys):
    flow(root)
    git = checkout_git(root, FLOW_BRANCH)
    github.fail("adapter_pr_labels", GH_502)

    assert open_outcome(tmp_path, github, git, capsys, "--label", "ci") == (
        1, "", "orch: gh could not read the labels of PR #23, open and recorded on its branch:"
        " HTTP 502: Bad Gateway\n")
    assert recorded_pr(root) == 23
    assert marker_of(git, FLOW_BRANCH) == "23"


def test_a_failed_create_records_no_pr(tmp_path, root, github, seed, capsys):
    flow(root)
    git = checkout_git(root, FLOW_BRANCH)
    github.fail("adapter_pr_create", GH_502)

    assert open_outcome(tmp_path, github, git, capsys, "--label", "nope", env=CLAUDE) == (
        1, "", "orch: gh could not open the PR for branch %s (issue #16): HTTP 502: Bad Gateway\n"
        % FLOW_BRANCH)
    assert seed.pr_numbers() == []
    assert recorded_pr(root) is None
    assert marker_of(git, FLOW_BRANCH) is None


def test_a_rejected_push_fails_open_before_any_create_leaving_the_state(
        tmp_path, root, github, seed, capsys):
    state = flow(root)
    before = state.read_text()
    git = checkout_git(root, FLOW_BRANCH, rejected=True)

    assert open_outcome(tmp_path, github, git, capsys, env=CLAUDE) == (
        1, "", "orch: could not push branch %s to origin - no PR was opened: %s\n"
        % (FLOW_BRANCH, REJECTED % (FLOW_BRANCH, FLOW_BRANCH)))
    assert seed.pr_numbers() == []
    assert marker_of(git, FLOW_BRANCH) is None
    assert state.read_text() == before


def test_a_failed_branch_record_warns_and_open_still_records_the_pr(tmp_path, root, github,
                                                                    capsys):
    flow(root)
    key = "branch.%s.orchestrator-pr" % FLOW_BRANCH
    git = checkout_git(root, FLOW_BRANCH, config_write_fails=[("local", key)])

    assert pr_open(tmp_path, github, git) == 0

    assert capsys.readouterr() == (
        "23\n", "error: could not lock config file .git/config: File exists\n"
        "orch: could not record PR #23 on branch %s - it counts as busy until you switch off"
        " it\n" % FLOW_BRANCH)
    assert recorded_pr(root) == 23


def test_open_from_another_directory_pushes_and_records_in_the_handed_checkout(
        tmp_path, github, seed, capsys, elsewhere):
    # The process's repository has no origin, so its default branch would be
    # main, and no flow branch to push.
    root = uat_default_clone(tmp_path)
    run_git(root, "checkout", "-qb", FLOW_BRANCH)
    flow(root, base=None)

    assert outcome(capsys, lambda: pr.run(
        ["open", "Title", body_file(tmp_path)], run_context(Git(), CLAUDE, str(root)),
        gh=fake(github))) == (0, "23\n", "")
    recorded_pr_number = run_git(root, "config", "branch.%s.orchestrator-pr" % FLOW_BRANCH)
    pushed = run_git(root, "ls-remote", "origin", FLOW_BRANCH) != ""
    assert (seed.pr_base_of(23), recorded_pr_number, pushed) == ("uat", "23", True)


# --- pr open: the open-tickets refusal (#1734) --------------------------------------


@pytest.fixture
def open_ticket(github):
    """#16 with an open sub-issue, #800."""
    github.issue(800, "open")
    github.sub_issue(16, 800)
    return github


@pytest.mark.parametrize("state_pr", [None, 50], ids=["create", "update"])
def test_open_refuses_while_the_spec_has_open_tickets(
        tmp_path, root, open_ticket, seed, capsys, state_pr):
    flow(root, pr=state_pr)
    open_ticket.pr(50, "open", FLOW_BRANCH, "main")
    open_ticket.pr_body(50, "old body")

    assert open_outcome(tmp_path, open_ticket, checkout_git(root, FLOW_BRANCH), capsys,
                        env=CLAUDE) == (
        1, "", "orch: #16 still has open tickets: #800 - run the driver loop (orch.sh ticket"
        " next 16) or close them, then run pr open again\n")
    assert seed.pr_numbers() == [50]
    assert seed.pr_body_of(50) == "old body"


def test_open_refuses_when_github_cannot_list_the_tickets(tmp_path, root, open_ticket, seed,
                                                          capsys):
    flow(root)
    open_ticket.fail("adapter_sub_issues", GH_502)

    assert open_outcome(tmp_path, open_ticket, checkout_git(root, FLOW_BRANCH), capsys) == (
        1, "", "orch: gh could not list sub-issues of #16: HTTP 502: Bad Gateway\n")
    assert seed.pr_numbers() == []


# --- pr open: the update path (#1609) -----------------------------------------------


def old_pr(github, branch):
    """Seed PR #50 on <github>, open from <branch> into main, titled
    `old title` with body `old body` and the label keep-me; return
    <github>."""
    github.pr(50, "open", branch, "main")
    github.pr_body(50, "old body")
    github.pr_labels(50, "keep-me")
    github.pr_title(50, "old title")
    return github


def one_combined_read(github):
    """Seed <github> so a PR's state, draft flag and refs can be read once,
    by the combined read alone: a second one, and each of the two reads it
    combines, fails."""
    github.fail("adapter_pr_state_draft", GH_502)
    github.fail("adapter_pr_refs", GH_502)
    github.fail_after("adapter_pr_state_refs", 1, GH_502)


@pytest.fixture
def recorded(root, github):
    """old_pr's PR #50 from FLOW_BRANCH, recorded in the flow's state."""
    flow(root, pr=50)
    return old_pr(github, FLOW_BRANCH)


def test_a_restart_updates_the_recorded_pr_creating_none(tmp_path, root, recorded, seed, capsys):
    assert pr_open(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), "--label", "ci",
                   env=CLAUDE, title="New title") == 0

    assert capsys.readouterr() == ("50\n", "")
    assert seed.pr_numbers() == [50]
    assert seed.pr_title_of(50) == "New title"
    assert seed.pr_body_of(50) == "Closes #16\n\n" + COMPLETE_BODY
    assert seed.pr_labels_of(50) == ["keep-me", "ci"]


@pytest.mark.parametrize("extra", [("--label", "ci", "--label", "keep-me"),
                                   ("--label", "CI", "--label", "Keep-Me")],
                         ids=["same-casing", "other-casing"])
def test_a_rerun_repeats_every_write_adding_no_label_twice(tmp_path, root, recorded, seed,
                                                           capsys, extra):
    recorded.pr_labels(50, "keep-me", "ci")

    assert pr_open(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), *extra) == 0

    assert capsys.readouterr() == ("50\n", "")
    assert seed.pr_labels_of(50) == ["keep-me", "ci"]


@pytest.mark.parametrize("pr_base, flow_base, line, warned", [
    ("uat", "main", "Refs #16", "uat, not the flow's base main"),
    ("", "main", "Closes #16", None),
    ("main", "uat", "Closes #16", "main, not the flow's base uat"),
], ids=["retargeted", "empty-base", "converse"])
def test_the_restart_s_issue_line_follows_the_recorded_pr_s_base(
        tmp_path, root, recorded, seed, capsys, pr_base, flow_base, line, warned):
    flow(root, pr=50, base=flow_base)
    recorded.pr(50, "open", FLOW_BRANCH, pr_base)

    assert pr_open(tmp_path, recorded, checkout_git(root, FLOW_BRANCH)) == 0

    warning = "" if warned is None else (
        "orch: PR #50 targets %s - its issue line follows the PR's base\n" % warned)
    assert capsys.readouterr() == ("50\n", warning)
    assert seed.pr_body_of(50) == line + "\n\n" + COMPLETE_BODY


@pytest.mark.parametrize("state", ["closed", "merged"])
def test_a_recorded_pr_that_is_not_open_is_refused_untouched(tmp_path, root, recorded, seed,
                                                             capsys, state):
    recorded.pr(50, state, FLOW_BRANCH, "uat")
    recorded.pr_body(50, "untouched")

    assert open_outcome(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), capsys,
                        env=CLAUDE) == (
        1, "", "orch: PR #50, recorded in state, is %s, not open - no PR was opened or"
        " updated\n" % state.upper())
    assert seed.pr_numbers() == [50]
    assert seed.pr_body_of(50) == "untouched"


def test_a_recorded_pr_on_another_branch_is_refused(tmp_path, root, recorded, seed, capsys):
    recorded.pr(50, "open", "some-other-branch", "main")

    assert open_outcome(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), capsys) == (
        1, "", "orch: PR #50, recorded in state, is on branch some-other-branch, not the flow's"
        " branch %s - no PR was opened or updated\n" % FLOW_BRANCH)
    assert seed.pr_numbers() == [50]


def test_a_recorded_pr_both_closed_and_on_another_branch_is_refused_as_not_open(
        tmp_path, root, recorded, capsys):
    recorded.pr(50, "closed", "some-other-branch", "main")

    assert open_outcome(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), capsys) == (
        1, "", "orch: PR #50, recorded in state, is CLOSED, not open - no PR was opened or"
        " updated\n")


def test_a_recorded_pr_github_cannot_read_dies_relaying_gh(tmp_path, root, recorded, capsys):
    recorded.fail("adapter_pr_state_refs", GH_502)

    assert open_outcome(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), capsys) == (
        1, "", "orch: gh could not read PR #50, recorded in state: HTTP 502: Bad Gateway\n")


def test_a_recorded_pr_is_checked_with_one_read(tmp_path, root, recorded, seed, capsys):
    one_combined_read(recorded)

    assert pr_open(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), title="New title") == 0

    assert capsys.readouterr() == ("50\n", "")
    assert seed.pr_title_of(50) == "New title"


def test_a_rejected_push_on_restart_leaves_the_pr_unwritten(tmp_path, root, recorded, seed,
                                                            capsys):
    assert open_outcome(tmp_path, recorded, checkout_git(root, FLOW_BRANCH, rejected=True),
                        capsys, "--label", "other", title="Rejected title") == (
        1, "", "orch: could not push branch %s to origin - PR #50 was not updated: %s\n"
        % (FLOW_BRANCH, REJECTED % (FLOW_BRANCH, FLOW_BRANCH)))
    assert (seed.pr_title_of(50), seed.pr_body_of(50), seed.pr_labels_of(50)) == (
        "old title", "old body", ["keep-me"])


@pytest.mark.parametrize("operation, message", WRITE_FAILURES + [
    pytest.param("adapter_pr_labels", "gh could not read the labels of PR #50: HTTP 502: Bad"
                 " Gateway - already written: the title, the body", id="labels-read"),
    pytest.param("adapter_pr_label_add", "gh could not add the label 'other' to PR #50: HTTP"
                 " 502: Bad Gateway - already written: the title, the body", id="label-add"),
])
def test_a_failed_write_on_restart_names_it_and_the_writes_that_landed(
        tmp_path, root, recorded, store, capsys, operation, message):
    recorded.fail(operation, GH_502)

    assert open_outcome(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), capsys,
                        "--label", "other", env=CLAUDE, title="Third title") == (
        1, "", "orch: %s\n" % message)


def test_a_second_failed_label_names_the_label_that_landed(tmp_path, root, recorded, capsys):
    recorded.fail_after("adapter_pr_label_add", 1, GH_502)

    assert open_outcome(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), capsys,
                        "--label", "one", "--label", "two") == (
        1, "", "orch: gh could not add the label 'two' to PR #50: HTTP 502: Bad Gateway"
        " - already written: the title, the body, the label 'one'\n")


def test_a_recorded_pr_is_updated_without_listing_the_branch_s_open_prs(tmp_path, root, recorded,
                                                                       seed, capsys):
    recorded.fail("adapter_prs_open", GH_502)

    assert pr_open(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), title="New title") == 0

    assert capsys.readouterr() == ("50\n", "")
    assert seed.pr_title_of(50) == "New title"


def test_a_recorded_pr_that_is_no_plain_number_is_named_as_recorded(tmp_path, root, recorded,
                                                                     seed, capsys):
    flow(root, pr="x50")

    assert open_outcome(tmp_path, recorded, checkout_git(root, FLOW_BRANCH), capsys) == (
        1, "", "orch: gh could not read PR #x50, recorded in state: GraphQL: Could not"
        " resolve to a PullRequest with the number of x50. (repository.pullRequest)\n")
    assert (seed.pr_title_of(50), seed.pr_body_of(50)) == ("old title", "old body")


def test_a_restart_on_a_recorded_pr_with_leading_zeros_prints_it_without_them(
        tmp_path, root, github, seed, capsys):
    flow(root, pr="007")
    github.pr(7, "open", FLOW_BRANCH, "main")

    assert pr_open(tmp_path, github, checkout_git(root, FLOW_BRANCH), title="New title") == 0

    assert capsys.readouterr() == ("7\n", "")
    assert seed.pr_title_of(7) == "New title"


# --- pr open: an open PR state does not record (#5883) ------------------------------

# The line a run that found the branch's open PR prints, given its number.
FOUND = ("orch: PR #%d is open on branch " + FLOW_BRANCH + " but was not recorded in state - it"
         " is updated rather than a second one opened, and is now recorded in state\n")


@pytest.fixture
def unrecorded(root, github):
    """old_pr's PR #50 from FLOW_BRANCH, that the flow's state does not
    record."""
    flow(root)
    return old_pr(github, FLOW_BRANCH)


@pytest.mark.parametrize("marker", [None, "50"], ids=["unmarked", "marked-on-the-branch"])
def test_an_open_pr_state_does_not_record_is_recorded_and_updated_opening_none(
        tmp_path, root, unrecorded, seed, capsys, marker):
    config = {} if marker is None else {"branch.%s.orchestrator-pr" % FLOW_BRANCH: marker}
    git = checkout_git(root, FLOW_BRANCH, local_config=config)

    assert pr_open(tmp_path, unrecorded, git, "--label", "ci", title="New title") == 0

    assert capsys.readouterr() == ("50\n", FOUND % 50)
    assert (seed.pr_numbers(), recorded_pr(root), marker_of(git, FLOW_BRANCH)) == ([50], 50, "50")
    assert (seed.pr_title_of(50), seed.pr_body_of(50), seed.pr_labels_of(50)) == (
        "New title", "Closes #16\n\n" + COMPLETE_BODY, ["keep-me", "ci"])


def test_a_fork_s_open_pr_from_the_branch_is_ignored_and_a_pr_opened(tmp_path, root, unrecorded,
                                                                      seed, capsys):
    unrecorded.pr_cross(50)
    git = checkout_git(root, FLOW_BRANCH)

    assert pr_open(tmp_path, unrecorded, git) == 0

    assert capsys.readouterr() == (
        "23\n", "orch: ignored 1 PR(s) from forks for %s\n" % FLOW_BRANCH)
    assert (seed.pr_numbers(), recorded_pr(root), marker_of(git, FLOW_BRANCH)) == (
        [23, 50], 23, "23")
    assert seed.pr_body_of(50) == "old body"


@pytest.mark.parametrize("seeding, message", listing_failures(FLOW_BRANCH))
def test_a_listing_github_cannot_answer_dies_pushing_opening_and_recording_nothing(
        tmp_path, root, unrecorded, seed, capsys, seeding, message):
    seeding(unrecorded)
    before = state_json(root).read_text()
    git = checkout_git(root, FLOW_BRANCH, rejected=True)

    assert open_outcome(tmp_path, unrecorded, git, capsys) == (1, "", "orch: %s\n" % message)
    assert (seed.pr_numbers(), seed.pr_body_of(50), marker_of(git, FLOW_BRANCH)) == (
        [50], "old body", None)
    assert state_json(root).read_text() == before


@pytest.mark.parametrize("operation, message", WRITE_FAILURES)
def test_a_failed_write_to_a_found_pr_dies_naming_it_the_pr_still_recorded(
        tmp_path, root, unrecorded, capsys, operation, message):
    unrecorded.fail(operation, GH_502)
    git = checkout_git(root, FLOW_BRANCH)

    assert open_outcome(tmp_path, unrecorded, git, capsys, title="New title") == (
        1, "", FOUND % 50 + "orch: %s\n" % message)
    assert (recorded_pr(root), marker_of(git, FLOW_BRANCH)) == (50, "50")


def test_a_found_pr_github_cannot_read_dies_pushing_nothing_the_pr_still_recorded(
        tmp_path, root, unrecorded, seed, capsys):
    unrecorded.fail("adapter_pr_state_refs", GH_502)
    git = checkout_git(root, FLOW_BRANCH, rejected=True)

    assert open_outcome(tmp_path, unrecorded, git, capsys, title="New title") == (
        1, "", FOUND % 50 + "orch: gh could not read PR #50, recorded in state: HTTP 502: Bad"
        " Gateway\n")
    assert (recorded_pr(root), marker_of(git, FLOW_BRANCH)) == (50, "50")
    assert (seed.pr_title_of(50), seed.pr_body_of(50)) == ("old title", "old body")


def test_a_failed_branch_record_of_a_found_pr_warns_and_goes_on(tmp_path, root, unrecorded,
                                                                seed, capsys):
    key = "branch.%s.orchestrator-pr" % FLOW_BRANCH
    git = checkout_git(root, FLOW_BRANCH, config_write_fails=[("local", key)])

    assert pr_open(tmp_path, unrecorded, git, title="New title") == 0

    assert capsys.readouterr() == (
        "50\n", "error: could not lock config file .git/config: File exists\n"
        "orch: could not record PR #50 on branch %s - it counts as busy until you switch off"
        " it\n" % FLOW_BRANCH + FOUND % 50)
    assert (recorded_pr(root), seed.pr_title_of(50)) == (50, "New title")


def test_a_failed_state_write_of_a_found_pr_dies_before_the_push_the_branch_recording_it(
        tmp_path, root, unrecorded, seed, capsys):
    state = state_json(root)
    git = checkout_git(root, FLOW_BRANCH, rejected=True)

    with read_only(state.parent):
        assert open_outcome(tmp_path, unrecorded, git, capsys, title="New title") == (
            1, "", "orch: could not record pr in %s - the flow is unchanged\n" % state)
    assert (recorded_pr(root), marker_of(git, FLOW_BRANCH)) == (None, "50")
    assert (seed.pr_title_of(50), seed.pr_body_of(50)) == ("old title", "old body")


def test_a_found_pr_into_another_base_gets_its_own_base_s_issue_line_and_the_warning(
        tmp_path, root, unrecorded, seed, capsys):
    unrecorded.pr(50, "open", FLOW_BRANCH, "uat")

    assert pr_open(tmp_path, unrecorded, checkout_git(root, FLOW_BRANCH)) == 0

    assert capsys.readouterr() == ("50\n", FOUND % 50 + "orch: PR #50 targets uat, not the"
                                   " flow's base main - its issue line follows the PR's base\n")
    assert seed.pr_body_of(50) == "Refs #16\n\n" + COMPLETE_BODY


# --- pr publish: an open PR on the current branch (#5883) ---------------------------

# The line a publish that found the branch's open PR prints, given its number.
PUBLISH_FOUND = ("orch: PR #%d is open on branch " + QUICK_BRANCH + " - it is updated rather"
                 " than a second one opened\n")


@pytest.fixture
def published(github):
    """old_pr's PR #50 from QUICK_BRANCH, ready."""
    return old_pr(github, QUICK_BRANCH)


def published_pr(seed):
    """PR #50's title, body, labels and draft state, as the fake holds them."""
    return seed.pr_title_of(50), seed.pr_body_of(50), seed.pr_labels_of(50), seed.draft_of(50)


def test_publish_updates_the_open_pr_on_its_branch_opening_none(tmp_path, root, published, seed,
                                                                 capsys):
    git = checkout_git(root, QUICK_BRANCH)

    assert orch_pr(published, git, "publish", "16", "New title", body_file(tmp_path), "--label",
                   "ci") == 0

    assert capsys.readouterr() == ("50\n", PUBLISH_FOUND % 50)
    assert (seed.pr_numbers(), marker_of(git, QUICK_BRANCH)) == ([50], "50")
    assert published_pr(seed) == (
        "New title", "Closes #16\n\n" + COMPLETE_BODY, ["keep-me", "ci"], False)
    assert not state_json(root).exists()


def test_publish_finds_and_checks_the_open_pr_with_one_listing_and_one_read(
        tmp_path, root, published, seed, capsys):
    one_combined_read(published)
    published.fail_after("adapter_prs_open", 1, GH_502)

    assert publish(tmp_path, published, checkout_git(root, QUICK_BRANCH)) == 0

    assert capsys.readouterr() == ("50\n", PUBLISH_FOUND % 50)
    assert seed.pr_body_of(50) == "Closes #16\n\n" + COMPLETE_BODY


@pytest.mark.parametrize("extra", [(), ("--draft",)], ids=["ready", "draft"])
def test_publish_s_found_pr_github_cannot_read_dies_unwritten_the_branch_recording_it(
        tmp_path, root, published, seed, capsys, extra):
    published.fail("adapter_pr_state_refs", GH_502)
    git = checkout_git(root, QUICK_BRANCH, rejected=True)

    assert publish_outcome(tmp_path, published, git, capsys, "--label", "ci", *extra) == (
        1, "", PUBLISH_FOUND % 50 + "orch: gh could not read PR #50, open on its branch: HTTP"
        " 502: Bad Gateway\n")
    assert published_pr(seed) == ("old title", "old body", ["keep-me"], False)
    assert marker_of(git, QUICK_BRANCH) == "50"


def test_publish_s_found_pr_into_another_base_follows_that_base_naming_the_recorded_one(
        tmp_path, root, published, seed, capsys):
    git = checkout_git(root, QUICK_BRANCH,
                       local_config={"branch.%s.orchestrator-base" % QUICK_BRANCH: "uat"})

    assert publish(tmp_path, published, git) == 0

    assert capsys.readouterr() == ("50\n", PUBLISH_FOUND % 50 + "orch: PR #50 targets main, not"
                                   " the branch's recorded base uat - its issue line follows"
                                   " the PR's base\n")
    assert seed.pr_body_of(50) == "Closes #16\n\n" + COMPLETE_BODY


def test_publish_draft_turns_a_ready_pr_it_finds_back_into_a_draft(tmp_path, root, published,
                                                                   seed, capsys):
    assert publish(tmp_path, published, checkout_git(root, QUICK_BRANCH), "--draft") == 0

    assert capsys.readouterr() == ("50\n", PUBLISH_FOUND % 50)
    assert seed.draft_of(50)


def test_a_failed_draft_turn_dies_naming_the_pr_before_the_push_the_branch_recording_it(
        tmp_path, root, published, seed, capsys):
    published.fail("adapter_pr_draft", GH_502)
    git = checkout_git(root, QUICK_BRANCH, rejected=True)

    assert publish_outcome(tmp_path, published, git, capsys, "--draft") == (
        1, "", PUBLISH_FOUND % 50 + "orch: gh could not turn PR #50 into a draft: HTTP 502: Bad"
        " Gateway - PR #50 was not updated\n")
    assert published_pr(seed) == ("old title", "old body", ["keep-me"], False)
    assert marker_of(git, QUICK_BRANCH) == "50"


@pytest.mark.parametrize("operation, message", WRITE_FAILURES)
def test_a_failed_write_to_publish_s_found_pr_dies_naming_it_the_branch_recording_it(
        tmp_path, root, published, seed, capsys, operation, message):
    published.fail(operation, GH_502)
    git = checkout_git(root, QUICK_BRANCH)

    assert publish_outcome(tmp_path, published, git, capsys, "--draft") == (
        1, "", PUBLISH_FOUND % 50 + "orch: %s\n" % message)
    assert (marker_of(git, QUICK_BRANCH), seed.draft_of(50)) == ("50", True)


def test_a_rejected_push_dies_before_any_write_to_publish_s_found_pr_left_a_draft(
        tmp_path, root, published, seed, capsys):
    git = checkout_git(root, QUICK_BRANCH, rejected=True)

    assert publish_outcome(tmp_path, published, git, capsys, "--draft") == (
        1, "", PUBLISH_FOUND % 50 + "orch: could not push branch %s to origin - PR #50 was not"
        " updated: %s\n" % (QUICK_BRANCH, REJECTED % (QUICK_BRANCH, QUICK_BRANCH)))
    assert published_pr(seed) == ("old title", "old body", ["keep-me"], True)
    assert marker_of(git, QUICK_BRANCH) == "50"


def test_publish_without_draft_leaves_a_draft_it_finds_a_draft_naming_pr_ready(
        tmp_path, root, published, seed, capsys):
    published.pr_draft(50)

    assert publish(tmp_path, published, checkout_git(root, QUICK_BRANCH)) == 0

    assert capsys.readouterr() == ("50\n", PUBLISH_FOUND % 50 + "orch: PR #50 is a draft and"
                                   " stays one - pr publish never marks a PR ready; mark it"
                                   " ready with orch.sh pr ready\n")
    assert seed.draft_of(50)


@pytest.mark.parametrize("seeding, message", listing_failures(QUICK_BRANCH))
def test_a_listing_github_cannot_answer_dies_publishing_and_recording_nothing(
        tmp_path, root, published, seed, capsys, seeding, message):
    seeding(published)
    git = checkout_git(root, QUICK_BRANCH, rejected=True)

    assert publish_outcome(tmp_path, published, git, capsys) == (1, "", "orch: %s\n" % message)
    assert (seed.pr_numbers(), seed.pr_body_of(50), marker_of(git, QUICK_BRANCH)) == (
        [50], "old body", None)


# --- a body file gone when it is read again after the push -------------------------


def body_gone_at_push(git, path):
    """<git>, whose push removes the body file at <path> once it lands: the
    file is gone when pr open or pr publish reads it again after the push."""
    push = git.push_set_upstream

    def push_then_remove(remote, ref):
        failure = push(remote, ref)
        os.remove(path)
        return failure

    git.push_set_upstream = push_then_remove
    return git


@pytest.mark.parametrize("verb, branch", [(("open",), FLOW_BRANCH),
                                          (("publish", "16"), QUICK_BRANCH)],
                         ids=["open", "publish"])
def test_a_body_file_gone_after_the_push_dies_opening_no_pr(
        tmp_path, root, github, seed, capsys, verb, branch):
    flow(root)
    path = body_file(tmp_path)
    git = body_gone_at_push(checkout_git(root, branch), path)

    assert outcome(capsys, lambda: orch_pr(github, git, *verb, "Title", path)) == (
        1, "", "orch: could not write the PR body from %s - no PR was opened\n" % path)
    assert (seed.pr_numbers(), marker_of(git, branch)) == ([], None)


@pytest.mark.parametrize("verb, branch, warned", [
    (("open",), FLOW_BRANCH, ""),
    (("publish", "16"), QUICK_BRANCH, PUBLISH_FOUND % 50),
], ids=["open", "publish"])
def test_a_body_file_gone_after_the_push_dies_leaving_the_pr_not_updated(
        tmp_path, root, github, seed, capsys, verb, branch, warned):
    flow(root, pr=50)
    old_pr(github, branch)
    path = body_file(tmp_path)
    git = body_gone_at_push(checkout_git(root, branch), path)

    assert outcome(capsys, lambda: orch_pr(github, git, *verb, "New title", path)) == (
        1, "", warned + "orch: could not write the PR body from %s - PR #50 was not updated\n"
        % path)
    assert (seed.pr_numbers(), seed.pr_title_of(50), seed.pr_body_of(50)) == (
        [50], "old title", "old body")
