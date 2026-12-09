"""The agent noun run in-process on FakeGit and tmp_path: immutable HostSpec
table, canonical roles and name shapes, scoped config caching, all seven CLI
verbs (set, show, clear, get, definition, sync, roles), partial-mutation order
on errors, shared agent_sync_plan, and .junie/agents/ and .agents/agents/
copy-sync."""
from __future__ import annotations

import io
import os
import sys

import pytest

from conftest import died_of
from orch import agent, cli
from orch.git import FakeGit
from orch.root import checkout_root


class CountingGit(FakeGit):
    """FakeGit that records the scope of every config_regexp call."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.regexp_calls = []

    def config_regexp(self, scope, pattern):
        self.regexp_calls.append(scope)
        return super().config_regexp(scope, pattern)


def orch_agent(git, *argv, env=None, plugin_root=None):
    """`orch.sh agent <argv>` in-process, in the checkout of <git>: its exit
    code, a SystemExit's included."""
    try:
        return agent.run(
            list(argv),
            git.toplevel(),
            git=git,
            env={} if env is None else env,
            plugin_root=plugin_root,
        )
    except SystemExit as died:
        return died.code


# --- HostSpec table, roles, CLI routing, checkout guard -----------------------


def test_host_spec_table_is_immutable_and_models_claude_junie_and_antigravity():
    assert tuple(agent.HOST_SPECS.keys()) == ("claude", "junie", "antigravity")
    claude = agent.HOST_SPECS["claude"]
    junie = agent.HOST_SPECS["junie"]
    antigravity = agent.HOST_SPECS["antigravity"]
    assert (antigravity.key_prefix, antigravity.line_prefix, antigravity.clear_flag) == (
        "orchestrator.antigravity", "antigravity ", " --host antigravity"
    )
    assert (antigravity.flag_host, antigravity.syncs_copies) == (True, True)
    assert antigravity.kinds == ("model",)
    assert antigravity.rules["model"].allowed == ("flash_lite", "flash", "pro", "inherit")
    assert antigravity.display_name == "Antigravity"
    assert antigravity.copies.session_start_cli == "agy"
    assert junie.copies.session_start_cli is None

    assert (claude.key_prefix, claude.line_prefix, claude.clear_flag) == ("orchestrator", "", "")
    assert (claude.flag_host, claude.syncs_copies) == (False, False)
    assert (junie.key_prefix, junie.line_prefix, junie.clear_flag) == (
        "orchestrator.junie", "junie ", " --host junie"
    )
    assert (junie.flag_host, junie.syncs_copies) == (True, True)
    assert claude.rules["model"].allowed == ("sonnet", "opus", "haiku", "fable", "inherit")
    assert claude.rules["effort"].allowed == ("low", "medium", "high", "xhigh", "max", "inherit")
    assert junie.rules["effort"].allowed == ("low", "medium", "high", "inherit")
    assert junie.rules["model"].pattern == "[A-Za-z0-9._:/-]+"
    assert junie.rules["model"].note is not None

    with pytest.raises(TypeError):
        agent.HOST_SPECS["codex"] = junie  # type: ignore[index]
    with pytest.raises(AttributeError):
        junie.syncs_copies = False  # type: ignore[misc]
    with pytest.raises(TypeError):
        junie.rules["model"] = claude.rules["model"]  # type: ignore[index]


def test_roles_lists_canonical_roles_and_refuses_extra_arguments(root, capsys):
    git = FakeGit(toplevel=str(root))

    assert orch_agent(git, "roles") == 0
    assert capsys.readouterr() == (
        "implementer\nlens\nreviewer\nfixer\ncloser\nresolver\nauditor\n", ""
    )

    assert orch_agent(git, "roles", "extra") == 1
    assert capsys.readouterr() == ("", "orch: usage: orch.sh agent roles\n")


def test_cli_routes_agent_noun_and_refuses_unknown_or_missing_op(root, capsys, monkeypatch):
    monkeypatch.setattr(agent, "Git", lambda: FakeGit(toplevel=str(root)))

    assert cli.main(["agent", "roles"], git=FakeGit(toplevel=str(root))) == 0
    assert capsys.readouterr() == (
        "implementer\nlens\nreviewer\nfixer\ncloser\nresolver\nauditor\n", ""
    )

    assert died_of(capsys, lambda: cli.main(["agent"], git=FakeGit(toplevel=str(root)))) == (
        1, "", "orch: unknown agent op: <none> (want set|show|clear|get|definition|sync|roles)\n"
    )
    assert died_of(capsys, lambda: cli.main(
        ["agent", "bogus"], git=FakeGit(toplevel=str(root)))) == (
        1, "", "orch: unknown agent op: bogus (want set|show|clear|get|definition|sync|roles)\n"
    )


# --- agent get, agent show, and scoped config caching -------------------------


def test_get_resolves_local_global_and_inherit_per_key_for_both_hosts(root, capsys):
    git = FakeGit(
        toplevel=str(root),
        local_config=[
            ("orchestrator.model.fixer", "opus"),
            ("orchestrator.effort.closer", "xhigh"),
            ("orchestrator.model.resolver", "opus"),
            ("orchestrator.model.resolver", "sonnet"),
            ("orchestrator.junie.model.implementer", "custom:my/profile.1"),
            ("orchestrator.junie.effort.reviewer", "low"),
        ],
        global_config={
            "orchestrator.model.fixer": "sonnet",
            "orchestrator.effort.fixer": "max",
            "orchestrator.model.closer": "fable",
            "orchestrator.junie.model.reviewer": "gpt-5",
        },
    )

    assert orch_agent(git, "get", "implementer") == 0
    assert capsys.readouterr() == ("model inherit\neffort inherit\n", "")

    assert orch_agent(git, "get", "fixer") == 0
    assert capsys.readouterr() == ("model opus\neffort max\n", "")

    assert orch_agent(git, "get", "closer") == 0
    assert capsys.readouterr() == ("model fable\neffort xhigh\n", "")

    assert orch_agent(git, "get", "resolver") == 0
    assert capsys.readouterr() == ("model sonnet\neffort inherit\n", "")

    assert orch_agent(git, "get", "implementer", "--host", "junie") == 0
    assert capsys.readouterr() == ("model custom:my/profile.1\neffort inherit\n", "")

    assert orch_agent(git, "get", "reviewer", "--host", "junie") == 0
    assert capsys.readouterr() == ("model gpt-5\neffort low\n", "")

    assert orch_agent(git, "get", "lens", "--host", "junie") == 0
    assert capsys.readouterr() == ("model inherit\neffort inherit\n", "")


def test_get_refuses_disallowed_values_with_key_allowed_values_and_clear_remedy(root, capsys):
    git = FakeGit(
        toplevel=str(root),
        local_config=[
            ("orchestrator.effort.resolver", "gpt"),
            ("orchestrator.model.reviewer", "opus haiku"),
            ("orchestrator.effort.auditor", None),
            ("orchestrator.model.fixer", "opus\nsonnet"),
            ("orchestrator.junie.effort.fixer", "xhigh"),
        ],
        global_config={
            "orchestrator.model.lens": "gpt-5",
            "orchestrator.junie.model.closer": "bad model",
        },
    )

    assert orch_agent(git, "get", "resolver") == 1
    assert capsys.readouterr() == (
        "",
        "orch: orchestrator.effort.resolver is gpt - not an allowed effort"
        " (want low|medium|high|xhigh|max|inherit)"
        " - clear it: orch.sh agent clear resolver --effort\n",
    )

    assert orch_agent(git, "get", "lens") == 1
    assert capsys.readouterr() == (
        "",
        "orch: orchestrator.model.lens is gpt-5 - not an allowed model"
        " (want sonnet|opus|haiku|fable|inherit)"
        " - clear it: orch.sh agent clear lens --model --global\n",
    )

    assert orch_agent(git, "get", "reviewer") == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "orch: orchestrator.model.reviewer is opus haiku - not an allowed model" in err

    assert orch_agent(git, "get", "auditor") == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "orch: orchestrator.effort.auditor is  - not an allowed effort" in err

    assert orch_agent(git, "get", "fixer") == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "orch: orchestrator.model.fixer is opus\nsonnet - not an allowed model" in err

    assert orch_agent(git, "get", "fixer", "--host", "junie") == 1
    assert capsys.readouterr() == (
        "",
        "orch: orchestrator.junie.effort.fixer is xhigh - not an allowed effort"
        " (want low|medium|high|inherit)"
        " - clear it: orch.sh agent clear fixer --host junie --effort\n",
    )

    assert orch_agent(git, "get", "closer", "--host", "junie") == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "orch: orchestrator.junie.model.closer is bad model - not an allowed model" in err
    assert "[A-Za-z0-9._:/-]+" in err
    assert "aliases resolve unpredictably" in err
    assert "clear it: orch.sh agent clear closer --host junie --model --global\n" in err


def test_get_validates_flag_shape_host_and_role_in_order(root, capsys):
    git = FakeGit(toplevel=str(root))

    assert orch_agent(git, "get") == 1
    assert capsys.readouterr() == ("", "orch: usage: orch.sh agent get <role> [--host junie|antigravity]\n")

    assert orch_agent(git, "get", "lens", "--host", "junie", "--host", "junie") == 1
    assert capsys.readouterr() == ("", "orch: usage: orch.sh agent get <role> [--host junie|antigravity]\n")

    assert orch_agent(git, "get", "lens", "--global") == 1
    assert capsys.readouterr() == ("", "orch: usage: orch.sh agent get <role> [--host junie|antigravity]\n")

    assert orch_agent(git, "get", "lens", "--host") == 1
    assert capsys.readouterr() == ("", "orch: --host needs a value (want junie|antigravity)\n")

    assert orch_agent(git, "get", "bogus", "--host", "codex") == 1
    assert capsys.readouterr() == ("", "orch: host codex is not allowed (want junie|antigravity)\n")

    assert orch_agent(git, "get", "implementor") == 1
    assert capsys.readouterr() == (
        "",
        "orch: unknown role implementor"
        " (want implementer|lens|reviewer|fixer|closer|resolver|auditor)\n",
    )

    assert orch_agent(git, "get", "lens reviewer") == 1
    assert capsys.readouterr() == (
        "",
        "orch: unknown role lens reviewer"
        " (want implementer|lens|reviewer|fixer|closer|resolver|auditor)\n",
    )


# --- agent definition ---------------------------------------------------------


def definition_lines(plugin, name, model="inherit"):
    """What agent definition prints for <name> of the plugin at <plugin>,
    whose agent files tooled_plugin wrote, on the Antigravity tier <model>."""
    return (
        "name %s-defined\n"
        "description Does %s things.\n"
        "model %s\n"
        "system-prompt You are %s. Read %s/agents/%s.md and follow its body as"
        " your brief; ignore its frontmatter.\n"
        % (name, name, model, name, plugin, name)
    )


