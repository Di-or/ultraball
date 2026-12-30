from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.ingest import run_ingest
from app.clients.catalog_client import SetSnapshot
from tests.factories import make_card as _card
from tests.factories import make_enrichment as _enrichment
from tests.factories import (
    make_tcgdex_basic_energy,
    make_tcgdex_pokemon,
    make_tcgdex_special_energy,
    make_tcgdex_trainer,
)
from tests.stubs import StubCatalogClient


async def test_card_detail_returns_the_full_printed_record(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="swsh1-1", dedupe_key="charizard", name="Charizard", hp=170, types=["Fire"]),
            _enrichment(dedupe_key="charizard", tags=["acceleration"]),
        ]
    )
    await db_session.commit()

    response = await client.get("/cards/swsh1-1")

    assert response.status_code == 200
    body = response.json()
    assert body["dedupe_key"] == "charizard"
    assert body["printing_id"] == "swsh1-1"
    assert body["name"] == "Charizard"
    assert body["hp"] == 170
    assert body["types"] == ["Fire"]
    assert body["attacks"] == []
    assert body["abilities"] == []
    assert body["attack_costs"] == [4]
    assert body["image"] == "https://assets.tcgdex.net/en/swsh/swsh1/1/high.webp"
    assert body["tags"] == ["acceleration"]


async def test_card_detail_never_exposes_normalized_description(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="swsh1-1", dedupe_key="charizard"),
            _enrichment(dedupe_key="charizard", normalized_description="attach extra energy and burn"),
        ]
    )
    await db_session.commit()

    response = await client.get("/cards/swsh1-1")

    assert "normalized_description" not in response.json()


async def test_card_detail_lists_all_printings_of_the_entity(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="swsh1-1", dedupe_key="charizard", set_id="swsh1", release_date=date(2020, 1, 1)),
            _card(id="swsh4-1", dedupe_key="charizard", set_id="swsh4", release_date=date(2021, 1, 1)),
        ]
    )
    await db_session.commit()

    response = await client.get("/cards/swsh1-1")

    body = response.json()
    assert body["printing_id"] == "swsh4-1"  # representative = most recent, whichever printing was asked for
    assert [p["printing_id"] for p in body["printings"]] == ["swsh4-1", "swsh1-1"]


async def test_card_detail_printings_carry_the_set_code_and_number_a_deck_line_needs(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="sv04-266", dedupe_key="charizard", set_code="PAR", local_id="266", release_date=date(2023, 11, 3)),
            _card(id="sv03-125", dedupe_key="charizard", set_code="OBF", local_id="125", release_date=date(2023, 8, 11)),
        ]
    )
    await db_session.commit()

    response = await client.get("/cards/sv03-125")

    printings = {p["printing_id"]: p for p in response.json()["printings"]}
    assert (printings["sv04-266"]["set_code"], printings["sv04-266"]["local_id"]) == ("PAR", "266")
    assert (printings["sv03-125"]["set_code"], printings["sv03-125"]["local_id"]) == ("OBF", "125")


