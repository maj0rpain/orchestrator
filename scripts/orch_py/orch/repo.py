"""The repo pin (#520): the repo every gh call is pinned to, and the repo
noun (ADR-0067), `orch.sh repo show [--name|--host]`, with the bash noun's
usage line, output, exit codes and `orch: ` messages, its bash body gone.

GH_REPO when the caller set it, else the [HOST/]OWNER/REPO parsed from the
checkout's origin remote - never gh's own default repo, which in a fork is the
upstream. The pin hands gh GH_REPO (when the caller left it unset) and, by the
one host rule, GH_HOST whenever the repo itself decides its host: the repo
name's explicit host, or github.com for a repo resolved from origin. A
user-set OWNER/REPO GH_REPO keeps the user's own GH_HOST, set or unset.
"""
from __future__ import annotations

import functools
import re
import subprocess
from typing import Callable, Dict, List, Mapping, NamedTuple, Optional

from orch.common import die, stdout_write

TYPE_CHECKING = False
if TYPE_CHECKING:
    from orch.cli import RunContext

REPO_MISSING = "no GitHub repo to work on"
REPO_CAUSE = REPO_MISSING + ": origin is missing or not a GitHub owner/name"
REPO_REMEDY = REPO_CAUSE + " - set GH_REPO=<owner>/<repo>"
# One segment of a name: only characters a GitHub host, owner or repo name can
# hold.
SEGMENT_PATTERN = r"[A-Za-z0-9._-]+"
# A [HOST/]OWNER/REPO name of such segments: what a link may be built from.
PRINTABLE_NAME_PATTERN = "%s(/%s){1,2}" % (SEGMENT_PATTERN, SEGMENT_PATTERN)
OWNER_NAME_PATTERN = "%s/%s" % (SEGMENT_PATTERN, SEGMENT_PATTERN)


class Repo(NamedTuple):
    """A resolved repo: its [HOST/]OWNER/REPO name, where it came from
    (GH_REPO or origin), the host it pins, empty for none, and whether it
    came from an origin in an SSH form, whose host may be an SSH Host alias
    the ssh translation could not resolve."""

    name: str
    source: str
    host: str
    origin_ssh: bool = False


