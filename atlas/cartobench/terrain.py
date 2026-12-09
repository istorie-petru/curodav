"""Terrain-derived layers. Currently: a reconstructed shoreline from a sea-level offset.

The method is a plain "bathtub" model: modern terrain that lies at or below
`modern sea level + offset` and is connected to the modern sea is treated as sea.
It ignores sedimentation, subsidence and tides, so its output is always
labelled `reconstructed`, never `attested`.
"""

from __future__ import annotations

import numpy as np
from contourpy import FillType, contour_generator
from PIL import Image
from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import packs


def load_dem(bbox, z: int):
    """Mosaic Terrarium tiles over bbox. Returns (elevation_m, lon_grid_fn, lat_grid_fn)."""
    xs, ys = packs.tile_range(bbox, z)
    rows = []
    for y in ys:
        row = []
        for x in xs:
            path = packs.pack_path("terrain_tiles", f"{z}/{x}/{y}.png")
            rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.float64)
            row.append(rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - 32768)
        rows.append(np.hstack(row))
    dem = np.vstack(rows)
    return dem, xs.start, ys.start


def _gaussian_blur(a: np.ndarray, sigma_px: float) -> np.ndarray:
    if sigma_px <= 0:
        return a
    r = int(3 * sigma_px)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_px) ** 2)
    k /= k.sum()
    pad = np.pad(a, r, mode="edge")
    out = np.apply_along_axis(lambda v: np.convolve(v, k, mode="valid"), 1, pad)
    return np.apply_along_axis(lambda v: np.convolve(v, k, mode="valid"), 0, out)


def ancient_sea(bbox, modern_sea, offset_m: float, z: int = 8, smooth_px: float = 3.5,
                min_area_deg2: float = 0.01):
    """Polygon of sea at `offset_m` above modern level, connected to `modern_sea`."""
    dem, tx0, ty0 = load_dem(bbox, z)
    dem = _gaussian_blur(dem, smooth_px)
    h, w = dem.shape
    gen = contour_generator(z=dem, fill_type=FillType.OuterOffset)
    polys = []
    for pts, offsets in zip(*gen.filled(-1e5, offset_m)):
        rings = [pts[offsets[i]:offsets[i + 1]] for i in range(len(offsets) - 1)]
        rings_ll = []
        for ring in rings:
            # pixel centre (col, row) -> tile coords -> lon/lat
            ll = [packs.tile_to_lonlat(tx0 + (c + 0.5) / 256, ty0 + (r + 0.5) / 256, z) for c, r in ring]
            rings_ll.append(ll)
        if len(rings_ll[0]) >= 4:
            p = Polygon(rings_ll[0], [r for r in rings_ll[1:] if len(r) >= 4]).buffer(0)
            if not p.is_empty:
                polys.append(p)
    low = unary_union(polys)
    seed = modern_sea.buffer(0.01)
    parts = getattr(low, "geoms", [low])
    connected = [p for p in parts if p.intersects(seed) and p.area >= min_area_deg2]
    sea = unary_union(connected + [modern_sea])
    # drop tiny islands produced by DEM noise
    def clean(p):
        holes = [i for i in p.interiors if Polygon(i).area >= min_area_deg2]
        return Polygon(p.exterior, holes)
    sea = unary_union([clean(p) for p in getattr(sea, "geoms", [sea])])
    return sea.buffer(0.03).buffer(-0.045).buffer(0.015).simplify(0.008, preserve_topology=True)


# --------------------------------------------------------------------------- hillshade

def auto_zoom(m_per_px: float, lat: float) -> int:
    import math
    z = math.log2(156543.0 * math.cos(math.radians(lat)) / max(m_per_px, 1.0))
    return int(min(9, max(3, round(z))))


