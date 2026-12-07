# Fifth trial run: 110 new card entities on taxonomy v7 (2026-12-06)

A sanity check on cards no earlier trial has seen, and a re-check of the problems the first four
trials found, each on new cards of the same kind. It runs ingest, tagging and embedding end to end,
then 28 live searches judged strictly. It's also the first full run of the `multi-target` fix that
came after [trial 4](trial-4-run.md) (`PROMPT_VERSION` v13) and of the "find a supporter" parse fix
(`PARSE_VERSION` v15–v16).

**Result: the tagging holds up on new cards. Two tagging misses in 118 printings; every earlier
problem re-checked here stayed fixed except Brilliant Blender's, which came back on a new card.**

- **Every past fix held on new cards:** `multi-target` on "Active plus one Benched" (7 of 7),
  recoil as a cost and on your own Bench, discarding your own Energy isn't recoil, any card,
  evolving from the deck, reveal-only hands, surviving at 10 HP, stopping yourself isn't `stall`,
  your own deck isn't `mill`, coin flips aren't `damage-scaling`. "Find a supporter from my deck"
  no longer adds a Supporter filter.
- **Brilliant Blender's problem is back for a kind tag.** Drilbur searches for Energy and discards
  it, and got no `energy-search`: the definition lists "hand, or attached", and the model reads the
  list as complete. v7 fixed this only for `any-card-search`.
- **Searches: 20 of 28 right.** Four of the eight misses are trial 4's open Mega Gengar ex question
  on four new cards: an *ok* card that carries the tag outranks a wanted one. It needs a decision.
- No failures: 109 / 109 tagged and embedded, and every merge held.

## What was run

1. A throwaway `pgvector/pgvector:pg16` container on port 55435.
2. `scripts.build_catalog --printings-file research/trial-5-printings.txt`, started as a detached
   process with its output going to a log file. Stamp `(TAXONOMY_VERSION, PROMPT_VERSION)` =
   `(v7, v13)`. No TCGdex `503`s this time.
3. `scripts.trial_check --sample research/trial-5-sample.json`. Each printing is judged against
   hand-written expectations from its TCGdex text and the v7 rules, written before the run. Output
   is in [`trial-5-run-raw.json`](trial-5-run-raw.json).

### The sample

- **118 printings, 110 card entities, none tagged before.** Not in trials 1–4 (checked by card
  entity, not just printing), and not a prompt example card.
- **Every v7 tag but one is expected on at least one card.** The exception is `any-card-recovery`:
  its only catalog cards are Stoutland (a prompt example) and Oinkologne (trial 3). The kinds of card
  are running out in places: there are only 12 evolve-from-deck cards in the catalog, and one Pokémon
  that makes the Defending Pokémon unable to attack.
- **About half the sample re-checks a past problem** on new cards (table below). The rest covers
  the remaining tags and the two-tag rules.
- **Seven merges to check:** Feraligatr, Hop's Zacian ex, Meowscarada ex, Team Rocket's Transceiver,
  Jellicent ex, Pikachu ex (two printings each) and Black Belt's Training (three, across three sets).
- **Watch cases** with no expectation, where no rule decides: Repel (a forced switch where the
  opponent picks the new Active), Luxurious Cape (the *opponent* takes an extra Prize), Phantump
  (evolving from hand), Jumpluff (prevents damage on a coin flip).
- **28 searches:** 25 tag searches, one filters-only and two meaning-only.

## Runner output

- **Ingest.** 21 sets, limited to 118 printings and 110 card entities. No Catalog override is
  redundant.
- **Tagging.** One batch of 109 card entities, `msgbatch_015izjnYFzsUe1hNoNMHgiLU`. Basic Lightning
  Energy `sv01-257` was correctly never sent. All 109 came back `completed`, stop reason `end_turn`
  on every card.
- **Embedding.** 109 embedded, 0 left.

## Pass criteria

