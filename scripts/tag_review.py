"""Write the owner-review page: every card entity with the tags it got, or that it got none.

    uv run python -m scripts.tag_review
    uv run python -m scripts.tag_review --out ../tag-review.html

Reads DATABASE_URL (the local Postgres by default), writes one self-contained HTML page
(default `tag-review.html`, git-ignored) and prints the summary the run write-up quotes:
counts per status, per tag (and "No tags"), per review priority, and `suggested_new_tag`
counts. Run it after `scripts.build_catalog`, and again after any re-tag (issue #168).

The page lists every card entity: its printings, image, the canonical card text the model was
given, its tags (or a "No tags" marker), rationale, suggestion, status and stamp. It filters,
groups by tag, shows each tag's definition in the current taxonomy (`TAG_DEFINITIONS`), and lets the owner mark
each card Correct / Wrong / Unsure with a note, then export the marks as JSON or CSV. Marks are
keyed by `review_id(dedupe_key)`, so they carry over to a regenerated page. Published as a
claude.ai artifact, marks are kept in the artifact's database (`db` capability, collection
`marks`); opened as a local file, in the browser's localStorage. Card images load from TCGdex
when the page is opened locally; a claude.ai artifact can't load remote images, so there each
card links to its image instead.
"""

import argparse
import asyncio
import hashlib
import io
import json
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.corpus import corpus_clause
from app.catalog.images import entity_image_url
from app.catalog.models import Card
from app.catalog.representative import representative_order
from app.config import Settings
from app.db import make_engine, make_session_factory
from app.enrichment import status
from app.enrichment.models import CardEnrichment
from app.enrichment.taxonomy import PROMPT_VERSION, TAG_DEFINITIONS, TAXONOMY_VERSION

CURRENT_STAMP = (TAXONOMY_VERSION, PROMPT_VERSION)

# The review order: likeliest problems first, then the rest (issue #168).
NOT_DONE = "not done"  # needs_repair, failed, pending, never tagged, or tagged on an older stamp
NO_TAGS_WITH_EFFECT = "no tags, has effect text"
SUGGESTION = "suggested new tag"
_PRIORITIES = (NOT_DONE, NO_TAGS_WITH_EFFECT, SUGGESTION, None)

NO_TAGS = "No tags"
NOT_TAGGED = "not tagged"  # the status of a card entity with no card_enrichment row

_TEMPLATE = Path(__file__).with_name("tag_review_page.html")
_DATA_PLACEHOLDER = "/*REVIEW_DATA*/"


@dataclass(frozen=True)
class ReviewEntry:
    """One card entity as the owner reviews it."""

    dedupe_key: str
    name: str
    category: str
    subcategory: str | None
    printing_id: str
    printing_ids: list[str]
    sets: list[str]
    regulation_mark: str | None
    image_url: str | None
    card_text: str
    tags: list[str]
    rationale: str | None
    suggested_new_tag: str | None
    status: str | None
    stamp: tuple[str, str] | None
    embedded: bool
    # Why the entry is near the top of the review, or None for the rest (`_PRIORITIES`).
    priority: str | None


@dataclass(frozen=True)
class ReviewSummary:
    card_entities: int
    embedded: int
    on_current_stamp: int
    per_status: dict[str, int]
    per_tag: dict[str, int]  # `NO_TAGS` counts the card entities with none
    suggested_new_tags: dict[str, int]
    per_priority: dict[str, int]


@dataclass(frozen=True)
class Review:
    entries: list[ReviewEntry]

    def summary(self) -> ReviewSummary:
        tags = Counter(tag for entry in self.entries for tag in entry.tags or [NO_TAGS])
        return ReviewSummary(
            card_entities=len(self.entries),
            embedded=sum(entry.embedded for entry in self.entries),
            on_current_stamp=sum(entry.stamp == CURRENT_STAMP for entry in self.entries),
            per_status=_most_common(entry.status or NOT_TAGGED for entry in self.entries),
            per_tag=_sorted_counts(tags),
            suggested_new_tags=_most_common(
                entry.suggested_new_tag for entry in self.entries if entry.suggested_new_tag
            ),
            per_priority=_most_common(entry.priority for entry in self.entries if entry.priority),
        )


def _most_common(values: Iterable[str]) -> dict[str, int]:
    return _sorted_counts(Counter(values))


def _sorted_counts(counts: Counter[str]) -> dict[str, int]:
    """Largest first, ties alphabetical."""
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


async def collect_review(session: AsyncSession) -> Review:
    """Every card entity in the corpus, with its enrichment row if it has one."""
    printings = (
        await session.scalars(
            select(Card).where(corpus_clause(Card)).order_by(Card.dedupe_key, *representative_order(Card))
        )
    ).all()
    enrichments = {row.dedupe_key: row for row in await session.scalars(select(CardEnrichment))}

    entries = [
        _entry(list(entity), enrichments.get(key))
        for key, entity in groupby(printings, key=lambda card: card.dedupe_key)
    ]
    entries.sort(key=_review_order)
    return Review(entries=entries)


