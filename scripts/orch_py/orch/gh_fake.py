"""The gh adapter's in-process fake, on the gh fake's file store.

FakeGh offers the real adapter's operations (orch.gh.Gh) on the directory
ORCH_GH_FAKE_STORE names, in the layout below, so what one orch.sh process
wrote is there for the next. orch.gh.adapter() picks it whenever
ORCH_GH_FAKE_STORE is set.

Each operation honours the store's failure files under its operation name,
adapter_<the method's name> - read before the operation touches the store:
fail/<operation>, with its fail/<operation>.after and fail/<operation>.times
countdowns, offline, ratelimit and noauth. A failure goes through the real
adapter's rate-limit handling (orch.gh.Limits), the rate_limit read
answering from the store's quota. The reads the store lets lag
(lag/<operation>, .after and .stale) lag, the stale answer read in the shape
the real operation reads gh's. A fifo at hold/<operation> parks the call:
the calling process's pid is written to `held`, and the call waits until
something is written to the fifo.

FakeStore seeds and reads back the store, for a test that runs orch.sh on
it. Its readers answer the parsed values the fake itself reads. These go
through the same per-field helpers FakeGh reads and writes through:
state_of, labels_of, title_of, body_of, comments_of, reason_of and
duplicate_of for an issue; pr_state_of, pr_body_of, pr_comments_of,
draft_of, pr_head_of, pr_base_of, pr_title_of, pr_labels_of,
evidence_reads and checks_reads for a PR; blockers_of, sub_issues_of,
repo_labels and claim_held. Only pr_numbers, comment_reads, reruns and
gh_calls - readers of the top-level prs listing directory and logs - read
their files themselves. repo_labels answers each label as a parsed (name,
colour, description) tuple, in the store's order. A single value it lacks
reads as None, a list as empty. One reader stands apart from these:
settled answers raw files keyed by layout path, as conftest's snapshot
does - every file the store holds with its contents, but the fault
injection and the read-side bookkeeping the layout below names, and
skipping a hold/<operation> fifo.
Its link seeders are sub_issue and blocked_by, between the store's own issues,
and, in another repository, foreign_sub_issue, a parent's sub-issue,
foreign_parent, an issue's parent, and foreign_blocker, an issue's blocker,
which no_foreign_blocker removes. foreign_issue and foreign_closing_pr seed what
a foreign blocker is read as.

Every per-issue and per-PR field, and the edge, claim and repo-label files,
is reached through one module-level helper - a reader/writer pair, with a
clear where an operation removes it, or a path helper for a file or
directory several operations append to, drop from or rewrite - and no other
site joins its path. The top-level knob, log and failure files are exempt
and spell their paths inline: each is built under the store from a constant
name, keyed at most by a branch, job or operation name and never by an issue
or PR number, so no per-issue or per-PR field is spelt there.

The store's layout (#280), the one statement of it. An issue, PR,
sub-issue or claim listing reads only the entries named by a canonical
number, a plain number that is its own canonical_number, so 007 is skipped
and 0 is kept:

  labels           one label per line,
                   "<name><TAB><colour><TAB><description>";
                   absent, the repo has no labels
  issues/<n>/state  OPEN or CLOSED
  issues/<n>/labels one label per line
  issues/<n>/title  the title; absent, an empty one
  issues/<n>/body   the body, byte for byte; absent, an empty one
  issues/<n>/reason a closed issue's reason: completed, not planned or
                    duplicate
  issues/<n>/duplicate_of
                    the issue a duplicate close named; absent, none
  issues/<n>/pull   present, #n is a pull request, not an issue
  issues/<n>/author, issues/<n>/association, issues/<n>/editor,
  issues/<n>/renamer
                    the issue author's login and authorAssociation, the
                    login of the body's last editor and of the title's
                    latest renamer; absent, the author is fake-gh as OWNER
                    and the body is never edited nor the title renamed
  issues/<n>/comments/<k>/{author,created,association,body}
                    the issue's k-th comment: its author's login, its
                    timestamp, its authorAssociation and its body; the
                    association absent, OWNER
                    (GitHub's time of an issue's last change has no file:
                    the listing that answers it derives it from everything
                    under issues/<n>, so it differs once any of that does,
                    but is no real time and need not grow)
  next_issue        the number the next created issue takes; absent, one
                    past the highest the store holds
  issues/<n>/created_at
                    the UTC timestamp the issue was created at; absent, the
                    epoch
  prs/<n>/state     OPEN, CLOSED or MERGED
  prs/<n>/head, prs/<n>/base
                    the head and base branch names
  prs/<n>/title     the title; absent, an empty one
  prs/<n>/author    the login of who opened it; absent, fake-gh
  prs/<n>/body      the body, byte for byte; absent, an empty one
  prs/<n>/mergeable MERGEABLE, CONFLICTING or UNKNOWN; absent, UNKNOWN
  prs/<n>/merge_state
                    the merge state status, such as BLOCKED where the base
                    branch's protection blocks the merge; absent, CLEAN. The
                    fake's merge goes past a BLOCKED one, as GitHub's does for
                    an admin the protection exempts
  prs/<n>/merged_at the UTC timestamp the PR merged at; absent, the epoch
  prs/<n>/merge_commit
                    the merged PR's merge commit SHA; absent, forty zeros
  prs/<n>/created_at
                    the UTC timestamp the PR was opened at; absent, the
                    epoch. pr release's newest-opened merged release PR
                    bounds its merged-bodies read at it
  prs/<n>/closing   the numbers of the Repo's own issues the PR's
                    closingIssuesReferences lists, one per line; absent,
                    none. The store holds no reference to an issue of
                    another repository, which the real adapter leaves out.
                    The merged-PR listing skips an empty line and raises
                    Unparsed on one that is not a plain number
  prs/<n>/draft     present, the PR is a draft
  prs/<n>/labels    the PR's label names, one per line
  prs/<n>/label_events
                    each change of the PR's labels the fake's operations made,
                    oldest first, one "<added|removed><TAB><label><TAB>
                    <login><TAB><timestamp>" a line; absent, none, so a label
                    seeded with no event has no addition
  pr_label_drops    label names, one per line, a PR create never stores -
                    as a gh whose label mutation did not land
  prs/<n>/head_oid  the head commit's SHA; absent, forty zeros; empty, as
                    GitHub's null head
  prs/<n>/url       the PR's URL; absent, https://github.com/o/r/pull/<n>
  prs/<n>/commits   the PR's commit SHAs, one per line, oldest first;
                    absent, the head alone, or none when the head is empty
  prs/<n>/diff      the PR's diff, byte for byte; absent, an empty one
  prs/<n>/comments/<k>/{author,created,association,body}
                    the PR's k-th comment, its files as an issue comment's
  prs/<n>/cross_repository
                    true when the PR comes from a fork; absent, false. The
                    PR listings read it as a bool and raise Unparsed on a
                    flag neither true nor false
  next_pr           the number the next opened PR takes; absent, one past
                    the highest issue or PR number the store holds
  subs/<parent>     the parent's sub-issues, one number per line, in the
                    order they were linked. The sub-issue listings and the
                    parent lookups skip an empty line and raise Unparsed on
                    one that is not a plain number
  foreign_subs/<parent>
                    the parent's sub-issues in other repositories, one
                    "<owner>/<name>#<n>" per line, in the order they were
                    seeded: foreign links, held apart from subs/<parent>. The
                    sub-issue listing skips an empty line and leaves each of
                    the others out, warning as the real one does; no other
                    operation reads or writes them
  foreign_parent/<n>
                    #n's parent in another repository, "<owner>/<name>#<n>":
                    a foreign link, held apart from subs/<parent>; absent, #n
                    has none. The parent lookup and the two listings that
                    carry each issue's parent read #n as having no parent,
                    warning as the real ones do; no other operation reads or
                    writes it
  blocked_by/<n>    the issues #n is blocked by, one number per line, in the
                    order the edges were added. The blocker listings and the
                    open-blocker counts skip an empty line and raise Unparsed
                    on one that is not a plain number
  foreign_blocked_by/<n>
                    the issues of other repositories #n is blocked by, one
                    "<owner>/<name>#<n>" per line, in the order they were
                    seeded: foreign links, held apart from blocked_by/<n>.
                    Each blocker listing skips an empty line; blockers and
                    blockers_states refuse the first of the others, and
                    issue_blockers, issues_any_labelled_rows,
                    issues_open_candidate_rows and issue_flow_row list them
                    after #n's own blockers; the open-blocker counts ignore
                    them, which claims nothing about GitHub's own count, and
                    no other operation reads or writes them
  foreign_issues/<owner>/<name>/<n>/{state,title,reason}
                    issue #n of another repository, its files as an issue's,
                    read by issue_blockers, and its state and reason by
                    issues_any_labelled_rows, issues_open_candidate_rows and
                    issue_flow_row; absent, it is open with an empty title
  foreign_issues/<owner>/<name>/<n>/closing_prs
                    the merged PRs of its own repository that closed it, one
                    "<pr><TAB><base branch><TAB><merge commit>" per line;
                    absent, none
  fail/<operation>  present, every call of that operation fails, non-zero,
                    with the file's contents as gh's stderr
                    (every file under fail/ and lag/ is fault injection a
                    test seeds)
  fail/<operation>.after
                    a countdown: while above zero, each call of that
                    operation succeeds despite fail/<operation> and counts it
                    down
  fail/<operation>.times
                    a countdown: each failing call counts it down, and the
                    call that reaches zero lifts fail/<operation> - a
                    transient failure that clears on its own
  lag/<operation>   a countdown: while above zero, each call of that
                    operation answers stale and counts it down
  lag/<operation>.after
                    a countdown: while above zero, each call of that
                    operation answers current, before its lag starts, and
                    counts it down
  lag/<operation>.stale
                    the stale answer, where the operation takes one
  hold/<operation>  a fifo: present, each call of that operation parks on it
                    until something is written to it, or its writer closes
                    it
  held              the pid of the last process a hold/<operation> fifo
                    parked
  compares/<base>...<head>
                    the head commit compared with the base commit: GitHub's
                    status word (ahead, identical, behind or diverged) on the
                    first line, then one "<SHA><TAB><subject>" a line for each
                    commit the head has and the base does not; absent, GitHub
                    cannot compare the two
  commit_checks/<SHA>
                    the runs of the commit's checks, one "<bucket><TAB>
                    <name><TAB><started><TAB><created><TAB><attempt><TAB>
                    <run><TAB><job>" a line: when the run started, when its check suite
                    was created, its Actions run's attempt number, empty
                    outside Actions, and the ids of the Actions run its link
                    names, empty for no link, and of its job there, a rerun
                    being one more line with a later start; absent, none
  run_starts/<run>  the UTC timestamp the latest attempt of Actions run <run>
                    started at; absent, the epoch
  permissions/<login>
                    the user's permission on the repo: admin, write, read or
                    none; absent, write
  clock             the UTC timestamp stamped on every comment and every PR
                    label change the fake's operations write; absent,
                    2026-01-01T00:00:00Z
  comment_reads     one line per issue-comments read the fake made
  default_branch    the answer to the repo's default branch, byte for byte;
                    absent, gh cannot answer for the repo
  checks/<n>/<scope>
                    PR #n's scripted checks answers for a scope, required
                    or all, one per line - green, failing, cancel,
                    external, tworuns, onerun, mixed, badrunid, comma,
                    spaced, oddnames, namelessfail, pending, oddpending,
                    nameless, unfinished, none, empty or boom - consumed one
                    per call, the last repeating; absent, no checks. The
                    listing of open PRs gives each PR's checks as the script
                    for all answers its next call, and the look at a PR as both
                    scripts do, consuming none
  checks/<n>/<scope>.n
                    how many calls the script has answered
                    (this cursor, comment_reads, prs/<n>/evidence_reads and
                    checks/<n>/reads are read-side bookkeeping)
  checks/<n>/reads  one line per read of PR #n's checks, scripted scope or
                    not; rescripting a scope never resets it
  job_logs/<job>    the failed-step log of Actions job <job>; absent, the
                    log cannot be read
  protection/<branch>
                    the check contexts classic protection requires on the
                    branch, one per line; absent, the branch is unprotected
  rules/<branch>    the type of each ruleset rule on the branch, one per
                    line; absent, none
  check_runs, statuses
                    the refs (SHAs or branch names) that have a check run,
                    or a commit status, one per line; absent, none do
  prs/<n>/evidence_reads
                    one line per adapter_pr_commits_checked read of PR #n
  prs/<n>/evidence_raw
                    present, that read's whole answer, printed as stored
  prs/<n>/no_base_ref
                    present, that read's base tip answer is empty
  reruns            the Actions run ids rerun, one per line, in order
  claims/<issue>    the issue's claim, one TSV line
                    "<issue><TAB><host><TAB><pid><TAB><phase><TAB><started>";
                    absent, the issue is unclaimed
  local_default     gh's own local default repo, as OWNER/REPO; absent,
                    none is set
  no_dependency_summary
                    issue numbers, one per line, whose dependency summary
                    GitHub leaves off: adapter_issue_open_blockers
                    answers no blocker count for them
  user              the token owner read's answer (gh api user's JSON);
                    absent, {"login":"octo","id":4242}
  clone             the repo clone's canned failure, one word: leftover
                    (the directory left with a file in it, failing), notadir
                    (a file left at the target, answering) or stuck (a file
                    left in a read-only directory under the target, so the
                    clone's emptying cannot delete it, failing); absent, the
                    clone is a git repository whose origin is
                    https://github.com/<owner>/<name>.git, or
                    https://<host>/<owner>/<name>.git for a repo cloned as
                    <host>/<owner>/<name>
  clone_resolves_to the [HOST/]OWNER/REPO a clone's repo resolves to, as gh
                    resolves a renamed repo's old name to its current one;
                    absent, the repo named
  gh_calls          one line per unpinned call the fake answered
                    (auth setup-git, api user, repo clone <repo> <dir>), its
                    gh arguments, a failed call included
  no_sub_issues     present, the sub-issues endpoint refuses every issue
  no_comment_url    present, the fake's issue comment URL post answers no
                    URL
  offline           present, every operation fails with a connection error
  ratelimit         present, every operation but the rate_limit read fails
                    as a GitHub API rate limit, with the file's contents as
                    gh's stderr
  quota             the rate_limit read's answer, one
                    "<pool><TAB><remaining><TAB><limit><TAB><reset>" line
                    per pool, or any line a test plants; absent, full pools
  noauth            present, gh is not authenticated: every operation fails
                    as unauthorised (the fake's auth status read fails
                    saying so)
"""
from __future__ import annotations

import fnmatch
import os
import socket
import stat
import time
import zlib
from typing import (Callable, Dict, Iterator, List, Mapping, NamedTuple, Optional, Sequence, Set,
                    Tuple, Union)

from orch import gh as real
from orch.autopilot_session import epoch_iso
from orch.common import (canonical_number, file_lines, file_write, plain_number, read_raw,
                         read_text, rm_f_or_raise, rm_rf_or_raise, stderr_write, trim)
from orch.gh import (COMPLETED, ApprovalPr, AuthoredIssue, AuthoredPr, Authorship, CandidateRow,
                     Check, Checks, Commit, CommitCheck, Comparison, FlowRow, GhFailed, IssueRow,
                     LabelAddition, LabelledBody, LabelledPr, Limits, ListedPr, MergedPr,
                     MergedPrCreated, MergedPrHead, Mergeability, Merged, MergeRefusal, OpenPr,
                     OpenPrBody, PrLook, PrStateRefs, StateRow, Unparsed)
from orch.git import Git
from orch.repo import owner_name, repo_host

