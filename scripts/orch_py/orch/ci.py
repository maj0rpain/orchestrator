"""The CI concept, a concept module with no noun of its own: which checks
count for a PR, one look at them and its classification, the gate before a PR
is marked ready, and the wait `review ci` makes. The review noun's `review ci`
parses its arguments and builds the call (CiCall) and hands it to ci_once or
ci_wait; its `review rerun`, `review ci-log` and `review ready`, and the pr
noun's `pr ready`, read the rest here, and doctor's CI check reads ci_probe.
The merge queue reads here too: the Merge queue and Queue look modules the
counted checks of one look at a PR and their classification (ci_look_counted,
ci_look_classify), the Batch step module that classification alone, the Merge
approval module one read of a PR's counted checks and nothing else
(ci_counted_probe), and autopilot's tick the grace (ci_grace_or_die) and the
failed ones of a PR's counted checks (ci_counted_failed), which `review base-ci`
reads too. The Base CI module answers in this module's verdict words. The
Actions run and the job a check's link names are read here (linked_run,
linked_job): the run for `review rerun` and the Rerun and Base breakage
modules, the job for `review ci-log` and the Breakage issue module.

`review ci [--no-wait] [<pr>]` waits on the flow's PR or the one given: the
grace counted from the push, read from the head's remote-tracking reflog
(ci_push_time, #475), skipped when the repo shows no evidence of CI
(no_ci_evidence, #476, ADR-0032); the required checks while the grace
remains, then the counted ones - within one call, the required scope is asked
no more once it has answered none after the grace; the total stored from the
first call (orch/wait.py's StoredTotal, a provisional Guard before its key is known),
each call blocking at most ORCH_WAIT_BLOCK seconds and exiting 75 while the
wait is not over. It adds the plugin's git exclude lines before its first
write, as no init may have run in the clone. `--no-wait` is one pass of it
that writes nothing. The rate limits it meets go through the gh adapter's
Limits, handed the open wait, or told the call never waits. ci_probe, one look
over one scope, is what doctor's CI check reads.

It also holds the CI gate `pr ready` and `review ready` run before they
mark a PR ready (ci_ready_gate), with the helpers under it - which checks count
(ci_counted_scopes, and ci_counted, its one look that always asks the
required scope), one look at them (ci_counted_probe), its classification
(ci_classify) and the unreachable verdict (ci_unreachable). Every
classification is a Verdict record, its word one of the VERDICT_* words and
its details unindented, turned into the lines printed only by its lines().
"""
from __future__ import annotations

import re
from typing import Callable, List, Mapping, NamedTuple, Optional, Sequence, Tuple, Union

from orch.common import (ORCH_DIR_NAME, die, is_number, lines_print, plain_number,
                         require_poll_knobs, warn)
from orch.flow_state import recorded_number
from orch.gh import Check, CommitCheck, GhFailed, PrLook, gh_reason
from orch.git_helpers import exclude_orch_dirs
from orch.markdown import code_block, code_span
from orch.wait import Guard, StoredTotal, still_running, wait_block

# --- the CI gate ---------------------------------------------------------------

# The indent of a classification's detail lines, like doctor's remedies.
CI_DETAIL_INDENT = "      "
# The buckets of a failed or cancelled check: what ci_classify calls failing,
# what review rerun and review ci-log act on, and what the Base CI module
# picks a base branch commit's failed checks by.
FAILING_BUCKETS = ("fail", "cancel")
# The bucket of a check that has not finished.
PENDING_BUCKETS = ("pending",)


def checks_in(checks: Sequence[Union[Check, CommitCheck]], buckets: Sequence[str]) -> List[str]:
    """The names of the <checks>, a PR's or a commit's, in one of
    <buckets>."""
    return [check.name for check in checks if check.bucket in buckets]


# Where an Actions run's id starts in a check's link.
RUNS_SEGMENT = "/actions/runs/"


def linked_run(link: str) -> str:
    """The id of the Actions run a check's <link> names; "" where it names
    none."""
    run = link.rpartition(RUNS_SEGMENT)[2].partition("/")[0]
    return run if RUNS_SEGMENT in link and plain_number(run) else ""


