# A helper for the "could not read GitHub" verdict

This project does not extract a helper for the reaction the side-checkout
sweep makes when a GitHub read fails: an unread verdict, `could not read
GitHub: <reason>`, returned to the caller. The bash side-checkout module
(`scripts/orch/side-checkout.sh`), which wrote it at three sites (two in
`finished_flow`, after `pr_state_draft_read` and `pr_refs_read`, one in
`side_checkout_finished`, after `adapter_prs_merged`), went with the noun's
conversion to Python. The reaction now lives in `orch/side_checkout.py` at
three sites: `finished_flow`'s one `except GhFailed`, around its one combined
read, `gh.pr_state_refs`, and `side_checkout_verdict`'s two arms, `except
Unparsed` and `except GhFailed`, both after `gh.prs_merged`. The `Unparsed`
arm's reason names the merged-PR listing it could not parse, where the
`GhFailed` arms pass gh's own reason.

## Why this is out of scope

The reaction is a `return`, and a helper cannot return for its caller. A
helper could only build the verdict, so each site would still need its own
`except` arm and `return`, and one inline line would become one call.
Coding-standards section 1 excludes exactly that: a helper that replaces one
line with one call a reader must look up to learn what the inline form already
shows.

The general form of this helper existed once, as `github_read`, and #1022
deleted it when the gh failure contract (`gh_reason`, `gh_die`, `gh_or_die`)
replaced it: a site that reacts to a failed read with a verdict, not a death,
calls `gh_reason` itself and keeps its reaction in place.

```python
# what each site carries today - the read, the verdict and the return together
try:
    listed = gh.prs_merged(branch, base)
except Unparsed:
    return Verdict(UNREAD, "could not read GitHub: "
                   + merged_prs_from_phrase(branch, base)), branch
except GhFailed as failed:
    return Verdict(UNREAD, "could not read GitHub: " + gh_reason(failed.stderr)), branch
```

Reconsider if the reaction grows beyond one line, for example into a remedy
hint every site shares.

## Prior requests

- #1041: "the reaction `verdict=\"could not read GitHub: …\"; return 2` is written out three times" - filed by the review loop as a Standards-axis major against the gh adapter PR #1038, and bundled into #1106.
- #1106: the gh failure contract bundle, which declined the helper and added this record.
