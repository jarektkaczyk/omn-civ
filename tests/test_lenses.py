"""Lens helpers: a real zero stays a value, the legend domain follows the percentiles."""

import unittest

from pipeline.build.lenses import finish, percentile


class LensTest(unittest.TestCase):
    def spec(self, **kw):
        return {"id": "x", "name": "Density per km2", "unit": "people / km2", "description": "d", "ramp": "plum", "scale": "linear", **kw}

    def test_zero_is_kept(self):
        values = [0.0] * 20 + [float(i) for i in range(1, 81)]
        lens = finish(self.spec(), values)
        self.assertEqual(lens["values"][0], 0.0)
        self.assertIsNotNone(lens["values"][0])

    def test_null_stays_null(self):
        values = [None] * 5 + [float(i) for i in range(50)]
        lens = finish(self.spec(), values)
        self.assertEqual(lens["values"][:5], [None] * 5)

    def test_domain_is_percentile_range_and_log_domain_is_positive(self):
        values = [0.0] * 30 + [float(i) for i in range(1, 71)]
        lens = finish(self.spec(scale="log"), values)
        self.assertGreater(lens["domain"][0], 0)
        self.assertLess(lens["domain"][0], lens["domain"][1])

    def test_superscript_unit(self):
        lens = finish(self.spec(), [float(i) for i in range(30)])
        self.assertIn("km\u00b2", lens["unit"])

    def test_percentile(self):
        self.assertEqual(percentile([0, 10], 0.5), 5)

    def test_too_few_values_drops_the_lens(self):
        self.assertIsNone(finish(self.spec(), [1.0, 2.0]))


if __name__ == "__main__":
    unittest.main()
