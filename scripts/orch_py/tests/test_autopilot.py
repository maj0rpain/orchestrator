"""The autopilot noun's core, run in-process through autopilot.run in a
FakeGit checkout under tmp_path, its git config the FakeGit's, against the
gh fake on a tmp_path store: the verb dispatch, the usage refusals of
`settings`, `start`, `watch` and `candidates`, and the unknown-op refusal; the
settings verbs (`settings`, `show`) with their defaults, sources and refusals,
the model and effort among them checked by the agent module in process;
`active`; the plan reads (`rounds`, `budget`); `start`; and `candidates`.
Ported from the bash autopilot sections that held them - autopilot, autopilot
rounds, budget and start, and autopilot candidates - save the cases of
orch.autopilot's departures from bash, which have no bash original, among
them `start`'s on an issue with open blockers (its third line, its loop
refusal and its failed blocker read) and on a closed issue, and the
` waits ` ending of a `candidates` line. Every case but `active`'s
runs in Claude Code's plain session; `active` alone is run with ORCH_AUTOPILOT
set, as well as unset."""
from __future__ import annotations


import pytest

from conftest import (CLAUDE, FOREIGN_PARENT_NONE, GH_502, died_of, flow_state, hold_flow,
                      labels_doc, orch_autopilot, readable_once, snapshot, unreadable, write,
                      write_labels_doc)
from orch import autopilot
from orch.cli import run_context
from orch.gh_fake import FakeGh
from orch.git_fake import FakeGit
from orch.phases import handoff_sections

ORIGIN = "https://github.com/o/r.git"
VERBS = ("show|settings|active|rounds|budget|start|candidates|tick|watch|run|ask|answer|reenter"
         "|questions|reply|resume|sync|sync-finish|sync-dropped|sync-fail|merge|merge-candidates")


def checkout(root, local=None, global_=None, origin=ORIGIN, config_read_fails=()):
    """A FakeGit checkout at <root>, origin <origin> (none when None), its
    local and global git config <local> and <global_>, git unable to read
    the config of each scope in <config_read_fails>."""
    remotes = {} if origin is None else {"origin": origin}
    return FakeGit(remotes, toplevel=str(root), local_config=local, global_config=global_,
                   config_read_fails=config_read_fails)


# --- dispatch -------------------------------------------------------------------


@pytest.mark.parametrize("op", ["bogus", ""])
def test_an_unknown_op_is_refused_listing_every_verb(root, seed, capsys, op):
    code = orch_autopilot(seed, checkout(root), CLAUDE, *([op] if op else []))

    assert (code, capsys.readouterr()) == (
        1, ("", "orch: unknown autopilot op: %s (want %s)\n" % (op or "<none>", VERBS)))


# Representative argument refusals: zero-arg, under-arity, over-arity, and watch shape errors.
USAGES = [
    (["settings", "x"], "usage: orch.sh autopilot settings"),
    (["start", "7"], "usage: orch.sh autopilot start <issue> <plan-file>"),
    (["start", "7", "p", "x"], "usage: orch.sh autopilot start <issue> <plan-file>"),
    (["watch", "--every"], "usage: orch.sh autopilot watch [--every <seconds>]"),
    (["watch", "--every", "0"], "--every must be a positive whole number of seconds, got: 0"),
]


@pytest.mark.parametrize("argv,usage", USAGES, ids=[" ".join(a) for a, _ in USAGES])
def test_each_verb_refuses_arguments_it_does_not_take_with_its_usage_line(
        root, seed, store, capsys, argv, usage):
    before = snapshot(store)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, *argv), capsys.readouterr()) == (
        1, ("", "orch: %s\n" % usage))
    assert snapshot(store) == before


# --- settings, show and active ----------------------------------------------------

# The setting names, in the order show prints them.
SETTING_NAMES = ["permission-mode", "cap", "handle", "rounds", "budget", "model", "effort",
                 "auto-sync", "github-reserve", "base-breakage", "merge-batch"]


def test_settings_prints_the_setting_names_in_order_with_nothing_set(root, seed, capsys):
    assert (orch_autopilot(seed, checkout(root), CLAUDE, "settings"), capsys.readouterr()) == (
        0, ("".join(name + "\n" for name in SETTING_NAMES), ""))


def key(name):
    return "orchestrator.autopilot." + name


def shown(name, value, source):
    return "orchestrator.autopilot.%s %s (%s)\n" % (name, value, source)


def test_show_prints_every_setting_s_default_with_nothing_set(root, seed, capsys):
    assert (orch_autopilot(seed, checkout(root), CLAUDE, "show"),
            capsys.readouterr()) == (0, ("".join([
        shown("permission-mode", "(none)", "unset"),
        shown("cap", "3", "default"),
        shown("handle", "o", "default"),
        shown("rounds", "2", "default"),
        shown("budget", "3", "default"),
        shown("model", "(none)", "unset"),
        shown("effort", "(none)", "unset"),
        shown("auto-sync", "true", "default"),
        shown("github-reserve", "20", "default"),
        shown("base-breakage", "file", "default"),
        shown("merge-batch", "20", "default"),
    ]), ""))


