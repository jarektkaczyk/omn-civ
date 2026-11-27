"""states.json (the 11 governorates), nation.json (the Sultanate) and counties.json (the 63 wilayats).

Slots keep the names of the engine contracts: `states` are governorates, `counties` are wilayats.
"""

from __future__ import annotations

from ..core.store import load_interim, write_web
from ..sources._om_units import GOVERNORATES, wilayat_codes

REQUIRES = ["_world", "_units", "om_ncsi_yearbook"]
PRODUCES = ["states.json", "nation.json", "counties.json"]

SEATS = {"01": "Muscat", "02": "Salalah", "03": "Khasab", "04": "Al Buraymi", "05": "Nizwa", "06": "Sohar",
         "07": "Ar Rustaq", "08": "Sur", "09": "Ibra", "10": "Ibri", "11": "Haima"}
PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"]


def build() -> None:
    world = load_interim("_world")
    units = load_interim("_units")
    yb = load_interim("om_ncsi_yearbook")
    owner, county = world["owner"], world["county"]
    wil = wilayat_codes()
    wil_name = {w[0]: w[3] for w in wil}
    seat_code = {}
    for code, gcode, _, name, _ in wil:
        if SEATS[gcode] == name:
            seat_code[gcode] = code
    pct = world["pct"]
    cover = world["cover"]

    gov_rows = list(units["governorates"].values())
    pop_rank = {g["code"]: r for r, g in enumerate(sorted(gov_rows, key=lambda g: -g["population"]), 1)}
    growth_rank = {g["code"]: r for r, g in enumerate(sorted(gov_rows, key=lambda g: -g["growth"]), 1)}
    states = []
    for k, (code, abbr, en, ar, osm) in enumerate(GOVERNORATES):
        g = units["governorates"][code]
        cells = [i for i, o in enumerate(owner) if o == k]
        land = None
        have = [i for i in cells if cover[i] > 0]
        if have:
            land = {key: round(sum(pct[key][i] for i in have) / len(have) / 100, 3) for key in PCT_KEYS}
        ent = g.get("t_enterprises")
        unemp = g.get("t_unemployment")
        states.append({
            "fips": code, "abbr": abbr, "name": en, "name_ar": ar,
            "capitals": [{"gmina": seat_code[code], "name": wil_name[seat_code[code]], "role": "seat"}],
            "population": g["population"], "omani": g["omani"], "expatriate": g["expatriate"],
            "expat_share": round(g["expat_share"], 4),
            "employed": ent[3] if ent else None,
            "yields": {}, "jobs": {}, "wage": None,
            "unemployment": unemp[0] / 100 if unemp else None, "gdp": None,
            "growth": round(g["growth"], 4), "growth_years": g["growth_years"], "pop_series": g["pop_series"],
            "area_km2": g["area_km2"], "density": g["density"],
            "ranks": {"population": pop_rank[code], "growth": growth_rank[code]},
            "land": land, "energy": None, "cells": len(cells),
        })
    write_web("states.json", states)

    sul = units["sultanate"]
    unemp_total = yb["governorate_tables"].get("unemployment", {}).get("total")
    ent_total = yb["governorate_tables"].get("enterprises", {}).get("total")
    series = {y: sum(g["pop_series"][y] for g in gov_rows) for y in ("2023", "2024", "2025")}
    write_web("nation.json", {
        "vintage": "NCSI registered population at 2025-12-31 (Statistical Yearbook 2026)",
        "year": 2025, "population_date": "2025-12-31", "gdp_vintage": None,
        "years": {"population": 2025, "workers": 2025, "unemployment": 2025},
        "nation": {
            "population": sul["population"], "omani": sul["omani"], "expatriate": sul["expatriate"],
            "expat_share": round(sul["expatriate"] / sul["population"], 4),
            "employed": ent_total[3] if ent_total else None, "yields": {}, "jobs": {}, "wage": None,
            "unemployment": unemp_total[0] / 100 if unemp_total else None, "gdp": None,
            "growth": round(series["2025"] / series["2023"] - 1, 4), "growth_years": [2023, 2025],
            "pop_series": series, "area_km2": sul["area_km2"],
        },
        "yields": [], "industries": {},
    })

    # counties.json: wilayat table, column-oriented
    fields = [
        {"key": "population", "label": "Registered residents", "format": "int", "unit": "people", "higher_is": "neutral",
         "source": "om_ncsi_yearbook", "level": "wilayat", "group": "people",
         "description": "Omanis and expatriates registered in the wilayat at the end of 2025 (NCSI)."},
        {"key": "expat_share", "label": "Expatriates", "format": "pct", "unit": "share of registered residents",
         "higher_is": "neutral", "source": "om_ncsi_yearbook", "level": "wilayat", "group": "people",
         "description": "Registered non-Omani residents divided by all registered residents, end of 2025 (NCSI)."},
        {"key": "growth", "label": "Change 2023-2025", "format": "pct", "unit": "population change",
         "higher_is": "neutral", "source": "om_ncsi_yearbook", "level": "wilayat", "group": "people",
         "description": "Registered residents at the end of 2025 divided by those at the end of 2023, minus 1 (NCSI)."},
        {"key": "density", "label": "Density", "format": "float", "unit": "people / km2", "higher_is": "neutral",
         "source": "om_ncsi_yearbook", "level": "wilayat", "group": "people",
         "description": "Registered residents per km2 of the wilayat's hexes on the map (null below 3 hexes)."},
    ]
    columns = ["geoid", "name", "type", "governorate", "state", "population", "area_km2", "expat_share", "growth", "density",
               "cell"]
    cells_of = {}
    for i, c in enumerate(county):
        if c >= 0 and owner[i] >= 0:
            cells_of.setdefault(world["counties"][c], []).append(i)
    abbr_of = {g[0]: g[1] for g in GOVERNORATES}
    gname = {g[0]: g[2] for g in GOVERNORATES}
    rows = []
    for code, gcode, _, name, _ in wil:
        u = units["wilayats"][code]
        cs = cells_of.get(code) or []
        rows.append([code, name, "wilayat", gname[gcode], abbr_of[gcode], u["population"], u["area_km2"],
                     round(u["expat_share"], 4), round(u["growth"], 4), round(u["density"], 1) if u["density"] else None,
                     cs[len(cs) // 2] if cs else None])
    write_web("counties.json", {"vintage": units.get("vintage"), "fields": fields, "columns": columns, "rows": rows})
