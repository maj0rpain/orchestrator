## no-baseline

Lens implementability, revision 0123456789abcdef0123456789abcdef01234567, model claude-opus-5-5

Baseline map: none, so no coverage

| Run | Turns | Input | Calls per turn | Ranged Read lines | Grep chars | Map entry widths |
|---|---|---|---|---|---|---|
| run-1 | 2 | 300 | 1 0 | - | 3 | 5 5 1 |
| run-2 | 1 | 100 | 0 | - | - | - |

Summary over 2 runs:

| Measure | Mean | Median | Min | Max |
|---|---|---|---|---|
| Turns | 1.5 | 1.5 | 1 | 2 |
| Input | 200 | 200 | 100 | 300 |

Diagnosis: each turn is named when all its tool calls target a name the spec gives (a backticked span), unnamed when none does or it makes none, and mixed otherwise.

| Run | Named turns | Mixed turns | Unnamed turns | Named input | Mixed input | Unnamed input |
|---|---|---|---|---|---|---|
| run-1 | 0 (0%) | 0 (0%) | 2 (100%) | 0 (0%) | 0 (0%) | 300 (100%) |
| run-2 | 0 (0%) | 0 (0%) | 1 (100%) | 0 (0%) | 0 (0%) | 100 (100%) |
| All runs | 0 (0%) | 0 (0%) | 3 (100%) | 0 (0%) | 0 (0%) | 400 (100%) |

Carried cost by kind: each tool result carries its share of the next turn's growth over the turns left, and the fixed base is the first turn's context over every turn.

| Run | Fixed base | The spec | Ranged reads | Whole reads | Grep/Glob | Assistant output |
|---|---|---|---|---|---|---|
| run-1 | 200 (66.7%) | 0 (0%) | 0 (0%) | 0 (0%) | 100 (33.3%) | 0 (0%) |
| run-2 | 100 (100%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) |
| All runs | 300 (75%) | 0 (0%) | 0 (0%) | 0 (0%) | 100 (25%) | 0 (0%) |
