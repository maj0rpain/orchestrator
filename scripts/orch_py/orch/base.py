"""The base concept's module and the base noun (ADR-0067), holding the
default-branch lookup, the base branch in effect now, as base_branch_into
reads it, and the base a branch belongs to, its recorded base read off the
branch's record in the Branch record module, which alone spells the base
and base-SHA keys and writes them - the default-branch noun,
`orch.sh default-branch [--sha]`, run_default_branch, beside the lookup it
prints, and the base noun's run: `base set` (its --flow form included),
`base show` and `base clear`, with the base note, require_on_origin's checks,
a valid branch name and then origin's answer, which both `base set` forms
reach, and every usage line, unknown-op line and message of the bash noun,
its bash body gone - and CheckoutRun, one noun run on a checkout, as the
branch noun, the pr noun and review-pass carry it: the lookup's adapters, the
checkout's handle and the environment. orch.sh hands both nouns to the
package. The base noun reads the Flow state module, which imports this one
for its readers, so its verbs import it when they run.

GitHub is asked first, and only when the repo pin resolves: origin/HEAD is a
local pointer frozen at clone time, which in a clone taken while a feature
branch was checked out names that branch. It is the fallback for a repo gh
cannot answer for, and the literal guess main the last. Each candidate counts
only when it is a valid branch name, so noise in gh's answer - or a failed
gh call - falls through to the next (#465). The lookup and every reader on it
take its adapters whole, as one LookupAdapters - the gh adapter, made only
when GitHub is asked, the git adapter and the repo pin - never the three
loose. The carrier keeps the lookup's answer: the first lookup on it works
the default branch out, and every later one on it answers what that one
found, GitHub never asked again and no name checked or origin/HEAD read
again, a failed or unusable GitHub answer included. A carrier lives for one
run, so no answer outlives it. A run that removes the checkout it started in
goes on through the carrier's twin (LookupAdapters.twin), bound at a checkout
that outlives the removal and sharing the kept answer.
"""
from __future__ import annotations

import os
from typing import Any, Callable, List, Mapping, NamedTuple

from orch.branch_record import BranchRecord, branch_record
from orch.common import die, stdout_write
from orch.gh import GhFailed, adapter_of
from orch.git import exit_on_failure
from orch.git_helpers import config_value_or_die
from orch.host import flow_cmd
from orch.repo import RepoPin

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.checkout import BoundCheckout
    from orch.cli import RunContext

# The sources the lookup answers from, named as the bash lookup named them.
GITHUB = "github"
ORIGIN_HEAD = "origin-head"
FALLBACK = "fallback"


class DefaultBranch(NamedTuple):
    """The default branch's name, and the source it came from: github,
    origin-head or fallback."""

    name: str
    source: str


class LookupAdapters:
    """The default-branch lookup's adapters, carried whole through it and
    every reader on it: the gh adapter's maker <gh_of>, memoised, so it makes
    the adapter at the first gh() call and answers that one from then on, the
    git adapter <git> and the repo pin <pin>. The lookup's own git reads, the
    name checks and origin/HEAD, go through <git>, where it is bound; origin's
    URL goes through the pin's own adapter. The carrier is the lookup's
    memo too: through kept_default it keeps the DefaultBranch its first
    default_branch call answered, empty when made, and every later call on
    it, or on a twin of it, answers that."""

    def __init__(self, gh_of: Callable[[], Any], git, pin) -> None:
        self._gh_of = gh_of
        self.git = git
        self.pin = pin
        # The kept default branch, empty until one is kept: a list, so a twin
        # holds the same one.
        self._kept: List[DefaultBranch] = []

    @classmethod
    def of(cls, gh, git, env: Mapping[str, str], pin=None) -> "LookupAdapters":
        """A noun's carrier: the gh adapter <gh> when one was handed in,
        else one made from <env> at the first gh() call (adapter_of); the git
        adapter <git>; the repo pin <pin>, else one on <git>'s origin under
        <env>."""
        made_pin = RepoPin(env, git) if pin is None else pin
        return cls(adapter_of(gh, env, made_pin), git, made_pin)

    def twin(self, git) -> "LookupAdapters":
        """This carrier with its git reads through the git adapter <git>
        instead: it shares the gh adapter's maker, the repo pin, never remade,
        and the kept default branch, so a default either one keeps is the one
        both answer. The pin still reads origin's URL through the adapter it
        was made on, so a caller about to remove that adapter's directory
        resolves the pin first."""
        twin = LookupAdapters(self._gh_of, git, self.pin)
        twin._kept = self._kept
        return twin

    def gh(self) -> Any:
        """The gh adapter, as the memoised maker answers it: made at the
        first call, the same one at every later call."""
        return self._gh_of()

    def kept_default(self, work: Callable[[], DefaultBranch]) -> DefaultBranch:
        """The kept default branch: <work>'s answer, <work> called only
        while none is kept, and kept from then on."""
        if not self._kept:
            self._kept.append(work())
        return self._kept[0]


