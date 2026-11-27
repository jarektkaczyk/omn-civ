"""The map itself: hex grid, land and water, relief, land cover, governorates, wilayats, wadis and lakes of Oman.

Also saves interim "_world" (grid + projection + per-cell governorate/wilayat/water/cover) so the other builders can
drop their data onto the same hexes.
"""

from __future__ import annotations

import math
import re
from collections import Counter, deque

from ..core.geo import MAP_ALBERS, MAP_LAT, MAP_LON, Albers, MapProjection, Shape, ShapeIndex
from ..core.hexgrid import SQRT3, HexGrid
from ..core.store import load_interim, save_interim, write_web
from ..sources._om_units import GOVERNORATES, wilayat_codes

REQUIRES = ["om_osm", "om_geo_ne", "om_geo_etopo", "om_geo_worldcover", "om_geo_land", "om_geo_ghsl"]
PRODUCES = ["_world", "world.json"]

HEX_RADIUS_KM = 5.0
MARGIN_KM = 0.0  # the map window (core.geo MAP_LON / MAP_LAT) already holds the neighbours and the sea

# Cell owner codes (besides governorate index >= 0)
WATER, FOREIGN = -1, -2

# --- tables (written to world.json so the frontend and the Almanac read one definition) --------------------------

LAND, OCEAN, COAST, LAKE = range(4)
TIDAL_SEA_SHARE = 0.5  # share of ETOPO samples below 0 m that keeps a sea-centred hex as water
COAST_DEPTH_M = -50  # shallower than this, or next to land: coastal water
LAKE_SHARE = 0.5  # WorldCover water share of a hex's land points that makes it a lake hex
WATER_TABLE = [
    {"id": LAND, "name": "Land", "rule": "At least 4 of the hex's 7 sample points (centre + 6) lie inside a wilayat "
     "outline (OpenStreetMap) or a neighbouring country (Natural Earth) and at or above sea level (ETOPO 2022)."},
    {"id": OCEAN, "name": "Open sea", "color": "#1d3f63", "rule": "Sea deeper than 50 m and not next to land."},
    {"id": COAST, "name": "Coastal water", "color": "#2b6790", "rule": "Sea next to a land hex, or shallower than 50 m "
     "(ETOPO 2022 mean)."},
    {"id": LAKE, "name": "Lake", "color": "#3a80b0", "rule": "At least half of the hex's land-cover points are "
     "permanent water (ESA WorldCover 2021) and the water surface is above sea level (ETOPO 2022)."},
]
WATER_NOTE = (
    "Wilayat outlines (OpenStreetMap) run out to sea along some coasts, so every sample point also needs ETOPO 2022 "
    "elevation of 0 m or more to count as land. A sea hex whose ETOPO 2022 mean is above sea level (and under half of "
    "its samples below it) becomes land when at least 4 of its 6 neighbours are land; it takes the neighbours' "
    "majority owner. A sea hex's elevation is the mean of its ETOPO samples below sea level (its water depth)."
)

FLAT, HILLS, MOUNTAINS, PEAKS = range(4)
LAND_MIN_ALT_M = -30  # ETOPO samples below this inside a land hex are treated as sea floor
HILLS_STD_M, MOUNTAINS_STD_M, MOUNTAINS_MEAN_M, PEAKS_MAX_M = 35.0, 110.0, 900.0, 2000.0
RELIEF_TABLE = [
    {"id": FLAT, "name": "Flat", "rule": f"Elevation standard deviation inside the hex under {HILLS_STD_M:g} m: "
     "gravel plains, salt flats, coastal plain."},
    {"id": HILLS, "name": "Hills", "rule": f"Elevation standard deviation of {HILLS_STD_M:g} m or more: dunes, "
     "wadi-cut uplands, low ridges."},
    {"id": MOUNTAINS, "name": "Mountains", "rule": f"Elevation standard deviation of {MOUNTAINS_STD_M:g} m or more, "
     f"or mean elevation of {MOUNTAINS_MEAN_M:,.0f} m or more: the Hajar and the Dhofar escarpment."},
    {"id": PEAKS, "name": "Peaks", "rule": f"Mountains whose highest sample reaches {PEAKS_MAX_M:,.0f} m: Jebel "
     "Shams, Jebel Akhdar, the Samhan range."},
]
RELIEF_NOTE = (
    "From ETOPO 2022 samples (15 arc-second, about 460 m by 410 m, roughly 200 per hex) at -30 m or higher, so "
    "sea floor does not count; all samples are used if none qualify. Water hexes are always flat. "
    "A hex whose lower 60% of samples is flat lowland (spread under 15 m, under 300 m) is eased one class."
)

URBAN_MIN_PCT = 28
BUILT_URBAN_SHARE = 0.05  # a hex whose GHSL built-up surface is this share of its area is drawn as built-up land
# id, key, name, colour, WorldCover codes, rule. Ids are fixed by docs/DATA_CONTRACTS.md.
COVER = [
    (1, "forest_deciduous", "Woodland", "#6f8a3c", [10], "Tree cover (WorldCover 10) is the largest group: "
     "acacia and ghaf woodland, the Dhofar khareef woodland, date palm groves."),
    (4, "scrub", "Scrub", "#a99f66", [20], "Shrubland (WorldCover 20) is the largest group."),
    (5, "grassland", "Highland grass", "#a8b45e", [30, 100], "Grassland (30) or moss and lichen (100) is the "
     "largest group in a hex 900 m or higher."),
    (6, "pasture", "Steppe and pasture", "#b3b26a", [30], "Grassland (WorldCover 30) is the largest group in a "
     "hex under 900 m: the Dhofar plains in the monsoon season, wadi pasture."),
    (7, "cropland", "Farmland", "#a9b45a", [40], "Cropland (WorldCover 40) is the largest group: the Batinah coast "
     "farms, the oases, Salalah plain."),
    (8, "wetland", "Mangrove and wetland", "#4f8a6e", [90, 95], "Herbaceous wetland (90) or mangroves (95) is the "
     "largest group."),
    (9, "urban", "Built-up", "#8a8378", [50], f"Built-up land (WorldCover 50) is {URBAN_MIN_PCT}% or more of the "
     "hex's land, whatever else is there."),
    (10, "barren", "Desert and bare rock", "#cdb68a", [60], "Bare or sparse vegetation (60: sand, gravel, rock, "
     "salt flats) is the largest group."),
]
COVER_NOTE = (
    "From ESA WorldCover 2021 (read at 1/375 degree, about 300 m by 275 m), sampled on a 450 m lattice inside each "
    "hex (about 320 points). Water and no-data points are ignored; shares are of the remaining land points, rounded "
    "to whole percent, and the built-up threshold is applied to the rounded share. Neighbouring countries get a cover "
    "class for the map art; their shares (pct) stay 0."
)
WC_GROUPS = {"forest": (10,), "scrub": (20,), "grass": (30, 100), "crop": (40,), "wetland": (90, 95),
             "barren": (60,), "ice": (70,)}
