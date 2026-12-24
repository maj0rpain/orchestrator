// The dashboard's page: asks the server for its data every ten seconds while
// the page is visible, and shows it. Whatever the data holds goes into the page
// as text (element's children are strings or elements), never as markup.
"use strict";

const ASK_EVERY_MS = 10_000;
const ANSWER_WITHIN_MS = 8_000;

const STATES = {
  "reporting": (repo) => `reporting, ${ago(repo.age)}`,
  "silent": (repo) => `not reporting, last ${ago(repo.age)}`,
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
const opened = new Set(); // the running issues whose last steps are shown
let asking = false;
let timer = null;

// --- words -------------------------------------------------------------------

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

function pausesText(repo) {
  if (repo.parts.pauses === null) return "pauses: no data yet";
  const held = repo.pauses.map(({ kind, until }) => {
    const end = new Date(until ?? NaN);
    const word = PAUSES[kind] ?? "pause";
    return Number.isNaN(end.getTime()) ? word : `${word} until ${clockTime(end)}`;
  });
  if (held.length && repo.parts.pauses.old) held.push(`as of ${ago(repo.parts.pauses.age)}`);
  return held.join(", ");
}

function hasStatus(repo) {
  return repo.state === "reporting" || repo.state === "silent";
}

function stateText(repo) {
  const state = STATES[repo.state](repo);
  if (repo.history === "known" || repo.history === repo.state) return state;
  return `${state}, ${STATES_OF_HISTORY[repo.history]}`;
}

function repoEntry(repo) {
  const isChosen = repo.project === chosen;
  const words = [
    element("span", "name", repoName(repo)),
    element("span", "state", stateText(repo))];
  const button = control(`repo ${repo.project}`, "", words, () => {
    chosen = isChosen ? null : repo.project;
  });
  button.setAttribute("aria-pressed", String(isChosen));
  const entry = element("li", `repo ${repo.state}${isChosen ? " chosen" : ""}`, button);
  if (hasStatus(repo)) {
    const version = repo.version === null ? "version unknown" : `version ${repo.version}`;
    const pauses = pausesText(repo);
    entry.append(quietLine(pauses ? [[version], [pauses]] : [[version]]));
  }
  return entry;
}

function usageEntry(usage) {
  const details = [];
  const end = new Date(usage.resets_at ?? NaN);
  if (!Number.isNaN(end.getTime())) {
    details.push([`${end > new Date() ? "resets" : "was reset"} ${clockTime(end)}`]);
  }
  details.push([`read ${ago(usage.age)}`]);
  return element("li", "",
    element("p", "", `${usage.percent}% of the weekly Claude usage`), quietLine(details));
}

function needsHumanDetails(item) {
  const kind = link(KINDS[item.kind] ?? "needs you", item.comment_url);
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
  const isOpen = opened.has(name);
  const current = element("span", "current", stepText(item.steps[item.steps.length - 1]));
  const button = control(`steps ${name}`, "", [current], () => {
    if (isOpen) opened.delete(name);
    else opened.add(name);
  });
  button.setAttribute("aria-expanded", String(isOpen));
  if (!isOpen) return [button];
  const steps = item.steps.map((step) => element("li", "", stepText(step)));
  return [button, element("ol", "steps", ...steps)];
}

function upNextDetails(item) {
  const reason = REASONS[item.reason] ?? "not started";
  return [item.blockers.length ? [`${reason} `, ...links(item.blockers)] : [reason]];
}

function issueLine(item) {
  const title = item.title === null ? [] : [" ", item.title];
  return element("p", "", link(`#${item.issue}`, item.url), ...title);
}

function itemEntry(section, item, repo) {
  const entry = element("li", "", issueLine(item),
    quietLine([[repoName(repo)], [phaseText(item)], ...DETAILS[section](item)]));
  if (section !== "running") return entry;
  if (item.times !== null) entry.append(stagesRow(item.times));
  entry.append(...runningSteps(item));
  return entry;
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
    quietLine([[repoName(repo)], [phaseText(item)], [RESULTS[item.result] ?? RESULTS.unknown],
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
    ? data.repos.map(repoEntry) : [note("There are no autopilots on this machine.")]);
  const repoOf = ({ project }) => byProject.get(project);
  document.getElementById("usage").hidden = data.usage === null;
  fill("usage", data.usage === null ? [] : [usageEntry(data.usage)]);
  const isShown = ({ project }) => chosen === null || project === chosen;
  for (const section of Object.keys(DETAILS)) {
    const items = data[section].filter(isShown);
    fill(section, [
      ...items.map((item) => itemEntry(section, item, repoOf(item))),
      ...sectionNotes(section, data.repos.filter(isShown), !items.length)]);
  }
  showHistory(data.repos.filter(isShown), repoOf, isShown);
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

async function answer() {
  try {
    const response = await fetch("data.json", {
      cache: "no-store", signal: AbortSignal.timeout(ANSWER_WITHIN_MS),
    });
    return response.ok ? await response.json() : null;
  } catch {
    // No connection, no answer in time or half of one: the page says so.
    return null;
  }
}

async function refresh() {
  clearTimeout(timer);
  if (asking) return;
  asking = true;
  const answered = await answer();
  asking = false;
  if (!document.hidden) timer = setTimeout(refresh, ASK_EVERY_MS);
  if (answered !== null) {
    data = answered;
    answeredAt = new Date();
    show();
  }
  showProblem(answered !== null);
}

function visibilityChanged() {
  if (document.hidden) clearTimeout(timer);
  else refresh();
}

document.addEventListener("visibilitychange", visibilityChanged);
visibilityChanged();
