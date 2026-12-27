"""The Filed finding module: an issue a review loop filed carries a
review:<severity> label until finding triage gives it one of its own labels
(ADR-0031). The issue and finding-triage nouns read it - issue triage and
finding triage: its filed severities and their label test, its categories with
each one's label, and its issue body parsed back into its fields. It holds
FilingLabel, the type a filing's label travels as, and a filing's labels made
ready from one read of the repo's labels - the severity's label upserted only
when missing or drifted, each create-only label created only when missing -
for review file, audit file, finding triage's apply and bundle, and the issue
the watcher files for a base breakage. The triage-role labels all of them
create where a repo lacks them are here too: one table of each role's colour
and description, and the one function that reads it. It also
holds the filing helpers audit file takes from it: the category names, the
location test and the category label. Review file uses only the location test,
through the dying location check, and the category label; the category names
are audit file's alone. What
review file alone needs is here as well: the flag parse, the finding-file
input check, the dying location check, each severity's label, the category a
review axis starts in, and the body rendered from its parts. Last, the
untriaged finding check autopilot's candidates verdict and issue triage make.
It is the one copy: the bash filed-finding.sh went with the bash autopilot noun.
"""
from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Sequence, Tuple

from orch.common import SPACE, die, file_or_die, trim
from orch.gh import LABEL_READ_LIMIT, GhFailed, gh_or_die, label_drifted, label_listed
from orch.markdown import fence_closed
from orch.space_class import SPACE_CLASS
from orch.triage_labels import TriageLabels

# A review label: review: in any A-Z casing, followed by at least one character.
REVIEW_LABEL = re.compile(r"^review:.", re.IGNORECASE | re.ASCII)

# The roles finding triage itself applies, so their labels show it ran.
FINDING_TRIAGE_ROLES = ("ready-for-agent", "ready-for-human", "wontfix")

# The severity table: each severity a filed finding carries as
# review:<severity> - the ones `review file` files - with its label's colour,
# in order. Blocking is always fixed in the loop, never filed.
FILED_SEVERITY_TABLE = (("major", "d93f0b"), ("nit", "c5def5"))

# The filed severities alone, in the table's order.
FILED_SEVERITIES = tuple(severity for severity, _ in FILED_SEVERITY_TABLE)

# The axis table: each review axis a finding is filed on, with the category a
# finding filed on it starts in, in order. A Spec
# finding misses what was asked for, so it is a bug; a Standards finding
# improves how it was built.
FILED_AXIS_TABLE = (("spec", "bug"), ("standards", "enhancement"))

# The review axes alone, in the table's order.
FILED_AXES = tuple(axis for axis, _ in FILED_AXIS_TABLE)


class FilingLabel(NamedTuple):
    """A label a filing makes ready: its name, colour and description, in
    the order gh's label writes take them."""

    name: str
    colour: str
    description: str


# The category table: each category a finding is filed under, with its
# label's colour and description - GitHub's own defaults - in order.
FILED_CATEGORIES = (
    FilingLabel("bug", "d73a4a", "Something isn't working"),
    FilingLabel("enhancement", "a2eeef", "New feature or request"),
    FilingLabel("documentation", "0075ca", "Improvements or additions to documentation"),
)

# The category table's names alone, in its order.
FILED_CATEGORY_NAMES = tuple(label.name for label in FILED_CATEGORIES)

# The triage-role table: each triage role whose label the plugin creates where
# a repo lacks it, when it files an issue or triages a finding, with that
# label's colour and description. No needs-info: neither applies it.
TRIAGE_ROLE_TABLE = {
    "needs-triage": ("e4e669", "Not yet triaged"),
    "ready-for-agent": ("0e8a16", "Fully specified, ready for an agent"),
    "ready-for-human": ("1d76db", "Requires human implementation"),
    "wontfix": ("ffffff", "This will not be worked on"),
}

# The opposite category, the one a finding loses when triage settles on the
# other: bug and enhancement alone have one.
CATEGORY_OTHER = {"bug": "enhancement", "enhancement": "bug"}

LOCATION = re.compile(r"`([^`:]+):([0-9]+(-[0-9]+)?)`")
AT_SHA = re.compile(r" at ([0-9a-fA-F]+)")
PR_URL = re.compile(r"/pull/([0-9]+)/*" + SPACE_CLASS + r"*$")


class FindingBody(NamedTuple):
    """Every labelled field of a filed finding's body, each "" where its
    line is missing or does not parse: the axis lowercased, the severity and
    its reason, the Location's file, line (N or N-M) and SHA, the PR's URL
    and number, why it was not fixed in the loop, and the spec question."""

    axis: str
    severity: str
    reason: str
    file: str
    line: str
    sha: str
    pr: str
    pr_number: str
    why: str
    question: str


