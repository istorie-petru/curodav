"""Vectors as Captures keeps them: float32 bytes in SQLite, always of length 1, so a dot product is the cosine similarity.

numpy does the sums when it is installed (the "ai" extra); without it the same answers come from plain Python, slower, which is
enough for the tests and for a server that has the vectors but not the extra.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import math
from array import array
from collections.abc import Sequence

try:
    import numpy as np
except ImportError:  # the "ai" extra is not installed
    np = None


def pack(values: Sequence[float]) -> bytes:
    """`values` scaled to length 1, as float32 bytes."""
    size = math.sqrt(sum(float(v) * float(v) for v in values)) or 1.0
    return array("f", (float(v) / size for v in values)).tobytes()


def unpack(blob: bytes) -> list[float]:
    found = array("f")
    found.frombytes(blob)
    return list(found)


class Bank:
    """Many vectors made ready once, to be asked many times (people gathering asks once per face)."""

    def __init__(self, blobs: list[tuple[object, bytes]]):
        self.keys = [k for k, _ in blobs]
        if np is not None and blobs:
            self.matrix = np.frombuffer(b"".join(b for _, b in blobs), dtype=np.float32).reshape(len(blobs), -1)
        else:
            self.matrix = [unpack(b) for _, b in blobs]

    def top(self, query: Sequence[float], least: float, limit: int) -> list[tuple[object, float]]:
        if not self.keys:
            return []
        wanted = unpack(pack(query))
        if np is not None:
            scores = self.matrix @ np.asarray(wanted, dtype=np.float32)
            order = np.argsort(-scores)[:limit]
            return [(self.keys[i], float(scores[i])) for i in order if scores[i] >= least]
        scored = [(key, sum(a * b for a, b in zip(row, wanted))) for key, row in zip(self.keys, self.matrix)]
        return [s for s in sorted(scored, key=lambda s: -s[1]) if s[1] >= least][:limit]


def top(query: Sequence[float], blobs: list[tuple[str, bytes]], least: float, limit: int) -> list[tuple[str, float]]:
    """The keys whose vectors are at least `least` alike to `query` (cosine), most alike first, at most `limit`."""
    return Bank(blobs).top(query, least, limit)


def pairs(blobs: list[tuple[str, bytes]], least: float, chunk: int = 1024) -> list[tuple[str, str, float]]:
    """Every pair of keys at least `least` alike, each pair once. In chunks, so a large library never needs an n×n matrix at once."""
    found: list[tuple[str, str, float]] = []
    if len(blobs) < 2:
        return found
    if np is not None:
        matrix = np.frombuffer(b"".join(b for _, b in blobs), dtype=np.float32).reshape(len(blobs), -1)
        for start in range(0, len(blobs), chunk):
            scores = matrix[start:start + chunk] @ matrix.T
            rows, cols = np.nonzero(scores >= least)
            for r, c in zip(rows.tolist(), cols.tolist()):
                if start + r < c:
                    found.append((blobs[start + r][0], blobs[c][0], float(scores[r, c])))
        return found
    values = [unpack(b) for _, b in blobs]
    for i in range(len(values)):
        for j in range(i + 1, len(values)):
            score = sum(a * b for a, b in zip(values[i], values[j]))
            if score >= least:
                found.append((blobs[i][0], blobs[j][0], score))
    return found
