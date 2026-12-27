// The dashboard's page: asks the server for its data every ten seconds while
// the page is visible, and shows it. Whatever the data holds goes into the page
// as text (element's children are strings or elements), never as markup.
"use strict";

const ASK_EVERY_MS = 10_000;
const ANSWER_WITHIN_MS = 8_000;
const LISTED_MAX = 5; // the most waiting PRs that are not folded behind a line
const USAGE_FRESH_SECONDS = 3600; // an older reading of the usage shows its age

const STATES = {
  "reporting": (repo) => `reporting, ${ago(repo.age)}`,
  "silent": (repo) => `not reporting for ${duration(repo.age)}`,
  "needs-update": () => "needs an update",
  "broken": () => "its status file cannot be read",
};
const STATES_OF_HISTORY = {
  "needs-update": "needs an update",
  "broken": "its history cannot be read",
};
const PAUSES = { usage: "usage pause", github: "GitHub pause", early: "early GitHub pause" };
const KINDS = {
  question: "asks a question",
  replied: "answered, take the needs-human label off",
  stop: "stopped",
  unknown: "needs you, its comments are not read yet",
};
const REASONS = {
  "no-place": "no free place",
  "blocked": "waiting on",
  "pause": "held by a pause",
  "ending": "an earlier session is still ending",
  "ci": "held over failing CI, see the watcher's log",
};
// What the merge queue leaves a base branch in: <of> is that branch as the line names it.
const WORK_STATES = {
  "other-clone": () => "waiting for another autopilot's batch",
  "leftover": () => "waiting for a leftover batch branch to be deleted",
  "held": ({ of, failing }) => `held, ${of} CI is failing: ${failing.join(", ")}`,
  "settling": () => "waiting for the base branch to settle after a merge",
  "conflict": () => "a conflict is being resolved",
  "giving-up": () => "the batch is being given up",
  "session": () => "waiting for a session",
  "syncing": () => "being synced with its base branch",
  "rerun": () => "its failed CI is being rerun",
  "ci": () => "waiting for CI",
  "merging": () => "being merged",
  "splitting": () => "a failed batch is being split",
};
// Why an approved PR is left out. Those of a batch are as they were when it was built.
const LEFT_OUT = {
  "base-conflict": "conflicts with its base branch, and no session is resolving that yet",
  "conflict-in-session": "conflicts with its base branch, and a session is resolving that",
  "split": "a failed batch is being split, and the PRs under test go first",
  "batch-conflict": "left out: it conflicts with a PR of the batch",
  "checks-failed": "left out: its own checks had failed",
  "checks-running": "left out: its own checks were still running",
  "no-checks": "left out: its own checks were missing",
  "workflows": "left out: it changes workflow files",
  "batch-full": "left out: the batch is full",
  "session": "left out: its issue was claimed or in a session",
  "unread": "left out: it could not be read",
  "landed": "left out: its base branch had its commits already",
  "approved-later": "approved after the batch was built",
};
const RESULTS = {
  finished: "finished",
  continues: "goes on in another session",
  asked: "asked you",
  failed: "failed",
  limited: "stopped at a limit",
  unknown: "result unknown",
};
const STAGES = ["spec", "implement", "review"];
const EMPTY = {
  needs_human: "Nothing needs you.",
  running: "Nothing is running.",
  up_next: "Nothing is waiting to start.",
  done: "No flow became done.",
  other_sessions: "No other session ended.",
};
const DETAILS = { needs_human: needsHumanDetails, running: runningDetails, up_next: upNextDetails };

let data = null; // the server's last answer
let answeredAt = null; // when it came
let chosen = null; // the project the page is narrowed to
let releases = []; // the changelog entries last asked for, the newest first
const shownSteps = new Set(); // the running issues whose last steps are shown
const shownLists = new Set(); // the lists of the section Merging that are shown
const shownReleases = new Set(); // the projects whose changelog entries are shown
let asking = false;
let timer = null;

// --- words -------------------------------------------------------------------

// What <table> holds for <word>, a volume's, else <fallback>. Only the table's own
// keys count: every object inherits others, such as valueOf.
function wordOf(table, word, fallback) {
  return Object.hasOwn(table, word) ? table[word] : fallback;
}

function duration(seconds) {
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  if (minutes < 1) return `${seconds} s`;
  if (hours < 1) return `${minutes} min`;
  if (hours < 48) return `${hours} h ${minutes % 60} min`;
  return `${Math.floor(hours / 24)} days`;
}

