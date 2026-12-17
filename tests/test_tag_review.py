import json
import re
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment.taxonomy import PROMPT_VERSION, TAG_DEFINITIONS, TAXONOMY_VERSION
from app.clients.embedding_client import EMBEDDING_DIM
from scripts.tag_review import NO_TAGS, collect_review, render_page, review_id
from tests.factories import make_card, make_enrichment


async def test_one_entry_per_card_entity_with_its_printings_tags_and_enrichment(db_session: AsyncSession) -> None:
    db_session.add_all(
        [
            make_card(
                id="sv03-125",
                set_id="sv03",
                set_name="Obsidian Flames",
                dedupe_key="charizard ex",
                name="Charizard ex",
                stage="Stage 2",
                regulation_mark="G",
                canonical_card_text="Charizard ex\nAbility: Infernal Reign - attach Energy",
                image="https://assets.tcgdex.net/en/sv/sv03/125",
            ),
            make_card(
                id="sv04.5-054",
                set_id="sv04.5",
                set_name="Paldean Fates",
                dedupe_key="charizard ex",
                name="Charizard ex",
                stage="Stage 2",
                regulation_mark="H",
                canonical_card_text="Charizard ex\nAbility: Infernal Reign - attach Energy",
                image="https://assets.tcgdex.net/en/sv/sv04.5/54",
            ),
        ]
    )
    db_session.add(
        make_enrichment(
            dedupe_key="charizard ex",
            tags=["acceleration", "energy-search"],
            rationale="Infernal Reign attaches Energy from the deck.",
            suggested_new_tag="hp-boost",
            status="completed",
        )
    )
    await db_session.commit()

    review = await collect_review(db_session)

    assert len(review.entries) == 1
    entry = review.entries[0]
    assert entry.dedupe_key == "charizard ex"
    assert entry.name == "Charizard ex"
    assert entry.category == "Pokémon"
    assert entry.subcategory == "Stage 2"
    # The representative printing is the newest regulation mark's (CONTEXT.md: Representative printing).
    assert entry.printing_id == "sv04.5-054"
    assert entry.printing_ids == ["sv04.5-054", "sv03-125"]
    assert entry.sets == ["Paldean Fates (sv04.5)", "Obsidian Flames (sv03)"]
    assert entry.regulation_mark == "H"
    assert entry.image_url == "https://assets.tcgdex.net/en/sv/sv04.5/54/low.webp"
    assert entry.card_text == "Charizard ex\nAbility: Infernal Reign - attach Energy"
    assert entry.tags == ["acceleration", "energy-search"]
    assert entry.rationale == "Infernal Reign attaches Energy from the deck."
    assert entry.suggested_new_tag == "hp-boost"
    assert entry.status == "completed"
    assert entry.stamp == (TAXONOMY_VERSION, PROMPT_VERSION)


async def test_covers_every_card_entity_including_untagged_ones_but_not_basic_energy_or_textless(
    db_session: AsyncSession,
) -> None:
    db_session.add_all(
        [
            make_card(id="sv01-1", dedupe_key="no row", name="No Row", stage="Basic"),
            make_card(id="sv01-2", dedupe_key="no tags", name="No Tags", stage="Basic"),
            _trainer("sv01-3", "ultra ball", "Ultra Ball", "Item"),
            _trainer("sv01-4", "iono", "Iono", "Supporter"),
            _trainer("sv01-5", "bravery charm", "Bravery Charm", "Tool"),
            _trainer("sv01-6", "artazon", "Artazon", "Stadium"),
            make_card(
                id="sv01-7", dedupe_key="jet energy", name="Jet Energy", category="Energy", energy_type="Special"
            ),
            make_card(
                id="sve-1", dedupe_key="grass energy", name="Grass Energy", category="Energy", energy_type="Basic"
            ),
            make_card(id="me06-1", dedupe_key="aarune", name="Aarune", category="Trainer", is_textless=True),
        ]
    )
    db_session.add(make_enrichment(dedupe_key="no tags", tags=[], status="completed"))
    await db_session.commit()

    review = await collect_review(db_session)

    by_name = {entry.name: entry for entry in review.entries}
    assert set(by_name) == {"No Row", "No Tags", "Ultra Ball", "Iono", "Bravery Charm", "Artazon", "Jet Energy"}
    assert (by_name["No Row"].tags, by_name["No Row"].status, by_name["No Row"].stamp) == ([], None, None)
    assert (by_name["No Tags"].tags, by_name["No Tags"].status) == ([], "completed")
    assert {name: (entry.category, entry.subcategory) for name, entry in by_name.items()} == {
        "No Row": ("Pokémon", "Basic"),
        "No Tags": ("Pokémon", "Basic"),
        "Ultra Ball": ("Item", None),
        "Iono": ("Supporter", None),
        "Bravery Charm": ("Tool", None),
        "Artazon": ("Stadium", None),
        "Jet Energy": ("Special Energy", None),
    }


def _trainer(printing_id: str, dedupe_key: str, name: str, trainer_type: str):
    return make_card(
        id=printing_id,
        dedupe_key=dedupe_key,
        name=name,
        category="Trainer",
        trainer_type=trainer_type,
        stage=None,
        hp=None,
        types=[],
    )


