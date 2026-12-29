import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.clients.judge_client import JUDGE_MODEL, JudgeRequest, render_shared_input
from app.search.embedding_cache import EMBED_VERSION
from app.search.parse import normalize_query
from app.search.queries import Candidate

# Bumped whenever the way cards are picked, asked about or scored changes (app.search.judged,
# app.clients.judge_client, app.catalog.effects). The model and the prompt's wording are in the key anyway.
JUDGE_VERSION = "v1"


@dataclass(frozen=True)
class JudgedCard:
    """One shown card: its score, and whether closeness of meaning brought it to the judge."""

    dedupe_key: str
    score: float
    by_meaning: bool


class Base(DeclarativeBase):
    pass


class JudgedSearchCacheEntry(Base):
    """A judged search's whole shown list, so a page change never judges again (CONTEXT.md: Judged search).

    The key covers everything the list depends on, so an entry is never wrong, only unused.
    """

    __tablename__ = "judged_search_cache"

    cache_key: Mapped[str] = mapped_column(String, primary_key=True)
    cards: Mapped[list] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def make_judged_cache_key(
    request: JudgeRequest,
    embedded_text: str,
    candidates: Sequence[Candidate],
    effect_vectors_stamp: str,
) -> str:
    """Hashes the search, the text whose vector picks the cards to read, and the data behind it: the
    candidate pool's card texts and tags, and the
    effect vectors. The filters and facets, from the text and the panel alike, count only through the
    pool they leave, so filters that mean the same share one list. The player's words
    are normalized, so retyping them in other casing is the same search."""
    shared_input = render_shared_input(
        JudgeRequest(normalize_query(request.query), normalize_query(request.meaning), request.tags)
    )
    parts = [
        JUDGE_VERSION,
        JUDGE_MODEL,
        EMBED_VERSION,
        shared_input,
        sorted(request.tags),
        normalize_query(embedded_text),
        effect_vectors_stamp,
        [(c.dedupe_key, c.canonical_card_text, sorted(c.tags)) for c in candidates],
    ]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


async def get_cached_judged(session: AsyncSession, cache_key: str) -> list[JudgedCard] | None:
    entry = await session.get(JudgedSearchCacheEntry, cache_key)
    return None if entry is None else [JudgedCard(*card) for card in entry.cards]


async def store_judged(session: AsyncSession, cache_key: str, cards: Sequence[JudgedCard]) -> list[JudgedCard]:
    """Keeps this list, and returns the one that is kept: when two identical searches finish judging
    at the same time, the first one's, so that both page through the same list."""
    rows = [[card.dedupe_key, card.score, card.by_meaning] for card in cards]
    await session.execute(
        insert(JudgedSearchCacheEntry).values(cache_key=cache_key, cards=rows).on_conflict_do_nothing()
    )
    await session.commit()
    return await get_cached_judged(session, cache_key) or list(cards)
