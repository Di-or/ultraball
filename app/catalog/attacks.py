from sqlalchemy import Integer, case, cast, column, func
from sqlalchemy.dialects.postgresql import JSONB

from app.catalog.models import Card


class AttackColumns:
    """A card's attacks as rows, one per attack in printed order, with the values the Attack box reads."""

    def __init__(self, card: type[Card]) -> None:
        self.rows = (
            func.jsonb_array_elements(card.attacks)
            .table_valued(column("attack", JSONB), with_ordinality="position")
            .render_derived()
        )
        attack = self.rows.c.attack
        self.position = self.rows.c.position
        self.name = attack["name"].astext
        # A free attack may have no `cost` at all.
        self.cost = case(
            (func.jsonb_typeof(attack["cost"]) == "array", func.jsonb_array_length(attack["cost"])), else_=0
        )
        self.printed_damage = attack["damage"].astext
        # TCGdex stores 120 or "120+": the leading digits count. With none it's null, which no bound matches.
        self.damage = cast(func.substring(self.printed_damage, "^[0-9]+"), Integer)
