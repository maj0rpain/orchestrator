"""orch.sh's review noun (ADR-0067), all thirteen verbs: the verb dispatch,
with its unknown-op refusal and every usage line the bash noun had;
`review begin`, `path`, `terminal`, `resume` and `retire`; `review file`, built
on orch/filed_finding.py; `review known-items`, built on
orch/known_items.py; `review standards`, which prints the Standards
resolution it reads from orch/standards.py, the Standards module; `review
ci`, its argument parse here and its wait in orch/ci.py, the CI module;
`review base-ci`, its answer here (base_ci_verdict), what the base's CI says
for the flow's PR, over the readings of orch/base_ci.py, the Base CI module;
`review rerun` and `review ci-log`, over the failing counted checks' Actions
links; and `review ready`, the CI module's gate, the PR marked ready, then
orch/phase.py's finish called in process.

Doctor reads none of its review checks' answers here: its Standards
declaration check reads the Standards module's Resolution record, its
terminal-state check review_terminal, the classification as a Terminal of
its word, detail and record path, and its budget check
review_budget_fallback, both from the review-record module
(orch/review_record.py).

run(argv, context) takes the arguments after `review`, as orch.sh would hand
them on, and the run's context, and returns the exit code; every error dies through orch.common.die, with
bash's messages and in bash's order of guards and side effects, in a plain and
an autopilot session. Each verb reads its flow state once, and every verb that
reads the checkout's files reads them at the directory of the one handle
(BoundCheckout) its ReviewCall holds, naming its root in the noun's own
refusals. A refusal a cross-noun or shared helper raises in its own words, or
words for another to raise, names the checkout by what that helper is handed:
by the handle's root when it is handed the handle, by the directory when it is
handed the directory or a path under it. orch.sh hands every
`review` verb here; the bash noun is gone, and nothing here calls back into
bash. Among its departures from bash:
`review retire <n>` and `review ci <pr>` read their
number in canonical form (canonical_number), so the messages and paths naming
it give it without leading zeros, where bash kept them as written;
`review ready` refuses, and `review ci` prints `failing`, over a failed check
with no name, said in words, where bash passed over it; `review ci`'s waiting
form adds the plugin's git exclude lines before its first write; and a failed
`git status`, met when `review resume` looks for work to discard, is worded as
git_reason's docstring (orch/git.py) states.

The verbs `begin`, `path`, `terminal`, `resume` and `retire` read the
review-record module (orch/review_record.py): the review loop's
terminal-state read (review_terminal), `review retire <n>`'s move
(review_retire) and the budget fallback with its default of 5
(review_budget_fallback).
"""
from __future__ import annotations

import glob
import os
import re
import time
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional

from orch.common import (canonical_number, die, int_as_test_reads, lines_print, list_join,
                         plain_number, read_existing_or_die, rm_f_or_die, stdout_write, warn)
from orch.base_ci import (BaseCi, CommitCi, base_ci_read, base_commits_ci, base_commits_of,
                          contained_commit)
from orch.branch import discard_own_branch_work
from orch.breakage_issue import is_fix_among, open_breakage_issues
from orch.checkout import BoundCheckout
from orch.ci import (FAILING_BUCKETS, RUNS_SEGMENT, VERDICT_FAILING, VERDICT_GREEN, VERDICT_NONE,
                     CiCall, Verdict, ci_counted, ci_counted_failed, ci_once, ci_ready_gate,
                     ci_unreachable, ci_wait, linked_job, linked_run)
from orch.filed_finding import (FILED_AXES, FILED_SEVERITIES, FindingBody, category_for_axis,
                                category_label, filing_labels_ready,
                                finding_body_parse, finding_body_render, finding_flags_parse,
                                finding_input_read, finding_location_check, triage_role_label)
from orch.flow_state import (flow_state_file, recorded_number, require_state,
                             require_state_read, require_value, state_write_many)
from orch.gh import GhFailed, adapter_of, gh_or_die, gh_reason
from orch.handoff import handoff_file_for, handoff_store
from orch.host import flow_cmd
from orch.known_items import (entries_append_from, known_items_write, section_entries,
                              section_entries_append)
from orch.merge_approval import flow_issue_of
from orch.phase import finish
from orch.repo import REPO_REMEDY, RepoPin
from orch.review_record import (TERMINAL_KEYS, review_budget_fallback, review_dir,
                                review_record_path, review_record_terminal, review_retire,
                                review_terminal)
