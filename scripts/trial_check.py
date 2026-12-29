"""Judge a trial run once `scripts.build_catalog` has run on its printings.

    uv run python -m scripts.trial_check
    uv run python -m scripts.trial_check --sample research/trial-2-sample.json
    uv run python -m scripts.trial_check --sample research/trial-3-sample.json
    uv run python -m scripts.trial_check --sample research/trial-4-sample.json
    uv run python -m scripts.trial_check --sample research/trial-5-sample.json

With no option it judges the 72-card trial (issue #119): it reads the trial database
(DATABASE_URL) and compares each sample printing's card entity with the previous live batch
(`research/pre-tagging-pipeline-check-raw.json`). With `--sample` it judges each printing
against the sample file's hand-written expectations instead: the tags it must get (`expect`),
the tags it must not get (`not`), and the printings that must share a card entity
(`same_entity`).

Then it runs the trial's live `/search` queries (`_QUERIES`, or the sample file's `queries`)
through the real app twice: once as typed (Standard, the app's default) and once over all
formats, so non-Standard sample cards are judged too. The second pass reuses the cached parse
and query embeddings. For each all-formats query it also ranks the cards by meaning alone (the
semantic path, no tags), with each card's closeness to the query.

A sample query written as a `{"query", "mode", "want", "ok"}` object (trial 3 on) is judged
strictly on the all-formats results, per card entity. `want` must all come back; in `tags` mode
every tag-matched card must be in `want` or `ok`, and real matches rank above `ok` ones. `filters`
mode needs `want` among the results, and `meaning` mode in the top 3; neither may tag-match.

It spends a few cents on the hosted parse and embedding models (OPENAI_API_KEY,
VOYAGE_API_KEY). Like `scripts.build_catalog`, run it in its own terminal. Prints a report
and writes the per-printing and per-query output to `research/trial-run-raw.json` (with
`--sample research/trial-2-sample.json`: `research/trial-2-run-raw.json`).
"""

import argparse
import asyncio
import dataclasses
import io
import json
import logging
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import aliased

import app.main
from app.catalog.models import Card
from app.config import Settings
from app.db import make_engine, make_session_factory
from app.enrichment.taxonomy import PROMPT_VERSION, TAXONOMY_VERSION
from app.main import create_app
from app.search.models import Facets
from app.search.queries import _build_predicates, _representative_printings, _semantic_ranked_pool

_RESEARCH = Path(__file__).resolve().parent.parent / "research"
_PREVIOUS_BATCH_RAW = _RESEARCH / "pre-tagging-pipeline-check-raw.json"
_TRIAL_RAW = _RESEARCH / "trial-run-raw.json"

_KYUREM = "sv06.5-047"

# Results asked of each live search, and of its meaning-only ranking.
_RESULT_LIMIT = 30
_MEANING_LIMIT = 15

# Voyage's lower tiers allow only a few requests a minute, so a degraded query is retried after a wait.
_ATTEMPTS = 4
_RETRY_WAIT_SECONDS = 25

# The printings of the 17 v5/#104 acceptance cards that got their expected tags in the previous batch.
_ACCEPTANCE = {
    "me05-006": "Sinistcha",
    "sv06.5-019": "Dusclops",
    "30th-090": "Gengar ex",
    "me01-119": "Lillie's Determination",
    "me03-076": "Judge",
    "sv08.5-117": "Maximum Belt",
    "sv01-169": "Defiance Band",
    "me05-107": "Energy Switch",
    "sv04-142": "Porygon",
    "sv02-001": "Hoppip",
    "sv01-026": "Toedscruel",
    "sv06-150": "Handheld Fan",
    "sv05-009": "Roserade",
    "sv03-120": "Klawf ex",
    "sv02-045": "Azumarill",
    "sv05-021": "Brambleghast",
    "sv08.5-166": "Raging Bolt ex",
}

