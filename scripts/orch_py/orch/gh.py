"""The gh adapter (ADR-0033): the one place the orch package runs `gh`, the
failure contract its callers die by, and the factory that picks the real
adapter or the store-backed fake.

Every GitHub call goes through an operation named for what its callers need.
Each owns gh's flags and --jq expressions and answers in Python values; a gh
failure raises GhFailed carrying gh's stderr. A gh that cannot be started -
missing from the PATH, or not executable - is a gh failure too: its GhFailed's
stderr is the one-line reason, "gh could not be started (<strerror>); run
orch.sh doctor". Every answer the operation cannot parse - its JSON, a
listing's record or line, a count, a URL - raises Unparsed, the one
unparsed-answer path: a GhFailed whose stderr is its message, so it dies like
any gh failure wherever no caller handles it apart.
A caller dies through gh_or_die - naming its own words for an unparsed
answer, where it has them, in its `unparsed` message - or gh_die; it hands
the failure back through gh_or_reason, the non-dying form, which answers
(answer, reason), or reacts another way through gh_reason; a caller reacting
to an unparsed answer apart catches Unparsed above its GhFailed arm. KeptRead
makes a read once for the steps that share it, and keeps its answer or its
GhFailed. The CI-evidence reads take gh api's whole answer, as the bash review noun did
while it stood, and read it here the way its jq expression did, so an error
body GitHub answers with is read too. The claim operations - the claim list, the
claim create, the create of several claims in one push and the claim delete -
are the ones the real adapter makes through git rather than gh, as the bash
adapter's were: a claim is a ref on origin.
The eight body-taking writes - the issue create, the issue body edit, the
issue comment and its URL-answering twin, the PR create, the PR comment, its
edit and the PR body edit - take the body as text, and the adapter alone decides
how it reaches gh: on gh's standard input, read by `--body-file -`, or by gh
api's `-F body=@-` for the comment edit. A caller
makes no file for a body.

The real adapter, Gh, reproduces the bash gh adapter's guard: every call is
pinned to the repo (orch.repo), dying with the remedy when none resolves, and
a failed call goes through the rate-limit handling, Limits, which the fake's
injected failures go through too.
The three calls the autopilot container makes before any clone exists - the
credential helper setup, the token owner read and the clone - are the
exception: unpinned, they never read the pin, and run outside that handling.

Four departures from the bash gh adapter, in what a failure's reason says and
in how a listing and an issue are read. First, a gh that cannot be started is
reported as `gh could not be started (<why>); run orch.sh doctor`, where bash
gave the shell's error. Second, the rate-limit line in an autopilot process
names the reset the GitHub limit pause records, an hour ahead at most, where
bash's named the one it read. Third, every `gh pr list` listing is read to the
issue-list limit (pr_list_limit) and warns when it is cut there, where bash cut
some at gh's own default and warned of none. Fourth, an issue read whose answer
does not parse is a failed read, where bash took its lines as they came.

adapter() is the factory: the fake (orch.gh_fake) whenever ORCH_GH_FAKE_STORE
is set, else the real adapter.
"""
from __future__ import annotations

import functools
import json
import os
import re
import subprocess
import sys
import time
from typing import (
    Callable,
    Dict,
    Generic,
    List,
    Mapping,
    NamedTuple,
    NoReturn,
    Optional,
    Sequence,
    Set,
    Tuple,
    Type,
    TypeVar,
    Union,
)
from urllib.parse import quote

from orch.autopilot_session import epoch_iso, github_limit_record, iso_epoch
from orch.common import die, lines_of, message_line, plain_number, warn
from orch.git import NO_GIT_REASON, Git, GitFailure, git_push_reason, git_push_ref_held
from orch.jq import JqUnreadable, jq_alternative, jq_field, jq_tostring
from orch.repo import REPO_REMEDY, RepoPin, api_url_repo, owner_name, same_repo

T = TypeVar("T")

# The trimmed issue object issue_json answers: every other field gh answers
# with is dropped, so the shape does not change with gh's version.
ISSUE_JSON_JQ = "{number, title, body, labels: [.labels[].name]}"

# A parent's sub-issues as sub_issues reads them.
# GitHub can leave the dependency summary off an issue; its blocker field is then
# empty rather than a count. The close reason is GitHub's state_reason as given,
# empty where it gives none. The last two fields are the sub-issue's repository
# URL and its parent's issue URL, whose repositories tell a foreign link.
SUB_ISSUES_JQ = ('.[] | "\\(.number)\\t\\(.state | ascii_upcase)\\t'
                 '\\(.issue_dependencies_summary.blocked_by // "")\\t\\(.state_reason // "")\\t'
                 '\\(.repository_url // "")\\t\\(.parent_issue_url // "")"')

# An issue's blockers as blockers reads them, refusing a foreign one: each
# one's number and its repository URL, whose repository tells a foreign link.
BLOCKERS_JQ = '.[] | "\\(.number)\\t\\(.repository_url // "")"'

# An issue's own repository URL and its parent's issue URL as issue_parent reads
# them, whose repositories tell a foreign parent; the latter is empty where the
# issue has no parent.
ISSUE_PARENT_JQ = '"\\(.repository_url // "")\\t\\(.parent_issue_url // "")"'

# An issue's state and id as issue_state_keeping_id reads them from its REST
# object, which holds a pull_request only for a pull request's number.
ISSUE_STATE_ID_JQ = ('[if has("pull_request") then "PULL" else (.state | ascii_upcase) end, .id]'
                     ' | tojson')

# An issue's authorship as the trust rule reads it - its author's login and
# authorAssociation, its body's last editor and its title's latest renamer -
# selected once, so the named and listed trust paths read the same fields: the
# GraphQL selection, and the --jq fields that read each, "" where GitHub
# answers none.
AUTHORSHIP_SELECTION = (
    "author { login } authorAssociation editor { login } timelineItems(last: 1,"
    " itemTypes: [RENAMED_TITLE_EVENT]) { nodes { ... on RenamedTitleEvent {"
    " actor { login } } } }"
)
AUTHORSHIP_JQ_FIELDS = (
    '(.author.login // ""), (.authorAssociation // ""), (.editor.login // ""),'
    ' (.timelineItems.nodes[0].actor.login // "")'
)

# The GraphQL query and --jq behind issue_authorship: one line, so a logged
# argv stays one line.
ISSUE_AUTHORSHIP_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner:"
    " $owner, name: $name) { issue(number: $number) { " + AUTHORSHIP_SELECTION
    + " } } }"
)
ISSUE_AUTHORSHIP_JQ = ".data.repository.issue | " + AUTHORSHIP_JQ_FIELDS


# --- a listing, declared once ------------------------------------------------


def _json_number(value: object) -> bool:
    """Whether a decoded JSON value is a number as a builder takes one: an
    integer, never a boolean, at least 0."""
    return type(value) is int and value >= 0


def _json_strings(value: object) -> bool:
    """Whether a decoded JSON value is a list of strings."""
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _json_string(value: object) -> bool:
    """Whether a decoded JSON value is a string."""
    return isinstance(value, str)


def _json_flag(value: object) -> bool:
    """Whether a decoded JSON value is a boolean."""
    return type(value) is bool


def _json_list(value: object) -> bool:
    """Whether a decoded JSON value is a list, whatever it holds."""
    return isinstance(value, list)


class Column(NamedTuple):
    """One column of a Listing: its GitHub field, as --json names it, its --jq
    projection, the check its decoded value passes, and the conversion of that
    value to its record's field, None where the value stands as it is."""

    field: str
    projection: str
    check: Callable[[object], bool]
    convert: Optional[Callable] = None


def number_column(field: str) -> Column:
    """A number."""
    return Column(field, "." + field, _json_number)


def string_column(field: str) -> Column:
    """A string GitHub never leaves null."""
    return Column(field, "." + field, _json_string)


def nullable_string_column(field: str) -> Column:
    """A string, a null read as ""."""
    return Column(field, '(.%s // "")' % field, _json_string)


def body_column(field: str) -> Column:
    """A body, a null read as "", its trailing newlines dropped."""
    return nullable_string_column(field)._replace(convert=lambda body: body.rstrip("\n"))


def flag_column(field: str) -> Column:
    """A boolean."""
    return Column(field, "." + field, _json_flag)


def label_names_column(field: str) -> Column:
    """A list of labels, as their names."""
    return Column(field, "[.%s[].name]" % field, _json_strings)


def commit_column(field: str) -> Column:
    """A commit, as its SHA, a null read as ""."""
    return Column(field, '(.%s.oid // "")' % field, _json_string)


def check_buckets_column(field: str) -> Column:
    """A list of checks, as a tuple of their buckets (check_bucket): a check
    run's conclusion, "" while it runs, or a commit status's state."""
    return Column(field, "[.%s[]? | .conclusion // .state]" % field, _json_strings,
                  lambda states: tuple(map(check_bucket, states)))


class Listing(Generic[T]):
    """A `gh issue list` or `gh pr list` listing that answers records,
    declared once, under its record class: a NamedTuple <record> and a Column
    for each of its fields, passed by the field's name and in the fields'
    order. <args> is the listing's --json and --jq arguments, the four argv
    tokens its operation passes gh. Any other columns raise TypeError, so a
    wrong declaration fails at import."""

    def __init__(self, record: Type[T], /, **columns: Column) -> None:
        if tuple(columns) != record._fields:
            raise TypeError(
                "a Listing's columns must be its record's fields, in order: %s has %s; given %s"
                % (record.__name__, ", ".join(record._fields), ", ".join(columns)))
        self._record = record
        self._columns = tuple(columns.values())
        fields = ",".join(column.field for column in self._columns)
        projections = ", ".join(column.projection for column in self._columns)
        self.args = ("--json", fields, "--jq", ".[] | [" + projections + "] | tojson")

    def row(self, value: object) -> T:
        """One decoded array of the listing as its record. Raises Unparsed "gh
        answered a listing that does not parse" on a value that is not one."""
        values = _json_fields(value, *(column.check for column in self._columns))
        return self._record(*(
            column.convert(item) if column.convert else item
            for column, item in zip(self._columns, values)))

    def rows(self, text: str) -> List[T]:
        """The listing's JSON-lines answer as its records, in order. Raises
        Unparsed "gh answered a listing that does not parse" on a line that is
        not one."""
        return json_rows(text, self.row)


# --- the records --------------------------------------------------------------


class IssueRow(NamedTuple):
    """One issue of a titled listing: its number, its state as GitHub
    answered it (never assumed from the listing's open-only filter), its
    title, its labels, the number of the issue it is a sub-issue of, None
    where it has no parent or one in another repository, and the issues it is
    blocked by, open or closed, in GitHub's order."""

    number: int
    state: str
    title: str
    labels: List[str]
    parent: Optional[int]
    blockers: List[ListedBlocker]


class StateRow(NamedTuple):
    """One issue of a state listing: its number, its state as GitHub
    answered it (never assumed from the listing's open-only filter), its
    title, its labels, its page's URL and the UTC timestamp of its last
    change, a new comment or label included."""

    number: int
    state: str
    title: str
    labels: List[str]
    url: str
    updated_at: str


STATE_ROW_LISTING = Listing(
    StateRow,
    number=number_column("number"),
    state=string_column("state"),
    title=string_column("title"),
    labels=label_names_column("labels"),
    url=string_column("url"),
    updated_at=string_column("updatedAt"),
)


class Authorship(NamedTuple):
    """An issue's authorship as the trust rule reads it, in AUTHORSHIP_JQ_FIELDS'
    order: its author's login and authorAssociation, the login of its body's
    last editor and of its title's latest renamer - each "" where GitHub
    answers none."""

    author: str
    association: str
    editor: str
    renamer: str


class ListedBlocker(NamedTuple):
    """One issue a listed issue is blocked by, a foreign one included: its
    number, the <owner>/<name>#<n> of one of another repository than the Repo,
    or None, and its state word, as IssueBlocker's."""

    number: int
    foreign: Optional[str]
    state: str


class CandidateRow(NamedTuple):
    """One open issue of the candidates listing, carrying every field a
    quick autopilot's candidate line reads: its number, its state as GitHub answered
    it, its labels, its Authorship, the number of the issue it is a
    sub-issue of, None where it has no parent or one in another
    repository, and the issues it is blocked by, open or closed, in GitHub's
    order."""

    number: int
    state: str
    labels: List[str]
    authorship: Authorship
    parent: Optional[int]
    blockers: List[ListedBlocker]


# A row of a listing that carries each issue's parent.
ParentedRow = TypeVar("ParentedRow", IssueRow, CandidateRow)


class LabelledBody(NamedTuple):
    """One issue of a listing with bodies: its number, its labels, and its
    body, carriage returns kept and trailing newlines dropped."""

    number: int
    labels: List[str]
    body: str


LABELLED_BODY_LISTING = Listing(
    LabelledBody,
    number=number_column("number"),
    labels=label_names_column("labels"),
    body=body_column("body"),
)


class AuthoredIssue(NamedTuple):
    """One issue of a listing that tells who wrote it: its number, its state
    word, as IssueBlocker's, its Authorship, by which the trust rule judges it,
    and its body as GitHub stores it, carriage returns kept."""

    number: int
    state: str
    authorship: Authorship
    body: str


# The completed close reason, spelt alike in gh's --reason and GitHub's
# state_reason.
COMPLETED = "completed"


class SubIssue(NamedTuple):
    """One sub-issue of a parent: its number, OPEN or CLOSED, the count of
    its blockers still open - None where GitHub gave no dependency summary,
    never a stand-in zero - and its close reason, GitHub's state_reason as
    given (completed, not_planned, duplicate, or reopened for an issue
    reopened after a close), "" where GitHub gives none."""

    number: int
    state: str
    open_blockers: Optional[int]
    close_reason: str


class Blocker(NamedTuple):
    """One issue another is blocked by: its number and the owner/name of the
    repository it lives in, as GitHub spells it."""

    number: int
    repository: str


class ClosingPr(NamedTuple):
    """One merged PR that closed an issue: its number, the <owner>/<name>#<n>
    of one of another repository than the Repo, or None, the base branch it
    merged into and its merge commit's SHA."""

    number: int
    foreign: Optional[str]
    base: str
    merge_commit: str


class IssueBlocker(NamedTuple):
    """One issue another is blocked by, a foreign one included: its number,
    the <owner>/<name>#<n> of one of another repository than the Repo, or
    None, its state - open, or why it closed: completed, which a close GitHub
    gives no reason for reads as too, not-planned or duplicate - its title
    and the merged PRs that closed it."""

    number: int
    foreign: Optional[str]
    state: str
    title: str
    closing_prs: List[ClosingPr]


class FlowRow(NamedTuple):
    """One flow issue as a tick reads it, listed or on its own: its number,
    its state as GitHub answered it (never assumed from the listing's
    open-only filter), its title, its labels and the issues it is blocked by,
    open or closed, in GitHub's order."""

    number: int
    state: str
    title: str
    labels: List[str]
    blockers: List[ListedBlocker]


class ParentLink(NamedTuple):
    """An issue's parent as a read of the issue answers it: its number, or
    None where the issue has none or a foreign one, and the
    <owner>/<name>#<n> of a foreign one, or None."""

    number: Optional[int]
    foreign: Optional[str]


NO_PARENT = ParentLink(None, None)


class ListedPr(NamedTuple):
    """One PR of the open PRs from a branch: its number, whether it is a
    draft, and whether it comes from a fork (isCrossRepository)."""

    number: int
    draft: bool
    cross_repository: bool


LISTED_PR_LISTING = Listing(
    ListedPr,
    number=number_column("number"),
    draft=flag_column("isDraft"),
    cross_repository=flag_column("isCrossRepository"),
)


class PrStateRefs(NamedTuple):
    """One PR's state and refs: its state - OPEN, CLOSED or MERGED - whether
    it is a draft, its head SHA, its head branch and its base branch, each of
    the three "" where GitHub leaves it unset."""

    state: str
    draft: bool
    head_oid: str
    head: str
    base: str


class ApprovalPr(NamedTuple):
    """One PR as a merge approval reads it: its state - OPEN, CLOSED or
    MERGED - whether it is a draft, its head SHA, its base branch and its
    labels."""

    state: str
    draft: bool
    head_oid: str
    base: str
    labels: List[str]


class AuthoredPr(NamedTuple):
    """One PR as the merge queue reads a batch PR: its state - OPEN, CLOSED or
    MERGED - its base branch, its head SHA, the login of its <author>, "" for a deleted user, and
    its <body>."""

    state: str
    base: str
    head_oid: str
    author: str
    body: str


class Commit(NamedTuple):
    """One commit of a comparison: its SHA and its message's first line."""

    sha: str
    subject: str


class Comparison(NamedTuple):
    """A head compared with a base commit: whether the head contains the
    base, and the commits the head has and the base does not, in GitHub's
    order."""

    contains: bool
    commits: List[Commit]


class Mergeability(NamedTuple):
    """What GitHub finds of merging a PR: whether it has <computed> that yet,
    and whether the base branch's protection has it <blocked>, whoever
    merges."""

    computed: bool
    blocked: bool


class Merged(NamedTuple):
    """GitHub's answer that it merged a PR: the merge <commit> it names, ""
    where it names none."""

    commit: str


class PrLook(NamedTuple):
    """One PR as the merge queue looks at it between two ticks: its state -
    OPEN, CLOSED or MERGED - its head SHA, its labels, its Mergeability, and its
    checks: the ones its base's protection requires, <required>, and all of
    them, <checks>."""

    state: str
    head_oid: str
    labels: List[str]
    mergeability: Mergeability
    required: List[Check]
    checks: List[Check]


class MergeRefusal(NamedTuple):
    """GitHub's refusal to merge a PR: whether it refused because the PR's
    head is no longer the commit named (<head_moved>), and its <reason>."""

    head_moved: bool
    reason: str


class LabelAddition(NamedTuple):
    """One adding of a label: the login of who added it - "" for a deleted
    user - and when, a UTC timestamp."""

    login: str
    at: str


class LabelledPr(NamedTuple):
    """One PR of the open PRs carrying a label: its number, its title, its head
    branch, whether it comes from a fork (isCrossRepository), the PR as
    pr_for_approval reads it, the latest adding of the label - None where it is not among the
    PR's newest label events, LISTED_LABEL_EVENTS of them - and its newest
    comments, LISTED_COMMENTS at the most, oldest first and as pr_comments
    answers them."""

    number: int
    title: str
    head: str
    cross_repository: bool
    pr: ApprovalPr
    added: Optional[LabelAddition]
    comments: List[dict]


class OpenPrBody(NamedTuple):
    """One PR of the open PRs with their bodies: its number, its body -
    every trailing newline dropped - and whether it comes from a fork
    (isCrossRepository)."""

    number: int
    body: str
    cross_repository: bool


