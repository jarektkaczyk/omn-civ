"""The administrative units of Oman: 11 governorates and 63 wilayats (helper, not a source).

The table lives in `om_units.json` (UTF-8, with the Arabic names). English names follow the NCSI Statistical Yearbook
2026 (table 2-7). `ar` is the OpenStreetMap relation name without the word "wilaya", used to match outlines. Codes: two
digits for the governorate (NCSI order), two more for the wilayat. Governorate letter codes are ISO 3166-2:OM.
"""

from __future__ import annotations

import json
from pathlib import Path

_DATA = json.loads((Path(__file__).with_name("om_units.json")).read_text(encoding="utf-8"))

# code, abbr (ISO 3166-2:OM), English, Arabic, OSM relation name
GOVERNORATES = [tuple(g) for g in _DATA["governorates"]]
# governorate code -> [(English name as in the yearbook, display name, OSM Arabic name without "wilaya")]
WILAYATS = {k: [tuple(x) for x in v] for k, v in _DATA["wilayats"].items()}
SEAT_NAMES = _DATA["seat_names"]
# yearbook name -> English name of the seat town, for wilayats whose seat is not named like the wilayat (sources in
# om_units.json "seat_sources")
SEAT_NAMES_EN = _DATA.get("seat_names_en", {})


def wilayat_codes() -> list[tuple[str, str, str, str, str]]:
    """[(code, governorate code, yearbook name, display name, OSM Arabic name)] in code order."""
    out = []
    for gcode, items in WILAYATS.items():
        for k, (yb, disp, ar) in enumerate(items, 1):
            out.append((f"{gcode}{k:02d}", gcode, yb, disp, ar))
    return out
