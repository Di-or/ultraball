from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, and_, case, exists, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.catalog.attacks import AttackColumns
from app.catalog.corpus import corpus_clause
from app.catalog.keyword_text import FIELD_END, as_field, keyword_words
from app.catalog.models import Card
from app.catalog.representative import representative_order
from app.enrichment import status
from app.enrichment.models import CardEnrichment
from app.enrichment.queries import has_version_stamp
from app.enrichment.taxonomy import KIND_TAGS
from app.search.models import AttackFilter, Facets, Filters, IntRange, MatchedAttack

# Tag-match pool cap (CONTEXT.md: Tag-match path / Candidate pool).
_TAG_MATCH_POOL_CAP = 200
_TAG_MATCHABLE_STATUSES = (status.COMPLETED, status.NEEDS_REPAIR)

# Semantic pool cap (CONTEXT.md: Candidate pool) — exact/flat cosine scan, no ANN index.
_SEMANTIC_POOL_CAP = 200

# RRF merge constant (CONTEXT.md: RRF merge) — score = Σ 1/(60 + rank).
_RRF_K = 60


def _representative_printings():
    """One row per `dedupe_key`: its representative printing (CONTEXT.md: Representative printing)."""
    return (
        select(Card)
        .distinct(Card.dedupe_key)
        .order_by(Card.dedupe_key, *representative_order(Card))
        .cte("representative_printing")
    )


def _range_predicate(column: ColumnElement, rng: IntRange) -> ColumnElement:
    conditions = []
    if rng.gte is not None:
        conditions.append(column >= rng.gte)
    if rng.lte is not None:
        conditions.append(column <= rng.lte)
    return and_(*conditions) if conditions else true()


def _attack_limits(filters: Sequence[Filters]) -> list[AttackFilter]:
    return [each.attack for each in filters if each.attack is not None and each.attack.has_bounds]


def _attack_matches(attacks: AttackColumns, limits: Sequence[AttackFilter]) -> ColumnElement:
    """Every attack limit, from the text and the panel together, on one attack."""
    return and_(
        true(),
        *(
            _range_predicate(value, rng)
            for limit in limits
            for value, rng in ((attacks.cost, limit.cost), (attacks.damage, limit.damage))
            if rng is not None
        ),
    )


def _attack_predicate(rep: type[Card], limits: Sequence[AttackFilter]) -> ColumnElement:
    """Some single attack matches every limit."""
    attacks = AttackColumns(rep)
    return exists(select(1).select_from(attacks.rows).where(_attack_matches(attacks, limits)))


def _build_predicates(rep: type[Card], filters: Sequence[Filters], facets: Facets) -> list[ColumnElement]:
    """The candidate pool (CONTEXT.md: Candidate pool): a card has to match every one of `filters`
    (the text's and the panel's) and the facets. `rep` answers for the card's text; the filters
    about a printing can be met by any printing of the card."""
    predicates: list[ColumnElement] = [
        # Basic Energy (in the tray) and textless printings (no card entity) never reach search.
        corpus_clause(rep),
    ]
    for each in filters:
        predicates += _filter_predicates(rep, each)
    # Across all of `filters` at once: one attack has to match every limit.
    if limits := _attack_limits(filters):
        predicates.append(_attack_predicate(rep, limits))

    if printing_predicates := _printing_predicates(filters, facets):
        predicates.append(rep.dedupe_key.in_(select(Card.dedupe_key).where(*printing_predicates)))
    predicates += _has_words(rep.keyword_text, _typed_words(facets))
    if facets.tags:
        predicates.append(_carries_tags(rep, facets.tags))

    return predicates


def _carries_tags(rep: type[Card], tags: Sequence[str]) -> ColumnElement:
    """The card carries every one of `tags`. One that takes any card counts for each kind of card."""
    # Its own alias: some callers already join `card_enrichment`.
    enrichment = aliased(CardEnrichment)
    answers = ([tag, *(any_card for any_card, kinds in KIND_TAGS.items() if tag in kinds)] for tag in tags)
    return exists(
        select(1).where(
            enrichment.dedupe_key == rep.dedupe_key,
            enrichment.status.in_(_TAG_MATCHABLE_STATUSES),
            *(enrichment.tags.op("&&")(answer) for answer in answers),
        )
    )