OPEN_PR_BODY_LISTING = Listing(
    OpenPrBody,
    number=number_column("number"),
    body=body_column("body"),
    cross_repository=flag_column("isCrossRepository"),
)


class MergedPrHead(NamedTuple):
    """One PR of the merged PRs from a branch: its number, its head SHA - ""
    where GitHub gave none - and whether it comes from a fork
    (isCrossRepository)."""

    number: int
    head_oid: str
    cross_repository: bool


MERGED_PR_HEAD_LISTING = Listing(
    MergedPrHead,
    number=number_column("number"),
    head_oid=nullable_string_column("headRefOid"),
    cross_repository=flag_column("isCrossRepository"),
)


class MergedPrCreated(NamedTuple):
    """One PR of the merged PRs from a head branch into a base branch: its
    number, its creation time (a UTC timestamp) and whether it comes from a
    fork (isCrossRepository)."""

    number: int
    created_at: str
    cross_repository: bool


MERGED_PR_CREATED_LISTING = Listing(
    MergedPrCreated,
    number=number_column("number"),
    created_at=string_column("createdAt"),
    cross_repository=flag_column("isCrossRepository"),
)


class OpenPr(NamedTuple):
    """One PR of the open PRs with their mergeability and CI state: its
    number, its head branch, its base branch, its head SHA, its mergeability -
    gh's MERGEABLE, CONFLICTING or UNKNOWN - its labels, the <buckets> of its
    head's checks, required or not, a superseded run's among them, whether it is
    a <draft> and whether it comes from a fork (isCrossRepository). GitHub lists
    at most the first 100 checks of a PR here."""

    number: int
    head: str
    base: str
    head_oid: str
    mergeable: str
    labels: List[str]
    buckets: Tuple[str, ...]
    draft: bool
    cross_repository: bool


OPEN_PR_LISTING = Listing(
    OpenPr,
    number=number_column("number"),
    head=string_column("headRefName"),
    base=string_column("baseRefName"),
    head_oid=string_column("headRefOid"),
    mergeable=string_column("mergeable"),
    labels=label_names_column("labels"),
    buckets=check_buckets_column("statusCheckRollup"),
    draft=flag_column("isDraft"),
    cross_repository=flag_column("isCrossRepository"),
)


class MergedPr(NamedTuple):
    """One PR of the merged PRs with their closing issues: its number, its
    head branch, its merge time (a UTC timestamp, "" where GitHub gave
    none), its closing issues - the numbers of the Repo's own issues among
    its closingIssuesReferences, one of another repository left out, empty
    for none - whether it comes from a fork (isCrossRepository) and the SHA
    of the commit that merged it, "" where GitHub gave none."""

    number: int
    head: str
    merged_at: str
    closing: Tuple[int, ...]
    cross_repository: bool
    merge_commit: str


class ClosingReference(NamedTuple):
    """One issue a PR's closingIssuesReferences names: its number and the
    owner/name of the repository it lives in, as GitHub spells it."""

    number: int
    repository: str


# A PR's closing references as both merged-PR reads select them, each as
# closing_reference takes it. The owner's login and the repository's name stay
# apart, so that a missing one is seen rather than joined into a name.
CLOSING_REFERENCES_JQ = ("[.closingIssuesReferences[]"
                         " | [.number, .repository.owner.login, .repository.name]]")


def closing_reference(value: object) -> ClosingReference:
    """One decoded [number, owner login, repository name] array of
    CLOSING_REFERENCES_JQ as its ClosingReference. Raises Unparsed "gh
    answered a listing that does not parse" on a value that is not one, a
    missing login or name included, which is never read as the Repo's."""
    number, owner, name = _json_fields(
        value, _json_number, _json_filled_string, _json_filled_string)
    return ClosingReference(number, "%s/%s" % (owner, name))


class MergedPrAnswer(NamedTuple):
    """One merged PR as GitHub answers it: MergedPr's facts, but with every
    closing reference, those to issues of another repository included."""

    number: int
    head: str
    merged_at: str
    closing: List[ClosingReference]
    cross_repository: bool
    merge_commit: str


MERGED_PR_LISTING = Listing(
    MergedPrAnswer,
    number=number_column("number"),
    head=string_column("headRefName"),
    merged_at=nullable_string_column("mergedAt"),
    closing=Column("closingIssuesReferences", CLOSING_REFERENCES_JQ, _json_list,
                   lambda references: [closing_reference(value) for value in references]),
    cross_repository=flag_column("isCrossRepository"),
    merge_commit=commit_column("mergeCommit"),
)


# The GraphQL query behind pr_commits_checked, as the bash adapter had it: one
# line, so a logged argv stays one line. A rollup's contexts are the commit's check runs
# and commit statuses together; null where it has none.
PR_COMMITS_CHECKED_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner,"
    " name: $name) { pullRequest(number: $number) { baseRef { target { ... on Commit {"
    " statusCheckRollup { contexts { totalCount } } } } } commits(first: 100) { nodes {"
    " commit { oid statusCheckRollup { contexts { totalCount } } } } } } } }"
)

# What pr_commits_checked answers: the base tip's "yes" or "no" - "" where
# GitHub holds no base ref - then each commit's SHA and its "yes" or "no",
# oldest first, as text: a caller judges an answer that is neither.
CommitsChecked = Tuple[str, List[Tuple[str, str]]]


class ClaimRow(NamedTuple):
    """One claim on origin, as its claim commit's message records it: the
    issue it claims, and the host, pid, phase and start time - each "" where
    the message holds no such line."""

    issue: str
    host: str
    pid: str
    phase: str
    started: str


class Check(NamedTuple):
    """One check of a PR: its bucket - pass, fail, pending,
    skipping or cancel - its name and its link, "" for a check that has
    none."""

    bucket: str
    name: str
    link: str


class CommitCheck(NamedTuple):
    """One check of a commit, by its latest run: a Check's fields, and when
    that run's check suite was <created>, or the commit status itself - when a
    push or a PR triggered it, which a rerun keeps. <first_created> is the
    earliest such time among all the check's runs, before <created> where it
    was triggered more than once. Each is "" where GitHub gives no time.
    <attempt> is the attempt number of the Actions run behind it, above 1 once
    that run was rerun, None for a check outside Actions."""

    bucket: str
    name: str
    link: str
    created: str
    first_created: str
    attempt: Optional[int]


class Checks(list):
    """A PR's checks as pr_checks answers them, a list of Check in gh's
    order. <reported> is gh's own line where it answered none by saying so -
    "no checks reported on the '<branch>' branch", its stderr - and "" for
    any other answer: what review rerun's no-checks death quotes."""

    def __init__(self, checks: Sequence[Check] = (), reported: str = "") -> None:
        super().__init__(checks)
        self.reported = reported


# gh pr checks's exit for pending checks, which still answers the JSON.
CHECKS_PENDING_EXIT = 8
# gh's stderr where a PR has no checks, or no required ones.
_NO_CHECKS = re.compile(r"no checks reported|no required checks")
CHECKS_UNPARSED = "gh pr checks answered with something jq could not read\n"


# --- the failure contract ----------------------------------------------------


class GhFailed(Exception):
    """A failed gh call: <stderr> is gh's own error, or the rate-limit
    message that replaced it; <stdout> what gh printed all the same, "" where
    the failure is no gh run's - GitHub's error body, for `gh api`. Unparsed,
    an answer that does not parse, is one too: an `except GhFailed` arm
    catches it. So is a blocker listing's refusal of a foreign link, whose
    <stderr> is its message."""

    def __init__(self, stderr: str, stdout: str = "") -> None:
        super().__init__(stderr)
        self.stderr = stderr
        self.stdout = stdout


class Unparsed(GhFailed):
    """gh succeeded but the operation cannot parse its answer - its JSON, a
    listing's record or line, a count, a URL: the one unparsed-answer path.
    A GhFailed whose <stderr> is <message> and whose <stdout> is "", so one
    no caller handles apart dies "gh could not <what>: <message>"; a caller
    reacting to it apart catches it above its GhFailed arm."""

    def __init__(self, message: str) -> None:
        super().__init__(message)


class KeptRead(Generic[T]):
    """The GitHub read <read>, made when its value is first asked for and kept,
    a failure too, for every later ask. <read> never answers None; an empty
    answer is a value like any other."""

    def __init__(self, read: Callable[[], T]) -> None:
        self._read = read
        # None where nothing is kept.
        self._kept: Optional[Union[T, GhFailed]] = None

    def value(self) -> T:
        """The value kept, read now where nothing is. Raises the GhFailed the
        read raised, again on every ask."""
        if self._kept is None:
            try:
                self._kept = self._read()
            except GhFailed as failed:
                self._kept = failed
        if isinstance(self._kept, GhFailed):
            raise self._kept
        return self._kept

    def keep(self, value: T) -> None:
        """Keeps <value> in place of what is kept."""
        self._kept = value

    def drop(self) -> None:
        """Drops what is kept, so that the next ask reads again."""
        self._kept = None


def gh_reason(stderr: str) -> str:
    """The reason a failed gh call gives: the first line of its stderr, or
    "gh gave no reason" when that line is empty."""
    return stderr.split("\n", 1)[0] or "gh gave no reason"


def gh_issue_not_found(stderr: str) -> bool:
    """Whether a failed issue read's <stderr> says GitHub holds no such
    issue."""
    return "Could not resolve to an issue or pull request with the number of" in stderr


def gh_repo_not_found(stderr: str) -> bool:
    """Whether a failed repo read's <stderr> says GitHub holds no such repo,
    in its GraphQL wording or as an HTTP 404. Any other failure - no text, a
    refused token, a 5xx, a dropped connection, a rate limit - is GitHub not
    answering, never a "no"."""
    return "Could not resolve to a Repository" in stderr or "HTTP 404" in stderr


def gh_die(what: str, stderr: str, hint: str = "", code: int = 1) -> NoReturn:
    """Dies with "gh could not <what>: <reason>", then " - <hint>" when a
    hint is given; exit <code>, 2 where the bash verb died through die2."""
    message = "gh could not %s: %s" % (what, gh_reason(stderr))
    if hint:
        message += " - " + hint
    die(message, code)


def gh_or_die(
    what: str,
    operation: Callable[..., T],
    *args,
    hint: str = "",
    code: int = 1,
    unparsed: str = "",
    **kwargs,
) -> T:
    """Runs the operation and returns its answer; on a gh failure dies
    through gh_die with the same hint and code. An unparsed answer
    (Unparsed) dies with the <unparsed> message, unhinted, and the same
    code where one is given, else as any gh failure. The other keyword
    arguments go to the operation, so no operation takes one called
    unparsed."""
    try:
        return operation(*args, **kwargs)
    except GhFailed as failed:
        if unparsed and isinstance(failed, Unparsed):
            die(unparsed, code)
        gh_die(what, failed.stderr, hint, code)


def gh_or_reason(operation: Callable[..., T], *args, **kwargs) -> Tuple[Optional[T], str]:
    """gh_or_die's non-dying twin: the operation's answer and "", the
    arguments going to the operation. An unparsed answer (Unparsed) hands
    back None and "", any other gh failure None and gh_reason's reason; an
    exception that is no GhFailed is raised as it is."""
    try:
        return operation(*args, **kwargs), ""
    except Unparsed:
        return None, ""
    except GhFailed as failed:
        return None, gh_reason(failed.stderr)


def verify_twice(what: str, unverified: str, verifier: Callable[[], bool]) -> None:
    """The one verify-then-die runner - the one-retry policy ADR-0011
    records for ticket publish's links. <verifier> reads fresh and answers
    whether the read-back verified, raising GhFailed on a failed read. A
    mismatch or a failed read gets one more attempt, and that attempt
    decides: verified returns, a failed read dies through gh_die "<what>"
    with gh's reason, a mismatch dies with <unverified>. Either death exits
    1."""
    failed: Optional[GhFailed] = None
    for _ in range(2):
        try:
            if verifier():
                return
            failed = None
        except GhFailed as error:
            failed = error
    if failed is not None:
        gh_die(what, failed.stderr)
    die(unverified)


# --- labels -------------------------------------------------------------------

# ASCII case folding alone, whatever the locale: a Turkish I never folds to a
# dotless i, and a non-ASCII letter stays as it is.
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")

# The most labels a read of the repo's labels asks gh for, the one page size
# of the filing's, the doctor's labels-exist and the label check's reads: a
# label past it reads as missing.
LABEL_READ_LIMIT = 1000


def label_listed(labels: Sequence[str], label: str) -> bool:
    """Whether <label> is one of <labels>, matched whole, literally and
    in any A-Z casing: GitHub's label names are case-insensitive, and it
    attaches a label in the repo's existing casing. A label holding a
    newline is never listed, as the bash side's list_has refused one."""
    if "\n" in label:
        return False
    want = label.translate(_ASCII_LOWER)
    return any(have.translate(_ASCII_LOWER) == want for have in labels)


def label_drifted(have: Sequence[Tuple[str, str, str]], name: str, colour: str,
                  description: str) -> bool:
    """Whether no label of <have>, the (name, colour, description) labels
    labels_detail answers, is the wanted one: name and colour matched in
    any A-Z casing, folded as label_listed folds a name, the description
    exactly. A missing label is drifted too, so its caller upserts either
    alike."""
    want = (name.translate(_ASCII_LOWER), colour.translate(_ASCII_LOWER), description)
    return not any((got.translate(_ASCII_LOWER), hue.translate(_ASCII_LOWER), text) == want
                   for got, hue, text in have)


def latest_addition(events: Sequence[Tuple[str, LabelAddition]],
                    label: str) -> Optional[LabelAddition]:
    """The latest of <events>, each a label's name and its LabelAddition in
    GitHub's order, that adds <label> in any A-Z casing - of two in one
    second the later in that order; None where none does."""
    additions = [addition for name, addition in events if label_listed([name], label)]
    return max(reversed(additions), key=lambda addition: addition.at, default=None)


# The permissions GitHub gives a user on a repo, and those that are write
# access or higher.
USER_PERMISSIONS = ("admin", "write", "read", "none")
WRITE_PERMISSIONS = ("admin", "write")


# --- answers, split into lines and records ---------------------------------

# GitHub's search returns at most this many rows, whatever --limit asks for.
# The paged GraphQL listings, issues_open_candidate_rows, issues_titled_rows,
# issues_any_labelled_rows and prs_open_labelled, are no search, but cut at it
# too.
ISSUE_SEARCH_CAP = 1000
LISTING_UNPARSED = "gh answered a listing that does not parse"


def issue_list_limit(env: Mapping[str, str]) -> int:
    """ORCH_ISSUE_LIST_LIMIT, a test's knob, else 1000: the --limit a listing
    asks gh for."""
    return int(env.get("ORCH_ISSUE_LIST_LIMIT", "") or 1000)


def effective_issue_list_limit(env: Mapping[str, str]) -> int:
    """A search listing's, and a paged GraphQL listing's, effective limit:
    the lesser of the issue-list limit and GitHub's search cap,
    ISSUE_SEARCH_CAP."""
    return min(issue_list_limit(env), ISSUE_SEARCH_CAP)


def issue_list_limit_warn(env: Mapping[str, str], count: int, what: str) -> None:
    """Warns when a listing of <what> returned <count> rows, reaching its
    effective limit - the lesser of the issue-list limit and GitHub's search
    cap - naming that limit."""
    limit = effective_issue_list_limit(env)
    if count >= limit:
        warn("%s reached the issue-list limit of %d - the newest past it are missing from this"
             " list" % (what, limit))


def pr_list_limit(env: Mapping[str, str], search: bool) -> int:
    """The limit a PR listing is really cut at: the effective issue-list
    limit for a <search>, else the issue-list limit itself - `gh pr list`
    reads GitHub's search, and its cap, only when given --search."""
    return effective_issue_list_limit(env) if search else issue_list_limit(env)


def pr_list_limit_warn(env: Mapping[str, str], count: int, what: str, search: bool) -> None:
    """Warns when a PR listing of <what> returned <count> rows, fork PRs
    included, reaching the limit it is cut at (pr_list_limit), naming that
    limit. A PR listing is newest first, so it drops the oldest, where an
    issue listing drops the newest."""
    limit = pr_list_limit(env, search)
    if count >= limit:
        warn("%s reached the issue-list limit of %d - the oldest past it are missing from this"
             " list" % (what, limit))


def open_prs_phrase(head: str, base: str) -> str:
    """The open PRs from <head>, into <base> where it is not empty, for a
    message about a listing of them."""
    return "the open PRs from " + head + (" into " + base if base else "")


def merged_prs_from_phrase(head: str, base: str) -> str:
    """The merged PRs from <head> into <base>, for a message about a listing
    of them."""
    return "the merged PRs from %s into %s" % (head, base)


def merged_prs_phrase(base: str, since: str) -> str:
    """The PRs merged into <base>, since <since> where it is not empty, for
    a message about a listing of them."""
    return "the PRs merged into " + base + (" since " + since if since else "")


def labelled_limit_warn(env: Mapping[str, str], count: int, *labels: str) -> None:
    """issue_list_limit_warn for a listing of the open issues carrying every
    one of <labels>, joined by " and "."""
    issue_list_limit_warn(env, count, "the open issues labelled " + " and ".join(labels))


def any_labels_phrase(labels: Sequence[str]) -> str:
    """The labels named, joined by " or ", for a message about a listing
    of the open issues carrying any of them."""
    return " or ".join(labels)


def any_labelled_limit_warn(env: Mapping[str, str], count: int, *labels: str) -> None:
    """issue_list_limit_warn for a listing of the open issues carrying any
    of <labels>, joined by " or "."""
    issue_list_limit_warn(env, count, "the open issues labelled " + any_labels_phrase(labels))


def _captured_lines(text: str) -> List[str]:
    """The lines of an answer, every trailing newline dropped first."""
    return lines_of(text.rstrip("\n"))


def _padded_lines(text: str, count: int) -> List[str]:
    """The _captured_lines of an answer, padded with "" up to <count>, so a
    field its dropped trailing newlines left out reads as empty. A longer
    answer is returned whole."""
    lines = _captured_lines(text)
    return lines + [""] * (count - len(lines))


def _json_lines(text: str) -> List[object]:
    """The non-empty lines of a JSON-lines answer, each decoded. Raises
    Unparsed "gh answered a listing that does not parse" on a line that is
    not JSON."""
    try:
        return [json.loads(line) for line in _captured_lines(text) if line]
    except (ValueError, RecursionError):
        # A line nested too deep is a RecursionError.
        raise Unparsed(LISTING_UNPARSED) from None


def json_rows(text: str, build: Callable[[object], T]) -> List[T]:
    """A JSON-lines listing's records, in order: each non-empty line decoded
    and handed to <build>, which raises Unparsed on a value that is not its
    record. Raises Unparsed "gh answered a listing that does not parse" on a
    line that is not JSON."""
    return [build(value) for value in _json_lines(text)]