function ago(seconds) {
  return `${duration(seconds)} ago`;
}

function clockTime(date) {
  const time = { hour: "2-digit", minute: "2-digit" };
  if (date.toDateString() === new Date().toDateString()) return date.toLocaleTimeString([], time);
  return date.toLocaleString([], { weekday: "short", day: "numeric", month: "short", ...time });
}

function waitingText({ waiting }) {
  return waiting === null ? "" : `, of which ${duration(waiting)} waiting`;
}

function repoName(repo) {
  return repo.repo ?? repo.project;
}

function withoutOwner(name) {
  return name.slice(name.lastIndexOf("/") + 1);
}

// The name on the button of <repo>: without its owner, unless another repo
// would then have the same name.
function shortName(repo) {
  const short = withoutOwner(repoName(repo));
  const alike = data.repos.filter((other) => withoutOwner(repoName(other)) === short);
  return alike.length > 1 ? repoName(repo) : short;
}

// --- elements ----------------------------------------------------------------

function element(tag, className, ...children) {
  const made = document.createElement(tag);
  made.className = className;
  made.append(...children);
  return made;
}

function link(text, url) {
  if (url === null) return text;
  const made = element("a", "", text);
  made.href = url;
  return made;
}

function phaseText(item) {
  if (item.phase === "sync") return "sync session";
  return item.phase ?? "phase unknown";
}

// The links to <references>, with a comma between two.
function links(references) {
  return references.flatMap(({ name, url }, at) => [...(at ? [", "] : []), link(name, url)]);
}

// A button of <children> that does <act> when it is tapped. <name> tells it
// from every other one, whenever the page is shown anew.
function control(name, className, children, act) {
  const button = element("button", className, ...children);
  button.type = "button";
  button.dataset.control = name;
  button.addEventListener("click", () => {
    act();
    show();
  });
  return button;
}

// A control that shows and hides what belongs to <key>, which is in the set
// <shown> while it is shown.
function expander(name, className, children, shown, key) {
  const isOpen = shown.has(key);
  const button = control(name, className, children, () => {
    if (isOpen) shown.delete(key);
    else shown.add(key);
  });
  button.setAttribute("aria-expanded", String(isOpen));
  return button;
}

function note(text) {
  return element("li", "note quiet", text);
}

// One quiet line of <parts>, each a list of an element's children.
function quietLine(parts) {
  return element("p", "quiet", ...parts.flatMap((part, at) => (at ? [" · ", ...part] : part)));
}

// The stages of <times> side by side, each with its time.
function stagesRow(times) {
  return element("div", "stages", ...STAGES.map((stage) => {
    const time = times.stages[stage];
    return element("span", `stage ${stage}`, `${stage} ${time === null ? "–" : duration(time)}`);
  }));
}

function stagesSum(times) {
  return STAGES.reduce((sum, stage) => sum + (times.stages[stage] ?? 0), 0);
}

// The stages of <times> as one bar, as wide as the section where they took
// <longest> seconds together. The row of stages says the same in words.
function stagesBar(times, longest) {
  const bar = element("div", "bar", ...STAGES.map((stage) => {
    const part = element("span", stage);
    part.style.width = `${(100 * (times.stages[stage] ?? 0)) / Math.max(longest, 1)}%`;
    return part;
  }));
  bar.setAttribute("aria-hidden", "true");
  return bar;
}

// --- the sections ------------------------------------------------------------

function pauseText({ kind, until }) {
  const end = new Date(until ?? NaN);
  const word = wordOf(PAUSES, kind, "pause");
  return Number.isNaN(end.getTime()) ? word : `${word} until ${clockTime(end)}`;
}

function hasEnded({ until }) {
  return until !== null && new Date(until) <= new Date();
}

// What the card of <repo> says of its watcher's limit pauses.
function cardPauses(repo) {
  if (repo.parts.pauses === null) return "pauses: no data yet";
  const held = repo.pauses.map(pauseText);
  if (!repo.parts.pauses.old) return held.join(", ");
  // Old data shows its age even where it names no pause: one may hold by now.
  return [held.join(", ") || "no pause", `as of ${ago(repo.parts.pauses.age)}`].join(", ");
}

function hasStatus(repo) {
  return repo.state === "reporting" || repo.state === "silent";
}