async def test_likely_problems_come_first(db_session: AsyncSession) -> None:
    vanilla = [{"name": "Tackle", "cost": ["Colorless"], "damage": 10}]
    with_effect = [{"name": "Gust", "cost": ["Colorless"], "effect": "Switch in 1 of your opponent's Benched Pokémon."}]
    cards = {
        "a tagged": dict(attacks=with_effect),
        "b vanilla no tags": dict(attacks=vanilla),
        "c suggestion": dict(attacks=with_effect),
        "d effect no tags": dict(attacks=with_effect),
        "e failed": dict(attacks=with_effect),
        "f needs repair": dict(attacks=with_effect),
        "g untagged": dict(attacks=with_effect),
        "h ability no tags": dict(attacks=vanilla, abilities=[{"name": "Lucky", "effect": "Draw a card."}]),
        "0 old stamp": dict(attacks=with_effect),
    }
    for number, (key, fields) in enumerate(cards.items()):
        db_session.add(make_card(id=f"sv01-{number}", dedupe_key=key, name=key, **fields))
    db_session.add_all(
        [
            make_enrichment(dedupe_key="a tagged", tags=["gust"]),
            make_enrichment(dedupe_key="b vanilla no tags", tags=[]),
            make_enrichment(dedupe_key="c suggestion", tags=["gust"], suggested_new_tag="hp-boost"),
            make_enrichment(dedupe_key="d effect no tags", tags=[]),
            make_enrichment(dedupe_key="e failed", tags=[], status="failed"),
            make_enrichment(dedupe_key="f needs repair", tags=["gust"], status="needs_repair"),
            make_enrichment(dedupe_key="h ability no tags", tags=[]),
            make_enrichment(dedupe_key="0 old stamp", tags=["gust"], prompt_version="v13"),
        ]
    )
    await db_session.commit()

    review = await collect_review(db_session)

    # Names sort within a priority, except that needs_repair and failed lead "not done".
    assert [(entry.name, entry.priority) for entry in review.entries] == [
        ("e failed", "not done"),
        ("f needs repair", "not done"),
        ("0 old stamp", "not done"),
        ("g untagged", "not done"),
        ("d effect no tags", "no tags, has effect text"),
        ("h ability no tags", "no tags, has effect text"),
        ("c suggestion", "suggested new tag"),
        ("a tagged", None),
        ("b vanilla no tags", None),
    ]


async def test_summary_counts_statuses_tags_no_tags_suggestions_and_vectors(db_session: AsyncSession) -> None:
    for number, key in enumerate(["draw gust", "draw", "none", "repair", "untagged", "suggest 1", "suggest 2"]):
        db_session.add(_trainer(f"sv01-{number}", key, key, "Item"))
    db_session.add_all(
        [
            make_enrichment(dedupe_key="draw gust", tags=["draw", "gust"], vector=[0.1] * EMBEDDING_DIM),
            make_enrichment(dedupe_key="draw", tags=["draw"], vector=[0.1] * EMBEDDING_DIM),
            make_enrichment(dedupe_key="none", tags=[], vector=[0.1] * EMBEDDING_DIM),
            make_enrichment(dedupe_key="repair", tags=["gust"], status="needs_repair"),
            make_enrichment(dedupe_key="suggest 1", tags=["draw"], suggested_new_tag="hp-boost"),
            make_enrichment(dedupe_key="suggest 2", tags=[], suggested_new_tag="hp-boost"),
        ]
    )
    await db_session.commit()

    summary = (await collect_review(db_session)).summary()

    assert summary.card_entities == 7
    assert summary.embedded == 3
    assert summary.on_current_stamp == 6
    assert summary.per_status == {"completed": 5, "needs_repair": 1, "not tagged": 1}
    assert summary.per_tag == {"draw": 3, "gust": 2, NO_TAGS: 3}
    assert summary.suggested_new_tags == {"hp-boost": 2}
    assert summary.per_priority == {"not done": 2, "no tags, has effect text": 2, "suggested new tag": 1}


async def test_page_embeds_every_entry_and_every_tag_definition_safely(db_session: AsyncSession) -> None:
    db_session.add_all(
        [
            _trainer("sv01-1", "sneaky", "Sneaky </script><b>", "Item"),
            make_card(id="sv01-2", dedupe_key="plain", name="Plain"),
        ]
    )
    db_session.add(make_enrichment(dedupe_key="sneaky", tags=["draw"], rationale="Draws <2> cards & more."))
    await db_session.commit()
    review = await collect_review(db_session)

    page = render_page(review, generated_at=datetime(2026, 12, 10, 9, 30, tzinfo=UTC))

    assert page.startswith("<!DOCTYPE html>")
    assert "</script><b>" not in page
    data = _embedded_data(page)
    assert data["generated_at"] == "2026-12-10 09:30 UTC"
    assert data["stamp"] == {"taxonomy_version": TAXONOMY_VERSION, "prompt_version": PROMPT_VERSION}
    assert data["definitions"] == TAG_DEFINITIONS
    assert data["summary"]["per_tag"] == {"draw": 1, NO_TAGS: 1}
    by_name = {entry["name"]: entry for entry in data["entries"]}
    assert by_name["Sneaky </script><b>"]["tags"] == ["draw"]
    assert by_name["Sneaky </script><b>"]["rationale"] == "Draws <2> cards & more."
    assert by_name["Plain"]["tags"] == []
    assert by_name["Plain"]["status"] is None
    # A stable id per card entity, for the review marks: the same on every regeneration.
    assert by_name["Plain"]["id"] == review_id("plain")
    assert len({entry["id"] for entry in data["entries"]}) == 2


def test_review_id_is_short_stable_and_distinct():
    assert review_id("iono") == review_id("iono")
    assert review_id("iono") != review_id("ultra ball")
    assert re.fullmatch(r"[0-9a-f]{16}", review_id("iono"))


def _embedded_data(page: str) -> dict:
    match = re.search(r'<script type="application/json" id="review-data">(.*?)</script>', page, re.DOTALL)
    assert match, "no embedded review data"
    return json.loads(match.group(1))
