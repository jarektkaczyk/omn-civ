"""OpenStreetMap extract of Oman: borders, places, roads, rail, ports, airports, power, oil and gas, heritage.

One download (the openstreetmap.fr country extract, refreshed daily) and one processing run that reads the PBF in two
passes (ways and relations first, then the nodes they need). The interim holds only what the builders use, in lon/lat.
"""

from __future__ import annotations

import math
import re

from ..core import osmpbf
from ..core.source import Source, SourceInfo

URL = "https://download.openstreetmap.fr/extracts/asia/oman.osm.pbf"
FILE = "oman.osm.pbf"

ROAD_CLASSES = {"motorway": 1, "trunk": 2, "primary": 3, "secondary": 4}
AREA_KEYS = ("power", "industrial", "landuse", "aeroway", "harbour", "boundary", "leisure", "historic", "man_made",
             "place", "natural")


def r5(v: float) -> float:
    return round(v, 5)


def assemble_rings(ways: list[list[tuple[int, int]]]) -> list[list[int]]:
    """Join way chains (lists of node ids) into closed rings of node ids. Open leftovers are dropped."""
    chains = [list(w) for w in ways if len(w) >= 2]
    rings = []
    ends: dict[int, list[int]] = {}
    for k, c in enumerate(chains):
        ends.setdefault(c[0], []).append(k)
        ends.setdefault(c[-1], []).append(k)
    used = [False] * len(chains)
    for k in range(len(chains)):
        if used[k]:
            continue
        used[k] = True
        ring = list(chains[k])
        while ring[0] != ring[-1]:
            tail = ring[-1]
            nxt = next((j for j in ends.get(tail, []) if not used[j]), None)
            if nxt is None:
                break
            used[nxt] = True
            c = chains[nxt]
            ring += c[1:] if c[0] == tail else c[::-1][1:]
        if len(ring) >= 4 and ring[0] == ring[-1]:
            rings.append(ring)
    return rings


def ring_centroid(pts: list[tuple[float, float]]) -> tuple[float, float]:
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def ring_area_km2(pts: list[tuple[float, float]]) -> float:
    lat0 = sum(p[1] for p in pts) / len(pts)
    kx = 111.32 * math.cos(math.radians(lat0))
    s = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        s += (x0 * kx) * (y1 * 110.57) - (x1 * kx) * (y0 * 110.57)
    return abs(s) / 2


def keep_way(t: dict) -> str | None:
    """Layer name of a way worth keeping, else None."""
    if "mouj" in (t.get("name:en") or "").lower() and (t.get("leisure") == "golf_course" or t.get("natural") == "beach" or t.get("place") == "suburb"):
        return "development"
    hw = t.get("highway")
    if hw in ROAD_CLASSES:
        return "road"
    if t.get("railway") in ("rail", "construction", "proposed", "light_rail", "subway"):
        return "rail"
    if t.get("man_made") == "pipeline" and t.get("substance") in ("oil", "gas", "natural_gas", "crude_oil", "water"):
        return "pipeline"
    if t.get("power") in ("plant", "generator") and (t.get("power") == "plant" or t.get("generator:source")):
        return "power"
    if t.get("power") == "line" and t.get("voltage", "").split(";")[0].isdigit() and int(t["voltage"].split(";")[0]) >= 132000:
        return "powerline"
    if t.get("industrial") in ("oil", "refinery", "gas", "port", "oil_depot", "oil_well", "chemical", "cement") or \
            t.get("landuse") == "port" or t.get("harbour") == "yes":
        return "industry"
    nm = (t.get("name:en") or t.get("name") or "").lower()
    if t.get("landuse") == "industrial" and re.search(r"\bport\b|free ?zone|\bsez\b|special economic|duqm|sohar|salalah|raysut|qaboos", nm):
        return "industry"
    if t.get("man_made") in ("water_works", "works") and (t.get("name") or t.get("man_made") == "water_works"):
        return "works"
    if t.get("aeroway") in ("aerodrome", "runway", "heliport", "apron", "terminal", "taxiway"):
        return "aero"
    if t.get("man_made") in ("pier", "quay", "breakwater", "groyne", "dyke") and t.get("man_made") != "dyke":
        return "marine"
    if t.get("leisure") == "marina":
        return "marine"
    if t.get("boundary") == "protected_area" or t.get("leisure") == "nature_reserve":
        return "protected"
    if t.get("historic") in ("castle", "fort", "archaeological_site", "ruins", "tomb", "city_gate", "citywalls") and t.get("name"):
        return "heritage"
    if t.get("man_made") == "tower" and t.get("name") and "Fort" in t["name"]:
        return "heritage"
    if t.get("place") in ("town", "village", "city", "island", "islet") and t.get("name"):
        return "place"
    if t.get("waterway") in ("river", "stream", "wadi") and t.get("name"):
        return "wadi"
    if t.get("amenity") == "place_of_worship" and t.get("name:en", "").lower().find("grand mosque") >= 0:
        return "heritage"
    return None


