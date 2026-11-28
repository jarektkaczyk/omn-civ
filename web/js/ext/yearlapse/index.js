// Year-by-year lenses on the shared motion clock (app.motion, year axis).
//
// A lens whose lenses.json entry has a `time` block ({file, key, years, shown}) plays its years: picking the lens
// shows the clock bar (play, pause, speed, scrubber); the clock value picks the year and the lens's `values` are
// swapped for that year's array, so the lens ramp and domain stay fixed. Data: years.json (pipeline/build/years.py),
// loaded when such a lens is first shown. Frames are integer arrays per Omani land cell, decoded once.
import { t } from "../../i18n.js";
import { drawLegendHist } from "./legend.js";

export function install(app) {
  const motion = app.motion;
  if (!motion) return;
  const size = app.w.grid.size;
  const lenses = (app.data?.lenses?.lenses || []).filter((l) => l.time && l.time.file === "years");
  if (!lenses.length) return;
  let doc = null, loading = null;
  const frames = new Map(); // key -> {years, arrays}
  const original = new Map(); // lens id -> the values the file shipped with (the `shown` year)
  let shown = null; // {lens, year}
  let wanted = null; // {lens id, year}: the clock value to seek to once the layer has the clock

  function decode(key) {
    if (frames.has(key) || !doc?.series?.[key]) return frames.get(key);
    const s = doc.series[key];
    const arrays = s.values.map((vals) => {
      const full = new Array(size).fill(null);
      doc.cells.forEach((cell, j) => {
        const v = vals[j];
        full[cell] = v == null ? null : v / (s.scale || 1);
      });
      return full;
    });
    const f = { years: s.years, arrays };
    frames.set(key, f);
    return f;
  }

  function ensure() {
    if (doc) return Promise.resolve();
    loading ??= app.loadData("years").then((d) => {
      if (d && Array.isArray(d.cells)) doc = d;
    }, (err) => console.warn("years: years.json failed to load", err));
    return loading;
  }

  function show(lens, year) {
    const f = decode(lens.time.key);
    if (!f) return;
    const ys = f.years;
    const yy = Math.max(ys[0], Math.min(ys[ys.length - 1], Math.floor(year)));
    if (shown && shown.lens === lens && shown.year === yy) return;
    if (!original.has(lens.id)) original.set(lens.id, lens.values);
    let vals;
    if (lens.time.interpolate) {
      // Between two frames (population 2015, 2020, 2025): blend them linearly, the way the years are spaced.
      let k = ys.findIndex((y) => y > yy) - 1;
      if (k < 0) k = ys.length - 2;
      const a = f.arrays[k], b = f.arrays[k + 1], u = (yy - ys[k]) / (ys[k + 1] - ys[k]);
      vals = new Array(size);
      for (let i = 0; i < size; i++) vals[i] = a[i] == null || b[i] == null ? (u < 0.5 ? a[i] : b[i]) : a[i] + (b[i] - a[i]) * u;
    } else {
      const k = Math.max(0, ys.indexOf(yy));
      vals = yy === lens.time.shown ? original.get(lens.id) : f.arrays[k];
    }
    lens.values = vals;
    shown = { lens, year: yy };
    app.setBand(app.state.band);
    app.invalidate();
    drawLegendHist(app, lens);
  }

  for (const lens of lenses) {
    const years = lens.time.years;
    motion.register({
      id: `years-${lens.id}`,
      name: t(lens.name),
      data: "years",
      axis: "year",
      range: [years[0], years[years.length - 1]],
      get start() { return motion.reducedMotion ? years[years.length - 1] : years[0]; },
      step: 1,
      speed: lens.time.speed || 1,
      loop: false,
      label: (y) => String(Math.floor(y)),
      active: () => app.state.lens?.id === lens.id,
      load: () => ensure(),
      draw(ctx, vp, y) {
        if (wanted && wanted.id === lens.id && motion.clock.layer === `years-${lens.id}`) {
          const w = wanted.year;
          wanted = null;
          motion.clock.seek(w);
          return 0;
        }
        if (doc) show(lens, y);
        return 0;
      },
    });
  }

  app.on("lens", (l) => {
    if (shown && shown.lens !== l && original.has(shown.lens.id)) {
      shown.lens.values = original.get(shown.lens.id);
      shown = null;
    }
    if (l?.time?.file === "years") {
      const years = l.time.years;
      wanted = { id: l.id, year: motion.reducedMotion ? years[years.length - 1] : years[0] };
      ensure().then(() => app.requestDraw());
    }
  });
}
