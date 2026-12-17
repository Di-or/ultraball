# Full catalog run: every card entity on taxonomy v7 / prompt v14 (2026-12-09)

The first run over the whole catalog ([#168](https://github.com/Di-or/ultraball/issues/168)): ingest
every Included set, tag every card entity, embed every description, then re-check trials 2–5 on the
full database and build the owner-review page. `me06` Delta Reign stays out (owner, 2026-12-09).

**Result: 3,095 of 3,095 card entities tagged and embedded on `(v7, v14)` in one pass, with no
`needs_repair`, no `failed`, no Voyage `429` and no re-run. Trials 4 and 5 hold with no tagging miss.
Every trial 2–3 "miss" is an expectation older than v7 or v12.**

- **Cost:** about **$4.10** for tagging ($0.0013 a card) by our estimate, under the $4.75 budget.
- **Speed:** the tagging batch ended in under 4 minutes. Ingest to `Done.` took about 8 minutes.
- **Voyage:** 3,095 descriptions in about 7 requests. Nowhere near the limit, no `429`.
- **No tags:** 795 card entities (26%). 429 of them are vanilla Pokémon. The other 366 have effect
  text that no tag covers; they head the review page.
- **Review page:** [Tag review](https://claude.ai/artifact/CKFPwczZ7jnTpWpXJSvFHv), a private claude.ai
  artifact covering all 3,095 card entities.

## What was run

1. **Database check.** `docker compose up -d db`, then the dummy-set query from the issue. The
   database was empty (no `sets` table), so nothing was reset.
2. **Port clash.** A Postgres installed directly on the host also listens on 5432 and answered
   `localhost` first, so the first launch stopped at once with `password authentication failed`
   (nothing spent). The Docker `db` was given a second host port, 55432, through a compose override
   file kept outside the repo (the `db-data` volume was kept). Every step below used
   `DATABASE_URL=postgresql+asyncpg://ultraball:ultraball@127.0.0.1:55432/ultraball`. The override:

   ```yaml
   services:
     db:
       ports:
         - "55432:5432"
   ```

   Pass it as a second `-f` file to `docker compose`. While the host Postgres runs, the default
   `DATABASE_URL` (`localhost:5432`) reaches that server, not this data.
3. `scripts.build_catalog` with no options, started as a detached process with its output going to a
   log file outside the repo. Stamp `(TAXONOMY_VERSION, PROMPT_VERSION)` = `(v7, v14)`,
   `PARSE_VERSION` v17. No TCGdex `503`s.
4. **Backup:** `pg_dump -Fc` inside the container, copied out with `docker compose cp` to
   `ultraball-full-run.dump` beside the repo (17.7 MB; `pg_restore -l` lists all five tables).
5. `scripts.trial_check --sample` with each of `trial-2-sample.json` … `trial-5-sample.json`, one
   after another, detached. Each run writes `research/trial-N-run-raw.json`, which would overwrite
   that trial's own committed output, so each file was moved to
   [`full-run-trial-N-raw.json`](full-run-trial-2-raw.json) and the original restored from git.
6. A scratch re-judgement of the same searches with no 30-result cap (below), using the app's own
   `/search` with paging and the cached parses and query embeddings, so no new spend.
7. `scripts.tag_review --out ../tag-review.html`, then published as a private claude.ai artifact with
   capabilities `{db: {}, user: {}, downloads: true}`.

## Runner output

- **Ingest.** 27 sets, 4,939 printings. Catalog override report: "none that TCGdex now supplies"
  (no override is redundant).
- **Tagging.** One batch, `msgbatch_01XzA7nY9waUxJM7BQFarDSN`: 3,095 new card entities. Created
  01:08:44 UTC, ended 01:12:34 UTC. 3,095 succeeded, 0 errored or expired, stop reason `end_turn`
  on every card. All `completed`.
- **Embedding.** 3,095 embedded, 0 left.
- **Not sent, by design:** 16 Basic Energy card entities (both the "Basic Fire Energy" and the
  "Fire Energy" namings, 48 printings), which live in the Basic-Energy tray. No printing is
  textless. The corpus is 4,891 printings in 3,095 card entities; 1,162 card entities have more
  than one printing.

## Cost

- **Tagging (Claude Sonnet 5.5, Message Batches):** 270,518 input, 4,032 cache write (1h),
  12,475,008 cache read, 514,275 output tokens. Priced the way trial 5's $0.165 works out (batch
  input $1, 1h cache write $2, output $5 per MTok; cache read $0.10, not halved): **about $4.10**,
  or $0.0013 a card. That's an estimate from token counts; the Console has the billed figure.
  Output per card 78–345 tokens, median 164.
- **Embedding (`voyage-4-large`):** about 530k tokens by the client's byte-length estimate, which
  errs high. Not metered here; a few cents at most.
- **Checks:** the four `trial_check` runs spent a few cents on the parse and query embeddings. The
  re-judgement read only cached ones.

## Voyage rate limit

The owner's tier: `voyage-4-large` 3M tokens and 2,000 requests a minute (`voyage-4` 8M and
2,000).

- **What the run sent (reconstructed, not logged):** the embedding pass takes card entities in
  `dedupe_key` order and commits 1,000 at a time. The client splits each 1,000 under its
  120,000-token cap (estimated as bytes plus 16 a text, which errs high). Replayed on the stored
  descriptions, that gives 7 requests: 703 + 297, 669 + 331, 730 + 270, then 95 texts. Each is at
  most about 120k estimated tokens, about 530k in all. The run reached `Done.` within about a minute
  of the batch ending.
- **Result:** no `429`, no other error, no re-run. Even all in one minute, that is under a fifth of
  the token limit and 7 of 2,000 requests.
- **What this proves:** the whole catalog fits in one minute's limit on this tier, so the missing
  retry in `HostedEmbeddingClient._embed` doesn't matter at this size. A `429` would still stop the
  run (a re-run resumes). It would take a catalog about 6× this size, or a much lower tier, to hit it.

## Counts

| | Card entities |
|---|---|
| In the catalog | 3,095 |
| `completed` on `(v7, v14)` | 3,095 |
| Embedded | 3,095 |
| `needs_repair` / `failed` | 0 / 0 |
| At least one tag | 2,300 |
| **No tags** | **795** (753 Pokémon, 12 Tools, 10 Stadiums, 10 Items, 7 Special Energy, 3 Supporters) |
| No tags, effect text | 366 |
| A `suggested_new_tag` | 163 (62 different names) |

Tags per card entity: 0 → 795, 1 → 1,539, 2 → 606, 3 → 130, 4 → 23, 5 → 2.

By category: Pokémon 2,751, Supporter 117, Item 106, Tool 58, Stadium 41, Special Energy 22.

### Per tag

| Tag | Card entities | Tag | Card entities |
|---|---|---|---|
| damage-boost | 342 | effect-prevention | 82 |
| special-condition | 282 | energy-recovery | 82 |
| damage-scaling | 280 | counter-placement | 70 |
| draw | 191 | hand-disruption | 67 |
| bench-reach | 186 | switch | 64 |
| recoil | 176 | movement-lock | 57 |
| acceleration | 159 | gust | 56 |
| healing | 152 | energy-movement | 49 |
| pokemon-search | 130 | trainer-search | 44 |
| multi-target | 111 | mill | 43 |
| damage-reduction | 104 | retaliation | 43 |
| energy-search | 100 | any-card-search | 32 |
| damage-prevention | 96 | evolution-accel | 26 |
| energy-removal | 83 | stall | 24 |
| pokemon-recovery | 22 | prize-manipulation | 22 |
| retreat-reduction | 21 | trainer-recovery | 14 |
| condition-heal | 13 | item-lock | 10 |
| ability-lock | 8 | any-card-recovery | 2 |

All 36 tags are used. `any-card-recovery` is still the rarest (Oinkologne and Stoutland).

### The 366 "no tags, has effect text"

324 Pokémon and 42 Trainers or Special Energy. Read through the 42: each has an effect the taxonomy
doesn't cover, and most say so in a suggestion. HP boosts (Hero's Cape, Bravery Charm, Lively
Stadium, Growing Grass Energy), Tool and Stadium locks (Jamming Tower, Antique Helix Fossil),
attack-cost changes (Nighttime Mine, Sparkling Crystal), bounce (Penny, Scoop Up Cyclone),
devolution, prize swaps, and Special Energy that only provides types (Luminous, Prism, Reversal).
Self-mill (Hole-Digging Shovel) and surviving at 10 HP (Survival Brace) stay untagged, as the v7
rules say. The 324 Pokémon need the owner's review.

