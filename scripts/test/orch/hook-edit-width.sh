# shellcheck shell=bash
# The guard below is never true - (( 0 )) is a keyword no variable or function
# can redefine - so the line never runs; it points shellcheck at setup.sh's
# definitions, which orch_test.sh evals before this file's sections.
# shellcheck source=setup.sh
(( 0 )) && source setup.sh

# The dev width hook's sections: scripts/dev/hook-edit-width.sh, the project's
# own edit hook (in .claude/settings.json, never the plugin's hooks.json), on
# an Edit and on a Bash call.
EDIT_HOOK="$PLUGIN_ROOT/scripts/dev/hook-edit-width.sh"
SETTINGS="$PLUGIN_ROOT/.claude/settings.json"
# wide is 81 columns, one past the rule; edge is 80, the widest a line may be.
wide="$(printf 'word %.0s' $(seq 1 16))x"
edge="$(printf 'word %.0s' $(seq 1 16))"

# assert_empty <name> <text>: passes when <text> is empty.
assert_empty() {
  if [ -z "$2" ]; then ok "$1"; else bad "$1" "expected no output, got: $2"; fi
}

# ew_payload <file>: an Edit hook payload naming <file>.
ew_payload() {
  jq -n --arg f "$1" '{tool_input:{file_path:$f}}'
}

# run_edit_hook <file> [<path>]: the hook on an Edit of <file>, PATH <path>
# when given; sets ew_rc, ew_out. The payload goes in on a here-string, never
# a pipe: a hook that exits before reading would leave a piped writer an EPIPE
# to report on the section's stderr, SIGPIPE being ignored under CI.
run_edit_hook() {
  local payload
  payload="$(ew_payload "$1")"
  ew_out="$(PATH="${2:-$PATH}" bash "$EDIT_HOOK" <<<"$payload" 2>&1)"
  ew_rc=$?
}

# --- edit width hook (scripts/dev/hook-edit-width.sh) ----------------------
echo
echo "edit width hook (scripts/dev/hook-edit-width.sh)"
EW="$(mktemp -d)"
git -C "$EW" init -q
mkdir -p "$EW/docs" "$EW/other" "$EW/scripts"
printf '# T\n\n%s\n' "$wide" >"$EW/docs/wide.md"
printf '# T\n\n%s\n' "$edge" >"$EW/docs/ok.md"
printf '%s\n' "$wide" >"$EW/other/wide.md"
printf '#!/usr/bin/env bash\nunused=1\necho hi\n' >"$EW/scripts/warn.sh"
printf '#!/usr/bin/env bash\necho ok\n' >"$EW/scripts/ok.sh"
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
ew_out="$(bash "$EDIT_HOOK" <<<'not json' 2>&1)"; ew_rc=$?
assert_eq "edit hook: malformed stdin exits 0" "$ew_rc" 0
assert_empty "edit hook: malformed stdin is silent" "$ew_out"
ew_out="$(bash "$EDIT_HOOK" <<<'{"tool_input":{}}' 2>&1)"; ew_rc=$?
assert_eq "edit hook: no file_path exits 0" "$ew_rc" 0
assert_empty "edit hook: no file_path is silent" "$ew_out"
# A file in a second repo is judged by its own root, from another repo's cwd.
EW2="$(mktemp -d)"
git -C "$EW2" init -q
mkdir -p "$EW2/docs"
printf '%s\n' "$wide" >"$EW2/docs/wide.md"
ew_out="$(cd "$EW" && bash "$EDIT_HOOK" <<<"$(ew_payload "$EW2/docs/wide.md")" \
  2>&1)"; ew_rc=$?
assert_eq "edit hook: second repo's docs wide exits 2" "$ew_rc" 2
# Registration.
reg="$(jq -r '.hooks.PostToolUse[]? | select(.matcher == "Edit|Write|MultiEdit")
  | .hooks[].command' "$SETTINGS" 2>/dev/null)"
assert_contains "edit hook: registered as PostToolUse Edit|Write|MultiEdit" \
  "$reg" 'scripts/dev/hook-edit-width.sh'
assert_contains "edit hook: runs through CLAUDE_PROJECT_DIR" "$reg" 'CLAUDE_PROJECT_DIR'
assert_not_contains "edit hook: absent from hooks/hooks.json" \
  "$(cat "$PLUGIN_ROOT/hooks/hooks.json")" 'hook-edit-width'

rm -rf "$EW" "$NOSC" "$NOREPO" "$EW2"

# --- bash width hook (scripts/dev/hook-edit-width.sh on Bash calls) -------
echo
echo "bash width hook (scripts/dev/hook-edit-width.sh on Bash calls)"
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
# bw_hook EVENT CWD ID [PATH]: the hook on one payload, given on a here-string
# as run_edit_hook gives its own; sets bw_rc, bw_out.
bw_hook() {
  local payload
  payload="$(bw_payload "$1" "$2" "$3")"
  bw_out="$(PATH="${4:-$PATH}" bash "$EDIT_HOOK" <<<"$payload" 2>&1)"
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