def json_record(text: str, build: Callable[[object], T]) -> T:
    """A single-record read's record: its one non-empty line decoded and
    handed to <build>. Raises Unparsed "gh answered a listing that does not
    parse" on an answer with no non-empty line or more than one, or whose
    line is not JSON."""
    values = _json_lines(text)
    if len(values) != 1:
        raise Unparsed(LISTING_UNPARSED)
    return build(values[0])


def _json_number_or_null(value: object) -> bool:
    """Whether a decoded JSON value is null or a number as a builder takes
    one (_json_number)."""
    return value is None or _json_number(value)


def _json_string_or_null(value: object) -> bool:
    """Whether a decoded JSON value is null or a string."""
    return value is None or _json_string(value)


def _json_filled_string(value: object) -> bool:
    """Whether a decoded JSON value is a string that is not empty."""
    return _json_string(value) and value != ""


def _json_fields(value: object, *checks: Callable[[object], bool]) -> list:
    """A decoded JSON-lines value as its fields: an array as wide as
    <checks>, each field passing the check at its place. Raises Unparsed "gh
    answered a listing that does not parse" on a value that is not."""
    if not (isinstance(value, list) and len(value) == len(checks)
            and all(check(field) for check, field in zip(checks, value))):
        raise Unparsed(LISTING_UNPARSED)
    return value


def field_labels(value: object) -> Tuple[str, List[str]]:
    """One decoded [field, [labels]] array - a state or a title, and the
    labels - as that field and the labels. Raises Unparsed "gh answered a
    listing that does not parse" on a value that is not one."""
    field, labels = _json_fields(value, _json_string, _json_strings)
    return field, labels


def state_and_id(value: object) -> Tuple[str, int]:
    """One decoded [state, id] array as the state and the id. Raises Unparsed
    "gh answered a listing that does not parse" on a value that is not one."""
    state, api_id = _json_fields(value, _json_string, _json_number)
    return state, api_id


def state_labels_body(value: object) -> Tuple[str, List[str], str]:
    """One decoded [state, [labels], body] array as the state, the labels and
    the body, its trailing newlines dropped. Raises Unparsed "gh answered a
    listing that does not parse" on a value that is not one."""
    state, labels, body = _json_fields(value, _json_string, _json_strings, _json_string)
    return state, labels, body.rstrip("\n")


def state_labels_title(value: object) -> Tuple[str, List[str], str]:
    """One decoded [state, [labels], title] array as the state, the labels
    and the title. Raises Unparsed "gh answered a listing that does not
    parse" on a value that is not one."""
    state, labels, title = _json_fields(value, _json_string, _json_strings, _json_string)
    return state, labels, title


def approval_pr(value: object) -> ApprovalPr:
    """One decoded [state, draft, head SHA, base, [labels]] array, as
    pr_for_approval's answer is and a LABELLED_PRS_JQ row holds, as its
    ApprovalPr. Raises Unparsed "gh answered a listing that does not parse" on
    a value that is not one, one with no head SHA included."""
    return ApprovalPr(*_json_fields(
        value, _json_string, _json_flag, _json_filled_string, _json_string, _json_strings))


def authored_pr(value: object) -> AuthoredPr:
    """One decoded [state, base, head SHA, author, body] array as its AuthoredPr.
    Raises Unparsed on a value that is not one."""
    return AuthoredPr(*_json_fields(
        value, _json_string, _json_string, _json_filled_string, _json_string, _json_string))


# How many of a listed PR's newest label events and newest comments
# prs_open_labelled answers.
LISTED_LABEL_EVENTS = 20
LISTED_COMMENTS = 20
# The GraphQL query and --jq behind prs_open_labelled: the open PRs carrying the
# label passed as $label, oldest first, 100 a page, on CANDIDATE_ROWS_QUERY's
# pattern. No search, whose index trails a label's adding. A page asks for 14,100
# nodes, of the 500,000 GitHub allows a query. A bot's login gets the ending the
# REST API gives it, as pr_label_added answers it: without it, it could be a
# user's.
LABELLED_PRS_QUERY = (
    "query($owner: String!, $name: String!, $label: String!, $endCursor: String)"
    " { repository(owner: $owner, name: $name) { pullRequests(states: OPEN, labels: [$label],"
    " orderBy: {field: CREATED_AT, direction: ASC}, first: 100, after: $endCursor)"
    " { pageInfo { hasNextPage endCursor } nodes { number title headRefName isCrossRepository"
    " state isDraft headRefOid baseRefName labels(first: 100) { nodes { name } }"
    " timelineItems(last: %d, itemTypes: [LABELED_EVENT]) { nodes { ... on LabeledEvent"
    " { label { name } actor { __typename login } createdAt } } }"
    " comments(last: %d) { nodes { author { login } authorAssociation createdAt body url } }"
    " } } } }" % (LISTED_LABEL_EVENTS, LISTED_COMMENTS)
)
LABELLED_PRS_JQ = (
    ".data.repository.pullRequests.nodes[]"
    " | [.number, .title, .headRefName, .isCrossRepository,"
    " [.state, .isDraft, .headRefOid, .baseRefName, [.labels.nodes[].name]],"
    ' [.timelineItems.nodes[] | [.label.name, ((.actor.login // "")'
    ' + (if .actor.__typename == "Bot" then "[bot]" else "" end)), .createdAt]],'
    " .comments.nodes] | tojson"
)


def labelled_pr(value: object, label: str) -> LabelledPr:
    """One decoded LABELLED_PRS_JQ array as its LabelledPr, listed for
    <label>. Raises Unparsed "gh answered a listing that does not parse" on a
    value that is not one."""
    number, title, head, cross_repository, pr, events, comments = _json_fields(
        value, _json_number, _json_string, _json_string, _json_flag, _json_list, _json_list,
        _json_list)
    added = latest_addition([label_event(event) for event in events], label)
    return LabelledPr(number, title, head, cross_repository, approval_pr(pr), added, comments)


# The most issues one issues_state_labels request asks for: the query travels as
# one command argument, which about 1,500 issues would overflow.
ISSUES_PER_REQUEST = 100


def issues_state_labels_query(numbers: Sequence[int]) -> str:
    """The GraphQL query behind issues_state_labels: the state and labels of
    each issue of <numbers>, each under an alias of its own."""
    issues = "".join(
        " i%d: issue(number: %d) { number state labels(first: 100) { nodes { name } } }" % (n, n)
        for n in numbers)
    return ("query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
            + issues + " } }")


def only_issues_missing(answer: str) -> bool:
    """Whether the <answer> of a failed issues_state_labels_query fails for
    nothing but issues GitHub holds none of, each error's path naming the
    repository and one issue's alias, so that it answers the rest."""
    try:
        errors = json.loads(answer)["errors"]
        return bool(errors) and all(
            error["type"] == "NOT_FOUND" and len(error["path"]) == 2 for error in errors)
    except (ValueError, RecursionError, KeyError, TypeError):
        return False


def state_labels_by_issue(text: str) -> Dict[int, Tuple[str, List[str]]]:
    """The answer of an issues_state_labels_query as each issue's state and
    labels, by its number, an issue GitHub holds none of left out. Raises
    Unparsed "gh answered a listing that does not parse" on an answer that is
    not one."""
    try:
        issues = json.loads(text)["data"]["repository"].values()
        rows = [[issue["number"], issue["state"],
                 [label["name"] for label in issue["labels"]["nodes"]]]
                for issue in issues if issue is not None]
    except (ValueError, RecursionError, KeyError, TypeError, AttributeError):
        raise Unparsed(LISTING_UNPARSED) from None
    answered = {}
    for row in rows:
        number, state, labels = _json_fields(row, _json_number, _json_string, _json_strings)
        answered[number] = (state, labels)
    return answered


def commits_query(shas: Sequence[str], commit_fields: str, repository_fields: str = "") -> str:
    """The GraphQL query that asks each commit of <shas>, under an alias of its
    own, for its SHA and the <commit_fields>, and the queried repository for
    the <repository_fields>, which open with a space."""
    commits = "".join(
        ' c%d: object(oid: "%s") { ... on Commit { oid %s } }' % (i, sha, commit_fields)
        for i, sha in enumerate(shas))
    return ("query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {"
            + repository_fields + commits + " } }")


# The --jq step that refuses a commit GitHub does not hold, so that gh fails.
HELD_COMMIT_JQ = ' | if . == null then error("GitHub holds no such commit") else . end'


def merged_by_query(shas: Sequence[str]) -> str:
    """The GraphQL query behind prs_merged_by: the queried repository's name
    and the PRs associated with each commit of <shas>, each commit under an
    alias of its own and each PR with its repository's name, since GitHub also
    associates a fork's commit with the upstream's PR that merged it."""
    return commits_query(
        shas,
        "associatedPullRequests(first: 100)"
        " { nodes { number repository { nameWithOwner } merged baseRefName } }",
        " nameWithOwner")


# The --jq beside it: one line a commit, the queried repository's name, the
# commit's SHA and, for each merged PR, those of another repository included,
# its number, its repository's name and its base branch. The queried
# repository's name is taken out first, which leaves the commits alone to walk.
MERGED_BY_JQ = (
    ".data.repository | .nameWithOwner as $repository | del(.nameWithOwner)[]"
    + HELD_COMMIT_JQ
    + " | [$repository, .oid, [.associatedPullRequests.nodes[] | select(.merged)"
    " | [.number, .repository.nameWithOwner, .baseRefName]]] | tojson"
)


def merged_by_commit(value: object) -> Tuple[str, List[Tuple[int, str]]]:
    """One decoded MERGED_BY_JQ array as its commit's SHA and the number and
    base branch of each PR of the queried repository that merged it, one of
    another repository left out. Raises Unparsed "gh answered a listing that
    does not parse" on a value that is not one, a missing repository name
    included, which is never read as local or as foreign."""
    own, sha, listed = _json_fields(
        value, _json_filled_string, _json_filled_string, _json_list)
    merged = []
    for pr in listed:
        number, repository, into = _json_fields(
            pr, _json_number, _json_filled_string, _json_string)
        if foreign_end(own, repository, number) is None:
            merged.append((number, into))
    return sha, merged


# The --jq behind commits_with_checks: one line a commit, its SHA and the state
# of its checks' rollup, null for a commit with no check.
COMMITS_WITH_CHECKS_JQ = (
    ".data.repository[]" + HELD_COMMIT_JQ + " | [.oid, .statusCheckRollup.state] | tojson"
)


def commit_has_checks(value: object) -> Tuple[str, bool]:
    """One decoded COMMITS_WITH_CHECKS_JQ array as its commit's SHA and whether
    the commit has a check. Raises Unparsed "gh answered a listing that does
    not parse" on a value that is not one."""
    sha, state = _json_fields(value, _json_filled_string, _json_string_or_null)
    return sha, state is not None


# A head's status against a base in GitHub's comparison, and whether the head
# then contains the base.
COMPARE_STATUSES = {"ahead": True, "identical": True, "behind": False, "diverged": False}


def comparison_page(value: object) -> Comparison:
    """One decoded [status, [[SHA, subject], ...]] array, a page of
    commits_compared's answer, as its Comparison. Raises Unparsed "gh
    answered a listing that does not parse" on a value that is not one."""
    status, commits = _json_fields(value, _json_string, _json_list)
    if status not in COMPARE_STATUSES:
        raise Unparsed(LISTING_UNPARSED)
    return Comparison(COMPARE_STATUSES[status], [
        Commit(*_json_fields(commit, _json_filled_string, _json_string)) for commit in commits])


# The mergeability words GitHub answers for a PR, UNKNOWN until it has
# computed one.
MERGEABILITIES = ("MERGEABLE", "CONFLICTING", "UNKNOWN")
# The words of its merge state status, UNKNOWN likewise.
MERGE_STATES = ("BEHIND", "BLOCKED", "CLEAN", "DIRTY", "DRAFT", "HAS_HOOKS", "UNKNOWN",
                "UNSTABLE")


def mergeability_of(mergeable: str, state: str) -> Mergeability:
    """The Mergeability GitHub's words <mergeable> and <state>, the merge state
    status, come to. Raises Unparsed on a word it does not name."""
    if mergeable not in MERGEABILITIES or state not in MERGE_STATES:
        raise Unparsed("gh answered an unknown mergeability: %r, %r" % (mergeable, state))
    return Mergeability(computed="UNKNOWN" not in (mergeable, state), blocked=state == "BLOCKED")


# GitHub's answer refusing a request, as gh ends its error line; a server
# error (5xx) or a line with no status is no answer.
_REFUSED = re.compile(r"\(HTTP (?P<status>4[0-9][0-9])\)")
# The status refusing a merge whose head is not the commit named.
HEAD_MOVED_STATUS = "409"


def refusal_status(failed: GhFailed) -> str:
    """The client error status GitHub refused the <failed> call with. Raises
    <failed> itself where GitHub gave no answer, so whether the call did
    anything is not known."""
    refused = _REFUSED.search(failed.stderr)
    if refused is None:
        raise failed
    return refused.group("status")


def merge_refusal(failed: GhFailed) -> MergeRefusal:
    """The MergeRefusal the <failed> merge call carries. Raises <failed>
    where GitHub gave no answer (refusal_status)."""
    return MergeRefusal(refusal_status(failed) == HEAD_MOVED_STATUS, gh_reason(failed.stderr))


def merged_answer(text: str) -> Merged:
    """The Merged of <text>, GitHub's answer to a merge it made: one that
    names no commit, or does not parse, is a merge all the same."""
    try:
        answer = _json(text)
    except Unparsed:
        return Merged("")
    commit = answer.get("sha") if isinstance(answer, dict) else None
    return Merged(commit if _json_string(commit) else "")


def refusal_reason(failed: GhFailed) -> str:
    """Why GitHub refused the <failed> call. Raises <failed> where GitHub gave
    no answer (refusal_status)."""
    refusal_status(failed)
    return gh_reason(failed.stderr)


# GitHub's answer refusing what `gh pr create` asks: a client error status, or an
# error of GraphQL's own but for the one it words a time-out with.
_CREATE_REFUSED = re.compile(r"\bHTTP 4[0-9][0-9]\b|GraphQL: (?!Something went wrong)")


def pr_create_refused(failed: GhFailed) -> bool:
    """Whether GitHub refused the <failed> pr_create, so that it opened no PR and
    there is none. False where GitHub gave no answer, and where a PR is open for
    that branch already."""
    if "already exists" in failed.stderr:
        return False
    return _CREATE_REFUSED.search(failed.stderr) is not None


# The comment id a comment's URL ends in.
_COMMENT_ID = re.compile(r"#issuecomment-([0-9]+)$")


def comment_id(url: Optional[str]) -> int:
    """The id of the comment at <url>, as a comments read gives it. Raises
    Unparsed on one that ends in none."""
    found = _COMMENT_ID.search(url or "")
    if found is None:
        raise Unparsed("a comment's URL names no comment id: %r" % url)
    return int(found.group(1))


def checks_selection(more: str) -> str:
    """The GraphQL selection of a commit's check runs and commit statuses, 100
    a page, each with the fields CHECK_ROW_JQ reads and the field <more>, ""
    for none."""
    return (
        "statusCheckRollup { contexts(first: 100, after: $endCursor) {"
        " pageInfo { hasNextPage endCursor } nodes { __typename"
        " ... on CheckRun { name status conclusion startedAt detailsUrl"
        " checkSuite { createdAt workflowRun { event runAttempt workflow { name } } }%s }"
        " ... on StatusContext { context state createdAt targetUrl%s } } } }" % (more, more))


# The --jq reading one check of checks_selection as a CheckRow: what the check
# comes from - its workflow and event, or "status" - then its name, when it
# started, when its check suite was created, a commit status's own time for both,
# its state, its link and its Actions run's attempt number, null for a check
# outside Actions.
CHECK_ROW_JQ = (
    'if .__typename == "StatusContext"'
    ' then ["status", .context, .createdAt // "", .createdAt // "", .state,'
    ' .targetUrl // "", null]'
    " else [([.checkSuite.workflowRun.workflow.name, .checkSuite.workflowRun.event]"
    ' | tojson), .name, .startedAt // "", .checkSuite.createdAt // "",'
    ' (if .status == "COMPLETED" then .conclusion else .status end) // "",'
    ' .detailsUrl // "", .checkSuite.workflowRun.runAttempt] end'
)

# The GraphQL query and --jq behind commit_checks: every check of the commit
# $oid, one CheckRow a line.
COMMIT_CHECKS_QUERY = (
    "query($owner: String!, $name: String!, $oid: GitObjectID!, $endCursor: String)"
    " { repository(owner: $owner, name: $name) { object(oid: $oid) { ... on Commit { "
    + checks_selection("") + " } } } }"
)
COMMIT_CHECKS_JQ = (
    ".data.repository.object" + HELD_COMMIT_JQ
    + " | .statusCheckRollup.contexts.nodes[]? | " + CHECK_ROW_JQ + " | tojson"
)

# The GraphQL query and --jq behind pr_look: the PR $number and the checks of
# its newest commit, one line a page, each check beside whether the base's
# protection requires it.
PR_LOOK_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!, $endCursor: String)"
    " { repository(owner: $owner, name: $name) { pullRequest(number: $number)"
    " { state headRefOid mergeable mergeStateStatus labels(first: 100) { nodes { name } }"
    " commits(last: 1) { nodes { commit { "
    + checks_selection(" isRequired(pullRequestNumber: $number)") + " } } } } } }"
)
PR_LOOK_JQ = (
    ".data.repository.pullRequest"
    " | [.state, .headRefOid, [.labels.nodes[].name], .mergeable, .mergeStateStatus,"
    " [.commits.nodes[].commit.statusCheckRollup.contexts.nodes[]?"
    " | [.isRequired, (" + CHECK_ROW_JQ + ")]]] | tojson"
)

# The bucket gh pr checks puts a finished check in, by its state; a check in
# any other state is pending.
CHECK_BUCKETS = {
    "SUCCESS": "pass", "NEUTRAL": "skipping", "SKIPPED": "skipping", "FAILURE": "fail",
    "ERROR": "fail", "TIMED_OUT": "fail", "ACTION_REQUIRED": "fail", "STARTUP_FAILURE": "fail",
    "CANCELLED": "cancel",
}


def check_bucket(state: str) -> str:
    """The bucket of a check in <state>, GitHub's word for it."""
    return CHECK_BUCKETS.get(state, "pending")


class CheckRow(NamedTuple):
    """One run of a check, or one commit status, as commit_checks and pr_look
    read it (CHECK_ROW_JQ): what the check comes from, its name, when it
    started and when its check suite, or the commit status, was created, each
    "" where GitHub gives no time, its state, its link and its Actions run's
    attempt number, None for a check outside Actions."""

    source: str
    name: str
    started: str
    created: str
    state: str
    link: str
    attempt: Optional[int]


