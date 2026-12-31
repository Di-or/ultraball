from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.deck_models import (
    DeckImportEntry,
    DeckImportRequest,
    DeckImportResponse,
    DeckValidateRequest,
    DeckValidateResponse,
)
from app.catalog.deck_validation import DeckLine, UnresolvedEntry, validate_deck
from app.catalog.detail_models import CardDetail
from app.catalog.energy_models import EnergyBasic, EnergyBasicsResponse
from app.catalog.models import Card
from app.catalog.ptcgl_import import DeckImportError, resolve_ptcgl_import
from app.catalog.queries import (
    get_basic_energy_palette,
    get_cards_by_ids,
    get_printings,
    get_printings_by_entity,
    get_rarities,
    get_set_list,
    get_sets,
)
from app.catalog.set_models import SetSummary
from app.clients.embedding_client import EmbeddingClient, HostedEmbeddingClient
from app.clients.judge_client import HostedJudgeClient, JudgeClient, JudgeRequest
from app.clients.parse_client import HostedParseClient, ParseClient
from app.config import Settings
from app.db import make_engine, make_session_factory
from app.enrichment import status as enrichment_status
from app.enrichment.models import CardEnrichment
from app.schema import create_schema
from app.search.gate import resolve_search_gate
from app.search.judged import run_judged_search
from app.search.models import Matched, ResultGroup, SearchRequest, SearchResponse, SearchResult
from app.search.queries import (
    any_card_fits,
    any_card_has_tags,
    get_shown_printings,
    get_matched_attacks,
    run_rrf_search,
    run_search,
    run_semantic_search,
    run_tag_match_search,
)


