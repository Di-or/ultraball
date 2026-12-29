"""The text a keyword search looks in, and how typed words are read (CONTEXT.md: Keyword search)."""

import re
import unicodedata

from app.catalog.identity import assemble_attack_and_ability_text, spell_out_energy_symbols

# Ends each field (the name, an effect, ...). Never part of a word, so typed text can't contain it.
FIELD_END = "\n"

_APOSTROPHES = re.compile("['’‘ʼ`´]")
# What separates words. Other symbols (`%`, `_`, `+`) stay, so typing one looks for that symbol.
_SEPARATORS = re.compile(r"""[\s\x00-\x1f\-‐‑‒–—−.,:;!?()\[\]{}"“”/•]+""")


def keyword_words(text: str) -> list[str]:
    """The words of `text` without case, accents or apostrophes; "Mud-Slap" is two words."""
    decomposed = unicodedata.normalize("NFKD", _APOSTROPHES.sub("", text))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()
    return [word for word in _SEPARATORS.split(plain) if word]


def as_field(words: list[str]) -> str:
    """Words as a field holds them: a space before each, so " char" finds only the start of a word."""
    return "".join(f" {word}" for word in words)


def build_keyword_text(*, name: str, abilities: list[dict], attacks: list[dict], effect: str | None) -> str:
    """The card's name, then its Ability and attack names and every effect, one field each.

    Unlike the canonical card text it has no labels, Energy costs or printed damage, which would match
    "attack" or "120" on nearly every card.
    """
    printed = [name]
    for part in (*abilities, *attacks):
        printed += [part.get("name") or "", spell_out_energy_symbols(part.get("effect") or "")]
    printed.append(spell_out_energy_symbols(effect or ""))
    fields = [as_field(keyword_words(text)) for text in printed]
    return "".join(f"{field}{FIELD_END}" for field in fields if field)


def keyword_text_of_stored_card(
    *, name: str, abilities: list[dict], attacks: list[dict], canonical_card_text: str
) -> str:
    """The same text for a card stored before the column was. `cards` keeps a Trainer's or Special
    Energy's effect only at the end of the canonical card text, after any Ability and attack lines."""
    rules_text = canonical_card_text.removeprefix(name).strip()
    effect = rules_text.removeprefix(assemble_attack_and_ability_text(abilities, attacks))
    return build_keyword_text(name=name, abilities=abilities, attacks=attacks, effect=effect)