def check_row(value: object) -> CheckRow:
    """One decoded CHECK_ROW_JQ array, a COMMIT_CHECKS_JQ line or a check of
    a PR_LOOK_JQ page, as its CheckRow. Raises Unparsed "gh answered a listing
    that does not parse" on a value that is not one."""
    # Every field but the last, the attempt number, is a string.
    strings = [_json_string] * (len(CheckRow._fields) - 1)
    return CheckRow(*_json_fields(value, *strings, _json_number_or_null))


def latest_checks(rows: Sequence[CheckRow]) -> List[CommitCheck]:
    """The checks of <rows>, in order of first sight, each counted by its
    latest run: rows of one source and name are runs of one check, as gh pr
    checks takes them. The earliest creation time of those runs is kept beside
    it."""
    latest: Dict[Tuple[str, str], CheckRow] = {}
    first_created: Dict[Tuple[str, str], str] = {}
    for row in rows:
        key = (row.source, row.name)
        if key not in latest or row.started > latest[key].started:
            latest[key] = row
        if row.created:
            first_created[key] = min(row.created, first_created.get(key, row.created))
    return [CommitCheck(check_bucket(row.state), row.name, row.link, row.created,
                        first_created.get(key, ""), row.attempt)
            for key, row in latest.items()]


def pr_checks_of(rows: Sequence[CheckRow]) -> List[Check]:
    """The checks of <rows>, each by its latest run (latest_checks), as
    pr_checks answers a PR's."""
    return [Check(check.bucket, check.name, check.link) for check in latest_checks(rows)]


class PrLookPage(NamedTuple):
    """One page of pr_look's answer: the PR's fields as PrLook has them, and
    the page's checks, <rows>, each beside whether it is required."""

    state: str
    head_oid: str
    labels: List[str]
    mergeability: Mergeability
    rows: List[Tuple[bool, CheckRow]]


def pr_look_page(value: object) -> PrLookPage:
    """One decoded PR_LOOK_JQ array as its PrLookPage. Raises Unparsed on a
    value that is not one."""
    state, head_oid, labels, mergeable, merge_state, checks = _json_fields(
        value, _json_string, _json_filled_string, _json_strings, _json_string, _json_string,
        _json_list)
    rows = []
    for check in checks:
        required, row = _json_fields(check, _json_flag, _json_list)
        rows.append((required, check_row(row)))
    return PrLookPage(state, head_oid, labels, mergeability_of(mergeable, merge_state), rows)


def label_event(value: object) -> Tuple[str, LabelAddition]:
    """One decoded [label, login, time] array, of pr_label_added's answer or
    a LABELLED_PRS_JQ row, as the label's name and its LabelAddition. Raises
    Unparsed "gh answered a listing that does not parse" on a value that is
    not one."""
    name, login, at = _json_fields(value, _json_string, _json_string, _json_filled_string)
    return name, LabelAddition(login, at)


def parse_label_details(text: str) -> List[Tuple[str, str, str]]:
    """The label rows of a detailed label listing, one per non-empty line:
    name, colour and description, tab-separated as gh's @tsv prints them, a
    missing field read as ""."""
    rows = []
    for line in text.split("\n"):
        if line:
            name, colour, description = (line.split("\t") + ["", ""])[:3]
            rows.append((name, colour, description))
    return rows


# An issue's parent as the paged GraphQL listings read it, whose repository's
# name beside the queried repository's tells a foreign parent: the query's
# selection of it, the --jq's walk of the listed issues, which keeps the queried
# repository's name in $repository, the fields the --jq ends each row in - that
# name, the parent's number and its repository's name, the last two null where
# the issue has no parent - and the check of each.
PARENT_SELECTION = "parent { number repository { nameWithOwner } }"
LISTED_ISSUES_JQ = ".data.repository | .nameWithOwner as $repository | .issues.nodes[]"
PARENT_JQ_FIELDS = "$repository, .parent.number, .parent.repository.nameWithOwner"
PARENT_CHECKS = (_json_string_or_null, _json_number_or_null, _json_string_or_null)


def listed_parent(own: Optional[str], number: Optional[int],
                  parent_repository: Optional[str]) -> ParentLink:
    """A listing row's PARENT_JQ_FIELDS as its issue's parent. Raises
    Unparsed "gh answered a listing that does not parse" on a parent lacking
    its number or either repository's name, which is never read as local."""
    if number is None and parent_repository is None:
        return NO_PARENT
    if number is None or not own or not parent_repository:
        raise Unparsed(LISTING_UNPARSED)
    return parent_link(own, number, parent_repository)


# The connection of an issue's blockers, foreign ones included, as every GraphQL
# read of them opens it: in the order the links were added, which is the order
# the REST blocker listing answers. The first 100 are every one: GitHub allows
# an issue 50 blockers.
BLOCKED_BY_CONNECTION = (
    "blockedBy(first: 100, orderBy: {field: DEPENDENCY_ADDED_AT, direction: ASC})")
# The GraphQL query and --jq behind issue_blockers: an issue's blockers, each
# with its title and closing PRs; one line, so a logged argv stays one line. The
# --jq writes each blocker as one JSON array on its own line: the queried
# repository's name, then IssueBlocker's facts as GitHub gives them, its merged
# closing PRs each an array of their own.
ISSUE_BLOCKERS_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!)"
    " { repository(owner: $owner, name: $name) { nameWithOwner issue(number: $number)"
    " { " + BLOCKED_BY_CONNECTION
    + " { nodes { number repository { nameWithOwner }"
    " state stateReason title closedByPullRequestsReferences(first: 100,"
    " includeClosedPrs: true) { nodes { number repository { nameWithOwner } state"
    " baseRefName mergeCommit { oid } } } } } } } }"
)
ISSUE_BLOCKERS_JQ = (
    ".data.repository | .nameWithOwner as $repository | .issue.blockedBy.nodes[]"
    " | [$repository, .number, .repository.nameWithOwner, .state, .stateReason, .title,"
    " [.closedByPullRequestsReferences.nodes[] | select(.state == \"MERGED\")"
    " | [.number, .repository.nameWithOwner, .baseRefName, .mergeCommit.oid]]] | tojson"
)
# The state word of a closed issue by its GraphQL stateReason, null where
# GitHub gives none.
CLOSED_STATE_WORDS = {None: "completed", "COMPLETED": "completed", "NOT_PLANNED": "not-planned",
                      "DUPLICATE": "duplicate"}


def _issue_state_word(state: str, reason: Optional[str]) -> str:
    """IssueBlocker's state word for GitHub's <state> and <reason>. Raises
    Unparsed "gh answered a listing that does not parse" on a state or a
    close reason it does not know, which is never guessed at."""
    if state == "OPEN":
        return "open"
    if state != "CLOSED" or reason not in CLOSED_STATE_WORDS:
        raise Unparsed(LISTING_UNPARSED)
    return CLOSED_STATE_WORDS[reason]


def _closing_pr(own: str, value: object) -> ClosingPr:
    """One decoded [number, repository, base, merge commit] array of an
    ISSUE_BLOCKERS_JQ row as its ClosingPr, <own> the queried repository's
    name. Raises Unparsed "gh answered a listing that does not parse" on a
    value that is not one."""
    number, repository, base, merge_commit = _json_fields(
        value, _json_number, _json_filled_string, _json_filled_string, _json_filled_string)
    return ClosingPr(number, foreign_end(own, repository, number), base, merge_commit)


def issue_blocker(value: object) -> IssueBlocker:
    """One decoded ISSUE_BLOCKERS_JQ array as its IssueBlocker. Raises
    Unparsed "gh answered a listing that does not parse" on a value that is
    not one, a missing repository name included, which is never read as
    local."""
    own, number, repository, state, reason, title, closing_prs = _json_fields(
        value, _json_filled_string, _json_number, _json_filled_string, _json_string,
        _json_string_or_null, _json_string, _json_list)
    return IssueBlocker(number, foreign_end(own, repository, number),
                        _issue_state_word(state, reason), title,
                        [_closing_pr(own, pr) for pr in closing_prs])


# An issue's blockers as the GraphQL listings read them: the query's selection of
# them, the fields the --jq writes them in - the queried repository's name, then
# the blockers, each an array of its own - and the check of each.
BLOCKED_BY_SELECTION = (
    BLOCKED_BY_CONNECTION
    + " { nodes { number repository { nameWithOwner } state stateReason } }"
)
BLOCKED_BY_JQ_FIELDS = (
    "$repository, [.blockedBy.nodes[]"
    " | [.number, .repository.nameWithOwner, .state, .stateReason]]"
)
BLOCKED_BY_CHECKS = (_json_filled_string, _json_list)
# An issue as the flow issue reads and the ready listing (TITLED_ROWS_QUERY, whose
# issues need be no flow issue) take it: the query's selection and the fields the
# --jq writes it in, FlowRow's facts as GitHub gives them, the blockers as
# BLOCKED_BY_JQ_FIELDS. The ready listing adds the parent to both. FLOW_ROW_JQ
# writes one flow issue as a JSON array of those fields alone.
FLOW_ROW_SELECTION = (
    "number state title labels(first: 100) { nodes { name } } " + BLOCKED_BY_SELECTION
)
FLOW_ROW_JQ_FIELDS = (
    ".number, .state, .title, [.labels.nodes[].name], " + BLOCKED_BY_JQ_FIELDS
)
FLOW_ROW_JQ = "[" + FLOW_ROW_JQ_FIELDS + "] | tojson"
# The GraphQL query and --jq behind issues_any_labelled_rows: the open issues
# carrying any label of $labels, matched in any letter case, oldest first, 100 a
# page.
FLOW_ROWS_QUERY = (
    "query($owner: String!, $name: String!, $labels: [String!], $endCursor: String)"
    " { repository(owner: $owner, name: $name) { nameWithOwner"
    " issues(states: OPEN, labels: $labels,"
    " orderBy: {field: CREATED_AT, direction: ASC}, first: 100, after: $endCursor)"
    " { pageInfo { hasNextPage endCursor } nodes { " + FLOW_ROW_SELECTION + " } } } }"
)
FLOW_ROWS_JQ = LISTED_ISSUES_JQ + " | " + FLOW_ROW_JQ
# The GraphQL query and --jq behind issue_flow_row: one issue, open or closed.
ISSUE_FLOW_ROW_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!)"
    " { repository(owner: $owner, name: $name) { nameWithOwner issue(number: $number)"
    " { " + FLOW_ROW_SELECTION + " } } }"
)
ISSUE_FLOW_ROW_JQ = ".data.repository | .nameWithOwner as $repository | .issue | " + FLOW_ROW_JQ


def _listed_blocker(own: str, value: object) -> ListedBlocker:
    """One decoded [number, repository, state, close reason] array of
    BLOCKED_BY_JQ_FIELDS as its ListedBlocker, <own> the queried repository's
    name. Raises Unparsed "gh answered a listing that does not parse" on a
    value that is not one."""
    number, repository, state, reason = _json_fields(
        value, _json_number, _json_filled_string, _json_string, _json_string_or_null)
    return ListedBlocker(number, foreign_end(own, repository, number),
                         _issue_state_word(state, reason))


def flow_row(value: object) -> FlowRow:
    """One decoded FLOW_ROW_JQ array as its FlowRow. Raises Unparsed "gh
    answered a listing that does not parse" on a value that is not one."""
    number, state, title, labels, own, blockers = _json_fields(
        value, _json_number, _json_string, _json_string, _json_strings, *BLOCKED_BY_CHECKS)
    return FlowRow(number, state, title, labels,
                   [_listed_blocker(own, blocker) for blocker in blockers])


# The GraphQL query and --jq behind issues_open_candidate_rows: the open issues,
# oldest first, 100 a page, each with what a quick autopilot's candidate line reads;
# one line, so a logged argv stays one line. The --jq writes each issue as one
# JSON array on its own line, CandidateRow's facts, the authorship
# written as Authorship's four fields, flat, the blockers as BLOCKED_BY_JQ_FIELDS
# and, last, the parent as PARENT_JQ_FIELDS.
CANDIDATE_ROWS_QUERY = (
    "query($owner: String!, $name: String!, $endCursor: String) { repository(owner:"
    " $owner, name: $name) { nameWithOwner issues(states: OPEN, orderBy: {field: CREATED_AT,"
    " direction: ASC}, first: 100, after: $endCursor) { pageInfo { hasNextPage endCursor }"
    " nodes { number state labels(first: 100) { nodes { name } } "
    + AUTHORSHIP_SELECTION + " " + BLOCKED_BY_SELECTION + " " + PARENT_SELECTION + " } } } }"
)
CANDIDATE_ROWS_JQ = (
    LISTED_ISSUES_JQ + " | [.number, .state, [.labels.nodes[].name], "
    + AUTHORSHIP_JQ_FIELDS + ", " + BLOCKED_BY_JQ_FIELDS + ", " + PARENT_JQ_FIELDS + "] | tojson"
)


def candidate_row(value: object) -> Tuple[CandidateRow, Optional[str]]:
    """One decoded CANDIDATE_ROWS_JQ array as its CandidateRow, its parent
    None where the issue has none or a foreign one, and the
    <owner>/<name>#<n> of a foreign one, or None. Raises Unparsed "gh
    answered a listing that does not parse" on a value that is not one."""
    (number, state, labels, author, association, editor, renamer, own, blockers,
     *parent_fields) = _json_fields(
        value, _json_number, _json_string, _json_strings, _json_string, _json_string,
        _json_string, _json_string, *BLOCKED_BY_CHECKS, *PARENT_CHECKS)
    authorship = Authorship(author=author, association=association, editor=editor,
                            renamer=renamer)
    parent = listed_parent(*parent_fields)
    return CandidateRow(number=number, state=state, labels=labels, authorship=authorship,
                        parent=parent.number,
                        blockers=[_listed_blocker(own, blocker) for blocker in blockers]
                        ), parent.foreign


def _authored_issues_query(states: str, direction: str) -> str:
    """The GraphQL query for the issues in <states> carrying the label passed as
    $label, by creation in <direction>, 100 a page, on CANDIDATE_ROWS_QUERY's
    pattern, each with its state and close reason, its authorship and its body.
    No search, whose index trails an issue's creation."""
    return (
        "query($owner: String!, $name: String!, $label: String!, $endCursor: String)"
        " { repository(owner: $owner, name: $name) { issues(states: " + states
        + ", labels: [$label], orderBy: {field: CREATED_AT, direction: " + direction
        + "}, first: 100, after: $endCursor) { pageInfo { hasNextPage endCursor }"
        " nodes { number state stateReason " + AUTHORSHIP_SELECTION + " body } } } }"
    )


# The queries behind issues_labelled_authored, the open issues, oldest first, and
# issues_labelled_any_state, open or closed, newest first; and the --jq of both.
AUTHORED_ISSUES_QUERY = _authored_issues_query("OPEN", "ASC")
ANY_STATE_ISSUES_QUERY = _authored_issues_query("[OPEN, CLOSED]", "DESC")
AUTHORED_ISSUES_JQ = (
    ".data.repository.issues.nodes[] | [.number, .state, .stateReason, " + AUTHORSHIP_JQ_FIELDS
    + ", .body] | tojson"
)


def authored_issue(value: object) -> AuthoredIssue:
    """One decoded AUTHORED_ISSUES_JQ array as its AuthoredIssue. Raises
    Unparsed "gh answered a listing that does not parse" on a value that is not
    one."""
    number, state, reason, author, association, editor, renamer, body = _json_fields(
        value, _json_number, _json_string, _json_string_or_null, *[_json_string] * 5)
    return AuthoredIssue(number, _issue_state_word(state, reason),
                         Authorship(author, association, editor, renamer), body)


# The GraphQL query and --jq behind issues_titled_rows: the open issues
# carrying the label passed as $label, oldest first, 100 a page, on
# CANDIDATE_ROWS_QUERY's pattern. The --jq writes each issue as one JSON
# array on its own line, IssueRow's facts, the blockers as
# BLOCKED_BY_JQ_FIELDS and, last, the parent as PARENT_JQ_FIELDS.
TITLED_ROWS_QUERY = (
    "query($owner: String!, $name: String!, $label: String!, $endCursor: String)"
    " { repository(owner: $owner, name: $name) { nameWithOwner"
    " issues(states: OPEN, labels: [$label],"
    " orderBy: {field: CREATED_AT, direction: ASC}, first: 100, after: $endCursor)"
    " { pageInfo { hasNextPage endCursor } nodes { "
    + FLOW_ROW_SELECTION + " " + PARENT_SELECTION + " } } } }"
)
TITLED_ROWS_JQ = (
    LISTED_ISSUES_JQ + " | [" + FLOW_ROW_JQ_FIELDS + ", " + PARENT_JQ_FIELDS + "] | tojson"
)


def issue_row(value: object) -> Tuple[IssueRow, Optional[str]]:
    """One decoded TITLED_ROWS_JQ array as its IssueRow, its parent None
    where the issue has none or a foreign one, and the <owner>/<name>#<n> of
    a foreign one, or None. Raises Unparsed "gh answered a listing that does
    not parse" on a value that is not one."""
    number, state, title, labels, own, blockers, *parent_fields = _json_fields(
        value, _json_number, _json_string, _json_string, _json_strings, *BLOCKED_BY_CHECKS,
        *PARENT_CHECKS)
    parent = listed_parent(*parent_fields)
    return IssueRow(number, state, title, labels, parent.number,
                    [_listed_blocker(own, blocker) for blocker in blockers]), parent.foreign


def parse_numbered_lines(text: str) -> List[Tuple[int, str]]:
    """<number><TAB><value> lines, as each number and the rest; Unparsed
    with the listing-unparsed message and the line on a line whose number
    is not one."""
    rows = []
    for line in _captured_lines(text):
        number, _, value = line.partition("\t")
        if not plain_number(number):
            raise Unparsed(LISTING_UNPARSED + ": " + line)
        rows.append((int(number), value))
    return rows


def foreign_end(own: str, other: str, n: int) -> Optional[str]:
    """The <owner>/<name>#<n> of issue or PR #n of the repo <other>, where
    that is another repo than <own>, else None. #n is a link's other end,
    which makes the link a foreign link, or, none of them a link, the issue
    of a PR's closing reference, a PR that closed an issue or a PR that
    merged a commit."""
    return None if same_repo(own, other) else "%s#%d" % (other, n)


