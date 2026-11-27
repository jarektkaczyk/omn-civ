"""WorldPop population grids of Oman for 2000, 2010 and 2020 (1 km, UN-adjusted)."""

from __future__ import annotations

from ..core.geo import MAP_LAT, MAP_LON
from ..core.raster import GeoTiff
from ..core.source import Source, SourceInfo

YEARS = (2000, 2010, 2020)
BASE = "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj"


def url(y: int) -> str:
    return f"{BASE}/{y}/OMN/omn_ppp_{y}_1km_Aggregated_UNadj.tif"


def rel(y: int) -> str:
    return f"omn_ppp_{y}_1km_Aggregated_UNadj.tif"


class OmGeoWorldPop(Source):
    info = SourceInfo(
        id="om_geo_worldpop",
        title="WorldPop gridded population, Oman 2000, 2010 and 2020 (1 km, UN-adjusted)",
        publisher="WorldPop, University of Southampton",
        homepage="https://www.worldpop.org/",
        license="Creative Commons Attribution 4.0 (CC BY 4.0). WorldPop (www.worldpop.org), University of Southampton",
        description="People per 1 km grid cell, estimated from census counts and satellite-derived settlement layers, "
        "adjusted to the United Nations population totals. Each hex adds up the cells whose centres fall inside it. The "
        "2020 grid is a model of the year 2020, not a count; it covers residents of all nationalities.",
        used_for=["Population density lens", "Population change 2000-2020 lens", "Population over time"],
    )

    def fetch(self, force=False):
        for y in YEARS:
            self.download(url(y), rel(y), force=force, expect_binary=True)

    def process(self):
        years = {}
        head = None
        for y in YEARS:
            g = GeoTiff((self.raw_dir / rel(y)).read_bytes())
            c0, c1 = g.col_of(MAP_LON[0]), g.col_of(MAP_LON[1]) + 1
            r0, r1 = g.row_of(MAP_LAT[1]), g.row_of(MAP_LAT[0]) + 1
            c0, r0, c1, r1 = max(c0, 0), max(r0, 0), min(c1, g.width), min(r1, g.height)
            rows = g.read(c0, r0, c1, r1)
            head = {"lon0": g.x0 + c0 * g.sx, "lat_top": g.y0 - r0 * g.sy, "step": g.sx, "cols": c1 - c0, "rows_n": r1 - r0}
            years[str(y)] = [[None if v is None else round(v, 2) for v in row] for row in rows]
            tot = sum(v for row in years[str(y)] for v in row if v)
            print(f"    {y}: {tot:,.0f} people in the window")
        return {"vintage": "WorldPop 2000, 2010 and 2020 (1 km, UN-adjusted)", "_files": [rel(y) for y in YEARS], **head, "years": years}
