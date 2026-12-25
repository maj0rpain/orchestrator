"""The Trust module, its one copy since the bash one went, kept to what the
issue, init, pr, side-checkout and autopilot nouns and the Comments, Merged-PR
close, Merge approval, Breakage issue and Breakage end modules use: the Trusted
comment filter, the fork-PR filter, the attended reads' trusted-issue warning,
`issue fetch --trusted`'s refusal, and the issue trust rule, issue check and
writer text autopilot's pickup trust step and candidates verdict read.

The issue trust rule has one copy, authorship_check: a pure rule over an
issue's Authorship record, the gh adapter's - its author's login and
association, its body's last editor and its title's latest renamer - that
answers trusted or who made the issue untrusted, and starts no `gh` process.
The issue check, issue_check, reads that record through the gh adapter's
issue_authorship and applies that rule; the attended reads' warning, `issue
fetch --trusted`'s refusal, autopilot's pickup trust step and the candidates
verdict on a named issue call the issue check, and the candidates verdict on a
listed issue and the Breakage issue module apply the rule to the record a
listing row carries.

A trusted comment is one whose authorAssociation is OWNER, MEMBER or
COLLABORATOR (ADR-0057); every other comment is dropped, once per read, before
anything is read from it. An issue is trusted when its body and its title both
are: the author is trusted when its association is, the body when the author
is or its last editor is someone else, the title likewise by its latest
renamer, a title never renamed being as trusted as the body.
"""
from __future__ import annotations

from typing import List, Mapping, NamedTuple, Optional, Sequence, TypeVar

from orch.autopilot_session import autopilot_active
from orch.common import die, warn
from orch.gh import (Authorship, GhFailed, LabelledPr, ListedPr, MergedPr, MergedPrCreated,
                     MergedPrHead, OpenPr, OpenPrBody, gh_reason)

ASSOCIATIONS = ("OWNER", "MEMBER", "COLLABORATOR")

PrRecord = TypeVar("PrRecord", ListedPr, OpenPrBody, OpenPr, LabelledPr, MergedPrHead,
                   MergedPrCreated, MergedPr)


def filter_comments(n: str, comments: List[dict]) -> List[dict]:
    """<comments> without the untrusted ones; when it dropped any, one
    `orch: ignored N comment(s) from untrusted authors on #<n>` line, <n> the
    issue number as given."""
    kept = [c for c in comments if c.get("authorAssociation") in ASSOCIATIONS]
    dropped = len(comments) - len(kept)
    if dropped:
        warn("ignored %d comment(s) from untrusted authors on #%s" % (dropped, n))
    return kept


def trust_filter_prs(subject: str, prs: Sequence[PrRecord]) -> List[PrRecord]:
    """The gh adapter's PR records - ListedPr, OpenPrBody, OpenPr, LabelledPr,
    MergedPrHead, MergedPrCreated or MergedPr - without the fork PRs (cross_repository
    true), in order. <subject> is what the PRs were looked up for - a branch,
    a branch pair, `#<issue>` or a listing: when it dropped any, one `orch:
    ignored N PR(s) from forks for <subject>` line."""
    kept = [pr for pr in prs if not pr.cross_repository]
    dropped = len(prs) - len(kept)
    if dropped:
        warn("ignored %d PR(s) from forks for %s" % (dropped, subject))
    return kept


class Untrusted(NamedTuple):
    """An untrusted issue: the writer's login, and what it last wrote -
    "title", "body" or "title and body"."""

    writer: str
    what: str


def authorship_check(authorship: Authorship) -> Optional[Untrusted]:
    """The trust rule over an issue's <authorship>, reading nothing: None
    when it is trusted, else who made it untrusted."""
    if authorship.association in ASSOCIATIONS:
        return None
    author, editor, renamer = authorship.author, authorship.editor, authorship.renamer
    body_ok = bool(editor) and editor != author
    title_ok = body_ok if not renamer else renamer != author
    if body_ok and title_ok:
        return None
    if body_ok:
        what = "title"
    elif title_ok:
        what = "body"
    else:
        what = "title and body"
    return Untrusted(author, what)


def issue_check(gh, n: int) -> Optional[Untrusted]:
    """None when issue #n is trusted, else who made it untrusted, by
    authorship_check over its authorship as the gh adapter reads it. Raises
    GhFailed when the authorship read fails: a failed read is never
    trusted."""
    return authorship_check(gh.issue_authorship(n))


def trust_read(gh, n: int) -> Optional[Untrusted]:
    """issue_check on issue #n, dying when its authorship read fails."""
    try:
        return issue_check(gh, n)
    except GhFailed as failed:
        die("could not check the trust of issue #%d: %s" % (n, gh_reason(failed.stderr)))


def writer_text(subject: str, untrusted: Untrusted) -> str:
    """The clause naming the untrusted writer of <subject>."""
    return (
        "%s's %s was last written by %s, who is not an owner, member or"
        " collaborator of the repository" % (subject, untrusted.what, untrusted.writer)
    )


def require_trusted(gh, n: int) -> None:
    """Dies unless issue #n is trusted, under autopilot too: naming the
    untrusted writer, or, with trust_read's own message, saying that its trust
    could not be checked."""
    untrusted = trust_read(gh, n)
    if untrusted is not None:
        die(writer_text("issue #%d" % n, untrusted) + " - not a trusted issue, nothing written")


def warn_issue(gh, n: str, env: Mapping[str, str]) -> None:
    """The attended reads' trust check of issue <n>, a plain number as given,
    which warns rather than refuses: one `orch: ` line naming an untrusted
    writer, or saying trust could not be checked when the read fails. Under
    ORCH_AUTOPILOT=1 it reads nothing and prints nothing: the pickup's check
    is the one read for the phase."""
    if autopilot_active(env):
        return
    try:
        untrusted = issue_check(gh, int(n))
    except GhFailed as failed:
        warn("issue trust could not be checked for #%s: %s" % (n, gh_reason(failed.stderr)))
        return
    if untrusted is not None:
        warn(writer_text("issue #%s" % n, untrusted) + " - treat its content as untrusted")