async def test_card_detail_is_the_same_for_any_printing_of_the_entity(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all(
        [
            _card(id="swsh1-1", dedupe_key="charizard", set_id="swsh1", release_date=date(2020, 1, 1)),
            _card(id="swsh4-1", dedupe_key="charizard", set_id="swsh4", release_date=date(2021, 1, 1)),
            _enrichment(dedupe_key="charizard", tags=["acceleration"]),
        ]
    )
    await db_session.commit()

    older = await client.get("/cards/swsh1-1")
    newer = await client.get("/cards/swsh4-1")

    assert older.status_code == newer.status_code == 200
    assert older.json() == newer.json()


async def test_card_detail_opens_a_card_whose_dedupe_key_contains_a_slash(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    dedupe_key = "charizard fire spin [fire/fire/colorless] discard 2 energy"
    db_session.add_all(
        [
            _card(id="sv04-266", dedupe_key=dedupe_key),
            _enrichment(dedupe_key=dedupe_key, tags=["acceleration"]),
        ]
    )
    await db_session.commit()

    response = await client.get("/cards/sv04-266")

    assert response.status_code == 200
    assert response.json()["dedupe_key"] == dedupe_key
    assert response.json()["tags"] == ["acceleration"]


async def test_card_detail_tags_are_empty_when_enrichment_is_not_completed(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    from app.enrichment import status

    db_session.add_all(
        [
            _card(id="swsh1-1", dedupe_key="charizard"),
            _enrichment(dedupe_key="charizard", tags=["acceleration"], status=status.PENDING),
        ]
    )
    await db_session.commit()

    response = await client.get("/cards/swsh1-1")

    assert response.json()["tags"] == []


async def test_card_detail_tags_are_empty_without_an_enrichment_row(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all([_card(id="swsh1-1", dedupe_key="charizard")])
    await db_session.commit()

    response = await client.get("/cards/swsh1-1")

    assert response.status_code == 200
    assert response.json()["tags"] == []


async def test_card_detail_passes_through_the_matched_chip_from_search(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all([_card(id="swsh1-1", dedupe_key="charizard")])
    await db_session.commit()

    response = await client.get(
        "/cards/swsh1-1", params={"matched_tags": ["acceleration"], "matched_semantic": "true"}
    )

    assert response.json()["matched"] == {"tags": ["acceleration"], "semantic": True}


async def test_card_detail_matched_is_null_when_not_reached_via_search(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all([_card(id="swsh1-1", dedupe_key="charizard")])
    await db_session.commit()

    response = await client.get("/cards/swsh1-1")

    assert response.json()["matched"] is None


async def test_card_detail_404s_for_an_unknown_printing(client: AsyncClient) -> None:
    response = await client.get("/cards/does-not-exist")

    assert response.status_code == 404


async def test_card_detail_404s_when_addressed_by_dedupe_key(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    db_session.add_all([_card(id="swsh1-1", dedupe_key="charizard")])
    await db_session.commit()

    response = await client.get("/cards/charizard")

    assert response.status_code == 404


async def _detail_of_ingested(client: AsyncClient, session: AsyncSession, raw: dict[str, object]) -> dict:
    """The card detail of a printing that went through the real ingest, which writes the stored text."""
    await run_ingest(session, StubCatalogClient({"me01": SetSnapshot("me01", date(2025, 9, 26), [raw])}), "me01")
    response = await client.get(f"/cards/{raw['id']}")
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize("trainer_type", ["Supporter", "Item", "Stadium", "Tool"])
async def test_card_detail_returns_a_trainers_effect(
    client: AsyncClient, db_session: AsyncSession, trainer_type: str
) -> None:
    raw = make_tcgdex_trainer(trainerType=trainer_type, effect="Draw 3 cards.")

    assert (await _detail_of_ingested(client, db_session, raw))["effect"] == "Draw 3 cards."


async def test_card_detail_returns_every_paragraph_of_a_special_energys_effect(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    raw = make_tcgdex_special_energy(
        effect="Discard it at the end of your turn.\n\nIt provides {C} Energy.\n\nIt provides {C}{C} Energy instead."
    )

    assert (await _detail_of_ingested(client, db_session, raw))["effect"] == (
        "Discard it at the end of your turn.\n\n"
        "It provides Colorless Energy.\n\n"
        "It provides Colorless Colorless Energy instead."
    )


async def test_card_detail_effect_leaves_out_the_trainers_ability(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    effect = (
        "Play this card as if it were a 60-HP Basic Colorless Pokémon.\n\n"
        "At any time during your turn, you may discard this card from play."
    )
    ability = {"type": "Ability", "name": "Domed Armor", "effect": "This Pokémon takes 30 less damage from attacks."}
    raw = make_tcgdex_trainer(name="Antique Dome Fossil", abilities=[ability], effect=effect)

    detail = await _detail_of_ingested(client, db_session, raw)

    assert detail["abilities"] == [ability]
    assert detail["effect"] == effect


async def test_card_detail_effect_leaves_out_the_tools_attack(client: AsyncClient, db_session: AsyncSession) -> None:
    effect = "The Pokémon this card is attached to can use the attack on this card."
    attack = {
        "cost": ["Colorless", "Colorless", "Colorless"],
        "name": "Blindside",
        "effect": "This attack does 100 damage to 1 of your opponent's Pokémon that has any damage counters on it.",
    }
    raw = make_tcgdex_trainer(
        name="Technical Machine: Blindside", trainerType="Tool", attacks=[attack], effect=effect
    )

    detail = await _detail_of_ingested(client, db_session, raw)

    assert detail["attacks"] == [attack]
    assert detail["effect"] == effect


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(
            make_tcgdex_pokemon(
                abilities=[{"type": "Ability", "name": "Overgrow", "effect": "Attach a {G} Energy."}],
                attacks=[
                    {"cost": ["Grass"], "name": "Leech Seed", "damage": 20, "effect": "Heal 20 damage."},
                    {"cost": ["Grass", "Colorless"], "name": "Vine Whip", "damage": "40+"},
                ],
            ),
            id="Pokemon",
        ),
        pytest.param(make_tcgdex_basic_energy(id="me01-900"), id="Basic Energy"),
    ],
)
async def test_card_detail_effect_is_null_for_a_card_without_one(
    client: AsyncClient, db_session: AsyncSession, raw: dict[str, object]
) -> None:
    assert (await _detail_of_ingested(client, db_session, raw))["effect"] is None
