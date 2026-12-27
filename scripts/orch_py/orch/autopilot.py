"""orch.sh's autopilot noun (ADR-0067). orch.sh hands the noun to the
package, and the bash autopilot module is gone: each helper ported from it is
named for its bash one without the `autopilot_` prefix, its bash name noted as
`bash <name>`, and keeps its messages and its order of steps, save the
departures below.
run(argv, context) takes the arguments after `autopilot`, as orch.sh hands them
on, and the run's context, and returns the exit code; every error dies through
orch.common.die. It dispatches every verb, refusing an unknown op and each
verb's arguments, and runs them all.

What the bash noun had: `settings`, `show`, `active`, `rounds`, `budget`,
`start`, `candidates`, `watch`, the question, reply and re-entry verbs
`questions`, `reply`, `resume`, `ask`, `answer` and `reenter`, and the Sync
request verbs `sync`, `sync-finish`, `sync-dropped` and `sync-fail`, over the
Standing module's transitions, `run`, the session wrapper a tick starts, with
its session end, the pause files it reads and extends and the review budget
record, and `tick` - the pause checks, the claims read and stale cleanup, the
done read, the merged-PR close, the label check, the hourly housekeeping, sync
detection's sync requests, and ranking and Pickup within the Cap and the Sync
slots, each run started detached as `orch.sh autopilot run <issue>`. Each keeps
the bash noun's stdout, exit codes and `orch:` messages, in a plain and an
autopilot (ORCH_AUTOPILOT=1) session, save the departures below.

What the bash noun never had, so no parity is claimed for it: `merge` and
`merge-candidates`, over the Merge approval module; the tick's watch over the
base branches - the one rerun of a failing one's failed jobs, which the Base
breakage module judges, the issue filed when that does not help, which the
Breakage issue module writes, and that issue's close or `base` stop, which the
Breakage end module judges - and Pickup's own base and plan for such an issue;
what is still owed to the PRs of a merged batch, which the Batch landing module
pays; the upkeep of the merge approvals; the merge queue's steps, which the Queue steps
module takes; `tick --queue`, the looks at the PRs the queue waits for between
two ticks, over the Queue look module; sync detection's recovery syncs, which the Merge sync module makes,
its `ci` and `sync` stops and its base notice; the release with no stop of a
dead step's claim; the history file, with the line `run` and stale cleanup add
for an ended session, its one fill from the session logs and the housekeeping's
drop of its lines older than a year; and the status file (orch.status_file) a
tick writes at its start, after the merge queue's steps and at its end, with the
needs-human issues read for it alone.

Twenty-six departures. The settings and the arguments: (1) `run <issue>` reads
its issue in canonical form (canonical_number), so the messages and paths naming
it give it without leading zeros, where bash kept them as written. (2) The gate
`tick` and `watch` start with also checks the `rounds` and `budget` settings,
where bash checked no setting past the permission mode, model and effort. (3)
`settings` and `show` list a tenth and an eleventh setting, base-breakage and
merge-batch, and a tick refuses a bad one, or a bad CI grace knob, before any
GitHub call, where bash listed nine and read none of these. (4) A git config
scope git cannot read is refused, where bash read it as holding nothing. (5) The unknown-op refusal names `merge` and
`merge-candidates` too, where bash had neither.

The verbs: (6) `start` refuses a closed issue, an issue in a loop of open
blockers and a failed blocker read, each before the post, and prints a third
line, `waits for ` and each open blocker, for an issue that has one, where bash
checked neither the issue's state nor its blockers and printed two; and it reads
the plan file once and posts the text it checked, where bash read the file again
for the post, so a file changed since the check was posted unchecked, and one
gone or unreadable by then left a plan comment with no plan in it. (7) An
eligible `candidates` line ends in ` waits ` and the issue's open blockers,
where bash's ended at the verdict; a named issue's blockers take a read of their
own, whose failure is a death bash did not have; `--all` and `--limit` take each
issue's authorship, parent and blockers from the one listing, so bash's deaths
over the trust check or the parent read of a listed issue are gone; and a parent
in another repository is warned of and counts as none, where bash skipped its
issue as a ticket. (8) `questions` also lists an issue at orch:done stopped by
the merge queue, over its PR's CI or over its green base, where bash listed one
stopped by a sync alone, and it skips an issue of no flow before it reads its
comments, where bash read them, a failed read ending the verb. (9) `reply`
refuses a file of whitespace alone, or one that is no text, where bash refused
an empty one alone, and one that cannot be read before any GitHub read, and
posts the text it read then, where bash left the file to gh at the post. (10)
`sync-finish` and `sync-dropped` first move the PR's merge approval to the
pushed commit, warning when that fails, where bash knew no approval. (11)
`watch` holds its pidfile by a lock, so its refusal may name no pid and a failed
lock is a death of its own, where bash went by the pidfile's record alone;
checkouts that cannot be read are a death before its first tick, unless a stop
came by then, where bash ran on while each tick failed; and a tick that refuses
TERM is a death naming its pid, where bash ignored it. A pidfile that cannot be
written, like a run record `run` cannot write, ends the verb with an `orch:`
line naming the file, where bash showed the shell's own error.

The records and the pauses: (12) a claim is told as this clone's by its claim
identity, where bash went by the hostname alone (ORCH_HOST_ID replaces either),
and an issue's tick record names the run once it is started, where bash's went
on naming the tick. (13) A pause or hit file that exists but cannot be read is a
death, the file kept, where bash took a pause as passed and a hit as none. (14)
The GitHub pause's line says the tick still writes its status file, where bash
said it does nothing; and a held usage pause ends the tick after the early
pauses are looked at, so both can be named, where bash's tick ended at the
first. A GitHub pause that sync detection meets stops it at the next PR and ends
the tick there, with the pause's line and exit 0, where bash's went through the
rest of its table and on to the ranking; and one met in the done read or the
merged-PR close ends the tick before the housekeeping, where bash next looked
for one after it. (15) A usage limit's `resets <time>` that has only just passed
is read as passed, where bash took the next such time. (16) A session's last
reply that its log marks as not an error is not searched for a usage limit's
message, so a session whose reply only quotes one gets a failure stop, where
bash searched every last reply and made a limit stop of it. (17) The label check
runs at most once a tick, first in the housekeeping and otherwise before the
tick's first label write or claim, and has more labels to ensure, where bash ran
it on every unpaused tick; of the merge queue, it runs before the claim of a step
on a PR alone and before a sync request, not before the claims for the merge of a
merge batch, which adds no label. (18) A tick's stop keeps its landed record across
ticks, so a retry goes on from the first write that did not land, where bash's
began again; a stop taken up again ends as the stop that opened the record, so
stale cleanup finishes Pickup's stop as Pickup's, where bash made one of its
own; and a record that cannot be made is warned of, the stop running without
one. (19) The backstop line of a run whose launcher could not be started ends in
`no session ran`, where bash's did not say so. (20) The plan comment that
`rounds`, `budget` and Pickup's minimal plan step read or write, the stderr of a
step run in-process, gh's output and the text of a comment are held in memory,
so the deaths and failed steps bash had over a temp file for one are gone; the
stop chain's state and a child step's stderr still take one.

The tick's choices: (21) sync detection requests no sync while the base's CI
cannot be read, nor while it is failing, unless the PR is the fix of that
breakage, nor for a PR approved for merging, where bash requested one for every
conflicting PR; and it lists the open PRs only when an issue at orch:done could
take a step, and not again when the tick has listed them, where bash listed them
whenever an issue was at orch:done. (22) The ranking puts a base breakage's
issue before every other, where bash ranked sync requests first, then by phase
and age. (23) Pickup leaves unstarted, unclaimed, an issue waiting on an open
blocker, a sync request aside, one whose earlier run in this clone is still
alive, and a review whose PR and its base are both failing, unless the PR is the
fix of that breakage, or whose CI cannot be read, where bash claimed each; and
it passes over an issue a claim already holds with no direct read, where bash
read it and tried the claim, a failure of either but a lost race ending the
tick.

What the reads under them answer: (24) a plan with CRLF line ends, in a comment
or in `start`'s file, reads as its LF twin, and a line that opens with an inline
span in three backticks opens no code fence, where bash found no section in the
one and read all below the other as fenced; `start` reports a plan it cannot
read in one FAIL line, `could not read <path>`, where bash gave FAIL lines for
every section; and `start` refuses a plan that repeats a required section or its
`## Autopilot` block, in the FAIL line `repeated section: ## <heading>`, where
bash read the repeats as one section. In a checkout whose flow state.json exists
but cannot be read, `start` refuses a plan with no `## Host fallbacks` section
and Pickup's minimal plan carries one, where bash took that state for a flow's
from before 1.0.0 and required none. (25) Stale cleanup's stop names and quotes,
as the session's log, only a file named in full as one,
`<issue>-<phase>-<stamp>.log`, and none stamped before the claim's start, where
that start reads as a time, where bash took the newest `<issue>-<phase>-*.log`,
one from before the claim included. (26) A stop gives the reason of a captured
Pickup step (settled), the path of a side checkout whose state cannot be read
(flow_values), the reason the plan's Budget could not be recorded, the
session log's path and a session's final reply each as one code span, where bash
gave the reasons and the paths as they came and set the reply in asterisks. The
departures of the modules these run through are named there: the Standing
module's in orch/standing.py, those of Pickup's side checkout and the
housekeeping's sweep in orch/side_checkout.py, and those of a gh failure's
reason and of the gh adapter's reads in orch/gh.py.

The helpers that the tick's several kinds of step share are held by the Tick
step module (orch/tick_step.py), those ported from bash among them; their
departures are named here.

The orch.sh children it starts: the watch's fresh `orch.sh autopilot tick` per
tick and, between two, `orch.sh autopilot tick --queue` at each 15-second mark
that finds the look record (orch/queue_look.py) there, a tick's init, `base set
--flow` and redo in a side checkout, its runs, and a run's `verification stop`.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import (Any, Callable, Dict, FrozenSet, List, Mapping, NamedTuple,
                    Optional, Sequence, Set, Tuple)

from orch import history, liveness
from orch.accepted_rerun import accepted_reruns, accepted_reruns_add
from orch.agent import autopilot_setting_check, default_plugin_root
from orch.autopilot_session import (LimitPause, autopilot_active, autopilot_dir, early_pause,
                                    epoch_iso, github_pause, iso_epoch, usage_pause)
from orch.base import LookupAdapters, base_branch_into, default_branch
from orch.base_breakage import (FailingCommit, failing_commit, newest_green, rerun_results,
                                reruns_due)
from orch.base_ci import (BaseCi, BaseReadings, base_commits_ci, base_commits_of, base_synced,
                          contained_commit)
from orch.base_notice import base_notice_posted, base_notice_text
from orch.batch_landing import landings_tend
from orch.blockers import open_references
from orch.branch import branch_name_flow
from orch.breakage_end import (DUPLICATE_KIND, Work, aftermath, base_stop_holds, base_stop_text,
                               base_stopped, duplicate_text, fix_merged_text, green_again_text,
                               merged_fix, work_on)
from orch.breakage_issue import (BROKEN_LABEL, BROKEN_LABEL_ENTRY, BUG, BreakageIssue,
                                 OpenBreakages, breakage_body, breakage_issue_of, breakage_labels,
                                 breakage_read, breakage_title)
from orch.checkout import checkout_has_flow, checkouts_unreadable, main_checkout_or_die
from orch.ci import (FAILING_BUCKETS, VERDICT_FAILING, VERDICT_RUNNING, ci_counted_failed,
                     ci_grace_or_die)
from orch.ci_stop import ci_stop_detail, fix_ci_stop_detail
from orch.common import (canonical_number, capture, capture_quiet, comment_file_or_die, die,
                         epoch_kept, err_line, exit_status, file_or_die, file_write_atomic,
                         is_positive_int, lines_of, list_join, lines_print, plain_number, read_raw,
                         rm_f, stderr_write, stdout_write, step_reason, subshell, warn)
from orch.filed_finding import filing_labels_ready, finding_untriaged, triage_role_label
from orch.flow_state import (flow_state_file, flow_state_get_many, require_state_exists,
                             state_write_many)
from orch.gh import (COMPLETED, LABEL_READ_LIMIT, POOL_NAMES, CandidateRow, ClaimRow, FlowRow,
                     GhFailed, OpenPr, Pool, StateRow, adapter_of, any_labels_phrase, claim_ref,
                     gh_die, gh_issue_not_found, gh_or_die, gh_reason, label_drifted,
                     label_listed, pools_parse)
from orch.git_helpers import config_scope_read_or_die
from orch.handoff import (AUTOPILOT_HEADING, autopilot_block_values, handoff_check_text,
                          handoff_comment_missing, handoff_comment_post, handoff_required,
                          recorded_issue)
from orch.host import CLAUDE, host_detect
from orch.issue_timeline import (Entry, timeline_answers, timeline_body, timeline_ci_stop_head,
                                 timeline_handoff, timeline_question, timeline_read_or_die,
                                 timeline_read_or_raise, timeline_reentered, timeline_replied)
from orch.markdown import code_span
from orch.marked_comment import marked_comment_write
from orch.merge_approval import (MERGE_LABEL, MERGE_LABEL_ENTRY, Approvals, Approver, FlowPr,
                                 LandedPr, OpenPrs, OpenPrsReading, QueuedPr, Upkeep,
                                 flow_issue_of)
from orch.merge_queue import known_tip, known_tip_holds
from orch.merge_settle import base_settled
from orch.merge_step import QueueRun
from orch.merge_sync import SyncEnd, SyncPr, queue_sync
from orch.merge_wait import ON_RECOVERY, QUEUE_WAITS, RECOVERY_WAITS, waits_end_but
from orch.merged_close import close_missed_issues
from orch.needs_human import may_need_human, pending_of
from orch.phases import PHASES, STAGES
from orch.plugin_manifest import plugin_version
from orch.queue_look import (LookRecord, WaitedPr, look_ends_wait, look_record_path,
                             look_record_read, look_record_remove, look_record_write)
from orch.queue_status import DoneListing, QueueStatus
from orch.queue_steps import QueueEnd, queue_steps
from orch.repo import REPO_REMEDY, RepoPin, owner_name
from orch.session_log import log_append, log_warn, session_log_read
from orch.side_checkout import (SideCheckoutRun, finished_sweep, side_checkout_add,
                                side_checkout_for_issue, side_checkout_free_slug,
                                side_checkout_missing)
from orch.standing import (STANDING_BASE_PHASE, STANDING_CI_PHASE, STANDING_HUMAN_LABEL,
                           STANDING_MERGE_PHASE, STANDING_SYNC_LABEL, STANDING_SYNC_PHASE,
                           STEP_PHASES, Chain, OpeningStop, PrApproval, Standing,
                           claim_of, claims_read, claims_read_or_die, host_id,
                           label_entries, phase_label, phase_labels_in, redo_phase, redo_rule,
                           standing_ask, standing_begin, standing_claim, standing_claim_release,
                           standing_human_guard, standing_limit_stop, standing_of,
                           standing_open_or_die, standing_read, standing_read_or_raise,
                           standing_reenter, standing_resume,
                           standing_start, standing_stop, standing_sync_dropped,
                           standing_sync_finish, standing_sync_request, startable_standing)
from orch.status_file import StatusFile
from orch.tick_step import (TickRun, claim_now, failed_jobs_rerun, github_paused,
                            hit_conflict_sync_request, step_claim, step_claim_release, step_stop,
                            still_due, stop_contained, sync_unfinished)
from orch.triage_labels import TriageLabels
from orch.trust import Untrusted, authorship_check, issue_check, trust_read, writer_text
from orch.wakeup import Wakeup, stops_recorded

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext


# --- the noun -------------------------------------------------------------------

# The verbs, in the order the unknown-op refusal lists them.
OPS = "show|settings|active|rounds|budget|start|candidates|tick|watch|run|ask|answer|reenter|questions|reply|resume|sync|sync-finish|sync-dropped|sync-fail|merge|merge-candidates"

# The permission modes a headless session may run with, and the numeric
# settings' defaults. Each lives here alone, so show validates against one
# list.
AUTOPILOT_MODES = ("default", "acceptEdits", "plan", "dontAsk", "bypassPermissions")
AUTOPILOT_CAP_DEFAULT = 3
AUTOPILOT_ROUNDS_DEFAULT = 2
AUTOPILOT_BUDGET_DEFAULT = 3
AUTOPILOT_GITHUB_RESERVE_DEFAULT = 20
AUTOPILOT_MERGE_BATCH_DEFAULT = 20
# What the tick does about a failing base branch: nothing, or rerun its failed
# checks and file an issue when that does not help; fix has autopilot start on
# that issue at once.
BASE_BREAKAGE_OFF = "off"
BASE_BREAKAGE_FIX = "fix"
BASE_BREAKAGES = (BASE_BREAKAGE_OFF, "file", BASE_BREAKAGE_FIX)

# The autopilot setting names, in the order show prints them; settings prints
# the same list, so the two never disagree.
AUTOPILOT_SETTING_NAMES = ("permission-mode", "cap", "handle", "rounds", "budget", "model",
                           "effort", "auto-sync", "github-reserve", "base-breakage",
                           "merge-batch")


def setting_variable(name: str) -> str:
    """The env variable that sets the autopilot setting <name> in the
    autopilot container: ORCH_ and the name in upper case, each - as _."""
    return "ORCH_" + name.upper().replace("-", "_")


# The seconds watch waits between ticks unless --every names others.
AUTOPILOT_WATCH_EVERY_DEFAULT = 60
# The seconds between two checks for the look record in watch's pause between two
# ticks, each starting `tick --queue` where the record is there. No setting names
# others.
AUTOPILOT_WATCH_QUEUE_EVERY = 15

# The git config section every setting lives under, and the pattern that
# reads them all.
SETTING_PREFIX = "orchestrator.autopilot."
SETTING_PATTERN = r"^orchestrator\.autopilot\."
# The defaults of the settings that have one but the handle, as text.
SETTING_DEFAULTS = {
    "cap": str(AUTOPILOT_CAP_DEFAULT),
    "rounds": str(AUTOPILOT_ROUNDS_DEFAULT),
    "budget": str(AUTOPILOT_BUDGET_DEFAULT),
    "auto-sync": "true",
    "github-reserve": str(AUTOPILOT_GITHUB_RESERVE_DEFAULT),
    "base-breakage": "file",
    "merge-batch": str(AUTOPILOT_MERGE_BATCH_DEFAULT),
}
# The least and the most of each integer setting that has an upper bound.
SETTING_RANGES = {"github-reserve": (0, 99), "merge-batch": (1, 100)}

TICK_USAGE = "usage: orch.sh autopilot tick [--queue]"
WATCH_USAGE = "usage: orch.sh autopilot watch [--every <seconds>]"
MERGE_USAGE = "usage: orch.sh autopilot merge (<n>... | --all)"
MERGE_CANDIDATES_USAGE = "usage: orch.sh autopilot merge-candidates [<n>... | --all]"
CANDIDATES_USAGE = "usage: orch.sh autopilot candidates [<n>... | --all | --limit <k>]"


class Autopilot:
    """One run of the noun: the checkout at <root> the git adapter <git>
    runs in, the environment <env>, the repo pin <pin>, the gh adapter
    <gh_of> makes at the first GitHub call, the clock, the process starter,
    the sleep a tick's GitHub pause waits with, and <wakeup>, the factory of
    the signal-safe wait (orch.wakeup's Wakeup) the watch arms around its
    loop."""

    def __init__(self, root: str, git, env: Mapping[str, str], pin, gh_of,
                 clock: Callable[[], float], starter: Callable[..., object],
                 sleep: Callable[[float], None] = time.sleep,
                 wakeup: Callable[[], Wakeup] = Wakeup) -> None:
        self.root = root
        self.git = git
        self.env = env
        self.pin = pin
        self.gh_of = gh_of
        self.clock = clock
        self.starter = starter
        self.sleep = sleep
        self.wakeup = wakeup
        self._config: Dict[str, Dict[str, str]] = {}

    def lookup(self, name: str) -> Tuple[str, str]:
        """The key orchestrator.autopilot.<name> - local config, then global
        - and where it came from, local, global or unset: ("", "unset") when
        neither holds it. Never validates. Each scope is read once, global
        only once local lacks a key, and a scope git cannot read dies
        naming it."""
        key = SETTING_PREFIX + name
        for scope in ("local", "global"):
            if scope not in self._config:
                self._config[scope] = config_scope_read_or_die(self.git, scope, SETTING_PATTERN)
            if key in self._config[scope]:
                return self._config[scope][key], scope
        return "", "unset"

    def setting(self, name: str) -> Tuple[str, str]:
        """The effective, validated value of orchestrator.autopilot.<name>
        and its source (local, global, default or unset), bash
        autopilot_setting. The permission mode, the model and the effort
        stay unset when unset, the handle falls back to the repo's owner, the
        auto-sync to true, the base-breakage to file and the five integers to
        their defaults (two of them within SETTING_RANGES). Dies naming the key
        and the value when a value is out of range; the handle's owner is
        resolved only when the handle is needed."""
        value, source = self.lookup(name)
        key = SETTING_PREFIX + name
        if name in ("permission-mode", "model", "effort"):
            if source == "unset":
                return value, source
            if name != "permission-mode":
                # The agent module holds Claude Code's lists.
                autopilot_setting_check(name, value, key)
            elif value not in AUTOPILOT_MODES:
                die("%s is %s - not a permission mode (want %s)"
                    % (key, value, "|".join(AUTOPILOT_MODES)))
            return value, source
        if name == "handle":
            if source != "unset":
                return value, source
            repo = self.pin.resolve()
            if repo is None:
                die("%s (the handle defaults to the repo's owner; or git config %s <handle>)"
                    % (REPO_REMEDY, key))
            return owner_name(repo.name).split("/", 1)[0], "default"
        if source == "unset":
            value, source = SETTING_DEFAULTS[name], "default"
        if name == "auto-sync":
            if value not in ("true", "false"):
                die("%s is %s - it must be true or false (git config %s true|false)"
                    % (key, value, key))
        elif name == "base-breakage":
            if value not in BASE_BREAKAGES:
                die("%s is %s - it must be off, file or fix (git config %s %s)"
                    % (key, value, key, "|".join(BASE_BREAKAGES)))
        elif name in SETTING_RANGES:
            least, most = SETTING_RANGES[name]
            if not plain_number(value) or not least <= int(value) <= most:
                die("%s is %s - it must be an integer from %d to %d (git config %s <n>)"
                    % (key, value, least, most, key))
            value = canonical_number(value)
        else:
            if not is_positive_int(value):
                die("%s is %s - it must be a positive integer (git config %s <n>)"
                    % (key, value, key))
            value = canonical_number(value)
        return value, source


def watch_every(args: List[str]) -> int:
    """watch's arguments, bash's: none, or `--every <seconds>`, a positive
    whole number - the seconds between ticks."""
    every = str(AUTOPILOT_WATCH_EVERY_DEFAULT)
    if args:
        if args[0] != "--every" or len(args) != 2:
            die(WATCH_USAGE)
        every = args[1]
    if not is_positive_int(every):
        die("--every must be a positive whole number of seconds, got: " + every)
    return int(every)


def dispatch(ap: Autopilot, op: str, args: List[str]) -> int:
    """Runs the verb <op> on <args>, its exit code; refuses an unknown op
    and arguments the verb does not take."""
    if op in VERBS:
        count, tail, verb = VERBS[op]
        if len(args) != count:
            die("usage: orch.sh autopilot %s%s" % (op, tail))
        return verb(ap, *args)
    if op == "tick":
        if args not in ([], ["--queue"]):
            die(TICK_USAGE)
        return queue_tick_verb(ap) if args else tick_verb(ap)
    if op == "watch":
        return watch_verb(ap, watch_every(args))
    if op == "merge":
        return merge_verb(ap, merge_args(args, MERGE_USAGE))
    if op == "merge-candidates":
        return merge_candidates_verb(ap, merge_args(args or ["--all"], MERGE_CANDIDATES_USAGE))
    if op == "candidates":
        return candidates_verb(ap, *candidates_args(args))
    die("unknown autopilot op: %s (want %s)" % (op or "<none>", OPS))


def candidates_args(args: List[str]) -> Tuple[str, int, List[int]]:
    """candidates' arguments, bash's: issue numbers, `--all` or `--limit
    <k>`, never two forms - the mode (named, all or limit), the limit and
    the issues named."""
    mode, limit, issues = "", 0, []
    rest = list(args)
    while rest:
        arg = rest.pop(0)
        if arg == "--all":
            if mode:
                die(CANDIDATES_USAGE)
            mode = "all"
        elif arg == "--limit":
            if mode or not rest:
                die(CANDIDATES_USAGE)
            if not is_positive_int(rest[0]):
                die("--limit must be a positive whole number, got: " + rest[0])
            mode, limit = "limit", int(rest.pop(0))
        elif not plain_number(arg) or mode not in ("", "named"):
            die(CANDIDATES_USAGE)
        else:
            mode = "named"
            issues.append(int(arg))
    if not mode:
        die(CANDIDATES_USAGE)
    return mode, limit, issues


def settings_verb(ap: Autopilot) -> int:
    """`autopilot settings`: the setting names, one a line, in show order."""
    lines_print(AUTOPILOT_SETTING_NAMES)
    return 0


def show_verb(ap: Autopilot) -> int:
    """`autopilot show`: one line per setting, its key, value and source,
    "(none)" for a setting with no value. Dies on a value out of range,
    after the lines of the settings before it."""
    for name in AUTOPILOT_SETTING_NAMES:
        value, source = ap.setting(name)
        stdout_write("%s%s %s (%s)\n" % (SETTING_PREFIX, name, value or "(none)", source))
    return 0


def active_verb(ap: Autopilot) -> int:
    """`autopilot active`: 0 in an autopilot session, else 1, printing
    nothing."""
    return 0 if autopilot_active(ap.env) else 1


def plan_number(ap: Autopilot, gh, root: str, key: str) -> int:
    """The <key> line of the `## Autopilot` block of the newest plan comment
    of the issue the flow in the checkout at <root> records, read through
    the gh adapter <gh>, a plain integer, bash autopilot_plan_value. Dies
    when no issue is recorded, when the comments cannot be read, when the
    issue has no plan comment, and when its block holds no one valid <key>
    line."""
    issue = recorded_issue(root, ap.env)
    entries = timeline_read_or_die(gh, issue)
    index = timeline_handoff(entries, "01-plan")
    if index is None:
        handoff_comment_missing(issue, "01-plan")
    values = autopilot_block_values(timeline_body(entries, index), key)
    if len(values) != 1 or not is_positive_int(values[0]):
        die("issue #%s's plan comment has no valid %s %s line"
            % (issue, AUTOPILOT_HEADING, key))
    return int(values[0])


def plan_value(ap: Autopilot, key: str) -> int:
    """`autopilot rounds` and `autopilot budget`: this checkout's flow's
    plan_number for <key>, printed."""
    stdout_write("%d\n" % plan_number(ap, ap.gh_of(), ap.root, key))
    return 0


def start_verb(ap: Autopilot, issue: str, plan_file: str) -> int:
    """`autopilot start <issue> <plan-file>`: the Standing module's start,
    the ready label the repo's own, the plan checked against this
    checkout's flow state."""
    ready = TriageLabels(lambda: ap.root).label("ready-for-agent")
    standing_start(ap.gh_of(), issue, plan_file, ready, flow_state_file(ap.root), ap.env)
    return 0


def verdict(gh, triage, n: int, row: Optional[CandidateRow] = None) -> str:
    """The quick autopilot's verdict on issue #n, bash autopilot_verdict:
    `eligible <none|move|override>` or `skip <reason>`, the first exclusion
    in the fixed order (closed, missing, untrusted, phase, wontfix,
    needs-info, ticket, untriaged-finding). A listed <row> carries every
    field the verdict reads, so it reads nothing. With no row the issue is
    read on its own - its state and labels, then its authorship, then its
    parent, each only once the exclusions before it let the issue through -
    and only it can be `missing`, on gh's not-found reason. <triage> names
    the repo's triage labels. Writes nothing; dies on any other failed
    read."""
    if row is not None:
        return verdict_from(triage, row.state, row.labels,
                            lambda: authorship_check(row.authorship), lambda: row.parent)
    try:
        state, labels = gh.issue_state_labels(n)
    except GhFailed as failed:
        if gh_issue_not_found(failed.stderr):
            return "skip missing"
        die("could not read issue #%d: %s" % (n, gh_reason(failed.stderr)))
    return verdict_from(triage, state, labels, lambda: trust_read(gh, n),
                        lambda: gh_or_die("read issue #%d's parent" % n, gh.issue_parent, n))


def verdict_from(triage, state: str, labels: List[str],
                 untrusted_of: Callable[[], Optional[Untrusted]],
                 parent_of: Callable[[], Optional[int]]) -> str:
    """The verdict on an issue in <state> carrying <labels> - `eligible
    <none|move|override>` or `skip <reason>` - its exclusions checked in the
    fixed order after `missing`. <untrusted_of> answers who made it
    untrusted, or None, and <parent_of> its parent's number, or None; each is
    called only once the exclusions before it let the issue through."""
    if state != "OPEN":
        return "skip closed"
    untrusted = untrusted_of()
    if untrusted is not None:
        return "skip untrusted " + untrusted.writer
    phases = phase_labels_in(labels)
    if phases:
        return "skip phase " + phases[0]
    for role in ("wontfix", "needs-info"):
        if label_listed(labels, triage.label(role)):
            return "skip " + role
    parent = parent_of()
    if parent:
        return "skip ticket #%d" % parent
    # A filed finding finding triage has not yet triaged: the issue triage gate.
    if finding_untriaged(labels, triage):
        return "skip untriaged-finding"
    if label_listed(labels, triage.label("ready-for-agent")):
        return "eligible none"
    if label_listed(labels, triage.label("ready-for-human")):
        return "eligible override"
    return "eligible move"


def waits_ending(gh, n: int, row: Optional[CandidateRow]) -> str:
    """What ends eligible issue #n's line: ` waits ` and its open blockers,
    joined with commas, or "" with none open. They are read from its listed
    <row>, or with no row in a read of their own, which dies when it fails."""
    if row is not None:
        waits = open_references(row.blockers)
    else:
        waits = open_references(gh_or_die("read the blockers of issue #%d" % n,
                                          gh.issue_blockers, n))
    return " waits " + waits if waits else ""


def candidates_verb(ap: Autopilot, mode: str, limit: int, issues: List[int]) -> int:
    """`autopilot candidates`: one line per issue, `<n> <verdict>` - the
    issues named, in the order named, each read on its own; or with --all
    and --limit <k> every open issue, oldest first, from one listing whose
    rows carry every field each line reads, so no issue is read on its
    own, --limit keeping the first k eligible lines. An eligible issue's line
    ends in ` waits ` and its open blockers, where it has any. Every read
    comes before the first line is printed, so a failed read leaves no
    partial list. It writes nothing."""
    gh = ap.gh_of()
    triage = TriageLabels(lambda: ap.root)
    rows: Mapping[int, CandidateRow] = {}
    if mode != "named":
        listed = gh_or_die("list the open issues", gh.issues_open_candidate_rows)
        issues = [row.number for row in listed]
        rows = {row.number: row for row in listed}
    report, eligible = [], 0
    for n in issues:
        if mode == "limit" and eligible >= limit:
            break
        row = rows.get(n)
        answer = verdict(gh, triage, n, row)
        ending = ""
        if answer.startswith("eligible"):
            eligible += 1
            ending = waits_ending(gh, n, row)
        report.append("%d %s%s" % (n, answer, ending))
    lines_print(report)
    return 0


# --- the merge approval verbs ---------------------------------------------------


def merge_args(args: List[str], usage: str) -> Optional[List[int]]:
    """The issue and PR numbers <args> names, or None for `--all`; dies with
    <usage> on any other arguments."""
    if args == ["--all"]:
        return None
    if not args or not all(is_positive_int(arg) for arg in args):
        die(usage)
    return [int(arg) for arg in args]


def open_prs_or_die(gh) -> OpenPrs:
    """The repo's open PRs, read in one listing; dies when it fails."""
    return OpenPrs(gh_or_die("list the open PRs", gh.prs_open_mergeability))


def done_issues_with_prs(gh, prs: OpenPrs) -> List[int]:
    """Every open orch:done issue one of the open PRs <prs> belongs to,
    oldest first; dies when the listing fails."""
    label = phase_label("done")
    rows = gh_or_die("list the issues labelled " + label, gh.issues_labelled_rows, label)
    return [row.number for row in rows if prs.of_issue(row.number)]


def numbers_asked(gh, prs: OpenPrs, named: Optional[List[int]]) -> List[int]:
    """The issue and PR numbers a merge approval verb goes through: <named>,
    or for None, its `--all`, done_issues_with_prs's."""
    return done_issues_with_prs(gh, prs) if named is None else named


def merge_verb(ap: Autopilot, named: Optional[List[int]]) -> int:
    """`autopilot merge`: approves for merging the PR each of <named>, an
    issue's or a PR's, names, or with None every eligible PR of an orch:done
    issue without needs-human. Makes the orch:merge label exist first, dying
    with nothing approved when it cannot. One line per PR; exit 1 when any
    was refused or failed, the others approved all the same."""
    gh = ap.gh_of()
    labels_ensure(gh, [MERGE_LABEL_ENTRY], "nothing was approved")
    prs = open_prs_or_die(gh)
    every = named is None
    numbers = numbers_asked(gh, prs, named)
    if not numbers:
        stdout_write("nothing to approve: no open %s issue has an open PR\n"
                     % phase_label("done"))
    approver = Approver(gh)
    status = 0
    for number in numbers:
        outcome = approver.approve(prs, number, every)
        stdout_write(outcome.line + "\n")
        if outcome.failed:
            status = 1
    return status


def merge_candidates_verb(ap: Autopilot, named: Optional[List[int]]) -> int:
    """`autopilot merge-candidates`: Approver.candidate_row's row for each of
    <named>, or with None for every orch:done issue with an open PR. Every
    read comes before the first line is printed, so a failed read leaves no
    partial list. It writes nothing."""
    gh = ap.gh_of()
    prs = open_prs_or_die(gh)
    every = named is None
    numbers = numbers_asked(gh, prs, named)
    approver = Approver(gh)
    lines_print([gh_or_die("check #%d" % number, approver.candidate_row, prs, number, every)
                 for number in numbers])
    return 0


# --- the question, reply and re-entry verbs --------------------------------------


def phase_arg(phase: str, code: int = 1) -> None:
    """Dies, exit <code>, unless <phase> is a phase a question can be asked
    in - one flow phase, never done - bash autopilot_phase_arg."""
    if phase not in PHASES:
        die("not a flow phase: %s (want %s)" % (phase, "|".join(PHASES)), code)
    if phase == "done":
        die("a done flow asks no question", code)


def file_text_or_die(what: str, path: str) -> str:
    """The <what> file's text (file_or_die) with its NUL bytes dropped -
    bash autopilot_file_text."""
    return file_or_die(what, path).replace("\0", "")


def flow_issue(ap: Autopilot, code: int = 1) -> str:
    """The Autopilot's adapter to recorded_issue: the flow's recorded issue
    in the checkout at its root, read in one state read; dies, exit <code>,
    as recorded_issue does."""
    return recorded_issue(ap.root, ap.env, code)


def handle_of(ap: Autopilot) -> str:
    """The handle a question @mentions: the handle setting's value."""
    return ap.setting("handle")[0]


def ask_verb(ap: Autopilot, phase: str, path: str) -> int:
    """`autopilot ask <phase> <file>`: <file> posted as <phase>'s question
    comment on the flow's issue, the handle @mentioned, needs-human added,
    the claim released."""
    phase_arg(phase)
    text = file_text_or_die("question", path)
    issue = flow_issue(ap)
    handle = handle_of(ap)
    standing_ask(Chain(ap.gh_of(), issue), phase, text, handle)
    return 0


def reenter_verb(ap: Autopilot, phase: str, path: str) -> int:
    """`autopilot reenter <phase> <file>`: the automatic re-entry of a
    review loop whose stop asks nothing - <file> posted as a re-entry
    comment, the claim released; the third in a row asks instead. Only the
    review phase re-enters, refused before any write."""
    if phase != "review":
        die("only the review phase re-enters automatically, got: " + phase)
    text = file_text_or_die("re-entry", path)
    issue = flow_issue(ap)
    standing_reenter(Chain(ap.gh_of(), issue), phase, text, lambda: handle_of(ap))
    return 0


def answer_verb(ap: Autopilot, phase: str, path: str) -> int:
    """`autopilot answer <phase> <file>`: <phase>'s newest question comment,
    marker stripped, and each reply after it behind a `---` line, written to
    <file>. Exits 1, writing nothing, when no reply follows the question or
    the phase was re-entered automatically since - the caller re-asks, or
    carries on - and 2 on any other failure, so a failed read is never taken
    for no reply."""
    phase_arg(phase, 2)
    issue = flow_issue(ap, 2)
    gh = ap.gh_of()
    if not gh.pin():
        die(REPO_REMEDY, 2)
    entries = timeline_read_or_die(gh, issue, code=2)
    if timeline_reentered(entries, phase):
        die("issue #%s was re-entered automatically in %s - no reply to read" % (issue, phase))
    question = timeline_question(entries, phase)
    if question is None:
        die("issue #%s has no %s question comment" % (issue, phase), 2)
    if not timeline_replied(entries, phase):
        die("no reply to the %s question on issue #%s yet" % (phase, issue))
    text = (timeline_body(entries, question) + (timeline_answers(entries, phase) or "")).rstrip(
        "\n")
    if not file_write_atomic(path, text + "\n"):
        die("could not write " + path, 2)
    return 0


def resume_verb(ap: Autopilot, issue: str) -> int:
    """`autopilot resume <issue>`: needs-human removed from an open issue
    carrying it, and nothing else."""
    if not is_positive_int(issue):
        die("not an issue number: " + issue)
    gh = ap.gh_of()
    standing_human_guard(gh, issue)
    reason = standing_resume(gh, issue)
    if reason:
        gh_die("remove %s from issue #%s" % (STANDING_HUMAN_LABEL, issue), reason)
    return 0


def reply_verb(ap: Autopilot, issue: str, path: str) -> int:
    """`autopilot reply <issue> <file>`: <file> posted as a comment on the
    issue, then needs-human removed - refused unless the label is still on
    and no reply follows the issue's newest question comment."""
    if not is_positive_int(issue):
        die("not an issue number: " + issue)
    reply = comment_file_or_die("reply", path)
    gh = ap.gh_of()
    standing_human_guard(gh, issue)
    entries = timeline_read_or_die(gh, issue)
    if timeline_question(entries) is None:
        die("issue #%s has no question comment to reply to" % issue)
    if timeline_replied(entries):
        die("a reply already follows the newest question on issue #%s" % issue)
    gh_or_die("post the reply on issue #" + issue, gh.issue_comment, int(issue), body=reply)
    reason = standing_resume(gh, issue)
    if reason:
        die("the reply comment landed on issue #%s, but %s could not be removed: %s"
            % (issue, STANDING_HUMAN_LABEL, reason))
    return 0


def sync_verb(ap: Autopilot, issue: str) -> int:
    """`autopilot sync <issue>`: a Sync request filed on an open orch:done
    issue, through the Standing sync request transition - refused, with an
    `orch: ` message, for an issue that is closed, not at orch:done or
    already carrying orch:sync. It reads the issue's labels alone, and no
    side checkout."""
    if not is_positive_int(issue):
        die("not an issue number: " + issue)
    gh = ap.gh_of()
    standing = standing_open_or_die(gh, issue)
    if not standing.is_done():
        die("issue #%s is not at %s - a sync request needs a done flow"
            % (issue, phase_label("done")))
    if standing.sync:
        die("issue #%s already carries %s" % (issue, STANDING_SYNC_LABEL))
    reason = standing_sync_request(gh, issue)
    if reason:
        gh_die("add %s to issue #%s" % (STANDING_SYNC_LABEL, issue), reason)
    return 0


# The three ends of a sync session, each a Standing transition the orch-sync
# skill's autopilot branch calls, on the issue flow state records. The two that
# follow a push first move the PR's merge approval to the tip it pushed: once
# the claim is released, a tick takes any other head for someone else's push.


def session_extends(ap: Autopilot, gh, issue: str) -> PrApproval:
    """Moves the approval record of the PR of issue #<issue> to the tip its
    sync session pushed: whether the PR is approved. What does not land is
    warned of, never ending the verb: the approval is then withdrawn."""
    extension = Approver(gh).extend_synced(int(issue), ap.git)
    if extension.undone:
        warn("the PR of issue #%s: %s - an approval it has will be withdrawn"
             % (issue, extension.undone))
    return extension.approval


def sync_finish_verb(ap: Autopilot) -> int:
    """`autopilot sync-finish`: the approval record moved to the tip pushed,
    orch:sync removed, the claim released."""
    issue = flow_issue(ap)
    gh = ap.gh_of()
    session_extends(ap, gh, issue)
    standing_sync_finish(Chain(gh, issue))
    return 0


def sync_dropped_verb(ap: Autopilot, path: str) -> int:
    """`autopilot sync-dropped <file>`: the approval record moved to the tip
    pushed, then the dropped-intent stop, <file> listing the intents the
    sync's resolvers dropped. Whether the PR is approved and the auto-sync
    setting pick the comment's what-happens-next wording; the sync is pushed,
    so a bad value, or a config scope git cannot read, never kills the stop:
    its refusal is the warning, and the stop takes false."""
    text = file_text_or_die("dropped-intents", path)
    issue = flow_issue(ap)
    try:
        auto_sync = ap.setting("auto-sync")[0] == "true"
    except SystemExit:
        auto_sync = False
    gh = ap.gh_of()
    approval = session_extends(ap, gh, issue)
    standing_sync_dropped(Chain(gh, issue), text, auto_sync, approval)
    return 0


def sync_fail_verb(ap: Autopilot, reason: str) -> int:
    """`autopilot sync-fail <reason>`: the failure stop of the sync,
    orch:sync kept."""
    if not reason:
        die("a sync failure needs a reason")
    standing_stop(Chain(ap.gh_of(), flow_issue(ap)), "failure", STANDING_SYNC_PHASE, reason)
    return 0


def questions_verb(ap: Autopilot) -> int:
    """`autopilot questions`: one tab-separated line per open needs-human
    issue carrying a phase label other than orch:done, or sitting at
    orch:done stopped by a sync (phase sync), by the merge queue (phase
    merge), over its PR's CI (phase ci), or, a base breakage's, over
    its green base (phase base) - the issue, its kind (question, replied or stop), the phase, and
    the URL of the comment the kind is about, as orch.needs_human tells them.
    One line saying so when nothing is listed; every read comes first, so a
    failed one dies printing nothing."""
    gh = ap.gh_of()
    rows = gh_or_die("list the %s issues" % STANDING_HUMAN_LABEL, gh.issues_labelled_rows,
                     STANDING_HUMAN_LABEL)
    lines = []
    for row in sorted(rows, key=lambda row: row.number):
        standing = standing_of(row.state, row.labels)
        if not may_need_human(standing):
            continue
        pending = pending_of(standing, timeline_read_or_die(gh, str(row.number)))
        if pending is not None:
            lines.append((row.number, pending.kind, pending.phase, pending.url))
    if not lines:
        stdout_write("nothing pending: no open %s issue of an autopilot flow\n"
                     % STANDING_HUMAN_LABEL)
    lines_print(["%d\t%s\t%s\t%s" % line for line in lines])
    return 0


# --- the gate and watch --------------------------------------------------------------


def gate(ap: Autopilot) -> None:
    """The host and settings gate tick and watch start with, bash
    autopilot_gate: dies on any detected host other than Claude Code, or no
    claude on PATH, then with no permission mode set, naming the key, then
    on a model or effort outside its list, then, a check bash did not make, on
    a rounds or budget that is not a positive integer - before any issue is
    claimed."""
    host = host_detect(ap.env)
    if (host and host != CLAUDE) or shutil.which("claude", path=ap.env.get("PATH")) is None:
        die("autopilot is Claude Code only (no headless-session fallback on this host;"
            " see docs/host-capabilities.md)")
    mode_require(ap)
    for name in ("model", "effort", "rounds", "budget"):
        ap.setting(name)


def orch_sh() -> str:
    """The orch.sh beside the package's plugin root, which the watcher's
    and the session wrapper's children run - bash AUTOPILOT_SELF."""
    return os.path.join(default_plugin_root(), "scripts", "orch.sh")


class Watch:
    """One watch: the run it serves, the armed wakeup it waits through, the
    path of the look record it checks for between two ticks, and the tick it
    holds, a full one or the queue's alone, None between them."""

    def __init__(self, ap: Autopilot, wakeup: Wakeup, look_record: str) -> None:
        self.ap = ap
        self.wakeup = wakeup
        self.look_record = look_record
        self.tick = None

    def until_stopped(self, every: int) -> None:
        """Ticks, warning of a failed tick, then pauses for <every> seconds,
        until a wait reads a stop: a stop read in a tick's wait leaves that
        tick held for stop_tick."""
        while True:
            stops, status = self.tick_status()
            if stops:
                return
            if status != 0:
                warn("autopilot watch: the tick failed (exit %d); trying again in %ds"
                     % (status, every))
            if self.stopped_in_pause(every):
                return

    def stopped_in_pause(self, every: int) -> bool:
        """The pause between two ticks, <every> seconds from now: whether a
        wait in it read a stop. In it a look is due every
        AUTOPILOT_WATCH_QUEUE_EVERY seconds, which starts `tick --queue` only
        while there is something to look at (stopped_in_look), and its run
        counts into the pause. One that runs past the next look, or past the
        pause's end, is waited for, and what is due then follows at once."""
        pause_start = self.wakeup.now()
        tick_due = pause_start + every
        queue_due = pause_start + AUTOPILOT_WATCH_QUEUE_EVERY
        while queue_due < tick_due:
            if self.stopped_before(queue_due):
                return True
            looked_at = self.wakeup.now()
            if self.stopped_in_look():
                return True
            queue_due = max(looked_at + AUTOPILOT_WATCH_QUEUE_EVERY, self.wakeup.now())
        return self.stopped_before(tick_due)

    def stopped_in_look(self) -> bool:
        """One look at the merge queue: runs `tick --queue`, one that fails
        warned of, where the look record is there, and starts nothing where it
        is not. Whether the wait for it read a stop. Only a regular file is a
        record: anything else at its path, or a path that cannot be checked,
        counts as none, silently, since it costs only looks and a tick warns
        of a record it cannot write."""
        if not os.path.isfile(self.look_record):
            return False
        stops, status = self.tick_status("--queue")
        if status != 0:
            warn("autopilot watch: the look at the merge queue failed (exit %d); the next"
                 " tick sees to it" % status)
        return bool(stops)

    def stopped_before(self, due: float) -> bool:
        """Sleeps through the wakeup until its clock reads <due>, not at all
        when it is past: whether a stop was read."""
        return bool(self.wakeup.sleep(max(0, due - self.wakeup.now())))

    def tick_status(self, *args: str) -> Tuple[FrozenSet[signal.Signals], int]:
        """Starts one tick, a fresh `orch.sh autopilot tick <args>` with stdin
        from /dev/null and stdout dropped, held as the tick the watch waits
        on, and waits for it through the wakeup: the stop signals the wait
        read, and the status. When the wait read a stop, the tick is still
        held and the status is 0; otherwise the status is the tick's exit
        status as started reports it."""
        tick, status = child_start(self.ap, [orch_sh(), "autopilot", "tick", *args],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        if tick is None:
            return frozenset(), status
        self.tick = tick
        stops, returncode = self.wakeup.wait(tick)
        if stops:
            return stops, 0
        self.tick = None
        return stops, exit_status(returncode)

    def stop_tick(self) -> None:
        """The watch's INT/TERM step for the tick it holds, bash
        autopilot_watch_stop_child: sends it TERM and waits for it to exit.
        A refused TERM dies naming the tick's pid and the error, without the
        wait, since the tick may still run. A tick already gone needs no
        catch: Popen.terminate polls first and ignores a gone child itself
        (bpo-40550, Python 3.9)."""
        if self.tick is None:
            return
        try:
            self.tick.terminate()
        except OSError as error:
            die("autopilot watch: cannot TERM the tick %d: %s" % (self.tick.pid, error.strerror))
        self.tick.wait()


def watch_verb(ap: Autopilot, every: int) -> int:
    """Repeats tick every <every> seconds until interrupted, bash
    autopilot_watch, after the gate, with a check for the look record
    (orch/queue_look.py) every 15 seconds between two ticks, which starts
    `tick --queue` where the record is there and which bash had not. Holds
    the clone's watch pidfile by the watch lock for its whole loop
    (liveness.watch_begin): refuses while another watch of this clone holds
    it or is alive, replaces a pidfile whose process is gone, reports a
    failed tick on stderr and carries on. It then arms the wakeup and
    installs do-nothing INT and TERM handlers, so a stop is read from the
    waits for each tick, `tick --queue` among them, and the sleeps between
    them, which a signal that has already arrived still cuts short, and
    nothing raises between starting a tick and holding it. Under them,
    before the first tick, it reads the main checkout, once for the whole
    watch, and dies where the checkouts cannot be read, unless a stop came
    by then. On INT or TERM it releases its pidfile, TERMs the tick it holds
    and waits for it, or ends its sleep or that failed read, and exits 0; a
    second signal changes nothing. A refused TERM dies with exit 1, naming
    the tick's pid and the error, without the wait. On every exit it
    restores the previous handlers, then leaves the wakeup, then releases
    its pidfile: on any other exit, and when the wakeup cannot be armed,
    whose error passes on. Releasing removes only the pidfile this watch
    holds, and a second release does nothing. Each tick is a fresh orch.sh
    process, so a tick that dies takes nothing else with it."""
    gate(ap)
    pidfile_hold = liveness.watch_begin(liveness.watch_pidfile(ap.git), ap.env)
    if pidfile_hold is None:
        return 1
    try:
        with ap.wakeup() as wakeup, stops_recorded():
            main = ap.git.main_checkout()
            if main is None:
                # A Ctrl-C reaches the read's git process too and fails the
                # read, so a recorded stop is that failure's cause.
                if wakeup.sleep(0):
                    return 0
                checkouts_unreadable()
            watch = Watch(ap, wakeup, look_record_path(main))
            watch.until_stopped(every)
            liveness.watch_end(pidfile_hold)
            watch.stop_tick()
            return 0
    finally:
        liveness.watch_end(pidfile_hold)


# --- the pause files read -------------------------------------------------------


def github_pause_wait(tick_run: TickRun, wait: float = 0) -> None:
    """Sleeps until a GitHub pause that holds under the run's main checkout
    has passed, else <wait> seconds; ORCH_GH_LIMIT_WAIT, the guard's test
    knob, replaces the wait either way. A pause file that exists but cannot
    be read dies `could not read <path>` (LimitPause.held)."""
    ap = tick_run.ap
    shown = github_pause(tick_run.main).held(ap.clock())
    if shown is not None:
        # held shows only a reset that reads, so the 0 is never used.
        wait = (iso_epoch(shown) or 0) - ap.clock()
    knob = ap.env.get("ORCH_GH_LIMIT_WAIT", "")
    try:
        wait = float(knob) if knob else wait
    except ValueError:
        pass
    ap.sleep(max(0.0, wait))


# --- tick -----------------------------------------------------------------------


def tick_run_of(ap: Autopilot, main: str) -> TickRun:
    """The TickRun of a tick or a run on the main checkout <main> its verb
    resolved: the gh adapter every ap.gh_of() call answers, its limit
    record answered <main> from then on, so a GitHub limit met anywhere in
    the run starts no git process. Making the adapter makes no GitHub
    call."""
    gh = ap.gh_of()
    gh.limits.main_checkout = lambda: main
    return TickRun(ap, main, gh)


def side_run_of(tick_run: TickRun) -> SideCheckoutRun:
    """A side-checkout run for one sweep or one add of the tick <tick_run>,
    on a carrier of its own over the tick's gh adapter and the run's git
    adapter and repo pin: its default-branch answer shared within that sweep
    or add, and read afresh by the next."""
    ap = tick_run.ap
    return SideCheckoutRun.of(tick_run.gh, ap.git, ap.env, ap.root, ap.clock, pin=ap.pin)


def pause_until(tick_run: TickRun, pause: LimitPause) -> bool:
    """bash autopilot_pause_until: whether the Limit pause <pause> holds
    pickup at the run's clock. While it holds, one line in the pause's
    wording names its reset, on the pause's stream. A passed pause's file
    is removed; one that exists but cannot be read dies `could not read
    <path>` (LimitPause.held)."""
    shown = pause.held(tick_run.ap.clock())
    if shown is None:
        return False
    if pause.stderr:
        warn("%s %s" % (pause.wording, shown))
    else:
        stdout_write("%s %s\n" % (pause.wording, shown))
    return True


def github_early(tick_run: TickRun, reserve: int) -> None:
    """The early GitHub pause, bash autopilot_github_early: reads the pools
    and, for the core and graphql Pool records with less than <reserve> (the
    github-reserve setting) percent of their limit left, records each one's
    reset, capped at an hour from now, in the pool's early file under the
    run's main checkout (kept if later). A reserve of 0 reads nothing; a failed or empty read
    pauses nothing."""
    if reserve <= 0:
        return
    pools = pools_read(tick_run.gh)
    now = tick_run.ap.clock()
    for pool in pools:
        if pool.name not in POOL_NAMES:
            continue
        if pool.limit <= 0 or pool.remaining * 100 >= reserve * pool.limit or pool.reset <= now:
            continue
        if not early_pause(tick_run.main, pool.name).put(pool.reset, now):
            warn("could not write the early GitHub pause under " + tick_run.main)


def labels_ensure(gh, entries: List[Tuple[str, str, str]], outcome: str) -> None:
    """The label check, bash autopilot_labels_ensure: the labels <entries>,
    each (name, colour, description), made to exist with their colour and
    description. Reads the repo's labels once and upserts only the ones
    missing or drifted in colour or description - names and colours compared
    in any A-Z casing, descriptions exactly - so with nothing drifted it
    writes nothing. A failed read or upsert dies, its message ending in
    <outcome>, the caller's words for what that stops. A tick runs it
    through labels_check_once, and `autopilot merge` runs it first."""
    try:
        have = gh.labels_detail(LABEL_READ_LIMIT)
    except GhFailed as failed:
        die("could not read the repo's labels: %s - %s" % (gh_reason(failed.stderr), outcome))
    for name, colour, description in entries:
        if not label_drifted(have, name, colour, description):
            continue
        try:
            gh.label_upsert(name, colour, description)
        except GhFailed as failed:
            die("could not upsert the label %s: %s - %s"
                % (name, gh_reason(failed.stderr), outcome))


def labels_check_once(gh) -> Callable[[], None]:
    """The tick's once-per-tick label check over <gh>, run with its hourly
    housekeeping and just before its first label write: its first call runs
    labels_ensure on the standing labels, the merge approval's and the base
    breakage's, every later call does nothing. A check that died ended the tick, so there is
    no failed check to remember."""
    checked = False

    def check() -> None:
        nonlocal checked
        if checked:
            return
        labels_ensure(gh, label_entries() + [MERGE_LABEL_ENTRY, BROKEN_LABEL_ENTRY],
                      "the tick stops")
        checked = True

    return check


def stop_opened(tick_run: TickRun, issue: str) -> bool:
    """Whether issue #<issue>'s stop record holds the opening stop of a stop
    still to finish."""
    record = liveness.stop_path(tick_run.main, issue)
    return Chain(tick_run.gh, issue, state_file=record).recorded_stop() is not None


def backstop_line(log: str) -> str:
    """The last line of the session log <log> a wrapper's stop chain wrote
    when it gave up; "" when it holds none or cannot be read."""
    text = read_raw(log) or ""
    lines = [line for line in text.split("\n") if line.startswith(AUTOPILOT_BACKSTOP_PREFIX)]
    return lines[-1] if lines else ""


def dead_session(claim: ClaimRow, log: str, backstop: str) -> Optional[history.HistoryLine]:
    """The history line of the session whose wrapper died holding <claim>,
    <log> the claim's own session log (liveness.claim_log), "" when it has
    none, and <backstop> that log's backstop line: failed, from the start the
    log's name gives to its last change, with no title, as the tick has none.
    None when the claim's run started no session: the claim has no log, or
    the backstop line says that no session ran."""
    started_at = liveness.log_start(log)
    if started_at is None:
        return None
    if "; " + NO_SESSION_RAN in backstop:
        return None
    try:
        ended = int(os.stat(log).st_mtime)
    except OSError as error:
        warn("could not read the last change of %s: %s - its session gets no line in the history"
             " file" % (log, error.strerror))
        return None
    return history.HistoryLine(int(claim.issue), None, claim.phase, started_at, ended,
                               history.FAILED)


def cleanup_stale(tick_run: TickRun, claims, labels_check: Callable[[], None],
                  queue_status: QueueStatus) -> Set[str]:
    """Stale claims released, bash autopilot_cleanup_stale: every claim of
    <claims> - as read when the tick began - held by this clone (its claim identity,
    standing.host_id) whose process is gone (liveness's to name) is a
    failure stop, naming the claim's own session log (liveness.claim_log),
    never one stamped before the claim's start, where that start reads as a
    time, and quoting its backstop line when it has one, and both of the
    issue's records go with the claim. The tick's
    <labels_check> runs just before each stop, ahead of its stop record, so
    a check that dies ends the tick with the claim held, the issue not
    stopped and no stop record left. A stop that cannot land is contained:
    the claim, the records and the issue's stop record stay held for a later
    tick, whose stop resumes that record - pickup's stop's included - from
    the first write that did not land, as the record's opening stop, so a
    record pickup opened is finished as pickup's stop and not as this
    failure (stop_contained). The claim of a merge queue step, of a recovery
    sync, of a `ci` stop or of a `base` stop is only released, with no stop,
    unless its stop record holds an opening stop to finish: a setting aside, a
    `ci` or `base` stop or a recovery sync's `sync` stop. A GitHub pause holding after a stop that failed
    ends the cleanup early; a GitHub pause file that exists but cannot be read
    dies `could not read <path>` there (github_paused), ending the tick with the claim held. Other claim identities' claims - another clone's or another
    machine's - are never touched. The dead session's line (dead_session)
    is added to the history file before its stop, one that cannot be written
    warned about and changing nothing else; a later tick's cleanup finds
    the line and adds no second. stop_contained tells <queue_status> of each stop
    made. The issues whose claims it released, by number as <claims> gives them:
    every other issue <claims> lists stays held."""
    ap, main = tick_run.ap, tick_run.main
    me = host_id(ap.env, main)
    released: Set[str] = set()
    for claim in claims:
        if claim.host != me:
            continue
        alive, gone_pid = liveness.issue_alive(main, claim.issue, ap.env)
        if alive:
            continue
        if claim.phase in STEP_PHASES and not stop_opened(tick_run, claim.issue):
            if step_claim_release(tick_run, claim.issue, claim.phase):
                released.add(claim.issue)
            continue
        unknown = " - no exit code is known"
        detail = ("the session's process (pid %s) is gone and the claim was never released%s"
                  % (gone_pid or "unknown", unknown))
        log = liveness.claim_log(main, claim.issue, claim.phase, claim.started)
        backstop = backstop_line(log) if log else ""
        if backstop:
            detail = '%s - the session log says: "%s"' % (
                detail[:-len(unknown)], backstop[len("autopilot run: "):])
        detail += "; log: " + code_span(log) if log else "; no session log"
        tail = ("the next tick tries again; if the issue is gone for good, delete the claim ref"
                " by hand: git push origin :" + claim_ref(int(claim.issue)))
        labels_check()
        dead = dead_session(claim, log, backstop)
        if dead is not None:
            unrecorded = history.history_add(main, dead, ap.sleep)
            if unrecorded:
                warn(unrecorded_text(main, dead, unrecorded))
        if stop_contained(tick_run, claim.issue, tail,
                          OpeningStop("failure", claim.phase, detail), queue_status):
            liveness.issue_forget(main, claim.issue)
            released.add(claim.issue)
        elif github_paused(tick_run):
            break
    return released


def done_read(gh) -> Optional[List[StateRow]]:
    """The tick's one read of the open orch:done issues, bash
    autopilot_done_read: the listed rows. A failed listing warns once and
    gives None; it does not stop the tick."""
    label = phase_label("done")
    try:
        return gh.issues_labelled_rows(label)
    except GhFailed as failed:
        warn("could not list the issues labelled %s: %s - no merged-PR close or sync detection"
             " this tick" % (label, gh_reason(failed.stderr)))
        return None


def done_table(rows: List[StateRow]) -> List[Tuple[str, Standing]]:
    """The done table from done_read's <rows>, with no per-issue read -
    `(<issue>, <standing>)` for each issue whose row reads OPEN and still at
    orch:done, oldest first, <standing> the Standing its row gives."""
    table = []
    for row in rows:
        standing = standing_of(row.state, row.labels)
        if standing.state != "OPEN" or not standing.is_done():
            continue
        table.append((str(row.number), standing))
    return table


def needs_human_read(tick_run: TickRun, status: StatusFile) -> None:
    """The one listing of the needs-human issues, and the comments of those
    that <status> asks for: the only GitHub reads the tick makes for its
    status file alone, none of them while a GitHub or an early pause holds,
    one that such a read recorded included. A failed one is warned about and
    stops nothing."""
    gh = tick_run.gh
    held, err, code = capture(lambda: github_or_early_held(tick_run.ap, tick_run.main))
    if code:
        warn("the status file keeps its last needs-human issues: " + err_line(err))
        return
    if held:
        return

    def entries_of(issue: int) -> Optional[List[Entry]]:
        if github_paused(tick_run):
            return None
        try:
            return timeline_read_or_raise(gh, str(issue))
        except GhFailed as failed:
            warn("could not read the comments of issue #%d for the status file: %s - it keeps"
                 " what it last had" % (issue, gh_reason(failed.stderr)))
            return None

    try:
        rows = gh.issues_labelled_rows(STANDING_HUMAN_LABEL)
    except GhFailed as failed:
        warn("could not list the issues labelled %s for the status file: %s - it keeps the last"
             " ones" % (STANDING_HUMAN_LABEL, gh_reason(failed.stderr)))
        return
    status.needs_human_listed(rows, entries_of)


def close_missed(tick_run: TickRun,
                 table: List[Tuple[str, Standing]]) -> List[Tuple[str, Standing]]:
    """The merged-PR backstop (#2478), run every tick whatever the
    auto-sync setting, from the done <table>: orch.merged_close's
    close_missed_issues called in-process on its issues not carrying orch:running, oldest
    first - orch:sync and needs-human do not stop it - and not at all when
    there are none. The table less every issue it closed. A failed close
    keeps just that issue, and a failed read - or a death in the close -
    the whole table, after its warning: the tick never stops on it."""
    issues = [issue for issue, standing in table if not standing.running]
    closed: Set[str] = set()
    if issues:
        def close() -> None:
            closed.update(close_missed_issues(issues, gh=tick_run.gh, git=tick_run.ap.git,
                                              env=tick_run.ap.env, now=tick_run.ap.clock))
        subshell(close)
    return [(issue, standing) for issue, standing in table if issue not in closed]


class TickReadings(NamedTuple):
    """The readings of GitHub one tick's steps share: its listing of the open
    PRs, <prs>, its newest of each base branch's CI, <bases>, and the open
    issues of base breakages, <breakages>."""

    prs: OpenPrsReading
    bases: BaseReadings
    breakages: OpenBreakages

    @classmethod
    def of(cls, tick_run: TickRun) -> TickReadings:
        """The readings of the tick <tick_run>, none made yet."""
        gh = tick_run.gh
        return cls(OpenPrsReading(gh), BaseReadings(gh, tick_run.ap.git), OpenBreakages(gh))

    def merged_into(self, base: str) -> None:
        """Drops what a merge into the branch <base>, which the tick may just
        have made, changes."""
        self.prs.pr_merged()
        self.bases.tip_moved(base)


def watched_bases(tick_run: TickRun, prs: OpenPrsReading, setting: str,
                  issues: List[BreakageIssue]) -> List[str]:
    """The base branches whose CI the tick watches, each once: by the
    base-breakage <setting>, unless it is off, the repo's configured one, then
    those of the flows' open PRs by <prs>, whose failed listing is warned of and
    leaves the others; and always those of the open breakage <issues>."""
    of_issues = [issue.base for issue in issues]
    if setting == BASE_BREAKAGE_OFF:
        return list(dict.fromkeys(of_issues))
    ap = tick_run.ap
    configured = base_branch_into(LookupAdapters.of(tick_run.gh, ap.git, ap.env, ap.pin))
    try:
        of_prs = prs.flow_bases()
    except GhFailed as failed:
        watched = list_join(dict.fromkeys([configured, *of_issues]))
        warn("could not list the open PRs: %s - of the base branches this tick watches only %s"
             % (gh_reason(failed.stderr), watched))
        of_prs = []
    return list(dict.fromkeys([configured, *of_prs, *of_issues]))


class BasesWatch(NamedTuple):
    """What the steps of one tick's watch over its base branches share: the
    <tick_run>; the tick's <readings>; the base-breakage <setting>; the tick's
    <labels_check>, run just before the first label write; the tick's
    <queue_status> of the merge queue, which step_stop tells of each stop made; and, by number as
    text, what the watch leaves: the issues it made or began the base stop on,
    <stopped>, and those whose claim it left <held>."""

    tick_run: TickRun
    readings: TickReadings
    setting: str
    labels_check: Callable[[], None]
    queue_status: QueueStatus
    stopped: Set[str]
    held: Set[str]


def bases_watch(tick_run: TickRun, readings: TickReadings, setting: str,
                labels_check: Callable[[], None], queue_status: QueueStatus) -> BasesWatch:
    """The tick's watch over its base branches (watched_bases, by the
    base-breakage <setting>), whose CI it reads through <readings>, once each:
    watched_base_step on each. It lists the open issues of base breakages
    first, and where that fails it warns and leaves every base for the next
    tick. A GitHub pause holding ends it. The issues it closes or files it takes
    from or adds to <readings>. Its BasesWatch, with the issues it stopped and
    left held."""
    watch = BasesWatch(tick_run, readings, setting, labels_check, queue_status, set(), set())
    try:
        issues = readings.breakages.listed()
    except GhFailed as failed:
        warn("could not list the open issues labelled %s: %s - no failing base branch is rerun and"
             " no issue is filed, closed or stopped this tick"
             % (BROKEN_LABEL, gh_reason(failed.stderr)))
        return watch
    for base in watched_bases(tick_run, readings.prs, setting, issues):
        if github_paused(tick_run):
            break
        watched_base_step(watch, base, [issue for issue in issues if issue.base == base])
    return watch


def watched_base_step(watch: BasesWatch, base: str, issues: List[BreakageIssue]) -> None:
    """<watch>'s step on the branch <base>, whose open breakage issues, oldest
    first, are <issues>. Whatever the base's CI, the newer ones are closed as
    duplicates of the oldest (duplicates_close) and those whose fix was merged are
    done with (fix_merged_step). On a green base green_base_step takes each other
    one; on a failing one, failing_base_step. A failed read warns and leaves the
    base for the next tick; a GitHub pause holding leaves the rest of it."""
    unfixed = []
    try:
        for issue in duplicates_close(watch, issues):
            if github_paused(watch.tick_run):
                return
            if not fix_merged_step(watch, issue):
                unfixed.append(issue)
    except GhFailed as failed:
        warn("could not read the PRs merged into %s: %s - the next tick tries again"
             % (base, gh_reason(failed.stderr)))
        return
    if github_paused(watch.tick_run):
        return
    try:
        ci = watch.readings.bases.newest(base)
        if ci.failed:
            failing_base_step(watch, base, ci)
            return
    except GhFailed as failed:
        warn("could not judge the CI of %s: %s - the next tick tries again"
             % (base, gh_reason(failed.stderr)))
        return
    if not ci.judged:
        return
    for issue in unfixed:
        if github_paused(watch.tick_run):
            break
        green_base_step(watch, issue, ci.judged)


def duplicates_close(watch: BasesWatch, issues: List[BreakageIssue]) -> List[BreakageIssue]:
    """The open breakage <issues> of one base, oldest first, that stay open:
    <watch>'s step closes each newer one as a duplicate of the oldest, as two
    watchers filing at the same moment make them, unless work on it has started.
    A failed read or close warns, and the next tick tries again. A GitHub pause
    holding ends the step."""
    left = issues[:1]
    for issue in issues[1:]:
        if not github_paused(watch.tick_run):
            # An `if` of its own, since the call writes: it comments on the issue and closes it.
            if duplicate_close(watch, issue, issues[0]):
                continue
        left.append(issue)
    return left


def duplicate_close(watch: BasesWatch, issue: BreakageIssue, older: BreakageIssue) -> bool:
    """Whether <watch>'s step closed the breakage <issue> now as a duplicate of
    the <older> one, which it does where no work on it has started."""
    gh = watch.tick_run.gh
    try:
        work = work_on(gh, issue.number, timeline_read_or_raise(gh, str(issue.number)))
    except GhFailed as failed:
        work_unread_warn(issue, failed)
        return False
    if work is not Work.NONE:
        return False
    # A `return` of its own, since the call writes: it comments on the issue and closes it.
    return breakage_close(
        watch, issue, duplicate_text(issue.base, older.number), duplicate_of=older.number)


def work_unread_warn(issue: BreakageIssue, failed: GhFailed) -> None:
    """Warns that the read of how far the work on the breakage <issue> is has
    <failed>."""
    warn("issue #%d: could not tell what became of its work: %s - the next tick tries again"
         % (issue.number, gh_reason(failed.stderr)))


def failing_ci_text(base: str, commit: str) -> str:
    """How the watcher's messages say that the CI of the branch <base> fails at
    <commit>."""
    return "the CI of %s fails at %s" % (base, commit)


def failing_base_step(watch: BasesWatch, base: str, ci: BaseCi) -> None:
    """<watch>'s step on the branch <base>, whose CI fails as <ci> says:
    base_rerun, then, where no answer to it is awaited, breakage_file, whose
    issue it adds to the tick's readings. With an issue still open for that base,
    or one for this breakage that a human closed, it does neither, and says so;
    nor where no commit since the merge of the last fix fails (aftermath). Raises
    GhFailed on a failed read of the base's CI."""
    breakages = watch.readings.breakages
    issue = breakages.of_base(base)
    if issue is not None:
        warn(breakage_open_text(base, ci, issue))
        return
    if watch.setting == BASE_BREAKAGE_OFF:
        # Watched only for an issue that the tick has just closed.
        return
    fails = failing_ci_text(base, ci.judged)
    try:
        left, fixed_at = aftermath(watch.tick_run.gh, base, ci.commits)
    except GhFailed as failed:
        warn("%s: could not tell whether a closed issue was filed for it: %s - the next tick tries"
             " again" % (fails, gh_reason(failed.stderr)))
        return
    if left is not None:
        warn("%s: nothing is rerun or filed until %s has been green again, since issue #%d was"
             " filed for this breakage" % (fails, base, left.number))
        return
    accepted = accepted_reruns(watch.tick_run.main, int(watch.tick_run.ap.clock()))
    failing = failing_commit(ci.commits, fixed_at, accepted)
    if failing is None:
        # The last fix is merged, and no commit since has failed.
        return
    refused = base_rerun(watch, base, failing)
    if refused is None:
        return
    filed = breakage_file(watch, base, ci, failing, refused)
    if filed is not None:
        breakages.filed(filed)


def green_base_step(watch: BasesWatch, issue: BreakageIssue, green: str) -> None:
    """<watch>'s step on the open breakage <issue>, its fix not merged and its
    base green at the commit <green>: it is closed where no work on it has
    started, and otherwise gets the base stop, once, when no session is running
    and its PR is not approved for merging. A failed read warns, and the next
    tick tries again."""
    tick_run = watch.tick_run
    gh = tick_run.gh
    number = str(issue.number)
    try:
        entries = timeline_read_or_raise(gh, number)
        if base_stopped(entries):
            return
        work = work_on(gh, issue.number, entries)
        prs = watch.readings.prs.of_issue(issue.number) if work is Work.AT_REST else []
    except GhFailed as failed:
        work_unread_warn(issue, failed)
        return
    if work is Work.NONE:
        breakage_close(watch, issue, green_again_text(issue.base, green))
        return
    approved = any(label_listed(pr.labels, MERGE_LABEL) for pr in prs)
    if (work is Work.RUNNING or approved
            or liveness.run_alive(tick_run.main, number, tick_run.ap.env)):
        return
    base_stop(watch, issue, green, prs)


def base_stop(watch: BasesWatch, issue: BreakageIssue, green: str, prs: List[OpenPr]) -> None:
    """Makes the base stop on the breakage <issue>, whose open PRs are <prs> and
    whose base is green at the commit <green>, under a claim with the phase word
    base, and notes in <watch> what it leaves. The label check runs before the
    claim. An issue the stop is no longer due on (base_stop_holds) under the claim
    is left for the next tick."""
    tick_run = watch.tick_run
    number = str(issue.number)
    step = "stop it over its green base"
    watch.labels_check()
    if not step_claim(tick_run, number, STANDING_BASE_PHASE, step):
        return
    if still_due("issue #" + number, step,
                 lambda: base_stop_holds(tick_run.gh, issue.number, prs)):
        watch.stopped.add(number)
        text = base_stop_text(handle_of(tick_run.ap), issue.base, green)
        opening = OpeningStop("failure", STANDING_BASE_PHASE, text)
        released = step_stop(tick_run, number, opening, watch.queue_status)
    else:
        released = step_claim_release(tick_run, number, STANDING_BASE_PHASE)
    if not released:
        watch.held.add(number)


def fix_merged_step(watch: BasesWatch, issue: BreakageIssue) -> bool:
    """Whether the PR of the open breakage <issue> has been merged into its
    base, by <watch>. The issue is then closed, but on the default branch, where
    GitHub and the merged-PR close do that. Raises GhFailed on a failed read."""
    tick_run = watch.tick_run
    ap = tick_run.ap
    pr = merged_fix(tick_run.gh, issue)
    if pr is None:
        return False
    if issue.base != default_branch(LookupAdapters.of(tick_run.gh, ap.git, ap.env, ap.pin)).name:
        breakage_close(watch, issue, fix_merged_text(pr, issue.base))
    return True


def breakage_close(watch: BasesWatch, issue: BreakageIssue, why: str,
                   duplicate_of: Optional[int] = None) -> bool:
    """Closes the breakage <issue> as completed, or as a duplicate of the issue
    <duplicate_of>, with a comment saying <why>, a duplicate's under its hidden
    marker, and drops it from <watch>'s readings. Whether it did: a failed close
    warns, and the next tick tries again."""
    comment = "Closed by the orchestrator: " + why
    if duplicate_of is None:
        reason = COMPLETED
    else:
        reason = ""
        comment = marked_comment_write(DUPLICATE_KIND, str(duplicate_of)) + comment
    try:
        watch.tick_run.gh.issue_close(issue.number, reason=reason, comment=comment,
                                      duplicate_of=duplicate_of)
    except GhFailed as failed:
        warn("could not close issue #%d: %s - the next tick tries again"
             % (issue.number, gh_reason(failed.stderr)))
        return False
    stdout_write("closed issue #%d: %s\n" % (issue.number, why))
    watch.readings.breakages.closed(issue)
    return True


def breakage_open_text(base: str, ci: BaseCi, issue: BreakageIssue) -> str:
    """Why nothing is done about the failing CI <ci> of the branch <base>, whose
    open <issue> may be of an earlier breakage. Raises GhFailed on a failed
    read."""
    text = "%s: nothing is rerun or filed while issue #%d is open" % (
        failing_ci_text(base, ci.judged), issue.number)
    green = newest_green(ci.commits, issue.commit)
    if not green:
        return text
    return ("%s: it is for an earlier breakage, since %s was green at %s, and this one gets an"
            " issue of its own once that one is closed" % (text, base, green))


def base_rerun(watch: BasesWatch, base: str,
               failing: FailingCommit) -> Optional[Dict[int, str]]:
    """<watch>'s asking GitHub to rerun the failed jobs of each Actions run that is
    due on the branch <base> at <failing> (failed_jobs_rerun): the one rerun of its
    failing stretch. The runs GitHub accepted now go on record. Each run GitHub refused,
    with its reason; None where it accepted or did not answer one, whose result is still
    to come. The next tick, which finds a run refused or not answered still due, asks
    again."""
    tick_run = watch.tick_run
    reruns = failed_jobs_rerun(tick_run, failing_ci_text(base, failing.sha),
                               reruns_due(failing))
    if reruns.accepted:
        accepted_reruns_add(tick_run.main, reruns.accepted, int(tick_run.ap.clock()))
    return None if reruns.accepted or reruns.unanswered else reruns.refused


def breakage_file(watch: BasesWatch, base: str, ci: BaseCi, failing: FailingCommit,
                  refused: Dict[int, str]) -> Optional[BreakageIssue]:
    """Files, for <watch>, the issue of the breakage of the branch <base>, whose CI
    fails as <ci> says, once no rerun on <failing> still runs or, accepted by GitHub,
    has yet to show, <refused> naming the runs GitHub would not rerun; with the setting
    `fix`, under the label that starts autopilot on it. The issue filed, None for none.
    The label check runs first, its death ending the tick with nothing filed. A failed
    read or write warns and files nothing, and the next tick tries again; so does a
    GitHub pause a read met."""
    tick_run = watch.tick_run
    gh = tick_run.gh
    fix = watch.setting == BASE_BREAKAGE_FIX
    fails = failing_ci_text(base, failing.sha)
    try:
        results = rerun_results(gh, failing, refused, tick_run.ap.clock())
        if results is None:
            return None
        breakage = breakage_read(gh, base, ci, failing, results)
    except GhFailed as failed:
        warn("%s: could not read what its issue needs: %s - the next tick tries again"
             % (fails, gh_reason(failed.stderr)))
        return None
    if github_paused(tick_run):
        return None
    watch.labels_check()
    ready = TriageLabels(lambda: tick_run.main).label("ready-for-agent")
    unready = subshell(lambda: filing_labels_ready(
        gh, [BUG, triage_role_label("ready-for-agent", ready)],
        hint="no issue is filed for %s this tick" % base))
    if unready:
        return None
    try:
        filed = gh.issue_create(breakage_title(breakage),
                                breakage_body(breakage, handle_of(tick_run.ap), fix),
                                breakage_labels(ready, fix))
    except GhFailed as failed:
        warn("%s: could not file its issue: %s - the next tick tries again"
             % (fails, gh_reason(failed.stderr)))
        return None
    stdout_write("%s: filed issue #%d\n" % (fails, filed))
    return BreakageIssue(filed, base, failing.first)


def approvals_tend(tick_run: TickRun, approver: Approver, bases: BaseReadings,
                   held: Set[str]) -> Optional[Approvals]:
    """The tick's upkeep of the merge approvals: one listing of the open PRs
    carrying orch:merge, fork PRs dropped, one read of all their issues, then
    <approver>'s tend on each, <held> naming the issues with a claim held. A PR
    whose head is in its base, by the tips <bases> knows, is left as it is and is
    not in the merge queue but among the landed: GitHub has yet to show it as
    merged. Where the listing or the read of the issues fails, it warns, tends none and ends
    no wait; a PR whose read or write fails is warned of and left for the next
    tick, and a GitHub pause holding after it ends the upkeep. It adds no
    label, so it needs no label check. Then it ends the merge queue's wait on
    every PR it did not find waiting its turn on the approval, and at the
    head, that wait began with; one it could not read keeps its wait. Its
    answer is the Approvals it found, None where it tended none for a failed
    read."""
    # Taken before the read, so that the approvals are never older than it says.
    read_at = epoch_iso(int(tick_run.ap.clock()))
    try:
        labelled = approver.labelled_prs()
    except GhFailed as failed:
        warn("could not list the open PRs labelled %s: %s - no approval is checked this tick"
             % (MERGE_LABEL, gh_reason(failed.stderr)))
        return None
    try:
        standings = approver.standings(labelled)
    except GhFailed as failed:
        warn("could not read the issues of the open PRs labelled %s: %s - no approval is checked"
             " this tick" % (MERGE_LABEL, gh_reason(failed.stderr)))
        return None
    handle = handle_of(tick_run.ap)
    queued: List[QueuedPr] = []
    landed: List[LandedPr] = []
    on_human = {issue for issue, standing in standings.items() if standing.human}
    unread = {pr.number for pr in labelled}
    waiting: Set[Tuple[int, str]] = set()
    git = tick_run.ap.git
    tips = {base: known_tip(bases, base) for base in {pr.pr.base for pr in labelled}}
    for pr in labelled:
        if known_tip_holds(git, tips[pr.pr.base], pr.pr.head_oid):
            unread.remove(pr.number)
            issue = flow_issue_of(pr.head)
            if issue is not None and issue not in on_human:
                landed.append(LandedPr(FlowPr(issue, pr.number, pr.title), pr.pr.base))
            continue
        try:
            upkeep = approver.tend(pr, standings, held, handle, git)
            unread.remove(pr.number)
        except GhFailed as failed:
            upkeep = Upkeep("could not check its approval: " + gh_reason(failed.stderr))
        if upkeep.queued is not None:
            queued.append(upkeep.queued)
            if not (upkeep.new or upkeep.queued.human):
                waiting.add((pr.number, upkeep.queued.head))
        if not upkeep.undone:
            continue
        warn("PR #%d: %s - the next tick tries again" % (pr.number, upkeep.undone))
        if github_paused(tick_run):
            break
    waits_end_but(tick_run.main, QUEUE_WAITS, unread, waiting)
    unchecked = {pr.number for pr in labelled
                 if pr.number in unread and flow_issue_of(pr.head) not in on_human}
    return Approvals(read_at, queued, unchecked, sorted(landed))


def queue_part(tick_run: TickRun, readings: TickReadings, held: Set[str],
               settings: TickSettings, labels_check: Callable[[], None], record: LookRecord,
               status: StatusFile) -> QueueEnd:
    """The tick's queue part: the upkeep of the merge approvals
    (approvals_tend), <held> naming the issues with a claim held, then the merge
    queue's steps on the PRs it found approved (queue_steps), on the tick's
    <readings>, by the <settings> and with the <labels_check>, which runs before
    the claim of a step on a PR alone and before a sync request, not before the
    claims for the merge of a merge batch. The steps tell the QueueStatus of <status> of
    the queue and what becomes of its PRs; the PRs found approved are told to it before
    them. Once all that is over the status file is written. The issues whose claim a step
    left held, and what is left to look at: the PRs the steps wait for, the bases yet to
    settle, those of <record> among them until a step finds one settled, and the PRs
    <record> is done with. <record> itself is never changed, and is what is left where the
    upkeep failed, or a GitHub pause holds after it, as no step is then taken."""
    approver = Approver(tick_run.gh)
    approvals = approvals_tend(tick_run, approver, readings.bases, held)
    if approvals is not None:
        status.queue.approvals_read(pr.number for pr in approvals.queued)
    if approvals is None or github_paused(tick_run):
        end = QueueEnd(set(), record)
    else:
        # The steps fill in a record of their own.
        left = LookRecord({}, set(record.settling), list(record.done))
        queue_run = QueueRun(tick_run, approver, readings, settings.grace, settings.merge_batch,
                             labels_check, left, status.queue)
        end = queue_steps(queue_run, approvals)
    status.queue_part_over()
    return end


def pr_failed(gh, pr: OpenPr) -> Tuple[str, ...]:
    """The failed counted checks of the open <pr> (ci_counted_failed), read
    only where its listing shows a failed check; none where it is not failing.
    Raises GhFailed on a failed read."""
    if not any(bucket in FAILING_BUCKETS for bucket in pr.buckets):
        return ()
    return ci_counted_failed(gh, pr.number)


def base_failure(pr: OpenPr, base: BaseCi) -> str:
    """The failing CI <base> of <pr>'s base branch, as a held PR's line in the
    log names it."""
    return "%s: %s" % (failing_ci_text(pr.base, base.judged), ", ".join(base.failed))


def reported_conflict_sync_request(gh, issue: str, labels_check: Callable[[], None]) -> None:
    """Files the sync request on issue #<issue>, whose PR GitHub reports as
    conflicting with its base, <labels_check> run first. A failed write warns."""
    labels_check()
    failed_why = standing_sync_request(gh, issue)
    if failed_why:
        warn("could not add %s to issue #%s: %s - sync detection skips it"
             % (STANDING_SYNC_LABEL, issue, failed_why))


def base_notice_tend(detection: SyncDetection, pr: OpenPr, base: BaseCi) -> None:
    """Posts the base notice on the failing <pr>, whose base's CI fails as
    <base> says, where its head has none yet, linking the open issue for
    repairing that base. It posts none on a tick that could not list the open
    issues of base breakages: on the fix's PR it would be wrong and stay there.
    A failed post warns, and the next tick finds no
    notice and posts it; a failed read raises GhFailed."""
    gh = detection.tick_run.gh
    try:
        breakage = detection.readings.breakages.of_base(pr.base)
    except GhFailed:
        # The watch over the bases has warned of it.
        return
    if base_notice_posted(gh, pr.number, pr.head_oid):
        return
    try:
        gh.pr_comment(pr.number, base_notice_text(pr.head_oid, pr.base, base, breakage))
    except GhFailed as failed:
        warn("PR #%d: could not post its base notice: %s - the next tick tries again"
             % (pr.number, gh_reason(failed.stderr)))


def detects_sync(standing: Standing) -> bool:
    """Whether sync detection acts on the PR of an issue at <standing>: it is
    open and at orch:done, and carries none of orch:running, orch:sync and
    needs-human."""
    return (standing.state == "OPEN" and standing.is_done()
            and not (standing.running or standing.sync or standing.human))


def still_detected(gh, issue: str, pr: OpenPr) -> bool:
    """Whether <pr>, the PR of issue #<issue>, is still one sync detection acts
    on, as it was listed: open at that head and into that base, not approved for
    merging, its issue as detects_sync has it. Raises GhFailed on a failed
    read."""
    current = gh.pr_for_approval(pr.number)
    if ((current.state, current.head_oid, current.base) != ("OPEN", pr.head_oid, pr.base)
            or label_listed(current.labels, MERGE_LABEL)):
        return False
    return detects_sync(standing_read_or_raise(gh, int(issue)))


class SyncDetection(NamedTuple):
    """What the steps of one tick's sync detection share: the <tick_run>; the
    tick's <readings>, of the bases' CI among them; the tick's <labels_check>,
    run just before each label write or the claim ahead of it; the
    <queue_status> of the merge queue, which step_stop tells of each stop; and the base branches the
    tick has made its one recovery sync on, <synced>."""

    tick_run: TickRun
    readings: TickReadings
    labels_check: Callable[[], None]
    queue_status: QueueStatus
    synced: Set[str]


class DetectedPr(NamedTuple):
    """The open <pr> sync detection takes a step on, with its flow <issue>."""

    issue: str
    pr: OpenPr


class StepEnd(NamedTuple):
    """What a step of sync detection on a PR came to: whether a claim it took
    stays <held>, and whether the PR is still due for a recovery sync, so that
    its wait on those goes on, <waits>."""

    held: bool
    waits: bool


def end_if_not_due(detection: SyncDetection, detected: DetectedPr,
                   step: str) -> Optional[StepEnd]:
    """Tests again, under the claim ci_step took, whether the PR of <detected>
    is still due (still_detected) for the step of <detection> that <step> says.
    None where it is. Where it is not, or could not be read again, the claim is
    released and the step's end answered: the PR's wait goes on only after the
    failed read."""
    tick_run = detection.tick_run
    issue, pr = detected
    due = still_due("PR #%d" % pr.number, step,
                    lambda: still_detected(tick_run.gh, issue, pr))
    if due:
        return None
    released = step_claim_release(tick_run, issue, STANDING_CI_PHASE)
    return StepEnd(held=not released, waits=due is None)


def ci_step(detection: SyncDetection, detected: DetectedPr, step: str,
            act: Callable[[], StepEnd]) -> StepEnd:
    """Runs <act>, <detection>'s <step> on the failing PR of <detected>, under a
    claim with the phase word ci, and answers as it does. <step> says what the
    tick does, its %s the PR. The label check runs before the claim. It waits,
    silently, while an earlier session of the issue in this clone has not yet
    exited or another watcher holds the claim. A PR no longer due
    (end_if_not_due) under the claim is left for the next tick, its wait over.
    The wait goes on where no claim was taken or the PR could not be read
    again."""
    tick_run = detection.tick_run
    issue, pr = detected
    if liveness.run_alive(tick_run.main, issue, tick_run.ap.env):
        return StepEnd(held=False, waits=True)
    detection.labels_check()
    if not step_claim(tick_run, issue, STANDING_CI_PHASE, step % ("PR #%d" % pr.number)):
        return StepEnd(held=False, waits=True)
    not_due_end = end_if_not_due(detection, detected, step % "it")
    if not_due_end is not None:
        return not_due_end
    return act()


def recovery_sync_stop(detection: SyncDetection, detected: DetectedPr, why: str) -> StepEnd:
    """Makes the `sync` stop on the issue of <detected>, the recovery sync of
    whose failing PR was not made for <why>, under the claim ci_step took: a
    failure stop with the phase word sync, which adds no orch:sync. A PR no
    longer due (end_if_not_due) is left for the next tick, its claim released and
    its wait over. The wait goes on where the PR could not be read again or the
    stop is unfinished."""
    not_due_end = end_if_not_due(detection, detected, "stop it over its sync")
    if not_due_end is not None:
        return not_due_end
    issue, pr = detected
    detail = "the recovery sync of the failing PR #%d was not made: %s" % (pr.number, why)
    opening = OpeningStop("failure", STANDING_SYNC_PHASE, detail)
    stopped = step_stop(detection.tick_run, issue, opening, detection.queue_status)
    return StepEnd(held=not stopped, waits=not stopped)


def recovery_sync(detection: SyncDetection, detected: DetectedPr) -> StepEnd:
    """Makes the recovery sync of the failing PR of <detected>, under the claim
    ci_step took. It uses up the tick's one recovery sync on the PR's base,
    whatever it comes to. A conflict files a sync request, and a refused sync
    makes the `sync` stop. One that does not reach origin or finds nothing to
    push is warned of and tried again by the next tick, until a run of such syncs,
    no two in a row more than WAIT_MAX seconds apart, has lasted WAIT_MAX seconds:
    then it makes the `sync` stop too. Any other end ends that wait."""
    tick_run = detection.tick_run
    ap = tick_run.ap
    issue, pr = detected
    detection.synced.add(pr.base)
    sync = queue_sync(tick_run.gh, ap.git, ap.pin, ap.env, SyncPr(issue, pr.head, pr.base))
    if sync.end is SyncEnd.REFUSED:
        # The refusal has ended the wait, whatever its stop comes to.
        return recovery_sync_stop(detection, detected, sync.why)._replace(waits=False)
    if sync.end is SyncEnd.RETRY:
        given_up = sync_unfinished(tick_run, pr.number, pr.head_oid, pr.base, ON_RECOVERY,
                                   sync.why)
        if given_up:
            return recovery_sync_stop(detection, detected, given_up)
    elif sync.end is SyncEnd.CONFLICT:
        hit_conflict_sync_request(tick_run.gh, issue, pr.number, pr.base)
    elif sync.end is SyncEnd.PUSHED:
        stdout_write("PR #%d: synced with %s, its head now %s\n"
                     % (pr.number, pr.base, sync.tips.pushed))
    return StepEnd(held=not step_claim_release(tick_run, issue, STANDING_CI_PHASE),
                   waits=sync.end is SyncEnd.RETRY)


def recovery_sync_step(detection: SyncDetection, detected: DetectedPr) -> StepEnd:
    """<detection>'s step on the failing PR of <detected>, due for a recovery
    sync. A PR whose base the tick has made its one recovery sync on is left,
    silently, for the next tick."""
    if detected.pr.base in detection.synced:
        return StepEnd(held=False, waits=True)
    return ci_step(detection, detected, "sync %s with its base",
                   lambda: recovery_sync(detection, detected))


def conflicting_pr_step(detection: SyncDetection, detected: DetectedPr) -> None:
    """<detection>'s step on the PR of <detected>, which conflicts with its
    base: a sync request, or, while the base's CI is failing and the PR is not
    the fix of that breakage, one line in the log, and the base notice where the
    PR is failing too. Raises GhFailed on a failed read."""
    gh = detection.tick_run.gh
    issue, pr = detected
    base = detection.readings.bases.newest(pr.base)
    if not base.failed or detection.readings.breakages.is_fix(int(issue), pr.base):
        reported_conflict_sync_request(gh, issue, detection.labels_check)
        return
    base_fails_warn(pr, "it conflicts with %s, and no sync is requested" % pr.base, base)
    if pr_failed(gh, pr):
        base_notice_tend(detection, pr, base)


def base_fails_warn(pr: OpenPr, held: str, base: BaseCi) -> None:
    """The tick's line on <pr>, which is <held> while its base's CI fails as
    <base> says."""
    warn("PR #%d: %s while %s" % (pr.number, held, base_failure(pr, base)))


def ci_stop_step(detection: SyncDetection, detected: DetectedPr, detail: str) -> StepEnd:
    """Makes the `ci` stop, which says <detail>, on the issue of <detected> over
    its failing PR, in a ci_step of <detection>. The PR is not due for a recovery
    sync, so a wait on those is over, whatever that step came to."""
    opening = OpeningStop("failure", STANDING_CI_PHASE, detail, detected.pr.head_oid)

    def stop() -> StepEnd:
        stopped = step_stop(detection.tick_run, detected.issue, opening, detection.queue_status)
        return StepEnd(held=not stopped, waits=False)

    return ci_step(detection, detected, "stop %s over its CI", stop)._replace(waits=False)


def failing_pr_step(detection: SyncDetection, detected: DetectedPr,
                    failed: Tuple[str, ...]) -> StepEnd:
    """<detection>'s step on the PR of <detected>, whose counted checks <failed>
    failed. A PR whose head the issue's newest `ci` stop names needs nothing.
    While its base's CI is failing it waits, with the base notice, unless it is
    the fix of that breakage. On any other base, one not synced yet gets a
    recovery sync. A synced fix gets the `ci` stop, whatever its base's commits
    came to. Any other synced one is judged by the CI of the base commit it
    contains and the one it was tested with. Where either is failing, the failure
    is inherited: the PR gets another recovery sync, or waits for a newer base
    commit when it already has the base's tip. Where either still runs, it waits
    for that. Each wait logs one line. Otherwise it gets the `ci` stop. Raises
    GhFailed on a failed read."""
    gh, git = detection.tick_run.gh, detection.tick_run.ap.git
    issue, pr = detected
    if timeline_ci_stop_head(timeline_read_or_raise(gh, issue)) == pr.head_oid:
        return StepEnd(held=False, waits=False)
    base = detection.readings.bases.newest(pr.base)
    fix = detection.readings.breakages.is_fix(int(issue), pr.base)
    if base.failed and not fix:
        base_fails_warn(pr, "its checks fail, and it waits", base)
        base_notice_tend(detection, pr, base)
        return StepEnd(held=False, waits=False)
    contains = contained_commit(git, base.tip, pr.number, pr.head_oid)
    if not base_synced(git, base.tip, pr.head_oid, contains):
        return recovery_sync_step(detection, detected)
    if fix:
        return ci_stop_step(detection, detected, fix_ci_stop_detail(pr, failed))
    pr_commits = base_commits_of(gh, base.commits, pr.number, pr.head_oid, contains, failed)
    commits_ci = base_commits_ci(base.commits, pr_commits)
    if commits_ci.word == VERDICT_FAILING:
        if contains != base.tip:
            return recovery_sync_step(detection, detected)
        warn("PR #%d: its checks fail, as those of the base commit %s do, and it waits for a"
             " commit of %s newer than %s, which it has"
             % (pr.number, commits_ci.commit, pr.base, base.tip))
        return StepEnd(held=False, waits=False)
    if commits_ci.word == VERDICT_RUNNING:
        warn("PR #%d: its checks fail, and it waits while the CI of %s still runs at %s: %s"
             % (pr.number, pr.base, commits_ci.commit, ", ".join(commits_ci.checks)))
        return StepEnd(held=False, waits=False)
    return ci_stop_step(detection, detected,
                        ci_stop_detail(pr, base, pr_commits.tested_with, failed))


def done_pr_step(detection: SyncDetection, detected: DetectedPr) -> StepEnd:
    """<detection>'s step on the open PR of <detected>, whose issue is at
    orch:done, not approved for merging. One that conflicts takes
    conflicting_pr_step, else one that is failing failing_pr_step; any other
    needs nothing, and its base's CI is not read, nor does one whose head is in its
    base, which GitHub has yet to show as merged. Raises GhFailed on a failed
    read."""
    pr, bases = detected.pr, detection.readings.bases
    conflicting = pr.mergeable == "CONFLICTING"
    failed = () if conflicting else pr_failed(detection.tick_run.gh, pr)
    if not (conflicting or failed) or bases.holds(pr.base, pr.head_oid):
        return StepEnd(held=False, waits=False)
    if conflicting:
        conflicting_pr_step(detection, detected)
        return StepEnd(held=False, waits=False)
    return failing_pr_step(detection, detected, failed)


def detection_prs(prs: OpenPrsReading, issues: List[str]) -> Optional[List[DetectedPr]]:
    """The PRs sync detection takes a step on, each with its issue: the one open
    same-repository PR (head branch `orch/<issue>-`) of each of <issues>, but
    none approved for merging, which the merge queue handles. An issue with no
    such PR is skipped silently, one with several warned about. None where <prs>
    could not be listed, warned of for each issue."""
    found: List[DetectedPr] = []
    listed = True
    for issue in issues:
        try:
            matching = prs.of_issue(int(issue))
        except GhFailed as failed:
            warn("could not read the PR of issue #%s: %s - sync detection skips it"
                 % (issue, gh_reason(failed.stderr)))
            listed = False
            continue
        if len(matching) > 1:
            warn("issue #%s has %d open PRs from a branch starting %s - sync detection skips it"
                 % (issue, len(matching), branch_name_flow(issue, "")))
        elif matching and not label_listed(matching[0].labels, MERGE_LABEL):
            found.append(DetectedPr(issue, matching[0]))
    return found if listed else None


def sync_detect(tick_run: TickRun, readings: TickReadings, table: List[Tuple[str, Standing]],
                labels_check: Callable[[], None], queue_status: QueueStatus) -> Set[str]:
    """Sync detection, bash autopilot_sync_detect, from the done <table>'s
    `(<issue>, <standing>)` pairs. Only the issues detects_sync takes are looked
    at. When the table holds such an issue, reads the repo's open PRs through
    <readings>, fork PRs dropped, then takes done_pr_step on the PR of every such
    issue (detection_prs): a sync request on a conflicting one, a recovery sync,
    at most one per base branch, or a `ci` or `sync` stop on a failing one, or,
    by its base's CI there, a wait. The tick's <labels_check> runs just
    before each such request and each claim, its death ending the tick with no
    orch:sync added and no claim taken. When the table holds no such issue,
    reads nothing. A failed read or write warns and skips that issue only. A
    GitHub pause holding after a step ends them. Then it ends the wait on the
    recovery syncs of every PR no longer due for one, keeping those of PRs it
    could not judge. step_stop tells <queue_status> of each stop. The issues whose claim a step
    left held."""
    detection = SyncDetection(tick_run, readings, labels_check, queue_status, set())
    held: Set[str] = set()
    found = detection_prs(readings.prs,
                          [issue for issue, standing in table if detects_sync(standing)])
    if found is None:
        return held
    unread = {detected.pr.number for detected in found}
    waiting: Set[Tuple[int, str]] = set()
    for detected in found:
        pr = detected.pr
        try:
            ended = done_pr_step(detection, detected)
            unread.remove(pr.number)
            if ended.held:
                held.add(detected.issue)
            if ended.waits:
                waiting.add((pr.number, pr.head_oid))
        except GhFailed as failed:
            warn("PR #%d: could not judge its CI: %s - the next tick tries again"
                 % (pr.number, gh_reason(failed.stderr)))
        if github_paused(tick_run):
            break
    waits_end_but(tick_run.main, RECOVERY_WAITS, unread, waiting)
    return held


# How long a housekeeping run holds: the next runs once the stamp is older.
HOUSEKEEPING_EVERY = 3600


def housekeeping(tick_run: TickRun, labels_check: Callable[[], None]) -> None:
    """The tick's hourly housekeeping, bash autopilot_housekeeping. The
    housekeeping stamp (<autopilot dir>/housekeeping, the epoch of the last
    run) gates it: a missing stamp, one that does not parse as an epoch,
    one dated in the future and one more than an hour old each run it. The
    tick's <labels_check> runs first, its death ending the tick with the
    stamp unwritten, so the next tick's housekeeping is due again. Then the
    stamp is written; when it cannot be, the step warns and is skipped. The
    session logs are pruned, and the history file's lines older than a year
    (history_prune), a failure of either warned and never failing the step;
    then the finished sweep /orchestrator:finish runs, its report on stderr,
    a failed sweep warned and never failing the step."""
    ap, main = tick_run.ap, tick_run.main
    stamp = autopilot_dir(main) + "/housekeeping"
    now = int(ap.clock())
    last = epoch_kept(stamp, now)
    if last is not None and now - last <= HOUSEKEEPING_EVERY:
        return
    labels_check()
    if not file_write_atomic(stamp, "%d\n" % now):
        warn("could not write the housekeeping stamp %s: housekeeping is skipped" % stamp)
        return
    liveness.logs_prune(main, ap.clock())
    unpruned = history.history_prune(main, now, ap.sleep)
    if unpruned:
        warn("could not drop the old lines of the history file %s: %s"
             % (history.history_path(main), unpruned))
    finished_sweep(side_run_of(tick_run))


def history_filled(tick_run: TickRun, done_rows: List[StateRow],
                   flow_rows: List[FlowRow]) -> None:
    """Fills the history file from the session logs where it has not been
    (history_fill), with the titles of the tick's listings <done_rows> and
    <flow_rows>, the latter telling the issues in a live phase. A failed fill
    is warned about and changes nothing else; the next tick tries again."""
    ap, main = tick_run.ap, tick_run.main
    titles = {row.number: row.title for row in [*done_rows, *flow_rows]}
    live = {row.number for row in flow_rows if standing_of(row.state, row.labels).phase}
    unfilled = history.history_fill(main, live, titles, ap.env, ap.sleep)
    if unfilled:
        warn("could not fill the history file %s from the session logs: %s - the next tick tries"
             " again" % (history.history_path(main), unfilled))


# --- pickup ---------------------------------------------------------------------


def rank(phase: str) -> int:
    """The pickup rank of a session's phase word <phase>, lowest first,
    bash autopilot_rank: a sync request 0, then the phases in reverse order
    of the phase table (review 1, implement 2, spec 3), the phase furthest
    along first. done is not picked up and has no rank of its own."""
    if phase == STANDING_SYNC_PHASE:
        return 0
    return len(STAGES) - STAGES.index(phase) if phase in STAGES else len(STAGES) + 1


def flow_read(gh) -> List[FlowRow]:
    """The tick's one listing of its flow issues: the open issues carrying
    any live phase label (every phase but done) or orch:sync. Dies when the
    listing fails."""
    labels = [phase_label(p) for p in STAGES] + [STANDING_SYNC_LABEL]
    try:
        return gh.issues_any_labelled_rows(*labels)
    except GhFailed as failed:
        die("could not list the issues labelled %s: %s"
            % (any_labels_phrase(labels), gh_reason(failed.stderr)))


# The pickup rank of a base breakage's issue, before every one rank() gives.
BREAKAGE_RANK = -1


def flow_ranked(rows: List[FlowRow], breakages: List[BreakageIssue]) -> List[Tuple[str, str]]:
    """flow_read's <rows> ranked, bash autopilot_flow_ranked: each row's
    Standing and open blockers read from the row with no per-issue read, the
    unpickable and the waiting dropped and the rest ranked - (issue, session
    phase word), the issues of <breakages> first whatever their phase, then by
    rank, and oldest first within each."""
    broken = {issue.number for issue in breakages}
    ranked = []
    for row in rows:
        standing = startable_standing(row)
        if standing is not None:
            phase = standing.session_phase()
            place = BREAKAGE_RANK if row.number in broken else rank(phase)
            ranked.append((place, row.number, phase))
    return [(str(n), phase) for _, n, phase in sorted(ranked)]


def flow_blocked(rows: List[FlowRow]) -> List[Tuple[FlowRow, str]]:
    """The waiting issues flow_ranked drops from <rows>: each row the Pickup
    rule would start but for an open blocker, with its session phase word,
    oldest first."""
    blocked = []
    for row in sorted(rows, key=lambda row: row.number):
        standing = standing_of(row.state, row.labels)
        if standing.pickable() and startable_standing(row) is None:
            blocked.append((row, standing.session_phase()))
    return blocked


def review_held(gh, readings: TickReadings, issue: str) -> bool:
    """Whether the review phase of issue #<issue> is not to be started on this
    tick: while, by <readings>, an open PR of its is failing and that PR's base
    is too, or where one of these reads failed. Either is said in one line. The
    base's CI is read only for a failing PR, and the fix of its base's breakage
    is not held."""
    try:
        for pr in readings.prs.of_issue(int(issue)):
            if readings.breakages.is_fix(int(issue), pr.base) or not pr_failed(gh, pr):
                continue
            base = readings.bases.newest(pr.base)
            if base.failed:
                warn("issue #%s: its review is not started: the checks of PR #%d fail while %s"
                     % (issue, pr.number, base_failure(pr, base)))
                return True
    except GhFailed as failed:
        warn("issue #%s: its review is not started: could not judge the CI of its PR: %s - the"
             " next tick tries again" % (issue, gh_reason(failed.stderr)))
        return True
    return False


class PickupStop(Exception):
    """A pickup step that failed or refused: the stop's <kind> (refusal or
    failure) and its text."""

    def __init__(self, kind: str, text: str) -> None:
        super().__init__(text)
        self.kind = kind
        self.text = text


def settled(kind: str, detail: str, code: int, err: str) -> None:
    """The tail of a captured step that exited <code> with the stderr
    <err>, bash autopilot_pickup_settle: a success passes every stderr line
    on; a failure raises PickupStop(<kind>, "<detail>: <reason>"), the
    reason taken by step_reason's rule and quoted whole as one code span,
    since the stop's comment is markdown."""
    if code == 0:
        stderr_write(err)
        return
    raise PickupStop(kind, "%s: %s" % (detail, code_span(step_reason(err))))


def contained(kind: str, detail: str, call: Callable[[], object]) -> object:
    """Runs the in-process step <call> contained, bash
    autopilot_pickup_contained: its stdout dropped, its stderr captured, a
    death in it failing only the step (settled). Its answer."""
    answer, err, code = capture_quiet(call)
    settled(kind, detail, code, err)
    return answer


def orch_in(ap: Autopilot, side: str, kind: str, detail: str, *args: str) -> None:
    """The step running `orch.sh <args>` as a child in the side checkout
    <side> under ORCH_AUTOPILOT=1, bash autopilot_orch_in: stdout dropped,
    stderr captured for the failure's reason (settled)."""
    try:
        err_file = tempfile.TemporaryFile()
    except OSError:
        settled(kind, detail, 1, "could not create a temp file for the command's stderr\n")
        return
    with err_file:
        code = started(ap, [orch_sh(), *args], cwd=side, env=dict(ap.env, ORCH_AUTOPILOT="1"),
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err_file)
        err_file.seek(0)
        err = err_file.read().decode("utf-8", "surrogateescape")
    settled(kind, detail, code, err)


# The Decisions a hand-labelled issue's minimal plan gives.
MINIMAL_PLAN_DECISION = ("This issue was adopted to be reviewed as it stands: no spec was"
                         " written for it.")


# The Rounds and Budget of the plan of a base breakage's issue, whatever the
# repo's settings: everything that waits on the base waits for its fix.
BREAKAGE_ROUNDS = "1"
BREAKAGE_BUDGET = "3"


def minimal_plan(ap: Autopilot, broken: bool) -> str:
    """The plan a hand-labelled issue gets, bash autopilot_minimal_plan: the
    repo's Rounds and Budget, or those of a base breakage's fix for a <broken>
    one, a Decision saying the issue is reviewed as it stands, and None
    elsewhere."""
    rounds = BREAKAGE_ROUNDS if broken else ap.setting("rounds")[0]
    budget = BREAKAGE_BUDGET if broken else ap.setting("budget")[0]
    text = ""
    for heading in handoff_required("01-plan.md", flow_state_file(ap.root)):
        text += "%s\n\n%s\n\n" % (
            heading, MINIMAL_PLAN_DECISION if heading == "## Decisions" else "None")
    return text + "%s\n\nRounds: %s\nBudget: %s\n" % (AUTOPILOT_HEADING, rounds, budget)


def post_minimal_plan(tick_run: TickRun, issue: str, broken: bool) -> None:
    """Posts the minimal plan comment, a base breakage's for a <broken> issue,
    when issue #<issue> has no plan comment, bash autopilot_post_minimal_plan.
    Dies, the reason on stderr, where the comments cannot be read, the plan does
    not validate or its post fails."""
    ap, gh = tick_run.ap, tick_run.gh
    entries = timeline_read_or_die(gh, issue)
    if timeline_handoff(entries, "01-plan") is not None:
        return
    plan = minimal_plan(ap, broken)
    with contextlib.redirect_stdout(sys.stderr):
        status = handoff_check_text(plan, flow_state_file(ap.root), ap.env, "01-plan.md",
                                    autopilot="autopilot")
    if status != 0:
        stderr_write("the minimal plan does not validate\n")
        raise SystemExit(1)
    if not handoff_comment_post(gh, issue, "01-plan", plan):
        raise SystemExit(1)


def pickup_trust(gh, issue: str) -> None:
    """Pickup's first step, before any side checkout, init or plan comment,
    so it runs before every phase: an untrusted issue is a refusal naming
    the writer and what they last wrote; a failed read is a failure naming
    the read - it fails closed."""
    try:
        untrusted = issue_check(gh, int(issue))
    except GhFailed as failed:
        raise PickupStop("failure", "step trust read failed: " + gh_reason(failed.stderr))
    if untrusted is not None:
        raise PickupStop("refusal", writer_text("the issue", untrusted) + " - an owner, member"
                         " or collaborator must edit it before autopilot runs on it")


def pickup_side_add(tick_run: TickRun, issue: str) -> str:
    """The side checkout added for issue #<issue>, which has none: its
    title read, then side-checkout add under the first free name of its
    short slug (side_checkout_free_slug) - one with nothing there, or whose
    worktree, left by a pickup that died adding it, add finishes - add's
    report passed on to stderr.
    The name is chosen inside the step too, so a worktree list that cannot
    be read fails the step, never the tick. Its path."""
    detail = "step side-checkout add failed"
    try:
        title, _ = tick_run.gh.issue_title_labels(int(issue))
    except GhFailed as failed:
        raise PickupStop("failure", "%s: could not read the issue's title: %s"
                         % (detail, gh_reason(failed.stderr)))
    side_run = side_run_of(tick_run)

    def add_under_free_name() -> str:
        slug = side_checkout_free_slug(side_run.git, tick_run.main, title, issue)
        return side_checkout_add([slug, "--issue", issue], side_run)

    return str(contained("failure", detail, add_under_free_name))


def flow_values(side: str, keys: Sequence[str], detail: str) -> Dict[str, str]:
    """The <keys> of the flow recorded in the side checkout <side>; an
    unreadable state file is a failure of the pickup, its message opening with
    <detail>, the step that failed."""
    values = flow_state_get_many(flow_state_file(side), keys)
    if values is None:
        raise PickupStop("failure", "%s: state.json in %s cannot be read - run orch.sh"
                         " doctor --flow" % (detail, code_span(side)))
    return values


def breakage_base_set(tick_run: TickRun, issue: str, side: str) -> None:
    """Records on the flow in the side checkout <side> the base branch that the
    base breakage's issue #<issue> names, whatever the configured one. A flow
    that has a branch, or that base already, is left as it is."""
    detail = "step base set failed"
    flow = flow_values(side, ["branch", "base"], detail)
    if flow["branch"]:
        return
    try:
        body = tick_run.gh.issue_body(int(issue))
    except GhFailed as failed:
        raise PickupStop("failure", "%s: could not read the issue's body: %s"
                         % (detail, gh_reason(failed.stderr)))
    breakage = breakage_issue_of(int(issue), body)
    if breakage is None:
        raise PickupStop("failure", "%s: the issue is labelled %s, but the first line of its body"
                         " is not the watcher's marker, which names the base branch"
                         % (detail, BROKEN_LABEL))
    if breakage.base != flow["base"]:
        orch_in(tick_run.ap, side, "failure", detail, "base", "set", breakage.base, "--flow")


def pickup_steps(tick_run: TickRun, issue: str, standing: Standing) -> None:
    """Pickup's steps in order on issue #<issue>, whose direct read gave
    <standing>, up to the session's start, bash autopilot_pickup_steps: the
    trust check, the side checkout - added when
    the issue has none - init where it holds no flow, a base breakage's base
    branch on a flow with no branch (breakage_base_set), the plan comment, the
    recorded phase, a redo where the label stepped back one phase, then
    begin. A sync request adds no side checkout, runs no init, posts no plan
    comment and runs no redo, and wants its side checkout at done. The
    first step that fails or refuses raises PickupStop."""
    ap, gh = tick_run.ap, tick_run.gh
    phase = standing.session_phase()
    sync = phase == STANDING_SYNC_PHASE
    broken = label_listed(standing.labels, BROKEN_LABEL)
    pickup_trust(gh, issue)
    side = side_checkout_for_issue(ap.git, issue)
    if sync:
        if side is None:
            raise PickupStop("refusal", side_checkout_missing(issue, ap.env))
    else:
        if side is None:
            side = pickup_side_add(tick_run, issue)
        if not checkout_has_flow(side):
            orch_in(ap, side, "failure", "step init failed",
                    "init", os.path.basename(side), "--issue", issue)
        if broken:
            breakage_base_set(tick_run, issue, side)
        contained("failure", "step minimal plan comment failed",
                  lambda: post_minimal_plan(tick_run, issue, broken))
    recorded = flow_values(side, ["phase"], "step reading the recorded phase failed")["phase"]
    if sync:
        if recorded and recorded != "done":
            raise PickupStop("refusal", "the issue carries a sync request, but its side checkout"
                             " records phase %s, not done" % recorded)
    elif recorded != phase:
        redo = redo_phase(phase, recorded)
        if redo is None:
            raise PickupStop("refusal", "the issue is labelled %s, but its side checkout last"
                             " moved to phase %s - only %s is a redo"
                             % (phase_label(phase), recorded, redo_rule()))
        orch_in(ap, side, "refusal", "redo %s refused" % redo, "redo", redo)
    reason = standing_begin(gh, issue, standing.limited)
    if reason:
        raise PickupStop("failure", reason)


def spawn_run(tick_run: TickRun, issue: str) -> None:
    """Starts `orch.sh autopilot run <issue>` detached from the run's main
    checkout, bash autopilot_spawn_run: in a new session, so neither
    the terminal's hangup nor a Ctrl-C at the watch reaches it, stdin from
    /dev/null, stdout and stderr dropped. Once started, and before any
    wait, the issue's tick record is rewritten for the run's process
    (liveness.tick_begin): orch.sh execs python, so that is the pid the
    run's run_begin records, and a run whose start-up stalls past the watch
    interval reads as alive after the tick exits. A rewrite whose start time
    or write fails warns and leaves the tick's own record. The run may reach
    run_begin before the rewrite lands, leaving a tick record of the run's
    own pid and start time beside its run record: harmless, as the run
    record outranks it and, once the run is gone, both name the same dead
    process; the next claim's tick_begin or a stale stop's issue_forget
    replaces or removes it. ORCH_AUTOPILOT_FOREGROUND=1, set by tests,
    starts it the same way and waits for it. A run the starter cannot start
    is ignored in either mode, its tick record the tick's own: the claim is
    left for a later tick's stale cleanup."""
    ap = tick_run.ap
    try:
        child = ap.starter([orch_sh(), "autopilot", "run", issue], cwd=tick_run.main, env=dict(ap.env),
                           start_new_session=True, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return
    liveness.tick_begin(tick_run.main, issue, child.pid, ap.env)
    if ap.env.get("ORCH_AUTOPILOT_FOREGROUND", "") == "1":
        child.wait()


def pickup(tick_run: TickRun, issue: str, standing: Standing, queue_status: QueueStatus) -> bool:
    """Steps 2 to 5 of a tick for the claimed issue #<issue>, whose direct read
    gave <standing>, bash autopilot_pickup. A refusal or a failed step ends in one stop and the
    tick goes on; stop_contained tells <queue_status> of a stop that lands, and
    contains one that cannot, whose claim stays held for a later tick's stale
    cleanup. A step that failed on a GitHub API rate limit - a GitHub pause holds once it has
    failed - only deletes the claim ref (no stop, no label, nothing
    counted); if that fails the claim stays held for stale cleanup. A GitHub
    pause file that exists but cannot be read dies `could not read <path>`
    at that check after a failed step (github_paused): no stop, the claim
    held and the tick ended. Past every step, the run starts. Whether the
    claim is still held once it returns: not once a stop has landed or the
    claim ref is deleted."""
    try:
        pickup_steps(tick_run, issue, standing)
    except PickupStop as stop:
        if github_paused(tick_run):
            try:
                tick_run.gh.claim_delete(int(issue))
            except GhFailed:
                warn("could not delete the claim ref on issue #%s; it stays held for stale"
                     " cleanup" % issue)
                return True
            return False
        return not stop_contained(
            tick_run, issue, "%s: %s; a later tick's stale cleanup stops it"
            % (stop.kind, stop.text), OpeningStop(stop.kind, standing.session_phase(), stop.text),
            queue_status)
    spawn_run(tick_run, issue)
    return True


# --- one pass -------------------------------------------------------------------


def early_pauses(main: str, reserve: int) -> List[LimitPause]:
    """The early GitHub pauses a tick obeys under the main checkout <main>,
    one per pool, core first: none at a github-reserve <reserve> of 0, which
    turns the early pause off, a recorded one included."""
    if reserve <= 0:
        return []
    return [early_pause(main, pool) for pool in POOL_NAMES]


def pauses_held(ap: Autopilot, main: str) -> List[Tuple[str, str]]:
    """The kind (usage, github or early) and the end of each Limit pause that
    holds under the main checkout <main>, changing and saying nothing. Dies
    as LimitPause.ends does, and on a github-reserve out of range."""
    reserve = int(ap.setting("github-reserve")[0])
    pauses = [("usage", usage_pause(main)), ("github", github_pause(main))]
    pauses += [("early", pause) for pause in early_pauses(main, reserve)]
    ends = [(kind, pause.ends(ap.clock())) for kind, pause in pauses]
    return [(kind, end) for kind, end in ends if end is not None]


def github_or_early_held(ap: Autopilot, main: str) -> bool:
    """Whether a GitHub limit pause or an early pause holds under the main checkout
    <main>, changing and saying nothing. Either holds the merge queue's looks between
    two ticks and the tick's needs-human read for the status file; a usage pause holds
    neither and is never read. The github-reserve and the early pauses are read only
    where the GitHub limit pause does not hold. Dies as LimitPause.ends does, and on a
    github-reserve out of range."""
    now = ap.clock()
    if github_pause(main).ends(now) is not None:
        return True
    reserve = int(ap.setting("github-reserve")[0])
    return any(pause.ends(now) is not None for pause in early_pauses(main, reserve))


def status_file_of(ap: Autopilot, main: str, cap: int, slots: int) -> StatusFile:
    """This tick's status file under the main checkout <main>, for a tick
    with the cap <cap> and <slots> sync slots."""
    repo = ap.pin.resolve()
    head = {"repo": None if repo is None else repo.name,
            "version": plugin_version(default_plugin_root()) or None,
            "cap": cap, "sync_slots": slots}
    return StatusFile(main, ap.git, ap.env, ap.clock, head)


def tick_verb(ap: Autopilot) -> int:
    """`autopilot tick`: one pass of the watcher, bash autopilot_tick, after
    the gate, ORCH_AUTOPILOT_TICK=1 set for all it starts, run from the main
    checkout. In order: the GitHub limit pause check (while it holds the
    tick ends there, making no GitHub call, not even closing merged PRs),
    the early-pause quota read, the read of the claims on origin that the held
    issues are taken from and the stale claims released from it, one read of
    the done issues, the merged-PR close (which needs no session, so the usage
    and early pauses never hold it), the reads of the needs-human issues for
    the status file (which the usage pause does not hold), the three
    limit-pause checks (usage, core, graphql), the watch over the base branches'
    CI (bases_watch, which reruns a failing one's failed jobs, or files the issue
    of its breakage, and closes or stops an open one that is a duplicate, whose
    fix was merged or whose base is green; with base-breakage off it does only the latter), what
    is still owed to the PRs of a merged batch (landings_tend, in batch_landing.py), the
    upkeep of the merge approvals (approvals_tend, one listing of the PRs and one read of their
    issues, a PR read alone only before a write or where those two do not answer for it, and the
    claims afresh before it withdraws one) and the merge queue's steps on the
    PRs it found approved (queue_steps, in queue_steps.py, at most one per base
    branch), all four held by an early pause and not by a usage pause (a held usage or early
    pause ends the tick after them), the hourly housekeeping, sync detection
    when auto-sync is true, from the done table less the issues the close closed
    and on the tick's newest readings of the open PRs and the bases' CI, with the
    recovery syncs and the stops it makes, then Pickup.
    The label check is no step of its own: one labels_check_once, made here, runs with
    the hourly housekeeping and just before the tick's first label write -
    its first stale stop, its first breakage issue or sync request filed, or its
    first claim, a recovery sync's, a `ci` and a `base` stop's included -
    at most once a tick; of the merge queue, before the claim of a step on a PR
    alone and before a sync request, not before the claims for the merge of a
    merge batch. So a tick that reaches none of them reads no
    labels. One listing of the flow issues ranks them, the issues of base
    breakages the watch listed or filed first and those waiting on an
    open blocker dropped before the cap is looked at (flow_ranked), and tells
    the history file's one fill which are in a live phase (history_filled); a
    phase is claimed while the claim count is below the cap, a sync request while
    it is below the cap plus the sync slots (half the cap, rounded down),
    and a phase issue the cap leaves no room for, which may be a base breakage's
    ahead of the sync requests, is passed over with no read. The
    claims read decides which issues are held: those it lists less those
    whose claims cleanup released, whoever's claim it is - this clone's,
    live or a stale one whose stop could not land, or another claim
    identity's - with those whose claim a merge queue step, a recovery sync, a
    `ci` stop or a `base` stop left held, and the claim count is their number.
    Right after the cap check a held issue is skipped silently, costing no GitHub call, no
    claim commit and no push, and nothing more under the cap: its claim is
    already counted. A claim freed after the claims read is left for the
    next tick. Then a ranked issue whose run record still names a live
    process (liveness.run_alive) - this clone's wrapper of an earlier
    session, which may outlive its release - is skipped silently before the
    direct read, costing no GitHub call, no claim and no place under the
    cap. Each other ranked issue the cap leaves room for is read once,
    directly, just before its claim, its blockers in the same read: one no
    longer pickable, at another phase than its row, or waiting on an open
    blocker, is skipped silently, and the pickup acts on that read's limited
    flag and labels. A review whose PR is failing while its base is too, and one whose CI
    cannot be read, is then passed over with one line, taking no claim and no
    place under the cap (review_held, on the same readings); the label check
    runs after that and before the claim, so a check that dies leaves no claim
    held. A failed read stops the tick,
    naming it. A claim create that origin rejects as
    already held - now only a claim another watcher took since the claims
    read, a lost race - skips its issue silently; one that fails for
    another reason stops the tick, naming it. The tick ends after stale
    cleanup, after the reads for the status file, after the merge queue's
    steps, after housekeeping, after sync detection, after a review held and
    after any pickup that leave a GitHub pause holding. The status file
    (orch.status_file) is written before all that, as soon as the merge queue's
    steps are over and once all is, a tick a pause ended early included, but at no
    end of one that dies; nothing about it stops the tick. The look record
    (orch/queue_look.py), which `tick --queue` reads, is removed as the tick starts
    and written once it is over where it left something to look at, but not by one that
    dies or leaves a GitHub or early pause holding (github_or_early_held); a base it
    says has yet to settle stays in it until a step finds the base settled."""
    settings, main = tick_set_up(ap)
    status = status_file_of(ap, main, settings.cap, settings.slots)
    status.begin()
    # The PRs the last tick or child left to look at are judged afresh by this one;
    # a base goes on settling until a step finds that it has.
    record = LookRecord({}, look_record_read(main).settling, [])
    look_record_remove(main)
    # Making the adapter makes no GitHub call: while a GitHub pause holds,
    # the tick still makes none.
    tick_run = tick_run_of(ap, main)
    end = tick_pass(tick_run, settings, status, record)
    if not github_or_early_held(ap, main):
        look_record_write(main, end.left)
    status.end(end.paused, lambda: pauses_held(ap, main))
    return 0


def tick_set_up(ap: Autopilot) -> Tuple[TickSettings, str]:
    """What tick and tick --queue start with: the gate, the
    ORCH_AUTOPILOT_TICK flag for all they start, the TickSettings read, so that
    a bad value dies before any GitHub call, and the main checkout entered. Those
    settings and the main checkout."""
    gate(ap)
    # Exported to every child; the gh adapter's limit handling
    # reads it to record a GitHub limit the tick meets.
    ap.env["ORCH_AUTOPILOT_TICK"] = "1"  # type: ignore[index]
    cap = int(ap.setting("cap")[0])
    auto_sync = ap.setting("auto-sync")[0] == "true"
    base_breakage = ap.setting("base-breakage")[0]
    # The sync slots: half the cap, rounded down.
    settings = TickSettings(cap, cap // 2, auto_sync, base_breakage, ci_grace_or_die(ap.env),
                            int(ap.setting("merge-batch")[0]))
    main = main_checkout_or_die(ap.git)
    try:
        os.chdir(main)
    except OSError:
        die("could not enter the main checkout " + main)
    return settings, main


def queue_tick_verb(ap: Autopilot) -> int:
    """`autopilot tick --queue`, run between two ticks: looks once at each PR
    the look record (orch/queue_look.py) says the merge queue waits for, and at
    each base branch it says has yet to settle after a merge, and where a look
    finds the wait over or a base settled runs the queue part of a tick at once,
    and nothing else of one. The GitHub limit pause and the early pauses hold
    it (github_or_early_held), silently, with the record left as it is; a usage pause does
    not. With no PR to look at and no base settled it makes no GitHub call. With anything to
    look at it removes the record before it looks and, where anything is left to
    look at, writes it again as it ends, so one that dies leaves nothing to look
    at. A PR whose look failed, or started the queue part, is done with until the
    next tick, whatever the queue part says of it, and a base found settled starts it once. The status file is
    written as that part is over, its merge_queue alone (StatusFile.queue_part_over),
    and left alone where there was none."""
    settings, main = tick_set_up(ap)
    if github_or_early_held(ap, main):
        return 0
    record = look_record_read(main)
    if not (record.waited or record.settling):
        return 0
    # An `if` of its own, since the call writes: it removes the record.
    if not look_record_remove(main):
        return 0
    now = int(ap.clock())
    settled_bases = {base for base in record.settling if base_settled(ap.git, main, base, now)}
    tick_run = tick_run_of(ap, main)
    ended, failed = looks_made(tick_run, list(record.waited.values()))
    if (ended or settled_bases) and not github_paused(tick_run):
        left = queue_part_alone(tick_run, settings, LookRecord(
            record.waited, record.settling - settled_bases, record.done + failed + ended))
    else:
        left = record._replace(done=record.done + failed)
    still_waited = {base: pr for base, pr in left.waited.items() if pr not in left.done}
    look_record_write(main, left._replace(waited=still_waited))
    return 0


def looks_made(tick_run: TickRun,
               waited: List[WaitedPr]) -> Tuple[List[WaitedPr], List[WaitedPr]]:
    """One look at each PR of <waited>, until a GitHub pause holds: those whose
    look found the wait over (look_ends_wait), and those whose look failed, each
    warned of."""
    ended: List[WaitedPr] = []
    failed: List[WaitedPr] = []
    for pr in waited:
        if github_paused(tick_run):
            break
        try:
            look = tick_run.gh.pr_look(pr.number)
        except GhFailed as failure:
            warn("PR #%d: could not look at it: %s - it is left to the next tick"
                 % (pr.number, gh_reason(failure.stderr)))
            failed.append(pr)
            continue
        if look_ends_wait(look, pr):
            ended.append(pr)
    return ended, failed


def queue_part_alone(tick_run: TickRun, settings: TickSettings,
                     record: LookRecord) -> LookRecord:
    """queue_part with no tick around it, <settings> and <record> as there: on the
    claims and the readings it needs, read now, and on the last status file. What is
    left to look at alone, since a claim a step leaves held is the next tick's stale
    cleanup's."""
    claims = claims_read_or_die(tick_run.gh)
    readings = TickReadings.of(tick_run)
    try:
        # In a full tick the watch over the bases reads these, and warns.
        readings.breakages.listed()
    except GhFailed as failed:
        warn("could not list the open issues labelled %s: %s - no PR is taken for the fix of a"
             " failing base" % (BROKEN_LABEL, gh_reason(failed.stderr)))
    status = status_file_of(tick_run.ap, tick_run.main, settings.cap, settings.slots)
    status.claims_read(claims)
    end = queue_part(tick_run, readings, {claim.issue for claim in claims}, settings,
                     labels_check_once(tick_run.gh), record, status)
    return end.left


def held_claims_record(tick_run: TickRun, status: StatusFile, held: Set[str], left: Set[str],
                       phase: str) -> None:
    """Add to <held> the issues <left>, each with a claim at the phase word
    <phase> that a step of this tick left held, telling <status> of each
    claim."""
    for issue in sorted(left):
        status.claim_taken(claim_now(tick_run, issue, phase))
    held |= left


class TickSettings(NamedTuple):
    """The settings one tick runs on: the <cap> and its sync <slots>; whether
    it looks at the PRs of flows at orch:done, <auto_sync>; what it does about a
    failing base branch, <base_breakage>, one of BASE_BREAKAGES; the <grace>,
    in seconds, the merge queue waits for a PR with no checks; and the most PRs
    the queue tests and merges together, <merge_batch>, 1 for one at a time."""

    cap: int
    slots: int
    auto_sync: bool
    base_breakage: str
    grace: float
    merge_batch: int


class PassEnd(NamedTuple):
    """What a tick's pass came to: whether a Limit pause ended it early, <paused>, and
    what is <left> to look at before the next tick."""

    paused: bool
    left: LookRecord


def tick_pass(tick_run: TickRun, settings: TickSettings, status: StatusFile,
              record: LookRecord) -> PassEnd:
    """tick_verb's steps from the GitHub limit pause check on, by <settings>,
    telling <status> what they read and do. What the merge queue leaves to look at
    is queue_part's answer to <record>, or <record> itself where that part was not
    run."""
    ap, main, gh = tick_run.ap, tick_run.main, tick_run.gh
    if pause_until(tick_run, github_pause(main)):
        return PassEnd(True, record)
    reserve = int(ap.setting("github-reserve")[0])
    github_early(tick_run, reserve)
    labels_check = labels_check_once(gh)
    claims = claims_read_or_die(gh)
    status.claims_read(claims)
    # The held issues are the read's claims less those cleanup released: a
    # claim create on any of them is rejected by origin, whoever holds it.
    released = cleanup_stale(tick_run, claims, labels_check, status.queue)
    status.claims_released(released)
    held = {claim.issue for claim in claims} - released
    if pause_until(tick_run, github_pause(main)):
        return PassEnd(True, record)
    # Taken before the read, so that the listing is never older than it says.
    done_read_at = epoch_iso(int(ap.clock()))
    done_listing = done_read(gh)
    done_rows = done_listing or []
    status.issues_listed(done_rows)
    table = close_missed(tick_run, done_table(done_rows))
    needs_human_read(tick_run, status)
    if pause_until(tick_run, github_pause(main)):
        return PassEnd(True, record)
    usage_paused = pause_until(tick_run, usage_pause(main))
    early_paused = any(pause_until(tick_run, pause) for pause in early_pauses(main, reserve))
    readings = TickReadings.of(tick_run)
    # Neither the watch over the bases, the approvals nor the merge queue starts
    # a session, so a usage pause does not hold them.
    if not early_paused:
        watched = bases_watch(tick_run, readings, settings.base_breakage, labels_check,
                              status.queue)
        held_claims_record(tick_run, status, held, watched.held, STANDING_BASE_PHASE)
        # A stop put needs-human on the issue after the done table was read.
        table = [row for row in table if row[0] not in watched.stopped]
        if not github_paused(tick_run):
            landings_tend(tick_run, status.queue)
    if done_listing is not None:
        status.queue.done_listed(DoneListing(
            [int(issue) for issue, standing in table if not standing.human], done_read_at,
            readings.prs.newest))
    if early_paused or github_paused(tick_run):
        left = record
    else:
        queue_end = queue_part(tick_run, readings, held, settings, labels_check, record, status)
        held_claims_record(tick_run, status, held, queue_end.held, STANDING_MERGE_PHASE)
        left = queue_end.left
    if usage_paused or early_paused or pause_until(tick_run, github_pause(main)):
        return PassEnd(True, left)
    housekeeping(tick_run, labels_check)
    if pause_until(tick_run, github_pause(main)):
        return PassEnd(True, left)
    if not settings.auto_sync:
        # No PR is one to sync, so no wait on a recovery sync goes on.
        waits_end_but(main, RECOVERY_WAITS, (), ())
    elif done_listing is not None:
        # Without the listing no PR can be judged, so every such wait goes on.
        stopping = sync_detect(tick_run, readings, table, labels_check, status.queue)
        held_claims_record(tick_run, status, held, stopping, STANDING_CI_PHASE)
        if pause_until(tick_run, github_pause(main)):
            return PassEnd(True, left)
    count = len(held)
    flow_rows = flow_read(gh)
    ranked = flow_ranked(flow_rows, readings.breakages.known())
    status.issues_listed(flow_rows)
    status.flow_listed(ranked, flow_blocked(flow_rows))
    history_filled(tick_run, done_rows, flow_rows)
    pid = os.getpid()
    for issue, phase in ranked:
        sync = phase == STANDING_SYNC_PHASE
        # A sync request further down may still have a slot left.
        if count >= (settings.cap + settings.slots if sync else settings.cap):
            continue
        # A held claim is already in the count: the issue is passed over,
        # silently, with no read and no claim.
        if issue in held:
            continue
        # The wrapper an earlier tick of this clone started for the issue
        # may outlive its release: the issue waits for it, silently.
        if liveness.run_alive(main, issue, ap.env):
            status.session_ending(issue)
            continue
        # The listing may be served late: the issue itself is read, once,
        # before the claim. One no longer pickable, at another phase, or
        # with an open blocker holding it back, is skipped.
        try:
            row = gh.issue_flow_row(int(issue))
        except GhFailed as failed:
            die("could not read issue #%s: %s" % (issue, gh_reason(failed.stderr)))
        standing = startable_standing(row)
        if standing is None or standing.session_phase() != phase:
            status.passed_over(issue)
            continue
        if phase == "review" and review_held(gh, readings, issue):
            status.review_held(issue)
            if pause_until(tick_run, github_pause(main)):
                return PassEnd(True, left)
            continue
        # Before the claim: a check that dies leaves no claim held.
        labels_check()
        claim = claim_now(tick_run, issue, phase)
        code, reason = standing_claim(gh, claim)
        if code == 2:
            status.passed_over(issue)
            continue
        if code:
            die("could not claim issue #%s: %s - the tick stops" % (issue, reason))
        liveness.tick_begin(main, issue, pid, ap.env)
        count += 1
        claim_kept = pickup(tick_run, issue, standing, status.queue)
        if claim_kept:
            status.claim_taken(claim)
        if pause_until(tick_run, github_pause(main)):
            # A pickup that met the limit gave its claim back: the issue is
            # still next, held back by the pause.
            return PassEnd(True, left)
        status.passed_over(issue)
    return PassEnd(False, left)


# --- run ------------------------------------------------------------------------

# The tools a headless phase session gets: those the plugin's skills and
# agents use.
AUTOPILOT_TOOLS = "Agent,Skill,Bash,Read,Edit,Write,Grep,Glob,SendMessage"
# Its system prompt addition: it is told it is headless, as print mode turns
# AskUserQuestion off and a question asked in chat is never answered.
AUTOPILOT_SYSTEM_PROMPT = (
    "You are a headless orchestrator autopilot session: no human reads this conversation, and"
    " no tool asks one. Never end your turn on a question. Where a skill offers an autopilot"
    " branch (`orch.sh autopilot active` exits 0, which it does in this session), take that"
    " branch. Where a decision truly needs the human, post it with `orch.sh autopilot ask"
    " <phase> <file>` and stop. When an `orch:` message says the GitHub API rate limit was"
    " reached, end your turn at once: do not retry or wait, the watcher picks the work up after"
    " the reset.")
# Its settings: no bundled skills, and no plugin-authoring, a built-in plugin
# that disableBundledSkills leaves listed.
AUTOPILOT_SETTINGS = '{"disableBundledSkills":true,"enabledPlugins":{"plugin-authoring@builtin":false}}'
# How long, in ms, print mode waits for background tasks after a session's
# last turn: a ticket subagent outlives its 10-minute default, and a finite
# ceiling (2 hours) still ends a hung session, which then goes through the
# existing failure handling. Not 0: nothing else limits a session, so a hung
# subagent would hold its claim forever. The Session log module's
# JUST_PASSED_WINDOW must stay longer than this wait.
AUTOPILOT_BG_WAIT_MS = 7200000
# The prompts of a phase session and of a sync request's session.
PHASE_PROMPT = ("Run the orchestrator:orch-flow skill's Next phase in this checkout: do the phase"
                " it names, and stop when the phase is finished.")
SYNC_PROMPT = ("Run the orchestrator:orch-sync skill's autopilot branch in this checkout: sync the"
               " branch with its base, and stop when the sync is finished.")

AUTOPILOT_STOP_ATTEMPTS = 3
AUTOPILOT_BACKSTOP_PREFIX = ("autopilot run: the stop chain failed after %d attempts - "
                             % AUTOPILOT_STOP_ATTEMPTS)
# What the closing clause of a backstop line says of a run that started no
# session, which stale cleanup reads there (dead_session).
NO_SESSION_RAN = "no session ran"


def mode_require(ap: Autopilot) -> str:
    """The permission mode, dying, naming the key and its remedy, when none
    is set - bash autopilot_mode_require."""
    mode, source = ap.setting("permission-mode")
    if source == "unset":
        die("%spermission-mode is not set - choose how headless sessions run (git config"
            " %spermission-mode <%s>)" % (SETTING_PREFIX, SETTING_PREFIX, "|".join(AUTOPILOT_MODES)))
    return mode


def recorded_of(side: str, key: str) -> str:
    """<key>'s value in the flow state of the side checkout <side>; dies
    when it cannot be read - bash autopilot_read_die."""
    values = flow_state_get_many(flow_state_file(side), [key])
    if values is None:
        die("could not read the recorded %s of %s - state.json cannot be read" % (key, side))
    return values[key]


def stop_attempts(tick_run: TickRun, issue: str, log: str, closing: str,
                  transition: Callable[..., None]) -> int:
    """The wrapper's stop chain: <transition>, given the issue's Chain, run
    up to AUTOPILOT_STOP_ATTEMPTS times, a death ending only the attempt;
    the claim and the run record are kept throughout. The attempts share one
    landed record, so each resumes from the first write that did not land.
    Before the second and third it waits for a GitHub pause when one holds,
    else 60, then 300 seconds (github_pause_wait). 0 when an attempt landed;
    when the last fails, 1, one backstop line written to <log> - the stop's
    kind and first line, the chain's noted stop read through
    Chain.noted_stop before the record is removed (kind "stop" and "no stop
    text was built" when it notes none), and <closing>, the clause that
    ends it - for stale cleanup to quote. Every Chain is built on the run's one gh adapter. That
    wait runs outside the attempts, so a GitHub pause file that exists but
    cannot be read dies `could not read <path>` there, ending the run with
    the claim held and no backstop line written."""
    try:
        handle, record = tempfile.mkstemp()
        os.close(handle)
    except OSError:
        die("could not create a temp file for the stop chain's state")
    try:
        for attempt in range(1, AUTOPILOT_STOP_ATTEMPTS + 1):
            if attempt > 1:
                github_pause_wait(tick_run, 60 if attempt == 2 else 300)
            chain = Chain(tick_run.gh, issue, state_file=record)
            if subshell(lambda: transition(chain)) == 0:
                return 0
        noted = Chain(tick_run.gh, issue, state_file=record).noted_stop()
    finally:
        rm_f(record)
    kind, first = noted or ("stop", "no stop text was built")
    log_append(log, "%s%s: %s; %s\n" % (AUTOPILOT_BACKSTOP_PREFIX, kind, first, closing))
    return 1


def claim_release_only(tick_run: TickRun, issue: str, fallback: str, closing: str) -> None:
    """The claim release after a read that met a GitHub limit, no session
    having run. The log is named by the claim's own phase, else <fallback>.
    It waits out the GitHub pause, then releases the claim through
    stop_attempts with <closing> ending its backstop line; the chain's
    failure is ignored. A GitHub pause file that exists but cannot be read
    dies `could not read <path>` in either wait (github_pause_wait), the
    claim left held and no backstop line written."""
    ap = tick_run.ap
    claims, _ = claims_read(tick_run.gh)
    claim = claim_of(claims or [], issue)
    phase = claim.phase if claim is not None and claim.phase else fallback
    log = liveness.log_path(tick_run.main, issue, phase, ap.clock)
    github_pause_wait(tick_run)
    stop_attempts(tick_run, issue, log, closing, standing_claim_release)


def review_budget_record(ap: Autopilot, gh, side: str) -> None:
    """Records the plan's Budget as the side checkout <side>'s review
    budget: the plan read through the gh adapter <gh> for that checkout's
    issue, as `autopilot budget` run there reads it, already checked as 1 or
    more, then written with `state set`'s refusals of no flow and of a failed
    write. Dies with the step's own reason."""
    budget = plan_number(ap, gh, side, "Budget")
    state_file = flow_state_file(side)
    require_state_exists(state_file, ap.env)
    state_write_many(state_file, {"budget": budget}, ap.clock)


def pools_read(gh) -> List[Pool]:
    """GitHub's core and graphql pools as Pool records - the one quiet
    read, never retried nor handled; none when it fails or is empty."""
    try:
        answer = gh.limits.pools()
    except GhFailed:
        return []
    return pools_parse(answer)


def github_usage(before: List[Pool], after: List[Pool]) -> Optional[str]:
    """The change in core and graphql usage from the Pool records <before>
    to those <after> as one line, "core <n>, graphql <m>"; None when either
    read failed or names no such pool. A pool that reset meanwhile counts
    as no usage."""

    def used(pools: List[Pool], name: str) -> Optional[int]:
        for pool in pools:
            if pool.name == name:
                return pool.limit - pool.remaining
        return None

    parts = []
    for name in POOL_NAMES:
        was, now = used(before, name), used(after, name)
        if was is None or now is None:
            return None
        parts.append("%s %d" % (name, max(0, now - was)))
    return ", ".join(parts)


def child_start(ap: Autopilot, argv: List[str], **how) -> Tuple[Optional[Any], int]:
    """<argv> started through the process starter: the child and 0, or None
    and the shell's status for a command it could not start - 127 when it
    cannot be found, 126 when it cannot be run."""
    try:
        return ap.starter(argv, **how), 0
    except FileNotFoundError:
        return None, 127
    except OSError:
        return None, 126


def started(ap: Autopilot, argv: List[str], **how) -> int:
    """<argv> started through the process starter (child_start) and waited
    for: its exit status as the shell reports it - its exit code, 128 plus
    the signal that killed it, and 127, or 126, when it cannot be started."""
    child, status = child_start(ap, argv, **how)
    if child is None:
        return status
    return exit_status(child.wait())


def unrecorded_text(main: str, ended: history.HistoryLine, reason: str) -> str:
    """The warning that the session <ended> could not be added to the
    history file under <main>, for <reason>."""
    return "could not add issue #%d's session to the history file %s: %s" % (
        ended.issue, history.history_path(main), reason)


def released_result(standing: Standing, phase: str) -> str:
    """The result of a session of <phase> that released its claim, from its
    issue's <standing> after it. A sync's: failed with needs-human added
    and orch:sync kept (sync-fail), asked with needs-human in orch:sync's
    place (its dropped-intent stop). A phase's: finished once the issue
    stands at a later phase, whatever that phase's session did since; at
    its own phase still, asked with needs-human on, and else to go on in
    another session. Unknown at an earlier phase or at none, where the
    labels were moved by another hand."""
    if phase == STANDING_SYNC_PHASE:
        if standing.sync:
            return history.FAILED if standing.human else history.CONTINUES
        return history.ASKED if standing.human else history.FINISHED
    current = standing.phase or ("done" if standing.is_done() else "")
    if phase not in PHASES or current not in PHASES:
        return history.UNKNOWN
    if current == phase:
        return history.ASKED if standing.human else history.CONTINUES
    later = PHASES.index(current) > PHASES.index(phase)
    return history.FINISHED if later else history.UNKNOWN


def session_result(tick_run: TickRun, ended: history.HistoryLine, outcome: str, log: str) -> str:
    """The result of the session <ended> tells of, whose end was <outcome>:
    a failure or a limit stop is told by the outcome alone, a released claim
    by one read of the issue. A read that fails gives an unknown result,
    warned about and noted in the session log <log>."""
    if outcome != "released":
        return history.FAILED if outcome == "failure" else history.LIMITED
    standing, reason = standing_read(tick_run.gh, ended.issue)
    if standing is None:
        log_warn(log, "autopilot run: could not read issue #%d: %s - the session's result in the"
                      " history file is unknown" % (ended.issue, reason))
        return history.UNKNOWN
    return released_result(standing, ended.phase)


def session_recorded(tick_run: TickRun, ended: history.HistoryLine, log: str) -> None:
    """Adds the ended session <ended> to the history file. A line that
    cannot be written is warned about, noted in the session log <log>, and
    changes nothing else."""
    reason = history.history_add(tick_run.main, ended, tick_run.ap.sleep)
    if reason:
        log_warn(log, "autopilot run: " + unrecorded_text(tick_run.main, ended, reason))


def session_end(tick_run: TickRun, issue: str, phase: str, log: str, rc: int, mine,
                ended: Optional[history.HistoryLine]) -> int:
    """What a run does once its session has exited <rc>, bash
    autopilot_session_end: the claim <mine> held before the session, still
    held (or, with none before, any claim now), decides a stop; a released
    one is no stop, only a note. The limit pause is the reset the session
    named, or one hour on; the early pause is the five-hour window's
    resetsAt when its utilization is 0.9 or more, whatever the outcome; the
    usage pause file is extended once, with the later. A hit file naming a
    reset, with no usage limit, is a GitHub limit stop extending the GitHub
    pause. Any other failure stop shows the session's final reply, when it
    gave one, as a code span. Every stop goes through stop_attempts: 1 when
    the chain gives up, the claim held. Dies, before any write, when the claims cannot be
    read, or `could not read <path>` when a hit file that exists cannot be
    read (liveness.hit_take), the hit file kept, no pause written and no
    stop posted. <ended>, the session's history line with its result still
    unknown (None when no session was started), is added to the history file
    with its result (session_result) before the stop, and as it is before
    such a death."""
    ap, main = tick_run.ap, tick_run.main
    try:
        claim = claim_of(claims_read_or_die(tick_run.gh), issue)
        hit_epoch = iso_epoch(liveness.hit_take(main, issue)) or 0
    except SystemExit:
        # How the session ended cannot be told: <ended> says so.
        if ended is not None:
            session_recorded(tick_run, ended, log)
        raise
    held = claim is not None and (mine is None or claim == mine)
    now = ap.clock()
    said = session_log_read(log, now)
    outcome, limit = "failure", None
    if not held:
        outcome = "released"
    elif said.limited:
        outcome, limit = "limited", said.reset if said.reset is not None else int(now) + 3600
    elif hit_epoch > 0:
        outcome = "github"
    # One write: the later of the two pauses.
    pause = said.early
    if limit is not None and (pause is None or limit > pause):
        pause = limit
    if pause is not None:
        usage_pause(main).extend(pause, now, log)
    if outcome == "github":
        github_pause(main).extend(hit_epoch, now, log)
    if ended is not None:
        result = session_result(tick_run, ended, outcome, log)
        session_recorded(tick_run, ended._replace(result=result), log)
    closing = "the session exited with code %d" % rc
    if outcome == "released":
        note = "autopilot run: issue #%s's session exited %d with its claim released" % (issue, rc)
        stdout_write(note + "\n")
        log_append(log, note + "\n")
        return 0
    if outcome == "limited":
        reset = epoch_iso(said.reset) if said.reset is not None else ""
        return stop_attempts(tick_run, issue, log, closing, lambda chain: standing_limit_stop(
            chain, phase, reset, epoch_iso(limit), rc, log))
    if outcome == "github":
        # A hit file from before the write cap may name a reset past the
        # hour: the stop names the capped reset the extend asked put to
        # record, which a later reset already in the file or a failed
        # write may leave the file not holding.
        shown = epoch_iso(github_pause(main).cap(hit_epoch, now))
        return stop_attempts(tick_run, issue, log, closing, lambda chain: standing_limit_stop(
            chain, phase, shown, shown, rc, log, "github"))
    detail = closing + "; "
    if said.reply:
        detail += "it ended on: %s; " % code_span(said.reply)
    # The backstop line alone says that the launcher could not be started.
    ending = closing if ended is not None else "%s; %s" % (closing, NO_SESSION_RAN)
    return stop_attempts(tick_run, issue, log, ending, lambda chain: standing_stop(
        chain, "failure", phase, detail + "log: " + code_span(log)))


def run_verb(ap: Autopilot, issue: str) -> int:
    """`autopilot run <issue>`: the session wrapper a tick starts. Runs the
    headless session in the issue's side checkout, its output in the session
    log, under a run record made before the start-up read and removed on
    exit while it still names this run; then stops the session's
    verification runs, writes the GitHub usage line and hands over to
    session_end. A start-up read, or a first-loop review's budget record,
    that met a GitHub limit only releases the claim; a GitHub pause file
    that exists but cannot be read dies `could not read <path>` at that
    check (github_paused), the claim left held."""
    if not plain_number(issue):
        die("issue must be a plain issue number, got: " + issue)
    issue = canonical_number(issue)
    mode = mode_require(ap)
    main = main_checkout_or_die(ap.git)
    side = side_checkout_for_issue(ap.git, issue)
    if side is None:
        die("no side checkout records issue #" + issue)
    recorded = recorded_of(side, "phase")
    # Marked before the start-up read: a GitHub limit it meets writes the
    # pause. Exported to every child.
    ap.env["ORCH_AUTOPILOT_RUN"] = "1"  # type: ignore[index]
    pid = os.getpid()
    # The run record is made once, before the start-up read, so stale
    # cleanup sees a live session throughout.
    if not liveness.run_begin(main, issue, pid, ap.env):
        return 1
    tick_run = tick_run_of(ap, main)
    try:
        return run_session(tick_run, side, issue, recorded, mode)
    finally:
        liveness.run_end(main, issue, pid, ap.env)


def run_session(tick_run: TickRun, side: str, issue: str, recorded: str, mode: str) -> int:
    """run_verb's part under the run record."""
    ap, main, gh = tick_run.ap, tick_run.main, tick_run.gh
    try:
        state, labels, title = gh.issue_state_labels_title(int(issue))
    except GhFailed as failed:
        # A read that met a GitHub limit (a pause holds once it has failed)
        # runs no session and makes no stop: only the claim is released.
        if github_paused(tick_run):
            claim_release_only(tick_run, issue, recorded,
                               NO_SESSION_RAN + ": the start-up read met a GitHub limit")
            return 0
        gh_die("read issue #" + issue, gh_reason(failed.stderr))
    standing = standing_of(state, labels)
    prompt, phase = PHASE_PROMPT, recorded
    # A sync request is told by orch:sync on a done issue; its phase word is
    # sync.
    if recorded == "done" and standing.is_sync():
        prompt, phase = SYNC_PROMPT, standing.session_phase()
    hit = liveness.hit_path(main, issue)
    # The claim this run was started for: a session that releases it may
    # exit after the next phase's claim is made, and that one is not this
    # run's to fail.
    mine = claim_of(claims_read_or_die(gh), issue)
    log = liveness.log_path(main, issue, phase, ap.clock)
    if phase == "review" and recorded_of(side, "iteration") == "0":
        # A first-loop review session is not asked its budget: the plan's is
        # recorded, over any left by a loop before a redo.
        _, err, code = capture(lambda: review_budget_record(ap, gh, side))
        if code:
            if github_paused(tick_run):
                claim_release_only(tick_run, issue, phase, NO_SESSION_RAN + ": the first-loop"
                                   " review's budget record met a GitHub limit")
                return 0
            detail = ("could not record the plan's Budget as the review budget: "
                      + code_span(step_reason(err)))
            stop_attempts(tick_run, issue, log, NO_SESSION_RAN, lambda chain: standing_stop(
                chain, "failure", "review", detail))
            return 0
        stderr_write(err)
    flags: List[str] = []
    for name in ("model", "effort"):
        value, source = ap.setting(name)
        if source != "unset" and value != "inherit":
            flags += ["--" + name, value]
    before = pools_read(gh)
    launcher = ap.env.get("ORCH_AUTOPILOT_LAUNCHER", "") or "claude"
    session_env = dict(ap.env, ORCH_AUTOPILOT="1", ORCH_AUTOPILOT_HIT_FILE=hit,
                       CLAUDE_CODE_DISABLE_EXPLORE_PLAN_AGENTS="1",
                       CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=str(AUTOPILOT_BG_WAIT_MS))
    argv = [launcher, "-p", prompt, "--permission-mode", mode, *flags,
            "--tools", AUTOPILOT_TOOLS, "--settings", AUTOPILOT_SETTINGS,
            "--strict-mcp-config", "--exclude-dynamic-system-prompt-sections",
            "--append-system-prompt", AUTOPILOT_SYSTEM_PROMPT,
            "--output-format", "stream-json", "--verbose"]
    session = None
    try:
        with open(log, "wb") as out:
            session, rc = child_start(ap, argv, cwd=side, env=session_env,
                                      stdin=subprocess.DEVNULL, stdout=out,
                                      stderr=subprocess.STDOUT)
            if session is not None:
                rc = exit_status(session.wait())
    except OSError:
        # A log that cannot be opened counts as exit code 1 with no session
        # started; an error once one has started, as exit code 1 of that session.
        rc = 1
    ended = None
    if session is not None:
        ended = history.HistoryLine(int(issue), title, phase, liveness.log_start(log),
                                    int(ap.clock()), history.UNKNOWN)
    # The session's verification runs end with it. A child process, so a
    # failing stop, whatever its cause (a group surviving KILL is one), never
    # ends this wrapper; a failed stop is a line in the log and changes nothing else.
    try:
        with open(log, "ab") as err_log:
            stopped = started(ap, [orch_sh(), "verification", "stop", side], cwd=side,
                              env=ap.env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=err_log)
    except OSError:
        stopped = 1
    if stopped != 0:
        log_append(log, "autopilot run: could not stop every verification run of %s\n" % side)
    usage = github_usage(before, pools_read(gh) if before else [])
    if usage is not None:
        log_append(log, "autopilot run: GitHub API usage this session: %s\n" % usage)
    return session_end(tick_run, issue, phase, log, rc, mine, ended)


# Each verb that takes a fixed number of arguments: that number, what its
# usage line names after the verb, and the function called with the run and
# its arguments.
VERBS: Mapping[str, Tuple[int, str, Callable[..., int]]] = {
    "settings": (0, "", settings_verb),
    "show": (0, "", show_verb),
    "active": (0, "", active_verb),
    "rounds": (0, "", lambda ap: plan_value(ap, "Rounds")),
    "budget": (0, "", lambda ap: plan_value(ap, "Budget")),
    "start": (2, " <issue> <plan-file>", start_verb),
    "run": (1, " <issue>", run_verb),
    "questions": (0, "", questions_verb),
    "reply": (2, " <issue> <file>", reply_verb),
    "resume": (1, " <issue>", resume_verb),
    "sync": (1, " <issue>", sync_verb),
    "sync-finish": (0, "", sync_finish_verb),
    "sync-dropped": (1, " <file>", sync_dropped_verb),
    "sync-fail": (1, " <reason>", sync_fail_verb),
    "reenter": (2, " <phase> <file>", reenter_verb),
    "ask": (2, " <phase> <file>", ask_verb),
    "answer": (2, " <phase> <file>", answer_verb),
}


def run(
    argv: List[str],
    context: RunContext,
    gh=None,
    clock: Callable[[], float] = time.time,
    starter: Callable[..., object] = subprocess.Popen,
    sleep: Callable[[float], None] = time.sleep,
    wakeup: Callable[[], Wakeup] = Wakeup,
) -> int:
    """`orch.sh autopilot <op> [<arg>...]` in the run's context <context>:
    the real gh adapter, the system clock and its sleep, subprocess.Popen as
    the process starter and orch.wakeup's Wakeup as the signal-safe wait the
    watch arms, unless a test hands in others."""
    env = context.env
    pin = RepoPin(env, context.git)
    ap = Autopilot(context.root, context.git, env, pin, adapter_of(gh, env, pin), clock, starter,
                   sleep, wakeup)
    return dispatch(ap, argv[0] if argv else "", argv[1:])
