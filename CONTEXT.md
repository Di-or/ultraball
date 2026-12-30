# Ultraball

A conceptual-search Pokémon TCG deckbuilder: describe what a card *does* in natural language and get matching, Standard-legal cards back. This glossary fixes the language the design and code share.

## Language

### Catalog

**Printing**:
A single physical publication of a card in one set — the unit TCGdex returns, identified by its set + number (e.g. `swsh1-178`). The same card reprinted in another set is a *different* printing with its own rarity, art, images, and regulation mark.
_Avoid_: card (when precision matters), variant.

**Card entity**:
The logical card shared across its printings — genuine reprints that play identically collapse to one entity (keyed by `dedupe_key`). Enrichment (tags + embedding) operates on the entity, so identical reprints are tagged and embedded once. Note: the entity is **not** the deck-construction unit — the 4-copy rule operates on the printed **Name** (see below), which is coarser than the entity.
_Avoid_: unique card, oracle card.

**`dedupe_key`**:
The computed `normalize(name + rules_text)` that identifies one unique card entity. It groups genuine reprints, collapses duplicate search hits to one representative, and is the key enrichment runs against (once per unique text, not per printing). Finer than **Name**, which keys on the printed name alone.
_Avoid_: entity id, card hash.

**Name (4-copy key)**:
The full printed `name` string (normalized) — the deck-construction unit for the 4-copy rule, and coarser than `dedupe_key`. Two "Riolu" printings with different attacks are distinct entities but share the name, so they are capped at 4 combined; "Charizard ex" and "Larry's Dunsparce" are distinct names from "Charizard" and "Dunsparce", so 4 each. Basic Energy is exempt.
_Avoid_: card name (when the 4-copy sense matters), title.

**Representative printing**:
The single printing per `dedupe_key` that stands for the card entity: filters on the card's text read it, rankings order it, and it is the one shown unless a filter about a printing leaves it out (see **Candidate pool**). It is the one with the newest regulation mark, then the newest release date, then one with an image, then the printing id as a stable tie-break. The regulation mark leads because it is the real time signal — marks advance monotonically, so the newest-mark printing carries the newest legality and reflects errata — while release dates are unreliable for promos (a promo set shares one series-wide date). Distinct-effect cards are already distinct `dedupe_key`s, so this only ever collapses genuine reprints. The art of a printing without an image, the representative included, falls back to the first printing in that order that has one: every printing shows the same card, and TCGdex leaves whole promo sets without art.
_Avoid_: canonical printing, primary printing.

**Catalog layer**:
The abstraction that isolates the rest of the app from TCGdex's shape — the only code that knows TCGdex exists. It ingests printings, keeps a raw snapshot, and projects them into the app's own schema.
_Avoid_: data layer, TCGdex client, importer.

**Errata reconciliation list**:
A curated mapping that unifies printings whose *text* diverges but which the game treats as one card (mostly Trainers corrected by official errata), so they resolve to a single card entity rather than being mistaken for distinct cards.
_Avoid_: errata table, corrections.

**Catalog override**:
A hand-kept fix to one printing's TCGdex data (e.g. missing English effect text, a malformed regulation mark, missing card art — an `image` override may be any complete image URL, hosted anywhere), keyed by printing id and applied by the catalog layer during ingest, so the rest of the app only ever sees the corrected printing. An override always wins over TCGdex; each ingest reports overrides where TCGdex now supplies its own value ("same" → redundant, "differs" → review), and deleting the entry is how TCGdex takes over. Distinct from the **Errata reconciliation list**: an override corrects one printing's data, the errata list declares two different texts to be one card.
_Avoid_: patch, manual fix, data correction.

**Textless printing**:
A non-Energy printing with no rules text (no effect, attacks or abilities) — usually a card in a set TCGdex hasn't finished filling in. Its `dedupe_key` would be its name alone, which never matches the real card's, so it is stored as a printing but gets no card entity: never sent for enrichment, never returned by search. When TCGdex fills in the text, the next ingest gives it a real `dedupe_key` and it joins the corpus automatically. Energy is exempt: Basic Energy has no text by nature, and a Special Energy missing its text fails safe as an ordinary card (see **Basic Energy exception**). A safety net behind **Included sets** and **Catalog overrides**, which are the main controls.
_Avoid_: blank card, empty printing.

