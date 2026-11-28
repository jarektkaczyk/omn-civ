"""Oman's oil and gas fields, refineries and LNG plant (resources.json).

Power plants are not here: they come from the energy module (build/energy.py, energy.json). Oil and gas
fields are clusters of OpenStreetMap well nodes that share a field name, plus the mapped field outlines. Output
figures are not published for fields and stay null.
"""

from __future__ import annotations

import re
from collections import defaultdict

from ..core.store import load_interim, write_web
from .infrastructure import Locator

REQUIRES = ["_world", "om_osm", "om_geo_ne"]
PRODUCES = ["resources.json"]


def _type(id_, name, icon, emoji, color, unit, description, source):
    return {"id": id_, "name": name, "category": "energy", "icon": icon, "emoji": emoji, "color": color, "unit": unit,
            "description": description, "source": source}


TYPES = [
    _type("oil_field", "Oil field", "r-oil", "O", "#594a3a", "wells",
          "Oil and gas fields named in OpenStreetMap, shown with the number of wells mapped there. Field output is "
          "not published in open data and stays unknown.", "om_osm"),
    _type("refinery", "Oil refinery", "r-oil", "R", "#806747", "sites", "Refineries.", "om_osm"),
    _type("lng", "LNG plant", "r-gas", "L", "#2f5a7a", "sites", "The Qalhat liquefied natural gas plant.", "om_osm"),
]

RULES = {
    "oil_gas": "Rule: wells (man_made=petroleum_well) are grouped by the field name before the well number; a group of "
               "5 or more wells becomes one marker placed at the mean of its wells. Field outlines tagged industrial=oil "
               "with a name are added.",
}


def build() -> None:
    world = load_interim("_world")
    osm = load_interim("om_osm")
    loc = Locator(world)
    items = []

    def add(id_, type_, name, value, status, operator, detail, ref, lon, lat, year=None, status_label="Operating"):
        pos = loc.locate(lon, lat, 12.0)
        if pos is None:
            return
        items.append({"id": id_, "type": type_, "name": name, "value": value, "status": status, "operator": operator,
                      "detail": detail, "year": year, "status_label": status_label, "status_note": None,
                      "ref": ref, **pos})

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
        "vintage": {"oil_gas": "OpenStreetMap extract 2026-11-27"},
        "sources": ["om_osm"],
        "types": TYPES, "items": items,
        "summary": {"note": "Totals cover the mapped sites only.",
                    "national": national, "states": states},
        "rules": RULES,
    })
    print(f"    {len(items)} items: " + ", ".join(f"{k} {v['count']}" for k, v in national.items()))
