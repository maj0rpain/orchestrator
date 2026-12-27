"""The docs linter's Docker and autopilot rules, orch.docs_lint.docker, in
process on tmp_path roots: .dockerignore keeps .gitignore's Secrets out of the
image, every compose build arg is named in docker/.env.example, the autopilot
service's CPU and memory limits read ORCH_CPUS and ORCH_MEMORY, every autopilot
setting's variable is in the env example, and the clone directory is one path
everywhere (#1497, #1569, #1587, #3103, #3046). Each test asserts only what a
rule returns."""
from __future__ import annotations

import pytest

from conftest import lines, unreadable, write
from orch import autopilot, autopilot_container
from orch.docs_lint.docker import (compose_limit_breaks, scan_autopilot_env, scan_build_args,
                                   scan_clone_dir, scan_dockerignore_secrets)

# --- .dockerignore keeps the Secrets out (#1497) ------------------------------

GITIGNORE = ("build/", "", "# Secrets", ".env", "keys/", "!.env.example", "conf/secret.json",
             "/root.key", "", "outside.txt")
MAPPED = ("**/.env", "**/keys/", "!**/.env.example", "conf/secret.json", "root.key")


def test_an_empty_dockerignore_is_flagged_for_each_mapped_secrets_pattern_alone(tmp_path):
    write(tmp_path, ".gitignore", *GITIGNORE)
    write(tmp_path, ".dockerignore", raw="")

    assert scan_dockerignore_secrets(str(tmp_path)) == [
        ".dockerignore: does not list " + pattern for pattern in MAPPED]


def test_a_dockerignore_listing_every_mapped_pattern_is_spared(tmp_path):
    write(tmp_path, ".gitignore", *GITIGNORE)
    write(tmp_path, ".dockerignore", *MAPPED)

    assert scan_dockerignore_secrets(str(tmp_path)) == []


@pytest.mark.parametrize("gitignore", [("build/",), ("# Secrets", "", ".env")])
def test_a_gitignore_with_no_secrets_block_is_flagged(tmp_path, gitignore):
    write(tmp_path, ".gitignore", *gitignore)
    write(tmp_path, ".dockerignore", ".env")

    assert scan_dockerignore_secrets(str(tmp_path)) == [".gitignore: no # Secrets block"]


def test_an_empty_gitignore_is_flagged_for_its_secrets_block(tmp_path):
    write(tmp_path, ".gitignore", raw="")
    write(tmp_path, ".dockerignore", raw="")

    assert scan_dockerignore_secrets(str(tmp_path)) == [".gitignore: no # Secrets block"]


def test_a_root_with_neither_ignore_file_is_flagged_for_both(tmp_path):
    assert scan_dockerignore_secrets(str(tmp_path)) == [
        ".gitignore: missing", ".dockerignore: missing"]


@pytest.mark.parametrize("missing", [".gitignore", ".dockerignore"])
def test_a_missing_ignore_file_is_the_only_line_flagged(tmp_path, missing):
    write(tmp_path, ".gitignore", *GITIGNORE)
    write(tmp_path, ".dockerignore", raw="")
    (tmp_path / missing).unlink()

    assert scan_dockerignore_secrets(str(tmp_path)) == [missing + ": missing"]


@pytest.mark.parametrize("unread, what", [(".gitignore", "its # Secrets block"),
                                          (".dockerignore", "its secrets patterns")])
def test_an_unreadable_ignore_file_is_the_only_line_flagged(tmp_path, monkeypatch, unread, what):
    write(tmp_path, ".gitignore", *GITIGNORE)
    write(tmp_path, ".dockerignore", raw="")
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_dockerignore_secrets(str(tmp_path)) == [
        "%s: could not be read, so %s is unchecked" % (unread, what)]


# --- build args are in the env example (#1569) --------------------------------

COMPOSE_ARGS = ("services:", "  a:", "    build:", "      args:", "        FOO: ${FOO:-}",
                "        BAR: ${BAR:-}", "    restart: no", "    environment:",
                "      OTHER: ${OTHER:-}")


@pytest.mark.parametrize("skipped", [(), ("",), ("# grouped args",)])
def test_a_build_arg_missing_from_the_env_example_is_flagged_and_one_outside_args_is_not(
        tmp_path, skipped):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS[:5], *skipped, *COMPOSE_ARGS[5:])
    write(tmp_path, "docker/.env.example", "# FOO=")

    assert scan_build_args(str(tmp_path)) == ["docker/.env.example: does not name build arg BAR"]


def test_build_args_all_named_in_the_env_example_are_spared(tmp_path):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS)
    write(tmp_path, "docker/.env.example", "# FOO=", "BAR=1")

    assert scan_build_args(str(tmp_path)) == []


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


BUILD_ARG_FILES = ("docker/compose.yaml", "docker/.env.example")
COMPOSE_UNREAD = ("docker/compose.yaml: could not be read, so its build.args block"
                  " is unchecked")
