from collections.abc import Collection

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.corpus import corpus_clause
from app.catalog.energy import basic_energy_clause
from app.catalog.models import Card
from app.catalog.representative import representative_order
from app.catalog.set_models import CatalogSet, SetSummary


async def get_representative_printing(session: AsyncSession, dedupe_key: str) -> Card | None:
    """The representative printing for a dedupe_key (CONTEXT.md: Representative printing)."""
    stmt = select(Card).where(Card.dedupe_key == dedupe_key).order_by(*representative_order(Card)).limit(1)
    return await session.scalar(stmt)


async def get_printings(session: AsyncSession, dedupe_key: str) -> list[Card]:
    """Every printing of a card entity, representative first (docs/archive/mvp-spec.md §12.4:
    Card-detail view; CONTEXT.md: Representative printing)."""
    stmt = select(Card).where(Card.dedupe_key == dedupe_key).order_by(*representative_order(Card))
    return list(await session.scalars(stmt))


async def get_printings_by_entity(session: AsyncSession, dedupe_keys: Collection[str]) -> dict[str, list[Card]]:
    """`get_printings` for many card entities in one query, keyed by `dedupe_key`: each list is
    representative first (CONTEXT.md: Representative printing)."""
    if not dedupe_keys:
        return {}
    stmt = select(Card).where(Card.dedupe_key.in_(dedupe_keys)).order_by(*representative_order(Card))
    printings: dict[str, list[Card]] = {}
    for card in await session.scalars(stmt):
        printings.setdefault(card.dedupe_key, []).append(card)
    return printings


async def get_cards_by_ids(session: AsyncSession, printing_ids: Collection[str]) -> list[Card]:
    """Printings by id, for resolving a deck's `printing_id` entries (`POST /decks/validate`)."""
    if not printing_ids:
        return []
    stmt = select(Card).where(Card.id.in_(printing_ids))
    return list(await session.scalars(stmt))


async def get_card_by_set_code_and_local_id(
    session: AsyncSession, set_code: str, local_id: str, *, name: str
) -> Card | None:
    """The printing a PTCGL line's `{name} {set_code} {local_id}` identifies (issues #28, #123).

    TCGdex zero-pads local ids (`"086"`) and PTCGL doesn't (`SVI 86`), so both sides are
    compared with leading zeros stripped. A set code can belong to more than one set, so every
    matching set is searched; when more than one has that number, the printing whose name
    matches the line wins.
    """
    stmt = (
        select(Card)
        .where(
            Card.set_code == set_code.upper(),
            func.ltrim(Card.local_id, "0") == local_id.lstrip("0"),
        )
        .order_by((func.lower(Card.name) == name.strip().lower()).desc(), *representative_order(Card))
        .limit(1)
    )
    return await session.scalar(stmt)


# The Basic-Energy tray's eight printings, `MEE 1`-`8`, numbered in tray order (Grass, Fire,
# Water, Lightning, Psychic, Fighting, Darkness, Metal). PTCGL writes Basic Energy this way
# (`Lightning Energy MEE 4`) (issue #147; CONTEXT.md: Basic-Energy tray).
_BASIC_ENERGY_SET_CODE = "MEE"
_BASIC_ENERGY_LOCAL_IDS = tuple(str(n) for n in range(1, 9))


async def get_basic_energy_palette(session: AsyncSession) -> list[Card]:
    """The fixed basic-Energy palette for the tray: the `MEE 1`-`8` printings, in tray order
    (CONTEXT.md: Basic-Energy tray)."""
    local_id = func.ltrim(Card.local_id, "0")
    stmt = (
        select(Card)
        .where(
            basic_energy_clause(Card.category, Card.energy_type),
            Card.set_code == _BASIC_ENERGY_SET_CODE,
            local_id.in_(_BASIC_ENERGY_LOCAL_IDS),
        )
        .order_by(local_id)
    )
    return list(await session.scalars(stmt))


async def get_sets(session: AsyncSession) -> list[SetSummary]:
    """Every distinct set in the catalog, newest first (feeds the Filter panel's set dropdown)."""
    stmt = (
        select(
            Card.set_id,
            Card.set_code,
            # max(): rows backfilled with '' (from before `set_name`) mustn't split a set in two.
            func.max(Card.set_name).label("set_name"),
            func.max(Card.release_date).label("release_date"),
        )
        .group_by(Card.set_id, Card.set_code)
        .order_by(func.max(Card.release_date).desc(), Card.set_id)
    )
    return [
        SetSummary(id=row.set_id, code=row.set_code, name=row.set_name, release_date=row.release_date)
        for row in await session.execute(stmt)
    ]


async def get_rarities(session: AsyncSession) -> list[str]:
    """Every rarity a search can find, as stored, the most common first (feeds the Filter panel)."""
    stmt = (
        select(Card.rarity)
        .where(corpus_clause(Card), Card.rarity.is_not(None))
        .group_by(Card.rarity)
        .order_by(func.count().desc(), Card.rarity)
    )
    return list(await session.scalars(stmt))


async def get_set_list(session: AsyncSession) -> tuple[CatalogSet, ...]:
    """The catalog's set list for the parse model (issue #90); `render_set_lines` fixes its order."""
    return tuple(CatalogSet(id=s.id, code=s.code, name=s.name) for s in await get_sets(session))