# The author of every comment and label change the fake's own operations write,
# and their timestamp where no clock is seeded.
COMMENT_AUTHOR = "fake-gh"
COMMENT_CREATED = "2026-01-01T00:00:00Z"
OFFLINE = "dial tcp: lookup api.github.com: no such host\n"
NOAUTH = "HTTP 401: Bad credentials (https://api.github.com/graphql)\n"
# gh's own primary-limit wording, which the adapter turns into its limit line.
API_LIMIT = "API rate limit exceeded for user ID 1."
# What the auth status says under noauth, where every other operation answers
# NOAUTH.
NOAUTH_STATUS = "You are not logged into any GitHub hosts. To log in, run: gh auth login\n"
# The repo a fake made with no pin judges a link's other end against.
UNPINNED_REPO = "acme/widgets"
# What the token owner read answers where the store holds no user answer.
DEFAULT_USER = '{"login":"octo","id":4242}\n'
# What the store answers for an issue's creation or a PR's merge time it does
# not hold, and for a PR's head SHA.
EPOCH = "1970-01-01T00:00:00Z"
NO_HEAD_OID = "0" * 40
_RUNS = "https://github.com/acme/widgets/actions/runs"
_EXT_CI = "https://ci.example.com/build/9"
# A state GitHub gives a check of each bucket.
BUCKET_STATES = {"pass": "SUCCESS", "skipping": "SKIPPED", "fail": "FAILURE",
                 "cancel": "CANCELLED", "pending": "IN_PROGRESS"}


class SeededCheck(NamedTuple):
    """One run of a commit's check as FakeStore's commit_checks seeds it: its
    bucket, its name, when it <started>, when its check suite was
    <created>, which a rerun keeps, its Actions run's <attempt> number, ""
    for a check outside Actions, the id of the Actions <run> its link names,
    "" for no link, and of its <job> there."""

    bucket: str
    name: str
    started: str = "2026-01-01T00:00:00Z"
    created: str = "2026-01-01T00:00:00Z"
    attempt: str = "1"
    run: str = ""
    job: str = "1"


# gh's line where a PR has no checks.
NO_CHECKS = "no checks reported on the 'topic' branch\n"
# The checks each scripted answer stands for (checks/<n>/<scope> in the store
# layout); boom is a connection error, and none and empty no checks at all -
# none with gh's NO_CHECKS line, empty with no word from gh.
CHECKS_ANSWERS = {
    "green": [Check("pass", "build", _RUNS + "/1/job/1")],
    "failing": [Check("fail", "build", _RUNS + "/4242/job/77"),
                Check("pass", "lint", _RUNS + "/1/job/1")],
    "cancel": [Check("cancel", "build", _RUNS + "/5150/job/9")],
    "external": [Check("pass", "lint", _RUNS + "/1/job/1"), Check("fail", "ext-ci", _EXT_CI),
                 Check("fail", "build", _RUNS + "/4242/job/77")],
    "tworuns": [Check("fail", "build", _RUNS + "/4242/job/77"),
                Check("fail", "test", _RUNS + "/4343/job/78")],
    "onerun": [Check("fail", "build", _RUNS + "/4242/job/77"),
               Check("fail", "test", _RUNS + "/4242/job/78")],
    "mixed": [Check("fail", "build", _RUNS + "/4242/job/77"), Check("fail", "ext-ci", _EXT_CI)],
    "badrunid": [Check("fail", "build", _RUNS + "/12abc")],
    "comma": [Check("fail", "build (linux, x64)", _RUNS + "/4242/job/77")],
    "spaced": [Check("fail", " build", _RUNS + "/4242/job/77"), Check("fail", "   ", "")],
    "oddnames": [Check("fail", "@octocat/build", _EXT_CI), Check("fail", "te`st", _EXT_CI)],
    "namelessfail": [Check("fail", "", ""), Check("pass", "lint", _RUNS + "/1/job/1")],
    "pending": [Check("pending", "build", "")],
    "oddpending": [Check("pending", "@octocat/build", ""), Check("pending", "te`st", "")],
    "nameless": [Check("pending", "", "")],
    "unfinished": [Check("fail", "build", _RUNS + "/4242/job/77"), Check("pending", "lint", "")],
    "none": [],
    "empty": [],
}


def _mode(path: str) -> int:
    """The file's mode, os.stat's; 0 where it is missing."""
    try:
        return os.stat(path).st_mode
    except OSError:
        return 0


def _first_line_or_none(path: str) -> Optional[str]:
    """The file's first line, "" where it is empty; None where it cannot be
    read."""
    text = read_raw(path)
    if text is None:
        return None
    lines = real.lines_of(text)
    return lines[0] if lines else ""


def _first_line(path: str) -> str:
    """The file's first line; "" where it is missing or empty."""
    return _first_line_or_none(path) or ""


def _lines(path: str) -> List[str]:
    """The file's non-empty lines; none where it is unreadable."""
    return [line for line in file_lines(path) if line]


def _stored_lines(path: str) -> List[str]:
    """The file's lines, as `cat` prints them and a capture reads them; none
    where it is absent."""
    return real.lines_of(read_text(path) or "")


def _timestamp_read(path: str) -> str:
    """The UTC timestamp the file holds; the epoch where it is absent."""
    timestamp = read_text(path)
    return EPOCH if timestamp is None else timestamp


def _countdown(path: str) -> bool:
    """True while the count the file holds is above zero, counting it down
    by one; False where it is absent or at zero."""
    text = read_raw(path)
    if text is None:
        return False
    count = real.number_of(text)
    if count <= 0:
        return False
    file_write(path, "%d\n" % (count - 1))
    return True


def _line_append_once(path: str, n: int) -> None:
    """<n> appended to the file as a line of its own, unless a line already
    holds it - the counterpart of _lines_drop."""
    if str(n) not in _lines(path):
        file_write(path, "%d\n" % n, append=True)


def _lines_drop(path: str, line: str) -> None:
    """Every line of the file that is exactly <line> dropped; nothing where
    the file is absent."""
    text = read_raw(path)
    if text is None:
        return
    file_write(path, "".join(kept + "\n" for kept in real.lines_of(text) if kept != line))


def _numbered(directory: str) -> List[str]:
    """The names of the directory's entries, in numeric order."""
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    return sorted(names, key=lambda name: int(name) if plain_number(name) else 0)


def _canonical_numbers(directory: str) -> List[int]:
    """The numbers of the directory's entries named by a canonical number,
    a plain number that is its own canonical_number (0 among them, 007 not),
    so each number names its own entry - in ascending order; none where the
    directory is absent."""
    return [int(name) for name in _numbered(directory)
            if plain_number(name) and canonical_number(name) == name]


def _store_path(store: str, *parts: object) -> str:
    """The path of <parts> under the store at <store>, in the layout this
    module's docstring states."""
    return os.path.join(store, *(str(part) for part in parts))


def _issue_path(store: str, n: int, *parts: str) -> str:
    """The path of <parts> under issue #n's directory in the store."""
    return _store_path(store, "issues", n, *parts)


def _pr_path(store: str, n: int, *parts: str) -> str:
    """The path of <parts> under PR #n's directory in the store."""
    return _store_path(store, "prs", n, *parts)


def _labels_write(store: str, n: int, labels: Sequence[str]) -> None:
    """Issue #n's labels in the store at <store>: exactly <labels>, one a
    line, in order."""
    file_write(_issue_path(store, n, "labels"), "".join(label + "\n" for label in labels))


def _labels(store: str, n: int) -> List[str]:
    """Issue #n's labels in the store at <store>, in order; none where it
    holds none."""
    return _lines(_issue_path(store, n, "labels"))


def _state_write(store: str, n: int, state: str) -> None:
    """Issue #n's state in the store at <store>: <state>, OPEN or CLOSED."""
    file_write(_issue_path(store, n, "state"), state + "\n")


def _state_or_none(store: str, n: int) -> Optional[str]:
    """Issue #n's state in the store at <store>, its state file's first
    line; None where it is absent."""
    return _first_line_or_none(_issue_path(store, n, "state"))


def _state(store: str, n: int) -> str:
    """Issue #n's state in the store at <store>; "" where it is absent, as
    every operation answers a missing state."""
    return _state_or_none(store, n) or ""


def _title_write(store: str, n: int, title: str) -> None:
    """Issue #n's title in the store at <store>."""
    file_write(_issue_path(store, n, "title"), title + "\n")


def _title(store: str, n: int) -> Optional[str]:
    """Issue #n's title in the store at <store>, its trailing newlines
    dropped; None where it is absent."""
    return read_text(_issue_path(store, n, "title"))


def _body_write(store: str, n: int, body: str) -> None:
    """Issue #n's body in the store at <store>, byte for byte."""
    file_write(_issue_path(store, n, "body"), body)


def _body(store: str, n: int) -> Optional[str]:
    """Issue #n's body in the store at <store>, raw; None where it is
    absent."""
    return read_raw(_issue_path(store, n, "body"))


def _pull_write(store: str, n: int) -> None:
    """Issue #n in the store at <store> marked a pull request, not an
    issue."""
    file_write(_issue_path(store, n, "pull"), "")


def _pull(store: str, n: int) -> bool:
    """Whether issue #n in the store at <store> is marked a pull request."""
    return os.path.exists(_issue_path(store, n, "pull"))


def _reason_write(store: str, n: int, reason: str) -> None:
    """Closed issue #n's reason in the store at <store>: <reason>, completed,
    not planned or duplicate."""
    file_write(_issue_path(store, n, "reason"), reason + "\n")


def _reason_clear(store: str, n: int) -> None:
    """Issue #n in the store at <store> left with no close reason."""
    rm_f_or_raise(_issue_path(store, n, "reason"))


def _reason(store: str, n: int) -> Optional[str]:
    """Closed issue #n's reason in the store at <store>; None where it has
    none."""
    return read_text(_issue_path(store, n, "reason"))


def _github_reason(reason: Optional[str]) -> str:
    """A stored close reason as GitHub's state_reason spells it: not planned
    as not_planned, completed and duplicate as they are; "" for none."""
    return (reason or "").replace(" ", "_")


def _state_reason(store: str, n: int) -> str:
    """Issue #n's close reason in the store at <store>, as _github_reason
    spells it; "" where it has none."""
    return _github_reason(_reason(store, n))


def _duplicate_of_write(store: str, n: int, duplicate_of: int) -> None:
    """The issue a duplicate close of #n named, in the store at <store>."""
    file_write(_issue_path(store, n, "duplicate_of"), "%d\n" % duplicate_of)


def _duplicate_of_clear(store: str, n: int) -> None:
    """Issue #n in the store at <store> left with no duplicate named."""
    rm_f_or_raise(_issue_path(store, n, "duplicate_of"))


def _duplicate_of(store: str, n: int) -> Optional[int]:
    """The issue a duplicate close of #n named in the store at <store>;
    None where none did."""
    text = read_text(_issue_path(store, n, "duplicate_of"))
    return None if text is None else int(text)


def _created_at_write(store: str, n: int, created_at: str) -> None:
    """Issue #n's creation time in the store at <store>, a UTC
    timestamp."""
    file_write(_issue_path(store, n, "created_at"), created_at + "\n")


def _created_at(store: str, n: int) -> str:
    """Issue #n's creation time in the store at <store>; the epoch where it
    is absent."""
    return _timestamp_read(_issue_path(store, n, "created_at"))


def _issue_url(n: int) -> str:
    """The URL of issue #n's page."""
    return "https://github.com/o/r/issues/%d" % n


def _updated_at(store: str, n: int) -> str:
    """The time of issue #n's last change: a UTC timestamp made from a
    checksum of every file the store at <store> holds of it, as the module's
    docstring states."""
    checksum = 0
    for directory, inner, names in os.walk(_issue_path(store, n)):
        inner.sort()
        for name in sorted(names):
            path = os.path.join(directory, name)
            held = "%s\n%s\n" % (os.path.relpath(path, store), read_raw(path))
            checksum = zlib.crc32(os.fsencode(held), checksum)
    return epoch_iso(checksum)


def _authorship_write(store: str, n: int, field: str, value: str) -> None:
    """Issue #n's authorship <field> in the store at <store> - author,
    association, editor or renamer - <value>."""
    file_write(_issue_path(store, n, field), value + "\n")


def _authorship(store: str, n: int, field: str) -> Optional[str]:
    """Issue #n's authorship <field> in the store at <store> - author,
    association, editor or renamer; None where it is absent."""
    return read_text(_issue_path(store, n, field))


def _issue_comments_path(store: str, n: int) -> str:
    """The path of issue #n's comments directory in the store at
    <store>."""
    return _issue_path(store, n, "comments")


def _pr_state_write(store: str, n: int, state: str) -> None:
    """PR #n's state in the store at <store>: <state>, OPEN, CLOSED or
    MERGED."""
    file_write(_pr_path(store, n, "state"), state + "\n")


def _pr_state_or_none(store: str, n: int) -> Optional[str]:
    """PR #n's state in the store at <store>, its state file's first line;
    None where it is absent."""
    return _first_line_or_none(_pr_path(store, n, "state"))


def _pr_state(store: str, n: int) -> str:
    """PR #n's state in the store at <store>; "" where it is absent."""
    return _pr_state_or_none(store, n) or ""


def _pr_body_write(store: str, n: int, body: str) -> None:
    """PR #n's body in the store at <store>, byte for byte."""
    file_write(_pr_path(store, n, "body"), body)


def _pr_body(store: str, n: int) -> Optional[str]:
    """PR #n's body in the store at <store>, raw; None where it is absent."""
    return read_raw(_pr_path(store, n, "body"))


def _pr_title_write(store: str, n: int, title: str) -> None:
    """PR #n's title in the store at <store>."""
    file_write(_pr_path(store, n, "title"), title + "\n")


def _pr_title(store: str, n: int) -> Optional[str]:
    """PR #n's title in the store at <store>; None where it is absent."""
    return read_text(_pr_path(store, n, "title"))


def _pr_author_write(store: str, n: int, login: str) -> None:
    """Who opened PR #n."""
    file_write(_pr_path(store, n, "author"), login + "\n")


def _pr_author(store: str, n: int) -> str:
    """The login of who opened PR #n: fake-gh where none is stored."""
    login = read_text(_pr_path(store, n, "author"))
    return COMMENT_AUTHOR if login is None else login


def _pr_head_write(store: str, n: int, head: str) -> None:
    """PR #n's head branch in the store at <store>."""
    file_write(_pr_path(store, n, "head"), head + "\n")


def _pr_head(store: str, n: int) -> Optional[str]:
    """PR #n's head branch in the store at <store>; None where it is
    absent."""
    return read_text(_pr_path(store, n, "head"))


def _pr_base_write(store: str, n: int, base: str) -> None:
    """PR #n's base branch in the store at <store>."""
    file_write(_pr_path(store, n, "base"), base + "\n")


def _pr_base(store: str, n: int) -> Optional[str]:
    """PR #n's base branch in the store at <store>; None where it is
    absent."""
    return read_text(_pr_path(store, n, "base"))


def _pr_labels_write(store: str, n: int, labels: Sequence[str]) -> None:
    """PR #n's labels in the store at <store>: exactly <labels>, one a
    line, in order."""
    file_write(_pr_path(store, n, "labels"), "".join(label + "\n" for label in labels))


def _pr_labels(store: str, n: int) -> List[str]:
    """PR #n's labels in the store at <store>, in order; none where it
    holds none."""
    return _lines(_pr_path(store, n, "labels"))


def _pr_label_events_path(store: str, n: int) -> str:
    """The path of PR #n's label changes in the store at <store>."""
    return _pr_path(store, n, "label_events")