**Included sets**:
The explicit list of sets the catalog ingests. A set joins only by a deliberate addition, once TCGdex has filled it in well enough that any remaining gaps can be closed with catalog overrides — TCGdex publishes new sets partially filled (missing text and regulation marks) and completes them over the following weeks.
_Avoid_: set allow-list, supported sets.

**Excluded sets**:
Sets left out of the catalog for good because they are legal in no format (My First Battle, the 30th Celebration Classic Collection). Never ingested, even if listed among the **Included sets**; any of their printings already stored are removed on the next build, along with the enrichment of card entities left with no printings.
_Avoid_: blocked sets, deny-list.

**Excluded printings**:
Single printings left out of the catalog for good because they aren't playable cards (Pikachu at the Museum, whose attack searches your real-life collection). Like the **Excluded sets**: never ingested, removed on the next build if already stored, along with the enrichment of card entities left with no printings.
_Avoid_: blocked cards.

**`sub_category`**:
The `{ex, mega, ace-spec}` array derived at ingest from a printing's name and rarity. Encodes **mega ⊂ ex in the data itself** — a Mega card carries `["ex", "mega"]` — so the gate filters it with plain array overlap (§ Candidate pool) and never needs special-case logic to make "ex" also match Mega cards.
_Avoid_: subtype, card tier.

### Legality

**Regulation mark**:
The letter stamped on a card (e.g. `D`, `H`) that TCGdex exposes as `regulationMark`. The primary determinant of Standard legality: cards rotate out by mark.
_Avoid_: block letter, rotation letter.

**Standard-legal**:
Whether a card may be played in the Standard format *right now* — computed by this project from the regulation mark against the current allowed range, minus the ban list, with basic Energy always legal. Not taken from TCGdex's `legal.standard`, which is kept only as a reconciliation signal.
_Avoid_: legal, tournament-legal.

**Basic Energy exception**:
Basic Energy cards are Standard-legal in every rotation regardless of regulation mark, and are exempt from the 4-copy deck rule. Identified as an Energy card that has no effect text **and** whose name matches the basic pattern ("Basic <Type> Energy" / "<Type> Energy", for one of the 8 tray types); both must hold, so a Special Energy missing its text fails safe as an ordinary card. TCGdex's energy-type field is *not* used — it labels Basic Energy and many Special Energies alike. (Special Energy is *not* basic — it flows through the normal corpus, search, and 4-copy rule.)
_Avoid_: energy exemption.

**Ban list**:
The small, project-maintained set of specific cards disallowed in Standard despite an otherwise-legal regulation mark. An input to the Standard-legal computation.
_Avoid_: banlist, restricted list.

**Rotation**:
The periodic advance of the allowed regulation-mark range that drops the oldest marks from Standard. Handled by editing one config value and re-deriving Standard-legal — never by hand-flipping individual cards.
_Avoid_: format rotation, cutoff change.

### Enrichment

**Functional tag**:
One of the 38 enum-constrained, effects-only labels (in 7 families, which only group them for reading) describing what a card *does* — e.g. `acceleration`, `draw`, `gust`. The shared vocabulary produced by the enrichment pass and emitted query-side by the parser; the user-facing "what it does" layer. The player can also pick them as filters, worded for players ("Search Pokémon", not `pokemon-search`): see **Filter panel**. A typed search never picks one (ADR-0001). Multi-label and versioned by `taxonomy_version`.
_Avoid_: keyword, category, attribute.

**Canonical card text**:
The deterministic, effect-bearing serialization of a card (per `dedupe_key`) that is both the enrichment input and the `dedupe_key` source — one function, so enrichment input and card identity never drift. Keeps names and numbers (the model needs them to reason); excludes flavor text and filter-gate scalars (`hp`/`types`/`retreat`). Energy symbols in effect text (`[R]`, `{R}`) are written as type names (`Fire`), so reprints that differ only in notation stay one entity.
_Avoid_: card text, raw text, prompt input.

**Normalized mechanical description**:
The abstractive, identity-and-magnitude-stripped, type-preserving paraphrase of a card's effect that is embedded for semantic search. Strips proper names and numeric magnitudes; keeps game vocabulary and the energy types named *inside* an effect (a Pokémon's own type is stripped — that is a filter-gate attribute). Internal only — never shown to users.
_Avoid_: summary, cleaned text, description.

