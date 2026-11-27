"""Oman's power plants, oil and gas fields, refineries and LNG plant (resources.json).

Power plants come from OpenStreetMap (`plant:output:electricity` tags) merged with Wikidata capacities. Oil and gas
fields are clusters of OpenStreetMap well nodes that share a field name, plus the mapped field outlines. Output
figures are not published for fields and stay null. Global Energy Monitor trackers need a request form and are not used.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict

from ..core.store import load_interim, write_web
from .infrastructure import Locator

def optional_items() -> dict:
    """Wikidata items by class, or {} while that source is not built (rate limits)."""
    try:
        return load_interim("om_wikidata")["items"]
    except FileNotFoundError:
        print("    ! om_wikidata is not built: Wikidata capacities and ports are left out")
        return {}


REQUIRES = ["_world", "om_osm", "om_wikidata", "om_geo_ne"]
PRODUCES = ["resources.json"]

MIN_PLANT_MW = 50


def _type(id_, name, icon, emoji, color, unit, description, source):
    return {"id": id_, "name": name, "category": "energy", "icon": icon, "emoji": emoji, "color": color, "unit": unit,
            "description": description, "source": source}


TYPES = [
    _type("gas_plant", "Gas power plant", "r-gas_plant", "G", "#c9702d", "MW",
          "Gas-fired power plants of 50 MW or more, many of them also desalinating seawater.", "om_osm"),
    _type("solar", "Solar power plant", "r-solar", "S", "#d9a527", "MW",
          "Solar plants of 15 MW or more.", "om_osm"),
    _type("onshore_wind", "Wind farm", "r-wind", "W", "#70aa78", "MW", "The Dhofar wind farm.", "om_wikidata"),
    _type("oil_field", "Oil field", "r-oil", "O", "#594a3a", "wells",
          "Oil and gas fields named in OpenStreetMap, shown with the number of wells mapped there. Field output is "
          "not published in open data and stays unknown.", "om_osm"),
    _type("refinery", "Oil refinery", "r-oil", "R", "#806747", "sites", "Refineries.", "om_osm"),
    _type("lng", "LNG plant", "r-gas", "L", "#2f5a7a", "sites", "The Qalhat liquefied natural gas plant.", "om_osm"),
]

RULES = {
    "plants": "Rule: every OpenStreetMap power plant in Oman with a stated output of 50 MW or more (solar: 15 MW or "
              "more), and the Dhofar wind farm. Wikidata gives the capacity where OpenStreetMap does not.",
    "oil_gas": "Rule: wells (man_made=petroleum_well) are grouped by the field name before the well number; a group of "
               "5 or more wells becomes one marker placed at the mean of its wells. Field outlines tagged industrial=oil "
               "with a name are added.",
}


def mw(text) -> float | None:
    if not text:
        return None
    m = re.search(r"([\d.]+)\s*(GW|MW|kW)?", str(text).replace(",", ""))
    if not m:
        return None
    v = float(m.group(1))
    unit = (m.group(2) or "MW")
    return v * 1000 if unit == "GW" else v / 1000 if unit == "kW" else v


def build() -> None:
    world = load_interim("_world")
    osm = load_interim("om_osm")
    wd = optional_items()
    loc = Locator(world)
    items = []

    def add(id_, type_, name, value, status, operator, detail, ref, lon, lat, year=None, status_label="Operating"):
        pos = loc.locate(lon, lat, 12.0)
        if pos is None:
            return
        items.append({"id": id_, "type": type_, "name": name, "value": value, "status": status, "operator": operator,
                      "detail": detail, "year": year, "status_label": status_label, "status_note": None,
                      "ref": ref, **pos})

    plants = []
    for w in osm["ways"] + osm["relations"] + osm["nodes"]:
        if w["layer"] != "power":
            continue
        t = w["tags"]
        if t.get("power") != "plant" and not t.get("plant:output:electricity"):
            continue
        lon, lat = w.get("centroid") or (w.get("lon"), w.get("lat"))
        plants.append((t.get("name:en") or t.get("name"), t.get("plant:source"), mw(t.get("plant:output:electricity")), lon, lat,
                       t.get("operator"), f"https://www.openstreetmap.org/{'way' if 'line' in w or 'ring' in w else 'node'}/{w['id']}"))
    wd_power = [(it["name"], it.get("cap"), it["lon"], it["lat"], it["qid"], it.get("operator")) for it in wd.get("power", [])]
    seen = []
    for name, src, cap, lon, lat, op, ref in plants:
        if not name:
            continue
        for wname, wcap, wlon, wlat, qid, wop in wd_power:
            if cap is None and wcap and math.dist((lon, lat), (wlon, wlat)) < 0.03:
                cap = wcap
        kind = "solar" if src == "solar" else "gas_plant" if src == "gas" else "onshore_wind" if src == "wind" else None
        floor = 15 if kind == "solar" else MIN_PLANT_MW
        if kind is None or cap is None or cap < floor:
            continue
        if any(math.dist((lon, lat), s) < 0.01 for s in seen):
            continue
        seen.append((lon, lat))
        desal = bool(re.search(r"water|desal", name, re.I))
        add(f"plant:{re.sub('[^a-z0-9]+', '-', name.lower())}", kind, name, round(cap, 1), "operating", op,
            "Gas-fired power and desalination plant" if desal else None, ref, lon, lat)
    for name, wcap, wlon, wlat, qid, wop in wd_power:
        if "wind" in name.lower() and not any(math.dist((wlon, wlat), s) < 0.05 for s in seen):
            add(f"plant:{qid}", "onshore_wind", name, wcap, "operating", wop, None, f"https://www.wikidata.org/wiki/{qid}", wlon, wlat)
            seen.append((wlon, wlat))

    # oil and gas fields from wells
    wells = defaultdict(list)
    for n in osm["nodes"]:
        if n["layer"] == "well" and n["tags"].get("name"):
            field = re.sub(r"[\s\-_]*\d+[A-Za-z]*$", "", n["tags"]["name"]).strip()
            if field:
                wells[field].append((n["lon"], n["lat"]))
    for field, pts in sorted(wells.items(), key=lambda kv: -len(kv[1])):
        if len(pts) < 5:
            continue
        lon = sum(p[0] for p in pts) / len(pts)
        lat = sum(p[1] for p in pts) / len(pts)
        add(f"field:{re.sub('[^a-z0-9]+', '-', field.lower())}", "oil_field", f"{field} field", len(pts), "operating", None,
            f"{len(pts)} wells mapped", "https://www.openstreetmap.org/", lon, lat)
    for w in osm["ways"] + osm["relations"]:
        t = w["tags"]
        if w["layer"] == "industry" and t.get("industrial") == "oil" and t.get("name") and "centroid" in w:
            nm = t.get("name:en") or t.get("name")
            if not any(i["name"].lower().startswith(nm.lower().split()[0]) and i["type"] == "oil_field" for i in items):
                add(f"field:{re.sub('[^a-z0-9]+', '-', nm.lower())}", "oil_field", nm, None, "operating", None,
                    f"{w.get('area_km2', 0):.1f} km2 outline mapped", f"https://www.openstreetmap.org/way/{w['id']}", w["centroid"][0], w["centroid"][1])
        if w["layer"] == "industry" and t.get("industrial") == "refinery" and "centroid" in w:
            add(f"refinery:{w['id']}", "refinery", t.get("name:en") or t.get("name") or "Refinery", 1, "operating", None,
                None, f"https://www.openstreetmap.org/way/{w['id']}", w["centroid"][0], w["centroid"][1])
    for n in osm["nodes"]:
        if n["tags"].get("name") == "Oman LNG":
            add("lng:oman-lng", "lng", "Oman LNG, Qalhat", 1, "operating", None, "Liquefied natural gas plant",
                f"https://www.openstreetmap.org/node/{n['id']}", n["lon"], n["lat"])
    for w in osm["ways"]:
        if w["tags"].get("name") == "Oman LNG" and "centroid" in w and not any(i["type"] == "lng" for i in items):
            add("lng:oman-lng", "lng", "Oman LNG, Qalhat", 1, "operating", None, "Liquefied natural gas plant",
                f"https://www.openstreetmap.org/way/{w['id']}", w["centroid"][0], w["centroid"][1])

    national: dict = {}
    states: dict = {}
    for it in items:
        ty = next(t for t in TYPES if t["id"] == it["type"])
        if ty["unit"] != "MW" or it["value"] is None:
            n = national.setdefault(it["type"], {"count": 0, "value": None, "unit": ty["unit"]})
            n["count"] += 1
            if it["type"] == "oil_field":
                n["value"] = (n["value"] or 0) + (it["value"] or 0)
            continue
        n = national.setdefault(it["type"], {"count": 0, "value": 0.0, "unit": "MW"})
        n["count"] += 1
        n["value"] += it["value"]
        s = states.setdefault(it["state"], {}).setdefault(it["type"], {"count": 0, "value": 0.0, "unit": "MW"})
        s["count"] += 1
        s["value"] += it["value"]
    write_web("resources.json", {
        "version": 1,
        "vintage": {"plants": "OpenStreetMap extract 2026-11-27; Wikidata 2026-11-27", "oil_gas": "OpenStreetMap extract 2026-11-27"},
        "sources": ["om_osm", "om_wikidata"],
        "types": TYPES, "items": items,
        "summary": {"note": "Totals cover the mapped sites only: they are not Oman's total generating capacity.",
                    "national": national, "states": states},
        "rules": RULES,
    })
    print(f"    {len(items)} items: " + ", ".join(f"{k} {v['count']}" for k, v in national.items()))
