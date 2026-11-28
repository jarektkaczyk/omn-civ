"""Banners of wilayats whose seat town has another name stand on that town and name it (cities.json `seat`).

Seats (sources in pipeline/sources/om_units.json `seat_sources`): Hasik, As Saiq, Hilf, Afi, Al Mintarib, Mahalih,
Hijj, Al Kahil. Coordinates are the OpenStreetMap places of the extract of 2026-11-27.
"""

import json
import math
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web" / "data"

SEATS = {
    "0209": ("Shalim and the Hallaniyat Islands", "Hasik", 17.4434, 55.2711),
    "0509": ("Al Jabal Al Akhdar", "As Saiq", 23.0683, 57.6425),
    "0805": ("Masirah", "Hilf", 20.66, 58.873),
    "0704": ("Wadi Al Maawil", "Afi", 23.4406, 57.809),
    "0903": ("Bidiyah", "Al Mintarib", 22.4339, 58.8006),
    "0906": ("Dima wa At Taiyin", "Mahalih", 23.0413, 58.5996),
    "1102": ("Mahut", "Hijj", 20.7623, 58.291),
    "1104": ("Al Jazer", "Al Kahil", 18.5865, 56.5831),
}


class SeatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cities = {c["id"]: c for c in json.loads((WEB / "cities.json").read_text(encoding="utf-8"))}

    def test_seats_of_another_name(self):
        for code, (wilayat, town, lat, lon) in SEATS.items():
            c = self.cities[code]
            self.assertEqual(c["name"], wilayat)
            self.assertEqual(c["seat"], town)
            self.assertLess(math.dist((c["lat"], c["lon"]), (lat, lon)), 0.001, town)

    def test_no_banner_at_a_wilayat_centre(self):
        self.assertEqual([c["name"] for c in self.cities.values() if c["placed"] != "seat"], [])

    def test_other_seats_carry_no_seat_name(self):
        extra = [c["name"] for k, c in self.cities.items() if c.get("seat") and k not in SEATS]
        self.assertEqual(extra, [])


if __name__ == "__main__":
    unittest.main()
