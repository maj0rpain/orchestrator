"""The autopilot noun's Sync request verbs - `sync <issue>`, `sync-finish`,
`sync-dropped <file>` and `sync-fail <reason>` - run in-process through
autopilot.run in a FakeGit checkout under tmp_path, against the gh fake on a
tmp_path store: their labels, comments, claims, messages and exit codes.
Ported from the bash autopilot sections that held them - the sync request
cases of autopilot questions, reply and resume, and autopilot sync-finish,
sync-dropped and sync-fail - save the cases of orch.autopilot's departures from
bash, which have no bash original, among them the merge-approval cases of
`sync-finish` and `sync-dropped`. The Standing transitions under them are tested
in test_standing.py; the unknown-op refusal in test_autopilot.py."""
from __future__ import annotations

import pytest

from conftest import AUTOPILOT, CLAUDE, hold_flow, marker_of, orch_autopilot, snapshot
from test_autopilot import checkout
from test_autopilot_questions import OPEN_FENCE, held, run_ap, shown_as_text, text_file

AUTO_SYNC = "orchestrator.autopilot.auto-sync"


# --- sync -----------------------------------------------------------------------


def test_sync_on_an_open_done_issue_adds_only_orch_sync(root, seed, capsys):
    seed.issue(60, "open", "orch:done")

    assert (run_ap(seed, root, CLAUDE, "sync", "60"), capsys.readouterr()) == (0, ("", ""))
    assert seed.labels_of(60) == ["orch:done", "orch:sync"]


@pytest.mark.parametrize("seeding, issue, message", [
    (lambda seed: seed.issue(60, "open", "orch:done", "orch:sync"), "60",
     "orch: issue #60 already carries orch:sync\n"),
    (lambda seed: seed.issue(61, "closed", "orch:done"), "61", "orch: issue #61 is closed\n"),
    (lambda seed: seed.issue(62, "open", "orch:review"), "62",
     "orch: issue #62 is not at orch:done - a sync request needs a done flow\n"),
    (lambda seed: (seed.issue(63, "open", "orch:done"),
                   seed.fail("adapter_issue_relabel", "HTTP 500")), "63",
     "orch: gh could not add orch:sync to issue #63: HTTP 500\n"),
    (lambda seed: (seed.issue(64, "open", "orch:done"),
                   seed.fail("adapter_issue_state_labels", "HTTP 502")), "64",
     "orch: gh could not read issue #64: HTTP 502\n"),
    (lambda seed: None, "x", "orch: not an issue number: x\n"),
], ids=["already requested", "closed", "not done", "a failed write", "a failed read",
        "not a number"])
def test_sync_refuses_with_its_message_leaving_the_labels(
        root, seed, store, capsys, seeding, issue, message):
    seeding(seed)
    before = snapshot(store)

    assert (run_ap(seed, root, CLAUDE, "sync", issue), capsys.readouterr()) == (
        1, ("", message))
    assert snapshot(store) == before


# --- sync-finish, sync-dropped and sync-fail -------------------------------------


@pytest.fixture
def syncing(root, seed):
    """The flow's issue #145 at orch:done with orch:sync, its sync session
    running under its claim; the flow state records it."""
    hold_flow(root, slug="sync", phase="done", issue="145")
    held(seed, 145, "orch:done", "orch:sync", "orch:running")


@pytest.fixture
def dropped(tmp_path):
    return text_file(tmp_path, "dropped.txt", "- dropped thing\n")


def dropped_comment(intents, following):
    """The dropped-intent stop's comment on issue #145 listing <intents>,
    ending <following>."""
    return ("%s\nThe sync was pushed, but its resolvers dropped these intents:\n\n%s\n\n"
            "No reply is needed. Review the dropped intents; if you accept them, remove"
            " needs-human. To reject one, restore it on the branch first, then remove the"
            " label. The issue no longer carries orch:sync. %s\n"
            % (marker_of("failure", "sync"), intents, following))


AUTO_WORDING = ("Once the label is gone, the watcher files a new sync request by itself once the"
                " PR conflicts with its base and the base's CI is not failing (a PR that"
                " repairs the base's breakage does not wait for that CI); or run"
                " `orch.sh autopilot sync 145` to sync now.")
MANUAL_WORDING = "To sync again, run `orch.sh autopilot sync 145`."


@pytest.mark.parametrize("argv", [("sync-finish",), ("sync-dropped", "FILE"),
                                  ("sync-fail", "push rejected")],
                         ids=["finish", "dropped", "fail"])
