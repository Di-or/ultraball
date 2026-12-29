from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.community.postgres import PostgresContainer

from app.catalog.set_models import CatalogSet
from app.clients.embedding_client import EmbeddingClient
from app.clients.parse_client import ParseClient, ParseResult
from app.config import Settings
from app.enrichment import status
from app.main import create_app
from app.search.embedding_cache import QueryEmbeddingCacheEntry
from app.search.parse import PARSE_VERSION
from app.search.parse_cache import ParseCacheEntry, make_cache_key
from tests.factories import make_card as _card
from tests.factories import make_enrichment as _enrichment
from tests.stubs import StubEmbeddingClient, StubJudgeClient, StubParseClient


class _CountingParseClient(ParseClient):
    """Wraps a stub and counts how many times the hosted model would be invoked."""

    def __init__(self, canned: ParseResult) -> None:
        self._stub = StubParseClient(canned)
        self.call_count = 0
        self.sets_seen: list[Sequence[CatalogSet]] = []

    async def parse(self, query: str, sets: Sequence[CatalogSet]) -> ParseResult:
        self.call_count += 1
        self.sets_seen.append(sets)
        return await self._stub.parse(query, sets)


class _FailingParseClient(ParseClient):
    def __init__(self) -> None:
        self.call_count = 0

    async def parse(self, query: str, sets: Sequence[CatalogSet]) -> ParseResult:
        self.call_count += 1
        raise RuntimeError("hosted parse model unavailable")


class _CountingEmbeddingClient(EmbeddingClient):
    """Wraps a stub and counts how many times the hosted embedding model would be invoked."""

    def __init__(self) -> None:
        self._stub = StubEmbeddingClient()
        self.call_count = 0

    async def embed_query(self, text: str) -> list[float]:
        self.call_count += 1
        return await self._stub.embed_query(text)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._stub.embed_documents(texts)


class _FailingEmbeddingClient(EmbeddingClient):
    async def embed_query(self, text: str) -> list[float]:
        raise RuntimeError("hosted embedding model unavailable")

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("hosted embedding model unavailable")


@asynccontextmanager
async def _client_with_parse_client(
    postgres_container: PostgresContainer, parse_client: ParseClient
) -> AsyncIterator[AsyncClient]:
    settings = Settings(database_url=postgres_container.get_connection_url())
    app = create_app(settings, parse_client=parse_client, judge_client=StubJudgeClient())

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


@asynccontextmanager
async def _client_with_clients(
    postgres_container: PostgresContainer,
    parse_client: ParseClient,
    embedding_client: EmbeddingClient,
) -> AsyncIterator[AsyncClient]:
    settings = Settings(database_url=postgres_container.get_connection_url())
    app = create_app(
        settings, parse_client=parse_client, embedding_client=embedding_client, judge_client=StubJudgeClient()
    )

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


async def test_search_returns_the_gated_output_contract(client: AsyncClient, db_session: AsyncSession) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Charizard"),
            _card(id="b", dedupe_key="b", name="Blastoise", types=["Water"]),
        ]
    )
    await db_session.commit()

    response = await client.post("/search", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 30
    assert body["offset"] == 0
    assert {r["name"] for r in body["results"]} == {"Charizard", "Blastoise"}
    assert body["results"][0]["printing_id"] == "b"  # name A→Z: Blastoise before Charizard
    assert set(body["results"][0]) == {
        "printing_id",
        "name",
        "category",
        "hp",
        "types",
        "stage",
        "sub_category",
        "regulation_mark",
        "rarity",
        "set_id",
        "set_code",
        "local_id",
        "is_standard_legal",
        "image",
        "matched",
        "group",
        "matched_attacks",
    }


async def test_search_tiles_carry_the_entity_art_falling_back_to_a_printing_that_has_some(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            # Representative (newest mark) has no art; the older printing of the same text does.
            _card(id="sv1-1", dedupe_key="charizard", name="Charizard", regulation_mark="I", image=None),
            _card(id="swsh1-1", dedupe_key="charizard", name="Charizard", regulation_mark="H"),
            _card(id="sv1-2", dedupe_key="blastoise", name="Blastoise", image=None),
        ]
    )
    await db_session.commit()

    response = await client.post("/search", json={})

    images = {r["printing_id"]: r["image"] for r in response.json()["results"]}
    assert images == {
        "sv1-1": "https://assets.tcgdex.net/en/swsh/swsh1/1/low.webp",
        "sv1-2": None,
    }


