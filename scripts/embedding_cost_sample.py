"""Embed the 72-card trial's descriptions once, to measure what the full run's embedding pass costs.

    uv run python -m scripts.embedding_cost_sample

Reads the 68 `normalized_description`s that the trial (#119) recorded in
`research/trial-run-raw.json`. These are the same kind of text the full run embeds, one per
card entity. They go to Voyage in one request, with the model and settings the embedding pass
uses. Voyage bills by token, so the script prints the token count Voyage reports for the
request. Compare that with the cost on the Voyage dashboard, then scale it to the full run.

It sends one request (a few thousand tokens) and needs VOYAGE_API_KEY. It writes nothing to
the database and stores no vectors.
"""

import io
import json
import sys
from pathlib import Path

import httpx

from app.clients.embedding_client import (
    _VOYAGE_API_URL,
    _VOYAGE_DOCUMENT_MODEL,
    EMBEDDING_DIM,
)
from app.config import Settings

_TRIAL_RAW = Path(__file__).resolve().parent.parent / "research" / "trial-run-raw.json"

# The card entity count the trial used for its full-run estimate (research/trial-run.md, "Cost").
_FULL_RUN_CARD_ENTITIES = 3_163


def _sample_descriptions() -> list[str]:
    """One description per card entity: printings that share a card entity share a description."""
    printings = json.loads(_TRIAL_RAW.read_text(encoding="utf-8"))["check"]["printings"]
    by_entity = {p["dedupe_key"]: p["normalized_description"] for p in printings if p.get("normalized_description")}
    return list(by_entity.values())


def main() -> None:
    settings = Settings()
    if not settings.voyage_api_key:
        raise SystemExit("VOYAGE_API_KEY is not set")

    texts = _sample_descriptions()
    response = httpx.post(
        _VOYAGE_API_URL,
        headers={"Authorization": f"Bearer {settings.voyage_api_key}"},
        json={"input": texts, "model": _VOYAGE_DOCUMENT_MODEL, "input_type": "document", "output_dimension": EMBEDDING_DIM},
        timeout=60,
    )
    response.raise_for_status()
    body = response.json()
    tokens = body["usage"]["total_tokens"]
    tokens_per_card = tokens / len(texts)

    print(f"Model:            {body['model']} (input_type=document, {EMBEDDING_DIM} dims)")
    print(f"Texts embedded:   {len(texts)} card entities in 1 request ({len(body['data'])} vectors back)")
    print(f"Tokens billed:    {tokens:,}")
    print(f"Tokens per card:  {tokens_per_card:,.1f}")
    print(
        f"Full run:         about {_FULL_RUN_CARD_ENTITIES:,} card entities x {tokens_per_card:,.1f}"
        f" = about {round(_FULL_RUN_CARD_ENTITIES * tokens_per_card):,} tokens"
    )


if __name__ == "__main__":
    # Card names use non-ASCII (é); Windows consoles default to a legacy code page.
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    main()
