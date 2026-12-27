"""Contract tests of the real gh adapter (ADR-0033): each gh operation run
against a fixture gh on PATH that answers by exact argv, proving the argv it
hands gh, how it reads the answer, the repo pin and its remedy, the rate-limit
handling, the `gh could not <action>` death and a gh that cannot be started,
run on a PATH holding no gh or a non-executable one. For some operations -
the issue comments, the single-record label reads, the sub-issues and most
JSON-lines listings - only the malformed answers that prove the operation
refuses them run there, and the rest are asserted straight on the adapter's
public parsers, except that the titled and candidate listings also keep there
the malformed parents that must fail the listing with no foreign-parent
warning; the others keep all their malformed answers on the fixture gh.
The git-backed claim operations - the claim list, the claim create, the create
of several claims in one push and the claim delete - run instead against a real
bare origin under tmp_path."""
from __future__ import annotations

import json
import os
import re

import pytest

from orch.gh import (ApprovalPr, AuthoredIssue, AuthoredPr, Authorship, CandidateRow, Check,
                     ClaimRow, ClosingPr, Commit, CommitCheck, Comparison, FlowRow, Gh,
                     GhFailed, IssueBlocker, IssueRow, LabelAddition, LabelledBody, LabelledPr,
                     ListedBlocker, ListedPr, Mergeability, Merged, MergeRefusal,
                     MergedPr, MergedPrCreated, MergedPrHead, OpenPr, OpenPrBody, Pool, PrLook,
                     PrStateRefs, StateRow, SubIssue, Unparsed,
                     LABELLED_BODY_LISTING, LISTED_PR_LISTING, MERGED_PR_CREATED_LISTING,
                     MERGED_PR_HEAD_LISTING, MERGED_PR_LISTING, OPEN_PR_BODY_LISTING,
                     OPEN_PR_LISTING, STATE_ROW_LISTING, candidate_row, flow_row, gh_die,
                     gh_or_die, gh_or_reason, issue_blocker, issue_row, json_record, json_rows,
                     parse_comments, parse_sub_issues, pools_parse, refusal_reason)
from orch.git import Git
from orch.git_fake import FakeGit
from orch.repo import REPO_REMEDY, RepoPin

from conftest import (BLOCKER_LISTING, FLOW_LISTING, FOREIGN_MERGE, FOREIGN_PARENT_NONE,
                      GITHUB_LIMIT_LINE, LISTING_UNPARSED, MAIN_MERGE, PR_LIMIT_WARNING,
                      UAT_MERGE, assert_listing_unparsed, copied_origin, died_of, git_identity,
                      origin_clone, run_git)

FORK = "https://github.com/fork/widgets.git"
BODY = ["issue", "view", "5", "--json", "body", "--jq", ".body"]
RATE_LIMIT = [
    "api",
    "rate_limit",
    "--jq",
    ".resources | {core, graphql} | to_entries[] | "
    "[.key, .value.remaining, .value.limit, .value.reset] | @tsv",
]
NOW = 1_900_000_000


def identity_ssh(host):
    return host


def real_gh(fixture_gh, origin=FORK, ssh_lookup=identity_ssh, sleeps=None, path=None, **env):
    """The real adapter on the fixture gh, its repo resolved from a fake
    origin (none when <origin> is None) and the environment named. A <path>
    given is the adapter's whole PATH in place of the fixture gh's, so no gh
    but one in that directory can answer."""
    env = dict(env, PATH=fixture_gh.path() if path is None else str(path))
    remotes = {} if origin is None else {"origin": origin}
    pin = RepoPin(env, FakeGit(remotes), ssh_lookup=ssh_lookup)
    slept = sleeps if sleeps is not None else []
    return Gh(pin, env, sleep=slept.append, now=lambda: NOW)


# --- the repo pin ------------------------------------------------------------


def test_every_call_is_pinned_to_the_origin_repo_and_github_com(fixture_gh):
    fixture_gh.reply(BODY, "Body.\n")
    gh = real_gh(fixture_gh, GH_HOST="other.example.com")

    assert gh.issue_body(5) == "Body."
    assert fixture_gh.calls() == [("fork/widgets", "github.com", BODY)]


def test_a_user_set_owner_repo_keeps_the_users_gh_host(fixture_gh):
    fixture_gh.reply(BODY, "Body.\n")

    real_gh(fixture_gh, origin=None, GH_REPO="fork/widgets", GH_HOST="ghe.example.com").issue_body(5)
    real_gh(fixture_gh, origin=None, GH_REPO="fork/widgets").issue_body(5)

    assert fixture_gh.calls() == [
        ("fork/widgets", "ghe.example.com", BODY),
        ("fork/widgets", None, BODY),
    ]


def test_a_host_qualified_origin_pins_its_repo_and_its_host(fixture_gh):
    fixture_gh.reply(BODY, "Body.\n")

    real_gh(fixture_gh, origin="git@ghe.example.com:fork/widgets.git").issue_body(5)

    assert fixture_gh.calls() == [
        ("ghe.example.com/fork/widgets", "ghe.example.com", BODY)
    ]


def test_an_ssh_alias_origin_is_resolved_through_ssh_once(fixture_gh):
    fixture_gh.reply(BODY, "Body.\n")
    asked = []

    def alias(host):
        asked.append(host)
        return "ghe.example.com"

    gh = real_gh(fixture_gh, origin="git@github-work:fork/widgets.git", ssh_lookup=alias)
    gh.issue_body(5)
    gh.issue_body(5)

    assert asked == ["github-work"]
    assert {call[:2] for call in fixture_gh.calls()} == {
        ("ghe.example.com/fork/widgets", "ghe.example.com")
    }


def test_with_no_repo_a_call_dies_with_the_remedy_and_reaches_no_gh(fixture_gh, capsys):
    gh = real_gh(fixture_gh, origin=None)

    code, _, err = died_of(capsys, lambda: gh.issue_body(5))

    assert (code, err) == (1, "orch: " + REPO_REMEDY + "\n")
    assert REPO_REMEDY.endswith("set GH_REPO=<owner>/<repo>")
    assert fixture_gh.calls() == []


def test_pin_answers_whether_a_repo_resolves_without_calling_gh(fixture_gh):
    assert real_gh(fixture_gh).pin() is True
    assert real_gh(fixture_gh, origin=None).pin() is False
    assert real_gh(fixture_gh, origin="/a/local/bare.git").pin() is False
    assert fixture_gh.calls() == []


# --- issue reads -------------------------------------------------------------


def test_issue_body_keeps_carriage_returns_and_drops_only_gh_s_newline(fixture_gh):
    fixture_gh.reply(BODY, "one\r\ntwo\n\n\n")

    assert real_gh(fixture_gh).issue_body(5) == "one\r\ntwo\n\n"


ISSUE_JSON = ["issue", "view", "5", "--json", "number,title,body,labels",
              "--jq", "{number, title, body, labels: [.labels[].name]}"]


def test_issue_json_is_the_trimmed_issue_object(fixture_gh):
    fixture_gh.reply(ISSUE_JSON, '{"number":5,"title":"T","body":"B","labels":["bug"]}\n')

    assert real_gh(fixture_gh).issue_json(5) == {
        "number": 5, "title": "T", "body": "B", "labels": ["bug"]
    }


@pytest.mark.parametrize("answer", ["not json\n", "[1, 2]\n"])
def test_issue_json_that_is_not_an_issue_object_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(ISSUE_JSON, answer)

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).issue_json(5)


COMMENTS = ["issue", "view", "5", "--json", "comments"]


def test_issue_comments_are_gh_s_raw_comment_objects(fixture_gh):
    comment = {"author": {"login": "ann"}, "authorAssociation": "OWNER",
               "createdAt": "2026-01-01T00:00:00Z", "body": "Hi", "url": "u"}
    fixture_gh.reply(COMMENTS, '{"comments": [%s]}\n' % json.dumps(comment))

    assert real_gh(fixture_gh).issue_comments(5) == [comment]


def test_issue_comments_that_are_no_comment_list_are_unparsed(fixture_gh):
    fixture_gh.reply(COMMENTS, '{"comments": 3}\n')

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).issue_comments(5)


def test_parse_comments_refuses_an_answer_that_is_not_json():
    with pytest.raises(Unparsed):
        parse_comments("nope\n")


def state_labels_argv(number):
    return ["issue", "view", str(number), "--json", "state,labels",
            "--jq", "[.state, [.labels[].name]] | tojson"]


def test_issue_state_labels_reads_the_state_then_the_labels(fixture_gh):
    fixture_gh.reply(state_labels_argv(5), '["OPEN",["bug","ready-for-agent"]]\n')
    fixture_gh.reply(state_labels_argv(6), '["CLOSED",[]]\n')
    gh = real_gh(fixture_gh)

    assert gh.issue_state_labels(5) == ("OPEN", ["bug", "ready-for-agent"])
    assert gh.issue_state_labels(6) == ("CLOSED", [])


def state_labels_body_argv(number):
    return ["issue", "view", str(number), "--json", "state,labels,body",
            "--jq", '[.state, [.labels[].name], (.body // "")] | tojson']


def test_issue_state_labels_body_reads_the_state_labels_and_body(fixture_gh):
    fixture_gh.reply(state_labels_body_argv(5),
                     '["OPEN",["bug","wip"],"line one\\r\\nline two"]\n')

    assert real_gh(fixture_gh).issue_state_labels_body(5) == (
        "OPEN", ["bug", "wip"], "line one\r\nline two")


def test_issue_state_labels_body_drops_the_body_s_trailing_newlines(fixture_gh):
    fixture_gh.reply(state_labels_body_argv(5), '["OPEN",[],"text\\n\\n"]\n')

    assert real_gh(fixture_gh).issue_state_labels_body(5) == ("OPEN", [], "text")


@pytest.mark.parametrize("answer", [
    '["OPEN",[],""]\n["OPEN",[],""]\n',
    '["OPEN",[],7]\n',
    "[" * 100_000 + "\n",
], ids=["two lines", "body not a string", "nested too deep"])
def test_an_issue_state_labels_body_read_that_does_not_parse_fails(fixture_gh, answer):
    fixture_gh.reply(state_labels_body_argv(5), answer)

    assert_listing_unparsed(lambda: real_gh(fixture_gh).issue_state_labels_body(5))


STATE_LABELS_TITLE = ["issue", "view", "5", "--json", "state,labels,title",
                      "--jq", "[.state, [.labels[].name], .title] | tojson"]


def test_issue_state_labels_title_reads_the_state_the_labels_and_the_title(fixture_gh):
    fixture_gh.reply(STATE_LABELS_TITLE, '["OPEN",["bug","wip"],"A title"]\n')

    assert real_gh(fixture_gh).issue_state_labels_title(5) == ("OPEN", ["bug", "wip"], "A title")


@pytest.mark.parametrize("answer", [
    '["OPEN",[],""]\n["OPEN",[],""]\n',
    '["OPEN",[],null]\n',
], ids=["two lines", "title not a string"])
def test_an_issue_state_labels_title_read_that_does_not_parse_fails(fixture_gh, answer):
    fixture_gh.reply(STATE_LABELS_TITLE, answer)

    assert_listing_unparsed(lambda: real_gh(fixture_gh).issue_state_labels_title(5))


TITLE_LABELS = ["issue", "view", "5", "--json", "title,labels",
                "--jq", "[.title, [.labels[].name]] | tojson"]


def test_issue_title_labels_reads_the_title_then_the_labels(fixture_gh):
    fixture_gh.reply(TITLE_LABELS, '["A title",["ready-for-agent"]]\n')

    assert real_gh(fixture_gh).issue_title_labels(5) == ("A title", ["ready-for-agent"])


# Each two-field single-record read's refusals: two non-empty lines, and a
# wrongly typed field, labels that are not a list. json_record's own cases
# refuse an empty answer.
@pytest.mark.parametrize("answer", [
    '["OPEN",[]]\n["OPEN",[]]\n',
    '["OPEN","bug"]\n',
], ids=["two lines", "labels not a list"])
@pytest.mark.parametrize("argv, read", [
    (state_labels_argv(5), lambda gh: gh.issue_state_labels(5)),
    (TITLE_LABELS, lambda gh: gh.issue_title_labels(5)),
], ids=["state labels", "title labels"])
def test_a_single_record_read_that_does_not_parse_fails(fixture_gh, answer, argv, read):
    fixture_gh.reply(argv, answer)

    assert_listing_unparsed(lambda: read(real_gh(fixture_gh)))


TITLED_ROWS_QUERY = (
    "query($owner: String!, $name: String!, $label: String!, $endCursor: String)"
    " { repository(owner: $owner, name: $name) { nameWithOwner"
    " issues(states: OPEN, labels: [$label],"
    " orderBy: {field: CREATED_AT, direction: ASC}, first: 100, after: $endCursor)"
    " { pageInfo { hasNextPage endCursor } nodes { number state title"
    " labels(first: 100) { nodes { name } }"
    " blockedBy(first: 100, orderBy: {field: DEPENDENCY_ADDED_AT, direction: ASC})"
    " { nodes { number repository { nameWithOwner } state stateReason } }"
    " parent { number repository { nameWithOwner } } } } } }"
)
TITLED_ROWS_JQ = ('.data.repository | .nameWithOwner as $repository | .issues.nodes[]'
                  ' | [.number, .state, .title, [.labels.nodes[].name],'
                  ' $repository, [.blockedBy.nodes[]'
                  ' | [.number, .repository.nameWithOwner, .state, .stateReason]],'
                  ' $repository, .parent.number, .parent.repository.nameWithOwner] | tojson')


def titled_rows_argv(label="ready-for-agent"):
    return ["api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
            "-f", "label=" + label, "-f", "query=" + TITLED_ROWS_QUERY, "--jq", TITLED_ROWS_JQ]


def test_issues_titled_rows_reads_both_pages_in_order_with_each_parent_and_blockers(
        fixture_gh, capsys):
    page_one = ('[7,"OPEN","First\\t tab",["ready-for-agent","bug"],"fork/widgets",'
                '[[4,"fork/widgets","OPEN",null],[3,"fork/widgets","CLOSED","NOT_PLANNED"],'
                '[12,"other-owner/other-repo","OPEN",null]],"fork/widgets",12,"fork/widgets"]\n')
    page_two = '[9,"CLOSED","Second",[],"fork/widgets",[],"fork/widgets",null,null]\n'
    fixture_gh.reply(titled_rows_argv(), page_one + "\n" + page_two)

    assert real_gh(fixture_gh).issues_titled_rows("ready-for-agent") == [
        IssueRow(7, "OPEN", "First\t tab", ["ready-for-agent", "bug"], 12, [
            ListedBlocker(4, None, "open"), ListedBlocker(3, None, "not-planned"),
            ListedBlocker(12, "other-owner/other-repo#12", "open")]),
        IssueRow(9, "CLOSED", "Second", [], None, []),
    ]
    assert (capsys.readouterr().err, fixture_gh.argvs()) == ("", [titled_rows_argv()])


def test_a_titled_listing_whose_labels_are_not_a_list_fails(fixture_gh):
    fixture_gh.reply(titled_rows_argv(),
                     '[7,"OPEN","T","bug","fork/widgets",[],"fork/widgets",null,null]\n')

    assert_listing_unparsed(lambda: real_gh(fixture_gh).issues_titled_rows("ready-for-agent"))


@pytest.mark.parametrize("answer", [
    '[7,"OPEN","T",[]]\n',
    '[7.5,"OPEN","T",[],"fork/widgets",[],"fork/widgets",null,null]\n',
    '[true,"OPEN","T",[],"fork/widgets",[],"fork/widgets",null,null]\n',
    '[-1,"OPEN","T",[],"fork/widgets",[],"fork/widgets",null,null]\n',
    '[7,"OPEN",8,[],"fork/widgets",[],"fork/widgets",null,null]\n',
    '[7,"OPEN","T",[],"fork/widgets",null,"fork/widgets",null,null]\n',
    '[7,"OPEN","T",[],"fork/widgets",[[4,"","OPEN",null]],"fork/widgets",null,null]\n',
    '[7,"OPEN","T",[],"fork/widgets",[],"fork/widgets","12","fork/widgets"]\n',
], ids=["short", "number not an integer", "number a boolean", "number negative",
        "title not a string", "no blockers", "no blocker repository",
        "parent neither integer nor null"])
def test_an_answer_that_is_no_titled_listing_is_unparsed(answer):
    assert_listing_unparsed(lambda: json_rows(answer, issue_row))


def titled_lines(*numbers):
    """The --jq answer for open issues <numbers>, each untitled, unlabelled,
    blocked by none and parented by none."""
    return "".join('[%d,"OPEN","",[],"fork/widgets",[],"fork/widgets",null,null]\n' % n
                   for n in numbers)


TITLED_LIMIT_WARNING = ("orch: the open issues labelled ready reached the issue-list limit"
                        " of %d - the newest past it are missing from this list\n")


@pytest.mark.parametrize("limit, listed, kept, err", [
    ("2", (1, 2, 3), [1, 2], TITLED_LIMIT_WARNING % 2),
    ("2", (1, 2), [1, 2], TITLED_LIMIT_WARNING % 2),
    ("2", (1,), [1], ""),
], ids=["past it", "at it", "one under it"])
def test_a_titled_listing_is_cut_at_the_issue_list_limit_the_newest_dropped(
        fixture_gh, capsys, limit, listed, kept, err):
    fixture_gh.reply(titled_rows_argv("ready"), titled_lines(*listed))

    rows = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT=limit).issues_titled_rows("ready")

    assert ([row.number for row in rows], capsys.readouterr().err) == (kept, err)


def test_a_titled_listing_is_cut_at_github_s_search_cap(fixture_gh, capsys):
    fixture_gh.reply(titled_rows_argv("ready"), titled_lines(*range(1, 1002)))

    rows = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="5000").issues_titled_rows("ready")

    assert (len(rows), rows[-1].number, capsys.readouterr().err) == (
        1000, 1000, TITLED_LIMIT_WARNING % 1000)


STATE_ROWS_JQ = (".[] | [.number, .state, .title, [.labels[].name], .url, .updatedAt]"
                 " | tojson")

CANDIDATE_ROWS = [
    "api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
    "-f", "query=query($owner: String!, $name: String!, $endCursor: String) { repository("
    "owner: $owner, name: $name) { nameWithOwner issues(states: OPEN,"
    " orderBy: {field: CREATED_AT, direction: ASC}, first: 100, after: $endCursor) { pageInfo { hasNextPage endCursor }"
    " nodes { number state labels(first: 100) { nodes { name } } author { login }"
    " authorAssociation editor { login } timelineItems(last: 1, itemTypes:"
    " [RENAMED_TITLE_EVENT]) { nodes { ... on RenamedTitleEvent { actor { login } } } }"
    " blockedBy(first: 100, orderBy: {field: DEPENDENCY_ADDED_AT, direction: ASC})"
    " { nodes { number repository { nameWithOwner } state stateReason } }"
    " parent { number repository { nameWithOwner } } } } } }",
    "--jq", '.data.repository | .nameWithOwner as $repository | .issues.nodes[]'
    ' | [.number, .state, [.labels.nodes[].name],'
    ' (.author.login // ""), (.authorAssociation // ""), (.editor.login // ""),'
    ' (.timelineItems.nodes[0].actor.login // ""),'
    ' $repository, [.blockedBy.nodes[]'
    ' | [.number, .repository.nameWithOwner, .state, .stateReason]],'
    ' $repository, .parent.number, .parent.repository.nameWithOwner] | tojson',
]


# The --jq answer's blocker rows that read as FLOW_LISTING[0].blockers.
FLOW_BLOCKERS_ANSWER = (
    '[[4,"fork/widgets","OPEN",null],[3,"fork/widgets","CLOSED","COMPLETED"],'
    '[8,"fork/widgets","CLOSED","NOT_PLANNED"],[9,"fork/widgets","CLOSED","DUPLICATE"],'
    '[10,"fork/widgets","CLOSED",null],[12,"other-owner/other-repo","OPEN",null]]')


def candidate_lines(*numbers):
    """The --jq answer for open issues <numbers>, each an owner's, unlabelled,
    never edited, renamed, blocked or parented."""
    return "".join('[%d,"OPEN",[],"ann","OWNER","","","fork/widgets",[],"fork/widgets",null,null]\n'
                   % n for n in numbers)


def authored_issues(states, direction):
    """The gh call listing the base-broken issues in <states>, by creation in
    <direction>, each with who wrote it."""
    return [
        "api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
        "-f", "label=base-broken",
        "-f", "query=query($owner: String!, $name: String!, $label: String!, $endCursor: String)"
        " { repository(owner: $owner, name: $name) { issues(states: " + states + ","
        " labels: [$label], orderBy: {field: CREATED_AT, direction: " + direction + "},"
        " first: 100, after: $endCursor)"
        " { pageInfo { hasNextPage endCursor } nodes { number state stateReason"
        " author { login } authorAssociation editor { login } timelineItems(last: 1,"
        " itemTypes: [RENAMED_TITLE_EVENT]) { nodes { ... on RenamedTitleEvent {"
        " actor { login } } } } body } } } }",
        "--jq", ".data.repository.issues.nodes[] | [.number, .state, .stateReason,"
                ' (.author.login // ""), (.authorAssociation // ""), (.editor.login // ""),'
                ' (.timelineItems.nodes[0].actor.login // ""), .body] | tojson']


AUTHORED_ISSUES = authored_issues("OPEN", "ASC")
ANY_STATE_ISSUES = authored_issues("[OPEN, CLOSED]", "DESC")


def test_the_open_base_broken_issues_are_listed_each_with_who_wrote_it_and_its_body(
        fixture_gh, capsys):
    fixture_gh.reply(AUTHORED_ISSUES, '[7,"OPEN",null,"ann","OWNER","","","one\\r\\ntwo"]\n'
                                      '[9,"OPEN",null,"eve","NONE","bob","cid",""]\n')

    assert real_gh(fixture_gh).issues_labelled_authored("base-broken") == [
        AuthoredIssue(7, "open", Authorship("ann", "OWNER", "", ""), "one\r\ntwo"),
        AuthoredIssue(9, "open", Authorship("eve", "NONE", "bob", "cid"), "")]
    assert (capsys.readouterr().err, fixture_gh.argvs()) == ("", [AUTHORED_ISSUES])


def test_a_base_broken_listing_is_cut_at_the_issue_list_limit_with_a_warning(fixture_gh, capsys):
    fixture_gh.reply(AUTHORED_ISSUES,
                     "".join('[%d,"OPEN",null,"ann","OWNER","","",""]\n' % n for n in (4, 5, 6)))

    rows = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="2").issues_labelled_authored("base-broken")
    assert [row.number for row in rows] == [4, 5]
    assert "base-broken" in capsys.readouterr().err


def test_a_base_broken_listing_that_fails_or_does_not_parse_is_never_an_empty_one(fixture_gh):
    fixture_gh.reply(AUTHORED_ISSUES, stderr="gh: Bad Gateway (HTTP 502)\n", exit=1)
    with pytest.raises(GhFailed):
        real_gh(fixture_gh).issues_labelled_authored("base-broken")

    fixture_gh.reply(AUTHORED_ISSUES, '[7,"OPEN",null,"ann","OWNER"]\n')
    with pytest.raises(Unparsed):
        real_gh(fixture_gh).issues_labelled_authored("base-broken")


