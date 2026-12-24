"""The spec-review noun's check --tickets, run in-process against FakeGit
with the checkout and its round directory under tmp_path: the round's
tickets.md validated as apply --tickets would take the all answer - its
grammar, every text anchor against the copy apply would edit, every edge
against its ticket's ## Blocked by - with nothing written but view.md and no
GitHub read. Each call is checked by its stdout, its exit code, its `orch:`
lines and the view.md it saves, removes or leaves; the expected views and
messages are the ones the bash spec-review check --tickets section pinned."""
from __future__ import annotations

import pytest

from conftest import (UNATTENDED_TAIL, assert_check_passes, assert_check_refused,
                      lines_rewritten, nudge, orch_spec_review, refused_lines as refused)

T20 = """## What to build

Build alpha.

## Blocked by

None (can start immediately)"""

T21 = """## What to build

Build gamma.

## Blocked by

- #20"""

# The fixture tickets.md, bash's srct_dir's. Its @@ anchor lines: item 1 on
# 4, item 4 on 14.
TICKETS = """@@ recommend apply
@@ item 1 ticket 20 apply
@@ summary #20 builds alpha prime
@@ anchor
Build alpha.
@@ replace
Build alpha prime.
@@ end

@@ item 2 unblock 21 by 20 apply
@@ item 3 block 20 by 21 apply
@@ item 4 ticket 21 decline gamma is unchanged
@@ summary #21 builds gamma twice
@@ anchor
Build gamma.
@@ replace
Build gamma twice.
@@ end
@@ closed 22 the gamma API
"""

VIEW = """## The ticket items

### Item 1 - #20

**Recommendation:** apply

**Current**

```
Build alpha.
```

**Proposed**

```
Build alpha prime.
```

### Item 2 - unblock #21 by #20

**Recommendation:** apply

### Item 3 - block #20 by #21

**Recommendation:** apply

### Item 4 - #21

**Recommendation:** recommend decline - gamma is unchanged

**Current**

```
Build gamma.
```

**Proposed**

```
Build gamma twice.
```

### Closed tickets

- #22 - the gamma API

**Recommended answer:** apply
"""

NONE_VIEW = "## The ticket items\n\nNo open ticket is affected.\n"


def tickets_dir(root, name="round", tickets=TICKETS, spec="# Spec\n\nAlpha line.\n"):
    """A fresh round directory after the pause: spec.md, #20 and #21 fetched
    into ticket-<n>.md, and <tickets> drafted as tickets.md."""
    d = root / name
    d.mkdir()
    (d / "spec.md").write_text(spec)
    (d / "ticket-20.md").write_text(T20)
    (d / "ticket-21.md").write_text(T21)
    (d / "tickets.md").write_text(tickets)
    return d


def passes(items, anchors):
    return ("tickets.md passes: %d items, %d anchors, each matching once, and the all answer"
            " applies cleanly" % (items, anchors))


def check(root, *args, env=None):
    return orch_spec_review(root, "check", *(str(a) for a in args), "--tickets", env=env)


def assert_passes(root, capsys, d, view, line, *args):
    """check --tickets on <d> passes, as assert_check_passes has it."""
    assert_check_passes(root, capsys, d, view, line, *args, "--tickets")


# --- a clean ticket batch -------------------------------------------------------


def test_a_ticket_batch_passes_with_its_view_and_the_pass_line(root, capsys):
    d = tickets_dir(root)

    assert_passes(root, capsys, d, VIEW, passes(4, 2) + nudge(d))
    assert not (d / "ticket-20.fetched.md").exists()


def assert_refused(root, capsys, d, err, *args):
    """check --tickets on <d> is refused, as assert_check_refused has it."""
    assert_check_refused(root, capsys, d, err, *args, "--tickets")


SECTION_TICKETS = """@@ recommend retire
@@ item 1 section apply
@@ summary The ticket builds alpha first
@@ anchor
Build the spec.
@@ replace
Build the spec, alpha first.
@@ end
"""

SECTION_VIEW = """## The ticket items

### Item 1 - the `## Ticket` section

**Recommendation:** apply

**Current**

```
Build the spec.
```

**Proposed**

```
Build the spec, alpha first.
```

### Closed tickets

None

**Recommended answer:** retire - the ticket breakdown retired, to be broken down again
"""


def test_a_collapsed_breakdown_s_ticket_item_is_anchored_on_spec_md(root, capsys):
    d = tickets_dir(root, tickets=SECTION_TICKETS,
                    spec="# Spec\n\n## Ticket\n\nBuild the spec.\n")

    assert_passes(root, capsys, d, SECTION_VIEW, passes(1, 1) + nudge(d))


