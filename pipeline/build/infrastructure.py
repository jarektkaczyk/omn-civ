"""Oman's motorways, main roads, railways, ports and airports on the hex map (infrastructure.json).

Roads, railways, ports and airports come from OpenStreetMap; port cargo and airport passengers from the NCSI
yearbook; extra ports and capacities from Wikidata when it is built.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from ..core.geo import MapProjection, Shape
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from ..sources._om_units import GOVERNORATES, wilayat_codes
from .world import douglas_peucker

def optional_items() -> dict:
    """Wikidata items by class, or {} while that source is not built (rate limits)."""
    try:
        return load_interim("om_wikidata")["items"]
    except FileNotFoundError:
        print("    ! om_wikidata is not built: Wikidata capacities and ports are left out")
        return {}


REQUIRES = ["_world", "om_osm", "om_ncsi_yearbook", "om_wikidata", "om_geo_ne"]
PRODUCES = ["infrastructure.json", "roadnet.json"]

SAMPLE_KM = 2.5

ROAD_CLASSES = [
    {"id": "motorway", "name": "Motorway and expressway"},
    {"id": "trunk", "name": "Main road"},
]
RAIL_TIERS = [
    {"id": "main", "name": "Railway in service or under construction"},
    {"id": "secondary", "name": "Other mapped line"},
]
RULES = {
    "roads": "Every motorway, expressway, trunk and primary road in the OpenStreetMap extract. Motorways are class 0, "
             "trunk and primary roads class 1. Each line is sampled every 2.5 km and snapped to neighbouring hex-centre links.",
    "rail": "Every railway in the OpenStreetMap extract, including lines under construction (Hafeet Rail, Etihad Rail "
            "in Oman); each line is sampled every 2.5 km and snapped to neighbouring hex-centre links.",
    "ports": "The seaports in Wikidata and the OpenStreetMap port areas of 1 km2 or more that lie inside Oman (dry ports and small "
             "fishing harbours are left out). Goods received at Sohar, Sultan Qaboos and Salalah ports come from the NCSI yearbook.",
    "airports": "Every airport inside Oman with an ICAO or IATA code in OpenStreetMap or Wikidata. International "
                "passengers of Muscat, Salalah and Sohar come from the NCSI yearbook.",
}


def map_projection(config: dict) -> MapProjection:
    """Build the shifted map projection from the shared interim metadata."""
    return MapProjection(**{key: config[key] for key in ("min_x", "max_y", "margin")})


def _axial(grid: HexGrid, cell: int) -> tuple[int, int]:
    col, row = grid.col_row(cell)
    return col - (row - (row & 1)) // 2, row


def _from_axial(grid: HexGrid, q: int, r: int) -> int:
    col = q + (r - (r & 1)) // 2
    if 0 <= col < grid.cols and 0 <= r < grid.rows:
        return grid.index(col, r)
    return -1


def hex_distance(grid: HexGrid, a: int, b: int) -> int:
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    return (abs(q1 - q2) + abs(r1 - r2) + abs((q1 + r1) - (q2 + r2))) // 2


def hex_walk(grid: HexGrid, a: int, b: int) -> list[int]:
    """Return the cells on the straight hex line from a to b, including both ends."""
    n = hex_distance(grid, a, b)
    if n <= 1:
        return [a, b] if a != b else [a]
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    out = []
    for i in range(n + 1):
        t = i / n
        x = q1 + (q2 - q1) * t + 1e-6
        z = r1 + (r2 - r1) * t + 1e-6
        y = -x - z
        rx, ry, rz = round(x), round(y), round(z)
        dx, dy, dz = abs(rx - x), abs(ry - y), abs(rz - z)
        if dx > dy and dx > dz:
            rx = -ry - rz
        elif dy <= dz:
            rz = -rx - ry
        cell = _from_axial(grid, rx, rz)
        if cell >= 0 and (not out or out[-1] != cell):
            out.append(cell)
    return out


def sample_cells(grid: HexGrid, pts: list[tuple[float, float]]) -> list[list[int]]:
    """Sample a projected line and return runs of distinct cells."""
    runs, run = [], []

    def add(x: float, y: float) -> None:
        cell = grid.cell_at(x, y)
        if cell >= 0 and (not run or run[-1] != cell):
            run.append(cell)

    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / SAMPLE_KM))
        for i in range(steps):
            t = i / steps
            add(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    if pts:
        add(*pts[-1])
    if len(run) > 1:
        runs.append(run)
    return runs


def straighten(grid: HexGrid, run: list[int]) -> list[int]:
    """Remove corner-clipping detours that make a line zigzag between two rows."""
    out = []
    for cell in run:
        while len(out) >= 2 and cell in grid.neighbours(out[-2]):
            out.pop()
        if not out or out[-1] != cell:
            out.append(cell)
    return out


def links_of(grid: HexGrid, run: list[int]) -> list[tuple[int, int]]:
    if len(run) < 2:
        return []
    filled = [run[0]]
    for a, b in zip(run, run[1:]):
        filled.extend(hex_walk(grid, a, b)[1:])
    filled = straighten(grid, filled)
    out = []
    for a, b in zip(filled, filled[1:]):
        path = hex_walk(grid, a, b)
        for u, v in zip(path, path[1:]):
            if u != v:
                out.append((u, v) if u < v else (v, u))
    return out


def _route_key(name: str) -> tuple:
    digits = "".join(ch for ch in name if ch.isdigit())
    return (int(digits) if digits else 99999, name)



def build_roads(grid, proj, owner, ways):
    class_of: dict[tuple[int, int], int] = {}
    names: dict[tuple[int, int], Counter] = defaultdict(Counter)
    for w in ways:
        if w["layer"] != "road":
            continue
        hw = w["tags"].get("highway")
        cls = 0 if hw == "motorway" else 1 if hw in ("trunk", "primary") else None
        if cls is None or "line" not in w:
            continue
        name = w["tags"].get("ref") or w["tags"].get("name:en") or w["tags"].get("name")
        pts = [proj(lon, lat) for lon, lat in w["line"]]
        for run in sample_cells(grid, pts):
            for pair in links_of(grid, run):
                a, b = pair
                if owner[a] < 0 and owner[b] < 0:
                    continue
                previous = class_of.get(pair, 9)
                if cls < previous:
                    class_of[pair] = cls
                    names[pair].clear()
                if cls == class_of.get(pair) and name:
                    names[pair][name] += 1
    out = []
    for (a, b), cls in sorted(class_of.items()):
        name = min(names[(a, b)], key=_route_key) if names[(a, b)] else None
        out.append([a, b, cls, name])
    return out


def build_rail(grid, proj, owner, ways):
    tier_of: dict[tuple[int, int], int] = {}
    for w in ways:
        if w["layer"] != "rail" or "line" not in w:
            continue
        t = w["tags"]
        tier = 0 if t.get("railway") in ("rail", "light_rail", "construction") else 1
        pts = [proj(lon, lat) for lon, lat in w["line"]]
        for run in sample_cells(grid, pts):
            for pair in links_of(grid, run):
                a, b = pair
                if owner[a] < 0 and owner[b] < 0:
                    continue
                tier_of[pair] = min(tier, tier_of.get(pair, 9))
    return [[a, b, tier] for (a, b), tier in sorted(tier_of.items())]


class Locator:
    """Position -> map x, y, a banner-style cell on Omani land, and the wilayat and governorate of that cell."""

    def __init__(self, world):
        gp = world["grid"]
        self.grid = HexGrid(gp["radius"], gp["cols"], gp["rows"])
        self.proj = MapProjection(world["projection"]["min_x"], world["projection"]["max_y"], world["projection"]["margin"])
        self.owner, self.county, self.codes = world["owner"], world["county"], world["counties"]
        self.states = world["states"]
        self.water = world["water"]
        self.abbr = {g[0]: g[1] for g in GOVERNORATES}
        # Neighbouring countries (Natural Earth): a site inside one of them is not Omani, whatever the nearest hex says.
        self.abroad_shapes = [Shape(c["rings"]) for c in load_interim("om_geo_ne")["countries"]]

    def abroad(self, lon, lat) -> bool:
        return any(sh.contains(lon, lat) for sh in self.abroad_shapes)

    def locate(self, lon, lat, max_km=12.0):
        if self.abroad(lon, lat):
            return None
        x, y = self.proj(lon, lat)
        cell = self.grid.cell_at(x, y)
        if cell < 0:
            return None
        if self.owner[cell] < 0:
            # a site on the shore: the nearest Omani land hex within max_km
            best, bd = None, max_km
            seen, frontier = {cell}, [cell]
            for _ in range(4):
                nxt = []
                for c in frontier:
                    for j in self.grid.neighbours(c):
                        if j in seen:
                            continue
                        seen.add(j)
                        nxt.append(j)
                        if self.owner[j] >= 0:
                            d = math.dist(self.grid.center(*self.grid.col_row(j)), (x, y))
                            if d < bd:
                                best, bd = j, d
                frontier = nxt
            if best is None:
                return None
            cell = best
            # A site on reclaimed land or the shore shows on its land hex, a third of the way towards its true position.
            cx_, cy_ = self.grid.center(*self.grid.col_row(best))
            x, y = cx_ + (x - cx_) * 0.33, cy_ + (y - cy_) * 0.33
        g = self.states[self.owner[cell]]
        w = self.codes[self.county[cell]] if self.county[cell] >= 0 else None
        return {"x": round(x, 1), "y": round(y, 1), "cell": cell, "gmina": w, "powiat": g, "state": self.abbr[g], "cbsa": None}


def near(a, b, km=4.0):
    return math.dist(a, b) <= km


def flat(proj, pts, tol=0.02):
    """Lon/lat points -> a flat map-km list [x0, y0, x1, y1, ...], simplified."""
    xy = [proj(lon, lat) for lon, lat in pts]
    if len(xy) > 8:
        xy = douglas_peucker(xy, tol)
    return [round(v, 2) for p in xy for v in p]


def bbox_of(proj, ring):
    xy = [proj(lon, lat) for lon, lat in ring]
    return min(p[0] for p in xy), min(p[1] for p in xy), max(p[0] for p in xy), max(p[1] for p in xy)


def inside(b, x, y, pad=0.0):
    return b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad


def airport_area(proj, osm, icao, lon, lat):
    """The aerodrome outline, its runways, aprons and terminals, in flat map-km lists (None when OSM has none)."""
    aero = [w for w in osm["ways"] + osm["relations"] if w["layer"] == "aero"]
    ring = None
    ring_rec = None
    px, py = proj(lon, lat)
    best = None
    for w in aero:
        t = w["tags"]
        r = w.get("ring")
        if t.get("aeroway") != "aerodrome" or not r or len(r) < 4:
            continue
        b = bbox_of(proj, r)
        if t.get("icao") == icao and icao:
            best = (0, w, b)
            break
        if inside(b, px, py, 0.5):
            area = (b[2] - b[0]) * (b[3] - b[1])
            if best is None or area > best[0]:
                best = (area, w, b)
    if best is None:
        box = (px - 3.0, py - 3.0, px + 3.0, py + 3.0)
    else:
        ring_rec, box = best[1], best[2]
    runways, taxiways, aprons, terminals = [], [], [], []
    for w in aero:
        t = w["tags"]
        kind = t.get("aeroway")
        if kind in ("runway", "taxiway") and w.get("line"):
            mx, my = proj(*w["line"][len(w["line"]) // 2])
            if inside(box, mx, my, 0.4):
                (runways if kind == "runway" else taxiways).append(flat(proj, w["line"], 0.03))
        elif kind in ("apron", "terminal") and w.get("ring") and w.get("centroid"):
            cx, cy = proj(*w["centroid"])
            if inside(box, cx, cy, 0.2):
                (aprons if kind == "apron" else terminals).append(flat(proj, w["ring"]))
    if ring_rec is None and not runways:
        return None
    return {"ring": flat(proj, ring_rec["ring"]) if ring_rec else None, "runways": runways, "taxiways": taxiways[:60],
            "aprons": aprons[:30], "terminals": terminals[:20]}


def port_area(proj, osm, name, lon, lat, max_km=4.0, zone_km=18.0):
    """The port polygons near a port position, the industrial or free zone around it, and the piers among them."""
    px, py = proj(lon, lat)
    keys = [w for w in re.findall(r"[a-z]{4,}", name.lower()) if w not in ("port", "sultan")]
    if "salalah" in keys:
        keys.append("raysut")
    rings, zones, boxes = [], [], []
    for w in osm["ways"] + osm["relations"]:
        t = w["tags"]
        if w["layer"] != "industry" or not w.get("ring") or not w.get("centroid"):
            continue
        if t.get("man_made") == "wastewater_plant" or w.get("area_km2", 0) < 0.05:
            continue
        cx, cy = proj(*w["centroid"])
        d = math.dist((cx, cy), (px, py))
        nm = (t.get("name:en") or t.get("name") or "").lower()
        is_port = t.get("industrial") == "port" or t.get("landuse") == "port"
        near_zone = d <= zone_km and (any(k in nm for k in keys) or re.search(r"free ?zone|\bsez\b|special economic", nm))
        if is_port and d <= max_km + math.sqrt(max(w.get("area_km2", 0), 0)) / 2:
            rings.append(flat(proj, w["ring"]))
            boxes.append(bbox_of(proj, w["ring"]))
        elif near_zone and t.get("industrial") != "port":
            zones.append(flat(proj, w["ring"]))
            boxes.append(bbox_of(proj, w["ring"]))
    if not rings and not zones:
        return None
    big = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    piers = []
    for w in osm["ways"]:
        if w["layer"] == "marine" and w.get("line"):
            mx, my = proj(*w["line"][len(w["line"]) // 2])
            if inside(big, mx, my, 0.5):
                piers.append(flat(proj, w["line"], 0.02))
    return {"rings": rings[:12], "zones": zones[:40], "piers": piers[:120]}


def build() -> None:
    world = load_interim("_world")
    osm = load_interim("om_osm")
    yb = load_interim("om_ncsi_yearbook")
    wd = optional_items()
    loc = Locator(world)
    grid, proj, owner = loc.grid, loc.proj, world["owner"]

    roads = build_roads(grid, proj, owner, osm["ways"])
    rail = build_rail(grid, proj, owner, osm["ways"])

    # --- ports: OpenStreetMap port areas and Wikidata ports, merged by distance, Oman only
    cargo = {"sohar": ("Port of Sohar", yb["ports"].get("sohar")), "sultan qaboos": ("Port Sultan Qaboos", yb["ports"].get("sultan qaboos")),
             "salalah": ("Port of Salalah", yb["ports"].get("salalah"))}
    cand = []  # (name, lon, lat, source, key)
    for w in osm["ways"] + osm["relations"]:
        t = w["tags"]
        if w["layer"] == "industry" and (t.get("industrial") == "port" or t.get("landuse") == "port") and "centroid" in w:
            if w.get("area_km2", 0) >= 1.0 and "dry" not in (t.get("name:en") or t.get("name") or "").lower():
                cand.append((t.get("name:en") or t.get("name"), w["centroid"][0], w["centroid"][1], "osm"))
    for n in osm["nodes"]:
        if n["layer"] == "industry" and n["tags"].get("harbour") == "yes" and False:
            cand.append((n["tags"].get("name:en") or n["tags"].get("name"), n["lon"], n["lat"], "osm"))
    for it in wd.get("port", []):
        if "port" in it["name"].lower() or "M\u012bn\u0101" in it["name"]:
            cand.append((it["name"], it["lon"], it["lat"], "wikidata"))
    ports = []
    taken = []
    for name, lon, lat, src in sorted(cand, key=lambda c: (c[3] != "wikidata", c[0] or "")):
        if not name:
            continue
        pos = loc.locate(lon, lat, 12.0)
        if pos is None:
            continue
        if any(near((pos["x"], pos["y"]), t, 8.0) for t in taken):
            continue
        taken.append((pos["x"], pos["y"]))
        low = name.lower()
        key = next((k for k in cargo if k.split()[-1] in low), None)
        goods = cargo[key][1] if key else None
        area = port_area(proj, osm, name, lon, lat)
        ports.append({"id": "port:" + "".join(ch if ch.isalnum() else "-" for ch in low), "name": name, "type": "seaport", "area": area,
                      "rank": None, "cargo_kt": goods["goods_received_kt_2025"] if goods else None,
                      "international_kt": None, "teu": None, "year": 2025 if goods else None, "status": "operating", **pos})
    ports.sort(key=lambda p: (-(p["cargo_kt"] or -1), p["name"]))
    for k, p in enumerate(ports, 1):
        p["rank"] = k

    # --- airports
    air = {}
    pax = {k: v for k, v in yb.get("airports_international", {}).items()}
    pax_key = {"OOMS": "muscat", "OOSA": "salalah", "OOSH": "sohar"}
    for w in osm["ways"] + osm["relations"]:
        t = w["tags"]
        if w["layer"] == "aero" and t.get("aeroway") == "aerodrome" and (t.get("icao") or t.get("iata")) and "centroid" in w:
            air[t.get("icao") or t.get("iata")] = (t.get("name:en") or t.get("name"), w["centroid"][0], w["centroid"][1], t.get("icao"), t.get("iata"))
    for n in osm["nodes"]:
        t = n["tags"]
        if n["layer"] == "aero" and t.get("aeroway") == "aerodrome" and (t.get("icao") or t.get("iata")):
            air.setdefault(t.get("icao") or t.get("iata"), (t.get("name:en") or t.get("name"), n["lon"], n["lat"], t.get("icao"), t.get("iata")))
    airports = []
    for code, (name, lon, lat, icao, iata) in sorted(air.items()):
        pos = loc.locate(lon, lat, 12.0)
        if pos is None or not name:
            continue
        rec = pax.get(pax_key.get(icao or ""))
        airports.append({"id": f"airport:{icao or iata}", "name": name, "icao": icao, "iata": iata,
                         "area": airport_area(proj, osm, icao, lon, lat),
                         "passengers": rec["passengers_2025"] if rec else None, "passengers_prev": None, "freight_t": None,
                         "year": 2025 if rec else None, "status": "operating", **pos})
    airports.sort(key=lambda a: (-(a["passengers"] or -1), a["name"]))
    for k, a in enumerate(airports, 1):
        a["rank"] = k

    # Planned seafront developments drawn as areas (Al Mouj: the suburb outline, its golf course and beach).
    dev = {"name": "Al Mouj", "rings": [], "golf": [], "beach": []}
    for w in osm["ways"] + osm["relations"]:
        if w["layer"] != "development" or not w.get("ring"):
            continue
        t = w["tags"]
        key = "golf" if t.get("leisure") == "golf_course" else "beach" if t.get("natural") == "beach" else "rings"
        dev[key].append(flat(proj, w["ring"], 0.02))
    developments = [dev] if dev["rings"] or dev["golf"] else []

    out = {
        "version": 1,
        "vintage": {"roads": "OpenStreetMap extract 2026-11-27", "rail": "OpenStreetMap extract 2026-11-27",
                    "ports": "OpenStreetMap, Wikidata; cargo NCSI 2025", "airports": "OpenStreetMap, Wikidata; passengers NCSI 2025"},
        "sources": ["om_osm", "om_wikidata", "om_ncsi_yearbook"],
        "rules": RULES, "road_classes": ROAD_CLASSES, "rail_tiers": RAIL_TIERS,
        "roads": roads, "rail": rail, "ports": ports, "airports": airports, "developments": developments,
        "totals": {"network": {"road_links": len(roads), "rail_links": len(rail)},
                   "ports": {"count": len(ports)}, "airports": {"count": len(airports)}},
    }
    write_web("infrastructure.json", out)

    # The roads and railways as true lines in map km, drawn at every zoom by web/js/ext/layers/lines.js. The hex links
    # above stay in infrastructure.json; the browser draws the lines instead, so roads do not wave between hexes.
    road_lines, rail_lines = [], []
    for w in osm["ways"]:
        if w["layer"] == "road" and w.get("line"):
            hw = w["tags"].get("highway")
            cls = 0 if hw in ("motorway", "trunk") else 1 if hw == "primary" else None
            if cls is None:
                continue
            road_lines.append({"cls": cls, "name": w["tags"].get("ref") or w["tags"].get("name:en"), "pts": flat(proj, w["line"], 0.05)})
        elif w["layer"] == "rail" and w.get("line"):
            tier = 0 if w["tags"].get("railway") in ("rail", "light_rail") else 1
            rail_lines.append({"tier": tier, "name": w["tags"].get("name:en") or w["tags"].get("name"), "pts": flat(proj, w["line"], 0.05)})
    write_web("roadnet.json", {"version": 1, "vintage": "OpenStreetMap extract 2026-11-27", "sources": ["om_osm"],
                               "road_lines": [r for r in road_lines if len(r["pts"]) >= 4],
                               "rail_lines": [r for r in rail_lines if len(r["pts"]) >= 4]})
    print(f"    {len(roads)} road links, {len(rail)} rail links, {len(ports)} ports, {len(airports)} airports")