def review_labels(labels: Sequence[str]) -> List[str]:
    """Each of <labels> that marks a review finding, at any severity, in
    order."""
    return [label for label in labels if REVIEW_LABEL.match(label)]


def finding_untriaged(labels: Sequence[str], triage: TriageLabels) -> bool:
    """Whether the issue is a filed finding finding triage has not yet
    triaged: it carries a review label and none of the repo's labels for
    ready-for-agent, ready-for-human or wontfix."""
    if not review_labels(labels):
        return False
    return not any(label_listed(labels, triage.label(role)) for role in FINDING_TRIAGE_ROLES)


def has_filed_severity_label(labels: Sequence[str]) -> bool:
    """Whether some filed severity's review label is among <labels>, in any
    A-Z casing."""
    return any(label_listed(labels, "review:" + severity) for severity in FILED_SEVERITIES)


def filed_severity_label_or_die(n: str, labels: Sequence[str]) -> None:
    """Dies, naming issue #<n>, unless its <labels> carry a filed
    severity's review label: the check finding triage's scan, apply and
    bundle make of an issue they take as a filed finding."""
    if not has_filed_severity_label(labels):
        die("issue #%s is not a filed finding - it carries no review:<severity> label"
            " for a filed severity (%s)"
            % (n, " or ".join("review:" + sev for sev in FILED_SEVERITIES)))


def filed_severity_label(severity: str) -> Optional[Tuple[str, str]]:
    """The review:<severity> label's colour, from the severity table, and
    its description; None for a severity with no entry."""
    for name, colour in FILED_SEVERITY_TABLE:
        if name == severity:
            return colour, "Review finding filed at %s severity" % severity
    return None


def category_for_axis(axis: str) -> Optional[str]:
    """The category a finding filed on review axis <axis> starts in, from
    the axis table, whatever the axis's case; None for any other axis."""
    for name, category in FILED_AXIS_TABLE:
        if axis.lower() == name:
            return category
    return None


def category_other(category: str) -> Optional[str]:
    """The category a finding loses when triage settles on <category>; None
    for anything but bug or enhancement."""
    return CATEGORY_OTHER.get(category)


def category_label(category: str) -> FilingLabel:
    """The table category <category>'s label."""
    return next(label for label in FILED_CATEGORIES if label.name == category)


def triage_role_label(role: str, label: str) -> FilingLabel:
    """The repo's label <label> for triage role <role>, as the triage-label
    mapping names it, with the triage-role table's colour and description."""
    colour, description = TRIAGE_ROLE_TABLE[role]
    return FilingLabel(label, colour, description)


def filing_labels_ready(gh, create_only: Sequence[FilingLabel], severity: str = "",
                        hint: str = "") -> None:
    """Makes a filing's labels ready, writing only what one read of the
    repo's labels, at most LABEL_READ_LIMIT of them, shows is needed. First
    the filed severity <severity>'s review:<severity> label, the plugin's
    own: upserted when none of its name is listed, or the listed one's
    colour or description has drifted - name and colour compared in any
    A-Z casing, the description exactly; none for no severity. Then each label
    of <create_only>, whoever's it is: created only when no label of its
    name in any A-Z casing is listed, never rewritten, a failed create - most
    often a label another filing just made - forgiven; a label truly missing
    then fails the write that applies it. A failed read dies, with <hint>,
    before any label write; a failed upsert dies, leaving every label of
    <create_only> as it was."""
    have = gh_or_die("read the repo's labels", gh.labels_detail, LABEL_READ_LIMIT, hint=hint)
    if severity:
        colour, description = filed_severity_label(severity) or ("", "")
        name = "review:" + severity
        if label_drifted(have, name, colour, description):
            gh_or_die("create label " + name, gh.label_upsert, name, colour, description)
    names = [got for got, _, _ in have]
    for label in create_only:
        if not label_listed(names, label.name):
            try:
                gh.label_create(*label)
            except GhFailed:
                pass


# --- the filing checks ------------------------------------------------------

# A location's line part: <line> or <start>-<end>.
LOCATION_LINES = re.compile(r"[0-9]+(-[0-9]+)?")


def finding_flags_parse(usage: str, allowed: Sequence[str],
                        args: Sequence[str]) -> List[Tuple[str, str]]:
    """A finding filer's flag/value pairs, in the order given, each value
    trimmed. Dies with <usage> on a flag not in <allowed>, a flag with no
    value, or an empty value."""
    pairs = []
    for i in range(0, len(args), 2):
        if args[i] not in allowed or i + 1 >= len(args):
            die(usage)
        value = trim(args[i + 1])
        if not value:
            die(usage)
        pairs.append((args[i], value))
    return pairs


