"""autopilot-up, scripts/autopilot-up.py [--fresh] [--force] [name...], at
orch.autopilot_up's main(argv, env, root): against FakeDocker on its store
and real git in a plugin checkout built in tmp_path - docker/ with its env
files, the plugin manifest, a repository with one commit. The cases are
those of the bash suite it replaces, the deleted autopilot_up_test.sh,
carried over."""
from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from conftest import git_repo, has_locale, run_git, stop
from orch import autopilot_up
from orch.docker_fake import DockerStore

VERSION = "9.8.7"

_PLUGIN_TEMPLATES: dict[tuple[str, ...], tuple[Path, str]] = {}


def _plugin_template(env_files: tuple[str, ...]) -> tuple[Path, str]:
    cached = _PLUGIN_TEMPLATES.get(env_files)
    if cached is not None and cached[0].is_dir():
        return cached
    base = Path(tempfile.mkdtemp(prefix="orch-plugin-tpl-"))
    atexit.register(shutil.rmtree, str(base), True)
    (base / "docker").mkdir(parents=True)
    (base / ".claude-plugin").mkdir()
    (base / ".claude-plugin" / "plugin.json").write_text(
        '{\n  "name": "orchestrator",\n  "version": "%s"\n}\n' % VERSION)
    for name in env_files:
        (base / "docker" / name).write_text("")
    git_repo(base)
    run_git(base, "add", "-A")
    run_git(base, "commit", "-qm", "init")
    commit = run_git(base, "rev-parse", "--short", "HEAD")
    cached = (base, commit)
    _PLUGIN_TEMPLATES[env_files] = cached
    return cached


def plugin_tree(path, *env_files):
    """A plugin checkout at <path>: docker/ holding the empty <env_files>,
    .claude-plugin/plugin.json at VERSION, all of it committed. Its short
    commit."""
    base, commit = _plugin_template(tuple(env_files))
    shutil.copytree(str(base), str(path), symlinks=True, dirs_exist_ok=True)
    return commit


@pytest.fixture
def docker(tmp_path):
    """The fake's store, its engine test-engine."""
    store = DockerStore(str(tmp_path / "docker-store"))
    store.engine("test-engine")
    return store


@pytest.fixture
def up(tmp_path, docker, capsys):
    """Runs main on the plugin checkout tmp_path/plugin with the fake's
    store, its recorded calls cleared first: stdout, stderr, the exit status
    and the calls, each as `<argv> | <cwd> | <ORCH_ENV_FILE>`."""

    def run(*argv):
        docker.calls_clear()
        status = autopilot_up.main(list(argv),
                                   dict(os.environ, ORCH_DOCKER_FAKE_STORE=docker.store),
                                   str(tmp_path / "plugin"))
        out, err = capsys.readouterr()
        return out, err, status, logged(docker)

    return run


def logged(docker):
    """The fake's calls, each `<argv> | <cwd> | <ORCH_ENV_FILE>`."""
    return ["%s | %s | %s" % (" ".join(call.argv), call.cwd, call.env_file)
            for call in docker.calls()]


def has(calls, text):
    """Whether a call's argv holds <text>: its cwd and env file are left out,
    so a word in a directory's name never matches."""
    return any(text in call.split(" | ")[0] for call in calls)


@pytest.fixture
def plugin(tmp_path):
    """A plugin checkout at tmp_path/plugin with .env and .env.example: its
    short commit."""
    return plugin_tree(tmp_path / "plugin", ".env", ".env.example")


# --- arguments and the engine -------------------------------------------------


@pytest.mark.parametrize("option", ["--nope", "-f", "-"])
def test_an_unknown_option_exits_2_naming_it_before_any_docker_call(up, plugin, option):
    out, err, status, calls = up("work", option)

    assert (out, err, status, calls) == ("", "orch: unknown option %s\n" % option, 2, [])


def test_docker_info_failing_dies_before_any_project(up, plugin, docker):
    docker.info_fails()

    out, err, status, calls = up()

    assert (out, err, status) == ("", "orch: docker info failed; is Docker running?\n", 1)
    assert not has(calls, "compose")


# --- discovery and the compose command ------------------------------------------