def parse_sub_issues(text: str) -> Tuple[List[SubIssue], List[str]]:
    """A parent's SUB_ISSUES_JQ lines - number, state, open blockers, close
    reason, the sub-issue's repository URL and its parent's issue URL,
    tab-separated - as the sub-issues of the parent's own repository, beside
    the <owner>/<name>#<n> of each one of another repository, a foreign link,
    left out of them. The count is empty where GitHub gave no dependency
    summary and the reason, passed through unchecked, empty where GitHub gave
    none; Unparsed on a line that is not one - any field count but six
    included, so drift in the query is caught rather than read as no reason,
    and a URL naming no repository, which is never read as local."""
    rows = []
    foreign = []
    for line in _captured_lines(text):
        unparsed = Unparsed("gh answered a sub-issue that does not parse: " + line)
        fields = line.split("\t")
        if len(fields) != 6:
            raise unparsed
        number, state, blockers, reason, repository_url, parent_url = fields
        repository = api_url_repo(repository_url)
        parent_repository = api_url_repo(parent_url)
        if (not plain_number(number) or not (blockers == "" or plain_number(blockers))
                or repository is None or parent_repository is None):
            raise unparsed
        foreign_child = foreign_end(parent_repository, repository, int(number))
        if foreign_child is None:
            rows.append(SubIssue(int(number), state, int(blockers) if blockers else None,
                                 reason))
        else:
            foreign.append(foreign_child)
    return rows, foreign


def parse_blockers(text: str) -> List[Blocker]:
    """BLOCKERS_JQ lines - number and repository URL, tab-separated - as the
    blockers they name, foreign ones among them. Unparsed with the
    listing-unparsed message and the line on a line that is not one, a URL
    naming no repository included, which is never read as local."""
    rows = []
    for line in _captured_lines(text):
        unparsed = Unparsed(LISTING_UNPARSED + ": " + line)
        fields = line.split("\t")
        if len(fields) != 2:
            raise unparsed
        number, repository_url = fields
        repository = api_url_repo(repository_url)
        if not plain_number(number) or repository is None:
            raise unparsed
        rows.append(Blocker(int(number), repository))
    return rows


def foreign_blocker_refusal(n: int, blocker: str) -> GhFailed:
    """The failure a listing of #n's blockers raises for <blocker>, the
    <owner>/<name>#<n> of an issue of another repository."""
    return GhFailed("#%d's blocker %s is an issue of another repository"
                    " - remove that dependency on GitHub" % (n, blocker))


def merged_body(value: object) -> str:
    """One decoded prs_merged_bodies string, a PR's body, as it is. Raises
    Unparsed "gh answered a listing that does not parse" on a value that is
    not a string."""
    if not _json_string(value):
        raise Unparsed(LISTING_UNPARSED)
    return value


def _merged_pr_into(value: object) -> Tuple[str, MergedPrAnswer]:
    """The decoded pr_merged_closing array, [number, headRefName,
    baseRefName, mergedAt, [closing references], isCrossRepository, merge
    commit], as its base branch, a string, and the MergedPrAnswer that
    MERGED_PR_LISTING builds from the other six fields. Raises Unparsed "gh
    answered a listing that does not parse" on a value that is not one."""
    if not (isinstance(value, list) and len(value) == len(MergedPrAnswer._fields) + 1):
        raise Unparsed(LISTING_UNPARSED)
    number, head, base, *rest = value
    if not _json_string(base):
        raise Unparsed(LISTING_UNPARSED)
    return base, MERGED_PR_LISTING.row([number, head, *rest])


def urlnumber_of(out: str, kind: str = "issues") -> Optional[int]:
    """The number in the last <kind> URL - an issue's, or a PR's under
    "pull" - of what gh issue create or gh pr create printed, the URL alone
    on its line; or None."""
    found = None
    for line in out.split("\n"):
        match = re.match(r"^https?://.*/%s/([0-9]+)$" % kind, line)
        if match:
            found = int(match.group(1))
    return found


def foreign_parent_warn(n: int, parent: str) -> None:
    """Warns that a read of issue #n took <parent>, an issue of another
    repository as <owner>/<name>#<number>, as no parent."""
    warn("#%d's parent %s is an issue of another repository - read as no parent" % (n, parent))


def foreign_parents_warned(
        listed: Sequence[Tuple[ParentedRow, Optional[str]]]) -> List[ParentedRow]:
    """The rows of a listing, in order, each given beside its issue's foreign
    parent, or None: warns of each foreign one, which its row does not
    carry."""
    for row, foreign in listed:
        if foreign is not None:
            foreign_parent_warn(row.number, foreign)
    return [row for row, _ in listed]


def foreign_sub_issues_warn(parent: int, foreign: Sequence[str]) -> None:
    """Warns of each of <foreign>, the <owner>/<name>#<n> of the issues of
    another repository a listing of #parent's sub-issues left out."""
    for child in foreign:
        warn("#%d's sub-issue %s is an issue of another repository - left out" % (parent, child))


def parent_link(own: str, number: int, parent_repository: str) -> ParentLink:
    """The parent, issue #<number> of the repo <parent_repository>, of an
    issue of the repo <own>."""
    foreign = foreign_end(own, parent_repository, number)
    return ParentLink(number if foreign is None else None, foreign)


def parse_issue_parent(text: str) -> ParentLink:
    """The ISSUE_PARENT_JQ line - an issue's repository URL and its parent's
    issue URL, tab-separated - as the issue's parent. Unparsed on a line that
    is not one, a parent whose URL names no repository or no number
    included, and a parent beside no repository of the issue's own: neither
    is ever read as local."""
    line = text.rstrip("\n")
    unparsed = Unparsed("gh answered an issue's parent that does not parse: " + line)
    fields = line.split("\t")
    if len(fields) != 2:
        raise unparsed
    repository_url, parent_url = fields
    if not parent_url:
        return NO_PARENT
    repository = api_url_repo(repository_url)
    parent_repository = api_url_repo(parent_url)
    number = parent_url.rsplit("/", 1)[-1]
    if repository is None or parent_repository is None or not plain_number(number):
        raise unparsed
    return parent_link(repository, int(number), parent_repository)


def parse_comments(text: str) -> List[dict]:
    """The comments list of gh's `--json comments` object; Unparsed when the
    answer is no such object."""
    answer = _json(text)
    if not isinstance(answer, dict) or not isinstance(answer.get("comments"), list):
        raise Unparsed("no comment list")
    return answer["comments"]


def parse_user(text: str) -> Tuple[str, str]:
    """`gh api user`'s answer as `jq -r '.login // empty'` and
    `'.id // empty'` take it: the login and the id, each "" where
    it is absent, null or false, and both "" for an answer that is no object.
    An array or object is written as jq's tostring writes it, compact on one
    line, where `jq -r` would pretty-print it: GitHub answers neither here.
    Unparsed where it is not JSON."""
    answer = _json(text)
    if not isinstance(answer, dict):
        return "", ""
    login, user_id = (jq_tostring(jq_alternative(answer.get(key), "")) for key in ("login", "id"))
    return login, user_id


def parse_checks(text: str) -> List[Check]:
    """gh pr checks's `--json bucket,name,link` list, each link "" where
    GitHub gives none; nothing for an empty answer. Unparsed when it is no
    list of check objects."""
    if not text.strip():
        return []
    answer = _json(text)
    if not isinstance(answer, list) or not all(isinstance(c, dict) for c in answer):
        raise Unparsed("no check list")
    return [Check(jq_tostring(c.get("bucket")), jq_tostring(c.get("name")),
                  jq_tostring(c.get("link") or "")) for c in answer]


# --- jq's reading of a JSON answer, for the reads that take gh's whole answer

API_UNPARSED = "gh api answered with something jq could not read\n"