def create_app(
    settings: Settings | None = None,
    *,
    parse_client: ParseClient | None = None,
    embedding_client: EmbeddingClient | None = None,
    judge_client: JudgeClient | None = None,
) -> FastAPI:
    settings = settings or Settings()
    parse_client = parse_client or HostedParseClient(api_key=settings.openai_api_key or "")
    embedding_client = embedding_client or HostedEmbeddingClient(api_key=settings.voyage_api_key or "")
    judge_client = judge_client or HostedJudgeClient(api_key=settings.gemini_api_key or "")
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await create_schema(engine)
        # Loaded once: a set ingested while the app runs only reaches the parse prompt, schema
        # and cache key after a restart (issue #90 — no live reload).
        async with session_factory() as session:
            app.state.set_list = await get_set_list(session)
        yield
        for hosted_client in (parse_client, embedding_client, judge_client):
            await hosted_client.aclose()
        await engine.dispose()

    app = FastAPI(title="Ultraball", lifespan=lifespan)
    app.state.session_factory = session_factory

    async def get_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    @app.get("/health")
    async def health(session: AsyncSession = Depends(get_session)) -> dict:
        await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.post("/search")
    async def search(
        request: SearchRequest, session: AsyncSession = Depends(get_session)
    ) -> SearchResponse:
        gate = await resolve_search_gate(
            session,
            parse_client,
            embedding_client,
            request.query,
            request.filters_off,
            request.filters,
            app.state.set_list,
        )

        # A search with a concept is ranked by the judge; without one, or if it can't be judged, by
        # the routes below it (CONTEXT.md: Judged search).
        judged = None
        if gate.concept_rewritten and gate.query_vector is not None:
            judged = await run_judged_search(
                session,
                judge_client,
                JudgeRequest(gate.judge_query, gate.judge_meaning, tuple(gate.tags)),
                gate.concept_rewritten,
                gate.query_vector,
                gate.filters,
                request.facets,
                limit=request.limit,
                offset=request.offset,
            )

        page: list[tuple[Card, Matched | None]]
        groups: dict[str, ResultGroup] = {}
        if judged is not None:
            total = judged.total
            page = [(result.card, result.matched) for result in judged.results]
            groups = {result.card.dedupe_key: result.group for result in judged.results}
        elif gate.tags and gate.query_vector is not None:
            ranked, total = await run_rrf_search(
                session,
                gate.filters,
                request.facets,
                gate.tags,
                gate.query_vector,
                limit=request.limit,
                offset=request.offset,
            )
            page = [
                (card, Matched(tags=matched_tags, semantic=matched_semantic))
                for card, matched_tags, matched_semantic in ranked
            ]
        elif gate.tags:
            ranked, total = await run_tag_match_search(
                session,
                gate.filters,
                request.facets,
                gate.tags,
                limit=request.limit,
                offset=request.offset,
            )
            page = [(card, Matched(tags=matched_tags)) for card, matched_tags in ranked]
        elif gate.query_vector is not None:
            cards, total = await run_semantic_search(
                session,
                gate.filters,
                request.facets,
                gate.query_vector,
                limit=request.limit,
                offset=request.offset,
            )
            page = [(card, Matched(semantic=True)) for card in cards]
        else:
            cards, total = await run_search(
                session,
                gate.filters,
                request.facets,
                limit=request.limit,
                offset=request.offset,
                name_contains=gate.name_contains,
            )
            page = [(card, None) for card in cards]

        # The searches above rank card entities, by their representative; a result shows the printing
        # that matched. Picked here, so a cached judged list follows the filters too (issue #182).
        shown = await get_shown_printings(
            session, [card.dedupe_key for card, _ in page], gate.filters, request.facets
        )
        page = [(shown[card.dedupe_key], matched) for card, matched in page]

        printings = await get_printings_by_entity(session, {card.dedupe_key for card, _ in page})
        matched_attacks = await get_matched_attacks(session, [card.id for card, _ in page], gate.filters)
        results = [
            SearchResult.from_card(
                card,
                printings=printings[card.dedupe_key],
                matched=matched,
                group=groups.get(card.dedupe_key),
                matched_attacks=matched_attacks.get(card.id, ()),
            )
            for card, matched in page
        ]

        fits_filters = total > 0 or await any_card_fits(session, gate.filters, request.facets)
        return SearchResponse(
            results=results,
            total=total,
            limit=request.limit,
            offset=request.offset,
            text_filters=gate.text_filters,
            parse_failed=gate.parse_failed,
            any_card_fits_filters=fits_filters,
            any_card_has_tags=(
                fits_filters
                or not request.facets.tags
                or await any_card_has_tags(session, request.facets.tags)
            ),
        )

    @app.get("/cards/{printing_id}")
    async def card_detail(
        printing_id: str,
        matched_tags: list[str] | None = Query(default=None),
        matched_semantic: bool = Query(default=False),
        session: AsyncSession = Depends(get_session),
    ) -> CardDetail:
        # Addressed by printing id, not dedupe_key: most real keys contain `/` (attack costs
        # like `[fire/fire]`), which no URL path segment survives (issue #121).
        printing = await session.get(Card, printing_id)
        if printing is None:
            raise HTTPException(status_code=404, detail="card not found")
        printings = await get_printings(session, printing.dedupe_key)
        card = printings[0]  # representative first (CONTEXT.md: Representative printing)

        enrichment = await session.get(CardEnrichment, card.dedupe_key)
        tags = enrichment.tags if enrichment and enrichment.status == enrichment_status.COMPLETED else []

        matched = (
            Matched(tags=matched_tags or [], semantic=matched_semantic)
            if matched_tags or matched_semantic
            else None
        )

        return CardDetail.from_card(card, tags=tags, printings=printings, matched=matched)

    @app.post("/decks/validate")
    async def validate_deck_endpoint(
        request: DeckValidateRequest, session: AsyncSession = Depends(get_session)
    ) -> DeckValidateResponse:
        printing_ids = [entry.printing_id for entry in request.entries]
        cards_by_id = {card.id: card for card in await get_cards_by_ids(session, printing_ids)}

        lines: list[DeckLine] = []
        unresolved: list[UnresolvedEntry] = []
        for entry in request.entries:
            card = cards_by_id.get(entry.printing_id)
            if card is None:
                unresolved.append(UnresolvedEntry(printing_id=entry.printing_id, count=entry.count))
            else:
                lines.append(DeckLine(card=card, count=entry.count))

        report = validate_deck(lines, unresolved=unresolved)
        return DeckValidateResponse.from_report(report)

    @app.post("/decks/import")
    async def import_deck_endpoint(
        request: DeckImportRequest, session: AsyncSession = Depends(get_session)
    ) -> DeckImportResponse:
        try:
            lines = await resolve_ptcgl_import(session, request.text)
        except DeckImportError as error:
            raise HTTPException(
                status_code=422,
                detail={"message": "some lines did not resolve to a catalog printing", "lines": error.unresolved_lines},
            ) from error
        # A deck tile borrows same-text art when its printing has none (issue #149).
        printings = await get_printings_by_entity(session, {line.card.dedupe_key for line in lines})
        return DeckImportResponse(
            entries=[DeckImportEntry.from_line(line, printings[line.card.dedupe_key]) for line in lines]
        )

    @app.get("/energy/basics")
    async def energy_basics_endpoint(session: AsyncSession = Depends(get_session)) -> EnergyBasicsResponse:
        palette = await get_basic_energy_palette(session)
        return EnergyBasicsResponse(palette=[EnergyBasic.from_card(card) for card in palette])

    @app.get("/sets")
    async def sets_endpoint(session: AsyncSession = Depends(get_session)) -> list[SetSummary]:
        return await get_sets(session)

    @app.get("/rarities")
    async def rarities_endpoint(session: AsyncSession = Depends(get_session)) -> list[str]:
        return await get_rarities(session)

    return app


app = create_app()
