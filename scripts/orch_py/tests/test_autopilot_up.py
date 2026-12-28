"""autopilot-up, scripts/autopilot-up.py [--fresh] [--force] [name...], at
orch.autopilot_up's main(argv, env, root): against FakeDocker on its store
and real git in a plugin checkout built in tmp_path - docker/ with its env
files, the plugin manifest, a repository with one commit. The cases are
those of the bash suite it replaces, the deleted autopilot_up_test.sh,
carried over."""
from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import fresh_loaded, git_repo, needs_proc, new_template, run_git, stop
from orch import autopilot_up
from orch.docker_fake import DockerStore

VERSION = "9.8.7"


@functools.lru_cache(maxsize=None)
def _plugin_template(env_files: tuple[str, ...]) -> tuple[Path, str]:
    """plugin_tree's template for <env_files>, built once per process for each
    and never changed after: (its root, its short commit)."""
    base = new_template()
    (base / "docker").mkdir(parents=True)
    (base / ".claude-plugin").mkdir()
    (base / ".claude-plugin" / "plugin.json").write_text(
        '{\n  "name": "orchestrator",\n  "version": "%s"\n}\n' % VERSION)
    for name in env_files:
        (base / "docker" / name).write_text("")
    git_repo(base)
    run_git(base, "add", "-A")
    run_git(base, "commit", "-qm", "init")
    return base, run_git(base, "rev-parse", "--short", "HEAD")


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


def argvs(calls):
    """Each call's argv, its cwd and env file left out."""
    return [call.split(" | ")[0] for call in calls]


def step(argv):
    """The step a call's <argv> is in the order a project is brought up: the
    first two words of an `image` call, else its compose verb, the first of
    exec, build and up in the argv's own word order; None for any other
    call."""
    words = argv.split(" ")
    if words[0] == "image":
        return " ".join(words[:2])
    return next((word for word in words if word in ("exec", "build", "up")), None)


def ups(calls):
    """The argv of each `up` call, in order: compared whole, so an up that
    also builds never passes for one that does not."""
    return [argv for argv in argvs(calls) if step(argv) == "up"]


def execs(calls):
    """The argv of each `exec` call, in order: the busy probes run."""
    return [argv for argv in argvs(calls) if step(argv) == "exec"]


def has(calls, text):
    """Whether a call's argv holds <text>: its cwd and env file are left out,
    so a word in a directory's name never matches."""
    return any(text in argv for argv in argvs(calls))


@pytest.fixture
def plugin(tmp_path):
    """A plugin checkout at tmp_path/plugin with .env and .env.example: its
    short commit."""
    return plugin_tree(tmp_path / "plugin", ".env", ".env.example")


# --- arguments and the engine -------------------------------------------------


def test_an_unknown_option_exits_2_naming_it_before_any_docker_call(up, plugin):
    out, err, status, calls = up("work", "--nope")

    assert (out, err, status, calls) == ("", "orch: unknown option --nope\n", 2, [])


def test_docker_info_failing_dies_before_any_project(up, plugin, docker):
    docker.info_fails()

    out, err, status, calls = up()

    assert (out, err, status) == ("", "orch: docker info failed; is Docker running?\n", 1)
    assert not has(calls, "compose ")


# --- discovery and the compose command ------------------------------------------


def test_discovery_runs_the_default_and_each_named_project_never_example(tmp_path, up):
    commit = plugin_tree(tmp_path / "plugin", ".env", ".env.work", ".env.example")
    docker_dir = str(tmp_path / "plugin" / "docker")

    out, err, status, calls = up()

    assert (out, err, status) == (
        "engine: test-engine\n"
        ".env          (default)  created  orchestrator %s @ %s\n"
        ".env.work     (work)  created  orchestrator %s @ %s\n" % (VERSION, commit, VERSION, commit),
        "compose: build ok\ncompose: up ok\ncompose: build ok\ncompose: up ok\n", 0)
    assert ups(calls) == ["compose --env-file .env up -d",
                          "compose --env-file .env.work -p work up -d"]
    assert "compose --env-file .env build | %s | .env" % docker_dir in calls
    assert "compose --env-file .env up -d | %s | .env" % docker_dir in calls
    assert "compose --env-file .env.work -p work build | %s | .env.work" % docker_dir in calls
    assert "compose --env-file .env.work -p work up -d | %s | .env.work" % docker_dir in calls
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
        "compose --env-file .env up -d | %s | .env" % (tmp_path / "plugin" / "docker")]


