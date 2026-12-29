from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.ingest import run_ingest
from app.catalog.models import Card
from app.clients.catalog_client import SetSnapshot
from app.clients.embedding_client import EMBEDDING_DIM
from app.enrichment import status
from app.enrichment.models import CardEnrichment
from app.search.models import AttackFilter, Facets, Filters, IntRange
from app.search.queries import (
    get_matched_attacks,
    run_rrf_search,
    run_search,
    run_semantic_search,
    run_tag_match_search,
)
from tests.factories import make_card as _card
from tests.factories import make_enrichment as _enrichment
from tests.factories import make_raw_pokemon
from tests.stubs import StubCatalogClient
from tests.tcgdex_fixtures import fixture_snapshot


async def _seed(session: AsyncSession, *rows: Card | CardEnrichment) -> None:
    session.add_all(rows)
    await session.commit()


def _vector(*leading: float) -> list[float]:
    """A unit-ish 1024-dim vector with `leading` in its first components, zero elsewhere."""
    return [*leading, *([0.0] * (EMBEDDING_DIM - len(leading)))]


async def test_empty_filters_return_the_full_standard_legal_gate(db_session: AsyncSession) -> None:
    await _seed(db_session, _card(id="a", dedupe_key="a"), _card(id="b", dedupe_key="b", name="Blastoise"))

    results, total = await run_search(db_session, [Filters()], Facets(), limit=30, offset=0)

    assert total == 2
    assert {r.name for r in results} == {"Charizard", "Blastoise"}


async def test_is_standard_legal_defaults_on(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="legal", dedupe_key="legal", is_standard_legal=True),
        _card(id="rotated", dedupe_key="rotated", name="Rotated Mon", is_standard_legal=False),
    )

    results, total = await run_search(db_session, [Filters()], Facets(), limit=30, offset=0)

    assert total == 1
    assert results[0].name == "Charizard"


async def test_format_none_opts_out_of_the_standard_gate(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="legal", dedupe_key="legal", is_standard_legal=True),
        _card(id="rotated", dedupe_key="rotated", name="Rotated Mon", is_standard_legal=False),
    )

    _, total = await run_search(db_session, [Filters(format=None)], Facets(), limit=30, offset=0)

    assert total == 2


async def test_fields_conjoin_with_and(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", category="Pokemon", stage="Stage 2"),
        _card(id="b", dedupe_key="b", name="Bulbasaur", category="Pokemon", stage="Basic"),
    )

    _, total = await run_search(
        db_session, [Filters(category="Pokemon", stage="Stage 2")], Facets(), limit=30, offset=0
    )

    assert total == 1


async def test_types_disjoin_within_the_field_via_overlap(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", types=["Fire"]),
        _card(id="b", dedupe_key="b", name="Blastoise", types=["Water"]),
        _card(id="c", dedupe_key="c", name="Pikachu", types=["Lightning"]),
    )

    results, total = await run_search(db_session, [Filters(types=["Fire", "Water"])], Facets(), limit=30, offset=0)

    assert total == 2
    assert {r.name for r in results} == {"Charizard", "Blastoise"}


async def test_sub_category_overlap_encodes_mega_subset_of_ex(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Charizard ex", sub_category=["ex"]),
        _card(id="b", dedupe_key="b", name="Mega Charizard ex", sub_category=["ex", "mega"]),
        _card(id="c", dedupe_key="c", name="Pikachu", sub_category=[]),
    )

    results, _total = await run_search(db_session, [Filters(sub_category=["ex"])], Facets(), limit=30, offset=0)

    assert {r.name for r in results} == {"Charizard ex", "Mega Charizard ex"}


def _attack(name: str, energy: int | None, damage: int | str | None = None) -> dict:
    """An attack as TCGdex stores it: a missing cost or damage is a missing key."""
    attack: dict = {"name": name}
    if energy is not None:
        attack["cost"] = ["Colorless"] * energy
    if damage is not None:
        attack["damage"] = damage
    return attack