def test_show_prints_set_values_with_their_source_the_integers_plain(root, seed, capsys):
    local = {key("permission-mode"): "acceptEdits", key("cap"): "05", key("handle"): "octo",
             key("rounds"): "4", key("budget"): "7", key("model"): "opus",
             key("auto-sync"): "false", key("github-reserve"): "099",
             key("base-breakage"): "off", key("merge-batch"): "001"}
    global_ = {key("effort"): "inherit", key("cap"): "9", key("rounds"): "8"}

    assert (orch_autopilot(seed, checkout(root, local, global_), CLAUDE, "show"),
            capsys.readouterr()) == (
        0, ("".join([
            shown("permission-mode", "acceptEdits", "local"),
            shown("cap", "5", "local"),
            shown("handle", "octo", "local"),
            shown("rounds", "4", "local"),
            shown("budget", "7", "local"),
            shown("model", "opus", "local"),
            shown("effort", "inherit", "global"),
            shown("auto-sync", "false", "local"),
            shown("github-reserve", "99", "local"),
            shown("base-breakage", "off", "local"),
            shown("merge-batch", "1", "local"),
        ]), ""))


@pytest.mark.parametrize("env,origin,owner", [
    (dict(CLAUDE, GH_REPO="acme/widgets"), ORIGIN, "acme"),
    (CLAUDE, "git@ghe.example.com:corp/widgets.git", "corp"),
], ids=["GH_REPO", "host-qualified origin"])
def test_the_handle_defaults_to_the_owner_of_the_repo_the_pin_resolves(
        root, seed, capsys, env, origin, owner):
    orch_autopilot(seed, checkout(root, origin=origin), env, "show")

    assert shown("handle", owner, "default") in capsys.readouterr().out


def test_with_no_repo_an_unset_handle_dies_with_the_remedy_and_its_own_fix(
        root, seed, capsys):
    assert (orch_autopilot(seed, checkout(root, origin=None), CLAUDE, "show"),
            capsys.readouterr().err) == (
        1, "orch: no GitHub repo to work on: origin is missing or not a GitHub owner/name - set"
           " GH_REPO=<owner>/<repo> (the handle defaults to the repo's owner; or git config"
           " orchestrator.autopilot.handle <handle>)\n")


def test_with_no_repo_a_set_handle_resolves_nothing(root, seed, capsys):
    git = checkout(root, {key("handle"): "octo"}, origin=None)

    assert orch_autopilot(seed, git, CLAUDE, "show") == 0
    assert shown("handle", "octo", "local") in capsys.readouterr().out


MODES = "default|acceptEdits|plan|dontAsk|bypassPermissions"
REFUSED = [
    ("permission-mode", "yolo", "not a permission mode (want %s)" % MODES),
    ("cap", "0", "it must be a positive integer (git config orchestrator.autopilot.cap <n>)"),
    ("auto-sync", "yes", "it must be true or false"
                         " (git config orchestrator.autopilot.auto-sync true|false)"),
    ("github-reserve", "100", "it must be an integer from 0 to 99"
                              " (git config orchestrator.autopilot.github-reserve <n>)"),
    ("base-breakage", "on", "it must be off, file or fix"
                            " (git config orchestrator.autopilot.base-breakage off|file|fix)"),
    *[("merge-batch", value, "it must be an integer from 1 to 100"
                             " (git config orchestrator.autopilot.merge-batch <n>)")
      for value in ("0", "101", "many")],
    ("model", "gpt", "not an allowed model (want sonnet|opus|haiku|fable|inherit)"),
    ("effort", "extreme", "not an allowed effort (want low|medium|high|xhigh|max|inherit)"),
]


@pytest.mark.parametrize("name,value,why", REFUSED, ids=["%s=%s" % r[:2] for r in REFUSED])
def test_show_dies_on_a_value_out_of_range_naming_the_key_and_the_value(
        root, seed, capsys, name, value, why):
    git = checkout(root, {key("permission-mode"): "plan", key(name): value})

    code, out, err = died_of(capsys, lambda: autopilot.run(
        ["show"], run_context(git, CLAUDE, str(root)), gh=FakeGh(seed.store, CLAUDE)))

    assert (code, err) == (1, "orch: orchestrator.autopilot.%s is %s - %s\n" % (name, value, why))
    assert [line.split(" ")[0] for line in out.splitlines()] == [
        key(before) for before in SETTING_NAMES[:SETTING_NAMES.index(name)]]


def test_show_dies_where_git_cannot_read_the_local_config(root, seed, capsys):
    git = checkout(root, {key("cap"): "5"}, config_read_fails={"local"})

    assert (orch_autopilot(seed, git, CLAUDE, "show"), capsys.readouterr()) == (
        1, ("", "orch: cannot read local git config\n"))


def test_show_dies_where_git_cannot_read_the_global_config_at_a_key_local_lacks(
        root, seed, capsys):
    git = checkout(root, {key("permission-mode"): "plan"}, {key("cap"): "5"},
                   config_read_fails={"global"})

    assert (orch_autopilot(seed, git, CLAUDE, "show"), capsys.readouterr()) == (
        1, (shown("permission-mode", "plan", "local"), "orch: cannot read global git config\n"))