// What is wrong with the watcher of <repo> and with its history, in words. That
// both need an update is one problem; that neither can be read is two.
function stateProblems(repo) {
  const problems = repo.state === "reporting" ? [] : [STATES[repo.state](repo)];
  const isSaid = repo.state === "needs-update" && repo.history === "needs-update";
  if (repo.history !== "known" && !isSaid) problems.push(STATES_OF_HISTORY[repo.history]);
  return problems;
}

function stateText(repo) {
  const reporting = repo.state === "reporting" ? [STATES.reporting(repo)] : [];
  return [...reporting, ...stateProblems(repo)].join(", ");
}

function isFine(repo) {
  return !stateProblems(repo).length;
}

function isBehind(repo) {
  return repo.behind !== null && repo.behind > 0;
}

function versionText(repo) {
  if (repo.version === null) return "version unknown";
  const version = `version ${repo.version}`;
  if (repo.behind === null) return version;
  if (repo.behind === 0) return `${version}, up to date`;
  return `${version}, ${repo.behind} ${repo.behind === 1 ? "release" : "releases"} behind`;
}

// The version line of <repo>: where it is behind, a button that shows and
// hides the changelog entries since its version.
function versionLine(repo) {
  if (!isBehind(repo)) return versionText(repo);
  const button = expander(`version ${repo.project}`, "version", [versionText(repo)],
    shownReleases, repo.project);
  button.addEventListener("click", refreshReleases);
  return button;
}

// Whether the entries at hand are the ones the version line of <repo> counts.
function hasReleases(repo) {
  return releases[0]?.version === data.newest.version && releases.length >= repo.behind;
}

// The changelog entries since the version of <repo>, once they are at hand.
function releaseEntries(repo) {
  if (!hasReleases(repo)) {
    return [element("p", "release quiet", "The changelog entries are not here yet.")];
  }
  return releases.slice(0, repo.behind).map(({ version, text }) => (
    element("div", "release", element("h3", "", version), element("p", "", text))));
}

// What the button of <repo> says of its pauses. That their data is old or
// missing goes without saying where the watcher does not report.
function buttonPauses(repo) {
  // A watcher that stopped reporting leaves pauses that have ended since.
  const words = repo.pauses.filter((pause) => !hasEnded(pause)).map(pauseText);
  if (repo.state !== "reporting") return words;
  if (repo.parts.pauses === null) return ["no data on pauses yet"];
  if (repo.parts.pauses.old) words.push(`data on pauses from ${ago(repo.parts.pauses.age)}`);
  return words;
}

// The button of <repo>: a mark, its name and what is not normal. Its name for
// screen readers tells that a watcher reports too.
function repoButton(repo) {
  const isChosen = repo.project === chosen;
  const name = shortName(repo);
  const asides = buttonPauses(repo);
  if (isBehind(repo)) asides.push(`${repo.behind} behind`);
  const words = [...stateProblems(repo), ...asides];

  const title = element("span", "title",
    element("span", "mark", isFine(repo) ? "●" : "▲"), element("span", "name", name));
  const children = [title];
  if (words.length) children.push(element("span", "state quiet", words.join(", ")));
  const button = control(`repo ${repo.project}`, isFine(repo) ? "repo" : "repo alarm", children,
    () => {
      chosen = isChosen ? null : repo.project;
    });
  button.setAttribute("aria-pressed", String(isChosen));
  button.setAttribute("aria-label", [name, stateText(repo), ...asides].join(", "));
  return button;
}

// Shows the card of <repo>, the one the page is narrowed to, or hides it where
// <repo> is undefined: the page is narrowed to none.
function showChosenRepo(repo) {
  const card = document.getElementById("chosen_repo");
  card.hidden = repo === undefined;
  if (repo === undefined) return;
  card.className = isFine(repo) ? "" : "alarm";
  const details = [
    element("p", "name", repoName(repo)),
    element("p", "state", stateText(repo))];
  if (hasStatus(repo)) {
    const version = versionLine(repo);
    const pauses = cardPauses(repo);
    details.push(quietLine(pauses ? [[version], [pauses]] : [[version]]));
  }
  document.getElementById("chosen_details").replaceChildren(...details);
  const isOpen = isBehind(repo) && shownReleases.has(repo.project);
  document.getElementById("chosen_releases").replaceChildren(
    ...(isOpen ? releaseEntries(repo) : []));
}

function showUsage() {
  const { usage } = data;
  const line = document.getElementById("usage");
  line.hidden = usage === null;
  if (usage === null) return;
  const words = [`${usage.percent}% of the weekly Claude usage`];
  const end = new Date(usage.resets_at ?? NaN);
  if (!Number.isNaN(end.getTime())) {
    words.push(`${end > new Date() ? "resets" : "was reset"} ${clockTime(end)}`);
  }
  if (usage.age > USAGE_FRESH_SECONDS) words.push(`read ${ago(usage.age)}`);
  line.textContent = words.join(" · ");
}