from orch.standards import standards_resolution
from orch.triage_labels import TriageLabels

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext


# --- the noun -----------------------------------------------------------------

class ReviewCall(NamedTuple):
    """One review command's context, built once by run from the run's
    context and handed to every verb beside its arguments: the checkout's
    handle, at whose directory every verb reads the checkout's files and
    whose root the noun's own messages naming the checkout name (a refusal
    a cross-noun or shared helper raises in its own words, or words for
    another to raise, names the checkout by what that helper is handed: by
    this root too when it is handed the handle, by the directory instead when
    it is handed the directory or a path under it), the environment,
    the clock, gh_of - the maker of the gh adapter, so a verb that makes no
    GitHub call never makes one - and sleep."""

    checkout: BoundCheckout
    env: Mapping[str, str]
    clock: Callable[[], float]
    gh_of: Callable[[], object]
    sleep: Callable[[float], None]


# Every op of the review noun, as its unknown-op refusal names them.
OPS = "begin|path|file|known-items|standards|ci|base-ci|ci-log|rerun|ready|terminal|resume|retire"


def run(argv: List[str], context: RunContext, clock: Callable[[], float] = time.time, gh=None,
        sleep: Callable[[float], None] = time.sleep) -> int:
    """`orch.sh review <op>` in <context>: the real gh adapter and the system
    clock and sleep unless a test hands in others; the exit code. The gh
    adapter is made at an op's first GitHub call (adapter_of), pinned to the
    repo of the context's checkout."""
    op, args = (argv[0], argv[1:]) if argv else ("", [])
    verb = _VERBS.get(op)
    if verb is None:
        die("unknown review op: %s (want %s)" % (op or "<none>", OPS))
    gh_of = adapter_of(gh, context.env, pin=RepoPin(context.env, context.git))
    return verb(args, ReviewCall(BoundCheckout.of(context), context.env, clock, gh_of,
                                 sleep)) or 0


def _begin(args: List[str], call: ReviewCall) -> None:
    """`review begin`: refuses past the budget, else records and prints the
    next iteration. A loop's first iteration - the recorded one 0, or one
    whose record has a Terminal state - renews the loop's flake rerun in the
    write that records it; resume never gets here. Its arguments are
    ignored."""
    state_file = flow_state_file(call.checkout.directory)
    state = require_state_read(state_file, call.env, ["iteration", "budget"], 1)
    prior = state["iteration"]
    n = _iteration_as_arithmetic_reads(prior) + 1
    budget = review_budget_fallback(state["budget"])
    if n > int(budget, 10):
        die("budget of %s iterations spent - stop the loop and report, do not start another"
            % budget)
    values: Dict[str, Any] = {"iteration": n}
    # test's reading, not arithmetic's: an empty iteration is no loop's first.
    if int_as_test_reads(prior) == 0 or _terminal_recorded(call.checkout, prior):
        values["flake_rerun_used"] = False
    state_write_many(state_file, values, call.clock)
    stdout_write("%d\n" % n)


# An iteration as an arithmetic integer that test could read too, once its
# digits are a plain number: any run of whitespace, a sign and ASCII digits,
# then any run of whitespace.
_ARITHMETIC_INTEGER = re.compile(r"[ \t\n]*([+-]?)([0-9]+)[ \t\n]*")


def _iteration_as_arithmetic_reads(prior: str) -> int:
    """The recorded iteration <prior> read as an arithmetic integer: one of
    only whitespace as 0, a zero-led plain number as octal, any other plain
    number as decimal, a sign before either apart. A zero-led plain number
    that is no octal one dies as bash's arithmetic did, exit 1; anything
    else, a number of too many digits for a plain one among it, dies as no
    iteration number, exit 1 where bash's arithmetic died on it too (a word
    on an unbound variable)."""
    if not prior.strip(" \t\n"):
        return 0
    match = _ARITHMETIC_INTEGER.fullmatch(prior)
    if match is None or not plain_number(match.group(2)):
        die("not an iteration number: %s" % prior)
    sign, digits = match.groups()
    if digits.startswith("0") and len(digits) > 1:
        if not re.fullmatch(r"[0-7]+", digits):
            die('%s: value too great for base (error token is "%s")'
                % (prior.strip(" \t\n"), digits))
        value = int(digits, 8)
    else:
        value = int(digits, 10)
    return -value if sign == "-" else value