| Criterion | Result |
|---|---|
| Runner tags, embeds and indexes every card entity, with no failures | **Pass.** 109 / 109 on the v7 / v13 stamp |
| The seven `same_entity` groups each come out as one card entity | **Pass** |
| Every printing gets its `expect` tags | **1 miss:** Drilbur's `energy-search` |
| No printing gets a `not` tag | **1 miss:** Spiky Energy's `counter-placement` |
| Searches: every tag match is a real match, none missing, real matches first | **20 / 28** as labelled before the run; **22 / 28** after the owner's review (below) |

## Past problems, re-checked on new cards

| Problem (where found) | New cards | Result |
|---|---|---|
| Discarding your own Energy got `recoil` (Kyurem, pipeline check) | N's Darmanitan, Thundurus, Greninja ex | **Held.** None got `recoil`. Darmanitan: "a cost to self, not damage to own Pokémon" |
| Counters on your own Pokémon as a cost (Toxtricity vs Gardevoir ex, trial 1; v10) | Feraligatr, Phantump | **Held.** Both `recoil` |
| Damage to your own Bench | Zekrom | **Held.** `recoil`, and no `bench-reach` |
| Moving counters already on your Pokémon isn't `recoil` (v10) | Slowbro, Team Rocket's Orbeetle | **Held** |
| `multi-target` wobbled on "printed damage plus one Benched Pokémon" (trials 3–4; v13 fix) | Lucario ex, Hop's Zacian ex, Pawmot, Jumpluff, Zapdos ex, N's Darmanitan, Cetitan | **Held, 7 of 7.** First full-trial run of the v13 wording |
| One target isn't `multi-target` | Wo-Chien ex, Meowscarada ex, Zangoose | **Held.** Zangoose (hits the gusted Pokémon) got `gust` only |
| Any card vs a kind of card (v7) | Greninja ex, Cofagrigus ex, Toxicroak ex, Eldegoss, Amulet of Hope, Delivery Drone, Slowking ex, Explorer's Guidance | **Held.** All `any-card-search`, none a kind tag |
| Evolving from the deck isn't `pokemon-search` (trial 4; v12 wording) | Indeedee, Salvatore, Vivillon, Grand Tree | **Held.** `evolution-accel` only |
| Revealing a hand isn't `hand-disruption` (v7) | Yanma, Drowzee, Emma, Mr. Mime | **Held** |
| A searched card that's discarded (Brilliant Blender, trial 3) | Drilbur, Explorer's Guidance | **Drilbur missed** (below). Explorer's Guidance got `any-card-search` |
| Your own deck isn't `mill` (Brilliant Blender, trial 2) | Hole-Digging Shovel, Quagsire, Explorer's Guidance | **Held.** Shovel suggested `self-mill` |
| Surviving at 10 HP isn't `damage-prevention` (Survival Brace, trials 2–3) | Pikachu ex | **Held** |
| Stopping yourself isn't `stall` (Bloodmoon Ursaluna ex, trial 2) | Hop's Zacian ex, Cyclizar ex, Iron Leaves ex, Feraligatr | **Held** |
| Coin flips aren't `damage-scaling` (trial 2) | Cetitan | **Held** |
| `retaliation` without `counter-placement` (Iron Boulder ex, trial 2) | Spiky Energy, Iron Jugulis, Lycanroc ex | **1 of 3 missed** (below) |
| Extra Poison counters got `counter-placement` (Pecharunt, trials 2–4) | Toxicroak ex | Not this time: "a Special Condition modifier" |
| "Can't be affected by Special Conditions" got `effect-prevention` (trials 2–4) | Antique Jaw / Cover / Plume Fossil | Not given for that clause on Jaw or Plume Fossil |
| ME-era Special Energy labelled `Normal` (pipeline check) | Magnetic Metal Energy | **Held.** Tagged, and found by "special energy cards" |
| Basic Energy sent for tagging (pipeline check) | Basic Lightning Energy | **Held.** Never sent, and absent from "special energy cards" |
| Reprints split into several card entities (pipeline check) | Seven merge groups | **Held.** Golduck `mep-008` / `me02.5-040` is still split in trial 4's database (wording drift, left to the errata list) |
| "Find a supporter from my deck" added a Supporter filter (trial 4; parse v15) | Call Bell, Team Rocket's Transceiver, Pelipper | **Held.** No filter |
| An *ok* card ranked above a *want* card (Mega Gengar ex, trial 4) | four searches | **Still open.** See below |

