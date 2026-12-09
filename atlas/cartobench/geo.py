"""Projection choice, framing, and the lon/lat -> page-millimetre transform."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pyproj import Transformer
from shapely import make_valid
from shapely.geometry import box
from shapely.ops import transform as shp_transform


def auto_projection(bbox) -> tuple[str, str]:
    """Rule from the plan: small areas -> Transverse Mercator; wide regions -> LCC; else LAEA."""
    lon0, lat0 = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    span_lon, span_lat = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if max(span_lon, span_lat) < 10:
        return (f"+proj=tmerc +lat_0={lat0:.4f} +lon_0={lon0:.4f} +k=1 +x_0=0 +y_0=0 "
                f"+datum=WGS84 +units=m +no_defs", f"Transverse Mercator, centred {lon0:.2f}°E")
    if span_lon > 1.3 * span_lat and 20 < abs(lat0) < 65:
        p1 = bbox[1] + span_lat / 6
        p2 = bbox[3] - span_lat / 6
        return (f"+proj=lcc +lat_1={p1:.3f} +lat_2={p2:.3f} +lat_0={lat0:.3f} +lon_0={lon0:.3f} "
                f"+datum=WGS84 +units=m +no_defs", "Lambert Conformal Conic")
    return (f"+proj=laea +lat_0={lat0:.4f} +lon_0={lon0:.4f} +datum=WGS84 +units=m +no_defs",
            "Lambert Azimuthal Equal Area")


@dataclass
class Frame:
    """Map frame on the page (mm) and the projection that fills it."""
    x: float
    y: float
    w: float
    h: float
    proj: str
    bbox: tuple

    def __post_init__(self):
        self._fwd = Transformer.from_crs("EPSG:4326", self.proj, always_xy=True)
        self._inv = Transformer.from_crs(self.proj, "EPSG:4326", always_xy=True)
        # densified bbox outline -> projected bounds
        b = self.bbox
        t = np.linspace(0, 1, 50)
        lons = np.concatenate([b[0] + (b[2] - b[0]) * t, np.full(50, b[2]), b[2] - (b[2] - b[0]) * t, np.full(50, b[0])])
        lats = np.concatenate([np.full(50, b[1]), b[1] + (b[3] - b[1]) * t, np.full(50, b[3]), b[3] - (b[3] - b[1]) * t])
        px, py = self._fwd.transform(lons, lats)
        minx, maxx, miny, maxy = px.min(), px.max(), py.min(), py.max()
        # one scale for both axes (never stretch); centre the area in the frame
        self.mm_per_m = min(self.w / (maxx - minx), self.h / (maxy - miny))
        self.cx, self.cy = (minx + maxx) / 2, (miny + maxy) / 2

    # projected metres -> page mm
    def _to_page(self, x, y):
        x = np.asarray(x); y = np.asarray(y)
        return (self.x + self.w / 2 + (x - self.cx) * self.mm_per_m,
                self.y + self.h / 2 - (y - self.cy) * self.mm_per_m)

    def lonlat_to_page(self, lon, lat):
        return self._to_page(*self._fwd.transform(lon, lat))

    def page_to_lonlat(self, x, y):
        mx = (np.asarray(x) - self.x - self.w / 2) / self.mm_per_m + self.cx
        my = -(np.asarray(y) - self.y - self.h / 2) / self.mm_per_m + self.cy
        return self._inv.transform(mx, my)

    @property
    def rect(self):
        return box(self.x, self.y, self.x + self.w, self.y + self.h)

    def visible_lonlat_bbox(self, margin_deg: float = 0.3):
        xs = np.linspace(self.x, self.x + self.w, 30)
        ys = np.linspace(self.y, self.y + self.h, 30)
        gx, gy = np.meshgrid(xs, ys)
        lon, lat = self.page_to_lonlat(gx.ravel(), gy.ravel())
        return (lon.min() - margin_deg, lat.min() - margin_deg, lon.max() + margin_deg, lat.max() + margin_deg)

    def project(self, geom, clip: bool = True):
        """lon/lat geometry -> page-mm geometry, clipped to the frame."""
        # long straight edges (clip boxes, coarse borders) must follow the projection's curves
        import shapely
        geom = shapely.segmentize(geom, 0.5)
        g = shp_transform(lambda x, y, z=None: self.lonlat_to_page(x, y), geom)
        if not g.is_valid:
            g = make_valid(g)
        return g.intersection(self.rect) if clip else g

    def km_per_mm(self) -> float:
        return 1 / self.mm_per_m / 1000
