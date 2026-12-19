"""orch.sh's agent noun (ADR-0067): per-role agent settings stored in git
config for Claude Code, Junie and Antigravity - model and reasoning effort on
Claude Code and Junie, a model tier alone on Antigravity - modeled per host
through an immutable data-driven HostSpec table, plus copy-sync of the
plugin's agents into each syncing host's copy directory: .junie/agents/ for
Junie (ADR-0052), carrying the role's setting, and .agents/agents/ for
Antigravity (ADR-0069), carrying Antigravity CLI tool names, mainAgent: false
and the role's tier, and the definition an Antigravity skill starts an
agent from when the session has no current copy of it. Every agent-only
host difference - setting kinds, copy fields, host-only doctor checks -
lives in that table's rows, keyed by the host constants, but for the one
host agent definition serves, DEFINITION_HOST; each host's display name is
the host table's (orch.host.HOSTS)."""
from __future__ import annotations

import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from orch.common import (
    die,
    lines_of,
    lines_print,
    mkdir_p_or_die,
    read_raw,
    rm_f_or_die,
    text_file_write,
    warn,
)
from orch.git import Git
from orch.git_helpers import config_scope_read_or_die, exclude_line
from orch.host import ANTIGRAVITY, CLAUDE, HOSTS, JUNIE, host_detect, known_host
from orch.markdown import frontmatter_end

# The verbs, in the unknown-op message's order.
OPS = "set|show|clear|get|definition|sync|roles"

# The roles, in the order show and roles print them. The list lives here alone.
AGENT_ROLES: Tuple[str, ...] = (
    "implementer",
    "lens",
    "reviewer",
    "fixer",
    "closer",
    "resolver",
    "auditor",
)

# The plugin agents' name shapes, as ordered (role, glob) pairs: the first glob
# a name matches gives its role. Each * reads as [a-z]+.
AGENT_NAME_SHAPES: Tuple[Tuple[str, str], ...] = (
    ("implementer", "orch-implementer"),
    ("lens", "orch-lens-*"),
    ("reviewer", "orch-reviewer-*"),
    ("fixer", "orch-fixer"),
    ("closer", "orch-closer"),
    ("resolver", "orch-resolver"),
    ("auditor", "orch-*-auditor"),
)

# Every kind of setting, in canonical order (model, then effort).
AGENT_KINDS: Tuple[str, ...] = ("model", "effort")

# The host meant when no --host flag names one.
AGENT_DEFAULT_HOST = CLAUDE

# The marker sync puts on the line right after a copy's opening ---, the same
# for every syncing host.
AGENT_COPY_MARKER = "# written by orch.sh agent sync"

# The Antigravity CLI name of each Claude Code tool a plugin agent's tools:
# list may name: the map's one definition, which agent sync translates
# through.
ANTIGRAVITY_TOOL_MAP: Mapping[str, str] = MappingProxyType({
    "Read": "read_file",
    "Edit": "edit_file",
    "Write": "write_file",
    "Grep": "grep_search",
    "Glob": "find_by_name",
    "Bash": "run_command",
})


@dataclass(frozen=True)
class KindRule:
    """Validation rule for one setting kind on one host: either an explicit
    tuple of allowed words, or a full-match regex pattern with its explanatory
    printf note (inherit is always allowed for pattern rules)."""

    allowed: Optional[Tuple[str, ...]] = None
    pattern: Optional[str] = None
    note: Optional[str] = None


# A syncing host's frontmatter writer: what agent sync writes for a plugin
# agent whose file holds the text, given the role's copy value per kind
# (an invalid or unset value already read as inherit). It raises
# UntranslatableAgentError when the host cannot take that agent as written.
CopyWriter = Callable[[str, Mapping[str, str]], str]


class UntranslatableAgentError(Exception):
    """A plugin agent a syncing host's writer cannot turn into a copy: its
    message says why, read after the agent's name, and its part names the
    part of the agent file to fix, read after "fix"."""

    def __init__(self, reason: str, part: str) -> None:
        super().__init__(reason)
        self.part = part


# A host-only doctor check: (cache, checkout root, HOME, records), appending
# its records in report order.
DoctorCheck = Callable[["ConfigCache", str, str, List[Tuple[str, str]]], None]


@dataclass(frozen=True)
class CopySpec:
    """The copy fields of a syncing host: its copy directory under the
    checkout root, the .git/info/exclude pattern that keeps the copies out of
    git, whether a role at inherit still gets copies, its frontmatter writer,
    whether its copies are planned in every checkout - by doctor's drift
    check, and by bare agent sync when the detected host syncs no copies -
    or, for bare sync there, only once the checkout opted into them, and the
    name of the host's CLI when that CLI reads its copy directory only when a
    session starts, else None: agent sync reports the copies it changes on
    such a host, and doctor's drift remedies name the new session it needs."""

    directory: str
    exclude: str
    at_inherit: bool
    writer: CopyWriter
    always_planned: bool
    session_start_cli: Optional[str]


@dataclass(frozen=True)
class HostSpec:
    """Immutable specification of one host's agent-only settings in the
    agent host table; its display name is its host row's name. Its setting
    kinds are the keys of its rules, in the order show and doctor print
    them. A host with copies is a syncing host."""

    key_prefix: str
    line_prefix: str
    clear_flag: str
    flag_host: bool
    rules: Mapping[str, KindRule]
    copies: Optional[CopySpec] = None
    doctor_check: Optional[DoctorCheck] = None

    @property
    def kinds(self) -> Tuple[str, ...]:
        return tuple(self.rules)

    @property
    def syncs_copies(self) -> bool:
        return self.copies is not None


# The agent host table, in the order agent show prints hosts: Claude Code,
# Junie and Antigravity. Every verb reads this table rather than branching on
# host names. The syncing rows' writers and Junie's doctor check are defined
# further down, so each is reached through a lambda that resolves it at call
# time.
HOST_SPECS: Mapping[str, HostSpec] = MappingProxyType({
    CLAUDE: HostSpec(
        key_prefix="orchestrator",
        line_prefix="",
        clear_flag="",
        flag_host=False,
        rules=MappingProxyType({
            "model": KindRule(allowed=("sonnet", "opus", "haiku", "fable", "inherit")),
            "effort": KindRule(allowed=("low", "medium", "high", "xhigh", "max", "inherit")),
        }),
    ),
    JUNIE: HostSpec(
        key_prefix="orchestrator.junie",
        line_prefix="junie ",
        clear_flag=" --host junie",
        flag_host=True,
        rules=MappingProxyType({
            "model": KindRule(
                pattern=r"[A-Za-z0-9._:/-]+",
                note=(
                    "inherit or a name matching %s - use the names Junie's"
                    " /model picker and --model flag take; aliases resolve"
                    " unpredictably"
                ),
            ),
            "effort": KindRule(allowed=("low", "medium", "high", "inherit")),
        }),
        copies=CopySpec(
            directory=".junie/agents",
            exclude=".junie/agents/orch-*.md",
            at_inherit=False,
            writer=lambda text, values: agent_copy_content(
                text, values["model"], values["effort"]
            ),
            always_planned=True,
            session_start_cli=None,
        ),
        doctor_check=lambda cache, root, home, records: _check_junie_doctor(
            cache, root, home, records
        ),
    ),
    ANTIGRAVITY: HostSpec(
        key_prefix="orchestrator.antigravity",
        line_prefix="antigravity ",
        clear_flag=" --host antigravity",
        flag_host=True,
        rules=MappingProxyType({
            "model": KindRule(allowed=("flash_lite", "flash", "pro", "inherit")),
        }),
        copies=CopySpec(
            directory=".agents/agents",
            exclude=".agents/agents/orch-*.md",
            at_inherit=True,
            writer=lambda text, values: antigravity_copy_content(text, values["model"]),
            always_planned=False,
            session_start_cli="agy",
        ),
    ),
})


