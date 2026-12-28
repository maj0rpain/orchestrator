"""orch.sh's pr noun (ADR-0067): `pr open` and `pr publish`, with the
helpers they share - the requested PR's issue, title, body file and labels
as one record (PrRequest), the push-then-issue-line step
(pr_push_and_body), open_pr, the update path's check and writes
(pr_open_checked, pr_rewrite), pr_record_on_branch, pr_label_value,
pr_labels_check and
the PR-writing standard's body check (pr_body_check) - the verbs that need
no flow state, `pr release`, `pr comment`, `pr comments`, `pr fetch`, `pr
read` and `pr update`, the verbs that act on the branch's open PR's draft
state, `pr draft` and `pr ready`, and the current branch's open PR,
current_open_pr, which the review-pass noun uses too. orch.sh hands the noun
to the package, and the bash pr module is gone: each helper ported from it
keeps the name it had there, with its messages and its order of steps, save
the departures below.

A branch's open PR has one rule, branch_open_listed, which answers the
listing's record of it; branch_open_pr answers that record's number alone.
current_open_listed asks the rule of the current branch, and current_open_pr
answers its number alone. pr open asks the rule of the flow's branch before
it creates and pr publish of the current branch before it creates (#5883),
so a PR GitHub holds open there that the local record does not - an earlier
run died between the create and the record - is recorded and updated
(pr_adopt, publish_found), never opened a second time.

run(argv, context) takes the arguments after `pr`, as orch.sh hands them on,
and the run's context, and returns the exit code; every error dies through
orch.common.die, with bash's messages and in bash's order of guards and side
effects, save where a departure below says otherwise. An op it does not run
dies with bash's "unknown pr op" refusal, naming every op. Five departures.
First, an issue or PR number is read in canonical form (canonical_number,
recorded_number): the messages and the issue line of pr publish give its issue
without leading zeros, and pr open names and prints a recorded PR so, state's
`007` as `7`, where bash kept each as written; and pr release's Closes lines
give each referenced issue so, once each, so a merged PR body's `Closes #012`
closes issue 12, where bash kept the first spelling seen. Second, pr comment,
pr update and pr release read the body file once and hand gh that text, where
bash sent the file as it stood at the write: a body file pr comment or pr
update cannot read dies `could not read <path>` before any GitHub call, pr
comment's exit 2, where bash had gh fail on it at the post, or compared the
empty line it read; pr open and pr publish still read theirs again after the
push, as bash did; pr fetch names a file it cannot write; and bash's deaths
over a temp file for the body are gone from every verb. Third, pr update holds
the whole leading run of issue lines the PR's body opens with
(leading_issue_lines), where bash compared the first line alone: it refuses a
file that drops, changes, reorders or adds a line after the first, which bash
accepted, and names several lines in a message bash never had; and the body
check finds a heading below a line that opens with an inline span in three
backticks, where bash read that line as a code fence and refused the body as
lacking the heading. Fourth, pr open and pr publish look for an open PR on the
branch before they push, and record and update the one they find, saying so,
where bash went on to ask GitHub for a second (#5883); pr open reads a recorded
PR once, one message for its failure, where bash read its state and its
branches apart; the open-tickets refusal of both passes over a sub-issue of
another repository, left out of the listing with a warning, where bash took its
number as an open ticket of this repo's; pr draft and pr ready take the
draft flag from the listing that finds the PR, where bash read the PR again for
it and died `read PR #<n>`, exit 2, when that failed; and pr ready refuses over
a failed check with no name, said in words, where bash passed over it. Fifth,
pr release closes only what merged since the last release PR was opened, which
its nothing-to-close refusal names, where bash went through every merged PR, so
a failed read of the merged release PRs is a death bash did not have; it reads
the state of the referenced issues alone, and dies `gh could not read the state
of the referenced issues` when that fails, where bash listed every open issue
and died `gh could not list the open issues`; a git config that cannot be read
stops pr release, and pr publish too, where bash read the base setting or the
branch's recorded base as unset; and every PR listing goes to the issue-list
limit and warns when it is cut there, where bash cut some at gh's own default
and warned of none. What a gh failure's reason says apart from bash,
orch/gh.py names.

Bash cached the default branch for its process, so pr open's base fallback
and its issue-line check - and pr publish's recorded base and its check, and
pr release's base and default branch - share one ask of GitHub; one run here
shares it the same way, the memo living on the run's carrier of the
default-branch lookup (LookupAdapters), as side_checkout.py's sweep hands its
carrier, and so its answer, to the closes it makes. The open-tickets refusal is
orch.ticket's require_no_open_tickets, called directly.

pr draft and pr ready (#967) turn the current branch's open PR into a draft,
or mark it ready, for a standalone review pass whose spec questions hold the
PR or no longer do. The draft flag comes from the listing that finds the PR
(open_pr_draft_flag), never from a read of its own. Stateless, with pr
comment's exit codes: 0 done, a PR already in that state included, saying
so - so the caller reads no draft state; 1 only when the branch has no open
PR; 2 for everything else, a refusal included. A branch an active flow holds
is refused: its PR changes state only through the review loop (review ready
and its Ready conditions). pr ready makes one look at the PR's counted checks
first, through the CI module's ci_ready_gate (orch/ci.py).
"""
from __future__ import annotations