def test_show_reads_every_key_local_holds_while_git_cannot_read_the_global_config(
        root, seed, capsys):
    local = {key("permission-mode"): "plan", key("cap"): "4", key("handle"): "octo",
             key("rounds"): "2", key("budget"): "6", key("model"): "opus",
             key("effort"): "high", key("auto-sync"): "false", key("github-reserve"): "10",
             key("base-breakage"): "fix", key("merge-batch"): "100"}
    git = checkout(root, local, config_read_fails={"global"})

    assert (orch_autopilot(seed, git, CLAUDE, "show"), capsys.readouterr()) == (
        0, ("".join([
            shown("permission-mode", "plan", "local"),
            shown("cap", "4", "local"),
            shown("handle", "octo", "local"),
            shown("rounds", "2", "local"),
            shown("budget", "6", "local"),
            shown("model", "opus", "local"),
            shown("effort", "high", "local"),
            shown("auto-sync", "false", "local"),
            shown("github-reserve", "10", "local"),
            shown("base-breakage", "fix", "local"),
            shown("merge-batch", "100", "local"),
        ]), ""))


@pytest.mark.parametrize("env,code", [
    ({"ORCH_AUTOPILOT": "1"}, 0),
    ({}, 1),
    ({"ORCH_AUTOPILOT": "0"}, 1),
], ids=["ORCH_AUTOPILOT=1", "unset", "ORCH_AUTOPILOT=0"])
def test_active_exits_0_in_an_autopilot_session_alone_printing_nothing(
        root, seed, capsys, env, code):
    assert (orch_autopilot(seed, checkout(root), env, "active"),
            capsys.readouterr()) == (code, ("", ""))


# --- rounds and budget ---------------------------------------------------------


def plan_text(block=None):
    """A complete plan handoff, every required section a placeholder, with the
    `## Autopilot` block's body <block> when one is given."""
    sections = handoff_sections("01-plan.md") + ("Host fallbacks",)
    text = "".join("## %s\nPlaceholder for %s.\n\n" % (s, s) for s in sections)
    return text if block is None else text + "## Autopilot\n\n%s\n" % block


def plan_comment(seed, n, block):
    """Issue #n's next comment: a plan comment whose block's body is
    <block>."""
    seed.comment(n, "alice", "2026-01-01T00:00:00Z",
                 "<!-- orch:handoff 01-plan -->\n" + plan_text(block), "OWNER")


@pytest.fixture
def planned(root, seed):
    """A flow on issue #7, which is open and ready."""
    flow_state(root, "spec", 7)
    seed.issue(7, "open", "ready-for-agent")


def test_rounds_and_budget_print_the_newest_plan_comment_s_values(
        root, seed, capsys, planned):
    plan_comment(seed, 7, "Rounds: 4\nBudget: 5")
    plan_comment(seed, 7, "Rounds: 06\nBudget:  5  ")
    git = checkout(root)

    assert (orch_autopilot(seed, git, CLAUDE, "rounds"), capsys.readouterr()) == (0, ("6\n", ""))
    assert (orch_autopilot(seed, git, CLAUDE, "budget"), capsys.readouterr()) == (0, ("5\n", ""))


def test_rounds_prints_the_value_of_a_plan_comment_edited_on_the_web(
        root, seed, capsys, planned):
    seed.comment(7, "alice", "2026-01-01T00:00:00Z",
                 ("<!-- orch:handoff 01-plan -->\n" + plan_text("Rounds: 3\nBudget: 5"))
                 .replace("\n", "\r\n"), "OWNER")

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "rounds"), capsys.readouterr()) == (
        0, ("3\n", ""))


def test_rounds_with_no_plan_comment_dies_naming_it(root, seed, capsys, planned):
    assert (orch_autopilot(seed, checkout(root), CLAUDE, "rounds"), capsys.readouterr()) == (
        1, ("", "orch: issue #7 has no 01-plan handoff comment\n"))


@pytest.mark.parametrize("block", [
    None, "Rounds: 0\nBudget: 5", "Rounds: 3\nRounds: 4\nBudget: 5"],
    ids=["no block", "zero", "repeated"])
def test_rounds_dies_on_a_block_with_no_valid_rounds_line(
        root, seed, capsys, planned, block):
    plan_comment(seed, 7, block)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "rounds"), capsys.readouterr()) == (
        1, ("", "orch: issue #7's plan comment has no valid ## Autopilot Rounds line\n"))


def test_a_failed_comments_read_dies_with_gh_s_reason(root, seed, capsys, planned):
    seed.fail("adapter_issue_comments", GH_502)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "budget"), capsys.readouterr()) == (
        1, ("", "orch: gh could not read the comments of issue #7: HTTP 502: Bad Gateway\n"))


def test_rounds_with_no_issue_recorded_dies_before_any_read(root, seed, capsys):
    flow_state(root, "spec", None)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "rounds"), capsys.readouterr()) == (
        1, ("", "orch: no issue recorded in state - the spec phase must publish one first\n"))
    assert seed.comment_reads() == 0


# --- start -------------------------------------------------------------------------

