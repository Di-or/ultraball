"""The judged search (CONTEXT.md: Judged search): picks the likeliest cards, has the judge read
them, and sorts them into Exact, Partly and hidden. How it was tested: issue #170."""

import asyncio
import logging
import math
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.effects import effects_of, sentences_of
from app.catalog.models import Card
from app.clients.judge_client import JudgeClient, JudgeRequest
from app.enrichment.models import EffectSentenceVector
from app.enrichment.taxonomy import KIND_TAGS
from app.search.judged_cache import JudgedCard, get_cached_judged, make_judged_cache_key, store_judged
from app.search.models import Facets, Filters, Matched, ResultGroup
from app.search.queries import Candidate, get_candidates, get_representatives

logger = logging.getLogger(__name__)

# What the player sees. `_EXACT_FROM` is only a label: picking cards uses `_MATCH_FROM`.
_EXACT_FROM = 0.85
SHOWN_FROM = 0.2
# From this score a card counts as a match when deciding which cards to read next.
_MATCH_FROM = 0.9

_ROUND_SIZE = 30
_MAX_CARDS = 300
# For all of a search's rounds together. The slowest search in the evaluation took 2.9s.
_MAX_SECONDS = 10.0
# Fewer matches than this can't steer the search vector, nor show that the tags miss part of a search.
_MIN_MATCHES = 3
_MISS_WEIGHT = 0.5
# Shifted rounds stop after this many in a row with less than this share of cards worth showing.
MAX_WEAK_ROUNDS = 2
WEAK_BELOW_SHARE = 0.2

# With less than this share of the pool's effects embedded, judging would silently hide the others.
# A newly added set leaves far fewer than this missing until its run finishes.
_MIN_EMBEDDED_SHARE = 0.8

_ANY_CARD_TAG = "any-card-search"
# A search for one kind of card is also answered by cards that can take any card.
_TAGS_ANY_CARD_ANSWERS = frozenset(KIND_TAGS[_ANY_CARD_TAG])


@dataclass(frozen=True)
class JudgedResult:
    card: Card
    matched: Matched
    group: ResultGroup


@dataclass(frozen=True)
class JudgedPage:
    results: list[JudgedResult]
    total: int


async def run_judged_search(
    session: AsyncSession,
    judge_client: JudgeClient,
    request: JudgeRequest,
    embedded_text: str,
    query_vector: list[float],
    filters: Sequence[Filters],
    facets: Facets,
    *,
    limit: int,
    offset: int,
) -> JudgedPage | None:
    """One page of a concept search's judged results, best score first.

    Judging happens once per search: the whole list is cached, and pages are slices of it.
    `query_vector` is the vector of `embedded_text`.
    Returns `None` when the search can't be judged (the judge failed on the opening round, or the
    runner hasn't stored the effect vectors yet), so the caller can rank without it.
    """
    effect_vectors_stamp = await _effect_vectors_stamp(session)
    if effect_vectors_stamp is None:
        logger.warning("judge: no effect vectors stored; run scripts.build_catalog")
        return None

    candidates = await get_candidates(session, filters, facets)
    cache_key = make_judged_cache_key(request, embedded_text, candidates, effect_vectors_stamp)
    shown = await get_cached_judged(session, cache_key)
    if shown is None:
        effects = await _EffectPool.load(session, candidates, query_vector)
        if effects.embedded_share < _MIN_EMBEDDED_SHARE:
            logger.warning("judge: only %.0f%% of effects embedded; run scripts.build_catalog", 100 * effects.embedded_share)
            return None
        judging = _Judging(judge_client, request, candidates, effects)
        if not await judging.run():
            return None
        shown = judging.shown()
        if judging.is_complete:
            shown = await store_judged(session, cache_key, shown)

    page = shown[offset : offset + limit]
    cards = await get_representatives(session, [judged.dedupe_key for judged in page])
    tags = {candidate.dedupe_key: candidate.tags for candidate in candidates}
    results = [
        JudgedResult(
            card=cards[judged.dedupe_key],
            matched=Matched(
                tags=[tag for tag in request.tags if tag in tags[judged.dedupe_key]], semantic=judged.by_meaning
            ),
            group="exact" if judged.score >= _EXACT_FROM else "partly",
        )
        for judged in page
    ]
    return JudgedPage(results=results, total=len(shown))


async def _effect_vectors_stamp(session: AsyncSession) -> str | None:
    """Changes whenever effect vectors are added or removed; `None` when there are none."""
    count, newest = (
        await session.execute(select(func.count(), func.max(EffectSentenceVector.created_at)))
    ).one()
    return f"{count}:{newest.isoformat()}" if count else None


