---
status: accepted
---

# Functional tags are filters that only the player picks

A player can pick functional tags in the Filter panel, and a card has to carry every picked one. A
typed search never picks a tag, and doesn't suggest any. We could have let the parse turn its tags
into filters, but then one missing tag on a card, or one wrong tag from the parse, would silently
hide cards from someone who never asked for that tag. So the parse's tags only help find and rank
cards, and a tag hides cards only when the player picked it.

## Considered options

- **Suggesting tags under a typed search ("Narrow to effect").** Dropped: typed searches with a tag
  already show almost only cards with that tag. In 4 test searches, 1 of the 154 results checked
  lacked it.
- **Any picked tag instead of all of them.** Rejected: every other filter narrows, so these do too.
  When no card has all the picked tags, the page says so instead of loosening them.

## Consequences

- A card that is missing a tag disappears when that tag is picked. The fix is a better tag, not a
  looser filter.
- "Any card" tags are the one exception to an exact match: a card that takes any card from the deck
  also counts for Pokémon, Energy and Trainer search, and likewise for recovery.

An earlier version of this decision (2026-11-28, never merged) also ranked by meaning alone and showed
High / Medium / Low tiers. The judged search (issue #170) replaced that part.