def _pr_label_event_write(store: str, n: int, change: str, label: str, login: str,
                          at: str) -> None:
    """One more label change of PR #n in the store at <store>: <change>,
    added or removed, of <label> by <login> at the UTC timestamp <at>."""
    file_write(_pr_label_events_path(store, n),
               "%s\t%s\t%s\t%s\n" % (change, label, login, at), append=True)


def _pr_label_additions(store: str, n: int) -> List[Tuple[str, LabelAddition]]:
    """Each adding of a label to PR #n in the store at <store>, oldest first:
    the label and its LabelAddition."""
    additions = []
    for line in _lines(_pr_label_events_path(store, n)):
        change, label, login, at = line.split("\t")
        if change == "added":
            additions.append((label, LabelAddition(login, at)))
    return additions


def _compare_path(store: str, base: str, head: str) -> str:
    """The path of the comparison of the commit <head> with the commit <base>
    in the store at <store>."""
    return _store_path(store, "compares", "%s...%s" % (base, head))


def _commit_checks_path(store: str, sha: str) -> str:
    """The path of the checks of the commit <sha> in the store at <store>."""
    return _store_path(store, "commit_checks", sha)


def _run_start_path(store: str, run: int) -> str:
    """The path of the start of Actions run <run>'s latest attempt in the store
    at <store>."""
    return _store_path(store, "run_starts", run)


def _draft_write(store: str, n: int) -> None:
    """PR #n in the store at <store> a draft."""
    file_write(_pr_path(store, n, "draft"), "")


def _draft_clear(store: str, n: int) -> None:
    """PR #n in the store at <store> no longer a draft."""
    rm_f_or_raise(_pr_path(store, n, "draft"))


def _draft(store: str, n: int) -> bool:
    """Whether PR #n in the store at <store> is a draft."""
    return os.path.isfile(_pr_path(store, n, "draft"))


def _pr_comments_path(store: str, n: int) -> str:
    """The path of PR #n's comments directory in the store at <store>."""
    return _pr_path(store, n, "comments")


def _head_oid_write(store: str, n: int, oid: str) -> None:
    """PR #n's head SHA in the store at <store>; empty, GitHub's null
    head."""
    file_write(_pr_path(store, n, "head_oid"), oid + "\n")


def _head_oid(store: str, n: int) -> str:
    """PR #n's head SHA in the store at <store>, the store's one head rule:
    its head_oid as stored, empty included (GitHub's null head), forty zeros
    where absent."""
    oid = read_text(_pr_path(store, n, "head_oid"))
    return NO_HEAD_OID if oid is None else oid


def _commits_write(store: str, n: int, commits: Sequence[str]) -> None:
    """PR #n's commit SHAs in the store at <store>: exactly <commits>, one a
    line, oldest first."""
    file_write(_pr_path(store, n, "commits"), "".join(sha + "\n" for sha in commits))


def _commits_clear(store: str, n: int) -> None:
    """PR #n in the store at <store> left with no commits stored, so its
    head stands for them."""
    rm_f_or_raise(_pr_path(store, n, "commits"))


def _commits(store: str, n: int) -> Optional[List[str]]:
    """PR #n's commit SHAs in the store at <store>, oldest first, as `cat`
    prints them and a capture reads them; None where none are stored."""
    path = _pr_path(store, n, "commits")
    return None if read_raw(path) is None else _stored_lines(path)


def _pr_url_write(store: str, n: int, url: str) -> None:
    """PR #n's URL in the store at <store>."""
    file_write(_pr_path(store, n, "url"), url + "\n")


def _pr_url(store: str, n: int) -> str:
    """PR #n's URL in the store at <store>, its url file's first line;
    https://github.com/o/r/pull/<n> where it is absent."""
    url = _first_line_or_none(_pr_path(store, n, "url"))
    return "https://github.com/o/r/pull/%d" % n if url is None else url


def _diff_write(store: str, n: int, diff: str) -> None:
    """PR #n's diff in the store at <store>, byte for byte."""
    file_write(_pr_path(store, n, "diff"), diff)


def _diff(store: str, n: int) -> Optional[str]:
    """PR #n's diff in the store at <store>, raw; None where it is
    absent."""
    return read_raw(_pr_path(store, n, "diff"))


def _mergeable_write(store: str, n: int, mergeable: str) -> None:
    """PR #n's mergeability in the store at <store>: <mergeable>, MERGEABLE,
    CONFLICTING or UNKNOWN."""
    file_write(_pr_path(store, n, "mergeable"), mergeable + "\n")


def _mergeable(store: str, n: int) -> str:
    """PR #n's mergeability in the store at <store>; UNKNOWN where it is
    absent or empty."""
    return read_text(_pr_path(store, n, "mergeable")) or "UNKNOWN"


def _merge_state_write(store: str, n: int, state: str) -> None:
    """PR #n's merge state status in the store at <store>."""
    file_write(_pr_path(store, n, "merge_state"), state + "\n")


def _merge_state(store: str, n: int) -> str:
    """PR #n's merge state status in the store at <store>; CLEAN where it is
    absent or empty."""
    return read_text(_pr_path(store, n, "merge_state")) or "CLEAN"


def _merged_at_write(store: str, n: int, merged_at: str) -> None:
    """PR #n's merge time in the store at <store>, a UTC timestamp."""
    file_write(_pr_path(store, n, "merged_at"), merged_at + "\n")


def _merged_at(store: str, n: int) -> str:
    """PR #n's merge time in the store at <store>; the epoch where it is
    absent."""
    return _timestamp_read(_pr_path(store, n, "merged_at"))


def _merge_commit_write(store: str, n: int, sha: str) -> None:
    """PR #n's merge commit in the store at <store>."""
    file_write(_pr_path(store, n, "merge_commit"), sha + "\n")


def _merge_commit(store: str, n: int) -> str:
    """PR #n's merge commit in the store at <store>; forty zeros where it is
    absent."""
    return read_text(_pr_path(store, n, "merge_commit")) or NO_HEAD_OID


def _pr_created_at_write(store: str, n: int, created_at: str) -> None:
    """PR #n's creation time in the store at <store>, a UTC timestamp."""
    file_write(_pr_path(store, n, "created_at"), created_at + "\n")


def _pr_created_at(store: str, n: int) -> str:
    """PR #n's creation time in the store at <store>; the epoch where it is
    absent."""
    return _timestamp_read(_pr_path(store, n, "created_at"))


def _closing_write(store: str, n: int, lines: Sequence[str]) -> None:
    """The issues PR #n's closingIssuesReferences lists in the store at
    <store>: exactly <lines>, as given, one a line."""
    file_write(_pr_path(store, n, "closing"), "".join(line + "\n" for line in lines))


def _closing(store: str, n: int) -> Tuple[int, ...]:
    """The issue numbers PR #n's closingIssuesReferences lists in the store
    at <store>; none where it is absent. An empty stored line is skipped,
    and Unparsed is raised on any other line that is not a plain number, as
    the adapter's builder refuses a closing issue that is not a number."""
    lines = _lines(_pr_path(store, n, "closing"))
    for line in lines:
        if not plain_number(line):
            raise Unparsed("PR #%d's stored closing issue is %r" % (n, line))
    return tuple(int(line) for line in lines)


def _cross_repository_write(store: str, n: int, flag: str) -> None:
    """PR #n's cross-repository flag in the store at <store>, as given."""
    file_write(_pr_path(store, n, "cross_repository"), flag + "\n")


def _cross_repository_flag(store: str, n: int) -> bool:
    """PR #n's cross-repository flag in the store at <store> as a bool,
    false where it is absent. Unparsed where it is stored as neither `true`
    nor `false`, as the adapter's builder refuses such a flag."""
    cross = read_text(_pr_path(store, n, "cross_repository"))
    if cross is None:
        return False
    if cross not in ("true", "false"):
        raise Unparsed("PR #%d's stored cross_repository flag is %r" % (n, cross))
    return cross == "true"


def _no_base_ref_write(store: str, n: int) -> None:
    """PR #n's evidence read in the store at <store> left with no answer for
    the base tip."""
    file_write(_pr_path(store, n, "no_base_ref"), "")


def _no_base_ref(store: str, n: int) -> bool:
    """Whether PR #n's evidence read in the store at <store> has no answer
    for the base tip."""
    return os.path.isfile(_pr_path(store, n, "no_base_ref"))


def _evidence_raw_write(store: str, n: int, raw: str) -> None:
    """PR #n's evidence read's whole answer in the store at <store>, byte
    for byte."""
    file_write(_pr_path(store, n, "evidence_raw"), raw)


def _evidence_raw(store: str, n: int) -> Optional[str]:
    """PR #n's evidence read's whole answer in the store at <store>, raw;
    None where it is absent."""
    return read_raw(_pr_path(store, n, "evidence_raw"))


def _evidence_reads_path(store: str, n: int) -> str:
    """The path of PR #n's evidence-read log in the store at <store>, one
    line per read."""
    return _pr_path(store, n, "evidence_reads")


def _checks_path(store: str, n: int) -> str:
    """The path of PR #n's checks directory in the store at <store>."""
    return _store_path(store, "checks", n)


def _checks_script_path(store: str, n: int, scope: str) -> str:
    """The path of PR #n's checks script for <scope> in the store at
    <store>."""
    return os.path.join(_checks_path(store, n), scope)


def _checks_cursor_path(store: str, n: int, scope: str) -> str:
    """The path of the cursor of PR #n's checks script for <scope> in the
    store at <store>: the script's path plus .n, the count of its answers
    read."""
    return _checks_script_path(store, n, scope) + ".n"


def _checks_answered(store: str, n: int, scope: str) -> int:
    """How many calls the script of PR #n's checks for <scope> has answered,
    in the store at <store>."""
    return real.number_of(read_raw(_checks_cursor_path(store, n, scope)) or "")


def _checks_answer(store: str, n: int, scope: str) -> Optional[str]:
    """What the script of PR #n's checks for <scope> answers the next call,
    in the store at <store>, moving nothing: "" for an empty script, None
    where there is none."""
    script = _checks_script_path(store, n, scope)
    if not os.path.isfile(script):
        return None
    answers = file_lines(script)
    i = _checks_answered(store, n, scope)
    return (answers[i] if i < len(answers) else "") or (answers[-1] if answers else "")


def _checks_next(store: str, n: int, scope: str) -> List[Check]:
    """The checks of PR #n that its script for <scope> answers the next call,
    in the store at <store>, moving nothing; none for boom, or no script."""
    return CHECKS_ANSWERS.get(_checks_answer(store, n, scope), [])


def _checks_reads_path(store: str, n: int) -> str:
    """The path of PR #n's checks-read log in the store at <store>, one
    line per read."""
    return os.path.join(_checks_path(store, n), "reads")


def _blocked_by_path(store: str, n: int) -> str:
    """The path of issue #n's blocked-by list in the store at <store>."""
    return _store_path(store, "blocked_by", n)


def _stored_numbers(path: str, n: int, what: str) -> List[int]:
    """The numbers issue #n's list at <path> holds, one a line, in stored
    order; none where the file is unreadable. An empty line is skipped, and
    Unparsed, naming the line as #n's stored <what>, is raised on any other
    line that is not a plain number."""
    lines = _lines(path)
    for line in lines:
        if not plain_number(line):
            raise Unparsed("issue #%d's stored %s is %r" % (n, what, line))
    return [int(line) for line in lines]


def _blockers(store: str, n: int) -> List[int]:
    """The issues #n is blocked by in the store at <store>, in edge order;
    none where it lists none. An empty stored line is skipped, and Unparsed
    is raised on any other line that is not a plain number, as the adapter's
    parsers refuse it."""
    return _stored_numbers(_blocked_by_path(store, n), n, "blocker")


def _foreign_blocked_by_path(store: str, n: int) -> str:
    """The path of the list of the issues of other repositories #n is
    blocked by in the store at <store>."""
    return _store_path(store, "foreign_blocked_by", n)


def _foreign_blockers(store: str, n: int) -> List[str]:
    """The issues of other repositories #n is blocked by in the store at
    <store>, each an <owner>/<name>#<n>, in seeded order; none where it lists
    none."""
    return _lines(_foreign_blocked_by_path(store, n))


def _foreign_issue_path(store: str, repo: str, n: int, field: str) -> str:
    """The path of <field> of issue #n of <repo>, an owner/name other than the
    store's repo, in the store at <store>."""
    return _store_path(store, "foreign_issues", repo, n, field)


def _foreign_closing_prs(store: str, repo: str, n: int) -> List[list]:
    """The merged PRs of <repo> that closed its issue #n in the store at
    <store>, each [number, repository, base branch, merge commit], in seeded
    order."""
    prs = []
    for line in _lines(_foreign_issue_path(store, repo, n, "closing_prs")):
        number, base, merge_commit = line.split("\t")
        prs.append([int(number), repo, base, merge_commit])
    return prs


def _subs_path(store: str) -> str:
    """The path of the directory of sub-issue lists in the store at
    <store>, one file per parent."""
    return _store_path(store, "subs")


def _sub_issues_path(store: str, parent: int) -> str:
    """The path of #parent's sub-issue list in the store at <store>."""
    return os.path.join(_subs_path(store), str(parent))


def _sub_issues(store: str, parent: int) -> List[int]:
    """The sub-issues of #parent in the store at <store>, in link order;
    none where it lists none. An empty stored line is skipped, and Unparsed
    is raised on any other line that is not a plain number, as the adapter's
    parser refuses it."""
    return _stored_numbers(_sub_issues_path(store, parent), parent, "sub-issue")


def _foreign_subs_path(store: str, parent: int) -> str:
    """The path of the list of #parent's sub-issues in other repositories in
    the store at <store>."""
    return _store_path(store, "foreign_subs", parent)


def _foreign_subs(store: str, parent: int) -> List[str]:
    """#parent's sub-issues in other repositories in the store at <store>,
    each an <owner>/<name>#<n>, in seeded order; none where it lists none."""
    return _lines(_foreign_subs_path(store, parent))


def _foreign_parent_path(store: str, n: int) -> str:
    """The path of #n's parent in another repository in the store at
    <store>."""
    return _store_path(store, "foreign_parent", n)


def _foreign_parent(store: str, n: int) -> Optional[str]:
    """#n's parent in another repository in the store at <store>, an
    <owner>/<name>#<n>; None where it has none."""
    return read_text(_foreign_parent_path(store, n))


def _repo_labels_path(store: str) -> str:
    """The path of the repo's labels file in the store at <store>."""
    return _store_path(store, "labels")


def _repo_label_details(store: str) -> List[Tuple[str, str, str]]:
    """The repo's labels in the store at <store>, in the store's order, each
    (name, colour, description); none where the store has no labels file."""
    return real.parse_label_details("\n".join(_lines(_repo_labels_path(store))))


def _claims_path(store: str) -> str:
    """The path of the claims directory in the store at <store>, one file
    per claimed issue."""
    return _store_path(store, "claims")


def _claim_path(store: str, n: int) -> str:
    """The path of issue #n's claim in the store at <store>."""
    return os.path.join(_claims_path(store), str(n))


def _comment_write(directory: str, author: str, created: str, association: str,
                   body: str) -> None:
    """A comment after any <directory> holds: the next number's directory,
    with its author, created, association and body files."""
    k = str(len(_numbered(directory)) + 1)
    comment = os.path.join(directory, k)
    file_write(os.path.join(comment, "author"), author + "\n")
    file_write(os.path.join(comment, "created"), created + "\n")
    file_write(os.path.join(comment, "association"), association + "\n")
    _comment_body_write(directory, k, body)


def _comment_body_write(directory: str, k: str, body: str) -> None:
    """The body of the <k>-th comment under <directory>."""
    file_write(os.path.join(directory, k, "body"), body)