def _printing_predicates(filters: Sequence[Filters], facets: Facets) -> list[ColumnElement]:
    """Everything `filters` and `facets` ask of a printing (a `Card` row), for one printing to match
    in full. Empty when they ask nothing of it."""
    predicates: list[ColumnElement] = []
    for each in filters:
        if each.format == "standard":
            predicates.append(Card.is_standard_legal.is_(True))
        if each.set_id is not None:
            predicates.append(Card.set_id == each.set_id)
    if facets.regulation_mark:
        predicates.append(Card.regulation_mark.in_(facets.regulation_mark))
    if facets.rarity:
        predicates.append(Card.rarity.in_(facets.rarity))
    return predicates


def _typed_words(facets: Facets) -> list[str]:
    return keyword_words(facets.keyword or "")


def _has_words(keyword_text: ColumnElement, words: Sequence[str]) -> list[ColumnElement]:
    """Each word starts a word of this text."""
    return [keyword_text.contains(as_field([word]), autoescape=True) for word in words]


def _keyword_order(rep: type[Card], words: list[str]) -> ColumnElement:
    """The closest keyword matches first (CONTEXT.md: Keyword search). `words` isn't empty."""
    name = func.split_part(rep.keyword_text, FIELD_END, 1)
    typed = as_field(words)
    return case(
        (name == typed, 0),
        (and_(*_has_words(name, words)), 1),
        (rep.keyword_text.contains(typed, autoescape=True), 2),
        else_=3,
    )


def _filter_predicates(rep: type[Card], filters: Filters) -> list[ColumnElement]:
    """The filters on the card's text, except the attack limits. Fields conjoin (AND); a
    multi-valued field disjoins (OR/overlap) within itself."""
    predicates: list[ColumnElement] = []

    if filters.category is not None:
        predicates.append(rep.category == filters.category)
    if filters.stage is not None:
        predicates.append(rep.stage == filters.stage)
    if filters.trainer_type is not None:
        predicates.append(rep.trainer_type == filters.trainer_type)
    if filters.energy_type is not None:
        predicates.append(rep.energy_type == filters.energy_type)
    if filters.types:
        predicates.append(rep.types.op("&&")(filters.types))
    if filters.sub_category:
        predicates.append(rep.sub_category.op("&&")(filters.sub_category))
    if filters.hp is not None:
        predicates.append(_range_predicate(rep.hp, filters.hp))
    if filters.retreat is not None:
        predicates.append(_range_predicate(rep.retreat, filters.retreat))

    return predicates


async def run_search(
    session: AsyncSession,
    filters: Sequence[Filters],
    facets: Facets,
    *,
    limit: int,
    offset: int,
    name_contains: str | None = None,
) -> tuple[list[Card], int]:
    """The gated candidate pool (CONTEXT.md: Candidate pool), name-sorted (Faceted mode),
    with the closest matches of a keyword first.

    `name_contains` is set only on a degraded parse (CONTEXT.md: Parse object) — a plain
    substring match on `name`, layered onto the gate rather than replacing it.
    No concept/tags ranking here — this is the plain conventional gate; the
    semantic/tag-match ranking paths (#23/#24/#25) rank *within* this same pool.
    """
    rep = aliased(Card, _representative_printings())
    predicates = _build_predicates(rep, filters, facets)
    if name_contains:
        predicates.append(rep.name.ilike(f"%{name_contains}%"))

    gated = select(rep).where(*predicates)

    total = await session.scalar(select(func.count()).select_from(gated.subquery()))

    words = _typed_words(facets)
    closest_first = [_keyword_order(rep, words)] if words else []
    paged = gated.order_by(*closest_first, rep.name.asc(), rep.dedupe_key.asc()).limit(limit).offset(offset)
    results = list(await session.scalars(paged))

    return results, total or 0


async def any_card_fits(session: AsyncSession, filters: Sequence[Filters], facets: Facets) -> bool:
    """Whether the candidate pool holds any card at all."""
    rep = aliased(Card, _representative_printings())
    return bool(await session.scalar(select(exists(select(1).where(*_build_predicates(rep, filters, facets))))))


async def any_card_has_tags(session: AsyncSession, tags: Sequence[str]) -> bool:
    """Whether any searchable card carries all of `tags`, Standard-legal or not."""
    return await any_card_fits(session, [Filters(format=None)], Facets(tags=list(tags)))