import os
import re
from typing import Callable, List, NamedTuple, Optional, Sequence, Set, Tuple, TypeVar, Union

from orch import comments
from orch.base import CheckoutRun, base_branch_into, default_branch, recorded_base_into
from orch.branch_record import branch_record_set
from orch.checkout import BoundCheckout
from orch.ci import ci_ready_gate
from orch.common import (canonical_number, die, file_or_die, file_write_atomic, first_line,
                         is_positive_int, lines_of, plain_number, read_raw, stdout_write, warn,
                         without_cr)
from orch.flow_state import (STATE_UNREADABLE_MSG, StateUnreadable, flow_base_fallback_into,
                             flow_holding_phase, flow_state_file, recorded_number,
                             require_state_read, require_value, state_write_many)
from orch.gh import (ListedPr, MergedPrCreated, gh_or_die, label_listed, merged_prs_from_phrase,
                     merged_prs_phrase, open_prs_phrase)
from orch.git import git_failed, git_push_reason
from orch.markdown import unfenced_lines
from orch.repo import REPO_REMEDY
from orch.ticket import require_no_open_tickets
from orch.trust import trust_filter_prs

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

T = TypeVar("T")

# Every op of the pr noun, as its unknown-op refusal names them.
OPS = "open|publish|release|comment|comments|fetch|read|update|draft|ready"

OPEN_USAGE = "usage: orch.sh pr open <title> <body-file> [--label <name>]..."
PUBLISH_USAGE = ("usage: orch.sh pr publish <issue> <title> <body-file> [--draft]"
                 " [--label <name>]...")

# The PR-writing standard's required headings (#1387) for pr open and pr
# publish, written once: both require all of them, and pr_body_check's Door
# and Blast Radius rules key on the Merge Danger one. pr release meets a
# smaller standard, Summary alone.
PR_MERGE_DANGER_HEADING = "Merge Danger"
PR_BODY_HEADINGS = ("Summary", "Evidence", PR_MERGE_DANGER_HEADING)

DOOR = "**Door:**"
BLAST_RADIUS = "**Blast Radius:**"

# An issue reference pr release counts in a merged PR's body: Refs, Closes,
# Fixes or Resolves, in any case and anywhere on a line, not inside a word -
# not every closing form GitHub knows, so prose such as "a quick fix #12" is
# never mistaken for one.
_REFERENCE = re.compile(r"(?:^|[^\w])(?:refs|closes|fixes|resolves):?\s+#([0-9]+)", re.IGNORECASE)


def listing_or_die(listing: str, read: Callable[..., T], *args, code: int = 1) -> T:
    """What <read> answers for <args>: a read of the PR listing its messages
    name by the phrase <listing>. A GitHub that cannot be read, and an answer
    that does not parse, die with <code>."""
    return gh_or_die("list " + listing, read, *args, code=code,
                     unparsed=listing + " could not be read")


def current_open_pr(gh, checkout: BoundCheckout, code: int) -> Optional[int]:
    """The number of the open PR current_open_listed answers, or None when
    it answers none; it dies with <code> as that does."""
    listed = current_open_listed(gh, checkout, code)
    return None if listed is None else listed.number


def current_open_listed(gh, checkout: BoundCheckout, code: int) -> Optional[ListedPr]:
    """The open PR of the branch checked out in <checkout>, as
    branch_open_listed answers it, or None when the branch has none. Every
    other failure dies with <code>: a detached HEAD, through the handle's
    refusal; no repo (checked here, after the detached-HEAD check, so
    nothing reaches gh unpinned); a GitHub that cannot be read; a listing
    that does not parse."""
    branch = checkout.branch_or_die(code)
    if not gh.pin():
        die(REPO_REMEDY, code)
    return branch_open_listed(gh, branch, code)


def branch_open_pr(gh, branch: str, code: int = 1) -> Optional[int]:
    """The number of the open PR branch_open_listed answers for <branch>, or
    None when it answers none; it dies with <code> as that does."""
    listed = branch_open_listed(gh, branch, code)
    return None if listed is None else listed.number


def branch_open_listed(gh, branch: str, code: int) -> Optional[ListedPr]:
    """<branch>'s open PR, into any base, as the adapter's ListedPr record:
    the newest the Trust module trusts - its PR filter dropping the fork
    PRs, with its one line when it drops any - or None when the branch has
    none. A GitHub that cannot be read, and a listing that does not parse,
    die with <code>."""
    prs = listing_or_die(open_prs_phrase(branch, ""), gh.prs_open, branch, code=code)
    kept = trust_filter_prs(branch, prs)
    if not kept:
        return None
    return kept[0]


# --- the shared steps ---------------------------------------------------------


