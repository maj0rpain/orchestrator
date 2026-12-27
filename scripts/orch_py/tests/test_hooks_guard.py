"""Tests for orch.hooks.guard, the edit guard: while a planning session is
armed (its grilling marker exists) and no flow runs, an edit outside the
planning allowlist is denied, with a reason that says what to do instead.

Each case calls the guard's main in-process. The repo root it polices is
resolved by git itself, so every layout here is a real git repository - a
plain checkout, worktrees, a nested repo, a submodule's absorbed git dir,
core.worktree, a separate git dir and a bare repo - never a fake."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from orch.hooks import guard
from conftest import (AGY_WRITE_TOOLS, FLAG_ECHOED, agy_tool_call, common_dir_git, edit_event,
                      git_repo, hold_flow, hook_marker, run_git, worktree_add, wt_dir)

PLUGIN_ROOT = Path(__file__).resolve().parents[3]


def assert_denied(reason, expected):
    """Asserts <reason> matches <expected>: None for allow, else (kind, rel),
    checking the denial category, relative path and host-specific redirect."""
    if expected is None:
        assert reason is None
        return
    kind, rel = expected
    assert reason is not None
    if kind == "source":
        assert "'%s' should not be edited yet." % rel in reason
        assert '"orchestrator:orch-flow"' in reason
        assert '"orchestrator:orch-quick-implement"' in reason
    elif kind == "record":
        assert "'%s' is a record of decisions" % rel in reason
    elif kind == "other_checkout":
        assert "'%s' is another checkout's source" % rel in reason
    elif kind == "flow_state":
        assert "'%s' is flow state" % rel in reason
        assert '"orchestrator:orch-flow"' in reason
    elif kind == "agy_source":
        assert "'%s' should not be edited yet." % rel in reason
        assert "/orch-flow" in reason
        assert ("read %s/skills/orch-quick-implement/SKILL.md with the read_file tool."
                % PLUGIN_ROOT) in reason
    elif kind == "agy_flow_state":
        assert "'%s' is flow state" % rel in reason
        assert "run /orch-flow." in reason
    else:
        raise AssertionError("unknown denial kind: %s" % kind)


def arm(hook_env, session):
    """<session> marked as planning, as the grilling hook marks it."""
    hook_marker(hook_env["TMPDIR"], "grilling", session).write_text("")


def make_planning_folders(root):
    """docs/agents/, docs/adr/ and src/, made in the checkout at <root>."""
    for folder in ("docs/agents", "docs/adr", "src"):
        (root / folder).mkdir(parents=True)


@pytest.fixture
def repo(hook_repo, hook_env):
    """A plain checkout, physical, holding docs/agents/, docs/adr/ and src/,
    with session s1 armed."""
    make_planning_folders(hook_repo)
    arm(hook_env, "s1")
    return hook_repo


def reason_of(result):
    """The reason the guard denied with, None when it allowed: a denial is
    one JSON object both hosts read, Claude Code's hookSpecificOutput and
    Junie's top-level decision and reason; an allow prints nothing. Either
    way the guard exits 0 with no stderr."""
    assert (result.err, result.status) == ("", 0)
    if result.out == "":
        return None
    reason = json.loads(result.out)["reason"]
    assert json.loads(result.out) == {
        "hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                               "permissionDecisionReason": reason},
        "decision": "block",
        "reason": reason,
    }
    return reason


def judged(hook_env, path, cwd, **how):
    """The reason the guard denies an edit of <path> from <cwd> with, None
    when it allows it."""
    return reason_of(guard.main(edit_event(path, cwd, **how), hook_env))


def test_a_session_never_marked_as_planning_is_not_guarded(repo, hook_env):
    assert judged(hook_env, repo / "src/main.ts", repo, session="never-planned") is None


def test_a_source_edit_during_planning_is_denied_naming_the_file(repo, hook_env):
    assert_denied(judged(hook_env, repo / "src/main.ts", repo), ("source", "src/main.ts"))


@pytest.mark.parametrize("rel", ["docs/agents/domain.md", "docs/agents/x.md", ".scratch/ticket.md",
                                 ".scratch/x.md", ".orchestrator/handoff/01-plan.md",
                                 ".orchestrator/x"])
def test_a_planning_artifact_is_allowed(repo, hook_env, rel):
    assert judged(hook_env, repo / rel, repo) is None


def test_a_write_of_the_flow_state_file_is_denied_as_flow_state(repo, hook_env):
    assert_denied(judged(hook_env, repo / ".orchestrator/state.json", repo, tool="Write"),
                  ("flow_state", ".orchestrator/state.json"))


@pytest.mark.parametrize("rel", [".orchestrator/checkouts/x/src/a.ts",
                                 ".orchestrator/worktrees/t1/src/a.ts"])
def test_another_checkout_s_file_under_the_allowlist_is_denied_with_its_redirect(
        repo, hook_env, rel):
    assert_denied(judged(hook_env, repo / rel, repo), ("other_checkout", rel))


@pytest.mark.parametrize("rel, named", [
    ("GLOSSARY.md", "GLOSSARY.md"),
    ("GLOSSARY-MAP.md", "GLOSSARY-MAP.md"),
    ("CONTEXT.md", "CONTEXT.md"),
    ("CONTEXT-MAP.md", "CONTEXT-MAP.md"),
    ("docs/adr/0001-x.md", "docs/adr/0001-x.md"),
    ("docs/adr/../adr/x.md", "docs/adr/x.md"),
])
def test_a_planning_record_is_denied_with_the_records_redirect(repo, hook_env, rel, named):
    assert_denied(judged(hook_env, str(repo) + "/" + rel, repo), ("record", named))


@pytest.mark.parametrize("rel", ["docs/CONTEXT.md", "docs/GLOSSARY.md"])
def test_a_lookalike_of_a_record_elsewhere_is_source(repo, hook_env, rel):
    assert_denied(judged(hook_env, repo / rel, repo), ("source", rel))


@pytest.mark.parametrize("rel, expected", [
    ("analysis/model.ipynb", ("source", "analysis/model.ipynb")),
    ("docs/agents/n.ipynb", None),
])
def test_a_notebook_edit_is_judged_as_a_write_to_its_path(repo, hook_env, rel, expected):
    assert_denied(judged(hook_env, repo / rel, repo, tool="NotebookEdit", key="notebook_path"),
                  expected)


def test_a_payload_naming_file_path_and_notebook_path_is_judged_by_file_path(repo, hook_env):
    payload = json.dumps({"tool_name": "NotebookEdit", "session_id": "s1", "cwd": str(repo),
                          "tool_input": {"file_path": str(repo / "src/x.ts"),
                                         "notebook_path": str(repo / "docs/agents/n.ipynb")}})

    assert_denied(reason_of(guard.main(payload, hook_env)), ("source", "src/x.ts"))


def test_a_multi_edit_of_source_is_denied(repo, hook_env):
    assert_denied(judged(hook_env, repo / "src/x.ts", repo, tool="MultiEdit"),
                  ("source", "src/x.ts"))


def test_an_armed_session_s_edit_naming_no_path_is_allowed(repo, hook_env):
    payload = json.dumps({"tool_name": "Edit", "session_id": "s1", "cwd": str(repo),
                          "tool_input": {}})

    assert reason_of(guard.main(payload, hook_env)) is None


def test_a_payload_with_no_session_id_is_never_guarded_whatever_stale_markers_exist(
        repo, hook_env, monkeypatch):
    arm(hook_env, "unknown")
    arm(hook_env, "")
    monkeypatch.chdir(repo)
    payload = edit_event(repo / "src/main.ts", None, None)

    assert guard.main(payload, hook_env) == ("", "", 0)


def spelt(template, repo):
    """The payload text <template>, its PATH the JSON string of <repo>'s
    src/main.ts and its CWD that of <repo>."""
    return (template.replace("PATH", json.dumps(str(repo / "src/main.ts")))
            .replace("CWD", json.dumps(str(repo))))


# Each payload names the armed session in an unusual spelling, which the early
# return must either read rightly or leave to the JSON reader.
@pytest.mark.parametrize("template", [
    '{"tool_name":"Edit","session\\u005fid":"s1","cwd":CWD,"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","session_id":"s\\u0031","cwd":CWD,"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","session_id":"never","session_id":"s1","cwd":CWD,'
    '"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","tool_input":{"session_id":"never","file_path":PATH},'
    '"session_id":"s1","cwd":CWD}',
    '{"tool_name":"Edit","session_id":7,"cwd":CWD,"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","session_id" \n:\t "s1","cwd":CWD,"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","session_id":"back\\\\slash","cwd":CWD,"tool_input":{"file_path":PATH}}',
], ids=["escaped-key", "escaped-value", "repeated-key", "nested-key-first", "number",
        "spaced-colon", "backslash-in-value"])
def test_an_armed_session_is_guarded_however_its_payload_spells_the_session(
        repo, hook_env, template):
    arm(hook_env, "back\\slash")
    arm(hook_env, "7")

    assert_denied(reason_of(guard.main(spelt(template, repo), hook_env)),
                  ("source", "src/main.ts"))


@pytest.mark.parametrize("template", [
    '{"tool_name":"Edit","session_id":"never","cwd":CWD,"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","session_id":null,"cwd":CWD,"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","cwd":CWD,"tool_input":{"session_id":"s1","file_path":PATH}}',
    '{"tool_name":"Edit","session_id":"","cwd":CWD,"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","cwd":CWD,"tool_input":{"file_path":PATH,"old_string":"session_id"}}',
    '{"tool_name":"Edit","session\\u005fid":"never","cwd":CWD,"tool_input":{"file_path":PATH}}',
    '{"tool_name":"Edit","session\\u005fid":"","cwd":CWD,"tool_input":{"file_path":PATH}}',
], ids=["never-planned", "null", "armed-id-only-nested", "empty", "only-a-value",
        "escaped-key-never-planned", "escaped-key-empty"])
def test_a_payload_naming_no_armed_session_at_its_top_level_is_allowed(
        repo, hook_env, template):
    # So an empty id is allowed for being no session, not for want of a marker.
    arm(hook_env, "")

    assert reason_of(guard.main(spelt(template, repo), hook_env)) is None


# Junie's tool input may name the file under `path`, and give it relative to
# the working directory; a relative path is judged by where it lands.
@pytest.mark.parametrize("given, expected", [
    ("src/main.ts", ("source", "src/main.ts")),
    (".scratch/y.md", None),
    ("docs/adr/../../src/main.ts", ("source", "src/main.ts")),
    ("../sibling/x.ts", None),
], ids=["source", "planning-artifact", "dot-dot-out-of-an-allowlisted-dir", "out-of-the-repo"])
def test_a_relative_path_is_judged_from_the_cwd(repo, hook_env, given, expected):
    assert_denied(judged(hook_env, given, repo, key="path"), expected)


def test_a_relative_path_with_no_cwd_resolves_against_the_process_working_directory(
        repo, hook_env, monkeypatch):
    monkeypatch.chdir(repo)

    assert_denied(judged(hook_env, "src/main.ts", None), ("source", "src/main.ts"))


def test_a_file_outside_any_repo_is_allowed(repo, hook_env):
    assert judged(hook_env, "/etc/hosts", repo) is None


@pytest.fixture
def linked(repo, tmp_path):
    """<repo> reached through a symlink, tmp_path/sl/link, with symlinks
    inside it: src/out to a directory outside it, and docs/agents/toSrc.ts to
    src/real.ts. The link."""
    link = tmp_path / "sl" / "link"
    link.parent.mkdir()
    link.symlink_to(repo)
    (tmp_path / "outside").mkdir()
    (repo / "src/out").symlink_to(tmp_path / "outside")
    (repo / "docs/agents/toSrc.ts").symlink_to("../../src/real.ts")
    return link


# A repo reached through a symlink is judged by where the write lands (#1919).
@pytest.mark.parametrize("given, expected", [
    ("src/x.ts", ("source", "src/x.ts")),
    ("nodir/deeper/new.ts", ("source", "nodir/deeper/new.ts")),
    ("docs/agents/domain.md", None),
    ("docs/adr/0001-x.md", ("record", "docs/adr/0001-x.md")),
    ("src/out/f.ts", None),
    ("docs/agents/toSrc.ts", ("source", "src/real.ts")),
], ids=["source-cwd-the-link", "new-file-in-a-missing-dir", "planning-artifact", "adr",
        "in-repo-symlink-to-outside", "allowlisted-name-to-source"])
def test_a_path_through_a_symlink_is_judged_by_its_physical_place(
        repo, hook_env, linked, given, expected):
    assert_denied(judged(hook_env, linked / given, linked), expected)


def test_a_relative_path_from_a_symlinked_cwd_is_judged_physically(repo, hook_env, linked):
    assert_denied(judged(hook_env, "src/x.ts", linked), ("source", "src/x.ts"))


def add_layout(repo):
    """The nested repo, side checkout and ticket worktree the layout fixture
    names, added to the checkout at <repo>: (nested, side)."""
    nest = repo / "vendor/lib"
    git_repo(nest)
    run_git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    side = worktree_add(repo, repo / ".orchestrator/checkouts/foo", "-b", "side")
    worktree_add(repo, wt_dir(repo, 1), "-b", "tkt")
    for folder in (side / "src", side / "docs/adr", side / "docs/agents", nest / "src"):
        folder.mkdir(parents=True)
    return nest, side


@pytest.fixture
def layout(repo):
    """<repo> with a nested repo at vendor/lib, a side checkout at
    .orchestrator/checkouts/foo and a ticket worktree at
    .orchestrator/worktrees/t1, the nested repo and the side checkout each
    holding src/: (nested, side)."""
    return add_layout(repo)


@pytest.fixture(scope="module")
def shared_layout(tmp_path_factory):
    """A checkout as repo makes it, with what layout adds to one, built once
    for the module and shared in place: (repo, nested, side), physical. No
    session is armed. Never written to: a test that writes into its layout
    takes a private one from layout, as
    test_a_side_checkout_s_running_flow_lifts_only_its_own_files does."""
    root = tmp_path_factory.mktemp("layout").resolve() / "repo"
    git_repo(root)
    make_planning_folders(root)
    nest, side = add_layout(root)
    return root, nest, side


# The guard polices the file's own working tree, whatever the cwd (#1933).
@pytest.mark.parametrize("given, cwd, expected", [
    ("src/x.ts", "nest", ("source", "src/x.ts")),
    ("src/x.ts", "/", ("source", "src/x.ts")),
    ("side/src/x.ts", "repo", ("source", "src/x.ts")),
    (".orchestrator/worktrees/t1/src/x.ts", "repo", ("source", "src/x.ts")),
    ("nest/src/x.ts", "repo", ("source", "src/x.ts")),
    (".git/hooks/pre-commit", "/", ("source", ".git/hooks/pre-commit")),
    ("side/docs/agents/x.md", "repo", None),
], ids=["main-source-cwd-nested-repo", "main-source-cwd-root",
        "side-checkout-source", "ticket-worktree-source", "nested-repo-source",
        "hook-under-the-repo-s-git-dir", "side-checkout-planning-artifact"])
def test_the_repo_policed_is_the_file_s_own(hook_env, shared_layout, given, cwd, expected):
    arm(hook_env, "s1")
    repo, nest, side = shared_layout
    places = {"repo": repo, "nest": nest, "side": side}
    first, _, rest = given.partition("/")
    path = places[first] / rest if first in places else repo / given

    assert_denied(judged(hook_env, path, places.get(cwd, cwd)), expected)


def test_a_symlinked_repo_is_judged_physically_from_a_nested_repo_s_cwd(
        hook_env, shared_layout, tmp_path):
    arm(hook_env, "s1")
    repo, nest, _ = shared_layout
    link = tmp_path / "sl2" / "link"
    link.parent.mkdir()
    link.symlink_to(repo)

    assert_denied(judged(hook_env, link / "src/x.ts", nest), ("source", "src/x.ts"))


def test_a_side_checkout_s_running_flow_lifts_only_its_own_files(repo, hook_env, layout):
    side = layout[1]
    hold_flow(side, slug="x", phase="implement", issue=None)

    assert judged(hook_env, side / "src/x.ts", repo) is None
    assert_denied(judged(hook_env, repo / "src/x.ts", side), ("source", "src/x.ts"))


def test_a_hook_under_a_submodule_s_absorbed_git_dir_is_the_outer_repo_s(repo, hook_env, tmp_path):
    origin = tmp_path / "lib-origin"
    git_repo(origin)
    run_git(origin, "commit", "-q", "--allow-empty", "-m", "lib")
    run_git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(origin), "lib")
    hooks = repo / ".git/modules/lib/hooks"
    assert hooks.is_dir()

    assert_denied(judged(hook_env, hooks / "pre-commit", "/"),
                  ("source", ".git/modules/lib/hooks/pre-commit"))


def test_a_file_inside_a_separate_git_dir_outside_any_working_tree_is_allowed(
        repo, hook_env, tmp_path):
    work, store = tmp_path / "sepwt", tmp_path / "store" / "store.git"
    work.mkdir()
    store.parent.mkdir()
    run_git(work, "init", "-q", "--separate-git-dir", str(store))

    assert judged(hook_env, store.resolve() / "hooks/pre-commit", repo) is None


def test_a_separate_git_dir_inside_a_working_tree_is_that_tree_s(repo, hook_env, tmp_path):
    work = tmp_path / "sepwt"
    work.mkdir()
    run_git(work, "init", "-q", "--separate-git-dir", str(repo / "store.git"))

    assert_denied(judged(hook_env, repo / "store.git/hooks/pre-commit", "/"),
                  ("source", "store.git/hooks/pre-commit"))


def test_a_file_outside_the_core_worktree_working_tree_is_allowed(hook_env, tmp_path):
    arm(hook_env, "s1")
    cwt, other = tmp_path / "cwt", tmp_path / "cwt-other"
    git_repo(cwt)
    other.mkdir()
    run_git(cwt, "config", "core.worktree", str(other))
    (cwt / "outside").mkdir()

    assert judged(hook_env, cwt.resolve() / "outside/x.ts", "/") is None


def test_a_file_inside_a_git_dir_whose_common_directory_git_cannot_tell_is_allowed(
        repo, hook_env, tmp_path):
    # Only a working tree inside the git dir makes git say it is in a git dir
    # and still answer a top level holding the file, so only there would an
    # echoed flag, taken for the common directory, deny the edit.
    tree = repo / ".git" / "tree"
    tree.mkdir()
    run_git(repo, "config", "core.worktree", str(tree))
    old_git = common_dir_git(tmp_path, *FLAG_ECHOED)

    assert judged(dict(hook_env, PATH=old_git.env["PATH"]), tree / "x.ts", "/") is None


@pytest.mark.parametrize("bare", ["bare.git", "repo/vendor/bare.git"],
                         ids=["alone", "inside-a-working-tree"])
def test_a_file_inside_a_bare_repo_is_allowed(repo, hook_env, tmp_path, bare):
    path = tmp_path / bare
    path.parent.mkdir(parents=True, exist_ok=True)
    run_git(tmp_path, "init", "-q", "--bare", str(path))

    assert judged(hook_env, path.resolve() / "hooks/pre-commit", "/") is None


def test_a_file_in_no_git_repo_is_allowed(repo, hook_env, tmp_path):
    (tmp_path / "nogit").mkdir()

    assert judged(hook_env, tmp_path / "nogit/x.ts", repo) is None


def test_an_edit_in_a_repo_with_no_git_on_the_hook_s_path_is_allowed(repo, hook_env, tmp_path):
    empty = tmp_path / "nobin"
    empty.mkdir()

    assert judged(dict(hook_env, PATH=str(empty)), repo / "src/main.ts", repo) is None


def test_a_file_under_a_missing_top_level_directory_is_allowed(hook_env):
    arm(hook_env, "s1")

    assert judged(hook_env, "/orch-no-such-top-dir/x.ts", "/") is None


@pytest.mark.parametrize("text", ['{"slug":"x","phase":"implement"}', '{"slug":"x"}', "not json"],
                         ids=["no-issue", "no-phase", "unparseable"])
def test_a_running_flow_disarms_the_guard(repo, hook_env, text):
    hold = repo / ".orchestrator/state.json"
    hold.parent.mkdir()
    hold.write_text(text)

    assert judged(hook_env, repo / "src/main.ts", repo) is None


# A done flow is no flow: its lingering state.json does not switch the guard
# off for the next planning session (#186, extending ADR-0009 to the hooks).
@pytest.mark.parametrize("rel, expected", [
    ("CONTEXT.md", ("record", "CONTEXT.md")),
    ("GLOSSARY.md", ("record", "GLOSSARY.md")),
    ("src/main.ts", ("source", "src/main.ts")),
])
def test_a_done_flow_keeps_the_guard_armed(repo, hook_env, rel, expected):
    hold_flow(repo, slug="x", phase="done")

    assert_denied(judged(hook_env, repo / rel, repo), expected)


# --- Antigravity --------------------------------------------------------------
#
# On agy the guard runs on PreToolUse for each write tool, the path in the
# tool call's Path, else TargetFile, and denies in agy's shape. Its markers
# are keyed on rootConversationId, so a subagent is guarded by its root's.


def agy_judged(env, path, repo, conversation="s1", root=None, tool="write_file", key="Path"):
    """The reason the guard denies agy's <tool> call on <path> with, None
    when it lets it through: a deny is agy's decision "deny" alone, a
    pass-through empty stdout, either way with no stderr and exit 0."""
    payload = agy_tool_call("PreToolUse", conversation, tool, {key: str(path)}, root, repo)
    out, err, status = guard.main(payload, env)
    assert (err, status) == ("", 0)
    if out == "":
        return None
    reason = json.loads(out)["reason"]
    assert json.loads(out) == {"decision": "deny", "reason": reason}
    return reason


@pytest.mark.parametrize("tool", AGY_WRITE_TOOLS)
def test_on_antigravity_a_source_write_during_planning_is_denied_naming_the_lift(
        repo, agy_env, tool):
    assert_denied(agy_judged(agy_env, repo / "src/main.ts", repo, tool=tool),
                  ("agy_source", "src/main.ts"))


def test_on_antigravity_a_source_write_named_by_target_file_is_denied_naming_the_lift(
        repo, agy_env):
    assert_denied(agy_judged(agy_env, repo / "src/main.ts", repo, key="TargetFile"),
                  ("agy_source", "src/main.ts"))


def test_on_antigravity_a_write_of_the_flow_state_is_denied_naming_orch_flow(repo, agy_env):
    assert_denied(agy_judged(agy_env, repo / ".orchestrator/state.json", repo),
                  ("agy_flow_state", ".orchestrator/state.json"))


def test_on_antigravity_a_session_never_marked_as_planning_is_not_guarded(repo, agy_env):
    assert agy_judged(agy_env, repo / "src/main.ts", repo, conversation="never-planned") is None


def test_on_antigravity_a_subagent_is_guarded_by_its_root_session_s_marker(repo, agy_env):
    assert_denied(agy_judged(agy_env, repo / "src/main.ts", repo, conversation="sub", root="s1"),
                  ("agy_source", "src/main.ts"))


@pytest.mark.parametrize("tool", ["read_file", "run_command", "Edit", ""])
def test_on_antigravity_a_tool_other_than_a_write_tool_is_let_through(repo, agy_env, tool):
    assert agy_judged(agy_env, repo / "src/main.ts", repo, tool=tool) is None