## Misses

- **Drilbur `sv05-085` got no tags.** Dig Dig Dig searches the deck for up to 3 Basic Fighting
  Energy and discards them. Its rationale: it "only discards it, not putting it into hand or onto a
  Pokémon, so it does not meet energy-search, which requires the Energy to go to hand or be
  attached." That's Brilliant Blender's trial 3 miss on a kind tag. v7 added "the discard pile" to
  `any-card-search`, but `energy-search` still says "wherever it goes next: hand, or attached to a
  Pokémon", and `pokemon-search` names hand or Bench. Either the kind definitions say the discard pile
  counts too, or the sample decides it doesn't. Self-discarding searchers are rare, but this is the
  wording that decides them.
- **Spiky Energy `sv09-159` got `counter-placement` with `retaliation`.** Iron Jugulis and Lycanroc
  ex, with the same "put damage counters on the Attacking Pokémon", didn't. The `counter-placement`
  definition already says "Punishing the attacker when your Pokémon is hit is `retaliation`", so this
  is a wobble on 1 card in 3 (Iron Boulder ex and Armarouge passed in trials 2–4). Not worth a
  wording change on its own; worth a confusion-pair example if `counter-placement` gets touched
  again.

### Extra tags (not failures)

- **`draw` on Explorer's Guidance** ("adds cards to hand, which meets draw"). Taking cards you looked
  at isn't drawing. It made Explorer's Guidance a wrong tag match for "shuffle both players hands
  and draw new ones" (below).
- **`draw` on Meddling Memo.** The model applied the hand-reset two-tag rule while saying the draw is
  the opponent's. Harmless in the searches here.