def pr_label_value(usage: str, names: Sequence[str], value: Optional[str]) -> None:
    """Dies, naming --label, unless <value>, the argument after it, is a
    label name: neither absent, empty nor one of the option <names>. Any
    other name is taken as given: gh refuses one the repo does not have,
    before it opens the PR."""
    if not value or value in names:
        die("--label needs a label name - " + usage)


def pr_options(args: List[str], usage: str, names: Sequence[str]) -> Tuple[bool, List[str]]:
    """The options after a command's positional arguments, each of <names>
    - --label, repeatable, and --draft where named: whether --draft was
    given, and the labels in order. Any other argument dies naming it."""
    draft = False
    labels: List[str] = []
    i = 0
    while i < len(args):
        if args[i] == "--draft" and "--draft" in names:
            draft = True
            i += 1
        elif args[i] == "--label":
            value = args[i + 1] if i + 1 < len(args) else None
            pr_label_value(usage, names, value)
            labels.append(value)
            i += 2
        else:
            die("unknown option: %s - %s" % (args[i], usage))
    return draft, labels


def pr_body_problems(text: str, required: Sequence[str]) -> List[str]:
    """Every piece of the PR-writing standard (#1387) <text> lacks or gets
    wrong, in bash's order: an exact `## <heading>` line for each of
    <required> - and, when Merge Danger is one of them, exactly one Door
    line reading one-way or two-way and a Blast Radius line with a value,
    both under ## Merge Danger before the next H2. Structure only, never
    wording or order (ADR-0027): lines inside fenced code blocks are
    skipped, so a Summary visual can neither satisfy nor break it. Each
    line's trailing blanks and CR are ignored."""
    lines = [line.rstrip(" \t\r") for line in lines_of(text)]
    seen = set()
    section = None
    doors = blasts = 0
    bad_doors: List[str] = []
    empty_blast = False
    for _, line in unfenced_lines(lines):
        if line.startswith("## "):
            section = line[3:]
            seen.add(section)
            continue
        if section != PR_MERGE_DANGER_HEADING:
            continue
        if line.startswith(DOOR):
            doors += 1
            value = line[len(DOOR):].lstrip(" \t")
            if value == "":
                bad_doors.append("an empty %s value" % DOOR)
            elif value not in ("one-way", "two-way"):
                bad_doors.append("%s value '%s' is not one-way or two-way" % (DOOR, value))
        elif line.startswith(BLAST_RADIUS):
            blasts += 1
            if line[len(BLAST_RADIUS):].lstrip(" \t") == "":
                empty_blast = True
    problems: List[str] = []
    under = " under ## " + PR_MERGE_DANGER_HEADING
    for heading in required:
        if heading not in seen:
            problems.append("no ## %s heading" % heading)
        if heading != PR_MERGE_DANGER_HEADING:
            continue
        if not doors:
            problems.append("no %s line%s" % (DOOR, under))
        problems.extend(bad_doors)
        if doors > 1:
            problems.append("a second %s line%s" % (DOOR, under))
        if not blasts:
            problems.append("no %s line%s" % (BLAST_RADIUS, under))
        elif empty_blast:
            problems.append("an empty %s value" % BLAST_RADIUS)
    return problems


def pr_body_check(body_file: str, required: Sequence[str]) -> str:
    """The text of <body_file>, read once: dies, naming in one message every
    problem pr_body_problems finds in it against the <required> headings -
    or naming the file when it cannot be read. Run after the caller's
    argument and state checks, which it would otherwise mask, and before any
    push or create, so a refusal leaves nothing behind for the caller to
    undo. pr release sends the returned text, so the text it checks is the
    text it sends; pr open and pr publish ignore it, and pr_push_and_body
    reads the file again, dying on a failed read."""
    text = read_raw(body_file)
    if text is None:
        die("could not read the PR body from %s - no PR was opened" % body_file)
    problems = pr_body_problems(text, required)
    if problems:
        die("the PR body does not meet the PR-writing standard - no PR was opened: "
            + "; ".join(problems))
    return text


class PrRequest(NamedTuple):
    """The PR pr open or pr publish is asked for: the issue its issue line
    names - from flow state for pr open, from its arguments for pr publish -
    and the title, the body file and the labels it must carry, as its
    arguments give them. The branch, the base and the draft flag travel
    apart, since the update path follows the PR's own base."""
    issue: str
    title: str
    body_file: str
    labels: Sequence[str]


class PrNaming(NamedTuple):
    """The wording the update path's messages use: pr_phrase for the PR it
    updates, branch_phrase for the branch it must be on and base_phrase for
    the base its issue line is checked against - pr open's (FLOW_NAMING)
    from flow state, pr publish's (BRANCH_NAMING) from the branch alone,
    since it has no flow state to speak of."""
    pr_phrase: str
    branch_phrase: str
    base_phrase: str


FLOW_NAMING = PrNaming("recorded in state", "the flow's branch", "the flow's base")
BRANCH_NAMING = PrNaming("open on its branch", "the current branch", "the branch's recorded base")