def test_a_ticket_item_anchor_spec_md_lacks_is_refused(root, capsys):
    d = tickets_dir(root, tickets=SECTION_TICKETS.replace("Build the spec.\n@@ replace",
                                                          "Nowhere.\n@@ replace"),
                    spec="# Spec\n\n## Ticket\n\nBuild the spec.\n")

    assert_refused(root, capsys, d, refused(
        "tickets.md line 4: ticket item 1 (## Ticket): its anchor matches no text in the body"))


# --- @@ none-affected -----------------------------------------------------------


def test_none_affected_prints_the_stub_and_names_none(root, capsys):
    d = tickets_dir(root, tickets="@@ none-affected\n", spec="# Spec\n")

    assert check(root, d) == 0

    assert capsys.readouterr() == (NONE_VIEW, "tickets.md passes: no open ticket affected\n")
    assert not (d / "view.md").exists()


@pytest.mark.parametrize("args", [[], ["--unattended"]])
def test_none_affected_removes_an_earlier_view_md_with_no_tail(root, capsys, args):
    d = tickets_dir(root, tickets="@@ none-affected\n", spec="# Spec\n")
    (d / "view.md").write_text("an earlier batch view\n")

    assert check(root, d, *args) == 0

    assert capsys.readouterr() == (NONE_VIEW, "tickets.md passes: no open ticket affected\n")
    assert not (d / "view.md").exists()


# --- the copy apply would edit ----------------------------------------------------


def test_an_anchor_is_checked_against_the_fetched_copy_when_one_exists(root, capsys):
    d = tickets_dir(root)
    (d / "ticket-20.fetched.md").write_text(T20)
    (d / "ticket-20.md").write_text("Rewritten.\n")

    assert check(root, d) == 0
    capsys.readouterr()


def test_an_anchor_ticket_md_has_but_the_fetched_copy_lacks_is_refused(root, capsys):
    d = tickets_dir(root)
    (d / "ticket-20.fetched.md").write_text("Rewritten.\n")

    assert_refused(root, capsys, d, refused(
        "tickets.md line 4: ticket item 1 (#20): its anchor matches no text in the body"))


# --- view.md (#1293) ----------------------------------------------------------------


def test_unattended_ends_the_pass_line_in_its_own_tail_with_the_same_view(root, capsys):
    d = tickets_dir(root)

    assert_passes(root, capsys, d, VIEW, passes(4, 2) + UNATTENDED_TAIL, "--unattended")


def test_check_tickets_reads_no_github(root, capsys, seed):
    seed.offline()
    d = tickets_dir(root)

    assert orch_spec_review(root, "check", str(d), "--tickets", seed=seed) == 0
    assert capsys.readouterr().out == VIEW


# --- refusals -----------------------------------------------------------------------

HINT = " - a body line starting with @@ is written \\@@"


@pytest.mark.parametrize("tickets, err", [
    (TICKETS.replace("Build alpha.\n@@", "Nowhere.\n@@"),
     ["tickets.md line 4: ticket item 1 (#20): its anchor matches no text in the body"]),
    (TICKETS.replace("Build alpha.\n@@", "##\n@@"),
     ["tickets.md line 4: ticket item 1 (#20): its anchor matches more than one place in the"
      " body"]),
    (TICKETS.replace("Build alpha.\n@@", "Nowhere.\n@@").replace("Build gamma.\n@@",
                                                                  "Nowhere.\n@@"),
     ["tickets.md line 4: ticket item 1 (#20): its anchor matches no text in the body",
      "tickets.md line 14: ticket item 4 (#21): its anchor matches no text in the body"]),
    (lines_rewritten(TICKETS, {8: []}),
     ["tickets.md line 9: expected @@ end to end the replacement begun on line 6, got"
      " '@@ item 2 unblock 21 by 20 apply'" + HINT]),
    (TICKETS.replace("@@ item 3 block 20 by 21 apply", "@@ item 3 block 21 by 20 apply"),
     ["tickets.md line 11: ticket item 3: #21 is already blocked by #20"]),
    (TICKETS.replace("@@ item 2 unblock 21 by 20 apply", "@@ item 2 unblock 20 by 21 apply"),
     ["tickets.md line 10: ticket item 2: #20 is not blocked by #21"]),
    # check --tickets collects too (#3456): content violations first, then the
    # anchor problems; an item with no anchor block has no anchor to check.
    (lines_rewritten(TICKETS, {3: [], 14: [], 15: [], 16: [], 17: [], 18: []})
     + "@@ item 5 ticket 20 apply\n@@ summary #20 again\n@@ anchor\nNowhere.\n@@ replace\n"
       "Somewhere.\n@@ end\n",
     ["tickets.md line 2: item 1 has no @@ summary",
      "tickets.md line 11: item 4 has no @@ anchor/@@ replace/@@ end block",
      "tickets.md line 16: ticket item 5 (#20): its anchor matches no text in the body"]),
    # A structure violation stops the run after the content violations before
    # it.
    (lines_rewritten(TICKETS, {3: []}) + "@@ bogus\n",
     ["tickets.md line 2: item 1 has no @@ summary",
      "tickets.md line 19: unknown line '@@ bogus'"]),
    (TICKETS + "@@ replace\n", ["tickets.md line 20: @@ replace with no @@ anchor open"]),
])
def test_a_ticket_batch_violation_is_refused_naming_its_line(root, capsys, tickets, err):
    d = tickets_dir(root, tickets=tickets)

    assert_refused(root, capsys, d, refused(*err))


