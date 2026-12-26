"""The spec noun (ADR-0067; the bash spec module went at its cutover) and its
two markers.

The noun is the spec review's one hand on GitHub. The body is the truth the
implement phase reads, so the four ways it is read and written - fetch,
update, comment and comments - go through here, where they are tested,
rather than through a `gh issue edit` in skill prose: each resolves the
number from the flow's state and runs the issue noun's op on it in-process.
A done flow's issue is finished work: state.json lingers after the flow
ends, so a spec op there would quietly touch an issue nobody is reviewing any
more - it refuses and points at the stateless issue ops. pause touches no
issue: it writes the spec-paused marker, the stop of the spec phase's session
once the spec is written. pause --round writes the round marker, the stop
after a spec review round, and in an autopilot flow releases the claim
through the Standing module's chain. Every verb keeps the bash module's
arguments, usage lines, stdout, exit codes, `orch:` messages and check order,
but for its departures from bash, among them the reason fetch's audit drift
line gives where git fails to read HEAD, which git_reason's docstring
(orch/git.py) states,
and refuses before any write. round-dir prepares a flow's round directory and
writes the round marker last; round reads the marker back for a resumed spec
phase.

The two markers sit in the handoff folder, and neither is a handoff - no
phase table entry names it, so handoff validate and doctor never look at it -
nor a state.json field (ADR-0005). The redo noun's redo spec (orch/redo.py)
moves both aside with the stale handoffs, by the names kept here.

The round directory itself - its files, the reset, what a round hands the
next and the round count's parse - is orch/spec_round.py's, which round-dir
and round reach it through.
"""
from __future__ import annotations

import os
from typing import Callable, List, Mapping, NamedTuple, Tuple

from orch import spec_round
from orch.autopilot_session import autopilot_active
from orch.common import (die, mkdir_p_or_die, plain_number, plain_positive_number, read_raw,
                         read_words, stdout_write, text_file_write)
from orch.flow_state import flow_state_file, require_state_read, require_value
from orch.gh import adapter_of
from orch.git import Git
from orch.handoff import handoff_dir
from orch.host import print_next_block
from orch.issue import Issue
from orch.repo import RepoPin
from orch.standing import standing_pause

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

# The verbs, in the unknown-op message's order.
OPS = "fetch|update|comment|comments|pause|round|round-dir"
# The verbs that read or write the flow's issue through the issue noun.
ISSUE_OPS = ("fetch", "update", "comment", "comments")

# The marker a spec phase leaves when it stops its session once the spec is
# written (#1181), holding the issue number: the fresh session's spec phase
# reads it and goes straight to the spec review. A file in the handoff folder
# but not a handoff - no phase table entry names it, so handoff validate and
# doctor never look at it - and no state.json field (ADR-0005). redo spec
# moves it aside with the stale handoffs.
SPEC_PAUSED_MARKER = "spec-paused"
# The round marker (#1346): the file a flow's spec review leaves in the
# handoff folder naming the flow's issue, a round k and the round count n, as
# one line `<issue> <k> <n>` - a format spec round alone reads. Like
# spec-paused it is no handoff and no state.json field.
SPEC_ROUND_MARKER = "spec-round"


class SpecCall(NamedTuple):
    """One spec command's inputs, built once by run after its entry read and
    handed to every op that acts on the flow's issue: the flow's issue and
    phase, the checkout root, the environment, gh_of - the maker of the gh
    adapter, so an op that makes no GitHub call never makes one - and the git
    adapter bound at the checkout root."""

    issue: str
    phase: str
    root: str
    env: Mapping[str, str]
    gh_of: Callable[[], object]
    git: Git


def spec_phase_guard(op: str, issue: str, phase: str, code: int) -> None:
    """The refusals every op that acts inside the spec phase shares once the
    caller holds the flow's <issue> and <phase> from its entry read - no
    recorded issue, a done flow, a phase other than spec - each dying with
    exit <code>; it reads nothing."""
    require_value("issue", issue, code)
    if phase == "done":
        die("the flow on issue #%s is done - spec %s acts only on an active flow" % (issue, op),
            code)
    if phase != "spec":
        die("spec %s runs only in the spec phase - the flow is at phase %s" % (op, phase), code)


