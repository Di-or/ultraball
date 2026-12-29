import pytest

from app.search.models import AttackFilter, IntRange
from app.search.parse import add_kind_tags, enforce_filters, normalize_query


def test_normalize_query_lowercases_and_collapses_whitespace() -> None:
    assert normalize_query("  Energy   Accel \n Under 130 HP  ") == "energy accel under 130 hp"


def test_enforce_filters_keeps_valid_enum_values() -> None:
    filters = enforce_filters({"category": "Pokemon", "stage": "Basic"})

    assert filters.category == "Pokemon"
    assert filters.stage == "Basic"


def test_enforce_filters_keeps_special_energy_but_drops_basic() -> None:
    # Basic Energy lives in the tray and is never searchable (CONTEXT.md: Basic-Energy tray).
    assert enforce_filters({"energy_type": "Special"}).energy_type == "Special"
    assert enforce_filters({"energy_type": "Basic"}).energy_type is None


def test_enforce_filters_drops_an_invalid_enum_value() -> None:
    filters = enforce_filters({"category": "NotACategory"})

    assert filters.category is None


def test_enforce_filters_drops_an_unknown_field() -> None:
    filters = enforce_filters({"nonsense_field": "whatever"})

    assert filters.model_dump(exclude={"format"}) == {
        "category": None,
        "sub_category": None,
        "types": None,
        "hp": None,
        "retreat": None,
        "attack": None,
        "stage": None,
        "trainer_type": None,
        "energy_type": None,
        "set_id": None,
    }


def test_enforce_filters_states_no_format_when_the_text_names_none() -> None:
    assert enforce_filters({}).format is None
    assert enforce_filters({"format": "standard"}).format == "standard"


def test_enforce_filters_parses_a_range() -> None:
    filters = enforce_filters({"hp": {"lte": 130}})

    assert filters.hp is not None
    assert filters.hp.lte == 130
    assert filters.hp.gte is None


def test_enforce_filters_drops_a_range_with_a_non_numeric_bound() -> None:
    filters = enforce_filters({"retreat": {"lte": "a lot"}})

    assert filters.retreat is None


def test_enforce_filters_parses_the_attack_box() -> None:
    filters = enforce_filters({"attack": {"cost": {"lte": 2}, "damage": {"gte": 200}}})

    assert filters.attack == AttackFilter(cost=IntRange(lte=2), damage=IntRange(gte=200))


def test_enforce_filters_drops_the_whole_attack_box_when_one_bound_is_not_a_number() -> None:
    # Half the box would show attacks the search ruled out.
    filters = enforce_filters({"attack": {"cost": {"lte": 2}, "damage": {"gte": "a lot"}}})

    assert filters.attack is None


def test_enforce_filters_drops_an_invalid_element_in_a_list_field() -> None:
    filters = enforce_filters({"sub_category": ["ex", "not-a-sub-category"]})

    assert filters.sub_category is None


_SEARCH_KINDS = ["pokemon-search", "energy-search", "trainer-search"]
_RECOVERY_KINDS = ["pokemon-recovery", "energy-recovery", "trainer-recovery"]


@pytest.mark.parametrize(
    ("query", "tags", "widened"),
    [
        ("abilities that search my deck", ["any-card-search"], ["any-card-search", *_SEARCH_KINDS]),
        ("items that recover stuff from my discard", ["any-card-recovery"], ["any-card-recovery", *_RECOVERY_KINDS]),
        # Each any-card tag is widened on its own, and other tags are kept.
        ("heals and searches my deck", ["healing", "any-card-search"], ["healing", "any-card-search", *_SEARCH_KINDS]),
        (
            "search my deck and my discard pile",
            ["any-card-search", "any-card-recovery"],
            ["any-card-search", "any-card-recovery", *_SEARCH_KINDS, *_RECOVERY_KINDS],
        ),
        (
            "get a pokemon back and search my deck",
            ["pokemon-recovery", "any-card-search"],
            ["pokemon-recovery", "any-card-search", *_SEARCH_KINDS],
        ),
        # Only a whole word means "any card".
        ("search my deck for many cards", ["any-card-search"], ["any-card-search", *_SEARCH_KINDS]),
    ],
)
def test_a_search_that_names_no_kind_of_card_gets_the_tags_for_every_kind(
    query: str, tags: list[str], widened: list[str]
) -> None:
    assert add_kind_tags(query, tags) == widened


@pytest.mark.parametrize(
    ("query", "tags"),
    [
        *[
            (f"search my deck for {word} card", ["any-card-search"])
            for word in ("any", "anything", "whatever", "whichever", "every", "specific", "exact", "ANY", "any-type")
        ],
        ("get any card back from my discard pile", ["any-card-recovery"]),
        ("search my deck for a pokemon", ["any-card-search", "pokemon-search"]),
        ("search my deck for energy", ["energy-search", "any-card-search"]),
        ("search my deck for a supporter", ["any-card-search", "trainer-search"]),
        ("get energy back from the discard", ["any-card-recovery", "energy-recovery"]),
        ("search my deck for a supporter", ["trainer-search"]),
        ("draw cards", ["draw"]),
        ("something nice", []),
    ],
)
def test_a_search_that_asks_for_any_card_or_names_a_kind_keeps_its_tags(query: str, tags: list[str]) -> None:
    assert add_kind_tags(query, tags) == tags