### `suggested_new_tag`

163 card entities, 62 names. The ones on more than two:

| Suggestion | Count | Suggestion | Count |
|---|---|---|---|
| `tool-removal` | 15 | `deck-manipulation` | 7 |
| `attack-copy` | 11 (+1 `copy-attack`) | `devolution` | 7 (+1 `devolve`) |
| `stadium-removal` | 11 (+1 `stadium-disruption`, +1 `tool-stadium-removal`) | `attack-cost-reduction` | 6 (+1 `cost-reduction`) |
| `hp-boost` | 8 | `retreat-increase` | 6 |
| `attack-cost-increase` | 7 (+2 `cost-increase`) | `attack-lock` | 5 |
| `instant-knockout` | 5 | `delayed-knockout` | 4 |
| `extra-attack` | 4 | `weakness-change` | 3 (+2 `weakness-modification`, +1 `weakness-removal`) |

The three recurring ones from the trials lead: `tool-removal`, `stadium-removal` and `hp-boost`.
`attack-copy`, `devolution` and the attack-cost pair are new at this scale. 48 names appear once or
twice, many of them near-synonyms of the list above (`hp-modification` isn't one: it's Gravity
Mountain lowering HP). The full list is in the review page's summary.

## Trials 2–5 on the full database

**Per printing** (`expect` / `not` / `same_entity`):

