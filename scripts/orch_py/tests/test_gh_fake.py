"""The gh adapter's fake, `orch.gh_fake`, in its own behaviour: what `FakeGh`
answers, or how it fails, on a tmp_path store a test seeded, each case
calling `FakeGh` directly rather than through a noun."""
from __future__ import annotations

import pytest

from conftest import (BLOCKER_LISTING, FLOW_LISTING, FOREIGN_BLOCKER, FOREIGN_MERGE,
                      MAIN_MERGE, PR_LIMIT_WARNING, UAT_MERGE, assert_listing_unparsed,
                      blocker_line, fake)
from orch.gh import (ApprovalPr, AuthoredIssue, Authorship, CommitCheck, GhFailed, Merged,
                     IssueBlocker, LabelAddition, ListedPr, PrStateRefs)
from orch.gh_fake import FakeGh, SeededCheck


def test_a_lagged_single_record_read_seeded_no_stale_answer_is_unparsed(seed):
    seed.issue(162, "open", "ready-for-agent")
    seed.lag("adapter_issue_title_labels", 1)

    assert_listing_unparsed(lambda: fake(seed).issue_title_labels(162))


def test_the_open_blockers_read_of_an_unstored_issue_fails_as_gh_does(seed):
    seed.issue(162, "open")

    with pytest.raises(GhFailed):
        fake(seed).issue_open_blockers(163)


@pytest.mark.parametrize("cap, limit", [(2, "5"), (None, "2")],
                         ids=["search-cap-cuts", "list-limit-cuts"])
def test_a_labelled_listing_is_cut_at_the_lower_of_the_search_cap_and_the_list_limit(
        seed, monkeypatch, cap, limit):
    if cap is not None:
        monkeypatch.setattr("orch.gh.ISSUE_SEARCH_CAP", cap)
    for n in (162, 163, 164):
        seed.issue(n, "open", "ready-for-agent")

    rows = FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": limit}).issues_labelled_rows(
        "ready-for-agent")
    assert [row.number for row in rows] == [162, 163]


def test_a_labelled_listing_gives_an_issue_a_new_update_time_once_it_changes(seed):
    seed.issue(162, "open", "needs-human")
    seed.issue(163, "open", "needs-human")
    before, other = fake(seed).issues_labelled_rows("needs-human")
    fake(seed).issue_comment(162, "a reply")

    after, other_after = fake(seed).issues_labelled_rows("needs-human")
    assert after.updated_at != before.updated_at
    assert other_after == other
    assert after.url == "https://github.com/o/r/issues/162"


SINCE = "2026-02-01T00:00:00Z"
BEFORE_SINCE = "2026-01-01T00:00:00Z"


def numbers(rows):
    return [row.number for row in rows]


def body_numbers(bodies):
    """The number each body of <bodies> holds, as listed_prs stores it."""
    return [int(line) for line in bodies.splitlines()]


# Each PR listing: its call, answering the numbers it lists, and the state of
# the PRs it lists.
PR_LISTINGS = {
    "open": (lambda gh: numbers(gh.prs_open("topic")), "open"),
    "open into a base": (lambda gh: numbers(gh.prs_open("topic", "main")), "open"),
    "open bodies": (lambda gh: numbers(gh.prs_open_bodies()), "open"),
    "open mergeability": (lambda gh: numbers(gh.prs_open_mergeability()), "open"),
    "merged": (lambda gh: numbers(gh.prs_merged("topic", "main")), "merged"),
    "merged created": (lambda gh: numbers(gh.prs_merged_created("topic", "main")), "merged"),
    "merged bodies": (lambda gh: body_numbers(gh.prs_merged_bodies("main", "")), "merged"),
    "merged closing": (lambda gh: numbers(gh.prs_merged_closing("main", SINCE)), "merged"),
    "merged bodies since": (lambda gh: body_numbers(gh.prs_merged_bodies("main", SINCE)),
                            "merged"),
}
# The name each listing's limit warning gives it.
PLAIN_NAMES = {
    "open": "the open PRs from topic",
    "open into a base": "the open PRs from topic into main",
    "open bodies": "the open PRs",
    "open mergeability": "the open PRs",
    "merged": "the merged PRs from topic into main",
    "merged created": "the merged PRs from topic into main",
    "merged bodies": "the PRs merged into main",
}
SEARCH_NAMES = {
    "merged closing": "the PRs merged into main since 2026-02-01T00:00:00Z",
    "merged bodies since": "the PRs merged into main since 2026-02-01T00:00:00Z",
}