@pytest.mark.parametrize("name", ["orch-lens-fidelity", "orch-reviewer-spec", "orch-code-auditor"])
def test_definition_prints_the_defined_agents_four_lines(root, tmp_path, capsys, name):
    plugin = tooled_plugin(tmp_path)
    git = FakeGit(toplevel=str(root))

    assert orch_agent(git, "definition", name, plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == (definition_lines(plugin, name), "")


def test_definition_reads_the_installed_plugins_own_agent_file_in_a_checkout_never_synced(
    root, capsys
):
    # This test file sits at <plugin>/scripts/orch_py/tests/.
    plugin = os.path.realpath(
        os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..")
    )
    agent_file = os.path.join(plugin, "agents", "orch-lens-fidelity.md")
    with open(agent_file, encoding="utf-8") as f:
        description = next(
            line[len("description: "):] for line in f.read().splitlines()
            if line.startswith("description: ")
        )
    git = FakeGit(toplevel=str(root))

    assert orch_agent(git, "definition", "orch-lens-fidelity") == 0
    assert not (root / ".agents").exists()
    assert capsys.readouterr() == (
        "name orch-lens-fidelity-defined\n"
        "description %s\n"
        "model inherit\n"
        "system-prompt You are orch-lens-fidelity. Read %s and follow its body as"
        " your brief; ignore its frontmatter.\n" % (description, agent_file),
        "",
    )


def test_definition_names_the_agent_file_by_absolute_path_from_a_relative_plugin_root(
    root, tmp_path, capsys, monkeypatch
):
    plugin = tooled_plugin(tmp_path)
    monkeypatch.chdir(tmp_path)
    git = FakeGit(toplevel=str(root))

    assert orch_agent(git, "definition", "orch-lens-fidelity", plugin_root="plugin") == 0
    assert capsys.readouterr() == (definition_lines(plugin.resolve(), "orch-lens-fidelity"), "")


def test_definition_model_is_the_roles_antigravity_tier_local_then_global_else_inherit(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git = FakeGit(
        toplevel=str(root),
        local_config=[
            ("orchestrator.antigravity.model.lens", "flash"),
            ("orchestrator.model.reviewer", "opus"),
            ("orchestrator.junie.model.auditor", "gpt-5"),
        ],
        global_config={
            "orchestrator.antigravity.model.lens": "pro",
            "orchestrator.antigravity.model.reviewer": "flash_lite",
        },
    )

    for name, model in (
        ("orch-lens-fidelity", "flash"),
        ("orch-reviewer-spec", "flash_lite"),
        ("orch-code-auditor", "inherit"),
    ):
        assert orch_agent(git, "definition", name, plugin_root=str(plugin)) == 0
        assert capsys.readouterr() == (definition_lines(plugin, name, model), "")


def test_definition_refuses_a_stored_tier_that_is_not_allowed_as_agent_get_does(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git = FakeGit(
        toplevel=str(root),
        global_config={"orchestrator.antigravity.model.lens": "gemini-3"},
    )
    refusal = (
        "",
        "orch: orchestrator.antigravity.model.lens is gemini-3 - not an allowed model"
        " (want flash_lite|flash|pro|inherit)"
        " - clear it: orch.sh agent clear lens --host antigravity --model --global\n",
    )

    assert orch_agent(git, "definition", "orch-lens-fidelity", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == refusal


@pytest.mark.parametrize("argv, message", [
    ((), "orch: agent definition needs an agent name\n"),
    (("orch-lens-fidelity", "extra"), "orch: usage: orch.sh agent definition <agent>\n"),
    (("orch-lens-bogus",),
     "orch: unknown agent orch-lens-bogus (no agents/orch-lens-bogus.md in the plugin)\n"),
    (("orch-bogus",), "orch: unknown agent orch-bogus (no agents/orch-bogus.md in the plugin)\n"),
    (("../agents/orch-fixer",),
     "orch: unknown agent ../agents/orch-fixer (no agents/../agents/orch-fixer.md in the plugin)\n"),
    (("orch-autopilot-planner",),
     "orch: agent orch-autopilot-planner has no role - it runs on Claude Code only\n"),
])
def test_definition_refuses_no_name_an_unknown_agent_and_the_role_less_planner(
    root, tmp_path, capsys, argv, message
):
    plugin = tooled_plugin(tmp_path)
    git = FakeGit(toplevel=str(root))

    assert orch_agent(git, "definition", *argv, plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", message)


@pytest.mark.parametrize("head", [
    "---\nname: orch-fixer\n",
    "---\nname: orch-fixer\ndescription:\n",
    "---\nname: orch-fixer\ndescription:   \n",
    "---\nname: orch-fixer\ndescription: >\n  Fixes\n  things.\n",
    "---\nname: orch-fixer\ndescription: |\n  Fixes things.\n",
    "---\nname: orch-fixer\ndescription: Fixes\n  things.\n",
    "---\nname: orch-fixer\ndescription: Fixes things.\ndescription: Again.\n",
    "name: orch-fixer\ndescription: Fixes things.\n",
], ids=["missing", "empty", "blank", "folded", "literal", "continued", "repeated", "no-frontmatter"])
def test_definition_refuses_an_agent_with_no_one_line_description(root, tmp_path, capsys, head):
    plugin = tooled_plugin(tmp_path)
    (plugin / "agents" / "orch-fixer.md").write_text(
        "%stools: [Read]\n---\n\ndescription: not the frontmatter's.\n" % head,
        encoding="utf-8",
    )
    git = FakeGit(toplevel=str(root))

    assert orch_agent(git, "definition", "orch-fixer", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: agent orch-fixer has no one-line description\n")


def test_show_lists_all_roles_for_each_host_in_table_order_marking_invalid_values(root, capsys):
    git = FakeGit(
        toplevel=str(root),
        local_config=[
            ("orchestrator.model.implementer", "opus"),
            ("orchestrator.effort.implementer", "high"),
            ("orchestrator.model.reviewer", "haiku"),
            ("orchestrator.effort.reviewer", "low"),
            ("orchestrator.effort.closer", "xhigh"),
            ("orchestrator.effort.resolver", None),
            ("orchestrator.model.auditor", "opus\nsonnet"),
            ("orchestrator.junie.model.implementer", "custom:my/profile.1"),
            ("orchestrator.junie.model.lens", "gpt-5"),
            ("orchestrator.junie.effort.lens", "medium"),
            ("orchestrator.junie.effort.reviewer", "low"),
            ("orchestrator.junie.effort.fixer", "extreme"),
        ],
        global_config={
            "orchestrator.model.fixer": "sonnet",
            "orchestrator.model.closer": "fable",
            "orchestrator.junie.model.reviewer": "gpt-5",
            "orchestrator.junie.model.closer": "bad model",
        },
    )

    assert orch_agent(git, "show") == 0
    assert capsys.readouterr() == (
        "implementer model opus (local) effort high (local)\n"
        "lens model inherit (inherit) effort inherit (inherit)\n"
        "reviewer model haiku (local) effort low (local)\n"
        "fixer model sonnet (global) effort inherit (inherit)\n"
        "closer model fable (global) effort xhigh (local)\n"
        "resolver model inherit (inherit) effort  (local, invalid)\n"
        "auditor model opus\nsonnet (local, invalid) effort inherit (inherit)\n"
        "junie implementer model custom:my/profile.1 (local) effort inherit (inherit)\n"
        "junie lens model gpt-5 (local) effort medium (local)\n"
        "junie reviewer model gpt-5 (global) effort low (local)\n"
        "junie fixer model inherit (inherit) effort extreme (local, invalid)\n"
        "junie closer model bad model (global, invalid) effort inherit (inherit)\n"
        "junie resolver model inherit (inherit) effort inherit (inherit)\n"
        "junie auditor model inherit (inherit) effort inherit (inherit)\n"
        + "".join(
            "antigravity %s model inherit (inherit)\n" % role for role in agent.AGENT_ROLES
        ),
        "",
    )

    assert orch_agent(git, "show", "extra") == 1
    assert capsys.readouterr() == ("", "orch: usage: orch.sh agent show\n")


def test_show_prints_non_utf8_config_bytes_verbatim(root, monkeypatch):
    git = FakeGit(
        toplevel=str(root),
        local_config={"orchestrator.model.fixer": "bad\udcffval"},
    )
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", out)

    assert orch_agent(git, "show") == 0
    out.flush()
    assert b"fixer model bad\xffval (local, invalid) effort inherit (inherit)\n" in out.buffer.getvalue()


def test_get_refusal_prints_non_utf8_config_bytes_verbatim(root, monkeypatch):
    git = FakeGit(
        toplevel=str(root),
        local_config={"orchestrator.model.fixer": "bad\udcffval"},
    )
    err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="backslashreplace")
    monkeypatch.setattr(sys, "stderr", err)

    assert orch_agent(git, "get", "fixer") == 1
    err.flush()
    assert err.buffer.getvalue().startswith(
        b"orch: orchestrator.model.fixer is bad\xffval - not an allowed model"
    )


def test_config_cache_loads_each_scope_once_per_run(root, capsys):
    git = CountingGit(toplevel=str(root), local_config={"orchestrator.model.lens": "opus"})

    assert orch_agent(git, "show") == 0
    capsys.readouterr()
    assert git.regexp_calls == ["local", "global"]

    git.regexp_calls.clear()
    assert orch_agent(git, "get", "lens") == 0
    capsys.readouterr()
    assert git.regexp_calls == ["local", "global"]


# --- agent set and agent clear ------------------------------------------------


def test_set_writes_local_and_global_and_unsets_on_inherit(root, tmp_path, capsys):
    git = FakeGit(toplevel=str(root))
    empty_plugin = str(tmp_path / "no-agents")

    assert orch_agent(git, "set", "implementer", "--model", "opus", "--effort", "high") == 0
    assert capsys.readouterr() == ("", "")
    assert git.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.implementer": "opus",
        "orchestrator.effort.implementer": "high",
    }
    assert git.config_regexp("global", r"^orchestrator\.") == {}

    assert orch_agent(git, "set", "fixer", "--model", "sonnet", "--effort", "max", "--global") == 0
    assert git.config_regexp("global", r"^orchestrator\.") == {
        "orchestrator.model.fixer": "sonnet",
        "orchestrator.effort.fixer": "max",
    }
    assert orch_agent(git, "set", "fixer", "--model", "opus") == 0
    assert orch_agent(git, "set", "fixer", "--model", "inherit") == 0
    assert "orchestrator.model.fixer" not in git.config_regexp("local", r"^orchestrator\.")
    assert orch_agent(git, "get", "fixer") == 0
    assert capsys.readouterr() == ("model sonnet\neffort max\n", "")

    assert orch_agent(git, "set", "fixer", "--effort", "inherit", "--global") == 0
    assert git.config_regexp("global", r"^orchestrator\.") == {
        "orchestrator.model.fixer": "sonnet",
    }

    # --host junie works with --host either before or after --model/--effort.
    assert orch_agent(
        git, "set", "lens", "--model", "gpt-5", "--effort", "medium", "--host", "junie",
        plugin_root=empty_plugin,
    ) == 0
    assert orch_agent(
        git, "set", "implementer", "--host", "junie", "--model", "custom:my/profile.1",
        plugin_root=empty_plugin,
    ) == 0
    assert git.config_regexp("local", r"^orchestrator\.junie\.") == {
        "orchestrator.junie.model.lens": "gpt-5",
        "orchestrator.junie.effort.lens": "medium",
        "orchestrator.junie.model.implementer": "custom:my/profile.1",
    }
    assert "orchestrator.model.lens" not in git.config_regexp("local", r"^orchestrator\.")


def test_set_validates_flags_and_values_in_order_without_mutating_config(root, capsys):
    git = FakeGit(
        toplevel=str(root),
        local_config={"orchestrator.model.implementer": "opus"},
        global_config={"orchestrator.effort.fixer": "high"},
    )
    before = (
        git.config_regexp("local", r"."),
        git.config_regexp("global", r"."),
    )

    cases = [
        (["set"],
         "orch: unknown role <none> (want implementer|lens|reviewer|fixer|closer|resolver|auditor)\n"),
        (["set", "implementor", "--model", "opus"],
         "orch: unknown role implementor (want implementer|lens|reviewer|fixer|closer|resolver|auditor)\n"),
        (["set", "lens reviewer", "--model", "opus"],
         "orch: unknown role lens reviewer (want implementer|lens|reviewer|fixer|closer|resolver|auditor)\n"),
        (["set", "lens", "--model", "gpt"],
         "orch: model gpt is not allowed (want sonnet|opus|haiku|fable|inherit)\n"),
        (["set", "lens", "--effort", "huge"],
         "orch: effort huge is not allowed (want low|medium|high|xhigh|max|inherit)\n"),
        (["set", "lens", "--model", "opus haiku"],
         "orch: model opus haiku is not allowed (want sonnet|opus|haiku|fable|inherit)\n"),
        (["set", "lens", "--effort", "low\nmedium"],
         "orch: effort low\nmedium is not allowed (want low|medium|high|xhigh|max|inherit)\n"),
        (["set", "lens"],
         "orch: agent set needs --model or --effort (models: sonnet|opus|haiku|fable|inherit;"
         " efforts: low|medium|high|xhigh|max|inherit)\n"),
        (["set", "lens", "--model", "sonnet", "--effort", "bogus"],
         "orch: effort bogus is not allowed (want low|medium|high|xhigh|max|inherit)\n"),
        (["set", "lens", "--model"],
         "orch: --model needs a value (want sonnet|opus|haiku|fable|inherit)\n"),
        (["set", "lens", "--model", "opus", "--model"],
         "orch: --model needs a value (want sonnet|opus|haiku|fable|inherit)\n"),
        (["set", "lens", "--model", "opus", "--model", "haiku"],
         "orch: usage: orch.sh agent set <role> [--model <m>] [--effort <e>] [--global] [--host junie|antigravity]\n"),
        (["set", "implementer", "--model", "bogus", "--global", "--global"],
         "orch: model bogus is not allowed (want sonnet|opus|haiku|fable|inherit)\n"),
        (["set", "implementer", "--model", "opus", "--global", "--global"],
         "orch: usage: orch.sh agent set <role> [--model <m>] [--effort <e>] [--global] [--host junie|antigravity]\n"),
        (["set", "lens", "--effort", "high", "--effort", "low"],
         "orch: usage: orch.sh agent set <role> [--model <m>] [--effort <e>] [--global] [--host junie|antigravity]\n"),
        (["set", "implementer", "--effort", "bad", "--model"],
         "orch: effort bad is not allowed (want low|medium|high|xhigh|max|inherit)\n"),
        (["set", "implementer", "--effort", "bad", "--model", "bad"],
         "orch: effort bad is not allowed (want low|medium|high|xhigh|max|inherit)\n"),
        (["set", "lens", "--host", "codex", "--model", "opus"],
         "orch: host codex is not allowed (want junie|antigravity)\n"),
        (["set", "lens", "--host"],
         "orch: --host needs a value (want junie|antigravity)\n"),
        (["set", "lens", "--host", "junie", "--host", "junie", "--model", "gpt-5"],
         "orch: usage: orch.sh agent set <role> [--model <m>] [--effort <e>] [--global] [--host junie|antigravity]\n"),
        (["set", "lens", "--host", "junie", "--effort", "xhigh"],
         "orch: effort xhigh is not allowed (want low|medium|high|inherit)\n"),
        (["set", "lens", "--host", "junie", "--model", "GPT 5"],
         "orch: model GPT 5 is not allowed (want inherit or a name matching [A-Za-z0-9._:/-]+"
         " - use the names Junie's /model picker and --model flag take; aliases resolve unpredictably)\n"),
        (["set", "lens", "--host", "junie", "--model", "a;b"],
         "orch: model a;b is not allowed (want inherit or a name matching [A-Za-z0-9._:/-]+"
         " - use the names Junie's /model picker and --model flag take; aliases resolve unpredictably)\n"),
        (["set", "lens", "--host", "junie", "--model", "gpt\nx"],
         "orch: model gpt\nx is not allowed (want inherit or a name matching [A-Za-z0-9._:/-]+"
         " - use the names Junie's /model picker and --model flag take; aliases resolve unpredictably)\n"),
        (["set", "lens", "--unknown"],
         "orch: usage: orch.sh agent set <role> [--model <m>] [--effort <e>] [--global] [--host junie|antigravity]\n"),
    ]
    for argv, expected_err in cases:
        assert orch_agent(git, *argv) == 1
        assert capsys.readouterr() == ("", expected_err)
        assert (git.config_regexp("local", r"."), git.config_regexp("global", r".")) == before


def test_set_a_write_git_refuses_prints_only_its_own_line_not_git_s(root, capsys):
    # The fake's blocked write answers git's lock refusal; bash's agent set
    # silenced it, so only the orch: line reaches stderr.
    git = FakeGit(toplevel=str(root), config_write_fails=["local"])

    assert orch_agent(git, "set", "implementer", "--model", "opus") == 1
    assert capsys.readouterr() == (
        "", "orch: cannot set orchestrator.model.implementer at local scope\n")


def test_set_applies_model_then_effort_and_aborts_on_write_or_unset_error_without_rollback(
    root, capsys
):
    # Even when --effort is passed first on CLI, model writes first; if effort
    # fails, model stays written (no rollback).
    git = FakeGit(
        toplevel=str(root),
        config_write_fails=[("local", "orchestrator.effort.implementer")],
    )
    assert orch_agent(git, "set", "implementer", "--effort", "high", "--model", "opus") == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("orch: ")
    assert "orchestrator.effort.implementer" in err
    assert "local" in err
    assert git.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.implementer": "opus",
    }

    # If model write fails, effort is not written.
    git2 = FakeGit(
        toplevel=str(root),
        config_write_fails=[("global", "orchestrator.model.fixer")],
    )
    assert orch_agent(
        git2, "set", "fixer", "--effort", "low", "--model", "haiku", "--global"
    ) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("orch: ")
    assert "orchestrator.model.fixer" in err
    assert "global" in err
    assert git2.config_regexp("global", r"^orchestrator\.") == {}

    # If inherit unset fails on model, exact cannot clear message and effort is skipped.
    git3 = FakeGit(
        toplevel=str(root),
        local_config={"orchestrator.model.lens": "opus"},
        config_write_fails=[("local", "orchestrator.model.lens")],
    )
    assert orch_agent(git3, "set", "lens", "--effort", "high", "--model", "inherit") == 1
    assert capsys.readouterr() == (
        "", "orch: cannot clear orchestrator.model.lens at local scope\n"
    )
    assert git3.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.lens": "opus",
    }

    # If model write succeeds and effort inherit unset fails, model stays written.
    git4 = FakeGit(
        toplevel=str(root),
        local_config={"orchestrator.effort.lens": "high"},
        config_write_fails=[("local", "orchestrator.effort.lens")],
    )
    assert orch_agent(git4, "set", "lens", "--effort", "inherit", "--model", "sonnet") == 1
    assert capsys.readouterr() == (
        "", "orch: cannot clear orchestrator.effort.lens at local scope\n"
    )
    assert git4.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.lens": "sonnet",
        "orchestrator.effort.lens": "high",
    }


def test_clear_unsets_in_flag_order_or_canonical_order_and_aborts_on_error_without_rollback(
    root, tmp_path, capsys
):
    empty_plugin = str(tmp_path / "no-agents")
    git = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.model.implementer": "opus",
            "orchestrator.effort.implementer": "high",
            "orchestrator.model.closer": "fable",
            "orchestrator.effort.closer": "xhigh",
            "orchestrator.junie.model.lens": "gpt-5",
            "orchestrator.junie.effort.lens": "medium",
        },
        global_config={
            "orchestrator.model.closer": "sonnet",
            "orchestrator.junie.model.reviewer": "gpt-5",
        },
    )

    assert orch_agent(git, "clear", "implementer", "--effort") == 0
    assert capsys.readouterr() == ("", "")
    assert git.config_regexp("local", r"^orchestrator\..*\.implementer$") == {
        "orchestrator.model.implementer": "opus",
    }

    # Clear with no kind flags removes both local keys, leaving global alone.
    assert orch_agent(git, "clear", "closer") == 0
    assert git.config_regexp("local", r"^orchestrator\..*\.closer$") == {}
    assert git.config_regexp("global", r"^orchestrator\..*\.closer$") == {
        "orchestrator.model.closer": "sonnet",
    }

    # Clear on already-unset keys exits 0 silently.
    assert orch_agent(git, "clear", "closer") == 0
    assert capsys.readouterr() == ("", "")

    # Clear --global removes global keys.
    assert orch_agent(git, "clear", "closer", "--global") == 0
    assert git.config_regexp("global", r"^orchestrator\..*\.closer$") == {}

    # Clear --host junie removes only Junie keys.
    assert orch_agent(git, "clear", "lens", "--host", "junie", "--model", plugin_root=empty_plugin) == 0
    assert git.config_regexp("local", r"^orchestrator\.junie\..*\.lens$") == {
        "orchestrator.junie.effort.lens": "medium",
    }
    assert orch_agent(git, "clear", "reviewer", "--host", "junie", "--global", plugin_root=empty_plugin) == 0
    assert git.config_regexp("global", r"^orchestrator\.junie\.") == {}
    assert git.config_regexp("local", r"^orchestrator\.model\.implementer$") == {
        "orchestrator.model.implementer": "opus",
    }

    # Refusals leave config untouched.
    assert orch_agent(git, "clear", "implementor") == 1
    assert "want implementer|lens|reviewer|fixer|closer|resolver|auditor" in capsys.readouterr()[1]
    assert orch_agent(git, "clear", "implementer", "--host", "codex") == 1
    assert capsys.readouterr() == ("", "orch: host codex is not allowed (want junie|antigravity)\n")
    assert git.config_regexp("local", r"^orchestrator\.model\.implementer$") == {
        "orchestrator.model.implementer": "opus",
    }
    assert orch_agent(git, "clear", "lens", "--host") == 1
    assert capsys.readouterr() == ("", "orch: --host needs a value (want junie|antigravity)\n")
    assert orch_agent(git, "clear", "lens", "--host", "junie", "--host", "junie") == 1
    assert capsys.readouterr() == (
        "", "orch: usage: orch.sh agent clear <role> [--model] [--effort] [--global] [--host junie|antigravity]\n"
    )

    # Flag order with no rollback: --effort --model unsets effort first, then fails on model.
    git_flag = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.model.fixer": "opus",
            "orchestrator.effort.fixer": "high",
        },
        config_write_fails=[("local", "orchestrator.model.fixer")],
    )
    assert orch_agent(git_flag, "clear", "fixer", "--effort", "--model") == 1
    assert capsys.readouterr() == (
        "", "orch: cannot clear orchestrator.model.fixer at local scope\n"
    )
    assert git_flag.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.fixer": "opus",
    }

    # Default canonical order with no rollback: no kind flags unsets model first, then fails on effort.
    git_default = FakeGit(
        toplevel=str(root),
        global_config={
            "orchestrator.model.fixer": "opus",
            "orchestrator.effort.fixer": "high",
        },
        config_write_fails=[("global", "orchestrator.effort.fixer")],
    )
    assert orch_agent(git_default, "clear", "fixer", "--global") == 1
    assert capsys.readouterr() == (
        "", "orch: cannot clear orchestrator.effort.fixer at global scope\n"
    )
    assert git_default.config_regexp("global", r"^orchestrator\.") == {
        "orchestrator.effort.fixer": "high",
    }

    # When first key fails in default order, second key is NOT unset.
    git_first = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.model.fixer": "opus",
            "orchestrator.effort.fixer": "high",
        },
        config_write_fails=[("local", "orchestrator.model.fixer")],
    )
    assert orch_agent(git_first, "clear", "fixer") == 1
    assert capsys.readouterr() == (
        "", "orch: cannot clear orchestrator.model.fixer at local scope\n"
    )
    assert git_first.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.model.fixer": "opus",
        "orchestrator.effort.fixer": "high",
    }


def test_clear_accepts_a_repeated_kind_flag_and_refuses_a_repeated_global_an_unknown_flag_or_no_role(
    root, capsys
):
    git = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.model.lens": "opus",
            "orchestrator.effort.lens": "high",
        },
        global_config={
            "orchestrator.model.fixer": "sonnet",
            "orchestrator.effort.fixer": "low",
        },
    )

    assert orch_agent(git, "clear", "lens", "--model", "--model") == 0
    assert capsys.readouterr() == ("", "")
    assert git.config_regexp("local", r"^orchestrator\.") == {
        "orchestrator.effort.lens": "high",
    }

    before = (git.config_regexp("local", r"."), git.config_regexp("global", r"."))
    usage = (
        "orch: usage: orch.sh agent clear <role> [--model] [--effort] [--global]"
        " [--host junie|antigravity]\n"
    )
    assert orch_agent(git, "clear", "fixer", "--global", "--global") == 1
    assert capsys.readouterr() == ("", usage)
    assert orch_agent(git, "clear", "lens", "--bogus") == 1
    assert capsys.readouterr() == ("", usage)
    assert orch_agent(git, "clear") == 1
    assert capsys.readouterr() == (
        "",
        "orch: unknown role <none> (want implementer|lens|reviewer|fixer|closer|resolver|auditor)\n",
    )
    assert (git.config_regexp("local", r"."), git.config_regexp("global", r".")) == before


