"""The Standing module against the gh fake on a tmp_path store: the read and
its label half, the Pickup rule and the sync-request reads, the phase-redo
rule, the phase labels, the claims read and create, the single writes (begin,
sync request, resume) and the chain transitions (stop, sync finish, sync
dropped, limit stop, claim release, the finished phase's close), each failure
dying with the writes that landed and the claim held, and the resumable chain's
landed record - the cases the deleted bash Standing sections held, save those
with no bash original: the cases of orch.standing's departures from bash, among
them the claim identity with its hash of the main checkout's path, the
dropped-intent wording for an approved PR, and the landed record that cannot be
written; and cases the Python suite added, among them the stop read back through
Chain.noted_stop. Ask and re-entry are driven through autopilot.run in
test_autopilot_questions.py, their partway failures here."""
from __future__ import annotations

import hashlib
import json
import os
import socket

import pytest

from conftest import (PINNED_CLOCK, comments_answer, died_of, fake, hold_flow, marker_of,
                      read_only, snapshot)
from orch.gh import ClaimRow, GhFailed
from orch.gh_fake import FakeGh
from orch.standing import (Chain, NotedStop, PrApproval, Standing, claim_of, claims_read,
                           claims_read_or_die, host_id, phase_labels_in, redo_phase,
                           standing_ask, standing_begin,
                           standing_claim, standing_claim_release, standing_finish,
                           standing_human_guard, standing_limit_stop, standing_of, standing_read,
                           standing_reenter, standing_resume, standing_stop,
                           standing_sync_dropped, standing_sync_finish, standing_sync_request)

# This machine's claim identity for the main checkout "/": sha256 of "/" starts 8a5edab2.
ROOT_CLONE_ID = socket.gethostname() + "-8a5edab2"


def test_the_phase_labels_among_labels_are_named_in_table_order_in_any_case():
    assert phase_labels_in(["orch:done", "bug", "ORCH:Spec", "orch:plan", "orch:running"]) \
        == ["spec", "done"]


@pytest.fixture
def state(tmp_path):
    """A flow's state.json at phase spec, under tmp_path/.orchestrator: its
    path, a str."""
    return str(hold_flow(tmp_path, phase="spec"))


def phase_of(state):
    with open(state) as f:
        return json.load(f)["phase"]


@pytest.fixture
def running(seed):
    """Issue #50 at orch:spec with a session running on it and its claim
    held."""
    seed.issue(50, "open", "orch:spec", "orch:running")
    seed.claim(50)


def finish(seed, state, phase="implement", reason="wrote the spec"):
    standing_finish(fake(seed), "50", phase, reason, state, lambda: PINNED_CLOCK)


def test_a_finish_moves_the_phase_label_records_the_phase_and_releases_the_claim(
        seed, state, running, capsys):
    finish(seed, state)

    assert capsys.readouterr() == ("", "")
    assert seed.labels_of(50) == ["orch:implement"]
    assert phase_of(state) == "implement"
    assert seed.claim_held(50) is False


def test_a_finish_removes_every_other_phase_label_whatever_its_case(seed, state, capsys):
    seed.issue(50, "open", "bug", "ORCH:Spec", "orch:review", "orch:running")
    seed.claim(50)

    finish(seed, state, phase="review")

    assert seed.labels_of(50) == ["bug", "orch:review"]


@pytest.mark.parametrize("fail, reason, landed", [
    (("adapter_issue_state_labels", 0, "HTTP 502"), "wrote the spec",
     "could not read the labels on issue #50: HTTP 502 - writes that landed: wrote the spec"),
    (("adapter_issue_relabel", 0, "HTTP 500"), "",
     "could not move the phase label to orch:implement on issue #50: HTTP 500 - writes that"
     " landed: none"),
], ids=["label read", "label move"])
def test_a_finish_failing_before_its_label_moves_records_no_phase(
        seed, state, running, capsys, fail, reason, landed):
    seed.fail_after(*fail)

    assert died_of(capsys, lambda: finish(seed, state, reason=reason)) == (
        1, "", "orch: %s; the claim stays held\n" % landed)
    assert seed.labels_of(50) == ["orch:spec", "orch:running"]
    assert phase_of(state) == "spec"
    assert seed.claim_held(50) is True


