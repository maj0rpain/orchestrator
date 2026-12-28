"""autopilot-up: `scripts/autopilot-up.py [--fresh] [--force] [name...]`
brings the autopilot compose projects up from the plugin checkout: docker/.env
as the default project and each docker/.env.<name> as project <name> (never
.env.example). A docker/.env.default is refused with a failed line of its
own, because `default` means docker/.env, and so are a docker/.env.dashboard,
because `dashboard` means the dashboard, and a docker/.env.orch-dashboard,
because that is the dashboard's own project. It creates a project not yet
created and rebuilds one that exists, which is how a plugin update reaches
autopilot: the plugin is baked into the image at build. It builds a
project's image (`compose build`) before it checks whether the project is
busy, then recreates its container with `compose up -d`, which never builds:
a pickup started during the build is seen by the check. A project found busy
has its image built but its container not recreated.

  name     only these projects; `default` means docker/.env, `dashboard` the
           dashboard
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

Last, while docker/dashboard.env exists, it brings up the dashboard, the web
page over all of them, in a compose project of its own (orch.dashboard_compose)
that mounts the repo volume of every autopilot whose env file and volume exist.
It is built, upped, reported and its replaced image removed as an autopilot's
is, but it runs no session, so it is never busy and --force makes no
difference to it. When the volumes cannot be listed it fails before its build.
Without docker/dashboard.env, a dashboard's container still there is left as it
is, and a last line, `skipped`, says how to remove it.

A port of the deleted autopilot-up.sh, output for output, the dashboard aside. Every docker call goes through
orch.docker's adapter, picked from the env main is given.
"""
from __future__ import annotations

import locale
import os
import re
from typing import List, Mapping, NamedTuple, Optional, Sequence

from orch import dashboard_compose
from orch import docker as docker_adapter
from orch.common import die, stdout_write, subshell, warn
from orch.docker import Compose, compose_of
from orch.git import Git
from orch.plugin_manifest import plugin_version

# The busy probe, run by plain sh inside the container so that it works against
# an image built before this script existed: one "<issue> <phase>" line per live
# issue. An issue's record is chosen as the Liveness module chooses it: its run
# record when it has one, alive or not, else its tick record (the record a
# pickup holds between the claim and the run record, and a merge queue step, a
# recovery sync, a `ci` stop or a base stop while it holds its claim). The alive
# test is the probe's own, not the Liveness module's: a record is alive when it
# is a pid and start time matching field 22 of the pid's /proc stat, or a bare
# pid that kill -0 accepts (kept for run records from older images). A run's
# phase comes from its newest session log by modification time, a name of the
# shape the Liveness module's LOG_NAME matches (<issue>-<phase>-<YYYYMMDD-HHMMSS>.log; the shell
# cannot share the pattern, so the glob and the grep -E filter spell it out). A
# run writes its record before it opens a log, so a log older than the run
# record is an earlier session's and gives ?, as no log does. A live tick record
# prints "pickup", that of a merge queue step, a recovery sync, a `ci` stop or a
# base stop too, since none of them has a log. The text is sent with each
# container exec, so an image built before it runs it too.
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
  if [ -n "$l" ] && ! [ "$l" -ot "$f" ]; then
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

# A field separator of the probe's lines, as awk's default reads them.
FIELDS = re.compile("[ \t]+")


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


class Upped(NamedTuple):
    """What upping a built project came to: its summary line's <outcome> word
    and <detail>, and whether it <failed>, which the exit status is read from,
    never from the word."""
    outcome: str
    detail: str
    failed: bool


# docker/.env's project: the argument `default` names it, and discovery
# brings it up when docker/.env exists.
DEFAULT_TARGET = Target(file=".env", project=None, label="default")
# The argument that names the dashboard.
DASHBOARD_NAME = "dashboard"
# The env file discovery leaves out.
EXAMPLE_FILE = ".env.example"
# The names no autopilot may have, each with the file it stands for: the first
# two are the argument's words for those files, so an autopilot of that name
# could never be named, and the last is the dashboard's compose project, which
# the autopilot would share.
RESERVED_NAMES = {DEFAULT_TARGET.label: DEFAULT_TARGET.file,
                  DASHBOARD_NAME: dashboard_compose.SETTINGS_FILE,
                  dashboard_compose.PROJECT: dashboard_compose.SETTINGS_FILE}
