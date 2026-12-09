"""Tests for orch.hooks.paste_guard, both legs: main, PreToolUse on
AskUserQuestion, refuses every ask after an arming `spec-review check` pass
line until the next `spec-review apply` or human message, unless one assistant
text block written after the pass line holds every non-blank line of the
view; stop_main refuses to end the turn on the same terms.

Fixture transcripts are Claude Code's JSONL shape: one entry per content
block, a tool result in a user entry, a tool_use in an assistant entry; the
Antigravity section's are agy's transcript_full.jsonl, one step per line.
ORCH_PASTE_GUARD_WAIT=0 drops the re-read window, so a refused case returns at
once; the window's own cases pass an env without it and a sleep of their own
in place of the wall clock."""
from __future__ import annotations

import json
import os

import pytest

from conftest import agy_event, agy_tool_call, ask_payload, orch_spec_review, stop_payload
from orch.hooks import paste_guard
from orch.spec_review import NUDGE

NO_WAIT = {"ORCH_PASTE_GUARD_WAIT": "0"}

BATCH_VIEW = "## The batch\n\n1. Fidelity: name the seam\n\n### Minor edits\n\n2. Consistency: one term\n"
FULL_VIEW = "### Item 2 - Consistency\n\n> one term throughout\n"
TICKETS_VIEW = "## Ticket #12\n\nRecommend: apply\n"

CHECK_COMMAND = 'bash "$ORCH" spec-review check .orchestrator/spec-review/7'
APPLY_COMMAND = 'bash "$ORCH" spec-review apply .orchestrator/spec-review/7 recommended'


def pass_line(kind, view):
    """check's stderr pass line for <kind>, batch or tickets, naming <view>,
    ending on spec-review's own NUDGE."""
    return ("%s.md passes: 2 items, 3 anchors, each matching once, and the all answer applies"
            " cleanly" % kind) + NUDGE % view


class Transcript:
    """A transcript file being written, one entry per call."""

    def __init__(self, path, copy_of=None):
        self.path = path
        path.write_bytes(copy_of.path.read_bytes() if copy_of else b"")

    def __str__(self):
        return str(self.path)

    def raw(self, data: bytes):
        with open(self.path, "ab") as f:
            f.write(data)
        return self

    def add(self, entry):
        return self.raw(json.dumps(entry).encode() + b"\n")

    def entry(self, kind, content, **more):
        role = "assistant" if kind == "assistant" else "user"
        return self.add(dict({"type": kind, "message": {"role": role, "content": content}}, **more))

    def text(self, text):
        return self.entry("assistant", [{"type": "text", "text": text}])

    def bash(self, use_id, command):
        return self.entry("assistant", [{"type": "tool_use", "id": use_id, "name": "Bash",
                                         "input": {"command": command}}])

    def ask(self, use_id):
        return self.entry("assistant", [{"type": "tool_use", "id": use_id,
                                         "name": "AskUserQuestion", "input": {"questions": []}}])

    def result(self, use_id, text, is_error=False):
        return self.entry("user", [{"type": "tool_result", "tool_use_id": use_id,
                                    "content": text, "is_error": is_error}])

    def human(self, content, meta=False):
        return self.entry("user", content, **({"isMeta": True} if meta else {}))

    def check(self, use_id, kind, view):
        """A passing check run as Bash, its result <view>'s view then the pass
        line naming <view>."""
        self.bash(use_id, CHECK_COMMAND)
        shown = view.read_text() if view.exists() else ""
        return self.result(use_id, "%s\n%s" % (shown, pass_line(kind, view)))


@pytest.fixture
def views(tmp_path):
    """The rounds' view.md files, by name; gone/ and empty/ hold none and an
    empty one."""
    paths = {}
    for name, text in (("batch", BATCH_VIEW), ("full", FULL_VIEW), ("tickets", TICKETS_VIEW),
                       ("empty", "")):
        (tmp_path / name).mkdir()
        paths[name] = tmp_path / name / "view.md"
        paths[name].write_text(text)
    paths["gone"] = tmp_path / "gone" / "view.md"
    return paths


@pytest.fixture
def armed(tmp_path, views):
    """A transcript armed by a batch check, its view never pasted."""
    return Transcript(tmp_path / "armed.jsonl").text("Running the lenses.").check(
        "toolu_c1", "batch", views["batch"])


def decided(result):
    """A leg's result as its decision, allow for no output, and the reason."""
    assert (result.err, result.status) == ("", 0)
    if not result.out:
        return "allow", ""
    out = json.loads(result.out)
    if "hookSpecificOutput" in out:
        return out["hookSpecificOutput"]["permissionDecision"], out["reason"]
    return out["decision"], out["reason"]


def ask(transcript, use_id="toolu_now", tool="AskUserQuestion", env=NO_WAIT,
        sleep=None):
    """main's decision on an ask, deny or allow, and its reason."""
    return decided(paste_guard.main(ask_payload(transcript, use_id, tool), env,
                                    **({"sleep": sleep} if sleep else {})))


def stop(transcript, active=False, env=NO_WAIT, sleep=None):
    """stop_main's decision on a turn end, block or allow, and its reason."""
    return decided(paste_guard.stop_main(stop_payload(transcript, active), env,
                                         **({"sleep": sleep} if sleep else {})))


def ask_decision(transcript, **kw):
    return ask(transcript, **kw)[0]


def stop_decision(transcript, **kw):
    return stop(transcript, **kw)[0]


# Each leg's decision on a transcript, and the word it refuses with.
LEGS = [pytest.param(ask_decision, "deny", id="ask"),
        pytest.param(stop_decision, "block", id="stop")]


# --- the AskUserQuestion leg