FLAG_HOSTS: Tuple[str, ...] = tuple(
    name for name, spec in HOST_SPECS.items() if spec.flag_host
)

# The syncing hosts, in table order: the hosts agent sync --host takes.
SYNC_HOSTS: Tuple[str, ...] = tuple(
    name for name, spec in HOST_SPECS.items() if spec.syncs_copies
)



def _copies(host: str) -> CopySpec:
    """The copy fields of <host>, which must be a syncing host."""
    copies = HOST_SPECS[host].copies
    assert copies is not None, "%s is not a syncing host" % host
    return copies


def default_plugin_root() -> str:
    """The plugin root, resolved from this module's own resolved location so
    symlinked plugin installs still locate agents/orch-*.md."""
    return str(Path(__file__).resolve().parents[3])


def _config_pattern() -> str:
    prefixes = "|".join(re.escape(spec.key_prefix) for spec in HOST_SPECS.values())
    kinds = "|".join(re.escape(kind) for kind in AGENT_KINDS)
    return r"^(%s)\.(%s)\." % (prefixes, kinds)


def agent_key(host: str, kind: str, role: str) -> str:
    """The git config key of the setting for <host>, <kind> and <role>."""
    return "%s.%s.%s" % (HOST_SPECS[host].key_prefix, kind, role)


def agent_allowed(kind: str, value: str, host: str = AGENT_DEFAULT_HOST) -> bool:
    """Whether <value> is allowed for <kind> on <host>."""
    rule = HOST_SPECS[host].rules[kind]
    if rule.pattern is not None:
        return value == "inherit" or re.fullmatch(rule.pattern, value) is not None
    return rule.allowed is not None and value in rule.allowed


def agent_values(kind: str, host: str = AGENT_DEFAULT_HOST) -> str:
    """The allowed values for <kind> on <host> as a|b|c, or the pattern and its
    explanatory note for a pattern-validated key."""
    rule = HOST_SPECS[host].rules[kind]
    if rule.note is not None and rule.pattern is not None:
        return rule.note % rule.pattern
    return "|".join(rule.allowed or ())


def agent_clear_cmd(host: str, kind: str, role: str, scope: str) -> str:
    """The clear command that removes <role>'s <kind> key for <host> at
    <scope> - the remedy for a disallowed stored value."""
    suffix = " --global" if scope == "global" else ""
    return "orch.sh agent clear %s%s --%s%s" % (role, HOST_SPECS[host].clear_flag, kind, suffix)


def agent_host(args: Sequence[str]) -> str:
    """The host named by the first --host flag among <args>, or the default
    host when there is none. Refuses a missing value or any host not in
    FLAG_HOSTS."""
    want = "|".join(FLAG_HOSTS)
    for idx, arg in enumerate(args):
        if arg == "--host":
            if idx + 1 >= len(args):
                die("--host needs a value (want %s)" % want)
            value = args[idx + 1]
            if value not in FLAG_HOSTS:
                die("host %s is not allowed (want %s)" % (value, want))
            return value
    return AGENT_DEFAULT_HOST


def agent_require_kind(host: str, kind: str) -> None:
    """Dies unless <kind> is one of <host>'s setting kinds."""
    if kind not in HOST_SPECS[host].kinds:
        die("host %s has no %s setting" % (host, kind))


def agent_require_role(role: str) -> None:
    """Dies unless <role> is one of AGENT_ROLES."""
    if role not in AGENT_ROLES:
        die("unknown role %s (want %s)" % (role or "<none>", "|".join(AGENT_ROLES)))


class ConfigCache:
    """Scoped git config cache for agent settings: loads local and global keys
    once lazily via git.config_regexp and drops them on write or unset. Its
    load dies, naming the scope, where git cannot read a scope's config."""

    def __init__(self, git) -> None:
        self.git = git
        self._loaded = False
        self._local: Dict[str, str] = {}
        self._global: Dict[str, str] = {}

    def drop(self) -> None:
        self._loaded = False
        self._local = {}
        self._global = {}

    def load(self) -> None:
        if self._loaded:
            return
        pattern = _config_pattern()
        self._local = config_scope_read_or_die(self.git, "local", pattern)
        self._global = config_scope_read_or_die(self.git, "global", pattern)
        self._loaded = True

    def scoped(self, scope: str, key: str) -> Optional[str]:
        self.load()
        table = self._local if scope == "local" else self._global
        return table.get(key)

    def lookup(self, kind: str, role: str, host: str = AGENT_DEFAULT_HOST) -> Tuple[str, str]:
        """Effective (value, source) for <kind> of <role> on <host>: local,
        then global, else ('inherit', 'inherit'). Never validates."""
        key = agent_key(host, kind, role)
        local_val = self.scoped("local", key)
        if local_val is not None:
            return local_val, "local"
        global_val = self.scoped("global", key)
        if global_val is not None:
            return global_val, "global"
        return "inherit", "inherit"

    def unset(self, scope: str, key: str) -> None:
        """Drops the cache and removes <key> at <scope>; dies naming key and
        scope on any failure other than key-not-set."""
        self.drop()
        if self.git.config_unset(scope, key) is not None:
            die("cannot clear %s at %s scope" % (key, scope))

    def write(self, scope: str, key: str, value: str) -> None:
        """Drops the cache and writes <key> = <value> at <scope>; dies naming
        key and scope on failure, git's own stderr unprinted."""
        self.drop()
        if self.git.config_set(scope, key, value) is not None:
            die("cannot set %s at %s scope" % (key, scope))


def agent_role_values(cache: ConfigCache, host: str, role: str, sep: str) -> str:
    """<role>'s effective value of each of <host>'s kinds, each with its
    source (a disallowed value marked invalid rather than refused), formatted
    as `model <v> (<label>)<sep> effort <v> (<label>)` for a host with both."""
    parts: List[str] = []
    for kind in HOST_SPECS[host].kinds:
        value, src = cache.lookup(kind, role, host)
        label = src if agent_allowed(kind, value, host) else "%s, invalid" % src
        parts.append("%s %s (%s)" % (kind, value, label))
    return (sep + " ").join(parts)