def _terminal_recorded(checkout: BoundCheckout, i: str) -> bool:
    """Whether iteration <i>'s record at <checkout>'s directory has a
    Terminal state. A record path that cannot be had - its death's message
    let through to stderr, as bash's command substitution lets it through -
    counts as none."""
    try:
        path = review_record_path(checkout, i)
    except SystemExit:
        return False
    return review_record_terminal(path) is not None


# The keys `review resume` reads, the terminal-state read's among them, in
# one read.
RESUME_KEYS = TERMINAL_KEYS + ("phase",)


def _resume(args: List[str], call: ReviewCall) -> None:
    """`review resume`: resumes a review loop whose driving session died
    mid-iteration, spending no budget (ADR-0054). Only a pending or
    interrupted loop resumes; any other state exits 1 with nothing changed.
    Then the current branch - the one a rebase in progress is rebasing - must
    be the flow's own, and the discard rule is applied to it, a refusal in an
    interactive main checkout touching nothing else. With no record for the
    last iteration the dead run's reviewer reports are cleared and `rerun
    <i>` printed; with a record, the iteration finished, and `next`
    (pending) or `terminate` (interrupted) is printed. `iteration` and
    `budget` are never written. A failed clear dies naming the report."""
    if args:
        die("usage: orch.sh review resume")
    checkout = call.checkout
    state = require_state_read(flow_state_file(checkout.directory), call.env, RESUME_KEYS, 1)
    i = state["iteration"]
    word = review_terminal(checkout, i, review_budget_fallback(state["budget"]), state).word
    if word not in ("pending", "interrupted"):
        die("nothing to resume: review terminal says %s" % (word or "nothing"))
    branch = checkout.branch_or_rebasing()
    if branch is None:
        die("review resume: the current checkout is on no branch - nothing was discarded")
    discard_own_branch_work(checkout, call.env, "review resume", branch,
                            state["branch"], state["phase"] != "done")
    path = review_record_path(checkout, i)
    if not os.path.isfile(path):
        stem = path[:-len(".md")]
        for report in sorted(glob.glob(glob.escape(stem) + "-*.md")):
            # Cleared at the directory, named under the root as given.
            named = os.path.join(review_dir(checkout.root), os.path.basename(report))
            rm_f_or_die(report, "could not clear the dead iteration's reviewer report " + named)
        stdout_write("rerun %s\n" % i)
    elif word == "pending":
        stdout_write("next\n")
    else:
        stdout_write("terminate\n")


def _path(args: List[str], call: ReviewCall) -> None:
    """`review path [iteration]`: the record path of <iteration>, or of the
    recorded iteration when none is given or it is empty, at the checkout's
    directory."""
    state_file = flow_state_file(call.checkout.directory)
    if not args or args == [""]:
        n = require_state_read(state_file, call.env, ["iteration"], 1)["iteration"]
    else:
        require_state(state_file, call.env)
        if len(args) > 1:
            die("usage: orch.sh review path [iteration]")
        n = args[0]
    stdout_write(review_record_path(call.checkout, n) + "\n")


def _terminal(args: List[str], call: ReviewCall) -> int:
    """`review terminal`: review_terminal's lines, and its status as the
    exit code."""
    state = require_state_read(flow_state_file(call.checkout.directory), call.env,
                               TERMINAL_KEYS, 1)
    if args:
        die("usage: orch.sh review terminal")
    terminal = review_terminal(call.checkout, state["iteration"],
                               review_budget_fallback(state["budget"]), state)
    lines_print(terminal.lines)
    return terminal.status


def _retire(args: List[str], call: ReviewCall) -> None:
    """`review retire <n>`: review_retire's move, its folder printed."""
    require_state(flow_state_file(call.checkout.directory), call.env)
    if len(args) != 1:
        die("usage: orch.sh review retire <n>")
    stdout_write(review_retire(call.checkout, args[0]) + "\n")


CI_USAGE = "usage: orch.sh review ci [--no-wait] [<pr>]"


