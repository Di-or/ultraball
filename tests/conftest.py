from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.community.postgres import PostgresContainer

from app.catalog.models import Base as CatalogBase
from app.clients.embedding_client import EmbeddingClient
from app.clients.judge_client import JudgeClient
from app.clients.parse_client import ParseClient
from app.config import Settings
from app.enrichment.models import Base as EnrichmentBase
from app.main import create_app
from app.search.embedding_cache import Base as QueryEmbeddingCacheBase
from app.search.judged_cache import Base as JudgedCacheBase
from app.search.parse_cache import Base as ParseCacheBase
from tests.stubs import StubEmbeddingClient, StubJudgeClient, StubParseClient

_ALL_TABLE_NAMES = [
    table.name
    for table in (
        *CatalogBase.metadata.sorted_tables,
        *EnrichmentBase.metadata.sorted_tables,
        *ParseCacheBase.metadata.sorted_tables,
        *QueryEmbeddingCacheBase.metadata.sorted_tables,
        *JudgedCacheBase.metadata.sorted_tables,
    )
]


@pytest.fixture(scope="session")
def postgres_container() -> AsyncIterator[PostgresContainer]:
    with PostgresContainer("pgvector/pgvector:pg16", driver="asyncpg") as container:
        yield container


@pytest.fixture
def parse_client() -> ParseClient:
    """Default stub — tests that need canned parse output override this fixture."""
    return StubParseClient()


@pytest.fixture
def embedding_client() -> EmbeddingClient:
    """Default stub — tests that need canned embedding output override this fixture."""
    return StubEmbeddingClient()


@pytest.fixture
def judge_client() -> JudgeClient:
    """Default stub: always fails, so concept searches use the ranking without a judge."""
    return StubJudgeClient()


@pytest_asyncio.fixture
async def client(
    postgres_container: PostgresContainer,
    parse_client: ParseClient,
    embedding_client: EmbeddingClient,
    judge_client: JudgeClient,
) -> AsyncIterator[AsyncClient]:
    settings = Settings(database_url=postgres_container.get_connection_url())
    app = create_app(
        settings, parse_client=parse_client, embedding_client=embedding_client, judge_client=judge_client
    )

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


@pytest_asyncio.fixture
async def db_session(postgres_container: PostgresContainer) -> AsyncIterator[AsyncSession]:
    """A session against a real Postgres, with the app's tables already created."""
    settings = Settings(database_url=postgres_container.get_connection_url())
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        async with app.state.session_factory() as session:
            # The Postgres container is session-scoped, so rows from earlier tests
            # would otherwise leak in; start every test from an empty database.
            await session.execute(text(f"TRUNCATE TABLE {', '.join(_ALL_TABLE_NAMES)} RESTART IDENTITY CASCADE"))
            await session.commit()
            yield session
