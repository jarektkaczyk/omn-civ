"""The one country setting of the energy module (sources energy_*, builder build/energy.py, web/js/ext/energy).

Change ENERGY_COUNTRY to port the module to another country map. Nothing else in the module names a country.

  iso3        ISO 3166-1 alpha-3: the Ember "ISO 3 code" and the WRI "country" column
  iso2        ISO 3166-1 alpha-2: the OpenStreetMap country area (area["ISO3166-1"=iso2][admin_level=2])
  ember_name  the Ember "Area" name, used only when a row has no ISO 3 code
  gem_names   the GEM "Country/area" names of the country
  bbox        (south, west, north, east) in degrees: the Overpass query is cut into bands of `band_deg` latitude
"""

# The word for the first-level units of the map ("governorate"): the lens legend says "Per governorate." Empty: no note.
ENERGY_UNIT_NOUN = "governorate"

ENERGY_COUNTRY = {
    "iso3": "OMN",
    "iso2": "OM",
    "ember_name": "Oman",
    "gem_names": ["Oman"],
    "bbox": (16.5, 51.8, 26.5, 60.0),
    "band_deg": 2.0,
}

# Words that name the kind of plant, not the plant, per language. The plant matcher (pipeline/build/energy.py
# name_key) drops them from every name; every language applies to every country, so a port only adds words.
# Words are folded the same way as names (lower case, Latin diacritics removed, l-with-stroke to l), so they may be
# written with or without diacritics. Non-Latin letters are written as \u escapes (the code is ASCII). An entry with
# a space is a phrase ("phong dien", wind power): its words go only together. "ur" is Urdu (Pakistan): bijli ghar,
# power plant, station, solar, wind, hydro (pan bijli), project, energy, farm, thermal, dam.
ENERGY_GENERIC_WORDS = {
    "en": ["power", "plant", "station", "solar", "wind", "farm", "park", "hydropower", "hydroelectric", "hydro", "thermal", "coal", "gas", "fired", "project", "pv", "energy", "the", "of", "and", "complex", "dam", "phase", "generation", "lng", "offshore", "onshore", "nearshore", "intertidal", "floating", "cluster", "center", "centre"],
    "vi": ["nha", "may", "nhiet", "thuy", "dien", "mat", "troi", "gio", "khi", "dap", "ho", "chua", "cong", "ty", "tnhh", "giai", "doan", "va", "so", "nmd", "nmdg", "nmtd", "nmnd", "dmt", "cum", "phong dien", "trang trai"],
    "pl": ["elektrownia", "elektrowni", "elektrociep\u0142ownia", "farma", "farmy", "wiatrowa", "wiatrowe", "wiatrowych", "fotowoltaiczna", "fotowoltaiczne", "s\u0142oneczna", "wodna", "w\u0119glowa", "gazowa", "j\u0105drowa", "zesp\u00f3\u0142", "blok"],
    "th": ["\u0e42\u0e23\u0e07\u0e44\u0e1f\u0e1f\u0e49\u0e32", "\u0e1e\u0e25\u0e31\u0e07\u0e07\u0e32\u0e19\u0e41\u0e2a\u0e07\u0e2d\u0e32\u0e17\u0e34\u0e15\u0e22\u0e4c", "\u0e1e\u0e25\u0e31\u0e07\u0e07\u0e32\u0e19\u0e25\u0e21", "\u0e40\u0e02\u0e37\u0e48\u0e2d\u0e19", "\u0e42\u0e0b\u0e25\u0e32\u0e23\u0e4c\u0e1f\u0e32\u0e23\u0e4c\u0e21", "\u0e1e\u0e25\u0e31\u0e07\u0e19\u0e49\u0e33", "\u0e1e\u0e25\u0e31\u0e07\u0e07\u0e32\u0e19"],
    "ar_lat": ["al"],  # Arabic words written in Latin letters: the article of "Al Ghubrah"
    "ar": ["\u0645\u062d\u0637\u0629", "\u0643\u0647\u0631\u0628\u0627\u0621", "\u0627\u0644\u0643\u0647\u0631\u0628\u0627\u0621", "\u0644\u0644\u0643\u0647\u0631\u0628\u0627\u0621", "\u062a\u0648\u0644\u064a\u062f", "\u0644\u062a\u0648\u0644\u064a\u062f", "\u0637\u0627\u0642\u0629", "\u0627\u0644\u0637\u0627\u0642\u0629", "\u0644\u0644\u0637\u0627\u0642\u0629", "\u0634\u0645\u0633\u064a\u0629", "\u0627\u0644\u0634\u0645\u0633\u064a\u0629", "\u0627\u0644\u0631\u064a\u0627\u062d", "\u0631\u064a\u0627\u062d", "\u0645\u0632\u0631\u0639\u0629", "\u0627\u0644\u0643\u0647\u0631\u0628\u0627\u0626\u064a\u0629", "\u0643\u0647\u0631\u0628\u0627\u0626\u064a\u0629", "\u0645\u0634\u0631\u0648\u0639"],
    "bn": ["\u09ac\u09bf\u09a6\u09cd\u09af\u09c1\u09ce", "\u09ac\u09bf\u09a6\u09cd\u09af\u09c1\u09ce\u0995\u09c7\u09a8\u09cd\u09a6\u09cd\u09b0", "\u0995\u09c7\u09a8\u09cd\u09a6\u09cd\u09b0", "\u09b8\u09cc\u09b0", "\u09aa\u09cd\u09b0\u0995\u09b2\u09cd\u09aa", "\u09aa\u09be\u0993\u09af\u09bc\u09be\u09b0", "\u09aa\u09cd\u09b2\u09cd\u09af\u09be\u09a8\u09cd\u099f"],
    "ur": ["\u0628\u062c\u0644\u06cc", "\u06af\u06be\u0631", "\u067e\u0627\u0648\u0631", "\u067e\u0644\u0627\u0646\u0679", "\u0627\u0633\u0679\u06cc\u0634\u0646", "\u0633\u0679\u06cc\u0634\u0646", "\u0634\u0645\u0633\u06cc", "\u0648\u0646\u0688", "\u067e\u0646", "\u0645\u0646\u0635\u0648\u0628\u06c1", "\u062a\u0648\u0627\u0646\u0627\u0626\u06cc", "\u0641\u0627\u0631\u0645", "\u06c1\u0627\u0626\u06cc\u0688\u0631\u0648", "\u062a\u06be\u0631\u0645\u0644", "\u0688\u06cc\u0645"],
}