def test_the_base_broken_issues_are_listed_newest_first_the_closed_ones_with_their_reason(
        fixture_gh, capsys):
    fixture_gh.reply(ANY_STATE_ISSUES,
                     '[9,"OPEN","REOPENED","ann","OWNER","","","one\\r\\ntwo"]\n'
                     '[8,"CLOSED","DUPLICATE","eve","NONE","bob","cid",""]\n'
                     '[7,"CLOSED","NOT_PLANNED","ann","OWNER","","",""]\n'
                     '[6,"CLOSED","COMPLETED","ann","OWNER","","",""]\n')

    ann = Authorship("ann", "OWNER", "", "")
    assert real_gh(fixture_gh).issues_labelled_any_state("base-broken") == [
        AuthoredIssue(9, "open", ann, "one\r\ntwo"),
        AuthoredIssue(8, "duplicate", Authorship("eve", "NONE", "bob", "cid"), ""),
        AuthoredIssue(7, "not-planned", ann, ""),
        AuthoredIssue(6, "completed", ann, "")]
    assert (capsys.readouterr().err, fixture_gh.argvs()) == ("", [ANY_STATE_ISSUES])


def test_a_listing_with_closed_issues_that_fails_or_does_not_parse_is_never_an_empty_one(
        fixture_gh):
    fixture_gh.reply(ANY_STATE_ISSUES, stderr="gh: Bad Gateway (HTTP 502)\n", exit=1)
    with pytest.raises(GhFailed):
        real_gh(fixture_gh).issues_labelled_any_state("base-broken")

    fixture_gh.reply(ANY_STATE_ISSUES, '[7,"CLOSED","LOST","ann","OWNER","","",""]\n')
    with pytest.raises(Unparsed):
        real_gh(fixture_gh).issues_labelled_any_state("base-broken")


def test_issues_open_candidate_rows_reads_both_pages_in_order_each_with_its_blockers(
        fixture_gh, capsys):
    page_one = ('[7,"OPEN",["ready-for-agent","bug"],"ann","NONE","bob","",'
                '"fork/widgets",' + FLOW_BLOCKERS_ANSWER + ',"fork/widgets",12,"fork/widgets"]\n')
    page_two = '[9,"OPEN",[],"","OWNER","","cid","fork/widgets",[],"fork/widgets",null,null]\n'
    fixture_gh.reply(CANDIDATE_ROWS, page_one + "\n" + page_two)

    rows = real_gh(fixture_gh).issues_open_candidate_rows()

    assert rows == [
        CandidateRow(7, "OPEN", ["ready-for-agent", "bug"], Authorship(
            author="ann", association="NONE", editor="bob", renamer=""), 12,
            FLOW_LISTING[0].blockers),
        CandidateRow(9, "OPEN", [], Authorship(
            author="", association="OWNER", editor="", renamer="cid"), None, []),
    ]
    assert all(type(row.authorship) is Authorship for row in rows)
    assert capsys.readouterr().err == ""


def test_a_candidate_listing_whose_labels_are_not_a_list_fails(fixture_gh):
    fixture_gh.reply(CANDIDATE_ROWS,
                     '[7,"OPEN","bug","ann","OWNER","","","fork/widgets",[],"fork/widgets",'
                     'null,null]\n')

    assert_listing_unparsed(lambda: real_gh(fixture_gh).issues_open_candidate_rows())


@pytest.mark.parametrize("answer", [
    '[7,"OPEN",[],"ann","OWNER","",""]\n',
    '[true,"OPEN",[],"ann","OWNER","","","fork/widgets",[],"fork/widgets",null,null]\n',
    '[-1,"OPEN",[],"ann","OWNER","","","fork/widgets",[],"fork/widgets",null,null]\n',
    '[7,"OPEN",[],"ann","OWNER","","","fork/widgets",[],"fork/widgets",false,"fork/widgets"]\n',
    '[7,"OPEN",[],"ann","OWNER","","","fork/widgets",[],"fork/widgets",-1,"fork/widgets"]\n',
    '[7,"OPEN",[],"ann","OWNER","","","fork/widgets",null,"fork/widgets",null,null]\n',
    '[7,"OPEN",[],"ann","OWNER","","","fork/widgets",[[4,"","OPEN",null]],"fork/widgets",null,'
    'null]\n',
], ids=["short", "number a boolean", "number negative", "parent a boolean", "parent negative",
        "no blockers", "no blocker repository"])
def test_an_answer_that_is_no_candidate_listing_is_unparsed(answer):
    assert_listing_unparsed(lambda: json_rows(answer, candidate_row))


def test_a_single_record_read_answers_its_one_line_s_record():
    record = json_record("\n" + candidate_lines(7), candidate_row)

    assert record == (CandidateRow(7, "OPEN", [], Authorship(
        author="ann", association="OWNER", editor="", renamer=""), None, []), None)


@pytest.mark.parametrize("answer", [
    "",
    "\n",
    candidate_lines(7, 9),
    "x\n",
], ids=["empty", "only an empty line", "two lines", "not json"])
def test_json_record_refuses_an_answer_that_is_not_one_record(answer):
    assert_listing_unparsed(lambda: json_record(answer, candidate_row))


# Stated once for every listing whose other parser cases call json_rows: the
# line is refused before any builder runs, so the builder makes no difference.
def test_json_rows_refuses_a_line_that_is_not_json():
    assert_listing_unparsed(lambda: json_rows(
        "[4,false,false]\n12\tfalse\ttrue\n", LISTED_PR_LISTING.row))


LIMIT_WARNING = ("orch: the open issues reached the issue-list limit of %d"
                 " - the newest past it are missing from this list\n")


@pytest.mark.parametrize("limit, listed, kept, err", [
    ("2", (1, 2, 3), [1, 2], LIMIT_WARNING % 2),
    ("2", (1, 2), [1, 2], LIMIT_WARNING % 2),
    ("2", (1,), [1], ""),
], ids=["past it", "at it", "one under it"])
def test_a_candidate_listing_is_cut_at_the_issue_list_limit_the_newest_dropped(
        fixture_gh, capsys, limit, listed, kept, err):
    fixture_gh.reply(CANDIDATE_ROWS, candidate_lines(*listed))

    rows = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT=limit).issues_open_candidate_rows()

    assert ([row.number for row in rows], capsys.readouterr().err) == (kept, err)


def test_a_candidate_listing_is_cut_at_github_s_search_cap(fixture_gh, capsys):
    fixture_gh.reply(CANDIDATE_ROWS, candidate_lines(*range(1, 1002)))

    rows = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="5000").issues_open_candidate_rows()

    assert (len(rows), rows[-1].number, capsys.readouterr().err) == (
        1000, 1000, LIMIT_WARNING % 1000)


# One repository as GitHub names it twice in an answer to a gh pinned to
# fork/widgets: as an issue's own and its parent's, or as the queried one and
# a PR's.
OWN_REPOSITORY_NAMES = pytest.mark.parametrize("own, other", [
    ("Fork/Widgets", "fork/widgets"),
    # The checkout's origin still names the repo by its old name.
    ("fork/gadgets", "fork/gadgets"),
], ids=["letter-case", "renamed"])


# Each paged GraphQL listing that reads an issue's parent: its argv, its read,
# and the fields its --jq answers for the open issue #%d before the queried
# repository's name, the parent's number and the parent's repository's name.
PARENTED_LISTINGS = pytest.mark.parametrize("argv, read, fields", [
    (titled_rows_argv(), lambda gh: gh.issues_titled_rows("ready-for-agent"),
     '%d,"OPEN","T",[],"fork/widgets",[]'),
    (CANDIDATE_ROWS, lambda gh: gh.issues_open_candidate_rows(),
     '%d,"OPEN",[],"ann","OWNER","","","fork/widgets",[]'),
], ids=["titled", "candidates"])


@PARENTED_LISTINGS
def test_a_listed_parent_of_another_repository_is_none_with_a_warning_naming_both_ends(
        fixture_gh, capsys, argv, read, fields):
    fixture_gh.reply(argv, "".join("[%s,%s]\n" % (fields % n, parent) for n, parent in (
        (5, '"fork/widgets",12,"other-owner/other-repo"'), (6, '"fork/widgets",12,"fork/widgets"'),
        (7, '"fork/widgets",13,"other-owner/widgets"'), (8, '"fork/widgets",null,null'))))

    assert [(row.number, row.parent) for row in read(real_gh(fixture_gh))] == [
        (5, None), (6, 12), (7, None), (8, None)]
    assert capsys.readouterr().err == FOREIGN_PARENT_NONE % 5 + (
        "orch: #7's parent other-owner/widgets#13 is an issue of another repository"
        " - read as no parent\n")


@PARENTED_LISTINGS
@OWN_REPOSITORY_NAMES
def test_a_listed_parent_of_the_queried_repository_is_local_however_the_pin_spells_it(
        fixture_gh, capsys, argv, read, fields, own, other):
    fixture_gh.reply(argv, '[%s,"%s",12,"%s"]\n' % (fields % 5, own, other))

    assert [row.parent for row in read(real_gh(fixture_gh))] == [12]
    assert capsys.readouterr().err == ""


@PARENTED_LISTINGS
@pytest.mark.parametrize("parent", [
    'null,12,"fork/widgets"', '"",12,"fork/widgets"', '"fork/widgets",12,null',
    '"fork/widgets",12,""', '"fork/widgets",null,"fork/widgets"', '"fork/widgets",12,7',
], ids=["no queried name", "empty queried name", "no parent name", "empty parent name",
        "no parent number", "parent name not a string"])
def test_a_listed_parent_lacking_what_tells_it_foreign_fails_the_listing(
        fixture_gh, capsys, argv, read, fields, parent):
    fixture_gh.reply(argv, '[%s,"fork/widgets",12,"other-owner/other-repo"]\n[%s,%s]\n'
                     % (fields % 5, fields % 6, parent))

    assert_listing_unparsed(lambda: read(real_gh(fixture_gh)))
    assert capsys.readouterr().err == ""


@PARENTED_LISTINGS
def test_a_foreign_parent_of_an_issue_cut_from_the_listing_is_not_warned_of(
        fixture_gh, capsys, argv, read, fields):
    fixture_gh.reply(argv, '[%s,"fork/widgets",null,null]\n'
                           '[%s,"fork/widgets",12,"other-owner/other-repo"]\n'
                     % (fields % 4, fields % 5))

    assert [row.number for row in read(real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="1"))] == [4]
    assert "#5" not in capsys.readouterr().err


def labelled_rows_argv(*labels, limit="1000"):
    argv = ["issue", "list", "--state", "open"]
    for label in labels:
        argv += ["--label", label]
    return argv + ["--search", "sort:created-asc", "--limit", limit,
                   "--json", "number,state,title,labels,url,updatedAt", "--jq", STATE_ROWS_JQ]


def test_issues_labelled_rows_lists_the_issues_carrying_every_label_named(fixture_gh, capsys):
    fixture_gh.reply(labelled_rows_argv("needs-human", "orch:spec"),
                     '[7,"OPEN","Seven",["needs-human","orch:spec"],'
                     '"https://github.com/o/r/issues/7","2026-01-02T03:04:05Z"]\n')

    assert real_gh(fixture_gh).issues_labelled_rows("needs-human", "orch:spec") == [
        StateRow(7, "OPEN", "Seven", ["needs-human", "orch:spec"],
                 "https://github.com/o/r/issues/7", "2026-01-02T03:04:05Z")]
    assert capsys.readouterr().err == ""


ANY_LABELLED_LIMIT_WARNING = (
    "orch: the open issues labelled orch:spec or orch:sync reached the issue-list limit of 2"
    " - the newest past it are missing from this list\n")
# What the reads of a flow issue ask of it, and the --jq fields they answer.
FLOW_SELECTION = (
    "number state title labels(first: 100) { nodes { name } } blockedBy(first: 100,"
    " orderBy: {field: DEPENDENCY_ADDED_AT, direction: ASC})"
    " { nodes { number repository { nameWithOwner } state stateReason } }"
)
FLOW_JQ = ("[.number, .state, .title, [.labels.nodes[].name], $repository, [.blockedBy.nodes[]"
           " | [.number, .repository.nameWithOwner, .state, .stateReason]]] | tojson")


def any_labelled_rows_argv(*labels):
    return ["api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
            *(token for label in labels for token in ("-f", "labels[]=" + label)),
            "-f", "query=query($owner: String!, $name: String!, $labels: [String!],"
            " $endCursor: String) { repository(owner: $owner, name: $name) { nameWithOwner"
            " issues(states: OPEN, labels: $labels,"
            " orderBy: {field: CREATED_AT, direction: ASC}, first: 100, after: $endCursor)"
            " { pageInfo { hasNextPage endCursor } nodes { " + FLOW_SELECTION + " } } } }",
            "--jq", ".data.repository | .nameWithOwner as $repository | .issues.nodes[] | "
            + FLOW_JQ]


def test_a_state_listing_whose_labels_are_not_a_list_fails(fixture_gh):
    fixture_gh.reply(labelled_rows_argv("needs-human"),
                     '[7,"OPEN","Seven","orch:spec","https://github.com/o/r/issues/7",'
                     '"2026-01-02T03:04:05Z"]\n')

    assert_listing_unparsed(lambda: real_gh(fixture_gh).issues_labelled_rows("needs-human"))


@pytest.mark.parametrize("answer", [
    '[7,"OPEN"]\n',
    '[true,"OPEN","T",[],"https://github.com/o/r/issues/7","2026-01-02T03:04:05Z"]\n',
    '[-1,"OPEN","T",[],"https://github.com/o/r/issues/7","2026-01-02T03:04:05Z"]\n',
    '[7,"OPEN",null,[],"https://github.com/o/r/issues/7","2026-01-02T03:04:05Z"]\n',
], ids=["short", "number a boolean", "number negative", "no title"])
def test_an_answer_that_is_no_state_listing_is_unparsed(answer):
    assert_listing_unparsed(lambda: json_rows(answer, STATE_ROW_LISTING.row))


def test_issues_any_labelled_rows_lists_each_issue_with_its_blockers_in_one_request(
        fixture_gh, capsys):
    argv = any_labelled_rows_argv("orch:spec", "orch:sync")
    fixture_gh.reply(argv, "".join(line + "\n" for line in (
        '[5,"OPEN","Five",["orch:spec"],"fork/widgets",' + FLOW_BLOCKERS_ANSWER + ']',
        '[7,"OPEN","Seven",["orch:done","orch:sync"],"fork/widgets",[]]')))

    assert real_gh(fixture_gh).issues_any_labelled_rows("orch:spec", "orch:sync") == FLOW_LISTING
    assert (capsys.readouterr().err, fixture_gh.argvs()) == ("", [argv])


def test_issue_flow_row_reads_one_issue_with_its_blockers_in_one_request(fixture_gh):
    argv = ["api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-F", "number=5",
            "-f", "query=query($owner: String!, $name: String!, $number: Int!)"
            " { repository(owner: $owner, name: $name) { nameWithOwner issue(number: $number)"
            " { " + FLOW_SELECTION + " } } }",
            "--jq", ".data.repository | .nameWithOwner as $repository | .issue | " + FLOW_JQ]
    fixture_gh.reply(argv, '[5,"CLOSED","Five",["orch:spec"],"fork/widgets",'
                           '[[4,"fork/widgets","OPEN",null],'
                           '[12,"other-owner/other-repo","CLOSED","COMPLETED"]]]\n')

    assert real_gh(fixture_gh).issue_flow_row(5) == FlowRow(5, "CLOSED", "Five", ["orch:spec"], [
        ListedBlocker(4, None, "open"),
        ListedBlocker(12, "other-owner/other-repo#12", "completed")])
    assert fixture_gh.argvs() == [argv]


@pytest.mark.parametrize("answer", [
    '[7,"OPEN","T",[]]\n',
    '[7,"OPEN",null,[],"fork/widgets",[]]\n',
    '[true,"OPEN","T",[],"fork/widgets",[]]\n',
    '[7,"OPEN","T","orch:spec","fork/widgets",[]]\n',
    '[7,"OPEN","T",[],"",[[4,"fork/widgets","OPEN",null]]]\n',
    '[7,"OPEN","T",[],"fork/widgets",null]\n',
    '[7,"OPEN","T",[],"fork/widgets",[[4,"","OPEN",null]]]\n',
    '[7,"OPEN","T",[],"fork/widgets",[[4,"fork/widgets","MERGED",null]]]\n',
    '[7,"OPEN","T",[],"fork/widgets",[[4,"fork/widgets","CLOSED","REOPENED"]]]\n',
], ids=["short", "no title", "number a boolean", "labels not a list", "no queried name",
        "no blockers", "no blocker repository", "unknown blocker state", "unknown close reason"])
def test_an_answer_that_is_no_flow_issue_is_unparsed(answer):
    assert_listing_unparsed(lambda: json_rows(answer, flow_row))


@pytest.mark.parametrize("listed, kept, err", [
    ((1, 2, 3), [1, 2], ANY_LABELLED_LIMIT_WARNING), ((1, 2), [1, 2], ANY_LABELLED_LIMIT_WARNING),
    ((1,), [1], ""),
], ids=["past it", "at it", "one under it"])
def test_an_any_labelled_listing_is_cut_at_the_issue_list_limit_naming_its_labels_by_or(
        fixture_gh, capsys, listed, kept, err):
    fixture_gh.reply(any_labelled_rows_argv("orch:spec", "orch:sync"),
                     "".join('[%d,"OPEN","T",[],"fork/widgets",[]]\n' % n for n in listed))

    rows = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="2").issues_any_labelled_rows(
        "orch:spec", "orch:sync")
    assert ([row.number for row in rows], capsys.readouterr().err) == (kept, err)


def state_argv(number):
    return ["issue", "view", str(number), "--json", "state,url",
            "--jq", 'if (.url | test("/pull/[0-9]+$")) then "PULL" else .state end']


def test_issue_state_is_open_closed_or_pull_for_a_pull_request(fixture_gh):
    fixture_gh.reply(state_argv(5), "OPEN\n")
    fixture_gh.reply(state_argv(62), "PULL\n")
    gh = real_gh(fixture_gh)

    assert (gh.issue_state(5), gh.issue_state(62)) == ("OPEN", "PULL")


BODIES_JQ = '.[] | [.number, [.labels[].name], (.body // "")] | tojson'


def bodies_argv(*labels, limit="1000"):
    argv = ["issue", "list", "--state", "open"]
    for label in labels:
        argv += ["--label", label]
    return argv + ["--search", "sort:created-asc", "--limit", limit,
                   "--json", "number,labels,body", "--jq", BODIES_JQ]


def test_issues_labelled_bodies_reads_each_record_with_its_labels_and_body(fixture_gh, capsys):
    fixture_gh.reply(bodies_argv("review:nit", "triage me"),
                     '[3,["review:nit"],"line one\\r\\nline two"]\n'
                     '[12,[],""]\n'
                     '[9,["review:nit","triage me"],"last"]\n')

    assert real_gh(fixture_gh).issues_labelled_bodies("review:nit", "triage me") == [
        LabelledBody(3, ["review:nit"], "line one\r\nline two"),
        LabelledBody(12, [], ""),
        LabelledBody(9, ["review:nit", "triage me"], "last"),
    ]
    assert capsys.readouterr().err == ""


def test_a_listed_body_s_trailing_newlines_are_dropped(fixture_gh):
    fixture_gh.reply(bodies_argv("review:nit"), '[3,[],"text\\n\\n"]\n')

    assert real_gh(fixture_gh).issues_labelled_bodies("review:nit") == [
        LabelledBody(3, [], "text")]


def test_a_bodies_listing_whose_labels_are_not_a_list_fails(fixture_gh):
    fixture_gh.reply(bodies_argv("review:nit"), '[3,"review:nit",""]\n')

    assert_listing_unparsed(lambda: real_gh(fixture_gh).issues_labelled_bodies("review:nit"))


@pytest.mark.parametrize("answer", [
    '[3,[]]\n',
    '[true,[],""]\n',
    '[-1,[],""]\n',
], ids=["short", "number a boolean", "number negative"])
def test_an_answer_that_is_no_bodies_listing_is_unparsed(answer):
    assert_listing_unparsed(lambda: json_rows(answer, LABELLED_BODY_LISTING.row))


def test_a_bodies_listing_at_the_issue_list_limit_warns_naming_every_label(fixture_gh, capsys):
    fixture_gh.reply(bodies_argv("review:major", "needs-triage", limit="2"),
                     '[1,[],"A"]\n[2,[],"B"]\n')

    rows = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="2").issues_labelled_bodies(
        "review:major", "needs-triage")

    assert [row.number for row in rows] == [1, 2]
    assert capsys.readouterr().err == (
        "orch: the open issues labelled review:major and needs-triage reached the"
        " issue-list limit of 2 - the newest past it are missing from this list\n"
    )


def parent_argv(number):
    return ["api", "repos/{owner}/{repo}/issues/%d" % number,
            "--jq", '"\\(.repository_url // "")\\t\\(.parent_issue_url // "")"']


API = "https://api.github.com/repos/"
GHE_API = "https://ghe.example.com/api/v3/repos/"


def test_issue_parent_is_the_number_in_the_parent_url_or_none(fixture_gh, capsys):
    fixture_gh.reply(parent_argv(5), "%sfork/widgets\t%sfork/widgets/issues/12\n" % (API, API))
    fixture_gh.reply(parent_argv(6), "%sfork/widgets\t\n" % API)
    gh = real_gh(fixture_gh)

    assert gh.issue_parent(5) == 12
    assert gh.issue_parent(6) is None
    assert (capsys.readouterr().err, fixture_gh.argvs()) == ("", [parent_argv(5), parent_argv(6)])


@pytest.mark.parametrize("api", [API, GHE_API], ids=["github", "enterprise"])
def test_a_parent_of_another_repository_is_none_with_a_warning_naming_both_ends(
        fixture_gh, capsys, api):
    fixture_gh.reply(parent_argv(5),
                     "%sfork/widgets\t%sother-owner/other-repo/issues/12\n" % (api, api))

    assert real_gh(fixture_gh).issue_parent(5) is None
    assert capsys.readouterr().err == FOREIGN_PARENT_NONE % 5


@OWN_REPOSITORY_NAMES
def test_a_parent_of_the_issue_s_own_repository_is_local_however_the_pin_spells_it(
        fixture_gh, capsys, own, other):
    fixture_gh.reply(parent_argv(5), "%s%s\t%s%s/issues/12\n" % (GHE_API, own, GHE_API, other))

    assert real_gh(fixture_gh).issue_parent(5) == 12
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("answer", [
    "",
    "%sfork/widgets/issues/12" % API,
    # A parent, but no repository in the issue's own URL or in the parent's.
    "\t%sfork/widgets/issues/12" % API,
    "%sfork\t%sfork/widgets/issues/12" % (API, API),
    "%sfork/widgets\thttps://api.github.com/issues/12" % API,
    "%sfork/widgets\t%sfork/widgets/issues/" % (API, API),
], ids=["empty", "one field", "no repository URL", "repository URL naming none",
        "parent URL naming no repository", "parent URL with no number"])
def test_a_parent_lookup_that_does_not_parse_fails(fixture_gh, answer):
    fixture_gh.reply(parent_argv(5), answer + "\n")

    with pytest.raises(Unparsed) as failed:
        real_gh(fixture_gh).issue_parent(5)
    assert failed.value.stderr == "gh answered an issue's parent that does not parse: " + answer