def test_a_sync_end_with_no_issue_recorded_refuses_making_no_gh_call(
        root, seed, store, capsys, dropped, argv):
    hold_flow(root, slug="x", phase="done", issue=None)
    seed.issue(145, "open", "orch:done", "orch:sync", "orch:running")
    before = snapshot(store)
    argv = [dropped if arg == "FILE" else arg for arg in argv]

    assert (run_ap(seed, root, AUTOPILOT, *argv), capsys.readouterr()) == (
        1, ("", "orch: no issue recorded in state - the spec phase must publish one first\n"))
    assert snapshot(store) == before


def test_sync_finish_takes_orch_sync_off_and_releases_the_claim(
        root, seed, capsys, syncing):
    assert (run_ap(seed, root, AUTOPILOT, "sync-finish"), capsys.readouterr()) == (0, ("", ""))
    assert (seed.labels_of(145), seed.comments_of(145)) == (["orch:done"], [])
    assert seed.claim_held(145) is False


def test_sync_finish_failing_on_the_release_passes_the_transition_s_message_through(
        root, seed, capsys, syncing):
    seed.fail("adapter_claim_delete", "HTTP 500")

    assert (run_ap(seed, root, AUTOPILOT, "sync-finish"), capsys.readouterr()) == (
        1, ("", "orch: could not delete the claim ref on issue #145: HTTP 500 - writes that"
                " landed: removed orch:sync, removed orch:running; the claim stays held\n"))
    assert seed.claim_held(145) is True


@pytest.mark.parametrize("local, wording", [
    (None, AUTO_WORDING),
    ({AUTO_SYNC: "false"}, MANUAL_WORDING),
], ids=["unset", "false"])
def test_sync_dropped_posts_the_intents_with_the_auto_sync_wording_and_releases(
        root, seed, capsys, syncing, dropped, local, wording):
    git = checkout(root, local=local)

    assert (orch_autopilot(seed, git, AUTOPILOT, "sync-dropped", dropped),
            capsys.readouterr()) == (
        0, ("", ""))
    assert seed.comments_of(145) == [dropped_comment("- dropped thing\n", wording)]
    assert seed.labels_of(145) == ["orch:done", "needs-human"]
    assert seed.claim_held(145) is False


def test_sync_dropped_shows_its_next_steps_as_text_after_intents_leaving_a_fence_open(
        root, seed, tmp_path, syncing):
    assert run_ap(seed, root, AUTOPILOT, "sync-dropped",
                  text_file(tmp_path, "open.txt", OPEN_FENCE)) == 0
    [comment] = seed.comments_of(145)
    assert shown_as_text(comment) == [
        line for line in dropped_comment("Before it:", AUTO_WORDING).split("\n") if line]


def test_sync_dropped_with_a_bad_auto_sync_warns_and_still_lands_the_manual_stop(
        root, seed, capsys, syncing, dropped):
    git = checkout(root, local={AUTO_SYNC: "maybe"})

    assert (orch_autopilot(seed, git, AUTOPILOT, "sync-dropped", dropped),
            capsys.readouterr()) == (
        0, ("", "orch: orchestrator.autopilot.auto-sync is maybe - it must be true or false"
                " (git config orchestrator.autopilot.auto-sync true|false)\n"))
    assert seed.comments_of(145) == [dropped_comment("- dropped thing\n", MANUAL_WORDING)]
    assert (seed.labels_of(145), seed.claim_held(145)) == (["orch:done", "needs-human"], False)


def test_sync_dropped_failing_partway_dies_naming_the_writes_that_landed(
        root, seed, capsys, syncing, dropped):
    seed.fail("adapter_issue_comment", "HTTP 500")

    assert (run_ap(seed, root, AUTOPILOT, "sync-dropped", dropped), capsys.readouterr()) == (
        1, ("", "orch: could not post the failure comment on issue #145: HTTP 500 - writes that"
                " landed: added needs-human, removed orch:sync; the claim stays held\n"))
    assert seed.claim_held(145) is True


def test_sync_dropped_with_a_missing_file_is_refused_before_any_read(
        root, seed, store, capsys, syncing):
    before = snapshot(store)

    assert (run_ap(seed, root, AUTOPILOT, "sync-dropped", "/nonexistent/dropped.txt"),
            capsys.readouterr()) == (
        1, ("", "orch: dropped-intents file not found: /nonexistent/dropped.txt\n"))
    assert snapshot(store) == before


