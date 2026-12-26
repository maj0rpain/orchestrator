"""The Review record module: a concept module with no noun of its own,
holding the review loop's record read, which the review and redo nouns, doctor
and status share. It imports neither the review noun (orch.review) nor the
redo noun (orch.redo), so neither noun depends on the other through it.

It holds the review loop's terminal-state read: an iteration's record path
(review_record_path), the record's Terminal state section
(review_record_terminal), and the classification itself, review_terminal,
messages included, one entry point answering a Terminal of its word, detail
and the record it read - the flat one or, while a redo is half-finished,
its retired copy under pre-redo-<n>/ - with the lines and exit status
`review terminal` prints derived from them; and `review retire <n>`'s move
of the iteration records aside into pre-redo-<n>/ (review_retire), which a
redo review makes, its <n> read in canonical form (canonical_number) where
bash kept it as written. tests/test_review_record.py pins this
classification, and tests/test_review_noun.py reads it through `review
terminal`. The review and redo nouns hand over the flow state they read;
doctor's terminal-state check hands over none, and the classification reads
the redo keys itself, only when the flat record is gone. The record path,
the classification and the retire take the checkout as a BoundCheckout:
they make and read the review directory at its directory, and name the
review directory under its root as given in their refusals, as the
classification's record names the record it read - save the retire's
refusals raised by move_files_aside, which name the pre-redo folder under
the directory it is handed.

Beside it: redo_midway, the predicate that says a redo is half-finished,
which the terminal-state read and orch.redo's retire plan share; and the
budget fallback and its default of 5 (review_budget_fallback), which the
review and redo nouns, doctor's budget check and status read.
"""
from __future__ import annotations

import fnmatch
import os
from typing import List, Mapping, NamedTuple, Optional

from orch.branch import branch_name_redo
from orch.checkout import BoundCheckout
from orch.common import (ORCH_DIR_NAME, canonical_number, capture, die, int_as_test_reads,
                         mkdir_p_or_die, move_files_aside, plain_number, read_raw, trim)
from orch.flow_state import flow_state_file, flow_state_get_many
from orch.markdown import section_body

TERMINAL_HEADING = "## Terminal state"
# The separators `stop` may carry its reason after, on the same line.
STOP_SEPARATORS = ("-", "–", "—", ":")
# The one expected-shape line a malformed terminal state is quoted with.
MALFORMED_SHAPE = ("expected: first line 'ready', or 'stop' with its reason after a separator "
                   "(-, –, —, :) or on the lines below")


def review_dir(root: str) -> str:
    """The review directory of the checkout at <root>, where every review
    record lies."""
    return "%s/%s/review" % (root, ORCH_DIR_NAME)


def _review_dir_made(checkout: BoundCheckout) -> str:
    """The review directory at <checkout>'s directory, made; dies naming it
    under <checkout>'s root when it cannot be made."""
    directory = review_dir(checkout.directory)
    mkdir_p_or_die(directory, "cannot create the review directory %s" % review_dir(checkout.root))
    return directory


def _record_name(i: str) -> str:
    """Iteration <i>'s review record's name in the review directory, <i> a
    plain number read in base 10."""
    return "iteration-%02d.md" % int(i, 10)


def review_record_path(checkout: BoundCheckout, i: str) -> str:
    """The path of iteration <i>'s review record at <checkout>'s directory,
    as `review path` gives it - numeric check, base 10, the review directory
    made - reading no state. Dies when <i> is not a plain number or the
    directory cannot be made, naming it under <checkout>'s root."""
    if not plain_number(i):
        die("not an iteration number: %s" % i)
    # Flat, and numbered on across every loop the flow runs: one flow, one
    # trail, and nothing is ever moved aside for a loop that comes later.
    return "%s/%s" % (_review_dir_made(checkout), _record_name(i))