def test_default_named_with_no_env_file_fails_naming_docker_env(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env.work")

    out, _, status, calls = up("default")

    assert (out, status) == ("engine: test-engine\n"
                             "default  failed  no env file docker/.env\n", 1)
    assert not has(calls, "compose ")


# --- selection ------------------------------------------------------------------


def test_named_projects_run_alone_and_default_names_env(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env", ".env.work", ".env.side")

    _, _, _, work = up("work")
    _, _, _, default = up("default")

    assert ups(work) == ["compose --env-file .env.work -p work up -d"]
    assert not has(work, "side")
    assert ups(default) == ["compose --env-file .env up -d"]
    assert not has(default, "-p work")


def test_a_named_project_with_no_env_file_fails_and_the_rest_still_run(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env", ".env.work")

    out, _, status, calls = up("nope", "work")

    assert status == 1
    assert "nope  failed  no env file docker/.env.nope\n" in out
    assert ups(calls) == ["compose --env-file .env.work -p work up -d"]


def test_an_existing_example_env_file_is_still_no_project(tmp_path, up, plugin):
    out, _, status, calls = up("example")

    assert (out, status) == ("engine: test-engine\n"
                             "example  failed  no env file docker/.env.example\n", 1)
    assert not has(calls, "compose ")


# --- the build ------------------------------------------------------------------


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
    assert ups(calls) == ["compose --env-file .env up -d"]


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
    """The docker call that ran autopilot-up's probe in a running container,
    its argv ending in the `sh -c` script."""
    plugin_tree(tmp_path / "plugin", ".env.side")
    docker.containers("side", "cid")
    docker.running("side", "cid")
    up()
    probes = [call for call in docker.calls() if step(" ".join(call.argv)) == "exec"]
    assert len(probes) == 1
    return probes[0]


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


@needs_proc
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


@needs_proc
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


@needs_proc
@pytest.mark.parametrize("log_offsets, phase", [
    pytest.param({"spec": -60}, "?", id="only-an-earlier-sessions-log"),
    pytest.param({"spec": -60, "review": 60}, "review", id="its-own-log-beside-an-earlier-one"),
    pytest.param({"review": 0}, "review", id="a-log-changed-with-the-record"),
])
def test_the_probe_takes_no_phase_from_a_log_older_than_the_run_record(
        probe_sent, tmp_path, live_pid, log_offsets, phase):
    """<log_offsets> maps each log's phase to its last change, in seconds from
    the run record's."""
    from orch import liveness

    clone = tmp_path / "aged-clone"
    clone.mkdir()
    assert liveness.run_begin(str(clone), "61", live_pid, dict(os.environ))
    recorded = 1767225600
    os.utime(Path(liveness.run_dir(str(clone))) / "61.pid", (recorded, recorded))
    for log_phase, offset in log_offsets.items():
        changed = recorded + offset
        log = Path(liveness.log_path(str(clone), "61", log_phase, lambda: changed))
        log.write_text("")
        os.utime(log, (changed, changed))

    assert run_probe(probe_sent.argv[-1], clone) == "61 %s\n" % phase


@pytest.fixture
def side(tmp_path, docker):
    """A plugin checkout holding .env.side alone, whose project's container
    runs, the probe finding #1590 in implement: its short commit."""
    commit = plugin_tree(tmp_path / "plugin", ".env.side")
    docker.containers("side", "cid")
    docker.running("side", "cid")
    docker.probe("side", "1590 implement")
    return commit


def test_a_busy_project_is_built_then_skipped_naming_the_session_and_not_recreated(
        up, side):
    out, _, status, calls = up()

    assert (out.split("\n")[1:], status) == (
        [".env.side     (side)  skipped  busy: #1590 implement", ""], 0)
    assert "compose --env-file .env.side -p side build" in argvs(calls)
    assert ups(calls) == []


def test_force_recreates_a_busy_project_reporting_what_it_killed(up, side):
    out, _, status, calls = up("--force")

    assert "(side)  rebuilt  orchestrator %s @ %s forced: killed #1590 implement\n" % (
        VERSION, side) in out
    assert ups(calls) == ["compose --env-file .env.side -p side up -d --force-recreate"]
    assert status == 0


@pytest.mark.parametrize("what", ["up", "build"])
def test_a_forced_failure_reports_failed_and_makes_no_kill_claim(up, side, docker, what):
    docker.fail(what, "side")

    out, _, status, _ = up("--force")

    assert status == 1
    assert "(side)  failed" in out
    assert "killed" not in out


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
    assert ups(calls) == []
    assert ups(forced_calls) == ["compose --env-file .env up -d --force-recreate"]
    assert "rebuilt  orchestrator %s" % VERSION in forced
    assert forced.endswith(" forced: killed unknown (probe failed)\n")


def test_a_failed_ps_skips_the_project_unless_forced(tmp_path, up, docker):
    commit = plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "cid")
    docker.running("default", "cid")
    docker.fail("ps", "default")

    out, _, status, calls = up()
    forced, _, forced_status, forced_calls = up("--force")

    assert (out.split("\n")[1:], status) == (
        [".env          (default)  skipped  busy: unknown (ps failed)", ""], 0)
    assert execs(calls) == []
    assert ups(calls) == []
    assert (forced.split("\n")[1:], forced_status) == (
        [".env          (default)  rebuilt  orchestrator %s @ %s forced: killed unknown "
         "(ps failed)" % (VERSION, commit), ""], 0)
    assert ups(forced_calls) == ["compose --env-file .env up -d --force-recreate"]
    assert execs(forced_calls) == []


def test_a_container_not_running_is_not_probed_or_force_recreated(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "cid")

    out, _, _, calls = up()
    _, _, _, forced_calls = up("--force")

    assert execs(calls) == []
    assert "rebuilt" in out
    assert not has(calls + forced_calls, "--force-recreate")


def test_an_idle_container_is_probed_and_rebuilt_with_nothing_killed(tmp_path, up, docker):
    commit = plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "cid")
    docker.running("default", "cid")

    out, _, _, calls = up()
    _, _, _, forced_calls = up("--force")

    assert execs(calls)
    assert out.endswith("rebuilt  orchestrator %s @ %s\n" % (VERSION, commit))
    assert ups(calls + forced_calls) == ["compose --env-file .env up -d"] * 2


# --- failures -------------------------------------------------------------------


def test_a_failed_up_reports_failed_and_the_later_project_still_runs(tmp_path, up, docker):
    commit = plugin_tree(tmp_path / "plugin", ".env", ".env.work")
    docker.fail("up", "default")

    out, err, status, _ = up()

    assert status == 1
    assert "(default)  failed   orchestrator %s @ %s\n" % (VERSION, commit) in out
    assert "(work)  created" in out
    assert "compose: up failed\n" in err


@pytest.mark.parametrize("options", [(), ("--fresh",)], ids=["plain", "fresh"])
def test_a_failed_build_reports_failed_and_runs_no_probe_no_up_and_no_image_lookup(
        tmp_path, up, docker, options):
    commit = plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "cid")
    docker.running("default", "cid")
    docker.fail("build", "default")

    out, _, status, calls = up(*options)

    assert (out.split("\n")[1:], status) == (
        [".env          (default)  failed   orchestrator %s @ %s" % (VERSION, commit), ""], 1)
    assert execs(calls) == []
    assert ups(calls) == []
    assert step(argvs(calls)[-1]) == "build"