# The printings of the format staples the pipeline check judged correct.
_STAPLES = {
    "me02.5-160": "Dragapult ex",
    "sv04.5-054": "Charizard ex",
    "sv04.5-029": "Gardevoir ex",
    "sv04.5-221": "Pidgeot ex",
    "sv04.5-080": "Iono",
    "sv04.5-235": "Arven",
    "sv10.5b-085": "Professor's Research",
    "me02.5-196": "Night Stretcher",
    "sv02-188": "Super Rod",
    "sv08.5-119": "Prime Catcher",
    "sv04-160": "Counter Catcher",
    "sv04.5-076": "Artazon",
    "me02.5-016": "Budew",
    "me02.5-184": "Buddy-Buddy Poffin",
    "sv04.5-075": "Squawkabilly ex",
    "sv06-165": "Unfair Stamp",
    "sv06.5-060": "Neutralization Zone",
    "sv08.5-037": "Dusknoir",
    "me02.5-179": "Terapagos ex",
    "me02.5-099": "Munkidori",
    "me02.5-142": "Fezandipiti ex",
    "sv08.5-011": "Hydrapple ex",
    "sv08-130": "Archaludon ex",
    "me02.5-113": "Mega Lucario ex",
    "sv08.5-163": "Pecharunt ex",
}

# The trial's 18 live searches, each aimed at sample cards: what a sensible answer looks like.
# Written for this trial; the pipeline check's own 18 queries were never committed.
_QUERIES = [
    ("energy accel", "Attach-from-somewhere attackers: Gardevoir ex, Archaludon ex, Mega Lucario ex"),
    ("draw cards", "Draw Supporters and draw abilities: Iono, Professor's Research, Lillie's Determination"),
    ("get pokemon back from the discard pile", "Night Stretcher, Super Rod"),
    ("make my opponent shuffle their hand into their deck", "Iono, Judge, Unfair Stamp"),
    ("put damage counters on their bench", "Dragapult ex, Spiritomb, Munkidori, Dusknoir, Sinistcha"),
    ("punish them for attacking me", "Gengar ex, Handheld Fan, Roserade, Klawf ex"),
    ("attackers that hurt themselves", "Dusknoir, Dusclops, Miraidon; not Kyurem"),
    ("move energy to another pokemon", "Energy Switch, Mega Venusaur ex"),
    ("bring up their bench", "Prime Catcher, Counter Catcher"),
    ("tools that add damage", "Maximum Belt, Defiance Band"),
    ("stop them from playing items", "Budew"),
    ("take less damage from attacks", "Iron Defender"),
    ("attacker that does more damage for each energy attached", "Damage-scaling attackers; no coin-flip attackers"),
    ("attackers that do more damage the more heads they flip", "Coin-flip attackers by meaning: Toedscruel, Azumarill, Brambleghast"),
    ("stop pokemon tools from working", "No tag: Jamming Tower by meaning"),
    ("fire pokemon that search for energy", "Fire filter + search: Charizard ex"),
    ("psychic stage 1 pokemon", "Filters only: Psychic Stage 1 cards such as Dusclops"),
    ("special energy cards", "Filters only: Prism, Team Rocket's, Reversal, Telepathic Psychic, Rocky Fighting Energy"),
]


async def _read_sample(database_url: str, printing_ids: list[str]) -> dict[str, dict]:
    """Each sample printing's card entity and its enrichment row, keyed by printing id."""
    engine = make_engine(database_url)
    try:
        async with make_session_factory(engine)() as session:
            rows = await session.execute(
                text(
                    """
                    SELECT c.id, c.name, c.dedupe_key, c.is_standard_legal,
                           e.status, e.tags, e.normalized_description, e.rationale, e.suggested_new_tag,
                           e.taxonomy_version, e.prompt_version, e.vector IS NOT NULL AS has_vector
                    FROM cards c LEFT JOIN card_enrichment e ON e.dedupe_key = c.dedupe_key
                    WHERE c.id = ANY(:ids)
                    """
                ),
                {"ids": printing_ids},
            )
            return {row.id: dict(row._mapping) for row in rows}
    finally:
        await engine.dispose()


