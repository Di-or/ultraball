# Fourth trial run: taxonomy v7 on 99 printings (2026-12-06)

The live check of [taxonomy v7](tag-taxonomy-v7.md). It uses the [third trial](trial-3-run.md)'s 99
printings, judged against [`trial-4-sample.json`](trial-4-sample.json): trial 3's expectations moved to
v7, plus two "any card" searches.

**Result: v7 does what it was meant to, after one wording fix found here.**

- **Any card works.** Pidgeot ex, Ciphermaniac's Codebreaking and Brilliant Blender got only
  `any-card-search`; Oinkologne got `any-card-recovery`. No kind-specific searcher picked up an
  any-card tag. Brilliant Blender, trial 3's miss, is now tagged.
- **Banette ex lost `hand-disruption`.** Its rationale: "Poltergeist reveals the opponent's hand, but
  nothing is taken from it, so it is not hand-disruption".
- **Evolving from the deck needed a second wording.** On the first run, Reuniclus and Technical
  Machine: Evolution still got `pokemon-search`. The fix is below; the final run is clean.
- **Searches: 25 of 26 right.** The one miss is Mega Gengar ex, which ranks above a wanted card
  after it was relabelled *ok*. It's a labelling question, not a tagging error (below).
- **The parse eval is clean:** every one of 108 queries right on all 3 runs
  ([details](parse-model-eval-gpt6.md#after-taxonomy-v7-parse_version-v14)).

## What was run

1. A throwaway `pgvector/pgvector:pg16` container on port 55434.
2. `scripts.build_catalog --printings-file research/trial-3-printings.txt`, stamp
   `(TAXONOMY_VERSION, PROMPT_VERSION)` = `(v7, v12)`. The first attempt stopped during ingest on a
   TCGdex `503`; the rerun went through, and nothing had been sent for tagging.
3. `scripts.trial_check --sample research/trial-4-sample.json`. Output is in
   [`trial-4-run-raw.json`](trial-4-run-raw.json).
4. The parse eval, on `PARSE_VERSION` v14.

Steps 1–4 ran twice: once on the first v7 wording, then on a fresh database after the
`pokemon-search` fix. The pass criteria and searches below are from the second run.

## The `pokemon-search` fix

On the first run, Finizen got `evolution-accel` alone, but Reuniclus and Technical Machine: Evolution
also got `pokemon-search`. TM: Evolution's rationale quoted the definition back: "a Pokémon taken from
the deck counts wherever it goes next". The v7 wording still opened with "wherever it goes next: hand
or Bench", and the model read "wherever" as covering the Pokémon it evolves into.

The new wording names the places and says what isn't covered:

> Take a Pokémon from your deck — search for it, or look at the top cards and take it — and put it
> into your hand or onto your Bench. Putting it onto one of your Pokémon to evolve it isn't
> `pokemon-search`; that's `evolution-accel`. An effect that can take any card is `any-card-search`.

Before re-running the trial, the real tagger was run twice on every catalog card that evolves from
the deck (all 12 with "search your deck for a card that evolves from"), plus 9 Pokémon searchers
(Ultra Ball, Nest Ball, Buddy-Buddy Poffin, Tera Orb, Hilda, Bug Catching Set, and three Call for
Family attackers), plus Rare Candy and Ciphermaniac's Codebreaking. Each card went through both
wordings:

| | Evolve-from-deck cards with `pokemon-search` (of 24 calls) | Searchers that lost it (of 18) |
|---|---|---|
| First v7 wording | 5, on 4 cards (TM: Evolution twice; Reuniclus, Eevee and Dwebble once each) | 0 |
| New wording | 0 | 0 |

Every card kept `evolution-accel`. The other five search and recovery definitions keep "wherever it
goes next", which is what they're for: Crispin's Energy goes to the hand and onto a Pokémon. This
stays within `PROMPT_VERSION` v12 and `PARSE_VERSION` v14, which hadn't shipped.

## Pass criteria

| Criterion | Result |
|---|---|
| Runner tags, embeds and indexes every card entity, with no failures | **Pass.** 94 / 94 on the v7 stamp |
| The three `same_entity` groups each come out as one card entity | **Pass** |
| Every printing gets its `expect` tags | **1 miss:** `multi-target` on Ting-Lu ex (below) |
| No printing gets a `not` tag | **Pass.** None (the first run had Reuniclus and TM: Evolution) |
| Searches: every tag match is a real match, none missing, real matches first | **25 / 26.** The miss is Mega Gengar ex's rank |

### What v7 fixed

- **Any card:** as above. The kind-specific searchers (Ultra Ball, Master Ball, Tera Orb, Secret Box,
  Pokégear 3.0, Meowth ex, Team Rocket's Petrel) and recoverers kept only their kind tags.
- **Several kinds still get one tag per kind:** Hilda and Bug Catching Set (`pokemon-search` +
  `energy-search`), Colress's Tenacity (`trainer-search` + `energy-search`), Night Stretcher and
  Lana's Aid (`pokemon-recovery` + `energy-recovery`).
- **Evolving from the deck:** Reuniclus, Finizen and Technical Machine: Evolution got
  `evolution-accel` and no `pokemon-search`.
- **Reveal only:** Banette ex got `item-lock` + `damage-scaling`. The four cards that take cards from
  the hand (Eri, Xerosic's Machinations, Mega Absol ex, Arbok ex) kept `hand-disruption`.

### Misses

- **`multi-target` on Ting-Lu ex `sv02-127`.** The same wobble as trial 3, where three "the Active
  plus one Benched Pokémon" attackers lost it. Here the first run lost it on all three again and the
  second run on Ting-Lu ex alone. v7 didn't touch `multi-target`; trial 3's fix (say that the Active
  plus one Benched Pokémon counts) is still open. Fixed after the trial: see below.

### The `multi-target` fix

Ting-Lu ex's Land Scoop reads "Put 2 damage counters on 1 of your opponent's Benched Pokémon", with
150 printed damage. Nothing in the text names the Active, so the model counted one Pokémon. The
definition now says so outright (`PROMPT_VERSION` v13, `PARSE_VERSION` v16):

> One attack or Ability use can deal damage to, or put damage counters on, more than one of the
> opponent's Pokémon. An attack's printed damage goes to the Active Pokémon, so an attack with
> printed damage that also hits 1 Benched Pokémon hits two Pokémon. Choosing a target several times
> counts too, even if every hit lands on one.

`scripts.enrich_sample` then ran 4 times (Batch API, as the pipeline does) on the three cards that
lost the tag in trials 3 and 4, three single-target snipers, and one two-target attacker:

| Card | Attack | `multi-target` (of 4) |
|---|---|---|
| Ting-Lu ex `sv02-127` | Land Scoop: 150, plus 2 counters on 1 Benched | **4** |
| Mega Starmie ex `me03-021` | Jetting Blow: 120, plus 50 to 1 Benched | **4** |
| Wellspring Mask Ogerpon ex `sv06-064` | Torrential Pump: 100, plus 120 to 1 Benched | **4** |
| Fezandipiti ex `sv06.5-038` | Cruel Arrow: 100 to 1 of the opponent's Pokémon, no printed damage | 0, `bench-reach` kept |
| Tsareena ex `sv04-046` | Icicle Sole: counters on 1 Pokémon | 0, `bench-reach` kept |
| Dusknoir `sv06.5-020` | Cursed Blast: 13 counters on 1 Pokémon | 0, `bench-reach` kept |
| Iron Crown ex `sv05-081` | Twin Shotels: 50 to 2 Pokémon | 4 |

Every other tag was the same on all 4 runs. Ting-Lu ex's rationale now reads "multi-target
(printed damage plus a Benched target)"; Fezandipiti ex's says "it hits only one target, so it is
not multi-target". Cost: about $0.06 for the 28 calls. The parse eval on v16 is clean
([details](parse-model-eval-gpt6.md#active-plus-one-benched-pokémon-is-multi-target-parse_version-v16)).

### Extra tags (not failures)

The same as trial 3: Pecharunt's `counter-placement`, and `effect-prevention` on Festival Grounds and
Bubbly Water Energy. `suggested_new_tag`: `attack-copy` (N's Zoroark ex), `tool-removal` (Megaton
Blower), `stadium-removal` (Mega Hawlucha ex), `hp-boost` (Hero's Cape, a fourth time),
`survive-knockout` (Survival Brace, first run). Brilliant Blender no longer suggests `self-mill`.

## Live searches

Judged as in trial 3 (strict, all formats, per card entity). No query degraded.

| Query | Result |
|---|---|
| Trial 3's 24 searches | 23 right. Brilliant Blender's three misses are gone: it's now *ok* for the kind searches and doesn't tag-match them |
| search my deck for any card | Right: Brilliant Blender, Ciphermaniac's Codebreaking, Pidgeot ex, and nothing else tag-matched |
| get any card back from my discard pile | Right: Oinkologne alone |
| take extra prize cards | **Wrong order.** Briar, Hydreigon ex, **Mega Gengar ex**, Clefable |
| look at their hand and discard cards from it | Right. Banette ex no longer tag-matches |
| search my deck for a pokemon | Right. Pidgeot ex, Ciphermaniac's, TM: Evolution, Reuniclus and Finizen no longer tag-match |

- **Mega Gengar ex.** The meaning-search experiments moved it from *want* to *ok* for "take extra
  prize cards": it only makes the opponent take fewer Prizes. It still carries `prize-manipulation`,
  which covers that, so it's a tag match, and the checker wants every *want* card ranked above every
  *ok* one. It ranks third, above Clefable. Nothing about the tagging changed; the label did. Either
  the label goes back to *want* for the tag search, or the checker lets an *ok* card that carries the
  tag rank anywhere.
- **"find a supporter from my deck" passed only by luck.** On the first run the parse added a
  Supporter filter (`category` Trainer, `trainer_type` Supporter), which hid Meowth ex, Pokégear 3.0
  and Secret Box: the search came back wrong. Asked 6 more times, it added the filter 5 times on v14
  and 5 times on v13, so it isn't new in v7, and trial 3 was lucky too. "search my deck for a
  supporter" never adds it (0 of 6). The parse eval has only the second phrasing.

### Meaning only

As in trial 3, `trial_check` also ranks each search by meaning alone. In 8 of 25 tag searches every
real match outscored every wrong card (trial 3: 5 of 22), and the top spots held 53 of 85 real
matches (62%; trial 3: 57%). The sample's labels moved, so the two aren't strictly comparable. The
[meaning-search experiments](trial-experiments-1.md) cover this path in depth.

## Cost

- **Tagging.** $0.126 for 94 cards on the Batch API ($0.0013 per card). Tokens: 9,856 input,
  3,884 cache write, 361,212 cache read, 18,079 output; output per card 121–326 tokens (median 192).
  The first run cost $0.127.
- **The wording test.** 92 direct (non-batch) calls, about $0.25.
- **Parse eval.** $0.04 per run, two runs.
- **Embedding and the checker's parse.** Under a cent.
- **Total for trial 4:** about $0.59. The full-run estimate stays at about 3,163 card entities ×
  $0.0013–0.0015 ≈ **$4–5**.

## Before the full run

- **`multi-target`:** fixed after the trial ([above](#the-multi-target-fix)).
- **"find a supporter from my deck":** add it to the parse eval, and say in the parse prompt that a
  card kind named as what gets searched for is not a filter.
- **Mega Gengar ex:** pick one of the two options above, so the trial sample and the checker agree.
