"""Filters that describe a printing (Standard, set, regulation mark, rarity), through `POST /search`:
a card matches when one of its printings matches them all, and that printing is the one shown (issue #182).
"""

from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.models import Card
from app.clients.parse_client import ParseResult
from tests.factories import make_card, make_enrichment
from tests.test_stacked_search import open_search  # noqa: F401  (fixture)

_ART = "https://assets.tcgdex.net/en/sv"


def _printing(printing_id: str, dedupe_key: str = "fezandipiti", **fields: object) -> Card:
    set_id, local_id = printing_id.split("-")
    return make_card(
        id=printing_id,
        **{
            "dedupe_key": dedupe_key,
            "name": dedupe_key,
            "set_id": set_id,
            "local_id": local_id,
            "image": f"{_ART}/{set_id}/{local_id}",
            **fields,
        },
    )


async def _seed_fezandipiti(session: AsyncSession) -> None:
    """One card in three printings, best first: `sv10-1` is the representative."""
    session.add_all(
        [
            _printing("sv10-1", regulation_mark="I", rarity="Double rare", release_date=date(2025, 5, 30)),
            _printing("sv08-2", regulation_mark="H", rarity="Special illustration rare", release_date=date(2024, 11, 8)),
            _printing("sv06-3", regulation_mark="H", rarity="Special illustration rare", release_date=date(2024, 5, 24)),
        ]
    )
    await session.commit()


async def _search(client: AsyncClient, **body: object) -> dict:
    response = await client.post("/search", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _printing_ids(body: dict) -> list[str]:
    return [result["printing_id"] for result in body["results"]]


@pytest.mark.parametrize(
    ("panel", "shown"),
    [
        ({"facets": {"rarity": ["Special illustration rare"]}}, "sv08-2"),
        ({"filters": {"set_id": "sv06"}}, "sv06-3"),
        ({"facets": {"regulation_mark": ["H"]}}, "sv08-2"),
        ({"filters": {"set_id": "sv06"}, "facets": {"rarity": ["Special illustration rare"]}}, "sv06-3"),
        # The representative matches too, so it is the best one that does.
        ({"facets": {"rarity": ["Double rare", "Special illustration rare"]}}, "sv10-1"),
    ],
    ids=["rarity", "set", "regulation mark", "set and rarity", "representative matches"],
)
async def test_a_card_is_found_by_any_printing_and_shows_the_best_one_that_matches(
    client: AsyncClient, db_session: AsyncSession, panel: dict, shown: str
) -> None:
    await _seed_fezandipiti(db_session)

    body = await _search(client, **panel)

    assert body["total"] == 1
    [result] = body["results"]
    # "Add to deck" adds this printing, with this art.
    set_id, local_id = shown.split("-")
    assert (result["printing_id"], result["set_id"], result["local_id"]) == (shown, set_id, local_id)
    assert result["image"] == f"{_ART}/{set_id}/{local_id}/low.webp"


async def test_a_matching_printing_without_art_shows_another_printing_s(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all([_printing("sv10-1", regulation_mark="I"), _printing("svp-2", image=None)])
    await db_session.commit()

    [result] = (await _search(client, filters={"set_id": "svp"}))["results"]

    assert (result["printing_id"], result["image"]) == ("svp-2", f"{_ART}/sv10/1/low.webp")


@pytest.mark.parametrize(
    "panel",
    [
        {"filters": {"set_id": "sv10"}, "facets": {"rarity": ["Special illustration rare"]}},
        {"filters": {"set_id": "sv10"}, "facets": {"regulation_mark": ["H"]}},
    ],
    ids=["set and rarity", "set and regulation mark"],
)
async def test_the_filters_have_to_match_on_one_printing(
    client: AsyncClient, db_session: AsyncSession, panel: dict
) -> None:
    await _seed_fezandipiti(db_session)

    body = await _search(client, **panel)

    assert (body["results"], body["total"], body["any_card_fits_filters"]) == ([], 0, False)


async def test_a_printing_that_is_not_standard_legal_only_counts_with_non_standard_cards_included(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _printing("sv10-1", regulation_mark="I", rarity="Rare"),
            _printing("sv01-2", regulation_mark="G", rarity="Hyper rare", is_standard_legal=False),
        ]
    )
    await db_session.commit()
    hyper_rare = {"rarity": ["Hyper rare"]}

    assert _printing_ids(await _search(client, facets=hyper_rare)) == []
    assert _printing_ids(await _search(client, facets=hyper_rare, filters={"format": None})) == ["sv01-2"]


@pytest.mark.parametrize("filters", [{}, {"format": None}], ids=["Standard", "any format"])
async def test_without_a_printing_filter_the_representative_is_shown(
    client: AsyncClient, db_session: AsyncSession, filters: dict
) -> None:
    await _seed_fezandipiti(db_session)

    assert _printing_ids(await _search(client, filters=filters)) == ["sv10-1"]


async def test_filters_on_the_card_s_text_still_read_the_representative(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    # TCGdex gives a few printings of one card a different HP.
    db_session.add_all(
        [_printing("sv10-1", regulation_mark="I", hp=70), _printing("sv08-2", rarity="Hyper rare", hp=60)]
    )
    await db_session.commit()

    async def found(hp: int) -> list[str]:
        body = await _search(client, filters={"hp": {"gte": hp, "lte": hp}}, facets={"rarity": ["Hyper rare"]})
        return _printing_ids(body)

    assert (await found(70), await found(60)) == (["sv08-2"], [])


@pytest.mark.parametrize(
    ("concept", "tags"),
    [("", []), ("", ["draw"]), ("draw a card", []), ("draw a card", ["draw"])],
    ids=["faceted", "tag-match", "semantic", "rrf"],
)
async def test_every_ranking_without_a_judge_matches_the_text_s_set_and_the_panel_s_rarity_on_one_printing(
    db_session: AsyncSession, open_search, concept: str, tags: list[str]  # noqa: F811
) -> None:
    await _seed_fezandipiti(db_session)
    db_session.add_all(
        [
            # Has the set on one printing and the rarity on the other.
            _printing("sv06-8", "split", rarity="Common"),
            _printing("sv08-9", "split", rarity="Special illustration rare"),
            *(make_enrichment(dedupe_key=key, tags=["draw"], vector=[0.0] * 1024) for key in ("fezandipiti", "split")),
        ]
    )
    await db_session.commit()

    parsed = ParseResult(filters={"set_id": "sv06"}, concept=concept, concept_rewritten=concept, tags=tags)
    async with open_search(parsed) as search:
        body = await search(facets={"rarity": ["Special illustration rare"]})

    assert (_printing_ids(body), body["total"]) == (["sv06-3"], 1)
