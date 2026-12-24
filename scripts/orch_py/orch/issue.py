"""orch.sh's issue noun (ADR-0067): the stateless issue ops on an issue
given its number: the reads (fetch, comments, labels, ready, next and blockers)
and the writes (update, comment, publish, triage, block, unblock and close);
and the walk that finds a loop of issues waiting for each other, waiting_loop.

run(argv, context) takes the arguments after `issue`, as orch.sh hands them on,
and the run's context, and returns the exit code; a usage error or a failed gh
call dies through orch.common.die. Every verb but blockers, block and unblock,
which the bash noun never had, keeps the bash noun's usage lines, the order it
checks its arguments in, its stdout, its exit codes and its `orch:` messages,
and every verb checks every argument before its first gh call, so no write
lands before a usage error. Two departures: close reads its issue and
--duplicate-of numbers in canonical form (canonical_number), so `close 12
--duplicate-of 012` dies as a duplicate of itself, where bash went ahead; and
update, comment and publish read their body file whole where they check it, as
bytes, and hand gh that text, so one that cannot be read dies `could not read
<path>` before any GitHub call, where bash had gh fail on it at the write.

`issue update` stays a dumb "replace the body with these exact bytes"
primitive: fold-in choreography belongs in the calling skill's prose.
"""
from __future__ import annotations

import os
from collections import deque
from typing import List, Mapping, Optional, Sequence, Tuple

from orch import audit, comments, marked_comment, standing, trust
from orch.common import (
    canonical_number,
    comment_text_or_die,
    die,
    file_or_die,
    file_write_atomic,
    list_join,
    plain_number,
    state_word,
    trim,
    warn,
)
from orch.filed_finding import finding_untriaged, review_labels
from orch.gh import (
    COMPLETED,
    ClosingPr,
    GhFailed,
    IssueBlocker,
    adapter,
    gh_or_die,
    gh_reason,
    label_listed,
    open_issue_read,
    verify_twice,
)
from orch.host import finding_triage_cmd
from orch.jq import jq_tostring
from orch.repo import REPO_REMEDY
from orch.ticket import blockers_named, edge_args, edge_usage
from orch.triage_labels import TRIAGE_ROLES, TriageLabels

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# The verbs, each an Issue method of its name: the dispatch table, in the
# unknown-op message's order.
OPS = "fetch|update|comment|comments|publish|triage|ready|next|blockers|block|unblock|labels|close"


def reference(number: int, foreign: Optional[str]) -> str:
    """An issue or PR as a blocker's line names it: #<number>, or <foreign>,
    the <owner>/<name>#<number> of one of another repository."""
    return foreign or "#%d" % number


def closing_prs_field(prs: List[ClosingPr]) -> str:
    """The PRs field of a blocker's line: each merged PR that closed it as
    <reference>:<base branch>:<merge commit>, joined with commas, or - where
    there are none."""
    return ",".join("%s:%s:%s" % (reference(pr.number, pr.foreign), pr.base, pr.merge_commit)
                    for pr in prs) or "-"


def own_blockers(gh, n: int) -> List[IssueBlocker]:
    """Issue #n's blockers in the Repo, one of another repository left out;
    a failed read raises GhFailed."""
    return [blocker for blocker in gh.issue_blockers(n) if blocker.foreign is None]


def waiting_loop(gh, n: int, blockers: Sequence[int]) -> Optional[str]:
    """The shortest loop of issues waiting for each other that #n is in when
    it waits for the open issues <blockers> of the Repo, as `#6 waits for #7,
    which waits for #6`; None where there is none. It reads the blockers of
    each issue it reaches once, never #n's, and follows only an open blocker
    of the Repo."""
    waited_on_by = {blocker: n for blocker in blockers}
    unread = deque(blockers)
    while unread:
        issue = unread.popleft()
        rows = gh_or_die("read the blockers of issue #%d" % issue, own_blockers, gh, issue)
        for blocker in [row.number for row in rows if row.state == "open"]:
            if blocker == n:
                return _loop_text(n, issue, waited_on_by)
            if blocker not in waited_on_by:
                waited_on_by[blocker] = issue
                unread.append(blocker)
    return None