SUB_ISSUES = ["api", "--paginate", "repos/{owner}/{repo}/issues/5/sub_issues", "--jq",
              '.[] | "\\(.number)\\t\\(.state | ascii_upcase)\\t'
              '\\(.issue_dependencies_summary.blocked_by // "")\\t\\(.state_reason // "")\\t'
              '\\(.repository_url // "")\\t\\(.parent_issue_url // "")"']
# The two URLs a sub-issue row of the pinned repo's own ends in.
LOCAL_LINK = "\t%sfork/widgets\t%sfork/widgets/issues/5" % (API, API)


def test_sub_issues_lists_each_with_its_state_open_blocker_count_or_none_and_close_reason(
        fixture_gh, capsys):
    fixture_gh.reply(SUB_ISSUES, "".join(row + LOCAL_LINK + "\n" for row in (
        "11\tOPEN\t2\t", "12\tCLOSED\t\tnot_planned", "13\tCLOSED\t0\tcompleted",
        "14\tOPEN\t0\treopened")))

    assert real_gh(fixture_gh).sub_issues(5) == [
        SubIssue(11, "OPEN", 2, ""), SubIssue(12, "CLOSED", None, "not_planned"),
        SubIssue(13, "CLOSED", 0, "completed"), SubIssue(14, "OPEN", 0, "reopened")]
    assert (capsys.readouterr().err, fixture_gh.argvs()) == ("", [SUB_ISSUES])


@pytest.mark.parametrize("api", [API, GHE_API], ids=["github", "enterprise"])
def test_a_sub_issue_of_another_repository_is_left_out_with_a_warning_naming_both_ends(
        fixture_gh, capsys, api):
    fixture_gh.reply(SUB_ISSUES, "".join(
        "%d\tOPEN\t0\t\t%s%s\t%sfork/widgets/issues/5\n" % (n, api, repo, api)
        for n, repo in ((12, "other-owner/other-repo"), (11, "fork/widgets"),
                        (13, "other-owner/widgets"))))

    assert real_gh(fixture_gh).sub_issues(5) == [SubIssue(11, "OPEN", 0, "")]
    assert capsys.readouterr().err == (
        "orch: #5's sub-issue other-owner/other-repo#12 is an issue of another repository"
        " - left out\n"
        "orch: #5's sub-issue other-owner/widgets#13 is an issue of another repository"
        " - left out\n")


def test_a_parsed_sub_issue_listing_answers_the_foreign_ends_beside_its_rows_silently(capsys):
    assert parse_sub_issues(
        "12\tOPEN\t0\t\t%sother-owner/other-repo\t%sfork/widgets/issues/5\n" % (API, API)
        + "11\tOPEN\t0\t" + LOCAL_LINK + "\n") == (
            [SubIssue(11, "OPEN", 0, "")], ["other-owner/other-repo#12"])
    assert capsys.readouterr() == ("", "")


@OWN_REPOSITORY_NAMES
def test_a_sub_issue_of_the_parent_s_own_repository_is_local_however_the_pin_spells_it(
        fixture_gh, capsys, own, other):
    fixture_gh.reply(SUB_ISSUES, "11\tOPEN\t0\t\t%s%s\t%s%s/issues/5\n"
                     % (API, own, API, other))

    assert real_gh(fixture_gh).sub_issues(5) == [SubIssue(11, "OPEN", 0, "")]
    assert capsys.readouterr().err == ""


def test_a_sub_issue_listing_whose_open_blocker_count_is_no_number_fails(fixture_gh):
    answer = "11\tOPEN\tx\t" + LOCAL_LINK
    fixture_gh.reply(SUB_ISSUES, answer + "\n")

    with pytest.raises(Unparsed) as failed:
        real_gh(fixture_gh).sub_issues(5)
    assert failed.value.stderr == "gh answered a sub-issue that does not parse: " + answer


@pytest.mark.parametrize("answer", [
    "x\tOPEN\t0\t" + LOCAL_LINK, "11", "11\tCLOSED\t0\tcompleted",
    "11\tCLOSED\t0\tcompleted\tx" + LOCAL_LINK,
    # A row lacking its own repository, its parent's, or a name in either.
    "11\tOPEN\t0\t\t\t%sfork/widgets/issues/5" % API,
    "11\tOPEN\t0\t\t%sfork/widgets\t" % API,
    "11\tOPEN\t0\t\t%sfork\t%sfork/widgets/issues/5" % (API, API),
    "11\tOPEN\t0\t\t%sfork/widgets\thttps://api.github.com/issues/5" % API,
])
def test_a_line_that_is_no_sub_issue_is_unparsed(answer):
    with pytest.raises(Unparsed) as failed:
        parse_sub_issues(answer + "\n")
    assert failed.value.stderr == "gh answered a sub-issue that does not parse: " + answer


# The read of #5's blockers, a foreign one refused.
BLOCKERS = ["api", "--paginate", "repos/{owner}/{repo}/issues/5/dependencies/blocked_by",
            "--jq", '.[] | "\\(.number)\\t\\(.repository_url // "")"']
REPO_NAME = ["api", "repos/{owner}/{repo}", "--jq", ".full_name"]


def blocker_lines(repo_url):
    """What gh prints for #4 and #3, both of <repo_url>'s repo."""
    return "4\t%s\n3\t%s\n" % (repo_url, repo_url)


@pytest.mark.parametrize("repo_url", [
    API + "fork/widgets", API + "Fork/Widgets", GHE_API + "fork/widgets",
], ids=["as-pinned", "letter-case", "enterprise"])
def test_a_blocker_listing_answers_the_repo_s_own_blockers_in_github_s_order_in_one_request(
        fixture_gh, repo_url):
    fixture_gh.reply(BLOCKERS, blocker_lines(repo_url))

    assert real_gh(fixture_gh).blockers(5) == [4, 3]
    assert fixture_gh.argvs() == [BLOCKERS]


@pytest.mark.parametrize("api", [API, GHE_API], ids=["github", "enterprise"])
def test_a_blocker_of_another_repository_is_refused_naming_both_ends(fixture_gh, api):
    fixture_gh.reply(BLOCKERS, blocker_lines(api + "fork/widgets")
                     + "12\t%sother-owner/other-repo\n" % api)
    fixture_gh.reply(REPO_NAME, "fork/widgets\n")

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).blockers(5)
    assert failed.value.stderr == (
        "#5's blocker other-owner/other-repo#12 is an issue of another repository"
        " - remove that dependency on GitHub")
    assert fixture_gh.argvs() == [BLOCKERS, REPO_NAME]


def test_a_repo_pinned_under_its_old_name_reads_its_name_once_and_refuses_no_own_blocker(
        fixture_gh):
    fixture_gh.reply(BLOCKERS, blocker_lines(API + "Fork/Gadgets"))
    fixture_gh.reply(REPO_NAME, "fork/gadgets\n")
    gh = real_gh(fixture_gh)

    assert [gh.blockers(5), gh.blockers(5)] == [[4, 3], [4, 3]]
    assert fixture_gh.argvs() == [BLOCKERS, REPO_NAME, BLOCKERS]


@pytest.mark.parametrize("line", [
    "null\t%sfork/widgets" % API, "4", "4\t%sfork/widgets\tx" % API,
    # A row lacking its repository URL, or a repository in it.
    "4\t", "4\t%sfork" % API,
])
def test_a_blocker_listing_that_does_not_parse_fails(fixture_gh, line):
    fixture_gh.reply(BLOCKERS, "3\t%sfork/widgets\n%s\n" % (API, line))

    with pytest.raises(Unparsed) as failed:
        real_gh(fixture_gh).blockers(5)
    assert failed.value.stderr == LISTING_UNPARSED + ": " + line


def test_a_repo_name_that_does_not_parse_fails_the_blocker_listing_naming_it(fixture_gh):
    fixture_gh.reply(BLOCKERS, blocker_lines(API + "fork/gadgets"))
    fixture_gh.reply(REPO_NAME, "null\n")

    with pytest.raises(Unparsed) as failed:
        real_gh(fixture_gh).blockers(5)
    assert failed.value.stderr == "gh answered a repo name that is no owner/name: null"


# The read of #5's blockers, foreign ones included.
ISSUE_BLOCKERS = [
    "api", "graphql", "-F", "owner={owner}", "-F", "name={repo}",
    "-F", "number=5",
    "-f", "query=query($owner: String!, $name: String!, $number: Int!)"
    " { repository(owner: $owner, name: $name) { nameWithOwner issue(number: $number)"
    " { blockedBy(first: 100, orderBy: {field: DEPENDENCY_ADDED_AT, direction: ASC})"
    " { nodes { number repository { nameWithOwner }"
    " state stateReason title closedByPullRequestsReferences(first: 100,"
    " includeClosedPrs: true) { nodes { number repository { nameWithOwner } state"
    " baseRefName mergeCommit { oid } } } } } } } }",
    "--jq", ".data.repository | .nameWithOwner as $repository | .issue.blockedBy.nodes[]"
    " | [$repository, .number, .repository.nameWithOwner, .state, .stateReason, .title,"
    " [.closedByPullRequestsReferences.nodes[] | select(.state == \"MERGED\")"
    " | [.number, .repository.nameWithOwner, .baseRefName, .mergeCommit.oid]]] | tojson",
]


def test_issue_blockers_lists_each_with_its_repository_state_word_title_and_merged_prs(
        fixture_gh):
    fixture_gh.reply(ISSUE_BLOCKERS, "".join(line + "\n" for line in (
        '["fork/widgets",4,"fork/widgets","OPEN",null,"Open",[]]',
        '["fork/widgets",3,"fork/widgets","CLOSED","COMPLETED","Done",'
        '[[50,"fork/widgets","uat","%s"],[51,"fork/widgets","main","%s"]]]'
        % (UAT_MERGE, MAIN_MERGE),
        '["fork/widgets",8,"fork/widgets","CLOSED","NOT_PLANNED","Dropped",[]]',
        '["fork/widgets",9,"fork/widgets","CLOSED","DUPLICATE","Twice",[]]',
        '["fork/widgets",10,"fork/widgets","CLOSED",null,"No reason",[]]',
        '["fork/widgets",12,"other-owner/other-repo","CLOSED","COMPLETED","Elsewhere",'
        '[[13,"other-owner/other-repo","trunk","%s"]]]' % FOREIGN_MERGE)))

    assert real_gh(fixture_gh).issue_blockers(5) == BLOCKER_LISTING
    assert fixture_gh.argvs() == [ISSUE_BLOCKERS]


def test_an_issue_with_no_blockers_lists_none(fixture_gh):
    fixture_gh.reply(ISSUE_BLOCKERS, "")

    assert real_gh(fixture_gh).issue_blockers(5) == []


def test_a_reopened_blocker_is_open_and_a_foreign_pr_of_an_own_blocker_names_its_repository(
        fixture_gh):
    fixture_gh.reply(ISSUE_BLOCKERS, (
        '["fork/widgets",4,"Fork/Widgets","OPEN","REOPENED","Again",'
        '[[13,"other-owner/other-repo","trunk","%s"]]]\n' % FOREIGN_MERGE))

    assert real_gh(fixture_gh).issue_blockers(5) == [IssueBlocker(4, None, "open", "Again", [
        ClosingPr(13, "other-owner/other-repo#13", "trunk", FOREIGN_MERGE)])]


@pytest.mark.parametrize("answer", [
    "not json", "null", "[]",
    '["fork/widgets",null,"fork/widgets","OPEN",null,"T",[]]',
    '["fork/widgets",4,null,"OPEN",null,"T",[]]',
    '["fork/widgets",4,"","OPEN",null,"T",[]]',
    '["",4,"fork/widgets","OPEN",null,"T",[]]',
    '["fork/widgets",4,"fork/widgets","MERGED",null,"T",[]]',
    '["fork/widgets",4,"fork/widgets","CLOSED","REOPENED","T",[]]',
    '["fork/widgets",4,"fork/widgets","OPEN",null,null,[]]',
    '["fork/widgets",4,"fork/widgets","OPEN",null,"T",null]',
    '["fork/widgets",4,"fork/widgets","OPEN",null,"T",[[50,"fork/widgets","main",null]]]',
    '["fork/widgets",4,"fork/widgets","OPEN",null,"T",[[50,"","main","abc"]]]',
    '["fork/widgets",4,"fork/widgets","OPEN",null,"T",[[50,"fork/widgets","main"]]]',
])
def test_an_answer_that_is_no_issue_blocker_is_unparsed(answer):
    assert_listing_unparsed(lambda: json_rows(answer, issue_blocker))


def api_id_argv(number):
    return ["api", "repos/{owner}/{repo}/issues/%d" % number, "--jq", ".id"]


LINK = ["api", "--method", "POST", "repos/{owner}/{repo}/issues/5/sub_issues",
        "-F", "sub_issue_id=9007"]
UNLINK = ["api", "--method", "DELETE", "repos/{owner}/{repo}/issues/5/sub_issue",
          "-F", "sub_issue_id=9007"]
BLOCKER_ADD = ["api", "--method", "POST", "repos/{owner}/{repo}/issues/5/dependencies/blocked_by",
               "-F", "issue_id=9007"]
BLOCKER_REMOVE = ["api", "--method", "DELETE",
                  "repos/{owner}/{repo}/issues/5/dependencies/blocked_by/9007"]


@pytest.mark.parametrize("call, write", [
    (lambda gh: gh.sub_issue_link(5, 7), LINK),
    (lambda gh: gh.sub_issue_unlink(5, 7), UNLINK),
    (lambda gh: gh.blocker_add(5, 7), BLOCKER_ADD),
    (lambda gh: gh.blocker_remove(5, 7), BLOCKER_REMOVE),
])
def test_a_link_unlink_or_edge_write_names_the_other_issue_by_its_api_id(fixture_gh, call, write):
    fixture_gh.reply(api_id_argv(7), "9007\n")
    fixture_gh.reply(write, "{}\n")

    assert call(real_gh(fixture_gh)) is None
    assert fixture_gh.argvs() == [api_id_argv(7), write]


def test_a_link_or_edge_write_whose_api_id_read_fails_makes_no_write(fixture_gh):
    fixture_gh.reply(api_id_argv(7), stderr="HTTP 404: Not Found\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).sub_issue_link(5, 7)
    assert failed.value.stderr == "HTTP 404: Not Found\n"
    assert fixture_gh.argvs() == [api_id_argv(7)]


def test_the_writes_of_one_adapter_read_each_issue_s_api_id_once(fixture_gh):
    link_eight = LINK[:-1] + ["sub_issue_id=9008"]
    fixture_gh.reply(api_id_argv(7), "9007\n")
    fixture_gh.reply(api_id_argv(8), "9008\n")
    for write in (LINK, link_eight, BLOCKER_ADD, BLOCKER_REMOVE, UNLINK):
        fixture_gh.reply(write, "{}\n")
    gh = real_gh(fixture_gh)

    gh.sub_issue_link(5, 7)
    gh.sub_issue_link(5, 8)
    gh.blocker_add(5, 7)
    gh.blocker_remove(5, 7)
    gh.sub_issue_unlink(5, 7)

    assert fixture_gh.argvs() == [
        api_id_argv(7), LINK, api_id_argv(8), link_eight, BLOCKER_ADD, BLOCKER_REMOVE, UNLINK]


def test_an_api_id_read_ahead_leaves_the_edge_writes_no_read_of_their_own(fixture_gh):
    fixture_gh.reply(api_id_argv(7), "9007\n")
    fixture_gh.reply(BLOCKER_ADD, "{}\n")
    fixture_gh.reply(BLOCKER_REMOVE, "{}\n")
    gh = real_gh(fixture_gh)

    assert gh.issue_api_id(7) == "9007"
    gh.blocker_add(5, 7)
    gh.blocker_remove(5, 7)

    assert fixture_gh.argvs() == [api_id_argv(7), BLOCKER_ADD, BLOCKER_REMOVE]


def test_an_api_id_read_that_failed_is_asked_again_by_the_next_write(fixture_gh):
    fixture_gh.reply(api_id_argv(7), stderr="HTTP 502: Bad Gateway\n", exit=1,
                     then=[("9007\n", "", 0)])
    fixture_gh.reply(BLOCKER_ADD, "{}\n")
    gh = real_gh(fixture_gh)

    with pytest.raises(GhFailed) as failed:
        gh.sub_issue_link(5, 7)
    assert failed.value.stderr == "HTTP 502: Bad Gateway\n"
    assert fixture_gh.argvs() == [api_id_argv(7)]

    gh.blocker_add(5, 7)
    assert fixture_gh.argvs() == [api_id_argv(7), api_id_argv(7), BLOCKER_ADD]


def state_and_id_argv(number):
    return ["api", "repos/{owner}/{repo}/issues/%d" % number,
            "--jq", '[if has("pull_request") then "PULL" else (.state | ascii_upcase) end, .id]'
            ' | tojson']


@pytest.mark.parametrize("state", ["OPEN", "CLOSED", "PULL"])
def test_the_state_read_that_keeps_the_id_leaves_an_edge_write_no_id_read(fixture_gh, state):
    fixture_gh.reply(state_and_id_argv(7), '["%s",9007]\n' % state)
    fixture_gh.reply(BLOCKER_ADD, "{}\n")
    gh = real_gh(fixture_gh)

    assert gh.issue_state_keeping_id(7) == state
    gh.blocker_add(5, 7)

    assert fixture_gh.argvs() == [state_and_id_argv(7), BLOCKER_ADD]


def test_a_second_state_read_that_keeps_the_id_asks_again(fixture_gh):
    fixture_gh.reply(state_and_id_argv(7), '["OPEN",9007]\n', then=[('["CLOSED",9007]\n', "", 0)])
    gh = real_gh(fixture_gh)

    assert [gh.issue_state_keeping_id(7), gh.issue_state_keeping_id(7)] == ["OPEN", "CLOSED"]
    assert fixture_gh.argvs() == [state_and_id_argv(7), state_and_id_argv(7)]


@pytest.mark.parametrize("answer", ["", "null", '["OPEN"]', '["OPEN",null]', '[null,9007]',
                                    '["OPEN","9007"]'])
def test_a_state_and_id_that_do_not_parse_are_unparsed(fixture_gh, answer):
    fixture_gh.reply(state_and_id_argv(7), answer + "\n")

    assert_listing_unparsed(lambda: real_gh(fixture_gh).issue_state_keeping_id(7))


OPEN_TITLES = ["api", "--paginate", "repos/{owner}/{repo}/issues?state=open&per_page=100",
               "--jq", '.[] | select(has("pull_request") | not) | "\\(.number)\\t\\(.title)"']


def test_issues_open_titles_lists_each_open_issue_s_number_and_title(fixture_gh):
    fixture_gh.reply(OPEN_TITLES, "9\tNewest\t tab\n3\tOldest\n")

    assert real_gh(fixture_gh).issues_open_titles() == [(9, "Newest\t tab"), (3, "Oldest")]


def test_an_open_titles_listing_that_does_not_parse_fails(fixture_gh):
    fixture_gh.reply(OPEN_TITLES, "9\tNewest\nx\tOdd\n")

    with pytest.raises(Unparsed) as failed:
        real_gh(fixture_gh).issues_open_titles()
    assert failed.value.stderr == LISTING_UNPARSED + ": x\tOdd"


AUTHORSHIP = [
    "api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-F", "number=5",
    "-f", "query=query($owner: String!, $name: String!, $number: Int!) { repository("
    "owner: $owner, name: $name) { issue(number: $number) { author { login }"
    " authorAssociation editor { login } timelineItems(last: 1, itemTypes:"
    " [RENAMED_TITLE_EVENT]) { nodes { ... on RenamedTitleEvent { actor { login } } } } } } }",
    "--jq", '.data.repository.issue | (.author.login // ""), (.authorAssociation // ""),'
    ' (.editor.login // ""), (.timelineItems.nodes[0].actor.login // "")',
]


@pytest.mark.parametrize("answer, authorship", [
    ("ann\nNONE\nbob\ncid\n",
     Authorship(author="ann", association="NONE", editor="bob", renamer="cid")),
    ("\n\n\n\n", Authorship(author="", association="", editor="", renamer="")),
], ids=["all", "ghost"])
def test_issue_authorship_is_the_author_association_editor_and_renamer(fixture_gh, answer, authorship):
    fixture_gh.reply(AUTHORSHIP, answer)

    answered = real_gh(fixture_gh).issue_authorship(5)

    assert type(answered) is Authorship and answered == authorship


# --- issue writes ------------------------------------------------------------


def test_issue_create_files_the_text_under_each_label_and_answers_the_number(fixture_gh):
    argv = ["issue", "create", "--title", "T", "--body-file", "-",
            "--label", "ready-for-agent", "--label", "bug"]
    fixture_gh.reply(argv, "Creating issue\nhttps://github.com/fork/widgets/issues/42\n")

    assert real_gh(fixture_gh).issue_create("T", "Body.\n", ["ready-for-agent", "bug"]) == 42
    assert fixture_gh.inputs() == [(argv, b"Body.\n")]


def test_an_issue_create_that_prints_no_issue_url_fails(fixture_gh):
    fixture_gh.reply(["issue", "create", "--title", "T", "--body-file", "-"], "done\n")

    with pytest.raises(Unparsed) as failed:
        real_gh(fixture_gh).issue_create("T", "Body.\n", [])
    assert failed.value.stderr == "gh issue create printed no issue URL: done"


BODY_EDIT = ["issue", "edit", "5", "--body-file", "-"]
COMMENT = ["issue", "comment", "5", "--body-file", "-"]


def test_issue_body_edit_and_comment_pass_the_text_and_answer_nothing(fixture_gh):
    fixture_gh.reply(BODY_EDIT, "url\n")
    fixture_gh.reply(COMMENT, "url\n")
    gh = real_gh(fixture_gh)

    assert gh.issue_body_edit(5, "New body.\n") is None
    assert gh.issue_comment(5, "A comment.\n") is None
    assert fixture_gh.inputs() == [(BODY_EDIT, b"New body.\n"), (COMMENT, b"A comment.\n")]


@pytest.mark.parametrize("answer,url", [
    ("https://github.com/o/r/issues/5#issuecomment-9\nmore\n",
     "https://github.com/o/r/issues/5#issuecomment-9"),
    ("", ""),
], ids=["a URL", "none"])
def test_issue_comment_url_posts_the_text_and_answers_the_first_line_gh_printed(
        fixture_gh, answer, url):
    fixture_gh.reply(COMMENT, answer)

    assert real_gh(fixture_gh).issue_comment_url(5, "A comment.\n") == url
    assert fixture_gh.inputs() == [(COMMENT, b"A comment.\n")]


ISSUE_URL = "https://github.com/fork/widgets/issues/42\n"


def test_a_text_body_arrives_with_no_newline_added_and_a_non_utf8_byte_as_that_byte(fixture_gh):
    fixture_gh.reply(COMMENT, ISSUE_URL)

    real_gh(fixture_gh).issue_comment(5, b"caf\xe9 ends here".decode("utf-8", "surrogateescape"))

    assert fixture_gh.inputs() == [(COMMENT, b"caf\xe9 ends here")]


def test_a_gh_that_fails_before_reading_a_large_text_body_fails_the_write_with_its_stderr(
        fixture_gh):
    argv = ["pr", "edit", "4", "--body-file", "-"]
    fixture_gh.reply(argv, stderr="HTTP 422: Validation Failed\n", exit=1, unread=True)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).pr_body_edit(4, "x" * (4 << 20))

    assert failed.value.stderr == "HTTP 422: Validation Failed\n"
    assert fixture_gh.inputs() == [(argv, None)]