EXAMPLE_UNREAD = ("docker/.env.example: could not be read, so its build arg names"
                  " is unchecked")


@pytest.mark.parametrize("unread, found", [
    (BUILD_ARG_FILES[:1], [COMPOSE_UNREAD]),
    (BUILD_ARG_FILES[1:], [EXAMPLE_UNREAD]),
    (BUILD_ARG_FILES, [COMPOSE_UNREAD, EXAMPLE_UNREAD]),
], ids=["the compose file", "the env example", "both"])
def test_each_unreadable_docker_file_draws_its_unread_line_in_place_of_the_build_args(
        tmp_path, monkeypatch, unread, found):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS)
    write(tmp_path, "docker/.env.example", "# FOO=")
    unreadable(monkeypatch, *(str(tmp_path / name) for name in unread))

    assert scan_build_args(str(tmp_path)) == found


@pytest.mark.parametrize("missing, unread", [BUILD_ARG_FILES, BUILD_ARG_FILES[::-1]])
def test_a_missing_docker_file_is_flagged_alone_when_the_other_cannot_be_read(
        tmp_path, monkeypatch, missing, unread):
    unreadable(monkeypatch, str(write(tmp_path, unread, "x")))

    assert scan_build_args(str(tmp_path)) == [missing + ": missing"]


@pytest.mark.parametrize("binary", BUILD_ARG_FILES)
def test_a_docker_file_holding_a_nul_byte_draws_the_build_arg_line_it_draws_without_it(
        tmp_path, binary):
    texts = {"docker/compose.yaml": lines(*COMPOSE_ARGS), "docker/.env.example": lines("# FOO=")}
    for name, text in texts.items():
        write(tmp_path, name, raw=text + ("\0\n" if name == binary else ""))

    assert scan_build_args(str(tmp_path)) == ["docker/.env.example: does not name build arg BAR"]


def test_an_empty_compose_file_has_no_build_arg_to_name(tmp_path):
    write(tmp_path, "docker/compose.yaml")
    write(tmp_path, "docker/.env.example", "# FOO=")

    assert scan_build_args(str(tmp_path)) == []


def test_an_empty_env_example_names_no_build_arg(tmp_path):
    write(tmp_path, "docker/compose.yaml", *COMPOSE_ARGS)
    write(tmp_path, "docker/.env.example")

    assert scan_build_args(str(tmp_path)) == [
        "docker/.env.example: does not name build arg BAR",
        "docker/.env.example: does not name build arg FOO"]


# --- the autopilot service's CPU and memory limits (#1587) -------------------

NO_CPUS = "docker/compose.yaml: autopilot has no cpus: ${ORCH_CPUS:-0} line"
NO_MEM = "docker/compose.yaml: autopilot has no mem_limit: ${ORCH_MEMORY:-0} line"
NO_SWAP = "docker/compose.yaml: autopilot has no memswap_limit: ${ORCH_MEMORY:-0} line"
NO_MENTION = "docker/.env.example: does not mention ORCH_MEMORY"


@pytest.mark.parametrize("line", ["cpus: ${ORCH_CPUS:-0}", "    cpus: ${ORCH_CPUS:-1}",
                                  "    cpus: ${ORCH_CPUS:-0} # capped"])
def test_compose_limit_breaks_flags_malformed_cpu_line_and_undocumented_var(tmp_path, line):
    write(tmp_path, "docker/compose.yaml", "services:", "  a:", line)
    write(tmp_path, "docker/.env.example", "# FOO=")

    assert compose_limit_breaks(str(tmp_path), "ORCH_CPUS", "cpus") == [
        NO_CPUS, "docker/.env.example: does not mention ORCH_CPUS"]


def test_compose_limit_breaks_flags_missing_memory_keys_and_spares_conforming_files(tmp_path):
    write(tmp_path, "docker/compose.yaml", "services:", "  a:", "    mem_limit: ${ORCH_MEMORY:-0}")
    write(tmp_path, "docker/.env.example", "ORCH_MEMORY=")
    assert compose_limit_breaks(str(tmp_path), "ORCH_MEMORY", "mem_limit", "memswap_limit") == [
        NO_SWAP]

    write(tmp_path, "docker/compose.yaml", "services:", "  a:", "    mem_limit: ${ORCH_MEMORY:-0}",
          "    memswap_limit: ${ORCH_MEMORY:-0}")
    assert compose_limit_breaks(str(tmp_path), "ORCH_MEMORY", "mem_limit", "memswap_limit") == []

    write(tmp_path, "docker/compose.yaml", raw="")
    write(tmp_path, "docker/.env.example", raw="")
    assert compose_limit_breaks(str(tmp_path), "ORCH_MEMORY", "mem_limit", "memswap_limit") == [
        NO_MEM, NO_SWAP, NO_MENTION]


