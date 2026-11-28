#!/usr/bin/env bash
#
# Tests for the hooks' shared bash module, hook-common.sh, and the dev width
# hook. Every plugin hook is Python, tested by pytest
# (scripts/orch_py/tests/test_hooks_*.py and test_hook_entry.py); the
# cross-hook cases below run them through hook.py.

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=git_env.sh
source "$DIR/test/git_env.sh"
test_git_env_clear || exit 1
# shellcheck source=tally.sh
source "$DIR/test/tally.sh"
# shellcheck source=counting.sh
source "$DIR/test/counting.sh"
# shellcheck source=fails.sh
source "$DIR/test/fails.sh"
# shellcheck source=test_jobs.sh
source "$DIR/test/test_jobs.sh"
# grill_hook: hook.py grilling, the Python planning-message hook, on the
# payload on stdin.
grill_hook() { python3 "$DIR/orch_py/hook.py" grilling; }
# guard_hook: hook.py guard, the Python edit guard, on the payload on stdin.
guard_hook() { python3 "$DIR/orch_py/hook.py" guard; }
COMMON="$DIR/hook-common.sh"

assert_eq()       { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1" "expected '$3', got '$2'"; fi; }
assert_contains() { case "$2" in *"$3"*) ok "$1" ;; *) bad "$1" "missing '$3' in: $2" ;; esac; }
assert_not_contains() { case "$2" in *"$3"*) bad "$1" "found '$3' in: $2" ;; *) ok "$1" ;; esac; }
# count_of TEXT NEEDLE: how many times the fixed string NEEDLE occurs in TEXT.
count_of() {
  local text="$1" needle="$2" n=0
  while [ -n "$needle" ] && case "$text" in *"$needle"*) true ;; *) false ;; esac; do
    text="${text#*"$needle"}"
    n=$((n + 1))
  done
  printf '%s' "$n"
}
assert_lt()       { if [ "$2" -lt "$3" ]; then ok "$1"; else bad "$1" "$2 vs $3"; fi; }
assert_empty()    { if [ -z "$2" ]; then ok "$1"; else bad "$1" "expected no output, got: $2"; fi; }
# <kind> is grilling or planning: the marker $TMPDIR/orchestrator-<kind>-<id>.
assert_marker_present() { if [ -e "$TMPDIR/orchestrator-$2-$3" ]; then ok "$1"; else bad "$1" "no orchestrator-$2-$3"; fi; }

# The temp root, created before anything else: TMPDIR is exported as it, so
# every mktemp below lands inside it, and the hooks' markers too. The EXIT trap
# leaves the root, makes it writable again (a run killed while RO_TMP is mode
# 500), removes it, and keeps the exit status. An INT or TERM first stops every
# process below this shell (test_jobs_stop_descendants), then exits 130 through
# that trap.
hooks_root="$(mktemp -d)" || {
  echo "hooks_test.sh: cannot create the suite's temp root" >&2; exit 1; }
export TMPDIR="$hooks_root"
hooks_remove_root() {
  local status=$?
  cd / || :
  chmod -R u+w "$hooks_root" 2>/dev/null
  rm -rf "$hooks_root"
  exit "$status"
}
trap hooks_remove_root EXIT
trap test_jobs_stop_descendants INT TERM
# The tally file lands in the temp root, removed with it.
tally_init

# >>> checks
REPO="$(mktemp -d)"
NOGIT="$(mktemp -d)"  # a directory in no git repository, for the grilling and Junie no-git cases
git -C "$REPO" init -q
mkdir -p "$REPO/docs/agents" "$REPO/docs/adr"

skill_event() {
  jq -n --arg s "$1" --arg sid "$2" --arg cwd "$REPO" \
    '{hook_event_name:"PostToolUse", tool_name:"Skill", session_id:$sid, cwd:$cwd, tool_input:{skill:$s}}'
}
# edit_event <file> <session>: an Edit payload, its cwd $REPO.
edit_event() {
  jq -n --arg f "$1" --arg sid "$2" --arg cwd "$REPO" \
    '{hook_event_name:"PreToolUse", tool_name:"Edit", session_id:$sid, cwd:$cwd, tool_input:{file_path:$f}}'
}
# bash_hook_decision OUTPUT: the permissionDecision the hook wrote.
bash_hook_decision() { jq -r '.hookSpecificOutput.permissionDecision' <<<"$1"; }

echo "hook tests"
echo
echo "hook-common"

# shellcheck source=../hook-common.sh
source "$COMMON"

# The one reader, hook_read_payload, sets every field any hook reads.
hook_read_payload < <(skill_event "mattpocock-skills:grilling" abc123)
assert_eq "extracts skill from tool_input.skill" "$skill" "mattpocock-skills:grilling"
assert_eq "extracts session_id" "$session" "abc123"
assert_eq "extracts hook_event_name" "$event" "PostToolUse"
assert_eq "extracts tool_name" "$tool" "Skill"

hook_read_payload < <(printf '{}')
assert_eq "defaults skill to empty string when absent" "$skill" ""
assert_eq "defaults session_id to empty when absent" "$session" ""
assert_eq "reads every other absent field as empty" \
  "$project|$event|$tool|$tool_path|$transcript|$stop_active|$start_source|$prompt" "|||||||"

hook_read_payload < <(jq -n '{session_id:null, tool_input:{skill:null}, prompt:null, transcript_path:null}')
assert_eq "reads null fields as empty" "$session|$skill|$prompt|$transcript" "|||"

hook_read_payload < <(jq -n '{project_path:"/p", source:"clear", stop_hook_active:true,
  tool_input:{file_path:"/f", notebook_path:"/n", path:"/q"}, transcript_path:"/t.jsonl"}')
assert_eq "extracts project_path, source, stop_hook_active, tool path, transcript_path" \
  "$project|$start_source|$stop_active|$tool_path|$transcript" "/p|clear|true|/f|/t.jsonl"
