"""Building exam variants from a worksheet design and the question bank. Pure logic: no database, no clock.

A design is a list of blocks. A block asks for `count` questions of one type, filtered by general keywords, and may split that count by keyword
shares (25% easy, 50% medium, ...), turned into whole numbers by the largest remainder so the total is always exact. `generate` makes the variants
under one of four overlap modes and reports where the bank is too small. The same seed always gives the same exams.

Feature document: curodav-notes/documentation/features/teaching.md
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

BLOCK_TYPES = {"choice": "Multiple choice", "truefalse": "True or false", "short": "Short answer", "long": "Long answer", "text": "Text",
               "cloze": "Fill in the blanks", "matching": "Matching", "ordering": "Put in order"}
MAP = "map"  # a blank map from Atlas: each variant numbers a different set of its places; not a question type of the bank
SHEET_TYPES = {**BLOCK_TYPES, MAP: "Blank map"}
MAP_TEXT = "Write the names of the places marked on the map."
MODES = {"partial": "Partial credit", "all": "All or nothing", "french": "French system"}
OVERLAPS = {"none": "Never repeat", "questions": "Questions may repeat", "blocks": "Blocks may repeat", "identical": "All identical"}

NAMES_ONE = "Alpaca Brazil Cobalt Danube Everest Falcon Geneva Harbour Iceland Jasmine Kestrel Lisbon Marble Nile Orchid Prague Quartz Raven Sparrow Tulip Ural Venice Willow Xenon Yarrow Zephyr".split()
NAMES_TWO = "Amber Bucharest Cedar Delta Ember Fjord Granite Heron Ivory Juniper Kiwi Lotus Maple Nectar Opal Pine Quill Ridge Saffron Thistle Umber Violet Walnut Xylem Yew Zinc".split()


def variant_name(index: int) -> str:
    """Alphabetical word plus number: Alpaca 1, Brazil 2, ... Zephyr 26, Amber 27, ... then numbers carry on with the second list again."""
    words = NAMES_ONE + NAMES_TWO
    return f"{words[index % len(words)]} {index + 1}"


def split_counts(total: int, shares: list[float]) -> list[int]:
    """Whole numbers in the ratio of `shares` that add up to `total` exactly (largest remainder, ties to the earlier row)."""
    weight = sum(max(0.0, s) for s in shares)
    if total <= 0 or weight <= 0:
        return [0] * len(shares)
    exact = [max(0.0, s) * total / weight for s in shares]
    counts = [int(x) for x in exact]
    order = sorted(range(len(shares)), key=lambda i: (-(exact[i] - counts[i]), i))
    for i in order[:total - sum(counts)]:
        counts[i] += 1
    return counts


def score_choice(mode: str, picked: set, correct: set, points: float) -> float:
    """The points of one multiple choice question. A single correct answer is all or nothing in every mode.
    Partial: a share for each correct pick, nothing taken for a wrong one. All or nothing: the exact set only.
    French: a share added for each correct pick and taken for each wrong pick, never below zero for the question."""
    if not correct:
        return 0.0
    if len(correct) == 1 or mode == "all":
        return float(points) if picked == correct else 0.0
    share = points / len(correct)
    right, wrong = len(picked & correct), len(picked - correct)
    if mode == "partial":
        return round(share * right, 4)
    return round(max(0.0, share * (right - wrong)), 4)


@dataclass
class Shortage:
    block: int
    keyword: str
    needed: int
    available: int
    missing: int


@dataclass
class Result:
    variants: list[dict] = field(default_factory=list)
    shortages: list[Shortage] = field(default_factory=list)


def _terms(q: dict) -> set[str]:
    t = q.get("terms") or {}
    return {" ".join(x.split()).casefold() for g in ("keywords", "tags") for x in t.get(g, [])}


def _has_all(q: dict, words: list[str]) -> bool:
    have = _terms(q)
    return all(" ".join(w.split()).casefold() in have for w in words if w.strip())


def eligible(block: dict, bank: list[dict]) -> list[dict]:
    """Questions that may fill the block: its type, its general keywords, and for multiple choice the single or several correct answers."""
    if block.get("type") == MAP:
        return []
    out = []
    for q in bank:
        if q.get("parent") or q.get("type") != block["type"] or not _has_all(q, block.get("keywords") or []):
            continue
        if block["type"] == "choice":
            many = sum(1 for o in q.get("options") or [] if o.get("correct")) > 1
            if many != bool(block.get("multi")):
                continue
        out.append(q)
    return sorted(out, key=lambda q: q["uid"])


def rows_of(block: dict) -> list[dict]:
    """The rows a block is filled in: its keyword split with whole counts, or one row with the whole count."""
    count = max(0, int(block.get("count") or 0))
    split = [s for s in block.get("split") or [] if str(s.get("keyword", "")).strip()]
    if not split:
        return [{"keyword": "", "need": count, "percent": 100.0}]
    counts = split_counts(count, [float(s.get("percent") or 0) for s in split])
    return [{"keyword": s["keyword"].strip(), "need": n, "percent": float(s.get("percent") or 0)} for s, n in zip(split, counts)]


class _Queue:
    """Questions of a pool handed out in a shuffled order, each once, starting over (reshuffled) when they run out."""

    def __init__(self, pool: list[dict], rng: random.Random):
        self.pool, self.rng, self.left = pool, rng, []

    def take(self, n: int, avoid: set[str]) -> list[dict]:
        got: list[dict] = []
        guard = 0
        while len(got) < n and self.pool and guard < 4:
            if not self.left:
                self.left = self.pool[:]
                self.rng.shuffle(self.left)
                guard += 1
            pick = next((q for q in self.left if q["uid"] not in avoid and q["uid"] not in {g["uid"] for g in got}), None)
            if pick is None:
                self.left = []
                continue
            self.left.remove(pick)
            got.append(pick)
        return got


def _fill_block(block: dict, bank: list[dict], rng: random.Random, top: random.Random, queues: dict, avoid: set[str], instance: int | None) -> tuple[list[dict], list[tuple[str, int, int]]]:
    """One exam's questions for one block, with (keyword, needed, got) for the rows that came up short."""
    base = eligible(block, bank)
    chosen: list[dict] = []
    short: list[tuple[str, int, int]] = []
    used_here = set(avoid)
    for r, row in enumerate(rows_of(block)):
        pool = [q for q in base if not row["keyword"] or " ".join(row["keyword"].split()).casefold() in _terms(q)]
        key = (block["id"], r, instance)
        queue = queues.setdefault(key, _Queue(pool, rng))
        got = queue.take(row["need"], used_here)
        used_here |= {q["uid"] for q in got}
        chosen += got
        if len(got) < row["need"]:
            short.append((row["keyword"], row["need"], len(got)))
    total = max(0, int(block.get("count") or 0))
    if len(chosen) < total:  # a thin row is topped up from the block's other questions
        rest = [q for q in base if q["uid"] not in used_here]
        top.shuffle(rest)
        chosen += rest[:total - len(chosen)]
    return chosen, short