# --- the checkout ---------------------------------------------------------------


def checkout_state(root):
    """The checkout's HEAD, branch list, index and status."""
    return [run_git(root, *args) for args in (("rev-parse", "HEAD"), ("branch", "-a"),
                                              ("ls-files", "-s"), ("status", "--porcelain"))]


def test_a_dirty_checkout_warns_still_builds_and_is_left_as_it_was(tmp_path, up):
    root = tmp_path / "plugin"
    plugin_tree(root, ".env")
    (root / "dirty.txt").write_text("x\n")
    before = checkout_state(root)

    _, err, _, calls = up()

    assert "orch: warning: the checkout has uncommitted changes; the build uses the working " \
        "tree\n" in err
    assert ups(calls) == ["compose --env-file .env up -d"]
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


# --- replaced images ------------------------------------------------------------


@pytest.fixture
def rebuilt(tmp_path, docker):
    """A plugin checkout holding .env, its project existing, its image name
    repo/img:tag pointing at old1 before the build and new1 after, old1
    still existing after the up."""
    plugin_tree(tmp_path / "plugin", ".env")
    docker.containers("default", "abc123")
    docker.images("default", "repo/img:tag")
    docker.image("repo/img:tag", "old1")
    docker.image("old1", "old1")
    docker.image_after("repo/img:tag", "new1")
    return docker