PLAN_MARKER = "<!-- orch:handoff 01-plan -->\n"


@pytest.fixture
def plan(tmp_path):
    """A valid plan file holding an `## Autopilot` block: its path."""
    path = tmp_path / "01-plan.md"
    path.write_text(plan_text("Rounds: 4\nBudget: 5"))
    return path


def test_start_posts_the_plan_comment_then_adds_the_first_phase_label(
        root, seed, capsys, plan):
    seed.issue(7, "open", "ready-for-agent")

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)),
            capsys.readouterr()) == (
        0, ("posted the plan comment on issue #7: https://github.com/o/r/issues/7#issuecomment-1\n"
            "added orch:spec to issue #7\n", ""))
    assert seed.comments_of(7) == [PLAN_MARKER + plan.read_text()]
    assert seed.labels_of(7) == ["ready-for-agent", "orch:spec"]


def test_start_posts_the_plan_it_checked_though_its_file_is_unreadable_after(
        root, seed, plan, monkeypatch):
    seed.issue(7, "open", "ready-for-agent")
    checked = plan.read_text()
    readable_once(monkeypatch, str(plan))

    assert orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)) == 0
    assert seed.comments_of(7) == [PLAN_MARKER + checked]
    assert seed.labels_of(7) == ["ready-for-agent", "orch:spec"]


def test_start_with_no_url_from_gh_ends_its_first_line_at_the_issue(
        root, seed, capsys, plan):
    seed.issue(13, "open", "ready-for-agent")
    seed.no_comment_url()

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "13", str(plan)),
            capsys.readouterr()) == (
        0, ("posted the plan comment on issue #13\nadded orch:spec to issue #13\n", ""))


@pytest.mark.parametrize("issue,state,labels,message", [
    ("8", "open", (), "issue #8 does not carry the 'ready-for-agent' label - an autopilot flow"
                      " starts from a ready issue"),
    ("9", "open", ("ready-for-agent", "orch:review"),
     "issue #9 already carries the phase label orch:review - it is already an autopilot flow"),
    ("10", "closed", ("ready-for-agent",), "issue #10 is closed"),
    ("11", "closed", (), "issue #11 is closed"),
    ("12", "closed", ("ready-for-agent", "orch:review"), "issue #12 is closed"),
], ids=["not ready", "already started", "closed", "closed and not ready",
        "closed and already started"])
def test_start_refuses_an_issue_that_is_closed_not_ready_or_already_started_writing_nothing(
        root, seed, store, capsys, plan, issue, state, labels, message):
    seed.issue(int(issue), state, *labels)
    before = snapshot(store)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", issue, str(plan)),
            capsys.readouterr()) == (
        1, ("", "orch: %s\n" % message))
    assert snapshot(store) == before


def test_start_names_the_ready_label_in_the_repo_s_own_words(root, seed, capsys, plan):
    write_labels_doc(root, labels_doc(("ready-for-agent", "agent-ok")))
    seed.issue(7, "open", "agent-ok")

    assert orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)) == 0
    assert capsys.readouterr().out.endswith("added orch:spec to issue #7\n")


def test_start_on_a_failed_issue_read_dies_in_one_line_with_gh_s_reason(
        root, seed, capsys, plan):
    seed.issue(9, "open", "ready-for-agent")
    seed.fail("adapter_issue_state_labels", GH_502)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "9", str(plan)),
            capsys.readouterr()) == (
        1, ("", "orch: gh could not read issue #9: HTTP 502: Bad Gateway\n"))


@pytest.mark.parametrize("state,stderr", [
    ("open", "FAIL  missing section: ## Autopilot\n"
             "orch: plan {bad} is not valid - nothing posted\n"),
    ("closed", "orch: issue #9 is closed\n"),
], ids=["open", "closed"])
def test_start_refuses_a_closed_issue_before_a_plan_with_no_autopilot_block_posting_nothing(
        root, seed, store, capsys, tmp_path, state, stderr):
    seed.issue(9, state, "ready-for-agent")
    bad = tmp_path / "bad.md"
    bad.write_text(plan_text())
    before = snapshot(store)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "9", str(bad)),
            capsys.readouterr()) == (
        1, ("", stderr.format(bad=bad)))
    assert snapshot(store) == before


@pytest.fixture
def plan_without_host_fallbacks(tmp_path):
    """A plan file complete but for its `## Host fallbacks` section: its
    path."""
    text = plan_text("Rounds: 4\nBudget: 5")
    path = tmp_path / "no-fallbacks.md"
    path.write_text(text.replace("## Host fallbacks\nPlaceholder for Host fallbacks.\n\n", ""))
    return path


@pytest.mark.parametrize("state", ['{"host_fallbacks": true}', "not json"],
                         ids=["required", "unreadable-state"])
def test_start_refuses_a_plan_missing_the_host_fallbacks_its_state_requires(
        root, seed, store, capsys, plan_without_host_fallbacks, state):
    write(root, ".orchestrator/state.json", raw=state)
    seed.issue(7, "open", "ready-for-agent")
    before = snapshot(store)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7",
                           str(plan_without_host_fallbacks)), capsys.readouterr()) == (
        1, ("", "FAIL  missing section: ## Host fallbacks\n"
                "orch: plan %s is not valid - nothing posted\n" % plan_without_host_fallbacks))
    assert snapshot(store) == before


