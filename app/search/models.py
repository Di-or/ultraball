from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from app.catalog.images import entity_image_url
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
    """UI-only facets (CONTEXT.md: Filter panel) — not part of the parse schema."""

    regulation_mark: list[str] | None = None
    rarity: list[str] | None = None


class SearchRequest(BaseModel):
    query: str | None = None
    filters: Filters = Field(default_factory=Filters)
    facets: Facets = Field(default_factory=Facets)
    limit: int = Field(default=_DEFAULT_LIMIT, ge=1, le=_MAX_LIMIT)
    offset: int = Field(default=0, ge=0)


class Matched(BaseModel):
    """Per-result structural provenance (CONTEXT.md: Matched signals)."""

    tags: list[str] = Field(default_factory=list)
    semantic: bool = False


class MatchedAttack(BaseModel):
    """An attack that matched the Attack box."""

    name: str
    cost: int
    damage: str | None  # as printed ("120+"); null when the attack does none


# How well the judge found a card does what the search asked (CONTEXT.md: Exact / Partly).
type ResultGroup = Literal["exact", "partly"]


class SearchResult(BaseModel):
    """One representative printing in the gated set (CONTEXT.md: Representative printing)."""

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
    image: str | None  # the entity's art at `low` size
    matched: Matched | None = None
    group: ResultGroup | None = None  # null when no judge ranked the results
    matched_attacks: list[MatchedAttack] = Field(default_factory=list)  # empty when the Attack box is unset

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
        """`printings` is the card's whole entity in representative order, for its art."""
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
            image=entity_image_url(printings, "low"),
            matched=matched,
            group=group,
            matched_attacks=list(matched_attacks),
        )


class SearchResponse(BaseModel):
    results: list[SearchResult]
    total: int
    limit: int
    offset: int
    filters: Filters  # the gate actually run, so the filter panel can tick on what `query` set
