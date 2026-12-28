"""What the dashboard's page shows: the script the server serves, run by node
on the server's own data for the volumes of test_dashboard.py's Machine, with a
minimal stand-in for the browser's document and its fetch."""
from __future__ import annotations

import json
import shutil
import subprocess
from typing import NamedTuple

import pytest

from test_dashboard import (  # noqa: F401 - machine is a fixture
    NOW, OVER_LONG, human, machine, queue_put, upcoming, waits, works)
from test_dashboard_times import ended, history_put

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")

# Runs the page's <script> from stdin with the server's <data>, and prints, of
# each place in the document the script asked for, whether it is hidden and its
# lines: the text of each element by itself, a link in it as [text](address).
# Every place starts hidden, as the page's sections do. The page's timer never
# rings, so node ends once the page is drawn, or with an error where that throws.
STAND_IN = """
"use strict";

class Element {
  children = [];
  dataset = {};
  style = {};
  hidden = true;
  constructor(tag) { this.tag = tag; }
  append(...children) {
    this.children.push(...children.map((child) => (
      child instanceof Element ? child : String(child))));
  }
  replaceChildren(...children) {
    this.children = [];
    this.append(...children);
  }
  setAttribute() {}
  addEventListener() {}
}

function inline(child) {
  return child.tag === "a" ? `[${child.children.join("")}](${child.href})` : child;
}

function lines(element) {
  const parts = element.children.map(inline);
  const text = parts.filter((part) => typeof part === "string").join("");
  const inner = parts.filter((part) => part instanceof Element);
  return [...(text ? [text] : []), ...inner.flatMap(lines)];
}

const places = new Map();
function place(selector) {
  if (!places.has(selector)) places.set(selector, new Element("place"));
  return places.get(selector);
}

const { script, data } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const page = {
  document: {
    hidden: false,
    createElement: (tag) => new Element(tag),
    getElementById: (id) => place(`#${id}`),
    querySelector: place,
    querySelectorAll: () => [],
    addEventListener() {},
  },
  fetch: async (path) => ({ ok: path === "data.json", json: async () => data }),
  setTimeout() {},
  clearTimeout() {},
  AbortSignal,
};
require("vm").runInNewContext(script, page, "script.js");
// The page has its answer and is drawn by then: the fetch above answers at once.
setImmediate(() => {
  const shown = [...places].map(([selector, { hidden, children }]) => (
    [selector, { hidden, lines: lines({ children }) }]));
  console.log(JSON.stringify(Object.fromEntries(shown)));
});
"""


def page_shown(machine):
    """The places of the page over <machine>, by selector, as STAND_IN prints them."""
    script = machine.ask("/script.js")[1].decode()
    ran = subprocess.run(["node", "-e", STAND_IN], text=True, capture_output=True, timeout=30,
                         input=json.dumps({"script": script, "data": machine.data()}))
    assert ran.returncode == 0, ran.stderr
    return json.loads(ran.stdout)


def test_work_in_a_state_every_object_has_a_member_for_is_at_work(machine):
    queue_put(machine, "shop", work=[works("valueOf")])

    page = page_shown(machine)

    assert not page["#sections"]["hidden"]
    assert "main: at work, 1 min" in page["#merge_queue ul"]["lines"]


@pytest.mark.parametrize("state, line", [
    ("held", "main: held, its CI is failing: a check with no name, 1 min"),
    ("ci", "main: waiting for CI, its CI is failing: a check with no name, 1 min")])
def test_a_base_whose_only_failed_check_is_nameless_says_so(machine, state, line):
    queue_put(machine, "shop", work=[works(state, failing=[""])])

    assert line in page_shown(machine)["#merge_queue ul"]["lines"]


def test_an_over_long_blocker_is_text_beside_a_linked_one(machine):
    machine.status("shop", up_next=[
        upcoming(5, reason="blocked", blockers=["#3", "#" + OVER_LONG])])

    assert page_shown(machine)["#up_next ul"]["lines"][-1] == (
        "acme/shop · review · waiting on [#3](https://github.com/acme/shop/issues/3), #"
        + OVER_LONG)


class Words(NamedTuple):
    """One value for each place where the page looks a volume's word up: the
    word a volume holds there, or the text the page shows for it."""

    pause: str
    needs_human: str
    up_next: str
    left_out: str
    work: str
    result: str


@pytest.mark.parametrize("words, texts", [
    pytest.param(
        Words("github", "stop", "ci", "workflows", "ci", "limited"),
        Words("GitHub pause", "stopped", "held over failing CI, see the watcher's log",
              "left out: it changes workflow files", "waiting for CI", "stopped at a limit"),
        id="known"),
    pytest.param(
        Words(*["constructor"] * 6),
        Words("pause", "needs you", "not started", "left out", "at work", "result unknown"),
        id="unknown")])
def test_each_place_shows_its_own_text_for_a_word(machine, words, texts):
    machine.status("shop", pauses=[{"kind": words.pause, "until": None}],
                   needs_human=[human(9, kind=words.needs_human)],
                   up_next=[upcoming(4, reason=words.up_next)])
    history_put(machine, "shop", ended(8, "spec", NOW - 420, NOW - 300, words.result))
    queue_put(machine, "blog", "acme/blog", work=[works(words.work)],
              approved=[waits(7, 12, reason=words.left_out)])

    page = page_shown(machine)

    assert texts.pause in page["#repos ul"]["lines"]
    assert ("acme/shop · spec · [%s](https://github.com/acme/shop/issues/9#issuecomment-1)"
            " · 1 min ago" % texts.needs_human) in page["#needs_human ul"]["lines"]
    assert "acme/shop · review · " + texts.up_next in page["#up_next ul"]["lines"]
    assert ("acme/blog · issue [#7](https://github.com/acme/blog/issues/7) · into main · "
            + texts.left_out) in page["#merge_queue ul"]["lines"]
    assert "main: %s, 1 min" % texts.work in page["#merge_queue ul"]["lines"]
    assert ("acme/shop · spec · %s · ran 2 min · ended 5 min ago" % texts.result
            in page["#other_sessions ul"]["lines"])
