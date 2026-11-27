// Static map layers for the map art, as factories over a model (model.js) and a switch state, so the app
// (index.js) and the art gallery (web/dev/gallery.js) draw exactly the same thing.
//
//   makeLayers(model, on, {tips}) -> [layer, ...]   on = {roads, rail, hubs, military, wonders, trade} (booleans, read live)
//
// z slots (render/map.js Z): roads 55 and rail 56 (above rivers and borders, under city tiles), protected land 57 and
// restricted ground 58 (hatching on hexes), ports & airports 65, forts 66, wonders 67 (above city tiles, under the fog),
// name plates 68 (forts and wonders laid out together, clear of city banners and City View district plaques), trade
// routes 85 (above resources, under voivodeship names). Everything is drawn into the cached static map; nothing animates.
import { drawRoads, drawRail, drawPort, drawAirport, drawTradeRoutes, hitRoute, OVERVIEW_MIN_RPX, OVERVIEW_ROUTES } from "../../render/art/improvements.js";
import { drawFort, drawRestricted, drawProtected, drawWonder, drawPlaque } from "../../render/art/sites.js";
import { visibleSites, siteSize, hitSites } from "./model.js";
import { t } from "../../i18n.js";

const inVp = (it, vp, padKm) => it.x > vp.x0 - padKm && it.x < vp.x1 + padKm && it.y > vp.y0 - padKm && it.y < vp.y1 + padKm;

/** Draw a list of sites with their painter (world transform, sizes from css px). */
function drawSites(ctx, vp, o, list, paint) {
  const s = vp.s;
  const pad = 90 / s;
  for (const it of list) {
    if (!inVp(it, vp, pad)) continue;
    const size = siteSize(it, o.Rpx) / s;
    if (it.dim) ctx.globalAlpha = 0.5;
    paint(it, size);
    ctx.globalAlpha = 1;
  }
}


