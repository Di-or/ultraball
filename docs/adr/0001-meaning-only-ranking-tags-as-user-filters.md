---
status: accepted
---

# Concept search ranks by meaning alone; functional tags are filters only the user ticks

Concept search used to merge two rankings with RRF: query-tag overlap (the Tag-match path) and
vector distance. Rank-only fusion threw away how close a match was, and partial tag matches mixed
in with full ones (see `docs/proposals/tag-filters-and-confidence-tiers.md`). We now rank the
gated pool by cosine distance only and show confidence tiers. Functional tags are hard-gate
filters ("Advanced filters") that **only the user ticks**. A typed query never sets them, and the
parse's `tags` output only suggests chips. We chose this over letting the parse tick tags. With
tags as hard filters, one tagging miss or one noisy parsed tag would silently hide cards or empty
the results, and tag quality isn't good enough yet. The cost is that typed search loses the tags'
precision and relies on meaning distance alone.

## Consequences

- The parse still emits `tags` even though no ranking uses them. This is deliberate: they feed
  the suggestion chips, and they keep the old path cheap to bring back.
- The Tag-match path and the RRF merge are deleted, not flagged off. The last commit that still
  has them is tagged `pre-tag-filters`. If meaning-only ranking fails in calibration or in use,
  restore from that tag (or switch to letting the parse tick tags) rather than rebuilding.
