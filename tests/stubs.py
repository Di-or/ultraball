from collections.abc import Mapping, Sequence

from app.catalog.set_models import CatalogSet
from app.clients.catalog_client import CatalogClient, SetSnapshot
from app.clients.embedding_client import EMBEDDING_DIM, EmbeddingClient
from app.clients.enrichment_client import EnrichmentClient, EnrichmentRequest, EnrichmentResult
from app.clients.judge_client import JudgeClient, JudgeRequest
from app.clients.parse_client import ParseClient, ParseResult
from app.enrichment import status


class StubParseClient(ParseClient):
    """Returns a canned ParseResult instead of calling the hosted model."""

    def __init__(self, canned: ParseResult | None = None) -> None:
        self._canned = canned or ParseResult()

    async def parse(self, query: str, sets: Sequence[CatalogSet]) -> ParseResult:
        return self._canned


class StubEmbeddingClient(EmbeddingClient):
    """Returns deterministic canned vectors instead of calling the hosted model.

    Rejects an empty text the way the hosted provider does, so a test fails on the same
    input production would.
    """

    def __init__(self, dim: int = EMBEDDING_DIM) -> None:
        self._dim = dim

    async def embed_query(self, text: str) -> list[float]:
        return [0.0] * self._dim

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if any(not text for text in texts):
            raise ValueError("embedding input must be a non-empty string")
        return [[0.0] * self._dim for _ in texts]


class StubCatalogClient(CatalogClient):
    """Returns a canned SetSnapshot instead of crawling TCGdex."""

    def __init__(self, snapshots: dict[str, SetSnapshot]) -> None:
        self._snapshots = snapshots

    async def fetch_set(self, set_id: str) -> SetSnapshot:
        return self._snapshots[set_id]


class StubEnrichmentClient(EnrichmentClient):
    """Returns canned per-dedupe_key results instead of calling the hosted Batch model.

    Each `submit_batch` call is assigned a sequential id ("batch-1", "batch-2", ...).
    `poll_batch` reports `pending`/`failed` only for batch ids the test names in
    `pending_batch_ids`/`failed_batch_ids`, so a test can simulate an in-flight or
    broken batch and later "complete" it by omitting the id on a fresh stub.
    """

    def __init__(
        self,
        results_by_dedupe_key: dict[str, EnrichmentResult],
        *,
        pending_batch_ids: set[str] | None = None,
        failed_batch_ids: set[str] | None = None,
    ) -> None:
        self._results_by_dedupe_key = results_by_dedupe_key
        self._pending_batch_ids = pending_batch_ids or set()
        self._failed_batch_ids = failed_batch_ids or set()
        self._batches: dict[str, list[str]] = {}
        self._next_id = 1

    async def submit_batch(self, requests: list[EnrichmentRequest]) -> str:
        batch_id = f"batch-{self._next_id}"
        self._next_id += 1
        self._batches[batch_id] = [request.dedupe_key for request in requests]
        return batch_id

    async def poll_batch(self, batch_id: str) -> str:
        if batch_id in self._pending_batch_ids:
            return status.PENDING
        if batch_id in self._failed_batch_ids:
            return status.FAILED
        return status.COMPLETED

    async def fetch_results(self, batch_id: str, dedupe_keys: list[str]) -> list[EnrichmentResult]:
        # A dedupe_key with no canned result stands in for a request that never got an answer.
        return [
            self._results_by_dedupe_key[dedupe_key]
            for dedupe_key in self._batches[batch_id]
            if dedupe_key in self._results_by_dedupe_key
        ]


class StubJudgeClient(JudgeClient):
    """Scores cards by name from `scores` (0 for the rest) instead of calling the hosted model.

    With no `scores` it fails every call, so a search falls back to the ranking without a judge.
    `fail_on_round` fails that round only (1 is a search's opening round). `rounds` records the
    card names of every round asked for.
    """

    def __init__(self, scores: Mapping[str, float] | None = None, *, fail_on_round: int | None = None) -> None:
        self._scores = scores
        self._fail_on_round = fail_on_round
        self.rounds: list[list[str]] = []
        self.requests: list[JudgeRequest] = []

    async def score(self, request: JudgeRequest, card_texts: Sequence[str]) -> list[float]:
        names = [text.split("\n")[0] for text in card_texts]
        self.rounds.append(names)
        self.requests.append(request)
        if self._scores is None or len(self.rounds) == self._fail_on_round:
            raise RuntimeError("hosted judge unavailable")
        return [self._scores.get(name, 0.0) for name in names]