def removed(calls):
    """The image IDs the calls removed, in order."""
    return [argv[len("image rm "):] for argv in argvs(calls)
            if argv.startswith("image rm ")]


def test_a_rebuild_removes_the_image_it_replaced_never_forced_never_pruning(up, rebuilt):
    out, err, _, calls = up()

    assert removed(calls) == ["old1"]
    assert not has(calls, " -f")
    assert "Deleted: sha256:old1\n" in err
    assert len(out.split("\n")[:-1]) == 2 and "Deleted" not in out
    assert not has(calls, "prune")


def test_an_old_image_docker_already_removed_is_skipped_with_no_warning(up, rebuilt):
    rebuilt.image("old1", None)

    out, err, status, calls = up()

    assert removed(calls) == []
    assert "could not remove image" not in err
    assert "No such image" not in err
    assert "(default)  rebuilt" in out
    assert status == 0


def test_an_unchanged_image_removes_nothing(up, rebuilt):
    rebuilt.image_after("repo/img:tag", "old1")

    assert removed(up()[3]) == []


def test_the_container_s_old_image_is_removed_too(up, rebuilt):
    rebuilt.container_images("default", "cold")
    rebuilt.container_images_after("default", "cnew")
    rebuilt.image("cold", "cold")

    assert removed(up()[3]) == ["old1", "cold"]


def test_an_id_both_lookups_find_prefixed_or_not_is_removed_once_normalised(up, rebuilt):
    rebuilt.container_images("default", "old1")
    rebuilt.container_images_after("default", "sha256:new1")

    assert removed(up()[3]) == ["old1"]


def test_an_old_id_still_the_container_s_image_is_kept(up, rebuilt):
    rebuilt.container_images("default", "old1")
    rebuilt.container_images_after("default", "old1")

    assert removed(up()[3]) == []


def test_a_failed_build_removes_nothing(up, rebuilt):
    rebuilt.fail("build", "default")

    assert removed(up()[3]) == []


@pytest.mark.parametrize("container_image, gone", [("cold", ["old1"]), ("old1", [])],
                         ids=["unused", "in-use"])
def test_a_failed_up_removes_the_image_its_build_replaced_unless_a_container_uses_it(
        up, rebuilt, container_image, gone):
    rebuilt.container_images("default", container_image)
    rebuilt.image("cold", "cold")
    rebuilt.fail("up", "default")

    out, _, status, calls = up()

    assert removed(calls) == gone
    assert "(default)  failed" in out
    assert status == 1