def hypsometric_png(frame, out_png, ramp, px_per_mm: float = 2.0, z: int | None = None, opacity: float = 0.75):
    """Colours by height (a school atlas's greens, yellows and browns) for the map frame, as a PNG.
    `ramp`: [[metres, "#colour"], …] from low to high; nothing is drawn at or below sea level."""
    from PIL import Image as _Image
    elev, _, _ = _elevation(frame, px_per_mm, z)
    elev = _gaussian_blur(elev, 2.0)
    stops = np.array([float(e) for e, _ in ramp])
    cols = np.array([[int(c.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4)] for _, c in ramp], dtype=float)
    rgba = np.zeros(elev.shape + (4,), dtype=np.uint8)
    for k in range(3):
        rgba[..., k] = np.interp(elev, stops, cols[:, k]).astype(np.uint8)
    rgba[..., 3] = np.where(elev > 0, int(255 * opacity), 0).astype(np.uint8)
    _Image.fromarray(rgba, "RGBA").save(out_png, optimize=True)
    return out_png


def _elevation(frame, px_per_mm: float, z: int | None):
    """Heights (m) sampled at every page pixel of the map frame: (elev, metres per pixel, zoom)."""
    w, h = int(frame.w * px_per_mm), int(frame.h * px_per_mm)
    m_per_px = 1.0 / px_per_mm / frame.mm_per_m
    xs = frame.x + (np.arange(w) + 0.5) / px_per_mm
    ys = frame.y + (np.arange(h) + 0.5) / px_per_mm
    gx, gy = np.meshgrid(xs, ys)
    lon, lat = frame.page_to_lonlat(gx.ravel(), gy.ravel())
    lat_mid = float(np.median(lat))
    z = z or min(9, auto_zoom(m_per_px, lat_mid) + 1)  # one level finer than the page pixel
    vis = (float(lon.min()) - 0.5, float(lat.min()) - 0.5, float(lon.max()) + 0.5, float(lat.max()) + 0.5)
    packs.fetch_tiles(vis, z, log=lambda m: None)
    dem, tx0, ty0 = load_dem(vis, z)
    n = 2 ** z
    tx = (np.asarray(lon) + 180.0) / 360.0 * n
    ty = (1.0 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2.0 * n
    # bilinear sampling of the DEM
    fx_ = np.clip((tx - tx0) * 256 - 0.5, 0, dem.shape[1] - 1.001)
    fy_ = np.clip((ty - ty0) * 256 - 0.5, 0, dem.shape[0] - 1.001)
    x0i, y0i = fx_.astype(int), fy_.astype(int)
    dx, dy = fx_ - x0i, fy_ - y0i
    elev = (dem[y0i, x0i] * (1 - dx) * (1 - dy) + dem[y0i, x0i + 1] * dx * (1 - dy)
            + dem[y0i + 1, x0i] * (1 - dx) * dy + dem[y0i + 1, x0i + 1] * dx * dy).reshape(h, w)
    return elev, m_per_px, z


def hillshade_png(frame, out_png, px_per_mm: float = 2.0, z: int | None = None, exaggeration: float = 6.0,
                  strength: float = 0.4, color=(60, 56, 50), azimuth: float = 315.0, altitude: float = 45.0):
    """Shaded relief for the map frame, in page pixels, written as a transparent PNG.

    Only shadows are drawn (light areas stay transparent), and nothing over water, so it
    sits quietly over any fill. Returns (png path, metres per pixel, zoom used)."""
    from PIL import Image as _Image
    elev, m_per_px, z = _elevation(frame, px_per_mm, z)
    h, w = elev.shape
    elev = _gaussian_blur(elev, 1.5)
    dzdx = np.gradient(elev, axis=1) / m_per_px * exaggeration
    dzdy = -np.gradient(elev, axis=0) / m_per_px * exaggeration
    slope = np.arctan(np.hypot(dzdx, dzdy))
    aspect = np.arctan2(dzdy, -dzdx)
    az, alt = np.radians(360.0 - azimuth + 90.0), np.radians(altitude)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    shade = np.clip(shade, 0, 1)
    flat = np.sin(alt)  # brightness of flat ground: no shadow there
    dark = np.clip((flat - shade) / flat, 0, 1)
    alpha = (dark ** 0.8 * strength * 255).astype(np.uint8)
    alpha[elev <= 0] = 0  # sea, and land below sea level (Caspian, Dead Sea) stays clear
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2] = color
    rgba[..., 3] = alpha
    _Image.fromarray(rgba, "RGBA").save(out_png, optimize=True)
    return out_png, m_per_px, z
