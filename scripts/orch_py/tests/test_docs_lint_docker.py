"""The docs linter's Docker and autopilot rules, orch.docs_lint.docker, in
process on tmp_path roots: .dockerignore keeps .gitignore's Secrets out of the
image, every compose build arg is named in docker/.env.example, the autopilot
service's CPU and memory limits read ORCH_CPUS and ORCH_MEMORY, every autopilot
setting's variable is in the env example, and the clone directory is one path
everywhere (#1497, #1569, #1587, #3103, #3046). Each test asserts only what a
rule returns, or what a run of their registry checks prints and exits with."""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import answered, lint_section, write
from orch import autopilot, autopilot_container, docs_lint
from orch.docs_lint import docker
from orch.docs_lint.checks import Check
from orch.docs_lint.docker import (scan_autopilot_env, scan_build_args, scan_clone_dir,
                                   scan_dockerignore_secrets)

PLUGIN_ROOT = Path(__file__).resolve().parents[3]

# --- .dockerignore keeps the Secrets out (#1497) ------------------------------

GITIGNORE = ("build/", "", "# Secrets", ".env", "keys/", "!.env.example", "conf/secret.json",
             "/root.key", "", "outside.txt")
MAPPED = ("**/.env", "**/keys/", "!**/.env.example", "conf/secret.json", "root.key")


def test_an_empty_dockerignore_is_flagged_for_each_mapped_secrets_pattern_alone(tmp_path):
    write(tmp_path, ".gitignore", *GITIGNORE)
    write(tmp_path, ".dockerignore", raw="")

    assert scan_dockerignore_secrets(str(tmp_path)) == [
        ".dockerignore: does not list " + pattern for pattern in MAPPED]


@pytest.mark.parametrize("missing", MAPPED)
def test_a_dockerignore_listing_all_but_one_pattern_flags_only_it(tmp_path, missing):
    write(tmp_path, ".gitignore", *GITIGNORE)
    write(tmp_path, ".dockerignore", *(pattern for pattern in MAPPED if pattern != missing))

    assert scan_dockerignore_secrets(str(tmp_path)) == [".dockerignore: does not list " + missing]


def test_a_dockerignore_listing_every_mapped_pattern_is_spared(tmp_path):
    write(tmp_path, ".gitignore", *GITIGNORE)
    write(tmp_path, ".dockerignore", *MAPPED)

    assert scan_dockerignore_secrets(str(tmp_path)) == []


@pytest.mark.parametrize("gitignore", [("build/",), ("# Secrets", "", ".env")])
def test_a_gitignore_with_no_secrets_block_is_flagged(tmp_path, gitignore):
    write(tmp_path, ".gitignore", *gitignore)
    write(tmp_path, ".dockerignore", ".env")

    assert scan_dockerignore_secrets(str(tmp_path)) == [".gitignore: no # Secrets block"]


def test_a_root_with_no_gitignore_is_flagged_for_its_secrets_block(tmp_path):
    assert scan_dockerignore_secrets(str(tmp_path)) == [".gitignore: no # Secrets block"]


# --- build args are in the env example (#1569) --------------------------------

COMPOSE_ARGS = ("services:", "  a:", "    build:", "      args:", "        FOO: ${FOO:-}",
                "        BAR: ${BAR:-}", "    restart: no", "    environment:",
                "      OTHER: ${OTHER:-}")


def test_a_build_arg_missing_from_the_env_example_is_flagged_and_one_outside_args_is_not(
        tmp_path):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS)
    write(tmp_path, "docker/.env.example", "# FOO=")

    assert scan_build_args(str(tmp_path)) == ["docker/.env.example: does not name build arg BAR"]


def test_build_args_all_named_in_the_env_example_are_spared(tmp_path):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS)
    write(tmp_path, "docker/.env.example", "# FOO=", "BAR=1")

    assert scan_build_args(str(tmp_path)) == []


def test_build_args_missing_from_the_env_example_are_flagged_each_once_in_byte_order(tmp_path):
    write(tmp_path, "docker/compose.yaml", "x:", "  args:", "    b: ${b_x} ${B}", "    A: ${b_x}",
          "  other:")
    write(tmp_path, "docker/.env.example", "# nothing")

    assert scan_build_args(str(tmp_path)) == [
        "docker/.env.example: does not name build arg " + name for name in ("B", "b_x")]