@pytest.mark.parametrize("options, probed, build, up_argv, killed", [
    ((), (), "build", "up -d", ""),
    (("--fresh",), (), "build --pull --no-cache", "up -d", ""),
    (("--force",), ("1590 implement",), "build", "up -d --force-recreate",
     " forced: killed #1590 implement"),
], ids=["plain", "fresh", "force"])
def test_the_images_are_looked_up_then_built_then_probed_then_upped_then_removed(
        up, rebuilt, options, probed, build, up_argv, killed):
    rebuilt.running("default", "abc123")
    rebuilt.probe("default", *probed)

    out, _, _, calls = up(*options)

    order = []
    for name in filter(None, map(step, argvs(calls))):
        if not order or order[-1] != name:
            order.append(name)
    assert order == ["image inspect", "build", "exec", "up", "image inspect", "image rm"]
    assert [argv for argv in argvs(calls) if step(argv) == "build"] == [
        "compose --env-file .env " + build]
    assert ups(calls) == ["compose --env-file .env " + up_argv]
    assert out.split("\n")[1].endswith(killed)
    assert removed(calls) == ["old1"]


def test_a_busy_skip_removes_its_name_s_old_image_and_the_next_idle_run_its_container_s(
        up, rebuilt):
    rebuilt.running("default", "abc123")
    rebuilt.container_images("default", "cold")
    rebuilt.container_images_after("default", "cnew")
    rebuilt.image("cold", "cold")
    rebuilt.probe("default", "1590 implement")

    skipped, _, _, skipped_calls = up()
    rebuilt.probe("default")
    _, _, _, calls = up()

    assert "skipped  busy: #1590 implement\n" in skipped
    assert (ups(skipped_calls), removed(skipped_calls)) == ([], ["old1"])
    assert ups(calls) == ["compose --env-file .env up -d"]
    assert removed(calls) == ["cold"]


@pytest.mark.parametrize("what", ["ps", "probe"])
def test_a_skip_as_busy_unknown_removes_its_name_s_old_image_and_keeps_its_container_s(
        up, rebuilt, what):
    rebuilt.running("default", "abc123")
    rebuilt.container_images("default", "cold")
    rebuilt.image("cold", "cold")
    rebuilt.fail(what, "default")

    out, _, _, calls = up()

    assert "skipped  busy: unknown (%s failed)\n" % what in out
    assert removed(calls) == ["old1"]


def test_each_busy_run_removes_the_image_its_build_replaced_but_not_the_container_s(
        up, rebuilt):
    rebuilt.running("default", "abc123")
    rebuilt.container_images("default", "old1")
    rebuilt.image("new1", "new1")
    rebuilt.probe("default", "1590 implement")

    first_calls = up()[3]
    rebuilt.image_after("repo/img:tag", "new2")
    second_calls = up()[3]
    rebuilt.probe("default")
    rebuilt.container_images_after("default", "new2")
    idle_calls = up()[3]

    assert ups(first_calls + second_calls) == []
    assert removed(first_calls) == []
    assert removed(second_calls) == ["new1"]
    assert removed(idle_calls) == ["old1"]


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
        docker.image("old-" + key, "old-" + key)
        docker.image_after("repo/%s:tag" % key, "new-" + key)
    docker.rm_refuses("old-default")

    out, err, status, calls = up()

    assert status == 0
    assert "orch: warning: could not remove image old-default\n" in err
    assert "(default)  rebuilt" in out
    assert removed(calls) == ["old-default", "old-work"]


def test_a_refused_removal_on_a_skipped_run_warns_and_the_run_still_exits_0(up, rebuilt):
    rebuilt.running("default", "abc123")
    rebuilt.probe("default", "1590 implement")
    rebuilt.rm_refuses("old1")

    out, err, status, _ = up()

    assert "orch: warning: could not remove image old1\n" in err
    assert out.endswith("(default)  skipped  busy: #1590 implement\n")
    assert status == 0