def _item(q: dict, number: list[int], rng: random.Random, block: dict, bank_children: dict[str, list[dict]], shuffle: bool) -> dict:
    item = {"uid": q["uid"], "type": q["type"], "text": q.get("text", ""), "answer": q.get("answer", ""), "points": 0.0, "number": 0, "options": [], "children": []}
    if q["type"] == "text":  # a text is read, not answered: no number, no points
        return item
    number[0] += 1
    item["number"] = number[0]
    if q["type"] == "choice":
        opts = [dict(o) for o in q.get("options") or []]
        if shuffle:
            rng.shuffle(opts)
        for i, o in enumerate(opts):
            o["letter"] = "abcdefghij"[i % 10]
        item["options"] = opts
        item["mode"] = block.get("mode") or "partial"
        item["multi"] = sum(1 for o in opts if o.get("correct")) > 1
    elif q["type"] in ("matching", "ordering"):  # written in Documents (2026-12-12): the pairs, or the things in their right order
        item["options"] = [dict(o) for o in q.get("options") or []]
    return item


def map_places(block: dict, maps: dict[str, dict] | None) -> list[dict]:
    """The places a blank map can number: those of its Atlas map (atlas/maps.quiz_places), each name once."""
    info = (maps or {}).get(block.get("map") or "") or {}
    seen, out = set(), []
    for p in info.get("places") or []:
        key = " ".join(str(p.get("name", "")).split()).casefold()
        if key and key not in seen:
            seen.add(key)
            out.append(p)
    return out


def _map_item(block: dict, maps: dict[str, dict] | None, rng: random.Random, number: list[int]) -> dict | None:
    """One blank map: `count` of its places drawn at random and numbered 1, 2 ... in a random order; the answer lists them."""
    pool = map_places(block, maps)
    picked = rng.sample(pool, min(max(0, int(block.get("count") or 0)), len(pool)))
    if not picked:
        return None
    number[0] += 1
    marks = [{"mark": i, "name": p["name"], "x": float(p["x"]), "y": float(p["y"])} for i, p in enumerate(picked, 1)]
    info = (maps or {}).get(block["map"]) or {}
    return {"uid": f"map:{block['id']}", "type": MAP, "text": MAP_TEXT, "answer": "; ".join(f"{m['mark']} = {m['name']}" for m in marks),
            "points": 0.0, "number": number[0], "options": [], "children": [], "map": block["map"], "places": marks,
            "aspect": float(info.get("height_mm") or 1) / float(info.get("width_mm") or 1)}


def _leaves(item: dict) -> list[dict]:
    return item["children"] if item["type"] == "text" else [item]