async def test_search_applies_structured_filters(client: AsyncClient, db_session: AsyncSession) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Charizard", types=["Fire"]),
            _card(id="b", dedupe_key="b", name="Blastoise", types=["Water"]),
        ]
    )
    await db_session.commit()

    response = await client.post("/search", json={"filters": {"types": ["Water"]}})

    body = response.json()
    assert body["total"] == 1
    assert body["results"][0]["name"] == "Blastoise"


async def test_search_results_carry_the_attacks_that_matched_the_attack_box(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    attacks = [
        {"name": "Call for Family", "cost": ["Colorless"]},
        {"name": "Free Swing", "damage": 30},
        {"name": "Inferno Onrush", "cost": ["Fire", "Fire", "Colorless"], "damage": "210+"},
    ]
    db_session.add(_card(id="a", dedupe_key="a", name="Darmanitan", attacks=attacks))
    await db_session.commit()

    async def matched(filters: dict) -> list[dict]:
        [result] = (await client.post("/search", json={"filters": filters})).json()["results"]
        return result["matched_attacks"]

    assert await matched({"attack": {"damage": {"gte": 200}}}) == [
        {"name": "Inferno Onrush", "cost": 3, "damage": "210+"}
    ]
    assert await matched({"attack": {"cost": {"lte": 1}}}) == [
        {"name": "Call for Family", "cost": 1, "damage": None},
        {"name": "Free Swing", "cost": 0, "damage": "30"},
    ]
    assert await matched({}) == []


async def test_search_a_typed_attack_search_sets_the_box_and_lists_the_matching_attacks(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Fits", attacks=[{"name": "Slam", "cost": ["Fire"], "damage": 200}]),
            _card(id="b", dedupe_key="b", name="Weak", attacks=[{"name": "Tap", "cost": ["Fire"], "damage": 20}]),
        ]
    )
    await db_session.commit()

    canned = ParseResult(filters={"attack": {"cost": {"lte": 2}, "damage": {"gte": 200}}})
    async with _client_with_parse_client(postgres_container, StubParseClient(canned)) as client:
        response = await client.post("/search", json={"query": "200 or more damage for 2 energy or less"})

    body = response.json()
    assert [r["name"] for r in body["results"]] == ["Fits"]
    assert body["results"][0]["matched_attacks"] == [{"name": "Slam", "cost": 1, "damage": "200"}]
    assert body["text_filters"]["attack"] == {"cost": {"gte": None, "lte": 2}, "damage": {"gte": 200, "lte": None}}


async def test_search_empty_gate_is_not_an_error(client: AsyncClient, db_session: AsyncSession) -> None:
    response = await client.post("/search", json={"filters": {"category": "Energy"}})

    assert response.status_code == 200
    body = response.json()
    assert body["results"] == []
    assert body["total"] == 0


async def test_search_query_fills_the_gate_from_the_parse_object(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Charizard", hp=170),
            _enrichment(dedupe_key="a", tags=["acceleration"]),
            _card(id="b", dedupe_key="b", name="Regieleki", hp=90),
            _enrichment(dedupe_key="b", tags=["acceleration"]),
        ]
    )
    await db_session.commit()

    canned = ParseResult(filters={"hp": {"lte": 130}}, concept="acceleration", tags=["acceleration"])
    async with _client_with_parse_client(postgres_container, StubParseClient(canned)) as client:
        response = await client.post("/search", json={"query": "energy accel under 130 HP"})

    body = response.json()
    assert body["total"] == 1
    assert body["results"][0]["name"] == "Regieleki"
    assert body["text_filters"]["hp"] == {"gte": None, "lte": 130}


async def test_search_a_parse_failure_degrades_to_the_name_within_the_panel_s_filters(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Charizard", is_standard_legal=True),
            _card(id="b", dedupe_key="b", name="Dark Charizard", types=["Darkness"]),
            _card(id="c", dedupe_key="c", name="Old Charizard", is_standard_legal=False),
            _card(id="d", dedupe_key="d", name="Blastoise"),
        ]
    )
    await db_session.commit()

    async with _client_with_parse_client(postgres_container, _FailingParseClient()) as client:
        default_panel = await client.post("/search", json={"query": "charizard"})
        darkness = await client.post("/search", json={"query": "charizard", "filters": {"types": ["Darkness"]}})

    assert default_panel.status_code == 200
    body = default_panel.json()
    assert [r["name"] for r in body["results"]] == ["Charizard", "Dark Charizard"]
    assert body["parse_failed"] is True
    assert [r["name"] for r in darkness.json()["results"]] == ["Dark Charizard"]