def _compare(previous_tags: dict[str, set[str]], current: dict[str, dict]) -> dict:
    """Checks every sample printing against the previous batch's tags and the pass criteria."""
    stamp = [TAXONOMY_VERSION, PROMPT_VERSION]
    printings, missing, failures = [], [], []
    seen_keys: set[str] = set()
    for printing_id, old_tags in previous_tags.items():
        row = current.get(printing_id)
        if row is None:
            missing.append(printing_id)
            continue
        new_tags = set(row["tags"] or [])
        entry = {
            "printing_id": printing_id,
            "name": row["name"],
            "dedupe_key": row["dedupe_key"],
            "standard_legal": row["is_standard_legal"],
            "status": row["status"],
            "has_vector": row["has_vector"],
            "stamp": [row["taxonomy_version"], row["prompt_version"]],
            "previous_tags": sorted(old_tags),
            "tags": sorted(new_tags),
            "gained": sorted(new_tags - old_tags),
            "lost": sorted(old_tags - new_tags),
            "normalized_description": row["normalized_description"],
            "rationale": row["rationale"],
            "suggested_new_tag": row["suggested_new_tag"],
            "shares_entity_with_earlier_printing": row["dedupe_key"] in seen_keys,
        }
        printings.append(entry)
        seen_keys.add(row["dedupe_key"])
        # A Basic Energy is never sent for tagging, so it has no enrichment row (listed as untagged).
        if row["status"] is not None and (
            row["status"] != "completed" or not row["has_vector"] or entry["stamp"] != stamp
        ):
            failures.append(printing_id)

    by_id = {entry["printing_id"]: entry for entry in printings}
    kyurem = by_id.get(_KYUREM)
    return {
        "stamp": stamp,
        "printings": printings,
        "card_entities": len(seen_keys),
        "missing_printings": missing,
        "untagged": [e["printing_id"] for e in printings if e["status"] is None],
        "failures": failures,
        "kyurem_recoil": None if kyurem is None else "recoil" in kyurem["tags"],
        "acceptance_lost": [i for i in _ACCEPTANCE if by_id.get(i, {}).get("lost")],
        "staples_lost": [i for i in _STAPLES if by_id.get(i, {}).get("lost")],
    }


def _judge_sample(sample: dict, current: dict[str, dict]) -> dict:
    """Checks every sample printing against its expected tags, and the shared card entities."""
    stamp = [TAXONOMY_VERSION, PROMPT_VERSION]
    printings, missing, failures = [], [], []
    for expected in sample["printings"]:
        printing_id = expected["id"]
        row = current.get(printing_id)
        if row is None:
            missing.append(printing_id)
            continue
        tags = set(row["tags"] or [])
        entry = {
            "printing_id": printing_id,
            "name": row["name"],
            "dedupe_key": row["dedupe_key"],
            "standard_legal": row["is_standard_legal"],
            "status": row["status"],
            "has_vector": row["has_vector"],
            "stamp": [row["taxonomy_version"], row["prompt_version"]],
            "tags": sorted(tags),
            "expect": expected["expect"],
            "not": expected["not"],
            "note": expected["note"],
            "missing_expected": sorted(set(expected["expect"]) - tags),
            "unwanted": sorted(set(expected["not"]) & tags),
            "extra": sorted(tags - set(expected["expect"])),
            "normalized_description": row["normalized_description"],
            "rationale": row["rationale"],
            "suggested_new_tag": row["suggested_new_tag"],
        }
        printings.append(entry)
        # A Basic Energy is never sent for tagging, so it has no enrichment row (listed as untagged).
        if row["status"] is not None and (
            row["status"] != "completed" or not row["has_vector"] or entry["stamp"] != stamp
        ):
            failures.append(printing_id)

    by_id = {entry["printing_id"]: entry for entry in printings}
    split_entities = [
        group for group in sample["same_entity"] if len({by_id.get(i, {}).get("dedupe_key") for i in group}) != 1
    ]
    return {
        "stamp": stamp,
        "printings": printings,
        "card_entities": len({e["dedupe_key"] for e in printings}),
        "missing_printings": missing,
        "untagged": [e["printing_id"] for e in printings if e["status"] is None],
        "failures": failures,
        "missing_expected": [e["printing_id"] for e in printings if e["missing_expected"]],
        "unwanted": [e["printing_id"] for e in printings if e["unwanted"]],
        "split_entities": split_entities,
    }