def test_a_finish_failing_in_its_release_has_recorded_the_phase_and_holds_the_claim(
        seed, state, running, capsys):
    seed.fail_after("adapter_claim_delete", 0, "HTTP 500")

    assert died_of(capsys, lambda: finish(seed, state, reason="")) == (
        1, "", "orch: could not delete the claim ref on issue #50: HTTP 500 - writes that"
               " landed: moved the phase label to orch:implement, recorded phase implement,"
               " removed orch:running; the claim stays held\n")
    assert seed.labels_of(50) == ["orch:implement"]
    assert phase_of(state) == "implement"
    assert seed.claim_held(50) is True


def test_a_finish_failing_on_its_phase_write_leaves_the_label_one_step_ahead_then_re_runs(
        seed, state, running, capsys):
    with read_only(os.path.dirname(state)):
        assert died_of(capsys, lambda: finish(seed, state)) == (
            1, "", "orch: could not record phase implement in %s - writes that landed: wrote"
                   " the spec, moved the phase label to orch:implement; the claim stays held\n"
                   % state)
        assert seed.labels_of(50) == ["orch:running", "orch:implement"]
        assert seed.claim_held(50) is True
        assert phase_of(state) == "spec"

    finish(seed, state)

    assert seed.labels_of(50) == ["orch:implement"]
    assert seed.claim_held(50) is False
    assert phase_of(state) == "implement"


# --- the read ---------------------------------------------------------------------


@pytest.mark.parametrize("labels, standing", [
    (("Orch:Implement", "orch:running", "needs-human", "bug"),
     Standing("OPEN", ["Orch:Implement", "orch:running", "needs-human", "bug"], "implement",
              "orch:implement", True, True, False, False)),
    (("orch:done", "orch:sync", "orch:limited"),
     Standing("OPEN", ["orch:done", "orch:sync", "orch:limited"], "", "orch:done", False, False,
              True, True)),
    (("orch:done", "orch:spec"),
     Standing("OPEN", ["orch:done", "orch:spec"], "spec", "orch:spec orch:done", False, False,
              False, False)),
    ((), Standing("OPEN", [], "", "", False, False, False, False)),
])
def test_the_standing_read_fills_the_label_half_from_one_issue_read(seed, labels, standing):
    seed.issue(7, "open", *labels)

    assert standing_read(fake(seed), 7) == (standing, "")


def test_a_failed_read_hands_back_gh_s_reason_printing_nothing(seed, capsys):
    seed.issue(5, "open", "orch:spec")
    seed.fail("adapter_issue_state_labels", "HTTP 502")

    assert standing_read(fake(seed), 5) == (None, "HTTP 502")
    assert capsys.readouterr() == ("", "")


def test_the_human_guard_dies_in_one_line_naming_gh_and_the_reason(seed, capsys):
    seed.issue(5, "open", "needs-human")
    seed.fail("adapter_issue_state_labels", "HTTP 502")

    assert died_of(capsys, lambda: standing_human_guard(fake(seed), "5")) == (
        1, "", "orch: gh could not read issue #5: HTTP 502\n")


# --- the phase-redo rule ------------------------------------------------------------


@pytest.mark.parametrize("labelled, recorded, redo", [
    ("implement", "review", "review"),
    ("spec", "implement", "spec"),
    ("spec", "review", None),
    ("review", "implement", None),
])
def test_the_phase_redo_rule_steps_back_only_from_review_and_implement(labelled, recorded, redo):
    assert redo_phase(labelled, recorded) == redo


# --- the Pickup rule and the sync-request reads -----------------------------------


@pytest.mark.parametrize("issue_state, labels, pickable", [
    ("open", ("orch:spec",), True),
    ("open", ("orch:spec", "orch:running"), False),
    ("open", ("orch:spec", "needs-human"), False),
    ("closed", ("orch:spec",), False),
    ("open", ("orch:done",), False),
    ("open", ("orch:spec", "orch:limited"), True),
    ("open", ("orch:done", "orch:sync"), True),
], ids=["a live phase", "running", "waiting on the human", "closed", "done alone", "limited",
        "a sync request"])
def test_the_label_half_of_the_pickup_rule(seed, issue_state, labels, pickable):
    seed.issue(10, issue_state, *labels)

    assert standing_read(fake(seed), 10)[0].pickable() is pickable