def _loop_text(n: int, last: int, waited_on_by: Mapping[int, int]) -> str:
    """waiting_loop's answer for the loop that <last> closes by waiting for
    #n, <waited_on_by> naming the issue each other one was reached from."""
    chain = [n]
    issue = last
    while issue != n:
        chain.append(issue)
        issue = waited_on_by[issue]
    chain.append(n)
    first, *rest = reversed(chain)
    return "#%d waits for %s" % (first, ", which waits for ".join("#%d" % i for i in rest))


def require_issue_number(n: str, usage: str, code: int = 1) -> None:
    """Dies, exit <code>, naming <usage>, unless <n> is a plain issue
    number."""
    if not plain_number(n):
        die("issue must be a plain issue number, got: %s (%s)" % (n, usage), code)


class Issue:
    """The verbs, on the gh adapter <gh>, in the checkout <git> reads, with
    <env> naming the host and the knobs."""

    def __init__(self, gh, git, env: Mapping[str, str]) -> None:
        self.gh = gh
        self.git = git
        self.env = env
        self.triage_labels = TriageLabels(git.toplevel)

    def file_args_issue(self, op: str, flags: Tuple[str, ...], args: List[str]) -> str:
        """The shared check of `issue <op> <n> <file> [<flag> | <flag>]`:
        exactly the issue and the file, or one of <flags> third; the issue a
        plain number. Returns the issue, as given."""
        usage = "usage: orch.sh issue %s <n> <file>%s" % (
            op, " [%s]" % " | ".join(flags) if flags else "")
        if not (len(args) == 2 or (len(args) == 3 and args[2] in flags)):
            die(usage)
        require_issue_number(args[0], usage)
        return args[0]

    # --- the reads ---

    def fetch(self, args: List[str]) -> int:
        """Writes the issue's body to the file as plain multi-line text, every
        carriage return removed and gh's one newline kept - what agents read -
        then, for an audit-filed body, prints its drift line. With --json it
        writes the issue as one JSON line instead: number, title, body (byte
        for byte), labels and the trusted comments, each {author, createdAt,
        body}. Either way the trust warning comes first, and a failed read
        leaves the file as it was. --trusted writes the body as without it, but
        refuses in place of the warning, under autopilot too, when the issue
        is not trusted or its trust cannot be checked."""
        n = self.file_args_issue("fetch", ("--json", "--trusted"), args)
        path, flag = args[1], args[2] if len(args) == 3 else ""
        if flag == "--trusted":
            trust.require_trusted(self.gh, int(n))
        else:
            trust.warn_issue(self.gh, n, self.env)
        if flag == "--json":
            text = self.published_json(n) + "\n"
            if not file_write_atomic(path, text):
                die("could not write %s" % path)
            return 0
        body = gh_or_die("read the body of issue #%s" % n, self.gh.issue_body, int(n))
        text = body.replace("\r", "") + "\n"
        if not file_write_atomic(path, text):
            die("could not write %s" % path)
        if audit.MARKER in text:
            line = audit.drift_line(text, self.git)
            if line is not None:
                print(line)
        return 0

    def published_json(self, n: str) -> str:
        """Issue #n as `fetch --json` publishes it, on one line, escaped as
        jq -c escapes it."""
        published = dict(gh_or_die("read issue #%s" % n, self.gh.issue_json, int(n),
                                   unparsed="could not read issue #%s: it did not parse" % n))
        kept = comments.trusted(self.gh, "read the comments of issue #%s" % n, n)
        published["comments"] = [
            {field: c.get(field) for field in ("author", "createdAt", "body")} for c in kept
        ]
        return jq_tostring(published)

    def comments(self, args: List[str]) -> int:
        """Writes the issue's trusted comments to the file in the rendered
        shape, and by default without the spec review's own changelogs
        (--with-spec-review keeps them); no comments is an empty file. The
        file is written only once the read has succeeded."""
        n = self.file_args_issue("comments", ("--with-spec-review",), args)
        path, keep_reviews = args[1], len(args) == 3
        kept = comments.trusted(self.gh, "read the comments of issue #%s" % n, n)
        text = comments.render(kept if keep_reviews else marked_comment.drop_spec_reviews(kept))
        text = text.rstrip("\n")
        if not file_write_atomic(path, text + "\n" if text else ""):
            die("could not write the comments of issue #%s to %s" % (n, path))
        return 0

    # --- issue labels ---

    def labels(self, args: List[str]) -> int:
        """One line per issue, in the order named: its number, open or closed,
        then its labels joined by ", ". Every number is checked before any
        read; a failed read dies naming the issue, after the lines already
        printed, and no later issue is read."""
        usage = "usage: orch.sh issue labels <n>..."
        if not args:
            die(usage)
        for n in args:
            require_issue_number(n, usage)
        for n in args:
            state, labels = gh_or_die("read issue #%s" % n, self.gh.issue_state_labels, int(n))
            joined = list_join(labels)
            print("%s %s%s" % (n, state_word(state), " " + joined if joined else ""))
        return 0

    # --- issue ready ---

    def ready(self, args: List[str]) -> int:
        """0 when the issue carries the repo's ready-for-agent label, 1 when it
        does not; a usage error, no repo or a failed read exits 2, so 1 stays a
        meaningful "no"."""
        usage = "usage: orch.sh issue ready <n>"
        if len(args) != 1:
            die(usage, 2)
        n = args[0]
        require_issue_number(n, usage, 2)
        if not self.gh.pin():
            die(REPO_REMEDY, 2)
        ready = self.triage_labels.label("ready-for-agent")
        _, labels = gh_or_die("read issue #%s" % n, self.gh.issue_state_labels, int(n), code=2)
        return 0 if label_listed(labels, ready) else 1

    # --- issue next ---

    def next(self, args: List[str]) -> int:
        """Prints the Next issue as <number><TAB><title> and exits 0: the
        oldest issue listed open (its state as GitHub answered it) carrying
        the ready-for-agent role's label and no phase label, that has no
        parent issue in the repo and no open blocker. Prints nothing and
        exits 1 when none qualifies; a usage error, no repo or a failed read
        exits 2 with nothing on stdout. The listing carries each issue's parent, so the
        sub-issues of an issue of the repo are dropped with the rows not
        listed open and those with a phase label before any per-issue read; a
        sub-issue of another repository's issue stays in. Each issue left, in listing
        order, gets one read of its open-blocker count, stopping at the first
        that qualifies; with no dependency summary, the blocked-by listing is
        read."""
        if args:
            die("usage: orch.sh issue next", 2)
        if not self.gh.pin():
            die(REPO_REMEDY, 2)
        ready = self.triage_labels.label("ready-for-agent")
        rows = gh_or_die("list the open issues labelled %s" % ready,
                         self.gh.issues_titled_rows, ready, code=2)
        survivors = [row for row in rows
                     if row.state == "OPEN" and row.parent is None
                     and not standing.phase_labels_in(row.labels)]
        for row in survivors:
            n = row.number
            open_count = gh_or_die("read the dependency summary of issue #%d" % n,
                                   self.gh.issue_open_blockers, n, code=2)
            if open_count is None:
                states = gh_or_die("read the blockers of issue #%d" % n,
                                   self.gh.blockers_states, n, code=2)
                open_count = sum(1 for _, state in states if state == "OPEN")
            if open_count == 0:
                print("%d\t%s" % (n, row.title))
                return 0
        return 1

    # --- issue blockers ---

    def blockers(self, args: List[str]) -> int:
        """Prints one line per blocker of the issue, in GitHub's order, a
        blocker of another repository included: its reference, its state word,
        the merged PRs that closed it and its title, tab-separated. Prints
        nothing for an issue with no blockers."""
        usage = "usage: orch.sh issue blockers <n>"
        if len(args) != 1:
            die(usage)
        n = args[0]
        require_issue_number(n, usage)
        for blocker in gh_or_die("read the blockers of issue #%s" % n,
                                 self.gh.issue_blockers, int(n)):
            print("\t".join((reference(blocker.number, blocker.foreign), blocker.state,
                             closing_prs_field(blocker.closing_prs), blocker.title)))
        return 0

    # --- issue block and unblock ---

    def block(self, args: List[str]) -> int:
        """`issue block <n> --by N,N,...`: marks the issue as blocked by each
        --by issue, refusing a loop of issues waiting for each other. A link
        already there is a success."""
        return self.links_change("block", args)

    def unblock(self, args: List[str]) -> int:
        """`issue unblock <n> --by N,N,...`: removes the issue's blocked-by
        link to each --by issue. A link that is not there is a success."""
        return self.links_change("unblock", args)

    def links_change(self, verb: str, args: List[str]) -> int:
        """block and unblock's one driver: every check and every read the
        writes need, then one write per link not yet as asked - block adds
        those missing, unblock removes those present - and the --by links
        read back. A write that fails dies naming its link, the earlier ones
        kept, and a second run completes the rest."""
        n_text, by_text = edge_args("issue", verb, args)
        require_issue_number(n_text, edge_usage("issue", verb))
        n = int(n_text)
        by = blockers_named(by_text)
        block = verb == "block"
        if block and n in by:
            die("issue #%d cannot be blocked by itself" % n)
        self.require_can_wait(n)
        # Every --by is read, for unblock too: one that is no issue is refused.
        open_by = [b for b in by if self.state_of_issue(b) == "OPEN"]
        if block:
            loop = waiting_loop(self.gh, n, open_by)
            if loop is not None:
                die("these issues would wait for each other: " + loop)
        what = "read the blockers of issue #%d" % n
        before = {row.number for row in gh_or_die(what, own_blockers, self.gh, n)}
        changing = [b for b in by if (b in before) != block]
        # A write names its blocker by id. The adapter keeps each id read here,
        # so no read is left to fail between two writes.
        for b in changing:
            gh_or_die("read the id of issue #%d" % b, self.gh.issue_api_id, b)
        for b in changing:
            if block:
                gh_or_die("mark issue #%d as blocked by #%d" % (n, b), self.gh.blocker_add, n, b)
            else:
                gh_or_die("remove issue #%d's blocker #%d" % (n, b), self.gh.blocker_remove, n, b)

        def verified() -> bool:
            linked = {row.number for row in own_blockers(self.gh, n)}
            return all((b in linked) == block for b in by)

        verify_twice(what, "issue #%d's blockers did not verify - checked twice, both failed" % n,
                     verified)
        return 0

    def state_of_issue(self, n: int) -> str:
        """Issue #n's state, OPEN or CLOSED; a pull request's number is
        refused."""
        state = gh_or_die("read issue #%d" % n, self.gh.issue_state, n)
        if state == "PULL":
            die("#%d is a pull request, not an issue" % n)
        return state

    def require_can_wait(self, n: int) -> None:
        """Dies unless #n is an issue whose blockers a watcher heeds: open,
        and no ticket of a breakdown, whose edges are `ticket block`'s and
        whose parent issue is the one work starts by."""
        if self.state_of_issue(n) == "CLOSED":
            die("issue #%d is closed - its blockers can no longer change anything" % n)
        parent = gh_or_die("read issue #%d's parent" % n, self.gh.issue_parent, n)
        if parent is not None:
            die("issue #%d is a ticket of #%d's breakdown - use orch.sh ticket block or ticket"
                " unblock for a blocker in the same breakdown; for any other, #%d is the issue"
                " to block" % (n, parent, parent))

    # --- the writes ---

    def update(self, args: List[str]) -> int:
        n = self.file_args_issue("update", (), args)
        body = file_or_die("body", args[1])
        gh_or_die("replace the body of issue #" + n, self.gh.issue_body_edit, int(n), body=body)
        return 0

    def comment(self, args: List[str]) -> int:
        """The stateless counterpart to spec comment: a standalone spec review
        posts its summary on whatever issue it was pointed at."""
        n = self.file_args_issue("comment", (), args)
        body = file_or_die("body", args[1])
        gh_or_die("comment on issue #" + n, self.gh.issue_comment, int(n), body=body)
        return 0

    def publish(self, args: List[str]) -> int:
        """The publishing boundary a spec and a quick implementation call:
        files the issue, its title trimmed as GitHub stores it, under the
        ready-for-agent role's label, then reads its title and labels back -
        one retry on a mismatch or a failed read, a second failure dying
        naming the issue, so a half-published spec never reaches the next
        step - and prints its number."""
        if len(args) != 2:
            die("usage: orch.sh issue publish <title> <body-file>")
        # GitHub stores the title trimmed: the read-back compares against that.
        title, body_file = trim(args[0]), args[1]
        if not title:
            die("the title is empty")
        body = file_or_die("body", body_file)
        ready = self.triage_labels.label("ready-for-agent")
        n = gh_or_die("create the issue", self.gh.issue_create, title, labels=[ready], body=body)

        def verified() -> bool:
            got, labels = self.gh.issue_title_labels(n)
            return got == title and label_listed(labels, ready)

        verify_twice(
            "read issue #%d" % n,
            "issue #%d's title and '%s' label did not verify - checked twice, both failed"
            % (n, ready),
            verified,
        )
        print(n)
        return 0

    def triage(self, args: List[str]) -> int:
        """`issue triage <n> [--override | --check]`: moves an open issue to
        the repo's ready-for-agent label, so init --issue can adopt it - the
        planning close's one write to GitHub. One relabel adds ready-for-agent
        and removes the other triage-role labels the issue carries, the
        labels are read back through verify_twice, and one comment names the
        label it now carries. A held label - wontfix ahead of ready-for-human
        - is the human's to reverse: without --override it is printed, exit
        2, and nothing is written. --check writes nothing: the same read and
        role walk, then ready, the held label or movable on stdout."""
        usage = "usage: orch.sh issue triage <n> [--override | --check]"
        n = ""
        override = check = False
        for arg in args:
            if arg == "--override":
                override = True
            elif arg == "--check":
                check = True
            elif arg.startswith("-") or n:
                die(usage)
            else:
                n = arg
        if not plain_number(n) or (check and override):
            die(usage)
        ready = self.triage_labels.label("ready-for-agent")

        labels, _ = open_issue_read(
            self.gh, n, "issue #%s is not open - only an open issue is triaged to '%s'" % (n, ready))
        # One walk over the triage roles the issue carries: whether
        # ready-for-agent is among them, the held label, and every other one,
        # to remove.
        is_ready = False
        held = {"wontfix": "", "ready-for-human": ""}
        removed = []
        for role in TRIAGE_ROLES:
            label = self.triage_labels.label(role)
            if not label_listed(labels, label):
                continue
            if role == "ready-for-agent":
                is_ready = True
                continue
            if role in held:
                held[role] = label
            removed.append(label)
        held_label = held["wontfix"] or held["ready-for-human"]
        # A filed finding not yet triaged comes back through finding triage
        # first, which checks it against the default branch (ADR-0031); the
        # gate reads labels, not history, and --override does not bypass it.
        if finding_untriaged(labels, self.triage_labels):
            die(
                "issue #%s is a filed finding (%s) not yet triaged - triage it with %s"
                % (n, review_labels(labels)[0], finding_triage_cmd(self.env))
            )
        if check:
            print("ready" if is_ready else held_label or "movable")
            return 0
        # Already ready: nothing to move, and no comment to leave as noise.
        if is_ready:
            return 0
        if held_label and not override:
            print(held_label)
            return 2

        gh_or_die("relabel issue #" + n, self.gh.issue_relabel, int(n), add=[ready], remove=removed)

        def verified() -> bool:
            _, labels_now = self.gh.issue_state_labels(int(n))
            return label_listed(labels_now, ready) and not any(
                label_listed(labels_now, gone) for gone in removed
            )

        # Either death leaves the relabel standing and posts no comment.
        verify_twice(
            "read issue #" + n,
            "issue #%s's '%s' label did not verify - checked twice, both failed" % (n, ready),
            verified,
        )
        self.triage_comment(n, ready)
        return 0

    def triage_comment(self, n: str, ready: str) -> None:
        """Posts the comment naming the label issue #<n> now carries; a
        failure only warns, the relabel already verified."""
        try:
            self.gh.issue_comment(
                int(n), body="An orchestrator planning session triaged this issue to `%s`.\n"
                % ready)
        except GhFailed as failed:
            warn(
                "warning: issue #%s is labelled %s, but gh could not post the triage"
                " comment on it: %s" % (n, ready, gh_reason(failed.stderr))
            )

    def close(self, args: List[str]) -> int:
        """`issue close <n> (--completed | --duplicate-of <m>) --comment-file
        <file>`: the planning close's done-close - closes issue <n> as
        completed, or as a duplicate of <m>, the file's contents its closing
        comment. One gh call, the comment riding on the close; it reads
        nothing back and leaves the labels alone."""
        usage = (
            "usage: orch.sh issue close <n> (--completed | --duplicate-of <m>)"
            " --comment-file <file>"
        )
        n = ""
        completed = False
        dup: Optional[str] = None
        path: Optional[str] = None
        i = 0
        while i < len(args):
            arg = args[i]
            if arg in ("--duplicate-of", "--comment-file"):
                if i + 1 >= len(args):
                    die("%s needs a value (%s)" % (arg, usage))
                if arg == "--duplicate-of":
                    dup = args[i + 1]
                else:
                    path = args[i + 1]
                i += 2
                continue
            if arg == "--completed":
                completed = True
            elif arg.startswith("-"):
                die("unknown option: %s (%s)" % (arg, usage))
            elif n:
                die(usage)
            else:
                n = arg
            i += 1
        if not n:
            die(usage)
        require_issue_number(n, usage)
        n = canonical_number(n)
        if completed and dup is not None:
            die("give one of --completed or --duplicate-of, not both (%s)" % usage)
        if not completed and dup is None:
            die("give one of --completed or --duplicate-of (%s)" % usage)
        if dup is not None:
            if not plain_number(dup):
                die("--duplicate-of must be a plain issue number, got: %s (%s)" % (dup, usage))
            dup = canonical_number(dup)
            if dup == n:
                die("issue #%s cannot be a duplicate of itself" % n)
        if path is None:
            die("--comment-file is required (%s)" % usage)
        comment = comment_text_or_die("comment", path)
        if dup is not None:
            gh_or_die(
                "close issue #" + n, self.gh.issue_close, int(n),
                comment=comment, duplicate_of=int(dup),
                hint="--duplicate-of needs gh 2.102 or newer",
            )
        else:
            gh_or_die("close issue #" + n, self.gh.issue_close, int(n),
                      reason=COMPLETED, comment=comment)
        return 0


def run(argv: List[str], context: RunContext, gh=None) -> int:
    """`orch.sh issue <op> ...` in the run's context <context>: the real gh
    adapter unless a test hands in a fake."""
    noun = Issue(adapter(context.env) if gh is None else gh, context.git, context.env)
    op = argv[0] if argv else ""
    if op not in OPS.split("|"):
        die("unknown issue op: %s (want %s)" % (op or "<none>", OPS))
    return getattr(noun, op)(argv[1:])
