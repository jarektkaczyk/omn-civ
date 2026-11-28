"""WorldPop Global2 R2025A population grids of Oman for 2015, 2020 and 2025 (1 km, UN-adjusted, constrained).

Global2 (release R2025A, 2015 to 2030) replaces the older Global 2000-2020 series: it is the newest WorldPop release,
and 2025 is its newest year that is not a projection beyond the current year. The two series use different methods,
so the map does not mix them.
"""

from __future__ import annotations

from ..core.geo import MAP_LAT, MAP_LON
from ..core.raster import GeoTiff
from ..core.source import Source, SourceInfo

YEARS = (2015, 2020, 2025)
BASE = "https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A"


def url(y: int) -> str:
    return f"{BASE}/{y}/OMN/v1/1km_ua/constrained/{rel(y)}"


def rel(y: int) -> str:
    return f"omn_pop_{y}_CN_1km_R2025A_UA_v1.tif"


class OmGeoWorldPop(Source):
    info = SourceInfo(
        id="om_geo_worldpop",
        title="WorldPop Global2 R2025A gridded population, Oman 2015, 2020 and 2025 (1 km, UN-adjusted)",
        publisher="WorldPop, University of Southampton",
        homepage="https://www.worldpop.org/",
        license="Creative Commons Attribution 4.0 (CC BY 4.0). WorldPop (www.worldpop.org), University of Southampton",
        description="People per 1 km grid cell, estimated from census counts and satellite-derived building layers, "
        "constrained to cells with buildings and adjusted to the United Nations population totals. Each hex adds up "
        "the cells whose centres fall inside it. Each grid is a model of its year, not a count; it covers residents "
        "of all nationalities.",
        used_for=["Population density lens", "Population change 2015-2025 lens", "Population over time"],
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
        return {"vintage": "WorldPop Global2 R2025A v1, 2015, 2020 and 2025 (1 km, UN-adjusted, constrained)", "_files": [rel(y) for y in YEARS], **head, "years": years}