@pytest.mark.parametrize("labels, sync, session", [
    (("orch:done", "orch:sync"), True, "sync"),
    (("orch:review", "orch:sync"), False, "review"),
    (("orch:sync",), False, ""),
    (("orch:done",), False, ""),
], ids=["done and sync", "a live phase is its phase's", "sync with no done", "done alone"])
def test_a_sync_request_is_orch_sync_on_a_done_issue_with_no_live_phase(labels, sync, session):
    standing = standing_of("OPEN", labels)

    assert (standing.is_sync(), standing.session_phase()) == (sync, session)


# --- the claims -------------------------------------------------------------------


def test_the_claims_read_keys_each_claim_by_its_issue(seed):
    seed.claim(21, "other-host", 7, "2026-01-01T00:00:00Z", "implement")
    seed.claim(20, None, 8, "2026-02-02T00:00:00Z", "spec")

    claims = claims_read_or_die(fake(seed))

    assert [claim.issue for claim in claims] == ["20", "21"]
    assert claim_of(claims, 21) == ClaimRow("21", "other-host", "7", "implement",
                                            "2026-01-01T00:00:00Z")
    assert claim_of(claims, 99) is None


def test_a_failed_claims_read_dies_or_hands_back_the_reason_quietly(seed, capsys):
    seed.fail("adapter_claim_list", "boom")

    assert claims_read(fake(seed)) == (None, "boom")
    assert capsys.readouterr() == ("", "")
    assert died_of(capsys, lambda: claims_read_or_die(fake(seed))) == (
        1, "", "orch: could not list the claims on origin: boom\n")


def test_orch_host_id_set_is_the_claim_identity_whatever_the_main_checkout(tmp_path):
    env = {"ORCH_HOST_ID": "autopilot-abc123"}

    assert host_id(env, "/") == host_id(env, str(tmp_path)) == "autopilot-abc123"


@pytest.mark.parametrize("env", [{}, {"ORCH_HOST_ID": ""}], ids=["unset", "empty"])
def test_without_orch_host_id_the_claim_identity_is_the_hostname_and_the_main_checkout_s_hash(
        env):
    assert host_id(env, "/") == ROOT_CLONE_ID


def test_one_main_checkout_gives_one_claim_identity_through_a_symlink_too(tmp_path):
    (tmp_path / "clone").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "clone")

    assert host_id({}, str(tmp_path / "clone")) == host_id({}, str(tmp_path / "clone")) \
        == host_id({}, str(tmp_path / "link"))


def test_a_main_checkout_path_with_non_utf8_bytes_hashes_its_raw_bytes():
    # git's output is decoded with surrogateescape, so byte 0xff arrives as \udcff.
    main = os.fsdecode(b"/nonexistent-\xff")
    digest = hashlib.sha256(b"/nonexistent-\xff").hexdigest()

    assert host_id({}, main) == socket.gethostname() + "-" + digest[:8]


def test_a_claim_taken_is_on_origin_with_exactly_its_row_s_fields(seed):
    claim = ClaimRow("30", "autopilot-abc123", "1", "spec", "2026-01-02T03:04:05Z")

    assert standing_claim(fake(seed), claim) == (0, "")
    assert claim_of(claims_read_or_die(fake(seed)), 30) == claim


def test_a_claim_on_a_held_issue_loses_the_race_and_any_other_failure_names_the_reason(seed):
    seed.claim(30)
    claim = ClaimRow("30", "this-host", "2", "review", "2026-01-02T03:04:05Z")

    assert standing_claim(fake(seed), claim) == (2, "")
    seed.fail("adapter_claim_create", "HTTP 500")
    assert standing_claim(fake(seed), claim._replace(issue="32")) == (1, "HTTP 500")


# --- the single writes ------------------------------------------------------------


def test_a_sync_request_adds_orch_sync_and_keeps_orch_done(seed):
    seed.issue(49, "open", "orch:done")

    assert standing_sync_request(fake(seed), "49") == ""
    assert seed.labels_of(49) == ["orch:done", "orch:sync"]
    assert standing_read(fake(seed), 49)[0].is_sync() is True


def test_resume_removes_needs_human_or_hands_back_the_reason(seed, capsys):
    seed.issue(80, "open", "needs-human", "orch:spec")
    assert standing_resume(fake(seed), "80") == ""
    assert seed.labels_of(80) == ["orch:spec"]
    seed.issue(81, "open", "needs-human", "orch:spec")
    seed.fail("adapter_issue_relabel", "HTTP 500")

    assert standing_resume(fake(seed), "81") == "HTTP 500"
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("limited, labels", [
    (True, ["orch:spec", "orch:running"]), (False, ["orch:spec", "orch:limited", "orch:running"]),
], ids=["limited", "not limited"])
def test_begin_adds_orch_running_removing_orch_limited_when_asked(seed, limited, labels):
    seed.issue(60, "open", "orch:spec", "orch:limited")

    assert standing_begin(fake(seed), "60", limited) == ""
    assert seed.labels_of(60) == labels


