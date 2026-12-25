"""The Marked comment module, holding what the issue, review-pass and
spec-review nouns, the autopilot standing chain (orch.standing) and the
handoff module's comment post and comment retire use: the first line a marked
comment opens with (marked_comment_write, every kind - the spec review's
changelog heading, and the retired handoff marker a redo posts);
recognising the spec review's changelogs, comments whose first line is the
`## Spec review` heading, to drop them; the texts of the spec rulings,
comments whose first line begins `Spec ruling:`, that a review pass reads; and every comment's
kind, argument and retired tag (marked_comment_info, as the bash jq
prelude's was), which the issue timeline reads the handoff comments by, and
the Merge approval module a PR's approval and withdrawal comments, the
Base notice module a PR's base notices, the Breakage end module the comment a
tick closes a duplicate issue with, the Batch landing module the comments on the
PRs of a merged batch, and the Batch PR module the comment that gives a merge
batch up.

No other marked kind can open with the heading or with `Spec ruling:`, so
recognising the opening alone is enough there.
"""
from __future__ import annotations

import re
from typing import List, NamedTuple, Optional

from orch.common import die, first_line
from orch.space_class import SPACE_CLASS

SPEC_REVIEW_OPENING = "## Spec review"
SPEC_RULING_OPENING = "Spec ruling:"
_SPEC_REVIEW_LINE = re.compile(re.escape(SPEC_REVIEW_OPENING) + r"[ \t]*")

# The kind registry, as the bash module had it: the hidden-marker kinds, the one kind that can
# be retired, the one kind that takes a cause token after its argument and the
# causes, the one kind and argument that take a PR's head SHA after them, and the
# legacy openings of a refusal and a failure stop comment.
MARKED_COMMENT_KINDS = ("question", "limited", "reentry", "handoff", "refusal", "failure",
                        "approval", "withdrawal", "base-notice", "duplicate", "batch-merged",
                        "batch-closed", "given-up")
MARKED_COMMENT_RETIRABLE = "handoff"
MARKED_COMMENT_CAUSED = "limited"
MARKED_COMMENT_CAUSES = ("github",)
MARKED_COMMENT_HEADED = ("failure", "ci")
_HEAD_SHA = r"[0-9a-f]{40}"
LEGACY_REFUSAL = "Autopilot refused to run the "
LEGACY_FAILURE = "Autopilot failed in the "
_MARKER = re.compile(
    r"<!-- orch:(?P<kind>%s) (?P<arg>[^ ]+)(?: (?P<cause>%s))?(?: (?P<head>%s))?"
    r"(?P<retired> retired)? -->"
    % ("|".join(MARKED_COMMENT_KINDS), "|".join(MARKED_COMMENT_CAUSES), _HEAD_SHA))
_LEGACY = re.compile(r"(?P<p>[^ ]+) phase")
# What bash's [[:space:]] matches.
_WHITESPACE = re.compile(SPACE_CLASS)


class MarkedInfo(NamedTuple):
    """A comment's kind and argument (None for an unmarked comment, or a
    kind that takes none), whether it is tagged retired, its cause, and the
    head SHA a `ci` failure names."""

    kind: Optional[str]
    arg: Optional[str]
    retired: bool
    cause: str
    head: str = ""


