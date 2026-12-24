"""autopilot-up: `scripts/autopilot-up.py [--fresh] [--force] [name...]`
brings the autopilot compose projects up from the plugin checkout: docker/.env
as the default project and each docker/.env.<name> as project <name> (never
.env.example). A docker/.env.default is refused with a failed line of its
own, because `default` means docker/.env. It creates a project not yet
created and rebuilds one that exists, which is how a plugin update reaches
autopilot: the plugin is baked into the image at build. It builds a
project's image (`compose build`) before it checks whether the project is
busy, then recreates its container with `compose up -d`, which never builds:
a pickup started during the build is seen by the check. A project found busy
has its image built but its container not recreated.

  name     only these projects; `default` means docker/.env
  --fresh  build with --pull --no-cache, refreshing the base image and
           Claude Code
  --force  recreate a project whose container is running a phase session or
           a pickup in progress

It prints an `engine:` line, then one summary line per project: env file,
project name, outcome (created, rebuilt, skipped, failed) and the plugin
version and checkout commit baked in. A failed project does not stop the
others; the exit is non-zero when any failed. It runs no git command that
changes anything, and warns when the checkout has uncommitted changes.

After a project's successful build, whether its container was then
recreated, the project was skipped or its up failed, it removes the images
the project used before that neither its image names nor its containers use
any more, never forced; a refusal is a warning. So a busy project's container
keeps its image until a later run recreates it, and a failed build removes
nothing. An old image Docker already removed itself (the build does on the
containerd image store) is skipped without a warning. It never prunes the
shared build cache or images: `docker builder prune` and `docker image prune`
are the manual reclaims.

A port of the deleted autopilot-up.sh, output for output. Every docker call goes through
orch.docker's adapter, picked from the env main is given.
"""
from __future__ import annotations

import locale
import os
import re
from typing import List, Mapping, NamedTuple, Optional, Sequence, Tuple

from orch import docker as docker_adapter
from orch.common import die, read_raw, stdout_write, subshell, warn
from orch.docker import Compose, compose_of
from orch.git import Git
from orch.space_class import SPACE_CLASS

# The busy probe, run by plain sh inside the container so that it works against
# an image built before this script existed: one "<issue> <phase>" line per
# live issue. An issue's record is chosen as the Liveness module chooses
# it: its run record when it has one, alive or not, else its tick record
# (the record a pickup holds between the claim and the run record, and a merge
# queue step while it holds its claim). The alive test is the probe's own, not
# the Liveness module's: a record is
# alive when it is a pid and start time matching field 22 of the pid's
# /proc stat, or a bare pid that kill -0 accepts (kept for run records
# from older images). A run's phase comes from its newest session log by
# modification time, a name of the shape the Liveness module's LOG_NAME
# matches (<issue>-<phase>-<YYYYMMDD-HHMMSS>.log; the shell cannot share the
# pattern, so the glob and the grep -E filter spell it out), or ?; a live
# tick record prints "pickup", a merge queue step's too, since neither has a
# log. The text is sent with each container exec, so an image built before it
# runs it too.
PROBE = '''d="${ORCH_CLONE_DIR:-/home/orch/repo}/.orchestrator/autopilot"
alive() {
  read -r p st x <"$1"
  if [ -n "$st" ]; then
    s=$(cat "/proc/$p/stat" 2>/dev/null) || return 1
    s=${s##*) }
    set -- $s
    [ "${20}" = "$st" ] || return 1
  else
    kill -0 "$p" 2>/dev/null || return 1
  fi
}
for f in "$d"/run/*.pid; do
  [ -e "$f" ] || continue
  alive "$f" || continue
  i=$(basename "$f" .pid)
  l=$(ls -t "$d"/logs/"$i"-*-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9].log 2>/dev/null |
    grep -E "/$i-"'[^-/]+-[0-9]{8}-[0-9]{6}[.]log$' | sed -n 1p)
  ph="?"
  if [ -n "$l" ]; then
    ph=${l##*/}
    ph=${ph#"$i"-}
    ph=${ph%%-*}
  fi
  echo "$i $ph"
done
for f in "$d"/run/*.tick; do
  [ -e "$f" ] || continue
  i=$(basename "$f" .tick)
  [ -e "$d/run/$i.pid" ] && continue
  alive "$f" || continue
  echo "$i pickup"
done'''

# The manifest's version line, and the value autopilot-up.sh's sed took from
# it; a version line not of that shape is read whole, as the sed printed it.
VERSION_LINE = re.compile("^%s*\"version\"" % SPACE_CLASS)
VERSION_VALUE = re.compile("^%s*\"version\"%s*:%s*\"([^\"]*)\".*"
                           % (SPACE_CLASS, SPACE_CLASS, SPACE_CLASS))