async def _attack_search(session: AsyncSession, attack: AttackFilter) -> dict[str, list[str]]:
    """The cards a search with this Attack box returns, each with its matched attacks' names."""
    results, total = await run_search(session, [Filters(attack=attack)], Facets(), limit=30, offset=0)
    matched = await get_matched_attacks(session, [card.id for card in results], [Filters(attack=attack)])
    assert total == len(results)
    return {card.name: [a.name for a in matched.get(card.id, [])] for card in results}


async def test_attack_cost_and_damage_have_to_match_on_the_same_attack(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(
            id="a",
            dedupe_key="a",
            name="Darmanitan",
            attacks=[_attack("Rolling Tackle", 2, 60), _attack("Inferno Onrush", 3, 210)],
        ),
        _card(
            id="b", dedupe_key="b", name="Cheap Hitter", attacks=[_attack("Jab", 1, 20), _attack("Big Swing", 2, 200)]
        ),
    )

    found = await _attack_search(db_session, AttackFilter(cost=IntRange(lte=2), damage=IntRange(gte=200)))

    assert found == {"Cheap Hitter": ["Big Swing"]}


async def test_attack_damage_is_the_printed_number(db_session: AsyncSession) -> None:
    printed = {"Number": 120, "Plus": "120+", "Times": "120×", "Minus": "120-", "Lower": "90+", "Missing": None}
    await _seed(
        db_session,
        *(
            _card(id=name, dedupe_key=name, name=name, attacks=[_attack("Hit", 1, damage)])
            for name, damage in printed.items()
        ),
    )

    exactly_120 = await _attack_search(db_session, AttackFilter(damage=IntRange(gte=120, lte=120)))
    any_damage = await _attack_search(db_session, AttackFilter(damage=IntRange(gte=0)))
    at_most_100 = await _attack_search(db_session, AttackFilter(damage=IntRange(lte=100)))

    assert set(exactly_120) == {"Number", "Plus", "Times", "Minus"}
    assert set(any_damage) == {"Number", "Plus", "Times", "Minus", "Lower"}
    assert set(at_most_100) == {"Lower"}


async def test_attack_cost_alone_matches_any_attack_in_range_even_without_damage(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Two Match", attacks=[_attack("Call", 1), _attack("Hit", 2, 30), _attack("Slam", 3, 90)]),
        _card(id="b", dedupe_key="b", name="Expensive", attacks=[_attack("Blast", 5, 200)]),
    )

    found = await _attack_search(db_session, AttackFilter(cost=IntRange(gte=1, lte=2)))

    assert found == {"Two Match": ["Call", "Hit"]}


async def test_an_attack_with_no_cost_is_free(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Empty Cost", attacks=[_attack("Free", 0, 10)]),
        _card(id="b", dedupe_key="b", name="Missing Cost", attacks=[_attack("Free", None, 10)]),
        _card(id="c", dedupe_key="c", name="Null Cost", attacks=[{"name": "Free", "cost": None, "damage": 10}]),
        _card(id="d", dedupe_key="d", name="Paid", attacks=[_attack("Hit", 1, 10)]),
    )

    found = await _attack_search(db_session, AttackFilter(cost=IntRange(lte=0)))

    assert set(found) == {"Empty Cost", "Missing Cost", "Null Cost"}


async def test_an_attack_box_with_no_bounds_filters_nothing_and_matches_no_attack(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Attacker", attacks=[_attack("Hit", 1, 10)]),
        _card(id="b", dedupe_key="b", name="Professor", category="Trainer", attacks=[]),
        _card(id="c", dedupe_key="c", name="Jet Energy", category="Energy", energy_type="Special", attacks=[]),
    )

    # The second is what the parse sends when a search says nothing about attacks.
    for unbounded in (AttackFilter(), AttackFilter(cost=IntRange(), damage=IntRange())):
        assert await _attack_search(db_session, unbounded) == {"Attacker": [], "Professor": [], "Jet Energy": []}


async def test_retreat_range_starting_at_zero_includes_a_free_retreat_pokemon(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Free Retreater", retreat=0),
        _card(id="b", dedupe_key="b", name="Blastoise", retreat=3),
    )

    results, _total = await run_search(
        db_session, [Filters(retreat=IntRange(gte=0, lte=1))], Facets(), limit=30, offset=0
    )

    assert {r.name for r in results} == {"Free Retreater"}


