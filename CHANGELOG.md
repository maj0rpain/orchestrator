# Changelog

## 7.15.53

The finished-checkout sweep's merged-PR close is a statement of its own (#7193): the sweep's loop tests whether a checkout has a close to run and whether its issue was already closed in this sweep, then runs the close, and its answer decides whether the issue is recorded as closed. Before, the close, which comments on the issue and closes it on GitHub, was the last operand of an `if` condition. The change is internal: what the sweep closes, reports and removes stays as it was.

## 7.15.52

The tests make a side checkout addable through one helper in place of two (#7185): `addable`, on the `Clone` test helper, seeds what `side-checkout add` asks of git for the tests of that verb, of the autopilot tick's pickup and of its base-breakage fix. The change is test-only: no command changes.

The finished sweep carries what the merged-PR close of each finished checkout acts on, its issue, the flow's recorded PR and its branch, as one record with named fields, `CloseTarget` (#7191). It is built once, where the checkout is read, and held whole to the close, where a bare tuple was unpacked by position before. The change is internal: what the sweep prints, reads from GitHub, closes and removes stays as it was.

Four tests of the finished side-checkout sweep take their gh fake that records reads of issue state from one fixture, `state_reads_gh`, where each built its own (#7192). The change is test-only: the sweep itself does not change.

Three autopilot tests, two of the status file's reasons and one of its work items, set PR #12 up once, up to date with `main`, where they set it up behind `main` and then overrode that (#7197). They keep their names and what they assert. The change is test-only: nothing the plugin does changes.

## 7.15.51

The quick autopilot's verdict on an issue comes from two functions in place of one (#7164): `listed_verdict` judges an issue from its listed row, and `named_verdict` an issue the caller named, the only one of the two that can answer `skip missing`. The one function before them took both inputs and silently ignored one. The change is internal: every line `orch.sh autopilot candidates` prints, and every GitHub read it makes, stays as it was.

## 7.15.50

The finished sweep (`orch.sh side-checkout prune`, which `/orchestrator:finish`, `orch.sh side-checkout add` and the watcher run) and `orch.sh doctor` read the issues of all the checkouts they judge in one call, where each started a `gh` process per checkout (#7162). A further checkout no longer adds an issue state read of its own, so both are faster and spend less of the GitHub rate limit. When the sweep cannot read the states, it gives one warning naming every issue, skips the merged-PR closes and still removes each finished checkout. An issue GitHub does not hold gets a warning of its own. `doctor`'s lines do not change.

## 7.15.49

The fake clone that the autopilot tick, Pickup and side-checkout tests run on, and the doctor tests' own fake checkout, keep their common directory at `.git` under the checkout, where a real main checkout has it (#7149). The tick tests lose their second `exclude_of` and take the set-up of a git exclude file that cannot be written, and the message it causes, from the shared `unwritable_exclude`. Every test keeps its name, its cases and what it asserts. The change is test-only: nothing the plugin does changes.

CONTRIBUTING's Layout entry for the git helpers module (`git_helpers.py`) says when the git exclude writer must be called, in place of a closed list of three callers that had gone stale (#7150): every command that can be the first to write under `.orchestrator/` calls `exclude_orch_dirs`. The change is docs-only: nothing the plugin does changes.

A test of `orch.sh verification run` is renamed for the rule all four of its cases share: a recorded status is delivered as it is up to 255, and as 1 otherwise (#7161). Its old name called every case a status no process can have, which 255 is not. The change is test-only: the cases, what the test asserts and the verification code do not change.

In the autopilot module, the parameter of `verdict` that holds an issue's state and labels as already read is now called `state_labels` instead of `named` (#7163), so its signature reads without the docstring. `autopilot candidates` answers exactly as before.

The test that a new finding bundle refuses a member that is no issue of the repo runs two rows, a number GitHub holds nothing for and an open PR's (#7165). Its closed PR row is gone: the read of the members leaves out a PR's number whatever its state, so the row repeated the open PR's. The test of the same refusal under `--into` keeps its closed PR row, which the skip of a member already closed into the bundle could swallow. The change is test-only: nothing the plugin does changes.

The refusal of a closed member of a new bundle by `finding-triage bundle` is now asserted by one test instead of two (#7166): `test_a_closed_member_is_refused` is deleted, and the `closed-first` row of the test over two failing members keeps the case. The change is test-only: the command itself does not change.

The merge-batch test of too few PRs to combine while the base branch settles sets PR #12 up once, up to date with `main`, where it set it up behind `main` and then overrode that (#7170). It keeps its name and what it asserts. The change is test-only: nothing the plugin does changes.

The docstring of the docs linter's `judge_files` says which other files a rule's `judge` callback may read itself: one that the judged file names or sits beside (#7176). It said that a rule reads every other file outside the callback, which three correct rules, those on command routes, agent settings and the `orch.sh` resolution, do not do. Only the docstring changes: the linter reports the same findings in the same order.

Two docstrings of the docs linter's Markdown readers, the module's and `read_file`'s, now say that a rule `judge_files` fits calls `read_file` as well for what it needs from another file, as `judge_files`' own docstring and the rules that use both already do (#7177). Only docstrings change: the linter's findings stay as they were.

## 7.15.48

The dashboard's tests start one server and one `node` run fewer (#7136): the case of a work state named like a member every object has, `valueOf`, is now part of the test over each place's text for a word. The page tests' stand-in for the browser's document prints the text of a place filled through `textContent`, which it printed as empty before, and the server tests pass `serve_forever`'s poll interval by name. The change is test-only: the dashboard itself does not change.

## 7.15.47

`orch.sh finding-triage bundle` and `orch.sh autopilot candidates <n>...` read the state and labels of every issue named in one request for each 100 issues, where each issue took a `gh` process and a request of its own (#7130), so both are faster and spend less of the GitHub rate limit the more issues are named. A failed read now names the whole set instead of one issue: `gh could not read the state and labels of the members: <reason> - no member was touched`, and `gh could not read the state and labels of the named issues: <reason>`. `bundle` refuses a member that is no issue of the repo, a PR's number included, with `#<m> is not an issue of this repo - no member was touched`, and refuses a member named twice before it reads any member. `candidates` prints `skip missing` for a PR's number, as it does for a number GitHub holds nothing for.

Three pieces of the plugin's test code that were written out more than once are each stated once (#7135). One parametrized test holds the 13 values `orch.sh state set` refuses, a row per case; one shared helper, `exclude_of`, holds the path of a repository's git exclude file; and one, `flag_answering_git`, plants the git that answers a flag with fixed lines. Every case still runs and asserts what it did. The change is test-only: nothing the plugin does changes.

## 7.15.46

Eight docstrings, a comment and a CONTRIBUTING entry say again what the code does (#7129). It bundles #7018, #7025, #7034, #7035, #7041, #7044, #7052 and #7074. The phase noun's docstring claims no exact count of departures from bash, and the review noun's lists the failed check with no name. Those of `Round.landed`, `BoundCheckout.git_dir`, `issue_api_id` and the tests' `post_checkout` helper cover the warning, the None answers, the callers and the hook's exit they left out or misstated. The comment on `CHECK_NAMING_VERDICTS`, and `Verdict.lines` beside it, allow for a base branch's verdict, which names the commit first. The signal-safe wait's docstring and its CONTRIBUTING entry name the autopilot watch's read of the main checkout. Only docstrings, a comment and a CONTRIBUTING entry change: nothing `orch.sh` does or prints changes.

## 7.15.45

A number too long, or too large, to be what it stands for no longer ends a command, a watcher's session or the dashboard's page with a traceback (#7126). The shared number tests take at most 20 digits, so a longer number in a file or log the plugin keeps is read as a word is: a stored wait starts afresh, the side-checkout sweep passes over such an issue, `review begin` takes the default budget and refuses such an iteration with its usual message. A record's pid above 2147483647 names no process, and a verification run's status above 255 is delivered as exit 1. A session log's usage reset past the year 9999, or of 0 or less, is no reset, so the watcher pauses for an hour as for a limit that names none. The dashboard shows a weekly Claude usage only from 0% to 1000%, and an odd one in one log costs that reading alone, where it failed the page for every autopilot.

## 7.15.44

The form of a [HOST/]OWNER/REPO name has one definition, `REPO_NAME_PATTERN` in the repo module (`repo`), which the autopilot container's `REPO` check and the dashboard's links both use (#7108). The container module spelled the same form a second time, so a change to one could miss the other. Nothing changes for users: the container accepts and refuses the same `REPO` values with the same messages, and the dashboard links the same names.

The handoff check states its rule that a required section stands exactly once, with the missing and repeated messages, in one place that the handoff report and the `## Autopilot` block report share, and `handoff post` names the block as always required, which its autopilot-only guard already made certain (#7131). Every message, exit status and posted comment stays as it was.

The tests of `orch.sh autopilot tick` lose seven small faults (#7132). A test that plants a session log under a literal date now states its claim's start beside it, each failed read is seeded one way, and the operation by which the merge queue reads a PR has one name in the tests of the queue and of the status file's reasons. The setup of two failed runs with one rerun refused is stated once, and one test and one case that repeated what others assert are gone. Every behaviour asserted before is still asserted. The change is test-only: nothing the plugin does changes.

Five spots in the watcher's and the merge queue's step code read more plainly (#7133). The watch names the look record's path as a file, the merge queue's steps reach the queue's status in one link from what they share, a claim taken is noted without relying on another method's side effect, the step that makes the CI stop no longer answers a value that never varies, and a failed merge batch's map from Actions run to rerun stage is named for what it holds. What the watcher does, logs and writes does not change.

Three names around the gh adapter's batched GraphQL reads now say what they hold (#7134). `commits_query` takes both of its field selections plain and adds the separator itself, the row builder of a commit's checks is `checks_by_commit`, no longer named like a yes/no check, and `pr release` holds the referenced issues' states in `answered`. Every request, message and exit code stays the same.

Three rules of the docs linter are easier to read (#7137). The agent frontmatter rule and the cheapest-test rule now read what they need from other files in the open, through `read_file`, where a callback they give `judge_files` used to record it from one file for the next. The stop text rule checks the skills in a helper of its own, `_stop_text_drift`, rather than in a function nested two deep. The docstring of `judge_files` states the convention. The findings the linter reports keep their wording and their order.

Two test helpers now follow the coding standards. Both of the dashboard's tests of a history file that is a link assert through the shared helper `history_shown` (#7061), and the `branch sync` tests' helper `stopped_at_a_retry` takes the repository and main's tip as two parameters named for what they hold, in place of a pair named after one fixture (#7116). Every test keeps its name, its cases and what it asserts. The change is test-only: nothing the plugin does changes.

## 7.15.43

`scripts/autopilot-up.py`'s busy line no longer names an earlier session's phase (#7014). While a live run has no session log of its own yet, as when it waits out a GitHub API rate limit, the line reads `busy: #<n> ?`, where it took the phase of the issue's newest log however old. Which projects count as busy does not change.

Every `orch.sh` command that can be the first to write under `.orchestrator/` in a clone now adds the git exclude lines, `.orchestrator/` and `.scratch/`, before its first write (#7023). `breakdown publish`, `verification run`, `ticket report save`, `review ci` while it waits and `autopilot tick`, its `--queue` form included, wrote there without them, so in a clone where no flow had started the plugin's own files showed as untracked in `git status`. A command refused for a bad argument or input still writes nothing, the exclude file included. Each of these commands now stops, naming the lines and the file, when the exclude file cannot be written: `review ci` with exit 2, as for its other refusals, and the others with exit 1.

The dashboard says "a check with no name" for a failed check of a base branch whose name is empty or only whitespace (#7033). Before, a base whose only failed check was nameless read "CI is failing: " with nothing after the colon. The words show both where a base is held over its failing CI and where the failing CI follows another state, and for the status file of an autopilot on an older plugin version too. Named checks are shown as before, and the status file does not change.

The autopilot watch's comment at its main checkout read now says why it does not call `main_checkout_or_die`: that helper dies at once, while a Ctrl-C can be what failed the read, and the watch then exits 0 silently. A new out-of-scope record, `.out-of-scope/watch-main-checkout-read-helper.md`, holds the declined move and what would reopen it. No behaviour changes.

`BaseCommits.checks`, which answers the checks of a base branch's newest commits, now refuses a SHA that is not one of them with a `ValueError` naming it, before any read from GitHub (#7054). It answered an empty list, the same as for a commit without checks, so a wrong SHA would have passed for "no checks". No caller passes such a SHA, so what the watcher and `review base-ci` do is unchanged.

The loop in which `orch.sh verification run` waits for its run tests all four of its exits at one level (#7060). The check that the run died sat one level deeper than the others, inside the test for whether a liveness check is due; that condition now has a name. When liveness is read, the order of the exits, every message and every exit code stay the same.

The listing of the records the watcher keeps of its clone answers the names as a record takes them, where it gave the percent-encoded names of the files (#7104). A listed name can now be handed straight back to a record of the same folder: the record of the base branch `release/1` is listed as `release/1`, not `release%2F1`, whose removal left the real file in place. The names of the files on disk do not change, and no present caller was affected.

Two statements, in the 7.15.25 and 7.15.27 release notes, were wrong and are corrected in place (#7127). The 7.15.25 note on #7002 said that the docs linter gives one answer for a file it could not read, whichever rule needed the file. Its rules share that answer, but a few keep their own: the side checkout rule, for one, reads a missing or unreadable `GLOSSARY.md` as one with no entries, and the CHANGELOG rule's line for a missing `CHANGELOG.md` also names the entry it lacks. The 7.15.27 note on #6988 said that the autopilot container's check of `REPO` relies on the parser of clone URLs instead of a guard of its own. That holds for a clone URL only. A `REPO` that is no clone URL is judged by the check's own pattern, which that release tightened to the characters a GitHub name can hold, so `github.com/o/r?access_token=XYZ` or `o/r+x`, accepted before, is refused before the clone. A refused `REPO` that holds a `?` or a `#` is never printed. No behaviour changes.

In finding triage, `orch.sh finding-triage apply` names its label lists for what they hold and relabels the finding in one place, where each outcome had a relabel call of its own (#7128). Two of its tests take an outcome's arguments from the shared helper, and one now also proves that a `wontfix` whose relabel fails leaves the finding open. What the command prints, writes and exits with does not change.

## 7.15.42

The listing of a spec's sub-issues and the listing of an issue's blockers ask GitHub for 100 rows per page, where they took its default of 30 (#6994). A breakdown of 31 to 100 tickets is now read in one request instead of two to four, and 31 to 50 blockers in one instead of two, so ticket commands and open-tickets checks are faster and spend less of the GitHub rate limit. Both listings still read every page, and what they answer does not change.

## 7.15.41

The tests of `orch.sh branch sync` and of the autopilot's syncs read the tip of a branch on their bare origin from its loose ref file, and start git only where the ref is packed or absent (#7009). One shared helper, `loose_tip`, holds that read. Every test keeps its name, its cases and what it asserts. The change is test-only: nothing the plugin does changes.

## 7.15.40

The tests that stop a real process group through the verification noun no longer fail on a loaded machine (#7123). They cut the grace of a stop to 0.3 or 0.1 seconds, which made it a deadline on the group's death, and a group that missed it failed CI on a PR that had nothing to do with it. Each now waits for the death for up to 5 seconds, the product's own grace, and still goes on as soon as the group is gone. Every test keeps its name, its cases and what it asserts. The change is test-only: nothing the plugin does changes.

## 7.15.39

The dashboard does less work each time a running session's log has changed (#6997). To find a session's last steps it now parses only the lines that hold the text `"assistant"`, and no longer every tool result between them. It reads a log's first 64 KB only when the log's end tells no weekly Claude usage. What the page shows does not change.

A base sync that fails says what still stands from one place (#7007). The run holds its progress in one value, a step that cannot go on raises one stop, and `base_sync` words what stands and dies. Before, ten helpers each took a callback that worded it. One message changes: when a push is retried and git cannot compare the checkout with the remote's copy of the branch, `branch sync` now also names the command to rerun, with `--finish` where it was given. Every other message, exit code and order of checks stays the same.

An answer from GitHub that does not parse is now a failed read wherever the gh adapter reads one PR or one issue as a row of fields (#7008). An issue's authorship, a PR's URL and head, and a PR's state, draft flag and refs were read as bare lines, with a missing one taken as empty, so a short or empty answer passed for a PR in no state or an issue with no author. Doctor now says that such a PR could not be read, the watcher keeps the landing record of a merge batch whose batch PR it could not read, the side-checkout sweep counts the PR as unread, and `review base-ci` answers `unreachable`. A PR's state, draft flag and refs now have one read where they had three. What a well-formed answer prints is unchanged.

The server that each of the dashboard's tests starts looks for its shutdown every 1 ms, in place of every 10 ms, so a test no longer waits out most of 10 ms as it ends (#7010). Every test keeps its own server, its real HTTP requests and what it asserts. The change is test-only: nothing the plugin does changes.

Three tests of `orch.sh verification`, those of a process group that survives the KILL, wait a grace of 0.01 s in place of 0.1 s, so that file of tests finishes about half a second sooner (#7011). Every test keeps its name, its cases and what it asserts. The change is test-only: nothing the plugin does changes.

## 7.15.38

What makes a handoff valid is now one function of its text, its name and a small value, `HandoffRule`, that says which conditional sections are required (#7006). Before, the rule read `state.json` and the environment itself through a stack of wrappers, so `phase advance`, `handoff post`, `handoff validate`, `doctor --flow` and the watcher's minimal plan opened `state.json` again for each handoff they checked. Each now builds the rule from one state read, as `autopilot start` does. Every command prints and exits as before.

## 7.15.37

In the watcher, one module now holds the rule for rerunning failed GitHub Actions jobs once, for a failing base branch and for a failed merge batch: how far each rerun is, the request to GitHub and the record of the reruns GitHub accepted (#7004). Before, a base and a batch each had a copy of the rule and a record of their own. When the watcher reruns, waits, files an issue or splits a batch stays as it was, but the accepted reruns of a batch are now kept in `.orchestrator/autopilot/base-reruns` beside those of the bases, no longer in a wait file per run. When that record cannot be written, the log says so for a batch as for a base, and when it is lost, a batch's rerun may be asked for again at once and the batch split where GitHub refuses that. A batch whose accepted rerun GitHub does not show yet at the very update to this version may have it asked for again once, at the same cost. The wait files an older version left are removed with their batch PR's others.

## 7.15.36

One module, the Clone record module (`clone_record`), now owns how the watcher's small records of a clone are named, read, dated, written, removed and listed (#7005). The refusal file, the wait files, the settle file, the suspects record, the look record, the landing records, the record of accepted reruns and the hourly housekeeping stamp each spelled that out before. File names, formats and warnings are as they were, so an updated watcher reads the records the old one left. Only a number of absurdly many digits is taken differently: an epoch file with one of more than twelve digits holds nothing, and an accepted rerun whose run number has more than twenty is skipped on its own. Either could raise an error before.

## 7.15.35

In the watcher's status file, and so on the dashboard, a claim that a step of a tick leaves held is now shown with the claim's own start, the one the claim on origin has (#7003). Before, it was the time at which the tick recorded the claim, a little later. Two rare cases differ too, both on an issue whose claim was freed while the tick ran and which a step of the same tick then claimed. Where the step released its claim, the issue is no longer listed as running, and waits in up next for the next tick. Where that claim stayed held, the issue is listed as running once, not twice. Inside the watcher, what the steps of a tick share, the claims held among it, now stands in one record. Which steps the watcher takes, and its messages, claims, labels and comments, do not change.

## 7.15.34

The watcher judges the turn of a PR that is up to date with its base from one look at the PR, the same request it makes between two ticks and as it builds a merge batch (#6995). It asked GitHub up to three times before: for the required checks, for every check where none is required, and for whether the PR can be merged. A merge, which is judged once before the claim and once under it, now takes two of these requests where it took four to six, and a PR's checks and its mergeability are of one moment. What the merge queue waits for, merges, sets aside and says does not change.

## 7.15.33

An idle watcher starts no process between two ticks any more (#6989). `orch.sh autopilot watch` started a whole `orch.sh autopilot tick --queue` every 15 seconds, also when the merge queue waited for nothing. It now checks every 15 seconds for the file that says what there is to look at, `.orchestrator/autopilot/queue-look` in the main checkout, and starts the command only while the file is there. The file is written only when it names a PR waited for or a base branch yet to settle, no longer for PRs that are done with until the next tick. PRs the queue waits for are looked at as often as before.

Three things differ besides. A watch started where the checkouts cannot be read says so and exits 1, where it ran on while each tick failed. A settings error that appears while there is nothing to look at is reported by the next tick, not by a failed look. And where the main checkout is moved while a watch runs, there are no looks until the watch is restarted; its ticks go on.

## 7.15.32

The watcher no longer gives a PR up after two failed syncs that lie far apart (#6985). The hour after which it stops the issue, in the merge queue and for a recovery sync, ran by wall clock from the first failed sync, so time in which no sync was tried - the base was failing, the watcher was stopped, its host was suspended - counted as failing. Now a sync that fails more than an hour after the last failed one starts the hour again and is tried again by the next tick. A PR whose syncs do fail for an hour is still given up, with the same words. A wait file written before this change starts its hour again once.

## 7.15.31

The hooks' shared check for a prompt that names an entry point, `names_entry_point`, now takes the prompt, the names and an optional exact command, and builds the entry pattern from them itself (#7000). Before, each caller also passed a function that built the pattern, which could have been built from other names than the ones it passed. When a hook sends the planning message or lifts the edit guard does not change.

## 7.15.30

Each host's tool names now stand on its row of the host table, `HOSTS` in `scripts/orch_py/orch/host.py`: its ask tool and, for Antigravity, its read, shell, write and edit tools (#7001). The hooks, the agent noun's tool map and the docs linter read them from there; before, each spelled its own copies. A new test compares the tool matchers of Antigravity's root `hooks.json` with that row, so a name changed on one side alone fails the suite. What the hooks answer, what an agent copy holds and what the docs linter reports do not change.

## 7.15.29

A command that keeps the plugin's directories out of `git status` now refuses, with `orch: could not find the clone's git common directory`, when git does not say where that directory is (#6987). Before, on a git older than 2.31, which has no `--path-format` option, it wrote the exclude lines into a junk directory it made in the checkout and reported success. When the read failed, it tried to write `/info/exclude`. Doctor's git-exclude check now warns that the lines are missing even when such a junk file holds them, and the edit guard no longer takes git's unusable answer for a path. A junk directory an earlier run left is not removed. Where git names the directory, nothing changes.

## 7.15.28

Five kinds of `orch.sh` command ask GitHub or git once where they asked several times (#6993). `pr release` reads the state of the referenced issues alone, 100 to a request, in place of every open issue of the repo. `issue labels` reads all its issues the same way. `issue block` and `issue unblock` read each `--by` issue once. `issue next` takes each ready issue's blockers from its one listing. `ticket reclaim` takes the state of each listed ticket from the sub-issue listing, and reads git's worktree list once for all it finds left over; `ticket merge` and the discard of a ticket worktree still make their own read.

Two answers change. `issue labels` prints every line or none: a failed read prints nothing, and a number that is no issue, a PR's included, is refused by name. `issue next` passes over an issue with an open blocker in another repository, as the watcher and quick autopilot do, where it could stop with exit 2 before.

## 7.15.27

An origin URL that carries a query, a fragment or any other character no GitHub host, owner or repo name can hold no longer resolves to a repo (#6988). With origin `https://github.com/o/r?access_token=XYZ`, `orch.sh repo show` printed the query, credential included, and every `gh` call failed on gh's own format error. Now every command that needs a repo ends with "no GitHub repo to work on", which names `GH_REPO` as the way out and prints nothing of the URL. Every proper clone URL resolves as before, and so does an SSH Host alias, however it is spelled. The autopilot container's check of `REPO` relies on the same parser for a clone URL, instead of a guard of its own. It holds a `REPO` that is no clone URL to the same characters: `github.com/o/r?access_token=XYZ` or `o/r+x`, accepted before, is now refused before the clone. A refused `REPO` that holds a `?` or a `#` is never printed. The check's messages keep their wording.

## 7.15.26

After the watcher has merged a PR, it no longer builds a merge batch on the base branch before that base has settled, only to throw it away (#6996). The merge queue's step there now ends as soon as it finds the base unsettled, which saves a GitHub read and several git processes for each approved PR, and leaves no unused merge commits in the clone. The batch, also that of the first half of a failed batch's suspects, is built once, when the base has settled. While a base that is not failing settles, with two or more PRs free for a batch, a PR whose turn has not begun is no longer merged alone; it waits for the base, at most 30 seconds after the merge.

## 7.15.25

When the watcher stops an issue whose session died holding its claim, the stop now names and quotes only that session's own log (#6977). Before, when the session died before it opened a log, the stop named the log of an earlier session of the same issue and phase, and could quote that log's last words as the reason. Such a stop now says "no session log", in agreement with the history file.

Finding triage now creates a triage label the repo lacks before it applies it (#6984). On a repo with no `ready-for-human` label, `finding-triage apply <n> ready-for-human` posted its comment and then died at the relabel, so the finding stayed in `needs-triage` under a comment saying it was triaged, and every rerun died the same way; `ready-for-agent` and `wontfix` did too. A new `finding-triage bundle` whose state label the repo lacked could not be created. Both now create the missing label, under the repo's own name for the role, before their first other write, as they already did for the category label. A label the repo has is never changed, and a finding left half-triaged is finished by running the same `apply` again, with no second comment.

The quick-implementation hook now returns at once, without decoding its payload, on a call that does not name `orch-quick-implement`, so other Skill calls on Claude Code, and most model calls and file reads on Antigravity, no longer pay for a JSON parse (#6999). On Antigravity, a read of the plugin's `orch-quick-implement/SKILL.md` through a symlink whose path does not name the skill may no longer lift the edit guard: the guard then stays armed, and its refusal names the absolute path whose read lifts it. A read through a symlinked plugin root still lifts it. The rule that a JSON `\u` escape can spell any name, so a payload holding one is always parsed, is now stated once, in the hooks' shared core module, and the Bash hook, the grilling hook, the edit guard and the paste guard use it with no change in what they decide.

The docs linter's rules now share one answer for a file they could not read (#7002). A missing file is reported as `<path>: missing`, and an unreadable one as `<path>: could not be read, so <what> is unchecked`. A few rules keep their own answer: the side checkout rule, for one, reads a missing or unreadable `GLOSSARY.md` as one with no entries, and the CHANGELOG rule's line for a missing `CHANGELOG.md` also names the entry it lacks. Before, many rules read such a file as an empty one and reported headings, steps or tokens it lacks, and three rules over `docs/host-capabilities.md` reported nothing, so an unchecked file passed. A rule that compares files with each other reports only the files it could not read. What the linter reports when it can read every file does not change.

## 7.15.24

The dashboard reads an autopilot's session history again only once the file has changed (#6992). Before, every open page made the server read each history in full, and work out its done flows and its titles, every 10 seconds, although a history changes only when a session ends. The server now keeps what each volume's history told until the file's size or modification time changes, and forgets it when the volume is gone. What the page shows does not change.

## 7.15.23

A failed `ticket-worktree add` no longer says it removed the ticket branch when git refused to (#6986). When git refuses to take the new ticket worktree or its branch back out, the message now says what is still there, gives git's reason and names the commands that clear it, so the add can be run again. Nothing is removed with force. When everything was taken back out, the message is the same as before.

A base branch that runs no CI of its own no longer costs 20 GitHub requests each time the watcher or `orch.sh review base-ci` reads its CI (#6990). One request now first tells which of the base's 20 newest commits have any check, and only those commits have their checks read, so such a base costs one request a reading. Commits without checks between checked ones, such as release commits, are passed without a request each too. A base whose newest commit can be judged at once costs two requests instead of one. Every verdict, message and exit code stays as it was.

A waiting `verification run` call reads whether its runner is still alive at most about once a second, plus once when its block is spent, instead of at every poll interval (#6991). On a machine with no `/proc` (macOS) each of those reads starts a `ps`, so a waiting call now starts about one a second instead of five. A finished run is delivered as quickly as before; a runner that died leaving no status is noticed up to about a second later, and is never reported as still running.

## 7.15.22

`orch.sh state set` checks the value against the key it is stored under before it writes (#6978). `issue` and `budget` take a plain number of 1 or more, or `null`, and `flake_rerun_used` takes `true` or `false`. Any other value is refused with `state set <key> wants <shape>, got: <value>`, and `state.json` is left as it was. A mistyped value used to be stored as text: `state set budget three` made the review loop run the default 5 iterations without a message, and `state set issue '#12'` let the flow leave the spec phase and die later.

`spec-review begin`, the first step of a standalone spec review, makes every check before it writes anything (#6979). It adds the plugin's git exclude lines before it writes under `.orchestrator/`, so a review in a clone where no flow was initialised no longer shows its files as untracked or lets `git add -A` pick them up. It refuses a round whose apply died, with or without `--carry`: before, it deleted the saved answer, the record of the GitHub writes that landed and the changelog, and exited 0. The message names what landed, the command that resumes the round and how to drop it. An unfinished round whose writes landed but that has no saved answer to resume from still starts over, now with a warning naming what landed. Every other round is reset as before, and a flow's `spec round-dir` and redo do not change.

On the dashboard, one autopilot's odd text no longer takes the page away for every autopilot (#6980). A blocker or a ticket whose number has more than nine digits is shown as text with no link; one with more than 4300 digits made every read of the page's data fail. A word the page does not know shows its place's fallback text ("at work", "left out", "not started" and so on) even where every JavaScript object has a member of that name, such as `valueOf` or `constructor`; before, such a word showed a function's source text, or as the state of a merge queue's work kept the page from being drawn. The page's script now has a test that runs it in `node`, skipped where there is none.

An empty bullet in a record (`-` alone on its line) no longer becomes a known item reading `-` in the file the reviewers read (#6981). It is left out, and the bullets around it are unchanged. A bullet whose text starts on its next, indented line now reads as one item holding that text, where before the dash and the text became separate items, and one whose next-line text is `None.` counts as nothing. Both `review-pass known-items` and `review known-items` read records this way.

`redo review` on a flow still at the review phase whose loop ended ready now says so (#6982): the loop ended ready, not in a bounded stop, redo is only for a loop that stopped, and `orch.sh review ready` finishes the flow, though it refuses while the PR's checks have failed or cannot be read. Before, it died with `review_terminal answered something redo does not know: ready`, which read as a bug in the plugin and named no next step. It still refuses, and still changes nothing. The flow skill's Redo section lists this refusal, and `orch.sh help` says that `redo review` needs a loop that ended in a bounded stop.

A PR's failed or cancelled check with no name now counts as failed, as one with a name does (#6983). Before, a PR whose only failed check had no name read as green: the merge queue merged it or took it into a merge batch, no CI stop was made for it, `review ci` printed `green`, and `pr ready` and `review ready` let it through. A CI stop, the merge queue's reasons, `review ci`, `review base-ci`, `doctor` and the refusals of `pr ready` and `review ready` now name such a check as "a check with no name".

## 7.15.21

Handoff validation refuses a handoff that holds a required section's heading more than once, with the line `FAIL repeated section: ## <heading>` (#6976). Such a handoff passed, so the flow moved on and the next phase's session was refused by `handoff section`, after the session that wrote the handoff was over. The rule covers a plan's `## Autopilot` block too, where that block is required: two blocks were accepted when `Rounds` stood in one and `Budget` in the other. `phase advance`, `handoff validate`, `handoff post`, `autopilot start` and `doctor --flow` all follow it. A heading inside a code fence is not counted, and a heading validation does not require may still repeat.

## 7.15.20

In the tests of `finding-triage apply`, the seven parameters that hold a triage outcome are named `triage_outcome` (#6955). They were named `outcome`, the name of a test helper the module imports, which section 3 of the coding standards forbids. Every test keeps its name, its cases and what it asserts. The change is test-only: nothing the plugin does changes.

One statement in the 7.15.18 release note was wrong and is corrected in place (#6958). The note on #6941 said that a failed check whose name is empty or only whitespace is called "a check with no name" in a CI stop and in the merge queue's reasons. Both call it so only when the name is only whitespace, and leave out a failed check whose name is empty. The merge queue's reasons also call a pending check so, whether its name is empty or only whitespace. The issue of a base breakage and a base notice call a failed check so in both cases, as the note said. No behaviour changes.

The git adapter's tests build one repository fewer: the case of a reflog's tips
for an ordinary ref name is now a row of the test over the line-break ref names,
on the shared fixture `clone_tracked`, which makes both kinds of ref once for the
file. No behaviour changes.

In the watcher, the calls that close a duplicate base breakage issue and the one that takes the label off a withdrawn merge approval now each have a statement of their own, with a comment that says what they write (#6961). Before, each stood as the second half of a compound condition. What the watcher does, says and shows does not change.

## 7.15.19

The failing commit by which the watcher judges a base breakage carries the accepted reruns it was chosen by, and whether an Actions run counts as rerun is asked of the run and its checks everywhere (#6943). It bundles #6922 and #6923. What the watcher reruns, waits for, prints, records and files does not change.

## 7.15.18

A usage pause file that cannot be read no longer stops the watcher's tick from reading the `needs-human` issues for the status file, a read that a usage pause does not hold (#6885). Nor does the tick say any more that the status file keeps its last `needs-human` issues because of a pause file that read does not need: the usage pause's, an early pause's while the GitHub limit pause holds, or the graphql pool's early pause's while the core pool's holds. It still names a file it cannot read where it needs it. The rule on which pauses hold this read and the merge queue's looks between two ticks now stands in one predicate.

Section 3 of the coding standards is narrowed to the functions a variable's own file defines at file level or imports, the only ones a variable can shadow (#6940). It bundles #6886 and #6933. The section forbade the name of "a function defined at file level" without saying in which file, and gave `now` as an example, so a local `now` was reported where nothing was shadowed. `now` is now the example of a free name, in any file that neither imports it nor defines its own at file level. The exception for a pytest fixture's name covers a file that imports the fixture too. No variable is renamed and no command behaves differently.

What the watcher posts to GitHub shows a session log's path and a check with no name correctly (#6941). Every stop comment that names the session log now shows its path as inline code, so a checkout path with underscores, asterisks or backticks in it is no longer read as markdown (#6924). A failed check whose name is empty or only whitespace is called "a check with no name" in the issue of a base breakage, its title included, and in a base notice. A CI stop and the merge queue's reasons call a failed check so only when its name is only whitespace, and leave out one whose name is empty. The merge queue's reasons also call a pending check so, whether its name is empty or only whitespace; they said "one with no name" before (#6927). The watcher's own log lines keep the plain path, and a check that has a name is shown as before.

A branch whose name holds Unicode whitespace that git allows, such as a no-break space or U+2028, is read whole in two more places (#6942). It bundles #6869, #6870 and #6871. The reflog of a branch whose name holds U+0085, U+2028 or U+2029 no longer reads as empty, so the CI wait counts its grace from the push and base sync knows every tip this clone has seen. The watcher recognises the issue it filed for the breakage of a base branch whose name holds any such whitespace: it files no second one, merges the fix while the base fails, and starts autopilot on the issue with that base recorded. Issues already open are recognised too, and every other branch name reads as before.

In the merge queue's steps, each call that pushes a merge batch's branch, opens its PR, gives a batch up or deletes a leftover batch branch now has a statement of its own, with a comment that says what it writes (#6944). Before, some stood as the second half of a compound condition, and one hid behind a helper whose name only asked whether the base waits. It bundles #6892 and #6932. What the watcher does, says and shows does not change.

The docstrings of the Python package say truthfully where it departs from the bash it replaced (#6945). Those of the branch, ticket, ticket-worktree, review, init, doctor, issue and spec nouns now point to the functions that state how the working tree is read, how a git failure is worded and how a done flow is archived, and `side-checkout add`'s name its longer message for a failed `git worktree add`. It bundles #6909, #6910 and #6911. Only docstring text changes: no behaviour or message does.

Two notes in the queue status module say which title a PR record holds, and why (#6946). The docstring of `_work_item` says that each PR has the newest title known of it by its number, as the one in the subject may be missing or older. A comment in `_unapproved_read` says that its `FlowPr` holds the issue's title in place of the PR's on purpose, as that list shows the issue's title. Only a docstring and a comment changed; behaviour does not change.

Three names in the code the watcher's tick runs say what they hold: the check of whether an approval record is of the PR's head or may yet be moved there, the answer of the tick's merge queue part, and the merge queue's status where the status file stands beside it (#6947). It bundles #6887, #6888 and #6936. What the watcher does, writes, logs and shows does not change.

The docs say who chooses the review loop's budget in every kind of flow (#6948). The Review section of how-it-works and the `orch-review` skill's description and opening paragraph now name the human in an interactive flow, and in an autopilot flow the plan for the first loop and the driver for a further one. One named only the human, and two left out the driver. The skill's opening also says that a budget the human's reply names wins. It bundles #6913 and #6914. How a budget is chosen does not change.

The module map and the ticket worktree module's docstring name the verbs that reach the helpers for a ticket's saved report: the ticket noun's report, reset, retire and reclaim (#6949). It bundles #6876 and #6877. The ticket tests take a saved report's location from the shared test helpers. Nothing `orch.sh` does or prints changes.

Three helpers of the lens bench and merge batch tests read plainly (#6950). The real `mkdtemp` is saved in a local above its stand-in, the one test that used the class `Asked` holds its reasons and the numbers asked about itself, and the helper that leaves no PR out is named `no_reason`. It bundles #6878, #6891 and #6893. Every test keeps its name, its cases and what it asserts. The change is test-only: nothing the plugin does changes.

## 7.15.17

The issue tracker doc introduces its pull request recipes as "these recipes" (#6865). It called them the `gh pr` equivalents, which is not true of the recipe that lists external PRs for triage, a `gh api` call. The recipes are unchanged.

In the tests of the watcher's tick, one test over two `orch:done` issues takes the place of the two that covered an unreadable listing of the open PRs (#6883). It asserts what both did, for a failed call and for a malformed line: a warning for each issue, neither issue's labels changed, and the listing made once. Test-only; no behaviour change.

## 7.15.16

The helpers of the watcher's merge batches are named for what they do, answer or start, the rule for a base branch's tip that cannot be read stands in one helper, and combining a batch returns why each PR it did not take is left out (#6848). It bundles #6816, #6817, #6818, #6820, #6826 and #6838. What the watcher does, says and shows does not change.

## 7.15.15

The watcher's comments show text from outside as it is, and their next steps stay readable (#6860). A check name, a branch name, GitHub's reason for refusing a merge, a failed step's reason and a session's final reply now stand in a stop comment or a merge batch's give-up comment as inline code. Before, a check named `@octocat/build` mentioned that user, and a name with markdown in it was shown changed. When a question, a re-entry text, a list of dropped intents or a `sync-fail` reason leaves a code fence open, the fence is closed before the plugin's own lines, which GitHub used to show as code. A stop reason that begins with a code fence now starts on a line of its own, so its code is shown as code. The same quoted reasons appear in the watcher's log.

## 7.15.14

The docs and one warning of the merge queue say what it does (#6804, #6806, #6825, #6844). The warning for a wait file of a batch's rerun that cannot be written now names what is lost: the rerun's new wait limit, the note that an Actions run's rerun was accepted, or the status file's word that a rerun is waited for. It said that the PR waits with no limit, which is not true of these files. The glossary and how-it-works say that an approval label added by hand may also be recorded by the merge queue's run between two ticks, so a push after that is not covered, and `orch.sh help` that the tick's label check does not run before the claims for the merge of a merge batch. What the merge queue does is unchanged.

## 7.15.13

The watcher files no `base-broken` issue while a rerun of a base's failed jobs that GitHub accepted has yet to show (#6819). GitHub can take longer than one tick to show an accepted rerun. The next tick then asked for the same run again, took GitHub's refusal for "could not be rerun" and filed the issue, and with `base-breakage` at `fix` a flow started on it. The watcher now keeps when GitHub accepted each rerun, in `.orchestrator/autopilot/base-reruns` in the main checkout. Such a rerun counts as the failing stretch's one rerun at once, so neither its run nor a newer failing commit is asked for another, and it is waited for until an hour after it was accepted. If GitHub still shows none by then, the issue is filed and says so. Losing the file costs no more than an early issue, as before.

The CI of a base commit is answered by a `CommitVerdict`, which says by name whether the commit can be judged, is green or is failing (#6670). It replaces `failed_checks`, whose optional list read an unjudged commit as green under `if not failed`. Behaviour does not change.

## 7.15.12

The Python package's docstrings state truthfully where the package departs from the bash it replaced (#6854). Nine test modules, the breakdown save point, the ticket parser and the side checkout's docstrings claimed more parity with bash than they had. Departures of shared behaviour, such as how a `gh` or git failure's reason is worded, are now each written once, on the function or module whose code makes them, and callers point there. Only docstring text changes; behaviour does not.

## 7.15.11

The code by which the watcher's status file keeps the merge queue is easier to follow (#6850). One record, `FlowPr`, says which PR of a flow is meant, in place of three that carried the same fields, one of which had the name of an unrelated record. One function writes a PR's entry in each of the file's lists, and what the file takes in as the merge queue starts its steps is a short list of named steps. What the watcher does and writes does not change.

## 7.15.10

`ticket reclaim` no longer closes an open ticket whose work was discarded (#6761). When a ticket's merge conflict could not be resolved, `ticket-worktree remove <n> --unmerged` deleted its branch but left its saved report, so a session that died before the rebuild made the next `ticket reclaim` read the ticket as landed. The command now drops the saved report before it deletes an unmerged branch, and the ticket stays open to be rebuilt. If the report cannot be removed, the command stops with the worktree and branch in place. A merged ticket's report is kept, and so is the report when the removal is refused.

## 7.15.9

The watcher's merge queue code shows its writes and decisions where they happen (#6847). The queue part returns what it leaves to look at between two ticks instead of changing its caller's record, one test decides for `autopilot tick` and `autopilot tick --queue` alike whether a pause holds those looks, and an approval read alone is judged once. PRs are merged, synced and set aside as before, but for three edges. A base branch yet to settle after a merge is still looked at where an early GitHub pause held the merge queue but was over by the tick's end. `autopilot tick --queue` no longer fails on a usage pause file it cannot read, nor, while a GitHub limit pause holds, on a bad `github-reserve` or an early pause file it cannot read. And at its end a tick leaves a GitHub limit pause file that has passed, or that names a time more than an hour ahead, for the next check to remove or cut.

## 7.15.8

The docstring of `ci_counted_scopes` no longer calls itself the one owner of which checks count for a PR (#6796). It names `ci_look_counted`, which applies the same rule to a look that already holds both scopes, says a change to the rule is made in both, and gives the reason they share no helper. Behaviour does not change.

The dashboard page's code for the repo buttons and the card of the chosen repo is tidied (#6855). A repo whose autopilot and history both need an update is recognised by its states and no longer by two texts being spelled alike, one test says whether a history is known, the pause helpers are named for where their text shows, the card is given its repo, and the look of a card is declared once in the stylesheet. What the page shows and how it looks do not change.

## 7.15.7

The lens bench no longer leaves a git running when INT or TERM reaches it while it adds the snapshot's worktree or reads the lens definition (#6785). A stop that arrives while one of those gits runs is now recorded instead of raised: the bench waits for that git to end, then cleans up and exits 130 before its next step, printing no git error even when the same Ctrl-C ended git too.

The part of `branch sync` that says what stands when a sync fails, and its tests, are tidied: whether anything stands is decided in one place, the text with its rerun and the one without are built together and have names that tell them apart, and the tests share their helpers (#6845). Messages, exit codes and git calls do not change.

The code of the watcher's watch over the base branches says each thing once (#6846). A GitHub read kept for the tick, its failure included, is one class, `KeptRead`, shared by the listings of the open breakage issues and of the open PRs. The wording "the CI of <base> fails at <commit>" has one home, and the step on one base is named `watched_base_step`, so it no longer reads like the whole watch, `bases_watch`. Behaviour does not change.

The tests of the watcher's tick assert each repeated case once, name what they check, and run a change just before a call through the one shared helper, `before_first_call`, in place of three factories and two repeated classes (#6851). The change is test-only: nothing the plugin does changes.

The support code that the autopilot tests repeated is written once (#6852): the tick fixture the merge queue, batch and held pickup tests share, the helper that makes two commits conflict, and git's line on a push that was cut off. A variable in the status work tests no longer has the name of that file's helper. The change is test-only.

In the end-to-end tests of `all.sh`, the constant holding the docs linter's path is now `DOCS_LINT_PATH`, so `DOCS_LINT` names only the planted python's exit code. The verdict-line test drops its all-pass row, a run the test without a minimum version venv already makes and asserts in full, and asserts exit 1 directly. Test-only; no behaviour change.

A docstring and three code comments no longer mislead a reader (#6858). The two comments on the review budget say it is the number recorded in state, whether a human, the autopilot plan or the review loop's driver chose it. The docstring of the docs linter's `skill_md_lines` tells its empty list, for a missing SKILL.md, from its None, for one that cannot be read. The stored-total tests' `forget` test says why it lists the wait folder by hand. Only a docstring and comments changed; behaviour does not change.

The tests of `orch.sh branch sync` and of the autopilot's syncs call their helpers in place of writing the same steps out again (#6863). The branch sync tests' template of a resolved merge is built by the helper that resolves one, and a tick whose sync is refused is written in one place for the merge sync and recovery sync tests. Every test keeps its name, its cases and what it asserts. The change is test-only: no behaviour of `orch.sh` changes.

## 7.15.6

The helpers behind `side-checkout add` pass one record holding the side checkout's path, its add record and its issue, where they passed the three apart (#6853). One helper builds that record from the name, for add and for the name choice of a picked-up issue alike, and the helper that makes the worktree is now named for that action. The tests of an unfinished add plant each spoiled state through one helper. Behaviour does not change.

Two statements in the 7.10.6 release note were wrong and are corrected in place (#6857). `spec-review apply` decides a resumed retire by parsing `tickets.md` once and checking the saved `--ticket-reasons` copy once; the note counted one pass over that copy, but the code also reads it ahead of the check, on purpose, so that a missing or unreadable copy ends the run. The `branch sync --finish` fault came from a file named `HEAD` at the checkout's top level, whichever directory the command was run in; the note blamed one in the directory the command was run in, but a `HEAD` only in a subdirectory never caused it. No behaviour changes.

The merge queue's base step, the rerun of a failed merge batch and the end of its waits are each structured so that one function answers one question (#6861). What stands on a base branch is found by one function and whose turn it is chosen by another, which alone states the order of turns. The state of a failed batch's Actions runs is told by a check that writes nothing, apart from the function that asks GitHub for the reruns. Every wait on a batch PR now ends in one sweep, so all the wait files of a merged batch PR, not only some, stay until the next tick that finds it no longer open. Batches are tested, rerun, split and merged as before.

## 7.15.5

The dashboard no longer restarts the time a base branch has been held over its failing CI (#6862). The merge queue also runs between two ticks, and where it ended before it read the base's CI, as while a session has the turn, the status file said that no check failed. The next tick then found the same failure as if it were new. The status file now keeps the failed checks it last knew until the base's CI is read again, with no extra GitHub calls. So a base that turned green meanwhile can go on showing its old failed checks until then, longest with `base-breakage` at `off`. A base the watcher may just have merged into names none until it is read again, so a base whose fix was just merged shows as settling.

Every stop the watcher's tick makes now tells the status file itself, so no step can leave a stopped issue's PR in the dashboard's merge queue lists by forgetting to. The part `merge_queue` of the status file has a module of its own, `orch/queue_status.py`; the file's format does not change.

## 7.15.4

In a fork, the issue the watcher files for a base breakage lists only the fork's own PRs among those merged since the last green commit (#6724). GitHub links a commit synced from the upstream to the upstream's merged PR too, and that PR was listed as the fork's own `#<n>`, which pointed at an unrelated issue or PR, or at none. Such a PR is now left out without a warning, also when it has the same number as one of the fork's PRs. When no PR is left to list, the issue says "None: no PR of this repository merged them." In a repo that is no fork, the same PRs are listed as before.

The ticket-body write of `spec-review apply` is spelled like the writes after it, as a plain `lambda:` that reads the loop's current ticket (#6729). It bound the ticket number as a default argument, which suggested a call that runs later, though the round's write runs it at once. Behaviour does not change.

## 7.15.3

A base branch or ticket parent whose name starts or ends in non-ASCII whitespace, such as a no-break space, is read back whole from a branch's record (#6741). The record's read dropped that whitespace, so a base sync, a PR or a ticket merge could act on another branch. Spaces, tabs and line ends around a recorded value are still trimmed.

## 7.15.2

The GitHub adapter's conversion of a merged PR into the record its callers get names only the field it changes, the closing issues, and carries every other field over by name (#6723). A new merged-PR fact so needs no edit there. Behaviour does not change.

## 7.15.1

The issue tracker doc's "List external PRs for triage" recipe works again (#6667). It asked `gh pr list` for the author's role, a field that command does not offer, so it stopped with an error and listed no PR. It now reads the open PRs through `gh api` and lists every one whose author is not the repo's owner, a member or a collaborator, including authors new to GitHub, whom the old recipe left out. The doc now explains how to pin a `gh api` call to the repo and its host once, under "Conventions".

## 7.15.0

The dashboard shows the merge queue (#6772). A new section, "Merging", stands between "Running now" and "Up next". It starts with what the queue is doing on each base branch and for how long, such as "Batch of 16: waiting for CI, 2 min", so you can tell a slow queue from a stopped one; tap a batch for its PRs. The other approved PRs follow in the order the queue will take them, each with the reason if it was left out of the batch, such as a conflict with the base branch or failed checks. Then come the PRs the watcher merged in the last 24 hours, and how many finished PRs still wait for your approval, both of which open to a list of links. A PR whose issue carries `needs-human` stays under "Needs you" alone. The section is hidden while it has nothing to show, and the dashboard still changes nothing on GitHub. The watcher's status file gains the part `merge_queue` for this, also written as soon as the merge queue has run, with no extra GitHub calls. You can update an autopilot and the dashboard in any order: an older autopilot shows nothing in this section, and an older dashboard ignores the new part.

## 7.14.0

The merge queue tests and merges approved PRs together, in batches (#6774). The watcher combines the approved PRs of a base branch that are green and merge cleanly, up to 20 at a time, opens one temporary batch PR for them from the branch `orch-batch/<base>`, tests it once and merges it. Each PR in it then shows as merged on GitHub and gets a comment that links the batch PR. You still approve each PR with `orch:merge`; a batch PR needs no approval and nobody has to act on it. When a PR of the batch loses its approval, gets a new commit, is closed, or its issue is set to `needs-human` or `orch:sync` or starts to run, or when the base moves, the batch is given up and a new one is built. A batch whose checks fail has its failed GitHub Actions jobs rerun once, and is then split in halves until the PR at fault is found and set aside with its failed checks named, while the others still merge. An approved PR that conflicts with its base now gets its sync request at once, and its conflict is resolved while others are merged. The new autopilot setting `merge-batch` (`ORCH_MERGE_BATCH` in a container) is the most PRs in one batch, from 1 to 100; 1 turns batches off. A PR that changes workflow files is never part of a batch. Where a repo takes no batch PR, such as over its branch protection, the watcher closes it with the reason and merges one PR at a time into that base for 24 hours before it tries again. In this repo, a batch PR may add any number of changelog fragments.

## 7.13.1

What a killed add leaves behind is now recovered instead of waiting for you to delete it by hand (#6662). When `orch.sh side-checkout add` is killed after git made the worktree, or git fails after making it, as it does when a `post-checkout` hook fails, running the same command again finishes that side checkout, with the issue your rerun's `--issue` names. A worktree that holds uncommitted changes or untracked files, or whose status cannot be read, is refused instead, with the commands that clear it, and so is a name another run is still adding. A worktree you made by hand is refused as before, unless it stands on no branch at a path where an add was killed before it made its own. Autopilot finishes the side checkout of an issue whose pickup died while adding it, where it used to make a second one beside it. `orch.sh ticket reclaim`, which every implement phase starts with, now also discards a ticket branch left with no worktree, so a killed `ticket-worktree add` no longer blocks its ticket. It deletes the ticket's saved report before the branch, so a discard cut short is never taken for landed work.

## 7.13.0

The autopilot image also holds Python 3.9, the oldest version the plugin supports, and `scripts/test/all.sh` runs the test suite on it too (#6780). A session now sees a failure that only Python 3.9 has before it pushes, instead of leaving it to CI. In the container, `all.sh` runs the docs linter, the suite on the default Python, then the suite on the `/opt/orch-dev-3.9` venv, and its verdict names that last part `pytest-3.9`. Without that venv nothing changes. `ORCH_TEST_PYTEST_VENV_MIN` names another directory for it, and set but empty it leaves the part out. Python 3.9 is not on the image's `PATH`, and the image grows by about 117 MB. Rebuild the image to get it (`scripts/autopilot-up.py`).

## 7.12.0

The top of the dashboard is much smaller, so "Needs you" and "Running now" show as soon as the page opens (#6776). Each repo is one small button in a row that wraps, with a mark for its state, its short name and only what is not normal, such as "7 behind" or how long its watcher has not reported. Tapping a repo narrows the page to it, as before, and now opens one card with its details and the newest plugin version. The weekly usage is one line, which shows the age of its reading only when that is more than an hour.

## 7.11.2

The lens bench no longer leaves a claude process running when INT or TERM reaches it while it starts that process (#6775). A stop that arrives while the bench starts claude, waits for it or stops it is now recorded instead of raised, so the bench always holds the claude it started: it TERMs claude's process group, waits for claude and only then exits 130. As before, a TERM the system refuses is reported without waiting for claude. The helper that records stops, `stops_recorded`, moves from the autopilot module to the wakeup module, and the autopilot watch, whose behaviour does not change, and the lens bench share it.

## 7.11.1

Six tests that were merged or cut to one case are renamed so that each name says what the test checks (#6658). Four now name both halves: `test_an_edit_to_an_older_changelog_entry_adding_a_fenced_version_heading_is_spared`, `test_with_no_version_bump_a_refused_manifest_and_its_changed_version_are_still_flagged`, `test_run_starts_claude_on_the_snapshot_and_collects_each_run_s_transcript_and_map_beside_what_it_records` and `test_a_hook_call_that_returns_at_once_and_the_autopilot_session_import_load_only_what_they_need`. Two now name the one case left: `test_a_failed_state_and_labels_read_dies_with_ghs_first_line` and `test_a_pgrep_poll_is_denied_under_bypass_permissions`. Their parameters, ids and assertions are unchanged. No change in behaviour.

## 7.11.0

The merge queue finishes the PR it is working on, and merges a green PR within seconds of its CI (#6771). On each base branch, a PR that is up to date with its base now goes first, then one whose sync is going on, then the oldest issue's, so approving an older issue's PR no longer wastes the sync and CI run of the PR the queue has just synced. The fix of a failing base still goes before all of them. A tick reads all merge approvals in one listing, so its GitHub calls no longer grow with the number of approved PRs, and it reads a PR on its own again before it writes anything about it. Between two ticks, `autopilot watch` looks every 15 seconds at the PR whose turn it is, through the new `orch.sh autopilot tick --queue`, and runs the queue's part of a tick once that PR's checks have finished; with `--every` at 15 or below, or with ticks run by a scheduler, there are no such looks. After a merge, the queue syncs no PR with that base until the base has a newer commit, such as a release commit, or 30 seconds have passed. What may be merged does not change.

## 7.10.23

The verification noun's tests share or name their repeated shapes: one helper makes the refusal call both FakeGit refusal tests make, one constant names the pid text of a dead runner, and the test of a stop by any path form is named for the records it removes. The marker that skips a test where `/proc` is missing moves to the shared conftest, and the two `autopilot-up` tests that spelled it out use it. Test-only; no behaviour change.

## 7.10.22

The tests build every ticket worktree path under a `Path` root with a shared helper (#6653). The new `wt_dir` returns the path as a `Path`, and `wt_path` returns the same path as a string, so no caller wraps `wt_path`'s result back into a `Path`. The checkout tests' fixtures no longer spell a real ticket's path by hand, and their `feature_repo` is now `copied_main`, since it copies whichever template it is given. What each test checks is unchanged.

## 7.10.21

The discard rule's code says each thing once, with no change in behaviour (#6652). The work to discard is one `WorkToDiscard` record with a single `any` answer, which the flow-branch discard and `orch.sh branch create` both ask, and one helper holds the message of a failed discard step. A `branch create` test that repeated two others is gone, and the tests share one setup of an am stopped inside a rebase.

## 7.10.20

CONTRIBUTING's Develop and Layout sections say what the pytest suite holds (#6651). They name every group of checkout tests that runs on `FakeGit`, sync's refusal of a git config git cannot read, and, for the side-checkout noun and reclaim, only the refusals tests hold there; the tests that use `new_template` and `add_origin`; the one test module that compares the whole help text; and the autopilot container tests' `HOME` under `tmp_path`. The `seed` fixture's docstring cites the Develop section's exceptions as they stand.

## 7.10.19

Four of the PR listings that `orch.sh`'s pr verbs read share one helper for their failure messages, and the function that finds the last release PR no longer takes an argument it can build itself (#6645). This is an internal refactor: no message, exit code or output changes.

## 7.10.18

`review ci --no-wait` checks the very grace it goes on to wait by, rather than reading `ORCH_CI_GRACE` a second time only to check it (#6605). Nothing changes in use: a grace that is no number is refused with the same message and exit code.

## 7.10.17

In the hook entry's tests, the in-process setup of a `session_start` run (`TMPDIR`, the payload on stdin and the call of the entry's `main`) is written once, as the helper `run_session_start`, and the undecodable-payload test and the ignored-word test both call it. Both keep their names, payloads and assertions. Test-only; no behaviour change.

## 7.10.16

In the tests of the ticket noun's landing verbs, `merged`, a test helper with one caller, is inlined at that caller: the reclaim case of a reported, merged ticket now spells its `ticket merge` in its own body. No behaviour change.

## 7.10.15

`autopilot-up` no longer reads its exit status off the outcome word it prints (#6384). Inside the script, the step that ups a built project now says whether the project failed in a field of its own, so rewording a printed outcome cannot change the exit status. Every summary line and every exit status is as it was.

## 7.10.14

The issue tracker doc's three listing recipes, "List issues", "List external PRs for triage" and the wayfinder's "Frontier query", now pass `--limit 1000`, so an agent that runs "List issues" or the "Frontier query" no longer misses the rows past `gh`'s default of 30 (#6361). "List external PRs for triage" still fails as written, as it did before: `gh pr list --json` offers no `authorAssociation` field. The doc's Conventions section says once what a listing of 1000 rows means: the list may be incomplete, and the reader says so and narrows it before relying on it.

## 7.10.13

The test suite drops one duplicated test case: a root read that fails with an
empty stderr was asserted by two tests of the entry point, and one of them still
asserts it. The plugin's behaviour does not change.

## 7.10.12

Correct the review noun's docstrings, the module's and `ReviewCall`'s, on which path a helper's refusal names: a cross-noun or shared helper handed the checkout's handle names its root, and one handed the directory, or a path under it, names the directory. No behaviour changes.

## 7.10.11

The docs linter's tests share one helper for a file that turns binary and one mechanism for a file that cannot be read, and their module docstrings name every kind of assertion they make (#6650). Only test code changes.

## 7.10.10

The watcher's code for recovery syncs, base notices and `ci` stops is easier to read and change, with no change in what a tick logs, labels, claims, comments, syncs or stops, or in what `orch.sh review base-ci` prints and exits with (#6639). Each step of sync detection now says in its return value whether its claim stays held and whether the PR's wait on its recovery syncs goes on, and one function builds the set of waits from that. A PR travels with its flow issue as one record, and a base commit's CI as a record with a named commit and named checks. The rule for a PR's failed counted checks is written once. A base branch's commits, its CI and a tick's readings of it moved from the merge queue's module to the Base CI module, and what the base's CI says for a PR moved to the review noun's. Four helpers have names that say what they do. New tests pin which outcomes of a tick keep a PR's wait running and which end it.

## 7.10.9

The blocker code reads one way (#6643): both GraphQL reads of an issue's blockers take the same connection arguments, a printed blocker is always named from its whole record, and the `<n> --by N,N,...` grammar that `issue` and `ticket` share has one home. No output, message, usage line or exit code of `orch.sh` changes.

## 7.10.8

The tests of `orch.sh autopilot tick` share one set of helpers. The fake-git and the real-repository tick fixtures run one setup step, any tick fixture can write the record of a tick that is gone and list a folder's files, one `changing` serves both kinds of test, and the fixtures seed a base branch's commit chain by the package's own `BASE_COMMITS`. Two parameters no caller passed are gone, and so is one real-repository test whose behaviour a cheaper test already asserts. Test-only; no behaviour change.

## 7.10.7

The merge queue's steps are easier to read and to change (#6638). They move out of the autopilot module into a Merge step module, `orch.merge_step`, built on a new Tick step module, `orch.tick_step`, that holds the helpers every kind of step of the watcher's tick shares. Setting a PR aside now answers as every other step does, whether the claim stays held; the function that starts a wait says so in its name; and each case of the upkeep of a merge approval that posts a comment is a method of its own. Nothing the watcher does, reads, writes or prints changes.

## 7.10.6

The tests of `orch.sh branch sync` and of the merge queue's sync no longer repeat four pieces of setup (#6637). One helper makes the branch and origin's base clash, one reads a remote's tip of a branch, a resolved merge of origin's copy of the branch is copied from a template built once per module, and one git adapter in the shared `conftest.py` takes a case's hooks for pushes and config writes. Every test keeps its name, its cases and the values it asserts. The change is test-only: no behaviour of `orch.sh` changes.

Seven review findings in the watcher's tick, session history and dashboard code are fixed (#6640). The start time the dashboard shows for an issue the watcher has just picked up is now the one its claim on origin records; before, the two could differ by a second. A session that has started and then cannot be waited for now ends its run as exit code 1, where it counted as 0. The rest changes nothing you see: a claim's fields, the pair of GitHub rate-limit pools and the check of a history line's title and result are each stated once in the code.

An issue of another repository is no longer mistaken for this repo's issue of the same number when a merged PR closes it (#6642). Before, a merged PR whose body closed `other-owner/other-repo#40` read as closing this repo's own #40, and when that PR was #40's recorded PR or came from its `orch/40-` branch, the watcher closed #40 as completed. Such a reference is now left out, without a warning; the PR's references to this repo's own issues still count, also after a rename on GitHub or where `origin` is written in another letter case. `orch.sh doctor` no longer warns about gh's default repo when it differs from the repo only in letter case. `ticket block` and `ticket unblock` now refuse an issue that is no ticket with "#<n> is not a sub-issue of an issue of this repo, so it is no ticket of a breakdown", which also holds for a sub-issue of another repository's issue.

The gh adapter's six single-record reads that pad a short answer with empty fields now share one private helper, and the comment URL parser no longer splits the merge refusal's rule (#6644). No command behaves differently.

Test-only. The tests of the gh adapter, of its fake and of the `pr` noun now state once each sentence, refusal and case that five review findings named as repeated. The PR limit warning's sentence and the refusal of a listing that does not parse are written once, in the shared `conftest.py`, and `assert_listing_unparsed` takes the read as a callable, so an adapter read and a parser call assert the refusal the same way. The issue-list limit of the open PR body and mergeability listings is asserted by the parametrized limit-warning test alone. The second-issue-line case of `pr update` is a row of the test holding the other refused openings, and the restart test of `pr open` also asserts that the recorded PR is read once and no open PRs are listed. No behaviour change.

`spec-review apply` decides a resumed retire by parsing `tickets.md` once and checking the saved `--ticket-reasons` copy once, and writes each group of blocking edges through a small named function (#6647). Its module docstring now says what a resume whose retire is already logged needs, and when it dies. Nothing the command prints, checks or writes changes.

The tests of the spec review's `apply --tickets` and of its `wait` no longer write out again what a helper already does. The dead-apply helper takes the `--tickets` answer, each reset row names its command, the wait folder's path and its listing are shared by every test module, and one fixture takes the labels of the write `applied.log` misses. Test-only, with no behaviour change: no test is added, removed or renamed.

Four clean-ups in the docs linter's own code, with no change to what it reports (#6649). The capabilities rules import `Tuple` again, so a type checker or `typing.get_type_hints` no longer finds an undefined name in the fallback rule's signature. The check for a skill marked "Claude Code only." has one form, taking a file's lines. `uses_orch` searches a file's lines with the same pattern as the commands rule. The agent-settings and orch.sh resolution scans read the `SKILL.md` beside a skill file through one shared reader.

Five git reads answer right in a repository that holds an unusual name (#6654). Beside a file named like the revision, git refused the argument as ambiguous. Now `branch sync --finish`, run in a checkout whose top level holds a file named `HEAD`, finds the branch's merge instead of dying with `no merge commit on the first-parent chain`; finding triage, in a repository holding a file at the path `refs/remotes/origin/<default branch>`, names the commit that touched a finding's lines instead of the newest one that touched the file; and the docs linter's changelog fragment rule and the lens bench read a file at a revision beside a file named `<revision>:<path>`. A name ending in non-ASCII whitespace, such as a no-break space, is now read whole from origin/HEAD and from git config, so the default branch, `orchestrator.base` and a branch's upstream no longer read as another branch. A config value padded by spaces or tabs is trimmed as before, but one padded by non-ASCII whitespace now keeps it, so a numeric or route setting typed with a trailing no-break space is refused or ignored where it was taken before. For a path absent at a revision, git's error line, which the lens bench prints, now reads `fatal: bad revision '<revision>:<path>'` instead of `fatal: path '<path>' does not exist in '<revision>'`, still with status 128.

Test-only change with no behaviour change: six small faults in the shared real-repository test helpers and the tests that use them are fixed (#6655). `wrapped_git`'s script-line parameter is named for what it holds, the two fetching rows of the git adapter's pathless-operation test fetch into a private copy instead of a shared clone, raw appends to a test repository's config go through one helper, a copied worktree's `.git` pointer is parsed in one place, and an unused parameter and a redundant origin are gone.

The coding standards' rule against a variable named after a file-level helper now covers parameters outright and makes one exception (#6657): in a pytest fixture's own file, a variable may take the fixture's name when it holds what the fixture gives. The variables that still broke the rule are renamed. No command behaves differently.

Tidy the autopilot container tests: the three tests that seed a failing clone say why at the line that seeds it, the marked-clone refusal test builds its marked clone by hand and runs one start, one `marked` helper builds that clone for it and the marker reuse test, and one `reused_with_host_id` helper builds the reused clone with a host-id file for the four tests that need one. No behaviour change.

The docstrings of the side-checkout verbs and of the pr, breakdown, autopilot,
Standing and spec-review modules name departures from bash they had left out,
count what they list, and set apart what bash never had; nine test modules'
docstrings follow. Docstring text only: no behaviour changes.

Doc, docstring and comment passages that six findings showed to be stale or incomplete now say what the code does (#6661); nothing the code does changes. How it works and the autopilot container module's docstring say that a clone URL refused as `REPO` gets a line naming the value to set only where one can be named, and the accepted form otherwise, as for a URL with a query, a fragment or an `@` in its path (#6334). The dispatch module's docstring, and with it the git adapter's module docstring, claim only that no top-level operation looks up a top level the run already knows, the working-tree state's own read aside, and say that an explicit read of it still runs git (#6389). The state key table's comment on `budget` names both ways it stops being null: the review loop asks a human for one, or `autopilot run` records the plan's before a first-loop review session (#6498). Step 7 of the implement phase names the issue among the values `phase advance` checks are recorded, and its refusal while the spec issue has an open ticket or its tickets cannot be read (#6505), and the phase module's docstring names the same ticket condition (#6506). The section comments of three test modules name what their sections test, usage lines or `ticket-worktree list`, and no longer the dispatch (#6513).

Two release notes said more than the plugin does, and are now corrected in place (#6663). The 7.5.44 note said that `ticket merge` over a stopped `git am` gives git's own reason: that holds only when the am left the working tree clean, and over one that left conflicts or edits its clean-tree check still refuses first. The 7.6.1 note said that the next base sync pushes a fix whose push was rejected because the branch moved: that holds on a branch the plugin made, and on any other, which `/orchestrator:sync` refuses, you land the fix by hand. No behaviour changed.

The breakdown save point names its two states, published and partial, once, as an enum the breakdown noun compares against, so a mistyped state fails instead of reading as no save point (#6665). The breakdown noun's tests seed a save point on disk through one helper. No command prints, writes or exits differently.

## 7.10.5

The lines-fate tests' `history` fixture calls the local that holds each commit's fast-import mark `marks`, where it was called `sha`, and its docstring says that the returned mapping of names to SHAs is made from it. Test-only change; no behaviour change.

## 7.10.4

Separate `from pathlib import Path` from the `__future__` import by a blank line in the planning allowlist's and the status noun's test modules, as every other module does. Test-only, with no behaviour change.

## 7.10.3

The markdown module's two plain section-reader tests are now parametrized: the `section_spans` table takes the heading as a parameter and holds the level-one heading case as a row, and the test of the difference kept between `section_spans` and `section_body` is a table of one row. Every case keeps its input and its expected answer. Test-only; no behaviour change.

## 7.10.2

An issue filed by `orch.sh review file` or `orch.sh audit file` no longer shows the plugin's own lines as code when the text before them leaves a code fence open (#6349). Both commands now close such a fence with a matching line before they write the severity, location, PR, audited commit or next field. An audit field that begins with a code block gets its label alone on a line and the block below it, so the block shows as written. A body with no open fence, and no field beginning with one, is unchanged, and issues already filed stay as they are.

## 7.10.1

A failed `orch.sh branch sync` now says what the branch holds (#6636). A rerun over merges an earlier sync could not push names them and says "not pushed" when a fetch fails, the working tree is dirty, the branch was rewritten on its remote or git cannot compare the two, instead of "nothing was synced". Under `--finish`, the same failures say that the resolved merge stands, named by its source while the remote lacks it. A base merge git could not start where nothing stands now ends "nothing was synced". Exit codes, the `took in` lines and the conflict lines are unchanged.

## 7.10.0

The watcher notices when a base branch's CI breaks, reruns it once, and files one issue when that does not help (#6522). It watches the configured base branch, the base of every open PR from a flow's branch and the base of every open `base-broken` issue. When one fails, the tick reruns the failed GitHub Actions jobs of its newest failing commit, once per failing stretch, so a flaky failure clears itself and the merge queue goes on. A base commit that is being rerun counts as failing until the rerun has finished, also for the merge queue and `orch.sh review base-ci`. When the rerun fails too, takes more than an hour or cannot be made, the watcher files an issue labelled `base-broken` that @mentions you. It names the failed checks, the first failing commit and the last green one, lists the PRs merged in between, and quotes the end of the log as evidence, not as instructions. There is at most one such open issue per base branch. The new setting `base-breakage` (`ORCH_BASE_BREAKAGE` in the container) is `file` by default; `fix` also adds `orch:spec`, so that autopilot starts on the fix at once, and `off` reruns and files nothing. Under `file`, add `orch:spec` yourself to start the fix. The fix goes before all other autopilot work, with 1 spec review round and a review budget of 3, and forks from the broken base. Its PR is not held by the failing base: it is synced and reviewed, and once you approve it the merge queue merges it when its own CI is green. The issue closes when its PR has merged, or when the base is green and no work has started; when work has started, it gets `needs-human` and asks you once whether to go on, which `/orchestrator:questions` lists. Close the issue yourself to handle the breakage by hand: nothing more is rerun or filed for that base until it has been green again. The comment on a red PR whose base fails too now links the issue. Rerunning needs a watcher token with actions read/write; without it the breakage is still reported, and the issue says why there was no rerun.

## 7.9.0

The watcher tells a CI failure that came from the base branch from a PR's own, and brings PRs back after a broken base by itself (#6521). With `auto-sync` on, each tick now looks at the CI of finished autopilot PRs and of their base branch. While the base fails, a PR that conflicts with it gets no automatic sync request, so the breakage is not copied into it, and a red PR gets one comment per head commit saying that the base is failing too; a sync you ask for still runs. Once the base no longer fails, the watcher syncs each red PR, at most one per base branch and tick, without starting a session unless the sync conflicts, and syncs it again when its checks ran on a base commit that turned out broken. A PR that still fails on a base that does not has a failure of its own: its issue gets `needs-human` and a stop comment naming the failed checks, at most once per head commit. A sync that is refused, or does not get through for an hour, stops for you too. `/orchestrator:questions` lists both kinds of stop, and `orch.sh autopilot merge` clears them. PRs approved for merging stay with the merge queue. A review phase now waits while both its PR and the base fail, whatever `auto-sync` is set to. A review loop that ends on a failure inherited from the base asks nothing and spends no flake rerun; the watcher starts the next loop once the base or the PR no longer fails, and only the third stop in a row asks you. The new `orch.sh review base-ci` prints what the base's CI says for a flow's PR. The dashboard names CI as the reason a held review waits.

## 7.8.0

A read-only dashboard page shows every autopilot container on a machine (#6569). From top to bottom: whether each watcher reports, its limit pauses and how many releases it is behind; the weekly Claude usage; what needs you, linked to its comment on GitHub; what runs, with its stages, tickets and last steps; what comes next and why it has not started; what became done in the last 24 hours; and typical times per stage. It works on a phone, narrows to one repo and refreshes itself. It is off until you copy `docker/dashboard.env.example` to `docker/dashboard.env` and run `scripts/autopilot-up.py`, which then brings it up after the autopilots, or alone with `scripts/autopilot-up.py dashboard`. It runs in a small container of its own with the autopilots' volumes mounted read-only, holds no token and listens on the machine's loopback address only. It has no login: whoever reaches it can read issue titles and the sessions' last steps. The docs give the `tailscale serve` command that opens it to your other devices. An autopilot may no longer be named `dashboard` or `orch-dashboard`: rename its `docker/.env.dashboard` or `docker/.env.orch-dashboard`. For the page, each watcher now writes two files into its clone's `.orchestrator/autopilot/`, dashboard or not: `status.json` on every tick, and `history.jsonl` with a line per ended session, kept for a year and first filled from the session logs still there. Update an autopilot to have it write them; until then the page says it needs an update.

## 7.7.0

The watcher can merge the PRs you approve, one at a time per base branch, each re-tested on the latest base (#6520). Approve a finished autopilot flow's PR by adding the `orch:merge` label to it, with `orch.sh autopilot merge (<n>... | --all)`, or with the new `/orchestrator:merge`, which lists the candidates and asks once; `orch.sh autopilot merge-candidates` only lists them. The watcher syncs each approved PR with its base, waits for CI on the result, and merges exactly the commit that was tested, with a merge commit. A conflict goes to a sync session, and a dropped intent still waits for you. A PR that fails CI, has no checks, waits too long, cannot be synced, is blocked by the base branch's protection or is refused by GitHub is set aside: its issue gets `needs-human` and a stop comment, which `/orchestrator:questions` lists, and the queue goes on with the next PR. While the base branch's own CI fails, that base's queue waits. An approval counts only from someone with write access and covers one commit, recorded in a comment on the PR, plus the watcher's own syncs: other commits pushed later withdraw it, with a comment listing them. A push between a label added by hand and the next tick is approved too; the command has no such gap. Remove the label to withdraw an approval. Without the label nothing is merged. Automatic sync requests now skip approved PRs. `orch.sh branch sync` now exits 4, not 1, when it cannot reach the remote, and a push that got no answer but did land counts as a success. Merging needs a watcher token with contents read/write, and workflows read/write for a PR that changes workflow files.

## 7.6.1

A base sync recovers when someone else has pushed to the PR branch (#6519). Before, the sync's push was rejected and every rerun was rejected the same way, so an autopilot issue stayed at `needs-human` until someone merged the two histories by hand. `orch.sh branch sync` now first takes in the commits the branch's own remote has and the checkout lacks, by a fast-forward when the checkout is only behind and a merge otherwise, then merges the base as before. It prints a line such as `took in 2 commits from origin/<branch>`, again on a rerun while that merge is not pushed. A conflict with the remote's copy exits 3 and goes to the resolver as a base conflict does; where both sides cannot be kept, the remote's copy wins and the dropped change is reported. `branch sync --finish` finishes such a merge and goes on with the rest of the sync, and it now fetches the PR branch, though never the base after a base conflict. A push rejected because the branch moved during the sync is retried up to 3 times. A branch rewritten on its remote stops the sync, with both ways to settle it in the message. The plugin never force-pushes. In the review loop and a standalone review pass, a fix whose push is rejected because the branch moved keeps its commit and is reported as not pushed: the next base sync pushes it, or, on a branch the plugin did not make, which `/orchestrator:sync` refuses, you land it by hand. An issue already stuck on a rejected push recovers with `orch.sh autopilot resume <issue>`.

## 7.6.0

Autopilot now waits for an issue's blockers (#6536). An issue that GitHub shows as blocked by an open issue can be sent to autopilot: the watcher starts none of its phases until the last blocker closes, for whatever reason, then picks it up by itself. A waiting issue takes no place under the cap. Sync requests and sessions already running are not held. `autopilot start` names what the issue waits for and refuses issues that wait for each other, and `autopilot candidates` ends a blocked issue's line with its open blockers. New verbs: `issue block` and `issue unblock` add and remove blockers, `issue blockers` lists them with the merged PRs that closed them, `issue titles` lists the open issues, and `issue fetch --trusted` refuses an issue that is untrusted or whose trust cannot be checked. The planning interview looks for issues that should land before or after the plan and asks before it records one. Quick autopilot plans a blocked issue at once, may mark its own issue as blocked by one its work depends on, and lists each blocker it added with the reason. Round 1 of a flow's spec review proposes the edits that follow from what the closed blockers changed, cited in the batch file with a `@@ blocker` line. Starting a flow by hand on a blocked issue asks first.

## 7.5.44

A `git am` that a dead session left stopped no longer blocks a restarted phase (#6233). git keeps a stopped am in the same folder as one kind of rebase, and the plugin took it for a rebase and ran `git rebase --abort`, which git refuses, on every rerun. `ticket reclaim`, `branch create` and `review resume` now discard the am, uncommitted edits in the way of its abort included, put the branch back at the tip it had before it, and go on. An am that left the working tree clean counts as work to discard, so `branch create` still refuses over one on a branch that is not the flow's. `ticket-worktree remove --unmerged` ends an am before it removes the worktree. In an interactive flow's main checkout, the commands printed for you name `am --abort` for an am. `ticket merge` over a stopped am that left the working tree clean gives git's own reason and no longer says a rebase was left in progress; over one that left the tree dirty, its clean-tree check still refuses first.

## 7.5.43

Thirty-one test cases that check an outcome git's own semantics play no part in now run on `FakeGit`, the git adapter's in-memory fake, instead of building or copying a real repository: five of `branch sync`'s refusals and two of `branch base-sha`'s, each decided before any fetch or merge, the busy-checkout refusal's flow and branch signals, `review resume`'s refusals of a loop that is not pending or interrupted with its mid-redo rerun, `next` and `terminate`, and five `ticket` and `ticket-worktree` cases. Each asserts the same exit code and output as before. Nine test modules' docstrings and two passages of CONTRIBUTING.md now name only cases that exist, each on the side of the split it runs on. No behaviour of `orch.sh` changes.

## 7.5.42

`orch.sh help`, one usage line and the docs beside them now say what five verbs do (#6293); no verb behaves differently. `spec-review check`'s usage line, in the help text and in its usage refusals, names `--unattended`, alone or with `--tickets`. `finding-triage apply` is called finding triage's write on one finding, with `bundle` its other write. `autopilot tick`'s entry gives the real pickup order (sync requests first, then the phase furthest along, oldest first within each) and says a sync request may be claimed beyond the cap, into the sync slots. `branch sync`, with or without `--finish`, is said to push only when the branch tracks its own name, in the help text, the how-it-works doc, the resolver's brief and the sync skill. `review terminal`'s entry lists `unreadable` and says the verb exits non-zero on every word but `ready` and `stop`.

## 7.5.41

Three out-of-scope records state counts and places that match the repo again. The record on the duplicated "phase names what runs next" explanation names the glossary's Phase and Redo entries and the flow skill's **Redo** section, and says the Redo command's doc is now a pointer to that section. The record on bundling the PR, spec issue and base SHA says that, in the review loop, only the fixer prompt and each review record's header carry all three. The record on a helper for the "could not read GitHub" verdict names all three sites that return it, the `except Unparsed` arm included. The decision each record holds is unchanged, and no behaviour changes.

## 7.5.40

The doctor test of a handed checkout's branch, run from another directory, now holds its flow at phase spec instead of implement, so the doctor's upstream check no longer runs in it and the test no longer asks origin over the network. Test-only change; no behaviour change.

## 7.5.39

Eight comments and docstrings in the `orch` package and the docs linter's
entry script now say what the code beside them does. They named a variable
`orch.sh` never sets, a hold in the wrong module, an import that is not at the
top of its module, a linter rule that does not exist and too narrow a caller
of GitHub's sub-issue endpoints, left a refusal out of `phase advance`'s
order, and said the required-headings list holds skill and agent headings
only. No behaviour changes.

## 7.5.38

The end-to-end tests of the docs linter's, `autopilot-up`'s and the lens bench's entry scripts reach the `orch` package through a link to this tree instead of copying it, and the docs linter's test commits three files instead of the whole checkout. Test-only; no behaviour change.

## 7.5.37

The docs now say what the review loop does in two cases they left out. In an autopilot flow, a review loop started after a bounded stop with something to fix runs at least 2 iterations, even when the plan's budget is 1, unless the human's reply names a budget: the glossary's **Budget** entry and `docs/how-it-works.md` gave only the ceiling. The review phase writes no handoff and records its host fallbacks in the iteration's review record and the loop's terminal PR comment: the glossary's **Host fallback** entry and `CONTRIBUTING.md` said every phase records them in its handoff. No behaviour changes.

## 7.5.36

A new ADR, ADR-0076, records that a flow's spec review carries round 1's lens setting into every later round, amending ADR-0049 (a flow's spec review runs each round in its own session).

## 7.5.35

The test of `SPACE_CLASS`, the regex character class for ASCII whitespace, checks the 128 ASCII characters in one set comparison, in place of 128 parametrized cases. The change is test-only, with no behaviour change.

## 7.5.34

The paste guard's tests write their transcript padding in one append. The helper that pads a transcript with 200 text entries dumped and appended the same line 200 times a call; it now appends one constant built when the test module is imported. The transcript on disk is byte for byte the same, no test or assertion's value changes, and the plugin's behaviour is unchanged.

## 7.5.33

`orch.sh autopilot questions`, which `/orchestrator:questions` runs, no longer reads the comments of an open `needs-human` issue that carries no live phase label (a phase label other than `orch:done`) and no `orch:done`. Such an issue is never listed, so it now costs no GitHub comments read, and a comments read that would have failed on it can no longer end the command with nothing printed. What the command prints for the issues it lists is unchanged, and a failed comments read on an issue it could list still ends it with nothing printed.

## 7.5.32

Docstrings and comments of the Python package and its tests that cited deleted golden files, tests and options now describe the tests as they are: the round, Flow state, audit, wait and handoff modules, the Flow state and lens benchmark test modules, and the shared conftest. No behaviour change.

The docstrings and comments of the docs-lint, version bump, width hook and grilling hook tests now claim only what those tests check. Some described registry runs, failure cases, counted calls, a hook registration and a size matrix that no test held, and one left out the `--base-rules` runs its module makes. Two unused pieces of test support go with them: the width hook fake's call counters and the read mode of the version bump tests' failing-open helper. No test is added or removed, and no command or hook changes.

## 7.5.31

Every `orch.sh` noun now ends the same way when the reader of its output goes away early, as in `orch.sh glossary show Flow Ticket | head -1`: it dies silently of SIGPIPE, as a bash command does. Twelve nouns (`issue`, `finding-triage`, `verification`, `audit`, `review-pass`, `spec-review`, `spec`, `breakdown`, `glossary`, `parallel`, `route` and `agent`) printed a Python traceback ending in `BrokenPipeError` and exited with a failure code instead.

## 7.5.30

A review pass no longer forgets what an earlier pass on the same PR declined when that pass's comment quotes the output of a comments read. `orch.sh review-pass known-items` took a quoted `<!-- comment @<author> <time> -->` line for the start of another comment, so that pass's declines, and sometimes its spec rulings, dropped out of the known-items file and the reviewers raised them again. It now reads each PR comment as one comment, whatever it quotes.

## 7.5.29

Instructions that misstated what `orch.sh` does are corrected; no command changes. The flow skill's state rule now names the commands that also write `issue`, `budget` and `flake_rerun_used`, and still says a session sets them only through `orch.sh state set`. The spec review's flow file no longer names a publish path `spec-review apply` does not take. The passages that fetch an issue's or a PR's comments now say an empty file means no comments from trusted authors - for an issue, the spec review's changelogs aside - where they said no comments at all. The issue tracker doc and `orch.sh help` now say `repo show --host` prints your `GH_HOST` when you set it beside an `OWNER/REPO` `GH_REPO`.

## 7.5.28

The docs now match the code in five places: the hook command is shown with its `-S` flag, How it works says what the planning message itself sends and credits the closing rules to `orch-interview`'s `## Closing` section, and the report fallback names all three audit skills. Both command tables show `/orchestrator:release`'s `--force`, and CONTRIBUTING states the capability-pointer lint rule as covering only agents that invoke a `mattpocock-skills` skill.

## 7.5.27

Tests: the lines-fate tests write their history with one `git fast-import` run in place of about 168 git processes, and only the history a case reads. The case "lines deleted whole", which repeated "deleted, then the file edited", is gone. No behaviour changes.

## 7.5.26

`orch.sh finding-triage scan` fetches the default branch only when it has a finding to print a line for. With no filed finding to triage, or with `--pr <n>` and no listed finding from that PR, it now prints nothing and exits 0 right after its listing, where it first looked up and fetched the default branch and died `could not fetch origin/<branch>` when git could not reach the remote. A scan that prints a line still fetches first, and what it prints is unchanged.

## 7.5.25

Some tests of the edit guard, the paste guard and the doctor's Junie checks no longer reach a private function, so a refactor of those functions that changes no behaviour breaks fewer tests. The edit guard's spelling tests make one call of the guard per payload, with two payloads added to the allowed ones, the paste guard's needle search is tested through the guard's decision, and the doctor's Junie log reads are counted as opens of the log files. Only tests change: the hooks and `orch.sh doctor` behave as before.

## 7.5.24

The tests of the autopilot container's entrypoint start the container fewer times: an earlier start's state is written by hand, a start ends at the step under test, and starts that repeated each other are merged. Every case they asserted is still asserted. No behaviour changes.

## 7.5.23

The tests of the ticket noun's `close`, `merge` and `reclaim` and of the ticket-worktree noun start fewer git processes. A test that only needs ticket 7's ticket worktree as its starting state now copies a prebuilt repository that already holds it, made once per test process by the real `ticket-worktree add 7`, and a test that only needs a landed ticket lands it with one fast-forward in place of a whole `ticket merge`. The tests of `add` and of `ticket merge` still run the real verbs. No behaviour change.

## 7.5.22

Doctor's installed check on a verification line now looks up and names the real first command word. It reads shell quoting, drops opening parentheses and ends the word at a bash metacharacter, so `PYTEST_ADDOPTS="-q -x" pytest`, `(cd web && npm test)`, `( cd web && npm test )`, `(pytest)`, `make; make test` and a quoted path holding a space are no longer reported as not installed under a name that is no command, and a tool that is really missing is the one named. A line with an unclosed quote is split on whitespace, as before.

## 7.5.21

The test suite waits less. In the `verification` tests, a run that no test lets finish now sleeps until it is stopped instead of polling for a gate file every 5 ms. The test that stops a live run through `orch.sh` blocks for 0.05 s instead of 0.3 s, and the test of a ticket branch that cannot be deleted no longer waits out git's retry of a held ref lock. Nothing the tests check is dropped, and no command changes.

## 7.5.20

Test-only: the autopilot container entrypoint's tests read a whole git config scope in one git process where they read it one key per process, and seed a reused clone's local keys with one append to its config file. Every assertion keeps its expected values. No command's behaviour changes.

## 7.5.19

Drop 25 duplicated test cases: the direct calls to the ticket facts, the ticket and side-checkout teardowns, the archive, the ticket module and the flow state whose behaviour another test, mostly the noun's own, already asserts. The five assertions those covering tests lacked move into them. No behaviour change.

## 7.5.18

The test suite drops duplicated and vacuous coverage: where two tests set up
and checked the same scenario, the stricter one is kept and carries any
assertion it lacked, and a test that could no longer fail is gone. The
plugin's behaviour does not change.

## 7.5.17

ADR-0077 settles which strings the plugin's docs linter may require a file or section to name: only a token, a string whose spelling something else fixes, such as a command, a config key, a file path or a glossary term. It amends ADR-0027. The linter's three checks that required a phrase are gone, and its rule is renamed the names-a-token rule. Nothing a user runs changes.

## 7.5.16

The tests that check what a hook call or a module import loads share fresh Python interpreters instead of starting one each: eighteen checks now run in five. Every case is still checked, and a failure names the case that failed. This changes only the tests; the plugin behaves as before.

## 7.5.15

An `orch.sh` run or a hook that uses the git adapter no longer loads the tests' in-memory git fake: `FakeGit` and its `COULD_NOT` table moved out of `orch.git` into a module of their own, `orch.git_fake`, where a test now imports them from. What each command does and prints is unchanged. For contributors, a simple git operation is now added in two edits, the `Git` method and its `COULD_NOT` entry: the fake's method is generated from the two, under the `Git` method's name and signature, and an entry `Git` has no method for fails the fake's import, naming the entry. `orch.git`'s docstring no longer lists each operation's callers; a search for an operation's name finds them.

## 7.5.14

Internal cleanup of how the plugin reads `## ` sections out of markdown text, with no change in what any command prints, writes or refuses. The section parser moves from the handoff module to the markdown module, beside the code-fence rule it is built on, and the known-items, review-record, review-pass and ticket modules no longer import the handoff module. A new `section_spans` answers where each section under a heading starts and ends, and the reads and rewrites of a ticket body's `## Ticket` and `## Blocked by` sections find them through it instead of through a loop each. The check for a review pass's earlier pass parses each comment once.

## 7.5.13

Test-only, with no behaviour change. For 16 of the gh adapter's operations, the contract tests now start a fixture gh only for the 19 malformed answers that prove the operation itself refuses them, and hand the rest straight to the adapter's public parsers; the titled and candidate listings also keep their malformed-parent answers on the fixture gh, as before. The fixture gh no longer starts `cat` to record the input of a call whose standard input is the null device.

## 7.5.12

Correct 24 comments and docstrings in the test suite to match their code: helpers, fixtures and case lists that named something that does not exist, or misdescribed what they build, return or cover, and the xdist plugin's account of its worker count and of the files it rewrites. `MOVED_COMMANDS` in the git adapter tests drops arguments nothing read. No behaviour change.

## 7.5.11

Publishing a ticket breakdown makes fewer GitHub calls. `orch.sh` now reads the REST id that GitHub's sub-issue and blocking-edge writes name an issue by once per issue in a process, where it read it again before every write: a breakdown of T tickets and E blocking edges published in one run makes T id reads instead of T + E. A read that fails is not kept, so the next write naming that issue asks again. The writes themselves, their order and their messages are unchanged.

## 7.5.10

23 duplicated tests, most of them copies that only ran a verb from another directory, were folded into the fuller tests beside them, each of which keeps every assertion of the copy it replaces. This changes the test suite only: no behaviour changes.

## 7.5.9

The verification tests start a real run only where a run's lifetime is under test: a run that is only a test's starting state is planted as a record, and a run sequence two tests walked through is walked through once. No behaviour change.

## 7.5.8

The rule that names an autopilot setting's env variable, `ORCH_<NAME>`, now has one home, `orch.autopilot`'s `setting_variable`. The autopilot container's entrypoint, the docs linter's env-example check and the container tests each spelled it on their own, so a change to one could leave the linter passing on a variable the container never reads. The entrypoint also reads the setting names and the agent roles straight from the code that owns them, where each container start ran `autopilot settings` and `agent roles` to list them. Every variable keeps its name and its effect, and both commands still print their lists.

## 7.5.7

A run of the docs linter now has one cache where it had two. `run_cache()` in `orch.common` starts it, and one helper, `run_memo`, does the lookup and the store that nine cached readers each wrote out by hand. The linter's line matcher, `matching_lines`, also reads each file once, so a caller outside a lint run can no longer be given a file as unreadable after its first read succeeded. What a lint run prints, and what every `orch.sh` command does, is unchanged.

## 7.5.6

`/orchestrator:finish`, and every other run of the finished sweep, now warns `recorded PR <value> of issue #<n> is no PR number - the merged-PR close skips it` when a finished flow's state records a PR that is no plain number and its issue is still open, where it printed an internal usage line that named neither. As before, the issue stays open and the sweep goes on. A recorded PR written with leading zeros is named without them in the warnings about its read. The code that closes an issue GitHub left open after its PR merged now lives in a module of its own, `scripts/orch_py/orch/merged_close.py`; what it closes and skips is unchanged.

## 7.5.5

`breakdown publish` and `ticket publish` now create each ticket with its final body, its `## Blocked by` section already written from its blockers. Before, a ticket was created with the body handed in, which was then read back from GitHub and, whenever that section differed, edited, so a breakdown of N tickets spent up to 2N `gh` calls on text the verb already had, and a failure of either call failed the publish. The sub-issue link and the blocking edges are still read back. A ticket an earlier `breakdown publish` run created but never recorded as linked still has its section rewritten on the rerun. A `ticket publish` that fails after the create now leaves the ticket with its final body, so its section may name blockers it has no blocking edges for; `ticket next` reads only the edges.

## 7.5.4

A handoff is posted exactly as it was checked. `orch.sh handoff post` and `orch.sh autopilot start` read their file once and post the text they checked, where they read the file again to post it: a file changed in between was posted unchecked, and one gone unreadable died `could not read <path>` after passing its check. The autopilot tick checks and posts a hand-labelled issue's minimal plan comment from memory, so a full or read-only temp directory no longer fails that step.

## 7.5.3

A docs audit and the Standards reviewer's doc-agreement check no longer raise an ADR that only names something by an old name, or says it is defined in a place it has since left. Before, `/orchestrator:audit-docs` reported each such passage as a decision item on every run, and a change that renamed or moved a skill, command or file could have its PR held in draft over an ADR it did not contradict. A passage the code contradicts in any other way is still put to a human. ADR-0076 records the rule for every ADR, amending ADR-0014, whose exception for old names read as covering only the ADRs before it.

## 7.5.2

The docs linter's rules no longer each write out what to do with a missing or unreadable file. One reader, `judge_files`, gives a rule each file's missing line, its unread line or the lines the rule finds in it. The rules it does not fit read through the per-file reader under it, `read_file`, and five rules that grep a list of files share `matched_findings`. `files_present` is gone. A rule written on these readers cannot pass an unreadable file in silence. No finding line changes for a file that stays on disk while the linter runs.

## 7.5.1

Seven tests no longer start a process to check what an in-process test, or another end-to-end test, asserts as well. The autopilot watch stopped in its sleep, the finding-triage scan's short SHA and `changed` row, and the hook entry's undecodable payload are now asserted in-process; the repeated `orch.sh` and `hooks.json` runs are gone. No behaviour changes (#6275).

## 7.5.0

`orch.sh breakdown state` now prints a word that is true as printed: `sub-issues`, `collapsed`, `partial`, `stale` or `none`, and `complete` no more. When this checkout recorded a published breakdown, the command checks GitHub and prints `stale` if the breakdown is gone or any recorded ticket is no longer linked, as after a `ticket retire` that died partway. `orch.sh breakdown publish` refuses such a stale breakdown and names `ticket retire`, where it printed the numbers of tickets that were gone. The spec phase and quick implementation stop on `stale` and say how to go on, so neither works a half-retired breakdown as if it were whole.

## 7.4.106

Inside the orch package, each listing of issues or PRs that `gh issue list` or `gh pr list` answers as records is now declared once, and the fields it asks for, its `--jq` expression and its parser all come from that declaration. What each command asks GitHub, prints and exits with is unchanged.

## 7.4.105

The repo's dev width hook hashes only the dirty `.md` and `.sh` files around a
Bash call, not every dirty and untracked file, and starts no hash run when no
such file is dirty. What it reports is unchanged.

## 7.4.104

The autopilot image's base tools (the base apt packages, `gh`, Claude Code and the Python dev venv) are built once and shared by every project. A project's `EXTRA_APT_PACKAGES` are now installed in a step of their own, on top of the shared layers and before its `EXTRA_BUILD_COMMAND`, so projects with different package lists no longer each build and store a full copy of the base tools, and editing a list reruns only that step and the ones after it. The env file settings, the build commands and the tools in the image are unchanged, and `scripts/autopilot-up.py --fresh` still rebuilds everything for every project. The first build after this update rebuilds the base tools once; layers from before it stay in Docker's build cache until you prune them.

## 7.4.103

The test suite builds each repeated starting state once: fixtures that rebuilt the same git repository, clone or plugin tree for every test now copy a prebuilt one, or share it where the tests only read it. Only test setup changes; no command's behaviour does.

## 7.4.102

`orch.sh spec-review apply` makes a round's blocking-edge changes with fewer GitHub calls: one `ticket block` or `ticket unblock` transaction per ticket and kind, with the comma list of its blockers, where it ran one per edge. Three new blockers on one ticket cost 10 gh runs and one body edit, not 18 and three. Every removal now lands before any addition. `applied.log` keeps one line per edge, so an apply an earlier version left dead still resumes. An apply that dies inside such a group names every edge of it still to write, joined by `; `, and records none of them; the resume writes only those still missing. The rule an unattended rewrite's session follows for its own edge changes says the same.

## 7.4.101

The docstrings of 33 test modules, two section comments in them and the help module's docstring were corrected to list only what each module tests. They named cases that had been removed, merged or moved to another module. No test was added or changed, and no behaviour changes.

## 7.4.100

Several commands make fewer GitHub reads of one PR. `orch.sh pr open` and `orch.sh pr publish` check a PR that already exists with one read instead of two, and so does the check of whether a flow is finished, which `/orchestrator:finish`, the side-checkout prune and the watcher's cleanup run. `orch.sh pr draft` and `orch.sh pr ready` take the draft flag from the listing that finds the branch's open PR and no longer read the PR on its own. When GitHub cannot be read, `pr open` and `pr publish` now give one message, `gh could not read PR #<n>, recorded in state: <reason>` or `gh could not read PR #<n>, open on its branch: <reason>`, where they named the PR's state or its branch. What each command prints on success and its exit status are unchanged.

## 7.4.99

`orch.sh verification stop <checkout>` no longer deletes the result of a run that finished by itself while the call was under way, for example during its wait for the pid of another run still starting. Such a run now keeps its record, so the next `verification run` of the same command on the same tree is delivered its output and status instead of running the command again. A run the call stopped still has its record removed, and a run whose process group survives the KILL still keeps its record and makes the call exit 1.

`orch.sh review ci` reads the required checks and the rules of the base branch it is given, whatever characters its name holds. Both reads wrote the name into the REST path as it was, so for a base branch `release#2` they read the branch `release`, for `rel%65ase` the branch `release` too, a name with any other `%` failed the read, and `gh api` filled in a name holding `{owner}`, `{repo}` or `{branch}`. A base branch that requires checks could then read as requiring none, and a PR could be marked ready as having no CI. The name is now percent-encoded in both paths; one made only of ASCII letters, digits, `.`, `_`, `-`, `~` and `/` is sent as before.

## 7.4.98

`orch.sh pr update` keeps every `Closes #<issue>` or `Refs #<issue>` line a PR's body opens with, not only the first. Before, a correction to a release PR's body could drop any `Closes` line after the first without a word, and GitHub left those issues open when the PR merged. Now a file that drops, changes, reorders or adds one of those lines is refused, the body stays as it was, and the message names every line the file must open with.

## 7.4.97

`ticket block`, `ticket unblock` and ticket publishing close a code fence the ticket's body never closed before they append its `## Blocked by` section. Before, the section landed inside the open fence: GitHub showed it as code, every later run added another, and a spec review's accepted `unblock` item was refused although the blocking edge existed. The closing line repeats the opener's indent, character and length. A body already damaged this way gets one visible section on its next block, unblock or publish, and later runs rewrite that one in place; the old copies stay in the body as code.

An `orch.sh` run now reads its checkout root once, the working-tree state's own read aside, where it started a second `git rev-parse --show-toplevel` for the same answer. The config read, the branch-name check, the commit, merge-base (with its ancestry check) and origin HEAD reads and the two fetches start no top-level lookup at all, in the run's own checkout or in another. So a command that started one of these extra lookups now starts fewer git processes, and no command's behaviour changes.

## 7.4.96

`scripts/autopilot-up.py` now removes the images a build replaced in the run that built, whether it then recreated the container, skipped the project as busy, or failed at the up. Before, only a run that recreated the container removed them, so on Docker's classic image store a project found busy on two updates in a row, or a failed up followed by another build, left a full image on disk that no later run could find. A busy project's container keeps the image it runs until a later run recreates it, a failed build removes nothing, and a removal Docker refuses is still only a warning. Images lost by earlier runs are not reclaimed: `docker image prune` removes them.

## 7.4.95

`orch.sh branch create` records the flow's branch and its base SHA in flow state just before it forks the branch, no longer just after. A run stopped right after the fork, by a kill or a full disk, used to leave a branch flow state did not record, and every rerun then died with `branch ... already exists` until the branch was deleted by hand. The rerun now recognises the branch as the flow's own and completes it, and a run stopped between the record and the fork is completed by a rerun that forks the branch. When git refuses the fork, flow state's branch and base SHA are put back as the run found them. When the fork fails with the branch already made, as with a failing `post-checkout` hook, the record stays and a rerun completes it. A branch of the flow's name that the flow never recorded is still refused.

## 7.4.94

A sub-issue, parent or blocker that lives in another repository is no longer read as this repo's issue of the same number. Before, retiring or resetting a ticket breakdown could close, comment on or reopen an unrelated local issue, and the quick autopilot could skip an issue as a ticket of a local issue that is not its parent. Now a sub-issue in another repository is left out of the ticket commands, and a parent in another repository reads as no parent, so such an issue can be the Next issue and can carry its own changelog fragment; each prints one warning naming both ends of the link. A blocker in another repository is refused: a command that lists an issue's blockers dies naming it, until you remove that dependency on GitHub. Links are compared by GitHub's own repository names, ignoring letter case, so a checkout whose `origin` uses another letter case or the repo's old name loses no ticket. The glossary gains **Foreign link**.

## 7.4.93

An issue in a repo named `pull`, or under an owner whose login is `pull`, no longer reads as a pull request. The read of an issue's state looked for `/pull/` anywhere in its URL, which every issue's URL holds there; it now looks for `/pull/<number>` at the URL's end. In such a repo `orch.sh ticket reclaim` now closes a ticket that is still open, where it silently left it open, and closing a bundle's member as a duplicate no longer reports `member #<n> did not read back as closed` for a member it did close. A pull request's number still reads as a pull request in every repo.

## 7.4.92

A changelog fragment with a code fence it never closes is refused, on the PR by the docs linter's fragment rule and on `main` by `scripts/version-bump.py` before it writes anything, both naming the line that opens the fence. Before, such a fragment passed every check, and the release turned every older `CHANGELOG.md` entry into one code block. Every fragment refused before keeps its message.

## 7.4.91

The repo-development test-value report (`scripts/dev/test_value.py`) no longer lists a test whose production code ran in a child python as a deletion candidate. Its tracer runs only in the pytest process, and the report read "not seen" as "covers nothing of its own", so it listed the one test of the entry point's SIGPIPE path. Such a function is now marked `"unseen_coverage"` in the JSON, counted on an `Unseen coverage:` line, never given `slow_without_unique_cov` and never a candidate; its static smells are still listed and scored. The signals `redundant_sessions` and `file_open_count` and four helper names, which could no longer match any test, are removed.

## 7.4.90

On Junie, `orch.sh agent set <role> --host junie --model --global`, with the model value forgotten, no longer stores `--global` as the role's model at local scope and writes it into the role's agent copies. A Junie model name may no longer start with a dash, so the call exits 1 with `model --global is not allowed` and changes nothing. A flag already stored as a Junie model is now reported like any other disallowed value: `agent get` refuses it and doctor fails on it, each naming the `orch.sh agent clear` command that removes it, `agent show` marks it invalid, and sync treats the model as `inherit`.

## 7.4.89

`orch.sh doctor` now checks the triage labels the commands really use. When `docs/agents/triage-labels.md` maps only some of the five triage roles, doctor checks each role it leaves out under its canonical name, so a label the repo lacks is reported before a phase dies on it. It ignores a second row for a role, as the commands do, and names a label two roles share once. The "N triage labels documented" line counts the roles the doc gives a label. `docs/agents/triage-labels.md` also now names the right column to edit: the middle one, **Label in our tracker**.

## 7.4.88

The PR listings now follow the rule the issue listings follow: each asks gh for every row up to the issue-list limit (1000), and warns when it reaches it. Three of them passed gh no limit, so gh's default of 30 cut them before fork PRs were dropped: behind 30 newer fork PRs from a branch of the same name, `orch.sh pr release` missed the last release PR, and listed `Closes` lines for issues from before it, or missed the release PR already open; every `pr` verb that looks up the current branch's open PR, and the finished check of a side checkout with no flow, could miss the PR the same way. A PR listing that reaches the limit now prints `orch: <listing> reached the issue-list limit of <limit> - the oldest past it are missing from this list`, and the command goes on with its exit status unchanged. `pr release` now says `the PRs merged into <base> could not be read` when gh's answer for them does not parse.

## 7.4.87

A side checkout whose folder was deleted by hand no longer makes every later autopilot pickup of its issue fail. git keeps its record of such a worktree and refuses to add another at its path, so each pickup chose the same name again and failed with `could not add side checkout <path>`. A pickup now takes the next free name (`<slug>-<issue>`, then `<slug>-<issue>-2` and so on), and a worktree list git cannot read there is a failed side-checkout add step. `orch.sh side-checkout add <slug>` at such a path now says that the folder is gone, that git still records a worktree there, and that `git worktree remove <path>` or `git worktree prune` clears the record. The plugin never clears one itself.

## 7.4.86

A restarted phase no longer passes over an untracked folder holding its own git repository, such as a test fixture made with `git init`, which `git clean -fd` leaves while still exiting 0. In a ticket worktree or a side checkout, both made by the plugin, the discard now removes it, so `ticket reclaim`, `branch create`'s restart and `review resume` recover unattended. In any other checkout it is left in place, and the discard dies, exit 1, with `git clean left <paths> in <root> - remove them yourself, then run the command again`; it dies the same way over anything else that outlives it, such as a dirty submodule. In an interactive flow's main checkout, where nothing is discarded, the refusal now also names the folders its printed commands leave, to be removed by hand.

## 7.4.85

The finished sweep (`/orchestrator:finish`, `side-checkout prune`, the sweep at the start of `side-checkout add`, and the watcher's) no longer leaves an issue open for good after it removes the side checkout it was started in. In a repo whose default branch is not `main`, its next default-branch lookup ran git in the removed directory and answered `main`, so a later finished checkout's issue was not closed although its PR had merged, and that checkout was then removed. The sweep now makes those reads at the main checkout. A GitHub API rate limit an autopilot session meets later in such a sweep is now recorded as a limit pause too. The flow skill, the `side-checkout prune` help text and how-it-works now state every condition a finished side checkout meets, including that a checkout holding a flow is on that flow's branch, and the glossary's **Finished** entry gains that flow-branch condition.

## 7.4.84

`orch.sh verification run` refuses a working tree git cannot diff or list, exit 1, with `orch: could not read the working tree state: <git's reason>`, starting no run and making no record. Before, a failed diff or untracked-file listing was hashed as an empty one, so with a tracked file the user cannot read, a finished result or live run could be handed back for tracked changes it never ran. The state of a readable tree is unchanged, so existing records still match, except on a branch with a commit, holding staged edits and a top-level file named `HEAD`: its state is now read against the commit, not the index. The `verification run` help entry now says when a finished result and a live run are stale, that a tree changed under two runs in a row starts no third, and that an unreadable tree is refused.

## 7.4.83

When git refuses to name the checkout's root, every `orch.sh` command, `doctor` and `help` included, now prints git's own stderr whole above the "not inside a git repository" line. A checkout owned by another user shows git's `safe.directory` remedy, and a malformed git config or a removed working directory shows its real cause. The line itself is unchanged and still last.

## 7.4.82

An autopilot session that fails for its own reason is no longer taken for a
usage-limit stop because its final reply mentions the usage-limit wording. When
Claude Code marks the session's result as not an error (`"is_error": false`),
the reply is left out of the usage-limit search: the issue is labelled
`needs-human` with a comment quoting the reply, and the reply sets no limit
pause. A rejecting `rate_limit_event`, a usage-limit message on a plain log
line and the pause at 90% five-hour usage act as before.

## 7.4.81

`autopilot tick` and `autopilot watch` refuse to start on an `orchestrator.autopilot.rounds` or `orchestrator.autopilot.budget` that is not a positive integer, naming the key and the value, before any GitHub call. Before, the tick claimed each hand-labelled issue with no plan comment first, then stopped it with the needs-human label, so one typo stopped every such issue.

## 7.4.80

A usage limit whose message names its reset as a time of day or a weekday and time (`resets 3pm`, `resets Mon 9am`) no longer pauses the watcher for almost a day or a week when that time passed just before the session log was read: a time that passed less than three hours before the read is now read as passed, so the next tick picks the issue up again. An older one is still read as its next occurrence.

## 7.4.79

`spec-review apply --resume` now finishes a ticket retire that died after it had already hidden the breakdown. The resume takes its retire decision from the saved answer instead of the live breakdown, so it reruns the retire unless `applied.log` records it, removes the breakdown save point, and posts a changelog that says the breakdown was retired. Before, it exited 0 with `None - no ticket breakdown` and left the save point behind.

## 7.4.78

The autopilot container refuses a `REPO` it cannot keep using on its first start, not on every later one. A clone URL, a bare repo name or any other value that is not `owner/name` or `host/owner/name` is refused before anything is cloned, with a line naming the value or the form to set and never echoing a URL. The clone's origin is now confirmed as `REPO` on every start, before the clone is recorded as finished, so a renamed repo's old name or an explicit `github.com/` host is refused at once, and the line names the `REPO` value that keeps the clone.

## 7.4.77

Fix a spec review round failing its lenses as `lenses not back` moments after they started, when an earlier `spec-review wait` on the same round directory had been abandoned. Every reset of a round directory (`spec-review begin`, with or without `--carry`, and `spec round-dir`) now writes a new `round-token` there, and the wait keys its stored total by that token as well as by the directory and the lens names, so a round never counts its timeout from a dead session's first call. A token that exists but cannot be read stops the wait with `could not read <path>`.

## 7.4.76

Rename `review_terminal`'s local `name` to `in_review_dir`, so it reads as what it holds: the record's path inside the review directory, which may sit under `pre-redo-<n>/`, not a bare file name. No behaviour change.

## 7.4.75

The docstrings of the git adapter's `directory()` and of the bound-checkout handle, and the two `CONTRIBUTING.md` passages that repeat them, no longer say the directory named is the one git runs in: it is normalised by name, following no symlink, so across a `..` after a symlink the two can differ. No behaviour change.

## 7.4.74

The docs linter's unreadable-file cache test names its two reads `first` and `again`, as the cache test beside it does, and compares both with the expected value written once, in place of a comprehension over `range(2)`. Test-only cleanup; no behaviour change.

Move the autopilot container tests' `non_git_files` helper to just before `cut_during_fetch`, so the three `cut_*` builders sit together. No behaviour change.

Reword the docstrings of the verification tests' two replacement helpers: `rerun_as_replacement` now says that the live run's start must be the only one logged before it is called, and `replaced_by_its_own_write` reads in two plain sentences. No behaviour change.

Correct the review noun's docstrings on which path a refusal names: the noun's own refusals name the checkout's root, while a refusal a cross-noun or shared helper raises names the directory it is handed. No behaviour changes.

Drop a duplicated side-checkout teardown test: archiving a side checkout's flow and removing the checkout under the relative root `.` is now asserted once, through the archive noun. No behaviour change.

## 7.4.73

Correct four comments and docstrings that said a label matches in any casing, or case-insensitively, over code that folds the letters A-Z alone: the review-label pattern's comment and the docstrings of `label_listed`, `label_drifted` and `labels_ensure` now say "any A-Z casing". No command's behaviour changes.

## 7.4.72

The test suite's shared conftest now defines `CountingGit` once: the earlier of its two identical definitions, which the later one silently replaced, is removed. No test or behaviour changes.

The ticket noun's test driver, `orch_ticket`, takes a relative root as a `relative` keyword, as the review noun's `orch_review` does. No behaviour change.

## 7.4.71

CONTRIBUTING's Develop section now says what the test fakes do: which paths
`FakeGit`'s `at` answers the fake itself for, that a view of a path
`checkouts` does not map has no toplevel, and that `conftest.py`'s `snapshot`
only reads the store, leaving the comparison to the test. Two docstrings in
`orch.git` are corrected to match. No behaviour changes.

## 7.4.70

Restructure the archive's helper that makes a flow's archive directory: it takes only the parent it acts at and the name wanted, and gives back the name it tried and whether the directory was made, so `archive_flow` works out the path its refusals name in one place. No behaviour change.

## 7.4.69

Eight docs-linter rules now report a skill, agent, command or start-site file they cannot read, with the linter's `could not be read, so ... is unchecked` finding, instead of passing it silently: dispatch copies, agent settings, lens briefs, orch.sh resolution, plugin-root placeholder, skill description length, SKILL.md body size and capability pointer. The misleading "never points at" and "uses orch.sh without ..." lines for an unreadable file are gone, and a skill file whose SKILL.md cannot be read is no longer judged without it by the agent settings and orch.sh resolution rules.

## 7.4.68

The git adapter's in-memory fake now answers every checkout root it reports absolute, as real git does: `FakeGit.toplevel()`, a view's `toplevel()` and an unseeded `toplevel_read()` join a relative root onto the process's directory, as `directory()` already did.

Move the test suite's four hand-written failure-ignoring directory removals onto `orch.common.rm_rf`: the xdist prewarm plugin's exit hook and unconfigure removal of its private pycache directory, and the exit hooks for the test conftest's git-template root and the autopilot-up tests' plugin-template directory. No behaviour change.

## 7.4.67

The branch noun's dispatcher reaches its git adapter one way: `orch.sh branch retire` now reads the checkout run's adapter, as every other branch verb does, with no change in behaviour.

## 7.4.66

The archive noun's duplicated relative-root archive test is removed, its archived-entries assertion folded into the stricter relative-root test.

## 7.4.65

`Git.file_diff`'s docstring no longer says its zero-context diff is made "whatever the user's diff config": it names only the behaviour the call pins, since `diff.algorithm` and the diff prefix settings still follow the user's config. No behaviour change.

Rename two names left behind by the `file_or_die` change so they say what their code does: the autopilot module's dying file read is now `file_text_or_die`, and the `file_or_die` unit test's name mentions its unreadable-file death. No behaviour changes.

## 7.4.64

Restructure the Junie doctor records entry so it tests "some role has a Junie model set" once, as its final block, and works out the newest Junie log's lines in one place inside it. No behaviour change: the doctor's output and every log read and decode count stay the same.

## 7.4.63

Give the verification tests' two replacement helpers one shape: the own-write helper now takes its command as a parameter, as the edit-driven helper does, so each caller passes the line it built, and both end in one shared `rerun_as_replacement` tail, built on `run_until_started`, that holds the replacement check. Test-only cleanup; no behaviour change.

The branch noun tests' `default_branch_trunk`, `unrecorded` and `restarting` helpers now have docstrings that say what each helper sets itself and what it hands on from its caller.

Tidy the autopilot question tests, with no behaviour change: a one-line comment says why the reply-file refusal rows run offline (a reply-file refusal must die before any GitHub call), and a `bytes_file` helper beside `text_file` builds the undecodable reply file inside the dict of paths and the NUL-dropping ask test's question file.

## 7.4.62

Tidy the autopilot container tests' helpers: the deletion wrapper takes and forwards only the path, one `refused` helper states the shared refusal check, one `non_git_files` helper builds the non-git clone directory, and the container stop's exit status reads `128 + signal.SIGTERM`. No behaviour change.

## 7.4.61

Finding triage folds a review label's name A-Z alone, as the gh adapter does: a label differing from `review:` only by a non-ASCII letter, such as `REVİEW:major` or `revıew:major`, is no longer read as a review label or a filed severity. The filed-severity label test matches each `review:<severity>` label through the adapter's `label_listed`, and the review-label pattern folds ASCII letters alone. The label-write tests around it record writes through the one shared `LabelWritesGh` (the tick's own `LabelUpsertsGh` is gone), finding triage's write tests share a `label_writes` fixture, a full page of filler labels is seeded by one shared `seed_full_label_page` helper, the doctor's page test takes its size from `LABEL_READ_LIMIT`, and the drifted-severity filing test now asserts its exact label writes.

## 7.4.60

The docs linter now reports a skill, agent, command or doc file that exists but cannot be read, in ten more rules: offered commands, command runs orch.sh, sub-issue endpoints, Claude-scoped names, ask-tool names, docs paths, driver loop, old skill or command names, old glossary names and orch- names. Each rule gives the existing `<file>: could not be read, so <part> is unchecked` line at that file's place in its output, where before it passed the file silently. The shared line helpers `text_lines` and `matching_lines` now tell an unreadable file apart from one with no lines, in and out of the lint run's cache. A binary file, an empty file, a tracked path missing from the working tree and a dangling symbolic link still give no finding.

## 7.4.59

The archive, review and ticket nouns now take a checkout through its bound-checkout handle, so each reads every flow file from one base, the checkout's resolved directory, and names the root as given in its refusals. Given a relative root, `review resume` and `review terminal` read the same records, a ticket report saved by one `ticket` verb is the one `ticket reclaim`, `reset` and `retire` find, the archive noun in a side checkout still archives and removes that side checkout, and "cannot create the review directory", the in-place archive's "could not create the archive directory" and "could not move ... into", and `ticket report save`'s "could not create" refusals name paths under the root as given. `review path` and `review retire` print the path they acted at.

## 7.4.58

Rename the autopilot container clone step's local `emptied` to `left_empty`, so the test of whether the fresh listing found the clone directory empty no longer reads as a test of the `_emptied` helper's result. No behaviour change.

## 7.4.57

Rename the audit module's internal `_Outcome.files` property to `filed`, matching `_Pick.filed`, so the filed-or-open fact carries one name. `orch.sh audit file` behaves as before.

## 7.4.56

Correct the `PrRequest` docstring in the PR module: it now says that pr open takes the requested PR's issue from flow state and pr publish from its arguments, and keeps "as its arguments give them" for the title, the body file and the labels alone. No behaviour changes.

## 7.4.55

Rename the autopilot tick tests' counting gh fake from `CountingGh` to `TickCountingGh`, so that `CountingGh` names only the shared conftest fake that counts default-branch lookups and an import from conftest can never swap the fake under the tick and pickup tests' counters. No test or behaviour changes.

Fold the duplicate same-title `audit file` test into the older one, with no behaviour change: `test_two_picks_with_one_title_file_one_issue` now also asserts that a pick printed `open` against an earlier pick's new issue makes no label for its category, and the newer test that repeated its run is gone.

## 7.4.54

The landed record's `stop` line is now read back only by the standing module, through `Chain.noted_stop`; the autopilot stop chain's backstop line reads it there instead of parsing the line itself. Its wording is unchanged.

## 7.4.53

Deduplicate and tidy the gh adapter's stdin tests, with no behaviour change: the duplicated reply-file refusal, PR-write stdin and no-temporary-directory tests fold into the older tests at the same seams, the stdin body argv is spelled one way, `FixtureGh.inputs` reads each call's standard input in its own step, and `_run_status` names its stdin keyword arguments `stdin_args`.

## 7.4.52

Give the plugin one "the file must be there, then read it whole or die" helper, `file_or_die(what, path, code=1)` in the common module, in place of `body_file_text` and three copies of the same read: the body-file reads of `issue`, `pr`, `ticket` and `finding-triage bundle`, autopilot's question, re-entry and dropped-intents reads, `breakdown publish`'s draft read and `review file`'s finding read now share it. Finding triage's `bundle_new_body` is renamed `bundle_new_args_body`, so its name says it checks the new bundle's arguments too. Every refusal message, exit code and refusal order is unchanged.

The Junie session module's private names drop the `junie` prefix that only repeated the module's name, keeping it on `_junie_path`, where it names the `.junie` directory. Its session-log search takes no mode flag: it returns the session log's lines, whether its 5-log limit left any log untried, and the newest log's undecoded bytes when that log is not the session's own, so the search alone works out what its limit means and `doctor_records` decodes the newest log only when some role has a set Junie model. The "some role has a set Junie model" predicate is `_any_model_set`, and the agent module's default plugin root says which directories it climbs. The Junie doctor tests use the slice helper, fold the two no-session cases into one parametrized test, and pin a set model with the session's own log the newest, decoded once. Nothing `orch.sh doctor` prints changes.

## 7.4.51

The Lines fate module's filed-lines history class names its kept list of the ref's commits that touch the file `file_commits`, for the git adapter operation it keeps, so it no longer reads like the first-parent commit list of the squash-deleting-commit lookup. The class docstring now says that `held` takes the commit it asks about and the ranges while `rows_to` and `reaches_ref` take only the commit, in one unbroken paragraph, and the kept hunk rows' comment names `rows_to` as the method that keeps them. No behaviour changes.

## 7.4.50

The state noun's helper that turns `state set`'s command-line value into a JSON value is renamed from `flow_state_json` to `cli_value_json`, and its table comment now says that `state set` stores those words as JSON literals; the out-of-scope record's retirement note names the new helper. The two flow-state tests that refused a phase outside the phase table are folded into one, parametrized over both phase writers, which asserts the full `not a flow phase` message and a multi-key state file left unchanged. No message, exit code or command changes.

## 7.4.49

Remove three repeated shapes the run-context move left behind, with no change in behaviour: the branch and pr nouns and review-pass now share one `CheckoutRun` in `orch.base` in place of two private `_Run` copies and a hand-built pair; every `TYPE_CHECKING = False` block in the `orch` package sits after the module's last import, as CONTRIBUTING.md now says; and the two per-file `handed` test helpers are spelled inline like every other site.

## 7.4.48

The bound-checkout handle's holders now read a checkout's files at the directory it resolved when it was made, not at the path as the caller gave it - save the archive noun's side-checkout teardown, which still reads at that path - so a handle made from a relative path reads the same checkout's flow state, ticket worktrees, ticket reports and archive home as its git reads do; its new `directory` attribute holds that directory, and messages still name the path as given. The handle answers its own kind with `kind()`, which the flow-branch discard, the archive home rule and review ready now ask. The fake git adapter's `directory()` and its view's now answer an absolute directory as the real adapter's does, so `BoundCheckout.at(FakeGit(), "wt")` binds once instead of at `wt/wt`. A duplicated relative-path test is removed. No message, exit code or command changes.

## 7.4.47

Rename the local holding each filed issue's rewritten body in `orch.sh audit file`'s Related-line writer from `related` to `new_body`, so it no longer reads as the **Related:** line alone. Issue bodies, **Related:** lines and `orch:` messages are unchanged.

## 7.4.46

The two `autopilot start` refusal tests that also hold closed-issue rows are renamed so that each name covers every row it holds: `test_start_refuses_an_issue_that_is_closed_not_ready_or_already_started_writing_nothing` and `test_start_refuses_a_closed_issue_before_a_plan_with_no_autopilot_block_posting_nothing`. Their rows, ids and assertions are unchanged. No change in behaviour.

Rename the issue-read tests' helper `audit_body` to `retired_form_body`, so it is no longer mistaken for the production `audit.audit_body` that builds the `--run` shape.

## 7.4.45

Doctor's repo check tests the "repo not found" case in the positive: a failed read of the repo's default branch reports the FAIL and its set-url remedy first, and the warn for a read GitHub did not answer is the tail. Doctor's output does not change.

## 7.4.44

The spec review check's overlapping-anchor refusal test names its body-substitution parameter `body_edit` in place of `line`, so the name says it holds the (old, new) edit made to the spec body.

## 7.4.43

`Git.tree_state`'s docstring no longer overstates its independence from diff config: it says the hashed diff is never an external tool's or a textconv driver's output (`--no-ext-diff --no-textconv`), since diff shape keys such as `diff.noprefix` or `diff.algorithm` still change the state. Its tests reuse the `orch.wait.blob_hash` helper as their oracle in place of a hand-written git blob hash, and two misleading local names are renamed; no behaviour changes.

## 7.4.42

The orch-release skill now says what `orch.sh pr release` does: only still-open issues referred to by a PR merged into the base branch since the last release PR was opened get a `Closes` line, never a closed issue, a PR or an unknown number. `pr release` itself behaves and prints exactly as before; its last-release lookup now names the branch pair with the string the command already built, and the fake gh's merged-PR reads select by head and base in one place and read an empty `since` as no bound explicitly.

The test suite's GitHub fake, `orch.gh_fake`, names two pieces of knowledge once, with no change in behaviour: the open PRs from a head into a base are one private generator that both its open-PR list and its PR create's duplicate check read (the duplicate check never takes the open-PR list's fault), and gh's primary rate-limit wording is one `API_LIMIT` constant, the default of `FakeStore.ratelimit`, that the tests' shared setup imports instead of restating it.

## 7.4.41

Correct where and when the autopilot tick's label check is said to run: the autopilot module docstring now lists it beside the hourly housekeeping, not after `orch.sh autopilot run <issue>`, and the `autopilot tick` help's housekeeping says it first checks the eight labels, then deletes the session logs, then runs the finished sweep, as the code does. The tick and pickup tests are tidied with no behaviour change: the counting gh fake is renamed `CountingGh`, the label-failure and paused rows are named, the lazy-site failure tests run on the label read failure alone, and one stderr assert is flipped to match the rest.

## 7.4.40

Name the parts of the plugin's version checks honestly, with no change in what they report: the docs linter's changelog rule reads each manifest's versions by named field, through a private `_Versions` record bound to `plugin` and `antigravity`, rather than by tuple position, and the version-bump module holds `version_line`'s verdict in `judged` rather than `line`.

## 7.4.39

The filing tests now record label writes through one shared gh fake, `LabelWritesGh` in the shared test fixtures, and each test asserts the writes it recorded: a "no label write" test fails on any label create or upsert, including `finding-triage bundle`'s, which could not see a create before. The probe helpers `seed_label_create_failure` and `label_create_failure_met` are gone, and the noun-level tests repeating the label helper's casing and past-the-page cases are dropped. Test-only: no command's behaviour changes.

## 7.4.38

The branch noun's restart path names its missing-fields step on its own line, and the branch-record writer states that it writes nothing when given no fields. Its tests share one GitHub-default-branch setup helper, lift git's write refusals through their own helper, and build the restart setup on the unrecorded one. No behaviour changes.

## 7.4.37

The docs linter's gh calls rule now reports an agent or skill file it cannot read, as `<file>: could not be read, so its gh calls is unchecked`, and still checks the files after it, where before such a file passed with no finding. The rule's fence handling is reworked to state where a fence delimiter ends a call, with no change to what it flags.

## 7.4.36

Tidy the archive code, with no change in behaviour: the archive noun, `orch.sh init`'s archive of a done flow and `orch.sh side-checkout remove` die of a refused archive through one helper, with every message and exit code unchanged; `archive_flow` takes its archive home from every caller, with no fallback of its own; a duplicate archive test is dropped; and the archive and status modules' docstrings say that `run` works in its context.

## 7.4.35

The side-checkout module's docstrings now name its second departure from the bash noun: a side checkout holding a finished flow is finished only while it is on that flow's branch, so prune and add's sweep leave a flow checkout on another branch, or on none, standing, and doctor does not warn about it. Behaviour is unchanged. The two side-checkout noun `run` tests from inside a side checkout move to the noun's test file, whose docstring now names them, and a test helper names an index before it assigns through it.

## 7.4.34

Move the autopilot tick's opening stop onto the stop record's `Chain`, in the standing module: `Chain.opening_stop` reads or records the record's `opened` line beside the chain's other record keys, as the named `OpeningStop(kind, phase, detail)` in place of a bare triple, and `stop_contained` runs its contained stop attempt as a named function. A refactor with no behaviour change: every stop and stale-cleanup resume lands, resumes and fails with the same comments, labels and messages, and the `opened` line's on-disk format is unchanged.

## 7.4.33

`orch.sh issue fetch` on an audit-filed issue no longer reports a git that cannot start or cannot read the repository as `cited files changed since <sha>: unknown (no commit on HEAD)`: the drift line now names git's own reason, such as `unknown (fatal: not a git repository)`, and keeps `no commit on HEAD` for an unborn branch. The messages for a ticket merge's failed rebase, a side checkout's refused removal, the finished sweep's failed branch delete and the `git status failed - cannot check the working tree` line now name git's first non-empty error line, trimmed, or `git gave no reason`, so none of them shows a blank reason.

Keep each of the Filed finding module's label decisions in one place, with no change in behaviour: `audit file` splits its picks once into filed or open, and the one label read covers that split's filed side; the label-read page size is one constant, `LABEL_READ_LIMIT`, in the gh adapter, read by the filing, the doctor's labels-exist check and the autopilot tick; the filing's severity-label check and the tick's standing-label check share one drift predicate, `label_drifted`, which folds case as the label-name match does (ASCII only); a filing's label travels as a named `FilingLabel` (formerly finding triage's `BundleLabel`); `filing_labels_ready`'s `own` parameter is renamed `create_only`; and CONTRIBUTING.md and the module docstring now say review file uses only the location test, the needs-triage label and the category label.

## 7.4.32

The verification module's opening docstring no longer says `run` keeps every one of the bash noun's `orch:` messages and exit codes: it names the three lines `run` adds on a stale run - a replacement, a second replacement's death and a discarded result - and that death's exit 1. The verification noun's judgement of a finished result is renamed from `finished` to `attach_or_discard`, as it returns a verdict. Its tests are tidied: the could-not-be-stopped replacement test and the runner-died test are renamed for what they assert; a run replaced by its own write is set up by one helper, `replaced_by_its_own_write`, and the run, wait for its start and read stderr step by another, `run_until_started`; and each marked still-starting test is a row of its unmarked twin's parametrized test. No change in behaviour.

## 7.4.31

Reshape the pr module's open-and-publish update path with no change to `pr open`, `pr publish` or `pr release` output: the requested PR's issue, title, body file and labels travel as one record, `PrNaming`'s fields are named for the wording they hold, the restart path's `update_pr` and the one-line `_Run.default()` wrapper are inlined at their callers, and each function holds a PR in one form. One case reads differently: a PR recorded in flow state with leading zeros, such as `007`, which only a hand edit of state leaves, is now named and printed by `pr open` as `7`.

## 7.4.30

The autopilot container's clone step no longer reads a test it could not make as absence: a `.git` it cannot test, a clone directory it cannot list and a `.git` gitfile now stop the start with `clone: cannot read <path>` instead of a misleading "not a git clone" refusal or a clone over the volume. Emptying an unfinished clone now deletes `.git/index` first and `.git` last, so a container stopped partway through leaves a clone the next start reads as unfinished and clones again, with no manual volume removal. The clone step's helpers that can exit carry the `_or_die` suffix, the HEAD read's failure is tested by `GitFailure`, the module docstring no longer calls it a step-for-step port, and the tests share one `chmodded` helper and fold the two cannot-empty refusal tests into one.

## 7.4.29

Retire `orch.sh audit file`'s one-finding form (`audit file <title> --category <c> --finding-file <f> --location <loc>...`), which stamped HEAD at filing time as the audited commit: `audit file --run <dir> <numbers>` is now the one form that files, unchanged, and every audit-filed body names the commit `audit begin` recorded. Any other `audit file` call, a bare one included, is refused with the audit usage text, now three forms, before any GitHub call; issues the retired form filed still print their drift line.

## 7.4.28

The finished sweep (`side-checkout prune`, which `/orchestrator:finish`,
`side-checkout add` and the watcher run) now lists each ticket worktree left
under a side checkout or the main checkout, with the command that removes it,
when it leaves that checkout standing, where its warning used to stop short at
`... moving them would break git's record of them: - left as it stands`. The
archive now refuses with a value its callers word themselves; every other
message and exit code is unchanged.

## 7.4.27

The gh adapter's seven body-taking writes take the body as text and send it to gh on its standard input (`--body-file -`), so no filing, comment or PR body write makes a temporary file any more, apart from the autopilot tick's minimal plan comment. Bodies and comments reach GitHub byte for byte as before. `issue update`, `issue comment`, `issue publish`, `ticket publish`, `pr comment` (exit 2) and `finding-triage bundle` now die `could not read <path>` on an unreadable body file before any GitHub call, and the `could not create a temp file ...` messages of those writes are gone.

## 7.4.26

A watcher's tick now passes over, in its pickup loop, every issue whose
claim its claims read lists and its stale cleanup did not release: no GitHub
read, no claim commit and no push to origin per held issue per tick. A claim
freed after the tick's claims read is picked up by the next tick.

## 7.4.25

Filing a finding no longer writes labels that are already there. `review file`,
both forms of `audit file`, `finding-triage apply` and `finding-triage bundle`
read the repo's labels once and write only a label that is missing, or a
`review:<severity>` label whose colour or description has drifted, so in the
common case a filed finding costs one GitHub write, the issue create. A label
listed in another casing reads as present, and the repo's own labels are never
rewritten. `audit file --run` reads once per run, and not at all when every
pick is already open; `finding-triage apply` reads only on an outcome that adds
a category the finding does not carry. A failed label read now stops the
command with `orch: gh could not read the repo's labels: <reason>` before any
label or issue write.

## 7.4.24

Finding triage's scan now asks git each question at most once per finding when it checks lines a commit deleted: the merge base, the ref's commits touching the file, each diff from the filed commit and each last-seen commit's ancestry are looked up once and kept for that finding, so a scan or re-check over many findings starts fewer git processes. Every finding's result and detail is unchanged.

The Flow state writers now take each key's JSON value as given - a branch
name as a string, a count as a number, a flag as a boolean, a cleared key as
null - instead of text they guessed a type from. Only `orch.sh state set`
still turns its command-line text into a JSON value, by the same rule as
before. `state.json`, every command's output and what `state set` stores are
unchanged.

## 7.4.23

A watcher's tick no longer reads the repo's labels on every pass. It checks the
standing labels with its hourly housekeeping, before the housekeeping stamp is
written, and just before its first label write - a stale claim's stop, a sync
request or a claim - at most once a tick. An idle tick, and one held by a usage
limit pause or the early GitHub pause that stops no stale claim, reads no
labels. A failed check stops the tick with the same message as before, leaving
no claim, stop record or `orch:sync` behind, and at housekeeping the stamp
unwritten, so the next tick tries again.

## 7.4.22

The autopilot container no longer starts its watcher in a clone cut short by a
container stop or restart during its first clone. The entrypoint now records a
finished clone with an `orchestrator-clone-finished` file in the clone's
`.git`, and reuses only a clone it knows to be finished; a volume cloned before
this change is still reused when its HEAD names a commit and its `.git` holds
an index. A start that finds an unfinished clone logs `clone: <dir> holds an
unfinished clone - cloning it again`, empties the clone directory and clones
the repo again.

## 7.4.21

`orch.sh pr release` now closes only the still-open issues referred to by a PR merged into the base branch since the last release PR was opened, so an issue reopened after a release, or kept open past it, no longer gets a `Closes` line in every later release PR (ADR-0075). The refusal for nothing to close names the release PR that bounded the list.

## 7.4.20

Junie's session and log reading for `orch.sh doctor` moved out of the agent module into `orch.junie_session`, and the agent host table no longer carries a per-host doctor-check field. Importing the agent module no longer loads `json`, `dataclasses`, `pathlib` or `typing`, and importing the autopilot module no longer loads `dataclasses` or `pathlib`, so every `orch.sh agent` and `orch.sh autopilot` verb starts with less to load. Doctor now reads Junie's newest log for the unrecognised-model check only when some role has a Junie model set, and the search for the log naming the newest Junie session reads at most the newest 5 logs. When more than 5 logs exist and none of the newest 5 names the session, the `junie session: cannot tell` line now says `none of the newest 5 logs names session <id>`.

## 7.4.19

Every `orch.sh` noun now runs its git at the top of the checkout it was handed. The dispatch builds one run context (the checkout root, the git adapter bound there and the environment) and hands it to every noun, so the agent noun's `show` and `get`, `parallel`, `route`, `issue` and the other verbs that used the process's directory now answer for the checkout's root wherever they run. The Checkout module's new `BoundCheckout` handle replaces the eight helpers that rebound a git adapter at a path, and the read of a checkout's git folder now resolves a relative path one way for its pointer read and its fallback.

## 7.4.18

Doctor no longer reports every failed read of the repo's default branch as `GitHub cannot see <repo>` with a `git remote set-url origin` remedy and exit 1. That FAIL is now kept for a read whose gh text says the repo is not there (`Could not resolve to a Repository` or `HTTP 404`). Any other failed read - a rate limit, a 5xx, a dropped connection, an HTTP 401 or 403, or no text at all - is the warn `the repo's default branch could not be read: <reason>`, with no remedy, and doctor's exit stays 0 for it.

## 7.4.17

`review ci` now reads every page of the rules a base branch's rulesets apply, 100 to a page, so a `required_status_checks` rule listed after the 30th keeps the CI grace instead of being missed.

## 7.4.16

`orch.sh audit report` and `orch.sh audit file --run` now refuse a cited area file holding a line that starts with `@@` and is neither a `@@ finding <k>` header nor `@@ none`, with `orch: <name>.md line <n>: not an area-file line: <line>`, before anything is written or filed. Before, such a line - a diff hunk header quoted in a finding's Evidence, or a mistyped header like `@@ finding 1 - title` - silently ended the block, so the report and the filed issue lost the finding's later fields, or the run died naming the ranked file for a fault in the area file.

## 7.4.15

`orch.sh doctor` no longer fails every role with no Junie model set when the
newest Junie log names `inherit` as an unrecognised model value. `inherit` is
the agent setting's word for no model set, whether the key is unset or holds
the literal word, so it names no role's model; any other value Junie did not
recognise still fails the role that has it set, with the same remedies.

## 7.4.14

`orch.sh autopilot start` now refuses a closed issue before any write, with
`orch: issue #<n> is closed` as `autopilot resume`, `reply` and `sync` word
it, instead of posting the plan comment and adding `orch:spec` to an issue no
watcher will ever pick up. A closed issue is refused before the ready-label
and phase-label refusals and before the plan is checked.

## 7.4.13

The finished sweep no longer removes a side checkout that holds a done, merged flow while it is on another branch or a detached HEAD. Such a side checkout is finished only on its flow's recorded branch; on any other, `side-checkout prune`, the sweep inside `side-checkout add` and the watcher's housekeeping skip it as `on <branch>, not the flow's branch <flow branch>` (`on no branch, ...` when detached) and leave its worktree, its flow's state and every branch in place, and `doctor` stops calling it finished.

## 7.4.12

A rerun of `branch create` on a flow's branch already made now completes the
branch's record - its base and base SHA, each from flow state and only where
the record lacks it - so a record write git refused, or a process killed before
it, no longer leaves the flow's branch read as a foreign branch while every
rerun reports success. A rerun whose write git refuses again fails with git's
status and prints no branch name.

## 7.4.11

A watcher no longer starts the next phase of an issue, or its sync, while the
session this clone started for it earlier has not yet exited. The tick now
skips such an issue silently, before reading it, until that session's wrapper
is gone, so an exiting session's wrapper no longer stops the next session's
verification runs or takes its GitHub limit hit file, and two sessions never
work in one side checkout. The glossary's Pickup rule states the wait.

## 7.4.10

`spec-review check` and `spec-review apply` now refuse an anchor that matches
at two overlapping places, such as `| --- | --- |` in a three-column table's
separator row, as they refuse any other ambiguous anchor - in the body as read
and after the earlier items' edits - so an edit never lands at a place its
writer did not choose.

## 7.4.9

`orch.sh base set <branch>` now refuses a name that is not a valid branch name, such as `release-*`, with `<name> is not a valid branch name - nothing was set`, before origin is asked and before anything is written, as `base set --flow` already did; a pattern can no longer become the checkout's base branch. Every check that asks whether origin has a branch (both `base set` forms, `branch retire`, the fork's start of `branch create` and `branch off`, and doctor's base and flow-upstream checks) now answers about exactly that branch: a pattern, or a name that is only the tail of a deeper branch on origin, answers no.

## 7.4.8

The docs linter's fragment rule now refuses on the PR what `scripts/version-bump.py` would refuse on `main`: a PR carrying the `no-version-bump` label that adds any file under `changelog.d/` but `.gitkeep` is flagged, and each plugin manifest at HEAD must pass the version-bump script's own check of its version line - exactly one line holding `"version"`, that whole line a MAJOR.MINOR.PATCH version line - whatever the label.

## 7.4.7

Git reads the plugin relies on now answer the same under any user git config: the clean-tree check sees untracked files under `status.showUntrackedFiles = no`, so a side checkout or ticket worktree holding untracked work is no longer removed; finding triage's Lines fate reads the file's own zero-context hunks under `diff.interHunkContext` or a `textconv` driver, and its commit lists hold commits only under `log.showSignature` and `log.follow`; and the verification tree state hashes git's own patch under `diff.external` or a `textconv` driver. The resolver's dirty-tree test names its untracked mode too. Under default config nothing changes, and recorded tree states still match.

`pr open` and `pr publish` now ask GitHub whether the branch already has an open PR before they create one. When an earlier run opened the PR but did not record it - a label that did not land, gh printing no PR URL, or a state write that failed - a rerun records that PR and updates its title, body and missing labels instead of dying on gh's refusal of a second PR. Fork PRs from a branch of the same name are ignored. `pr publish --draft` turns a ready PR it finds back into a draft, and without `--draft` a draft PR it finds stays a draft. The gh fake now refuses a second open PR from one head into one base, as GitHub does.

## 7.4.6

The docs linter's gh calls rule judges each gh call on its own text. A call starts only where `gh` starts a word, so prose such as "through each issue <n>" draws no finding, and a call's text now also ends at `&&`, at the next gh call, and, inside a fenced code block, at its line's end (a trailing backslash joins the next line) or the fence's closing line. An unpinned call beside a pinned one, or beside another command's `-R`, is now reported.

A verification run whose command writes into its own checkout - a coverage or junit report, a rewritten snapshot or lock file - is now delivered on the next call instead of being discarded and run again, and a run stopped at the ceiling after such writes is delivered as failed. A live run on a changed working tree is still stopped and replaced, now with an `orch:` line saying so; when the tree changes again under that replacement, the call stops it and exits 1 naming the remedy, instead of restarting the command on every call. A discarded finished result is announced too.

## 7.4.5

A watcher's stop that could not land, and that a later tick's stale cleanup finishes, now lands as the stop that opened it: the stop record keeps its opening stop - the kind, phase and detail of the first attempt - and every resumed attempt runs with it. A refused issue whose claim release failed no longer gains a false "the session's process is gone" failure comment, a failed pickup step whose stop comment errored keeps the step's own reason, and a stop comment that landed is never posted twice. A stop record with no readable opening stop, such as one an older version left, is still finished as stale cleanup's own failure stop.

## 7.4.4

The Bash hook's heredoc reader skips the `-` of a `<<-` opener with an explicit conditional, `start + 1 if strip_tabs else start`, instead of adding the strip-tabs flag to the integer index, so the arithmetic reads without knowing that a bool counts as 1. Nothing changes in behaviour.

## 7.4.3

The Bash guard hook module spells its heredoc reader's return type `Tuple[Optional[Heredoc], int]`, with `Tuple` imported under its `TYPE_CHECKING` guard, so every tuple annotation in the `orch` package takes the same shape. No behaviour changes.

## 7.4.2

Rename the docs linter's width rule module from `shell` to `width`
(`orch.docs_lint.width`), and its test module to `test_docs_lint_width`, so
the rule is found under the name of its subject. No behaviour changes.

## 7.4.1

The Bash guard's poll check now consumes the queued heredoc bodies in a helper of its own, leaving its character loop flat; what the guard refuses and allows is unchanged.

The hook payload reader no longer reads `permission_mode`, a field no hook has read since the Bash guard dropped its bypassPermissions branch. No hook behaves differently.

## 7.4.0

The Bash hook keeps one guard, the pgrep/pkill poll deny, read through a short, deliberately approximate check: a `pgrep` or `pkill` word (or a path ending in `/pgrep` or `/pkill`) anywhere outside single quotes and quoted-delimiter heredoc bodies is refused, and the refusal now says to put a mere mention in single quotes or a `<<'EOF'` heredoc, since double quotes do not hide it. The stdin-read guard is removed on every host, with the bypassPermissions `exec </dev/null` rewrite, so the hook no longer refuses a bare `cat` or `read` nor rewrites any command; the agent instruction line is the fallback. The 1,140-line command walker and the `orch.shell_code` scanner are deleted, the docs linter's early-exit-pipe rule with them, and the width rule judges every `#` line of a shell file as a comment. ADR-0074 records that the guard is approximate on purpose and that its misreading of an unusual shell form is not a finding. Closes the review nits #5859 and #5860.

## 7.3.291

The gh adapter's paged GraphQL read names the local holding its `-f` flag tokens `raw_variable_args`, after what it holds, and the docstrings of `adapter_of` and the branch noun's `_Run.bound` now say a gh adapter or repo pin is used "when one was handed in", not only when a test hands one in, since the autopilot's side run hands one in too. Nothing changes in behaviour.

## 7.3.290

The base module's tests build their gh fakes inline or through the conftest's `fake(seed)`, rather than through a local `fake_gh` helper that replaced one line with one call. A shared builder for the tests' gh fakes was weighed and declined, and is recorded as out of scope. Tests only: no change in behaviour.

The test-value tool's docs now cover every skip raised in a `unittest.TestCase` method's body - `self.skipTest()`, `raise unittest.SkipTest` and `pytest.skip()` - not only `self.skipTest()`, as the 7.3.287 entry said. Each such skip is recorded and measured: unittest's run loop catches it and pytest's unittest plugin keeps it and reports it as a skip, so it reaches the tool's call wrapper with no exception. The call wrapper's skip-rule comment now calls that record the rule's known gap, a real skip whose lines are no measurement, rather than grouping it with the xfail. The tool's behaviour does not change.

Four test-only readability fixes. The checkout tests' `walked` fixture writes all four side-checkout markers in one block, in the order its docstring lists them: alpha, padded, two and t9. The Standing tests' two limit-stop tests for comments that cannot be read are one test, `test_comments_that_cannot_be_read_fail_a_limit_stop_writing_nothing`, parametrized over its gh-fails and unparsed-comment rows, both checking the store with `seed.settled()` and the whole exit code, stdout and stderr. The hooks-core tests' refusal-message regex is renamed from `BARE_NAMES` to `BARE_NAMES_REFUSAL`, and the comment that explained the old name is gone. The autopilot-up failed-build test names the options `up()` is run with `options`, as the order test does. No change in behaviour.

## 7.3.289

The Bash hook now denies a `pgrep` or `pkill` that bash runs after a `#` comment or a `<<` in unquoted backtick text, such as ``x=`echo #`; pkill x``. A comment there ends at the backtick that ends the text, and a `<<` there queues no heredoc, so the code after the closing backtick is checked. The docs linter's shell reader ends every quote, `${`, `$(` and arithmetic frame opened in backtick text at the backtick that ends it, and reads comments and `<<` there the same way, so a quote left open in backtick text no longer hides a pipe from the early-exit-pipe rule.

`width.py <file>...` without `--root` refuses a git that cannot start (#5849)

The per-file form of the width rule without `--root` now reads each file's
repo root with the root read that keeps git's refusal. When git cannot start
it refuses once, before printing any finding: `width.py: git could not be
started (<reason>) - install git and put it on PATH` on stderr, nothing on
stdout, exit 1. Any other failed root read still means "in no repo", and the
`--root` forms need no git. The lens bench's outside-a-checkout test and its
two git-cannot-start tests now share one fixture helper.

Root cause: the git adapter's `toplevel` read collapses every failure, a git
that cannot start included, into "none", which the width rule read as "in no
repo", silently skipping every file at exit 0. Fixed at the width rule's
per-file form; the dev width hook and the plugin hooks fail open by contract,
and every orch.sh noun's caller runs behind root resolution's own refusal.

## 7.3.288

The Bash hook now denies a `pgrep` or `pkill` that bash runs after a quote left open inside backtick text, such as ``x=`echo 'a`; pkill x``. Its command walker ends backtick text at its first unescaped backtick, as bash does, closing every quote or `$(` opened inside it, in a backtick substitution inside double quotes or a `$(`, in unquoted backtick text, and in such text an earlier part of the command opened. An escaped backtick or backslash pair there still closes nothing, so a pkill that bash quotes, as in ``x=`echo 'a\`; pkill x'` ``, keeps passing.

## 7.3.287

The test-value tool's docs now say that a `unittest.TestCase` method calling `self.skipTest()` is recorded and measured: pytest's unittest plugin keeps that skip itself, so it reaches the tool's call wrapper with no exception. This corrects the 7.3.258 entry's claim that the tool "records and scores exactly as before", which did not hold when it was released: since 7.3.258 such a skip has been recorded and measured. This change does not alter that behaviour; the module docstring, the skip-exception tuple's comment and the call wrapper's skip-rule comment now say so. The runner test is renamed to `test_the_runner_records_only_the_tests_whose_call_ran_and_fails_only_a_setup_error`, so its name states both claims it asserts.

## 7.3.286

The autopilot up tests now read the `exec` verb only through `step()`: a new
`execs` helper beside `ups` lists the busy probes run, and the busy-probe
fixture filters through `step()` too. The order test's build filter names an
argv `argv`. No behaviour changes.

## 7.3.285

The gh fake's own labelled-listing cut tests are one parametrized test, every plain gh fake in the suite is built by conftest's `fake(seed)`, and CONTRIBUTING's Develop section and the `seed` fixture no longer name gh fake layout tests that do not exist.

The Review record's mid-redo fallback reads more plainly: its redo count is bound with a conditional expression, so it only ever holds a redo count or None. Its tests define the `state_reads` fixture above its first user and pin that an empty flow state handed over counts as no redo in progress, and redo's malformed-record refusal test states each row's budget in its own column. No change in behaviour.

## 7.3.284

The hooks' entry-pattern helpers `entry_pattern` and `holds_entry_name` now refuse a bare string given as entry names with a `TypeError`, rather than reading it as one name per character and building a pattern that matches almost any prompt; `names_entry_point` is refused through `holds_entry_name`. The grilling hook's `trigger` and `orch_interview` getters are documented in the same words as the quick-implementation hook's `lift_trigger`, and the test conftest's `no_entry_pattern` fixture no longer shadows the file-level `refuse` helper.

## 7.3.283

The lens bench's `run` no longer reports a git that cannot start as a bench directory outside a git repo. Where git cannot start (status 127), it refuses with one line, `lens-bench.py: git could not be started (<reason>) - install git and put it on PATH`, the refusal orch.sh dies with, and passes none of git's stderr through. The refusal and its reason parse now live once, in the git adapter's `cannot_start_refusal`, which the checkout-root resolution and the lens bench both use; orch.sh's own death line is unchanged.

## 7.3.282

The Bash guard's `$$`-pairing hook tests are tidied: the parametrized deny test is renamed to cover both its paired and its unpaired dollar runs, and the heredoc `$$(pkill x)` pass case is a row of the parametrized pass test rather than a one-case test of its own. No change in behaviour.

## 7.3.281

The CHANGELOG's 7.3.262 entry now names `review-pass known-items`, not `review known-items`, as the command that stopped stripping CRs from the PR body and comments itself.

## 7.3.280

The default-branch lookup's carrier now names the environment, handed gh
adapter and handed repo pin its rebinding uses as keyword-only constructor
parameters, which `of()` passes in, and its docstrings no longer claim only a
test hands in the gh adapter and pin. The base module's tests build every gh
fake through one shared helper. No behaviour changes.

## 7.3.279

The retire check in the spec-review apply tickets tests is now an assertion
helper, `assert_retired`, with one assert per check, so a failing retire test
reports which check failed: a sub-issue left linked on the spec issue, or which
ticket was not closed as not planned. No change in behaviour.

## 7.3.278

The `gh` adapter's paged GraphQL helper now takes its GraphQL variables as bare `name=value` strings and passes each one raw (`-f`) itself, and names its parse and its cut at the issue-list limit as separate steps. The gh calls behind `issue next` and the quick autopilot's candidate listing are unchanged.

## 7.3.277

The checkout scan's tests share one read-only repository: the module fixture `walked` now plants the side checkouts `padded` (marker `012`) and `two` (a marker of two lines) and gives ticket worktree t9 a copied marker `9`, and the classify test's expected rows assert each checkout's marker issue. The second repository the `marked` fixture built, and its two tests, are gone. No change in behaviour.

## 7.3.276

The archive test for an orchestrator directory that cannot be listed now
scopes its listdir refusal to the one archive call it guards, in a
`monkeypatch.context()` block, in place of lifting every patch with
`monkeypatch.undo()`.

An unparsed comments read now gives one reason, `its comments did not parse`,
everywhere a reason is given: `comments.trusted`'s death, the Doctor's flow
handoffs check, finding triage's bundle member read and Standing's timeline
read all build it from one shared constant. Standing's death for that read,
which said `the comments could not be read`, now reads `could not read issue
#<n>'s comments to <purpose>: its comments did not parse`.

## 7.3.275

`orch.sh base show`, `base clear` and plain `base set` read the checkout's base setting once per run, after any write, and hand that one value to the base note and the active-flow note, rather than reading it again for each. Nothing they print, refuse or exit with changes (#5802).

## 7.3.274

The Bash hook's command walker reads backtick backslash removal through clearer names, with no change in which commands it denies or passes. The escape function is now `_escape_at`, returning an `_Escape` record of the characters it takes, the code bash reads of them and whether the removal drops the backslash, with each outcome named at its return. The characters the removal drops a backslash before are named removal targets, the odd-backtick test has one spelling, the extra `_QUOTE_KINDS` constant is gone, and a `$` run is counted from the positions of the backslashes the removal dropped, recorded as they are read. Four new deny cases pin `$` runs built from several dropped backslashes and the escape outcomes no case reached.

## 7.3.273

The merged-PR backstop for a finished checkout checks for a recorded PR once, through `close_missed_finish_read`, which returns the default branch and the merged PRs that may close the issue. Its three recorded-PR failed-read tests are one parametrized test, and a new test proves a flow-less checkout closes only through a merge whose head is exactly its branch. No change in behaviour.

## 7.3.272

The autopilot tick tests read files through the shared `read_raw` and build their unsyncable done issues in one `done_prs_unsyncable` helper.

## 7.3.271

The autopilot up tests drop duplicated and vacuous coverage, read a recorded call's compose verb in one place, and `Up.project` names the build's `fresh` flag. No change in behaviour.

The real gh adapter's contract tests now name each value once and write each assertion one way, with no change in behaviour: the two start-failure reasons are `MISSING_REASON` and `NOT_EXECUTABLE_REASON`, every listing-unparsed refusal asserts through the test-local `LISTING_UNPARSED`, the single-record refusal test carries its own `answer` parametrization in place of a one-user module-level mark, and the null-merge-time test is named for the null GitHub sends.

The duplicated session-start hook entry tests and payload reader tests are folded into the tests they repeat.

## 7.3.270

The doctor tests read more plainly, with no change to doctor: the finished-check read-count test asserts the record reads and base-setting reads it adds as two named values, one helper writes the canonical triage-labels doc and returns its path, another gives the capabilities reference's path, and the once-per-run branch-existence test no longer asserts again the report lines another test pins.

## 7.3.269

The spec-review modules now name `batch.md` and `tickets.md` in their messages and parser labels through the Round directory module's `ROUND_BATCH` and `ROUND_TICKETS`, so renaming either round file is a one-line change; every message stays byte for byte the same. The spec-review noun reaches the Round directory module in one import shape, the apply verb names the fetched spec copy's path before validating it, the Round directory module's docstring states the rule for round-file checks that do not refuse through `Round.require` in place of a single exception, and a test duplicating another is gone.

## 7.3.268

The default-branch lookup's carrier now keeps its answer through its own `kept_default` method, so no code outside `LookupAdapters` touches its memo, with no change in behaviour. In the tests, one `CountingGit` serves the suite: doctor's per-method wrapper moves to the shared fixtures and the base tests read their counts through it. The base tests' helpers build each checkout and gh fake once, and two lookup tests that repeated the carrier tests go, their no-output check kept on the carrier test of a failed GitHub read.

## 7.3.267

Test locals that took the name of a helper or fixture defined in the same
module are renamed, in the shared conftest, the doctor tests, the git adapter
tests and the pr open publish tests, so none reads as a call to that helper.
The shared test helper `orch_from_elsewhere` is now `orch_branch_from_elsewhere`,
naming the `branch` noun it runs, as `orch_issue` and `orch_pr` name theirs.
No behaviour changes.

## 7.3.266

Every `orch.sh` noun run where `git` is missing from the PATH, or present but not executable, now ends in one line, `orch: git could not be started (<reason>) - install git and put it on PATH`, instead of a Python traceback. The git adapter no longer raises for a git that cannot start: every operation answers its ordinary failure value, a read its None and a command a status-127 failure. In the test fakes, a `FakeGit` subclass's overrides now apply through a view of another checkout bound with `at`, where they used to be silently lost. The git adapter's module docstring now names every caller of `toplevel` and `is_ancestor`, and two redundant adapter tests are folded into their neighbours.

## 7.3.265

The test suite no longer fails at random with a `shutil.Error` on a missing `maintenance.lock`. Every repository the tests build from conftest's shared git templates now starts with git's background maintenance off (`maintenance.auto = false`, `gc.auto = 0`), so no background `git maintenance run --auto` is still writing in a repository while a fixture copies it. This covers the Verification, docs-lint changelog, lens bench and autopilot up fixtures, which copied a repository they had committed in without turning maintenance off; `origin_clone` no longer turns it off itself, since its repositories inherit the setting. Test-only: no command's behaviour changes.

## 7.3.264

Test-only readability fixes around the Branch record tests. The Branch record module's two unreadable-config death tests are now one test, parametrized over its one-record and every-record reads, each still asserting its own death. The shared read-counting FakeGit counts its base-setting reads with a plain `if`, and is renamed from `VerdictReadCounting` to `ReadCountingGit`, after the git reads it counts rather than the side checkout's finished verdict, which is now one of its users; CONTRIBUTING names it by its new name.

## 7.3.263

The completed close reason is now named once, as `COMPLETED` in the gh adapter (`orch/gh.py`), where it was the ticket module's own constant and a bare `"completed"` literal everywhere else: the ticket noun, finding triage, the issue noun's close, `pr`'s missed-close repair and the gh fake's default close reason all use it. `ticket_edge_preconditions` takes the parent and sub-issue listing keyword-only and holds the one check that it is handed both or neither, so a direct call handed half the pair raises before any GitHub read rather than wording a refusal as `#None`. The ticket landing tests' `reclaim` helper takes an optional gh, and the reclaim test that records closes calls it instead of copying its body. No command's behaviour, output or exit code changes.

## 7.3.262

Internal cleanup of the handoff section parser, with no change in what any command prints. The parse lookup is renamed `heading_section`, so it no longer reads one letter away from the parser `sections_of`. Every `## Autopilot` line the code builds is spelled from one constant. The ticket module's `## Ticket` heading check now asks the parser's `section_count` instead of repeating its CR, fence and heading rule. `review-pass known-items` no longer strips CRs from the PR body and comments itself, so the parser's rule (drop each line's trailing CR) is the only one on that read. Comment splitting stays CR-blind now that the strip is gone, so a CRLF comment still splits where its LF twin does.

## 7.3.261

The hooks' entry-point helpers take their names in one shape: `entry_pattern` in `orch.hooks.core` now takes the entry names as a sequence and joins them itself, as `holds_entry_name` and `names_entry_point` already did, and `names_entry_point`'s getter parameter is named `build_pattern`. Each pattern getter is paired with the names it is built from in one private wrapper beside it - the grilling hook's `_names_trigger` and `_names_orch_interview`, and the quick-implementation hook's `_names_lift` - so no call site restates the pairing by hand. The grilling import-cost test is folded into the guard import-cost test, now named for any hook call that returns at once. No hook's behaviour or import cost changes.

## 7.3.260

The Review record module's mid-redo fallback read and its tests are tidied, with no change in behaviour: the fallback read's local for the flow state values it uses is now named `redo_state`, the terminal-record fallback test counts flow state reads in place of two tests that repeated its cases, and each flat/retired malformed-record pair in the doctor and redo tests is one parametrized test with its message written once.

## 7.3.259

The Junie doctor's checks are restructured, with no change in what `orch.sh doctor` prints or how often it reads each Junie log. The function that runs both checks now does their shared log read: the session check only finds the session id, a separate step reports the session's agent runs from the lines it is given, and the unrecognised-model check takes the newest log's lines as a list and reads no log itself, so its docstring no longer misstates when that log is read. The agent tests' Junie log reader patch is renamed `patch_junie_log_reader`, a name that covers both its jobs, and the unreadable-newest-log test now pins its read counts.

## 7.3.258

The test-value tool (`scripts/dev/test_value.py`) is plainer to read, and it
records and scores exactly as before. Its tracing plugin's call wrapper now
decides the call-phase skip rule on its own: a test body that raised pytest's
skip exception or `unittest.SkipTest` writes no traced record, and an xfail
keeps its record. The logreport hook only collects failed items. The scoring's
zero-coverage guard tests whether the function was measured directly, instead
of a double negative. In the tool's tests, one test is renamed to say what it
asserts, and the count-2 `Not measured:` line is written inside its one test.
A dynamic pass that loses an xdist worker's shard still does not fail: its
functions are already reported as not measured and are never candidates.

## 7.3.257

Internal tidy of the gh adapter's issue listings and their test fake, with no change in behaviour: one `effective_issue_list_limit` helper now gives the lesser of the issue-list limit and GitHub's search cap to the limit warning, both paged GraphQL listings and the fake's labelled-open listing, and both paged listings run through one private helper with their argv and warnings unchanged. `FakeGh.pr_comments` now lags as `FakeGh.issue_comments` does, so PR-comment test cases plant their answer through the fake store's lag and the per-test `PlantedPrComments` subclass is gone. The fake has its own test module, which pins its labelled-open cut, its PR comments lag and its open-blockers read failing on an issue the store does not hold, as gh does.

## 7.3.256

The side-checkout teardown site now gives only the refusal's error as its second return item - empty when the checkout is removed or git refuses the removal - so prune and the `remove` path's relayed `die` name it `error`; the archive output is still printed and no longer returned. `side_checkout_remove_worktree`'s docstring now claims only git's removal refusal and its remedy, and names the callers that word the teardown's other refusals. A `SideCheckoutRun.of` constructor builds every side-checkout run - autopilot's sweep and add, the side-checkout noun's add and prune - taking the environment once. No message or exit status of `side-checkout prune`, `remove`, `archive`, `/orchestrator:finish` or the autopilot sweep changes.

## 7.3.255

A `spec-review apply` run whose ticket answer retires the breakdown now lists the spec issue's sub-issues once: the retire is handed the listing the run already read, on a first run and on a resumed one, where before it listed them again. `ticket retire <parent>` and redo's retire keep reading their own listing. In the same module, the autopilot run kind's local is named `autopilot_run`, one helper owns the `<option> needs a value` refusal for the apply's options and `--resume --round`, and the run mode is passed by keyword, with no change in behaviour.

## 7.3.254

Bind git adapters at a checkout root the same way everywhere (#5702)

The default-branch lookup's adapter carrier, `LookupAdapters`, gets a
rebind method, `at(root)`, which returns a fresh carrier bound at `root`
that keeps the handed gh adapter and repo pin. The branch and pr nouns'
`_Run.bound` call it in place of rebuilding the carrier themselves, so the
pr noun's merged-PR backstop can no longer drop a handed gh on rebinding
(#5671). The discard sequence reads a merge in progress through the
`merge_in_progress` wrapper, as it reads a rebase in progress (#5670), and
locals holding a bound git adapter are named `<place>_git` - `root_git`,
`path_git`, `main_git`, `worktree_git` - instead of `checkout`, `main` or
`worktree` (#5672). No behaviour changes.

## 7.3.253

A doctor run now reads each local answer once: each side checkout's git pointer, the local default-branch fallback, the base setting, origin's URL and each command's PATH lookup are each asked once per run, where some were asked two or three times. The checkout scan now carries each side checkout's marker issue, so `side-checkout list` and the autopilot side-checkout lookup no longer re-read the marker. The repo pin keeps the origin URL it read, and doctor's origin check reads it from the pin. Every Doctor memo is now made one way, with `functools.cache`, and the module docstring lists every kept answer. Doctor's report and exit code are unchanged.

## 7.3.252

The Bash hook's command walker now reads the quoting inside backtick text the way bash reads it after its backslash removal: a backslash before `$` or `\`, and before `"` in backticks inside double quotes, is dropped before the inner command's quoting is read. So a `pgrep` or `pkill` that bash runs after backtick text such as `` x=`printf \$'it\'s'` `` is now denied, where it was hidden before, and a `pkill` inside an ANSI-C span that `` `echo \$'...'` `` opens is no longer a false deny. `$(` frames, a heredoc body's backtick `\"` and a `` \` `` keep their reading. In the same module, each text frame kind's properties are now lookups by kind, the quote opener characters have their own constant, one odd-run helper serves the ANSI-C opener and the line continuation check, and the heredoc record's always-zero frame depth is gone, with no change in behaviour.

## 7.3.251

`orch.sh branch sync --finish` now asks once whether the local origin/<base> resolves: its guard is the one check, and the newest merge's second parent is then checked for ancestry against the origin/<base> ref the guard already resolved, in place of the shared "on origin's base" helper, which built and checked that ref a second time. A second parent git cannot read is still refused with the same "not on origin/<base>" line. No message, exit code or output changes.

Renamed the liveness helper `stop_ready` to `stop_record_make`, so the autopilot tick's stop shows that the call makes the run directory and the issue's stop record. No change in behaviour.

## 7.3.250

The temp-file helper `temp_text_file` now defaults its maker parameter to
`tempfile.mkstemp` and calls it directly, the same shape as the other
functions that take a temp-file maker, instead of defaulting to `None` and
picking the real maker at each call. No caller changes, and every call behaves
as before.

## 7.3.249

The doctor's flow handoffs check, when an autopilot flow's handoff comments cannot be read and gh gave no reason, now prints `could not read issue #<n>'s handoff comments: its comments did not parse`, the reason the other comments reads that give one use (`comments.trusted`, finding-triage's member read). It used to say gh's output was not a comment list, which was wrong when the list was fine but one comment's body was no text. A gh failure still prints gh's own reason.

## 7.3.248

The markdown code-fence rule's docstring (`fenced`, in `orch.markdown`) now
ends its refused-opener exception with a full stop and opens the closing rule
with "The fence closes only on a line that...", so the closer clause no longer
reads as if it meant the refused text line. The docstring is rewrapped to 79
characters. No behaviour changes.

## 7.3.247

The verification noun's test that `verification stop` stops the live runs of a
checkout and its ticket worktrees now starts its runs through `side_runs` and
checks its stop through `stop_outcome`, like the other stop tests, and sits
beside them. What it checks is unchanged.

## 7.3.246

The host capabilities reference's subagent pool fallback now records what a
quick autopilot run through T3 Code found. `delegate_task` cannot start one of
the plugin's agents, so its first tier does not fit, and a pool takes
foreground batches. A foreground Agent call that comes back as a background
launch is never started again: the pool reads its report from the completion
notice and starts the next subagent in its slot.

## 7.3.245

Archiving a flow - with `archive`, by `init` over a done flow, or by a side checkout's teardown or sweep - no longer half archives it when the checkout's `.orchestrator/` cannot be listed. The archive used to treat a failed listing as empty, move `state.json` alone and report success, leaving the handoffs and other entries stranded. It now dies with `orch: could not list <orch> - nothing was archived` before any archive directory is made or any entry moves, so the flow stays whole and a rerun archives it.

## 7.3.244

The docs linter's shell scanner and the Bash guard's command walker now pair
`$$` as the PID, as bash does: a `$` opens `$'`, `$(`, `$((` or `${` only when
it ends an odd run of unescaped `$`. The scanner no longer reads `$$'...'`, `$$(` or
`$${` as opening a quote, substitution or expansion, so the width and
early-exit-pipe rules get the right top-level verdict on the lines after them,
and the guard now splits `echo "$$(x"; pgrep y` into two parts and tests
`pgrep y`. In the scanner, the queued heredoc's fields are read by name, and a
heredoc body line resets the continuation flag plainly.

## 7.3.243

The spec-review apply verb now lives whole in its own module, `spec_review_apply.py`, behind one entry: its usage line, one option table (each value option declared once, with whether its value is a file the saved answer copies), the argument parse and checks, the `--resume` re-parse and the run. The spec-review noun hands apply off in one line, the options record is finished before the run reads it, and a run checks its round directory and builds its Round once. No message, exit code or order of checks changes.

## 7.3.242

The archive concept now lives in the archive noun's module: which
`.orchestrator/` entries a flow leaves behind, where a flow is archived, the
archive directory and move, the archive itself and its ticket-worktree refusal.
`orch.sh init` archives a done flow without loading the side-checkout module.
Nothing a user sees changes, apart from `orch.sh init`'s death when the
checkouts cannot be read, which now reads `could not read the checkouts -
nothing was archived`, as `orch.sh archive`'s does.

## 7.3.241

`orch.common` is split by concept, leaving it only the primitives every run
uses. The markdown code-fence rule moves to `orch.markdown`, the jq emulation to
`orch.jq`, `SPACE_CLASS` to `orch.space_class` (now derived from `SPACE`), slug
normalisation into the slug noun's own `orch.slug`, the temporary text file to
`orch.temp_file` (an ordinary context manager), and the helpers that take the
git adapter to `orch.git_helpers`. No re-exports remain. Every command's output,
exit code and message is unchanged, and so is the hooks' import cost.

## 7.3.240

The CI module's classification of a PR's checks is now a `Verdict` record, its
word and its unindented details, rendered to printed lines in one place, so
`review ci`, `pr ready`, `review ready` and doctor's CI check no longer parse
that printed form back. What they print, and their exit codes, are unchanged.

## 7.3.239

The git adapter no longer spells where a command runs into its operation
names: `at(path)` binds it to a checkout, and each operation (`fetch_branch`,
`current_branch`, `toplevel`, the worktree, rebase, merge and discard
operations, and the rest) exists once, running where its adapter is bound, in
place of some twenty `*_at` twins. `git_common_dir()` now answers the absolute
common directory. Every command handed a checkout root now reads it, and the
repo it pins, through one adapter bound there, so it reads that checkout
correctly from any process directory: `agent set`, `clear`, `sync` and
`definition`, `archive`, `audit begin`, `base set`, `branch create`, `off`,
`busy` and `sync`, `doctor --flow`, `init`, `pr open`, `draft` and `ready`,
`redo review` and `spec`, `review ci`, `ready`, `rerun` and `resume`,
`review-pass begin`, `status`, `ticket close`, `merge` and `reclaim`,
`ticket-worktree add`, `list` and `remove`, `verification run` and `stop`, the
`autopilot`, `breakdown`, `handoff`, `phase`, `spec` and `spec-review` nouns,
side checkouts, the edit guard, the width hook and the lens bench. FakeGit seeds one git fact once per
checkout, through `fake.at(path).seed(...)`.

## 7.3.238

The review loop's terminal-state classification now has one entry point that
answers its word, detail and the record it read, which `review terminal`,
`review resume`, `redo review` and doctor's terminal-state check all read by
field, flow state read at most once. Nothing a user sees changes, apart from
the wording of `redo review`'s internal-error refusal, which now names
`review_terminal`.

## 7.3.237

Keep the once-per-run default-branch answer on the lookup's carrier

The default-branch lookup now keeps its answer, failures and fallbacks
included, on the carrier it is handed, so every later lookup on that carrier
asks GitHub nothing more, checks the name no more and reads origin/HEAD no
more. The pr noun's `DefaultOnce` proxy around the whole gh adapter is gone,
along with the side-checkout module's `_default_once` and its import of the
pr noun's internals: the pr run, the side-checkout run and the sweep's
merged-PR backstop share the answer through one `LookupAdapters` carrier.
Every verdict, message, exit status and GitHub call count is unchanged; a
run starts fewer git processes.

## 7.3.236

The spec review's round directory now has one owner: `Round` in
`orch/spec_round.py` takes the raw `<dir>` argument (`Round.given`, which drops
one trailing slash and refuses a missing directory), names every round file,
checks a required file (`Round.require`), lists the ticket files and owns the
fetched-copy rule (`fetched_file`, `base_file`, `take_base`). The spec-review
verbs, their batch, tickets and apply modules no longer spell a round file's
name or rebuild its path, and a `--resume` run builds one Round. The one visible
change: `orch.sh spec-review apply` and `apply --resume` given a missing
directory with a trailing slash now name it without the slash, as wait, prompt
and check already did (#5507).

## 7.3.235

The Bash hook now reads every host's payload through the hooks' one payload
reader and decides in one path: one scope test yields the command, and one
decision follows - a deny on any host, and the `exec </dev/null` rewrite only
under bypassPermissions off Antigravity. The payload reader gains the
`agent_type` and `permission_mode` fields, so no hook parses its payload
itself. Every hook decision is unchanged for any payload a host sends, and a
root-session Bash call still skips the JSON parse.

## 7.3.234

`ticket block` and `ticket unblock` now check their preconditions in two
GitHub reads - the ticket's parent, then that parent's sub-issue listing -
whatever the number of `--by` issues, instead of one parent read per blocker.
A spec review's `apply --tickets` run lists a sub-issues breakdown once and
hands that listing to its ticket checks and edge writes, so no edge item reads
GitHub again before it writes. Every refusal keeps its words; an issue both
closed and no sub-issue is now refused as no sub-issue.

## 7.3.233

A comment's body is now checked once, where the comments read normalises gh's
answer, for every issue and PR comment read: an absent body reads as empty
text, and any other body that is not text - `false` included - fails the whole
read. The reads that report an unparsed answer as "its comments did not parse"
- `orch.sh issue comments`, `orch.sh pr comments` and the review pass's known
items among them - now fail with that message on such a body. The issue
timeline read keeps its own wording, `could not read issue #<n>'s comments`
where it dies, and now also fails on a `false` body, which it used to read as
empty text, so such a body stops autopilot's standing chain and the handoff
fetch. A comment with no body is rendered with an empty body, and published by
`issue fetch --json` as `"body":""`, never as `null`.

## 7.3.232

The Autopilot session module holds each Limit pause kind as one `LimitPause` value - its file, the hour cap on a GitHub or early GitHub pause, and the wording and stream of the line naming it - so the cap is stated once and no caller pairs a pause file with the wrong cap. Nothing a user sees changes.

## 7.3.231

The gh adapter's issue and PR listings and its state, labels and body reads
now ask gh for one JSON array per line and read every answer through one
shared reader and a small builder per record, in place of four hand-made
line formats each with its own parser. The test double's stale answers are
seeded as the same JSON lines. No operation's signature or record changes;
the open-PR-bodies listing no longer refuses PR #0.

## 7.3.230

The planning-message hook no longer parses the payload of a Claude Code or
Junie call that names no planning entry point: it scans the raw text first and
returns before loading `json` and `re`, so most prompts and Skill calls start
faster. Its entry-point patterns, and the quick-implementation hook's
Antigravity one, are now built only once a prompt holds an entry point's name.
Every hook result is unchanged.

## 7.3.229

One `orch.sh doctor` run now asks each local answer once: it lists the
worktrees with one `git worktree list` instead of four and classifies each
checkout once, reads the triage labels doc and the capabilities reference once
each, and asks whether the flow's branch exists once. The report - every line,
its order, every verdict, the tally and the exit code - is unchanged, and a
`--flow` or `--env` run reads only what its own checks need.

## 7.3.228

`orch.sh issue next` no longer makes one GitHub read of every open ticket only to skip it: its listing of the ready issues is now one paged GraphQL read carrying each issue's parent, so sub-issues are dropped before any per-issue read, and each issue left gets one read of its open-blocker count alone. The Next issue rule, the output and the exit codes are unchanged.

## 7.3.227

`orch.sh doctor`'s Junie checks now list the Junie logs once and read them
newest first, stopping at the first log that names the checkout's session,
so each log is read at most once per run instead of every log in full and
the chosen log two or three times. The unrecognised-model check reuses the
lines already read and finds each value's `Allowed LLM names` line in one
scan. What the doctor reports is unchanged.

## 7.3.226

Sweeping finished side checkouts - `side-checkout add`, `side-checkout prune`
and doctor's finished check - now reads the base setting and every branch's
record once per sweep, not once per side checkout, and takes each checkout's
branch from the worktree scan instead of running `git symbolic-ref` in it.
`branch base-sha` reads its branch's record once, not twice. Verdicts, output
and exit statuses are unchanged.

## 7.3.225

The merged-PR backstop of `/orchestrator:finish` and the watcher's sweep now
reads a finished flow's recorded PR alone - the default branch and that one
PR - instead of the issue's creation time and a listing of every PR merged
since, so it spends less of the rate limit and never misses the recorded PR
on a busy repo. A failed or malformed read of that PR warns and closes
nothing.

## 7.3.224

With `auto-sync` on, a watcher tick no longer lists the open PRs when no open
`orch:done` issue can take a sync request - every one carries `orch:running`,
`orch:sync` or `needs-human` - saving one GitHub call per tick while a sync
session runs or a done issue waits on its human. Such a tick also skips the
fork-PR notice of the listing it no longer makes; a tick with an issue that
can take a sync request lists the open PRs once, as before.

## 7.3.223

`orch.sh verification stop <checkout>` now stops the named checkout's live
runs whatever way the path is written: `.` or another relative path, a path
through a symlinked directory, a path with several trailing slashes, a folder
inside the checkout, or the path of a checkout whose directory is gone. Before,
any spelling other than the exact root the runs recorded stopped nothing and
still exited 0. A relative path that cannot be made absolute, because the
working directory cannot be read, now makes the call fail with an `orch:` line
instead.

## 7.3.222

A run whose start-up stalls past the watch interval keeps its claim: once a
tick starts an issue's run, the issue's tick record names the run's process
rather than the tick's, so the next tick's stale cleanup, `orch.sh doctor`'s
claim check and `autopilot-up`'s busy listing read the starting run as alive
instead of failing it as gone. A run that dies before its run record still
reads as gone and is stopped as before.

## 7.3.221

`ticket reset`, and so `redo review`, now reopens only the sub-issues closed as completed: a ticket a human closed as not planned or as a duplicate stays closed and keeps its saved report, so the redone implement phase never builds descoped or duplicate work. The sub-issue listing carries each sub-issue's close reason as GitHub records it, and `ticket close` and `ticket reclaim` close a ticket as completed explicitly.

## 7.3.220

`scripts/autopilot-up.py` now builds each project's image before it checks
whether the project is busy, and its up no longer builds. A pickup the old
container's watcher started during a long build (above all under `--fresh`)
is now seen by the check and the project skipped as busy, instead of the
recreate killing that session unreported. A project skipped as busy has its
image built but its container not recreated; under `--force`, `forced:
killed` names what the check saw just before the recreate.

## 7.3.219

A handoff comment edited in the GitHub web UI, which GitHub stores with CRLF
line ends, now reads exactly as its LF twin: `phase advance`, `handoff
validate` and doctor no longer report every required section missing,
`handoff section` prints the section with no CR on its lines, and `autopilot
rounds` and `autopilot budget` read the plan comment's `## Autopilot` block
instead of dying. A CRLF handoff file on disk, a review record's `## Terminal
state` and the review noun's `## Filed` entries read the same way. One parser
now splits, CR-strips and fence-scans the text once, so a handoff report is
one pass over the handoff rather than several per heading. The fetched copy
of a handoff comment stays the comment's body byte for byte.

## 7.3.218

The Bash hook now reads bash's ANSI-C quoting, `$'...'`, as one quoted span in which a backslash escapes the next character, at top level and inside `$(...)` and backtick substitutions. A `pgrep` word in a message such as `git commit -m $'Don\'t poll with pgrep'` is no longer denied, and a real `pkill` after a `$'...'` span holding `\'` is no longer hidden from the poll deny or the stdin-reader deny.

## 7.3.217

A tick's stop that cannot finish - stale cleanup's failure stop or pickup's
stop, its comment landed but its claim release failing - no longer posts one
more identical failure comment on every tick. The stop now keeps its landed
record in `run/<issue>.stop` across ticks, so the next tick resumes from the
first write that did not land and the issue carries one stop comment. The
record is removed when the stop lands and when a tick takes a fresh claim on
the issue; a record that cannot be written leaves the stop running with none,
as before, after a warning.

## 7.3.216

The finished sweep (`side-checkout prune`, behind `/orchestrator:finish`, and
the sweep `side-checkout add`, the autopilot and the watcher run) no longer
deletes a ticket worktree left under a finished side checkout that holds no
flow. Such a side checkout is now refused at teardown, as `side-checkout
remove` and a flow-holding side checkout already were: the sweep warns `could
not remove side checkout <path>: ticket worktrees are left under <path> ... -
left as it stands`, keeps the checkout, its ticket worktrees and its branch,
carries on with the other finished checkouts and exits 1. `side-checkout
remove`'s refusal is unchanged.

## 7.3.215

A line opening with a three-backtick inline code span, such as
"```make test``` runs everything.", is now read as text, as GitHub renders
it, rather than as a code-fence opener: the Doctor finds a `Full
verification:` line below one, and the heading searches, the Standards reads,
the docs lint, the width rule, the audit render and the lens benchmark's code
spans read the lines after it. A tilde fence still opens whatever its info
string holds.

## 7.3.214

Every `orch.sh` command, plugin hook and the autopilot container's entrypoint
now run with `PYTHONSAFEPATH` set (or under `python3 -P`, Python 3.11+): each
entry script puts its own directory first on `sys.path` when the interpreter
left it out, instead of dying of `ModuleNotFoundError: No module named 'orch'`.
The caller's working directory still stays off `sys.path`.

## 7.3.213

The Bash guard now denies a `pkill`, `pgrep` or plain stdin read written on the backslash-continuation line of a `<<` line, or after a quote the `<<` line leaves open, such as `cat <<EOF \` followed by ` && pkill -f server`: its command walker, like the docs linter's shell-code scanner, starts a heredoc's body only after the `<<`'s command line ends, as bash does. The scanner reads that continuation line as code, so the early-exit-pipe rule sees a `head` there, and the code after the terminator gets no spurious continuation lead and is marked top-level.

## 7.3.212

A `gh` missing from the PATH, or present but not executable, no longer ends an orch command in a Python traceback: it is a gh failure like any other, so a command that dies prints `orch: gh could not <what>: gh could not be started (<reason>); run orch.sh doctor`, and the commands documented as never failing, such as `orch.sh default-branch`, fall back as documented.

## 7.3.211

`branch sync --finish` no longer records an old pull request's head as the base SHA when the branch holds no sync merge of its own, as after a human aborts a failed sync's merge. It now searches for the newest merge only among the branch's own commits, those not already on origin's base, so a merge commit in the base's history is never taken for a sync merge: such a branch is refused with "no merge commit ... nothing to finish; nothing was synced", nothing recorded or pushed. When origin's base does not resolve locally, --finish now refuses before the search with "origin/<base> does not resolve - nothing to finish; nothing was synced". A sync merge the branch did make, including an earlier one after an aborted later sync, is still found and recorded as before.

## 7.3.210

autopilot-up no longer prints Docker's `No such image` error and an `orch: warning: could not remove image` line after every rebuild on Docker's containerd image store: an old image Docker already removed during the up is now skipped, while one that still exists is removed as before, never forced, and a refusal still warns.

## 7.3.209

The Standards resolver's never-read test now also checks that CLAUDE.md is among the paths its recorder saw, so a recorder that stops seeing the resolver's reads fails the test instead of letting the check that AGENTS.md is never read pass silently.

## 7.3.208

The Standards module tests' docstring now says the never-read case is checked by the paths `standards_resolution` reads, rather than an ambiguous "it", and its list of cases ends with "and" before the last one.

## 7.3.207

The `review standards` help, the repo-setup doc and the Standards module's docstrings now name exactly which unreadable files make the Standards resolution fail: the root files up to and including the first that declares `Standards:`, and, with no declaration, the root files and hop-1 documents the crawl reads. A root file after a declaring one, and a hop-2 document, are never read.

## 7.3.206

The Standards module's helper `standards_unreadable` is renamed `standards_unreadable_rejection`, so its name says it builds a rejected resolution rather than asking a question about a path. Naming only: `review standards` and doctor's Standards declaration check behave as before.

## 7.3.205

The Standards resolver test named for rejecting an unreadable root file no longer holds the one case that rejects nothing: the case where a declaring CLAUDE.md shields an unreadable AGENTS.md is its own test, which also checks AGENTS.md is never read.

## 7.3.204

A root CLAUDE.md, AGENTS.md, CODING_STANDARDS.md or CONTRIBUTING.md, or a
document the Standards crawl reads, that exists but cannot be read now stops
the Standards resolution with `could not read <path>`, instead of being read
as an empty file and silently falling back to the next root file or the crawl.
`orch.sh review standards` dies with that message, and doctor's Standards
declaration check FAILs with it and a remedy to make the file readable.

The two tests of `review known-items` for an unreadable handoff and an unreadable review record are folded into one test, parametrized over the implement handoff, the plan handoff and the first review record.

## 7.3.203

Internal cleanup, with no change to any output, message or exit code. The
autopilot reads a session's hit file and a limit file through one shared
helper, `read_text_or_die` in `orch.common`: it answers the file's text, or
nothing when the file is gone, and dies `could not read <path>` when the file
exists but cannot be read. The two hand-written copies of that read, in
`hit_take` and `pause_held`, are gone.

## 7.3.202

More code paths no longer read a file as empty when it is gone or unreadable
after they checked it. A wait whose stored total cannot be read dies `could not
read <path>`, so its spent time is not reset. An unreadable GitHub hit file
stops the session end with `could not read <path>` and is kept, and a hit file
gone after its check reads as no hit with nothing removed. `review known-items`
dies `could not read <path>` on an unreadable handoff or review record, leaving
its output file as it was. `handoff validate` and `phase advance` report an
unreadable handoff as one `FAIL  could not read <path>` line, and doctor as
`FAIL  handoff <name>: could not read <path>` with its `redo` remedy, not as a
list of missing sections. `handoff post` dies before posting a handoff that
became unreadable after validation. A Standards entry whose heading file cannot
be read is rejected with a reason naming the failed read. The docs linter's
orch.sh, lens description, audit Hunt, Hunt-run, Rank/Report, subagent-pool and
build-args rules give one "could not be read" finding for a file they could not
read, not false content findings or none.

## 7.3.201

Internal cleanup of the helpers that report failed reads, with no change to
any output, message or exit code. lens-bench reads a transcript meta as bytes
through one refusing read, `_read_or_refuse`, typed for text and bytes readers
alike, and common's bytes reader is public as `read_bytes_opt`. The docs lint
reports an unreadable lens agent file at its call site, the finding filers'
input helper is named `finding_input_read` for the read it makes, and
version-bump turns each failed read, list, write or delete into its stderr
line through one `stopping` context manager.

## 7.3.200

Seven verbs no longer carry on with empty text when a file they checked is
removed or made unreadable before they read it again. `pr release` sends the
body text its Summary check read, so a release PR is never opened without its
Summary, and `review file` and `audit file` file the finding text their
emptiness check read. `pr update`, `review-pass --deviations` and `glossary
match` (exit 2) read their file once after their checks and die `could not read
<path>` when that read fails, before any GitHub or file write. The autopilot
host id read dies `host id: cannot read <path>` in place of `host id: <path> is
empty` when the host-id file is gone or unreadable at its read.

## 7.3.199

A file that passes its existence check and then cannot be read is now reported
as unreadable, not as a file with something wrong in it. `audit report` and
`audit file --run` die `could not read <path>` on an unreadable ranked file or
cited area file, and the finding filer dies `could not read <file>`, not
`finding file is empty`. The docs linter reports `<path>: could not be read, so
<what> is unchecked` for a lens agent, the orch-audit-tests skill, the
test-auditor agent, CHANGELOG.md, a skill a command routes to, or a command
file it checks for a route, and skips that file's checks. `glossary match`
dies `could not read '<path>'` with exit 2. A file that is really missing is
reported as before.

## 7.3.198

The wakeup tests' `stops_at` helper renames its local `exit_code`, which holds
`Wakeup.__exit__`'s code object, to `exit_code_object`, so it no longer reads
as a process's exit status. Behaviour is unchanged.

## 7.3.197

The wakeup module's `held_steps` docstring no longer says the undo has
already run in the second Python 3.9-only window, before the unblock. The
inner finally is also reached when a raise gets past the close retries, where
the undo has not necessarily run, so the caveat now reads: the undo has run,
or an earlier raise has already left it, by then, so such a raise skips only
the unblock, never the undo. Behaviour is unchanged.

## 7.3.196

The version bump now stops with `version-bump: <file>: <reason>`, naming the
file and the operating system's reason, when it cannot read a changelog
fragment, a plugin manifest or `CHANGELOG.md` after that file passed its check
(#5414). It used to read the file as empty and refuse it for a format problem
it did not have. Every other refusal, message and exit status is unchanged.

## 7.3.195

A claim identity file, a limit file or a lens benchmark input that exists but cannot be read is now named as a read failure, `could not read <path>`, instead of being read as empty. An unreadable limit file now fails the autopilot tick and keeps the file, so a Limit pause is no longer dropped silently. A limit file removed after its check still counts as no pause.

## 7.3.194

`orch.common` gains `read_existing_or_die`, the read that dies `could not read
<path>` when a file is missing or cannot be read, beside `read_or_die`, which
reads a missing file as empty. The seven reads that wrote that death out by
hand now call it: an audit run's `record`, `handoff section`, `breakdown
publish`'s draft, the breakdown save point's `draft.md`, spec review's findings
count, autopilot's question, re-entry and dropped-intents files (#5411) and
spec-review apply's `tickets.md`. Every command prints the same `orch:` line
with the same exit status as before.

## 7.3.193

The wakeup module's `held_steps` docstring now names the second Python
3.9-only window: a raising handler for another signal, or for a stop another
thread takes, can fire after the inner finally's try begins and before the
unblock, leaving INT and TERM held as its exception passes on; the undo has
already run there, so only the unblock is skipped. Its "the hold still ends"
is qualified to Python 3.10+. The signal-trace test helper `stops_at` reads
`Wakeup.__exit__`'s code object once. Behaviour is unchanged.

## 7.3.192

`audit report` and `audit file` now die `could not read <dir>/record` when an
audit run's record cannot be read or is removed after its existence check,
where they read it as empty and said it names no kind or no commit. `orch.sh
handoff section` likewise dies `could not read <file>` where it said the
section was not found. The triage-label mapping now takes the canonical role
names when the labels doc is removed after its existence check, and still
answers no labels for a doc that exists but cannot be read, so doctor keeps
failing an unreadable labels doc.

## 7.3.191

The issue timeline holds its two comment-read death wordings once, and the gh
failure contract gains `gh_or_reason`, the non-dying twin of `gh_or_die`, which
the Comments module's trusted read and the timeline's non-dying read now each
call. The Standing tests lose a circular comparison, and the timeline tests a
duplicated unparsed-answer parametrize. No message, exit code or answer
changes.

## 7.3.190

Doctor's untracked-branch test now gives its expected report lines as a list
of lines, as the rest of its test module does, and `PUSH_REMEDY` is one line
used as a list element.

## 7.3.189

The bash guard test case whose `$(pgrep x)` follows a backslash-continued
`<<` line now sits in the test for a `pgrep` held past or after an unquoted
heredoc body, since bash joins that line to the `<<` command line rather
than reading it as body. The guard still denies it.

## 7.3.188

The lens bench module's private helper that runs `_collect` inside a held
steps block whose undo swaps INT and TERM to "ignore", then cleans up the
scratch, is renamed to `_collect_then_clean`, so its name says the cleanup it
adds over `_collect` and no longer reads like a participle naming a value the
helper returns. Behaviour is unchanged.

## 7.3.187

The `branch retire` entry of `orch.sh help` now says that an origin that
cannot be reached when the run starts exits 1 with nothing changed, rather
than promising "nothing changed" for every unreachable origin: when origin
cannot be asked after a failed delete, the new branch is already pushed. The
help module's docstring and CONTRIBUTING.md's entry for it no longer point at
a deleted golden help file; they say the whole-text `HELP` comparisons pin
the printed output to the `HELP` constant, and per-entry checks pin an
entry's wording. Behaviour is unchanged.

## 7.3.186

The git adapter's tests read an unset config key only as a plain read, in
the blank-value test, never as a failed one. The base module's tests now
pin `recorded_base_into`'s death through `base_setting` when a branch
records no base and git cannot read the global config, in place of a
repeat of the branch record's unreadable-local-config death. The git
adapter's `config_regexp_entries` checks git config's no-match exit by its
named constant. Behaviour is unchanged.

## 7.3.185

The merge step of `orch.sh branch sync` now checks a conflict and then any
other merge failure as two flat steps, so every `git_failed` call is used as
a condition, and the `branch sync` tests' recording `FakeGit` double is named
`RecordingGit`, as in the side-checkout tests. Behaviour is unchanged.

## 7.3.184

The issue-list limit's docstring now says that only a search listing and the
paged open-issue listing stop at GitHub's search cap, rather than any listing:
the three `gh pr list` reads that pass no `--search` - `prs_open_bodies`,
`prs_open_mergeability` and `prs_merged_bodies` - page past 1000 rows and are
cut at the limit alone. Two gh adapter contract-test assertions are rewritten
plainly, as an equality against keyword-built `Authorship` records plus a
type-identity check, with no `_replace` or `_asdict()`. Behaviour is unchanged.

## 7.3.183

Doctor's capabilities-reference reader names its parameter `capabilities_column`, and the two one-store skills-only remedy tests share one helper. Doctor's output is unchanged.

## 7.3.182

The doctor tests for the flow-upstream check's three origin answers - not
on origin, on origin but untracked, and origin unreachable - are now one
parametrized test, run for each answer with no upstream and with an
upstream tracking the base, at implement and at review. Behaviour is
unchanged.

## 7.3.181

`breakdown publish` now dies `could not read <path>` when its draft file, or
the save point's saved `draft.md`, is removed between its existence check and
its read, where it read the draft as empty and died calling it malformed. A
saved draft gone that way is never taken for no saved draft, so publish never
falls back to the given draft. The `read_or_die` test's file gets a neutral
name.

## 7.3.180

The Issue timeline and Standing modules each gain a raising reader,
`timeline_read_or_raise` and `standing_read_or_raise`: each non-dying reader
now wraps it, and each dying reader runs it through `gh_or_die` instead of
taking its sibling's answer apart and working out the death again. Every
orch.sh message and exit code reads as before. The Comments module's tests
seed nothing for the unknown-kind refusal and keep the non-dying reader's
cases together.

## 7.3.179

The `audit report` entry of `orch.sh help` now names the run's record
beside the ranked file and area files among what a refusal is about, and
the Report step of the code, docs and test audit skills now says a refusal
names what is wrong and where, rather than a file and line. The audit-file
tests keep their edged-title cases in one shared `EDGED_TITLES` list.
Behaviour is unchanged.

## 7.3.178

Tidy the signal-safe wait's tests with nothing they assert lost: `wakeup`
names only the `Wakeup` instance, the bytecode rules that differ between Python
3.9 and 3.11+ sit in one `handler_may_run` helper with each frame's
instructions looked up through a map, every restore check reads through one
`wakeup_state()` helper (the plain-leave tests now check the pipe is closed
too), the per-point tests fail when they find no point, and every shared
stop-signal test helper sits in one conftest section, `SIGNALS` parametrized
over `STOPS`.

## 7.3.177

Fix the lens bench's `run` skipping its cleanup on a stop that lands as it
begins to leave: an INT or TERM landing there, before the swap of both stops
to "ignore", now still removes the temporary worktree and directory, puts the
previous INT and TERM handlers back and exits 130. `run` is built on the wakeup
module's `held_steps`: an outer one installs its handlers and restores the
previous ones, and an inner one around the runs swaps each stop to "ignore" as
its own retried undo, before the cleanup runs. The tests share one conftest
helper for both stops set to one handler, and name the refused process group
once.

## 7.3.176

Tidy the retrying close in the wakeup module's `held_steps`, behind `Wakeup`
and the autopilot watch's stop recording, with the same guarantee: the steps'
result is named `entered`, and the close's `finally` reads close, unhold,
raise the first exception caught, with keep-the-first written once. A stop
held back during the close, when the close already caught an exception, now
becomes that exception's `__context__` instead of being dropped.

## 7.3.175

An internal refactor of the command walker the Bash hook reads, with no change
to which commands it denies or passes. Its frame record is now a
`collections.namedtuple`, built whole, and its docstring names both frames
that hold no count of open compounds. The quoted-text and substitution
readers take the innermost frame's kind from the loop that already holds it,
so no method call runs per character to read the kind and a backslash is
tested before anything else; `_Walk.frame()` is gone. A `)` closes a
substitution frame only when that frame is a `(`. New Bash hook tests pin a
pgrep in a backtick substitution nested in a `$( )`, and the other way round,
bare and inside double quotes.

## 7.3.174

Tidy the Bash guard's command walker with no change in what it allows or
denies: the ended heredoc bodies' code and the queue of held test calls get
names that say what they hold, a heredoc now builds and ends the link to its
held call itself, `read_line` adds unquoted text through one helper, and five
misfiled heredoc guard test cases move into a test named for what they check.

## 7.3.173

`orch.sh autopilot watch` no longer swallows a refused TERM to the tick it
holds and then waits for that tick forever. When the TERM raises any
`OSError`, the watch dies with `orch: autopilot watch: cannot TERM the tick
<pid>: <error>` and exits 1 without waiting, so a `docker stop` no longer
hangs on a tick the watch could not stop; its signal handlers are still
restored and its pidfile still released. A TERM that lands, or a tick that
has already exited, still waits for the tick and exits 0 silently.

## 7.3.172

A test-only cleanup with no behaviour change: the unfenced-line reader's
parametrized test drops its four-tilde-fence row, which restated the fence
rule's run-length closing. That rule stays checked once, by the width scan's
four-tilde-fence row.

## 7.3.171

Tests: the shared conftest fixture that writes a Standards resolution's empty documents is renamed from `docs` to `standards_docs`, at its definition and in every Standards and `review standards` test that requests it, so a test parameter named `docs` no longer gets those files by accident. No behaviour changes.

## 7.3.170

A signal handler that raises just as `orch.wakeup`'s `Wakeup` is left, or as
its failed enter is undone, no longer skips the undo: the wakeup fd, the
SIGCHLD handler and the pipe's fds are always put back. The same holds for
the INT and TERM handlers of `orch.sh autopilot watch`. A new `held_steps`
helper runs the enter steps under the INT/TERM hold and retries the undo
until it has run, passing on the first exception it caught; `Wakeup` and the
watch's handler install are both built on it. The watch's stop branch now
returns a literal 0 status, and the wakeup and watch tests share one copy of
their stop-signal helpers, with two duplicate tests dropped.

## 7.3.169

Planning message: a flow whose state.json holds no phase is now named "at no recorded phase" rather than "just started". The test suite's fresh-interpreter import probes share one conftest helper, `fresh_loaded`, and the grilling hook's lazy-import comment names the module import it saves.

## 7.3.168

The unfenced-line reader `unfenced_lines` moves from the docs linter to `orch.common`, beside the code-fence rule, and the PR-writing standard check, doctor's verification lines, the handoff and Standards heading counts and the ticket-heading test read through it instead of their own copies of the fence filter. Two docs-linter locals are renamed for what they hold. No behaviour changes.

## 7.3.167

The host table in `orch.host` is built from its rows, keyed by each row's own
`key`, so a host's key is spelled once and a row cannot be filed under another
host's key. The hook entry's tuple of the hosts `--host` may name is renamed
`NAMED_HOSTS`, so `HOSTS` means only the host table; doctor's host check names
its local for the capabilities column `capabilities_column`; and the
unknown-host skills-only remedy case has a doctor test of its own. Behaviour
is unchanged.

## 7.3.166

audit: `orch.sh help` now says `audit report` is refused when the ranked file or an area file it cites does not hold together, and that `audit file` matches an open issue holding the title trimmed. The audit skills' report step says to fix a refusal in the file it names. `area_load` names its line and block numbers apart, and the duplicated `audit file` and `issue publish` tests are parametrized. Behaviour is unchanged.

## 7.3.165

Standards tests: each Standards resolution case - every declared-entry refusal, the no-entries rejection, the two-hop crawl and the declaration - is pinned once, as a `Resolution` record in the Standards module's tests; the `review standards` tests keep the `Standards: none` line and one rejection dying with its whole `orch:` line. The doctor CHECKS script names its arguments. No behaviour changes.

## 7.3.164

gh adapter: the Comments module's dying trusted-comments reader dies through `gh_or_die` by way of one raising reader, `trusted_or_raise`, which the non-dying reader wraps too; Doctor drops its own adapter slot, so `adapter_of` is the one home of the adapter memo; the release verb builds its "<base> into <default>" phrase once; and the rate-limit pass-through contract test is two cases instead of 18 runs. No message or exit code changes.

## 7.3.163

The issue trust rule, the quick autopilot's verdict and the gh adapter's open-issue listing now say what they do: an issue's authorship travels as one `Authorship` record from the gh adapter into the trust rule, the verdict's helper is named `verdict_from`, each trust-rule case is tested once, and the listing cut's docstrings state the effective cut and why. No behaviour changes.

## 7.3.162

`orch.sh doctor --flow` asks origin whether it has the flow branch instead of
inferring it from the branch's upstream, so a branch pushed without `-u`, or
one still tracking its base, is no longer reported as not on origin. A branch
origin holds but that does not track `origin/<branch>` gets its own warning
with the same non-forcing `git push -u` remedy, and an unreachable origin is
reported as unchecked, with no remedy. A branch tracking `origin/<branch>`
and a done flow still ask origin nothing. The `branch retire` help line now
says an unreachable origin exits 1 with nothing changed on any call, not only
on a rerun.

## 7.3.161

The read that dies `could not read <path>` on a file that exists but cannot be
read now has one copy, in the primitives no concept owns: the breakdown save
point's reads, `breakdown publish`'s read of the given draft and the spec
review's applied.log check all use it. The breakdown noun's docs now say
publish dies before the GitHub write the read would have decided, and before
the published marker, rather than before any GitHub call. No command's output,
exit codes or messages change.

## 7.3.160

A git config git cannot read is no longer taken for an unset key. `parallel
show`, `route show`, `base show`, `base set` and `base clear` (after their
write), the verification ceiling, flow start, the PR, branch and side-checkout
commands, review pass and branch sync now die with `orch: cannot read git
config` where they read a single key, instead of quietly taking a default;
branch sync reads its upstream before it merges, so nothing is merged, recorded
or pushed. Every reader of a branch's record dies with `orch: cannot read local
git config` instead of reading an empty record. Doctor reports each as its
base-branch or side-checkouts check's one FAIL and runs the rest of the report.
An unset or blank key still takes its default. Five test and helper nits from
the same work are fixed.

## 7.3.159

autopilot-up: the no-env-file failure text and the `.env.default` refusal each have one source, and every target is built with named fields. No output changes.

## 7.3.158

The docker adapter and its in-process fake each spell their fail-or-answer
read once: the adapter's `engine`, `probe` and container-list reads share one
reader that maps a failed run to None, and the fake answers `info`, `ps` and
the `exec` probe through one helper that serves a canned store file or its
`-fail` counterpart. Behaviour is unchanged.

## 7.3.157

The branch record module now states the order it writes a record's fields
in, and its key spelling refuses a field the record does not have, as its
write already did. The busy check and the ticket merged check each make their
check once, and branch retire's and the branch record's tests read more
plainly. No command's output, exit status or message changes.

## 7.3.156

The git adapter reads more plainly, with no change to any `orch:` message or
to the reason a failed push gives. Each push command calls the adapter's
failure runner directly, without a one-line wrapper. The "git gave no reason"
fallback is spelled once, as `NO_GIT_REASON`, for the push reason, the dirty
paths check, the claim list and the ticket rebase. The section comment over
the discard sequence now says its steps answer git's status and stderr on a
failure. The tests build a declined push through one shared helper, and a new
test covers the ticket rebase's "git gave no reason" message.

## 7.3.155

Three git failures now print git's own reason before their unchanged die or
stop line: `ticket merge`'s rebase abort after a failed rebase, `branch sync`'s
merge of origin's base tip when it fails without a conflict, and the lens
bench's checkout of its snapshot in a temporary worktree. Branch sync's
conflict path, and every exit status, are unchanged.

## 7.3.154

The Bash hook's command walker now reads more plainly, with no change to what
the hook denies or passes. Each frame is a named record. The walker reaches
the open compounds only through named operations. One `finish_word` step ends
the word being read, so the case-pattern check is a pure query. Each branch
that relied on an invariant held elsewhere now states its condition, and two
stale docstrings are reworded.

## 7.3.153

The lens bench's `run` now changes its INT and TERM handlers with both signals held back, so a Ctrl-C or TERM landing as it installs, ignores or restores them no longer leaves them half set or skips the scratch clean-up, and it always puts the caller's handlers back. Its stop of `claude -p` ignores only a process group that is already gone: a refused TERM of the group is named on a `lens-bench.py:` line and the run exits 1 instead of waiting on a child the TERM never reached.

## 7.3.152

The Bash hook now denies a `pgrep` or `pkill` word inside a `$(...)`,
`$((...))` or backtick substitution in an unquoted-delimiter heredoc body,
such as `cat <<EOF`, `$(pgrep x)`, `EOF`, since bash runs it. The walker
reads each heredoc a line opens by its own delimiter: a quoted-delimiter body,
escaped text and plain body lines still pass, and the deny reasons are
unchanged.

## 7.3.151

The review ci test module now defines its `SPEND` knobs beside `KNOBS` at its
top, with a one-line comment, so no test uses a knob set defined further down.

## 7.3.150

The version-bump test module's docstring now names the departures from the deleted bash suite that its cases cover: the refusal of a `changelog.d/` that cannot be listed, and a failed write or delete that stops the run at once with exit 1.

## 7.3.149

The shared test setup's outside-a-checkout message constant is renamed from `OUTSIDE` to `NOT_IN_A_REPOSITORY`, so the entry-point and dispatch tests that import it name the message it holds rather than another module's `OUTSIDE`; the comment on `GENERIC_REMEDY` names it to match. No behaviour change.

## 7.3.148

A signal that reaches `orch.sh autopilot watch` just before its sleep or its
wait for a tick starts now stops it at once, instead of after the sleep or the
tick ends. A new `orch.wakeup` module routes INT, TERM and SIGCHLD through a
wakeup pipe that both waits read, so a signal that has already arrived still
cuts the wait short. The watch's INT and TERM handlers no longer raise, so a
stop that lands just as a tick starts still TERMs and waits for that tick. The
lens bench waits for `claude` the same way, so one INT or TERM still TERMs
claude's process group and exits 130 at once, even inside its cleanup.

## 7.3.147

The docs linter's needle lists can no longer drift from the patterns they
stand for. The Claude-scoped name, ask-tool and `orch.sh` patterns are each
built from one tuple of literals that their pre-filter reads too, and a guard
test, reading each pattern's branches with Python's own regex parser, fails
when a branch of the old-name pattern or of an agent start holds none of its
needles or start markers. The linter's findings are unchanged.

## 7.3.146

The import-cost test now pins every early-return call's start-up cost: each
guard hook that allows a call at once, `paste_stop_guard` included, leaves
`json` and the modules only its later branches need unloaded, and
`orch.sh help` leaves `typing` and `dataclasses` unloaded. The coding standards
gain a section on where a deferred import must not go: inside a stop's grace, a
signal handler or a teardown.

## 7.3.145

Every hook call and `orch.sh status` start as fast as they did at 7.3.135
again: the host table's row is a named tuple, not a dataclass, and the hooks'
shared module imports `re` only when a hook builds an entry-point pattern.
Since 7.3.144 a guard hook that allows a call at once took about 23 ms where
it had taken 11 ms. A test now pins what those hook calls load.

## 7.3.144

The host module is now the one host table: a frozen row per host (Claude
Code, Junie, Antigravity) holds every per-host fact the plugin uses, and
`known_host` tells a known host from an unknown `ORCHESTRATOR_HOST` value
once. Doctor, the agent noun and the next-phase wording read the table
instead of spelling host names of their own, and the autopilot gate compares
the detected host with the Claude Code host constant. Nothing they print
changes.

## 7.3.143

A branch's `branch.<b>.orchestrator-*` record (base, base SHA, PR, retired,
ticket parent) is now read in one git run and written through one setter, in
one Branch record module that also defines the branch kinds. The busy check
behind `branch busy`, `branch create`, `init` and `branch off` costs one git
config process instead of four. No command's arguments, output, exit codes,
messages or config keys change.

## 7.3.142

Every git adapter command - an operation run for its effect - now answers
`Optional[GitFailure]`: None when done, else git's exit status and stderr. The
bool-answering commands and the push and fetch-prune commands join the ones that
already did, and each push caller derives its reason with `git_push_reason` at
the call site, so every message reads as before. The discard sequence, branch
sync's and side-checkout add's base fetch and the finding triage scan's
default-branch fetch now print git's stderr before their unchanged die line.

## 7.3.141

A command's gh adapter maker (`adapter_of`) now makes the adapter once, at its first call, and answers that same adapter at every later call, so a GitHub limit setting and the repo pin live in one place. The copies of that memo in spec-review and the default-branch lookup are gone, and pr's and side-checkout's default branch is still asked of GitHub at most once per command. No GitHub call, exit code or output changes.

## 7.3.140

The planning-message hook no longer imports the flow state, git and
triage-label modules on a call with nothing to send: every Claude Code
prompt, a Skill call for a skill that is no planning entry point, and every
Antigravity model call now skip them, and so does the quick-implementation
hook's Antigravity prompt check, which no longer loads the planning-message
hook. What the hooks send is unchanged.

## 7.3.139

The breakdown save point - its `draft.md`, `numbers` and `published` files, the numbers
file's rules, the state it says and its removal - has a module of its own,
`breakdown_save_point.py`, which `breakdown publish`, `breakdown state` and `ticket retire`
all go through, so the breakdown and ticket modules no longer import each other in a
cycle. Nothing a user or a skill sees changes.

## 7.3.138

The `orch.sh` noun dispatch now registers each noun with one row of a noun table, which names its module and states whether a closed stdout pipe ends its run silently; the 32 hand-written lazy-import wrappers and the separate SIGPIPE noun set are gone. A run still loads only the noun it runs, and no noun's arguments, output, exit codes, messages or closed-pipe behaviour change.

## 7.3.137

The gh adapter's failure contract now has one path for an answer gh gave that does not parse. `Unparsed` is a kind of `GhFailed`, and every parse refusal in the adapter and its store-backed fake raises it. `gh_or_die` takes an optional `unparsed` message, so the callers that read an issue object or a branch's open PRs no longer need a second try block. An unparsed answer that no caller handles now dies with an `orch:` message instead of a Python traceback. No `orch:` message or exit code changes.

## 7.3.136

The Standards resolution moves out of the review noun into a concept module
of its own, `orch.standards`, whose `standards_resolution` returns a record
of the declaring file, the list and any rejected entry with its reason.
`review standards` and doctor's Standards declaration check read that record,
and doctor no longer imports the review noun. Every line either prints is
unchanged.

## 7.3.135

`orch.sh`, the hooks and the docs linter start faster, with no change to any
command's arguments, output, exit codes or `orch:` messages. `orch.sh` and
every hook line run `python3 -S` and import only what the call uses; a hook
call that is plainly out of scope returns before it decodes its payload; and
one docs-lint run reads and lists each file once. On the machine measured, a
hook call fell from about 30 ms to 11-17 ms, `orch.sh status` from 49 ms to
26 ms, and the docs linter from 440 ms to 200 ms. The test suite's
`scripts/test/all.sh` runs in about half the time.

## 7.3.134

The version bump refuses a changelog.d/ it cannot list - missing (as when
run from a directory other than the checkout's root), not a directory or
unreadable - with `version-bump: changelog.d: <reason>` and exit 1, instead of
exiting 0 silently and skipping the release. An existing changelog.d/ holding
no fragment stays the silent no-op.

## 7.3.133

`orch.sh init` now writes a new flow's state file in one atomic write, from a seed that already holds the spec phase, so a failed write can no longer leave a half-seeded flow that the next `init` refuses as busy.

## 7.3.132

The Bash hook now denies a plugin subagent's or an autopilot session's command whose `pgrep` or `pkill` word sits inside a command substitution within double quotes, such as `while [ -n "$(pgrep -f worker)" ]; do sleep 5; done`, which bash runs and which would never end; a plain double-quoted word, an escaped `\$(` and a single-quoted span still pass (#5077).

## 7.3.131

`orch.sh review ci` now makes one gh read per poll, not two, while it waits on a repo with no required checks: once the grace is spent or skipped and the required scope has answered none, the rest of that call reads every check alone. Each new call of the wait asks the required scope afresh, so a required check that registers later still narrows the counted checks from the next call on. `review rerun`, `review ci-log`, the CI gate of `pr ready` and `review ready`, and `review ci --no-wait` read as before.

## 7.3.130

`orch.sh breakdown publish` now refuses a save point file (`numbers` or the saved `draft.md`), or a given draft file, that exists but cannot be read: it dies `orch: could not read <path>` before any GitHub call, and creates nothing. Previously such a file read as empty, so a rerun after a failed publish created a ticket already on GitHub - one more duplicate per rerun - and an unreadable draft was reported as malformed. Publish also reads the numbers it prints before writing its `published` marker, so a failed read leaves no marker. A missing `numbers` file or saved draft still reads as empty.

## 7.3.129

`orch.sh agent` and `orch.sh autopilot` now refuse a git config scope git cannot read, such as a broken `.git/config`, with `orch: cannot read <scope> git config`, and doctor's agent settings check reports that line as its one FAIL. Previously such a scope read as one with no settings: `agent get` printed `inherit`, `agent sync` deleted marked Junie agent copies and rewrote Antigravity copies without their `model:` line, and autopilot quietly took its default settings. `autopilot sync-dropped` warns with the line and still posts its stop.

## 7.3.128

`orch.sh autopilot candidates --all` and `--limit <k>` now read every open issue's state, labels, authorship and parent in one paged GraphQL listing, so the verdict on each listed issue starts no `gh` process of its own. Previously the selection cost one listing plus up to two `gh` reads per open issue (its authorship for the trust check and its parent). Named issues keep their per-issue reads, and the output, warnings, failure messages and exit codes are unchanged. The listed path, the named path and the watcher's pickup trust step now share one trust rule.

## 7.3.127

`orch.sh audit report` and `orch.sh audit file` now refuse an audit run when an area file a ranked finding's `From:` names holds a second `@@ finding <k>` block under a number already used in that file, with `orch: area-<n>.md line <L>: a second @@ finding <k>`, before writing anything. Previously the later block silently replaced the earlier one, so a ranked finding could carry another finding's Evidence and Location.

## 7.3.126

`orch.shell_code` no longer lets an unquoted heredoc body line leak scanner state past it: a `<<` or a trailing backslash inside a `$(` or a backtick on a body line now ends with that line, so the lines after the heredoc keep their top-level flags and words views, and the width rule and the docs linter's early-exit-pipe rule keep reading them.

## 7.3.125

`scripts/autopilot-up.py` no longer reads a `docker/.env.default` file as
`docker/.env`: discovery refuses it with its own failed line, `default is
reserved for docker/.env; rename docker/.env.default`, and the run exits
non-zero while the other projects still come up, where before the default
project was built twice, or a false `no env file docker/.env` line was
printed.

## 7.3.124

`orch.sh` run from a working directory that has been removed now dies with its usual exit-1 `orch: not inside a git repository (...)` line instead of a `FileNotFoundError` traceback. The parentheses name the removed directory as the shell's absolute `PWD` still names it, or `a deleted directory` when there is none, and the remedy still names the checkout OLDPWD is in when it is in one.

## 7.3.123

`orch.sh issue publish` and `orch.sh audit file` now trim a title's leading and trailing ASCII whitespace before they check, file and match it, as GitHub trims the title it stores. A padded title no longer makes publish die unverified after filing the issue, and `audit file` finds the open issue already filed under the trimmed title instead of filing a duplicate. A title that is only whitespace dies "the title is empty" before any GitHub read or write. The gh fake stores a created issue's title trimmed, as GitHub does.

## 7.3.122

`orch.sh audit report <dir> <out.html>` now writes a report whose output path sits directly under the filesystem root, such as `/report.html`, instead of refusing it with an empty directory name: the verb works out the report's directory as the atomic page write does.

## 7.3.121

`orch.sh doctor --env` now writes a path with a leading `~` only when it is HOME itself or lies under `HOME/`. A HOME that is a string prefix of a sibling directory no longer turns the plugin root into a path such as `~rick/orchestrator`, HOME=/ writes /opt/orchestrator as `~/opt/orchestrator`, and a HOME with a trailing slash rewrites as its stripped form does.

## 7.3.120

An audit finding whose ranked block spreads its own `Location:` value over several lines, with a blank line between two locations, no longer records an empty location: the report page lists only the real locations, and `audit file --run` files no empty `**Location:**` line. A finding's recorded locations are now exactly the list its location check validates.

## 7.3.119

Two `orch.sh verification run` calls started together in a fresh checkout no longer kill one another over the checkout's identity token: the token is now made once and never replaced, by hard-linking a whole token into place, so a call that loses the race to make it takes the token the other call made, and both runs are delivered. An identity token file that exists but is empty now stops the call with the existing "could not record this checkout's identity" message instead of being replaced.

## 7.3.118

`orch.sh finding-triage apply` now refuses, before it writes anything, an issue that is not an open filed finding: a closed issue dies with `scan`'s own "is not open" message, and an issue with no `review:major` or `review:nit` label - a mistyped number, the spec issue, a bundle issue - dies saying it is not a filed finding. A mistyped issue number can no longer be commented on, relabelled or closed by finding triage.

## 7.3.117

`orch.sh branch retire <old> <new>` now asks origin whether it holds `<old>` before it renames anything, and runs its remote steps exactly when origin says yes. A never-pushed branch that tracks its base is no longer pushed to origin under its `-redo-<n>` name, and a branch pushed without `-u` is now moved on origin instead of leaving its old remote ref behind. When origin cannot be asked, a fresh retire now dies before the rename, with nothing changed, and names the rerun.

## 7.3.116

autopilot-up no longer reads a failed `docker compose ps` as "nothing there". A project whose `ps -q` fails is skipped as `busy: unknown (ps failed)`, as a failed busy probe is, so a transient docker error cannot end a live phase session; `--force` still recreates it and its summary ends `forced: killed unknown (ps failed)`. A failed `ps -a -q` still brings the project up, labelled `rebuilt` rather than `created`.

## 7.3.115

The docs linter now reads a Markdown line as a heading only outside a fenced code block. A `#`-led line in a fence - a bash comment, or a template line such as `## Filed` - no longer ends a section early, opens a section that does not exist, or stands in for a required heading that was deleted. This holds for the section and numbered-step readers, the required-headings rule and the audit skills' step headings, orch-audit-tests' opening, the host-capabilities `## Agent settings` and `## Fallbacks` search, and the CHANGELOG and changelog fragment rules' `## ` headings.

## 7.3.114

Common's private fence-opener predicate is renamed `_opener_shaped`, for the shape it checks rather than a decision only `fenced` makes; the fence rule's behaviour does not change.

The lines-fate tests' call-recording adapter, `Asked`, now names the closure its `__getattr__` returns `recorded`, so it no longer shares the name `asked` with the list it appends to and with the class.

## 7.3.113

The docs linter's changelog fragment rule tests drop the duplicated "plugin.json at HEAD" could-not-show row: the Antigravity initial-version test already asserts that Claude Code's plugin.json, when git cannot show it at HEAD, is flagged and its version check skipped, so the suite no longer pays for a repo copy that adds no coverage.

## 7.3.112

The `autopilot up` tests name each recorded call's argv cut as its own `argvs` step, so the fresh-build and fresh-force asserts each hold one comprehension.

## 7.3.111

Spec-review apply's answer function binds the round's spec file and changelog file paths once each and reuses them at every site, in place of building them again at each use. Nothing the command writes, prints or exits with changes.

## 7.3.110

The shared test conftest's `SideCheckouts.add` names its commit parameter `sha`, no longer `tip`, the name of a file-level helper in the same module.

## 7.3.109

The gh fake's tests seed a parent, its sub-issue's blockers and its
sub-issue list through one seeder, `seed_parent_and_child`, in place of two
seeders and raw `subs/9` overrides.

## 7.3.108

The docs linter's old-names scans now report a failed `git ls-files` as one could-not-list finding each, `./: git could not list its tracked files, so the old skill or command name scan is unchecked` and `skills/ agents/: git could not list its tracked files, so the old glossary name scan is unchecked`, never reading the failure as an empty listing that silently passed. A root in no repository is reported the same way. The old command file and old skill directory checks still run after it.

## 7.3.107

CONTRIBUTING.md's Develop section now lists the Autopilot session module among the concept modules the `orch.hooks` package reads, each the one definition it shares with the nouns: the Bash guard hook reads it to tell whether a session is an autopilot session.

## 7.3.106

The shared fixtures' clean-copy test turns git's background maintenance off in its template's pusher clone, as the branch-sync tests do for theirs, so every template clone made outside `origin_clone` has maintenance off before a test copies it.

## 7.3.105

The `autopilot up` tests match docker calls on their argv alone, so a word in the checkout path no longer mis-filters them.

## 7.3.104

`orch.sh spec-review prompt` names its spec.md and comments.md path locals `spec_file` and `comments_file`, as it names `map_file`, so none reads as the file's text. `orch.sh spec-review apply`'s answer run builds every round-file path - changelog.md, spec.md, spec.fetched.md, tickets.md and each ticket file and its fetched copy, the messages that name them included - through its round's `Round.path`, never a hand join beside it. Every printed line, message, round file and GitHub write keeps its bytes.

## 7.3.103

Test tidy-ups, with no behaviour change: the lines-fate tests' `Forbidden` and `AncestryAsked` doubles are one recording wrapper, `Asked`; the Antigravity bash guard's out-of-scope root-session test drops its empty `ORCH_AUTOPILOT` case; the review-ci tests list the wait-only knobs once, in `WAIT_ONLY_KNOBS`; the doctor tests spell the complete-handoff text once; the zero-padded breakdown resume asserts its stdout in its one run; the pr-read test is renamed for the shape it checks; version-bump's write-failure double raises its EACCES error inline, with no `denied` helper; and the ticket-worktree tests no longer shadow `tip` and read branch commits through it.

## 7.3.102

The markdown readers now read common's code-fence and frontmatter rules the same way. The fence rule's two states are named once beside `fenced`, as `IN_FENCE` and `FENCE_DELIMITER`, and the audit noun, the docs linter's markdown module and the review noun's standards reader compare against those names rather than the literals 1 and 2. A fence opener's info string now comes from common's new `fence_info`, which shares one per-line measurement with `fenced`, so the audit noun's own opener parse `_fence_tag` is gone. The docs linter's `skill_body` derives the body start in the width rule's shape, `ref_find` names its line-number list `numbers` and its text list `lines`, and two audit report tests share one `bare_run` setup. Nothing any command prints, writes or flags changes.

## 7.3.101

The docs linter's changelog fragment rule now reports a `changelog.d/` diff git cannot make against the merge-base as one could-not-list finding and skips only the fragment checks, whatever `NO_VERSION_BUMP` is, never reading the failure as an empty diff that made up "no changelog fragment added" or silently passed a modified or deleted fragment; the manifest and CHANGELOG.md checks still run. A failed read is now its own `_Unread` type rather than a bare string, the one-line `_unread` helper is inlined, `_versions` reads the merge-base and HEAD as two named steps, and CHANGELOG.md is read in the manifests' shape, so when both its reads fail the merge-base finding comes first. The rule's tests drop a duplicated could-not-show row and name its label column `where`.

The gh fake now refuses a stored blocker or sub-issue line that is not a plain number, raising GhFailed with `issue #<n>'s stored blocker is <line>` or `issue #<parent>'s stored sub-issue is <line>`, as the real adapter refuses the same data, where it used to drop the line silently. The fake's listings, parent lookups and open-blocker counts refuse it: `blockers`, `blockers_states`, `sub_issues`, `issue_parent` and `issue_parent_open_blockers`; the writers that link, unlink, add or remove an edge read those lists without refusing. A line with a leading zero, such as `05`, still reads as its number, and an empty line is still skipped. The gh fake's store-layout docstring now defines a canonical number the way its code does, and the ticket module's docstring names `next` and `list` among the verbs that keep their number as written and says that `merge` refuses a number with a leading zero.

## 7.3.100

Four stale passages now say what the code does. CONTRIBUTING's Develop and Layout sections and the side-checkout noun test module's docstring name only the four side-checkout refusals that run on `FakeGit`, leaving list's and issue's usage refusals and remove's exactly-one-slug refusal on real repositories. CONTRIBUTING's `FakeGit` bullet says the real-repository side runs in `tmp_path`, or in a module-scoped `tmp_path_factory` directory for a repository its tests only read. The doctor's closed-issue comment says `pr open` writes `Closes #<issue>` into the default branch and `Refs #<issue>` into any other base. `orch.common`'s docstring names the entry point's version check as the one `orch: ` message that does not go through die or warn.

The ticket worktree code now reads the checkout's branch at the root it is given, never where the git adapter runs: `ticket_facts`'s parent branch, `ticket_facts_require_parent`'s detached-HEAD refusal (through `current_branch_or_die`'s new keyword-only `path`) and `ticket-worktree add`'s fork point, which is now `refs/heads/<parent>` rather than `HEAD`, so a tag named like the parent is never taken for it. Every current caller's root is the adapter's own checkout, so nothing changes for them. `dirty_paths_at`'s loop variable is renamed `dirty_path`, and the `work_to_discard` tree-swap test is two plain named tests, shaped like `checkout_busy`'s.

## 7.3.99

The docs linter's changelog fragment rule now tells a file absent at a revision apart from one git could not show. A plugin manifest, `CHANGELOG.md` or the added fragment that git cannot show at HEAD or the merge-base is reported as `<path>: git could not show it at <HEAD|the merge-base>, so <what> is unchecked`, and the check that reads it is skipped, so it no longer reports a made-up version change, every heading as added, a malformed first line, or a silent pass. The version-bump module's `checked_fragments` notes that `fragment_problem` has vetted the first line it looks up in `LEVELS`.

## 7.3.98

Finding triage's per-member bundle close reads in the order it runs: one flat guard calls a new `bundle_member_marked` helper that reads the member's trusted comments and finds the `Bundled into #<bundle>` marker, and the `fresh` flag is now a required keyword on both the member close loop and the per-member close, so `--into`'s resume names the mode it closes members under. The scan tests' line helper is renamed `unreachable_line`, and the no-head PR is the named constant `NO_HEAD_PR`. No behaviour changes.

## 7.3.97

The ticket reclaim tests read more clearly: the ticket noun tests' FakeGit helper is renamed `fake_on_branch`, the active and done reclaim flow states are shared from conftest as `RECLAIM_ACTIVE` and `RECLAIM_DONE`, the noun module's docstring says the detached-checkout refusal runs on a FakeGit answering no branch, and that test passes its detached FakeGit explicitly. No behaviour changes.

## 7.3.96

The ticket-linking step behind `ticket publish` and `breakdown publish` now takes its `fresh` flag as a required keyword, so every caller says whether its ticket is fresh or resumed, and writes the skip-the-pre-reads decision as one branch. A resumed ticket now makes both its pre-reads - the parent's sub-issue listing, then its blockers when it wants any - before any write, so a failed blockers read leaves no half-written sub-issue link behind.

## 7.3.95

The spec review's round directory code is tidied with no change to any output: `Round.state()` now answers a `RoundState` enum member whose value is the printed word, compared as a member by `spec round` and by `spec-review apply`'s `--resume` check and unrunnable-round refusal; round k's carry and the `spec-review prompt` build every round-directory path through `Round.path`; two locals no longer share a name with a `Round` method; and the apply machinery's docstrings say only the complete and stranded refusals' messages are new since the bash cutover.

## 7.3.94

Where a markdown file's frontmatter ends now has one definition, `orch.common`'s `frontmatter_end`, which both the 80-column width rule and agent translation call: the width rule decodes a markdown file's lines once with surrogateescape and judges its frontmatter and fenced code on them. The width rule's per-call repo-root memo is a nested `functools.cache` function, and its tests write their loose files under the test's temporary directory, share one `looked_up` recorder fixture, build their padded byte lines with `ljust` and widen the hook test's files inline after Pre. Nothing the rule flags or spares changes.

## 7.3.93

The watcher's tick and `autopilot run` each make exactly one gh adapter, the one their `TickRun` holds, and a GitHub limit that adapter meets starts no git process: both verbs build their `TickRun` through `tick_run_of`, which points the adapter's limit record at the main checkout the verb already resolved. A first-loop review's budget record now reads the plan through the run's adapter instead of making a second one; `autopilot rounds` and `autopilot budget` are unchanged. The autopilot tick tests' helpers take a plain no-op sleep and leave the fixture's env untouched, and the main-checkout lookup count is folded into the stale-stop GitHub limit case.

## 7.3.92

The side-checkout archive tests name an archive's clash directory through a new conftest helper, `archived_clash(main, slug, n)`, rather than as the archive of a `<slug>-2` flow; and every test that makes one `os` call fail for one path - the archive move refusals, the side-checkout clash-directory `mkdir`, version-bump's fragment delete and liveness's session-log delete - now uses one conftest helper, `refuse(monkeypatch, name, entry)`, which replaces `refuse_rename` and the inline copies. No test's expected output changes.

## 7.3.91

`review ci`'s call object no longer couples its probe to its delivery: the probe now adds a widened `none`'s detail line itself, so every gh read of a wait pass is made in the probe and delivery only prints. The call reads the grace, timeout and interval in one place and keeps its environment, so the wait no longer takes the environment a second time. The method that sets the push age is renamed `push_age_read`. The `review ci` tests move the rate-limit case for the evidence read into the rate-limit section and keep the evidence-signal tests in one run. A new test pins that a bad timeout, interval or `ORCH_WAIT_BLOCK` never refuses `review ci --no-wait`. `review ci`'s output, exit codes and stored totals are unchanged.

The entry-point and dispatch test modules are tidied, with no behaviour change. The entry-point tests name the routed-name list once, as `ROUTED_NAMES`, for the below-3.9 refusal, routing and outside-a-checkout tables; the routing table runs its 33 rows in one module-scoped scratch repository instead of a `git init` per row; its row helper and doctor row are renamed `bogus_row` and `DOCTOR_BOGUS_ROW`; and the empty-first-argument help cases join the help-spelling test as two more rows. The dispatch tests keep their golden-help path beside `SCRIPTS` and drop the empty `help` section header.

## 7.3.90

The phase table answers a handoff's required sections by its file name (`handoff_sections`), and the handoff validation and the autopilot and phase tests read them from it. Every read of the flow's recorded issue through `require_issue` alone, `handoff post`, `handoff fetch`, the autopilot noun's plan-number read and its `flow_issue`, now goes through `recorded_issue`, which passes the exit code on. `handoff_store` takes the issue as a plain optional value, and the comment store has one `fetch_due`. Four tests that repeated their neighbours' setup fold into them under the `issue_bound` fixture, and the file store's no-flow-state test keeps only its readiness. No command's output, message or exit code changes.

The gh adapter reads its PR listings, but for the open PRs with their bodies, through one row helper, `_pr_rows`, and names its PR-line refusal once, as `PR_LINE_UNPARSED`; every listing and refusal message is unchanged. The gh fake now reads a stored closing issue by the parser's plain-number rule, skipping an empty line and refusing any other text with `Unparsed`, and gains a `pr_closing` seeder. The Trust module's PR-record type variable is constrained to the five records it filters, `pr read`'s malformed-line test keeps only its caller case, and the close-missed tests' `merge` helper is renamed `merged_pr`.

## 7.3.89

The docs lint's first-block reader and the audit noun's field split, report-numbering check and report renderer now judge code fences by common's `fenced`, as the width check does: a four-backtick fence holding a three-backtick line, and a tilde fence, are read as one fence everywhere, and a four-backtick or tilde `mermaid` fence still renders as a diagram. The audit noun's `FENCE` constant is gone.

## 7.3.88

Zero-padded numbers in agent-written or human-written text are now read in canonical form, so `012` means issue 12. A spec review's `tickets.md` reads its ticket, `by` and `@@ closed` numbers in canonical form: a `012` ticket item is applied to ticket #12 from `ticket-12.md`, a `block 012 by 12` item is refused as a self-block, and `by 05` matches a listed `#5`. `pr release` gives each issue a merged PR body refers to as `Closes #<n>` in canonical form, once, so `Closes #012` closes issue 12. A resumed breakdown publish reads its save point's `numbers` positions in canonical form, so a record an older version wrote as `01` is found for draft position `1` and that ticket is not created a second time. The gh test fake decides a canonical number with `canonical_number`, and the finding-triage and ticket module docstrings name exactly the verbs that canonicalize their number arguments.

## 7.3.87

The test fixtures turn git's background maintenance off in every repository `origin_clone` makes, and in the branch-sync tests' pusher clone, so no origin-and-clone template is still being repacked while a test copies it. `ticket_repo` now copies its template through the shared `copied_origin` helper, gaining its index refresh, and `origin_gone`'s docstring gives the reason its rename still holds.

## 7.3.86

The flow's spec phase step 5 no longer loops on a stale breakdown save point. When `breakdown state` answers `complete`, step 5 now checks with `ticket exists` that the spec issue still has its breakdown, as quick implementation's step 3 does. If a `ticket retire` died before removing the save point, the phase stops, names `bash "$ORCH" ticket retire <spec issue>` as the repair that finishes that retire, and says a rerun of the spec phase then breaks the issue down again; a GitHub read failure stops it with `/orchestrator:abort` offered.

## 7.3.85

The pytest suite clears git's repository overrides (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`,
`GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY`) once, for the whole session, before any fixture is
set up, so a run started from a git hook never builds its throwaway repositories in the
caller's repository. The per-template guards are gone.

## 7.3.84

The branch-sync tests no longer assert the `branch sync extra` usage error twice: the parametrized usage-error test drops its `extra` case, which the dedicated detached-HEAD test already asserts.

## 7.3.83

Fold the review-record tests' duplicate one-read test into the terminal-record
fallback test, which now asserts both the retired record's path and that the
read opens the flow state file once.

## 7.3.82

The Bash guard hook now decides whether a session is an autopilot session
through `autopilot_active`, rather than reading `ORCH_AUTOPILOT` itself, so
that helper is the one reader of the variable, as its docstring says. The
hook's behaviour is unchanged.

## 7.3.81

Ten stdout sites that print a list of lines after every read is done now go through the common module's `lines_print`: `agent show`, `agent get` and `agent definition` (so the agent noun no longer calls `sys.stdout.write`), `handoff check`'s verdict lines, autopilot's candidates report and questions rows, breakdown publish's ticket numbers, `ticket next`, `ticket list` and the ticket-worktree listing. Every command's output is byte-identical; no behaviour change.

## 7.3.80

Finding triage's scan asks git whether a finding's filed SHA is an ancestor of the ref only when the Lines fate outcome reads the answer, and at most once per finding: lines a commit touched, a range past the file's end and a file changed only elsewhere no longer start an unread `git merge-base --is-ancestor` process. Every finding's Lines fate is unchanged.

## 7.3.79

Fix four stale doc passages: CONTRIBUTING's Layout now names the test
auditor among the fresh agents and lists the agent noun's `definition` verb,
and How it works names the autopilot `reenter` verb and counts the
quick-implementation `PostToolUse` hook as the second, not the third.

## 7.3.78

Eight refusal tests that read no git state no longer build a real git repository first: `branch sync`'s usage errors, `branch base-sha`'s argument-before-detached-HEAD case, `side-checkout`'s refusals on an unreadable checkout list, its remove usage before that read and its unknown-op refusal, and `ticket-worktree list`'s refusal of an unreadable checkout list now run through each noun's `run` on a FakeGit, keeping every exit code, stdout and verbatim stderr, and saving about 0.3 s of suite CPU (estimated). No behaviour change.

## 7.3.77

The autopilot container's shadowed-start tests make one shadowed start instead of six: the six read-only checks of a start on a reused clone holding stale local keys are one test asserting every observation they made on a single start, saving about 0.35 s of suite CPU. The hooked check of the local keys left at each global agent write keeps its own start. No behaviour change.

The docs linter's CLI tests drop three end-to-end entry runs (the no-merge-base `--base-rules` run, the `NO_VERSION_BUMP` run and the `--base-rulez` usage refusal) whose assertions in-process tests already make with the same text, saving about 0.2 s CPU per full verification.

## 7.3.76

The branch-sync tests drop the "a branch with no upstream is never pushed" test, which repeated the plain-sync scenario of the "origin's base tip is merged" test: that test now also asserts that the flow branch never reached origin, so the suite runs one fewer sync fixture with no loss of coverage.

## 7.3.75

The hook entry's argument-refusal tests - an unknown or missing hook, an
unknown host, and `--host` before the hook name - now run in-process through
the entry's `main` instead of starting a process each, with no behaviour
change.

## 7.3.74

The changelog-rule tests of the docs linter build their git repository once per module and give each test its own copy, in place of building it from scratch for every test, so they run faster. No behaviour change.

## 7.3.73

Cut the dispatch tests' setup cost, with no behaviour change: the five test
cases that run `orch.sh` without python3 share one module-scoped PATH with no
python3 on it, in place of each building its own directory of symlinks.

## 7.3.72

The verification noun's tests now copy a one-commit repository built once per test module instead of building a fresh one for every test, which cuts their setup CPU time. No behaviour change.

## 7.3.71

Four verification tests that block on a run that can never finish now wait no longer than their cases need: the re-attach case and the two pidless-record cases block for 0.05 s instead of 0.2 s, and the ceiling case for a command ignoring TERM runs under a 0.1 s grace instead of the shared 0.3 s, saving about 0.8 s of suite wall time. Every case asserts what it did before. No behaviour change.

## 7.3.70

The autopilot container's two clone-mismatch tests, one asserting the refusal line and one asserting the clone is kept, are merged into one test that makes both sets of assertions on a single start, so the suite sets up and starts that reused clone once. No behaviour changes.

## 7.3.69

The docs linter's agent-frontmatter rule now holds every auditor to exactly `tools: [Read, Grep, Glob, Write]`, picking auditors by the auditor role's `orch-*-auditor` name shape in `orch.agent` instead of a hand-kept list of two names. The doc auditor, which the list left out, is now checked, and any future auditor is checked with no edit to the rule.

## 7.3.68

The docs linter no longer pins the local flaky rule's wording in the fixer,
implementer and resolver agents, in line with ADR-0027: docs are linted by
structure, never by wording.

## 7.3.67

The claim fixtures of the gh contract tests now copy a template built once per module, with git's background maintenance off in it, instead of building a bare origin and a clone with real git for every test. No behaviour or test-assertion change.

## 7.3.66

The help-listing and help-spelling tests now run in-process instead of through `orch.sh`, with no behaviour change.

## 7.3.65

The autopilot container's ten read-only default-start checks now share one start: one test makes the default start through the entrypoint's `main` and asserts every check on what it left, instead of ten tests each paying for the same start. Every case stays asserted at the same seam. No behaviour change.

## 7.3.64

Five skill passages now say what the code does: the spec review's "A retire holds for every later round" bullet says a later round with no edit applied records **Not checked - no edit applied**; the review termination reference's `failing` bullet gives the **Required check** meaning, every check on the PR's head commit when the base branch's protection names none; the `03-implement.md` handoff template says `pr open` writes `Closes #<issue>` into the default branch and `Refs #<issue>` into any other base; the spec-phase reference says step 5 sees `breakdown state` print `none` after a retire; and `/orchestrator:questions` handles a `stop` line with an empty URL field, showing the phase alone and still offering `autopilot resume`. No behaviour change.

## 7.3.63

A quick implementation rerun after a ticket breakdown that failed partway now finishes it: the quick-implement skill's step 3 reads `breakdown state` first, as the flow's spec phase does, and on `partial` publishes the rest of the saved draft rather than working a partial ticket frontier. On `complete` it still reads `ticket exists` for a published or collapsed breakdown, and, when a retire died before removing the save point, stops and names `ticket retire` as the repair. Step 2 now says truthfully what a rerun does after the spec review retired the breakdown and the new one failed.

## 7.3.62

Eight of `ticket reclaim`'s guard cases, and its detached-checkout and unreadable-state refusals, now run on FakeGit through the ticket noun's entry, each asserting its exact exit code, stdout and stderr, instead of building a real repository and a ticket worktree only to watch reclaim refuse. Two guard cases, one per arm of the guard, stay on real git to prove a refusal discards nothing. This saves about 0.4 s per suite run. No behaviour change.

Corrected nineteen comments, docstrings and `orch.sh help` entries that had
drifted from the code. The `issue comments`, `pr comments` and `spec comments`
help entries now say they write every trusted comment, dropping other
authors' comments with an `orch:` line on stderr, and the `spec-review apply`
entry says where the issue comes from in each mode.

## 7.3.61

The dispatch tests no longer re-run each noun's behaviour through `orch.sh`: they keep only the end-to-end checks of `orch.sh`'s python3 check and its handoff of every argument to the package, saving about 3.4 s of suite CPU. An in-process routing table in the entry-point tests now runs the package's entry `main` for every noun `cli.main` routes, plus `health`, and checks each noun's own line; the removed nouns `mp-skill` and `suite-cost` are proven unknown commands in-process, and the git adapter's tests read a padded config value back trimmed and a local value over a global one against a real repository. No behaviour change.

## 7.3.60

The git-backed branch-noun, branch-sync and git-adapter tests now copy repositories built once per module, with no behaviour change.

## 7.3.59

The phase table and its pure queries move out of the handoff module into a new leaf module, `orch.phases`, which imports nothing from the `orch` package. Its rows are a `PhaseRow` named tuple read by field, and a new `phase_row` lookup returns a phase's row. Flow state and the autopilot noun now import the phase list at the top of their modules, dropping the function-local imports that dodged an import cycle. Every command's output, message and exit code is unchanged.

## 7.3.58

An issue, PR, ticket or redo number written with leading zeros now means the same number as without them, everywhere `orch.sh` used it as text. A new `canonical_number` in `orch.common` drops the zeros right after each site's own `plain_number` check. So `issue close 12 --duplicate-of 012` dies as a self-duplicate before any gh call. `pr publish 012` writes `Closes #12`. `ticket close 012` runs the branch-merged guard on `t12`. `breakdown publish 012` resumes from issue 12's save point. `spec-review begin 012` and `review-pass begin 012` see the flow that holds issue 12. `side-checkout add --issue 012` writes marker `12`, and a marker an older version wrote as `012` is read as `12`. The commands this also covers are finding-triage's `scan` and `bundle`, the ticket report, reset, retire and reclaim commands, `spec-review apply --issue`, `breakdown state`, `review ci`, `review retire`, an audit report's `@@ top` and `@@ areas`, and a ticket draft's `@@ ticket` and `@@ blocked-by` positions. Inputs accepted before are still accepted.

## 7.3.57

The `ticket_repo` test fixture now copies a git repository built once per test session instead of building a fresh one for every test, which cuts the ticket and ticket-worktree tests' CPU time.

## 7.3.56

`finding-triage scan` fetches each source PR's head ref at most once per scan.
A later finding of a PR already fetched in the same scan, whose filed SHA the
clone still lacks, makes no fetch and no second resolve, whether the first
fetch succeeded or failed, and is reported `unknown` with the same detail as
before. A later scan fetches again. The scan's output is unchanged.

## 7.3.55

The docs linter's line-width rule now judges markdown code fences by common's fence rule instead of its own tracker. A fence opens and closes only after at most three spaces of indent, so a fence-like line indented four or more spaces or by a tab is prose, and the over-long lines after it are no longer silently spared from the 80-column check. A fence-like line in frontmatter still opens no fence, and no doc in the repo changes verdict.

## 7.3.54

`ticket publish` and `breakdown publish` now link a ticket they have just created without first reading the parent's sub-issue listing or the ticket's blockers, so each fresh ticket costs up to two fewer GitHub reads, and a fresh breakdown of T tickets makes T fewer sub-issue listings. A ticket `breakdown publish` resumes from its `created` record is still checked first, so a resume never writes a link or edge twice, and every link is still read back twice-checked. On a fresh ticket, a failed sub-issue listing or blockers read now stops the publish at the read-back, after the link and edges were written, with "gh could not read ticket #<n>'s links: ...". Doctor's sub-issues warning now names breakdown publish's sub-issue link as the step it will fail at.

## 7.3.53

The version-bump module judges one changelog fragment from its bytes
(`fragment_problem`), and the docs linter's changelog fragment rule asks it
directly instead of running a bump on a scratch checkout. The linter no longer
makes a temp root or installs a TERM handler; every docs-linter finding line
and every version-bump refusal line reads as before.

## 7.3.52

The repo's dev width hook no longer asks git for each changed file's repo root
after a Bash call: every `.md` or `.sh` file the call changed is checked against
the checkout root it already holds, so a call that touches many files starts no
extra git process per file. A tracked file under a directory later made into its
own repo with `git init` is now judged by the outer checkout's coverage. The
width rule's per-file form without `--root` looks up each directory's repo root
once per run rather than once per file.

## 7.3.51

The autopilot concept that other modules read when they load - whether this is an autopilot session, the autopilot directory, the UTC stamps, every Limit pause file and the GitHub limit record - now lives in its own concept module, `orch.autopilot_session`. The plan's `## Autopilot` block report moved into `orch.handoff`, and the session log append moved into `orch.session_log`. Importing gh, liveness, trust, checkout, pr, phase, spec, spec review, doctor or handoff no longer loads the 2000-line autopilot noun, and the noun now imports its collaborators at module top, with no function-local imports and no `TYPE_CHECKING` block. Every command's output, exit codes, messages and pause files are unchanged.

## 7.3.50

The gh adapter's five PR listings - the open PRs from a branch, with their bodies and with their mergeability, the merged PRs from a branch and with their closing issues - now answer typed records (`ListedPr`, `OpenPrBody`, `OpenPr`, `MergedPrHead`, `MergedPr`) instead of tab-joined lines. Each listing's one parser sits beside its `--jq` expression, the gh fake builds the same records straight from its store without emulating jq, the fork-PR filter takes and returns records, and callers read named fields. ADR-0033 is amended to say adapter operations answer typed records where their callers read fields. Every `orch.sh` command's output, exit codes and messages are unchanged.

## 7.3.49

The review loop's record read - the terminal-state read with its `pre-redo-<n>/` fallback, `review retire`'s move, the budget fallback and the half-finished-redo test - now lives in its own module, `orch.review_record`, so the review and redo nouns no longer import each other and `orch.sh status` no longer loads the review, redo or phase nouns. Every output, exit code and message of `review`, `redo`, `doctor` and `status` is unchanged.

## 7.3.48

The busy-checkout and discard checks now read every fact of the checkout they judge - its branch, its working tree, a merge or rebase in progress - at the checkout's own root, whatever checkout of the same repository the git adapter runs in. The planning-allowlist scan takes the checkout's root, and the git adapter's top-level dirty-path read is replaced by one run in the checkout it names. Every current caller already judged the checkout its git adapter runs in, so no behaviour changes.

## 7.3.47

The Handoff store is bound to the flow's issue once, when `handoff_store`
makes it: phase advance, redo review, redo spec and doctor's handoff check
bind the issue their entry read already took, and the other callers' store
reads the recorded issue at most once. No store method takes the issue, and
the file store never reads it. No message, doctor line or exit code changes.

## 7.3.46

The CI gate, the CI probe and the `review ci` wait now live in their own module, `orch/ci.py`, instead of inside the review noun. `orch.sh pr ...` and `orch.sh review-pass ...` no longer load the review noun and the modules only it brings in. Every command's output, exit codes and messages are unchanged.

## 7.3.45

A spec review's round directory now has one owner, `orch/spec_round.py`, whose `Round` decides a round's state in one place, `applied.log` included. `spec-review apply` rerun on a completed round now says the round is complete and to run the next round, instead of claiming a write failed. A round whose `applied.log` records landed writes that no saved answer resumes and no `round-complete` closes is refused as stranded, with a message telling you to start the round over in a fresh round directory. `spec round` prints `<k> <n>` for such a round, where a held one printed `<k> <n> waiting`. The spec noun's imports of the issue noun and the Standing chain now sit at the top of its module.

## 7.3.44

Finding triage's scan now looks up a finding's stand-in, the newest commit since the filing to touch its file, only when an outcome reads it: after an exact deleting-commit lookup for deleted lines fails, or when the lines cannot be followed past the file's end. Lines a commit touched, lines changed only elsewhere in the file, never-reached lines that can be followed, and deleted lines whose deleting commit is found no longer run that `git log`, so the scan runs one git command fewer for each such finding. Every finding's fate is unchanged.

## 7.3.43

`review ci` now reads the repo's evidence of CI only when it needs the answer: while the grace remains, or once for a `none` verdict's detail line. Once the grace is spent, a call whose widened probe answers anything else skips the two git reads and, in a repo with no workflow files, the three GitHub reads it used to make on every call of a long wait. Every verdict, its wording and ADR-0032's grace rule are unchanged.

## 7.3.42

`orch.sh finding-triage bundle` no longer reads each member's comments when it makes a new bundle: no member can carry the just-created bundle's `Bundled into #<bundle>` marker yet, so a new bundle of N members makes no comment reads instead of N. A member's comments that GitHub cannot read, or that do not parse, no longer stop a new bundle, and a new bundle no longer prints the `ignored <n> comment(s) from untrusted authors` notice. `bundle --into <B>` still reads each member's trusted comments and does not comment again on a member already carrying the marker.

## 7.3.41

Two flows that share a slug and are archived in the same second - by one `side-checkout prune` sweep, or by a rerun after a failed archive - now each get an archive directory of their own: the second takes `<stamp>-<slug>-2`, then `-3` and so on, claimed by an exclusive directory creation. Before, the second archive silently overwrote the first flow's `state.json`, or died half-moved on a directory both flows held, such as `spec-rounds`.

## 7.3.40

The watcher's tick and the session wrapper (`autopilot run`) no longer start a `git worktree list` process each time they check for a GitHub limit pause - after a failed stale stop or pickup, at the start-up read and before each retry of a stop - but use the main checkout their verb already found, and read the GitHub limit file once per check. The stop paths reuse the verb's one gh adapter. The same pauses hold, the same waits are slept and the same stops land.

## 7.3.39

`orch.sh issue next` now reads each candidate issue's parent and open-blocker count with one GitHub REST read instead of two, halving the gh runs and core-pool quota a parentless candidate costs. The Next issue it picks, its output, its exit codes and its blocked-by listing fallback are unchanged; a failed read now exits 2 with `orch: gh could not read the parent and blockers of issue #<n>: ...`.

## 7.3.38

`review known-items` in an autopilot flow now reads the flow issue's comments once per call, not once per handoff: the Handoff store gains `read_many`, one read of several handoffs, which `read` delegates to. The known-items file and every refusal are unchanged.

## 7.3.37

The docs linter's compose rules now skip blank and comment lines in `docker/compose.yaml`, as YAML does. A blank line or a column-0 comment inside a `build.args` block no longer hides the args after it, so a later arg missing from `docker/.env.example` is flagged; a commented-out arg is no longer flagged; and a blank line or comment inside the autopilot service or its `environment` block no longer gives a false "does not pin ORCH_CLONE_DIR" or "does not mount the repo volume" line.

## 7.3.36

`orch.sh autopilot watch` now holds the clone's watch pidfile by a kernel
lock for its whole life, so exactly one watch runs per clone even when two
start together over a stale pidfile, and a watch that exits removes only a
pidfile it holds - never the pidfile of a watch still running.

## 7.3.35

An autopilot claim now records a claim identity scoped to the clone rather than the machine: `ORCH_HOST_ID` when set, as an autopilot container sets it, else the hostname plus the first 8 hex digits of the sha256 of the main checkout's real path. Two clones of one repo on one machine, each running `orch.sh autopilot watch`, no longer failure-stop and release each other's live claims, and `orch.sh doctor` in one no longer warns that the other's live claim has lost its process; each clone's own dead claims are still cleaned up by its tick and reported by its doctor. Doctor's warning about another identity's day-old claim now names the clone by its claim identity and the claim ref to delete. Upgrading: a claim taken under the bare hostname by a session that died before the upgrade, and never cleaned up, now reads as another identity's and holds a cap slot until released by hand with `git push origin :refs/orch/claims/<n>`; doctor names it once it is a day old.

## 7.3.34

`orch.sh side-checkout add` and the finished sweep it and `/orchestrator:finish` run no longer crash with a Python traceback when run from inside a finished side checkout that the sweep removes. The git adapter, when given no fixed working directory, kept the top level of the directory the process started in and ran every later top-level git read there, even after the process changed directory and that directory was deleted. It now reads the top level again after each change of directory, so the sweep's merged-PR close for each later finished checkout reads from the main checkout it entered. A top-level read made from a deleted directory now fails as it does outside a checkout instead of raising. An adapter pinned to a directory is unchanged.

## 7.3.33

The docs linter's SKILL.md body-size rule (Antigravity CLI's 24000-byte load cap) now measures every `skills/*/SKILL.md` that is a file, whatever sorts first in byte order. An entry named `SKILL.md` that is not a file, such as a directory or a dangling symlink, is skipped and adds no line of its own; before, when such an entry sorted first, the rule returned nothing and an over-cap SKILL.md after it linted clean.

## 7.3.32

`orch.sh issue close` and `orch.sh autopilot reply` now judge their comment or reply file by its text rather than its byte size. A file holding only whitespace (spaces, tabs, newlines, carriage returns, vertical tabs or form feeds) is refused with the verb's existing `comment file is empty: <path>` or `reply file is empty: <path>` message before any gh call, so an issue no longer closes without its closing comment, and a blank reply no longer lifts `needs-human`. An unreadable reply file, or a comment or reply file that is not UTF-8, is now refused with `could not read comment file: <path>` or `could not read reply file: <path>`, the reply file before the standing guard. A file with real text is sent exactly as before.

## 7.3.31

`orch.sh base clear` and `orch.sh base set <default branch>` now fail when git cannot remove the base setting, such as under a held `.git/config.lock`: the run exits with git's own status and prints git's own stderr, as a refused `base set <other branch>` already did, and prints no base note or flow note. Before, both printed the old base note and exited 0 while the old base branch stayed in effect. Clearing a setting that was never set still succeeds.

## 7.3.30

The handoff check now fails closed on a flow state it cannot read: a `.orchestrator/state.json` that exists but is not exactly one JSON object (truncated JSON, trailing text, an array) requires `## Host fallbacks`, the same as a missing one, where it was taken to be a flow from before 1.0.0 that is exempt. Only a readable state with no `host_fallbacks` true stays exempt. So `autopilot start` in a checkout with an unreadable state refuses a plan with no `## Host fallbacks` and posts nothing, rather than posting a plan comment doctor later fails, and still posts one that carries the section; and the watcher's minimal plan for a hand-labelled issue carries `## Host fallbacks` even when the watcher's main checkout holds an unreadable state. `handoff validate`, `phase advance` and `handoff post` keep refusing an unreadable state as before.

## 7.3.29

The Bash hook's command walker now starts a comment at an unquoted `#` by bash's word-start rule: at the start of a line no backslash continuation joined, when the part is empty, or when its last character is a blank or one of `;&|()` that no backslash escape added. A comment line inside a trailing-`|` continuation (`ps aux |` newline `# avoid pgrep` newline `grep x`) and the same-line forms `|#`, `&#`, `(#` and `)#` are no longer read as code, so a pgrep word in such a comment no longer draws a poll deny, and a reader fed by a pipe across a comment line is no longer denied as reading stdin. A backslash continuation (`echo a\` newline `# pgrep`) and an escaped separator (`echo \;#x; pgrep y`) still keep the `#` in a word.

## 7.3.28

The docker fake's test module drops its `# --- the fake's store ---` banner, which headed only the UTF-8 seeding test, so its layout agrees with its docstring: every test in the module is about the fake's store. No behaviour or test changes.

## 7.3.27

Rename the gh fake test of the open-PR listing's zero padding to `test_the_open_pr_listing_skips_a_zero_padded_pr_and_keeps_pr_zero`, so its clause order matches its siblings: the skip clause first, the keep clause second.

## 7.3.26

The agent-sync tests name the `non_opt_in_rows` loop local `env_param`, since it holds a `pytest.param`, so every remaining `env` in that section is an environment dict. No behaviour or test id changes.

## 7.3.25

The common-module tests' permission-refusing stub, `refused`, is now defined
inside the one test that uses it, the parametrized removal-failure test, so
every one-use raising stub in the common-module and fake-GitHub tests takes the
same nested shape. No behaviour change.

## 7.3.24

The grilling hook's tests name the grilling SKILL.md path `GRILLING_SKILL_FILE`,
and the host tests name the orch-flow SKILL.md path `ORCH_FLOW_SKILL_FILE`, so
neither test constant shares its name with the code constant that holds the
skill's name. No behaviour change: the same tests run and pass as before.

## 7.3.23

The docker fake's seeder (`DockerStore`) no longer hides a failed removal: dropping a canned file it cannot remove now raises, as the gh fake's `FakeStore` already does, while dropping a file that is not there stays no failure.

## 7.3.22

Drop the gh fake test that listed PR #0 with the open PRs, which the zero-padded-PR open-listing test already asserts, and rename that test so its name also says it keeps PR #0.

## 7.3.21

The gh fake reads the repo's label details from its store in one place: a
module-level `_repo_label_details` reader beside the labels file's path
helper, which `FakeStore.repo_labels` answers through and `FakeGh.labels_detail`
slices to its limit. No behaviour change: both answer exactly as before.

## 7.3.20

The hook modules now name the `grilling` and `orch-flow` skills once each, as
they already named `orch-interview`: `GRILLING_SKILL` beside the interview
skill's constant in the grilling hook, and `ORCH_FLOW_SKILL` in the hooks' core
module, read by the grilling hook's next/redo lines and the edit guard's
start-flow wording. The grilling hook's entry-point alternation is built with
one `"|".join(...)`. No behaviour change: every hook prints exactly what it
did.

## 7.3.19

The docs lint now reports a forbidden tool on a role-mapped agent's `tools:` flow list once, as `lists <tool>`, and no longer repeats it as agent sync's Antigravity translator refusal.

## 7.3.18

Pay once for each agent-sync case in the agent noun's tests, with no
behaviour change: the plan-level test of an untranslatable agent's tools-line
part is dropped, since doctor's untranslatable-agent test already asserts that
part through its remedy; and the bare-sync ignores-keys test builds its rows
from its key list and `JUNIE_FIRST_ENVS` in turn, cycling the shorter, so an
environment or key added to either list gets a row on its own.

## 7.3.17

On Antigravity, the docs now say that only a root session's turn whose prompt
names a planning entry point, such as `/grill-me`, gets the planning message,
and that a subagent's model calls send nothing, as the hook already behaved:
the Antigravity docs' Hooks section, how-it-works and the host-capabilities
table no longer promise the message on a subagent's prompt. A new hook test
pins that a subagent's first model call naming `/grill-me` sends no message
and writes no planning marker.

## 7.3.16

Lift the tests' name-to-text writer into one shared conftest helper,
`write_files`, with no behaviour change: the gh fake tests' `plant` and the
spec tests' own `write_files` are gone, and the review-standards, doctor,
docs-lint names, spec-round and audit-file tests that wrote each entry of a
name-to-text mapping into a directory by hand call it.

## 7.3.15

Write each of the gh fake's per-field store readers and path helpers in one
shape, with no behaviour change: the "read a store file as `cat` prints it"
helper is module-level and shared by the commits reader and the branch
protection and rules reads; the mergeability, merge-time, creation-time and
PR URL readers answer their own layout default; one path helper joins the
checks cursor path; and the repo labels reader parses the labels file in
`labels_detail`'s shape.

## 7.3.14

The gh fake's numbered listings - the open-issue listings, the sub-issue
parent lookup, `FakeStore.pr_numbers`, `claim_list`, the next-number
counter's unseeded fallback and the PR listings - now all read their
directory through one helper that keeps only entries named by a canonical
number, the name `int()` writes back unchanged. A seeded `007` entry is
skipped everywhere instead of being read as entry `7`, `0` is still listed,
and a non-numeric `subs/` entry no longer makes `issue_parent` raise.

## 7.3.13

Removals that should tolerate only a missing path now do so through one
helper. `orch.common` gains `rm_rf_or_raise`, the raising directory
counterpart of `rm_f_or_raise`, and `rm_rf_or_die` is built on it. The gh
fake's `FakeStore.issue`, `FakeStore.pr`, `FakeStore.unfail` and its
"notadir" clone now raise when their path cannot be removed, where they
silently left stale files behind. The five sites that wrote `rm_f_or_raise`'s
body by hand (`rm_f_or_die`, `version_bump`'s delete, the old session log
prune, and the grilling and quick-implementation hooks' marker removals) now
call it, each keeping its own messages and exit status.

## 7.3.12

Move copied hook-test setup into the tests' shared conftest, with no
behaviour change: agy's five write tools are listed once there, independent
of the guard's own list, for the hook-entry and guard tests; the two hook
tests that made their TMPDIR read-only by hand use `read_only`; and a new
`both_markers` seeder writes a session's grilling and planning markers at
every site that seeded both, replacing the session-start tests' own
`make_markers`.

## 7.3.11

The paste guard hook reads more plainly: `_last_view` is a plain loop that keeps the last pass line's view.md, and the helper that picks the host's transcript and scanner is renamed `_check_host_transcript`, so it is no longer told from the public `check` by an underscore alone. The guard behaves as before.

## 7.3.10

Make the hook tests cheaper and read one way, with no change to any hook: the
inherited-host case is checked once, by the `hooks/hooks.json` guard-line test
that asserts Claude Code's deny, and the `session_start`-line test that
repeated it is dropped; the Antigravity paste-guard legs pass their deciding
functions, `agy_ask_decision` and `agy_stop_decision`, as the Claude Code legs
do, in place of a helper that branched on the leg's name; and the Antigravity
edit guard's source-write test runs each write tool with `Path` only, with one
separate test for `TargetFile`, 6 guard runs where there were 10.

## 7.3.9

The hooks, the host module and the hook entry now name each host (`CLAUDE`, `JUNIE` and `ANTIGRAVITY` in `orch.host`), Antigravity's read and shell tools (`read_file` and `run_command`, in the hooks' shared core) and the `orch-interview` skill once each, and read those names at every site that spelled them, so a mistyped name fails loudly instead of quietly taking Claude Code's path. The Bash hook settles its host through the shared core's `payload_host`, the same rule the payload reader applies. No hook behaves differently on any host.

## 7.3.8

The gh adapter's in-process fake (`orch.gh_fake`) now reaches every per-issue
and per-PR store field, and its edge, claim and repo-label files, through one
module-level helper per field, shared by `FakeGh` and `FakeStore`. The PR
listings reach each PR by store and number alone. The None-when-absent readers
are renamed `_first_line_or_none`, `_state_or_none` and `_pr_state_or_none`. The
module docstring records why the fake's top-level knob, log and failure files
are exempt.

## 7.3.7

The read-only audit skills (`orch-audit-docs`, `orch-audit-code`, `orch-audit-tests`) now give the full reason they run no `agent sync`: it would write agent copies into the checkout, `.junie/agents/` for Junie and `.agents/agents/` for Antigravity, where they named only `.junie/agents/` before.

## 7.3.6

The Antigravity guide's Hooks section and How it works' Activation section now say that a pending planning message, recorded by a `read_file` of a planning `SKILL.md`, is sent by the root session's next model call, as the `grilling` hook does: a subagent's model call neither sends nor deletes it.

## 7.3.5

Rename the finding-triage write tests' helper that returns an issue's state
and close reason from `state_of` to `state_and_reason`, so it is no longer
mistaken for the fake store's state-only `state_of` reader, with no change to
any behaviour; the bundle-failure test that needs only the state reads it
through the fake's reader directly.

Drop three gh fake seeder tests that repeated another test's case: the
dropped-label case stays asserted by the store-layout test and the pr noun's
publish test, the `pull` case by `test_issue_state_answers_pull_for_a_pull_request`,
and the `no_comment_url` case by
`test_issue_comment_url_answers_the_posted_comment_s_url`.

## 7.3.4

The docs lint now reports a role-mapped agent whose `tools:` line is not a YAML flow list once, as `tools: is not a YAML flow list`, rather than also repeating it as `agent sync`'s Antigravity translator refusal.

## 7.3.3

Cut the agent noun's test cost, with no behaviour change: the doctor-records
tests share one `home` fixture in place of fourteen copies of the same empty
home setup, and the bare `agent sync` tests drop the host-detection rows that
asserted nothing new. The three Junie-first environments stay on the
global-only-settings and clean-checkout cases, the ignores-keys test pairs each
environment with a key, the two Antigravity opt-in tests run once under Claude
Code, and each on-host test runs under the one variable a real host session
sets.

## 7.3.2

Internal cleanup of the agent module, with no change to any message: the writer's refusal is now the `UntranslatableAgentError` exception, which names the part of the agent file to fix, so doctor's remedy for an untranslatable plugin agent comes from the cause rather than a hard-coded Antigravity line; the Antigravity tools translator is renamed `_translate_tools_in_place`; and bare `agent sync` reads each host's `always_planned` from the host table, as doctor does, in place of a duplicate tuple.

## 7.3.1

The gh fake's store layout is spelled outside `orch.gh_fake` only in the three places CONTRIBUTING names again. `FakeStore.settled()` answers the store minus its bookkeeping - the fault-injection files under `fail/` and `lag/` and the read-side counters the fake moves as it answers - and replaces the tests' snapshot-key filters; `test_spec` reads issue 15 through `FakeStore`'s per-field readers. `FakeStore.repo_labels()` now answers parsed (name, colour, description) tuples, so the two duplicated `repo_labels(seed)` test helpers and the raw tab-separated label assertions are gone. CONTRIBUTING, the `seed` fixture's docstring and `orch.gh_fake`'s module docstring name both readers.

## 7.3.0

On Antigravity, a plugin agent the session has no current copy of - its copy new or updated by this run's `agent sync`, or "not found" for any other reason, such as a read-only audit's hunter in a checkout never synced - now runs as a defined agent: `define_subagent` defines `orch-<name>-defined` once per conversation, pointing at the plugin's own agent file as its brief, and `invoke_subagent` starts it on the role's Antigravity model tier. It is the new first tier of the **Start a fresh subagent** fallback, before the general-purpose agent, and is still recorded as a host fallback, since a defined agent has no tool allowlist. The new `orch.sh agent definition <agent>` prints the four values a skill passes, and a docs-lint check keeps the tier in `docs/host-capabilities.md`. ADR-0073 records the decision, and the glossary gains **Defined agent**.

## 7.2.1

The Antigravity docs now record that standalone `agy 1.5.25`, like `agy 1.5.24` through T3 Code, reads `.agents/agents/` only at session start and runs an updated agent copy as the session loaded it, and that `invoke_subagent` takes no definition while a separate `define_subagent` tool can define one mid-session (its use is planned in #4647).

## 7.2.0

On Antigravity CLI the plugin's lifecycle hooks now run, from a second
`hooks.json` at the plugin root that only `agy` reads, whose commands run
`hook.py <hook> --host antigravity` (ADR-0072). The `orch.hooks` modules read
`agy`'s camelCase payload and write its output shapes. A planning session
gets the planning message once, naming `ask_question` and `/orch-flow`. The
edit guard arms while planning, keyed by `rootConversationId` so subagents are
guarded too, and lifts on a `read_file` of the plugin's own
`orch-quick-implement/SKILL.md` or `/orch-quick-implement` in the prompt. The
paste guard pair guards the spec review's batch question, reading `agy`'s
`transcript_full.jsonl`. The `run_command` guard refuses a subagent's
`pgrep`/`pkill` and plain stdin reads, deny only. A new root session clears
its markers. `docs/host-capabilities.md` and `orch.sh doctor` no longer report
these capabilities as fallbacks on Antigravity. Claude Code's and Junie's
hooks are unchanged.

## 7.1.2

On Antigravity, `orch.sh agent sync` - bare, with `--host antigravity`, or run
by `agent set` and `agent clear` - now prints one `orch: ` line whenever it
writes, updates or deletes an agent copy, listing the copies by kind and saying
to start a new `agy` session, since `agy` may read `.agents/agents/` only when
a session starts. A sync that changes no copy, and any Junie sync, stays
silent. `orch.sh doctor`'s Antigravity copy drift remedies now end with
`, then start a new agy session`, and the host capabilities doc tells a skill
whose sync reported changes how to start and record its agents.

## 7.1.1

Through T3 Code, Antigravity now starts the plugin's agents natively with
`invoke_subagent` from their agent copies, as standalone does, keeping their
tool allowlists and model tiers: the `delegate_task` host fallback is dropped
after a re-test on `agy 1.5.24` (ADR-0071). The docs also record that `agy`
reads `.agents/agents/` at session start, so a plugin agent reported "not
found" after a mid-session `agent sync` starts as a general-purpose subagent
briefed with its file, recorded as a host fallback.

## 7.1.0

A case the spec's Testing Decisions name, at the seam they give for it, now
outranks a test-cost finding (ADR-0070). The Standards reviewer reads the
Testing Decisions before raising Duplicated coverage or Expensive seam against
a test, and names the test that keeps a named case asserted. Review-loop
triage gains a third Authority demotion, Spec-named tests: a finding whose fix
would leave a named case unasserted at its seam, or that names no surviving
test, becomes a recorded note in every iteration, the final one included, and
the closer lists it under `## Demoted`; a spec that cannot be read demotes
every test-deleting finding as `spec unread`. A review pass declines such a
finding with the Testing Decisions line as its reason. A docs-lint check pins
`Testing Decisions` in the rule's three homes.

## 7.0.54

Give the branch noun's `create`, `off`, `busy`, `base-sha` and `sync` verbs
one shared signature, their arguments and one private `_Run` context holding
the lookup's adapters, the checkout root and the environment, so no verb has
its own parameter order. Rename the git adapter's `fetch_default_branch` to
`fetch_branch`, since the base it fetches is often not the default branch,
and build its forced refspec and `fetch_branch_at`'s through one helper. No
`orch.sh branch` verb's arguments, output or exit codes change.

## 7.0.53

Carry the default-branch lookup's gh adapter, git adapter and repo pin as one
`LookupAdapters`, passed whole through `default_branch`, every base reader
(`base_branch_into`, `recorded_base_into`, the flow base fallback,
`status.flow_lines`) and their callers in init, branch, pr, review-pass,
side-checkout and finding triage, so the gh adapter is made only when GitHub
is actually asked; no noun's arguments, output or exit codes change. Move the
repo noun's URL-form and lookup cases and the default-branch noun's
fall-through cases to the `repo_from_url` and `default_branch` tests that
already pinned them, keeping each input they checked.

## 7.0.52

Tidy the flow-state seed and the state noun's tests, with no change to what
`init` seeds: `flow_state_seed` builds each arg row's value from a local
`arg_values` dict of its own arguments in place of a module-level table of
four-parameter lambdas, and the state tests' `a_flow` helper takes
`**fields`, so `state` in that file always names the imported noun module.

## 7.0.51

Trim the review pass's tests, with no change to any behaviour: the `begin`
tests drop their origin/HEAD and `main`-guess base rows, which the base
module's `default_branch` tests already cover, keeping the row where
GitHub's default-branch answer becomes the base; and the `known-items` tests'
fixture holding the known-items and deviations files is renamed from `kp` to
`files_dir`.

## 7.0.50

Tidy the docs linter's names and shapes, with no change to any check: the
one-call wrappers for the audit-tests steps, the report capability and the
CPU and memory limits are gone, their registry checks passing the generic
scanners' arguments; the `name:` line reader `name_line` moves into the
shared-reader module; the run's scratch directory is `Run.scratch`; the
names-a-phrase rule's sites are `Site(file, heading)` values in place of
`"<file>|<heading>"` strings; one `skill_entry_files` lister serves the two
rules that walk each skill's SKILL.md; and the skill listers are named for
their depth: `skill_top_files`, `skill_and_agent_top_files` and
`skill_and_agent_tree_files`.

## 7.0.49

Share costly read-only test setup once per module, with no behaviour change:
the flow-less entries classification tests scan the real scripts tree once,
their report helper taking the found entries in place of a scripts root, and
the docs linter's names tests build and scan the old-names git repository
once, holding the result as a tuple. The 14 docs-linter test module
docstrings drop their stale sentence about the removed bash rules.

## 7.0.48

Internal renames and test cuts in the width checker's area: the width hook's
runner builder is `shellcheck_runner`, the shell scanner's per-line method is
`step`, `orch.common`'s inverse of `byte_lines` is `join_lines`, and the width
module's path alias is `StrOrBytesPath`. Four width and width-hook tests or
cases that re-asserted coverage held elsewhere are cut. No behaviour changes.

## 7.0.47

Tidy the autopilot container's entrypoint and the docker adapter, with no
behaviour change: the in-process orch.sh runner is named `run_orch`, its
stdout taken as a `Stdout` Enum (`THROUGH`, `CAPTURE`, `TO_STDERR`) and its
stderr thrown away by a `quiet` boolean, in place of four bare strings; the
clone step's entry check is named `_has_entries`; the docker adapter's
`engine`, `image_ids` and `image_rm` take no unused `cwd`; and its
one-expression `_lines` and `_trimmed` helpers are inlined.

## 7.0.46

The autopilot tick, the merged-PR backstop and the session log reader name
the shapes they pass around: the done table carries `(issue, Standing)` pairs
and the backstop's tick entry is `close_missed_issues`, taking the issues it
may close and answering the ones it closed; the merged and open PR lines are
parsed once into `MergedPr` and `OpenPr` records; the rate-limit pool lines
are parsed once, by `pools_parse`, into `Pool` records that the limit
handler's reset, the early GitHub pause and the usage line all read; the tick
and run helpers take one `TickRun` in place of the run, the main checkout and
the gh adapter; and `_rejecting_reset` answers a `(rejecting, reset)` pair. A
behaviour-preserving refactor, except that a malformed pool line, which gh
never prints, is now read or dropped by one strict four-field rule.

## 7.0.45

The edit guard and the planning message now judge whether a flow is running by
one rule, `flow_state_running`, over one read of the state file, so a phase of
`done` followed by a NUL is done for both: the guard used to stand down for it
as if a flow were running. `orch.sh state get` still prints the NUL. The hook
tests build planning markers through conftest's `hook_marker` and their
environment through `hook_env`, the guard tests drop the path-resolution cases
the hook core's tests already cover, and the paste guard's `_wait` is renamed
`_window_seconds`.

## 7.0.44

The `ticket exists` verb's docstring states its whole exit contract: exit 0
printing `sub-issues` or `collapsed`, exit 1 for no breakdown, and exit 2,
never 1, for a usage error, a GitHub it cannot read, a repo it cannot pin or a
parent that is not a plain number. The out-of-scope record for the duplicated
"phase runs next" explanation now says the exit codes are stated in full
there. No behaviour changes.

## 7.0.43

The `pr open` and `pr publish` tests run the noun through conftest's shared
`orch_pr` and read a refusal through its `outcome`, their own copy of the
helper gone, and the base-branch release refusal is tested once, by the case
that also proves it comes before the body check.

## 7.0.42

The handoff module picks its Handoff store once: `handoff_store` returns a
file or comment store whose methods doctor, phase advance, review, the
spec-review prompt, redo and `handoff path` call, in place of nine
file-or-comment switches. Its three result sets are enums, and the verbs'
arity check returns their arguments: a behaviour-preserving refactor.

## 7.0.41

The autopilot tests' local gh fakes are named for what they count,
`OpenListingCountingGh` and `ClaimListingCountingGh`, leaving the shared
conftest `CountingGh` the only fake by that name, and the tick fake's docstring
no longer claims rate-limit pool reads it never counts. Two end-to-end watch
cases, the second-watch refusal and the dead-pidfile replacement, are cut from
the suite: the in-process watch cases already check both.

## 7.0.40

Doctor's code sheds a dead `PrRead` field and a one-caller skip-line helper,
moves `default_known` onto `Doctor`, and has the glossary check share
`answer_or_fail`: a behaviour-preserving refactor. Its tests drop the direct
`ci_probe` and Standards-resolution duplicates in `test_review_doctor.py` and a
real-repository tag case, keeping the two behaviours only they pinned at
doctor's report.

## 7.0.39

A recorded issue or PR that is no number now reaches gh as it is, so `redo
review`, `redo spec` (its PR close and `--new-issue`'s issue close), `handoff
post`, the handoff comment retire, every issue-timeline read and the autopilot's
Standing writes on the recorded issue (`autopilot sync-finish`, `sync-fail`,
`ask`, `reenter`, and `phase advance`'s label move) die with gh's reason instead
of a Python traceback. One helper, `recorded_number` (renamed
from `recorded_pr`), converts every recorded number, and doctor reads the flow's
issue and a side checkout's issue through it.

## 7.0.38

The review noun's verbs take one per-call context, `review file` tests a
severity's membership, and doctor reads the review loop's terminal state by
field: a behaviour-preserving refactor, with duplicated `review file` render
coverage cut from the suite.

## 7.0.37

The test suite names its shared test values once, in conftest: the pinned
clock is `PINNED_CLOCK`, which `archive_clock` returns, its ISO 8601 form
`PINNED_STAMP` and its archive form `ARCHIVE_STAMP`; the autopilot-only env is
`AUTOPILOT_ONLY` and the CLAUDECODE-only env `CLAUDE_DETECTED`, so `CLAUDE`
and `AUTOPILOT` each keep one meaning. Every local copy, and test_phase's
`CLAUDE_AUTOPILOT`, is gone. No test changes the value it passes or the
environment it runs in.

## 7.0.36

The test suite's shared helpers follow the coding standards: conftest's
`labels_doc`, `refused_lines` and the fixture gh's `calls()` no longer name a
local or parameter `lines` after the file-level helper, the test helpers that
spelled out conftest's `write` - make a file's parent directories, then write
its text - now call it, and the docs-lint names tests' `tracked` calls
`write_staged`. No behaviour, output or command line changes.

## 7.0.35

The gh adapter's limit handler makes the GitHub limit record itself in
`Limits.run`, then builds the limit line from the reset and failed-write
clauses that record returns through a pure `limit_line`; `Limits.message()`,
a query-named method that wrote the GitHub limit pause and the hit file, is
gone. `review ci`'s unread-PR check, `_CiCall.unread_verdict()`, returns the
`unreachable` lines instead of printing them, and both `review ci` forms print
them and exit 1 themselves. The limit-record tests share one `main` fixture,
`pause_of`, `GITHUB_PAUSE_GOLDEN` and `GITHUB_LIMIT_LINE` from the conftest,
and `review ci` drops two autopilot-limit cases other tests already cover and
pins the waiting form's order: a limit met reading a numbered PR's refs ends
the call as still running, recording nothing. No behaviour, output or command
line changes.

## 7.0.34

`checkout_holding` takes the checkout scan's `Checkout` and reads its branch
from the scan, so `orch.sh status` and `orch.sh side-checkout list` run one git
process fewer per listed checkout. The tests share one `run_git_failing`
helper for a git command expected to fail, and `ticket_t5` and
`conflict_edits` for the conflicting-ticket setup. The checkout tests'
conflicting-rebase and conflicting-merge starters are renamed `start_rebase`
and `start_merge`. Duplicated holding and busy-checkout cases are dropped,
and `checkout_busy`'s mid-pipeline rule is now tested for every phase in the
checkout module. No output or command line changes.

## 7.0.33

The ticket landing and ticket-worktree tests build far fewer real
repositories. Only one `ticket close` case and one `ticket merge` case still
run again under `ORCH_AUTOPILOT=1`. The argument, usage, unknown-op and
no-worktree refusals of `ticket close`, `merge` and `reclaim` and of
`ticket-worktree add`, `list` and `remove` now run on `FakeGit`. The
duplicate teardown-failure and listing-order cases are gone. The tests call
the shared `wt_path` and `mid_rebase` helpers instead of writing their bodies
out, `mid_rebase` now lives in `conftest.py`, and `added` no longer takes a
checkout root it never read.

## 7.0.32

The side-checkout verbs take one `SideCheckoutRun` - the gh and git adapters,
the environment, the command's root, its clock and the directory it runs in -
in place of those six values: `side_checkout_add`, `side_checkout_prune`,
`finished_sweep` and `side_checkout_close_missed` take it, and autopilot's
housekeeping and pickup build one from the watcher's own. `_not_finished` is
inlined, and the side-checkout tests drop five archive tests and two usage
tests other tests already cover, share the in-place archive call and the
bare-origin clone setup, and rename locals that shadowed fixtures. No
behaviour, output or command line changes.

## 7.0.31

The test fakes keep each store field's layout in one place: `orch.gh_fake`
reads and writes an issue's title, body and state and a PR's state and body
through one module-level reader and writer per field, which `FakeGh` and
`FakeStore` both call. `FakeStore` gains a reader for every field the tests
read (`state_of`, `labels_of`, `comments_of`, `pr_body_of` and the rest) and
the `pull`, `no_comment_url`, `quota_empty`, `pr_title` and `pr_label_drops`
seeders, and the tests read and seed the store through them instead of by
hand. The gh and docker fakes now share one store writer,
`orch.common.file_write`, so both write UTF-8 with surrogateescape.
`FakeGh.issue_parent` answers the numerically first parent, and the unused
`DockerStore.unfail` is gone.

## 7.0.30

`orch.sh verification run` computes its tree state with one `git hash-object
--stdin-paths` run for the untracked files, plus one more per file git cannot
hash (a dangling symlink), in place of one git start per untracked file; the
hash stays byte-for-byte what the bash pipeline hashed, newline-named files
included. Inside the git adapter, `worktree_delete` is merged into
`worktree_remove(checkout, path)`, which now answers git's failure and leaves
each caller to keep as much of its stderr as it shows (`TicketFacts` gains the
checkout `root` its teardown passes); `newest_file_commit` answers one SHA or
None; the config-entries type is named once as `ConfigEntries`; `branch_at`
and `current_branch` share one HEAD read; and the lens bench writes a failed
git run's stderr directly. No command's output or exit code changes.

The protocol-bound tests read the environment once, before their runs'
threads start, so another module's test changing `os.environ` on the same
xdist worker can no longer fail a run with a `KeyError`.

## 7.0.29

`orch.sh agent clear` now refuses a repeated `--global` with its usage line,
as `agent set` already did. Inside the agent noun, every copy-sync path - the
sync planner, the apply step, the `sync`, `set` and `clear` verbs and doctor's
copy-drift check - takes one sync context holding the config cache, the
checkout root and the plugin root, resolved to the installed plugin's root
once where `run` and doctor's settings report build it; `set` and `clear`
share one prologue and one sync ending. The docs linter's agent settings rule
reads a name's role through the agent noun's own role-of-name function, its
copy deleted, and the host table's `name` field and a planned copy write's
`model` and `effort` fields, which nothing read, are gone. Closes bundle
members #4089, #4092, #4096 and #4100.

## 7.0.28

`orch.sh review ci` now exits 2, not 1, when its wait store breaks: a wait it
cannot key, a wait folder it cannot make, or a total it cannot store. Exit 1
now means only a `failing` or `unreachable` verdict. `spec-review wait` keeps
exiting 1 on the same deaths. Inside the wait module, `Guard.open` and
`StoredTotal.open` take the `code` their wait-store deaths exit with (default
1), as the shared mkdir-p helper now does; both open waits answer the limit
check as `limited_check` (`Guard.check` is gone); the stored total's writer
returns nothing; and the module's docstrings name only what exists.

## 7.0.27

`spec-review check` no longer crashes after saving `view.md` when `batch.md`
or `tickets.md` holds a byte that is not UTF-8: the view goes to stdout as its
bytes were. `spec-review begin`, `spec-review prompt` and `spec round-dir`
likewise print a checkout path holding such a byte, and every stdout write of
the spec-review and spec nouns now goes through `stdout_write`. Inside the
noun, `--resume`'s arguments come back as a tuple `apply` unpacks by name, the
batch and tickets parsers share one parser base for their file name and
malformed-block stop, the gh adapter is made once per run with `prompt` taking
the factory as `gh_of`, and `round_file_required` lives in the module check
and apply share. A new out-of-scope note records why the recommendation switch
stays per site. Closes bundle members #4021, #4024, #4027, #4029, #4030 and
#4094.

## 7.0.26

The `spec` noun's ops that act on the flow's issue take one `SpecCall` value,
built once in `run`, in place of the flow's issue and phase, the root, the
environment, the gh adapter maker and the git adapter passed one by one;
`round` keeps its own state read. The spec noun's tests share a
`claimed_issue` fixture for issue #21's seeding, name the unreadable-state
test's parameter `state_file`, and the gh fake's test that repeated the
already-gone claim case is dropped. CONTRIBUTING's Layout map now says the
round directory helpers are checked against the golden round directories. No
behaviour changes.

## 7.0.25

The `audit` noun's tests keep each piece of shared setup once: conftest's new
`full_run` fixture is the one copy of the committed `full/` run directory, which
the report tests and the dispatch test take; `test_audit_file` reaches the
committed run through `AUDIT_FIXTURES` in place of its own `FULL_RUN` path; and
the `issue fetch` and `spec fetch` drift-line tests build their audit-filed body
with `audit.audit_body_render`. Test-only: no behaviour changes.

## 7.0.24

The audit module's names and records read as what they hold: `audit file`'s
`--finding-file` path is `finding_file`, the block map of an area file is named
once as `AreaBlocks`, field resolution keeps each field as one record of label,
value and where, and `audit file --run` carries each pick's issue, filed-or-open
state and body as one record. A new audit-report test pins a repeated area
label and a Location taken from a later source. No behaviour changes.

## 7.0.23

Finding triage's `bundle` verb branches on `--into` once and hands off to a
new-bundle and a resume path that share one member-reading helper; a new
bundle's stricter state and category checks now run after every member is
read, so when an earlier member fails one and a later member fails its member
check, the error names the later member. The triage comment's posted text is
built by one helper, the bundle label is a NamedTuple read by `.name`, and
`lines_fate`'s history helpers are methods of one frozen filed-lines value.
The finding-triage tests share one in-process runner in `conftest.py`, and
helper tests a noun test already checks are dropped. Closes bundle members
#3941, #3942, #3943, #3946, #3947, #3948, #3949 and #3950.

## 7.0.22

`orch.sh issue close` given a comment file it cannot read now dies with
`orch: could not read comment file: <path>` (exit 1), closing nothing, in place
of a Python traceback. It and the side checkout's ownership-marker read now
call `orch.common.read_text` rather than copies of its logic. The issue noun's
helpers are renamed to say what they do: `require_issue_number` and
`file_args_issue`. Seven gh failure tests drop their `silent` case, which
re-asserted the "gh gave no reason" rule the gh contract test already covers.

## 7.0.21

The verification tests call `verification_store` by its own name, so `store`
there means only the gh fake's store fixture; `verification_records` names its
local `directory`, and `gone` says why it stays independent of
`verification.group_there`. The duplicated ceiling test is gone: its neighbour,
the run nobody waits on, now asserts its second call's whole stderr. Test-only:
no behaviour changes.

## 7.0.20

`orch.sh` now starts the `orch` package by `exec`ing the entry script
`scripts/orch_py/orch_entry.py` in place of its `-c` bootstrap string. Python
puts the script's own directory first on `sys.path`, never the caller's, so a
`json.py` or `orch.py` in the working directory still shadows nothing, and
every noun's arguments, streams, exit code and pid are as before. The tests now
run that file rather than a hand-written copy of the bootstrap; the
closed-pipe checks for `help`, a long `handoff section` and a long `state get`
move to the cheaper entry-point check, and the unknown-noun test is renamed.

## 7.0.19

The verification noun's record has its own type, `RunRecord`, in place of a
bare path threaded through six `record_*` functions, and the methods that did
work behind question names say what they do: `attach_or_clear`,
`build_and_start` (now run in the body of `run`'s loop) and `wait_for_pids`.
`breakdown`'s draft save passes `make_directory=False` by keyword. No
behaviour of `orch.sh verification run` or `stop` changes.

## 7.0.18

gh's reads - a PR's checks, the token owner, a branch's required checks and
rules, a PR's commits - and `pr read`'s listed body now write a non-string
value as jq's tostring does, through `orch.common`'s `jq_tostring`: an array or
object as compact JSON on one line, non-ASCII kept and DEL escaped as jq
escapes it. gh's own `jq_text` is gone, and `issue fetch --json` writes through
the same helper.
jq's field reader is shared too: `orch.common`'s `jq_field`, raising
`JqUnreadable`, replaces gh's `_jq_field`, the paste guard's `_get` and the
lens bench's `_index`, and the paste guard's `(.x // "") | tostring` reads call
`orch.hooks.core`'s `jq_text_or_empty`. No hook decision or gh failure message
changes.

## 7.0.17

The ASCII whitespace set bash's `[:space:]` names is now defined once, as
`orch.common`'s `SPACE` and its regex character class `SPACE_CLASS`, and every
module reads it from there: the audit, filed finding, review, known items and
issue timeline modules, the hooks' bash walker, bash guard and planning
trigger grammar, the docs linter, the width and version-bump modules, the
autopilot-up, marked comment, docker and lens bench modules. Every both-ends
trim over the set goes through `trim`, and the audit module's own `_trim` and
`_blank` are gone. The autopilot container reads `common.IFS` in place of its
own copy. No behaviour changes.

## 7.0.16

`pr fetch` now writes the PR body through the shared `file_write_atomic`
helper instead of its own temporary-file code. It reads the body first and
then writes it, so an unwritable target now fails after the `gh` read, not
before it. Any failed write of `pr fetch`, and of `issue fetch`'s plain body,
now dies with `orch: could not write <path>`, exit 1, the wording `pr comments`
already uses. "could not create a temp file beside <path>" is gone.

## 7.0.15

Drop the "converted noun", "Python side" and "Python noun" qualifiers from the
`orch` package's docstrings and comments, its tests, its dev requirements and
CONTRIBUTING's Layout section. Every `orch.sh` noun is now Python, so each
passage now says what the module is, with no bash side to set it against: the
gh and git adapters are the one place the orch package runs `gh` and `git`.
Sentences that tell the history of the move are unchanged. No code changes.

## 7.0.14

Rewrite the comments and docstrings across the `orch` package and its tests
that compared the Python to the deleted bash code in the present tense, as if
it still ran beside it ("as bash's cmd_autopilot does", "as the bash glob
orders them", "is the bash noun's, verbatim"). Each now states what the Python
does on its own terms; where the bash origin is the point - a report, log or
golden file a bash-era session wrote - it is put in the past tense. Comparisons
to bash the shell itself are unchanged. No code changes.

## 7.0.13

Three `.out-of-scope` records now speak of the deleted bash test tooling in the past tense: the watch loop's background-child helper record, which also reconsiders only on a further copy in `scripts/orch_py/orch/`, and the state-fixture coercion and gh-stub `--jq` scan records.

## 7.0.12

Drop a stale clause from the spec-review noun's module docstring: its `wait`
paragraph no longer says the stored total's key is bash's, so that a wait begun
under either language goes on under the other. The bash spec-review noun has
been gone since the noun's cutover to Python, so the sentence now ends at the
key.

## 7.0.11

Reword three docstrings in the doctor module (`orch.doctor`) that still
described the bash version it replaced: a check's registry name is now
described as the check function's `__name__`, and `default_known` no longer
calls the held default branch bash's seeded memo.

## 7.0.10

The golden valid implement handoff fixture's Verification line now names the
repo's full verification, `scripts/test/all.sh`, in place of the deleted
`scripts/test/affected.sh`.

## 7.0.9

Retire the out-of-scope records on sharing `state_write`'s value coercion with
the test fixture and on sharing the `--jq` argument scan between the gh test
stubs: the bash test suite they discussed was deleted in #3951. Each now opens
with a **Retired by #3951.** banner naming what replaced it (`hold_flow` and
`state_write_many`; `orch.gh_fake`'s `FakeGh`), and keeps its original text
under `## Former reasoning`.

## 7.0.8

The `.out-of-scope` records on the plain-number guard and on long verbs now
describe the Python code, the phase-order single-table record is narrowed to
the two phase-membership checks (`phase-membership-checks.md`), noting that
the phase table now exists as `PHASE_TABLE`, and the record declining a shared
cleanup helper is dropped, since `file_write_atomic` and `temp_text_file` are
that helper.

## 7.0.7

The fixer, implementer and resolver agents' local flaky rule now reruns the
failing test by the narrowest command the repo's instructions give for running
it, in place of a test "section" a pytest suite no longer has; the fixer's
CI-found rerun uses the same phrase, and a docs-lint check pins it at every
site.

## 7.0.6

The test audit (`/orchestrator:audit-tests`) now measures a repo's suite in tests, not in the deleted bash harness's sections: about 40 tests or fewer, each test is one part; more, each test file is one part. Its name-filter clause serves runners that select tests by name only, with a pytest `-k 'a or b'` example in place of an ERE alternation of section titles, and the timing mode, the test auditor's location field and the how-it-works command table now speak of tests.

## 7.0.5

The Coding Standards' rule 5, "Read a process substitution to EOF", now names the remaining bash it governs, `scripts/orch.sh` and `scripts/test/all.sh`, and prescribes a fix that works on bash 3.2: capture the producer's whole output into a variable, then loop over it with a here-string, skipping the loop when the output is empty. It no longer prescribes `mapfile`, which `orch.sh` may not use.

## 7.0.4

Every `orch.sh` command now resolves the checkout root once: `orch.cli`'s dispatcher hands the root it resolved to the noun it runs, so no noun starts a second `git rev-parse --show-toplevel` of its own. Every noun's arguments, output, exit codes and `orch:` messages are unchanged, and every noun still dies outside a checkout with the same message.

## 7.0.3

`orch.common`'s `capture` and `subshell` now read a caught `SystemExit` as one status, by Python's own exit rule: `capture` gave `sys.exit()` with no argument 1 where `subshell` gave 0, and both now give 0.

## 7.0.2

A malformed open-issues, blocker or blocker-states listing from gh now fails with one message, `gh answered a listing that does not parse: <line>`, naming the line that failed. The open-issues listing used to omit the line, and the two blocker listings said `gh answered a blocker that does not parse: <line>`. The gh adapter's two number-per-line parsers no longer take a callback for their wording, and the gh fake's stale blocker listing fails with the same message as the adapter.

## 7.0.1

The autopilot now reads only real session logs, named `<issue>-<phase>-<YYYYMMDD-HHMMSS>.log`, from its logs directory. A stray `.log` file there, such as `5-spec-notes.log`, is no longer taken for an issue's newest session log, so the tick's stale-claim stop quotes and links only the dead session's real log, or says `no session log`. `autopilot-up`'s busy probe likewise reads a live run's phase only from its session log, so a stray file no longer shows as a phase.

## 7.0.0

The Zen of Python is now a plugin-wide code heuristic. A new doc, `docs/zen-of-python.md`, holds PEP 20 as fourteen language-agnostic entries in the smell baseline's shape, with the same weight: each a labelled judgement call, always overridden by a documented repo standard, and applied to code only. The Standards reviewer checks every hunk against it beside the smell baseline and reports its findings as `zen of python | possible <entry> (judgement call)`, ranked as baseline smells are. The implementer and the fixer read it before writing code, and the code auditor hunts with it inside its three existing kinds. Doctor and the repo-setup guide now say the reviewers apply the smell baseline and the Zen of Python when no standards are declared.

Breaking: a standalone review pass now shows smells by default, as a quick implementation's pass does. The new `--no-smells` flag hides both smell-baseline and Zen findings, and the report's `## Smells` line reads `Included.` or `<N> hidden (--no-smells).`. The old `--smells` flag now stops the pass with a message naming the new default and `--no-smells`.

## 6.16.7

The docs lint's repo-verification check now accepts a `Full verification:` line in `CLAUDE.md`'s Testing section that names its command with no space, a tab or several spaces after the colon, as doctor reads it, instead of reporting the section as having no Full verification command. The Full and Branch verification lines are now judged by one rule - the label, a colon, any whitespace, then the command - so a line with nothing but whitespace after the colon is still flagged.

## 6.16.6

`spec-review wait`, `check` and `apply` now stop naming a round file they cannot read, instead of taking it as empty or missing: `wait` no longer counts an unreadable lens file as 0 findings; batch.md, a lens file and tickets.md stop as `could not read <file>`; an unreadable `--reasons` or `--ticket-reasons` file stops as `<flag> file is unreadable: <file>` instead of dropping the human's reasons; and an unreadable applied.log stops apply before any GitHub write, so a resumed apply never makes a write twice, its "already landed" text saying `unknown` rather than `nothing`.

## 6.16.5

The comments on the state.json readability rule, on the refusal message in the Flow state module, on the archive step in the side-checkout module and on doctor's flow-state checks, now say a state.json is readable only when it holds exactly one JSON object, as the readers apply it, instead of whenever it parses. Behaviour is unchanged.

## 6.16.4

A stop chain attempt whose landed record cannot take a line - its `landed`, `tried`, `plan` or `stop` line - now dies through the chain's own death, "could not write the <key> line to the landed record" with the writes that landed and the claim held, instead of carrying on unrecorded: a lost `tried` line could make a later attempt post a comment again without looking first. A chain with no landed record is unchanged. A redo's handoff comment retire now names the handoff, the issue and the comments already posted when a retired comment's temp file cannot be made or written, as its failed post already did.

## 6.16.3

Test-only: the paste-guard needle-tail test drops its quote-only case, which the quote-and-backslash case already covers.

## 6.16.2

`orch.sh help`'s `review ci` entry now lists the Repo refusal among its exit-2 refusals: "A refusal (usage, knob, state or Repo) exits 2". An unresolvable Repo was always an exit-2 refusal; the help left it out, so it could be read as an exit-1 outcome. `review ci` itself behaves as before.

## 6.16.1

How-it-works's settings table now says the `github-reserve` early pause runs
never more than an hour ahead, as the code, the Steering text and the glossary
already do. The read-side cut of an over-long GitHub pause formats its cut time
once, for both the pause file and the warning, and `github_paused` is tested
directly: a cut pause warns once and prints nothing else.

## 6.16.0

Antigravity CLI now runs the plugin's agents natively. `orch.sh agent sync`
writes a git-excluded copy of every role-mapped plugin agent into
`.agents/agents/orch-*.md`, translating its `tools:` to Antigravity CLI names,
adding `mainAgent: false`, and carrying any non-`inherit` model tier. `orch.sh
agent set|get|clear --host antigravity` stores a model-only agent setting
(`flash_lite`, `flash`, `pro` or `inherit`, refusing `--effort`), `agent show`
and `doctor` report it, and `doctor` warns on Antigravity copy drift. `agent
sync` takes `--host junie|antigravity`; bare, it follows the detected host,
and off a syncing host it syncs Antigravity only once the checkout already
uses it. Every host difference now lives in the `agent` noun's host table, and
Junie's remedies name `orch.sh agent sync --host junie` (ADR-0069).

## 6.15.0

The autopilot container's env file sets the parallel cap with a new
`ORCH_PARALLEL` variable: a set value is written to the global
`orchestrator.parallel` at every start, an unset or empty one clears it so the
default of 3 applies, a local `orchestrator.parallel` in the clone is removed
with the usual shadow-removal warning, and a value that is not a positive
integer stops the container in its environment check. The env example's memory
sizing now counts up to the parallel cap's verification runs per session.

## 6.14.9

The autopilot image now runs `tini` as PID 1, with the watcher as its only
child, so orphaned processes such as finished session wrappers are reaped
instead of piling up as zombies. In the container, `verification stop` and
stale-run handling now see a killed process group as gone, a session wrapper
that died abnormally stops looking alive, and the verification stop and kill
tests pass. The fix applies only once a container is recreated
(`scripts/autopilot-up.py`), and recreating one kills its running sessions, so
do it between flows.

## 6.14.8

The autopilot session wrapper's comment on its closing `verification stop`
call now says any failing stop, whatever its cause, never ends the wrapper,
with a group surviving KILL as one example, in place of naming that as the
stop's only failing exit.

## 6.14.7

In an autopilot session, tick or session wrapper, the line a call fails with
on a GitHub API rate limit now names the capped reset the GitHub limit pause
records, never more than an hour ahead, in place of GitHub's own reset years
away. An interactive call still names GitHub's reset as read.

## 6.14.6

A pytest test whose fixture teardown blocks after a failure no longer hangs
the run: pytest-timeout and pytest's faulthandler plugin both cancel their
timers once a test fails. Every test's setup, call and teardown now runs
under a protocol bound at twice its effective pytest-timeout timeout, which
no failure cancels. When it fires, it dumps every thread's stack to stderr and
ends the run, or under xdist fails the run naming the test. It is off with
`--timeout=0`, `--pdb` or `--trace`, and a run that sets pytest's
`faulthandler_timeout`, which would replace it, is refused. The fixture teardowns that stop a process
they started now share one `stop` helper, which kills through the real
`os.kill` or `os.killpg` and waits at most 5 s. Nothing the plugin runs
changes.

## 6.14.5

The bash test machinery is deleted now that the last bash section is gone
(#3951): the section runner, the job pool, the section-durations file,
`affected.sh`, the harness and its helper checks, the `docs_lint.sh` shim and
shellcheck in verification. `scripts/test/all.sh` is the one verification. It
runs the docs linter and the whole pytest suite and prints one verdict line,
and it fails when pytest's dev dependencies are missing. CI runs one container
job in place of four shards. Two changes reach users. The autopilot image no
longer installs jq, which nothing the plugin runs uses, so a repo whose own
commands need jq adds it through `.env`'s `EXTRA_APT_PACKAGES`. The
`orch-audit-tests` skill's measuring example is now `python3 -m pytest
<file>`. `orch.sh`, the nouns, the hooks and the other skills behave as
before.

## 6.14.4

The docs linter is ported to Python (#4389): `scripts/test/docs_lint.py`,
over the `orch.docs_lint` package, runs every rule in process, and
`docs_lint.sh` becomes a shim that execs it, so CI and the test runners call
it as before. The rules' bash self-tests become pytest cases. The findings
are unchanged, except that two rules are dropped: the hand-kept rule index
check goes with the index, and the `orch-flow` section-name check becomes a
pytest case over `FLOW_SECTIONS`.

## 6.14.3

The lens benchmark is ported to Python (#4385): `scripts/dev/lens-bench.py`,
over `orch.lens_bench`, replaces `lens-bench.sh`, and its bash suite becomes
pytest cases, the `measure` reports pinned by golden files. `run` and
`measure` behave as before; the bench no longer needs `jq`, and its messages
name `lens-bench.py`.

## 6.14.2

The repo's dev width hook and 80-column line-width rule are ported to Python
(#4369): `scripts/dev/hook-edit-width.py` and `scripts/dev/width.py`, over
`orch.width_hook`, `orch.width` and `orch.shell_code`, replace
`hook-edit-width.sh` and `width.sh`, and their bash test section becomes
pytest cases. The findings are unchanged; the hook no longer needs `jq`, and
stays silent when python3 is missing or below 3.9.

## 6.14.1

`scripts/version-bump.sh` is ported to Python as `scripts/version-bump.py`
(#4367), which the version-bump Action and the fragment rule now run; its
bash suite becomes pytest cases. A release bumps as before, except that a write
or delete that fails now stops the run with exit 1 rather than carrying on.

## 6.14.0

The autopilot scripts now run in Python. Bring the autopilot compose projects
up with the new `scripts/autopilot-up.py` (or `python3
scripts/autopilot-up.py`, including from PowerShell with Windows' own Python),
which takes the same `[--fresh] [--force] [name...]` arguments and prints the
same `engine:` line, summary lines, warnings and messages; it needs Python 3.9
or newer and no bash, so the README drops its bash 4.2 requirement and the
macOS `brew install bash` step. `scripts/autopilot-up.sh` is gone. The
autopilot image's entrypoint is now `scripts/orch_py/autopilot_container.py`,
which runs its orch calls in-process instead of about 30 `bash orch.sh`
processes per container start, reads `gh api user` without jq, and still
execs the watcher as the container's main process. Every docker call goes
through the new `orch.docker` adapter. `common.sh` and the bash module
directory `scripts/orch/` are deleted, and `scripts/dev/helpers.sh` with no
arguments is now a usage error.

## 6.13.0

The plugin's hooks now run in Python, from the new `orch.hooks` package,
through one entry script, `scripts/orch_py/hook.py <hook>`, that
`hooks/hooks.json` calls for every hook event. Each hook keeps its events,
matchers, messages and fail-open cases, and below Python 3.9 every hook exits
0 with no output. The bash hook scripts and the bash modules they sourced
(`hook-common.sh`, `host.sh`, `flow-state.sh`, `triage-labels.sh`,
`planning-allowlist.sh`, `paste-guard.sh` and `bash-walk.sh`) are deleted with
their bash tests, so the flow-state readers, the triage-label mapping and the
planning allowlist each have one definition, in Python. jq is no longer
required: doctor drops its jq check, and `doctor --flow` no longer fails
without jq. `orch.sh` drops its bash 4.2 version guard and runs on any bash
from 3.2, and doctor drops its bash check.

## 6.12.14

`orch.sh base`, `state`, `repo` and `default-branch` now run as Python
converted nouns: `base` and `default-branch` from
`scripts/orch_py/orch/base.py`, `state` from `scripts/orch_py/orch/state.py`
and `repo` from `scripts/orch_py/orch/repo.py`. Their usage lines, messages and
exit codes are unchanged, except that `state get <key>` and `state set` on an
unreadable `state.json` now die with the unreadable-state message. That was the
last bash noun, so `orch.sh` shrinks to the entry point that runs the Python
package. Without `python3`, an unknown noun and a run outside a git repository
now get the `python3` refusal, where they died as an unknown command or outside
a repository before. The bash modules the conversions left without a caller,
the module loader and their test sections are deleted. The docs lint's CLI
conventions check now reads the routed nouns from `cli.py`.

## 6.12.13

`orch.sh branch` now runs as a Python converted noun, from
`scripts/orch_py/orch/branch.py`: `create`, `off`, `busy`, `base-sha`, `sync`
and `retire`. Their usage lines, messages and exit codes are unchanged, except
that a `branch create` restart beside a tag of the same name no longer prints
git's "refname is ambiguous" warning on success. `retire` now prints git's own
error ahead of its `orch:` line when git refuses the retirement record, as the
bash did. The bash `branch` module and its test section are deleted, along
with the bash helpers the conversion left with no caller, and the test cases
that only ran Python nouns move to pytest.

## 6.12.12

`orch.sh side-checkout` now runs as a Python converted noun, from
`scripts/orch_py/orch/side_checkout.py`: `add`, `list`, `remove`, `prune` and
`issue`. Their usage lines, messages and exit codes are unchanged. `branch
create`'s discard refusal in an interactive flow's main checkout now tells the
main checkout by its path rather than by a side-checkout marker. The bash
`side-checkout` module and its test section are deleted, along with the
bash-to-Python bridge (`orch_python_call`, the bootstrap's `--call` path and
`cli.call_func`) and the bash helpers the conversion left with no caller, and
the flow-less entries classification check moves to pytest.

## 6.12.11

`orch.sh handoff` now runs as a Python converted noun, from
`scripts/orch_py/orch/handoff.py`: `path`, `post`, `fetch`, `validate` and
`section`. Their usage lines, messages and exit codes are unchanged. The bash
`handoff`, `comments`, `issue-timeline` and `marked-comment` modules and their
test sections are deleted, along with the bash `phase_write`,
`require_flow_phase`, `adapter_issue_comments`, `adapter_pr_comments` and
`trust_filter_comments`, which had no callers left, and the parity tests that
kept the Python and bash copies in step.

## 6.12.10

`orch.sh autopilot` now runs as a Python converted noun, from
`scripts/orch_py/orch/autopilot.py`: `show`, `settings`, `active`, `rounds`, `budget`,
`start`, `candidates`, `questions`, `reply`, `resume`, `ask`, `answer`,
`reenter`, `run`, `watch`, `tick` and the sync verbs (`sync`, `sync-finish`,
`sync-dropped`, `sync-fail`). Their usage lines, messages, labels, comments,
exit codes and on-disk records (claims, run and tick records, the watch
pidfile, session logs, the GitHub limit pause) are unchanged. The Standing
transitions, the liveness and session-log records and the side checkout's add,
finished sweep and lookups move to Python with it; `orch.sh side-checkout`
stays bash. The bash `autopilot`, `standing`, `liveness`, `session-log` and
`filed-finding` modules, their test sections, and the
`agent validate_autopilot` and `pr close_missed_tick` Python bridges are
removed; the helpers the remaining bash still calls move into the common,
handoff and gh modules.

## 6.12.9

`orch.sh doctor` and its alias `orch.sh health` now run as a Python converted
noun, from `scripts/orch_py/orch/doctor.py`. `--env` and `--flow`, the usage
line, every check's `ok` / `warn` / `FAIL` line and remedy, their order and
groups, the skip report, the tally and the exit code are unchanged, in plain and
autopilot sessions, and a closed stdout pipe ends it silently. Without python3,
or with one older than 3.9, doctor now dies naming the install
(`brew install python3, or your platform's package manager`) rather than
pointing at itself; every other converted noun still points at `orch.sh doctor`.
The python3 check is now an ok-only line, and the bash check reports the bash
that ran `orch.sh`. Doctor's five Python bridges (`agent check_settings`,
`ticket-worktree worktrees_left`, `review doctor_terminal`, `doctor_ci` and
`doctor_standards`) become in-process calls and are removed, as is the glossary
check's child `orch.sh glossary terms`. The bash `doctor` module, its test
sections and the bash helpers only doctor called are removed, and the Python
gh, git, handoff, standing, liveness, side-checkout, repo and triage labels
modules gain the reads doctor reaches.

## 6.12.8

`orch.sh review` now runs as a Python converted noun, from
`scripts/orch_py/orch/review.py`. All twelve verbs move. Their arguments, usage
lines, output, exit codes (`review ci`'s 0 / 1 / 2 / 75 split, `review rerun`'s
die2 paths and `review ci-log`'s exit 1 included), `orch:` messages and order of
side effects are unchanged, in plain and autopilot sessions, and a closed stdout
pipe ends it silently. Without python3 it now dies pointing at `orch.sh doctor`,
as every converted noun does. Doctor's terminal-state, CI and Standards checks
each make one Python call and so need python3, as its agent and ticket worktree
checks already do; its budget read keeps a bash copy of the default of 5. Fix:
a Python noun that meets a GitHub rate limit in an autopilot session now records
the GitHub limit pause the watcher picks up, as bash's `gh_limit_handle` does.
The bash `review`
module, its test sections, the Known items and Wait modules and most of the
Filed finding module are removed, and the Python gh and git adapters gain the
reads and writes the noun reaches.

## 6.12.7

`orch.sh pr` now runs as a Python converted noun, from
`scripts/orch_py/orch/pr.py`. Its arguments, usage lines, output, exit codes
(`pr comment`, `pr comments`, `pr draft` and `pr ready`'s 0 / 1 / 2 split
included), `orch:` messages and order of side effects are unchanged, in plain
and autopilot sessions, and a closed stdout pipe ends it silently. Without
python3 it now dies pointing at `orch.sh doctor`, as every converted noun does.
`pr open` and `pr publish` refuse a spec with open tickets by calling the
Python ticket noun directly, and `pr ready`'s CI gate runs from a Python copy
in `orch/review.py`. The merged-PR close backstop moves into Python behind one
bridge per caller: the autopilot tick starts at most one Python process, none
on an empty done table, and `side-checkout prune` one per checkout closed; the
open-PR prefix pick autopilot's sync detection uses stays in bash, as
`autopilot_lines_by_prefix`. The bash `pr` module, its test sections and the
bash helpers only it called are removed, and the Python gh adapter gains the
PR and issue operations the noun reaches.

## 6.12.6

`orch.sh ticket` and `orch.sh ticket-worktree` now run as Python converted
nouns, from `scripts/orch_py/orch/ticket.py` and
`scripts/orch_py/orch/ticket_worktree.py`. Their arguments, output, exit codes
(`ticket merge`'s and `ticket reclaim`'s exit 3 on a rebase conflict and
`ticket exists`'s exit 2 included), `orch:` messages and order of side effects
are unchanged, in plain and autopilot sessions, and a closed stdout pipe ends
them silently. Without python3 both now die pointing at `orch.sh doctor`, as
every converted noun does. `pr open` and `pr publish` refuse a spec with open
tickets, and `doctor` lists leftover ticket worktrees, through the
`orch_python_call` bridge; the two helpers the side-checkout prune walk still
needs, `refuse_ticket_worktrees` and `ticket_worktrees_under`, move into
`checkout.sh`. The bash `ticket` and `ticket-worktree` modules and their test
sections are removed, and the Python git adapter gains the rebase,
fast-forward, worktree and reset verbs the two nouns reach.

## 6.12.5

`orch.sh redo review` and `redo spec [--new-issue]` now run as a Python
converted noun, from `scripts/orch_py/orch/redo.py`. Their arguments, output,
exit codes, comment texts and `orch:` messages are unchanged, in plain and
autopilot sessions, and a closed stdout pipe ends them silently. Without
python3 both now die pointing at `orch.sh doctor`, as every converted noun
does. The steps a redo takes - branch retire, ticket reset and retire, review
retire, handoff retire and the one closing state write - run through Python
copies; the bash `branch retire`, `ticket reset` and `review retire` verbs are
unchanged. The Python copy of the review loop's terminal-state read is pinned
to the bash one by golden review records both are tested against. The bash
`redo` module and its tests are removed, with `handoff_retire` and
`handoffs_written_from`, which had no other caller; `redo_midway` moves into
`review.sh`.

## 6.12.4

`orch.sh phase advance` and `phase boundary` now run as a Python converted
noun, from `scripts/orch_py/orch/phase.py`. Their arguments, output, exit
codes and `orch:` messages are unchanged, in plain and autopilot sessions,
and a closed stdout pipe still ends them silently. Without python3 both now
die pointing at `orch.sh doctor`, as every converted noun does. `review ready`
finishes the flow through the Python `phase_finish`, over the
`orch_python_call` bridge. The Python copy of handoff validation is pinned to
the bash one by golden handoff fixtures both are tested against. The bash
`phase` module and its tests are removed, with `standing_finish`,
`standing_move_label` and `phase_write_try`, which had no other caller.

## 6.12.3

`orch.sh init`, `slug`, `status`, `archive` and `help` (with `-h`, `--help`
and a bare `orch.sh`) now run as Python converted nouns, from
`scripts/orch_py/orch/`. Their arguments, output, exit codes and `orch:`
messages are unchanged, and the `state.json` that `init` writes is byte for
byte what bash `init` wrote. Without python3 all five now die pointing at
`orch.sh doctor`, as every converted noun does. New Python concept modules
carry the planning allowlist (pinned to the bash module by a parity test), the
checkout scan and busy refusal, the branch keys and the side-checkout archive.
The bash `init` and `global` modules and their bash tests are removed, along
with the helpers that had no other caller; `orch.sh`'s own entry-point checks
moved to the loader's tests. A converted noun now also runs from a plugin path
containing a colon: the Python bootstrap puts the package on `sys.path` rather
than `PYTHONPATH`. Closes #4012 and #4073, whose `init` git-exclude section no
longer exists.

## 6.12.2

Fixed four gaps left by moving `orch.sh agent` to Python:

- If a plugin agent file can't be read, `orch.sh agent sync` and the trailing sync of `agent set|clear --host junie` now stop with `orch: agent sync: cannot read <path>` before changing anything. They used to write an empty Junie agent copy and exit 0. Doctor's copy-drift warning names the file and suggests making it readable or reinstalling the plugin.
- A NUL byte in Junie's log no longer replaces doctor's whole agent settings report with one `FAIL`.
- Invalid UTF-8 inside a value in Junie's session index no longer makes doctor say the index does not parse.
- When `python3` is missing or older than 3.9, autopilot's model/effort check now says `orch.sh autopilot needs python3`, not `orch.sh agent`. `orch_python_call` takes `--as <command>` for this.

New tests cover the `agent set`/`clear` flag edge cases, and the docs linter's agent-name self-test no longer passes when it reads no name shapes.

## 6.12.1

`orch.sh agent` now runs as Python (`scripts/orch_py/orch/agent.py`), moving the agent noun and its tests out of bash. Its CLI verbs (`set`, `show`, `clear`, `get`, `sync`, `roles`), arguments, output, exit codes and `orch:` messages stay the same, with three small differences: doctor reads Junie session index JSON in Python without needing `jq`, marker checks on unreadable paths stay quiet without `sed:` stderr, and doctor's agent-settings check reports a `FAIL` when `python3` 3.9+ is absent. Doctor, autopilot and `docs_lint.sh` now call named Python bridge functions through `orch_python_call` / `orch.agent`, and `scripts/orch/agent.sh` and `scripts/test/orch/agent.sh` are removed.

## 6.12.0

Antigravity CLI native plugin manifest, host detection, capability table, and doctor support (#4055): added `.antigravity-plugin/plugin.json` bumped in lockstep with `.claude-plugin/plugin.json` by `version-bump.sh` and checked by `docs_lint.sh`; added `antigravity` host detection (`ANTIGRAVITY_AGENT` / `ANTIGRAVITY_CONVERSATION_ID`), `next_phase_cmd` wording, and autopilot host gating across Bash and Python; taught `orch.sh doctor` to report Antigravity CLI capabilities, handle unset `CLAUDE_PLUGIN_ROOT`, scan `~/.gemini/config/skills`, and print the `agy plugin install` remedy; reordered cross-host `ORCH=` resolution to check the skill's relative path before the Junie `ls` lookup, added the Antigravity hint to skills-only stop text, removed hardcoded host ask-tool names from `skills/`, added the `Antigravity CLI` column to `docs/host-capabilities.md`, and added `docs/antigravity/README.md`.

## 6.11.9

`orch.sh glossary`, `orch.sh parallel` and `orch.sh route` now run as Python, the last leaf nouns moved out of bash. Their verbs, `glossary terms|show|match`, `parallel show` and `route show`, keep their arguments, output, exit codes and messages. There are two differences. A padded `orchestrator.parallel` or `orchestrator.route` value, such as `" 5"` or `"flow "`, is now accepted and printed trimmed, where bash rejected it. And `glossary show` no longer needs a temp file, so it no longer fails when `TMPDIR` is unusable. Doctor's glossary check and docs_lint's `glossary_entry` now read through the one Python parser. The bash glossary, parallel and route modules and their tests are gone.

## 6.11.8

Split `orch-flow`, `orch-review`, and `orch-spec-review` into sibling reference files so every `SKILL.md` body sits under Antigravity CLI's 24,000-byte load cap, with no behaviour change on Claude Code or Junie CLI. `orch-flow` moves its spec and implement phases into `phase-spec.md` and `phase-implement.md`; `orch-review` moves autopilot-only rules, CI/termination/closer, and triage/severity/authority/clean-record rules into `autopilot.md`, `termination.md`, and `triage.md`; `orch-spec-review` moves its standalone entry, batch-file grammar, and view/answers/applying/changelog rules into `standalone.md`, `batch-file.md`, and `applying.md`. `docs_lint.sh` now enforces the 24,000-byte `SKILL.md` body cap (`scan_skill_body_size`), checks plugin-root resolution and agent settings across sibling reference files, and tracks moved sections in their new sibling files.

## 6.11.7

`orch.sh breakdown` now runs as Python, the eighth noun moved out of bash. Its verbs, `publish <parent> <draft-file>` and `state <parent>`, keep their arguments, output, exit codes and messages. The draft is parsed in memory, with the same malformed-draft messages and line numbers as before, and the save point under `.orchestrator/breakdown/<parent>/` keeps its layout, so a publish that died under the bash version resumes under the Python one. The `@@`-escape hint now lives once, in the Python common module, which closes #4028. The bash breakdown module and its tests are gone.

## 6.11.6

`orch.sh spec` now runs as Python, the seventh noun moved out of bash. Its verbs, `fetch`, `update`, `comment`, `comments`, `pause` (with `--round <k>/<n>`), `round` and `round-dir`, keep their arguments, usage lines, output, exit codes and messages, and the order of their checks. In an autopilot flow, `pause --round` still releases the claim after writing the round marker, and a failed release still names the writes that landed. The Python spec module's copies of the round helpers are now the only ones. `redo spec` stays in bash and holds the two marker names itself. The bash spec module and its tests are gone.

## 6.11.5

`orch.sh spec-review` now runs as Python, the sixth noun moved out of bash. Its five verbs, `begin`, `check`, `apply`, `wait` and `prompt`, keep their arguments, output, exit codes and messages, and the paste-guard hooks still arm on `check`'s pass line and `view.md`. Golden files pin the round directory's state, the saved `apply` answer and a re-callable wait's stored total, so a round or a wait begun under the bash noun resumes under the Python one. The one exception is a saved answer holding control characters, which is refused so that round is rerun. The ticket commands `apply` reaches (`ticket exists`, `block`, `unblock` and `retire`) now have Python copies, and so do the GitHub operations they use. The bash spec-review module, its tests and the bash helpers only it called are gone.

## 6.11.4

`orch.sh review-pass` now runs as Python, the fifth noun moved out of bash. `review-pass begin` and `review-pass known-items` keep their arguments, output, exit codes and messages, and `known-items` writes the same file byte for byte, pinned by a golden pair. A new read-only Python reader of the flow state (`.orchestrator/state.json`) follows the bash reader's rules for every key, pinned to it by golden `state.json` files, ready for the nouns converted next. The helpers the noun needs now live in the Python modules of the concepts they serve, and the bash review-pass module, its tests and the bash helpers only it called are gone.

## 6.11.3

`orch.sh audit` now runs as Python, the fourth noun moved out of bash. `audit begin`, `audit report`, `audit file` and `audit file --run` keep their arguments, output, exit codes and messages, and `audit report` writes the same page byte for byte, pinned by two golden pages. The filing checks, `dir_stamp`, the git-exclude writer and the open-titles read it shares now live in the Python modules of the concepts they serve, the bash audit module and its tests are gone, and CONTRIBUTING's layout paragraph now describes bash and converted nouns as they are (#3927).

## 6.11.2

`orch.sh verification` now runs as Python, the third noun moved out of bash, and a verification runner can no longer outlive its run. The runner waits on its command instead of polling its record, so removing the record no longer leaves it spinning to the hour-long ceiling. It also watches its own checkout and stops its command once the checkout is gone or its identity token changes. `ORCH_VERIFICATION_WATCH` sets how often it looks (default 2 s). `run` and `stop` keep their arguments, output and exit codes. `affected.sh` now shellchecks one file per process from the job pool, as `all.sh` does, so a ticket touching many bash files can no longer exhaust the host's memory. ADR-0067 points at #3951 for what goes with the last bash section.

## 6.11.1

`orch.sh finding-triage` now runs as Python, the second noun moved out of bash: `scan`, `apply` and `bundle` keep their arguments, output and exit codes, and the bash `finding-triage` and Lines fate modules are gone. The Python package's `git` and `gh` adapters gain the operations it needs, each with an in-process fake, and Lines fate is tested against real repositories (ADR-0067).

## 6.11.0

`orch.sh issue` now runs as Python, the first noun moved out of bash: `orch.sh` hands a converted noun to `python3 -m orch`, and every `issue` verb keeps its arguments, output and exit codes. The plugin now needs `python3` 3.9 or newer, which the README's Requirements list and `orch.sh doctor` checks; without it, a converted verb stops before doing anything and says so. The new `orch` package under `scripts/orch_py/` brings `gh` and `git` adapters with in-process fakes and a pytest suite that `all.sh`, `affected.sh`, the autopilot image and CI run (ADR-0067).

## 6.10.5

Pickup's contained-step wrapper and side-checkout step now capture their GitHub-reaching commands through the gh module's `gh_capture_err` and `gh_capture`, as CONTRIBUTING's rule requires. No behaviour changes.

## 6.10.4

Each local in the review and doctor modules' budget and terminal-state helpers now holds one meaning, and the effective review budget is called `budget` throughout. No command output changes.

## 6.10.3

Tidy doctor's verification-line report: rename its installed-check helper, correct two comments, and quote the `--flow` working-tree check's captured error through `err_line`, so an error with no `orch: ` line is now quoted instead of leaving an empty FAIL line.

## 6.10.2

The test job pool's suite start is cheaper and shared: the harness no longer waits on a holder whose result nothing reads, and orch_test.sh's parallel section start calls `test_jobs_suite_start` instead of repeating its steps.

## 6.10.1

The helper body copies test section now resets its copied tree straight from the real tree with no snapshot, asserts exit status 1 on every failure case, and checks the setup.sh case's whole output.

## 6.10.0

The autopilot watcher cleans up after itself: at most once an hour a tick runs a housekeeping step that deletes session logs last modified more than 14 days ago and runs the same finished sweep `/orchestrator:finish` runs, removing finished side checkouts. A failure in either half warns and never stops the tick, and a GitHub rate limit the sweep hits ends the tick before pickup.

## 6.9.20

Corrected a comment in `lines_fate` so it names the reversed range the guard normalises, not every range.

## 6.9.19

Tidy a comment in the Bash walker: the compound-word handler no longer states the function-body `{` rule twice.

## 6.9.18

Rename the gh adapter module's shared state-record pair to `ISSUE_STATE_ROWS_JSON`/`ISSUE_STATE_ROWS_JQ` and reword its comment to name the adapters that share it. No behaviour change.

## 6.9.17

The Liveness start-time reader no longer starts `ps` for a gone pid on a /proc host, and no longer starts `sed` to tidy the `ps` result.

Move the `orch.sh status` default-budget test from the state section to the global section file's `status` section, so no status case stays in the state section. Test placement only; no behaviour change.

The glossary's Stop report, Driver loop and Driver entries and orch-flow's implement phase now agree with the driver loop doc: a stop report is not saved and its ticket is neither merged nor closed, the loop stops refilling, processes the tickets still in flight, then stops, naming every missing command.

## 6.9.16

Test-only: the affected-plan tests write the harness file's non-gate sections once, in `TR_HARNESS`.

## 6.9.15

autopilot-up.sh removes the image a project's successful rebuild replaced, never forced, warning when Docker refuses. It never prunes the shared build cache; the container docs name `docker builder prune` and `docker image prune` as the manual reclaims.

## 6.9.14

Test-only: the gh fake reads its optional store files without starting a command, `log_count` is the one line counter, and `fake_snapshot` leaves out every read-side file.

## 6.9.13

The shard-setting harness section proves the same deal with three fewer runner starts: its partition loop runs 3 groups instead of 4, and its stale-line median case is dropped, being covered by the default planted file, and its hooks_test.sh and shellcheck median cases fold into one.

## 6.9.12

The Flow state module's many-key reader starts only jq: it reads jq's output straight from a process substitution and checks a closing sentinel instead of routing it through a temp file, so per-item reads no longer start `mktemp` and `rm`. `orch.sh status` reads the Flow state once and refuses an unreadable state file with the same message as every other command. The callerless `require_pr`, `require_branch` and `flow_active` helpers and `require_state`'s unused parameter are gone, and stale comments, test variable names and a misplaced test section are corrected.

## 6.9.11

Test-only: the harness suite builds its three affected.sh --plan fixtures with one shared throwaway-repo helper set.

## 6.9.10

Move the bash version guard test helper into the global test file preamble, rename the guard's judged version to ORCH_BASH_JUDGED on its own line, and drop the stale bash 3.2 reason from the phase-order record. No behaviour changes.

## 6.9.9

The Marked comment prelude's `marked_comment_list` now holds the one non-array guard, so `marked_comment_entries` and `marked_comment_of` refuse an object as `marked_comment_texts` and `marked_comment_drop` already did, and the two copied guards are gone. `comments_trusted` and `comments_rendered` die as a misuse, with status 1 even under `--exit 2`, on a kind other than `issue` or `pr`, where they reported unparseable comments before. `bundle_members_close` reads and renders a member's comments in one condition with one message. `handoff_comment_post` loses its mode argument: `autopilot start` posts its plan through its own `handoff_comment_post_url`, and both posts build the marked body through `handoff_comment_body`. Nothing `handoff post`, the minimal plan post or `autopilot start` prints or exits with changes. The tests drop a large PR comment case the Issue section already covers and give the review-pass issue-comments read failure its own case.

## 6.9.8

A recorded GitHub rate-limit reset is never held more than an hour ahead: every GitHub pause writer caps its reset at one hour from now, and a pause file already on disk that is further out is cut to an hour (with a warning) when a tick reads it. The usage limit pause is not capped.

## 6.9.7

The side-checkout tests build every test side checkout through one builder and run the list cost check in the for-issue check's repo, the default-branch ask counter is one shared test helper, and archive_flow's entry-name local is called entry_name rather than base.

## 6.9.6

The docs lint and the helper index lose duplicated scan code and extra fixture runs. `scan_build_args` and `scan_clone_dir` share one `compose_block` reader. The early-exit-pipe scan, `noun_verbs` (now `noun_verbs <root> <noun>...`, called once by `scan_cli_nouns`) and the helper index each start one awk over all their files or nouns instead of one per item, resetting their state at each file's first line. `recall_sites` is derived from `long_sites`. `scan_branch_verification` is folded into `scan_repo_verification`, which now also flags a bare `Branch verification:` line, or one outside `## Testing`. The width scan's file-kind boundaries move into its first fixture root, which drops a second scan, `f-after-markdown.sh` is renamed `f-after-empty.sh`, and the duplicated branch_sites fixtures are gone.

## 6.9.5

Clean up the ticket verification script: one name per loop variable, each file list written once, `suites_load` split from a new `support_load`, and an unreachable row guard removed. What it selects is unchanged.

## 6.9.4

Simplify the agent copy marker check and its tests: `agent_copy_marked` has one failure branch, and the Junie session report test uses the shared counting fixture.

## 6.9.3

Tidy the branch module and its tests: drop the branch_name_flow middle man and duplicated branch retire test setup and coverage.

## 6.9.2

Reword six skill, agent brief and help passages that had drifted from the rules or code beside them: the review-pass smell-baseline list, the Standards reviewer report format, the to-spec no-label reason, the review-iterations route analogy, the spec-review wait paragraph and its help entry.

## 6.9.1

Test-only refactor of the gh test file and the shared fixture gh: one logging prologue, one secondary-limit wording, and clearer names.

## 6.9.0

A resolver now finishes the merge or rebase it was given - commits the merge, or continues the rebase until none is in progress - before it runs the repo's ticket verification, and commits any fix on top as its own commit; its four-line report and its never-abort rule are unchanged, and `orch.sh branch sync --finish` accepts such fix commits above the base merge. The affected-tests runner, with a merge in progress, counts the commits the merge brings in as part of its base, so a run mid-merge selects only the branch's own change and the resolution. When an autopilot session ends, whatever its outcome, the autopilot wrapper stops every verification run still live for its side checkout through the new `orch.sh verification stop <checkout>`, and orphan clearing stops a live run whose checkout or ticket worktree is gone before dropping its record; a human's session's runs still outlive it. The autopilot container takes an optional memory limit, `ORCH_MEMORY`, that also turns swap off for the container, documented with a sizing rule in the env example and guarded by the docs lint; unset means no limit, as before.

## 6.8.35

The docs lint's ledger freshness rule now reports a failure to fingerprint the test text as its own, one line naming the durations file, and judges no ledger line against partial fingerprints; `ledger_fingerprints_all` returns 2 for that failure and keeps 1 for a failed `all.sh` suite list, which is still reported with its message. `docs_lint.sh`'s narrowed mode is renamed from `--fragment-only` to `--base-rules`, since it runs suite budget rules 2 and 3 as well as the changelog fragment rule, and the fragment workflow's step is renamed `Check the changelog fragment and the suite budget`. The comments and CONTRIBUTING's suite budget paragraphs now say what the code does, including that `DOCS_LINT_RECORDING` is the one variable that narrows the full run. The section durations tests run fewer `--stale` runs, spin CPU only in the cases that read it, and, with the docs lint's recording cases, assert through `assert_ne` and `assert_contains` so a failure shows its values.

## 6.8.34

`spec-review apply`'s autopilot hold run builds the held blocks in apply's own shell and passes them to `spec_round_hold <dir> <blocks>` as an argument, so a failing `awk` or a `grep` read error on batch.md dies with `could not read <dir>/batch.md - nothing written to GitHub` instead of leaving fundamental.md incomplete. Apply reads the `--host-fallbacks` file and a resumed apply's changelog.md through `file_read`, so an unreadable one dies with its own `orch:` message instead of a stray `cat:` error; the saved apply-answer moves to `file_read` as reuse only, its message unchanged. The batch.md content wrapper is renamed `spec_review_batch_content`, the offline ticket check tests for a text item in one switch, `apply_prints_one` is built on `sra_refused`, the state-precedence cases load orch.sh once, and the spec tests' "today's" labels name their message.

## 6.8.33

The ticket-linking code normalizes a blocker set in one helper, `blockers_set`, and rewrites a ticket's `## Blocked by` section through one helper, `ticket_blocked_by_rewrite`. `ticket_sub_issues` no longer carries a die2 branch nothing reaches, `ticket_link` no longer sorts a list its caller already sorted, and the orch-to-tickets skill now says what a failed publish names and what a rerun rewrites. The breakdown publish and ticket publish tests fold their resume and refusal cases into existing fixtures and drop the cases another section already covers. Nothing `ticket publish`, `breakdown publish`, `ticket block`/`unblock` or `ticket exists` prints, writes or exits with changes.

## 6.8.32

Tidy the docs linter's audit scans: the subagent-pool scan gets its own section, each step section is read once per skill, and the "stands alone" and removed-flags pins are dropped.

## 6.8.31

The ticket worktree code carries a ticket's facts in one caller-declared associative array that `ticket_facts` fills, guarded against an undeclared or indexed array, in place of a family of prefixed variables. `ticket merge` names its branch `wt_branch` and add and the teardown `own_branch`, `require_worktree` checks membership through `word_listed`, and the ticket tests share the switched-worktree arrangement and iterate the reclaim gone-directory cases over two plain loop variables.

## 6.8.30

The Standing module removes a chain comment's temp body file in one way per path and drops the standing_comment_call wrapper. A refused re-entry marker now stops the re-entry before any write even in an `||` context, and a chain comment that cannot make its temp body file dies naming the writes that landed and that the claim stays held.

## 6.8.29

The dev width hook's Post bail-outs share one `drop_snapshot_and_exit` helper. `fails_bin` moves into its own failing-command fixture, `scripts/test/fails.sh`, and the bash width hook tests now use it and loops in place of hand-written stand-ins. No behaviour changes.

Correct the Bash stdin guard's docs: the reader check comment qualifies its options-only case, the walker's `function` flag is renamed `fn_keyword` with its values documented, and the host capabilities row names the multi-line command substitution false negative.

## 6.8.28

The paste guard now allows when its size read or paste match fails, escapes its needle and apply literals the same under bash 3.2 and 5.2, and names its scan locals for what they hold.

## 6.8.27

The Liveness module reads an issue's run and tick records without starting `cat`, and the run-record liveness helper is renamed `liveness_file_alive`. No behaviour changes.

## 6.8.26

The Lines fate and finding-triage scan test sections drop duplicated checks and share one numbered-lines helper, `seq_lines`, in the shared test setup.

## 6.8.25

Make `orch.sh verification run` cheaper and more uniform: a poll or grace-wait turn starts no `awk` while the call's block is far from spent, one block turn (`wait_block_nap`) and one grace-wait helper serve every verification wait, every usage or infrastructure death exits 1 with an `orch:` line, and the record's marks and state are written through `file_write_atomic`, so a mark never brings back a removed record.

## 6.8.24

The Lines fate module takes a reversed range as its start line alone for every reader, so a finding filed with a reversed range gets its start line's fate, and its misleading names are corrected.

## 6.8.23

`orch.sh review ci` now exits 2 on a usage, knob or state refusal, so exit 1 means a `failing` or `unreachable` verdict, or one of the Wait module's storage deaths (could not key, create or store the wait), which stay at 1. Its `ci` arm hands over to a one-pass form and a waiting form that share their helpers instead of testing a `--no-wait` flag. The Wait module owns the provisional guard (`wait_guard`/`wait_guard_check`), the limit mark's own `WAIT_MARK` and the `ORCH_WAIT_BLOCK` check (`wait_block_check`). The no-wait marker is renamed `NO_WAIT_CALL`. The help and the review skill now say the `--no-wait` look writes no state, wait file or guard.

## 6.8.22

Hold the re-callable wait's state in the wait module: `wait_open` takes only the key text, `wait_still_running` is now `wait_store_and_exit`, and `review ci` and `spec-review wait` keep none of the wait's state. No behaviour change.

## 6.8.21

The `review ci` tests are cheaper and clearer: the ORCH_WAIT_BLOCK refusal tests check one bad value, the `--no-wait` and `review ci <pr>` sections make fewer waiting calls, and a comment and two helper names say what they mean.

## 6.8.20

The doctor test section drops runs and fixtures that re-proved what other tests already cover, so the suite costs less with the same coverage. A new counting-fixture helper, `counting_argv_bin`, replaces two hand-written git wrappers that counted origin reads. Two traced `doctor --env` runs now assert their exit status, and a stale comment on the review-phase trace is corrected.

Review and redo modules: each variable now holds one meaning - the stored budget is `budget_raw`, the effective one `budget`, and the Standards resolution no longer reuses `first` or `span`. No behaviour change.

## 6.8.19

The durations recorder's --stale report and the docs lint's over-budget message share one tenths formatter, and the helper index describes measure_suite, durations_total and suites_read by their own lines.

## 6.8.18

The test job pool's suite start keeps each rule in one place: test_jobs.sh gains test_jobs_start_order, test_jobs_held_marker and TEST_JOBS_HOLDER_PID, test_jobs_suite_start drops its outfile argument, and its header and comments describe what the code does.

## 6.8.17

Clarify the triage-label reader's column-reset comment and write each doctor fixture row once.

## 6.8.16

When an autopilot process gives up on a GitHub rate limit and cannot record the pause or hit file, the failure now joins the one rate-limit line, so every reporting site (review ci in both forms, doctor, stop comments) keeps it. The Wait module now owns the limit wait decision and its mark.

## 6.8.15

The CHANGELOG's 5.2.72, 5.3.3 and 6.0.1 entries now name the caller-visible changes they hid: the option after a lone `-` script (`python3 - --help`) the Bash hook newly denies, the two new failures of `issue fetch --json`, and `ticket-worktree remove <n>` dying where git's record of the checkouts cannot be read. No behaviour changes.

## 6.8.14

The glossary's Driver loop and Driver entries now say a stop report is not saved and its ticket neither merged nor closed, and a new Stop report entry defines the term.

## 6.8.13

Internal refactor: the base module's out-variable note helper is replaced by a no-argument printer, `base_note`, so `base show` and `base clear` no longer declare a variable they drop. What `orch.sh base` prints is unchanged.

## 6.8.12

Correct stale doc comments about the gh capture pair, the gh guard's memo and `gh_lines_read`'s prior art, and the matching CONTRIBUTING.md sentence. No behaviour changes.

## 6.8.11

Reword the Layout map, the Testing section and three script headers that had drifted from the code they describe: the Lines fate entry, the job helpers and test-tree reader rows and headers, and the job pool sentence. Docs and comments only.

## 6.8.10

The autopilot module drops a wrapper that only printed a constant and a verdict argument that repeated the argument count, and renames two locals to say what they hold.

## 6.8.9

The audit tests drop duplicated report-reference cases and share one save-and-restore of a run's files.

## 6.8.8

Write the issue-row readers' shared record, label-block walk and pair assignment once, and correct two comments and some names. No behaviour changes.

## 6.8.7

Doctor's sub-issues warning now names the sub-issue listing read as the step breakdown publish fails at. Each verification label's command line comes last in that label's report, the verification labels and the command choice are spelled out once inside doctor, and the remedy rule and the repo-setup doc describe what doctor prints.

## 6.8.6

The autopilot test section and four other test section files lose repeated shapes: one shared assertion checks every no-Repo refusal, three claims-read cases fold into ticks the suite already runs, and stale comments, labels, dead assignments and duplicate assertions go, with no change to orch.sh behaviour.

## 6.8.5

The audit module is cleaned up without changing what it prints: a resolved finding's record is split by one helper, the steering fields, the refusal remedy and the page markup are each held once, the open-issue listing and the needs-triage label step use shared helpers (the latter now in the Filed finding module, also called by `review file`), the drift line calls the Filed finding module's location check, and the module's variables are named for what they hold. The `audit file --run` help now says an already-open issue with an existing Related paragraph still gets one, its numbers kept.

## 6.8.4

Add a harness check that fails when an orch test file writes out a shared, sourceable or preamble test helper's whole body instead of calling it, naming the helper to call; a deliberate repeat is exempted by a `# copy-of <helper>: <reason>` comment. The implementer's and fixer's briefs now tell the agent to run the repo's helper-index command before writing the first test and to call a listed helper rather than copying its body.

## 6.8.3

The trust module test section reads issue 8 once for its lower-case and empty association check, one orch.sh run fewer per suite run.

## 6.8.2

Name `scripts/orch.sh` and `scripts/test/orch/harness.sh` by their repo-relative paths in CLAUDE.md and CONTRIBUTING.md.

## 6.8.1

Restore the role-name list (IMPLEMENTER, LENS, REVIEWER, FIXER, CLOSER, RESOLVER, AUDITOR) to the autopilot container entrypoint's header comment, which a rewrite of the setting-variable description had dropped.

Rename the claim-list sentinel flag `seen` to `sentinel_read` in the gh adapter, a pure rename.

## 6.8.0

A repo's instructions may now name a **branch verification**, a `Branch verification: <command>` line beside `Ticket verification:` and `Full verification:`. The combined-branch check (the driver loop's step f, in a flow and in a quick implementation) runs it in place of the full verification, so CI is the only full run of the suite; a repo that names none runs its full verification there as before. Doctor reports the new line as it reports the other two, `docs/repo-setup.md` describes it, and the docs lint checks it. `review ci` gains `--no-wait`, one pass of the CI probe, which the review loop's triage takes as a look at CI, and an optional PR number, which the quick implementation uses once its PR opens; a CI-found failure is handed to the fixer marked as such. This repo's ticket verification, `scripts/test/affected.sh`, verifies a ticket branch against its local parent's merge-base, selects a core set where it ran the whole suite for the shared harness files, adds rows for the remaining paths, selects function by function for the shared test support and operation by operation for the gh fake, and gains `--row` with a structural check that every script has a row. This repo names `scripts/test/affected.sh` as its branch verification and drops the before-a-PR whole-suite rule. "Branch verification" has a glossary entry, and ADR-0066 records the decision, superseding part of ADR-0058.

## 6.7.0

Commands whose work can outlive one tool call are now re-callable: a new `orch.sh verification run <command>`, and the existing `review ci` and `spec-review wait`. A call waits at most `ORCH_WAIT_BLOCK` seconds (570 by default). When the work is done it prints the work's output and exits with its status, as before; when the work is still going it prints `orch: still running after <n>s - run the same command again` on stderr, nothing on stdout, and exits 75. `verification run` runs its command detached in a process group of its own, so the run survives the call that started it. Running the same command again on the same HEAD and working tree waits for the same run instead of starting a second one, and a run whose tree has since changed is stopped and replaced. A detached run is stopped at a ceiling, the new per-clone `orchestrator.verification.timeout` setting (3600 seconds by default), and delivered as a failed run. A verification command that itself exits 75 is delivered as exit 1. `review ci` and `spec-review wait` keep their 900 s totals across calls. Every agent and skill that runs a verification now runs it through `verification run`, and the Bash hook's pgrep/pkill denial now tells a session to run a re-callable command again. "Re-callable command" has a glossary entry, and ADR-0065 records the decision, amending ADR-0058 and ADR-0063.

## 6.6.1

The repo's test suite gets a suite budget: `scripts/test/suite-budget` holds the most CPU seconds the durations file's CPU column may sum to, first set at 1160 from a full refresh's 1051.8 plus a tenth. The durations file becomes a ledger whose section and suite lines carry a fingerprint of the test text they were measured from. `section-durations.sh --stale` records only the stale and missing lines, scaled to the last full refresh's machine through five calibration sections. `docs_lint.sh` fails a stale ledger, a change whose total is over the budget and above its base's, and a budget edit beside any file but the durations file; its `--fragment-only` mode, which CI's fragment job runs, now enforces the last two. A changed durations or budget file selects only the always-run checks in `affected.sh`, which hands its base to `docs_lint.sh` as `DOCS_LINT_BASE`. CONTRIBUTING, CLAUDE.md and the glossary say what a session does at the budget.

## 6.6.0

The planning interview's close asks one route question where it asked up to three. Picking a route now moves a movable interviewed issue to `ready-for-agent`, and the question says so, so the separate label question is gone; a held label (`wontfix`, `ready-for-human`) still gets its own override question. The question also names the test seams in one line, and picking a route accepts them. A free-text answer can change the seams, leave the label alone, name another issue or decline every route. The accepted seams carry through to the spec, in the conversation or in the plan handoff's Decisions, and `orch-to-spec` asks its test-seams check only when no seams were agreed, as one line whose first option accepts. You can set a default route with `git config [--global] orchestrator.route flow|quick|blueprint|autopilot`, and the new `orch.sh route show` prints it. The route question then lists that route first and marks it recommended, and it is still asked at every close. ADR-0064 records the change.

The test runners now keep the whole run inside the shared job pool. `all.sh` and `affected.sh` start their other suites first, each holding a pool slot, and only then start `orch_test.sh`'s sections, so `ORCH_TEST_POOL_PERCENT` bounds the run's jobs, not its CPU use. `section-durations.sh` likewise holds a slot for each suite it times. `ORCH_TEST_JOBS` now narrows the pool's slot range, so it bounds the whole pooled run and not just the sections.

## 6.5.0

`spec-review check` now reports every violation it can stand behind in one run (over-long summaries, incomplete items, bad citations and anchor problems), still stopping at a line it cannot parse, and `check --tickets` follows the same rule; `apply` is unchanged. `side-checkout issue` prints nothing when the checkout records no issue, and still exits 1. `issue fetch` (and `spec fetch`) prints a `cited files changed since <sha>:` line for an audit-filed issue, naming the cited files changed since the audit. The new `issue labels <n>...` prints each issue's state and labels, and the interview runs it before it proposes folding in another issue or ordering the plan against one, and never recommends folding in an issue that carries a phase label.

## 6.4.0

The audits now build their report, filing and cross-links through `orch.sh` instead of by hand. `orch.sh audit begin` opens a run's folder before the Hunt; `orch.sh audit report` reads the ranked file and renders the HTML report from it; and `orch.sh audit file --run <dir> <numbers>` (a comma-separated list) files a run's picked findings in one batch, each issue's body and labels taken from the ranked file, and writes a `Related:` line on each filed issue whose finding overlaps another picked one, naming those issues. A finding that refers to the report's own numbering is refused before anything reaches GitHub, and a rerun after a failed create or Related write finishes the batch without filing twice. The audits' read-only promise now covers the repo's files only, not the run folder under `.orchestrator/`.

## 6.3.1

The test suite's stdin byte counter now measures the bytes a command was offered whether SIGPIPE is ignored or default, so the push-to-main run agrees with the PR run. The paste guard's human-message cost case compares against a real bare transcript.

## 6.3.0

A quick autopilot's planner reads less: the unattended interview's rules move into the interview skill's own reference file, `unattended.md`, and the planner reads that file, only the interview skill's shared interview sections and its Autopilot route, and only the handoff skill's plan template, its `## Autopilot` block and its rules for what belongs in a handoff. The Autopilot route names the plan template's file and sections instead of sending a session to find them, and both drivers name the two sections of the PR-writing doc a PR body follows. A successful `autopilot start` now prints the plan comment's URL and the phase label it added, and a failed one prints nothing on stdout.

## 6.2.0

`orch.sh issue next` prints the Next issue as `<number><TAB><title>`: the oldest open issue that carries the repo's `ready-for-agent` label, carries no phase label, is no ticket of a breakdown, and is not blocked by an open issue. It prints nothing and exits 1 when no issue qualifies, and exits 2 on a usage error or a failed GitHub read. Asking `/orchestrator:interview` for the next issue now plans the issue `orch.sh issue next` picks, says which issue it picked and why, and asks what to plan when no issue qualifies. "Next issue" has a glossary entry.

## 6.1.1

Skills that run a subagent pool (the quick autopilot and the code, docs and tests audits) now take the mechanism from the host capabilities reference, which gives a fallback for sessions that forbid a background Agent call: the session's own background task tool, foreground batches ordered by size, or one at a time. The run names the tier it took.

## 6.1.0

A new doc, `docs/repo-setup.md`, lists everything orch.sh reads from a repo: the `Standards:` declaration, the `Ticket verification:` and `Full verification:` lines, the root `GLOSSARY.md`, `docs/adr` and the triage labels. For each it gives the exact format, what happens when the item is missing or unreadable, and which doctor line reports it. It also lists what needs no setup. `orch.sh doctor` (bare and `--env`) now checks the first four. It reports the declared or crawled standards list, the full and ticket verification commands, the glossary's entry count and the ADR count. It fails on a declaration the reviewers' resolution rejects, a verification label with no command, a glossary that gives no entries (naming the `**Term**:` line an entry starts at) and a `docs/adr` that is no directory. It warns when no full verification is named, or when two lines name different commands for one label. Every new warn and FAIL names its fix and the new doc. The Standards reviewer runs `orch.sh glossary terms` whenever a change edits `GLOSSARY.md`, and reports a failed parse or an added entry the parse misses as a blocking finding. The interview skill says what a glossary entry must look like. `orch.sh health` is an alias of `orch.sh doctor`.

## 6.0.2

`finding-triage scan` now follows a finding's filed lines through one operation, `lines_fate`, in a new Lines fate module (`scripts/orch/lines-fate.sh`), which reads the diff between the filed SHA and the default branch once per finding instead of four times or more and parses hunk headers in one place. The scan prints each finding once, and nothing it prints or takes changes.

## 6.0.1

The ticket commands now read one ticket's facts once through `ticket_facts <n> <prefix>`, which sets the ticket worktree's path and state, its checked-out branch, the checkout's branch, and the ticket's own branch and whether it exists in variables the caller names, and writes no other variable; the refusals live in require helpers that read those facts. The teardown takes the facts its caller read and reports which removal step failed, so `ticket reclaim` words its per-ticket lines without probing again. `ticket close <n>` (without `--unmerged`) and `ticket-worktree add <n>` now die before acting where git's record of the checkouts cannot be read, and `ticket merge <n>`, which already died there, now dies earlier, before its forked-from and dirty-tree refusals, and `ticket-worktree remove <n>` with a ticket worktree at its path, which before went ahead without reading that record, now dies there too; nothing else a user of `orch.sh` can observe changes.

## 6.0.0

Breaking: the plugin no longer measures suite cost (#3381, ADR-0063). The `orch.sh suite-cost` noun (`run`, `check` and `history`) is removed with no shim, and so are its record, verdict file and active-run markers and the `orchestrator.suiteCost.floor`, `orchestrator.suiteCost.growth` and `orchestrator.suiteCost.setup` git config keys. The review loop and the review pass run no suite-cost check, which ran the whole suite on base commits and again to confirm growth, and gave no `grew` verdict in 504. Ticket subagents, fixers, resolvers, review pass sessions and the combined-branch check run their verification command bare. `review file` takes only the `spec` and `standards` axes and a `<file>:<line>` location: `--axis suite-cost` and `--location suite` are refused. The test audit reports no recorded trend. A clone's leftover files under `.git/orchestrator/` (`suite-cost`, `suite-cost.active/`, `suite-cost.verdicts`) are no longer read and can be deleted.

## 5.3.3

Every read of an issue's or a PR's comments now goes through one reader of trusted comments, which drops untrusted comments in one place and returns rather than dies on a failed or unparseable read. A structural test fails when orch.sh's own scripts read comments any other way. The exceptions are two failures of `issue fetch --json`: it reads its comments in a second gh call, which can fail on its own (`orch: gh could not read the comments of issue #<n>: <reason>`), and an issue answer that is not an issue object now dies as `orch: could not read issue #<n>: it did not parse` instead of `its comments did not parse`. Nothing else orch.sh prints or does changes.

## 5.3.2

`ticket publish` and `breakdown publish` now rewrite each published ticket's `## Blocked by` section from its verified blocking edges, one `- #<n>` line per blocker or `None (can start immediately)`, so published bodies name their blockers by number.

## 5.3.1

`ticket publish` no longer takes the internal `--record` flag: `breakdown publish` owns its whole save point, and creating and linking a ticket are two steps it runs as one path for a fresh and a resumed ticket. Two failure messages change: a failed create reads `the create failed`, a failed link reads `the link failed`.

## 5.3.0

A ticket subagent now runs the ticket verification once before its first edit, and when that run cannot start (a missing tool, or a command not found or not executable) it builds nothing and returns a stop report whose `Deviation` line opens with `verification cannot start:` and names the missing command; the driver neither saves, merges nor closes that ticket, and stops naming every missing command. `orch.sh doctor --env` warns when the first command of the repo's `Ticket verification:` or `Full verification:` line is not installed.

## 5.2.100

`orch.sh suite-cost run` and `suite-cost check` now take a single argument after `--` as a shell line, run with `bash -c` and recorded as given, so a repo's chained verification line passed as one quoted argument runs in full. Several arguments stay an argument list. The skills, agents and docs now say to pass the whole verification line as one quoted argument.

## 5.2.99

Every adapter write a Standing chain makes under a claim now goes through one step that skips a write an earlier attempt already landed, runs it, dies naming the writes that landed when it fails, and notes it as landed; every chain starts the same way, so a pause or a finish run after another chain in the same shell no longer skips its `orch:running` removal. A failed autopilot question comment post now names the writes that landed and that the claim stays held, like every other failed chain write.

## 5.2.98

The default branch is read through out-variable readers that memoise in the caller's own shell, so `side-checkout add` asks GitHub for it once and `side-checkout prune` asks only when a verdict or a merged-PR close needs it.

## 5.2.97

The spec module now owns a spec review's round directory: one set of functions reads and writes the round's state files, resets the working directory and carries what a round hands the next, and the spec-review module reaches them only through those functions. A resumed `spec-review apply` no longer appends the round's changelog to `settled.md` twice, and a round an autopilot session held and an attended session finished now reports as complete instead of `waiting`. `spec-review apply`'s `--round` refusals now use the same words as `spec pause --round` and `spec round-dir`.

## 5.2.96

Breakdown publish, the watcher's label check, sync detection and merged-PR close, the claim list, the issue trust check, the spec-review answer, agent sync, doctor's agent and side-checkout checks, and the archive of a done flow no longer start an external command per ticket, label, done issue, claim, agent or entry for work bash does itself: the label check compares every label with one `awk` per tick, and the claim list reads every claim with one `git for-each-ref`. Output is unchanged, except that the issue trust check no longer has a "trusted associations could not be read" failure.

## 5.2.95

`review ci` reads the no-CI-evidence check's signals for the base branch tip and every PR commit in one GraphQL call, instead of two GitHub calls per ref one after another, so its cost in a repo with no CI no longer grows with the PR's length. The per-ref check-run and status operations are gone, and the PR refs read no longer prints the PR's commits.

## 5.2.94

Reading the issue a side checkout records no longer re-classifies the checkout: the autopilot pickup lookup, `side-checkout list` and `doctor` read the marker straight from the walk's result, so their cost no longer grows quadratically with side checkouts.

## 5.2.93

The project's edit hook's Bash path now starts a fixed number of processes around a call whatever the number of dirty files: each listing hashes all its files in one `git hash-object` run and Post compares with one `grep`. What the hook reports is unchanged.

## 5.2.92

`suite-cost check` now picks its head and baseline records with a fixed number of git processes and one read of the record per side, however long the record is.

## 5.2.91

The line-width tool's root scan runs one awk over all covered files instead of one per file, with the same output.

## 5.2.90

The paste guards no longer decode the whole transcript at every turn end and ask once a spec review has run: a fixed-string search picks out the few lines that can arm or disarm the guard, and only those and the entries after the last arming pass line are decoded.

## 5.2.89

An interrupted suite-cost run no longer blocks later ones. A suite-cost marker now records the start time of the process that wrote it, so a marker left by a dead run is stale even when its pid has been reused, and the next run removes it. A measured run that INT, TERM or HUP interrupts removes its marker and, for `suite-cost check`'s base or confirming run, its temporary worktree. It records nothing, warns once and exits 128 plus the signal's number.

## 5.2.88

`phase advance`, `phase boundary`, `redo review`, `redo spec`, `breakdown
publish`, `spec-review check --tickets` and `doctor` (bare, `--env` and
`--flow`) now load each module once per run, in the main shell, rather than
once per subshell that calls into it. `breakdown publish` and `doctor --env` no
longer slow down as tickets or claims grow. Nothing these commands print or
return changes.

## 5.2.87

A command that needs several keys of its checkout's Flow state now reads them in one `jq` at its entry, and hands the values to the helpers it calls, instead of parsing `state.json` once per key and often once more per repeated key: `phase advance` and `phase boundary`, the `spec` ops, `branch create` and `branch sync`, `ticket reclaim`, `pr open`, both redos, the `review` ops, the autopilot ops, `base set`, `init`'s busy check, `archive` and the grilling hook beside an active flow. A required-field read beside no state file now says "no active flow" instead of printing jq's raw "Could not open file" error; every other message, refusal and exit status is unchanged.

## 5.2.86

The merged-PR close backstop reads only the PRs merged since the oldest issue it may close was created, instead of every merged PR.

## 5.2.85

A watcher's tick no longer views every issue it lists: the issue listings now answer each issue's state and labels with its number, so an idle tick makes two listings - one of the open issues labelled `orch:spec`, `orch:implement`, `orch:review` or `orch:sync`, one of `orch:done` - and no per-issue view, however many issues are open, and a tick reads an issue directly only once, just before it claims it, skipping it for that tick when the read finds it no longer pickable or at another phase than its listed row. `orch.sh autopilot questions` and `orch.sh autopilot candidates --all` or `--limit` likewise take each issue's labels from the listing instead of viewing it. The flow-label listing is now cut once across its four labels at the issue-list limit, and its limit warning and failure message name the labels joined by "or".

## 5.2.84

`orch.sh` resolves the Repo once in the shell that resolves it, instead of before every GitHub call. That resolution covers reading `origin` and, for an SSH origin, running `ssh -G`. Every later call in that shell, and in the subshells it forks afterwards, reuses it. GitHub operations are now captured through the gh module's `gh_capture` and `gh_capture_err`, which resolve in the caller's shell before forking. Nothing a user sees changes.

## 5.2.83

A watcher tick now reads the claims on origin once instead of twice.

## 5.2.82

`suite-cost check` started from a subdirectory now measures its base run and confirming runs in the matching directory of their temporary worktree, and reports a commit with no such directory as unmeasured.

## 5.2.81

`finding-triage scan` now decides whether filed lines never reached the default branch by the finding's lines, not its file, so an unrelated commit to another line of the file no longer turns `unknown` into `unchanged` or a wrong `changed`.

## 5.2.80

A `gh` call that meets a first secondary rate limit no longer repeats what its failed attempt already did: the gh guard now holds stdout as it holds stderr and passes on only the deciding attempt's, so a paginated listing limited mid-way no longer hands its caller rows twice; and closing an issue with a comment, closing a PR, and creating a PR with labels give up on the limit at once instead of retrying, so a closing comment is never posted twice and a labelled PR that opened is never reported as already existing.

## 5.2.79

`orch.sh review standards` now prints the declared Standards line however long the root file is; it exited 141 with no output when the declaration was followed by more than a pipe holds.

## 5.2.78

The autopilot started by a relative path to `orch.sh` now runs its child starts (pickup's init and redo, the session wrapper, the review-budget record) with the running `orch.sh` by an absolute path fixed at start, so a pickup no longer stops the issue or runs a side checkout's copy.

## 5.2.77

A tick no longer dies on one claim whose stop cannot land: stale cleanup and pickup run each stop contained, warn naming the issue, leave its claim held and go on, so one stale claim no longer blocks every pickup. The warning names the claim ref to delete by hand for an issue gone for good.

## 5.2.76

Commands that reserve exit 1 for a meaningful "no" now exit 2 on a failed temp file (`glossary show`) and on a missing Repo (`issue ready`, `pr comment`, `pr comments`, `pr draft`, `pr ready`, `ticket exists`, `breakdown state`, `autopilot answer`), with the Repo remedy as the only message.

## 5.2.75

The Bash hook no longer denies a stdin reader that sits inside a compound command fed as a whole, such as `{ read -r a; read -r b; } < file` or a loop closed by `done < file`.

## 5.2.74

The triage-label parser reads only the role table: the first table of three or more columns whose left column holds a canonical triage role. A second table elsewhere in the triage-labels doc no longer makes doctor demand its cells as labels or answer a label lookup.

## 5.2.73

The autopilot container now holds `orchestrator.autopilot.auto-sync` and `.github-reserve` from `.env` (`ORCH_AUTO_SYNC`, `ORCH_GITHUB_RESERVE`): its entrypoint writes one key for each setting the new `orch.sh autopilot settings` lists, the list `autopilot show` also reads, and the docs lint checks `docker/.env.example` names every setting's variable.

## 5.2.72

The Bash hook no longer denies `node --test`, `python3 -c1`, `python3 -mpytest` and other interpreter commands whose options give the program its code, module or mode, or make it print and exit, as stdin reads; a real stdin read is still denied, and an option after a lone `-` script (`python3 - --help`), which passed before, is now denied as one.

## 5.2.71

`ORCH_CLONE_DIR` is no longer read from the autopilot container's env file:
compose pins it to the repo volume's mount target, so the clone always lives on
the volume. A line setting it can be deleted; a project which had set it starts
from a fresh clone on the volume at its next rebuild.

## 5.2.70

`orch.sh` now stops on a bash below 4.2 with one line naming the bash it found and the remedy, `brew install bash`, instead of a raw `declare` error.

## 5.2.69

`ticket-worktree remove <n>` and `ticket reclaim` now clear a ticket worktree whose directory was deleted outside git: they remove git's record of it, then delete the ticket branch under the usual merged rule. Something that is not a worktree at the recorded path is refused, naming the path.

## 5.2.68

`finding-triage scan` prints the same lines wherever in the checkout it is started: each git command it gives a finding's repo-root-relative file path now runs against the checkout's root, so a subdirectory no longer reads every changed or deleted finding as `unchanged`.

## 5.2.67

Reading an issue whose trusted comments total more than about 128 KB no longer fails: the comment array reaches jq on standard input, not as a command-line argument.

## 5.2.66

`orch.sh branch retire` no longer records a retirement when origin cannot be asked whether the old remote ref is still there after a failed delete; it dies, says the new name is pushed and names the rerun.

## 5.2.65

Record the autopilot watch loop's own background-child start (its tick start and sleep start) as outside the background-child-start reuse rule, in `.out-of-scope/watch-loop-background-child-helper.md`.

## 5.2.64

The lens benchmark and the section-durations rewriter now start their background child through one shared helper, `test_jobs_run_child`; a refactor of repo-development tooling with no change in behaviour.

## 5.2.63

Rename `term_run`'s local `empty` to `unwritten` in the shared test setup, so the list of still-empty pid files reads as the list behind `all_written`.

## 5.2.62

The lens-bench test suite's TERM section now polls for the bench's exit every 0.1 s instead of tail's default 1 s, so the suite no longer idles up to a second waiting.

## 5.2.61

The harness tests' killed-all.sh and TERM-to-affected.sh cases read `term_run`'s result straight from `term_st`, as the other TERM cases do, instead of copying it into a second name.

## 5.2.60

The state set and redo test sections build the stateless failed-write stub once per section instead of once per case.

## 5.2.59

CONTRIBUTING.md's Resolving orch.sh section now states exactly when the docs lint requires a Claude-Code-only skill's `ORCH=` line: when it uses `orch.sh`, or the `ORCH` variable written without braces.

## 5.2.58

The TERM-and-wait test helper term_run now lives in the shared test setup, serves autopilot's TERM mid-tick case too, and fails the section when its pid-file handshake times out; the section-durations TERM cases state the dev script's start once.

## 5.2.57

Stop the running `claude -p` when `lens-bench.sh run` gets an INT or TERM, instead of holding the signal until the run returns.

## 5.2.56

`flow_state_get_many` returns 1 for every failed read, so status 2 means only a malformed `<var>=<key>`. The phase writers' PHASES guard is now `require_flow_phase`.

## 5.2.55

The shard setting's tests start two planted runners fewer, and their labels and comments now match what they assert.

The seeded-start harness section names its planted tree `seed_tree` and runs the unseeded tree through `seeded_start_run`, so that run's `HOME` is now checked for no stub cache and removed; no run's outcome changes.

The side-checkout test section reads the add load trace from an add it already runs, instead of making and removing a side checkout only to trace one.

## 5.2.54

State in the docs lint comments and CONTRIBUTING that a Claude Code only skill needs the ORCH= line only when it uses orch.sh or `$ORCH`, and pin that with a fixture assertion.

## 5.2.53

Test-only: the orch.sh suite harness keeps its shared sourced test helper files in one array that its planted tree, quiet-mode copy and helper index check all read.

## 5.2.52

`doctor`, `status`, `autopilot tick`/`run`/`questions`/`candidates`, `side-checkout add`/`prune`/`list` and `spec-review apply` now load each module once in the main shell before the subshells that need it, instead of once per subshell, so `doctor` and `status` no longer slow down with the number of checkouts and a watcher tick no longer slows down with the queue. Nothing they print or return changes. The test runner builds the stub cache once per run and starts every section's `HOME`, and a `HOME` made by the new `seeded_home` test helper, with a copy of it, instead of rebuilding it in every section. CONTRIBUTING.md says what to do when a command's load trace shows a module twice.

## 5.2.51

Test-only: rename the two locals of the shared test setup's `fails_bin` helper, `q` to `escaped_quote` and `line` to `escaped_line`, so each name says what it holds. No behaviour change.

## 5.2.50

The Flow state writers report what their contracts name: `phase_write` dies "malformed state write" for a malformed pair list and names every key it did not record on a failed write, `flow_state_seed` returns 1 when jq cannot build the seed, and `state_write_many` spells its no-key failure message once.

## 5.2.49

The section-durations dev script now stops every run it started on INT or TERM and exits 130 at once, instead of holding the signal until the running suite ends. Test-tooling fixes: the test-tree header names the pooled shellcheck step, the harness drops its `dur_unset` hook, the shard section asserts the every-section-once union in one loop, and the slot fd contract also checks the section-durations script.

## 5.2.48

Rename the shared test helper `nowalk_bin` to `worktree_list_fails_bin`, and its callers' `nowalk` variables to `worktree_list_fails`, so the names say that `git worktree list` fails. The helper's comment now says it fails every `checkout_parse` reader.

## 5.2.47

Test-only: the `pr read 012` success case now gets its open-PR listing through `adapter_stood_in`, as its sibling leading-zero cases do.

## 5.2.46

Test-only: the duplicate 502 status run in the gh rate-limit tests is dropped, and no run's outcome changes.

## 5.2.45

Rename the file_read test printer from `p` to `quoted_line` and drop its dead `st=0`; test-only, no behaviour change.

## 5.2.44

Test-only: all.sh and scripts/dev/section-durations.sh run shellcheck through one shared pooled step, `shellcheck_start` and `shellcheck_join`, so section-durations.sh now draws its shellcheck processes from the job pool and times the same step all.sh runs. orch_test.sh builds its durations input through one helper, all.sh decides once whether its shard group runs the other suites and shellcheck, and two stale runner comments are corrected. No run's outcome changes.

## 5.2.43

Reword test titles, comments and a helper name that misstated what their tests cover.

## 5.2.42

The loader bundle's standards findings are fixed: the top-level-variable rule lists every keyword the check counts, and the loader and its tests lose a shadowed name, a one-caller helper and three redundant scripts-tree copies.

## 5.2.41

The Flow state module walks the multi-key pair grammar once, in `flow_state_pairs_json`, and `state_write_many` reads its failure message from the built object. `flow_state_many_arg` is now `flow_state_resolve_many_arg`, and the writer tests sit beside their siblings.

## 5.2.40

Reword the `ISSUE_LIST_LIMIT` comment to describe the listings it bounds by kind, and drop two redundant below-limit `autopilot tick` re-runs from the autopilot tests.

## 5.2.39

`orch.sh`'s modules make every plain temp file through `temp_file_make`, keeping each site's own failure reaction; mktemp's own diagnostic, which some sites let through to stderr, is no longer printed at the moved sites. `file_read`'s header now says that a file it cannot read starts one `cat`, which prints cat's diagnostic on stderr. The helper that finds a checkout's git folder moves from the side-checkout module to the Checkout module as `checkout_gitdir_into`, its git fallback still silent on stderr when the path is no checkout.

## 5.2.38

The docs lint holds a Claude-Code-only skill to its form through one branch of the orch.sh resolution scan, the quick autopilot skill defines the plugin root through `ORCH`, and CONTRIBUTING says how such a skill names the plugin root.

## 5.2.37

`orch.sh pr read` now reads a listed PR number or an issue argument with leading zeros (`09`, `010`, `012`) as the same number without them, instead of aborting with a raw bash octal error or missing the PR.

## 5.2.36

Test-only: the hook test suite counts jq processes through one helper, `jq_count`, and the shared counter comment scopes "never against a number" to the paste-guard counts.

## 5.2.35

Internal test cleanup in the `breakdown publish` CRLF cases: two redundant assertions are dropped and the zero-CR checks use `assert_not_contains`, so a failure shows the offending text. No change in behaviour.

## 5.2.34

Rename Standing's dying comments read to `standing_timeline_read_or_die`, and move the failed re-entry read test case from the `autopilot reenter` section into the Standing transitions section as a sourced `standing_reenter` call. No behaviour change.

## 5.2.33

The test suite makes a fresh bare-repo origin through one shared helper, and the `branch retire` rerun cases reuse the section's own origin. No behaviour change.

## 5.2.32

`orch.sh` now loads a module the first time one of its functions is called, rather than parsing all of them on every start. Running a command parses the always-loaded primitives, a cached table of one-line stubs (kept per plugin copy under `~/.cache/orchestrator/`, owner-only, rebuilt when a module changes) and only the modules that command calls into. `ORCH_LOAD_TRACE=<file>` lists the modules a command loaded. Sourcing `orch.sh` still loads every module unless `ORCH_SOURCE_LAZY=1` is set. `orch.sh` and its modules now need bash 4.2 or later, and `doctor`'s bash check warns below 4.2. No command's behaviour, output or exit status changes.

`orch.sh` starts fewer processes: `capture`, `capture_err` and `file_read` no longer start `mktemp` or `cat`, `list_has` and `label_listed` match in bash, triage-label lookups parse the doc once, and `doctor` reads each worktree's git pointer instead of running `git` per worktree. No command's output, exit status or message changes.

## 5.2.31

The `autopilot tick` help now says that a GitHub API rate-limit pause makes the tick do nothing, and lists the tick's steps in the order they run. Internally, the GitHub rate-limit retry, the quiet read of GitHub's quota pools and the `github-reserve` zero rule each live in one place, and the test fake now goes through the same retry as the real `gh` guard. Limit handling is otherwise unchanged.

## 5.2.30

Labelled issue listings run oldest first, so a listing cut at the issue-list limit drops the newest issues and the autopilot tick keeps its oldest-first Pickup order. Every cut listing - the tick's flow-issue and done reads, `autopilot questions`, `autopilot candidates` and finding triage's scan - warns on stderr in one shared wording when it reaches the limit.

## 5.2.29

Rename the names inside `session_log_read` so each says what it holds; no behaviour change.

## 5.2.28

The autopilot session wrapper no longer stops a first-loop review with `needs-human` when recording the plan's Budget meets a GitHub API rate limit: it waits out the GitHub pause and releases only the claim, as the GitHub-limited start-up read does, so the issue is picked up again after the reset. The budget step's ordinary failure stop now retries through the stop chain, every backstop line in the session log names the stop's kind, first line and a closing clause from its caller, the run record is made once before the start-up read, and the Liveness module owns the hit file and describes it in its header.

## 5.2.27

The automatic re-entry transition now dies with the claim held and no write when it cannot read the issue's comments, so the session wrapper sorts a GitHub API rate limit as a limit stop that is waited out. Also removes a dead stop note and fixes stale Standing comments.

## 5.2.26

Test-suite cleanups: the Session end tests drop an unused helper, the stop chain's attempts drop a duplicate case, and an assertion title names every field it checks.

## 5.2.25

Tidy the multi-key Flow state reader: its temp file now records why it stays (bash 3.2), the `<var>=<key>` rule lives in one shared check, `spec-review begin` reads the held flow with one jq, and `status` keeps raw and fallback-applied values in separate variables.

## 5.2.24

The redo attempt retire, branch create and review begin now record their keys in one state write each, so a death between two writes can no longer leave a half state that makes a rerun retire a branch again, skip recording the base SHA, or keep a spent flake rerun. Every write of `state.phase`, the redos' closing write included, now goes through the one phase writer.

## 5.2.23

Internal test cleanup: the `verify_twice` test section's helper `vt` is now `verify_twice_run`, and its unverified-death status is asserted on the 1-then-1 run instead of a second one. No change in behaviour.

## 5.2.22

The claim-list and large-record-file SIGPIPE test cases each run their check once instead of five times: neither is a race, so the extra passes asserted nothing new.

## 5.2.21

Test-only: the `pr` tests drop a dead PR body restore and a duplicate open-issue-list failure case.

## 5.2.20

Tidy the gh module's labelled-bodies parser and the GitHub fake: the parser's locals are named for what they hold, the fake prints a label block through one helper, and two listing comments state their newest-first order. No behaviour changes.

## 5.2.19

The default-branch memo now has one writer, `default_branch_seed`, which `default_branch_resolve` and doctor's side-checkout check both use, and the default-branch tests count and seed the read through shared fixtures.

## 5.2.18

Drop two duplicated busy-checkout test cases and a repeated main_checkout assertion, and reword stale "the walk" comments on checkout_kind, branch_checkout, is_side_checkout and archive_root to name checkout_parse, checkout_classify and git worktree list.

## 5.2.17

The paste guards and the session-start hook call the shared hook payload reader bare, without the dead stderr redirect and `|| exit 0`, and the paste guard no longer wraps it. The paste guard's transcript scan builds its capture pattern from the needle constant, escaped as a regex, so the needle has one copy.

## 5.2.16

Test-only: the hook test suite builds every counting stub with `call_counter` and reads every count with `counted_calls`, shares one jq counter dir, and drops the `rl_calls` wrapper and a duplicated Junie-shaped readlink case.

## 5.2.15

Tidy the test ssh stub comment, drop a repeated repo test assertion, and give doctor's offline gh auth outcome its own case arm. No behaviour change.

## 5.2.14

The Bash hook's walker local `hd` is renamed `part_head`, and the hooks suite's duplicated Bash hook cases are trimmed. Behaviour does not change.

## 5.2.13

The line-width checker holds its open-fence state in the fence character alone, dropping a redundant flag and an unreachable fence test; its output is unchanged.

## 5.2.12

The quick-autopilot skill no longer offers a Junie lookup or a Junie extension install: it finds `orch.sh` the Claude Code way and otherwise stops, saying it is Claude Code only. The docs lint holds a skill whose frontmatter description ends in "Claude Code only." to that form.

## 5.2.11

The hooks suite drops three duplicated grilling-hook asserts and defines its no-git scratch directory once.

## 5.2.10

Tidy the spec-review CRLF test sections: drop a duplicate all-CRLF apply case and use assert_not_contains for zero-CR checks.

## 5.2.9

The orch-flow skill's autopilot spec phase now names the plan handoff's **Rejected alternatives** entry as what a declined `contradicts the plan` item amends after `apply`, and keeps the plan comment's re-post.

## 5.2.8

Reword the code comments that cited ADR-0011 for read-backs other than `ticket publish`'s links, so each cites it only as the one-retry policy it records for `ticket publish`.

## 5.2.7

The Bash hook's command walker now carries an open arithmetic expression across newlines, `;`, `&&` and `||`, so a `<<` inside a multi-line `$((` or `((` is read as a shift and no longer hides later commands from the poll and stdin guards.

## 5.2.6

The spec-review module no longer has a one-line block reset wrapper: both parsers call the block reader's open function directly. Behaviour is unchanged.

## 5.2.5

Rename the autopilot pickup side-checkout step's `base` local to `stem`, so it is not mistaken for the base branch. No behaviour change.

## 5.2.4

Remove the unreachable empty-prefix arm from the review pass's iteration scan and retitle its test, with no behaviour change.

## 5.2.3

The breakdown draft parser now strips a trailing CR from every line, so a draft saved with CRLF line endings publishes like its LF form: its `@@ end` lines close their blocks, and no title, blocker list or body carries a CR.

## 5.2.2

Drop a redundant test case: the unparseable-comments case under `phase advance` repeated coverage the HTTP 503 case and the handoff noun's checks already pin. Behaviour is unchanged.

## 5.2.1

`pr read` now checks every listed open-PR line in full before using it: the PR number must be a positive integer, the fork flag `true` or `false`, and the body must decode. A malformed number no longer reaches an arithmetic subscript, and a malformed line naming another issue now fails the read.

## 5.2.0

Autopilot waits out a GitHub API rate limit instead of failing: `orch.sh` recognises primary and secondary limits on every autopilot `gh` call, retries a secondary limit once, and otherwise records a pause until GitHub's reset. A session stopped by a GitHub limit becomes a limited issue sharing the usage-limit retry counter, its comment naming the cause; the third limit stop in a row is a failure stop. The session wrapper retries a stop whose own GitHub writes fail, resuming from the first write that did not land, and leaves its reason in the session log as a last resort. The watcher pauses pickup early when a pool's remaining quota drops below a configurable reserve, and the per-tick label check reads once and writes only missing or drifted labels.

## 5.1.4

The agent role lookup, the suite-cost check and the claim list no longer leave a process substitution before its end, so none of them can write a broken-pipe error to stderr where SIGPIPE is ignored.

## 5.1.3

An autopilot review loop now amends the plan handoff's Rejected alternatives, and re-posts the plan comment, when a human's spec-question ruling brings one back. The mechanics live in the handoff skill, and ADR-0004 gains a Note.

## 5.1.2

A `redo review` that died after moving the review records now completes when rerun: the stopped loop reads as stopped from `pre-redo-<n>/`, `review resume` and doctor no longer send the human back to `next`, and `review retire` resumes into the folder its first run made.

## 5.1.1

The default branch is now asked of GitHub at most once per orch.sh run: `base set` and `side-checkout prune` resolve it once, and `doctor` asks only in its probe, falling back to origin/HEAD or `main` locally for its checks, including its finished side checkout walk.

## 5.1.0

New `/orchestrator:quick-autopilot <n>... | --all | --limit <k>` sends one or more issues to autopilot taking every recommended option: after one confirmation listing each selected issue's triage-label move and the issues skipped with why, each issue gets an unattended interview, its label moved to `ready-for-agent` (overriding `ready-for-human`), an unattended rewrite of its body as a spec, a plan with the recommended Rounds and Budget, and `autopilot start`, in a fresh `orch-autopilot-planner` subagent, at most 4 at once. Its selection is the new `orch.sh autopilot candidates` verb (ADR-0061). Claude Code only.

## 5.0.35

The spec review's batch and ticket parsers share one `@@` block reader for the anchor, replace, end and quote blocks, so a fix to the block machine lands in both; no message or accepted file changes.

## 5.0.34

`ticket block` and `ticket unblock` now retry a blocked-by read-back that fails once, instead of dying at the first transient GitHub error. A read-back that fails twice dies naming the ticket and gh's reason. The one-retry verify-then-die policy now lives in a single `verify_twice` helper that `ticket publish`, `issue publish`, `issue triage` and the blocking-edge check all call, each keeping its existing death messages.

## 5.0.33

One Bash hook, `hook-bash.sh`, replaces the stdin and poll hooks: it reads the payload once, walks the command once and emits one decision (deny a pgrep or pkill word under every mode, else deny a plain stdin read outside bypassPermissions, else the bypassPermissions rewrite), so a poll's deny no longer rests on the host ranking two hooks.

## 5.0.32

Autopilot reads a phase session's log for usage limits in one pass, through a new Session log module, and carries limit times as epoch seconds; behaviour is unchanged.

## 5.0.31

Flow state is now read many keys per `jq`: a new multi-key reader in the Flow state module (with own-checkout and guarded wrappers) serves `orch.sh status`, `doctor --flow`, the finished sweep, the other-checkouts list, the busy and holding checks, `base set --flow` and the merged-PR close backstop, each reading its keys in one `jq` instead of one or two per key. Output, verdicts and exit codes are unchanged.

## 5.0.30

`pr release` now reads the repo's open issues once, instead of one state read per referenced issue, so a release no longer slows as the base branch ages; a reference to an unknown number is dropped rather than aborting the release.

## 5.0.29

The main-checkout lookup now costs one git process and the checkout-kind lookup classifies only the matching checkout, so autopilot ticks and Liveness reads no longer grow with the number of side checkouts.

## 5.0.28

`finding-triage scan` now lists each filed severity once with every finding's labels and body, instead of re-reading each listed finding with its own GitHub call. Its output is unchanged.

## 5.0.27

Each hook now reads its payload with one jq instead of one per field: the shared payload reader extracts every field the hooks read in a single NUL-framed call, and the host comes from the `project_path` it already read (`host_from_project_path`). A payload that is not a JSON object now makes the grilling hook, the edit guard and the quick-implement hook exit 0 silently, as the paste guards and the session-start hook already did.

## 5.0.26

An autopilot tick now lists the `orch:done` issues once and reads each one once, sharing the read between the merged-PR close and sync request detection, instead of doing both twice.

## 5.0.25

The planning edit guard now checks that the session is armed before it resolves the file path, so unguarded sessions skip the path work.

## 5.0.24

`branch retire` on a rerun after the local rename now asks origin whether `<old>` is still there before any remote step. A rerun of a completed retire, local-only or with an upstream, changes nothing on origin or in local branches, records the retirement on `<new>`, and prints `<new>`; an unreachable origin dies with nothing changed; and the resume never renames `<new>` back to `<old>`.

## 5.0.23

The paste guards (Stop and AskUserQuestion) no longer parse the whole session transcript at every turn end: a fixed-string pre-check skips the parse when the transcript holds no arming pass line, and the re-read window re-parses only when the transcript changed size.

## 5.0.22

`orch.sh doctor --flow` now reads the flow's issue and the flow's PR from GitHub once per run instead of twice, with output and exit status unchanged.

## 5.0.21

Autopilot pickup now keeps trying side checkout names (`<slug>`, `<slug>-<issue>`, `<slug>-<issue>-2`, ...) until it finds one free, instead of stopping on a naming clash.

## 5.0.20

A redo now makes its step back in one closing state write, so `redo spec --new-issue` that dies after closing the old issue keeps `state.issue` and resumes on a rerun, and a failed `redo review` no longer forgets its branch and PR. The gh fake treats closing an already-closed issue as a no-op.

## 5.0.19

The Bash guards' command walker and the shell-code scanner now read a heredoc delimiter as bash does, as a whole word such as `END-NOTES`, `END.TXT` or `E"N"D`, and read `<<` inside `$(( ))` or `(( ))` as a shift, not a heredoc. Before, a delimiter with punctuation or a shift like `$((1<<n))` made them swallow the rest of the command, which silently turned off the poll and stdin guards.

## 5.0.18

`orch.sh base set <branch>` no longer discards an explicit `main` when GitHub cannot answer and origin/HEAD is unset: only a default named by GitHub or origin/HEAD clears the setting, a guessed `main` is stored.

## 5.0.17

The busy check no longer reads a flow branch whose slug ends in `-redo-<n>` as retired: `branch retire` now records the retirement in git config, and only a branch carrying that record is skipped (#2550).

## 5.0.16

The stdin guard now denies a plain stdin reader at the head of a pipeline (`cat | grep x`, `python3 | tee log`), which nothing feeds; readers fed by a pipe from their left or by a `<` still pass.

## 5.0.15

`pr open`, restarted on a PR the flow already records, now writes its `Closes` or `Refs` issue line from the base that PR actually targets, and warns when that differs from the flow's base.

## 5.0.14

A resumed `breakdown publish` of a half-published ticket now adds only the blocking edges the ticket lacks, instead of re-posting every edge, so a rerun after a mid-ticket death finishes the breakdown.

## 5.0.13

orch.sh now resolves an `origin` given as an SSH Host alias (e.g. `git@github-work:acme/w.git`) to the real GitHub host by translating it through `ssh -G`, and accepts git's user-less scp-like form (`github.com:acme/w.git`). Hosts are normalised as gh does them: lowercased, with any `*.github.com` host read as github.com. When an alias cannot be translated, doctor's gh auth check says the host may be an SSH Host alias and suggests `export GH_REPO=<owner>/<repo>`.

## 5.0.12

`scripts/dev/width.sh` now closes a fenced block only on a bare run of the opener's character at least as long as the opener, so a four-backtick block holding three-backtick lines stays exempt from the line-width check.

## 5.0.11

The planning hook writes its once-per-session marker only when it delivers the planning message, so a planning load outside a git repository no longer uses up the session's delivery or arms the edit guard.

## 5.0.10

`ticket reset` now also removes the parent's own saved report, so `redo review` on a collapsed breakdown no longer leaves the one ticket looking already landed.

## 5.0.9

`orch.sh review-pass begin` keeps numbering review passes past 99: it prints one past the highest pass number at any width, so the hundredth pass's reports are no longer overwritten.

## 5.0.8

A failed comments read during the dying handoff read (`phase advance`, `review known-items`) now dies with gh's reason, or `could not read issue #N's comments`, instead of reporting the handoff as missing and telling the agent to post a duplicate.

## 5.0.7

`pr read` now finds an issue's PR in two `gh` calls however many PRs are open: one listing that carries every open PR's body, then the winner's diff, instead of one body read per open PR plus a repeat read of the winner.

## 5.0.6

`autopilot-up.sh --force` now passes `--force-recreate` to `compose up` when it reports `forced: killed ...`, so a busy container with an unchanged image is really recreated and the killed session stops.

## 5.0.5

`autopilot-up.sh` now treats a watcher that is part-way through a pickup as busy, so a rebuild no longer kills the pickup and leaves a failure stop on the issue. Its busy probe reads tick records as well as run records, with the Liveness module's record precedence (the run record decides when it exists, else the tick record), and reports `busy: #<issue> pickup`.

## 5.0.4

A spec review's `batch.md` or `tickets.md` saved with CRLF line endings now reads exactly as its LF twin: each parser strips one trailing CR from every line as it is read, so anchors match, quotes render without a CR and no CR reaches the published body.

## 5.0.3

The spec-review lens agents now name the orch-flow and orch-quick-implement skills in their descriptions, and the Junie AGENTS.md snippet says which skills run the spec review and what the orch-interview skill depends on, so Junie's capability filter keeps the lenses visible.

## 5.0.2

The test audit's quality rule now lives only in the `orch-test-auditor` brief; the `orch-audit-tests` skill points at it, and a docs lint check keeps both ends in place.

## 5.0.1

Remove a repeated description of the test auditor's brief from the audit-tests skill's Hunt step.

## 5.0.0

`/orchestrator:improve-tests` is now `/orchestrator:audit-tests` (skill `orch-audit-tests`). There is no alias, so the old command is gone. The test audit is now the third audit, next to `audit-docs` and `audit-code`. Its hunter is a new read-only plugin agent, `orch-test-auditor`, in the `auditor` role, so `orch.sh agent set auditor` sets its model and effort, and on Junie too. The scope is split into areas of about 10 test files, hunted by up to 4 hunters at once, and you are asked to confirm a scope of more than 8 areas. A scope of more than about 40 sections is timed per file. The hand-off uses audit-code's grammar: `interview <numbers>`, `file <numbers>`, both, or `none`. Filed candidates are triaged `enhancement` issues.

## 4.50.2

The agent module now lists every agent name shape once, in `AGENT_NAME_SHAPES`, read by both `agent_role_of` and the docs lint's agent-settings check. The lint reads the agent module once and reports a failed read instead of passing silently.

## 4.50.1

The Filed finding module now owns the finding category table: `audit file` checks `--category` and builds its usage line from it, and `category_label_ensure` reads its colours and descriptions from it, returning 1 for an unknown category. The dead hex-SHA guard on HEAD is gone from `audit file`, and the module's description names the filer checks it shares.

## 4.50.0

New `/orchestrator:audit-code [<direction>]` command and `orch-audit-code` skill: a read-only audit that checks a repo's source code, or a named area of it, for latent bugs, inefficiencies and architecture worth deepening. Fresh read-only `orch-code-auditor` subagents do the hunting, at most 4 at once. The ranked findings go into a self-contained HTML report, and the findings the user picks go to the planning interview, are filed as issues, or both.

`orch.sh audit file` now requires `--category bug|enhancement|documentation` and labels the issue with it, creating the label when it is missing. A new `auditor` agent-settings role covers both audits' hunters, and the audits run no `agent sync`, so they stay read-only on Junie (ADR-0060).

## 4.49.0

New `/orchestrator:audit-docs [<direction>]` command and `orch-audit-docs` skill: a read-only docs audit that checks a whole repo, or a named area of it, for documentation, comments and agent or skill instruction files that no longer match the code. Fresh `orch-doc-auditor` subagents do the hunting. The ranked findings go into a self-contained HTML report, and the findings the user picks go to the planning interview or are filed as issues. The new `orch.sh audit file` command files a finding as a `needs-triage` and `documentation` issue, or prints the number of an open issue that already has the same title.

The Standards reviewer gains a doc-agreement check: each review loop iteration and review pass reports any doc a change leaves disagreeing with the code, and a contradicted ADR is raised as a spec question. The planning interview names the docs a plan will make stale, and the spec template lists them under Docs to update.

## 4.48.3

A re-entry comment is no longer taken for a reply: `autopilot questions` lists a question that only a re-entry comment follows as pending, and `autopilot reply` posts the human's reply to it.

## 4.48.2

`orch.sh pr comments` and the issue trusted read now report a comment object that does not parse as "could not read the comments of ...: its comments did not parse", and `pr comments` reads through the shared `comments_rendered`, which with `comments_trusted` gains a leading `--exit 2` option.

## 4.48.1

Internal cleanup: `state_get_failed` is inlined into its one caller, `state_read`; behaviour is unchanged.

## 4.48.0

The orchestrator now closes an issue GitHub failed to auto-close after its PR merged into the default branch with `Closes #<issue>`. The autopilot watcher checks open `orch:done` issues on every tick, and `side-checkout prune` (`/orchestrator:finish`) checks each finished checkout's issue. Each closes the issue as completed, with a comment naming the PR, once the merge is at least 5 minutes old. Prune warns about an issue still open inside that grace period.

## 4.47.5

A sync's dropped-intent stop now says no reply is needed, that removing `needs-human` accepts the dropped intents, that a rejected one is restored on the branch first, and what follows by the `auto-sync` setting. How it works separates stops that ask a question from stops that only report.

## 4.47.4

A base sync whose conflict resolution finished no longer fails when the base moves meanwhile, and a base merge a failed sync left in progress is resumed instead of refused. `orch.sh branch sync --finish` records the merged tip as the base SHA and pushes without fetching; `branch sync` exits 3 for a pending merge of the base so the driver starts a resolver on it.

## 4.47.3

The Standing module's transition lists now name automatic re-entry (and the header the sync transitions), and the re-entry ask note is worded from its phase argument, unchanged for review.

## 4.47.2

Test-only: one shared `adapter_stood_in` helper replaces the hand-built stand-in adapters in the finding-triage, redo, issue and pr tests, and `partial` takes one optional stand-in definition and pins any whole `orch: ` message.

## 4.47.1

An unreadable side-checkout `state.json` is now reported plainly instead of leaking jq's parse error: `status` and `side-checkout list` say the state cannot be read, `side-checkout prune` and `finish` skip the checkout naming the unreadable file, `autopilot run` and the watcher's pickup give a plain reason, `doctor --flow` skips it quietly, and `suite-cost` reports its base commit unmeasured. The flow's state file path is also right for a repo rooted at `/`.

## 4.47.0

An autopilot review loop whose bounded stop asks nothing of the human - an unclean final iteration, an open blocking finding, a missing look, or a CI failure the change can fix - now re-enters on its own: it posts a re-entry comment with no @mention, keeps the issue at `orch:review` without `needs-human`, and the watcher starts the next loop. Stops that need a decision still ask, and so does the third bounded stop in a row. The new `orch.sh autopilot reenter` posts the re-entry, the new `orch.sh review ci-log` prints the failing Actions jobs' failed-step logs, and the next loop carries a failing CI into its first triage as a blocking finding. The flake rerun is now one per review loop rather than one per flow (ADR-0059).

## 4.46.5

The test suite's skip lines now print through the same labelled printer as FAIL lines, so a multi-line skip reason is indented on every line. The KILL-escalation check waits for its child through the bounded FIFO handshake instead of a /proc poll, and a redundant single-line print_fail case is dropped.

## 4.46.4

`finding-triage bundle --into` now says "no member was touched" when gh cannot read the bundle itself, and a member whose comments do not parse in the close loop is reported with that cause.

## 4.46.3

Rename the shared `@@` body-line escape hint constant to `AT_LINE_ESCAPE_HINT`; the hint text and error messages are unchanged.

The edit width hook's Bash path now drops its snapshot under one guard, with or without a cwd, and never runs `git -C ""` on an empty cwd. No behaviour change.

The resolver rebases onto the parent branch by its full ref, and the same-named-tag tests follow #2337's spec: the tag sits at a commit older than the start point, and the base-name fallback case lives in the same-named-tag section.

## 4.46.2

The autopilot container's step-1 environment refusals (`REPO`, `GH_TOKEN` and the Claude credential) now carry the `environment:` step label, like every other failure line.

## 4.46.1

The issue module's trusted comment readers now share one trust-filter step and one render step, and `issue fetch --json` no longer prints jq's own parse error before its `orch:` line for a comment object that does not parse.

## 4.46.0

Autopilot image: an `EXTRA_BUILD_COMMAND` build arg runs a shell command as root at image build, under bash with pipefail, for toolchains apt lacks (e.g. uv). Set it in `docker/.env` or `docker/.env.<name>`.

## 4.45.1

Renamed two test variables that shadowed tally helpers, keeping coding-standards rule 3.

## 4.45.0

The autopilot watcher now takes pickable issues by rank - sync requests first, then the review, implement and spec phases, oldest issue first within a rank - and lets a sync request take one of the sync slots (half the cap, rounded down) beyond the cap.

## 4.44.15

Tidy the leftovers of autopilot sync requests. A stop's failure message now names the `orch:limited` removal its label edit carried. The questions listing uses Standing's sync-request predicate, and pickup's sync refusals are written inline. The how-it-works guide's autopilot section now describes sync requests: the pickup rule, the sync stops, the `auto-sync` setting and the sync commands.

## 4.44.14

Refactor finding triage's comments and member reads onto one trusted-comments read and one state read per bundle member. A failed member close now reads "members not confirmed closed", a new bundle's failed member read says "no member was touched", and a closed member's unparseable comments name the issue.

## 4.44.13

The `@@` body-line escape hint is now one wording in both the breakdown draft and the spec review, and the `orch-to-tickets` writer doc names the two unescaped `@@` lines a ticket block accepts.

## 4.44.12

Fixed `pr draft`, `pr ready` and `review-pass begin` leaking jq's `parse error` text ahead of their refusal when state.json cannot be read; they now print only the `orch:` line. The tests now check the unreadable-state.json refusal and its busy form through one shared assertion each.

## 4.44.11

Suite-cost test handshakes now surface a partner-expiry message on the section's stderr and share one bounded-wait helper.

## 4.44.10

The edit guard now guards a repo whose toplevel is `/` like any other and names the repo-relative path in its denial. The root-prefix check is documented as covering `core.worktree`, one `hook_existing_ancestor` helper serves the guard and `hook_physical_path`, and the flow state file is recognised through `flow_state_file` alone.

## 4.44.9

Trimmed duplicate branch tests and renamed the start-point function `new_branch_start`.

## 4.44.8

The autopilot container entrypoint now also removes a reused clone's local `user.name` and `user.email`, and the local `orchestrator.model.<role>`/`orchestrator.effort.<role>` keys by reading git config directly instead of parsing `agent show`, so `docker/.env` always wins. Every failure line now names its own step.

## 4.44.7

Internal test-runner cleanup: one helper for the parallel runner's section FAIL, `print_fail` indents every line of a multi-line detail, one counts-file name, one `orch.sh tests` banner, and clearer names and header comments in `test_jobs.sh`.

Tidied the review rerun code and tests, with no behaviour change.

## 4.44.6

Fixed a tag named like a local branch taking the branch's place in `ticket merge`, the merged check behind `ticket-worktree remove` and `ticket close`, `branch retire`, `branch create` / `branch off` and `doctor --flow`: each now hands git the full `refs/heads/<name>`.

## 4.44.5

docs_lint's "no pipe into a quiet grep or head" rule now scans the test runners too, and every flagged site is converted, so a killed writer's "Broken pipe" can no longer fail a test section.

## 4.44.4

The gh test fake now reads a PR's head through one rule in all three reads: an absent head is forty zeros and an empty head stands for GitHub's null head.

## 4.44.3

The ticket module walks a parent's sub-issue listing in one place: `ticket_listing_has` is now a predicate over `ticket_listing_state`.

## 4.44.2

`orch.sh issue` now names each file op's flag in one place; usage and behaviour are unchanged.

## 4.44.1

The planning edit guard now takes the repo it polices from the edited file instead of the session's current directory, so `cd` into a nested repo, a side checkout, a ticket worktree or outside git no longer disarms it, and a side checkout's source is denied unless its own flow is active.

## 4.44.0

Autopilot can now sync a done flow's branch with its base. An `orch:sync` label on an open `orch:done` issue is a sync request. The watcher adds it when the issue's PR conflicts with its base, unless `orchestrator.autopilot.auto-sync` is false, and a human can add it by hand or with `orch.sh autopilot sync <issue>`. A tick picks the request up and runs orch-sync's new autopilot branch in the issue's side checkout. That branch merges the base, resolves any conflict, pushes and posts the Merge resolutions comment. The issue stays at `orch:done`, and the human is asked only when the sync is refused, fails, or drops an intent (#2325).

## 4.43.53

The review loop skill's CI section now says `state get flake_rerun_used` reads `false` while the flake rerun is unspent, not empty.

## 4.43.52

branch sync, branch off, branch create and side-checkout add now name origin's base branch as refs/remotes/origin/<base> and the local fallback as refs/heads/<base>, so a stray local branch origin/<base> or a tag of the base's name can no longer stand in for it.

## 4.43.51

The planning edit guard now also covers NotebookEdit and MultiEdit, so a notebook or multi-edit of repo source is denied during planning like a Write.

## 4.43.50

An unparseable `.orchestrator/state.json` no longer kills `orch.sh` with jq's parse error and status 5: `branch busy`, `init` and `branch off` report the checkout as busy (exit 3, with a doctor/abort remedy), and the commands that need the flow's state - `branch create`, `status`, `base set`, `spec fetch`, `spec-review begin`, `autopilot answer`, `suite-cost` and the rest - refuse with "state.json cannot be read - run orch.sh doctor --flow". `doctor --flow` still diagnoses the file, and `abort` archives it (#1929).

## 4.43.49

A parallel `orch_test.sh` run now fails any section that writes to stderr, naming the section and showing what it wrote, and the two sections that leaked (the marked-comment helper and the autopilot tick temp-file case) no longer do.

## 4.43.48

The test runners now fail a suite that ends without its `N passed, M failed` summary, even when it exits 0: all.sh and affected.sh report it as `died before its summary (exit 0)`, and a sequential `orch_test.sh` run (`ORCH_TEST_JOBS=1`) that stops early prints `the run reported no counts`, counts the miss as a failure, and exits 1 (#1939).

## 4.43.47

orch-spec-review's skill description is shortened to fit the Agent Skills 1024-character limit, and docs_lint now fails any skill whose frontmatter description is over it.

The test harness now fails when a test runner sourcing tally.sh is missing from all.sh's suite list, so a runner nothing starts can no longer pass the full verification and CI.

Re-running `finding-triage apply` after a failed relabel or close no longer posts its triage comment a second time: apply skips the post when an identical comment is already on the finding, and dies before posting when it cannot read the comments.

## 4.43.46

The autopilot container's entrypoint now removes the clone's local
`orchestrator.autopilot` config keys and each role's local agent-setting keys at
start, warning once per key, so `docker/.env` is the one source of truth; and
`autopilot show`'s output now reaches the container log on stderr.

The edit guard now denies Edit and Write of the flow state file and of files in side checkouts and ticket worktrees during planning, so a planning session can no longer disarm its own guard.

## 4.43.45

`orch.sh finding-triage bundle --into` is now an idempotent resume: a member already closed into the bundle is skipped, so the resume command printed after any member failure finishes the bundle. The failure message says "members not confirmed closed" where the close may have landed.

## 4.43.44

`branch off` and `branch create` fork from origin's freshly fetched base whenever origin answered, and die with git's message when that checkout fails, instead of silently forking from a stale local base.

## 4.43.43

The test runners now start jobs through one job pool helper, `test_jobs_job`, which owns the slot fd, and take their PASS/FAIL verdict from the failed parts alone: `report_verdict <runner>` decides from the recorded parts, and the reporters record their own.

## 4.43.42

A failed state write now always stops orch.sh with an `orch:` message. `phase advance` and `review ready` exit non-zero, print no boundary block or success line, and leave the recorded phase as it was, so re-running the command finishes the transition.

## 4.43.41

Fix `redo review` and `redo spec` closing the old draft PR without its redo note: the redo now closes the PR, with the note naming the retired `-redo-N` branch, before it retires the branch, because deleting an open PR's head branch makes GitHub close the PR itself and skip the comment.

## 4.43.40

`orch.sh review file` no longer takes `--pr` or `--sha`: it reads the flow's PR from state and asks GitHub for that PR's URL and remote head commit, so the review loop's closer has no URL or SHA to supply or guess.

## 4.43.39

`orch.sh review rerun` now reruns every distinct Actions run behind the failing checks `review ci` counts (required checks where any are reported, else all), instead of the first failing check of all checks. One helper owns which checks count.

## 4.43.38

A spec-review batch, a tickets file or a breakdown draft can now carry a content line that begins with `@@`: write it with a leading backslash (`\@@ note <text>`), and the parser removes one backslash. An unescaped `@@` grammar line out of place in a block dies naming the line and how to escape it, and a breakdown draft's ticket body no longer keeps a stray `@@` grammar line as text.

## 4.43.37

orch.sh now matches label names case-insensitively, as GitHub does, so a repo label in another casing (`Needs-Human`, `Orch:Running`, `Ready-For-Agent`, ...) counts as carried: the autopilot Standing read, `issue ready`/`triage`, `init --issue`, finding triage, the PR label checks and the Doctor no longer miss it. Existing labels keep their casing.

## 4.43.36

A hung test no longer hangs a verification run: each FIFO handshake in the test suite waits at most 60 s for its partner and names the side that never arrived, and the parallel test runner gives each section a deadline (`ORCH_TEST_SECTION_TIMEOUT`, default 600 s), past which it stops the section's process tree and reports `section '<title>' timed out`.

## 4.43.35

The autopilot container now refuses to reuse a clone whose origin is not `REPO` (or is unreadable), naming the two fixes, instead of silently watching the old repo.

## 4.43.34

The version-bump script, and so the PR's fragment lint, now refuses a changelog fragment whose prose holds a heading line, which would have split the release entry in CHANGELOG.md (#1927).

## 4.43.33

Internal cleanup of the spec review's uncited-finding check and its tests: one loop over the lens findings, duplicate test cases removed, test helpers reused, and `spec_review_item_unnamed` renamed `spec_review_item_resumed_as_recommended`. No behaviour changes.

## 4.43.32

`orch.sh pr fetch` now writes a PR body with LF line endings, and `orch.sh review-pass` reads the PR body through that same LF read.

## 4.43.31

`branch create`'s Discard rule now decides on the branch it is making, so a fresh run on a retired `-redo-<n>` branch refuses instead of discarding; one `work_to_discard` predicate defines the work to discard for both discard sites.

## 4.43.30

orch-review's CI section states how to run `review ci` before the flake rerun refers back to it.

## 4.43.29

A `## ` line inside a code fence is never a heading to the readers of named sections, so a record or handoff that quotes a heading no longer misleads `review terminal`, `review known-items`, `review-pass known-items`, `handoff validate`, `handoff section` or the `## Autopilot` block check.

## 4.43.28

`spec-review apply --tickets` now refuses, before any write, a ticket text item, edge item or `@@ closed` line that names an issue outside the spec issue's breakdown or a ticket in the wrong state.

## 4.43.27

`orch.sh issue comments` takes an optional `--with-spec-review` flag that keeps the spec review's changelog comments in the file, and `/orchestrator:questions` passes it, so its recommender sees what earlier spec-review rounds settled and declined.

## 4.43.26

`orch.sh review standards` no longer lists a root file or a crawled mention that is an in-repo symlink to a file outside the repo; such a path is treated as missing, as a declared one already was. Its mentions and declaration scanners now share one paragraph rule, and the Spec reviewer brief states the Standards reading rule on its own.

## 4.43.25

`orch.sh doctor --flow`'s remedy for a done flow whose PR is still a draft is now `orch.sh pr ready` on the flow's branch, which reads the PR's checks first, instead of the ungated `gh pr ready`. A failed check whose name holds a comma now reads whole in `pr ready`'s and `review ready`'s refusal. `ci_ready_gate` and `gh_die` share one `die_hinted` helper and its `die_opt_check` option rule in the common module, and the tests count and clear the gh fake's checks through `fake_checks_reads` and `fake_checks_clear`.

## 4.43.24

The spec review's `spec-review wait` and the review loop's `review ci` now run as long commands: in the foreground, still waited for when the host moves them to the background. A lens is judged missing only from the wait's own timeout, and a `review ci` the host kills is unreachable, a bounded stop. docs_lint covers orch-spec-review's skill.

## 4.43.23

Trim the test runner's section-filter tests: drop a duplicated parallel dead-branch case, share one planted scripts copy across the filter cases, and fold the dead-branch refusal's intermediate array into its message list.

## 4.43.22

`affected.sh` and `orch_test.sh` now share one section-title rule and one reader of `all.sh`'s suite list (`scripts/test/test_tree.sh`). `affected.sh` rejects an `all.sh` naming a suite with no file, prints its errors with an `affected.sh: ` prefix, and renames `mb`, `base` and `git_q`.

## 4.43.21

The stdin hook now denies an interpreter run with options only (`python3 -u`, `node --input-type=module`), which reads stdin and hangs, and still allows each interpreter's info options such as `python3 -V` and `node -v`. The Bash hooks' walker moved to its own module.

## 4.43.20

A spec review's paste guard now disarms on the human's next message as well as on `spec-review apply`, so a review that is abandoned, stops on a failure or is aborted no longer makes every later turn re-paste a stale view or refuses every later ask. A re-run `check` arms it again.

## 4.43.19

The six standalone test suites now end with a shared `tally_summary` from tally.sh, and the duplicated structural tally checks in the harness are gone.

## 4.43.18

A failed `autopilot answer` or handoff write no longer leaves a partly written file and is reported as a write failure, not a missing handoff; `trust_warn_issue` reads autopilot mode through `autopilot_active`; `issue_comments_render` is now `comments_render_trusted`; `trust_filter_prs` names its argument `<subject>`.

## 4.43.17

The planning edit guard now resolves the edited path through symlinks, so it denies source and records edits made through a symlinked repo path instead of allowing them.

## 4.43.16

Pin the `exclude_line` empty-file test to the exact bytes in one assertion.

## 4.43.15

`orch.sh redo review` now refuses while a ticket worktree is left under the checkout, as `redo spec` does. The busy-signal descriptions carry the redo exemption, and the redo and branch tests share a `branch_presence` helper.

## 4.43.14

Fixed an autopilot spec round whose fundamental item could not be applied after the human replied: the first run now only holds the fundamental items back, and the resumed run applies the whole batch in batch order and posts the one changelog.

## 4.43.13

Share the test harness's job-slot hold, release, notice wait and quota file helpers between its job pool and affected.sh sections.

## 4.43.12

The docs lint checks that the stdin and Run a long command rows mark Junie Unverified through one named rule, `scan_row_unverified`, which reads only the Junie CLI cell and is listed in the lint header.

## 4.43.11

`orch.sh issue fetch` now writes an issue body with its carriage returns removed, so a spec last edited in the GitHub web UI reaches the spec review as LF lines and its multi-line anchors match.

## 4.43.10

Simplify the harness's gh op placement check to state its capture-and-append step once, in a loop over its (ops, owners) pairs.

## 4.43.9

An autopilot spec review round held for a fundamental item now rebases each ticket's fetched copy on the ticket as the hold published it, refetching a ticket a block or unblock edit touched, so the resumed run's ticket edits and `check --tickets` build on the published tickets instead of overwriting the hold's edits. The hold also keeps its ticket lines in `held-tickets.md` beside `fundamental.md`, so the round's one changelog reports both runs' ticket outcomes.

## 4.43.8

`spec-review check` and `spec-review apply` now refuse a batch that leaves a finding of a lens that ran uncited, naming every uncited finding, so no finding is dropped silently.

## 4.43.7

`branch create` no longer discards a human's uncommitted work on a branch that is not the flow's: on any other branch a clean tree goes on, and a dirty tree or a merge or rebase in progress is refused with nothing discarded.

## 4.43.6

The orchestrator now ends an unterminated last line of the shared git exclude file before it appends, and doctor's remedy for missing exclude lines does the same, so a user's last pattern is no longer glued to the first added line.

## 4.43.5

`orch.sh pr ready` and `orch.sh review ready` now read the PR's required checks before marking it ready: they refuse over a failed check or checks GitHub cannot report, and note on stderr when checks are still pending. The implementer, fixer and resolver agents call a local failure flaky only after its section has been rerun alone at least 3 times and passed every time.

## 4.43.4

A new PreToolUse Bash hook, `hook-bash-poll.sh`, denies a plugin subagent's or autopilot session's Bash call holding an unquoted `pgrep` or `pkill` word, under every permission mode, and tells the agent to rerun the long command in the foreground instead. The stdin hook's command walker now takes a per-part test, shared by both hooks.

## 4.43.3

`scripts/test/all.sh` and `scripts/test/affected.sh` now end every run that reaches their report on one verdict line - `all.sh: PASS (<n> parts)` or `all.sh: FAIL (<part>, ...)`, and the same for `affected.sh` - naming each failed suite, `shellcheck`, or `temp files`, so a `tail` of the output can no longer show a pass when the run failed. The report code both runners shared now lives once, in `scripts/test/report.sh`.

## 4.43.2

`ORCH_TEST_ONLY` now matches section titles ignoring case, and refuses a pattern with a top-level alternative that matches no section, naming each such branch, instead of silently running only the others.

## 4.43.1

`suite-cost check` starts no base or confirming run while another suite-cost run is in progress in the clone, and answers `unmeasured` at once instead of spending a run that would be thrown away.

## 4.43.0

Set the test job pool's share of the usable CPUs with `ORCH_TEST_POOL_PERCENT` (any positive integer, above 100 included). The default share rises from half to 75%, a run with `ORCH_TEST_JOBS` unset runs as many jobs as the pool holds, and every runner refuses an invalid value. `CI` ignores the setting.

A test suite sent INT or TERM now stops every process it started, a nested run inside a command substitution included, before it removes its temp root, so nothing left running can recreate it. That race made the temp-root and `hooks_test.sh` TERM tests flaky under load.

## 4.42.4

Fix: one rule now decides which GitHub host gh targets for the repo, so a github.com origin pins `GH_HOST=github.com` even when the user exports another `GH_HOST`, and the gh guard, doctor's GitHub probe and `repo show --host` agree on it.

## 4.42.3

Every site that runs a verification command now says to run it in the foreground and wait for it, never to background it and sleep, poll or kill it. The host capabilities table gains a **Run a long command** row.

## 4.42.2

The plugin now states its own release-record rule: a ticket subagent never touches the repo's per-PR versioning change (a changelog fragment, a CHANGELOG entry, a version bump) on a breakdown of more than one ticket and writes it on a collapsed one, the driver loop's driver writes it before the combined branch's verification, and the fixer touches it only to fix a finding that names it.

## 4.42.1

A review loop files a pattern finding's deferred sites as one issue, not one per site: the fixer and the driver record them as one Waiting-to-be-filed bullet with a `Sites:` list, the closer files it once, and the reviewers hold back a finding at any listed site.

## 4.42.0

A repo can now declare its coding standards list in its root agent file: a `Standards:` paragraph of backticked entries, each a path or a `path#Heading` that names one section. When a declaration is present, `orch.sh review standards` prints exactly those entries in place of the two-hop crawl, and an entry that names a missing file, a missing heading or an ambiguous heading fails with an `orch:` message. Both reviewers read every declared entry, and read a section entry as that section only. Backticks are now paired per paragraph, so a code span that wraps a line break no longer drops the paths after it. This is how `docs/agents/cli-conventions.md` was going missing. This repo declares CONTRIBUTING's Develop section, `docs/agents/cli-conventions.md` and `docs/agents/coding-standards.md`, so its list drops from 26 documents to those three.

## 4.41.0

A new `PreToolUse` hook on `Bash`, `hook-bash-stdin.sh`, stops a stray stdin read from hanging a plugin subagent or an autopilot session. Under `bypassPermissions` it closes the command's stdin with an `exec </dev/null` prefix. In any other permission mode it denies a plain `cat`, `read`, `python`/`python3`/`node` with no script, or `bash -s`/`sh -s`, and says how to supply the input. A human's own session is left alone. Every plugin agent that runs Bash now has a Stdin instruction, and `docs/host-capabilities.md` records the capability, with Junie marked unverified.

## 4.40.0

A repo can name a cheaper `Ticket verification:` beside its `Full verification:` in its instructions. Ticket subagents, fixers, resolvers and review pass sessions run the ticket verification, and driver loop step f runs the full verification once per branch, through `suite-cost run`. A repo that names none keeps today's behaviour. Every test runner under one home directory now draws its parallel jobs from a shared job pool sized to half the usable CPUs, so concurrent runs queue instead of oversubscribing the machine; CI bypasses it. This repo gains `scripts/test/affected.sh` as its ticket verification, and docs_lint checks that CLAUDE.md names both commands.

## 4.39.5

An autopilot phase session is told it is headless and no longer offered `AskUserQuestion`; `autopilot run` records the plan's Budget for a first-loop review, the review skill's autopilot budget step stands apart from its interactive question, and a failure stop quotes the session's final reply.

## 4.39.4

PR lookups now ignore pull requests from forks. A stranger's fork PR from a branch named like a flow's or a quick implementation's, or one whose body opens with `Closes #N`, is no longer taken as the plugin's own PR: `pr fetch`, `pr update`, `pr comment`, `pr comments`, `pr draft`, `pr ready` and the review pass act only on the same-repo PR, `pr read` skips fork PRs, `pr release` no longer counts a fork PR as an open release PR, and the finished sweep no longer counts a merged fork PR as proof that a side checkout is finished. When any fork PR is dropped, orch.sh prints `orch: ignored N PR(s) from forks for <branch>` on stderr.

## 4.39.3

`orch.sh redo spec` now retires the implement attempt, as `redo review` does: it renames the flow's branch aside to its `-redo-<n>` name, closes its PR with the redo comment, bumps `redo_count`, and clears `branch`, `pr` and `base_sha`. The redone implement phase therefore starts a fresh branch and PR, instead of reusing the old commits or hitting a busy-checkout refusal after `--new-issue`. A branch retired by a redo no longer counts as a busy checkout. `redo spec` also refuses up front while ticket worktrees are left under the checkout, listing each one's remove command.

## 4.39.2

The planning hook now sends only the state-dependent part of its message, well under Claude Code's 10 KB limit for hook context, so the closing rules are no longer cut to a 2 KB preview. The fixed closing rules moved into a new `## Closing` section of the orch-interview skill, which the grilling entry points and Junie's plan-confirmed prompt are pointed at by absolute path.

## 4.39.1

Doctor's GitHub check now asks gh only about the active account on the repo's host, so a stale second account or an unused host no longer makes it report "gh is not authenticated". When that account really is unauthenticated, the FAIL line and its remedy name the host.

## 4.39.0

orch.sh now reads only trusted comments: a comment counts only when its author is the repo's owner, a member or a collaborator. Comments from anyone else are dropped from every issue and PR comment read before any handoff, question, stop or ruling is read from them, and one `orch: ignored N comment(s) from untrusted authors` line says how many. Autopilot pickup refuses an untrusted issue, one whose title or body was last written by someone without that role. `issue fetch` and `init --issue` warn on such an issue in an attended session. ADR-0057 records the rule.

## 4.38.58

A test assertion made inside a `( ... )` subshell now counts in its suite's summary and exit status, so CI no longer passes over its failure. All seven suites share one assertion tally, `scripts/test/tally.sh`, kept in a file. all.sh also fails any suite whose output has a FAIL line, even when the suite exited 0.

## 4.38.57

The test runners now clear git's repo-local and identity variables, so a suite started from a git hook in a linked worktree no longer writes to the developer's repository.

## 4.38.56

The finished sweep keeps a side checkout whose local branch holds commits past its merged pull request's head, instead of deleting the branch and losing them; `doctor` no longer calls such a side checkout finished.

## 4.38.55

Archiving a flow now leaves the autopilot watcher's records (`autopilot/`), breakdown save points (`breakdown/`) and saved ticket reports (`reports/`) in place, and a test makes any unclassified top-level `.orchestrator/` entry a suite failure. Copies a past archive already took stay in that archive.

## 4.38.54

Internal refactor: autopilot and handoff share one exit-1 "read the issue's comments, or die" pair in the Issue timeline module; messages and exit codes are unchanged.

## 4.38.53

Reword the test harness placement check: its awk variables now match the names it checks, and the Marked comment prelude rule points at the Issue timeline's queries.

## 4.38.52

In an autopilot flow, `handoff path` and `doctor --flow` now read the issue's comments once however many handoffs are due. When the comments cannot be read, `doctor --flow` reports one failed check with gh's reason instead of a missing finding per handoff.

## 4.38.51

Internal refactor of the Issue timeline module: its question, stop and handoff queries report through named results instead of printed records. No change to any command output.

## 4.38.50

Internal rename of two misleading locals in the Doctor's module; no change in behaviour.

## 4.38.49

Pickup words its redo refusal from the Standing module's redo pair table, and its captured steps word a temp-file failure the same way: `capture_err` and `capture` now say whether the temp file was for the command's stderr or stdout.

## 4.38.48

Internal refactor of the Liveness module: its directory wrappers are dropped and the record writer is renamed, with no behaviour change.

## 4.38.47

Autopilot: one Issue timeline module now reads an issue's comment history once and answers its newest question comment and whether a comment follows it, its latest stop, a phase's limit stops in a row, and its live handoffs. `autopilot answer`, `reply` and `questions`, Standing's limit stop, `handoff fetch` and the redo retire ask it instead of decoding the Marked comment readers' exit codes, a redo retiring several handoffs reads the comments once, and only the Marked comment module and the timeline use the marker prelude. No behaviour change.

## 4.38.46

Handoffs go through one Handoff store with two adapters, a file adapter and a comment adapter, chosen in one place: phase advance, review, redo, doctor and `handoff path` call store operations (`path`, `locate`, `read`, `siblings`, `retire`) and no longer branch on autopilot. `handoff_resolve` is now `handoff_locate`. Redo retires its stale handoffs with one early call, before any state moves, in both modes, so a redo that dies partway leaves the phase unchanged and a re-run finishes it; interactive retired handoffs still land in the same `pre-redo-<n>` and `pre-redo-spec-<stamp>` folders. Doctor's flow handoff check asks the store for its findings. One contract test suite runs against each adapter in place of the duplicated autopilot sections. Every `orch:` message is unchanged.

## 4.38.45

Move autopilot's local session liveness - the run and tick records, their `<pid> <start-time>` format, the watch pidfile and the session log names - into one internal module, so the tick, `autopilot run`, the watch and doctor all ask the same rule. `orch.sh doctor` now warns when a claim of this host has lost its process, with `orch.sh autopilot tick` as the remedy, and its warning for another host's day-old claim tells you to run the tick on that host instead of naming the claim ref.

## 4.38.44

Autopilot: one Session end operation now applies the whole consequence of a phase session's end (the held rule, one pause-store write with the later of the early and limit pauses, and the released note, limit stop or failure stop). A failed limit-file write on a session with both pauses is now noted once per session, not once per pause.

## 4.38.43

Autopilot Pickup is one operation: each step returns its failure reason through `PICKUP_REASON` instead of the runner reading the first line of its stderr, so a helper's diagnostic no longer changes a stop comment's wording and reaches the tick's stderr instead. One `standing_stop` ends a failed or refused Pickup, a step that fails silently now reads "the step gave no reason", and `standing_begin` sets `STANDING_REASON` rather than printing. The phase-redo rule is `standing_redo_phase` in the Standing module, shared by Pickup and doctor, whose phase-label remedy now names the redo the watcher will run or says to relabel. GLOSSARY gains a **Pickup** entry.

## 4.38.42

Fix the autopilot container crash-looping with `another autopilot watch (pid 1) is already running` after a restart. Autopilot's pidfiles now record each process's start time beside its pid, so a pid reused in a restarted container - the watcher's own pid 1 included - no longer reads as the old process; old bare-pid files count as stale. Stale-claim cleanup and `autopilot-up.sh`'s busy probe check the same records, and the watcher now stops its running tick at once on INT or TERM.

## 4.38.41

Narrowed the Standing module's interface: standing_begin takes no phase, standing_resume no mode, the two label-accessor wrappers are gone, and standing_read no longer has --quiet. No change to any orch.sh message, exit code or label write.

## 4.38.40

Autopilot pickup's step runner has one signature and one stop wording, and the recorded-phase read's error is now its stop reason. A failed temp file is no longer reported as another command's failure: the runner, `capture_err` and `capture` check `mktemp`, and so does every other `mktemp` in orch.sh's modules.

## 4.38.39

Tidy the limit pause code: the session-end classifier takes caller-named outputs, the pause store sits together, and the autopilot tests lose a duplicate run and opaque names.

## 4.38.38

The Marked comment module now owns every marker text and comment/info pairing: one kind registry builds the writer and the reader, a new `marked_comment_texts` reader replaces the review pass's own `Spec ruling:` stripping, and the callback filter is gone. Behaviour is unchanged.

## 4.38.37

A ticket worktree teardown now deletes only the ticket's own branch, `<current branch>--t<n>`, never a branch the worktree has checked out; `ticket reclaim` tears each ticket down in one call, and the teardown parses its flags strictly.

## 4.38.36

`orch.sh autopilot answer` decides "no reply yet" through the marked-comment helper `marked_comment_follows`, with no sentinel string; its behaviour is unchanged.

## 4.38.35

Reorder the `pr publish` entry of `orch.sh help` so its purpose clause stays with the sentence it belongs to and its refusal sentence comes last.

## 4.38.34

handoff_comment_fetch keeps one meaning per status variable, with no change in behaviour.

## 4.38.33

`orch.sh side-checkout prune` (and the `/orchestrator:finish` sweep) no longer doubles the `orch: ` prefix when it cannot archive a flow: each warning, for the main checkout or a side checkout, now reads as one message with one prefix, still one line per checkout. The CLI callers' archive failure (`side-checkout remove`, `archive`) is now relayed through `die` rather than printed by hand, its text unchanged.

## 4.38.32

Name the "does this branch record a base" check once, as `branch_records_base`, and use it in `branch sync` and the busy-checkout check. No change users can see.

## 4.38.31

An autopilot flow's issue Standing (its phase label, `orch:running`, `needs-human`, `orch:limited` and its claim) is now owned by one new module, `scripts/orch/standing.sh`, behind a fixed set of transitions (start, claim, begin, finish, pause, ask, stop, limit-stop, resume), one read, and parsed claim lookups. The watcher's pickup runs its steps through one step runner, doctor's two phase-label checks share one helper, and the GitHub adapter's claim create now takes the host as an argument. The autopilot tests seed state only through the gh fake's helpers. No `orch.sh` verb, comment wording, label, write order or claim format changes. `GLOSSARY.md` gains **Standing**.

## 4.38.30

The autopilot module now decides how a phase session ended in one function, `autopilot_session_end`, which reads the session log and whether the claim is still held and sets the outcome (`released`, `limited` or `failure`), the reset, the early-pause reset and the limit pause. The limit file is reached only through `autopilot_pause_extend` and `autopilot_pause_until`, and `autopilot_run` keeps only launching, the claim check, recording the pause and dispatching. The log parsing, the pause store and the third-stop-in-a-row count are now tested by direct calls, with one end-to-end tracer per path. No behaviour changes.

## 4.38.29

A flow's implement phase now decides whether a ticket breakdown is collapsed from `orch.sh ticket exists`, not from the spec handoff, so it can no longer build only the spec issue and skip every ticket of a broken-down spec. `02-spec.md` no longer carries a `## Ticket breakdown` section; an older handoff that still has one keeps validating. `phase advance` out of implement, `pr open` and `pr publish` now refuse while the spec issue has any open sub-issue, naming each one, and refuse when GitHub cannot be read. To drop a ticket on purpose, close it with `orch.sh ticket close <n> --unmerged`. ADR-0012 gains an amendment note.

## 4.38.28

Refusal and failure stop comments now open with a hidden marker line (`<!-- orch:refusal <phase> -->`, `<!-- orch:failure <phase> -->`) above their unchanged prose, so their wording can change without breaking a reader; stop comments posted before this change are still recognised. Reading and writing orch.sh's marked comments - question, limit stop, handoff, refusal, failure, spec review changelog and Spec ruling - now lives in one concept module, `marked-comment`, which owns the marker grammar and CR handling.

## 4.38.27

Give each checkout kind one teardown in its own module: `side_checkout_archive_and_remove` and `side_checkout_remove_worktree` for a side checkout, with the refusal policy as a parameter, and `ticket_worktree_teardown` for a ticket worktree, shared by `ticket-worktree remove` and ticket reclaim. The Checkout module now owns every query over the checkout walk, `branch_checkout` and `checkouts_main` among them, and spells the "could not read the checkouts" failure once. A refused side-checkout removal now prints one message wherever it happens, and `side-checkout add` and `side-checkout remove` now die when `git worktree list` fails.

## 4.38.26

Branch names and the orchestrator-* git config keys now live in one place, with one verdict on whether a branch is plugin-made, so the sync, busy-checkout, reclaim and discard guards share one rule. No behaviour changes.

## 4.38.25

Internal refactor: the handoff module now owns the interactive/autopilot choice when a handoff is read, so `phase advance`, `review known-items`, `doctor --flow` and `handoff path` share one lookup. The only visible changes are wording: the interactive missing-handoff message in `review known-items` and `phase advance`, and `phase advance`'s invalid-handoff message in both modes.

## 4.38.24

Name the merge-in-progress check once as `merge_in_progress`, beside `rebase_in_progress`, and route every inline `MERGE_HEAD` check through it; trim duplicated test cases and share the in-progress fixtures' setup. Behaviour is unchanged.

## 4.38.23

The agent noun now reads its hosts and kinds from the host table at every site, so adding a host is a table entry. Output is unchanged.

## 4.38.22

`review resume` now refuses unless the checked-out branch is the flow's recorded branch (sharing `require_flow_branch` with `ticket reclaim`), so a stray resume no longer resets another branch's work or clears the flow's reviewer reports.

## 4.38.21

Readability nits in the autopilot module: the shared comment-reading jq definitions carry their own question prefix, the needs-human guard is now autopilot_require_human_label, and autopilot_pickup's comment says what limited does.

## 4.38.20

Rename the breakdown numbers-file helper `ticket_record` to `breakdown_record` and inline the one-statement `ticket_link_write`; behaviour is unchanged.

## 4.38.19

`ticket reclaim` now refuses, discarding nothing, unless the current branch is the recovered run's own: the active flow's recorded branch for its issue, or a `branch off`-made `quick/<issue>-<slug>` branch when no flow is active.

## 4.38.18

A usage-limit stop with no known reset now says the session gave no reset time: the limit stop comment names the one-hour fallback pause the watcher wrote, and the failure text of an unretried limit stop says no reset time was given.

## 4.38.17

The spec review's save-answer loop spells its file-option set once, and the apply --resume tests cover all three file options.

## 4.38.16

The turn-final-reply procedure and the unattended-printout rule now live once in `docs/turn-final-reply.md`, and every site that asks such a question or prints such a block points at it. The Unattended rewrite test-seams printout and the spec phase rewrite decision line no longer end the turn, an autopilot flow's unattended spec phase is credited to ADR-0052, and the glossary gains **Turn-final reply**.

## 4.38.15

The paste guard no longer blocks the end of an unattended run: an apply wins within its own tool call, and `spec-review check --unattended` ends its pass line without the turn-final nudge, so it never arms the guard.

## 4.38.14

A killed `scripts/test/all.sh` now stops its suites and shellcheck processes before it removes their temp directory, and the docs lint suite runs outside the checkout and refuses any fixture path that is not one of its own fixtures. A test run can no longer commit into, or switch the branch of, the checkout it runs from.

## 4.38.13

The exclude-file, `branch busy` and `branch create` messages that list paths now join them with the shared `list_join` helper; their wording is unchanged.

## 4.38.12

The paste guard passes the armed view.md to its refusal instruction explicitly, allows on an unknown mode, and names "the question" generically so the ticket view is no longer called the batch question.

## 4.38.11

Rename four misleading locals in the doctor and autopilot modules and share the joined phase-labels loop of the two doctor label checks in one helper; no output changes.

## 4.38.10

The PR body check and the ticket scanners (`ticket exists`, `ticket retire`,
`ticket block`, `ticket unblock`) now share one markdown code-fence rule. An
indented fence, or a fence line of the other character or a shorter run inside
an open fence, no longer confuses the ticket commands about whether a
`## Ticket` or `## Blocked by` line is inside a fence. The PR body's required
headings now have one source in the pr module, and the test helper
`origin_branch_state` moved into the shared test setup.

## 4.38.9

The suite-cost module was cleaned up with no change in behaviour, except one warning: a confirming run that another suite-cost run overlapped now ends its warning `- the growth is unconfirmed`, where it ended `- contention left the growth unconfirmed`.

## 4.38.8

Spell `review file`'s location as `--location <<file>:<line>|suite>` in its usage line, the help text, the CLI conventions doc and the closer brief, and derive the review axes, their usage and unknown-axis message, and each axis's starting category from one axis table.

## 4.38.7

A handoff comment that fails to post now reports the gh reason and leaves no temp file; `review known-items` resolves its handoffs through the shared resolver, a failed comments read now shows its gh reason, and one helper owns the "has no handoff comment" message.

## 4.38.6

A standards path containing a comma is now listed whole on the reviewers' Standards line.

## 4.38.5

Rename and reshape five spots in the spec review's module so each name says what it holds or does; no command's output, files or exit status change.

## 4.38.4

A failed write to the clone's git exclude file now dies with one `orch: ` message naming the missing lines and the file, whichever command wrote it, and the confusable `exclude_lines` helper is gone.

## 4.38.3

The spec module writes its `spec-paused` and round markers through one helper, so a failed write of either reads `orch: cannot write <path>` with no raw shell error.

## 4.38.2

A phase or lens name made of two adjacent list words is now refused: `orch.sh doctor` fails a `state.json` phase such as `spec implement`, and the phase writer, autopilot's phase argument and the spec review's lens check refuse it. Space-list membership now has one primitive, `word_listed`.

## 4.38.1

Refactored the agent module and doctor with no change to behaviour: the plugin root is worked out once, a role's Junie setting is read by one helper, two locals are renamed, and the sync plan returns its lists in one encoding.

## 4.38.0

An autopilot session cut off by a Claude Code usage limit is now waited out instead of handed to the human: its issue is labelled `orch:limited` in place of `needs-human`, and a tick once the limit pause has passed picks its phase up again. A phase cut off three times in a row falls back to `needs-human`. The headless session now runs with `--output-format stream-json --verbose`, and the reset time comes from its `rate_limit_event`, with the limit message as fallback; a session that ends with five-hour usage at 90% or more pauses pickup until that window resets. Every other failure still waits on the human.

## 4.37.0

A flow phase that dies partway - a usage limit, a crash, a killed process - now restarts safely, interactive and autopilot alike: it finishes from its save points and discards what the dead session left uncommitted or unreported. The new `breakdown publish` and `breakdown state` finish a half-published ticket breakdown, `spec-review apply --resume` reruns a round cut off inside `apply` without a second changelog, `branch create` accepts the flow's own branch, `pr open` updates the flow's open PR, `ticket report save`/`show` keep each ticket's report, `ticket reclaim` recovers leftover ticket worktrees, and `review resume` reruns an interrupted review iteration without spending budget. Every ticket now builds in its own ticket worktree, the collapsed and one-at-a-time paths included. Uncommitted changes on the flow's branch in an interactive flow's main checkout are refused with the discard command named, never thrown away.

## 4.36.1

An autopilot review loop that re-enters after a bounded stop now sizes its budget from what the previous loop left, instead of re-running the whole planned budget, and reads the human's reply after every stop. `orch.sh autopilot answer` now exits 2, not 1, on a failure other than no reply yet.

## 4.36.0

New `scripts/autopilot-up.sh` creates or rebuilds every autopilot compose project (`docker/.env` and each `docker/.env.<name>`), which is how a plugin update reaches autopilot. It skips a project whose container is mid-phase unless `--force`, and `--fresh` also refreshes Claude Code. A container now keeps its claim identity in its repo volume (`ORCH_HOST_ID`), so a phase killed by a recreate is cleaned up as a failure stop instead of leaving its issue claimed forever.

## 4.35.1

The `02-spec` handoff no longer copies the spec review changelog or the seams, which the spec issue already holds (ADR-0053).

## 4.35.0

`/orchestrator:questions` gathers every autopilot flow's pending questions in the repo, puts each issue's questions to you with a second recommendation beside the session's, posts your reply and lifts `needs-human` (#1571). Afterwards it offers to retry stopped phases and to lift the label on issues already replied to. New verbs back it: `orch.sh autopilot questions` lists each `needs-human` issue as a question, a reply or a stop; `autopilot reply <issue> <file>` posts the reply and removes `needs-human`; `autopilot resume <issue>` removes the label alone. `orch.sh pr read <issue> <file>` reads the body and diff of the open PR that closes or refers to the issue. `GLOSSARY.md` gains the **Pending question** entry.

## 4.34.1

The test suite now passes inside the autopilot container. The lens bench's jq,
two tests' awk checks and the ticket-merge test no longer rely on jq 1.7+, awk
interval expressions or git's newer error wording, so they pass on the image's
jq 1.6, mawk and git 2.39. The orch.sh suite clears every inherited `ORCH_*`
variable but `ORCH_TEST_*` at start, so a run from an autopilot session no
longer fails on its `ORCH_AUTOPILOT` and `ORCH_MODEL_*`. CI gains a job that
runs the whole suite inside the autopilot image.

## 4.34.0

The test suite no longer sizes itself to the whole machine. `orch_test.sh`'s
default `ORCH_TEST_JOBS` is now half the usable CPUs, at least 1 - the online
cores, lowered to a cgroup v2 `cpu.max` quota when one is set - and the full
count under `CI`. `all.sh` runs at most that many shellcheck processes at once
instead of one per file all at once, and rejects an invalid `ORCH_TEST_JOBS`
before starting anything. Both runners lower their own priority to niceness 10
outside CI. The autopilot container takes a new optional `ORCH_CPUS` in its env
file, which limits the container's CPU for any repo's tests; unset means no
limit.

## 4.33.0

The autopilot container now sets which models autopilot runs on from its env
file. `ORCH_MODEL` and `ORCH_EFFORT` set the headless phase session's model
and effort (the new `orchestrator.autopilot.model` and `.effort` keys, passed
to `claude -p` as `--model` and `--effort`). `ORCH_MODEL_<ROLE>` and
`ORCH_EFFORT_<ROLE>` set each role's agent setting; a role left unset inherits
the phase session's. An unset variable now clears its key, `ORCH_CAP`,
`ORCH_HANDLE`, `ORCH_ROUNDS` and `ORCH_BUDGET` included, and a bad value stops
the container at startup. New: `orch.sh agent roles`. `agent clear` now fails
naming the key when git cannot clear it, rather than passing silently.

## 4.32.12

The autopilot watcher now names a picked-up flow's slug and branch from the issue title alone, shortened to whole words of at most 40 characters, instead of repeating the issue number and using the whole title.

## 4.32.11

An autopilot phase session now waits up to 2 hours, not print mode's default 10 minutes, for its background ticket subagents, so a long build is no longer stopped mid-run.

## 4.32.10

The agent module reads one host table in place of its repeated host and kind switches, builds a role's line and the clear remedy in one helper each, and parses --host in one place, so agent clear and agent get refuse a missing or unknown --host value with the same messages as agent set. The agent set help entry no longer lists the roles, models and efforts.

## 4.32.9

Document `EXTRA_APT_PACKAGES` in the autopilot container's env file and give a second compose project's command `--env-file` and `--build`, so its image is built from its own env file.

## 4.32.8

Pin shell scripts to LF line endings with a `.gitattributes`, so the
autopilot container no longer fails with `/usr/bin/env: 'bash\r'` when
built from a Windows checkout.

## 4.32.7

The repo now has one line width: 80 columns, stated in CONTRIBUTING and checked by the new `scan_line_width` rule in `docs_lint.sh`, over the Markdown under `skills/`, `agents/`, `commands/` and `docs/`, the root README, CONTRIBUTING, GLOSSARY and CLAUDE.md, and whole-line shell comments under `scripts/`. Tables, fences, frontmatter, URLs, shellcheck directives, heredoc bodies and unbreakable tokens are exempt. The covered tree is reflowed to fit, and the Standards reviewer no longer raises line width as a finding.

## 4.32.6

`changelog.d/` survives a release: a tracked `changelog.d/.gitkeep` keeps it, which `scripts/version-bump.sh` never refuses, reads or deletes, and it no longer removes the directory (#1522). CLAUDE.md's Versioning section and CONTRIBUTING name who writes the fragment and what it is named - the PR's issue, in a flow the spec issue, never a ticket - and `docs_lint.sh`'s fragment rule flags a fragment named for a sub-issue, naming its parent, and a changed or deleted `.gitkeep`.

## 4.32.5

Outside a git checkout, orch.sh's error now names the checkout the caller came from (its `OLDPWD`), or else says to `cd` into the repo's checkout, and warns that a `mktemp` path is for files, not the working directory. The issue-tracker doc says never to `cd` into a `mktemp` path.

## 4.32.4

Reviewers no longer probe for standards documents that may not exist. `orch.sh review standards` resolves them mechanically - root `CLAUDE.md` and `AGENTS.md`, or with neither `CODING_STANDARDS.md` and `CONTRIBUTING.md`, then the `.md` paths they mention, two hops, only paths that exist - and the review loop and the review pass hand that one `Standards:` line to both reviewers as a seventh prompt variable (#1521).

Spec-review lens prompts are printed by the new `orch.sh spec-review prompt <dir> <lens>`, which names every input path that exists and prints `none` for the rest, so lens subagents no longer probe for round files that are not there (#1521).

## 4.32.3

A pattern finding now lists every site of its pattern: both reviewers grep for every site and report them in its `Sites:`, the review loop hands the site list to the fixer, and the fixer and the review pass fix or defer every site, grep once more before committing, and never delete or weaken an assertion or fixture the spec names. `GLOSSARY.md` gains the **Pattern finding** entry.

## 4.32.2

`suite-cost check` now takes its baseline only from clean records on the base commit itself, never an ancestor's, and measures a base commit with no record, so a `grew` verdict reflects the branch's own growth. A verdict it confirmed is stored and reused while the clean head, base commit, command and thresholds are unchanged, so an unchanged tree is not measured again.

## 4.32.1

Speed up doctor and the agent commands by reading the agent settings' git config once per scope per process.

## 4.32.0

Autopilot phase sessions start lean: a tool allowlist, no bundled skills or built-in plugin-authoring plugin, no MCP servers, no Explore or Plan agents, and the container turns off nonessential traffic and file checkpointing.

## 4.31.0

Run the autopilot watcher in a Docker container isolated from the host: `docker/` ships a Dockerfile, compose project and example env file, and how-it-works documents the container and a host alternative (systemd or cron calling `orch.sh autopilot tick`).

## 4.30.1

Document the autopilot flow in the README and docs/how-it-works.md.

## 4.30.0

Add the autopilot flow, a fourth route at the planning close on Claude Code: a watcher, `orch.sh autopilot watch` (or a scheduler calling `autopilot tick`), starts each phase as a headless `claude -p` session in the issue's side checkout, up to a per-repo cap. The flow's phase lives in a label on its issue (`orch:spec`, `orch:implement`, `orch:review`, `orch:done`), each session claims its issue through a git ref under `refs/orch/claims`, and its handoffs are tagged issue comments (`handoff post`, `handoff fetch`). The human is reached only through an issue comment that @mentions them and the `needs-human` label: a fundamental spec-review item, a review-loop bounded stop or spec question (`autopilot ask`, `autopilot answer`), or a failed session, which is never retried. A session that stops on Claude Code's usage limit pauses new pickups until the reset time. Relabelling an issue one phase back drives `redo`. `autopilot start` hands a planned issue to the watcher, `autopilot show` prints the settings, and `doctor` flags a label that disagrees with the recorded phase and other hosts' old claims. ADR-0052 records the design, amending ADR-0034, ADR-0041 and ADR-0050; the glossary gains the autopilot terms.

## 4.29.0

On Junie, the agent setting is chosen with `--host junie` on `orch.sh agent set|clear|get`, which store a per-role Junie model and effort beside the Claude Code ones, and `agent show` lists both hosts' settings. The setting is carried to Junie in generated, git-excluded copies of the plugin's agents that the new `orch.sh agent sync` writes. `orch.sh doctor` checks those copies, shows what each `orch-*` agent ran on in the last Junie session for the checkout, and fails on Junie's `Unrecognized 'model' value` for a model currently set.

## 4.28.5

The Implementability and Testability lenses now name Junie's search and read tools beside Claude Code's, and `docs/host-capabilities.md` gains a **Search and read code** row with Junie's fallbacks. `orch.sh doctor` reports it as a capability Junie lacks.

## 4.28.4

Give the busy-checkout line and remedy one dispatch, and tidy the test helpers behind it (no change in behaviour).

## 4.28.3

The known-items file builders' helpers move out of the handoff module into a Known items module of their own, `known-items.sh`, and the appender that switched modes on an empty heading becomes a pair, `section_entries_append` and `text_entries_append`. The known-items file `review known-items` and `review-pass known-items` write does not change, apart from the one accepted change to how review-pass reads issue rulings: through `text_entries_append`, so a ruling reading `None`, `None.` or `None declined.` is dropped and a leading `- ` is stripped (#1271).

## 4.28.2

`review file` refuses a non-hex `--sha` up front with `orch: not a sha: <sha> (want a hex commit SHA)`, rather than blaming the location as a round-trip mismatch. The filed severities and their label colours now live in one table, the axis is case-converted with bash expansions, and `review file`'s temp file is named `body_file`.

## 4.28.1

The filed-finding body parser fills one associative array the caller declares, and `finding-triage scan --pr` parses each body once.

## 4.28.0

The spec review shows its view and asks its batch question, `show <n>` re-ask and ticket question as one turn-final plain-text reply with the answer words spelled out, not with the ask tool, since some hosts hide a long text written beside a tool call. `spec-review check`'s pass line and the paste guard's deny message now say to end the turn on the view in plain text (ADR-0051).

Finding triage's per-PR and bundle batches, the to-tickets quiz and the improve-tests pick are asked the same way: the block and its question end the turn in plain text, answered with `accept`, `approve`, or a candidate's number or `none`, and a near-miss reply is restated and confirmed with a short ask.

On Claude Code a new `Stop` hook, `hook-paste-stop-guard.sh`, refuses to end a spec review's turn while the paste guard is armed unless the final reply holds the view, handing the view back; it shares the paste guard's transcript scan and fails open as it does (#1421).

## 4.27.0

`orch.sh suite-cost check` compares the lowest sample on each side instead of the newest - the lowest CPU seconds among the records on the newest head record's commit against the lowest on the newest baseline record's commit, a `-dirty` record never pooled with a clean one of the same SHA - and its default growth threshold rises from 10% to 15%, so noise between runs no longer raises a `suite-cost` finding.

Before it reports a growth, `suite-cost check` now confirms it: it measures the head once in a temporary worktree at HEAD, then the base once at the baseline sample's commit, each running `orchestrator.suiteCost.setup` first when set and each recorded when it passes solo, and compares the lowest samples again - so only a growth that survives a second, back-to-back measurement is reported as `grew`. A confirming run that fails, cannot register, or overlaps another suite-cost run leaves the check `unmeasured`, with a warning; a verdict decided from the record alone still runs nothing.

A suite cost is now recorded only for a run no other suite-cost run overlapped: every measured run registers itself as active in `suite-cost.active` beside the record, shared by the main checkout, side checkouts and ticket worktrees of one clone, and an overlapped run still passes its command's output and exit code through but is left out of the record, with a warning. A marker left by a dead process is not contention.

## 4.26.0

`orch.sh pr open` and `pr publish` refuse a PR body without the human layer - `## Summary`, `## Evidence`, and `## Merge Danger` with a `**Door:** one-way|two-way` line and a non-empty `**Blast Radius:**` line - and `pr release` refuses one without `## Summary`, `--force` included. The check reads structure only, skips fenced code blocks, names every missing or invalid piece in one message, and runs before anything is pushed or created.

The three PR comments the plugin posts - the closer's review-loop comment, the review pass's report and the base sync's comment - share one shape: a 1-3 line lead, `## Summary` and `## Evidence` only when the comment's commits changed code, then the site's own headings in a fixed order with `None.` forms, and never `## Merge Danger`.

## 4.25.0

Add `orch.sh agent set|show|clear|get`, the agent setting: a model and a reasoning effort per role (implementer, lens, reviewer, fixer, closer, resolver), each its own git config key, looked up local, then global, else inherit.

`orch.sh doctor` lists each role's agent setting with its sources, and fails on a disallowed hand-set value, naming the `orch.sh agent clear` that removes it.

Every skill that starts one of the plugin's agents now reads its role's setting with `orch.sh agent get` once per run and passes it to the Agent tool's `model` and `effort`, per the new **Agent settings** section of `docs/host-capabilities.md`; Junie and the host fallback tiers ignore it, and a docs lint section holds every start site to it.

## 4.24.0

A flow's spec phase no longer asks whether to rewrite an adopted issue from the plan: it decides - a rewrite when the plan changed the issue's scope or substance, as it stands otherwise - prints one line naming its decision and the reason, and acts on it. The rewrite itself stays attended (ADR-0050).

## 4.23.0

A flow's spec review now runs each round but the last in its own session: after round k of n, `orch.sh spec pause --round <k>/<n>` writes a round marker and prints the stop block, and the fresh session's spec phase resumes at the next round through `orch.sh spec round`, asking nothing. Each round works in `.orchestrator/spec-rounds/<k>/`, made ready by `orch.sh spec round-dir <k>/<n>`. The recommended round count is now sized to the spec - 2 by default, 1 for a one-site spec, 3 for a large one - from the options 2, 1, 3 and Other.

## 4.22.0

The review loop's budget question now suggests a budget sized to the change instead of a fixed default of 5: a first loop offers 3, 5 or 8, the driver's pick from the lines, files, tickets and modules the change touches, risk weighing above raw size; a further loop after a bounded stop offers 1, 3 or 5, judged from what the previous loop left. The suggestion is listed first, marked "(Recommended)" with a one-clause reason, and Other still takes any whole number from 1 up (#1362).

## 4.21.0

The spec review's compact view now shows each material item as one line, its summary and its reason, with one `Option <L> - <label>: <summary>` line per option of a decision item; the word diffs and the findings each item cited are gone, and `show <n>` still prints an item in full. `spec-review check` and `apply` refuse a summary of more than 30 words, the changelog no longer tags the minor items the human's answer applied, and the batch question's Other answer may now be a free-text question, answered in chat before the batch is asked again (#1344, #1250, #1268).

On Claude Code the spec review's paste guard now refuses every ask after an arming `spec-review check` - the batch, `check --full` or `check --tickets` - until the view is actually in chat, in every round, rather than only the first ask: one assistant text block written after the pass line must hold every line of the view, whitespace aside. It re-reads the transcript for about 3 seconds before refusing, so a paste in the same response as the ask still counts, and it reads its payload through the hooks' shared reader (#1344, #1296).

## 4.20.12

The Testability lens of a spec review now batches its independent searches and reads into one turn, and locates code in two steps - file names first, then a content search capped at 30 lines with line numbers - so its longest runs stop paying one turn per search (#1199).

## 4.20.11

The spec review's compact view now prints each item's batch number literally, as `- **<n>** - ...`, instead of as a Markdown ordered-list number a chat renderer recounts from the first item, so the number a human reads is the number their `-3`, `+4` or `show 5` answer names; a material item's sub-bullets sit a fixed 2 spaces in, whatever its number's width (#1339).

## 4.20.10

orch.sh no longer carries on past a failed step where bash turns errexit off: the flow archive, the flow-holding guard, the flow's base read, the review loop's terminal-state read and its budget read, `review path`, the PR and triage-comment bodies, and every walk of the repo's checkouts now check each step's status and stop with an `orch:` message naming it. A harness lint rejects a `local`, `export`, `declare` or `readonly` that carries a `$(...)` assignment, so that form of losing a substitution's status cannot come back (#1327).

## 4.20.9

`doctor --flow` no longer warns that a pushed, tracked flow branch is not on origin when a local branch or tag named `origin/<branch>` sits beside it: every orch.sh read of a branch's upstream now reads the full ref (#1331).

## 4.20.8

`pr open` and `pr publish` now stop when the branch push fails. They open no PR and report git's reason, instead of the misleading GraphQL error from the PR create that followed. Every push `orch.sh` makes, `branch sync`'s and `branch retire`'s included, now ends its `orch:` line with git's reason (#1300).

## 4.20.7

A branch sharing its name with a tag is now always named as `<name>`, never `heads/<name>`, by `status`, `side-checkout list`, `branch base-sha`, `branch sync`, `pr publish` and every other command that reads the current branch, and the default-branch fallback settles on the right branch even beside a local branch named `origin/<default>`: symbolic refs are read in full rather than through git's `--short` abbreviation.

## 4.20.6

A ticket worktree carrying a copied side-checkout marker is now a ticket worktree everywhere, not only in the checkout walk: `review ready` gives it no side-checkout warning, `archive` and `init` archive its flow in place, and `side-checkout issue` reports it as no side checkout. Every site reads one classification, the new `checkout_kind`, and `archive` and `init` archive nothing when the checkouts cannot be read (#1110).

## 4.20.5

`suite-cost check` runs the per-clone setup command, git config
`orchestrator.suiteCost.setup` (an install step such as `npm ci`), in the base
worktree before the timed base run, untimed and its output on stderr; a failing
setup warns and gives `unmeasured`. With no setup, a base run exiting 127 says
the base worktree holds only tracked files and names the key. `orch-review` and
`orch-review-pass` relay any `orch:` warning printed beside `unmeasured`.

## 4.20.4

The test suite's fixture gh finds a canned reply by its argv's checksum with one direct lookup instead of scanning every reply, and a later reply for the same argv now replaces the earlier one.

## 4.20.3

- `orch.sh doctor` judges whether `.orchestrator/state.json` is readable the
  way the hooks do: valid JSON that is not an object now earns the one
  "is not a JSON object" FAIL, which replaces "is not valid JSON", instead of
  erroring partway through the flow checks.
- `orch.sh init` writes its state seed atomically through the Flow state
  module, so an interrupted init never leaves a truncated state.json. The
  spec commands and `spec-review apply` check for an active flow through the
  module too, and a state read walks the key table once.

## 4.20.2

The phase table is read by column name through one row reader, its stale-handoff helper is renamed `handoffs_written_from`, and `doctor --flow`'s upstream and draft checks take their phases from the table through `<phase>+` phase lists. No behaviour changes.

## 4.20.1

- orch.sh's gh failure contract states each rule once: `gh_or_die` refuses a
  bad `--exit` or `--hint` before it runs its operation, through the option
  check `gh_die` uses; `ticket_sub_issues` takes `[--exit 2]`; finding-triage's
  scan makes one labelled-list call per severity; and the capture-and-split
  readers share `gh_lines_read` (#1106).

## 4.20.0

Add `orch.sh suite-cost`, which records the suite cost of each passing verification run: `suite-cost run -- <cmd>` runs the command with its output and exit code passed through and, on exit 0, appends its CPU and wall seconds to a clone-wide record; `suite-cost history` lists the record; and `suite-cost check -- <cmd>` compares the head's recorded cost with the base's and prints one verdict - `off` below a 60 CPU-second floor, `ok`, `grew <pct>` past 10% growth, or `unmeasured` - measuring the base once in a temporary worktree when no ancestor of it is recorded. The floor and threshold are set with `git config orchestrator.suiteCost.floor` and `orchestrator.suiteCost.growth`.

Add `/orchestrator:improve-tests`, the `orch-improve-tests` skill: it evaluates a repo's test suite without changing any file - scoping by git hot spots or a named direction, timing each test file or section once and sequentially, hunting six kinds of candidate in a fresh subagent, each naming a replacement that tests as well - ranks the candidates by measured cost saved, shows them in an HTML report (a Markdown summary in chat on a host that cannot open it), and hands the picked one to the planning interview.

Suite-cost growth is now a review finding: each review loop iteration runs `suite-cost check` at triage and turns a `grew` verdict into a major at axis `suite-cost` and location `suite`, and each review pass runs it once with its verification command and fixes or declines a `grew` like any other finding. `orch.sh review file` files an unfixed one: it takes `--axis suite-cost` and `--location suite`, and finding triage scans the filed finding as `unknown`, naming the suite rather than lines.

## 4.19.1

Move two single-module constants out of orch.sh into their modules, and bring the stale comments and module headers in line with the concept-module split.

## 4.19.0

`pr publish` and `pr open` take `--label <name>`, repeatable and any name, so a PR carries the labels the repo requires from creation; each label is read back once the PR is recorded, and one that did not land, or a failed read, fails the command naming the PR. Quick implementation and the flow pass the labels the repo's own instructions require, judged against the branch's diff, rather than adding them afterwards with `gh pr edit`. CI now decides the `no-version-bump` waiver from the PR's labels as they stand when the job runs, not from the event payload, so a PR's `opened` run no longer fails on a label added a moment after creation (#1299).

## 4.18.5

An attended spec review now shows each round's view before its question. `spec-review check` saves the view it prints to `<dir>/view.md`, and its pass line names that file and says to paste the view word for word, then ask in the same response. On Claude Code a new `PreToolUse` hook on `AskUserQuestion`, `hook-paste-guard.sh`, refuses the first ask after each `check` that wrote a view, until the next `spec-review apply`, handing the view back to paste (#1287).

## 4.18.4

spec-review's validation helpers no longer take a collect mode argument that
makes them react two ways: `check` and `apply` share one validation pass, which
always visits every anchor, declined ones included, so `apply` now refuses a
batch, or a ticket step, whose declined anchor is broken, as `check` already
did. The anchor helper is renamed for what it does and counts the anchors it
visits, so `check`'s summary no longer re-walks the items to count them.
`common.sh`'s `labels_have` becomes the general `list_has`, used at every
newline-list membership test, including the hand-rolled ones in spec-review.sh
and ticket.sh. Every `apply --tickets` ticket-step error now names its
`tickets.md line N: ` and ends ` - nothing written` (#1266).

## 4.18.3

The spec review module's ambiguous local variables, and its ticket item no-GitHub check function, are renamed so each variable holds one meaning and every name says what it holds; behaviour is unchanged (#1267).

## 4.18.2

`orch.sh spec-review`'s error text is accurate and specific: `check`'s help says each error names its batch.md or lens-<name>.md line where it has one; a decision option not recommended that has no block is told it still carries the edit it would make; a resolved item's `@@ anchor`, `@@ replace` and `@@ end` share one refusal; every refusal for a wrongly ended block shows the line it got; and `apply --tickets` names the tickets.md line of each ticket-step refusal, as `check --tickets` does (#1265).

## 4.18.1

The spec review's batch and ticket parsers now share their `@@` line split, and its two answer functions share their Other-list token walk and read a twice-named item from their dispositions. No message or outcome changes (#1264).

## 4.18.0

`orch.sh ticket close <n>` now refuses, leaving the issue open, to close a ticket whose ticket worktree exists while its ticket branch has not merged into its forked-from branch (or records none); `--unmerged` closes it anyway. `ticket close` and `ticket-worktree remove` share one merged check, and the driver loop says to run `ticket merge`, `ticket close` and `ticket-worktree remove` as separate calls, each gated on the previous one exiting 0 (#1146).

## 4.17.0

`spec-review check` now prints a compact batch view: each material item is one numbered entry with its summary, its `@@ why` reason, the findings and comments it cites by name, and its edit as a word diff, collapsed to its size past 40 changed words. The human answers `show <n>` to read items in full through `check --full`.

## 4.16.1

Archiving a flow - by `archive`, `init` over a done flow, `side-checkout remove` or the finished sweep - now leaves a standalone spec review's `spec-review/<n>/` and a review pass's `review-pass/<branch>/` in place, instead of moving them into the archive mid-run (#1247).

## 4.16.0

The spec review's session marks every batch item that carries an edit `material` or `minor` on its `@@ item` line, and `orch.sh spec-review check` shows the material items in full and lists the minor and resolved ones one line each under a `### Minor edits` heading. `check` and `apply` refuse a missing or unknown mark, a mark on a resolved item, and a decision or contradicts-the-plan item marked minor, naming the `batch.md` line.

`orch.sh spec-review apply`'s Other answer is now an override form naming only departures from the recommendation - `<n><letter>`, `-<n>`, `+<n>` - every item left unnamed staying as recommended; the old list-the-items-to-apply form, such as `2, 3`, is refused.

In an attended review, the changelog, and so `settled.md`, tags each minor item applied by the human's answer `(<n>, minor)`; an unattended review's changelog carries no tag.

## 4.15.1

`orch.sh spec-review check <dir>` prints the full batch view on stdout once the batch passes - the lens lines, then every item with its recommendation, cited findings or comment, and its Current and Proposed text in full - and its one-line pass summary on stderr, so no round of a spec review shows the human only summaries.

Add `orch.sh spec-review check <dir> --tickets`: run before the ticket question, it validates `<dir>/tickets.md` as `apply --tickets` would take the all answer - its grammar, each ticket item's anchor against the copy `apply` would edit, each `## Ticket` item's against `spec.md`, and each edge against its ticket's `## Blocked by` - with nothing written and no GitHub read, one `orch:` line per problem naming its `tickets.md` line, and on a pass prints the full ticket view on stdout and its summary on stderr.

## 4.15.0

A **busy checkout** - a flow mid-pipeline, a branch the plugin made that has no PR yet, or a working tree with changes outside the planning allowlist - now protects the work already in a checkout. New `orch.sh branch busy` tells whether this checkout is busy, exiting 3 with one line naming what holds it. `branch off`, `branch create` and `init` refuse a busy checkout with exit 3, and `pr open` and `pr publish` record the PR number on the branch, so a branch whose PR is open frees its checkout. A quick implementation started in a busy checkout, or whose `branch off` exits 3, goes straight to a side checkout without asking, with a one-line note; a flow's implement phase stops on a busy `branch create` and says what to clear. `GLOSSARY.md` gains **Busy checkout**, and ADR-0046 supersedes ADR-0037 in part.

## 4.14.1

The Implementability lens of a spec review now bounds its code exploration, so round 1 costs less: it batches independent Grep, Glob and Read calls into one turn, locates by file name first and then with a capped content Grep in the files that matter, reads windows of at most 40 lines around a match, widening by a second read, and keeps its map entries near a soft ceiling of about 60 lines, narrowing inherited over-wide entries.

## 4.14.0

A spec review's session no longer takes a turn for each lens that hands back. `orch.sh spec-review wait <dir> <lens>...` blocks until every named lens's findings file exists, then prints one `lenses back: <lens> <count>, ...` line, and on a timeout exits 1 naming the lenses still missing; the `orch-spec-review` skill runs it in the same response that starts the lenses, and a second wait names only the lenses respawned after a failure. `ORCH_SPEC_REVIEW_WAIT_TIMEOUT` (default 900 seconds) and `ORCH_SPEC_REVIEW_WAIT_INTERVAL` (default 5) tune it, validated as the `review ci` knobs are. The Implementability lens now writes its findings file last, after its code map.

## 4.13.1

The Implementability lens now trusts its code map instead of re-checking it every round. Each map entry names a line range, `<path>:<start>-<end>`, the smallest that holds the code a decision depends on; a later round reads only that range and searches again only when the range no longer holds the entry's symbol. An old entry with no range is located once and rewritten with its range.

## 4.13.0

Reviewers no longer re-raise what a review has already dealt with. Each reviewer still reviews the diff blind, then opens a known-items file - named in its prompt as a sixth variable, `Known items: <path>` - when it writes its report, and holds back every finding a known item already carries unless its location or cause has changed; the Spec reviewer also reads the recorded deviations first, and verifies what each one built. `orch.sh review known-items <path> <loop boundary>` builds a review loop's file from its records and handoffs, and `orch.sh review-pass known-items <issue> <path> [--deviations <file>]` builds a review pass's from the PR, its comments and the spec issue's rulings. A record's **Waiting to be filed** bullets now carry the finding's `<file>:<line>`, and a quick implementation's PR body records its implementers' deviations under **Deviations**.

## 4.12.0

A flow's spec phase now stops its session once it has written the spec: after
`orch-to-spec` publishes the issue, or after a rewrite of an adopted one,
`orch.sh spec pause` writes a `spec-paused` marker and prints a stop block
naming the host's way to start a fresh session. The fresh session's spec phase
sees the marker and goes straight to the spec review, which then runs without
the spec writer's code exploration in its context. `redo spec` moves the
marker aside with the stale handoffs.

## 4.11.5

A multi-round spec review no longer puts the same point to the human twice: `spec-review apply` appends each round's changelog to a settled file, `settled.md`, that `spec-review begin --carry` (renamed from `--carry-map`, which is now refused) and a flow's round Inputs carry to the next round, and every lens reopens a ruling in it only on evidence the ruling did not have.

## 4.11.4

`scripts/dev/helpers.sh` is a helper index for working on this repo (#1144): it lists every function of orch.sh's modules, or with `--tests` of the shared test setup and the gh adapter fake, each with the first line of its comment. CONTRIBUTING gains a Test helpers subsection - the fixtures to reach for first, running one section under `bash -x`, and the bash-version rule - and `CLAUDE.md` points to both. The implementer brief now reads any test-helpers reference or helper index a repo's agent files point to before writing tests.

## 4.11.3

Agents read an issue as its plain body plus `issue comments`, opened with the Read tool, never through `issue fetch --json`: a large spec is read once, in full, with nothing cut off. `issue fetch --json` stays, as the machine form for scripts.

## 4.11.2

`orch-spec-review` keeps its flow-only text - the spec-phase **Inputs**, the Fidelity lens, the `contradicts the plan` group, the **Rejected alternatives** amendment and the changelog return to `orch-flow` - in `spec-phase.md` beside the skill, read only by `orch-flow`'s spec phase, so a standalone or unattended spec review loads less of it (#1147).

## 4.11.1

The interview skill now reads the interviewed issue with `orch.sh issue fetch <n> <file> --json` and never with `gh issue view`, whose `--comments` output drops the issue body when piped; a failed fetch stops the interview with its `orch:` message.

## 4.11.0

The review pass, quick or standalone, now lives in its own skill, `orch-review-pass`, so a quick implementation's driver and `/orchestrator:review-pass` no longer load the review loop's text with it. `orch-review` holds the review loop only, and `/orchestrator:review-pass`, quick implementation's review step and `/orchestrator:sync`'s offered pass all invoke `orch-review-pass`. The pass's behaviour is unchanged. On Junie, replace the orchestrator snippet in `~/.junie/AGENTS.md` with the updated `docs/junie/AGENTS.md` to pick up the new skill's custom-agent dependency sentence.

## 4.10.0

The Implementability lens of a spec review now carries a code map across rounds and reads only the code the spec and the map name, so later rounds no longer re-explore the codebase from scratch. `orch.sh spec-review begin <n> --carry-map` keeps `map-implementability.md` through the wipe of the working directory on standalone rounds 2 and later, and a flow's spec phase copies the previous round's map into each fresh round directory.

## 4.9.0

Add `orch.sh spec-review check <dir>`: a round's batch validated before the batch question - grammar, lens files, citations, every anchor, and a dry run of the `all` answer - with nothing written. `spec-review apply`'s anchor refusals now name the anchor's `batch.md` line.

The `orch-spec-review` skill now runs `spec-review check` on every batch before showing it, in every mode, and its batch-file section gains a worked example of each item kind.

## 4.8.3

Branches made by `branch off`, `branch create` and `ticket-worktree add` no longer track their base branch, or their parent branch, as upstream until their first push, so a plain `git pull` no longer merges the base into them; `branch retire` on such a never-pushed branch renames it locally only.

## 4.8.2

The coding standards now say that a change introducing a helper moves every existing qualifying site onto it, as part of the change, and the Spec reviewer checks the repo's coding standards before reporting a hunk as scope creep.

## 4.8.1

`orch.sh glossary` now reads bulleted (`- **Term**: definition`, `* **Term**: definition`) and inline (`**Term**: definition`) GLOSSARY.md entries, with an indented `_Avoid_:` line giving a bullet entry its aliases. A root GLOSSARY.md that gives no entries now makes `glossary terms`, `show` and `match` exit 2 instead of reading as "no terms", and the skills and agents that run them report a failed glossary command and carry on without its entries.

## 4.8.0

A spec review hands its mechanical steps to `orch.sh` (#1115, ADR-0044). The session writes each round's batch once, to `batch.md`, with an exact anchor and replacement per edit, still prints it in full in chat, and passes the human's answer to the new `orch.sh spec-review apply <dir> <answer> --round <k>/<n>`. `apply` applies the accepted items, publishes the body only when it changed, writes and posts the round's changelog, and refuses the whole batch, writing nothing, when any accepted anchor does not match exactly once. With a ticket breakdown and an applied edit it pauses with exit 3 for the ticket question, and its rerun with `--tickets <answer>` edits the tickets from `tickets.md`, changes their edges, or retires the breakdown. `--issue`, `--unattended`, `--reasons`, `--ticket-reasons` and `--host-fallbacks` cover the standalone, unattended and decline records.

Each spec-review lens now writes its numbered findings to its own `lens-<name>.md` in the round's working directory and replies with only that path and a count; the batch file cites findings by lens and number (#1115).

`issue comments` and `spec comments` leave out every comment that opens with `## Spec review`, so no round reads an earlier round's changelog (#1115).

`orch-spec-review` is shorter: its unattended mode and its ticket step move to `unattended-spec-review.md` and `tickets-follow-the-spec.md` beside the skill, read only when they apply, and `orch-flow`'s spec phase and the `02-spec.md` template copy each round's changelog from its `changelog.md` (#1115).

## 4.7.9

A filed finding's severities and label rules now live in one module, `filed-finding.sh`, with each filed severity's label colour and description in one table. The move itself changes no behaviour; `review file`'s new grammar is below (#1026).

An open issue is read in one place, `open_issue_read`, by finding triage's scan, the bundle-member check, `bundle --into`, init's adopted-issue gate and `issue triage`; every message stays word for word (#1026).

A filed finding's issue body is rendered from its parts and parsed back in one module, and finding triage reads Location and PR through that parser; the scan's output is unchanged (#1026).

`review file` now takes a finding's parts as flags - `--finding-file`, `--severity-reason`, `--location`, `--sha`, `--pr`, `--why` and an optional `--spec-question` - in place of `--body-file`, renders the body itself, and refuses before any write a finding whose body does not parse back to its parts (#1026).

## 4.7.8

The Checkout module: one walk over every checkout, `checkouts`, which `status`, `side-checkout list` and `prune`, `ticket-worktree`, `ticket merge` and doctor now read. A worktree at a ticket-worktree path that carries a hand-copied side-checkout marker now counts as a ticket worktree, not a side checkout.

The current branch is read in one place, `checkout_branch` and `current_branch_or_die`. Doctor's flow checks declare the phases they apply to as data, and the exclude-file membership test is written once, in `orch_dirs_unexcluded`.

## 4.7.7

The flow's phases, the handoff each one writes and reads, and each handoff's
required sections are now stated once, in one table that orch.sh derives its
phase and handoff logic from. This is an internal refactor: no command, exit
code or `orch:` message changes. The only user-visible change is in `orch.sh
help`, whose `phase advance`, `redo review` and `redo spec` entries now name
each handoff by its role - the spec handoff, the implement handoff - and point
at `orch.sh handoff path <phase>` for its file, rather than naming the file.

## 4.7.6

The flow state format - its keys, their defaults, reading, the coercing write
and the active-flow check - now lives in one module, `scripts/flow-state.sh`,
which orch.sh runs on. No `orch:` message, exit code or command changes; the
one visible difference is that orch.sh no longer echoes jq's parse error when
it checks whether a flow is active against a corrupt `.orchestrator/state.json`.

## 4.7.5

The gh adapter module gains one failure contract: `gh_die` builds the "gh could not <what>: <reason>" death in one place, `gh_or_die` runs an adapter operation and dies through it, and `pr_state_draft_read`, `pr_refs_read` and `issue_title_labels_read` read multi-field answers into named variables. `gh_reason` moves into the gh module (#1022).

The pr, issue, review, redo, init and ticket commands, and finding triage, now die on a gh failure through that contract, and pr, issue, review, doctor and side-checkout read the multi-field answers through those readers; side-checkout's `github_read` is gone. Messages and exit codes are unchanged but one: `init --issue` failing to read the issue now says `gh could not read issue #N: <reason> - check it exists and gh is authenticated`.

## 4.7.4

orch.sh's helpers now live in the module of the concept they serve: the Flow state readers and writers in `state.sh`, and the Handoff, Review loop, Ticket worktree, Side checkout, Repo and Base branch helpers in their own noun modules. `common.sh` keeps only the primitives no concept owns (and the Filed finding helpers, until #1026), and a new test section checks that it calls nothing a noun module defines. A pure move: every command behaves as before (#1021).

## 4.7.3

finding-triage and the gh fake no longer pipe into `head` under `pipefail`, where a writer with more than a pipe holds left to send took SIGPIPE: the squash-deleted check reads its first deleted line without a pipe, the commit lookup takes its first SHA with a herestring `grep -m1`, and the fake's label and issue listings cut at their limits with `awk`. docs-lint's #987 rule, now `scan_early_exit_pipe`, also refuses any pipe into `head` in the plugin's scripts (#1019).

## 4.7.2

orch.sh no longer misreads a label or a CI signal now and then under load: a value piped into a quiet `grep` under `pipefail` could take SIGPIPE and read a match as absent, so `finding-triage apply` could leave a stale triage label, `finding-triage bundle` refuse a valid member, and `review ci` skip the grace on a repo with CI. Each such check now passes its value to `grep` as a herestring, and docs lint now refuses that pattern (#987).

## 4.7.1

The planning session's interviewed-issue step now checks the issue's triage labels before asking: no label question when it already carries `ready-for-agent`, one override question naming `wontfix` or `ready-for-human`, and a warning with the reason when the check fails. Backed by a new read-only `orch.sh issue triage <n> --check` (#989).

## 4.7.0

New `orch.sh glossary` noun: `terms` lists the root `GLOSSARY.md`'s term names, `show <term>...` prints the named entries (an avoided alias resolves to its term), and `match <file>...` prints every entry the files mention - each exactly as written, so a reader loads only the entries it needs (#988).

The spec review's Consistency lens, the ticket subagent, the fixer, the planning interview, `orch-to-spec` and `orch-to-tickets` now read only the glossary entries they need through it, instead of the whole `GLOSSARY.md` (#988).

## 4.6.0

New `orch.sh issue close <n> (--completed | --duplicate-of <m>) --comment-file <file>` verb: closes an issue as completed or as a duplicate, the file's contents its closing comment, in one gh call pinned to the repo (#985).

The planning close gains a done-close: when a planning interview finds its issue's work already done, the session offers to close the issue as done (completed, or as a duplicate of the issue that did the work) through `orch.sh issue close`, in place of the `ready-for-agent` move and the route question, on Claude Code and Junie (#985).

## 4.5.13

`orch-sync` now corrects the PR body against the diff after a resolved merge,
recording the corrected lines under a **PR body** heading in its comment
instead of asking. The fixer's PR-body check is one section of its brief,
**Checking the PR body**, which a clean review-loop iteration whose base sync
resolved a conflict and a standalone review pass after its fix commit also
follow.

## 4.5.12

The planning session's closing route question now keeps its three options in their given order unless the agent recommends one, and a recommended route is listed first, labelled "(Recommended)" and given a one-clause scope reason, on both Claude Code and Junie (#983).

## 4.5.11

Remove the monolith's leftover section banners from the modules under `scripts/orch/`, call slug, status, archive and help bare global commands in `global.sh`'s header, and write down where a new bare global command's code and tests go, in cli-conventions and CONTRIBUTING's layout table (#982).

## 4.5.10

`gh_reason` is now the one place a failed gh call's stderr is cut to a reason: the read helpers hand back gh's whole stderr, and doctor and `review rerun` no longer cut it by hand. The CI probe's unreachable verdict now says "gh gave no reason" when gh fails silently, instead of a blank detail line; every other message reads as before.

## 4.5.9

The quick-implementation docs now state the Unattended rewrite's condition only in `orch-quick-implement` step 1 and GLOSSARY.md's **Quick implementation** entry; the summary surfaces (skill and command descriptions, CONTRIBUTING.md, README.md, `docs/how-it-works.md`) say only that the issue is possibly rewritten from the plan, and point there.

## 4.5.8

`orch.sh finding-triage scan` reports `changed`, never `unchanged`, for a finding whose filed lines were deleted since the filing, naming the commit that deleted them; the finding-triage skill looks for where such code moved, as it does for `gone` (#977).

## 4.5.7

Rewrite mode's breakdown outcome is now one exact word - `none`, `kept` or `retired` - with Unattended rewrite reporting a separate edited-ticket count on `kept`, so callers compare the word instead of matching a `kept` prefix. Quick implementation's Issue rewrite line reads as before.

## 4.5.6

`orch.sh side-checkout remove` runs the ticket-worktree refusal once (#974,
deferred from #897): through `archive_flow` when the side checkout holds a
flow, and directly when it holds none, so git is no longer asked for the
worktree list twice. Behaviour is unchanged; `remove`'s refusal and `prune`'s
report of a flow a ticket worktree keeps from being archived gain tests.

## 4.5.5

The driver loop has one home (#901, #675): its loop steps a-f and its
**Dispatching a subagent** paragraph move out of `orch-flow`'s implement phase
and `orch-quick-implement`'s implement step into `docs/driver-loop.md`,
written in terms of six named slots - the issue, the branch, the record, the
judge, the stop, and after loop step f - that each skill binds to its own run.
`docs/host-capabilities.md`'s **Start a background subagent** fallback points
there. `orch-quick-implement`'s step 1 now says the side checkout's session
runs steps 1-7, matching **Starting in a side checkout** (#741). `GLOSSARY.md`
widens **Driver** to a driver loop's session and adds **Driver loop**; the
duplication out-of-scope record says where its keep-every-copy rule stops.
The docs lint gains two checks: every `docs/` file a skill or agent names
exists, and the loop's step labels appear only in `docs/driver-loop.md`.

## 4.5.4

Spec review rules each have one owning site (#899, bundling findings #882,
#883, #884, #885, #887, #888 and #889). The one-round rule of an unattended
spec review is stated only in its mode's **Rounds** bullet and the glossary's
**Unattended spec review** entry; the changelog's heading and `Round <k> of
<n>` line only in **The changelog**; a retire's effect on later rounds once in
**Rounds**; and the `02-spec.md` changelog layout, with its reason, only in
`orch-handoff`'s template. Both round-count questions - the flow's spec phase
and the planning hook's Blueprint message - now state their lower bound as
deliberate and ask an invalid Other again, naming the range. The hook's
review-rounds Skill-tool call reads `and args "<n> --rounds <count>"`, like
its siblings.

## 4.5.3

`orch.sh finding-triage bundle --category` with a value other than `bug` or
`enhancement` now dies with `unknown --category '<c>' - expected bug or
enhancement`, as `finding-triage apply` does, in place of the bare usage
(#898). The bundle verb checks its members in one loop for both the new and
the `--into` forms; every other refusal, and the order they fire in, is
unchanged.

## 4.5.2

The side-checkout and worktree git helpers read each fact from git once per
call and keep each rule in one helper (#897). The marker's presence is tested
only by `side_checkout_marked`; `main_checkout` and `ticket_worktrees_under`
read their paths from `checkout_paths`, the one reader of the paths alone from
`git worktree list`; and `archive_flow` takes its archive root from its caller,
through the new `archive_root` for callers that do not already hold it. So the
#805 claim - the main checkout asked for once - now holds when `side-checkout
remove` archives a flow, and `archive` decides once whether it runs in a side
checkout. Every command's output, refusals and exit codes are unchanged.

## 4.5.1

`orch.sh`'s modules split strings into lines one way per job (#829, #832,
#833, #834). The `first_line` helper is gone: every first line of a string is
taken with the inline `${x%%$'\n'*}` expansion. `redo review` splits the
review loop's terminal answer with `lines_split`, as doctor does. Positions a
`lines_split` caller fills but never reads carry a `_` prefix. `ticket list`
reads the sub-issue TSV with `while read` and `tsv_split`, and it and
`finished_flow` lowercase GitHub's states through one `case`, the new
`state_word` helper, instead of awk or tr.
Every command's output and exit status are unchanged.

## 4.5.0

A spec question met in a review pass now reaches a human before the PR is
ready (#908, ADR-0043). `orch-review`'s **Review pass** gains a third outcome
beside fix and decline: a finding whose fix needs a behaviour decision the
spec, plan and deviations leave unsettled, judged by content alone, is never
fixed by picking a behaviour and never declined. A quick implementation lists
its pass's spec questions under an always-present **Spec questions** heading
and, with one or more, opens its PR as a draft. A standalone review pass's
step 3 becomes **Fix, decline and ask**: it puts its questions, and the PR's
earlier unruled ones, to the human as one batch with recommended answers,
posts each ruling on the spec issue as `Spec ruling: <question> - <answer>`,
and fixes per the rulings in its one commit. Its comment gains **Spec
rulings** and **Spec questions** headings; it turns the PR into a draft while
a question is unruled, and marks it ready once every one is ruled. `orch.sh`
gains `pr publish --draft`, `pr draft` and `pr ready` for this (#967), and
`GLOSSARY.md` updates **Spec question**, **Review pass**, **Quick
implementation** and **Finding**.

## 4.4.1

`orch.sh` is split by noun (#937): it stays the one entry point at
`scripts/orch.sh`, now holding path resolution, the shared constants, the
module list and `main`, and sources every noun's code eagerly from
`scripts/orch/<noun>.sh`, named as its test file under `scripts/test/orch/`
is. The helpers more than one module uses live in `scripts/orch/common.sh`,
the gh adapter layer whole in `scripts/orch/gh.sh`, and `doctor.sh` moves to
`scripts/orch/doctor.sh`. Every command, its output and its exit status are
unchanged. The all-tests runner's shellcheck, doctor's one-way dependency
check, the `command gh` count and the docs lint's flow-command scan cover
every module.

## 4.4.0

A quick implementation reached from an interview about an existing issue now
rewrites that issue from the plan before its spec review, unattended, when the
plan changed the issue's scope or substance (#938). Step 1 ends with
`orch-to-spec`'s new **Unattended rewrite**, before any side checkout, and
names each case where the issue is reviewed as it stands instead. The PR body
gains an always-present **Issue rewrite** heading saying which happened, and
`docs_lint.sh` checks that step 1 refers to the mode.

## 4.3.3

`orch_test.sh`'s parallel runner names its variables for what they hold
(#893): one child's counts are `orch_child_pass`/`orch_child_fail`/`orch_child_skip`,
a section's position `orch_pos`, the section list and kept set `orch_titles` and
`orch_kept`, the isolation seed `orch_kept_isolation`, and the exit flag
`orch_any_failed`. No behaviour changes.

## 4.3.2

`orch.sh` run outside every git repository now names the cwd and the remedy:
`orch: not inside a git repository (<cwd>) - run orch.sh from inside the repo's
checkout`, where before it named only the reason (#931). It still exits 1.

## 4.3.1

The standards reviewer finds the standards through the root agent files'
pointers (#930): it reads the root `CLAUDE.md` and `AGENTS.md`, whichever
exist, and follows their pointers to code-writing documents, checking each
target exists with a file-pattern search before reading it. It no longer reads every file
under `docs/agents/`, and falls back to `CODING_STANDARDS.md` and
`CONTRIBUTING.md`, checked the same way, only when no root agent file points to a
code-writing document.

## 4.3.0

A flow's spec phase no longer reviews an adopted issue's original body as it
stands: step 0 now asks, before the round count, whether to rewrite the issue
from the plan with `orch-to-spec`'s rewrite mode or review it as it stands,
recommending a rewrite when the plan changed the issue's scope or substance
(#929). After a `redo spec`, whose `pre-redo-spec-*` handoff folder it finds,
it asks nothing and goes straight to the review, so reviewed edits are never
undone. `GLOSSARY.md`'s **Adopted issue** and **Blueprint** entries, ADR-0005's
reasoning and `docs/how-it-works.md` say so, and `docs_lint.sh` guards step 0
and the glossary sentence.

## 4.2.5

Skills that ask the human a question name both hosts' ask tools,
`AskUserQuestion` on Claude Code and `ask_user` on Junie: `orch-review` and
`orch-spec-review` said `AskUserQuestion` exists on Junie, and
`docs/how-it-works.md` named it alone (#928). `docs_lint.sh` now fails any
skill or agent sentence that names `AskUserQuestion` without `ask_user`, and
CONTRIBUTING.md's **Naming host capabilities** says so.

## 4.2.4

Every `gh could not ...` death in `orch.sh`, reads and writes, now carries
gh's own first line - `<message>: <gh's first line>`, or `<message>: gh gave
no reason` when gh printed nothing - where before most printed gh's line apart
from the message it explains, or dropped it to /dev/null (#846). This
includes `review ready`, the bundle member reads, and the triage-comment
warning. `ticket publish` no longer reports a failed link read-back as "links
did not verify": it dies `gh could not read ticket #<n>'s links: <reason>`
(#843). Two helpers carry the one shape: `gh_reason`, and `capture_err`,
which keeps a body streamed to a file byte-exact.

## 4.2.3

The resolver's contract is stated once, in `agents/orch-resolver.md`, and
every caller points to it (#854). A new **Merge resolutions** section defines
what a driver records of its base sync and ticket resolutions; the flow's
handoff, the quick implementation's PR body, the sync's PR comment, the review
record and the fixer's prompt now only say where the record goes. **Report**
defines a failed resolution once, and both driver sections judge by it. The
ticket-resolution resume message lives only in `agents/orch-implementer.md`,
with no plugin-root placeholder.

## 4.2.2

`orch.sh doctor` builds the plugin root it reports from out of orch.sh's
`ORCH_SCRIPTS`, rather than doctor.sh resolving its own path a second time
(#827). Its output is unchanged; the doctor test of the `ok    orch.sh:` line
now asserts the full line, plugin root included.

## 4.2.1

`orch.sh ticket exists` no longer sends bad input to its meaningful "no
breakdown" exit 1 (#733): a wrong argument count, or a parent that is not a
plain number, now exits 2, so a caller cannot read a usage error as "no
breakdown" and publish a second one. The parent check is refused before any
GitHub read; every other ticket command sharing it keeps exit 1. The `help`
text and the comments on these exit codes say so.

## 4.2.0

A spec question a review loop files now holds the PR in draft (#422,
ADR-0042). A spec question is a major whose fix needs a decision about what
the change does that the spec, plan and deviations leave unsettled. The
driver's triage and the fixer file it with the rule `spec question`; the loop
still runs its whole budget, then ends in a bounded stop naming each one
(`stop - spec question #<n>: <file>:<line> <title>`), so a human rules on it
before the PR goes ready. One a previous loop filed, met again on re-entry,
does not block. The closer's filed body gains a `**Spec question:**` line, its
PR comment lists spec questions under their own heading, and its return a
`Spec questions:` line; finding triage sends a spec question to a human,
quoting the question. The separate "would change behaviour" filing rule folds
into spec question. `scripts/test/docs_lint.sh` pins `**Spec question:**` in
the closer's **Filing** section.

## 4.1.0

A standalone review pass (`/orchestrator:review-pass <issue>`) now leaves out
the Standards reviewer's smell-baseline findings by default, and reports how
many it left out under a new **Smells** heading in its PR comment (#419). In
PR 138's retro every pass listed 7 to 9 minor smells; fixing them added new
diff for the next pass to pick at, so the passes never converged.
`/orchestrator:review-pass <issue> --smells` keeps them, as before. Spec
findings, documented-standard breaches and root-cause checks are kept either
way, and a quick implementation's review pass is unchanged.
`scripts/test/docs_lint.sh` checks that the skill and the command name
`--smells`.

## 4.0.0

Breaking: three commands shared their bare name with a Claude Code built-in,
so both showed in the typeahead, and are renamed (#374). The old command files
are removed, with no shim. `orch.sh`'s `review`, `status` and `doctor`
subcommands, and `scripts/doctor.sh`, keep their names.

| Old | New |
| --- | --- |
| `/orchestrator:review <issue>` | `/orchestrator:review-pass <issue>` |
| `/orchestrator:status` | `/orchestrator:flow-status` |
| `/orchestrator:doctor` | `/orchestrator:health` |

`scripts/test/docs_lint.sh` now fails when a `commands/<name>.md` is named
after a Claude Code built-in command, against a hand-kept list refreshed from
`https://code.claude.com/docs/en/commands`, and its old-name check flags the
three old command names and files.

## 3.25.2

`orch.sh` no longer calls back into `doctor.sh`: Host detection lives in one
module, `scripts/host.sh`, whose `host_detect` both `orch.sh` and the hooks
read, and `validate_adopted_issue`, the check `init --issue` runs, moves from
`doctor.sh` into `orch.sh`. A structural check in `orch_test.sh` now holds the
one-way dependency: `orch.sh` calls nothing `doctor.sh` defines but
`cmd_doctor`. Nothing user-visible changes (#281).

## 3.25.1

`README.md` is rewritten for a first-time visitor: what the plugin is and why
separate sessions matter, requirements, install, a quick start, the three
routes (flow, quick implementation, blueprint) with a Mermaid diagram, and a
commands table with one-line descriptions. The detail moves, with no fact
lost, to `docs/how-it-works.md` (the phases, every command in full, the base
branch, the parallel cap, hosts and activation), `CONTRIBUTING.md` (develop,
layout, resolving `orch.sh`, naming host capabilities, command names, reporting
a bug) and `docs/junie/README.md` (the Junie CLI setup). The "Upgrading from
0.x" note is dropped: this changelog's 1.0.0 entry carries the rename list.
`docs_lint.sh` scans the new files, and every pointer to a moved section
follows it (#891).

## 3.25.0

A side checkout made for a quick implementation records its issue:
`orch.sh side-checkout add <slug> --issue N` writes it, `side-checkout issue`
reads it back, and `side-checkout list` shows it as `quick #N`. A bare
`/orchestrator:quick-implement` in that side checkout links the recorded issue
without publishing a new one; an issue named in the arguments still wins, with
a one-line note when the two differ. Both side routes now open the new session
with the command already typed on Claude Code: `cd <path> && claude
"/orchestrator:quick-implement <issue>"` and `cd <path> && claude
"/orchestrator:next"` (#874).

## 3.24.0

A spec review runs a round count of rounds (ADR-0041). Each round is a whole
review - consolidation, the lenses, one batch question, the accepted edits
applied, the ticket question, and one `## Spec review` comment headed
`Round <k> of <n>` - over the body the previous round published, and the
review runs its whole count. A flow's spec phase asks "How many spec review
rounds?" (3 recommended) before the first round;
`/orchestrator:spec-review <issue> --rounds <n>` runs n rounds, and 1 without
the option; a quick implementation's unattended review runs 1. `02-spec.md`'s
**Spec review changelog** holds each round under a `### Round <k> of <n>`
subheading (#872). The planning hook's Blueprint route asks the same round
count, every time (3 recommended, 0 skips the review), and hands it to the
standalone review as `--rounds <count>` (#873).

## 3.23.0

Finding triage gains a bundle mode: `/orchestrator:finding-triage --bundle`
groups the open filed findings already triaged to `ready-for-agent` or
`ready-for-human` by code area into **bundles**, one batch across source PRs.
A new verb, `orch.sh finding-triage bundle`, creates each bundle - an ordinary
issue labelled `finding-bundle` with a triage state and category and no
`review:` label, whose body restates every member - and comments each member
`Bundled into #B` and closes it as a duplicate of the bundle, keeping its
labels; `--into <B>` resumes a partly failed bundle. Closing as a duplicate
needs gh 2.102 or newer (#866, ADR-0040).

## 3.22.0

Finding triage gains a re-check: `/orchestrator:finding-triage --all
[<issue> | --pr <n>]` runs over `orch.sh finding-triage scan --all`, which
takes every open filed finding whatever its triage label, and every scan line
gains a sixth column, the finding's triage state. A finding already out of
`needs-triage` is proposed only close as completed or leave as is, and leave
as is writes nothing. `finding-triage apply` removes every other triage state
label the issue carries, so a re-triaged or closed finding keeps no stale
`ready-for-*` label (#858).

## 3.21.12

Finding triage reads every filed finding, `unchanged` included: an
`unchanged` scan result says only that the filed lines are untouched, never
that the finding still holds, so a fix that landed at another site is found
and closed as completed (#857, ADR-0039).

## 3.21.11

`orch.sh review rerun` on a PR whose checks read succeeds with no checks dies
saying the PR has no checks to rerun, no longer that gh could not read its
checks; a failed read keeps its own message (#764).

## 3.21.10

`all.sh` reports a suite that exited non-zero without a summary as its last
line as `<suite>: died before its summary (exit N)` (#626). The section
filter's no-match message says it lists the selectable sections (#627). The
test harness gets one directory walk (`TEST_DIR`, #630), `section_titles` and
`section_text` in place of `section_awk` (#633), a named isolation sentinel
(#634), `count_lines` in the harness sections (#636), `review_ci_restore`
(#631), `all_sc_stub --stderr` (#644) and `all_run` (#647). The section filter
and quiet mode derive the isolation pass count from a reference run (#632).
README's Develop section is the one full statement of the testing guidance
(#628), and the `orch_test.sh`, `all.sh` and `doctor.sh` headers and comments
say what is true (#635, #642, #646) (#698).

## 3.21.9

The hook tests check, create and remove the planning hooks' per-session
markers through one helper each (#852). `assert_marker_present` and
`assert_marker_absent` take a label, a marker kind (`grilling` or `planning`)
and a session id, and replace the hand-written marker checks and
`assert_marker_gone`/`assert_marker_kept` (#695). `make_markers` and
`remove_markers` write and remove both of a session's markers (#697). Every
test keeps its label, and the pass count is unchanged.

## 3.21.8

The planning message's Blueprint route now stops at any step that stops or
fails: orch-to-spec, the standalone orch-spec-review, or orch-to-tickets.
Before, the route stopped only when orch-to-spec reported no issue number
(#732). The route's order and its one stop rule are stated once, in the
shared Blueprint bullet; each host's run line only says how to run the three
skills (#730). The planning hook sets `next_redo` in its one host switch
(#696). orch-to-spec states rewrite mode's title-and-comment rule once, in
**Rewrite the issue** step 2 (#731). `.out-of-scope/hook-state-path-helper.md`
records the declined shared state.json helper (#694).

## 3.21.7

`orch.sh issue fetch|update|comment|comments` share one dispatch arm, with
one argument-count guard and one plain-issue-number guard (#773); `--json` is
still accepted as a third argument by `fetch` alone, and every message and
exit status is unchanged. `cmd_issue_fetch` names its `--json` local
`as_json` (#770). The test suite defines the missing-repo wording once, in its
shared setup, as its own literals (#774). A plain-number-guard helper is
declined in `.out-of-scope/plain-number-guard-helper.md`.

## 3.21.6

The GitHub adapter's valued options refuse a following option name as their
value (#754). `adapter_issue_relabel <n> --add --remove` no longer adds a label
named `--remove`: like `--remove --add`, and `adapter_issue_close`'s
`--reason --comment` and `--comment --reason`, it exits 2 with
`<operation>: <option> needs a value` and makes no gh call, and
`--add --remove x` now names `--add` rather than blaming `x` as an unknown
option. A value that only begins with `-` or `--` stays a value. The fake gh
adapter refuses the same calls. The parsing helpers lose the `adapter_`
operation prefix: `option_value` and `unknown_option` (#758).

Behaviour-neutral tidy-ups of the label and triage helpers (#845).
`issue_publish_verified` splits gh's answer through `lines_split`, as
`issue_state_labels_read` does (#750). `cmd_issue_triage`'s label-holding
locals are named `wontfix_label` and `human_label`, as the planning hook
names them (#747). doctor's flow issue check keeps one fallback for a failed
read (#752).

## 3.21.5

orch.sh's `STATE_KEYS` table has one reader, `state_rows`, so every reader
skips the same comment and blank lines (#840). `state_key` is renamed
`state_key_field`, and a misspelt column now exits 2 with its own message
rather than reading as an unknown key. `state_key_settable` is the one check
of the owner column's `-`. `init` builds its seed from the rows, taking each
arg row's value from one `case` that dies naming a key with no arm, so the
table header's "adding a key is one row" now says what an arg row also
needs. `base_sha` and `branch` are always written as JSON strings, so a value
of only digits never becomes a number. The seed init writes and every
`state set` message are unchanged.

## 3.21.4

`ticket merge` exits 3 only on a real rebase conflict (#680). A rebase that
fails any other way - a refusing hook, say - is aborted and exits 1, naming
git's first line, so the session building the frontier stops instead of
starting ticket resolution. A rebase abort that fails exits 1 and says the
ticket worktree is left mid-rebase.

`doctor` reports a leftover ticket worktree as a FAIL on every path - with no
flow, an invalid `state.json`, or no `jq` - not only in an active flow (#673).
Plain `doctor` now exits 1 on one. Quick implementation's skill and ADR-0036
say the leftover surfaces in `doctor`.

The forked-from branch's config key and the clean-tree guard each have one
home in orch.sh, and `ticket merge`'s locals say what they hold (#674, #678,
#736, #737, #738, #739). No message changes.

## 3.21.3

Every message that reports a failed GitHub read now carries gh's own first
line, or `gh gave no reason` when gh printed nothing, never a bare colon
(#823). This covers doctor's adopted-issue, labels, flow issue, flow PR, PR
draft-state, CI and default-branch reads, and orch.sh's review rerun, issue
triage, issue ready, finding triage and side-checkout verdicts. issue publish
and issue triage no longer report a failed read-back as "did not verify -
checked twice": they die `gh could not read issue #<n>: <gh's line>`, keeping
that wording for a real mismatch. Doctor states a missing GitHub repo once and
gives the `export GH_REPO=<owner>/<repo>` remedy once. Every stderr capture
goes through `capture`.

## 3.21.2

all.sh's shellcheck step runs one shellcheck process per shell file, all
started at once, instead of one process over every file, so shellcheck is no
longer the critical path of the test run (#817). The processes' output is
joined in glob order, and "failed (exit N)" reports the highest exit among
them; the flags, `.shellcheckrc` and the four summary forms are unchanged.

orch.sh and doctor.sh spawn fewer processes on their hot paths (#805).
orch.sh and doctor.sh find their own directory by parameter expansion on
`BASH_SOURCE` instead of `dirname` (#818). String splits and trims that ran
through awk, sed, cut, tr, tail, cat, basename or dirname - in doctor's review
and side-checkout checks, side-checkout add, list and remove, and orch.sh's
ticket, init and review paths - now run in the shell, through three small
splitters (`tsv_split`, `lines_split`, `newlines_strip`); side-checkout remove
reads the top level and git folder in one `rev-parse`, and side-checkout add
and remove and doctor's finished-side-checkout check ask git for the main
checkout once. Behaviour is unchanged.

## 3.21.1

The `review ci` grace tests no longer depend on machine speed (#806). The
issue #476 section and the issue #475 fresh-push case pushed once and ran
under a 5s grace, so on a busy machine the grace was spent before a case ran:
every "grace waited" case read `none` and failed, and every "grace skipped"
case passed whether the skip worked or not. Both now push with a push recorded
as 60s old and run `review ci` under a 600s grace and a 30s `timeout`, so the
outcome never depends on how long the suite took to reach a case, and the
#476 section's comment no longer claims a fresh push per case. Root cause:
the grace counts from the push's real reflog time, and the cases shared one
push while their grace was shorter than the suite's own delay.
`scripts/orch.sh` is unchanged.

## 3.21.0

Base sync, and merge conflicts resolved rather than rebuilt (#791, ADR-0038).
New `orch.sh branch sync` brings the current plugin-made branch up to date
with its base branch: it merges `origin`'s tip of the base into it - never a
rebase, never the local base - records that tip as the base SHA in the
branch's git config (and in flow state when this checkout's flow holds the
branch), and pushes with a plain push when the branch has an upstream. It
exits 3 on a conflict, leaving the merge in progress, and 1 on a refusal: a
dirty tree, a failed fetch, a detached HEAD, a merge already in progress, a
branch that is its own base, a branch the plugin did not make, or a failed
push. `branch create` now records a flow branch's base and
base SHA in its git config too, so `branch sync` and `branch base-sha` find
them after the flow is done or archived. A new `orch-resolver` agent
finishes one in-progress merge or rebase by reading why each side changed,
keeping both intents where it can, naming any intent it drops, running the
repo's checks, and committing; it never aborts. The flow syncs at the end of
the implement phase, before the PR opens; the review loop at the start of
every iteration, reading the base SHA from state after each sync; and a
quick implementation before its review pass. Every dropped intent is
recorded under a **Merge resolutions** heading - in the implement handoff,
the iteration's review record, or the PR body. A ticket branch that
conflicts as it merges is no longer thrown away: its own implementer is
resumed to rebase and resolve in its ticket worktree, or a fresh resolver
does it, and only a failed resolution falls back to the rebuild alone;
`ticket-worktree remove --unmerged` first aborts a rebase left in progress.
New `/orchestrator:sync` (skill `orch-sync`) runs a base sync on demand on
any plugin-made branch, posts the **Merge resolutions** as one PR comment,
and then, unless an active flow holds the branch, asks whether to run a
review pass. The glossary gains **Base sync** and **Resolver**, ADR-0038
supersedes ADR-0036 in part, and the Junie snippet names the resolver and
the orch-sync skill's agents.

## 3.20.4

The test scripts no longer leave temp files behind (#807), with no change to
the plugin's behaviour. orch_test.sh and hooks_test.sh each create one temp
root, export it as `TMPDIR` and remove it on exit, also when interrupted with
Ctrl-C or TERM; orch_test.sh's parallel runner waits for its killed sections
before removing its root. all.sh runs its suites under a fresh, empty `TMPDIR`
and fails the run with `all.sh: the suites left temp files behind` when
anything is left there. The out-of-scope record that declined this cleanup is
removed.

## 3.20.3

`scripts/test/all.sh` takes less wall time, with no change outside the test
scripts (#777). all.sh starts orch_test.sh, hooks_test.sh, docs_lint.sh and
shellcheck at once and prints their output afterwards in the same order as
before. The section filter, quiet mode and parallel runner sections of
orch_test.sh run their checks against planted sections and cut-down copies of
the suites instead of real sections and full suite runs, and now come right
after the `isolation` section, so a parallel run starts the slowest of them
first. hooks_test.sh and docs_lint.sh gain the `# >>> checks` marker comments,
and hooks_test.sh a `# >>> summary` marker, that quiet mode's cut-down copies
use.

## 3.20.2

Docs, glossary, skill prose and docs_lint fixes from consolidated review
findings (#668). Coding standards rule 3 no longer claims a same-named local
hides a bash function (#656). ADR-0030 gains a "Supersedes ADR-0004 in part"
header (#371). orch-spec-review calls its ticket question by one name, which
the glossary's Spec review entry now names (#393), and points the ticket
question at the spec batch's options, stating only how it differs (#396).
orch-flow's spec-phase Exit 0 paragraph no longer carries an exit-1 sentence
(#395). orch-quick-implement step 7 points at orch-fixer step 5 for the
PR-body check rule (#449). The README points at `PLANNING_RECORDS` instead
of listing the records (#469), and the glossary gains a Repository and
tooling group (#473). In docs_lint, the two old-name scans share one
`scan_tracked_pattern` helper (#468), and `scan_flow_cmd` spares a `usage:`
string quoted any way while now flagging one beside another literal flow
command (#654). The done-flow edit-guard test covers `GLOSSARY.md` (#470).

## 3.20.1

`orch.sh`'s ticket edge handling is restructured, with no change a user can
observe. `ticket_edges_change` binds each verb's behaviour in one up-front
`case` that dies on an unknown verb before anything reaches GitHub (#592,
#601); publish's `--blocked-by` and block/unblock's `--by` share one
"given once, with a value" rule, `flag_value_once` (#595); the one-caller
`ticket_blocked_by_rewrite` is inlined (#596); and two comments now match
their code (#598, #599). New tests pin `ticket block`/`unblock`'s refusal of
a `--by` with no value and the refusal of a trailing-newline `--blocked-by`
or `--by`.

## 3.20.0

GitHub failures now reach the user in gh's own words (#663). Doctor's
sub-issues probe warns `sub-issues support could not be probed: <gh's line>`
on a 5xx, 401, 403 or connection error, keeping "unsupported" for a 404 only
(#554), and `review rerun` on a PR with no checks dies with gh's own
no-checks line (#555). New `orch.sh issue fetch <n> <file> --json` reads an
issue's title, body, labels and comments as one trimmed JSON object, pinned to
the resolved repo, and the briefs, skills and issue-tracker doc use it in
place of their own recipe (#528). New `orch.sh repo show --host` (#535).
`[HOST/]OWNER/REPO` parsing, the resolve-and-pin sequence, the "is gh
installed" check and the repo remedy wording each have one home (#529, #530,
#532, #537, #538).

## 3.19.2

The gh adapter and its test fake carry one copy of each step (#664). The
adapter's relabel, close and PR create take named options in place of comma
lists and placeholder positionals, one `url_number` parses both creates' URLs,
and one `capture` holds the stderr temp-file scaffolding of the CI reads
(`adapter_pr_checks`, `ci_api_read` and `ci_probe`). The fake's
countdowns, comment author and timestamp, close-with-comment and next-number
steps each have one helper, and `orch_test.sh` seeds and reads comments
through one writer and one reader.

## 3.19.1

The triage-label parser moves out of `doctor.sh` into its own sourced module,
`scripts/triage-labels.sh`, which needs only `ROOT`; `hook-grilling.sh`
sources it instead of all of `doctor.sh`, and `LABELS_DOC` has one home
(#575, #576). Around `orch.sh issue triage`, each repeated idiom gets one
helper used at every site: `labels_have` for label membership (#578),
`issue_state_labels_read` for an issue's state and labels split (#584), and
`labels_verified` behind both read-back verifiers (#577), whose triage one
now names its remove list (#583). `cmd_issue_triage` reads the triage roles in
one pass, wontfix still winning over ready-for-human (#579), and the
renamed-labels hook test calls one helper per case (#582). One behaviour
change: every label-membership test is `--`-guarded, so a label beginning with
`-` is matched instead of read by grep as an option.

## 3.19.0

A second flow or a quick implementation can now run beside an active flow in
a **side checkout**: a git worktree the plugin makes under
`.orchestrator/checkouts/<slug>`, marked as its own, with a session of its
own (#57). `init` and `branch off` refuse beside a flow mid-pipeline with exit
code 3 (#720), and the flow and quick-implementation skills offer a side
checkout on that exit, or up front with `--side` or when asked in words
(#728). The planning message routes Start and Quick implementation to a side
checkout beside an active flow (#729). New `orch.sh side-checkout add`,
`list`, `remove` and `prune` (#722, #724, #726). `archive` in a side checkout
moves the flow into the main checkout's archive before removing the worktree,
never with force (#724). New `/orchestrator:finish` sweeps every finished side
checkout - its PR merged, its tree clean, any flow at `done` - and the same
sweep runs at the start of every `side-checkout add` (#726). New
`/orchestrator:quick-implement [<issue>] [--side]` (#723). `status` lists
every other checkout (#725); `doctor --flow` fails on changes outside the
planning allowlist (#721), and `doctor --env` warns about finished side
checkouts, with `review ready` pointing to `/orchestrator:finish` (#727).

## 3.18.0

A blueprint drawn from a planning session about an open issue now rewrites
that issue as its spec instead of publishing a duplicate (#704). The spec
skill gains a rewrite mode, reached standalone as `/orchestrator:to-spec <n>`:
it replaces issue `<n>`'s body, keeping its title, asks before the rewrite
whether to retire or keep an existing ticket breakdown, and reports the
breakdown `kept`, `retired` or `none` (#706). The planning hook's Blueprint
instructions hand the interviewed issue's number to the spec skill - whether
the human moved its label or answered Skip, and for the issue named under
"It's a different issue" - publish a new issue only without one, and skip
`orch-to-tickets` when the breakdown was kept (#707). New `orch.sh issue ready
<n>` exits 0 when the issue carries the repo's `ready-for-agent` label, and
rewrite mode warns when it does not (#705).

## 3.17.1

Every flow state key is now defined once, in one `STATE_KEYS` table in
`orch.sh` - its read-back default, its init seed and its owner - which
`state get`, `state set` and `init` all read, so adding a key is one row
(#305). `cmd_init`'s comment on `base` now points to `base_set_flow`'s header
rather than restating its rule (#516). One behaviour change: `state set` now
stores a value of digits followed by a newline as a string, like any other
value that is not all digits, where it used to die on jq's `tonumber` error
(#711).

## 3.17.0

`orch.sh default-branch --sha` prints the default SHA - the full SHA of
`origin/<default>` as it stands, without fetching - and the finding-triage
skill reads it after its scan instead of running `git rev-parse` itself
(#442). `default-branch` now refuses any argument other than `--sha`.
`finding-triage scan` warns on stderr when a severity's filed-finding list
reaches the issue-list limit, `ISSUE_LIST_LIMIT` (1000), which `pr release`'s
merged-PR list now shares (#437). The rest tidies finding triage without
changing behaviour: the category helpers `category_for_axis` and
`category_other` (#435), one emitter for the scan's line (#436), one
`plugin_cmd` behind `flow_cmd` and `finding_triage_cmd` (#580), and one
review-label scan under `has_review_label` and `has_filed_severity_label`
(#581). The docs lint's closer-filing check now states its contract: the
closer's body format, not orch.sh's parser (#441).

## 3.16.1

The planning message reaches the session again in two cases where it was
silenced (#640). A `SessionStart` hook on source `clear`
(`hook-session-start.sh`) deletes the session's planning markers, so a
planning run after `/clear` (Junie: `/new`) gets the message and the edit
guard is no longer armed in the fresh context; compaction keeps them.
Planning beside an active flow no longer gets silence: it gets the planning
rules, with a closing that names that flow - its issue, or its slug with "has
no issue yet", and its phase - and states two branches: about that flow,
point to `/orchestrator:next` or `/orchestrator:redo` (on Junie, the orch-flow
skill file's **Next phase** and **Redo** sections); otherwise the
interviewed-issue step and the route question, where Blueprint only is the
one route that runs in this checkout and a flow or a quick implementation
must start from a separate checkout. Junie's plan-confirmation message
carries the same two branches. ADR-0008 and ADR-0022 gain notes.

## 3.16.0

The implement phase and quick implementation build a ticket breakdown's
frontier in parallel: up to the clone's parallel cap of ready tickets at
once (`orchestrator.parallel`, default 3, read with `orch.sh parallel
show`), each ticket subagent in the background on its own ticket branch in
its own ticket worktree under `.orchestrator/worktrees/`. New `orch.sh`
commands `ticket-worktree add`, `list` and `remove` manage the worktrees, and
`ticket merge` lands a finished ticket branch on the flow's branch by a
rebase and a fast-forward before the ticket closes; a ticket whose merge
conflicts is redone alone. The implementer takes an optional `Worktree:`
prompt line. The combined branch is verified once after the frontier is
exhausted, and that run fills the implement handoff's Verification section
or a Verification heading in the quick implementation's PR body. A collapsed
breakdown, a cap of 1, or a host without background subagents (Junie, a new
**Start a background subagent** fallback) keeps the one-at-a-time loop.
Leftover ticket worktrees stop the next run, fail `doctor --flow`, and make
`archive` refuse. ADR-0036 records why, superseding ADR-0010 in part (see
issue #618).

## 3.15.0

Every fix of a defect is now a root-cause fix: it names the cause, searches
for every site the cause acts at, and fixes them all. The implementer has a
new **Root-cause fixes** section - triggered by a `bug` label, a spec's
**Root cause** subsection, or a ticket that fixes a defect - and its fetch
now reads labels and that subsection; the fix commit carries a `Root cause:`
paragraph. The fixer's blocking fix is the smallest fix that removes the
cause; a cause out of reach gets the symptom fix and is filed as a major,
`root cause out of reach`. A bug spec gains a **Root cause** subsection, the
interview settles the cause as a design decision, the Spec reviewer treats
an unfixed listed site as missing, and the Standards reviewer has a new
**Root-cause check**. Major and nit fixes are unchanged. ADR-0035 records
why (see issue #659).

## 3.14.0

Quick implementation runs hands-off: it asks nothing between its linked issue
and its PR. It always runs a spec review, in `orch-spec-review`'s new
**Unattended spec review** mode, which prints its batch and applies every
recommendation - decision items and the ticket follow-up included, retiring
included - and opens its changelog comment by saying so. It then breaks the
issue down with `orch-to-tickets`' new **Unattended breakdown**, which checks
its own draft instead of quizzing. The PR body lists each decision item the
review took under **Spec review decisions**. The planning session's closing
question now says quick implementation is hands-off and for small changes.
A human-run spec review, the flow's spec phase and the Blueprint route still
ask. ADR-0034 records why (see issue #616).

## 3.13.5

`CLAUDE.md` has a new `## Layout` section saying where the shell scripts
(`scripts/`) and tests (`scripts/test/`) live, and that there is no top-level
`tests/` and `hooks/` holds only `hooks.json`, so subagents stop guessing
paths before reading the README (see issue #609).

## 3.13.4

The repo has a written coding standard, `docs/agents/coding-standards.md`,
pointed to from `CLAUDE.md`'s new `## Coding standards` section. Every
non-fatal `orch: ` message now goes through a new `warn` helper, and docs lint
flags a script message that names `orch.sh redo` or `orch.sh abort` literally
instead of through `flow_cmd`: the base-set refusal now names the host's redo
command. `cmd_ticket_retire`'s local `note`, which shadowed the `note` helper,
is renamed `comment_file` (see issue #608).

## 3.13.3

`orch.sh review terminal` reads a review record's `## Terminal state` the way
markdown is written: blank lines under the heading are skipped, the first line
is trimmed, and `stop` may carry its reason on the same line after `-`, `–`,
`—` or `:`. Any other non-empty section now classifies as `malformed`, printing
the expected shape, instead of silently reading as `interrupted`. `redo review`
refuses a malformed record and says to rewrite its first line, and
`doctor --flow` FAILs on it with the same remedy (see issue #604).

## 3.13.2

`orch.sh issue triage` no longer refuses a filed finding that finding triage
has already moved: one carrying `ready-for-agent`, `ready-for-human` or
`wontfix` takes the ordinary path, so a planning interview can move a
`ready-for-human` finding to `ready-for-agent` with `--override`, keeping its
`review:<severity>` and category labels. A finding in `needs-triage`, in
`needs-info`, or with no triage-state label is still refused, whatever
`--override` says, and the refusal now says it is not yet triaged and names
finding triage (see issue #586).

## 3.13.1

`orch.sh ticket publish --blocked-by` and `ticket block`/`unblock --by` refuse
an issue-number list with an empty entry (`1,,2`, `,5`, `5,`) instead of
skipping it, and a repeated `--blocked-by` is refused rather than replacing
the first. Publish's blocked-by readback retries a transient read failure
(see issues #585 and #594).

## 3.13.0

A planning interview about an open issue - the **Interviewed
issue** - offers, before the route question, to move that issue to the
repo's `ready-for-agent` triage label, so `init --issue` can adopt it without
a manual relabel. The new `orch.sh issue triage <n> [--override]` does the
move: one relabel, verified by reading the labels back, then one comment. It
refuses closed issues and filed findings, and exits 2 on `wontfix` or
`ready-for-human` until the human approves `--override`. A failed move warns
and the close carries on to the route question. Label names follow the
repo's triage-labels doc (see issue #571).

## 3.12.3

`orch.sh` reaches GitHub through need-based adapter operations - issue, PR,
label, comment, CI, sub-issue, dependency and repo reads and writes - instead
of raw `gh` calls, and the test suite fakes GitHub at those operations with
one store-backed, in-process fake, pinned to the real adapter by contract
tests; `stub_gh` and `GH_STUB_*` are gone (ADR-0033). Output and exit codes
are unchanged, with these edges: `issue create` and `pr create` fail when
`gh` succeeds but prints no URL, and `ticket block`, `unblock`, `publish` and
`retire` report the link or edge failure, not a separate "could not read
issue" line, when an issue's database id cannot be read (see issue #280).

## 3.12.2

`orch.sh finding-triage scan` reports a finding whose lines it followed to
the default branch, untouched since the filing while the file changed only
elsewhere, as `unchanged` - no longer as `changed` with a commit that never
touched those lines. It falls back to the newest commit touching the file
only when `git log -L` can't follow the range, and the finding-triage skill's
result bullets say so (see issue #433).

## 3.12.1

The fixer's PR-body check has a defined path when `orch.sh pr fetch` or
`pr update` fails: the step ends without a retry, the failure is not a
finding, and the loop goes on. The review record's **PR body** section gains
a fourth shape, `Not updated - <reason>`, which after a failed `pr update`
lists the corrections that did not land, and the fixer's return line reports
it (see issue #448).

## 3.12.0

`orch.sh` works on one GitHub repo, made explicit: `GH_REPO` when the caller
sets it, else the checkout's `origin` remote - never the repo `gh` would pick
by default, so in a fork whose `gh` default points upstream nothing is read
or written upstream. Every `gh` call in `orch.sh` and `doctor.sh` is pinned to
it, `orch.sh repo show [--name]` prints it, and doctor reports it, warning
when `gh`'s default repo differs. The flake rerun goes through the new
`orch.sh review rerun <pr>`. Skill and agent prose pins its own `gh` calls
with `-R`, the closer posts its PR comment through `orch.sh pr comment`, the
reviewer prompts carry an `orch.sh:` line, and the docs linter flags any `gh`
call in a skill or agent that lacks `-R` (see issue #520).

## 3.11.2

`orch.sh finding-triage scan` and `apply` give their locals names that say
what they hold: `new_start`/`new_end` for the mapped line range,
`resolved_sha` for the resolved filing commit, `default` for the default
branch, and `stale_category` for the category label to remove (see issue
#439). Behaviour is unchanged.

## 3.11.1

`orch.sh finding-triage apply` handles its possibly-empty list of labels to
remove with one idiom per job: close-fixed guards its relabel on the list's
count, every expansion uses the same bash-3.2-safe splice, and the declaration
sits with the function's other locals (see issue #438). Behaviour is
unchanged; tests now cover a finding applied without `needs-triage`.

## 3.11.0

`orch.sh base set <branch> --flow` corrects the active flow's own base branch,
leaving the checkout's setting alone, while the flow has no branch: before
`branch create`, or after `redo review` retires it. `branch create`'s
missing-base error now names it, and orch-flow's implement phase offers it
(see issue #479).

## 3.10.4

`GLOSSARY.md` now defines **Default SHA**, **Source PR** and **Category**, the
terms `orch-finding-triage` relies on, and its **Finding triage** entry names
the category kept or flipped (see issue #443).

## 3.10.3

`orch.sh`'s branch-name check drops its separate empty-name test and relies on
`git check-ref-format --branch` alone, which already rejects an empty name (see
issue #486). Behaviour is unchanged: an empty name is still no valid branch
name, so `default-branch` falls back exactly as before.

## 3.10.2

`orch-spec-review`'s **Tickets follow the spec** now says how a failed `issue
update` stops the review before comparing a failed `ticket block` or `ticket
unblock` to it (see issue #501). The sentences are reordered; the meaning is
unchanged.

## 3.10.1

`orch.sh finding-triage scan` no longer dies silently with exit 141 when a
filed finding's file has diff hunks after the finding's line (see issue #502).
The line mapping's awk stops reading the diff early, and under `pipefail` the
`git diff` feeding it took SIGPIPE and ended the whole scan; that SIGPIPE is
now let through. Line mapping and the scan's output are unchanged.

## 3.10.0

A published ticket's blocking edges can now be repaired in place (see issue
#488). `orch.sh ticket block <n> --by N,N,...` adds a blocking edge on open
ticket `<n>` for each sibling blocker it lacks, and `ticket unblock <n> --by
N,N,...` removes each one it has; both read the edges back, retrying once on a
mismatch, and rewrite the ticket's `## Blocked by` section to match, leaving the
rest of the body byte for byte. A repeat changes nothing, and re-running a
failed run finishes it. `orch-to-tickets` repairs wrong edges with these
commands, never ad hoc `gh`. `orch-spec-review` no longer recommends retiring a
breakdown when the accepted edits change only which open tickets block which:
each edge change is one item in its ticket question, applied with `ticket
block`/`unblock` after any text edit to the same ticket, and logged as one
changelog line per edge. Adding, removing or re-ordering slices still
recommends **Retire and break down again**. `GLOSSARY.md` defines **Blocking
edge**.

## 3.9.2

The base branch no longer picks up a tool manager's noise (see issue #465).
`orch.sh` exports `MISE_QUIET=1`, so a mise shim around `gh` stays silent, and
`default_branch` accepts an answer only when it is a valid branch name: a
multi-line answer, or the output of a `gh` that failed, falls through to
`origin/HEAD` and then to `main` instead of being recorded as the base.

## 3.9.1

Whether a severity gets filed is now answered in one place, an
`is_filed_severity` helper built on `FILED_SEVERITIES` (see issue #434).
`review file` and finding triage's single-issue check both call it, and
`review file`'s usage line and refusal message list the filed severities from
the constant rather than by hand. No behaviour changes.

## 3.9.0

The implementer's acceptance self-check now also names, for each source file
its commits changed, the test that exercises it (see issue #425). A file no
test loads or runs is covered then and there if it can be; one it cannot cover
is listed on the report's `Criteria` line after `untested:`, and orch-flow's
implement handoff carries it under **Unmet criteria**, so the review loop's
Spec axis judges it like an unmet criterion. The report stays five lines.

## 3.8.0

`review ci` no longer pays its 60-second grace in a repo with no CI (see issue
#474). Before waiting, it looks for evidence of CI: workflow files in the PR
head, required checks on the base branch (classic protection or a ruleset),
and any check or status on an earlier PR commit or the base branch tip. With
none of them, a PR with nothing reported is `none` at once; any signal
present, or one it cannot read, keeps the grace. The grace itself now counts
from the head's push, read from the remote-tracking ref's reflog, rather than
from the call. `none` gains a detail line naming which path reached it. See
ADR-0032.

## 3.7.1

This repo's `GLOSSARY.md` now follows upstream's glossary layout (see issue
#462): an `# Orchestrator` title, one `## Language` section, and the terms
grouped under six `###` subheadings, each as a `**Term**:` entry. No term's
name or text changed.

## 3.7.0

The skills and agents now point at `GLOSSARY.md` and `GLOSSARY-MAP.md` instead
of `CONTEXT.md` and `CONTEXT-MAP.md`, following upstream's rename (see issue
#461). Rename your own repo's glossary files to match, with `git mv` to keep
their history. Until you do, nothing breaks: the edit guard and `init` still
protect `CONTEXT.md` and `CONTEXT-MAP.md` as planning records, alongside the
new names. This repo's own glossary is now `GLOSSARY.md`.

## 3.6.0

An interview round now defines new terms and gives the reason for each
recommendation (see issue #424). The first time a question uses a term the
user has not yet met in the interview - a config key, a glossary term, an
invented name - it carries a one-line definition inline, and every
**Recommended** line states its reason in one clause. The round format's
template in `orch-interview` shows both, followed by a worked example round.

## 3.5.0

The Testability lens of a spec review now reports a step that changes
persistent state - a file, a commit, an issue or label, a recorded state
value - but names only its success path (see issue #421). Such a step must
name what happens on failure and in every mode the spec mentions (a dry-run,
a debug run, a flag), and the Testing Decisions must call for a test that
asserts each branch. The rule is the lens Brief's new item (c); its findings
carry the `(judgement call)` label, a heuristic the human weighs.

## 3.4.0

A standalone review pass no longer brings back findings an earlier pass on the
same PR already declined (see issue #418). Before it fixes anything, it reads
the declines of every earlier review pass on the branch's PR - the PR body's
**Review** heading (a quick implementation's pass) and every earlier
standalone-pass comment - through the new `orch.sh pr comments <file>` and the
existing `pr fetch`. It drops each finding that names the same file and makes
the same claim as an earlier decline, line numbers ignored, and lists it under
a new **Previously declined** heading in its PR comment, between **Review** and
**Host fallbacks**. The reviewers stay fresh: their prompt is unchanged. A
review pass's decline line now also records the finding's claim:
`` `file:line` - <claim> - <reason> ``. `pr comments` writes every comment on
the current branch's open PR in `issue comments`' format, exiting 1 when the
branch has no open PR (the pass behaves as before) and 2 when GitHub cannot be
read (the pass stops). New orch_test and docs_lint checks cover both.

## 3.3.4

The Junie snippet, `docs/junie/AGENTS.md`, gains a permanent section,
`## orchestrator plugin: finding the plugin` (see issue #416). It carries the
`orch.sh` lookup as the skills state it, says the plugin root is two
directories above that `orch.sh`, and says to resolve both once per session.
It also says a hidden orch-* skill or agent is not a missing dependency: a
hidden skill is read from `skills/<name>/SKILL.md` and followed in the
session, and a hidden agent is started as a fresh general-purpose agent
briefed with `agents/<name>.md`, each per its `docs/host-capabilities.md`
section and recorded under **Host fallbacks**. Re-append the snippet to
`~/.junie/AGENTS.md` to pick it up. A new docs_lint rule pins the section.

## 3.3.3

`orch.sh doctor --flow` no longer flags a `done` flow whose branch was deleted
after merge (see issue #415). In phase `done`, a branch gone locally reports
`ok    branch: <branch> gone - expected after merge` instead of a FAIL, and a
branch not on origin reports `ok    upstream: none - expected after merge`
instead of a warn with a `git push -u origin` remedy. Every other phase reports
exactly as before.

## 3.3.2

Issue and PR reads no longer go through piped `--comments`, which prints only
the comments when stdout is not a terminal (see issue #414). The implementer's
ticket fetch, to-tickets' parent fetch and `docs/agents/issue-tracker.md`'s
read conventions now use one `gh issue view --json title,body,comments` (or
`gh pr view --json`) call written to a temporary file outside the repo, so the
title and body always arrive and a large issue cannot overflow tool output.

## 3.3.1

`.scratch/`, where planning drafts land, is now kept out of `git status`
alongside `.orchestrator/` (see issue #423). `orch.sh init` and `orch.sh
review-pass begin` add both lines to `.git/info/exclude`, never writing one
twice. Doctor's exclude check covers both: still one warn-only check, whose
warning names each missing line and whose remedy appends only those.

## 3.3.0

The review loop's fixer now re-checks the PR body after each fix commit (see
issue #420). A new step between **Push** and **Write the record** reads the
body with `orch.sh pr fetch`, checks it against `git diff <base SHA>..HEAD`,
and rewords or removes every helper, function, file or stated reason the diff
no longer supports, writing the result back with `orch.sh pr update`.
Statements the diff cannot settle are left alone. The check runs only when the
fixer made a commit, and adds none of its own.

Two new `orch.sh` commands back it: `pr fetch <file>` writes the current
branch's open PR body to a file, and `pr update <file>` replaces it, refusing
a file whose first line is not the PR's existing `Closes`/`Refs #<issue>`
line.

Each iteration's review record gains a `## PR body` section between
`## Waiting to be filed` and `## CI`: one line per corrected statement,
`None`, or `Not checked - no commit`.

A quick implementation now checks its drafted PR body the same way before
step 7's `pr publish`, against `git diff <base SHA>..HEAD` with the base SHA
from `orch.sh branch base-sha`, correcting the body file in place. No live
PR is edited and nothing is recorded, since the body is fixed before anyone
sees it.

## 3.2.0

The plugin now triages its own filed findings (see issue #426). A new
`/orchestrator:finding-triage` command, skill `orch-finding-triage`, takes the
open `review:major` and `review:nit` issues still labelled `needs-triage`,
checks each against the default branch, and puts one numbered batch of
proposed outcomes per source PR to the human: close as completed,
`ready-for-agent`, `ready-for-human`, or `wontfix`. It applies them only once
the human answers, and never grills or edits the glossary or ADRs.

Two new `orch.sh` commands back it. `finding-triage scan [<issue> | --pr <n>]`
is read-only: it fetches the default branch and prints one tab-separated line
per finding, saying whether the code it names is `unchanged`, `changed` (with
the commit), `gone`, or `unknown` (with the reason). `finding-triage apply`
is finding triage's one write to GitHub: it posts the comment, moves the
issue out of `needs-triage`, and closes or labels it.

`orch.sh review file` now takes `--axis <spec|standards>` and labels every
filed finding with a category from it: `bug` for a Spec finding, `enhancement`
for a Standards one. The closer passes the axis.

## 3.1.6

`orch-review`'s **Review pass** step 3 now points to **Starting an agent**
only for how to start one (see issue #354). It no longer names the fallback
a host takes or the loop's rule for recording it, so the paragraph closing
**Review pass** is the one place that says which fallback a host takes and
where a pass records it. Step 3's paragraph is also reflowed. Behaviour does
not change.

## 3.1.5

`orch-review`'s **Standalone review pass** now runs **Review pass** steps 1
to 6 with the human's issue instead of restating its begin and base-SHA
steps, so those are told once (see issue #351). **Review pass** step 1 now
defines `<prefix>`. The standalone section keeps only what differs: where
the issue number comes from, the active-flow note on `begin`'s message,
commit and push, the report, and the edit-guard note. Behaviour does not
change.

## 3.1.4

`orch.sh`'s exit-2 failures in `pr comment` and `ticket exists` now go
through one `die2` helper, a sibling of `die` that exits 2, instead of seven
hand-written `printf 'orch: ...' >&2; exit 2` pairs (see issue #347). Their
stderr, exit status and stdout do not change, and new tests pin each one.

## 3.1.3

The README's Layout row for `skills/orch-spec-review/` now names the
review's first step, the consolidation of the issue's comments, ahead of
its lenses (see issue #369).

## 3.1.2

The header comment on `orch.sh pr comment` no longer claims its exit codes
work as `ticket exists` signals them (see issue #353). It states the
command's own contract - 0 posted, 1 no open PR, 2 everything else - and
names the one rule the two share: a GitHub that cannot be read exits 2,
never 1. Behaviour does not change.

## 3.1.1

`orch.sh state set` now stores `true` and `false` as JSON booleans, matching
what `init` seeds, so `flake_rerun_used` keeps one type in `state.json` (see
issue #397). `state get` falls back to a key's default only for a null or
missing value, so a stored `false` reads back as `false` for every key.

## 3.1.0

A spec review on an issue that already has a ticket breakdown now brings that
breakdown in line with the edits the human accepts (see issue #382). When
those edits touch an open ticket, the review asks one more question: apply
proposed edits to the touched tickets, or retire the breakdown so the issue
is broken down again - by the flow's spec phase, or by the standalone review
itself. Closed tickets are never edited, only listed. The outcome is recorded
in a new **Tickets** section of the review's changelog comment. A retired
ticket's comment now says its spec changed rather than naming a redo, and the
new `orch.sh ticket list <parent>` prints every sub-issue with its state.

## 3.0.2

The README's Layout row for `skills/orch-interview/` no longer says the
skill ends on the closing question: the planning hook's message asks it, and
the skill defers to that message (see issue #333).

## 3.0.1

The glossary now defines the spec review's **consolidation item**, and
`CONTEXT.md` and the `orch-spec-review` skill call it that instead of a
"proposed fold"; "fold" stays a verb (see issue #365).

## 3.0.0

Breaking: the planning entry point is renamed `interview`, so that typing
`/plan` no longer lists the plugin command beside Claude Code's built-in
`/plan` (see issue #373). There is no deprecated alias: the old names no
longer exist, and on Junie the old entry points no longer fire the planning
hook.

Migration - update any muscle memory, notes, or scripts that name them:

| Old name              | New name                   |
| --------------------- | -------------------------- |
| `/orchestrator:plan`  | `/orchestrator:interview`  |
| `orch-plan`           | `orch-interview`           |

- The skill still triggers on its own when you say "plan this" or "let's
  plan", and the interview, the planning message and the edit guard are
  unchanged. "Planning session" stays the glossary term, and the plan phase
  and its `01-plan.md` handoff keep their names.
- The planning hook matches `Skill(orch-interview)` on Claude Code, and
  `orch-interview` (any scope) or `/orchestrator:interview` on Junie. A bare
  `/interview` is not ours and fires nothing.
- The README's `## Commands` section gains an authoring rule: a command must
  not share its bare name with a host built-in command. The existing clashes
  (`/orchestrator:review`, `/orchestrator:status`, `/orchestrator:doctor`)
  are tracked in issue #374 and left unchanged for now.
- The skill-name guard in the test suite now flags the old command and skill
  names.

## 2.10.0

- The spec review now reads an issue's comments as well as its body (see
  issue #360, and ADR-0030). Before the lenses' findings, the session running
  the review proposes one **consolidation item** per comment that says
  something the body does not - a triage agent brief, a follow-up - as
  concrete body text. These come first in the batch, under a
  **Consolidation** heading, and are answered under the same one question as
  the lens findings. The review's own `## Spec review` changelogs are
  skipped. The changelog gains a **Consolidation** section ahead of the lens
  headings. The lenses read the comments too: a gap a comment fills is not a
  finding, and a comment contradicting the body or another comment is. A
  failed comments fetch stops the review, as a failed body fetch does.
- New `orch.sh issue comments <n> <file>` and `orch.sh spec comments <file>`,
  which write every comment of an issue to a file, each opened by a
  `<!-- comment @<login> <createdAt> -->` marker line. No comments: an empty
  file. `spec comments` refuses a done flow, as `spec fetch` does.

## 2.9.0

- A default `redo spec` now retires the kept issue's ticket breakdown before
  it steps the flow back, so the redone spec phase breaks the spec down again
  instead of silently keeping stale tickets (see issue #334). Each old
  sub-issue is closed as not planned if still open, commented on, and
  unlinked from the issue; a collapsed `## Ticket` section is cut from the
  issue body. If GitHub fails while retiring, `redo spec` dies with the phase
  still `implement`, and a re-run resumes. `--new-issue` is unchanged.
- New `orch.sh ticket retire <parent>`, which does that retirement. A repeat
  on an already-retired breakdown changes nothing.
- `ticket exists` no longer counts a `## Ticket` line inside a code fence as
  a collapsed breakdown, the same heading `ticket retire` cuts.

## 2.8.1

- Quick implementation's step 6 no longer restates the review pass's own
  rules - what `review-pass begin` prints, why it refuses, and the
  fails-twice retry - and leaves them to `orch-review`'s **Review pass** (see
  issue #350, and ADR-0029). It still stops before opening the PR when the
  pass stops.

## 2.8.0

- A **review pass** - one look by the two plugin reviewers with no loop
  around it - is defined once, in the `orch-review` skill's **Review pass**
  section (see issue #341, and ADR-0029). Quick implementation's step 6 runs
  it instead of its own copy, so its pass number now counts up per branch and
  it refuses an issue or branch an active flow holds.
- New `/orchestrator:review <issue>`: a standalone review pass of the current
  branch against an issue, outside any flow. The session fixes what it agrees
  with in one commit, pushed when the branch has an upstream, and posts the
  findings it declines and any host fallbacks as one comment on the branch's
  open PR, or reports them in the session when there is none.
- New `orch.sh review-pass begin <issue>`, which guards the pass and prints
  its numbered report prefix under `.orchestrator/review-pass/<branch>/`, and
  `orch.sh pr comment <file>`, which posts a file on the current branch's
  open PR (exit 1: no open PR; exit 2: GitHub could not be read).
- Removed: `orch.sh quick path`. Reports already under `.orchestrator/quick/`
  are left where they are.

## 2.7.0

- The plugin no longer requires `mattpocock-skills` (see issue #326, and
  ADR-0028). `orch-to-spec` and `orch-to-tickets`, adapted from
  mattpocock-skills 1.2.3, write the spec and break it into tickets, and are
  usable standalone as `/orchestrator:to-spec` and
  `/orchestrator:to-tickets <issue>`. `orch-plan` (`/orchestrator:plan`) is the
  plugin's own planning entry point; mattpocock's `grilling`, `grill-me`,
  `grill-with-docs`, and `wayfinder` still start planning when installed.
- The planning session's closing question gains a third option, **Blueprint
  only**: publish the spec, offer a spec review, publish the ticket breakdown,
  then stop. A flow adopting the issue, or a quick implementation linking it,
  skips the breakdown that already exists, decided by the new
  `orch.sh ticket exists <parent>`.
- `orch.sh issue publish` applies the `ready-for-agent` role's label and
  verifies the title and label by readback, dying after one failed retry.
- No setup step: a missing `docs/agents/` falls back to GitHub and the
  canonical triage label names. Doctor no longer checks for mattpocock-skills
  or `issue-tracker.md`, and a missing `triage-labels.md` is not a failure.
- Removed: `orch.sh mp-skill` and `ORCHESTRATOR_MATTPOCOCK_ROOT`, which is now
  ignored if set.

## 2.6.8

- The docs linter reads markdown sections through one `md_section` reader,
  and the lens agents' `## Brief` check now uses it (see issue #297). Its
  checks and messages are unchanged.

## 2.6.7

- `phase advance` names the out-param it hands the `require_*` presence
  checks `_unused`, so it reads as discarded (see issue #308).

## 2.6.6

- orch-flow's rule against hand-editing `.orchestrator/state.json` now also
  says `issue`, `budget`, and `flake_rerun_used` change only through
  `orch.sh state set` (see issue #313).

## 2.6.5

- `redo spec` now names its retire directory
  `handoff/pre-redo-spec-YYYYMMDD-HHMMSS/`, the same UTC timestamp shape
  `archive` uses, instead of `…THHMMSSZ` (see issue #312). One `dir_stamp`
  helper in `orch.sh` owns that shape for both commands. Archive directory
  names are unchanged.

## 2.6.4

- `handoff validate` on a missing file now prints `FAIL  handoff not found:
  <file>` on stdout and exits 1, the same shape as an invalid handoff, instead
  of dying. `phase advance` on a missing handoff keeps that FAIL line, and its
  die line now gives only the remedy: `write <file> before leaving the <phase>
  phase` (see issues #316, #309). Both commands share one `handoff_check`
  helper for the not-found check and the FAIL-line relay.

## 2.6.3

- `redo review` and `redo spec` retire their stale handoffs into exactly the
  directory they name, so `redo review`'s implement handoff always pairs with
  `review/pre-redo-N/` (see issues #304, #310). If that directory already
  holds one of the handoffs, redo stops with a message naming it and moves no
  handoff. Its earlier steps have already run by then (for `redo review`: the
  branch retire, PR close, ticket reset and `review retire`; for
  `redo spec --new-issue`, the issue close).

## 2.6.2

- Internal: the phase boundary's `Next:` line is now named by
  `next_phase_cmd`, beside `flow_cmd`, so host-aware command naming lives in
  one place (see issue #307). No output change on any host.

## 2.6.1

- The docs linter no longer pins or bans phrases outside a copy-match (see
  issue #290, ADR-0027). The skills-only stop text is checked only by its
  copy-match against orch-flow's, which is flagged when it carries none. The
  bans on naming the Skill or Agent tool as the step and on `no host can` are
  dropped, and the `no plugin commands` requirement becomes a route check:
  each `/orchestrator:<cmd>` a skill or agent offers must have a
  `commands/<cmd>.md`.

## 2.6.0

- A phase change now validates its handoff (see issue #279). New
  `orch.sh phase advance` leaves spec or implement only once the handoff it
  writes for the next phase validates and the state that phase needs is
  recorded; on a FAIL the phase stays. It refuses at review (use
  `review ready`) and at done. `orch.sh phase boundary` prints the block that
  ends a phase with the host's `Next:` line, and `orch-flow` relays both
  verbatim instead of composing the boundary itself.
- `orch.sh state set` accepts only `issue`, `budget`, and `flake_rerun_used`.
  Any other key, `phase` included, is refused with a message naming the
  command that owns it, so the phase moves only through `phase advance`,
  `review ready`, and redo.
- Every state read goes through one getter with one table of per-key
  defaults. Two visible changes: `state get flake_rerun_used` prints `false`
  rather than an empty line when the flag is unset, and `state get` on a key
  the table does not know now fails (exit 1, `unknown state key: <key>`)
  where it used to print an empty line.
- Redo retires the handoffs it makes stale: `redo review` moves
  `03-implement.md` into `.orchestrator/handoff/pre-redo-N/`, and `redo spec`
  moves `02-spec.md` (and `03-implement.md`) into
  `.orchestrator/handoff/pre-redo-spec-<UTC timestamp>/`.

## 2.5.5

- The orch.sh test suite is split in two (see issue #278, ADR-0027). The
  structural docs rules moved to a new linter, `scripts/test/docs_lint.sh`,
  which also checks required headings and that every backticked `orch-<name>`
  resolves to a skill or agent. The phrase pins and removed-text assertions
  were dropped, and the handoff templates in `orch-handoff` are now checked
  against `handoff validate`. Tests and docs only; no behaviour change.

## 2.5.4

- The glossary's **Finding** entry names its two sources about the change
  together (see issue #249). Docs only; no behaviour change.

## 2.5.3

- The `03-implement.md` handoff template calls the Spec axis by its glossary
  name instead of "Spec review axis" (see issue #241). Docs only; no behaviour
  change.

## 2.5.2

- `orch.sh help` says the `spec` ops refuse once the flow is done and points at
  `issue <op> <n> <file>` (see issue #226). Help text only; no behaviour change.

## 2.5.1

- The Redo section of `orch-flow` says why redo skips the confirmation Abort
  asks for (see issue #62): abort ends the flow with no successor phase, while
  redo always leaves a live flow behind and every transition it makes can be
  undone. Docs only; no behaviour change.

## 2.5.0

- The fixer and closer have tool allowlists (see issue #262, ADR-0026). Both
  declare `tools: [Read, Edit, Write, Grep, Glob, Bash]`, the implementer's
  list, so neither can start sub-agents, invoke a skill, or block on a human.
  The fixer builds a blocking behaviour fix test-first from its own adapted
  copy of `tdd`'s rules instead of invoking `mattpocock-skills:tdd`, and
  `doctor` no longer checks that `tdd` is installed. A test fails if any
  agent loses its `tools:` list or lists `Agent`, `Skill` or `AskUserQuestion`.

## 2.4.0

- On Junie, planning is a nudge, not a guard (see issue #266, ADR-0025). A
  Junie grilling session no longer arms the edit guard, so source edits are
  allowed; the planning message and the closing question on `Implement the
  suggested plan` keep working. The `PreToolUse` `Read` lift ADR-0023 added is
  removed, and the guard's denial names only the `orchestrator:orch-quick-implement`
  Skill call. `docs/junie/AGENTS.md` gains a standing planning section: no
  source edits while planning, and glossary and ADR wording written into the
  plan. `orch.sh init`'s working-tree check is the Junie backstop, and doctor
  reports the edit guard as a capability Junie lacks. Claude Code's guard is
  unchanged.

## 2.3.7

- Junie users can append `docs/junie/AGENTS.md` to `~/.junie/AGENTS.md` (see
  issue #264). It works around
  [JUNIE-5493](https://youtrack.jetbrains.com/issue/JUNIE-5493), whose
  capability filter hides the plugin's custom agents, by stating which agents
  each skill needs. The README gives the append command, and naming the agent
  in your own prompt stays as a fallback. Remove the marker-wrapped snippet
  once JUNIE-5493 is fixed.

## 2.3.6

- Every agent's `tools:` line is a YAML flow list, which Claude Code and Junie
  CLI both read as the allowlist (see issue #204, ADR-0024). On Junie a
  native start of the implementer, whose comma-form list named Skill, got no
  tools at all. The implementer no longer uses the Skill tool: it builds
  test-first from its own adapted copy of `mattpocock-skills` 1.2.3 `tdd`'s
  rules, with no `mp-skill tdd` route. The fixer still invokes `tdd`.

## 2.3.5

- Quick implementation lifts the edit guard on Junie (see issue #260,
  ADR-0023). Junie's `PreToolUse` now carries `session_id`, so the planning
  marker arms the guard there, and nothing on Junie could lift it. The
  quick-implement hook also runs on `PreToolUse` `Read`, and deletes the
  session's marker on a read of this install's
  `skills/orch-quick-implement/SKILL.md` - not a repo checkout's copy. The
  guard's planning denial names both ways to lift it. Doctor no longer
  reports the edit guard as missing on Junie, only as unverified.

## 2.3.0

- Planning records glossary and ADR changes in the spec instead of editing
  them (see issue #186, ADR-0022). `CONTEXT.md`, `CONTEXT-MAP.md` and
  `docs/adr/` leave the planning allowlist: the edit guard denies an edit to
  one while planning with a reason saying to write the exact wording into the
  plan, and `init` refuses a dirty one under its own heading with the same
  redirect. The `01-plan.md` template asks for such changes under
  **Decisions** as verbatim replacement text, and quick implementation puts
  them in the linked issue's body.
- The edit guard and the grilling hook treat a flow at phase `done` as no
  flow, so a finished flow no longer switches planning's protections off.

## 2.2.1

- The glossary's **Ticket subagent** entry no longer says "unmet" twice
  about one criterion (see issue #182).

## 2.2.0

- Quick implementation's single-pass review starts the plugin's own
  `orch-reviewer-standards` and `orch-reviewer-spec` agents instead of
  `mattpocock-skills:code-review` (see issue #189, ADR-0021). A reviewer that
  fails twice stops the run before the PR opens, and the PR body lists every
  declined finding under **Review**. `branch off` now records the base SHA,
  `branch base-sha` prints it, and `quick path` hands out the per-branch
  report directory.
- Nothing in the plugin invokes `code-review` any more, so doctor requires
  only `to-spec`, `to-tickets` and `tdd`, and no longer fails an install
  without `code-review`.

## 2.1.2

- Doctor requires exactly the mattpocock skills the plugin reads (see issue
  #191): `to-spec`, `to-tickets`, `tdd` and `code-review`. It no longer fails
  an install missing `implement` or `handoff`, which nothing reads, and now
  fails one missing `to-tickets` or `tdd`, in every install layout. A test
  keeps doctor's list in step with the skills and agents that invoke them.

## 2.1.1

- ADR-0002 is marked superseded in part by ADR-0018 (see issue #173): the
  Spec axis is reviewed by the plugin's own `orch-reviewer-spec` agent, not
  `code-review`'s Spec sub-agent, and ADR-0002's decision stands. ADR-0018's
  Supersedes paragraph names ADR-0002 in turn, and ADR-0002's title now reads
  "the Spec axis".

## 2.1.0

- Quick implementation offers a spec review of its linked issue before its
  ticket breakdown (see issue #237). It asks on every run, with **Run a spec
  review (Recommended)** and **Skip**. Run follows `orch-spec-review`'s
  standalone entry unchanged, and a review that stops stops quick
  implementation too. `to-tickets` then reads the issue as it stands after the
  review, and the review's host fallbacks also reach the PR body's **Host
  fallbacks**. Skip records nothing. Later steps are renumbered 3-7.
- The grilling hook's closing question is tested to offer exactly two options.

## 2.0.0

Breaking: the standalone spec review's command and skill are renamed
`spec-review`, matching the glossary's **Spec review** and `code-review` (see
issue #235). There is no deprecated alias: the old names no longer exist.

Migration - update any muscle memory, notes, or scripts that name them:

| Old name                        | New name                        |
| ------------------------------- | ------------------------------- |
| `/orchestrator:review-spec`     | `/orchestrator:spec-review`     |
| `orchestrator:orch-review-spec` | `orchestrator:orch-spec-review` |

- The flow's spec phase invokes `orch-spec-review`. A flow already under way
  needs nothing: `orch.sh` never names the skill, and handoffs name it only in
  prose.
- The review loop's reviewer reports are headed `# Spec axis - iteration <NN>`
  and `# Standards axis - iteration <NN>`, so the Spec-axis report is no longer
  called a spec review.
- The skill-name guard in the test suite now flags the old command and skill
  names.

## 1.8.0

- New `orch.sh spec-review begin <n>` starts a standalone spec review (see
  issue #224). It refuses while an active flow holds issue `<n>` - pointing at
  `/orchestrator:next` at phase `spec` and `/orchestrator:redo` at
  `implement` or `review` - and otherwise empties
  `.orchestrator/spec-review/<n>/` and prints its path. It reads `state.json`
  only to compare, works with no state file, and never writes state.
- `orch-review-spec`'s **Standalone spec review** steps call it once, in
  place of the prose guard and the prose `rm -rf` of the working directory.
  The review's refusals and their pointers are unchanged.

## 1.7.2

- `orch.sh doctor --env` detects Junie CLI from `JUNIE_SHIM_PATH`, which Junie
  CLI exports to its agent shell, as well as from `JUNIE_EXTENSION_ROOT` (see
  issue #205). Junie is still checked before Claude Code's signals.

## 1.7.1

- The test suite no longer keeps a verbatim copy of the four spec-review lens
  briefs (see issue #212). It checks structure instead: each lens agent has a
  non-empty `## Brief` section, and `orch-review-spec` carries no
  `**<Lens> brief.**` heading.

## 1.7.0

A spec review can run standalone, against any issue, outside a flow (see
issue #185).

- New command `/orchestrator:review-spec <issue>` runs `orch-review-spec`'s
  new **Standalone spec review** entry. With no number it asks for one; it
  never reads the issue from flow state.
- The standalone entry refuses when a flow that is not `done` holds the same
  issue, pointing at `/orchestrator:next` at phase `spec` and
  `/orchestrator:redo` at `implement` or `review`. It works in
  `.orchestrator/spec-review/<issue>/`, wiped at the start of each run, and
  never writes flow state, handoffs, or `02-spec.md`.
- Consistency, Testability, and Implementability run as in a flow. Fidelity
  has no plan to check against, and is shown as **not run - standalone
  review, no plan to check against**.
- New `orch.sh issue comment <n> <file>` posts a comment with no flow state.
  `spec comment` now delegates to it, and `spec fetch/update/comment` die
  when the flow is `done`, naming the flow's issue and pointing at
  `issue <op> <n>`.
- `CONTEXT.md`'s **Spec review**, **Lens**, and **Phase** entries and
  ADR-0004 describe the standalone review.

## 1.6.0

The spec review's four lenses run as read-only plugin agents (see issue
#177).

- Four new agents, `orch-lens-fidelity`, `orch-lens-consistency`,
  `orch-lens-testability`, and `orch-lens-implementability`, each own their
  lens's brief and the shared reporting rules. Their tools are Read, Grep,
  and Glob only, so a lens started as a plugin agent cannot edit anything.
- `orch-review-spec`'s "The lenses" section is now a lens-to-agent table and
  the spawn rule. Each prompt carries only the paths the lens reads, and each
  lens returns its findings as its reply. The retry rule, per-lens findings,
  the batch, and both changelogs are unchanged.
- On a host that cannot start the plugin's agents natively, the skill takes
  `docs/host-capabilities.md`'s "Start a fresh subagent" fallback with each
  lens's agent file as its brief. That fallback now says a lens loses its
  tool restriction there, and that a lens's report is the findings it
  returns.

## 1.5.11

Junie CLI gets the planning message only when grilling starts, instead of
with every request (see issue #202).

- `hook-grilling.sh` also runs on `UserPromptSubmit`. On Junie it fires when
  the prompt names a grilling entry point (`/grilling`, `$grill-me`,
  `$grill-with-docs`, `/wayfinder`, `/improve-codebase-architecture`), once
  per session and never with a flow active. On Claude Code that entry exits
  silently. When Junie picks grilling on its own, no message is sent.
- On Junie the closing question names Junie's `ask_user` tool. Junie routes
  grilling into its plan mode, whose plan agent ends on Junie's own plan
  screen without asking, so the question is asked again when the human picks
  "Confirm and implement" in a session that grilled.
- The Junie message names the `SKILL.md` files of this install to follow,
  since Junie has no Skill tool. The rest of the planning message is shared
  by both hosts.
- `guidelines/orch-planning.md` is deleted, so Junie no longer pays about 0.5k
  tokens per request for it. `orch.sh doctor --env` on Junie no longer lists
  "Inject context at planning time" as a capability the host lacks.
- The hooks read the repo from Junie's `project_path`, since Junie's `cwd` is
  `~/.junie`.

## 1.5.10

The host capabilities reference states what Junie CLI does with the plugin's
agents (see issue #203).

- Junie CLI loads the plugin's `agents/`, but its capability filter usually
  hides them, and a visible one gets no tools yet (#204). Its **Start a fresh
  subagent** cell is now **Fallback**, not **Unverified**, so `orch.sh doctor
  --env` on Junie lists it under what the host lacks.
- The fallback's first tier covers a host that cannot start the plugin's
  agent natively - it did not load `agents/`, or hid it - so a run on Junie
  records the capability filter as the reason, not "did not load".
- The README's Junie paragraph documents the prompt workaround for the
  filter, which pays off only once #204 is fixed.

## 1.5.9

Skills find `orch.sh` on Junie CLI with their first command (see issue #201).

- Every skill that runs `orch.sh` now looks for the Junie CLI install with
  `ls "$HOME"/.junie/extensions/*/orchestrator/scripts/orch.sh` when
  `CLAUDE_PLUGIN_ROOT` is unset, before the path relative to the skill. More
  than one match stops the skill and shows the human the paths.
- `orch-review`'s plugin-root sentence takes the same step.
- `orch_test.sh`'s resolution lint requires the Junie steps, in order, in
  every file that runs `orch.sh`, and the Junie step inside the plugin-root
  sentence wherever it appears.

## 1.5.8

`orch.sh handoff section` refuses a handoff that repeats the requested
heading (see issue #168).

- `handoff section <file> <heading>` exits non-zero with `repeated section:
  ## <heading> in <file>` when the heading appears more than once, and prints
  no body. It used to print every matching section's body joined together as
  if they were one. A single match and a missing heading behave as before.

## 1.5.7

The review loop says exactly what a reviewer started through the host
fallback loses: the Edit and Write restriction (see issue #167).

- `docs/host-capabilities.md`'s **Start a fresh subagent** fallback and
  ADR-0018 no longer call the named reviewer agents mechanically read-only.
  The reviewers keep Bash, so read-only behaviour through Bash always rested
  on the brief; the fallback loses only the Edit and Write restriction. The
  reviewers' tools are unchanged.

## 1.5.6

The fixer pushes only when it made a commit (see issue #165).

- `orch-fixer`'s **Push** step runs only if its **Commit once** step made a
  commit. A fixer that fixed nothing skips the push, and still writes its
  record and returns `no commit`.

## 1.5.5

The final review record names the section the CI answer goes in: `## CI`
(see issue #159).

- `orch-review`'s **Termination** step 1 appends the answer under `## CI`:
  the word `review ci` printed, its detail lines, and a line saying so if the
  flake rerun was spent. The closer's `## Filed` and the driver's `## Terminal state`
  follow it.
- The record template in `orch-fixer`'s brief shows `## CI`, `## Filed`, and
  `## Terminal state` as termination-only sections, and the fixer is told to
  leave all three out by name.
- `orch-closer`'s **CI result** prompt field points at that section.
  `orch.sh review terminal` still reads only `## Terminal state`.

## 1.5.4

The fixer's brief names its host fallback for the `mattpocock-skills:tdd`
skill, and the host-capability lint covers `agents/` (see issue #157).

- `orch-fixer`'s first step says what to do on a host with no Skill tool:
  `bash "<orch.sh>" mp-skill tdd`, per `docs/host-capabilities.md`'s **Invoke a
  skill from a step**, recorded under the iteration record's **Host
  fallbacks**. `orch-review` now passes the fixer the `orch.sh` path in its
  prompt, as it already did the closer.
- README's "Naming host capabilities" rule names the agent briefs under
  `agents/` alongside skills and commands.
- `orch_test.sh` scans `agents/*.md` with the skill checks; an agent must
  point at `docs/host-capabilities.md` when it invokes a skill.

## 1.5.3

`orch-review`'s clean-iteration record command reads the fixer's brief
through `CLAUDE_PLUGIN_ROOT`, not a `<plugin root>` placeholder (see issue
#155).

- The `sed` command reads `"${CLAUDE_PLUGIN_ROOT}/agents/orch-fixer.md"`, and
  the sentence beside it names the unset fallback: two directories above the
  skill, as for `ORCH`.
- `orch_test.sh` accepts a `"${CLAUDE_PLUGIN_ROOT}/<path>"` in a skill that
  carries that fallback sentence, and fails on any `<plugin root>/`
  placeholder in a skill, command, or guideline.

## 1.5.2

The review loop's vocabulary reads the same in the glossary, `orch-review`
and ADR-0017 (see issue #169, covering #156, #170 and #171).

- The driver's "never edits the change" rule states its one exception: on a
  host with no fresh subagent, the driver does the fixer's and the closer's
  work in its own session and records it as a host fallback.
- **Clean iteration** has one meaning: triage left nothing to fix, so no fixer
  ran. An iteration whose fixer ran but fixed nothing is not clean.
- The glossary's Ready condition names open blocking, whether found in the
  final iteration or carried in, and the missing look, matching the skill.
- `CONTEXT.md` gains **Driver**, **Reviewer**, **Open blocking** and
  **Missing look** entries.

## 1.5.1

A failing full verification is recorded in the implement handoff's
**Verification** section, not under **Deviations** (see issue #184).

- `orch-flow`'s implement phase writes the verification command, its result,
  and on a `fail` the ticket that reported it, all under **Verification**:
  the command alone on the first line, the result on its own line after it.
- `orch-review` takes only that first line as the verification command.
- **Deviations** holds only the tickets' reported deviations, as the handoff
  template defines it. The review loop still treats a failure as blocking.

## 1.5.0

`orch-implementer` finds its spec issue through `orch.sh` instead of calling
the sub-issue endpoint with `gh api` itself (see issue #179).

- New `orch.sh ticket parent <n>` prints a sub-issue's parent issue number, or
  nothing when the issue has no parent, and fails on any gh error.
- The implementer's prompt is now two lines, the ticket number and the path of
  the plugin's `orch.sh`, the same way `orch-closer` receives it. The same
  path serves its `mp-skill tdd` route on a host with no Skill tool, and the
  dispatching skill records that fallback.

## 1.4.2

The closer files only what its own review loop left unfixed, and the driver's
triage is the one owner of the already-filed rule (see issue #164, covering
#172 and #158).

- `orch-closer` gets a **Loop boundary** in its prompt and gathers majors and
  nits only from records numbered above it, leaving earlier loops' records
  alone.
- A finding a later iteration of the same loop fixed is no longer filed.
- The closer no longer checks **Filed** lists itself; it sets aside only what
  triage marked met again.
- **Filed** entries read `#<n> <severity>: <file>:<line> <title>`, and triage's
  **Met again** matches on file, line, and claim instead of the title alone.
  An older entry with no file and line is matched on its title against the
  finding's claim.
- ADR-0020 records the decision and supersedes ADR-0017 in part.

## 1.4.1

Starting a plugin agent is defined once (see issue #181).

- `docs/host-capabilities.md`'s **Start a fresh subagent** fallback is the one
  definition of how a plugin agent is started on a host that cannot start it
  natively: first a fresh general-purpose agent briefed with the agent's file,
  then in-session work that takes the host fallback for any capability the
  brief names. `orch-review`, `orch-flow`, and `orch-quick-implement` point at
  it and keep only where they record the fallback.
- The implement phase and quick implementations now take that first tier too,
  instead of going straight to in-session work on a host that has fresh
  subagents but does not load the plugin's `agents/`.
- `orch-implementer`'s dispatch contract lives once, in the **Starting this
  agent** section of `agents/orch-implementer.md`.

## 1.4.0

Ticket subagents run as the plugin's own `orch-implementer` agent and no
longer review their own work (see issue #176 and
`docs/adr/0019-ticket-subagents-check-acceptance-criteria-and-leave-review-to-the-loop.md`).

- The implement phase and quick implementations start `orch-implementer`
  with only the ticket number. It builds the ticket test-first through
  `mattpocock-skills:tdd`, commits, checks its commits against the ticket's
  acceptance criteria, and returns five lines: `Ticket`, `Commits`,
  `Verification`, `Criteria`, `Deviation`.
- Its tools are Read, Edit, Write, Grep, Glob, Bash, and Skill: it cannot
  start sub-agents or ask the human a question. Per-ticket
  `mattpocock-skills:code-review` is gone; the review loop reviews the whole
  change. Quick implementation's own single-pass review is unchanged.
- `03-implement.md`'s **Already found and fixed** section is now **Unmet
  criteria**: the criteria the ticket subagents reported unmet, for the review
  loop's Spec axis to judge. The implement phase assembles it, **Deviations**,
  and **Verification** from the reports.

## 1.3.0

The review loop's driving session hands its work to fresh plugin agents, so
a loop stays within its context budget (see issue #149,
`docs/adr/0017-the-review-loops-driver-hands-fixing-and-filing-to-fresh-agents.md`
and `docs/adr/0018-the-review-loop-owns-its-reviewer-briefs.md`).

- The plugin ships an `agents/` directory with four agents:
  `orch-reviewer-standards`, `orch-reviewer-spec`, `orch-fixer`, and
  `orch-closer`.
- Two reviewer agents replace `mattpocock-skills:code-review` in the review
  loop. They have no Edit or Write tool, and each writes its report to a file
  and returns one line. The implement phase and quick implementations still
  use `code-review`.
- A fixer is started at most once per iteration, only when triage leaves
  something to fix. It fixes, verifies, commits, pushes, and writes that
  iteration's review record; on a clean iteration the driver writes it. A
  closer is started once at termination to file the unfixed findings and
  comment on the PR. The driver triages, waits on CI, and decides the
  terminal state, and never edits the change.
- `orch.sh handoff section <file> <heading>` prints one section of a handoff,
  so the driver reads only what it needs.
- "Junie" means the Junie CLI throughout the docs. `orch.sh doctor` reports
  the host as `Junie CLI`, and a fresh subagent there is now unverified, not
  missing: the Junie CLI documents custom subagents, but loading them from a
  plugin's `agents/` is unconfirmed (#148). The inline fallback stays.

## 1.2.0

The review loop now fixes what needs no decision, not only what is blocking
(see issue #146 and
`docs/adr/0016-the-review-loop-fixes-what-needs-no-decision.md`).

- A major is fixed unless its fix needs a choice the plan, spec, and
  deviations did not settle, or would change behaviour. A nit is fixed only
  when it is mechanical. Everything else is filed, as before.
- A major or nit on lines the current loop's own fix commits wrote is filed,
  never fixed, and the final iteration fixes only what is blocking.
- A filed issue's "why not fixed" line names the rule that kept it out of the
  loop. Findings a previous loop already filed are left alone and listed for
  the human in the PR comment.
- `orch.sh review file`'s rejection of `blocking` no longer says the loop
  fixes blocking only.

## 1.1.1

The plugin no longer relies on its scripts' execute bit, which some hosts
(Junie) drop on install or update, so the first hook failed with `Permission
denied` (see issue #142 and `docs/host-capabilities.md`, "Execute bit").

- `hooks/hooks.json` runs all three hooks through `bash`.
- Every skill, the README and host capabilities run `bash "$ORCH" …` instead
  of `"$ORCH" …`.
- `scripts/test/hooks_test.sh` fails if a hook command skips `bash`, and runs
  each hook at mode 644. `scripts/test/orch_test.sh` fails if a skill,
  command, guideline, the README or host capabilities runs `orch.sh` without
  `bash`.

## 1.1.0

Flows and quick implementations can now work against a **base branch** other
than the default, such as `uat` or a long-running feature branch, and a
**release PR** carries it back into the default branch (see issue #135 and
`docs/adr/0015-a-non-default-base-refers-its-issue-and-the-release-pr-closes-it.md`).
With nothing set, every fork and PR works exactly as before.

- `orch.sh base set <branch>`, `base show` and `base clear` set, print and
  remove the base branch. `base set` refuses a branch `origin` does not have.
  The setting lives in the clone's local git config (`orchestrator.base`): it
  is shared by every worktree, never committed, and kept through `abort` and
  archiving.
- A flow records its base branch in `state.json` at `init`, and `branch
  create` and `pr open` fork from and target it, so changing the setting
  mid-flow never moves that flow's PR. A flow started before this release
  uses the default branch.
- `branch off` forks a quick implementation from the base branch and records
  it on the branch (`branch.<name>.orchestrator-base`), and `pr publish`
  targets it.
- Forking stops with an error when `origin` says the base branch does not
  exist, and falls back to the local copy only when `origin` can't be reached.
- A PR into the default branch still starts with `Closes #N`. A PR into any
  other base branch starts with `Refs #N`, since GitHub would not close the
  issue on merge anyway.
- `orch.sh pr release [--force] <title> <body-file>` and
  `/orchestrator:release` (skill `orch-release`) open the release PR: a
  non-draft PR from the base branch into the default branch, with one
  `Closes #N` line per still-open issue referenced by any PR merged into the
  base branch. It refuses on the default branch, while a release PR is
  already open, and with nothing to close unless `--force`.
- `status` prints a `base:` line for the active flow.
- `doctor` reports the base branch in effect and where it came from, FAILs
  when a set base branch is gone from `origin`, and warns when `origin` can't
  be reached to check.

## 1.0.0

Breaking: every orchestrator skill now carries an `orch-` prefix, whatever the
host (see `docs/adr/0014-orchestrator-skills-carry-an-orch-prefix.md`). Bare
skill names collide on hosts that list skills without a plugin namespace, such
as Junie, where orchestrator's `handoff` shadowed mattpocock's.

Migration - update any muscle memory, notes, or scripts that name a skill:

| Old name                       | New name                            |
| ------------------------------ | ----------------------------------- |
| `orchestrator:flow`            | `orchestrator:orch-flow`            |
| `orchestrator:handoff`         | `orchestrator:orch-handoff`         |
| `orchestrator:review`          | `orchestrator:orch-review`          |
| `orchestrator:review-spec`     | `orchestrator:orch-review-spec`     |
| `orchestrator:quick-implement` | `orchestrator:orch-quick-implement` |

The slash commands (`/orchestrator:start`, `/orchestrator:next`, and so on) are
unchanged. The skill directories moved from `skills/<name>/` to
`skills/orch-<name>/`.

A flow started on 1.0.0 needs a `## Host fallbacks` section in every handoff
(`01-plan.md`, `02-spec.md`, `03-implement.md`), and `handoff validate` /
`doctor --flow` fail without one. A flow already under way when you upgrade is
exempt, so it finishes as it would have on 0.x.

Also new in 1.0.0 (see issue #121):

- Junie is supported as a second host. `docs/host-capabilities.md` maps each
  capability the skills rely on to each host, with documented fallbacks.
- Skills find `orch.sh` relative to their own directory when
  `CLAUDE_PLUGIN_ROOT` is unset.
- mattpocock-skills are found in Claude's plugin cache, Junie's extension
  cache, or the `skills` CLI store (`~/.agents`), or wherever
  `ORCHESTRATOR_MATTPOCOCK_ROOT` points.
- `orch.sh init` refuses to start a flow while the working tree has changes
  outside the planning allowlist.
- Doctor reports the detected host (override with `ORCHESTRATOR_HOST`) and the
  capabilities it lacks.
- `guidelines/orch-planning.md` carries the planning nudge on Junie.