GROUP_ID = {"forest": 1, "scrub": 4, "crop": 7, "wetland": 8, "barren": 10, "ice": 10}
URBAN_ID = 9
MOUNTAIN_GRASS_M = 900
PCT = {"forest": (10,), "crop": (40,), "pasture": (), "grass": (), "shrub": (20,), "wetland": (90, 95),
       "developed": (50,)}
LATTICE_KM = 0.45

# Wadis: OpenStreetMap waterways with a name; a name counts when its lines add up to this many km.
WADI_MIN_KM = 35.0
LAKE_MIN_KM2 = 1.0  # lakes need FOREIGN_LAKE_MIN_KM2 abroad
FOREIGN_LAKE_MIN_KM2 = 4.0
OUTLINE_TOL_KM = 0.25  # simplification of the OpenStreetMap outlines before point-in-polygon tests
LAND_TOL_KM = 0.03  # simplification of the land polygons (the coast); fjords and reclaimed land need it fine
OUTLINE_RES_KM = 0.15  # raster step for islands, reclaimed land and inlets drawn over the hexes
SPIT_MIN_KM2 = 0.04
BAY_MIN_KM2 = 0.08


def classify_relief(mean: float, std: float, emax: float) -> int:
    if std >= MOUNTAINS_STD_M or mean >= MOUNTAINS_MEAN_M:
        return PEAKS if emax >= PEAKS_MAX_M else MOUNTAINS
    if std >= HILLS_STD_M:
        return HILLS
    return FLAT


def is_valley_floor(samples: list) -> bool:
    """True when the lower 60% of a hex's land samples is flat lowland (within 15 m, under 300 m): the hex is mostly
    valley floor even if a scarp at its edge makes the whole hex's spread look hilly."""
    if len(samples) < 10:
        return False
    v = sorted(samples)
    lo = v[: max(3, int(len(v) * 0.6))]
    return lo[-1] < 300 and lo[-1] - lo[0] < 15


def dominant_cover(counts: Counter, land: int, elev: float) -> int:
    """Cover id for a hex from its WorldCover class counts (land = points that are not water or no-data)."""
    if not land:
        return 0
    if round(100 * counts[50] / land) >= URBAN_MIN_PCT:  # same rounding as pct.developed
        return URBAN_ID
    best, best_n = None, 0
    for g, codes in WC_GROUPS.items():  # dict order breaks ties
        n = sum(counts[c] for c in codes)
        if n > best_n:
            best, best_n = g, n
    if best is None:
        return 0  # only built-up land below the urban threshold
    if best == "grass":
        return 5 if elev >= MOUNTAIN_GRASS_M else 6
    return GROUP_ID[best]


def land_pct(counts: Counter, land: int, elev: float) -> dict[str, int]:
    """Shares (0..100) of a hex's land points. WorldCover grassland counts as pasture below MOUNTAIN_GRASS_M and as
    grass above it."""
    out = {k: round(100 * sum(counts[c] for c in codes) / land) for k, codes in PCT.items()}
    grass = round(100 * (counts[30] + counts[100]) / land)
    out["grass" if elev >= MOUNTAIN_GRASS_M else "pasture"] = grass
    return out


def arabic_key(s: str) -> str:
    """Spelling-insensitive key of an Arabic name: no 'wilaya', no spaces or marks, one alef, ya and ha form."""
    s = s.replace("\u0648\u0644\u0627\u064a\u0629", "")
    s = re.sub(r"[\s\u064b-\u0652]", "", s)
    for a, b in (("\u0623", "\u0627"), ("\u0625", "\u0627"), ("\u0622", "\u0627"), ("\u0649", "\u064a"), ("\u0629", "\u0647")):
        s = s.replace(a, b)
    return s


# --- geometry helpers -------------------------------------------------------------------------------------------


def inscribed_window(albers: Albers, lon=MAP_LON, lat=MAP_LAT, n: int = 200) -> tuple[float, float, float, float]:
    """(min_x, min_y, max_x, max_y) in Albers km of the largest axis-aligned rectangle inside the lon/lat window
    (its edges sampled `n` times), so every map hex lies where the gridded sources have data."""
    west = [albers(lon[0], lat[0] + (lat[1] - lat[0]) * k / n)[0] for k in range(n + 1)]
    east = [albers(lon[1], lat[0] + (lat[1] - lat[0]) * k / n)[0] for k in range(n + 1)]
    south = [albers(lon[0] + (lon[1] - lon[0]) * k / n, lat[0])[1] for k in range(n + 1)]
    north = [albers(lon[0] + (lon[1] - lon[0]) * k / n, lat[1])[1] for k in range(n + 1)]
    return max(west), max(south), min(east), min(north)


def simplify(points: list[tuple[float, float]], min_km: float) -> list[tuple[float, float]]:
    out = [points[0]]
    for p in points[1:-1]:
        if math.dist(p, out[-1]) >= min_km:
            out.append(p)
    out.append(points[-1])
    return out


