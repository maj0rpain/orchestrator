"""The Base notice module, a concept module with no noun: the marked comment
on the failing PR of a flow at orch:done saying that its base branch's CI is
failing too - its text (base_notice_text), and whether a PR has one for a head
commit (base_notice_posted). Sync detection, in the autopilot noun's `tick`,
posts it. It @mentions nobody, so what others chose, the checks' names, stands
in a code block.
"""
from __future__ import annotations

from orch import comments
from orch.marked_comment import marked_comment_info, marked_comment_write
from orch.merge_queue import BaseCi

BASE_NOTICE_KIND = "base-notice"


def base_notice_text(head: str, base: str, ci: BaseCi) -> str:
    """The text of the base notice on a PR at the head SHA <head>, its marker
    line first: <ci> is the failing CI of its base branch <base>."""
    failed = "".join("- %s\n" % " ".join(name.split()) for name in ci.failed)
    return ("%sThe CI of this PR's base branch, `%s`, is failing too, so this PR's failure may"
            " come from there.\n\nThe checks that failed at the base commit %s:\n\n"
            "```text\n%s```\n\nOnce the base branch is no longer failing, the watcher follows up:"
            " it syncs this PR with its base, or stops for the human when the failure turns out"
            " to be the PR's own.\n"
            % (marked_comment_write(BASE_NOTICE_KIND, head), base, ci.judged, failed))


def base_notice_posted(gh, pr: int, head: str) -> bool:
    """Whether PR #<pr> has a base notice for its head SHA <head>, a trusted
    comment. Raises GhFailed on a failed read."""
    infos = map(marked_comment_info, comments.trusted_or_raise(gh, str(pr), "pr"))
    return any((info.kind, info.arg) == (BASE_NOTICE_KIND, head) for info in infos)