def test_armed_an_ask_with_no_paste_is_denied_handing_the_view_back(armed, views):
    decision, reason = ask(armed)

    assert decision == "deny"
    assert reason == (
        "Blocked by the orchestrator: the human has not seen this round's view in chat. Do not"
        " ask this question with the ask tool. End your turn on one plain-text reply, with no"
        " tool call: the view below word for word - every line, composing nothing of your own"
        " - then the question, its answer words spelled out; the human's next message is the"
        " answer. It is the view `spec-review check` printed and saved in %s:\n\n%s"
        % (views["batch"], BATCH_VIEW.rstrip("\n")))


def test_the_deny_carries_claude_code_s_decision_and_the_top_level_block(armed):
    out = json.loads(paste_guard.main(ask_payload(armed), NO_WAIT).out)

    assert (out["hookSpecificOutput"]["hookEventName"], out["decision"]) == ("PreToolUse", "block")
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == out["reason"]


def test_a_second_ask_with_still_no_paste_is_denied_too(tmp_path, armed):
    t = Transcript(tmp_path / "asked.jsonl", armed).ask("toolu_a1")
    t.result("toolu_a1", "Blocked by the orchestrator", True).text("Here is the batch.")

    decision, reason = ask(t, use_id="toolu_a2")

    assert decision == "deny" and BATCH_VIEW.rstrip("\n") in reason


def test_the_view_pasted_in_the_ask_s_own_response_is_allowed(tmp_path, armed):
    t = Transcript(tmp_path / "same.jsonl", armed).text(BATCH_VIEW).ask("toolu_now")

    assert ask_decision(t, use_id="toolu_now") == "allow"


def test_the_view_pasted_in_an_earlier_response_after_the_pass_line_is_allowed(tmp_path, armed):
    t = Transcript(tmp_path / "earlier.jsonl", armed).ask("toolu_a1")
    t.result("toolu_a1", "Blocked by the orchestrator", True).text("Here is the batch.")
    t.text("The view:\n\n%s\n\nWhich way?" % BATCH_VIEW).ask("toolu_a2")
    t.result("toolu_a2", "The user wants to clarify these questions.", True).text("Understood.")

    assert ask_decision(t, use_id="toolu_a3") == "allow"


def test_a_re_arming_check_full_after_a_pasted_batch_view_is_denied_with_the_full_view(
        tmp_path, armed, views):
    t = Transcript(tmp_path / "rearmed.jsonl", armed).text(BATCH_VIEW).ask("toolu_now")
    t.result("toolu_now", "User has answered your questions: show 2")
    t.check("toolu_c2", "batch", views["full"])

    decision, reason = ask(t, use_id="toolu_a3")
    assert decision == "deny"
    assert FULL_VIEW.rstrip("\n") in reason and "## The batch" not in reason
    t.text(FULL_VIEW)
    assert ask_decision(t, use_id="toolu_a3") == "allow"


def test_an_apply_then_a_tickets_check_arms_on_the_ticket_view(tmp_path, armed, views):
    t = Transcript(tmp_path / "tickets.jsonl", armed).bash("toolu_p1", APPLY_COMMAND)
    t.result("toolu_p1", "orch: refused", True).check("toolu_c3", "tickets", views["tickets"])

    decision, reason = ask(t)
    assert decision == "deny"
    assert TICKETS_VIEW.rstrip("\n") in reason
    assert "then the question, its answer words spelled out" in reason
    assert "batch question" not in reason
    t.text(TICKETS_VIEW)
    assert ask_decision(t) == "allow"


def test_a_tickets_check_with_no_view_does_not_arm(tmp_path, armed):
    t = Transcript(tmp_path / "no-ticket.jsonl", armed).bash("toolu_p1", APPLY_COMMAND)
    t.result("toolu_p1", "orch: refused", True)
    t.bash("toolu_c4", CHECK_COMMAND + " --tickets")
    t.result("toolu_c4", "No open ticket is affected.\ntickets.md passes: no open ticket affected")

    assert ask_decision(t) == "allow"


def test_a_request_blob_s_copies_and_a_line_that_is_not_json_do_not_count(tmp_path, armed):
    t = Transcript(tmp_path / "blob.jsonl", armed)
    t.add({"type": "api-request-blob", "message": {"role": "assistant", "content": [
        {"type": "text", "text": BATCH_VIEW},
        {"type": "tool_use", "id": "toolu_b", "name": "Bash", "input": {"command": APPLY_COMMAND}}]}})
    t.raw(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "text", "text": BATCH_VIEW}]}}).encode()[1:] + b"\n")

    assert ask_decision(t) == "deny"
    t.text(BATCH_VIEW)
    assert ask_decision(t) == "allow"


def test_an_ask_unrelated_to_the_spec_review_made_while_armed_is_denied(tmp_path, armed):
    t = Transcript(tmp_path / "unrelated-ask.jsonl", armed)
    t.text("Before the batch: which branch should this land on?")

    assert ask_decision(t) == "deny"


def test_a_tool_other_than_ask_user_question_is_allowed(armed):
    assert ask_decision(armed, tool="Bash") == "allow"


# --- both legs: arming, pasting and disarming


def test_the_stop_leg_blocks_an_armed_turn_end_handing_the_view_back(armed, views):
    out = json.loads(paste_guard.stop_main(stop_payload(armed), NO_WAIT).out)

    assert out == {"decision": "block", "reason": (
        "Blocked by the orchestrator: the human has not seen this round's view in your final"
        " reply. End your turn on one plain-text reply, with no tool call: the view below word"
        " for word - every line, composing nothing of your own - then the question, its answer"
        " words spelled out; the human's next message is the answer. It is the view"
        " `spec-review check` printed and saved in %s:\n\n%s"
        % (views["batch"], BATCH_VIEW.rstrip("\n")))}


