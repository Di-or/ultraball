from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from app.catalog.images import printing_image_url
from app.catalog.models import Card

_MAX_LIMIT = 100
_DEFAULT_LIMIT = 30


class IntRange(BaseModel):
    """An inclusive `{gte, lte}` numeric range; either bound may be omitted."""

    gte: int | None = None
    lte: int | None = None

    @property
    def has_bounds(self) -> bool:
        return self.gte is not None or self.lte is not None


class AttackFilter(BaseModel):
    """The Attack box (CONTEXT.md: Filter panel): one attack has to match everything set here."""

    cost: IntRange | None = None
    # The printed number: "120+" counts as 120.
    damage: IntRange | None = None

    @property
    def has_bounds(self) -> bool:
        return any(rng is not None and rng.has_bounds for rng in (self.cost, self.damage))


class Filters(BaseModel):
    """The closed candidate-pool gate zone (CONTEXT.md: Candidate pool).

    Fields conjoin (AND); a multi-valued field (`types`, `sub_category`)
    disjoins (OR/overlap) within itself.
    """

    format: Literal["standard"] | None = "standard"
    category: Literal["Pokemon", "Trainer", "Energy"] | None = None
    sub_category: list[Literal["ex", "mega", "ace-spec"]] | None = None
    types: list[str] | None = None
    hp: IntRange | None = None
    retreat: IntRange | None = None
    attack: AttackFilter | None = None
    stage: Literal["Basic", "Stage 1", "Stage 2"] | None = None
    trainer_type: Literal["Item", "Supporter", "Stadium", "Tool"] | None = None
    # Only "Special": Basic Energy is never searchable (CONTEXT.md: Basic-Energy tray).
    energy_type: Literal["Special"] | None = None
    set_id: str | None = None


class Facets(BaseModel):
    """UI-only facets (CONTEXT.md: Filter panel) — not part of the parse schema, so the parse never fills them."""

    regulation_mark: list[str] | None = None
    rarity: list[str] | None = None
    # The card has to carry all of these functional tags.
    tags: list[str] | None = None
    # Words that all have to be on the card (CONTEXT.md: Keyword search).
    keyword: str | None = Field(default=None, max_length=100)


# A filter the text can state, as the player sees it: attack cost and damage are apart.
type TextFilterField = Literal[
    "format",
    "category",
    "sub_category",
    "types",
    "hp",
    "retreat",
    "attack.cost",
    "attack.damage",
    "stage",
    "trainer_type",
    "energy_type",
    "set_id",
]


class SearchRequest(BaseModel):
    """A card has to match both the typed `query` and the Filter panel (`filters` and `facets`)."""

    query: str | None = None
    filters_off: list[TextFilterField] = Field(default_factory=list)
    """The filters stated in `query` that the player crossed out (CONTEXT.md: Search label)."""
    filters: Filters = Field(default_factory=Filters)
    facets: Facets = Field(default_factory=Facets)
    limit: int = Field(default=_DEFAULT_LIMIT, ge=1, le=_MAX_LIMIT)
    offset: int = Field(default=0, ge=0)


class Matched(BaseModel):
    """Per-result structural provenance (CONTEXT.md: Matched signals)."""

    tags: list[str] = Field(default_factory=list)
    semantic: bool = False


class MatchedAttack(BaseModel):
    """An attack that matched every attack limit, from the text and the Attack box together."""

    name: str
    cost: int
    damage: str | None  # as printed ("120+"); null when the attack does none


# How well the judge found a card does what the search asked (CONTEXT.md: Exact / Partly).
type ResultGroup = Literal["exact", "partly"]


class SearchResult(BaseModel):
    """One card entity in the candidate pool, as its best printing that matches the filters
    (CONTEXT.md: Representative printing)."""

    model_config = {"from_attributes": True}

    printing_id: str
    name: str
    category: str
    hp: int | None
    types: list[str]
    stage: str | None
    sub_category: list[str]
    regulation_mark: str | None
    rarity: str | None
    set_id: str
    set_code: str
    local_id: str
    is_standard_legal: bool
    image: str | None  # this printing's art at `low` size, or another printing's when it has none
    matched: Matched | None = None
    group: ResultGroup | None = None  # null when no judge ranked the results
    matched_attacks: list[MatchedAttack] = Field(default_factory=list)  # empty with no attack limit set

    @classmethod
    def from_card(
        cls,
        card: Card,
        *,
        printings: Sequence[Card],
        matched: Matched | None = None,
        group: ResultGroup | None = None,
        matched_attacks: Sequence[MatchedAttack] = (),
    ) -> "SearchResult":
        """`printings` is the card's whole entity in representative order, for the art of a printing with none."""
        return cls(
            printing_id=card.id,
            name=card.name,
            category=card.category,
            hp=card.hp,
            types=card.types,
            stage=card.stage,
            sub_category=card.sub_category,
            regulation_mark=card.regulation_mark,
            rarity=card.rarity,
            set_id=card.set_id,
            set_code=card.set_code,
            local_id=card.local_id,
            is_standard_legal=card.is_standard_legal,
            image=printing_image_url(card, printings, "low"),
            matched=matched,
            group=group,
            matched_attacks=list(matched_attacks),
        )


class SearchResponse(BaseModel):
    results: list[SearchResult]
    total: int
    limit: int
    offset: int
    # Every filter the text states, also the ones turned off: the labels show them all.
    text_filters: Filters
    # The text couldn't be read, so it was matched against card names instead.
    parse_failed: bool
    # Whether any card is in the candidate pool: tells the two kinds of "no results" apart.
    any_card_fits_filters: bool
    # Whether any card carries all the picked tags, whatever the other filters. True with none picked.
    any_card_has_tags: bool