| Sample | Printings | Missing an `expect` tag | A `not` tag | Split merges | Failures |
|---|---|---|---|---|---|
| Trial 2 | 88 (84 card entities) | 16 printings, all stale (below) | 0 | 0 | 0 |
| Trial 3 | 99 (95) | 8 printings, all stale (below) | 0 | 0 | 0 |
| Trial 4 | 99 (95) | **0** | **0** | 0 | 0 |
| Trial 5 | 118 (110) | **0** | **0** | 0 | 0 |

### Misses, judged

Every miss is a card the taxonomy or prompt has since changed on purpose. None is a regression.

- **Trial 2: the old `search`, `recovery` and `counter-damage` tags (15 printings).** Trial 2's
  sample is from taxonomy v5. v6 split `search` and `recovery` by the kind of card taken, and renamed
  `counter-damage` to `retaliation`. Each card got the v7 tag for what it does: the three Ultra Ball
  printings, Master Ball and Tera Orb got `pokemon-search`; Secret Box, Pokégear 3.0 and Meowth ex
  `trainer-search`; Crispin `energy-search` + `acceleration`; Lana's Aid `pokemon-recovery` +
  `energy-recovery`; both Superior Energy Retrieval printings `energy-recovery`; Koraidon ex
  `acceleration` + `energy-recovery`; Iron Boulder ex `retaliation`; Armarouge `retaliation` +
  `special-condition`. **Right.**
- **Banette ex `sv01-088` has no `hand-disruption` (trials 2 and 3).** Rationale: Poltergeist "deals
  damage per Trainer card in the revealed opponent hand, which is a game-state count, so
  damage-scaling; revealing the hand takes no cards, so no hand-disruption". The v7 rule, which
  trial 4 accepted. **Right; the expectation is stale.**