def test_a_refused_removal_after_a_failed_up_warns_and_the_run_still_fails(up, rebuilt):
    rebuilt.fail("up", "default")
    rebuilt.rm_refuses("old1")

    out, err, status, _ = up()

    assert "orch: warning: could not remove image old1\n" in err
    assert "(default)  failed" in out
    assert status == 1


# --- the dashboard ---------------------------------------------------------------

DASHBOARD_UP = "compose --env-file dashboard.env -p orch-dashboard -f - up -d"


def test_the_dashboard_comes_up_last_with_one_line_while_its_settings_file_exists(
        tmp_path, up):
    commit = plugin_tree(tmp_path / "plugin", ".env.work", "dashboard.env")

    out, _, status, calls = up()

    assert (out, status) == (
        "engine: test-engine\n"
        ".env.work     (work)  created  orchestrator %s @ %s\n"
        "dashboard.env (orch-dashboard)  created  orchestrator %s @ %s\n"
        % (VERSION, commit, VERSION, commit), 0)
    assert ups(calls) == ["compose --env-file .env.work -p work up -d", DASHBOARD_UP]


def dashboard_service(docker):
    """The one service of the compose file the dashboard's `up` was given,
    and that file's volumes."""
    [call] = [call for call in docker.calls() if " ".join(call.argv) == DASHBOARD_UP]
    document = json.loads(call.stdin)
    [service] = document["services"].values()
    return service, document["volumes"]


