import logging
import re
from collections.abc import Collection, Sequence
from typing import Any

from pydantic import ValidationError

from app.enrichment.taxonomy import KIND_TAGS
from app.search.models import Filters, TextFilterField

logger = logging.getLogger(__name__)

# Bumped whenever the filters schema or the parse prompt changes (a new enum value, a new
# field, new tag definitions) — invalidates the lexical parse cache without an explicit
# flush (CONTEXT.md: Parse cache).
PARSE_VERSION = "v20"


def normalize_query(query: str) -> str:
    """Lowercase, whitespace-collapsed form used as the parse-cache key basis."""
    return " ".join(query.strip().lower().split())


# A search with one of these words does mean "any card". English only: in another language it is widened.
_ASKS_FOR_ANY_CARD = re.compile(r"\b(any|anything|whatever|whichever|every|specific|exact)\b", re.IGNORECASE)


def add_kind_tags(query: str, tags: Sequence[str]) -> list[str]:
    """The parsed tags, plus every one-kind tag when the player named no kind of card.

    The parse reads "items that recover stuff from my discard" as `any-card-recovery` alone, which
    misses the cards that take one kind. This is code because parse-prompt wordings that did the
    same broke unrelated searches (#172).
    """
    widened = list(tags)
    if _ASKS_FOR_ANY_CARD.search(query):
        return widened
    for any_card_tag, kind_tags in KIND_TAGS.items():
        if any_card_tag in tags and not set(kind_tags) & set(tags):
            widened += kind_tags
    return widened


def without_filters(filters: Filters, off: Collection[TextFilterField]) -> Filters:
    """`filters` with the fields in `off` unset."""
    kept = filters.model_copy(deep=True)
    for field in off:
        name, _, part = field.partition(".")
        if not part:
            setattr(kept, name, None)
        elif kept.attack is not None:
            setattr(kept.attack, part, None)
    return kept


def enforce_filters(raw_filters: dict[str, Any]) -> Filters:
    """The filters the text states (CONTEXT.md: Search label), dropping (and logging) any field
    that fails validation. A text that names no format states none: Standard is then up to the
    Filter panel.

    Validated one field at a time against the `Filters` model itself, so the
    model's own enums/ranges are the single source of truth and one bad value
    from the parse model never sinks the whole query (CONTEXT.md: Parse object —
    "drop the offending filter and log it, never fail the query").
    """
    valid: dict[str, Any] = {}
    for name, value in raw_filters.items():
        if name not in Filters.model_fields:
            logger.warning("parse: dropping unknown filter field %r", name)
            continue
        try:
            Filters.model_validate({name: value})
        except ValidationError:
            logger.warning("parse: dropping invalid filter %s=%r", name, value)
            continue
        valid[name] = value

    return Filters(**{"format": None, **valid})
