# A table or per-kind object for a spec-review item's recommendation

This project keeps the switch on a batch item's recommendation - `apply`,
`decline`, `decision` or `resolved` - at each site of the spec-review noun
that needs it (`scripts/orch_py/orch/spec_review.py` and
`scripts/orch_py/orch/spec_review_batch.py`), rather than moving it into a
lookup table or one object per recommendation kind.

## Why this is out of scope

The four recommendation kinds are fixed by the batch grammar. Each site that
switches on them does something different with the kind: one renders an
item's view, one reports a grammar violation, one maps an answer to a
disposition, one visits an anchor. A table or a per-kind object would pull
each site's logic away from the context it serves and add a layer of
indirection, without removing real duplication: what repeats is the four
names, not what is done with them.

Reconsider if a fifth recommendation kind is added.

## Prior requests

- #4021: "The same cascade on an item's recommendation (`apply` /
  `decline` / `decision` / `resolved`) recurs in the views, the checks, the
  dispositions and the anchor visit" - declined in #4457's planning
  interview.
