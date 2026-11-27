"""Administrative units of Oman with their registered population and map footprint (`_units` interim).

Wilayat level: registered Omani and expatriate residents (NCSI yearbook table 2-7), share of expatriates, change
since 2023. Governorate level: the same sums plus the governorate tables of the yearbook. Land area is counted in
hexes of the map (about 65 km2 each), so small wilayats carry a coarse area; the density lens therefore uses the
gridded WorldPop values below the wilayat level and this registered density only as a wilayat figure.
"""

from __future__ import annotations

import math

from ..core.hexgrid import SQRT3
from ..core.store import load_interim, save_interim
from ..sources._om_units import GOVERNORATES, wilayat_codes

REQUIRES = ["_world", "om_ncsi_yearbook"]
PRODUCES = ["_units"]


def build() -> None:
    world = load_interim("_world")
    yb = load_interim("om_ncsi_yearbook")
    radius = world["grid"]["radius"]
    hex_km2 = 1.5 * SQRT3 * radius * radius
    owner, county = world["owner"], world["county"]
    gov_cells = [0] * len(GOVERNORATES)
    wil = wilayat_codes()
    wil_cells = {w[0]: 0 for w in wil}
    codes = world["counties"]
    for i, o in enumerate(owner):
        if o >= 0:
            gov_cells[o] += 1
            if county[i] >= 0:
                wil_cells[codes[county[i]]] += 1
    wilayats = {}
    for code, gcode, yb_name, name, ar in wil:
        d = yb["wilayats"][code]
        total = {y: d[f"exp_{y}"] + d[f"omani_{y}"] for y in (2023, 2024, 2025)}
        area = wil_cells[code] * hex_km2
        wilayats[code] = {
            "code": code, "governorate": gcode, "name": name, "name_ar": "\u0648\u0644\u0627\u064a\u0629 " + ar,
            "population": total[2025], "omani": d["omani_2025"], "expatriate": d["exp_2025"],
            "expat_share": d["exp_2025"] / total[2025] if total[2025] else None,
            "pop_series": {str(y): total[y] for y in total},
            "growth": total[2025] / total[2023] - 1 if total[2023] else None,
            "growth_years": [2023, 2025],
            "omani_growth": d["omani_2025"] / d["omani_2023"] - 1 if d["omani_2023"] else None,
            "cells": wil_cells[code], "area_km2": round(area) if wil_cells[code] >= 3 else None,
            "density": total[2025] / area if wil_cells[code] >= 3 else None,
        }
    governorates = {}
    for k, (code, abbr, en, ar, osm) in enumerate(GOVERNORATES):
        g = yb["governorates"][code]
        members = [w for w in wilayats.values() if w["governorate"] == code]
        omani = sum(w["omani"] for w in members)
        exp = sum(w["expatriate"] for w in members)
        series = {y: sum(w["pop_series"][y] for w in members) for y in ("2023", "2024", "2025")}
        governorates[code] = {
            "code": code, "abbr": abbr, "name": en, "name_ar": ar,
            "population": exp + omani, "omani": omani, "expatriate": exp,
            "expat_share": exp / (exp + omani),
            "pop_series": series, "growth": series["2025"] / series["2023"] - 1, "growth_years": [2023, 2025],
            "area_km2": g["area_km2"], "density": g["density_2025"], "cells": gov_cells[k],
        }
        for key, tab in yb.get("governorate_tables", {}).items():
            governorates[code][f"t_{key}"] = tab["rows"].get(code)
    sultanate = {"population": yb["sultanate_2025"]["omani"] + yb["sultanate_2025"]["expatriate"],
                 "omani": yb["sultanate_2025"]["omani"], "expatriate": yb["sultanate_2025"]["expatriate"],
                 "area_km2": sum(g["area_km2"] for g in yb["governorates"].values())}
    save_interim("_units", {"vintage": yb.get("vintage") if "vintage" in yb else "NCSI Statistical Yearbook 2026",
                            "hex_km2": hex_km2, "wilayats": wilayats, "governorates": governorates, "sultanate": sultanate,
                            "tables": yb.get("governorate_tables", {})})
    print(f"    {len(wilayats)} wilayats, {len(governorates)} governorates, {sultanate['population']:,} registered residents")
