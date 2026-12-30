from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.factories import make_card as _card


async def test_lists_each_rarity_as_stored_most_printings_first(client: AsyncClient, db_session: AsyncSession) -> None:
    db_session.add_all(
        [
            _card(id="a-1", dedupe_key="a", rarity="Special illustration rare"),
            _card(id="a-2", dedupe_key="a", rarity="Promo"),
            _card(id="b-1", dedupe_key="b", rarity="Common", is_standard_legal=False),
            _card(id="c-1", dedupe_key="c", rarity="Common"),
            _card(id="d-1", dedupe_key="d", rarity=None),
        ]
    )
    await db_session.commit()

    response = await client.get("/rarities")

    assert response.status_code == 200
    assert response.json() == ["Common", "Promo", "Special illustration rare"]


async def test_leaves_out_a_rarity_no_search_could_find(client: AsyncClient, db_session: AsyncSession) -> None:
    # Basic Energy and textless printings are stored, but never returned by search.
    db_session.add_all(
        [
            _card(id="a-1", dedupe_key="a", rarity="Common"),
            _card(id="b-1", dedupe_key="b", rarity="Textless rare", is_textless=True),
            _card(id="c-1", dedupe_key="c", rarity="Energy rare", category="Energy", energy_type="Basic"),
        ]
    )
    await db_session.commit()

    assert (await client.get("/rarities")).json() == ["Common"]
