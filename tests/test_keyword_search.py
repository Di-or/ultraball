"""The "Card name or text" box, through `POST /search`: cards that contain every typed word.

Cards go through the real ingest, which writes the text the search looks in.
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.community.postgres import PostgresContainer

from app.catalog.ingest import run_ingest
from app.catalog.models import Card
from app.catalog.set_models import CatalogSet
from app.clients.catalog_client import SetSnapshot
from app.clients.embedding_client import EmbeddingClient
from app.clients.judge_client import JudgeClient
from app.clients.parse_client import ParseClient, ParseResult
from app.config import Settings
from app.enrichment.effect_vectors import run_effect_vector_pass
from app.main import create_app
from tests.factories import make_enrichment, make_tcgdex_pokemon, make_tcgdex_special_energy, make_tcgdex_trainer
from tests.stubs import StubCatalogClient, StubEmbeddingClient, StubJudgeClient, StubParseClient


class _NoParse(ParseClient):
    async def parse(self, query: str, sets: Sequence[CatalogSet]) -> ParseResult:
        raise AssertionError("parse called")


class _NoEmbedding(EmbeddingClient):
    async def embed_query(self, text: str) -> list[float]:
        raise AssertionError("embedding called")

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise AssertionError("embedding called")


class _CountingParse(_NoParse):
    """Fails like an unreachable model, and counts how often it was asked."""

    calls = 0

    async def parse(self, query: str, sets: Sequence[CatalogSet]) -> ParseResult:
        self.calls += 1
        raise RuntimeError("hosted parse model unavailable")


class _CountingEmbedding(_NoEmbedding):
    calls = 0

    async def embed_query(self, text: str) -> list[float]:
        self.calls += 1
        raise RuntimeError("hosted embedding model unavailable")


type Search = Callable[..., Awaitable[dict]]


@pytest.fixture
def open_search(postgres_container: PostgresContainer, db_session: AsyncSession):
    @asynccontextmanager
    async def _open(
        parse_client: ParseClient | None = None,
        embedding_client: EmbeddingClient | None = None,
        judge_client: JudgeClient | None = None,
    ) -> AsyncIterator[Search]:
        app = create_app(
            Settings(database_url=postgres_container.get_connection_url()),
            parse_client=parse_client or _NoParse(),
            embedding_client=embedding_client or _NoEmbedding(),
            judge_client=judge_client or StubJudgeClient(),
        )
        async with app.router.lifespan_context(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

                async def search(keyword: str | None = None, *, facets: dict | None = None, **body: object) -> dict:
                    response = await client.post("/search", json={"facets": {"keyword": keyword, **(facets or {})}, **body})
                    assert response.status_code == 200, response.text
                    return response.json()

                yield search

    return _open


async def _ingest(session: AsyncSession, *cards: dict[str, object], set_id: str = "me01") -> None:
    snapshot = SetSnapshot(set_id, date(2025, 9, 26), list(cards), official_abbreviation="MEG", name="Mega Evolution")
    await run_ingest(session, StubCatalogClient({set_id: snapshot}), set_id)


def _names(body: dict) -> list[str]:
    return [result["name"] for result in body["results"]]


def _attack(name: str, effect: str = "", *, cost: Sequence[str] = ("Grass",), damage: object = 20) -> dict:
    return {"name": name, "cost": list(cost), "damage": damage, "effect": effect}


async def _ingest_one_of_each_kind(session: AsyncSession) -> None:
    await _ingest(
        session,
        make_tcgdex_pokemon(
            id="me01-001",
            name="Ampharos",
            types=["Lightning"],
            abilities=[{"type": "Ability", "name": "Sparkling Wool", "effect": "Your opponent can't play any Stadium."}],
            attacks=[_attack("Thunder Crash", "Flip 3 coins.", cost=["Lightning", "Colorless"], damage=120)],
        ),
        make_tcgdex_trainer(id="me01-002", name="Potion", effect="Heal 30 damage from 1 of your Pokémon."),
        make_tcgdex_special_energy(id="me01-003", name="Ignition Energy", effect="It provides {R}{R} Energy instead."),
        make_tcgdex_trainer(
            id="me01-004",
            name="Technical Machine",
            trainerType="Tool",
            attacks=[_attack("Blindside", "Knock it Out.", cost=["Water"], damage=None)],
            effect="Discard this card at the end of your turn.",
        ),
    )


@pytest.mark.parametrize(
    ("keyword", "expected"),
    [
        pytest.param("ampharos", ["Ampharos"], id="card name"),
        pytest.param("sparkling", ["Ampharos"], id="Ability name"),
        pytest.param("stadium", ["Ampharos"], id="Ability effect"),
        pytest.param("crash", ["Ampharos"], id="attack name"),
        pytest.param("coins", ["Ampharos"], id="attack effect"),
        pytest.param("heal 30", ["Potion"], id="Trainer effect, with a number"),
        pytest.param("provides", ["Ignition Energy"], id="Special Energy effect"),
        pytest.param("fire", ["Ignition Energy"], id="Energy symbol in an effect"),
        pytest.param("knock", ["Technical Machine"], id="attack on a Trainer"),
        pytest.param("discard", ["Technical Machine"], id="effect after an attack"),
        # Not on the card as text: labels, Energy costs, printed damage and the Pokémon's type.
        pytest.param("ability", [], id="Ability label"),
        pytest.param("attack", [], id="attack label"),
        pytest.param("lightning", [], id="type and cost"),
        pytest.param("water", [], id="cost on a Trainer"),
        pytest.param("120", [], id="printed damage"),
    ],
)
async def test_finds_words_in_names_and_effects_only(
    db_session: AsyncSession, open_search, keyword: str, expected: list[str]
) -> None:
    await _ingest_one_of_each_kind(db_session)

    async with open_search() as search:
        body = await search(keyword)

    assert _names(body) == expected
    assert body["total"] == len(expected)


@pytest.mark.parametrize(
    ("keyword", "matches"),
    [
        pytest.param("stadium ampharos thunder", True, id="spread over the card, any order"),
        pytest.param("ampharos supporter", False, id="one word missing"),
        pytest.param("amph spark", True, id="starts of words"),
        pytest.param("pharos", False, id="middle of a word"),
        pytest.param("  THUNDER   crash ", True, id="case and spaces"),
        pytest.param("opponent's", True, id="straight apostrophe"),
        pytest.param("opponent’s", True, id="curly apostrophe"),
    ],
)
async def test_every_word_has_to_start_a_word_on_the_card(
    db_session: AsyncSession, open_search, keyword: str, matches: bool
) -> None:
    await _ingest(
        db_session,
        make_tcgdex_pokemon(
            name="Ampharos",
            abilities=[{"type": "Ability", "name": "Wool", "effect": "Your opponent’s Stadium does nothing."}],
            attacks=[_attack("Thunder Crash", "Discard your opponent's hand. Spark.")],
        ),
    )

    async with open_search() as search:
        assert _names(await search(keyword)) == (["Ampharos"] if matches else [])


@pytest.mark.parametrize(
    ("keyword", "expected"),
    [
        ("poke ball", ["Poké Ball"]),
        ("POKÉ BALL", ["Poké Ball"]),
        ("mud slap", ["Mudbray"]),
        ("mud-slap", ["Mudbray"]),
        ("boss's orders", ["Boss’s Orders"]),
        ("boss’s orders", ["Boss’s Orders"]),
        ("orders.", ["Boss’s Orders"]),
        ("%", []),
        ("_", []),
        ("b%l", []),
        ("b_ll", []),
        ("\\", []),
    ],
)
async def test_spelling_differences_are_ignored_and_symbols_are_plain_text(
    db_session: AsyncSession, open_search, keyword: str, expected: list[str]
) -> None:
    await _ingest(
        db_session,
        make_tcgdex_trainer(id="me01-001", name="Poké Ball", effect="Flip a coin."),
        make_tcgdex_pokemon(id="me01-002", name="Mudbray", attacks=[_attack("Mud-Slap")]),
        make_tcgdex_trainer(id="me01-003", name="Boss’s Orders", effect="Switch in 1 Benched Pokémon."),
    )

    async with open_search() as search:
        assert _names(await search(keyword)) == expected


@pytest.mark.parametrize("keyword", [None, "", "   ", "\u0000"])
async def test_a_blank_box_filters_nothing(db_session: AsyncSession, open_search, keyword: str | None) -> None:
    await _ingest_one_of_each_kind(db_session)

    async with open_search() as search:
        assert (await search(keyword))["total"] == 4


async def test_more_than_100_characters_is_refused(client: AsyncClient) -> None:
    fits = await client.post("/search", json={"facets": {"keyword": "a" * 100}})
    too_long = await client.post("/search", json={"facets": {"keyword": "a" * 101}})

    assert (fits.status_code, too_long.status_code) == (200, 422)


async def test_a_card_has_to_match_the_keyword_and_every_filter(db_session: AsyncSession, open_search) -> None:
    def pokemon(number: int, name: str, **fields: object) -> dict:
        base = dict(types=["Fire"], hp=100, rarity="Rare", attacks=[_attack("Burn", "Draw a card.")])
        return make_tcgdex_pokemon(id=f"me01-{number:03}", name=name, **{**base, **fields})

    await _ingest(
        db_session,
        pokemon(1, "fits"),
        pokemon(2, "no keyword", attacks=[_attack("Burn", "Flip a coin.")]),
        pokemon(3, "rotated", regulationMark="D"),
        pokemon(4, "water", types=["Water"]),
        pokemon(5, "small", hp=60),
        pokemon(6, "common", rarity="Common"),
        make_tcgdex_trainer(id="me01-007", name="trainer", rarity="Rare", effect="Draw 2 cards."),
    )
    await _ingest(
        db_session,
        make_tcgdex_pokemon(
            id="me02-001", name="other set", types=["Fire"], hp=100, rarity="Rare", attacks=[_attack("Burn", "Draw.")]
        ),
        set_id="me02",
    )
    filters = {"format": "standard", "category": "Pokemon", "types": ["Fire"], "hp": {"gte": 90}, "set_id": "me01"}
    every_card_but = {
        "format": "rotated",
        "category": "trainer",
        "types": "water",
        "hp": "small",
        "set_id": "other set",
    }

    async with open_search() as search:
        body = await search("draw", filters=filters, facets={"rarity": ["Rare"]})
        assert (_names(body), body["total"]) == (["fits"], 1)

        any_rarity = await search("draw", filters=filters)
        assert (_names(any_rarity), any_rarity["total"]) == (["common", "fits"], 2)

        for field, also_found in every_card_but.items():
            relaxed = {**filters, field: None}
            if field == "category":  # a Trainer has no type or HP
                relaxed |= {"types": None, "hp": None}
            found = _names(await search("draw", filters=relaxed, facets={"rarity": ["Rare"]}))
            assert also_found in found, field
            assert "no keyword" not in found


async def _ingest_sort_groups(session: AsyncSession) -> None:
    def trainer(number: int, name: str, effect: str) -> dict:
        return make_tcgdex_trainer(id=f"me01-{number:03}", name=name, effect=effect)

    await _ingest(
        session,
        trainer(1, "Air Balloon", "A ball. Then poke it."),
        trainer(2, "Zubat Net", "Search for a Poké Ball card."),
        trainer(3, "Catcher", "Take 1 Poké Ball."),
        trainer(4, "Ball of Poke", "Flip a coin."),
        trainer(5, "Poké Ball", "Flip 2 coins."),
        trainer(6, "Aqua Poké Ball", "Flip 3 coins."),
        # The words are next to each other only across two different texts.
        make_tcgdex_pokemon(id="me01-007", name="Bidoof", attacks=[_attack("Poke", "Ball up.")]),
        # Same name as another card: the tie-break is its text.
        trainer(8, "Catcher", "Take 2 Poké Ball."),
    )


_IN_ORDER = [
    "Poké Ball",  # the name
    "Aqua Poké Ball",  # every word in the name
    "Ball of Poke",
    "Catcher",  # together, in order
    "Catcher",
    "Zubat Net",
    "Air Balloon",  # anywhere
    "Bidoof",
]


async def test_the_closest_matches_come_first(db_session: AsyncSession, open_search) -> None:
    await _ingest_sort_groups(db_session)

    async with open_search() as search:
        assert _names(await search("poke ball")) == _IN_ORDER


async def test_pages_follow_one_order(db_session: AsyncSession, open_search) -> None:
    await _ingest_sort_groups(db_session)

    async with open_search() as search:
        whole = await search("poke ball")
        pages = [await search("poke ball", limit=3, offset=offset) for offset in (0, 3, 6)]

    paged = [result["printing_id"] for page in pages for result in page["results"]]
    assert paged == [result["printing_id"] for result in whole["results"]]
    assert [page["total"] for page in pages] == [8, 8, 8]


async def test_a_keyword_alone_asks_no_model(db_session: AsyncSession, open_search) -> None:
    await _ingest_one_of_each_kind(db_session)
    parse, embedding, judge = _CountingParse(), _CountingEmbedding(), StubJudgeClient()

    async with open_search(parse, embedding, judge) as search:
        body = await search("heal 30")

    assert _names(body) == ["Potion"]
    assert (parse.calls, embedding.calls, judge.rounds) == (0, 0, [])


async def test_a_text_that_only_states_filters_keeps_the_keyword_s_order(db_session: AsyncSession, open_search) -> None:
    await _ingest_sort_groups(db_session)

    async with open_search(StubParseClient(ParseResult(filters={"category": "Trainer"}))) as search:
        body = await search("poke ball", query="trainers")

    assert _names(body) == [name for name in _IN_ORDER if name != "Bidoof"]


@pytest.mark.parametrize(
    ("concept", "tags"),
    [("", ["healing"]), ("heal", []), ("heal", ["healing"])],
    ids=["tag-match", "semantic", "rrf"],
)
async def test_a_concept_search_ranks_only_cards_with_the_keyword(
    db_session: AsyncSession, open_search, concept: str, tags: list[str]
) -> None:
    await _ingest_tagged_healers(db_session)

    parsed = ParseResult(concept=concept, concept_rewritten=concept, tags=tags)
    async with open_search(StubParseClient(parsed), StubEmbeddingClient()) as search:
        without = await search(query="cards that heal")
        body = await search("potion", query="cards that heal")

    assert without["total"] == 3
    assert (set(_names(body)), body["total"]) == ({"Potion", "Super Potion"}, 2)


async def test_the_judge_reads_only_cards_with_the_keyword(db_session: AsyncSession, open_search) -> None:
    await _ingest_tagged_healers(db_session)
    judge = StubJudgeClient({"Super Potion": 0.95, "Potion": 0.9, "Pokémon Center": 0.9})

    parsed = ParseResult(concept="heal", concept_rewritten="heal", tags=["healing"])
    async with open_search(StubParseClient(parsed), StubEmbeddingClient(), judge) as search:
        body = await search("potion", query="cards that heal")

    assert _names(body) == ["Super Potion", "Potion"]
    assert {name for names in judge.rounds for name in names} == {"Potion", "Super Potion"}


async def _ingest_tagged_healers(session: AsyncSession) -> None:
    await _ingest(
        session,
        make_tcgdex_trainer(id="me01-001", name="Potion", effect="Heal 30 damage from 1 of your Pokémon."),
        make_tcgdex_trainer(id="me01-002", name="Super Potion", effect="Heal 60 damage from 1 of your Pokémon."),
        make_tcgdex_trainer(id="me01-003", name="Pokémon Center", effect="Heal all damage from 1 of your Pokémon."),
    )
    for printing_id in ("me01-001", "me01-002", "me01-003"):
        card = await session.get(Card, printing_id)
        session.add(make_enrichment(dedupe_key=card.dedupe_key, tags=["healing"], vector=[0.0] * 1024))
    await session.commit()
    await run_effect_vector_pass(session, StubEmbeddingClient())


async def test_a_failed_parse_still_matches_the_text_against_names(db_session: AsyncSession, open_search) -> None:
    await _ingest_tagged_healers(db_session)

    async with open_search(_CountingParse()) as search:
        by_name = await search(query="otion")
        with_keyword = await search("60", query="otion")

    assert (_names(by_name), by_name["parse_failed"]) == (["Potion", "Super Potion"], True)
    assert _names(with_keyword) == ["Super Potion"]


async def test_cards_stored_before_keyword_search_are_found_after_a_restart(
    db_session: AsyncSession, open_search
) -> None:
    await _ingest_one_of_each_kind(db_session)
    await db_session.execute(text("ALTER TABLE cards DROP COLUMN keyword_text"))
    await db_session.commit()

    async with open_search() as search:
        found = {
            word: _names(await search(word))
            for word in ("ampharos", "sparkling", "coins", "heal 30", "fire", "knock", "discard", "attack", "120", "water")
        }

    assert found == {
        "ampharos": ["Ampharos"],
        "sparkling": ["Ampharos"],
        "coins": ["Ampharos"],
        "heal 30": ["Potion"],
        "fire": ["Ignition Energy"],
        "knock": ["Technical Machine"],
        "discard": ["Technical Machine"],
        "attack": [],
        "120": [],
        "water": [],
    }
