# On Antigravity the plugin's agents travel in translated agent copies

Superseded in part by ADR-0071: through T3 Code's ACP, Antigravity starts the
plugin's agents natively with `invoke_subagent`, and the `delegate_task` host
fallback is dropped; the rest of this ADR stands.

Superseded in part by ADR-0073: a read-only audit's hunter in a checkout never
synced runs as a defined agent, not a general-purpose one.

On Antigravity, a role's agent setting uses
`orchestrator.antigravity.model.<role>` (`flash_lite`, `flash`, `pro`, or
`inherit`; `--effort` is refused), and every role-mapped plugin agent reaches
Antigravity as a generated, git-excluded copy in `.agents/agents/orch-*.md`
written by `orch.sh agent sync`, mirroring ADR-0052 (on Junie the agent setting
travels in generated agent copies). Live probes on `agy 1.5.13` (a translated
copy with `model: flash` re-checked on `1.5.14`) showed that Claude `tools:`
names fail fast, raw model IDs in frontmatter drop the agent definition,
workspace `.agents/agents/<name>.md`
overrides plugin `agents/<name>.md`, and standalone `agy` runs subagent
`run_command` and `write_file` cleanly without
`--dangerously-skip-permissions`. Each copy also carries `mainAgent: false`, so
the internal agents are not offered as main agents. Unlike Junie, copies are
needed even at `inherit` (to translate the six Claude tools to Antigravity CLI
names and add `mainAgent: false`), so clearing a role rewrites its copies
without `model:` rather than deleting them, and unmapped tools fail loudly. We
chose generated copies over using only the first tier of
`docs/host-capabilities.md`'s **Start a fresh subagent** fallback (a
general-purpose agent briefed with the agent's file, which drops mechanical
tool allowlists on lenses, reviewers, and auditors) and over call-time `Model`
plumbing (which still needs translated copies and branches every skill).
ADR-0060 stands: read-only audits run no `agent sync` and take that first-tier
fallback when unsynced. Antigravity inside T3 Code ACP hit 60 s tool-approval
timeouts on `invoke_subagent` through `agy 1.5.14`, so T3 Code uses
`delegate_task` as a recorded host fallback until a re-test on a version
claiming the fix shows otherwise.
