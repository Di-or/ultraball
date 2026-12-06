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

**Follow-up (same day):** the 38 relied on a "tag floor" that lifts every tagged card to Partly.
Without it, running the judge at **medium effort** with one extra line about "any card" effects
scored 36–37 of 39 over four runs, and Megaton Blower ranked correctly every time. See
[Without the tag floor](#without-the-tag-floor). The proposed next step is a separate tag for
"any card" effects. Simulated, it scored 41, 40 and 38 of 41 searches with no floor and no extra
prompt line. Most of that gain comes from changing what counts as a correct result, not from the
judge ranking differently. See [Proposed direction](#proposed-direction-a-tag-for-any-card-effects).
After the remaining slips were reviewed with the owner (three cards relabelled as *partly*, and
`hand-disruption` no longer covering effects that only reveal the hand), four runs scored 41, 41,
41 and 40 of 41. The one miss is Megaton Blower, which was accepted. See
[Remaining slips](#remaining-slips-and-what-was-decided).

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
- 138 of 139 real matches landed in Exact or Partly. The one left out was Mega Hawlucha ex,
  since relabelled, so it's now 138 of 138.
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
  *Superseded by the follow-up:* the owner leans towards dropping this rule (see below).
- **Mega Hawlucha ex isn't a match for "attacks that flip coins".** Its coin flip is in its
  Ability (Tenacious Body), and its attack doesn't flip. The judge was right to leave it out, so
  the label was wrong. It's now removed from that search's real matches in `untagged.json`. This
  changes no "perfect" counts above: its meaning score kept it above every wrong card anyway.

## Without the tag floor

The owner would rather not need the tag floor. A correct tag should get a card into the window,
and the judge should then rank it on its own merits. Megaton Blower was the test case. It's
tagged `energy-removal` correctly, but the judge kept leaving it out for "discard energy from
their active pokemon".

**Why the judge left Megaton Blower out.** Its text is "Discard all Pokémon Tools and Special
Energy from all of your opponent's Pokémon, and discard a Stadium in play." Asked about this one
card with a reason (`probe.py`), Haiku said *partial* three times out of three: it's Special
Energy only, it hits every opponent's Pokémon rather than just the Active, and it discards other
things too. But when grading 30 effects at once at low effort, with no reasons, it skipped the
card every time.

**Also changed for these runs:**
- the Hawlucha label fix above;
- the evolve-from-deck rule dropped. The owner suggested this: those cards already have
  `evolution-accel`, and someone searching for a Pokémon from the deck wants it in hand. Finizen,
  Technical Machine: Evolution and Reuniclus then lose `pokemon-search` and stop counting for
  "search my deck for a pokemon".

All runs below keep the energy rule and Brilliant Blender tagged.

| Setup (no tag floor) | Runs | Perfect, each run | Megaton Blower ranked right | Wait (median) | Cost per search |
|---|---|---|---|---|---|
| Low effort | 3 | 35, 32, 35 | 0 of 3 | ~2.3 s | ~$0.0004 |
| Low effort + "all of the opponent's Pokémon includes the Active" | 1 | 33 | no | | |
| Low effort + "doing more than asked still counts" | 1 | 29 | no | | |
| Low effort + both lines | 1 | 31 | no | | |
| Low effort + a short reason for each effect | 1 | 33 | yes | ~2.6 s | ~$0.00044 |
| Low effort + any-card line | 3 | 36, 32, 33 | 0 of 3 | | |
| **Medium effort** | 4 | 37, 36, 35, 38 | 3 of 4 | ~2.9 s | ~$0.00044 |
| Medium effort + a short reason for each effect | 1 | 30 | no | ~3.3 s | ~$0.00054 |
| **Medium effort + any-card line** | 4 | 36, 37, 37, 37 | **4 of 4** | ~2.9 s | ~$0.00046 |
| *For comparison:* low effort + tag floor | 1 | 39 | yes | ~2.6 s | ~$0.0004 |

The any-card line: "An effect that can take any card (for example 'search your deck for a card'
or 'put cards from your discard pile into your hand') also counts for a search for one kind of
card, such as a Pokémon, Energy or Supporter."

What this shows:
- **More effort, not more rules.** At low effort every extra prompt line made things worse. The
  general ones ("all of the opponent's Pokémon", "more than asked") made the judge too generous
  everywhere: Mega Diancie ex and Full Metal Lab became exact for "prevent all damage". Medium
  effort is the one change that moved Megaton Blower without a floor. It also stopped Corviknight
  reaching exact for "metal pokemon that take less damage".
- **Asking for reasons didn't help** in the 30-effect window, at either effort, even though it
  worked for one card on its own.
- **The any-card line only helps at medium effort.** There it made the results steadier (36–37
  rather than 35–38) and fixed Megaton Blower in all four runs.
- **What still fails without the floor:** an "any card" card is still sometimes left out, by
  turns Brilliant Blender, Ciphermaniac's Codebreaking and Oinkologne (whose attack puts any
  cards from the discard pile into your hand). Once each: Banette ex and Xerosic's Machinations
  for "look at their hand and discard cards from it", Mega Diancie ex and Full Metal Lab at Partly
  for "prevent all damage", and Colress's Tenacity reaching exact for "find a supporter".
- **Identical runs differ by up to 3 searches** (low effort 32–35, medium 35–38). Medium + the
  any-card line varied by only 1. A single run can't separate two setups 1–2 apart.
- **The cost:** medium effort adds about 0.5 s and $0.00006 per search.

## Proposed direction: a tag for "any card" effects

Most of what still failed came from one rule in the tag definitions: "An effect that can take any
card counts" for every Pokémon, Energy and Trainer search or recovery tag. The tagger follows it.
The judge keeps refusing it: it won't call Pidgeot ex ("search your deck for a card") a real match
for "search my deck for a pokemon". The owner's idea is to give these effects a tag of their own,
so the kind-specific tags no longer have to cover them.

**Simulated in `eff3.py` (`anytag`):**
- Two new tags, following the existing deck / discard pile split:
  - `any-card-search`: "Take any card you choose from your deck, not limited to one kind,
    wherever it goes next: hand, top of the deck, or the discard pile." In the sample: Pidgeot
    ex, Ciphermaniac's Codebreaking and Brilliant Blender.
  - `any-card-recovery`: "Take any card you choose from your discard pile, not limited to one
    kind, wherever it goes next." In the sample: Oinkologne.
- "An effect that can take any card counts" removed from the six search and recovery
  definitions. Those four cards lose those tags and get the new one instead.
- No tag floor, no any-card prompt line. Kept: medium effort, the energy rule, the
  evolve-from-deck rule dropped (`noevo`).
- Two new test searches, labelled by Claude and still to be checked by the owner:
  - "search my deck for any card": real Pidgeot ex and Ciphermaniac's Codebreaking; Brilliant
    Blender ok.
  - "get any card back from my discard pile": real Oinkologne.

**Borderline cards.** Some cards the judge reasonably calls *partly* aren't real matches any
more:
- the any-card cards, for a search for one kind ("find a supporter from my deck");
- the evolve-from-deck cards (Finizen, Technical Machine: Evolution), for "search my deck for a
  pokemon";
- cards that get back one kind (Night Stretcher, Lana's Aid, Miracle Headset…), for "get any
  card back from my discard pile";
- cards that search for one kind (Ultra Ball, Pokégear 3.0…), for "search my deck for any card".

They could be labelled *wrong* (they must rank below every real match) or *ok* (ignored by the
score either way). Both were scored from the same runs:

| Borderline cards labelled | Perfect, each run (of 41) |
|---|---|
| wrong | 39, 38, 36 |
| **ok** | **41, 40, 38** |
| *For comparison, low effort, ok* | *38, 35, 39* |

**Where the gain comes from.** The judge's grades barely change with the tag. What changes is
what the labels demand:
- Without the tag, the any-card cards had to rank with the real matches for every kind-specific
  search. The judge disagreed, so those searches failed (Pidgeot ex for "search my deck for a
  pokemon", Oinkologne for "get energy back…").
- With the tag, they aren't real matches for those searches any more, so the same grades pass.
- Between the two rows above, the difference is exactly two searches in every run: "search my
  deck for a pokemon" (Technical Machine: Evolution at Partly) and "get any card back from my
  discard pile" (Night Stretcher and others at Partly).

So the tag doesn't make the judge smarter. It changes the rules to match how the judge, and
arguably a player, reads these cards, and it gives "any card" its own searchable tag. It's only
worth adopting if the owner agrees with those new rules. On the original 39 searches, with *ok*:
39, 38 and 36 per run.

With *ok*, the any-card cards no longer fail any search. Wait and cost are unchanged: median
~2.8 s, ~$0.00045 per search.

## Remaining slips and what was decided

A fourth run of the same setup (`seed1`) scored 39 of 41. Across all four runs, everything that
still failed was one of four cases. Three of them turned out to be answer-key questions, where
the judge's reading was fair:

| Search | Card | Failed | What happened | Decision |
|---|---|---|---|---|
| look at their hand and discard cards from it | Banette ex | 3 of 4 | Its attack reveals the hand and counts Trainers for damage. It takes no cards, so the judge left it out or called it *partly*. It was real only because `hand-disruption` covered "force a reveal". | Change the tag (below). Banette ex becomes *ok* for this search: it does the "look" half. |
| take extra prize cards | Mega Gengar ex | 1 of 4 | Its Ability makes the opponent take *fewer* Prizes. The judge left it out every run (rightly); it failed once, when Mega Hawlucha ex got a stray *partly*. | *ok* (partly). |
| prevent all damage done to my pokemon | Mega Diancie ex, Full Metal Lab | 1 of 4 | "Takes 30 less damage" was graded *partly*. Fair, and Empoleon ex's "60 less damage" was already *ok*. | *ok* (partly). |
| discard energy from their active pokemon | Megaton Blower | 1 of 4 | A real judge miss: it discards Special Energy from all their Pokémon. Right in about 10 of 12 medium-effort runs. | Accepted for now. |

**Asking the judge twice, not adopted.** Pairing the four cached runs and keeping each card's
better grade scored 41 of 41 for all six pairs, Megaton Blower included, with no harm from the
extra *partly* grades. It would double the judge cost (to about $0.0009 per search) for about
the same wait. Not adopted for now, and four runs is a small sample.

**`hand-disruption` without "force a reveal".** The definition was "Shrink, shuffle away, or
force a reveal of the opponent's hand." The owner's view is that only looking at the hand isn't
disruption. The new wording, chosen by the owner:

> Take cards out of the opponent's hand: discard them, put or shuffle them into their deck, put
> them onto their Bench, or swap them for other cards. Shuffling their whole hand away counts too.
> Only making them reveal it, with no cards taken from it, isn't hand disruption.

Checked before choosing:
- **Card list.** In the trial 2 and trial 3 samples, Banette ex is the only card tagged for the
  reveal alone. In the full card list (about 2,900 distinct cards), about 17 effects only look at
  the hand: plain reveals (Pikachu, Espurr, Drowzee, Hoothoot, Shinx, Yanma), damage per card
  (Banette ex, Gengar, Whimsicott ex, Beautifly), draw per card (Emma, Clive) and copying a
  Supporter (Mr. Mime).
- **The real tagger** (Sonnet 5.5, the v6 prompt with only this definition changed,
  `hdtag.py`), on 19 hand-related cards, once per wording:
  - Cards that discard, shuffle away or bottom-deck cards from the hand kept the tag under every
    wording: Eri, Mega Absol ex, Xerosic's Machinations, Judge, Aipom, Energy Swatter, Watchog,
    Gothitelle.
  - The look-only cards lost it, as intended: Banette ex, Beautifly, Clive, Emma, Mr. Mime,
    Pikachu, Whimsicott ex.
  - Lickitung and Mandibuzz (Basic Pokémon from their hand onto their Bench) and Team Rocket's
    Bother-Bot (swaps a card from their hand with a Prize) were tagged before only for the reveal.
    A stricter wording ("Shrink or shuffle away… only revealing it isn't hand disruption")
    dropped them. The wide wording above keeps them.
  - The definition's example cards (Grabber, Krokorok) both take cards from the hand, so they
    still fit.
- **The parse.** No parse test depends on the reveal: the hand-disruption tests are "discard
  cards from their hand" and "shuffle their hand into their deck". A search like "look at my
  opponent's hand" will now get no tag and rely on meaning search.

**Result.** With the three *partly* relabels, the new wording given to the judge, and Banette ex
retagged (`handwide partly`), the four runs scored **41, 41, 41 and 40** of 41. The miss is
Megaton Blower in `seed3`.

**What adopting all this takes** (done as taxonomy v7 on the `taxonomy-v7` branch, see
[`tag-taxonomy-v7.md`](tag-taxonomy-v7.md), and checked live in [trial 4](trial-4-run.md)):
- a new taxonomy version: the two any-card tags, the sentence removed from the six definitions,
  the evolve-from-deck rule dropped, the new `hand-disruption` wording, and the affected cards
  re-tagged. This replaces the Brilliant Blender tagging fix, since Blender would get
  `any-card-search`;
- the parse giving searches like "search my deck for any card" the new tag;
- the trial labels: the borderline cards above, Banette ex, Mega Gengar ex, Mega Diancie ex and
  Full Metal Lab become *ok* for the searches named.

## Open questions for the next session

1. **Tag floor or not?** The owner prefers not. With the any-card tag the floor isn't needed
   (see [Proposed direction](#proposed-direction-a-tag-for-any-card-effects)). The notes below are
   from before that follow-up. The floor fixes every tag-rule case, but the Partly tier gets noisier: 22
   wrong cards against 5. The noise comes from searches narrower than their tag. For example,
   every `draw` card becomes Partly for "draw until I have a certain number of cards", and every
   status card for "put their active pokemon to sleep". Options:
   - accept it, since Partly is the lower-confidence tier;
   - floor only for cards carrying *all* of the search's tags;
   - show the tag-only cards in their own "has this tag" group;
   - give the judge each effect's tags.
2. **Run-to-run noise.** Haiku doesn't give identical answers twice. Measured in the follow-up:
   identical runs differ by up to 3 searches. Repeat any setup with `seed2`, `seed3`, … before
   trusting small gaps. The main results table above is single runs.
3. **Labels to check:**
   - Corviknight for "metal pokemon that take less damage". It prevents *all* damage after a KO.
     The judge calls it exact at low effort and partial at medium. Should it be real or ok?
   - (Resolved: Mega Hawlucha ex is no longer a real match for "attacks that flip coins".)
   - Colress's Tenacity still needs removing from "find a supporter from my deck" in
     `trial-3-sample.json`.
   - The two new any-card searches and the borderline cards (see
     [Proposed direction](#proposed-direction-a-tag-for-any-card-effects)).
   - (Resolved: Banette ex, Mega Gengar ex, Mega Diancie ex and Full Metal Lab become *ok*; see
     [Remaining slips](#remaining-slips-and-what-was-decided). Xerosic's Machinations stays real
     for "look at their hand and discard cards from it": it takes cards from the hand.)
4. **The taxonomy change.** Done together as taxonomy v7 (`taxonomy-v7` branch): the any-card
   tags, the evolve-from-deck rule dropped, the new `hand-disruption` wording, and the labels in
   `trial-4-sample.json`. [Trial 4](trial-4-run.md) ran it: every change came out as intended
   after one more `pokemon-search` wording fix, 25 of 26 searches were right, and the parse eval
   got every query right.
5. **Why the tagger missed Brilliant Blender.** (Resolved in trial 4: it gets `any-card-search`.)
6. **The full catalog.** Fable counted the full catalog: 2,792 unique cards, 3,245 effects and
   4,823 sentences. Ignoring names and numbers, only about 1,570 effects and 1,800 sentences are
   distinct. Generic sentences repeat a lot: "Flip a coin." is on 265 cards and "Then, shuffle
   your deck." on 254. Merging identical effects (and showing one representative line *with*
   its attack name and cost) could let one 30-effect window cover many more cards. It isn't
   needed on this sample, but it may be needed there.
7. **When the window overflows.** Ideas from this session, not tested:
   - judge more batches of 30 in parallel;
   - judge more only when the first batch is mostly exact or partial;
   - log searches that overflow as candidates for new tags.
8. **How this fits the proposal and ADR-0001.** The proposal ranked by cosine and drew tiers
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
python eff3.py <checkout> 30 medium tags energy fixtags noevo anycard      # best without the floor
python eff3.py <checkout> 30 medium tags energy noevo anytag anyok relok   # the any-card tag
python eff3.py <checkout> 30 medium tags energy noevo anytag anyok relok handwide partly   # + slip decisions
```

The arguments after the checkout are the window size, the Haiku effort, then any of:
- `tags`: add tag matches to the window;
- `energy`: the energy rule;
- `floor`: the tag floor;
- `fixtags`: Brilliant Blender tagged;
- `noevo`: drop `pokemon-search` from evolve-from-deck cards (and from those searches' labels);
- `anycard`: the any-card prompt line;
- `anytag`: the any-card tags simulated, plus the two new searches (a fourth group, "anytag");
- `anyok`: the any-card cards are ok rather than wrong for kind-specific searches;
- `relok`: the other borderline cards are ok rather than wrong (evolve-from-deck cards for
  Pokémon searches, kind-specific cards for the two any-card searches);
- `handwide`: the new `hand-disruption` wording given to the judge, Banette ex without the tag,
  and *ok* for hand-disruption searches;
- `partly`: Mega Gengar ex and Mega Diancie ex / Full Metal Lab *ok* for the two searches above;
- `allopp`, `super`: the two rejected general lines ("all of the opponent's Pokémon", "more
  than asked");
- `reason`: ask for a short reason per effect (rejected);
- `rules2`: the rejected prompt rule;
- `hawfix`: the Hawlucha label fix (now also in `untagged.json`, so it changes nothing);
- `seed2`, `seed3`, …: a fresh run instead of the cached answer, for measuring noise.

Rows printed with `FAIL` are the searches that weren't perfect.

Other scripts:
- `show.py <checkout> "<search prefix>" <eff3 arguments>` lists one search's top cards with
  their grade and meaning score;
- `probe.py <checkout>` asks Haiku about Megaton Blower alone, with reasons (not cached);
- `hdtag.py <taxonomy-v6 checkout> <.env path> <cards.json>` runs the real tagger on a list of
  cards (name and canonical text, from the trial database) under the old and both new
  `hand-disruption` wordings, and prints which got the tag. It caches to `hdtag_cache.json`;
- `union2.py <checkout> <eff3 arguments>` scores "ask the judge twice": every pair of the four
  cached runs, keeping each card's better grade, with the slip cards *ok*;
- `evotag.py <taxonomy-v7 checkout> <.env path> <cards.json> [runs]` runs the real tagger on
  evolve-from-deck cards and Pokémon searchers under the first v7 `pokemon-search` wording and the
  fixed one (trial 4), and prints which got `pokemon-search`. It caches to `evotag_cache.json`;
- `fixcmp.py` rescores the reranker + card judge with the label fix.
