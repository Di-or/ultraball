# Proposal: Functional tags as filters, ranked by meaning, shown in confidence tiers

Status: **decided, Variant B** (grilled 2026-11-28; see [Decisions](#decisions) and
[ADR-0001](../adr/0001-meaning-only-ranking-tags-as-user-filters.md)). It came out of the 72-card
trial ([`research/trial-run.md`](../../research/trial-run.md)). The sections after Decisions are
the original draft, kept for the reasoning.

## Decisions

These answer the "Questions to pin down" at the end.

- **Typed search never ticks tags (Variant B, Q0).** The parse fills only the basic filters.
  Meaning ranks what's left. The parse's `tags` field is kept only to suggest tags.
- **Suggestions show as a line under the search box.** For example,
  `Narrow to effect: [+ counter-placement] [+ bench-reach]`, between the search box and the
  Filter panel. Clicking a chip ticks that tag. No per-chip counts for now (each would cost a
  query).
- **Filters vs Advanced filters (Q10).**
  - **Filters** are the card's basic properties: Standard, category, stage, Type, HP, retreat,
    attack cost, set, regulation mark, rarity. This is the Filter panel as it is today.
  - **Advanced filters** are the 30 functional tags only, in one disclosure that starts closed,
    with a chip row per family. Ticked tags also show as removable chips in the visible part of
    the panel.
- **Ticked tags AND together (Q1),** like every other filter.
- **Zero results from ticked tags (Q2):** show "No card has all of these effects" with the
  ticked tags as removable chips. No automatic fallback to OR.
- **No safety net for tagging misses (Q5).** A miss can only hide a card from a search where
  the user ticked that tag. The fix is better tags.
- **Tags but no query text (Q6):** name A→Z, no tiers. This is Faceted mode with the tags as
  part of the gate.
- **Tiers are shown as result sections (High / Medium / Low).** Past the cutoff there's a
  collapsed "show more" section, not a hard hide (Q4). The formula (fixed, relative to the best,
  or gap-based, Q3) is chosen from calibration labels, not decided up front.
- **The Concept indicator stays, but covers meaning only (Q7).** Removing it drops ranking and
  tiers and falls back to Faceted mode. The gate keeps any ticked tags.
- **Matched signals are retired (Q8).** Every card is found by meaning, and every card has all
  the ticked tags, so a per-tile "why it matched" label carries nothing. The tier section is
  the signal.
- **The Tag-match path and the RRF merge are removed outright (Q9).** No flag, no fallback.
  The PR that removes them first tags the last commit that still has them as
  `pre-tag-filters`, so they can be restored. See ADR-0001.
- **Sequencing (Q11, Q12).**
  1. Run the full catalog.
  2. Calibrate on it. The owner labels one generated HTML page per test query: the top ~60
     results with distance, image and text, and a click on the row where good matches stop.
  3. Pick the tier formula from those labels.
  4. Build.
- **The glossary waits for the build.** The CONTEXT.md entries (Tag-match path, RRF merge,
  Candidate pool, Matched signals, Filter panel, Concept indicator, plus new Advanced filters
  and Tag suggestion entries) are rewritten in the PR that builds this, not before.

## The problem

Concept search has no notion of "how good is this match".

- **Nothing is ever left out.** The semantic leg ranks *every* card with a vector, up to 200
  (`_SEMANTIC_POOL_CAP`), so even the worst card gets a place. In the trial every concept query
  "found" all 68 tagged cards. On the full catalog a concept query will report up to a few
  hundred results, and the only signal is the order.
- **The RRF merge throws away closeness.** It combines the Tag-match path and the semantic leg by
  rank position only (`1/(60 + rank)`). A card that is barely related and one that is a perfect
  fit can sit next to each other, and the UI can't tell them apart.
- **Partial tag matches mix in with full ones.** "put damage counters on their bench" parses to
  `counter-placement` + `bench-reach`. Dragapult ex has both. Fezandipiti ex and Kyurem have only
  `bench-reach` (they deal damage to the Bench, not counters), yet both ranked among the
  two-tag cards.
- **Tags can't separate cards that share a tag.** Mega Gardevoir ex and Lillie's Clefairy ex are
  both `damage-scaling`. Only meaning can tell that Clefairy scales on Benched Pokémon, not
  Energy, for "does more damage for each energy attached".

## The idea

1. **Functional tags become filters.** The Filter panel gets an "Effects" section listing the 30
   Functional tags, grouped by their 7 families. A ticked tag is part of the hard gate, like Type
   or HP: a card without it isn't in the Candidate pool.
2. **The parse ticks them.** The Parse object already emits `tags`. They would tick the Effects
   controls the same way `filters` tick the rest of the Filter panel today ("parse ticks the
   controls on"), and the user can untick or add them.
3. **Meaning ranks what's left.** Within the gated pool, cards are ordered by cosine distance
   between `concept_rewritten` and the card's vector.
4. **Distance becomes a confidence tier.** Results are shown in three sections, High, Medium and
   Low, and anything past a cutoff distance is hidden (or behind "show more").

What it replaces: the Tag-match path's overlap ranking and the RRF merge. Ranking would have a
single source, meaning distance, and the tags would do what filters do.

### How the trial's problem queries would come out

| Query | Today | Under the proposal |
|---|---|---|
| put damage counters on their bench | Fezandipiti ex and Kyurem mixed in with the two-tag cards | With both tags required, they're gone. Dragapult ex, Spiritomb, etc. ranked by meaning |
| attacker that does more damage for each energy attached | All 8 `damage-scaling` cards look equal | Same 8, but Energy-scalers rank High and Lillie's Clefairy ex (Bench-scaler) lower |
| attackers that do more damage the more heads they flip | No tag, so semantic-only, unbounded | Still no tag. Meaning ranks everything, and tiers plus the cutoff keep only the coin-flippers |
| bring up their bench | One `gust` card, then the whole catalog padded in by meaning | Only `gust` cards |

### Variant B: typed search never sets tags

The owner's follow-up to the risks below.
- **Typed search** fills only the basic filters (HP, stage, category, Type, set…), then ranks the
  remaining cards by meaning, with tiers and a cutoff.
- **Effects tags** are filters only the user ticks.
- **The parse** could still *suggest* tags as one-click chips ("Filter to `gust`?") without
  applying them.

- **Gains.**
  - A tagging miss can never hide a card from a typed search.
  - A noisy parsed tag can never empty the results.
  - Tags become a deliberate power tool, and the mental model is simple: words → basic filters +
    meaning, clicks → exact effects.
- **Costs.**
  - Typed search loses the tags' precision, and everything rides on meaning distance. Can meaning
    alone put Dragapult ex above Fezandipiti ex for "put damage counters on their bench"? The
    trial is encouraging but thin: the two no-tag queries put the right card first.
  - The Tag-match path and the RRF merge go entirely, and so does the parse's `tags` field unless
    it's kept for suggestions.

## What it changes

- **Glossary (CONTEXT.md).** These entries would be rewritten:
  - Tag-match path. Its _Avoid_ list includes "tag filter", which is exactly what this proposal
    makes it.
  - RRF merge (removed, or kept only as a fallback).
  - Candidate pool (now gated by tags too).
  - Matched signals (a tier instead of, or as well as, `matched.tags` / `matched.semantic`).
  - Filter panel (the new Effects section).
  - Concept indicator (does it still exist once tags are visible controls?).
- **Backend.** `Filters` gains `tags`. `run_tag_match_search` and `run_rrf_search` go;
  `run_semantic_search` ranks within the gate and returns distances; tier and cutoff logic is new.
- **Frontend.** The Effects section in the Filter panel, the tiered result sections, the tier on
  each tile.
- **Unchanged.** The enrichment pipeline, the tags themselves, the parse prompt's job (it already
  emits tags), and Faceted mode when there's no concept and no tag.

## Risks and trade-offs

- **A tagging miss now hides a card entirely.** Today, a card that should have a tag but doesn't
  can still surface through the semantic leg. Under a hard tag filter it's gone. Tag quality
  matters much more. For example, the trial still has Toxtricity and Gardevoir ex disagreeing on
  `recoil` for the same effect. Possible softening: a Low tier or a "similar cards without this
  effect" section fed by meaning alone.
- **Noisy parse tags can empty the results.** If the parse adds a wrong tag and tags are ANDed,
  nothing matches. The parse eval has a "#80 noisy-tag query" group for exactly this. It needs an
  answer for the empty case: drop to any-of, or show "no card has all of these effects" with the
  tags removable.
- **AND vs OR.** Most multi-tag queries mean "both" ("supporter that draws and lets me switch",
  "lock items and abilities"). Some two-tag rules in taxonomy v5 always come as a pair (Judge and
  Iono carry `draw` + `hand-disruption`), so AND is the natural default. It still needs deciding.
- **Absolute distances don't transfer between queries.** Some concepts sit naturally far from all
  card text. A fixed cutoff might hide good cards for one query and keep junk for another.
  Options:
  - fixed thresholds;
  - relative to the best match (a gap from the top result);
  - a per-query spread (for example, a sharp drop between neighbours).
  This needs real data.
- **Tag filter with no query text.** If the user ticks `draw` by hand and types nothing, there's
  no `concept_rewritten` to rank by. It would fall back to name order (as Faceted mode does
  today), or embed the tag's definition as the concept.
- **Calibration can use a sample, but it needs labelled answers.**
  - The distance between a query and a card doesn't depend on what else is in the database, so
    fixed thresholds can be set from a few hundred cards. Gap-based or relative cutoffs, and how
    many cards land in each tier, do depend on density and need the full catalog.
  - The real work is the labelling: for each test query, which sample cards *should* match
    (compare the Gold set). The sample needs enough true matches and close near-misses per query.
    The trial had too few of both, which is why it can't be used.
  - Vectors embed the Normalized mechanical description, which changes with `PROMPT_VERSION`.
    Calibrate after the last prompt change, or the thresholds go stale.
  - A ~300-card sample costs about $0.45 to tag. The full run is about $4.75 and has to happen
    anyway, so the trade-off is mostly about which set is easier to label well.

## Questions to pin down

0. Does a typed query set Effects tags (the main idea) or only suggest them (Variant B)?
1. Are ticked tags ANDed or ORed? Does the answer change between parsed and hand-ticked tags?
2. What happens when the tag filter returns nothing?
3. Are tiers based on fixed distances, distance relative to the best match, or gaps in the list?
4. Is the cutoff a hard hide, or a "show more" past the Low tier?
5. Does anything keep the safety net for tagging misses (a meaning-only section), or do we trust
   the tags?
6. What orders a tag filter with no query text?
7. Does the Concept indicator stay, now that tags are visible controls? What does removing it do?
8. Do Matched signals become the tier, or does the tile show both tier and matched tags?
9. Is the RRF merge removed outright, or kept behind the scenes for no-tag queries?
10. How many tags fit in the Effects section without overwhelming the Filter panel: all 30
    grouped by family, collapsed by default?
11. Does this land before or after the full catalog run? The run doesn't depend on it.
12. Is calibration done on a labelled sample of a few hundred cards before the full run, or on
    the full catalog after it? Which queries? The owner will label: for each test query, go
    through the ranked list with its distances and mark where good matches stop. What format
    makes that quickest (a page per query, a spreadsheet)?