async def get_matched_attacks(
    session: AsyncSession, printing_ids: Collection[str], filters: Sequence[Filters]
) -> dict[str, list[MatchedAttack]]:
    """The attacks of these printings that match every attack limit, in printed order, by printing id.

    Empty when there is no limit: then no attack was asked for.
    """
    limits = _attack_limits(filters)
    if not limits or not printing_ids:
        return {}
    attacks = AttackColumns(Card)
    rows = await session.execute(
        select(
            Card.id,
            attacks.name.label("name"),
            attacks.cost.label("cost"),
            attacks.printed_damage.label("damage"),
        )
        .select_from(Card)
        .join(attacks.rows, true())
        .where(Card.id.in_(printing_ids), _attack_matches(attacks, limits))
        .order_by(Card.id, attacks.position)
    )
    matched: dict[str, list[MatchedAttack]] = {}
    for row in rows:
        matched.setdefault(row.id, []).append(MatchedAttack(name=row.name, cost=row.cost, damage=row.damage))
    return matched


@dataclass(frozen=True)
class Candidate:
    """A card entity in the candidate pool, as the judge's rounds pick it: its text and its tags."""

    dedupe_key: str
    canonical_card_text: str
    tags: frozenset[str]


async def get_candidates(session: AsyncSession, filters: Sequence[Filters], facets: Facets) -> list[Candidate]:
    """The whole candidate pool, name-sorted. Tags count under the same statuses as tag-match."""
    rep = aliased(Card, _representative_printings())
    rows = await session.execute(
        select(rep.dedupe_key, rep.canonical_card_text, CardEnrichment.tags)
        .outerjoin(
            CardEnrichment,
            and_(
                CardEnrichment.dedupe_key == rep.dedupe_key, CardEnrichment.status.in_(_TAG_MATCHABLE_STATUSES)
            ),
        )
        .where(*_build_predicates(rep, filters, facets))
        .order_by(rep.name, rep.dedupe_key)
    )
    return [Candidate(row.dedupe_key, row.canonical_card_text, frozenset(row.tags or ())) for row in rows]


async def get_shown_printings(
    session: AsyncSession, dedupe_keys: Collection[str], filters: Sequence[Filters], facets: Facets
) -> dict[str, Card]:
    """The printing a result shows for each of these card entities in the candidate pool, by
    dedupe_key: the best one that matches every filter about a printing. With no such filter, that
    is the representative."""
    matching = (
        select(Card)
        .distinct(Card.dedupe_key)
        .where(Card.dedupe_key.in_(dedupe_keys), *_printing_predicates(filters, facets))
        .order_by(Card.dedupe_key, *representative_order(Card))
    )
    return {card.dedupe_key: card for card in await session.scalars(matching)}


async def get_representatives(session: AsyncSession, dedupe_keys: Collection[str]) -> dict[str, Card]:
    """The representative printing of each of these card entities, by dedupe_key."""
    rep = aliased(Card, _representative_printings())
    return {card.dedupe_key: card for card in await session.scalars(select(rep).where(rep.dedupe_key.in_(dedupe_keys)))}


def _tag_overlap_count(tags_col: ColumnElement, query_tags: list[str]) -> ColumnElement:
    """Query-tag overlap count: any-of, require ≥ 1 — not Jaccard, which would
    penalize richly-tagged staples (CONTEXT.md: Tag-match path)."""
    unnested = func.unnest(tags_col).table_valued("tag").render_derived()
    return (
        select(func.count()).select_from(unnested).where(unnested.c.tag.in_(query_tags)).scalar_subquery()
    )


def _tag_match_order(overlap: ColumnElement, release_date: ColumnElement, dedupe_key: ColumnElement):
    """Tag-match list order: overlap desc, then release-date desc, then `dedupe_key`
    for a fully deterministic page. The release date only orders the list; equal-overlap
    cards share one `rank` (see `_tag_ranked_pool`)."""
    return overlap.desc(), release_date.desc(), dedupe_key.asc()


