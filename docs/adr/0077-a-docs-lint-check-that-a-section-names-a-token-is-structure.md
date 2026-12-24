# A docs-lint check that a section names a token is structure

Amends ADR-0027: its "names resolve" covers a check that a file, or one
section of it, names a token, and its "No test pins a phrase" rules out such
a check for any other string.

ADR-0027 let the docs linter check that names resolve and forbade it to pin
a phrase, without saying where one ends and the other begins. The linter
grew a rule that fails when a file or section never contains a given string,
and used it for strings of both kinds. A docs audit read the whole rule as a
phrase pin (#6300); the code read all of it as structure.

Decision: a check that a file or section names a **token** is a structural
rule. A token is a string whose spelling is fixed outside the sentence that
carries it, because something types it, matches it, parses it or looks it
up:

- an `orch.sh` command, as its noun and verb, or as its one word when it has
  no noun, or a flag of one, or a shell literal an agent types as given;
- a config key or a label;
- the path of a file in the repo;
- the name of a capability's row in `docs/host-capabilities.md`;
- a glossary term;
- a heading, a field label or a literal of a format the plugin defines: a
  line of a filed finding's body, a section of a PR comment, a Source
  prefix, an answer word.

A token is checked bare, with no article and no other prose word around it.
Any other string is a phrase, and no such check requires one. Words that say
what a section does - "markdown summary", "foreground batches" - are phrases,
and so is the name of something the plugin neither defines nor resolves, such
as "systemd". The three checks that required those are removed with this ADR;
the capability row and the fallback subsection two of them sat beside are
still checked.

A rule that needs more than a token checks structure another way: a required
heading, a table row, a copy that must match.

## Considered Options

- **Read "No test pins a phrase" literally and remove every such check.**
  Rejected: nothing would then fail when a site stops pointing at
  `docs/pr-writing.md` or `docs/turn-final-reply.md`, or stops naming the
  command it tells an agent to run. That is a broken route, the kind of
  break ADR-0027 kept the linter for.
- **Write the line down and keep every check.** Rejected: three of the
  strings fail on a rewording that breaks nothing, which is the cost
  ADR-0027 removed.
- **Replace the removed checks with required headings.** Rejected: the
  fallback's row and subsection are already checked, and a heading added
  only to be checked is structure for the linter's sake.

## Consequences

A token check still fails on a rename: renaming a command, a path or a
glossary term means changing the check with it, which is the point. A
sentence a model needs can still be reworded or dropped without a test
failing, as ADR-0027 accepted. The linter's rule is named for tokens,
`scan_names_token`, so its own vocabulary no longer says "phrase" for what
it checks.
