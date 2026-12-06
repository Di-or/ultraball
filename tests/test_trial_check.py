import json
from pathlib import Path

from app.enrichment.taxonomy import FUNCTIONAL_TAGS, PROMPT_VERSION, TAXONOMY_VERSION
from scripts.trial_check import _judge_sample

_RESEARCH = Path(__file__).resolve().parent.parent / "research"
_TRIAL_2_SAMPLE = _RESEARCH / "trial-2-sample.json"
_TRIAL_2_PRINTINGS = _RESEARCH / "trial-2-printings.txt"


def _row(
    printing_id: str, *, tags: list[str] | None, dedupe_key: str | None = None, status: str | None = "completed"
) -> dict:
    return {
        "id": printing_id,
        "name": printing_id,
        "dedupe_key": dedupe_key or printing_id,
        "is_standard_legal": True,
        "status": status,
        "tags": tags,
        "normalized_description": "",
        "rationale": "",
        "suggested_new_tag": None,
        "taxonomy_version": TAXONOMY_VERSION if status else None,
        "prompt_version": PROMPT_VERSION if status else None,
        "has_vector": status is not None,
    }


def _expect(printing_id: str, expect: list[str], must_not: list[str] | None = None) -> dict:
    return {"id": printing_id, "expect": expect, "not": must_not or [], "note": ""}


def test_judge_sample_flags_missing_and_unwanted_tags_but_only_lists_extras():
    sample = {
        "printings": [
            _expect("ok", ["search"], ["draw"]),
            _expect("missing", ["gust", "switch"]),
            _expect("unwanted", ["search"], ["draw"]),
        ],
        "same_entity": [],
    }
    current = {
        "ok": _row("ok", tags=["search", "recovery"]),
        "missing": _row("missing", tags=["gust"]),
        "unwanted": _row("unwanted", tags=["search", "draw"]),
    }

    check = _judge_sample(sample, current)

    assert check["missing_expected"] == ["missing"]
    assert check["unwanted"] == ["unwanted"]
    assert check["failures"] == []
    by_id = {e["printing_id"]: e for e in check["printings"]}
    assert by_id["ok"]["extra"] == ["recovery"]
    assert by_id["missing"]["missing_expected"] == ["switch"]


def test_judge_sample_lists_absent_printings_untagged_energy_and_failed_rows():
    sample = {
        "printings": [_expect("absent", []), _expect("energy", []), _expect("failed", ["draw"])],
        "same_entity": [],
    }
    current = {
        "energy": _row("energy", tags=None, status=None),
        "failed": _row("failed", tags=None, status="needs_repair"),
    }

    check = _judge_sample(sample, current)

    assert check["missing_printings"] == ["absent"]
    assert check["untagged"] == ["energy"]
    assert check["failures"] == ["failed"]


def test_judge_sample_reports_printings_that_should_share_a_card_entity_but_dont():
    sample = {
        "printings": [_expect(i, []) for i in ("a1", "a2", "b1", "b2")],
        "same_entity": [["a1", "a2"], ["b1", "b2"]],
    }
    current = {
        "a1": _row("a1", tags=[], dedupe_key="a"),
        "a2": _row("a2", tags=[], dedupe_key="a"),
        "b1": _row("b1", tags=[], dedupe_key="b"),
        "b2": _row("b2", tags=[], dedupe_key="b-drifted"),
    }

    check = _judge_sample(sample, current)

    assert check["split_entities"] == [["b1", "b2"]]
    assert check["card_entities"] == 3


def test_trial_2_sample_is_well_formed():
    sample = json.loads(_TRIAL_2_SAMPLE.read_text(encoding="utf-8"))
    ids = [p["id"] for p in sample["printings"]]

    assert ids == _TRIAL_2_PRINTINGS.read_text(encoding="utf-8").split()
    assert len(ids) == len(set(ids))
    for printing in sample["printings"]:
        assert set(printing["expect"]) <= FUNCTIONAL_TAGS, printing["id"]
        assert set(printing["not"]) <= FUNCTIONAL_TAGS, printing["id"]
        assert not set(printing["expect"]) & set(printing["not"]), printing["id"]
    assert {t for p in sample["printings"] for t in p["expect"]} == FUNCTIONAL_TAGS
    assert all(i in ids for group in sample["same_entity"] for i in group)
    assert len(sample["queries"]) == 18


def test_trial_2_shares_no_card_with_the_first_trial():
    first = set((_RESEARCH / "trial-72-printings.txt").read_text(encoding="utf-8").split())
    sample = json.loads(_TRIAL_2_SAMPLE.read_text(encoding="utf-8"))

    assert not first & {p["id"] for p in sample["printings"]}
