import json
from pathlib import Path

from app.enrichment.taxonomy import FUNCTIONAL_TAGS, PROMPT_VERSION, TAXONOMY_VERSION
from scripts.trial_check import _judge_query, _judge_sample, _query_specs

_RESEARCH = Path(__file__).resolve().parent.parent / "research"
_TRIAL_2_SAMPLE = _RESEARCH / "trial-2-sample.json"
_TRIAL_2_PRINTINGS = _RESEARCH / "trial-2-printings.txt"
_TRIAL_3_SAMPLE = _RESEARCH / "trial-3-sample.json"
_TRIAL_3_PRINTINGS = _RESEARCH / "trial-3-printings.txt"
_TRIAL_4_SAMPLE = _RESEARCH / "trial-4-sample.json"
_TRIAL_5_SAMPLE = _RESEARCH / "trial-5-sample.json"
_TRIAL_5_PRINTINGS = _RESEARCH / "trial-5-printings.txt"


def _taxonomy_tags(version: str) -> set[str]:
    """The flat enum in a taxonomy version's doc: a trial sample is judged against its own version."""
    doc = (_RESEARCH / f"tag-taxonomy-{version}.md").read_text(encoding="utf-8")
    block = doc.split("## Enum (flat, for the enricher schema)", 1)[1].split("```")[1]
    return {tag.strip() for tag in block.replace("\n", ",").split(",") if tag.strip()}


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
            _expect("ok", ["pokemon-search"], ["draw"]),
            _expect("missing", ["gust", "switch"]),
            _expect("unwanted", ["pokemon-search"], ["draw"]),
        ],
        "same_entity": [],
    }
    current = {
        "ok": _row("ok", tags=["pokemon-search", "energy-recovery"]),
        "missing": _row("missing", tags=["gust"]),
        "unwanted": _row("unwanted", tags=["pokemon-search", "draw"]),
    }

    check = _judge_sample(sample, current)

    assert check["missing_expected"] == ["missing"]
    assert check["unwanted"] == ["unwanted"]
    assert check["failures"] == []
    by_id = {e["printing_id"]: e for e in check["printings"]}
    assert by_id["ok"]["extra"] == ["energy-recovery"]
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


def _assert_sample_is_well_formed(sample: dict, printings_file: Path, tags: set[str]) -> list[str]:
    ids = [p["id"] for p in sample["printings"]]
    assert ids == printings_file.read_text(encoding="utf-8").split()
    assert len(ids) == len(set(ids))
    for printing in sample["printings"]:
        assert set(printing["expect"]) <= tags, printing["id"]
        assert set(printing["not"]) <= tags, printing["id"]
        assert not set(printing["expect"]) & set(printing["not"]), printing["id"]
    assert {t for p in sample["printings"] for t in p["expect"]} == tags
    assert all(i in ids for group in sample["same_entity"] for i in group)
    return ids


def test_trial_2_sample_is_well_formed_under_v5():
    # Trial 2 ran on taxonomy v5 and stays as that run's record.
    sample = json.loads(_TRIAL_2_SAMPLE.read_text(encoding="utf-8"))

    _assert_sample_is_well_formed(sample, _TRIAL_2_PRINTINGS, _taxonomy_tags("v5"))
    assert len(sample["queries"]) == 18


def _assert_queries_are_well_formed(sample: dict, ids: list[str], tags: set[str]) -> None:
    for query in sample["queries"]:
        assert query["mode"] in ("tags", "filters", "meaning"), query["query"]
        assert query["want"], query["query"]
        assert set(query["want"]) | set(query["ok"]) <= set(ids), query["query"]
        assert set(query["tags"]) <= tags, query["query"]


def test_trial_3_sample_is_well_formed_under_v6():
    # Trial 3 ran on taxonomy v6 and stays as that run's record.
    sample = json.loads(_TRIAL_3_SAMPLE.read_text(encoding="utf-8"))
    assert sample["taxonomy_version"] == "v6"

    ids = _assert_sample_is_well_formed(sample, _TRIAL_3_PRINTINGS, _taxonomy_tags("v6"))

    trial_2 = json.loads(_TRIAL_2_SAMPLE.read_text(encoding="utf-8"))
    assert ids[: len(trial_2["printings"])] == [p["id"] for p in trial_2["printings"]]
    assert len(sample["queries"]) == 24
    _assert_queries_are_well_formed(sample, ids, _taxonomy_tags("v6"))


