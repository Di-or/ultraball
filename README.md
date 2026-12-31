# Ultraball

A conceptual-search Pokémon TCG deckbuilder. See `pokemon-deckbuilder-context-upd.md` for the project concept and architecture, and GitHub Issues for specs and tickets.

## Running locally

```
docker compose up
```

FastAPI serves on `http://localhost:8000`; `GET /health` returns `{"status": "ok"}` once the app can reach Postgres.

## Seeding dummy data

The real TCGdex ingest isn't built yet, so a fresh database is empty. With `docker compose up` running, load a few made-up sets, cards, enrichments and embeddings:

```
uv run python -m scripts.seed_dummy
```

It connects to Postgres on `localhost:5432` (the port `docker compose` publishes) unless `DATABASE_URL` says otherwise. Safe to run more than once, but it refuses to run if the database already holds real (non-dummy) sets. To go back to real data only, reset the volume with `docker compose down -v`. Search results from the fake data aren't meaningful.

## Hosted models

Copy `.env.example` to `.env` and fill in the keys. Search uses three: `OPENAI_API_KEY` (parses the query, on OpenAI's Fast mode), `VOYAGE_API_KEY` (embeds it) and `GEMINI_API_KEY` (the search judge, which reads cards and sorts them into Exact and Partly). Judging takes about 9,000 Gemini tokens a search; the result is stored, so paging or repeating a search costs nothing. Without `GEMINI_API_KEY`, or when Gemini fails, concept search still works on the fallback ranking (tags and meaning), without the two groups. `ANTHROPIC_API_KEY` is only for building the catalog.

Fast mode answers a parse in about 1.1s instead of 2s, at exactly twice the [Standard price](https://developers.openai.com/api/docs/pricing): by estimate, 1,000 new searches cost about $0.24 instead of $0.12 when the prompt is cached, and up to $1.20 instead of $0.60 when it isn't. A repeated search uses the stored parse and costs nothing. OpenAI may still serve a request at Standard speed and price, which the app logs as a warning. To turn Fast mode off, set `_PARSE_SERVICE_TIER` in `app/clients/parse_client.py` to `"default"`.

## Building the catalog

The runner builds the real catalog from TCGdex: it ingests every **Included set** (`app/catalog/included_sets.py`), removes any printings of the **Excluded sets** and any **Excluded printings** (and the enrichment of card entities left with no printings), and prints the Catalog override report, then submits tagging batches for new, changed, failed and `needs_repair` card entities, waits for them and applies them, and finally embeds every card entity that has a normalized description but no vector, plus every new effect sentence (the effect vectors concept search picks cards by). It prints a summary of each step as it goes.

```
uv run python -m scripts.build_catalog
```

It writes to `DATABASE_URL` (the local Postgres by default) and spends real money: it needs `ANTHROPIC_API_KEY` (or `CLAUDE_API_KEY`) with Console credits and `VOYAGE_API_KEY`. The full catalog costs about $4.50. Run it in its own terminal, not inside an agent session. The tagging batch usually takes minutes to an hour, but can take up to 24h.

Every step is idempotent, so re-running is safe: it only tags cards whose text is new or changed (plus failed and `needs_repair` ones), only embeds cards without a current vector and effect sentences it hasn't seen, and after a crash it first finishes any batch still in flight (applying it under the version stamp it was submitted with). Re-tagging `needs_repair` cards on every run means a card that keeps failing is paid for again each time; at about $0.0014 a card that's negligible, but check the listed `needs_repair` cards rather than re-running in a loop. To add a set, add its id to `INCLUDED_SETS` and run it again.

To run on just some printings (the 72-card trial), pass their printing ids. The run is then limited to those printings' sets, and tagging and embedding to their card entities:

```
uv run python -m scripts.build_catalog --printings sv06.5-047 sv01-196
uv run python -m scripts.build_catalog --printings-file printings.txt   # whitespace-separated ids
```

The 72-card trial's printing ids are in `research/trial-72-printings.txt`. After a trial run, `uv run python -m scripts.trial_check` compares each sample printing's tags with the previous batch and runs the trial's 18 live searches, as typed and over all formats (results in `research/trial-run.md`).

**Reviewing the tags.** Once the run is done, write the owner-review page from the database:

```
uv run python -m scripts.tag_review                       # writes tag-review.html (git-ignored)
uv run python -m scripts.tag_review --out ../tag-review.html
```

It prints the counts the run write-up quotes (per status, per tag and "No tags", per review priority, `suggested_new_tag`) and writes one self-contained page listing every card entity: its printings, sets, image, the canonical card text the model was given, its tags or a "No tags" marker, rationale, suggestion, status and stamp. Likely problems come first (not done, then no tags despite effect text, then a suggested new tag). The page filters by tag, category, set, status, suggestion, priority and review state, searches name and card text, groups cards by tag, and shows each tag's definition from `TAG_DEFINITIONS`. Each card can be marked Correct / Wrong / Unsure with a note, and the marks exported as JSON or CSV. Published as a claude.ai artifact, it keeps marks in the artifact's database (declare `db`, `user` and `downloads` capabilities on it); opened as a local file, in the browser. Marks are keyed by card entity, so regenerating the page after a re-tag keeps them. A claude.ai artifact can't load remote images, so there each card links to its TCGdex image; opened locally, the thumbnails load in place.

**A database from before the effect vectors** needs one full run of the runner. Until at least 80% of the effects being searched are embedded, concept search uses the fallback ranking. After that, a newly ingested card can only be found through its tags until its effects are embedded at the end of the run.

`uv run python -m scripts.judged_search_check <ranking-eval folder>` runs the owner's labelled searches through the app and compares them with the labels (last results: `research/judged-search-check.md`). It calls the hosted models.

**After a version bump, concept search is weaker until the run finishes.** Submitting a tagging batch clears each re-tagged card's tags and vector. Until the runner finishes, a judged search finds those cards only by the meaning of their effects, and the fallback ranking doesn't find them at all; plain filtering and browsing are unaffected. Most of that time is the tagging batch. Deploy order doesn't avoid it, because the app and the runner read the same version constants. The routine is: **bump the version, then run the runner straight away.** The runner prints this reminder whenever it submits a batch.

## Development

```
uv sync
uv run pytest
```

Tests drive the app through the FastAPI test client against a real, containerized Postgres+pgvector instance (via `testcontainers`) — no hosted model provider calls. `ParseClient`, `EmbeddingClient` and `JudgeClient` (`app/clients/`) are the seams hosted models plug into; tests use the canned stubs in `tests/stubs.py`.

## Frontend

```
cd frontend
npm install
npm run dev
```

Vite serves on `http://localhost:5173` and proxies `/search`, `/cards`, `/decks`, `/energy`, `/sets`, `/rarities` to the FastAPI backend on `:8000` (`docker compose up` in another terminal). `npm run typecheck` and `npm test` (Vitest) run the frontend's own checks.