def assign_points(out_blocks: list[dict], total: float) -> float:
    """Points come from the sheet, never from a question: the total is shared between the blocks by their weights (1 each unless set), and a
    block's share is shared equally between its questions. Rounded to hundredths, the leftover going to the block's first question."""
    live = [ob for ob in out_blocks if any(_leaves(i) for i in ob["items"])]
    weights = [max(0.0, float(ob["block"].get("weight") if ob["block"].get("weight") not in (None, "") else 1)) for ob in live]
    whole = sum(weights) or 1.0
    for ob, w in zip(live, weights):
        leaves = [leaf for i in ob["items"] for leaf in _leaves(i)]
        share = total * w / whole
        each = round(share / len(leaves), 2)
        for leaf in leaves:
            leaf["points"] = each
        leaves[0]["points"] = round(each + share - each * len(leaves), 2)
        for i in ob["items"]:
            if i["type"] == "text":
                i["points"] = round(sum(c["points"] for c in i["children"]), 2)
    return round(sum(i["points"] for ob in out_blocks for i in ob["items"]), 2)


def generate(blocks: list[dict], bank: list[dict], variants: int, overlap: str = "questions", seed: str = "0", shuffle_options: bool = True, total_points: float = 100.0,
             maps: dict[str, dict] | None = None) -> Result:
    """The exams for a design. `bank` holds every question with its children listed under `parent`; blocks need an `id`. `maps` holds the
    places of the Atlas maps that blank-map blocks use, by map name."""
    if overlap not in OVERLAPS:
        raise ValueError("Unknown overlap")
    variants = max(1, variants)
    children: dict[str, list[dict]] = {}
    for q in bank:
        if q.get("parent"):
            children.setdefault(q["parent"], []).append(q)
    result = Result()
    queues: dict = {}
    instances: dict[str, int] = {}
    for b in blocks:
        rows = rows_of(b)
        base = eligible(b, bank)
        fits = [len([q for q in base if not r["keyword"] or " ".join(r["keyword"].split()).casefold() in _terms(q)]) // r["need"] for r in rows if r["need"]]
        instances[b["id"]] = max(1, min(variants, min(fits) if fits else 1)) if overlap == "blocks" else 1
    cache: dict[tuple[str, int], list[dict]] = {}
    for v in range(variants):
        rng = random.Random(f"{seed}:{v}")
        avoid: set[str] = set()
        number = [0]
        out_blocks = []
        for bi, b in enumerate(blocks):
            if b["type"] == MAP:
                item = _map_item(b, maps, random.Random(f"{seed}:m:{b['id']}:{0 if overlap == 'identical' else v}"), number)
                out_blocks.append({"block": b, "items": [item] if item else []})
                continue
            if overlap == "identical" and v > 0:
                picked = cache[(b["id"], 0)]
            else:
                inst = (v + bi) % instances[b["id"]] if overlap == "blocks" else None
                if overlap == "blocks" and (b["id"], inst) in cache:
                    picked = cache[(b["id"], inst)]
                else:
                    queue_rng = random.Random(f"{seed}:q:{b['id']}")
                    picked, _ = _fill_block(b, bank, queue_rng, random.Random(f"{seed}:t:{b['id']}:{v}"), queues, avoid, inst)
                    cache[(b["id"], inst if overlap == "blocks" else 0)] = picked
            avoid |= {q["uid"] for q in picked}
            order = sorted(picked, key=lambda q: rng.random()) if overlap != "identical" else picked
            out_blocks.append({"block": b, "items": [_item(q, number, random.Random(f"{seed}:o:{v if overlap != 'identical' else 0}:{q['uid']}"), b, children, shuffle_options) for q in order]})
        total = assign_points(out_blocks, float(total_points))
        result.variants.append({"index": v, "name": variant_name(v), "blocks": out_blocks, "points": total, "questions": number[0]})
    result.shortages = shortages(blocks, bank, variants, overlap, maps)
    return result


def shortages(blocks: list[dict], bank: list[dict], variants: int, overlap: str, maps: dict[str, dict] | None = None) -> list[Shortage]:
    """Where the bank cannot fill the design: per row of each block, how many questions are missing for the chosen overlap mode. A blank
    map is short when its map has fewer places than it numbers (or is not made yet)."""
    out = []
    for bi, b in enumerate(blocks):
        if b["type"] == MAP:
            need, have = max(0, int(b.get("count") or 0)), len(map_places(b, maps))
            if have < need:
                out.append(Shortage(bi, "places on the map", need, have, need - have))
            continue
        base = eligible(b, bank)
        for row in rows_of(b):
            if not row["need"]:
                continue
            avail = len([q for q in base if not row["keyword"] or " ".join(row["keyword"].split()).casefold() in _terms(q)])
            needed = row["need"] * variants if overlap == "none" else row["need"]
            if avail < needed:
                out.append(Shortage(bi, row["keyword"], needed, avail, needed - avail))
    return out