def test_stop_hook_active_set_allows(armed):
    assert stop_decision(armed, active=True) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_view_split_across_two_text_blocks_is_refused(tmp_path, armed, decide, refused):
    t = Transcript(tmp_path / "split.jsonl", armed)
    t.text("## The batch\n\n1. Fidelity: name the seam").text(
        "### Minor edits\n\n2. Consistency: one term")

    assert decide(t) == refused


@pytest.mark.parametrize("decide, refused", LEGS)
def test_the_view_re_wrapped_with_its_whitespace_changed_counts(tmp_path, armed, decide, refused):
    t = Transcript(tmp_path / "rewrapped.jsonl", armed).text(
        "  ## The   batch\n1. Fidelity:\nname\tthe seam\n### Minor edits\n2.  Consistency:   one term  ")

    assert decide(t) == "allow"


def test_the_view_with_one_non_blank_line_missing_is_refused(tmp_path, armed):
    t = Transcript(tmp_path / "partial.jsonl", armed).text(
        "## The batch\n\n1. Fidelity: name the seam\n\n### Minor edits")

    assert ask_decision(t) == "deny"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_the_view_pasted_only_before_the_arming_pass_line_is_refused(tmp_path, views, decide,
                                                                     refused):
    t = Transcript(tmp_path / "before.jsonl").text(BATCH_VIEW).check(
        "toolu_c1", "batch", views["batch"])

    assert decide(t) == refused


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_spec_review_apply_after_the_check_disarms_whatever_its_exit_status(
        tmp_path, armed, decide, refused):
    t = Transcript(tmp_path / "applied.jsonl", armed).bash("toolu_p1", APPLY_COMMAND)
    t.result("toolu_p1", "orch: refused", True)

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
@pytest.mark.parametrize("message", [
    "recommended but not 4",
    [{"type": "text", "text": "what does item 2 change?"}],
    "never mind, drop it",
    [{"type": "text", "text": "[Request interrupted by user]"}],
    "<command-name>/orchestrator:abort</command-name>",
], ids=["near-miss-answer", "text-blocks", "mid-turn", "interrupt-marker", "slash-command"])
def test_a_human_message_after_the_pass_line_disarms(tmp_path, armed, decide, refused, message):
    t = Transcript(tmp_path / "disarm.jsonl", armed).human(message).text("Sure.")

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_the_interrupt_marker_then_a_new_human_message_still_allows(tmp_path, armed, decide,
                                                                    refused):
    t = Transcript(tmp_path / "moveon.jsonl", armed)
    t.human([{"type": "text", "text": "[Request interrupted by user]"}])
    t.human("forget the spec review, ask me something else").text("Sure.")

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_check_re_run_after_the_human_message_arms_again(tmp_path, armed, views, decide,
                                                           refused):
    t = Transcript(tmp_path / "rerun.jsonl", armed).human("recommended but not 4")
    t.text("Apply as recommended, except item 4 declined?").check(
        "toolu_d2", "batch", views["batch"])

    assert decide(t) == refused


@pytest.mark.parametrize("decide, refused", LEGS)
def test_no_tool_result_is_meta_entry_or_non_text_array_disarms(tmp_path, armed, decide,
                                                                refused):
    t = Transcript(tmp_path / "not-human.jsonl", armed).bash("toolu_d4", "git status")
    t.result("toolu_d4", "nothing to commit")
    t.human("Base directory for this skill: /plugin/skills/orch-spec-review", meta=True)
    t.human([{"type": "text", "text": "<local-command-caveat>Caveat</local-command-caveat>"}],
            meta=True)
    t.entry("user", [{"type": "tool_result", "tool_use_id": "toolu_d4", "content": "ok"},
                     {"type": "text", "text": "note"}])
    t.entry("user", [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                  "data": "AA=="}}])
    t.text("Working.")

    assert decide(t) == refused


@pytest.mark.parametrize("decide, refused", LEGS)
def test_the_view_pasted_before_a_re_run_check_s_pass_line_none_after_is_refused(
        tmp_path, armed, views, decide, refused):
    t = Transcript(tmp_path / "stop-rerun.jsonl", armed).text(BATCH_VIEW).check(
        "toolu_c7", "batch", views["batch"])

    assert decide(t) == refused


def combined(t, use_id, views):
    """One Bash call running check then apply (#1671), its result the pass
    line."""
    t.bash(use_id, CHECK_COMMAND + " >/dev/null && " + APPLY_COMMAND + " --unattended")
    return t.result(use_id, "%s\n%s" % (BATCH_VIEW, pass_line("batch", views["batch"])))


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_check_and_apply_in_one_call_does_not_arm(tmp_path, views, decide, refused):
    t = combined(Transcript(tmp_path / "combined.jsonl").text("Running the lenses."),
                 "toolu_k1", views).text("Done.")

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_check_and_apply_in_one_call_after_an_arming_check_disarms_till_a_later_check(
        tmp_path, armed, views, decide, refused):
    t = combined(Transcript(tmp_path / "after.jsonl", armed), "toolu_k2", views).text("Done.")
    assert decide(t) == "allow"

    t.check("toolu_k3", "batch", views["batch"])
    assert decide(t) == refused


