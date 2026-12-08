"""The Review record module: a concept module with no noun of its own,
holding the review loop's record read, which the review and redo nouns, doctor
and status share. It imports neither the review noun (orch.review) nor the
redo noun (orch.redo), so neither noun depends on the other through it.

It holds the review loop's terminal-state read: an iteration's record path
(review_record_path), the record's Terminal state section
(review_record_terminal), the record the terminal state is read from, the
flat one or, while a redo is half-finished, its retired copy under
pre-redo-<n>/ (review_terminal_record), whether the flat record is gone
(review_flat_record_gone), and the classification itself
(review_terminal_state), messages included; and `review
retire <n>`'s move of the iteration records aside into pre-redo-<n>/
(review_retire), which a redo review makes, its <n> read in canonical form
(canonical_number) where bash kept it as written. tests/test_review_record.py pins
this classification by the golden review records of tests/review_terminal/,
bash's answers while the bash noun stood, and tests/test_review_noun.py reads
them through `review terminal`.

Beside it: redo_midway, the predicate that says a redo is half-finished,
which the terminal-state read and orch.redo's retire plan share; the budget
fallback and its default of 5 (review_budget_fallback), which the review and
redo nouns, doctor's budget check and status read; and review_terminal_report,
the terminal-state check's classification doctor reads in process, a
TerminalReport of its word, detail and record path.
"""
from __future__ import annotations

import fnmatch
import os
from typing import List, Mapping, NamedTuple, Optional, Tuple

from orch.branch import branch_name_redo
from orch.common import (ORCH_DIR_NAME, canonical_number, capture, die, int_as_test_reads,
                         is_positive_int, mkdir_p_or_die, move_files_aside, plain_number,
                         read_raw, trim)
from orch.flow_state import flow_state_file, flow_state_get_many
from orch.handoff import section_body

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


def review_record_path(root: str, i: str) -> str:
    """The path of iteration <i>'s review record in the checkout at <root>,
    as `review path` gives it - numeric check, base 10, the review directory
    made - reading no state. Dies when <i> is not a plain number or the
    directory cannot be made."""
    if not plain_number(i):
        die("not an iteration number: %s" % i)
    # Flat, and numbered on across every loop the flow runs: one flow, one
    # trail, and nothing is ever moved aside for a loop that comes later.
    directory = review_dir(root)
    mkdir_p_or_die(directory, "cannot create the review directory %s" % directory)
    return "%s/iteration-%02d.md" % (directory, int(i, 10))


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


def review_terminal_record(root: str, i: str,
                           state: Optional[Mapping[str, str]] = None) -> str:
    """The path of the record iteration <i>'s terminal state is read from:
    the flat iteration-NN.md, or, when that is gone while a redo review is
    half-finished (redo_midway), the same record under
    review/pre-redo-<redo_count>/ if it is there. A caller that already read
    FALLBACK_KEYS hands them over as <state>; otherwise it reads state only
    on that fallback, those keys in one read, a failed one counting as no
    redo in progress. Dies as review_record_path does."""
    flat = review_record_path(root, i)
    if not os.path.exists(flat):
        if state is None:
            state = flow_state_get_many(flow_state_file(root), FALLBACK_KEYS)
        n = state and redo_midway(state["issue"], state["slug"], state["branch"],
                                  state["redo_count"])
        if n:
            retired = "%s/pre-redo-%s/%s" % (review_dir(root), n, os.path.basename(flat))
            if os.path.exists(retired):
                return retired
    return flat


def review_flat_record_gone(root: str, i: str) -> bool:
    """Whether iteration <i> is an integer above 0 and its flat
    iteration-NN.md is gone - the one state in which review_terminal_record
    looks past it (redo_midway)."""
    if not is_positive_int(i):
        return False
    flat, _, died = capture(lambda: review_record_path(root, i))
    return not died and not os.path.exists(flat)