def _review_order(entry: ReviewEntry) -> tuple[int, bool, str, str]:
    """By priority; within "not done", `needs_repair` and `failed` first; then by name."""
    failed = entry.status in (status.NEEDS_REPAIR, status.FAILED)
    return (_PRIORITIES.index(entry.priority), not failed, entry.name.casefold(), entry.printing_id)


def _entry(printings: list[Card], enrichment: CardEnrichment | None) -> ReviewEntry:
    card = printings[0]
    return ReviewEntry(
        dedupe_key=card.dedupe_key,
        name=card.name,
        category=_category(card),
        subcategory=_subcategory(card),
        printing_id=card.id,
        printing_ids=[printing.id for printing in printings],
        sets=list(dict.fromkeys(f"{printing.set_name} ({printing.set_id})" for printing in printings)),
        regulation_mark=card.regulation_mark,
        image_url=entity_image_url(printings, "low"),
        card_text=card.canonical_card_text,
        tags=list(enrichment.tags) if enrichment else [],
        rationale=enrichment.rationale if enrichment else None,
        suggested_new_tag=enrichment.suggested_new_tag if enrichment else None,
        status=enrichment.status if enrichment else None,
        stamp=(enrichment.taxonomy_version, enrichment.prompt_version) if enrichment else None,
        embedded=enrichment is not None and enrichment.vector is not None,
        priority=_priority(card, enrichment),
    )


def _priority(card: Card, enrichment: CardEnrichment | None) -> str | None:
    if (
        enrichment is None
        or enrichment.status != status.COMPLETED
        or (enrichment.taxonomy_version, enrichment.prompt_version) != CURRENT_STAMP
    ):
        return NOT_DONE
    if not enrichment.tags and _has_effect_text(card):
        return NO_TAGS_WITH_EFFECT
    if enrichment.suggested_new_tag:
        return SUGGESTION
    return None


def _has_effect_text(card: Card) -> bool:
    """More than a vanilla attack: an Ability, an attack effect, or (Trainers and Special Energy) any text."""
    if card.category != "Pokemon":
        return True
    return bool(card.abilities) or any(str(attack.get("effect") or "").strip() for attack in card.attacks)


def _category(card: Card) -> str:
    if card.category == "Pokemon":
        return "Pokémon"
    if card.category == "Energy":
        return "Special Energy"
    return card.trainer_type or "Trainer"


def _subcategory(card: Card) -> str | None:
    return card.stage if card.category == "Pokemon" else None


def review_id(dedupe_key: str) -> str:
    """A card entity's id on the review page: short, safe in a storage path, and the same on every
    regeneration, so marks survive a re-run."""
    return hashlib.sha256(dedupe_key.encode()).hexdigest()[:16]


def render_page(review: Review, *, generated_at: datetime) -> str:
    """The review page: the template with the review embedded as JSON."""
    data = {
        "generated_at": generated_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "stamp": {"taxonomy_version": TAXONOMY_VERSION, "prompt_version": PROMPT_VERSION},
        "definitions": TAG_DEFINITIONS,
        "summary": asdict(review.summary()),
        "entries": [{"id": review_id(entry.dedupe_key), **asdict(entry)} for entry in review.entries],
    }
    # `<` written as \u003c, so no card text can close the <script> it sits in.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return _TEMPLATE.read_text(encoding="utf-8").replace(_DATA_PLACEHOLDER, payload, 1)


def _print_summary(summary: ReviewSummary) -> None:
    print(f"Card entities: {summary.card_entities}")
    print(f"On the current stamp {CURRENT_STAMP}: {summary.on_current_stamp}")
    print(f"Embedded: {summary.embedded}")
    for title, counts in (
        ("Per status", summary.per_status),
        ("Per review priority", summary.per_priority),
        ("Per tag", summary.per_tag),
        ("suggested_new_tag", summary.suggested_new_tags),
    ):
        print(f"{title}:")
        for name, count in counts.items() or [("(none)", 0)]:
            print(f"   {count:>5}  {name}")


async def main(out: Path) -> None:
    engine = make_engine(Settings().database_url)
    try:
        async with make_session_factory(engine)() as session:
            review = await collect_review(session)
    finally:
        await engine.dispose()
    out.write_text(render_page(review, generated_at=datetime.now(UTC)), encoding="utf-8")
    _print_summary(review.summary())
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    # Card names use non-ASCII (é); Windows consoles default to a legacy code page.
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    parser = argparse.ArgumentParser(description="Write the owner-review page of every card entity's tags.")
    parser.add_argument("--out", type=Path, default=Path("tag-review.html"), help="default tag-review.html")
    asyncio.run(main(parser.parse_args().out))
