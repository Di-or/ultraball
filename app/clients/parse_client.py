import json
import logging
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.catalog.card_types import CARD_TYPES
from app.catalog.set_models import CatalogSet, render_set_lines
from app.clients.open_http_client import OpenHttpClient
from app.enrichment.taxonomy import FUNCTIONAL_TAGS, render_tag_glossary, render_two_tag_rules

logger = logging.getLogger(__name__)

_OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
_PARSE_MODEL = "gpt-6-luna"
# Sent explicitly: gpt-6-luna defaults to `medium`. `low` was the most accurate configuration the
# parse eval measured (#94); `none` was faster but got hard queries wrong on every run.
_PARSE_REASONING_EFFORT = "low"
# Fast mode: about 0.8s quicker per parse, at twice the price (#185). "default" turns it off.
_PARSE_SERVICE_TIER = "fast"
# A slow hosted call must fail fast enough for the caller to still degrade gracefully
# (CONTEXT.md / mvp-spec §9.5). Raised from the spec's ~3-4s cutoff to 6s because GPT-6 Luna
# at low effort finishes only 90-93% of calls within 4s, but 98-100% within 6s (#94).
_TIMEOUT_SECONDS = 6.0

_RANGE_SCHEMA = {
    "type": "object",
    "properties": {
        "gte": {"type": ["integer", "null"]},
        "lte": {"type": ["integer", "null"]},
    },
    "required": ["gte", "lte"],
    "additionalProperties": False,
}

_ATTACK_SCHEMA = {
    "type": "object",
    "properties": {"cost": _RANGE_SCHEMA, "damage": _RANGE_SCHEMA},
    "required": ["cost", "damage"],
    "additionalProperties": False,
}

_FILTERS_SCHEMA = {
    "type": "object",
    "properties": {
        "format": {"type": ["string", "null"], "enum": ["standard", None]},
        "category": {"type": ["string", "null"], "enum": ["Pokemon", "Trainer", "Energy", None]},
        "sub_category": {
            "type": ["array", "null"],
            "items": {"type": "string", "enum": ["ex", "mega", "ace-spec"]},
        },
        # Free text came back as "Dark" or "Steel", which match no stored card (#172).
        "types": {"type": ["array", "null"], "items": {"type": "string", "enum": list(CARD_TYPES)}},
        "hp": _RANGE_SCHEMA,
        "retreat": _RANGE_SCHEMA,
        "attack": _ATTACK_SCHEMA,
        "stage": {"type": ["string", "null"], "enum": ["Basic", "Stage 1", "Stage 2", None]},
        "trainer_type": {
            "type": ["string", "null"],
            "enum": ["Item", "Supporter", "Stadium", "Tool", None],
        },
        # No "Basic": Basic Energy is never searchable (CONTEXT.md: Basic-Energy tray).
        "energy_type": {"type": ["string", "null"], "enum": ["Special", None]},
        # `set_id` is added per set list by `build_parse_json_schema`.
    },
    "required": [
        "format",
        "category",
        "sub_category",
        "types",
        "hp",
        "retreat",
        "attack",
        "stage",
        "trainer_type",
        "energy_type",
        "set_id",
    ],
    "additionalProperties": False,
}


def build_parse_json_schema(sets: Sequence[CatalogSet]) -> dict:
    """The strict response schema, with `set_id` limited to the listed set ids (or null)."""
    set_ids = sorted(s.id for s in sets)
    filters = {
        **_FILTERS_SCHEMA,
        "properties": {
            **_FILTERS_SCHEMA["properties"],
            "set_id": {"type": ["string", "null"], "enum": [*set_ids, None]},
        },
    }
    return {
        "type": "object",
        "properties": {
            "filters": filters,
            "concept": {"type": "string"},
            "concept_rewritten": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string", "enum": sorted(FUNCTIONAL_TAGS)}},
        },
        "required": ["filters", "concept", "concept_rewritten", "tags"],
        "additionalProperties": False,
    }


_TAG_GLOSSARY = (
    "Functional tags (what a card does). The enrichment pass tags cards with these same "
    "definitions, so pick a tag only when the query asks for that effect as defined here:\n"
    + render_tag_glossary()
    + "\n\n"
    + render_two_tag_rules()
)

