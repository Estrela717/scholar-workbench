/** Deterministic citation map. Coordinates are independent of screen size and persist on selection. */
export const palette = {
  基石: "#106858",
  桥接: "#967144",
  相关: "#5364a0",
  衍生: "#5486a0",
  孤立: "#84959c",
};
export const sortRank = (a, b) =>
  b.score - a.score ||
  b.in_degree - a.in_degree ||
  a.title.localeCompare(b.title);
export function compactName(p) {
  if (/^([a-z]{2,8}-[0-9]+)\.pdf$/i.test(p.filename))
    return p.filename.slice(0, -4).toUpperCase();
  const title = p.title.replace(/^A[n]?\s+/, "");
  const prefix = title.split(/[:：]/)[0].trim();
  if (prefix.length <= 16) return prefix;
  const acronym = prefix.match(
    /\b(?=[A-Za-z0-9-]*[A-Z])(?=[A-Za-z0-9-]*[A-Z][a-z0-9-]*[A-Z])[a-zA-Z][a-zA-Z0-9-]{1,12}\b/,
  );
  if (acronym) return acronym[0];
  const clipped = prefix.slice(0, 15).replace(/\s+\w*$/, "");
  return clipped.length > 4 ? clipped + "…" : prefix.slice(0, 13) + "…";
}

export function layout(nodes, edges, timeline = false) {
  const sorted = [...nodes].sort(sortRank);
  const years = [...new Set(sorted.map((p) => p.year || "未标注"))].sort();
  const cols = new Map(
    years.map((y) => [y, sorted.filter((n) => (n.year || "未标注") === y)]),
  );
  const h = timeline
    ? Math.max(
        600,
        Math.max(...Array.from(cols.values(), (r) => r.length)) * 86 + 100,
      )
    : Math.max(610, Math.ceil(sorted.length / 7) * 115 + 45);
  const w = timeline
    ? Math.max(890, years.length * 150)
    : Math.max(890, Math.ceil(Math.sqrt(sorted.length)) * 142);
  const cx = w / 2,
    cy = h / 2;
  const seen = new Map();
  const pts = sorted.map((p, i) => {
    const name = compactName(p);
    seen.set(name, (seen.get(name) || 0) + 1);
    const desc = seen.get(name) > 1 ? name + " " + seen.get(name) : name;
    const radius = 8 + 15 * Math.sqrt(p.score / (sorted[0]?.score || 1));
    if (timeline) {
      const col = cols.get(p.year || "未标注");
      return {
        ...p,
        x: ((years.indexOf(p.year || "未标注") + 0.5) * w) / years.length,
        y: 55 + ((col.indexOf(p) + 0.5) * (h - 75)) / col.length,
        radius,
        desc,
      };
    }
    // Golden-angle seeding avoids a central pile as more papers enter the graph.
    const theta = i * 2.3999632297 - 0.72,
      r = i ? Math.sqrt((i + 0.4) / sorted.length) : 0;
    const px = cx + Math.cos(theta) * r * (cx - 50),
      py = cy + Math.sin(theta) * r * (cy - 44);
    return { ...p, x: px, y: py, px, py, radius, desc };
  });
  const index = new Map(pts.map((p) => [p.id, p]));
  if (!timeline && pts.length > 1) {
    // Attraction by citations, then rectangular collision relaxation for legible labels.
    for (let t = 0; t < 160; t++) {
      if (t < 80 && pts.length < 120) {
        for (const e of edges) {
          const a = index.get(e.source),
            b = index.get(e.target);
          if (!a || !b) continue;
          const d = Math.hypot(a.x - b.x, a.y - b.y) || 1;
          if (d < 180) continue;
          const ux = (0.009 * (a.x - b.x) * (d - 180)) / d,
            uy = (0.009 * (a.y - b.y) * (d - 180)) / d;
          a.x -= ux;
          a.y -= uy;
          b.x += ux;
          b.y += uy;
        }
      }
      for (let i = 0; i < pts.length; i++) {
        const a = pts[i];
        if (t < 100) {
          a.x += (a.px - a.x) * 0.054;
          a.y += (a.py - a.y) * 0.054;
        }
        for (let j = i + 1; j < pts.length; j++) {
          const b = pts[j],
            dx = b.x - a.x,
            dy = b.y - a.y;
          const mx = 12 + Math.max(78, (a.desc.length + b.desc.length) * 3.9),
            my = 39 + a.radius + b.radius;
          const vx = mx - Math.abs(dx),
            vy = my - Math.abs(dy);
          if (vx <= 0 || vy <= 0) continue;
          if (vx / mx < vy / my) {
            const dv = (dx >= 0 ? 1 : -1) * vx * 0.52;
            b.x += dv;
            a.x -= dv;
          } else {
            const dv = (dy >= 0 ? 1 : -1) * vy * 0.52;
            b.y += dv;
            a.y -= dv;
          }
        }
        a.x = Math.min(w - 74, Math.max(74, a.x));
        a.y = Math.min(h - 58, Math.max(33, a.y));
      }
    }
  }
  const lines = edges.flatMap((e, i) => {
    const a = index.get(e.source),
      b = index.get(e.target);
    if (!a || !b) return [];
    const angle = Math.atan2(b.y - a.y, b.x - a.x);
    const x = a.x + Math.cos(angle) * (a.radius + 2),
      y = a.y + Math.sin(angle) * (a.radius + 2);
    const tx = b.x - Math.cos(angle) * (b.radius + 5),
      ty = b.y - Math.sin(angle) * (b.radius + 5);
    const curve = ((i % 3) - 1) * 0.07 + 0.09;
    const d =
      "M" +
      x +
      " " +
      y +
      " Q" +
      ((x + tx) / 2 - (ty - y) * curve) +
      " " +
      ((y + ty) / 2 + (tx - x) * curve) +
      " " +
      tx +
      " " +
      ty;
    return [{ ...e, d }];
  });
  return { pts, lines, w, h, years };
}
