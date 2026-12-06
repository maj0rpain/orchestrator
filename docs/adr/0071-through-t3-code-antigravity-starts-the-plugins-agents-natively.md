# Through T3 Code, Antigravity starts the plugin's agents natively

Superseded in part by ADR-0073: a plugin agent reported "not found" runs as a
defined agent, not a general-purpose one.

Supersedes in part ADR-0069: its T3 Code `delegate_task` host fallback.

ADR-0069 kept a recorded host fallback for Antigravity running through T3
Code's ACP: skills started subagents with T3 Code's `delegate_task`, as
general-purpose agents briefed with the agent's file, because on `agy 1.5.13`
and `1.5.14` the tool-approval prompts of native `invoke_subagent` subagents
never reached T3 Code and the subagents timed out. `agy 1.5.16`'s changelog
claims the fix. A live re-test on `agy 1.5.24` (#4493), an Antigravity session
through T3 Code's ACP in `full-access` mode, started `orch-implementer` from
its agent copy with native `invoke_subagent` by bare name; its `run_command`
and `write_file` ran with no approval prompt, stall or timeout. So through T3
Code, as standalone, skills start the plugin's agents natively from their
agent copies, keeping each copy's tool allowlist and model tier, and the
`delegate_task` fallback is dropped. The same re-test found that, through T3
Code's ACP, `agy` reads `.agents/agents/` at session start (standalone `agy`
was not tested): a copy an `agent sync` writes mid-session is "not found"
until the next session, so a plugin agent reported "not found"
takes the first tier of the **Start a fresh subagent** fallback, recorded as a
host fallback, until a SessionStart hook (#4057) makes the copies exist before
a session starts; #4623 has `agent sync` report changed copies so a skill and
its user know a new session is needed.
