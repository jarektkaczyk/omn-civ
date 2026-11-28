"""Lenses for Oman: one value per hex for each metric, grouped for the lens dock.

Three kinds of lens:

* wilayat lenses: every hex of a wilayat shows the wilayat's value (NCSI registered population);
* governorate lenses: every hex of a governorate shows the governorate's value (NCSI yearbook tables; the unemployment
  rate from the newest Monthly Statistical Bulletin);
* grid lenses: the hex's own value from a global grid (WorldPop, GHSL, CHELSA, ESA WorldCover, ETOPO, OpenStreetMap),
  built in `lenses_grid.py` from the `_grids` interim.

The legend domain is the 2nd to 98th percentile of the hexes that have a value. Missing source data leaves a lens out;
it returns on the next build.
"""

from __future__ import annotations

from ..core.store import load_interim, load_interim_payload, write_web
from .lenses_grid import GRID_REQUIRES, grid_lenses

REQUIRES = ["_world", "_units", "om_ncsi_bulletin"] + GRID_REQUIRES
PRODUCES = ["lenses.json"]

GROUPS = [
    {"id": "people", "name": "People"},
    {"id": "work", "name": "Work and services"},
    {"id": "land", "name": "Land"},
    {"id": "climate", "name": "Climate"},
    {"id": "infrastructure", "name": "Infrastructure"},
    {"id": "nature", "name": "Nature"},
]