# A link to a job of an Actions run, with the job's id.
JOB_LINK = re.compile(re.escape(RUNS_SEGMENT) + "[0-9].*/job/([0-9]+)")


def linked_job(link: str) -> str:
    """The id of the Actions job a check's <link> names; "" where it names
    none."""
    found = JOB_LINK.search(link)
    return found.group(1) if found else ""


# What a check whose name is empty or only whitespace is called in a comment, an
# issue, printed output or the dashboard.
NAMELESS_CHECK = "a check with no name"


def check_words(name: str) -> str:
    """The check <name> as plain text names it: as it is, or, for a blank name,
    the words NAMELESS_CHECK."""
    return name if name.strip() else NAMELESS_CHECK


def check_span(name: str) -> str:
    """The check <name> as a comment names it: a code span, or, for a blank
    name, which no code span can show, the words NAMELESS_CHECK."""
    return code_span(name) if name.strip() else NAMELESS_CHECK


def ci_names_block(names: Sequence[str]) -> str:
    """The checks <names> as a comment lists them: one a line in a code block,
    so that a name, which others chose, @mentions nobody, and a blank one said
    in words."""
    return code_block(["- " + check_words(" ".join(name.split())) for name in names], "text")


# The verdict words, printed as they are: every Verdict carries one. A
# base branch's unfinished checks read as running (orch/base_ci.py), a PR's as
# pending.
VERDICT_GREEN = "green"
VERDICT_NONE = "none"
VERDICT_PENDING = "pending"
VERDICT_FAILING = "failing"
VERDICT_UNREACHABLE = "unreachable"
VERDICT_RUNNING = "running"
# The words whose details name checks, though a base branch's verdict (`review
# base-ci`) names the commit first, then its checks; the details of the other
# words are reasons or notes.
CHECK_NAMING_VERDICTS = (VERDICT_FAILING, VERDICT_RUNNING)


class Verdict(NamedTuple):
    """One classification of a PR's checks, or of a base branch's for it: its
    <word>, one of the VERDICT_* words, and its <details>, the lines that say
    more, without indent."""

    word: str
    details: Tuple[str, ...] = ()

    def lines(self) -> List[str]:
        """The verdict as printed: its word, then each detail indented, a blank
        one said in words (check_words) where the word is one of
        CHECK_NAMING_VERDICTS."""
        details = list(self.details)
        if self.word in CHECK_NAMING_VERDICTS:
            details = [check_words(name) for name in self.details]
        return [self.word] + [CI_DETAIL_INDENT + detail for detail in details]

    def deliver(self) -> int:
        """Prints the verdict's lines and returns the exit code they end a
        command with: 1 for failing or unreachable, else 0."""
        lines_print(self.lines())
        return 1 if self.word in (VERDICT_FAILING, VERDICT_UNREACHABLE) else 0


def ci_unreachable(detail: str) -> Verdict:
    """The `unreachable` Verdict with <detail> its one detail, the one
    spelling of both."""
    return Verdict(VERDICT_UNREACHABLE, (detail,))


def ci_classify(checks: Optional[List[Check]], stderr: str) -> Verdict:
    """One read of a PR's checks classified into a Verdict. <checks> is None
    for a read that failed, with gh's <stderr>: unreachable, its detail the
    reason. No checks is none; any failed or cancelled check is failing, each
    name a detail, as it is, "" for a check with no name; else any pending one
    is pending; else green."""
    if checks is None:
        return ci_unreachable(gh_reason(stderr))
    if not checks:
        return Verdict(VERDICT_NONE)
    failed = tuple(checks_in(checks, FAILING_BUCKETS))
    if failed:
        return Verdict(VERDICT_FAILING, failed)
    if any(c.bucket in PENDING_BUCKETS for c in checks):
        return Verdict(VERDICT_PENDING)
    return Verdict(VERDICT_GREEN)


def ci_read_classify(read: Callable[[], List[Check]]) -> Verdict:
    """One read of a PR's checks, <read>, made and classified (ci_classify):
    a read that raises GhFailed is unreachable, naming gh's reason. The one
    shape of ci_probe, ci_counted_probe and CiCall.probe's counted read
    (CiCall.counted_read), which differ only in the read they hand it."""
    try:
        checks = read()
    except GhFailed as failed:
        return ci_classify(None, failed.stderr)
    return ci_classify(checks, "")