async def test_search_a_failed_parse_is_not_cached_so_it_is_retried(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    parse_client = _FailingParseClient()

    async with _client_with_parse_client(postgres_container, parse_client) as client:
        await client.post("/search", json={"query": "charizard"})
        await client.post("/search", json={"query": "charizard"})

    assert parse_client.call_count == 2


async def test_search_a_repeat_query_does_not_re_invoke_the_parse_model(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    canned = ParseResult(filters={"category": "Pokemon"})
    counting_client = _CountingParseClient(canned)

    async with _client_with_parse_client(postgres_container, counting_client) as client:
        await client.post("/search", json={"query": "  Energy   Accel  "})
        await client.post("/search", json={"query": "energy accel", "filters": {"types": ["Fire"]}, "filters_off": ["category"]})

    assert counting_client.call_count == 1
    cached = await db_session.scalars(select(ParseCacheEntry))
    assert len(list(cached)) == 1


async def test_search_parses_and_caches_against_the_set_list_loaded_at_startup(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="sv06-1", dedupe_key="a", set_id="sv06", set_code="TWM", set_name="Twilight Masquerade"),
            _card(id="sv06-2", dedupe_key="b", set_id="sv06", set_code="TWM", set_name="Twilight Masquerade"),
            _card(id="sv01-1", dedupe_key="c", set_id="sv01", set_code="SVI", set_name="Scarlet & Violet"),
        ]
    )
    await db_session.commit()
    counting_client = _CountingParseClient(ParseResult(filters={"set_id": "sv06"}))

    async with _client_with_parse_client(postgres_container, counting_client) as client:
        await client.post("/search", json={"query": "TWM supporters"})

    expected_sets = (
        CatalogSet(id="sv01", code="SVI", name="Scarlet & Violet"),
        CatalogSet(id="sv06", code="TWM", name="Twilight Masquerade"),
    )
    assert [set(sets) for sets in counting_client.sets_seen] == [set(expected_sets)]
    cached = list(await db_session.scalars(select(ParseCacheEntry)))
    assert [entry.cache_key for entry in cached] == [make_cache_key("twm supporters", PARSE_VERSION, expected_sets)]


async def test_search_query_with_tags_routes_to_tag_match_ranking(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Charizard"),
            _enrichment(dedupe_key="a", tags=["draw", "pokemon-search"]),
            _card(id="b", dedupe_key="b", name="Blastoise"),
            _enrichment(dedupe_key="b", tags=["draw"]),
            _card(id="c", dedupe_key="c", name="Pikachu"),
            _enrichment(dedupe_key="c", tags=["gust"]),
        ]
    )
    await db_session.commit()

    canned = ParseResult(filters={}, concept="draw power", tags=["draw", "pokemon-search"])
    async with _client_with_parse_client(postgres_container, StubParseClient(canned)) as client:
        response = await client.post("/search", json={"query": "cards that draw and search"})

    body = response.json()
    assert body["total"] == 2
    assert [r["name"] for r in body["results"]] == ["Charizard", "Blastoise"]
    assert body["results"][0]["matched"]["tags"] == ["draw", "pokemon-search"]
    assert body["results"][1]["matched"]["tags"] == ["draw"]


async def test_search_without_tags_carries_no_matched_signals(client: AsyncClient, db_session: AsyncSession) -> None:
    db_session.add_all([_card(id="a", dedupe_key="a", name="Charizard")])
    await db_session.commit()

    response = await client.post("/search", json={})

    body = response.json()
    assert body["results"][0]["matched"] is None


async def test_search_concept_only_query_routes_to_semantic_ranking(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Charizard"),
            _enrichment(dedupe_key="a", vector=[0.0] * 1024),
        ]
    )
    await db_session.commit()

    canned = ParseResult(filters={}, concept="acceleration", concept_rewritten="attach extra energy", tags=[])
    async with _client_with_clients(postgres_container, StubParseClient(canned), StubEmbeddingClient()) as client:
        response = await client.post("/search", json={"query": "energy accel"})

    body = response.json()
    assert body["total"] == 1
    assert body["results"][0]["name"] == "Charizard"
    assert body["results"][0]["matched"]["semantic"] is True
    assert body["results"][0]["matched"]["tags"] == []