async def test_facets_filter_by_regulation_mark_and_rarity(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", regulation_mark="H", rarity="Rare Holo"),
        _card(id="b", dedupe_key="b", name="Blastoise", regulation_mark="G", rarity="Common"),
    )

    results, _total = await run_search(
        db_session, [Filters()], Facets(regulation_mark=["H"]), limit=30, offset=0
    )

    assert {r.name for r in results} == {"Charizard"}


async def test_the_j_facet_under_the_default_standard_gate_returns_j_cards_after_ingest(
    db_session: AsyncSession,
) -> None:
    catalog_client = StubCatalogClient(
        {
            "me2": SetSnapshot(
                "me2", date(2025, 11, 14), [make_raw_pokemon(id="me2-1", name="Bulbasaur", regulationMark="J")]
            ),
            "sv1": SetSnapshot(
                "sv1", date(2023, 3, 31), [make_raw_pokemon(id="sv1-1", name="Sprigatito", regulationMark="G")]
            ),
        }
    )
    await run_ingest(db_session, catalog_client, "me2")
    await run_ingest(db_session, catalog_client, "sv1")

    j_results, _ = await run_search(db_session, [Filters()], Facets(regulation_mark=["J"]), limit=30, offset=0)
    g_results, _ = await run_search(db_session, [Filters()], Facets(regulation_mark=["G"]), limit=30, offset=0)

    assert [r.name for r in j_results] == ["Bulbasaur"]
    assert g_results == []


async def test_empty_gate_returns_empty_result_not_an_error(db_session: AsyncSession) -> None:
    await _seed(db_session, _card(id="a", dedupe_key="a"))

    results, total = await run_search(db_session, [Filters(category="Energy")], Facets(), limit=30, offset=0)

    assert results == []
    assert total == 0


async def test_only_the_representative_printing_is_returned_per_dedupe_key(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="old", dedupe_key="shared", release_date=date(1999, 1, 1), regulation_mark="D"),
        _card(id="new", dedupe_key="shared", release_date=date(2023, 1, 1), regulation_mark="H"),
    )

    results, total = await run_search(db_session, [Filters()], Facets(), limit=30, offset=0)

    assert total == 1
    assert results[0].id == "new"


async def test_symbol_drift_reprints_appear_once_after_ingest(db_session: AsyncSession) -> None:
    """Mega Charizard X ex: `mep-023` writes `[R]`, `me02-013` writes `{R}` (issue #111)."""
    catalog_client = StubCatalogClient(
        {
            "mep": fixture_snapshot("mep", ["mep-023"]),
            "me02": fixture_snapshot("me02", ["me02-013"]),
        }
    )
    await run_ingest(db_session, catalog_client, "mep")
    await run_ingest(db_session, catalog_client, "me02")

    results, total = await run_search(db_session, [Filters()], Facets(), limit=30, offset=0)

    assert total == 1
    assert [r.name for r in results] == ["Mega Charizard X ex"]


async def test_faceted_mode_sorts_name_a_to_z_then_dedupe_key(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="z-key", name="Zubat"),
        _card(id="b", dedupe_key="a-key", name="Abra"),
        _card(id="c", dedupe_key="m-key", name="Machop"),
    )

    results, _total = await run_search(db_session, [Filters()], Facets(), limit=30, offset=0)

    assert [r.name for r in results] == ["Abra", "Machop", "Zubat"]


async def test_pagination_limits_page_but_total_reflects_full_gate(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Abra"),
        _card(id="b", dedupe_key="b", name="Bulbasaur"),
        _card(id="c", dedupe_key="c", name="Charizard2"),
    )

    results, total = await run_search(db_session, [Filters()], Facets(), limit=2, offset=1)

    assert total == 3
    assert [r.name for r in results] == ["Bulbasaur", "Charizard2"]


async def test_tag_match_ranks_by_overlap_count_desc(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Charizard"),
        _enrichment(dedupe_key="a", tags=["draw", "pokemon-search", "energy-recovery"]),
        _card(id="b", dedupe_key="b", name="Blastoise"),
        _enrichment(dedupe_key="b", tags=["draw"]),
        _card(id="c", dedupe_key="c", name="Pikachu"),
        _enrichment(dedupe_key="c", tags=["gust"]),
    )

    results, total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw", "pokemon-search"], limit=30, offset=0
    )

    assert total == 2
    assert [card.name for card, _matched in results] == ["Charizard", "Blastoise"]


