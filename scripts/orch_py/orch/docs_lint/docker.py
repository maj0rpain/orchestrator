"""The docs linter's Docker and autopilot rules: the build context's
.dockerignore keeps .gitignore's Secrets out of the image (#1497), every build
arg docker/compose.yaml interpolates is named in docker/.env.example (#1569),
the autopilot service's CPU and memory limits read ORCH_CPUS and ORCH_MEMORY
(#1587), the env example names every autopilot setting's variable and
ORCH_PARALLEL (#3103, #4502), and the clone directory is one path everywhere
(#3046)."""
from __future__ import annotations

import re
from typing import List

from orch import autopilot, autopilot_container
from orch.common import lines_of, trim
from orch.docs_lint.markdown import judge_files, judge_together

COMPOSE = "docker/compose.yaml"
ENV_EXAMPLE = "docker/.env.example"
DOCKERFILE = "docker/Dockerfile"
ENTRYPOINT_MODULE = "scripts/orch_py/orch/autopilot_container.py"
_SERVICE_END = re.compile("(  )?[^ ]")
_PIN = re.compile(" *ORCH_CLONE_DIR: *")
_REPO_MOUNT = re.compile(" *- *repo:")
_MOUNT_TARGET = re.compile("[^:]*:([^: ]*)")
_IMAGE_DIR = re.compile(".*mkdir -p ([^ ]*)")
SETTINGS_MODULE = "scripts/orch_py/orch/autopilot.py"
_BUILD_ARG = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)")

SECRETS_HEADER = "# Secrets"


def secrets_patterns(lines: List[str]) -> List[str]:
    """The lines of the # Secrets block of .gitignore's <lines>: those after
    its header line (trailing whitespace allowed), up to the first blank or
    comment line."""
    found: List[str] = []
    inside = False
    for line in lines:
        if line.startswith(SECRETS_HEADER) and not trim(line[len(SECRETS_HEADER):]):
            inside = True
        elif inside and (not trim(line) or line.startswith("#")):
            break
        elif inside:
            found.append(line)
    return found


def dockerignore_form(pattern: str) -> str:
    """A .gitignore pattern in its .dockerignore form: a rooted one with its
    first / dropped, one holding a / before its last character as it is, and
    any other matched at every depth, its ! kept in front."""
    bare = pattern[1:] if pattern.startswith("!") else pattern
    if bare.startswith("/"):
        return pattern.replace("/", "", 1)
    if "/" in bare[:-1]:
        return pattern
    return "!**/" + bare if pattern.startswith("!") else "**/" + pattern


def scan_dockerignore_secrets(root: str) -> List[str]:
    """One line per pattern of .gitignore's # Secrets block whose
    .dockerignore form .dockerignore does not list, or one line when
    .gitignore has no # Secrets block. The build context is the plugin root,
    so .dockerignore must keep the filled-in secrets out of the image."""
    def judge(gitignore: List[str], dockerignore: List[str]) -> List[str]:
        patterns = secrets_patterns(gitignore)
        if not patterns:
            return [".gitignore: no # Secrets block"]
        return [".dockerignore: does not list " + want
                for want in map(dockerignore_form, patterns) if want not in dockerignore]

    return judge_together(root, ((".gitignore", "its # Secrets block"),
                                 (".dockerignore", "its secrets patterns")), judge)


def indent(line: str) -> int:
    """The number of spaces <line> starts with."""
    return len(line) - len(line.lstrip(" "))


def structural(line: str) -> bool:
    """Whether a compose file's <line> is YAML structure: false for a blank
    line and a comment line, which YAML allows anywhere. The one test both
    compose readers skip lines by."""
    text = trim(line)
    return bool(text) and not text.startswith("#")


def compose_block(lines: List[str], key: str) -> List[str]:
    """The structural lines indented under every `<key>:` line of a compose
    file's <lines>, up to the next structural line at that depth or
    shallower. The one reader both the build-arg and clone-directory rules
    use."""
    opener = re.compile(" *" + re.escape(key) + ":")
    found: List[str] = []
    depth = None
    for line in filter(structural, lines):
        if opener.match(line):
            depth = indent(line)
        elif depth is not None:
            if indent(line) <= depth:
                depth = None
            else:
                found.append(line)
    return found


def names_variable(lines: List[str], variable: str) -> bool:
    """Whether a line of <lines> sets <variable>, commented out or not: any
    #s, any spaces, then `<variable>=`."""
    setting = re.compile("#* *" + re.escape(variable) + "=")
    return any(setting.match(line) for line in lines)


def scan_build_args(root: str) -> List[str]:
    """One line per variable compose interpolates in a build.args block that
    docker/.env.example does not name, each once in byte order: compose reads
    build.args from the project env file (#1569)."""
    def judge(compose: List[str], example: List[str]) -> List[str]:
        block = compose_block(compose, "args")
        interpolated = sorted({name for line in block for name in _BUILD_ARG.findall(line)})
        return [ENV_EXAMPLE + ": does not name build arg " + name
                for name in interpolated if not names_variable(example, name)]

    return judge_together(root, ((COMPOSE, "its build.args block"),
                                 (ENV_EXAMPLE, "its build arg names")), judge)