R = {  # ramps, dark to light
    "plum": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"],
    "gold": ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"],
    "teal": ["#0b2a2e", "#165a5c", "#2f8f83", "#7cc29a", "#d4ecb0", "#ffffe0"],
    "fire": ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"],
    "cividis": ["#00224e", "#35456c", "#666970", "#948e77", "#c8b866", "#fee838"],
    "mako": ["#0b0405", "#382a54", "#395d9c", "#3497a9", "#60ceac", "#def5e5"],
    "blue": ["#08203e", "#0f4c81", "#2a7fc1", "#5fa8e0", "#a6d1f2", "#eaf5ff"],
    "violet": ["#1a0a2e", "#3f1d6b", "#6a3fa0", "#9a72c9", "#c9a9e6", "#f3e8ff"],
    "rose": ["#2b0b1e", "#5e1742", "#93275f", "#c84f7c", "#ea8fa8", "#fbd9e1"],
    "olive": ["#1c1a05", "#45410f", "#76701d", "#a8a033", "#d4ce62", "#f8f6c4"],
    "rust": ["#1a0505", "#4a0f0f", "#80201a", "#b8452b", "#e07b54", "#f9c9a8"],
    "dusk": ["#1a1033", "#3d2466", "#6b3d8f", "#a5649c", "#d99a8f", "#f7dca0"],
    "forest": ["#0b1f0f", "#14401c", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"],
    "farm": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
    "built": ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
    "sand": ["#2a1d0c", "#5c4219", "#94692a", "#c99b4a", "#e8c982", "#faf0cf"],
    "heat": ["#10264a", "#2c5f94", "#8ec1c9", "#f2e3a1", "#ee9b4a", "#b0261c"],
    "rain": ["#fbf0d6", "#cfe3b4", "#8fcbb0", "#4aa3b4", "#2a6aa8", "#1a2f6b"],
}


# What the legend says (description, note) and what only the Almanac says (method). A note is at most the unit level or
# a caveat the reader needs to read the colours; how the figure is made goes in `method`.
TEXT = {
    "registered_density": ("People registered in the wilayat at the end of 2025, per km2.", "Per wilayat.",
                           "Omanis and expatriates registered at the end of 2025 (NCSI), divided by the km2 of the wilayat's hexes on the map."),
    "expat_share": ("Share of registered residents who are not Omani, end of 2025.", "Per wilayat.",
                    "Registered non-Omani residents divided by all registered residents in the wilayat, end of 2025 (NCSI)."),
    "pop_growth": ("Change in registered residents between the end of 2023 and the end of 2025.", "Per wilayat.",
                   "Registered residents at the end of 2025 divided by those at the end of 2023, minus 1 (NCSI)."),
    "unemployment": ("Share of the labour force looking for work, both sexes, {month}.", "Per governorate.",
                     "Job seekers rate by governorate, NCSI Monthly Statistical Bulletin ({title}, table 20). The same "
                     "series as the yearbook's unemployment rate (Statistical Yearbook 2026 table 4-25, 2025)."),
    "workers_per_resident": ("Workers of registered enterprises per 100 registered residents, 2025.", "Per governorate. Workers count where the enterprise is registered.",
                             "Workers of the enterprises registered in the governorate in 2025 per 100 registered residents (NCSI, Statistical Yearbook 2026 table 9-6)."),
    "broadband": ("Fixed broadband subscriptions per 100 registered residents, end of 2025.", "Per governorate.",
                  "Fixed broadband subscriptions at the end of 2025 per 100 registered residents (NCSI, Statistical Yearbook 2026 table 12-5)."),
    "pop_density": ("People per km2, in 2015, 2020 and 2025.", "",
                    "WorldPop Global2 R2025A 1 km grid, constrained to cells with buildings and adjusted to United Nations totals, summed per hex and divided by the hex area. A model of each year, not a count; it covers residents of all nationalities. Years between two grids are a straight blend."),
    "pop_change": ("Change in the number of people between 2015 and 2025.", "",
                   "People in the hex in 2025 divided by people in 2015, minus 1 (WorldPop Global2 R2025A, UN-adjusted). Hexes with fewer than 20 people in 2015 have no ratio and are blank. Both years are modelled."),
    "built_share": ("Share of the hex covered by buildings in 2020.", "",
                    "Built-up surface of 2020 divided by the area of the hex (GHSL GHS-BUILT-S R2023A, 30 arc-second grid)."),
    "built_growth": ("Built-up land added between 2000 and 2020, in hectares per hex.", "",
                     "Built-up surface of 2020 minus that of 2000 in the hex (GHSL GHS-BUILT-S R2023A)."),
    "lights": ("Night-time light, year by year from 2014 to 2024.", "Lights also mark gas flares, ports and industrial sites.",
               "Mean radiance of 2024 over the hex (VIIRS Annual VNL V2, 500 m, rescaled to 0-2,000 by the Zenodo mirror)."),
    "lights_growth": ("Change in night-time light between 2014 and 2024.", "",
                      "Mean radiance of 2024 minus that of 2014 (VIIRS Annual VNL V2). Positive: more light; negative: less light, for example where a flare or a camp closed."),
    "woodland": ("Share of the hex's land under trees.", "",
                 "Tree cover (ESA WorldCover 2021) as a share of the hex's land points: acacia and ghaf woodland, date palm groves, the Dhofar khareef woodland."),
    "farmland": ("Share of the hex's land under crops.", "",
                 "Cropland (ESA WorldCover 2021) as a share of the hex's land points: the Batinah coast, the oases of the interior, the Salalah plain."),
    "elevation": ("Height of the land above sea level.", "", "Mean land elevation of the hex (NOAA ETOPO 2022, 15 arc-second)."),
    "temp_mean": ("Average temperature of the year.", "",
                  "1981-2010 climate (CHELSA V2.1, 30 arc-second grid, about 1 km): a hex takes the mean of the grid values under its centre and sample points."),
    "temp_max": ("Average daily maximum of the warmest month.", "",
                 "1981-2010 climate (CHELSA V2.1, 30 arc-second grid, about 1 km): a hex takes the mean of the grid values under its centre and sample points."),
    "rain_year": ("Rainfall of a whole year.", "",
                  "1981-2010 climate (CHELSA V2.1, 30 arc-second grid, about 1 km): a hex takes the mean of the grid values under its centre and sample points."),
    "khareef": ("Rainfall of July, August and September: the monsoon that turns Dhofar green.", "",
                "Sum of the July, August and September rainfall, 1981-2010 climate (CHELSA V2.1, about 1 km grid)."),
    "road_density": ("Length of motorways and main roads per 100 km2.", "",
                     "Motorways, trunk, primary and secondary roads in the OpenStreetMap extract, summed per hex."),
    "wells": ("Oil and gas wells in the hex.", "The count shows where the fields are, not their output.",
              "Petroleum wells (man_made=petroleum_well) in the OpenStreetMap extract, counted per hex. Mapping is incomplete."),
    "protected": ("Share of the hex inside a nature reserve or protected area.", "",
                  "Nature reserves and protected areas mapped in OpenStreetMap; the official register is not open data."),
}


def percentile(sorted_vals: list[float], q: float) -> float:
    k = (len(sorted_vals) - 1) * q
    lo = int(k)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def finish(spec: dict, values: list) -> dict | None:
    """Add the legend domain (2nd-98th percentile) to a lens spec and attach its values."""
    have = sorted(v for v in values if v is not None)
    if len(have) < 10:
        print(f"    ! lens {spec['id']}: only {len(have)} hexes with a value; left out")
        return None
    lo, hi = percentile(have, 0.02), percentile(have, 0.98)
    if spec.get("domain") is None:
        spec.pop("domain", None)
    floor = spec.pop("floor", None)
    if "domain" not in spec:
        if spec.get("scale") == "log":
            lo = max(lo, have[0], 1e-9) if have[0] > 0 else max(lo, 1e-3)
            # A floor for grids with many empty hexes (WorldPop Global2 puts people only where there are buildings).
            lo = max(lo, floor or 0)
        if hi <= lo:
            hi = lo + 1
        spec["domain"] = [round(lo, 4), round(hi, 4)]
    if spec["id"] in TEXT:
        spec["description"], note, spec["method"] = (x.format(**FILL) for x in TEXT[spec["id"]])
        spec["note"] = note
        if not note:
            spec.pop("note", None)
    for key in ("name", "short_name", "unit", "description", "note", "method"):
        if isinstance(spec.get(key), str):
            spec[key] = spec[key].replace("km2", "km\u00b2")
    spec["ramp"] = R[spec["ramp"]] if isinstance(spec["ramp"], str) else spec["ramp"]
    spec["values"] = [None if v is None else (round(v, 4) if isinstance(v, float) else v) for v in values]
    return spec


FILL: dict = {"month": "", "title": ""}  # the bulletin month and title, set by build()


def build() -> None:
    world = load_interim("_world")
    units = load_interim("_units")
    bulletin = load_interim("om_ncsi_bulletin")
    FILL.update(month=bulletin["month"], title=bulletin["title"])
    owner, county = world["owner"], world["county"]
    wil_codes = world["counties"]
    n = len(owner)

    def wilayat_values(getter):
        out = [None] * n
        for i in range(n):
            if owner[i] >= 0 and county[i] >= 0:
                out[i] = getter(units["wilayats"][wil_codes[county[i]]])
        return out

    def governorate_values(getter):
        gcodes = world["states"]
        out = [None] * n
        for i in range(n):
            if owner[i] >= 0:
                out[i] = getter(units["governorates"][gcodes[owner[i]]])
        return out

    specs = []

    def add(spec, values):
        lens = finish(spec, values)
        if lens:
            specs.append(lens)

    # ---- People (NCSI registered population, wilayat)
    add({"id": "registered_density", "group": "people", "name": "Registered residents per km2",
         "short_name": "Residents per km2", "icon": "l-density", "emoji": "\U0001f465", "unit": "people / km2", "format": "float",
         "scale": "log", "ramp": "plum", "higher_is": "neutral", "source": "om_ncsi_yearbook",
         "description": "Omanis and expatriates registered in the wilayat at the end of 2025, per km2 of the wilayat's "
         "hexes on the map.", "note": "Per wilayat: every hex shows its wilayat."},
        wilayat_values(lambda w: w["density"]))
    add({"id": "expat_share", "group": "people", "name": "Expatriate share", "icon": "l-foreign-born", "emoji": "\U0001f30d",
         "unit": "share of registered residents", "format": "pct", "scale": "linear", "ramp": "blue", "higher_is": "neutral",
         "source": "om_ncsi_yearbook",
         "description": "Registered non-Omani residents divided by all registered residents in the wilayat, end of 2025 "
         "(NCSI).", "note": "Per wilayat."},
        wilayat_values(lambda w: w["expat_share"]))
    add({"id": "pop_growth", "group": "people", "name": "Change in registered residents 2023-2025",
         "short_name": "Change 2023-2025", "icon": "l-people", "emoji": "\U0001f4c8", "unit": "population change", "format": "pct",
         "scale": "linear", "ramp": "teal", "higher_is": "neutral", "source": "om_ncsi_yearbook",
         "description": "Registered residents at the end of 2025 divided by those at the end of 2023, minus 1 (NCSI).",
         "note": "Per wilayat."},
        wilayat_values(lambda w: w["growth"]))

    # ---- Work and services (NCSI governorate tables)
    def gtab(key, idx, fn=lambda v, g: v):
        def get(g):
            row = g.get(f"t_{key}")
            return None if not row or row[idx] is None else fn(row[idx], g)
        return get

    jobs = bulletin["job_seekers"]
    add({"id": "unemployment", "group": "work", "name": "Unemployment rate", "icon": "l-unemployment", "emoji": "\U0001f4c9",
         "unit": "share of the labour force", "format": "pct", "scale": "linear", "ramp": "rust", "higher_is": "bad",
         "source": "om_ncsi_bulletin", "vintage": bulletin["month"],
         "description": "Share of the labour force looking for work, both sexes, {month}.", "note": "Per governorate."},
        governorate_values(lambda g: jobs[g["code"]]["total"] / 100))
    add({"id": "workers_per_resident", "group": "work", "name": "Workers in registered enterprises",
         "short_name": "Workers per 100 residents", "icon": "l-wage", "emoji": "\U0001f3ed", "unit": "workers per 100 registered residents",
         "format": "float", "scale": "linear", "ramp": "gold", "higher_is": "neutral", "source": "om_ncsi_yearbook",
         "description": "Workers of the enterprises registered in the governorate in 2025, per 100 registered residents "
         "(NCSI). Workers count where the enterprise is registered, so Muscat shows more than its residents.",
         "note": "Per governorate."},
        governorate_values(gtab("enterprises", 2, lambda v, g: 100 * v / g["population"])))
    add({"id": "broadband", "group": "work", "name": "Fixed broadband subscriptions", "icon": "l-broadband", "emoji": "\U0001f4f6",
         "unit": "subscriptions per 100 residents", "format": "float", "scale": "linear", "ramp": "mako", "higher_is": "good",
         "source": "om_ncsi_yearbook",
         "description": "Fixed broadband subscriptions at the end of 2025 per 100 registered residents (NCSI).",
         "note": "Per governorate."},
        governorate_values(gtab("telecom", 0, lambda v, g: 100 * v / g["population"])))  # table 12-5 column 0: fixed broadband

    # ---- grid lenses
    for spec, values in grid_lenses(world, units):
        add(spec, values)

    order = {g["id"]: k for k, g in enumerate(GROUPS)}
    specs.sort(key=lambda s: order.get(s["group"], 99))
    used = {s["group"] for s in specs}
    vintage = "NCSI Statistical Yearbook 2026 and Monthly Statistical Bulletin; global grids as dated in the Almanac"
    write_web("lenses.json", {"vintage": vintage, "groups": [g for g in GROUPS if g["id"] in used], "lenses": specs})
    print(f"    {len(specs)} lenses")
