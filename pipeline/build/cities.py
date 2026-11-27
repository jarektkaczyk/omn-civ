"""cities.json: one banner per wilayat seat (63).

The seat is the OpenStreetMap place (city, town or village) that carries the wilayat's name, nearest to the wilayat's
land. A banner's population is the registered population of its whole wilayat (NCSI), and `scope` says so: Oman
publishes no population for towns. Muscat is the capital.
"""

from __future__ import annotations

import math
import re

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from ..sources._om_units import GOVERNORATES, SEAT_NAMES, wilayat_codes
from .world import arabic_key

REQUIRES = ["_world", "_units", "om_osm"]
PRODUCES = ["cities.json"]

PLACE_RANK = {"city": 0, "town": 1, "village": 2, "suburb": 3, "hamlet": 4, "locality": 5, "neighbourhood": 5, "island": 6}


def build() -> None:
    world = load_interim("_world")
    units = load_interim("_units")
    osm = load_interim("om_osm")
    gp = world["grid"]
    grid = HexGrid(gp["radius"], gp["cols"], gp["rows"])
    proj = MapProjection(world["projection"]["min_x"], world["projection"]["max_y"], world["projection"]["margin"])
    owner, county = world["owner"], world["county"]
    codes = world["counties"]
    cell_wil: dict[str, list[int]] = {}
    for i, c in enumerate(county):
        if c >= 0 and owner[i] >= 0:
            cell_wil.setdefault(codes[c], []).append(i)

    places = []
    for n in osm["nodes"]:
        t = n["tags"]
        if n["layer"] == "place" and t.get("name") and t.get("place") in PLACE_RANK:
            places.append((arabic_key(t["name"]), n))
    for w in osm["ways"]:
        t = w["tags"]
        if w["layer"] == "place" and t.get("name") and "centroid" in w and t.get("place") in PLACE_RANK:
            places.append((arabic_key(t["name"]), {"lon": w["centroid"][0], "lat": w["centroid"][1], "tags": t}))

    def centre_of(code):
        cs = cell_wil.get(code) or []
        if not cs:
            return None
        xy = [grid.center(*grid.col_row(i)) for i in cs]
        return sum(p[0] for p in xy) / len(xy), sum(p[1] for p in xy) / len(xy)

    used: set[int] = set()
    cities = []
    gov_abbr = {g[0]: g[1] for g in GOVERNORATES}
    gov_name = {g[0]: g[2] for g in GOVERNORATES}
    notes = []
    for code, gcode, yb_name, name, ar in wilayat_codes():
        u = units["wilayats"][code]
        want = arabic_key(SEAT_NAMES.get(yb_name, ar))
        cand = [(PLACE_RANK[n["tags"]["place"]], n) for k, n in places if k == want]
        cx = centre_of(code)
        best = None
        if cand:
            def score(item):
                rank, n = item
                x, y = proj(n["lon"], n["lat"])
                inside = grid.cell_at(x, y)
                in_wil = inside >= 0 and inside in set(cell_wil.get(code, ()))
                d = math.dist((x, y), cx) if cx else 0.0
                return (0 if in_wil else 1, rank, d)
            best = min(cand, key=score)[1]
        if best is not None:
            x, y = proj(best["lon"], best["lat"])
            lonlat = (best["lon"], best["lat"])
        elif cx:
            x, y = cx
            lonlat = proj.inverse(x, y)
            notes.append(f"{name}: no OpenStreetMap place named like the wilayat; banner at the centre of its hexes")
        else:
            notes.append(f"{name}: no hexes and no place; no banner")
            continue
        # Banner cell: the hex under the seat if it is Omani land, else the nearest Omani hex of the wilayat.
        cell = grid.cell_at(x, y)
        mine = cell_wil.get(code, [])
        if cell < 0 or owner[cell] < 0 or cell not in set(mine):
            if mine:
                cell = min(mine, key=lambda i: math.dist(grid.center(*grid.col_row(i)), (x, y)))
        if cell in used:
            ring = [j for j in grid.neighbours(cell) if j not in used and owner[j] >= 0]
            if ring:
                cell = min(ring, key=lambda j: math.dist(grid.center(*grid.col_row(j)), (x, y)))
        used.add(cell)
        cities.append({
            "id": code, "name": name, "name_ar": u["name_ar"].replace("\u0648\u0644\u0627\u064a\u0629 ", ""),
            "full": f"{name}, {gov_name[gcode]}", "states": [gov_abbr[gcode]], "governorate": gcode, "wilayat": code,
            "kind": "capital" if name == "Muscat" else "seat", "city_view": False, "metro": False, "fua": None,
            "capital": name == "Muscat", "x": round(x, 1), "y": round(y, 1), "cell": cell,
            "lon": round(lonlat[0], 4), "lat": round(lonlat[1], 4),
            "scope": "wilayat", "population": u["population"], "omani": u["omani"], "expatriate": u["expatriate"],
            "expat_share": round(u["expat_share"], 4),
            "employed": None, "yields": {}, "jobs": {}, "wage": None, "unemployment": None, "gdp": None,
            "growth": round(u["growth"], 4) if u["growth"] is not None else None, "growth_years": u["growth_years"],
            "pop_series": u["pop_series"],
            "footprint": [cell], "peers": [],
        })
    cities.sort(key=lambda c: -c["population"])
    for rank, c in enumerate(cities, 1):
        c["ranks"] = {"population": rank}
    by_g = sorted((c for c in cities if c["growth"] is not None), key=lambda c: -c["growth"])
    for rank, c in enumerate(by_g, 1):
        c["ranks"]["growth"] = rank
    for n in notes:
        print(f"    note: {n}")
    print(f"    {len(cities)} banners")
    write_web("cities.json", cities)