# Languages written without spaces between words: their generic words are also cut out of longer words.
ENERGY_GENERIC_CUT = ["th"]

# Hand-checked fixes to single source records, applied before the merge (pipeline/build/energy.py apply_fixes). The key is
# the record id of the plant source; the value is {"drop": reason} or the fields to overwrite (name, name_en, lon, lat,
# mw, start). Every fix names its evidence in docs/HANDOFF.md. A port to another country starts with an empty table.
ENERGY_FIXES = {
    # GEM puts the Miraah solar-steam plant at Seeb, 750 km from Amal, and lists its 1,021 MW as thermal output (steam
    # for oil recovery, not electricity). OSM has the plant at Amal without a capacity; WRI repeats the thermal MW.
    "gem:L100000809124": {"drop": "Miraah: GEM position wrong, MW thermal; OSM keeps the plant at Amal without MW"},
    "wri:WKS0066498": {"drop": "Miraah: thermal MW"},
    "wri:WKS0071487": {"drop": "Miraah: thermal MW"},
    # GEM puts the PDO Hubara power station at Barka, 400 km from the Hubara field where OSM maps it.
    "gem:L100001007626": {"lon": 56.162, "lat": 19.12},
    # GEM start year 2015 for 558 MW conflicts with Ember (0.67 GW of solar in 2015 to 2024, 1.67 GW in 2025).
    "gem:L100000830742": {"start": None},
    # The same plant under another name or position in two sources.
    "osm:way/763249734": {"name": "Salalah 2 Independent power plant", "name_en": None},
    "osm:way/830305287": {"name": "Salalah Independent Water and power plant", "name_en": None},
    "osm:way/326843837": {"name": "Sohar power plant", "name_en": None},
    "osm:way/386838289": {"name": "AL GHUBRAH", "name_en": None},
    "wri:WRI1023724": {"name": "Barka II Independent Water and power plant"},
    "wri:WRI1023727": {"name": "Sohar Aluminum power plant"},
    # The OSM country extract is cut by a box, so it holds plants of the United Arab Emirates (Fujairah, Al Ain).
    "osm:way/441112677": {"drop": "Fujairah F2: United Arab Emirates"},
    "osm:way/1263592438": {"drop": "Fujairah F3: United Arab Emirates"},
    "osm:way/895288012": {"drop": "Fujairah Qidfa F1: United Arab Emirates"},
    "osm:way/226668892": {"drop": "Al Ain power station: United Arab Emirates"},
    "osm:way/1501289277": {"drop": "Al Ain solar plant: United Arab Emirates"},
    "osm:way/964275930": {"drop": "Duqm IWPP: GEM has it 22 km away"},
    "osm:way/1317706758": {"drop": "Duqm IWPP (Marafiq): GEM has it 22 km away"},
}
