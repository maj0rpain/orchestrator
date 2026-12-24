# GitHub is faked at the adapter's domain operations, not at the gh binary

Amended by #663: an operation prints plain text, except `adapter_issue_json`,
whose JSON object is the shape `issue fetch --json` publishes.

Amended by ADR-0057: `adapter_issue_comments` and `adapter_pr_comments` also
return raw JSON, which the Trust module filters, so the plain-text rule has
those exceptions too.

Amended by #3075: `adapter_issue_json` answers the issue without its
comments, still as one JSON object, because `issue fetch --json` joins
that object with the comments; #663's reason, that its object is the
published shape, no longer holds. The object `issue fetch --json`
publishes is assembled above it, its comments coming from the one reader
of trusted comments; `adapter_issue_comments_json` is gone.

Amended by #4756: an operation answers typed Python records - a NamedTuple, or
a list of them - where its callers read fields, as the issue listings
(`IssueRow`, `StateRow`, `LabelledBody`, `SubIssue`) and the five PR listings
(`ListedPr`, `OpenPrBody`, `OpenPr`, `MergedPrHead`, `MergedPr`) do; plain text
stays for an operation whose caller reads it whole, and the raw JSON answers of
the #3075 and ADR-0057 amendments stand. Each listing's one parser sits beside
its `--jq` expression in the adapter, and the fake builds the records directly
from its store, emulating no jq encoding.

Amended by #6263: a `gh issue list` or `gh pr list` listing that answers
records is declared once, as a `Listing` under its record class: each column
named for the record's field, with its GitHub field, its `--jq` projection,
its check and any conversion. The listing's `--json` list, its `--jq`
expression and its parser are all derived from that declaration, which
replaces #4756's parser beside the `--jq` expression for these listings. The
GraphQL listings and the single-record reads keep a query or `--jq` and a
parser written by hand. The records #4756 names are examples, not a fixed set:
`CandidateRow` and `MergedPrCreated` are listing records under the same rule,
and so is any added later.

orch.sh and doctor.sh reach GitHub only through adapter operations named for
what their callers need; each owns gh's flags, `--jq` expressions, URL parsing
and exit-code quirks, and prints plain text. Behaviour tests replace those
operations in-process with a fake backed by a file store of issues, PRs, edges
and checks - it parses none of gh's flags, only each operation's own arguments.
Each real operation is pinned by a contract test against a fixture gh that
answers by exact argv, which also proves the gh guard pins the repo. Rejected: a
fake gh on PATH (`stub_gh`), which had to parse gh's flags and reproduce `--jq`
output shapes, and which a second in-process fake had to mirror by hand.