@pytest.mark.parametrize("skipped", ["", "# grouped args"])
def test_a_build_arg_after_a_blank_or_column_0_comment_line_in_args_is_flagged(
        tmp_path, skipped):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS[:5], skipped, *COMPOSE_ARGS[5:])
    write(tmp_path, "docker/.env.example", "# FOO=")

    assert scan_build_args(str(tmp_path)) == ["docker/.env.example: does not name build arg BAR"]


def test_a_commented_out_build_arg_indented_under_args_is_spared(tmp_path):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS[:5], "        # BAR: ${BAR:-}",
          *COMPOSE_ARGS[6:])
    write(tmp_path, "docker/.env.example", "# FOO=")

    assert scan_build_args(str(tmp_path)) == []


@pytest.mark.parametrize("skipped", ["", "# grouped args"])
@pytest.mark.parametrize("sibling", ["      cache_from: ${CACHE}", "    image: ${CACHE}"])
def test_a_key_at_or_above_args_depth_after_a_skipped_line_still_ends_the_block(
        tmp_path, skipped, sibling):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS[:5], skipped, sibling)
    write(tmp_path, "docker/.env.example", "# FOO=")

    assert scan_build_args(str(tmp_path)) == []


@pytest.mark.parametrize("missing", ["docker/.env.example", "docker/compose.yaml"])
def test_a_missing_docker_file_is_the_only_line_flagged(tmp_path, missing):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS)
    write(tmp_path, "docker/.env.example", "# FOO=")
    (tmp_path / missing).unlink()

    assert scan_build_args(str(tmp_path)) == [missing + ": missing"]


def test_a_root_with_neither_docker_file_is_flagged_for_both(tmp_path):
    assert scan_build_args(str(tmp_path)) == [
        "docker/compose.yaml: missing", "docker/.env.example: missing"]


# --- the autopilot service's CPU and memory limits (#1587) -------------------

NO_CPUS = "docker/compose.yaml: autopilot has no cpus: ${ORCH_CPUS:-0} line"
NO_MEM = "docker/compose.yaml: autopilot has no mem_limit: ${ORCH_MEMORY:-0} line"
NO_SWAP = "docker/compose.yaml: autopilot has no memswap_limit: ${ORCH_MEMORY:-0} line"


CPU = "docker/compose.yaml limits CPU from ORCH_CPUS and .env.example documents it"
MEMORY = "docker/compose.yaml limits memory from ORCH_MEMORY and .env.example documents it"
AUTOPILOT_DOCS = "\nautopilot docs (#1497)\n"


def bare_limits(root):
    """A compose file and an env example under <root> naming no limit."""
    write(root, "docker/compose.yaml", "services:", "  a:", "    restart: no")
    write(root, "docker/.env.example", "# FOO=")


def limit_run(root, capsys, label):
    """(exit code, stdout, stderr) of a run of the registry's autopilot docs
    section on <root>, its check labelled <label> alone."""
    checks = [item for item in lint_section("autopilot docs (#1497)", of=docker)
              if not isinstance(item, Check) or item.label == label]
    return answered(capsys, docs_lint.main([], str(root), checks))


