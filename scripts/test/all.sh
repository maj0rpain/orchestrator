#!/usr/bin/env bash
#
# The full verification, the one command to run before committing: the docs
# linter, then the whole pytest suite, then one verdict line.
#
# Both parts run on one python: the /opt/orch-dev venv's when that venv has an
# executable bin/python, else python3 from PATH. ORCH_TEST_PYTEST_VENV names
# another venv directory, so a test can plant one.
#
# First, from scripts/orch_py/, it checks that python imports pytest,
# pytest-xdist and pytest-timeout. When it cannot, it runs neither part,
# names scripts/orch_py/requirements-dev.txt on stderr, prints the verdict
# line "all.sh: FAIL (pytest)" and exits 1, under CI or not.
#
# The parts, in order, both with ORCH_TEST_QUIET=1:
#   docs_lint  <python> scripts/test/docs_lint.py, from the repo root;
#   pytest     <python> -m pytest -n auto -q -rfE, from scripts/orch_py/, with
#              PYTHONDONTWRITEBYTECODE=1 and a --basetemp under a temporary
#              directory of all.sh's own, removed on exit, INT and TERM too.
# Each part's output goes straight to the terminal. Any non-zero exit fails
# that part, a pytest run with no result (no test collected, a usage or
# internal error) included.
#
# Last, on stdout, the verdict line: "all.sh: PASS" when both parts passed,
# else "all.sh: FAIL (<part>, ...)", naming each failed part in run order. It
# exits 0 on a pass and 1 otherwise.

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)" || exit 1
pkg="$root/scripts/orch_py"
venv="${ORCH_TEST_PYTEST_VENV:-/opt/orch-dev}"
python=python3
[ -x "$venv/bin/python" ] && python="$venv/bin/python"
export ORCH_TEST_QUIET=1

# The check runs from the package, as pytest does, so no module in the
# caller's directory satisfies or breaks its imports.
if ! (cd "$pkg" && "$python" -c 'import pytest, xdist, pytest_timeout') \
  </dev/null >/dev/null 2>&1; then
  echo "all.sh: $python cannot import pytest, pytest-xdist and pytest-timeout;" \
    "install scripts/orch_py/requirements-dev.txt" >&2
  echo "all.sh: FAIL (pytest)"
  exit 1
fi

tmp="$(mktemp -d)" || exit 1
cleanup() {
  for d in "$tmp"/basetemp/*; do
    [ -e "$d" ] && rm -rf "$d" &
  done
  wait
  rm -rf "$tmp"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

failed=()
(cd "$root" && "$python" "$root/scripts/test/docs_lint.py") </dev/null \
  || failed+=(docs_lint)
(cd "$pkg" && PYTHONDONTWRITEBYTECODE=1 "$python" -m pytest -n auto -q -rfE \
  --basetemp="$tmp/basetemp") </dev/null || failed+=(pytest)

if [ "${#failed[@]}" -eq 0 ]; then
  echo "all.sh: PASS"
  exit 0
fi
parts="${failed[*]}"
echo "all.sh: FAIL (${parts// /, })"
exit 1