def _tag_ranked_pool(rep: type[Card], predicates: list[ColumnElement], tags: list[str]):
    """The tag-match path's ranked pool (CONTEXT.md: Tag-match path), capped and
    ranked so it can be paginated on its own or fed into `run_rrf_search`.

    `rank` is shared by every card with the same overlap: the tags can't tell them
    apart, so in the RRF merge their order comes from meaning alone (trial 5: the
    newest card with a tag was ranked first by release date).

    Only rows whose tags have been through the post-validator are ranked:
    `COMPLETED`, and `NEEDS_REPAIR`, which keeps only its in-taxonomy tags so one
    bad answer doesn't hide a card while it waits for repair. A `pending`/`failed`
    row's tags aren't trustworthy match provenance yet (CONTEXT.md: card_enrichment).
    """
    overlap = _tag_overlap_count(CardEnrichment.tags, tags)
    scored = (
        select(rep, CardEnrichment.tags.label("enrichment_tags"), overlap.label("overlap"))
        .join(CardEnrichment, CardEnrichment.dedupe_key == rep.dedupe_key)
        .where(*predicates, CardEnrichment.status.in_(_TAG_MATCHABLE_STATUSES))
    ).subquery()

    order = _tag_match_order(scored.c.overlap, scored.c.release_date, scored.c.dedupe_key)
    rank = func.rank().over(order_by=scored.c.overlap.desc())
    return (
        select(scored, rank.label("rank"))
        .where(scored.c.overlap >= 1)
        .order_by(*order)
        .limit(_TAG_MATCH_POOL_CAP)
        .cte("tag_ranked_pool")
    )


async def run_tag_match_search(
    session: AsyncSession,
    filters: Sequence[Filters],
    facets: Facets,
    tags: list[str],
    *,
    limit: int,
    offset: int,
) -> tuple[list[tuple[Card, list[str]]], int]:
    """The tag-match retrieval path (CONTEXT.md: Tag-match path).

    Ranks the same gated pool `run_search` would return by query-tag overlap
    count (any-of, require ≥ 1). Equal-overlap cards share rank, broken by
    release-date desc. The ranked pool is capped at `_TAG_MATCH_POOL_CAP`
    before pagination. Each result carries the subset of `tags` the card's
    enrichment row actually has (CONTEXT.md: Matched signals).
    """
    rep = aliased(Card, _representative_printings())
    predicates = _build_predicates(rep, filters, facets)

    ranked = _tag_ranked_pool(rep, predicates, tags)
    pool_card = aliased(Card, ranked)

    total = await session.scalar(select(func.count()).select_from(ranked))

    paged = (
        select(pool_card, ranked.c.enrichment_tags)
        .order_by(*_tag_match_order(ranked.c.overlap, pool_card.release_date, pool_card.dedupe_key))
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(paged)).all()

    query_rank = {tag: index for index, tag in enumerate(tags)}
    results = [
        (card, sorted((t for t in tags if t in enrichment_tags), key=query_rank.__getitem__))
        for card, enrichment_tags in rows
    ]

    return results, total or 0


def _semantic_ranked_pool(rep: type[Card], predicates: list[ColumnElement], query_vector: list[float]):
    """The semantic path's ranked pool (CONTEXT.md: Semantic search), capped and
    row-numbered so it can be paginated on its own or fed into `run_rrf_search`.

    Only `COMPLETED` rows with a vector under the current version stamp are
    ranked (CONTEXT.md: Enrichment identity): a vector from an older stamp, or
    one left on a row still awaiting its new description, embeds text that
    re-tagging replaces. An exact/flat cosine scan (`<=>`, no ANN index),
    cheap at this corpus size.
    """
    distance = CardEnrichment.vector.cosine_distance(query_vector)
    scored = (
        select(rep, distance.label("distance"))
        .join(CardEnrichment, CardEnrichment.dedupe_key == rep.dedupe_key)
        .where(
            *predicates,
            CardEnrichment.vector.is_not(None),
            CardEnrichment.status == status.COMPLETED,
            has_version_stamp(),
        )
    ).subquery()

    order = (scored.c.distance.asc(), scored.c.dedupe_key.asc())
    rank = func.row_number().over(order_by=order)
    return (
        select(scored, rank.label("rank"))
        .order_by(*order)
        .limit(_SEMANTIC_POOL_CAP)
        .cte("semantic_ranked_pool")
    )


