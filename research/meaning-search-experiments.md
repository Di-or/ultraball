# Meaning search experiments on the trial 3 sample (2026-12-04 to 2026-12-05)

Trial 3 showed that meaning-only search (one vector per card, ranked by cosine) puts wrong cards
above real matches too often. This is the record of what was tried to fix it, what worked, and
what's still open. It follows on from the
[tags-as-filters proposal](../docs/proposals/tag-filters-and-confidence-tiers.md) and ADR-0001
(`docs/adr/0001-meaning-only-ranking-tags-as-user-filters.md`, on the unmerged
`tag-filters-decisions` branch).

**Where it landed: the effect judge.** Sentence vectors pick the 30 best-matching card effects.
Cards that carry the search's tags are added. Haiku 5.5 then says which effects do *exactly* what
was asked and which do it *partly*. Results show in tiers: Exact, then Partly, then the rest by
meaning. On the 39 test searches, it got 37 or 38 in a perfect order (depending on one tagging
fix). That matches or beats the reranker + card judge. It took about 2.5 s and cost about $0.0004
per search, and it needs no reranker service. Nothing is decided yet. The open questions are at
the end.

## How it was tested

- **Cards:** the 94 cards of the trial 3 sample (`research/trial-3-sample.json` and the trial 3
  database, both on the `taxonomy-v6` branch, PR #161).
- **Searches (39):**
  - 23 **tagged** searches from `trial-3-sample.json`, where the parse emits at least one tag.
  - 12 **untagged** searches written for these experiments, about effects no tag covers.
  - 4 **finer** searches, narrower than any tag (for example "heal all of my pokemon").

  The labels for the last two groups are in
  [`meaning-search-lab/untagged.json`](meaning-search-lab/untagged.json).
- **Labels:** each search lists its *real* matches, *ok* cards (acceptable either way, so they
  are ignored) and treats every other card as *wrong*. Labels follow the tag rules where a tag
  applies, so a card a tag rule counts is real even if the wording looks different.
- **Main score, "perfect":** the share of searches where every real match ranks above every
  wrong card. One misplaced real card fails the search.

## Results

| Method | Tagged (23) | Untagged (12) | Finer (4) | Total | Wait | Cost per search |
|---|---|---|---|---|---|---|
| Today: one vector per card (its description) | 6 | 5 | 1 | 12 | — | — |
| One vector per attack / Ability | | | | 19 | — | — |
| One vector per sentence (best sentence wins) | 11 | 11 | 4 | 26 | — | — |
| Voyage reranker (rerank-2.5) | 14 | 9 | 3 | 26 | — | Voyage fee |
| Reranker + card judge (Haiku grades the top 30 cards 0–3) | 21 | 12 | 4 | 37 | ~6 s + reranker | ~$0.001 + Voyage fee |
| Effect judge, 30 effects + tag matches | 20 | 12 | 4 | 36 | ~2.2 s | ~$0.0004 |
| … + energy rule + tag floor | 21 | 12 | 4 | 37 | ~2.4 s | ~$0.0004 |
| … + Brilliant Blender tagged as it should be | 22 | 12 | 4 | **38** | ~2.6 s | ~$0.0004 |

All rows use the label fix below (Colress's Tenacity isn't a Supporter search). "Wait" is the
judge call only. Embedding the search is the same for every method.

### Why one vector per card fails

- **One card, one blended vector.** A card with two attacks, or one attack that does two things,
  gets a vector that's an average of everything it does. It matches neither search strongly.
  Splitting it up helped a lot: from 12 to 19 searches per attack, and to 26 per sentence. Surfer
  is a typical case ("switch your Active… If you do, draw until you have 5").
- **Meaning can find the right area but can't tell "exactly" from "partly".** Across all judged
  cards, the typical cosine was 0.57 for exact matches, 0.54 for partial ones, 0.51 for related
  ones and 0.45 for unrelated ones. Within one search, an exact match outranks a partial one only
  66% of the time (chance is 50%). For "heal all of my pokemon", the one real heal-all card
  scored 0.44, while single-target heals scored up to 0.53.
- **Meaning can't see who, where or which direction.** Some examples:
  - Arbok (discard from their hand) outranked real cards for "mill their deck".
  - Dedenne (gets a Trainer back) outranked them for "get pokemon back from the discard pile".
  - Team Rocket's Petrel (searches the deck) outranked them for "get a trainer back from my
    discard pile".

  A judge is needed for this.
- **Scores don't line up across searches.** A cutoff tuned on the tagged searches and applied to
  the untagged ones found 24 of 41 real matches and let in 14 wrong cards. That rules out tiers
  based on cosine cutoffs alone.

### Tried, didn't help

| Idea | Result |
|---|---|
| voyage-4-large for the query | 20/39, against 19 for attack vectors |
| Keyword matching (BM25) | 13/39 alone; dragged attack vectors from 19 down to 17 when blended in |
| HyDE: Haiku writes a pretend card, which is then matched | 14/39 |
| Subtracting near-miss effects Haiku lists | at best 19/39, falling as the push got stronger |
| Removing reminder text in brackets | no change |
| Effect judge at medium effort instead of low | no change (33 → 33) |
| Effect judge with 80 effects instead of 40 | no change, more wrong cards in Partly |
| Effect judge with only 20 effects | starts dropping real matches (33) |
| Merging identical effects before judging | no gain on this sample (only 12 of 149 effects repeat). One wrong card reached Exact, because merging dropped attack names and costs |
| Prompt rule "an effect a rule covers is exact" | 35/39, but up to 5 wrong cards in Exact. Rejected |

## The effect judge in detail

Scripts: `meaning-search-lab/eff1.py` (Fable's first version), `eff2.py` (window size and
merging), `eff3.py` (label fix, energy rule, tag floor).

1. **Index (ahead of time).** Split each card's own wording (`canonical_card_text`) into
   effects: each attack, Ability or Trainer text. Then split each effect into sentences, keeping
   reminder text. Embed each sentence (voyage-4-large, `document`). That's about 2.5 sentences
   per card.
2. **Score effects.** Embed the parse's `concept_rewritten` (voyage-4, `query`). An effect's
   score is its best sentence's cosine.
3. **Build the window.** Take the top 30 effects in the gated pool. Then add the best effect of
   every pool card carrying any of the search's tags that isn't covered yet.
4. **Judge.** Send Haiku 5.5 (effort low, JSON output) the search and the numbered effects, each
   shown as its full line, e.g. `Attack: Wild Tackle [Grass/Fire] 130 - This Pokémon also does
   20 damage to itself.` Haiku returns two lists: `exact` and `partial`. Everything else is left
   out. The prompt:
   - asks it to judge by the effect, not by shared words;
   - tells it to watch whose cards are affected and which zone;
   - includes the `TAG_DEFINITIONS` text of the search's tags as rules that override its own
     reading;
   - includes the energy rule (below).
5. **Grade cards.** A card's grade is the grade of its best effect: exact 3, partial 2,
   judged-but-not-picked 1, not shown 0. **Tag floor:** a card carrying one of the search's tags
   gets at least partial. Within a grade, cards are ordered by meaning score.
6. **Tiers.** Exact, then Partly, then the rest by meaning (or hidden).

Numbers on this sample (30 effects, energy rule, tag floor, Blender tagged):

- About 28 effects judged per search (~26 cards), ~2,450 tokens in and ~290 out.
- Wait: median 2.6 s, slowest 10% 4.3 s, worst 5.9 s.
- Cost: $0.0004 per search.
- 138 of 139 real matches landed in Exact or Partly.
- Only one wrong card reached Exact, Corviknight, and its label is in question (see below).
- **22 wrong cards reached Partly**, against 5 without the tag floor. See the open questions.

### Decisions made with the owner in this session

- **Colress's Tenacity doesn't count for "find a supporter from my deck".** It finds a Stadium
  and an Energy. Miracle Headset gets Supporters back from the discard pile, so it fits better,
  but it still doesn't match the search and stays wrong. The fix is applied in the scripts. It
  still needs making in `trial-3-sample.json` (on `taxonomy-v6`).
- **Searches for "any card" count for every search tag.** Brilliant Blender ("search your deck
  for up to 5 cards and discard them") counts as a Pokémon, Energy and Trainer search. The tag
  definitions already say this: "wherever it goes next… An effect that can take any card counts."
  The trial 3 tagger gave Blender no tags at all, so this is a tagging miss, not a missing rule.
  The 38/39 row simulates the fix.
- **"Energy" on its own means Basic or Special.** Only "Basic Energy" or "Special Energy" in the
  search narrows it. This is now a line in the judge prompt. On this sample it didn't widen
  anything: wrong cards in Partly went down, not up. It didn't fix Megaton Blower on its own,
  though. The tag floor did, through `energy-removal`.
- **Evolving straight from the deck counts as a Pokémon search.** This was already in the
  `pokemon-search` definition and a two-tag rule. The effect judge was given that text and still
  ignored it for Technical Machine: Evolution, Finizen and Reuniclus. Strengthening the prompt
  made the judge too generous everywhere. The tag floor fixes it without touching the prompt.

## Open questions for the next session

1. **Tag floor or not?** It fixes every tag-rule case, but the Partly tier gets noisier: 22
   wrong cards against 5. The noise comes from searches narrower than their tag. For example,
   every `draw` card becomes Partly for "draw until I have a certain number of cards", and every
   status card for "put their active pokemon to sleep". Options:
   - accept it, since Partly is the lower-confidence tier;
   - floor only for cards carrying *all* of the search's tags;
   - show the tag-only cards in their own "has this tag" group;
   - give the judge each effect's tags.
2. **Run-to-run noise.** Haiku doesn't give identical answers twice. Differences of 1–2 searches
   between variants here may be noise. Repeat the best setup a few times, for example by adding
   a run number to the cache key, before trusting small gaps.
3. **Labels to check:**
   - Corviknight for "metal pokemon that take less damage". It prevents *all* damage after a KO,
     which the judge calls exact. Should it be real or ok?
   - Mega Hawlucha ex for "attacks that flip coins". Its coin flip is in an Ability, not an
     attack, so the judge is arguably right to leave it out.
4. **Why the tagger missed Brilliant Blender**, and whether other "search for any cards, then
   discard" effects are missed too.
5. **The full catalog.** Fable counted the full catalog: 2,792 unique cards, 3,245 effects and
   4,823 sentences. Ignoring names and numbers, only about 1,570 effects and 1,800 sentences are
   distinct. Generic sentences repeat a lot: "Flip a coin." is on 265 cards and "Then, shuffle
   your deck." on 254. Merging identical effects (and showing one representative line *with*
   its attack name and cost) could let one 30-effect window cover many more cards. It isn't
   needed on this sample, but it may be needed there.
6. **When the window overflows.** Ideas from this session, not tested:
   - judge more batches of 30 in parallel;
   - judge more only when the first batch is mostly exact or partial;
   - log searches that overflow as candidates for new tags.
7. **How this fits the proposal and ADR-0001.** The proposal ranked by cosine and drew tiers
   from distance. These results say the tiers should come from the judge (Exact or Partly).
   Cosine still orders cards within a tier and builds the shortlist. Tags feed the window and
   the floor. The ADR and proposal need updating once the questions above are settled.

## Reproducing

The scripts are in [`meaning-search-lab/`](meaning-search-lab/). They are research scripts, not
app code, and each one imports the one before it: `exp.py` → `run2.py` → … → `run9.py` →
`eff*.py`. They expect these files in the same folder:
- the trial 3 data dumps `cards.json`, `attrs.json`, `pid2key.json` and `rewritten.json`, taken
  from the trial 3 database;
- a `cache.json` of every Voyage and Haiku response, so reruns are free and repeatable.

These files aren't committed (21 MB). A local copy is in `.claude/meaning-search-lab/` in the
main checkout.

Run with the `taxonomy-v6` checkout's virtualenv, passing that checkout (it needs `app/`,
`research/trial-3-*.json` and `.env` with `VOYAGE_API_KEY`, `CLAUDE_API_KEY` and
`CLAUDE_WORKSPACE_ID`) as the first argument:

```
python eff3.py <checkout> 30 low tags energy floor fixtags
```

The arguments after the checkout are the window size, the Haiku effort, then any of:
- `tags`: add tag matches to the window;
- `energy`: the energy rule;
- `floor`: the tag floor;
- `fixtags`: Brilliant Blender tagged;
- `rules2`: the rejected prompt rule.

`fixcmp.py` rescores the reranker + card judge with the label fix.
