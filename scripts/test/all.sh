#!/usr/bin/env bash
#
# The full verification, the one command to run before committing: the docs
# linter, then the whole pytest suite, then the suite again on the minimum
# Python version where its venv is there, then one verdict line.
#
# The first two parts run on the default python: the /opt/orch-dev venv's when
# that venv has an executable bin/python, else python3 from PATH.
# ORCH_TEST_PYTEST_VENV names another venv directory, so a test can plant one.
#
# The last part runs on the minimum version's venv, /opt/orch-dev-3.9, which
# the autopilot image holds. ORCH_TEST_PYTEST_VENV_MIN names another venv
# directory; set but empty, it leaves the part out. The part is also left out,
# with no word about it, when that venv has no executable bin/python and when
# the default python is of the minimum version itself.
#
# First, from scripts/orch_py/, it checks that the default python imports
# pytest, pytest-xdist and pytest-timeout. When it cannot, it runs no part,
# names scripts/orch_py/requirements-dev.txt on stderr, prints the verdict
# line "all.sh: FAIL (pytest)" and exits 1, under CI or not. The minimum
# version's python is checked the same way just before its part: when it cannot
# import them, the same hint names it and that part alone fails.
#
# The parts, in order and never at the same time, each with ORCH_TEST_QUIET=1:
#   docs_lint   <python> scripts/test/docs_lint.py, from the repo root;
#   pytest      <python> -m pytest -n auto -q -rfE, from scripts/orch_py/, with
#               PYTHONDONTWRITEBYTECODE=1 and a --basetemp under a temporary
#               directory of all.sh's own, removed on exit, INT and TERM too;
#   pytest-3.9  the same on the minimum version's python, with its venv's bin
#               first on PATH, so the python3 a test starts is that version
#               too. No other part's PATH is changed.
# Each part's output goes straight to the terminal, and every part runs even
# when an earlier one failed. Any non-zero exit fails that part, a pytest run
# with no result (no test collected, a usage or internal error) included.
#
# Last, on stdout, the verdict line: "all.sh: PASS" when every part passed,
# else "all.sh: FAIL (<part>, ...)", naming each failed part in run order. It
# exits 0 on a pass and 1 otherwise.

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)" || exit 1
pkg="$root/scripts/orch_py"
venv="${ORCH_TEST_PYTEST_VENV:-/opt/orch-dev}"
python=python3
[ -x "$venv/bin/python" ] && python="$venv/bin/python"
min_version=3.9
# "-", not ":-": set but empty is the caller leaving the part out.
min_venv="${ORCH_TEST_PYTEST_VENV_MIN-/opt/orch-dev-$min_version}"
min_python="$min_venv/bin/python"
export ORCH_TEST_QUIET=1

# has_test_tools <python>: whether it imports the test tools, with a hint on
# stderr when it does not. The check runs from the package, as pytest does, so
# no module in the caller's directory satisfies or breaks its imports.
has_test_tools() {
  (cd "$pkg" && "$1" -c 'import pytest, xdist, pytest_timeout') \
    </dev/null >/dev/null 2>&1 && return
  echo "all.sh: $1 cannot import pytest, pytest-xdist and pytest-timeout;" \
    "install scripts/orch_py/requirements-dev.txt" >&2
  return 1
}

# runs_min_part: whether the minimum version's part runs. The default python is
# asked for its version only when there is a second one to run the part on.
runs_min_part() {
  [ -n "$min_venv" ] && [ -x "$min_python" ] || return 1
  local version
  version="$("$python" -c \
    'import sys; print("%d.%d" % sys.version_info[:2])' </dev/null)"
  [ "$version" != "$min_version" ]
}

# run_suite <python> <basetemp name>: the whole pytest suite on that python.
run_suite() {
  (cd "$pkg" && PYTHONDONTWRITEBYTECODE=1 "$1" -m pytest -n auto -q -rfE \
    --basetemp="$tmp/$2") </dev/null
}

if ! has_test_tools "$python"; then
  echo "all.sh: FAIL (pytest)"
  exit 1
fi

tmp="$(mktemp -d)" || exit 1
cleanup() {
  for d in "$tmp"/basetemp*/*; do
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
run_suite "$python" basetemp || failed+=(pytest)
if runs_min_part; then
  { has_test_tools "$min_python" \
    && PATH="$min_venv/bin:$PATH" run_suite "$min_python" basetemp-min; } \
    || failed+=("pytest-$min_version")
fi

if [ "${#failed[@]}" -eq 0 ]; then
  echo "all.sh: PASS"
  exit 0
fi
parts="${failed[*]}"
echo "all.sh: FAIL (${parts// /, })"
exit 1
