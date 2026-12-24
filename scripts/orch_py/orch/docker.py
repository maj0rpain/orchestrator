"""The docker adapter: the one place the plugin runs `docker`.

Each operation is named for what its caller, autopilot-up (orch.autopilot_up),
needs, as the gh and git adapters' are (ADR-0033). A compose operation
takes the directory and the environment its `docker` runs in, in its Compose:
the plugin checkout's docker/ directory, and an environment holding
ORCH_ENV_FILE, the project's env file, which it also passes as --env-file,
with -p <project> for a named project. A project whose compose file is no file
in that directory has it in its Compose too, and it goes to compose on stdin.
The other operations - engine, volumes, project_has_containers, image_ids and
image_rm - take only the environment, and run `docker` in the current
directory.

Docker's own output for a build, an up and an image removal goes to stderr,
as the deleted autopilot-up.sh's `>&2` sent it; the reads capture stdout, and the image
reads drop docker's stderr, as its `2>/dev/null` did. A `docker` that cannot
be started counts as a failed run.

adapter() is the factory: the fake (orch.docker_fake) whenever
ORCH_DOCKER_FAKE_STORE is set, else the real adapter.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import List, Mapping, NamedTuple, Optional

from orch.space_class import SPACE_CLASS

# A compose project's name line in `docker compose config`, as
# autopilot-up.sh's sed read it.
NAME_LINE = re.compile("name:" + SPACE_CLASS + "*")

# The service the busy probe runs in.
SERVICE = "autopilot"


class Compose(NamedTuple):
    """One compose project's calls: run in <cwd> with <env>, its env file
    <file> (relative to <cwd>), and <project> its -p name, None for the
    default project, which takes none. <document> is its compose file's text,
    None where compose finds the file in <cwd> itself."""

    cwd: str
    env: Mapping[str, str]
    file: str
    project: Optional[str]
    document: Optional[str] = None

    def argv(self, *args: str) -> List[str]:
        """`docker compose`'s arguments for <args> in this project."""
        project = [] if self.project is None else ["-p", self.project]
        from_stdin = [] if self.document is None else ["-f", "-"]
        return ["compose", "--env-file", self.file, *project, *from_stdin, *args]


def compose_of(docker_dir: str, env: Mapping[str, str], file: str,
               project: Optional[str]) -> Compose:
    """The Compose of the project whose env file is <file> in <docker_dir>:
    <env> with ORCH_ENV_FILE set to <file>."""
    return Compose(docker_dir, dict(env, ORCH_ENV_FILE=file), file, project)


class Run(NamedTuple):
    """A `docker` run's exit status and its captured stdout ("" when it was
    not captured)."""

    status: int
    out: str


def _printed(run: Run) -> Optional[str]:
    """What <run> printed, trailing newlines stripped; None when it failed."""
    return run.out.rstrip("\n") if run.status == 0 else None