def _ci(args: List[str], call: ReviewCall) -> int:
    """`review ci [--no-wait] [<pr>]`: the PR given, read with no flow
    state, or the flow's recorded PR; its stored total is the same wait
    store either way. Exit 0 for green or none, 1 for failing or
    unreachable, 75 while the wait is not over, and every refusal - usage,
    a PR that is no number, no flow or PR recorded, no repo, a bad knob, git
    exclude lines the waiting form cannot add - 2."""
    nowait, pr_arg = False, None
    for arg in args:
        if arg == "--no-wait":
            nowait = True
            continue
        if pr_arg is not None:
            die(CI_USAGE, 2)
        pr_arg = arg
    if pr_arg is not None and not plain_number(pr_arg):
        die("not a PR number: %s" % pr_arg, 2)
    pr = _flow_pr(call) if pr_arg is None else canonical_number(pr_arg)
    gh = call.gh_of()
    if not gh.pin():
        die(REPO_REMEDY, 2)
    ci_call = CiCall(gh, call.checkout.git, pr, pr_arg is not None, call.env)
    if nowait:
        return ci_once(ci_call, call.clock)
    return ci_wait(ci_call, call.checkout.directory, call.clock, call.sleep)


def _flow_pr(call: ReviewCall) -> str:
    """The flow's recorded PR, for a verb that exits 2 on every refusal: no
    flow or no PR recorded among them."""
    pr = require_state_read(flow_state_file(call.checkout.directory), call.env, ["pr"], 2)["pr"]
    require_value("pr", pr, 2)
    return pr


def _verdict_of(base_now: BaseCi, of_commits: CommitCi) -> Verdict:
    """What the CI <base_now> of a base branch says for a PR into it, the CI of
    whose two base commits is <of_commits>: the details are the commit read,
    then its checks, and none where that CI is green."""
    if base_now.failed:
        return Verdict(VERDICT_FAILING, (base_now.judged, *base_now.failed))
    if base_now.runs_none:
        return Verdict(VERDICT_NONE)
    if of_commits.word == VERDICT_GREEN:
        return Verdict(VERDICT_GREEN)
    return Verdict(of_commits.word, (of_commits.commit, *of_commits.checks))


def base_ci_verdict(gh, git, pr: int) -> Verdict:
    """What the CI of PR #<pr>'s base branch says for it, the first that holds
    of unreachable, a read failed; green, the PR is the fix of that base's
    breakage; failing, the base is failing now or one of the PR's two base
    commits is; none, none of the base's newest commits has a check; running,
    one of the two still runs some; and green."""
    try:
        read = gh.pr_state_refs(pr)
        base_now = base_ci_read(gh, git, read.base)
        failed = ci_counted_failed(gh, pr)
        contains = contained_commit(git, base_now.tip, pr, read.head_oid)
        pr_commits = base_commits_of(gh, base_now.commits, pr, read.head_oid, contains, failed)
        verdict = _verdict_of(base_now, base_commits_ci(base_now.commits, pr_commits))
        if verdict.word != VERDICT_GREEN and is_fix_among(
                open_breakage_issues(gh), flow_issue_of(read.head), read.base):
            return Verdict(VERDICT_GREEN)
    except GhFailed as failure:
        return ci_unreachable(gh_reason(failure.stderr))
    return verdict


def _base_ci(args: List[str], call: ReviewCall) -> int:
    """`review base-ci`: what the base branch's CI says for the flow's PR
    (base_ci_verdict), in one look that never waits, a rate limit given up on
    at once. Exit 0 for green, none or running, 1 for failing or unreachable,
    and every refusal - usage, no flow or PR recorded, no repo - 2."""
    if args:
        die("usage: orch.sh review base-ci", 2)
    pr = _flow_pr(call)
    gh = call.gh_of()
    if not gh.pin():
        die(REPO_REMEDY, 2)
    gh.limits.no_wait = True
    return base_ci_verdict(gh, call.checkout.git, recorded_number(pr)).deliver()


# --- review file ----------------------------------------------------------------

FILE_USAGE = ("usage: orch.sh review file <%s> <title> --axis <%s> --finding-file <f>"
              " --severity-reason <r> --location <<file>:<line>> --why <reason>"
              " [--spec-question <q>]" % ("|".join(FILED_SEVERITIES), "|".join(FILED_AXES)))
# The flags review file takes, and the ones of them it requires.
FILE_FLAGS = ("--axis", "--finding-file", "--severity-reason", "--location", "--why",
              "--spec-question")
FILE_REQUIRED = FILE_FLAGS[:-1]
# A head SHA GitHub answers: hex, in either case.
HEX = re.compile(r"[0-9a-fA-F]+")