def finding_input_read(title: str, finding_file: str) -> str:
    """Reads the finding file: its whole text (read_raw), which the filer
    renders from rather than reading the file again. Dies unless the title
    is not empty and the finding file exists and holds more than whitespace
    - the checks a finding's filer makes before it renders anything. A finding file that
    exists but cannot be read, or is gone after its existence check, dies
    `could not read <file>`, never read as empty; a NUL is dropped from the
    emptiness check, as bash's $(...) drops one."""
    if not title:
        die("the title is empty")
    text = file_or_die("finding", finding_file)
    if not text.strip(SPACE + "\0"):
        die("finding file is empty: " + finding_file)
    return text


def finding_location_ok(location: str) -> bool:
    """Whether <location> is <file>:<line> or <file>:<start>-<end>, split at
    its last colon, the file part not empty."""
    file, colon, lines = location.rpartition(":")
    return bool(colon and file) and LOCATION_LINES.fullmatch(lines) is not None


def finding_location_check(location: str) -> None:
    """Dies unless <location> is <file>:<line> or <file>:<start>-<end>,
    naming both shapes in the refusal."""
    if not finding_location_ok(location):
        die("not a location: %s (want <file>:<line> or <file>:<start>-<end>)" % location)


def finding_body_render(finding: str, fields: FindingBody) -> str:
    """A filed finding's issue body: the finding text <finding>, its NULs
    and trailing newlines dropped as bash's $(cat) drops them, a line closing
    a code fence it leaves open (fence_closed's, ending in LF), a blank line,
    then each labelled line of <fields> followed by a blank line, so GitHub
    shows each as its own paragraph - the spec question's only when there is
    one. Its pr_number goes unused: the PR line carries the URL alone. The
    labelled lines are the closer's, byte for byte, so a body filed before
    rendering existed parses as one rendered now does."""
    text = finding.replace("\0", "").rstrip("\n")
    axis = fields.axis.lower()
    parts = [fence_closed(text),
             "**Axis:** " + axis[:1].upper() + axis[1:],
             "**Severity:** %s - %s" % (fields.severity, fields.reason),
             "**Location:** `%s:%s` at %s" % (fields.file, fields.line, fields.sha),
             "**PR:** " + fields.pr,
             "**Why not fixed in the loop:** " + fields.why]
    if fields.question:
        parts.append("**Spec question:** " + fields.question)
    return "".join(part + "\n\n" for part in parts)


def _labelled(line: str, label: str) -> Optional[str]:
    """The rest of <line>, trimmed, when it starts with <label>; else None."""
    return trim(line[len(label):]) if line.startswith(label) else None


def finding_body_parse(body: str) -> FindingBody:
    """Every labelled line of a filed finding's body, each field from the
    first line that carries it: Location from the first line starting with
    its label, with no fallback when that one does not parse - its first
    backticked <file>:<line>, the file free of backticks and colons, and the
    hex run of the line's last " at <hex>"; PR from the first **PR:** line
    ending in a URL whose last segment after /pull/ is a number; the rest from
    the first line starting with their label, as the rest of it, trimmed.
    Severity splits at its first " - ". Never fails on a body."""
    found = dict.fromkeys(FindingBody._fields, "")
    seen = set()
    for line in body.split("\n"):
        for label, field in (("**Axis:**", "axis"), ("**Severity:**", "severity"),
                             ("**Location:**", "location"),
                             ("**Why not fixed in the loop:**", "why"),
                             ("**Spec question:**", "question")):
            value = _labelled(line, label)
            if value is None or field in seen:
                continue
            seen.add(field)
            if field == "axis":
                found["axis"] = value.lower()
            elif field == "severity":
                severity, dash, reason = value.partition(" - ")
                found["severity"] = trim(severity) if dash else value
                found["reason"] = trim(reason)
            elif field == "location":
                location = LOCATION.search(line)
                shas = AT_SHA.findall(line)
                if location and shas:
                    found["file"], found["line"], found["sha"] = (
                        location.group(1), location.group(2), shas[-1])
            else:
                found[field] = value
        pr = _labelled(line, "**PR:**")
        if "pr" not in seen and pr is not None:
            number = PR_URL.search(line)
            if number:
                seen.add("pr")
                found["pr"], found["pr_number"] = pr, number.group(1)
    return FindingBody(**found)
