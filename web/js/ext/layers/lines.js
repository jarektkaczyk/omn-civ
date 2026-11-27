// Roads and railways as true lines (roadnet.json, map km), drawn at every zoom: motorways and trunk roads wider than
// primary roads, a dark casing under a pale surface; railways as a dark bed with a steel line. When the lines are
// loaded the hex-link roads of the model stand down (model.vector), so roads do not wave between hex centres.
const strokeLine = (p, pts) => {
  p.moveTo(pts[0], pts[1]);
  for (let k = 2; k < pts.length; k += 2) p.lineTo(pts[k], pts[k + 1]);
};
const boxOf = (pts) => {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let k = 0; k < pts.length; k += 2) {
    if (pts[k] < x0) x0 = pts[k];
    if (pts[k] > x1) x1 = pts[k];
    if (pts[k + 1] < y0) y0 = pts[k + 1];
    if (pts[k + 1] > y1) y1 = pts[k + 1];
  }
  return [x0, y0, x1, y1];
};
const outside = (b, vp) => b[2] < vp.x0 || b[0] > vp.x1 || b[3] < vp.y0 || b[1] > vp.y1;

export function installLines(app, model, on) {
  let roads = [], rails = [];
  const prep = (d) => {
    roads = (d?.road_lines || []).map((L) => ({ ...L, box: boxOf(L.pts) }));
    rails = (d?.rail_lines || []).map((L) => ({ ...L, box: boxOf(L.pts) }));
    if (roads.length || rails.length) model.vector = true;
    app.invalidate();
  };
  (app.data.roadnet !== undefined ? Promise.resolve(app.data.roadnet) : app.loadData("roadnet")).then(prep, () => {});

  app.registerStaticLayer({
    id: "road-lines", z: 55, minRpx: 0.4,
    visible: () => !!on.roads && roads.length > 0,
    sig: () => `r${roads.length}${on.roads ? 1 : 0}`,
    draw(ctx, vp, w, o) {
      const s = vp.s;
      ctx.globalAlpha = o.lens ? 0.55 : 1;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      for (const cls of [1, 0]) {
        const wpx = cls === 0 ? Math.max(1.3, Math.min(7, o.Rpx * 0.16)) : Math.max(0.8, Math.min(4.5, o.Rpx * 0.09));
        const path = new Path2D();
        for (const L of roads) {
          if (L.cls !== cls || outside(L.box, vp)) continue;
          strokeLine(path, L.pts);
        }
        ctx.strokeStyle = "rgba(70,58,40,.75)";
        ctx.lineWidth = (wpx + 1.6) / s;
        ctx.stroke(path);
        ctx.strokeStyle = cls === 0 ? "#f0e6c8" : "#e4d8b6";
        ctx.lineWidth = wpx / s;
        ctx.stroke(path);
      }
      ctx.globalAlpha = 1;
    },
  });
  app.registerStaticLayer({
    id: "rail-lines", z: 56, minRpx: 0.4,
    visible: () => !!on.rail && rails.length > 0,
    sig: () => `l${rails.length}${on.rail ? 1 : 0}`,
    draw(ctx, vp, w, o) {
      const s = vp.s;
      ctx.globalAlpha = o.lens ? 0.7 : 1;
      ctx.lineCap = "butt";
      ctx.lineJoin = "round";
      for (const tier of [1, 0]) {
        const wpx = tier === 0 ? Math.max(1.4, Math.min(6, o.Rpx * 0.12)) : Math.max(1, Math.min(4, o.Rpx * 0.08));
        const path = new Path2D();
        for (const L of rails) {
          if (L.tier !== tier || outside(L.box, vp)) continue;
          strokeLine(path, L.pts);
        }
        ctx.strokeStyle = "rgba(30,34,40,.9)";
        ctx.lineWidth = (wpx + 1.8) / s;
        ctx.stroke(path);
        ctx.strokeStyle = tier === 0 ? "#8f4a3c" : "#7a7f88";
        ctx.lineWidth = wpx / s;
        ctx.stroke(path);
        if (o.Rpx > 10) {
          ctx.strokeStyle = "rgba(255,255,255,.7)";
          ctx.lineWidth = Math.max(0.6, wpx * 0.3) / s;
          ctx.setLineDash([6 / s, 6 / s]);
          ctx.stroke(path);
          ctx.setLineDash([]);
        }
      }
      ctx.globalAlpha = 1;
    },
  });
}