class CheckoutRun(NamedTuple):
    """One noun run on a checkout, as the branch noun, the pr noun and
    review-pass carry it: adapters, the default-branch lookup's
    (LookupAdapters) - the gh adapter's memoised maker, the run context's git
    adapter, the repo pin and the default branch's memo; checkout, the handle
    (BoundCheckout) of the run context's root; and env, the environment."""

    adapters: LookupAdapters
    checkout: BoundCheckout
    env: Mapping[str, str]

    @classmethod
    def of(cls, context: RunContext, gh, pin=None) -> "CheckoutRun":
        """The run of <context>: the lookup's adapters on the gh adapter
        <gh> and the repo pin <pin> (LookupAdapters.of makes either when none
        is handed in), the handle of the context's root and its environment.
        The checkout module is imported here, as the run starts, so the
        modules that import this one on every run never load it."""
        from orch.checkout import BoundCheckout
        return cls(LookupAdapters.of(gh, context.git, context.env, pin),
                   BoundCheckout.of(context), context.env)

    @property
    def git(self):
        """The git adapter the lookup's adapters hold."""
        return self.adapters.git


def default_branch(adapters: LookupAdapters) -> DefaultBranch:
    """The default branch: GitHub's answer, asked only when the repo pin
    resolves - the gh adapter made only then - when it is a valid branch
    name; else the branch origin/HEAD names in the checkout the git adapter
    reads; else main, all read through <adapters>. Never fails: a failed gh
    call falls through, silently. Worked out once per carrier: the carrier
    <adapters> keeps the answer, and every later call on it answers that."""
    return adapters.kept_default(lambda: _looked_up(adapters))


def _looked_up(adapters: LookupAdapters) -> DefaultBranch:
    """The default branch as default_branch works it out, unmemoised, read
    through <adapters>."""
    git = adapters.git
    repo = adapters.pin.resolve()
    if repo is not None:
        try:
            answer = adapters.gh().repo_default_branch(repo.name)
        except GhFailed:
            answer = ""
        if answer and git.is_branch_name(answer):
            return DefaultBranch(answer, GITHUB)
    return default_branch_local(git)


def default_branch_local(git) -> DefaultBranch:
    """The default branch without asking GitHub, the lookup's local
    fallback: the branch origin/HEAD names in the checkout <git> reads, else
    main."""
    head = git.origin_head_branch()
    if head and git.is_branch_name(head):
        return DefaultBranch(head, ORIGIN_HEAD)
    return DefaultBranch("main", FALLBACK)


def base_setting(git) -> str:
    """The checkout's orchestrator.base setting; empty when it is unset.
    Dies with `cannot read git config` where git cannot read the config
    (config_value_or_die), so every reader of the base in effect refuses
    rather than take the default branch."""
    return config_value_or_die(git, "orchestrator.base") or ""


def base_in_effect(setting: Callable[[], str], default: Callable[[], str]) -> str:
    """The base branch in effect now: the base setting the callable
    <setting> answers, else the default branch the callable <default>
    answers, asked only when the setting is unset. The one home of that
    rule."""
    return setting() or default()