async def test_tag_match_is_any_of_not_jaccard(db_session: AsyncSession) -> None:
    """A richly-tagged staple that overlaps on one tag still outranks a card with fewer tags."""
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Staple", release_date=date(2020, 1, 1)),
        _enrichment(dedupe_key="a", tags=["draw", "pokemon-search", "energy-recovery", "healing", "gust"]),
        _card(id="b", dedupe_key="b", name="OneTrick", release_date=date(2020, 1, 1)),
        _enrichment(dedupe_key="b", tags=["draw"]),
    )

    results, _total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=30, offset=0
    )

    assert {card.name for card, _matched in results} == {"Staple", "OneTrick"}


async def test_tag_match_excludes_cards_with_no_overlap(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Charizard"),
        _enrichment(dedupe_key="a", tags=["gust"]),
    )

    results, total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=30, offset=0
    )

    assert total == 0
    assert results == []


async def test_tag_match_equal_overlap_ties_broken_by_release_date_desc(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="old", dedupe_key="old", name="Older", release_date=date(2018, 1, 1)),
        _enrichment(dedupe_key="old", tags=["draw"]),
        _card(id="new", dedupe_key="new", name="Newer", release_date=date(2023, 1, 1)),
        _enrichment(dedupe_key="new", tags=["draw"]),
    )

    results, _total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=30, offset=0
    )

    assert [card.name for card, _matched in results] == ["Newer", "Older"]


async def test_tag_match_reports_which_query_tags_each_card_carries(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Charizard"),
        _enrichment(dedupe_key="a", tags=["draw", "gust"]),
    )

    results, _total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw", "pokemon-search"], limit=30, offset=0
    )

    assert results[0][1] == ["draw"]


async def test_tag_match_respects_the_gate_filters(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Charizard", is_standard_legal=True),
        _enrichment(dedupe_key="a", tags=["draw"]),
        _card(id="b", dedupe_key="b", name="Rotated", is_standard_legal=False),
        _enrichment(dedupe_key="b", tags=["draw"]),
    )

    results, total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=30, offset=0
    )

    assert total == 1
    assert results[0][0].name == "Charizard"


async def test_tag_match_only_the_representative_printing_is_ranked(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="old", dedupe_key="shared", release_date=date(1999, 1, 1), regulation_mark="D"),
        _card(id="new", dedupe_key="shared", release_date=date(2023, 1, 1), regulation_mark="H"),
        _enrichment(dedupe_key="shared", tags=["draw"]),
    )

    results, total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=30, offset=0
    )

    assert total == 1
    assert results[0][0].id == "new"


async def test_tag_match_pagination_limits_page_but_total_reflects_full_pool(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Abra", release_date=date(2023, 1, 3)),
        _enrichment(dedupe_key="a", tags=["draw"]),
        _card(id="b", dedupe_key="b", name="Bulbasaur", release_date=date(2023, 1, 2)),
        _enrichment(dedupe_key="b", tags=["draw"]),
        _card(id="c", dedupe_key="c", name="Charizard2", release_date=date(2023, 1, 1)),
        _enrichment(dedupe_key="c", tags=["draw"]),
    )

    results, total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=2, offset=1
    )

    assert total == 3
    assert [card.name for card, _matched in results] == ["Bulbasaur", "Charizard2"]


async def test_tag_match_excludes_enrichment_rows_not_yet_completed(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Completed"),
        _enrichment(dedupe_key="a", tags=["draw"], status=status.COMPLETED),
        _card(id="b", dedupe_key="b", name="Pending"),
        _enrichment(dedupe_key="b", tags=["draw"], status=status.PENDING),
        _card(id="c", dedupe_key="c", name="Failed"),
        _enrichment(dedupe_key="c", tags=["draw"], status=status.FAILED),
    )

    results, total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=30, offset=0
    )

    assert total == 1
    assert [card.name for card, _matched in results] == ["Completed"]


