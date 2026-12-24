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
const EMPTY = {
  needs_human: "Nothing needs you.",
  running: "Nothing is running.",
  up_next: "Nothing is waiting to start.",
};
const DETAILS = { needs_human: needsHumanDetails, running: runningDetails, up_next: upNextDetails };

let data = null; // the server's last answer
let answeredAt = null; // when it came
let chosen = null; // the project the page is narrowed to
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

// The links to <references>, with a comma between two.
function links(references) {
  return references.flatMap(({ name, url }, at) => [...(at ? [", "] : []), link(name, url)]);
}

function note(text) {
  return element("li", "note quiet", text);
}

// One quiet line of <parts>, each a list of an element's children.
function quietLine(parts) {
  return element("p", "quiet", ...parts.flatMap((part, at) => (at ? [" · ", ...part] : part)));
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

function repoEntry(repo) {
  const isChosen = repo.project === chosen;
  const button = element("button", "",
    element("span", "name", repoName(repo)),
    element("span", "state", STATES[repo.state](repo)));
  button.type = "button";
  button.dataset.project = repo.project;
  button.setAttribute("aria-pressed", String(isChosen));
  button.addEventListener("click", () => {
    chosen = isChosen ? null : repo.project;
    show();
  });
  const entry = element("li", `repo ${repo.state}${isChosen ? " chosen" : ""}`, button);
  if (hasStatus(repo)) {
    const version = repo.version === null ? "version unknown" : `version ${repo.version}`;
    const pauses = pausesText(repo);
    entry.append(quietLine(pauses ? [[version], [pauses]] : [[version]]));
  }
  return entry;
}

function needsHumanDetails(item) {
  const kind = link(KINDS[item.kind] ?? "needs you", item.comment_url);
  return item.age === null ? [[kind]] : [[kind], [ago(item.age)]];
}

function runningDetails(item) {
  const details = [];
  if (item.age !== null) details.push([`started ${ago(item.age)}`]);
  if (item.tickets.length) details.push(["building ", ...links(item.tickets)]);
  if (item.alive === false) details.push(["its process is not running"]);
  return details;
}

function upNextDetails(item) {
  const reason = REASONS[item.reason] ?? "not started";
  return [item.blockers.length ? [`${reason} `, ...links(item.blockers)] : [reason]];
}

function itemEntry(section, item, repo) {
  const title = item.title === null ? [] : [" ", item.title];
  return element("li", "",
    element("p", "", link(`#${item.issue}`, item.url), ...title),
    quietLine([[repoName(repo)], [item.phase ?? "phase unknown"], ...DETAILS[section](item)]));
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
  const focused = document.activeElement?.dataset.project;

  fill("repos", data.repos.length
    ? data.repos.map(repoEntry) : [note("There are no autopilots on this machine.")]);
  const isShown = ({ project }) => chosen === null || project === chosen;
  for (const section of Object.keys(DETAILS)) {
    const items = data[section].filter(isShown);
    fill(section, [
      ...items.map((item) => itemEntry(section, item, byProject.get(item.project))),
      ...sectionNotes(section, data.repos.filter(isShown), !items.length)]);
  }
  document.getElementById("sections").hidden = false;

  // The entries are new elements: the button that had the focus gets it back.
  for (const button of document.querySelectorAll("#repos button")) {
    if (button.dataset.project === focused) button.focus({ preventScroll: true });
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