class Docker:
    """The real operations, each a `docker` run."""

    def _run(self, args: List[str], cwd: Optional[str], env: Mapping[str, str],
             capture: bool, quiet: bool = False, stdin: Optional[str] = None) -> Run:
        """`docker <args>` in <cwd> (the current directory when None) with
        <env>: its stdout captured when <capture>, else sent to stderr; its
        stderr dropped when <quiet>, else passed through. It reads <stdin>,
        this process's own when None."""
        sys.stdout.flush()
        sys.stderr.flush()
        try:
            run = subprocess.run(
                ["docker", *args], cwd=cwd, env=dict(env),
                stdout=subprocess.PIPE if capture else 2,
                stderr=subprocess.DEVNULL if quiet else None,
                input=None if stdin is None else stdin.encode("utf-8", "surrogateescape"),
            )
        except OSError:
            return Run(127, "")
        out = run.stdout.decode("utf-8", "surrogateescape") if capture else ""
        return Run(run.returncode, out)

    def _compose(self, compose: Compose, *args: str, capture: bool,
                 quiet: bool = False) -> Run:
        """`docker compose <args>` in the project <compose>, as _run runs
        it."""
        return self._run(compose.argv(*args), compose.cwd, compose.env, capture, quiet,
                         compose.document)

    def engine(self, env: Mapping[str, str]) -> Optional[str]:
        """The name of the engine `docker info` reports; None when it
        fails."""
        return _printed(self._run(["info", "--format", "{{.Name}}"], None, env, capture=True))

    def volumes(self, env: Mapping[str, str]) -> Optional[List[str]]:
        """The names of the engine's volumes; None when they cannot be
        listed."""
        out = _printed(self._run(["volume", "ls", "-q"], None, env, capture=True))
        return None if out is None else out.split()

    def project_has_containers(self, project: str, env: Mapping[str, str]) -> Optional[bool]:
        """Whether the compose project <project> has a container, running or
        not, found by compose's label, which takes none of the project's
        files; None when the lookup fails."""
        out = _printed(self._run(["ps", "-a", "-q", "--filter",
                                  "label=com.docker.compose.project=" + project],
                                 None, env, capture=True))
        return None if out is None else out != ""

    def project_name(self, compose: Compose) -> str:
        """The project's name from the first `name:` line of its `compose
        config`, failed or not; "" when it has none."""
        run = self._compose(compose, "config", capture=True)
        for line in run.out.split("\n"):
            if line.startswith("name:"):
                return NAME_LINE.sub("", line, count=1)
        return ""

    def _lists(self, compose: Compose, *args: str) -> Optional[bool]:
        """Whether `compose <args>` lists anything; None when it fails, so
        a failed read is never taken for an empty one."""
        out = _printed(self._compose(compose, *args, capture=True))
        return None if out is None else out != ""

    def has_containers(self, compose: Compose) -> Optional[bool]:
        """Whether `compose ps -a -q` lists a container of the project,
        running or not; None when it fails."""
        return self._lists(compose, "ps", "-a", "-q")

    def has_running(self, compose: Compose) -> Optional[bool]:
        """Whether `compose ps -q` lists a running container of the
        project; None when it fails."""
        return self._lists(compose, "ps", "-q")

    def probe(self, compose: Compose, script: str) -> Optional[str]:
        """What `sh -c <script>` prints in the project's autopilot container,
        run through `compose exec -T`; None when the run fails."""
        return _printed(self._compose(compose, "exec", "-T", SERVICE, "sh", "-c", script,
                                      capture=True))

    def image_names(self, compose: Compose) -> List[str]:
        """The image names `compose config --images` lists; none when it
        fails."""
        run = self._compose(compose, "config", "--images", capture=True, quiet=True)
        return [line for line in run.out.split("\n") if line]

    def container_image_ids(self, compose: Compose) -> List[str]:
        """The image IDs of the project's containers, `compose images -q`, as
        docker prints them; none when it fails."""
        run = self._compose(compose, "images", "-q", capture=True, quiet=True)
        return [line for line in run.out.split("\n") if line]

    def image_ids(self, image: str, env: Mapping[str, str]) -> List[str]:
        """The IDs `image inspect` prints for the image name <image>, as
        docker prints them; none when it fails."""
        run = self._run(["image", "inspect", "--format", "{{.Id}}", image], None, env,
                        capture=True, quiet=True)
        return [line for line in run.out.split("\n") if line]

    def build(self, compose: Compose, fresh: bool) -> bool:
        """`compose build`, with `--pull --no-cache` when <fresh>: whether it
        succeeded."""
        flags = ["--pull", "--no-cache"] if fresh else []
        return self._compose(compose, "build", *flags, capture=False).status == 0

    def up(self, compose: Compose, recreate: bool) -> bool:
        """`compose up -d`, never building, with --force-recreate when
        <recreate>: whether it succeeded."""
        flag = ["--force-recreate"] if recreate else []
        return self._compose(compose, "up", "-d", *flag, capture=False).status == 0

    def image_rm(self, image: str, env: Mapping[str, str]) -> bool:
        """Removes the image <image>, never forced: whether docker did."""
        return self._run(["image", "rm", image], None, env, capture=False).status == 0


def adapter(env: Optional[Mapping[str, str]] = None) -> Docker:
    """The docker adapter a command runs on: the store-backed fake when
    ORCH_DOCKER_FAKE_STORE is set in <env> (the process's own when None),
    else the real one."""
    env = os.environ if env is None else env
    store = env.get("ORCH_DOCKER_FAKE_STORE", "")
    if store:
        from orch.docker_fake import FakeDocker

        return FakeDocker(store)
    return Docker()