@pytest.mark.parametrize("answers", ["toolu_other", None], ids=["another-id", "no-id"])
def test_a_pass_line_result_not_answering_the_apply_call_arms(tmp_path, armed, views, answers):
    t = combined(Transcript(tmp_path / "other.jsonl", armed), "toolu_k2", views).text("Done.")
    result = {"type": "tool_result", "content": pass_line("batch", views["batch"])}
    if answers:
        result["tool_use_id"] = answers
    t.entry("user", [result])

    assert ask_decision(t) == "deny"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_pass_line_result_answering_an_apply_call_many_entries_earlier_does_not_arm(
        tmp_path, views, decide, refused):
    t = Transcript(tmp_path / "far-apply.jsonl")
    t.bash("toolu_q3", 'bash "$ORCH" spec-review check x && bash "$ORCH" spec-review apply')
    padding(t)
    t.result("toolu_q3", pass_line("batch", views["batch"]))

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_live_pass_line_then_a_reply_quoting_it_refuses_until_the_view_is_pasted(
        tmp_path, views, decide, refused):
    t = Transcript(tmp_path / "quote-live.jsonl").check("toolu_q1", "batch", views["batch"])
    t.text("As printed: " + pass_line("batch", views["batch"]))
    assert decide(t) == refused

    t.text(BATCH_VIEW)
    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_live_pass_line_then_a_request_blob_s_copy_refuses_until_the_view_is_pasted(
        tmp_path, views, decide, refused):
    t = Transcript(tmp_path / "blob-live.jsonl").check("toolu_q2", "batch", views["batch"])
    t.add({"type": "api-request-blob", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_q2b",
         "content": pass_line("batch", views["batch"])}]}})
    assert decide(t) == refused

    t.text(BATCH_VIEW)
    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
@pytest.mark.parametrize("message", ["; it is saved in /x", "spec-review apply"])
def test_a_human_message_holding_a_searched_literal_after_a_live_pass_line_disarms(
        tmp_path, views, decide, refused, message):
    t = Transcript(tmp_path / "human-quote.jsonl").check("toolu_q4", "batch", views["batch"])
    t.human(message)

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_transcript_quoting_the_tail_outside_a_pass_line_allows(tmp_path, decide, refused):
    t = Transcript(tmp_path / "quoted.jsonl").text(
        "the check's nudge ends a pass line with '; it is saved in <path>/view.md'")

    assert decide(t) == "allow"


# --- the real check


def test_the_guard_arms_on_a_real_spec_review_check_s_result(root, capsys):
    """A passing `spec-review check` run in-process: its stdout and stderr
    are the tool result."""
    d = root / ".orchestrator" / "spec-review" / "7"
    d.mkdir(parents=True)
    (d / "spec.md").write_text("Alpha line.\n")
    (d / "lens-fidelity.md").write_text("@@ finding 1\nAlpha is stale.\n")
    (d / "batch.md").write_text("\n".join([
        "@@ lens fidelity ran", "@@ lens consistency not-run skipped",
        "@@ lens testability not-run skipped", "@@ lens implementability not-run skipped", "",
        "@@ item 1 fidelity apply minor", "@@ finding fidelity 1", "@@ summary Alpha primed",
        "@@ anchor", "Alpha line.", "@@ replace", "Alpha prime line.", "@@ end"]) + "\n")
    assert orch_spec_review(root, "check", str(d)) == 0
    out, err = capsys.readouterr()
    view = (d / "view.md").read_text()

    t = Transcript(root / "real-check.jsonl").bash("toolu_r1", CHECK_COMMAND)
    t.result("toolu_r1", out + err)

    decision, reason = ask(t)
    assert decision == "deny"
    assert reason.endswith("saved in %s:\n\n%s" % (d / "view.md", view.rstrip("\n")))
    assert stop_decision(t) == "block"
    t.text(view)
    assert ask_decision(t) == "allow"


# --- failing open


@pytest.mark.parametrize("leg", [paste_guard.main, paste_guard.stop_main], ids=["ask", "stop"])
@pytest.mark.parametrize("payload", ["not json", "[1,2]"])
def test_a_payload_that_is_not_a_json_object_prints_nothing(leg, payload):
    assert leg(payload, NO_WAIT) == ("", "", 0)


@pytest.mark.parametrize("decide, refused", LEGS)
@pytest.mark.parametrize("transcript", ["", "none.jsonl"], ids=["no-path", "missing"])
def test_no_transcript_path_or_a_missing_transcript_allows(tmp_path, decide, refused, transcript):
    assert decide(tmp_path / transcript if transcript else "") == "allow"


# The early return before the payload is decoded looks for the transcript's
# key in the payload's text, so a JSON escape that hides it must leave the
# payload to the JSON reader.
@pytest.mark.parametrize("leg, payload, refused", [
    (paste_guard.main, ask_payload, "deny"), (paste_guard.stop_main, stop_payload, "block")],
    ids=["ask", "stop"])
def test_a_transcript_named_through_a_json_escaped_key_is_still_read(armed, leg, payload,
                                                                     refused):
    escaped = payload(armed).replace('"transcript_path"', '"transcript\\u005fpath"')

    assert "transcript_path" not in escaped
    assert decided(leg(escaped, NO_WAIT))[0] == refused


@pytest.mark.parametrize("data, found", [
    (b"abcdefgh", b"abcdefgh"), (b"abcd", b"abcd"), (b"xxxxxxxxabcd", b""),
    (b"xxxxxxabcdxxxxxxxx", b""), (b"xxxxxxxxxxxxxabcd", b""), (b"xxxxxxxxabcx", None),
    (b"xxxxxxxxxxxxxxxxxxxxabc", None), (b"abc", None), (b"", None),
], ids=["one-full-chunk", "one-short-chunk", "second-chunk", "across-a-boundary",
        "across-the-last-boundary", "absent-in-a-short-chunk", "absent", "absent-small", "empty"])
