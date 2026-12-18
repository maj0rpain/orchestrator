# The Bash guard is approximate, not a bash parser

The Bash hook refused a pgrep or pkill poll (#2085) and a plain stdin read
(#2002) by walking the command with `bash_walk.py`, a parser that grew to
1,140 lines as reviews and audits found shell forms it read differently from
bash: backtick text, ANSI-C quotes, heredocs inside substitutions. Each was
filed as a latent bug, about forty in all, though no agent writes those forms
when it polls. Its sibling `orch.shell_code`, 438 lines, tracked the same
quoting to lint two shell files with 133 lines between them. By then Claude
Code's Bash tool already gave every command `/dev/null` as its stdin, so the
stdin read it refused no longer hung.

Decision: the guard is written for an agent's ordinary mistakes, not for a
command built to get past it. It refuses a pgrep or pkill word anywhere
outside single quotes and quoted-delimiter heredoc bodies, read in one short
character loop; the stdin guard is removed on every host, with its
bypassPermissions `exec </dev/null` rewrite on Claude Code, the agent
instruction line their fallback; `bash_walk.py` and
`orch.shell_code` are deleted, the docs linter's early-exit-pipe rule with
them, and the width rule judges every `#` line of a shell file as a comment.

Trade-off accepted: a mention in double quotes, a comment or an unquoted
heredoc body is refused, and the agent re-quotes it; a poll hidden by unusual
quoting passes. Neither is a finding: no review or audit reports the
guard's misreading of a shell form, and the guard grows no parser back.

## Considered Options

- **Keep the walker and freeze it.** Rejected: its 1,140 lines stay in every
  review that touches them, and its exact-bash goal keeps naming each misread
  form a bug.
- **Drop the hook and rely on instructions.** Rejected: #2085 found agents
  ignoring the written rule in 5 of 10 sessions.
- **Keep the stdin guard on Antigravity.** Rejected: its hang was never
  confirmed there, and keeping it keeps a command splitter.