async def test_search_empty_concept_skips_the_semantic_path(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all([_card(id="a", dedupe_key="a", name="Charizard")])
    await db_session.commit()

    canned = ParseResult(filters={}, concept="", concept_rewritten="", tags=[])
    embedding_client = _CountingEmbeddingClient()
    async with _client_with_clients(postgres_container, StubParseClient(canned), embedding_client) as client:
        response = await client.post("/search", json={"query": "charizard"})

    body = response.json()
    assert embedding_client.call_count == 0
    assert body["results"][0]["matched"] is None


async def test_search_a_repeat_concept_does_not_re_invoke_the_embedding_model(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    canned = ParseResult(filters={}, concept="acceleration", concept_rewritten="attach extra energy", tags=[])
    embedding_client = _CountingEmbeddingClient()

    async with _client_with_clients(postgres_container, StubParseClient(canned), embedding_client) as client:
        await client.post("/search", json={"query": "energy accel"})
        await client.post("/search", json={"query": "energy accel again"})

    assert embedding_client.call_count == 1
    cached = await db_session.scalars(select(QueryEmbeddingCacheEntry))
    assert len(list(cached)) == 1


async def test_search_mixed_query_routes_to_rrf_merge(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Both"),
            _enrichment(dedupe_key="a", tags=["draw", "pokemon-search"], vector=[0.0] * 1024),
            _card(id="b", dedupe_key="b", name="TagOnly"),
            _enrichment(dedupe_key="b", tags=["draw"], vector=None),
        ]
    )
    await db_session.commit()

    canned = ParseResult(
        filters={}, concept="draw power", concept_rewritten="draw a card", tags=["draw", "pokemon-search"]
    )
    async with _client_with_clients(postgres_container, StubParseClient(canned), StubEmbeddingClient()) as client:
        response = await client.post("/search", json={"query": "cards that draw and search"})

    body = response.json()
    assert body["total"] == 2
    assert [r["name"] for r in body["results"]] == ["Both", "TagOnly"]
    assert body["results"][0]["matched"] == {"tags": ["draw", "pokemon-search"], "semantic": True}
    assert body["results"][1]["matched"] == {"tags": ["draw"], "semantic": False}


async def test_search_semantic_ranking_skips_vectors_from_an_older_enrichment_version(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Current"),
            _enrichment(dedupe_key="a", vector=[0.0] * 1024),
            _card(id="b", dedupe_key="b", name="StalePrompt"),
            _enrichment(dedupe_key="b", vector=[0.0] * 1024, prompt_version="older"),
            _card(id="c", dedupe_key="c", name="StaleTaxonomy"),
            _enrichment(dedupe_key="c", vector=[0.0] * 1024, taxonomy_version="older"),
        ]
    )
    await db_session.commit()

    canned = ParseResult(filters={}, concept="acceleration", concept_rewritten="attach extra energy", tags=[])
    async with _client_with_clients(postgres_container, StubParseClient(canned), StubEmbeddingClient()) as client:
        response = await client.post("/search", json={"query": "energy accel"})

    body = response.json()
    assert body["total"] == 1
    assert [r["name"] for r in body["results"]] == ["Current"]


async def test_search_semantic_ranking_skips_a_vector_whose_card_awaits_a_new_description(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    # A row submitted before submission cleared vectors carries the current stamp
    # but still holds the vector of its old description; so might one whose batch then failed.
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Current"),
            _enrichment(dedupe_key="a", vector=[0.0] * 1024),
            _card(id="b", dedupe_key="b", name="Pending"),
            _enrichment(dedupe_key="b", vector=[0.0] * 1024, status=status.PENDING),
            _card(id="c", dedupe_key="c", name="Failed"),
            _enrichment(dedupe_key="c", vector=[0.0] * 1024, status=status.FAILED),
        ]
    )
    await db_session.commit()

    canned = ParseResult(filters={}, concept="acceleration", concept_rewritten="attach extra energy", tags=[])
    async with _client_with_clients(postgres_container, StubParseClient(canned), StubEmbeddingClient()) as client:
        response = await client.post("/search", json={"query": "energy accel"})

    body = response.json()
    assert [r["name"] for r in body["results"]] == ["Current"]


async def test_search_an_older_enrichment_version_still_tag_matches_without_the_semantic_signal(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="a", dedupe_key="a", name="Stale"),
            _enrichment(dedupe_key="a", tags=["draw"], vector=[0.0] * 1024, prompt_version="older"),
        ]
    )
    await db_session.commit()

    canned = ParseResult(filters={}, concept="draw power", concept_rewritten="draw a card", tags=["draw"])
    async with _client_with_clients(postgres_container, StubParseClient(canned), StubEmbeddingClient()) as client:
        response = await client.post("/search", json={"query": "cards that draw"})

    body = response.json()
    assert body["total"] == 1
    assert body["results"][0]["matched"] == {"tags": ["draw"], "semantic": False}


async def test_search_an_embedding_failure_degrades_to_the_plain_gate(
    postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    db_session.add_all([_card(id="a", dedupe_key="a", name="Charizard")])
    await db_session.commit()

    canned = ParseResult(filters={}, concept="acceleration", concept_rewritten="attach extra energy", tags=[])
    async with _client_with_clients(postgres_container, StubParseClient(canned), _FailingEmbeddingClient()) as client:
        response = await client.post("/search", json={"query": "energy accel"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["results"][0]["matched"] is None
