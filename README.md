# omn-civ: Oman, the Civ way

**Live map:** [softonsofa.com/omn-civ](https://softonsofa.com/omn-civ/)

![Oman, the Civ way: painted terrain, the Hajar mountains, the Batinah coast, the Dhofar coast and wilayat banners](docs/images/hero.jpg)

A visualizer (not a game) that draws the **real** Oman, the Civ way. Hex terrain comes from elevation and land-cover data. Banners carry the registered population of each wilayat. Roads, railways, ports, airports, power plants and heritage sites sit on the tiles. Every number traces back to a public source in the in-app **Almanac**.

## What is on the map

- **The map.** 4,746 land hexes: the Musandam fjords, the Batinah coast, the Hajar mountains and Jabal Akhdar, the Empty Quarter edge, Al Wusta, and the Dhofar coast and khareef hills, with the coast drawn from OpenStreetMap land polygons.
- **Wilayats.** 63 wilayat seats in 11 governorates, with registered residents, Omanis and expatriates (NCSI Statistical Yearbook 2026).
- **Lenses.** 22 lenses in six groups: people (residents per km2, expatriate share, density, change), work (unemployment, workers in registered enterprises, broadband), land (built-up land, night lights, woodland, farmland, elevation), climate (temperature, rainfall, khareef rain), infrastructure (main road density, oil and gas wells) and nature (protected land).
- **Layers.** Roads, railways, ports and airports, and heritage, plus 26 resource items such as power plants, oil fields, the Duqm refinery and Oman LNG. The 21 heritage sites follow published rules (UNESCO properties, forts, nature reserves).
- **Animations.** Night lights from 2014 to 2024 and population density for 2015, 2020 and 2025.

## Quick start

You need [uv](https://docs.astral.sh/uv/) (Python 3.11+). Nothing else.

```bash
uv run python -m pipeline serve --port 5977        # http://127.0.0.1:5977
```

The built data (`web/data/`) is included. `web/` is a static site: plain ES modules and Canvas 2D, no framework, no build step.

To rebuild the data from the publishers:

```bash
uv run python -m pipeline all                      # download (cached in data/raw/), process, build, check
uv run python -m unittest discover -s tests
```

The pipeline is standard-library Python. Sources live in `pipeline/sources/`, builders in `pipeline/build/`, and the shape of every data file in `docs/DATA_CONTRACTS.md`. The NCSI API host serves a DigiCert root that Python's bundle may lack: set `SSL_CERT_FILE` to a bundle that includes "DigiCert TLS RSA4096 Root G5".

## Data sources

11 public sources, none needing an API key. The Almanac (Sources page) and `web/data/sources.json` give each one's publisher, licence, vintage and files. Main publishers:

| Publisher | Used for |
|---|---|
| NCSI (National Centre for Statistics and Information), Statistical Yearbook 2026 | Wilayat and governorate population, workforce, broadband, ports |
| OpenStreetMap contributors (openstreetmap.fr, osmdata) | Coast, roads, railways, airports, towns |
| European Commission JRC (GHSL), WorldPop | Built-up land, gridded population |
| ESA WorldCover, NOAA ETOPO 2022, Natural Earth | Land cover, relief, neighbours |
| CHELSA, Earth Observation Group | Climate, night lights |
| Wikidata | Heritage and power plant positions |

## Reading the map honestly

- **Positions are schematic.** Each hex shows the place it covers.
- **Missing data stays missing.** It is null, never 0.
- **Selections are rules.** Heritage sites and resources are picked by rules published in the data files and shown in the app.

## Licence and credits

A fork of pol-civ by Jarek Tkaczyk (https://softonsofa.com/pol-civ/), itself a fork of usaciv by Andrej Karpathy (MIT).

The code is MIT-licensed (see [LICENSE](LICENSE)). The licence covers the code only. The data belong to their publishers and are used under their terms: NCSI content under the Open Government Licence - Sultanate of Oman; OpenStreetMap data (c) OpenStreetMap contributors under the ODbL, so the derived coast, road and rail data in `web/data/` stay under the ODbL; WorldPop, GHSL, ESA WorldCover, CHELSA and the VIIRS series are CC BY 4.0; Wikidata is CC0.
