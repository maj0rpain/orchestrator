## diagnosis

Lens implementability, revision 0123456789abcdef0123456789abcdef01234567, model claude-opus-5-5

Baseline map: none, so no coverage

| Run | Turns | Input | Calls per turn | Ranged Read lines | Grep chars | Map entry widths |
|---|---|---|---|---|---|---|
| run-1 | 5 | 8100 | 2 2 2 0 0 | 0 | 50 | - |
| run-2 | 2 | 1100 | 1 0 | - | 10 | - |

Summary over 2 runs:

| Measure | Mean | Median | Min | Max |
|---|---|---|---|---|
| Turns | 3.5 | 3.5 | 2 | 5 |
| Input | 4600 | 4600 | 1100 | 8100 |

Diagnosis: each turn is named when all its tool calls target a name the spec gives (a backticked span), unnamed when none does or it makes none, and mixed otherwise.

| Run | Named turns | Mixed turns | Unnamed turns | Named input | Mixed input | Unnamed input |
|---|---|---|---|---|---|---|
| run-1 | 1 (20%) | 1 (20%) | 3 (60%) | 1400 (17.3%) | 1000 (12.3%) | 5700 (70.4%) |
| run-2 | 0 (0%) | 0 (0%) | 2 (100%) | 0 (0%) | 0 (0%) | 1100 (100%) |
| All runs | 1 (14.3%) | 1 (14.3%) | 5 (71.4%) | 1400 (15.2%) | 1000 (10.9%) | 6800 (73.9%) |

Carried cost by kind: each tool result carries its share of the next turn's growth over the turns left, and the fixed base is the first turn's context over every turn.

| Run | Fixed base | The spec | Ranged reads | Whole reads | Grep/Glob | Write | Assistant output |
|---|---|---|---|---|---|---|---|
| run-1 | 5000 (61.7%) | 1200 (14.8%) | 450 (5.6%) | 600 (7.4%) | 550 (6.8%) | 200 (2.5%) | 100 (1.2%) |
| run-2 | 1000 (90.9%) | 0 (0%) | 0 (0%) | 0 (0%) | 100 (9.1%) | 0 (0%) | 0 (0%) |
| All runs | 6000 (65.2%) | 1200 (13%) | 450 (4.9%) | 600 (6.5%) | 650 (7.1%) | 200 (2.2%) | 100 (1.1%) |
