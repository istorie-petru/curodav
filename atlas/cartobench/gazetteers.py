"""Place gazetteers: where a place name gets its coordinates.

Every gazetteer answers `search(name, bbox, period, country)` with candidates, best first:
    {"source", "id", "title", "lat", "lon", "precision", "uri", "description", "score"}

  pleiades       local dump, ancient world, stable IDs (default)
  natural_earth  local, modern towns: good for medieval and later towns that still exist
  whg            World Historical Gazetteer (online, free token): places of every period
  geonames       GeoNames (online, free username): modern and historical toponyms

Online answers are saved in the project's resolved.yaml, so builds stay offline and
reproducible; nothing is fetched again unless you run `carto resolve --refresh`.
"""

from __future__ import annotations

import csv
import gzip
import json
import math
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from functools import lru_cache

from . import __version__, packs, secrets

def _user_agent() -> str:
    """WHG asks clients to identify themselves; add a contact with `carto config contact <email>`."""
    from . import userdata
    contact = userdata.load().get("contact")
    return f"Cartobench/{__version__} (desktop historical map builder{'; ' + contact if contact else ''})"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[\[\]\?\(\)\.,’'‘ʼ]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def _in(bbox, lon, lat, pad=0.0) -> bool:
    return bbox is None or (bbox[0] - pad <= lon <= bbox[2] + pad and bbox[1] - pad <= lat <= bbox[3] + pad)


# --------------------------------------------------------------------------- Pleiades

SETTLEMENT_TYPES = {"settlement", "urban", "city", "town", "settlement-modern", "fort", "port", "polis",
                    "archaeological-site", "tell", "station", "village"}


@lru_cache(maxsize=1)
def _pleiades_index():
    idx: dict[str, list[dict]] = {}
    by_id: dict[int, dict] = {}
    with gzip.open(packs.pack_path("pleiades", "pleiades-places-latest.csv.gz"), "rt", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if not row["reprLat"]:
                continue
            by_id[int(row["id"])] = row
            variants = set()
            for part in row["title"].split("/"):
                for v in (part, re.sub(r"\(.*?\)", "", part)):
                    if norm(v):
                        variants.add(norm(v))
            for v in variants:
                idx.setdefault(v, []).append(row)
    return idx, by_id


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _pleiades_score(row, bbox, period, name) -> float:
    lat, lon = float(row["reprLat"]), float(row["reprLong"])
    score = 0.0
    variants = row["title"].split("/")
    if norm(re.sub(r"\(.*?\)", "", variants[0])) == norm(name):
        score += 1.0
    if any(norm(v) == norm(name) and "?" in v for v in variants):
        score -= 2.0
    if _in(bbox, lon, lat):
        score += 3
    types = {t.strip() for t in row["featureTypes"].split(",")}
    if types & SETTLEMENT_TYPES:
        score += 2
    if types & {"urban", "city"}:
        score += 1
    if row["locationPrecision"] == "precise":
        score += 0.5
    if period:
        lo, hi = _num(row["minDate"]), _num(row["maxDate"])
        if lo is not None and hi is not None and lo <= period[1] and hi >= period[0]:
            score += 2
    n = len([c for c in (row["connectsWith"] + "," + row["hasConnectionsWith"]).split(",") if c.strip()])
    return score + 0.6 * math.log1p(n)


def _pleiades_record(row, score=0.0) -> dict:
    return {"source": "pleiades", "id": int(row["id"]), "title": row["title"],
            "lat": float(row["reprLat"]), "lon": float(row["reprLong"]),
            "precision": row["locationPrecision"], "uri": f"https://pleiades.stoa.org/places/{row['id']}",
            "description": row["featureTypes"] or "", "score": round(score, 2),
            "from": _num(row["minDate"]), "to": _num(row["maxDate"]),
            "periods": ", ".join(k.strip() for k in row["timePeriodsKeys"].split(",")[:4] if k.strip())}


def pleiades_search(name, bbox=None, period=None, country=None) -> list[dict]:
    idx, _ = _pleiades_index()
    rows = idx.get(norm(name), [])
    ranked = sorted(rows, key=lambda r: -_pleiades_score(r, bbox, period, name))
    return [_pleiades_record(r, _pleiades_score(r, bbox, period, name)) for r in ranked]


def pleiades_by_id(pid: int) -> dict | None:
    _, by_id = _pleiades_index()
    row = by_id.get(int(pid))
    return _pleiades_record(row) if row else None


def pleiades_close_names(name, n=5) -> list[str]:
    import difflib
    idx, _ = _pleiades_index()
    return difflib.get_close_matches(norm(name), idx.keys(), n=n, cutoff=0.75)


# --------------------------------------------------------------------------- Natural Earth towns

@lru_cache(maxsize=1)
def _ne_towns():
    return json.loads(packs.pack_path("natural_earth", "ne_10m_populated_places.geojson").read_text())["features"]


def natural_earth_search(name, bbox=None, period=None, country=None) -> list[dict]:
    want = norm(name)
    out = []
    for f in _ne_towns():
        pr = f["properties"]
        names = {pr.get("NAME"), pr.get("NAMEASCII"), *(pr.get("NAMEALT") or "").split("|")}
        if want not in {norm(n) for n in names if n}:
            continue
        if country and norm(country) != norm(pr.get("ADM0NAME") or ""):
            continue
        lon, lat = pr["LONGITUDE"], pr["LATITUDE"]
        score = (3 if _in(bbox, lon, lat) else 0) + (10 - min(pr.get("SCALERANK", 10), 10)) * 0.2
        out.append({"source": "natural_earth", "id": f"{pr['NAME']}|{pr['ADM0NAME']}",
                    "title": f"{pr['NAME']}, {pr['ADM0NAME']}", "lat": lat, "lon": lon,
                    "precision": "modern town", "uri": "https://www.naturalearthdata.com/",
                    "description": "modern town", "score": round(score, 2)})
    return sorted(out, key=lambda r: -r["score"])


# --------------------------------------------------------------------------- online helpers

def _http_json(url: str, data: dict | None = None, retries: int = 3):
    body = json.dumps(data).encode() if data is not None else None
    headers = {"User-Agent": _user_agent(), "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=body, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (429, 502, 503, 504) and attempt < retries:
                time.sleep(float(e.headers.get("Retry-After") or 2 ** attempt))
                continue
            # never include the URL: it may carry a token
            if e.code in (401, 403):
                raise OnlineError("the service rejected the token (invalid, expired or not yet activated). "
                                  "Make a new one on the service's profile page and run `carto token set <name>`"
                                  ) from None
            raise OnlineError(f"server answered {e.code} {e.reason}") from None
        except urllib.error.URLError as e:
            if attempt < retries:
                time.sleep(2 ** attempt)
                continue
            raise OnlineError(f"could not reach the server ({e.reason})") from None


class OnlineError(Exception):
    pass


# --------------------------------------------------------------------------- World Historical Gazetteer

WHG_URL = "https://whgazetteer.org/reconcile"


def _whg_query(name, bbox, period, country) -> dict:
    q: dict = {"query": name, "limit": 8, "mode": "fuzzy"}
    if country:
        q["countries"] = [country.upper()] if len(country) == 2 else []
    if bbox:
        w, s, e, n = bbox
        q["bounds"] = {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}
    if period:
        q["start"], q["end"] = int(period[0]), int(period[1])
        q["undated"] = True  # keep places without dates; dated ones must overlap the period
    return q


def whg_search_many(names: list[str], bbox=None, period=None, country=None) -> dict[str, list[dict]]:
    """Up to 50 names per request (the API's batch limit)."""
    token = secrets.require("whg")
    out: dict[str, list[dict]] = {}
    for i in range(0, len(names), 50):
        chunk = names[i:i + 50]
        queries = {f"q{j}": _whg_query(n, bbox, period, country) for j, n in enumerate(chunk)}
        url = f"{WHG_URL}?{urllib.parse.urlencode({'token': token})}"
        res = _http_json(url, {"queries": queries})
        for j, n in enumerate(chunk):
            cands = []
            for c in (res.get(f"q{j}", {}) or {}).get("result", []):
                pt = c.get("repr_point")
                if not c.get("has_geom") or not pt:
                    continue
                cands.append({"source": "whg", "id": c.get("id"), "title": c.get("name"),
                              "lat": float(pt[1]), "lon": float(pt[0]), "precision": "whg representative point",
                              "uri": f"https://whgazetteer.org/entity/{c.get('id')}/",
                              "description": "; ".join(filter(None, [c.get("description") or "",
                                                                     ", ".join(c.get("ccodes") or [])])),
                              "score": float(c.get("score") or 0) / 20})  # 0-100 -> 0-5, like the others
            out[n] = cands
    return out


def whg_search(name, bbox=None, period=None, country=None) -> list[dict]:
    return whg_search_many([name], bbox, period, country).get(name, [])


# --------------------------------------------------------------------------- GeoNames

GEONAMES_URL = "http://api.geonames.org/searchJSON"


def geonames_search(name, bbox=None, period=None, country=None) -> list[dict]:
    user = secrets.require("geonames")
    params = {"name_equals": name, "maxRows": 10, "username": user, "style": "MEDIUM",
              "orderby": "relevance"}
    params_list = list(params.items()) + [("featureClass", "P"), ("featureClass", "A"), ("featureClass", "S")]
    if country and len(country) == 2:
        params_list.append(("country", country.upper()))
    if bbox:
        params_list += [("west", bbox[0]), ("south", bbox[1]), ("east", bbox[2]), ("north", bbox[3])]
    res = _http_json(f"{GEONAMES_URL}?{urllib.parse.urlencode(params_list)}")
    if "status" in res:  # GeoNames reports errors in the body
        raise OnlineError(res["status"].get("message", "GeoNames error"))
    out = []
    for k, g in enumerate(res.get("geonames", [])):
        out.append({"source": "geonames", "id": g.get("geonameId"), "title": f"{g.get('name')}, {g.get('countryName', '')}",
                    "lat": float(g["lat"]), "lon": float(g["lng"]), "precision": "geonames point",
                    "uri": f"https://www.geonames.org/{g.get('geonameId')}",
                    "description": g.get("fcodeName", ""), "score": round(5 - 0.3 * k, 2)})
    return out


SEARCH = {"pleiades": pleiades_search, "natural_earth": natural_earth_search,
          "whg": whg_search, "geonames": geonames_search}
ONLINE = {"whg", "geonames"}
CREDIT = {"whg": "whg", "geonames": "geonames", "pleiades": "pleiades", "natural_earth": "natural_earth"}
