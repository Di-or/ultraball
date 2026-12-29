from sqlalchemy import bindparam, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.catalog.keyword_text import keyword_text_of_stored_card
from app.catalog.models import Base as CatalogBase
from app.catalog.models import Card
from app.enrichment.models import Base as EnrichmentBase
from app.search.embedding_cache import Base as QueryEmbeddingCacheBase
from app.search.judged_cache import Base as JudgedCacheBase
from app.search.parse_cache import Base as ParseCacheBase


async def create_schema(engine: AsyncEngine) -> None:
    """Creates any missing table or column the app needs. Safe to run on every start."""
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(CatalogBase.metadata.create_all)
        # `create_all` never adds a column to an existing table; backfill `set_name` (issue #90)
        # on a database from before it. Re-running ingest (or the seed script) fills real names.
        await conn.execute(text("ALTER TABLE cards ADD COLUMN IF NOT EXISTS set_name VARCHAR NOT NULL DEFAULT ''"))
        # Likewise `is_textless` (issue #113): re-running ingest marks the textless printings.
        await conn.execute(
            text("ALTER TABLE cards ADD COLUMN IF NOT EXISTS is_textless BOOLEAN NOT NULL DEFAULT false")
        )
        # `keyword_text` (issue #173) is filled here, from what `cards` already holds.
        await conn.execute(text("ALTER TABLE cards ADD COLUMN IF NOT EXISTS keyword_text VARCHAR NOT NULL DEFAULT ''"))
        await _fill_keyword_text(conn)
        await conn.run_sync(EnrichmentBase.metadata.create_all)
        await conn.run_sync(ParseCacheBase.metadata.create_all)
        await conn.run_sync(QueryEmbeddingCacheBase.metadata.create_all)
        await conn.run_sync(JudgedCacheBase.metadata.create_all)


async def _fill_keyword_text(conn: AsyncConnection) -> None:
    """Writes the missing keyword texts. Does nothing once every card has one."""
    unfilled = await conn.execute(
        select(Card.id, Card.name, Card.abilities, Card.attacks, Card.canonical_card_text).where(Card.keyword_text == "")
    )
    filled = [
        {
            "card_id": card.id,
            "filled_text": keyword_text_of_stored_card(
                name=card.name,
                abilities=card.abilities,
                attacks=card.attacks,
                canonical_card_text=card.canonical_card_text,
            ),
        }
        for card in unfilled
    ]
    if filled:
        cards = Card.__table__
        await conn.execute(
            update(cards).where(cards.c.id == bindparam("card_id")).values(keyword_text=bindparam("filled_text")), filled
        )