hook_read_payload < <(jq -n '{tool_input:{notebook_path:"/n", path:"/q"}}')
assert_eq "the tool path falls back to notebook_path" "$tool_path" "/n"
hook_read_payload < <(jq -n '{tool_input:{path:"/q"}}')
assert_eq "the tool path falls back to path" "$tool_path" "/q"
hook_read_payload < <(jq -n '{stop_hook_active:"true"}')
assert_eq "stop_active is empty unless stop_hook_active is JSON true" "$stop_active" ""

# Values holding a tab, a newline and a backslash come back byte for byte.
odd=$'a\tb\nc\\d\\n'
hook_read_payload < <(jq -n --arg v "$odd" '{prompt:$v, cwd:$v, transcript_path:$v, tool_input:{file_path:$v}}')
assert_eq "reads a prompt with a tab, newline and backslash byte for byte" "$prompt" "$odd"
assert_eq "reads cwd with a tab, newline and backslash byte for byte" "$cwd" "$odd"
assert_eq "reads transcript_path with a tab, newline and backslash byte for byte" "$transcript" "$odd"
assert_eq "reads the tool path with a tab, newline and backslash byte for byte" "$tool_path" "$odd"

# A NUL in a JSON string is dropped, and no later field shifts.
hook_read_payload < <(printf '%s' '{"prompt":"a\u0000b","session_id":"s9","source":"clear"}')
assert_eq "drops a NUL from a prompt" "$prompt" "ab"
assert_eq "keeps the fields after a NUL-holding prompt in place" "$session|$start_source" "s9|clear"
hook_read_payload < <(printf '%s' '{"session_id":"s\u00009","cwd":"/c\u0000d","prompt":"p","source":"clear"}')
assert_eq "drops a NUL from session_id and cwd" "$session|$cwd" "s9|/cd"
assert_eq "keeps the fields after NUL-holding earlier fields in place" "$prompt|$start_source" "p|clear"

# cwd: project_path, else cwd, else the process working directory.
hook_read_payload < <(jq -n '{project_path:"/proj", cwd:"/c"}')
assert_eq "cwd is project_path when both are set" "$cwd" "/proj"
hook_read_payload < <(jq -n '{cwd:"/c"}')
assert_eq "cwd is cwd when only it is set" "$cwd" "/c"
hook_read_payload < <(printf '{}')
assert_eq "cwd is the working directory when neither is set" "$cwd" "$PWD"

# host: junie for a non-empty project_path, else claude.
hook_read_payload < <(jq -n '{project_path:"/p"}')
assert_eq "host is junie for a non-empty project_path" "$host" "junie"
for p in '{}' '{"project_path":""}' '{"project_path":null}' '' 'not json' '[1]'; do
  hook_read_payload < <(printf '%s' "$p")
  assert_eq "host is claude for payload '$p'" "$host" "claude"
done
hook_read_payload < <(printf 'not json'); rc=$?
assert_eq "the reader succeeds on a payload that is not JSON" "$rc" "0"
hook_read_payload < <(printf '[{"session_id":"x"}]')
assert_eq "a JSON array leaves every field empty" "$session|$cwd" "|$PWD"


echo
echo "hook.py grilling and hook.py guard"

# Both hooks are Python, tested in scripts/orch_py/tests/test_hooks_grilling.py
# and test_hooks_guard.py; these cases check, end to end, that the guard reads
# the markers the planning-message hook writes, or does not write.
# Junie's payload carries the repo in project_path; its cwd is ~/.junie, not
# the project.
JUNIE_HOME="$(mktemp -d)"
prompt_event() {
  jq -n --arg p "$1" --arg sid "$2" --arg cwd "$JUNIE_HOME" --arg pp "$REPO" \
    '{hook_event_name:"UserPromptSubmit", session_id:$sid, cwd:$cwd, project_path:$pp, prompt:$p}'
}

# orch-interview is the plugin's own planning entry point (#330): it arms the
# same edit guard as grilling.
skill_event "orchestrator:orch-interview" p1 | grill_hook >/dev/null
assert_eq "orch-interview arms the guard, which denies a source edit" \
  "$(bash_hook_decision "$(edit_event "$REPO/src/main.ts" p1 | guard_hook)")" "deny"
rm -f "$TMPDIR/orchestrator-grilling-p1"

# The marker means "the planning message was delivered" (#2544): a load whose
# cwd is in no git repository sends nothing and writes none, so the guard
# stays unarmed.
skill_event grilling ng1 | jq --arg cwd "$NOGIT" '.cwd=$cwd' | grill_hook >/dev/null
assert_empty "a source edit after a non-git grilling load is allowed" \
  "$(edit_event "$REPO/src/main.ts" ng1 | guard_hook)"

# On Junie the guard does not arm (ADR-0025): the marker that keeps the
# message to once per session is named so the edit guard never reads it, and
# a Junie-style Edit in the same session, with no project_path, is allowed.
prompt_event '$grill-with-docs probe test' j1 | grill_hook >/dev/null
junie_same_session_edit="$(jq -n --arg f "$REPO/src/main.ts" \
  '{hook_event_name:"PreToolUse", tool_name:"Edit", session_id:"j1", tool_input:{file_path:$f}}')"
assert_empty "a source edit after a Junie grilling prompt is allowed" \
  "$(cd "$REPO" && printf '%s' "$junie_same_session_edit" | guard_hook)"
rm -f "$TMPDIR/orchestrator-planning-j1"

echo
echo "hook.py guard across hook.py grilling"

