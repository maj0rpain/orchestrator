"""The plugin's hooks, run by scripts/orch_py/hook.py <hook> from
hooks/hooks.json (Claude Code and Junie) and from the root hooks.json
(Antigravity, with `--host antigravity`), one process per hook call.

`core` holds what every hook shares and `bash_walk` is the Bash hook's
command walker, which bash_guard reads; each other module is one hook concept,
its `main(stdin_text, env)` returning what the hook writes and its exit status
(core.Result). A hook reads its environment only from `env`, never
os.environ. Standard library only at runtime, as the nouns are (ADR-0067).
"""
