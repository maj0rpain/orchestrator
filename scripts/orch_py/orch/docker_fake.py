"""The docker adapter's in-process fake, on an on-disk store.

FakeDocker is the real adapter (orch.docker.Docker) with its one process
boundary, the `docker` run, answered from the directory ORCH_DOCKER_FAKE_STORE
names instead, so each operation builds its arguments and reads its answer as
the real one does. orch.docker.adapter() picks it whenever
ORCH_DOCKER_FAKE_STORE is set.

Each run is recorded, one JSON object a line in `calls`: its argv after
`docker`, its directory, its ORCH_ENV_FILE ("" when unset) and what it was given
on stdin (null for nothing). It answers from
canned files, keyed by project (`default` for a compose call with no -p):

  info, info-fail     `info`'s answer, or its failure
  volumes, volumes-fail
                      `volume ls`'s answer, or its failure
  config.<k>          `compose config`'s answer, else `name: <k>`
  psa.<k>, ps.<k>     `ps -a -q`, compose's and docker's own filtered by the
                      project's label, and `ps -q`
  psa-fail.<k>, ps-fail.<k>
                      `ps -a -q` or `ps -q` failing, with no output
  probe.<k>, probe-fail.<k>
                      the `exec` probe's output, or its failure
  up-fail.<k>, build-fail.<k>
                      `up` or `build` failing
  images.<k>          `config --images`, one image name a line
  cimg.<k>            `images -q`, the containers' image IDs
  img.<name>          the ID `image inspect <name>` answers (`/` and `:` in
                      the name read as `_`), `sha256:` before it; with none
                      the inspect fails as docker's does
  img-after.<name>, cimg-after.<k>
                      what a successful `up` or `build` copies onto
                      img.<name> for each of images.<k>'s names, and what an
                      `up` copies onto cimg.<k>: the images it replaced
  rm-refuse.<id>      `image rm <id>` refused, as an image in use is

The canned files are those of the bash fake it replaces, the deleted
autopilot_up_test.sh's, answered the same way; what docker would print on stderr, and what a build,
an up or an image removal prints, the fake writes to this process's stderr.

DockerStore seeds the store and reads its calls back, for a test.
"""
from __future__ import annotations

import json
import os
import shutil
from typing import List, Mapping, NamedTuple, Optional, Tuple

from orch.common import file_write, read_raw, rm_f_or_raise, stderr_write
from orch.docker import Docker, Run

CALLS = "calls"
# The compose verbs the fake answers, the first of them in the argv picking
# the answer.
VERBS = ("config", "ps", "exec", "up", "build", "images")


def _key(name: str) -> str:
    """An image name as a canned file's suffix: `/` and `:` as `_`."""
    return name.replace("/", "_").replace(":", "_")


class Call(NamedTuple):
    """One recorded `docker` run: its argv after `docker`, the directory it
    ran in, its ORCH_ENV_FILE and what it was given on stdin, None for
    nothing."""

    argv: List[str]
    cwd: str
    env_file: str
    stdin: Optional[str]


class FakeDocker(Docker):
    """The real adapter, its `docker` runs answered from the store at
    <store>."""

    def __init__(self, store: str) -> None:
        self.store = store

    def _path(self, name: str) -> str:
        return os.path.join(self.store, name)

    def _has(self, name: str) -> bool:
        return os.path.isfile(self._path(name))

    def _canned(self, name: str) -> str:
        return read_raw(self._path(name)) or ""

    def _canned_or_fail(self, name: str) -> Tuple[int, str, str]:
        """A read answered from the canned file <name>, or failing with no
        output when the store holds its fail file: <name> with `-fail` after
        its head, the part before its first `.`."""
        head, dot, tail = name.partition(".")
        if self._has(head + "-fail" + dot + tail):
            return 1, "", ""
        return 0, self._canned(name), ""

    def _run(self, args: List[str], cwd: Optional[str], env: Mapping[str, str],
             capture: bool, quiet: bool = False, stdin: Optional[str] = None) -> Run:
        call = {"argv": list(args), "cwd": os.getcwd() if cwd is None else cwd,
                "env_file": env.get("ORCH_ENV_FILE", ""), "stdin": stdin}
        file_write(self._path(CALLS), json.dumps(call) + "\n", append=True)
        status, out, err = self._answer(list(args))
        if not capture:
            err, out = out + err, ""
        if err and not quiet:
            stderr_write(err)
        return Run(status, out)

    def _answer(self, args: List[str]) -> Tuple[int, str, str]:
        """The run's exit status, stdout and stderr."""
        if args[0] == "info":
            return self._canned_or_fail("info")
        if args[0] == "ps":
            project = args[-1].rpartition("=")[2]
            return self._canned_or_fail("psa." + project)
        if args[0] == "volume":
            return self._canned_or_fail("volumes")
        if args[0] == "image":
            return self._image(args)
        rest = args[1:]
        key = rest[rest.index("-p") + 1] if "-p" in rest else "default"
        verb = next((word for word in rest if word in VERBS), "")
        if verb == "images":
            return 0, self._canned("cimg." + key), ""
        if verb == "config":
            if "--images" in rest:
                return 0, self._canned("images." + key), ""
            answer = self._canned("config." + key) if self._has("config." + key) else \
                "name: %s\n" % key
            return 0, answer, ""
        if verb == "ps":
            read = "psa" if "-a" in rest else "ps"
            return self._canned_or_fail(read + "." + key)
        if verb == "exec":
            return self._canned_or_fail("probe." + key)
        if verb in ("up", "build"):
            return self._build(verb, key)
        return 0, "", ""

    def _image(self, args: List[str]) -> Tuple[int, str, str]:
        name = args[-1]
        if args[1] == "inspect":
            if self._has("img." + _key(name)):
                return 0, "sha256:%s\n" % self._canned("img." + _key(name)).rstrip("\n"), ""
            return 1, "", "Error: No such image: %s\n" % name
        if args[1] == "rm":
            if self._has("rm-refuse." + name):
                return 1, "", "Error: conflict: unable to delete %s\n" % name
            return 0, "Deleted: sha256:%s\n" % name, ""
        return 0, "", ""

    def _build(self, verb: str, key: str) -> Tuple[int, str, str]:
        if self._has("%s-fail.%s" % (verb, key)):
            return 1, "", "compose: %s failed\n" % verb
        for name in self._canned("images." + key).split("\n"):
            if name and self._has("img-after." + _key(name)):
                shutil.copyfile(self._path("img-after." + _key(name)),
                                self._path("img." + _key(name)))
        if verb == "up" and self._has("cimg-after." + key):
            shutil.copyfile(self._path("cimg-after." + key), self._path("cimg." + key))
        return 0, "", "compose: %s ok\n" % verb