- **Trial 3: the kind tags on "any card" searchers (4 printings).** Ciphermaniac's Codebreaking,
  Brilliant Blender and Pidgeot ex got `any-card-search` in place of the three kind search tags, and
  Oinkologne `any-card-recovery` in place of the three kind recovery tags. That's the v7 split.
  The rationales:
  - Brilliant Blender: "searches the deck for any cards (no card type named) and puts them into the
    discard pile, which meets any-card-search since the discard pile is a valid destination".
  - Ciphermaniac's Codebreaking: "searches the deck for any 2 cards with no card type named".
  - Pidgeot ex: "Quick Search lets you take any card from your deck into your hand with no card type
    named".
  - Oinkologne: "Finest Selection takes any cards, with no kind named, from the discard pile into
    hand".

  **Right.**
- **Trial 3: evolving from the deck isn't `pokemon-search` (3 printings).** Reuniclus, Finizen and
  Technical Machine: Evolution kept `evolution-accel` and lost `pokemon-search`, by the v12 wording
  that trial 4 checked. The rationales:
  - Reuniclus: "evolves Benched Pokémon with cards taken straight from the deck … (not
    pokemon-search, since the cards go onto Pokémon to evolve them)".
  - Finizen: "It isn't pokemon-search because the card goes onto the Pokémon to evolve it".
  - TM: Evolution: "putting it onto a Pokémon to evolve isn't pokemon-search per the definition".

  **Right.**

### Changes from the original trial runs

Every trial 4 and 5 sample printing's tags, compared with that trial's own raw file:

- **Trial 4, Ting-Lu ex:** gained `multi-target`, which its expectation asks for. Land Scoop "deals
  printed damage to the Active and puts damage counters on a Benched Pokémon, which meets
  bench-reach, multi-target (two Pokémon hit) and counter-placement".
- **Trial 5, Toxicroak ex:** gained `counter-placement` on top of `any-card-search` +
  `special-condition`: "the increased Poison damage counters are put directly on the opponent's
  Pokémon during Checkup, which fits counter-placement". This is the Pecharunt wobble (trials 2–4),
  which trial 5 had avoided on this card. It's an extra tag, not a `not` tag, and worth a review
  mark.
- **Trial 5, Drilbur and Spiky Energy:** fixed by v14 (above).
- **Suggestions only:** Survival Brace now suggests `survive-knockout`. Team Rocket's Orbeetle
  suggests `damage-counter-movement`. Luxurious Cape suggests `hp-boost`. Mr. Mime no longer
  suggests `supporter-copy`.
- **Unchanged:** every other printing, including the watch cases. Repel still has `gust`, Quaquaval
  ex `gust` + `switch`, Luxurious Cape `prize-manipulation`, Phantump `evolution-accel`, Jumpluff
  `damage-prevention`, Meddling Memo `draw` + `hand-disruption`.

The v14 fixes held on the whole catalog:
- Drilbur `sv05-085` got `energy-search`: "searches the deck for Basic Fighting Energy cards and
  puts them into the discard pile, which meets energy-search (discard pile is a valid destination)".
- Spiky Energy got `retaliation` only, and so did Iron Jugulis `sv05-139`.
- Explorer's Guidance (all three printings) and Morpeko `30th-061` / `30th-135` got
  `any-card-search` + `draw` by the top-of-deck rule.
- Tinkatink `sv04-082` got `draw` only.

Extra tags worth a look, not failures: Pecharunt still gets `counter-placement` for its extra Poison
counters (trials 2–4); Festival Grounds and Bubbly Water Energy get `effect-prevention` alongside
`condition-heal` for "can't be affected by Special Conditions" (as in trials 2–4).

### Searches

`trial_check` asks each search for its top 30 results. With 110 cards that was every tag match; with
3,095 a tag search matches 2 to 200 card entities. So the strict verdicts in the raw files are mostly
WRONG for reasons that say nothing about the tags:
- a wanted card below 30th counts as missing;
- every catalog card that carries the tag and isn't in the sample counts as wrong.

The searches were re-judged with no cap: every result paged through `/search`, all formats, on the
same cached parses and query embeddings. The checks were:

- **The parse:** every search parsed to the same tags as in its original trial. "hit their active
  and a benched pokemon at the same time" came back with the same two tags in the other order.
