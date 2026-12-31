from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from app.catalog.effects import trim_card_text
from app.clients.open_http_client import OpenHttpClient
from app.enrichment.taxonomy import TAG_DEFINITIONS

_GEMINI_DECISIONS_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
JUDGE_MODEL = "gemini-decision-2"
# The slowest of the evaluation's requests took 2.3s; past this, the fallback ranking is the better answer.
_TIMEOUT_SECONDS = 6.0

_NO_CARD = "(no card)"

# Word for word as tested for issue #170. Changing it, the question or
# `trim_card_text` means bumping JUDGE_VERSION (app.search.judged_cache).
_SHARED_INPUT = """\
You judge search results for a Pokémon TCG deckbuilder. The player typed a search describing what a card should do. \
Each question is one whole card. Decide how well it does what the player asked.
Judge by the effect, not by shared words. Mind whose cards are affected (yours or the opponent's) and which zone \
(deck, hand, discard pile, Bench, Active).
'Energy' on its own means any Energy card, Basic or Special. Only a search that says Basic Energy or Special Energy \
is limited to that kind.
This app reads some searches by fixed rules. When a rule below covers the search, follow it over your own reading:
{rules}

The player's search: {query}
What it means, in card wording: {meaning}

If the player asks for two things together ("X and also Y"), a card must do both. A card that does only one of them \
is "no". If they ask for either one ("X or Y"), doing one of them is "exact".

Each question is the text of two cards, 1 and 2. Say which of them do what the player searched for: 1, 2, both or \
none. A card with a different target, zone or player doesn't. A card that does it only partly, or with a condition, \
still counts.
Letters in square brackets are an attack's Energy cost: G Grass, R Fire, W Water, L Lightning, P Psychic, F Fighting, \
D Darkness, M Metal, C Colorless."""


@dataclass(frozen=True)
class JudgeRequest:
    """The search the judge scores cards against."""

    query: str
    meaning: str
    """What the search means, in card wording where the parse could give it."""
    tags: tuple[str, ...]


class JudgeClient(ABC):
    """Seam between the request path and the hosted model that reads cards for a search."""

    @abstractmethod
    async def score(self, request: JudgeRequest, card_texts: Sequence[str]) -> list[float]:
        """How likely each card is to do what the search asks (0 to 1), in the order given.

        `card_texts` are canonical card texts. One call is one round of judging.
        """

    async def aclose(self) -> None:
        """Closes any open connections. The app calls it when it stops."""


class HostedJudgeClient(JudgeClient):
    """Calls Gemini Decision 2, two cards per question, in one request."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._http = OpenHttpClient(timeout_seconds=_TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def score(self, request: JudgeRequest, card_texts: Sequence[str]) -> list[float]:
        response = await self._http.post(
            _GEMINI_DECISIONS_URL,
            headers={"x-goog-api-key": self._api_key},
            json={
                "model": JUDGE_MODEL,
                "input": render_shared_input(request),
                "questions": _pair_questions(card_texts),
            },
        )

        answers = response.json()["answers"]
        scores = []
        for index in range(len(card_texts)):
            position_in_pair = index % 2
            chances = answers[str(index - position_in_pair)]["probabilities"]
            scores.append(chances["both"] + chances[("1", "2")[position_in_pair]])
        return scores


def render_shared_input(request: JudgeRequest) -> str:
    """The instructions every question in a request shares."""
    rules = "\n".join(f"- {tag}: {TAG_DEFINITIONS[tag]}" for tag in sorted(request.tags) if tag in TAG_DEFINITIONS)
    return _SHARED_INPUT.format(
        rules=rules or "- (none)", query=request.query, meaning=request.meaning
    )


def _pair_questions(card_texts: Sequence[str]) -> dict[str, dict]:
    """One question per two cards, keyed by the index of its first card."""
    texts = [trim_card_text(text) for text in card_texts]
    if len(texts) % 2:
        texts.append(_NO_CARD)
    return {
        str(first): {
            "type": "choice",
            "criteria": {"1": "", "2": "", "both": "", "none": ""},
            "instructions": f"1. {texts[first]}\n2. {texts[first + 1]}",
        }
        for first in range(0, len(texts), 2)
    }
