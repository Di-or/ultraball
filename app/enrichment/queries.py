from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import ColumnElement, Select, SQLColumnExpression, and_, func, not_, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.corpus import corpus_clause
from app.catalog.models import Card
from app.catalog.representative import representative_order
from app.enrichment import status
from app.enrichment.models import CardEnrichment
from app.enrichment.taxonomy import PROMPT_VERSION, TAXONOMY_VERSION

# Statuses that mean "leave this dedupe_key alone" for the current version stamp:
# already in flight, already done, or parked for human repair. FAILED is
# deliberately excluded so a failed batch is retried on the next submit.
_SETTLED_STATUSES = (status.PENDING, status.COMPLETED, status.NEEDS_REPAIR)


def has_version_stamp(
    *, taxonomy_version: str = TAXONOMY_VERSION, prompt_version: str = PROMPT_VERSION
) -> ColumnElement[bool]:
    """A card_enrichment row carries this version stamp — the current one by default
    (CONTEXT.md: Enrichment identity)."""
    return and_(CardEnrichment.taxonomy_version == taxonomy_version, CardEnrichment.prompt_version == prompt_version)


def _entity_texts() -> Select[tuple[str, str]]:
    """Every card entity's dedupe_key and text, the latter from its representative printing."""
    return (
        select(Card.dedupe_key, Card.canonical_card_text)
        # Not Basic Energy (it lives in the tray) nor textless printings (no card entity yet).
        .where(corpus_clause(Card))
        .distinct(Card.dedupe_key)
        .order_by(Card.dedupe_key, *representative_order(Card))
    )


async def get_corpus_texts(session: AsyncSession) -> dict[str, str]:
    """The canonical card text of every card entity, by dedupe_key."""
    return {row.dedupe_key: row.canonical_card_text for row in await session.execute(_entity_texts())}


async def get_cards_pending_enrichment(
    session: AsyncSession,
    *,
    taxonomy_version: str,
    prompt_version: str,
    repair_only: bool = False,
    dedupe_keys: Collection[str] | None = None,
) -> list[tuple[str, str]]:
    """(dedupe_key, canonical_card_text) pairs due a (re)enrichment Batch call.

    A dedupe_key is due when it has no card_enrichment row yet, its stored
    version stamp doesn't match the one passed in (a taxonomy/prompt bump), or
    its last attempt failed. Rows already `pending` or `needs_repair` are left
    alone — resubmitting an in-flight batch or an unresolved repair case would
    defeat resumability (CONTEXT.md: Enrichment identity).

    With `repair_only`, the due cards are exactly the `needs_repair` ones instead:
    the deliberate repair re-run, which leaves every other card for the ordinary submit.

    `dedupe_keys`, if given, limits the result to those card entities (the runner's trial).
    """
    latest_text = _entity_texts().subquery()

    if repair_only:
        needs_repair = select(CardEnrichment.dedupe_key).where(CardEnrichment.status == status.NEEDS_REPAIR)
        due = latest_text.c.dedupe_key.in_(needs_repair)
    else:
        settled = select(CardEnrichment.dedupe_key).where(
            has_version_stamp(taxonomy_version=taxonomy_version, prompt_version=prompt_version),
            CardEnrichment.status.in_(_SETTLED_STATUSES),
        )
        due = not_(latest_text.c.dedupe_key.in_(settled))

    stmt = select(latest_text.c.dedupe_key, latest_text.c.canonical_card_text).where(
        due, _in_scope(latest_text.c.dedupe_key, dedupe_keys)
    )

    result = await session.execute(stmt)
    return [(row.dedupe_key, row.canonical_card_text) for row in result]


@dataclass(frozen=True)
class InFlightBatch:
    """A submitted batch with `pending` rows, and the version stamp it was submitted under."""

    batch_id: str
    taxonomy_version: str
    prompt_version: str


async def get_in_flight_batches(session: AsyncSession) -> list[InFlightBatch]:
    """Batches that still have `pending` rows: submitted, but not yet polled to the end.

    Polling these is how a run resumes after a crash, since a submit leaves pending rows alone.
    Each must be applied under its own stamp, which may predate a version bump: applied under
    the current one, an old prompt's answers would pass as current and never be re-tagged.
    """
    stmt = (
        select(CardEnrichment.batch_id, CardEnrichment.taxonomy_version, CardEnrichment.prompt_version)
        .where(CardEnrichment.status == status.PENDING, CardEnrichment.batch_id.is_not(None))
        .distinct()
        .order_by(CardEnrichment.batch_id)
    )
    return [
        InFlightBatch(row.batch_id, row.taxonomy_version, row.prompt_version)
        for row in await session.execute(stmt)
        if row.batch_id is not None
    ]


def _has_normalized_description() -> ColumnElement[bool]:
    """A normalized_description the embedding provider will accept: not NULL and not blank."""
    return func.btrim(CardEnrichment.normalized_description) != ""


def _in_scope(dedupe_key: SQLColumnExpression[str], dedupe_keys: Collection[str] | None) -> ColumnElement[bool]:
    """No limit when `dedupe_keys` is None; otherwise just those card entities."""
    return true() if dedupe_keys is None else dedupe_key.in_(dedupe_keys)


async def get_cards_pending_embedding(
    session: AsyncSession, *, dedupe_keys: Collection[str] | None = None
) -> list[tuple[str, str]]:
    """(dedupe_key, normalized_description) pairs that have a description but no vector yet.

    Decoupled from the tagging pass's own resumability bookkeeping (status,
    batch_id, version stamps): any row with a non-blank description and no vector
    is eligible, so this runs and resumes independently of #21. A blank
    description is left out because the embedding provider rejects it, and one
    such text would fail the whole request it rides in.
    """
    stmt = (
        select(CardEnrichment.dedupe_key, CardEnrichment.normalized_description)
        .where(
            _has_normalized_description(),
            CardEnrichment.vector.is_(None),
            _in_scope(CardEnrichment.dedupe_key, dedupe_keys),
        )
        .order_by(CardEnrichment.dedupe_key)
    )

    result = await session.execute(stmt)
    return [(row.dedupe_key, row.normalized_description) for row in result]


async def count_cards_unembeddable(session: AsyncSession, *, dedupe_keys: Collection[str] | None = None) -> int:
    """Rows with no vector that the embedding pass can't embed: no description, or a blank one.

    These are the cards waiting on (re)tagging — pending, failed or needs_repair.
    """
    stmt = select(func.count()).where(
        CardEnrichment.vector.is_(None),
        or_(CardEnrichment.normalized_description.is_(None), not_(_has_normalized_description())),
        _in_scope(CardEnrichment.dedupe_key, dedupe_keys),
    )
    return await session.scalar(stmt) or 0