@dataclass(frozen=True)
class _Effect:
    dedupe_key: str
    sentences: tuple[str, ...]
    closest_sentence: str
    """The one closest to the search itself, which stands for the effect when steering."""


class _EffectPool:
    """The effects of the candidate pool, ranked by closeness to any vector.

    An effect is as close as its closest sentence, and a card as its closest effect.
    """

    def __init__(
        self, session: AsyncSession, query_vector: list[float], effects: list[_Effect], embedded_share: float
    ) -> None:
        self._session = session
        self.query_vector = query_vector
        self._effects = effects
        self.embedded_share = embedded_share
        self._vectors: dict[str, list[float]] = {}

    @classmethod
    async def load(
        cls, session: AsyncSession, candidates: Sequence[Candidate], query_vector: list[float]
    ) -> "_EffectPool":
        closeness = await _sentence_closeness(session, query_vector)
        effects = []
        total = 0
        for candidate in candidates:
            for effect in effects_of(candidate.canonical_card_text):
                total += 1
                # A sentence with no vector yet (ingested, not embedded) can't be ranked.
                sentences = tuple(s for s in sentences_of(effect) if s in closeness)
                if sentences:
                    effects.append(_Effect(candidate.dedupe_key, sentences, max(sentences, key=closeness.__getitem__)))
        return cls(session, query_vector, effects, embedded_share=len(effects) / total if total else 1.0)

    async def closest(self, vector: list[float]) -> list[_Effect]:
        """Every effect, closest to `vector` first."""
        closeness = await _sentence_closeness(self._session, vector)
        # A sentence is only missing if the runner removed it since this search began.
        return sorted(self._effects, key=lambda effect: -max(closeness.get(s, -1.0) for s in effect.sentences))

    async def closest_per_card(self, vector: list[float]) -> dict[str, _Effect]:
        """Every card with an effect, closest to `vector` first, with the effect that ranks it there."""
        ranking: dict[str, _Effect] = {}
        for effect in await self.closest(vector):
            ranking.setdefault(effect.dedupe_key, effect)
        return ranking

    async def mean_vector(self, effects: Sequence[_Effect]) -> list[float]:
        """The mean of the vectors that stand for these effects."""
        missing = {effect.closest_sentence for effect in effects} - self._vectors.keys()
        if missing:
            rows = await self._session.execute(
                select(EffectSentenceVector.sentence, EffectSentenceVector.vector).where(
                    EffectSentenceVector.sentence.in_(missing)
                )
            )
            self._vectors |= {row.sentence: list(row.vector) for row in rows}
        vectors = [self._vectors[e.closest_sentence] for e in effects if e.closest_sentence in self._vectors]
        if not vectors:
            return [0.0] * len(self.query_vector)
        return [sum(components) / len(vectors) for components in zip(*vectors, strict=True)]


async def _sentence_closeness(session: AsyncSession, vector: list[float]) -> dict[str, float]:
    """Every stored sentence's similarity to `vector`. Voyage's vectors have length 1, so the inner
    product is the cosine; an exact scan, cheap at a few thousand sentences."""
    negative_inner_product = EffectSentenceVector.vector.max_inner_product(vector)
    rows = await session.execute(select(EffectSentenceVector.sentence, negative_inner_product.label("negative")))
    return {row.sentence: -row.negative for row in rows}


