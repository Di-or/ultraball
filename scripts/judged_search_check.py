"""Run labelled searches through the app's real search path and compare them with the labels (#170).

    uv run --env-file <.env> python -m scripts.judged_search_check <ranking-eval folder> > report.md

It sends the owner's ten searches to `POST /search`, as the page does, and reads every results page.
The searches with a digit in them skip the parse and use the one stored by the final test run, since
a reworded parse changes the results more than the trimming those searches are here to check.

It calls the hosted parse, embedding and judge models, and needs a database with the full catalog and
its effect vectors. It empties the judged-search cache first, so that every search is really judged.
The folder is the ranking evaluation's (outside the repo): `labels/` holds the owner's labels, and
`routes/` holds the final test run and the answer key for the searches with a digit in them.
"""

import asyncio
import json
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.effects import trim_card_text
from app.catalog.models import Card
from app.clients import judge_client
from app.clients.open_http_client import OpenHttpClient
from app.config import Settings
from app.main import create_app
from app.search.judged import MAX_WEAK_ROUNDS, SHOWN_FROM, WEAK_BELOW_SHARE, run_judged_search
from app.search.judged_cache import JudgedSearchCacheEntry
from app.search.models import Facets, Filters
from app.search.parse import enforce_filters

_PAGE = 100
_AT_ONCE = 4


@dataclass
class Usage:
    tokens: int = 0
    cards: int = 0
    seconds: float = 0.0


_usage: ContextVar[Usage] = ContextVar("usage")


class _CountingHttpClient(OpenHttpClient):
    """Also adds up the tokens each search's requests used."""

    async def post(self, url, *, headers, json):
        response = await super().post(url, headers=headers, json=json)
        _usage.get().tokens += response.json().get("usage", {}).get("total_tokens", 0)
        return response


class _RecordingJudgeClient(judge_client.HostedJudgeClient):
    """The app's own judge, also counting what each search used."""

    def __init__(self, api_key: str) -> None:
        super().__init__(api_key)
        self._http = _CountingHttpClient(timeout_seconds=judge_client._TIMEOUT_SECONDS)

    async def score(self, request, card_texts):
        started = time.perf_counter()
        scores = await super().score(request, card_texts)
        usage = _usage.get()
        usage.seconds += time.perf_counter() - started
        usage.cards += len(card_texts)
        return scores


@dataclass
class Outcome:
    query: str
    groups: dict[str, str | None]
    """Shown card entity → group, best first."""
    usage: Usage = field(default_factory=Usage)


async def _search(client: httpx.AsyncClient, keys: dict[str, str], query: str) -> Outcome:
    usage = Usage()
    _usage.set(usage)
    groups: dict[str, str | None] = {}
    while True:
        response = await client.post("/search", json={"query": query, "limit": _PAGE, "offset": len(groups)})
        response.raise_for_status()
        body = response.json()
        groups |= {keys[result["printing_id"]]: result["group"] for result in body["results"]}
        if not body["results"] or len(groups) >= body["total"]:
            return Outcome(query, groups, usage)


async def _search_with_stored_parse(session: AsyncSession, judge: judge_client.JudgeClient, row: dict) -> Outcome:
    usage = Usage()
    _usage.set(usage)
    parse = row["parse"]
    request = judge_client.JudgeRequest(row["query"], parse["concept_rewritten"], tuple(parse["tags"]))
    page = await run_judged_search(
        session,
        judge,
        request,
        parse["concept_rewritten"],
        row["qv"],
        [enforce_filters(parse["filters"]), Filters()],
        Facets(),
        limit=10_000,
        offset=0,
    )
    if page is None:
        raise RuntimeError(f"not judged: {row['query']}")
    return Outcome(row["query"], {result.card.dedupe_key: result.group for result in page.results}, usage)


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _short(card_entity: str, texts: dict[str, str]) -> str:
    name, *lines = texts.get(card_entity, card_entity).split("\n")
    return f"{name}: {' / '.join(lines)[:260]}"


def _loses_an_attack(card_entity: str, texts: dict[str, str]) -> bool:
    """Trimming drops an attack without text from this card, so the judge no longer reads it."""
    text = texts.get(card_entity, "")
    return len(trim_card_text(text).split("\n")) < len(text.split("\n"))


def _split(count: Counter[tuple[str, str]]) -> str:
    """Table cells for the real, borderline and wrong cards: how many are Exact, Partly and hidden."""
    return " | ".join(
        " / ".join(str(count[label, group]) for group in ("exact", "partly", "hidden")) for label in ("real", "ok", "wrong")
    )