def _roles(args: List[str]) -> int:
    if args:
        die("usage: orch.sh agent roles")
    lines_print(AGENT_ROLES)
    return 0


def _show(args: List[str], cache: ConfigCache) -> int:
    if args:
        die("usage: orch.sh agent show")
    cache.load()
    lines: List[str] = []
    for host, spec in HOST_SPECS.items():
        for role in AGENT_ROLES:
            lines.append("%s%s %s" % (spec.line_prefix, role, agent_role_values(cache, host, role, "")))
    lines_print(lines)
    return 0


def _get(args: List[str], cache: ConfigCache) -> int:
    usage = "usage: orch.sh agent get <role> [--host %s]" % "|".join(FLAG_HOSTS)
    if len(args) == 1 or (2 <= len(args) <= 3 and args[1] == "--host"):
        host = agent_host(args[1:])
        role = args[0]
    else:
        die(usage)
    agent_require_role(role)
    lines_print([
        "%s %s" % (kind, agent_effective(cache, kind, role, host))
        for kind in HOST_SPECS[host].kinds
    ])
    return 0


def agent_effective(cache: ConfigCache, kind: str, role: str, host: str) -> str:
    """<role>'s effective <kind> on <host>, looked up local, then global,
    else inherit; dies naming its key, the allowed values and the clear
    remedy when the stored value is not allowed."""
    value, src = cache.lookup(kind, role, host)
    if not agent_allowed(kind, value, host):
        key = agent_key(host, kind, role)
        die(
            "%s is %s - not an allowed %s (want %s) - clear it: %s"
            % (key, value, kind, agent_values(kind, host), agent_clear_cmd(host, kind, role, src))
        )
    return value


def agent_shape_ere(glob: str) -> str:
    """The unanchored ERE a name shape's <glob> stands for, each * as [a-z]+."""
    return glob.replace("*", "[a-z]+")


def agent_role_of(name: str) -> Optional[str]:
    """The role a plugin agent's <name> belongs to, or None when no shape
    covers it."""
    for role, glob in AGENT_NAME_SHAPES:
        if re.fullmatch(agent_shape_ere(glob), name) is not None:
            return role
    return None


# The host whose subagent types agent definition prints: only Antigravity
# defines an agent at call time.
DEFINITION_HOST = ANTIGRAVITY


# A description: value that opens a YAML block scalar, whose text is on the
# lines below it.
_BLOCK_SCALAR = re.compile(r"[|>][-+0-9]*")


def _description(lines: List[str]) -> Optional[str]:
    """The description: value in the frontmatter of an agent file of
    <lines>; None unless exactly one description: line holds it, non-empty
    and whole - no block scalar, no indented line carrying it on."""
    frontmatter = lines[1:frontmatter_end(lines)]
    at = [i for i, line in enumerate(frontmatter) if line.startswith("description:")]
    if len(at) != 1:
        return None
    line = at[0]
    value = frontmatter[line][len("description:"):].strip()
    carried_on = line + 1 < len(frontmatter) and frontmatter[line + 1][:1] in (" ", "\t")
    if not value or _BLOCK_SCALAR.fullmatch(value) or carried_on:
        return None
    return value


def _definition(args: List[str], cache: ConfigCache, plugin_root: str) -> int:
    """`orch.sh agent definition <agent>`: the four values a skill on
    Antigravity defines the plugin agent <agent> with, read from the
    plugin's own agent file under <plugin_root> and the role's Antigravity
    tier in <cache>."""
    if not args:
        die("agent definition needs an agent name")
    if len(args) > 1:
        die("usage: orch.sh agent definition <agent>")
    name = args[0]
    agents_dir = os.path.join(os.path.abspath(plugin_root), "agents")
    # Checked against the listing before any path is built from it, so a
    # name that walks out of agents/ is unknown too.
    if name + ".md" not in _list_orch_md(agents_dir):
        die("unknown agent %s (no agents/%s.md in the plugin)" % (name, name))
    role = agent_role_of(name)
    if role is None:
        die("agent %s has no role - it runs on Claude Code only" % name)
    path = os.path.join(agents_dir, name + ".md")
    text = read_raw(path)
    if text is None:
        die("agent definition: cannot read %s" % path)
    description = _description(lines_of(text))
    if description is None:
        die("agent %s has no one-line description" % name)
    model = agent_effective(cache, "model", role, DEFINITION_HOST)
    lines_print([
        "name %s-defined" % name,
        "description %s" % description,
        "model %s" % model,
        "system-prompt You are %s. Read %s and follow its body as your brief;"
        " ignore its frontmatter." % (name, path),
    ])
    return 0


def agent_copy_marked(path: str) -> bool:
    """Whether <path> carries AGENT_COPY_MARKER on the line right after its
    opening --- and nowhere else. Unreadable files, missing paths and
    directories return False quietly."""
    try:
        with open(path, "rb") as f:
            first = f.readline()
            second = f.readline()
    except OSError:
        return False
    if first.endswith(b"\n"):
        first = first[:-1]
    if second.endswith(b"\n"):
        second = second[:-1]
    return first == b"---" and second == AGENT_COPY_MARKER.encode("utf-8")


def _marked_copy(lines: List[str], extra: Sequence[str]) -> str:
    """An agent copy's text from the agent file's <lines>: its opening ---,
    the marker, then the <extra> header lines, then the rest of the file."""
    header = [lines[0], AGENT_COPY_MARKER, *extra]
    return "".join(line + "\n" for line in header + lines[1:])


def agent_copy_content(agent_text: str, model: str, effort: str) -> str:
    """What agent sync writes on Junie for a plugin agent whose file holds
    <agent_text>: that text with the marker, then model: and reasoningLevel:
    (each only when not inherit) right after its opening ---."""
    lines = lines_of(agent_text)
    if not lines:
        return ""
    extra: List[str] = []
    if model != "inherit":
        extra.append("model: " + model)
    if effort != "inherit":
        extra.append("reasoningLevel: " + effort)
    return _marked_copy(lines, extra)


# The part of a plugin agent's file a tools: refusal names, read after "fix".
_TOOLS_PART = "the tools: line"

# The flow list a plugin agent's tools: line must hold, as the refusals show it.
_TOOLS_WANT = "want tools: [<tool>, ...], each one of %s" % "|".join(ANTIGRAVITY_TOOL_MAP)