# The failure text of such an env file, formatted with the name, the file it
# stands for and the env file.
RESERVED_REFUSAL = "%s is reserved for docker/%s; rename docker/%s"
# The failure text of a target with no env file under docker/, formatted with
# the file: the missing-file line and the argument `example`'s refusal.
NO_ENV_FILE = "no env file docker/%s"


def reserved_target(name: str, label: str) -> Target:
    """The refused target of docker/.env.<name>, whose <name> is reserved,
    its failure line starting with <label>."""
    file = ".env." + name
    return Target(file=file, project=None, label=label,
                  refusal=RESERVED_REFUSAL % (name, RESERVED_NAMES[name], file))


def discovered_targets(docker_dir: str) -> List[Target]:
    """The projects docker/ holds: the default project for .env, then one
    per .env.<name> but .env.example, in the order autopilot-up.sh's .env.*
    glob gave: the collation of the process's LC_COLLATE, which the entry
    script takes from the environment (code points in the C locale). A
    .env.<name> of a reserved name is a refused target at its place in that
    order."""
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
        name = entry[len(".env."):]
        if name in RESERVED_NAMES:
            targets.append(reserved_target(name, label=entry))
        else:
            targets.append(Target(file=entry, project=name, label=name))
    return targets


def named_target(name: str) -> Target:
    """The project the argument <name> names: `default` is docker/.env's,
    `example` is refused whether or not docker/.env.example exists, a reserved
    name is refused too, and any other <name> is docker/.env.<name>'s project
    <name>."""
    if name == "default":
        return DEFAULT_TARGET
    if name == "example":
        return Target(file=EXAMPLE_FILE, project=None, label=name,
                      refusal=NO_ENV_FILE % EXAMPLE_FILE)
    if name in RESERVED_NAMES:
        return reserved_target(name, label=name)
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


