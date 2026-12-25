"""The Filed finding module's additions for finding triage: the filed
severities and their label test, a filing's labels made ready from one read of
the repo's labels, and the body parse of a filed finding's issue body, rendered
or written by hand in the closer's format."""
from __future__ import annotations

import pytest

from orch import filed_finding
from orch.filed_finding import FilingLabel, FindingBody, finding_body_parse
from orch.gh import label_drifted
from orch.triage_labels import TriageLabels
from conftest import fake, lines, seed_full_label_page, writes_gh

SHA = "0123456789abcdef0123456789abcdef01234567"
URL = "https://github.com/acme/widgets/pull/42"
EMPTY = FindingBody("", "", "", "", "", "", "", "", "", "")

# The closer's format before rendering, written by hand: no trailing blank
# line, a PR URL with a trailing slash and spaces.
LEGACY = lines(
    "## Finding", "", "> The reviewer said this.", "", "**Axis:** Standards", "",
    "**Severity:** nit - a reason.", "", "**Location:** `src/app.sh:3` at " + SHA, "",
    "**PR:** " + URL + "/  ", "", "**Why not fixed in the loop:** found in the final iteration.",
)


def without(body, label):
    return "".join(line for line in body.splitlines(True) if not line.startswith(label))


# --- a filing's labels made ready ---------------------------------------------

MAJOR = ("review:major", "d93f0b", "Review finding filed at major severity")
TRIAGE = FilingLabel("needs-triage", "e4e669", "Not yet triaged")
BUG = FilingLabel("bug", "d73a4a", "Something isn't working")


def test_a_repo_with_every_label_present_and_right_gets_no_label_write(seed):
    for label in (BUG, MAJOR, TRIAGE):
        seed.label(*label)
    gh = writes_gh(seed)

    filed_finding.filing_labels_ready(gh, [TRIAGE, BUG], "major")
    assert gh.writes == []


def test_a_repo_with_none_of_the_labels_gets_each_severity_first(seed):
    filed_finding.filing_labels_ready(fake(seed), [TRIAGE, BUG], "major")
    assert seed.repo_labels() == [MAJOR, TRIAGE, BUG]


def test_a_drifted_severity_label_is_rewritten_and_the_repo_s_own_left_as_it_is(seed):
    seed.label("review:major", "d93f0b", "An older description")
    seed.label("bug", "123456", "The repo's own bug")
    gh = writes_gh(seed)

    filed_finding.filing_labels_ready(gh, [BUG], "major")
    assert gh.writes == [("upsert", "review:major")]
    assert seed.repo_labels() == [("bug", "123456", "The repo's own bug"), MAJOR]


def test_labels_listed_in_another_casing_read_as_present(seed):
    seed.label("Review:Major", "D93F0B", MAJOR[2])
    seed.label("Needs-Triage", "000000", "Mine")
    gh = writes_gh(seed)

    filed_finding.filing_labels_ready(gh, [TRIAGE], "major")
    assert gh.writes == []


def test_a_severity_label_whose_description_differs_in_casing_is_rewritten(seed):
    seed.label("review:major", "d93f0b", MAJOR[2].lower())

    filed_finding.filing_labels_ready(fake(seed), [], "major")
    assert seed.repo_labels() == [MAJOR]


def test_labels_past_the_read_s_page_read_as_missing_and_get_today_s_write(seed):
    seed_full_label_page(seed)
    for label in (MAJOR, TRIAGE):
        seed.label(*label)
    gh = writes_gh(seed)

    filed_finding.filing_labels_ready(gh, [TRIAGE], "major")
    assert gh.writes == [("upsert", "review:major"), ("create", "needs-triage")]


def test_no_severity_makes_the_repo_s_own_labels_alone(seed):
    filed_finding.filing_labels_ready(fake(seed), [BUG])
    assert seed.repo_labels() == [BUG]


def test_a_failed_label_read_dies_before_any_label_write(seed, capsys):
    seed.fail("adapter_labels_detail", "HTTP 502: Bad Gateway")
    gh = writes_gh(seed)

    with pytest.raises(SystemExit) as died:
        filed_finding.filing_labels_ready(gh, [TRIAGE], "major")
    assert died.value.code == 1
    assert capsys.readouterr().err == (
        "orch: gh could not read the repo's labels: HTTP 502: Bad Gateway\n")
    assert gh.writes == []


