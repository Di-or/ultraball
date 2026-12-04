# Functional-Tag Taxonomy — v6

> v5 ([`tag-taxonomy-v5.md`](tag-taxonomy-v5.md)) with `search` and `recovery` each split three
> ways by the kind of card taken (Pokémon, Energy, Trainer), `counter-damage` renamed
> `retaliation`, two new two-tag rules, and `damage-prevention` narrowed. These came out of the
> [second trial run](trial-2-run.md). See [What changed from v5](#what-changed-from-v5).
> v1–v4 are [`tag-taxonomy-v1.md`](tag-taxonomy-v1.md), [`tag-taxonomy-v2.md`](tag-taxonomy-v2.md),
> [`tag-taxonomy-v3.md`](tag-taxonomy-v3.md) and [`tag-taxonomy-v4.md`](tag-taxonomy-v4.md).

The curated, enum-constrained vocabulary of **what a card does**. The offline enrichment pass
tags every card *from this list only*; the query rewriter reuses the same words, so a search for
"acceleration" aligns with cards tagged `acceleration`. This is the backbone of the
conceptual-search differentiator.

Bootstrapped **propose → cluster → curate** from recurring Standard-format mechanics.
**34 tags across 7 families.**

## Vocabulary contracts

1. **Multi-label.** A card carries *every* tag that applies (`["draw", "pokemon-search"]` is normal).
2. **Enum-constrained.** The enricher picks only from this list — constrained decoding guarantees
   it cannot invent a tag.
3. **Effects, not attributes.** HP, stage, Pokémon type, supertype (Item/Supporter/Stadium/Tool),
   EX/ex/V status and printed Retreat Cost stay as DB columns the hard **filter gate** reads. The
   taxonomy never re-encodes them. *(Q1)* The kind of card a search or recovery effect *takes* is
   different: it describes the effect, not the card carrying it, so it is part of the tag.
4. **`suggested_new_tag` escape hatch.** When a card's effect fits nothing, the pass emits a
   free-text `suggested_new_tag`. It never enters the live enum — it feeds a review queue that
   grows later versions (ties to the fall-through-logging story).
5. **Versioned.** Each card stores the `taxonomy_version` it was tagged under. A version bump
   re-tags only affected cards — idempotent, incremental, resumable.

## Locked design decisions (Q1–Q6)

| # | Decision | Resolution |
|---|----------|------------|
| Q1 | Effects vs. attributes | **Effects only.** No structural attribute enters the enum; those are filter-gate DB fields. |
| Q2 | Quantitative "power" tags | **Excluded.** No `high-damage`/`OHKO`. Raw damage → numeric field + semantic search; the vocabulary stays qualitative. `damage-boost` is qualitative too: it says an effect adds damage, not how much. |
| Q3 | `gust` vs. `switch` | **Split.** They target opposite sides — `gust` drags the opponent's Bench up; `switch` swaps your own Active out. An effect that does both carries both. |
| Q4 | Enum shape | **Flat.** The model emits a flat list of slugs. The 7 families are **documentation only** — no `category` field is stored. Revisit only if the UI wants family grouping. |
| Q5 | Card-type coverage | **One unified list** across all supertypes (Pokémon / Trainer / Energy). |
| Q6 | Tag count | **Ship 27** (34 since v6). Every tag maps to a real, queryable archetype; `suggested_new_tag` grows the rest from real data. v2 added `counter-placement`; v3 added `retreat-reduction`; v4 swapped `snipe`/`spread` for `bench-reach`/`multi-target`; v5 added `effect-prevention`, `damage-boost` and `energy-movement` and folded the Energy tags into `search` and `recovery`; v6 splits `search` and `recovery` by the kind of card taken. |

## What changed from v5

The tag count goes from 30 to 34. No tag outside the table changed.

| Change | Tags | Count |
|---|---|---|
| Split | `search` → `pokemon-search` + `energy-search` + `trainer-search` | +2 |
| Split | `recovery` → `pokemon-recovery` + `energy-recovery` + `trainer-recovery` | +2 |
| Rename | `counter-damage` → `retaliation` (same meaning) | 0 |
| Narrow | `damage-prevention` (surviving a Knock Out isn't preventing damage) | 0 |
| Two-tag rules | Energy attached from your deck; evolving from your deck; Energy attached from your discard pile now names `energy-recovery` | 0 |

The [second trial run](trial-2-run.md) found:

- **"Search my deck for a Pokémon" returned Crispin and Meowth ex as tag matches.** Both carry
  `search`, but Crispin fetches Energy and Meowth ex fetches a Supporter. One `search` tag covered
  three different jobs in a deck, so it can't answer "find a Pokémon". The same holds for
  `recovery`: in the [first trial](trial-run.md), "get pokemon back from the discard pile" also
  returned cards that only recover Energy.
- **Deck-to-Pokémon wasn't covered.** v5's `search` said "to hand or Bench", yet the model tagged
  Chi-Yu ex, Janine's Secret Art, Reuniclus, Finizen and Technical Machine: Evolution `search` for
  attaching or evolving straight from the deck, consistently.
- **Survival Brace got `damage-prevention`.** It leaves the Pokémon with 10 HP, so it stops the
  Knock Out, not the damage.
- **"Pokémon that hurt the attacker when hit" returned Armarouge.** Scorching Armor Burns the
  attacker, which v5 decision 10 deliberately counts. The behaviour is right; the name
  `counter-damage` reads as damage only.

Decisions:

1. **Split by the kind of card taken, not by where it goes.** A search tag means the card takes
   that kind of card from your deck. What happens next (to the hand, onto the Bench, attached,
   evolving a Pokémon, back on top of the deck) never changes the tag. Recovery is the same, from
   your discard pile. This is why v5's overlap problem doesn't come back: v4's `search` and
   `energy-search` overlapped because `search` already covered Energy. These three don't share a
   card kind.
2. **"Look at the top cards and take one" counts as search** (Bug Catching Set). Taking cards from
   your Prize cards does not; the rule is about your deck.
3. **Several kinds carry one tag each.** Hilda (an Evolution Pokémon and an Energy) carries
   `pokemon-search` + `energy-search`; Arven (an Item and a Tool) carries `trainer-search`.
4. **"Any card" carries all three.** Pidgeot ex's Quick Search, Ciphermaniac's Codebreaking, or
   Oinkologne's Finest Selection (any cards back from the discard pile). It can really fetch any
   kind, so each filter should show it. Brilliant Blender searches for any 5 cards and discards
   them; since where a card goes doesn't matter, it carries all three search tags too.
5. **`trainer-search` and `trainer-recovery` don't split further** into Supporter, Item, Tool and
   Stadium. Too few cards per sub-type to make each a useful filter; the supertype filter and the
   semantic leg narrow further.
6. **Two new two-tag rules.** Attaching Energy from your deck carries `acceleration` +
   `energy-search` (Crispin, Chi-Yu ex). Evolving a Pokémon with a card from your deck carries
   `evolution-accel` + `pokemon-search` (Technical Machine: Evolution, Finizen). Attaching Energy
   from your discard pile stays a pair, now `acceleration` + `energy-recovery`.
7. **`counter-damage` is renamed `retaliation`, meaning unchanged.** Any punishment of the attacker
   when your Pokémon is hit: damage, counters, a Knock Out, a Special Condition, losing Energy. The
   effect's own tag is still added (Armarouge: `retaliation` + `special-condition`).
8. **`damage-prevention` excludes surviving a Knock Out.** Survival Brace and "left with 10 HP"
   effects go untagged; the normalized description still says it, so the semantic leg finds
   them. No new tag (the trial's `survive-knockout` suggestion stays in the review queue).
9. **No other new tags.** The trials' `suggested_new_tag` signals (`hp-boost`, `tool-removal`,
   `self-mill`, `attack-copy`, `deck-manipulation`, `survive-knockout`) stay in the review queue.
   Typed search finds those cards by meaning.
10. **Examples.** Each new tag gets a Trainer and a Pokémon example, each carrying only its own
    tag: Kirlia, Bruxish, Arven, Paldean Wooper, Sacred Ash, Golduck, Shroodle and Tinkatink join
    the four v5 examples (Nest Ball, Earthen Vessel, Energy Retrieval, Pal Pad). None is a trial
    card.
11. **Re-tag scope.** The bump re-queues every card (CONTEXT.md: Enrichment identity). The full
    catalog run ([#120](https://github.com/Di-or/ultraball/issues/120)) hasn't happened, so that
    costs nothing extra.

**Prompts.** Both prompts render the glossary and the two-tag table from
`app/enrichment/taxonomy.py`, so they pick up v6 on their own (`PROMPT_VERSION` v11,
`PARSE_VERSION` v13). The parse prompt's hand-written example "hurt them back when they hit me"
now names `retaliation`, and "search my deck for a pokemon" joins the examples of a Pokémon the
effect acts on, which isn't the card's category.

**Live check.** See the [third trial run](trial-3-run.md).

## The tags

Families organize this document for humans; they are **not** stored (Q4). Each definition is the
one-liner the enricher and the query-rewriter share. Definitions and examples are mirrored in
`app/enrichment/taxonomy.py` (`TAG_DEFINITIONS`, `TAG_EXAMPLES`), and a test keeps the two in step.
Examples are real Scarlet & Violet–Mega Evolution cards cited by TCGdex id, checked against their
card text; none come from the gold or hero set or the trial samples. Each example carries only the
tag it illustrates, across all of its attacks and Abilities, so the effect is shown in isolation.
The exception is `bench-reach`, `multi-target` and `counter-placement`, whose examples name the
others of the three they also carry (see [`tag-taxonomy-v4.md`](tag-taxonomy-v4.md#what-changed-from-v3)).

### 1 · Card advantage (resources)

| tag | definition | example |
|-----|------------|---------|
| `draw` | Draw cards from your deck, including discarding or shuffling your hand away and drawing a new one. | Dudunsparce (`sv05-129`), Carmine (`sv06-145`) |
| `pokemon-search` | Take a Pokémon from your deck — search for it, or look at the top cards and take it — wherever it goes next: hand, Bench, or evolving a Pokémon. An effect that can take any card counts. | Nest Ball (`sv01-181`), Kirlia (`me01-059`) |
| `energy-search` | Take an Energy card from your deck — search for it, or look at the top cards and take it — wherever it goes next: hand, or attached to a Pokémon. An effect that can take any card counts. | Earthen Vessel (`sv04-163`), Bruxish (`sv01-051`) |
| `trainer-search` | Take a Trainer card (Item, Pokémon Tool, Supporter or Stadium) from your deck — search for it, or look at the top cards and take it — wherever it goes next. An effect that can take any card counts. | Arven (`sv01-166`), Paldean Wooper (`sv02-128`) |
| `pokemon-recovery` | Take a Pokémon from your discard pile, wherever it goes next: hand, deck, or Bench. An effect that can take any card counts. | Sacred Ash (`sv10-168`), Golduck (`sv03.5-055`) |
| `energy-recovery` | Take an Energy card from your discard pile, wherever it goes next: hand, deck, or attached to a Pokémon. An effect that can take any card counts. | Energy Retrieval (`sv01-171`), Shroodle (`sv02-144`) |
| `trainer-recovery` | Take a Trainer card (Item, Pokémon Tool, Supporter or Stadium) from your discard pile, wherever it goes next. An effect that can take any card counts. | Pal Pad (`sv01-182`), Tinkatink (`sv02-101`) |

**Confusion pairs.** `draw` takes cards off the top of your deck unseen; the search tags pick a
card of a given kind out of it, whether from the whole deck or from the top few cards you look
at. A search or recovery tag names the kind of card *taken*, never where it goes: Crispin (Energy
to hand and attached) is `energy-search` (+ `acceleration`), Nest Ball (Pokémon to Bench) is
`pokemon-search`. An effect that takes several kinds carries one tag per kind; one that can take
any card carries all three. An effect where both players shuffle their hands away and draw (Judge,
Iono) carries `draw` + `hand-disruption`; one that resets only your own hand (Lillie's
Determination, Carmine) is `draw`.

### 2 · Energy

| tag | definition | example |
|-----|------------|---------|
| `acceleration` | Attach Energy beyond your one normal manual attachment per turn. | Baxcalibur (`sv02-060`), Barbaracle (`me03-043`) |
| `energy-movement` | Move Energy from one Pokémon to another, on either player's side. | Poppy (`sv03-193`), Dewgong (`me03-019`) |
| `energy-removal` | The *opponent's* Pokémon loses Energy: discard it, or move it off. | Enhanced Hammer (`sv06-148`), Crushing Hammer (`sv01-168`) |

**Confusion pairs.** `energy-movement`, `energy-removal` and `acceleration` all change where Energy
sits. Moving Energy between Pokémon is not attaching beyond the one per turn, so it is
`energy-movement`, not `acceleration`; attaching from your hand, deck or discard is `acceleration`,
plus `energy-search` from the deck or `energy-recovery` from the discard. Moving your own Energy is
`energy-movement` alone. Moving the opponent's Energy off their Active Pokémon carries
`energy-movement` + `energy-removal`, since their Pokémon loses it. Discarding the opponent's Energy
is `energy-removal` alone, and discarding your own goes untagged.

### 3 · Offense — damage shaping

| tag | definition | example |
|-----|------------|---------|
| `bench-reach` | An attack or Ability can deal damage to, or put damage counters on, one or more of the opponent's *Benched* Pokémon. | Golbat (`sv03.5-042`), Elekid (`sv04-059`) |
| `multi-target` | One attack or Ability use can deal damage to, or put damage counters on, more than one of the opponent's Pokémon (choosing a target several times counts, even if every hit lands on one). | Lapras (`sv03-045`, also `bench-reach`), Regice (`sv09-042`, also `bench-reach`) |
| `damage-scaling` | Attack damage grows with a game-state count — Energy attached, damage counters, cards discarded. Coin flips aren't a game-state count. | Chandelure (`sv03-038`), Drampa (`sv03-161`) |
| `damage-boost` | Make attacks do a fixed amount more damage — from a Tool, Ability, Stadium, Item, Supporter or Energy, or an attack's own conditional bonus ("does 100 more damage if…"). A per-count increase is `damage-scaling`. | Vitality Band (`sv01-197`), Greedent (`sv01-152`) |
| `recoil` | An attack or Ability does damage to, puts damage counters on (even as a cost), or Knocks Out *your own* Pokémon. Moving damage counters already on your Pokémon doesn't count. | Primeape (`sv01-108`), Magneton (`sv01-064`) |
| `counter-placement` | Put damage counters directly on the opponent's Pokémon rather than dealing damage, so Weakness, Resistance and damage-reduction don't apply. Punishing the attacker when your Pokémon is hit is `retaliation`. | Drifblim (`sv01-090`, also `bench-reach`, `multi-target`), Iron Valiant ex (`sv04-089`, also `bench-reach`) |

**Confusion pairs.** `bench-reach`, `multi-target` and `counter-placement` each answer one
question, and a card carries every one that applies. `bench-reach` is about *where*: the effect can
land on a Benched Pokémon, by damage or by counters. `multi-target` is about *how many*: one use
can hit more than one of the opponent's Pokémon. `counter-placement` is about *how*: counters
instead of damage, so it gets past Weakness, Resistance, damage-reduction and damage prevention.
Dragapult ex's Phantom Dive (damage to the Active, counters spread over the Bench) carries all
three; Golbat's Skill Dive (40 damage to 1 of the opponent's Pokémon) carries only `bench-reach`.
`retaliation` is hitting back when your Pokémon is hit, and never one of these three. Dragging a
Benched Pokémon up before hitting it is `gust`, not `bench-reach`: the hit lands on the new Active.

`damage-scaling` and `damage-boost` both add damage. `damage-scaling` grows with a count ("50 more
damage for each Energy attached", Chandelure); `damage-boost` is a fixed extra amount, on a
condition or not (Vitality Band's 10 more; Greedent's "80 more damage" if it has a Tool attached).
`recoil` is only your own Pokémon taking damage or being Knocked Out (Primeape's Raging Punch,
Magneton's Explosion, Dusclops's Cursed Blast); discarding your own Energy is not `recoil`.

### 4 · Disruption — control

| tag | definition | example |
|-----|------------|---------|
| `hand-disruption` | Shrink, shuffle away, or force a reveal of the opponent's hand. | Grabber (`sv03.5-162`), Krokorok (`sv10.5b-058`) |
| `mill` | Make the opponent discard cards from their deck (deck-out pressure). | Zweilous (`sv08-118`) |
| `ability-lock` | Turn off the opponent's Abilities. | Klefki (`sv01-096`) |
| `item-lock` | Prevent the opponent from playing Item cards. | Budew (`sv08.5-004`) |
| `special-condition` | Inflict Asleep, Burned, Confused, Paralyzed, or Poisoned. | Toedscool (`sv01-025`) |
| `movement-lock` | Prevent the opponent from retreating or switching. | Tarountula (`sv02-016`), Corvisquire (`sv02-165`) |

### 5 · Tempo & positioning

| tag | definition | example |
|-----|------------|---------|
| `gust` | Force the opponent to switch — drag a Benched Pokémon into the Active spot. | Pokémon Catcher (`sv01-187`), Gloom (`sv03-002`) |
| `switch` | Switch your Active Pokémon with one of your Benched Pokémon. Not retreating, so it works even when retreat is blocked. | Switch (`sv01-194`), Magnemite (`sv01-063`) |
| `retreat-reduction` | Reduce or remove your Pokémon's Retreat Cost. | Big Air Balloon (`sv03.5-155`), Toedscruel (`sv09-089`) |
| `evolution-accel` | Evolve faster or skip an evolution step / turn-in-play rule. | Rare Candy (`sv01-191`), Scatterbug (`sv01-008`) |

**Confusion pairs.** `switch`, `retreat-reduction` and `movement-lock` all touch getting a Pokémon
out of the Active Spot, but they are three different effects. `switch` swaps your Active with a
Benched Pokémon without retreating, so it ignores Retreat Cost and works even when retreat is
blocked. `retreat-reduction` makes your own normal retreat cheaper or free, which does nothing if
retreating is blocked. `movement-lock` is the opponent-facing effect that stops retreating or
switching. Many locks only block retreating (Tarountula's Bind Down: "the Defending Pokémon can't
retreat"), and `switch` gets around those, while `retreat-reduction` doesn't. A Pokémon with a
printed Retreat Cost of 0 carries none of the three; that is the `retreat` filter. Effects where
both players switch carry `gust` + `switch`. Evolving with a card from your deck carries
`evolution-accel` + `pokemon-search`; Rare Candy (from your hand) is `evolution-accel` alone.

### 6 · Defense & survivability

| tag | definition | example |
|-----|------------|---------|
| `healing` | Remove damage counters from your Pokémon. | Potion (`sv01-188`), Cook (`sv06-147`) |
| `condition-heal` | Remove Special Conditions from your Pokémon. | Ancient Booster Energy Capsule (`sv04-159`), Therapeutic Energy (`sv02-193`) |
| `damage-reduction` | Reduce the damage your Pokémon take from the opponent's attacks. | Rock Chestplate (`sv01-192`), Stonjourner (`sv01-121`) |
| `damage-prevention` | Prevent the damage the opponent's attacks do to your Pokémon, under a condition (a Benched Pokémon, next turn). Surviving a hit that would Knock Out your Pokémon (left with 10 HP) isn't preventing damage. | Shaymin (`sv10-010`), Glimmet (`sv03-121`) |
| `effect-prevention` | Prevent the effects of the opponent's attacks or Abilities on your Pokémon, including damage counters they place. | Mist Energy (`sv05-161`), Kakuna (`sv03.5-014`) |
| `retaliation` | When your Pokémon is hit by an attack, punish the Attacking Pokémon — damage, damage counters, a Knock Out, or another effect such as a Special Condition or losing Energy, which carries its own tag too. | Rocky Helmet (`sv01-193`), Cacturne (`sv01-006`) |

**Confusion pairs.** `damage-prevention`, `effect-prevention` and `counter-placement`: damage
counters get past damage prevention but not effect prevention. Shaymin's Flower Curtain stops
attack damage to the Bench, but not Dragapult ex's counters; an effect-prevention Ability that
covers the Bench stops both the counters and any other effect. Text that prevents "all damage from
and effects of attacks" (Hoppip's Splashing Dodge) carries both tags; text that adds "Damage is not
an effect" (Mist Energy) is `effect-prevention` alone. Surviving a Knock Out with 10 HP left
(Survival Brace) takes the damage, so it isn't `damage-prevention`.

`stall` and `damage-prevention`: "the Defending Pokémon can't attack" targets the opponent and is
`stall`; "prevent all damage done to this Pokémon" protects yours and is `damage-prevention`.
`damage-reduction` takes some damage off; `damage-prevention` stops all of it under its condition.
`retaliation` punishes the attacker after your Pokémon is hit, by damage, counters, a Knock Out
or another effect, and carries that effect's tag too (Poison Point also `special-condition`).

### 7 · Prize & win condition

| tag | definition | example |
|-----|------------|---------|
| `prize-manipulation` | Change how Prizes are taken — extra Prizes on KO, or denying the opponent Prizes. | Iron Hands ex (`sv04-070`), Legacy Energy (`sv06-167`) |
| `stall` | Stop the opponent from attacking or taking their turn — the Defending Pokémon can't attack, they skip a turn. | Lickitung (`sv03.5-108`), Frosmoth (`sv05-046`) |

## Effects that carry two tags

Some effects meet two neighbouring definitions, so a card or query with one carries both tags.
Both prompts show this table right after the tag glossary, rendered from `TWO_TAG_RULES` in
`app/enrichment/taxonomy.py`; a test keeps the two word for word in step.

| effect | tags |
|--------|------|
| Both players switch their Active Pokémon | `gust` + `switch` |
| Energy is moved off one of the opponent's Pokémon to another of theirs | `energy-movement` + `energy-removal` |
| Every player's hand is reset — shuffled or discarded, then a new one drawn | `draw` + `hand-disruption` |
| Energy is attached from your discard pile | `acceleration` + `energy-recovery` |
| Energy is attached from your deck | `acceleration` + `energy-search` |
| One of your Pokémon is evolved with a card from your deck | `evolution-accel` + `pokemon-search` |
| All damage from and effects of attacks are prevented | `damage-prevention` + `effect-prevention` |

## Enum (flat, for the enricher schema)

```
draw, pokemon-search, energy-search, trainer-search,
pokemon-recovery, energy-recovery, trainer-recovery,
acceleration, energy-movement, energy-removal,
bench-reach, multi-target, damage-scaling, damage-boost, recoil, counter-placement,
hand-disruption, mill, ability-lock, item-lock, special-condition, movement-lock,
gust, switch, retreat-reduction, evolution-accel,
healing, condition-heal, damage-reduction, damage-prevention, effect-prevention, retaliation,
prize-manipulation, stall
```

Plus the reserved out-of-band field `suggested_new_tag` (free text, never part of the enum).

## Downstream consumers

- **#5 — offline enrichment pipeline**: tags cards from this enum; carries `taxonomy_version` (`v6`).
- **#8 — query parse & concept rewrite**: rewrites use this vocabulary/definitions so queries
  align with both the tag layer and the embedded descriptions.
- **Later versions**: `suggested_new_tag` + fall-through query logging (fogged on the map).