def ssh_host(host: str) -> str:
    """The hostname `ssh -G` resolves <host> to, or <host> as written when ssh
    is missing, fails or prints no hostname line."""
    try:
        resolved = subprocess.run(
            ["ssh", "-G", "--", host],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return host
    if resolved.returncode != 0:
        return host
    for line in resolved.stdout.decode("utf-8", "replace").split("\n"):
        if line.startswith("hostname "):
            return line[len("hostname "):] or host
    return host


def url_form(url: str) -> str:
    """"ssh" for the two SSH forms (ssh://... and git's scp-like
    [user@]host:path), "plain" for https://, http:// and git://, "" for any
    other string."""
    if url.startswith("ssh://"):
        return "ssh"
    if url.startswith(("https://", "http://", "git://")):
        return "plain"
    if "://" in url:
        return ""
    if ":" in url and "/" not in url.split(":", 1)[0]:
        return "ssh"
    return ""


def repo_host(name: str) -> str:
    """The explicit host of a [HOST/]OWNER/REPO name; "" for OWNER/REPO."""
    return name.split("/", 1)[0] if name.count("/") >= 2 else ""


def owner_name(name: str) -> str:
    """The OWNER/REPO of a [HOST/]OWNER/REPO name, any host dropped -
    repo_host's twin."""
    return name.split("/", 1)[1] if name.count("/") >= 2 else name


def same_repo(one: str, other: str) -> bool:
    """Whether two GitHub repo names name one repo: GitHub's names ignore
    letter case."""
    return one.lower() == other.lower()


def api_url_repo(url: str) -> Optional[str]:
    """The OWNER/REPO of a GitHub REST URL - a repo's, or an issue's under it:
    what follows its first /repos/, so the API's host and path prefix play no
    part; None for a URL that names none."""
    match = re.search(r"/repos/([^/]+/[^/]+)(?:/|$)", url)
    return match.group(1) if match else None


def repo_from_url(url: str, lookup: Callable[[str], str] = ssh_host) -> Optional[str]:
    """[HOST/]OWNER/REPO from a clone URL in any of its forms, with or without
    .git; None for a URL with no host, a host starting with "-", a path that
    is not exactly owner/name, an owner, name or host that is not wholly of
    SEGMENT_PATTERN's characters, or a "?" or "#" anywhere before the path of a
    :// URL. An SSH form's host is first translated through <lookup>
    (`ssh -G`), and the answer is what is checked; every host is then
    lowercased, *.github.com becomes github.com, and github.com is left
    implicit."""
    form = url_form(url)
    if not form:
        return None
    if "://" in url:
        rest = url.split("://", 1)[1]
        if "/" not in rest:
            return None
        authority, path = rest.split("/", 1)
        # Checked before the cuts below, which could drop a query or fragment
        # and leave a good host.
        if "?" in authority or "#" in authority:
            return None
        host = authority.rsplit("@", 1)[-1].split(":", 1)[0]
    else:
        host, path = url.split(":", 1)
        host = host.rsplit("@", 1)[-1]
    if path.endswith("/"):
        path = path[:-1]
    if path.endswith(".git"):
        path = path[: -len(".git")]
    if not re.fullmatch(OWNER_NAME_PATTERN, path):
        return None
    if not host or host.startswith("-"):
        return None
    if form == "ssh":
        host = lookup(host)
    # Checked before *.github.com is folded, which would hide a bad host.
    if not re.fullmatch(SEGMENT_PATTERN, host):
        return None
    host = host.lower()
    if host.endswith(".github.com"):
        host = "github.com"
    return path if host == "github.com" else "%s/%s" % (host, path)


class RepoPin:
    """Resolves the repo once and memoises the answer, a failed resolution
    too, and keeps origin's URL it read. <git> is the git adapter the origin
    is read through; <ssh_lookup> translates an SSH form's host."""

    def __init__(
        self,
        env: Mapping[str, str],
        git,
        ssh_lookup: Callable[[str], str] = ssh_host,
    ) -> None:
        self.env = env
        self.git = git
        self.ssh_lookup = ssh_lookup
        # Origin's URL, None for no origin: read through <git> at most once,
        # by the resolve or by a caller such as doctor's origin check.
        self.origin_url = functools.cache(git.origin_url)
        self._resolved = False
        self._repo: Optional[Repo] = None

    def resolve(self) -> Optional[Repo]:
        if not self._resolved:
            self._repo = self._resolve()
            self._resolved = True
        return self._repo

    def _resolve(self) -> Optional[Repo]:
        preset = self.env.get("GH_REPO", "")
        if preset:
            return Repo(preset, "GH_REPO", repo_host(preset))
        url = self.origin_url()
        if url is None:
            return None
        name = repo_from_url(url, self.ssh_lookup)
        if name is None:
            return None
        return Repo(name, "origin", repo_host(name) or "github.com", url_form(url) == "ssh")

    def gh_host(self) -> str:
        """The GitHub host gh targets for the resolved repo, by the one rule
        the pin follows: the host the repo pins, else (a user-set OWNER/REPO
        GH_REPO) the user's GH_HOST, or github.com when unset, as gh does.
        Call only once the repo resolves."""
        repo = self.resolve()
        return (repo.host if repo is not None else "") or self.env.get("GH_HOST", "") \
            or "github.com"

    def gh_env(self) -> Optional[Dict[str, str]]:
        """The environment a pinned gh call runs with: the pin's own, with
        GH_REPO set when it was unset and GH_HOST set to the host the repo
        pins, if any; None when no repo resolves."""
        repo = self.resolve()
        if repo is None:
            return None
        env = dict(self.env)
        if not env.get("GH_REPO"):
            env["GH_REPO"] = repo.name
        if repo.host:
            env["GH_HOST"] = repo.host
        return env


OPS = "show"

# The flags repo show takes, read from its arguments joined by one space, so
# one empty argument is no flag at all.
SHOW_FLAGS = ("", "--name", "--host")


def run(argv: List[str], context: RunContext, pin: Optional[RepoPin] = None) -> int:
    """`orch.sh repo <op>` in the run's context <context>: a pin on its
    adapter and environment unless a test hands in another."""
    op, rest = (argv[0], argv[1:]) if argv else ("", [])
    if op != "show":
        die("unknown repo op: %s (want %s)" % (op or "<none>", OPS))
    flag = " ".join(rest)
    if flag not in SHOW_FLAGS:
        die("usage: orch.sh repo show [--name|--host]")
    pin = RepoPin(context.env, context.git) if pin is None else pin
    repo = pin.resolve()
    if repo is None:
        die(REPO_REMEDY)
    if flag == "--name":
        stdout_write(repo.name + "\n")
    elif flag == "--host":
        stdout_write(pin.gh_host() + "\n")
    else:
        stdout_write("%s (%s)\n" % (repo.name, repo.source))
    return 0
