# 72-card trial run (2026-11-16)

The go/no-go check before the full catalog run ([#119](https://github.com/Di-or/ultraball/issues/119)).
It takes the same 72-printing sample as the [pre-tagging pipeline check](pre-tagging-pipeline-check.md)
end to end (ingest, tag, embed) and then runs 18 live searches on real vectors, which had never
run before.

**Recommendation: pass.** Every pass criterion is met. Go ahead with the full run once the Voyage
rate limit is confirmed (see [Before the full run](#before-the-full-run)).

## What was run

1. A throwaway `pgvector/pgvector:pg16` container on port 55432.
2. `scripts.build_catalog --printings-file research/trial-72-printings.txt` (the printing ids
   from [`pre-tagging-pipeline-check-raw.json`](pre-tagging-pipeline-check-raw.json)), started as
   a detached process outside the agent session, with its output going to a log file. Stamp
   `(TAXONOMY_VERSION, PROMPT_VERSION)` = `(v5, v9)`: `v9` is the rationale-first prompt from #118.
   - The first attempt stopped during ingest: TCGdex answered `503` four times in a row for one
     card (`sv02-017`). A re-run straight away went through. Nothing had been tagged yet, so
     nothing was lost.
3. `scripts.trial_check`. It compares each sample printing's card entity with the previous batch,
   then sends the 18 queries to `/search` through the real app (hosted parse and embedding),
   first as typed (Standard) and then over all formats. Per-printing and per-query output is in
   [`trial-run-raw.json`](trial-run-raw.json).
   - **The 18 queries were written for this trial.** The pipeline check's own 18 were never
     committed and couldn't be recovered. Each new query is aimed at cards in the sample and
     says what a sensible answer looks like (`_QUERIES` in `scripts/trial_check.py`).

## Runner output

- **Ingest.** 20 sets (the sets of the sample's printings). The run was limited to 71 printings
  and 69 card entities.
  - `30th-c-008` (Pikachu & Zekrom GX) wasn't returned, because 30th Classic Collection is no
    longer an Included set (#146).
  - Mega Charizard X ex `mep-023` and `me02-013` are now one card entity. Writing energy symbols
    as type names (#111) merged them.
  - No Catalog override is redundant yet.
- **Tagging.** One batch of 68 card entities. Fire Energy `sve-002` is a Basic Energy, so it was
  correctly never sent. All 68 came back `completed`, with stop reason `end_turn` on every card
  (read from the batch results): no refusals, no `max_tokens` stops, no `failed` or `needs_repair`.
- **Embedding.** 68 embedded, 0 left. Every tagged card entity has a vector under the current
  stamp.

## Pass criteria

| Criterion | Result |
|---|---|
| Runner tags, embeds and indexes every sample card entity, with no failures | **Pass.** 68 / 68 tagged and embedded. `30th-c-008` is no longer ingested, and Fire Energy is never tagged (both above) |
| Kyurem `sv06.5-047` no longer gets `recoil` | **Pass.** Tags are now `bench-reach`, `multi-target`. Its rationale: discarding its own Energy "is a cost, not damage to its own Pokémon, so recoil does not apply" |
| The 17 acceptance cards that passed still get their expected tags | **Pass.** None of the 17 changed |
| No staple loses a tag | **Pass.** None of the 25 staples changed |
| The 18 live searches return sensible results | **Pass.** See below |

"Expected tags" means each card's tags in the previous batch, which the pipeline check judged
correct. Every one of the 71 sample printings was checked, including the second printing of a
card entity the previous batch had merged (`me01-060`).

Only two card entities' tags changed from the previous batch:
- Kyurem lost `recoil`.
- Lillie's Clefairy ex `me02.5-076` gained `damage-boost` for Fairy Zone, which changes Dragon
  Pokémon's Weakness to Psychic. The model's own rationale calls that a stretch of the definition,
  and the previous run's `suggested_new_tag` was `weakness-change`. It's a borderline gain, not a
  regression.

## Live searches

Each query ran twice.
- **As typed.** A typed query always gets the Standard gate, and 18 of the sample's 71 printings
  aren't Standard-legal (Iono, Professor's Research, Charizard ex, Counter Catcher, Defiance Band,
  Toedscruel, Azumarill and others), so they can't appear.
- **All formats.** The same parse and query embedding, read from cache, with the format filter
  removed, so those cards could be judged too. The Standard pass returned the same cards minus
  the non-Standard ones. Two queries swapped a pair of neighbours, because ranks are computed
  within the smaller pool.

The table shows the all-formats top results. `*` means the card matched a parsed tag; the rest
came from the semantic leg. No query degraded: every one had its semantic leg.

| Query | Top results (all formats) | Verdict |
|---|---|---|
| energy accel | Hydrapple ex\*, Mega Gardevoir ex\*, Mega Lucario ex\*, Gardevoir ex\*, Charizard ex\*, Toxtricity\*, Squawkabilly ex\*, Archaludon ex\* | Right |
| draw cards | Lillie's Determination\*, Judge\*, Professor's Research\*, Unfair Stamp\*, Fezandipiti ex\*, Iono\*, Squawkabilly ex\* | Right |
| get pokemon back from the discard pile | Night Stretcher\*, Super Rod\*, then Gardevoir ex\*, Squawkabilly ex\*, Kyogre\* | The two Pokémon recoverers come first. The rest recover Energy, the `recovery` merge trade-off that taxonomy v5 accepted |
| make my opponent shuffle their hand into their deck | Judge\*, Iono\*, Unfair Stamp\* | Right |
| put damage counters on their bench | Dragapult ex\*, Gengar ex\*, Spiritomb\*, Sinistcha\*, Dusclops\*, Fezandipiti ex\*, Munkidori\*, Kyurem\* | Mostly right. Fezandipiti ex and Kyurem match `bench-reach` only: they deal damage to the Bench rather than placing counters, and both rank among the two-tag cards |
| punish them for attacking me | Gengar ex\*, Roserade\*, Klawf ex\*, Handheld Fan\* | Right |
| attackers that hurt themselves | Miraidon\* ×2, Dusclops\*, Dusknoir\*, Toxtricity\* | Right. Kyurem is gone |
| move energy to another pokemon | Energy Switch\*, Handheld Fan\*, Mega Venusaur ex\*, Miraidon\*, Porygon\*, Toedscruel\* | Right. Handheld Fan, Porygon and Toedscruel move the opponent's Energy (v5: `energy-movement` covers both sides) |
| bring up their bench | Prime Catcher\*, Counter Catcher\* | Right |
| tools that add damage | Maximum Belt\*, Defiance Band\*, then Bravery Charm, Handheld Fan, Air Balloon | Right. The Tool filter parsed |
| stop them from playing items | Budew\*, then Jamming Tower, Neutralization Zone | Right |
| take less damage from attacks | Iron Defender\*, then Hoppip, Sinistcha | Right |
| attacker that does more damage for each energy attached | Mega Charizard X ex\*, Mega Gardevoir ex\*, Kyogre\*, Hydrapple ex\*, Lillie's Clefairy ex\*, Charizard ex\*, Terapagos ex\*, Raging Bolt ex\* | Acceptable. Every tag match is `damage-scaling`, but that tag covers any count, so some cards scale on Benched Pokémon (Lillie's Clefairy ex) rather than Energy. No coin-flip attacker has the tag; Brambleghast appears only far down, from the semantic leg |
| attackers that do more damage the more heads they flip | Azumarill, Brambleghast, …, Toedscruel (6th) | Right, from the semantic leg only: coin-flip attackers carry no tag |
| stop pokemon tools from working | Jamming Tower first | Right, from the semantic leg only |
| fire pokemon that search for energy | Mega Charizard X ex, Volcanion | Nothing in the sample fits: Charizard ex `sv04.5-054` is Darkness type. The Fire filter held. A weak query |
| psychic stage 1 pokemon | 96 cards (60 Standard), e.g. Alcremie, Aromatisse | Right. Stage 1 filtering works on real data |
| special energy cards | 18 (13 Standard), incl. Prism, Rocky Fighting, Growing Grass; no Basic Energy | Right. The ME-era Special Energies that TCGdex labels `"Normal"` are found |

- **Semantic leg.** It works on real vectors. Both no-tag queries put the right card first. The
  trial database has only 68 vectors, so the semantic leg pads each list with unrelated cards
  after the real matches. That's expected at this size. On the full catalog there are far more
  real neighbours to fill those places.
- **Duplicates.** Miraidon `me05-028` / `mep-082` still shows twice. That's wording drift, which
  is left to the errata reconciliation list after the run (out of scope in #107).

## Cost

- **Tagging.** $0.102 for 68 cards ($0.0015 per card). This is the usage on batch
  `msgbatch_01H9fvGgvgqqMwTSgWdhAuea`'s results, priced at the Batch rates in
  `scripts/enrich_sample.py`. Tokens:
  - 7,050 input
  - 3,030 cache write
  - 203,010 cache read
  - 13,657 output

  Output per card is 107–284 tokens (median 206, up from 180): rationale-first costs a little more.
- **Embedding and parse.** 68 short normalized descriptions plus 18 queries, well under a cent.
- **Full run estimate.** About 3,163 card entities × $0.0015 ≈ **$4.75**.

## Before the full run

- **Voyage rate limit.** The first search pass got `429 Too Many Requests` from Voyage after three
  quick query embeddings, which matches Voyage's lowest tier (an account without a payment method
  gets 3 requests and 10K tokens a minute). The search gate degraded as designed: no semantic
  leg, and no error. `trial_check` now retries a degraded query after a wait, and later passes ran
  clean.
  - The full run embeds about 3,163 normalized descriptions in chunks of up to 1,000, roughly 50K
    tokens per request. At a 10K-tokens-a-minute limit every chunk would be refused. The pass
    resumes after a failure, but it would never get past the first chunk.
  - **Check the Voyage account's rate limit, or add a payment method, before the full run.** The
    same limit would also degrade live search for real users above a few queries a minute.
- **TCGdex 503s.** One ingest attempt gave up after the client's 4 retries. Re-running is safe
  and resumes, so this is an annoyance, not a blocker.

## Not blocking, noted

- Toxtricity `me02-068` still gets `recoil` for putting damage counters on its own Benched Pokémon
  after attaching. Gardevoir ex `sv04.5-029` doesn't, for the same effect ("a cost"). The
  inconsistency from the pipeline check remains. Neither card is in the pass criteria.
  **Fixed after the trial:** the `recoil` definition now covers damage counters, including as a
  cost (`PROMPT_VERSION` v10). Both cards get `recoil` in a 7-card re-run; see
  [tag-taxonomy-v5.md](tag-taxonomy-v5.md).
- `suggested_new_tag` signals: `attack-lock` (Klefki), `tool-lock` (Jamming Tower),
  `stadium-removal` (Pidgeot ex), `hp-boost` (Bravery Charm). No digits leaked into any
  normalized description.
