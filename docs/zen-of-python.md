# The Zen of Python

PEP 20 as code heuristics, in the smell baseline's shape: each entry reads
*what it flags* -> *how to fix*. This doc is the one copy of the entries. The
Standards reviewer checks every hunk against them, the implementer and the
fixer read them before writing code, and the code auditor hunts with them;
each names this doc and none restates it. Paired aphorisms are merged into one
entry, and the "unless you're Dutch" line is dropped.

## Weight and scope

- **Heuristics, like the smell baseline.** Each entry is a labelled judgement
  call ("possible Flat is better than nested"), never a hard violation. A
  Standards reviewer's Zen finding carries the Source
  `zen of python | possible <entry> (judgement call)`, with `<entry>` the
  entry's bold name.
- **The repo overrides.** A documented repo standard always overrides an
  entry.
- **Counted as smells.** A Zen finding counts as a smell wherever the plugin
  ranks, shows or hides smells: the Severity rubric's "a smell with teeth",
  `--no-smells` and the `## Smells` line. "Baseline smell" and
  "smell-baseline finding" still mean only the twelve.
- **Overlap is reported once.** Where an entry and a baseline smell flag the
  same thing, the reviewer reports it once, as the baseline smell.
- **Code only.** Source and tests, in any language. Never prose (docs, skill
  and agent instructions): the doc-agreement check and the writing-for-agents
  guidance own prose.

These rules hold on every repo the plugin runs on, not only this one. PEP 8 is
not included.

## The entries

1. **Beautiful is better than ugly**: alike work done in unlike shapes, or
   code laid out against the order it runs. -> give alike things one shape;
   order code as it executes.
2. **Explicit is better than implicit**: behaviour hidden in a default, a
   global, a side effect, or a convention the call site can't see. -> pass
   it, name it, or return it where it's used.
3. **Simple is better than complex**: machinery (a class, a layer, a config
   key) where a function or a value would do. -> use the simplest construct
   that meets the spec.
4. **Complex is better than complicated**: an inherently complex problem
   solved with tangled, interdependent parts. -> split into parts with one job
   each and narrow interfaces between them.
5. **Flat is better than nested**: conditionals or loops nested three or more
   deep, or nested data where a flat record would do. -> return early, extract
   the inner block, flatten the structure.
6. **Sparse is better than dense**: one line doing several things - chained
   comprehensions, nested ternaries, compound pipelines. -> break it into
   named steps.
7. **Readability counts**: code the reader must simulate to understand -
   clever tricks, unexplained constants. -> write it the plain way; name the
   constant. (Names alone: see Mysterious Name.)
8. **Special cases aren't special enough to break the rules, although
   practicality beats purity**: an unexplained exception to a rule the code
   otherwise follows - or contortion to keep a rule where a plain exception is
   clearer. -> fold the special case into the general path; where the
   exception is right, say why at the site.
9. **Errors should never pass silently, unless explicitly silenced**: a broad
   `except`, an ignored exit status, `|| true`, a fallback that hides a
   failure. -> raise or report it; where silencing is right, catch the
   narrowest error and say why at the site.
10. **In the face of ambiguity, refuse the temptation to guess**: code that
    guesses at ambiguous or malformed input - takes the first of several
    matches, coerces a type, assumes a default. -> refuse with a clear error.
11. **There should be one obvious way to do it**: two mechanisms in the change
    for the same job. -> keep one; move the other's callers onto it.
    (Duplicated logic: see Duplicated Code.)
12. **Now is better than never, although never is often better than *right*
    now**: a TODO deferring work the spec needs, or a rushed addition it
    didn't ask for. -> do what the spec needs now; leave out what it doesn't.
    (Unused hooks: see Speculative Generality.)
13. **If the implementation is hard to explain, it's a bad idea; if it's easy
    to explain, it may be a good idea**: a mechanism whose working can't be
    said in a sentence or two, or a docstring that needs a paragraph of
    caveats. -> redesign until it can.
14. **Namespaces are one honking great idea**: unrelated names crowded into
    one module or scope, name prefixes doing a module's job, or wildcard
    imports. -> give related names their own module; import by name.