def test_start_accepts_a_plan_without_host_fallbacks_under_an_older_flow_s_state(
        root, seed, plan_without_host_fallbacks):
    hold_flow(root)
    seed.issue(7, "open", "ready-for-agent")

    assert orch_autopilot(seed, checkout(root), CLAUDE, "start", "7",
                          str(plan_without_host_fallbacks)) == 0
    assert seed.comments_of(7) == [PLAN_MARKER + plan_without_host_fallbacks.read_text()]


def test_start_posts_a_complete_plan_under_a_state_file_that_cannot_be_read(root, seed, plan):
    write(root, ".orchestrator/state.json", raw="not json")
    seed.issue(7, "open", "ready-for-agent")

    assert orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)) == 0
    assert seed.comments_of(7) == [PLAN_MARKER + plan.read_text()]


def test_start_refuses_an_issue_that_is_not_a_plain_number(
        root, seed, capsys, plan):
    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7x", str(plan)),
            capsys.readouterr()) == (
        1, ("", "orch: issue must be a plain issue number, got: 7x\n"))


def test_start_refuses_a_missing_plan_file(root, seed, capsys, tmp_path):
    seed.issue(7, "open", "ready-for-agent")
    missing = tmp_path / "nope.md"

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(missing)),
            capsys.readouterr()) == (
        1, ("", "orch: plan file not found: %s\n" % missing))


def test_start_of_an_unreadable_plan_file_prints_its_fail_line_writing_nothing(
        root, seed, store, capsys, plan, monkeypatch):
    seed.issue(7, "open", "ready-for-agent")
    unreadable(monkeypatch, str(plan))
    before = snapshot(store)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)),
            capsys.readouterr()) == (
        1, ("", "FAIL  could not read %s\norch: plan %s is not valid - nothing posted\n"
                % (plan, plan)))
    assert snapshot(store) == before


@pytest.mark.parametrize("issue,state,labels,file,message", [
    ("7x", "open", ("ready-for-agent",), "missing",
     "issue must be a plain issue number, got: 7x"),
    ("7", "closed", ("ready-for-agent",), "missing", "plan file not found: {path}"),
    ("7", "open", ("orch:review",), "valid",
     "issue #7 does not carry the 'ready-for-agent' label - an autopilot flow starts from a"
     " ready issue"),
    ("7", "open", ("ready-for-agent", "orch:review"), "invalid",
     "issue #7 already carries the phase label orch:review - it is already an autopilot flow"),
], ids=["number before file", "file before closed", "not ready before already started",
        "already started before invalid plan"])
def test_start_failing_two_checks_dies_on_the_earlier_one_writing_nothing(
        root, seed, store, capsys, tmp_path, plan, issue, state, labels, file, message):
    seed.issue(7, state, *labels)
    invalid = tmp_path / "invalid.md"
    invalid.write_text(plan_text())
    path = {"valid": plan, "invalid": invalid, "missing": tmp_path / "nope.md"}[file]
    before = snapshot(store)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", issue, str(path)),
            capsys.readouterr()) == (
        1, ("", "orch: %s\n" % message.format(path=path)))
    assert snapshot(store) == before


def test_a_failed_plan_post_dies_with_the_reason_adding_no_label(root, seed, capsys, plan):
    seed.issue(7, "open", "ready-for-agent")
    seed.fail("adapter_issue_comment_url", "HTTP 502 post")

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)),
            capsys.readouterr()) == (
        1, ("", "orch: gh could not post the 01-plan handoff on issue #7: HTTP 502 post\n"))
    assert seed.labels_of(7) == ["ready-for-agent"]


def test_a_failed_label_add_dies_naming_the_comment_posted_and_a_re_run_labels_it(
        root, seed, capsys, plan):
    seed.issue(7, "open", "ready-for-agent")
    seed.fail("adapter_issue_relabel", "HTTP 502")
    git = checkout(root)

    assert (orch_autopilot(seed, git, CLAUDE, "start", "7", str(plan)), capsys.readouterr()) == (
        1, ("", "orch: posted the 01-plan comment on issue #7 but adding orch:spec failed:"
                " HTTP 502 - the issue is unlabelled, so no watcher picks it up; re-run"
                " autopilot start\n"))
    assert seed.labels_of(7) == ["ready-for-agent"]
    assert seed.comments_of(7) == [PLAN_MARKER + plan.read_text()]

    seed.unfail()
    plan.write_text(plan_text("Rounds: 6\nBudget: 5"))

    assert (orch_autopilot(seed, git, CLAUDE, "start", "7", str(plan)), capsys.readouterr()) == (
        0, ("posted the plan comment on issue #7: https://github.com/o/r/issues/7#issuecomment-2\n"
            "added orch:spec to issue #7\n", ""))
    assert len(seed.comments_of(7)) == 2
    assert seed.labels_of(7) == ["ready-for-agent", "orch:spec"]
    flow_state(root, "spec", 7)
    assert (orch_autopilot(seed, git, CLAUDE, "rounds"), capsys.readouterr()) == (0, ("6\n", ""))