@pytest.fixture
def session_input():
    """The test process's own standard input, fd 0, holding bytes until the
    test ends."""
    held = os.dup(0)
    read, write = os.pipe()
    os.write(write, b"the session's own input\n")
    os.close(write)
    os.dup2(read, 0)
    os.close(read)
    yield
    os.dup2(held, 0)
    os.close(held)


@pytest.mark.parametrize("call, argv", [
    (lambda gh: gh.issue_body(5), BODY),
    (lambda gh: gh.pr_ready(4), ["pr", "ready", "4"]),
], ids=["read", "write"])
def test_a_call_carrying_no_body_sends_gh_an_empty_standard_input(
        fixture_gh, session_input, call, argv):
    fixture_gh.reply(argv, "Body.\n")

    call(real_gh(fixture_gh))

    assert fixture_gh.inputs() == [(argv, b"")]


def test_issue_relabel_is_one_edit_and_none_with_nothing_named(fixture_gh):
    argv = ["issue", "edit", "5", "--remove-label", "wip", "--remove-label", "needs-triage",
            "--add-label", "ready-for-agent"]
    fixture_gh.reply(argv)
    gh = real_gh(fixture_gh)

    gh.issue_relabel(5, add=["ready-for-agent"], remove=["wip", "needs-triage"])
    gh.issue_relabel(5)

    assert fixture_gh.argvs() == [argv]


CLOSE_DUPLICATE = ["issue", "close", "5", "--comment", "Dup.", "--duplicate-of", "4"]


def test_issue_close_as_completed_or_as_a_duplicate(fixture_gh):
    completed = ["issue", "close", "5", "--reason", "completed", "--comment", "Done."]
    fixture_gh.reply(completed)
    fixture_gh.reply(CLOSE_DUPLICATE)
    gh = real_gh(fixture_gh)

    gh.issue_close(5, reason="completed", comment="Done.")
    gh.issue_close(5, comment="Dup.", duplicate_of=4)

    assert fixture_gh.argvs() == [completed, CLOSE_DUPLICATE]


def test_issue_reopen_names_the_issue_alone(fixture_gh):
    reopen = ["issue", "reopen", "5"]
    fixture_gh.reply(reopen, "url\n")
    gh = real_gh(fixture_gh)

    assert gh.issue_reopen(5) is None
    assert fixture_gh.argvs() == [reopen]


