"""The docker adapter: the one place the plugin runs `docker`.

Each operation is named for what its caller, autopilot-up (orch.autopilot_up),
needs, as the gh and git adapters' are (ADR-0033). A compose operation
takes the directory and the environment its `docker` runs in, in its Compose:
the plugin checkout's docker/ directory, and an environment holding
ORCH_ENV_FILE, the project's env file, which it also passes as --env-file,
with -p <project> for a named project. The other operations - engine,
image_ids and image_rm - take only the environment, and run `docker` in the
current directory.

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
    default project, which takes none."""

    cwd: str
    env: Mapping[str, str]
    file: str
    project: Optional[str]

    def argv(self, *args: str) -> List[str]:
        """`docker compose`'s arguments for <args> in this project."""
        flag = [] if self.project is None else ["-p", self.project]
        return ["compose", "--env-file", self.file, *flag, *args]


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


class Docker:
    """The real operations, each a `docker` run."""

    def _run(self, args: List[str], cwd: Optional[str], env: Mapping[str, str],
             capture: bool, quiet: bool = False) -> Run:
        """`docker <args>` in <cwd> (the current directory when None) with
        <env>: its stdout captured when <capture>, else sent to stderr; its
        stderr dropped when <quiet>, else passed through."""
        sys.stdout.flush()
        sys.stderr.flush()
        try:
            run = subprocess.run(
                ["docker", *args], cwd=cwd, env=dict(env),
                stdout=subprocess.PIPE if capture else 2,
                stderr=subprocess.DEVNULL if quiet else None,
            )
        except OSError:
            return Run(127, "")
        out = run.stdout.decode("utf-8", "surrogateescape") if capture else ""
        return Run(run.returncode, out)

    def _read(self, args: List[str], cwd: Optional[str],
              env: Mapping[str, str]) -> Optional[str]:
        """What `docker <args>` in <cwd> with <env> prints, trailing newlines
        stripped; None when it fails."""
        run = self._run(args, cwd, env, capture=True)
        return run.out.rstrip("\n") if run.status == 0 else None

    def engine(self, env: Mapping[str, str]) -> Optional[str]:
        """The name of the engine `docker info` reports; None when it
        fails."""
        return self._read(["info", "--format", "{{.Name}}"], None, env)

    def project_name(self, compose: Compose) -> str:
        """The project's name from the first `name:` line of its `compose
        config`, failed or not; "" when it has none."""
        run = self._run(compose.argv("config"), compose.cwd, compose.env, capture=True)
        for line in run.out.split("\n"):
            if line.startswith("name:"):
                return NAME_LINE.sub("", line, count=1)
        return ""

    def _lists(self, compose: Compose, *args: str) -> Optional[bool]:
        """Whether `compose <args>` lists anything; None when it fails, so
        a failed read is never taken for an empty one."""
        out = self._read(compose.argv(*args), compose.cwd, compose.env)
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
        return self._read(compose.argv("exec", "-T", SERVICE, "sh", "-c", script),
                          compose.cwd, compose.env)

    def image_names(self, compose: Compose) -> List[str]:
        """The image names `compose config --images` lists; none when it
        fails."""
        run = self._run(compose.argv("config", "--images"), compose.cwd, compose.env,
                        capture=True, quiet=True)
        return [line for line in run.out.split("\n") if line]

    def container_image_ids(self, compose: Compose) -> List[str]:
        """The image IDs of the project's containers, `compose images -q`, as
        docker prints them; none when it fails."""
        run = self._run(compose.argv("images", "-q"), compose.cwd, compose.env,
                        capture=True, quiet=True)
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
        return self._run(compose.argv("build", *flags), compose.cwd,
                         compose.env, capture=False).status == 0

    def up(self, compose: Compose, recreate: bool) -> bool:
        """`compose up -d`, never building, with --force-recreate when
        <recreate>: whether it succeeded."""
        flag = ["--force-recreate"] if recreate else []
        return self._run(compose.argv("up", "-d", *flag), compose.cwd,
                         compose.env, capture=False).status == 0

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
