"""wonders.json: heritage and landmark sites chosen by published rules.

* every UNESCO World Heritage property in Oman (Wikidata, items with a UNESCO ID),
* the forts and castles that have articles in at least 5 Wikipedia languages (Wikidata sitelinks),
* the Sultan Qaboos Grand Mosque, shown as a quiet marker of a place of worship,
* nature reserves that OpenStreetMap maps with an outline of 50 km2 or more.
"""

from __future__ import annotations

import math
import re

from ..core.store import load_interim, write_web
from .infrastructure import Locator, optional_items

REQUIRES = ["_world", "om_osm", "om_wikidata", "om_geo_ne"]
PRODUCES = ["wonders.json"]

RULES = [
    {"id": "unesco_property", "kind": "unesco", "text": "Every UNESCO World Heritage property in Oman, a serial property by its named components. "
     "The Arabian Oryx Sanctuary (removed from the list in 2007) is not included."},
    {"id": "fort", "kind": "landmark", "text": "Forts and castles with articles in at least 5 Wikipedia languages."},
    {"id": "mosque", "kind": "sacred", "text": "The Sultan Qaboos Grand Mosque, the country's national mosque."},
    {"id": "nature_reserve", "kind": "natural", "text": "Nature reserves mapped in OpenStreetMap with an outline of 50 km2 or more."},
]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def build() -> None:
    world = load_interim("_world")
    osm = load_interim("om_osm")
    wd = optional_items()
    loc = Locator(world)
    out = []
    seen = []

    def add(id_, name, kind, rule, lon, lat, metrics, ref, name_ar=None, component=None, rank=None, reach=10.0):
        pos = loc.locate(lon, lat, reach)
        if pos is None:
            return
        if any(math.dist((lon, lat), s) < 0.04 for s in seen):
            return
        seen.append((lon, lat))
        out.append({"id": id_, "name": name, "short": name, "name_ar": name_ar, "kind": kind, "rule": rule, "rank": rank,
                    "curated": False, "metrics": metrics, "ref": ref, "component": component, "component_id": None,
                    "cells": None, "county": pos["gmina"], "cbsa": None, **{k: pos[k] for k in ("x", "y", "cell", "state")}})

    whs = [it for it in wd.get("whs", []) if it.get("whc") != "654"]
    parents = {it["whc"].split("-")[0] for it in whs if "-" in (it.get("whc") or "")}
    for it in sorted(whs, key=lambda r: r["name"]):
        whc = it.get("whc")
        if whc in parents:
            continue  # a serial property is shown by its components
        add(f"whc_{whc or it['qid']}", it["name"], "unesco", "unesco_property", it["lon"], it["lat"],
            {"inscribed": None, "category": None}, f"https://whc.unesco.org/en/list/{whc}" if whc else f"https://www.wikidata.org/wiki/{it['qid']}",
            it.get("name_ar"), reach=4.0)
    forts = sorted([it for k in ("castle", "fort") for it in wd.get(k, []) if it.get("sitelinks", 0) >= 5], key=lambda r: -r.get("sitelinks", 0))
    for k, it in enumerate(forts, 1):
        add(f"fort_{it['qid']}", it["name"], "landmark", "fort", it["lon"], it["lat"], {"sitelinks": it.get("sitelinks")},
            f"https://www.wikidata.org/wiki/{it['qid']}", it.get("name_ar"), rank=k)
    for rec in osm["nodes"] + osm["ways"]:
        t = rec["tags"]
        if rec["layer"] == "heritage" and "grand mosque" in (t.get("name:en", "") or "").lower() and "sultan qaboos" in t.get("name:en", "").lower():
            lon, lat = rec.get("centroid") or (rec["lon"], rec["lat"])
            add("mosque_sultan_qaboos", t["name:en"], "sacred", "mosque", lon, lat, {}, "https://www.openstreetmap.org/", t.get("name:ar") or t.get("name"))
    reserves = []
    for rec in osm["relations"] + osm["ways"]:
        t = rec["tags"]
        if rec["layer"] == "protected" and t.get("name") and rec.get("area_km2", 0) >= 50 and "centroid" in rec:
            reserves.append(rec)
    for rec in sorted(reserves, key=lambda r: -r["area_km2"])[:8]:
        t = rec["tags"]
        add(f"reserve_{rec['id']}", t.get("name:en") or t.get("name"), "natural", "nature_reserve", rec["centroid"][0], rec["centroid"][1],
            {"area_km2": rec["area_km2"]}, f"https://www.openstreetmap.org/{'relation' if 'rings' in rec else 'way'}/{rec['id']}",
            t.get("name:ar") or t.get("name"))
    write_web("wonders.json", {
        "version": 1,
        "vintage": {"heritage": "Wikidata and OpenStreetMap, 2026-11-27"},
        "sources": ["om_wikidata", "om_osm"],
        "rules": RULES,
        "national": {"unesco_properties": sum(1 for w in out if w["kind"] == "unesco")},
        "wonders": out,
    })
    print(f"    {len(out)} sites: " + ", ".join(f"{k} {sum(1 for w in out if w['kind'] == k)}" for k in ("unesco", "landmark", "sacred", "natural")))