def base_branch_into(adapters: LookupAdapters) -> str:
    """The base branch in effect now: base_in_effect, the default branch
    read by default_branch, through the lookup's adapters <adapters> - the
    gh adapter made only when the base setting is unset. Dies where git
    cannot read the config (base_setting); a failed default-branch read
    falls through to its fallback, never failing."""
    return base_in_effect(lambda: base_setting(adapters.git), lambda: default_branch(adapters).name)


def base_of_record(record: BranchRecord, in_effect: Callable[[], str]) -> str:
    """The base branch the branch of <record>, a record already read,
    belongs to: the base it records, else the base branch in effect now,
    which the callable <in_effect> answers, asked only when no base is
    recorded. The one home of that rule."""
    return record.base if record.base is not None else in_effect()


def recorded_base_into(adapters: LookupAdapters, branch: str) -> str:
    """The base branch <branch> belongs to: base_of_record over its record,
    else base_branch_into, through the lookup's adapters <adapters> - the
    gh adapter made only when neither a recorded base nor the base setting
    answers. Dies with `cannot read local git config` where git cannot read
    the local config that records the base (branch_record), and, when
    <branch> records no base, with `cannot read git config` where git
    cannot read any scope of the config (base_setting)."""
    return base_of_record(branch_record(adapters.git, branch),
                          lambda: base_branch_into(adapters))


def run_default_branch(argv: List[str], context: RunContext, gh=None, pin=None) -> int:
    """`orch.sh default-branch [--sha]` in the run's context <context>: the
    default branch's name, or with --sha the default SHA - the full SHA of
    refs/remotes/origin/<default> as it stands. --sha never fetches: finding
    triage reads it right after its scan's fetch set that ref, so it names
    the remote tip the scan used. The real gh adapter unless a test hands in
    another."""
    git = context.git
    if argv and argv != ["--sha"]:
        die("usage: orch.sh default-branch [--sha]")
    default = default_branch(LookupAdapters.of(gh, git, context.env, pin)).name
    if not argv:
        stdout_write(default + "\n")
        return 0
    ref = "refs/remotes/origin/" + default
    sha = git.resolve_commit(ref)
    if sha is None:
        die("no %s - fetch the default branch first" % ref)
    stdout_write(sha + "\n")
    return 0


# The base noun's verbs.
OPS = "set|show|clear"


def run(argv: List[str], context: RunContext, gh=None, pin=None) -> int:
    """`orch.sh base <op>` in the run's context <context>: the real gh
    adapter unless a test hands in another. set is the one op reading the
    flow at the context's root. show and clear read the base setting once,
    clear after its unset, for the base note; where git cannot read the
    config they die instead, so `base clear` keeps its unset and then
    refuses."""
    git, env = context.git, context.env
    op, rest = (argv[0], argv[1:]) if argv else ("", [])
    adapters = LookupAdapters.of(gh, git, env, pin)
    if op == "set":
        return set_verb(rest, adapters, context.root, env)
    if op == "show":
        if rest:
            die("usage: orch.sh base show")
    elif op == "clear":
        if rest:
            die("usage: orch.sh base clear")
        exit_on_failure(git.config_unset("local", "orchestrator.base"))
    else:
        die("unknown base op: %s (want %s)" % (op or "<none>", OPS))
    base_note(base_setting(git), lambda: default_branch(adapters).name)
    return 0


def base_note(setting: str, default: Callable[[], str]) -> None:
    """Prints the base note, "<base> (<source>)", from the base setting's
    value <setting>, empty when it is unset: the base branch in effect now
    (base_in_effect, <default> answering the default branch), its source
    `set` when the setting is set, else `default`."""
    source = "set" if setting else "default"
    stdout_write("%s (%s)\n" % (base_in_effect(lambda: setting, default), source))


SET_USAGE = "usage: orch.sh base set <branch> [--flow]"