async def run_semantic_search(
    session: AsyncSession,
    filters: Sequence[Filters],
    facets: Facets,
    query_vector: list[float],
    *,
    limit: int,
    offset: int,
) -> tuple[list[Card], int]:
    """The semantic retrieval path (CONTEXT.md: Semantic search).

    Ranks the same gated pool `run_search` would return by cosine distance
    (`<=>`) between `query_vector` and each card's `card_enrichment.vector` —
    an exact/flat scan (no ANN index), cheap at this corpus size. Only rows
    with a current-version vector are ranked; the ranked pool is capped at
    `_SEMANTIC_POOL_CAP` before pagination.
    """
    rep = aliased(Card, _representative_printings())
    predicates = _build_predicates(rep, filters, facets)

    ranked = _semantic_ranked_pool(rep, predicates, query_vector)
    pool_card = aliased(Card, ranked)

    total = await session.scalar(select(func.count()).select_from(ranked))

    paged = (
        select(pool_card)
        .order_by(ranked.c.distance.asc(), pool_card.dedupe_key.asc())
        .limit(limit)
        .offset(offset)
    )
    results = list(await session.scalars(paged))

    return results, total or 0


async def run_rrf_search(
    session: AsyncSession,
    filters: Sequence[Filters],
    facets: Facets,
    tags: list[str],
    query_vector: list[float],
    *,
    limit: int,
    offset: int,
) -> tuple[list[tuple[Card, list[str], bool]], int]:
    """The RRF-merge path (CONTEXT.md: RRF merge), a fallback ranking — routed when both the
    tag-match and semantic paths have something to rank (full routing table:
    both→RRF · concept-only→cosine · tags-only→overlap · neither→faceted).

    Cards are ordered first by how many query tags they carry, so a card with
    every query tag outranks one with some, and a card with some outranks one
    with none (trial 5: two one-tag cards beat a two-tag card on meaning).
    Within each group, equal-weight Reciprocal Rank Fusion
    (`score = Σ 1/(60 + rank)`) over each path's already-capped ranked pool
    (CONTEXT.md: Candidate pool) — rank position only, no cross-path score
    normalization. A group shares one tag rank, so within it the semantic rank
    decides. Ties are broken by cosine distance ascending — a tag-only card
    carries no distance, so it tie-breaks after any semantic-ranked card at the
    same score — then `dedupe_key`. `total`
    is the ranked-union size, since fusion happens over both pools together
    rather than within one SQL query.
    """
    rep = aliased(Card, _representative_printings())
    predicates = _build_predicates(rep, filters, facets)

    tag_pool = _tag_ranked_pool(rep, predicates, tags)
    tag_rows = (
        await session.execute(
            select(tag_pool.c.dedupe_key, tag_pool.c.enrichment_tags, tag_pool.c.overlap, tag_pool.c.rank)
        )
    ).all()

    sem_pool = _semantic_ranked_pool(rep, predicates, query_vector)
    sem_rows = (
        await session.execute(select(sem_pool.c.dedupe_key, sem_pool.c.distance, sem_pool.c.rank))
    ).all()

    tag_rank = {row.dedupe_key: row.rank for row in tag_rows}
    tag_overlap = {row.dedupe_key: row.overlap for row in tag_rows}
    tag_enrichment_tags = {row.dedupe_key: row.enrichment_tags for row in tag_rows}
    sem_rank = {row.dedupe_key: row.rank for row in sem_rows}
    sem_distance = {row.dedupe_key: row.distance for row in sem_rows}

    def _rrf_score(dedupe_key: str) -> float:
        contribution = 0.0
        if dedupe_key in tag_rank:
            contribution += 1 / (_RRF_K + tag_rank[dedupe_key])
        if dedupe_key in sem_rank:
            contribution += 1 / (_RRF_K + sem_rank[dedupe_key])
        return contribution

    dedupe_keys = tag_rank.keys() | sem_rank.keys()
    ordered = sorted(
        dedupe_keys,
        key=lambda dedupe_key: (
            -tag_overlap.get(dedupe_key, 0),
            -_rrf_score(dedupe_key),
            sem_distance.get(dedupe_key, float("inf")),
            dedupe_key,
        ),
    )

    total = len(ordered)
    page_keys = ordered[offset : offset + limit]
    if not page_keys:
        return [], total

    cards_by_key = await get_representatives(session, page_keys)

    query_rank = {tag: index for index, tag in enumerate(tags)}
    results = [
        (
            cards_by_key[dedupe_key],
            sorted(
                (t for t in tags if t in tag_enrichment_tags.get(dedupe_key, [])),
                key=query_rank.__getitem__,
            ),
            dedupe_key in sem_rank,
        )
        for dedupe_key in page_keys
    ]

    return results, total
