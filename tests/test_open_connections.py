"""The hosted models' connections stay open between calls, and are closed with the app (#185)."""

import json
from collections import defaultdict

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.community.postgres import PostgresContainer

from app.clients.embedding_client import EMBEDDING_DIM
from app.config import Settings
from app.enrichment.models import EffectSentenceVector
from app.main import create_app
from tests.factories import make_card, make_enrichment

_OPENAI = "api.openai.com"
_VOYAGE = "api.voyageai.com"
_GEMINI = "generativelanguage.googleapis.com"
_VECTOR = [1.0, *([0.0] * (EMBEDDING_DIM - 1))]
_NO_RANGE = {"gte": None, "lte": None}


def _answer(request: httpx.Request) -> httpx.Response:
    """Answers as each service would; the judge finds that every card does what was asked."""
    body = json.loads(request.content)
    if request.url.host == _OPENAI:
        parse = {
            "filters": {"hp": _NO_RANGE, "retreat": _NO_RANGE, "attack": {"cost": _NO_RANGE, "damage": _NO_RANGE}},
            "concept": body["messages"][-1]["content"],
            "concept_rewritten": body["messages"][-1]["content"],
            "tags": [],
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(parse)}}]})
    if request.url.host == _VOYAGE:
        return httpx.Response(200, json={"data": [{"embedding": _VECTOR} for _ in body["input"]]})
    everything_fits = {"probabilities": {"1": 0.0, "2": 0.0, "both": 1.0, "none": 0.0}}
    return httpx.Response(200, json={"answers": {question: everything_fits for question in body["questions"]}})


class _HostedServices:
    """Stands in for the three services, recording the HTTP client behind every request."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.clients_by_request: dict[str, list[httpx.AsyncClient]] = defaultdict(list)
        self.timeouts: dict[str, dict] = {}
        real_async_client = httpx.AsyncClient

        def recorded_client(**kwargs: object) -> httpx.AsyncClient:
            def handler(request: httpx.Request) -> httpx.Response:
                self.clients_by_request[request.url.host].append(client)
                self.timeouts[request.url.host] = request.extensions["timeout"]
                return _answer(request)

            client = real_async_client(transport=httpx.MockTransport(handler), **kwargs)
            return client

        monkeypatch.setattr(httpx, "AsyncClient", recorded_client)


async def test_searches_share_one_http_client_per_service_until_the_app_stops(
    monkeypatch: pytest.MonkeyPatch, postgres_container: PostgresContainer, db_session: AsyncSession
) -> None:
    for i in range(70):  # the judge reads 30 a round, so three rounds
        sentence = f"This is the whole effect of card {i}."
        db_session.add_all([
            make_card(id=f"sv1-{i}", dedupe_key=f"card{i}", name=f"card{i}", canonical_card_text=f"card{i}\n{sentence}"),
            make_enrichment(dedupe_key=f"card{i}", tags=[]),
            EffectSentenceVector(sentence=sentence, vector=_VECTOR),
        ])
    await db_session.commit()
    services = _HostedServices(monkeypatch)
    app = create_app(Settings(database_url=postgres_container.get_connection_url()))

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for query in ("draw cards", "heal damage"):
                response = await client.post("/search", json={"query": query})
                assert response.json()["total"] == 70
        used = services.clients_by_request
        assert {host: len(clients) for host, clients in used.items()} == {_OPENAI: 2, _VOYAGE: 2, _GEMINI: 6}
        assert {host: len(set(clients)) for host, clients in used.items()} == {_OPENAI: 1, _VOYAGE: 1, _GEMINI: 1}
        assert not any(clients[0].is_closed for clients in used.values())

    assert all(clients[0].is_closed for clients in used.values())
    assert {host: set(timeout.values()) for host, timeout in services.timeouts.items()} == {
        _OPENAI: {6.0},
        _VOYAGE: {5.0},
        _GEMINI: {6.0},
    }
