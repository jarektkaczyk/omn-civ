"""states.json (the 11 governorates), nation.json (the Sultanate) and counties.json (the 63 wilayats).

Slots keep the names of the engine contracts: `states` are governorates, `counties` are wilayats.

Two NCSI releases, each the newest for its level:
* governorates and the Sultanate: the Monthly Statistical Bulletin (`om_ncsi_bulletin`), registered population and job
  seekers rate at the end of the last month;
* wilayats: the Statistical Yearbook (`om_ncsi_yearbook`), registered population at the end of the last year. The
  wilayats of a governorate add up to its yearbook total, which the bulletin repeats as "end of last year".
Growth runs from the end of 2023 (yearbook) to the date of each figure. `pop_date` is "YYYY-MM" (end of that month)
or "YYYY" (end of that year). `nation.wilayat_base` is the Sultanate at the wilayat date, for wilayat comparisons.
"""

from __future__ import annotations

from ..core.store import load_interim, write_web
from ..sources._om_units import GOVERNORATES, wilayat_codes

REQUIRES = ["_world", "_units", "om_ncsi_yearbook", "om_ncsi_bulletin"]
PRODUCES = ["states.json", "nation.json", "counties.json"]

SEATS = {"01": "Muscat", "02": "Salalah", "03": "Khasab", "04": "Al Buraymi", "05": "Nizwa", "06": "Sohar",
         "07": "Ar Rustaq", "08": "Sur", "09": "Ibra", "10": "Ibri", "11": "Haima"}
PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"]
WILAYAT_YEAR = "2025"  # the year-end of the yearbook's wilayat table (2-7)
BASE_YEAR = "2023"  # growth is measured from the end of this year


def latest_governorates(units: dict, bulletin: dict) -> dict:
    """{code: figures} of the 11 governorates at the bulletin month. The bulletin's end-of-last-year column must equal
    the yearbook's wilayat sums, or the two releases do not describe the same register."""
    month = bulletin["month"]
    out = {}
    for code, *_ in GOVERNORATES:
        g, b = units["governorates"][code], bulletin["population"][code]
        if b["end_of_last_year"] != g["pop_series"][WILAYAT_YEAR]:
            raise ValueError(f"governorate {code}: bulletin end of {WILAYAT_YEAR} {b['end_of_last_year']:,} differs from the "
                             f"yearbook wilayat sum {g['pop_series'][WILAYAT_YEAR]:,}")
        series = {**g["pop_series"], month: b["population"]}
        js = bulletin["job_seekers"][code]
        yb_rate = (g.get("t_unemployment") or [None])[0]
        if yb_rate is not None and abs(js["last_year"] - yb_rate) > 0.05:
            raise ValueError(f"governorate {code}: bulletin job seekers rate of {WILAYAT_YEAR} {js['last_year']} differs from the "
                             f"yearbook unemployment rate {yb_rate}")
        out[code] = {
            "population": b["population"], "omani": b["omani"], "expatriate": b["expatriate"],
            "expat_share": b["expatriate"] / b["population"], "pop_date": month, "pop_series": series,
            "growth": b["population"] / series[BASE_YEAR] - 1, "growth_years": [int(BASE_YEAR), int(month[:4])], "growth_to": month,
            "density": round(b["population"] / g["area_km2"], 1) if g.get("area_km2") else None,
            "unemployment": round(js["total"] / 100, 4), "unemployment_date": month,
        }
    return out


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

    bulletin = load_interim("om_ncsi_bulletin")
    month = bulletin["month"]
    latest = latest_governorates(units, bulletin)
    pop_rank = {c: r for r, c in enumerate(sorted(latest, key=lambda c: -latest[c]["population"]), 1)}
    growth_rank = {c: r for r, c in enumerate(sorted(latest, key=lambda c: -latest[c]["growth"]), 1)}
    states = []
    for k, (code, abbr, en, ar, osm) in enumerate(GOVERNORATES):
        g = units["governorates"][code]
        cells = [i for i, o in enumerate(owner) if o == k]
        land = None
        have = [i for i in cells if cover[i] > 0]
        if have:
            land = {key: round(sum(pct[key][i] for i in have) / len(have) / 100, 3) for key in PCT_KEYS}
        ent = g.get("t_enterprises")
        lt = latest[code]
        states.append({
            "fips": code, "abbr": abbr, "name": en, "name_ar": ar,
            "capitals": [{"gmina": seat_code[code], "name": wil_name[seat_code[code]], "role": "seat"}],
            "population": lt["population"], "omani": lt["omani"], "expatriate": lt["expatriate"],
            "expat_share": round(lt["expat_share"], 4), "pop_date": lt["pop_date"],
            "employed": ent[3] if ent else None, "employed_date": WILAYAT_YEAR if ent else None,
            "yields": {}, "jobs": {}, "wage": None,
            "unemployment": lt["unemployment"], "unemployment_date": lt["unemployment_date"], "gdp": None,
            "growth": round(lt["growth"], 4), "growth_years": lt["growth_years"], "growth_to": lt["growth_to"],
            "pop_series": lt["pop_series"],
            "area_km2": g["area_km2"], "density": lt["density"],
            "ranks": {"population": pop_rank[code], "growth": growth_rank[code]},
            "land": land, "energy": None, "cells": len(cells),
        })
    write_web("states.json", states)

    sul = units["sultanate"]
    ent_total = yb["governorate_tables"].get("enterprises", {}).get("total")
    bt = bulletin["population"]["total"]
    if bt["end_of_last_year"] != sul["population"]:
        raise ValueError(f"bulletin end of {WILAYAT_YEAR} {bt['end_of_last_year']:,} differs from yearbook table 2-7 {sul['population']:,}")
    wil_series = {y: sum(g["pop_series"][y] for g in units["governorates"].values()) for y in ("2023", "2024", "2025")}
    series = {**wil_series, month: bt["population"]}
    write_web("nation.json", {
        "vintage": f"NCSI registered population at the end of {month} ({bulletin['title']}); wilayats at the end of "
        f"{WILAYAT_YEAR} (Statistical Yearbook 2026)",
        "year": int(month[:4]), "population_date": month, "gdp_vintage": None,
        "years": {"population": month, "wilayats": int(WILAYAT_YEAR), "workers": int(WILAYAT_YEAR), "unemployment": month},
        "nation": {
            "population": bt["population"], "omani": bt["omani"], "expatriate": bt["expatriate"],
            "expat_share": round(bt["expatriate"] / bt["population"], 4), "pop_date": month,
            "employed": ent_total[3] if ent_total else None, "employed_date": WILAYAT_YEAR if ent_total else None,
            "yields": {}, "jobs": {}, "wage": None,
            "unemployment": round(bulletin["job_seekers"]["total"]["total"] / 100, 4), "unemployment_date": month, "gdp": None,
            "growth": round(bt["population"] / series[BASE_YEAR] - 1, 4), "growth_years": [int(BASE_YEAR), int(month[:4])], "growth_to": month,
            "pop_series": series, "area_km2": sul["area_km2"],
            # The Sultanate at the date of the wilayat figures: banners and wilayat lenses compare with this.
            "wilayat_base": {
                "population": sul["population"], "omani": sul["omani"], "expatriate": sul["expatriate"],
                "expat_share": round(sul["expatriate"] / sul["population"], 4), "pop_date": WILAYAT_YEAR,
                "growth": round(wil_series[WILAYAT_YEAR] / wil_series[BASE_YEAR] - 1, 4),
                "growth_years": [int(BASE_YEAR), int(WILAYAT_YEAR)],
            },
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