def _translate_tools_in_place(lines: List[str]) -> None:
    """Translates, in place, the tools: line inside the frontmatter of the
    agent file whose <lines> are given into Antigravity CLI tool names, in
    order; raises UntranslatableAgentError when there is no such line, it holds no
    flow list, or the list names a tool ANTIGRAVITY_TOOL_MAP has no name
    for."""
    end = frontmatter_end(lines)
    at = next((i for i in range(1, end) if lines[i].startswith("tools:")), None)
    if at is None:
        raise UntranslatableAgentError("has no tools: line (%s)" % _TOOLS_WANT, _TOOLS_PART)
    flow = re.fullmatch(r"tools:[ \t]*\[(.*)\][ \t]*", lines[at])
    if flow is None:
        raise UntranslatableAgentError(
            "has a tools: line that is not a flow list (%s)" % _TOOLS_WANT, _TOOLS_PART
        )
    inner = flow.group(1).strip()
    tools = [tool.strip() for tool in inner.split(",")] if inner else []
    for tool in tools:
        if tool not in ANTIGRAVITY_TOOL_MAP:
            raise UntranslatableAgentError(
                "names tool %s, which has no Antigravity CLI name (%s)" % (tool, _TOOLS_WANT),
                _TOOLS_PART,
            )
    lines[at] = "tools: [%s]" % ", ".join(ANTIGRAVITY_TOOL_MAP[tool] for tool in tools)


def antigravity_copy_content(agent_text: str, model: str) -> str:
    """What agent sync writes on Antigravity for a plugin agent whose file
    holds <agent_text>: that text with its tools: flow list translated
    through ANTIGRAVITY_TOOL_MAP, and the marker, mainAgent: false and
    model: (only when not inherit) right after its opening ---. Raises
    UntranslatableAgentError when its tools cannot be translated."""
    lines = lines_of(agent_text)
    _translate_tools_in_place(lines)
    extra = ["mainAgent: false"]
    if model != "inherit":
        extra.append("model: " + model)
    return _marked_copy(lines, extra)


@dataclass(frozen=True)
class PlannedWrite:
    """One agent copy agent_sync_plan wants written or updated."""

    name: str
    state: str
    content: str


@dataclass(frozen=True)
class UntranslatedAgent:
    """A wanted plugin agent the host's writer could not turn into a copy:
    its name, its file's full path, the writer's reason, read after the
    name, and the part of the file to fix, read after "fix"."""

    name: str
    path: str
    reason: str
    part: str


@dataclass(frozen=True)
class SyncPlan:
    """What agent sync would change in a checkout's copy directory without
    mutating disk - the one comparison agent sync and doctor share."""

    directory: str
    want: Tuple[str, ...]
    refused: Tuple[str, ...]
    unreadable: Tuple[str, ...]
    untranslatable: Tuple[UntranslatedAgent, ...]
    writes: Tuple[PlannedWrite, ...]
    deletes: Tuple[str, ...]


@dataclass(frozen=True)
class SyncContext:
    """What every agent sync path reads together: the config cache, the
    checkout root, and the plugin root whose agents/ the copies come from,
    already resolved. Built by sync_context alone."""

    cache: ConfigCache
    root: str
    plugin_root: str


def sync_context(cache: ConfigCache, root: str, plugin_root: Optional[str] = None) -> SyncContext:
    """The sync context of <cache> and the checkout root <root>, its plugin
    root <plugin_root>, or the installed plugin's root when none is handed
    in."""
    resolved = default_plugin_root() if plugin_root is None else plugin_root
    return SyncContext(cache, root, resolved)


def _list_orch_md(directory: str) -> List[str]:
    """Sorted orch-*.md file names in <directory> that exist (following
    symlinks, as bash's `[ -e ]` check does); empty when <directory> cannot be
    read."""
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    return sorted(
        name for name in names
        if name.startswith("orch-")
        and name.endswith(".md")
        and os.path.exists(os.path.join(directory, name))
    )


def agent_sync_plan(context: SyncContext, host: str) -> SyncPlan:
    """Plans copy writes, stale deletes and unmarked-file refusals under the
    syncing host <host>'s copy directory in the sync context <context>'s
    checkout root, from its cache's settings and its plugin root's agents,
    without mutating disk or git exclude. A wanted plugin agent file that
    cannot be read is listed, by full path, in unreadable, and one the host's
    writer cannot translate in untranslatable, with the writer's reason:
    either stays wanted, so a marked copy of it is not deleted, and no
    write is planned for it. Loads the cache first, so a git config scope
    git cannot read dies before any plan is built, whatever the plugin's
    agents listing holds."""
    context.cache.load()
    spec = HOST_SPECS[host]
    copies = _copies(host)
    plan_dir = os.path.join(context.root, copies.directory)
    agents_dir = os.path.join(context.plugin_root, "agents")

    want: List[str] = []
    refused: List[str] = []
    unreadable: List[str] = []
    untranslatable: List[UntranslatedAgent] = []
    writes: List[PlannedWrite] = []
    deletes: List[str] = []

    for filename in _list_orch_md(agents_dir):
        name = filename[:-3]
        role = agent_role_of(name)
        if role is None:
            continue
        values: Dict[str, str] = {}
        for kind in spec.kinds:
            value, _ = context.cache.lookup(kind, role, host)
            values[kind] = value if agent_allowed(kind, value, host) else "inherit"
        if not copies.at_inherit and all(v == "inherit" for v in values.values()):
            continue
        want.append(name)
        agent_file = os.path.join(agents_dir, filename)
        agent_text = read_raw(agent_file)
        if agent_text is None:
            unreadable.append(agent_file)
            continue
        try:
            content = copies.writer(agent_text, values)
        except UntranslatableAgentError as refusal:
            untranslatable.append(
                UntranslatedAgent(name, agent_file, str(refusal), refusal.part)
            )
            continue
        target = os.path.join(plan_dir, filename)
        state = "missing"
        if os.path.exists(target):
            if not agent_copy_marked(target):
                refused.append(name)
                continue
            if read_raw(target) == content:
                continue
            state = "stale"
        writes.append(PlannedWrite(name, state, content))

    want_set = set(want)
    for filename in _list_orch_md(plan_dir):
        name = filename[:-3]
        if not agent_copy_marked(os.path.join(plan_dir, filename)):
            continue
        if name in want_set:
            continue
        deletes.append(name)

    return SyncPlan(
        directory=plan_dir,
        want=tuple(want),
        refused=tuple(refused),
        unreadable=tuple(unreadable),
        untranslatable=tuple(untranslatable),
        writes=tuple(writes),
        deletes=tuple(deletes),
    )


def _refusal(plan: SyncPlan, host: str) -> Optional[Tuple[str, bool]]:
    """Why agent sync must not touch any copy of <host>'s whose plan is
    <plan> - a plugin agent it cannot read, one its writer cannot translate,
    then unmarked files in the way - as its die message and whether that
    message names <host> by its --host remedy; or None."""
    if plan.unreadable:
        return "agent sync: cannot read %s" % plan.unreadable[0], False
    if plan.untranslatable:
        first = plan.untranslatable[0]
        return "agent sync: %s %s" % (first.name, first.reason), False
    if plan.refused:
        files = " ".join(name + ".md" for name in plan.refused)
        return (
            "agent sync: %s in %s carries no sync marker - not written by orch.sh agent sync,"
            " so left alone; rename or remove it, then rerun orch.sh agent sync --host %s"
            % (files, plan.directory, host)
        ), True
    return None


