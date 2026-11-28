"""The capital banner: one city for the five wilayats of Greater Muscat (pipeline/build/cities.py capital_city)."""

import unittest

from pipeline.build.cities import CAPITAL_SEAT, CAPITAL_WILAYATS, capital_city
from pipeline.core.hexgrid import HexGrid


class FlatProjection:
    """lon/lat are map km already (tests only)."""

    def __call__(self, lon, lat):
        return lon, lat

    def inverse(self, x, y):
        return x, y


def wilayat(code, pop, omani, series):
    return {"code": code, "governorate": "01", "name": f"W{code}", "name_ar": "\u0648\u0644\u0627\u064a\u0629 X",
            "population": pop, "omani": omani, "expatriate": pop - omani, "pop_series": series}


class CapitalCityTest(unittest.TestCase):
    def setUp(self):
        # A row of 6 land hexes (cols 0-5, row 1) in the five wilayats, built up except col 5; col 4 is water.
        self.grid = HexGrid(5.0, 6, 3)
        n = self.grid.size
        self.row = [self.grid.index(c, 1) for c in range(6)]
        owner = [-1] * n
        water = [0] * n
        for i in self.row:
            owner[i] = 0
        water[self.row[4]] = 1
        self.world = {"owner": owner, "water": water}
        self.cell_wil = {code: [self.row[k]] for k, code in enumerate(CAPITAL_WILAYATS)}
        self.cell_wil[CAPITAL_WILAYATS[0]].append(self.row[5])
        hex_m2 = 64.95e6
        built = [0.0] * n
        pop = [0.0] * n
        for k, i in enumerate(self.row[:5]):
            built[i] = 0.2 * hex_m2
            pop[i] = 1000.0 * (k + 1)
        built[self.row[5]] = 0.01 * hex_m2
        self.grids = {"hex_km2": 64.95, "built_2020": built, "pop_2020": pop}
        self.units = {"wilayats": {code: wilayat(code, 100 * (k + 1), 10 * (k + 1), {"2023": 50 * (k + 1), "2025": 100 * (k + 1)})
                                   for k, code in enumerate(CAPITAL_WILAYATS)}}
        x, y = self.grid.center(*self.grid.col_row(self.row[2]))
        self.osm = {"nodes": [{"layer": "place", "lon": x, "lat": y, "tags": {"name": "q", "name:en": CAPITAL_SEAT, "place": "suburb"}}]}

    def build(self, osm=None):
        notes = []
        city = capital_city(self.world, self.units, self.grids, self.grid, FlatProjection(), self.cell_wil,
                            osm or self.osm, {"01": "MA"}, notes)
        return city, notes

    def test_population_is_the_sum_of_the_five_wilayats(self):
        city, _ = self.build()
        self.assertEqual(city["population"], 100 + 200 + 300 + 400 + 500)
        self.assertEqual(city["omani"], 150)
        self.assertEqual(city["expatriate"], 1500 - 150)
        self.assertEqual(city["pop_series"], {"2023": 750, "2025": 1500})
        self.assertAlmostEqual(city["growth"], 1.0)
        self.assertEqual(city["growth_years"], [2023, 2025])
        self.assertEqual(city["wilayats"], CAPITAL_WILAYATS)
        self.assertTrue(city["capital"])
        self.assertEqual(city["kind"], "capital")
        self.assertEqual(city["scope"], "city")
        self.assertIsNone(city["wilayat"])

    def test_banner_at_the_seat_and_spill_over_connected_built_up_land(self):
        city, notes = self.build()
        self.assertEqual(notes, [])
        self.assertEqual(city["cell"], self.row[2])
        # Water (col 4) and the barely built hex (col 5) are left out; the banner hex is not in the spill.
        self.assertEqual({s[0] for s in city["spill"]}, {self.row[0], self.row[1], self.row[3]})
        self.assertEqual(dict(map(tuple, city["spill"]))[self.row[3]], 4000)
        self.assertEqual(city["footprint"][0], self.row[2])

    def test_without_the_seat_place_the_banner_stays_on_built_up_land(self):
        city, notes = self.build({"nodes": []})
        self.assertEqual(len(notes), 1)
        self.assertIn(city["cell"], self.row[:4])

    def test_missing_wilayat_figures_keep_the_wilayat_banners(self):
        del self.units["wilayats"][CAPITAL_WILAYATS[2]]
        city, notes = self.build()
        self.assertIsNone(city)
        self.assertEqual(len(notes), 1)


if __name__ == "__main__":
    unittest.main()