def issues_waiting(seed, links, closed=()):
    """The open, ready issues #7, #8 and #9, those in <closed> closed, each
    issue <links> names blocked by the ones it lists."""
    for n in (7, 8, 9):
        seed.issue(n, "closed" if n in closed else "open", "ready-for-agent")
    for n, blockers in links.items():
        seed.blocked_by(n, *blockers)


@pytest.mark.parametrize("links,closed,foreign,waits", [
    ({7: [8]}, (), False, "waits for #8\n"),
    ({7: [9, 8]}, (), False, "waits for #9,#8\n"),
    ({7: [9, 8]}, (9,), True, "waits for #8,other-owner/other-repo#12\n"),
    ({7: [8, 9]}, (8, 9), False, ""),
    ({7: [8], 8: [9], 9: [8]}, (), False, "waits for #8\n"),
], ids=["one", "several", "a closed and a foreign one", "every one closed",
        "a loop it is not in"])
def test_start_of_a_blocked_issue_posts_labels_and_names_each_open_blocker(
        root, seed, capsys, plan, links, closed, foreign, waits):
    issues_waiting(seed, links, closed)
    if foreign:
        seed.foreign_blocker(7, "other-owner/other-repo", 12)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)),
            capsys.readouterr()) == (
        0, ("posted the plan comment on issue #7: https://github.com/o/r/issues/7#issuecomment-1\n"
            "added orch:spec to issue #7\n" + waits, ""))
    assert seed.comments_of(7) == [PLAN_MARKER + plan.read_text()]
    assert seed.labels_of(7) == ["ready-for-agent", "orch:spec"]


@pytest.mark.parametrize("links,chain", [
    ({7: [8], 8: [7]}, "#7 waits for #8, which waits for #7"),
    ({7: [8], 8: [9], 9: [7]}, "#7 waits for #8, which waits for #9, which waits for #7"),
], ids=["direct", "longer"])
def test_start_refuses_an_issue_in_a_loop_of_open_blockers_naming_the_chain_writing_nothing(
        root, seed, store, capsys, plan, links, chain):
    issues_waiting(seed, links)
    before = snapshot(store)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)),
            capsys.readouterr()) == (
        1, ("", "orch: these issues wait for each other: %s - nothing posted; remove one of these"
                " blockers first\n" % chain))
    assert snapshot(store) == before


@pytest.mark.parametrize("closed,waits", [(8, ""), (9, "waits for #8\n")],
                         ids=["the blocker", "further along"])
def test_start_accepts_a_loop_broken_by_a_closed_issue(
        root, seed, capsys, plan, closed, waits):
    issues_waiting(seed, {7: [8], 8: [9], 9: [7]}, (closed,))

    assert orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)) == 0
    assert capsys.readouterr().out.endswith("added orch:spec to issue #7\n" + waits)


@pytest.mark.parametrize("reads_before,issue", [(0, 7), (1, 8)],
                         ids=["the issue's own", "its blocker's"])
def test_start_on_a_failed_blocker_read_is_refused_writing_nothing(
        root, seed, capsys, plan, reads_before, issue):
    issues_waiting(seed, {7: [8]})
    seed.fail_after("adapter_issue_blockers", reads_before, GH_502)

    assert (orch_autopilot(seed, checkout(root), CLAUDE, "start", "7", str(plan)),
            capsys.readouterr()) == (
        1, ("", "orch: gh could not read the blockers of issue #%d: HTTP 502: Bad Gateway\n"
                % issue))
    assert (seed.comments_of(7), seed.labels_of(7)) == ([], ["ready-for-agent"])


# --- candidates ------------------------------------------------------------------