def _file(args: List[str], call: ReviewCall) -> None:
    """`review file <sev> <title> --axis <a> --finding-file <f>
    --severity-reason <r> --location <loc> --why <w> [--spec-question <q>]`:
    files a finding as a GitHub issue, its body rendered from its parts, and
    prints its number alone. Every check - the flags, the severity, the
    axis, the title, the finding file, the location, the flow's recorded PR
    and its head SHA read from GitHub, and the rendered body's round trip
    through the parser - comes before the repo's labels are read and any
    label or issue write, so a malformed finding never reaches GitHub. The
    labels are made ready once, writing only what that read shows is
    needed: the review:<severity> label upserted when missing or drifted,
    the repo's needs-triage and category labels created when missing - with
    every label present and right, the issue create is the one write."""
    pr = require_state_read(flow_state_file(call.checkout.directory), call.env, ["pr"],
                            1)["pr"]
    if len(args) < 2:
        die(FILE_USAGE)
    severity, title = args[0], args[1]
    given: Dict[str, str] = {}
    for flag, value in finding_flags_parse(FILE_USAGE, FILE_FLAGS, args[2:]):
        if flag in given:
            die(FILE_USAGE)
        given[flag] = value
    if any(flag not in given for flag in FILE_REQUIRED):
        die(FILE_USAGE)
    axis = given["--axis"].lower()
    finding, reason = given["--finding-file"], given["--severity-reason"]
    location, why = given["--location"], given["--why"]
    question = given.get("--spec-question", "")

    if severity not in FILED_SEVERITIES:
        die("not a severity that gets filed: %s (want %s - blocking is always fixed, never filed)"
            % (severity, " or ".join(FILED_SEVERITIES)))
    # The category follows the axis; finding triage confirms or flips it later.
    category = category_for_axis(axis)
    if category is None:
        die("not a review axis: %s (want %s)" % (axis, " or ".join(FILED_AXES)))
    finding_text = finding_input_read(title, finding)
    finding_location_check(location)
    # Split at the last colon: the line is the part after it, N or N-M.
    file, _, line = location.rpartition(":")
    # The PR's URL and remote head come from GitHub for the flow's recorded
    # PR, before any write: the URL is right on any host, and the remote head
    # is what finding triage scan fetches.
    require_value("pr", pr)
    gh = call.gh_of()
    url, sha = gh_or_die("read the URL and head of PR #%s, recorded in state" % pr,
                         gh.pr_url_head, recorded_number(pr))
    if not HEX.fullmatch(sha):
        die("not a sha: %s (want a hex commit SHA)" % sha)

    # The PR's number is left out: the parser reads it off the URL.
    parts = FindingBody(axis, severity, reason, file, line, sha, url, "", why, question)
    body = finding_body_render(finding_text, parts)
    got = finding_body_parse(body)._replace(pr_number="")
    for field, value, parsed in zip(FindingBody._fields, parts, got):
        if parsed != value:
            die("the rendered body does not parse back: %s (given '%s', parsed '%s')"
                % (field, value, parsed))
    triage = TriageLabels(lambda: call.checkout.directory).label("needs-triage")
    filing_labels_ready(gh, [triage_role_label("needs-triage", triage), category_label(category)],
                        severity)
    # The title carries no severity prefix: the label holds it, where
    # triage can change it, and the title reads as an issue.
    n = gh_or_die("create the issue", gh.issue_create, title,
                  labels=["review:" + severity, triage, category], body=body)
    # The number alone: the record cites a number, and the caller would
    # otherwise be parsing a URL out of prose every time.
    stdout_write("%d\n" % n)


# --- review known-items ----------------------------------------------------------

# A review record's own name: the reports and known-items files beside it
# carry a suffix after the number.
RECORD_NAME = re.compile(r"iteration-([0-9]+)\.md")
# A Filed entry's issue number, its leading #<n>.
FILED_NUMBER = re.compile(r"#[0-9]+")