def _approval_pr(store: str, n: int) -> ApprovalPr:
    """PR #n in the store at <store> as a merge approval reads it."""
    return ApprovalPr(state=_pr_state(store, n), draft=_draft(store, n),
                      head_oid=_head_oid(store, n), base=_pr_base(store, n) or "",
                      labels=_pr_labels(store, n))


def _comments(n: int, directory: str) -> List[dict]:
    """The comments under <directory>, numerically ordered, as gh's raw
    objects; each url names issue #n, for an issue and a PR alike."""
    comments = []
    for k in _numbered(directory):
        comment = os.path.join(directory, k)
        comments.append({
            "author": {"login": read_text(os.path.join(comment, "author")) or ""},
            "authorAssociation": read_text(os.path.join(comment, "association")) or "OWNER",
            "createdAt": read_text(os.path.join(comment, "created")) or "",
            "body": read_raw(os.path.join(comment, "body")) or "",
            "url": "%s#issuecomment-%s" % (_issue_url(n), k),
        })
    return comments


class FakeGh:
    """The fake operations on the store at <store>. <env> holds the knobs
    the rate-limit handling and the listing read; <pin>, when given, answers
    pin() as the real adapter's does, else the repo is taken as resolved,
    to UNPINNED_REPO.
    The limit record's main checkout defaults to the pin's git adapter's
    answer, or with no pin to unreadable; a tick or a run replaces that
    default with its own resolved main checkout through
    orch.autopilot.tick_run_of, and the finished sweep with its own before
    its first removal."""

    def __init__(
        self,
        store: str,
        env: Mapping[str, str],
        pin=None,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.store = store
        self.env = env
        self.repo_pin = pin
        self.now = now
        self.limits = Limits(env, self._rate_limit, sleep, now,
                             pin.git.main_checkout if pin is not None else lambda: None)

    def pin(self) -> bool:
        return self.repo_pin is None or self.repo_pin.resolve() is not None

    # --- the store ---

    def _known(self, n: int) -> None:
        """Fails as `gh issue view` does where the store holds no issue #n."""
        if not os.path.isdir(_issue_path(self.store, n)):
            raise GhFailed(
                "GraphQL: Could not resolve to an issue or pull request with the"
                " number of %d. (repository.issue)\n" % n
            )

    def _seeded_failure(self, operation: str) -> Optional[str]:
        """The stderr of the failure the store seeds for <operation>, a
        countdown counted; None where none fails it."""
        if operation != "adapter_rate_limit":
            limited = read_raw(_store_path(self.store, "ratelimit"))
            if limited is not None:
                return limited
        if os.path.isfile(_store_path(self.store, "offline")):
            return OFFLINE
        if os.path.isfile(_store_path(self.store, "noauth")):
            return NOAUTH_STATUS if operation == "adapter_auth_status" else NOAUTH
        fail = _store_path(self.store, "fail", operation)
        stderr = read_raw(fail)
        if stderr is None or _countdown(fail + ".after"):
            return None
        times = read_raw(fail + ".times")
        if times is not None:
            if real.number_of(times) <= 1:
                os.remove(fail)
                os.remove(fail + ".times")
            else:
                file_write(fail + ".times", "%d\n" % (real.number_of(times) - 1))
        return stderr

    def _hold(self, operation: str) -> None:
        """A fifo at hold/<operation> parks the call: it writes this
        process's pid to the store's `held` file and waits until something
        is written to the fifo, or its writer closes it."""
        fifo = _store_path(self.store, "hold", operation)
        if not stat.S_ISFIFO(_mode(fifo)):
            return
        file_write(_store_path(self.store, "held"), "%d\n" % os.getpid())
        with open(fifo, "rb") as held:
            held.readline()

    def _fail_raw(self, operation: str) -> None:
        self._hold(operation)
        stderr = self._seeded_failure(operation)
        if stderr is not None:
            raise GhFailed(stderr)

    def _failing(self, operation: str, compound: bool = False) -> None:
        """Raises the seeded failure of <operation>, through the rate-limit
        handling: a secondary limit seeded is waited out and the failure files
        read again, once - unless the call is a <compound> write."""
        self.limits.run(lambda: self._fail_raw(operation), compound)

    def _lagging(self, operation: str) -> Optional[str]:
        """The stale answer while the operation's lag countdown is above zero,
        counting it down ("" where the lag gave none); else None."""
        lag = _store_path(self.store, "lag", operation)
        if not os.path.isfile(lag) or _countdown(lag + ".after"):
            return None
        if not _countdown(lag):
            return None
        return read_raw(lag + ".stale") or ""

    def _rate_limit(self) -> str:
        self._fail_raw("adapter_rate_limit")
        quota = read_raw(_store_path(self.store, "quota"))
        if quota is not None:
            return quota
        reset = int(self.now()) + 3600
        return "core\t5000\t5000\t%d\ngraphql\t5000\t5000\t%d\n" % (reset, reset)

    def _label_canon(self, name: str) -> str:
        """GitHub's casing rule: the name as the repo's labels hold it in any
        A-Z casing, else as given."""
        for line in _lines(_repo_labels_path(self.store)):
            known = line.split("\t", 1)[0]
            if real.label_listed([known], name):
                return known
        return name

    def _comment_append(self, directory: str, body: str) -> None:
        _comment_write(directory, COMMENT_AUTHOR, self._stamp(), "OWNER", body)

    def _stamp(self) -> str:
        """The timestamp of a write made now: the store's clock."""
        return read_text(_store_path(self.store, "clock")) or COMMENT_CREATED

    def _pr_label_event(self, n: int, change: str, label: str) -> None:
        """PR #n's label <change> of <label>, made now by fake-gh."""
        _pr_label_event_write(self.store, n, change, label, COMMENT_AUTHOR, self._stamp())

    def _pr_known(self, n: int) -> None:
        """Fails as `gh pr view` does where the store holds no PR #n."""
        if not os.path.isdir(_pr_path(self.store, n)):
            raise GhFailed(
                "GraphQL: Could not resolve to a PullRequest with the number of %s."
                " (repository.pullRequest)\n" % n
            )

    def _open_numbers(self) -> List[int]:
        """The open issues the store holds, pull requests left out, oldest
        first."""
        return [n for n in _canonical_numbers(_store_path(self.store, "issues"))
                if not _pull(self.store, n) and _state(self.store, n) == "OPEN"]

    def _labelled_open(self, *labels: str, match: Callable[..., bool] = all) -> List[int]:
        """The open issues carrying every label - with <match> any, any of
        them - cut at the search limit as a labelled listing is."""
        limit = real.effective_issue_list_limit(self.env)
        return [n for n in self._open_numbers()
                if match(real.label_listed(_labels(self.store, n), label)
                         for label in labels)][:limit]

    def _next_number(self, counter_name: str = "next_issue") -> int:
        """The number a new issue takes - or a new PR, under next_pr - the
        counter's, or one past the highest issue or PR number the store
        holds, the two sharing GitHub's numbering; the counter advanced."""
        counter = _store_path(self.store, counter_name)
        seeded = read_text(counter)
        if seeded:
            n = real.number_of(seeded)
        else:
            held = [number for kind in ("issues", "prs")
                    for number in _canonical_numbers(_store_path(self.store, kind))]
            n = max(held, default=0) + 1
        file_write(counter, "%d\n" % (n + 1))
        return n

    # --- issue operations ---

    def issue_body(self, n: int) -> str:
        self._failing("adapter_issue_body")
        self._known(n)
        return _body(self.store, n) or ""

    def issue_json(self, n: int) -> dict:
        self._failing("adapter_issue_json")
        self._known(n)
        return {
            "number": n,
            "title": _title(self.store, n) or "",
            "body": _body(self.store, n) or "",
            "labels": _labels(self.store, n),
        }

    def issue_comments(self, n: int) -> List[dict]:
        file_write(_store_path(self.store, "comment_reads"), "x\n", append=True)
        self._failing("adapter_issue_comments")
        stale = self._lagging("adapter_issue_comments")
        if stale is not None:
            return real.parse_comments(stale)
        self._known(n)
        return _comments(n, _issue_comments_path(self.store, n))

    def issue_authorship(self, n: int) -> Authorship:
        self._failing("adapter_issue_authorship")
        self._known(n)
        return self._authorship_of(n)

    def _authorship_of(self, n: int) -> Authorship:
        """Issue #n's stored Authorship; absent, fake-gh as OWNER, the body
        never edited nor the title renamed."""

        def stored(field: str, absent: str) -> str:
            value = _authorship(self.store, n, field)
            return absent if value is None else value

        return Authorship(author=stored("author", COMMENT_AUTHOR),
                          association=stored("association", "OWNER"),
                          editor=stored("editor", ""), renamer=stored("renamer", ""))

    def issue_state(self, n: int) -> str:
        """PULL for a PR the store holds or an issue number marked pull, the
        stored state otherwise."""
        self._failing("adapter_issue_state")
        if os.path.isdir(_pr_path(self.store, n)):
            return "PULL"
        self._known(n)
        if _pull(self.store, n):
            return "PULL"
        return _state(self.store, n)

    def issue_created_at(self, n: int) -> str:
        """The stored created_at; the epoch where unset."""
        self._failing("adapter_issue_created_at")
        self._known(n)
        return _created_at(self.store, n)

    def issue_state_labels(self, n: int) -> Tuple[str, List[str]]:
        self._failing("adapter_issue_state_labels")
        stale = self._lagging("adapter_issue_state_labels")
        if stale is not None:
            return real.json_record(stale, real.field_labels)
        self._known(n)
        return _state(self.store, n), _labels(self.store, n)

    def issues_state_labels(self, numbers: Sequence[int]) -> Dict[int, Tuple[str, List[str]]]:
        """The stored state and labels of each issue of <numbers> the store
        holds as an issue."""
        if not numbers:
            return {}
        self._failing("adapter_issues_state_labels")
        return {n: (_state(self.store, n), _labels(self.store, n)) for n in numbers
                if os.path.isdir(_issue_path(self.store, n)) and not _pull(self.store, n)}

    def issue_state_labels_body(self, n: int) -> Tuple[str, List[str], str]:
        self._failing("adapter_issue_state_labels_body")
        self._known(n)
        body = (_body(self.store, n) or "").rstrip("\n")
        return _state(self.store, n), _labels(self.store, n), body

    def issue_state_labels_title(self, n: int) -> Tuple[str, List[str], str]:
        self._failing("adapter_issue_state_labels_title")
        self._known(n)
        return _state(self.store, n), _labels(self.store, n), _title(self.store, n) or ""

    def issue_title_labels(self, n: int) -> Tuple[str, List[str]]:
        self._failing("adapter_issue_title_labels")
        stale = self._lagging("adapter_issue_title_labels")
        if stale is not None:
            return real.json_record(stale, real.field_labels)
        self._known(n)
        return _title(self.store, n) or "", _labels(self.store, n)

    def issues_titled_rows(self, label: str) -> List[IssueRow]:
        self._failing("adapter_issues_titled_rows")
        stale = self._lagging("adapter_issues_titled_rows")
        if stale is not None:
            rows = real.foreign_parents_warned(real.json_rows(stale, real.issue_row))
        else:
            rows = [
                IssueRow(n, _state(self.store, n), _title(self.store, n) or "",
                         _labels(self.store, n), self._parent_of(n))
                for n in self._labelled_open(label)
            ]
        real.labelled_limit_warn(self.env, len(rows), label)
        return rows

    def _flow_row(self, n: int) -> FlowRow:
        """Issue #n as a tick reads it, built by the real adapter's builder
        from the facts the store holds, each blocker's cut to the number,
        repository, state and reason a FLOW_ROW_JQ row carries."""
        blockers = [facts[:4] for facts in self._blockers_facts(n)]
        return real.flow_row([n, _state(self.store, n), _title(self.store, n) or "",
                              _labels(self.store, n), self._repo_name(), blockers])

    def issues_open_candidate_rows(self) -> List[CandidateRow]:
        """The open issues, cut as a labelled listing is, each built from its
        stored state, labels, authorship, parent and blockers."""
        self._failing("adapter_issues_open_candidate_rows")
        rows = [CandidateRow(number=n, state=_state(self.store, n), labels=_labels(self.store, n),
                             authorship=self._authorship_of(n), parent=self._parent_of(n),
                             blockers=self._flow_row(n).blockers)
                for n in self._labelled_open()]
        real.issue_list_limit_warn(self.env, len(rows), "the open issues")
        return rows

    def issues_labelled_rows(self, *labels: str) -> List[StateRow]:
        self._failing("adapter_issues_labelled_rows")
        stale = self._lagging("adapter_issues_labelled_rows")
        if stale is not None:
            rows = real.STATE_ROW_LISTING.rows(stale)
        else:
            rows = [StateRow(n, _state(self.store, n), _title(self.store, n) or "",
                             _labels(self.store, n), _issue_url(n), _updated_at(self.store, n))
                    for n in self._labelled_open(*labels)]
        real.labelled_limit_warn(self.env, len(rows), *labels)
        return rows

    def issues_any_labelled_rows(self, *labels: str) -> List[FlowRow]:
        self._failing("adapter_issues_any_labelled_rows")
        stale = self._lagging("adapter_issues_any_labelled_rows")
        if stale is not None:
            rows = real.json_rows(stale, real.flow_row)
        else:
            rows = [self._flow_row(n) for n in self._labelled_open(*labels, match=any)]
        real.any_labelled_limit_warn(self.env, len(rows), *labels)
        return rows

    def issue_flow_row(self, n: int) -> FlowRow:
        self._failing("adapter_issue_flow_row")
        self._known(n)
        return self._flow_row(n)

    def issues_open_titles(self) -> List[Tuple[int, str]]:
        self._failing("adapter_issues_open_titles")
        return [(n, _title(self.store, n) or "")
                for n in reversed(self._open_numbers())]

    def issues_labelled_bodies(self, *labels: str) -> List[LabelledBody]:
        self._failing("adapter_issues_labelled_bodies")
        rows = [
            LabelledBody(n, _labels(self.store, n),
                         (_body(self.store, n) or "").rstrip("\n"))
            for n in self._labelled_open(*labels)
        ]
        real.labelled_limit_warn(self.env, len(rows), *labels)
        return rows

    def issues_labelled_authored(self, label: str) -> List[AuthoredIssue]:
        self._failing("adapter_issues_labelled_authored")
        rows = [self._authored_issue(n) for n in self._labelled_open(label)]
        real.labelled_limit_warn(self.env, len(rows), label)
        return rows

    def issues_labelled_any_state(self, label: str) -> List[AuthoredIssue]:
        self._failing("adapter_issues_labelled_any_state")
        labelled = [n for n in reversed(_canonical_numbers(_store_path(self.store, "issues")))
                    if not _pull(self.store, n)
                    and real.label_listed(_labels(self.store, n), label)]
        return [self._authored_issue(n)
                for n in labelled[:real.effective_issue_list_limit(self.env)]]

    def _authored_issue(self, n: int) -> AuthoredIssue:
        """Issue #<n> as a listing that tells who wrote it gives it."""
        return real.authored_issue([n, _state(self.store, n), self._graphql_reason(n),
                                    *self._authorship_of(n), _body(self.store, n) or ""])

    def issue_create(self, title: str, body: str, labels: Sequence[str]) -> int:
        self._failing("adapter_issue_create")
        n = self._next_number()
        _state_write(self.store, n, "OPEN")
        # GitHub stores an issue's title with its surrounding whitespace trimmed.
        _title_write(self.store, n, trim(title))
        _body_write(self.store, n, body)
        kept: List[str] = []
        for label in labels:
            if not real.label_listed(kept, label):
                kept.append(self._label_canon(label))
        _labels_write(self.store, n, kept)
        return n

    def issue_body_edit(self, n: int, body: str) -> None:
        self._failing("adapter_issue_body_edit")
        self._known(n)
        _body_write(self.store, n, body)

    def issue_comment(self, n: int, body: str) -> None:
        self._failing("adapter_issue_comment")
        self._known(n)
        self._comment_append(_issue_comments_path(self.store, n), body)

    def issue_comment_url(self, n: int, body: str) -> str:
        """The comment appended, and its URL - "" where the store holds
        no_comment_url, as a gh that printed none."""
        self._failing("adapter_issue_comment_url")
        self._known(n)
        directory = _issue_comments_path(self.store, n)
        self._comment_append(directory, body)
        if os.path.exists(_store_path(self.store, "no_comment_url")):
            return ""
        return "%s#issuecomment-%s" % (_issue_url(n), _numbered(directory)[-1])

    def issue_relabel(
        self, n: int, add: Sequence[str] = (), remove: Sequence[str] = ()
    ) -> None:
        # With nothing named, the real one makes no gh call, so nothing fails.
        if not add and not remove:
            return
        self._failing("adapter_issue_relabel")
        self._known(n)
        labels = [have for have in _labels(self.store, n) if not real.label_listed(remove, have)]
        for label in add:
            if not real.label_listed(labels, label):
                labels.append(self._label_canon(label))
        _labels_write(self.store, n, labels)

    def issue_close(
        self,
        n: int,
        reason: str = "",
        comment: str = "",
        duplicate_of: Optional[int] = None,
    ) -> None:
        """Closes the stored issue, as GitHub does: closing one already
        CLOSED succeeds and leaves it as it is, with no comment."""
        self._failing("adapter_issue_close", compound=bool(comment))
        self._known(n)
        if _state(self.store, n) == "CLOSED":
            return
        if comment:
            self._comment_append(_issue_comments_path(self.store, n), comment)
        _state_write(self.store, n, "CLOSED")
        if duplicate_of is not None:
            _reason_write(self.store, n, "duplicate")
            _duplicate_of_write(self.store, n, duplicate_of)
        else:
            _reason_write(self.store, n, reason or COMPLETED)

    def issue_reopen(self, n: int) -> None:
        """The stored issue OPEN again, its close reason and duplicate gone."""
        self._failing("adapter_issue_reopen")
        self._known(n)
        _state_write(self.store, n, "OPEN")
        _reason_clear(self.store, n)
        _duplicate_of_clear(self.store, n)

    # --- label operations ---

    def label_create(self, name: str, colour: str, description: str) -> None:
        """The label added to the store where it has none of that name in
        any A-Z casing; one it has fails the call, as gh does, left as it is."""
        self._failing("adapter_label_create")
        labels = _repo_labels_path(self.store)
        if any(real.label_listed([line.split("\t", 1)[0]], name) for line in _lines(labels)):
            raise GhFailed(
                'label with name "%s" already exists; use `--force` to update its color'
                " and description\n" % name
            )
        file_write(labels, "%s\t%s\t%s\n" % (name, colour, description), append=True)

    def label_upsert(self, name: str, colour: str, description: str) -> None:
        """The label, created or rewritten, in the store: named as the
        store holds it in any A-Z casing, moved to the end."""
        self._failing("adapter_label_upsert")
        labels = _repo_labels_path(self.store)
        name = self._label_canon(name)
        kept = "".join(line + "\n" for line in file_lines(labels)
                       if line.split("\t", 1)[0] != name)
        file_write(labels, "%s%s\t%s\t%s\n" % (kept, name, colour, description))

    def labels(self, limit: int) -> List[str]:
        """The stored labels' names, the first <limit> of them; none where
        the store holds no labels."""
        self._failing("adapter_labels")
        names = [line.split("\t", 1)[0] for line in _lines(_repo_labels_path(self.store))]
        return [name for name in names if name][:limit]

    def labels_detail(self, limit: int) -> List[Tuple[str, str, str]]:
        """The stored labels, the first <limit> of them, each (name, colour,
        description); none where the store holds no labels."""
        self._failing("adapter_labels_detail")
        return _repo_label_details(self.store)[:limit]

    # --- repo operations ---

    def repo_default_branch(self, repo: str) -> str:
        """The stored default_branch answer less its trailing newlines; a
        store with none fails it, as gh does for a repo it cannot resolve."""
        self._failing("adapter_repo_default_branch")
        answer = read_text(_store_path(self.store, "default_branch"))
        if answer is None:
            raise GhFailed(
                "GraphQL: Could not resolve to a Repository with the name '%s'."
                " (repository)\n" % repo
            )
        return answer

    def repo_local_default(self) -> str:
        """The stored local_default's first line; "" where none is set."""
        self._failing("adapter_repo_local_default")
        return _first_line(_store_path(self.store, "local_default"))

    def auth_status(self, host: str) -> None:
        """Answers, as a logged-in gh does, unless the store fails it -
        offline, noauth or a seeded failure."""
        self._failing("adapter_auth_status")

    # --- the autopilot container's unpinned operations ---

    def _unpinned(self, operation: str, args: Sequence[str]) -> None:
        """Records gh's <args> in gh_calls, then fails as the store fails
        <operation>, read before it touches anything else and outside the
        rate-limit handling, as the real unpinned calls run: the stderr
        passed through, as gh's is, and GhFailed carrying none. The pin is
        never read."""
        file_write(_store_path(self.store, "gh_calls"), " ".join(args) + "\n", append=True)
        self._hold(operation)
        stderr = self._seeded_failure(operation)
        if stderr is not None:
            stderr_write(stderr)
            raise GhFailed("")

    def auth_setup_git(self) -> None:
        self._unpinned("adapter_auth_setup_git", ["auth", "setup-git"])

    def api_user(self) -> Tuple[str, str]:
        """The stored user answer, read as gh's; absent, DEFAULT_USER."""
        self._unpinned("adapter_api_user", ["api", "user"])
        answer = read_raw(_store_path(self.store, "user"))
        return real.parse_user(DEFAULT_USER if answer is None else answer)

    def repo_clone(self, repo: str, directory: str) -> None:
        """Acts on disk by the stored clone shape: absent, a git repository
        at <directory> whose origin is the stored clone_resolves_to, else
        <repo>, on its explicit host or github.com;
        leftover, the directory with a file in it, failing; notadir, a file
        at <directory>, answering; stuck, a file the clone's emptying cannot
        delete, in a read-only directory under it, failing."""
        self._unpinned("adapter_repo_clone", ["repo", "clone", repo, directory])
        shape = _first_line(_store_path(self.store, "clone"))
        if shape == "notadir":
            rm_rf_or_raise(directory)
            file_write(directory, "notadir\n")
            return
        if shape in ("leftover", "stuck"):
            leftover = os.path.join(directory, *(["stuck"] if shape == "stuck" else []))
            file_write(os.path.join(leftover, "leftover"), "partial\n")
            if shape == "stuck":
                os.chmod(leftover, 0o555)
            raise GhFailed("")
        name = _first_line(_store_path(self.store, "clone_resolves_to")) or repo
        failure = Git(env=self.env).init_with_origin(
            directory, "https://%s/%s.git" % (repo_host(name) or "github.com", owner_name(name)))
        if failure is not None:
            stderr_write(failure.stderr)
            raise GhFailed("")

    # --- sub-issue and dependency operations ---

    def issue_parent(self, n: int) -> Optional[int]:
        self._failing("adapter_issue_parent")
        return self._parent_of(n)

    def issue_open_blockers(self, n: int) -> Optional[int]:
        """The count of stored blockers still open - None where
        no_dependency_summary lists n. Fails as gh does where the store holds
        no issue #n: the real read of the issue fails there, and a stand-in 0
        would hide that."""
        self._failing("adapter_issue_open_blockers")
        self._known(n)
        if str(n) in file_lines(_store_path(self.store, "no_dependency_summary")):
            return None
        return self._open_count(n)

    def _parent_of(self, n: int) -> Optional[int]:
        """The numerically first stored parent listing #n, or None. A stored
        parent in another repository reads as None, warning as the real
        adapter does."""
        self._known(n)
        foreign = _foreign_parent(self.store, n)
        if foreign is not None:
            real.foreign_parent_warn(n, foreign)
            return None
        for parent in _canonical_numbers(_subs_path(self.store)):
            if n in _sub_issues(self.store, parent):
                return parent
        return None

    def _open_count(self, n: int) -> int:
        """How many of #n's stored blockers are still open."""
        return sum(1 for b in _blockers(self.store, n) if _state(self.store, b) == "OPEN")

    def sub_issues_supported(self) -> Optional[bool]:
        """None where the store holds no issue; False where no_sub_issues is
        present; True otherwise."""
        self._failing("adapter_sub_issues_supported")
        if not _numbered(_store_path(self.store, "issues")):
            return None
        return not os.path.exists(_store_path(self.store, "no_sub_issues"))

    def sub_issues(self, parent: int) -> List[real.SubIssue]:
        """The stored sub-issues, in link order, each with its stored state,
        its count of open blockers and its stored close reason in GitHub's
        state_reason spelling - not planned as not_planned, completed and
        duplicate as they are, "" where it has none, as for every open
        issue. A stored one of another repository is left out, warning as the
        real adapter does."""
        self._failing("adapter_sub_issues")
        stale = self._lagging("adapter_sub_issues")
        if stale is not None:
            rows, foreign = real.parse_sub_issues(stale)
        else:
            self._known(parent)
            rows = [real.SubIssue(n, _state(self.store, n), self._open_count(n),
                                  _state_reason(self.store, n))
                    for n in _sub_issues(self.store, parent)]
            foreign = _foreign_subs(self.store, parent)
        real.foreign_sub_issues_warn(parent, foreign)
        return rows

    def _local_blockers(self, n: int) -> List[int]:
        """#n's stored blockers; a stored one of another repository is
        refused, as the real adapter refuses it."""
        foreign = _foreign_blockers(self.store, n)
        if foreign:
            raise real.foreign_blocker_refusal(n, foreign[0])
        return _blockers(self.store, n)

    def _repo_name(self) -> str:
        """The owner/name of the repo the fake answers for, its pin's taken
        as the one GitHub uses."""
        if self.repo_pin is None:
            return UNPINNED_REPO
        return owner_name(self.repo_pin.resolve().name)

    def _stale_blockers(self, n: int, stale: str) -> List[int]:
        """#n's blockers as the lagged answer <stale> lists them; one of
        another repository is refused, as the real adapter refuses it."""
        rows = real.parse_blockers(stale)
        for row in rows:
            foreign = real.foreign_end(self._repo_name(), row.repository, row.number)
            if foreign is not None:
                raise real.foreign_blocker_refusal(n, foreign)
        return [row.number for row in rows]

    def blockers(self, n: int) -> List[int]:
        self._failing("adapter_blockers")
        stale = self._lagging("adapter_blockers")
        if stale is not None:
            return self._stale_blockers(n, stale)
        self._known(n)
        return self._local_blockers(n)

    def issue_api_id(self, n: int) -> str:
        """#n's number, which stands for the id GitHub gives an issue: the
        fake's own writes name the other issue by its number."""
        self._failing("adapter_issue_api_id")
        self._known(n)
        return str(n)

    def sub_issue_link(self, parent: int, child: int) -> None:
        """The child appended to the parent's stored sub-issues, once."""
        self._failing("adapter_sub_issue_link")
        self._known(parent)
        self._known(child)
        _line_append_once(_sub_issues_path(self.store, parent), child)

    def sub_issue_unlink(self, parent: int, child: int) -> None:
        """The child dropped from the parent's stored sub-issues."""
        self._failing("adapter_sub_issue_unlink")
        self._known(parent)
        self._known(child)
        _lines_drop(_sub_issues_path(self.store, parent), str(child))

    def blocker_add(self, n: int, blocker: int) -> None:
        """The blocker appended to #n's stored blockers, once - GitHub stores
        an edge once however often it is asked for."""
        self._failing("adapter_blocker_add")
        self._known(n)
        self._known(blocker)
        _line_append_once(_blocked_by_path(self.store, n), blocker)

    def blocker_remove(self, n: int, blocker: int) -> None:
        """The blocker dropped from #n's stored blockers."""
        self._failing("adapter_blocker_remove")
        self._known(n)
        self._known(blocker)
        _lines_drop(_blocked_by_path(self.store, n), str(blocker))

    def blockers_states(self, n: int) -> List[Tuple[int, str]]:
        self._failing("adapter_blockers_states")
        self._known(n)
        return [(b, _state(self.store, b)) for b in self._local_blockers(n)]

    def issue_blockers(self, n: int) -> List[real.IssueBlocker]:
        """#n's stored blockers, then its stored ones of other repositories,
        each built by the real adapter's builder from the facts the store
        holds."""
        self._failing("adapter_issue_blockers")
        stale = self._lagging("adapter_issue_blockers")
        if stale is not None:
            return real.json_rows(stale, real.issue_blocker)
        self._known(n)
        own = self._repo_name()
        return [real.issue_blocker([own, *facts]) for facts in self._blockers_facts(n)]

    def _blockers_facts(self, n: int) -> List[list]:
        """The facts of #n's stored blockers, then of its stored ones of other
        repositories, each as _blocker_facts answers it."""
        own = self._repo_name()
        return ([self._blocker_facts(own, b) for b in _blockers(self.store, n)]
                + [self._foreign_blocker_facts(blocker)
                   for blocker in _foreign_blockers(self.store, n)])

    def _blocker_facts(self, own: str, n: int) -> list:
        """Issue #n of the store's repo <own> as an ISSUE_BLOCKERS_JQ row
        holds it after the queried repository's name."""
        closing_prs = [[pr, own, _pr_base(self.store, pr), _merge_commit(self.store, pr)]
                       for pr in _canonical_numbers(_store_path(self.store, "prs"))
                       if _pr_state(self.store, pr) == "MERGED" and n in _closing(self.store, pr)]
        return [n, own, _state(self.store, n), self._graphql_reason(n),
                _title(self.store, n) or "", closing_prs]

    def _graphql_reason(self, n: int) -> Optional[str]:
        """Issue #n's close reason as GraphQL's stateReason spells it."""
        return _state_reason(self.store, n).upper() or None

    def _foreign_blocker_facts(self, blocker: str) -> list:
        """<blocker>, the <owner>/<name>#<n> of an issue of another
        repository, as _blocker_facts answers an own one."""
        repo, _, number = blocker.rpartition("#")
        n = int(number)

        def stored(field: str) -> str:
            return read_text(_foreign_issue_path(self.store, repo, n, field)) or ""

        return [n, repo, stored("state") or "OPEN",
                _github_reason(stored("reason")).upper() or None, stored("title"),
                _foreign_closing_prs(self.store, repo, n)]

    # --- PR operations ---

    def _cut(self, numbers: Iterator[int], search: bool) -> List[int]:
        """A PR listing's newest-first <numbers> cut at the limit the real
        listing is cut at (pr_list_limit), the oldest dropped."""
        return list(numbers)[:real.pr_list_limit(self.env, search)]

    def prs_open(self, head: str, base: str = "") -> List[ListedPr]:
        """The open PRs from <head>, into <base> where one is named, newest
        first, as ListedPr records, the stored draft flag and the fork flag
        read by _cross_repository_flag (Unparsed on one stored as neither
        `true` nor `false`). Cut at the issue-list limit, the oldest dropped,
        with a warning when the cut is reached."""
        self._failing("adapter_prs_open")
        rows = [ListedPr(n, _draft(self.store, n), _cross_repository_flag(self.store, n))
                for n in self._cut(self._prs_open_from(head, base), search=False)]
        real.pr_list_limit_warn(self.env, len(rows), real.open_prs_phrase(head, base),
                                search=False)
        return rows

    def _prs_open_from(self, head: str, base: str) -> Iterator[int]:
        """The numbers of the stored open PRs from <head>, into <base> where
        one is named, newest first - with no fault check and no cut, so
        pr_create's duplicate check never takes prs_open's fault or its
        limit."""
        for n in self._prs("OPEN"):
            if _pr_head(self.store, n) == head and (not base or _pr_base(self.store, n) == base):
                yield n

    def _prs(self, state: str) -> Iterator[int]:
        """The numbers of the stored PRs in <state>, newest first."""
        for n in reversed(_canonical_numbers(_store_path(self.store, "prs"))):
            if os.path.isdir(_pr_path(self.store, n)) and _pr_state(self.store, n) == state:
                yield n

    def prs_open_bodies(self) -> List[OpenPrBody]:
        """Every open PR, newest first, as OpenPrBody records - the stored
        body with every trailing newline dropped, as the adapter's builder
        drops them (empty where unset), the flag as prs_open reads it. Cut at
        the issue-list limit, the oldest dropped, with a warning when the cut
        is reached."""
        self._failing("adapter_prs_open_bodies")
        rows = [OpenPrBody(n, (_pr_body(self.store, n) or "").rstrip("\n"),
                           _cross_repository_flag(self.store, n))
                for n in self._cut(self._prs("OPEN"), search=False)]
        real.pr_list_limit_warn(self.env, len(rows), "the open PRs", search=False)
        return rows

    def prs_open_mergeability(self) -> List[OpenPr]:
        """Every open PR, newest first, as OpenPr records, the mergeable the
        stored mergeable file (UNKNOWN where unset), the buckets those of the
        checks the next pr_checks of all would answer, none for boom, both flags
        as prs_open reads them. Cut at the issue-list limit, the oldest dropped,
        with a warning when the cut is reached."""
        self._failing("adapter_prs_open_mergeability")
        rows = [OpenPr(n, _pr_head(self.store, n) or "", _pr_base(self.store, n) or "",
                       _head_oid(self.store, n), _mergeable(self.store, n),
                       _pr_labels(self.store, n),
                       tuple(check.bucket for check in _checks_next(self.store, n, "all")),
                       _draft(self.store, n), _cross_repository_flag(self.store, n))
                for n in self._cut(self._prs("OPEN"), search=False)]
        real.pr_list_limit_warn(self.env, len(rows), "the open PRs", search=False)
        return rows

    def prs_open_labelled(self, label: str) -> List[LabelledPr]:
        """The open PRs carrying <label>, oldest first, the flag as prs_open
        reads it, the PR as pr_for_approval does, and the label's adding and the
        comments from as many of the newest as the real listing asks for. Cut at the search limit, the newest dropped, with a
        warning when the cut is reached."""
        self._failing("adapter_prs_open_labelled")
        limit = real.effective_issue_list_limit(self.env)
        listed = [n for n in self._prs("OPEN")
                  if real.label_listed(_pr_labels(self.store, n), label)]
        rows = [self._labelled_pr(n, label) for n in sorted(listed)[:limit]]
        real.issue_list_limit_warn(self.env, len(rows), "the open PRs labelled " + label)
        return rows

    def _labelled_pr(self, n: int, label: str) -> LabelledPr:
        """The stored PR #n as the listing of the PRs carrying <label> gives
        it."""
        additions = _pr_label_additions(self.store, n)[-real.LISTED_LABEL_EVENTS:]
        comments = _comments(n, _pr_comments_path(self.store, n))[-real.LISTED_COMMENTS:]
        return LabelledPr(n, _pr_title(self.store, n) or "", _pr_head(self.store, n) or "",
                          _cross_repository_flag(self.store, n),
                          _approval_pr(self.store, n), real.latest_addition(additions, label),
                          comments)

    def _merged_from(self, head: str, base: str) -> Iterator[int]:
        """The numbers of the stored merged PRs whose stored head is <head>
        and whose stored base is <base>, newest first."""
        for n in self._prs("MERGED"):
            if _pr_head(self.store, n) == head and _pr_base(self.store, n) == base:
                yield n

    def _merged_into(self, base: str, since: str) -> Iterator[int]:
        """The numbers of the stored merged PRs whose stored base is <base>,
        merged at or after <since>, the stored merged_at (the epoch where
        unset), newest first; an empty <since> means no bound."""
        for n in self._prs("MERGED"):
            if _pr_base(self.store, n) == base and _merged_at(self.store, n) >= since:
                yield n

    def prs_merged(self, head: str, base: str) -> List[MergedPrHead]:
        """The merged PRs from <head> into <base>, newest first, as
        MergedPrHead records, the head SHA as _head_oid reads it, the flag
        as prs_open reads it. Cut at the issue-list limit, the oldest
        dropped, with a warning when the cut is reached."""
        self._failing("adapter_prs_merged")
        rows = [MergedPrHead(n, _head_oid(self.store, n), _cross_repository_flag(self.store, n))
                for n in self._cut(self._merged_from(head, base), search=False)]
        real.pr_list_limit_warn(self.env, len(rows),
                                real.merged_prs_from_phrase(head, base), search=False)
        return rows

    def prs_merged_created(self, head: str, base: str) -> List[MergedPrCreated]:
        """The merged PRs from <head> into <base>, newest first, as
        MergedPrCreated records - the stored created_at (the epoch where
        unset), the flag as prs_open reads it. Cut at the issue-list limit,
        the oldest dropped, with a warning when the cut is reached."""
        self._failing("adapter_prs_merged_created")
        rows = [MergedPrCreated(n, _pr_created_at(self.store, n),
                                _cross_repository_flag(self.store, n))
                for n in self._cut(self._merged_from(head, base), search=False)]
        real.pr_list_limit_warn(self.env, len(rows),
                                real.merged_prs_from_phrase(head, base), search=False)
        return rows

    def prs_merged_closing(self, base: str, since: str) -> List[MergedPr]:
        """The merged PRs into <base> merged at or after <since>, newest
        first, as MergedPr records - the stored merged_at (the epoch where
        unset), the stored closing numbers as _closing reads them (an empty
        line skipped, Unparsed on one that is not a plain number), the flag
        as prs_open reads it. A search, cut at the effective issue-list
        limit, the oldest dropped, with a warning when the cut is reached."""
        self._failing("adapter_prs_merged_closing")
        rows = [self._merged_pr(n) for n in self._cut(self._merged_into(base, since), search=True)]
        real.pr_list_limit_warn(self.env, len(rows), real.merged_prs_phrase(base, since),
                                search=True)
        return rows

    def pr_merged_closing(self, n: int, base: str) -> List[MergedPr]:
        """The stored PR #n as prs_merged_closing reads each of its rows,
        when it is merged into <base>; none otherwise. Fails as `gh pr
        view` does where the store holds no PR #n."""
        self._failing("adapter_pr_merged_closing")
        self._pr_known(n)
        if _pr_state(self.store, n) != "MERGED" or _pr_base(self.store, n) != base:
            return []
        return [self._merged_pr(n)]

    def _merged_pr(self, n: int) -> MergedPr:
        """The stored merged PR #<n> as a listing of merged PRs gives it."""
        return MergedPr(n, _pr_head(self.store, n) or "", _merged_at(self.store, n),
                        _closing(self.store, n), _cross_repository_flag(self.store, n),
                        _merge_commit(self.store, n))

    def prs_merged_bodies(self, base: str, since: str) -> str:
        """The stored body of every merged PR into <base>, newest first,
        each followed by a newline - merged at or after <since>, the stored
        merged_at (the epoch where unset); an empty <since> means no bound,
        as the adapter reads it. Cut at the issue-list limit - the effective
        one given a <since>, which makes it a search - the oldest dropped,
        with a warning when the cut is reached."""
        self._failing("adapter_prs_merged_bodies")
        search = bool(since)
        bodies = [_pr_body(self.store, n) or ""
                  for n in self._cut(self._merged_into(base, since), search)]
        real.pr_list_limit_warn(self.env, len(bodies), real.merged_prs_phrase(base, since),
                                search)
        return "".join(body + "\n" for body in bodies)

    def pr_create(self, base: str, head: str, title: str, body: str,
                  draft: bool = False, labels: Sequence[str] = ()) -> int:
        """A new open PR, its body the text <body> as given, numbered as
        next_pr sets (else one past the highest issue or PR number held), a
        draft under <draft>, carrying each label named in the repo's casing
        but those pr_label_drops lists - as a gh whose label mutation did
        not land. Fails as gh does,
        naming the two branches and the PR's URL, where <head> already has an
        open PR into <base> that is not a fork's - GitHub's one open PR per
        head and base; a fork PR from a branch of the same name is no
        conflict."""
        self._failing("adapter_pr_create", compound=bool(labels))
        for held in self._prs_open_from(head, base):
            if not _cross_repository_flag(self.store, held):
                raise GhFailed('a pull request for branch "%s" into branch "%s" already exists:'
                               "\n%s\n" % (head, base, _pr_url(self.store, held)))
        n = self._next_number("next_pr")
        _pr_state_write(self.store, n, "OPEN")
        _pr_base_write(self.store, n, base)
        _pr_head_write(self.store, n, head)
        _pr_title_write(self.store, n, title)
        _pr_body_write(self.store, n, body)
        if draft:
            _draft_write(self.store, n)
        drops = _lines(_store_path(self.store, "pr_label_drops"))
        kept: List[str] = []
        for label in labels:
            if not real.label_listed(drops, label) and not real.label_listed(kept, label):
                kept.append(self._label_canon(label))
        _pr_labels_write(self.store, n, kept)
        for label in kept:
            self._pr_label_event(n, "added", label)
        return n

    def pr_labels(self, n: int) -> List[str]:
        self._failing("adapter_pr_labels")
        self._pr_known(n)
        return _pr_labels(self.store, n)

    def pr_refs(self, n: int) -> Tuple[str, str, str]:
        """The stored head SHA (_head_oid), head and base."""
        self._failing("adapter_pr_refs")
        self._pr_known(n)
        return (_head_oid(self.store, n), _pr_head(self.store, n) or "",
                _pr_base(self.store, n) or "")

    def pr_url_head(self, n: int) -> Tuple[str, str]:
        """The stored url - https://github.com/o/r/pull/<n> where none is
        stored - and the head SHA (_head_oid)."""
        self._failing("adapter_pr_url_head")
        self._pr_known(n)
        return _pr_url(self.store, n), _head_oid(self.store, n)

    def pr_state_draft(self, n: int) -> Tuple[str, bool]:
        self._failing("adapter_pr_state_draft")
        self._pr_known(n)
        return _pr_state(self.store, n), _draft(self.store, n)

    def pr_state_refs(self, n: int) -> PrStateRefs:
        """The stored state and draft flag, head SHA (_head_oid), head and
        base."""
        self._failing("adapter_pr_state_refs")
        self._pr_known(n)
        return PrStateRefs(state=_pr_state(self.store, n), draft=_draft(self.store, n),
                           head_oid=_head_oid(self.store, n), head=_pr_head(self.store, n) or "",
                           base=_pr_base(self.store, n) or "")

    def pr_ready(self, n: int) -> None:
        """The stored PR no longer a draft."""
        self._failing("adapter_pr_ready")
        self._pr_known(n)
        _draft_clear(self.store, n)

    def pr_draft(self, n: int) -> None:
        """The stored PR a draft."""
        self._failing("adapter_pr_draft")
        self._pr_known(n)
        _draft_write(self.store, n)

    def pr_comment(self, n: int, body: str) -> None:
        self._failing("adapter_pr_comment")
        self._pr_known(n)
        self._comment_append(_pr_comments_path(self.store, n), body)

    def pr_comment_edit(self, url: str, body: str) -> None:
        """The stored comment's body replaced: the PR and the comment are the
        numbers <url>, which _comments gives each, holds."""
        self._failing("adapter_pr_comment_edit")
        k = real.comment_id(url)
        n = int(url.split("#", 1)[0].rsplit("/", 1)[1])
        directory = _pr_comments_path(self.store, n)
        if str(k) not in _numbered(directory):
            raise GhFailed("gh: Not Found (HTTP 404)\n")
        _comment_body_write(directory, str(k), body)

    def pr_body_edit(self, n: int, body: str) -> None:
        self._failing("adapter_pr_body_edit")
        self._pr_known(n)
        _pr_body_write(self.store, n, body)

    def pr_title_edit(self, n: int, title: str) -> None:
        self._failing("adapter_pr_title_edit")
        self._pr_known(n)
        _pr_title_write(self.store, n, title)

    def pr_label_add(self, n: int, label: str) -> None:
        """The label appended to the stored ones in the repo's casing,
        unless the PR carries it in any A-Z casing."""
        self._failing("adapter_pr_label_add")
        self._pr_known(n)
        labels = _pr_labels(self.store, n)
        if not real.label_listed(labels, label):
            added = self._label_canon(label)
            _pr_labels_write(self.store, n, labels + [added])
            self._pr_label_event(n, "added", added)

    def pr_label_remove(self, n: int, label: str) -> None:
        """The label, in any A-Z casing, taken off the stored ones; nothing
        where the PR does not carry it."""
        self._failing("adapter_pr_label_remove")
        self._pr_known(n)
        labels = _pr_labels(self.store, n)
        kept = [have for have in labels if not real.label_listed([have], label)]
        if kept != labels:
            _pr_labels_write(self.store, n, kept)
            self._pr_label_event(n, "removed", label)

    def pr_for_approval(self, n: int) -> ApprovalPr:
        """The stored state, draft flag, head SHA (_head_oid), base and
        labels."""
        self._failing("adapter_pr_for_approval")
        self._pr_known(n)
        return _approval_pr(self.store, n)

    def pr_authored(self, n: int) -> AuthoredPr:
        """The stored state, base, head SHA (_head_oid), author and body."""
        self._failing("adapter_pr_authored")
        self._pr_known(n)
        return AuthoredPr(_pr_state(self.store, n), _pr_base(self.store, n) or "",
                          _head_oid(self.store, n), _pr_author(self.store, n),
                          _pr_body(self.store, n) or "")

    def pr_label_added(self, n: int, label: str) -> Optional[LabelAddition]:
        self._failing("adapter_pr_label_added")
        self._pr_known(n)
        return real.latest_addition(_pr_label_additions(self.store, n), label)

    def user_permission(self, login: str) -> str:
        self._failing("adapter_user_permission")
        return read_text(_store_path(self.store, "permissions", login)) or "write"

    def commits_compared(self, base: str, head: str) -> Optional[Comparison]:
        """The comparison stored of the two; None where none is."""
        self._failing("adapter_commits_compared")
        stored = _lines(_compare_path(self.store, base, head))
        if not stored:
            return None
        commits = [line.split("\t", 1) for line in stored[1:]]
        return Comparison(real.COMPARE_STATUSES[stored[0]],
                          [Commit(sha, subject) for sha, subject in commits])

    def commit_checks(self, sha: str) -> List[CommitCheck]:
        """The checks stored of the commit, each by its latest run, its link
        that of the Actions run it names."""
        self._failing("adapter_commit_checks")
        stored = [SeededCheck(*line.split("\t"))
                  for line in _lines(_commit_checks_path(self.store, sha))]
        return real.latest_checks([
            real.CheckRow("", check.name, check.started, check.created,
                          BUCKET_STATES[check.bucket],
                          "%s/%s/job/%s" % (_RUNS, check.run, check.job) if check.run else "",
                          int(check.attempt) if check.attempt else None)
            for check in stored])

    def commits_with_checks(self, shas: Sequence[str]) -> Set[str]:
        """Those of <shas> with a check stored."""
        self._failing("adapter_commits_with_checks")
        return {sha for sha in shas if _lines(_commit_checks_path(self.store, sha))}

    def prs_merged_by(self, shas: Sequence[str], base: str) -> List[int]:
        """The stored PRs merged into <base> whose merge commit is one of
        <shas>, in the order of <shas>."""
        self._failing("adapter_prs_merged_by")
        merged = {_merge_commit(self.store, n): n for n in self._merged_into(base, "")}
        return [merged[sha] for sha in shas if sha in merged]

    def pr_mergeability(self, n: int) -> Mergeability:
        self._failing("adapter_pr_mergeability")
        self._pr_known(n)
        return real.mergeability_of(_mergeable(self.store, n), _merge_state(self.store, n))

    def pr_look(self, n: int) -> PrLook:
        """The stored PR as pr_for_approval and pr_mergeability answer it, and
        for each scope the checks its next pr_checks would, consuming none."""
        self._failing("adapter_pr_look")
        self._pr_known(n)
        pr = _approval_pr(self.store, n)
        return PrLook(pr.state, pr.head_oid, pr.labels,
                      real.mergeability_of(_mergeable(self.store, n), _merge_state(self.store, n)),
                      _checks_next(self.store, n, "required"), _checks_next(self.store, n, "all"))

    def pr_merge(self, n: int, sha: str) -> Union[Merged, MergeRefusal]:
        """The stored PR MERGED, now, by the merge commit it holds - refused
        where it is not open, or its head is not <sha>. A seeded failure is
        gh's answer, read as the real operation reads it."""
        try:
            self._failing("adapter_pr_merge", compound=True)
            self._pr_known(n)
            if _pr_state(self.store, n) != "OPEN":
                raise GhFailed("gh: Pull Request is not mergeable (HTTP 405)\n")
            if _head_oid(self.store, n) != sha:
                raise GhFailed("gh: Head branch was modified. Review and try the merge again."
                               " (HTTP 409)\n")
        except GhFailed as failed:
            return real.merge_refusal(failed)
        _pr_state_write(self.store, n, "MERGED")
        _merged_at_write(self.store, n, self._stamp())
        return Merged(_merge_commit(self.store, n))

    def pr_diff(self, n: int) -> str:
        self._failing("adapter_pr_diff")
        self._pr_known(n)
        return _diff(self.store, n) or ""

    def pr_checks(self, n: int, scope: str) -> Checks:
        """The next answer of the script checks seeded for the PR and
        scope - one per call, the last repeating once the script runs out -
        each read logged in checks/<n>/reads. An unscripted scope has no
        checks, gh's NO_CHECKS line saying so."""
        self._failing("adapter_pr_checks")
        file_write(_checks_reads_path(self.store, n), "read\n", append=True)
        answer = _checks_answer(self.store, n, scope)
        if answer is None:
            return Checks(reported=NO_CHECKS)
        file_write(_checks_cursor_path(self.store, n, scope),
                   "%d\n" % (_checks_answered(self.store, n, scope) + 1))
        if answer == "boom":
            raise GhFailed(OFFLINE)
        if answer not in CHECKS_ANSWERS:
            raise GhFailed("gh fake: no checks answer named '%s'\n" % answer)
        return Checks(CHECKS_ANSWERS[answer], NO_CHECKS if answer == "none" else "")

    def pr_body(self, n: int) -> str:
        self._failing("adapter_pr_body")
        self._pr_known(n)
        return _pr_body(self.store, n) or ""

    def pr_comments(self, n: int) -> List[dict]:
        self._failing("adapter_pr_comments")
        stale = self._lagging("adapter_pr_comments")
        if stale is not None:
            return real.parse_comments(stale)
        self._pr_known(n)
        return _comments(n, _pr_comments_path(self.store, n))

    def pr_close(self, n: int, comment: str = "") -> None:
        """The stored PR CLOSED, a <comment> given appended by fake-gh - but
        closing one already CLOSED succeeds and appends no comment, as GitHub does.
        An open PR whose head branch is gone from origin is closed the same
        way, with the comment: telling it apart would read origin with git
        in the working directory, which an in-process fake has none of."""
        self._failing("adapter_pr_close", compound=bool(comment))
        self._pr_known(n)
        if _pr_state(self.store, n) == "CLOSED":
            return
        if comment:
            self._comment_append(_pr_comments_path(self.store, n), comment)
        _pr_state_write(self.store, n, "CLOSED")

    # --- CI-evidence operations ---

    def branch_required_checks(self, branch: str) -> List[str]:
        """The contexts stored under protection/<branch>; none for an
        unprotected branch."""
        self._failing("adapter_branch_required_checks")
        return _stored_lines(_store_path(self.store, "protection", branch))

    def branch_rules(self, branch: str) -> List[str]:
        """The rule types stored under rules/<branch>; none for none."""
        self._failing("adapter_branch_rules")
        return _stored_lines(_store_path(self.store, "rules", branch))

    def pr_commits_checked(self, n: int) -> real.CommitsChecked:
        """The base tip's answer, then each commit's: a ref has a check run
        or a status where check_runs or statuses lists it, the base tip
        being the PR's stored base branch name. The PR's commits are its
        stored commits, else its head alone where that is not empty. Each
        read is logged in evidence_reads; the PR's evidence_raw, where
        stored, is the whole answer in the lines the real read's jq prints;
        no_base_ref leaves the base tip's answer empty."""
        self._failing("adapter_pr_commits_checked")
        self._pr_known(n)
        file_write(_evidence_reads_path(self.store, n), "read\n", append=True)
        raw = _evidence_raw(self.store, n)
        if raw is not None:
            return real.parse_commits_checked(raw)
        listed = file_lines(_store_path(self.store, "check_runs"))
        listed += file_lines(_store_path(self.store, "statuses"))

        def checked(ref: str) -> str:
            return "yes" if ref in listed else "no"

        if _no_base_ref(self.store, n):
            base = ""
        else:
            base = checked(_pr_base(self.store, n) or "")
        commits = _commits(self.store, n)
        if commits is None:
            head_oid = _head_oid(self.store, n)
            commits = [head_oid] if head_oid else []
        return base, [(sha, checked(sha)) for sha in commits]

    # --- GitHub Actions operations ---

    def run_rerun(self, run: int) -> None:
        """The run appended to reruns."""
        self._failing("adapter_run_rerun")
        self._rerun_append(run)

    def run_rerun_failed_jobs(self, run: int) -> Optional[str]:
        """The run appended to reruns, the commit_checks left as seeded. A
        seeded failure is gh's answer, read as the real operation reads it."""
        try:
            self._failing("adapter_run_rerun_failed_jobs")
        except GhFailed as failed:
            return real.refusal_reason(failed)
        self._rerun_append(run)
        return None

    def _rerun_append(self, run: int) -> None:
        file_write(_store_path(self.store, "reruns"), "%d\n" % run, append=True)

    def run_started_at(self, run: int) -> str:
        self._failing("adapter_run_started_at")
        return _timestamp_read(_run_start_path(self.store, run))

    def job_failed_log(self, job: int) -> str:
        """The log stored under job_logs/<job>; a job with none stored fails,
        as gh does for a log it cannot read."""
        self._failing("adapter_job_failed_log")
        log = read_raw(_store_path(self.store, "job_logs", job))
        if log is None:
            raise GhFailed("log not found\n")
        return log

    # --- claim operations ---

    def claim_list(self) -> List[real.ClaimRow]:
        """Every stored claim, by issue number, each its line's five
        tab-separated fields."""
        self._failing("adapter_claim_list")
        rows = []
        for n in _canonical_numbers(_claims_path(self.store)):
            for line in _lines(_claim_path(self.store, n)):
                fields = (line.split("\t") + [""] * 5)[:5]
                rows.append(real.ClaimRow(*fields))
        return rows

    def claim_create(self, n: int, phase: str, pid: int, host: str, started: str) -> bool:
        """The claim on #n stored, its line the five fields claim_list
        reads; False, the store as it was, where it already holds one."""
        self._failing("adapter_claim_create")
        return self._claims_stored([real.ClaimRow(str(n), host, str(pid), phase, started)])

    def claims_create(self, claims: Sequence[real.ClaimRow]) -> bool:
        """claim_create for each of <claims>; False, the store as it was, where
        it already holds one on any of their issues."""
        self._failing("adapter_claims_create")
        return self._claims_stored(claims)

    def _claims_stored(self, claims: Sequence[real.ClaimRow]) -> bool:
        paths = [_claim_path(self.store, int(claim.issue)) for claim in claims]
        if any(map(os.path.lexists, paths)):
            return False
        for path, claim in zip(paths, claims):
            file_write(path, "\t".join(claim) + "\n")
        return True

    def claim_delete(self, n: int) -> None:
        """The claim on #n removed from the store; none there is freed all
        the same."""
        self._failing("adapter_claim_delete")
        rm_f_or_raise(_claim_path(self.store, n))


# The store files FakeStore.settled drops, as layout-path patterns: the
# fault injection under fail/ and lag/ that tests seed, and the read-side
# bookkeeping the fake moves as it reads.
SETTLED_DROPS = ("fail/*", "lag/*", "checks/*/*.n", "checks/*/reads", "comment_reads",
                 "prs/*/evidence_reads")


class FakeStore:
    """Seeds the store at <store> and reads it back, in the layout this
    module's docstring states. The readers - state_of, labels_of, title_of,
    body_of, comments_of, reason_of, duplicate_of, pr_state_of, pr_body_of,
    pr_comments_of, draft_of, pr_head_of, pr_base_of, pr_title_of,
    pr_labels_of, pr_numbers, blockers_of, sub_issues_of, repo_labels,
    comment_reads, evidence_reads, checks_reads, reruns, gh_calls and
    claim_held - answer parsed values: a single value its trailing newline
    dropped, or None where absent; a body raw, or None; a list empty where
    absent. settled, apart from them, answers raw files keyed by layout
    path."""

    def __init__(self, store: str) -> None:
        self.store = store

    def issue(self, n: int, state: str, *labels: str, reason: str = "") -> None:
        """Issue #n afresh, open or closed, carrying the labels named - no
        title, body or comments - and, where <reason> is given, that close
        reason: completed, not planned or duplicate; none otherwise."""
        rm_rf_or_raise(_issue_path(self.store, n))
        _state_write(self.store, n, state.upper())
        self.labels(n, *labels)
        if reason:
            _reason_write(self.store, n, reason)

    def labels(self, n: int, *labels: str) -> None:
        _labels_write(self.store, n, labels)

    def title(self, n: int, title: str) -> None:
        _title_write(self.store, n, title)

    def body(self, n: int, body: str) -> None:
        _body_write(self.store, n, body)

    def pull(self, n: int) -> None:
        """Issue #n marked a pull request, not an issue."""
        _pull_write(self.store, n)

    def comment(self, n: int, author: str, created: str, body: str, association: str = "") -> None:
        """A comment after any issue #n has; its association OWNER unless
        given."""
        _comment_write(_issue_comments_path(self.store, n), author, created,
                       association or "OWNER", body)

    def authorship(
        self, n: int, author: str, association: str, editor: str = "", renamer: str = ""
    ) -> None:
        """Issue #n's author and association, the body's last editor and the
        title's latest renamer, in the store."""
        for field, value in (("author", author), ("association", association),
                             ("editor", editor), ("renamer", renamer)):
            _authorship_write(self.store, n, field, value)

    def sub_issue(self, parent: int, child: int) -> None:
        """Issue #child a sub-issue of #parent."""
        file_write(_sub_issues_path(self.store, parent), "%d\n" % child, append=True)

    def foreign_sub_issue(self, parent: int, repo: str, n: int) -> None:
        """Issue #n of <repo>, an owner/name other than the store's repo, a
        sub-issue of #parent."""
        file_write(_foreign_subs_path(self.store, parent), "%s#%d\n" % (repo, n), append=True)

    def foreign_parent(self, child: int, repo: str, n: int) -> None:
        """Issue #n of <repo>, an owner/name other than the store's repo, the
        parent of #child."""
        file_write(_foreign_parent_path(self.store, child), "%s#%d\n" % (repo, n))

    def blocked_by(self, n: int, *blockers: int) -> None:
        """Issue #n blocked by the issues named, in that order; none named, an
        empty blocked-by list."""
        file_write(_blocked_by_path(self.store, n), "".join("%d\n" % b for b in blockers))

    def foreign_blocker(self, n: int, repo: str, blocker: int) -> None:
        """Issue #n blocked by issue #blocker of <repo>, an owner/name other
        than the store's repo."""
        file_write(_foreign_blocked_by_path(self.store, n), "%s#%d\n" % (repo, blocker),
                   append=True)

    def no_foreign_blocker(self, n: int) -> None:
        """Issue #n blocked by no issue of another repository: a human removed
        each such dependency."""
        rm_rf_or_raise(_foreign_blocked_by_path(self.store, n))

    def foreign_issue(self, repo: str, n: int, state: str, title: str, reason: str = "") -> None:
        """Issue #n of <repo>, an owner/name other than the store's repo, open
        or closed, titled <title>, with the close reason <reason> where one is
        given: what a foreign blocker is read as."""
        for field, value in (("state", state.upper()), ("title", title), ("reason", reason)):
            file_write(_foreign_issue_path(self.store, repo, n, field), value + "\n")

    def foreign_closing_pr(self, repo: str, n: int, pr: int, base: str, merge_commit: str) -> None:
        """PR #pr of <repo>, merged into <base> as <merge_commit>, one more PR
        that closed <repo>'s issue #n."""
        file_write(_foreign_issue_path(self.store, repo, n, "closing_prs"),
                   "%d\t%s\t%s\n" % (pr, base, merge_commit), append=True)

    def no_dependency_summary(self, n: int) -> None:
        """GitHub leaves #n's dependency summary off, so only its blocked-by
        listing answers."""
        file_write(_store_path(self.store, "no_dependency_summary"), "%d\n" % n, append=True)

    def pr(self, n: int, state: str, head: str, base: str) -> None:
        """PR #n afresh, open, closed or merged, from <head> into <base> - no
        body or comments, same-repo."""
        rm_rf_or_raise(_pr_path(self.store, n))
        _pr_state_write(self.store, n, state.upper())
        _pr_head_write(self.store, n, head)
        _pr_base_write(self.store, n, base)

    def pr_body(self, n: int, body: str) -> None:
        _pr_body_write(self.store, n, body)

    def pr_title(self, n: int, title: str) -> None:
        _pr_title_write(self.store, n, title)

    def pr_author(self, n: int, login: str) -> None:
        """PR #n opened by <login>."""
        _pr_author_write(self.store, n, login)

    def pr_draft(self, n: int) -> None:
        """PR #n a draft."""
        _draft_write(self.store, n)

    def pr_labels(self, n: int, *labels: str) -> None:
        """PR #n's labels: exactly <labels>, one a line, in order."""
        _pr_labels_write(self.store, n, labels)

    def pr_labelled(self, n: int, label: str, login: str, at: str) -> None:
        """PR #n carrying one more label, <label>, added by <login> at the
        UTC timestamp <at>."""
        _pr_labels_write(self.store, n, _pr_labels(self.store, n) + [label])
        _pr_label_event_write(self.store, n, "added", label, login, at)

    def permission(self, login: str, permission: str) -> None:
        """The user's permission on the repo: admin, write, read or none."""
        file_write(_store_path(self.store, "permissions", login), permission + "\n")

    def compared(self, base: str, head: str, status: str, *commits: Tuple[str, str]) -> None:
        """The commit <head> compared with the commit <base>: GitHub's
        <status> word, ahead, identical, behind or diverged, and the
        <commits>, each a (SHA, subject), the head has and the base does
        not."""
        file_write(_compare_path(self.store, base, head),
                   "".join(line + "\n" for line in (status, *map("\t".join, commits))))

    def commit_checks(self, sha: str, *checks: Tuple[str, ...]) -> None:
        """The runs of the commit's checks: exactly <checks>, each a
        SeededCheck or as many of its fields as the case needs."""
        file_write(_commit_checks_path(self.store, sha),
                   "".join("\t".join(SeededCheck(*check)) + "\n" for check in checks))

    def run_started(self, run: int, at: str) -> None:
        """The latest attempt of Actions run <run> started at the UTC
        timestamp <at>."""
        file_write(_run_start_path(self.store, run), at + "\n")

    def clock(self, at: str) -> None:
        """The UTC timestamp every later comment and PR label change the
        fake's operations write is stamped with."""
        file_write(_store_path(self.store, "clock"), at + "\n")

    def pr_label_drops(self, *names: str) -> None:
        """The labels a PR create never stores, as a gh whose label mutation
        did not land: exactly <names>."""
        file_write(_store_path(self.store, "pr_label_drops"),
                   "".join(name + "\n" for name in names))

    def pr_head(self, n: int, oid: str, *commits: str) -> None:
        """PR #n's head SHA and its commits, oldest first, in the store -
        given none, the head alone, or none when the head is
        empty."""
        _head_oid_write(self.store, n, oid)
        _commits_clear(self.store, n)
        if commits:
            _commits_write(self.store, n, commits)

    def pr_url(self, n: int, url: str) -> None:
        """PR #n's canonical URL, the one pr_url_head answers."""
        _pr_url_write(self.store, n, url)

    def required_checks(self, branch: str, *contexts: str) -> None:
        """Classic branch protection on <branch>, requiring the checks
        named."""
        file_write(_store_path(self.store, "protection", branch),
                   "".join(context + "\n" for context in contexts))

    def rules(self, branch: str, *types: str) -> None:
        """The rules the repo's rulesets apply to <branch>, by type."""
        file_write(_store_path(self.store, "rules", branch), "".join(t + "\n" for t in types))

    def check_run(self, ref: str) -> None:
        """<ref> - a SHA, or a branch name for its tip - has a check run."""
        file_write(_store_path(self.store, "check_runs"), ref + "\n", append=True)

    def status(self, ref: str) -> None:
        """<ref> - a SHA, or a branch name for its tip - has a commit
        status."""
        file_write(_store_path(self.store, "statuses"), ref + "\n", append=True)

    def no_base_ref(self, n: int) -> None:
        """PR #n's evidence read has no answer for the base tip."""
        _no_base_ref_write(self.store, n)

    def evidence_raw(self, n: int, *lines: str) -> None:
        """PR #n's evidence read answers <lines>, as its jq prints them, in
        place of the answer the store would build."""
        _evidence_raw_write(self.store, n, "".join(line + "\n" for line in lines))

    def evidence_reads(self, n: int) -> int:
        """How many times PR #n's evidence read was made."""
        return len(file_lines(_evidence_reads_path(self.store, n)))

    def job_log(self, job: int, log: str) -> None:
        """Actions job <job>'s failed-step log, byte for byte."""
        file_write(_store_path(self.store, "job_logs", job), log)

    def reruns(self) -> List[str]:
        """The Actions run ids rerun, in order."""
        return file_lines(_store_path(self.store, "reruns"))

    def pr_diff(self, n: int, diff: str) -> None:
        _diff_write(self.store, n, diff)

    def pr_merged(self, n: int, merged_at: str, *closing: int) -> None:
        """PR #n merged at the UTC timestamp <merged_at>, its
        closingIssuesReferences the issues given."""
        _merged_at_write(self.store, n, merged_at)
        _closing_write(self.store, n, ["%d" % issue for issue in closing])

    def pr_merge_commit(self, n: int, sha: str) -> None:
        """Merged PR #n's merge commit."""
        _merge_commit_write(self.store, n, sha)

    def pr_created(self, n: int, created_at: str) -> None:
        """PR #n opened at the UTC timestamp <created_at>."""
        _pr_created_at_write(self.store, n, created_at)

    def pr_closing(self, n: int, *lines: str) -> None:
        """PR #n's closingIssuesReferences lines, stored as given, one per
        line."""
        _closing_write(self.store, n, lines)

    def issue_created(self, n: int, created_at: str) -> None:
        """Issue #n created at the UTC timestamp <created_at>."""
        _created_at_write(self.store, n, created_at)

    def checks(self, n: int, scope: str, *answers: str) -> None:
        """PR #n's checks for <scope>, required or all, scripted: one answer
        a call, the last repeating."""
        file_write(_checks_script_path(self.store, n, scope),
                   "".join(answer + "\n" for answer in answers))
        rm_f_or_raise(_checks_cursor_path(self.store, n, scope))

    def next_pr(self, n: int) -> None:
        file_write(_store_path(self.store, "next_pr"), "%d\n" % n)

    def pr_comment(self, n: int, author: str, created: str, body: str,
                   association: str = "") -> None:
        """A comment after any PR #n has; its association OWNER unless
        given."""
        _comment_write(_pr_comments_path(self.store, n), author, created,
                       association or "OWNER", body)

    def pr_cross(self, n: int, flag: str = "true") -> None:
        """PR #n's cross-repository flag, a fork PR's by default, stored as
        given."""
        _cross_repository_write(self.store, n, flag)

    def default_branch(self, answer: str) -> None:
        """The repo's default branch as GitHub answers it, byte for byte."""
        file_write(_store_path(self.store, "default_branch"), answer)

    def local_default(self, name: str) -> None:
        """gh's own local default repo for the checkout, OWNER/REPO."""
        file_write(_store_path(self.store, "local_default"), name + "\n")

    def label(self, name: str, colour: str, description: str) -> None:
        """One more repo label, appended."""
        file_write(_repo_labels_path(self.store), "%s\t%s\t%s\n" % (name, colour, description),
                   append=True)

    def pr_mergeable(self, n: int, value: str) -> None:
        """PR #n's mergeability - MERGEABLE, CONFLICTING or UNKNOWN, which a
        PR never seeded reports."""
        _mergeable_write(self.store, n, value)

    def pr_merge_state(self, n: int, state: str) -> None:
        """PR #n's merge state status, such as BLOCKED; a PR never seeded
        reports CLEAN."""
        _merge_state_write(self.store, n, state)

    def label_names(self, *names: str) -> None:
        """The repo's labels: exactly <names>, with no colour or
        description."""
        file_write(_repo_labels_path(self.store), "".join("%s\t\t\n" % name for name in names))

    def no_sub_issues(self) -> None:
        """The sub-issues endpoint refuses every issue, as on a GitHub that
        does not support them."""
        file_write(_store_path(self.store, "no_sub_issues"), "")

    def next_issue(self, n: int) -> None:
        file_write(_store_path(self.store, "next_issue"), "%d\n" % n)

    def claim(self, n: int, host: Optional[str] = None, pid: int = 1,
              started: str = "2026-01-01T00:00:00Z", phase: str = "spec") -> None:
        """A claim on issue #n, held by <host> (the bare hostname when None,
        another claim identity than any clone's) with <pid>, from <started>
        at <phase> - by default pid 1, a start long past and the spec
        phase."""
        file_write(_claim_path(self.store, n), "%d\t%s\t%d\t%s\t%s\n" % (
            n, socket.gethostname() if host is None else host, pid, phase, started))

    def claim_held(self, n: int) -> bool:
        """Whether the store holds a claim on issue #n."""
        return os.path.isfile(_claim_path(self.store, n))

    # --- reading the store back: the parsed values the fake reads ---

    def state_of(self, n: int) -> Optional[str]:
        """Issue #n's state, OPEN or CLOSED; None where it has none."""
        return _state_or_none(self.store, n)

    def labels_of(self, n: int) -> List[str]:
        """Issue #n's labels, in order; none where it has none."""
        return _labels(self.store, n)

    def title_of(self, n: int) -> Optional[str]:
        """Issue #n's title; None where it has none."""
        return _title(self.store, n)

    def body_of(self, n: int) -> Optional[str]:
        """Issue #n's body, byte for byte; None where it has none."""
        return _body(self.store, n)

    def comments_of(self, n: int) -> List[str]:
        """The bodies of issue #n's comments, in order."""
        return [comment["body"] for comment in _comments(n, _issue_comments_path(self.store, n))]

    def reason_of(self, n: int) -> Optional[str]:
        """Closed issue #n's reason: completed, not planned or duplicate;
        None where it has none."""
        return _reason(self.store, n)

    def duplicate_of(self, n: int) -> Optional[int]:
        """The issue a duplicate close of #n named; None where none did."""
        return _duplicate_of(self.store, n)

    def pr_state_of(self, n: int) -> Optional[str]:
        """PR #n's state, OPEN, CLOSED or MERGED; None where it has none."""
        return _pr_state_or_none(self.store, n)

    def pr_body_of(self, n: int) -> Optional[str]:
        """PR #n's body, byte for byte; None where it has none."""
        return _pr_body(self.store, n)

    def pr_comments_of(self, n: int) -> List[str]:
        """The bodies of PR #n's comments, in order."""
        return [comment["body"] for comment in _comments(n, _pr_comments_path(self.store, n))]

    def draft_of(self, n: int) -> bool:
        """Whether PR #n is a draft."""
        return _draft(self.store, n)

    def pr_head_of(self, n: int) -> Optional[str]:
        """PR #n's head branch; None where it has none."""
        return _pr_head(self.store, n)

    def pr_base_of(self, n: int) -> Optional[str]:
        """PR #n's base branch; None where it has none."""
        return _pr_base(self.store, n)

    def pr_title_of(self, n: int) -> Optional[str]:
        """PR #n's title; None where it has none."""
        return _pr_title(self.store, n)

    def pr_labels_of(self, n: int) -> List[str]:
        """PR #n's labels, in order; none where it has none."""
        return _pr_labels(self.store, n)

    def checks_reads(self, n: int) -> int:
        """How many times PR #n's checks were read, any scope."""
        return len(file_lines(_checks_reads_path(self.store, n)))

    def pr_numbers(self) -> List[int]:
        """The numbers of the PRs the store holds, in numeric order."""
        return _canonical_numbers(_store_path(self.store, "prs"))

    def blockers_of(self, n: int) -> List[int]:
        """The issues #n is blocked by, in edge order; none where it lists
        none."""
        return _blockers(self.store, n)

    def sub_issues_of(self, parent: int) -> List[int]:
        """The sub-issues of #parent, in link order; none where it lists
        none."""
        return _sub_issues(self.store, parent)

    def repo_labels(self) -> List[Tuple[str, str, str]]:
        """The repo's labels in the store's order, each (name, colour,
        description); none where the repo has none."""
        return _repo_label_details(self.store)

    def comment_reads(self) -> int:
        """How many issue-comment reads the fake made."""
        return len(file_lines(_store_path(self.store, "comment_reads")))

    def settled(self) -> Dict[str, bytes]:
        """Every file the store holds, its layout path to its contents, but
        the bookkeeping SETTLED_DROPS names - the store a run leaves, to
        compare before and after it. A hold/<operation> fifo is skipped:
        it holds nothing, and opening it would block."""
        files = {}
        for directory, _, names in os.walk(self.store):
            for name in names:
                path = os.path.join(directory, name)
                relative = os.path.relpath(path, self.store)
                dropped = any(fnmatch.fnmatchcase(relative, drop) for drop in SETTLED_DROPS)
                if dropped or stat.S_ISFIFO(_mode(path)):
                    continue
                with open(path, "rb") as f:
                    files[relative] = f.read()
        return files

    def fail(self, operation: str, stderr: Optional[str] = None) -> None:
        """Every later call of the operation fails with <stderr>, default
        "fake gh: <operation> failed"; an empty one prints nothing."""
        text = "fake gh: %s failed" % operation if stderr is None else stderr
        file_write(_store_path(self.store, "fail", operation), text + "\n" if text else "")

    def fail_times(self, operation: str, times: int, stderr: str = "") -> None:
        """The next <times> calls of the operation fail, then it succeeds."""
        file_write(_store_path(self.store, "fail", operation), stderr)
        file_write(_store_path(self.store, "fail", operation + ".times"), "%d\n" % times)

    def fail_after(self, operation: str, after: int, stderr: Optional[str] = None) -> None:
        """fail, but only once <after> calls of the operation have answered."""
        self.fail(operation, stderr)
        file_write(_store_path(self.store, "fail", operation + ".after"), "%d\n" % after)

    def fail_times_after(self, operation: str, after: int, times: int, stderr: str = "") -> None:
        """fail_times, but only once <after> calls of the operation have
        answered."""
        self.fail_times(operation, times, stderr)
        file_write(_store_path(self.store, "fail", operation + ".after"), "%d\n" % after)

    def lag(self, operation: str, times: int, stale: Optional[str] = None) -> None:
        """The next <times> reads of the operation answer <stale>, in the
        shape gh prints it - nothing where none is given - then current."""
        file_write(_store_path(self.store, "lag", operation), "%d\n" % times)
        if stale is not None:
            file_write(_store_path(self.store, "lag", operation + ".stale"), stale + "\n")

    def lag_after(
        self, operation: str, after: int, times: int, stale: Optional[str] = None
    ) -> None:
        """lag, but only once <after> reads of the operation have answered
        current."""
        self.lag(operation, times, stale)
        file_write(_store_path(self.store, "lag", operation + ".after"), "%d\n" % after)

    def unfail(self) -> None:
        rm_rf_or_raise(_store_path(self.store, "fail"))

    def ratelimit(self, stderr: str = API_LIMIT) -> None:
        """Every operation but the quota read fails with <stderr>."""
        file_write(_store_path(self.store, "ratelimit"), stderr + "\n")

    def quota(self, pool: str, remaining: int, limit: int, reset: int) -> None:
        """The quota read answers one more pool line."""
        self.quota_line("%s\t%d\t%d\t%d" % (pool, remaining, limit, reset))

    def quota_line(self, line: str) -> None:
        """The quota read answers one more line, <line> as given - a
        malformed one, which gh never prints, among them."""
        file_write(_store_path(self.store, "quota"), line + "\n", append=True)

    def quota_empty(self) -> None:
        """The quota read answers no pool line - called before the quota
        seeders, the pools they seed are the only ones it answers."""
        file_write(_store_path(self.store, "quota"), "")

    def no_comment_url(self) -> None:
        """An issue comment posted through the URL read answers no URL, as a
        gh that printed none."""
        file_write(_store_path(self.store, "no_comment_url"), "")

    def offline(self) -> None:
        file_write(_store_path(self.store, "offline"), "")

    def noauth(self) -> None:
        """gh is not authenticated: the auth status fails saying so, every
        other operation as unauthorised; online undoes it."""
        file_write(_store_path(self.store, "noauth"), "")

    def user(self, answer: str) -> None:
        """The token owner read's answer, gh api user's JSON."""
        file_write(_store_path(self.store, "user"), answer + "\n")

    def clone_fails(self, shape: str) -> None:
        """The clone's canned failure: leftover, notadir or stuck (see
        FakeGh.repo_clone)."""
        file_write(_store_path(self.store, "clone"), shape + "\n")

    def clone_resolves_to(self, name: str) -> None:
        """The [HOST/]OWNER/REPO every clone's repo resolves to: a renamed
        repo's current name."""
        file_write(_store_path(self.store, "clone_resolves_to"), name + "\n")

    def gh_calls(self) -> List[str]:
        """The unpinned calls the fake answered, each its gh arguments, in
        order."""
        return file_lines(_store_path(self.store, "gh_calls"))

    def online(self) -> None:
        for name in ("offline", "noauth", "ratelimit"):
            rm_f_or_raise(_store_path(self.store, name))