def _apply_plan(plan: SyncPlan, cache: ConfigCache, host: str) -> None:
    """Carries out <plan>, a plan for <host> with no refusal: the exclude
    line, then deletes, then writes, dying at the first that fails."""
    if plan.want:
        exclude_line((_copies(host).exclude,), cache.git)
    for name in plan.deletes:
        target = os.path.join(plan.directory, name + ".md")
        rm_f_or_die(target, "agent sync: cannot delete %s" % target)
    if plan.writes:
        mkdir_p_or_die(plan.directory, "agent sync: cannot create %s" % plan.directory)
        for entry in plan.writes:
            target = os.path.join(plan.directory, entry.name + ".md")
            text_file_write(target, entry.content, "agent sync: cannot write %s" % target)


def _changed_files(plan: SyncPlan) -> Tuple[List[str], List[str], List[str]]:
    """The copy files <plan> changes: those it writes that are missing from
    its copy directory, those it writes that are there but stale, and those
    it deletes."""
    missing = [w.name + ".md" for w in plan.writes if w.state == "missing"]
    stale = [w.name + ".md" for w in plan.writes if w.state != "missing"]
    deleted = [name + ".md" for name in plan.deletes]
    return missing, stale, deleted


def _labelled_files(kinds: Sequence[Tuple[str, List[str]]]) -> List[str]:
    """One "<label> <file> <file>..." part per kind in <kinds> that names
    any file, in order, leaving out each empty kind."""
    return [label + " " + " ".join(files) for label, files in kinds if files]


def _sync_report(plan: SyncPlan, host: str) -> Optional[str]:
    """The report agent sync prints once it carried out <plan> for <host>:
    the copies it wrote new, updated and deleted, and the new session they
    need - or None when <host>'s CLI does not read its copies only at session
    start, or the plan changed no copy."""
    copies = _copies(host)
    cli = copies.session_start_cli
    if cli is None:
        return None
    new, updated, deleted = _changed_files(plan)
    kinds = _labelled_files((("new", new), ("updated", updated), ("deleted", deleted)))
    if not kinds:
        return None
    return (
        "%s agent copies changed in %s (%s) - %s may read them only when a session"
        " starts, so this session may not see new copies and may run updated ones"
        " as they were; start a new %s session to run them as synced"
        % (HOSTS[host].name, copies.directory, "; ".join(kinds), cli, cli)
    )


def _apply_sync(context: SyncContext, hosts: Sequence[str]) -> None:
    """Syncs, in the sync context <context>, the copies of each syncing host
    in <hosts>, in that order, once every host's plan is built: a refusal in
    any of them dies before any host's write. With more than one host, a
    refusal that does not name its host by its --host remedy says which host
    refused. Once a host's plan is carried out, prints its sync report, if
    it has one."""
    plans = [(host, agent_sync_plan(context, host)) for host in hosts]
    for host, plan in plans:
        refusal = _refusal(plan, host)
        if refusal is None:
            continue
        message, names_host = refusal
        if len(plans) > 1 and not names_host:
            message += " - %s's copies refused, so no host was synced" % (
                HOSTS[host].name
            )
        die(message)
    for host, plan in plans:
        _apply_plan(plan, context.cache, host)
        report = _sync_report(plan, host)
        if report is not None:
            warn(report)


def _has_local_setting(cache: ConfigCache, host: str) -> bool:
    """Whether the checkout holds a local key of one of <host>'s setting
    kinds for any role - never a global key, nor a stray key of a kind the
    host has no setting of."""
    return any(
        cache.scoped("local", agent_key(host, kind, role)) is not None
        for kind in HOST_SPECS[host].kinds
        for role in AGENT_ROLES
    )


def agent_opted_in(context: SyncContext, host: str) -> bool:
    """Whether the checkout of the sync context <context> has opted into the
    syncing host <host>'s copies: a local setting of one of its kinds for a
    role, or a marked copy in its copy directory. A --global key never opts
    in."""
    if _has_local_setting(context.cache, host):
        return True
    directory = os.path.join(context.root, _copies(host).directory)
    return any(
        agent_copy_marked(os.path.join(directory, filename))
        for filename in _list_orch_md(directory)
    )


def agent_bare_sync_hosts(context: SyncContext, env: Mapping[str, str]) -> Tuple[str, ...]:
    """The syncing hosts bare agent sync syncs in the sync context
    <context>, in table order: the host detected from <env> alone when it
    syncs copies, else every host planned in every checkout, then each other
    syncing host the checkout opted into."""
    detected = known_host(env)
    if detected is not None and detected.key in SYNC_HOSTS:
        return (detected.key,)
    return tuple(
        host for host in SYNC_HOSTS
        if _copies(host).always_planned or agent_opted_in(context, host)
    )


def _sync(args: List[str], context: SyncContext, env: Mapping[str, str]) -> int:
    """`orch.sh agent sync [--host <host>]` in the sync context <context>,
    bare sync's hosts read with <env>."""
    want = "|".join(SYNC_HOSTS)
    usage = "usage: orch.sh agent sync [--host %s]" % want
    if not args:
        _apply_sync(context, agent_bare_sync_hosts(context, env))
        return 0
    if args[0] != "--host":
        die(usage)
    if len(args) == 1:
        die("--host needs a value (want %s)" % want)
    if len(args) > 2:
        die(usage)
    value = args[1]
    if value not in SYNC_HOSTS:
        if value in HOST_SPECS:
            die("host %s syncs no agent copies (want %s)" % (value, want))
        die("host %s is not allowed (want %s)" % (value, want))
    _apply_sync(context, (value,))
    return 0


def _verb_target(args: List[str]) -> Tuple[str, List[str], str]:
    """The prologue set and clear share: the role their <args> name first,
    checked against AGENT_ROLES, the arguments after it, and the host the
    first --host flag among those names."""
    role = args[0] if args else ""
    rest = args[1:]
    agent_require_role(role)
    return role, rest, agent_host(rest)


def _sync_host_copies(context: SyncContext, host: str) -> None:
    """The ending set and clear share: syncs <host>'s copies in the sync
    context <context> when <host> is a syncing host."""
    if HOST_SPECS[host].syncs_copies:
        _apply_sync(context, (host,))


