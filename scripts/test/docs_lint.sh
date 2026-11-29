#!/usr/bin/env bash
#
# Docs linter: named structural rules over the plugin's skills, agents,
# commands and docs.
#
# Every rule is orch.docs_lint's, its registry their index and its pytest
# cases their fixture self-tests: this file runs their entry,
# scripts/test/docs_lint.py, once at its end, and folds the entry's lines and
# counts into its own tally (fold_entry). What is left here is that fold and
# its own self-tests, with the fixture helpers they run on.
# Run with no argument it runs everything; --base-rules runs the entry's
# --base-rules alone, the changelog fragment rule, the one rule that judges a
# change against a base, against the real plugin root and nothing else, which
# is all the fragment workflow needs; any other argument is refused with a
# usage line and exit 2.
# The linter checks structure only: it never runs orch.sh and holds no flow
# state.

PLUGIN_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=git_env.sh
source "$PLUGIN_ROOT/scripts/test/git_env.sh"
test_git_env_clear || exit 1
# shellcheck source=tally.sh
source "$PLUGIN_ROOT/scripts/test/tally.sh"
# shellcheck source=counting.sh
source "$PLUGIN_ROOT/scripts/test/counting.sh"
# shellcheck source=test_tree.sh
source "$PLUGIN_ROOT/scripts/test/test_tree.sh"

assert_eq()       { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1" "expected '$3', got '$2'"; fi; }
assert_empty()    { if [ -z "$2" ]; then ok "$1"; else bad "$1" "expected no output, got: $2"; fi; }
# assert_contains <label> <output> <text>: passes when output holds the text.
assert_contains() { case "$2" in *"$3"*) ok "$1" ;; *) bad "$1" "missing '$3' in: $2" ;; esac; }

# check <rule> <findings>: ok when the scan found nothing, else one FAIL line
# per finding, each naming the file and the problem.
check() {
  local line
  if [ -z "$2" ]; then ok "$1"; return; fi
  while IFS= read -r line; do bad "$1" "$line"; done <<<"$2"
}
# flags <test> <findings> <expected>: a fixture self-test. Run through check,
# the findings must give a FAIL line carrying <expected> ("<file>: <problem>").
# check runs in a subshell here, tallying into /dev/null, so the fixture's FAIL
# never reaches the count.
flags() {
  local out
  out="$(tally_file=/dev/null check "rule" "$2")"
  case "$out" in
    *"FAIL rule"*"$3"*) ok "$1" ;;
    *) bad "$1" "expected a FAIL line naming '$3', got: ${out:-nothing}" ;;
  esac
}
# spares <test> <findings> <pattern>: the negative fixture self-test. ok when
# no finding line matches the extended regex <pattern>, else a FAIL that
# prints the matching finding lines.
spares() {
  local hits
  hits="$(printf '%s\n' "$2" | grep -E -- "$3")"
  if [ -z "$hits" ]; then ok "$1"; else bad "$1" "expected no finding matching '$3', got: $hits"; fi
}

# The one optional argument, --base-rules, narrows the run to the changelog
# fragment rule. It is an argument, never an environment variable, so the
# runners that start this file with none can never narrow a full run. The one
# variable that narrows the full run is DOCS_LINT_RECORDING, which only
# section-durations.sh sets and the Python entry reads: it skips the ledger
# freshness rule while the ledger is recorded, and all.sh and affected.sh
# unset it.
BASE_RULES=0
if [ "$#" -gt 0 ]; then
  if [ "$#" -eq 1 ] && [ "$1" = --base-rules ]; then
    BASE_RULES=1
  else
    echo "docs_lint.sh: usage: docs_lint.sh [--base-rules]" >&2
    exit 2
  fi
fi
# >>> checks
FIXTURES="$(mktemp -d)" || FIXTURES=""
[ -n "$FIXTURES" ] || {
  echo "docs_lint.sh: cannot create the fixture root" >&2; exit 1; }