@pytest.mark.parametrize("after, reason, labels", [
    (0, "step removing orch:limited failed: HTTP 500", ["orch:spec", "orch:limited"]),
    (1, "step adding orch:running failed: HTTP 500", ["orch:spec"]),
], ids=["the limited removal", "the running addition"])
def test_a_failed_begin_hands_back_the_step_s_wording(seed, capsys, after, reason, labels):
    seed.issue(62, "open", "orch:spec", "orch:limited")
    seed.fail_after("adapter_issue_relabel", after, "HTTP 500")

    assert standing_begin(fake(seed), "62", True) == reason
    assert capsys.readouterr() == ("", "")
    assert seed.labels_of(62) == labels


# --- the chain transitions ----------------------------------------------------------


@pytest.fixture
def chain_of(seed):
    """A chain on issue #<n> through the gh fake, its keyword arguments
    Chain's."""
    return lambda n, **kwargs: Chain(fake(seed), str(n), **kwargs)


def tr_seed(seed, n, *labels):
    seed.issue(n, "open", *labels)
    seed.claim(n)


def flags(seed, n):
    """Issue #n's live phase and its running, needs-human and limited
    flags, as the standing read gives them."""
    standing = standing_of("OPEN", seed.labels_of(n))
    return standing.phase, standing.running, standing.human, standing.limited


def test_a_sync_finish_removes_orch_sync_keeps_orch_done_and_releases(seed, chain_of):
    tr_seed(seed, 140, "orch:done", "orch:sync", "orch:running")

    standing_sync_finish(chain_of(140))

    assert (seed.labels_of(140), seed.claim_held(140)) == (["orch:done"], False)


def test_a_sync_finish_failing_on_the_release_names_the_writes_that_landed(
        seed, capsys, chain_of):
    tr_seed(seed, 143, "orch:done", "orch:sync", "orch:running")
    seed.fail("adapter_claim_delete", "HTTP 500")

    assert died_of(capsys, lambda: standing_sync_finish(chain_of(143)))[2] == (
        "orch: could not delete the claim ref on issue #143: HTTP 500 - writes that landed:"
        " removed orch:sync, removed orch:running; the claim stays held\n")
    assert seed.claim_held(143) is True


@pytest.mark.parametrize("auto_sync, following", [
    (False, "To sync again, run `orch.sh autopilot sync 141`."),
    (True, "Once the label is gone, the watcher files a new sync request by itself once the"
           " PR conflicts with its base and the base's CI is not failing (a PR that"
           " repairs the base's breakage does not wait for that CI); or run"
           " `orch.sh autopilot sync 141` to sync now."),
], ids=["auto-sync off", "auto-sync on"])
def test_the_dropped_intent_stop_swaps_orch_sync_for_needs_human_and_lists_the_intents(
        seed, chain_of, auto_sync, following):
    tr_seed(seed, 141, "orch:done", "orch:sync", "orch:running")

    standing_sync_dropped(chain_of(141), "- keep the cache flag (see https://x/y#c1)", auto_sync,
                          PrApproval.NONE)

    assert (sorted(seed.labels_of(141)), seed.claim_held(141)) == (
        ["needs-human", "orch:done"], False)
    assert seed.comments_of(141) == [
        marker_of("failure", "sync") + "\nThe sync was pushed, but its resolvers dropped"
        " these intents:\n\n- keep the cache flag (see https://x/y#c1)\n\nNo reply is needed."
        " Review the dropped intents; if you accept them, remove needs-human. To reject one,"
        " restore it on the branch first, then remove the label. The issue no longer carries"
        " orch:sync. " + following + "\n"]