# Trials 4 and 5 were labelled under v7 and stay a v7 record: v8's rules (the owner's review of
# the full catalog, research/tag-taxonomy-v8.md) aren't in their labels.
_TRIAL_SAMPLES_TAXONOMY = "v7"
_V7_TAGS = _taxonomy_tags(_TRIAL_SAMPLES_TAXONOMY)


def test_v8_adds_two_tags_to_v7():
    assert FUNCTIONAL_TAGS - _V7_TAGS == {"ignore-effects", "increase-hp"}
    assert _taxonomy_tags(TAXONOMY_VERSION) == FUNCTIONAL_TAGS


def test_trial_4_sample_is_trial_3_under_v7():
    sample = json.loads(_TRIAL_4_SAMPLE.read_text(encoding="utf-8"))
    assert sample["taxonomy_version"] == _TRIAL_SAMPLES_TAXONOMY

    # Same printings as trial 3, judged under v7.
    ids = _assert_sample_is_well_formed(sample, _TRIAL_3_PRINTINGS, _V7_TAGS)
    trial_3 = json.loads(_TRIAL_3_SAMPLE.read_text(encoding="utf-8"))
    assert ids == [p["id"] for p in trial_3["printings"]]
    assert sample["same_entity"] == trial_3["same_entity"]

    # Trial 3's 24 searches, then the two "any card" searches.
    assert [q["query"] for q in sample["queries"][:24]] == [q["query"] for q in trial_3["queries"]]
    assert [q["query"] for q in sample["queries"][24:]] == [
        "search my deck for any card",
        "get any card back from my discard pile",
    ]
    _assert_queries_are_well_formed(sample, ids, _V7_TAGS)
    for query in sample["queries"]:
        assert not set(query["want"]) & set(query["ok"]), query["query"]


def test_trial_4_wants_the_tag_matches_v7_gives_and_keeps_half_matches_ok():
    sample = json.loads(_TRIAL_4_SAMPLE.read_text(encoding="utf-8"))
    expect = {p["id"]: set(p["expect"]) for p in sample["printings"]}
    for query in sample["queries"]:
        if query["mode"] != "tags":
            continue
        # Every wanted card carries one of the query's tags (a tags-mode search returns it)...
        for printing_id in query["want"]:
            assert expect[printing_id] & set(query["tags"]), (query["query"], printing_id)
    queries = {q["query"]: q for q in sample["queries"]}
    # ...and the cards that only half-do a search are ok, not wanted.
    assert "sv01-088" in queries["look at their hand and discard cards from it"]["ok"]  # Banette ex
    assert "sv03-164" in queries["search my deck for a pokemon"]["ok"]  # Pidgeot ex
    assert "sv04-178" in queries["search my deck for a pokemon"]["ok"]  # Technical Machine: Evolution
    assert "mep-073" in queries["take extra prize cards"]["ok"]  # Mega Gengar ex