def ci_counted_scopes(gh, pr: int, required_none: bool) -> Tuple[List[Check], bool]:
    """Which checks count for a PR: the required checks where any are
    reported, else every check. ci_look_counted applies the same rule to a
    look that already holds both scopes, so a change to the rule is made in
    both. They share no helper: this one must not read every check where
    required ones are reported. <required_none> True says the required scope
    is already known to answer none, so it is not asked again and every
    check is read alone. Returns the counted checks and whether the required
    scope answered none - True when its read was skipped - for a caller that
    keeps that answer. A failed read raises GhFailed, so it stays apart from
    an empty answer. No grace: a caller that waits does so before calling
    it."""
    if not required_none:
        required = gh.pr_checks(pr, "required")
        if required:
            return required, False
    return gh.pr_checks(pr, "all"), True


def ci_counted(gh, pr: int) -> List[Check]:
    """The checks that count for a PR, in one look: ci_counted_scopes with
    the required scope always asked, for the callers that read once and keep
    nothing."""
    return ci_counted_scopes(gh, pr, False)[0]


def ci_counted_failed(gh, pr: int) -> Tuple[str, ...]:
    """The names of the failed checks among PR <pr>'s counted ones
    (ci_counted), none where it is not failing. Raises GhFailed on a failed
    read."""
    verdict = ci_classify(ci_counted(gh, pr), "")
    return verdict.details if verdict.word == VERDICT_FAILING else ()


def ci_counted_probe(gh, pr: int) -> Verdict:
    """ci_classify's classification of PR <pr>'s counted checks
    (ci_counted)."""
    return ci_read_classify(lambda: ci_counted(gh, pr))


def ci_look_counted(look: PrLook) -> List[Check]:
    """The checks that count in <look>, one read of a PR that holds both scopes,
    by ci_counted_scopes's rule."""
    return look.required or look.checks


def ci_look_classify(look: PrLook) -> Verdict:
    """ci_classify's classification of the checks that count in <look>
    (ci_look_counted)."""
    return ci_classify(ci_look_counted(look), "")


def ci_ready_gate(gh, pr: int, code: int = 1, hint: str = "") -> None:
    """The check before PR <pr> is marked ready: one look, no grace and no
    polling, through ci_counted. It only refuses; `review ci` keeps the
    waiting. Failed and unreadable checks die, exit <code>, " - <hint>"
    appended where one is given; pending ones warn on stderr and return;
    green or none return silently."""
    verdict = ci_counted_probe(gh, pr)
    if verdict.word == VERDICT_FAILING:
        # Each name stripped of its leading spaces, a blank one said in words.
        names = ", ".join(check_words(name).lstrip(" ") for name in verdict.details)
        message = "PR #%s has failed checks: %s" % (pr, names)
    elif verdict.word == VERDICT_UNREACHABLE:
        [reason] = verdict.details
        message = "PR #%s checks cannot be read: %s" % (pr, reason.lstrip(" "))
    else:
        if verdict.word == VERDICT_PENDING:
            warn("PR #%s checks are still pending" % pr)
        return
    die(message + (" - " + hint if hint else ""), code)


# --- review ci -----------------------------------------------------------------

# How long `review ci` waits and how often it looks, read from the
# environment rather than from positional arguments, with their defaults: the
# 60-second grace is what stops a repo whose checks have not registered yet
# being declared CI-less, and a test that could not turn it down would take a
# minute to prove it works.
CI_GRACE = ("ORCH_CI_GRACE", "60")
CI_TIMEOUT = ("ORCH_CI_TIMEOUT", "900")
CI_INTERVAL = ("ORCH_CI_INTERVAL", "10")

NO_CI_SIGNALS = ("no CI signals found: no workflow files in the head, no required checks on %s,"
                 " no checks or statuses on earlier PR commits or the %s tip")