def pr_push_and_body(cmd: CheckoutRun, branch: str, base: str, request: PrRequest,
                     outcome: str) -> str:
    """The one place the push-then-issue-line rule lives, for open_pr and
    pr_rewrite: pushes <branch> to origin, then answers the text of
    <request>'s body file, read again, behind its issue line - Closes into
    the default branch, so GitHub links the PR as a closer, Refs into any
    other base, since GitHub acts on a closing keyword only there. A failed
    push, or a body file that cannot be read after it, dies naming
    <outcome>, what the failure leaves undone ("no PR was opened", "PR #7
    was not updated")."""
    # Full refs: a tag named like the branch outranks a bare source (#2337).
    failure = cmd.git.push_set_upstream("origin",
                                        "refs/heads/%s:refs/heads/%s" % (branch, branch))
    if failure is not None:
        die("could not push branch %s to origin - %s: %s"
            % (branch, outcome, git_push_reason(failure.stderr)))
    keyword = "Closes" if base == default_branch(cmd.adapters).name else "Refs"
    text = read_raw(request.body_file)
    if text is None:
        die("could not write the PR body from %s - %s" % (request.body_file, outcome))
    return "%s #%s\n\n%s" % (keyword, request.issue, text)


def open_pr(cmd: CheckoutRun, branch: str, base: str, request: PrRequest, draft: bool) -> int:
    """Pushes <branch> and opens its PR into <base> under <request>'s
    title, the body behind its issue line (pr_push_and_body) - a draft under
    <draft>, carrying each of the request's labels from creation (#1299) -
    and answers its number. Once the PR exists it records the number on the
    branch (pr_record_on_branch). A create that fails after the PR opened -
    gh's label mutation failing, or no PR URL printed - dies before that
    record: the next run of pr open or pr publish finds the PR on the branch
    (branch_open_pr)."""
    body = pr_push_and_body(cmd, branch, base, request, "no PR was opened")
    number = gh_or_die("open the PR for branch %s (issue #%s)" % (branch, request.issue),
                       cmd.adapters.gh().pr_create, base, branch, request.title,
                       draft=draft, labels=request.labels, body=body)
    pr_record_on_branch(cmd, branch, number)
    return number


def pr_record_on_branch(cmd: CheckoutRun, branch: str, number: int) -> None:
    """Records PR <number> on <branch> as branch.<b>.orchestrator-pr
    (#1200), so a busy check tells, locally, that the branch's work is
    handed off; a failed record only warns: the PR is open either way, and
    the branch merely stays busy."""
    if git_failed(branch_record_set(cmd.git, branch, pr=str(number))):
        warn("could not record PR #%d on branch %s - it counts as busy until you switch off it"
             % (number, branch))


def pr_adopt(cmd: CheckoutRun, state_file: str, branch: str, number: int) -> None:
    """pr open's record of PR <number>, found open on the flow's <branch>
    though flow state records no PR (#5883) - an earlier run that opened it
    and died before recording it: recorded on the branch
    (pr_record_on_branch), then as `pr` in flow state at <state_file>, a
    failed write dying with the branch record left in place, so the next
    run finds the PR again - then one line saying so."""
    pr_record_on_branch(cmd, branch, number)
    state_write_many(state_file, {"pr": number})
    warn("PR #%d is open on branch %s but was not recorded in state - it is updated rather than"
         " a second one opened, and is now recorded in state" % (number, branch))


def pr_open_checked(gh, pr: Union[int, str], branch: str, base: str,
                    naming: PrNaming) -> Tuple[str, bool]:
    """The update path's check of PR <pr>, as a gh adapter call takes it
    (recorded_number), named in its messages as <naming> says, on one read of
    it: it must be open on <branch>, else it dies naming it and creates none.
    Answers the base its issue line follows - the PR's own, warning when that
    is not <base> - and whether the PR is a draft."""
    read = gh_or_die("read PR #%s, %s" % (pr, naming.pr_phrase), gh.pr_state_refs, pr)
    if read.state != "OPEN":
        die("PR #%s, %s, is %s, not open - no PR was opened or updated"
            % (pr, naming.pr_phrase, read.state))
    if read.head != branch:
        die("PR #%s, %s, is on branch %s, not %s %s - no PR was opened or updated"
            % (pr, naming.pr_phrase, read.head, naming.branch_phrase, branch))
    line_base = read.base or base
    if line_base != base:
        warn("PR #%s targets %s, not %s %s - its issue line follows the PR's base"
             % (pr, line_base, naming.base_phrase, base))
    return line_base, read.draft