def _jq_each(value) -> list:
    """jq's `.[]`: an array's items, an object's values; Unparsed on
    anything else, null included."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return list(value.values())
    raise Unparsed("nothing to iterate")


def _jq_order(value) -> Tuple[int, object]:
    """jq's sort order: null, false, true, numbers, strings, arrays, then
    objects - an array or object among its kind by its JSON text."""
    if value is None:
        return 0, 0
    if isinstance(value, bool):
        return (2, 0) if value else (1, 0)
    if isinstance(value, (int, float)):
        return 3, value
    if isinstance(value, str):
        return 4, value
    return (5 if isinstance(value, list) else 6), json.dumps(value, sort_keys=True)


def _jq_unique(values: list) -> list:
    """jq's `unique`: each value once, in jq's sort order."""
    ordered = sorted(values, key=_jq_order)
    return [v for i, v in enumerate(ordered) if i == 0 or _jq_order(v) != _jq_order(ordered[i - 1])]


def _jq_raw_lines(values: Sequence[object]) -> List[str]:
    """The lines `jq -r` prints for <values>, every trailing empty line
    dropped - an array or object as jq's tostring writes it, compact on one
    line, where `jq -r` would pretty-print it over several: GitHub answers
    neither here, and one line per value keeps the lines one per value."""
    return _captured_lines("".join(jq_tostring(value) + "\n" for value in values))


def _jq_checked(commit) -> str:
    """The jq `checked` the bash adapter ran: "yes" where the commit's rollup counts any
    check run or status, else "no" - compared as jq compares, so only a
    count above zero, a string, an array or an object is above 0."""
    contexts = jq_field(jq_field(commit, "statusCheckRollup"), "contexts")
    count = jq_alternative(jq_field(contexts, "totalCount"), 0)
    return "yes" if _jq_order(count) > (3, 0) else "no"


def parse_commits_checked(text: str) -> CommitsChecked:
    """pr_commits_checked's answer from the lines jq prints for it: the
    first the base tip's, then a "<sha><TAB><answer>" line per commit, split
    at its first tab - a line with none its SHA alone and an empty answer."""
    lines = _captured_lines(text)
    if not lines:
        return "", []
    commits = []
    for line in lines[1:]:
        sha, _, answer = line.partition("\t")
        commits.append((sha, answer))
    return lines[0], commits


def _commits_checked_lines(answer) -> List[str]:
    """The lines the bash adapter's jq printed for the GraphQL answer: the base tip's,
    then one per commit."""
    pr = jq_field(jq_field(jq_field(answer, "data"), "repository"), "pullRequest")
    base = jq_field(pr, "baseRef")
    lines = ["" if base is None else _jq_checked(jq_field(base, "target"))]
    for node in _jq_each(jq_field(jq_field(pr, "commits"), "nodes")):
        commit = jq_field(node, "commit")
        lines.append("%s\t%s" % (jq_tostring(jq_field(commit, "oid")), _jq_checked(commit)))
    return lines


def _json(text: str):
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        # An answer nested too deep is a RecursionError.
        raise Unparsed("not JSON") from None


# --- GitHub API rate limits (#2577) -------------------------------------------

LIMIT_WAIT_DEFAULT = 60.0
# A limit with no exhausted pool to read its reset from is waited out this
# long.
LIMIT_RESET_FALLBACK = 900


def limit_kind(stderr: str) -> str:
    """"secondary" for GitHub's secondary-limit wording, "submitted too
    quickly" or an HTTP 429; "primary" for its primary-limit wording; "" for
    any other failure."""
    if re.search(r"secondary rate limit|submitted too quickly|HTTP 429", stderr, re.I):
        return "secondary"
    if re.search(r"API rate limit (already )?exceeded", stderr, re.I):
        return "primary"
    return ""


def number_of(text: str) -> int:
    """<text> as a number, as awk reads one: its leading digits, else 0."""
    match = re.match(r"\s*([0-9]+)", text)
    return int(match.group(1)) if match else 0


PoolsReader = Callable[[], str]


# The GitHub rate-limit pools the plugin watches, in the order they are shown.
POOL_NAMES = ("core", "graphql")


class Pool(NamedTuple):
    """One GitHub rate-limit pool: its name (core or graphql), the calls
    left in it, its limit, and the epoch second it resets at."""

    name: str
    remaining: int
    limit: int
    reset: int


def pools_parse(text: str) -> List[Pool]:
    """The pools gh's rate-limit read <text> names, in its order: a line is
    a pool only when it splits on whitespace into exactly four fields, the
    last three plain numbers. Every other line is dropped."""
    found = []
    for line in lines_of(text):
        fields = line.split()
        if len(fields) == 4 and all(plain_number(field) for field in fields[1:]):
            name, remaining, limit, reset = fields
            found.append(Pool(name, int(remaining), int(limit), int(reset)))
    return found


def limit_line(reset: int, clauses: List[str]) -> str:
    """The one limit line, naming <reset>, each failed write of the GitHub
    limit record in <clauses> joined on after " - ", as the bash gh adapter
    joined them."""
    line = (
        "GitHub API rate limit reached - it resets at %s. An autopilot session"
        " ends its turn now and does not retry; the watcher picks the work up"
        " after the reset." % epoch_iso(reset)
    )
    return line + " - " + "; ".join(clauses) if clauses else line


class Limits:
    """The one limit handler, for the real adapter's calls and the fake's
    injected failures alike.

    run(attempt) makes the attempt; a failure that is a limit is handled: a
    first secondary limit is waited out (ORCH_GH_LIMIT_WAIT seconds, default
    60) and retried once; a primary limit, one met again after the retry, or
    a first secondary one on a compound write (which a rerun could duplicate)
    is given up on, failing the call with the distinct message in place of
    gh's stderr. Any other failure passes through untouched. <pools> reads
    the rate-limit pools as gh answers them, the text pools_parse reads into
    Pool records, raising GhFailed when it cannot: the read is never retried
    nor handled.

    run makes the GitHub limit record of a limit given up on itself
    (orch.autopilot_session's github_limit_record: in an autopilot process the
    GitHub limit pause under the main checkout <main_checkout> answers, and
    a session's hit file), then builds the limit line with limit_line from
    the reset and the failed-write clauses that record returns: the reset
    it records in an autopilot process, capped at an hour ahead, and in any
    other the reset as read.

    Two settings change how a first secondary limit is waited out: <wait>,
    the open wait (an orch.wait OpenWait) of a re-callable wait, `review
    ci`'s, asked whether the limit's wait fits in what is left of its block -
    when it does not, the call fails with no message and nothing recorded,
    the wait's mark left for its checks to end the call as still running; and
    <no_wait>, set by a call that never waits (`review ci --no-wait` and
    `review base-ci`), which gives a first secondary limit up at once.
    """

    def __init__(
        self,
        env: Mapping[str, str],
        pools: PoolsReader,
        sleep: Callable[[float], None],
        now: Callable[[], float],
        main_checkout: Callable[[], Optional[str]] = lambda: None,
    ) -> None:
        self.env = env
        self.pools = pools
        self.sleep = sleep
        self.now = now
        self.main_checkout = main_checkout
        self.wait = None
        self.no_wait = False

    def run(self, attempt: Callable[[], T], compound: bool = False) -> T:
        retried = False
        while True:
            try:
                return attempt()
            except GhFailed as failed:
                kind = limit_kind(failed.stderr)
                if not kind:
                    raise
                if kind == "secondary" and not retried and not compound and not self.no_wait:
                    nap = float(self.env.get("ORCH_GH_LIMIT_WAIT", "") or LIMIT_WAIT_DEFAULT)
                    if self.wait is not None and not self.wait.limit_fits(nap):
                        raise GhFailed("") from None
                    self.sleep(nap)
                    retried = True
                    continue
                reset, clauses = github_limit_record(self.env, self.reset(), self.now(),
                                                     self.main_checkout)
                raise GhFailed(message_line(limit_line(reset, clauses))) from None

    def reset(self) -> int:
        """The epoch second a limit is waited out until: the latest reset
        among the Pool records at 0 remaining; with none, or a failed read
        of the pools, 15 minutes from now."""
        try:
            answer = self.pools()
        except GhFailed:
            answer = ""
        exhausted = [pool.reset for pool in pools_parse(answer) if pool.remaining == 0]
        return max(exhausted, default=0) or int(self.now()) + LIMIT_RESET_FALLBACK


# --- claims -------------------------------------------------------------------

# Where the claims live on origin, and the refspec a claim list fetches them by.
CLAIMS_PREFIX = "refs/orch/claims/"
CLAIMS_REFSPEC = "+%s*:%s*" % (CLAIMS_PREFIX, CLAIMS_PREFIX)
# The fields a claim commit's message records, one `<field>: <value>` line each.
CLAIM_FIELDS = ("host", "pid", "phase", "started")


def claim_row(ref: str, message: str) -> ClaimRow:
    """The claim the ref <ref>'s commit <message> records: the issue from
    the ref's last part, each
    field the first `<field>: ` line after the subject."""
    body = "\n" + message
    values = []
    for field in CLAIM_FIELDS:
        found = re.search("\n%s: ([^\n]*)" % field, body)
        values.append(found.group(1) if found else "")
    return ClaimRow(ref.rsplit("/", 1)[-1], *values)


def claim_ref(n: int) -> str:
    """The ref on origin that holds the claim on issue #n."""
    return "%s%d" % (CLAIMS_PREFIX, n)


def claim_commit(git, claim: ClaimRow) -> str:
    """The commit of the empty tree that records <claim>, made through the git
    adapter <git>. Raises GhFailed where git cannot make it."""
    commit = git.empty_commit("orch claim " + claim.issue,
                              "host: %s\npid: %s\nphase: %s\nstarted: %s"
                              % (claim.host, claim.pid, claim.phase, claim.started))
    if commit is None:
        raise GhFailed("could not make the claim commit for issue #%s\n" % claim.issue)
    return commit


def claims_taken(failure: Optional[GitFailure]) -> bool:
    """Whether a create-only push of claims, which ended in <failure>, None for
    one that landed, took them: False where origin already held one. Raises
    GhFailed with git's reason on any other failure."""
    if failure is None:
        return True
    reason = git_push_reason(failure.stderr)
    if git_push_ref_held(reason):
        return False
    raise GhFailed(reason + "\n")


# --- the real adapter --------------------------------------------------------


def _text(data: bytes) -> str:
    """gh's output as text, byte for byte: no newline translation, and an
    undecodable byte kept."""
    return data.decode("utf-8", "surrogateescape")


def _start_gh(args: Sequence[str], **run_kwargs) -> subprocess.CompletedProcess:
    """gh run once with <args>, <run_kwargs> going to subprocess.run: its
    completed run. A gh that cannot be started - missing, not executable -
    raises GhFailed whose stderr is the one-line reason it could not be."""
    try:
        return subprocess.run(["gh", *args], **run_kwargs)
    except OSError as err:
        raise GhFailed("gh could not be started (%s); run orch.sh doctor"
                       % (err.strerror or err)) from err


# The flags a body-taking gh command reads its body by: gh's standard input,
# where the call writes the text.
_STDIN_BODY = ("--body-file", "-")


def _strip_one_newline(text: str) -> str:
    """<text> less the one newline gh's --jq ends a single value with."""
    return text[:-1] if text.endswith("\n") else text


class Gh:
    """The real operations. <pin> resolves the repo; <env> is the environment
    gh runs with (PATH among it) and the knobs are read from; <sleep> and
    <now> are the clock the rate-limit handling waits on and reads."""

    def __init__(
        self,
        pin: RepoPin,
        env: Mapping[str, str],
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.repo_pin = pin
        self.env = env
        self.limits = Limits(env, self._rate_limit, sleep, now, pin.git.main_checkout)
        self._api_ids: Dict[int, str] = {}

    def pin(self) -> bool:
        """Whether a repo resolves to pin gh to, calling no gh - for a command
        that reserves exit 1 for a "no" and dies with the remedy itself."""
        return self.repo_pin.resolve() is not None

    def _run(self, args: Sequence[str], body: Optional[str] = None) -> str:
        """gh run once with <args>, pinned: its stdout on success; else
        GhFailed with its stderr. A <body> given is written whole to gh's
        standard input, encoded as UTF-8 with surrogateescape; without one
        gh's standard input is empty. No repo dies with the remedy, exit 1,
        calling no gh."""
        return self._run_status(args, body=body)[1]

    def _run_status(self, args: Sequence[str], answered: Sequence[int] = (0,),
                    body: Optional[str] = None) -> Tuple[int, str]:
        """_run, taking each exit status in <answered> as an answer: that
        status and gh's stdout."""
        env = self.repo_pin.gh_env()
        if env is None:
            die(REPO_REMEDY)
        if body is None:
            stdin_args = dict(stdin=subprocess.DEVNULL)
        else:
            stdin_args = dict(input=body.encode("utf-8", "surrogateescape"))
        run = _start_gh(
            args,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **stdin_args,
        )
        if run.returncode not in answered:
            raise GhFailed(_text(run.stderr), _text(run.stdout))
        return run.returncode, _text(run.stdout)

    def _gh(self, args: Sequence[str], compound: bool = False, body: Optional[str] = None) -> str:
        """The guard: _run through the rate-limit handling - the stdout of
        the deciding attempt alone. A <compound> write is never retried; a
        retried one is a fresh gh given the whole <body> again."""
        return self.limits.run(lambda: self._run(args, body), compound)

    def _rate_limit(self) -> str:
        """The core and graphql pools, read once: never retried or handled,
        and costing no quota."""
        return self._run(
            ["api", "rate_limit", "--jq",
             ".resources | {" + ", ".join(POOL_NAMES) + "} | to_entries[] | "
             "[.key, .value.remaining, .value.limit, .value.reset] | @tsv"]
        )

    # --- issue operations ---

    def _issue_graphql(self, n: int, query: str, jq: str) -> str:
        """gh's answer to the one-page GraphQL read <query> of issue #n,
        filtered by <jq>, with the owner, name and number variables."""
        return self._gh(
            ["api", "graphql", "-F", "owner={owner}", "-F", "name={repo}",
             "-F", "number=%d" % n, "-f", "query=" + query, "--jq", jq])

    def issue_body(self, n: int) -> str:
        """The issue's body as GitHub holds it."""
        return _strip_one_newline(
            self._gh(["issue", "view", str(n), "--json", "body", "--jq", ".body"])
        )


    def issue_json(self, n: int) -> dict:
        """The issue as one object - number, title, body and label names -
        with no comments; Unparsed when gh's answer is no such object."""
        answer = self._gh(
            ["issue", "view", str(n), "--json", "number,title,body,labels",
             "--jq", ISSUE_JSON_JQ]
        )
        issue = _json(answer)
        if not isinstance(issue, dict):
            raise Unparsed("not an issue object")
        return issue

    def issue_comments(self, n: int) -> List[dict]:
        """The issue's comments as gh answers them: each its author login
        object, authorAssociation, createdAt, body and url, among gh's other
        fields. Unparsed when gh's answer is no comment list."""
        return parse_comments(self._gh(["issue", "view", str(n), "--json", "comments"]))

    def issue_authorship(self, n: int) -> Authorship:
        """The issue's Authorship, in one GraphQL read, for the Trust
        module."""
        lines = _padded_lines(
            self._issue_graphql(n, ISSUE_AUTHORSHIP_QUERY, ISSUE_AUTHORSHIP_JQ),
            len(Authorship._fields))
        return Authorship(author=lines[0], association=lines[1], editor=lines[2],
                          renamer=lines[3])

    def issue_state(self, n: int) -> str:
        """OPEN or CLOSED - or PULL where <n> is a pull request's number,
        which gh issue view answers for too."""
        return self._gh(
            ["issue", "view", str(n), "--json", "state,url",
             "--jq", 'if (.url | test("/pull/[0-9]+$")) then "PULL" else .state end']
        ).rstrip("\n")

    def issue_created_at(self, n: int) -> str:
        """The issue's creation time, a UTC timestamp in the form a PR's
        mergedAt has, so the two compare as strings."""
        return self._gh(["issue", "view", str(n), "--json", "createdAt",
                         "--jq", ".createdAt"]).rstrip("\n")

    def issue_state_labels(self, n: int) -> Tuple[str, List[str]]:
        """OPEN or CLOSED, and the labels."""
        return json_record(self._gh(
            ["issue", "view", str(n), "--json", "state,labels",
             "--jq", "[.state, [.labels[].name]] | tojson"]
        ), field_labels)

    def issues_state_labels(self, numbers: Sequence[int]) -> Dict[int, Tuple[str, List[str]]]:
        """OPEN or CLOSED, and the labels, of each issue of <numbers>, by its
        number, in one GraphQL read for each batch of up to
        ISSUES_PER_REQUEST, none for no numbers. An issue GitHub holds none of
        by its number, a PR's among them, is left out. One failed read fails
        them all. Unparsed on an answer that does not parse."""
        answered: Dict[int, Tuple[str, List[str]]] = {}
        for start in range(0, len(numbers), ISSUES_PER_REQUEST):
            batch = numbers[start:start + ISSUES_PER_REQUEST]
            answered.update(self._issues_state_labels_batch(batch))
        return answered

    def _issues_state_labels_batch(
            self, numbers: Sequence[int]) -> Dict[int, Tuple[str, List[str]]]:
        """issues_state_labels of one batch, in one request."""
        try:
            answer = self._gh(["api", "graphql", "-F", "owner={owner}", "-F", "name={repo}",
                               "-f", "query=" + issues_state_labels_query(numbers)])
        except GhFailed as failed:
            # GitHub answers the issues it holds beside an error for each other one.
            if not only_issues_missing(failed.stdout):
                raise
            answer = failed.stdout
        return state_labels_by_issue(answer)

    def issue_state_labels_body(self, n: int) -> Tuple[str, List[str], str]:
        """OPEN or CLOSED, the labels, and the body less its trailing
        newlines."""
        return json_record(self._gh(
            ["issue", "view", str(n), "--json", "state,labels,body",
             "--jq", '[.state, [.labels[].name], (.body // "")] | tojson']
        ), state_labels_body)

    def issue_state_labels_title(self, n: int) -> Tuple[str, List[str], str]:
        """OPEN or CLOSED, the labels, and the title."""
        return json_record(self._gh(
            ["issue", "view", str(n), "--json", "state,labels,title",
             "--jq", "[.state, [.labels[].name], .title] | tojson"]
        ), state_labels_title)

    def issue_title_labels(self, n: int) -> Tuple[str, List[str]]:
        """The title, and the labels."""
        return json_record(self._gh(
            ["issue", "view", str(n), "--json", "title,labels",
             "--jq", "[.title, [.labels[].name]] | tojson"]
        ), field_labels)

    def _paged_graphql(self, query: str, jq: str, build: Callable[[object], T],
                       variables: Sequence[str]) -> List[T]:
        """What <build> makes of each row of the paged GraphQL read of
        <query>, filtered by <jq>, with the owner and name variables and then
        <variables>, the query's own, each a name=value string passed raw
        (-f); every row of every page, in GitHub's order."""
        raw_variable_args = [token for variable in variables for token in ("-f", variable)]
        return json_rows(self._gh(
            ["api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
             *raw_variable_args, "-f", "query=" + query, "--jq", jq]
        ), build)

    def _paged_graphql_cut(self, query: str, jq: str, build: Callable[[object], T],
                           variables: Sequence[str]) -> List[T]:
        """The rows of _paged_graphql's read, in GitHub's order and cut at
        the effective issue-list limit, the last ones dropped."""
        rows = self._paged_graphql(query, jq, build, variables)
        return rows[:effective_issue_list_limit(self.env)]

    def _paged_graphql_rows(self, query: str, jq: str,
                            build: Callable[[object], Tuple[ParentedRow, Optional[str]]],
                            variables: Sequence[str],
                            warner: Callable[[int], None]) -> List[ParentedRow]:
        """The rows of _paged_graphql_cut's listing, <build> making each
        beside its issue's foreign parent. Warns of each foreign parent left
        in the cut listing, then calls <warner> with its row count."""
        rows = foreign_parents_warned(self._paged_graphql_cut(query, jq, build, variables))
        warner(len(rows))
        return rows

    def issues_titled_rows(self, label: str) -> List[IssueRow]:
        """The open issues carrying <label>, oldest first and cut at the
        issue-list limit - the lesser of it and GitHub's search cap, the
        newest dropped - each with its parent and its blockers, in one paged
        GraphQL read; a parent in another repository reads as None, warning.
        Warns, naming the label, when the cut is reached. The label goes in
        raw (-f), so gh neither converts it nor reads an @-label as a file."""
        return self._paged_graphql_rows(
            TITLED_ROWS_QUERY, TITLED_ROWS_JQ, issue_row, ["label=" + label],
            lambda count: labelled_limit_warn(self.env, count, label))

    def issues_open_candidate_rows(self) -> List[CandidateRow]:
        """Every open issue, oldest first and cut at the issue-list limit -
        the lesser of it and GitHub's search cap, the newest dropped - each
        with everything a quick autopilot's candidate line reads, in one paged
        GraphQL read; a parent in another repository reads as None, warning.
        Warns when the cut is reached. A GraphQL listing has no search cap of
        its own: the cut keeps the listed issues the ones the old search
        listing gave."""
        return self._paged_graphql_rows(
            CANDIDATE_ROWS_QUERY, CANDIDATE_ROWS_JQ, candidate_row, [],
            lambda count: issue_list_limit_warn(self.env, count, "the open issues"))

    def issues_labelled_rows(self, *labels: str) -> List[StateRow]:
        """The open issues carrying every label named, oldest first and cut
        at the issue-list limit (the newest dropped), as StateRow records,
        warning, naming the labels, when the cut is reached."""
        args = ["issue", "list", "--state", "open"]
        for label in labels:
            args += ["--label", label]
        rows = STATE_ROW_LISTING.rows(self._gh(
            args + ["--search", "sort:created-asc", "--limit", str(issue_list_limit(self.env)),
                    *STATE_ROW_LISTING.args]
        ))
        labelled_limit_warn(self.env, len(rows), *labels)
        return rows

    def issues_any_labelled_rows(self, *labels: str) -> List[FlowRow]:
        """The open issues carrying any of the labels named, oldest first and
        cut at the issue-list limit - the lesser of it and GitHub's search
        cap, the newest dropped - one cut across all, each with its state,
        title, labels and blockers, in one paged GraphQL read. Warns, naming the
        labels joined by "or", when the cut is reached."""
        rows = self._paged_graphql_cut(FLOW_ROWS_QUERY, FLOW_ROWS_JQ, flow_row,
                                       ["labels[]=" + label for label in labels])
        any_labelled_limit_warn(self.env, len(rows), *labels)
        return rows

    def issue_flow_row(self, n: int) -> FlowRow:
        """Issue #n, open or closed, with its state, title, labels and blockers, as
        issues_any_labelled_rows lists it, in one GraphQL read."""
        return json_record(
            self._issue_graphql(n, ISSUE_FLOW_ROW_QUERY, ISSUE_FLOW_ROW_JQ), flow_row)

    def issues_open_titles(self) -> List[Tuple[int, str]]:
        """Every open issue, pull requests left out, as its number and title,
        newest first as GitHub lists them - every page, never cut at the
        issue-list limit."""
        return parse_numbered_lines(self._gh(
            ["api", "--paginate", "repos/{owner}/{repo}/issues?state=open&per_page=100",
             "--jq", '.[] | select(has("pull_request") | not) | "\\(.number)\\t\\(.title)"']
        ))

    def issues_labelled_bodies(self, *labels: str) -> List[LabelledBody]:
        """The open issues carrying every label named, oldest first and cut
        at the issue-list limit (the newest dropped), each with its labels and
        body, warning when the cut is reached."""
        args = ["issue", "list", "--state", "open"]
        for label in labels:
            args += ["--label", label]
        rows = LABELLED_BODY_LISTING.rows(self._gh(
            args + ["--search", "sort:created-asc", "--limit", str(issue_list_limit(self.env)),
                    *LABELLED_BODY_LISTING.args]
        ))
        labelled_limit_warn(self.env, len(rows), *labels)
        return rows

    def issues_labelled_authored(self, label: str) -> List[AuthoredIssue]:
        """The open issues carrying <label>, oldest first and cut at the
        issue-list limit - the lesser of it and GitHub's search cap, the newest
        dropped - each with its state word, its Authorship and its body, in one
        paged GraphQL read, warning when the cut is reached."""
        rows = self._paged_graphql_cut(AUTHORED_ISSUES_QUERY, AUTHORED_ISSUES_JQ, authored_issue,
                                       ["label=" + label])
        labelled_limit_warn(self.env, len(rows), label)
        return rows

    def issues_labelled_any_state(self, label: str) -> List[AuthoredIssue]:
        """The issues carrying <label>, open or closed, newest first and cut at
        the issue-list limit - the lesser of it and GitHub's search cap, the
        oldest dropped with no warning, since a caller wants the newest - each
        with its state word, its Authorship and its body, in one paged GraphQL
        read."""
        return self._paged_graphql_cut(ANY_STATE_ISSUES_QUERY, AUTHORED_ISSUES_JQ,
                                       authored_issue, ["label=" + label])

    def issue_create(self, title: str, body: str, labels: Sequence[str]) -> int:
        """Files the issue under every label named, its body the text <body>;
        its number. Unparsed where gh succeeded but printed no issue URL."""
        args = ["issue", "create", "--title", title, *_STDIN_BODY]
        for label in labels:
            args += ["--label", label]
        out = self._gh(args, body=body).rstrip("\n")
        number = urlnumber_of(out)
        if number is None:
            raise Unparsed("gh issue create printed no issue URL: " + out)
        return number

    def issue_body_edit(self, n: int, body: str) -> None:
        """Replaces the issue's body with the text <body>."""
        self._gh(["issue", "edit", str(n), *_STDIN_BODY], body=body)

    def issue_comment(self, n: int, body: str) -> None:
        """Posts the text <body> as a comment on the issue."""
        self._gh(["issue", "comment", str(n), *_STDIN_BODY], body=body)

    def issue_comment_url(self, n: int, body: str) -> str:
        """Posts the text <body> as a comment on the issue, as issue_comment
        does, and answers the URL gh printed for it - the first line it
        printed, "" where it printed none."""
        out = self._gh(["issue", "comment", str(n), *_STDIN_BODY], body=body)
        return out.split("\n", 1)[0]

    def issue_relabel(
        self, n: int, add: Sequence[str] = (), remove: Sequence[str] = ()
    ) -> None:
        """One edit adding and removing the labels named; with none named,
        no edit at all."""
        if not add and not remove:
            return
        args = ["issue", "edit", str(n)]
        for label in remove:
            args += ["--remove-label", label]
        for label in add:
            args += ["--add-label", label]
        self._gh(args)

    def issue_close(
        self,
        n: int,
        reason: str = "",
        comment: str = "",
        duplicate_of: Optional[int] = None,
    ) -> None:
        """Closes the issue, reason "completed" or "not planned" (none,
        gh's default), or as a duplicate of issue <duplicate_of> - never given
        with a reason, and needing gh 2.102 or newer - posting the comment on
        it where one is given."""
        args = ["issue", "close", str(n)]
        if reason:
            args += ["--reason", reason]
        if comment:
            args += ["--comment", comment]
        if duplicate_of is not None:
            args += ["--duplicate-of", str(duplicate_of)]
        # gh posts the comment first and closes second, so a failed close can
        # leave the comment, and a rerun would post it twice.
        self._gh(args, compound=bool(comment))

    def issue_reopen(self, n: int) -> None:
        """Reopens the issue."""
        self._gh(["issue", "reopen", str(n)])

    # --- claim operations ---

    def claim_list(self) -> List[ClaimRow]:
        """The claims on origin, by issue number, through the repo pin's git
        adapter, no gh call: refs/orch/claims/* fetched first, pruning the
        local copies of claims since freed, then each claim commit's message
        read. Raises GhFailed with git's reason
        where origin cannot be read, and with none where the refs cannot be
        listed."""
        git = self.repo_pin.git
        failure = git.fetch_prune("origin", CLAIMS_REFSPEC)
        if failure is not None:
            reason = failure.stderr or NO_GIT_REASON
            raise GhFailed(reason if reason.endswith("\n") else reason + "\n")
        refs = git.refs_contents(CLAIMS_PREFIX)
        if refs is None:
            raise GhFailed("")
        return [claim_row(ref, message) for ref, message in refs]

    def claim_create(self, n: int, phase: str, pid: int, host: str, started: str) -> bool:
        """Takes the claim on #n, through the repo pin's git adapter, no gh
        call: a claim commit of the empty tree, its message recording <host>,
        <pid>, <phase> and <started>, pushed to the claim's ref on origin only
        where origin holds none. True when it
        was taken, False when origin already held one - a lost race; any
        other failure raises GhFailed with git's reason."""
        git = self.repo_pin.git
        commit = claim_commit(git, ClaimRow(str(n), host, str(pid), phase, started))
        return claims_taken(git.push_new_ref("origin", commit, claim_ref(n)))

    def claims_create(self, claims: Sequence[ClaimRow]) -> bool:
        """claim_create for each of <claims>, on issues that differ, in one
        push: all of them are taken or none is. False where origin already held
        a claim on one of the issues."""
        git = self.repo_pin.git
        refs = [(claim_commit(git, claim), claim_ref(int(claim.issue))) for claim in claims]
        return claims_taken(git.push_new_refs("origin", refs))

    def claim_delete(self, n: int) -> None:
        """Frees the claim on #n: pushes the delete of its ref to origin
        through the repo pin's git adapter, no gh call. A claim already gone is freed all the same - a push whose
        reason says it does not exist; any other failure raises GhFailed with
        git's reason."""
        failure = self.repo_pin.git.push("origin", ":" + claim_ref(n))
        if failure is None:
            return
        reason = git_push_reason(failure.stderr)
        if "does not exist" not in reason:
            raise GhFailed(reason + "\n")

    # --- PR operations ---

    def pr_create(self, base: str, head: str, title: str, body: str,
                  draft: bool = False, labels: Sequence[str] = ()) -> int:
        """Opens the PR from <head> into <base> - its body the text <body>, a
        draft under <draft>, carrying each label named, in order - and
        answers its number. gh adds the labels in a mutation after the
        create, so the PR can open before they land: given a label the call
        is a compound write, never retried, as a retry would fail on a PR
        that did open. Unparsed where gh succeeded but printed no PR URL."""
        args = ["pr", "create"] + (["--draft"] if draft else [])
        for label in labels:
            args += ["--label", label]
        out = self._gh(args + ["--base", base, "--head", head, "--title", title, *_STDIN_BODY],
                       compound=bool(labels), body=body).rstrip("\n")
        number = urlnumber_of(out, "pull")
        if number is None:
            raise Unparsed("gh pr create printed no PR URL: %s\n" % out)
        return number

    def prs_open(self, head: str, base: str = "") -> List[ListedPr]:
        """The open PRs from the head branch - into the base branch, where one
        is named - newest first, as ListedPr records (Unparsed on a line
        that does not parse), unfiltered: the Trust module's trust_filter_prs
        drops the fork PRs. Cut at the issue-list limit, the
        oldest dropped, with a warning when the cut is reached."""
        args = ["pr", "list", "--head", head]
        if base:
            args += ["--base", base]
        rows = LISTED_PR_LISTING.rows(self._gh(
            args + ["--state", "open", "--limit", str(issue_list_limit(self.env)),
                    *LISTED_PR_LISTING.args]
        ))
        pr_list_limit_warn(self.env, len(rows), open_prs_phrase(head, base), search=False)
        return rows

    def prs_open_bodies(self) -> List[OpenPrBody]:
        """Every open PR, newest first, as OpenPrBody records, a body GitHub
        sends as null read as "" (Unparsed on a line that does not
        parse) - unfiltered: trust_filter_prs drops the fork PRs. Cut at
        the issue-list limit, the oldest dropped, with a warning when the cut
        is reached. pr read's one listing."""
        rows = OPEN_PR_BODY_LISTING.rows(self._gh(
            ["pr", "list", "--state", "open", "--limit", str(issue_list_limit(self.env)),
             *OPEN_PR_BODY_LISTING.args]
        ))
        pr_list_limit_warn(self.env, len(rows), "the open PRs", search=False)
        return rows

    def prs_open_mergeability(self) -> List[OpenPr]:
        """Every open PR, newest first, as OpenPr records - mergeable gh's
        MERGEABLE, CONFLICTING or UNKNOWN (Unparsed on a line that does not
        parse), its CI state and whether it is a draft beside it - unfiltered: trust_filter_prs drops
        the fork PRs.
        Cut at the issue-list limit, the oldest dropped, with a warning when
        the cut is reached. A tick reads it at most once, for sync
        detection (#2325) and pickup, and `autopilot merge` and `autopilot merge-candidates` once
        a run."""
        rows = OPEN_PR_LISTING.rows(self._gh(
            ["pr", "list", "--state", "open", "--limit", str(issue_list_limit(self.env)),
             *OPEN_PR_LISTING.args]
        ))
        pr_list_limit_warn(self.env, len(rows), "the open PRs", search=False)
        return rows

    def prs_open_labelled(self, label: str) -> List[LabelledPr]:
        """The open PRs carrying <label>, oldest first and cut at the
        issue-list limit - the lesser of it and GitHub's search cap, the
        newest dropped - as LabelledPr records (Unparsed on a line that does
        not parse), unfiltered: trust_filter_prs drops the fork PRs. One
        paged GraphQL read, warning when the cut is reached."""
        rows = self._paged_graphql_cut(LABELLED_PRS_QUERY, LABELLED_PRS_JQ,
                                       lambda value: labelled_pr(value, label),
                                       ["label=" + label])
        issue_list_limit_warn(self.env, len(rows), "the open PRs labelled " + label)
        return rows

    def prs_merged(self, head: str, base: str) -> List[MergedPrHead]:
        """The PRs from <head> merged into <base>, newest first, as
        MergedPrHead records, a head SHA GitHub sends as null read as ""
        (Unparsed on a line that does not parse) - unfiltered:
        trust_filter_prs drops the fork PRs. Cut at the issue-list limit, the
        oldest dropped, with a warning when the cut is reached. The finished
        check's read for a side checkout with no flow, which records no PR of
        its own; GitHub reports a squash or rebase merge as merged too, which
        git ancestry never would."""
        rows = MERGED_PR_HEAD_LISTING.rows(self._gh(
            ["pr", "list", "--head", head, "--base", base, "--state", "merged",
             "--limit", str(issue_list_limit(self.env)),
             *MERGED_PR_HEAD_LISTING.args]
        ))
        pr_list_limit_warn(self.env, len(rows), merged_prs_from_phrase(head, base),
                           search=False)
        return rows

    def prs_merged_created(self, head: str, base: str) -> List[MergedPrCreated]:
        """The PRs from <head> merged into <base>, newest opened first, as
        MergedPrCreated records (Unparsed on a line that does not
        parse) - unfiltered: trust_filter_prs drops the fork PRs.
        Cut at the issue-list limit, the oldest dropped, with a warning when
        the cut is reached. pr release's read of the earlier release PRs,
        whose newest opening bounds its list (ADR-0075)."""
        rows = MERGED_PR_CREATED_LISTING.rows(self._gh(
            ["pr", "list", "--head", head, "--base", base, "--state", "merged",
             "--limit", str(issue_list_limit(self.env)),
             *MERGED_PR_CREATED_LISTING.args]
        ))
        pr_list_limit_warn(self.env, len(rows), merged_prs_from_phrase(head, base),
                           search=False)
        return rows

    def prs_merged_closing(self, base: str, since: str) -> List[MergedPr]:
        """Every PR merged into <base> at or after the UTC timestamp
        <since>, newest created first, as MergedPr records, a merge time
        GitHub sends as null read as "" (Unparsed on a line that does not
        parse), a closing issue of another repository left out silently
        (_merged_pr) - unfiltered: trust_filter_prs drops the fork PRs. A
        search, cut at the effective issue-list limit, the oldest dropped,
        with a warning when the cut is reached. The merged-PR backstop's
        listing read (#2478), for a finished checkout with no recorded PR and
        for the tick, bounded by <since> (#3061)."""
        answers = MERGED_PR_LISTING.rows(self._gh(
            ["pr", "list", "--base", base, "--state", "merged",
             "--search", "merged:>=%s sort:created-desc" % since,
             "--limit", str(issue_list_limit(self.env)),
             *MERGED_PR_LISTING.args]
        ))
        pr_list_limit_warn(self.env, len(answers), merged_prs_phrase(base, since), search=True)
        return [self._merged_pr(answer) for answer in answers]

    def pr_merged_closing(self, n: int, base: str) -> List[MergedPr]:
        """PR #n as a list of zero or one MergedPr record, read from gh's one
        line, mergedAt empty where it is unset: the PR when it has merged into
        <base>, none otherwise (_merged_pr_into, Unparsed on an answer that
        does not parse), a closing issue of another repository left out
        silently (_merged_pr) - unfiltered: trust_filter_prs drops a fork
        PR. The merged-PR backstop's read for a recorded PR (#5497)."""
        into, answer = json_record(self._gh(
            ["pr", "view", str(n),
             "--json", "number,headRefName,baseRefName,mergedAt,closingIssuesReferences,"
                       "isCrossRepository,mergeCommit",
             "--jq", '[.number, .headRefName, .baseRefName, (.mergedAt // ""),'
                     ' ' + CLOSING_REFERENCES_JQ + ', .isCrossRepository,'
                     ' (.mergeCommit.oid // "")] | tojson']
        ), _merged_pr_into)
        return [self._merged_pr(answer)] if into == base and answer.merged_at else []

    def _merged_pr(self, answer: MergedPrAnswer) -> MergedPr:
        """<answer> as its MergedPr: the closing references to issues of
        another repository left out, with no warning."""
        own_closing = tuple(
            reference.number for reference in answer.closing
            if self._foreign_end(reference.repository, reference.number) is None)
        return MergedPr(**answer._replace(closing=own_closing)._asdict())

    def prs_merged_bodies(self, base: str, since: str) -> str:
        """The body of every PR merged into <base> - at or after the UTC
        timestamp <since>, newest created first, where it is not empty - each
        followed by a newline, a body GitHub sends as null read as ""
        (merged_body, Unparsed on a line that does not parse): pr release
        reads its issue references out of the whole text (#139), since the
        last release PR was opened (ADR-0075). Cut at the issue-list limit -
        the effective one given a <since>, which makes it a search - the
        oldest dropped, with a warning when the cut is reached."""
        args = ["pr", "list", "--base", base, "--state", "merged"]
        if since:
            args += ["--search", "merged:>=%s sort:created-desc" % since]
        bodies = json_rows(self._gh(
            args + ["--limit", str(issue_list_limit(self.env)),
                    "--json", "body", "--jq", '.[] | (.body // "") | tojson']
        ), merged_body)
        pr_list_limit_warn(self.env, len(bodies), merged_prs_phrase(base, since),
                           search=bool(since))
        return "".join(body + "\n" for body in bodies)

    def pr_body(self, n: int) -> str:
        """The PR's body as GitHub holds it."""
        return _strip_one_newline(
            self._gh(["pr", "view", str(n), "--json", "body", "--jq", ".body"])
        )

    def pr_labels(self, n: int) -> List[str]:
        """The PR's label names, in GitHub's order."""
        return _captured_lines(self._gh(["pr", "view", str(n), "--json", "labels",
                                         "--jq", ".labels[].name"]))

    def pr_refs(self, n: int) -> Tuple[str, str, str]:
        """The PR's head SHA, head branch and base branch, each "" where
        GitHub leaves it unset."""
        lines = _padded_lines(self._gh(
            ["pr", "view", str(n), "--json", "headRefOid,headRefName,baseRefName",
             "--jq", '(.headRefOid // ""), (.headRefName // ""), (.baseRefName // "")']
        ), 3)
        return lines[0], lines[1], lines[2]

    def pr_url_head(self, n: int) -> Tuple[str, str]:
        """The PR's canonical URL and its remote head SHA, each "" where
        GitHub leaves it unset."""
        lines = _padded_lines(self._gh(
            ["pr", "view", str(n), "--json", "url,headRefOid",
             "--jq", '(.url // ""), (.headRefOid // "")']
        ), 2)
        return lines[0], lines[1]

    def pr_state_draft(self, n: int) -> Tuple[str, bool]:
        """The PR's state - OPEN, CLOSED or MERGED - and whether it is a
        draft: only gh's "true" is one."""
        lines = _padded_lines(self._gh(["pr", "view", str(n), "--json", "state,isDraft",
                                        "--jq", ".state, .isDraft"]), 2)
        return lines[0], lines[1] == "true"

    def pr_state_refs(self, n: int) -> PrStateRefs:
        """The PR's state, draft flag - only gh's "true" is a draft - head
        SHA, head branch and base branch, in one read."""
        lines = _padded_lines(self._gh(
            ["pr", "view", str(n), "--json", "state,isDraft,headRefOid,headRefName,baseRefName",
             "--jq", '.state, .isDraft, (.headRefOid // ""), (.headRefName // ""),'
                     ' (.baseRefName // "")']
        ), 5)
        return PrStateRefs(state=lines[0], draft=lines[1] == "true", head_oid=lines[2],
                           head=lines[3], base=lines[4])

    def pr_for_approval(self, n: int) -> ApprovalPr:
        """The PR's ApprovalPr, in one read, so its labels and its head are of
        one moment; Unparsed on an answer that does not parse."""
        return json_record(self._gh(
            ["pr", "view", str(n), "--json",
             "state,isDraft,headRefOid,baseRefName,labels",
             "--jq", "[.state, .isDraft, .headRefOid, .baseRefName, [.labels[].name]]"
                     " | tojson"]
        ), approval_pr)

    def pr_authored(self, n: int) -> AuthoredPr:
        """The PR's AuthoredPr, in one read; Unparsed on an answer that does
        not parse."""
        return json_record(self._gh(
            ["pr", "view", str(n), "--json", "state,baseRefName,headRefOid,author,body",
             "--jq", '[.state, .baseRefName, .headRefOid, (.author.login // ""), .body] | tojson']
        ), authored_pr)

    def pr_label_added(self, n: int, label: str) -> Optional[LabelAddition]:
        """The latest adding of <label>, in any A-Z casing, to the PR, read
        from every page of its events; None where no event adds it. Unparsed
        on an answer that does not parse."""
        events = json_rows(self._gh(
            ["api", "--paginate", "repos/{owner}/{repo}/issues/%d/events?per_page=100" % n,
             "--jq", '.[] | select(.event == "labeled")'
                     ' | [.label.name, (.actor.login // ""), .created_at] | tojson']
        ), label_event)
        return latest_addition(events, label)

    def user_permission(self, login: str) -> str:
        """The user's permission on the repo, one of USER_PERMISSIONS, as
        GitHub folds a finer role into it; Unparsed on any other answer."""
        permission = self._gh(
            ["api", "repos/{owner}/{repo}/collaborators/%s/permission" % quote(login, safe=""),
             "--jq", ".permission"]).rstrip("\n")
        if permission not in USER_PERMISSIONS:
            raise Unparsed("gh answered an unknown permission: %r" % permission)
        return permission

    def commits_compared(self, base: str, head: str) -> Optional[Comparison]:
        """The commit <head> compared with the commit <base>, read from every
        page; None where GitHub has no comparison of the two - a commit it no
        longer holds, or no common ancestor - which it answers as an HTTP
        404. Unparsed on an answer that does not parse."""
        try:
            answer = self._gh(
                ["api", "--paginate", "repos/{owner}/{repo}/compare/%s...%s?per_page=100"
                 % (quote(base, safe=""), quote(head, safe="")),
                 "--jq", '[.status, [.commits[] | [.sha, (.commit.message | split("\n")[0]'
                         ' // "")]]] | tojson'])
        except GhFailed as failed:
            if "HTTP 404" in failed.stderr:
                return None
            raise
        pages = json_rows(answer, comparison_page)
        if not pages:
            raise Unparsed(LISTING_UNPARSED)
        return Comparison(pages[0].contains, [commit for page in pages for commit in page.commits])

    def commit_checks(self, sha: str) -> List[CommitCheck]:
        """The checks of the commit <sha>, its check runs and its commit
        statuses, each by its latest run, in the bucket gh pr checks puts it
        in, with the times it was triggered and its Actions run's attempt
        number, read from every page; none for a commit with none. Unparsed
        on an answer that does not parse."""
        return latest_checks(self._paged_graphql(
            COMMIT_CHECKS_QUERY, COMMIT_CHECKS_JQ, check_row, ["oid=" + sha]))

    def _by_commit(self, shas: Sequence[str], query: str, jq: str,
                   build: Callable[[object], Tuple[str, T]]) -> Dict[str, T]:
        """What <build> makes of each commit of <shas>, by its SHA, in one
        read of <query>, a commits_query, filtered by <jq>. Unparsed on an
        answer that does not parse or leaves a commit out."""
        answered = dict(json_rows(self._gh(
            ["api", "graphql", "-F", "owner={owner}", "-F", "name={repo}",
             "-f", "query=" + query, "--jq", jq]
        ), build))
        if set(answered) != set(shas):
            raise Unparsed(LISTING_UNPARSED)
        return answered

    def commits_with_checks(self, shas: Sequence[str]) -> Set[str]:
        """Those of the commits <shas> that have a check run or a commit
        status, in one read. Unparsed on an answer that does not parse or
        leaves a commit out."""
        answered = self._by_commit(shas, commits_query(shas, "statusCheckRollup { state }"),
                                   COMMITS_WITH_CHECKS_JQ, commit_has_checks)
        return {sha for sha, has_checks in answered.items() if has_checks}

    def prs_merged_by(self, shas: Sequence[str], base: str) -> List[int]:
        """The Repo's PRs merged into the branch <base> by the commits <shas>,
        in the commits' order, each once, in one read; a PR of another
        repository, as a fork's synced commits have, is left out silently.
        Unparsed on an answer that does not parse or leaves a commit out."""
        answered = self._by_commit(shas, merged_by_query(shas), MERGED_BY_JQ, merged_by_commit)
        return list(dict.fromkeys(
            number for sha in shas for number, into in answered[sha] if into == base))

    def pr_mergeability(self, n: int) -> Mergeability:
        """The PR's Mergeability, in one read. Unparsed on an answer that
        does not parse."""
        lines = _padded_lines(self._gh(
            ["pr", "view", str(n), "--json", "mergeable,mergeStateStatus",
             "--jq", ".mergeable, .mergeStateStatus"]
        ), 2)
        return mergeability_of(lines[0], lines[1])

    def pr_look(self, n: int) -> PrLook:
        """The PR's PrLook, its checks those of its newest commit, each by its
        latest run and in the bucket pr_checks gives it, in one request for each
        100 of them. Unparsed on an answer that does not parse."""
        pages = json_rows(self._gh(
            ["api", "graphql", "--paginate", "-F", "owner={owner}", "-F", "name={repo}",
             "-F", "number=%d" % n, "-f", "query=" + PR_LOOK_QUERY, "--jq", PR_LOOK_JQ]
        ), pr_look_page)
        if not pages:
            raise Unparsed(LISTING_UNPARSED)
        first = pages[0]
        rows = [row for page in pages for row in page.rows]
        return PrLook(first.state, first.head_oid, first.labels, first.mergeability,
                      required=pr_checks_of([row for required, row in rows if required]),
                      checks=pr_checks_of([row for _, row in rows]))

    def pr_merge(self, n: int, sha: str) -> Union[Merged, MergeRefusal]:
        """Merges the PR with a merge commit while its head is <sha>, asking
        for no branch deletion: Merged once it merged, else GitHub's refusal.
        GhFailed where GitHub gave no answer, so it may have merged. GitHub
        merges past the base's protection for an admin that it exempts, so the
        caller reads pr_mergeability's <blocked> first. A compound write: a
        rate limit met is given up on at once, never waited out, since the
        caller's reads would be old by then."""
        try:
            answer = self._gh(
                ["api", "--method", "PUT", "repos/{owner}/{repo}/pulls/%d/merge" % n,
                 "-f", "merge_method=merge", "-f", "sha=" + sha], compound=True)
        except GhFailed as failed:
            return merge_refusal(failed)
        return merged_answer(answer)

    def pr_diff(self, n: int) -> str:
        """The PR's diff, as gh prints it."""
        return self._gh(["pr", "diff", str(n)])

    def pr_comments(self, n: int) -> List[dict]:
        """The PR's comments as gh answers them, as issue_comments answers an
        issue's. Unparsed when gh's answer is no comment list."""
        return parse_comments(self._gh(["pr", "view", str(n), "--json", "comments"]))

    def pr_ready(self, n: int) -> None:
        """Marks the draft PR ready for review."""
        self._gh(["pr", "ready", str(n)])

    def pr_draft(self, n: int) -> None:
        """Turns the ready PR back into a draft."""
        self._gh(["pr", "ready", str(n), "--undo"])

    def pr_comment(self, n: int, body: str) -> None:
        """Posts the text <body> as a comment on the PR."""
        self._gh(["pr", "comment", str(n), *_STDIN_BODY], body=body)

    def pr_comment_edit(self, url: str, body: str) -> None:
        """Replaces the text of the PR comment at <url>, as pr_comments gives
        it, with <body>, in place. Unparsed on a URL naming no comment."""
        self._gh(["api", "--method", "PATCH",
                  "repos/{owner}/{repo}/issues/comments/%d" % comment_id(url),
                  "-F", "body=@-"], body=body)

    def pr_body_edit(self, n: int, body: str) -> None:
        """Replaces the PR's body with the text <body>."""
        self._gh(["pr", "edit", str(n), *_STDIN_BODY], body=body)

    def pr_title_edit(self, n: int, title: str) -> None:
        """Replaces the PR's title."""
        self._gh(["pr", "edit", str(n), "--title", title])

    def pr_label_add(self, n: int, label: str) -> None:
        """Adds the label to the PR, removing none."""
        self._gh(["pr", "edit", str(n), "--add-label", label])

    def pr_label_remove(self, n: int, label: str) -> None:
        """Removes the label from the PR; one it does not carry is no
        failure."""
        self._gh(["pr", "edit", str(n), "--remove-label", label])

    def pr_checks(self, n: int, scope: str) -> Checks:
        """The PR's checks - the ones branch protection requires under scope
        "required", else every check on its head - in gh's order; none where
        gh reports no checks, or no required ones, gh's stderr saying so kept
        as their <reported> line. gh exits 8 for pending
        checks, still answering the JSON: that is read as an answer, and
        where it leaves nothing readable, one pending check with no name or
        link stands for it. Unparsed "gh pr checks answered with something jq
        could not read" on any other answer that does not parse."""
        args = ["pr", "checks", str(n)] + (["--required"] if scope == "required" else [])
        args += ["--json", "bucket,name,link"]
        try:
            status, out = self.limits.run(
                lambda: self._run_status(args, (0, CHECKS_PENDING_EXIT)))
        except GhFailed as failed:
            if _NO_CHECKS.search(failed.stderr):
                return Checks(reported=failed.stderr)
            raise
        pending = [Check("pending", "", "")] if status == CHECKS_PENDING_EXIT else []
        try:
            return Checks(parse_checks(out) or pending)
        except Unparsed:
            if pending:
                return Checks(pending)
            raise Unparsed(CHECKS_UNPARSED) from None

    def pr_close(self, n: int, comment: str = "") -> None:
        """Closes the PR, posting <comment> on it where one is given. One closed
        already is no failure, and a merged one is."""
        args = ["pr", "close", str(n)]
        if comment:
            args += ["--comment", comment]
        # gh posts the comment first and closes second, so a failed close can
        # leave the comment, and a rerun would post it twice.
        self._gh(args, compound=bool(comment))

    # --- CI-evidence operations (#476): each decides nothing ---

    def _api_read(self, absent: str, path: str, read: Callable[[object], List[str]],
                  *args: str) -> List[str]:
        """One `gh api <path> <args>` read, its JSON answer read by <read>
        into lines. A failure whose stdout or stderr names <absent> - GitHub's
        message for an absence it answers as an error - is no lines; any
        other passes gh's stderr through. An answer <read> cannot read raises
        Unparsed "gh api answered with something jq could not read"."""
        try:
            answer = self._gh(["api", path, *args])
        except GhFailed as failed:
            if absent and absent in failed.stdout + "\n" + failed.stderr:
                return []
            raise
        try:
            return read(_json(answer))
        except (Unparsed, JqUnreadable):
            raise Unparsed(API_UNPARSED) from None

    def branch_required_checks(self, branch: str) -> List[str]:
        """The check contexts classic branch protection requires on
        <branch>, each once, in jq's sort order; none for an unprotected
        branch - GitHub's 404 "Branch not protected". A bare 404 "Not Found",
        from lacking access, fails it as any other failure does."""

        def contexts(answer) -> List[str]:
            listed = _jq_each(jq_alternative(jq_field(answer, "contexts"), []))
            checks = _jq_each(jq_alternative(jq_field(answer, "checks"), []))
            listed = listed + [jq_field(check, "context") for check in checks]
            return _jq_raw_lines(_jq_unique(listed))

        return self._api_read(
            "Branch not protected",
            "repos/{owner}/{repo}/branches/%s/protection/required_status_checks"
            % quote(branch, safe="/"),
            contexts)

    def pr_commits_checked(self, n: int) -> CommitsChecked:
        """Whether the base branch tip, then each of PR #n's first 100
        commits, has any check run or commit status, from one GraphQL read
        (CommitsChecked)."""
        lines = self._api_read("", "graphql", _commits_checked_lines,
                               "-F", "owner={owner}", "-F", "name={repo}", "-F", "number=%d" % n,
                               "-f", "query=" + PR_COMMITS_CHECKED_QUERY)
        return parse_commits_checked("".join(line + "\n" for line in lines))

    def branch_rules(self, branch: str) -> List[str]:
        """The type of every rule the repo's rulesets apply to <branch>, in
        GitHub's order; none for none. The read takes every page, 100 rules
        to a page, which gh joins into one JSON array. As jq's `.[]` reads
        it, an object's values are its rules; an answer that is neither an
        array nor an object, or a rule that is neither an object nor null,
        raises Unparsed."""
        return self._api_read(
            "", "repos/{owner}/{repo}/rules/branches/%s?per_page=100" % quote(branch, safe="/"),
            lambda answer: _jq_raw_lines([jq_field(rule, "type") for rule in _jq_each(answer)]),
            "--paginate")

    # --- GitHub Actions operations ---

    def run_rerun(self, run: int) -> None:
        """Reruns the failed jobs of Actions run <run>. The id is always
        given: `gh run rerun` with none opens a prompt."""
        self._gh(["run", "rerun", str(run), "--failed"])

    def run_rerun_failed_jobs(self, run: int) -> Optional[str]:
        """Reruns the failed jobs of Actions run <run>, as run_rerun does,
        telling a refusal apart: None once GitHub accepted it, else its reason
        for refusing. GhFailed where GitHub gave no answer. Through `gh api`,
        since `gh run rerun` words a 403 without its status."""
        try:
            self._gh(["api", "--method", "POST",
                      "repos/{owner}/{repo}/actions/runs/%d/rerun-failed-jobs" % run])
        except GhFailed as failed:
            return refusal_reason(failed)
        return None

    def run_started_at(self, run: int) -> str:
        """When the latest attempt of Actions run <run> started, a UTC
        timestamp. Unparsed where GitHub gives none."""
        started = self._gh(["api", "repos/{owner}/{repo}/actions/runs/%d" % run,
                            "--jq", '.run_started_at // ""']).rstrip("\n")
        if iso_epoch(started) is None:
            raise Unparsed("gh answered no start time of Actions run %d: %r" % (run, started))
        return started

    def job_failed_log(self, job: int) -> str:
        """The failed steps' log of Actions job <job>, as gh prints it."""
        return self._gh(["run", "view", "--job", str(job), "--log-failed"])

    # --- label operations ---

    def label_create(self, name: str, colour: str, description: str) -> None:
        """Creates the label where the repo has none of that name; fails
        where it has one, leaving it as it is."""
        self._gh(["label", "create", name, "--color", colour, "--description", description])

    def label_upsert(self, name: str, colour: str, description: str) -> None:
        """Creates the label, or rewrites the one that exists, to that colour
        and description."""
        self._gh(["label", "create", name, "--force", "--color", colour,
                  "--description", description])

    def labels(self, limit: int) -> List[str]:
        """The names of the repo's labels, at most <limit> of them, in
        GitHub's order; none for a repo with none."""
        answer = self._gh(["label", "list", "--limit", str(limit), "--json", "name",
                           "--jq", ".[].name"])
        return [name for name in answer.split("\n") if name]

    def labels_detail(self, limit: int) -> List[Tuple[str, str, str]]:
        """The repo's labels, at most <limit> of them, in GitHub's order,
        each (name, colour, description) as gh's @tsv prints them - the
        colour without a leading #, the description possibly empty; none for
        a repo with none. A filing reads them, and so does the label
        check, at most once a tick and once a run of `autopilot merge`."""
        answer = self._gh(["label", "list", "--limit", str(limit),
                           "--json", "name,color,description",
                           "--jq", '.[] | [.name, .color, (.description // "")] | @tsv'])
        return parse_label_details(answer)

    # --- repo operations ---

    def repo_default_branch(self, repo: str) -> str:
        """The default branch of <repo>, named [HOST/]OWNER/REPO, as gh
        answers it less its trailing newlines: a caller validates it. The
        repo goes in gh's argv because `gh repo view` ignores GH_REPO and
        would otherwise read gh's own default repo."""
        return self._gh(
            ["repo", "view", repo, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name"]
        ).rstrip("\n")

    def repo_local_default(self) -> str:
        """gh's own default repo for this checkout, the first line of the bare
        OWNER/REPO gh prints even for one off github.com; "" where none is
        set, which gh says on stderr, exiting 0. Read from local git config,
        so no network is needed."""
        return self._gh(["repo", "set-default", "--view"]).split("\n", 1)[0]

    def auth_status(self, host: str) -> None:
        """Returns where gh's active account on <host> is authenticated;
        raises GhFailed where it is not, or gh cannot tell, carrying gh's
        report on both streams - its text is the only signal telling "not
        authenticated" from "could not connect". Both flags are needed: gh
        checks every account on every host otherwise, and one stale account
        fails it."""
        self._gh(["auth", "status", "--active", "--hostname", host])

    # --- the autopilot container's unpinned operations ---
    # Made before any clone exists, so none names the checkout's repo: each
    # runs gh with the adapter's env, never reading the pin, and outside the
    # rate-limit handling, as the bash entrypoint ran them.

    def _run_unpinned(self, args: Sequence[str], capture: bool) -> str:
        """gh run once with <args> and the adapter's env, unpinned: its
        stdout captured when <capture>, else passed through, and its stderr
        passed through either way. A failure raises GhFailed carrying no
        stderr: gh's report has already gone through. The one exception is a
        gh that could not be started, which ran no report: its GhFailed
        carries the reason as its stderr."""
        sys.stdout.flush()
        sys.stderr.flush()
        run = _start_gh(
            args,
            env=dict(self.env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else None,
        )
        if run.returncode != 0:
            raise GhFailed("")
        return _text(run.stdout) if capture else ""

    def auth_setup_git(self) -> None:
        """Sets gh up as git's HTTPS credential helper, its output passed
        through."""
        self._run_unpinned(["auth", "setup-git"], capture=False)

    def api_user(self) -> Tuple[str, str]:
        """The token owner's login and id (parse_user)."""
        return parse_user(self._run_unpinned(["api", "user"], capture=True))

    def repo_clone(self, repo: str, directory: str) -> None:
        """Clones <repo> into <directory>, gh's output passed through."""
        self._run_unpinned(["repo", "clone", repo, directory], capture=False)

    # --- sub-issue and dependency operations ---

    def sub_issues_supported(self) -> Optional[bool]:
        """Whether this GitHub answers the sub-issues endpoint, asked of the
        repo's most recent issue: True where it answers, False only where it
        answers HTTP 404, None where the repo has no issue to ask it of.
        Every other failure - of the issue listing, or of the endpoint with
        any other status or no connection - passes gh's stderr through."""
        newest = self._gh(["issue", "list", "--state", "all", "--limit", "1", "--json",
                           "number", "--jq", ".[0].number // empty"]).rstrip("\n")
        if not newest:
            return None
        try:
            self._gh(["api", "repos/{owner}/{repo}/issues/%s/sub_issues" % newest])
        except GhFailed as failed:
            if "HTTP 404" in failed.stderr:
                return False
            raise
        return True

    def issue_parent(self, n: int) -> Optional[int]:
        """The number of the issue #n is a sub-issue of, or None; a parent in
        another repository reads as None, warning. Read from the issue
        itself, so every gh failure is a real one."""
        parent = parse_issue_parent(self._gh(
            ["api", "repos/{owner}/{repo}/issues/%d" % n, "--jq", ISSUE_PARENT_JQ]))
        if parent.foreign is not None:
            foreign_parent_warn(n, parent.foreign)
        return parent.number

    def sub_issues(self, parent: int) -> List[SubIssue]:
        """Every sub-issue of the parent in the parent's own repository, open
        or closed, in the order GitHub published them; none for a parent with
        none. One of another repository is left out, warning."""
        rows, foreign = parse_sub_issues(self._gh(
            ["api", "--paginate", "repos/{owner}/{repo}/issues/%d/sub_issues" % parent,
             "--jq", SUB_ISSUES_JQ]
        ))
        foreign_sub_issues_warn(parent, foreign)
        return rows

    @functools.cached_property
    def _repo_github_name(self) -> str:
        """GitHub's own owner/name for the pinned Repo, which the pin may name
        by one GitHub no longer uses; read once per adapter. Unparsed naming
        an answer that is no owner/name."""
        name = self._gh(["api", "repos/{owner}/{repo}", "--jq", ".full_name"]).rstrip("\n")
        if not re.fullmatch(r"[^/\s]+/[^/\s]+", name):
            raise Unparsed("gh answered a repo name that is no owner/name: " + name)
        return name

    def _foreign_end(self, repository: str, n: int) -> Optional[str]:
        """foreign_end's answer for issue #n of <repository>, an owner/name
        GitHub answered, against the pinned Repo. Only a repository that
        differs from the pin costs the read of GitHub's own name for the
        Repo."""
        pinned = owner_name(self.repo_pin.resolve().name)
        own = pinned if same_repo(repository, pinned) else self._repo_github_name
        return foreign_end(own, repository, n)

    def blockers(self, n: int) -> List[int]:
        """The issues #n is blocked by, open or closed, in GitHub's order, all
        of them the Repo's: GhFailed naming one of another repository, a
        foreign link, which is refused, never dropped, so no answer can
        disagree with GitHub's own open-blocker count."""
        rows = parse_blockers(self._gh(
            ["api", "--paginate",
             "repos/{owner}/{repo}/issues/%d/dependencies/blocked_by" % n,
             "--jq", BLOCKERS_JQ]
        ))
        for row in rows:
            foreign = self._foreign_end(row.repository, row.number)
            if foreign is not None:
                raise foreign_blocker_refusal(n, foreign)
        return [row.number for row in rows]

    def issue_blockers(self, n: int) -> List[IssueBlocker]:
        """The issues #n is blocked by, open or closed, in GitHub's order,
        each of another repository kept with its repository's name - unlike
        blockers, which refuses one."""
        return json_rows(
            self._issue_graphql(n, ISSUE_BLOCKERS_QUERY, ISSUE_BLOCKERS_JQ), issue_blocker)

    def issue_api_id(self, n: int) -> str:
        """The issue's REST id, which the sub-issue and dependency writes name
        the other issue by - a caller that must have no read fail between its
        writes calls this, or issue_state_keeping_id, for each first. It never
        changes, so a successful read is kept and #n is read once; a failed
        read keeps nothing and is asked again."""
        if n not in self._api_ids:
            answer = self._gh(["api", "repos/{owner}/{repo}/issues/%d" % n, "--jq", ".id"])
            self._api_ids[n] = answer.rstrip("\n")
        return self._api_ids[n]

    def issue_state_keeping_id(self, n: int) -> str:
        """issue_state's answer, OPEN, CLOSED or PULL, from one read of the
        issue's REST object, whose id is kept as issue_api_id keeps it: a
        write that names #n after this makes no id read. The state is never
        kept, so each call asks again."""
        state, api_id = json_record(self._gh(
            ["api", "repos/{owner}/{repo}/issues/%d" % n, "--jq", ISSUE_STATE_ID_JQ]
        ), state_and_id)
        self._api_ids[n] = str(api_id)
        return state

    def sub_issue_link(self, parent: int, child: int) -> None:
        """Links the child as a sub-issue of the parent."""
        child_id = self.issue_api_id(child)
        self._gh(["api", "--method", "POST", "repos/{owner}/{repo}/issues/%d/sub_issues" % parent,
                  "-F", "sub_issue_id=" + child_id])

    def sub_issue_unlink(self, parent: int, child: int) -> None:
        """Unlinks the child from the parent's sub-issues."""
        child_id = self.issue_api_id(child)
        self._gh(["api", "--method", "DELETE", "repos/{owner}/{repo}/issues/%d/sub_issue" % parent,
                  "-F", "sub_issue_id=" + child_id])

    def blocker_add(self, n: int, blocker: int) -> None:
        """Marks #n as blocked by the blocker."""
        blocker_id = self.issue_api_id(blocker)
        self._gh(["api", "--method", "POST",
                  "repos/{owner}/{repo}/issues/%d/dependencies/blocked_by" % n,
                  "-F", "issue_id=" + blocker_id])

    def blocker_remove(self, n: int, blocker: int) -> None:
        """Removes the link that marks #n as blocked by the blocker."""
        blocker_id = self.issue_api_id(blocker)
        self._gh(["api", "--method", "DELETE",
                  "repos/{owner}/{repo}/issues/%d/dependencies/blocked_by/%s" % (n, blocker_id)])


def open_issue_read(
    gh, n: str, not_open: str, body: bool = False, hint: str = ""
) -> Tuple[List[str], str]:
    """Issue <n>'s labels and - only when <body> is asked for, else "" - its
    body, from one state read, <n> a plain number as given. A failed read
    dies through gh_die "read issue #<n>" with the hint; an issue that is not
    OPEN dies with <not_open>, verbatim, since the callers' messages are not
    one shape. It checks no label: each caller keeps its own label test."""
    what = "read issue #" + n
    if body:
        state, labels, text = gh_or_die(what, gh.issue_state_labels_body, int(n), hint=hint)
    else:
        state, labels = gh_or_die(what, gh.issue_state_labels, int(n), hint=hint)
        text = ""
    if state != "OPEN":
        die(not_open)
    return labels, text


def adapter(
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[str] = None,
    pin: Optional[RepoPin] = None,
):
    """The gh adapter a command runs on: the store-backed fake when
    ORCH_GH_FAKE_STORE is set in <env> (the process's own when None), else
    the real one; either pinned by <pin>, else to the repo of the checkout at
    <cwd> - a caller that reads the pin itself hands it in, so the repo is
    resolved once."""
    env = os.environ if env is None else env
    pin = RepoPin(env, Git(cwd=cwd)) if pin is None else pin
    store = env.get("ORCH_GH_FAKE_STORE", "")
    if store:
        from orch.gh_fake import FakeGh

        return FakeGh(store, env, pin=pin)
    return Gh(pin, env)


def adapter_of(gh, env: Mapping[str, str], pin: Optional[RepoPin] = None) -> Callable[[], object]:
    """A noun's gh adapter, made at its first GitHub call: a callable
    answering <gh> when one was handed in, else adapter(<env>, pin=<pin>)
    - made at the first call and answered from then on, so a limit setting
    made through one call is seen through every later one, and an op that
    makes no GitHub call makes none."""

    @functools.cache
    def gh_of():
        return gh if gh is not None else adapter(env, pin=pin)

    return gh_of