def test_a_failed_write_passes_gh_s_stderr_through(fixture_gh):
    fixture_gh.reply(COMMENT, stderr="HTTP 502: Bad Gateway\nsecond line\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).issue_comment(5, "A comment.\n")
    assert failed.value.stderr == "HTTP 502: Bad Gateway\nsecond line\n"


LABEL_CREATE = ["label", "create", "bug", "--color", "d73a4a",
                "--description", "Something isn't working"]


def test_label_create_creates_a_missing_label_never_with_force(fixture_gh):
    fixture_gh.reply(LABEL_CREATE, "created\n")

    assert real_gh(fixture_gh).label_create("bug", "d73a4a", "Something isn't working") is None
    assert fixture_gh.argvs() == [LABEL_CREATE]


LABEL_UPSERT = ["label", "create", "review:major", "--force", "--color", "d93f0b",
                "--description", "Review finding filed at major severity"]


def test_label_upsert_creates_or_rewrites_the_label_with_force(fixture_gh):
    fixture_gh.reply(LABEL_UPSERT, "updated\n")

    assert real_gh(fixture_gh).label_upsert(
        "review:major", "d93f0b", "Review finding filed at major severity") is None
    assert fixture_gh.argvs() == [LABEL_UPSERT]


def labels_detail_argv(limit):
    return ["label", "list", "--limit", str(limit), "--json", "name,color,description",
            "--jq", '.[] | [.name, .color, (.description // "")] | @tsv']


def test_labels_detail_lists_each_label_s_name_colour_and_description(fixture_gh):
    fixture_gh.reply(labels_detail_argv(1000),
                     "orch:spec\t1d76db\tAutopilot flow: spec phase next\nbare\tededed\t\n")

    assert real_gh(fixture_gh).labels_detail(1000) == [
        ("orch:spec", "1d76db", "Autopilot flow: spec phase next"), ("bare", "ededed", "")]
    assert fixture_gh.argvs() == [labels_detail_argv(1000)]


# --- repo operations ---------------------------------------------------------


def default_branch_argv(repo):
    return ["repo", "view", repo, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name"]


def test_repo_default_branch_names_the_repo_in_the_argv(fixture_gh):
    fixture_gh.reply(default_branch_argv("acme/widgets"), "trunk\n")

    assert real_gh(fixture_gh).repo_default_branch("acme/widgets") == "trunk"
    assert fixture_gh.calls() == [
        ("fork/widgets", "github.com", default_branch_argv("acme/widgets"))]


LOCAL_DEFAULT = ["repo", "set-default", "--view"]


def test_repo_local_default_reads_the_first_line_gh_prints(fixture_gh):
    fixture_gh.reply(LOCAL_DEFAULT, "upstream/widgets\nsecond line\n")

    assert real_gh(fixture_gh).repo_local_default() == "upstream/widgets"
    assert fixture_gh.calls() == [("fork/widgets", "github.com", LOCAL_DEFAULT)]


def test_a_checkout_with_no_gh_default_repo_reads_as_none(fixture_gh):
    fixture_gh.reply(LOCAL_DEFAULT, stderr="no default repository has been set\n")

    assert real_gh(fixture_gh).repo_local_default() == ""


def auth_status_argv(host):
    return ["auth", "status", "--active", "--hostname", host]


def test_auth_status_asks_about_the_active_account_on_the_host(fixture_gh):
    fixture_gh.reply(auth_status_argv("ghe.example.com"), "Logged in to ghe.example.com\n")

    assert real_gh(fixture_gh).auth_status("ghe.example.com") is None
    assert fixture_gh.calls() == [
        ("fork/widgets", "github.com", auth_status_argv("ghe.example.com"))]


def test_a_failed_auth_status_passes_gh_s_report_through(fixture_gh):
    report = "X Failed to log in to github.com account octo\n- dial tcp: i/o timeout\n"
    fixture_gh.reply(auth_status_argv("github.com"), "github.com\n", stderr=report, exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).auth_status("github.com")
    assert (failed.value.stdout, failed.value.stderr) == ("github.com\n", report)


# --- the autopilot container's unpinned calls ----------------------------------

SETUP_GIT = ["auth", "setup-git"]
API_USER = ["api", "user"]
REPO_CLONE = ["repo", "clone", "owner/name", "/home/orch/repo"]


def test_the_credential_helper_setup_runs_unpinned_its_output_passed_through(fixture_gh, capfd):
    fixture_gh.reply(SETUP_GIT, "set up\n", stderr="a note\n")

    assert real_gh(fixture_gh, origin=None).auth_setup_git() is None
    assert (capfd.readouterr(), fixture_gh.calls()) == (("set up\n", "a note\n"),
                                                        [(None, None, SETUP_GIT)])


def test_a_failed_credential_helper_setup_raises_its_report_already_passed_through(
        fixture_gh, capfd):
    fixture_gh.reply(SETUP_GIT, stderr="no token\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh, origin=None).auth_setup_git()
    assert (failed.value.stderr, capfd.readouterr().err) == ("", "no token\n")


@pytest.mark.parametrize("answer, user", [
    ('{"login":"octo","id":4242}\n', ("octo", "4242")),
    ('{"login":"octo","id":null}\n', ("octo", "")),
    ("[1]\n", ("", "")),
], ids=["login-and-id", "null-id", "no-object"])
def test_the_token_owner_is_read_unpinned_as_its_login_and_id(fixture_gh, answer, user):
    fixture_gh.reply(API_USER, answer)

    assert real_gh(fixture_gh, origin=None).api_user() == user
    assert fixture_gh.calls() == [(None, None, API_USER)]


@pytest.mark.parametrize("answer", ["<html>\n", "[" * 100_000 + "\n"],
                         ids=["not-json", "nested-too-deep"])
def test_a_token_owner_answer_that_is_not_json_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(API_USER, answer)

    with pytest.raises(Unparsed):
        real_gh(fixture_gh, origin=None).api_user()


def test_the_clone_runs_unpinned_into_the_directory_its_output_passed_through(fixture_gh, capfd):
    fixture_gh.reply(REPO_CLONE, stderr="Cloning into '/home/orch/repo'...\n")

    assert real_gh(fixture_gh, origin=None).repo_clone("owner/name", "/home/orch/repo") is None
    assert (capfd.readouterr().err, fixture_gh.calls()) == (
        "Cloning into '/home/orch/repo'...\n", [(None, None, REPO_CLONE)])


def labels_argv(limit):
    return ["label", "list", "--limit", str(limit), "--json", "name", "--jq", ".[].name"]


def test_labels_lists_the_repo_s_label_names_up_to_the_limit(fixture_gh):
    fixture_gh.reply(labels_argv(1000), "needs triage\nReady-For-Agent\n")

    assert real_gh(fixture_gh).labels(1000) == ["needs triage", "Ready-For-Agent"]
    assert fixture_gh.calls() == [("fork/widgets", "github.com", labels_argv(1000))]


NEWEST_ISSUE = ["issue", "list", "--state", "all", "--limit", "1", "--json", "number", "--jq",
                ".[0].number // empty"]
PROBED_SUB_ISSUES = ["api", "repos/{owner}/{repo}/issues/41/sub_issues"]


def test_sub_issue_support_asks_the_endpoint_of_the_newest_issue(fixture_gh):
    fixture_gh.reply(NEWEST_ISSUE, "41\n")
    fixture_gh.reply(PROBED_SUB_ISSUES, "[]\n")

    assert real_gh(fixture_gh).sub_issues_supported() is True
    assert fixture_gh.calls() == [("fork/widgets", "github.com", NEWEST_ISSUE),
                                  ("fork/widgets", "github.com", PROBED_SUB_ISSUES)]


def test_an_endpoint_answering_404_has_no_sub_issue_support(fixture_gh):
    fixture_gh.reply(NEWEST_ISSUE, "41\n")
    fixture_gh.reply(PROBED_SUB_ISSUES, stderr="gh: Not Found (HTTP 404)\n", exit=1)

    assert real_gh(fixture_gh).sub_issues_supported() is False


def test_a_repo_with_no_issue_cannot_be_probed_for_sub_issue_support(fixture_gh):
    fixture_gh.reply(NEWEST_ISSUE, "")

    assert real_gh(fixture_gh).sub_issues_supported() is None
    assert fixture_gh.calls() == [("fork/widgets", "github.com", NEWEST_ISSUE)]


def test_a_sub_issue_probe_failing_any_other_way_passes_gh_s_stderr_through(fixture_gh):
    fixture_gh.reply(NEWEST_ISSUE, "41\n")
    fixture_gh.reply(PROBED_SUB_ISSUES, "", stderr="HTTP 502: Bad Gateway\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).sub_issues_supported()
    assert failed.value.stderr == "HTTP 502: Bad Gateway\n"


# --- PR operations -----------------------------------------------------------


def prs_open_argv(head, *base, limit="1000"):
    return ["pr", "list", "--head", head, *base, "--state", "open", "--limit", limit,
            "--json", "number,isDraft,isCrossRepository",
            "--jq", ".[] | [.number, .isDraft, .isCrossRepository] | tojson"]


def test_prs_open_lists_each_open_pr_from_the_head_with_its_draft_and_fork_flags_unfiltered(
        fixture_gh):
    fixture_gh.reply(prs_open_argv("topic"), "[12,false,true]\n\n[4,true,false]\n")
    fixture_gh.reply(prs_open_argv("topic", "--base", "main"), "[4,true,false]\n")
    fixture_gh.reply(prs_open_argv("none"), "")
    gh = real_gh(fixture_gh)

    draft = ListedPr(number=4, draft=True, cross_repository=False)
    assert gh.prs_open("topic") == [
        ListedPr(number=12, draft=False, cross_repository=True), draft]
    assert gh.prs_open("topic", "main") == [draft]
    assert gh.prs_open("none") == []


def test_an_open_prs_line_whose_draft_flag_is_a_string_is_unparsed(fixture_gh):
    fixture_gh.reply(prs_open_argv("topic"), '[4,false,false]\n[12,"true",false]\n')

    assert_listing_unparsed(lambda: real_gh(fixture_gh).prs_open("topic"))


@pytest.mark.parametrize("line", [
    "[12,true]", "[12,null,false]", '[12,false,"true"]',
], ids=["short", "draft flag null", "fork flag a string"])
def test_a_line_that_is_no_open_pr_of_a_branch_is_unparsed(line):
    assert_listing_unparsed(lambda: json_rows(
        '[4,false,false]\n%s\n' % line, LISTED_PR_LISTING.row))


def prs_merged_argv(head, base, limit="1000"):
    return ["pr", "list", "--head", head, "--base", base, "--state", "merged",
            "--limit", limit, "--json", "number,headRefOid,isCrossRepository",
            "--jq", '.[] | [.number, (.headRefOid // ""), .isCrossRepository] | tojson']


def test_prs_merged_lists_each_merged_pr_from_the_head_into_the_base_unfiltered(fixture_gh):
    fixture_gh.reply(prs_merged_argv("quick/12-foo", "main"),
                     '[61,"abc123",true]\n[62,"",false]\n')
    fixture_gh.reply(prs_merged_argv("none", "main"), "")
    gh = real_gh(fixture_gh)

    assert gh.prs_merged("quick/12-foo", "main") == [
        MergedPrHead(61, "abc123", True), MergedPrHead(62, "", False)]
    assert gh.prs_merged("none", "main") == []


def test_a_merged_prs_line_whose_head_is_null_is_unparsed(fixture_gh):
    fixture_gh.reply(prs_merged_argv("topic", "main"),
                     '[62,"def456",false]\n[61,null,false]\n')

    assert_listing_unparsed(lambda: real_gh(fixture_gh).prs_merged("topic", "main"))


@pytest.mark.parametrize("line", [
    '[61,"abc123"]', '[-1,"abc123",false]',
], ids=["short", "number negative"])
def test_a_line_that_is_no_merged_pr_of_a_branch_is_unparsed(line):
    assert_listing_unparsed(lambda: json_rows(
        '[62,"def456",false]\n%s\n' % line, MERGED_PR_HEAD_LISTING.row))


def prs_merged_created_argv(head, base, limit="1000"):
    return ["pr", "list", "--head", head, "--base", base, "--state", "merged",
            "--limit", limit, "--json", "number,createdAt,isCrossRepository",
            "--jq", ".[] | [.number, .createdAt, .isCrossRepository] | tojson"]


def test_prs_merged_created_lists_each_merged_pr_from_the_head_into_the_base_unfiltered(
        fixture_gh):
    fixture_gh.reply(prs_merged_created_argv("uat", "main"),
                     '[61,"2026-03-02T00:00:00Z",true]\n[58,"2026-03-01T00:00:00Z",false]\n')
    fixture_gh.reply(prs_merged_created_argv("none", "main"), "")
    gh = real_gh(fixture_gh)

    assert gh.prs_merged_created("uat", "main") == [
        MergedPrCreated(61, "2026-03-02T00:00:00Z", True),
        MergedPrCreated(58, "2026-03-01T00:00:00Z", False)]
    assert gh.prs_merged_created("none", "main") == []


def test_a_merged_created_line_whose_flag_is_a_string_is_unparsed(fixture_gh):
    fixture_gh.reply(prs_merged_created_argv("uat", "main"),
                     '[62,"2026-03-01T00:00:00Z",false]\n[61,"2026-03-02T00:00:00Z","false"]\n')

    assert_listing_unparsed(lambda: real_gh(fixture_gh).prs_merged_created("uat", "main"))


@pytest.mark.parametrize("line", [
    '[61,"2026-03-02T00:00:00Z"]', '[61,null,false]',
], ids=["short", "creation time null"])
def test_a_line_that_is_no_merged_pr_with_its_creation_time_is_unparsed(line):
    assert_listing_unparsed(lambda: json_rows(
        '[62,"2026-03-01T00:00:00Z",false]\n%s\n' % line, MERGED_PR_CREATED_LISTING.row))


PR_BODY = ["pr", "view", "4", "--json", "body", "--jq", ".body"]


def test_pr_body_keeps_carriage_returns_and_drops_only_gh_s_newline(fixture_gh):
    fixture_gh.reply(PR_BODY, "Body\r\nline\n\n")

    assert real_gh(fixture_gh).pr_body(4) == "Body\r\nline\n"


PR_COMMENTS = ["pr", "view", "4", "--json", "comments"]


def test_pr_comments_are_gh_s_raw_comment_objects(fixture_gh):
    comment = {"author": {"login": "ann"}, "authorAssociation": "OWNER",
               "createdAt": "2026-01-01T00:00:00Z", "body": "Hi", "url": "u"}
    fixture_gh.reply(PR_COMMENTS, '{"comments": [%s]}\n' % json.dumps(comment))

    assert real_gh(fixture_gh).pr_comments(4) == [comment]


PR_CREATE_TAIL = ["--base", "main", "--head", "topic", "--title", "T", "--body-file", "-"]


def test_pr_create_opens_a_draft_carrying_each_label_and_answers_the_number(fixture_gh):
    fixture_gh.reply(["pr", "create", "--draft", "--label", "bug", "--label", "ready",
                      *PR_CREATE_TAIL],
                     "Creating pull request\nhttps://github.com/fork/widgets/pull/17\n")
    fixture_gh.reply(["pr", "create", *PR_CREATE_TAIL], "https://github.com/fork/widgets/pull/18\n")
    gh = real_gh(fixture_gh)

    assert gh.pr_create("main", "topic", "T", "Body.\n", draft=True, labels=["bug", "ready"]) == 17
    assert gh.pr_create("main", "topic", "T", "Body.\n") == 18


def test_a_pr_create_that_prints_no_pr_url_fails(fixture_gh):
    fixture_gh.reply(["pr", "create", *PR_CREATE_TAIL],
                     "https://github.com/fork/widgets/issues/17\n")

    with pytest.raises(Unparsed) as failed:
        real_gh(fixture_gh).pr_create("main", "topic", "T", "Body.\n")
    assert failed.value.stderr == (
        "gh pr create printed no PR URL: https://github.com/fork/widgets/issues/17\n")


def test_a_pr_create_carrying_a_label_is_a_compound_write_given_up_at_once(fixture_gh):
    labelled = ["pr", "create", "--label", "bug", *PR_CREATE_TAIL]
    bare = ["pr", "create", *PR_CREATE_TAIL]
    fixture_gh.reply(labelled, stderr=SECONDARY + "\n", exit=1)
    fixture_gh.reply(bare, stderr=SECONDARY + "\n", exit=1,
                     then=[("https://github.com/fork/widgets/pull/18\n", "", 0)])
    fixture_gh.reply(RATE_LIMIT, pools(0, 5))
    sleeps = []
    gh = real_gh(fixture_gh, sleeps=sleeps)

    with pytest.raises(GhFailed) as failed:
        gh.pr_create("main", "topic", "T", "Body.\n", labels=["bug"])
    assert gh.pr_create("main", "topic", "T", "Body.\n") == 18

    assert failed.value.stderr.startswith("orch: GitHub API rate limit reached")
    assert fixture_gh.inputs() == [(labelled, b"Body.\n"), (RATE_LIMIT, b""),
                                   (bare, b"Body.\n"), (bare, b"Body.\n")]
    assert sleeps == [60.0]


def test_pr_labels_lists_each_label_name(fixture_gh):
    fixture_gh.reply(["pr", "view", "4", "--json", "labels", "--jq", ".labels[].name"],
                     "bug\nNeeds Human\n")
    fixture_gh.reply(["pr", "view", "5", "--json", "labels", "--jq", ".labels[].name"], "")
    gh = real_gh(fixture_gh)

    assert gh.pr_labels(4) == ["bug", "Needs Human"]
    assert gh.pr_labels(5) == []


def refs_argv(number):
    return ["pr", "view", str(number), "--json", "headRefOid,headRefName,baseRefName",
            "--jq", '(.headRefOid // ""), (.headRefName // ""), (.baseRefName // "")']


def test_pr_refs_reads_the_head_sha_head_branch_and_base_each_empty_where_unset(fixture_gh):
    fixture_gh.reply(refs_argv(4), "abc123\ntopic\nmain\n")
    fixture_gh.reply(refs_argv(5), "\ntopic\n\n")
    gh = real_gh(fixture_gh)

    assert gh.pr_refs(4) == ("abc123", "topic", "main")
    assert gh.pr_refs(5) == ("", "topic", "")


def url_head_argv(number):
    return ["pr", "view", str(number), "--json", "url,headRefOid",
            "--jq", '(.url // ""), (.headRefOid // "")']


def test_pr_url_head_reads_the_url_then_the_head_sha_each_empty_where_unset(fixture_gh):
    fixture_gh.reply(url_head_argv(57), "https://github.com/acme/widgets/pull/57\nbbbb\n")
    fixture_gh.reply(url_head_argv(58), "\n\n")
    gh = real_gh(fixture_gh)

    assert gh.pr_url_head(57) == ("https://github.com/acme/widgets/pull/57", "bbbb")
    assert gh.pr_url_head(58) == ("", "")


def state_draft_argv(number):
    return ["pr", "view", str(number), "--json", "state,isDraft", "--jq", ".state, .isDraft"]


def test_pr_state_draft_reads_the_state_and_whether_it_is_a_draft(fixture_gh):
    fixture_gh.reply(state_draft_argv(4), "OPEN\ntrue\n")
    fixture_gh.reply(state_draft_argv(5), "MERGED\nfalse\n")
    fixture_gh.reply(state_draft_argv(6), "CLOSED\nnull\n")
    fixture_gh.reply(state_draft_argv(7), "OPEN\n")
    gh = real_gh(fixture_gh)

    assert gh.pr_state_draft(4) == ("OPEN", True)
    assert gh.pr_state_draft(5) == ("MERGED", False)
    assert gh.pr_state_draft(6) == ("CLOSED", False)
    assert gh.pr_state_draft(7) == ("OPEN", False)


def state_refs_argv(number):
    return ["pr", "view", str(number),
            "--json", "state,isDraft,headRefOid,headRefName,baseRefName",
            "--jq", '.state, .isDraft, (.headRefOid // ""), (.headRefName // ""),'
                    ' (.baseRefName // "")']


@pytest.mark.parametrize("answer, record", [
    ("OPEN\ntrue\nabc123\ntopic\nmain\n",
     PrStateRefs(state="OPEN", draft=True, head_oid="abc123", head="topic", base="main")),
    ("MERGED\nfalse\nabc123\ntopic\nuat\n",
     PrStateRefs(state="MERGED", draft=False, head_oid="abc123", head="topic", base="uat")),
    ("CLOSED\nnull\n\ntopic\n\n",
     PrStateRefs(state="CLOSED", draft=False, head_oid="", head="topic", base="")),
], ids=["open draft", "merged", "closed, draft null, head SHA and base unset"])
def test_pr_state_refs_reads_the_state_the_draft_flag_and_the_refs_in_one_call(
        fixture_gh, answer, record):
    fixture_gh.reply(state_refs_argv(4), answer)

    assert real_gh(fixture_gh).pr_state_refs(4) == record


def test_pr_diff_is_the_diff_as_gh_prints_it(fixture_gh):
    fixture_gh.reply(["pr", "diff", "4"], "diff --git a/x b/x\r\n+y\n\n")

    assert real_gh(fixture_gh).pr_diff(4) == "diff --git a/x b/x\r\n+y\n\n"


# Each row also pins the bytes the write sends on gh's standard input, CRLF and
# trailing blank lines unchanged.
@pytest.mark.parametrize("call, write, sent", [
    (lambda gh: gh.pr_ready(4), ["pr", "ready", "4"], b""),
    (lambda gh: gh.pr_draft(4), ["pr", "ready", "4", "--undo"], b""),
    (lambda gh: gh.pr_comment(4, "## Body\r\n\ntext\n\n"),
     ["pr", "comment", "4", "--body-file", "-"], b"## Body\r\n\ntext\n\n"),
    (lambda gh: gh.pr_comment_edit("https://github.com/o/r/pull/4#issuecomment-912",
                                   "## Body\r\n\ntext\n\n"),
     ["api", "--method", "PATCH", "repos/{owner}/{repo}/issues/comments/912", "-F", "body=@-"],
     b"## Body\r\n\ntext\n\n"),
    (lambda gh: gh.pr_body_edit(4, "## Body\r\n\ntext\n\n"),
     ["pr", "edit", "4", "--body-file", "-"], b"## Body\r\n\ntext\n\n"),
    (lambda gh: gh.pr_title_edit(4, "A title"), ["pr", "edit", "4", "--title", "A title"], b""),
    (lambda gh: gh.pr_label_add(4, "Needs Human"),
     ["pr", "edit", "4", "--add-label", "Needs Human"], b""),
    (lambda gh: gh.pr_label_remove(4, "Needs Human"),
     ["pr", "edit", "4", "--remove-label", "Needs Human"], b""),
], ids=["ready", "draft", "comment", "comment-edit", "body-edit", "title-edit", "label-add",
        "label-remove"])
def test_a_pr_write_hands_gh_its_one_argv_and_answers_nothing(fixture_gh, call, write, sent):
    fixture_gh.reply(write, "https://github.com/fork/widgets/pull/4\n")

    assert call(real_gh(fixture_gh)) is None
    assert fixture_gh.inputs() == [(write, sent)]


def open_bodies_argv(limit="1000"):
    return ["pr", "list", "--state", "open", "--limit", limit,
            "--json", "number,body,isCrossRepository",
            "--jq", '.[] | [.number, (.body // ""), .isCrossRepository] | tojson']


def open_bodies(fixture_gh, answer):
    """prs_open_bodies, gh answering <answer>."""
    fixture_gh.reply(open_bodies_argv(), answer)
    return real_gh(fixture_gh).prs_open_bodies()


def test_prs_open_bodies_lists_every_open_pr_its_body_decoded_unfiltered(fixture_gh):
    assert open_bodies(fixture_gh, '[12,"Refs #3\\r\\n\\nBody",true]\n\n[4,"",false]\n') == [
        OpenPrBody(12, "Refs #3\r\n\nBody", True), OpenPrBody(4, "", False)]


def test_an_open_pr_body_comes_back_with_its_trailing_newlines_gone(fixture_gh):
    assert open_bodies(fixture_gh, '[12,"Body\\n\\n",false]\n') == [
        OpenPrBody(12, "Body", False)]


def test_an_open_pr_numbered_0_comes_back_as_an_open_pr_body(fixture_gh):
    assert open_bodies(fixture_gh, '[0,"Refs #3",false]\n') == [OpenPrBody(0, "Refs #3", False)]


def test_an_open_bodies_line_whose_body_is_a_list_is_unparsed(fixture_gh):
    assert_listing_unparsed(lambda: open_bodies(fixture_gh, '[4,"",false]\n[12,["x"],false]\n'))


@pytest.mark.parametrize("line", [
    '[12,"x"]', '[true,"x",false]',
], ids=["short", "number a boolean"])
def test_a_line_that_is_no_open_pr_with_its_body_is_unparsed(line):
    assert_listing_unparsed(lambda: json_rows(
        '[4,"",false]\n%s\n' % line, OPEN_PR_BODY_LISTING.row))


def open_mergeability_argv(limit="1000"):
    return ["pr", "list", "--state", "open", "--limit", limit,
            "--json", "number,headRefName,baseRefName,headRefOid,mergeable,labels,"
                      "statusCheckRollup,isDraft,isCrossRepository",
            "--jq", ".[] | [.number, .headRefName, .baseRefName, .headRefOid, .mergeable,"
                    " [.labels[].name], [.statusCheckRollup[]? | .conclusion // .state],"
                    " .isDraft, .isCrossRepository] | tojson"]


OPEN_HEAD = "b" * 40


def open_mergeability_line(number=4, mergeable="UNKNOWN", labels=(), states=(), draft=False,
                           fork=False):
    """One PR as open_mergeability_argv's jq prints it."""
    return json.dumps([number, "orch/5-y", "main", OPEN_HEAD, mergeable, list(labels), list(states),
                       draft, fork]) + "\n"


def test_prs_open_mergeability_lists_every_open_pr_s_refs_mergeability_labels_and_draft_flag(
        fixture_gh):
    fixture_gh.reply(open_mergeability_argv(),
                     open_mergeability_line(12, "CONFLICTING", fork=True)
                     + open_mergeability_line(4, labels=["orch:merge"], draft=True))

    assert real_gh(fixture_gh).prs_open_mergeability() == [
        OpenPr(12, "orch/5-y", "main", OPEN_HEAD, "CONFLICTING", [], (), False, True),
        OpenPr(4, "orch/5-y", "main", OPEN_HEAD, "UNKNOWN", ["orch:merge"], (), True, False)]


def test_prs_open_mergeability_puts_each_check_in_the_bucket_gh_pr_checks_gives_it(fixture_gh):
    # A check run still going has no conclusion.
    fixture_gh.reply(open_mergeability_argv(), open_mergeability_line(
        states=["SUCCESS", "SKIPPED", "FAILURE", "ERROR", "CANCELLED", "", "PENDING"]))

    [listed] = real_gh(fixture_gh).prs_open_mergeability()
    assert listed.buckets == ("pass", "skipping", "fail", "fail", "cancel", "pending", "pending")


def test_an_open_mergeability_line_whose_flag_is_a_string_is_unparsed(fixture_gh):
    fixture_gh.reply(open_mergeability_argv(),
                     open_mergeability_line() + open_mergeability_line(12, fork="false"))

    assert_listing_unparsed(lambda: real_gh(fixture_gh).prs_open_mergeability())


def test_a_short_line_is_no_open_pr_with_its_mergeability():
    assert_listing_unparsed(lambda: json_rows(
        open_mergeability_line() + '[12,"orch/3-x",[],false]\n', OPEN_PR_LISTING.row))


MERGED_CLOSING_JQ = ('.[] | [.number, .headRefName, (.mergedAt // ""),'
                     ' [.closingIssuesReferences[]'
                     ' | [.number, .repository.owner.login, .repository.name]],'
                     ' .isCrossRepository, (.mergeCommit.oid // "")] | tojson')


MERGED_CLOSING_SINCE = "2026-03-01T00:00:00Z"
# The closing references a merged-PR read's --jq answers for a PR closing the
# Repo's own #5, and its #5 and #7.
OWN_5 = '[[5,"fork","widgets"]]'
OWN_5_AND_7 = '[[5,"fork","widgets"],[7,"fork","widgets"]]'


def merged_closing_argv(limit="1000"):
    return ["pr", "list", "--base", "main", "--state", "merged",
            "--search", "merged:>=%s sort:created-desc" % MERGED_CLOSING_SINCE,
            "--limit", limit,
            "--json", "number,headRefName,mergedAt,closingIssuesReferences,isCrossRepository,"
                      "mergeCommit",
            "--jq", MERGED_CLOSING_JQ]


def merged_closing(fixture_gh, answer):
    """prs_merged_closing into main since MERGED_CLOSING_SINCE, gh
    answering <answer>."""
    fixture_gh.reply(merged_closing_argv(), answer)
    return real_gh(fixture_gh).prs_merged_closing("main", MERGED_CLOSING_SINCE)


def test_prs_merged_closing_lists_the_prs_merged_into_the_base_since_a_time(fixture_gh):
    answer = ('[9,"orch/5-x","2026-03-02T00:00:00Z",%s,false,"abc123"]\n' % OWN_5_AND_7
              + '[8,"quick/6-y","2026-03-01T00:00:00Z",[],true,"abc123"]\n')
    assert merged_closing(fixture_gh, answer) == [
        MergedPr(9, "orch/5-x", "2026-03-02T00:00:00Z", (5, 7), False, "abc123"),
        MergedPr(8, "quick/6-y", "2026-03-01T00:00:00Z", (), True, "abc123"),
    ]


def test_prs_merged_closing_reads_a_merge_time_github_sends_as_null_as_empty(fixture_gh):
    assert merged_closing(fixture_gh, '[9,"orch/5-x","",%s,false,"abc123"]\n' % OWN_5) == [
        MergedPr(9, "orch/5-x", "", (5,), False, "abc123")]


def test_a_merged_closing_line_whose_closing_issues_are_not_a_list_is_unparsed(fixture_gh):
    assert_listing_unparsed(lambda: merged_closing(
        fixture_gh, '[8,"quick/6-y","2026-03-01T00:00:00Z",[],false,"abc123"]\n'
                    '[9,"orch/5-x","2026-03-02T00:00:00Z",5,false,"abc123"]\n'))


@pytest.mark.parametrize("line", [
    '[9,"orch/5-x","2026-03-02T00:00:00Z",%s]' % OWN_5_AND_7,
    '[9,"orch/5-x","2026-03-02T00:00:00Z",[["7","fork","widgets"]],false,"abc123"]',
], ids=["short", "closing issue a string"])
def test_a_line_that_is_no_merged_pr_with_its_closing_issues_is_unparsed(line):
    assert_listing_unparsed(lambda: json_rows(
        '[8,"quick/6-y","2026-03-01T00:00:00Z",[],false,"abc123"]\n%s\n' % line,
        MERGED_PR_LISTING.row))


MERGED_ONE_ARGV = ["pr", "view", "9",
                   "--json", "number,headRefName,baseRefName,mergedAt,closingIssuesReferences,"
                             "isCrossRepository,mergeCommit",
                   "--jq", '[.number, .headRefName, .baseRefName, (.mergedAt // ""),'
                           ' [.closingIssuesReferences[]'
                           ' | [.number, .repository.owner.login, .repository.name]],'
                           ' .isCrossRepository, (.mergeCommit.oid // "")] | tojson']


def merged_one(fixture_gh, answer):
    """pr_merged_closing of PR #9 into main, gh answering <answer>."""
    fixture_gh.reply(MERGED_ONE_ARGV, answer)
    return real_gh(fixture_gh).pr_merged_closing(9, "main")


def test_pr_merged_closing_reads_one_pr_merged_into_the_base(fixture_gh):
    answer = '[9,"orch/5-x","main","2026-03-02T00:00:00Z",%s,true,"abc123"]\n' % OWN_5_AND_7
    assert merged_one(fixture_gh, answer) == [
        MergedPr(9, "orch/5-x", "2026-03-02T00:00:00Z", (5, 7), True, "abc123")]


@pytest.mark.parametrize("answer", [
    '[9,"orch/5-x","release","2026-03-02T00:00:00Z",%s,false,"abc123"]\n' % OWN_5,
    '[9,"orch/5-x","main","",%s,false,"abc123"]\n' % OWN_5,
], ids=["another-base", "empty-merge-time"])
def test_a_pr_not_merged_into_the_base_is_no_merged_pr(fixture_gh, answer):
    assert merged_one(fixture_gh, answer) == []


@pytest.mark.parametrize("answer", [
    "",
    '[9,"orch/5-x","main","2026-03-02T00:00:00Z",%s,false,"abc123"]\n' % OWN_5
    + '[9,"orch/5-x","main","2026-03-02T00:00:00Z",%s,false,"abc123"]\n' % OWN_5,
    '[9,"orch/5-x",null,"2026-03-02T00:00:00Z",%s,false,"abc123"]\n' % OWN_5,
    '[9,"orch/5-x","main","2026-03-02T00:00:00Z",%s,"false","abc123"]\n' % OWN_5,
], ids=["empty", "two lines", "base null", "flag a string"])
def test_a_merged_one_answer_that_does_not_parse_is_unparsed(fixture_gh, answer):
    assert_listing_unparsed(lambda: merged_one(fixture_gh, answer))


# Each merged-PR read of a PR's closing issues: its argv, its read, and the
# answer its --jq gives for PR #9, %s the closing references.
MERGED_CLOSING_READS = pytest.mark.parametrize("argv, read, answer", [
    (merged_closing_argv(), lambda gh: gh.prs_merged_closing("main", MERGED_CLOSING_SINCE),
     '[9,"orch/5-x","2026-03-02T00:00:00Z",%s,false,"abc123"]\n'),
    (MERGED_ONE_ARGV, lambda gh: gh.pr_merged_closing(9, "main"),
     '[9,"orch/5-x","main","2026-03-02T00:00:00Z",%s,false,"abc123"]\n'),
], ids=["listing", "one PR"])


@MERGED_CLOSING_READS
@pytest.mark.parametrize("references, closing", [
    ('[[40,"other-owner","other-repo"],[5,"fork","widgets"]]', (5,)),
    ('[[40,"other-owner","widgets"]]', ()),
], ids=["beside the Repo's own", "alone"])
def test_a_merged_pr_s_closing_issue_of_another_repository_is_left_out_silently(
        fixture_gh, capsys, argv, read, answer, references, closing):
    fixture_gh.reply(argv, answer % references)
    fixture_gh.reply(REPO_NAME, "fork/widgets\n")

    assert [pr.closing for pr in read(real_gh(fixture_gh))] == [closing]
    assert capsys.readouterr().err == ""


@MERGED_CLOSING_READS
def test_a_closing_issue_under_another_letter_case_of_the_repo_s_name_stays_in_one_request(
        fixture_gh, argv, read, answer):
    fixture_gh.reply(argv, answer % '[[5,"Fork","Widgets"]]')

    assert [pr.closing for pr in read(real_gh(fixture_gh))] == [(5,)]
    assert fixture_gh.argvs() == [argv]


@MERGED_CLOSING_READS
def test_a_repo_pinned_under_its_old_name_reads_its_name_once_and_keeps_its_closing_issues(
        fixture_gh, argv, read, answer):
    fixture_gh.reply(argv, answer % '[[5,"Fork","Gadgets"],[7,"Fork","Gadgets"]]')
    fixture_gh.reply(REPO_NAME, "fork/gadgets\n")
    gh = real_gh(fixture_gh)

    assert [pr.closing for pr in read(gh)] == [(5, 7)]
    assert [pr.closing for pr in read(gh)] == [(5, 7)]
    assert fixture_gh.argvs() == [argv, REPO_NAME, argv]


@MERGED_CLOSING_READS
@pytest.mark.parametrize("missing", ["null", '""'], ids=["null", "empty"])
@pytest.mark.parametrize("reference", [
    "[40,{0},{0}]", '[40,{0},"widgets"]', '[40,"fork",{0}]',
], ids=["no repository", "no owner login", "no repository name"])
def test_a_closing_issue_of_no_known_repository_is_unparsed(
        fixture_gh, argv, read, answer, reference, missing):
    fixture_gh.reply(argv, answer % ("[%s]" % reference.format(missing)))

    with pytest.raises(Unparsed) as failed:
        read(real_gh(fixture_gh))
    assert failed.value.stderr == LISTING_UNPARSED


@MERGED_CLOSING_READS
@pytest.mark.parametrize("name_reply, reason", [
    ({"stderr": "gh: Not Found (HTTP 404)\n", "exit": 1}, "gh: Not Found (HTTP 404)\n"),
    ({"stdout": "null\n"}, "gh answered a repo name that is no owner/name: null"),
], ids=["failed", "no owner/name"])
def test_a_merged_pr_read_that_cannot_learn_the_repo_s_name_fails(
        fixture_gh, argv, read, answer, name_reply, reason):
    fixture_gh.reply(argv, answer % '[[40,"other-owner","other-repo"]]')
    fixture_gh.reply(REPO_NAME, **name_reply)

    with pytest.raises(GhFailed) as failed:
        read(real_gh(fixture_gh))
    assert failed.value.stderr == reason


def merged_bodies_argv(base, since="", limit="1000"):
    search = ["--search", "merged:>=%s sort:created-desc" % since] if since else []
    return ["pr", "list", "--base", base, "--state", "merged", *search, "--limit", limit,
            "--json", "body", "--jq", '.[] | (.body // "") | tojson']


def test_prs_merged_bodies_is_every_merged_pr_s_body_each_ending_in_a_newline(fixture_gh):
    fixture_gh.reply(merged_bodies_argv("next"),
                     '"Closes #3\\n\\nOne."\n""\n"Refs #4\\r\\n"\n')

    assert real_gh(fixture_gh).prs_merged_bodies("next", "") == (
        "Closes #3\n\nOne.\n\nRefs #4\r\n\n")


def test_prs_merged_bodies_since_a_time_searches_the_prs_merged_at_or_after_it(fixture_gh):
    fixture_gh.reply(merged_bodies_argv("next", "2026-03-01T00:00:00Z"), '"Refs #4"\n')

    assert real_gh(fixture_gh).prs_merged_bodies("next", "2026-03-01T00:00:00Z") == "Refs #4\n"


@pytest.mark.parametrize("line", ["Refs #5", "null", "5", '["Refs #5"]'],
                         ids=["not json", "null", "number", "list"])
def test_a_merged_bodies_line_that_is_no_json_string_is_unparsed(fixture_gh, line):
    fixture_gh.reply(merged_bodies_argv("next"), '"Refs #4"\n%s\n' % line)

    assert_listing_unparsed(lambda: real_gh(fixture_gh).prs_merged_bodies("next", ""))


# Each PR listing's call, its argv under a limit, one line of its answer and
# the name its limit warning gives it.
PLAIN_PR_LISTINGS = [
    pytest.param(lambda gh: gh.prs_open("topic"),
                 lambda limit: prs_open_argv("topic", limit=limit),
                 "[4,false,false]\n", "the open PRs from topic", id="open"),
    pytest.param(lambda gh: gh.prs_open("topic", "main"),
                 lambda limit: prs_open_argv("topic", "--base", "main", limit=limit),
                 "[4,false,true]\n", "the open PRs from topic into main",
                 id="open into a base"),
    pytest.param(lambda gh: gh.prs_open_bodies(), open_bodies_argv,
                 '[4,"",false]\n', "the open PRs", id="open bodies"),
    pytest.param(lambda gh: gh.prs_open_mergeability(), open_mergeability_argv,
                 open_mergeability_line(), "the open PRs", id="open mergeability"),
    pytest.param(lambda gh: gh.prs_merged("topic", "main"),
                 lambda limit: prs_merged_argv("topic", "main", limit),
                 '[4,"abc123",true]\n', "the merged PRs from topic into main", id="merged"),
    pytest.param(lambda gh: gh.prs_merged_created("topic", "main"),
                 lambda limit: prs_merged_created_argv("topic", "main", limit),
                 '[4,"2026-03-02T00:00:00Z",true]\n', "the merged PRs from topic into main",
                 id="merged created"),
    pytest.param(lambda gh: gh.prs_merged_bodies("main", "").splitlines(),
                 lambda limit: merged_bodies_argv("main", limit=limit),
                 '"Refs #4"\n', "the PRs merged into main", id="merged bodies"),
]
SEARCH_PR_LISTINGS = [
    pytest.param(lambda gh: gh.prs_merged_closing("main", MERGED_CLOSING_SINCE),
                 merged_closing_argv,
                 '[4,"topic","2026-03-02T00:00:00Z",[],false,"abc123"]\n',
                 "the PRs merged into main since 2026-03-01T00:00:00Z", id="merged closing"),
    pytest.param(lambda gh: gh.prs_merged_bodies("main", MERGED_CLOSING_SINCE).splitlines(),
                 lambda limit: merged_bodies_argv("main", MERGED_CLOSING_SINCE, limit),
                 '"Refs #4"\n', "the PRs merged into main since 2026-03-01T00:00:00Z",
                 id="merged bodies since"),
]


@pytest.mark.parametrize("call, argv, line, name", PLAIN_PR_LISTINGS + SEARCH_PR_LISTINGS)
def test_a_pr_listing_warns_only_once_it_reaches_the_issue_list_limit(
        fixture_gh, capsys, call, argv, line, name):
    gh = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="2")

    fixture_gh.reply(argv("2"), line)
    assert (len(call(gh)), capsys.readouterr().err) == (1, "")
    fixture_gh.reply(argv("2"), line * 2)
    assert (len(call(gh)), capsys.readouterr().err) == (2, PR_LIMIT_WARNING % (name, 2))


@pytest.mark.parametrize("call, argv, line, name", SEARCH_PR_LISTINGS)
def test_a_pr_search_under_a_limit_past_github_s_search_cap_warns_at_the_cap(
        fixture_gh, capsys, call, argv, line, name):
    fixture_gh.reply(argv("5000"), line * 1000)

    rows = call(real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="5000"))
    assert (len(rows), capsys.readouterr().err) == (1000, PR_LIMIT_WARNING % (name, 1000))


@pytest.mark.parametrize("call, argv, line, name", PLAIN_PR_LISTINGS)
def test_a_pr_listing_that_is_no_search_does_not_warn_at_github_s_search_cap(
        fixture_gh, capsys, call, argv, line, name):
    fixture_gh.reply(argv("5000"), line * 1000)

    rows = call(real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="5000"))
    assert (len(rows), capsys.readouterr().err) == (1000, "")


def test_issue_created_at_is_the_creation_time_gh_answers(fixture_gh):
    fixture_gh.reply(["issue", "view", "5", "--json", "createdAt", "--jq", ".createdAt"],
                     "2026-03-01T12:00:00Z\n")

    assert real_gh(fixture_gh).issue_created_at(5) == "2026-03-01T12:00:00Z"


def checks_argv(number, *required):
    return ["pr", "checks", str(number), *required, "--json", "bucket,name,link"]


RUNS = "https://github.com/acme/widgets/actions/runs"


def test_pr_checks_reads_the_required_or_every_check_each_bucket_name_and_link(fixture_gh):
    fixture_gh.reply(checks_argv(4, "--required"),
                     '[{"bucket":"fail","name":"build","link":"%s/4242/job/77"}]\n' % RUNS)
    fixture_gh.reply(checks_argv(4),
                     '[{"bucket":"pass","name":"lint","link":null},'
                     '{"bucket":"pending","name":"test","link":"%s/1/job/1"}]\n' % RUNS)
    gh = real_gh(fixture_gh)

    assert gh.pr_checks(4, "required") == [Check("fail", "build", RUNS + "/4242/job/77")]
    assert gh.pr_checks(4, "all") == [Check("pass", "lint", ""),
                                      Check("pending", "test", RUNS + "/1/job/1")]


@pytest.mark.parametrize("answer, checks", [
    ('[{"bucket":"pending","name":"build","link":""}]\n', [Check("pending", "build", "")]),
    ("[]\n", [Check("pending", "", "")]),
    ("not json\n", [Check("pending", "", "")]),
], ids=["readable", "empty", "unreadable"])
def test_pr_checks_exiting_8_for_pending_checks_is_read_as_an_answer(fixture_gh, answer, checks):
    fixture_gh.reply(checks_argv(4), answer, exit=8)

    assert real_gh(fixture_gh).pr_checks(4, "all") == checks


@pytest.mark.parametrize("stderr, reported", [
    ("no checks reported on the 'topic' branch\n", "no checks reported on the 'topic' branch\n"),
    ("no required checks reported on the 'topic' branch\n",
     "no required checks reported on the 'topic' branch\n"),
    ("\n", ""),
], ids=["no-checks", "no-required-checks", "empty-list"])
def test_pr_checks_with_none_reported_answers_none(fixture_gh, stderr, reported):
    fixture_gh.reply(checks_argv(4, "--required"), stderr=stderr, exit=0 if stderr == "\n" else 1)

    checks = real_gh(fixture_gh).pr_checks(4, "required")
    assert checks == []
    assert checks.reported == reported


def test_pr_checks_whose_answer_does_not_parse_fail(fixture_gh):
    fixture_gh.reply(checks_argv(4), "<html>\n")

    with pytest.raises(Unparsed) as failed:
        real_gh(fixture_gh).pr_checks(4, "all")
    assert failed.value.stderr == "gh pr checks answered with something jq could not read\n"


def test_a_failed_pr_checks_read_passes_gh_s_stderr_through(fixture_gh):
    fixture_gh.reply(checks_argv(4), stderr="HTTP 502: Bad Gateway\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).pr_checks(4, "all")
    assert failed.value.stderr == "HTTP 502: Bad Gateway\n"


# --- the merge approval's reads -----------------------------------------------


APPROVAL_PR = ["pr", "view", "4", "--json",
               "state,isDraft,headRefOid,baseRefName,labels",
               "--jq", "[.state, .isDraft, .headRefOid, .baseRefName, [.labels[].name]] | tojson"]


def test_the_approval_read_gives_a_pr_s_labels_with_its_head_and_base(fixture_gh):
    fixture_gh.reply(APPROVAL_PR,
                     '["OPEN",false,"abc","main",["bug","orch:merge"]]\n')

    assert real_gh(fixture_gh).pr_for_approval(4) == ApprovalPr(
        state="OPEN", draft=False, head_oid="abc", base="main", labels=["bug", "orch:merge"])


def test_an_approval_read_with_no_head_sha_is_unparsed(fixture_gh):
    fixture_gh.reply(APPROVAL_PR, '["OPEN",false,null,"main",[]]\n')

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).pr_for_approval(4)


LABEL_EVENTS = ["api", "--paginate", "repos/{owner}/{repo}/issues/4/events?per_page=100", "--jq",
                '.[] | select(.event == "labeled")'
                ' | [.label.name, (.actor.login // ""), .created_at] | tojson']


@pytest.mark.parametrize("answer, addition", [
    ('["Orch:Merge","ann","2026-01-01T00:00:00Z"]\n'
     '["orch:merge","bob","2026-01-02T00:00:00Z"]\n'
     '["bug","eve","2026-01-03T00:00:00Z"]\n', LabelAddition("bob", "2026-01-02T00:00:00Z")),
    ('["orch:merge","","2026-01-02T00:00:00Z"]\n', LabelAddition("", "2026-01-02T00:00:00Z")),
    ('["bug","eve","2026-01-03T00:00:00Z"]\n', None),
    ("", None),
], ids=["the latest of its additions", "by a deleted user", "only another label's", "no event"])
def test_pr_label_added_gives_who_last_added_the_label_and_when(fixture_gh, answer, addition):
    fixture_gh.reply(LABEL_EVENTS, answer)

    assert real_gh(fixture_gh).pr_label_added(4, "orch:merge") == addition


def test_a_label_event_with_no_time_is_unparsed(fixture_gh):
    fixture_gh.reply(LABEL_EVENTS, '["orch:merge","ann",null]\n')

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).pr_label_added(4, "orch:merge")


