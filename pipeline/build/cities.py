"""cities.json: one banner for the capital, Muscat, and one per other wilayat seat (58 seats).

The seat is the OpenStreetMap place (city, town or village) that carries the wilayat's name, nearest to the wilayat's
land. Eight wilayats have a seat town of another name (om_units.json `seat_names`, with sources in `seat_sources`): the
banner keeps the wilayat's name and `seat` names the town. A banner's population is the registered population of its whole wilayat (NCSI), and `scope` says so: Oman
publishes no population for towns.

Muscat, the capital, is the city of five wilayats (CAPITAL_WILAYATS): Muscat, Muttrah, Bawshar, As Seeb and Al
Amerat form one built-up area along the coast from As Seeb to the old walled town. Its banner carries the sum of
their registered residents (`scope` "city", `wilayats` lists the codes) and stands at CAPITAL_SEAT, in the middle of
the city, not at the old town. `spill` lists the city's other built-up hexes ([cell, WorldPop people of the newest grid year]): the
hexes of the five wilayats whose GHSL 2020 built-up surface is BUILT_URBAN_SHARE of the hex or more, connected to
the banner hex. The browser draws them as city tiles (render/art/city.js metroSpill). The five wilayats stay admin
units in world.json and counties.json (lenses, hover, search). Qurayyat, the sixth wilayat of the governorate,
keeps its own banner.
"""

from __future__ import annotations

import math
import re

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from ..sources._om_units import GOVERNORATES, SEAT_NAMES, SEAT_NAMES_EN, wilayat_codes
from .world import BUILT_URBAN_SHARE, arabic_key

REQUIRES = ["_world", "_units", "_grids", "om_osm"]
PRODUCES = ["cities.json"]

CAPITAL = "Muscat"
CAPITAL_ID = "muscat"
CAPITAL_WILAYATS = ["0101", "0102", "0104", "0105", "0103"]  # Muscat, Muttrah, Bawshar, As Seeb, Al Amerat
# The banner stands at the OpenStreetMap place of this English name (name:en): Qurum, on the line between Muttrah and
# Bawshar, between the business district of Ruwi and the ministries of Al Khuwair.
CAPITAL_SEAT = "Qurum"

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
    capital = capital_city(world, units, load_interim("_grids"), grid, proj, cell_wil, osm, gov_abbr, notes)
    if capital:
        used.add(capital["cell"])
        cities.append(capital)
    for code, gcode, yb_name, name, ar in wilayat_codes():
        if capital and code in CAPITAL_WILAYATS:
            continue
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
        if best is None and yb_name in SEAT_NAMES:
            raise ValueError(f"{name}: no OpenStreetMap place {SEAT_NAMES[yb_name]!r}, the verified seat of the wilayat")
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
            "kind": "seat", "city_view": False, "metro": False, "fua": None, "capital": False, "x": round(x, 1), "y": round(y, 1), "cell": cell,
            "lon": round(lonlat[0], 4), "lat": round(lonlat[1], 4),
            # The seat town when it is not named like the wilayat (Hasik for Shalim and the Hallaniyat Islands).
            "seat": SEAT_NAMES_EN.get(yb_name) if best is not None else None,
            "placed": "seat" if best is not None else "centre",
            "scope": "wilayat", "population": u["population"], "omani": u["omani"], "expatriate": u["expatriate"],
            "expat_share": round(u["expat_share"], 4), "pop_date": max(u["pop_series"]),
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
    if capital:
        print(f"    {CAPITAL}: {capital['population']:,} people in {len(CAPITAL_WILAYATS)} wilayats, banner hex "
              f"{capital['cell']}, {len(capital['spill'])} more built-up hexes")
    print(f"    {len(cities)} banners")
    write_web("cities.json", cities)