# A field separator of the probe's lines, as awk's default reads them.
FIELDS = re.compile("[ \t]+")


def plugin_version(root: str) -> str:
    """The version the plugin manifest under <root> names; "" when it names
    none or cannot be read."""
    text = read_raw(os.path.join(root, ".claude-plugin", "plugin.json")) or ""
    for line in text.split("\n"):
        if VERSION_LINE.match(line):
            return VERSION_VALUE.sub(r"\1", line, count=1)
    return ""


class Target(NamedTuple):
    """A project to bring up: its env <file> under docker/, its compose
    <project> name (None for docker/.env's default project, and for a refused
    target, whose project is never read), the <label> its failure lines start
    with, and the <refusal> that keeps it from coming up at all (None when it
    may)."""
    file: str
    project: Optional[str]
    label: str
    refusal: Optional[str] = None


# docker/.env's project: the argument `default` names it, and discovery
# brings it up when docker/.env exists.
DEFAULT_TARGET = Target(file=".env", project=None, label="default")
# The env file discovery leaves out, and the one it refuses: `default` is the
# argument's word for docker/.env, so a .env.default could never be named.
EXAMPLE_FILE = ".env.example"
RESERVED_FILE = ".env.default"
# The failure text discovery gives a .env.default.
RESERVED_REFUSAL = "default is reserved for docker/.env; rename docker/" + RESERVED_FILE
# The failure text of a target with no env file under docker/, formatted with
# the file: the missing-file line and the argument `example`'s refusal.
NO_ENV_FILE = "no env file docker/%s"


def discovered_targets(docker_dir: str) -> List[Target]:
    """The projects docker/ holds: the default project for .env, then one
    per .env.<name> but .env.example, in the order autopilot-up.sh's .env.*
    glob gave: the collation of the process's LC_COLLATE, which the entry
    script takes from the environment (code points in the C locale). A
    .env.default is a refused target at its place in that order."""
    has_env = os.path.isfile(os.path.join(docker_dir, DEFAULT_TARGET.file))
    targets = [DEFAULT_TARGET] if has_env else []
    try:
        entries = sorted(os.listdir(docker_dir), key=locale.strxfrm)
    except OSError:
        entries = []
    for entry in entries:
        if not entry.startswith(".env.") or entry == EXAMPLE_FILE:
            continue
        if not os.path.isfile(os.path.join(docker_dir, entry)):
            continue
        if entry == RESERVED_FILE:
            targets.append(Target(file=entry, project=None, label=entry,
                                  refusal=RESERVED_REFUSAL))
        else:
            name = entry[len(".env."):]
            targets.append(Target(file=entry, project=name, label=name))
    return targets


def named_target(name: str) -> Target:
    """The project the argument <name> names: `default` is docker/.env's,
    `example` is refused whether or not docker/.env.example exists, and any
    other <name> is docker/.env.<name>'s project <name>."""
    if name == "default":
        return DEFAULT_TARGET
    if name == "example":
        return Target(file=EXAMPLE_FILE, project=None, label=name,
                      refusal=NO_ENV_FILE % EXAMPLE_FILE)
    return Target(file=".env." + name, project=name, label=name)


def busy_list(live: str) -> str:
    """The probe's "<issue> <phase>" lines as `#<issue> <phase>`, joined by
    ", ", blank lines skipped."""
    items = []
    for line in live.split("\n"):
        fields = [field for field in FIELDS.split(line) if field]
        if fields:
            items.append("#%s %s" % (fields[0], fields[1] if len(fields) > 1 else ""))
    return ", ".join(items)


