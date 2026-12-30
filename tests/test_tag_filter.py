"""The functional tags picked in the Filter panel, through `POST /search`: a card has to carry them all."""

import re
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment import status
from app.enrichment.taxonomy import TAG_DEFINITIONS
from tests.factories import make_card, make_enrichment


async def _seed(session: AsyncSession, cards: dict[str, list[str]], **fields: object) -> None:
    """One card per name, carrying these tags."""
    for name, tags in cards.items():
        session.add_all(
            [
                make_card(id=f"sv1-{name}", dedupe_key=name, name=name, **fields),
                make_enrichment(dedupe_key=name, tags=tags),
            ]
        )
    await session.commit()


async def _search(client: AsyncClient, tags: list[str], **body: object) -> dict:
    response = await client.post("/search", json={"facets": {"tags": tags}, **body})
    assert response.status_code == 200, response.text
    return response.json()


def _names(body: dict) -> list[str]:
    return [result["name"] for result in body["results"]]


@pytest.mark.parametrize(
    ("picked", "expected"),
    [
        ([], ["both", "discards", "draws", "plain"]),
        (["draw"], ["both", "draws"]),
        (["draw", "hand-disruption"], ["both"]),
    ],
)
async def test_a_card_has_to_carry_every_picked_tag(
    db_session: AsyncSession, client: AsyncClient, picked: list[str], expected: list[str]
) -> None:
    await _seed(
        db_session,
        {"draws": ["draw"], "discards": ["hand-disruption"], "both": ["hand-disruption", "draw"], "plain": []},
    )

    body = await _search(client, picked)

    assert (_names(body), body["total"]) == (expected, len(expected))


@pytest.mark.parametrize("place", ["search", "recovery"])
@pytest.mark.parametrize("kind", ["pokemon", "energy", "trainer"])
async def test_a_card_that_takes_any_card_counts_for_each_kind_but_not_the_other_way_round(
    db_session: AsyncSession, client: AsyncClient, place: str, kind: str
) -> None:
    other_place = {"search": "recovery", "recovery": "search"}[place]
    other_kind = {"pokemon": "energy", "energy": "trainer", "trainer": "pokemon"}[kind]
    await _seed(
        db_session,
        {
            "any": [f"any-card-{place}"],
            "any, other place": [f"any-card-{other_place}"],
            "kind": [f"{kind}-{place}"],
            "other kind": [f"{other_kind}-{place}"],
        },
    )

    assert _names(await _search(client, [f"{kind}-{place}"])) == ["any", "kind"]
    assert _names(await _search(client, [f"any-card-{place}"])) == ["any"]
    assert _names(await _search(client, [f"{kind}-{place}", f"{other_kind}-{place}"])) == ["any"]


async def test_tags_count_only_once_they_have_been_checked(db_session: AsyncSession, client: AsyncClient) -> None:
    for state in (status.COMPLETED, status.NEEDS_REPAIR, status.PENDING, status.FAILED):
        db_session.add_all(
            [
                make_card(id=f"sv1-{state}", dedupe_key=state, name=state),
                make_enrichment(dedupe_key=state, tags=["draw"], status=state),
            ]
        )
    db_session.add(make_card(id="sv1-new", dedupe_key="new", name="never tagged"))
    await db_session.commit()

    assert _names(await _search(client, ["draw"])) == [status.COMPLETED, status.NEEDS_REPAIR]


async def test_no_results_says_whether_any_card_carries_all_the_picked_tags(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    await _seed(db_session, {"draws": ["draw"], "gusts": ["gust"]})
    await _seed(db_session, {"rotated": ["mill"]}, is_standard_legal=False)

    async def answer(tags: list[str], **body: object) -> tuple[int, bool, bool]:
        found = await _search(client, tags, **body)
        return found["total"], found["any_card_fits_filters"], found["any_card_has_tags"]

    assert await answer(["draw", "gust"]) == (0, False, False)
    # Some card carries them, so another filter is what leaves nothing.
    assert await answer(["draw"], filters={"types": ["Water"]}) == (0, False, True)
    assert await answer(["mill"]) == (0, False, True)
    assert await answer([], filters={"types": ["Water"]}) == (0, False, True)
    assert await answer(["draw"]) == (1, True, True)


def test_the_filter_panel_offers_every_functional_tag_once() -> None:
    source = (Path(__file__).parents[1] / "frontend/src/lib/functionalTags.ts").read_text(encoding="utf-8")

    assert sorted(re.findall(r'\btag: "([^"]+)"', source)) == sorted(TAG_DEFINITIONS)


async def test_an_empty_catalog_is_not_blamed_on_tags_nobody_picked(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    body = await _search(client, [])

    assert (body["any_card_fits_filters"], body["any_card_has_tags"]) == (False, True)