# End to end, no hand-seeded marker: grilling arms the guard in a checkout
# whose flow is done, and the guard then denies a glossary edit.
mkdir -p "$REPO/.orchestrator"
echo '{"slug":"x","phase":"done"}' >"$REPO/.orchestrator/state.json"
rm -f "$TMPDIR/orchestrator-grilling-e2e"
skill_event "mattpocock-skills:grilling" e2e | grill_hook >/dev/null
assert_marker_present "grilling arms the marker when the flow is done" grilling e2e
out="$(edit_event "$REPO/GLOSSARY.md" e2e | guard_hook | jq -r '.reason')"
assert_contains "the armed guard denies GLOSSARY.md with the records reason" "$out" \
  "'GLOSSARY.md' is a record of decisions, and planning does not change records in place."
rm -rf "$REPO/.orchestrator"

echo
echo "hook.py session_start across the bash hooks"

# /clear on Claude Code, /new on Junie: SessionStart with source "clear" keeps
# the session ID but wipes the context, so the session's planning markers go
# with it. The hook is Python, tested in
# scripts/orch_py/tests/test_hooks_session_start.py; these cases check the bash
# hooks read the markers it deletes.
start_event() {
  jq -n --arg src "$1" --arg sid "$2" --arg cwd "$REPO" \
    '{hook_event_name:"SessionStart", session_id:$sid, cwd:$cwd, source:$src}'
}
# session_start_hook: hook.py session_start, on the payload on stdin.
session_start_hook() { python3 "$DIR/orch_py/hook.py" session_start; }

# After a clear, the same session gets the planning message again.
skill_event "mattpocock-skills:grilling" ss5 | grill_hook >/dev/null
assert_empty "a second planning call before clear is silent" \
  "$(skill_event "mattpocock-skills:grilling" ss5 | grill_hook)"
start_event clear ss5 | session_start_hook >/dev/null
assert_contains "after a clear, a planning skill call gets the planning message again" \
  "$(skill_event "mattpocock-skills:grilling" ss5 | grill_hook | jq -r '.additionalContext')" \
  "Do NOT offer to implement"

# Junie: /new fires SessionStart with source clear.
prompt_event '$grill-me probe' ss6 | grill_hook >/dev/null
assert_empty "on Junie, the same planning prompt before clear is silent" \
  "$(prompt_event '$grill-me probe' ss6 | grill_hook)"
jq -n --arg sid ss6 --arg cwd "$JUNIE_HOME" --arg pp "$REPO" \
  '{hook_event_name:"SessionStart", session_id:$sid, cwd:$cwd, project_path:$pp, source:"clear"}' \
  | session_start_hook >/dev/null
assert_contains "on Junie, after SessionStart clear the planning message is sent again" \
  "$(prompt_event '$grill-me probe' ss6 | grill_hook | jq -r '.additionalContext')" \
  "Do NOT offer to implement"

# End to end across the guard: planning arms it, clear disarms it.
skill_event "mattpocock-skills:grilling" ss7 | grill_hook >/dev/null
assert_eq "the planning hook arms the guard on a source file" \
  "$(bash_hook_decision "$(edit_event "$REPO/src/main.ts" ss7 | guard_hook)")" "deny"
start_event clear ss7 | session_start_hook >/dev/null
assert_empty "after SessionStart clear, the edit guard allows the source edit" \
  "$(edit_event "$REPO/src/main.ts" ss7 | guard_hook)"
rm -f "$TMPDIR"/orchestrator-*-ss*


echo
echo "execute bit (docs/host-capabilities.md, \"Execute bit\")"

ROOT="$(cd "$DIR/.." && pwd)"
EXEC_BIT_DOC="see docs/host-capabilities.md, \"Execute bit\""

bare_hooks="$(jq -r '.. | objects | select(.type? == "command") | .command | select(startswith("bash ") or startswith("python3 ") | not)' "$ROOT/hooks/hooks.json")"
if [ -z "$bare_hooks" ]; then
  ok "every hooks.json command runs through bash or python3"
else
  bad "every hooks.json command runs through bash or python3" \
    "not run through bash or python3 ($EXEC_BIT_DOC): $bare_hooks"
fi

# A host that drops the execute bit leaves the scripts at 644. Run each
# hooks.json command, as written, against such a copy.
PLUGIN_644="$(mktemp -d)"
cp -r "$ROOT/scripts" "$PLUGIN_644/scripts"
find "$PLUGIN_644/scripts" \( -name '*.sh' -o -name '*.py' \) -exec chmod 644 {} +
while IFS= read -r cmd; do
  name="${cmd#*/scripts/}"; name="${name//\"/}"
  case "$name" in
    "orch_py/hook.py guard") exec_payload="$(edit_event "$REPO/src/x.ts" exec644)" ;;
    *)             exec_payload="$(skill_event "mattpocock-skills:tdd" exec644)" ;;
  esac
  printf '%s' "$exec_payload" | CLAUDE_PLUGIN_ROOT="$PLUGIN_644" sh -c "$cmd" >/dev/null 2>&1
  rc=$?
  if [ "$rc" -eq 0 ]; then
    ok "$name runs with its script at mode 644"
  else
    bad "$name runs with its script at mode 644" "exit $rc ($EXEC_BIT_DOC)"
  fi
done < <(jq -r '.. | objects | select(.type? == "command") | .command' "$ROOT/hooks/hooks.json")
rm -rf "$PLUGIN_644"

