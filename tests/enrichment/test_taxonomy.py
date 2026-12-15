import re
from pathlib import Path

from app.enrichment.taxonomy import (
    BENCH_DAMAGE_TAGS,
    FUNCTIONAL_TAGS,
    TAG_DEFINITIONS,
    TAG_EXAMPLES,
    TAXONOMY_VERSION,
    TWO_TAG_RULES,
    TagExample,
    render_tag_glossary,
    render_two_tag_rules,
)

# The doc for the current taxonomy version; earlier versions' docs stay as a record.
_TAXONOMY_DOC = Path(__file__).parents[2] / "research" / f"tag-taxonomy-{TAXONOMY_VERSION}.md"

# A tag row in one of the doc's family tables: | `tag` | definition | example |
_TAG_ROW = re.compile(r"^\| `(?P<tag>[a-z-]+)` \| (?P<definition>.+?) \| (?P<examples>.+?) \|$")

# Main Scarlet & Violet and Mega Evolution sets and 30th Celebration (no promos), e.g. sv01-181,
# sv03.5-108, me02.5-050, 30th-046.
_SV_OR_ME_CARD_ID = re.compile(r"^(sv\d{2}(\.5[wb]?)?|me\d{2}(\.5)?|30th)-\d{3}$")


# A row in the doc's "Effects that carry two tags" table: | effect | `a` + `b` |
_TWO_TAG_ROW = re.compile(r"^\| (?P<effect>.+?) \| `(?P<first>[a-z-]+)` \+ `(?P<second>[a-z-]+)` \|$")


def _doc_two_tag_rows() -> list[tuple[str, tuple[str, str]]]:
    text = _TAXONOMY_DOC.read_text(encoding="utf-8")
    section = text.split("## Effects that carry two tags", 1)[1].split("\n## ", 1)[0]
    return [
        (match["effect"], (match["first"], match["second"]))
        for line in section.splitlines()
        if (match := _TWO_TAG_ROW.match(line))
    ]


def _doc_rows() -> dict[str, tuple[str, str]]:
    rows = {}
    for line in _TAXONOMY_DOC.read_text(encoding="utf-8").splitlines():
        if match := _TAG_ROW.match(line):
            rows[match["tag"]] = (match["definition"], match["examples"])
    return rows


def _doc_example(example: TagExample) -> str:
    """How the doc cites an example: `Name (`id`)`, or `Name (`id`, also `a`, `b`)`."""
    also = "".join(f", {'also ' if i == 0 else ''}`{tag}`" for i, tag in enumerate(example.also))
    return f"{example.name} (`{example.card_id}`{also})"


def test_functional_tags_are_derived_from_the_definitions() -> None:
    assert FUNCTIONAL_TAGS == set(TAG_DEFINITIONS)
    assert len(FUNCTIONAL_TAGS) == 38


def test_v6_splits_search_and_recovery_by_card_kind_and_renames_counter_damage() -> None:
    # A search or recovery tag says which kind of card is taken, never where it goes, so a
    # "search for a Pokémon" filter doesn't return Energy and Trainer searchers.
    kinds = {"pokemon", "energy", "trainer"}
    assert {f"{kind}-search" for kind in kinds} | {f"{kind}-recovery" for kind in kinds} <= FUNCTIONAL_TAGS
    assert "retaliation" in FUNCTIONAL_TAGS
    assert not {"search", "recovery", "counter-damage"} & FUNCTIONAL_TAGS


def test_kind_search_and_recovery_definitions_ignore_where_it_goes_and_leave_any_card_out() -> None:
    # v7: an effect that can take any card has its own tag, so "search for a Pokémon" doesn't
    # return Pidgeot ex's Quick Search. `pokemon-search` names its places instead (trial 4:
    # "wherever it goes next" read as covering evolving from the deck).
    for kind in ("pokemon", "energy", "trainer"):
        for action in ("search", "recovery"):
            definition = TAG_DEFINITIONS[f"{kind}-{action}"]
            if (kind, action) != ("pokemon", "search"):
                assert "wherever it goes next" in definition, (kind, action)
            assert "An effect that can take any card counts." not in definition, (kind, action)
            assert f"An effect that can take any card is `any-card-{action}`." in definition, (kind, action)