class OpenListingCountingGh(FakeGh):
    """The gh fake, counting its open-issue listings and its per-issue
    state-and-labels, authorship, parent and blocker reads, and keeping the
    numbers each many-issue state-and-labels read is handed, in <asked>."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.listings = 0
        self.asked = []
        self.issue_reads = 0
        self.authorship_reads = 0
        self.parent_reads = 0
        self.blocker_reads = 0

    def reads(self):
        """The listings, then the many-issue and the single-issue
        state-and-labels, authorship, parent and blocker reads, counted so
        far."""
        return (self.listings, len(self.asked), self.issue_reads, self.authorship_reads,
                self.parent_reads, self.blocker_reads)

    def issues_open_candidate_rows(self):
        self.listings += 1
        return super().issues_open_candidate_rows()

    def issues_state_labels(self, numbers):
        self.asked.append(list(numbers))
        return super().issues_state_labels(numbers)

    def issue_state_labels(self, n):
        self.issue_reads += 1
        return super().issue_state_labels(n)

    def issue_authorship(self, n):
        self.authorship_reads += 1
        return super().issue_authorship(n)

    def issue_parent(self, n):
        self.parent_reads += 1
        return super().issue_parent(n)

    def issue_blockers(self, n):
        self.blocker_reads += 1
        return super().issue_blockers(n)


def candidates(seed, root, env, *args, gh=None):
    """`autopilot candidates <args>` on the gh adapter <gh> (the gh fake on
    <seed>'s store when None): its exit code."""
    return orch_autopilot(seed, checkout(root), env, "candidates", *args, gh=gh)


@pytest.fixture
def pool(seed):
    """Fifteen issues covering every verdict but missing: #7 a ticket of #1,
    #12 written by a stranger, #15 written by a stranger and edited by a
    maintainer, #11 closed."""
    seed.issue(1, "open", "ready-for-agent")
    seed.issue(2, "open", "needs-triage")
    seed.issue(3, "open", "ready-for-human")
    seed.issue(4, "open", "ready-for-agent", "orch:review")
    seed.issue(5, "open", "wontfix")
    seed.issue(6, "open", "needs-info")
    seed.issue(7, "open", "ready-for-agent")
    seed.sub_issue(1, 7)
    seed.issue(8, "open", "review:high", "needs-triage")
    seed.issue(9, "open", "review:high")
    seed.issue(10, "open", "review:high", "ready-for-human")
    seed.issue(11, "closed", "ready-for-agent")
    seed.issue(12, "open", "ready-for-agent")
    seed.authorship(12, "stranger", "NONE")
    seed.issue(13, "open", "wontfix", "orch:spec")
    seed.issue(14, "open")
    seed.issue(15, "open", "ready-for-agent")
    seed.authorship(15, "stranger", "NONE", "maintainer", "")
    seed.comment(2, "alice", "2026-01-01T00:00:00Z", "a comment")


def test_named_issues_get_their_verdicts_in_the_order_named_writing_nothing(
        root, seed, store, capsys, pool):
    before = snapshot(store)

    assert (candidates(seed, root, CLAUDE, "3", "99", "1", "14", "11", "012", "13"),
            capsys.readouterr()) == (0, (
                "3 eligible override\n"
                "99 skip missing\n"
                "1 eligible none\n"
                "14 eligible move\n"
                "11 skip closed\n"
                "12 skip untrusted stranger\n"
                "13 skip phase spec\n", ""))
    assert snapshot(store) == before


def test_all_walks_the_open_issues_oldest_first_in_one_listing(
        root, seed, store, capsys, pool):
    gh = OpenListingCountingGh(seed.store, dict(CLAUDE, ORCH_ISSUE_LIST_LIMIT="15"), sleep=lambda _: None)
    before = snapshot(store)

    assert (candidates(seed, root, CLAUDE, "--all", gh=gh), capsys.readouterr()) == (0, (
        "1 eligible none\n"
        "2 eligible move\n"
        "3 eligible override\n"
        "4 skip phase review\n"
        "5 skip wontfix\n"
        "6 skip needs-info\n"
        "7 skip ticket #1\n"
        "8 skip untriaged-finding\n"
        "9 skip untriaged-finding\n"
        "10 eligible override\n"
        "12 skip untrusted stranger\n"
        "13 skip phase spec\n"
        "14 eligible move\n"
        "15 eligible none\n", ""))
    assert gh.reads() == (1, 0, 0, 0, 0, 0)
    assert snapshot(store) == before


def test_limit_keeps_the_first_k_eligible_lines_skips_not_counted(
        root, seed, capsys, pool):
    gh = OpenListingCountingGh(seed.store, CLAUDE, sleep=lambda _: None)

    assert (candidates(seed, root, CLAUDE, "--limit", "4", gh=gh), capsys.readouterr()) == (0, (
        "1 eligible none\n"
        "2 eligible move\n"
        "3 eligible override\n"
        "4 skip phase review\n"
        "5 skip wontfix\n"
        "6 skip needs-info\n"
        "7 skip ticket #1\n"
        "8 skip untriaged-finding\n"
        "9 skip untriaged-finding\n"
        "10 eligible override\n", ""))
    assert gh.reads() == (1, 0, 0, 0, 0, 0)


def test_named_issues_share_one_state_read_each_keeping_its_other_reads(
        root, seed, capsys, pool):
    gh = OpenListingCountingGh(seed.store, CLAUDE, sleep=lambda _: None)

    assert (candidates(seed, root, CLAUDE, "7", "1", "99", "11", "4", gh=gh),
            capsys.readouterr()) == (0, (
                "7 skip ticket #1\n"
                "1 eligible none\n"
                "99 skip missing\n"
                "11 skip closed\n"
                "4 skip phase review\n", ""))
    assert gh.reads() == (0, 1, 0, 3, 2, 1)


def test_a_pr_s_number_is_missing_beside_the_other_issues_lines(root, seed, capsys, pool):
    seed.issue(16, "open", "ready-for-agent")
    seed.pull(16)

    assert (candidates(seed, root, CLAUDE, "1", "16", "99", "3"), capsys.readouterr()) == (0, (
        "1 eligible none\n16 skip missing\n99 skip missing\n3 eligible override\n", ""))


def test_a_number_named_twice_is_asked_for_once_and_printed_each_time(root, seed, capsys, pool):
    gh = OpenListingCountingGh(seed.store, CLAUDE, sleep=lambda _: None)

    assert (candidates(seed, root, CLAUDE, "3", "1", "03", "3", gh=gh),
            capsys.readouterr()) == (0, (
                "3 eligible override\n1 eligible none\n"
                "3 eligible override\n3 eligible override\n", ""))
    assert gh.asked == [[3, 1]]


@pytest.mark.parametrize("args", [["1", "2", "3", "4", "5", "6"], ["--all"], ["--limit", "5"]],
                         ids=["named", "all", "limit"])
def test_a_blocked_issue_stays_eligible_its_line_ending_with_its_open_blockers(
        root, seed, capsys, args):
    for n, label in ((1, "ready-for-agent"), (2, "needs-triage"), (3, "ready-for-human"),
                     (4, "wontfix"), (5, "needs-triage"), (6, "needs-triage")):
        seed.issue(n, "open", label)
    seed.issue(7, "closed")
    seed.blocked_by(1, 2)
    seed.blocked_by(2, 6, 7, 5)
    seed.foreign_blocker(2, "other-owner/other-repo", 12)
    seed.foreign_blocker(3, "other-owner/other-repo", 12)
    seed.blocked_by(4, 1)
    seed.blocked_by(5, 7)
    gh = OpenListingCountingGh(seed.store, CLAUDE, sleep=lambda _: None)

    assert (candidates(seed, root, CLAUDE, *args, gh=gh), capsys.readouterr()) == (0, (
        "1 eligible none waits #2\n"
        "2 eligible move waits #6,#5,other-owner/other-repo#12\n"
        "3 eligible override waits other-owner/other-repo#12\n"
        "4 skip wontfix\n"
        "5 eligible move\n"
        "6 eligible move\n", ""))
    assert gh.blocker_reads == (5 if args[0] == "1" else 0)


@pytest.mark.parametrize("args", [["16", "17"], ["--all"]], ids=["named", "listed"])
def test_an_issue_whose_parent_is_in_another_repository_is_judged_as_no_ticket(
        root, seed, capsys, args):
    seed.issue(16, "open", "ready-for-agent")
    seed.issue(17, "open", "ready-for-human")
    for n in (16, 17):
        seed.foreign_parent(n, "other-owner/other-repo", 12)

    assert (candidates(seed, root, CLAUDE, *args), capsys.readouterr()) == (0, (
        "16 eligible none\n17 eligible override\n",
        FOREIGN_PARENT_NONE % 16 + FOREIGN_PARENT_NONE % 17))


@pytest.mark.parametrize("args,message", [
    ([], "usage: orch.sh autopilot candidates [<n>... | --all | --limit <k>]"),
    (["--all", "1"], "usage: orch.sh autopilot candidates [<n>... | --all | --limit <k>]"),
    (["--limit"], "usage: orch.sh autopilot candidates [<n>... | --all | --limit <k>]"),
    (["abc"], "usage: orch.sh autopilot candidates [<n>... | --all | --limit <k>]"),
    (["--limit", "0"], "--limit must be a positive whole number, got: 0"),
], ids=lambda value: " ".join(value) if isinstance(value, list) else None)
def test_a_usage_error_is_refused_reading_nothing(root, seed, store, capsys, pool,
                                                  args, message):
    gh = OpenListingCountingGh(seed.store, CLAUDE, sleep=lambda _: None)

    assert (candidates(seed, root, CLAUDE, *args, gh=gh), capsys.readouterr()) == (
        1, ("", "orch: %s\n" % message))
    assert gh.reads() == (0, 0, 0, 0, 0, 0)


@pytest.mark.parametrize("operation,args,message", [
    ("adapter_issues_state_labels", ["1", "2"],
     "gh could not read the state and labels of the named issues: HTTP 502: Bad Gateway"),
    ("adapter_issue_authorship", ["1"],
     "could not check the trust of issue #1: HTTP 502: Bad Gateway"),
    ("adapter_issues_open_candidate_rows", ["--all"],
     "gh could not list the open issues: HTTP 502: Bad Gateway"),
    ("adapter_issue_parent", ["5", "2"], "gh could not read issue #2's parent: HTTP 502: Bad Gateway"),
    ("adapter_issue_blockers", ["5", "2"],
     "gh could not read the blockers of issue #2: HTTP 502: Bad Gateway"),
], ids=["state and labels read", "trust read", "listing", "parent read after an earlier verdict",
        "blocker read after an earlier verdict"])
def test_a_failed_read_dies_printing_no_partial_list(root, seed, capsys, pool,
                                                      operation, args, message):
    seed.fail(operation, GH_502)

    assert (candidates(seed, root, CLAUDE, *args), capsys.readouterr()) == (
        1, ("", "orch: %s\n" % message))


def test_the_triage_roles_are_read_in_the_repo_s_own_labels(root, seed, capsys):
    write_labels_doc(root, labels_doc(("ready-for-agent", "agent-ok"), ("wontfix", "nope")))
    seed.issue(1, "open", "agent-ok")
    seed.issue(2, "open", "nope")
    seed.issue(3, "open", "review:high", "agent-ok")

    assert (candidates(seed, root, CLAUDE, "1", "2", "3"), capsys.readouterr()) == (0, (
        "1 eligible none\n2 skip wontfix\n3 eligible none\n", ""))
