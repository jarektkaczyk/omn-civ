"""Hex values from the global grids (`_grids` interim): people, built-up land, night lights, climate, roads, wells,
protected land. Every list has one entry per hex of the world grid; hexes that are not Omani land hold None.

A raster pixel belongs to the hex under its centre. People, built-up surface and wells are sums per hex; night lights
are the mean of the pixels inside the hex; climate grids (1 km) take the mean of the grid values under the hex's 7 sample points.
"""

from __future__ import annotations

import math

from ..core.geo import Albers, MapProjection, Shape, ShapeIndex
from ..core.hexgrid import SQRT3, HexGrid
from ..core.store import load_interim, save_interim
from .world import douglas_peucker, hex_lattice

REQUIRES = ["_world", "om_osm", "om_geo_worldpop", "om_geo_ghsl", "om_geo_viirs", "om_geo_climate"]
PRODUCES = ["_grids"]

PROTECTED_LATTICE_KM = 1.5


def pixel_cells(grid: HexGrid, proj: MapProjection, head: dict, rows, owner, reducer):
    """Run `reducer(i, value)` for every pixel whose centre lies in an Omani land hex."""
    lon0, top, step = head["lon0"], head["lat_top"], head["step"]
    for r, row in enumerate(rows):
        lat = top - (r + 0.5) * step
        for c, v in enumerate(row):
            if v is None:
                continue
            x, y = proj(lon0 + (c + 0.5) * step, lat)
            i = grid.cell_at(x, y)
            if i >= 0 and owner[i] >= 0:
                reducer(i, v)


def nearest_valid(rows, r, c, reach=4):
    """The grid value at (r, c), or the nearest valid one within `reach` pixels (coastal pixels of a climate grid are sea)."""
    nr, nc = len(rows), len(rows[0])
    for d in range(reach + 1):
        best = None
        for rr in range(r - d, r + d + 1):
            for cc in range(c - d, c + d + 1):
                if max(abs(rr - r), abs(cc - c)) != d or not (0 <= rr < nr and 0 <= cc < nc) or rows[rr][cc] is None:
                    continue
                dist = (rr - r) ** 2 + (cc - c) ** 2
                if best is None or dist < best[0]:
                    best = (dist, rows[rr][cc])
        if best:
            return best[1]
    return None


