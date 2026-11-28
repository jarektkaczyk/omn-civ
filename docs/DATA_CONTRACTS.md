# Data contracts (v3, Oman)

The pipeline (Python) and the browser (web/js) agree on these files in `web/data/`. Change a contract here first, then on
both sides. All coordinates are **map km**: Albers equal-area (`lat1=18, lat2=25, lat0=21.5, lon0=56`), origin top-left,
y **down** (`pipeline/core/geo.py`). Per-cell arrays have length `grid.cols * grid.rows`, with index `row * cols + col`
(pointy-top, odd-r layout, `pipeline/core/hexgrid.py` and `web/js/hex.js`). `null` means "no coverage" and never stands for
zero: a source that covers the land and reports 0 gives 0.

## Pipeline conventions

* **Sources** (`pipeline/sources/*.py`) are discovered automatically: any `Source` subclass with `info = SourceInfo(...)`.
  `process()` returns a dict with `"vintage"` and `"_files"` (the raw files used; the Almanac cites only those).
* **Builders** (`pipeline/build/*.py`) are discovered automatically: a module with `REQUIRES`, `PRODUCES` and `build()`.
  They run in dependency order. Interims made by builders start with `_` (`_world`, `_units`, `_grids`).
* Python is **standard library only**. Downloads go through `Source.download()` and are cached in `data/raw/<id>/` with
  provenance in `manifest.json`. PDFs are read by `core/pdftext.py`, GeoTIFFs by `core/raster.py`, OpenStreetMap PBF by
  `core/osmpbf.py`, shapefiles by `core/geo.py`.
* **Builder checks.** A module in `pipeline/build/` may define `check(web_dir) -> [(level, message)]`; `pipeline check`
  runs it. A missing output is a NOTE.
* **Dates are ISO** in `web/data`. **Languages:** English only; `name_ar` carries the Arabic name.
* Codes: governorate = two digits (NCSI order), wilayat = governorate code plus two digits (`pipeline/sources/om_units.json`).

## world.json

`version 2`, `grid {radius, cols, rows}`, `width`, `height`, `projection`, per-cell `owner` (-1 water, -2 foreign land,
>=0 index into `states`), `county` (index into `counties`, -1 none), `elev`, `elev_max`, `water` (0 land, 1 open sea,
2 coastal water, 3 lake), `relief` (0 flat, 1 hills, 2 mountains, 3 peaks), `cover`, `pct`, `tables`, `states`
(governorates: `fips` code, `abbr` ISO letters, `name`, `name_ar`), `counties` (wilayats: `geoid`, `name`, `name_ar`, `powiat`
= governorate code, `type` "wilayat"), `rivers` (named wadis: `rank`, `pts`, `intermittent`), `lakes`, `spits`, `bays`.

* **Land mask.** A hex sample is land when it lies inside an OpenStreetMap land polygon (`om_geo_land`, osmdata
  split file) and inside a wilayat outline (Omani) or no outline (foreign). A hex is land when 4 of its 7 samples are.
* **`spits`** are land inside sea hexes (islands, reclaimed land), **`bays`** are water inside land hexes (khors, fjords,
  harbour basins, marina basins). Both are flat map-km rings from a 0.15 km raster of the land polygons, drawn over the
  hexes at close zoom (`render/art/water.js`). A spit with `foreign: true` lies outside Oman (drawn under fog).
* **Cover ids**: 1 woodland, 4 scrub, 5 highland grass, 6 steppe and pasture, 7 farmland, 8 mangrove and wetland,
  9 built-up, 10 desert and bare rock (ids 2, 3 and 11 are unused).

## cities.json