async def test_a_needs_repair_card_with_tags_is_reachable_through_tag_match_and_browse(
    db_session: AsyncSession,
) -> None:
    # A failed answer keeps its valid tags but has no description or vector.
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Awaiting Repair"),
        _enrichment(dedupe_key="a", tags=["draw"], normalized_description=None, status=status.NEEDS_REPAIR),
    )

    tag_results, tag_total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=30, offset=0
    )
    browse_results, browse_total = await run_search(db_session, [Filters()], Facets(), limit=30, offset=0)

    assert tag_total == 1
    assert [(card.name, matched) for card, matched in tag_results] == [("Awaiting Repair", ["draw"])]
    assert browse_total == 1
    assert [card.name for card in browse_results] == ["Awaiting Repair"]


async def test_tag_match_pool_is_capped_at_200(db_session: AsyncSession) -> None:
    rows: list[Card | CardEnrichment] = []
    for i in range(210):
        dedupe_key = f"card-{i:03d}"
        rows.append(_card(id=dedupe_key, dedupe_key=dedupe_key, name=f"Card {i:03d}", release_date=date(2020, 1, 1)))
        rows.append(_enrichment(dedupe_key=dedupe_key, tags=["draw"]))
    await _seed(db_session, *rows)

    results, total = await run_tag_match_search(
        db_session, [Filters()], Facets(), ["draw"], limit=250, offset=0
    )

    assert total == 200
    assert len(results) == 200


async def test_semantic_ranks_by_cosine_distance_ascending(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Exact"),
        _enrichment(dedupe_key="a", vector=_vector(1.0, 0.0)),
        _card(id="b", dedupe_key="b", name="Orthogonal"),
        _enrichment(dedupe_key="b", vector=_vector(0.0, 1.0)),
        _card(id="c", dedupe_key="c", name="Opposite"),
        _enrichment(dedupe_key="c", vector=_vector(-1.0, 0.0)),
    )

    results, total = await run_semantic_search(
        db_session, [Filters()], Facets(), _vector(1.0, 0.0), limit=30, offset=0
    )

    assert total == 3
    assert [card.name for card in results] == ["Exact", "Orthogonal", "Opposite"]


async def test_semantic_excludes_rows_without_a_vector(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Embedded"),
        _enrichment(dedupe_key="a", vector=_vector(1.0, 0.0)),
        _card(id="b", dedupe_key="b", name="NotEmbedded"),
        _enrichment(dedupe_key="b", vector=None),
    )

    results, total = await run_semantic_search(
        db_session, [Filters()], Facets(), _vector(1.0, 0.0), limit=30, offset=0
    )

    assert total == 1
    assert [card.name for card in results] == ["Embedded"]


async def test_semantic_respects_the_gate_filters(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Charizard", is_standard_legal=True),
        _enrichment(dedupe_key="a", vector=_vector(1.0, 0.0)),
        _card(id="b", dedupe_key="b", name="Rotated", is_standard_legal=False),
        _enrichment(dedupe_key="b", vector=_vector(1.0, 0.0)),
    )

    results, total = await run_semantic_search(
        db_session, [Filters()], Facets(), _vector(1.0, 0.0), limit=30, offset=0
    )

    assert total == 1
    assert results[0].name == "Charizard"


async def test_semantic_only_the_representative_printing_is_ranked(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="old", dedupe_key="shared", release_date=date(1999, 1, 1), regulation_mark="D"),
        _card(id="new", dedupe_key="shared", release_date=date(2023, 1, 1), regulation_mark="H"),
        _enrichment(dedupe_key="shared", vector=_vector(1.0, 0.0)),
    )

    results, total = await run_semantic_search(
        db_session, [Filters()], Facets(), _vector(1.0, 0.0), limit=30, offset=0
    )

    assert total == 1
    assert results[0].id == "new"


async def test_semantic_pagination_limits_page_but_total_reflects_full_pool(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Abra"),
        _enrichment(dedupe_key="a", vector=_vector(1.0, 0.0)),
        _card(id="b", dedupe_key="b", name="Bulbasaur"),
        _enrichment(dedupe_key="b", vector=_vector(1.0, 0.0)),
        _card(id="c", dedupe_key="c", name="Charizard2"),
        _enrichment(dedupe_key="c", vector=_vector(1.0, 0.0)),
    )

    results, total = await run_semantic_search(
        db_session, [Filters()], Facets(), _vector(1.0, 0.0), limit=2, offset=1
    )

    assert total == 3
    assert len(results) == 2