def listed_prs(seed, state, *listed, head="topic", base="main", at=SINCE):
    """PRs <listed> in <state> from <head> into <base>, each merged at <at>
    with its own number as its body."""
    for n in listed:
        seed.pr(n, state, head, base)
        seed.pr_body(n, str(n))
        seed.pr_merged(n, at)


@pytest.mark.parametrize("listing, name", [*PLAIN_NAMES.items(), *SEARCH_NAMES.items()])
def test_a_pr_listing_is_cut_at_the_issue_list_limit_the_oldest_dropped_with_a_warning(
        seed, capsys, listing, name):
    call, state = PR_LISTINGS[listing]
    listed_prs(seed, state, 51)
    gh = FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": "2"})
    assert (call(gh), capsys.readouterr().err) == ([51], "")

    listed_prs(seed, state, 52, 53)
    assert (call(gh), capsys.readouterr().err) == ([53, 52], PR_LIMIT_WARNING % (name, 2))


@pytest.mark.parametrize("listing, name", SEARCH_NAMES.items())
def test_a_pr_search_is_cut_at_a_search_cap_below_the_list_limit(
        seed, monkeypatch, capsys, listing, name):
    call, state = PR_LISTINGS[listing]
    monkeypatch.setattr("orch.gh.ISSUE_SEARCH_CAP", 2)
    listed_prs(seed, state, 51, 52, 53)

    listed = call(FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": "5"}))
    assert (listed, capsys.readouterr().err) == ([53, 52], PR_LIMIT_WARNING % (name, 2))


@pytest.mark.parametrize("listing", PLAIN_NAMES)
def test_a_pr_listing_that_is_no_search_is_not_cut_at_the_search_cap(
        seed, monkeypatch, capsys, listing):
    call, state = PR_LISTINGS[listing]
    monkeypatch.setattr("orch.gh.ISSUE_SEARCH_CAP", 2)
    listed_prs(seed, state, 51, 52, 53)

    listed = call(FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": "5"}))
    assert (listed, capsys.readouterr().err) == ([53, 52, 51], "")


OTHER_HEAD = {"head": "other"}
OTHER_BASE = {"base": "uat"}
OTHER_TIME = {"at": BEFORE_SINCE}


@pytest.mark.parametrize("listing, dropped", [
    ("open", [OTHER_HEAD]),
    ("open into a base", [OTHER_HEAD, OTHER_BASE]),
    ("open bodies", []),
    ("open mergeability", []),
    ("merged", [OTHER_HEAD, OTHER_BASE]),
    ("merged created", [OTHER_HEAD, OTHER_BASE]),
    ("merged bodies", [OTHER_BASE]),
    ("merged closing", [OTHER_BASE, OTHER_TIME]),
    ("merged bodies since", [OTHER_BASE, OTHER_TIME]),
])
def test_a_newer_pr_a_listing_filters_out_takes_no_place_in_its_cut(
        seed, capsys, listing, dropped):
    call, state = PR_LISTINGS[listing]
    listed_prs(seed, state, 51)
    listed_prs(seed, "closed", 60, 61)
    for first, differing in zip((70, 80), dropped):
        listed_prs(seed, state, first, first + 1, **differing)

    listed = call(FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": "2"}))
    assert (listed, capsys.readouterr().err) == ([51], "")


def test_the_open_pr_listing_answers_each_pr_s_stored_draft_and_fork_flags(seed):
    listed_prs(seed, "open", 50, 51, 52)
    seed.pr_draft(51)
    seed.pr_cross(52)

    assert fake(seed).prs_open("topic") == [
        ListedPr(number=52, draft=False, cross_repository=True),
        ListedPr(number=51, draft=True, cross_repository=False),
        ListedPr(number=50, draft=False, cross_repository=False)]


def test_the_state_and_refs_read_answers_the_stored_pr_and_fails_under_its_own_name(seed):
    seed.pr(50, "merged", "topic", "uat")
    seed.pr_draft(50)
    seed.pr_head(50, "abc123")
    seed.fail_after("adapter_pr_state_refs", 1, "gh: down")
    gh = fake(seed)

    assert gh.pr_state_refs(50) == PrStateRefs(state="MERGED", draft=True, head_oid="abc123",
                                               head="topic", base="uat")
    with pytest.raises(GhFailed) as failed:
        gh.pr_state_refs(50)
    assert failed.value.stderr == "gh: down\n"


STALE_PR_COMMENTS = '{"comments": [{"body": "Stale."}]}'


def test_a_lagged_pr_comments_read_answers_the_stale_answer_then_the_stored_comments(seed):
    seed.pr(57, "open", "feature", "main")
    seed.pr_comment(57, "ann", "2026-02-01T00:00:00Z", "Stored.")
    seed.lag("adapter_pr_comments", 1, STALE_PR_COMMENTS)
    gh = fake(seed)

    reads = [[c["body"] for c in gh.pr_comments(57)] for _ in range(2)]
    assert (reads, seed.comment_reads()) == ([["Stale."], ["Stored."]], 0)


def test_a_failed_pr_comments_read_spends_no_lag(seed):
    seed.pr(57, "open", "feature", "main")
    seed.fail_times("adapter_pr_comments", 1, "gh: down")
    seed.lag("adapter_pr_comments", 1, STALE_PR_COMMENTS)
    gh = fake(seed)

    with pytest.raises(GhFailed):
        gh.pr_comments(57)
    assert gh.pr_comments(57) == [{"body": "Stale."}]


def test_a_lagged_blockers_read_refuses_a_stale_blocker_of_another_repository(seed):
    seed.issue(162, "open")
    seed.lag("adapter_blockers", 1, "\n".join((
        blocker_line(11, "OPEN"), blocker_line(12, "OPEN", "other-owner/other-repo"))))

    with pytest.raises(GhFailed) as failed:
        fake(seed).blockers(162)
    assert failed.value.stderr == FOREIGN_BLOCKER % 162


def seed_blocked_issue(seed, *labels):
    """Seeds issue #5, open and carrying <labels>, with the blockers
    BLOCKER_LISTING and FLOW_LISTING hold for it: #4 open, one closed for each
    reason, and #12 of another repository."""
    seed.issue(5, "open", *labels)
    seed.issue(4, "open")
    seed.issue(3, "closed", reason="completed")
    seed.issue(8, "closed", reason="not planned")
    seed.issue(9, "closed", reason="duplicate")
    seed.issue(10, "closed")
    seed.blocked_by(5, 4, 3, 8, 9, 10)
    seed.foreign_blocker(5, "other-owner/other-repo", 12)


def test_issue_blockers_answers_what_the_real_adapter_answers(seed):
    seed_blocked_issue(seed)
    for n, title in ((4, "Open"), (3, "Done"), (8, "Dropped"), (9, "Twice"), (10, "No reason")):
        seed.title(n, title)
    seed.foreign_issue("other-owner/other-repo", 12, "closed", "Elsewhere", reason="completed")
    seed.foreign_closing_pr("other-owner/other-repo", 12, 13, "trunk", FOREIGN_MERGE)
    for n, state, base in ((50, "merged", "uat"), (51, "merged", "main"), (52, "open", "main")):
        seed.pr(n, state, "topic-%d" % n, base)
        seed.pr_closing(n, "3")
    seed.pr_merge_commit(50, UAT_MERGE)
    seed.pr_merge_commit(51, MAIN_MERGE)

    assert fake(seed).issue_blockers(5) == BLOCKER_LISTING


def test_the_flow_issue_and_candidate_reads_answer_the_blockers_the_real_adapter_answers(seed):
    seed_blocked_issue(seed, "orch:spec")
    seed.issue(7, "open", "orch:done", "orch:sync")
    seed.title(5, "Five")
    seed.title(7, "Seven")

    gh = fake(seed)
    assert gh.issues_any_labelled_rows("orch:spec", "orch:sync") == FLOW_LISTING
    assert [gh.issue_flow_row(n) for n in (5, 7)] == FLOW_LISTING
    assert {row.number: row.blockers for row in gh.issues_open_candidate_rows()} == {
        5: FLOW_LISTING[0].blockers, 7: [], 4: []}


def test_a_foreign_blocker_seeded_with_no_issue_of_its_own_is_open(seed):
    seed.issue(5, "open")
    seed.foreign_blocker(5, "other-owner/other-repo", 12)

    assert fake(seed).issue_blockers(5) == [
        IssueBlocker(12, "other-owner/other-repo#12", "open", "", [])]


@pytest.mark.parametrize("read", [FakeGh.issue_blockers, FakeGh.issue_flow_row],
                         ids=["blockers", "flow row"])
def test_a_read_of_an_unstored_issue_s_blockers_fails_as_gh_does(seed, read):
    with pytest.raises(GhFailed):
        read(fake(seed), 163)


def test_a_pr_create_whose_head_already_has_an_open_pr_into_the_base_fails_as_gh_does(seed):
    seed.pr(50, "open", "feature", "main")

    with pytest.raises(GhFailed) as failed:
        fake(seed).pr_create("main", "feature", "T", "Body.\n")
    assert (failed.value.stderr, seed.pr_numbers()) == (
        'a pull request for branch "feature" into branch "main" already exists:\n'
        "https://github.com/o/r/pull/50\n", [50])


@pytest.mark.parametrize("state, base, cross", [
    ("open", "main", "true"), ("open", "uat", "false"), ("closed", "main", "false"),
], ids=["fork", "other-base", "closed"])
def test_a_pr_create_beside_a_fork_other_base_or_closed_pr_from_the_head_opens(
        seed, state, base, cross):
    seed.pr(50, state, "feature", base)
    seed.pr_cross(50, cross)
    seed.next_pr(51)

    assert fake(seed).pr_create("main", "feature", "T", "Body.\n") == 51


def test_a_pr_create_under_a_failing_open_pr_list_still_opens_and_still_refuses_a_duplicate(
        seed):
    seed.pr(50, "open", "feature", "main")
    seed.fail("adapter_prs_open")
    seed.next_pr(51)
    gh = fake(seed)

    opened = gh.pr_create("main", "topic", "T", "Body.\n")
    with pytest.raises(GhFailed) as failed:
        gh.pr_create("main", "feature", "T", "Body.\n")
    assert (opened, failed.value.stderr) == (
        51, 'a pull request for branch "feature" into branch "main" already exists:\n'
        "https://github.com/o/r/pull/50\n")


def test_a_pr_create_refuses_a_duplicate_behind_as_many_fork_prs_as_the_list_limit(seed):
    listed_prs(seed, "open", 50, 51, 52, head="feature")
    seed.pr_cross(51)
    seed.pr_cross(52)

    with pytest.raises(GhFailed) as failed:
        FakeGh(seed.store, {"ORCH_ISSUE_LIST_LIMIT": "2"}).pr_create(
            "main", "feature", "T", "Body.\n")
    assert (failed.value.stderr, seed.pr_numbers()) == (
        'a pull request for branch "feature" into branch "main" already exists:\n'
        "https://github.com/o/r/pull/50\n", [50, 51, 52])


TEXT = b"## Body\r\n\ncaf\xe9 ends here".decode("utf-8", "surrogateescape")


@pytest.mark.parametrize("write, stored", [
    (lambda gh: gh.issue_create("T", TEXT, ["bug"]), lambda seed, n: seed.body_of(n)),
    (lambda gh: gh.issue_body_edit(5, TEXT), lambda seed, _: seed.body_of(5)),
    (lambda gh: gh.issue_comment(5, TEXT), lambda seed, _: seed.comments_of(5)[-1]),
    (lambda gh: gh.issue_comment_url(5, TEXT), lambda seed, _: seed.comments_of(5)[-1]),
    (lambda gh: gh.pr_create("main", "topic", "T", TEXT), lambda seed, n: seed.pr_body_of(n)),
    (lambda gh: gh.pr_comment(4, TEXT), lambda seed, _: seed.pr_comments_of(4)[-1]),
    (lambda gh: gh.pr_body_edit(4, TEXT), lambda seed, _: seed.pr_body_of(4)),
], ids=["issue-create", "issue-body-edit", "issue-comment", "issue-comment-url", "pr-create",
        "pr-comment", "pr-body-edit"])
def test_a_body_is_stored_byte_for_byte(seed, write, stored):
    seed.issue(5, "open")
    seed.pr(4, "open", "feature", "main")

    answer = write(fake(seed))

    assert stored(seed, answer).encode("utf-8", "surrogateescape") == (
        b"## Body\r\n\ncaf\xe9 ends here")


# --- the clock and a PR's label changes -------------------------------------------


def test_the_clock_stamps_each_comment_and_label_change_from_when_it_is_set(seed):
    gh = fake(seed)
    seed.issue(7, "open")
    seed.pr(9, "open", "orch/7-x", "main")
    gh.pr_comment(9, "first")
    gh.pr_label_add(9, "bug")
    seed.clock("2026-02-03T04:05:06Z")
    gh.issue_comment(7, "second")
    gh.pr_comment(9, "third")
    gh.pr_label_add(9, "orch:merge")

    assert [c["createdAt"] for c in gh.pr_comments(9)] == [
        "2026-01-01T00:00:00Z", "2026-02-03T04:05:06Z"]
    assert gh.issue_comments(7)[0]["createdAt"] == "2026-02-03T04:05:06Z"
    assert gh.pr_label_added(9, "bug") == LabelAddition("fake-gh", "2026-01-01T00:00:00Z")
    assert gh.pr_label_added(9, "ORCH:merge") == LabelAddition("fake-gh", "2026-02-03T04:05:06Z")


def test_only_an_add_that_changes_the_pr_s_labels_is_an_addition(seed):
    gh = fake(seed)
    seed.pr(9, "open", "orch/7-x", "main")
    seed.pr_labelled(9, "orch:merge", "ann", "2026-01-05T00:00:00Z")
    seed.clock("2026-01-06T00:00:00Z")

    gh.pr_label_add(9, "Orch:Merge")
    assert gh.pr_label_added(9, "orch:merge") == LabelAddition("ann", "2026-01-05T00:00:00Z")

    gh.pr_label_remove(9, "Orch:Merge")
    assert (seed.pr_labels_of(9), gh.pr_label_added(9, "orch:merge").login) == ([], "ann")

    gh.pr_label_add(9, "orch:merge")
    assert gh.pr_label_added(9, "orch:merge") == LabelAddition("fake-gh", "2026-01-06T00:00:00Z")


def test_a_pr_label_removal_of_a_label_the_pr_lacks_changes_nothing(seed):
    seed.pr(9, "open", "orch/7-x", "main")
    seed.pr_labels(9, "bug")
    before = seed.settled()

    fake(seed).pr_label_remove(9, "orch:merge")

    assert seed.settled() == before


def test_a_commit_s_check_run_again_counts_by_its_latest_start_and_keeps_its_suite_time(seed):
    triggered, rerun = "2026-01-02T00:00:00Z", "2026-01-03T00:00:00Z"
    seed.commit_checks("a" * 40, SeededCheck("pass", "suite", rerun, triggered, "2"),
                       SeededCheck("fail", "suite", triggered, triggered), ("skipping", "lint"),
                       SeededCheck("pass", "deploy", triggered, triggered, ""),
                       SeededCheck("fail", "docs", run="4242", job="7"))

    assert fake(seed).commit_checks("a" * 40) == [
        CommitCheck("pass", "suite", "", triggered, triggered, 2),
        CommitCheck("skipping", "lint", "", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z", 1),
        CommitCheck("pass", "deploy", "", triggered, triggered, None),
        CommitCheck("fail", "docs", "https://github.com/acme/widgets/actions/runs/4242/job/7",
                    "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z", 1)]


def test_the_commits_with_checks_are_those_with_a_check_stored_unless_seeded_to_fail(seed):
    seed.commit_checks("a" * 40, ("fail", "suite"))
    seed.commit_checks("b" * 40)
    asked = ["a" * 40, "b" * 40, "c" * 40]

    assert fake(seed).commits_with_checks(asked) == {"a" * 40}

    seed.fail("adapter_commits_with_checks", "HTTP 502")
    with pytest.raises(GhFailed):
        fake(seed).commits_with_checks(asked)


def test_the_prs_merged_by_commits_are_the_stored_ones_with_that_merge_commit_and_base(seed):
    for n, state, base, sha in [(6, "merged", "main", "a"), (7, "merged", "main", "b"),
                                (8, "merged", "uat", "a"), (9, "open", "main", "a"),
                                (10, "merged", "main", "c")]:
        seed.pr(n, state, "topic", base)
        seed.pr_merge_commit(n, sha * 40)

    assert fake(seed).prs_merged_by(["b" * 40, "a" * 40], "main") == [7, 6]


def test_a_run_started_at_the_epoch_unless_seeded_otherwise(seed):
    seed.run_started(42, "2026-03-01T12:00:00Z")

    assert [fake(seed).run_started_at(run) for run in (42, 43)] == [
        "2026-03-01T12:00:00Z", "1970-01-01T00:00:00Z"]


def test_an_authored_listing_gives_the_open_issues_with_the_label(seed):
    seed.issue(7, "open", "base-broken")
    seed.authorship(7, "eve", "NONE", editor="bob")
    seed.body(7, "text\n")
    seed.issue(8, "closed", "base-broken")
    seed.issue(9, "open", "bug")

    assert fake(seed).issues_labelled_authored("base-broken") == [
        AuthoredIssue(7, "open", Authorship("eve", "NONE", "bob", ""), "text\n")]


def test_a_listing_of_any_state_gives_the_closed_issues_with_the_label_too_newest_first(seed):
    seed.issue(7, "closed", "base-broken", reason="duplicate")
    seed.authorship(7, "eve", "NONE", editor="bob")
    seed.body(7, "text\n")
    seed.issue(8, "open", "bug")
    seed.issue(9, "closed", "base-broken", reason="not planned")
    seed.issue(10, "open", "base-broken")

    assert [(row.number, row.state) for row in
            fake(seed).issues_labelled_any_state("base-broken")] == [
        (10, "open"), (9, "not-planned"), (7, "duplicate")]
    assert fake(seed).issues_labelled_any_state("base-broken")[-1] == AuthoredIssue(
        7, "duplicate", Authorship("eve", "NONE", "bob", ""), "text\n")


def test_a_user_has_write_access_unless_seeded_otherwise(seed):
    seed.permission("eve", "read")
    gh = fake(seed)

    assert (gh.user_permission("ann"), gh.user_permission("eve")) == ("write", "read")


def test_a_merge_is_refused_on_a_pr_that_is_not_open_or_at_another_head(seed):
    seed.pr(9, "open", "orch/7-x", "main")
    seed.pr_head(9, "a" * 40)
    seed.pr_merge_commit(9, "c" * 40)

    assert fake(seed).pr_merge(9, "b" * 40).head_moved is True
    assert seed.pr_state_of(9) == "OPEN"
    assert fake(seed).pr_merge(9, "a" * 40) == Merged("c" * 40)
    assert seed.pr_state_of(9) == "MERGED"
    assert fake(seed).pr_merge(9, "a" * 40).head_moved is False


def test_a_rerun_of_failed_jobs_is_stored_and_a_seeded_client_error_refuses_it(seed):
    assert fake(seed).run_rerun_failed_jobs(4242) is None
    assert seed.reruns() == ["4242"]

    seed.fail("adapter_run_rerun_failed_jobs", "gh: Forbidden (HTTP 403)")
    assert fake(seed).run_rerun_failed_jobs(4343) == "gh: Forbidden (HTTP 403)"
    seed.fail("adapter_run_rerun_failed_jobs", "gh: Bad Gateway (HTTP 502)")
    with pytest.raises(GhFailed):
        fake(seed).run_rerun_failed_jobs(4343)
    assert seed.reruns() == ["4242"]


def test_the_approval_read_answers_the_stored_pr(seed):
    seed.pr(9, "open", "orch/7-x", "main")
    seed.pr_head(9, "a" * 40)
    seed.pr_draft(9)
    seed.pr_labels(9, "bug")

    assert fake(seed).pr_for_approval(9) == ApprovalPr(
        "OPEN", True, "a" * 40, "main", ["bug"])