- **Wanted cards carry the tags:** every `want` card in trials 4 and 5 carries all the searched
  tags, so every tag search returns all of its wanted cards. In trial 3 the only wanted cards without
  the tag are the stale cases above.
- **Filters:** "basic lightning pokemon ex" returns Pikachu ex and Iron Thorns ex. "special energy
  cards" returns all 22 Special Energy cards, Magnetic Metal included, and no Basic Energy.
- **Meaning, top 3:** Cynthia's Power Weight is 3rd for "tools that give more hp", behind Bravery
  Charm and Hero's Cape, which also add HP. **Right.**
  - Cetitan isn't in the 200-card semantic pool for "attackers that do more damage the more heads
    they flip". The catalog has 142 Pokémon with "for each heads", and the cards ranked first are
    exactly that (Tandemaus, Graveler, Houndstone ex). Cetitan is one of many right answers, so the
    top-3 bar doesn't carry over to the full catalog. **Not a miss.**
- **Order among the sample's own cards.** Ties within one tag are ordered by meaning, and trial 5's
  open question is still open:
  - "evolve straight from the deck": Phantump (*ok*) is 3rd, above Grand Tree (8th).
  - "drag up one of their benched pokemon": Repel (*ok*) is 2nd, behind Boss's Orders.
  - "prevent all damage done to my pokemon": Jumpluff (*ok*) is 53rd, above Antique Plume Fossil
    (64th) and Acerola's Mischief (72nd).
  - "take extra prize cards": Togekiss (*want*) is 4th, above Lillie's Pearl, Luxurious Cape and
    Shedinja.

  With hundreds of tag matches, this is no longer about four sample cards. Wanted cards sit deep in
  large tags: Zekrom is 175th of 176 `recoil` cards, Zapdos ex 183rd of 186 `bench-reach` cards.
  Inside a tag, meaning decides the order. The committed raw files hold only each search's top 30.
  The full ranks come from the re-judgement's output, kept outside the repo with its script
  (`full-run-rejudge.json`, `full-run-rejudge.py`).
- **The top 3 of each trial 5 tag search (75 cards) all do what the tag says**, judged from their
  card text. Most come from the catalog at large, not the sample: Boss's Orders and Counter Catcher
  for the gust search, Judge for the hand reset, Energy Search and Earthen Vessel for the energy
  search, Night Stretcher, Sacred Ash and Miriam for Pokémon recovery. One is borderline: Psyduck's
  Damp ("lose any Ability that requires the Pokémon using it to Knock Out itself") is 1st for "turn
  off their abilities". The owner's review is what judges every card past the top 3.
- **The 200-card tag pool is now reached.** "shuffle both players hands and draw new ones" matches
  `draw` or `hand-disruption` on more cards than `_TAG_MATCH_POOL_CAP` (200). The pool is ordered
  by tag overlap before the cap, so cards with both tags come first and the cap only drops one-tag
  cards from the end. Still, the cap now does something,
  where in trials it never did.

### Trial 2's searches

Trial 2's 18 searches have notes, not machine expectations. Each parsed to the v7 tag for what it
asks: `ability-lock`, `mill`, `prize-manipulation`, `stall`, `movement-lock`, `energy-removal`,
`acceleration` + `energy-recovery`, `condition-heal`, `evolution-accel`, `switch`, `retaliation`,
`item-lock`, `hand-disruption`, `damage-prevention`, `pokemon-search`, and so on. The cards they name
are trial 3's, judged above.

## The review page