@pytest.mark.parametrize("approval, following", [
    (PrApproval.GIVEN,
     "The PR is approved for merging: removing needs-human accepts the dropped intents and lets"
     " the watcher merge it. To reject one, restore it on the branch first, then approve the PR"
     " again with `orch.sh autopilot merge 141`, which also removes the label: a new commit"
     " withdraws the approval. The issue no longer carries orch:sync."),
    (PrApproval.UNKNOWN,
     "Review the dropped intents; if you accept them, remove needs-human. To reject one, restore"
     " it on the branch first, then remove the label. The issue no longer carries orch:sync. It"
     " could not be told whether the PR is approved for merging. If it is, removing needs-human"
     " also lets the watcher merge it, and restoring an intent withdraws the approval, so approve"
     " the PR again after that. If it is not, nothing is merged. To sync again, run"
     " `orch.sh autopilot sync 141`."),
], ids=["approved", "not known"])
def test_the_dropped_intent_stop_says_what_removing_needs_human_does_to_an_approved_pr(
        seed, chain_of, approval, following):
    tr_seed(seed, 141, "orch:done", "orch:sync", "orch:running")

    standing_sync_dropped(chain_of(141), "- a flag", False, approval)

    assert seed.comments_of(141) == [
        marker_of("failure", "sync") + "\nThe sync was pushed, but its resolvers dropped"
        " these intents:\n\n- a flag\n\nNo reply is needed. " + following + "\n"]


def test_a_failure_stop_of_a_sync_keeps_orch_sync_and_names_the_sync(seed, chain_of):
    tr_seed(seed, 142, "orch:done", "orch:sync", "orch:running")

    standing_stop(chain_of(142), "failure", "sync", "the resolver gave up")

    assert (sorted(seed.labels_of(142)), seed.claim_held(142)) == (
        ["needs-human", "orch:done", "orch:sync"], False)
    assert "Autopilot failed in the sync: the resolver gave up" in seed.comments_of(142)[0]


@pytest.mark.parametrize("kind, phase, prose", [
    ("refusal", "spec", "Autopilot refused to run the spec phase: no plan\n\nThe issue is"
     " labelled needs-human. Remove the label once this is settled and the watcher picks the"
     " spec phase up again.\n"),
    ("failure", "review", "Autopilot failed in the review phase: no plan\n\nThe issue is"
     " labelled needs-human; nothing is retried automatically except a usage-limit stop"
     " labelled `orch:limited`. Remove the label to have the watcher start the review phase"
     " again.\n"),
])
def test_a_stop_adds_needs_human_drops_limited_comments_under_its_marker_and_releases(
        seed, chain_of, kind, phase, prose):
    tr_seed(seed, 56, "orch:spec", "orch:running", "orch:limited")

    standing_stop(chain_of(56), kind, phase, "no plan")

    assert (flags(seed, 56), seed.claim_held(56)) == (("spec", False, True, False), False)
    assert seed.comments_of(56) == [marker_of(kind, phase) + "\n" + prose]


def test_a_refusal_puts_a_detail_beginning_with_a_fence_on_its_own_line_and_closes_it(
        seed, chain_of):
    tr_seed(seed, 56, "orch:spec", "orch:running")

    standing_stop(chain_of(56), "refusal", "spec", "```\nno plan")

    assert seed.comments_of(56) == [
        marker_of("refusal", "spec") + "\nAutopilot refused to run the spec phase:\n\n```\nno plan"
        "\n```\n\nThe issue is labelled needs-human. Remove the label once this is settled and the"
        " watcher picks the spec phase up again.\n"]


@pytest.mark.parametrize("fail, landed", [
    (("adapter_issue_relabel", 0),
     "could not add needs-human, remove orch:limited on issue #57: HTTP 500 - writes that"
     " landed: none"),
    (("adapter_claim_delete", 0),
     "could not delete the claim ref on issue #57: HTTP 500 - writes that landed: added"
     " needs-human, removed orch:limited, posted the failure comment, removed orch:running"),
], ids=["its first write", "the claim delete"])
def test_a_stop_failing_partway_names_the_writes_that_landed_the_claim_held(
        seed, capsys, chain_of, fail, landed):
    tr_seed(seed, 57, "orch:spec", "orch:running")
    seed.fail_after(*fail, "HTTP 500")

    assert died_of(capsys, lambda: standing_stop(chain_of(57), "failure", "spec", "boom")) == (
        1, "", "orch: %s; the claim stays held\n" % landed)
    assert seed.claim_held(57) is True


def test_a_stop_of_an_empty_phase_dies_writing_nothing(seed, store, capsys, chain_of):
    tr_seed(seed, 59, "orch:spec", "orch:running")
    before = snapshot(store)

    assert died_of(capsys, lambda: standing_stop(chain_of(59), "failure", "", "boom"))[0] == 1
    assert snapshot(store) == before