_INSTRUCTIONS = """You split a Pokémon TCG search query into a hard filter zone and a soft \
concept, and return exactly one JSON object matching the given schema.

`filters` is closed and positive-only: fill only fields the query states explicitly (leave the \
rest null), never infer or negate. Numeric fields (hp, retreat, attack.cost, \
attack.damage) are inclusive \
{gte, lte} ranges. "Under" and "over" exclude the number: "under 90 HP" is hp.lte=89, "over \
200 HP" is hp.gte=201. "Or less", "or more", "at most" and "at least" include it: "3 retreat or \
less" is retreat.lte=3, "at least 2 retreat" is retreat.gte=2. The same holds for every \
numeric field. Fill a numeric field only when the query states a number or describes the card's \
printed stat ("0 retreat", "no retreat cost", "free retreat Pokémon"); phrasing about \
doing something ("retreat for free", "switch out") is an \
effect, so it goes to `concept` and `tags`, never to a numeric filter. If the query does not name \
a format, leave format null (the caller defaults it to Standard).

`attack` describes one attack: `cost` is how much Energy it costs, `damage` how much damage it \
does, and one attack has to match both. "An attack for 3 energy or less that does at least 150" is \
attack.cost.lte=3 and attack.damage.gte=150, with an empty concept.

If the query names a set — by its name, its PTCGL code or its id — fill `set_id` with that \
set's id from the list above (e.g. "Twilight Masquerade", "TWM" and "sv06" all mean \
set_id="sv06"). Never fill `set_id` with a value that isn't a listed id.

Never encode the same words in both `filters` and `concept`: each part of the query lands in \
exactly one of the two.

`concept` is the residual natural-language intent not captured by filters, verbatim in spirit \
(empty string if the query is filters-only). `concept_rewritten` restates that concept in \
mechanical, card-text register (e.g. "energy accel" -> "attach extra Energy from your hand or \
deck beyond the one-per-turn attachment"), for embedding — never invent an effect the query \
didn't ask for. `tags` lists any of the functional tags above that the concept clearly matches \
(empty array if none clearly match).

Further rules:
- Fill `category` only when the query says what kind of card it wants ("grass pokemon with an \
ability", "tools that boost damage"). A Pokémon or Energy the effect acts on ("shuffle my \
pokemon back into the deck", "power up my pokemon", "the opponent's pokemon", "move energy \
between my pokemon", "search my deck for a pokemon") is not the card's category, so leave `category` null.
- The same holds for a card kind named as what the effect searches for, recovers or fetches, \
however it is worded: "find a supporter from my deck", "get a supporter out of my deck", "put an \
item from my discard into my hand". The kind is the card taken, not the card returned, so it \
goes to `tags` (`trainer-search`, `trainer-recovery`, ...) and leaves `category`, \
`trainer_type`, `sub_category` and `energy_type` null.
- Fill `attack.damage` only for how much damage an attack itself does. Damage that is healed ("heal \
60 damage"), added ("attacks do 20 more damage") or reduced ("takes 50 less damage"), damage \
counters, and damage done to the Bench or to the Pokémon itself ("40 damage to a benched pokemon", \
"does 70 damage to itself") are effects, so they go to `concept` and `tags`.
- Hitting the opponent's Pokémon: a plain Bench query is `bench-reach` ("attack the bench", \
"snipe"); hitting several or all of their Pokémon is `multi-target` ("spread", "hit everything \
they have"), plus `bench-reach` when the Bench is among them; naming damage counters adds \
`counter-placement`.
- Tag only effects the query describes. If it names a goal without describing any effect \
("good against big attackers", "tool that beats Charizard"), don't guess a mechanism the card \
might use: leave `tags` empty and let `concept` carry it. A query that does describe the effect \
still gets its tag ("hurt them back when they hit me" describes punishing the attacker, \
`retaliation`; "nothing can damage it next turn" describes damage being prevented, \
`damage-prevention`).
- Whose side an effect falls on: a limit or cost that a card's own attack or Ability puts on the \
card itself ("has to sit out a turn once it hits", "stuck in the Active Spot after it swings") is \
that card's own drawback. Don't use a tag defined as limiting the opponent for it, and don't turn \
it into an effect on the opponent in `concept_rewritten`. When the query asks to do something \
harmful without saying to whom ("stop attacks", "strip Energy"), it is meant for the opponent, and \
gets the tag for that."""


def build_system_prompt(sets: Sequence[CatalogSet]) -> str:
    """The parse system prompt: tag glossary, then the catalog's set list, then the instructions.

    The glossary and set list lead because they only change on a taxonomy bump or a
    restart after ingest, so they stay inside the hosted model's cached prompt prefix.
    """
    set_list = (
        "Sets in the catalog, one per line as `id — PTCGL code — name`. `set_id` takes the id:\n"
        + (render_set_lines(sets) or "(none)")
    )
    return _TAG_GLOSSARY + "\n\n" + set_list + "\n\n" + _INSTRUCTIONS


@dataclass(frozen=True)
class ParseResult:
    """The parse object: a query split into a hard filter zone and a soft concept."""

    filters: dict = field(default_factory=dict)
    concept: str = ""
    concept_rewritten: str = ""
    tags: list[str] = field(default_factory=list)


class ParseClient(ABC):
    """Seam between the request path and the hosted parse/rewrite model."""

    @abstractmethod
    async def parse(self, query: str, sets: Sequence[CatalogSet]) -> ParseResult:
        """Parses `query`, resolving a named set against `sets` (the catalog's set list)."""

    async def aclose(self) -> None:
        """Closes any open connections. The app calls it when it stops."""


def _drop_nulls(obj: dict) -> dict:
    """Strips strict-JSON-mode's required-but-unset `null`s back to "absent", at every level."""
    return {
        key: _drop_nulls(value) if isinstance(value, dict) else value
        for key, value in obj.items()
        if value is not None
    }


class HostedParseClient(ParseClient):
    """Calls the hosted parse/rewrite model (GPT-6 Luna at low effort, strict JSON)."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._http = OpenHttpClient(timeout_seconds=_TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def parse(self, query: str, sets: Sequence[CatalogSet]) -> ParseResult:
        response = await self._http.post(
            _OPENAI_CHAT_URL,
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": _PARSE_MODEL,
                "reasoning_effort": _PARSE_REASONING_EFFORT,
                "service_tier": _PARSE_SERVICE_TIER,
                "messages": [
                    {"role": "system", "content": build_system_prompt(sets)},
                    {"role": "user", "content": query},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "parse_object",
                        "strict": True,
                        "schema": build_parse_json_schema(sets),
                    },
                },
            },
        )

        payload = response.json()
        served_tier = payload.get("service_tier")
        if served_tier == "default" and _PARSE_SERVICE_TIER != "default":
            logger.warning("parse: asked for the %r service tier, served at %r", _PARSE_SERVICE_TIER, served_tier)
        parsed = json.loads(payload["choices"][0]["message"]["content"])

        return ParseResult(
            filters=_drop_nulls(parsed["filters"]),
            concept=parsed["concept"],
            concept_rewritten=parsed["concept_rewritten"],
            tags=parsed["tags"],
        )