def pr_rewrite(cmd: CheckoutRun, pr: Union[int, str], branch: str, line_base: str,
               request: PrRequest) -> None:
    """The update path's writes to PR <pr>, as a gh adapter call takes it,
    checked open on <branch> (pr_open_checked): it pushes, then writes
    <request>'s title, its body (issue line included, as on creation, from
    <line_base>) and each of its labels the PR lacks, removing none. A
    failed push dies before any PR write; a failed write dies naming it and
    each write already landed. A rerun repeats every write."""
    gh = cmd.adapters.gh()
    outcome = "PR #%s was not updated" % pr
    body = pr_push_and_body(cmd, branch, line_base, request, outcome)
    gh_or_die("write the title of PR #%s" % pr, gh.pr_title_edit, pr, request.title)
    landed = ["the title"]
    gh_or_die("write the body of PR #%s" % pr, gh.pr_body_edit, pr, body=body,
              hint="already written: " + ", ".join(landed))
    landed.append("the body")
    if not request.labels:
        return
    have = gh_or_die("read the labels of PR #%s" % pr, gh.pr_labels, pr,
                     hint="already written: " + ", ".join(landed))
    for label in request.labels:
        if label_listed(have, label):
            continue
        gh_or_die("add the label '%s' to PR #%s" % (label, pr), gh.pr_label_add, pr, label,
                  hint="already written: " + ", ".join(landed))
        landed.append("the label '%s'" % label)


def publish_found(cmd: CheckoutRun, number: int, branch: str, base: str, request: PrRequest,
                  draft: bool) -> None:
    """pr publish's update of PR <number>, found open on <branch> (#5883) -
    an earlier run that opened it and died partway: recorded on the branch
    (pr_record_on_branch), then one line saying so, then checked open there
    (pr_open_checked, against the branch's recorded <base>). Under <draft> a
    ready PR is turned back into a draft before the push, so the hold lands
    before anything else can fail, a failed turn dying with nothing pushed
    or written; without it a draft stays one, with a warning naming pr
    ready - pr publish never marks a PR ready. Then rewritten to <request>
    (pr_rewrite). The branch record stays whatever fails after it, so a
    rerun finds the PR again."""
    pr_record_on_branch(cmd, branch, number)
    warn("PR #%d is open on branch %s - it is updated rather than a second one opened"
         % (number, branch))
    line_base, is_draft = pr_open_checked(cmd.adapters.gh(), number, branch, base, BRANCH_NAMING)
    if draft and not is_draft:
        gh_or_die("turn PR #%d into a draft" % number, cmd.adapters.gh().pr_draft, number,
                  hint="PR #%d was not updated" % number)
    if is_draft and not draft:
        warn("PR #%d is a draft and stays one - pr publish never marks a PR ready; mark it ready"
             " with orch.sh pr ready" % number)
    pr_rewrite(cmd, number, branch, line_base, request)


def pr_labels_check(gh, pr: int, labels: Sequence[str]) -> None:
    """With <labels> named, reads PR <pr>'s labels back and dies naming the
    PR and each label it lacks - or, where the read fails, relaying gh's
    reason. gh adds the labels in a separate mutation after the create
    (#1299), so a create that succeeded does not prove they landed. Called
    only once the PR is recorded, so the record survives either death."""
    if not labels:
        return
    have = gh_or_die("read the labels of PR #%d, open and recorded on its branch" % pr,
                     gh.pr_labels, pr)
    missing = ["'%s'" % label for label in labels if not label_listed(have, label)]
    if not missing:
        return
    if len(missing) == 1:
        die("PR #%d is open but lacks the label %s - add it by hand" % (pr, missing[0]))
    die("PR #%d is open but lacks the labels %s - add them by hand" % (pr, ", ".join(missing)))


# --- the verbs ----------------------------------------------------------------


def pr_open(args: List[str], cmd: CheckoutRun) -> None:
    """`pr open <title> <body-file> [--label <name>]...`: the flow's own PR,
    opened from its branch into its base as a draft - the review loop has
    not run yet, so marking it ready is the loop's success condition - and
    recorded in state and on the branch; or, with a PR already recorded,
    that PR - as a gh adapter call takes it (recorded_number) - checked open
    on the flow's branch (pr_open_checked) and rewritten (pr_rewrite), with
    no listing made. With none recorded, it first lists the flow's branch's
    open PRs (branch_open_pr), after the body check and the open-tickets
    refusal and before the push: a PR found there is recorded (pr_adopt)
    and updated as a recorded one is, its draft state left alone, and a
    listing GitHub cannot answer dies with nothing pushed, created or
    recorded. Prints the PR's number."""
    state_file = flow_state_file(cmd.checkout.directory)
    state = require_state_read(state_file, cmd.env, ("issue", "branch", "base", "pr"), 1)
    if len(args) < 2:
        die(OPEN_USAGE)
    title, body_file = args[:2]
    _, labels = pr_options(args[2:], OPEN_USAGE, ("--label",))
    if not os.path.isfile(body_file):
        die("body file not found: " + body_file)
    issue, branch, recorded = state["issue"], state["branch"], state["pr"]
    require_value("issue", issue)
    require_value("branch", branch)
    request = PrRequest(issue, title, body_file, labels)
    base = flow_base_fallback_into(state["base"], cmd.adapters)
    pr_body_check(body_file, PR_BODY_HEADINGS)
    require_no_open_tickets(cmd.adapters.gh(), issue, "pr open")
    pr: Union[int, str]
    if recorded:
        pr = recorded_number(recorded)
    else:
        found = branch_open_pr(cmd.adapters.gh(), branch)
        if found is None:
            number = open_pr(cmd, branch, base, request, True)
            state_write_many(state_file, {"pr": number})
            pr_labels_check(cmd.adapters.gh(), number, labels)
            stdout_write("%d\n" % number)
            return
        pr_adopt(cmd, state_file, branch, found)
        pr = found
    line_base, _ = pr_open_checked(cmd.adapters.gh(), pr, branch, base, FLOW_NAMING)
    pr_rewrite(cmd, pr, branch, line_base, request)
    stdout_write("%s\n" % pr)


