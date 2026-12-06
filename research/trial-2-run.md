# Second trial run: 88 new printings (2026-12-01)

> Superseded by the [third trial run](trial-3-run.md) on taxonomy v6, which re-runs these printings
> and judges the searches strictly. The search verdicts below were too generous: they didn't
> separate tag matches from padding.

A second go/no-go before the full catalog run ([#158](https://github.com/Di-or/ultraball/issues/158)),
on cards the [first trial](trial-run.md) never touched. It runs ingest, tagging and embedding end to
end, then 18 live searches on real vectors.

**Recommendation: pass.** Every card got the tags it was expected to get. The one forbidden tag
was a mistake in the expectations, not in the tagging (see [Misses](#misses)). The three merges
held, nothing failed, and every search put its target cards first.

## What was run

1. A throwaway `pgvector/pgvector:pg16` container on port 55432.
2. `scripts.build_catalog --printings-file research/trial-2-printings.txt`, started as a detached
   process outside the agent session, with its output going to a log file. Stamp
   `(TAXONOMY_VERSION, PROMPT_VERSION)` = `(v5, v10)`, so this is the first run of the `recoil`
   wording that came out of the first trial.
3. `scripts.trial_check --sample research/trial-2-sample.json`. Each printing is judged against
   hand-written expectations: the tags it must get (`expect`) and must not get (`not`). Those were
   written from the card's TCGdex text and the rulings in [tag-taxonomy-v5.md](tag-taxonomy-v5.md),
   before the run. Per-printing and per-query output is in [`trial-2-run-raw.json`](trial-2-run-raw.json).

### The sample

- 88 printings (84 card entities). None is in the first trial, and none is a prompt example card.
- Every one of the 30 v5 tags is expected on at least one card. That includes the tags the first
  trial barely exercised: `mill`, `ability-lock`, `item-lock`, `stall`, `counter-damage`,
  `prize-manipulation`, `condition-heal`, `evolution-accel` and `energy-removal`.
- Confusion pairs from the v5 doc:
  - a Pokémon stopping *itself* from attacking (Bloodmoon Ursaluna ex) vs `stall`
  - discarding *your own* deck (Brilliant Blender) vs `mill`
  - "Damage is not an effect" vs `damage-prevention`
  - `counter-damage` vs `counter-placement`
  - coin flips vs `damage-scaling`
  - the two-tag rules
- ACE SPECs, Stadiums, Special Energies, a vanilla Pokémon ex, Mega Evolution ex, and one Basic
  Energy.
- Three merges to check:
  - Ultra Ball `sv01-196` / `me02.5-213` (line breaks differ) / `30th-128` (no English text in
    TCGdex; a catalog override supplies it)
  - Superior Energy Retrieval `sv02-189` / `sv02-277`
  - Roaring Moon ex `sv04-124` / `svp-067`

## Runner output

- **Ingest.** 22 sets. The run was limited to 88 printings and 84 card entities: 88 minus the 4
  printings that merged. No Catalog override is redundant. No TCGdex `503`s this time.
- **Tagging.** One batch of 83 card entities, `msgbatch_01WfNgHUXGVcfR1eJnJzbSXi`. Water Energy
  `sve-003` is Basic Energy, so it was correctly never sent. All 83 came back `completed`, with stop
  reason `end_turn` on every card: no refusals, no `max_tokens` stops, no `failed` or
  `needs_repair`.
- **Embedding.** 83 embedded, 0 left.

## Pass criteria

| Criterion | Result |
|---|---|
| Runner tags, embeds and indexes every sample card entity, with no failures | **Pass.** 83 / 83 tagged and embedded; Water Energy never sent |
| The three `same_entity` groups each come out as one card entity | **Pass.** Including `30th-128`, which joins Ultra Ball through its catalog override |
| Every printing gets its `expect` tags | **Pass.** No printing is missing an expected tag |
| No printing gets a `not` tag | **Pass after review.** One hit (Ting-Lu ex), and the expectation was wrong; see below |
| The 18 live searches return sensible results | **Pass.** See below |

### Misses

- **Ting-Lu ex `sv02-127` got `multi-target`, which the sample said it must not get. The model
  was right.** Land Scoop does 150 damage to the Active *and* puts 2 counters on a Benched
  Pokémon. That is more than one of the opponent's Pokémon in one attack, which is `multi-target`
  by the v5 definition (and the same reading the sample applied to Mega Starmie ex). The sample now
  expects it.
- **Samurott `sv10.5w-023` got an extra `damage-scaling`, also correctly.** Energized Slash does
  50 more for each Energy attached, which the sample had missed. The sample now expects it.

### Extra tags (not failures)

The "Watch" cases in the sample came out as follows:

- **Deck to Pokémon counts as `search`.** Chi-Yu ex, Janine's Secret Art, Reuniclus, Finizen and
  Technical Machine: Evolution all also got `search`. The v5 definition says "to hand or Bench", so
  this goes one step past it. But the model applies it consistently, and it helps "search my deck
  for…" queries. Worth writing into the definition one way or the other.
- **Pecharunt** got `counter-placement` for Toxic Subjugation's extra Poison counters. That's
  defensible.
- **Festival Grounds** and **Bubbly Water Energy** got `effect-prevention` for "can't be affected
  by Special Conditions". That's borderline but reasonable.
- **Survival Brace** got `damage-prevention`. This is the one real stretch. It prevents the Knock
  Out, not the damage, and the model's own rationale says so ("prevents the damage's lethal
  outcome"). It's minor, and it doesn't block the run.

Negatives that held:
- Pikachu ex (vanilla), Bloodmoon Ursaluna ex (not `stall`), Neo Upper Energy and Hero's Cape got
  no tags.
- Brilliant Blender got no `mill` and suggested `self-mill`.
- Mega Kangaskhan ex and Wugtrio got no `damage-scaling` for their coin flips.
- Iron Boulder ex got `counter-damage` without `counter-placement`.

`suggested_new_tag` signals:

| Suggested tag | Card |
|---|---|
| `deck-manipulation` | Ciphermaniac's Codebreaking |
| `attack-copy` | N's Zoroark ex |
| `self-mill` | Brilliant Blender |
| `tool-removal` | Megaton Blower |
| `survive-knockout` | Mega Hawlucha ex |
| `hp-boost` | Hero's Cape (also suggested in the first trial, for Bravery Charm) |

## Live searches

Each query ran twice: as typed (Standard), and over all formats. The table shows the all-formats
top results. `*` means a tag match; the rest came from the semantic leg.
- **No query degraded.** Every one had its semantic leg.
- **No query needed a rate-limit retry.** Voyage didn't return `429` this time.

| Query | Top results (all formats) | Verdict |
|---|---|---|
| stop them from using abilities | Flutter Mane\*, Team Rocket's Watchtower\*, Ting-Lu ex\*, Iron Thorns ex\* | Right |
| mill their deck | Tyranitar\*, Wugtrio\*, Slither Wing\*, Chi-Yu ex\*, Garganacl\* | Right. Brilliant Blender comes 7th, from the semantic leg only (untagged) |
| take extra prize cards | Briar\*, Hydreigon ex\*, Mega Gengar ex\*, Clefable\* | Right. Mega Gengar ex denies Prizes: `prize-manipulation` covers both sides |
| stop the defending pokemon from attacking | Eiscue ex\*, Iron Bundle\*, Appletun\* | Right. Bloodmoon Ursaluna ex is not tagged |
| stop them from retreating | Hydreigon ex\*, Pecharunt\*, Wellspring Mask Ogerpon ex\*, Arbok ex\* | Right |
| discard energy from their active pokemon | Pincurchin\*, Megaton Blower\*, Krookodile\* | Right |
| attach energy from the discard pile | Koraidon ex\* first, then other `acceleration` or `recovery` cards | Right at the top. Cards with only one of the two tags follow |
| cure special conditions | Festival Grounds\*, Bubbly Water Energy\*, Pokémon Center Lady\*, Blissey\*, Tsareena ex\*, Arboliva ex\* | Right |
| evolve right away | Technical Machine: Evolution\*, Spewpa\*, Reuniclus\*, Finizen\* | Right |
| switch my active pokemon | AZ's Tranquility\*, Surfer\*, Scramble Switch\*, Samurott\*, Mega Dragonite ex\*, Jet Energy\*, Kieran\*, Finizen\* | Right. Rescue Board doesn't appear |
| pokemon that hurt the attacker when hit | Armarouge\*, Iron Boulder ex\* | Right. The Pokémon filter parsed |
| stop my opponent playing item cards | Tyranitar\*, Banette ex\* | Right |
| look at their hand and discard cards from it | Xerosic's Machinations\*, Eri\*, Mega Absol ex\*, Banette ex\*, Arbok ex\* | Right |
| prevent all damage done to my pokemon | Cornerstone Mask Ogerpon ex\*, Corviknight\*, Survival Brace\* | Right, except Survival Brace (the stretch above) |
| search my deck for a pokemon | Ultra Ball\* (once), Tera Orb\*, Master Ball\*, … | Right. Three Ultra Ball printings show as one result |
| tools that give more hp | Hero's Cape first | Right, from the semantic leg only. The Tool filter parsed |
| metal pokemon that take less damage | Empoleon ex\* | Right. The Metal filter held |
| basic lightning pokemon ex | 18 cards (11 Standard), e.g. Iron Thorns ex, Pikachu ex, Miraidon ex | Right, filters only. Same-name results are different cards (different attacks), not duplicates |

As in the first trial, the semantic leg pads each list with unrelated cards after the real
matches, because the trial database has only 83 vectors.

## Cost

- **Tagging.** $0.126 for 83 cards ($0.0015 per card), the same per-card rate as the first trial.
  This is the batch's usage priced at the Batch rates in `scripts/enrich_sample.py`. Tokens:
  - 9,013 input
  - 3,064 cache write
  - 251,248 cache read
  - 17,108 output

  Output per card is 123–298 tokens (median 205).
- **Embedding and parse.** 83 short descriptions plus 18 queries, well under a cent.
- **Full run estimate.** Unchanged: about 3,163 card entities × $0.0015 ≈ **$4.75**.

## Before the full run

- **Voyage rate limit: still unproven.** No `429` here, but this run embedded only 83 short
  descriptions in one request. It can't show whether the full run's chunks (up to about 50K
  tokens each) fit the account's limit. Check the account tier, or measure it, before #120.
- **Tighten two definitions, optionally.** Say whether `search` covers deck-to-Pokémon (the model
  already treats it that way), and whether `damage-prevention` excludes "survive at 10 HP"
  effects. Neither blocks the run. Either change is a prompt change, so it would bump
  `PROMPT_VERSION`.