class _Judging:
    """One search being judged, round by round."""

    def __init__(
        self,
        judge_client: JudgeClient,
        request: JudgeRequest,
        candidates: Sequence[Candidate],
        effects: _EffectPool,
    ) -> None:
        self._judge_client = judge_client
        self._request = request
        self._candidates = candidates
        self._texts = {candidate.dedupe_key: candidate.canonical_card_text for candidate in candidates}
        self._effects = effects
        self._scores: dict[str, float] = {}
        self._ranked_by: dict[str, _Effect] = {}
        """The effect that brought up each card read so far, for cards that have one."""
        self._by_meaning: set[str] = set()
        self._deadline = math.inf
        self.is_complete = True
        """False once a later round failed: the list is worth showing, but not keeping."""

    async def run(self) -> bool:
        """Reads every round the search needs. False if the opening round failed."""
        self._deadline = asyncio.get_running_loop().time() + _MAX_SECONDS
        if self._request.tags:
            opening = await self._tagged_opening()
            if opening:
                if not await self._read(opening):
                    return False
                if not self._tags_miss_part_of_the_search():
                    return True
        return await self._read_shifted_rounds()

    def shown(self) -> list[JudgedCard]:
        """The cards worth showing, best first; equal scores in dedupe_key order, so pages are stable."""
        shown = [
            JudgedCard(key, score, key in self._by_meaning)
            for key, score in self._scores.items()
            if score >= SHOWN_FROM
        ]
        return sorted(shown, key=lambda card: (-card.score, card.dedupe_key))

    async def _tagged_opening(self) -> list[str]:
        """The cards of the closest effects, then every card carrying a tag that answers the search."""
        effects = await self._effects.closest(self._effects.query_vector)
        close = list(dict.fromkeys(effect.dedupe_key for effect in effects[:_ROUND_SIZE]))
        self._by_meaning.update(close)
        opening = list(dict.fromkeys([*close, *self._carrying(self._request.tags), *self._carrying(self._any_card_tags())]))

        wanted = set(opening)
        for effect in effects:
            if effect.dedupe_key in wanted:
                self._ranked_by.setdefault(effect.dedupe_key, effect)
        return opening

    def _any_card_tags(self) -> list[str]:
        return [_ANY_CARD_TAG] if _TAGS_ANY_CARD_ANSWERS & set(self._request.tags) else []

    def _carrying(self, tags: Collection[str]) -> list[str]:
        return [candidate.dedupe_key for candidate in self._candidates if not candidate.tags.isdisjoint(tags)]

    def _tags_miss_part_of_the_search(self) -> bool:
        """Several clear matches carry none of the tags: a wrong tag, or "X or Y" with a tag for X only."""
        tagged = set(self._carrying([*self._request.tags, *self._any_card_tags()]))
        untagged_matches = [k for k, score in self._scores.items() if score >= _MATCH_FROM and k not in tagged]
        return len(untagged_matches) >= _MIN_MATCHES

    async def _read_shifted_rounds(self) -> bool:
        """Rounds of unread cards closest to a vector steered by the scores so far."""
        weak_rounds = 0
        while len(self._scores) < _MAX_CARDS and weak_rounds < MAX_WEAK_ROUNDS:
            ranking = await self._effects.closest_per_card(await self._steered_vector())
            unread = [key for key in ranking if key not in self._scores]
            cards = unread[: min(_ROUND_SIZE, _MAX_CARDS - len(self._scores))]
            if not cards:
                break

            is_opening = not self._scores
            if not await self._read(cards):
                self.is_complete = False
                return not is_opening
            self._by_meaning.update(cards)
            self._ranked_by |= {key: ranking[key] for key in cards}

            if not is_opening:
                share_shown = sum(self._scores[key] >= SHOWN_FROM for key in cards) / len(cards)
                weak_rounds = weak_rounds + 1 if share_shown < WEAK_BELOW_SHARE else 0
        return True

    async def _steered_vector(self) -> list[float]:
        """The search's vector, moved toward the matches and away from the misses.

        With too few matches the partial ones count too, and with too few of those it isn't moved.
        """
        matches = self._effects_scoring(lambda score: score >= _MATCH_FROM)
        if len(matches) < _MIN_MATCHES:
            matches = self._effects_scoring(lambda score: score >= SHOWN_FROM)
        if len(matches) < _MIN_MATCHES:
            return self._effects.query_vector
        misses = self._effects_scoring(lambda score: score < SHOWN_FROM)

        steered = _add(self._effects.query_vector, await self._effects.mean_vector(matches))
        if misses:
            steered = _add(steered, await self._effects.mean_vector(misses), weight=-_MISS_WEIGHT)
        length = math.hypot(*steered)
        return [component / length for component in steered] if length else self._effects.query_vector

    def _effects_scoring(self, wanted: Callable[[float], bool]) -> list[_Effect]:
        return [effect for key, effect in self._ranked_by.items() if wanted(self._scores[key])]

    async def _read(self, dedupe_keys: Sequence[str]) -> bool:
        """Has the judge score these cards. A failure, or running out of time, is logged and never raised."""
        try:
            async with asyncio.timeout_at(self._deadline):
                scores = await self._judge_client.score(self._request, [self._texts[key] for key in dedupe_keys])
            round_scores = dict(zip(dedupe_keys, scores, strict=True))
        except Exception:
            logger.exception("judge: round of %d cards failed for query=%r", len(dedupe_keys), self._request.query)
            return False
        self._scores |= round_scores
        return True


def _add(vector: Sequence[float], other: Sequence[float], *, weight: float = 1.0) -> list[float]:
    return [a + weight * b for a, b in zip(vector, other, strict=True)]