def pr_publish(args: List[str], cmd: CheckoutRun) -> None:
    """`pr publish <issue> <title> <body-file> [--draft] [--label <name>]...`:
    the PR-opening boundary a quick implementation calls. Stateless: it
    opens a PR on the current branch into its recorded base and reads and
    writes no flow state - not a draft, since a quick implementation's
    review pass already ran, unless --draft holds it for a human's ruling on
    a spec question (#967). It first lists the current branch's open PRs
    (branch_open_pr), after the body check and the open-tickets refusal and
    before the push: a PR found there is recorded on the branch and updated
    rather than a second opened (publish_found), and a listing GitHub
    cannot answer dies with nothing pushed, created or recorded. No message
    it prints speaks of flow state or a flow. Prints the PR's number."""
    if len(args) < 3:
        die(PUBLISH_USAGE)
    issue, title, body_file = args[:3]
    draft, labels = pr_options(args[3:], PUBLISH_USAGE, ("--draft", "--label"))
    if not os.path.isfile(body_file):
        die("body file not found: " + body_file)
    if not plain_number(issue):
        die("issue must be a plain issue number, got: " + issue)
    issue = canonical_number(issue)
    request = PrRequest(issue, title, body_file, labels)
    branch = cmd.checkout.branch_or_die()
    base = recorded_base_into(cmd.adapters, branch)
    pr_body_check(body_file, PR_BODY_HEADINGS)
    require_no_open_tickets(cmd.adapters.gh(), issue, "pr publish")
    found = branch_open_pr(cmd.adapters.gh(), branch)
    if found is not None:
        publish_found(cmd, found, branch, base, request, draft)
        stdout_write("%d\n" % found)
        return
    number = open_pr(cmd, branch, base, request, draft)
    pr_labels_check(cmd.adapters.gh(), number, labels)
    stdout_write("%d\n" % number)


def referenced_issues(bodies: str) -> List[int]:
    """The issue numbers <bodies> refers to (_REFERENCE), in numeric order
    and once each - so #012 and #12 are one reference to issue 12."""
    found: Set[int] = set()
    for line in bodies.split("\n"):
        for match in _REFERENCE.finditer(line):
            found.add(int(match.group(1)))
    return sorted(found)


def last_release(cmd: CheckoutRun, base: str, default: str) -> Optional[MergedPrCreated]:
    """The last release PR from <base> into <default>: of the merged PRs
    between them, fork PRs dropped (trust_filter_prs), the one with the
    greatest creation time, whatever order gh answers in; None when there is
    none (ADR-0075). Dies on a failed read or one that does not parse."""
    merged = listing_or_die(merged_prs_from_phrase(base, default),
                            cmd.adapters.gh().prs_merged_created, base, default)
    kept = trust_filter_prs("%s into %s" % (base, default), merged)
    return max(kept, key=lambda pr: pr.created_at, default=None)


def pr_release(args: List[str], cmd: CheckoutRun) -> Optional[int]:
    """The release PR: carries the base branch in effect back into the
    default branch. Stateless like pr publish, and pushes nothing - the base
    branch is already on origin."""
    usage = "usage: orch.sh pr release [--force] <title> <body-file>"
    force = bool(args) and args[0] == "--force"
    if force:
        args = args[1:]
    if len(args) != 2:
        die(usage)
    title, body_file = args
    if not title:
        die("the title is empty")
    if not os.path.isfile(body_file):
        die("body file not found: " + body_file)
    base = base_branch_into(cmd.adapters)
    default = default_branch(cmd.adapters).name
    if base == default:
        die("the base branch is the default branch (%s) - there is nothing to release;"
            " set another with base set" % default)
    base_into_default = "%s into %s" % (base, default)
    open_prs = listing_or_die(open_prs_phrase(base, default),
                              cmd.adapters.gh().prs_open, base, default)
    kept = trust_filter_prs(base, open_prs)
    if kept:
        die("a release PR from %s is already open: #%d" % (base_into_default, kept[0].number))
    last = last_release(cmd, base, default)
    # Read from the merged PRs' bodies rather than GitHub's closing-issue
    # links: GitHub only links closing keywords on PRs into the default
    # branch, and a Refs line never links at all.
    bodies = listing_or_die(merged_prs_phrase(base, ""), cmd.adapters.gh().prs_merged_bodies,
                            base, last.created_at if last else "")
    refs = referenced_issues(bodies)
    # The read leaves out a number that is no issue, a PR's among them, so only a
    # still-open issue gets a Closes line. It makes no request when nothing is
    # referenced, and a failed one dies under --force too.
    answered = gh_or_die("read the state of the referenced issues",
                         cmd.adapters.gh().issues_state_labels, refs)
    issues = [n for n in refs if n in answered and answered[n][0] == "OPEN"]
    if not issues and not force:
        since = " since release PR #%d was opened" % last.number if last else ""
        die("nothing to close: no PR merged into %s%s refers to a still-open issue"
            " - pass --force to release anyway" % (base, since))
    # Only Summary: a release PR carries PRs already reviewed (#1387).
    body = pr_body_check(body_file, ("Summary",))
    head = "".join("Closes #%d\n" % n for n in issues) + ("\n" if issues else "")
    # Not a draft: nothing after this would ever mark it ready.
    number = gh_or_die("open the release PR from " + base_into_default,
                       cmd.adapters.gh().pr_create, default, base, title, body=head + body)
    stdout_write("%d\n" % number)
    return None