def test_a_failed_create_of_the_repo_s_own_label_is_forgiven(seed):
    seed.fail("adapter_label_create", "HTTP 502: Bad Gateway")

    filed_finding.filing_labels_ready(fake(seed), [TRIAGE, BUG], "major")
    assert seed.repo_labels() == [MAJOR]


def test_a_failed_severity_upsert_dies_leaving_the_repo_s_labels_as_they_were(seed, capsys):
    seed.fail("adapter_label_upsert", "HTTP 502: Bad Gateway")

    with pytest.raises(SystemExit):
        filed_finding.filing_labels_ready(fake(seed), [TRIAGE, BUG], "major")
    assert capsys.readouterr().err == (
        "orch: gh could not create label review:major: HTTP 502: Bad Gateway\n")
    assert seed.repo_labels() == []


# --- a label drifted from the wanted one --------------------------------------

BUG_LISTED = [BUG]


@pytest.mark.parametrize("have,wanted,drifted", [
    pytest.param([], BUG, True, id="missing"),
    pytest.param(BUG_LISTED, BUG._replace(name="BUG", colour="D73A4A"), False,
                 id="name-and-colour-in-another-casing"),
    pytest.param(BUG_LISTED, BUG._replace(colour="000000"), True, id="colour-changed"),
    pytest.param(BUG_LISTED, BUG._replace(description="Something is not working"), True,
                 id="description-changed"),
    pytest.param(BUG_LISTED, BUG, False, id="all-right"),
    pytest.param([FilingLabel("Ärger", "d73a4a", "")], FilingLabel("ärger", "d73a4a", ""), True,
                 id="non-ascii-casing"),
])
def test_a_label_is_drifted_unless_one_listed_matches_in_ascii_casing_and_exact_words(
        have, wanted, drifted):
    assert label_drifted(have, *wanted) is drifted


# --- severities -----------------------------------------------------------


@pytest.mark.parametrize("labels, filed, review, untriaged", [
    (["bug", "Review:Nit"], True, True, True),
    (["Review:MAJOR"], True, True, True),
    (["review:blocking"], False, True, True),
    (["review:"], False, False, False),
    (["nit"], False, False, False),
    (["review:major", "Ready-For-Human"], True, True, False),
    (["review:major", "wontfix"], True, True, False),
    (["REVİEW:major"], False, False, False),
    (["revıew:major"], False, False, False),
])
def test_review_labels_and_untriaged_status_match_in_any_a_to_z_casing(labels, filed, review, untriaged):
    assert (filed_finding.has_filed_severity_label(labels),
            bool(filed_finding.review_labels(labels)),
            filed_finding.finding_untriaged(labels, TriageLabels(lambda: None))) == (
        filed, review, untriaged)


# --- the body render and parse ---------------------------------------------


def test_a_rendered_body_with_every_part_parses_back_to_them():
    body = filed_finding.finding_body_render("Text.", FindingBody(
        "standards", "nit", "a reason.", "src/app.sh", "7", SHA, URL, "",
        "found in the final iteration.", ""))

    assert finding_body_parse(body) == FindingBody(
        "standards", "nit", "a reason.", "src/app.sh", "7", SHA, URL, "42",
        "found in the final iteration.", "")


# Each finding text and the body's text before its labelled lines.
@pytest.mark.parametrize("finding, before_labels", [
    pytest.param("Text.\n\n```sh\ncode\n", "Text.\n\n```sh\ncode\n```\n\n", id="backticks"),
    pytest.param("Text.\n\n~~~~~ md\ncode\n~~~\n", "Text.\n\n~~~~~ md\ncode\n~~~\n~~~~~\n\n",
                 id="long-tilde-run"),
    pytest.param("- item\n\n  ```sh\n  code\n", "- item\n\n  ```sh\n  code\n  ```\n\n",
                 id="indented-in-a-list-item"),
    pytest.param("Text.\n\n```\n", "Text.\n\n```\n```\n\n", id="opener-is-the-last-line"),
    pytest.param("Text.\r\n\r\n```\r\ncode\r\n", "Text.\r\n\r\n```\r\ncode\r\n```\n\n",
                 id="crlf"),
    pytest.param("Text.\n\n```sh\ncode\n```\n", "Text.\n\n```sh\ncode\n```\n\n", id="closed"),
])
def test_a_rendered_body_closes_a_fence_left_open_before_its_labelled_lines(
        finding, before_labels):
    fields = FindingBody("standards", "nit", "a reason.", "src/app.sh", "7", SHA, URL, "42",
                         "found in the final iteration.", "")

    body = filed_finding.finding_body_render(finding, fields)

    assert body == before_labels + lines(
        "**Axis:** Standards", "", "**Severity:** nit - a reason.", "",
        "**Location:** `src/app.sh:7` at " + SHA, "", "**PR:** " + URL, "",
        "**Why not fixed in the loop:** found in the final iteration.", "")
    assert finding_body_parse(body) == fields