def set_verb(argv: List[str], adapters: LookupAdapters, root: str,
             env: Mapping[str, str]) -> int:
    """`base set <branch> [--flow]`, --flow before or after the one branch
    name, anything else a usage error. Plain, it sets the checkout's base
    setting once require_on_origin finds the name a valid branch name and
    origin has the branch, unsetting it instead when the branch is the
    default branch GitHub or origin/HEAD named - storing that would pin
    today's default and outlive a rename of it - but never on the main
    fallback, a guess rather than the default's name. It prints the base
    note, then, beside an active flow whose own base differs from the base
    now in effect, says the flow keeps it: the setting reaches only flows
    started after it. A write or unset git refuses ends the run with git's
    status and stderr, before either note. The base setting is read once,
    after that write or unset, for both notes; where git cannot read the
    config it dies instead, so plain `base set` keeps its write and then
    refuses. An existing state file is read once, before the name is
    checked and origin asked, which doubles as its readability check. An
    invalid name writes nothing and asks origin nothing. The default branch
    is read at most once, through the lookup's adapters <adapters>."""
    from orch.flow_state import STATE_UNREADABLE_MSG, flow_state_file, flow_state_get_many
    branch, flow = "", False
    for arg in argv:
        if arg == "--flow" and not flow:
            flow = True
        elif not branch and arg != "--flow":
            branch = arg
        else:
            die(SET_USAGE)
    if not branch:
        die(SET_USAGE)
    git = adapters.git
    state_file = flow_state_file(root)
    if flow:
        return set_flow(branch, git, state_file, env)
    state = {"phase": "done", "base": "", "slug": ""}
    if os.path.isfile(state_file):
        state = flow_state_get_many(state_file, ("phase", "base", "slug"))
        if state is None:
            die(STATE_UNREADABLE_MSG)
    require_on_origin(git, branch)
    found = default_branch(adapters)
    if branch == found.name and found.source != FALLBACK:
        failure = git.config_unset("local", "orchestrator.base")
    else:
        failure = git.config_set("local", "orchestrator.base", branch)
    exit_on_failure(failure)
    setting = base_setting(git)
    base_note(setting, lambda: found.name)
    if state["phase"] != "done":
        # The flow base fallback, over the run's one default-branch read.
        kept = state["base"] or found.name
        if kept != base_in_effect(lambda: setting, lambda: found.name):
            stdout_write("note: the active flow %s keeps its own base branch: %s\n"
                         % (state["slug"], kept))
    return 0


def require_on_origin(git, branch: str) -> None:
    """Dies unless <branch> is a valid branch name and origin then answers
    that it has it - the one check both `base set` and `base set --flow`
    make before writing anything. An invalid name is refused before origin
    is asked, so the refusal costs no network call."""
    if not git.is_branch_name(branch):
        die("%s is not a valid branch name - nothing was set" % branch)
    has = git.origin_has_branch(branch)
    if has is False:
        die("branch %s does not exist on origin - push it first, or check the name" % branch)
    if has is None:
        die("could not reach origin to check that branch %s exists - nothing was set" % branch)


def set_flow(branch: str, git, state_file: str, env: Mapping[str, str]) -> int:
    """`base set <branch> --flow`: records <branch> as the active flow's own
    base in <state_file>, literally, the default branch's own name included -
    a flow's base is pinned, unlike the checkout setting. A flow's base is
    fixed when init seeds it, so its fork point and PR target cannot move
    under it; this is the one exception, the explicit correction, allowed
    only while the flow has no branch - before it first branches, or after a
    redo retires that branch. The checks run in a fixed order, the first that
    fails reported and nothing written unless all pass: a flow to correct,
    its state readable, the flow not done, no branch, then require_on_origin's
    two: a valid branch name, origin's answer that it has it."""
    from orch.flow_state import STATE_UNREADABLE_MSG, flow_state_get_many, state_write_many
    if not os.path.isfile(state_file):
        die("no active flow - nothing was set")
    state = flow_state_get_many(state_file, ("branch", "slug", "phase"))
    if state is None:
        die(STATE_UNREADABLE_MSG)
    if state["phase"] == "done":
        die("no active flow - nothing was set")
    if state["branch"]:
        held = "flow %s already has branch %s - its base can " % (state["slug"], state["branch"])
        if state["phase"] == "review":
            die(held + "change again once %s retires it" % flow_cmd(env, "redo"))
        die(held + "no longer change; abort to start again on another base")
    require_on_origin(git, branch)
    state_write_many(state_file, {"base": branch})
    stdout_write("%s (flow)\n" % branch)
    return 0