class _DegradeLog(logging.Handler):
    """Collects the search gate's degrade messages (a failed parse or query embedding)."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def _drop_unset_filters(value: object) -> object:
    """Drops the `None`s and empty `{gte: None, lte: None}` ranges the response echoes."""
    if isinstance(value, dict):
        return {
            k: _drop_unset_filters(v) for k, v in value.items() if v is not None and v != {"gte": None, "lte": None}
        }
    return value


def _capturing_gate(captured: dict, *, all_formats: bool):
    """Wraps the app's search gate to keep each query's resolved gate (filters, tags, query vector).

    With `all_formats`, a typed query also runs over every format, not just Standard.
    """
    standard_gate = app.main.resolve_search_gate

    async def gate(session, parse_client, embedding_client, query, *args, **kwargs):
        resolved = await standard_gate(session, parse_client, embedding_client, query, *args, **kwargs)
        if all_formats:
            resolved = dataclasses.replace(
                resolved, filters=tuple(f.model_copy(update={"format": None}) for f in resolved.filters)
            )
        captured[query] = resolved
        return resolved

    return standard_gate, gate


def _query_specs(queries: list) -> list[dict]:
    """Queries as dicts; a `(query, note)` pair (trials 1 and 2) has nothing to judge strictly."""
    return [q if isinstance(q, dict) else {"query": q[0], "note": q[1]} for q in queries]


def _run_queries(settings: Settings, queries: list[dict], *, all_formats: bool) -> tuple[list[dict], dict]:
    """Runs each query through `/search`; returns the results and each query's resolved gate."""
    degrades = _DegradeLog()
    gate_logger = logging.getLogger("app.search.gate")
    gate_logger.addHandler(degrades)
    gate_logger.propagate = False  # The handler records the degrade; skip the traceback on stderr.
    captured: dict = {}
    standard_gate, gate = _capturing_gate(captured, all_formats=all_formats)
    app.main.resolve_search_gate = gate
    results = []
    try:
        with TestClient(create_app(settings)) as client:
            for spec in queries:
                query = spec["query"]
                for attempt in range(_ATTEMPTS):
                    degrades.messages.clear()
                    response = client.post("/search", json={"query": query, "limit": _RESULT_LIMIT})
                    response.raise_for_status()
                    if not degrades.messages:
                        break
                    if attempt < _ATTEMPTS - 1:
                        print(f"  degraded; retrying {query!r} in {_RETRY_WAIT_SECONDS}s")
                        time.sleep(_RETRY_WAIT_SECONDS)
                body = response.json()
                results.append(
                    {
                        "query": query,
                        "expect": spec["note"],
                        "parsed_tags": list(captured[query].tags),
                        "degraded": list(degrades.messages),
                        "filters": _drop_unset_filters(body["text_filters"]),
                        "total": body["total"],
                        "results": [
                            {"printing_id": r["printing_id"], "name": r["name"], "matched": r.get("matched")}
                            for r in body["results"]
                        ],
                    }
                )
    finally:
        app.main.resolve_search_gate = standard_gate
        gate_logger.removeHandler(degrades)
    return results, captured


async def _meaning_only(database_url: str, captured: dict) -> dict[str, list[dict]]:
    """Each query's cards ranked by meaning alone (cosine closeness to the query), no tags.

    The same ranked pool the app's semantic path uses, inside the query's own filters. A
    filters-only query has no query vector, so it gets no ranking.
    """
    engine = make_engine(database_url)
    ranked: dict[str, list[dict]] = {}
    try:
        async with make_session_factory(engine)() as session:
            for query, gate in captured.items():
                if gate.query_vector is None:
                    continue
                rep = aliased(Card, _representative_printings())
                pool = _semantic_ranked_pool(rep, _build_predicates(rep, gate.filters, Facets()), gate.query_vector)
                rows = await session.execute(
                    select(pool.c.id, pool.c.name, pool.c.dedupe_key, pool.c.distance)
                    .order_by(pool.c.rank)
                    .limit(_MEANING_LIMIT)
                )
                ranked[query] = [
                    {
                        "printing_id": row.id,
                        "name": row.name,
                        "dedupe_key": row.dedupe_key,
                        "closeness": round(1 - row.distance, 4),
                    }
                    for row in rows
                ]
    finally:
        await engine.dispose()
    return ranked