// --- airport and port areas ---------------------------------------------------------------------------------------
// Large airports and ports are areas: the aerodrome outline with its aprons, terminals, taxiways and runways, and the
// port or industrial-zone polygons with their piers. Outlines are flat map-km lists in infrastructure.json.
const hubPaths = new WeakMap();
function flatPath(flat, close = true) {
  const P = new Path2D();
  if (!flat || flat.length < 4) return P;
  P.moveTo(flat[0], flat[1]);
  for (let k = 2; k < flat.length; k += 2) P.lineTo(flat[k], flat[k + 1]);
  if (close) P.closePath();
  return P;
}
function hubPrep(data) {
  let h = hubPaths.get(data);
  if (h) return h;
  const a = data.area;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const grow = (flat) => {
    for (let k = 0; k < (flat?.length || 0); k += 2) {
      x0 = Math.min(x0, flat[k]); x1 = Math.max(x1, flat[k]); y0 = Math.min(y0, flat[k + 1]); y1 = Math.max(y1, flat[k + 1]);
    }
  };
  if (a.ring) grow(a.ring);
  for (const r of a.rings || []) grow(r);
  for (const r of a.zones || []) grow(r);
  for (const r of a.runways || []) grow(r);
  for (const r of a.piers || []) grow(r);
  h = {
    bbox: [x0, y0, x1, y1],
    ring: a.ring ? flatPath(a.ring) : null,
    rings: (a.rings || []).map((r) => flatPath(r)),
    zones: (a.zones || []).map((r) => flatPath(r)),
    aprons: (a.aprons || []).map((r) => flatPath(r)),
    terminals: (a.terminals || []).map((r) => flatPath(r)),
    taxiways: (a.taxiways || []).map((r) => flatPath(r, false)),
    runways: (a.runways || []).map((r) => flatPath(r, false)),
    piers: (a.piers || []).map((r) => flatPath(r, false)),
  };
  hubPaths.set(data, h);
  return h;
}
function drawHubArea(ctx, data, vp, o, kind) {
  if (!data.area) return;
  const h = hubPrep(data);
  const b = h.bbox;
  if (!(b[0] <= vp.x1 && b[2] >= vp.x0 && b[1] <= vp.y1 && b[3] >= vp.y0)) return;
  const px = 1 / vp.s;
  ctx.save();
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  if (kind === "airport") {
    if (h.ring) {
      ctx.fillStyle = "rgba(188,184,170,.5)";
      ctx.fill(h.ring, "evenodd");
      ctx.strokeStyle = "rgba(84,78,66,.8)";
      ctx.lineWidth = 1.1 * px;
      ctx.stroke(h.ring);
    }
    ctx.fillStyle = "rgba(214,210,198,.85)";
    for (const p of h.aprons) ctx.fill(p, "evenodd");
    ctx.strokeStyle = "rgba(96,92,84,.85)";
    ctx.lineWidth = Math.max(0.9 * px, 0.03);
    for (const p of h.taxiways) ctx.stroke(p);
    ctx.fillStyle = "rgba(168,140,112,.95)";
    for (const p of h.terminals) ctx.fill(p, "evenodd");
    for (const p of h.runways) {
      ctx.strokeStyle = "rgba(52,50,48,.95)";
      ctx.lineWidth = Math.max(2.6 * px, 0.07);
      ctx.stroke(p);
      ctx.strokeStyle = "rgba(244,240,226,.9)";
      ctx.lineWidth = Math.max(0.7 * px, 0.012);
      ctx.setLineDash([6 * px, 6 * px]);
      ctx.stroke(p);
      ctx.setLineDash([]);
    }
  } else {
    // the industrial or free zone around the port: a lighter, hatched-looking area under the port itself
    for (const p of h.zones) {
      ctx.fillStyle = "rgba(150,132,104,.38)";
      ctx.fill(p, "evenodd");
      ctx.strokeStyle = "rgba(96,80,58,.75)";
      ctx.lineWidth = 1 * px;
      ctx.setLineDash([5 * px, 3 * px]);
      ctx.stroke(p);
      ctx.setLineDash([]);
    }
    for (const p of h.rings) {
      ctx.fillStyle = "rgba(108,100,92,.5)";
      ctx.fill(p, "evenodd");
      ctx.strokeStyle = "rgba(70,62,54,.8)";
      ctx.lineWidth = 1.1 * px;
      ctx.stroke(p);
    }
    ctx.strokeStyle = "rgba(226,214,184,.95)";
    ctx.lineWidth = Math.max(1.6 * px, 0.05);
    for (const p of h.piers) ctx.stroke(p);
  }
  ctx.restore();
}

// A seafront development (Al Mouj): the suburb outline in sand and white with its golf course, beach and name.
const devPaths = new WeakMap();
function drawDevelopment(ctx, d, vp, o) {
  let h = devPaths.get(d);
  if (!h) {
    const mk = (list) => (list || []).map((r) => flatPath(r));
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, sx = 0, sy = 0, n = 0;
    for (const r of d.rings || []) {
      for (let k = 0; k < r.length; k += 2) {
        x0 = Math.min(x0, r[k]); x1 = Math.max(x1, r[k]); y0 = Math.min(y0, r[k + 1]); y1 = Math.max(y1, r[k + 1]);
        sx += r[k]; sy += r[k + 1]; n++;
      }
    }
    h = { rings: mk(d.rings), golf: mk(d.golf), beach: mk(d.beach), bbox: [x0, y0, x1, y1], c: n ? [sx / n, sy / n] : null };
    devPaths.set(d, h);
  }
  const b = h.bbox;
  if (!(b[0] <= vp.x1 && b[2] >= vp.x0 && b[1] <= vp.y1 && b[3] >= vp.y0)) return;
  const px = 1 / vp.s;
  ctx.save();
  ctx.lineJoin = "round";
  for (const p of h.rings) {
    ctx.fillStyle = "rgba(240,232,208,.72)";
    ctx.fill(p, "evenodd");
    ctx.strokeStyle = "rgba(255,252,238,.95)";
    ctx.lineWidth = 2 * px;
    ctx.setLineDash([6 * px, 4 * px]);
    ctx.stroke(p);
    ctx.setLineDash([]);
  }
  for (const p of h.golf) {
    ctx.fillStyle = "rgba(96,150,84,.7)";
    ctx.fill(p, "evenodd");
  }
  for (const p of h.beach) {
    ctx.fillStyle = "rgba(246,236,200,.9)";
    ctx.fill(p, "evenodd");
  }
  if (h.c && o.Rpx >= 18) {
    ctx.font = `${Math.max(11, Math.min(16, o.Rpx * 0.3)) * px}px Georgia, serif`;
    ctx.textAlign = "center";
    ctx.lineWidth = 3 * px;
    ctx.strokeStyle = "rgba(250,246,230,.95)";
    ctx.strokeText(d.name, h.c[0], h.c[1]);
    ctx.fillStyle = "rgba(60,48,30,.95)";
    ctx.fillText(d.name, h.c[0], h.c[1]);
  }
  ctx.restore();
}

