from collections.abc import Collection, Iterable
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.effects import effects_of, sentences_of
from app.clients.embedding_client import MAX_DOCUMENTS_PER_REQUEST, EmbeddingClient
from app.enrichment.models import EffectSentenceVector
from app.enrichment.queries import get_corpus_texts


@dataclass(frozen=True)
class EffectVectorReport:
    """What one effect-vector pass did, in distinct sentences."""

    embedded: int
    removed: int


async def run_effect_vector_pass(
    session: AsyncSession,
    embedding_client: EmbeddingClient,
    *,
    chunk_size: int = MAX_DOCUMENTS_PER_REQUEST,
    dedupe_keys: Collection[str] | None = None,
) -> EffectVectorReport:
    """Embeds every effect sentence that has no vector yet (CONTEXT.md: Effect vectors).

    Needs only card text, so it doesn't wait for tagging. Vectors are committed `chunk_size`
    sentences at a time, so a re-run after a failure picks up the rest. `dedupe_keys`, if given,
    limits what is embedded to those card entities. Sentences no card has any more are removed.
    """
    texts = await get_corpus_texts(session)
    in_use = _sentences(texts.values())
    in_scope = in_use if dedupe_keys is None else _sentences(texts[key] for key in texts.keys() & set(dedupe_keys))

    stored = set(await session.scalars(select(EffectSentenceVector.sentence)))
    missing = sorted(in_scope - stored)
    for start in range(0, len(missing), chunk_size):
        chunk = missing[start : start + chunk_size]
        vectors = await embedding_client.embed_documents(chunk)
        rows = [{"sentence": s, "vector": vector} for s, vector in zip(chunk, vectors, strict=True)]
        await session.execute(insert(EffectSentenceVector).on_conflict_do_nothing(), rows)
        await session.commit()

    unused = stored - in_use
    if unused:
        await session.execute(delete(EffectSentenceVector).where(EffectSentenceVector.sentence.in_(unused)))
        await session.commit()

    return EffectVectorReport(embedded=len(missing), removed=len(unused))


def _sentences(card_texts: Iterable[str]) -> set[str]:
    return {sentence for text in card_texts for effect in effects_of(text) for sentence in sentences_of(effect)}