def test_the_cpu_check_fails_a_compose_file_and_env_example_without_orch_cpus(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    bare_limits(root)

    assert limit_run(root, capsys, CPU) == (
        1, AUTOPILOT_DOCS + "  FAIL " + CPU + "\n     " + NO_CPUS + "\n"
           "  FAIL " + CPU + "\n     docker/.env.example: does not mention ORCH_CPUS\n"
           "\n0 passed, 2 failed\n", "")


@pytest.mark.parametrize("line", ["cpus: ${ORCH_CPUS:-0}", "    cpus: ${ORCH_CPUS:-1}",
                                  "    cpus: ${ORCH_CPUS:-0} # capped"])
def test_the_cpu_check_fails_a_cpu_line_not_indented_or_not_defaulting_to_0(
        tmp_path, lint_env, capsys, line):
    root = tmp_path / "root"
    write(root, "docker/compose.yaml", "services:", "  a:", line)
    write(root, "docker/.env.example", "ORCH_CPUS=2")

    assert limit_run(root, capsys, CPU) == (
        1, AUTOPILOT_DOCS + "  FAIL " + CPU + "\n     " + NO_CPUS + "\n"
           "\n0 passed, 1 failed\n", "")


def test_the_memory_check_fails_a_compose_file_without_either_memory_key_for_both(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    bare_limits(root)

    assert limit_run(root, capsys, MEMORY) == (
        1, AUTOPILOT_DOCS + "  FAIL " + MEMORY + "\n     " + NO_MEM + "\n"
           "  FAIL " + MEMORY + "\n     " + NO_SWAP + "\n"
           "  FAIL " + MEMORY + "\n     docker/.env.example: does not mention ORCH_MEMORY\n"
           "\n0 passed, 3 failed\n", "")


def test_the_memory_check_fails_a_compose_file_with_mem_limit_but_no_memswap_limit(
        tmp_path, lint_env, capsys):
    root = tmp_path / "root"
    write(root, "docker/compose.yaml", "services:", "  a:", "    mem_limit: ${ORCH_MEMORY:-0}")
    write(root, "docker/.env.example", "ORCH_MEMORY=")

    assert limit_run(root, capsys, MEMORY) == (
        1, AUTOPILOT_DOCS + "  FAIL " + MEMORY + "\n     " + NO_SWAP + "\n"
           "\n0 passed, 1 failed\n", "")


def test_the_memory_check_fails_a_root_with_no_docker_files_for_every_limit_line(
        tmp_path, lint_env, capsys):
    assert limit_run(tmp_path / "root", capsys, MEMORY) == (
        1, AUTOPILOT_DOCS + "  FAIL " + MEMORY + "\n     " + NO_MEM + "\n"
           "  FAIL " + MEMORY + "\n     " + NO_SWAP + "\n"
           "  FAIL " + MEMORY + "\n     docker/.env.example: does not mention ORCH_MEMORY\n"
           "\n0 passed, 3 failed\n", "")


# --- every autopilot setting's variable is in the env example (#3103) --------

NO_NAMES = "scripts/orch_py/orch/autopilot.py: no AUTOPILOT_SETTING_NAMES read"


def test_an_env_example_naming_every_setting_is_spared(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "AUTOPILOT_SETTING_NAMES", ("permission-mode", "github-reserve"))
    write(tmp_path, "docker/.env.example", "# ORCH_PERMISSION_MODE=", "ORCH_GITHUB_RESERVE=3",
          "# ORCH_PARALLEL=")

    assert scan_autopilot_env(str(tmp_path)) == []


def test_an_env_example_naming_every_setting_but_not_orch_parallel_is_flagged(
        tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "AUTOPILOT_SETTING_NAMES", ("cap",))
    write(tmp_path, "docker/.env.example", "# ORCH_CAP=", "# ORCH_PARALLELISM=")

    assert scan_autopilot_env(str(tmp_path)) == ["docker/.env.example: does not name ORCH_PARALLEL"]


def test_the_repo_s_own_env_example_names_every_autopilot_variable():
    assert scan_autopilot_env(str(PLUGIN_ROOT)) == []


def test_an_env_example_missing_one_setting_is_flagged_naming_its_variable(
        tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "AUTOPILOT_SETTING_NAMES", ("auto-sync", "github-reserve"))
    write(tmp_path, "docker/.env.example", "## ORCH_AUTO_SYNC=1", "# ORCH_GITHUB_RESERVES=",
          "x ORCH_GITHUB_RESERVE=", "# ORCH_PARALLEL=")

    assert scan_autopilot_env(str(tmp_path)) == [
        "docker/.env.example: does not name ORCH_GITHUB_RESERVE"]


def test_the_real_settings_list_is_read_when_the_rule_runs(tmp_path):
    write(tmp_path, "docker/.env.example", raw="")

    assert "docker/.env.example: does not name ORCH_GITHUB_RESERVE" in scan_autopilot_env(
        str(tmp_path))


def test_an_autopilot_module_with_no_settings_list_is_flagged_naming_the_module(
        tmp_path, monkeypatch):
    monkeypatch.delattr(autopilot, "AUTOPILOT_SETTING_NAMES")
    write(tmp_path, "docker/.env.example", raw="")

    assert scan_autopilot_env(str(tmp_path)) == [NO_NAMES]


@pytest.mark.parametrize("names", [(), ("", "cap"), ("cap", 3)])
def test_an_unreadable_settings_list_is_flagged_naming_the_module(tmp_path, monkeypatch, names):
    monkeypatch.setattr(autopilot, "AUTOPILOT_SETTING_NAMES", names)
    write(tmp_path, "docker/.env.example", "ORCH_CAP=")

    assert scan_autopilot_env(str(tmp_path)) == [NO_NAMES]


# --- the clone directory is one path everywhere (#3046) ----------------------

PIN = ("    environment:", "      ORCH_CLONE_DIR: /home/r")
NO_PIN = "docker/compose.yaml: autopilot does not pin ORCH_CLONE_DIR in its environment"


def clone_dir_root(root, monkeypatch, environment=PIN, mount="/home/r", default="/home/r",
                   image="/home/r"):
    """<root>'s compose file giving the autopilot service <environment>'s
    lines and the repo volume at <mount>, and its Dockerfile making <image>;
    the entrypoint's default <default>."""
    write(root, "docker/compose.yaml", "services:", "  autopilot:", "    env_file: .env",
          *environment, "    volumes:", "      - repo:" + mount)
    write(root, "docker/Dockerfile", "RUN useradd x \\", " && mkdir -p %s \\" % image,
          " && chown -R orch:orch /home/orch")
    monkeypatch.setattr(autopilot_container, "CLONE_DIR_DEFAULT", default)


def test_a_clone_directory_that_is_one_path_everywhere_is_spared(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch)

    assert scan_clone_dir(str(tmp_path)) == []


@pytest.mark.parametrize("environment", [
    (), ("    build:", "      args:", "        ORCH_CLONE_DIR: /home/r"),
    ("    environment:", "      ORCH_CLONE_DIR:")])
def test_a_compose_file_with_no_pin_in_the_environment_is_flagged(
        tmp_path, monkeypatch, environment):
    clone_dir_root(tmp_path, monkeypatch, environment=environment)

    assert scan_clone_dir(str(tmp_path)) == [NO_PIN]


@pytest.mark.parametrize("skipped", ["", "# the clone"])
def test_a_blank_or_column_0_comment_line_in_the_environment_before_the_pin_is_spared(
        tmp_path, monkeypatch, skipped):
    clone_dir_root(tmp_path, monkeypatch, environment=(PIN[0], skipped, PIN[1]))

    assert scan_clone_dir(str(tmp_path)) == []


@pytest.mark.parametrize("comment", ["# the service's environment", "  # the service's environment"])
def test_a_comment_in_the_autopilot_service_before_its_pin_and_mount_is_spared(
        tmp_path, monkeypatch, comment):
    clone_dir_root(tmp_path, monkeypatch, environment=(comment, *PIN))

    assert scan_clone_dir(str(tmp_path)) == []


@pytest.mark.parametrize("comment", ["# the next service", "  # the next service"])
def test_a_comment_in_the_autopilot_service_then_a_pin_in_the_next_service_is_flagged(
        tmp_path, monkeypatch, comment):
    clone_dir_root(tmp_path, monkeypatch)
    write(tmp_path, "docker/compose.yaml", "services:", "  autopilot:", "    env_file: .env",
          comment, "  other:", *PIN, "    volumes:", "      - repo:/home/r")

    assert scan_clone_dir(str(tmp_path)) == [
        NO_PIN, "docker/compose.yaml: autopilot does not mount the repo volume"]


def test_a_pin_in_another_service_is_flagged(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch)
    write(tmp_path, "docker/compose.yaml", "services:", "  autopilot:", "    env_file: .env",
          "  other:", *PIN)

    assert scan_clone_dir(str(tmp_path)) == [
        NO_PIN, "docker/compose.yaml: autopilot does not mount the repo volume"]


def test_an_interpolated_pin_is_flagged(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch,
                   environment=("    environment:", "      ORCH_CLONE_DIR: ${D:-/home/r}"))

    assert scan_clone_dir(str(tmp_path)) == [
        "docker/compose.yaml: the ORCH_CLONE_DIR pin is not a literal path",
        "docker/compose.yaml: ORCH_CLONE_DIR (${D:-/home/r}) is not the repo volume's mount"
        " target (/home/r)",
        "scripts/orch_py/orch/autopilot_container.py: the ORCH_CLONE_DIR default,"
        " CLONE_DIR_DEFAULT (/home/r), is not the pinned ${D:-/home/r}",
        "docker/Dockerfile: the directory the image creates (/home/r) is not the pinned"
        " ${D:-/home/r}"]


def test_an_interpolated_mount_target_is_flagged(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch, mount="${D:-/home/r}")

    assert scan_clone_dir(str(tmp_path)) == [
        "docker/compose.yaml: the repo volume's mount target is not a literal path",
        "docker/compose.yaml: ORCH_CLONE_DIR (/home/r) is not the repo volume's mount target"
        " (${D)"]


def test_a_pin_that_is_not_the_mount_target_is_flagged(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch, mount="/home/other:rw")

    assert scan_clone_dir(str(tmp_path)) == [
        "docker/compose.yaml: ORCH_CLONE_DIR (/home/r) is not the repo volume's mount target"
        " (/home/other)"]


@pytest.mark.parametrize("default, shown", [("/home/other", "/home/other"), ("", "none"),
                                            (None, "none")])
def test_an_entrypoint_default_that_is_not_the_pin_is_flagged(
        tmp_path, monkeypatch, default, shown):
    clone_dir_root(tmp_path, monkeypatch, default=default)

    assert scan_clone_dir(str(tmp_path)) == [
        "scripts/orch_py/orch/autopilot_container.py: the ORCH_CLONE_DIR default,"
        " CLONE_DIR_DEFAULT (%s), is not the pinned /home/r" % shown]


def test_an_entrypoint_module_with_no_default_is_flagged(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch)
    monkeypatch.delattr(autopilot_container, "CLONE_DIR_DEFAULT")

    assert scan_clone_dir(str(tmp_path)) == [
        "scripts/orch_py/orch/autopilot_container.py: the ORCH_CLONE_DIR default,"
        " CLONE_DIR_DEFAULT (none), is not the pinned /home/r"]


def test_the_real_entrypoint_default_is_read_when_the_rule_runs(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch)
    monkeypatch.undo()

    assert scan_clone_dir(str(tmp_path)) == [
        "scripts/orch_py/orch/autopilot_container.py: the ORCH_CLONE_DIR default,"
        " CLONE_DIR_DEFAULT (/home/orch/repo), is not the pinned /home/r"]


@pytest.mark.parametrize("image, shown", [("/home/other", "/home/other"), ("", "none")])
def test_an_image_directory_that_is_not_the_pin_is_flagged(tmp_path, monkeypatch, image, shown):
    clone_dir_root(tmp_path, monkeypatch, image=image)

    assert scan_clone_dir(str(tmp_path)) == [
        "docker/Dockerfile: the directory the image creates (%s) is not the pinned /home/r" % shown]


def test_a_root_with_no_docker_files_is_flagged_for_its_pin_and_mount(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot_container, "CLONE_DIR_DEFAULT", "/home/r")

    assert scan_clone_dir(str(tmp_path)) == [
        NO_PIN, "docker/compose.yaml: autopilot does not mount the repo volume"]


# --- the registry's checks ----------------------------------------------------

def test_a_run_of_the_docker_checks_prints_each_ok_and_fail_under_their_header(
        tmp_path, lint_env, capsys, monkeypatch):
    monkeypatch.setattr(autopilot, "AUTOPILOT_SETTING_NAMES", ("cap",))
    root = tmp_path / "root"
    clone_dir_root(root, monkeypatch)
    write(root, "docker/compose.yaml", "services:", "  autopilot:", "    build:", "      args:",
          "        FOO: ${FOO:-}", "    cpus: ${ORCH_CPUS:-0}", "    mem_limit: ${ORCH_MEMORY:-0}",
          "    memswap_limit: ${ORCH_MEMORY:-0}", *PIN, "    volumes:", "      - repo:/home/r")
    write(root, "docker/.env.example", "# ORCH_CPUS=", "# ORCH_MEMORY=", "# ORCH_CAP=",
          "# ORCH_PARALLEL=")
    write(root, ".gitignore", "# Secrets", ".env")
    write(root, ".dockerignore", "**/.env")

    assert answered(capsys, docs_lint.main([], str(root), lint_section(
        "autopilot docs (#1497)", of=docker))) == (
        1, "\nautopilot docs (#1497)\n"
           "  ok   .dockerignore lists every pattern of .gitignore's Secrets block\n"
           "  FAIL every build arg docker/compose.yaml interpolates is named in"
           " docker/.env.example\n"
           "     docker/.env.example: does not name build arg FOO\n"
           "  ok   docker/compose.yaml limits CPU from ORCH_CPUS and .env.example documents it\n"
           "  ok   docker/compose.yaml limits memory from ORCH_MEMORY and .env.example"
           " documents it\n"
           "  ok   docker/.env.example names the variable of every autopilot setting and"
           " ORCH_PARALLEL\n"
           "  ok   the pinned clone directory, the volume's mount target, the entrypoint's default"
           " and the image's directory are one path\n"
           "\n5 passed, 1 failed\n", "")