def spec_marker_write(root: str, marker: str, line: str) -> None:
    """Creates the handoff folder of the checkout at <root> and writes <line>
    as the one line of the marker file <marker> in it - the one writer of the
    spec module's two markers; dies naming what it could not create or
    write."""
    directory = handoff_dir(root)
    mkdir_p_or_die(directory, "cannot create " + directory)
    path = "%s/%s" % (directory, marker)
    text_file_write(path, line + "\n", "cannot write " + path)


def issue_op(op: str, args: List[str], call: SpecCall) -> int:
    """`spec <fetch|update|comment|comments> <file>`: `issue <op>` on the
    flow's recorded issue, run in-process, so the drift line and every issue
    message come from the code that prints them. A done flow's issue is
    finished work - state.json lingers after the flow ends - so the op refuses
    it and points at the stateless issue op."""
    if len(args) != 1:
        die("usage: orch.sh spec <fetch|update|comment|comments> <file>")
    require_value("issue", call.issue)
    if call.phase == "done":
        die("the flow on issue #%s is done - spec %s acts only on an active flow's issue;"
            " for another issue use orch.sh issue %s <n> <file>" % (call.issue, op, op))
    return getattr(Issue(call.gh_of(), call.git, call.env), op)([call.issue, args[0]])


PAUSE_USAGE = "usage: orch.sh spec pause [--round <k>/<n>]"


def pause(args: List[str], call: SpecCall) -> int:
    """`spec pause`: stops the spec phase's session after the spec is
    written - writes the spec-paused marker, then prints the stop block with
    the host's Next line. The marker is written first, so a failed write
    prints no block; the phase is left at spec. With --round <k>/<n>, the
    stop after a spec review round instead: see pause_round."""
    if args[:1] == ["--round"]:
        return pause_round(args[1:], call)
    if args:
        die(PAUSE_USAGE)
    spec_phase_guard("pause", call.issue, call.phase, 1)
    spec_marker_write(call.root, SPEC_PAUSED_MARKER, call.issue)
    print_next_block(call.env,
                     "Spec #%s written. The spec review runs in a fresh session." % call.issue)
    return 0


def pause_round(args: List[str], call: SpecCall) -> int:
    """`spec pause --round <k>/<n>` (#1347): the stop after round k of n,
    k < n, has applied its answer - writes the round marker naming the
    flow's issue, the next round k+1 and the count n, so the fresh session's
    spec round resumes there, then prints the stop block. The marker is
    written first, so a failed write prints no block. The last round never
    pauses: the ticket breakdown and the handoff follow it in the same
    session. In an autopilot flow the round's session ends here: the claim is
    released between the marker and the block (#1457), and the next tick
    starts the next round."""
    if len(args) != 1:
        die(PAUSE_USAGE)
    k, n = spec_round.count_parse(args[0])
    if k >= n:
        die("round %d is the last of %d - the last round never pauses; go on to the ticket"
            " breakdown" % (k, n))
    spec_phase_guard("pause", call.issue, call.phase, 1)
    spec_marker_write(call.root, SPEC_ROUND_MARKER, "%s %d %d" % (call.issue, k + 1, n))
    if autopilot_active(call.env):
        standing_pause(call.gh_of(), call.issue, "wrote the round marker")
    print_next_block(call.env, "Spec review round %d of %d applied. Round %d runs in a fresh"
                     " session." % (k, n, k + 1))
    return 0


def round_dir(args: List[str], call: SpecCall) -> int:
    """`spec round-dir <k>/<n>`: round k's working directory made ready and
    printed, after the round marker naming the flow's issue, k and n is
    written - last, so a failed write prints no path and a round never runs
    without its marker."""
    if len(args) != 1:
        die("usage: orch.sh spec round-dir <k>/<n>")
    k, n = spec_round.count_parse(args[0])
    spec_phase_guard("round-dir", call.issue, call.phase, 1)
    rounds = spec_round.rounds_dir(call.root)
    directory = "%s/%d" % (rounds, k)
    spec_round.dir_reset(directory)
    if k == 1:
        spec_round.first_round_sweep(rounds, directory)
    else:
        spec_round.carry_into(rounds, k)
    spec_marker_write(call.root, SPEC_ROUND_MARKER, "%s %d %d" % (call.issue, k, n))
    stdout_write(directory + "/\n")
    return 0


