"""The docs linter's registry: every check the CLI runs, in the order it runs
them, under the section headers it prints - the rule index. A base check is
one the --base-rules run makes too."""
from __future__ import annotations

from orch.docs_lint import changelog, junie, ledger, names, orch_sh
from orch.docs_lint.checks import Check, Chosen, Header

CHECKS = [
    Header("skill names (ADR-0014)"),
    Check("no old orchestrator skill or command name outside history", names.scan_old_names),
    Header("command names against host built-ins (#374)"),
    Check("no command is named after a host built-in", names.scan_builtin_command_names),
    Header("glossary names (#461)"),
    Check("no skill or agent names the old glossary files", names.scan_old_glossary_names),
    Check("every skill directory carries the orch- prefix and declares its name",
          names.scan_skill_names),
    Header("orch.sh resolution (#123)"),
    Check("every skill and command resolves orch.sh the documented way for its form",
          orch_sh.scan_orch_resolution),
    Check("every skill and doc runs orch.sh through bash", orch_sh.scan_orch_bash),
    Check("no skill or command carries a <plugin root> placeholder",
          orch_sh.scan_plugin_root_placeholder),
    Header("skills-only stop text (#128, #121)"),
    Check("every skill but a Claude-Code-only one carries orch-flow's skills-only stop text"
          " word for word", orch_sh.scan_stop_text),
    Header("Junie snippet names every agent (#264)"),
    Check("the Junie snippet names every agent", junie.scan_junie_snippet_drift),
    Header("Junie snippet finds the plugin (#416)"),
    Check("the Junie snippet finds the plugin", junie.scan_junie_snippet_lookup),
    Header("orch- names resolve (#285)"),
    Check("every backticked orch- name resolves to a skill or an agent", names.scan_orch_names),
    Header("Junie planning snippet (ADR-0025)"),
    Check("the Junie snippet is marked once and lists orch.planning_allowlist's lists",
          junie.scan_junie_planning),
    Header("review pass skill (#1138)"),
    Check("Junie's custom-agent block names orch-review-pass's reviewers",
          junie.scan_junie_review_pass),
    Check("Junie's snippet names every orch-flow agent for orch-interview",
          junie.scan_junie_interview_agents),
    Check("Junie's snippet says which skills run the spec review's lenses",
          junie.scan_junie_spec_review_runners),
    Header("version and CHANGELOG (CLAUDE.md Versioning)"),
    Check("both plugin.json manifests carry CHANGELOG.md's top entry version",
          changelog.scan_changelog),
    Chosen(changelog.fragment_check, base=True),
    Header("durations file rule (#3180)"),
    Chosen(ledger.ledger_check),
]