def permission_argv(in_path):
    return ["api", "repos/{owner}/{repo}/collaborators/%s/permission" % in_path,
            "--jq", ".permission"]


@pytest.mark.parametrize("login, in_path, permission", [
    ("ann", "ann", "admin"), ("bob", "bob", "write"), ("eve", "eve", "read"),
    ("app[bot]", "app%5Bbot%5D", "none"),
])
def test_user_permission_is_the_user_s_permission_on_the_repo(
        fixture_gh, login, in_path, permission):
    fixture_gh.reply(permission_argv(in_path), permission + "\n")

    assert real_gh(fixture_gh).user_permission(login) == permission


def test_a_permission_github_does_not_name_is_unparsed(fixture_gh):
    fixture_gh.reply(permission_argv("ann"), "\n")

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).user_permission("ann")


SHA = "a" * 40
LABELLED_PRS = [
    "api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
    "-f", "label=orch:merge",
    "-f", "query=query($owner: String!, $name: String!, $label: String!, $endCursor: String)"
    " { repository(owner: $owner, name: $name) { pullRequests(states: OPEN, labels: [$label],"
    " orderBy: {field: CREATED_AT, direction: ASC}, first: 100, after: $endCursor)"
    " { pageInfo { hasNextPage endCursor } nodes { number title headRefName isCrossRepository"
    " state isDraft headRefOid baseRefName labels(first: 100) { nodes { name } }"
    " timelineItems(last: 20, itemTypes: [LABELED_EVENT]) { nodes { ... on LabeledEvent"
    " { label { name } actor { __typename login } createdAt } } }"
    " comments(last: 20) { nodes { author { login } authorAssociation createdAt body url } }"
    " } } } }",
    "--jq", ".data.repository.pullRequests.nodes[]"
            " | [.number, .title, .headRefName, .isCrossRepository,"
            " [.state, .isDraft, .headRefOid, .baseRefName, [.labels.nodes[].name]],"
            " [.timelineItems.nodes[] | [.label.name, ((.actor.login // \"\")"
            ' + (if .actor.__typename == "Bot" then "[bot]" else "" end)), .createdAt]],'
            " .comments.nodes] | tojson"]


def labelled_line(number, head="orch/5-y", cross=False, labels=("orch:merge",), events=(),
                  comments=()):
    """One line of LABELLED_PRS's answer."""
    pr = ["OPEN", False, SHA, "main", list(labels)]
    return json.dumps([number, "Widget", head, cross, pr, list(events), list(comments)]) + "\n"


def test_prs_open_labelled_lists_all_an_approval_is_judged_by_unfiltered_in_one_request(
        fixture_gh, capsys):
    comment = {"author": {"login": "ann"}, "authorAssociation": "OWNER",
               "createdAt": "2026-01-03T00:00:00Z", "body": "Hi.\n",
               "url": "https://github.com/o/r/pull/4#issuecomment-9"}
    # gh prints the rows of every page, one after another.
    fixture_gh.reply(
        LABELLED_PRS,
        labelled_line(4, labels=("orch:merge", "bug"), comments=[comment],
                      events=[["orch:merge", "ann", "2026-01-01T00:00:00Z"],
                              ["orch:merge", "bob", "2026-01-02T00:00:00Z"],
                              ["bug", "eve", "2026-01-03T00:00:00Z"]])
        + labelled_line(12, "orch/3-x", cross=True))

    assert real_gh(fixture_gh).prs_open_labelled("orch:merge") == [
        LabelledPr(4, "Widget", "orch/5-y", False,
                   ApprovalPr("OPEN", False, SHA, "main", ["orch:merge", "bug"]),
                   LabelAddition("bob", "2026-01-02T00:00:00Z"), [comment]),
        LabelledPr(12, "Widget", "orch/3-x", True,
                   ApprovalPr("OPEN", False, SHA, "main", ["orch:merge"]), None, [])]
    assert (capsys.readouterr().err, fixture_gh.argvs()) == ("", [LABELLED_PRS])


def test_a_listed_pr_whose_label_events_are_cut_off_has_no_adding_of_the_label(fixture_gh):
    fixture_gh.reply(LABELLED_PRS, labelled_line(
        4, events=[["bug", "eve", "2026-01-03T00:00:00Z"]] * 20))

    [listed] = real_gh(fixture_gh).prs_open_labelled("orch:merge")
    assert listed.added is None


def test_a_listed_pr_whose_comments_are_cut_off_keeps_the_newest(fixture_gh):
    newest = [{"body": str(k)} for k in range(5, 25)]
    fixture_gh.reply(LABELLED_PRS, labelled_line(4, comments=newest))

    [listed] = real_gh(fixture_gh).prs_open_labelled("orch:merge")
    assert listed.comments == newest


def test_a_labelled_pr_listing_whose_later_page_fails_fails_whole(fixture_gh):
    fixture_gh.reply(LABELLED_PRS, labelled_line(4), "gh: Bad Gateway (HTTP 502)\n", exit=1)

    with pytest.raises(GhFailed):
        real_gh(fixture_gh).prs_open_labelled("orch:merge")


def test_a_labelled_pr_listing_is_cut_at_the_issue_list_limit_with_a_warning(fixture_gh, capsys):
    fixture_gh.reply(LABELLED_PRS, "".join(map(labelled_line, (4, 5, 6))))

    rows = real_gh(fixture_gh, ORCH_ISSUE_LIST_LIMIT="2").prs_open_labelled("orch:merge")
    assert ([row.number for row in rows], capsys.readouterr().err) == (
        [4, 5], "orch: the open PRs labelled orch:merge reached the issue-list limit of 2 - the"
                " newest past it are missing from this list\n")


@pytest.mark.parametrize("answer", [
    '[4,"orch/5-y",false]\n',
    labelled_line(4, cross="false"),
    labelled_line(4, labels=[7]),
    labelled_line(4, events=[["orch:merge", "ann"]]),
    json.dumps([4, "orch/5-y", False, ["OPEN", False, SHA, "main", []], [], None]) + "\n",
])
def test_an_answer_that_is_no_labelled_pr_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(LABELLED_PRS, answer)

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).prs_open_labelled("orch:merge")


# GitHub refuses a GraphQL query that asks for more nodes than this, counting
# each connection at its first or last times those of the connections around it,
# and a connection asked for more than 100.
QUERY_NODES_MAX = 500000


def test_a_page_of_the_labelled_pr_listing_stays_within_github_s_limits(fixture_gh):
    fixture_gh.reply(LABELLED_PRS, "")
    real_gh(fixture_gh).prs_open_labelled("orch:merge")
    [query] = [arg for arg in fixture_gh.argvs()[0] if arg.startswith("query=")]
    page, *per_pr = map(int, re.findall(r"(?:first|last): (\d+)", query))

    assert max(page, *per_pr) <= 100
    assert page + page * sum(per_pr) <= QUERY_NODES_MAX


def issues_argv(*numbers):
    """The one request for the state and labels of issues <numbers>."""
    return ["api", "graphql", "-F", "owner={owner}", "-F", "name={repo}",
            "-f", "query=query($owner: String!, $name: String!)"
            " { repository(owner: $owner, name: $name) {"
            + "".join(" i%d: issue(number: %d) { number state labels(first: 100)"
                      " { nodes { name } } }" % (n, n) for n in numbers) + " } }"]


def issue_answer(number, *labels, state="OPEN"):
    """One issue of the answer to issues_argv."""
    return {"number": number, "state": state, "labels": {"nodes": [{"name": name}
                                                                    for name in labels]}}


def test_issues_state_labels_answers_every_issue_in_one_request(fixture_gh):
    argv = issues_argv(7, 8)
    fixture_gh.reply(argv, json.dumps({"data": {"repository": {
        "i7": issue_answer(7, "orch:done", "bug"), "i8": issue_answer(8, state="CLOSED")}}}))

    assert real_gh(fixture_gh).issues_state_labels([7, 8]) == {
        7: ("OPEN", ["orch:done", "bug"]), 8: ("CLOSED", [])}
    assert fixture_gh.argvs() == [argv]


def issues_reply(*numbers):
    """The answer to issues_argv for open, unlabelled issues <numbers>."""
    return json.dumps({"data": {"repository": {"i%d" % n: issue_answer(n) for n in numbers}}})


def test_issues_state_labels_answers_100_issues_in_one_request(fixture_gh):
    numbers = range(1, 101)
    fixture_gh.reply(issues_argv(*numbers), issues_reply(*numbers))

    answered = real_gh(fixture_gh).issues_state_labels(numbers)
    assert answered == {n: ("OPEN", []) for n in numbers}
    assert fixture_gh.argvs() == [issues_argv(*numbers)]


def test_issues_state_labels_merges_the_answers_of_101_issues_from_two_requests(fixture_gh):
    first = range(1, 101)
    fixture_gh.reply(issues_argv(*first), issues_reply(*first))
    fixture_gh.reply(issues_argv(101), issues_reply(101))

    answered = real_gh(fixture_gh).issues_state_labels(range(1, 102))
    assert answered == {n: ("OPEN", []) for n in range(1, 102)}
    assert fixture_gh.argvs() == [issues_argv(*first), issues_argv(101)]


def test_a_second_request_for_the_issues_that_fails_fails_the_whole_read(fixture_gh):
    first = range(1, 101)
    fixture_gh.reply(issues_argv(*first), issues_reply(*first))
    fixture_gh.reply(issues_argv(101), "", "gh: Bad Gateway (HTTP 502)\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).issues_state_labels(range(1, 102))
    assert failed.value.stderr == "gh: Bad Gateway (HTTP 502)\n"


def test_the_state_and_labels_of_no_issues_need_no_request(fixture_gh):
    assert real_gh(fixture_gh).issues_state_labels([]) == {}
    assert fixture_gh.argvs() == []


# GitHub's error for an issue it holds none of, beside its answer for the rest.
NO_ISSUE = {"type": "NOT_FOUND", "path": ["repository", "i8"],
            "message": "Could not resolve to an Issue with the number of 8."}


def test_an_issue_github_holds_none_of_is_left_out_of_the_others_answer(fixture_gh):
    fixture_gh.reply(issues_argv(7, 8), json.dumps({
        "data": {"repository": {"i7": issue_answer(7, "orch:done"), "i8": None}},
        "errors": [NO_ISSUE]}), "gh: " + NO_ISSUE["message"] + "\n", exit=1)

    assert real_gh(fixture_gh).issues_state_labels([7, 8]) == {7: ("OPEN", ["orch:done"])}


def test_an_issue_missing_from_the_second_request_leaves_the_rest_of_both_answered(fixture_gh):
    first = range(1, 101)
    fixture_gh.reply(issues_argv(*first), issues_reply(*first))
    fixture_gh.reply(issues_argv(101, 102), json.dumps({
        "data": {"repository": {"i101": None, "i102": issue_answer(102, "bug")}},
        "errors": [dict(NO_ISSUE, path=["repository", "i101"])]}), "gh: no issue\n", exit=1)

    answered = real_gh(fixture_gh).issues_state_labels(range(1, 103))
    assert answered == {**{n: ("OPEN", []) for n in first}, 102: ("OPEN", ["bug"])}


@pytest.mark.parametrize("stdout", [
    "", "<html>", '{"message":"Bad Gateway"}',
    json.dumps({"data": {"repository": None},
                "errors": [{"type": "NOT_FOUND", "path": ["repository"]}]}),
    json.dumps({"data": {"repository": {"i7": None, "i8": None}},
                "errors": [NO_ISSUE, {"type": "FORBIDDEN", "path": ["repository", "i7"]}]}),
], ids=["no body", "no JSON", "a server error", "no such repo", "another error beside it"])
def test_a_failed_request_for_the_issues_fails_whole_with_gh_s_reason(fixture_gh, stdout):
    fixture_gh.reply(issues_argv(7, 8), stdout, "gh: failed\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).issues_state_labels([7, 8])
    assert failed.value.stderr == "gh: failed\n"


@pytest.mark.parametrize("answer", [
    "", "[]", '{"data":{"repository":null}}',
    '{"data":{"repository":{"i7":{"number":7,"state":null,"labels":{"nodes":[]}}}}}',
    '{"data":{"repository":{"i7":{"number":7,"state":"OPEN","labels":null}}}}',
])
def test_an_answer_that_is_no_issues_state_and_labels_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(issues_argv(7), answer)

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).issues_state_labels([7])


COMPARE = ["api", "--paginate", "repos/{owner}/{repo}/compare/abc...def?per_page=100", "--jq",
           '[.status, [.commits[] | [.sha, (.commit.message | split("\n")[0] // "")]]] | tojson']


@pytest.mark.parametrize("answer, comparison", [
    ('["ahead",[["c1","One"],["c2",""]]]\n["ahead",[["c3","Three"]]]\n',
     Comparison(True, [Commit("c1", "One"), Commit("c2", ""), Commit("c3", "Three")])),
    ('["identical",[]]\n', Comparison(True, [])),
    ('["behind",[]]\n', Comparison(False, [])),
    ('["diverged",[["c1","One"]]]\n', Comparison(False, [Commit("c1", "One")])),
], ids=["ahead, over two pages", "identical", "behind", "diverged"])
def test_commits_compared_gives_what_the_head_has_and_whether_it_contains_the_base(
        fixture_gh, answer, comparison):
    fixture_gh.reply(COMPARE, answer)

    assert real_gh(fixture_gh).commits_compared("abc", "def") == comparison


def test_two_commits_github_finds_no_comparison_of_have_none(fixture_gh):
    fixture_gh.reply(COMPARE, stderr="gh: No common ancestor between abc and def. (HTTP 404)\n", exit=1)

    assert real_gh(fixture_gh).commits_compared("abc", "def") is None


def test_a_comparison_that_fails_another_way_is_a_failed_read(fixture_gh):
    fixture_gh.reply(COMPARE, stderr="gh: Bad Gateway (HTTP 502)\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).commits_compared("abc", "def")
    assert failed.value.stderr == "gh: Bad Gateway (HTTP 502)\n"


@pytest.mark.parametrize("answer", ["", '["sideways",[]]\n', '["ahead",[["c1"]]]\n'],
                         ids=["no answer", "an unknown status", "a commit with no subject"])
def test_an_answer_that_is_no_comparison_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(COMPARE, answer)

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).commits_compared("abc", "def")


# --- the merge queue's operations ----------------------------------------------

MERGE = ["api", "--method", "PUT", "repos/{owner}/{repo}/pulls/12/merge",
         "-f", "merge_method=merge", "-f", "sha=" + SHA]


def test_a_pr_is_merged_by_a_merge_commit_at_the_head_given_deleting_no_branch(fixture_gh):
    fixture_gh.reply(MERGE, '{"sha":"def","merged":true}')

    assert real_gh(fixture_gh).pr_merge(12, SHA) == Merged("def")
    assert fixture_gh.argvs() == [MERGE]


@pytest.mark.parametrize("answer", ["", "merged\n", "[]", '{"merged":true}', '{"sha":null}',
                                    '{"sha":7}'],
                         ids=["empty", "not JSON", "no object", "no commit", "a null commit",
                              "a commit that is no string"])
def test_a_merge_whose_answer_names_no_commit_is_a_merge_all_the_same(fixture_gh, answer):
    fixture_gh.reply(MERGE, answer)

    assert real_gh(fixture_gh).pr_merge(12, SHA) == Merged("")


@pytest.mark.parametrize("stderr, refusal", [
    ("gh: Head branch was modified. Review and try the merge again. (HTTP 409)",
     MergeRefusal(True, "gh: Head branch was modified. Review and try the merge again."
                        " (HTTP 409)")),
    ("gh: Merge commits are not allowed on this repository. (HTTP 405)",
     MergeRefusal(False, "gh: Merge commits are not allowed on this repository. (HTTP 405)")),
    ("gh: refusing to allow a Personal Access Token to update workflow (HTTP 403)",
     MergeRefusal(False, "gh: refusing to allow a Personal Access Token to update workflow"
                         " (HTTP 403)")),
], ids=["the head moved", "merge commits not allowed", "a token that may not"])
def test_a_merge_github_refuses_answers_why_and_whether_the_head_moved(
        fixture_gh, stderr, refusal):
    fixture_gh.reply(MERGE, '{"message":"no"}', stderr=stderr + "\n", exit=1)

    assert real_gh(fixture_gh).pr_merge(12, SHA) == refusal


@pytest.mark.parametrize("stderr", [
    "gh: Bad Gateway (HTTP 502)\n",
    'Put "https://api.github.com/repos/o/r/pulls/12/merge": EOF\n',
], ids=["a server error", "a lost connection"])
def test_a_merge_with_no_answer_from_github_is_a_failed_call_and_no_refusal(fixture_gh, stderr):
    fixture_gh.reply(MERGE, stderr=stderr, exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).pr_merge(12, SHA)
    assert failed.value.stderr == stderr


def test_a_merge_that_meets_a_secondary_limit_is_no_refusal_and_is_not_retried(fixture_gh):
    fixture_gh.reply(MERGE, stderr="gh: You have exceeded a secondary rate limit (HTTP 403)\n",
                     exit=1)
    slept = []

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh, sleeps=slept).pr_merge(12, SHA)
    assert failed.value.stderr.startswith("orch: GitHub API rate limit reached")
    assert (slept, fixture_gh.argvs().count(MERGE)) == ([], 1)


AUTHORED = ["pr", "view", "12", "--json", "state,baseRefName,headRefOid,author,body", "--jq",
            '[.state, .baseRefName, .headRefOid, (.author.login // ""), .body] | tojson']


def test_a_pr_is_read_with_its_author_and_its_body_byte_for_byte(fixture_gh):
    fixture_gh.reply(AUTHORED, json.dumps(["OPEN", "main", SHA, "ann", "One\r\n\n"]) + "\n")

    assert real_gh(fixture_gh).pr_authored(12) == AuthoredPr("OPEN", "main", SHA, "ann",
                                                             "One\r\n\n")


@pytest.mark.parametrize("answer", ["", '["OPEN"]\n', '["OPEN","main","%s","ann",null]\n' % SHA],
                         ids=["no answer", "a field short", "a null body"])
def test_an_answer_that_is_no_authored_pr_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(AUTHORED, answer)

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).pr_authored(12)


MERGEABILITY = ["pr", "view", "12", "--json", "mergeable,mergeStateStatus",
                "--jq", ".mergeable, .mergeStateStatus"]


@pytest.mark.parametrize("mergeable, state, computed, blocked", [
    ("MERGEABLE", "CLEAN", True, False),
    ("MERGEABLE", "UNSTABLE", True, False),
    ("MERGEABLE", "BLOCKED", True, True),
    ("CONFLICTING", "DIRTY", True, False),
    ("UNKNOWN", "UNKNOWN", False, False),
    ("MERGEABLE", "UNKNOWN", False, False),
])
def test_a_pr_s_mergeability_says_whether_it_is_computed_yet_and_blocked(
        fixture_gh, mergeable, state, computed, blocked):
    fixture_gh.reply(MERGEABILITY, "%s\n%s\n" % (mergeable, state))

    assert real_gh(fixture_gh).pr_mergeability(12) == Mergeability(computed, blocked)


@pytest.mark.parametrize("answer", ["\n", "MERGEABLE\n", "MERGEABLE\nODD\n", "ODD\nCLEAN\n"])
def test_a_mergeability_github_does_not_name_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(MERGEABILITY, answer)

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).pr_mergeability(12)