def spec_round_marker_parse(marker: str) -> Tuple[str, int, int]:
    """The round marker at <marker>, its first line read as `<issue> <k> <n>`
    - a plain issue number, then a round and the round count no greater, two
    positive whole numbers, and nothing after - split on blanks as bash's
    `read` splits it. Dies, exit 2, naming the marker and its line when it
    is malformed, or saying it is empty when it holds nothing; a marker that
    cannot be read is empty, as bash's read of it gave no line."""
    rerun = "want <issue> <k> <n>; rerun orch.sh spec round-dir <k>/<n>"
    text = read_raw(marker) or ""
    if not text:
        die("malformed round marker %s: it is empty - %s" % (marker, rerun), 2)
    line = text.split("\n", 1)[0]
    issue, k, n, extra = read_words(line, 4)
    if not plain_number(issue) or not plain_positive_number(k) \
            or not plain_positive_number(n) or extra or int(k) > int(n):
        die("malformed round marker %s: '%s' - %s" % (marker, line, rerun), 2)
    return issue, int(k), int(n)


def round_op(args: List[str], root: str, env: Mapping[str, str]) -> int:
    """`spec round`: the round a resumed flow's spec review runs next, from
    the round marker - `<k> <n> applying` while the marker's round holds a
    saved apply answer (an apply died), `<k> <n> waiting` while it holds
    fundamental items back for the human's answer (autopilot), else `<k>
    <n>`, the marker's k - a stranded round's too, which apply then refuses
    - or k+1 once round k's directory holds round-complete - or `done <n>`
    once round n's does. Exit 1, printing nothing, when there is no marker
    or it names another issue; every failure is exit 2, so a caller never
    reads one as "no marker"."""
    if args:
        die("usage: orch.sh spec round", 2)
    state = require_state_read(flow_state_file(root), env, ("issue", "phase"), 2)
    spec_phase_guard("round", state["issue"], state["phase"], 2)
    marker = "%s/%s" % (handoff_dir(root), SPEC_ROUND_MARKER)
    if not os.path.isfile(marker):
        return 1
    issue, k, n = spec_round_marker_parse(marker)
    if issue != state["issue"]:
        return 1
    rounds = spec_round.rounds_dir(root)
    round_state = spec_round.Round("%s/%d" % (rounds, k)).state()
    if round_state in (spec_round.RoundState.APPLYING, spec_round.RoundState.WAITING):
        stdout_write("%d %d %s\n" % (k, n, round_state.value))
    elif round_state in (spec_round.RoundState.OPEN, spec_round.RoundState.STRANDED):
        stdout_write("%d %d\n" % (k, n))
    elif k < n:
        stdout_write("%d %d\n" % (k + 1, n))
    else:
        stdout_write("done %d\n" % n)
    return 0


def run(argv: List[str], context: RunContext, gh=None) -> int:
    """`orch.sh spec <op> ...` in the run's context <context>: the real gh
    adapter unless a test hands in a fake. Every op but round makes the entry
    read of the flow's issue and phase here, before the op is checked, then
    builds the SpecCall once and hands it on; round reserves exit 1 for "no round marker", so it
    makes its own read, dying exit 2, and is handed no SpecCall."""
    root, env = context.root, context.env
    op = argv[0] if argv else ""
    args = argv[1:]
    if op == "round":
        return round_op(args, root, env)
    state = require_state_read(flow_state_file(root), env, ("issue", "phase"), 1)
    if op not in OPS.split("|"):
        die("unknown spec op: %s (want %s)" % (op or "<none>", OPS))
    # The gh adapter on the pin of the checkout's repo, made at the first
    # GitHub call: only the issue ops and an autopilot flow's pause --round
    # make one.
    call = SpecCall(state["issue"], state["phase"], root, env,
                    adapter_of(gh, env, RepoPin(env, context.git)), context.git)
    if op in ISSUE_OPS:
        return issue_op(op, args, call)
    if op == "pause":
        return pause(args, call)
    return round_dir(args, call)
