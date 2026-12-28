import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.models import Card
from app.clients.embedding_client import EMBEDDING_DIM
from app.enrichment.effect_vectors import run_effect_vector_pass
from app.enrichment.models import EffectSentenceVector
from tests.factories import make_card
from tests.stubs import StubEmbeddingClient

_HEAL = "Heal 30 damage from 1 of your Pokémon."
_SEARCH = "Search your deck for a Pokémon."
_SHUFFLE = "Then, shuffle your deck."


class _RecordingEmbeddingClient(StubEmbeddingClient):
    """Records every document sent, and fails on request number `fail_on_call`, if given."""

    def __init__(self, *, fail_on_call: int | None = None) -> None:
        super().__init__()
        self.documents: list[str] = []
        self._calls = 0
        self._fail_on_call = fail_on_call

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self._calls += 1
        if self._calls == self._fail_on_call:
            raise RuntimeError("hosted embedding model unavailable")
        self.documents += texts
        return await super().embed_documents(texts)


async def _seed(session: AsyncSession, **text_by_key: str) -> None:
    session.add_all(
        make_card(id=f"sv1-{key}", dedupe_key=key, canonical_card_text=text) for key, text in text_by_key.items()
    )
    await session.commit()


async def _stored(session: AsyncSession) -> set[str]:
    return set(await session.scalars(select(EffectSentenceVector.sentence)))


async def test_each_distinct_sentence_is_embedded_once(db_session: AsyncSession) -> None:
    await _seed(
        db_session,
        potion=f"Potion\n{_HEAL}",
        nurse=f"Nurse\nAbility: Care - {_HEAL}",
        ball=f"Ball\n{_SEARCH} {_SHUFFLE}",
        vanilla="Diglett\nAttack: Mud-Slap [Fighting] 10 -",
    )
    client = _RecordingEmbeddingClient()

    report = await run_effect_vector_pass(db_session, client)

    assert sorted(client.documents) == sorted([_HEAL, _SEARCH, _SHUFFLE])
    assert await _stored(db_session) == {_HEAL, _SEARCH, _SHUFFLE}
    assert report.embedded == 3
    vector = await db_session.scalar(select(EffectSentenceVector.vector).limit(1))
    assert vector is not None and len(vector) == EMBEDDING_DIM


async def test_a_re_run_embeds_only_new_sentences_and_removes_unused_ones(db_session: AsyncSession) -> None:
    await _seed(db_session, potion=f"Potion\n{_HEAL}", ball=f"Ball\n{_SEARCH}")
    await run_effect_vector_pass(db_session, StubEmbeddingClient())

    unchanged = _RecordingEmbeddingClient()
    report = await run_effect_vector_pass(db_session, unchanged)
    assert (unchanged.documents, report.embedded, report.removed) == ([], 0, 0)

    await db_session.execute(delete(Card).where(Card.dedupe_key == "potion"))
    await _seed(db_session, shuffler=f"Shuffler\n{_SHUFFLE}")
    changed = _RecordingEmbeddingClient()
    report = await run_effect_vector_pass(db_session, changed)

    assert changed.documents == [_SHUFFLE]
    assert (report.embedded, report.removed) == (1, 1)
    assert await _stored(db_session) == {_SEARCH, _SHUFFLE}


async def test_a_run_that_fails_part_way_keeps_what_it_embedded(db_session: AsyncSession) -> None:
    await _seed(db_session, potion=f"Potion\n{_HEAL}", ball=f"Ball\n{_SEARCH}")
    with pytest.raises(RuntimeError):
        await run_effect_vector_pass(db_session, _RecordingEmbeddingClient(fail_on_call=2), chunk_size=1)

    resumed = _RecordingEmbeddingClient()
    await run_effect_vector_pass(db_session, resumed, chunk_size=1)

    assert len(resumed.documents) == 1
    assert await _stored(db_session) == {_HEAL, _SEARCH}


async def test_a_limited_run_embeds_only_those_entities_and_keeps_the_rest(db_session: AsyncSession) -> None:
    await _seed(db_session, potion=f"Potion\n{_HEAL}", ball=f"Ball\n{_SEARCH}", shuffler=f"Shuffler\n{_SHUFFLE}")
    await run_effect_vector_pass(db_session, StubEmbeddingClient(), dedupe_keys={"potion"})
    assert await _stored(db_session) == {_HEAL}

    await run_effect_vector_pass(db_session, StubEmbeddingClient(), dedupe_keys={"ball"})

    assert await _stored(db_session) == {_HEAL, _SEARCH}