def summary_line(file: str, pname: str, outcome: str, detail: str) -> None:
    """Prints the one line of the project <pname>, whose env file is
    <file>."""
    stdout_write("%-13s (%s)  %-8s %s\n" % (file, pname, outcome, detail))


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

    def up_unless_busy(self, compose: Compose, existing: Optional[bool],
                       has_sessions: bool) -> Upped:
        """Ups the built project unless it is busy and not forced: an Upped,
        its summary line's outcome and detail and whether the up failed; a
        busy skip is no failure. <existing> is whether it had a container
        before the build, None when that could not be read. A project that
        <has_sessions> can be busy, any other never is."""
        # Read after the build, which can run for minutes while the old
        # container's watcher picks up an issue: the up acts on this answer.
        busy = self.busy(compose) if has_sessions else ""
        if busy and not self.force:
            return Upped("skipped", "busy: " + busy, failed=False)
        if not self.docker.up(compose, recreate=bool(busy)):
            return Upped("failed", self.baked, failed=True)
        # A container list that could not be read (None) claims no fresh
        # project: only a read listing none is `created`.
        outcome = "created" if existing is False else "rebuilt"
        killed = " forced: killed " + busy if busy else ""
        return Upped(outcome, self.baked + killed, failed=False)

    def compose(self, target: Target) -> Compose:
        """The compose project of <target>."""
        return compose_of(self.docker_dir, self.env, target.file, target.project)

    def project_name(self, target: Target) -> str:
        """The name of <target>'s compose project."""
        return self.docker.project_name(self.compose(target)) or target.project or "docker"

    def project(self, target: Target) -> bool:
        """Brings <target> up: whether it did not fail. A refused target, or
        one whose env file is missing, fails with its label's line."""
        if not os.path.isfile(os.path.join(self.docker_dir, target.file)):
            stdout_write("%s  failed  %s\n" % (target.label, NO_ENV_FILE % target.file))
            return False
        if target.refusal is not None:
            stdout_write("%s  failed  %s\n" % (target.label, target.refusal))
            return False
        compose = self.compose(target)
        return self.built_and_upped(compose, self.project_name(target), has_sessions=True)

    def projects_with_a_volume(self) -> Optional[List[str]]:
        """The compose projects of the autopilots docker/ holds, those not
        named to this run included, whose repo volume exists; None when the
        volumes cannot be listed."""
        volumes = self.docker.volumes(self.env)
        if volumes is None:
            return None
        names = [self.project_name(target) for target in discovered_targets(self.docker_dir)
                 if target.refusal is None]
        # Two env files can name one project, whose volume is mounted once.
        return [name for name in dict.fromkeys(names)
                if dashboard_compose.repo_volume(name) in volumes]

    def has_dashboard_settings(self) -> bool:
        """Whether the settings file that turns the dashboard on exists."""
        return os.path.isfile(os.path.join(self.docker_dir, dashboard_compose.SETTINGS_FILE))

    def has_dashboard_left(self) -> bool:
        """Whether the dashboard has a container though its settings file is
        gone. A lookup that fails warns and finds none."""
        if self.has_dashboard_settings():
            return False
        # A container of the project is then that autopilot's, from before its
        # name was refused, and the removal command would take it down.
        if os.path.isfile(os.path.join(self.docker_dir, ".env." + dashboard_compose.PROJECT)):
            return False
        existing = self.docker.project_has_containers(dashboard_compose.PROJECT, self.env)
        if existing is None:
            warn("warning: could not look for a dashboard left without docker/%s"
                 % dashboard_compose.SETTINGS_FILE)
        return bool(existing)

    def dashboard(self) -> bool:
        """Brings the dashboard up: whether it did not fail. One whose
        settings file is missing fails as an autopilot with no env file
        does."""
        file, pname = dashboard_compose.SETTINGS_FILE, dashboard_compose.PROJECT
        if not self.has_dashboard_settings():
            stdout_write("%s  failed  %s\n" % (DASHBOARD_NAME, NO_ENV_FILE % file))
            return False
        projects = self.projects_with_a_volume()
        if projects is None:
            summary_line(file, pname, "failed", "could not list the volumes")
            return False
        compose = Compose(self.docker_dir, self.env, file, pname,
                          dashboard_compose.compose_document(projects))
        return self.built_and_upped(compose, pname, has_sessions=False)

    def built_and_upped(self, compose: Compose, pname: str, has_sessions: bool) -> bool:
        """Builds the project <compose>, named <pname>, ups it, prints its
        summary line and removes the images it replaced: whether it did not
        fail. <has_sessions> as up_unless_busy takes it."""
        existing = self.docker.has_containers(compose)
        # Read before the build, which retags the image.
        old_ids = self.image_ids(compose)
        if not self.docker.build(compose, fresh=self.fresh):
            summary_line(compose.file, pname, "failed", self.baked)
            return False
        upped = self.up_unless_busy(compose, existing, has_sessions)
        summary_line(compose.file, pname, upped.outcome, upped.detail)
        # The build is what replaces an image, so every outcome after it
        # reaches this one removal.
        self.remove_replaced(compose, old_ids)
        return not upped.failed


def run(argv: Sequence[str], env: Mapping[str, str], root: str) -> int:
    fresh = force = False
    names: List[str] = []
    for arg in argv:
        if arg == "--fresh":
            fresh = True
        elif arg == "--force":
            force = True
        elif arg.startswith("-"):
            die("unknown option " + arg, 2)
        else:
            names.append(arg)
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
    if names:
        targets = [named_target(name) for name in names if name != DASHBOARD_NAME]
        with_dashboard = DASHBOARD_NAME in names
    else:
        targets = discovered_targets(docker_dir)
        with_dashboard = up.has_dashboard_settings()
    dashboard_left = not with_dashboard and up.has_dashboard_left()
    failed = False
    for target in targets:
        if not up.project(target):
            failed = True
    if with_dashboard and not up.dashboard():
        failed = True
    if dashboard_left:
        file = dashboard_compose.SETTINGS_FILE
        summary_line(file, dashboard_compose.PROJECT, "skipped",
                     "no docker/%s; to remove it: %s" % (file, dashboard_compose.REMOVAL))
    return 1 if failed else 0


def main(argv: Sequence[str], env: Mapping[str, str], root: str) -> int:
    """autopilot-up's arguments <argv>, run in <env> on the plugin checkout
    <root>: its exit status, a death's included."""
    return subshell(lambda: run(argv, env, root))