# --- edit width hook (scripts/dev/hook-edit-width.sh)
EDIT_HOOK="$ROOT/scripts/dev/hook-edit-width.sh"
EW="$(mktemp -d)"
# wide is 81 columns, one past the rule; edge is 80, the widest a line may be.
wide="$(printf 'word %.0s' $(seq 1 16))x"
edge="$(printf 'word %.0s' $(seq 1 16))"
git -C "$EW" init -q
mkdir -p "$EW/docs" "$EW/other" "$EW/scripts"
printf '# T\n\n%s\n' "$wide" >"$EW/docs/wide.md"
printf '# T\n\n%s\n' "$edge" >"$EW/docs/ok.md"
printf '%s\n' "$wide" >"$EW/other/wide.md"
printf '#!/usr/bin/env bash\nunused=1\necho hi\n' >"$EW/scripts/warn.sh"
printf '#!/usr/bin/env bash\necho ok\n' >"$EW/scripts/ok.sh"
# run_edit_hook FILE [PATH]: the hook on an edit of FILE; sets ew_rc, ew_out.
run_edit_hook() {
  ew_out="$(jq -n --arg f "$1" '{tool_input:{file_path:$f}}' \
    | PATH="${2:-$PATH}" bash "$EDIT_HOOK" 2>&1)"
  ew_rc=$?
}
run_edit_hook "$EW/docs/wide.md"
assert_eq "edit hook: wide covered md exits 2" "$ew_rc" 2
assert_contains "edit hook: names file:line" "$ew_out" "docs/wide.md:3"
run_edit_hook "$EW/docs/ok.md"
assert_eq "edit hook: clean covered md exits 0" "$ew_rc" 0
assert_empty "edit hook: clean covered md is silent" "$ew_out"
run_edit_hook "$EW/other/wide.md"
assert_eq "edit hook: uncovered wide md exits 0" "$ew_rc" 0
assert_empty "edit hook: uncovered md is silent" "$ew_out"
if command -v shellcheck >/dev/null 2>&1; then
  run_edit_hook "$EW/scripts/warn.sh"
  assert_eq "edit hook: shellcheck warning exits 2" "$ew_rc" 2
  assert_contains "edit hook: names the warning" "$ew_out" "SC2034"
  run_edit_hook "$EW/scripts/ok.sh"
  assert_eq "edit hook: clean sh exits 0" "$ew_rc" 0
elif [ -n "${CI:-}" ]; then
  bad "edit hook: shellcheck cases" "shellcheck is not on PATH under CI"
else
  skip "edit hook: shellcheck cases" "shellcheck is not on PATH"
fi
# PATH without shellcheck: symlink only what the hook needs. The case itself
# needs no shellcheck, so it runs on every machine.
NOSC="$(mktemp -d)"
for t in bash jq git awk sed cat dirname basename env grep tr sort wc find head cut; do
  p="$(command -v "$t")" && ln -s "$p" "$NOSC/$t"
done
run_edit_hook "$EW/scripts/warn.sh" "$NOSC"
assert_eq "edit hook: no shellcheck exits 0" "$ew_rc" 0
assert_empty "edit hook: no shellcheck is silent" "$ew_out"
NOREPO="$(mktemp -d)"
mkdir -p "$NOREPO/docs"
printf '%s\n' "$wide" >"$NOREPO/docs/wide.md"
run_edit_hook "$NOREPO/docs/wide.md"
assert_eq "edit hook: file outside a repo exits 0" "$ew_rc" 0
assert_empty "edit hook: file outside a repo is silent" "$ew_out"
run_edit_hook "$EW/docs/missing.md"
assert_eq "edit hook: missing file exits 0" "$ew_rc" 0
ew_out="$(printf 'not json' | bash "$EDIT_HOOK" 2>&1)"; ew_rc=$?
assert_eq "edit hook: malformed stdin exits 0" "$ew_rc" 0
assert_empty "edit hook: malformed stdin is silent" "$ew_out"
ew_out="$(printf '{"tool_input":{}}' | bash "$EDIT_HOOK" 2>&1)"; ew_rc=$?
assert_eq "edit hook: no file_path exits 0" "$ew_rc" 0
assert_empty "edit hook: no file_path is silent" "$ew_out"
# A file in a second repo is judged by its own root, from another repo's cwd.
EW2="$(mktemp -d)"
git -C "$EW2" init -q
mkdir -p "$EW2/docs"
printf '%s\n' "$wide" >"$EW2/docs/wide.md"
ew_out="$(cd "$EW" && jq -n --arg f "$EW2/docs/wide.md" \
  '{tool_input:{file_path:$f}}' | bash "$EDIT_HOOK" 2>&1)"; ew_rc=$?
assert_eq "edit hook: second repo's docs wide exits 2" "$ew_rc" 2
# Registration.
SETTINGS="$ROOT/.claude/settings.json"
reg="$(jq -r '.hooks.PostToolUse[]? | select(.matcher == "Edit|Write|MultiEdit")
  | .hooks[].command' "$SETTINGS" 2>/dev/null)"
assert_contains "edit hook: registered as PostToolUse Edit|Write|MultiEdit" \
  "$reg" 'scripts/dev/hook-edit-width.sh'
assert_contains "edit hook: runs through CLAUDE_PROJECT_DIR" "$reg" 'CLAUDE_PROJECT_DIR'
assert_not_contains "edit hook: absent from hooks/hooks.json" \
  "$(cat "$ROOT/hooks/hooks.json")" 'hook-edit-width'

rm -rf "$EW" "$NOSC" "$NOREPO" "$EW2"

# --- bash width hook (scripts/dev/hook-edit-width.sh on Bash calls)
EDIT_HOOK="$ROOT/scripts/dev/hook-edit-width.sh"
SETTINGS="$ROOT/.claude/settings.json"
wide="$(printf "word %.0s" $(seq 1 16))x"
edge="$(printf "word %.0s" $(seq 1 16))"
NOREPO="$(mktemp -d)"
# A PATH holding what the hook needs but no jq.
NOSC_NOJQ="$(mktemp -d)"
for t in bash git awk sed cat dirname basename env grep tr sort wc find head cut rm; do
  p="$(command -v "$t")" && ln -s "$p" "$NOSC_NOJQ/$t"