def test_a_range_and_a_spec_question_parse_back():
    body = lines("Spans lines.", "", "**Axis:** Spec", "", "**Severity:** major - misses the spec",
                 "", "**Location:** `lib/x.sh:10-20` at " + SHA, "", "**PR:** " + URL, "",
                 "**Why not fixed in the loop:** it is a spec question", "",
                 "**Spec question:** Should it?")

    assert finding_body_parse(body) == FindingBody(
        "spec", "major", "misses the spec", "lib/x.sh", "10-20", SHA, URL, "42",
        "it is a spec question", "Should it?")


def test_a_severity_reason_holding_a_dash_splits_at_the_first_one():
    parsed = finding_body_parse("**Severity:**  nit - cheap - but noisy - fix \n")

    assert (parsed.severity, parsed.reason) == ("nit", "cheap - but noisy - fix")


def test_a_severity_with_no_reason_is_the_whole_value():
    assert finding_body_parse("**Severity:** major\r\n")[1:3] == ("major", "")


def test_a_legacy_body_parses_to_the_same_fields():
    assert finding_body_parse(LEGACY) == FindingBody(
        "standards", "nit", "a reason.", "src/app.sh", "3", SHA, URL + "/", "42",
        "found in the final iteration.", "")


def test_a_missing_field_is_left_empty_and_the_rest_filled():
    no_loc = finding_body_parse(without(LEGACY, "**Location:**"))
    no_pr = finding_body_parse(without(LEGACY, "**PR:**"))
    no_axis_why = finding_body_parse(without(without(LEGACY, "**Axis:**"), "**Why not"))

    assert (no_loc.file, no_loc.line, no_loc.sha, no_loc.pr_number) == ("", "", "", "42")
    assert (no_pr.pr, no_pr.pr_number, no_pr.file) == ("", "", "src/app.sh")
    assert (no_axis_why.axis, no_axis_why.why, no_axis_why.severity) == ("", "", "nit")


def test_a_body_quoting_location_and_pr_lines_parses_from_the_first_of_each():
    quoting = lines("The reviewer quoted:", "**Location:** `old/file.sh:9` at abc123",
                    "**PR:** https://github.com/acme/widgets/pull/5", "") + LEGACY

    parsed = finding_body_parse(quoting)

    assert (parsed.file, parsed.line, parsed.sha, parsed.pr, parsed.pr_number) == (
        "old/file.sh", "9", "abc123", "https://github.com/acme/widgets/pull/5", "5")


@pytest.mark.parametrize("first", [
    "**Location:** somewhere", "**Location:** `suite` at " + SHA, "**Location:** `a.sh:2` nowhere",
], ids=["no-backticks", "no-line", "no-sha"])
def test_a_first_location_line_that_does_not_parse_leaves_location_empty(first):
    parsed = finding_body_parse(lines(first, "") + LEGACY)

    assert (parsed.file, parsed.line, parsed.sha) == ("", "", "")


def test_pr_comes_from_the_first_line_matching_the_whole_pr_rule():
    parsed = finding_body_parse(lines("**PR:** not a link", "") + LEGACY)

    assert (parsed.pr, parsed.pr_number) == (URL + "/", "42")


def test_the_sha_is_the_hex_run_of_the_line_s_last_at():
    parsed = finding_body_parse("**Location:** `a.sh:2` at deadbeef, rebased at %s\n" % SHA)

    assert (parsed.file, parsed.line, parsed.sha) == ("a.sh", "2", SHA)


def test_a_body_with_no_labelled_lines_leaves_every_field_empty():
    assert finding_body_parse("nothing labelled here") == EMPTY
    assert finding_body_parse("") == EMPTY
