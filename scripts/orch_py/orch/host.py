"""The host table and the host orch.sh runs under. The host table, HOSTS,
holds one frozen Host row per host, keyed by CLAUDE, JUNIE and ANTIGRAVITY:
every per-host fact the plugin uses, the names of the host's tools among
them, but for the facts only the agent noun uses, such as agy's search tools,
which stay in that noun (orch.agent). Beside it are the no-host defaults for
when no host is known. host_detect gives the host orch.sh runs under as its raw
value, and its known-host companion, known_host, that host's row, or None
when no host is detected or ORCHESTRATOR_HOST names no row. hook_host gives
the host a hook serves: Antigravity when hook.py's `--host` names it, else
host_from_project_path, the payload rule that tells Junie from Claude Code.
Each is the one definition, kept to what the nouns and hooks use, beside the
plugin commands a message names for the host (plugin_cmd), a flow command's
among them (flow_cmd), and the block that ends a session naming the fresh
one to start in the host's own words (next_phase_cmd and print_next_block),
which the phase noun's boundary and the spec noun's pause and pause --round
print.
"""
from __future__ import annotations

from collections import namedtuple
from types import MappingProxyType

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Mapping, Optional, Tuple

# The host names, each named once here: the one name every host comparison in
# the plugin reads - the host table's keys, the hooks, the agent noun, doctor
# and the autopilot gate among them. A mistyped host is a NameError, never a
# silent fall-through to another host's path.
CLAUDE = "claude"
JUNIE = "junie"
ANTIGRAVITY = "antigravity"


# A collections.namedtuple, not a dataclass: every hook call and `orch.sh
# status` import this module, and dataclasses brings inspect, ast and re with
# it.
Host = namedtuple("Host", (
    "key",
    # How agent sync's reports and doctor's agent sync-drift and plugin-root
    # checks name the host.
    "name",
    # The host's column header in docs/host-capabilities.md, which doctor
    # matches.
    "capabilities_column",
    # The command that starts a fresh session on the host.
    "fresh_session",
    # How to ask for the next phase in that session, or None for flow_cmd's
    # name for the next command.
    "next_phase_ask",
    # Whether the host sets CLAUDE_PLUGIN_ROOT outside hooks.
    "sets_plugin_root",
    # Doctor's note when CLAUDE_PLUGIN_ROOT is unset, "" on a host that
    # sets it.
    "plugin_root_unset",
    # The host's skills-only install remedy lines.
    "install_lines",
    # The tool the host asks the human a question with.
    "ask_tool",
    # The host's read, shell, write and edit tools. None means the plugin
    # reads no such name from this host's row, not that the host lacks the
    # tool.
    "read_tool",
    "shell_tool",
    "write_tool",
    "edit_tool",
    # The names of the host's further tools that write or edit a file, beside
    # write_tool and edit_tool. () means, as None does above, that the plugin
    # reads no such name from this host's row.
    "more_edit_tools",
))
Host.__doc__ = (
    """One host's row of the host table: every per-host fact the plugin
    uses, but for those only the agent noun uses, which stay in orch.agent.
    No field has a default, so a row missing one is a TypeError where
    it is defined."""
)


_ASK_FOR_NEXT_PHASE = "ask for the next phase with /orch-flow"

# The host table, in Claude Code, Junie, Antigravity order, keyed by each
# row's own key, so a key is spelled once and cannot disagree with its row.
HOSTS: Mapping[str, Host] = MappingProxyType({row.key: row for row in (
    Host(
        key=CLAUDE,
        name="Claude Code",
        capabilities_column="Claude Code",
        fresh_session="/clear",
        next_phase_ask=None,
        sets_plugin_root=True,
        plugin_root_unset="",
        install_lines=(
            "Claude Code: /plugin marketplace add maj0rpain/orchestrator",
            "             /plugin install orchestrator@orchestrator",
        ),
        ask_tool="AskUserQuestion",
        read_tool=None,
        shell_tool=None,
        write_tool=None,
        edit_tool=None,
        more_edit_tools=(),
    ),
    Host(
        key=JUNIE,
        name="Junie",
        capabilities_column="Junie CLI",
        fresh_session="/new",
        next_phase_ask=_ASK_FOR_NEXT_PHASE,
        sets_plugin_root=False,
        plugin_root_unset="CLAUDE_PLUGIN_ROOT unset - Junie expands it only in"
                          " hooks; skills use the relative path.",
        install_lines=(
            "Junie:       install maj0rpain/orchestrator as a Junie extension"
            " (unverified)",
        ),
        ask_tool="ask_user",
        read_tool=None,
        shell_tool=None,
        write_tool=None,
        edit_tool=None,
        more_edit_tools=(),
    ),
    Host(
        key=ANTIGRAVITY,
        name="Antigravity",
        capabilities_column="Antigravity CLI",
        fresh_session="/clear",
        next_phase_ask=_ASK_FOR_NEXT_PHASE,
        sets_plugin_root=False,
        plugin_root_unset="CLAUDE_PLUGIN_ROOT unset - Antigravity sets"
                          " PLUGIN_ROOT only in hooks; skills use the"
                          " relative path.",
        install_lines=(
            "Antigravity: agy plugin install <path-to-orchestrator-clone>",
        ),
        ask_tool="ask_question",
        read_tool="read_file",
        shell_tool="run_command",
        write_tool="write_file",
        edit_tool="edit_file",
        more_edit_tools=("replace_file_content", "multi_replace_file_content",
                         "write_to_file"),
    ),
)})