class Up:
    """One run's projects, each brought up on the adapter <docker> from
    <docker_dir>, every summary naming <baked>."""

    def __init__(self, docker, docker_dir: str, env: Mapping[str, str], baked: str,
                 fresh: bool, force: bool) -> None:
        self.docker = docker
        self.docker_dir = docker_dir
        self.env = env
        self.baked = baked
        self.fresh = fresh
        self.force = force

    def image_ids(self, compose: Compose) -> List[str]:
        """The project's image IDs, `sha256:` stripped, duplicates dropped:
        those its image names point to, then its containers' image IDs. A
        lookup that fails or finds nothing adds none."""
        ids: List[str] = []

        def add(image_id: str) -> None:
            if image_id.startswith("sha256:"):
                image_id = image_id[len("sha256:"):]
            if image_id.strip() and image_id not in ids:
                ids.append(image_id)

        for image in self.docker.image_names(compose):
            for image_id in self.docker.image_ids(image, self.env):
                add(image_id)
        for image_id in self.docker.container_image_ids(compose):
            add(image_id)
        return ids

    def remove_replaced(self, compose: Compose, old_ids: Sequence[str]) -> None:
        """After a successful build, whatever the project's outcome, removes
        each of <old_ids> that is not one of the project's new IDs and still
        exists, never forced; a refusal warns. One Docker already removed
        (the containerd image store's build deletes the image it replaced) is
        skipped with no warning."""
        new_ids = self.image_ids(compose)
        if not new_ids:
            return
        for image_id in old_ids:
            if image_id in new_ids:
                continue
            # The quiet read cannot tell "no such image" from another failed
            # lookup, so any failure reads as already removed: a daemon that
            # fails it straight after a successful build only misses a warning.
            if not self.docker.image_ids(image_id, self.env):
                continue
            if not self.docker.image_rm(image_id, self.env):
                warn("warning: could not remove image %s" % image_id)

    def busy(self, compose: Compose) -> str:
        """What the project's running container is busy with, "" when none
        runs or it is idle. A failed `ps -q` or probe reads as unknown, never
        as idle, naming the read that failed."""
        running = self.docker.has_running(compose)
        if running is None:
            return "unknown (ps failed)"
        if not running:
            return ""
        live = self.docker.probe(compose, PROBE)
        if live is None:
            return "unknown (probe failed)"
        return busy_list(live)

    def up_unless_busy(self, compose: Compose,
                       existing: Optional[bool]) -> Tuple[str, str]:
        """Ups the built project unless it is busy and not forced: its
        summary line's outcome and detail. <existing> is whether it had a
        container before the build, None when that could not be read."""
        # Read after the build, which can run for minutes while the old
        # container's watcher picks up an issue: the up acts on this answer.
        busy = self.busy(compose)
        if busy and not self.force:
            return "skipped", "busy: " + busy
        if not self.docker.up(compose, recreate=bool(busy)):
            return "failed", self.baked
        # A container list that could not be read (None) claims no fresh
        # project: only a read listing none is `created`.
        outcome = "created" if existing is False else "rebuilt"
        killed = " forced: killed " + busy if busy else ""
        return outcome, self.baked + killed

    def project(self, target: Target) -> bool:
        """Brings <target> up: whether it did not fail. A refused target, or
        one whose env file is missing, fails with its label's line."""
        file, project = target.file, target.project
        if target.refusal is not None:
            stdout_write("%s  failed  %s\n" % (target.label, target.refusal))
            return False
        if not os.path.isfile(os.path.join(self.docker_dir, file)):
            stdout_write("%s  failed  %s\n" % (target.label, NO_ENV_FILE % file))
            return False
        compose = compose_of(self.docker_dir, self.env, file, project)
        pname = self.docker.project_name(compose) or project or "docker"

        def summary_line(outcome: str, detail: str) -> None:
            stdout_write("%-13s (%s)  %-8s %s\n" % (file, pname, outcome, detail))

        existing = self.docker.has_containers(compose)
        # Read before the build, which retags the image.
        old_ids = self.image_ids(compose)
        if not self.docker.build(compose, fresh=self.fresh):
            summary_line("failed", self.baked)
            return False
        outcome, detail = self.up_unless_busy(compose, existing)
        summary_line(outcome, detail)
        # The build is what replaces an image, so every outcome after it
        # reaches this one removal.
        self.remove_replaced(compose, old_ids)
        return outcome != "failed"


def run(argv: Sequence[str], env: Mapping[str, str], root: str) -> int:
    fresh = force = False
    named: List[Target] = []
    for arg in argv:
        if arg == "--fresh":
            fresh = True
        elif arg == "--force":
            force = True
        elif arg.startswith("-"):
            die("unknown option " + arg, 2)
        else:
            named.append(named_target(arg))
    docker = docker_adapter.adapter(env)
    engine = docker.engine(env)
    if engine is None:
        die("docker info failed; is Docker running?")
    stdout_write("engine: %s\n" % engine)
    root_git = Git(env=env).at(root)
    commit = root_git.short_head() or "unknown"
    baked = "orchestrator %s @ %s" % (plugin_version(root) or "unknown", commit)
    status = root_git.status()
    if isinstance(status, str) and status:
        warn("warning: the checkout has uncommitted changes; the build uses the working tree")
    docker_dir = os.path.join(root, "docker")
    up = Up(docker, docker_dir, env, baked, fresh, force)
    failed = False
    for target in named or discovered_targets(docker_dir):
        if not up.project(target):
            failed = True
    return 1 if failed else 0


def main(argv: Sequence[str], env: Mapping[str, str], root: str) -> int:
    """autopilot-up's arguments <argv>, run in <env> on the plugin checkout
    <root>: its exit status, a death's included."""
    return subshell(lambda: run(argv, env, root))