done
BW_ID=0
# bw_payload EVENT CWD ID: a Bash hook payload; an empty ID leaves it out.
bw_payload() {
  jq -n --arg e "$1" --arg c "$2" --arg i "$3" \
    '{hook_event_name:$e, tool_name:"Bash", session_id:"s1", cwd:$c,
      tool_input:{command:"x"}} + (if $i == "" then {} else {tool_use_id:$i} end)'
}
# bw_hook EVENT CWD ID [PATH]: the hook on one payload; sets bw_rc, bw_out.
bw_hook() {
  bw_out="$(bw_payload "$1" "$2" "$3" | PATH="${4:-$PATH}" bash "$EDIT_HOOK" 2>&1)"
  bw_rc=$?
}
# bw_call REPO CMD [EVENT]: Pre, then CMD run in REPO (its exit ignored), then
# EVENT (default PostToolUse) with the same tool_use_id; sets bw_rc, bw_out.
bw_call() {
  BW_ID=$((BW_ID + 1))
  bw_hook PreToolUse "$1" "t$BW_ID"
  (cd "$1" && bash -c "$2") >/dev/null 2>&1
  bw_hook "${3:-PostToolUse}" "$1" "t$BW_ID"
}
# bw_repo: a fresh temp git repo with one committed covered doc, ok.md.
bw_repo() {
  local d
  d="$(mktemp -d)"
  git -C "$d" init -q
  mkdir -p "$d/docs"
  printf '# T\n\n%s\n' "$edge" >"$d/docs/ok.md"
  printf '#!/usr/bin/env bash\necho ok\n' >"$d/ok.sh"
  git -C "$d" add -A
  git -C "$d" -c user.name=t -c user.email=t@t commit -q -m init
  printf '%s' "$d"
}
BW="$(bw_repo)"
bw_call "$BW" "sed -i 's/\$/x/' docs/ok.md"
assert_eq "bash hook: sed -i making a line wide exits 2" "$bw_rc" 2
assert_contains "bash hook: sed -i names file:line" "$bw_out" "docs/ok.md:3"
git -C "$BW" checkout -q -- docs/ok.md
bw_call "$BW" "ls; git log --oneline"
assert_eq "bash hook: a call changing no file exits 0" "$bw_rc" 0
assert_empty "bash hook: a call changing no file is silent" "$bw_out"
printf '# T\n\n%s\n' "$wide" >"$BW/docs/ok.md"
bw_call "$BW" "ls"
assert_eq "bash hook: an already-dirty wide file left alone exits 0" "$bw_rc" 0
assert_empty "bash hook: an already-dirty wide file left alone is silent" "$bw_out"
git -C "$BW" checkout -q -- docs/ok.md
printf '# T\n\n%s\nextra\n' "$edge" >"$BW/docs/ok.md"
bw_call "$BW" "sed -i 's/^word.*\$/&x/' docs/ok.md"
assert_eq "bash hook: a dirty file the call widens exits 2" "$bw_rc" 2
assert_contains "bash hook: a dirty file the call widens is named" \
  "$bw_out" "docs/ok.md:3"
git -C "$BW" checkout -q -- docs/ok.md
bw_call "$BW" "printf '%s\n' '$wide' > README.md"
assert_eq "bash hook: a new top-level untracked file exits 2" "$bw_rc" 2
assert_contains "bash hook: a new top-level untracked file is named" \
  "$bw_out" "README.md:1"
rm -f "$BW/README.md"
bw_call "$BW" "mkdir -p docs/sub/deep && printf '%s\n' '$wide' > docs/sub/deep/n.md"
assert_eq "bash hook: a file in a new directory exits 2" "$bw_rc" 2
assert_contains "bash hook: a file in a new directory is named" \
  "$bw_out" "docs/sub/deep/n.md:1"
rm -rf "$BW/docs/sub"
bw_call "$BW" "git mv docs/ok.md docs/moved.md && sed -i 's/\$/x/' docs/moved.md"
assert_eq "bash hook: a renamed and widened file exits 2" "$bw_rc" 2
assert_contains "bash hook: the rename is reported under its new path" \
  "$bw_out" "docs/moved.md:3"
git -C "$BW" reset -q --hard
bw_call "$BW" "perl -pi -e 's/\$/x/' docs/ok.md"
assert_eq "bash hook: perl -pi making a line wide exits 2" "$bw_rc" 2
git -C "$BW" checkout -q -- docs/ok.md
if command -v python3 >/dev/null 2>&1; then
  bw_call "$BW" "python3 -c \"
p='docs/ok.md'; s=open(p).read(); open(p,'w').write(s.replace('word \n','word x\n'))\""
  assert_eq "bash hook: a python rewrite making a line wide exits 2" "$bw_rc" 2
  git -C "$BW" checkout -q -- docs/ok.md
elif [ -n "${CI:-}" ]; then
  bad "bash hook: python rewrite case" "python3 is not on PATH under CI"
else
  skip "bash hook: python rewrite case" "python3 is not on PATH"
fi
bw_call "$BW" "sed -i 's/\$/x/' docs/ok.md; false" PostToolUseFailure
assert_eq "bash hook: PostToolUseFailure reports the same call" "$bw_rc" 2
assert_contains "bash hook: PostToolUseFailure names file:line" \
  "$bw_out" "docs/ok.md:3"
git -C "$BW" checkout -q -- docs/ok.md
bw_call "$BW" "rm docs/ok.md"
assert_eq "bash hook: a deleted file exits 0" "$bw_rc" 0
assert_empty "bash hook: a deleted file is silent" "$bw_out"
git -C "$BW" checkout -q -- docs/ok.md
bw_call "$BW" "printf '%s\n' '$wide' > notes.txt"
assert_eq "bash hook: a non-md non-sh file exits 0" "$bw_rc" 0
assert_empty "bash hook: a non-md non-sh file is silent" "$bw_out"
rm -f "$BW/notes.txt"
BW2="$(bw_repo)"
bw_call "$BW" "printf '%s\n' '$wide' > '$BW2/docs/ok.md'"
assert_eq "bash hook: an edit in another checkout exits 0" "$bw_rc" 0
assert_empty "bash hook: an edit in another checkout is silent" "$bw_out"
if command -v shellcheck >/dev/null 2>&1; then
  bw_call "$BW" "printf 'unused=1\n' >> ok.sh"
  assert_eq "bash hook: a shellcheck warning exits 2" "$bw_rc" 2
  assert_contains "bash hook: names the warning" "$bw_out" "SC2034"
  git -C "$BW" checkout -q -- ok.sh