def test_the_needle_search_finds_a_needle_wherever_the_chunks_cut_it(tmp_path, monkeypatch,
                                                                     data, found):
    monkeypatch.setattr(paste_guard, "_SCAN_CHUNK", 8)
    (tmp_path / "t").write_bytes(data)
    # A file shorter than one chunk comes back whole, to be scanned from
    # memory; a longer one answers b"", to be scanned from the file.
    expected = found if len(data) < 8 or found is None else b""

    with open(tmp_path / "t", "rb") as handle:
        assert paste_guard._file_contains(handle, b"abcd") == expected


@pytest.mark.parametrize("decide, refused", LEGS)
@pytest.mark.parametrize("chunk", [16, 1 << 30], ids=["from-the-file", "from-memory"])
def test_a_transcript_scans_the_same_from_memory_and_from_the_file(
        tmp_path, monkeypatch, views, decide, refused, chunk):
    monkeypatch.setattr(paste_guard, "_SCAN_CHUNK", chunk)
    armed = Transcript(tmp_path / "armed.jsonl").text("Running the lenses.").check(
        "toolu_c1", "batch", views["batch"])
    # A lone CR between an entry's tokens is JSON whitespace, and ends no line.
    armed.path.write_bytes(armed.path.read_bytes().replace(b'{"type": ', b'{"type":\r'))
    assert b"\r" in armed.path.read_bytes()
    pasted = Transcript(tmp_path / "pasted.jsonl", copy_of=armed).text(BATCH_VIEW)

    assert (decide(armed), decide(pasted)) == (refused, "allow")


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_an_unreadable_transcript_allows(armed):
    armed.path.chmod(0)

    assert ask_decision(armed) == "allow"