@pytest.mark.parametrize("missing, found", [
    (("docker/compose.yaml",), ["docker/compose.yaml: missing", NO_MENTION]),
    (("docker/.env.example",), [NO_MEM, NO_SWAP, "docker/.env.example: missing"]),
    (("docker/compose.yaml", "docker/.env.example"),
     ["docker/compose.yaml: missing", "docker/.env.example: missing"]),
], ids=["the compose file", "the env example", "both"])
def test_a_missing_docker_file_draws_one_limit_line_and_the_other_is_still_judged(
        tmp_path, missing, found):
    for name in ("docker/compose.yaml", "docker/.env.example"):
        if name not in missing:
            write(tmp_path, name, raw="")

    assert compose_limit_breaks(str(tmp_path), "ORCH_MEMORY", "mem_limit",
                                "memswap_limit") == found


@pytest.mark.parametrize("unread, found", [
    ("docker/compose.yaml", ["docker/compose.yaml: could not be read, so its ORCH_MEMORY limits"
                             " is unchecked", NO_MENTION]),
    ("docker/.env.example", [NO_MEM, NO_SWAP, "docker/.env.example: could not be read, so its"
                                              " ORCH_MEMORY mention is unchecked"]),
], ids=["the compose file", "the env example"])
def test_an_unreadable_docker_file_draws_one_limit_line_and_the_other_is_still_judged(
        tmp_path, monkeypatch, unread, found):
    for name in ("docker/compose.yaml", "docker/.env.example"):
        write(tmp_path, name, raw="")
    unreadable(monkeypatch, str(tmp_path / unread))

    assert compose_limit_breaks(str(tmp_path), "ORCH_MEMORY", "mem_limit",
                                "memswap_limit") == found


# --- every autopilot setting's variable is in the env example (#3103) --------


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


def test_a_missing_env_example_draws_one_line_in_place_of_a_line_per_setting(tmp_path):
    assert scan_autopilot_env(str(tmp_path)) == ["docker/.env.example: missing"]


def test_an_unreadable_env_example_draws_one_line_in_place_of_a_line_per_setting(
        tmp_path, monkeypatch):
    unreadable(monkeypatch, str(write(tmp_path, "docker/.env.example", raw="")))

    assert scan_autopilot_env(str(tmp_path)) == [
        "docker/.env.example: could not be read, so its autopilot setting names is unchecked"]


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


def test_blank_and_comment_lines_before_the_pin_in_the_autopilot_service_are_spared(
        tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch,
                   environment=("  # the service's environment", PIN[0], "", "# the clone", PIN[1]))

    assert scan_clone_dir(str(tmp_path)) == []


def test_a_pin_in_another_service_is_flagged(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch)
    write(tmp_path, "docker/compose.yaml", "services:", "  autopilot:", "    env_file: .env",
          "  # the next service", "  other:", *PIN)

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


@pytest.mark.parametrize("image, shown", [("/home/other", "/home/other"), ("", "none")])
def test_an_image_directory_that_is_not_the_pin_is_flagged(tmp_path, monkeypatch, image, shown):
    clone_dir_root(tmp_path, monkeypatch, image=image)

    assert scan_clone_dir(str(tmp_path)) == [
        "docker/Dockerfile: the directory the image creates (%s) is not the pinned /home/r" % shown]


def test_empty_docker_files_are_flagged_for_the_pin_and_mount(tmp_path, monkeypatch):
    clone_dir_root(tmp_path, monkeypatch)
    write(tmp_path, "docker/compose.yaml", raw="")
    write(tmp_path, "docker/Dockerfile", raw="")

    assert scan_clone_dir(str(tmp_path)) == [
        NO_PIN, "docker/compose.yaml: autopilot does not mount the repo volume"]


def test_a_root_with_no_docker_files_is_flagged_for_the_compose_file_and_dockerfile(tmp_path):
    assert scan_clone_dir(str(tmp_path)) == [
        "docker/compose.yaml: missing", "docker/Dockerfile: missing"]


@pytest.mark.parametrize("missing", ["docker/compose.yaml", "docker/Dockerfile"])
def test_a_missing_clone_directory_file_is_the_only_line_flagged(tmp_path, monkeypatch, missing):
    clone_dir_root(tmp_path, monkeypatch, mount="/home/other", image="/home/other")
    (tmp_path / missing).unlink()

    assert scan_clone_dir(str(tmp_path)) == [missing + ": missing"]


@pytest.mark.parametrize("unread, what", [("docker/compose.yaml", "its autopilot service"),
                                          ("docker/Dockerfile", "its clone directory")])
def test_an_unreadable_clone_directory_file_is_the_only_line_flagged(
        tmp_path, monkeypatch, unread, what):
    clone_dir_root(tmp_path, monkeypatch, mount="/home/other", image="/home/other")
    unreadable(monkeypatch, str(tmp_path / unread))

    assert scan_clone_dir(str(tmp_path)) == [
        "%s: could not be read, so %s is unchecked" % (unread, what)]