# The fixture guards' repository lives outside the fixture root, so the EXIT
# trap removes it too once it is made: a TERM mid-run leaves the TMPDIR empty.
trap 'rm -rf "$FIXTURES" ${guard_repo:+"$guard_repo"}' EXIT
trap 'exit 143' TERM
# The tally file lives in the fixture root, removed on exit with it.
TMPDIR="$FIXTURES" tally_init
# The suite runs from its own temp directory, never the developer's checkout.
cd "$FIXTURES" || exit 1
# FIXTURE_ABORT_PID: the process a failed fixture kills, the suite's main shell
# ($$ stays the main shell's pid inside a command substitution).
FIXTURE_ABORT_PID=$$
# fixture_abort <message>: prints it on stderr and kills the suite.
fixture_abort() {
  echo "docs_lint.sh: $1" >&2
  kill -TERM "$FIXTURE_ABORT_PID"
  return 1
}
# new_fixture: an empty fixture plugin root, removed on exit. A failed mktemp
# kills the suite: every caller captures this in a command substitution.
new_fixture() {
  mktemp -d "$FIXTURES/root.XXXXXX" 2>/dev/null ||
    fixture_abort "cannot create a fixture under $FIXTURES"
}
# fixture_git <dir> <git args...>: git -C <dir>, only when <dir> is an existing
# directory directly under the fixture root; else kills the suite.
fixture_git() {
  local dir="$1"
  shift
  case "$dir" in
    *$'\n'*) fixture_abort "fixture_git: not a single-line path: $dir"; return 1 ;;
  esac
  if [ -z "$FIXTURES" ] || [ "$dir" = "$FIXTURES/." ] || [ "$dir" = "$FIXTURES/.." ] ||
    [ "${dir%/*}" != "${FIXTURES%/}" ] || [ ! -d "$dir" ]; then
    fixture_abort "fixture_git: not a fixture directory: $dir"
    return 1
  fi
  git -C "$dir" "$@"
}
# fixture_sed <file> <sed expression>: edits <file> in place, portably.
fixture_sed() {
  sed -i.bak "$2" "$1" && rm "$1.bak"
}

# SHELL_CODE_AWK, the rule of what counts as code in a shell file, loaded
# from its own library, scripts/test/shell_code.awk, which the orch.sh suite's
# setup loads too: a line is a comment only when it starts outside any open
# quote, substitution, arithmetic or heredoc.
SHELL_CODE_AWK="$(<"$PLUGIN_ROOT/scripts/test/shell_code.awk")"
[ -n "$SHELL_CODE_AWK" ] || {
  echo "docs_lint.sh: scripts/test/shell_code.awk is missing or empty" >&2; exit 1; }

# The Python docs linter, the rules ported to orch.docs_lint so far: this file
# runs it once, at its end, or alone under --base-rules.
DOCS_LINT_PY="$PLUGIN_ROOT/scripts/test/docs_lint.py"
# fold_entry <entry> [<arg>...]: runs the Python docs linter <entry> with the
# args, its temp root under the fixture root, prints its lines but its closing
# blank line and summary, and folds the summary's pass and fail counts into
# this run's tally, one tally line per check (tally.sh's ok and bad lines), so
# this run's summary counts each of its checks once. An entry whose last line
# is no "<n> passed, <m> failed" summary died before it: its lines are printed
# and it counts as one failure.
fold_entry() {
  local entry="$1" out st last body passed failed i
  shift
  out="$(TMPDIR="$FIXTURES" python3 "$entry" "$@")"
  st=$?
  last="${out##*$'\n'}"
  if ! [[ "$last" =~ ^([0-9]+)\ passed,\ ([0-9]+)\ failed$ ]]; then
    [ -z "$out" ] || printf '%s\n' "$out"
    bad "the Python docs linter ran to its summary" "${entry##*/}: died before its summary (exit $st)"
    return 0
  fi
  passed="${BASH_REMATCH[1]}" failed="${BASH_REMATCH[2]}"
  body="${out%"$last"}"
  body="${body%$'\n'}"
  body="${body%$'\n'}"
  [ -z "$body" ] || printf '%s\n' "$body"
  for ((i = 0; i < passed; i++)); do echo ok; done >>"$tally_file"
  for ((i = 0; i < failed; i++)); do echo bad; done >>"$tally_file"
}