def _set(args: List[str], context: SyncContext) -> int:
    """`orch.sh agent set ...` in the sync context <context>."""
    usage = (
        "usage: orch.sh agent set <role> [--model <m>] [--effort <e>]"
        " [--global] [--host %s]" % "|".join(FLAG_HOSTS)
    )
    role, rest, host = _verb_target(args)
    scope = "local"
    seen_host = False
    vals: Dict[str, str] = {}
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg in ("--model", "--effort"):
            kind = arg[2:]
            agent_require_kind(host, kind)
            if i + 1 >= len(rest):
                die("%s needs a value (want %s)" % (arg, agent_values(kind, host)))
            if kind in vals:
                die(usage)
            value = rest[i + 1]
            if not agent_allowed(kind, value, host):
                die("%s %s is not allowed (want %s)" % (kind, value, agent_values(kind, host)))
            vals[kind] = value
            i += 2
        elif arg == "--host":
            if seen_host:
                die(usage)
            seen_host = True
            i += 2
        elif arg == "--global":
            if scope != "local":
                die(usage)
            scope = "global"
            i += 1
        else:
            die(usage)
    if not vals:
        kinds = HOST_SPECS[host].kinds
        die(
            "agent set needs %s (%s)"
            % (
                " or ".join("--" + kind for kind in kinds),
                "; ".join("%ss: %s" % (kind, agent_values(kind, host)) for kind in kinds),
            )
        )
    for kind in AGENT_KINDS:
        value = vals.get(kind)
        if value is None:
            continue
        key = agent_key(host, kind, role)
        if value == "inherit":
            context.cache.unset(scope, key)
        else:
            context.cache.write(scope, key, value)
    _sync_host_copies(context, host)
    return 0


def _clear(args: List[str], context: SyncContext) -> int:
    """`orch.sh agent clear ...` in the sync context <context>."""
    usage = (
        "usage: orch.sh agent clear <role> [--model] [--effort]"
        " [--global] [--host %s]" % "|".join(FLAG_HOSTS)
    )
    role, rest, host = _verb_target(args)
    kinds: List[str] = []
    scope = "local"
    seen_host = False
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg in ("--model", "--effort"):
            agent_require_kind(host, arg[2:])
            kinds.append(arg[2:])
            i += 1
        elif arg == "--global":
            if scope != "local":
                die(usage)
            scope = "global"
            i += 1
        elif arg == "--host":
            if seen_host:
                die(usage)
            seen_host = True
            i += 2
        else:
            die(usage)
    for kind in kinds or list(HOST_SPECS[host].kinds):
        context.cache.unset(scope, agent_key(host, kind, role))
    _sync_host_copies(context, host)
    return 0


def run(
    argv: List[str],
    root: str,
    git=None,
    env: Optional[Mapping[str, str]] = None,
    plugin_root: Optional[str] = None,
) -> int:
    """`orch.sh agent <op> ...` in the checkout root <root> cli.main
    resolved: the real git adapter, the process's environment, and the
    installed plugin's root unless a test hands in others. set, clear and
    sync run in the one sync context built here, and definition reads its
    plugin root."""
    env = os.environ if env is None else env
    git = Git() if git is None else git
    op = argv[0] if argv else ""
    if op not in OPS.split("|"):
        die("unknown agent op: %s (want %s)" % (op or "<none>", OPS))
    if op == "roles":
        return _roles(argv[1:])
    if op == "show":
        return _show(argv[1:], ConfigCache(git))
    if op == "get":
        return _get(argv[1:], ConfigCache(git))
    # The sync context works in the checkout at root - its agent copies,
    # its exclude file and the settings they are synced from: through the
    # adapter bound at root once, wherever the process runs.
    context = sync_context(ConfigCache(git.at(root)), root, plugin_root)
    if op == "definition":
        return _definition(argv[1:], context.cache, context.plugin_root)
    if op == "set":
        return _set(argv[1:], context)
    if op == "clear":
        return _clear(argv[1:], context)
    return _sync(argv[1:], context, env)


def autopilot_setting_check(kind: str, value: str, key: str) -> None:
    """The autopilot model or effort setting <key>'s <value> checked against
    Claude Code's list for <kind>: dies naming the key, the value and the
    allowed values when it is not one of them - the autopilot noun's
    in-process call."""
    if not agent_allowed(kind, value, AGENT_DEFAULT_HOST):
        die(
            "%s is %s - not an allowed %s (want %s)"
            % (key, value, kind, agent_values(kind, AGENT_DEFAULT_HOST))
        )


def _check_host_settings(
    cache: ConfigCache,
    host: str,
    records: List[Tuple[str, str]],
) -> None:
    """One ok record per role with its effective value of each of <host>'s
    kinds and their sources, plus fail + remedy records for every disallowed
    stored value at local or global scope, and for every stray key of a kind
    <host> has no setting of - one agent clear cannot reach, so git config
    --unset is its remedy."""
    cache.load()
    spec = HOST_SPECS[host]
    for role in AGENT_ROLES:
        records.append((
            "ok",
            "agent %s%s: %s" % (spec.line_prefix, role, agent_role_values(cache, host, role, ",")),
        ))
        for kind in AGENT_KINDS:
            key = agent_key(host, kind, role)
            for scope in ("local", "global"):
                scoped = cache.scoped(scope, key)
                if scoped is None:
                    continue
                if kind not in spec.kinds:
                    records.append((
                        "fail",
                        "%s is %s (%s) - host %s has no %s setting" % (key, scoped, scope, host, kind),
                    ))
                    records.append((
                        "remedy",
                        "git config%s --unset %s" % (" --global" if scope == "global" else "", key),
                    ))
                    continue
                if agent_allowed(kind, scoped, host):
                    continue
                records.append((
                    "fail",
                    "%s is %s (%s) - not an allowed %s (want %s)"
                    % (key, scoped, scope, kind, agent_values(kind, host)),
                ))
                records.append(("remedy", agent_clear_cmd(host, kind, role, scope)))


# The shape of the log line Junie writes when it runs an orch agent.
_JUNIE_EXEC_RE = re.compile(
    r"Executing agent custom_agent_(orch-[A-Za-z0-9-]*)_[0-9]* with parameters"
)
_JUNIE_LAST_NAME_RE = re.compile(
    r".*custom_agent_(orch-[A-Za-z0-9-]*)_[0-9]* with parameters"
)
# Junie's unrecognised-model phrase at every start position, overlapping ones
# included: a plain match would miss one starting inside an earlier one's
# value.
_JUNIE_UNRECOGNIZED_AT_RE = re.compile(r"(?=Unrecognized 'model' value '([^']*)')")
_JUNIE_ALLOWED_NAMES_RE = re.compile(r".*(Allowed LLM names:.*)")