# The no-host defaults, for when no host is detected or ORCHESTRATOR_HOST
# names no row: never a row keyed by "", which would make "" look like a
# known host.
NO_HOST_FRESH_SESSION = "a fresh session"
NO_HOST_PLUGIN_ROOT_UNSET = ("CLAUDE_PLUGIN_ROOT unset - only Claude Code sets"
                             " it; skills use the relative path.")
ALL_HOSTS_INSTALL_LINES: Tuple[str, ...] = tuple(
    line for row in HOSTS.values() for line in row.install_lines)

# Each flow command's fallback: the orch-flow section it routes to.
FLOW_SECTIONS = {
    "start": "Starting a flow",
    "next": "Next phase",
    "redo": "Redo",
    "abort": "Abort",
    "finish": "Finish",
}


def host_detect(env: Mapping[str, str]) -> str:
    """CLAUDE, JUNIE, ANTIGRAVITY, or "" when no signal is present
    (orch.sh run by hand in a terminal). ORCHESTRATOR_HOST names the host
    outright; Antigravity and Junie are checked before Claude, since a
    session started from a Claude Code terminal inherits CLAUDECODE."""
    if env.get("ORCHESTRATOR_HOST", ""):
        return env["ORCHESTRATOR_HOST"]
    if env.get("ANTIGRAVITY_AGENT", "") or env.get("ANTIGRAVITY_CONVERSATION_ID", ""):
        return ANTIGRAVITY
    if env.get("JUNIE_EXTENSION_ROOT", "") or env.get("JUNIE_SHIM_PATH", ""):
        return JUNIE
    if env.get("CLAUDECODE", "") == "1" or env.get("CLAUDE_PLUGIN_ROOT", ""):
        return CLAUDE
    return ""


def known_host(env: Mapping[str, str]) -> Optional[Host]:
    """The detected host's row of HOSTS, or None when no host is detected
    or ORCHESTRATOR_HOST names no row: the one place that tells a known
    host from an unknown value, which host_detect returns raw."""
    return HOSTS.get(host_detect(env))


def host_from_project_path(project_path: str) -> str:
    """The payload host rule: JUNIE for a non-empty project_path, which
    Claude Code's payload never carries, and CLAUDE otherwise (no key, "",
    null, an empty or unreadable payload, as the hook reader already read
    it). ORCHESTRATOR_HOST is ignored: a hook must behave identically
    whatever the shell exports, and a stray export in a user's profile must
    not disarm the edit guard."""
    return JUNIE if project_path else CLAUDE


def hook_host(named_host: str, project_path: str) -> str:
    """The host a hook serves: ANTIGRAVITY when <named_host>, the host
    hook.py's `--host` named, is it - Antigravity's root hooks.json names its
    host outright, and its payload carries no project_path - else the payload
    rule, host_from_project_path, for Claude Code and Junie."""
    if named_host == ANTIGRAVITY:
        return ANTIGRAVITY
    return host_from_project_path(project_path)


def plugin_cmd(env: Mapping[str, str], command: str, fallback: str) -> str:
    """The plugin command <command> as the host names it: the slash command
    alone on Claude Code, else with <fallback>, what to run in its place."""
    if host_detect(env) == CLAUDE:
        return "/orchestrator:" + command
    return "/orchestrator:%s (or %s)" % (command, fallback)


def flow_cmd(env: Mapping[str, str], command: str) -> str:
    """The flow command <command> as the host names it, its fallback the
    orch-flow section it routes to; dies on a command that is none."""
    section = FLOW_SECTIONS.get(command)
    if section is None:
        from orch.common import die

        die("flow_cmd: unknown command: " + command)
    return plugin_cmd(env, command, "orch-flow's %s section" % section)


def finding_triage_cmd(env: Mapping[str, str]) -> str:
    """Finding triage, its fallback the skill the command runs, since finding
    triage is no orch-flow section."""
    return plugin_cmd(env, "finding-triage", "the orch-finding-triage skill")


def next_phase_cmd(env: Mapping[str, str]) -> str:
    """How to start the next phase in a fresh session, in the host's own
    words: the Next line of a block that ends a session. The known host's
    row gives its fresh session and its ask, or flow_cmd's name for the next
    command when it has none (docs/host-capabilities.md, "Start a fresh
    session"); with no known host it is the no-host wording."""
    row = known_host(env)
    if row is None:
        return NO_HOST_FRESH_SESSION + ", then " + flow_cmd(env, "next")
    return row.fresh_session + ", then " + (row.next_phase_ask or flow_cmd(env, "next"))


def print_next_block(env: Mapping[str, str], headline: str) -> None:
    """Prints a block that ends a session: <headline>, a blank line, then the
    indented Next line naming the fresh session to start
    (next_phase_cmd)."""
    print("%s\n\n  Next: %s" % (headline, next_phase_cmd(env)))