def marked_comment_write(kind: str, arg: Optional[str] = None, tag: str = "") -> str:
    """The first line a marked comment of <kind> opens with, newline
    included, as the bash writer printed it: the spec-review and
    spec-ruling kinds' openings, which take no <arg>, and every other
    registered kind's hidden marker, naming <arg> - which must hold no
    whitespace - and <tag>: `retired` on a handoff, a cause on the caused
    kind, or a PR's head SHA on a `ci` failure. Dies, as the bash writer did, on
    an unknown kind or tag and on an argument or tag the kind does not take."""
    if kind in ("spec-review", "spec-ruling"):
        if arg is not None:
            die("marked comment: %s takes no argument" % kind)
        return (SPEC_REVIEW_OPENING if kind == "spec-review" else SPEC_RULING_OPENING) + "\n"
    if kind not in MARKED_COMMENT_KINDS:
        die("marked comment: unknown kind: %s" % kind)
    if not arg or _WHITESPACE.search(arg):
        die("marked comment: %s needs an argument without whitespace" % kind)
    if tag == "retired" and kind != MARKED_COMMENT_RETIRABLE:
        die("marked comment: only a handoff can be retired")
    if tag in MARKED_COMMENT_CAUSES and kind != MARKED_COMMENT_CAUSED:
        die("marked comment: only a %s comment takes a cause" % MARKED_COMMENT_CAUSED)
    headed = re.fullmatch(_HEAD_SHA, tag) is not None
    if headed and (kind, arg) != MARKED_COMMENT_HEADED:
        die("marked comment: only a ci failure takes a head SHA")
    if tag and not headed and tag != "retired" and tag not in MARKED_COMMENT_CAUSES:
        die("marked comment: unknown tag: %s" % tag)
    return "<!-- orch:%s %s%s -->\n" % (kind, arg, " " + tag if tag else "")


def is_spec_review(comment: dict) -> bool:
    """Whether the comment's first line, less a trailing CR, is the spec
    review's heading, trailing blanks allowed. The body is text, as the
    comments read gives it; nothing is raised."""
    return _SPEC_REVIEW_LINE.fullmatch(first_line(comment["body"])) is not None


def drop_spec_reviews(comments: List[dict]) -> List[dict]:
    """<comments> without the spec review's changelogs, the rest
    unchanged."""
    return [c for c in comments if not is_spec_review(c)]


def marked_comment_texts(comments: List[dict]) -> List[str]:
    """For every spec ruling among <comments>, in order, its body with the
    `Spec ruling:` prefix alone removed and every CR removed - bash's
    `marked_comment_texts spec-ruling`, the one kind read so far. Each body
    is text, as the comments read gives it; nothing is raised."""
    texts = []
    for comment in comments:
        body = comment["body"]
        if body.split("\n", 1)[0].startswith(SPEC_RULING_OPENING):
            texts.append(body[len(SPEC_RULING_OPENING):].replace("\r", ""))
    return texts


def marked_comment_info(comment: dict) -> MarkedInfo:
    """The comment's MarkedInfo, read from its first line less a trailing
    CR: a hidden marker of a registered kind, retired only on a handoff, with a
    cause only on a limited comment and with a head SHA only on a `ci` failure,
    else the spec review's heading,
    else a spec ruling's opening, else a legacy stop's opening. The body is
    text, as the comments read gives it; nothing is raised."""
    line = first_line(comment["body"])
    marker = _MARKER.fullmatch(line)
    if marker is not None:
        kind, arg = marker.group("kind", "arg")
        cause, head = marker.group("cause") or "", marker.group("head") or ""
        retired = marker.group("retired") is not None
        if (not retired or kind == MARKED_COMMENT_RETIRABLE) and \
                (not cause or kind == MARKED_COMMENT_CAUSED) and \
                (not head or (kind, arg) == MARKED_COMMENT_HEADED):
            return MarkedInfo(kind, arg, retired, cause, head)
    if _SPEC_REVIEW_LINE.fullmatch(line) is not None:
        return MarkedInfo("spec-review", None, False, "")
    if line.startswith(SPEC_RULING_OPENING):
        return MarkedInfo("spec-ruling", None, False, "")
    for kind, opening in (("refusal", LEGACY_REFUSAL), ("failure", LEGACY_FAILURE)):
        if line.startswith(opening):
            legacy = _LEGACY.match(line, len(opening))
            if legacy is not None:
                return MarkedInfo(kind, legacy.group("p"), False, "")
    return MarkedInfo(None, None, False, "")