def douglas_peucker(pts: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Douglas-Peucker simplification of an open polyline (iterative)."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        best, best_d = -1, tol
        for k in range(a + 1, b):
            px, py = pts[k]
            d = abs(dy * (px - ax) - dx * (py - ay)) / L if L else math.hypot(px - ax, py - ay)
            if d > best_d:
                best, best_d = k, d
        if best >= 0:
            keep[best] = True
            stack += [(a, best), (best, b)]
    return [p for p, k in zip(pts, keep) if k]


def chaikin_closed(ring: list[tuple[float, float]], rounds: int = 2) -> list[tuple[float, float]]:
    """Corner-cutting smoothing of a closed ring (no repeated end point)."""
    for _ in range(rounds):
        out = []
        n = len(ring)
        for k in range(n):
            (x0, y0), (x1, y1) = ring[k], ring[(k + 1) % n]
            out += [(0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1), (0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1)]
        ring = out
    return ring


def ring_area(ring: list[tuple[float, float]]) -> float:
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]))


def trace_rings(pixels: set[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """Outlines of a set of raster pixels (row, col) as closed rings of pixel-corner vertices (row, col), outer
    rings and holes alike, with the pixels on the left of each directed edge. Diagonal touches split rings."""
    nxt: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def edge(a, b):
        nxt.setdefault(a, []).append(b)

    for r, c in pixels:
        if (r - 1, c) not in pixels:
            edge((r, c + 1), (r, c))  # top edge, running west
        if (r + 1, c) not in pixels:
            edge((r + 1, c), (r + 1, c + 1))  # bottom edge, running east
        if (r, c - 1) not in pixels:
            edge((r, c), (r + 1, c))  # left edge, running south
        if (r, c + 1) not in pixels:
            edge((r + 1, c + 1), (r, c + 1))  # right edge, running north
    rings = []
    while nxt:
        start = next(iter(nxt))
        ring = [start]
        prev, cur = None, start
        while True:
            outs = nxt.get(cur)
            if not outs:
                break
            if len(outs) > 1 and prev is not None:
                # Saddle vertex: turn so that the pixel stays on the left (take the sharpest left turn).
                din = (cur[0] - prev[0], cur[1] - prev[1])
                outs.sort(key=lambda o: _turn(din, (o[0] - cur[0], o[1] - cur[1])))
            nb = outs.pop(0)
            if not outs:
                del nxt[cur]
            prev, cur = cur, nb
            if cur == start:
                break
            ring.append(cur)
        if len(ring) >= 4:
            rings.append(ring)
    return rings


def _turn(din, dout) -> int:
    """0 for a left turn, 1 straight, 2 right (in row/col space with rows down, as seen on screen)."""
    cross = din[1] * dout[0] - din[0] * dout[1]
    return 0 if cross < 0 else 1 if cross == 0 else 2


def components(pixels: set[tuple[int, int]]) -> list[set[tuple[int, int]]]:
    """4-connected components of a pixel set."""
    seen: set = set()
    out = []
    for p in pixels:
        if p in seen:
            continue
        comp = {p}
        seen.add(p)
        q = deque([p])
        while q:
            r, c = q.popleft()
            for nb in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if nb in pixels and nb not in seen:
                    seen.add(nb)
                    comp.add(nb)
                    q.append(nb)
        out.append(comp)
    return out



def rasterise_in_cells(shapes: list[Shape], cells: set[int], grid: HexGrid, res: float) -> set[tuple[int, int]]:
    """Pixels (row, col) of a `res`-km raster whose centre lies inside any of `shapes` (union; each shape even-odd)
    and inside one of `cells`. Scanline fill: only the rows and columns of those cells are visited."""
    if not cells:
        return set()
    R = grid.radius
    boxes = {}
    for i in cells:
        cx, cy = grid.center(*grid.col_row(i))
        boxes[i] = (int((cx - R) / res), int((cx + R) / res) + 1, int((cy - R) / res), int((cy + R) / res) + 1)
    rows_needed = {r for b in boxes.values() for r in range(b[2], b[3] + 1)}
    y_lo, y_hi = min(rows_needed) * res, (max(rows_needed) + 1) * res
    x_lo = min(b[0] for b in boxes.values()) * res
    x_hi = (max(b[1] for b in boxes.values()) + 1) * res
    # Crossings per row per shape (so overlapping shapes add up instead of cancelling).
    cross: dict[int, dict[int, list[float]]] = {}
    for k, sh in enumerate(shapes):
        x0, y0, x1, y1 = sh.bbox
        if x1 < x_lo or x0 > x_hi or y1 < y_lo or y0 > y_hi:
            continue
        for ring in sh.rings:
            for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
                if ay == by:
                    continue
                lo, hi = (ay, by) if ay < by else (by, ay)
                for r in range(max(int(lo / res - 0.5) + 1, 0), int(hi / res - 0.5) + 1):
                    if r not in rows_needed:
                        continue
                    y = (r + 0.5) * res
                    if lo <= y < hi:
                        cross.setdefault(r, {}).setdefault(k, []).append(ax + (y - ay) * (bx - ax) / (by - ay))
    spans: dict[int, list[tuple[float, float]]] = {}
    for r, per in cross.items():
        sp = []
        for xs in per.values():
            xs.sort()
            sp += [(xs[j], xs[j + 1]) for j in range(0, len(xs) - 1, 2)]
        spans[r] = sorted(sp)
    out = set()
    for i, (c0, c1, r0, r1) in boxes.items():
        for r in range(r0, r1 + 1):
            sp = spans.get(r)
            if not sp:
                continue
            y = (r + 0.5) * res
            for a, b in sp:
                if b < c0 * res or a > (c1 + 1) * res:
                    continue
                for c in range(max(c0, int(a / res - 0.5) + 1), min(c1, int(b / res - 0.5)) + 1):
                    if grid.cell_at((c + 0.5) * res, y) == i:
                        out.add((r, c))
    return out


def clip_segment(p, q, w, h):
    """Liang-Barsky: the part of segment p->q inside [0,w]x[0,h], or None."""
    (x0, y0), (x1, y1) = p, q
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, x0), (dx, w - x0), (-dy, y0), (dy, h - y0)):
        if pk == 0:
            if qk < 0:
                return None
            continue
        t = qk / pk
        if pk < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def clip_polyline(pts, w, h) -> list[list[tuple[float, float]]]:
    """Split a polyline into the pieces that lie inside the map rectangle."""
    pieces, cur = [], []
    for p, q in zip(pts, pts[1:]):
        seg = clip_segment(p, q, w, h)
        if seg is None:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = []
            continue
        a, b = seg
        if cur and math.dist(cur[-1], a) < 1e-9:
            cur.append(b)
        else:
            if len(cur) >= 2:
                pieces.append(cur)
            cur = [a, b]
        if b != q:  # left the map inside this segment
            pieces.append(cur)
            cur = []
    if len(cur) >= 2:
        pieces.append(cur)
    return pieces