class DockerStore:
    """Seeds the fake's store at <store> and reads back the calls made on
    it. A project is keyed `default` for the default project, else by its
    name."""

    def __init__(self, store: str) -> None:
        self.store = store
        os.makedirs(store, exist_ok=True)

    def _put(self, name: str, *lines: str) -> None:
        file_write(os.path.join(self.store, name), "".join(line + "\n" for line in lines))

    def _drop(self, name: str) -> None:
        rm_f_or_raise(os.path.join(self.store, name))

    def engine(self, name: str) -> None:
        """`docker info` names the engine <name>."""
        self._put("info", name)

    def info_fails(self) -> None:
        self._drop("info")
        self._put("info-fail")

    def volumes(self, *names: str) -> None:
        """The engine has the volumes <names>."""
        self._put("volumes", *names)

    def volumes_fail(self) -> None:
        self._put("volumes-fail")

    def config(self, key: str, *lines: str) -> None:
        """Project <key>'s `compose config` answers <lines>."""
        self._put("config." + key, *lines)

    def containers(self, key: str, *ids: str) -> None:
        """Project <key> has the containers <ids>, running or not."""
        self._put("psa." + key, *ids)

    def running(self, key: str, *ids: str) -> None:
        """Project <key> has the running containers <ids>."""
        self._put("ps." + key, *ids)

    def probe(self, key: str, *lines: str) -> None:
        """The busy probe in project <key>'s container prints <lines>."""
        self._put("probe." + key, *lines)

    def fail(self, what: str, key: str) -> None:
        """Project <key>'s <what> - probe, up, build, ps (`ps -q`, its
        ps-fail.<key>) or psa (`ps -a -q`, its psa-fail.<key>) - fails."""
        self._put("%s-fail.%s" % (what, key))

    def images(self, key: str, *names: str) -> None:
        """Project <key>'s `config --images` lists <names>."""
        self._put("images." + key, *names)

    def image(self, name: str, image_id: Optional[str]) -> None:
        """The image name <name> points at <image_id>; at none when None."""
        if image_id is None:
            self._drop("img." + _key(name))
        else:
            self._put("img." + _key(name), image_id)

    def image_after(self, name: str, image_id: Optional[str]) -> None:
        """After a successful up or build, <name> points at <image_id>; it
        stays where it was when None."""
        if image_id is None:
            self._drop("img-after." + _key(name))
        else:
            self._put("img-after." + _key(name), image_id)

    def container_images(self, key: str, *ids: str) -> None:
        """Project <key>'s `images -q` lists <ids>."""
        self._put("cimg." + key, *ids)

    def container_images_after(self, key: str, *ids: str) -> None:
        """After a successful up, project <key>'s `images -q` lists <ids>."""
        self._put("cimg-after." + key, *ids)

    def rm_refuses(self, image_id: str) -> None:
        """`image rm <image_id>` is refused."""
        self._put("rm-refuse." + image_id)

    def calls(self) -> List[Call]:
        """Every run recorded, in order."""
        text = read_raw(os.path.join(self.store, CALLS)) or ""
        return [Call(**json.loads(line)) for line in text.split("\n") if line]

    def calls_clear(self) -> None:
        self._drop(CALLS)

