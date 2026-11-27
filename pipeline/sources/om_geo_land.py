"""OpenStreetMap land polygons (osmdata.openstreetmap.de, split, EPSG:4326): the coast as it is mapped today.

The file is the world's land derived from the OpenStreetMap coastline, cut into small polygons. Only the polygons that
touch the map window are kept. The world builder uses them as the land mask (a hex sample is land only inside one),
and draws reclaimed land, small islands and inlets that are narrower than a hex as outlines over the hexes.
"""

from __future__ import annotations

import mmap
import struct
import zipfile

from ..core.geo import MAP_LAT, MAP_LON
from ..core.source import Source, SourceInfo

URL = "https://osmdata.openstreetmap.de/download/land-polygons-split-4326.zip"
FILE = "land-polygons-split-4326.zip"
MEMBER = "land-polygons-split-4326/land_polygons.shp"
PAD = 0.3  # degrees around the window


class OmGeoLand(Source):
    info = SourceInfo(
        id="om_geo_land",
        title="OpenStreetMap land polygons (split, WGS84)",
        publisher="OpenStreetMap contributors; processed by Jochen Topf and FOSSGIS (osmdata.openstreetmap.de)",
        homepage="https://osmdata.openstreetmap.de/data/land-polygons.html",
        license="Open Database Licence (ODbL) 1.0. (c) OpenStreetMap contributors",
        description="Land of the world as a set of polygons built from the OpenStreetMap coastline. It decides where the "
        "land stops and the sea starts on the map: every hex sample must lie on land, and reclaimed land, small islands "
        "and inlets narrower than a hex are drawn from the same polygons as outlines.",
        used_for=["Land mask and coast", "Islands and reclaimed land", "Inlets and khors"],
    )

    def fetch(self, force=False):
        z = self.download(URL, FILE, force=force, expect_binary=True)
        out = self.raw_dir / "extracted"
        if force or not (out / MEMBER).exists():
            with zipfile.ZipFile(z) as zf:
                zf.extract(MEMBER, out)

    def process(self):
        path = self.raw_dir / "extracted" / MEMBER
        x0, y0, x1, y1 = MAP_LON[0] - PAD, MAP_LAT[0] - PAD, MAP_LON[1] + PAD, MAP_LAT[1] + PAD
        polys = []
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            pos, n = 100, len(mm)
            total = 0
            while pos + 8 <= n:
                clen = struct.unpack(">i", mm[pos + 4:pos + 8])[0]
                body0 = pos + 8
                pos = body0 + 2 * clen
                total += 1
                if struct.unpack("<i", mm[body0:body0 + 4])[0] != 5:
                    continue
                bx0, by0, bx1, by1 = struct.unpack("<4d", mm[body0 + 4:body0 + 36])
                if bx1 < x0 or bx0 > x1 or by1 < y0 or by0 > y1:
                    continue
                nparts, npts = struct.unpack("<ii", mm[body0 + 36:body0 + 44])
                starts = list(struct.unpack(f"<{nparts}i", mm[body0 + 44:body0 + 44 + 4 * nparts])) + [npts]
                p0 = body0 + 44 + 4 * nparts
                coords = struct.unpack(f"<{2 * npts}d", mm[p0:p0 + 16 * npts])
                polys.append([[[round(coords[2 * k], 6), round(coords[2 * k + 1], 6)] for k in range(starts[j], starts[j + 1])]
                              for j in range(nparts)])
        print(f"    {total} polygons scanned; {len(polys)} polygons in the window")
        return {"vintage": "OpenStreetMap land polygons, file of 2026-11-27", "_files": [FILE], "polygons": polys}