COMMIT_CHECKS = [
    "api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
    "-f", "oid=" + SHA,
    "-f", "query=query($owner: String!, $name: String!, $oid: GitObjectID!, $endCursor: String)"
    " { repository(owner: $owner, name: $name) { object(oid: $oid) { ... on Commit {"
    " statusCheckRollup { contexts(first: 100, after: $endCursor) {"
    " pageInfo { hasNextPage endCursor } nodes { __typename"
    " ... on CheckRun { name status conclusion startedAt detailsUrl"
    " checkSuite { createdAt workflowRun { event runAttempt workflow { name } } } }"
    " ... on StatusContext { context state createdAt targetUrl } } } } } } } }",
    "--jq", '.data.repository.object'
            ' | if . == null then error("GitHub holds no such commit") else . end'
            " | .statusCheckRollup.contexts.nodes[]?"
            ' | if .__typename == "StatusContext"'
            ' then ["status", .context, .createdAt // "", .createdAt // "", .state,'
            ' .targetUrl // "", null]'
            ' else [([.checkSuite.workflowRun.workflow.name, .checkSuite.workflowRun.event]'
            ' | tojson), .name, .startedAt // "", .checkSuite.createdAt // "",'
            ' (if .status == "COMPLETED" then .conclusion else .status end) // "",'
            ' .detailsUrl // "", .checkSuite.workflowRun.runAttempt] end | tojson']


TRIGGERED = "2026-01-01T00:00:00Z"


def check_line(name, state, started=TRIGGERED, source="ci push", created=TRIGGERED, attempt=1):
    """One check as COMMIT_CHECKS's jq prints it."""
    return json.dumps(
        [source, name, started, created, state, "https://ci/" + name, attempt]) + "\n"


@pytest.mark.parametrize("state, bucket", [
    ("SUCCESS", "pass"), ("NEUTRAL", "skipping"), ("SKIPPED", "skipping"),
    ("FAILURE", "fail"), ("ERROR", "fail"), ("TIMED_OUT", "fail"), ("ACTION_REQUIRED", "fail"),
    ("STARTUP_FAILURE", "fail"), ("CANCELLED", "cancel"),
    ("IN_PROGRESS", "pending"), ("QUEUED", "pending"), ("EXPECTED", "pending"),
])
def test_a_commit_s_check_goes_in_the_bucket_gh_puts_a_pr_s_check_in(fixture_gh, state, bucket):
    fixture_gh.reply(COMMIT_CHECKS, check_line("build", state))

    assert real_gh(fixture_gh).commit_checks(SHA) == [
        CommitCheck(bucket, "build", "https://ci/build", TRIGGERED, TRIGGERED, 1)]


def test_a_commit_s_check_run_again_counts_by_its_latest_run_alone(fixture_gh):
    first, second = "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"
    fixture_gh.reply(COMMIT_CHECKS, check_line("build", "SUCCESS", second)
                     + check_line("build", "FAILURE", first)
                     + check_line("build", "FAILURE", first, source="nightly schedule"))

    assert [check.bucket for check in real_gh(fixture_gh).commit_checks(SHA)] == ["pass", "fail"]


def test_a_commit_s_check_run_again_keeps_the_time_its_suite_was_created(fixture_gh):
    rerun = "2026-01-02T00:00:00Z"
    fixture_gh.reply(COMMIT_CHECKS, check_line("build", "FAILURE")
                     + check_line("build", "SUCCESS", started=rerun))

    assert real_gh(fixture_gh).commit_checks(SHA) == [
        CommitCheck("pass", "build", "https://ci/build", TRIGGERED, TRIGGERED, 1)]


def test_a_commit_s_check_has_its_actions_run_s_attempt_and_one_outside_actions_has_none(
        fixture_gh):
    fixture_gh.reply(COMMIT_CHECKS, check_line("build", "IN_PROGRESS", attempt=2)
                     + check_line("deploy", "SUCCESS", source="status", attempt=None))

    assert [(check.name, check.attempt) for check in real_gh(fixture_gh).commit_checks(SHA)] == [
        ("build", 2), ("deploy", None)]


def test_a_commit_with_no_checks_answers_none(fixture_gh):
    fixture_gh.reply(COMMIT_CHECKS, "")

    assert real_gh(fixture_gh).commit_checks(SHA) == []


def test_a_failed_read_of_a_commit_s_checks_is_never_an_empty_one(fixture_gh):
    fixture_gh.reply(COMMIT_CHECKS, stderr="gh: Bad Gateway (HTTP 502)\n", exit=1)

    with pytest.raises(GhFailed):
        real_gh(fixture_gh).commit_checks(SHA)


def test_an_answer_that_is_no_check_of_a_commit_is_unparsed(fixture_gh):
    fixture_gh.reply(COMMIT_CHECKS, '["ci push","build"]\n')

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).commit_checks(SHA)


PR_LOOK = [
    "api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
    "-F", "number=12",
    "-f", "query=query($owner: String!, $name: String!, $number: Int!, $endCursor: String)"
    " { repository(owner: $owner, name: $name) { pullRequest(number: $number)"
    " { state headRefOid mergeable mergeStateStatus labels(first: 100) { nodes { name } }"
    " commits(last: 1) { nodes { commit {"
    " statusCheckRollup { contexts(first: 100, after: $endCursor) {"
    " pageInfo { hasNextPage endCursor } nodes { __typename"
    " ... on CheckRun { name status conclusion startedAt detailsUrl"
    " checkSuite { createdAt workflowRun { event runAttempt workflow { name } } }"
    " isRequired(pullRequestNumber: $number) }"
    " ... on StatusContext { context state createdAt targetUrl"
    " isRequired(pullRequestNumber: $number) } } } } } } } } } }",
    "--jq", ".data.repository.pullRequest"
            " | [.state, .headRefOid, [.labels.nodes[].name], .mergeable, .mergeStateStatus,"
            " [.commits.nodes[].commit.statusCheckRollup.contexts.nodes[]?"
            ' | [.isRequired, (if .__typename == "StatusContext"'
            ' then ["status", .context, .createdAt // "", .createdAt // "", .state,'
            ' .targetUrl // "", null]'
            ' else [([.checkSuite.workflowRun.workflow.name, .checkSuite.workflowRun.event]'
            ' | tojson), .name, .startedAt // "", .checkSuite.createdAt // "",'
            ' (if .status == "COMPLETED" then .conclusion else .status end) // "",'
            ' .detailsUrl // "", .checkSuite.workflowRun.runAttempt] end)]]] | tojson']


def look_page(*checks, mergeable="MERGEABLE", merge_state="CLEAN"):
    """One page of PR_LOOK's answer, <checks> each whether it is required and
    its check_line."""
    rows = [[required, json.loads(line)] for required, line in checks]
    return json.dumps(["OPEN", SHA, ["orch:merge"], mergeable, merge_state, rows]) + "\n"


def test_a_look_at_a_pr_reads_its_state_head_labels_mergeability_and_checks_in_one_request(
        fixture_gh):
    fixture_gh.reply(PR_LOOK, look_page(
        (True, check_line("build", "SUCCESS")), (False, check_line("nightly", "IN_PROGRESS"))))

    build = Check("pass", "build", "https://ci/build")
    assert real_gh(fixture_gh).pr_look(12) == PrLook(
        "OPEN", SHA, ["orch:merge"], Mergeability(computed=True, blocked=False),
        required=[build], checks=[build, Check("pending", "nightly", "https://ci/nightly")])
    assert fixture_gh.argvs() == [PR_LOOK]


def test_a_look_at_a_pr_with_no_checks_yet_and_no_mergeability_answers_so(fixture_gh):
    fixture_gh.reply(PR_LOOK, look_page(mergeable="UNKNOWN", merge_state="UNKNOWN"))

    look = real_gh(fixture_gh).pr_look(12)
    assert (look.required, look.checks, look.mergeability.computed) == ([], [], False)


def test_a_look_counts_a_check_of_any_page_by_its_latest_run(fixture_gh):
    # gh prints the pages one after another, each with the PR's own fields.
    fixture_gh.reply(PR_LOOK, look_page((True, check_line("build", "FAILURE")))
                     + look_page((True, check_line("build", "SUCCESS", "2026-01-02T00:00:00Z")),
                                 (False, check_line("lint", "SUCCESS"))))

    look = real_gh(fixture_gh).pr_look(12)
    assert [(check.bucket, check.name) for check in look.required] == [("pass", "build")]
    assert [(check.bucket, check.name) for check in look.checks] == [
        ("pass", "build"), ("pass", "lint")]


@pytest.mark.parametrize("answer", [
    "", "[]\n", look_page(mergeable="PERHAPS"),
    json.dumps(["OPEN", SHA, ["orch:merge"], "MERGEABLE", "CLEAN", [["true", []]]]) + "\n",
], ids=["nothing", "no fields", "an unknown mergeability", "a check with no flag"])
def test_an_answer_that_is_no_look_at_a_pr_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(PR_LOOK, answer)

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).pr_look(12)


MERGED_BY = [
    "api", "graphql", "-F", "owner={owner}", "-F", "name={repo}",
    "-f", "query=query($owner: String!, $name: String!)"
    " { repository(owner: $owner, name: $name) { nameWithOwner"
    ' c0: object(oid: "%s") { ... on Commit { oid associatedPullRequests(first: 100)'
    " { nodes { number repository { nameWithOwner } merged baseRefName } } } }"
    ' c1: object(oid: "%s") { ... on Commit { oid associatedPullRequests(first: 100)'
    " { nodes { number repository { nameWithOwner } merged baseRefName } } } } } }"
    % (SHA, "b" * 40),
    "--jq", ".data.repository | .nameWithOwner as $repository | del(.nameWithOwner)[]"
            ' | if . == null then error("GitHub holds no such commit") else . end'
            " | [$repository, .oid, [.associatedPullRequests.nodes[] | select(.merged)"
            " | [.number, .repository.nameWithOwner, .baseRefName]]] | tojson"]


def test_the_prs_merged_by_commits_are_those_into_the_base_once_each_in_the_commits_order(
        fixture_gh):
    # GitHub's answer comes in any order; #9 was merged into another branch,
    # and #7 by both commits, as a rebase merge is.
    fixture_gh.reply(MERGED_BY, (
        '["fork/widgets","%s",[[7,"fork/widgets","main"],[6,"fork/widgets","main"]]]\n'
        '["fork/widgets","%s",[[9,"fork/widgets","uat"],[7,"fork/widgets","main"]]]\n'
        % ("b" * 40, SHA)))

    assert real_gh(fixture_gh).prs_merged_by([SHA, "b" * 40], "main") == [7, 6]
    assert fixture_gh.argvs() == [MERGED_BY]


@pytest.mark.parametrize("prs, listed", [
    ('[8,"other-owner/other-repo","main"],[7,"fork/widgets","main"]', [7]),
    ('[8,"other-owner/other-repo","main"]', []),
    ('[7,"other-owner/other-repo","main"],[7,"fork/widgets","main"]', [7]),
], ids=["beside the Repo's own", "alone", "with the number of the Repo's own"])
def test_a_pr_of_another_repository_that_merged_a_commit_is_left_out_silently(
        fixture_gh, capsys, prs, listed):
    fixture_gh.reply(MERGED_BY, (
        '["fork/widgets","%s",[%s]]\n["fork/widgets","%s",[]]\n' % (SHA, prs, "b" * 40)))

    assert real_gh(fixture_gh).prs_merged_by([SHA, "b" * 40], "main") == listed
    assert capsys.readouterr().err == ""


@OWN_REPOSITORY_NAMES
def test_a_pr_of_the_repository_github_answers_is_kept_in_one_request(
        fixture_gh, own, other):
    fixture_gh.reply(MERGED_BY, '["%s","%s",[[7,"%s","main"]]]\n["%s","%s",[]]\n'
                     % (own, SHA, other, own, "b" * 40))

    assert real_gh(fixture_gh).prs_merged_by([SHA, "b" * 40], "main") == [7]
    assert fixture_gh.argvs() == [MERGED_BY]


@pytest.mark.parametrize("answer", [
    '["fork/widgets","%s",[]]\n' % SHA,
    '["fork/widgets","%s",[[7,"fork/widgets"]]]\n["fork/widgets","%s",[]]\n' % (SHA, "b" * 40),
    '["fork/widgets","%s",[[7,null,"main"]]]\n["fork/widgets","%s",[]]\n' % (SHA, "b" * 40),
    '["fork/widgets","%s",[[7,"","main"]]]\n["fork/widgets","%s",[]]\n' % (SHA, "b" * 40),
    '[null,"%s",[]]\n[null,"%s",[]]\n' % (SHA, "b" * 40),
    '["","%s",[]]\n["","%s",[]]\n' % (SHA, "b" * 40),
], ids=["a commit left out", "a PR with no base", "a PR with no repository",
        "a PR with an empty repository", "no queried repository", "an empty queried repository"])
def test_an_answer_that_is_not_the_prs_of_every_commit_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(MERGED_BY, answer)

    assert_listing_unparsed(
        lambda: real_gh(fixture_gh).prs_merged_by([SHA, "b" * 40], "main"))


COMMITS_WITH_CHECKS = [
    "api", "graphql", "-F", "owner={owner}", "-F", "name={repo}",
    "-f", "query=query($owner: String!, $name: String!)"
    " { repository(owner: $owner, name: $name) {"
    ' c0: object(oid: "%s") { ... on Commit { oid statusCheckRollup { state } } }'
    ' c1: object(oid: "%s") { ... on Commit { oid statusCheckRollup { state } } } } }'
    % (SHA, "b" * 40),
    "--jq", ".data.repository[]"
            ' | if . == null then error("GitHub holds no such commit") else . end'
            " | [.oid, .statusCheckRollup.state] | tojson"]


def test_the_commits_with_checks_are_those_with_a_rollup_whatever_its_state_in_one_request(
        fixture_gh):
    fixture_gh.reply(COMMITS_WITH_CHECKS, '["%s",null]\n["%s","FAILURE"]\n' % (SHA, "b" * 40))

    assert real_gh(fixture_gh).commits_with_checks([SHA, "b" * 40]) == {"b" * 40}
    assert fixture_gh.argvs() == [COMMITS_WITH_CHECKS]


@pytest.mark.parametrize("stderr", [
    "gh: Bad Gateway (HTTP 502)\n",
    # What the --jq's refusal comes to.
    "GitHub holds no such commit\n",
], ids=["a failed request", "a commit GitHub does not hold"])
def test_a_failed_read_of_which_commits_have_checks_is_never_an_empty_one(fixture_gh, stderr):
    fixture_gh.reply(COMMITS_WITH_CHECKS, '["%s",null]\n' % SHA, stderr, exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).commits_with_checks([SHA, "b" * 40])
    assert failed.value.stderr == stderr


@pytest.mark.parametrize("answer", [
    "",
    '["%s","SUCCESS"]\n' % SHA,
    '["%s","SUCCESS"]\n["%s"]\n' % (SHA, "b" * 40),
    '["%s","SUCCESS"]\n[null,null]\n' % SHA,
    '["%s","SUCCESS"]\n["%s",\n' % (SHA, "b" * 40),
], ids=["nothing", "a commit left out", "a commit with no rollup field", "no commit's SHA",
        "a line cut short"])
def test_an_answer_that_does_not_tell_of_every_commit_s_checks_is_unparsed(fixture_gh, answer):
    fixture_gh.reply(COMMITS_WITH_CHECKS, answer)

    assert_listing_unparsed(
        lambda: real_gh(fixture_gh).commits_with_checks([SHA, "b" * 40]))


# --- the CI-evidence reads ---------------------------------------------------

API_UNPARSED = "gh api answered with something jq could not read\n"


def protection_argv(branch):
    return ["api", "repos/{owner}/{repo}/branches/%s/protection/required_status_checks" % branch]


def test_branch_required_checks_lists_each_required_context_once_sorted(fixture_gh):
    fixture_gh.reply(protection_argv("main"),
                     '{"strict":false,"contexts":["lint","build"],'
                     '"checks":[{"context":"build","app_id":null},{"context":"test"}]}\n')
    fixture_gh.reply(protection_argv("loose"), '{"strict":true}\n')
    gh = real_gh(fixture_gh)

    assert gh.branch_required_checks("main") == ["build", "lint", "test"]
    assert gh.branch_required_checks("loose") == []


@pytest.mark.parametrize("stdout, stderr", [
    ("", "gh: Branch not protected (HTTP 404)\n"),
    ('{"message":"Branch not protected","status":"404"}', ""),
], ids=["stderr-alone", "stdout-alone"])
def test_an_unprotected_branch_requires_no_checks(fixture_gh, stdout, stderr):
    fixture_gh.reply(protection_argv("open"), stdout, stderr, exit=1)

    assert real_gh(fixture_gh).branch_required_checks("open") == []


def test_a_bare_not_found_fails_the_required_checks_read_with_gh_s_stderr(fixture_gh):
    fixture_gh.reply(protection_argv("hidden"), '{"message":"Not Found","status":"404"}',
                     "gh: Not Found (HTTP 404)\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).branch_required_checks("hidden")
    assert failed.value.stderr == "gh: Not Found (HTTP 404)\n"


def rules_argv(branch):
    return ["api", "repos/{owner}/{repo}/rules/branches/%s?per_page=100" % branch, "--paginate"]


def test_branch_rules_lists_the_type_of_each_rule_on_the_branch(fixture_gh):
    fixture_gh.reply(rules_argv("main"),
                     '[{"type":"deletion"},{"type":"required_status_checks","parameters":{}}]\n')
    fixture_gh.reply(rules_argv("bare"), "[]\n")
    gh = real_gh(fixture_gh)

    assert gh.branch_rules("main") == ["deletion", "required_status_checks"]
    assert gh.branch_rules("bare") == []


def test_branch_rules_lists_a_required_check_rule_listed_after_the_thirtieth(fixture_gh):
    rules = ",".join(['{"type":"deletion"}'] * 30 + ['{"type":"required_status_checks"}'])
    fixture_gh.reply(rules_argv("main"), "[%s]\n" % rules)

    assert real_gh(fixture_gh).branch_rules("main") == (
        ["deletion"] * 30 + ["required_status_checks"])


# Each branch name beside its literal form in the REST path.
BRANCHES_IN_PATHS = pytest.mark.parametrize("branch, in_path", [
    ("release#2", "release%232"),
    ("rel%65ase", "rel%2565ase"),
    ("100%", "100%25"),
    ("x{owner}", "x%7Bowner%7D"),
    ("{repo}-{branch}", "%7Brepo%7D-%7Bbranch%7D"),
    ("orch/6248-x", "orch/6248-x"),
])


@BRANCHES_IN_PATHS
def test_branch_required_checks_reads_the_branch_named(fixture_gh, branch, in_path):
    fixture_gh.reply(protection_argv(in_path), '{"contexts":["build"]}\n')

    assert real_gh(fixture_gh).branch_required_checks(branch) == ["build"]


@BRANCHES_IN_PATHS
def test_branch_rules_reads_the_branch_named(fixture_gh, branch, in_path):
    fixture_gh.reply(rules_argv(in_path), '[{"type":"required_status_checks"}]\n')

    assert real_gh(fixture_gh).branch_rules(branch) == ["required_status_checks"]


COMMITS_CHECKED_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner,"
    " name: $name) { pullRequest(number: $number) { baseRef { target { ... on Commit {"
    " statusCheckRollup { contexts { totalCount } } } } } commits(first: 100) { nodes {"
    " commit { oid statusCheckRollup { contexts { totalCount } } } } } } } }"
)


def commits_checked_argv(number):
    return ["api", "graphql", "-F", "owner={owner}", "-F", "name={repo}",
            "-F", "number=%d" % number, "-f", "query=" + COMMITS_CHECKED_QUERY]


def rollup(count):
    return "null" if count is None else '{"contexts":{"totalCount":%d}}' % count


def commits_checked_answer(base, *commits):
    """The GraphQL answer for a base ref whose tip's rollup counts <base>
    contexts ("none" for no base ref), then each (oid, count) commit."""
    base_ref = "null" if base == "none" else '{"target":{"statusCheckRollup":%s}}' % rollup(base)
    nodes = ",".join('{"commit":{"oid":"%s","statusCheckRollup":%s}}' % (oid, rollup(count))
                     for oid, count in commits)
    return ('{"data":{"repository":{"pullRequest":{"baseRef":%s,"commits":{"nodes":[%s]}}}}}\n'
            % (base_ref, nodes))


def test_pr_commits_checked_answers_the_base_tip_then_each_commit_in_one_graphql_read(fixture_gh):
    fixture_gh.reply(commits_checked_argv(31),
                     commits_checked_answer(None, ("aaaa", None), ("bbbb", 0), ("cccc", 4)))

    assert real_gh(fixture_gh).pr_commits_checked(31) == (
        "no", [("aaaa", "no"), ("bbbb", "no"), ("cccc", "yes")])
    assert fixture_gh.argvs() == [commits_checked_argv(31)]


def test_a_base_tip_with_a_check_is_yes_and_a_pr_with_no_base_ref_answers_empty(fixture_gh):
    fixture_gh.reply(commits_checked_argv(31), commits_checked_answer(2))
    fixture_gh.reply(commits_checked_argv(32), commits_checked_answer("none", ("aaaa", None)))
    gh = real_gh(fixture_gh)

    assert gh.pr_commits_checked(31) == ("yes", [])
    assert gh.pr_commits_checked(32) == ("", [("aaaa", "no")])


@pytest.mark.parametrize("call, argv, answer", [
    (lambda gh: gh.branch_required_checks("main"), protection_argv("main"), "not json\n"),
    (lambda gh: gh.branch_required_checks("main"), protection_argv("main"),
     '{"contexts":[],"checks":["build"]}\n'),
    (lambda gh: gh.branch_rules("main"), rules_argv("main"), '"a string"\n'),
    (lambda gh: gh.branch_rules("main"), rules_argv("main"),
     '[{"type":"deletion"}][{"type":"required_status_checks"}]\n'),
], ids=["not-json", "field-off-string", "no-object-rules", "rules-one-array-per-page"])
def test_a_ci_evidence_answer_that_does_not_parse_fails(fixture_gh, call, argv, answer):
    fixture_gh.reply(argv, answer)

    with pytest.raises(Unparsed) as failed:
        call(real_gh(fixture_gh))
    assert failed.value.stderr == API_UNPARSED


# --- Actions runs ------------------------------------------------------------


def test_run_rerun_reruns_the_run_s_failed_jobs_and_answers_nothing(fixture_gh):
    fixture_gh.reply(["run", "rerun", "4242", "--failed"], "✓ Requested rerun of failed jobs\n")

    assert real_gh(fixture_gh).run_rerun(4242) is None
    assert fixture_gh.argvs() == [["run", "rerun", "4242", "--failed"]]


RERUN_FAILED = ["api", "--method", "POST",
                "repos/{owner}/{repo}/actions/runs/4242/rerun-failed-jobs"]


def test_a_rerun_of_a_run_s_failed_jobs_that_github_accepts_answers_no_refusal(fixture_gh):
    fixture_gh.reply(RERUN_FAILED, "{}")

    assert real_gh(fixture_gh).run_rerun_failed_jobs(4242) is None
    assert fixture_gh.argvs() == [RERUN_FAILED]


@pytest.mark.parametrize("refusal", [
    "gh: Resource not accessible by personal access token (HTTP 403)",
    "gh: Not Found (HTTP 404)",
], ids=["a token without the permission", "a run that is gone"])
def test_a_rerun_github_refuses_answers_why(fixture_gh, refusal):
    fixture_gh.reply(RERUN_FAILED, '{"message":"no"}', stderr=refusal + "\n", exit=1)

    assert real_gh(fixture_gh).run_rerun_failed_jobs(4242) == refusal