def test_trial_5_sample_is_new_cards_under_v7():
    sample = json.loads(_TRIAL_5_SAMPLE.read_text(encoding="utf-8"))
    assert sample["taxonomy_version"] == _TRIAL_SAMPLES_TAXONOMY
    ids = [p["id"] for p in sample["printings"]]
    assert ids == _TRIAL_5_PRINTINGS.read_text(encoding="utf-8").split()
    assert len(ids) == len(set(ids))
    for printing in sample["printings"]:
        assert set(printing["expect"]) | set(printing["not"]) <= _V7_TAGS, printing["id"]
        assert not set(printing["expect"]) & set(printing["not"]), printing["id"]
    # Every tag but `any-card-recovery`: its only catalog cards are a prompt example and a trial 3 card.
    assert {t for p in sample["printings"] for t in p["expect"]} == _V7_TAGS - {"any-card-recovery"}
    assert all(i in ids for group in sample["same_entity"] for i in group)

    # No printing from an earlier trial.
    earlier = {"trial-72-printings.txt", "trial-2-printings.txt", "trial-3-printings.txt"}
    for name in earlier:
        assert not set(ids) & set((_RESEARCH / name).read_text(encoding="utf-8").split()), name

    _assert_queries_are_well_formed(sample, ids, _V7_TAGS)
    expect = {p["id"]: set(p["expect"]) for p in sample["printings"]}
    for query in sample["queries"]:
        assert not set(query["want"]) & set(query["ok"]), query["query"]
        for printing_id in query["want"] if query["mode"] == "tags" else []:
            assert expect[printing_id] & set(query["tags"]), (query["query"], printing_id)


def _result(*rows: tuple[str, list[str]]) -> dict:
    return {"results": [{"printing_id": i, "name": i, "matched": {"tags": tags, "semantic": True}} for i, tags in rows]}


def _spec(mode: str, want: list[str], ok: list[str] | None = None) -> dict:
    return {"query": "q", "mode": mode, "want": want, "ok": ok or [], "note": ""}


def test_judge_query_is_right_when_every_tag_match_is_wanted_and_ranks_first():
    key_of = {"a": "A", "a2": "A", "b": "B", "pad": "PAD"}
    result = _result(("a", ["x"]), ("a2", ["x"]), ("b", ["x"]), ("pad", []))

    verdict = _judge_query(_spec("tags", ["a", "b"]), result, None, key_of)

    assert verdict["right"]
    assert verdict["tag_matches"] == 2


def test_judge_query_flags_a_wrong_tag_match_a_missing_card_and_a_partial_match_ranked_first():
    key_of = {i: i for i in ("want", "partial", "wrong", "absent")}
    result = _result(("partial", ["x"]), ("want", ["x", "y"]), ("wrong", ["x"]))

    verdict = _judge_query(_spec("tags", ["want", "absent"], ok=["partial"]), result, None, key_of)

    assert not verdict["right"]
    assert verdict["missing"] == ["absent"]
    assert verdict["wrong"] == ["wrong"]
    assert verdict["out_of_order"] == ["partial"]


def test_judge_query_needs_a_meaning_query_in_the_top_3_without_tag_matches():
    key_of = {i: i for i in "abcd"}
    result = _result(("a", []), ("b", []), ("c", []), ("d", []))

    assert _judge_query(_spec("meaning", ["c"]), result, None, key_of)["right"]
    assert _judge_query(_spec("meaning", ["d"]), result, None, key_of)["missing"] == ["d"]


def test_judge_query_reads_where_wanted_cards_land_by_meaning_alone():
    key_of = {i: i for i in "abc"}
    meaning = [
        {"printing_id": "a", "name": "A", "dedupe_key": "a", "closeness": 0.71},
        {"printing_id": "c", "name": "C", "dedupe_key": "c", "closeness": 0.52},
        {"printing_id": "b", "name": "B", "dedupe_key": "b", "closeness": 0.50},
    ]

    verdict = _judge_query(_spec("tags", ["a", "b"]), _result(("a", ["x"]), ("b", ["x"])), meaning, key_of)

    assert verdict["meaning_ranks"] == {"a": 1, "b": 3}
    assert verdict["meaning_first_other"] == {"rank": 2, "name": "C", "closeness": 0.52}


def test_unstructured_queries_get_no_strict_verdict():
    specs = _query_specs([["draw cards", "Iono"]])

    assert specs == [{"query": "draw cards", "note": "Iono"}]
    assert _judge_query(specs[0], _result(), None, {}) is None


def test_trial_2_shares_no_card_with_the_first_trial():
    first = set((_RESEARCH / "trial-72-printings.txt").read_text(encoding="utf-8").split())
    sample = json.loads(_TRIAL_2_SAMPLE.read_text(encoding="utf-8"))

    assert not first & {p["id"] for p in sample["printings"]}