def review_record_terminal(path: str) -> Optional[str]:
    """The Terminal state section of the record at <path>, its trailing
    newlines dropped, when the record exists and the section holds more than
    whitespace - the one test of a loop's recorded end; None otherwise."""
    if not os.path.isfile(path):
        return None
    text = "\n".join(section_body(read_raw(path) or "", TERMINAL_HEADING)).rstrip("\n")
    return text if trim(text) else None


# The keys the fallback to a retired record reads.
FALLBACK_KEYS = ("issue", "slug", "branch", "redo_count")
# The keys `review terminal` reads, the fallback's among them, in one read.
TERMINAL_KEYS = ("iteration", "budget") + FALLBACK_KEYS


def redo_midway(issue: str, slug: str, branch: str, redo_count: str) -> Optional[str]:
    """<redo_count> while a redo is half-finished, else None; reads nothing -
    the caller holds the Flow state's branch and redo_count. True between a
    redo's branch retire and its closing write, which clears state.branch:
    redo_count is above 0 and <branch> is exactly the -redo-<redo_count> name
    of <issue> and <slug> (the exact name, so a slug that merely ends that way
    does not match: #2550). The one test `orch.redo`'s retire plan and the
    review loop's terminal-state read both make, so they never disagree on
    whether a redo is resuming."""
    count = int_as_test_reads(redo_count)
    if count is None or count <= 0:
        return None
    if branch != branch_name_redo(issue, slug, redo_count):
        return None
    return redo_count


def _terminal_record(checkout: BoundCheckout, i: str,
                     state: Optional[Mapping[str, str]]) -> str:
    """The record iteration <i>'s terminal state is read from, by its path
    in the review directory: the flat iteration-NN.md, or, when that is gone
    at <checkout>'s directory while a redo review is half-finished
    (redo_midway), the same record under pre-redo-<redo_count>/ if it is
    there. <state> holds the FALLBACK_KEYS a caller already read; when None,
    state is read only on that fallback, those keys in one read, a failed
    one counting as no redo in progress. Dies as review_record_path does."""
    flat = review_record_path(checkout, i)
    name = _record_name(i)
    if not os.path.exists(flat):
        redo_state = state if state is not None else flow_state_get_many(
            flow_state_file(checkout.directory), FALLBACK_KEYS)
        n = redo_midway(redo_state["issue"], redo_state["slug"], redo_state["branch"],
                        redo_state["redo_count"]) if redo_state else None
        if n:
            retired = "pre-redo-%s/%s" % (n, name)
            if os.path.exists("%s/%s" % (review_dir(checkout.directory), retired)):
                return retired
    return name


class Terminal(NamedTuple):
    """review_terminal's answer. <word> is the classification: ready, stop,
    none, pending, interrupted, malformed or unreadable. <detail> is the
    lines after it, joined with newlines, its trailing newlines stripped:
    the stop reason and the lines below it, the expected-shape line for
    malformed, review_record_path's own message for unreadable, "" otherwise.
    <record> is the path of the record the classification looked at, the
    flat one or a half-finished redo's retired copy, whether or not a file
    is there, named under the checkout's root as given, for a message to
    name; "" for none and unreadable, which look at no path."""

    word: str
    detail: str
    record: str

    @property
    def lines(self) -> List[str]:
        """The answer as `review terminal` prints it: the word, then the
        detail's lines - and, for unreadable alone, the blank line bash's
        kept newline gave, added here and nowhere else."""
        lines = [self.word] + (self.detail.split("\n") if self.detail else [])
        return (lines + [""]) if self.word == "unreadable" else lines

    @property
    def status(self) -> int:
        """`review terminal`'s exit status: 0 for ready and stop, else 1."""
        return 0 if self.word in ("ready", "stop") else 1