def review_terminal_state(root: str, i: str, budget: str,
                          state: Optional[Mapping[str, str]] = None) -> Tuple[List[str], int]:
    """The review loop's last iteration, <i>, classified against <budget>,
    as bash's review_terminal_state was, its bash copy gone: (its lines, its
    status). The first line is
    the classification word: ready or stop (status 0), or none, pending,
    interrupted, malformed or unreadable (status 1). For stop the recorded
    reason follows, for malformed the expected-shape line, and for
    unreadable review_record_path's own message.

    The section is read as markdown is written: blank lines under the heading
    are skipped, the first line is trimmed, and `stop` may carry its reason
    on the same line after a separator (-, –, —, :). Anything else in a
    non-empty section is malformed. A missing or empty record is pending
    short of the budget and interrupted once it is spent. While a redo review
    is half-finished and the flat record is gone, the record is read from
    pre-redo-<redo_count>/ (review_terminal_record), <state> its keys when
    the caller read them."""
    if int_as_test_reads(i) == 0:
        return ["none"], 1
    path, err, died = capture(lambda: review_terminal_record(root, i, state))
    if died:
        # The detail is review_record_path's own last orch: line, its
        # newline kept, so a blank line follows.
        return ["unreadable"] + err.rpartition("orch: ")[2].split("\n"), 1
    # A loop can stop short of its budget, so a recorded terminal state is
    # read whatever the iteration; only its absence depends on the budget.
    sec = review_record_terminal(path)
    if sec is None:
        n, budget_n = int_as_test_reads(i), int_as_test_reads(budget)
        pending = n is not None and budget_n is not None and n < budget_n
        return ["pending" if pending else "interrupted"], 1
    # The section from its first line holding more than spaces and tabs on.
    lines = sec.split("\n")
    start = next(k for k, line in enumerate(lines) if line.strip(" \t"))
    first_raw, _, rest = "\n".join(lines[start:]).rstrip("\n").partition("\n")
    first = trim(first_raw)
    if first == "ready":
        return ["ready"], 0
    if first.startswith("stop"):
        after = trim(first[len("stop"):])
        sep = next((s for s in STOP_SEPARATORS if after.startswith(s)), "")
        # Bare `stop`, or `stop` and a separator: anything else after the word
        # (`stopped`, `stop CI failed`) falls through to malformed.
        if not after or sep:
            reason = trim(after[len(sep):])
            return ["stop"] + ([reason] if reason else []) + (rest.split("\n") if rest else []), 0
    return ["malformed", MALFORMED_SHAPE], 1


def review_retire(root: str, n: str) -> str:
    """`review retire <n>`'s move: every iteration record of the
    checkout at <root> moved into review/pre-redo-<n>/, the review directory
    made first; the folder's path, which the verb prints. A folder that
    exists is the one a run of this same redo made before dying, so it is
    resumed into, but one already holding a record being moved is refused
    before any move (move_files_aside). Dies first when <n> is not a plain
    number. It reads no state: the caller requires the flow."""
    if not plain_number(n):
        die("not a redo number: %s" % n)
    n = canonical_number(n)
    directory = review_dir(root)
    dest = "%s/pre-redo-%s" % (directory, n)
    mkdir_p_or_die(directory, "cannot create the review directory %s" % directory)
    names = sorted(name for name in os.listdir(directory)
                   if fnmatch.fnmatchcase(name, "iteration-*.md")
                   and os.path.exists(os.path.join(directory, name)))
    move_files_aside(directory, dest, "a review record - redo_count should only increase", names)
    return dest


# What a review budget reads as when nobody has set one - a flow started
# before the key existed, or a value nothing can count. The bound lives here
# rather than in the skill's prose: a session that has spent four iterations
# arguing with itself is exactly the one that would re-remember five as six.
# The number itself is the human's, read from state.
DEFAULT_BUDGET = "5"


def review_budget_fallback(raw: str) -> str:
    """The budget read from state, <raw>, or DEFAULT_BUDGET where it is
    empty or not a plain number - as bash's review_budget_fallback was, the
    bash copy gone. Doctor's budget check reads it too."""
    return raw if plain_number(raw) else DEFAULT_BUDGET


class TerminalReport(NamedTuple):
    """review_terminal_report's answer: <word>, the classification (ready,
    stop, none, pending, interrupted, malformed or unreadable); <detail>,
    the lines after it joined with newlines, its trailing newlines stripped,
    so the unreadable answer's blank tail is dropped here, once; and
    <record>, the path of the record the malformed remedy names, "" for
    every other word."""

    word: str
    detail: str
    record: str


def review_terminal_report(root: str, i: str, budget: str) -> TerminalReport:
    """What doctor's terminal-state check reads for the checkout at <root>,
    handed the iteration <i> and budget <budget> it already read:
    review_terminal_state's classification as a TerminalReport. Flow state
    is read once, and only when the flat record is gone, for the retired
    record of a half-finished redo."""
    state = None
    if review_flat_record_gone(root, i):
        # A failed read counts as no redo in progress, and is not made again.
        state = flow_state_get_many(flow_state_file(root), FALLBACK_KEYS) or {}
    lines, _ = review_terminal_state(root, i, budget, state)
    word = lines[0]
    record = review_terminal_record(root, i, state) if word == "malformed" else ""
    return TerminalReport(word, "\n".join(lines[1:]).rstrip("\n"), record)
