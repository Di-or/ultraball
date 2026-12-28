from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import ARRAY, DateTime, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.clients.embedding_client import EMBEDDING_DIM


class Base(DeclarativeBase):
    pass


class CardEnrichment(Base):
    """Per-unique-text enrichment state, keyed by dedupe_key (CONTEXT.md: card_enrichment).

    Separate from `cards` because enrichment runs once per unique text while
    `cards` is once per printing — genuine reprints share one row here.
    """

    __tablename__ = "card_enrichment"

    dedupe_key: Mapped[str] = mapped_column(String, primary_key=True)

    normalized_description: Mapped[str | None] = mapped_column(String)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    suggested_new_tag: Mapped[str | None] = mapped_column(String)
    rationale: Mapped[str | None] = mapped_column(String)
    vector: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))

    taxonomy_version: Mapped[str] = mapped_column(String, index=True)
    prompt_version: Mapped[str] = mapped_column(String, index=True)

    status: Mapped[str] = mapped_column(String, index=True)
    batch_id: Mapped[str | None] = mapped_column(String, index=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class EffectSentenceVector(Base):
    """One distinct sentence of the catalog's effects, embedded (CONTEXT.md: Effect vectors).

    Which cards a sentence belongs to isn't stored: `app.catalog.effects` works it out from the
    card's text, the same way for the runner and for search. Vectors carry no model stamp, so
    changing the document model means emptying this table first.
    """

    __tablename__ = "effect_sentence_vector"

    sentence: Mapped[str] = mapped_column(String, primary_key=True)
    vector: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