@pytest.mark.parametrize("tickets, err", [
    ("@@ item 1 ticket 20 apply\n",
     "line 1: @@ recommend comes first: @@ recommend apply or @@ recommend retire"),
    ("@@ recommend maybe\n", "line 1: @@ recommend wants apply or retire, got 'maybe'"),
    ("@@ none-affected\n@@ closed 22 x\n", "line 2: @@ none-affected stands alone in its file"),
    ("@@ recommend apply\n@@ item 1 block 20 21 apply\n",
     "line 2: @@ item 1 block wants <t> by <b>"),
    ("@@ recommend apply\n@@ item 1 block 20 by 20 apply\n",
     "line 2: @@ item 1: a ticket never blocks itself"),
    ("@@ recommend apply\n@@ item 1 retitle 20 apply\n",
     "line 2: item 1 wants ticket <t>, section, block <t> by <b> or unblock <t> by <b>"),
    ("@@ recommend apply\n@@ item 1 block 20 by 21 apply\n@@ summary s\n",
     "line 3: an edge item carries no @@ summary"),
    ("@@ recommend apply\n@@ closed x gone\n",
     "line 2: @@ closed wants <t> <what changed>, t a plain issue number"),
    ("@@ recommend apply\n@@ item 1 block 20 by 21 apply\n@@ item 1 block 21 by 22 apply\n",
     "line 3: a second item 1"),
    ("@@ recommend apply\n@@ item 1 unblock 20 by x apply\n",
     "line 2: @@ item 1 unblock wants <t> by <b>, each a plain issue number"),
    ("@@ recommend apply\n@@ item 1 block x by 20 apply\n",
     "line 2: @@ item 1 block wants a plain issue number, got 'x'"),
    ("@@ recommend apply\n@@ recommend apply\n", "line 2: @@ recommend comes first, and only once"),
    ("@@ none-affected now\n", "line 1: @@ none-affected takes nothing after it"),
    ("@@ none-affected\n\nstray\n", "line 3: text outside an @@ anchor or @@ replace block"),
    ("@@ recommend apply\n@@ item 0 ticket 20 apply\n",
     "line 2: item number must be a positive number, got '0'"),
    ("@@ recommend apply\n@@ item 1 ticket 20 apply now\n",
     "line 2: @@ item 1 ... apply takes nothing after it"),
    ("@@ recommend apply\n@@ item 1 section decline\n",
     "line 2: @@ item 1 ... decline needs a reason"),
    ("@@ recommend apply\n@@ item 1 block 20 by 21 maybe\n",
     "line 2: item 1's recommendation must be apply or decline <reason>"),
    ("@@ recommend apply\n@@ summary s\n", "line 2: @@ summary outside an item"),
    ("@@ recommend apply\n@@ item 1 ticket 20 apply\n@@ summary\n",
     "line 3: @@ summary needs its line"),
    ("@@ recommend apply\n@@ item 1 ticket 20 apply\n@@ summary s\n@@ summary t\n",
     "line 4: a second @@ summary for this item"),
    ("@@ recommend apply\n@@ item 1 ticket 20 apply\n@@ anchor x\n",
     "line 3: @@ anchor takes nothing after it; the anchor is the lines below it"),
    ("@@ recommend apply\n@@ item 1 ticket 20 apply\n@@ summary s\n@@ anchor\nBuild alpha.\n"
     "@@ replace\nx\n@@ end\n@@ anchor\n", "line 9: a second @@ anchor for this item"),
    ("@@ recommend apply\n@@ closed 22\n", "line 2: @@ closed 22 needs what changed"),
])
def test_ticket_grammar_refusals(root, capsys, tickets, err):
    d = tickets_dir(root, tickets=tickets)

    assert_refused(root, capsys, d, refused("tickets.md " + err))