async def test_semantic_pool_is_capped_at_200(db_session: AsyncSession) -> None:
    rows: list[Card | CardEnrichment] = []
    for i in range(210):
        dedupe_key = f"card-{i:03d}"
        rows.append(_card(id=dedupe_key, dedupe_key=dedupe_key, name=f"Card {i:03d}"))
        rows.append(_enrichment(dedupe_key=dedupe_key, vector=_vector(1.0, 0.0)))
    await _seed(db_session, *rows)

    results, total = await run_semantic_search(
        db_session, [Filters()], Facets(), _vector(1.0, 0.0), limit=250, offset=0
    )

    assert total == 200
    assert len(results) == 200


async def test_rrf_ranks_more_matched_query_tags_first(db_session: AsyncSession) -> None:
    """A carries both query tags and is closest in meaning; B carries one tag and has
    no vector; C carries no query tag. Matched tag count orders first, so B (one tag)
    outranks C (none), though C has a vector and B doesn't."""
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Both"),
        _enrichment(dedupe_key="a", tags=["draw", "pokemon-search"], vector=_vector(1.0, 0.0)),
        _card(id="b", dedupe_key="b", name="TagOnly"),
        _enrichment(dedupe_key="b", tags=["draw"], vector=None),
        _card(id="c", dedupe_key="c", name="SemanticOnly"),
        _enrichment(dedupe_key="c", tags=[], vector=_vector(0.0, 1.0)),
    )

    results, total = await run_rrf_search(
        db_session, [Filters()], Facets(), ["draw", "pokemon-search"], _vector(1.0, 0.0), limit=30, offset=0
    )

    assert total == 3
    assert [card.name for card, _tags, _semantic in results] == ["Both", "TagOnly", "SemanticOnly"]

    both, tag_only, semantic_only = results
    assert both[1] == ["draw", "pokemon-search"]
    assert both[2] is True
    assert tag_only[1] == ["draw"]
    assert tag_only[2] is False
    assert semantic_only[1] == []
    assert semantic_only[2] is True


async def test_rrf_a_full_tag_match_outranks_a_closer_half_match(db_session: AsyncSession) -> None:
    """Trial 5's "attach energy from the discard pile": Skeledirge carries both query
    tags but reads further from the query than Waitress, which carries one."""
    await _seed(
        db_session,
        _card(id="full", dedupe_key="full", name="FullMatch"),
        _enrichment(dedupe_key="full", tags=["acceleration", "energy-recovery"], vector=_vector(0.0, 1.0)),
        _card(id="half", dedupe_key="half", name="HalfMatch"),
        _enrichment(dedupe_key="half", tags=["acceleration"], vector=_vector(1.0, 0.0)),
    )

    results, _total = await run_rrf_search(
        db_session, [Filters()], Facets(), ["acceleration", "energy-recovery"], _vector(1.0, 0.0), limit=30, offset=0
    )

    assert [card.name for card, _tags, _semantic in results] == ["FullMatch", "HalfMatch"]


async def test_rrf_equal_tag_matches_are_ordered_by_meaning_not_release_date(db_session: AsyncSession) -> None:
    """Trial 5's "evolve straight from the deck": Phantump, the newest card with the
    tag, came first though meaning put it third. Numbered newest first, the newer card's
    tag rank 1 outweighed its lower meaning rank (1/61 + 1/63 > 1/62 + 1/62)."""
    await _seed(
        db_session,
        _card(id="new", dedupe_key="new", name="NewerFurther", release_date=date(2026, 5, 22)),
        _enrichment(dedupe_key="new", tags=["evolution-accel"], vector=_vector(0.0, 1.0)),
        _card(id="old", dedupe_key="old", name="OlderCloser", release_date=date(2024, 3, 22)),
        _enrichment(dedupe_key="old", tags=["evolution-accel"], vector=_vector(0.9, 0.1)),
        _card(id="untagged", dedupe_key="untagged", name="Untagged"),
        _enrichment(dedupe_key="untagged", tags=[], vector=_vector(1.0, 0.0)),
    )

    results, _total = await run_rrf_search(
        db_session, [Filters()], Facets(), ["evolution-accel"], _vector(1.0, 0.0), limit=30, offset=0
    )

    assert [card.name for card, _tags, _semantic in results] == ["OlderCloser", "NewerFurther", "Untagged"]