def hex_lattice(radius: float, step: float) -> list[tuple[float, float]]:
    """Offsets of a square lattice (spacing `step`) that fall inside a pointy-top hex."""
    half_w = SQRT3 / 2 * radius
    n = int(radius // step) + 1
    out = []
    for iy in range(-n, n + 1):
        for ix in range(-n, n + 1):
            x, y = (ix + 0.5) * step, (iy + 0.5) * step
            if abs(x) <= half_w and abs(y) <= radius - abs(x) / SQRT3:
                out.append((x, y))
    return out


def majority(values: list, centre) -> object:
    """Most common value; ties go to `centre` if it is among the tied, else to the first seen."""
    counts = Counter(values)
    top = max(counts.values())
    tied = [v for v in counts if counts[v] == top]
    return centre if centre in tied else tied[0]




# --- build --------------------------------------------------------------------------------------------------------


def build() -> None:
    osm = load_interim("om_osm")
    ne = load_interim("om_geo_ne")
    etopo = load_interim("om_geo_etopo")
    wc = load_interim("om_geo_worldcover")
    land_src = load_interim("om_geo_land")

    # --- units: governorates and wilayats; outlines from OpenStreetMap relations -------------------------------------
    gov_list = GOVERNORATES
    gov_idx = {g[0]: k for k, g in enumerate(gov_list)}
    wil = wilayat_codes()  # [(code, gov code, yearbook name, display name, arabic)]
    wil_idx = {w[0]: k for k, w in enumerate(wil)}
    by_key = {arabic_key(w[4]): w[0] for w in wil}
    outlines: dict[str, tuple] = {}
    spares: list = []
    notes = []
    for rel in osm["relations"]:
        if rel["layer"] != "admin" or rel["tags"].get("admin_level") != "6":
            continue
        name = rel["tags"].get("name") or ""
        code = by_key.get(arabic_key(name))
        if code is None:
            notes.append(f"OpenStreetMap level-6 relation {name!r} matches no wilayat of the yearbook list")
            continue
        if code in outlines:
            small = min((outlines[code][0], outlines[code][1], outlines[code][2]), (rel["area_km2"], rel["rings"], rel["tags"]))
            spares.append(small)
            notes.append(f"wilayat {code} has two OpenStreetMap relations ({outlines[code][0]:.0f} and "
                         f"{rel['area_km2']:.0f} km2); the larger one is used")
        if code not in outlines or rel["area_km2"] > outlines[code][0]:
            outlines[code] = (rel["area_km2"], rel["rings"], rel["tags"])
    # OpenStreetMap names Sur's relation (ref 0801) "Jaalan Bani Bu Ali" by mistake: it covers Sur's land.
    for area, rings, tags in spares:
        sur = next((w[0] for w in wil if w[2] == "Sur"), None)
        if sur and sur not in outlines and tags.get("ref") == "0801":
            outlines[sur] = (area, rings, tags)
            notes.append("OpenStreetMap relation of ref 0801 is named after Jaalan Bani Bu Ali but is the wilayat of Sur; used as Sur")
    for w in wil:
        if w[0] not in outlines:
            notes.append(f"wilayat {w[0]} {w[3]} has no outline in OpenStreetMap; it owns no hex")
    for n in notes:
        print(f"    note: {n}")

    # --- projection and grid ----------------------------------------------------------------------------------------
    albers = Albers(**MAP_ALBERS)
    x0, y0, x1, y1 = inscribed_window(albers)
    proj = MapProjection(x0, y1, MARGIN_KM)
    width, height = x1 - x0 + 2 * MARGIN_KM, y1 - y0 + 2 * MARGIN_KM
    grid = HexGrid.covering(width, height, HEX_RADIUS_KM)
    print(f"    grid {grid.cols}x{grid.rows} = {grid.size} hexes of {HEX_RADIUS_KM:g} km; map {width:.0f} x {height:.0f} km")

    def to_map(lon, lat):
        return proj(lon, lat)

    def shape(rings, tol=OUTLINE_TOL_KM):
        out = []
        for r in rings:
            pts = [to_map(lon, lat) for lon, lat in r]
            if len(pts) > 12 and tol:
                pts = douglas_peucker(pts, tol)
            out.append(pts)
        return Shape(out)

    # Land mask: OpenStreetMap land polygons (one Shape per polygon, holes included; even-odd).
    land_shapes = []
    for poly in land_src["polygons"]:
        land_shapes.append(shape(poly, LAND_TOL_KM))
    land_idx = ShapeIndex(land_shapes, cell_km=40)

    def on_land(x, y) -> bool:
        return land_idx.locate(x, y) >= 0

    wil_codes = [w[0] for w in wil if w[0] in outlines]
    wil_shapes = [shape(outlines[c][1]) for c in wil_codes]
    wil_of_shape = [wil_idx[c] for c in wil_codes]
    wil_index = ShapeIndex(wil_shapes, cell_km=15)
    foreign_shapes = [shape(c["rings"], 0.3) for c in ne["countries"]]
    foreign_idx = ShapeIndex(foreign_shapes, cell_km=60)
    wil_gov = [gov_idx[w[1]] for w in wil]

    def locate_wilayat(x, y) -> int:
        k = wil_index.locate(x, y)
        return wil_of_shape[k] if k >= 0 else -1

    # --- elevation statistics per hex -----------------------------------------------------------------------------
    stats_all = [[0, 0.0, 0.0] for _ in range(grid.size)]
    stats_land = [[0, 0.0, 0.0] for _ in range(grid.size)]
    samples_land = [[] for _ in range(grid.size)]
    below_sea = [0] * grid.size
    below_sum = [0.0] * grid.size
    n_al, c_al = albers.n, albers.c
    lon_c = [math.radians(etopo["lon0"] + k * etopo["step"]) for k in range(etopo["cols"])]
    sin_t = [math.sin(n_al * (lo - albers.lon0)) for lo in lon_c]
    cos_t = [math.cos(n_al * (lo - albers.lon0)) for lo in lon_c]
    for r, row in enumerate(etopo["rows"]):
        lat = etopo["lat_top"] - r * etopo["step"]
        rho = 6371.0088 * math.sqrt(c_al - 2 * n_al * math.sin(math.radians(lat))) / n_al
        for c, alt in enumerate(row):
            if alt is None:
                continue
            i = grid.cell_at(rho * sin_t[c] - x0 + MARGIN_KM, y1 - (albers.rho0 - rho * cos_t[c]) + MARGIN_KM)
            if i < 0:
                continue
            if alt < 0:
                below_sea[i] += 1
                below_sum[i] += alt
            st = stats_all[i]
            st[0] += 1
            st[1] += alt
            st[2] += alt * alt
            if alt >= LAND_MIN_ALT_M:
                st = stats_land[i]
                st[0] += 1
                st[1] += alt
                st[2] += alt * alt
                samples_land[i].append(alt)

    def sea_share(i):
        return below_sea[i] / stats_all[i][0] if stats_all[i][0] else 0.0

    def mean_std(st):
        n, s1, s2 = st
        if not n:
            return None, None
        m = s1 / n
        return m, math.sqrt(max(0.0, s2 / n - m * m))

    e_rows, e_top, e_lon0, e_step = etopo["rows"], etopo["lat_top"], etopo["lon0"], etopo["step"]
    e_n, e_cols = len(e_rows), etopo["cols"]

    def elev_at(x, y):
        lon, lat = proj.inverse(x, y)
        r, c = round((e_top - lat) / e_step), round((lon - e_lon0) / e_step)
        return e_rows[r][c] if 0 <= r < e_n and 0 <= c < e_cols else None

    # --- land-cover lattice per hex (WorldCover) ---------------------------------------------------------------------
    wc_rows, wc_legend = wc["rows"], wc["legend"]
    wc_lon0, wc_top, wc_step, wc_cols, wc_n = wc["lon0"], wc["lat_top"], wc["step"], wc["cols"], len(wc["rows"])
    lattice = hex_lattice(HEX_RADIUS_KM, LATTICE_KM)
    wc_counts: list[Counter] = [Counter() for _ in range(grid.size)]
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        cnt = wc_counts[i]
        for ox, oy in lattice:
            lon, lat = proj.inverse(cx + ox, cy + oy)
            r, c = int((wc_top - lat) / wc_step), int((lon - wc_lon0) / wc_step)
            if 0 <= r < wc_n and 0 <= c < wc_cols:
                cnt[wc_rows[r][c]] += 1
    wc_counts = [Counter({wc_legend[ch]: n for ch, n in cnt.items()}) for cnt in wc_counts]

    def water_share(i):
        cnt = wc_counts[i]
        tot = sum(cnt.values())
        return cnt[80] / tot if tot else 0.0

    # --- ownership: majority of 7 sample points --------------------------------------------------------------------
    offsets = [(0.0, 0.0)] + [
        (0.6 * HEX_RADIUS_KM * math.cos(math.radians(60 * k - 30)), 0.6 * HEX_RADIUS_KM * math.sin(math.radians(60 * k - 30)))
        for k in range(6)
    ]
    owner = [WATER] * grid.size
    water = [OCEAN] * grid.size
    county_samples: list[list[int]] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        kinds, wsmp = [], []
        for dx, dy in offsets:
            x, y = cx + dx, cy + dy
            g = locate_wilayat(x, y)
            wsmp.append(g)
            if not on_land(x, y):
                kinds.append("sea")
            elif g >= 0:
                kinds.append(wil_gov[g])
            else:
                kinds.append(FOREIGN)
        land = [k for k in kinds if k != "sea"]
        m_all, _ = mean_std(stats_all[i])
        tidal = kinds[0] == "sea" and m_all is not None and (m_all <= 0 or sea_share(i) >= TIDAL_SEA_SHARE)
        m_land, _ = mean_std(stats_land[i])
        if len(land) * 2 > len(kinds) and not tidal:
            if water_share(i) >= LAKE_SHARE and m_land is not None and m_land > 0.5:
                water[i] = LAKE
                continue
            om = [k for k in land if k >= 0]
            n_foreign = len(land) - len(om)
            if len(om) > n_foreign or (len(om) == n_foreign and kinds[0] != FOREIGN):
                owner[i] = majority(om, kinds[0])
                county_samples[i] = wsmp
            else:
                owner[i] = FOREIGN
            water[i] = LAND
        else:
            water[i] = OCEAN

    # A lake hex next to the sea is a lagoon, a salt flat or shallow water, not a lake: it becomes coastal water.
    lagoons = [i for i in range(grid.size) if water[i] == LAKE and any(water[j] == OCEAN for j in grid.neighbours(i))]
    for i in lagoons:
        water[i] = OCEAN
    print(f"    {len(lagoons)} lake hexes next to the sea turned into coastal water")

    # Sliver fix: outlines do not meet exactly along coasts and borders.
    slivers = []
    for i in range(grid.size):
        if water[i] != OCEAN:
            continue
        m, _ = mean_std(stats_all[i])
        land_nb = [owner[j] for j in grid.neighbours(i) if water[j] == LAND]
        border = FOREIGN in land_nb and any(o >= 0 for o in land_nb)
        if m is not None and m > 0 and sea_share(i) < TIDAL_SEA_SHARE and (len(land_nb) >= 4 or border):
            slivers.append((i, Counter(land_nb).most_common(1)[0][0]))
    for i, o in slivers:
        owner[i], water[i] = o, LAND
        if o >= 0:
            cx, cy = grid.center(*grid.col_row(i))
            county_samples[i] = [locate_wilayat(cx + dx, cy + dy) for dx, dy in offsets]
    print(f"    {len(slivers)} sliver water hexes turned into land")

    # --- wilayat of each Omani hex ---------------------------------------------------------------------------------
    county = [-1] * grid.size
    borrowed = 0
    for i in range(grid.size):
        smp = county_samples[i]
        if smp and max(smp) < 0:
            nb = [k for j in grid.neighbours(i) if owner[j] == owner[i] for k in county_samples[j] if k >= 0]
            if nb:
                smp[0] = Counter(nb).most_common(1)[0][0]
                borrowed += 1
    off_gov = 0
    for i, smp in enumerate(county_samples):
        valid = [k for k in smp if k >= 0]
        if not valid:
            continue
        same = [k for k in valid if wil_gov[k] == owner[i]]
        pool = same or valid
        county[i] = smp[0] if smp[0] in pool else Counter(pool).most_common(1)[0][0]
        off_gov += not same
    print(f"    {borrowed} hexes borrowed a neighbour's wilayat; {off_gov} have no wilayat in their own governorate")

    sampled = {k for smp in county_samples for k in smp if k >= 0}
    unsampled = []
    for k, w in enumerate(wil):
        if k in sampled:
            continue
        area = outlines[w[0]][0] if w[0] in outlines else None
        unsampled.append({"code": w[0], "name": w[3],
                          "reason": "no outline in OpenStreetMap" if area is None else
                          f"smaller than the sample spacing ({area:.0f} km2)"})
    print(f"    {len(unsampled)} of {len(wil)} wilayats own no sample point; "
          f"{len(wil) - len({c for c in county if c >= 0})} are the wilayat of no hex")

    # --- elevation, water depth classes and relief ---------------------------------------------------------------
    elev = [0] * grid.size
    relief = [FLAT] * grid.size
    elev_max = [0] * grid.size
    valley_floor = no_elev = 0
    for i in range(grid.size):
        if water[i] == LAND:
            m, sd = mean_std(stats_land[i])
            if m is None:
                m, sd = mean_std(stats_all[i])
                m = None if m is None else max(m, 0.0)
            if m is None:
                no_elev += 1
                continue
            elev[i] = round(m)
            emax = max(samples_land[i]) if samples_land[i] else m
            relief[i] = classify_relief(m, sd, emax)
            if relief[i] == HILLS and is_valley_floor(samples_land[i]):
                relief[i] = FLAT
                valley_floor += 1
            elev_max[i] = max(0, round(emax))
        else:
            m, _ = mean_std(stats_all[i])
            if m is None:
                no_elev += 1
                elev[i] = -50
            elif water[i] != LAKE and below_sea[i]:
                elev[i] = round(below_sum[i] / below_sea[i])
            else:
                elev[i] = min(round(m), 0)
            if water[i] == OCEAN:
                near_land = any(water[j] == LAND for j in grid.neighbours(i))
                water[i] = COAST if near_land or elev[i] > COAST_DEPTH_M else OCEAN
    print(f"    {no_elev} hexes without elevation samples; {valley_floor} valley-floor hexes eased to flat")

    # --- built-up land per hex (GHSL 2020): large cities must read as cities over many hexes -----------------------
    ghsl = load_interim("om_geo_ghsl")
    built = [0.0] * grid.size
    g_rows = ghsl["years"]["2020"]
    for r_, row in enumerate(g_rows):
        lat_ = ghsl["lat_top"] - (r_ + 0.5) * ghsl["step"]
        for c_, v_ in enumerate(row):
            if v_:
                x_, y_ = proj(ghsl["lon0"] + (c_ + 0.5) * ghsl["step"], lat_)
                j_ = grid.cell_at(x_, y_)
                if j_ >= 0:
                    built[j_] += v_
    hex_m2 = 1.5 * SQRT3 * HEX_RADIUS_KM * HEX_RADIUS_KM * 1e6
    built_share = [b / hex_m2 for b in built]

    # --- land cover ----------------------------------------------------------------------------------------------
    cover = [0] * grid.size
    pct = {k: [0] * grid.size for k in PCT}
    no_cover = 0
    for i in range(grid.size):
        if water[i] != LAND:
            continue
        counts = wc_counts[i]
        land_n = sum(n for code, n in counts.items() if code not in (0, 80))
        cover[i] = dominant_cover(counts, land_n, elev[i])
        if built_share[i] >= BUILT_URBAN_SHARE and owner[i] >= 0 and land_n:
            cover[i] = URBAN_ID
        if not land_n:
            no_cover += 1
            continue
        if owner[i] >= 0:
            for k, v in land_pct(counts, land_n, elev[i]).items():
                pct[k][i] = v
    print(f"    {len(lattice)} land-cover points per hex; {no_cover} land hexes without land-cover points")

    # --- wadis (OpenStreetMap waterways with a name) -----------------------------------------------------------------
    by_name: dict[str, list] = {}
    for wy in osm["ways"]:
        if wy["layer"] != "wadi" or "line" not in wy:
            continue
        nm = wy["tags"].get("name:en") or wy["tags"].get("name")
        by_name.setdefault(nm, []).append(wy)
    rivers = []
    for nm, items in by_name.items():
        lines = []
        total = 0.0
        for wy in items:
            pts = [to_map(lon, lat) for lon, lat in wy["line"]]
            total += sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
            lines.append(pts)
        if total < WADI_MIN_KM:
            continue
        rank = 5 if total >= 150 else 6 if total >= 80 else 7
        for pts in lines:
            for piece in clip_polyline(pts, width, height):
                if sum(math.dist(u, v) for u, v in zip(piece, piece[1:])) < 3.0:
                    continue
                piece = douglas_peucker(piece, 0.2)
                if len(piece) >= 2:
                    rivers.append({"name": nm if re.search(r"[A-Za-z]", nm or "") else None, "rank": rank,
                                   "upland_km2": None, "dis0_m3s": None, "dis_m3s": None, "intermittent": True,
                                   "pts": [round(v, 1) for p in piece for v in p]})
    rivers.sort(key=lambda r: r["rank"])
    print(f"    {len(rivers)} wadi lines ({len({r['name'] for r in rivers if r['name']})} named)")

    # --- lakes (outlines from WorldCover water pixels) -----------------------------------------------------------
    def px_to_map(r, c):
        return to_map(wc_lon0 + c * wc_step, wc_top - r * wc_step)

    px_km2 = (wc_step * 111.2) * (wc_step * 111.2 * math.cos(math.radians(22)))

    def outline(comp, min_km2):
        out = []
        for ring in trace_rings(comp):
            pts = [px_to_map(r, c) for r, c in ring]
            pts = chaikin_closed(douglas_peucker(pts + pts[:1], 0.05)[:-1], 2)
            pts = douglas_peucker(pts + pts[:1], 0.09)[:-1]
            if len(pts) >= 3 and abs(ring_area(pts)) >= min_km2 * 0.25:
                out.append([round(v, 1) for p in pts for v in p])
        return out

    water_px = {(r, c) for r, row in enumerate(wc_rows) for c, ch in enumerate(row) if ch == "w"}
    lakes = []
    for comp in components(water_px):
        if len(comp) * px_km2 < LAKE_MIN_KM2:
            continue
        touches_sea = any(
            not (0 <= rr < wc_n and 0 <= cc < wc_cols) or wc_rows[rr][cc] == "."
            for r, c in comp for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
        )
        if touches_sea:
            continue
        step = max(1, len(comp) // 200)
        probe = sorted(comp)[::step]
        in_sea = sum(1 for r, c in probe if water[max(0, grid.cell_at(*px_to_map(r + 0.5, c + 0.5)))] in (OCEAN, COAST))
        if in_sea > 0.3 * len(probe):
            continue
        area = len(comp) * px_km2
        rs = [r for r, _ in comp]
        cs = [c for _, c in comp]
        span_km = math.dist(px_to_map(min(rs), min(cs)), px_to_map(max(rs) + 1, max(cs) + 1))
        if area / (span_km * span_km) < 0.012 and area < 25:
            continue
        r0, c0 = sorted(comp)[len(comp) // 2]
        cx, cy = px_to_map(r0 + 0.5, c0 + 0.5)
        if area < FOREIGN_LAKE_MIN_KM2 and locate_wilayat(cx, cy) < 0:
            continue
        rings = outline(comp, LAKE_MIN_KM2)
        if rings:
            lakes.append({"name": None, "area_km2": round(area, 1), "rings": rings})
    lakes.sort(key=lambda l: -l["area_km2"])
    print(f"    {len(lakes)} lakes and reservoirs of {LAKE_MIN_KM2:g} km2 or more")

    # --- islands, reclaimed land and inlets: outlines drawn over the hexes (the hex grid is too coarse for them) -----
    px_area = OUTLINE_RES_KM * OUTLINE_RES_KM
    sea_cells = {i for i in range(grid.size) if water[i] in (OCEAN, COAST)}
    cand = set()
    for sh in land_shapes:  # water hexes under the bounding box of a land polygon
        bx0, by0, bx1, by1 = sh.bbox
        for gy in range(max(0, int(by0 // (1.5 * grid.radius)) - 1), min(grid.rows, int(by1 // (1.5 * grid.radius)) + 2)):
            for gx in range(max(0, int(bx0 // (SQRT3 * grid.radius)) - 1), min(grid.cols, int(bx1 // (SQRT3 * grid.radius)) + 2)):
                i = grid.index(gx, gy)
                if i in sea_cells:
                    cand.add(i)
    spit_px = rasterise_in_cells(land_shapes, cand, grid, OUTLINE_RES_KM)
    spits = []

    def ring_out(comp, tol1, tol2, minkm2):
        rings = []
        for ring in trace_rings(comp):
            pts = [(c * OUTLINE_RES_KM, r * OUTLINE_RES_KM) for r, c in ring]
            pts = chaikin_closed(douglas_peucker(pts + pts[:1], tol1)[:-1], 1)
            pts = douglas_peucker(pts + pts[:1], tol2)[:-1]
            if len(pts) >= 3 and abs(ring_area(pts)) >= minkm2 * 0.25:
                rings.append([round(v, 2) for p_ in pts for v in p_])
        return rings

    for comp in components(spit_px):
        area = len(comp) * px_area
        if area < SPIT_MIN_KM2:
            continue
        rings = ring_out(comp, 0.04, 0.05, SPIT_MIN_KM2)
        if rings:
            probe = list(comp)[:: max(1, len(comp) // 25)]
            inside = sum(locate_wilayat((c + 0.5) * OUTLINE_RES_KM, (r + 0.5) * OUTLINE_RES_KM) >= 0 for r, c in probe)
            spit = {"area_km2": round(area, 2), "rings": rings}
            if inside * 2 < len(probe):
                spit["foreign"] = True
            spits.append(spit)
    spits.sort(key=lambda s_: -s_["area_km2"])
    print(f"    {len(spits)} islands and reclaimed land drawn over sea hexes ({sum(s_['area_km2'] for s_ in spits):.0f} km2)")

    # Inlets: water pixels inside land hexes that touch the sea (khors, fjords, harbour basins, marina canals).
    coast_land = {i for i in range(grid.size) if water[i] == LAND and any(water[j] in (OCEAN, COAST) for j in grid.neighbours(i))}
    # also land hexes whose land polygon is cut by water inside them
    land_px = rasterise_in_cells(land_shapes, coast_land, grid, OUTLINE_RES_KM)
    cell_px = set()
    for i in coast_land:
        cx, cy = grid.center(*grid.col_row(i))
        r0, r1 = int((cy - grid.radius) / OUTLINE_RES_KM), int((cy + grid.radius) / OUTLINE_RES_KM) + 1
        c0, c1 = int((cx - SQRT3 / 2 * grid.radius) / OUTLINE_RES_KM), int((cx + SQRT3 / 2 * grid.radius) / OUTLINE_RES_KM) + 1
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if grid.cell_at((c + 0.5) * OUTLINE_RES_KM, (r + 0.5) * OUTLINE_RES_KM) == i:
                    cell_px.add((r, c))
    bay_px = cell_px - land_px
    bays = []
    for comp in components(bay_px):
        area = len(comp) * px_area
        if area < BAY_MIN_KM2:
            continue
        rings = ring_out(comp, 0.04, 0.05, BAY_MIN_KM2)
        if rings:
            bays.append({"area_km2": round(area, 2), "rings": rings})
    # Marina and harbour basins that OpenStreetMap maps as areas (not as coastline), e.g. Al Mouj Marina.
    for w in osm["ways"]:
        if w["layer"] == "marine" and w["tags"].get("leisure") == "marina" and w.get("ring") and w.get("area_km2", 0) >= 0.02:
            pts = douglas_peucker([to_map(lon, lat) for lon, lat in w["ring"]], 0.015)
            if len(pts) >= 4:
                bays.append({"area_km2": round(w["area_km2"], 2), "rings": [[round(v, 3) for p_ in pts for v in p_]], "marina": True})
    bays.sort(key=lambda b: -b["area_km2"])
    print(f"    {len(bays)} inlets drawn over land hexes ({sum(b['area_km2'] for b in bays):.0f} km2)")

    # --- output ---------------------------------------------------------------------------------------------------
    cover_table = [{"id": 0, "key": "none", "name": "None", "rule": "Water, or no WorldCover land points."}] + [
        {"id": cid, "key": key, "name": name, "color": color, "worldcover": codes, "rule": rule}
        for cid, key, name, color, codes, rule in COVER
    ]
    tables = {
        "water": WATER_TABLE,
        "relief": RELIEF_TABLE,
        "cover": cover_table,
        "notes": {"water": WATER_NOTE, "relief": RELIEF_NOTE, "cover": COVER_NOTE},
    }
    states_out = [{"fips": g[0], "abbr": g[1], "name": g[2], "name_ar": g[3]} for g in gov_list]
    counties_out = [{"geoid": w[0], "name": w[3], "powiat": w[1], "type": "wilayat", "name_ar": "\u0648\u0644\u0627\u064a\u0629 " + w[4]} for w in wil]
    projection = {**proj.to_dict(), **MAP_ALBERS}
    write_web(
        "world.json",
        {
            "version": 2,
            "snow": False,  # no lasting snow in Oman: the art draws no snow caps
            "grid": grid.to_dict(),
            "width": round(width, 1),
            "height": round(height, 1),
            "margin": MARGIN_KM,
            "projection": projection,
            "owner": owner,
            "county": county,
            "elev": elev,
            "elev_max": elev_max,
            "water": water,
            "relief": relief,
            "cover": cover,
            "pct": pct,
            "tables": tables,
            "states": states_out,
            "counties": counties_out,
            "rivers": rivers,
            "lakes": lakes,
            "spits": spits,
            "bays": bays,
        },
    )
    save_interim(
        "_world",
        {
            "grid": grid.to_dict(),
            "projection": projection,
            "owner": owner,
            "county": county,
            "county_samples": county_samples,
            "states": [g[0] for g in gov_list],
            "counties": [w[0] for w in wil],
            "water": water,
            "cover": cover,
            "pct": pct,
            "notes": notes,
            "wilayats_without_samples": unsampled,
        },
    )


def check(web_dir) -> list[tuple[str, str]]:
    """Data-quality lines for world.json (pipeline check)."""
    import json

    path = web_dir / "world.json"
    if not path.exists():
        return [("NOTE", "world.json not built")]
    w = json.loads(path.read_text())
    out = []
    owner, county = w.get("owner") or [], w.get("county") or []
    land = sum(1 for o in owner if o >= 0)
    out.append(("PASS" if land else "NOTE", f"{land} Omani land hexes of {len(owner)}"))
    wl = w.get("counties") or []
    with_hex = len({c for c in county if c >= 0})
    out.append(("NOTE", f"{with_hex} of {len(wl)} wilayats are the wilayat of at least one hex (small wilayats share a "
                        "hex with a larger neighbour; lenses use the 7 samples per hex)"))
    st = w.get("states") or []
    no_cells = [s.get("name") for k, s in enumerate(st) if not any(o == k for o in owner)]
    out.append(("FAIL" if no_cells else "PASS", f"{len(st)} governorates" + (f"; without hexes: {no_cells}" if no_cells else ", all own hexes")))
    bad = [k for k, it in enumerate(w.get("lakes") or []) if not all(isinstance(r, list) and len(r) >= 6 and len(r) % 2 == 0 for r in it["rings"])]
    out.append(("FAIL" if bad else "PASS", f"{len(w.get('lakes') or [])} lakes" + (f", {len(bad)} malformed" if bad else "")))
    named = sorted({r["name"] for r in w.get("rivers") or [] if r.get("name")})
    out.append(("NOTE", f"{len(w.get('rivers') or [])} wadi lines, {len(named)} named"))
    return out