def test_config_cache_invalidates_on_write_and_unset(root):
    git = CountingGit(toplevel=str(root))
    cache = agent.ConfigCache(git)

    assert cache.lookup("model", "lens") == ("inherit", "inherit")
    assert git.regexp_calls == ["local", "global"]

    # Second lookup uses cache.
    assert cache.lookup("effort", "lens") == ("inherit", "inherit")
    assert git.regexp_calls == ["local", "global"]

    # Write drops cache; next lookup reloads once.
    cache.write("local", "orchestrator.model.lens", "opus")
    assert cache.lookup("model", "lens") == ("opus", "local")
    assert git.regexp_calls == ["local", "global", "local", "global"]

    # Unset drops cache; next lookup reloads once.
    cache.unset("local", "orchestrator.model.lens")
    assert cache.lookup("model", "lens") == ("inherit", "inherit")
    assert git.regexp_calls == ["local", "global", "local", "global", "local", "global"]


# --- name shapes, copy marker, agent_sync_plan, and agent sync ----------------


# A marked Junie copy of orch-closer, as agent sync wrote it for model gpt-5.
JUNIE_CLOSER_COPY = (
    "---\n# written by orch.sh agent sync\nmodel: gpt-5\nname: orch-closer\n---\n\n"
    "Body of orch-closer.\n"
)


def fake_plugin(tmp_path):
    """A minimal plugin tree under tmp_path/plugin with sample agents/orch-*.md."""
    plugin = tmp_path / "plugin"
    agents_dir = plugin / "agents"
    agents_dir.mkdir(parents=True)
    for name in (
        "orch-implementer",
        "orch-lens-consistency",
        "orch-lens-fidelity",
        "orch-reviewer-spec",
        "orch-reviewer-standards",
        "orch-fixer",
        "orch-closer",
        "orch-resolver",
        "orch-doc-auditor",
        "orch-code-auditor",
        "orch-test-auditor",
        "orch-autopilot-planner",
    ):
        (agents_dir / (name + ".md")).write_text(
            "---\nname: %s\n---\n\nBody of %s.\n" % (name, name),
            encoding="utf-8",
        )
    return plugin


def git_with_exclude(root, common_dir=None, **kwargs):
    """A FakeGit at <root> with git_common_dir seeded to <common_dir> (or root/.git)."""
    common = root / ".git" if common_dir is None else common_dir
    common.mkdir(parents=True, exist_ok=True)
    git = FakeGit(toplevel=str(root), **kwargs)
    git.seed("git_common_dir", answer=str(common))
    return git, common


def copy_names(directory):
    return sorted(p.name for p in directory.iterdir())


def excluded(common):
    path = common / "info" / "exclude"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def test_name_shapes_cover_exact_roles_and_resolve_agent_names():
    assert {role for role, _ in agent.AGENT_NAME_SHAPES} == set(agent.AGENT_ROLES)
    assert agent.agent_role_of("orch-implementer") == "implementer"
    assert agent.agent_role_of("orch-lens-consistency") == "lens"
    assert agent.agent_role_of("orch-reviewer-spec") == "reviewer"
    assert agent.agent_role_of("orch-fixer") == "fixer"
    assert agent.agent_role_of("orch-closer") == "closer"
    assert agent.agent_role_of("orch-resolver") == "resolver"
    assert agent.agent_role_of("orch-doc-auditor") == "auditor"
    assert agent.agent_role_of("orch-code-auditor") == "auditor"
    assert agent.agent_role_of("orch-test-auditor") == "auditor"
    assert agent.agent_role_of("orch-autopilot-planner") is None
    assert agent.agent_role_of("orch-nothing-covers-this") is None
    assert agent.agent_role_of("orch-lens-") is None
    assert agent.agent_role_of("orch-lens-x\n") is None


def test_agent_copy_marked_recognises_second_line_and_is_quiet_on_unreadable_or_dir(
    tmp_path, capsys
):
    marked = tmp_path / "marked.md"
    marked.write_text("---\n%s\nbody\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")
    noeol = tmp_path / "noeol.md"
    noeol.write_text("---\n%s" % agent.AGENT_COPY_MARKER, encoding="utf-8")
    late = tmp_path / "late.md"
    late.write_text("---\nname: x\n%s\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")
    missing = tmp_path / "none.md"
    directory = tmp_path / "dir.md"
    directory.mkdir()

    assert agent.agent_copy_marked(str(marked)) is True
    assert agent.agent_copy_marked(str(noeol)) is True
    assert agent.agent_copy_marked(str(late)) is False
    assert agent.agent_copy_marked(str(missing)) is False
    assert agent.agent_copy_marked(str(directory)) is False
    assert capsys.readouterr() == ("", "")

    if os.geteuid() != 0:
        unreadable = tmp_path / "unreadable.md"
        unreadable.write_text("---\n%s\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")
        unreadable.chmod(0)
        try:
            assert agent.agent_copy_marked(str(unreadable)) is False
            assert capsys.readouterr() == ("", "")
        finally:
            unreadable.chmod(0o644)