@pytest.mark.parametrize("name", ["gone", "empty"])
def test_a_pass_line_naming_a_deleted_or_empty_view_md_allows(tmp_path, views, name):
    t = Transcript(tmp_path / "t.jsonl").check("toolu_c5", "batch", views[name])

    assert ask_decision(t) == "allow"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_a_pass_line_naming_an_unreadable_view_md_allows(tmp_path, views):
    t = Transcript(tmp_path / "locked.jsonl").check("toolu_c8", "batch", views["batch"])
    views["batch"].chmod(0)

    assert ask_decision(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_pass_line_naming_a_directory_that_cannot_be_read_as_view_md_allows(
        tmp_path, decide, refused):
    view = tmp_path / "dir" / "view.md"
    (view / "inside").mkdir(parents=True)
    t = Transcript(tmp_path / "t.jsonl").result("toolu_c9", pass_line("batch", view))

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_transcript_with_no_spec_review_activity_allows(tmp_path, decide, refused):
    t = Transcript(tmp_path / "unrelated.jsonl").text("Which approach do you prefer?")
    t.bash("toolu_u1", "git status").result("toolu_u1", "nothing to commit")

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
@pytest.mark.parametrize("where", ["candidate", "after-the-pass-line"])
def test_an_entry_the_scan_cannot_read_allows(tmp_path, armed, decide, refused, where):
    """An entry whose message is neither an object nor null: on a candidate
    line (one holding the apply literal) or after the pass line."""
    t = Transcript(tmp_path / "unreadable-entry.jsonl", armed)
    t.add({"type": "assistant", "message": "spec-review apply" if where == "candidate" else 7})

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_bash_call_whose_input_is_no_object_allows(tmp_path, armed, decide, refused):
    t = Transcript(tmp_path / "input-string.jsonl", armed)
    t.entry("assistant", [{"type": "tool_use", "id": "toolu_x", "name": "Bash",
                           "input": APPLY_COMMAND}])

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
@pytest.mark.parametrize("command, disarms", [
    (["bash", APPLY_COMMAND], True),
    ({"run": APPLY_COMMAND}, True),
    (None, False),
    (False, False),
    (7, False),
], ids=["array", "object", "null", "false", "number"])
def test_a_bash_command_that_is_no_string_reads_as_jq_s_text_or_empty(
        tmp_path, armed, decide, refused, command, disarms):
    t = Transcript(tmp_path / "command.jsonl", armed).bash("toolu_p1", command)

    assert decide(t) == ("allow" if disarms else refused)


@pytest.mark.parametrize("decide, refused", LEGS)
@pytest.mark.parametrize("view_text, text, pastes", [
    ("4242\n", 4242, True),
    ("null\n", None, False),
    ("false\n", False, False),
], ids=["number", "null", "false"])
def test_a_text_block_that_is_no_string_reads_as_jq_s_text_or_empty(
        tmp_path, decide, refused, view_text, text, pastes):
    (tmp_path / "words").mkdir()
    view = tmp_path / "words" / "view.md"
    view.write_text(view_text)
    t = Transcript(tmp_path / "text.jsonl").check("toolu_c1", "batch", view)
    t.entry("assistant", [{"type": "text", "text": text}])

    assert decide(t) == ("allow" if pastes else refused)


# --- the re-read window


class Sleeps:
    """A sleep in place of the wall clock, logging each call and running
    <then> on the first."""

    def __init__(self, then=None):
        self.calls = []
        self.then = then

    def __call__(self, seconds):
        self.calls.append(seconds)
        if self.then and len(self.calls) == 1:
            self.then()


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_paste_appended_within_the_window_is_seen(tmp_path, armed, decide, refused):
    sleeps = Sleeps(then=lambda: armed.text(BATCH_VIEW))

    assert decide(armed, env={}, sleep=sleeps) == "allow"


def test_with_the_full_window_a_view_already_pasted_is_allowed_on_the_first_read(tmp_path, armed):
    t = Transcript(tmp_path / "pasted.jsonl", armed).text(BATCH_VIEW)
    sleeps = Sleeps()

    assert (ask_decision(t, env={}, sleep=sleeps), sleeps.calls) == ("allow", [])


@pytest.mark.parametrize("decide, refused", LEGS)
def test_an_unpasted_view_is_refused_after_the_whole_window_of_quarter_second_sleeps(
        armed, decide, refused):
    sleeps = Sleeps()

    assert (decide(armed, env={}, sleep=sleeps), sleeps.calls) == (refused, [0.25] * 12)


@pytest.mark.parametrize("wait, sleeps_taken", [("1", 4), ("2", 8), ("3", 12), ("9", 12),
                                                ("", 12), ("x", 12), ("-1", 12), ("1.5", 12)])
def test_orch_paste_guard_wait_only_shortens_the_window_by_whole_seconds(armed, wait,
                                                                         sleeps_taken):
    sleeps = Sleeps()

    ask_decision(armed, env={"ORCH_PASTE_GUARD_WAIT": wait}, sleep=sleeps)

    assert len(sleeps.calls) == sleeps_taken


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_transcript_replaced_by_a_shorter_one_holding_the_paste_is_rescanned(
        tmp_path, armed, decide, refused):
    shorter = Transcript(tmp_path / "shorter.jsonl", armed).text(BATCH_VIEW)
    t = Transcript(tmp_path / "long.jsonl", armed).text(PAD)

    assert decide(t, env={}, sleep=Sleeps(then=lambda: t.path.write_bytes(
        shorter.path.read_bytes()))) == "allow"


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_transcript_gone_after_the_first_read_allows(armed, decide, refused):
    sleeps = Sleeps(then=armed.path.unlink)

    assert (decide(armed, env={}, sleep=sleeps), sleeps.calls) == ("allow", [0.25])


# --- the bounded scan (#3065), measured in the bytes the scan decodes as JSON

PAD = "a" * 20000


def padding(t, entries=200):
    """Appends <entries> entries holding neither searched literal."""
    for _ in range(entries):
        t.text(PAD)
    return t


class Decoded:
    """The paste guard's json, counting the bytes each loads call is handed:
    the payload's decode, core's, is not counted."""

    def __init__(self):
        self.bytes = 0

    def loads(self, text, *args, **kw):
        self.bytes += len(text.encode("utf-8"))
        return json.loads(text, *args, **kw)

    def dumps(self, *args, **kw):
        return json.dumps(*args, **kw)


@pytest.fixture
def decoded(monkeypatch):
    """A function running a decision and returning the bytes it decoded."""
    def measure(decide, transcript, **kw):
        counter = Decoded()
        monkeypatch.setattr(paste_guard, "json", counter)
        try:
            decide(transcript, **kw)
        finally:
            monkeypatch.setattr(paste_guard, "json", json)
        return counter.bytes
    return measure


def built(tmp_path, name, builder):
    """<name>'s transcript built twice by <builder>(transcript, pad), padded
    and bare."""
    return [builder(Transcript(tmp_path / ("%s-%s.jsonl" % (name, pad))), pad)
            for pad in (True, False)]


def pad_if(t, pad):
    return padding(t) if pad else t


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_long_transcript_without_the_needle_decodes_nothing(tmp_path, decoded, decide,
                                                              refused):
    t = padding(Transcript(tmp_path / "long.jsonl").text("Which approach?"))
    t.bash("toolu_k3", 'bash "$ORCH" spec-review apply')

    assert decoded(decide, t) == 0


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_quoted_tail_decodes_its_candidate_lines(tmp_path, decoded, decide, refused):
    t = padding(Transcript(tmp_path / "quoted.jsonl")).text("the pass line ends '; it is saved in x'")

    assert decoded(decide, t) > 0


@pytest.mark.parametrize("decide, refused", LEGS)
@pytest.mark.parametrize("name", ["disarmed-by-apply", "armed-now", "quotes-only"])
def test_padding_holding_neither_literal_is_never_decoded(tmp_path, views, decoded, decide,
                                                          refused, name):
    def build(t, pad):
        pad_if(t, pad)
        if name == "quotes-only":
            t.text("the pass line ends '; it is saved in <path>/view.md'")
        else:
            t.check("toolu_k1", "batch", views["batch"])
        if name == "disarmed-by-apply":
            t.bash("toolu_k2", 'bash "$ORCH" spec-review apply')
        if name == "armed-now":
            return t.text("Looking at it.")
        return pad_if(t, pad)
    padded, bare = built(tmp_path, name, build)

    assert decoded(decide, padded) == decoded(decide, bare)
    if name == "armed-now":
        assert (decide(padded), decide(padded.text(BATCH_VIEW))) == (refused, "allow")


@pytest.mark.parametrize("decide, refused", LEGS)
def test_entries_after_a_human_message_that_disarms_are_not_decoded(tmp_path, views, decoded,
                                                                    decide, refused):
    def build(t, pad):
        t.check("toolu_k1", "batch", views["batch"]).human("carry on")
        return pad_if(t, pad)
    padded, bare = built(tmp_path, "human", build)

    bare_bytes = decoded(decide, bare)
    assert bare_bytes > 0
    assert decoded(decide, padded) - bare_bytes < len(PAD) * 200


@pytest.mark.parametrize("decide, refused", LEGS)
def test_an_unchanged_transcript_over_the_full_window_is_decoded_once(armed, decoded, decide,
                                                                      refused):
    once = decoded(decide, armed)

    assert decoded(decide, armed, env={}, sleep=Sleeps()) == once


@pytest.mark.parametrize("decide, refused", LEGS)
def test_a_re_read_of_a_padded_transcript_decodes_as_much_as_a_bare_one(tmp_path, views,
                                                                        decoded, decide, refused):
    def build(t, pad):
        return pad_if(t, pad).check("toolu_k1", "batch", views["batch"]).text("Looking at it.")
    padded, bare = built(tmp_path, "reread", build)

    measured = [decoded(decide, t, env={}, sleep=Sleeps(then=lambda t=t: t.text(BATCH_VIEW)))
                for t in (padded, bare)]
    assert measured[0] == measured[1]


# --- the searched literals, as JSON writes them

def seam(tmp_path, needle, command, where):
    """A transcript whose pass line ends in <needle> before /tmp/x/view.md,
    with a Bash call of <command> answered by it (combined) or after it."""
    t = Transcript(tmp_path / "seam.jsonl")
    if where == "combined":
        t.bash("toolu_s1", command)
    t.entry("user", [{"type": "tool_result", "tool_use_id": "toolu_s1",
                      "content": "batch.md passes: 2 items%s/tmp/x/view.md" % needle}])
    if where == "after":
        t.bash("toolu_s2", command)
    return t


def armed_view(t):
    """The view.md the scan finds armed on <t>, or None."""
    found = paste_guard.scan(str(t))
    return found and found[0]


@pytest.mark.parametrize("where", ["after", "combined"])
@pytest.mark.parametrize("apply", ['APPLYME', 'A\\"P"Y\\'], ids=["plain", "quote-backslash"])
def test_the_apply_literal_disarms_where_json_escapes_it(tmp_path, monkeypatch, where, apply):
    monkeypatch.setattr(paste_guard, "APPLY", apply)

    assert armed_view(seam(tmp_path, paste_guard.NEEDLE, "run %s now" % apply, where)) is None


@pytest.mark.parametrize("where", ["after", "combined"])
def test_a_command_without_the_apply_literal_does_not_disarm(tmp_path, monkeypatch, where):
    monkeypatch.setattr(paste_guard, "APPLY", "zzz")

    assert armed_view(seam(tmp_path, paste_guard.NEEDLE, "run spec-review apply now",
                           where)) == "/tmp/x/view.md"


@pytest.mark.parametrize("needle", ['a"b\\c', 'x\\.^$|?*+()[]{} '],
                         ids=["quote-backslash", "regex-metacharacters"])
def test_the_needle_arms_on_its_literal_tail_where_json_escapes_it(tmp_path, monkeypatch,
                                                                   needle):
    monkeypatch.setattr(paste_guard, "NEEDLE", needle)

    assert armed_view(seam(tmp_path, needle, "noop", "after")) == "/tmp/x/view.md"


@pytest.mark.parametrize("needle, tail", [("; saved at ", "; it is saved in "),
                                           ("x\\.^$|?*+()[]{} ", "x\\X^$|?*+()[]{} ")],
                         ids=["the-old-tail", "another-character-for-the-dot"])
def test_the_needle_arms_on_no_other_tail(tmp_path, monkeypatch, needle, tail):
    monkeypatch.setattr(paste_guard, "NEEDLE", needle)

    assert armed_view(seam(tmp_path, tail, "noop", "after")) is None


def test_a_nul_bearing_line_after_a_live_pass_line_is_skipped(tmp_path):
    t = seam(tmp_path, paste_guard.NEEDLE, "noop", "after").raw(b"garbage\0line\n")

    assert armed_view(t) == "/tmp/x/view.md"


def test_the_instruction_names_the_view_md_and_ends_on_its_contents(views):
    text = paste_guard.instruction(str(views["tickets"]))

    assert str(views["tickets"]) in text and text.endswith(TICKETS_VIEW.rstrip("\n"))


# --- Antigravity: ask_question and Stop, on agy's transcript_full.jsonl

# hook.py's env for a hook it runs with `--host antigravity`, the window
# dropped.
AGY = dict(NO_WAIT, ORCH_HOOK_HOST="antigravity")

TRANSCRIPT_FULL = "transcript_full.jsonl"


class AgyTranscript:
    """agy's transcript_full.jsonl being written, in the step shape the probe
    recorded: one step per line, each with its step_index, source, type and
    content, a PLANNER_RESPONSE step's tool calls in tool_calls."""

    def __init__(self, directory):
        directory.mkdir(exist_ok=True)
        self.path = directory / TRANSCRIPT_FULL
        self.path.write_bytes(b"")
        self.steps = 0

    def __str__(self):
        return str(self.path)

    def step(self, kind, source, content="", **more):
        fields = dict({"step_index": self.steps, "source": source, "type": kind,
                       "content": content}, **more)
        with open(self.path, "a") as f:
            f.write(json.dumps(fields) + "\n")
        self.steps += 1
        return self

    def human(self, text, source="USER_EXPLICIT"):
        return self.step("USER_INPUT", source, text)

    def response(self, content="", commands=()):
        """A PLANNER_RESPONSE step: <content>, then one run_command call per
        command of <commands>."""
        calls = [{"name": "run_command", "args": {"CommandLine": command,
                                                  "WaitMsBeforeAsync": 500}}
                 for command in commands]
        return self.step("PLANNER_RESPONSE", "MODEL", content, tool_calls=calls)

    def result(self, text):
        return self.step("GENERIC", "SYSTEM", text)

    def check(self, view):
        """A passing batch check run as one run_command, its result <view>'s
        view then the pass line naming <view>."""
        return self.response(commands=[CHECK_COMMAND]).result(checked(view))


def checked(view):
    """A passing batch check's output: <view>'s view, then the pass line
    naming it."""
    return "%s\n%s" % (view.read_text(), pass_line("batch", view))


@pytest.fixture
def agy_armed(tmp_path, views):
    """agy's transcript armed by a batch check, its view never pasted."""
    return AgyTranscript(tmp_path / "brain").human("review the spec").check(views["batch"])


def agy_ask(transcript_path, tool="ask_question"):
    """main's answer to agy's PreToolUse on <tool>, reading <transcript_path>."""
    return paste_guard.main(agy_tool_call(
        "PreToolUse", "c1", tool, {}, transcriptPath=str(transcript_path)), AGY)


def agy_stop(transcript_path, execution=0, continuation=False):
    """stop_main's answer to agy's Stop, reading <transcript_path>."""
    return paste_guard.stop_main(agy_event(
        "Stop", "c1", transcriptPath=str(transcript_path), executionNum=execution,
        continuationActive=continuation), AGY)


def test_on_antigravity_an_armed_ask_question_is_denied_in_agy_s_shape(agy_armed, views):
    assert json.loads(agy_ask(agy_armed).out) == {
        "decision": "deny",
        "reason": paste_guard.DENY_LEAD + paste_guard.instruction(str(views["batch"]))}


def test_on_antigravity_an_armed_turn_end_is_refused_with_agy_s_continue(agy_armed, views):
    assert json.loads(agy_stop(agy_armed).out) == {
        "decision": "continue",
        "reason": paste_guard.BLOCK_LEAD + paste_guard.instruction(str(views["batch"]))}


def agy_ask_decision(transcript_path):
    """The ask leg's decision on agy's transcript at <transcript_path>, as
    decided reads it."""
    return decided(agy_ask(transcript_path))[0]


def agy_stop_decision(transcript_path):
    """The stop leg's decision on agy's transcript at <transcript_path>, as
    decided reads it."""
    return decided(agy_stop(transcript_path))[0]


# Each leg's decision on Antigravity, and the decision it refuses with.
AGY_LEGS = [pytest.param(agy_ask_decision, "deny", id="ask"),
            pytest.param(agy_stop_decision, "continue", id="stop")]


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_the_view_pasted_in_a_later_response_is_allowed(agy_armed, decide, refused):
    agy_armed.response("The batch:\n\n%s\n\nWhich way?" % BATCH_VIEW)

    assert decide(agy_armed) == "allow"


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_the_view_pasted_only_in_the_check_s_own_response_is_refused(
        tmp_path, views, decide, refused):
    t = AgyTranscript(tmp_path / "brain").response(BATCH_VIEW, [CHECK_COMMAND])
    t.result(checked(views["batch"]))

    assert decide(t) == refused


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_a_later_spec_review_apply_disarms(agy_armed, decide, refused):
    agy_armed.response(commands=[APPLY_COMMAND]).result("applied")

    assert decide(agy_armed) == "allow"


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
@pytest.mark.parametrize("source, disarms", [("USER_EXPLICIT", True), ("SYSTEM", False)])
def test_on_antigravity_a_later_human_message_disarms_and_no_other_input_does(
        agy_armed, decide, refused, source, disarms):
    agy_armed.human("2 is fine, apply the rest", source)

    assert decide(agy_armed) == ("allow" if disarms else refused)


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_a_check_and_apply_in_one_run_command_leaves_it_disarmed(
        tmp_path, views, decide, refused):
    t = AgyTranscript(tmp_path / "brain").response(
        commands=["%s && %s" % (CHECK_COMMAND, APPLY_COMMAND)])
    t.result(checked(views["batch"]))

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_a_check_and_an_apply_as_two_calls_of_one_step_leave_it_armed(
        tmp_path, views, decide, refused):
    t = AgyTranscript(tmp_path / "brain").response(commands=[CHECK_COMMAND, APPLY_COMMAND])
    t.result(checked(views["batch"])).result("applied")

    assert decide(t) == refused


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_a_generic_step_past_its_step_s_last_call_answers_none_and_arms(
        tmp_path, views, decide, refused):
    t = AgyTranscript(tmp_path / "brain").response(commands=[APPLY_COMMAND])
    t.result("applied").result(checked(views["batch"]))

    assert decide(t) == refused


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
@pytest.mark.parametrize("shape", ["the-file", "its-directory", "a-sibling-file"])
def test_on_antigravity_the_transcript_is_found_through_each_transcript_path_shape(
        agy_armed, decide, refused, shape):
    given = {"the-file": agy_armed.path, "its-directory": agy_armed.path.parent,
             "a-sibling-file": agy_armed.path.parent / "transcript.jsonl"}[shape]

    assert decide(given) == refused


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
@pytest.mark.parametrize("given", ["", "none", "none/transcript_full.jsonl"],
                         ids=["no-path", "missing-directory", "missing-file"])
def test_on_antigravity_no_transcript_path_or_a_missing_transcript_allows(
        tmp_path, decide, refused, given):
    assert decide(tmp_path / given if given else "") == "allow"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_an_unreadable_transcript_allows(agy_armed, decide, refused):
    agy_armed.path.chmod(0)

    assert decide(agy_armed) == "allow"


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_an_unarmed_transcript_allows(tmp_path, decide, refused):
    t = AgyTranscript(tmp_path / "brain").human("hi").response("Hello.", ["ls"]).result("a b")

    assert decide(t) == "allow"


@pytest.mark.parametrize("decide, refused", AGY_LEGS)
def test_on_antigravity_a_tool_call_that_is_no_object_allows(agy_armed, decide, refused):
    agy_armed.step("PLANNER_RESPONSE", "MODEL", "", tool_calls=["run_command"])

    assert decide(agy_armed) == "allow"


@pytest.mark.parametrize("execution, continuation", [(1, False), (0, True)],
                         ids=["execution-num", "continuation-active"])
def test_on_antigravity_a_stop_already_going_on_from_a_refusal_allows(agy_armed, execution,
                                                                      continuation):
    assert agy_stop(agy_armed, execution, continuation) == ("", "", 0)


@pytest.mark.parametrize("tool", ["run_command", "AskUserQuestion"])
def test_on_antigravity_a_tool_other_than_ask_question_is_allowed(agy_armed, tool):
    assert agy_ask(agy_armed, tool) == ("", "", 0)