def keep_node(t: dict) -> str | None:
    if t.get("place") in ("city", "town", "village", "hamlet", "suburb", "island", "islet", "locality", "neighbourhood") and t.get("name"):
        return "place"
    if t.get("aeroway") in ("aerodrome", "heliport"):
        return "aero"
    if t.get("man_made") == "petroleum_well":
        return "well"
    if t.get("power") in ("plant", "generator") and (t.get("name") or t.get("generator:source")):
        return "power"
    if t.get("harbour") == "yes" or t.get("industrial") in ("port", "oil", "refinery", "gas") or (t.get("man_made") == "works" and t.get("name")):
        return "industry"
    if t.get("man_made") == "water_works":
        return "works"
    if t.get("historic") in ("castle", "fort", "archaeological_site", "tomb", "ruins", "monument") and t.get("name"):
        return "heritage"
    if t.get("amenity") == "place_of_worship" and "grand mosque" in t.get("name:en", "").lower():
        return "heritage"
    if t.get("boundary") == "protected_area" or t.get("leisure") == "nature_reserve":
        return "protected"
    if t.get("tourism") in ("attraction", "viewpoint") and t.get("name"):
        return "heritage"
    return None


KEEP_TAGS = ("name", "name:en", "name:ar", "ref", "iata", "icao", "aeroway", "place", "population", "highway", "railway",
             "power", "plant:source", "plant:output:electricity", "plant:method", "generator:source",
             "generator:output:electricity", "operator", "industrial", "landuse", "harbour", "man_made", "substance",
             "historic", "boundary", "leisure", "protection_title", "wikidata", "wikipedia", "tourism", "start_date",
             "waterway", "intermittent", "voltage", "layer", "tunnel", "bridge", "oneway", "lanes", "surface",
             "water_works", "description", "capacity", "amenity", "admin_level", "ISO3166-2", "type", "disused",
             "construction", "proposed", "usage", "service", "electrified", "gauge", "network", "owner", "output")


def slim(t: dict) -> dict:
    return {k: v for k, v in t.items() if k in KEEP_TAGS}