def test_sync_writes_updates_prunes_copies_and_updates_git_exclude(root, tmp_path, capsys):
    plugin = fake_plugin(tmp_path)
    git, common = git_with_exclude(root)
    copies_dir = root / ".junie" / "agents"

    # Sync with nothing set succeeds, writes no copies, creates no dir, touches no exclude.
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert not copies_dir.exists()
    assert not (common / "info" / "exclude").exists()

    # Sync rejects extra arguments.
    assert orch_agent(git, "sync", "extra", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: usage: orch.sh agent sync [--host junie|antigravity]\n")

    # Set Junie model & effort writes copy with marker, model, reasoningLevel, and exclude.
    assert orch_agent(
        git, "set", "implementer", "--host", "junie", "--model", "gpt-5", "--effort", "high",
        plugin_root=str(plugin),
    ) == 0
    assert copy_names(copies_dir) == ["orch-implementer.md"]
    assert (copies_dir / "orch-implementer.md").read_text(encoding="utf-8") == (
        "---\n"
        "# written by orch.sh agent sync\n"
        "model: gpt-5\n"
        "reasoningLevel: high\n"
        "name: orch-implementer\n"
        "---\n\n"
        "Body of orch-implementer.\n"
    )
    assert excluded(common).count(".junie/agents/orch-*.md") == 1

    # Second sync is idempotent: does not duplicate exclude and does not rewrite unchanged copy.
    os.utime(copies_dir / "orch-implementer.md", (978307200, 978307200))
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    assert int((copies_dir / "orch-implementer.md").stat().st_mtime) == 978307200
    assert excluded(common).count(".junie/agents/orch-*.md") == 1

    # Lens writes all lens copies; model-only omits reasoningLevel; Claude keys never produce copies.
    assert orch_agent(
        git, "set", "lens", "--host", "junie", "--model", "claude-opus-5-5",
        plugin_root=str(plugin),
    ) == 0
    assert orch_agent(git, "set", "reviewer", "--model", "opus", "--effort", "high",
                      plugin_root=str(plugin)) == 0
    assert copy_names(copies_dir) == [
        "orch-implementer.md",
        "orch-lens-consistency.md",
        "orch-lens-fidelity.md",
    ]
    assert "reasoningLevel:" not in (copies_dir / "orch-lens-fidelity.md").read_text(encoding="utf-8")

    # Tampered content and extra trailing newlines are detected as stale and rewritten.
    with open(copies_dir / "orch-implementer.md", "a", encoding="utf-8") as f:
        f.write("tampered\n")
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    assert "tampered" not in (copies_dir / "orch-implementer.md").read_text(encoding="utf-8")

    with open(copies_dir / "orch-implementer.md", "a", encoding="utf-8") as f:
        f.write("\n\n")
    context = agent.sync_context(agent.ConfigCache(git), str(root), str(plugin))
    plan = agent.agent_sync_plan(context, "junie")
    assert [(w.name, w.state) for w in plan.writes] == [("orch-implementer", "stale")]
    frontmatter = plan.writes[0].content.split("---\n")[1].splitlines()
    assert ("model: gpt-5" in frontmatter, "reasoningLevel: high" in frontmatter) == (True, True)
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0

    # Custom profile IDs with colons write whole and stay current on re-sync.
    assert orch_agent(
        git, "set", "implementer", "--host", "junie", "--model", "custom:my/profile.1",
        "--effort", "low", plugin_root=str(plugin),
    ) == 0
    impl_text = (copies_dir / "orch-implementer.md").read_text(encoding="utf-8")
    assert "model: custom:my/profile.1\nreasoningLevel: low\n" in impl_text
    os.utime(copies_dir / "orch-implementer.md", (978307200, 978307200))
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    assert int((copies_dir / "orch-implementer.md").stat().st_mtime) == 978307200

    # Invalid stored Junie model with valid effort writes effort-only copy (no model:).
    git.config_set("local", "orchestrator.junie.model.closer", "bad model")
    git.config_set("local", "orchestrator.junie.effort.closer", "low")
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    closer_text = (copies_dir / "orch-closer.md").read_text(encoding="utf-8")
    assert "model:" not in closer_text
    assert "reasoningLevel: low\n" in closer_text
    assert orch_agent(git, "clear", "closer", "--host", "junie", plugin_root=str(plugin)) == 0
    assert not (copies_dir / "orch-closer.md").exists()

    # Auditor setting writes all three auditor copies and clear prunes them all.
    assert orch_agent(
        git, "set", "auditor", "--host", "junie", "--model", "gpt-5", "--effort", "low",
        plugin_root=str(plugin),
    ) == 0
    for aud in ("orch-doc-auditor.md", "orch-code-auditor.md", "orch-test-auditor.md"):
        assert "reasoningLevel: low" in (copies_dir / aud).read_text(encoding="utf-8")
    assert orch_agent(git, "clear", "auditor", "--host", "junie", plugin_root=str(plugin)) == 0
    for aud in ("orch-doc-auditor.md", "orch-code-auditor.md", "orch-test-auditor.md"):
        assert not (copies_dir / aud).exists()

    # Pruning removes cleared roles and removed plugin agents, leaving non-orch and
    # wrongly-marked files alone.
    assert orch_agent(git, "clear", "lens", "--host", "junie", plugin_root=str(plugin)) == 0
    (copies_dir / "orch-gone.md").write_text(
        "---\n%s\nname: orch-gone\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8"
    )
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    assert copy_names(copies_dir) == ["orch-implementer.md"]

    (copies_dir / "notes.md").write_text("mine\n", encoding="utf-8")
    (copies_dir / "orch-gone.md").write_text(
        "---\nname: orch-gone\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8"
    )
    assert orch_agent(git, "clear", "implementer", "--host", "junie", plugin_root=str(plugin)) == 0
    assert copy_names(copies_dir) == ["notes.md", "orch-gone.md"]


def test_sync_with_no_plugin_root_handed_in_copies_the_installed_plugins_own_agents(
    root, capsys
):
    # This test file sits at <plugin>/scripts/orch_py/tests/.
    installed = os.path.join(
        os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "agents", "orch-closer.md"
    )
    with open(installed, encoding="utf-8") as f:
        agent_body = f.read()
    git, _ = git_with_exclude(root)

    assert orch_agent(git, "set", "closer", "--host", "junie", "--model", "gpt-5") == 0
    assert capsys.readouterr() == ("", "")
    copy = (root / ".junie" / "agents" / "orch-closer.md").read_text(encoding="utf-8")
    assert copy == (
        "---\n# written by orch.sh agent sync\nmodel: gpt-5\n" + agent_body[len("---\n"):]
    )


def test_set_junie_model_and_effort_inherit_removes_that_roles_marked_copy(
    root, tmp_path, capsys
):
    plugin = fake_plugin(tmp_path)
    git, _ = git_with_exclude(root)
    copies_dir = root / ".junie" / "agents"
    for role in ("fixer", "closer"):
        assert orch_agent(
            git, "set", role, "--host", "junie", "--model", "gpt-5", "--effort", "low",
            plugin_root=str(plugin),
        ) == 0
    assert copy_names(copies_dir) == ["orch-closer.md", "orch-fixer.md"]

    assert orch_agent(
        git, "set", "fixer", "--host", "junie", "--model", "inherit", "--effort", "inherit",
        plugin_root=str(plugin),
    ) == 0
    assert capsys.readouterr() == ("", "")
    assert copy_names(copies_dir) == ["orch-closer.md"]
    assert git.config_regexp("local", r"^orchestrator\.junie\..*\.fixer$") == {}


def test_sync_writes_exclude_to_common_git_dir_in_linked_worktree(tmp_path, capsys):
    plugin = fake_plugin(tmp_path)
    main_git = tmp_path / "main" / ".git"
    wt_root = tmp_path / "linked-wt"
    wt_root.mkdir()
    git, common = git_with_exclude(
        wt_root,
        common_dir=main_git,
        local_config={"orchestrator.junie.model.closer": "gpt-5"},
    )

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert excluded(common) == [
        ".junie/agents/orch-*.md"
    ]
    assert not (wt_root / ".git").exists()
    assert (wt_root / ".junie" / "agents" / "orch-closer.md").is_file()


def test_sync_host_junie_writes_junie_copies_from_global_only_settings(root, tmp_path, capsys):
    plugin = fake_plugin(tmp_path)
    git, common = git_with_exclude(
        root, global_config={"orchestrator.junie.model.closer": "gpt-5"}
    )

    assert orch_agent(git, "sync", "--host", "junie", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert (root / ".junie" / "agents" / "orch-closer.md").read_text(
        encoding="utf-8"
    ) == JUNIE_CLOSER_COPY
    assert excluded(common) == [
        ".junie/agents/orch-*.md"
    ]


@pytest.mark.parametrize("argv, message", [
    (("--host", "claude"), "orch: host claude syncs no agent copies (want junie|antigravity)\n"),
    (("--host", "bogus"), "orch: host bogus is not allowed (want junie|antigravity)\n"),
    (("--host",), "orch: --host needs a value (want junie|antigravity)\n"),
    (("--host", "junie", "--host", "junie"), "orch: usage: orch.sh agent sync [--host junie|antigravity]\n"),
    (("extra",), "orch: usage: orch.sh agent sync [--host junie|antigravity]\n"),
])
def test_sync_refuses_a_non_syncing_or_unknown_host_and_writes_nothing(
    root, tmp_path, capsys, argv, message
):
    plugin = fake_plugin(tmp_path)
    git, common = git_with_exclude(
        root, local_config={"orchestrator.junie.model.closer": "gpt-5"}
    )

    assert orch_agent(git, "sync", *argv, plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", message)
    assert not (root / ".junie").exists()
    assert not (common / "info" / "exclude").exists()


def test_sync_refuses_all_unmarked_conflicts_before_mutating_disk_or_exclude(
    root, tmp_path, capsys
):
    plugin = fake_plugin(tmp_path)
    git, common = git_with_exclude(
        root,
        local_config={
            "orchestrator.junie.model.implementer": "gpt-5",
            "orchestrator.junie.model.reviewer": "gpt-5",
            "orchestrator.junie.model.closer": "gpt-5",
        },
    )
    copies_dir = root / ".junie" / "agents"
    copies_dir.mkdir(parents=True)
    # One stale marked copy that would be deleted, two unmarked files in the way,
    # and a directory at a target path (treated quietly as unmarked).
    (copies_dir / "orch-fixer.md").write_text(
        "---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8"
    )
    (copies_dir / "orch-reviewer-spec.md").write_text("hand made\n", encoding="utf-8")
    (copies_dir / "orch-reviewer-standards.md").write_text("hand made too\n", encoding="utf-8")
    (copies_dir / "orch-closer.md").mkdir()

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err == (
        "orch: agent sync: orch-closer.md orch-reviewer-spec.md orch-reviewer-standards.md"
        " in %s carries no sync marker - not written by orch.sh agent sync, so left alone;"
        " rename or remove it, then rerun orch.sh agent sync --host junie\n" % copies_dir
    )
    # Nothing mutated: no exclude written, no implementer written, stale fixer kept,
    # unmarked files untouched.
    assert not (common / "info" / "exclude").exists()
    assert not (copies_dir / "orch-implementer.md").exists()
    assert (copies_dir / "orch-fixer.md").is_file()
    assert (copies_dir / "orch-reviewer-spec.md").read_text(encoding="utf-8") == "hand made\n"
    assert (copies_dir / "orch-closer.md").is_dir()

    # On set/clear --host junie with a conflict, config mutation still lands, then sync fails.
    assert orch_agent(
        git, "set", "resolver", "--host", "junie", "--model", "gpt-5", plugin_root=str(plugin)
    ) == 1
    _, err = capsys.readouterr()
    assert "orch-reviewer-spec.md" in err
    assert git.config_regexp("local", r"^orchestrator\.junie\.model\.resolver$") == {
        "orchestrator.junie.model.resolver": "gpt-5",
    }

    assert orch_agent(
        git, "clear", "resolver", "--host", "junie", plugin_root=str(plugin)
    ) == 1
    _, err = capsys.readouterr()
    assert "orch-reviewer-spec.md" in err
    assert git.config_regexp("local", r"^orchestrator\.junie\.model\.resolver$") == {}

    # An unreadable file at a planned target path is also treated quietly as unmarked.
    if os.geteuid() != 0:
        unreadable_root = tmp_path / "unreadable-repo"
        unreadable_root.mkdir()
        ugit, ucommon = git_with_exclude(
            unreadable_root, local_config={"orchestrator.junie.model.closer": "gpt-5"}
        )
        udir = unreadable_root / ".junie" / "agents"
        udir.mkdir(parents=True)
        ufile = udir / "orch-closer.md"
        ufile.write_text("---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")
        ufile.chmod(0)
        try:
            assert orch_agent(ugit, "sync", plugin_root=str(plugin)) == 1
            out, err = capsys.readouterr()
            assert out == ""
            assert err == (
                "orch: agent sync: orch-closer.md in %s carries no sync marker"
                " - not written by orch.sh agent sync, so left alone; rename or remove it,"
                " then rerun orch.sh agent sync --host junie\n" % udir
            )
            assert not (ucommon / "info" / "exclude").exists()
        finally:
            ufile.chmod(0o644)


UNREADABLE = [
    pytest.param("file", marks=pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")),
    "dir",
]


def unreadable_agent(plugin, name, how):
    """Makes <plugin>'s agents/<name>.md unreadable - a file with no read
    permission when <how> is "file", a directory in its place when "dir" -
    and returns its path."""
    path = plugin / "agents" / (name + ".md")
    if how == "file":
        path.chmod(0)
    else:
        path.unlink()
        path.mkdir()
    return path


@pytest.mark.parametrize("how", UNREADABLE)
def test_sync_set_and_clear_refuse_an_unreadable_plugin_agent_before_touching_copies_or_exclude(
    root, tmp_path, capsys, how
):
    plugin = fake_plugin(tmp_path)
    unreadable = unreadable_agent(plugin, "orch-implementer", how)
    git, common = git_with_exclude(
        root,
        local_config={
            "orchestrator.junie.model.implementer": "gpt-5",
            "orchestrator.junie.model.closer": "gpt-5",
        },
    )
    copies_dir = root / ".junie" / "agents"
    refusal = "orch: agent sync: cannot read %s\n" % unreadable

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", refusal)
    assert not copies_dir.exists()
    assert not (common / "info" / "exclude").exists()

    assert orch_agent(
        git, "set", "fixer", "--host", "junie", "--model", "gpt-5", plugin_root=str(plugin)
    ) == 1
    assert capsys.readouterr() == ("", refusal)
    assert git.config_regexp("local", r"^orchestrator\.junie\.model\.fixer$") == {
        "orchestrator.junie.model.fixer": "gpt-5",
    }
    assert not copies_dir.exists()

    assert orch_agent(git, "clear", "fixer", "--host", "junie", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", refusal)
    assert git.config_regexp("local", r"^orchestrator\.junie\.model\.fixer$") == {}
    assert not copies_dir.exists()
    assert not (common / "info" / "exclude").exists()


@pytest.mark.parametrize("how", UNREADABLE)
def test_sync_refuses_an_unreadable_plugin_agent_before_an_unmarked_file_in_the_way(
    root, tmp_path, capsys, how
):
    plugin = fake_plugin(tmp_path)
    unreadable = unreadable_agent(plugin, "orch-implementer", how)
    git, _ = git_with_exclude(
        root,
        local_config={
            "orchestrator.junie.model.implementer": "gpt-5",
            "orchestrator.junie.model.closer": "gpt-5",
        },
    )
    copies_dir = root / ".junie" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-closer.md").write_text("hand made\n", encoding="utf-8")

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: agent sync: cannot read %s\n" % unreadable)
    assert (copies_dir / "orch-closer.md").read_text(encoding="utf-8") == "hand made\n"


@pytest.mark.parametrize("how", UNREADABLE)
def test_sync_names_the_first_unreadable_plugin_agent_in_listing_order(
    root, tmp_path, capsys, how
):
    plugin = fake_plugin(tmp_path)
    unreadable_agent(plugin, "orch-fixer", how)
    first = unreadable_agent(plugin, "orch-closer", how)
    git, _ = git_with_exclude(
        root,
        local_config={
            "orchestrator.junie.model.fixer": "gpt-5",
            "orchestrator.junie.model.closer": "gpt-5",
        },
    )

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: agent sync: cannot read %s\n" % first)


@pytest.mark.parametrize("how", UNREADABLE)
def test_definition_refuses_an_agent_file_it_cannot_read(root, tmp_path, capsys, how):
    plugin = fake_plugin(tmp_path)
    path = unreadable_agent(plugin, "orch-fixer", how)
    git = FakeGit(toplevel=str(root))

    assert orch_agent(git, "definition", "orch-fixer", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: agent definition: cannot read %s\n" % path)


def test_set_and_clear_skip_trailing_sync_on_config_error(root, tmp_path, capsys):
    plugin = fake_plugin(tmp_path)
    # Even with a valid Junie key already present (which would normally trigger a copy write),
    # a failed config_set or config_unset aborts before trailing sync.
    git_set = FakeGit(
        toplevel=str(root),
        config_write_fails=[("local", "orchestrator.junie.effort.implementer")],
    )
    git_set.seed("git_common_dir", answer=str(root / ".git"))
    assert orch_agent(
        git_set, "set", "implementer", "--host", "junie", "--model", "gpt-5", "--effort", "high",
        plugin_root=str(plugin),
    ) == 1
    _, err = capsys.readouterr()
    assert "orchestrator.junie.effort.implementer" in err
    assert git_set.config_regexp("local", r"^orchestrator\.junie\.") == {
        "orchestrator.junie.model.implementer": "gpt-5",
    }
    assert not (root / ".junie" / "agents").exists()

    # Same for clear --host junie when config_unset fails on the second key.
    git_clear, _ = git_with_exclude(
        root,
        local_config={
            "orchestrator.junie.model.implementer": "gpt-5",
            "orchestrator.junie.effort.implementer": "high",
        },
        config_write_fails=[("local", "orchestrator.junie.effort.implementer")],
    )
    copies_dir = root / ".junie" / "agents"
    copies_dir.mkdir(parents=True)
    stale = copies_dir / "orch-gone.md"
    stale.write_text("---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")

    assert orch_agent(
        git_clear, "clear", "implementer", "--host", "junie", plugin_root=str(plugin)
    ) == 1
    assert capsys.readouterr() == (
        "", "orch: cannot clear orchestrator.junie.effort.implementer at local scope\n"
    )
    # model was cleared before effort failed, and trailing sync did NOT run to delete stale.
    assert git_clear.config_regexp("local", r"^orchestrator\.junie\.") == {
        "orchestrator.junie.effort.implementer": "high",
    }
    assert stale.is_file()


def test_sync_fails_fast_with_exact_messages_on_exclude_delete_create_and_write_errors(
    tmp_path, capsys
):
    plugin = fake_plugin(tmp_path)

    # 1. Exclude write failure: info/exclude is a directory -> exclude_line's own single orch: line.
    r1 = tmp_path / "r1"
    r1.mkdir()
    git1, c1 = git_with_exclude(r1, local_config={"orchestrator.junie.model.closer": "gpt-5"})
    (c1 / "info" / "exclude").mkdir(parents=True)
    assert orch_agent(git1, "sync", plugin_root=str(plugin)) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err == (
        "orch: cannot add .junie/agents/orch-*.md to the git exclude file %s/info/exclude\n" % c1
    )
    assert not (r1 / ".junie" / "agents").exists()

    # 2. Directory creation failure: .junie/agents is a regular file.
    r3 = tmp_path / "r3"
    r3.mkdir()
    git3, _ = git_with_exclude(r3, local_config={"orchestrator.junie.model.closer": "gpt-5"})
    (r3 / ".junie").mkdir()
    (r3 / ".junie" / "agents").write_text("blocker\n", encoding="utf-8")
    assert orch_agent(git3, "sync", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == (
        "", "orch: agent sync: cannot create %s\n" % (r3 / ".junie" / "agents")
    )

    if os.geteuid() != 0:
        # 3. Stale delete failure: read-only .junie/agents dir blocks unlink before any write.
        r2 = tmp_path / "r2"
        r2.mkdir()
        git2, _ = git_with_exclude(r2, local_config={"orchestrator.junie.model.closer": "gpt-5"})
        d2 = r2 / ".junie" / "agents"
        d2.mkdir(parents=True)
        stale = d2 / "orch-gone.md"
        stale.write_text("---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")
        d2.chmod(0o555)
        try:
            assert orch_agent(git2, "sync", plugin_root=str(plugin)) == 1
            assert capsys.readouterr() == ("", "orch: agent sync: cannot delete %s\n" % stale)
            assert not (d2 / "orch-closer.md").exists()
        finally:
            d2.chmod(0o755)

        # 4. Copy write failure: read-only .junie/agents dir blocks creating the first copy
        # and aborts before the second.
        r4 = tmp_path / "r4"
        r4.mkdir()
        git4, _ = git_with_exclude(
            r4, local_config={"orchestrator.junie.model.lens": "gpt-5"}
        )
        d4 = r4 / ".junie" / "agents"
        d4.mkdir(parents=True)
        target = d4 / "orch-lens-consistency.md"
        d4.chmod(0o555)
        try:
            assert orch_agent(git4, "sync", plugin_root=str(plugin)) == 1
            assert capsys.readouterr() == ("", "orch: agent sync: cannot write %s\n" % target)
            assert not (d4 / "orch-lens-fidelity.md").exists()
        finally:
            d4.chmod(0o755)


# --- Antigravity copies: .agents/agents/ -------------------------------------

# Every plugin agent of the real plugin, with the tools: list it declares.
ANTIGRAVITY_AGENTS = (
    ("orch-autopilot-planner", "Read, Edit, Write, Grep, Glob, Bash"),
    ("orch-closer", "Read, Edit, Write, Grep, Glob, Bash"),
    ("orch-code-auditor", "Read, Grep, Glob, Write"),
    ("orch-doc-auditor", "Read, Grep, Glob, Write"),
    ("orch-fixer", "Read, Edit, Write, Grep, Glob, Bash"),
    ("orch-implementer", "Read, Edit, Write, Grep, Glob, Bash"),
    ("orch-lens-consistency", "Read, Grep, Glob, Write"),
    ("orch-lens-fidelity", "Read, Grep, Glob, Write"),
    ("orch-lens-implementability", "Read, Grep, Glob, Write"),
    ("orch-lens-testability", "Read, Grep, Glob, Write"),
    ("orch-resolver", "Read, Edit, Write, Grep, Glob, Bash"),
    ("orch-reviewer-spec", "Read, Grep, Glob, Bash"),
    ("orch-reviewer-standards", "Read, Grep, Glob, Bash"),
    ("orch-test-auditor", "Read, Grep, Glob, Write"),
)

# The 13 role-mapped agents: every one but the Claude-only planner.
ROLE_MAPPED = tuple(name for name, _ in ANTIGRAVITY_AGENTS if name != "orch-autopilot-planner")

# The copy files agent sync leaves in .agents/agents/: one per role-mapped agent.
ALL_ANTIGRAVITY_COPIES = [name + ".md" for name in ROLE_MAPPED]

# What the Read, Edit, Write, Grep, Glob, Bash tools: list translates to.
FULL_TOOLS = "read_file, edit_file, write_file, grep_search, find_by_name, run_command"


def agent_text(name, tools_line):
    """A plugin agent file's text, with <tools_line> as its frontmatter's
    tools line (None for none)."""
    tools = "" if tools_line is None else tools_line + "\n"
    return "---\nname: %s\ndescription: Does %s things.\n%s---\n\nBody of %s.\n" % (
        name, name, tools, name
    )


def tooled_plugin(tmp_path):
    """A plugin tree under tmp_path/plugin with every real plugin agent, each
    declaring its real tools: flow list."""
    plugin = tmp_path / "plugin"
    agents_dir = plugin / "agents"
    agents_dir.mkdir(parents=True)
    for name, tools in ANTIGRAVITY_AGENTS:
        (agents_dir / (name + ".md")).write_text(
            agent_text(name, "tools: [%s]" % tools), encoding="utf-8"
        )
    return plugin


def antigravity_copy(name, tools, model=None):
    """The Antigravity copy agent sync writes for <name>: the marker,
    mainAgent: false and any model: line, then the agent with <tools>."""
    model_line = "" if model is None else "model: %s\n" % model
    return (
        "---\n# written by orch.sh agent sync\nmainAgent: false\n%s"
        "name: %s\ndescription: Does %s things.\ntools: [%s]\n---\n\nBody of %s.\n"
        % (model_line, name, name, tools, name)
    )


# The advice ending every report: agy reads its copies only at session start.
NEW_SESSION_ADVICE = (
    " - agy may read them only when a session starts, so this session may not"
    " see new copies and may run updated ones as they were; start a new agy"
    " session to run them as synced"
)


def sync_report(new=(), updated=(), deleted=()):
    """The stderr line agent sync prints once it changed Antigravity's
    copies: the agents <new>, <updated> and <deleted> listed by kind, an empty
    kind left out."""
    kinds = [
        label + " " + " ".join(name + ".md" for name in names)
        for label, names in (("new", new), ("updated", updated), ("deleted", deleted))
        if names
    ]
    return "orch: Antigravity agent copies changed in .agents/agents (%s)%s\n" % (
        "; ".join(kinds), NEW_SESSION_ADVICE
    )


def test_antigravity_sync_copies_every_role_mapped_agent_at_inherit_with_translated_tools(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(new=ROLE_MAPPED))
    assert copy_names(copies_dir) == ALL_ANTIGRAVITY_COPIES
    assert (copies_dir / "orch-implementer.md").read_text(encoding="utf-8") == antigravity_copy(
        "orch-implementer",
        FULL_TOOLS,
    )
    assert (copies_dir / "orch-lens-fidelity.md").read_text(encoding="utf-8") == antigravity_copy(
        "orch-lens-fidelity", "read_file, grep_search, find_by_name, write_file"
    )
    assert (copies_dir / "orch-reviewer-spec.md").read_text(encoding="utf-8") == antigravity_copy(
        "orch-reviewer-spec", "read_file, grep_search, find_by_name, run_command"
    )
    assert excluded(common) == [
        ".agents/agents/orch-*.md"
    ]
    assert not (root / ".junie").exists()


def test_antigravity_copy_carries_a_valid_effective_model_and_none_otherwise(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(
        root,
        local_config={
            "orchestrator.antigravity.model.implementer": "pro",
            "orchestrator.antigravity.model.closer": "inherit",
            "orchestrator.antigravity.model.fixer": "gemini-3.8-flash-low",
        },
        global_config={
            "orchestrator.antigravity.model.implementer": "flash",
            "orchestrator.antigravity.model.resolver": "flash_lite",
            "orchestrator.antigravity.model.closer": "pro",
        },
    )
    copies_dir = root / ".agents" / "agents"

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(new=ROLE_MAPPED))
    assert copy_names(copies_dir) == ALL_ANTIGRAVITY_COPIES
    expected = {
        "orch-implementer": antigravity_copy("orch-implementer", FULL_TOOLS, "pro"),
        "orch-resolver": antigravity_copy("orch-resolver", FULL_TOOLS, "flash_lite"),
        "orch-closer": antigravity_copy("orch-closer", FULL_TOOLS),
        "orch-fixer": antigravity_copy("orch-fixer", FULL_TOOLS),
    }
    for name, text in expected.items():
        assert (copies_dir / (name + ".md")).read_text(encoding="utf-8") == text

    # Clearing the setting rewrites the copy without model:, never deleting it.
    git.config_unset("local", "orchestrator.antigravity.model.implementer")
    git.config_unset("global", "orchestrator.antigravity.model.implementer")
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert (copies_dir / "orch-implementer.md").read_text(encoding="utf-8") == antigravity_copy(
        "orch-implementer", FULL_TOOLS
    )


@pytest.mark.parametrize("tools_line, reason", [
    (
        "tools: [Read, Task, Bash]",
        "names tool Task, which has no Antigravity CLI name",
    ),
    (
        "tools: Read, Grep",
        "has a tools: line that is not a flow list",
    ),
    (
        "tools:\n  - Read",
        "has a tools: line that is not a flow list",
    ),
    (None, "has no tools: line"),
])
def test_antigravity_sync_dies_naming_an_untranslatable_agent_before_any_write(
    root, tmp_path, capsys, tools_line, reason
):
    plugin = tooled_plugin(tmp_path)
    (plugin / "agents" / "orch-fixer.md").write_text(
        agent_text("orch-fixer", tools_line), encoding="utf-8"
    )
    git, common = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    gone = copies_dir / "orch-gone.md"
    gone.write_text("---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == (
        "",
        "orch: agent sync: orch-fixer %s (want tools: [<tool>, ...], each one of"
        " Read|Edit|Write|Grep|Glob|Bash)\n" % reason,
    )
    assert copy_names(copies_dir) == ["orch-gone.md"]
    assert not (common / "info" / "exclude").exists()


def test_antigravity_sync_skips_a_role_less_agent_whatever_its_tools(root, tmp_path, capsys):
    plugin = tooled_plugin(tmp_path)
    (plugin / "agents" / "orch-autopilot-planner.md").write_text(
        agent_text("orch-autopilot-planner", "tools: [Task]"), encoding="utf-8"
    )
    git, _ = git_with_exclude(root)

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(new=ROLE_MAPPED))
    assert copy_names(root / ".agents" / "agents") == ALL_ANTIGRAVITY_COPIES


def test_antigravity_sync_refuses_an_unmarked_copy_in_the_way_before_any_write(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-closer.md").write_text("hand made\n", encoding="utf-8")
    (copies_dir / "orch-fixer.md").write_text("hand made too\n", encoding="utf-8")

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == (
        "",
        "orch: agent sync: orch-closer.md orch-fixer.md in %s carries no sync marker"
        " - not written by orch.sh agent sync, so left alone; rename or remove it,"
        " then rerun orch.sh agent sync --host antigravity\n" % copies_dir,
    )
    assert copy_names(copies_dir) == ["orch-closer.md", "orch-fixer.md"]
    assert (copies_dir / "orch-closer.md").read_text(encoding="utf-8") == "hand made\n"
    assert not (common / "info" / "exclude").exists()


def test_antigravity_sync_deletes_a_marked_copy_only_once_its_agent_is_gone(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    (copies_dir / "notes.md").write_text("mine\n", encoding="utf-8")

    capsys.readouterr()

    (plugin / "agents" / "orch-lens-fidelity.md").unlink()
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(deleted=("orch-lens-fidelity",)))
    assert copy_names(copies_dir) == sorted(
        [name + ".md" for name in ROLE_MAPPED if name != "orch-lens-fidelity"] + ["notes.md"]
    )


def test_each_syncing_hosts_prune_leaves_the_other_hosts_marked_copies(root, tmp_path, capsys):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(
        root, local_config={"orchestrator.junie.model.closer": "gpt-5"}
    )
    junie_dir = root / ".junie" / "agents"
    antigravity_dir = root / ".agents" / "agents"
    assert orch_agent(git, "sync", "--host", "junie", plugin_root=str(plugin)) == 0
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    for directory in (junie_dir, antigravity_dir):
        (directory / "orch-gone.md").write_text(
            "---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8"
        )
    capsys.readouterr()

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(deleted=("orch-gone",)))
    assert copy_names(junie_dir) == ["orch-closer.md", "orch-gone.md"]
    assert copy_names(antigravity_dir) == ALL_ANTIGRAVITY_COPIES

    git.config_unset("local", "orchestrator.junie.model.closer")
    assert orch_agent(git, "sync", "--host", "junie", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert copy_names(junie_dir) == []
    assert copy_names(antigravity_dir) == ALL_ANTIGRAVITY_COPIES
    assert excluded(common) == [
        ".junie/agents/orch-*.md", ".agents/agents/orch-*.md"
    ]


def block_exclude(copies_dir, common):
    """info/exclude a directory: sync's first write, the exclude line, fails."""
    exclude = common / "info" / "exclude"
    exclude.mkdir(parents=True)
    message = "orch: cannot add .agents/agents/orch-*.md to the git exclude file %s\n" % exclude
    return message, exclude.rmdir


def block_create(copies_dir, common):
    """A file at .agents/agents: creating the copy directory fails."""
    copies_dir.parent.mkdir()
    copies_dir.write_text("blocker\n", encoding="utf-8")
    return "orch: agent sync: cannot create %s\n" % copies_dir, copies_dir.unlink


def block_delete(copies_dir, common):
    """A marked copy of no agent in a read-only copy directory: its delete fails."""
    copies_dir.mkdir(parents=True)
    gone = copies_dir / "orch-gone.md"
    gone.write_text("---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")
    copies_dir.chmod(0o555)
    return "orch: agent sync: cannot delete %s\n" % gone, lambda: copies_dir.chmod(0o755)


@pytest.mark.parametrize("block, lines_kept, copies_kept", [
    pytest.param(block_exclude, [], [], id="exclude"),
    pytest.param(block_create, [".agents/agents/orch-*.md"], [], id="create"),
    pytest.param(
        block_delete, [".agents/agents/orch-*.md"], ["orch-gone.md"], id="delete",
        marks=pytest.mark.skipif(os.geteuid() == 0, reason="root removes from any directory"),
    ),
])
def test_antigravity_sync_dies_naming_the_path_keeps_the_writes_made_and_a_rerun_converges(
    root, tmp_path, capsys, block, lines_kept, copies_kept
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    message, unblock = block(copies_dir, common)
    try:
        assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 1
        assert capsys.readouterr() == ("", message)
    finally:
        unblock()
    assert excluded(common) == lines_kept
    assert (copy_names(copies_dir) if copies_dir.exists() else []) == copies_kept

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == (
        "", sync_report(new=ROLE_MAPPED, deleted=[name[:-3] for name in copies_kept])
    )
    assert copy_names(copies_dir) == ALL_ANTIGRAVITY_COPIES
    assert excluded(common) == [".agents/agents/orch-*.md"]


def test_antigravity_write_failure_keeps_the_writes_made_and_a_rerun_converges(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    # A dangling link at the last copy's path: sync plans it missing, and its
    # write fails after every other copy is written.
    blocked = copies_dir / "orch-test-auditor.md"
    blocked.symlink_to(tmp_path / "nowhere" / "orch-test-auditor.md")

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: agent sync: cannot write %s\n" % blocked)
    written = [name + ".md" for name in ROLE_MAPPED if name != "orch-test-auditor"]
    assert [name for name in copy_names(copies_dir) if name != "orch-test-auditor.md"] == written

    blocked.unlink()
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(new=("orch-test-auditor",)))
    assert copy_names(copies_dir) == ALL_ANTIGRAVITY_COPIES
    assert (copies_dir / "orch-test-auditor.md").read_text(encoding="utf-8") == antigravity_copy(
        "orch-test-auditor", "read_file, grep_search, find_by_name, write_file"
    )


# --- agent sync's report of changed Antigravity copies -------------------------

def test_antigravity_sync_reports_new_updated_and_deleted_copies_in_one_line(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    capsys.readouterr()

    (copies_dir / "orch-implementer.md").unlink()
    (copies_dir / "orch-fixer.md").unlink()
    git.config_set("local", "orchestrator.antigravity.model.reviewer", "pro")
    (plugin / "agents" / "orch-lens-fidelity.md").unlink()
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == (
        "",
        "orch: Antigravity agent copies changed in .agents/agents (new"
        " orch-fixer.md orch-implementer.md; updated orch-reviewer-spec.md"
        " orch-reviewer-standards.md; deleted orch-lens-fidelity.md)"
        + NEW_SESSION_ADVICE + "\n",
    )


def test_an_antigravity_sync_that_changes_no_copy_prints_nothing(root, tmp_path, capsys):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root)
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    capsys.readouterr()

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")


def test_an_antigravity_sync_that_only_restores_the_exclude_line_prints_nothing(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    capsys.readouterr()
    (common / "info" / "exclude").unlink()

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert excluded(common) == [".agents/agents/orch-*.md"]


# --- bare agent sync: the detected host, and Antigravity's opt-in --------------

# Settings that would give each host copies, set together so a test sees
# which host bare sync planned.
BOTH_HOSTS_SET = {
    "orchestrator.junie.model.closer": "gpt-5",
    "orchestrator.antigravity.model.closer": "flash",
}

# The environments in which bare sync plans Junie, and Antigravity only once
# the checkout opted in: Claude Code, nothing detected, an unsupported host.
JUNIE_FIRST_ENVS = [
    pytest.param({"CLAUDECODE": "1"}, id="claude"),
    pytest.param({}, id="undetected"),
    pytest.param({"ORCHESTRATOR_HOST": "bogus"}, id="unsupported"),
]


def test_bare_sync_on_antigravity_syncs_antigravity_alone(root, tmp_path, capsys):
    env = {"ANTIGRAVITY_AGENT": "1"}
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root, local_config=dict(BOTH_HOSTS_SET))

    assert orch_agent(git, "sync", env=env, plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(new=ROLE_MAPPED))
    assert copy_names(root / ".agents" / "agents") == ALL_ANTIGRAVITY_COPIES
    assert (root / ".agents" / "agents" / "orch-closer.md").read_text(
        encoding="utf-8"
    ) == antigravity_copy("orch-closer", FULL_TOOLS, model="flash")
    assert not (root / ".junie").exists()
    assert excluded(common) == [".agents/agents/orch-*.md"]


def test_bare_sync_on_junie_syncs_junie_alone(root, tmp_path, capsys):
    env = {"JUNIE_EXTENSION_ROOT": "/opt/junie"}
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root, local_config=dict(BOTH_HOSTS_SET))
    marked = root / ".agents" / "agents" / "orch-gone.md"
    marked.parent.mkdir(parents=True)
    marked.write_text("---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8")

    assert orch_agent(git, "sync", env=env, plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert copy_names(root / ".junie" / "agents") == ["orch-closer.md"]
    assert copy_names(root / ".agents" / "agents") == ["orch-gone.md"]
    assert excluded(common) == [".junie/agents/orch-*.md"]


@pytest.mark.parametrize("env", JUNIE_FIRST_ENVS)
def test_bare_sync_off_a_syncing_host_writes_junie_copies_from_global_only_settings(
    root, tmp_path, capsys, env
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(
        root, global_config={"orchestrator.junie.model.closer": "gpt-5"}
    )

    assert orch_agent(git, "sync", env=env, plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert copy_names(root / ".junie" / "agents") == ["orch-closer.md"]
    assert not (root / ".agents").exists()
    assert excluded(common) == [".junie/agents/orch-*.md"]


@pytest.mark.parametrize("env", JUNIE_FIRST_ENVS)
def test_bare_sync_off_a_syncing_host_creates_nothing_in_a_clean_checkout(
    root, tmp_path, capsys, env
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)

    assert orch_agent(git, "sync", env=env, plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert not (root / ".junie").exists()
    assert not (root / ".agents").exists()
    assert excluded(common) == []


# Each key that does not opt a checkout into Antigravity, as (scope, key, key id).
NON_OPT_IN_KEYS = [
    ("global", "orchestrator.antigravity.model.closer", "global-model"),
    ("local", "orchestrator.antigravity.effort.closer", "effort"),
    ("local", "orchestrator.antigravity.model.bogus", "unknown-role"),
    ("local", "orchestrator.model.closer", "hostless-model"),
]


def non_opt_in_rows():
    """Pair NON_OPT_IN_KEYS with JUNIE_FIRST_ENVS in turn, cycling the shorter."""
    rows = []
    for i in range(max(len(NON_OPT_IN_KEYS), len(JUNIE_FIRST_ENVS))):
        env_param = JUNIE_FIRST_ENVS[i % len(JUNIE_FIRST_ENVS)]
        scope, key, key_id = NON_OPT_IN_KEYS[i % len(NON_OPT_IN_KEYS)]
        rows.append(pytest.param(env_param.values[0], scope, key, id="%s-%s" % (env_param.id, key_id)))
    return rows


# The rows pair the keys with JUNIE_FIRST_ENVS in turn, cycling the shorter
# list: every environment and every key appears at least once.
@pytest.mark.parametrize("env, scope, key", non_opt_in_rows())
def test_bare_sync_off_a_syncing_host_ignores_keys_that_do_not_opt_into_antigravity(
    root, tmp_path, capsys, env, scope, key
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(
        root, local_config={"orchestrator.junie.model.closer": "gpt-5"}
    )
    git.config_set(scope, key, "flash")

    assert orch_agent(git, "sync", env=env, plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert copy_names(root / ".junie" / "agents") == ["orch-closer.md"]
    assert not (root / ".agents").exists()
    assert excluded(common) == [".junie/agents/orch-*.md"]


def test_bare_sync_off_a_syncing_host_syncs_antigravity_after_a_local_model_key(
    root, tmp_path, capsys
):
    env = {"CLAUDECODE": "1"}
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root, local_config=dict(BOTH_HOSTS_SET))

    assert orch_agent(git, "sync", env=env, plugin_root=str(plugin)) == 0
    # One report, of Antigravity's copies alone: Junie's new copy goes unreported.
    assert capsys.readouterr() == ("", sync_report(new=ROLE_MAPPED))
    assert copy_names(root / ".junie" / "agents") == ["orch-closer.md"]
    assert copy_names(root / ".agents" / "agents") == ALL_ANTIGRAVITY_COPIES
    assert excluded(common) == [".junie/agents/orch-*.md", ".agents/agents/orch-*.md"]


def test_bare_sync_off_a_syncing_host_syncs_antigravity_after_a_marked_copy(
    root, tmp_path, capsys
):
    env = {"CLAUDECODE": "1"}
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-gone.md").write_text(
        "---\n%s\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8"
    )

    assert orch_agent(git, "sync", env=env, plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(new=ROLE_MAPPED, deleted=("orch-gone",)))
    assert copy_names(copies_dir) == ALL_ANTIGRAVITY_COPIES
    assert not (root / ".junie").exists()
    assert excluded(common) == [".agents/agents/orch-*.md"]


def test_bare_sync_off_a_syncing_host_ignores_an_unmarked_antigravity_file(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-closer.md").write_text("hand made\n", encoding="utf-8")

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert copy_names(copies_dir) == ["orch-closer.md"]
    assert excluded(common) == []


def test_dual_host_bare_sync_refuses_on_an_unmarked_antigravity_file_changing_neither_host(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root, local_config=dict(BOTH_HOSTS_SET))
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-fixer.md").write_text("hand made\n", encoding="utf-8")

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == (
        "",
        "orch: agent sync: orch-fixer.md in %s carries no sync marker"
        " - not written by orch.sh agent sync, so left alone; rename or remove it,"
        " then rerun orch.sh agent sync --host antigravity\n" % copies_dir,
    )
    assert not (root / ".junie").exists()
    assert copy_names(copies_dir) == ["orch-fixer.md"]
    assert excluded(common) == []


def test_dual_host_bare_sync_names_antigravity_on_an_untranslatable_agent_beside_an_unmarked_file(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    (plugin / "agents" / "orch-fixer.md").write_text(
        agent_text("orch-fixer", "tools: Read, Grep"), encoding="utf-8"
    )
    git, common = git_with_exclude(root, local_config=dict(BOTH_HOSTS_SET))
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-closer.md").write_text("hand made\n", encoding="utf-8")

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == (
        "",
        "orch: agent sync: orch-fixer has a tools: line that is not a flow list"
        " (want tools: [<tool>, ...], each one of Read|Edit|Write|Grep|Glob|Bash)"
        " - Antigravity's copies refused, so no host was synced\n",
    )
    assert not (root / ".junie").exists()
    assert copy_names(copies_dir) == ["orch-closer.md"]
    assert excluded(common) == []


@pytest.mark.parametrize("how", UNREADABLE)
def test_dual_host_bare_sync_refuses_on_an_unreadable_antigravity_agent_changing_neither_host(
    root, tmp_path, capsys, how
):
    plugin = tooled_plugin(tmp_path)
    # Junie sets only closer, so only Antigravity's plan reads the implementer.
    unreadable = unreadable_agent(plugin, "orch-implementer", how)
    git, common = git_with_exclude(root, local_config=dict(BOTH_HOSTS_SET))

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == (
        "",
        "orch: agent sync: cannot read %s - Antigravity's copies refused, so no host"
        " was synced\n" % unreadable,
    )
    assert not (root / ".junie").exists()
    assert not (root / ".agents").exists()
    assert excluded(common) == []


def test_dual_host_bare_sync_keeps_junies_copies_when_an_antigravity_write_fails(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root, local_config=dict(BOTH_HOSTS_SET))
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    blocked = copies_dir / "orch-test-auditor.md"
    blocked.symlink_to(tmp_path / "nowhere" / "orch-test-auditor.md")

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: agent sync: cannot write %s\n" % blocked)
    assert copy_names(root / ".junie" / "agents") == ["orch-closer.md"]
    assert excluded(common) == [".junie/agents/orch-*.md", ".agents/agents/orch-*.md"]


@pytest.mark.parametrize("argv", [
    ("set", "fixer", "--host", "junie", "--model", "gpt-5"),
    ("clear", "closer", "--host", "junie"),
])
def test_set_and_clear_on_junie_never_touch_antigravity_copies_or_exclude(
    root, tmp_path, capsys, argv
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root, local_config=dict(BOTH_HOSTS_SET))

    assert orch_agent(git, *argv, plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", "")
    assert not (root / ".agents").exists()
    assert ".agents/agents/orch-*.md" not in excluded(common)


# --- Antigravity settings: agent set, get, clear and show --host antigravity ---


@pytest.mark.parametrize("argv", [
    ("set", "lens", "--host", "antigravity", "--effort", "high"),
    ("set", "lens", "--model", "pro", "--effort", "low", "--host", "antigravity"),
    ("set", "lens", "--host", "antigravity", "--effort"),
    ("clear", "lens", "--host", "antigravity", "--effort"),
    ("clear", "lens", "--effort", "--global", "--host", "antigravity"),
])
def test_antigravity_set_and_clear_refuse_effort_without_touching_config_or_copies(
    root, tmp_path, capsys, argv
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(
        root,
        local_config={
            "orchestrator.antigravity.model.lens": "flash",
            "orchestrator.antigravity.effort.lens": "high",
        },
    )
    before = (git.config_regexp("local", r"."), git.config_regexp("global", r"."))

    assert orch_agent(git, *argv, plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: host antigravity has no effort setting\n")
    assert (git.config_regexp("local", r"."), git.config_regexp("global", r".")) == before
    assert not (root / ".agents").exists()
    assert not (common / "info" / "exclude").exists()



def test_antigravity_set_stores_a_tier_and_refreshes_copies_from_the_effective_setting(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)
    copy = root / ".agents" / "agents" / "orch-implementer.md"

    assert orch_agent(
        git, "set", "implementer", "--host", "antigravity", "--model", "pro",
        plugin_root=str(plugin),
    ) == 0
    assert capsys.readouterr() == ("", sync_report(new=ROLE_MAPPED))
    assert git.config_regexp("local", r".") == {"orchestrator.antigravity.model.implementer": "pro"}
    assert copy.read_text(encoding="utf-8") == antigravity_copy("orch-implementer", FULL_TOOLS, "pro")
    assert copy_names(root / ".agents" / "agents") == ALL_ANTIGRAVITY_COPIES
    assert excluded(common) == [
        ".agents/agents/orch-*.md"
    ]

    # A --global tier the local one overrides leaves the copy on the local tier.
    assert orch_agent(
        git, "set", "implementer", "--model", "flash_lite", "--global", "--host", "antigravity",
        plugin_root=str(plugin),
    ) == 0
    assert git.config_regexp("global", r".") == {
        "orchestrator.antigravity.model.implementer": "flash_lite"
    }
    assert capsys.readouterr() == ("", "")
    assert copy.read_text(encoding="utf-8") == antigravity_copy("orch-implementer", FULL_TOOLS, "pro")

    # --model inherit clears the local key, and the copy takes the global tier.
    assert orch_agent(
        git, "set", "implementer", "--host", "antigravity", "--model", "inherit",
        plugin_root=str(plugin),
    ) == 0
    assert git.config_regexp("local", r".") == {}
    assert capsys.readouterr() == ("", sync_report(updated=("orch-implementer",)))
    assert copy.read_text(encoding="utf-8") == antigravity_copy(
        "orch-implementer", FULL_TOOLS, "flash_lite"
    )

    # --global --model inherit clears the global key; the copy stays, with no model:.
    assert orch_agent(
        git, "set", "implementer", "--host", "antigravity", "--model", "inherit", "--global",
        plugin_root=str(plugin),
    ) == 0
    assert git.config_regexp("global", r".") == {}
    assert capsys.readouterr() == ("", sync_report(updated=("orch-implementer",)))
    assert copy.read_text(encoding="utf-8") == antigravity_copy("orch-implementer", FULL_TOOLS)

    assert orch_agent(
        git, "set", "lens", "--host", "antigravity", "--model", "flash", plugin_root=str(plugin),
    ) == 0
    for lens in ("orch-lens-consistency", "orch-lens-fidelity"):
        assert (root / ".agents" / "agents" / (lens + ".md")).read_text(encoding="utf-8") == (
            antigravity_copy(lens, "read_file, grep_search, find_by_name, write_file", "flash")
        )
    assert capsys.readouterr() == (
        "",
        sync_report(updated=(
            "orch-lens-consistency", "orch-lens-fidelity",
            "orch-lens-implementability", "orch-lens-testability",
        )),
    )


@pytest.mark.parametrize("argv, expected_err", [
    (("--model", "gemini-3.8-flash-low"),
     "orch: model gemini-3.8-flash-low is not allowed (want flash_lite|flash|pro|inherit)\n"),
    (("--model", "opus"), "orch: model opus is not allowed (want flash_lite|flash|pro|inherit)\n"),
    (("--model", "Flash"), "orch: model Flash is not allowed (want flash_lite|flash|pro|inherit)\n"),
    (("--model",), "orch: --model needs a value (want flash_lite|flash|pro|inherit)\n"),
    ((), "orch: agent set needs --model (models: flash_lite|flash|pro|inherit)\n"),
    (("--global",), "orch: agent set needs --model (models: flash_lite|flash|pro|inherit)\n"),
])
def test_antigravity_set_refuses_raw_model_ids_and_other_values_naming_only_model_tiers(
    root, tmp_path, capsys, argv, expected_err
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(
        root, local_config={"orchestrator.antigravity.model.lens": "flash"}
    )
    before = (git.config_regexp("local", r"."), git.config_regexp("global", r"."))

    assert orch_agent(
        git, "set", "lens", "--host", "antigravity", *argv, plugin_root=str(plugin)
    ) == 1
    assert capsys.readouterr() == ("", expected_err)
    assert (git.config_regexp("local", r"."), git.config_regexp("global", r".")) == before
    assert not (root / ".agents").exists()
    assert not (common / "info" / "exclude").exists()


def test_antigravity_get_prints_one_model_line_local_then_global_else_inherit(root, capsys):
    git = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.antigravity.model.implementer": "pro",
            "orchestrator.antigravity.effort.lens": "high",
        },
        global_config={
            "orchestrator.antigravity.model.implementer": "flash",
            "orchestrator.antigravity.model.fixer": "flash_lite",
        },
    )

    assert orch_agent(git, "get", "implementer", "--host", "antigravity") == 0
    assert capsys.readouterr() == ("model pro\n", "")
    assert orch_agent(git, "get", "fixer", "--host", "antigravity") == 0
    assert capsys.readouterr() == ("model flash_lite\n", "")
    assert orch_agent(git, "get", "lens", "--host", "antigravity") == 0
    assert capsys.readouterr() == ("model inherit\n", "")


@pytest.mark.parametrize("scope, flag", [("local", ""), ("global", " --global")])
def test_antigravity_get_refuses_a_stored_disallowed_model_with_its_clear_remedy(
    root, capsys, scope, flag
):
    config = {"orchestrator.antigravity.model.closer": "gemini-3.8-flash-low"}
    git = FakeGit(
        toplevel=str(root),
        local_config=config if scope == "local" else {},
        global_config=config if scope == "global" else {},
    )

    assert orch_agent(git, "get", "closer", "--host", "antigravity") == 1
    assert capsys.readouterr() == (
        "",
        "orch: orchestrator.antigravity.model.closer is gemini-3.8-flash-low - not an allowed"
        " model (want flash_lite|flash|pro|inherit) - clear it:"
        " orch.sh agent clear closer --host antigravity --model%s\n" % flag,
    )


@pytest.mark.parametrize("argv", [(), ("--model",)])
def test_antigravity_clear_unsets_only_model_and_rewrites_copies_without_model(
    root, tmp_path, capsys, argv
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(
        root,
        local_config={
            "orchestrator.antigravity.model.resolver": "pro",
            "orchestrator.antigravity.effort.resolver": "high",
        },
    )
    copy = root / ".agents" / "agents" / "orch-resolver.md"
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert copy.read_text(encoding="utf-8") == antigravity_copy("orch-resolver", FULL_TOOLS, "pro")
    capsys.readouterr()

    assert orch_agent(
        git, "clear", "resolver", "--host", "antigravity", *argv, plugin_root=str(plugin)
    ) == 0
    assert capsys.readouterr() == ("", sync_report(updated=("orch-resolver",)))
    assert git.config_regexp("local", r".") == {"orchestrator.antigravity.effort.resolver": "high"}
    assert copy.read_text(encoding="utf-8") == antigravity_copy("orch-resolver", FULL_TOOLS)
    assert copy_names(root / ".agents" / "agents") == ALL_ANTIGRAVITY_COPIES


def test_antigravity_clear_global_refreshes_copies_from_the_local_tier_left(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(
        root,
        local_config={"orchestrator.antigravity.model.fixer": "flash"},
        global_config={
            "orchestrator.antigravity.model.fixer": "pro",
            "orchestrator.antigravity.model.closer": "pro",
        },
    )
    copies_dir = root / ".agents" / "agents"

    assert orch_agent(
        git, "clear", "fixer", "--host", "antigravity", "--global", plugin_root=str(plugin)
    ) == 0
    assert capsys.readouterr() == ("", sync_report(new=ROLE_MAPPED))
    assert git.config_regexp("global", r".") == {"orchestrator.antigravity.model.closer": "pro"}
    assert (copies_dir / "orch-fixer.md").read_text(encoding="utf-8") == antigravity_copy(
        "orch-fixer", FULL_TOOLS, "flash"
    )
    assert (copies_dir / "orch-closer.md").read_text(encoding="utf-8") == antigravity_copy(
        "orch-closer", FULL_TOOLS, "pro"
    )


def test_show_prints_the_antigravity_block_with_no_effort_marking_a_disallowed_value(
    root, capsys
):
    git = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.antigravity.model.implementer": "pro",
            "orchestrator.antigravity.model.fixer": "gemini-3.8-flash-low",
            "orchestrator.antigravity.effort.lens": "high",
        },
        global_config={
            "orchestrator.antigravity.model.implementer": "flash",
            "orchestrator.antigravity.model.closer": "flash_lite",
            "orchestrator.antigravity.model.auditor": "opus",
        },
    )

    assert orch_agent(git, "show") == 0
    out, err = capsys.readouterr()
    assert err == ""
    lines = out.splitlines(keepends=True)
    assert lines[:14] == [
        "%s%s model inherit (inherit) effort inherit (inherit)\n" % (prefix, role)
        for prefix in ("", "junie ") for role in agent.AGENT_ROLES
    ]
    assert "".join(lines[14:]) == (
        "antigravity implementer model pro (local)\n"
        "antigravity lens model inherit (inherit)\n"
        "antigravity reviewer model inherit (inherit)\n"
        "antigravity fixer model gemini-3.8-flash-low (local, invalid)\n"
        "antigravity closer model flash_lite (global)\n"
        "antigravity resolver model inherit (inherit)\n"
        "antigravity auditor model opus (global, invalid)\n"
    )


def test_host_flag_isolates_antigravity_from_junie_and_claude_keys_and_copies(
    root, tmp_path, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, common = git_with_exclude(root)
    junie_dir = root / ".junie" / "agents"
    antigravity_dir = root / ".agents" / "agents"

    # Antigravity verbs write only Antigravity's key and copies.
    assert orch_agent(
        git, "set", "closer", "--host", "antigravity", "--model", "pro", plugin_root=str(plugin)
    ) == 0
    assert git.config_regexp("local", r".") == {"orchestrator.antigravity.model.closer": "pro"}
    assert not (root / ".junie").exists()

    # Junie and Claude Code verbs leave Antigravity's key and copies alone.
    assert orch_agent(
        git, "set", "closer", "--host", "junie", "--model", "gpt-5", plugin_root=str(plugin)
    ) == 0
    assert orch_agent(git, "set", "closer", "--model", "opus", plugin_root=str(plugin)) == 0
    antigravity_before = {p.name: p.read_text(encoding="utf-8") for p in antigravity_dir.iterdir()}
    assert copy_names(junie_dir) == ["orch-closer.md"]
    assert orch_agent(git, "clear", "closer", "--host", "junie", plugin_root=str(plugin)) == 0
    assert orch_agent(git, "clear", "closer", plugin_root=str(plugin)) == 0
    assert git.config_regexp("local", r".") == {"orchestrator.antigravity.model.closer": "pro"}
    assert copy_names(junie_dir) == []
    assert {
        p.name: p.read_text(encoding="utf-8") for p in antigravity_dir.iterdir()
    } == antigravity_before

    # Antigravity's clear leaves Junie's and Claude Code's keys and Junie's copy alone.
    for argv in (("--host", "junie", "--model", "gpt-5"), ("--model", "opus")):
        assert orch_agent(git, "set", "closer", *argv, plugin_root=str(plugin)) == 0
    junie_before = (junie_dir / "orch-closer.md").read_text(encoding="utf-8")
    capsys.readouterr()
    assert orch_agent(git, "clear", "closer", "--host", "antigravity", plugin_root=str(plugin)) == 0
    assert capsys.readouterr() == ("", sync_report(updated=("orch-closer",)))
    assert git.config_regexp("local", r".") == {
        "orchestrator.junie.model.closer": "gpt-5",
        "orchestrator.model.closer": "opus",
    }
    assert (junie_dir / "orch-closer.md").read_text(encoding="utf-8") == junie_before
    assert copy_names(junie_dir) == ["orch-closer.md"]


@pytest.mark.parametrize("scope_args, scope", [((), "local"), (("--global",), "global")])
def test_antigravity_set_and_clear_keep_the_config_change_when_the_trailing_sync_refuses(
    root, tmp_path, capsys, scope_args, scope
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-fixer.md").write_text("hand made\n", encoding="utf-8")
    refusal = (
        "orch: agent sync: orch-fixer.md in %s carries no sync marker - not written by"
        " orch.sh agent sync, so left alone; rename or remove it, then rerun orch.sh agent"
        " sync --host antigravity\n" % copies_dir
    )

    assert orch_agent(
        git, "set", "fixer", "--host", "antigravity", "--model", "pro", *scope_args,
        plugin_root=str(plugin),
    ) == 1
    assert capsys.readouterr() == ("", refusal)
    assert git.config_regexp(scope, r".") == {"orchestrator.antigravity.model.fixer": "pro"}
    assert copy_names(copies_dir) == ["orch-fixer.md"]

    assert orch_agent(
        git, "clear", "fixer", "--host", "antigravity", *scope_args, plugin_root=str(plugin)
    ) == 1
    assert capsys.readouterr() == ("", refusal)
    assert git.config_regexp(scope, r".") == {}
    assert (copies_dir / "orch-fixer.md").read_text(encoding="utf-8") == "hand made\n"


@pytest.mark.parametrize("scope_args, scope", [((), "local"), (("--global",), "global")])
def test_antigravity_set_and_clear_keep_the_config_change_when_a_trailing_sync_write_fails(
    root, tmp_path, capsys, scope_args, scope
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root)
    (root / ".agents").mkdir()
    blocker = root / ".agents" / "agents"
    blocker.write_text("blocker\n", encoding="utf-8")
    failure = "orch: agent sync: cannot create %s\n" % blocker

    assert orch_agent(
        git, "set", "reviewer", "--host", "antigravity", "--model", "flash", *scope_args,
        plugin_root=str(plugin),
    ) == 1
    assert capsys.readouterr() == ("", failure)
    assert git.config_regexp(scope, r".") == {"orchestrator.antigravity.model.reviewer": "flash"}

    assert orch_agent(
        git, "clear", "reviewer", "--host", "antigravity", *scope_args, plugin_root=str(plugin)
    ) == 1
    assert capsys.readouterr() == ("", failure)
    assert git.config_regexp(scope, r".") == {}


# --- a git config scope git cannot read -----------------------------------------


def unreadable_scope_git(root, scope, **config):
    """A FakeGit at <root>, its common dir seeded, whose <scope> config git
    cannot read; <config> goes to FakeGit."""
    git, _ = git_with_exclude(root, config_read_fails={scope}, **config)
    return git


@pytest.mark.parametrize("scope", ["local", "global"])
@pytest.mark.parametrize("argv", [
    ("get", "implementer"),
    ("get", "implementer", "--host", "junie"),
    ("show",),
    ("definition", "orch-lens-fidelity"),
])
def test_get_show_and_definition_refuse_a_config_scope_git_cannot_read(
    root, tmp_path, capsys, scope, argv
):
    plugin = tooled_plugin(tmp_path)
    git = unreadable_scope_git(root, scope)

    assert orch_agent(git, *argv, plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: cannot read %s git config\n" % scope)


@pytest.mark.parametrize("scope", ["local", "global"])
def test_junie_sync_refuses_an_unreadable_scope_and_leaves_its_marked_copy(
    root, tmp_path, capsys, scope
):
    plugin = fake_plugin(tmp_path)
    git = unreadable_scope_git(
        root, scope, **{scope + "_config": {"orchestrator.junie.model.closer": "gpt-5"}}
    )
    copies_dir = root / ".junie" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-closer.md").write_text(JUNIE_CLOSER_COPY, encoding="utf-8")

    assert orch_agent(git, "sync", "--host", "junie", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: cannot read %s git config\n" % scope)
    assert (copies_dir / "orch-closer.md").read_text(encoding="utf-8") == JUNIE_CLOSER_COPY


@pytest.mark.parametrize("scope", ["local", "global"])
def test_sync_refuses_an_unreadable_scope_before_deleting_when_the_plugin_has_no_role_agent(
    root, tmp_path, capsys, scope
):
    plugin = tmp_path / "plugin"
    (plugin / "agents").mkdir(parents=True)
    git = unreadable_scope_git(root, scope)
    copies_dir = root / ".junie" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-closer.md").write_text(JUNIE_CLOSER_COPY, encoding="utf-8")

    assert orch_agent(git, "sync", "--host", "junie", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: cannot read %s git config\n" % scope)
    assert (copies_dir / "orch-closer.md").read_text(encoding="utf-8") == JUNIE_CLOSER_COPY


@pytest.mark.parametrize("scope", ["local", "global"])
def test_antigravity_sync_refuses_an_unreadable_scope_and_keeps_its_copy_s_model_line(
    root, tmp_path, capsys, scope
):
    plugin = tooled_plugin(tmp_path)
    git = unreadable_scope_git(
        root, scope, **{scope + "_config": {"orchestrator.antigravity.model.implementer": "pro"}}
    )
    copies_dir = root / ".agents" / "agents"
    copies_dir.mkdir(parents=True)
    copy = antigravity_copy("orch-implementer", FULL_TOOLS, "pro")
    (copies_dir / "orch-implementer.md").write_text(copy, encoding="utf-8")

    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 1
    assert capsys.readouterr() == ("", "orch: cannot read %s git config\n" % scope)
    assert copy_names(copies_dir) == ["orch-implementer.md"]
    assert (copies_dir / "orch-implementer.md").read_text(encoding="utf-8") == copy


@pytest.mark.parametrize("written, unreadable", [("local", "global"), ("global", "local")])
def test_junie_set_and_clear_keep_their_write_then_refuse_an_unreadable_scope(
    root, tmp_path, capsys, written, unreadable
):
    plugin = fake_plugin(tmp_path)
    git = unreadable_scope_git(root, unreadable)
    scope_args = ("--global",) if written == "global" else ()
    copies_dir = root / ".junie" / "agents"
    copies_dir.mkdir(parents=True)
    (copies_dir / "orch-closer.md").write_text(JUNIE_CLOSER_COPY, encoding="utf-8")
    refusal = ("", "orch: cannot read %s git config\n" % unreadable)

    assert orch_agent(
        git, "set", "fixer", "--host", "junie", "--model", "gpt-5", *scope_args,
        plugin_root=str(plugin),
    ) == 1
    assert capsys.readouterr() == refusal
    assert git.config_regexp(written, r".") == {"orchestrator.junie.model.fixer": "gpt-5"}
    assert copy_names(copies_dir) == ["orch-closer.md"]

    assert orch_agent(
        git, "clear", "fixer", "--host", "junie", *scope_args, plugin_root=str(plugin)
    ) == 1
    assert capsys.readouterr() == refusal
    assert git.config_regexp(written, r".") == {}
    assert (copies_dir / "orch-closer.md").read_text(encoding="utf-8") == JUNIE_CLOSER_COPY


# --- in-process reads: autopilot; doctor's settings report --------------------


def test_autopilot_setting_check_passes_an_allowed_value_and_dies_on_another(capsys):
    assert agent.autopilot_setting_check("model", "opus", "orchestrator.autopilot.model") is None
    assert capsys.readouterr() == ("", "")
    assert died_of(capsys, lambda: agent.autopilot_setting_check(
        "effort", "extreme", "orchestrator.autopilot.effort")) == (
        1, "", "orch: orchestrator.autopilot.effort is extreme - not an allowed effort"
               " (want low|medium|high|xhigh|max|inherit)\n")


# Antigravity's settings lines, after Junie's, in a checkout with no
# Antigravity setting.
ANTIGRAVITY_OK = [
    ("ok", "agent antigravity %s: model inherit (inherit)" % role)
    for role in agent.AGENT_ROLES
]


@pytest.fixture
def home(tmp_path):
    """The doctor-records tests' home directory, tmp_path/home, created empty:
    where settings_records reads Junie's files."""
    path = tmp_path / "home"
    path.mkdir()
    return path


def settings_records(capsys, git, home, plugin_root, **env_extra):
    """agent.settings_report's records - doctor's agent settings check, as
    data - for the checkout <git> is in, Junie's files under <home> and any
    further variables of <env_extra> in its environment, asserting the read
    printed nothing."""
    env = {"HOME": str(home), **env_extra}
    records = agent.settings_report(git, checkout_root(git, env), env, str(plugin_root))
    assert capsys.readouterr() == ("", "")
    assert all(kind in ("ok", "warn", "fail", "remedy") for kind, _ in records)
    return records


def test_settings_report_lists_host_settings_with_per_scope_validation_and_multiline_values(
    root, tmp_path, home, capsys
):
    empty_plugin = tmp_path / "no-agents"
    git = FakeGit(
        toplevel=str(root),
        local_config=[
            ("orchestrator.effort.implementer", "high"),
            ("orchestrator.model.fixer", "gpt"),
            ("orchestrator.effort.closer", "low"),
            ("orchestrator.model.resolver", "opus\nsonnet"),
            ("orchestrator.effort.auditor", None),
            ("orchestrator.junie.effort.implementer", "high"),
            ("orchestrator.junie.model.fixer", "my model"),
            ("orchestrator.junie.effort.closer", "low"),
        ],
        global_config={
            "orchestrator.model.reviewer": "haiku",
            "orchestrator.effort.closer": "huge",
            "orchestrator.junie.model.reviewer": "gpt-5",
            "orchestrator.junie.effort.closer": "huge",
        },
    )

    records = settings_records(capsys, git, home, empty_plugin)

    assert ("ok", "agent implementer: model inherit (inherit), effort high (local)") in records
    assert ("ok", "agent reviewer: model haiku (global), effort inherit (inherit)") in records
    assert ("ok", "agent fixer: model gpt (local, invalid), effort inherit (inherit)") in records
    assert (
        "fail",
        "orchestrator.model.fixer is gpt (local) - not an allowed model"
        " (want sonnet|opus|haiku|fable|inherit)",
    ) in records
    assert ("remedy", "orch.sh agent clear fixer --model") in records

    # Hidden global invalid value still fails even when local overrides it cleanly.
    assert ("ok", "agent closer: model inherit (inherit), effort low (local)") in records
    assert (
        "fail",
        "orchestrator.effort.closer is huge (global) - not an allowed effort"
        " (want low|medium|high|xhigh|max|inherit)",
    ) in records
    assert ("remedy", "orch.sh agent clear closer --effort --global") in records

    # A multi-line git config value keeps its internal newlines.
    assert (
        "ok",
        "agent resolver: model opus\nsonnet (local, invalid), effort inherit (inherit)",
    ) in records
    assert (
        "fail",
        "orchestrator.model.resolver is opus\nsonnet (local) - not an allowed model"
        " (want sonnet|opus|haiku|fable|inherit)",
    ) in records
    assert ("remedy", "orch.sh agent clear resolver --model") in records

    # Valueless config key reports empty value cleanly.
    assert ("ok", "agent auditor: model inherit (inherit), effort  (local, invalid)") in records
    assert (
        "fail",
        "orchestrator.effort.auditor is  (local) - not an allowed effort"
        " (want low|medium|high|xhigh|max|inherit)",
    ) in records

    # Junie settings listing and per-scope validation with exact remedies.
    assert ("ok", "agent junie implementer: model inherit (inherit), effort high (local)") in records
    assert ("ok", "agent junie reviewer: model gpt-5 (global), effort inherit (inherit)") in records
    assert ("ok", "agent junie auditor: model inherit (inherit), effort inherit (inherit)") in records
    assert (
        "fail",
        "orchestrator.junie.model.fixer is my model (local) - not an allowed model"
        " (want inherit or a name matching [A-Za-z0-9._:/-]+"
        " - use the names Junie's /model picker and --model flag take;"
        " aliases resolve unpredictably)",
    ) in records
    assert ("remedy", "orch.sh agent clear fixer --host junie --model") in records
    assert (
        "fail",
        "orchestrator.junie.effort.closer is huge (global) - not an allowed effort"
        " (want low|medium|high|inherit)",
    ) in records
    assert ("remedy", "orch.sh agent clear closer --host junie --effort --global") in records


def write_junie_index(home, entries):
    """Writes <entries> (dicts or raw strings) to <home>/.junie/sessions/index.jsonl."""
    import json

    sessions = home / ".junie" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    lines = [
        entry if isinstance(entry, str) else json.dumps(entry)
        for entry in entries
    ]
    (sessions / "index.jsonl").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def write_junie_log(home, filename, text, mtime=None):
    """Writes <text> to <home>/.junie/logs/<filename> with optional mtime."""
    logs = home / ".junie" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / filename
    path.write_text(text, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def test_settings_report_junie_session_reports_dated_matches_mismatches_and_cannot_tell_without_jq(
    root, tmp_path, home, capsys, monkeypatch
):
    # Empty PATH proves stdlib json / pure Python parsing with zero jq or external tools.
    monkeypatch.setenv("PATH", "")
    empty_plugin = tmp_path / "no-agents"

    write_junie_index(home, [
        {"sessionId": "new", "projectDir": str(root), "createdAt": "1", "updatedAt": "20"},
        {"sessionId": "old", "projectDir": str(root), "createdAt": "1", "updatedAt": "10"},
    ])
    write_junie_log(
        home, "log-a.log",
        "session old\n"
        "x INFO Executing agent custom_agent_orch-reviewer-spec_1 with parameters"
        " AgentParams(model=gpt-4, effort=null, reasoningEffort=low)\n",
        mtime=100,
    )
    write_junie_log(
        home, "log-b-old.log",
        "session new\n"
        "x INFO Executing agent custom_agent_orch-reviewer-spec_1 with parameters"
        " AgentParams(model=old-log-model, effort=null, reasoningEffort=low)\n",
        mtime=100,
    )
    write_junie_log(
        home, "log-b.log",
        "session new\n"
        "x INFO Executing agent custom_agent_orch-reviewer-spec_1 with parameters"
        " AgentParams(model=gpt-5-2025-08-07, xmodel=ignored, effort=null, reasoningEffort=high)\n"
        "x INFO Executing agent custom_agent_orch-fixer_1 with parameters"
        " AgentParams(model=claude-opus-5-5, effort=medium, reasoningEffort=null)\n"
        "x INFO Executing agent custom_agent_orch-fixer_2 with parameters"
        " AgentParams(model=claude-opus-5-5, effort=low, reasoningEffort=null)\n"
        "x INFO Executing agent custom_agent_orch-autopilot-planner_1 with parameters"
        " AgentParams(model=gpt-5, effort=null, reasoningEffort=null)\n",
        mtime=200,
    )
    git = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.junie.model.reviewer": "gpt-5",
            "orchestrator.junie.effort.reviewer": "high",
        },
    )

    records = settings_records(capsys, git, home, empty_plugin)
    claude_auditor_idx = records.index(
        ("ok", "agent auditor: model inherit (inherit), effort inherit (inherit)")
    )
    junie_impl_idx = records.index(
        ("ok", "agent junie implementer: model inherit (inherit), effort inherit (inherit)")
    )
    session_records = records[claude_auditor_idx + 1:junie_impl_idx]
    assert session_records == [
        ("ok", "junie orch-reviewer-spec ran model gpt-5-2025-08-07, effort high (set model gpt-5, effort high)"),
        ("ok", "junie orch-fixer ran model claude-opus-5-5, effort low (set model inherit, effort inherit)"),
        ("ok", "junie orch-autopilot-planner ran model gpt-5, effort inherited (set model inherit, effort inherit)"),
    ]

    # Model or effort mismatch (including prefix without '-' like gpt-50 vs gpt-5) warns.
    git_mismatch = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.junie.model.reviewer": "gpt-4",
            "orchestrator.junie.effort.reviewer": "low",
        },
    )
    records = settings_records(capsys, git_mismatch, home, empty_plugin)
    assert (
        "warn",
        "junie orch-reviewer-spec ran model gpt-5-2025-08-07, effort high (set model gpt-4, effort low)",
    ) in records

    git_prefix_mismatch = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.junie.model.reviewer": "gpt",
            "orchestrator.junie.effort.reviewer": "high",
        },
    )
    # "gpt" matches "gpt-5-2025-08-07" (followed by '-'), whereas "gpt-5-2" does NOT.
    assert (
        "ok",
        "junie orch-reviewer-spec ran model gpt-5-2025-08-07, effort high (set model gpt, effort high)",
    ) in settings_records(capsys, git_prefix_mismatch, home, empty_plugin)

    git_non_dash_prefix = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.junie.model.reviewer": "gpt-5-202",
            "orchestrator.junie.effort.reviewer": "high",
        },
    )
    assert (
        "warn",
        "junie orch-reviewer-spec ran model gpt-5-2025-08-07, effort high (set model gpt-5-202, effort high)",
    ) in settings_records(capsys, git_non_dash_prefix, home, empty_plugin)

    # All cannot-tell reasons stay ok (never fail), with no jq-not-installed branch.
    clean_git = FakeGit(toplevel=str(root))

    h_missing = tmp_path / "h_missing"
    h_missing.mkdir()
    assert ("ok", "junie session: cannot tell (no Junie session index)") in settings_records(
        capsys, clean_git, h_missing, empty_plugin
    )

    h_empty = tmp_path / "h_empty"
    write_junie_index(h_empty, [])
    assert ("ok", "junie session: cannot tell (no session for this checkout)") in settings_records(
        capsys, clean_git, h_empty, empty_plugin
    )

    h_other = tmp_path / "h_other"
    write_junie_index(h_other, [{"sessionId": "s1", "projectDir": "/elsewhere", "updatedAt": "5"}])
    assert ("ok", "junie session: cannot tell (no session for this checkout)") in settings_records(
        capsys, clean_git, h_other, empty_plugin
    )

    h_malformed = tmp_path / "h_malformed"
    write_junie_index(h_malformed, ["not json"])
    assert ("ok", "junie session: cannot tell (the session index does not parse)") in settings_records(
        capsys, clean_git, h_malformed, empty_plugin
    )

    h_nonobj = tmp_path / "h_nonobj"
    write_junie_index(h_nonobj, ["123"])
    assert ("ok", "junie session: cannot tell (the session index does not parse)") in settings_records(
        capsys, clean_git, h_nonobj, empty_plugin
    )

    h_nolog = tmp_path / "h_nolog"
    write_junie_index(h_nolog, [{"sessionId": "lost", "projectDir": str(root), "updatedAt": "5"}])
    assert ("ok", "junie session: cannot tell (no log names session lost)") in settings_records(
        capsys, clean_git, h_nolog, empty_plugin
    )

    h_noruns = tmp_path / "h_noruns"
    write_junie_index(h_noruns, [{"sessionId": "g", "projectDir": str(root), "updatedAt": "5"}])
    write_junie_log(h_noruns, "log-g.log", "g\ngarbage\n")
    assert ("ok", "junie session: cannot tell (the log holds no agent runs)") in settings_records(
        capsys, clean_git, h_noruns, empty_plugin
    )

    # Unparseable run line (missing model=) aborts session report atomically (drops earlier valid agent).
    h_badrun = tmp_path / "h_badrun"
    write_junie_index(h_badrun, [{"sessionId": "b", "projectDir": str(root), "updatedAt": "5"}])
    write_junie_log(
        h_badrun, "log-b.log",
        "b\n"
        "INFO Executing agent custom_agent_orch-fixer_1 with parameters AgentParams(model=gpt-5, effort=low)\n"
        "INFO Executing agent custom_agent_orch-closer_1 with parameters AgentParams(effort=low)\n",
    )
    badrun_records = settings_records(capsys, clean_git, h_badrun, empty_plugin)
    assert ("ok", "junie session: cannot tell (the log does not parse)") in badrun_records
    assert not any("junie orch-fixer ran model" in msg for _, msg in badrun_records)


def test_settings_report_junie_unrecognized_model_fails_with_allowed_names_and_remedy(
    root, tmp_path, home, capsys
):
    empty_plugin = tmp_path / "no-agents"

    # Older log has an unrecognized model; newer log does not -> no failure.
    write_junie_log(
        home, "log-old.log",
        "WARN Unrecognized 'model' value 'old-model', falling back to default."
        " Allowed LLM names: a, b\n",
        mtime=100,
    )
    write_junie_log(home, "log-new.log", "nothing\n", mtime=200)
    git_old = FakeGit(
        toplevel=str(root), local_config={"orchestrator.junie.model.fixer": "old-model"}
    )
    records = settings_records(capsys, git_old, home, empty_plugin)
    assert not any("did not recognise" in msg for _, msg in records)

    # Newest log has unrecognized values (including duplicate using last line's Allowed LLM names,
    # and one without Allowed LLM names); runs even with no session index.
    write_junie_log(
        home, "log-new.log",
        "WARN Unrecognized 'model' value 'bad-model', falling back to default."
        " Allowed LLM names: stale-list\n"
        "WARN Unrecognized 'model' value 'bad-model', falling back to default."
        " Allowed display names: X. Allowed LLM names: gpt-5, claude-opus-5-5\n"
        "WARN Unrecognized 'model' value 'plain-bad', falling back to default.\n",
        mtime=200,
    )

    # Unset value gives no failure.
    records = settings_records(capsys, FakeGit(toplevel=str(root)), home, empty_plugin)
    assert not any("did not recognise" in msg for _, msg in records)

    # Local match fails with Allowed LLM names from last line + agent set remedy;
    # global match fails with (global); hidden global match gives no failure;
    # line without Allowed LLM names omits that remedy.
    git = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.junie.model.fixer": "bad-model",
            "orchestrator.junie.model.closer": "good",
            "orchestrator.junie.model.auditor": "plain-bad",
        },
        global_config={
            "orchestrator.junie.model.lens": "bad-model",
            "orchestrator.junie.model.closer": "bad-model",
        },
    )
    records = settings_records(capsys, git, home, empty_plugin)
    session_idx = records.index(("ok", "junie session: cannot tell (no Junie session index)"))
    junie_impl_idx = records.index(
        ("ok", "agent junie implementer: model inherit (inherit), effort inherit (inherit)")
    )
    unrec_records = records[session_idx + 1:junie_impl_idx]
    assert unrec_records == [
        ("fail", "Junie did not recognise model bad-model, set for lens (global) - it fell back to the session model"),
        ("remedy", "Allowed LLM names: gpt-5, claude-opus-5-5"),
        ("remedy", "orch.sh agent set lens --host junie --model <id>"),
        ("fail", "Junie did not recognise model bad-model, set for fixer (local) - it fell back to the session model"),
        ("remedy", "Allowed LLM names: gpt-5, claude-opus-5-5"),
        ("remedy", "orch.sh agent set fixer --host junie --model <id>"),
        ("fail", "Junie did not recognise model plain-bad, set for auditor (local) - it fell back to the session model"),
        ("remedy", "orch.sh agent set auditor --host junie --model <id>"),
    ]


def test_settings_report_strips_nul_bytes_from_junie_log_text_and_keeps_every_record(
    root, tmp_path, capsys
):
    empty_plugin = tmp_path / "no-agents"
    git = FakeGit(toplevel=str(root), local_config={"orchestrator.junie.model.fixer": "bad-model"})

    def junie_home(name, nul):
        home = tmp_path / name
        write_junie_index(home, [{"sessionId": "sess-n", "projectDir": str(root), "updatedAt": "5"}])
        write_junie_log(
            home, "log-n.log",
            "session sess-n\n"
            "x INFO Executing agent custom_agent_orch-fixer_1 with parameters"
            " AgentParams(model=gpt%s-5, effort=low)\n"
            "WARN Unrecognized 'model' value 'bad-model', falling back to default."
            " Allowed LLM names: gpt-5,%s claude-opus-5-5\n" % (nul, nul),
        )
        return home

    records = settings_records(capsys, git, junie_home("h_nul", "\0"), empty_plugin)

    assert all("\0" not in kind + msg for kind, msg in records)
    assert ("warn", "junie orch-fixer ran model gpt-5, effort low (set model bad-model, effort inherit)") in records
    assert ("remedy", "Allowed LLM names: gpt-5, claude-opus-5-5") in records
    # Every other record - each Claude Code and Junie agent line - is still there.
    assert records == settings_records(capsys, git, junie_home("h_clean", ""), empty_plugin)


def test_settings_report_compares_junie_log_values_with_their_nul_bytes_dropped(
    root, tmp_path, home, capsys
):
    # A NUL inside a logged value is dropped where the log is read, as bash's
    # read dropped it, so the value is compared as it prints.
    empty_plugin = tmp_path / "no-agents"
    git = FakeGit(toplevel=str(root), local_config={"orchestrator.junie.model.fixer": "gpt-5"})
    write_junie_index(home, [{"sessionId": "sess-n", "projectDir": str(root), "updatedAt": "5"}])
    write_junie_log(
        home, "log-n.log",
        "session sess-n\n"
        "x INFO Executing agent custom_agent_orch-fixer_1 with parameters"
        " AgentParams(model=gpt\0-5, effort=low)\n"
        "WARN Unrecognized 'model' value 'gpt\0-5', falling back to default."
        " Allowed LLM names: gpt-4o\n",
    )

    records = settings_records(capsys, git, home, empty_plugin)

    assert ("ok", "junie orch-fixer ran model gpt-5, effort low (set model gpt-5, effort inherit)") in records
    assert (
        "fail",
        "Junie did not recognise model gpt-5, set for fixer (local) - it fell back to the session model",
    ) in records


def test_settings_report_junie_index_reads_past_invalid_utf8_inside_a_string_value(
    root, tmp_path, home, capsys
):
    empty_plugin = tmp_path / "no-agents"
    clean_git = FakeGit(toplevel=str(root))
    write_junie_index(home, [])
    index = home / ".junie" / "sessions" / "index.jsonl"
    index.write_bytes(
        b'{"sessionId":"other","projectDir":"/else\xff\xfewhere","updatedAt":"9"}\n'
        + ('{"sessionId":"good","projectDir":"%s","updatedAt":"5"}\n' % root).encode()
    )

    # The valid matching entry is found and its log looked up.
    assert ("ok", "junie session: cannot tell (no log names session good)") in settings_records(
        capsys, clean_git, home, empty_plugin
    )

    # Bytes outside any JSON value still do not parse.
    index.write_bytes(
        b'\xff\xfe\n'
        + ('{"sessionId":"good","projectDir":"%s","updatedAt":"5"}\n' % root).encode()
    )
    assert ("ok", "junie session: cannot tell (the session index does not parse)") in settings_records(
        capsys, clean_git, home, empty_plugin
    )


def test_settings_report_with_empty_home_reads_root_junie_not_the_cwd(
    root, tmp_path, capsys, monkeypatch
):
    # The path is "$HOME"/.junie/... joined as text, so an empty HOME means
    # /.junie/..., never a .junie/ under the working directory.
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    write_junie_index(cwd, [
        {"sessionId": "s", "projectDir": str(root), "createdAt": "1", "updatedAt": "2"},
    ])
    write_junie_log(
        cwd, "log-a.log",
        "session s\n"
        "WARN Unrecognized 'model' value 'bad-model', falling back to default.\n",
    )
    monkeypatch.chdir(cwd)
    git = FakeGit(toplevel=str(root), local_config={"orchestrator.junie.model.fixer": "bad-model"})

    records = settings_records(capsys, git, "", tmp_path / "no-agents")
    assert ("ok", "junie session: cannot tell (no Junie session index)") in records
    assert not any("did not recognise" in msg for _, msg in records)


def test_settings_report_junie_copy_drift_warns_via_shared_sync_plan(root, tmp_path, home, capsys):
    plugin = fake_plugin(tmp_path)
    git, _ = git_with_exclude(
        root,
        local_config={"orchestrator.junie.effort.implementer": "high"},
        global_config={"orchestrator.junie.model.reviewer": "gpt-5"},
    )
    copies_dir = root / ".junie" / "agents"

    # 1. Missing copies warn with agent sync remedy after Junie role lines.
    records = settings_records(capsys, git, home, plugin)
    junie_auditor_idx = records.index(
        ("ok", "agent junie auditor: model inherit (inherit), effort inherit (inherit)")
    )
    assert records[junie_auditor_idx + 1:] == [
        (
            "warn",
            "Junie agent copies in %s are not what agent sync would leave:"
            " missing orch-implementer.md orch-reviewer-spec.md orch-reviewer-standards.md"
            % copies_dir,
        ),
        ("remedy", "orch.sh agent sync --host junie"),
    ] + ANTIGRAVITY_OK

    # 2. Once agent sync runs, no drift warning is emitted.
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    capsys.readouterr()
    records = settings_records(capsys, git, home, plugin)
    assert not any("Junie agent copies" in msg for _, msg in records)

    # 3. Hand edit triggers stale warning.
    with open(copies_dir / "orch-implementer.md", "a", encoding="utf-8") as f:
        f.write("# hand edit\n")
    records = settings_records(capsys, git, home, plugin)
    assert (
        "warn",
        "Junie agent copies in %s are not what agent sync would leave: stale orch-implementer.md"
        % copies_dir,
    ) in records
    assert ("remedy", "orch.sh agent sync --host junie") in records

    # 4. Unsetting a role's config leaves an extra marked copy.
    git.config_unset("local", "orchestrator.junie.effort.implementer")
    records = settings_records(capsys, git, home, plugin)
    assert (
        "warn",
        "Junie agent copies in %s are not what agent sync would leave: extra orch-implementer.md"
        % copies_dir,
    ) in records
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    capsys.readouterr()

    # 5. Unmarked files in the way are named together.
    (copies_dir / "orch-reviewer-spec.md").write_text("mine\n", encoding="utf-8")
    (copies_dir / "orch-reviewer-standards.md").write_text("mine too\n", encoding="utf-8")
    records = settings_records(capsys, git, home, plugin)
    assert (
        "warn",
        "Junie agent copies in %s are not what agent sync would leave:"
        " orch-reviewer-spec.md orch-reviewer-standards.md carries no sync marker and is in the way"
        % copies_dir,
    ) in records

    # 6. Combined missing, stale, extra, and refused drift formats in exact order.
    git.config_set("local", "orchestrator.junie.model.closer", "gpt-5")
    git.config_set("local", "orchestrator.junie.model.fixer", "gpt-5")
    (copies_dir / "orch-fixer.md").write_text(
        "---\n%s\nname: orch-fixer\n---\nstale\n" % agent.AGENT_COPY_MARKER, encoding="utf-8"
    )
    (copies_dir / "orch-gone.md").write_text(
        "---\n%s\nname: orch-gone\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8"
    )
    records = settings_records(capsys, git, home, plugin)
    assert (
        "warn",
        "Junie agent copies in %s are not what agent sync would leave:"
        " missing orch-closer.md;"
        " stale orch-fixer.md;"
        " extra orch-gone.md;"
        " orch-reviewer-spec.md orch-reviewer-standards.md carries no sync marker and is in the way"
        % copies_dir,
    ) in records
    assert ("remedy", "orch.sh agent sync --host junie") in records


@pytest.mark.parametrize("how", UNREADABLE)
def test_unreadable_plugin_agent_keeps_its_marked_copy_and_doctor_names_it_with_its_remedy(
    root, tmp_path, home, capsys, how
):
    plugin = fake_plugin(tmp_path)
    git, _ = git_with_exclude(
        root, local_config={"orchestrator.junie.model.implementer": "gpt-5"}
    )
    copies_dir = root / ".junie" / "agents"
    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 0
    copy_text = (copies_dir / "orch-implementer.md").read_text(encoding="utf-8")
    unreadable = unreadable_agent(plugin, "orch-implementer", how)

    assert orch_agent(git, "sync", plugin_root=str(plugin)) == 1
    capsys.readouterr()
    assert (copies_dir / "orch-implementer.md").read_text(encoding="utf-8") == copy_text

    records = settings_records(capsys, git, home, plugin)
    junie_auditor_idx = records.index(
        ("ok", "agent junie auditor: model inherit (inherit), effort inherit (inherit)")
    )
    assert records[junie_auditor_idx + 1:] == [
        (
            "warn",
            "Junie agent copies in %s are not what agent sync would leave: cannot read %s"
            % (copies_dir, unreadable),
        ),
        (
            "remedy",
            "make %s readable or reinstall the plugin, then run orch.sh agent sync --host junie" % unreadable,
        ),
    ] + ANTIGRAVITY_OK


@pytest.mark.parametrize("how", UNREADABLE)
def test_doctor_adds_a_cannot_read_part_per_unreadable_plugin_agent_after_other_drift(
    root, tmp_path, home, capsys, how
):
    plugin = fake_plugin(tmp_path)
    git, _ = git_with_exclude(
        root,
        local_config={
            "orchestrator.junie.model.implementer": "gpt-5",
            "orchestrator.junie.model.fixer": "gpt-5",
            "orchestrator.junie.model.closer": "gpt-5",
        },
    )
    copies_dir = root / ".junie" / "agents"
    unreadable_agent(plugin, "orch-fixer", how)
    first = unreadable_agent(plugin, "orch-closer", how)
    second = plugin / "agents" / "orch-fixer.md"

    records = settings_records(capsys, git, home, plugin)
    assert records[-9:] == [
        (
            "warn",
            "Junie agent copies in %s are not what agent sync would leave:"
            " missing orch-implementer.md; cannot read %s; cannot read %s"
            % (copies_dir, first, second),
        ),
        (
            "remedy",
            "make %s readable or reinstall the plugin, then run orch.sh agent sync --host junie" % first,
        ),
    ] + ANTIGRAVITY_OK


# --- doctor's Antigravity checks ----------------------------------------------


def antigravity_records(records):
    """<records> from Antigravity's first settings line on."""
    return records[records.index(ANTIGRAVITY_OK[0]):]


def test_settings_report_fails_each_disallowed_antigravity_model_and_stray_effort_key_per_scope(
    root, tmp_path, home, capsys
):
    git = FakeGit(
        toplevel=str(root),
        local_config={
            "orchestrator.antigravity.effort.lens": "high",
            "orchestrator.antigravity.model.fixer": "gemini-3.8-flash-low",
            "orchestrator.antigravity.model.closer": "pro",
        },
        global_config={
            "orchestrator.antigravity.effort.lens": "low",
            "orchestrator.antigravity.model.closer": "ultra",
            "orchestrator.antigravity.effort.auditor": "max",
        },
    )

    records = settings_records(capsys, git, home, tmp_path / "no-agents")

    want = "not an allowed model (want flash_lite|flash|pro|inherit)"
    assert antigravity_records(records) == [
        ("ok", "agent antigravity implementer: model inherit (inherit)"),
        ("ok", "agent antigravity lens: model inherit (inherit)"),
        (
            "fail",
            "orchestrator.antigravity.effort.lens is high (local)"
            " - host antigravity has no effort setting",
        ),
        ("remedy", "git config --unset orchestrator.antigravity.effort.lens"),
        (
            "fail",
            "orchestrator.antigravity.effort.lens is low (global)"
            " - host antigravity has no effort setting",
        ),
        ("remedy", "git config --global --unset orchestrator.antigravity.effort.lens"),
        ("ok", "agent antigravity reviewer: model inherit (inherit)"),
        ("ok", "agent antigravity fixer: model gemini-3.8-flash-low (local, invalid)"),
        ("fail", "orchestrator.antigravity.model.fixer is gemini-3.8-flash-low (local) - " + want),
        ("remedy", "orch.sh agent clear fixer --host antigravity --model"),
        ("ok", "agent antigravity closer: model pro (local)"),
        ("fail", "orchestrator.antigravity.model.closer is ultra (global) - " + want),
        ("remedy", "orch.sh agent clear closer --host antigravity --model --global"),
        ("ok", "agent antigravity resolver: model inherit (inherit)"),
        ("ok", "agent antigravity auditor: model inherit (inherit)"),
        (
            "fail",
            "orchestrator.antigravity.effort.auditor is max (global)"
            " - host antigravity has no effort setting",
        ),
        ("remedy", "git config --global --unset orchestrator.antigravity.effort.auditor"),
    ]


# Antigravity's drift remedy: the sync, then the new agy session it needs.
ANTIGRAVITY_REMEDY = "orch.sh agent sync --host antigravity, then start a new agy session"


def antigravity_drift(copies_dir, parts):
    """Antigravity's copy-drift warn over <copies_dir> with <parts>, and its
    remedy."""
    return [
        (
            "warn",
            "Antigravity agent copies in %s are not what agent sync would leave: %s"
            % (copies_dir, parts),
        ),
        ("remedy", ANTIGRAVITY_REMEDY),
    ]


def missing_copies(names):
    return "missing " + " ".join(name + ".md" for name in names)


@pytest.mark.parametrize("local_config, files, env", [
    ({}, (), {"ORCHESTRATOR_HOST": "antigravity"}),
    ({}, (), {"ANTIGRAVITY_AGENT": "1"}),
    ({"orchestrator.antigravity.model.lens": "flash"}, (), {}),
    ({"orchestrator.antigravity.model.lens": "inherit"}, (), {"ORCHESTRATOR_HOST": "junie"}),
    ({}, ("orch-mine.md",), {}),
    ({}, ("orch-mine.md",), {"CLAUDECODE": "1"}),
])
def test_doctor_warns_of_missing_antigravity_copies_once_the_checkout_uses_antigravity(
    root, tmp_path, home, capsys, local_config, files, env
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root, local_config=local_config)
    copies_dir = root / ".agents" / "agents"
    for name in files:
        copies_dir.mkdir(parents=True, exist_ok=True)
        (copies_dir / name).write_text("mine\n", encoding="utf-8")

    records = settings_records(capsys, git, home, plugin, **env)

    assert records[-2:] == antigravity_drift(copies_dir, missing_copies(ROLE_MAPPED))


@pytest.mark.parametrize("local_config, global_config, env", [
    ({}, {}, {}),
    ({}, {}, {"CLAUDECODE": "1"}),
    ({}, {}, {"ORCHESTRATOR_HOST": "junie"}),
    ({}, {"orchestrator.antigravity.model.lens": "flash"}, {"CLAUDECODE": "1"}),
    ({}, {"orchestrator.antigravity.model.lens": "flash"}, {"ORCHESTRATOR_HOST": "junie"}),
    ({"orchestrator.antigravity.effort.lens": "high"}, {}, {}),
    ({"orchestrator.junie.model.lens": "gpt-5", "orchestrator.model.lens": "opus"}, {}, {}),
])
def test_doctor_is_silent_on_antigravity_copies_in_a_checkout_that_does_not_use_antigravity(
    root, tmp_path, home, capsys, local_config, global_config, env
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root, local_config=local_config, global_config=global_config)

    records = settings_records(capsys, git, home, plugin, **env)

    assert not any("Antigravity agent copies" in msg for _, msg in records)
    assert ("remedy", ANTIGRAVITY_REMEDY) not in records


def test_doctor_names_stale_extra_and_unmarked_antigravity_copies_until_sync_converges(
    root, tmp_path, home, capsys
):
    plugin = tooled_plugin(tmp_path)
    git, _ = git_with_exclude(root, local_config={"orchestrator.antigravity.model.fixer": "pro"})
    copies_dir = root / ".agents" / "agents"
    assert orch_agent(git, "sync", "--host", "antigravity", plugin_root=str(plugin)) == 0
    capsys.readouterr()
    assert not any(
        "Antigravity agent copies" in msg for _, msg in settings_records(capsys, git, home, plugin)
    )

    (copies_dir / "orch-closer.md").unlink()
    with open(copies_dir / "orch-fixer.md", "a", encoding="utf-8") as f:
        f.write("# hand edit\n")
    (copies_dir / "orch-gone.md").write_text(
        "---\n%s\nname: orch-gone\n---\n" % agent.AGENT_COPY_MARKER, encoding="utf-8"
    )
    (copies_dir / "orch-resolver.md").write_text("mine\n", encoding="utf-8")

    records = settings_records(capsys, git, home, plugin)
    assert records[-2:] == antigravity_drift(
        copies_dir,
        "missing orch-closer.md; stale orch-fixer.md; extra orch-gone.md;"
        " orch-resolver.md carries no sync marker and is in the way",
    )


def test_doctor_fails_naming_an_untranslatable_plugin_agent_and_carries_on(
    root, tmp_path, home, capsys
):
    plugin = tooled_plugin(tmp_path)
    fixer = plugin / "agents" / "orch-fixer.md"
    fixer.write_text(agent_text("orch-fixer", "tools: [Read, Task, Bash]"), encoding="utf-8")
    git, _ = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"

    records = settings_records(capsys, git, home, plugin, ORCHESTRATOR_HOST="antigravity")

    others = [name for name in ROLE_MAPPED if name != "orch-fixer"]
    assert records[-4:] == [
        (
            "fail",
            "Antigravity cannot take plugin agent orch-fixer: it names tool Task, which has"
            " no Antigravity CLI name (want tools: [<tool>, ...],"
            " each one of Read|Edit|Write|Grep|Glob|Bash)",
        ),
        (
            "remedy",
            "fix the tools: line of %s or reinstall the plugin, then run orch.sh agent sync"
            " --host antigravity, then start a new agy session" % fixer,
        ),
    ] + antigravity_drift(copies_dir, missing_copies(others))


def test_doctor_remedy_names_the_part_the_writer_refused_on(root, tmp_path, capsys, monkeypatch):
    plugin = tooled_plugin(tmp_path)
    fixer = plugin / "agents" / "orch-fixer.md"
    home = tmp_path / "home"
    home.mkdir()
    git, _ = git_with_exclude(root)
    translate = agent.antigravity_copy_content

    def refuse_the_fixer(text, model):
        if "name: orch-fixer\n" in text:
            raise agent.UntranslatableAgentError("has no description", "the description: line")
        return translate(text, model)

    monkeypatch.setattr(agent, "antigravity_copy_content", refuse_the_fixer)

    records = settings_records(capsys, git, home, plugin, ORCHESTRATOR_HOST="antigravity")

    assert (
        "remedy",
        "fix the description: line of %s or reinstall the plugin, then run orch.sh agent sync"
        " --host antigravity, then start a new agy session" % fixer,
    ) in records


@pytest.mark.parametrize("how", UNREADABLE)
def test_doctor_names_an_unreadable_antigravity_plugin_agent_with_the_new_session_remedy(
    root, tmp_path, home, capsys, how
):
    plugin = tooled_plugin(tmp_path)
    unreadable = unreadable_agent(plugin, "orch-fixer", how)
    git, _ = git_with_exclude(root)
    copies_dir = root / ".agents" / "agents"

    records = settings_records(capsys, git, home, plugin, ORCHESTRATOR_HOST="antigravity")

    others = [name for name in ROLE_MAPPED if name != "orch-fixer"]
    assert records[-2:] == [
        (
            "warn",
            "Antigravity agent copies in %s are not what agent sync would leave: %s;"
            " cannot read %s" % (copies_dir, missing_copies(others), unreadable),
        ),
        (
            "remedy",
            "make %s readable or reinstall the plugin, then run orch.sh agent sync"
            " --host antigravity, then start a new agy session" % unreadable,
        ),
    ]