def test_discovery_runs_the_default_and_each_named_project_never_example(tmp_path, up):
    commit = plugin_tree(tmp_path / "plugin", ".env", ".env.work", ".env.example")
    docker_dir = str(tmp_path / "plugin" / "docker")

    out, err, status, calls = up()

    assert (out, err, status) == (
        "engine: test-engine\n"
        ".env          (default)  created  orchestrator %s @ %s\n"
        ".env.work     (work)  created  orchestrator %s @ %s\n" % (VERSION, commit, VERSION, commit),
        "compose: up ok\ncompose: up ok\n", 0)
    assert "compose --env-file .env up -d --build | %s | .env" % docker_dir in calls
    assert "compose --env-file .env.work -p work up -d --build | %s | .env.work" % docker_dir \
        in calls
    assert not has(calls, "example")
    assert not has(calls, "--pull")


REFUSED_DEFAULT = (".env.default  failed  default is reserved for docker/.env; "
                   "rename docker/.env.default\n")


def test_discovery_refuses_env_default_in_its_place_and_brings_the_default_up_once(
        tmp_path, up):
    commit = plugin_tree(tmp_path / "plugin", ".env", ".env.default", ".env.work")

    out, _, status, calls = up()

    assert (out, status) == (
        "engine: test-engine\n"
        ".env          (default)  created  orchestrator %s @ %s\n"
        "%s"
        ".env.work     (work)  created  orchestrator %s @ %s\n"
        % (VERSION, commit, REFUSED_DEFAULT, VERSION, commit), 1)
    assert [call for call in calls if "--env-file .env up" in call] == [
        "compose --env-file .env up -d --build | %s | .env" % (tmp_path / "plugin" / "docker")]