def pr_comment(args: List[str], cmd: CheckoutRun) -> Optional[int]:
    """A stateless post on the current branch's open PR, the PR counterpart
    of issue comment - for a standalone review pass, which records its
    declines there. Three outcomes: 0 posted (printing the PR number), 1 only
    when the branch has no open PR, and 2 for everything else - GitHub
    unreadable, a failed post, a usage error, a missing file, a detached
    HEAD, no repo - so a caller reading 1 never takes a failure for "no
    PR"."""
    if len(args) != 1:
        die("usage: orch.sh pr comment <file>", 2)
    path = args[0]
    body = file_or_die("body", path, 2)
    number = current_open_pr(cmd.adapters.gh(), cmd.checkout, 2)
    if number is None:
        return 1
    gh_or_die("comment on PR #%d" % number, cmd.adapters.gh().pr_comment, number, body=body,
              code=2)
    stdout_write("%d\n" % number)
    return None


def pr_comments(args: List[str], cmd: CheckoutRun) -> Optional[int]:
    """The PR counterpart of issue comments (#418), so a standalone review
    pass reads earlier passes' declines: the trusted comments of the current
    branch's open PR written to the file in issue comments' format. Exits as
    pr comment does: 1, writing nothing, only when the branch has no open
    PR, and 2 for everything else, with the file untouched."""
    if len(args) != 1:
        die("usage: orch.sh pr comments <file>", 2)
    path = args[0]
    number = current_open_pr(cmd.adapters.gh(), cmd.checkout, 2)
    if number is None:
        return 1
    text = comments.rendered(cmd.adapters.gh(), "read the comments of PR #%d" % number,
                             str(number), "pr", code=2)
    if not file_write_atomic(path, text + "\n" if text else ""):
        die("could not write " + path, 2)
    return None


def required_open_pr(cmd: CheckoutRun) -> int:
    """The PR pr fetch and pr update work on: the open PR of the branch
    checked out in <cmd>'s checkout.
    Unlike pr comment, no open PR is an ordinary failure here, since both run
    where a PR is known to exist: every failure dies with exit 1."""
    number = current_open_pr(cmd.adapters.gh(), cmd.checkout, 1)
    if number is None:
        die("no open PR for branch %s" % cmd.checkout.branch())
    return number


def pr_fetch(args: List[str], cmd: CheckoutRun) -> Optional[int]:
    """The PR counterpart of issue fetch: the current branch's open PR's
    body written to the file, every carriage return removed, so GitHub's
    web-UI CRLF lines reach agents as LF, and gh's one newline kept. The
    body is read, then written atomically, so a failed read or write leaves
    the target as it was and no temporary file behind."""
    if len(args) != 1:
        die("usage: orch.sh pr fetch <file>")
    path = args[0]
    number = required_open_pr(cmd)
    body = gh_or_die("read the body of PR #%d" % number, cmd.adapters.gh().pr_body, number)
    if not file_write_atomic(path, body.replace("\r", "") + "\n"):
        die("could not write " + path)
    return None


def leading_issue_lines(text: str) -> List[str]:
    """The Closes/Refs #<issue> lines <text> opens with, each without its
    trailing CR, up to the first line that is not one."""
    lines: List[str] = []
    for raw in lines_of(text):
        line = without_cr(raw)
        if not re.fullmatch(r"(Closes|Refs) #[0-9]+", line):
            break
        lines.append(line)
    return lines


def pr_update(args: List[str], cmd: CheckoutRun) -> Optional[int]:
    """The PR counterpart of issue update, with one guard issue update has
    no need for: the body opens with the Closes/Refs lines pr open, pr
    publish or pr release wrote, one or several, and a correction must never
    drop, change, reorder or add one, so a file that does not open with
    exactly that run of lines is refused and the body left as it was."""
    if len(args) != 1:
        die("usage: orch.sh pr update <file>")
    path = args[0]
    text = file_or_die("body", path)
    number = required_open_pr(cmd)
    current = gh_or_die("read the body of PR #%d" % number, cmd.adapters.gh().pr_body, number)
    kept = leading_issue_lines(current)
    if not kept:
        die("PR #%d's body does not open with a Closes/Refs #<issue> line, so there is no issue"
            " line to keep - refusing to replace it" % number)
    if leading_issue_lines(text) != kept:
        noun = "issue line" if len(kept) == 1 else "issue lines"
        quoted = ", ".join("'%s'" % line for line in kept)
        die("%s must open with PR #%d's %s, %s - refusing to replace the body"
            % (path, number, noun, quoted))
    gh_or_die("replace the body of PR #%d" % number, cmd.adapters.gh().pr_body_edit, number,
              body=text)
    return None