def review_terminal(checkout: BoundCheckout, i: str, budget: str,
                    state: Optional[Mapping[str, str]] = None) -> Terminal:
    """The review loop's last iteration, <i>, classified against <budget>
    as the bash classifier did, its bash copy gone: a Terminal of its word,
    detail and the record it read at <checkout>'s directory, named under
    its root.

    The section is read as markdown is written: blank lines under the heading
    are skipped, the first line is trimmed, and `stop` may carry its reason
    on the same line after a separator (-, –, —, :). Anything else in a
    non-empty section is malformed. A missing or empty record is pending
    short of the budget and interrupted once it is spent. While a redo review
    is half-finished and the flat record is gone, the record is read from
    pre-redo-<redo_count>/. <state> is the FALLBACK_KEYS the caller already
    read, or None, and then they are read here at most once, only when the
    flat record is gone."""
    if int_as_test_reads(i) == 0:
        return Terminal("none", "", "")
    in_review_dir, err, died = capture(lambda: _terminal_record(checkout, i, state))
    if died:
        # review_record_path's own last orch: line.
        return Terminal("unreadable", err.rpartition("orch: ")[2].rstrip("\n"), "")
    record = "%s/%s" % (review_dir(checkout.root), in_review_dir)
    # A loop can stop short of its budget, so a recorded terminal state is
    # read whatever the iteration; only its absence depends on the budget.
    sec = review_record_terminal("%s/%s" % (review_dir(checkout.directory), in_review_dir))
    if sec is None:
        n, budget_n = int_as_test_reads(i), int_as_test_reads(budget)
        pending = n is not None and budget_n is not None and n < budget_n
        return Terminal("pending" if pending else "interrupted", "", record)
    # The section from its first line holding more than spaces and tabs on.
    lines = sec.split("\n")
    start = next(k for k, line in enumerate(lines) if line.strip(" \t"))
    first_raw, _, rest = "\n".join(lines[start:]).rstrip("\n").partition("\n")
    first = trim(first_raw)
    if first == "ready":
        return Terminal("ready", "", record)
    if first.startswith("stop"):
        after = trim(first[len("stop"):])
        sep = next((s for s in STOP_SEPARATORS if after.startswith(s)), "")
        # Bare `stop`, or `stop` and a separator: anything else after the word
        # (`stopped`, `stop CI failed`) falls through to malformed.
        if not after or sep:
            reason = trim(after[len(sep):])
            return Terminal("stop", "\n".join(part for part in (reason, rest) if part),
                            record)
    return Terminal("malformed", MALFORMED_SHAPE, record)


def review_retire(checkout: BoundCheckout, n: str) -> str:
    """`review retire <n>`'s move: every iteration record at <checkout>'s
    directory moved into review/pre-redo-<n>/, the review directory made
    first, dying naming it under <checkout>'s root when it cannot be; the
    folder's path at the directory, which the verb prints. A folder that
    exists is the one a run of this same redo made before dying, so it is
    resumed into, but one already holding a record being moved is refused
    before any move (move_files_aside). Dies first when <n> is not a plain
    number. It reads no state: the caller requires the flow."""
    if not plain_number(n):
        die("not a redo number: %s" % n)
    directory = _review_dir_made(checkout)
    dest = "%s/pre-redo-%s" % (directory, canonical_number(n))
    names = sorted(name for name in os.listdir(directory)
                   if fnmatch.fnmatchcase(name, "iteration-*.md")
                   and os.path.exists(os.path.join(directory, name)))
    move_files_aside(directory, dest, "a review record - redo_count should only increase", names)
    return dest


# What a review budget reads as when nobody has set one - a flow started
# before the key existed, or a value nothing can count. The bound lives here
# rather than in the skill's prose: a session that has spent four iterations
# arguing with itself is exactly the one that would re-remember five as six.
# The number itself is the one recorded in state, whether a human, the
# autopilot plan or the review loop's driver chose it.
DEFAULT_BUDGET = "5"


def review_budget_fallback(raw: str) -> str:
    """The budget read from state, <raw>, or DEFAULT_BUDGET where it is
    empty or not a plain number - as bash's review_budget_fallback was, the
    bash copy gone. Doctor's budget check reads it too."""
    return raw if plain_number(raw) else DEFAULT_BUDGET