def test_v7_adds_any_card_search_and_recovery_tags() -> None:
    for action, place in (("search", "deck"), ("recovery", "discard pile")):
        definition = TAG_DEFINITIONS[f"any-card-{action}"]
        assert f"from your {place}" in definition, action
        assert "names no kind of card" in definition, action
        assert "wherever it goes next" in definition, action


def test_attaching_energy_from_the_deck_or_discard_carries_the_search_or_recovery_tag_too() -> None:
    pairs = {rule.tags for rule in TWO_TAG_RULES}

    assert ("acceleration", "energy-search") in pairs
    assert ("acceleration", "energy-recovery") in pairs


def test_evolving_from_the_deck_is_evolution_accel_not_pokemon_search() -> None:
    # v7: the Pokémon never reaches your hand or Bench, so a "search for a Pokémon" filter
    # shouldn't return Technical Machine: Evolution or Finizen.
    assert ("evolution-accel", "pokemon-search") not in {rule.tags for rule in TWO_TAG_RULES}
    assert "into your hand, onto your Bench, or into the discard pile" in TAG_DEFINITIONS["pokemon-search"]
    assert "wherever it goes next" not in TAG_DEFINITIONS["pokemon-search"]
    assert "to evolve it isn't `pokemon-search`; that's `evolution-accel`" in TAG_DEFINITIONS["pokemon-search"]
    assert "straight from your deck" in TAG_DEFINITIONS["evolution-accel"]


def test_a_search_that_discards_the_card_still_counts_for_the_kind_tags() -> None:
    # Trial 5: Drilbur searches for Energy and discards it, and got no `energy-search`
    # (Brilliant Blender's trial 3 miss, on a kind tag). The owner: a search into the discard counts.
    for tag in ("pokemon-search", "energy-search", "trainer-search"):
        assert "the discard pile" in TAG_DEFINITIONS[tag], tag


def test_taking_any_cards_from_the_top_of_the_deck_into_hand_is_draw_too() -> None:
    # Trial 5: Explorer's Guidance (2 of the top 6, any kind) got `draw` in only 1 of 3 re-tags;
    # the model picked `any-card-search` as the "best fit". The owner: it's drawing.
    rules = {rule.tags: rule.effect for rule in TWO_TAG_RULES}
    assert "from the top of your deck" in rules[("any-card-search", "draw")]
    assert "of any card type" in rules[("any-card-search", "draw")]


def test_counters_on_the_attacker_when_hit_are_retaliation_and_counter_placement() -> None:
    # v8 reverses trial 5's "retaliation only": the owner's review added `counter-placement` back
    # to Rocky Helmet, Iron Jugulis, Lycanroc ex and the rest.
    assert "`retaliation` only" not in TAG_DEFINITIONS["counter-placement"]
    assert "because your Pokémon was hit count too" in TAG_DEFINITIONS["counter-placement"]
    assert ("counter-placement", "retaliation") in {rule.tags for rule in TWO_TAG_RULES}


def test_v8_rules_from_the_owners_review() -> None:
    assert "coin flip isn't a damage boost" in TAG_DEFINITIONS["damage-boost"]
    assert "extra counters a Special Condition puts on" in TAG_DEFINITIONS["counter-placement"]
    assert "or they choose the new one" in TAG_DEFINITIONS["gust"]
    assert "can't use a chosen attack, or must flip a coin" in TAG_DEFINITIONS["stall"]
    assert "isn't energy removal" in TAG_DEFINITIONS["energy-removal"]
    assert "Weakness isn't damage reduction" in TAG_DEFINITIONS["damage-reduction"]
    assert "the damage counters an effect puts on" in TAG_DEFINITIONS["damage-scaling"]
    assert "effects on the opponent's Pokémon it hits" in TAG_DEFINITIONS["ignore-effects"]
    assert "more HP" in TAG_DEFINITIONS["increase-hp"]


def test_only_revealing_the_opponents_hand_is_not_hand_disruption() -> None:
    # v7: Banette ex's Poltergeist reveals the hand and counts Trainers for damage, taking no cards.
    definition = TAG_DEFINITIONS["hand-disruption"]
    assert "force a reveal" not in definition
    assert "Only making them reveal it, with no cards taken from it, isn't hand disruption." in definition


def test_surviving_a_knock_out_is_not_damage_prevention() -> None:
    # Trial 2: Survival Brace (left with 10 HP) got `damage-prevention`.
    assert "isn't preventing damage" in TAG_DEFINITIONS["damage-prevention"]