elif [ -n "${CI:-}" ]; then
  bad "bash hook: shellcheck case" "shellcheck is not on PATH under CI"
else
  skip "bash hook: shellcheck case" "shellcheck is not on PATH"
fi
# A call that moves the session cwd: Post stays silent and drops the
# snapshot, even when the Pre checkout gained a wide file. Three cases: into a
# dirty checkout, outside any repo, and into another checkout while the Pre
# checkout gains a wide docs/third.md.
BW3="$(bw_repo)"
printf '# T\n\n%s\n' "$wide" >"$BW3/docs/ok.md"
BW_TMP2="$(mktemp -d)"
BW_ID=$((BW_ID + 1))
TMPDIR="$BW_TMP2" bw_hook PreToolUse "$BW" "t$BW_ID"
TMPDIR="$BW_TMP2" bw_hook PostToolUse "$BW3" "t$BW_ID"
assert_eq "bash hook: a cwd moved into a dirty checkout exits 0" "$bw_rc" 0
assert_empty "bash hook: a cwd moved into a dirty checkout is silent" "$bw_out"
assert_empty "bash hook: a cwd moved into another checkout leaves no snapshot" \
  "$(ls -A "$BW_TMP2")"
BW_ID=$((BW_ID + 1))
TMPDIR="$BW_TMP2" bw_hook PreToolUse "$BW" "t$BW_ID"
printf '%s\n' "$wide" >"$BW/docs/new.md"
TMPDIR="$BW_TMP2" bw_hook PostToolUse "$NOREPO" "t$BW_ID"
assert_eq "bash hook: a cwd moved outside a repo exits 0" "$bw_rc" 0
assert_empty "bash hook: a cwd moved outside a repo is silent" "$bw_out"
assert_empty "bash hook: a cwd moved outside a repo leaves no snapshot" \
  "$(ls -A "$BW_TMP2")"
BW_ID=$((BW_ID + 1))
TMPDIR="$BW_TMP2" bw_hook PreToolUse "$BW" "t$BW_ID"
printf '%s\n' "$wide" >"$BW/docs/third.md"
TMPDIR="$BW_TMP2" bw_hook PostToolUse "$BW3" "t$BW_ID"
assert_empty "bash hook: a wide file in the Pre checkout is silent from another" \
  "$bw_out"
assert_empty "bash hook: another checkout's Post leaves no snapshot" \
  "$(ls -A "$BW_TMP2")"
rm -f "$BW/docs/new.md" "$BW/docs/third.md"
rm -rf "$BW3" "$BW_TMP2"
# No baseline, missing id, cwd outside a repo.
bw_hook PostToolUse "$BW" "never-seen"
assert_eq "bash hook: Post without a snapshot exits 0" "$bw_rc" 0
assert_empty "bash hook: Post without a snapshot is silent" "$bw_out"
bw_hook PreToolUse "$BW" ""
assert_eq "bash hook: Pre without tool_use_id exits 0" "$bw_rc" 0
assert_empty "bash hook: Pre without tool_use_id is silent" "$bw_out"
bw_hook PostToolUse "$BW" ""
assert_eq "bash hook: Post without tool_use_id exits 0" "$bw_rc" 0
assert_empty "bash hook: Post without tool_use_id is silent" "$bw_out"
bw_hook PreToolUse "$NOREPO" "norepo"
assert_eq "bash hook: Pre outside a repo exits 0" "$bw_rc" 0
assert_empty "bash hook: Pre outside a repo is silent" "$bw_out"
bw_hook PreToolUse "$BW" "nojq" "$NOSC_NOJQ"
bw_pre_rc="$bw_rc"; bw_pre_out="$bw_out"
printf '%s\n' "$wide" >"$BW/docs/ok.md"
bw_hook PostToolUse "$BW" "nojq" "$NOSC_NOJQ"
assert_eq "bash hook: no jq, Pre and Post exit 0" "$bw_pre_rc$bw_rc" 00
assert_empty "bash hook: no jq is silent" "$bw_pre_out$bw_out"
git -C "$BW" checkout -q -- docs/ok.md
# An unwritable snapshot: TMPDIR is a regular file.
BW_FILE="$(mktemp)"
TMPDIR="$BW_FILE" bw_hook PreToolUse "$BW" unw2
bw_pre_rc="$bw_rc"; bw_pre_out="$bw_out"
printf '%s\n' "$wide" >"$BW/docs/ok.md"
TMPDIR="$BW_FILE" bw_hook PostToolUse "$BW" unw2
assert_eq "bash hook: an unwritable TMPDIR leaves Pre and Post at exit 0" \
  "$bw_pre_rc$bw_rc" 00
assert_empty "bash hook: an unwritable TMPDIR is silent" "$bw_pre_out$bw_out"
git -C "$BW" checkout -q -- docs/ok.md
# Cleanup: a pinned empty TMPDIR is empty again after every Post.
BW_TMP="$(mktemp -d)"
TMPDIR="$BW_TMP" bw_call "$BW" "ls"
assert_empty "bash hook: Post leaves no snapshot after a silent call" \
  "$(ls -A "$BW_TMP")"
TMPDIR="$BW_TMP" bw_call "$BW" "sed -i 's/\$/x/' docs/ok.md"
assert_empty "bash hook: Post leaves no snapshot after an exit 2" \
  "$(ls -A "$BW_TMP")"
git -C "$BW" checkout -q -- docs/ok.md
TMPDIR="$BW_TMP" bw_call "$BW" "sed -i 's/\$/x/' docs/ok.md" PostToolUseFailure
assert_empty "bash hook: PostToolUseFailure leaves no snapshot" \
  "$(ls -A "$BW_TMP")"