def build() -> None:
    world = load_interim("_world")
    gp = world["grid"]
    grid = HexGrid(gp["radius"], gp["cols"], gp["rows"])
    proj = MapProjection(world["projection"]["min_x"], world["projection"]["max_y"], world["projection"]["margin"])
    owner = world["owner"]
    n = len(owner)
    hex_km2 = 1.5 * SQRT3 * grid.radius * grid.radius
    land = [i for i in range(n) if owner[i] >= 0]
    out: dict = {"hex_km2": hex_km2}

    def zeros():
        return [0.0] * n

    def only_land(vals, none_if_zero=False):
        return [vals[i] if owner[i] >= 0 else None for i in range(n)]

    # --- WorldPop: people per hex
    wp = load_interim("om_geo_worldpop")
    for y, rows in wp["years"].items():
        acc = zeros()

        def add(i, v, acc=acc):
            acc[i] += v

        pixel_cells(grid, proj, wp, rows, owner, add)
        out[f"pop_{y}"] = [round(acc[i], 1) if owner[i] >= 0 else None for i in range(n)]
    print(f"    WorldPop sums: " + ", ".join(f"{y}: {sum(v for v in out[f'pop_{y}'] if v):,.0f}" for y in wp["years"]))

    # --- GHSL: built-up surface (m2) per hex
    gh = load_interim("om_geo_ghsl")
    for y, rows in gh["years"].items():
        acc = zeros()

        def add(i, v, acc=acc):
            acc[i] += v

        pixel_cells(grid, proj, gh, rows, owner, add)
        out[f"built_{y}"] = [round(acc[i]) if owner[i] >= 0 else None for i in range(n)]
    print(f"    GHSL built-up (km2): " + ", ".join(f"{y}: {sum(v for v in out[f'built_{y}'] if v) / 1e6:,.0f}" for y in gh["years"]))

    # --- VIIRS: mean radiance per hex, one list per year
    vi = load_interim("om_geo_viirs")
    for y, rows in vi["years"].items():
        s, k = zeros(), [0] * n

        def add(i, v, s=s, k=k):
            s[i] += max(v, 0)  # the grid carries small negative noise over dark land
            k[i] += 1

        pixel_cells(grid, proj, vi, rows, owner, add)
        out[f"lights_{y}"] = [round(s[i] / k[i], 2) if owner[i] >= 0 and k[i] else None for i in range(n)]

    # --- CHELSA climate: nearest valid grid value at the 7 sample points
    wc = load_interim("om_geo_climate")
    offsets = [(0.0, 0.0)] + [(0.6 * grid.radius * math.cos(math.radians(60 * k - 30)),
                               0.6 * grid.radius * math.sin(math.radians(60 * k - 30))) for k in range(6)]
    for key, rows in wc["grids"].items():
        vals = [None] * n
        for i in land:
            cx, cy = grid.center(*grid.col_row(i))
            got = []
            for dx, dy in offsets:
                lon, lat = proj.inverse(cx + dx, cy + dy)
                r, c = int((wc["lat_top"] - lat) / wc["step"]), int((lon - wc["lon0"]) / wc["step"])
                v = nearest_valid(rows, r, c, reach=8)
                if v is not None:
                    got.append(v)
            vals[i] = round(sum(got) / len(got), 2) if got else None
        out[f"clim_{key}"] = vals

    # --- OpenStreetMap: road length, wells, protected land
    osm = load_interim("om_osm")
    road_km = zeros()
    for w in osm["ways"]:
        if w["layer"] == "road" and "line" in w:
            pts = [proj(lon, lat) for lon, lat in w["line"]]
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                d = math.hypot(x1 - x0, y1 - y0)
                steps = max(1, math.ceil(d / 1.0))
                for s in range(steps):
                    t = (s + 0.5) / steps
                    i = grid.cell_at(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
                    if i >= 0 and owner[i] >= 0:
                        road_km[i] += d / steps
    out["road_km"] = [round(road_km[i], 2) if owner[i] >= 0 else None for i in range(n)]
    wells = zeros()
    for nd in osm["nodes"]:
        if nd["layer"] == "well":
            x, y = proj(nd["lon"], nd["lat"])
            i = grid.cell_at(x, y)
            if i >= 0 and owner[i] >= 0:
                wells[i] += 1
    out["wells"] = [int(wells[i]) if owner[i] >= 0 else None for i in range(n)]

    rings = []
    for rec in osm["relations"] + osm["ways"]:
        if rec["layer"] != "protected":
            continue
        for ring in rec.get("rings") or ([rec["ring"]] if "ring" in rec else []):
            pts = [proj(lon, lat) for lon, lat in ring]
            if len(pts) > 12:
                pts = douglas_peucker(pts, 0.2)
            if len(pts) >= 4:
                rings.append(pts)
    shapes = [Shape([r]) for r in rings]
    idx = ShapeIndex(shapes, cell_km=40)
    lattice = hex_lattice(grid.radius, PROTECTED_LATTICE_KM)
    prot = [None] * n
    for i in land:
        cx, cy = grid.center(*grid.col_row(i))
        hit = sum(1 for ox, oy in lattice if idx.locate(cx + ox, cy + oy) >= 0)
        prot[i] = round(hit / len(lattice), 3)
    out["protected"] = prot
    out["notes"] = [f"{len(rings)} protected-area rings from OpenStreetMap"]
    save_interim("_grids", out)
    print(f"    {len(rings)} protected-area rings; {sum(1 for v in prot if v)} hexes touch one")
