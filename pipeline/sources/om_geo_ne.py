"""Natural Earth 1:10m country outlines around Oman: the neighbours drawn under fog."""

from ..core.geo import MAP_LAT, MAP_LON, bbox_intersects, geojson_rings, load_geojson
from ..core.source import Source, SourceInfo

TAG = "v5.1.2"  # pinned release, so the content (and sha256) cannot change under the same URL
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{TAG}/geojson"
PAD = 1.5  # degrees around the map window, so outlines that cross its edge are kept whole
BBOX = (MAP_LON[0] - PAD, MAP_LAT[0] - PAD, MAP_LON[1] + PAD, MAP_LAT[1] + PAD)
FILE = "ne_10m_admin_0_countries"


class OmGeoNe(Source):
    info = SourceInfo(
        id="om_geo_ne",
        title="Natural Earth 1:10m country outlines",
        publisher="Natural Earth",
        homepage="https://www.naturalearthdata.com/",
        license="Public domain",
        description="Outlines of the countries around Oman (Saudi Arabia, the United Arab Emirates, Yemen, Iran), "
        f"shown under fog. Pinned to the natural-earth-vector release {TAG}. Oman's own borders and coast come from "
        "OpenStreetMap, not from this file.",
        used_for=["Neighbouring countries"],
    )

    def _path(self):
        return f"{TAG}/{FILE}.geojson"

    def fetch(self, force=False):
        self.download(f"{BASE}/{FILE}.geojson", self._path(), force=force)

    def process(self):
        countries = []
        for f in load_geojson(self.raw_dir / self._path()):
            p = f["properties"]
            if p.get("ADM0_A3") == "OMN":
                continue
            rings = [r for r in geojson_rings(f["geometry"]) if bbox_intersects(r, BBOX)]
            if rings:
                countries.append({"iso": p.get("ADM0_A3"), "name": p.get("ADMIN"), "rings": rings})
        print(f"    {len(countries)} countries in the window")
        return {"vintage": f"Natural Earth {TAG}", "_files": [self._path()], "countries": countries}