def _known_items(args: List[str], call: ReviewCall) -> None:
    """`review known-items <path> <loop boundary>`: writes the loop's
    known-items file to <path>, overwriting it - `## Deviations`, the
    implement handoff's Deviations, then `## Known items`: Waiting to be
    filed from each record numbered above the boundary, Filed from each at or
    below it, tagged with its #<n> where it leads with one, and the plan's
    Rejected alternatives. A heading with no entry reads None. A handoff or
    a review record that cannot be read - unreadable, or gone after the
    store fetched it or the directory listed it - dies `could not read
    <path>`, never read as empty. Every refusal and every read comes before
    the write, and the file is built aside and moved into place, so a
    refused run leaves <path> as it was. The handoffs are read through this
    session's adapter: comments in an autopilot flow."""
    require_state(flow_state_file(call.checkout.directory), call.env)
    if len(args) != 2:
        die("usage: orch.sh review known-items <path> <loop boundary>")
    path, boundary = args
    if not plain_number(boundary):
        die("not a loop boundary: %s (want the iteration read before the loop's first)"
            % boundary)
    store = handoff_store(call.env, call.checkout.directory, call.gh_of)
    implement_path, plan_path = store.read_many(
        [handoff_file_for("review"), handoff_file_for("spec")], "")
    implement = read_existing_or_die(implement_path)
    plan = read_existing_or_die(plan_path)

    deviations = section_entries_append(implement, "## Deviations")
    waiting = filed = ""
    directory = review_dir(call.checkout.directory)
    names = os.listdir(directory) if os.path.isdir(directory) else []
    for name in sorted(names):
        match = RECORD_NAME.fullmatch(name)
        if not match:
            continue
        n = match.group(1)
        text = read_existing_or_die(os.path.join(directory, name))
        if int(n, 10) > int(boundary, 10):
            waiting += section_entries_append(text, "## Waiting to be filed",
                                              "waiting to be filed, iteration " + n)
            continue
        for entry in section_entries(text, "## Filed"):
            number = FILED_NUMBER.match(entry)
            filed += entries_append_from([entry], "filed " + number.group(0) if number
                                         else "filed")
    rejected = section_entries_append(plan, "## Rejected alternatives", "rejected alternative")
    known_items_write(path, deviations, waiting + filed + rejected)


# --- review standards (#1532) ----------------------------------------------------


def _standards(args: List[str], call: ReviewCall) -> None:
    """`review standards`: the one Standards: line both reviewers' prompts
    end with, from the Standards module's resolution - `Standards: none`
    when its list is empty. A rejected declaration or crawl dies with its
    reason and prints nothing on stdout."""
    if args:
        die("usage: orch.sh review standards")
    resolution = standards_resolution(call.checkout.directory)
    if resolution.rejected is not None:
        die(resolution.rejected.reason)
    stdout_write("Standards: %s\n" % (list_join(resolution.paths) or "none"))


# --- review rerun and review ci-log ---------------------------------------------

# A link to an Actions run: the segment, then a digit.
RUN_LINK = re.compile(re.escape(RUNS_SEGMENT) + "[0-9]")
# How many of a job log's last lines review ci-log prints.
LOG_TAIL = 200


def _ci_log(args: List[str], call: ReviewCall) -> None:
    """`review ci-log <pr>`: the failed-step log of each failing Actions job
    behind PR <pr>'s counted checks (ci_counted), for the driver to judge a
    failing CI, everything on stdout. A job's log is cut to its last
    LOG_TAIL lines, a line before it counting the lines cut. A failing check
    that is no Actions job gets a line saying so, and a job whose log cannot
    be read a line naming it, and the next job goes on. Every refusal and a
    GitHub that cannot be read die, exit 1. It reads no flow state."""
    if len(args) != 1:
        die("usage: orch.sh review ci-log <pr>")
    pr = args[0]
    if not plain_number(pr):
        die("not a PR number: %s" % pr)
    gh = call.gh_of()
    if not gh.pin():
        die(REPO_REMEDY)
    checks = gh_or_die("read the checks of PR #%s" % pr, ci_counted, gh, int(pr))
    for check in checks:
        if check.bucket not in FAILING_BUCKETS:
            continue
        job = linked_job(check.link)
        if not job:
            stdout_write("check %s is not a GitHub Actions run - no log to read\n" % check.name)
            continue
        try:
            log = gh.job_failed_log(job)
        except GhFailed as failed:
            stdout_write("check %s: the log of job %s could not be read: %s\n"
                         % (check.name, job, gh_reason(failed.stderr)))
            continue
        # Read with its trailing newlines dropped, then printed a line at a
        # time: an empty log is one empty line.
        rows = log.rstrip("\n").split("\n")
        stdout_write("check %s: failed-step log of job %s\n" % (check.name, job))
        if len(rows) > LOG_TAIL:
            stdout_write("[cut: %d earlier lines of %d]\n" % (len(rows) - LOG_TAIL, len(rows)))
        lines_print(rows[-LOG_TAIL:])