def test_ask_failing_partway_names_the_writes_that_landed_the_claim_held(
        seed, capsys, chain_of):
    tr_seed(seed, 74, "orch:spec", "orch:running")
    seed.fail_after("adapter_claim_delete", 0, "HTTP 500")

    assert died_of(capsys, lambda: standing_ask(chain_of(74), "spec", "Q", "o")) == (
        1, "", "orch: could not delete the claim ref on issue #74: HTTP 500 - writes that"
               " landed: posted the spec question comment, added needs-human, removed"
               " orch:running; the claim stays held\n")
    assert seed.claim_held(74) is True


@pytest.mark.parametrize("earlier, fail, landed", [
    (2, ("adapter_issue_relabel", 0),
     "could not add needs-human on issue #75: HTTP 500 - writes that landed: posted the review"
     " question comment"),
    (0, ("adapter_issue_comments", 0),
     "could not read issue #75's comments to count the automatic re-entries in a row: HTTP 500"
     " - writes that landed: none"),
], ids=["the ask path's label", "its comments read"])
def test_reenter_failing_partway_names_the_writes_that_landed_the_claim_held(
        seed, capsys, chain_of, earlier, fail, landed):
    tr_seed(seed, 75, "orch:review", "orch:running")
    for day in range(earlier):
        seed.comment(75, "o", "2026-01-0%dT00:00:00Z" % (day + 1),
                     marker_of("reentry", "review") + "\nr")
    seed.fail_after(*fail, "HTTP 500")

    assert died_of(capsys, lambda: standing_reenter(chain_of(75), "review", "R",
                                                    lambda: "o")) == (
        1, "", "orch: %s; the claim stays held\n" % landed)
    assert seed.claim_held(75) is True


# --- the limit stop -------------------------------------------------------------------

PAUSE = "2026-01-01T01:00:00Z"


def limit_stop(chain, cause="", reset="", log="log"):
    standing_limit_stop(chain, "spec", reset, PAUSE, 1, log, cause)


def test_a_usage_limit_stop_adds_limited_comments_and_releases(seed, chain_of):
    tr_seed(seed, 60, "orch:spec", "orch:running")

    limit_stop(chain_of(60))

    assert (flags(seed, 60), seed.claim_held(60)) == (("spec", False, False, True), False)
    assert seed.comments_of(60) == [
        marker_of("limited", "spec") + "\nThe session stopped on a usage limit in the spec phase;"
        " it gave no reset time, so the watcher falls back to a one-hour limit pause, until "
        + PAUSE + ".\n\nThe issue is labelled orch:limited; retry 1 of 2, started once the limit"
        " pause has passed.\n\nLog: `log`\n"]


def test_the_second_limit_stop_in_a_row_stays_limited(seed, chain_of):
    tr_seed(seed, 69, "orch:spec", "orch:running")
    seed.comment(69, "o", "2026-01-01T00:00:00Z", marker_of("limited", "spec"))

    limit_stop(chain_of(69))

    assert flags(seed, 69) == ("spec", False, False, True)
    assert "retry 2 of 2" in seed.comments_of(69)[-1]


def test_the_third_limit_stop_in_a_row_is_a_needs_human_failure_stop(seed, chain_of):
    tr_seed(seed, 67, "orch:spec", "orch:running")
    for day in (1, 2):
        seed.comment(67, "o", "2026-01-0%dT00:00:00Z" % day, marker_of("limited", "spec"))

    limit_stop(chain_of(67))

    assert (flags(seed, 67), seed.claim_held(67)) == (("spec", False, True, False), False)
    assert seed.comments_of(67)[-1].startswith(
        marker_of("failure", "spec") + "\nAutopilot failed in the spec phase: the session"
        " stopped on a usage limit (the session gave no reset time) and exited with code 1, the"
        " third in a row in the spec phase; log: `log`\n")