# A workflow file, as the head's tree listing is matched line by line.
WORKFLOW_FILE = re.compile(r"\.ya?ml$")
FULL_SHA = re.compile(r"[0-9a-f]{40}")


def ci_knob(env: Mapping[str, str], knob: Tuple[str, str]) -> str:
    """<knob>'s value as <env> sets it, else its default: unset and empty
    alike."""
    name, default = knob
    return env.get(name, "") or default


def require_grace_number(grace: str, code: int) -> None:
    """Dies, exit <code>, when <grace>, the grace as text, is no number."""
    if not is_number(grace):
        die("%s is not a number: %s" % (CI_GRACE[0], grace), code)


def ci_grace_or_die(env: Mapping[str, str], code: int = 1) -> float:
    """`review ci`'s grace in seconds, as <env> sets it. Dies, exit <code>,
    on one that is no number (require_grace_number)."""
    grace = ci_knob(env, CI_GRACE)
    require_grace_number(grace, code)
    return float(grace)


def ci_probe(gh, pr: int, scope: str) -> Verdict:
    """One look at PR <pr>'s checks in <scope> - "required", else every
    check - classified (ci_classify) into a Verdict.
    pr_checks answers none for a repo with no checks and fails for an API
    that would not answer or an answer it could not read, so the two
    meanings an empty read could carry stay apart. Doctor's CI check reads
    this, over the required scope."""
    return ci_read_classify(lambda: gh.pr_checks(pr, scope))


def ci_push_time(git, oid: str, branch: str) -> Optional[int]:
    """When the PR's head <oid> was pushed, in epoch seconds: the newest
    reflog entry of head branch <branch>'s remote-tracking ref whose new
    value is <oid>. None when there is no such entry - pushed from another
    machine, or a reflog that is not kept - and the grace then counts from
    the wait's first call."""
    if not oid or not branch:
        return None
    ref = "refs/remotes/origin/" + branch
    if not git.ref_exists(ref):
        return None
    return next((date for sha, date in git.reflog_dates(ref) or [] if sha == oid), None)


def no_ci_evidence(gh, git, head: str, base: str, pr: int) -> bool:
    """Whether the repo shows no evidence of CI, for review ci's grace
    (#476, ADR-0032): True only when all four signals read as absent -
    workflow files in the PR head's tree, read locally; required checks on
    the base branch, by classic protection or a ruleset; a check run or
    commit status on an earlier commit of the PR; and one on the base tip.
    False on the first signal present or unreadable: a false "has CI" costs
    a minute of grace, a false "no CI" marks a PR ready over checks nobody
    verified. Recomputed on every call that needs it (while the grace
    remains, or for a `none` verdict's detail line), so a workflow the PR
    itself adds is always seen."""
    if not head or not base:
        return False
    # A head this clone has never fetched is unreadable, not empty.
    if not git.has_commit(head):
        return False
    names = git.tree_names(head, ".github/workflows/")
    if names is None or any(WORKFLOW_FILE.search(line)
                            for name in names for line in name.split("\n")):
        return False
    try:
        if gh.branch_required_checks(base):
            return False
        if "required_status_checks" in gh.branch_rules(base):
            return False
        # The base tip's answer, then each PR commit's, from one read. The
        # refs read's head is skipped by SHA, not by position: a push landing
        # between the two reads leaves a newer last commit, judged as an
        # earlier one.
        tip, commits = gh.pr_commits_checked(pr)
    except GhFailed:
        return False
    if tip != "no":
        return False
    for sha, answer in commits:
        if not FULL_SHA.fullmatch(sha) or answer not in ("yes", "no"):
            return False
        if sha != head and answer != "no":
            return False
    return True