**Enrichment identity**:
The basis for skipping vs re-running enrichment: `dedupe_key` row presence plus one global `(taxonomy_version, prompt_version)` stamp. Strictly input-based (changed text ⇒ new `dedupe_key` ⇒ auto re-enriched), because temperature-0 output is not bit-deterministic. Legality changes are *not* an enrichment trigger.
_Avoid_: content hash, cache key.

**`card_enrichment`**:
The per-unique-text state table keyed by `dedupe_key`: `tags`, `normalized_description`, `suggested_new_tag`, `rationale`, the version stamps, `status`/`batch_id` (resumability), and the `vector(1024)` embedding. Separate from `cards` because enrichment is once-per-text while `cards` is once-per-printing.
_Avoid_: tags table, embeddings table.

**Effect vectors**:
One `voyage-4-large` embedding per distinct *sentence* of the catalog's effects (`effect_sentence_vector`), which the judged search compares a query with. An effect is one line of the canonical card text after the name with at least 20 characters of its own; its sentences leave out the attack/Ability header and reminder text in brackets. An effect is as close as its closest sentence, a card as its closest effect. Built from card text alone, so they don't depend on tagging. Separate from the one `card_enrichment` vector per card, which embeds the normalized description.
_Avoid_: card embedding, chunk vectors.

### Quality validation

**Gold set**:
The ~120-card, human-hand-labeled, hard-case-stratified reference set — the ground truth against which both the enrichment taggee and the judge are scored. Over-samples multi-tag cards, slippery families, and `suggested_new_tag` cases, with a few vanilla cards as negative controls.
_Avoid_: test set, sample.

**LLM-as-judge**:
(Checks the *tags*, offline. The model that reads cards during a search is the **search judge**, § Retrieval.) An independent, cross-family model (an OpenAI flagship reasoning model) that re-tags every unique text and rubric-grades the descriptions, feeding the disagreement queue. Cross-family so its errors decorrelate from the Claude Sonnet 5.5 taggee; itself validated against the gold set before being trusted at scale.
_Avoid_: validator, grader, second model.

**Hero set**:
~15–20 iconic cards that must be tagged perfectly — a zero-tolerance ship canary. One miss blocks the ship regardless of aggregate metrics.
_Avoid_: smoke test, examples.

**Judge-trust gate**:
The ≥ 0.90 judge-vs-human agreement threshold on the gold set, below which the judge's at-scale verdicts are not trusted and more cards are hand-reviewed.
_Avoid_: judge threshold.

**Disagreement queue**:
The capped (~50–100), importance-ranked set of enrichment-vs-judge tag disagreements that a human adjudicates — the scarce-human-effort step.
_Avoid_: review queue, conflict list.

**Confusion pair**:
A systematically mislabeled tag pair (e.g. `gust`/`switch`, `draw`/`search`) surfaced by validation; drives tag-definition sharpening and a `prompt_version` bump.
_Avoid_: error pair.

### Retrieval

**Parse object**:
The `{filters, concept, concept_rewritten, tags}` output of the single parse call. `filters` = the closed, enum-enforced hard-gate zone, holding only what the text states (a text that names no format states none), shown as **search labels**; `concept` = residual natural-language intent (kept for fall-through logging + cache); `concept_rewritten` = the mechanical, card-text-register string that gets embedded; `tags` = query-side functional tags, which pick cards for the search judge and drive the tag-match path.
When a search names no kind of card ("items that recover stuff from my discard"), the parse gives only `any-card-search` or `any-card-recovery`. Code then adds the Pokémon, Energy and Trainer tags for the same place, unless one of them is already there or the player wrote *any*, *anything*, *whatever*, *whichever*, *every*, *specific* or *exact*. The search judge then reads the player's own words in place of `concept_rewritten`, which often says "any card"; the embedding still uses `concept_rewritten`. The parse cache keeps the parse object without the added tags. If the parse fails, the search matches the text against card names, within the Filter panel's filters, and the page says so.
_Avoid_: query object, parsed query.

**Query/passage asymmetry**:
Passages (card descriptions and effect sentences) are embedded `input_type=document` offline; queries are embedded `input_type=query` on the request path. Passages use `voyage-4-large` and queries `voyage-4`; the voyage-4 series share one embedding space and are retrieval-tuned to land the two in the same neighborhood — the mechanism that makes a rewritten concept match real card text.
_Avoid_: query encoding.