function showVersions() {
  const { newest, dashboard_version: own } = data;
  const line = document.getElementById("newest");
  line.hidden = newest === null;
  if (newest !== null) {
    line.textContent = `Newest plugin version: ${newest.version}, read ${ago(newest.age)}`;
  }
  document.getElementById("dashboard_version").textContent =
    `Dashboard version ${own ?? "unknown"}`;
}

function needsHumanDetails(item) {
  const kind = link(wordOf(KINDS, item.kind, "needs you"), item.comment_url);
  return item.age === null ? [[kind]] : [[kind], [ago(item.age)]];
}

function runningDetails(item) {
  const details = [];
  if (item.times !== null) {
    details.push([`${duration(item.times.total)} so far${waitingText(item.times)}`]);
  }
  if (item.age !== null) details.push([`session started ${ago(item.age)}`]);
  if (item.tickets.length) details.push(["building ", ...links(item.tickets)]);
  if (item.alive === false) details.push(["its process is not running"]);
  return details;
}

function stepText({ tool, text }) {
  if (tool === null) return text;
  return text === null ? tool : `${tool}: ${text}`;
}

// The current step of the running <item>, which shows the last ones when it is
// tapped; nothing where none is known.
function runningSteps(item) {
  if (!item.steps.length) return [];
  const name = `${item.project} #${item.issue}`;
  const current = element("span", "current", stepText(item.steps[item.steps.length - 1]));
  const button = expander(`steps ${name}`, "", [current], shownSteps, name);
  if (!shownSteps.has(name)) return [button];
  const steps = item.steps.map((step) => element("li", "", stepText(step)));
  return [button, element("ol", "steps", ...steps)];
}

function upNextDetails(item) {
  const reason = wordOf(REASONS, item.reason, "not started");
  return [item.blockers.length ? [`${reason} `, ...links(item.blockers)] : [reason]];
}

// The line of <item> that links to <url> as <name>, its title behind it.
function titleLine(item, name, url) {
  const title = item.title === null ? [] : [" ", item.title];
  return element("p", "", link(name, url), ...title);
}

function issueLine(item) {
  return titleLine(item, `#${item.issue}`, item.url);
}

function itemEntry(section, item, repo) {
  const entry = element("li", "", issueLine(item),
    quietLine([[repoName(repo)], [phaseText(item)], ...DETAILS[section](item)]));
  if (section !== "running") return entry;
  if (item.times !== null) entry.append(stagesRow(item.times));
  entry.append(...runningSteps(item));
  return entry;
}

function mergedEntry(item, repo) {
  const details = [[`merged ${ago(item.age)}`]];
  if (item.batch_pr !== null) {
    details.push(["in the batch ", link(item.batch_pr.name, item.batch_pr.url)]);
  }
  return prEntry(item, repo, details);
}

// A PR with its links, and <details> behind them.
function prEntry(item, repo, details = []) {
  return element("li", "", titleLine(item, `PR ${item.pr.name}`, item.pr.url),
    quietLine([[repoName(repo)], ["issue ", link(`#${item.issue}`, item.url)], ...details]));
}

// The line that says <words> of the list <name> and shows its <entries> when it
// is tapped.
function listLine(name, words, entries) {
  const line = element("li", "", expander(name, "", [words], shownLists, name));
  if (shownLists.has(name)) line.append(element("ol", "steps", ...entries));
  return line;
}

function mergedWords(merged) {
  return `${merged.length} merged in the last 24 hours, the last one ${ago(merged[0].age)}`;
}

function unapprovedWords({ length }) {
  return length === 1
    ? "1 finished PR waits for your approval" : `${length} finished PRs wait for your approval`;
}

function approvedEntry(item, repo) {
  const details = [[`into ${item.base}`]];
  if (item.in_batch) details.push(["in the batch being tested"]);
  if (item.reason !== null) details.push([wordOf(LEFT_OUT, item.reason, "left out")]);
  return prEntry(item, repo, details);
}