git -C "$BW" checkout -q -- docs/ok.md
# A Post with an id but no cwd deletes the snapshot Pre wrote; a Pre with no
# cwd writes none.
for bw_ev in PostToolUse PostToolUseFailure; do
  BW_ID=$((BW_ID + 1))
  TMPDIR="$BW_TMP" bw_hook PreToolUse "$BW" "t$BW_ID"
  assert_eq "bash hook: Pre writes a snapshot before a $bw_ev without cwd" \
    "$(ls -A "$BW_TMP" | wc -l | tr -d ' ')" 1
  TMPDIR="$BW_TMP" bw_hook "$bw_ev" "" "t$BW_ID"
  assert_eq "bash hook: $bw_ev without cwd exits 0" "$bw_rc" 0
  assert_empty "bash hook: $bw_ev without cwd is silent" "$bw_out"
  assert_empty "bash hook: $bw_ev without cwd leaves no snapshot" \
    "$(ls -A "$BW_TMP")"
done
BW_ID=$((BW_ID + 1))
TMPDIR="$BW_TMP" bw_hook PostToolUse "" "t$BW_ID"
assert_eq "bash hook: Post without cwd and without a snapshot exits 0" "$bw_rc" 0
assert_empty "bash hook: Post without cwd and without a snapshot is silent" \
  "$bw_out"
BW_ID=$((BW_ID + 1))
pushd "$BW" >/dev/null || exit 1
TMPDIR="$BW_TMP" bw_hook PreToolUse "" "t$BW_ID"
popd >/dev/null || exit 1
assert_eq "bash hook: Pre without cwd exits 0" "$bw_rc" 0
assert_empty "bash hook: Pre without cwd is silent" "$bw_out"
assert_empty "bash hook: Pre without cwd writes no snapshot" \
  "$(ls -A "$BW_TMP")"
# Parity: an Edit and a Bash call leaving the same wide file report alike.
printf '# T\n\n%s\n' "$wide" >"$BW/docs/ok.md"
run_edit_hook "$BW/docs/ok.md"
git -C "$BW" checkout -q -- docs/ok.md
bw_call "$BW" "printf '# T\n\n%s\n' '$wide' > docs/ok.md"
assert_eq "bash hook: parity case reports exit 2" "$bw_rc" 2
assert_contains "bash hook: parity case names the wide line" "$bw_out" "docs/ok.md:3"
assert_eq "bash hook: parity with the Edit path, exit code and stderr" \
  "$bw_rc/$bw_out" "$ew_rc/$ew_out"
# Registration.
for ev in PreToolUse PostToolUse PostToolUseFailure; do
  reg="$(jq -r --arg e "$ev" '.hooks[$e][]? | select(.matcher == "Bash")
    | .hooks[].command' "$SETTINGS" 2>/dev/null)"
  assert_contains "bash hook: $ev Bash runs the script" "$reg" \
    'scripts/dev/hook-edit-width.sh'
  assert_contains "bash hook: $ev Bash runs through CLAUDE_PROJECT_DIR" \
    "$reg" 'CLAUDE_PROJECT_DIR'
done
# Cost: the hook starts the same number of git and grep processes around a
# call whatever the number of dirty files; a clean checkout starts fewer. Each
# count is compared between two runs, never against a fixed number.
BW_GC="$(counting_bin git)"
BW_GREPC="$(counting_bin grep)"
# bw_add_dirty FROM TO: untracked .md files d<FROM>..d<TO> in the shared $BW.
bw_add_dirty() {
  local i
  for ((i = $1; i <= $2; i++)); do printf '# T\n' >"$BW/d$i.md"; done
}
# bw_counts REPO: a Pre then a Post that change nothing; sets bw_pre_git,
# bw_post_git, bw_post_grep (the processes each started) and bw_out.
bw_counts() {
  BW_ID=$((BW_ID + 1))
  : >"$BW_GC/git.log"
  bw_hook PreToolUse "$1" "t$BW_ID" "$BW_GC:$BW_GREPC:$PATH"
  bw_pre_git="$(counting_starts "$BW_GC" git)"
  : >"$BW_GC/git.log"
  : >"$BW_GREPC/grep.log"
  bw_hook PostToolUse "$1" "t$BW_ID" "$BW_GC:$BW_GREPC:$PATH"
  bw_post_git="$(counting_starts "$BW_GC" git)"
  bw_post_grep="$(counting_starts "$BW_GREPC" grep)"
}
# $BW is made clean first (the parity case left docs/ok.md dirty), measured
# clean, then given one and then five untracked files.
git -C "$BW" checkout -q -- docs/ok.md
git -C "$BW" clean -fdq
bw_counts "$BW"
bw_clean_pre="$bw_pre_git"; bw_clean_post="$bw_post_git"; bw_clean_grep="$bw_post_grep"
bw_add_dirty 1 1
bw_counts "$BW"
bw_one_pre="$bw_pre_git"; bw_one_post="$bw_post_git"; bw_one_grep="$bw_post_grep"
bw_add_dirty 2 5
bw_counts "$BW"
assert_eq "bash hook cost: Pre starts as many git with 5 dirty files as with 1" \
  "$bw_pre_git" "$bw_one_pre"
assert_eq "bash hook cost: Post starts as many git with 5 dirty files as with 1" \
  "$bw_post_git" "$bw_one_post"
assert_eq "bash hook cost: Post starts as many grep with 5 dirty files as with 1" \
  "$bw_post_grep" "$bw_one_grep"
assert_lt "bash hook cost: a clean checkout's Pre starts fewer git" "$bw_clean_pre" "$bw_one_pre"
assert_lt "bash hook cost: a clean checkout's Post starts fewer git" "$bw_clean_post" "$bw_one_post"
assert_lt "bash hook cost: a clean checkout's Post starts fewer grep" "$bw_clean_grep" "$bw_one_grep"
git -C "$BW" clean -fdq
# Odd names: left alone is silent, made wide is reported.
BW_NAMES=('"quote.md' 'back\slash.md' 'sp ace.md' $'ta\tb.md' 'caf'$'\xc3\xa9'.md)
for bw_name in "${BW_NAMES[@]}"; do
  printf '# T\n\n%s\n' "$wide" >"$BW/docs/$bw_name"