def capital_city(world, units, grids, grid, proj, cell_wil, osm, gov_abbr, notes) -> dict | None:
    """The capital banner: one city for the wilayats of CAPITAL_WILAYATS (see the module docstring)."""
    wil = [units["wilayats"].get(code) for code in CAPITAL_WILAYATS]
    if not all(wil):
        notes.append(f"{CAPITAL}: a wilayat of the capital has no figures; each wilayat keeps its own banner")
        return None
    owner, water = world["owner"], world["water"]
    mine = [i for code in CAPITAL_WILAYATS for i in cell_wil.get(code, [])]
    mine_set = set(mine)
    hex_m2 = grids["hex_km2"] * 1e6
    pop_year = max(int(k.split("_")[1]) for k in grids if k.startswith("pop_"))
    built, people = grids["built_2020"], grids[f"pop_{pop_year}"]

    def is_built(i):
        return owner[i] >= 0 and not water[i] and (built[i] or 0) / hex_m2 >= BUILT_URBAN_SHARE

    seat = None
    for n in osm["nodes"]:
        t = n["tags"]
        if n["layer"] == "place" and t.get("name:en") == CAPITAL_SEAT and t.get("place") in PLACE_RANK:
            seat = n
            break
    if seat is not None:
        x, y = proj(seat["lon"], seat["lat"])
    else:
        pts = [grid.center(*grid.col_row(i)) for i in mine if is_built(i)] or [grid.center(*grid.col_row(i)) for i in mine]
        x, y = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        notes.append(f"{CAPITAL}: no OpenStreetMap place {CAPITAL_SEAT}; banner at the middle of the built-up hexes")
    cell = grid.cell_at(x, y)
    if cell not in mine_set or owner[cell] < 0 or water[cell]:
        cell = min((i for i in mine if not water[i]), key=lambda i: math.dist(grid.center(*grid.col_row(i)), (x, y)))
    lon, lat = proj.inverse(x, y)

    # The built-up hexes of the five wilayats that touch the banner hex through other built-up hexes.
    seen, frontier, spill = {cell}, [cell], []
    while frontier:
        nxt = []
        for i in frontier:
            for j in grid.neighbours(i):
                if j in seen or j not in mine_set:
                    continue
                seen.add(j)
                if is_built(j):
                    spill.append([j, int(round(people[j] or 0))])
                    nxt.append(j)
        frontier = nxt
    spill.sort(key=lambda s: -s[1])

    pop = sum(u["population"] for u in wil)
    omani = sum(u["omani"] for u in wil)
    expat = sum(u["expatriate"] for u in wil)
    years = sorted(set.intersection(*(set(u["pop_series"]) for u in wil)))
    series = {y: sum(u["pop_series"][y] for u in wil) for y in years}
    first, last = (years[0], years[-1]) if years else (None, None)
    growth = series[last] / series[first] - 1 if years and series[first] else None
    gcode = wil[0]["governorate"]
    return {
        "id": CAPITAL_ID, "name": CAPITAL, "name_ar": units["wilayats"][CAPITAL_WILAYATS[0]]["name_ar"].replace("\u0648\u0644\u0627\u064a\u0629 ", ""),
        "full": f"{CAPITAL}, {next(g[2] for g in GOVERNORATES if g[0] == gcode)} Governorate", "states": [gov_abbr[gcode]], "governorate": gcode, "wilayat": None,
        "wilayats": list(CAPITAL_WILAYATS), "parts": [u["name"] for u in wil],
        "kind": "capital", "city_view": False, "metro": False, "fua": None, "capital": True,
        "x": round(x, 1), "y": round(y, 1), "cell": cell, "lon": round(lon, 4), "lat": round(lat, 4),
        "seat": None, "placed": "seat" if seat is not None else "centre",
        "scope": "city", "population": pop, "omani": omani, "expatriate": expat,
        "expat_share": round(expat / pop, 4) if pop else None, "pop_date": last,
        "employed": None, "yields": {}, "jobs": {}, "wage": None, "unemployment": None, "gdp": None,
        "growth": round(growth, 4) if growth is not None else None,
        "growth_years": [int(first), int(last)] if growth is not None else None,
        "pop_series": series,
        "footprint": [cell] + [s[0] for s in spill], "spill": spill, "peers": [],
    }