@pytest.mark.parametrize("prepare, reason", [
    (lambda seed: seed.fail("adapter_issue_comments", "HTTP 500 comments"), "HTTP 500 comments"),
    (lambda seed: seed.lag("adapter_issue_comments", 1, comments_answer(False)),
     "its comments did not parse"),
], ids=["gh fails", "a comment body is no text"])
def test_comments_that_cannot_be_read_fail_a_limit_stop_writing_nothing(
        seed, capsys, chain_of, prepare, reason):
    tr_seed(seed, 70, "orch:spec", "orch:running")
    prepare(seed)
    before = seed.settled()

    assert died_of(capsys, lambda: limit_stop(chain_of(70))) == (
        1, "", "orch: could not read issue #70's comments to count the stops in a row: "
        + reason + " - writes that landed: none; the claim stays held\n")
    assert seed.settled() == before


def test_a_github_limit_stop_adds_no_label_and_names_the_rate_limit_and_its_reset(
        seed, chain_of):
    tr_seed(seed, 95, "orch:spec", "orch:running")

    limit_stop(chain_of(95), "github", PAUSE)

    assert (flags(seed, 95), seed.claim_held(95)) == (("spec", False, False, False), False)
    assert seed.comments_of(95) == [
        marker_of("limited", "spec", "github") + "\nThe session stopped on the GitHub API rate"
        " limit in the spec phase, which resets " + PAUSE + ".\n\nRetry 1 of 2: the issue is"
        " picked up again by the next tick, no label is added.\n\nLog: `log`\n"]


def test_the_third_limit_stop_whatever_its_causes_fails_naming_the_github_cause(
        seed, chain_of):
    tr_seed(seed, 97, "orch:spec", "orch:running")
    seed.comment(97, "o", "2026-01-01T00:00:00Z", marker_of("limited", "spec"))
    seed.comment(97, "o", "2026-01-01T00:00:01Z", marker_of("limited", "spec", "github"))

    limit_stop(chain_of(97), "github", PAUSE)

    assert (flags(seed, 97), seed.claim_held(97)) == (("spec", False, True, False), False)
    assert ("stopped on the GitHub API rate limit (resets %s) and exited with code 1, the third"
            " in a row" % PAUSE) in seed.comments_of(97)[-1]


@pytest.mark.parametrize("earlier, cause, words", [
    (0, "", "\n\nLog: "),
    (0, "github", "\n\nLog: "),
    (2, "", "the third in a row in the spec phase; log: "),
], ids=["a usage limit", "a GitHub rate limit", "the third in a row"])
def test_a_limit_stop_shows_a_log_path_with_markdown_in_it_whole_as_code(
        seed, chain_of, earlier, cause, words):
    tr_seed(seed, 98, "orch:spec", "orch:running")
    for day in range(earlier):
        seed.comment(98, "o", "2026-01-0%dT00:00:00Z" % (day + 1), marker_of("limited", "spec"))

    limit_stop(chain_of(98), cause, PAUSE, log="/_build_/*all*/a`b/7.log")

    assert words + "``/_build_/*all*/a`b/7.log``\n" in seed.comments_of(98)[-1]


# --- the resumable chain ---------------------------------------------------------------


class LosingGh(FakeGh):
    """The gh fake on a GitHub whose first comment post lands but reports a
    failure."""

    lost = False

    def issue_comment(self, n, *given, **named):
        super().issue_comment(n, *given, **named)
        if not LosingGh.lost:
            LosingGh.lost = True
            raise GhFailed("HTTP 502\n")


@pytest.fixture
def resumed(seed, tmp_path, capsys):
    """Runs a limit stop on issue <n> twice over one landed record, the first
    attempt's comment landing though its call fails, <between> run between
    the attempts: the record's lines."""
    def run(n, between=lambda: None):
        LosingGh.lost = False
        record = str(tmp_path / "record")
        gh = LosingGh(seed.store, {}, sleep=lambda _: None)
        with pytest.raises(SystemExit):
            limit_stop(Chain(gh, str(n), state_file=record))
        between()
        try:
            limit_stop(Chain(gh, str(n), state_file=record))
        except SystemExit:
            pass
        capsys.readouterr()
        return open(record).read().splitlines()
    return run


def limited_comments(seed, n):
    return sum(1 for body in seed.comments_of(n) if body.startswith(marker_of("limited", "spec")))


def test_a_resumed_stop_posts_no_second_comment_keeps_its_count_and_releases(
        seed, resumed):
    tr_seed(seed, 71, "orch:spec", "orch:running")

    record = resumed(71)

    assert "landed\tdeleted the claim ref" in record
    assert (limited_comments(seed, 71), seed.claim_held(71)) == (1, False)
    assert "retry 1 of 2" in seed.comments_of(71)[0]