def test_the_dashboard_is_published_on_the_loopback_address_alone(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", "dashboard.env")

    up()

    service, _ = dashboard_service(docker)
    assert service["ports"] == [{"target": 8787, "host_ip": "127.0.0.1",
                                 "published": "${ORCH_DASHBOARD_PORT:-8787}"}]
    assert service["environment"]["ORCH_DASHBOARD_PORT"] == "8787"
    assert service["environment"]["ORCH_DASHBOARD_ADDRESS"] == "0.0.0.0"


def test_the_dashboard_gets_its_settings_file_and_each_volume_read_only_and_nothing_else(
        tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env", ".env.default", ".env.new", ".env.work",
                "dashboard.env")
    docker.volumes("custom_repo", "work_repo", "other_repo", "default_repo", "work_data")
    docker.config("default", "name: custom")

    up()

    service, volumes = dashboard_service(docker)
    assert service["env_file"] == "dashboard.env"
    assert service["user"] == "1000:1000"
    assert service["volumes"] == [
        {"type": "volume", "source": name + "_repo", "target": "/autopilots/" + name,
         "read_only": True, "volume": {"nocopy": True}} for name in ("custom", "work")]
    assert volumes == {name: {"external": True, "name": name}
                       for name in ("custom_repo", "work_repo")}


def test_the_dashboard_starts_with_no_autopilot_s_volume(tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env.new", "dashboard.env")

    out, _, status, _ = up()

    service, volumes = dashboard_service(docker)
    assert (service["volumes"], volumes) == ([], {})
    assert ("(orch-dashboard)  created" in out, status) == (True, 0)


def test_a_volume_lookup_that_fails_fails_the_dashboard_before_any_build(tmp_path, up, docker):
    commit = plugin_tree(tmp_path / "plugin", ".env.work", "dashboard.env")
    docker.containers("orch-dashboard", "cid")
    docker.volumes_fail()

    out, _, status, calls = up()

    assert (out.split("\n")[1:], status) == ([
        ".env.work     (work)  created  orchestrator %s @ %s" % (VERSION, commit),
        "dashboard.env (orch-dashboard)  failed   could not list the volumes", ""], 1)
    assert not has(calls, "orch-dashboard")


@pytest.mark.parametrize("named, brought_up", [
    (("dashboard",), [DASHBOARD_UP]),
    (("dashboard", "work"), ["compose --env-file .env.work -p work up -d", DASHBOARD_UP]),
    (("work",), ["compose --env-file .env.work -p work up -d"]),
], ids=["alone", "beside an autopilot", "not named"])
def test_dashboard_names_it_and_it_comes_last_whatever_the_order(tmp_path, up, named, brought_up):
    plugin_tree(tmp_path / "plugin", ".env.side", ".env.work", "dashboard.env")

    _, _, status, calls = up(*named)

    assert (ups(calls), status) == (brought_up, 0)


def test_dashboard_named_without_its_settings_file_fails_as_a_missing_env_file(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env.work")

    out, _, status, calls = up("dashboard")

    assert (out, status) == ("engine: test-engine\n"
                             "dashboard  failed  no env file docker/dashboard.env\n", 1)
    assert not has(calls, "compose ")


def test_an_autopilot_named_dashboard_is_refused_and_the_dashboard_still_comes_up(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env.dashboard", "dashboard.env")

    out, _, status, calls = up()

    assert out.split("\n")[1] == (
        ".env.dashboard  failed  dashboard is reserved for docker/dashboard.env; "
        "rename docker/.env.dashboard")
    assert (ups(calls), status) == ([DASHBOARD_UP], 1)


@pytest.mark.parametrize("named, label", [
    ((), ".env.orch-dashboard"), (("orch-dashboard",), "orch-dashboard")],
    ids=["discovered", "named"])
def test_an_autopilot_named_as_the_dashboard_s_project_is_refused_and_never_taken_for_it(
        tmp_path, up, docker, named, label):
    plugin_tree(tmp_path / "plugin", ".env.orch-dashboard")
    # The autopilot's own, from before its name was refused.
    docker.containers("orch-dashboard", "cid")

    out, _, status, calls = up(*named)

    assert (out, status) == (
        "engine: test-engine\n"
        "%s  failed  orch-dashboard is reserved for docker/dashboard.env; "
        "rename docker/.env.orch-dashboard\n" % label, 1)
    assert not has(calls, "compose ")


def test_a_dashboard_left_without_its_settings_file_stays_and_the_run_says_how_to_remove_it(
        tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env.work")
    docker.containers("orch-dashboard", "cid")

    out, _, status, calls = up()

    assert (out.split("\n")[2:], status) == ([
        "dashboard.env (orch-dashboard)  skipped  no docker/dashboard.env; to remove it: "
        "docker compose -p orch-dashboard down --remove-orphans", ""], 0)
    assert ups(calls) == ["compose --env-file .env.work -p work up -d"]


def test_with_no_settings_file_and_no_container_nothing_is_said_of_a_dashboard(tmp_path, up):
    plugin_tree(tmp_path / "plugin", ".env.work")

    out, err, status, _ = up()

    assert ("dashboard" in out + err, status) == (False, 0)


def test_a_dashboard_that_cannot_be_looked_up_without_its_settings_file_is_a_warning(
        tmp_path, up, docker):
    plugin_tree(tmp_path / "plugin", ".env.work")
    docker.fail("psa", "orch-dashboard")

    out, err, status, _ = up()

    assert ("dashboard" in out, status) == (False, 0)
    assert "orch: warning: could not look for a dashboard left without docker/dashboard.env\n" in err


@pytest.fixture
def dashboard(tmp_path, docker):
    """A plugin checkout holding .env.work and dashboard.env, the dashboard
    running on the image old1, which a build replaces by new1."""
    plugin_tree(tmp_path / "plugin", ".env.work", "dashboard.env")
    docker.containers("orch-dashboard", "cid")
    docker.running("orch-dashboard", "cid")
    docker.images("orch-dashboard", "orch-dashboard-dashboard")
    docker.image("orch-dashboard-dashboard", "old1")
    docker.image("old1", "old1")
    docker.image_after("orch-dashboard-dashboard", "new1")
    return docker


@pytest.mark.parametrize("what, brought_up, gone", [
    ("build", [], []), ("up", [DASHBOARD_UP], ["old1"])])
def test_a_failed_dashboard_leaves_the_autopilots_as_they_were_and_fails_the_run(
        up, dashboard, what, brought_up, gone):
    dashboard.fail(what, "orch-dashboard")

    out, _, status, calls = up()

    lines = out.split("\n")[1:-1]
    assert [line.split("  orchestrator")[0].rstrip() for line in lines] == [
        ".env.work     (work)  created", "dashboard.env (orch-dashboard)  failed"]
    assert status == 1
    assert ups(calls) == ["compose --env-file .env.work -p work up -d"] + brought_up
    assert removed(calls) == gone


@pytest.mark.parametrize("options, build", [
    ((), "build"), (("--fresh",), "build --pull --no-cache"), (("--force",), "build")])
def test_a_running_dashboard_is_rebuilt_never_busy_and_its_old_image_removed(
        up, dashboard, options, build):
    dashboard.probe("orch-dashboard", "1590 implement")

    out, _, status, calls = up("dashboard", *options)

    assert ("(orch-dashboard)  rebuilt  orchestrator" in out, status) == (True, 0)
    assert "killed" not in out
    assert [argv for argv in argvs(calls) if step(argv) == "build"] == [
        "compose --env-file dashboard.env -p orch-dashboard -f - " + build]
    assert (ups(calls), execs(calls), removed(calls)) == ([DASHBOARD_UP], [], ["old1"])


# --- on Windows' own Python -------------------------------------------------------

def test_the_up_script_s_module_loads_where_python_has_no_fcntl():
    # None in sys.modules makes an import of the module fail, as on Windows.
    printed, _ = fresh_loaded("sys.modules['fcntl'] = None\n"
                              "from orch import autopilot_up\n"
                              "print(callable(autopilot_up.main))", watched=())

    assert printed == "True\n"


# --- the entry script, end to end -------------------------------------------------

SCRIPTS = Path(__file__).resolve().parents[2]

# A docker for the run, first on PATH: it logs each call's arguments, directory
# and ORCH_ENV_FILE, keeps the compose file a call has on stdin, names the
# engine e2e-engine, prints a line for an up on its stdout, and answers every
# other call with nothing.
FAKE_DOCKER = r'''#!/bin/sh
printf '%s|%s|%s\n' "$*" "$PWD" "${ORCH_ENV_FILE:-}" >>"$DOCKER_LOG"
case "$*" in *" -f - "*) cat >"$DOCKER_LOG.compose" ;; esac
case "$1" in
  info) echo e2e-engine ;;
  compose) case "$*" in *" up "*) echo "up output" ;; esac ;;
esac
exit 0
'''


def entry_checkout(tmp_path, *env_files):
    """A plugin checkout at tmp_path/plugin holding <env_files>, a copy of
    this tree's autopilot-up.py, scripts/orch_py as a link to this tree's, and
    an orch package beside the script that must not shadow orch_py's, all of
    it committed: the checkout and its short commit."""
    root = tmp_path / "plugin"
    plugin_tree(root, *env_files)
    (root / "scripts").mkdir()
    shutil.copy2(SCRIPTS / "autopilot-up.py", root / "scripts" / "autopilot-up.py")
    (root / "scripts" / "orch_py").symlink_to(SCRIPTS / "orch_py")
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
    log = (tmp_path / "docker.log").read_text().split("\n")
    assert "compose --env-file .env build|%s|.env" % (root / "docker") in log
    assert "compose --env-file .env up -d|%s|.env" % (root / "docker") in log


def test_the_entry_script_hands_the_dashboard_s_compose_file_to_docker_on_stdin(tmp_path):
    root, commit = entry_checkout(tmp_path, "dashboard.env")

    run = run_entry(tmp_path, root)

    assert (run.stdout.decode(), run.returncode) == (
        "engine: e2e-engine\n"
        "dashboard.env (orch-dashboard)  created  orchestrator %s @ %s\n" % (VERSION, commit), 0)
    log = (tmp_path / "docker.log").read_text().split("\n")
    assert "%s|%s|" % (DASHBOARD_UP, root / "docker") in log
    document = json.loads((tmp_path / "docker.log.compose").read_text())
    assert list(document["services"]) == ["dashboard"]