- **Watch cases:** Repel got `gust`; Quaquaval ex got `gust` + `switch` (by the "both players
  switch" rule); Luxurious Cape got `prize-manipulation`; Phantump got `evolution-accel`; Jumpluff got
  `damage-prevention`. All defensible.

`suggested_new_tag` signals: `hp-boost` (Cynthia's Power Weight, a fifth time across the trials),
`tool-removal` (Zekrom, Ruffian; Megaton Blower before), `stadium-removal` (Great Tusk ex; Pidgeot ex
and Mega Hawlucha ex before), `self-mill` (Hole-Digging Shovel), `supporter-copy` (Mr. Mime;
`attack-copy` for N's Zoroark ex before).

## Live searches

Judged as in trials 3–4: strict, all formats, per card entity. No query degraded, and none needed
a rate-limit retry.

| Query | Tag matches (all formats) | Verdict |
|---|---|---|
| attackers that hurt themselves | Feraligatr, Great Tusk ex, Zekrom, Skeledirge, Phantump | Right. No Darmanitan, Thundurus, Greninja ex, Slowbro or Orbeetle |
| hit their active and a benched pokemon at the same time | the 10 `multi-target` cards, then Wo-Chien ex and Meowscarada ex | Right |
| damage their benched pokemon | the 12 `bench-reach` cards | Right. No Zekrom, Zangoose or Polteageist |
| search my deck for any card | the 8 any-card searchers | Right |
| find a supporter from my deck | Team Rocket's Transceiver, Call Bell, Pelipper, Boxed Order, Drayton | Right. No Supporter filter |
| search my deck for a pokemon | Dusk Ball, Perrin, Precious Trolley, Drayton, Fighting Gong | Right. No evolve-from-deck card |
| evolve straight from the deck | **Phantump**, Salvatore, Grand Tree, Vivillon, Indeedee | **Order.** Phantump (*ok*) first |
| search my deck for energy | Waitress, Fighting Gong, Firebreather, Thundurus, Cyclizar ex, Growlithe | **Drilbur missing** (tagging miss) |
| attach energy from the discard pile | Philippe, Powerglass, **Waitress, Energy Recycler**, Skeledirge, … | **Order.** Two half matches above Skeledirge |
| get a trainer back from my discard pile | Pelipper, Polteageist, Phione | Right |
| get pokemon back from the discard pile | Tarragon | Right |
| look at their hand and discard cards from it | Hand Trimmer, Energy Swatter, N's Purrloin, Meddling Memo, Harlequin, Rotom, Lucian | Right. No reveal-only card |
| shuffle both players hands and draw new ones | Harlequin, Lucian, then 11 half matches | Right after review. Explorer's Guidance is a half match through `draw`, which the owner accepts |
| stop my opponent playing item cards | Jellicent ex, Venomoth | Right |
| turn off their abilities | Gastrodon | Right |
| stop the defending pokemon from attacking | Oinkologne | Right. None of the four that stop themselves |
| stop them from retreating | Roxie's Performance, Espathra | Right |
| drag up one of their benched pokemon | **Repel**, Team Rocket's Giovanni, Lisia's Appeal, Zangoose, Quaquaval ex | **Order.** Repel (*ok*) first |
| switch my active pokemon | Team Rocket's Giovanni, Iron Leaves ex, Surfing Beach, Quaquaval ex | Right |
| pokemon that hurt the attacker when hit | Iron Jugulis, Lycanroc ex | Right after review. The parse's Pokémon filter is correct: the query asks for Pokémon, and Spiky Energy is an Energy card |
| prevent all damage done to my pokemon | Acerola's Mischief, **Jumpluff**, Antique Plume Fossil | **Order.** Jumpluff (*ok*) above the Plume Fossil |
| take less damage from attacks | Jasmine's Gaze, Sacred Charm, Antique Jaw Fossil | Right |
| take extra prize cards | **Luxurious Cape**, Togekiss, Lillie's Pearl, Shedinja | **Order.** Mega Gengar ex's case again |
| move energy from their active to their bench | Mismagius, then 4 half matches | Right |
| mill their deck | Hydreigon ex, Coalossal | Right. No Shovel, Quagsire, Explorer's Guidance or Drilbur |
| special energy cards | filters only: Boomerang, Bubbly Water, Enriching, Growing Grass, Ignition, … | Right. Magnetic Metal included, no Basic Energy |
| tools that give more hp | Cynthia's Power Weight, Luxurious Cape first by meaning | Right |
| attackers that do more damage the more heads they flip | Cetitan first by meaning | Right |

### The eight misses, by cause

- **An *ok* card with the tag outranks a wanted one (4):** "evolve straight from the deck",
  "drag up one of their benched pokemon", "prevent all damage done to my pokemon", "take extra prize
  cards". Every one is a card that carries the tag but only half-does what was asked. Among cards
  with the same tag the order comes from meaning alone, which can't tell "exactly" from "partly"
  ([meaning-search experiments](trial-experiments-1.md)). This is trial 4's Mega Gengar ex question,
  now on four searches, so it isn't one odd label. **Decide it:** either the checker lets an *ok* card
  that carries the tag rank anywhere among the tag matches (the tags can't do better), or this is a
  ranking problem for the effect judge in the tags-as-filters design.
- **Half matches above a full match (1):** "attach energy from the discard pile". The search merges
  the tag ranking and the meaning ranking (RRF), so two one-tag cards that read closer to the query
  beat Skeledirge, which carries both tags but also hurts itself. In trial 3 the same query happened
  to put the two-tag card first.
- **Tagging (2):** Drilbur (missing `energy-search`), Explorer's Guidance (extra `draw`).
- **Parse or label (1):** Spiky Energy filtered out by the Pokémon filter.

### After the run: the owner's review (2026-12-06)

- **A search that discards the found card counts for the kind tags.** Drilbur should get
  `energy-search`. The `pokemon-search`, `energy-search` and `trainer-search` definitions need "or the
  discard pile" (a `PROMPT_VERSION` bump).
- **`draw` on Explorer's Guidance is fair.** Taking 2 of the top 6 is drawing in effect. Its search
  moves to *right*, with Explorer's Guidance as a half match.
- **The Pokémon filter on "pokemon that hurt the attacker when hit" is right.** The query asks
  for Pokémon; Spiky Energy is out of that search's *want* list. Its search moves to *right*.
- **The release date leaks into the ranking.** Equal-overlap tag matches are meant to share a
  rank (the `_tag_match_order` docstring says so), but `row_number()` numbers them newest first, and
  RRF reads that number. Phantump is the newest `evolution-accel` card, so its tag rank is 1. Meaning
  puts it third, behind Salvatore and Grand Tree, and the merge puts it first. In "attach energy
  from the discard pile" Skeledirge (2023) has tag rank 3 of the three two-tag cards; Waitress and
  Energy Recycler beat it by under 0.001 in RRF score. With `K = 60`, carrying both tags instead of
  one is worth about as much as one or two places in meaning order.
- **Fixed after the review:**
  - Ranking: the merge now orders by how many query tags a card carries first, then by RRF.
    Cards with the same count share one tag rank, so meaning orders them.
  - Wording (`PROMPT_VERSION` v14, `PARSE_VERSION` v17): the kind search tags take "the discard
    pile" as a destination. `counter-placement` says counters on the attacker because your Pokémon
    was hit are `retaliation` only.
  - **Re-tag check (v14, live, 3 runs each, about $0.20):** Drilbur got `energy-search` 3 of 3, and
    Spiky Energy got `retaliation` only, 3 of 3. Unchanged, also 3 of 3: Iron Jugulis, Lycanroc ex and
    Iron Boulder ex `retaliation` only, Armarouge `retaliation` + `special-condition`. Brilliant
    Blender `any-card-search` only. Hole-Digging Shovel nothing. Waitress `energy-search` +
    `acceleration`. `counter-placement` kept on Meowscarada ex, Polteageist, Ting-Lu ex (with
    `multi-target`) and Pecharunt (its old poison-counter case, still there). Explorer's Guidance got
    `draw` in only 1 of 3 runs. The owner expects `draw` every time.
  - **Top-of-deck two-tag rule (added to v14 after that):** "You look at a number of cards from
    the top of your deck and choose some of them, of any card type, to put into your hand" carries
    `any-card-search` + `draw` (the owner's wording). Only the rule, with no wider instruction, to see
    whether it works alone. A live re-tag, 3 runs each, about $0.15:
    - Both tags in 3 of 3 runs: Explorer's Guidance, Rika, Hassel, Drakloak and Greedent ex.
    - Morpeko got both in only 1 of 3. Its text, "Discard the top 3 cards of your deck and put
      1 of them into your hand", never says "look at", so the rule's wording doesn't reach it.
    - Tinkatink got `draw` only, 3 of 3. It looks at just the top card, so there's nothing to
      choose between.
    - Never gained `draw` (the controls): Pokégear 3.0, Great Ball, Bill's Transfer and Drayton
      (they name a card kind), and Cassiopeia (it searches the whole deck).
  - **Widened to "look at or discard"** for Morpeko. Only 1 of the 20 catalog cards that discard
    from the top of your own deck puts one into your hand (Morpeko). Re-tagged 15 cards, 3 runs
    each, about $0.20:
    - Morpeko got both tags in 3 of 3 runs.
    - The self-discard cards gained nothing: Hole-Digging Shovel, Slowking, Ninetales, Great Tusk
      ex and Haxorus got no tags; Quagsire got `damage-scaling`; Mega Abomasnow ex got
      `damage-scaling` + `damage-reduction` (from its other attack).
    - Explorer's Guidance, Rika and Drakloak still got both tags, 3 of 3. Pokégear 3.0, Great Ball
      and Cassiopeia were unchanged.
    - Tinkatink (looks at only the top card) now got `any-card-search` + `draw` in 2 of 3 runs, after
      `draw` only in 3 of 3 before. `draw` held every time. The `any-card-search` definition ("look at
      the top cards and take it", no kind named) does literally fit it, so this is a borderline card
      that wobbles more than a regression. Three runs can't tell whether the wording caused it.
  - **Search re-check on trial 5's data** (the new merge on the v13 tags, so Drilbur still has no
    tag there):
    - Fixed: Skeledirge third, behind the other two-tag cards and above Waitress and Energy
      Recycler; Phantump third, behind Salvatore and Grand Tree.
    - Repel still first for "drag up one of their benched pokemon".
    - Got worse: Jumpluff moved up to first for "prevent all damage done to my pokemon". Its tag
      rank no longer loses to Acerola's Mischief's newer release date, and meaning puts it above both.
    - "take extra prize cards" now puts Togekiss first, then Luxurious Cape. The parse cache
      was reset by `PARSE_VERSION` v17, and the new rewrite of the query reads closer to Togekiss.
  - Condition: tag-first ranking pushes a card with a missing tag below every card that has it. The
    owner wants one in-depth, preferably human, review of the tags before relying on that. Later, not
    before the next trial.
- **`prize-manipulation` is small.** In the whole catalog about 9 card entities take extra Prizes
  (Iron Hands ex, Clefable, Briar, Togekiss, Hydreigon ex, Ribombee, Chansey, Unown, Anthea &
  Concordia). About 8 deny them (Mega Gengar ex, Lillie's Pearl, Legacy Energy, Froslass ex,
  Munkidori ex, Shedinja, Glimmora, Snorlax Doll). One hands the opponent an extra Prize as a drawback
  (Luxurious Cape). Many more cards only check the Prize count, and none of those carry the tag.
- **Clearer prize queries, on trial 5's four prize cards:**

  | Query | Order (merged) | Order (meaning alone) |
  |---|---|---|
  | take extra prize cards | Cape, Togekiss, Pearl, Shedinja | Cape, Pearl, Lacey, Togekiss |
  | cards that let me take more prize cards when I knock out a pokemon | Togekiss, Cape, Shedinja, Pearl | Togekiss, Cape, Pearl, Shedinja |
  | my attacks take an extra prize card when they knock out | Togekiss, Cape, Shedinja, Pearl | Togekiss, Cape, Pearl, Shedinja |
  | make my opponent take fewer prize cards | Pearl, Cape, Shedinja, Togekiss | Acerola's Mischief, Pearl, Lacey, … |
  | when my pokemon is knocked out my opponent takes fewer prizes | Togekiss, Pearl, Shedinja, Cape | Pearl, Togekiss, Shedinja, Cape |

  Saying who takes the Prize puts the right kind of card first among the prize cards in all four
  reworded queries (by meaning alone). Below first place the two kinds still mix: Luxurious Cape is
  second for both "take more" queries, and Togekiss (takes more) is second for "my opponent takes
  fewer prizes", above Shedinja (denies). Meaning hears "Prize card" and "Knocked Out" much louder
  than who gets the Prize. Four cards is a thin test. (Merged orders were run before the ranking
  fix.)

### Meaning only

In 4 of 25 tag searches every real match outscored every wrong card (trials 3 and 4: 5 of 22, 8 of
25), and the top spots held 52 of 95 real matches (55%; trials 3 and 4: 57%, 62%). Same picture:
meaning alone finds the area but not the order.

## Cost

- **Tagging.** $0.165 for 109 cards ($0.0015 per card). Tokens: 10,668 input, 3,939 cache write,
  425,412 cache read, 20,740 output; output per card 115–305 tokens (median 185).
- **Embedding and the checker's parse.** Under a cent.
- **Full-run estimate:** unchanged, about 3,163 card entities × $0.0015 ≈ **$4.75**.

## Before the full run

- **Decide the *ok*-above-*want* question** (above). Phantump's case was the release-date bug, now
  fixed. Repel and Jumpluff (weaker versions of the asked effect) and the prize cards (which way the
  Prize goes) remain.
- ~~**Search into the discard pile** for the kind tags~~: done in `PROMPT_VERSION` v14 (owner: it
  counts).
- **Voyage rate limit: still unproven.** Like trials 2–4, this run embedded about 110 descriptions in
  one request. The full run's ~3,163 is the real test.
- **An in-depth (preferably human) review of the tags**, once, before relying on tag-first ranking.
  The owner's call; not urgent.
- Not blocking: the recurring `hp-boost`, `tool-removal` and `stadium-removal` suggestions, now seen
  on several cards each.