async def test_rrf_respects_the_gate_filters(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Charizard", is_standard_legal=True),
        _enrichment(dedupe_key="a", tags=["draw"], vector=_vector(1.0, 0.0)),
        _card(id="b", dedupe_key="b", name="Rotated", is_standard_legal=False),
        _enrichment(dedupe_key="b", tags=["draw"], vector=_vector(1.0, 0.0)),
    )

    results, total = await run_rrf_search(
        db_session, [Filters()], Facets(), ["draw"], _vector(1.0, 0.0), limit=30, offset=0
    )

    assert total == 1
    assert results[0][0].name == "Charizard"


async def test_rrf_pagination_limits_page_but_total_reflects_ranked_union(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        _card(id="a", dedupe_key="a", name="Both"),
        _enrichment(dedupe_key="a", tags=["draw"], vector=_vector(1.0, 0.0)),
        _card(id="b", dedupe_key="b", name="TagOnly"),
        _enrichment(dedupe_key="b", tags=["draw"], vector=None),
        _card(id="c", dedupe_key="c", name="SemanticOnly"),
        _enrichment(dedupe_key="c", tags=[], vector=_vector(0.0, 1.0)),
    )

    results, total = await run_rrf_search(
        db_session, [Filters()], Facets(), ["draw"], _vector(1.0, 0.0), limit=1, offset=1
    )

    assert total == 3
    assert len(results) == 1


async def _seed_basic_and_special_energy(session: AsyncSession) -> None:
    await _seed(
        session,
        _card(id="basic", dedupe_key="basic", name="Basic Fire Energy", category="Energy", energy_type="Basic"),
        _enrichment(dedupe_key="basic", tags=["draw"], vector=_vector(1.0, 0.0)),
        _card(id="special", dedupe_key="special", name="Double Turbo", category="Energy", energy_type="Special"),
        _enrichment(dedupe_key="special", tags=["draw"], vector=_vector(1.0, 0.0)),
    )


async def test_faceted_search_excludes_basic_energy_but_keeps_special_energy(db_session: AsyncSession) -> None:
    await _seed_basic_and_special_energy(db_session)

    results, total = await run_search(db_session, [Filters()], Facets(), limit=30, offset=0)

    assert total == 1
    assert [r.name for r in results] == ["Double Turbo"]


async def test_basic_energy_stays_excluded_when_the_standard_gate_is_off(db_session: AsyncSession) -> None:
    await _seed_basic_and_special_energy(db_session)

    results, _ = await run_search(db_session, [Filters(format=None)], Facets(), limit=30, offset=0)

    assert [r.name for r in results] == ["Double Turbo"]


async def test_tag_match_excludes_basic_energy_but_keeps_special_energy(db_session: AsyncSession) -> None:
    await _seed_basic_and_special_energy(db_session)

    results, total = await run_tag_match_search(db_session, [Filters()], Facets(), ["draw"], limit=30, offset=0)

    assert total == 1
    assert [card.name for card, _matched in results] == ["Double Turbo"]


async def test_semantic_excludes_basic_energy_but_keeps_special_energy(db_session: AsyncSession) -> None:
    await _seed_basic_and_special_energy(db_session)

    results, total = await run_semantic_search(
        db_session, [Filters()], Facets(), _vector(1.0, 0.0), limit=30, offset=0
    )

    assert total == 1
    assert [card.name for card in results] == ["Double Turbo"]


async def test_rrf_excludes_basic_energy_but_keeps_special_energy(db_session: AsyncSession) -> None:
    await _seed_basic_and_special_energy(db_session)

    results, total = await run_rrf_search(
        db_session, [Filters()], Facets(), ["draw"], _vector(1.0, 0.0), limit=30, offset=0
    )

    assert total == 1
    assert [card.name for card, _tags, _semantic in results] == ["Double Turbo"]