**Candidate pool**:
The gated set — every card entity that matches both the text's filters (its **search labels** that are on) and the **Filter panel**, facets included. A card has to carry every functional tag picked in the panel; an `any-card-search` card also counts for `pokemon-search`, `energy-search` and `trainer-search`, but not the other way round, and the same for recovery. A card that isn't tagged yet, or whose tagging failed or is still running, carries none; one waiting for repair counts with its valid tags. The filters about a printing (Standard, set, regulation mark, rarity) match when one printing of the card meets all of them, from the text and the panel together; every other filter is about the card's text and reads the **Representative printing**. The result shows the printing that matched, the best in representative order if several did: its art, what "Add to deck" adds, and the art card detail opens with. It is picked when a page is built, never cached. The judged search picks the cards to read from it, and in the fallback ranking both paths rank within it (RRF is only well-defined over a shared candidate set).
_Avoid_: result set, filtered set.

**Judged search**:
How a query with a `concept_rewritten` is ranked. The likeliest cards of the candidate pool go to the search judge in rounds, and its scores decide what is shown and in what order; a card scoring under 0.2, or never read, is hidden and not counted in `total`. With a tag, the opening round is the cards of the 30 closest effects plus every card carrying a query tag (and, for a Pokémon, Energy or Trainer search, every `any-card-search` card), and it is the only round unless three clear matches (0.9 and up) lack the tag. Otherwise **shifted rounds** follow: 30 unread cards at a time, closest to the query vector moved toward the matches and away from the misses, until two weak rounds in a row or 300 cards. The whole list is cached, so another page never judges again; filters count only through the candidate pool they leave, so two ways of setting the same filters share one list. When a search label is off, the judge reads the parse's `concept` in place of the player's words, so it never hears of the filter that was turned off. If the opening round or the query embedding fails, the search uses the **fallback ranking** (semantic search, tag-match path, RRF merge) instead, which has no Exact or Partly.
_Avoid_: reranking, AI search.

**Search judge**:
Gemini Decision 2, reading two whole cards per question during a search. A card's score is its chance of doing what the player asked: P(both) + P(that card). Not the LLM-as-judge that validates tags.
_Avoid_: reranker, grader.

**Exact / Partly**:
The two groups a judged search shows: Exact from a score of 0.85, Partly from 0.2. Only a label on the score; the 0.9 that steers shifted rounds is separate.
_Avoid_: tiers, confidence levels.

**Semantic search**:
The fallback path that ranks pool cards by cosine distance between the query vector and each card's `card_enrichment` vector (its normalized mechanical description). The judged search uses effect vectors instead.
_Avoid_: vector search.

**Tag-match path**:
The fallback path that ranks pool cards by query-tag overlap count (any-of, require ≥ 1), not Jaccard (which would penalize richly-tagged staples). Precise on anticipated concepts; goes quiet on un-tagged ones, letting semantic carry them. Also how a search with tags but no concept is ranked. Tags added to a search that names no kind of card (see Parse object) count like parsed ones. The judged search uses tags only to pick cards to read, not to rank them.
_Avoid_: tag search, tag filter.

**RRF merge**:
The fallback ranking for a query with both a concept and tags: combines the semantic and tag-match paths. Cards are grouped by how many query tags they carry, most first, so a full tag match always outranks a partial one and a partial one outranks a card with none. Within a group: equal-weight Reciprocal Rank Fusion (`score = Σ 1/(60 + rank)`) by rank position only — no score normalization across the two incomparable scales. Cards in one group share a tag rank, so meaning decides their order, not release date. Final tie-break: cosine distance ascending, then `dedupe_key`.
_Avoid_: score blending, weighted merge.

**Matched signals**:
The per-result structural provenance exposed to the UI — `matched.tags` (which query tags the card carries) and `matched.semantic` (whether closeness of meaning surfaced it: in a judged search, the card was among the closest effects or in a shifted round). They say why a card was considered; Exact / Partly says how well it fits. Nearly free; makes conceptual search legible. Not the cut per-result LLM "why it matched" explanation.
_Avoid_: match reason, explanation.

**Keyword search**:
The Filter panel's "Card name or text" box: a filter that keeps the cards containing every typed word, in any order. It looks in the card's name, its Ability and attack names and the text of every effect (`cards.keyword_text`), not in the labels, Energy costs and printed damage that the canonical card text also holds. A typed word matches the start of a word on the card; case, accents, apostrophes and punctuation don't count, a hyphen separates words, and symbols such as `%` are plain text. It calls no model. Like every filter it narrows the candidate pool, so a concept search ranks only what it leaves. With no concept search the closest matches come first: the exact name, then every word in the name, then the words together and in order in one name or effect, then the rest, each A→Z. Not the name matching used when the parse fails (see Parse object), and not a functional tag.
_Avoid_: text search, name search.

