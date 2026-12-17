# Functional-Tag Taxonomy — v8

> v7 ([`tag-taxonomy-v7.md`](tag-taxonomy-v7.md)) with two new tags, `ignore-effects` and
> `increase-hp`, and the definitions the owner's review of the full catalog redrew. See
> [What changed from v7](#what-changed-from-v7). v1–v6 are `tag-taxonomy-v1.md` to
> `tag-taxonomy-v6.md`.

The curated, enum-constrained vocabulary of **what a card does**. The offline enrichment pass
tags every card *from this list only*; the query rewriter reuses the same words, so a search for
"acceleration" aligns with cards tagged `acceleration`. This is the backbone of the
conceptual-search differentiator.

Bootstrapped **propose → cluster → curate** from recurring Standard-format mechanics.
**38 tags across 7 families.**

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
| Q6 | Tag count | **Ship 27** (38 since v8). Every tag maps to a real, queryable archetype; `suggested_new_tag` grows the rest from real data. v2 added `counter-placement`; v3 added `retreat-reduction`; v4 swapped `snipe`/`spread` for `bench-reach`/`multi-target`; v5 added `effect-prevention`, `damage-boost` and `energy-movement` and folded the Energy tags into `search` and `recovery`; v6 splits `search` and `recovery` by the kind of card taken; v7 gives "any card" its own search and recovery tags; v8 adds `ignore-effects` and `increase-hp`. |

## What changed from v7

The owner reviewed every card entity of the full catalog run ([`full-run.md`](full-run.md)) on
the review page, and marked 163 of them *unsure* or *wrong* with a note saying which tag to add or
remove. Those notes are the source of every change here.

| Change | Tags | Count |
|---|---|---|
| New | `ignore-effects`, `increase-hp` | +2 |
| Reverse | counters put on the Attacking Pokémon are `counter-placement` as well as `retaliation` (trial 5 had made them `retaliation` only) | 0 |
| Widen | `counter-placement`: extra counters a Special Condition puts on; `damage-scaling`: counters that grow with a count; `gust`: the opponent choosing their new Active; `stall`: one chosen attack blocked, or a coin flip to attack; `ability-lock`: only some kinds of Ability; `healing`: moving counters onto the opponent; `recoil`: a Stadium hitting both players' Pokémon | 0 |
| Narrow | `damage-boost`: no coin-flip bonus, no Weakness change; `energy-removal`: not a whole Pokémon discarded or shuffled away with its cards; `prize-manipulation`: not discarding the opponent's Pokémon; `damage-reduction`: not removing Weakness | 0 |
| Two-tag rules | counters on the Attacking Pokémon because your Pokémon was hit (`counter-placement` + `retaliation`) added | 0 |

Decisions:

1. **`ignore-effects`.** "This attack's damage isn't affected by any effects on your opponent's
   Active Pokémon" (Swift, Shred, Sonic Edge and others) gets its own tag, so a player can look
   for attackers that hit through damage reduction and prevention. Ignoring Weakness and
   Resistance alone isn't it.
2. **`increase-hp`** (the `hp-boost` the model suggested 9 times): Tools, Stadiums, Energy and
   Abilities that give Pokémon more HP.
3. **Retaliation counters are `counter-placement` too.** A search for damage counters should
   find Rocky Helmet. Trial 5's "retaliation only" rule is reversed.
4. **A coin-flip bonus isn't `damage-boost`.** Over 60 "flip a coin; if heads, this attack does
   more damage" attacks had it; the owner removed it from all of them.
5. **No re-tag.** The owner's notes were applied to the stored tags directly, and every other
   card entity, which the owner had marked correct, was re-stamped to v8 without a model call.
   See [`full-run.md`](full-run.md).

**Prompts.** Both prompts render the glossary and the two-tag table from
`app/enrichment/taxonomy.py` (`PROMPT_VERSION` v15, `PARSE_VERSION` v18).

**Trial samples.** Trials 4 and 5 stay v7 records; their labels don't follow v8.

**`condition-heal` example.** Ancient Booster Energy Capsule and Therapeutic Energy also carry
`effect-prevention` (and the Capsule `increase-hp`), so v8 uses Pikachu (`30th-046`, Get Some
Air), the catalog's only card whose one tag is `condition-heal`. It breaks two example rules on
purpose: it's a 30th Celebration card, and a trial 5 card. Trial 5 is a v7 record, so a v8 trial
needs a new sample anyway; that sample should leave Pikachu out.

## The tags

Families organize this document for humans; they are **not** stored (Q4). Each definition is the
one-liner the enricher and the query-rewriter share. Definitions and examples are mirrored in
`app/enrichment/taxonomy.py` (`TAG_DEFINITIONS`, `TAG_EXAMPLES`), and a test keeps the two in step.
Examples are real Scarlet & Violet–Mega Evolution cards (30th Celebration included) cited by TCGdex id, checked against their
card text; none come from the gold or hero set or the trial samples, except Pikachu (`30th-046`), a trial 5 card (see [What changed from v7](#what-changed-from-v7)). Each example carries only the
tag it illustrates, across all of its attacks and Abilities, so the effect is shown in isolation.
The exception is `bench-reach`, `multi-target` and `counter-placement`, whose examples name the
others of the three they also carry (see [`tag-taxonomy-v4.md`](tag-taxonomy-v4.md#what-changed-from-v3)),
`any-card-recovery`'s one example, and since v8 the `retaliation` examples, which put damage
counters on the attacker and so carry `counter-placement` too.

### 1 · Card advantage (resources)

| tag | definition | example |
|-----|------------|---------|
| `draw` | Draw cards from your deck, including discarding or shuffling your hand away and drawing a new one. | Dudunsparce (`sv05-129`), Carmine (`sv06-145`) |
| `pokemon-search` | Take a Pokémon from your deck — search for it, or look at the top cards and take it — and put it into your hand, onto your Bench, or into the discard pile. Putting it onto one of your Pokémon to evolve it isn't `pokemon-search`; that's `evolution-accel`. An effect that can take any card is `any-card-search`. | Nest Ball (`sv01-181`), Kirlia (`me01-059`) |
| `energy-search` | Take an Energy card from your deck — search for it, or look at the top cards and take it — wherever it goes next: hand, attached to a Pokémon, or the discard pile. An effect that can take any card is `any-card-search`. | Earthen Vessel (`sv04-163`), Bruxish (`sv01-051`) |
| `trainer-search` | Take a Trainer card (Item, Pokémon Tool, Supporter or Stadium) from your deck — search for it, or look at the top cards and take it — wherever it goes next: hand, or the discard pile. An effect that can take any card is `any-card-search`. | Arven (`sv01-166`), Paldean Wooper (`sv02-128`) |
| `any-card-search` | Take any card from your deck — the effect names no kind of card — whether you search for it or look at the top cards and take it, wherever it goes next: hand, top of the deck, or the discard pile. | Cassiopeia (`sv06.5-094`), Noctowl (`sv05-127`) |
| `pokemon-recovery` | Take a Pokémon from your discard pile, wherever it goes next: hand, deck, or Bench. An effect that can take any card is `any-card-recovery`. | Sacred Ash (`sv10-168`), Golduck (`sv03.5-055`) |
| `energy-recovery` | Take an Energy card from your discard pile, wherever it goes next: hand, deck, or attached to a Pokémon. An effect that can take any card is `any-card-recovery`. | Energy Retrieval (`sv01-171`), Shroodle (`sv02-144`) |
| `trainer-recovery` | Take a Trainer card (Item, Pokémon Tool, Supporter or Stadium) from your discard pile, wherever it goes next. An effect that can take any card is `any-card-recovery`. | Pal Pad (`sv01-182`), Tinkatink (`sv02-101`) |
| `any-card-recovery` | Take any card from your discard pile — the effect names no kind of card — wherever it goes next: hand or deck. | Stoutland (`sv10.5w-076`, also `damage-boost`) |

**Confusion pairs.** `draw` takes cards off the top of your deck unseen; the search tags pick a
card of a given kind out of it, whether from the whole deck or from the top few cards you look
at. A search or recovery tag names the kind of card *taken*, never where it goes: Crispin (Energy
to hand and attached) is `energy-search` (+ `acceleration`), Nest Ball (Pokémon to Bench) is
`pokemon-search`. An effect that takes several kinds carries one tag per kind; one that can take
any card (it names no kind) carries `any-card-search` or `any-card-recovery` instead, never the
kind tags: Pidgeot ex's Quick Search is `any-card-search`, Ultra Ball is `pokemon-search`. An effect where both players shuffle their hands away and draw (Judge,
Iono) carries `draw` + `hand-disruption`; one that resets only your own hand (Lillie's
Determination, Carmine) is `draw`.

### 2 · Energy

| tag | definition | example |
|-----|------------|---------|
| `acceleration` | Attach Energy beyond your one normal manual attachment per turn. | Baxcalibur (`sv02-060`), Barbaracle (`me03-043`) |
| `energy-movement` | Move Energy from one Pokémon to another, on either player's side. | Poppy (`sv03-193`), Dewgong (`me03-019`) |
| `energy-removal` | The *opponent's* Pokémon loses Energy: discard it, or move it off. Discarding or shuffling away a whole Pokémon with all its attached cards isn't energy removal. | Enhanced Hammer (`sv06-148`), Crushing Hammer (`sv01-168`) |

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
| `multi-target` | One attack or Ability use can deal damage to, or put damage counters on, more than one of the opponent's Pokémon. An attack's printed damage goes to the Active Pokémon, so an attack with printed damage that also hits 1 Benched Pokémon hits two Pokémon. Choosing a target several times counts too, even if every hit lands on one. | Lapras (`sv03-045`, also `bench-reach`), Regice (`sv09-042`, also `bench-reach`) |
| `damage-scaling` | Attack damage, or the damage counters an effect puts on the opponent's Pokémon, grows with a game-state count — Energy attached, damage counters, cards discarded, Pokémon in play. Coin flips aren't a game-state count. | Chandelure (`sv03-038`), Drampa (`sv03-161`) |
| `damage-boost` | Make attacks do a fixed amount more damage — from a Tool, Ability, Stadium, Item, Supporter or Energy, or an attack's own conditional bonus ("does 100 more damage if…"). A per-count increase is `damage-scaling`. A bonus that depends on a coin flip isn't a damage boost, and neither is changing how Weakness applies. | Vitality Band (`sv01-197`), Greedent (`sv01-152`) |
| `recoil` | An attack, Ability or Stadium does damage to, puts damage counters on (even as a cost), or Knocks Out *your own* Pokémon; an effect that hits both players' Pokémon counts. Moving damage counters already on your Pokémon doesn't count. | Primeape (`sv01-108`), Magneton (`sv01-064`) |
| `counter-placement` | Put damage counters directly on the opponent's Pokémon rather than dealing damage, so Weakness, Resistance and damage-reduction don't apply. Counters put on the Attacking Pokémon because your Pokémon was hit count too, and so do extra counters a Special Condition puts on (Poisoned putting 2 counters instead of 1). | Drifblim (`sv01-090`, also `bench-reach`, `multi-target`), Iron Valiant ex (`sv04-089`, also `bench-reach`) |
| `ignore-effects` | An attack's damage isn't affected by any effects on the opponent's Pokémon it hits, so it goes through their damage reduction and damage prevention. | Staryu (`sv04.5-118`), N's Zekrom (`me02.5-155`) |

**Confusion pairs.** `bench-reach`, `multi-target` and `counter-placement` each answer one
question, and a card carries every one that applies. `bench-reach` is about *where*: the effect can
land on a Benched Pokémon, by damage or by counters. `multi-target` is about *how many*: one use
can hit more than one of the opponent's Pokémon. `counter-placement` is about *how*: counters
instead of damage, so it gets past Weakness, Resistance, damage-reduction and damage prevention.
Dragapult ex's Phantom Dive (damage to the Active, counters spread over the Bench) carries all
three; Golbat's Skill Dive (40 damage to 1 of the opponent's Pokémon) carries only `bench-reach`.
Ting-Lu ex's Land Scoop (150 damage, then 2 counters on 1 Benched Pokémon) is `multi-target`: the
card text names only the Benched Pokémon, but the 150 lands on the Active, so it hits two. Trials 3
and 4 lost the tag on this pattern until the definition said so.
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
| `hand-disruption` | Take cards out of the opponent's hand: discard them, put or shuffle them into their deck, put them onto their Bench, or swap them for other cards. Shuffling their whole hand away counts too. Only making them reveal it, with no cards taken from it, isn't hand disruption. | Grabber (`sv03.5-162`), Krokorok (`sv10.5b-058`) |
| `mill` | Make the opponent discard cards from their deck (deck-out pressure). | Zweilous (`sv08-118`) |
| `ability-lock` | Turn off the opponent's Abilities, all of them or only some kinds. | Klefki (`sv01-096`) |
| `item-lock` | Prevent the opponent from playing Item cards. | Budew (`sv08.5-004`) |
| `special-condition` | Inflict Asleep, Burned, Confused, Paralyzed, or Poisoned. | Toedscool (`sv01-025`) |
| `movement-lock` | Prevent the opponent from retreating or switching. | Tarountula (`sv02-016`), Corvisquire (`sv02-165`) |

### 5 · Tempo & positioning

| tag | definition | example |
|-----|------------|---------|
| `gust` | Force the opponent to switch their Active Pokémon — you drag a Benched Pokémon into the Active spot, or they choose the new one. | Pokémon Catcher (`sv01-187`), Gloom (`sv03-002`) |
| `switch` | Switch your Active Pokémon with one of your Benched Pokémon. Not retreating, so it works even when retreat is blocked. | Switch (`sv01-194`), Magnemite (`sv01-063`) |
| `retreat-reduction` | Reduce or remove your Pokémon's Retreat Cost. | Big Air Balloon (`sv03.5-155`), Toedscruel (`sv09-089`) |
| `evolution-accel` | Evolve faster or skip an evolution step / turn-in-play rule, including evolving with a card straight from your deck. | Rare Candy (`sv01-191`), Scatterbug (`sv01-008`) |

**Confusion pairs.** `switch`, `retreat-reduction` and `movement-lock` all touch getting a Pokémon
out of the Active Spot, but they are three different effects. `switch` swaps your Active with a
Benched Pokémon without retreating, so it ignores Retreat Cost and works even when retreat is
blocked. `retreat-reduction` makes your own normal retreat cheaper or free, which does nothing if
retreating is blocked. `movement-lock` is the opponent-facing effect that stops retreating or
switching. Many locks only block retreating (Tarountula's Bind Down: "the Defending Pokémon can't
retreat"), and `switch` gets around those, while `retreat-reduction` doesn't. A Pokémon with a
printed Retreat Cost of 0 carries none of the three; that is the `retreat` filter. Effects where
both players switch carry `gust` + `switch`. Evolving with a card from your deck (Technical
Machine: Evolution) and Rare Candy (from your hand) are both `evolution-accel` alone.

### 6 · Defense & survivability

| tag | definition | example |
|-----|------------|---------|
| `healing` | Remove damage counters from your Pokémon, including moving them onto the opponent's Pokémon. | Potion (`sv01-188`), Cook (`sv06-147`) |
| `condition-heal` | Remove Special Conditions from your Pokémon. | Pikachu (`30th-046`) |
| `damage-reduction` | Reduce the damage your Pokémon take from the opponent's attacks. Removing your Pokémon's Weakness isn't damage reduction. | Rock Chestplate (`sv01-192`), Stonjourner (`sv01-121`) |
| `damage-prevention` | Prevent the damage the opponent's attacks do to your Pokémon, under a condition (a Benched Pokémon, next turn). Surviving a hit that would Knock Out your Pokémon (left with 10 HP) isn't preventing damage. | Shaymin (`sv10-010`), Glimmet (`sv03-121`) |
| `effect-prevention` | Prevent the effects of the opponent's attacks or Abilities on your Pokémon, including damage counters they place. | Mist Energy (`sv05-161`), Kakuna (`sv03.5-014`) |
| `increase-hp` | Give Pokémon more HP — your own, or every Pokémon in play. | Hero's Cape (`sv05-152`), Bravery Charm (`sv07-175`) |
| `retaliation` | When your Pokémon is hit by an attack, punish the Attacking Pokémon — damage, damage counters (also `counter-placement`), a Knock Out, or another effect such as a Special Condition or losing Energy, which carries its own tag too. | Rocky Helmet (`sv01-193`, also `counter-placement`), Cacturne (`sv01-006`, also `counter-placement`) |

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
| `prize-manipulation` | Change how Prizes are taken — extra Prizes on KO, or denying the opponent Prizes. Discarding the opponent's Pokémon instead of Knocking it Out isn't prize manipulation. | Iron Hands ex (`sv04-070`), Legacy Energy (`sv06-167`) |
| `stall` | Stop the opponent from attacking or taking their turn — the Defending Pokémon can't attack, can't use a chosen attack, or must flip a coin for its attack to happen; they skip a turn. | Lickitung (`sv03.5-108`), Frosmoth (`sv05-046`) |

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
| You look at or discard a number of cards from the top of your deck and choose some of them, of any card type, to put into your hand | `any-card-search` + `draw` |
| All damage from and effects of attacks are prevented | `damage-prevention` + `effect-prevention` |
| Damage counters are put on the Attacking Pokémon because your Pokémon was hit | `counter-placement` + `retaliation` |

## Enum (flat, for the enricher schema)

```
draw, pokemon-search, energy-search, trainer-search, any-card-search,
pokemon-recovery, energy-recovery, trainer-recovery, any-card-recovery,
acceleration, energy-movement, energy-removal,
bench-reach, multi-target, damage-scaling, damage-boost, recoil, counter-placement, ignore-effects,
hand-disruption, mill, ability-lock, item-lock, special-condition, movement-lock,
gust, switch, retreat-reduction, evolution-accel,
healing, condition-heal, damage-reduction, damage-prevention, effect-prevention, increase-hp,
retaliation,
prize-manipulation, stall
```

Plus the reserved out-of-band field `suggested_new_tag` (free text, never part of the enum).

## Downstream consumers

- **#5 — offline enrichment pipeline**: tags cards from this enum; carries `taxonomy_version` (`v8`).
- **#8 — query parse & concept rewrite**: rewrites use this vocabulary/definitions so queries
  align with both the tag layer and the embedded descriptions.
- **Later versions**: `suggested_new_tag` + fall-through query logging (fogged on the map).