async def _dedupe_keys(database_url: str, printing_ids: set[str]) -> dict[str, str]:
    engine = make_engine(database_url)
    try:
        async with make_session_factory(engine)() as session:
            rows = await session.execute(
                text("SELECT id, dedupe_key FROM cards WHERE id = ANY(:ids)"), {"ids": sorted(printing_ids)}
            )
            return {row.id: row.dedupe_key for row in rows}
    finally:
        await engine.dispose()


def _judge_query(spec: dict, result: dict, meaning: list[dict] | None, key_of: dict[str, str]) -> dict | None:
    """The strict verdict for one all-formats query, per card entity (see the module docstring).

    Also reads the meaning-only ranking: where each wanted card lands, and the first card that
    is neither wanted nor acceptable, with its closeness.
    """
    if "mode" not in spec:
        return None
    want = {key_of[i] for i in spec["want"]}
    ok = {key_of[i] for i in spec["ok"]}
    rows, seen = [], set()
    for r in result["results"]:
        key = key_of.get(r["printing_id"], r["printing_id"])
        if key not in seen:
            seen.add(key)
            rows.append((key, r))
    keys = [key for key, _ in rows]
    tagged = [key for key, r in rows if (r["matched"] or {}).get("tags")]
    out_of_order: list[str] = []
    if spec["mode"] == "tags":
        missing = sorted(want - set(tagged))
        wrong = [key for key in tagged if key not in want | ok]
        last_real = max((tagged.index(key) for key in want if key in tagged), default=-1)
        out_of_order = [key for key in tagged[:last_real] if key not in want]
    elif spec["mode"] == "meaning":
        missing, wrong = sorted(want - set(keys[:3])), tagged
    else:
        missing, wrong = sorted(want - set(keys)), tagged
    verdict = {
        "missing": missing,
        "wrong": wrong,
        "out_of_order": out_of_order,
        "right": not (missing or wrong or out_of_order),
        "tag_matches": len(tagged),
    }
    if meaning is not None:
        meaning_keys = [m["dedupe_key"] for m in meaning]
        first_other = next((m for m in meaning if m["dedupe_key"] not in want | ok), None)
        verdict["meaning_ranks"] = {key: (meaning_keys.index(key) + 1 if key in meaning_keys else None) for key in want}
        verdict["meaning_first_other"] = first_other and {
            "rank": meaning_keys.index(first_other["dedupe_key"]) + 1,
            "name": first_other["name"],
            "closeness": first_other["closeness"],
        }
    return verdict


def _print_searches(title: str, searches: list[dict]) -> None:
    print(f"\n# {title}")
    for s in searches:
        print(f"\n## {s['query']}  (total {s['total']}; filters {s['filters']}; tags {s.get('parsed_tags')})")
        print(f"   expect: {s['expect']}")
        if s.get("verdict"):
            v = s["verdict"]
            print(f"   VERDICT {'right' if v['right'] else 'WRONG'}: missing={v['missing']} wrong={v['wrong']} "
                  f"out_of_order={v['out_of_order']} meaning_first_other={v.get('meaning_first_other')}")
        if s["degraded"]:
            print(f"   DEGRADED: {s['degraded']}")
        for r in s["results"][:10]:
            matched = r["matched"] or {}
            print(f"   - {r['name']} {r['printing_id']} tags={matched.get('tags')} semantic={matched.get('semantic')}")


