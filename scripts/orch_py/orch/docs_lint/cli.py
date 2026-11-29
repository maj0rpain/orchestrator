"""The docs linter's CLI: the argument parse, the temp root, the walk of the
registry and the tally it prints, and the git environment the entry runs it
in."""
from __future__ import annotations

import os
import shutil
import signal
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Sequence

from orch.common import stderr_write, stdout_write
from orch.docs_lint.checks import Check, Chosen, Header, Run, Title
from orch.git import Git

USAGE = "docs_lint.py: usage: docs_lint.py [--base-rules]\n"
NO_TEMP = "docs_lint.py: cannot make a temp directory\n"
GIT_ENV_UNLISTED = "docs_lint.py: cannot list git's repo-local variables\n"
# The six commit-identity variables git_env.sh's TEST_GIT_ENV_IDENTITY lists.
GIT_IDENTITY = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE",
                "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE")


def git_env(env: Mapping[str, str]) -> Optional[Dict[str, str]]:
    """A copy of <env> with every variable `git rev-parse --local-env-vars`
    lists (GIT_DIR, GIT_INDEX_FILE, ... - git's own list) and the six identity
    variables gone, and GIT_TERMINAL_PROMPT=0, as git_env.sh's
    test_git_env_clear leaves a suite's; other GIT_* knobs, GIT_TRACE among
    them, stay. None when git cannot list its variables."""
    local = Git(env=env).local_env_vars()
    if not local:
        return None
    gone = set(local) | set(GIT_IDENTITY)
    cleared = {name: value for name, value in env.items() if name not in gone}
    cleared["GIT_TERMINAL_PROMPT"] = "0"
    return cleared


def _on_term(signum: int, frame: Any) -> None:
    """A TERM ends the run with exit 143, its temp root removed on the way."""
    raise SystemExit(143)


def _labelled(label: str, finding: str) -> str:
    """A FAIL line, then every line of <finding> indented five spaces, as
    tally.sh's print_labelled prints them."""
    return "  FAIL %s\n" % label + "".join("     %s\n" % line for line in finding.split("\n"))


def _walk(checks: Sequence[Any], base: bool, run: Run) -> int:
    """Walks <checks> - every one, the title and each header printed, or with
    <base> the base checks alone and no title or header - printing each check's lines and the
    summary: the exit status."""
    quiet = bool(run.env.get("ORCH_TEST_QUIET", ""))
    passed = failed = 0
    for item in checks:
        if isinstance(item, Title):
            if not base:
                stdout_write("%s\n" % item.text)
            continue
        if isinstance(item, Header):
            if not base:
                stdout_write("\n%s\n" % item.text)
            continue
        if base and not item.base:
            continue
        check: Check = item.choose(run) if isinstance(item, Chosen) else item
        findings: List[str] = check.rule(run.root, *check.args)
        if not findings:
            passed += 1
            if not quiet:
                stdout_write("  ok   %s\n" % check.label)
        for finding in findings:
            failed += 1
            stdout_write(_labelled(check.label, finding))
    stdout_write("\n%d passed, %d failed\n" % (passed, failed))
    return 1 if failed else 0


def main(argv: Sequence[str], root: str, checks: Optional[Sequence[Any]] = None) -> int:
    """Lints the plugin root <root> with <checks>, the registry when None:
    the exit status. No argument runs every check; a lone --base-rules the
    base checks alone; anything else is refused with the usage line, exit 2.
    The temp root is made under TMPDIR before any check, holding the run's
    scratch directory, so the root has an entry while the checks run (the
    harness's TERM case waits for one); it is removed on exit, a check that
    raises included, and a TERM removes it and exits 143."""
    if list(argv) not in ([], ["--base-rules"]):
        stderr_write(USAGE)
        return 2
    if checks is None:
        from orch.docs_lint.registry import CHECKS

        checks = CHECKS
    previous = signal.signal(signal.SIGTERM, _on_term)
    tmp = ""
    try:
        try:
            tmp = tempfile.mkdtemp(prefix="docs_lint.", dir=os.environ.get("TMPDIR") or "/tmp")
            scratch = os.path.join(tmp, "scratch")
            os.mkdir(scratch)
        except OSError:
            stderr_write(NO_TEMP)
            return 1
        return _walk(checks, bool(argv), Run(root, os.environ, scratch))
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        signal.signal(signal.SIGTERM, previous)
