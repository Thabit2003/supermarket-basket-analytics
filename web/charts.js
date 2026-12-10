/*
  charts.js: every chart on the site, drawn by hand as SVG (or plain page elements).
  No chart library: nothing to download, nothing to trust, every line can be explained.
  Written with AI assistance, then reviewed and tested by the author.

  Contents: lineChart, sparkline, ring, barList, columnChart, calendarChart, heatmap,
  treemap, network.
*/
import { el, svg, clear, fmt, uid, hover, showTip, hideTip, niceRange, reduceMotion } from "./core.js";

function gradient(defs, id, top, bottom, topOpacity, bottomOpacity, vertical = true) {
  const g = svg("linearGradient", { id, x1: 0, y1: 0, x2: vertical ? 0 : 1, y2: vertical ? 1 : 0 });
  g.appendChild(svg("stop", { offset: "0%", "stop-color": top, "stop-opacity": topOpacity }));
  g.appendChild(svg("stop", { offset: "100%", "stop-color": bottom, "stop-opacity": bottomOpacity }));
  defs.appendChild(g);
}

// ================================================================ line chart with a hover crosshair
// data = [{label, value}]; o = {unit, zero, label}
export function lineChart(box, data, o = {}) {
  const W = 780, H = 290, m = { l: 56, r: 24, t: 18, b: 32 };
  const values = data.map((d) => d.value);
  const range = niceRange(o.zero === false ? Math.min(...values) : 0, Math.max(...values), 4);
  const innerW = W - m.l - m.r;
  const x = (i) => m.l + (data.length === 1 ? innerW / 2 : (i * innerW) / (data.length - 1));
  const y = (v) => H - m.b - ((v - range.lo) / (range.hi - range.lo || 1)) * (H - m.t - m.b);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": o.label || "Line chart" });
  const defs = svg("defs"), fillId = uid("area"), lineId = uid("line");
  gradient(defs, fillId, "var(--data)", "var(--data)", 0.32, 0);
  gradient(defs, lineId, "var(--data-light)", "var(--accent)", 1, 1, false);
  s.appendChild(defs);

  for (let v = range.lo; v <= range.hi + range.step / 1000; v += range.step) {
    s.appendChild(svg("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), class: "grid-line", "stroke-dasharray": v === range.lo ? "" : "2 5" }));
    s.appendChild(svg("text", { x: m.l - 10, y: y(v) + 4, "text-anchor": "end" }, fmt(v, 2)));
  }
  const every = Math.max(1, Math.ceil(data.length / 8));
  data.forEach((d, i) => { if (i % every === 0) s.appendChild(svg("text", { x: x(i), y: H - 8, "text-anchor": "middle" }, d.label)); });

  const points = data.map((d, i) => `${x(i)},${y(d.value)}`);
  s.appendChild(svg("path", { d: `M${x(0)},${y(range.lo)} L${points.join(" L")} L${x(data.length - 1)},${y(range.lo)} Z`, fill: `url(#${fillId})`, class: "fade-in" }));
  s.appendChild(svg("path", { d: "M" + points.join(" L"), fill: "none", stroke: `url(#${lineId})`, "stroke-width": 3, "stroke-linejoin": "round", "stroke-linecap": "round", pathLength: 1, class: "draw" }));
  const last = data.length - 1;
  s.appendChild(svg("circle", { cx: x(last), cy: y(data[last].value), r: 5, fill: "var(--accent)", stroke: "var(--solid)", "stroke-width": 2.5, class: "fade-in" }));

  const focus = svg("g", { style: "display:none" });
  const guide = svg("line", { y1: m.t, y2: H - m.b, stroke: "var(--faint)", "stroke-opacity": .6, "stroke-dasharray": "3 4" });
  const dot = svg("circle", { r: 6, fill: "var(--data)", stroke: "var(--solid)", "stroke-width": 3 });
  focus.appendChild(guide); focus.appendChild(dot); s.appendChild(focus);

  const overlay = svg("rect", { x: m.l, y: m.t, width: innerW, height: H - m.t - m.b, fill: "transparent" });
  overlay.addEventListener("mousemove", (event) => {
    const rect = s.getBoundingClientRect(), px = ((event.clientX - rect.left) / rect.width) * W;
    const i = Math.max(0, Math.min(last, Math.round(((px - m.l) / innerW) * last)));
    focus.style.display = "";
    guide.setAttribute("x1", x(i)); guide.setAttribute("x2", x(i)); dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(data[i].value));
    showTip(event, [data[i].label, `${o.unit || "Value"}: ${fmt(data[i].value)}`]);
  });
  overlay.addEventListener("mouseleave", () => { focus.style.display = "none"; hideTip(); });
  s.appendChild(overlay);
  box.appendChild(s);
}

// ================================================================ tiny line for a card corner. values = [numbers]
export function sparkline(values, o = {}) {
  const W = 100, H = 40, top = Math.max(...values), low = o.zero ? 0 : Math.min(...values), span = top - low || 1;
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", class: "spark", "aria-hidden": "true" });
  const defs = svg("defs"), id = uid("sp");
  gradient(defs, id, "var(--data)", "var(--data)", 0.35, 0); s.appendChild(defs);
  const pts = values.map((v, i) => `${(i / Math.max(1, values.length - 1)) * W},${H - 4 - ((v - low) / span) * (H - 12)}`);
  s.appendChild(svg("path", { d: `M0,${H} L${pts.join(" L")} L${W},${H} Z`, fill: `url(#${id})` }));
  s.appendChild(svg("path", { d: "M" + pts.join(" L"), fill: "none", stroke: "var(--data)", "stroke-width": 1.8, "vector-effect": "non-scaling-stroke", "stroke-linejoin": "round", pathLength: 1, class: "draw" }));
  return s;
}

// ================================================================ a ring showing a percentage
export function ring(percent) {
  const r = 22, c = 2 * Math.PI * r;
  const s = svg("svg", { viewBox: "0 0 54 54", class: "ring", role: "img", "aria-label": `${percent} percent` });
  const defs = svg("defs"), id = uid("rg"); gradient(defs, id, "var(--accent)", "var(--accent2)", 1, 1, false); s.appendChild(defs);
  s.appendChild(svg("circle", { cx: 27, cy: 27, r, fill: "none", stroke: "var(--line)", "stroke-width": 6 }));
  const arc = svg("circle", { cx: 27, cy: 27, r, fill: "none", stroke: `url(#${id})`, "stroke-width": 6, "stroke-linecap": "round",
                              "stroke-dasharray": c, "stroke-dashoffset": reduceMotion() ? c * (1 - percent / 100) : c, transform: "rotate(-90 27 27)" });
  s.appendChild(arc);
  if (!reduceMotion()) requestAnimationFrame(() => requestAnimationFrame(() => {
    arc.style.transition = "stroke-dashoffset 1.2s cubic-bezier(.2,.8,.2,1)"; arc.setAttribute("stroke-dashoffset", c * (1 - percent / 100));
  }));
  return s;
}

// ================================================================ horizontal bars. rows = [{label, value, lines, onClick}]
export function barList(box, rows, o = {}) {
  const top = Math.max(1, ...rows.map((r) => r.value)), list = el("div", "", "bars");
  rows.forEach((row, i) => {
    const line = el("div", "", "bar-row" + (row.onClick ? " click" : ""));
    line.setAttribute("style", `--i:${i}`);
    line.appendChild(el("div", row.label, "bar-label"));
    const track = el("div", "", "bar-track"), fill = el("div", "", "bar-fill");
    fill.style.width = Math.max(0.5, (row.value / top) * 100) + "%"; fill.style.setProperty("--i", i);
    track.appendChild(fill); line.appendChild(track);
    line.appendChild(el("div", (o.format || fmt)(row.value), "bar-value"));
    hover(line, () => row.lines || [row.label, (o.format || fmt)(row.value)]);
    if (row.onClick) line.addEventListener("click", () => { hideTip(); row.onClick(); });
    list.appendChild(line);
  });
  box.appendChild(list);
}

// ================================================================ vertical columns. rows = [{label, value, lines}]
export function columnChart(box, rows, o = {}) {
  const W = 580, H = 260, m = { l: 12, r: 12, t: 26, b: 44 };
  const top = Math.max(1, ...rows.map((r) => r.value)), slot = (W - m.l - m.r) / rows.length, width = Math.min(48, slot * 0.7);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": o.label || "Column chart" });
  const defs = svg("defs"), id = uid("col"); gradient(defs, id, "var(--data-light)", "var(--data)", 1, 1); s.appendChild(defs);
  s.appendChild(svg("line", { x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b, class: "axis" }));
  rows.forEach((row, i) => {
    const h = (row.value / top) * (H - m.t - m.b), cx = m.l + slot * i + slot / 2;
    const bar = svg("rect", { x: cx - width / 2, y: H - m.b - h, width, height: Math.max(h, 1.5), rx: 6, fill: `url(#${id})`, class: "grow", style: `--i:${i}` });
    hover(bar, () => row.lines || [row.label, fmt(row.value)]);
    s.appendChild(bar);
    s.appendChild(svg("text", { x: cx, y: H - m.b - h - 8, "text-anchor": "middle", class: "ink fade-in" }, fmt(row.value)));
    s.appendChild(svg("text", { x: cx, y: H - m.b + 18, "text-anchor": "middle" }, row.label));
  });
  if (o.axis) s.appendChild(svg("text", { x: W / 2, y: H - 4, "text-anchor": "middle" }, o.axis));
  box.appendChild(s);
}

// ================================================================ calendar heatmap: one square per day
export function calendarChart(box, daily) {
  if (!daily.length) { box.appendChild(el("div", "No days to show.", "note")); return; }
  const parse = (t) => new Date(t + "T00:00:00Z"), byDay = new Map(daily.map((d) => [d.day, d.baskets]));
  const first = parse(daily[0].day), last = parse(daily[daily.length - 1].day), weekday = (d) => (d.getUTCDay() + 6) % 7;
  const start = new Date(first.getTime() - weekday(first) * 86400000), weeks = Math.floor((last - start) / (7 * 86400000)) + 1;
  const cell = 13, gap = 3, left = 32, topPad = 20, top = Math.max(1, ...daily.map((d) => d.baskets)), width = left + weeks * (cell + gap);
  const s = svg("svg", { viewBox: `0 0 ${width} ${topPad + 7 * (cell + gap)}`, role: "img", "aria-label": "Baskets per day", style: `width:${width}px;max-width:none` });
  ["Mon", "Wed", "Fri"].forEach((name, k) => s.appendChild(svg("text", { x: 0, y: topPad + k * 2 * (cell + gap) + cell - 2 }, name)));
  let lastMonth = -1;
  for (let w = 0; w < weeks; w++) for (let d = 0; d < 7; d++) {
    const date = new Date(start.getTime() + (w * 7 + d) * 86400000);
    if (date < first || date > last) continue;
    const key = date.toISOString().slice(0, 10), baskets = byDay.get(key) || 0;
    if (d === 0 && date.getUTCMonth() !== lastMonth) {
      lastMonth = date.getUTCMonth();
      s.appendChild(svg("text", { x: left + w * (cell + gap), y: 12 }, date.toLocaleString("en-GB", { month: "short", timeZone: "UTC" })));
    }
    const rect = svg("rect", { x: left + w * (cell + gap), y: topPad + d * (cell + gap), width: cell, height: cell, rx: 3.5,
                               fill: baskets ? "var(--data)" : "var(--line)", opacity: baskets ? 0.16 + 0.84 * (baskets / top) : 1 });
    hover(rect, () => [key, `${baskets} basket${baskets === 1 ? "" : "s"}`]);
    s.appendChild(rect);
  }
  const scroller = el("div", "", "scroll-x"); scroller.appendChild(s); box.appendChild(scroller);
  const legend = el("div", "", "legend"); legend.appendChild(document.createTextNode("fewer baskets"));
  [0.2, 0.4, 0.6, 0.8, 1].forEach((o) => { const sw = el("span", "", "swatch"); sw.style.cssText = `background:var(--data);opacity:${o};width:14px;height:14px;border-radius:4px;margin:0 2px`; legend.appendChild(sw); });
  legend.appendChild(document.createTextNode("more")); box.appendChild(legend);
}

// ================================================================ lift matrix: red below 1, blue above 1
export function heatmap(box, names, pairs) {
  const cell = 42, left = 160, topPad = 130, size = names.length, lookup = new Map();
  pairs.forEach((p) => { lookup.set(p.category_a + "|" + p.category_b, p); lookup.set(p.category_b + "|" + p.category_a, p); });
  const s = svg("svg", { viewBox: `0 0 ${left + size * cell + 130} ${topPad + size * cell + 10}`, class: "chart", role: "img", "aria-label": "Lift between categories" });
  names.forEach((name, i) => {
    s.appendChild(svg("text", { x: left - 10, y: topPad + i * cell + cell / 2 + 4, "text-anchor": "end", class: "ink" }, name));
    const cx = left + i * cell + cell / 2;
    s.appendChild(svg("text", { x: cx, y: topPad - 10, transform: `rotate(-45 ${cx} ${topPad - 10})`, class: "ink" }, name));
  });
  names.forEach((a, row) => names.forEach((b, col) => {
    const x = left + col * cell, y = topPad + row * cell, pair = lookup.get(a + "|" + b);
    if (a === b || !pair) { s.appendChild(svg("rect", { x, y, width: cell - 3, height: cell - 3, rx: 7, fill: "var(--line)", opacity: .5 })); return; }
    const lift = pair.lift, strength = Math.min(1, Math.abs(lift - 1) / 0.5);
    const rect = svg("rect", { x, y, width: cell - 3, height: cell - 3, rx: 7, fill: lift >= 1 ? "rgb(59,130,246)" : "rgb(229,72,77)", opacity: 0.12 + 0.8 * strength,
                               class: "pop", style: `--i:${row + col}` });
    hover(rect, () => [`${a} + ${b}`, `Lift ${lift}`, `${fmt(pair.together)} baskets contain both`, lift < 1 ? "Bought together LESS often than chance" : "Bought together MORE often than chance"]);
    s.appendChild(rect);
    s.appendChild(svg("text", { x: x + (cell - 3) / 2, y: y + cell / 2 + 3, "text-anchor": "middle", class: "ink", style: "font-size:10.5px;pointer-events:none" }, lift.toFixed(2)));
  }));
  const scroller = el("div", "", "scroll-x"); scroller.appendChild(s); box.appendChild(scroller);
}

// ================================================================ treemap: area = purchases (squarified layout)
export function treemap(box, rows) {
  const W = 1000, H = 500, items = rows.filter((r) => r.value > 0).sort((a, b) => b.value - a.value);
  const total = items.reduce((t, r) => t + r.value, 0), top = items.length ? items[0].value : 1;
  items.forEach((r) => { r.area = (r.value / total) * W * H; });
  const out = [];
  let x = 0, y = 0, w = W, h = H, rest = items.slice();
  const worst = (row, area, side) => { const hi = Math.max(...row.map((r) => r.area)), lo = Math.min(...row.map((r) => r.area)); return Math.max((side * side * hi) / (area * area), (area * area) / (side * side * lo)); };
  while (rest.length) {
    const side = Math.min(w, h); let row = [rest[0]], area = rest[0].area, i = 1;
    while (i < rest.length) {
      const next = row.concat(rest[i]), nextArea = area + rest[i].area;
      if (worst(next, nextArea, side) <= worst(row, area, side)) { row = next; area = nextArea; i++; } else break;
    }
    if (w >= h) { const cw = area / h; let cy = y; row.forEach((r) => { const ch = r.area / cw; out.push({ ...r, x, y: cy, w: cw, h: ch }); cy += ch; }); x += cw; w -= cw; }
    else { const rh = area / w; let cx = x; row.forEach((r) => { const rw = r.area / rh; out.push({ ...r, x: cx, y, w: rw, h: rh }); cx += rw; }); y += rh; h -= rh; }
    rest = rest.slice(row.length);
  }
  const tree = el("div", "", "tree");
  out.forEach((r, i) => {
    const cell = el("div", "", "cell");
    cell.style.cssText = `left:${(r.x / W) * 100}%;top:${(r.y / H) * 100}%;width:${(r.w / W) * 100}%;height:${(r.h / H) * 100}%;--i:${i};` +
      `background:linear-gradient(135deg, rgba(59,130,246,${0.45 + 0.55 * (r.value / top)}), rgba(99,102,241,${0.4 + 0.5 * (r.value / top)}))`;
    if (r.w > 95 && r.h > 52) { cell.appendChild(el("b", r.label)); cell.appendChild(el("span", r.sub)); }
    hover(cell, () => r.lines);
    tree.appendChild(cell);
  });
  box.appendChild(tree);
}

// ================================================================ force-directed network
// Every item pushes every other away; items bought together are joined by springs (higher lift = shorter spring).
// o = {width, height, small, orbits, onNodeClick}
export function network(box, data, o = {}) {
  const W = o.width || 780, H = o.height || 540, small = !!o.small;
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "net", role: "img", "aria-label": "Network of items bought together" });
  const defs = svg("defs"), nodeId = uid("nd"), centreId = uid("ct"), glowId = uid("gl");
  const radial = (id, a, b) => { const g = svg("radialGradient", { id, cx: ".35", cy: ".3", r: ".8" }); g.appendChild(svg("stop", { offset: "0%", "stop-color": a })); g.appendChild(svg("stop", { offset: "100%", "stop-color": b })); defs.appendChild(g); };
  radial(nodeId, "var(--data-light)", "var(--data)"); radial(centreId, "var(--accent2)", "var(--accent)");
  const glow = svg("filter", { id: glowId, x: "-60%", y: "-60%", width: "220%", height: "220%" });
  glow.appendChild(svg("feGaussianBlur", { stdDeviation: 5, result: "b" }));
  const merge = svg("feMerge"); merge.appendChild(svg("feMergeNode", { in: "b" })); merge.appendChild(svg("feMergeNode", { in: "SourceGraphic" })); glow.appendChild(merge);
  defs.appendChild(glow); s.appendChild(defs);

  const maxBaskets = Math.max(1, ...data.nodes.map((n) => n.baskets));
  const nodes = data.nodes.map((n, i) => ({
    ...n, vx: 0, vy: 0, r: (small ? 5.5 : 8) + (small ? 5 : 13) * Math.sqrt(n.baskets / maxBaskets),
    x: W / 2 + (n.centre ? 0 : Math.cos(i * 2.4) * H * 0.3), y: H / 2 + (n.centre ? 0 : Math.sin(i * 2.4) * H * 0.3),
  }));
  const index = new Map(nodes.map((n, i) => [n.id, i]));
  const edges = data.edges.map((e) => ({ ...e, a: index.get(e.a), b: index.get(e.b) })).filter((e) => e.a !== undefined && e.b !== undefined);
  const maxTogether = Math.max(1, ...edges.map((e) => e.together));

  const orbitLayer = svg("g"), edgeLayer = svg("g"), nodeLayer = svg("g");
  s.appendChild(orbitLayer); s.appendChild(edgeLayer); s.appendChild(nodeLayer);
  if (o.orbits) [0.2, 0.34, 0.48].forEach((f) => orbitLayer.appendChild(svg("circle", { cx: W / 2, cy: H / 2, r: H * f, fill: "none", stroke: "var(--line)", "stroke-dasharray": "2 7" })));

  const lines = edges.map((e) => {
    const strong = e.lift >= 1;
    const line = svg("line", { stroke: strong ? "var(--data)" : "var(--faint)", "stroke-linecap": "round", "stroke-width": 1.2 + 4.5 * (e.together / maxTogether),
                               "stroke-opacity": strong ? 0.5 + 0.4 * Math.min(1, (e.lift - 1)) : 0.3 });
    const hit = svg("line", { stroke: "transparent", "stroke-width": 14, style: "cursor:help" });
    hover(hit, () => [`${nodes[e.a].id} + ${nodes[e.b].id}`, `Bought together ${fmt(e.together)} times`, `Lift ${e.lift}` + (e.lift >= 1 ? " (more than chance)" : " (less than chance)")]);
    edgeLayer.appendChild(line); edgeLayer.appendChild(hit);
    return { line, hit };
  });
  const groups = nodes.map((n, i) => {
    const g = svg("g", { class: "node" });
    if (n.centre) g.appendChild(svg("circle", { r: n.r, fill: "var(--accent)", class: "pulse", opacity: .4 }));
    g.appendChild(svg("circle", { r: n.r, fill: `url(#${n.centre ? centreId : nodeId})`, stroke: "var(--solid)", "stroke-width": 2.5, filter: n.centre ? `url(#${glowId})` : "", class: "pop", style: `--i:${i}` }));
    g.appendChild(svg("text", { "text-anchor": "middle", dy: -n.r - 7, style: small ? "font-size:10.5px" : "" }, n.id));
    nodeLayer.appendChild(g); return g;
  });

  function draw() {
    nodes.forEach((n, i) => groups[i].setAttribute("transform", `translate(${n.x.toFixed(1)},${n.y.toFixed(1)})`));
    edges.forEach((e, i) => { for (const node of [lines[i].line, lines[i].hit]) { node.setAttribute("x1", nodes[e.a].x); node.setAttribute("y1", nodes[e.a].y); node.setAttribute("x2", nodes[e.b].x); node.setAttribute("y2", nodes[e.b].y); } });
  }
  let dragged = null, energy = 1;
  function step() {
    const repulse = small ? 3200 : 5600;
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const dx = nodes[i].x - nodes[j].x, dy = nodes[i].y - nodes[j].y, d2 = dx * dx + dy * dy + 0.5, d = Math.sqrt(d2), f = repulse / d2;
      nodes[i].vx += (f * dx) / d; nodes[i].vy += (f * dy) / d; nodes[j].vx -= (f * dx) / d; nodes[j].vy -= (f * dy) / d;
    }
    edges.forEach((e) => {
      const a = nodes[e.a], b = nodes[e.b], dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
      const rest = Math.max(small ? 75 : 95, Math.min(small ? 140 : 210, (small ? 160 : 230) / (0.5 + e.lift))), f = (d - rest) * 0.02;
      a.vx += (f * dx) / d; a.vy += (f * dy) / d; b.vx -= (f * dx) / d; b.vy -= (f * dy) / d;
    });
    energy = 0;
    nodes.forEach((n) => {
      n.vx += (W / 2 - n.x) * 0.012; n.vy += (H / 2 - n.y) * 0.012;
      if (n === dragged || (n.centre && !dragged)) { n.vx = 0; n.vy = 0; if (n.centre && n !== dragged) { n.x = W / 2; n.y = H / 2; } return; }
      n.vx *= 0.8; n.vy *= 0.8;
      n.x = Math.max(n.r + 8, Math.min(W - n.r - 8, n.x + n.vx)); n.y = Math.max(n.r + 22, Math.min(H - n.r - 8, n.y + n.vy));
      energy += Math.abs(n.vx) + Math.abs(n.vy);
    });
  }
  for (let i = 0; i < 300; i++) step();                       // settle before the first picture
  draw();

  // zoom to fit: show exactly the box around the settled nodes (plus label room), capped so text stays readable
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  nodes.forEach((n) => { const half = Math.max(n.r, n.id.length * 3.6 + 6); minX = Math.min(minX, n.x - half); maxX = Math.max(maxX, n.x + half); minY = Math.min(minY, n.y - n.r - 24); maxY = Math.max(maxY, n.y + n.r + 10); });
  let vw = Math.max(maxX - minX, W / (small ? 1.05 : 1.6)), vh = Math.max(maxY - minY, H / (small ? 1.05 : 1.6));
  if (vw / vh < W / H) vw = vh * (W / H); else vh = vw / (W / H);
  const view = { x: (minX + maxX) / 2 - vw / 2, y: (minY + maxY) / 2 - vh / 2, w: vw, h: vh };
  s.setAttribute("viewBox", `${view.x.toFixed(1)} ${view.y.toFixed(1)} ${view.w.toFixed(1)} ${view.h.toFixed(1)}`);

  let frame = null;
  function animate() { step(); draw(); frame = s.isConnected && (energy > 0.4 || dragged) ? requestAnimationFrame(animate) : null; }
  function wake() { if (frame === null) frame = requestAnimationFrame(animate); }

  nodes.forEach((n, i) => {
    const g = groups[i];
    hover(g, () => [n.id, `In ${fmt(n.baskets)} baskets`, o.onNodeClick ? "Click to explore this item" : "Drag to move"]);
    g.addEventListener("mouseenter", () => {          // fade everything not connected to this item
      const friends = new Set([i]);
      edges.forEach((e) => { if (e.a === i) friends.add(e.b); if (e.b === i) friends.add(e.a); });
      groups.forEach((other, k) => other.classList.toggle("dim", !friends.has(k)));
      edges.forEach((e, k) => { const dim = e.a !== i && e.b !== i; lines[k].line.classList.toggle("dim", dim); lines[k].hit.classList.toggle("dim", dim); });
    });
    g.addEventListener("mouseleave", () => { groups.forEach((x) => x.classList.remove("dim")); lines.forEach((l) => { l.line.classList.remove("dim"); l.hit.classList.remove("dim"); }); });
    g.addEventListener("pointerdown", (event) => {    // drag; a click is a press that barely moved
      event.preventDefault(); g.setPointerCapture(event.pointerId);
      const startX = event.clientX, startY = event.clientY; let moved = 0; dragged = n; wake();
      const move = (e) => {
        moved = Math.max(moved, Math.abs(e.clientX - startX) + Math.abs(e.clientY - startY));
        const rect = s.getBoundingClientRect();
        n.x = Math.max(view.x + n.r, Math.min(view.x + view.w - n.r, view.x + ((e.clientX - rect.left) / rect.width) * view.w));
        n.y = Math.max(view.y + n.r, Math.min(view.y + view.h - n.r, view.y + ((e.clientY - rect.top) / rect.height) * view.h));
      };
      const up = () => { g.removeEventListener("pointermove", move); g.removeEventListener("pointerup", up); dragged = null; wake(); if (moved < 5 && o.onNodeClick) { hideTip(); o.onNodeClick(n.id); } };
      g.addEventListener("pointermove", move); g.addEventListener("pointerup", up);
    });
  });
  box.appendChild(s);
}
