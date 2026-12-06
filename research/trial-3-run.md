# Third trial run: taxonomy v6 on 99 printings (2026-12-03)

A re-check of [taxonomy v6](tag-taxonomy-v6.md) before the full catalog run
([#120](https://github.com/Di-or/ultraball/issues/120)), from
[#160](https://github.com/Di-or/ultraball/issues/160). v6 splits `search` and `recovery` by the kind of
card taken, renames `counter-damage` to `retaliation`, and keeps surviving a Knock Out out of
`damage-prevention`. It runs ingest, tagging and embedding end to end on the
[second trial](trial-2-run.md)'s 88 printings plus 11 new ones. Then it runs 24 live searches,
judged strictly this time, and ranks each one by meaning alone as well.

**Result: v6 does what it was meant to, with two definition fixes worth making first.**

- The split worked. "Search my deck for a pokemon" no longer tag-matches Crispin or Meowth ex.
  Every new rule (any card → all three, top-of-deck, several kinds, deck-to-Pokémon) came out as
  expected, on every card that tests it.
- Under strict judging, 21 of 24 searches were right: every tag-matched card was a real match, and
  none was missing. The 3 misses have one cause, Brilliant Blender (below).
- Two definition problems:
  - **Brilliant Blender** got no search tags.
  - **`multi-target` flipped** on three "the Active plus one Benched Pokémon" attackers that trial 2
    got right.
- **Ranking by meaning alone did poorly.** In only 5 of 22 searches did every real match outscore
  every wrong card. That bears on the decided [tags-as-filters design](../docs/proposals/tag-filters-and-confidence-tiers.md)
  (see [Meaning only](#meaning-only)).

## What was run

1. A throwaway `pgvector/pgvector:pg16` container on port 55433.
2. `scripts.build_catalog --printings-file research/trial-3-printings.txt`, started as a detached
   process with its output going to a log file. Stamp `(TAXONOMY_VERSION, PROMPT_VERSION)` =
   `(v6, v11)`.
3. `scripts.trial_check --sample research/trial-3-sample.json`. Each printing is judged against
   hand-written expectations (the tags it must get, and must not get), written from the card's
   TCGdex text and the v6 rules before the run. Per-printing and per-query output is in
   [`trial-3-run-raw.json`](trial-3-run-raw.json).

### The sample

- Trial 2's 88 printings, with expectations moved to v6. Examples:
  - Ultra Ball becomes `pokemon-search`, and must not get the other two search tags.
  - Crispin, Chi-Yu ex and Janine's Secret Art become `acceleration` + `energy-search`.
  - Reuniclus, Finizen and Technical Machine: Evolution add `pokemon-search`.
  - Iron Boulder ex and Armarouge become `retaliation`.
  - Survival Brace must not get `damage-prevention`.
- 11 new printings, one for each new rule:

  | Card | Tests | Expected |
  |---|---|---|
  | Pidgeot ex `sv03-164` | Any card → all three | `pokemon-search`, `energy-search`, `trainer-search` |
  | Oinkologne `sv03-184` | Any card back from the discard → all three | the three recovery tags, `special-condition` |
  | Bug Catching Set `sv06-143` | "Look at the top 7" counts | `pokemon-search`, `energy-search` |
  | Hilda `sv10.5w-084` | Several kinds, one tag each | `pokemon-search`, `energy-search` |
  | Colress's Tenacity `sv06.5-057` | Several kinds | `trainer-search`, `energy-search` |
  | Night Stretcher `sv06.5-061` | Pokémon or Energy back | `pokemon-recovery`, `energy-recovery` |
  | Miriam `sv01-179` | Pokémon back (into the deck) | `pokemon-recovery`, `draw` |
  | Miracle Headset `sv08-183` | Trainer recovery | `trainer-recovery` |
  | Dedenne `sv08-087` | Trainer recovery on a Pokémon | `trainer-recovery` |
  | Team Rocket's Petrel `sv10-176` | Trainer search | `trainer-search` |
  | Dedenne `sv04.5-036` | Energy search on a Pokémon attack | `energy-search`, `switch` |

- Every one of the 34 v6 tags is expected on at least one card. The three merges from trial 2 are
  kept (Ultra Ball ×3, Superior Energy Retrieval ×2, Roaring Moon ex ×2).
- 24 searches: trial 2's 18, plus 6 for the new tags. Each one lists the card entities it must
  return (`want`) and any acceptable extras (`ok`, for example partial matches on a two-tag query).

## Runner output

- **Ingest.** 23 sets, limited to 99 printings and 95 card entities (4 printings merged).
- **Tagging.** One batch of 94 card entities, `msgbatch_01XLKeSvJTBSw2PCZid6wMo1`. Water Energy
  `sve-003` is Basic Energy, so it was correctly never sent. All 94 came back `succeeded`, with
  stop reason `end_turn` on every card.
- **Embedding.** 94 embedded, 0 left.

## Pass criteria

| Criterion | Result |
|---|---|
| Runner tags, embeds and indexes every card entity, with no failures | **Pass.** 94 / 94 on the v6 stamp |
| The three `same_entity` groups each come out as one card entity | **Pass** |
| Every printing gets its `expect` tags | **4 misses**: Brilliant Blender, and `multi-target` on 3 cards (below) |
| No printing gets a `not` tag | **Pass.** None |
| Searches: every tag match is a real match, none missing, real matches first | **21 / 24.** The 3 misses are all Brilliant Blender |

### What v6 fixed

- **Search split.** Ultra Ball, Master Ball and Tera Orb got only `pokemon-search`. Secret Box,
  Pokégear 3.0 and Meowth ex got only `trainer-search`. No single-kind searcher picked up another
  kind.
- **Any card.** Pidgeot ex and Ciphermaniac's Codebreaking got all three search tags; Oinkologne got
  all three recovery tags.
- **Top of the deck and several kinds.** Bug Catching Set, Hilda and Colress's Tenacity each got one
  tag per kind.
- **Deck to Pokémon.** Crispin, Chi-Yu ex and Janine's Secret Art got `energy-search` with
  `acceleration`. Reuniclus, Finizen and Technical Machine: Evolution got `pokemon-search` with
  `evolution-accel`. The new two-tag rules held on all six.
- **Recovery.** Superior Energy Retrieval got only `energy-recovery`; Lana's Aid and Night Stretcher
  got Pokémon + Energy; Miracle Headset and Dedenne got `trainer-recovery`. Koraidon ex got
  `acceleration` + `energy-recovery`.
- **`retaliation`.** Iron Boulder ex and Armarouge (with `special-condition`).
- **Survival Brace** no longer gets `damage-prevention`. It suggested `survive-ko`.

### Misses

- **Brilliant Blender `sv08-164` got no search tags.** It searches your deck for any 5 cards and
  discards them. The v6 rule says where the card goes doesn't matter, so the sample expects all
  three. The model's rationale: "Nothing is added to hand, Bench or attached, so the search tags do
  not apply either, because the cards go straight to the discard pile." The definition's list of
  places ("hand, Bench, or evolving a Pokémon") reads to the model as the only places that count.
  It suggested `self-mill`.
- **`multi-target` flipped on three cards:** Ting-Lu ex `sv02-127` (Land Scoop: damage to the
  Active plus 2 counters on a Benched Pokémon), Mega Starmie ex `me03-021` (Jetting Blow) and
  Wellspring Mask Ogerpon ex `sv06-064` (Torrential Pump). Trial 2 tagged all three `multi-target`.
  This time the rationales say "it hits only one Benched Pokémon, so multi-target does not apply",
  which counts the Bench hit and forgets the Active. The `multi-target` definition didn't change
  in v6, so this is the model wobbling on an ambiguous case, not an effect of the split. It will
  wobble the same way in the full run.

### Extra tags (not failures)

The same as trial 2, minus the deck-to-Pokémon cases (now expected) and Survival Brace (fixed):
- Pecharunt: `counter-placement` for Toxic Subjugation's extra Poison counters.
- Festival Grounds and Bubbly Water Energy: `effect-prevention` for "can't be affected by Special
  Conditions".

`suggested_new_tag` signals: `attack-copy` (N's Zoroark ex), `self-mill` (Brilliant Blender),
`tool-removal` (Megaton Blower), `stadium-discard` (Mega Hawlucha ex), `hp-boost` (Hero's Cape,
for the third time across the trials), `survive-ko` (Survival Brace).

## Live searches

Each query ran twice: as typed (Standard), and over all formats. Judged on the all-formats results,
per card entity:
- **Right** means every tag-matched card is a real match, no expected card is missing, and real
  matches rank above partial ones.
- Cards after the last tag match come from the meaning-only (semantic) part of the search, as
  padding. There's still no cutoff, so the padding is shown in grey on the
  [results page](#results-page) and doesn't count against the verdict.
- Filters-only and meaning-only queries are judged on their own terms.

No query degraded, and none needed a rate-limit retry.

| Query | Tag matches (all formats) | Verdict |
|---|---|---|
| stop them from using abilities | Flutter Mane, Team Rocket's Watchtower, Ting-Lu ex, Iron Thorns ex | Right |
| mill their deck | Tyranitar, Wugtrio, Slither Wing, Chi-Yu ex, Garganacl | Right |
| take extra prize cards | Briar, Hydreigon ex, Mega Gengar ex, Clefable | Right (Mega Gengar ex denies Prizes, which the tag covers) |
| stop the defending pokemon from attacking | Eiscue ex, Iron Bundle, Appletun | Right |
| stop them from retreating | Hydreigon ex, Pecharunt, Arbok ex, Wellspring Mask Ogerpon ex | Right |
| discard energy from their active pokemon | Pincurchin, Megaton Blower, Krookodile | Right |
| attach energy from the discard pile | Koraidon ex first, then 9 partial matches with one of the two tags | Right |
| cure special conditions | Festival Grounds, Bubbly Water Energy, Pokémon Center Lady, Blissey, Tsareena ex, Arboliva ex | Right |
| evolve right away | Technical Machine: Evolution, Spewpa, Reuniclus, Finizen | Right |
| switch my active pokemon | AZ's Tranquility, Surfer, Scramble Switch, Mega Dragonite ex, Samurott, Kieran, Jet Energy, Finizen, Dedenne | Right |
| pokemon that hurt the attacker when hit | Armarouge, Iron Boulder ex | Right |
| stop my opponent playing item cards | Tyranitar, Banette ex | Right |
| look at their hand and discard cards from it | Eri, Xerosic's Machinations, Mega Absol ex, Arbok ex, Banette ex | Right |
| prevent all damage done to my pokemon | Cornerstone Mask Ogerpon ex, Corviknight | Right. Survival Brace is no longer a tag match |
| search my deck for a pokemon | Ultra Ball, Master Ball, Tera Orb, Hilda, Finizen, Bug Catching Set, TM: Evolution, Pidgeot ex, Ciphermaniac's Codebreaking, Reuniclus | **Brilliant Blender missing.** No Crispin or Meowth ex |
| tools that give more hp | none (Tool filter); Hero's Cape first by meaning | Right |
| metal pokemon that take less damage | Empoleon ex | Right |
| basic lightning pokemon ex | filters only: 11 cards, Pikachu ex and Iron Thorns ex among them | Right |
| search my deck for energy | Crispin, Hilda, Janine's Secret Art, Colress's Tenacity, Bug Catching Set, Dedenne, Pidgeot ex, Chi-Yu ex, Ciphermaniac's Codebreaking | **Brilliant Blender missing.** No Ultra Ball |
| find a supporter from my deck | Meowth ex, Pokégear 3.0, Team Rocket's Petrel, Secret Box, Colress's Tenacity, Ciphermaniac's Codebreaking, Pidgeot ex | **Brilliant Blender missing** |
| get pokemon back from the discard pile | Night Stretcher, Lana's Aid, Miriam, Oinkologne | Right. No Superior Energy Retrieval |
| get energy back from the discard pile | Night Stretcher, Lana's Aid, Superior Energy Retrieval, Koraidon ex, Oinkologne | Right |
| get a trainer back from my discard pile | Miracle Headset, Dedenne, Oinkologne | Right |
| punish them for attacking me | Armarouge, Iron Boulder ex | Right |

The cards you flagged in trial 2 now come only as grey padding after the tag matches, never as tag
matches: Empoleon ex, Eiscue ex and Ting-Lu ex for "hurt the attacker", and Boss's Orders and
Empoleon ex for "stop them from retreating". They're there because the meaning-only part of the
search has no cutoff yet.

## Meaning only

For each search, `trial_check` also ranked the cards by meaning alone. That's the semantic path,
with no tags and the same filters. Each card gets a closeness score: 1 is identical meaning; the
scores here range from 0.35 to 0.76. Across the 22 tag searches:

- **The top spots held 56 of 98 real matches (57%).** For a search with 4 real matches, the top 4
  by meaning held on average just over 2 of them.
- **In only 5 of 22 searches did every real match outscore every wrong card.** Those 5 were "take
  extra prize cards", "attach energy from the discard pile", "cure special conditions", "prevent
  all damage done to my pokemon" and "metal pokemon that take less damage".
- **No single cutoff separates them.** Real matches scored 0.41–0.71; wrong cards scored up to 0.67.

Worst cases:

| Search | By meaning alone |
|---|---|
| mill their deck | Eri (0.58), Xerosic's Machinations and Brilliant Blender come first. None of the 5 mill cards is in the top 5; Garganacl and Chi-Yu ex aren't in the top 15 |
| search my deck for a pokemon | Surfer (0.60) is 2nd. 6 of the 11 real matches aren't in the top 15, including Pidgeot ex and TM: Evolution |
| stop the defending pokemon from attacking | Empoleon ex (0.57) ties Eiscue ex; Appletun is 14th |
| get a trainer back from my discard pile | Team Rocket's Petrel (0.67, a deck search) comes first |
| stop my opponent playing item cards | Eri first (0.59); Banette ex is 7th (0.41) |

This trial database holds only 94 vectors, many of them deliberately close calls, so the numbers
aren't the full catalog's. But the full catalog has more near neighbours, not fewer. The decided
design ([ADR-0001 on `tag-filters-decisions`](../docs/proposals/tag-filters-and-confidence-tiers.md))
ranks typed searches by meaning alone, with confidence tiers and a cutoff, and moves tags into
filters the user ticks. These results say meaning alone would have put the wrong cards first in
most of these searches, and a cutoff would have had nowhere clean to go. Worth revisiting before
that design is built. That decision isn't part of v6.

## Parse eval

The parse step, which turns a typed query into filters and tags, was re-run on its 105-query eval
set (`PARSE_VERSION` v13): 3 runs, 316 calls, none failed, **$0.04**. Details are in
[`parse-model-eval-gpt6.md`](parse-model-eval-gpt6.md#after-160-taxonomy-v6-parse_version-v13).

- Filters were 100% exact on standard and hard queries.
- Tag precision was 1.00 on both. Recall was 1.00 on standard queries and 0.95 on hard ones.
- **One query was wrong on all 3 runs.** "ace spec items that get cards back from the discard" got
  no tags: "cards" names no kind, and the parse didn't apply "any card counts" to a query. "find a
  specific card in my deck" got all three search tags every time.
- All four new v6 queries were right on every run. So were the eleven moved to the new tags. For
  example, "search my deck for a supporter" → `trainer-search`, without wrongly adding a Supporter
  filter.

## Cost

- **Tagging.** $0.143 for 94 cards ($0.0015 per card), the same rate as both earlier trials. Tokens:
  - 9,856 input
  - 3,605 cache write
  - 335,265 cache read
  - 18,439 output

  Output per card is 124–350 tokens (median 194).
- **Embedding and the checker's parse.** 94 descriptions plus 24 queries, well under a cent.
- **Full run estimate.** Unchanged: about 3,163 card entities × $0.0015 ≈ **$4.75**.

## Before the full run

- **Fix the two definitions** (needs `PROMPT_VERSION` and `PARSE_VERSION` bumps, and a re-check
  of the affected cards):
  - `multi-target`: say that the Active plus one Benched Pokémon counts.
  - The search tags: say whether discarding the searched card counts (Brilliant Blender).
  - The parse prompt: a query that names no kind of card ("get cards back") gets all three tags
    of its family.
- **Voyage rate limit: still unproven.** As in trial 2, this run embedded only 94 short
  descriptions in one request.
- **Revisit the meaning-only ranking** in the tags-as-filters design, given the
  [results above](#meaning-only). Not a blocker for the full run, which only tags and embeds.

## Results page

A visual version of this write-up shows the tags per card, each search's tag matches with the grey
padding, and the meaning-only ranking side by side. It's linked from
[PR #161](https://github.com/Di-or/ultraball/pull/161).
