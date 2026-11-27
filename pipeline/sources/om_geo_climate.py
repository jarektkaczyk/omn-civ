"""CHELSA V2.1 climatologies of Oman, 1981-2010 (30 arc-second): mean temperature, hottest-month maximum, rainfall."""

from __future__ import annotations

import array
import re
import sys
import zlib

from ..core.geo import MAP_LAT, MAP_LON
from ..core.raster import (
    TAG_COMPRESSION, TAG_HEIGHT, TAG_PIXEL_SCALE, TAG_PREDICTOR, TAG_TIEPOINT, TAG_WIDTH, ifd_int, read_ifds, tiff_header,
)
from ..core.source import Source, SourceInfo

BASE = "https://os.zhdk.cloud.switch.ch/chelsav2/GLOBAL/climatologies/1981-2010"
FILES = {
    "tmean": "bio/CHELSA_bio1_1981-2010_V.2.1.tif",
    "tmax_warmest": "bio/CHELSA_bio5_1981-2010_V.2.1.tif",
    "rain_year": "bio/CHELSA_bio12_1981-2010_V.2.1.tif",
    "pr07": "pr/CHELSA_pr_07_1981-2010_V.2.1.tif",
    "pr08": "pr/CHELSA_pr_08_1981-2010_V.2.1.tif",
    "pr09": "pr/CHELSA_pr_09_1981-2010_V.2.1.tif",
}
HEAD_BYTES = 262144
TAG_STRIP_OFFSETS, TAG_STRIP_COUNTS, TAG_GDAL_META = 273, 279, 42112


def parse_head(head: bytes) -> dict:
    endian, big, first = tiff_header(head[:16])
    ifd = read_ifds(head, 0, endian, big, first)[0]
    meta = ifd.get(TAG_GDAL_META, "")
    scale = re.search(r'role="scale">([-\d.eE+]+)<', meta)
    offset = re.search(r'role="offset">([-\d.eE+]+)<', meta)
    return {
        "width": ifd_int(ifd, TAG_WIDTH), "height": ifd_int(ifd, TAG_HEIGHT), "compression": ifd_int(ifd, TAG_COMPRESSION, 1),
        "predictor": ifd_int(ifd, TAG_PREDICTOR, 1), "offsets": ifd[TAG_STRIP_OFFSETS], "counts": ifd[TAG_STRIP_COUNTS],
        "sx": ifd[TAG_PIXEL_SCALE][0], "sy": ifd[TAG_PIXEL_SCALE][1], "x0": ifd[TAG_TIEPOINT][3], "y0": ifd[TAG_TIEPOINT][4],
        "scale": float(scale.group(1)) if scale else 1.0, "offset": float(offset.group(1)) if offset else 0.0,
    }


class OmGeoClimate(Source):
    info = SourceInfo(
        id="om_geo_climate",
        title="CHELSA V2.1 climatologies 1981-2010 (30 arc-second)",
        publisher="Swiss Federal Institute for Forest, Snow and Landscape Research (WSL), CHELSA (Karger et al. 2017)",
        homepage="https://chelsa-climate.org/",
        license="Creative Commons Attribution 4.0 (CC BY 4.0). Karger, D.N., Conrad, O., Boehner, J. et al. Climatologies at "
        "high resolution for the earth's land surface areas. Sci Data 4, 170122 (2017), doi:10.1038/sdata.2017.122",
        description="Average climate of 1981-2010 on a 1 km grid: annual mean temperature, the maximum temperature of the "
        "warmest month, annual rainfall and the rainfall of July to September (the khareef monsoon season in Dhofar). "
        "Only the rows of the map window are downloaded from the cloud-optimised files.",
        used_for=["Temperature lenses", "Rainfall lenses", "Khareef rain lens"],
    )

    def _head(self, key):
        return f"{key}.head{HEAD_BYTES}"

    def _rows_name(self, key, a, b, r0, r1):
        return f"{key}.rows{r0}-{r1}.bytes{a}-{b}"

    @staticmethod
    def _span(h, r0, r1):
        """First and last byte of the strips r0..r1-1 (the file writes strips out of row order)."""
        offs, counts = h["offsets"][r0:r1], h["counts"][r0:r1]
        return min(offs), max(o + n for o, n in zip(offs, counts)) - 1

    def _window(self, h):
        c0, c1 = max(0, int((MAP_LON[0] - h["x0"]) / h["sx"])), min(h["width"], int((MAP_LON[1] - h["x0"]) / h["sx"]) + 1)
        r0, r1 = max(0, int((h["y0"] - MAP_LAT[1]) / h["sy"])), min(h["height"], int((h["y0"] - MAP_LAT[0]) / h["sy"]) + 1)
        return c0, c1, r0, r1

    def fetch(self, force=False):
        for key, rel in FILES.items():
            url = f"{BASE}/{rel}"
            head = self.download(url, self._head(key), force=force, headers={"Range": f"bytes=0-{HEAD_BYTES - 1}"}).read_bytes()
            h = parse_head(head)
            _, _, r0, r1 = self._window(h)
            a, b = self._span(h, r0, r1)
            self.download(url, self._rows_name(key, a, b, r0, r1), force=force, headers={"Range": f"bytes={a}-{b}"})

    def process(self):
        grids, head_out = {}, None
        files = []
        for key, rel in FILES.items():
            head = (self.raw_dir / self._head(key)).read_bytes()
            h = parse_head(head)
            c0, c1, r0, r1 = self._window(h)
            a, b = self._span(h, r0, r1)
            blob = (self.raw_dir / self._rows_name(key, a, b, r0, r1)).read_bytes()
            files += [self._head(key), self._rows_name(key, a, b, r0, r1)]
            rows = []
            for r in range(r0, r1):
                o = h["offsets"][r] - a
                raw = zlib.decompress(blob[o:o + h["counts"][r]]) if h["compression"] in (8, 32946) else blob[o:o + h["counts"][r]]
                vals = array.array("H")
                vals.frombytes(raw)
                if sys.byteorder != "little":
                    vals.byteswap()
                if h["predictor"] == 2:
                    acc = 0
                    for i in range(len(vals)):
                        acc = (acc + vals[i]) & 0xFFFF
                        vals[i] = acc
                rows.append([None if v == 65535 else round(v * h["scale"] + h["offset"], 2) for v in vals[c0:c1]])
            grids[key] = rows
            head_out = {"lon0": h["x0"] + c0 * h["sx"], "lat_top": h["y0"] - r0 * h["sy"], "step": h["sx"], "cols": c1 - c0, "rows_n": r1 - r0}
        grids["rain_jul_sep"] = [[None if any(grids[k][r][c] is None for k in ("pr07", "pr08", "pr09")) else
                                  round(grids["pr07"][r][c] + grids["pr08"][r][c] + grids["pr09"][r][c], 1)
                                  for c in range(len(grids["pr07"][r]))] for r in range(len(grids["pr07"]))]
        for k in ("pr07", "pr08", "pr09"):
            del grids[k]
        return {"vintage": "CHELSA V2.1, 1981-2010", "_files": files, **head_out, "grids": grids}