class CiCall:
    """One review ci call's PR and what it learnt of it: <pr>, the PR's
    number as given or recorded, <n>, that PR as gh calls take it
    (recorded_number: a recorded PR that is no number goes to gh as it is),
    <given> whether it was given on the command line, <env> the environment
    it runs under, <grace>, <timeout> and <interval> the ORCH_CI_GRACE,
    ORCH_CI_TIMEOUT and ORCH_CI_INTERVAL <env> sets (ci_knob), and, once
    read, the PR's head SHA ("" when the read failed), head branch and base
    branch, how long before the wait's first call the head was pushed
    (push_age, 0 when unknown). Whether the repo shows no evidence of CI
    anywhere is read lazily, by no_ci(), only from probe. The required-none
    memo, False when the call starts, says the required scope answered none
    to a read made after the grace, so this call need not ask it again; like
    no_ci()'s evidence it lasts for this one call only and is never stored
    with the wait's total, so each new call asks the required scope
    afresh."""

    def __init__(self, gh, git, pr: str, given: bool, env: Mapping[str, str]) -> None:
        self.gh = gh
        self.git = git
        self.pr = pr
        self.n = recorded_number(pr)
        self.given = given
        self.env = env
        self.grace = ci_knob(env, CI_GRACE)
        self.timeout = ci_knob(env, CI_TIMEOUT)
        self.interval = ci_knob(env, CI_INTERVAL)
        self.head = self.head_ref = self.base = ""
        self.unread: Optional[str] = None
        self.push_age = 0
        self._no_ci: Optional[bool] = None
        self._required_none = False

    def refs_read(self) -> None:
        """The PR's refs read; a failed read leaves the head "" and gh's
        stderr in <unread>, None after a read that worked."""
        try:
            read = self.gh.pr_state_refs(self.n)
        except GhFailed as failed:
            self.head = ""
            self.unread = failed.stderr
            return
        self.head, self.head_ref, self.base = read.head_oid, read.head, read.base

    def unread_verdict(self) -> Optional[Verdict]:
        """The `unreachable` Verdict, gh's reason in its detail, the call
        stops with when the PR it was given by number could not be read; None
        when the refs were read, or for the flow's PR, whose unread refs only
        key its total by PR and which goes on. Prints nothing."""
        if self.unread is None or not self.given:
            return None
        return ci_unreachable("could not read PR #%s: %s" % (self.pr, gh_reason(self.unread)))

    def push_age_read(self, start: int) -> None:
        """Sets push_age from the head's push before <start>, the wait's
        first call; it stays 0 when that push is unknown."""
        if not self.head:
            return
        pushed = ci_push_time(self.git, self.head, self.head_ref)
        if pushed is not None and pushed < start:
            self.push_age = start - pushed

    def no_ci(self) -> bool:
        """Whether the repo shows no evidence of CI anywhere (no_ci_evidence),
        read on first use and kept for the rest of this call only, so each
        new call reads it afresh. With no evidence of CI anywhere, there is
        nothing for the grace to wait on; it replaces only the wait - the
        unfiltered probe still runs, so a check already reported on the head
        gives its verdict as before."""
        if self._no_ci is None:
            self._no_ci = no_ci_evidence(self.gh, self.git, self.head, self.base, self.n)
        return self._no_ci

    def probe(self, elapsed: float) -> Tuple[Verdict, bool]:
        """One probe of the PR's checks: its Verdict, and whether it answered
        `none` from the required checks while the grace remains. Branch
        protection's required checks decide it wherever it names any: gh
        cannot tell "this repo requires nothing" from "what it requires has
        not registered yet", so the grace is spent waiting on the required
        set, and only once it is spent or skipped does the read widen to
        every check (counted_read). Widening sooner is how an unrelated green
        check gets mistaken for a required one that never arrived. Once a
        widened read's required scope answers none, the call's later probes
        read every check alone, so a required check first registering after
        that is seen from the next call on; the reads inside the grace never
        set that memo. The
        evidence of CI is read only while the grace remains, or for a widened
        `none`, which only a spent or skipped grace reaches: its Verdict
        carries the detail saying which, so every gh read of a waiting pass
        is made here, before its rate-limit check. The detail is added here
        rather than in ci_probe, so doctor's lines are unchanged."""
        if self.push_age + elapsed < float(self.grace) and not self.no_ci():
            verdict = ci_probe(self.gh, self.n, "required")
            return verdict, verdict.word == VERDICT_NONE
        verdict = ci_read_classify(self.counted_read)
        if verdict.word != VERDICT_NONE:
            return verdict, False
        if self.no_ci():
            detail = NO_CI_SIGNALS % (self.base, self.base)
        else:
            detail = "nothing reported before the %ss grace ran out" % self.grace
        return verdict._replace(details=verdict.details + (detail,)), False

    def counted_read(self) -> List[Check]:
        """The PR's counted checks (ci_counted_scopes), the required scope
        skipped once it has answered none after the grace in this call: the
        answer is kept for the rest of this call only, so each new call asks
        the required scope afresh. A failed read raises GhFailed, keeping
        nothing."""
        checks, self._required_none = ci_counted_scopes(self.gh, self.n, self._required_none)
        return checks

    def deliver(self, verdict: Verdict) -> Optional[int]:
        """Prints a terminal <verdict>'s lines and returns its status: 0 for
        green or none, 1 for failing or unreachable; None, printing nothing,
        for pending."""
        if verdict.word == VERDICT_PENDING:
            return None
        return verdict.deliver()