class OmOsm(Source):
    info = SourceInfo(
        id="om_osm",
        title="OpenStreetMap, Oman extract",
        publisher="OpenStreetMap contributors (extract by openstreetmap.fr)",
        homepage="https://www.openstreetmap.org/copyright",
        license="Open Database Licence (ODbL) 1.0. (c) OpenStreetMap contributors",
        description="Governorate and wilayat boundaries, towns and villages, motorways and main roads, railways, "
        "seaports, airports, power plants, oil and gas fields and pipelines, desalination works, protected areas and "
        "heritage sites, read from the daily country extract of the OpenStreetMap database.",
        used_for=["Governorate and wilayat outlines", "Towns", "Roads and railways", "Ports and airports",
                  "Power plants and oil and gas sites", "Desalination works", "Protected areas", "Heritage sites"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / FILE
        ways: dict[int, dict] = {}
        rels: dict[int, dict] = {}
        admin_ways: set[int] = set()
        rel_way_ids: set[int] = set()
        for kind, e in osmpbf.read(path, "wr"):
            t = e["tags"]
            if kind == "r":
                lvl = t.get("admin_level")
                is_admin = t.get("boundary") == "administrative" and (
                    (lvl == "4" and t.get("ISO3166-2", "").startswith("OM-")) or
                    (lvl == "6" and (t.get("name", "").startswith("\u0648\u0644\u0627\u064a\u0629") or t.get("name:ar", "").startswith("\u0648\u0644\u0627\u064a\u0629"))) or
                    (lvl == "2" and t.get("name") == "\u0639\u0645\u0627\u0646"))
                layer = "admin" if is_admin else keep_way(t) if t.get("type") in ("multipolygon", "boundary", "site") else None
                if layer in ("power", "industry", "aero", "protected", "heritage", "works", "place", "marine", "development") and (t.get("name") or layer == "aero") or is_admin:
                    rels[e["id"]] = {"layer": layer, "tags": slim(t), "members": [m for m in e["members"] if m[0] == "w"]}
                    for _, ref, role in rels[e["id"]]["members"]:
                        rel_way_ids.add(ref)
            else:
                layer = keep_way(t)
                if layer:
                    ways[e["id"]] = {"layer": layer, "tags": slim(t), "refs": e["refs"]}
        # Member ways of kept relations (admin outlines, plant and protected-area outlines) are needed as geometry.
        member_refs: dict[int, list[int]] = {}
        for kind, e in osmpbf.read(path, "w"):
            if e["id"] in rel_way_ids:
                member_refs[e["id"]] = e["refs"]
        need = set()
        for w in ways.values():
            need.update(w["refs"])
        for refs in member_refs.values():
            need.update(refs)
        coords: dict[int, tuple[float, float]] = {}
        nodes = []
        for kind, e in osmpbf.read(path, "n"):
            if e["id"] in need:
                coords[e["id"]] = (r5(e["lon"]), r5(e["lat"]))
            if e["tags"]:
                layer = keep_node(e["tags"])
                if layer:
                    nodes.append({"layer": layer, "lon": r5(e["lon"]), "lat": r5(e["lat"]), "tags": slim(e["tags"]), "id": e["id"]})

        def pts(refs):
            return [coords[r] for r in refs if r in coords]

        out_ways = []
        for wid, w in ways.items():
            p = pts(w["refs"])
            if len(p) < 2:
                continue
            closed = w["refs"][0] == w["refs"][-1] and len(p) >= 4
            rec = {"id": wid, "layer": w["layer"], "tags": w["tags"]}
            if w["layer"] in ("road", "rail", "pipeline", "powerline", "wadi", "marine") or not closed or w["tags"].get("aeroway") in ("runway", "taxiway"):
                rec["line"] = [list(q) for q in p]
            if closed:
                rec["ring"] = [list(q) for q in p]
                rec["centroid"] = [r5(v) for v in ring_centroid(p[:-1])]
                rec["area_km2"] = round(ring_area_km2(p[:-1]), 3)
            if w["layer"] in ("place",) and "centroid" not in rec:
                rec["centroid"] = [r5(v) for v in ring_centroid(p)]
            out_ways.append(rec)
        out_rels = []
        for rid, r in rels.items():
            chains = [member_refs[ref] for _, ref, role in r["members"] if ref in member_refs and role in ("outer", "", "inner") and role != "inner"]
            rings = assemble_rings(chains)
            rpts = [[list(coords[n]) for n in ring if n in coords] for ring in rings]
            rpts = [q for q in rpts if len(q) >= 4]
            if not rpts:
                continue
            allp = [tuple(q) for ring in rpts for q in ring]
            big = max(rpts, key=len)
            rec = {"id": rid, "layer": r["layer"], "tags": r["tags"], "rings": rpts,
                   "centroid": [r5(v) for v in ring_centroid([tuple(q) for q in big[:-1]])],
                   "area_km2": round(sum(ring_area_km2([tuple(q) for q in ring[:-1]]) for ring in rpts), 3)}
            if r["layer"] != "admin" and r["layer"] != "protected":
                rec.pop("rings")
                rec["ring"] = big
            out_rels.append(rec)
        return {
            "vintage": "OpenStreetMap extract of 2026-11-27",
            "_files": [FILE],
            "ways": out_ways,
            "relations": out_rels,
            "nodes": nodes,
        }