def _print_report(check: dict, standard: list[dict], all_formats: list[dict]) -> None:
    print(f"Stamp {check['stamp']}; {len(check['printings'])} sample printings found, {check['card_entities']} card entities")
    print(f"Missing printings: {check['missing_printings']}")
    print(f"Never tagged (Basic Energy): {check['untagged']}")
    print(f"Failures (not completed, no vector, or old stamp): {check['failures']}")
    print(f"Kyurem {_KYUREM} recoil: {check['kyurem_recoil']}")
    print(f"Acceptance printings whose card entity lost a tag: {check['acceptance_lost']}")
    print(f"Staple printings whose card entity lost a tag: {check['staples_lost']}")
    print("\nTag changes against the previous batch:")
    for e in check["printings"]:
        if e["gained"] or e["lost"]:
            print(f"  {e['printing_id']} {e['name']}: +{e['gained']} -{e['lost']}")
    _print_searches("Searches (Standard, as typed)", standard)
    _print_searches("Searches (all formats)", all_formats)


def _print_sample_report(check: dict, standard: list[dict], all_formats: list[dict]) -> None:
    print(f"Stamp {check['stamp']}; {len(check['printings'])} sample printings found, {check['card_entities']} card entities")
    print(f"Missing printings: {check['missing_printings']}")
    print(f"Never tagged (Basic Energy): {check['untagged']}")
    print(f"Failures (not completed, no vector, or old stamp): {check['failures']}")
    print(f"Printings that should share a card entity but don't: {check['split_entities']}")
    print(f"Printings missing an expected tag: {check['missing_expected']}")
    print(f"Printings with a tag they must not have: {check['unwanted']}")
    print("\nEvery printing (expected tags first; + extra tags to review):")
    for e in check["printings"]:
        flags = []
        if e["missing_expected"]:
            flags.append(f"MISSING {e['missing_expected']}")
        if e["unwanted"]:
            flags.append(f"UNWANTED {e['unwanted']}")
        extra = f" +{e['extra']}" if e["extra"] else ""
        suggested = f" suggested={e['suggested_new_tag']}" if e["suggested_new_tag"] else ""
        print(f"  {e['printing_id']} {e['name']}: {e['expect']}{extra}{suggested} {' '.join(flags)}")
    _print_searches("Searches (Standard, as typed)", standard)
    _print_searches("Searches (all formats)", all_formats)


def main(sample_path: Path | None) -> None:
    settings = Settings()
    if sample_path is not None:
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
        queries = _query_specs(sample["queries"])
        current = asyncio.run(_read_sample(settings.database_url, [p["id"] for p in sample["printings"]]))
        check = _judge_sample(sample, current)
        raw_path = sample_path.with_name(sample_path.name.replace("-sample.json", "-run-raw.json"))
        report = _print_sample_report
    else:
        previous_batch = json.loads(_PREVIOUS_BATCH_RAW.read_text(encoding="utf-8"))
        # A previous entry lists every printing that shared its card entity; check each one.
        previous_tags = {printing_id: set(old["tags"]) for old in previous_batch for printing_id in old["ids"]}
        current = asyncio.run(_read_sample(settings.database_url, list(previous_tags)))
        check = _compare(previous_tags, current)
        queries, raw_path, report = _query_specs(_QUERIES), _TRIAL_RAW, _print_report
    standard, _ = _run_queries(settings, queries, all_formats=False)
    all_formats, captured = _run_queries(settings, queries, all_formats=True)
    meaning = asyncio.run(_meaning_only(settings.database_url, captured))
    returned = {r["printing_id"] for s in all_formats for r in s["results"]}
    wanted = {i for q in queries for i in q.get("want", []) + q.get("ok", [])}
    key_of = asyncio.run(_dedupe_keys(settings.database_url, returned | wanted))
    for spec, result in zip(queries, all_formats, strict=True):
        result["meaning_only"] = meaning.get(spec["query"])
        result["verdict"] = _judge_query(spec, result, meaning.get(spec["query"]), key_of)
    raw_path.write_text(
        json.dumps(
            {"check": check, "searches": {"standard": standard, "all_formats": all_formats}},
            indent=1,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    report(check, standard, all_formats)


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    parser = argparse.ArgumentParser(description="Judge a trial run's tags and live searches.")
    parser.add_argument(
        "--sample",
        type=Path,
        metavar="PATH",
        help="judge against this sample file's expectations (e.g. research/trial-2-sample.json)",
    )
    main(parser.parse_args().sample)
