import json

import httpx
import pytest

from app.clients import judge_client
from app.clients.judge_client import HostedJudgeClient, JudgeRequest
from app.enrichment.taxonomy import TAG_DEFINITIONS

_REQUEST = JudgeRequest(
    query="heal my active", concept_rewritten="Heal damage from your Active Pokémon.", tags=("switch", "draw")
)
_ODDISH = "Oddish\nAttack: Tackle [Grass] 10 -\nAttack: Absorb [Grass/Colorless] 30 - Heal 10 damage from this Pokémon."
_POTION = "Potion\nHeal 30 damage from 1 of your Pokémon."
_SWITCH = "Switch\nSwitch your Active Pokémon with 1 of your Benched Pokémon."

_ANSWERS = {
    "0": {"1": 0.5, "2": 0.125, "both": 0.25, "none": 0.125},
    "2": {"1": 0.75, "2": 0.0, "both": 0.125, "none": 0.125},
}


@pytest.fixture
def sent_requests(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """Answers the hosted judge call from `_ANSWERS`, recording what was sent."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        asked = json.loads(request.content)["questions"]
        return httpx.Response(200, json={"answers": {q: {"probabilities": _ANSWERS[q]} for q in asked}})

    real_async_client = httpx.AsyncClient

    def mocked_async_client(**kwargs: object) -> httpx.AsyncClient:
        return real_async_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(judge_client.httpx, "AsyncClient", mocked_async_client)
    return requests


async def test_a_cards_score_is_its_own_chance_plus_the_chance_of_both(sent_requests: list[httpx.Request]) -> None:
    scores = await HostedJudgeClient(api_key="test-key").score(_REQUEST, [_ODDISH, _POTION])

    assert scores == [0.75, 0.375]


async def test_cards_are_asked_about_in_pairs_with_an_odd_one_out_alone(sent_requests: list[httpx.Request]) -> None:
    scores = await HostedJudgeClient(api_key="test-key").score(_REQUEST, [_ODDISH, _POTION, _SWITCH])

    [request] = sent_requests
    body = json.loads(request.content)
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/decisions"
    assert request.headers["x-goog-api-key"] == "test-key"
    assert body["model"] == "gemini-decision-2"
    criteria = {"1": "", "2": "", "both": "", "none": ""}
    assert body["questions"] == {
        "0": {
            "type": "choice",
            "criteria": criteria,
            # The costs are letters and the attack without text is gone.
            "instructions": f"1. Oddish\nAttack: Absorb [GC] 30 - Heal 10 damage from this Pokémon.\n2. {_POTION}",
        },
        "2": {"type": "choice", "criteria": criteria, "instructions": f"1. {_SWITCH}\n2. (no card)"},
    }
    assert scores == [0.75, 0.375, 0.875]


async def test_the_judge_reads_the_search_its_meaning_and_the_parsed_tags_rules(
    sent_requests: list[httpx.Request],
) -> None:
    await HostedJudgeClient(api_key="test-key").score(_REQUEST, [_POTION])

    shared = json.loads(sent_requests[0].content)["input"]
    assert (
        "follow it over your own reading:\n"
        f"- draw: {TAG_DEFINITIONS['draw']}\n- switch: {TAG_DEFINITIONS['switch']}\n\n"
        "The player's search: heal my active\n"
        "What it means, in card wording: Heal damage from your Active Pokémon.\n\n"
        "If the player asks for two things together"
    ) in shared
    assert shared.endswith("M Metal, C Colorless.")


async def test_a_search_without_tags_has_no_rules(sent_requests: list[httpx.Request]) -> None:
    await HostedJudgeClient(api_key="test-key").score(JudgeRequest("q", "c", ()), [_POTION])

    assert "own reading:\n- (none)\n\n" in json.loads(sent_requests[0].content)["input"]
