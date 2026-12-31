from abc import ABC, abstractmethod
from collections.abc import Iterator

from app.clients.open_http_client import OpenHttpClient

EMBEDDING_DIM = 1024
_VOYAGE_API_URL = "https://api.voyageai.com/v1/embeddings"
_VOYAGE_DOCUMENT_MODEL = "voyage-4-large"
_VOYAGE_QUERY_MODEL = "voyage-4"
# Voyage caps one request at this many texts; the embedding pass commits in chunks of this size.
MAX_DOCUMENTS_PER_REQUEST = 1000
_VOYAGE_MAX_TOKENS_PER_REQUEST = {_VOYAGE_DOCUMENT_MODEL: 120_000, _VOYAGE_QUERY_MODEL: 320_000}
# Covers what Voyage may add to each text: the `input_type` instruction and special tokens.
_VOYAGE_TOKENS_ADDED_PER_TEXT = 16
_TIMEOUT_SECONDS = 5.0


class EmbeddingClient(ABC):
    """Seam between the request/enrichment paths and the hosted embedding model.

    Query and document embeddings are kept as separate methods because retrieval-tuned
    embedding models (the Voyage voyage-4 series) apply different instructions per side
    of the query/passage asymmetry, and because the two sides may use different models.
    """

    @abstractmethod
    async def embed_query(self, text: str) -> list[float]: ...

    @abstractmethod
    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def aclose(self) -> None:
        """Closes any open connections. The app calls it when it stops."""


class HostedEmbeddingClient(EmbeddingClient):
    """Calls Voyage: documents with `voyage-4-large`, queries with `voyage-4`, both 1024-dim.

    Query and document embeddings use different `input_type` values on the same
    endpoint — the mechanism behind the query/passage asymmetry (CONTEXT.md).

    Mixing models is valid because the voyage-4 series share one embedding space, so a
    `voyage-4-large` card vector compares directly with a `voyage-4` query vector.
    Documents are embedded offline, where the larger model's latency doesn't matter;
    queries run while the user waits. Stored document vectors carry no model stamp, so
    changing the document model after real ingest needs the vectors cleared first.
    """

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._http = OpenHttpClient(timeout_seconds=_TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def embed_query(self, text: str) -> list[float]:
        [vector] = await self._embed([text], model=_VOYAGE_QUERY_MODEL, input_type="query")
        return vector

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, model=_VOYAGE_DOCUMENT_MODEL, input_type="document")

    async def _embed(self, texts: list[str], *, model: str, input_type: str) -> list[list[float]]:
        """Embeds `texts` in order, split into requests Voyage will accept."""
        vectors: list[list[float]] = []
        for chunk in _chunks_within_limits(texts, max_tokens=_VOYAGE_MAX_TOKENS_PER_REQUEST[model]):
            response = await self._http.post(
                _VOYAGE_API_URL,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"input": chunk, "model": model, "input_type": input_type, "output_dimension": EMBEDDING_DIM},
            )
            vectors.extend(item["embedding"] for item in response.json()["data"])

        return vectors


def _chunks_within_limits(texts: list[str], *, max_tokens: int) -> Iterator[list[str]]:
    """Packs `texts`, in order, into runs under Voyage's per-request text and token caps.

    Voyage publishes no tokenizer we depend on, so a text's token count is estimated as
    its UTF-8 byte length plus a fixed allowance for what Voyage adds to each text. A
    tokenizer never makes more than one token per byte, so the estimate errs high. A
    single text over the budget still goes alone, since Voyage truncates each input to
    the model's context length.
    """
    chunk: list[str] = []
    chunk_estimated_tokens = 0
    for text in texts:
        text_estimated_tokens = len(text.encode()) + _VOYAGE_TOKENS_ADDED_PER_TEXT
        if chunk and (len(chunk) == MAX_DOCUMENTS_PER_REQUEST or chunk_estimated_tokens + text_estimated_tokens > max_tokens):
            yield chunk
            chunk, chunk_estimated_tokens = [], 0
        chunk.append(text)
        chunk_estimated_tokens += text_estimated_tokens
    if chunk:
        yield chunk