59 banners, sorted by population: the capital, Muscat, and one per other wilayat seat (58). Keys: `id` (wilayat
code; "muscat" for the capital), `name`, `name_ar`, `full`, `states` (`[abbr]`), `governorate`, `wilayat` (null for the
capital), `kind` ("capital" or "seat"), `capital`, `x`, `y`, `cell`, `lon`, `lat`, `scope` ("wilayat": the population
is the whole wilayat's; "city": the sum of the wilayats in `wilayats`), `population`, `omani`, `expatriate`,
`expat_share`, `seat` (the seat town when it is not named like the wilayat, else null), `placed` ("seat": on the
OSM place of the seat; "centre": the middle of the wilayat, a check failure), `pop_date` ("2025": the end of the yearbook year), `growth` (2023 to 2025), `pop_series`, `ranks`,
`footprint`, `peers`. Fields the engine expects but Oman
has no data for (`yields`, `jobs`, `wage`, `gdp`) are empty or null.

The capital only: `wilayats` (codes of Muscat, Muttrah, Bawshar, As Seeb and Al Amerat), `parts` (their names, for the
Almanac) and `spill` (`[[cell, people]]`: the other hexes of those wilayats whose GHSL 2020 built-up surface is 5% of
the hex or more, connected to the banner hex; people is from the newest WorldPop grid, 2025). render/art/city.js `metroSpill` draws the spill
hexes as city tiles; sites (the airport, the Grand Mosque) stay on their own spill hex. The five wilayats keep their
rows in world.json `counties` and counties.json.

## states.json, nation.json, counties.json

`states.json`: the 11 governorates, same order as world.json `states`, with `capitals` (the seat wilayat), `population`,
`omani`, `expatriate`, `expat_share`, `pop_date`, `unemployment` (0..1), `unemployment_date`, `employed` (workers of
registered enterprises), `employed_date`, `growth`, `growth_years`, `growth_to` (the bulletin month the growth ends at), `pop_series`, `area_km2` (official), `density`,
`ranks`, `land` (cover shares), `cells`. `nation.json`: the Sultanate (`nation`), `yields: []`, `industries: {}`.

Dates: `pop_date` and the other `*_date` keys are "YYYY-MM" (the end of that month) or "YYYY" (the end of that year).
Governorates and the Sultanate come from the newest NCSI Monthly Statistical Bulletin (`om_ncsi_bulletin`, for example
"2026-10"); wilayats and banners from the Statistical Yearbook ("2025"). `pop_series` holds the yearbook year-ends and
the bulletin month. `nation.wilayat_base` is the Sultanate at the wilayat date (`population`, `omani`, `expatriate`,
`expat_share`, `pop_date`, `growth`, `growth_years`): the banners add up to it, and wilayat panels compare with it. `counties.json`: column-oriented table of the 63 wilayats
(`geoid`, `name`, `type`, `governorate`, `state`, `population`, `area_km2`, `expat_share`, `growth`, `density`, `cell`).

## lenses.json

`{vintage, groups, lenses}`. A lens: `id`, `group`, `name`, `short_name?`, `icon`, `emoji`, `unit`, `format`
(`int|pct|float`), `scale` (`log|linear`), `domain` (2nd to 98th percentile), `ramp`, `higher_is`, `source` (an id in
sources.json), `description` (one plain sentence, what the colours mean), `note?` (the unit level or a caveat the reader
needs), `method` (how the figure is made: Almanac only), `values` (per cell, null off Omani land), `time?`
(`{file: "years", key, years, shown, speed, interpolate?}`). Levels: wilayat lenses repeat the wilayat's value on every
hex, governorate lenses the governorate's value, grid lenses are the hex's own value. A zero is a value; null means no
coverage.

## resources.json, infrastructure.json, wonders.json

* `resources.json`: `types`, `items` (power plants of 50 MW or more, solar 15 MW or more, the wind farm, oil and gas
  wells grouped as fields where named, refineries, the LNG plant), `summary`, `rules`. Output of fields is not open data
  and stays null.
* `infrastructure.json`: `roads` ([cellA, cellB, class, ref]; 0 motorway, 1 trunk and primary), `rail`, `ports`
  and `airports`. A port or airport may carry `area`: airports `{ring, runways[], taxiways[], aprons[], terminals[]}`,
  ports `{rings[], piers[]}`, all flat map-km lists from OpenStreetMap, drawn by `ext/layers` (layer `hub-areas`).
* `wonders.json`: heritage sites by published rule (UNESCO, forts, the Grand Mosque as kind `sacred`, nature
  reserves). `rules` holds each rule; the page does not show them.

## years.json (lazy)

`{cells, series: {lights: {years, scale, values}, pop: {...}}}`: integer frames over the Omani land hexes for the
year-by-year lenses (`ext/yearlapse`).

## Motion layers (browser)

Animated map layers share one clock (`web/js/ext/motion/`, installed first and exposed as `app.motion`). A layer's
static art (arcs, routes) stays a static layer in the cached map; the moving part is a motion layer drawn every frame in
one overlay (z 92, under the city banners).

```js
app.motion.register({
  id: "trains",                 // also the toggle id (the layer registers its own toggle with app.ui.addMapToggle, menu: false)
  name: t("Trains"),            // optional: the name the Almanac shows (the toggle label)
  data: "trains",               // optional: the web/data file whose rules, sources, vintage and attribution the Almanac shows
  axis: "day",                  // "day" | "hour" | "month" | "year" | "live": what the clock counts for this layer
  range: [0, 86400],            // day: seconds; hour: hour index (app.motion.hour("2026-01-18T00:00"));
                                // month: month index (app.motion.month("2016-01")); year: 1995..2025; live: null.
                                // May be a getter (a range that depends on the data, read every frame).
  step: 60,                     // optional: the scrubber snaps to it
  speed: 1440,                  // axis units per real second at 1x (day: 1440 = 24 h in 60 s)
  start: 23400,                 // optional: the clock value when the layer first takes the clock (default range[0])
  loop: true,                   // optional: wrap at the end (default true on "day"); else play stops on the last value
  background() { return true; },// optional: while true, the layer takes the clock only when no other motion layer is on
                                // 
  z: 10,                        // optional: draw order among motion layers
  label(t) { return "08:15"; },             // the clock text, localized
  status(t) { return "8,492 permits"; },    // optional: a running count beside the scrubber, localized
  active() { return on; },                  // is the layer on (read every frame)
  load() { return Promise; },               // lazy data load, called once on first activation
  draw(ctx, vp, t, o) { return dotsDrawn; },// per frame; ctx in world km; vp = {x0, y0, x1, y1, s, cam, dpr};
                                            // o = {Rpx, lens, dpr, s, cam}; return the number of dots drawn
  hit(mx, my) { return {html} | null; },    // optional hover card; screen css px; html is escaped by the layer
  filter(sel) {},                           // optional: the "select" payload ({kind: "city", city} | {kind: "state", ...}
                                            // | null) when the selection changes or the layer turns on
});
app.motion.clock    // {t, axis, layer, playing, speed (1 | 4 | 16), play(), pause(), toggle(), seek(t), setSpeed(k), axisOf(id)}
app.motion.particles(path, {slots, speed, shape: "dot" | "wagon", seed, dir, offset, size, color, cars})
  // -> {len, slots, travel, bbox, at(d), draw(ctx, vp, t, {density, alpha, dir, size, color, cars, gap, offset}) -> dots}
app.motion.month("2018-06") -> 24221;  app.motion.monthIso(24221) -> "2018-06";  app.motion.hhmm(29700) -> "08:15"
app.motion.hour("2026-01-20T23:00") -> 491375;  app.motion.hourIso(491375) -> "2026-01-20T23:00"
  // hour axis: whole hours since 1970-01-01T00:00 on the data's own wall clock (no time zone, no DST)
app.motion.layers() -> [{id, name, data, axis, on, loaded, t}];  app.motion.stats() -> {frames, dots, drawMs}
```

* **Clock.** One clock bar (play/pause, time label, scrubber, the layer's `status`, speed 1x/4x/16x) sits above the lens
  dock while any motion layer is on. It follows the axis of the most recently enabled layer; layers on another axis hold
  their last frame. Each axis keeps its own value, so switching back resumes where it was. `clock.speed` is the multiplier
  of each layer's `speed`. A day layer loops; a time-lapse stops on its last value and the play button replays it.
* **Frames.** Clock time comes from `performance.now()` (frame gaps are capped at 0.25 s). While a motion layer is on
  and the clock plays, the overlay asks main for the next frame; it stops when the clock pauses, when no motion layer is
  on and while the tab is hidden. A fake clock (Playwright `page.clock`) drives it frame by frame.
* **Reduced motion.** With `prefers-reduced-motion: reduce` nothing plays by itself: the layer draws one still frame at
  its `start` and the play button works on demand.
* **URL.** `#t=` keeps the clock value in the axis's own form: `08:15` (day), `2026-01-20T23:00` (hour), `2018-06`
  (month), `2019` (year). It is
  written when the clock is paused, sought or stops, never while it plays (so a playing clock adds no history entries).
  The layers that are on stay in `layers=`. A link with `t=` opens paused at that value.
* **particles.** A dot's place is a pure function of `t`, so pause and scrub are exact. `slots` dots are spread along the
  path; `density(tDepart)` (0..1, or a number) says how many slots carry a dot for trips that left at `tDepart`, so a dot
  appears or vanishes only at the path ends. Sprites are cached per shape, colour, size and device scale; dots are drawn
  in screen pixels and the path is culled by its bounding box.
* **Budget.** At most about 3,000 moving dots and 60 fps on a mid-range phone (390x844, 4x CPU throttling in headless
  Chromium). Use level of detail by zoom (fewer cars per train, fewer routes at the country view) and cull to `vp`.
* **Animations panel.** An "Animations" button in the lens dock, right after the Map button, with the count of animations
  that are on (motion layers plus a time-lapse lens shown). Its panel (`ext/motion/panel.js`) lists the eight motion
  layers under "On the map" (switches through `app.ui.setMapToggle`, so `layers=` keeps them) and the four time-lapse
  lenses under "Over time" (a pick shows the lens with `app.setLens`; a second pick clears it). Each row has the
  layer's icon, its name and one hint line. Esc closes it and returns the focus to the button.
* **Hover.** A static layer `motion-hit` (z 86, draws nothing) asks the active motion layers' `hit()`, newest first.
* **Layers now.** Lens layers have no toggle: they are on while their lens is shown (`ext/yearlapse`): `years-lights`
  (year, 2014 to 2024; lens `lights`) and `years-pop_density` (year, 2015 to 2025; lens `pop_density`, years between
  two grids blended). Each swaps its lens's `values` for the frame of the year on the clock (`years.json`) and
  recolours the static map only when the year changes. The scrubber, play button and speed buttons are the shared
  clock bar. A pick of the lens seeks the clock to its first year.
* **Almanac.** The "Moving layers" page lists every registered layer by `name`, with the `rules`, `sources`,
  `vintage` and `attribution` of its `data` file (loaded on demand), so a new motion layer needs no Almanac code.

## energy.json

Written by `pipeline/build/energy.py`; read by `web/js/ext/energy/`. The lenses `energy_capacity` and `energy_solar_wind` are added to `lenses.json` (one value per hex, governorate level).

```text
version     1
iso3        "OMN"
techs       ["solar","wind","hydro","coal","gas","oil","nuclear","biomass","other"]
years       [first, last]
srcs        plant sources used, in priority order (index for plants.rows[].src)
sources     source ids for the Almanac
vintage     {ember, plants}
coverage    "monthly" | "yearly" | "none"   (Ember)
plants      {columns: [x, y, tech, mw, start, end, operating, src, name, cell, tz], rows: [[...], ...]}
            x, y map km; tech index into techs; mw null when unknown; start, end years or null; operating 1/0;
            cell the land hex; tz 1 when a unit of the plant comes from a TransitionZero detection (CC BY-NC 4.0)
national    {years, capacity_gw: {tech: [...]}, share_pct: {tech: [...]}, gen_twh: {tech|total: [...]}} or null
recent      {from, to, twh: {tech}, total_twh, share_pct: {tech}}   newest 12 months (Ember monthly) or null
units       {governorate code: {mw, solar_wind_mw, by_tech: {tech: mw}}}   operating plants with a known MW
```

Missing values are `null`. A governorate without a plant has 0 MW in the lenses.

## sources.json

The Almanac's bibliography: every source with publisher, licence, description, vintage and the raw files it used, with
URL, retrieval time and SHA-256.