def _json_sort_key(value: Any) -> Tuple[int, Any]:
    """Total-order sort key matching jq's sort_by ordering across JSON types:
    null < false < true < numbers < strings < arrays < objects."""
    if value is None:
        return (0, 0)
    if isinstance(value, bool):
        return (1, int(value))
    if isinstance(value, (int, float)):
        return (2, value)
    if isinstance(value, str):
        return (3, value)
    if isinstance(value, list):
        return (4, tuple(_json_sort_key(item) for item in value))
    if isinstance(value, dict):
        return (5, tuple((k, _json_sort_key(v)) for k, v in sorted(value.items())))
    return (6, str(value))


def _junie_path(home: str, *parts: str) -> str:
    """<home>/.junie/<parts>, joined as bash's "$HOME"/.junie/... reads it:
    an empty <home> gives the absolute /.junie/..., never a cwd-relative path."""
    return "/".join((home, ".junie") + parts)


def _junie_logs(home: str) -> List[str]:
    """Paths of the regular files <home>/.junie/logs/log-*.log, each stat'ed
    once, newest first by modification time and equal times by name - the
    log a strict "newer than the best" pass over a name-sorted listing picks
    comes first. A log whose stat fails is left out; none when the directory
    cannot be listed."""
    logs_dir = _junie_path(home, "logs")
    try:
        names = os.listdir(logs_dir)
    except OSError:
        return []
    dated: List[Tuple[int, str, str]] = []
    for name in names:
        if not (name.startswith("log-") and name.endswith(".log") and len(name) >= 8):
            continue
        path = os.path.join(logs_dir, name)
        try:
            info = os.stat(path)
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode):
            dated.append((-info.st_mtime_ns, name, path))
    dated.sort()
    return [path for _, _, path in dated]


def _junie_read_log(path: str) -> bytes:
    """The bytes of the Junie log at <path>, raising OSError when it cannot
    be read: every Junie log read goes through here."""
    with open(path, "rb") as f:
        return f.read()


def _junie_log_lines(data: bytes) -> List[str]:
    """The lines of a Junie log's bytes <data>, decoded as UTF-8 with
    surrogateescape, each with its NUL bytes dropped as bash's read dropped
    them, so a logged value is compared as it prints."""
    text = data.decode("utf-8", "surrogateescape")
    return [line.replace("\0", "") for line in lines_of(text)]


def _junie_read_log_lines(path: str) -> List[str]:
    """The lines of the Junie log at <path>; none when it cannot be read,
    as the doctor's checks stay best-effort."""
    try:
        return _junie_log_lines(_junie_read_log(path))
    except OSError:
        return []


def _junie_session_log(
    logs: List[str], sid: str
) -> Tuple[Optional[List[str]], List[str]]:
    """Reads <logs> newest first, each once, up to the first that holds
    <sid>: that log's lines (None when no log holds it) and the lines of the
    newest log, the first read (none when it cannot be read). A log that
    cannot be read is skipped."""
    needle = sid.encode("utf-8", "surrogateescape")
    newest_lines: List[str] = []
    for index, path in enumerate(logs):
        try:
            data = _junie_read_log(path)
        except OSError:
            continue
        holds_sid = needle in data
        if index == 0:
            newest_lines = _junie_log_lines(data)
            if holds_sid:
                return newest_lines, newest_lines
        elif holds_sid:
            return _junie_log_lines(data), newest_lines
    return None, newest_lines


def _junie_field(line: str, word: str) -> str:
    """The value after <word>= in a Junie log line (not preceded by a letter),
    up to a space, comma or closing parenthesis; empty when absent."""
    match = re.match(r"^.*[^A-Za-z]" + re.escape(word) + r"=([^ ,)]*)", line)
    return match.group(1) if match is not None else ""


def _parse_json_stream(text: str) -> List[Any]:
    """Parses a stream of zero or more whitespace-separated JSON values (as
    `jq -s` reads JSONL or multi-line JSON objects)."""
    decoder = json.JSONDecoder()
    values: List[Any] = []
    pos = 0
    length = len(text)
    while pos < length:
        while pos < length and text[pos] in " \t\r\n":
            pos += 1
        if pos >= length:
            break
        obj, pos = decoder.raw_decode(text, pos)
        values.append(obj)
    return values


def _check_junie_session(
    root: str,
    home: str,
    records: List[Tuple[str, str]],
) -> Optional[str]:
    """The id of the newest Junie session for <root>, read best-effort from
    <home>/.junie/sessions/index.jsonl with stdlib json (no jq dependency);
    None, with a "cannot tell" record saying why, when no id is found."""
    index = _junie_path(home, "sessions", "index.jsonl")
    if not os.path.isfile(index):
        records.append(("ok", "junie session: cannot tell (no Junie session index)"))
        return None
    # Decoded with surrogateescape, as jq skipped over bytes that are not
    # UTF-8: only malformed JSON makes the index not parse.
    text = read_raw(index)
    values: Optional[List[Any]] = None
    if text is not None:
        try:
            values = _parse_json_stream(text)
        except json.JSONDecodeError:
            pass
    if values is None:
        records.append(("ok", "junie session: cannot tell (the session index does not parse)"))
        return None
    matched: List[Dict[str, Any]] = []
    for item in values:
        if item is None:
            continue
        if not isinstance(item, dict):
            records.append(("ok", "junie session: cannot tell (the session index does not parse)"))
            return None
        if item.get("projectDir") == root:
            matched.append(item)
    matched.sort(key=lambda entry: _json_sort_key(entry.get("updatedAt")))
    raw_sid = matched[-1].get("sessionId") if matched else None
    if raw_sid is None or raw_sid is False or raw_sid == "":
        records.append(("ok", "junie session: cannot tell (no session for this checkout)"))
        return None
    return str(raw_sid)


def _report_junie_session_runs(
    cache: ConfigCache,
    sid: str,
    log_lines: Optional[List[str]],
    records: List[Tuple[str, str]],
) -> None:
    """Best-effort report of what each orch-* agent ran on in Junie session
    <sid>, from <log_lines>, the lines of the log naming it (None when no log
    names it), against each role's Junie setting."""
    if log_lines is None:
        records.append(("ok", "junie session: cannot tell (no log names session %s)" % sid))
        return
    agents_ran: List[str] = []
    last_line: Dict[str, str] = {}
    for line in log_lines:
        if _JUNIE_EXEC_RE.search(line) is None:
            continue
        name_match = _JUNIE_LAST_NAME_RE.match(line)
        if name_match is None:
            continue
        agent_name = name_match.group(1)
        if agent_name not in last_line:
            agents_ran.append(agent_name)
        last_line[agent_name] = line
    if not agents_ran:
        records.append(("ok", "junie session: cannot tell (the log holds no agent runs)"))
        return
    pending: List[Tuple[str, str]] = []
    for agent_name in agents_ran:
        line = last_line[agent_name]
        model = _junie_field(line, "model")
        if not model:
            records.append(("ok", "junie session: cannot tell (the log does not parse)"))
            return
        effort = "inherited"
        for word in ("effort", "reasoningEffort"):
            val = _junie_field(line, word)
            if val and val != "null":
                effort = val
                break
        role = agent_role_of(agent_name)
        if role is not None:
            set_model, _ = cache.lookup("model", role, JUNIE)
            set_effort, _ = cache.lookup("effort", role, JUNIE)
        else:
            set_model, set_effort = "inherit", "inherit"
        mismatch = False
        if set_model != "inherit" and model != set_model and not model.startswith(set_model + "-"):
            mismatch = True
        if set_effort != "inherit" and effort != set_effort:
            mismatch = True
        verdict = "warn" if mismatch else "ok"
        pending.append((
            verdict,
            "junie %s ran model %s, effort %s (set model %s, effort %s)"
            % (agent_name, model, effort, set_model, set_effort),
        ))
    records.extend(pending)