# --base-rules: the Python entry's --base-rules run, the changelog fragment
# rule against the real plugin root, and nothing else: no section heading, no
# fixture self-test, no other rule. It ends on the same summary line as the
# full run.
if [ "$BASE_RULES" = 1 ]; then
  fold_entry "$DOCS_LINT_PY" --base-rules
  tally_summary
  exit $?
fi

echo "docs lint"

# --- spares self-test --------------------------------------------------------
# spares runs in a subshell here, tallying into /dev/null, so the deliberate
# FAIL never reaches the count.
echo
echo "spares self-test"
findings="$(printf '%s\n' 'skills/a.md:1: a problem' 'skills/b.md:2: another problem')"
out="$(tally_file=/dev/null spares "probe" "$findings" '^skills/b\.md:')"
case "$out" in
  *"FAIL probe"*"skills/b.md:2: another problem"*) ok "spares fails on a matching finding, printing its line" ;;
  *) bad "spares fails on a matching finding, printing its line" "got: ${out:-nothing}" ;;
esac
assert_eq "spares passes when no finding matches" \
  "$(ORCH_TEST_QUIET='' tally_file=/dev/null spares "probe" "$findings" '^skills/c\.md:')" "  ok   probe"

# --- fixture guards -----------------------------------------------------------
# fixture_git and new_fixture guards. Each check sets FIXTURE_ABORT_PID to its
# own subshell's pid, so the abort ends only that subshell.
echo
echo "fixture guards"
guard_repo="$(mktemp -d "${TMPDIR:-/tmp}/guard.XXXXXX")"
git -C "$guard_repo" init -q -b main
git -C "$guard_repo" -c user.name=g -c user.email=g@example.com commit -q --allow-empty -m base
echo dirty >"$guard_repo/dirty"
git -C "$guard_repo" add dirty
guard_state() { git -C "$guard_repo" rev-parse HEAD; git -C "$guard_repo" branch --show-current; git -C "$guard_repo" status --porcelain; }
guard_before="$(guard_state)"
guard_fixture="$(new_fixture)"
mkdir "$guard_fixture/nested"
for guard_case in "empty|" "relative|root.x" "outside|$guard_repo" "nested|$guard_fixture/nested" \
  "multi-line|$guard_fixture"$'\n'"On branch pr"; do
  guard_err="$(cd "$guard_repo" && FIXTURE_ABORT_PID=$BASHPID && fixture_git "${guard_case#*|}" checkout -q -b pr 2>&1 >/dev/null)"
  guard_st=$?
  flags "fixture_git refuses a ${guard_case%%|*} path" "$(tally_file=/dev/null check x "$guard_err")" "docs_lint.sh: fixture_git: "
  assert_eq "fixture_git kills its process on a ${guard_case%%|*} path" "$guard_st" 143
  [ "$(guard_state)" = "$guard_before" ] && ok "a refused ${guard_case%%|*} path leaves the caller's repository unchanged" ||
    bad "a refused ${guard_case%%|*} path leaves the caller's repository unchanged" "HEAD, branch or index changed"
  git -C "$guard_repo" checkout -q main 2>/dev/null
done
fixture_git "$guard_fixture" init -q
[ -d "$guard_fixture/.git" ] && ok "fixture_git runs git on a real fixture" || bad "fixture_git runs git on a real fixture" "no repository"
guard_err="$(FIXTURES="$FIXTURES/gone" && rm -rf "$FIXTURES/gone" && FIXTURE_ABORT_PID=$BASHPID && new_fixture 2>&1)"
assert_eq "new_fixture kills its process when its fixture root is gone" "$?" 143
flags "new_fixture aborts when its fixture root is gone" "$(tally_file=/dev/null check x "$guard_err")" "docs_lint.sh: cannot create a fixture under $FIXTURES/gone"
rm -rf "$guard_repo"
guard_top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
[ "$guard_top" != "$PLUGIN_ROOT" ] && ok "the suite's working directory is outside the plugin root's work tree" ||
  bad "the suite's working directory is outside the plugin root's work tree" "inside $PLUGIN_ROOT"

# --- the Python docs linter's fold --------------------------------------------
# fold_entry over stub entries: each a Python script in a fixture, printing
# what a real entry would.
echo
echo "the Python docs linter's fold"
# fold_stub <python line>...: a stub entry holding the lines: its path.
fold_stub() {
  local f
  f="$(new_fixture)/stub.py"
  printf '%s\n' "$@" >"$f"
  echo "$f"
}
# fold_probe <stub> [<arg>...]: fold_entry on the stub in a subshell with a
# tally of its own: what it printed, then "tally: <passed>/<failed>".
fold_probe() {
  local t
  t="$(mktemp "$FIXTURES/tally.XXXXXX")" || return 1
  (tally_file="$t"; fold_entry "$@" 2>&1; tally_read; echo "tally: $PASS/$FAIL")
}
fold_passing="$(fold_stub 'print("\nstub section\n  ok   stub one\n  ok   stub two\n\n2 passed, 0 failed")')"
assert_eq "a passing entry's lines are printed and its passes counted once each" \
  "$(fold_probe "$fold_passing")" "$(printf '\nstub section\n  ok   stub one\n  ok   stub two\ntally: 2/0')"
fold_failing="$(fold_stub 'import sys' \
  'print("  ok   stub one\n  FAIL stub two\n     a.md: bad\n\n1 passed, 1 failed")' 'sys.exit(1)')"
assert_eq "a failing entry's lines are printed and its passes and failures counted once each" \
  "$(fold_probe "$fold_failing")" "$(printf '  ok   stub one\n  FAIL stub two\n     a.md: bad\ntally: 1/1')"
fold_tally="$(mktemp "$FIXTURES/tally.XXXXXX")"
(tally_file="$fold_tally"; fold_entry "$fold_failing" >/dev/null; tally_summary >/dev/null)
assert_eq "an entry's FAIL makes the run exit non-zero" "$?" 1
fold_args="$(fold_stub 'import sys' 'print("  ok   args: " + " ".join(sys.argv[1:]) + "\n\n1 passed, 0 failed")')"
assert_eq "the arguments are passed through to the entry" \
  "$(fold_probe "$fold_args" --base-rules)" "$(printf '  ok   args: --base-rules\ntally: 1/0')"
fold_dying="$(fold_stub 'import sys' 'print("  ok   stub one")' 'sys.exit(3)')"
assert_eq "an entry that dies before its summary counts as one failure, its lines printed" \
  "$(fold_probe "$fold_dying")" \
  "$(printf '  ok   stub one\n  FAIL the Python docs linter ran to its summary\n     stub.py: died before its summary (exit 3)\ntally: 0/1')"
# The --base-rules switch, run as a child of this file with CHANGELOG_BASE and
# NO_VERSION_BUMP unset and its ok lines shown, whatever this run inherited:
# its pytest cases run the entry itself.
child_out="$(cd "$FIXTURES" && env -u CHANGELOG_BASE -u NO_VERSION_BUMP ORCH_TEST_QUIET= \
  bash "$PLUGIN_ROOT/scripts/test/docs_lint.sh" --base-rules 2>"$FIXTURES/child.err")"
child_status=$?
assert_eq "--base-rules with no base set exits 0" "$child_status" 0
assert_eq "--base-rules with no base set prints the entry's skipped line and a summary alone" \
  "$child_out" "$(printf '  ok   the changelog fragment rule skipped (CHANGELOG_BASE unset)\n\n1 passed, 0 failed')"
assert_empty "--base-rules with no base set prints nothing on stderr" "$(<"$FIXTURES/child.err")"
child_out="$(bash "$PLUGIN_ROOT/scripts/test/docs_lint.sh" --base-rulez 2>"$FIXTURES/child.err")"
child_status=$?
assert_eq "an unknown argument exits 2" "$child_status" 2
assert_empty "an unknown argument prints nothing on stdout" "$child_out"
assert_eq "an unknown argument prints the usage line alone on stderr" \
  "$(<"$FIXTURES/child.err")" "docs_lint.sh: usage: docs_lint.sh [--base-rules]"

# The rules ported to Python, against the real plugin root, last.
fold_entry "$DOCS_LINT_PY"

# >>> summary
tally_summary