def _report_owner(outcomes: dict[str, Outcome], labels: dict[str, dict[str, str]], texts: dict[str, str]) -> None:
    print("## The owner's ten labelled searches\n")
    print("| Search | Real: Exact / Partly / hidden | Borderline: Exact / Partly / hidden | Wrong: Exact / Partly / hidden | Shown without a label | Tokens |")
    print("|---|---|---|---|---|---|")
    total: Counter[tuple[str, str]] = Counter()
    for search, outcome in outcomes.items():
        count = Counter((label, outcome.groups.get(key, "hidden")) for key, label in labels[search].items())
        total += count
        unlabelled = len(outcome.groups.keys() - labels[search].keys())
        print(f"| {outcome.query} | {_split(count)} | {unlabelled} | {outcome.usage.tokens:,} |")
    mean_tokens = statistics.mean(outcome.usage.tokens for outcome in outcomes.values())
    print(f"| **All** | {_split(total)} | | mean {mean_tokens:,.0f} |")
    print("\nTicket: real 333 / 11 / 0, wrong 1 / 5 / 212, mean 7,526 tokens.\n")

    for title, wanted in (("Real cards that are hidden", ("real", "hidden")), ("Wrong cards in Exact", ("wrong", "exact"))):
        print(f"### {title}\n")
        rows = [
            f"- {outcome.query} | {_short(key, texts)}"
            for search, outcome in outcomes.items()
            for key, label in labels[search].items()
            if (label, outcome.groups.get(key, "hidden")) == wanted
        ]
        print("\n".join(rows) or "None.")
        print()


def _report_digits(outcomes: dict[str, Outcome], before: dict[str, set[str]], labels: dict[str, dict[str, str]], texts: dict[str, str]) -> None:
    print("## The searches with a digit in them, now also without textless attacks\n")
    print("| Search | Shown before / now | Real before / now | Real cards lost | Other cards lost |\n|---|---|---|---|---|")
    lost = []
    for search, outcome in outcomes.items():
        real = {key for key, label in labels[search].items() if label == "real"}
        gone = before[search] - outcome.groups.keys()
        lost += [
            f"- {outcome.query} | {labels[search].get(key, 'no label')} | {'an attack was trimmed' if _loses_an_attack(key, texts) else 'same text as before'} | {_short(key, texts)}"
            for key in sorted(gone, key=lambda key: (labels[search].get(key) != "real", key))
        ]
        print(
            f"| {outcome.query} | {len(before[search])} / {len(outcome.groups)} "
            f"| {len(before[search] & real)} / {len(outcome.groups.keys() & real)} | {len(gone & real)} | {len(gone - real)} |"
        )
    print("\n### Every card that was shown before and isn't now\n")
    print("\n".join(lost) or "None.")


def _shown_by_the_final_run(rounds: list[dict]) -> set[str]:
    """That run always read 300 cards; this keeps the rounds the stop rule would have paid for."""
    shown: set[str] = set()
    weak = 0
    for number, one in enumerate(rounds):
        good = {key for key, score in zip(one["keys"], one["p"], strict=True) if score >= SHOWN_FROM}
        shown |= good
        if one["part"] == "shift" and number:
            weak = weak + 1 if len(good) / len(one["keys"]) < WEAK_BELOW_SHARE else 0
            if weak == MAX_WEAK_ROUNDS:
                break
    return shown


async def main(folder: Path) -> None:
    labels: dict[str, dict[str, str]] = defaultdict(dict)
    for name in ("blind", "key"):
        for row in _rows(folder / "routes" / f"{name}.jsonl"):
            labels[row["id"]].update(row["labels"])
    [owner_file] = (folder / "labels").glob("pilot-labels-*.json")
    owner: dict[str, dict[str, str]] = defaultdict(dict)
    for row in json.loads(owner_file.read_text(encoding="utf-8"))["labels"]:
        if row.get("label"):
            owner[f"pilot:{row['search']}"][row["card_entity"]] = row["label"]

    stored = {row["id"]: row for row in _rows(folder / "routes" / "parse.jsonl")}
    final_run = {row["id"]: row["rounds"] for row in _rows(folder / "routes" / "full-final.jsonl")}
    digits = [search for search, row in stored.items() if re.search(r"\d", row["query"])]

    settings = Settings()
    judge = _RecordingJudgeClient(api_key=settings.gemini_api_key or "")
    app = create_app(settings, judge_client=judge)
    async with app.router.lifespan_context(app):
        async with app.state.session_factory() as session:
            await session.execute(delete(JudgedSearchCacheEntry))
            await session.commit()
            cards = (await session.execute(select(Card.id, Card.dedupe_key, Card.canonical_card_text))).all()
        keys = {card.id: card.dedupe_key for card in cards}
        texts = {card.dedupe_key: card.canonical_card_text for card in cards}
        at_once = asyncio.Semaphore(_AT_ONCE)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app", timeout=60) as client:

            async def one(search: str) -> tuple[str, Outcome]:
                async with at_once:
                    if search not in digits:
                        return search, await _search(client, keys, stored[search]["query"])
                    async with app.state.session_factory() as session:
                        return search, await _search_with_stored_parse(session, judge, stored[search])

            outcomes = dict(await asyncio.gather(*(asyncio.create_task(one(s)) for s in [*owner, *digits])))

    not_judged = [o.query for o in outcomes.values() if o.groups and None in o.groups.values()]
    if not_judged:
        print(f"**Not judged (filters only, or the judge failed):** {', '.join(not_judged)}\n")
    _report_owner({search: outcomes[search] for search in owner}, owner, texts)
    before = {search: _shown_by_the_final_run(final_run.get(search, [])) for search in digits}
    _report_digits({search: outcomes[search] for search in digits}, before, labels, texts)
    waits = sorted(outcome.usage.seconds for outcome in outcomes.values())
    print(f"\nJudging took {statistics.median(waits):.2f} s a search (median), {waits[-1]:.2f} s at most, {_AT_ONCE} searches at a time.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(Path(sys.argv[1])))