def test_a_lone_env_default_is_refused_with_no_false_missing_env_line(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env.default")

    out, _, status, calls = up()

    assert (out, status) == ("engine: test-engine\n" + REFUSED_DEFAULT, 1)
    assert not has(calls, "compose")


def test_default_named_with_no_env_file_fails_naming_docker_env(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env.work")

    out, _, status, calls = up("default")

    assert (out, status) == ("engine: test-engine\n"
                             "default  failed  no env file docker/.env\n", 1)
    assert not has(calls, "compose")


# --- selection ------------------------------------------------------------------


def test_named_projects_run_alone_and_default_names_env(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env", ".env.work", ".env.side")

    _, _, _, work = up("work")
    _, _, _, default = up("default")

    assert has(work, "-p work up -d --build")
    assert not has(work, "side")
    assert not has(work, "--env-file .env up")
    assert has(default, "--env-file .env up -d --build")
    assert not has(default, "-p work")


def test_a_named_project_with_no_env_file_fails_and_the_rest_still_run(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env", ".env.work")

    out, _, status, calls = up("nope", "work")

    assert status == 1
    assert "nope  failed  no env file docker/.env.nope\n" in out
    assert has(calls, "-p work up -d --build")


def test_an_existing_example_env_file_is_still_no_project(tmp_path, up, plugin):
    out, _, status, calls = up("example")

    assert (out, status) == ("engine: test-engine\n"
                             "example  failed  no env file docker/.env.example\n", 1)
    assert not has(calls, "compose")


# --- the build ------------------------------------------------------------------


def test_fresh_builds_with_pull_and_no_cache_then_still_ups(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env")

    _, _, _, calls = up("--fresh")
    argvs = [call.split(" | ")[0] for call in calls]

    assert [argv for argv in argvs if " build" in argv or " up " in argv] == [
        "compose --env-file .env build --pull --no-cache",
        "compose --env-file .env up -d --build"]


def test_a_project_with_a_container_is_rebuilt_and_one_without_created(tmp_path, up, docker):
    commit = plugin_tree(tmp_path / "plugin", ".env", ".env.work")
    docker.containers("work", "abc123")

    out, _, _, _ = up()

    assert "(work)  rebuilt  orchestrator %s @ %s\n" % (VERSION, commit) in out
    assert "(default)  created" in out


def test_a_project_whose_container_list_cannot_be_read_is_still_brought_up_as_rebuilt(
        tmp_path, up, docker):
    commit = plugin_tree(tmp_path / "plugin", ".env")
    docker.fail("psa", "default")

    out, _, status, calls = up()

    assert (out.split("\n")[1:], status) == (
        [".env          (default)  rebuilt  orchestrator %s @ %s" % (VERSION, commit), ""], 0)
    assert has(calls, "up -d --build")


def test_the_project_name_comes_from_compose_config_s_name_line(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env")
    docker.config("default", "services:", "name:   custom")

    out, _, _, _ = up()

    assert "(custom)" in out


def test_a_config_with_no_name_line_names_the_project_by_its_flag_or_docker(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env", ".env.work")
    docker.config("default", "services:")
    docker.config("work", "services:")

    out, _, _, _ = up()

    assert ".env          (docker)  created" in out
    assert ".env.work     (work)  created" in out


# --- the busy probe -------------------------------------------------------------


@pytest.fixture
def probe_sent(tmp_path, up, docker):
    """The probe autopilot-up runs in a running container, read from the
    call that ran it: the argv's `sh -c` script."""
    plugin_tree(tmp_path / "plugin", ".env.side")
    docker.containers("side", "cid")
    docker.running("side", "cid")
    up()
    execs = [call for call in docker.calls() if "exec" in call.argv]
    assert len(execs) == 1
    return execs[0]


def test_the_probe_runs_with_exec_t_in_the_autopilot_service_as_the_module_s_probe(
        probe_sent, tmp_path):
    assert probe_sent.argv == ["compose", "--env-file", ".env.side", "-p", "side", "exec",
                               "-T", "autopilot", "sh", "-c", autopilot_up.PROBE]
    assert probe_sent.cwd == str(tmp_path / "plugin" / "docker")


def start_of(pid):
    """Field 22 of /proc/<pid>/stat, the process's start time."""
    with open("/proc/%d/stat" % pid) as f:
        return f.read().rsplit(") ", 1)[1].split()[19]


def run_probe(script, clone):
    """<script> run by sh with ORCH_CLONE_DIR <clone>: its stdout."""
    return subprocess.run(["sh", "-c", script], env=dict(os.environ, ORCH_CLONE_DIR=str(clone)),
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True,
                          timeout=30).stdout.decode()


@pytest.fixture
def live_pid():
    """A sleeping process's pid, killed after the test."""
    sleeper = subprocess.Popen(["sleep", "30"])
    yield sleeper.pid
    stop(sleeper)


@pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="needs /proc")
def test_the_probe_lists_each_live_issue_by_its_run_record_else_its_tick_record(
        probe_sent, tmp_path, live_pid):
    clone = tmp_path / "probe-clone"
    run_dir = clone / ".orchestrator" / "autopilot" / "run"
    run_dir.mkdir(parents=True)
    start = start_of(live_pid)
    records = {"11.pid": start, "12.pid": "1", "13.pid": None, "21.tick": start,
               "22.tick": "1", "23.pid": "1", "23.tick": start, "24.pid": start,
               "24.tick": start}
    for name, record_start in records.items():
        (run_dir / name).write_text(
            "%d%s\n" % (live_pid, "" if record_start is None else " " + record_start))

    probed = run_probe(probe_sent.argv[-1], clone)

    assert sorted(probed.split("\n")[:-1]) == ["11 ?", "13 ?", "21 pickup", "24 ?"]


@pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="needs /proc")
def test_the_probe_reads_what_the_liveness_module_writes(probe_sent, tmp_path, live_pid):
    from orch import liveness

    clone = tmp_path / "contract-clone"
    clone.mkdir()
    env = dict(os.environ)
    assert liveness.run_begin(str(clone), "41", live_pid, env)
    liveness.tick_begin(str(clone), "51", live_pid, env)
    liveness.tick_begin(str(clone), "52", live_pid, env)
    assert liveness.run_begin(str(clone), "52", live_pid, env)
    log = Path(liveness.log_path(str(clone), "41", "review", lambda: 1767225600.0))
    log.write_text("")
    newer = log.stat().st_mtime + 60
    for issue in ("41", "52"):
        for name in ("%s-notes.log" % issue, "%s-spec-copy-20260101-000000.log" % issue):
            stray = log.parent / name
            stray.write_text("")
            os.utime(stray, (newer, newer))

    probed = run_probe(probe_sent.argv[-1], clone)

    assert sorted(probed.split("\n")[:-1]) == ["41 review", "51 pickup", "52 ?"]


@pytest.fixture
def side(tmp_path, docker):
    """A plugin checkout holding .env.side alone, whose project's container
    runs, the probe finding #1590 in implement: its short commit."""
    commit = plugin_tree(tmp_path / "plugin", ".env.side")
    docker.containers("side", "cid")
    docker.running("side", "cid")
    docker.probe("side", "1590 implement")
    return commit


def test_a_busy_project_is_skipped_naming_the_session_and_not_recreated(up, side):
    out, _, status, calls = up()

    assert (out.split("\n")[1:], status) == (
        [".env.side     (side)  skipped  busy: #1590 implement", ""], 0)
    assert not has(calls, "up -d")


def test_force_recreates_a_busy_project_reporting_what_it_killed(up, side):
    out, _, status, calls = up("--force")

    assert "(side)  rebuilt  orchestrator %s @ %s forced: killed #1590 implement\n" % (
        VERSION, side) in out
    assert has(calls, "-p side up -d --build --force-recreate")
    assert status == 0


@pytest.mark.parametrize("what, argv", [("up", ("--force",)), ("build", ("--fresh", "--force"))])
def test_a_forced_failure_reports_failed_and_makes_no_kill_claim(up, side, docker, what, argv):
    docker.fail(what, "side")

    out, _, status, _ = up(*argv)

    assert status == 1
    assert "(side)  failed" in out
    assert "killed" not in out


def test_fresh_force_builds_then_recreates(up, side):
    _, _, _, calls = up("--fresh", "--force")
    argvs = [call.split(" | ")[0] for call in calls]

    assert [argv.split(" side ", 1)[1] for argv in argvs
            if " build" in argv or " up " in argv] == [
        "build --pull --no-cache", "up -d --build --force-recreate"]


def test_a_pickup_is_busy_and_forcing_lists_it_as_killed(up, side, docker):
    docker.probe("side", "1601 pickup")

    out, _, _, calls = up()
    forced, _, _, _ = up("--force")

    assert "(side)  skipped  busy: #1601 pickup\n" in out
    assert not has(calls, "up -d")
    assert "forced: killed #1601 pickup\n" in forced


def test_several_live_issues_are_listed_together_blank_lines_skipped(up, side, docker):
    docker.probe("side", "1590 implement", "", "1601 pickup")

    out, _, _, _ = up()

    assert "(side)  skipped  busy: #1590 implement, #1601 pickup\n" in out


def test_a_failed_probe_skips_the_project_unless_forced(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "cid")
    docker.running("default", "cid")
    docker.fail("probe", "default")

    out, _, status, calls = up()
    forced, _, _, forced_calls = up("--force")

    assert ("skipped  busy: unknown (probe failed)\n" in out, status) == (True, 0)
    assert not has(calls, "up -d")
    assert has(forced_calls, "up -d --build --force-recreate")
    assert "rebuilt  orchestrator %s" % VERSION in forced
    assert forced.endswith(" forced: killed unknown (probe failed)\n")


@pytest.fixture
def ps_fails(tmp_path, docker):
    """A plugin checkout holding .env alone, whose project's container runs
    but whose `compose ps -q` fails: its short commit."""
    commit = plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "cid")
    docker.running("default", "cid")
    docker.fail("ps", "default")
    return commit


def test_a_failed_ps_skips_the_project_as_busy_unknown_with_no_exec_or_up(up, ps_fails):
    out, _, status, calls = up()

    assert (out.split("\n")[1:], status) == (
        [".env          (default)  skipped  busy: unknown (ps failed)", ""], 0)
    assert not has(calls, " exec ")
    assert not has(calls, "up -d")


def test_force_recreates_a_project_whose_ps_failed_claiming_an_unknown_kill(up, ps_fails):
    out, _, status, calls = up("--force")

    assert (out.split("\n")[1:], status) == (
        [".env          (default)  rebuilt  orchestrator %s @ %s forced: killed unknown "
         "(ps failed)" % (VERSION, ps_fails), ""], 0)
    assert has(calls, "up -d --build --force-recreate")
    assert not has(calls, " exec ")


def test_a_forced_up_failing_after_a_failed_ps_reads_failed_with_no_kill_claim(
        up, ps_fails, docker):
    docker.fail("up", "default")

    out, _, status, _ = up("--force")

    assert (out.split("\n")[1:], status) == (
        [".env          (default)  failed   orchestrator %s @ %s" % (VERSION, ps_fails), ""], 1)


def test_a_container_not_running_is_not_probed_or_force_recreated(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "cid")

    out, _, _, calls = up()
    _, _, _, forced_calls = up("--force")

    assert not has(calls, " exec ")
    assert "rebuilt" in out
    assert not has(calls + forced_calls, "--force-recreate")


def test_an_idle_container_is_probed_and_rebuilt_with_nothing_killed(tmp_path, up, docker):
    commit = plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "cid")
    docker.running("default", "cid")

    out, _, _, calls = up()
    _, _, _, forced_calls = up("--force")

    assert has(calls, " exec ")
    assert out.endswith("rebuilt  orchestrator %s @ %s\n" % (VERSION, commit))
    assert has(forced_calls, "up -d --build")
    assert not has(calls + forced_calls, "--force-recreate")


# --- failures -------------------------------------------------------------------


def test_a_failed_up_reports_failed_and_the_later_project_still_runs(tmp_path, up, docker):
    commit = plugin_tree(tmp_path / "plugin", ".env", ".env.work")
    docker.fail("up", "default")

    out, err, status, _ = up()

    assert status == 1
    assert "(default)  failed   orchestrator %s @ %s\n" % (VERSION, commit) in out
    assert "(work)  created" in out
    assert "compose: up failed\n" in err


# --- the checkout ---------------------------------------------------------------


def checkout_state(root):
    """The checkout's HEAD, branch list, index and status."""
    return [run_git(root, *args) for args in (("rev-parse", "HEAD"), ("branch", "-a"),
                                              ("ls-files", "-s"), ("status", "--porcelain"))]


def test_a_clean_checkout_gives_no_warning(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env")

    _, err, _, _ = up()

    assert "uncommitted" not in err


def test_a_dirty_checkout_warns_still_builds_and_is_left_as_it_was(tmp_path, up):
    root = tmp_path / "plugin"
    plugin_tree(root, ".env")
    (root / "dirty.txt").write_text("x\n")
    before = checkout_state(root)

    _, err, _, calls = up()

    assert "orch: warning: the checkout has uncommitted changes; the build uses the working " \
        "tree\n" in err
    assert has(calls, "up -d --build")
    assert checkout_state(root) == before
    assert before[3] == "?? dirty.txt"


def test_a_checkout_outside_git_bakes_an_unknown_commit_with_no_warning(tmp_path, up):
    root = tmp_path / "plugin"
    (root / "docker").mkdir(parents=True)
    (root / "docker" / ".env").write_text("")
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "plugin.json").write_text('{\n  "version": "1.2.3"\n}\n')

    out, err, status, _ = up()

    assert (out.split("\n")[1], status) == (
        ".env          (default)  created  orchestrator 1.2.3 @ unknown", 0)
    assert "uncommitted" not in err


@pytest.mark.parametrize("manifest, version", [
    (None, "unknown"),
    ('{\n  "name": "x"\n}\n', "unknown"),
    ('{\n  "version" :  "2.0.0", "x": 1\n}\n', "2.0.0"),
    ('{\n  "version": 3\n}\n', '  "version": 3'),
    ('{"version": "4.0.0"}\n', "unknown"),
], ids=["no-manifest", "no-version", "spaced", "unquoted-read-whole", "not-at-line-start"])
def test_the_baked_version_is_read_from_the_manifest_s_first_version_line(tmp_path, up,
                                                                          manifest, version):
    root = tmp_path / "plugin"
    plugin_tree(root, ".env")
    if manifest is None:
        (root / ".claude-plugin" / "plugin.json").unlink()
    else:
        (root / ".claude-plugin" / "plugin.json").write_text(manifest)
    run_git(root, "commit", "-qam", "manifest", "--allow-empty")
    commit = run_git(root, "rev-parse", "--short", "HEAD")

    out, _, _, _ = up()

    assert out.split("\n")[1] == ".env          (default)  created  orchestrator %s @ %s" % (
        version, commit)


# --- replaced images ------------------------------------------------------------


@pytest.fixture
def rebuilt(tmp_path, docker):
    """A plugin checkout holding .env, its project existing, its image name
    repo/img:tag pointing at old1 before the build and new1 after."""
    plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "abc123")
    docker.images("default", "repo/img:tag")
    docker.image("repo/img:tag", "old1")
    docker.image_after("repo/img:tag", "new1")
    return docker


def removed(calls):
    """The image IDs the calls removed, in order."""
    return [call.split(" | ")[0][len("image rm "):] for call in calls
            if call.startswith("image rm ")]


def test_a_rebuild_removes_the_image_it_replaced_never_forced_never_pruning(up, rebuilt):
    out, err, _, calls = up()

    assert removed(calls) == ["old1"]
    assert not has(calls, " -f")
    assert "Deleted: sha256:old1\n" in err
    assert len(out.split("\n")[:-1]) == 2 and "Deleted" not in out
    assert not has(calls, "prune")


def test_an_unchanged_image_removes_nothing(up, rebuilt):
    rebuilt.image_after("repo/img:tag", "old1")

    assert removed(up()[3]) == []


def test_the_container_s_old_image_is_removed_too(up, rebuilt):
    rebuilt.container_images("default", "cold")
    rebuilt.container_images_after("default", "cnew")

    assert removed(up()[3]) == ["old1", "cold"]


def test_an_id_both_lookups_find_prefixed_or_not_is_removed_once_normalised(up, rebuilt):
    rebuilt.container_images("default", "old1")
    rebuilt.container_images_after("default", "sha256:new1")

    assert removed(up()[3]) == ["old1"]


def test_an_old_id_still_the_container_s_image_is_kept(up, rebuilt):
    rebuilt.container_images("default", "old1")
    rebuilt.container_images_after("default", "old1")

    assert removed(up()[3]) == []


@pytest.mark.parametrize("what, argv", [("up", ()), ("build", ("--fresh",))])
def test_a_failed_up_or_fresh_build_removes_nothing(up, rebuilt, what, argv):
    rebuilt.fail(what, "default")

    assert removed(up(*argv)[3]) == []


def test_fresh_looks_the_images_up_before_the_build_and_removes_the_old_one(up, rebuilt):
    _, _, _, calls = up("--fresh")

    order = []
    for call in calls:
        argv = call.split(" | ")[0]
        step = next((word for word in ("image inspect", "build --pull --no-cache",
                                       "up -d --build", "image rm") if word in argv), None)
        if step and (not order or order[-1] != step):
            order.append(step)
    assert order == ["image inspect", "build --pull --no-cache", "up -d --build",
                     "image inspect", "image rm"]
    assert removed(calls) == ["old1"]


def test_a_busy_skip_removes_nothing_and_a_forced_recreate_removes_the_old_id(up, rebuilt):
    rebuilt.running("default", "cid")
    rebuilt.probe("default", "1590 implement")

    out, _, _, calls = up()
    _, _, _, forced_calls = up("--force")

    assert ("skipped" in out, removed(calls)) == (True, [])
    assert removed(forced_calls) == ["old1"]


def test_a_ps_failed_skip_removes_nothing(up, rebuilt):
    rebuilt.running("default", "cid")
    rebuilt.fail("ps", "default")

    out, _, _, calls = up()

    assert ("busy: unknown (ps failed)" in out, removed(calls)) == (True, [])


def test_a_first_creation_removes_nothing_and_is_quiet(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env")
    docker.images("default", "repo/img:tag")
    docker.image_after("repo/img:tag", "new1")

    out, err, _, calls = up()

    assert "created" in out
    assert (removed(calls), err) == ([], "compose: up ok\n")


def test_no_id_after_the_up_removes_nothing(up, rebuilt):
    rebuilt.image("repo/img:tag", None)
    rebuilt.image_after("repo/img:tag", None)
    rebuilt.container_images("default", "old1")
    rebuilt.container_images_after("default")

    assert removed(up()[3]) == []


def test_a_refused_removal_warns_and_the_next_project_s_still_goes(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env", ".env.work")
    for key in ("default", "work"):
        docker.containers(key, "abc123")
        docker.images(key, "repo/%s:tag" % key)
        docker.image("repo/%s:tag" % key, "old-" + key)
        docker.image_after("repo/%s:tag" % key, "new-" + key)
    docker.rm_refuses("old-default")

    out, err, status, calls = up()

    assert status == 0
    assert "orch: warning: could not remove image old-default\n" in err
    assert "(default)  rebuilt" in out
    assert removed(calls) == ["old-default", "old-work"]


# --- the entry script, end to end -------------------------------------------------

SCRIPTS = Path(__file__).resolve().parents[2]

# A docker for the run, first on PATH: it logs each call's arguments, directory
# and ORCH_ENV_FILE, names the engine e2e-engine, prints a line for an up on
# its stdout, and answers every other call with nothing.
FAKE_DOCKER = r'''#!/bin/sh
printf '%s|%s|%s\n' "$*" "$PWD" "${ORCH_ENV_FILE:-}" >>"$DOCKER_LOG"
case "$1" in
  info) echo e2e-engine ;;
  compose) case "$*" in *" up "*) echo "up output" ;; esac ;;
esac
exit 0
'''


def entry_checkout(tmp_path, *env_files):
    """A plugin checkout at tmp_path/plugin holding <env_files>, this tree's
    autopilot-up.py and orch package, and an orch package beside the script
    that must not shadow orch_py's, all of it committed: the checkout and its
    short commit."""
    root = tmp_path / "plugin"
    plugin_tree(root, *env_files)
    (root / "scripts").mkdir()
    shutil.copy2(SCRIPTS / "autopilot-up.py", root / "scripts" / "autopilot-up.py")
    shutil.copytree(SCRIPTS / "orch_py" / "orch", root / "scripts" / "orch_py" / "orch",
                    ignore=shutil.ignore_patterns("__pycache__"))
    # An orch package beside the script, on the path Python gives it, that
    # must not shadow orch_py's.
    (root / "scripts" / "orch").mkdir()
    (root / "scripts" / "orch" / "__init__.py").write_text('raise SystemExit("shadowed")\n')
    run_git(root, "add", "-A")
    run_git(root, "commit", "-qm", "scripts")
    return root, run_git(root, "rev-parse", "--short", "HEAD")


def run_entry(tmp_path, root, *argv, **env):
    """Runs <root>'s autopilot-up.py on <argv> from tmp_path, with <env> over
    the environment and a docker logging to tmp_path/docker.log first on PATH:
    the finished process."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    return subprocess.run(
        [str(root / "scripts" / "autopilot-up.py")] + list(argv), cwd=str(tmp_path),
        env=dict(os.environ, PATH="%s%s%s" % (bin_dir, os.pathsep, os.environ["PATH"]),
                 DOCKER_LOG=str(tmp_path / "docker.log"), PYTHONDONTWRITEBYTECODE="1", **env),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)


def test_the_entry_script_hands_off_to_main_on_the_checkout_above_it(tmp_path):
    root, commit = entry_checkout(tmp_path, ".env")

    run = run_entry(tmp_path, root, "--force")

    assert (run.stdout.decode(), run.stderr.decode(), run.returncode) == (
        "engine: e2e-engine\n"
        ".env          (docker)  created  orchestrator %s @ %s\n" % (VERSION, commit),
        "up output\n", 0)
    assert "compose --env-file .env up -d --build|%s|.env" % (root / "docker") in \
        (tmp_path / "docker.log").read_text().split("\n")


@pytest.mark.skipif(not has_locale("en_US.UTF-8"), reason="needs the en_US.UTF-8 locale")
def test_discovered_projects_run_in_the_locale_s_collation_order_as_the_shell_glob_gave(
        tmp_path):
    # autopilot-up.sh's .env.* glob sorted by the locale's collation:
    # en_US.UTF-8 puts a before B, where code points put B (0x42) first.
    root, commit = entry_checkout(tmp_path, ".env.B", ".env.a")

    run = run_entry(tmp_path, root, LC_ALL="en_US.UTF-8")

    assert run.stdout.decode().split("\n")[1:3] == [
        ".env.a        (a)  created  orchestrator %s @ %s" % (VERSION, commit),
        ".env.B        (B)  created  orchestrator %s @ %s" % (VERSION, commit)]