done
bw_call "$BW" ":"
assert_empty "bash hook: dirty wide files with odd names left alone are silent" "$bw_out"
for bw_name in "${BW_NAMES[@]}"; do
  printf '# T\n\n%s\n' "$edge" >"$BW/docs/$bw_name"
done
BW_ID=$((BW_ID + 1))
bw_hook PreToolUse "$BW" "t$BW_ID"
for bw_name in "${BW_NAMES[@]}"; do
  printf '# T\n\n%sx\n' "$edge" >"$BW/docs/$bw_name"
done
bw_hook PostToolUse "$BW" "t$BW_ID"
assert_eq "bash hook: files with odd names made wide exit 2" "$bw_rc" 2
for bw_name in "${BW_NAMES[@]}"; do
  assert_contains "bash hook: a file named '$bw_name' made wide is named" \
    "$bw_out" "docs/$bw_name:3"
  rm -f "$BW/docs/$bw_name"
done
# A name that is not valid UTF-8 is still reported under a UTF-8 locale.
BW_BAD=$'bad\xe9.md'
printf '# T\n\n%s\n' "$edge" >"$BW/docs/$BW_BAD"
BW_ID=$((BW_ID + 1))
LC_ALL=C.UTF-8 bw_hook PreToolUse "$BW" "t$BW_ID"
printf '# T\n\n%sx\n' "$edge" >"$BW/docs/$BW_BAD"
LC_ALL=C.UTF-8 bw_hook PostToolUse "$BW" "t$BW_ID"
assert_eq "bash hook: a name invalid in UTF-8 made wide exits 2" "$bw_rc" 2
assert_contains "bash hook: a name invalid in UTF-8 made wide is named" \
  "$bw_out" "docs/$BW_BAD:3"
rm -f "$BW/docs/$BW_BAD"
# A dirty file with a newline in its name, and one the hook cannot read, do not
# stop another widened file from being reported.
printf '# T\n' >"$BW/$(printf 'new\nline.md')"
bw_call "$BW" "printf '# T\n\n%s\n' '$wide' > docs/after.md"
assert_eq "bash hook: a newline in a dirty file's name leaves another file reported" \
  "$bw_rc" 2
assert_contains "bash hook: a newline in a dirty file's name leaves another file named" \
  "$bw_out" "docs/after.md:3"
rm -f "$BW/docs/after.md" "$BW/$(printf 'new\nline.md')"
if [ "$(id -u)" -eq 0 ]; then
  ok "bash hook: an unreadable dirty file leaves another file reported (skipped as root)"
else
  printf '# T\n' >"$BW/docs/a-unreadable.md"
  chmod 000 "$BW/docs/a-unreadable.md"
  bw_call "$BW" "printf '# T\n\n%s\n' '$wide' > docs/z-after.md"
  assert_eq "bash hook: an unreadable dirty file leaves another file reported" \
    "$bw_rc" 2
  assert_contains "bash hook: an unreadable dirty file leaves another file named" \
    "$bw_out" "docs/z-after.md:3"
  chmod 644 "$BW/docs/a-unreadable.md"
  rm -f "$BW/docs/a-unreadable.md" "$BW/docs/z-after.md"
fi
# A failed listing fails whole: git or grep first on PATH failing one start.
BW_FAILGIT="$(fails_bin git '*" hash-object "*')"
BW_FAILGREP="$(fails_bin grep '*" -vxFf "*' 2)"
BW_STATGIT="$(fails_bin git '*" status "*')"
BW_EMPTYGIT="$(fails_bin git '*" hash-object "*' 0)"
BW_TMP3="$(mktemp -d)"
printf '# T\n' >"$BW/dirty.md"
for bw_fail in "hash run fails:$BW_FAILGIT" "status listing fails:$BW_STATGIT" \
  "hash run prints nothing:$BW_EMPTYGIT"; do
  BW_ID=$((BW_ID + 1))
  TMPDIR="$BW_TMP3" bw_hook PreToolUse "$BW" "t$BW_ID" "${bw_fail#*:}:$PATH"
  assert_empty "bash hook: a Pre whose ${bw_fail%%:*} leaves no snapshot" \
    "$(ls -A "$BW_TMP3")"
done
for bw_fail in "hash run fails:$BW_FAILGIT" "comparison grep fails:$BW_FAILGREP" \
  "hash run prints nothing:$BW_EMPTYGIT"; do
  BW_ID=$((BW_ID + 1))
  TMPDIR="$BW_TMP3" bw_hook PreToolUse "$BW" "t$BW_ID"
  printf '# T\n\n%s\n' "$wide" >"$BW/dirty.md"
  TMPDIR="$BW_TMP3" bw_hook PostToolUse "$BW" "t$BW_ID" "${bw_fail#*:}:$PATH"
  assert_eq "bash hook: a Post whose ${bw_fail%%:*} exits 0" "$bw_rc" 0
  assert_empty "bash hook: a Post whose ${bw_fail%%:*} is silent" "$bw_out"
  assert_empty "bash hook: a Post whose ${bw_fail%%:*} leaves no snapshot" \
    "$(ls -A "$BW_TMP3")"
  printf '# T\n' >"$BW/dirty.md"
done
rm -rf "$BW_FAILGIT" "$BW_FAILGREP" "$BW_EMPTYGIT" "$BW_STATGIT" "$BW_TMP3"
rm -rf "$BW" "$BW2" "$BW_TMP" "$BW_FILE" "$NOREPO" "$NOSC_NOJQ" "$BW_GC" "$BW_GREPC"

# >>> summary
tally_summary
