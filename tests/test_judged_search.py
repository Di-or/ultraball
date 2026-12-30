"""Concept searches ranked by the judge, through `POST /search` with stubbed hosted models.

Closeness of meaning is set by hand: the search's vector is the first axis, so a card's `close`
is how close its effect is to the search, and `side` is a second direction only steering follows.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.community.postgres import PostgresContainer

from app.catalog.models import Card
from app.clients.embedding_client import EMBEDDING_DIM, EmbeddingClient
from app.clients.judge_client import JudgeRequest
from app.clients.parse_client import ParseResult
from app.config import Settings
from app.enrichment.models import CardEnrichment, EffectSentenceVector
from app.main import create_app
from app.search import judged
from app.search.parse_cache import ParseCacheEntry
from tests.factories import make_card, make_enrichment
from tests.stubs import StubEmbeddingClient, StubJudgeClient, StubParseClient


def _vector(close: float, side: float = 0.0) -> list[float]:
    return [close, side, *([0.0] * (EMBEDDING_DIM - 2))]


class _QueryEmbeddingClient(StubEmbeddingClient):
    async def embed_query(self, text: str) -> list[float]:
        return _vector(1.0)


class _FailingEmbeddingClient(StubEmbeddingClient):
    async def embed_query(self, text: str) -> list[float]:
        raise RuntimeError("hosted embedding model unavailable")


def _card(name: str, close: float, *, side: float = 0.0, tags: tuple[str, ...] = (), **fields: object) -> list:
    """A card with one effect at that closeness, and its enrichment row."""
    sentence = f"This is the whole effect of {name}."
    return [
        make_card(id=f"sv1-{name}", dedupe_key=name, name=name, canonical_card_text=f"{name}\n{sentence}", **fields),
        make_enrichment(dedupe_key=name, tags=list(tags)),
        EffectSentenceVector(sentence=sentence, vector=_vector(close, side)),
    ]


def _cards(prefix: str, count: int, close: float, *, side: float = 0.0, tags: tuple[str, ...] = ()) -> list:
    """`count` cards, each a little less close than the one before: `prefix000` is the closest."""
    return [
        row
        for i in range(count)
        for row in _card(f"{prefix}{i:03}", close - i * 0.0001, side=side, tags=tags)
    ]


async def _seed(session: AsyncSession, *rows: list) -> None:
    session.add_all([row for group in rows for row in group])
    await session.commit()


def _names(prefix: str, *numbers: range) -> set[str]:
    return {f"{prefix}{i:03}" for span in numbers for i in span}


type Search = Callable[..., Awaitable[dict]]


@pytest.fixture
def open_search(postgres_container: PostgresContainer, db_session: AsyncSession):
    """Opens the app with a judge and a parse that found `tags`; yields a function that searches it."""

    @asynccontextmanager
    async def _open(
        judge: StubJudgeClient,
        *,
        tags: tuple[str, ...] = (),
        concept: str = "does the thing",
        rewritten: str | None = None,
        filters: dict | None = None,
        embedding_client: EmbeddingClient | None = None,
    ) -> AsyncIterator[Search]:
        app = create_app(
            Settings(database_url=postgres_container.get_connection_url()),
            parse_client=StubParseClient(
                ParseResult(filters=filters or {}, concept=concept, concept_rewritten=rewritten or concept, tags=list(tags))
            ),
            embedding_client=embedding_client or _QueryEmbeddingClient(),
            judge_client=judge,
        )
        async with app.router.lifespan_context(app):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

                async def search(query: str = "the thing", **body: object) -> dict:
                    response = await client.post("/search", json={"query": query, **body})
                    assert response.status_code == 200
                    return response.json()

                yield search

    return _open


def _groups(body: dict) -> dict[str, str | None]:
    return {result["name"]: result["group"] for result in body["results"]}


async def test_a_judged_result_carries_the_attacks_that_matched_the_attack_box(
    db_session: AsyncSession, open_search
) -> None:
    fits = [{"name": "Tap", "cost": ["Fire"], "damage": 20}, {"name": "Slam", "cost": ["Fire"], "damage": 200}]
    weak = [{"name": "Tap", "cost": ["Fire"], "damage": 20}]
    await _seed(db_session, _card("fits", 0.9, attacks=fits), _card("weak", 0.9, attacks=weak))
    judge = StubJudgeClient({"fits": 0.95, "weak": 0.95})

    async with open_search(judge, filters={"attack": {"damage": {"gte": 200}}}) as search:
        body = await search()

    [result] = body["results"]
    assert (result["name"], result["group"]) == ("fits", "exact")
    assert result["matched_attacks"] == [{"name": "Slam", "cost": 1, "damage": "200"}]


# ---------------------------------------------------------------- which cards are read


async def test_a_tagged_search_reads_the_30_closest_effects_and_every_card_with_the_tag(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _cards("near", 40, 0.9), _cards("tagged", 5, 0.1, tags=("draw",)))
    judge = StubJudgeClient({"near000": 0.95, "tagged000": 0.95})

    async with open_search(judge, tags=("draw",)) as search:
        body = await search()

    [only_round] = judge.rounds
    assert len(only_round) == 35
    assert set(only_round) == _names("near", range(30)) | _names("tagged", range(5))
    by_name = {result["name"]: result["matched"] for result in body["results"]}
    assert by_name == {
        "near000": {"tags": [], "semantic": True},
        "tagged000": {"tags": ["draw"], "semantic": False},
    }


async def test_a_card_is_as_close_as_its_closest_sentence_and_can_take_several_of_the_30_places(
    db_session: AsyncSession, open_search
) -> None:
    sentences = ["This first sentence is far away.", "This other sentence is the closest."]
    two_effects = "Twice\nAbility: Both-Ways - " + " ".join(sentences) + "\nAttack: Hit [Fire] - A second effect that is close."
    await _seed(
        db_session,
        [
            make_card(id="sv1-twice", dedupe_key="twice", name="Twice", canonical_card_text=two_effects),
            EffectSentenceVector(sentence=sentences[0], vector=_vector(0.0)),
            EffectSentenceVector(sentence=sentences[1], vector=_vector(0.99)),
            EffectSentenceVector(sentence="A second effect that is close.", vector=_vector(0.98)),
        ],
        _cards("near", 40, 0.9),
    )
    judge = StubJudgeClient({})

    async with open_search(judge, tags=("draw",)) as search:
        await search()

    assert judge.rounds[0][0] == "Twice"
    assert set(judge.rounds[0]) == {"Twice"} | _names("near", range(28))


@pytest.mark.parametrize(("tag", "reads_any_card"), [("trainer-search", True), ("draw", False)])
async def test_a_search_for_one_kind_of_card_also_reads_cards_that_take_any_card(
    db_session: AsyncSession, open_search, tag: str, reads_any_card: bool
) -> None:
    await _seed(db_session, _cards("near", 30, 0.9), _card("anycard", 0.1, tags=("any-card-search",)))
    judge = StubJudgeClient({})

    async with open_search(judge, tags=(tag,)) as search:
        await search()

    assert ("anycard" in judge.rounds[0]) is reads_any_card


@pytest.mark.parametrize(
    ("scores", "rounds"),
    [
        ({"near000": 0.9, "near001": 0.9, "near002": 0.9}, 3),  # then two weak rounds
        ({"near000": 0.9, "near001": 0.9, "near002": 0.89}, 1),
        ({"near000": 0.9, "near001": 0.9, "tagged000": 0.9}, 1),
        ({"near000": 0.9, "near001": 0.9, "anycard": 0.9}, 1),
    ],
)
async def test_a_tagged_search_goes_on_when_three_clear_matches_lack_the_tag(
    db_session: AsyncSession, open_search, scores: dict[str, float], rounds: int
) -> None:
    await _seed(
        db_session,
        _cards("near", 120, 0.9),
        _cards("tagged", 1, 0.1, tags=("trainer-search",)),
        _card("anycard", 0.1, tags=("any-card-search",)),
    )
    judge = StubJudgeClient(scores)

    async with open_search(judge, tags=("trainer-search",)) as search:
        await search()

    assert len(judge.rounds) == rounds


async def test_an_untagged_search_stops_after_two_weak_rounds_not_counting_the_opening(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _cards("near", 200, 0.9))
    judge = StubJudgeClient({})

    async with open_search(judge) as search:
        body = await search()

    assert [set(names) for names in judge.rounds] == [
        _names("near", range(0, 30)),
        _names("near", range(30, 60)),
        _names("near", range(60, 90)),
    ]
    assert (body["results"], body["total"]) == ([], 0)


async def test_a_round_with_a_fifth_worth_showing_is_not_weak_and_restarts_the_count(
    db_session: AsyncSession, open_search
) -> None:
    # Round 2 is weak (5 of 30), round 3 isn't (6 of 30), rounds 4 and 5 are.
    await _seed(db_session, _cards("near", 200, 0.9))
    judge = StubJudgeClient(dict.fromkeys(_names("near", range(30, 35), range(60, 66)), 0.2))

    async with open_search(judge) as search:
        await search()

    assert len(judge.rounds) == 5


async def test_judging_stops_at_300_cards(db_session: AsyncSession, open_search) -> None:
    await _seed(db_session, _cards("near", 320, 0.9))
    judge = StubJudgeClient(dict.fromkeys(_names("near", range(320)), 0.5))

    async with open_search(judge) as search:
        body = await search()

    assert [len(names) for names in judge.rounds] == [30] * 10
    assert body["total"] == 300


@pytest.mark.parametrize(
    ("scores", "is_steered"),
    [
        ([0.9, 0.9, 0.9], True),
        ([0.9, 0.9, 0.2], True),  # too few clear matches, so the partial one counts too
        ([0.9, 0.9, 0.19], False),
        ([0.9, 0.9], False),
    ],
)
async def test_the_next_round_moves_toward_the_matches_when_there_are_enough(
    db_session: AsyncSession, open_search, scores: list[float], is_steered: bool
) -> None:
    # The matches point sideways, where only `aside` cards are; `plain` cards are closer to the search.
    await _seed(
        db_session,
        _cards("match", 3, 0.9, side=0.4),
        _cards("filler", 27, 0.8),
        _cards("plain", 30, 0.5),
        _cards("aside", 30, 0.3, side=0.9),
    )
    judge = StubJudgeClient({f"match{i:03}": score for i, score in enumerate(scores)})

    async with open_search(judge) as search:
        await search()

    assert set(judge.rounds[0]) == _names("match", range(3)) | _names("filler", range(27))
    assert set(judge.rounds[1]) == _names("aside" if is_steered else "plain", range(30))


async def test_the_next_round_moves_away_from_the_misses(db_session: AsyncSession, open_search) -> None:
    # Without the push away from the misses, `like` cards (which lie the misses' way) would be closest.
    await _seed(
        db_session,
        _cards("match", 3, 0.9),
        _cards("miss", 27, 0.8, side=0.8),
        _cards("plain", 30, 0.5),
        _cards("like", 30, 0.52, side=0.3),
    )
    judge = StubJudgeClient(dict.fromkeys(_names("match", range(3)), 1.0))

    async with open_search(judge) as search:
        await search()

    assert set(judge.rounds[1]) == _names("plain", range(30))


@pytest.mark.parametrize("tags", [(), ("draw",)], ids=["no tag in the text", "tag in the text"])
async def test_only_cards_with_the_picked_tags_are_read(
    db_session: AsyncSession, open_search, tags: tuple[str, ...]
) -> None:
    await _seed(
        db_session,
        _card("exact", 0.5, tags=("gust", "draw")),
        _card("partly", 0.5, tags=("gust",)),
        _card("hidden", 0.5, tags=("gust",)),
        _card("untagged", 0.9),
        _card("othertag", 0.9, tags=("draw",)),
    )
    judge = StubJudgeClient({"exact": 0.95, "partly": 0.5, "untagged": 0.95, "othertag": 0.95})

    async with open_search(judge, tags=tags) as search:
        body = await search(facets={"tags": ["gust"]})

    assert {name for names in judge.rounds for name in names} == {"exact", "partly", "hidden"}
    assert (_groups(body), body["total"]) == ({"exact": "exact", "partly": "partly"}, 2)


async def test_only_cards_inside_the_filters_are_read(db_session: AsyncSession, open_search) -> None:
    await _seed(
        db_session,
        _card("item", 0.5, category="Trainer"),
        _card("pokemon", 0.9),
        _card("rotated", 0.9, category="Trainer", is_standard_legal=False),
        _card("common", 0.9, category="Trainer", rarity="Common"),
    )
    judge = StubJudgeClient({"item": 1.0})

    async with open_search(judge, filters={"category": "Trainer"}) as search:
        body = await search(facets={"rarity": ["Rare Holo"]})

    assert judge.rounds == [["item"]]
    assert _groups(body) == {"item": "exact"}


# ---------------------------------------------------------------- no kind of card named


_NAMES_NO_KIND = "Items that search my deck"
_EVERY_SEARCH_TAG = ("any-card-search", "pokemon-search", "energy-search", "trainer-search")


async def test_a_search_that_names_no_kind_reads_and_credits_cards_that_take_one_kind(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _cards("near", 30, 0.9), _card("ball", 0.1, tags=("pokemon-search",)))
    judge = StubJudgeClient({"ball": 1.0})

    async with open_search(judge, tags=("any-card-search",)) as search:
        body = await search(_NAMES_NO_KIND)

    assert [result["name"] for result in body["results"]] == ["ball"]
    assert body["results"][0]["matched"] == {"tags": ["pokemon-search"], "semantic": False}


async def test_a_search_that_names_no_kind_does_not_go_on_when_its_matches_carry_an_added_tag(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _cards("ball", 3, 0.95, tags=("pokemon-search",)), _cards("near", 60, 0.9))
    judge = StubJudgeClient(dict.fromkeys(_names("ball", range(3)), 1.0))

    async with open_search(judge, tags=("any-card-search",)) as search:
        await search(_NAMES_NO_KIND)

    assert len(judge.rounds) == 1


@pytest.mark.parametrize(
    ("query", "tags", "judge_tags", "judge_meaning"),
    [
        (_NAMES_NO_KIND, ("any-card-search",), _EVERY_SEARCH_TAG, _NAMES_NO_KIND),
        ("search my deck for any card", ("any-card-search",), ("any-card-search",), "Search your deck for any card."),
        ("search my deck for a supporter", ("trainer-search",), ("trainer-search",), "Search your deck for any card."),
    ],
)
async def test_the_judge_reads_the_player_s_words_only_when_tags_were_added_and_the_embedding_never_does(
    db_session: AsyncSession,
    open_search,
    query: str,
    tags: tuple[str, ...],
    judge_tags: tuple[str, ...],
    judge_meaning: str,
) -> None:
    class _RecordingEmbeddingClient(_QueryEmbeddingClient):
        embedded: list[str] = []

        async def embed_query(self, text: str) -> list[float]:
            self.embedded.append(text)
            return await super().embed_query(text)

    await _seed(db_session, _card("a", 0.9))
    judge = StubJudgeClient({"a": 1.0})
    embedding_client = _RecordingEmbeddingClient()

    async with open_search(
        judge, tags=tags, concept="Search your deck for any card.", embedding_client=embedding_client
    ) as search:
        await search(query)

    assert judge.requests == [JudgeRequest(query, judge_meaning, judge_tags)]
    assert embedding_client.embedded == ["Search your deck for any card."]


async def test_the_parse_cache_keeps_the_raw_reading_and_a_cached_search_is_widened_too(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _card("a", 0.9), _card("b", 0.9, rarity="Common"))
    judge = StubJudgeClient({"a": 1.0, "b": 1.0})

    async with open_search(judge, tags=("any-card-search",), concept="any card") as search:
        await search(_NAMES_NO_KIND)
        # Other facets, so the judge is asked again and shows what the cached reading gave it.
        await search(_NAMES_NO_KIND, facets={"rarity": ["Common"]})

    [cached] = await db_session.scalars(select(ParseCacheEntry))
    assert (cached.tags, cached.concept_rewritten) == (["any-card-search"], "any card")
    assert judge.requests == [JudgeRequest(_NAMES_NO_KIND, _NAMES_NO_KIND, _EVERY_SEARCH_TAG)] * 2


async def test_two_searches_with_the_same_reading_are_judged_apart_and_other_casing_is_not(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _card("a", 0.9))
    judge = StubJudgeClient({"a": 1.0})

    async with open_search(judge, tags=("any-card-search",)) as search:
        await search("items that search my deck")
        await search("ITEMS that search my deck")
        await search("items that look through my deck")

    assert [request.query for request in judge.requests] == [
        "items that search my deck",
        "items that look through my deck",
    ]


# ---------------------------------------------------------------- what is shown


async def test_scores_sort_cards_into_exact_partly_and_hidden(db_session: AsyncSession, open_search) -> None:
    scores = {"a": 0.2, "b": 0.85, "c": 0.849, "d": 0.199, "e": 1.0, "f": 0.849}
    await _seed(db_session, *(_card(name, 0.9) for name in scores))

    async with open_search(StubJudgeClient(scores)) as search:
        body = await search()

    # Best first, equal scores in a fixed order; `d` is hidden and not counted.
    assert list(_groups(body).items()) == [
        ("e", "exact"),
        ("b", "exact"),
        ("c", "partly"),
        ("f", "partly"),
        ("a", "partly"),
    ]
    assert body["total"] == 5


async def test_judging_leaves_the_stored_card_text_alone(db_session: AsyncSession, open_search) -> None:
    text = "oddish\nAttack: Tackle [Grass] 10 -\nAttack: Absorb [Grass/Colorless] 30 - This is the whole effect of oddish."
    await _seed(db_session, _card("oddish", 0.9))
    await db_session.execute(update(Card).values(canonical_card_text=text))
    await db_session.commit()

    async with open_search(StubJudgeClient({"oddish": 1.0})) as search:
        body = await search()

    assert _groups(body) == {"oddish": "exact"}
    assert await db_session.scalar(select(Card.canonical_card_text)) == text


# ---------------------------------------------------------------- paging and the cache


async def test_the_next_page_and_a_repeat_come_from_the_same_list_without_judging(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _cards("near", 6, 0.9))
    judge = StubJudgeClient({f"near{i:03}": 0.3 + i * 0.1 for i in range(6)})

    async with open_search(judge) as search:
        first = await search("The Thing", limit=4)
        second = await search("The Thing", limit=4, offset=4)
        repeat = await search("  the  thing ", limit=4)

    assert len(judge.rounds) == 1
    assert list(_groups(first)) == ["near005", "near004", "near003", "near002"]
    assert list(_groups(second)) == ["near001", "near000"]
    assert (first["total"], second["total"]) == (6, 6)
    assert repeat["results"] == first["results"]


async def test_a_cached_judged_search_shows_the_printing_that_matches_now(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(
        db_session,
        _card("near", 0.9, regulation_mark="I", rarity="Double rare"),
        [
            make_card(
                id="sv1-gold", dedupe_key="near", name="near", rarity="Hyper rare", canonical_card_text="unused",
                image="https://assets.tcgdex.net/en/sv/sv1/gold",
            )
        ],
    )
    judge = StubJudgeClient({"near": 0.95})

    async with open_search(judge) as search:
        plain = await search()
        rounds = len(judge.rounds)
        gold = await search(facets={"rarity": ["Hyper rare"]})

    assert len(judge.rounds) == rounds  # the same card is left, so the list came from the cache
    assert [result["printing_id"] for result in plain["results"]] == ["sv1-near"]
    [result] = gold["results"]
    assert (result["printing_id"], result["group"]) == ("sv1-gold", "exact")
    assert result["image"] == "https://assets.tcgdex.net/en/sv/sv1/gold/low.webp"


@pytest.mark.parametrize("change", ["query", "facets", "tags", "card text", "effect vectors"])
async def test_a_search_is_judged_again_when_anything_behind_it_changes(
    db_session: AsyncSession, open_search, change: str
) -> None:
    # `other` falls outside the facet below, which changes what there is to judge.
    await _seed(db_session, _card("only", 0.9), _card("other", 0.5, rarity="Common"))
    judge = StubJudgeClient({"only": 1.0})

    async with open_search(judge) as search:
        await search()
        body: dict[str, object] = {}
        if change == "query":
            body = {"query": "another thing"}
        elif change == "facets":
            body = {"facets": {"rarity": ["Rare Holo"]}}
        elif change == "tags":
            await db_session.execute(update(CardEnrichment).values(tags=["draw"]))
        elif change == "card text":
            await db_session.execute(update(Card).values(canonical_card_text=Card.canonical_card_text + "\nMore text."))
        else:
            db_session.add(EffectSentenceVector(sentence="A new sentence.", vector=_vector(0.1)))
        await db_session.commit()
        await search(**body)

    assert len(judge.rounds) == 2


async def test_another_parse_of_the_same_query_is_judged_again(db_session: AsyncSession, open_search) -> None:
    await _seed(db_session, _card("only", 0.9, tags=("draw",)))
    judge = StubJudgeClient({"only": 1.0})

    async with open_search(judge) as search:
        await search()
    await db_session.execute(delete(ParseCacheEntry))
    await db_session.commit()
    async with open_search(judge, tags=("draw",)) as search:
        await search()

    assert [request.tags for request in judge.requests] == [(), ("draw",)]


async def test_a_filter_set_before_or_after_the_text_gives_the_same_list_from_one_judging(
    db_session: AsyncSession, open_search
) -> None:
    fire = [_card(f"fire{i}", 0.9) for i in range(4)]
    await _seed(db_session, *fire, _card("water", 0.9, types=["Water"]))
    scores = {"fire0": 0.5, "fire1": 0.95, "fire2": 0.3, "fire3": 0.9, "water": 1.0}
    judge = StubJudgeClient(scores)
    panel = {"filters": {"types": ["Fire"]}}

    async with open_search(judge) as search:
        await search()
        text_first = await search(**panel)
        await search(query=None, **panel)
        filter_first = await search(**panel)

    assert [len(names) for names in judge.rounds] == [5, 4]
    assert [r["name"] for r in text_first["results"]] == ["fire1", "fire3", "fire0", "fire2"]
    assert filter_first["results"] == text_first["results"]


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ({"facets": {"regulation_mark": ["H", "I"]}}, {"facets": {"regulation_mark": ["I", "H"]}}),
        ({"filters": {"types": ["Fire", "Water"]}}, {"filters": {"types": ["Water", "Fire"]}}),
        ({}, {"filters": {"hp": {}, "types": [], "attack": {"cost": {}}}, "facets": {"rarity": []}}),
        ({}, {"filters": {"hp": {"gte": 80}}}),  # the text already asks for more than that
    ],
)
async def test_filters_that_mean_the_same_reuse_the_judged_list(
    db_session: AsyncSession, open_search, one: dict, other: dict
) -> None:
    await _seed(db_session, _card("big", 0.9, hp=200), _card("small", 0.9, hp=60))
    judge = StubJudgeClient({"big": 1.0})

    async with open_search(judge, filters={"hp": {"gte": 101}}) as search:
        first = await search(**one)
        second = await search(**other)

    assert judge.rounds == [["big"]]
    assert first["results"] == second["results"]


# ---------------------------------------------------------------- a label that is off


_HEALS = {"concept": "heal", "rewritten": "Heal damage from 1 of your Pokemon."}


async def test_the_judge_hears_nothing_of_a_filter_whose_label_is_off(db_session: AsyncSession, open_search) -> None:
    await _seed(db_session, _card("fire", 0.9), _card("water", 0.9, types=["Water"]))
    judge = StubJudgeClient({"fire": 1.0, "water": 1.0})
    text = "fire pokemon that heal"

    async with open_search(judge, filters={"types": ["Fire"]}, **_HEALS) as search:
        on = await search(text)
        off = await search(text, filters_off=["types"])
        unstated = await search(text, filters_off=["retreat"])

    assert set(_groups(on)) == set(_groups(unstated)) == {"fire"}
    assert set(_groups(off)) == {"fire", "water"}
    # Turning off a filter the text never stated is the same search, so it isn't judged again.
    assert judge.requests == [
        JudgeRequest(text, _HEALS["rewritten"], ()),
        JudgeRequest(_HEALS["concept"], _HEALS["rewritten"], ()),
    ]


async def test_the_judge_hears_nothing_of_an_off_label_when_the_search_names_no_kind_either(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _card("ball", 0.9))
    judge = StubJudgeClient({"ball": 1.0})
    text = "Fire cards that search my deck"

    async with open_search(
        judge,
        tags=("any-card-search",),
        filters={"types": ["Fire"]},
        concept="search my deck",
        rewritten="Search your deck for any card.",
    ) as search:
        await search(text)
        await search(text, filters_off=["types"])

    on, off = judge.requests
    assert (on.query, on.meaning) == (text, text)
    assert (off.query, off.meaning) == ("search my deck", "search my deck")
    assert on.tags == off.tags == _EVERY_SEARCH_TAG


async def test_searches_the_judge_reads_alike_but_that_embed_different_words_are_judged_apart(
    db_session: AsyncSession, open_search
) -> None:
    # The embedded words pick the cards to read, so they can lead to another list.
    await _seed(db_session, _card("ball", 0.9))
    judge = StubJudgeClient({"ball": 1.0})
    reading = {"tags": ("any-card-search",), "filters": {"types": ["Fire"]}, "concept": "search my deck"}

    async with open_search(judge, rewritten="Search your deck for a card.", **reading) as search:
        await search("Fire cards that search my deck", filters_off=["types"])
    async with open_search(judge, rewritten="Look through your deck.", **reading) as search:
        await search("Fire-type cards that search my deck", filters_off=["types"])

    assert judge.requests[0] == judge.requests[1]
    assert len(judge.rounds) == 2


# ---------------------------------------------------------------- when something fails


async def test_a_failed_opening_round_falls_back_to_the_ranking_without_a_judge_and_is_not_kept(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _cards("tagged", 2, 0.9, tags=("draw",)), _cards("near", 2, 0.5))
    judge = StubJudgeClient({"near000": 1.0}, fail_on_round=1)

    async with open_search(judge, tags=("draw",)) as search:
        fallback = await search()
        judged = await search()

    # The fallback ranking: only the tagged cards, since these cards have no description vector.
    assert _groups(fallback) == {"tagged000": None, "tagged001": None}
    assert _groups(judged) == {"near000": "exact"}


async def test_a_failed_later_round_shows_what_was_judged_and_is_not_kept(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _cards("near", 70, 0.9))
    judge = StubJudgeClient({"near000": 1.0, "near035": 0.5}, fail_on_round=2)

    async with open_search(judge) as search:
        partial = await search()
        complete = await search()

    assert _groups(partial) == {"near000": "exact"}
    assert _groups(complete) == {"near000": "exact", "near035": "partly"}


async def test_a_failed_query_embedding_falls_back_without_judging(db_session: AsyncSession, open_search) -> None:
    await _seed(db_session, _card("tagged", 0.9, tags=("draw",)))
    judge = StubJudgeClient({"tagged": 1.0})

    async with open_search(judge, tags=("draw",), embedding_client=_FailingEmbeddingClient()) as search:
        body = await search()

    assert _groups(body) == {"tagged": None}
    assert judge.rounds == []


async def test_a_catalog_without_effect_vectors_falls_back_without_judging(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _card("tagged", 0.9, tags=("draw",))[:2])
    judge = StubJudgeClient({"tagged": 1.0})

    async with open_search(judge, tags=("draw",)) as search:
        body = await search()

    assert _groups(body) == {"tagged": None}
    assert judge.rounds == []


async def test_a_catalog_with_only_part_of_its_effect_vectors_falls_back_without_judging(
    db_session: AsyncSession, open_search
) -> None:
    # As after a first run that failed half-way: judging would silently hide the other cards.
    not_embedded = [row for i in range(5) for row in _card(f"missing{i}", 0.9, tags=("draw",))[:2]]
    await _seed(db_session, not_embedded, _cards("near", 5, 0.5))
    judge = StubJudgeClient({"near000": 1.0})

    async with open_search(judge, tags=("draw",)) as search:
        body = await search()

    assert set(_groups(body).items()) == {(f"missing{i}", None) for i in range(5)}
    assert judge.rounds == []


async def test_a_search_that_takes_too_long_shows_what_was_judged_and_is_not_kept(
    db_session: AsyncSession, open_search, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _HangsOnRoundTwo(StubJudgeClient):
        async def score(self, request: JudgeRequest, card_texts: Sequence[str]) -> list[float]:
            scores = await super().score(request, card_texts)
            if len(self.rounds) == 2:
                await asyncio.sleep(60)
            return scores

    monkeypatch.setattr(judged, "_MAX_SECONDS", 1.0)
    await _seed(db_session, _cards("near", 70, 0.9))
    judge = _HangsOnRoundTwo({"near000": 1.0, "near035": 0.5})

    async with open_search(judge) as search:
        partial = await search()
        complete = await search()

    assert _groups(partial) == {"near000": "exact"}
    assert _groups(complete) == {"near000": "exact", "near035": "partly"}


async def test_the_same_search_twice_at_once_shows_one_list(db_session: AsyncSession, open_search) -> None:
    class _ScoresVary(StubJudgeClient):
        """Both searches are in the opening round before either is answered, and get other scores."""

        both_asked = asyncio.Event()

        async def score(self, request: JudgeRequest, card_texts: Sequence[str]) -> list[float]:
            self.rounds.append([])
            call = len(self.rounds)
            if call == 2:
                self.both_asked.set()
            await asyncio.wait_for(self.both_asked.wait(), 10)
            return [0.9 if i % 2 == call % 2 else 0.5 for i in range(len(card_texts))]

    await _seed(db_session, _cards("near", 4, 0.9))
    judge = _ScoresVary()

    async with open_search(judge) as search:
        # The parse is cached first, so that the two searches meet only at the judge.
        await search(filters={}, facets={"rarity": ["None such"]})
        first, second = await asyncio.gather(search(), search())

    assert len(judge.rounds) == 2
    assert first["results"] == second["results"]


async def test_a_card_whose_effect_is_not_embedded_yet_is_still_read_through_its_tags(
    db_session: AsyncSession, open_search
) -> None:
    await _seed(db_session, _card("new", 0.9, tags=("draw",))[:2], _cards("old", 5, 0.5))
    judge = StubJudgeClient({"new": 1.0})

    async with open_search(judge, tags=("draw",)) as search:
        body = await search()

    assert _groups(body) == {"new": "exact"}


async def test_a_filters_only_search_never_calls_the_judge(db_session: AsyncSession, open_search) -> None:
    await _seed(db_session, _card("a", 0.9))
    judge = StubJudgeClient({"a": 1.0})

    async with open_search(judge, concept="") as search:
        with_query = await search()
        browsing = await search(query=None)

    assert _groups(with_query) == _groups(browsing) == {"a": None}
    assert judge.rounds == []