def _check_junie_unrecognized(
    cache: ConfigCache,
    newest_lines: List[str],
    records: List[Tuple[str, str]],
) -> None:
    """Best-effort FAIL on Junie's own Unrecognized 'model' value lines when
    the value is a role's effective Junie model. The value inherit names no
    role's model - it is the setting's word for no model set, stored or not,
    and reaches no agent copy - so it fails no role. <newest_lines> is a
    list, never None: the lines of the newest Junie log, [] when there is no
    newest log or it cannot be read. This check reads no log itself."""
    values: List[str] = []
    seen = set()
    # A line reports the value of its last occurrence, but each value's last
    # line is the last naming it anywhere: one line can name two values.
    last_line: Dict[str, str] = {}
    for line in newest_lines:
        occurrences = [m.group(1) for m in _JUNIE_UNRECOGNIZED_AT_RE.finditer(line)]
        if not occurrences:
            continue
        for occurrence in occurrences:
            last_line[occurrence] = line
        val = occurrences[-1]
        if val and val != "inherit" and val not in seen:
            seen.add(val)
            values.append(val)
    for val in values:
        names_match = _JUNIE_ALLOWED_NAMES_RE.match(last_line[val])
        names = names_match.group(1) if names_match is not None else ""
        for role in AGENT_ROLES:
            effective, src = cache.lookup("model", role, JUNIE)
            if effective != val:
                continue
            records.append((
                "fail",
                "Junie did not recognise model %s, set for %s (%s) - it fell back to the session model"
                % (val, role, src),
            ))
            if names:
                records.append(("remedy", names))
            records.append(("remedy", "orch.sh agent set %s --host junie --model <id>" % role))


def _check_junie_doctor(
    cache: ConfigCache,
    root: str,
    home: str,
    records: List[Tuple[str, str]],
) -> None:
    """Junie's host-only doctor checks, run from its row: the newest Junie
    session's agent runs, then the models Junie did not recognise, both from
    one listing of its logs and reading each log at most once."""
    logs = _junie_logs(home)
    sid = _check_junie_session(root, home, records)
    if sid is None:
        newest_lines = _junie_read_log_lines(logs[0]) if logs else []
    else:
        log_lines, newest_lines = _junie_session_log(logs, sid)
        _report_junie_session_runs(cache, sid, log_lines, records)
    _check_junie_unrecognized(cache, newest_lines, records)


def _check_sync_drift(
    context: SyncContext,
    host: str,
    records: List[Tuple[str, str]],
) -> None:
    """Fails on each plugin agent <host>'s writer cannot turn into a copy,
    then warns when the copy directory for <host> in the checkout of the
    sync context <context> differs from what agent_sync_plan would leave
    (missing, stale, extra, unmarked in the way, or a plugin agent file it
    cannot read). Every remedy names the sync, then any new session the
    host's CLI needs before it reads the copies."""
    plan = agent_sync_plan(context, host)
    display_name = HOSTS[host].name
    cli = _copies(host).session_start_cli
    sync_remedy = "orch.sh agent sync --host %s" % host
    if cli is not None:
        sync_remedy += ", then start a new %s session" % cli
    for agent_untranslated in plan.untranslatable:
        records.append((
            "fail",
            "%s cannot take plugin agent %s: it %s"
            % (display_name, agent_untranslated.name, agent_untranslated.reason),
        ))
        records.append((
            "remedy",
            "fix %s of %s or reinstall the plugin, then run %s"
            % (agent_untranslated.part, agent_untranslated.path, sync_remedy),
        ))
    missing, stale, extra = _changed_files(plan)
    refused = [name + ".md" for name in plan.refused]
    if not (missing or stale or extra or refused or plan.unreadable):
        return
    parts = _labelled_files((("missing", missing), ("stale", stale), ("extra", extra)))
    if refused:
        parts.append(" ".join(refused) + " carries no sync marker and is in the way")
    parts.extend("cannot read " + path for path in plan.unreadable)
    records.append((
        "warn",
        "%s agent copies in %s are not what agent sync would leave: %s"
        % (display_name, plan.directory, "; ".join(parts)),
    ))
    if plan.unreadable:
        records.append((
            "remedy",
            "make %s readable or reinstall the plugin, then run %s"
            % (plan.unreadable[0], sync_remedy),
        ))
    else:
        records.append(("remedy", sync_remedy))


def _drift_checked(context: SyncContext, env: Mapping[str, str], host: str) -> bool:
    """Whether doctor checks the syncing host <host>'s copy drift in the
    checkout of the sync context <context>: always for a host planned in
    every checkout, else only once the checkout uses it - <host> is the host
    detected from <env>, a local setting of <host>'s is stored, or any
    orch-*.md file, marked or not, is in its copy directory."""
    copies = _copies(host)
    return (
        copies.always_planned
        or host_detect(env) == host
        or _has_local_setting(context.cache, host)
        or bool(_list_orch_md(os.path.join(context.root, copies.directory)))
    )


def settings_report(
    git,
    root: str,
    env: Mapping[str, str],
    plugin_root: Optional[str] = None,
) -> List[Tuple[str, str]]:
    """Doctor's agent settings check, as data: each record a kind (`ok`,
    `warn`, `fail` or `remedy`) and its message, in report order - for each
    host in table order, its host-only doctor check (Junie's session and the
    models Junie did not recognise), its settings and, for a syncing host
    the checkout uses, its copies' drift - for the checkout at <root>, read
    through the git adapter <git>, a host's own files under <env>'s HOME,
    the detected host from <env>, the copies' drift against <plugin_root>'s
    agents, or the installed plugin's when none is handed in - all read in
    the one sync context built here."""
    home = env.get("HOME", "")
    context = sync_context(ConfigCache(git), root, plugin_root)
    records: List[Tuple[str, str]] = []
    for host_name, spec in HOST_SPECS.items():
        if spec.doctor_check is not None:
            spec.doctor_check(context.cache, context.root, home, records)
        _check_host_settings(context.cache, host_name, records)
        if spec.syncs_copies and _drift_checked(context, env, host_name):
            _check_sync_drift(context, host_name, records)
    return records

