"""Population figures: the newest NCSI release for each level, and how the two releases fit together.

Official values (checked by hand against the PDFs on 2026-11-28):
* Monthly Statistical Bulletin, November 2026, table 1 (end of October 2026): Sultanate 5,478,642 (Omani 3,082,787,
  expatriate 2,395,855); Muscat Governorate 1,574,970; Al Wusta 66,525. Table 20, October 2026: job seekers rate 2.3%.
* Statistical Yearbook 2026, table 2-7 (end of 2025): Sultanate 5,359,557; the five wilayats of Muscat city 1,466,995.
"""

import json
import unittest
from pathlib import Path

from pipeline.build.regions import latest_governorates
from pipeline.sources._om_units import GOVERNORATES
from pipeline.sources.om_ncsi_bulletin import newest_bulletin

WEB = Path(__file__).resolve().parent.parent / "web" / "data"


def load(name):
    return json.loads((WEB / name).read_text(encoding="utf-8"))


class NewestBulletinTest(unittest.TestCase):
    def test_picks_the_newest_issue_and_the_month_before_it(self):
        items = [
            {"title_en": "Monthly Statistical Bulletin : October 2026", "pdf_file": "oct.pdf", "created_at": "2026-10-20T09:28:38Z"},
            {"title_en": "Statistical Year Book 2026 : Issue 54", "pdf_file": "yb.pdf", "created_at": "2026-10-13T08:35:46Z"},
            {"title_en": "Monthly Statistical Bulletin :November 2026", "pdf_file": "nov.pdf", "created_at": "2026-11-19T09:49:16Z"},
            {"title_en": "Monthly Statistical Bulletin : January 2026", "pdf_file": "jan.pdf", "created_at": "2026-01-20T05:21:17Z"},
        ]
        b = newest_bulletin(items)
        self.assertEqual(b["pdf"], "nov.pdf")
        self.assertEqual(b["title"], "Monthly Statistical Bulletin: November 2026")
        self.assertEqual(b["data_month"], "2026-10")

    def test_january_issue_carries_december(self):
        b = newest_bulletin([{"title_en": "Monthly Statistical Bulletin : January 2027", "pdf_file": "a.pdf"}])
        self.assertEqual(b["data_month"], "2026-12")


class LatestGovernoratesTest(unittest.TestCase):
    def units_and_bulletin(self, end_of_year=100):
        units = {"governorates": {}}
        bulletin = {"month": "2026-10", "population": {}, "job_seekers": {}}
        for code, *_ in GOVERNORATES:
            units["governorates"][code] = {"pop_series": {"2023": 90, "2024": 95, "2025": 100}, "area_km2": 10}
            bulletin["population"][code] = {"population": 110, "omani": 60, "expatriate": 50, "end_of_last_year": end_of_year}
            bulletin["job_seekers"][code] = {"total": 2.5}
        return units, bulletin

    def test_figures_at_the_bulletin_month(self):
        out = latest_governorates(*self.units_and_bulletin())
        g = out["01"]
        self.assertEqual(g["population"], 110)
        self.assertEqual(g["pop_date"], "2026-10")
        self.assertEqual(g["growth_years"], [2023, 2026])
        self.assertAlmostEqual(g["growth"], 110 / 90 - 1)
        self.assertEqual(g["pop_series"]["2026-10"], 110)
        self.assertAlmostEqual(g["unemployment"], 0.025)
        self.assertEqual(g["density"], 11.0)

    def test_a_bulletin_that_disagrees_with_the_yearbook_fails(self):
        with self.assertRaises(ValueError):
            latest_governorates(*self.units_and_bulletin(end_of_year=101))


class PublishedFiguresTest(unittest.TestCase):
    """web/data carries the official values above."""

    @classmethod
    def setUpClass(cls):
        cls.nation = load("nation.json")
        cls.states = load("states.json")
        cls.cities = load("cities.json")

    def test_sultanate_end_of_october_2026(self):
        n = self.nation["nation"]
        self.assertEqual(n["population"], 5478642)
        self.assertEqual(n["omani"], 3082787)
        self.assertEqual(n["expatriate"], 2395855)
        self.assertEqual(n["pop_date"], "2026-10")
        self.assertAlmostEqual(n["unemployment"], 0.023)

    def test_governorates_add_up_to_the_sultanate(self):
        self.assertEqual(sum(s["population"] for s in self.states), self.nation["nation"]["population"])
        by_name = {s["name"]: s for s in self.states}
        self.assertEqual(by_name["Muscat"]["population"], 1574970)
        self.assertEqual(by_name["Al Wusta"]["population"], 66525)
        self.assertTrue(all(s["pop_date"] == "2026-10" for s in self.states))

    def test_banners_add_up_to_the_sultanate_at_the_wilayat_date(self):
        base = self.nation["nation"]["wilayat_base"]
        self.assertEqual(base["population"], 5359557)
        self.assertEqual(base["pop_date"], "2025")
        self.assertEqual(sum(c["population"] for c in self.cities), base["population"])
        self.assertTrue(all(c["pop_date"] == "2025" for c in self.cities))
        capital = next(c for c in self.cities if c.get("capital"))
        self.assertEqual(capital["population"], 1466995)

    def test_population_grid_is_the_newest_worldpop_release(self):
        lenses = {lens["id"]: lens for lens in load("lenses.json")["lenses"]}
        self.assertEqual(lenses["pop_density"]["time"]["years"], [2015, 2020, 2025])
        self.assertEqual(lenses["pop_density"]["time"]["shown"], 2025)
        self.assertEqual(lenses["unemployment"]["source"], "om_ncsi_bulletin")


if __name__ == "__main__":
    unittest.main()
