"""Worksheet variants: exact keyword splits, overlap modes, scoring of several-answer questions and the shortage report."""

import pytest

from src import teaching_worksheet as tw


def q(uid, type_="choice", kw=(), correct=1, parent="", position=0):
    opts = [{"text": f"o{i}", "correct": i < correct} for i in range(4)] if type_ == "choice" else []
    return {"uid": uid, "type": type_, "text": f"text {uid}", "options": opts, "answer": "", "parent": parent, "position": position,
            "terms": {"keywords": list(kw), "tags": []}}


def test_split_counts_always_add_up_to_the_total():
    assert tw.split_counts(20, [25, 50, 20, 5]) == [5, 10, 4, 1]
    assert tw.split_counts(10, [1, 1, 1]) == [4, 3, 3]
    assert sum(tw.split_counts(7, [33, 33, 34])) == 7 and tw.split_counts(5, [0, 0]) == [0, 0]


def test_variants_are_named_alphabetically_with_a_number():
    assert [tw.variant_name(i) for i in range(3)] == ["Alpaca 1", "Brazil 2", "Cobalt 3"]
    assert tw.variant_name(26).startswith("Amber 27")


def test_french_partial_and_all_or_nothing_scoring():
    right = {"a", "b"}
    assert tw.score_choice("partial", {"a"}, right, 2) == 1 and tw.score_choice("partial", {"a", "c"}, right, 2) == 1
    assert tw.score_choice("all", {"a"}, right, 2) == 0 and tw.score_choice("all", {"a", "b"}, right, 2) == 2
    assert tw.score_choice("french", {"a", "c"}, right, 2) == 0 and tw.score_choice("french", {"a", "b", "c"}, right, 2) == 1
    assert tw.score_choice("french", {"c", "d"}, right, 2) == 0
    assert tw.score_choice("french", {"a"}, {"a"}, 3) == 3


def design(count=6, split=None):
    return [{"id": "b1", "type": "choice", "count": count, "multi": False, "keywords": ["greece"], "split": split or []}]


def bank_of(n, kw=("greece",)):
    return [q(f"q{i:03d}", kw=kw) for i in range(n)]


def uids(variant):
    return [i["uid"] for b in variant["blocks"] for i in b["items"]]


def test_the_same_seed_gives_the_same_exams():
    a = tw.generate(design(), bank_of(30), 3, "none", "s")
    b = tw.generate(design(), bank_of(30), 3, "none", "s")
    assert [uids(v) for v in a.variants] == [uids(v) for v in b.variants]


def test_no_overlap_never_repeats_a_question_when_the_bank_is_big_enough():
    r = tw.generate(design(6), bank_of(30), 5, "none")
    seen = [u for v in r.variants for u in uids(v)]
    assert len(seen) == 30 and len(set(seen)) == 30 and r.shortages == []


def test_a_shortage_is_reported_and_the_export_still_repeats():
    r = tw.generate(design(6), bank_of(20), 5, "none")
    assert r.shortages[0].missing == 10 and all(len(uids(v)) == 6 for v in r.variants)
    assert tw.generate(design(6), bank_of(20), 5, "questions").shortages == []


def test_keyword_split_picks_the_right_number_per_keyword():
    bank = [q(f"e{i}", kw=("greece", "easy")) for i in range(10)] + [q(f"h{i}", kw=("greece", "hard")) for i in range(10)]
    r = tw.generate(design(8, [{"keyword": "easy", "percent": 75}, {"keyword": "hard", "percent": 25}]), bank, 1, "none")
    ids = uids(r.variants[0])
    assert sum(u.startswith("e") for u in ids) == 6 and sum(u.startswith("h") for u in ids) == 2


def test_identical_exams_share_questions_and_blocks_mode_reuses_whole_blocks():
    same = tw.generate(design(5), bank_of(40), 4, "identical")
    assert len({tuple(uids(v)) for v in same.variants}) == 1 and [v["name"] for v in same.variants][1] == "Brazil 2"
    blocks = tw.generate(design(5), bank_of(10), 4, "blocks")
    assert len({tuple(sorted(uids(v))) for v in blocks.variants}) <= 2


def test_single_and_several_correct_answers_go_to_their_own_blocks():
    bank = [q("s1", correct=1, kw=("greece",)), q("m1", correct=2, kw=("greece",))]
    single = tw.generate([{"id": "a", "type": "choice", "count": 1, "multi": False, "keywords": ["greece"]}], bank, 1).variants[0]
    many = tw.generate([{"id": "a", "type": "choice", "count": 1, "multi": True, "keywords": ["greece"], "mode": "french"}], bank, 1).variants[0]
    assert uids(single) == ["s1"] and uids(many) == ["m1"] and many["blocks"][0]["items"][0]["multi"]


def test_a_text_block_prints_a_text_without_number_or_points_and_questions_follow():
    bank = [q("t1", "text", kw=("rome",)), q("x", "short", kw=("rome",)), q("y", "short", kw=("rome",))]
    r = tw.generate([{"id": "t", "type": "text", "count": 1, "keywords": ["rome"]}, {"id": "s", "type": "short", "count": 2, "keywords": ["rome"]}], bank, 1).variants[0]
    text = r["blocks"][0]["items"][0]
    assert text["uid"] == "t1" and text["number"] == 0 and text["points"] == 0
    assert [i["number"] for i in r["blocks"][1]["items"]] == [1, 2] and r["questions"] == 2


def test_points_come_from_the_sheet_total_and_block_weights_never_from_questions():
    bank = [q(f"c{i}", "choice") for i in range(10)] + [q(f"s{i}", "short") for i in range(10)]
    blocks = [{"id": "a", "type": "choice", "count": 4, "weight": 3}, {"id": "b", "type": "short", "count": 3}]
    v = tw.generate(blocks, bank, 1, "none", "s", True, 100).variants[0]
    first, second = ([i["points"] for i in ob["items"]] for ob in v["blocks"])
    assert first == [18.75] * 4 and sum(second) == 25.0 and abs(sum(second) - 25) < 0.011 and v["points"] == 100.0
    other = tw.generate([{"id": "a", "type": "choice", "count": 3}], bank, 1, "none", "s", True, 10).variants[0]
    assert other["points"] == 10.0 and sorted({i["points"] for i in other["blocks"][0]["items"]}) in ([3.33, 3.34], [3.33], [3.34])
