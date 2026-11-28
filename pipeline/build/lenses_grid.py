"""Grid lenses: the hex's own value from global grids (`_grids` interim) and from the world arrays."""

from __future__ import annotations

import json

from ..core.paths import WEB_DATA
from ..core.store import load_interim

GRID_REQUIRES = ["_grids"]


def land_only(values, owner):
    return [v if owner[i] >= 0 else None for i, v in enumerate(values)]


def grid_lenses(world, units):
    try:
        g = load_interim("_grids")
    except FileNotFoundError:
        print("    ! _grids is not built: grid lenses are left out")
        return []
    owner = world["owner"]
    n = len(owner)
    km2 = g["hex_km2"]
    pct = world["pct"]
    out = []
    pop_years = sorted(int(k.split("_")[1]) for k in g if k.startswith("pop_"))
    POP_FIRST, POP_LAST = pop_years[0], pop_years[-1]  # noqa: N806 (constants of this build)

    def per(arr, fn):
        return [fn(arr[i]) if owner[i] >= 0 and arr[i] is not None else None for i in range(n)]

    out.append(({
        "id": "pop_density", "group": "people", "name": "Population density", "short_name": "Density",
        "icon": "l-density", "emoji": "\U0001f465", "unit": "people / km2", "format": "float", "scale": "log", "ramp": "plum",
        "higher_is": "neutral", "source": "om_geo_worldpop", "floor": 0.1,
        "description": f"People per km2 of the hex in {POP_LAST}, from the WorldPop 1 km grid adjusted to United Nations totals. "
        "The lowest colour is 0.1 people per km2 or fewer.",
        "note": f"A model of {POP_LAST}, not a count.",
        "time": {"file": "years", "key": "pop", "years": sorted(int(k.split("_")[1]) for k in g if k.startswith("pop_")),
                 "shown": POP_LAST, "interpolate": True, "speed": 2}},
        per(g[f"pop_{POP_LAST}"], lambda v: v / km2)))

    pc = [None] * n
    for i in range(n):
        a, b = g[f"pop_{POP_FIRST}"][i], g[f"pop_{POP_LAST}"][i]
        if owner[i] >= 0 and a is not None and b is not None and a >= 20:
            pc[i] = b / a - 1
    out.append(({
        "id": "pop_change", "group": "people", "name": f"Population change {POP_FIRST} to {POP_LAST}", "short_name": f"Change {POP_FIRST}-{POP_LAST}",
        "icon": "l-people", "emoji": "\U0001f4c8", "unit": "population change", "format": "pct", "scale": "linear", "ramp": "teal",
        "higher_is": "neutral", "source": "om_geo_worldpop",
        "description": f"People in the hex in {POP_LAST} divided by people in {POP_FIRST}, minus 1 (WorldPop, UN-adjusted). Hexes with "
        f"fewer than 20 people in {POP_FIRST} are blank.", "note": "Both years are modelled."}, pc))

    out.append(({
        "id": "built_share", "group": "land", "name": "Built-up share 2020", "icon": "l-developed", "emoji": "\U0001f3d9\ufe0f",
        "unit": "share of the hex", "format": "pct", "scale": "linear", "ramp": "built", "higher_is": "neutral",
        "source": "om_geo_ghsl",
        "description": "Built-up surface of 2020 divided by the area of the hex (GHSL, 30 arc-second grid)."},
        per(g["built_2020"], lambda v: min(1.0, v / (km2 * 1e6)))))
    out.append(({
        "id": "built_growth", "group": "land", "name": "New built-up land 2000 to 2020", "short_name": "Built-up growth",
        "icon": "l-developed", "emoji": "\U0001f3d7\ufe0f", "unit": "hectares per hex", "format": "float", "scale": "linear", "ramp": "gold",
        "higher_is": "neutral", "source": "om_geo_ghsl",
        "description": "Built-up surface of 2020 minus that of 2000 in the hex, in hectares (GHSL). Hexes with less than 1 "
        "hectare of growth are blank."},
        [(g["built_2020"][i] - g["built_2000"][i]) / 1e4 if owner[i] >= 0 and g["built_2020"][i] is not None and g["built_2000"][i] is not None
         else None for i in range(n)]))
    out.append(({
        "id": "lights", "group": "land", "name": "Night lights", "icon": "l-amenities", "emoji": "\U0001f4a1",
        "unit": "radiance", "format": "float", "scale": "log", "ramp": "fire", "higher_is": "neutral",
        "source": "om_geo_viirs",
        "description": "Average night-time radiance of 2024 over the hex (VIIRS Annual VNL V2, 500 m). Hexes below 0.5 are blank.",
        "note": "Lights also mark gas flares, ports and industrial sites.",
        "time": {"file": "years", "key": "lights", "years": sorted(int(k.split("_")[1]) for k in g if k.startswith("lights_")),
                 "shown": 2024, "speed": 1}},
        per(g["lights_2024"], lambda v: v)))
    lg = [None] * n
    for i in range(n):
        a, b = g["lights_2014"][i], g["lights_2024"][i]
        if owner[i] >= 0 and a is not None and b is not None:
            lg[i] = b - a
    out.append(({
        "id": "lights_growth", "group": "land", "name": "Night-light change 2014 to 2024", "short_name": "Lights since 2014",
        "icon": "l-amenities", "emoji": "\U0001f303", "unit": "change in radiance", "format": "float", "scale": "linear",
        "ramp": "heat", "higher_is": "neutral", "source": "om_geo_viirs", "domain": None,
        "description": "Mean radiance of 2024 minus that of 2014 (VIIRS Annual VNL V2). Positive: more light; negative: less light, "
        "for example where a flare or a camp closed."}, lg))

    out.append(({
        "id": "woodland", "group": "land", "name": "Woodland", "icon": "l-forest", "emoji": "\U0001f333", "unit": "share of the hex's land",
        "format": "pct", "scale": "linear", "ramp": "forest", "higher_is": "neutral", "source": "om_geo_worldcover",
        "description": "Share of the hex's land with tree cover (ESA WorldCover 2021): acacia and ghaf woodland, date palm "
        "groves, the Dhofar khareef woodland."}, [pct["forest"][i] / 100 if owner[i] >= 0 and world["cover"][i] > 0 else None for i in range(n)]))
    out.append(({
        "id": "farmland", "group": "land", "name": "Farmland", "icon": "l-farmland", "emoji": "\U0001f33e", "unit": "share of the hex's land",
        "format": "pct", "scale": "linear", "ramp": "farm", "higher_is": "neutral", "source": "om_geo_worldcover",
        "description": "Share of the hex's land in cropland (ESA WorldCover 2021): the Batinah coast, the oases of the interior "
        "and the Salalah plain."}, [pct["crop"][i] / 100 if owner[i] >= 0 and world["cover"][i] > 0 else None for i in range(n)]))
    try:
        w = json.loads((WEB_DATA / "world.json").read_text())
        elev = [w["elev"][i] if owner[i] >= 0 else None for i in range(n)]
        out.append(({
            "id": "elevation", "group": "land", "name": "Elevation", "icon": "l-home", "emoji": "\u26f0\ufe0f", "unit": "metres above sea level",
            "format": "int", "scale": "linear", "ramp": "sand", "higher_is": "neutral", "source": "om_geo_etopo",
            "description": "Mean land elevation of the hex (NOAA ETOPO 2022, 15 arc-second)."}, elev))
    except FileNotFoundError:
        pass

    out.append(({
        "id": "temp_mean", "group": "climate", "name": "Mean annual temperature", "icon": "l-amenities", "emoji": "\U0001f321\ufe0f", "unit": "degrees Celsius",
        "format": "float", "scale": "linear", "ramp": "heat", "higher_is": "neutral", "source": "om_geo_climate",
        "description": "Average temperature of the year, 1981-2010 climate (CHELSA V2.1).",
        "note": ""}, per(g["clim_tmean"], lambda v: v)))
    out.append(({
        "id": "temp_max", "group": "climate", "name": "Hottest-month maximum temperature", "short_name": "Summer heat",
        "icon": "l-amenities", "emoji": "\U0001f525", "unit": "degrees Celsius", "format": "float", "scale": "linear", "ramp": "heat",
        "higher_is": "bad", "source": "om_geo_climate",
        "description": "Average daily maximum of the warmest month, 1981-2010 climate (CHELSA V2.1).",
        "note": ""}, per(g["clim_tmax_warmest"], lambda v: v)))
    out.append(({
        "id": "rain_year", "group": "climate", "name": "Annual rainfall", "icon": "r-hydro", "emoji": "\U0001f327\ufe0f", "unit": "millimetres per year",
        "format": "int", "scale": "log", "ramp": "rain", "higher_is": "neutral", "source": "om_geo_climate",
        "description": "Total rainfall of the year, 1981-2010 climate (CHELSA V2.1)."},
        per(g["clim_rain_year"], lambda v: v)))
    out.append(({
        "id": "khareef", "group": "climate", "name": "Khareef rain, July to September", "short_name": "Khareef rain",
        "icon": "r-hydro", "emoji": "\u2601\ufe0f", "unit": "millimetres in three months", "format": "int", "scale": "log", "ramp": "rain",
        "higher_is": "neutral", "source": "om_geo_climate",
        "description": "Rainfall of July, August and September, 1981-2010 climate (CHELSA V2.1): the monsoon season "
        "that turns the Dhofar coast and mountains green."},
        per(g["clim_rain_jul_sep"], lambda v: v)))

    out.append(({
        "id": "road_density", "group": "infrastructure", "name": "Main road density", "icon": "l-commute", "emoji": "\U0001f6e3\ufe0f",
        "unit": "km of road per 100 km2", "format": "float", "scale": "log", "ramp": "cividis", "higher_is": "neutral",
        "source": "om_osm",
        "description": "Length of motorways, trunk, primary and secondary roads in the hex per 100 km2 (OpenStreetMap). "
        "Hexes with no such road are blank."}, per(g["road_km"], lambda v: 100 * v / km2)))
    out.append(({
        "id": "wells", "group": "infrastructure", "name": "Oil and gas wells", "icon": "r-oil", "emoji": "\U0001f6e2\ufe0f", "unit": "wells per hex",
        "format": "int", "scale": "log", "ramp": "rust", "higher_is": "neutral", "source": "om_osm",
        "description": "Petroleum wells mapped in OpenStreetMap, counted per hex. Hexes with no mapped well are blank.",
        "note": "Mapping is incomplete: the count shows where the fields are, not their output."},
        per(g["wells"], lambda v: v)))

    out.append(({
        "id": "protected", "group": "nature", "name": "Protected land", "icon": "r-hydro", "emoji": "\U0001f98c", "unit": "share of the hex",
        "format": "pct", "scale": "linear", "ramp": "forest", "higher_is": "neutral", "source": "om_osm",
        "description": "Share of the hex inside a nature reserve or protected area mapped in OpenStreetMap. Hexes with none are blank.",
        "note": "Only areas mapped in OpenStreetMap count; the official register is not open data."},
        per(g["protected"], lambda v: v)))
    return out