def test_a_resumed_stop_whose_duplicate_check_fails_posts_nothing(seed, capsys, resumed):
    tr_seed(seed, 72, "orch:spec", "orch:running")

    resumed(72, lambda: seed.fail("adapter_issue_comments", "HTTP 500 read"))

    assert (limited_comments(seed, 72), seed.claim_held(72)) == (1, True)


def test_a_resumed_chain_starts_from_the_writes_an_earlier_attempt_landed(
        seed, tmp_path, capsys):
    record = tmp_path / "record"
    record.write_text("landed\tearlier\n")
    ran = []

    chain = Chain(fake(seed), "7", state_file=str(record))
    chain.step("earlier", "do earlier", lambda: ran.append("earlier"))
    chain.step("later", "do later", lambda: ran.append("later"))

    assert (ran, chain.landed) == (["later"], ["earlier", "later"])
    assert record.read_text() == "landed\tearlier\nlanded\tlater\n"

    def failing():
        raise GhFailed("HTTP 500\n")

    assert died_of(capsys, lambda: chain.step("third", "do third", failing))[2] == (
        "orch: could not do third on issue #7: HTTP 500 - writes that landed: earlier, later;"
        " the claim stays held\n")


def test_a_claim_release_removes_running_then_deletes_the_claim_noting_its_stop(
        seed, chain_of, tmp_path):
    tr_seed(seed, 90, "orch:spec", "orch:running")
    record = tmp_path / "record"

    standing_claim_release(chain_of(90, state_file=str(record)))

    assert (seed.labels_of(90), seed.claim_held(90)) == (["orch:spec"], False)
    assert record.read_text().splitlines()[0] == "stop\tclaim release\tcould not release the claim"


def test_a_noted_stop_reads_back_the_kind_and_first_line_the_stop_note_recorded(
        chain_of, tmp_path):
    record = str(tmp_path / "record")

    chain_of(94, state_file=record).stop_note("failure", "<!-- orch:failure -->\n\nboom\nmore")

    assert chain_of(94, state_file=record).noted_stop() == NotedStop("failure", "boom")


@pytest.mark.parametrize("lines", [
    "landed\tremoved orch:running\n",
    "stop\tno tab here\n",
    "stop\tfailure\tolder\nstop\tno tab here\n",
], ids=["no stop line", "a tab-less line", "a tab-less newest line above a readable one"])
def test_a_record_with_no_readable_newest_stop_line_notes_no_stop(chain_of, tmp_path, lines):
    record = tmp_path / "record"
    record.write_text(lines)

    assert chain_of(95, state_file=str(record)).noted_stop() is None


def test_a_chain_with_no_record_notes_no_stop(chain_of):
    assert chain_of(96).noted_stop() is None


def test_the_newest_of_two_stop_lines_is_the_noted_stop(chain_of, tmp_path):
    record = tmp_path / "record"
    record.write_text("stop\tlimit stop\tolder\nlanded\tx\nstop\tfailure\tnewer\n")

    assert chain_of(98, state_file=str(record)).noted_stop() == NotedStop("failure", "newer")


@pytest.fixture
def unwritable_record(tmp_path):
    """A landed record every append to fails, root included: a directory.
    Its path, a str."""
    record = tmp_path / "record"
    record.mkdir()
    return str(record)


def test_a_question_comment_whose_tried_line_cannot_be_recorded_dies_before_its_post(
        seed, capsys, chain_of, unwritable_record):
    tr_seed(seed, 92, "orch:spec", "orch:running")

    assert died_of(capsys, lambda: standing_ask(
        chain_of(92, state_file=unwritable_record), "spec", "Q", "o"))[2] == (
        "orch: could not write the tried line to the landed record - writes that landed: none;"
        " the claim stays held\n")
    assert (seed.comments_of(92), seed.claim_held(92)) == ([], True)


def test_a_sync_finish_whose_landed_line_cannot_be_recorded_dies_naming_its_relabel(
        seed, capsys, chain_of, unwritable_record):
    tr_seed(seed, 93, "orch:done", "orch:sync", "orch:running")

    assert died_of(capsys, lambda: standing_sync_finish(
        chain_of(93, state_file=unwritable_record)))[2] == (
        "orch: could not write the landed line to the landed record - writes that landed:"
        " removed orch:sync; the claim stays held\n")
    assert (seed.labels_of(93), seed.claim_held(93)) == (["orch:done", "orch:running"], True)


