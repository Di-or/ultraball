import pytest

from app.catalog.effects import effects_of, sentences_of, trim_card_text


@pytest.mark.parametrize(
    ("card_text", "effects"),
    [
        # An attack with no text is no effect, hyphen in the name or not.
        ("Diglett\nAttack: Mud-Slap [Fighting] 10 -", []),
        ("Raichu\nAttack: Thunder [Lightning/Lightning] 100 -", []),
        # Neither is a short fragment.
        ("Choosy\nChoose 1:", []),
        ("Potion\nHeal 30 damage from 1 of your Pokémon.", ["Heal 30 damage from 1 of your Pokémon."]),
    ],
)
def test_effects_are_the_lines_with_enough_text_of_their_own(card_text: str, effects: list[str]) -> None:
    assert effects_of(card_text) == effects


@pytest.mark.parametrize(
    ("effect", "sentences"),
    [
        (
            "Attack: Three-Headed Bite [Darkness] - Flip 3 coins. This attack does 30 damage for each heads.",
            ["Flip 3 coins.", "This attack does 30 damage for each heads."],
        ),
        (
            "Ability: Battle-Hardened - This Pokémon takes 20 less damage from attacks.",
            ["This Pokémon takes 20 less damage from attacks."],
        ),
        (
            "Attack: Pitch-Black Fangs [Darkness/Colorless] 30× - Draw a card for each heads.",
            ["Draw a card for each heads."],
        ),
        # Reminder text in brackets is left out; a hyphen inside the text stays.
        (
            "Ability: Snow Veil - Prevent all one-time damage. (Existing effects are not removed.)",
            ["Prevent all one-time damage."],
        ),
        ("Search your deck for a card. Shuffle your deck.", ["Search your deck for a card.", "Shuffle your deck."]),
    ],
)
def test_an_effect_is_matched_on_its_sentences_without_header_or_reminder_text(
    effect: str, sentences: list[str]
) -> None:
    assert effects_of(f"Name\n{effect}") == [effect]
    assert sentences_of(effect) == sentences


@pytest.mark.parametrize(
    ("card_text", "trimmed"),
    [
        (
            "Oddish\nAttack: Absorb [Grass/Colorless] 30 - Heal 10 damage from this Pokémon.",
            "Oddish\nAttack: Absorb [GC] 30 - Heal 10 damage from this Pokémon.",
        ),
        # Attacks with no text go, whether or not they print damage or a cost.
        ("Diglett\nAttack: Mud-Slap [Fighting] 10 -\nAbility: Dig Deep - Draw a card.", "Diglett\nAbility: Dig Deep - Draw a card."),
        ("Raichu\nAttack: Thunder [Lightning/Lightning] 100 -", "Raichu"),
        ("Mew\nAttack: Free Hit [] - Draw a card.", "Mew\nAttack: Free Hit [] - Draw a card."),
        # Only Energy costs are abbreviated.
        ("Odd Card\nChoose one [this/that] and draw a card.", "Odd Card\nChoose one [this/that] and draw a card."),
    ],
)
def test_trimming_shortens_costs_and_drops_attacks_without_text(card_text: str, trimmed: str) -> None:
    assert trim_card_text(card_text) == trimmed
