"""The unit table and the helpers that match OpenStreetMap outlines to wilayats."""

import unittest

from pipeline.build.world import arabic_key
from pipeline.sources._om_units import GOVERNORATES, WILAYATS, wilayat_codes
from pipeline.sources.om_osm import assemble_rings, keep_way, ring_area_km2


class UnitsTest(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(len(GOVERNORATES), 11)
        self.assertEqual(len(wilayat_codes()), 63)
        self.assertEqual({g[0] for g in GOVERNORATES}, set(WILAYATS))

    def test_codes_and_keys_are_unique(self):
        codes = [w[0] for w in wilayat_codes()]
        self.assertEqual(len(codes), len(set(codes)))
        keys = [arabic_key(w[4]) for w in wilayat_codes()]
        self.assertEqual(len(keys), len(set(keys)))

    def test_arabic_key_ignores_spelling_variants(self):
        self.assertEqual(arabic_key("\u0648\u0644\u0627\u064a\u0629 \u0623\u062f\u0645"), arabic_key("\u0627\u062f\u0645"))

    def test_iso_codes(self):
        self.assertEqual({g[1] for g in GOVERNORATES}, {"MA", "ZU", "MU", "BU", "DA", "BS", "BJ", "SJ", "SS", "ZA", "WU"})


class OsmHelpersTest(unittest.TestCase):
    def test_rings_join_in_any_direction(self):
        chains = [[1, 2, 3], [5, 4, 3], [5, 6, 1]]
        rings = assemble_rings(chains)
        self.assertEqual(len(rings), 1)
        self.assertEqual(rings[0][0], rings[0][-1])
        self.assertEqual(set(rings[0]), {1, 2, 3, 4, 5, 6})

    def test_open_chain_is_dropped(self):
        self.assertEqual(assemble_rings([[1, 2], [2, 3]]), [])

    def test_area_of_a_one_degree_square_near_the_equator(self):
        sq = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        self.assertAlmostEqual(ring_area_km2(sq), 12300, delta=300)

    def test_way_filter(self):
        self.assertEqual(keep_way({"highway": "motorway"}), "road")
        self.assertIsNone(keep_way({"highway": "residential"}))
        self.assertEqual(keep_way({"railway": "construction"}), "rail")
        self.assertEqual(keep_way({"power": "plant"}), "power")


if __name__ == "__main__":
    unittest.main()
