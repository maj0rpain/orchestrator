## with-baseline

Lens implementability, revision 0123456789abcdef0123456789abcdef01234567, model claude-opus-5-5

Baseline map: 5 locations

| Run | Turns | Input | Calls per turn | Ranged Read lines | Grep chars | Map entry widths | Coverage |
|---|---|---|---|---|---|---|---|
| run-1 | 3 | 3468 | 2 2 0 | 3 2 | 11 | 18 2 7 4 11 | 3/5 |
| run-2 | 2 | 300 | 1 0 | - | 3 | 5 5 1 | 2/5 |
| run-3 | 1 | 2000 | 0 | - | - | - | 0/5 |

Summary over 3 runs:

| Measure | Mean | Median | Min | Max |
|---|---|---|---|---|
| Turns | 2 | 2 | 1 | 3 |
| Input | 1922.7 | 2000 | 300 | 3468 |
| Coverage | 1.7/5 | 2/5 | 0/5 | 3/5 |

Diagnosis: each turn is named when all its tool calls target a name the spec gives (a backticked span), unnamed when none does or it makes none, and mixed otherwise.

| Run | Named turns | Mixed turns | Unnamed turns | Named input | Mixed input | Unnamed input |
|---|---|---|---|---|---|---|
| run-1 | 1 (33.3%) | 0 (0%) | 2 (66.7%) | 1205 (34.7%) | 0 (0%) | 2263 (65.3%) |
| run-2 | 0 (0%) | 0 (0%) | 2 (100%) | 0 (0%) | 0 (0%) | 300 (100%) |
| run-3 | 0 (0%) | 0 (0%) | 1 (100%) | 0 (0%) | 0 (0%) | 2000 (100%) |
| All runs | 1 (16.7%) | 0 (0%) | 5 (83.3%) | 1205 (20.9%) | 0 (0%) | 4563 (79.1%) |

Carried cost by kind: each tool result carries its share of the next turn's growth over the turns left, and the fixed base is the first turn's context over every turn.

| Run | Fixed base | The spec | Ranged reads | Whole reads | Grep/Glob | Assistant output |
|---|---|---|---|---|---|---|
| run-1 | 3030 (87.4%) | 283 (8.2%) | 48 (1.4%) | 0 (0%) | 107 (3.1%) | 0 (0%) |
| run-2 | 200 (66.7%) | 0 (0%) | 0 (0%) | 0 (0%) | 100 (33.3%) | 0 (0%) |
| run-3 | 2000 (100%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) | 0 (0%) |
| All runs | 5230 (90.7%) | 283 (4.9%) | 48 (0.8%) | 0 (0%) | 207 (3.6%) | 0 (0%) |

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