def ci_once(call: CiCall, clock: Callable[[], float]) -> int:
    """`review ci --no-wait`: one pass of the probe the waiting form
    repeats. It reads no total, never sleeps and writes no state, wait file
    or guard; where the loop would sleep it prints `pending`. A rate limit
    is given up on at once. The push age counts from this call's start.
    Dies, exit 2, when the call's grace is no number."""
    require_grace_number(call.grace, 2)
    call.gh.limits.no_wait = True
    start = int(clock())
    call.refs_read()
    unread = call.unread_verdict()
    if unread is not None:
        return unread.deliver()
    call.push_age_read(start)
    verdict, grace_none = call.probe(0)
    return Verdict(VERDICT_PENDING).deliver() if grace_none else verdict.deliver()


def ci_wait(call: CiCall, root: str, clock: Callable[[], float],
            sleep: Callable[[float], None]) -> int:
    """`review ci`: polls until a verdict or ORCH_CI_TIMEOUT. Two clocks: the
    timeout counts from the wait's first call (the stored total), the grace
    from the push. The total belongs to the PR and its head commit, or to
    the PR alone when the head cannot be read, and is forgotten once a call
    delivers an outcome. Each call blocks at most ORCH_WAIT_BLOCK seconds,
    ending as still running (75) while the wait is not over. The refs read
    runs before the wait's key is known, so a provisional guard stands in
    for it: a limit the block cannot hold ends the call as still running
    with no total yet. The plugin's directories are git-excluded after the
    knob checks, before that guard makes the wait folder; dies, exit 2, on a
    knob or when they cannot be."""
    require_poll_knobs([(CI_GRACE[0], call.grace), (CI_TIMEOUT[0], call.timeout),
                        (CI_INTERVAL[0], call.interval)], 2)
    block = wait_block(call.env, 2)
    exclude_orch_dirs(call.git, 2)
    orch_dir = "%s/%s" % (root, ORCH_DIR_NAME)
    guard = Guard.open(orch_dir, call.pr, block, clock, sleep, code=2)
    call.gh.limits.wait = guard
    call.refs_read()
    if not guard.limited_check():
        return still_running(block)
    unread = call.unread_verdict()
    if unread is not None:
        return unread.deliver()
    total = StoredTotal.open(orch_dir, "review ci %s %s" % (call.pr, call.head), block, clock,
                             sleep, call_start=guard.call_start, code=2)
    call.gh.limits.wait = total
    elapsed = total.taken()
    call.push_age_read(int(total.start))
    while True:
        verdict, grace_none = call.probe(elapsed)
        if not total.limited_check():
            return still_running(block)
        status = None if grace_none else call.deliver(verdict)
        if status is None and (grace_none or elapsed < float(call.timeout)):
            if not total.tick(call.interval):
                return still_running(block)
            elapsed = total.taken()
            continue
        if status is None:
            # Still pending at the cap is an answer we do not have, not a
            # green one: the loop stops rather than marking a PR ready over
            # something nothing ever verified.
            timed_out = ci_unreachable("checks were still pending after %ss" % call.timeout)
            status = timed_out.deliver()
        break
    # Every terminal verdict leaves the loop with its status, so the stored
    # total is forgotten in this one place.
    total.forget()
    return status