def _rerun(args: List[str], call: ReviewCall) -> Optional[int]:
    """`review rerun <pr>`, the loop's flake rerun (#525): the failed jobs of
    every distinct Actions run behind PR <pr>'s failing counted checks
    (ci_counted), every failed or cancelled one, a run's id the `runs/<id>`
    segment of a check's link. Every failing check's link is verified before
    any rerun starts; each run is rerun once, in the order first met, its id
    printed as its rerun starts. Exit 0 means every rerun started, the only
    answer that spends the loop's rerun; 1 that a failing check is no
    Actions run, so nothing is rerun; everything else - a usage error, no
    repo, a GitHub that cannot be read, no failing check, a refused rerun -
    exits 2. It reads no flow state."""
    if len(args) != 1:
        die("usage: orch.sh review rerun <pr>", 2)
    pr = args[0]
    if not plain_number(pr):
        die("not a PR number: %s" % pr, 2)
    gh = call.gh_of()
    # Resolved here, not left to the adapter, whose death exits 1 and would
    # read as "nothing to rerun".
    if not gh.pin():
        die(REPO_REMEDY, 2)
    checks = gh_or_die("read the checks of PR #%s" % pr, ci_counted, gh, int(pr), code=2)
    if not checks:
        # gh's "no checks" answer, not a failure reason, so not gh_reason's
        # to cut.
        reported = checks.reported.split("\n", 1)[0]
        die("PR #%s has no checks to rerun: %s" % (pr, reported or "no checks reported"), 2)
    runs: List[str] = []
    failing = unrerunnable = False
    for check in checks:
        if check.bucket not in FAILING_BUCKETS:
            continue
        failing = True
        if not RUN_LINK.search(check.link):
            warn("check %s on PR #%s is not a GitHub Actions run - nothing to rerun"
                 % (check.name, pr))
            unrerunnable = True
            continue
        run_id = linked_run(check.link)
        if not run_id:
            warn("check %s on PR #%s links no Actions run id - nothing to rerun"
                 % (check.name, pr))
            unrerunnable = True
            continue
        if run_id not in runs:
            runs.append(run_id)
    if not failing:
        die("PR #%s has no failed or cancelled check to rerun" % pr, 2)
    if unrerunnable:
        return 1
    for run_id in runs:
        gh_or_die("rerun the failed jobs of Actions run %s" % run_id, gh.run_rerun, int(run_id),
                  code=2)
        stdout_write(run_id + "\n")
    return None


# --- review ready ---------------------------------------------------------------

# What every refusal of review ready ends with: nothing has moved on.
READY_HINT = "the flow stays in review"


def _ready(args: List[str], call: ReviewCall) -> None:
    """`review ready`: the review loop's Termination. The CI gate first
    (ci_ready_gate), then the flow's PR marked ready and the flow finished
    as done - GitHub first, state second: recording `done` over a PR still
    in draft would claim a success nobody can see, and leave the flow no
    phase to retry it from. The finish is orch/phase.py's, in process; a
    failure there dies as it does, the PR left ready and the phase review,
    so a re-run finishes the flow. stdout is the PR number alone; in a side
    checkout, which outlives its PR, stderr points at the finish command
    that clears it once the PR merges. Its arguments are ignored."""
    checkout = call.checkout
    state_file = flow_state_file(checkout.directory)
    state = require_state_read(state_file, call.env, ["pr", "issue"], 1)
    pr = state["pr"]
    require_value("pr", pr)
    n = recorded_number(pr)
    gh = call.gh_of()
    ci_ready_gate(gh, n, hint=READY_HINT)
    gh_or_die("mark PR #%s ready" % pr, gh.pr_ready, n, hint=READY_HINT)
    finish("done", "marked PR #%s ready" % pr, state["issue"], state_file, call.gh_of, call.env,
           call.clock)
    stdout_write(pr + "\n")
    if checkout.kind() == "side":
        warn("this is a side checkout - once PR #%s merges, run %s to archive its flow and"
             " remove it" % (pr, flow_cmd(call.env, "finish")))


_VERBS: Dict[str, Callable[[List[str], ReviewCall], Optional[int]]] = {
    "begin": _begin,
    "path": _path,
    "file": _file,
    "known-items": _known_items,
    "standards": _standards,
    "ci": _ci,
    "base-ci": _base_ci,
    "ci-log": _ci_log,
    "rerun": _rerun,
    "ready": _ready,
    "terminal": _terminal,
    "resume": _resume,
    "retire": _retire,
}
