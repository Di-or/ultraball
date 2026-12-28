"""Run searches that name no kind of card through the app's real search path (#172).

    uv run --env-file <.env> python -m scripts.no_kind_search_check > report.md

Each search goes to `POST /search`, as the page sends it, and what comes back is compared with the
cards whose own text says they do it, so no model wrote the answer key. Two more searches, for any
card and for one kind, show that their tags are left alone.

It calls the hosted parse, embedding and judge models, and needs a database with the full catalog and
its effect vectors. A search already judged is answered from the cache.
"""

import asyncio
import sys
from collections.abc import Callable

import httpx
from sqlalchemy import select

from app.catalog.models import Card
from app.clients.judge_client import HostedJudgeClient, JudgeRequest
from app.config import Settings
from app.main import create_app
from app.search.parse import PARSE_VERSION, normalize_query
from app.search.parse_cache import ParseCacheEntry

_PAGE = 100
_FROM_DECK = "search your deck"
_FROM_DISCARD = "from your discard pile"


def _is_pokemon(card: Card) -> bool:
    return card.category == "Pokemon"


def _text(card: Card) -> str:
    return card.canonical_card_text.lower()


# Search → the cards that do what it asks.
_NAMES_NO_KIND: dict[str, Callable[[Card], bool]] = {
    "items that recover stuff from my discard": lambda c: c.trainer_type == "Item" and _FROM_DISCARD in _text(c),
    "pokemon that get something back from the discard pile": lambda c: _is_pokemon(c) and _FROM_DISCARD in _text(c),
    "abilities that search my deck": lambda c: _is_pokemon(c)
    and any(line.startswith("ability") and _FROM_DECK in line for line in _text(c).split("\n")),
    "pokemon that heals and also searches my deck": lambda c: _is_pokemon(c)
    and _FROM_DECK in _text(c)
    and "heal " in _text(c),
}
_KEEPS_ITS_TAGS = ("search my deck for any card", "search my deck for a supporter")


class _RecordingJudgeClient(HostedJudgeClient):
    """The app's own judge, also keeping what each search asked it."""

    def __init__(self, api_key: str) -> None:
        super().__init__(api_key)
        self.requests: dict[str, JudgeRequest] = {}

    async def score(self, request, card_texts):
        self.requests[request.query] = request
        return await super().score(request, card_texts)


async def _shown(client: httpx.AsyncClient, entities: dict[str, str], query: str) -> set[str]:
    """Every card entity the search shows, over all its pages."""
    results: list[dict] = []
    while True:
        response = await client.post("/search", json={"query": query, "limit": _PAGE, "offset": len(results)})
        response.raise_for_status()
        body = response.json()
        results += body["results"]
        if not body["results"] or len(results) >= body["total"]:
            break
    if any(result["group"] is None for result in results):
        raise RuntimeError(f"not judged: {query}")
    return {entities[result["printing_id"]] for result in results}


async def main() -> None:
    settings = Settings()
    judge = _RecordingJudgeClient(settings.gemini_api_key or "")
    app = create_app(settings, judge_client=judge)
    queries = [*_NAMES_NO_KIND, *_KEEPS_ITS_TAGS]
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app", timeout=60) as client:
            async with app.state.session_factory() as session:
                cards = list(await session.scalars(select(Card)))
            entities = {card.id: card.dedupe_key for card in cards}
            shown = dict(zip(queries, await asyncio.gather(*(_shown(client, entities, q) for q in queries)), strict=True))
        async with app.state.session_factory() as session:
            readings = {
                query: await session.scalar(
                    select(ParseCacheEntry).where(
                        ParseCacheEntry.cache_key.startswith(f"{normalize_query(query)}:{PARSE_VERSION}:", autoescape=True)
                    )
                )
                for query in queries
            }

    print("| Search | Found | Also shown | Parsed tags | Tags used | The judge reads |\n|---|---|---|---|---|---|")
    missed = []
    for query in queries:
        found = also = "–"
        if query in _NAMES_NO_KIND:
            standard = [card for card in cards if card.is_standard_legal and _NAMES_NO_KIND[query](card)]
            names = {card.dedupe_key: card.name for card in standard}
            found, also = f"{len(names.keys() & shown[query])} of {len(names)}", len(shown[query] - names.keys())
            missed += [f"- {query} | {names[key]}: {key}" for key in sorted(names.keys() - shown[query])]
        asked = judge.requests.get(query)
        used, meaning = (", ".join(asked.tags), asked.meaning) if asked else ("(cached)", "(cached)")
        print(f"| {query} | {found} | {also} | {', '.join(readings[query].tags)} | {used} | {meaning} |")
    print("\n## Missed cards\n")
    print("\n".join(missed) or "None.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
