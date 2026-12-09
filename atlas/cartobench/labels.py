"""Rule-based label placement: priority order, candidate positions, hard and soft obstacles."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import linemerge, polylabel, substring

from .text import PT

# Placements already found, for the map maker's quick previews: a label whose own inputs and whose
# neighbourhood (every obstacle that could touch any of its candidate spots) are what they were last
# time gets the same place again without searching. That is exactly what a fresh search would find,
# so a preview built this way is the same as a clean build. Emptied by `carto cache clear`.
MEMO: dict = {}
MEMO_ITEMS = 20000
# The map maker's preview goes one step further ("sticky"): a name keeps the place it had as long as that
# place is still free, even when something new appeared nearby; only names that now collide are searched
# again. Fast, but not always the place a clean build would choose: `carto build` stays exact.
STICKY = [False]

# Candidate positions for point labels, in order of preference.
POINT_POSITIONS = ["right", "top-right", "bottom-right", "left", "top-left", "bottom-left", "top", "bottom"]


@dataclass
class Label:
    text: str
    kind: str  # point | region | water | river
    style: dict
    x: float = 0.0
    y: float = 0.0  # baseline-left anchor (point/region/water) — region/water are centred
    anchor: str = "start"
    path: LineString | None = None  # for river labels
    bbox: object = None
    status: str = "placed"  # placed | overlap | dropped | hidden
    alt: str | None = None   # second, smaller line (e.g. the ancient name)
    alt_style: dict | None = None
    position: str = ""
    leader: LineString | None = None  # a thin line from a name set outside its area into it
    halo: bool = False


@dataclass
class Placer:
    frame: object  # shapely box of the map frame
    hard: list = field(default_factory=list)   # geometries labels must not touch
    soft: list = field(default_factory=list)   # (geometry, penalty)
    issues: list = field(default_factory=list)

    def _cost(self, geom, strict: bool = False) -> float | None:
        """None where a label may not go; else the sum of the soft penalties it pays.
        `strict`: heavy soft obstacles (routes, arrows) count as hard too."""
        import shapely
        inner = getattr(self, "_inner", None)
        if inner is None:  # prepared once: thousands of candidate boxes are tested against these
            inner = self._inner = self.frame.buffer(-1.0)
            shapely.prepare(inner)
        if not inner.contains(geom):
            return None
        if any(geom.intersects(h) for h in self.hard):
            return None
        total = 0.0
        for g, p in self.soft:
            if not shapely.is_prepared(g):
                shapely.prepare(g)
            if g.intersects(geom):
                if strict and p >= 20:
                    return None
                total += p
        return total

    def _shrunk(self, within, margin: float):
        """`within` minus a margin, prepared; cached, since one area is tried at many sizes.
        A copy simplified to 0.1 mm is buffered: the same fit on the page, far faster."""
        import shapely
        cache = self.__dict__.setdefault("_shrink_cache", {})
        key = (id(within), round(margin, 3))
        if key not in cache:
            g = within.simplify(0.1, preserve_topology=True).buffer(-margin)
            shapely.prepare(g)
            cache[key] = (within, g)  # keep `within` alive so its id stays unique
        return cache[key][1]

    # --- the memo -----------------------------------------------------------------------
    def _hash(self, g) -> str:
        import hashlib
        cache = self.__dict__.setdefault("_hashes", {})
        k = id(g)
        if k not in cache:
            cache[k] = (g, hashlib.sha1(g.wkb).hexdigest()[:20])
        return cache[k][1]

    def _bounds(self, g):
        cache = self.__dict__.setdefault("_bnds", {})
        k = id(g)
        if k not in cache:
            cache[k] = (g, g.bounds)
        return cache[k][1]

    def _near(self, region) -> str:
        """A fingerprint of every obstacle whose extent reaches into `region` (x0, y0, x1, y1)."""
        import hashlib
        x0, y0, x1, y1 = region
        h = hashlib.sha1(repr(self.frame.bounds).encode())
        for g in self.hard:
            b = self._bounds(g)
            if b[2] >= x0 and b[0] <= x1 and b[3] >= y0 and b[1] <= y1:
                h.update(self._hash(g).encode())
        for g, pen in self.soft:
            b = self._bounds(g)
            if b[2] >= x0 and b[0] <= x1 and b[3] >= y0 and b[1] <= y1:
                h.update(f"{self._hash(g)}:{pen}".encode())
        return h.hexdigest()

    def _memo(self, name: str, method, lab: Label, region, args: tuple, strict: bool = False):
        """Run `method`, or replay what it did last time when nothing it looks at has changed."""
        from . import stagecache
        if not stagecache.enabled():
            return method()
        import json
        geo = lambda a: self._hash(a) if hasattr(a, "wkb") else (
            [geo(x) for x in a] if isinstance(a, (list, tuple)) else a)
        shape = lambda st: {k: v for k, v in (st or {}).items() if "color" not in k and k != "darken"}  # colour
        key = json.dumps([name, lab.text, lab.kind, shape(lab.style), lab.alt, shape(lab.alt_style),     # never moves a name
                          [geo(a) for a in args]], sort_keys=True, default=str)
        near = self._near(region)
        hit = MEMO.get(key)
        if hit and hit[0] != near and STICKY[0] and self._still_free(hit[1][0], strict):
            hit = (near, hit[1])  # the old place is still free: keep it (preview only)
        if hit and hit[0] == near:
            fields, added_hard, added_issues = hit[1]
            for k, v in fields.items():
                setattr(lab, k, v)
            # the style of the name itself (its colour) is this build's own, not the remembered one
            self.hard.extend(added_hard)
            self.issues.extend(added_issues)
            self.__dict__["_memo_hits"] = self.__dict__.get("_memo_hits", 0) + 1
            return lab
        n_hard, n_issues = len(self.hard), len(self.issues)
        method()
        fields = {k: getattr(lab, k) for k in ("x", "y", "anchor", "path", "bbox", "status", "position")}
        MEMO[key] = (near, (fields, self.hard[n_hard:], self.issues[n_issues:]))
        if len(MEMO) > MEMO_ITEMS:
            for k in list(MEMO)[:MEMO_ITEMS // 4]:
                del MEMO[k]
        self.__dict__["_memo_misses"] = self.__dict__.get("_memo_misses", 0) + 1
        return lab

    def _still_free(self, fields: dict, strict: bool) -> bool:
        """Would the remembered place still be allowed now (inside the frame, clear of every hard obstacle
        and, for names that keep off routes, of those too)? A name that found no room last time is taken
        to find none now either (the next clean build looks again)."""
        if fields.get("status") in ("dropped",):
            return True
        if fields.get("bbox") is None:
            return False
        return self._cost(fields["bbox"], strict=strict) is not None

    def place_point(self, lab: Label, px: float, py: float, r: float, width: float,
                    force: str | None = None, nudge=(0.0, 0.0), extra_below: float = 0.0) -> Label:
        s = lab.style["size"] * PT
        dx = r + width + 3.5 + abs(nudge[0])
        dy = r + 1.2 * s + extra_below + 3.5 + abs(nudge[1])
        return self._memo("point", lambda: self._place_point(lab, px, py, r, width, force, nudge, extra_below), lab,
                          (px - dx, py - dy, px + dx, py + dy),
                          (px, py, r, width, force, list(nudge), extra_below))

    def place_area(self, lab: Label, cx: float, cy: float, width: float, within=None, search_mm: float = 30.0,
                   n_lines: int = 1, step: float = 2.0, quiet: bool = False, pad: float = 1.0,
                   margin: float = 0.3, avoid=None, strict: bool = False) -> Label:
        s = lab.style["size"] * PT
        block = s * (0.94 + 1.2 * (n_lines - 1))
        dx, dy = search_mm + width / 2 + pad + 1, search_mm + block + pad + 1
        return self._memo("area", lambda: self._place_area(lab, cx, cy, width, within, search_mm, n_lines, step, quiet,
                                                   pad, margin, avoid, strict), lab,
                          (cx - dx, cy - dy, cx + dx, cy + dy),
                          (cx, cy, width, within, search_mm, n_lines, step, quiet, pad, margin, avoid or [], strict),
                          strict)

    def place_curved(self, lab: Label, poly, width: float, step: float = 1.5) -> Label:
        s = lab.style["size"] * PT
        b, e = poly.bounds, s + 2
        return self._memo("curved", lambda: self._place_curved(lab, poly, width, step), lab,
                          (b[0] - e, b[1] - e, b[2] + e, b[3] + e), (poly, width, step), True)

    def place_line(self, lab: Label, line, width: float) -> Label:
        s = lab.style["size"] * PT
        b, e = line.bounds, 2.6 * s + 9
        return self._memo("line", lambda: self._place_line(lab, line, width), lab,
                          (b[0] - e, b[1] - e, b[2] + e, b[3] + e), (line, width))

    def _overlap_cost(self, geom) -> float:
        return 100 * sum(1 for h in self.hard if geom.intersects(h)) + (0 if self.frame.contains(geom) else 1000)

    # --- point labels ---------------------------------------------------------
    def _place_point(self, lab: Label, px: float, py: float, r: float, width: float,
                    force: str | None = None, nudge=(0.0, 0.0), extra_below: float = 0.0) -> Label:
        """`extra_below`: height of a second line (e.g. an ancient name) under the first."""
        s = lab.style["size"] * PT
        asc, desc, gap = 0.72 * s, 0.22 * s + extra_below, 0.7
        d = r + gap
        diag = 0.75 * d
        cand = {
            "right": (px + d, py + 0.36 * s - extra_below / 2),
            "left": (px - d - width, py + 0.36 * s - extra_below / 2),
            "top-right": (px + diag, py - diag - extra_below),
            "bottom-right": (px + diag, py + diag + asc),
            "top-left": (px - diag - width, py - diag - extra_below),
            "bottom-left": (px - diag - width, py + diag + asc),
            "top": (px - width / 2, py - d - 0.22 * s * 0.4 - extra_below),
            "bottom": (px - width / 2, py + d + asc),
        }
        order = [force] if force else POINT_POSITIONS
        best = None
        for rank, name in enumerate(order):
            x, y = cand[name]
            x += nudge[0]; y += nudge[1]
            b = box(x - 0.3, y - asc - 0.3, x + width + 0.3, y + desc + 0.3)
            cost = self._cost(b)
            if cost is not None:
                cost += rank * 0.6
                if best is None or cost < best[0]:
                    best = (cost, name, x, y, b)
        if not force and (best is None or best[0] >= 25):
            # every close spot is on a line or a river: step a little further out, still clearly
            # beside its own dot, rather than write the name across the line
            far = 1.1
            for rank, name in enumerate(order):
                x, y = cand[name]
                dx = far if "right" in name else -far if "left" in name else 0.0
                dy = -far if name.startswith("top") else far if name.startswith("bottom") else 0.0
                x += nudge[0] + dx; y += nudge[1] + dy
                b = box(x - 0.3, y - asc - 0.3, x + width + 0.3, y + desc + 0.3)
                cost = self._cost(b)
                if cost is not None:
                    cost += rank * 0.6 + 6.0
                    if best is None or cost < best[0]:
                        best = (cost, name, x, y, b)
        if best is None:  # never drop an important label silently: take the least-bad spot
            lab.status = "overlap"
            options = []
            for name in order:
                x, y = cand[name]
                b = box(x, y - asc, x + width, y + desc)
                options.append((self._overlap_cost(b), name, x + nudge[0], y + nudge[1], b))
            best = min(options, key=lambda o: o[0])
            self.issues.append(f"label '{lab.text}' overlaps another feature")
        _, lab.position, lab.x, lab.y, lab.bbox = best
        self.hard.append(lab.bbox)
        return lab

    # --- area labels (regions, water) ---------------------------------------
    def _place_area(self, lab: Label, cx: float, cy: float, width: float,
                   within=None, search_mm: float = 30.0, n_lines: int = 1,
                   step: float = 2.0, quiet: bool = False, pad: float = 1.0,
                   margin: float = 0.3, avoid=None, strict: bool = False) -> Label:
        """Centre a (possibly multi-line) label near (cx, cy); y is the first baseline."""
        s = lab.style["size"] * PT
        asc, desc, lh = 0.72 * s, 0.22 * s, 1.2 * s
        block = asc + desc + (n_lines - 1) * lh
        inner = self._shrunk(within, margin) if within is not None else None
        avoid = [a for a in (avoid or []) if a is not None and not a.is_empty]
        best = None
        for dx in np.arange(-search_mm, search_mm + 0.1, step):
            for dy in np.arange(-search_mm, search_mm + 0.1, step):
                x, ymid = cx + dx, cy + dy
                y = ymid - block / 2 + asc
                b = box(x - width / 2 - pad, y - asc - pad, x + width / 2 + pad, y - asc + block + pad)
                if inner is not None and not inner.contains(b):
                    continue
                if any(b.intersects(a) for a in avoid):
                    continue
                cost = self._cost(b, strict)
                if cost is None:
                    continue
                cost += np.hypot(dx, dy) * 0.15
                if best is None or cost < best[0]:
                    best = (cost, x, y, b)
        if best is None:
            lab.status = "dropped"
            if not quiet:
                self.issues.append(f"no room for label '{lab.text}'")
            return lab
        _, lab.x, lab.y, lab.bbox = best
        lab.anchor = "middle"
        self.hard.append(lab.bbox)
        return lab

    # --- curved area labels (state names that follow the shape of the state) --------
    def _place_curved(self, lab: Label, poly, width: float, step: float = 1.5) -> Label:
        """Set a one-line name along the middle of a long or bent shape, like an atlas does.

        Slices across the shape at several angles give its middle line; the stretch of it that
        holds the whole name, with the letters' full height inside the shape and clear of every
        other label, becomes the baseline. Never placed partly outside the shape."""
        import shapely
        s = lab.style["size"] * PT
        asc, desc = 0.72 * s, 0.22 * s
        half = (asc + desc) / 2 + 0.35
        if poly.geom_type == "MultiPolygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        inner = self._shrunk(poly, half)
        if inner.is_empty:
            lab.status = "dropped"
            return lab
        need = width * 1.06 + 1.0
        c = polylabel(poly, tolerance=0.5)
        cx, cy = c.x, c.y
        ext = np.asarray(poly.exterior.coords)
        best = None
        for deg in range(-60, 61, 10):
            th = np.radians(deg)
            u = np.array([np.cos(th), np.sin(th)])
            v = np.array([-u[1], u[0]])
            along = (ext - [cx, cy]) @ u
            mids, prev = [], None
            for t in np.arange(along.min() + 0.5, along.max() - 0.5, step):
                p0 = np.array([cx, cy]) + u * t
                cut = LineString([tuple(p0 - v * 400), tuple(p0 + v * 400)]).intersection(poly)
                parts = [g for g in getattr(cut, "geoms", [cut]) if g.geom_type == "LineString" and not g.is_empty]
                if not parts:
                    if mids:
                        break
                    continue
                cand = [np.asarray(g.interpolate(0.5, normalized=True).coords[0]) for g in parts]
                ref = prev if prev is not None else np.array([cx, cy])
                mid = min(cand, key=lambda q: np.hypot(*(q - ref)))
                if prev is not None and np.hypot(*(mid - prev)) > step * 3:
                    break  # the middle jumped to another arm of the shape
                mids.append(mid)
                prev = mid
            if len(mids) < 3:
                continue
            line = _smooth(LineString(mids), rounds=3)
            L = line.length
            if L < need:
                continue
            for start in np.arange(0, L - need + 0.01, 1.0):
                win = substring(line, start, start + need)
                if not inner.contains(win):
                    continue
                co = np.asarray(win.coords)
                if co[-1][0] < co[0][0]:
                    co = co[::-1]  # left to right, so the name is never upside down
                d = np.diff(co, axis=0)
                ang = np.degrees(np.arctan2(d[:, 1], d[:, 0]))
                if np.abs(ang).max() > 65:
                    continue
                turn = np.abs(np.diff(np.unwrap(np.radians(ang)))).sum()
                if turn > np.radians(50):
                    continue
                foot = LineString(co).buffer(half, cap_style=2)
                cost = self._cost(foot, strict=True)
                if cost is None:
                    continue
                mid = LineString(co).interpolate(0.5, normalized=True)
                cost += abs(deg) * 0.02 + np.degrees(turn) * 0.03 + np.hypot(mid.x - cx, mid.y - cy) * 0.05
                if best is None or cost < best[0]:
                    best = (cost, co, foot)
        if best is None:
            lab.status = "dropped"
            return lab
        _, co, foot = best
        # the baseline sits a little below the middle line, so the letters are centred on it
        d = np.gradient(co, axis=0)
        d /= np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
        down = np.column_stack([-d[:, 1], d[:, 0]])
        base = co + down * (asc - desc) / 2
        u0, u1 = d[0], d[-1]
        lab.path = LineString([tuple(base[0] - u0 * 6)] + [tuple(p) for p in base] + [tuple(base[-1] + u1 * 6)])
        lab.bbox = foot
        mid = LineString(co).interpolate(0.5, normalized=True)
        lab.x, lab.y, lab.anchor = mid.x, mid.y, "middle"
        lab.status = "placed"
        lab.position = "curved"
        self.hard.append(foot)
        return lab

    # --- line labels (rivers) ------------------------------------------------
    def _place_line(self, lab: Label, line, width: float, _relaxed: bool = False) -> Label:
        s = lab.style["size"] * PT
        if line.geom_type == "MultiLineString":
            line = linemerge(line)
        parts = sorted(getattr(line, "geoms", [line]), key=lambda g: -g.length)
        need = width + 3.0
        best = None
        for part in parts[:3]:
            part = part.simplify(0.6)
            L = part.length
            if L < need:
                continue
            for start in np.arange(0, L - need, 1.5):
                seg = substring(part, start, start + need)
                c0, c1 = np.asarray(seg.coords[0]), np.asarray(seg.coords[-1])
                if c1[0] < c0[0]:
                    c0, c1 = c1, c0
                chord_len = float(np.hypot(*(c1 - c0)))
                straight = chord_len / seg.length
                if straight < (0.88 if _relaxed else 0.94):
                    continue
                # The label sits on a straight baseline (the chord) lifted just above the
                # river, so letters never bend. Only stretches that stay close to their
                # chord qualify, so the text still reads as belonging to the river.
                u = (c1 - c0) / chord_len
                n = np.array([u[1], -u[0]])  # page y points down, so this normal points up
                rel = np.asarray(seg.coords) - c0
                along = rel @ u
                across = rel @ n  # >0 = above the chord
                if across.max() - across.min() > (1.6 * s + 3.5 if _relaxed else 1.0 * s + 2.5):
                    continue
                angle = abs(np.degrees(np.arctan2(c1[1] - c0[1], c1[0] - c0[0])))
                angle = min(angle, 180 - angle)
                if angle > 75:  # near-vertical text is hard to read
                    continue
                asc, gap = 0.72 * s, 0.6
                x0, x1 = along.min() + 1.5, along.max() - 1.5
                # above the river (preferred), or below it
                for side, base, penalty in (("above", across.max() + gap + 0.15 * s, 0.0),
                                            ("below", across.min() - gap - asc, 0.8)):
                    a = c0 + n * base + u * x0
                    b = c0 + n * base + u * x1
                    # the drawn path runs a little past the text so no glyph is cut off
                    off = LineString([tuple(a - u * 4), tuple(b + u * 4)])
                    footprint = Polygon([tuple(a - n * 0.25 * s), tuple(b - n * 0.25 * s),
                                         tuple(b + n * (asc + 0.3)), tuple(a + n * (asc + 0.3))])
                    cost = self._cost(footprint)
                    if cost is None:
                        continue
                    cost += penalty + (1 - straight) * 20 + abs(start + need / 2 - L * 0.5) / L * 2 + angle / 12 \
                        + (across.max() - across.min()) * 0.5
                    if best is None or cost < best[0]:
                        best = (cost, off, footprint)
        if best is None and not _relaxed:  # a winding river: accept a less straight stretch
            return self._place_line(lab, line, width, _relaxed=True)
        if best is None:
            lab.status = "dropped"
            self.issues.append(f"no room for river label '{lab.text}'")
            return lab
        _, lab.path, lab.bbox = best
        self.hard.append(lab.bbox)
        return lab


def _smooth(line: LineString, rounds: int = 3) -> LineString:
    """Chaikin corner cutting, so text on a path flows without kinks."""
    pts = np.asarray(line.coords)
    for _ in range(rounds):
        q = 0.75 * pts[:-1] + 0.25 * pts[1:]
        r = 0.25 * pts[:-1] + 0.75 * pts[1:]
        pts = np.vstack([pts[:1], np.column_stack([q, r]).reshape(-1, 2), pts[-1:]])
    return LineString(pts)


def water_anchor(poly):
    """Point deep inside a water polygon (pole of inaccessibility)."""
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    p = polylabel(poly, tolerance=0.5)
    return p.x, p.y