@pytest.mark.parametrize("stderr, reason", [
    ("gh: Bad Gateway (HTTP 502)\n", "gh: Bad Gateway (HTTP 502)\n"),
    ('Post "https://api.github.com/repos/o/r/actions": EOF\n',
     'Post "https://api.github.com/repos/o/r/actions": EOF\n'),
    ("gh: API rate limit exceeded for user ID 1. (HTTP 403)\n",
     "orch: GitHub API rate limit reached"),
], ids=["a server error", "a lost connection", "a rate limit"])
def test_a_rerun_with_no_answer_from_github_is_a_failed_call_and_no_refusal(
        fixture_gh, stderr, reason):
    fixture_gh.reply(RERUN_FAILED, stderr=stderr, exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).run_rerun_failed_jobs(4242)
    assert failed.value.stderr.startswith(reason)


RUN_STARTED = ["api", "repos/{owner}/{repo}/actions/runs/4242", "--jq", '.run_started_at // ""']


def test_a_run_s_start_is_when_its_latest_attempt_started(fixture_gh):
    fixture_gh.reply(RUN_STARTED, "2026-03-01T12:00:00Z\n")

    assert real_gh(fixture_gh).run_started_at(4242) == "2026-03-01T12:00:00Z"


def test_a_run_whose_answer_gives_no_time_is_unparsed(fixture_gh):
    fixture_gh.reply(RUN_STARTED, "\n")

    with pytest.raises(Unparsed):
        real_gh(fixture_gh).run_started_at(4242)


def test_a_refused_read_of_a_run_s_start_gives_github_s_reason(fixture_gh):
    refusal = "gh: Resource not accessible by personal access token (HTTP 403)"
    fixture_gh.reply(RUN_STARTED, '{"message":"no"}', stderr=refusal + "\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).run_started_at(4242)
    assert refusal_reason(failed.value) == refusal


def test_a_job_s_log_github_refuses_is_a_failed_read(fixture_gh):
    fixture_gh.reply(["run", "view", "--job", "77", "--log-failed"],
                     stderr="failed to get run log: log not found\n", exit=1)

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh).job_failed_log(77)
    assert failed.value.stderr == "failed to get run log: log not found\n"


def test_job_failed_log_is_the_failed_steps_log_as_gh_prints_it(fixture_gh):
    fixture_gh.reply(["run", "view", "--job", "77", "--log-failed"],
                     "build\tstep\tline one\r\nline two\n\n")

    assert real_gh(fixture_gh).job_failed_log(77) == "build\tstep\tline one\r\nline two\n\n"


# --- rate limits -------------------------------------------------------------

SECONDARY = "You have exceeded a secondary rate limit. Please wait a few minutes"


def pools(core_left, graphql_left):
    return "core\t%d\t5000\t2000000000\ngraphql\t%d\t5000\t2100000000\n" % (
        core_left, graphql_left)


def limit_failure(gh):
    with pytest.raises(GhFailed) as failed:
        gh.issue_body(5)
    return failed.value.stderr


def test_the_pool_lines_parse_into_named_pools_with_numbers():
    assert pools_parse(pools(0, 12)) == [
        Pool("core", 0, 5000, 2000000000),
        Pool("graphql", 12, 5000, 2100000000),
    ]


@pytest.mark.parametrize("line", [
    "core\t0\t5000",
    "core\t0\tmany\t2000000000",
], ids=["too-few-fields", "a-non-number"])
def test_a_malformed_pool_line_is_dropped_beside_a_real_one(line):
    assert pools_parse(line + "\ngraphql\t7\t5000\t2100000000\n") == [
        Pool("graphql", 7, 5000, 2100000000)]


def test_a_primary_limit_fails_once_naming_the_latest_exhausted_reset(fixture_gh):
    fixture_gh.reply(BODY, stderr="gh: API rate limit exceeded for user ID 1. (HTTP 403)\n", exit=1)
    fixture_gh.reply(RATE_LIMIT, pools(0, 0))
    sleeps = []

    stderr = limit_failure(real_gh(fixture_gh, sleeps=sleeps))

    assert stderr == GITHUB_LIMIT_LINE % "2036-07-18T13:20:00Z" + "\n"
    assert fixture_gh.argvs() == [BODY, RATE_LIMIT]
    assert sleeps == []


def test_only_a_pool_at_zero_remaining_sets_the_reset(fixture_gh):
    fixture_gh.reply(BODY, stderr="API rate limit already exceeded\n", exit=1)
    fixture_gh.reply(RATE_LIMIT, pools(0, 12))

    assert "resets at 2033-05-18T03:33:20Z." in limit_failure(real_gh(fixture_gh))


@pytest.mark.parametrize("quota", [
    dict(stdout=pools(3, 4)),
    dict(stderr="HTTP 502: Bad Gateway\n", exit=1),
], ids=["no-exhausted-pool", "failed-read"])
def test_with_no_exhausted_pool_to_read_the_reset_is_15_minutes_on(fixture_gh, quota):
    fixture_gh.reply(BODY, stderr="API rate limit exceeded\n", exit=1)
    fixture_gh.reply(RATE_LIMIT, **quota)

    assert "resets at 2030-03-17T18:01:40Z." in limit_failure(real_gh(fixture_gh))


@pytest.mark.parametrize("wording", [SECONDARY, "was submitted too quickly", "HTTP 429: Too Many Requests"])
def test_a_secondary_limit_is_waited_out_and_retried_once(fixture_gh, wording):
    fixture_gh.reply(BODY, stderr=wording + "\n", exit=1)
    fixture_gh.reply(RATE_LIMIT, pools(0, 5))
    sleeps = []

    stderr = limit_failure(real_gh(fixture_gh, sleeps=sleeps))

    assert sleeps == [60.0]
    assert fixture_gh.argvs() == [BODY, BODY, RATE_LIMIT]
    assert stderr.startswith("orch: GitHub API rate limit reached - it resets at 2033-05-18T03:33:20Z.")


def test_a_secondary_limit_the_retry_clears_answers_the_retry(fixture_gh):
    fixture_gh.reply(BODY, "partial\n", SECONDARY + "\n", 1, then=[("Body.\n", "", 0)])
    sleeps = []

    assert real_gh(fixture_gh, sleeps=sleeps, ORCH_GH_LIMIT_WAIT="0.5").issue_body(5) == "Body."
    assert sleeps == [0.5]


def test_a_text_write_retried_after_a_secondary_limit_sends_the_same_bytes_again(fixture_gh):
    fixture_gh.reply(COMMENT, stderr=SECONDARY + "\n", exit=1, then=[(ISSUE_URL, "", 0)])
    sleeps = []

    real_gh(fixture_gh, sleeps=sleeps).issue_comment(5, "Retried.\n")

    assert fixture_gh.inputs() == [(COMMENT, b"Retried.\n"), (COMMENT, b"Retried.\n")]
    assert sleeps == [60.0]


def test_a_close_with_a_comment_is_a_compound_write_given_up_at_once(fixture_gh):
    argv = ["issue", "close", "5", "--reason", "completed", "--comment", "done"]
    fixture_gh.reply(argv, stderr=SECONDARY + "\n", exit=1)
    fixture_gh.reply(RATE_LIMIT, pools(0, 5))
    sleeps = []

    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh, sleeps=sleeps).issue_close(5, reason="completed", comment="done")

    assert failed.value.stderr.startswith("orch: GitHub API rate limit reached")
    assert fixture_gh.argvs() == [argv, RATE_LIMIT]
    assert sleeps == []


def test_a_pr_close_posts_its_comment_and_is_a_compound_write_given_up_at_once(fixture_gh):
    argv = ["pr", "close", "4", "--comment", "Closed by a redo.\n\nSee `orch/7-x-redo-1`."]
    fixture_gh.reply(argv, "", stderr=SECONDARY + "\n", exit=1, then=[("", "", 0)])
    fixture_gh.reply(RATE_LIMIT, pools(0, 5))
    sleeps = []
    gh = real_gh(fixture_gh, sleeps=sleeps)

    with pytest.raises(GhFailed) as failed:
        gh.pr_close(4, "Closed by a redo.\n\nSee `orch/7-x-redo-1`.")
    closed = gh.pr_close(4, "Closed by a redo.\n\nSee `orch/7-x-redo-1`.")

    assert failed.value.stderr.startswith("orch: GitHub API rate limit reached")
    assert closed is None
    assert fixture_gh.argvs() == [argv, RATE_LIMIT, argv]
    assert sleeps == []


@pytest.mark.parametrize("argv, close", [
    (["issue", "close", "5", "--reason", "completed"],
     lambda gh: gh.issue_close(5, reason="completed")),
    (["pr", "close", "5"], lambda gh: gh.pr_close(5)),
], ids=["an issue", "a PR"])
def test_a_bare_close_keeps_the_retry(fixture_gh, argv, close):
    fixture_gh.reply(argv, stderr=SECONDARY + "\n", exit=1, then=[("", "", 0)])

    close(real_gh(fixture_gh))

    assert fixture_gh.argvs() == [argv, argv]


def test_a_quota_read_meeting_a_limit_is_made_once(fixture_gh):
    fixture_gh.reply(BODY, stderr="API rate limit exceeded\n", exit=1)
    fixture_gh.reply(RATE_LIMIT, stderr=SECONDARY + "\n", exit=1)
    sleeps = []

    stderr = limit_failure(real_gh(fixture_gh, sleeps=sleeps))

    assert "resets at 2030-03-17T18:01:40Z." in stderr
    assert fixture_gh.argvs() == [BODY, RATE_LIMIT]
    assert sleeps == []


class OpenWait:
    """A re-callable wait the limit handling asks whether a limit wait fits:
    it answers <fits> and records each wait asked about."""

    def __init__(self, fits):
        self.fits = fits
        self.asked = []

    def limit_fits(self, seconds):
        self.asked.append(seconds)
        return self.fits


def test_a_limit_wait_the_open_wait_cannot_hold_gives_up_quietly(fixture_gh):
    fixture_gh.reply(BODY, stderr=SECONDARY + "\n", exit=1)
    sleeps = []
    gh = real_gh(fixture_gh, sleeps=sleeps, ORCH_GH_LIMIT_WAIT="30")
    gh.limits.wait = OpenWait(fits=False)

    assert limit_failure(gh) == ""
    assert gh.limits.wait.asked == [30.0]
    assert fixture_gh.argvs() == [BODY]
    assert sleeps == []


def test_a_limit_wait_the_open_wait_holds_is_waited_out_and_retried(fixture_gh):
    fixture_gh.reply(BODY, stderr=SECONDARY + "\n", exit=1, then=[("Body.\n", "", 0)])
    sleeps = []
    gh = real_gh(fixture_gh, sleeps=sleeps)
    gh.limits.wait = OpenWait(fits=True)

    assert gh.issue_body(5) == "Body."
    assert gh.limits.wait.asked == [60.0]
    assert sleeps == [60.0]


def test_a_no_wait_call_gives_up_at_once_on_a_first_secondary_limit(fixture_gh):
    fixture_gh.reply(BODY, stderr=SECONDARY + "\n", exit=1)
    fixture_gh.reply(RATE_LIMIT, pools(0, 5))
    sleeps = []
    gh = real_gh(fixture_gh, sleeps=sleeps)
    gh.limits.no_wait = True

    stderr = limit_failure(gh)

    assert stderr == GITHUB_LIMIT_LINE % "2033-05-18T03:33:20Z" + "\n"
    assert fixture_gh.argvs() == [BODY, RATE_LIMIT]
    assert sleeps == []


# --- the gh could not death --------------------------------------------------


def test_a_failed_call_dies_naming_the_action_gh_s_first_line_and_the_hint(fixture_gh, capsys):
    fixture_gh.reply(CLOSE_DUPLICATE, stderr="unknown flag: --duplicate-of\nUsage: gh issue close\n",
                     exit=1)
    gh = real_gh(fixture_gh)

    code, out, err = died_of(capsys, lambda: gh_or_die(
        "close issue #5", gh.issue_close, 5, comment="Dup.", duplicate_of=4,
        hint="--duplicate-of needs gh 2.102 or newer"))

    assert (code, out) == (1, "")
    assert err == ("orch: gh could not close issue #5: unknown flag: --duplicate-of"
                   " - --duplicate-of needs gh 2.102 or newer\n")


def test_a_failure_with_an_empty_first_line_dies_saying_gh_gave_no_reason(capsys):
    code, _, err = died_of(capsys, lambda: gh_die("read issue #5", "\nsecond line\n"))

    assert (code, err) == (1, "orch: gh could not read issue #5: gh gave no reason\n")


# --- a gh that cannot be started ----------------------------------------------


def no_gh(tmp_path):
    """A PATH directory holding no gh."""
    directory = tmp_path / "no-gh"
    directory.mkdir()
    return directory


def non_executable_gh(tmp_path):
    """A PATH directory whose one gh cannot be executed."""
    directory = tmp_path / "plain-gh"
    directory.mkdir()
    (directory / "gh").write_text("#!/bin/sh\nexit 0\n")
    (directory / "gh").chmod(0o644)
    return directory


MISSING_REASON = "gh could not be started (No such file or directory); run orch.sh doctor"
NOT_EXECUTABLE_REASON = "gh could not be started (Permission denied); run orch.sh doctor"

UNSTARTABLE = pytest.mark.parametrize("gh_dir, reason", [
    (no_gh, MISSING_REASON),
    (non_executable_gh, NOT_EXECUTABLE_REASON),
], ids=["missing", "not-executable"])


@UNSTARTABLE
def test_a_pinned_call_with_a_gh_that_cannot_be_started_raises_the_reason(
        fixture_gh, tmp_path, gh_dir, reason):
    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh, path=gh_dir(tmp_path)).issue_body(5)
    assert failed.value.stderr == reason


@UNSTARTABLE
def test_a_gh_that_cannot_be_started_dies_naming_the_action_the_reason_and_the_hint(
        fixture_gh, tmp_path, capsys, gh_dir, reason):
    gh = real_gh(fixture_gh, path=gh_dir(tmp_path))

    code, out, err = died_of(capsys, lambda: gh_or_die(
        "read issue #5", gh.issue_body, 5, hint="check the issue number"))

    assert (code, out) == (1, "")
    assert err == "orch: gh could not read issue #5: " + reason + " - check the issue number\n"


def test_gh_or_reason_hands_back_a_gh_that_cannot_be_started_as_its_reason(
        fixture_gh, tmp_path):
    gh = real_gh(fixture_gh, path=no_gh(tmp_path))

    assert gh_or_reason(gh.issue_body, 5) == (None, MISSING_REASON)


def test_the_unpinned_token_owner_read_with_no_gh_raises_the_reason(fixture_gh, tmp_path):
    with pytest.raises(GhFailed) as failed:
        real_gh(fixture_gh, origin=None, path=no_gh(tmp_path)).api_user()
    assert failed.value.stderr == MISSING_REASON


# --- the one unparsed-answer path ---------------------------------------------


def unparsed_answer(*_args, **_kwargs):
    raise Unparsed("not an issue object")


def test_an_unparsed_answer_with_no_message_of_its_own_dies_as_any_gh_failure(capsys):
    code, out, err = died_of(capsys, lambda: gh_or_die(
        "read issue #5", unparsed_answer, 5, hint="ask again", code=2))

    assert (code, out, err) == (
        2, "", "orch: gh could not read issue #5: not an issue object - ask again\n")


def test_an_unparsed_answer_dies_with_the_unparsed_message_and_the_given_code(capsys):
    code, out, err = died_of(capsys, lambda: gh_or_die(
        "read issue #5", unparsed_answer, 5, hint="ask again", code=2,
        unparsed="could not read issue #5: it did not parse"))

    assert (code, out, err) == (2, "", "orch: could not read issue #5: it did not parse\n")


def bad_gateway(*_args, **_kwargs):
    raise GhFailed("HTTP 502: Bad Gateway\n")


def test_a_plain_gh_failure_ignores_the_unparsed_message(capsys):
    code, out, err = died_of(capsys, lambda: gh_or_die(
        "read the body of issue #5", bad_gateway, 5, code=2,
        unparsed="could not read issue #5: it did not parse"))

    assert (code, out, err) == (
        2, "", "orch: gh could not read the body of issue #5: HTTP 502: Bad Gateway\n")


def test_gh_or_reason_returns_answer_unparsed_or_gh_reason():
    def body(number, *, kind):
        return "%s #%s" % (kind, number)

    def failing(stderr):
        raise GhFailed(stderr)

    assert gh_or_reason(body, 5, kind="pr") == ("pr #5", "")
    assert gh_or_reason(unparsed_answer, 5) == (None, "")
    assert gh_or_reason(failing, "HTTP 502: Bad Gateway\nretry later\n") == (
        None, "HTTP 502: Bad Gateway")
    assert gh_or_reason(failing, "\nsecond line\n") == (None, "gh gave no reason")


# --- the claim delete ------------------------------------------------------------


def origin_gone(origin):
    """Moves the bare repository at <origin> aside, so its URL no longer
    resolves: one rename, never a delete, since a rename is safe however git
    is configured, with its background maintenance on or off."""
    os.rename(str(origin), "%s.gone" % origin)


def claims_on(origin):
    return run_git(origin, "for-each-ref", "--format=%(refname)", "refs/orch/claims/")


def test_a_held_claim_is_deleted_from_origin(claims):
    origin, _, gh = claims

    assert gh.claim_delete(5) is None
    assert claims_on(origin) == "refs/orch/claims/12\nrefs/orch/claims/9"


def test_a_claim_origin_does_not_hold_counts_as_freed(claims):
    origin, _, gh = claims

    assert gh.claim_delete(3) is None
    assert claims_on(origin) == (
        "refs/orch/claims/12\nrefs/orch/claims/5\nrefs/orch/claims/9")


def test_any_other_push_failure_fails_the_delete_with_git_s_reason(claims):
    origin, _, gh = claims
    origin_gone(origin)

    with pytest.raises(GhFailed) as failed:
        gh.claim_delete(5)

    assert failed.value.stderr == "fatal: '%s' does not appear to be a git repository\n" % origin


# --- the claim list -------------------------------------------------------------


def claim_pushed(root, n, host, pid, phase, started):
    """A claim on issue #<n> pushed to origin from the clone at <root>, its
    commit message as the adapter's claim_create writes it."""
    run_git(root, "commit", "-q", "--allow-empty", "-m", "orch claim %d" % n, "-m",
            "host: %s\npid: %s\nphase: %s\nstarted: %s" % (host, pid, phase, started))
    run_git(root, "push", "-q", "origin", "HEAD:refs/orch/claims/%d" % n)


@pytest.fixture(scope="module")
def claims_template(tmp_path_factory):
    """The claims fixture's repositories, a bare origin.git and its clone,
    built once for the module: their directory."""
    base = tmp_path_factory.mktemp("claims")
    root = base / "clone"
    origin_clone(base / "origin.git", root)
    claim_pushed(root, 12, "thirdhost", 7, "review", "2020-01-01T00:00:00Z")
    claim_pushed(root, 5, "otherhost", 5, "spec", "2021-01-01T00:00:00Z")
    claim_pushed(root, 9, "myhost", 1, "implement", "2022-01-01T00:00:00Z")
    return base


@pytest.fixture
def claims(claims_template, tmp_path):
    """A clone of a bare origin under tmp_path, origin holding claims on
    #12, #5 and #9, made in that order, both copied from claims_template:
    (origin's path, the clone's path, the real adapter on the clone)."""
    origin = copied_origin(claims_template, tmp_path, "clone")
    root = tmp_path / "clone"
    return origin, root, Gh(RepoPin({}, Git(cwd=str(root))), {})


def test_the_claim_list_reads_each_claim_s_message_in_issue_order(claims):
    _, _, gh = claims

    assert gh.claim_list() == [
        ClaimRow("5", "otherhost", "5", "spec", "2021-01-01T00:00:00Z"),
        ClaimRow("9", "myhost", "1", "implement", "2022-01-01T00:00:00Z"),
        ClaimRow("12", "thirdhost", "7", "review", "2020-01-01T00:00:00Z"),
    ]


def test_the_claim_list_prunes_a_claim_freed_since_the_last_fetch(claims):
    origin, root, gh = claims
    gh.claim_list()
    run_git(origin, "update-ref", "-d", "refs/orch/claims/9")

    assert [row.issue for row in gh.claim_list()] == ["5", "12"]


def test_a_claim_message_missing_a_field_reads_it_as_empty(claims):
    _, root, gh = claims
    run_git(root, "commit", "-q", "--allow-empty", "-m", "orch claim 3", "-m", "host: lone")
    run_git(root, "push", "-q", "origin", "HEAD:refs/orch/claims/3")

    assert gh.claim_list()[0] == ClaimRow("3", "lone", "", "", "")


def test_a_claim_list_origin_cannot_answer_fails_with_git_s_reason(claims):
    origin, _, gh = claims
    origin_gone(origin)

    with pytest.raises(GhFailed) as failed:
        gh.claim_list()

    assert failed.value.stderr.startswith(
        "fatal: '%s' does not appear to be a git repository\n" % origin)


# --- the claim create -------------------------------------------------------------


def test_a_claim_create_pushes_a_claim_the_claim_list_reads_back(claims):
    _, root, gh = claims
    git_identity(root)

    assert gh.claim_create(7, "review", 42, "thishost", "2026-03-04T05:06:07Z") is True
    assert ClaimRow("7", "thishost", "42", "review", "2026-03-04T05:06:07Z") in gh.claim_list()


def test_a_claim_create_on_an_issue_origin_holds_a_claim_on_loses_the_race(claims):
    _, root, gh = claims
    git_identity(root)

    assert gh.claim_create(5, "review", 42, "thishost", "2026-03-04T05:06:07Z") is False
    assert ClaimRow("5", "otherhost", "5", "spec", "2021-01-01T00:00:00Z") in gh.claim_list()


def test_a_claim_create_origin_cannot_take_fails_with_git_s_reason(claims):
    origin, root, gh = claims
    git_identity(root)
    origin_gone(origin)

    with pytest.raises(GhFailed) as failed:
        gh.claim_create(7, "spec", 1, "thishost", "2026-03-04T05:06:07Z")

    assert failed.value.stderr == "fatal: '%s' does not appear to be a git repository\n" % origin


def claims_of(host, *issues):
    """A claim on each of <issues> by <host>, as claims_create takes them."""
    return [ClaimRow(str(issue), host, "42", "merge", "2026-03-04T05:06:07Z") for issue in issues]


def test_claims_created_together_are_each_read_back_by_the_claim_list(claims):
    _, root, gh = claims
    git_identity(root)
    taken = claims_of("thishost", 7, 8)

    assert gh.claims_create(taken) is True
    assert [row for row in gh.claim_list() if row.host == "thishost"] == taken


def test_claims_created_together_are_none_taken_where_origin_holds_one(claims):
    _, root, gh = claims
    git_identity(root)

    assert gh.claims_create(claims_of("thishost", 7, 5)) is False
    assert [row.issue for row in gh.claim_list()] == ["5", "9", "12"]


def test_claims_origin_cannot_take_fail_together_with_git_s_reason(claims):
    origin, root, gh = claims
    git_identity(root)
    origin_gone(origin)

    with pytest.raises(GhFailed) as failed:
        gh.claims_create(claims_of("thishost", 7, 8))

    assert failed.value.stderr == "fatal: '%s' does not appear to be a git repository\n" % origin
