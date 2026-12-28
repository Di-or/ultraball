import re

from app.catalog.identity import ENERGY_SYMBOL_TYPE_NAMES

# An attack or Ability line as `build_card_identity` writes it, with the effect's own text captured.
# Names can hold hyphens ("Mud-Slap"), so the name only ends at a cost or at a " -".
_HEADER = re.compile(r"(?:Attack: .+? \[[^\]]*\](?: [\d+×x-]+)?|Ability: .+?) -(?: (.*))?$")
_REMINDER_TEXT = re.compile(r"\([^)]*\)")
_SENTENCE_END = re.compile(r"(?<=[.])\s+")

# Shorter lines are fragments ("Choose 1:") or attacks with no text.
_MIN_EFFECT_CHARS = 20
_MIN_SENTENCE_CHARS = 4

_ENERGY_LETTERS = {name: letter for letter, name in ENERGY_SYMBOL_TYPE_NAMES.items()}
_ENERGY_COST = re.compile(rf"\[((?:{'|'.join(_ENERGY_LETTERS)})(?:/(?:{'|'.join(_ENERGY_LETTERS)}))*)\]")


def effects_of(canonical_card_text: str) -> list[str]:
    """A card's effects: each line after the name that has enough text of its own.

    An attack with no text is no effect, so a card with only such attacks has none.
    """
    lines = [line.strip().lstrip("• ").strip() for line in canonical_card_text.split("\n")[1:]]
    return [line for line in lines if len(_effect_text(line)) >= _MIN_EFFECT_CHARS]


def sentences_of(effect: str) -> list[str]:
    """The sentences an effect is matched on by meaning (CONTEXT.md: Effect vectors): its own text,
    without the attack or Ability header and without reminder text in brackets."""
    text = _effect_text(effect)
    sentences = [s.strip() for s in _SENTENCE_END.split(_REMINDER_TEXT.sub("", text))]
    return [s for s in sentences if len(s) >= _MIN_SENTENCE_CHARS] or [text]


def trim_card_text(canonical_card_text: str) -> str:
    """A shorter copy of a card's text for the judge: Energy costs as letters (`[Grass/Colorless]`
    is `[GC]`), and no attacks without text. The stored text must stay whole, because it feeds
    `dedupe_key` and tagging."""
    name, *lines = canonical_card_text.split("\n")
    kept = [line for line in lines if not (line.startswith("Attack: ") and not _effect_text(line))]
    return _ENERGY_COST.sub(_cost_letters, "\n".join([name, *kept]))


def _effect_text(line: str) -> str:
    """A line's text without its attack or Ability name, cost and damage."""
    header = _HEADER.match(line)
    return (header[1] or "").strip() if header else line


def _cost_letters(cost: re.Match[str]) -> str:
    return "[" + "".join(_ENERGY_LETTERS[name] for name in cost[1].split("/")) + "]"
