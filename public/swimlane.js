// Swimlane renderer for a parsed process map. Pure function: map -> SVG string.
export function swimlaneSVG(map, opts = {}) {
  const NS = 14;                       // base font size
  const COLW = 236, NODEW = 172, NODEH = 88, LANEPAD = 20, HEADW = 118, TOP = 16, GAP = 14;
  const PALETTE = [
    ["#eef3fb", "#4f73ad"], ["#eef7f1", "#3f8763"], ["#fbf3e8", "#b07a2e"], ["#f5eefa", "#7d5ca6"],
    ["#fbeef0", "#ad5566"], ["#eaf5f6", "#3d8790"], ["#f4f2ea", "#80784f"], ["#f0f0f2", "#6b6e74"],
  ];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const mins = (m) => m == null ? null : (m >= 480 && m % 480 === 0 ? `${m / 480}d` : m >= 60 && m % 60 === 0 ? `${m / 60}h` : `${Math.round(m)}m`);
  const num = (n) => Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 });
  const steps = map.steps, byId = new Map(steps.map((s) => [s.id, s]));
  const edges = map.edges.filter((e) => byId.has(e.from) && byId.has(e.to));
  const rank = opts.rank ? new Map(opts.rank.steps.map((s) => [s.id, s])) : null;
  const hot = new Set(opts.highlight || []);

  // Back edges via DFS from starts, then longest-path columns on the rest.
  const out = new Map(steps.map((s) => [s.id, []]));
  edges.forEach((e, i) => out.get(e.from).push([e.to, i]));
  const state = new Map(), back = new Set();
  const starts = steps.filter((s) => s.kind === "start").map((s) => s.id);
  const roots = starts.length ? starts : [steps[0].id];
  const dfs = (u) => { state.set(u, 1); for (const [v, i] of out.get(u)) { if (state.get(v) === 1) back.add(i); else if (!state.has(v)) dfs(v); } state.set(u, 2); };
  roots.forEach(dfs); steps.forEach((s) => { if (!state.has(s.id)) dfs(s.id); });
  const col = new Map(steps.map((s) => [s.id, 0]));
  for (let pass = 0; pass < steps.length; pass++) {
    let changed = false;
    edges.forEach((e, i) => { if (!back.has(i) && col.get(e.to) < col.get(e.from) + 1) { col.set(e.to, col.get(e.from) + 1); changed = true; } });
    if (!changed) break;
  }

  // Lanes in the order work first reaches them.
  const order = [], seen = new Set();
  const seeLane = (id) => { const w = byId.get(id).who || "Unassigned"; if (!seen.has(w)) { seen.add(w); order.push(w); } };
  [...steps].sort((a, b) => col.get(a.id) - col.get(b.id)).forEach((s) => seeLane(s.id));
  // Sub-rows when two steps share a lane and a column.
  const slot = new Map(), laneRows = new Map(order.map((w) => [w, 1]));
  const used = new Map();
  for (const s of [...steps].sort((a, b) => col.get(a.id) - col.get(b.id))) {
    const w = s.who || "Unassigned", key = `${w}|${col.get(s.id)}`;
    const k = used.get(key) || 0; used.set(key, k + 1); slot.set(s.id, k);
    laneRows.set(w, Math.max(laneRows.get(w), k + 1));
  }
  const laneY = new Map(); let y = TOP;
  for (const w of order) { laneY.set(w, y); y += laneRows.get(w) * (NODEH + GAP) - GAP + LANEPAD * 2; }
  const H = y + 30;
  const ncol = Math.max(...steps.map((s) => col.get(s.id))) + 1;
  const W = HEADW + ncol * COLW + 24;
  const pos = new Map();
  for (const s of steps) {
    const w = s.who || "Unassigned";
    pos.set(s.id, { x: HEADW + col.get(s.id) * COLW + (COLW - NODEW) / 2, y: laneY.get(w) + LANEPAD + slot.get(s.id) * (NODEH + GAP) });
  }

  const parts = [];
  parts.push(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="system-ui,-apple-system,Segoe UI,Roboto,sans-serif" role="img" aria-label="${esc(map.title || "Process map")}">`);
  parts.push(`<defs>
    <marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#7d8187"/></marker>
    <marker id="ahh" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#c2571b"/></marker>
    <filter id="sh" x="-10%" y="-10%" width="120%" height="140%"><feDropShadow dx="0" dy="1.5" stdDeviation="2" flood-color="#1b1d1f" flood-opacity=".12"/></filter>
    <filter id="glow" x="-20%" y="-20%" width="140%" height="160%"><feDropShadow dx="0" dy="0" stdDeviation="5" flood-color="#1f6f52" flood-opacity=".45"/></filter>
  </defs>`);
  // Lane bands.
  order.forEach((w, i) => {
    const [fill, stroke] = PALETTE[i % PALETTE.length];
    const ly = laneY.get(w), lh = laneRows.get(w) * (NODEH + GAP) - GAP + LANEPAD * 2;
    parts.push(`<rect x="6" y="${ly}" width="${W - 12}" height="${lh}" rx="14" fill="${fill}" stroke="${stroke}" stroke-opacity=".35"/>`);
    parts.push(`<rect x="6" y="${ly}" width="${HEADW - 14}" height="${lh}" rx="14" fill="${stroke}" fill-opacity=".12"/>`);
    const words = esc(w).toUpperCase().split(/\s+/);
    const lines = []; let cur = "";
    for (const wd of words) { if ((cur + " " + wd).trim().length > 12 && cur) { lines.push(cur); cur = wd; } else cur = (cur + " " + wd).trim(); }
    if (cur) lines.push(cur);
    const ty = ly + lh / 2 - (lines.length - 1) * 8;
    lines.forEach((ln, j) => parts.push(`<text x="${(HEADW - 8) / 2 + 2}" y="${ty + j * 16 + 4}" text-anchor="middle" font-size="11.5" font-weight="700" letter-spacing=".08em" fill="${stroke}">${ln}</text>`));
  });
  // Edges under nodes.
  const labels = [];
  edges.forEach((e, i) => {
    const a = pos.get(e.from), b = pos.get(e.to);
    const hand = e.handoff, isBack = back.has(i);
    let d, mx, my;
    if (isBack) {
      const sx = a.x + NODEW / 2, sy = a.y + NODEH, tx = b.x + NODEW / 2, ty = b.y + NODEH;
      const dip = Math.max(sy, ty) + 34;
      d = `M${sx},${sy} C${sx},${dip} ${tx},${dip} ${tx},${ty + 2}`;
      mx = (sx + tx) / 2; my = dip - 8;
    } else {
      const sx = a.x + NODEW, sy = a.y + NODEH / 2, tx = b.x - 2, ty = b.y + NODEH / 2;
      const dx = Math.max(36, (tx - sx) / 2);
      d = `M${sx},${sy} C${sx + dx},${sy} ${tx - dx},${ty} ${tx},${ty}`;
      const T = Math.abs(ty - sy) > NODEH ? 0.3 : 0.5, u = 1 - T;
      const bz = (p0, p1, p2, p3) => u * u * u * p0 + 3 * u * u * T * p1 + 3 * u * T * T * p2 + T * T * T * p3;
      mx = bz(sx, sx + dx, tx - dx, tx); my = bz(sy, sy, ty, ty);
    }
    parts.push(`<path d="${d}" fill="none" stroke="${hand ? "#c2571b" : "#8d9196"}" stroke-width="${hand ? 2.2 : 1.7}" ${hand ? 'stroke-dasharray="6 4"' : ""} marker-end="url(#${hand ? "ahh" : "ah"})"/>`);
    const txt = [e.label, e.volume_per_month ? `${num(e.volume_per_month)}/mo` : null].filter(Boolean).join(" · ");
    if (txt) labels.push({ x: mx, y: my, txt });
  });
  // Nodes.
  const wrap = (t, n) => { const ws = String(t).split(/\s+/); const ls = []; let c = ""; for (const w of ws) { if ((c + " " + w).trim().length > n && c) { ls.push(c); c = w; } else c = (c + " " + w).trim(); } if (c) ls.push(c); return ls.length > 2 ? [ls[0], ls.slice(1).join(" ").slice(0, n - 1) + "…"] : ls; };
  for (const s of steps) {
    const p = pos.get(s.id), r = rank?.get(s.id);
    let fill = "#ffffff", stroke = "#c3c6cb", ink = "#1b1d1f", sub = "#5d6166", badge = "rgba(0,0,0,.06)";
    if (s.kind === "start" || s.kind === "end") { fill = "#2b2f33"; stroke = "#2b2f33"; ink = "#ffffff"; sub = "#c9ccd1"; badge = "rgba(255,255,255,.16)"; }
    else if (r?.mode === "assist") { fill = "#fdf0de"; stroke = "#b8741f"; ink = "#4a2c06"; sub = "#7a5a2e"; }
    else if (r?.mode === "automate") { fill = "#e3f1ea"; stroke = "#1f6f52"; ink = "#103326"; sub = "#3f6656"; }
    const isHot = hot.has(s.id);
    const rx = s.kind === "start" || s.kind === "end" ? NODEH / 2 : 12;
    parts.push(`<g filter="url(#${isHot ? "glow" : "sh"})"><rect x="${p.x}" y="${p.y}" width="${NODEW}" height="${NODEH}" rx="${rx}" fill="${fill}" stroke="${stroke}" stroke-width="${isHot ? 3 : 1.5}"/></g>`);
    if (s.kind === "decision") parts.push(`<path d="M${p.x + NODEW - 18},${p.y + 8} l8,8 l-8,8 l-8,-8 z" fill="none" stroke="${stroke}" stroke-width="1.5"/>`);
    const pad = s.kind === "start" || s.kind === "end" ? 22 : 13;
    parts.push(`<rect x="${p.x + pad}" y="${p.y + 10}" width="${8 + s.id.length * 7}" height="16" rx="4" fill="${badge}"/>`);
    parts.push(`<text x="${p.x + pad + 4}" y="${p.y + 22}" font-size="10.5" font-weight="700" font-family="ui-monospace,Menlo,Consolas,monospace" fill="${sub}">${esc(s.id)}</text>`);
    if (r && r.score != null && s.kind === "task") parts.push(`<text x="${p.x + NODEW - 12}" y="${p.y + 22}" text-anchor="end" font-size="10.5" font-weight="700" fill="${stroke}">${r.mode === "assist" ? "assist" : "fit " + Math.round(r.score)}</text>`);
    wrap(s.name, s.kind === "start" || s.kind === "end" ? 18 : 22).forEach((ln, j) => parts.push(`<text x="${p.x + pad}" y="${p.y + 44 + j * 17}" font-size="${NS - 0.5}" font-weight="600" fill="${ink}">${esc(ln)}</text>`));
    const facts = [];
    if (s.work_min != null) facts.push(`${mins(s.work_min)} work`);
    if (s.wait_min != null) facts.push(`waits ${mins(s.wait_min)}`);
    if (s.volume_per_month != null) facts.push(`${num(s.volume_per_month)}/mo`);
    if (facts.length) parts.push(`<text x="${p.x + pad}" y="${p.y + NODEH - 11}" font-size="11" fill="${sub}">${esc(facts.join(" · "))}</text>`);
  }
  // Edge labels on top.
  const placed = [];
  for (const l of labels) {
    const w = l.txt.length * 6.3 + 14;
    for (let k = 0; k < 8 && placed.some((q) => Math.abs(q.x - l.x) < (q.w + w) / 2 + 4 && Math.abs(q.y - l.y) < 21); k++) l.y += 22;
    placed.push({ x: l.x, y: l.y, w });
    parts.push(`<rect x="${l.x - w / 2}" y="${l.y - 10}" width="${w}" height="19" rx="9.5" fill="#ffffff" stroke="#d6d3cc"/>`);
    parts.push(`<text x="${l.x}" y="${l.y + 4}" text-anchor="middle" font-size="11" fill="#44484d">${esc(l.txt)}</text>`);
  }
  parts.push("</svg>");
  return { svg: parts.join(""), width: W, height: H };
}