def pr_read(args: List[str], cmd: CheckoutRun) -> Optional[int]:
    """`pr read <issue> <file>`: writes the body of the open PR whose body
    opens with the issue line `Closes #<issue>` or `Refs #<issue>` (the
    newest, where several do), a `---` line, then its diff, to <file>. One
    listing carries every body; only the winner's diff is read apart. The
    whole listing must parse, whichever issue each body names. A fork PR is
    ignored, with one stderr line, as the Trust module's PR filter words
    it."""
    if len(args) != 2:
        die("usage: orch.sh pr read <issue> <file>")
    issue_text, path = args
    if not is_positive_int(issue_text):
        die("not an issue number: " + issue_text)
    # The number without its leading zeros: 012 is issue 12, never octal.
    issue = int(issue_text)
    prs = gh_or_die("list the open PRs", cmd.adapters.gh().prs_open_bodies,
                    unparsed="the open PRs for issue #%d could not be read" % issue)
    wanted = ("Closes #%d" % issue, "Refs #%d" % issue)
    named = [pr for pr in prs if first_line(pr.body) in wanted]
    kept = trust_filter_prs("#%d" % issue, named)
    if not kept:
        die("no open PR closes or refers to issue #%d" % issue)
    found = kept[0]
    diff = gh_or_die("read the diff of PR #%d" % found.number, cmd.adapters.gh().pr_diff,
                     found.number)
    text = (found.body + "\n\n---\n" + diff).rstrip("\n") + "\n"
    if not file_write_atomic(path, text):
        die("could not write " + path)
    return None


def open_pr_draft_flag(cmd: CheckoutRun) -> Optional[Tuple[int, bool]]:
    """pr draft's and pr ready's shared front, on <cmd> in its checkout:
    refuses, exit 2, a branch an active flow holds or a state.json that
    cannot be read, then answers the current branch's open PR number and
    whether it is a draft, both from the listing that found it; None when the
    branch has no open PR, as current_open_listed answers."""
    branch = cmd.checkout.branch_or_die(2)
    try:
        hold = flow_holding_phase(flow_state_file(cmd.checkout.directory), branch, "")
    except StateUnreadable:
        die(STATE_UNREADABLE_MSG, 2)
    if hold is not None:
        die("the active flow holds %s at phase %s - its PR changes state only through the"
            " review loop" % (branch, hold.phase), 2)
    listed = current_open_listed(cmd.adapters.gh(), cmd.checkout, 2)
    if listed is None:
        return None
    return listed.number, listed.draft


def pr_draft(args: List[str], cmd: CheckoutRun) -> int:
    """`pr draft`: the current branch's open PR turned into a draft."""
    if args:
        die("usage: orch.sh pr draft", 2)
    found = open_pr_draft_flag(cmd)
    if found is None:
        return 1
    n, is_draft = found
    if is_draft:
        print("PR #%d is already a draft" % n)
        return 0
    gh_or_die("turn PR #%d into a draft" % n, cmd.adapters.gh().pr_draft, n, code=2)
    print("PR #%d is now a draft" % n)
    return 0


def pr_ready(args: List[str], cmd: CheckoutRun) -> int:
    """`pr ready`: the current branch's open draft PR marked ready, once the
    CI gate lets it through."""
    if args:
        die("usage: orch.sh pr ready", 2)
    found = open_pr_draft_flag(cmd)
    if found is None:
        return 1
    n, is_draft = found
    if not is_draft:
        print("PR #%d is already ready" % n)
        return 0
    ci_ready_gate(cmd.adapters.gh(), n, code=2)
    gh_or_die("mark PR #%d ready" % n, cmd.adapters.gh().pr_ready, n, code=2)
    print("PR #%d is now ready" % n)
    return 0


# The ops this noun runs, each taking the arguments after the op and the run's
# CheckoutRun, made from its context, and returning its exit code (None for 0).
VERBS = {
    "open": pr_open,
    "publish": pr_publish,
    "release": pr_release,
    "comment": pr_comment,
    "comments": pr_comments,
    "fetch": pr_fetch,
    "read": pr_read,
    "update": pr_update,
    "draft": pr_draft,
    "ready": pr_ready,
}


def run(argv: List[str], context: RunContext, gh=None) -> int:
    """`orch.sh pr <op> ...` in <context>: the real gh adapter unless a test
    hands in another."""
    op = argv[0] if argv else ""
    verb = VERBS.get(op)
    if verb is None:
        die("unknown pr op: %s (want %s)" % (op or "<none>", OPS))
    cmd = CheckoutRun.of(context, gh)
    code = verb(argv[1:], cmd)
    return 0 if code is None else code
