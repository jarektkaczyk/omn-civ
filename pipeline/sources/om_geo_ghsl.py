"""GHSL built-up surface (GHS-BUILT-S R2023A) of Oman for 2000, 2010 and 2020 (30 arc-second grid)."""

from __future__ import annotations

import mmap
import zipfile

from ..core.geo import MAP_LAT, MAP_LON
from ..core.raster import GeoTiff
from ..core.source import Source, SourceInfo

YEARS = (2000, 2020)
BASE = "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_BUILT_S_GLOBE_R2023A"


def name(y: int) -> str:
    return f"GHS_BUILT_S_E{y}_GLOBE_R2023A_4326_30ss_V1_0"


def url(y: int) -> str:
    return f"{BASE}/GHS_BUILT_S_E{y}_GLOBE_R2023A_4326_30ss/V1-0/{name(y)}.zip"


class OmGeoGhsl(Source):
    info = SourceInfo(
        id="om_geo_ghsl",
        title="GHSL built-up surface R2023A, epochs 2000 and 2020 (30 arc-second)",
        publisher="European Commission, Joint Research Centre (GHSL)",
        homepage="https://ghsl.jrc.ec.europa.eu/ghs_buS2023.php",
        license="CC BY 4.0. European Commission, Joint Research Centre (JRC): GHS-BUILT-S R2023A, "
        "doi:10.2905/9F06F36F-4B11-47EC-ABB0-4F8B7B1D72EA",
        description="Built-up surface in square metres per 30 arc-second cell (about 0.8 km2), derived from Landsat and "
        "Sentinel-2 imagery. Each hex adds up the cells whose centres fall inside it; the share of the hex's land and "
        "the growth since 2000 follow.",
        used_for=["Built-up share lens", "Built-up growth 2000-2020 lens", "Built-up land 2000 and 2020"],
    )

    def _tif(self, y):
        return self.raw_dir / "extracted" / f"{name(y)}.tif"

    def fetch(self, force=False):
        for y in YEARS:
            z = self.download(url(y), f"{name(y)}.zip", force=force, expect_binary=True)
            if not self._tif(y).exists() or force:
                self._tif(y).parent.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(z) as zf:
                    zf.extract(f"{name(y)}.tif", self._tif(y).parent)

    def process(self):
        years = {}
        head = None
        for y in YEARS:
            with open(self._tif(y), "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                g = GeoTiff(mm)
                c0, c1 = g.col_of(MAP_LON[0]), g.col_of(MAP_LON[1]) + 1
                r0, r1 = g.row_of(MAP_LAT[1]), g.row_of(MAP_LAT[0]) + 1
                rows = g.read(c0, r0, c1, r1)
                head = {"lon0": g.x0 + c0 * g.sx, "lat_top": g.y0 - r0 * g.sy, "step": g.sx, "cols": c1 - c0, "rows_n": r1 - r0}
            years[str(y)] = [[None if v is None else int(v) for v in row] for row in rows]
            tot = sum(v for row in years[str(y)] for v in row if v)
            print(f"    {y}: {tot / 1e6:,.0f} km2 built-up in the window (incl. neighbours)")
        return {"vintage": "GHS-BUILT-S R2023A, epochs 2000 and 2020", "_files": [f"{name(y)}.zip" for y in YEARS],
                **head, "years": years}