// What the line of the work <item> says after what it names: that a failed batch is
// being split, the state in words, and for how long.
function workWords(item) {
  const of = item.prs.length ? `${item.base}'s` : "its";
  const state = wordOf(WORK_STATES, item.state, () => "at work");
  const words = [state({ of, failing: item.failing })];
  if (item.splitting && item.state !== "splitting") words.unshift(WORK_STATES.splitting());
  if (item.failing.length && item.state !== "held") {
    words.push(`${of} CI is failing: ${item.failing.join(", ")}`);
  }
  if (item.age !== null) words.push(duration(item.age));
  return words.join(", ");
}

// The work under way on a base branch: a batch, which opens to its PRs when it is
// tapped, one PR by its title, or with neither the branch.
function workEntry(item, repo) {
  const words = workWords(item);
  const details = [[repoName(repo)]];
  if (item.prs.length) details.push([`into ${item.base}`]);
  if (item.batch_pr !== null) {
    details.push(["batch ", link(`PR ${item.batch_pr.name}`, item.batch_pr.url)]);
  }
  if (!item.prs.length) {
    return element("li", "", element("p", "", `${item.base}: ${words}`), quietLine(details));
  }
  if (item.prs.length === 1) {
    const [pr] = item.prs;
    const line = titleLine(pr, `PR ${pr.pr.name}`, pr.pr.url);
    line.append(`: ${words}`);
    details.push(["issue ", link(`#${pr.issue}`, pr.url)]);
    return element("li", "", line, quietLine(details));
  }
  const entry = listLine(`work ${item.project} ${item.base}`,
    `Batch of ${item.prs.length}: ${words}`,
    item.prs.map((pr) => prEntry(pr, repo)));
  entry.firstChild.after(quietLine(details));
  return entry;
}

// The approved PRs in the queue's order, more than LISTED_MAX of them folded.
function approvedLines(approved, repoOf) {
  const entries = approved.map((item) => approvedEntry(item, repoOf(item)));
  if (entries.length <= LISTED_MAX) return entries;
  return [listLine("approved", `${entries.length} approved PRs in the merge queue`, entries)];
}

// The section Merging, hidden while it has nothing to show.
function showMergeQueue(repoOf, isShown) {
  const { work, approved, merged, unapproved } = Object.fromEntries(
    Object.entries(data.merge_queue).map(([name, items]) => [name, items.filter(isShown)]));
  const lines = [...work.map((item) => workEntry(item, repoOf(item))),
    ...approvedLines(approved, repoOf)];
  if (merged.length) {
    lines.push(listLine("merged", mergedWords(merged),
      merged.map((item) => mergedEntry(item, repoOf(item)))));
  }
  if (unapproved.length) {
    lines.push(listLine("unapproved", unapprovedWords(unapproved),
      unapproved.map((item) => prEntry(item, repoOf(item)))));
  }
  document.getElementById("merge_queue").hidden = !lines.length;
  fill("merge_queue", lines);
}

function doneEntry(item, repo, longest) {
  return element("li", "",
    issueLine(item),
    quietLine([[repoName(repo)], [`${duration(item.times.total)}${waitingText(item.times)}`],
      [`done ${ago(item.age)}`]]),
    stagesBar(item.times, longest),
    stagesRow(item.times));
}

function sessionEntry(item, repo) {
  return element("li", "",
    issueLine(item),
    quietLine([[repoName(repo)], [phaseText(item)], [wordOf(RESULTS, item.result, RESULTS.unknown)],
      [`ran ${duration(item.time)}`], [`ended ${ago(item.age)}`]]));
}

function typicalEntry({ flows, times }, repo) {
  if (times === null) {
    return note(`${repoName(repo)}: not enough flows yet, ${flows} done in the last 30 days`);
  }
  const row = (tag, ...texts) => element("tr", "",
    ...texts.map((text) => element(tag, "", text)));
  const rows = [...STAGES, "total"].map((name) => {
    const typical = times[name];
    const values = typical === null
      ? ["–", "–"] : [duration(typical.median), duration(typical.slow)];
    return row("td", name, ...values);
  });
  return element("li", "", element("table", "",
    element("caption", "", `${repoName(repo)}, ${flows} flows in the last 30 days`),
    row("th", "", "median", "slowest tenth exceeds"), ...rows));
}

// Which of <repos> have no history to show anything of, and why.
function historyNotes(repos) {
  return repos.filter((repo) => repo.history !== "known")
    .map((repo) => note(`${repoName(repo)}: ${STATES_OF_HISTORY[repo.history]}`));
}

