from pydantic import BaseModel

from app.catalog.identity import effect_of_stored_card
from app.catalog.images import entity_image_url, image_url, printing_image_url
from app.catalog.models import Card
from app.search.models import Matched


class Printing(BaseModel):
    """One printing of the card entity (CONTEXT.md: Printing) — for the reprint list.

    Carries `set_code` + `local_id` so "add this version" can put this exact printing in a
    deck line, and the PTCGL export can write it (issue #122). `image` is this printing's own
    art; `deck_image` is what its deck tile shows, borrowing same-text art when it has none
    (issue #149).
    """

    model_config = {"from_attributes": True}

    printing_id: str
    set_id: str
    set_code: str
    local_id: str
    regulation_mark: str | None
    rarity: str | None
    image: str | None
    deck_image: str | None
    is_standard_legal: bool

    @classmethod
    def from_card(cls, card: Card, printings: list[Card]) -> "Printing":
        return cls(
            printing_id=card.id,
            set_id=card.set_id,
            set_code=card.set_code,
            local_id=card.local_id,
            regulation_mark=card.regulation_mark,
            rarity=card.rarity,
            image=image_url(card.image, "high"),
            deck_image=printing_image_url(card, printings, "low"),
            is_standard_legal=card.is_standard_legal,
        )


class CardDetail(BaseModel):
    """The card-detail view (docs/archive/mvp-spec.md §12.4) for the representative printing.

    `printings` is the whole entity in representative order, the representative first. `image`
    falls back to the next printing with art when the representative has none. `effect` is a
    Trainer's or Special Energy's own text, beside any Ability or attack it has, with energy
    symbols spelled out (they aren't in `attacks` and `abilities`).

    Deliberately excludes `normalized_description` — internal-only, would
    contradict the printed text shown beside it (CONTEXT.md: Normalized
    mechanical description).
    """

    dedupe_key: str
    printing_id: str
    name: str
    category: str
    hp: int | None
    types: list[str]
    stage: str | None
    evolve_from: str | None
    retreat: int | None
    regulation_mark: str | None
    rarity: str | None
    set_id: str
    sub_category: list[str]
    trainer_type: str | None
    energy_type: str | None
    attacks: list[dict]
    abilities: list[dict]
    effect: str | None
    attack_costs: list[int]
    image: str | None
    is_standard_legal: bool
    tags: list[str]
    printings: list[Printing]
    matched: Matched | None = None

    @classmethod
    def from_card(
        cls,
        card: Card,
        *,
        tags: list[str],
        printings: list[Card],
        matched: Matched | None = None,
    ) -> "CardDetail":
        return cls(
            dedupe_key=card.dedupe_key,
            printing_id=card.id,
            name=card.name,
            category=card.category,
            hp=card.hp,
            types=card.types,
            stage=card.stage,
            evolve_from=card.evolve_from,
            retreat=card.retreat,
            regulation_mark=card.regulation_mark,
            rarity=card.rarity,
            set_id=card.set_id,
            sub_category=card.sub_category,
            trainer_type=card.trainer_type,
            energy_type=card.energy_type,
            attacks=card.attacks,
            abilities=card.abilities,
            effect=effect_of_stored_card(
                name=card.name,
                abilities=card.abilities,
                attacks=card.attacks,
                canonical_card_text=card.canonical_card_text,
            ),
            attack_costs=card.attack_costs,
            image=entity_image_url(printings, "high"),
            is_standard_legal=card.is_standard_legal,
            tags=tags,
            printings=[Printing.from_card(printing, printings) for printing in printings],
            matched=matched,
        )
