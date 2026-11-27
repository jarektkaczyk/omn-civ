"""Annual VIIRS night lights of Oman, 2014 to 2024 (500 m), from the Zenodo mirror of Annual VNL V2."""

from __future__ import annotations

from ..core.geo import MAP_LAT, MAP_LON
from ..core.raster import GeoTiff
from ..core.source import Source, SourceInfo

YEARS = tuple(range(2014, 2025))
BASE = "https://zenodo.org/api/records/17294744/files"


def fname(y: int) -> str:
    return f"nightlights.average_viirs.v21_m_500m_s_{y}0101_{y}1231_go_epsg4326_v20250904.tif"


class OmGeoViirs(Source):
    info = SourceInfo(
        id="om_geo_viirs",
        title="Annual VIIRS Nighttime Lights (VNL V2), 2014-2024, 500 m",
        publisher="Earth Observation Group, Colorado School of Mines (Elvidge et al. 2021); Zenodo mirror by T. Hengl, record 17294744",
        homepage="https://zenodo.org/records/17294744",
        license="CC BY 4.0 (Zenodo record). Original product: Annual VNL V2, Earth Observation Group, Payne Institute, "
        "Colorado School of Mines",
        description="Average night-time radiance of each year from the VIIRS satellite sensor, rescaled by the mirror to "
        "0-2,000. Each hex averages the 500 m cells inside its land. Lights follow settlements, roads, industry, gas "
        "flares and ports; the growth since 2014 shows where building and electrification are most recent.",
        used_for=["Night lights lens", "Night-light growth since 2014 lens", "Night lights over time"],
    )

    def fetch(self, force=False):
        for y in YEARS:
            self.download(f"{BASE}/{fname(y)}/content", fname(y), force=force, expect_binary=True)

    def process(self):
        years = {}
        head = None
        for y in YEARS:
            g = GeoTiff((self.raw_dir / fname(y)).read_bytes())
            c0, c1 = g.col_of(MAP_LON[0]), g.col_of(MAP_LON[1]) + 1
            r0, r1 = g.row_of(MAP_LAT[1]), g.row_of(MAP_LAT[0]) + 1
            rows = g.read(c0, r0, c1, r1)
            head = {"lon0": g.x0 + c0 * g.sx, "lat_top": g.y0 - r0 * g.sy, "step": g.sx, "cols": c1 - c0, "rows_n": r1 - r0}
            years[str(y)] = [[None if v is None else int(v) for v in row] for row in rows]
            print(f"    {y}: read {head['cols']}x{head['rows_n']} (dtype {g.code}, compression {g.compression}, nodata {g.nodata})")
        return {"vintage": "Annual VNL V2, 2014-2024 (500 m)", "_files": [fname(y) for y in YEARS], **head, "years": years}