def test_sync_fail_stops_the_sync_keeping_orch_sync_and_resume_lifts_it(
        root, seed, capsys, syncing):
    assert (run_ap(seed, root, AUTOPILOT, "sync-fail", "push rejected"),
            capsys.readouterr()) == (0, ("", ""))
    assert sorted(seed.labels_of(145)) == ["needs-human", "orch:done", "orch:sync"]
    assert seed.claim_held(145) is False
    [comment] = seed.comments_of(145)
    assert comment.startswith(marker_of("failure", "sync") + "\nAutopilot failed in the sync:"
                                                            " push rejected\n")

    assert run_ap(seed, root, CLAUDE, "resume", "145") == 0
    assert sorted(seed.labels_of(145)) == ["orch:done", "orch:sync"]


# Each reason and the lines before the next steps shown as text; the rest of
# the reason is code.
@pytest.mark.parametrize("reason, opening", [
    ("push rejected:\n```\nmake", ["Autopilot failed in the sync: push rejected:"]),
    ("```sh\nmake", ["Autopilot failed in the sync:"]),
    ("```sh\nmake\n```\nrejected", ["Autopilot failed in the sync:", "rejected"]),
], ids=["text, then an open fence", "begins with an open fence", "begins with a closed fence"])
def test_sync_fail_shows_its_next_steps_as_text_and_a_fence_in_the_reason_as_code(
        root, seed, syncing, reason, opening):
    assert run_ap(seed, root, AUTOPILOT, "sync-fail", reason) == 0
    [comment] = seed.comments_of(145)
    assert shown_as_text(comment) == [marker_of("failure", "sync"), *opening, (
        "The issue is labelled needs-human; nothing is retried automatically except a usage-limit"
        " stop labelled `orch:limited`. Remove the label to have the watcher start the sync"
        " again.")]


def test_sync_fail_with_an_empty_reason_is_refused_before_any_read(
        root, seed, store, capsys, syncing):
    before = snapshot(store)

    assert (run_ap(seed, root, AUTOPILOT, "sync-fail", ""), capsys.readouterr()) == (
        1, ("", "orch: a sync failure needs a reason\n"))
    assert snapshot(store) == before


# --- sync-finish and sync-dropped on an approved PR --------------------------------
# What they make of its approval record is tested on real repositories, in
# test_autopilot_merge_sync.py.


def approved(seed, *prs):
    """Each of <prs>, a PR of issue #145, open and approved by a label added
    by hand that no tick has recorded yet."""
    for pr in prs:
        seed.pr(pr, "open", "orch/145-sync", "main")
        seed.pr_labelled(pr, "orch:merge", "ann", "2026-03-01T12:00:00Z")


STORED_TIPS = {"branch.orch/145-sync.orchestrator-replaced-tip": "a" * 40,
               "branch.orch/145-sync.orchestrator-pushed-tip": "b" * 40}


def test_sync_dropped_takes_a_label_not_recorded_yet_for_an_approval(
        root, seed, capsys, syncing, dropped):
    approved(seed, 200)

    assert (orch_autopilot(seed, checkout(root, local=STORED_TIPS), AUTOPILOT, "sync-dropped",
                           dropped), capsys.readouterr()) == (0, ("", ""))
    assert "The PR is approved for merging" in seed.comments_of(145)[0]
    assert seed.pr_comments_of(200) == []


def test_sync_dropped_takes_a_label_added_without_write_access_for_none(
        root, seed, syncing, dropped):
    approved(seed, 200)
    seed.permission("ann", "read")

    assert orch_autopilot(seed, checkout(root, local=STORED_TIPS), AUTOPILOT, "sync-dropped",
                          dropped) == 0
    assert seed.comments_of(145) == [dropped_comment("- dropped thing\n", AUTO_WORDING)]


@pytest.mark.parametrize("prs, git_answers, reason", [
    ([200], {"config_read_fails": ("local",)},
     "could not read the tips its sync pushed: cannot read local git config"),
    ([200, 201], {}, "it has 2 open PRs labelled orch:merge"),
], ids=["a config git cannot read", "two approved PRs"])
def test_sync_finish_that_cannot_tell_what_to_record_warns_and_still_releases(
        root, seed, capsys, syncing, prs, git_answers, reason):
    approved(seed, *prs)

    assert (orch_autopilot(seed, checkout(root, **git_answers), AUTOPILOT, "sync-finish"),
            capsys.readouterr()) == (0, ("", (
                "orch: the PR of issue #145: %s - an approval it has will be withdrawn\n"
                % reason)))
    assert (seed.labels_of(145), seed.claim_held(145)) == (["orch:done"], False)


def test_sync_finish_with_no_tips_stored_says_nothing_and_releases(root, seed, capsys, syncing):
    approved(seed, 200)

    assert (run_ap(seed, root, AUTOPILOT, "sync-finish"), capsys.readouterr()) == (0, ("", ""))
    assert (seed.pr_comments_of(200), seed.claim_held(145)) == ([], False)