[**Tag review**](https://claude.ai/artifact/CKFPwczZ7jnTpWpXJSvFHv), private to the owner. It was
written by `scripts.tag_review` from this database, 3.1 MB.

- **Coverage:** 3,095 rows, the same set of card entities as `card_enrichment`, none missing or
  extra (checked against the database by key). The categories add up to 3,095.
- **Order:** the 366 no-tag cards with effect text first, then the 66 with a suggested new tag
  (and no "no tags" priority), then the rest. Nothing is "not done".
- **Capabilities:** `db` (marks in collection `marks`), `user` and `downloads`, runtime contract
  0.2.109.
- **Checked on a local copy:** it renders with no console errors; marking a card updates the
  overall and per-filter progress; the "No tags" filter shows 795.
- **The database is live:** listing `marks` on the artifact answers, with no documents yet.
- **Not checked:** saving a mark from the published page. The checking browser wasn't signed in to
  claude.ai, so that is for the owner to try on first use.

## After the run: completeness check and the HTML markup fix (2026-12-14)

**Every card is in.** For each of the 27 Included sets, the database holds exactly the printings
TCGdex lists, and that equals TCGdex's own `cardCount.total`. Ingest filters nothing. Limitless
TCG's card database agrees on the size of every Scarlet & Violet and Mega Evolution set. Its 30th
Celebration count is 29 higher only because it includes the Classic Collection, CC1–CC30, which
TCGdex files as the separate set `30th-c` and we exclude (issue #146). The two promo lists are
longer on TCGdex than on Limitless (SVP 226 vs 217, MEP 119 vs 117). Each main set is numbered
1 to N with no gaps. SVP adds a 500 (Terapagos & Friends). MEP skips 118 and 119, and has 120 plus
"Museum". MEP 118 is a Mega Rayquaza ex that came out with Delta Reign.

**TCGdex's own gap is card art.** Outside the promos, only Basic Energy has no art: all 24 `sve`
and all 16 `mee` printings. In the promos, 28 card entities have art on no printing.

**HTML in card text.** TCGdex writes 34 printings' text as HTML: 32 in 30th Celebration, plus
MEP Enamorus (`mep-113`) and Kyogre (`mep-117`). It marks up energy symbols as
`<span class="energy-symbol Lightning" …>Lightning</span>` and reminder text in `<em>`. The
model read through the markup, and the owner's review marked all 29 affected card entities
correct. But the tags showed up on the review page, and four reprints failed to merge with their
clean MEP printings: Lucario, Articuno, Greninja ex and Zeraora.

Projection now strips HTML tags from every string in a printing (`app/catalog/projection.py`).
`raw_cards` keeps TCGdex's own values. The fix's run:

- **No re-tagging.** The model's normalized descriptions, which the vectors embed, contain no
  markup. So the 25 entities that don't merge kept their tags, rationale and vector, moved onto
  the new key by hand (`../full-run-markup-rekey.sql`, after a backup to
  `../ultraball-before-markup-fix.dump`). The runner, limited to the 38 printings
  (`--printings-file`), re-ingested `mep` and `30th`, removed the 4 duplicate enrichment rows, and
  found nothing to tag or embed. It cost nothing.
- **Result:** 3,091 card entities, all completed on (v7, v14) with a vector. No markup is left in
  `cards`. Each merged reprint keeps the tags of both halves, which were the same, and takes its
  art from the 30th printing.
- **The review page** was regenerated and republished. Its card ids are a hash of the entity key,
  so the 25 re-keyed cards got new ids. Their marks were copied to the new ids, and the old ones
  were left in place. Every one of the page's 3,091 cards has a mark.

## The owner's review applied: taxonomy v8 (2026-12-14)

The owner reviewed all 3,091 card entities on the review page. They marked 163 *unsure* or
*wrong*, each with a note naming a tag to add or remove, and asked for Pikachu at the Museum
(`mep-Museum`) to be removed, since it isn't a playable card. Those notes became taxonomy v8
([`tag-taxonomy-v8.md`](tag-taxonomy-v8.md)): two new tags, `ignore-effects` and `increase-hp`,
and the definitions the notes redrew. The biggest changes: retaliation counters are
`counter-placement` again, and a coin-flip bonus isn't `damage-boost`.

**No model call.** Since the owner had checked every card, the notes were applied to the stored
tags directly ([`review-v8-edits.json`](review-v8-edits.json), printing id to `+tag`/`-tag`):

| Edit | Cards |
|---|---|
| remove `damage-boost` | 67 |
| add `counter-placement` | 32 (Deluxe Bomb already had it) |
| add `ignore-effects` | 25 |
| add `increase-hp` | 14 |
| add `gust` | 9 |
| add `stall` | 6 |
| remove `energy-removal` | 5 |
| add `ability-lock` | 3 |
| add `damage-scaling` | 2 |
| add `acceleration`, `healing`, `recoil`; remove `damage-reduction`, `prize-manipulation` | 1 each |

Every card entity was then re-stamped from (v7, v14) to (v8, v15), so a later run finds nothing
due. Tags aren't embedded, so every vector stays. Pikachu at the Museum is now an Excluded
printing (`EXCLUDED_PRINTINGS`): the runner never ingests it and removes it if present. That
leaves **3,090 card entities**. The database was dumped first, to
`../ultraball-before-review-v8.dump`.

**Cards the notes didn't reach.** A text search for the new rules found 12 unmarked cards that
fit them. The owner agreed, and they got the same edits (also in `review-v8-edits.json`):

- `counter-placement` for retaliation counters: Cacturne (`sv01-006`), Chesnaught (`me04-007`,
  plus `damage-scaling`: counters per Grass Energy), Maractus (`sv09-008`/`sv09-160`, Exploding
  Needles), Tremendous Bomb (`me05-082`), Vengeful Punch (`sv03-197`)
- `counter-placement` for extra Poison counters: Crobat (`sv06.5-029`), Mega Dragalge ex (`me04-065`)
- no `damage-boost` for a coin-flip bonus: Flittle (`sv04-079`)
- `increase-hp`: Okidogi (`sv06-111`), Orthworm (`sv02-151`)
- `gust`: Butterfree (`sv03.5-012`); `stall`: Hippopotas (`me03-039`)

The two `condition-heal` examples, Ancient Booster Energy Capsule and Therapeutic Energy, carried
`effect-prevention` too (and the Capsule now `increase-hp`), so the owner chose Pikachu
(`30th-046`) instead: the catalog's only card whose one tag is `condition-heal`, though a trial 5
card. Every prompt example's stored tags now match the glossary.

**Live check of the v15 prompt.** The 175 corrected card entities (the 163 noted plus the 12
follow-ups) were tagged again by the model on (v8, v15). The answers went to
[`review-v8-live-check-raw.json`](review-v8-live-check-raw.json), and the stored tags weren't
touched. Batch `msgbatch_01JaD71aQJmMhviHmHegZehS`: all 175 answered, and **all 175 match the
owner's reviewed tags exactly**, every edit included (68 `damage-boost` removals, 39
`counter-placement`, 25 `ignore-effects`, 16 `increase-hp` and the rest). These are the cards the
definitions were rewritten from, so this shows the prompt states the owner's rules clearly. It
doesn't show how they carry to cards the model hasn't seen. Four cards whose `energy-removal` was
removed for discarding or shuffling away the opponent's whole Pokémon got a `suggested_new_tag`
for it instead (Sylveon ex, Team Rocket's Moltres ex, Exploud, Shiftry), so that effect may
deserve a tag of its own.

**Not done here.** It's untested how the model follows the new rules on new cards such as `me06`. Trials 4 and 5 stay v7 records. The
parse eval hasn't been re-run on v8 (`PARSE_VERSION` v18).

## What's next

- **The owner's review** of every card, through the page, and the prompt-fix ticket its exported
  marks feed. The 324 Pokémon with effect text and no tag are the first place to look.
- **The *ok*-above-*want* ranking question** from trial 5. It's unchanged, and on the full catalog it
  concerns every tag with many cards, not four sample searches.
- **The trial checker at full scale.** `trial_check`'s strict verdicts assume the sample is the
  whole database. To use it on the full catalog again, it needs to page past 30 results and judge
  only the sample's own cards. The scratch re-judgement here does exactly that.
- **New-tag decisions:** `tool-removal` (15), `attack-copy` (12), `stadium-removal` (13 with
  variants), `hp-boost` (9).
- **`me06` Delta Reign** in a small follow-up run, once TCGdex fills in its text or catalog overrides
  close the gaps.