def compose_limit_breaks(root: str, variable: str, *keys: str) -> List[str]:
    """One line per break of the rule that docker/compose.yaml sets each
    <key>, indented, to ${<variable>:-0} (0 = no limit when unset) and
    docker/.env.example mentions <variable>. The one scanner behind the CPU
    and memory rules."""
    def judge_limits(path: str, lines: List[str]) -> List[str]:
        return ["%s: autopilot has no %s: ${%s:-0} line" % (path, key, variable)
                for key in keys
                if not any(re.fullmatch(" +%s: \\$\\{%s:-0\\}"
                                        % (re.escape(key), re.escape(variable)), line)
                           for line in lines)]

    def judge_mention(path: str, lines: List[str]) -> List[str]:
        if any(variable in line for line in lines):
            return []
        return ["%s: does not mention %s" % (path, variable)]

    return (judge_files(root, (COMPOSE,), "its %s limits" % variable, judge_limits)
            + judge_files(root, (ENV_EXAMPLE,), "its %s mention" % variable, judge_mention))


def setting_names() -> List[str]:
    """orch.autopilot's AUTOPILOT_SETTING_NAMES, read when the rule runs, one
    name per line as the list prints them; none when the list is missing,
    holds a name that is not text, or starts with an empty name."""
    try:
        names = lines_of("".join(name + "\n"
                                 for name in getattr(autopilot, "AUTOPILOT_SETTING_NAMES", ())))
    except TypeError:
        return []
    return names if names and names[0] else []


def scan_autopilot_env(root: str) -> List[str]:
    """One line per autopilot setting whose ORCH_<NAME> variable
    docker/.env.example does not name, then one when it does not name
    ORCH_PARALLEL, the parallel cap's variable (#4502); or one line when no
    setting names are read (#3103)."""
    names = setting_names()
    if not names:
        return [SETTINGS_MODULE + ": no AUTOPILOT_SETTING_NAMES read"]
    variables = [autopilot.setting_variable(name) for name in names]
    variables.append(autopilot_container.PARALLEL_VARIABLE)

    def judge(path: str, lines: List[str]) -> List[str]:
        return [path + ": does not name " + variable
                for variable in variables if not names_variable(lines, variable)]

    return judge_files(root, (ENV_EXAMPLE,), "its autopilot setting names", judge)


def autopilot_service(lines: List[str]) -> List[str]:
    """The structural lines of a compose file's <lines> under each
    `  autopilot:` line, up to the next structural line indented two spaces
    or none."""
    found: List[str] = []
    inside = False
    for line in filter(structural, lines):
        if line.startswith("  autopilot:"):
            inside = True
        elif inside and _SERVICE_END.match(line):
            inside = False
        elif inside:
            found.append(line)
    return found


def clone_dir_default() -> str:
    """orch.autopilot_container's CLONE_DIR_DEFAULT, read when the rule runs;
    empty when it is missing or not text."""
    default = getattr(autopilot_container, "CLONE_DIR_DEFAULT", "")
    return default if isinstance(default, str) else ""


def first_match(lines: List[str], pattern) -> str:
    """The rest of the first line of <lines> that <pattern> matches the start
    of, after the match; empty when none does."""
    for line in lines:
        found = pattern.match(line)
        if found:
            return line[found.end():]
    return ""


def _clone_dir_breaks(compose: List[str], dockerfile: List[str]) -> List[str]:
    """scan_clone_dir's lines for the compose file's lines <compose> and the
    Dockerfile's lines <dockerfile>."""
    service = autopilot_service(compose)
    pin = first_match(compose_block(service, "environment"), _PIN)
    mount = ""
    for line in service:
        if _REPO_MOUNT.match(line):
            mount = _MOUNT_TARGET.match(line).group(1)
            break
    default = clone_dir_default()
    image = ""
    for line in dockerfile:
        if "mkdir -p /home" in line:
            image = _IMAGE_DIR.match(line).group(1)
            break
    found: List[str] = []
    if not pin:
        found.append(COMPOSE + ": autopilot does not pin ORCH_CLONE_DIR in its environment")
    if not mount:
        found.append(COMPOSE + ": autopilot does not mount the repo volume")
    if "${" in pin:
        found.append(COMPOSE + ": the ORCH_CLONE_DIR pin is not a literal path")
    if "${" in mount:
        found.append(COMPOSE + ": the repo volume's mount target is not a literal path")
    if pin and mount and pin != mount:
        found.append("%s: ORCH_CLONE_DIR (%s) is not the repo volume's mount target (%s)"
                     % (COMPOSE, pin, mount))
    if pin and default != pin:
        found.append("%s: the ORCH_CLONE_DIR default, CLONE_DIR_DEFAULT (%s), is not the pinned %s"
                     % (ENTRYPOINT_MODULE, default or "none", pin))
    if pin and image != pin:
        found.append("%s: the directory the image creates (%s) is not the pinned %s"
                     % (DOCKERFILE, image or "none", pin))
    return found


def scan_clone_dir(root: str) -> List[str]:
    """One line per break of the rule that the clone is always on the repo
    volume (#3046): the autopilot service pins ORCH_CLONE_DIR in its
    environment to the volume's mount target, and the entrypoint's default
    (orch.autopilot_container's CLONE_DIR_DEFAULT) and the directory the image
    creates are that path."""
    return judge_together(root, ((COMPOSE, "its autopilot service"),
                                 (DOCKERFILE, "its clone directory")), _clone_dir_breaks)