def test_an_empty_tickets_md_is_refused(root, capsys):
    d = tickets_dir(root, tickets="\n  \n")

    assert_refused(root, capsys, d, refused(
        "tickets.md is empty - it holds @@ recommend and the ticket items, or @@ none-affected"))


def test_a_closed_line_ends_the_item_before_it_checking_it(root, capsys):
    d = tickets_dir(root, tickets="@@ recommend apply\n@@ item 1 ticket 20 apply\n"
                                  "@@ closed 22 the gamma API\n")

    assert_refused(root, capsys, d, refused(
        "tickets.md line 2: item 1 has no @@ summary",
        "tickets.md line 2: item 1 has no @@ anchor/@@ replace/@@ end block"))


def test_a_missing_ticket_file_is_named_by_each_item_needing_it(root, capsys):
    d = tickets_dir(root)
    (d / "ticket-20.md").unlink()

    assert_refused(root, capsys, d, refused(
        "tickets.md line 2: ticket item 1: ticket-20.md not found in %s - fetch each ticket a"
        " ticket item names into it" % d,
        "tickets.md line 11: ticket item 3: ticket-20.md not found in %s - fetch each ticket a"
        " ticket item names into it" % d))


def test_an_unreadable_copy_reports_the_content_violations_first(root, capsys):
    d = tickets_dir(root, tickets=lines_rewritten(TICKETS, {13: []}))
    (d / "ticket-20.fetched.md").mkdir()

    assert_refused(root, capsys, d, refused(
        "tickets.md line 12: item 4 has no @@ summary",
        "tickets.md line 2: ticket item 1: could not read %s/ticket-20.fetched.md - nothing"
        " written" % d))


def test_no_tickets_md_and_no_spec_md_are_refused(root, capsys):
    d = tickets_dir(root)
    (d / "tickets.md").unlink()
    assert_refused(root, capsys, d, refused("tickets.md not found in %s" % d))
    d = tickets_dir(root, name="other")
    (d / "spec.md").unlink()
    assert_refused(root, capsys, d, refused("spec.md not found in %s" % d))


def test_a_blocked_by_section_inside_a_fence_or_after_its_end_lists_no_blocker(root, capsys):
    d = tickets_dir(root, tickets="@@ recommend apply\n@@ item 1 unblock 21 by 20 apply\n")
    (d / "ticket-21.md").write_text("## What to build\n\n```\n## Blocked by\n\n- #20\n```\n\n"
                                    "## Blocked by\n\nNone (can start immediately)\n\n## Notes\n\n"
                                    "- #20\n")

    assert_refused(root, capsys, d, refused(
        "tickets.md line 2: ticket item 1: #21 is not blocked by #20"))


# --- escaped block lines (#1945) ----------------------------------------------------


def escaped_dir(root, block):
    """A round dir whose #20 holds grammar-like lines, and a tickets.md item
    on it carrying <block>."""
    d = tickets_dir(root, tickets="@@ recommend apply\n@@ item 1 ticket 20 apply\n"
                                  "@@ summary Reword\n%s\n" % block)
    (d / "ticket-20.md").write_text("## What to build\n\nBuild alpha.\n@@ note <text>\n"
                                    "\\@@ keep\n\\x stays\n@@x stays\n\n## Blocked by\n\n"
                                    "None (can start immediately)")
    return d


def test_escaped_lines_in_an_anchor_and_replacement_render_unescaped(root, capsys):
    d = escaped_dir(root, "@@ anchor\n\\@@ note <text>\n\\\\@@ keep\n\\x stays\n@@x stays\n"
                          "@@ replace\n\\@@ remark <text>\n@@-1 new\n@@ end")

    assert check(root, d) == 0

    out = capsys.readouterr().out
    assert "\n@@ remark <text>\n" in out
    assert "\n@@-1 new\n" in out
    assert "\\@@ remark" not in out


def test_an_escaped_anchor_with_an_empty_replacement_passes(root, capsys):
    d = escaped_dir(root, "@@ anchor\n\\@@ note <text>\n@@ replace\n@@ end")

    assert check(root, d) == 0
    capsys.readouterr()