function showHistory(repos, repoOf, isShown) {
  const [done, others, typical] = [data.done, data.other_sessions, data.typical_times]
    .map((items) => items.filter(isShown));
  const longest = Math.max(...done.map((item) => stagesSum(item.times)));
  // With no history known, nothing says that there was nothing.
  const isKnown = !repos.length || repos.some((repo) => repo.history === "known");
  const emptyNote = (section, items) => (items.length || !isKnown ? [] : [note(EMPTY[section])]);
  fill("done", [...done.map((item) => doneEntry(item, repoOf(item), longest)),
    ...emptyNote("done", done), ...historyNotes(repos)]);
  fill("other_sessions", [...others.map((item) => sessionEntry(item, repoOf(item))),
    ...emptyNote("other_sessions", others), ...historyNotes(repos)]);
  fill("typical_times", [...typical.map((item) => typicalEntry(item, repoOf(item))),
    ...(repos.length ? [] : [note("There are no done flows.")]), ...historyNotes(repos)]);
}

// What <section> says of the data behind it: which of <repos> have none yet,
// which have old data, and that there is nothing to show.
function sectionNotes(section, repos, isEmpty) {
  const notes = [];
  for (const repo of repos.filter(hasStatus)) {
    const part = repo.parts[section];
    if (part === null) notes.push(`${repoName(repo)}: no data yet`);
    else if (part.old) notes.push(`${repoName(repo)}: data from ${ago(part.age)}`);
  }
  const isKnown = repos.length === 0 || repos.some((repo) => repo.parts[section] !== null);
  if (isEmpty && isKnown) notes.unshift(EMPTY[section]);
  else if (isEmpty && !notes.length) notes.push("No data yet.");
  return notes.map(note);
}

function fill(section, entries) {
  document.querySelector(`#${section} ul`).replaceChildren(...entries);
}

function show() {
  const byProject = new Map(data.repos.map((repo) => [repo.project, repo]));
  if (!byProject.has(chosen)) chosen = null;
  const focused = document.activeElement?.dataset.control;

  fill("repos", data.repos.length
    ? data.repos.map((repo) => element("li", "", repoButton(repo)))
    : [note("There are no autopilots on this machine.")]);
  showChosenRepo(byProject.get(chosen));
  showUsage();
  const repoOf = ({ project }) => byProject.get(project);
  const isShown = ({ project }) => chosen === null || project === chosen;
  for (const section of Object.keys(DETAILS)) {
    const items = data[section].filter(isShown);
    fill(section, [
      ...items.map((item) => itemEntry(section, item, repoOf(item))),
      ...sectionNotes(section, data.repos.filter(isShown), !items.length)]);
  }
  showMergeQueue(repoOf, isShown);
  showHistory(data.repos.filter(isShown), repoOf, isShown);
  showVersions();
  document.getElementById("sections").hidden = false;

  // The entries are new elements: the button that had the focus gets it back.
  for (const button of document.querySelectorAll("#sections button")) {
    if (button.dataset.control === focused) button.focus({ preventScroll: true });
  }
}

// --- asking the server -------------------------------------------------------

function showProblem(isAnswered) {
  const problem = document.getElementById("problem");
  problem.hidden = isAnswered;
  if (isAnswered) return;
  problem.textContent = "The server does not answer."
    + (answeredAt === null ? "" : ` This is what it said at ${clockTime(answeredAt)}.`);
}

async function answer(path) {
  try {
    const response = await fetch(path, {
      cache: "no-store", signal: AbortSignal.timeout(ANSWER_WITHIN_MS),
    });
    return response.ok ? await response.json() : null;
  } catch {
    // No connection, no answer in time or half of one: the page says so.
    return null;
  }
}

// Asks for the changelog entries where a repo's are to be shown and are not at
// hand.
async function refreshReleases() {
  const isMissing = data.repos.some((repo) => isBehind(repo) && shownReleases.has(repo.project)
    && !hasReleases(repo));
  if (!isMissing) return;
  const answered = await answer("changelog.json");
  if (answered === null) return;
  releases = answered.releases;
  show();
}

async function refresh() {
  clearTimeout(timer);
  if (asking) return;
  asking = true;
  const answered = await answer("data.json");
  asking = false;
  if (!document.hidden) timer = setTimeout(refresh, ASK_EVERY_MS);
  if (answered !== null) {
    data = answered;
    answeredAt = new Date();
    show();
    refreshReleases();
  }
  showProblem(answered !== null);
}

function visibilityChanged() {
  if (document.hidden) clearTimeout(timer);
  else refresh();
}

document.addEventListener("visibilitychange", visibilityChanged);
visibilityChanged();
