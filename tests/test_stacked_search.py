"""A typed search and the Filter panel together, through `POST /search`: a card has to match both."""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.community.postgres import PostgresContainer

from app.catalog.keyword_text import build_keyword_text
from app.catalog.set_models import CatalogSet
from app.clients.parse_client import ParseClient, ParseResult
from app.config import Settings
from app.main import create_app
from tests.factories import make_card, make_enrichment
from tests.stubs import StubEmbeddingClient, StubJudgeClient, StubParseClient


class _FailingParseClient(ParseClient):
    async def parse(self, query: str, sets: Sequence[CatalogSet]) -> ParseResult:
        raise RuntimeError("hosted parse model unavailable")


type Search = Callable[..., Awaitable[dict]]


@pytest.fixture
def open_search(postgres_container: PostgresContainer, db_session: AsyncSession):
    """Opens the app with a parse that read the text as `parsed` (`None`: the parse fails)."""

    @asynccontextmanager
    async def _open(parsed: ParseResult | None) -> AsyncIterator[Search]:
        app = create_app(
            Settings(database_url=postgres_container.get_connection_url()),
            parse_client=_FailingParseClient() if parsed is None else StubParseClient(parsed),
            embedding_client=StubEmbeddingClient(),
            judge_client=StubJudgeClient(),
        )
        async with app.router.lifespan_context(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

                async def search(query: str | None = "typed", **body: object) -> dict:
                    response = await client.post("/search", json={"query": query, **body})
                    assert response.status_code == 200, response.text
                    return response.json()

                yield search

    return _open


def _names(body: dict) -> set[str]:
    return {result["name"] for result in body["results"]}


def _pokemon(name: str, **fields: object):
    return make_card(id=f"sv1-{name}", dedupe_key=name, name=name, **fields)


def _keyword_text(name: str) -> str:
    return build_keyword_text(name=name, abilities=[], attacks=[], effect=None)


def _trainer(name: str, trainer_type: str, **fields: object):
    base = dict(category="Trainer", trainer_type=trainer_type, types=[], hp=None, stage=None, retreat=None)
    return _pokemon(name, **{**base, **fields})


async def _seed_one_of_each(session: AsyncSession) -> None:
    session.add_all(
        [
            _pokemon("fire 100", types=["Fire"], hp=100, stage="Basic"),
            _pokemon("fire 200", types=["Fire"], hp=200, stage="Stage 2"),
            _pokemon("fire 300", types=["Fire"], hp=300, stage="Stage 2"),
            _pokemon("water 200", types=["Water"], hp=200, stage="Stage 2"),
            _pokemon("fire and water 200", types=["Fire", "Water"], hp=200, stage="Stage 2"),
            _pokemon("rotated 200", types=["Grass"], hp=200, is_standard_legal=False),
            _trainer("supporter", "Supporter"),
            _trainer("item", "Item"),
        ]
    )
    await session.commit()


@pytest.mark.parametrize(
    ("label", "panel", "expected"),
    [
        (
            {"hp": {"gte": 101}},
            {"hp": {"lte": 200}},
            {"fire 200", "water 200", "fire and water 200"},
        ),
        (
            {"hp": {"gte": 101}},
            {"hp": {"gte": 80}},
            {"fire 200", "fire 300", "water 200", "fire and water 200"},
        ),
        (
            {"types": ["Fire", "Water"]},
            {"types": ["Fire"]},
            {"fire 100", "fire 200", "fire 300", "fire and water 200"},
        ),
        ({"types": ["Fire"]}, {"types": ["Water"]}, {"fire and water 200"}),
        ({"category": "Trainer"}, {"category": "Trainer", "trainer_type": "Supporter"}, {"supporter"}),
        ({"trainer_type": "Supporter"}, {"category": "Pokemon", "stage": "Basic"}, set()),
        ({"trainer_type": "Supporter"}, {"hp": {"gte": 100}}, set()),
        ({"format": "standard", "hp": {"gte": 200, "lte": 200}}, {"format": None}, {"fire 200", "water 200", "fire and water 200"}),
        # No format in the text: the panel alone decides.
        ({"hp": {"gte": 200, "lte": 200}}, {"format": None}, {"fire 200", "water 200", "fire and water 200", "rotated 200"}),
        ({"hp": {"gte": 200, "lte": 200}}, {}, {"fire 200", "water 200", "fire and water 200"}),
    ],
)
async def test_a_card_has_to_match_the_label_and_the_panel(
    db_session: AsyncSession, open_search, label: dict, panel: dict, expected: set[str]
) -> None:
    await _seed_one_of_each(db_session)

    async with open_search(ParseResult(filters=label)) as search:
        body = await search(filters=panel)

    assert _names(body) == expected
    assert body["total"] == len(expected)


_CHEAP_AND_STRONG = [
    {"name": "Jab", "cost": ["Fire"], "damage": 20},
    {"name": "Slam", "cost": ["Fire", "Fire", "Fire"], "damage": 200},
]


async def test_one_attack_has_to_match_the_label_s_limits_and_the_panel_s_together(
    db_session: AsyncSession, open_search
) -> None:
    fits = [*_CHEAP_AND_STRONG, {"name": "Bargain", "cost": ["Fire"], "damage": 200}]
    db_session.add_all([_pokemon("no single attack", attacks=_CHEAP_AND_STRONG), _pokemon("fits", attacks=fits)])
    await db_session.commit()

    async with open_search(ParseResult(filters={"attack": {"cost": {"lte": 1}}})) as search:
        body = await search(filters={"attack": {"damage": {"gte": 150}}})

    [result] = body["results"]
    assert result["name"] == "fits"
    assert result["matched_attacks"] == [{"name": "Bargain", "cost": 1, "damage": "200"}]


_every_ranking_without_a_judge = pytest.mark.parametrize(
    ("concept", "tags"),
    [("", []), ("", ["draw"]), ("draw a card", []), ("draw a card", ["draw"])],
    ids=["faceted", "tag-match", "semantic", "rrf"],
)


@_every_ranking_without_a_judge
async def test_every_ranking_without_a_judge_applies_both(
    db_session: AsyncSession, open_search, concept: str, tags: list[str]
) -> None:
    await _seed_one_of_each(db_session)
    names = ["fire 100", "fire 200", "fire 300", "water 200", "fire and water 200", "supporter", "item"]
    db_session.add_all([make_enrichment(dedupe_key=name, tags=["draw"], vector=[0.0] * 1024) for name in names])
    await db_session.commit()

    parsed = ParseResult(filters={"types": ["Fire"]}, concept=concept, concept_rewritten=concept, tags=tags)
    async with open_search(parsed) as search:
        body = await search(filters={"hp": {"lte": 200}, "stage": "Stage 2"})

    assert _names(body) == {"fire 200", "fire and water 200"}


@_every_ranking_without_a_judge
async def test_one_printing_has_to_match_the_label_s_set_and_the_panel_s_rarity(
    db_session: AsyncSession, open_search, concept: str, tags: list[str]
) -> None:
    def printing(set_id: str, card: str, rarity: str, mark: str = "H"):
        return make_card(
            id=f"{set_id}-{card}", dedupe_key=card, name=card, set_id=set_id, rarity=rarity, regulation_mark=mark
        )

    db_session.add_all(
        [
            printing("sv10", "fits", "Double rare", mark="I"),  # the representative
            printing("sv06", "fits", "Special illustration rare"),
            printing("sv06", "split", "Common"),
            printing("sv08", "split", "Special illustration rare"),
            *(make_enrichment(dedupe_key=card, tags=["draw"], vector=[0.0] * 1024) for card in ("fits", "split")),
        ]
    )
    await db_session.commit()

    parsed = ParseResult(filters={"set_id": "sv06"}, concept=concept, concept_rewritten=concept, tags=tags)
    async with open_search(parsed) as search:
        body = await search(facets={"rarity": ["Special illustration rare"]})

    assert ([result["printing_id"] for result in body["results"]], body["total"]) == (["sv06-fits"], 1)


async def test_the_answer_gives_only_the_filters_the_text_stated(db_session: AsyncSession, open_search) -> None:
    async with open_search(ParseResult(filters={"types": ["Fire"]})) as search:
        typed = await search(filters={"hp": {"lte": 200}})
        browsing = await search(query=None, filters={"hp": {"lte": 200}})

    def stated(body: dict) -> dict:
        return {name: value for name, value in body["text_filters"].items() if value is not None}

    assert stated(typed) == {"types": ["Fire"]}
    assert stated(browsing) == {}
    assert (typed["parse_failed"], browsing["parse_failed"]) == (False, False)


@pytest.mark.parametrize(
    ("off", "expected"),
    [
        ([], {"fire strong"}),
        (["types"], {"fire strong", "water strong"}),
        (["attack.damage"], {"fire strong", "fire weak"}),
        (["attack.cost"], {"fire strong", "fire costly"}),
        (["types", "attack.cost", "attack.damage"], {"fire strong", "fire weak", "fire costly", "water strong"}),
        (["retreat"], {"fire strong"}),  # the text states no such filter
    ],
)
async def test_a_label_that_is_off_is_left_out_but_still_answered(
    db_session: AsyncSession, open_search, off: list[str], expected: set[str]
) -> None:
    db_session.add_all(
        [
            _pokemon("fire strong", attacks=[{"name": "A", "cost": ["Fire"], "damage": 200}]),
            _pokemon("fire weak", attacks=[{"name": "A", "cost": ["Fire"], "damage": 20}]),
            _pokemon("fire costly", attacks=[{"name": "A", "cost": ["Fire"] * 4, "damage": 200}]),
            _pokemon("water strong", types=["Water"], attacks=[{"name": "A", "cost": ["Fire"], "damage": 200}]),
        ]
    )
    await db_session.commit()

    filters = {"types": ["Fire"], "attack": {"cost": {"lte": 1}, "damage": {"gte": 100}}}
    async with open_search(ParseResult(filters=filters)) as search:
        body = await search(filters_off=off)

    assert _names(body) == expected
    assert body["text_filters"]["types"] == ["Fire"]
    assert body["text_filters"]["attack"]["cost"]["lte"] == 1


async def test_no_results_says_whether_any_card_fits_the_filters(db_session: AsyncSession, open_search) -> None:
    await _seed_one_of_each(db_session)

    async with open_search(ParseResult(filters={"types": ["Fire"]}, tags=["draw"])) as search:
        not_described = await search()
        clash = await search(filters={"trainer_type": "Item"})
    async with open_search(None) as search:
        no_such_name = await search("no such name")
        found = await search("fire 100")

    assert [body["total"] for body in (not_described, clash, no_such_name, found)] == [0, 0, 0, 1]
    assert not_described["any_card_fits_filters"] is True
    assert clash["any_card_fits_filters"] is False
    assert no_such_name["any_card_fits_filters"] is True
    assert found["any_card_fits_filters"] is True


@_every_ranking_without_a_judge
async def test_every_ranking_without_a_judge_keeps_only_cards_with_the_picked_tags(
    db_session: AsyncSession, open_search, concept: str, tags: list[str]
) -> None:
    cards = {
        "fits": (["draw", "gust"], {}),
        "lacks a picked tag": (["draw"], {}),
        "other type": (["draw", "gust"], {"types": ["Water"]}),
        "other panel filter": (["draw", "gust"], {"hp": 300}),
        "other keyword": (["draw", "gust"], {"keyword_text": _keyword_text("Net")}),
    }
    for name, (carried, fields) in cards.items():
        db_session.add_all(
            [
                _pokemon(name, **{"types": ["Fire"], "hp": 100, "keyword_text": _keyword_text("Ball"), **fields}),
                make_enrichment(dedupe_key=name, tags=carried, vector=[0.0] * 1024),
            ]
        )
    await db_session.commit()

    parsed = ParseResult(filters={"types": ["Fire"]}, concept=concept, concept_rewritten=concept, tags=tags)
    async with open_search(parsed) as search:
        body = await search(filters={"hp": {"lte": 200}}, facets={"tags": ["draw", "gust"], "keyword": "ball"})

    assert (_names(body), body["total"]) == ({"fits"}, 1)