def test_every_tag_has_a_definition_and_a_current_range_example() -> None:
    assert set(TAG_EXAMPLES) == set(TAG_DEFINITIONS)
    for tag, definition in TAG_DEFINITIONS.items():
        assert definition.strip(), tag
        assert TAG_EXAMPLES[tag], tag
        for example in TAG_EXAMPLES[tag]:
            assert example.name.strip(), tag
            assert _SV_OR_ME_CARD_ID.match(example.card_id), (tag, example.card_id)


def test_no_card_is_the_example_for_two_tags() -> None:
    # Each example carries only its own tag, so a card can illustrate at most one.
    card_ids = [example.card_id for examples in TAG_EXAMPLES.values() for example in examples]
    assert len(card_ids) == len(set(card_ids))


# Every card in the catalog that takes any card back from the discard pile (Stoutland, and the
# trial card Oinkologne) also does something else, so this tag's one example names its other tag.
_EXAMPLES_WITH_ANOTHER_TAG = {
    ("any-card-recovery", "Stoutland"): ("damage-boost",),
    # v8: counters put on the Attacking Pokémon are `counter-placement` too.
    ("retaliation", "Rocky Helmet"): ("counter-placement",),
    ("retaliation", "Cacturne"): ("counter-placement",),
}


def test_only_the_bench_damage_family_examples_carry_other_tags() -> None:
    # Nearly anything `multi-target` is also `bench-reach` (there is one Active), so these three
    # tags' examples may carry each other's tags, and name them. Every other example stays
    # single-tag, except where no single-tag card exists (`_EXAMPLES_WITH_ANOTHER_TAG`).
    assert BENCH_DAMAGE_TAGS == {"bench-reach", "multi-target", "counter-placement"}
    for tag, examples in TAG_EXAMPLES.items():
        for example in examples:
            if tag in BENCH_DAMAGE_TAGS:
                assert set(example.also) <= BENCH_DAMAGE_TAGS - {tag}, (tag, example)
            else:
                assert example.also == _EXAMPLES_WITH_ANOTHER_TAG.get((tag, example.name), ()), (tag, example)


def test_the_glossary_names_the_other_tags_an_example_carries() -> None:
    glossary = render_tag_glossary()

    assert "Examples: Lapras (also bench-reach), Regice (also bench-reach)." in glossary
    assert "Examples: Golbat, Elekid." in glossary
    assert "Examples: Stoutland (also damage-boost)." in glossary


def test_the_glossary_says_coin_flips_dont_make_damage_scale() -> None:
    # #104: "80 damage for each heads" (Toedscruel sv01-026) was tagged `damage-scaling`, so a
    # search for attackers that grow with Energy would also return coin-flip attackers.
    damage_scaling_line = next(
        line for line in render_tag_glossary().splitlines() if line.startswith("- damage-scaling")
    )

    assert "Coin flips aren't a game-state count." in damage_scaling_line


def test_each_two_tag_rule_names_two_different_tags_from_the_taxonomy() -> None:
    assert TWO_TAG_RULES
    for rule in TWO_TAG_RULES:
        assert rule.effect.strip()
        assert len(set(rule.tags)) == 2, rule
        assert set(rule.tags) <= FUNCTIONAL_TAGS, rule


def test_taxonomy_doc_two_tag_rules_match_the_code_word_for_word() -> None:
    assert _doc_two_tag_rows() == [(rule.effect, rule.tags) for rule in TWO_TAG_RULES]


def test_the_two_tag_block_lists_every_rule_with_both_tags() -> None:
    block = render_two_tag_rules()

    for rule in TWO_TAG_RULES:
        assert f"- {rule.effect}: `{rule.tags[0]}` + `{rule.tags[1]}`." in block


def test_taxonomy_doc_definitions_match_the_code_word_for_word() -> None:
    rows = _doc_rows()

    assert set(rows) == set(TAG_DEFINITIONS)
    for tag, (definition, _) in rows.items():
        assert definition == TAG_DEFINITIONS[tag], tag


def test_taxonomy_doc_examples_match_the_code() -> None:
    for tag, (_, examples) in _doc_rows().items():
        expected = ", ".join(_doc_example(example) for example in TAG_EXAMPLES[tag])
        assert examples == expected, tag
