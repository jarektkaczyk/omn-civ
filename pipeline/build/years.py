"""years.json: the frames of the lenses that play year by year (night lights 2014-2024, population 2015, 2020 and 2025).

Frames are integer arrays over the Omani land hexes (`cells`), scaled by `scale`. The browser swaps a lens's values for
the frame of the year on the motion clock (web/js/ext/yearlapse).
"""

from __future__ import annotations

from ..core.store import load_interim, write_web

REQUIRES = ["_world", "_grids"]
PRODUCES = ["years.json"]


def build() -> None:
    world = load_interim("_world")
    g = load_interim("_grids")
    owner = world["owner"]
    cells = [i for i, o in enumerate(owner) if o >= 0]
    km2 = g["hex_km2"]
    series = {}

    def put(key, years, getter, scale, label, unit):
        vals = []
        for y in years:
            arr = getter(y)
            row = []
            for i in cells:
                v = arr[i]
                row.append(None if v is None else round(v * scale))
            vals.append(row)
        series[key] = {"years": years, "scale": scale, "values": vals, "label": label, "unit": unit}

    lights_years = sorted(int(k.split("_")[1]) for k in g if k.startswith("lights_"))
    put("lights", lights_years, lambda y: list(g[f"lights_{y}"]), 100,
        "Night lights", "mean radiance")
    pop_years = sorted(int(k.split("_")[1]) for k in g if k.startswith("pop_"))
    put("pop", pop_years, lambda y: [None if v is None else v / km2 for v in g[f"pop_{y}"]], 100,
        "Population density", "people / km2")
    write_web("years.json", {
        "version": 1,
        "vintage": {"lights": "VIIRS Annual VNL V2, 2014-2024", "population": "WorldPop Global2 R2025A UN-adjusted, 2015, 2020 and 2025"},
        "sources": ["om_geo_viirs", "om_geo_worldpop"],
        "rules": ["Night lights: the mean radiance of each year over every hex, from the Annual VNL V2 grids. Hexes with no "
                  "light read 0 in every year.",
                  "Population: WorldPop Global2 1 km grids of 2015, 2020 and 2025 summed per hex; years between two grids are a straight "
                  "blend of the two, not data."],
        "cells": cells,
        "series": series,
    })
    print(f"    {len(cells)} cells, series: " + ", ".join(f"{k} {len(v['years'])} years" for k, v in series.items()))