**Faceted mode**:
The empty-concept-and-empty-tags path: the gate only, no ranking, sorted name A→Z, or closest match first when a keyword is set (see Keyword search). Reached with an empty search box (the Filter panel alone, its keyword included) or with a text that only states filters (its search labels and the panel together). A plain conventional browse — the same components as conceptual search with the concept path turned off.
_Avoid_: browse mode, filter-only search.

### Frontend

**Filter panel**:
The standing, always-usable structured-filter controls, across the top of the main column under the search box: an "Include non-Standard cards" checkbox (unchecked = Standard-only), a single-select category pill row (Any, Pokémon, Trainer, Special Energy — Special Energy is folded in, setting `category: "Energy"` and `energy_type: "Special"`; a lit pill goes back to Any), per-category chip rows (Pokémon stage and ex/Mega; Trainer type and ACE SPEC), Type, HP / retreat ranges, the Attack box, set, plus the UI-only facets: `regulation_mark`, `rarity`, the "Card name or text" box (see **Keyword search**) and **Advanced filters**: the functional tags, a row of chips per family, in a section that starts closed. The picked ones always show beside its button, each with a × to remove it. Only the player changes it: the filters a typed search states show as **search labels** instead, and a card has to match both. Type takes one value, and so does the ex / Mega / ACE SPEC group; regulation mark and rarity take several, of which a card needs one; functional tags take several, of which a card needs all. When no card at all has every picked tag, the page says "No card has all of these effects". The set and rarity choices come from the catalog (`GET /sets`, `GET /rarities`), rarities spelled as stored. Which printing has to match is under **Candidate pool**. Changing category clears any panel filter that can't apply to the new category, never a label, the keyword or a functional tag. Edits run nothing until the player presses **Search** (or Enter in the search box or the keyword box), which runs the text and the panel together; another page continues the last search that ran, and everything is locked while a search runs. **Clear filters** resets the panel to Standard only, the keyword box and the functional tags included, **Clear search** empties the search box and its labels, and neither runs a search. The **Attack box** holds an Energy-cost and a damage range with one rule: a single attack has to match everything set in it, plus the attack limits of the search labels, while everything outside it describes the whole card. Damage is the printed number (`120+` counts as 120), and each result tile names the attacks that matched.
_Avoid_: sidebar, facets panel.

**Search label**:
A filter the typed search states, shown under the search box ("From your search: Fire, HP over 100"). One per filter: attack cost and attack damage each get their own, a list is one label ("Fire or Water"), and Special Energy is one. Standard is a label only when the text says it, never because it is the default. A label works alongside the **Filter panel**: both apply, neither changes the other, and a note says when both set the same thing. Its × crosses it out and clicking again brings it back, from the next Search on; it stays off until the text changes.
_Avoid_: concept label, chip, tag (a functional tag is something else).

**Deck panel**:
The always-visible live decklist, a column beside the search results: grouped Pokémon / Trainer / Energy sections of image tiles, one per deck line (one exact printing), with a count badge and steppers. A tile shows that printing's art, else a same-text printing's (resolved by the backend for every add path), else the placeholder; Basic Energy shows its Energy symbol. Plus a readout header (count `n/60`, P·T·E tallies, legality light, violations) driven entirely by the debounced server-side `validate` report — no rules logic on the client.
_Avoid_: deck sidebar, cart.

**Basic-Energy tray**:
The fixed, uncapped, always-legal basic-Energy palette of 8 types (Grass, Fire, Water, Lightning, Psychic, Fighting, Darkness, Metal; Dragon and Colorless never had a Basic Energy, and Fairy is out of rotation) docked near the deck panel, outside the searchable enriched corpus. Each type is always one fixed printing, `MEE 1`–`MEE 8` (Mega Evolution Energy, in that type order), as PTCGL writes it (`Lightning Energy MEE 4`); import maps any Basic Energy line to the MEE printing of its type, so export writes only these. Click to add; never flagged. Distinct from Special Energy, which lives in the normal corpus.
_Avoid_: energy picker, energy list.
