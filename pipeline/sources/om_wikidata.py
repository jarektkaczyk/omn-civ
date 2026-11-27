"""Wikidata items inside the Oman map window: ports, power stations, refineries, oil fields, airports, heritage.

One SPARQL query per class, over the bounding box of the map. Wikidata items are CC0. The builders keep only the items
that lie inside Oman and add the OpenStreetMap detail.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse

from ..core.geo import MAP_LAT, MAP_LON
from ..core.source import Source, SourceInfo

ENDPOINT = "https://query.wikidata.org/sparql"
# key -> (Wikidata class, extra optional properties). Subclasses are included.
CLASSES = {
    "port": "Q44782",
    "power": "Q159719",
    "refinery": "Q12353044",
    "oil_field": "Q1210382",
    "gas_field": "Q1500475",
    "airport": "Q1248784",
    "whs": "P757",  # any item with a UNESCO World Heritage ID (the items are not always typed as sites)
    "castle": "Q751876",
    "fort": "Q57831",
    "protected": "Q473972",
    "mine": "Q820477",
    "dam": "Q12323",
    "mosque": "Q32815",
    "lng": "Q1777840",
    "desalination": "Q1192472",
}
PROPS = {"cap": "P2109", "inception": "P571", "opened": "P1619", "pax": "P3872", "iata": "P238", "icao": "P239",
         "whc": "P757", "operator": "P137", "image": None}


def query(cls: str) -> str:
    sw, ne = f"Point({MAP_LON[0]} {MAP_LAT[0]})", f"Point({MAP_LON[1]} {MAP_LAT[1]})"
    return (
        "SELECT DISTINCT ?item ?itemLabel ?itemLabelAr ?coord ?cap ?inception ?opened ?pax ?iata ?icao ?whc ?operatorLabel ?sitelinks "
        "WHERE { SERVICE wikibase:box { ?item wdt:P625 ?coord. "
        f"bd:serviceParam wikibase:cornerSouthWest '{sw}'^^geo:wktLiteral. "
        f"bd:serviceParam wikibase:cornerNorthEast '{ne}'^^geo:wktLiteral. }} "
        + (f"?item wdt:P31/wdt:P279* wd:{cls}. " if cls != "P757" else "?item wdt:P757 ?whcAny. ") +
        
        "OPTIONAL{?item wdt:P2109 ?cap} OPTIONAL{?item wdt:P571 ?inception} OPTIONAL{?item wdt:P1619 ?opened} "
        "OPTIONAL{?item wdt:P3872 ?pax} OPTIONAL{?item wdt:P238 ?iata} OPTIONAL{?item wdt:P239 ?icao} "
        "OPTIONAL{?item wdt:P757 ?whc} OPTIONAL{?item wdt:P137 ?operator} OPTIONAL{?item wikibase:sitelinks ?sitelinks} "
        "OPTIONAL{?item rdfs:label ?itemLabelAr FILTER(LANG(?itemLabelAr)='ar')} "
        'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 2000'
    )


class OmWikidata(Source):
    info = SourceInfo(
        id="om_wikidata",
        title="Wikidata: ports, power stations, refineries, oil fields, airports and heritage sites",
        publisher="Wikimedia Foundation (Wikidata contributors)",
        homepage="https://www.wikidata.org/",
        license="CC0 1.0 (Wikidata structured data)",
        description="Names, coordinates, installed capacity, opening dates and passenger counts of sites in and around "
        "Oman, one query per class over the map's bounding box. Only items inside Oman are used.",
        used_for=["Seaports", "Power stations", "Refineries and oil fields", "Airports", "Heritage sites"],
    )

    def _file(self, key):
        return f"{key}.json"

    def fetch(self, force=False):
        # The query service allows about one request a minute for anonymous clients: wait and retry on HTTP 429.
        for key, cls in CLASSES.items():
            url = ENDPOINT + "?" + urllib.parse.urlencode({"query": query(cls), "format": "json"})
            if (self.raw_dir / self._file(key)).exists() and not force:
                continue
            for attempt in range(8):
                try:
                    self.download(url, self._file(key), force=force, headers={"Accept": "application/sparql-results+json"})
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code != 429 or attempt == 7:
                        raise
                    print("      rate limited; waiting 70 s")
                    time.sleep(70)
            time.sleep(15)

    def process(self):
        out: dict[str, dict] = {k: {} for k in CLASSES}
        files = []
        for key in CLASSES:
            if not (self.raw_dir / self._file(key)).exists():
                continue
            files.append(self._file(key))
            data = json.loads((self.raw_dir / self._file(key)).read_text())
            for b in data["results"]["bindings"]:
                label = b.get("itemLabel", {}).get("value", "")
                if re.fullmatch(r"Q\d+", label):
                    continue  # no English label
                m = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", b["coord"]["value"])
                if not m:
                    continue
                qid = b["item"]["value"].rsplit("/", 1)[1]
                rec = out[key].setdefault(qid, {"qid": qid, "name": label, "lon": float(m.group(1)), "lat": float(m.group(2))})
                for k in ("cap", "pax", "iata", "icao", "whc", "inception", "opened"):
                    if k in b and k not in rec:
                        v = b[k]["value"]
                        rec[k] = float(v) if k in ("cap", "pax") else v
                if "operatorLabel" in b:
                    rec.setdefault("operator", b["operatorLabel"]["value"])
                if "itemLabelAr" in b:
                    rec.setdefault("name_ar", b["itemLabelAr"]["value"])
                if "sitelinks" in b:
                    rec.setdefault("sitelinks", int(b["sitelinks"]["value"]))
        items = {k: sorted(v.values(), key=lambda r: r["qid"]) for k, v in out.items()}
        for k, v in items.items():
            print(f"    {k}: {len(v)} items in the window")
        return {"vintage": "Wikidata queries of 2026-11-27", "_files": files, "items": items}
