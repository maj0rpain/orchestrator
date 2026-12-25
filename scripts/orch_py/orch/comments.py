"""The Comments module, holding what the issue, finding-triage, review-pass
and pr nouns, the issue timeline, the Merge approval, Base notice, Batch
landing and Batch step modules and the ticket module's `ticket retire` (run by
spec-review apply) use: the one reader of an issue's or a PR's trusted comments,
which raises where it fails, the two forms that wrap it - a dying one and one
that hands its failure back - its answer from comments a listing already read
(trusted_among), whether a PR has a marked comment (marked_posted), the rendered
shape every comments read writes, and the rendered read.

The adapter answers gh's raw comment objects; here they are normalised to
{author, createdAt, body, url}, the author its login, and the untrusted ones
dropped (orch.trust) before anything else reads them.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from orch import trust
from orch.flow_state import recorded_number
from orch.gh import Unparsed, gh_or_die, gh_or_reason
from orch.jq import jq_tostring
from orch.marked_comment import marked_comment_info

# The kinds of thing a comment read reads the comments of.
KINDS = ("issue", "pr")
# The one reason given wherever a comments read fails with no gh reason: an
# answer that does not parse, a body that is no text included.
UNPARSED = "its comments did not parse"


def normalised(comments: List[object]) -> List[dict]:
    """Each comment as {author, authorAssociation, createdAt, body, url},
    the author its login, the body always a str ("" for an absent or null
    one); any other missing field is None. Unparsed when a comment or its
    author is no object, or its body is no text - false included - whoever
    wrote it: the check reads the body's type, never its text."""
    out = []
    for comment in comments:
        if not isinstance(comment, dict):
            raise Unparsed("a comment is no object")
        author = comment.get("author")
        if author is not None and not isinstance(author, dict):
            raise Unparsed("a comment's author is no object")
        body = comment.get("body")
        if body is None:
            body = ""
        if not isinstance(body, str):
            raise Unparsed("a comment body is no text")
        out.append({
            "author": None if author is None else author.get("login"),
            "authorAssociation": comment.get("authorAssociation"),
            "createdAt": comment.get("createdAt"),
            "body": body,
            "url": comment.get("url"),
        })
    return out


def trusted_or_raise(gh, n: str, kind: str = "issue") -> List[dict]:
    """Issue or PR <n>'s trusted comments, by <kind> (issue or pr), each
    {author, createdAt, body, url}, the body always a str ("" for an absent
    one): Unparsed on an answer that is no comment list or holds a comment,
    author or body of the wrong type, GhFailed with gh's stderr on a gh
    failure. <n> goes to gh through recorded_number, so one that is no plain
    number reaches gh as it is. The trust filter's line names #<n>. Any
    other <kind> is a programming error, a ValueError."""
    if kind not in KINDS:
        raise ValueError("comments: unknown kind: %s (want issue|pr)" % kind)
    read = gh.issue_comments if kind == "issue" else gh.pr_comments
    return trusted_among(n, read(recorded_number(n)))


def trusted_among(n: str, comments: List[object]) -> List[dict]:
    """The trusted ones of <comments>, issue or PR <n>'s as gh answers them,
    in trusted_or_raise's shape, for a caller that has read them: Unparsed on
    a comment, author or body of the wrong type. The trust filter's line names
    #<n>."""
    kept = trust.filter_comments(n, normalised(comments))
    for comment in kept:
        del comment["authorAssociation"]
    return kept


def marked_posted(gh, pr: int, kind: str, arg: str) -> bool:
    """Whether PR #<pr> has a marked comment of <kind> naming <arg>, a trusted
    comment. Raises GhFailed on a failed read."""
    infos = map(marked_comment_info, trusted_or_raise(gh, str(pr), "pr"))
    return any((info.kind, info.arg) == (kind, arg) for info in infos)


def trusted_read(gh, n: str, kind: str = "issue") -> Tuple[Optional[List[dict]], str]:
    """trusted_or_raise's comments and "", never dying: on an answer that
    does not parse, a body that is no text included, None and ""; on a gh
    failure None and gh's reason. Its ValueError on an unknown <kind> is
    raised as it is."""
    return gh_or_reason(trusted_or_raise, gh, n, kind)


def trusted(gh, what: str, n: str, hint: str = "", kind: str = "issue",
            code: int = 1) -> List[dict]:
    """trusted_or_raise's comments, dying through gh_or_die where gh fails
    or its answer does not parse, exit <code>: a gh failure as "gh could not
    <what>", then " - <hint>" when a hint is given; an answer that does not
    parse, a body that is no text included, as "could not <what>: its
    comments did not parse", never hinted. Its ValueError on an unknown <kind> is raised as it is."""
    return gh_or_die(what, trusted_or_raise, gh, n, kind, hint=hint, code=code,
                     unparsed="could not %s: %s" % (what, UNPARSED))


def render(comments: List[dict]) -> str:
    """The rendered shape: each comment opened by a marker line naming its
    author and its timestamp, one blank line between comments, bodies as
    they are; "" for none."""
    return "\n\n".join(
        "<!-- comment @%s %s -->\n%s" % (
            jq_tostring(c.get("author")), jq_tostring(c.get("createdAt")), c["body"],
        )
        for c in comments
    )


def rendered(gh, what: str, n: str, kind: str, code: int = 1) -> str:
    """trusted's comments rendered, as bash's comments_rendered assigned them:
    the trailing newlines dropped, as a `$(...)` capture drops them. Its
    failures are trusted's, exit <code>."""
    return render(trusted(gh, what, n, kind=kind, code=code)).rstrip("\n")