export function makeLayers(model, on, { tips = {}, app = null } = {}) {
  const m = model;
  const moved = (_it, html) => html;
  const ver = () => `v${m.version}`;
  const grid = () => m.w.grid;
  // While a lens colours the map, roads and rail fade so the data stays readable.
  const lensAlpha = (o) => (o.lens ? 0.55 : 1);

  const roads = {
    id: "roads", z: 55, minRpx: OVERVIEW_MIN_RPX,
    visible: () => !!on.roads && !!m.net && !m.vector,
    sig: ver,
    draw(ctx, vp, w, o) {
      ctx.globalAlpha = lensAlpha(o);
      drawRoads(ctx, m.net, vp, o);
    },
  };
  const rail = {
    id: "rail", z: 56, minRpx: OVERVIEW_MIN_RPX,
    visible: () => !!on.rail && !!m.net && !m.vector,
    sig: ver,
    draw(ctx, vp, w, o) {
      ctx.globalAlpha = lensAlpha(o);
      drawRail(ctx, m.net, vp, o);
    },
  };
  const protectedLand = {
    id: "protected", z: 57, minRpx: 3,
    visible: () => !!on.wonders && m.parks.length > 0,
    sig: ver,
    draw(ctx, vp, w, o) {
      if (o.lens) return; // a lens owns the hex colours
      drawProtected(ctx, m.parks, vp, o);
    },
  };
  const restricted = {
    id: "restricted", z: 58, minRpx: 3,
    visible: () => !!on.military && m.ranges.length > 0,
    sig: ver,
    draw(ctx, vp, w, o) {
      drawRestricted(ctx, m.ranges, vp, o);
    },
    hit(x, y, Rpx) {
      const cell = grid().cellAt(x, y);
      if (cell < 0) return null;
      // forts on top get their own hit first (higher z); here, the range whose hexes hold the pointer
      for (const r of m.ranges) if (r.cells.has(cell)) return { kind: "range", data: r.range };
      return null;
    },
    tooltip: (it) => tips.range?.(it.data, m) ?? null,
  };
  const hubAreas = {
    id: "hub-areas", z: 64, minRpx: 7,
    visible: () => !!on.hubs && (m.ports.some((p) => p.data.area) || m.airports.some((a) => a.data.area) || (m.developments || []).length > 0),
    sig: ver,
    draw(ctx, vp, w, o) {
      ctx.globalAlpha = lensAlpha(o);
      for (const d of m.developments || []) drawDevelopment(ctx, d, vp, o);
      for (const p of m.ports) drawHubArea(ctx, p.data, vp, o, "port");
      for (const a of m.airports) drawHubArea(ctx, a.data, vp, o, "airport");
    },
  };
  const hubs = {
    id: "hubs", z: 65, minRpx: 10,
    visible: () => !!on.hubs && (m.ports.length > 0 || m.airports.length > 0),
    sig: ver,
    list: (Rpx) => visibleSites(m, "hubs", [...m.ports, ...m.airports], Rpx),
    draw(ctx, vp, w, o) {
      drawSites(ctx, vp, o, hubs.list(o.Rpx), (it, size) => {
        if (it.kind === "port") drawPort(ctx, it.x, it.y, size, { tier: it.tier, type: it.data.type });
        else drawAirport(ctx, it.x, it.y, size, { tier: it.tier, planned: it.data.status === "planned" });
      });
    },
    warm(ctx, vp, w, o) { hubs.draw(ctx, vp, w, o); },
    hit: (x, y, Rpx) => hitSites(hubs.list(Rpx), x, y, Rpx, grid()),
    tooltip: (it) => moved(it, (it.kind === "port" ? tips.port?.(it.data, m) : tips.airport?.(it.data, m)) ?? null),
  };
  const forts = {
    id: "forts", z: 66, minRpx: 8,
    visible: () => !!on.military && m.installations.length > 0,
    sig: ver,
    list: (Rpx) => visibleSites(m, "forts", m.installations, Rpx),
    draw(ctx, vp, w, o) {
      drawSites(ctx, vp, o, forts.list(o.Rpx), (it, size) => {
        drawFort(ctx, it.fort, it.x, it.y, size, { tier: it.tier, joint: !!it.data.joint, muted: !!it.muted, coastal: it.coastal, airfield: !!it.airfield });
      });
    },
    warm(ctx, vp, w, o) { forts.draw(ctx, vp, w, o); },
    hit: (x, y, Rpx) => hitSites(forts.list(Rpx), x, y, Rpx, grid()),
    tooltip: (it) => moved(it, tips.fort?.(it.data, m) ?? null),
  };
  const wonders = {
    id: "wonders", z: 67, minRpx: 2.4,
    visible: () => !!on.wonders && m.wonders.length > 0,
    sig: ver,
    list: (Rpx) => visibleSites(m, "wonders", m.wonders, Rpx),
    draw(ctx, vp, w, o) {
      drawSites(ctx, vp, o, wonders.list(o.Rpx), (it, size) => {
        drawWonder(ctx, it.wkind, it.x, it.y, size, { variant: it.variant, motif: it.motif, rank: it.data.rank });
      });
    },
    warm(ctx, vp, w, o) { wonders.draw(ctx, vp, w, o); },
    hit: (x, y, Rpx) => hitSites(wonders.list(Rpx), x, y, Rpx, grid()),
    tooltip: (it) => moved(it, tips.wonder?.(it.data, m) ?? null),
  };
  const trade = {
    id: "trade", z: 85, minRpx: 2,
    visible: () => !!on.trade && m.routes.length > 0,
    sig: () => `${ver()}|${app?.mode || ""}|${app?.advisors?.current || ""}`,
    list: (Rpx) => (Rpx >= 8 || (app?.mode === "advisor" && app?.advisors?.current === "commerce"))
      ? m.routes : m.routes.slice(0, OVERVIEW_ROUTES),
    draw(ctx, vp, w, o) {
      const routes = trade.list(o.Rpx);
      drawTradeRoutes(ctx, routes, vp, o, { overview: routes.length < m.routes.length });
    },
    hit: (x, y, Rpx) => {
      const rt = hitRoute(trade.list(Rpx), x, y, Rpx, Rpx / grid().R);
      return rt ? { kind: "route", data: rt } : null;
    },
    tooltip: (it) => tips.route?.(it.data, m) ?? null,
  };

  // Name plates under the forts (major ones, close in) and wonders, laid out together in one pass (wonders first, by
  // rank), so no two overlap; each keeps clear of where city banners stand and, in the City View, of the hexes that
  // hold a district plaque.
  const cvKey = () => {
    const cv = app?.cityView;
    const city = cv?.city;
    if (!city) return "";
    const mm = cv.model;
    return `${city.id}:${(mm?.placed || []).length}:${(mm?.inCity || []).length}`;
  };
  const plates = {
    id: "plates", z: 68, minRpx: 30,
    visible: () => (!!on.wonders && m.wonders.length > 0) || (!!on.military && m.installations.length > 0),
    sig: () => `v${m.version}|${on.wonders ? 1 : 0}${on.military ? 1 : 0}|${cvKey()}`,
    draw(ctx, vp, w, o) {
      const list = [];
      if (on.wonders) list.push(...wonders.list(o.Rpx));
      if (on.military && o.Rpx >= 60) list.push(...forts.list(o.Rpx).filter((it) => it.tier === "major"));
      if (list.length) plaques(ctx, vp, o, list);
    },
  };

  // Screen rects (css px) where banner plates stand: a box above each sizeable city tile. Banners are drawn over the
  // static map every frame and depend on hover, so this is a conservative stand-in rather than their exact boxes.
  function bannerRects(o, vp) {
    const out = [];
    const floor = o.Rpx < 40 ? 1e5 : o.Rpx < 70 ? 4e4 : 0;
    const pad = 2 * m.w.grid.R;
    for (const [cell, city] of m.w.cityByCell) {
      if (!(city.population >= floor)) continue;
      const x = m.w.grid.cx(cell), y = m.w.grid.cy(cell);
      if (x < vp.x0 - pad || x > vp.x1 + pad || y < vp.y0 - pad || y > vp.y1 + pad) continue;
      const [sx, sy] = o.toScreen(x, y);
      const half = Math.min(110, 40 + String(city.name || "").length * 4);
      out.push([sx - half, sy - o.Rpx * 0.75 - (o.Rpx > 24 ? 52 : 30), sx + half, sy - o.Rpx * 0.35]);
    }
    return out;
  }

  function districtCells() {
    const mm = app?.cityView?.city ? app.cityView.model : null;
    const out = new Set();
    if (!mm) return out;
    for (const d of mm.placed || []) if (d && d.cell != null) out.add(d.cell);
    if ((mm.inCity || []).length && mm.city?.cell != null) out.add(mm.city.cell);
    return out;
  }

  // Name plates under the sites (screen space), skipping any that would overlap one already placed or a banner.
  function plaques(ctx, vp, o, list) {
    o.screen();
    const busy = districtCells();
    const placed = bannerRects(o, vp);
    // In the City View, the open metro's hexes carry district plaques, yield chips and site labels (drawn over the
    // map each frame), so no fort or wonder plate may stand on them: the dock lists those sites instead.
    const mm = app?.cityView?.city ? app.cityView.model : null;
    for (const tile of mm?.tiles || []) {
      if (tile?.x == null || tile?.y == null) continue;
      const [hx, hy] = o.toScreen(tile.x, tile.y);
      placed.push([hx - o.Rpx * 0.95, hy - o.Rpx, hx + o.Rpx * 0.95, hy + o.Rpx * 1.05]);
    }
    const scale = Math.min(1.2, 0.85 + o.Rpx / 200);
    const g = m.w.grid;
    const [ex0, ey0] = o.toScreen(vp.x0, vp.y0);
    const [ex1, ey1] = o.toScreen(vp.x1, vp.y1);
    const edge = [ex0, ey0, ex1, ey1];
    for (const it of list) {
      if (!inVp(it, vp, 0)) continue;
      if (busy.size && (busy.has(it.drawCell) || busy.has(g.cellAt(it.x, it.y)))) continue;
      const [sx, sy] = o.toScreen(it.x, it.y);
      const size = siteSize(it, o.Rpx);
      // wonders.json names are translated data; a fort plate is its garrison town's name.
      const raw = it.data.short || it.data.name || "";
      const text = raw && it.kind !== "fort" ? t(raw) : raw;
      if (!text) continue;
      const kind = it.kind === "fort" ? "fort" : it.wkind;
      const y = sy + size * 0.42;
      const box = drawPlaque(ctx, text, sx, y, { kind, scale, measureOnly: true });
      if (placed.some((p) => box[0] < p[2] && p[0] < box[2] && box[1] < p[3] && p[1] < box[3])) continue;
      // A plate that would run off the drawn area is left out, never cut.
      if (box[0] < edge[0] || box[1] < edge[1] || box[2] > edge[2] || box[3] > edge[3]) continue;
      placed.push(box);
      drawPlaque(ctx, text, sx, y, { kind, scale });
    }
    o.world();
  }

  return [roads, rail, protectedLand, restricted, hubAreas, hubs, forts, wonders, plates, trade];
}
