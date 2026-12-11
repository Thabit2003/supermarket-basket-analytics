/*
  insights.js: the "Predict" pages: Demand forecast (time series and linear regression), Customers.
  Written with AI assistance, then reviewed and tested by the author.

  Each page shows the result AND an honest check of how good it is, as the server measures it
  (a backtest). Where a method does not beat a simple baseline, the page says so in plain words
  instead of presenting the output as if it were reliable. Every sentence is built from the
  server's numbers; nothing is typed in as a result.
*/
import { el, clear, fmt, api, svg, state, icon, skeleton, showError, debounce, hover, niceRange } from "./core.js";
import { panel, itemChip, segmented, table, slider, field, button, emptyState } from "./ui.js";
import { barList, columnChart } from "./charts.js";

const reveal = (node, i) => { node.classList.add("reveal"); node.style.setProperty("--i", i); return node; };
const pct = (v) => (v * 100).toFixed(1) + "%";
const SEGMENT_COLOURS = ["#3b82f6", "#f59e0b", "#14b8a6", "#ec4899", "#8b5cf6", "#84cc16", "#ef4444", "#64748b"];   // fixed order, never cycled by rank

function banner(kind, text) {
  const b = el("div", "", "banner " + (kind === "good" ? "good" : ""));
  b.appendChild(icon(kind === "good" ? "check" : "alert", 18)); b.appendChild(el("span", text));
  return b;
}
async function datalist() {                                      // autocomplete for item inputs
  let list = document.getElementById("item-names");
  if (!list) {
    if (!state.names) { try { state.names = await api("/api/items"); } catch (e) { state.names = []; } }
    list = el("datalist"); list.id = "item-names";
    state.names.forEach((n) => { const o = el("option"); o.value = n; list.appendChild(o); });
    document.body.appendChild(list);
  }
}
function textBox(placeholder, value = "", width = "260px") {
  const i = el("input"); i.type = "text"; i.placeholder = placeholder; i.value = value; i.style.width = width; i.setAttribute("list", "item-names");
  return i;
}

// ====================================================================== Demand forecast
function forecastChart(box, d) {
  const W = 780, H = 310, m = { l: 56, r: 24, t: 18, b: 34 };
  const history = d.history, future = d.forecast, all = history.length + future.length;
  const top = Math.max(...history.map((h) => h.baskets), ...future.map((f) => f.high));
  const range = niceRange(0, top, 4);
  const x = (i) => m.l + (i * (W - m.l - m.r)) / (all - 1), y = (v) => H - m.b - ((v - range.lo) / (range.hi - range.lo || 1)) * (H - m.t - m.b);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Monthly baskets with a forecast" });
  for (let v = range.lo; v <= range.hi + range.step / 1000; v += range.step) {
    s.appendChild(svg("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), class: "grid-line", "stroke-dasharray": v === range.lo ? "" : "2 5" }));
    s.appendChild(svg("text", { x: m.l - 10, y: y(v) + 4, "text-anchor": "end" }, fmt(v, 2)));
  }
  const labels = history.map((h) => h.month).concat(future.map((f) => f.month)), every = Math.ceil(all / 9);
  labels.forEach((l, i) => { if (i % every === 0 || i === all - 1) s.appendChild(svg("text", { x: x(i), y: H - 10, "text-anchor": "middle" }, l)); });
  // the likely range, a soft band behind the forecast
  const start = history.length - 1;
  const upper = [`${x(start)},${y(history[start].baskets)}`].concat(future.map((f, i) => `${x(start + 1 + i)},${y(f.high)}`));
  const lower = [`${x(start)},${y(history[start].baskets)}`].concat(future.map((f, i) => `${x(start + 1 + i)},${y(f.low)}`)).reverse();
  s.appendChild(svg("path", { d: "M" + upper.join(" L") + " L" + lower.join(" L") + " Z", fill: "var(--accent)", "fill-opacity": 0.18 }));
  if (d.decomposition) {                                       // the straight line the regression fitted
    s.appendChild(svg("path", { d: "M" + d.decomposition.trend.map((v, i) => `${x(i)},${y(v)}`).join(" L"), fill: "none", stroke: "var(--faint)", "stroke-width": 2, "stroke-dasharray": "2 6", "stroke-linecap": "round" }));
  }
  s.appendChild(svg("path", { d: "M" + history.map((h, i) => `${x(i)},${y(h.baskets)}`).join(" L"), fill: "none", stroke: "var(--data)", "stroke-width": 3, "stroke-linejoin": "round", "stroke-linecap": "round", pathLength: 1, class: "draw" }));
  s.appendChild(svg("path", { d: "M" + [`${x(start)},${y(history[start].baskets)}`].concat(future.map((f, i) => `${x(start + 1 + i)},${y(f.forecast)}`)).join(" L"), fill: "none", stroke: "var(--accent2)", "stroke-width": 3, "stroke-dasharray": "7 6", "stroke-linecap": "round" }));
  const dots = history.map((h, i) => [i, h.month, h.baskets, "Baskets"]).concat(future.map((f, i) => [start + 1 + i, f.month, f.forecast, `Forecast (likely ${fmt(f.low, 0)} to ${fmt(f.high, 0)})`]));
  dots.forEach(([i, month, value, what]) => {
    const dot = svg("circle", { cx: x(i), cy: y(value), r: 5, fill: i > start ? "var(--accent2)" : "var(--data)", "fill-opacity": i > start ? 1 : 0.01, stroke: "none" });
    hover(dot, () => [month, `${what}: ${fmt(value, 1)}`]); s.appendChild(dot);
  });
  box.appendChild(s);
}

// signed columns around a zero line (seasonal effects and residuals can be below zero)
function signedColumns(box, rows, o = {}) {
  const W = 580, H = 230, m = { l: 12, r: 12, t: 22, b: 30 };
  const big = Math.max(1, ...rows.map((r) => Math.abs(r.value))), slot = (W - m.l - m.r) / rows.length, width = Math.min(34, slot * 0.7);
  const zero = m.t + (H - m.t - m.b) / 2, scale = (H - m.t - m.b) / 2 / big;
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": o.label || "Signed column chart" });
  s.appendChild(svg("line", { x1: m.l, x2: W - m.r, y1: zero, y2: zero, class: "axis" }));
  rows.forEach((row, i) => {
    const h = Math.abs(row.value) * scale, cx = m.l + slot * i + slot / 2, up = row.value >= 0;
    const bar = svg("rect", { x: cx - width / 2, y: up ? zero - h : zero, width, height: Math.max(h, 1.5), rx: 4, fill: up ? "var(--data)" : "var(--accent2)", "fill-opacity": 0.9 });
    hover(bar, () => row.lines || [row.label, fmt(row.value, 1)]); s.appendChild(bar);
    if (row.label) s.appendChild(svg("text", { x: cx, y: H - 10, "text-anchor": "middle" }, row.label));
  });
  s.appendChild(svg("text", { x: W - m.r, y: m.t - 6, "text-anchor": "end" }, "above the line: more than the trend"));
  box.appendChild(s);
}

function regressionPanel(d) {
  const t = d.trend, mdl = d.model;
  const p = reveal(panel("The regression behind it", "Ordinary least squares (OLS): a straight line y = a + b·t through the monthly counts, where t is the month number. The slope b is how many baskets per month the shop gains or loses."), 3);
  const sentence = t.slope_t === null ? "The line fits the history exactly, so there is no error to measure." :
    t.slope_significant
      ? `The slope is ${fmt(t.slope, 1)} baskets per month (t = ${fmt(t.slope_t, 2)}). A t-statistic beyond about 2 means the slope is unlikely to be zero by chance, so there IS a trend.`
      : `The slope is ${fmt(t.slope, 1)} baskets per month (t = ${fmt(t.slope_t, 2)}). A t-statistic inside about ±2 means this could easily be noise, so there is NO clear trend.`;
  p.appendChild(el("div", sentence, "note"));
  const facts = el("div", "", "row"); facts.style.margin = "12px 0"; facts.style.gap = "26px";
  [["R²", t.r2, "the share of the ups and downs the line explains"], ["Adjusted R²", t.adjusted_r2, "R² corrected for how many terms were used"],
   ["Residual std", t.residual_std, "the typical miss, in baskets"], ["Durbin-Watson", t.durbin_watson, "near 2 = misses are independent; well below 2 = a pattern is left"]].forEach(([name, value, about]) => {
    const card = el("div", "", "stat"); card.style.maxWidth = "190px"; card.title = about;
    card.appendChild(el("b", value === null ? "n/a" : fmt(value, 2))); card.appendChild(el("span", `${name}: ${about}`)); facts.appendChild(card);
  });
  p.appendChild(facts);
  if (t.durbin_watson !== null && t.durbin_watson < 1.6)
    p.appendChild(banner("warn", `Durbin-Watson is ${fmt(t.durbin_watson, 2)}, well below 2: the misses are not random, they follow a pattern. A single straight line is too simple for this history (for example a sudden shift in the level, not a smooth trend), so trust the trend's direction more than its exact size.`));
  const best = mdl.method;
  p.appendChild(el("div", `Best regression in the backtest: ${best} (${mdl.parameters} terms fitted to ${mdl.observations} months).`, "note"));
  p.lastChild.style.margin = "14px 0 8px";
  p.appendChild(table(mdl.terms, [{ label: "Term", key: "term", raw: true }, { label: "Coefficient", key: "coefficient", num: true },
    { label: "Std error", key: "std_error", num: true }, { label: "t", key: "t", num: true }]));
  return p;
}

function stockingPanel() {
  const p = reveal(panel("What to stock next month", "One straight line per item, fitted to its monthly basket counts. An item is called rising or falling only if its slope is significant (|t| above 2); otherwise its forecast is its recent 3-month average."), 5);
  p.style.marginTop = "18px"; p.appendChild(skeleton(180));
  api("/api/forecast_items", { top: 15 }).then((d) => {
    clear(p); p.appendChild(el("h2", `What to stock for ${d.month}`));
    p.appendChild(el("div", `The 15 biggest sellers by forecast. Of ${d.tested} items tested, ${d.rising} are rising and ${d.falling} falling.`, "note"));
    p.appendChild(banner(d.rising + d.falling > 2 * d.expected_by_chance ? "good" : "warn",
      `Testing ${d.tested} items at the 5% level, about ${d.expected_by_chance} would look like movers by pure luck. We found ${d.rising + d.falling}, ${d.rising + d.falling > 2 * d.expected_by_chance ? "far more than luck explains, so most are real shifts in the data (though the shop-wide change in basket size can move many items at once)." : "close to what luck alone would give, so be careful reading any single item as a real trend."}`));
    p.lastChild.style.margin = "12px 0";
    p.appendChild(table(d.items, [
      { label: "Item", render: (r) => itemChip(r.item) }, { label: "Forecast", key: "forecast", num: true }, { label: "Last month", key: "last_month", num: true },
      { label: "Slope / month", key: "slope", num: true }, { label: "t", key: "t", num: true }, { label: "Trend", key: "status", raw: true }]));
    if (d.movers.length) {
      const m = el("div", "", "note"); m.style.margin = "16px 0 8px"; m.textContent = "Strongest movers (largest |t|):"; p.appendChild(m);
      p.appendChild(table(d.movers.slice(0, 8), [{ label: "Item", render: (r) => itemChip(r.item) }, { label: "Trend", key: "status", raw: true },
        { label: "Slope / month", key: "slope", num: true }, { label: "t", key: "t", num: true }, { label: "Forecast", key: "forecast", num: true }]));
    }
  }).catch((e) => { clear(p); showError(p, e); });
  return p;
}

export async function forecast(box) {
  await datalist();
  const intro = reveal(panel("Demand forecast", "Predicts the next months of baskets for the whole shop or one item. The monthly counts are a time series. Five methods are compared: last value, a 3-month moving average, a linear trend, and two linear regressions that add season terms. Each is scored by predicting the last 6 months one month at a time; the smallest error wins. The shaded band is the likely range (about 80% of the time)."), 0);
  box.appendChild(intro);
  const controls = el("div", "", "row"); controls.style.margin = "16px 0";
  const item = textBox("whole shop (or type an item)", "", "250px"), months = { v: 3 };
  controls.appendChild(field("Item", item)); controls.appendChild(slider("Months ahead", 1, 6, 1, 3, (v) => { months.v = v; redraw(); }));
  box.appendChild(controls);
  const out = el("div"); box.appendChild(out);
  const redraw = debounce(draw, 250);
  item.addEventListener("input", redraw);
  async function draw() {
    clear(out); out.appendChild(skeleton(320));
    try {
      const d = await api("/api/forecast", { item: item.value.trim(), months: months.v });
      clear(out);
      const label = d.item ? d.item : "the whole shop";
      const chart = reveal(panel(`Baskets per month: ${label}`, `Method chosen: ${d.method}. Next ${d.forecast.length} month${d.forecast.length === 1 ? "" : "s"}: ` + d.forecast.map((f) => `${f.month} about ${fmt(f.forecast, 0)} (${fmt(f.low, 0)} to ${fmt(f.high, 0)})`).join(", ") + ". The dotted grey line is the fitted straight line."), 0);
      forecastChart(chart, d); out.appendChild(chart);
      out.appendChild(banner(d.beats_baseline ? "good" : "warn", d.beats_baseline
        ? `${d.method} predicted the hidden months better than "same as last month", so it picked up a real pattern.`
        : `Nothing beat the simplest guess, "same as last month". So ${label} shows no reliable trend or seasonal pattern in this data: the honest forecast is "about the same as now", and the band shows the normal month-to-month noise.`));
      out.lastChild.style.marginTop = "18px";
      const grid = el("div", "", "grid g2"); grid.style.marginTop = "18px"; out.appendChild(grid);
      const scores = reveal(panel("How each method did", "Average error when each of the last 6 months is predicted from the months before it, in baskets. Smaller is better."), 1);
      const methods = Object.entries(d.scores).map(([name, v]) => ({ label: name + (name === d.method ? "  (chosen)" : ""), value: v.mae, lines: [name, `Average error: ${v.mae}`, `Root-mean-square error: ${v.rmse}`] }));
      barList(scores, methods, { format: (v) => fmt(v, 1) }); grid.appendChild(scores);
      const back = reveal(panel("The backtest", `${d.method}: what it predicted for the hidden months against what happened.`), 2);
      back.appendChild(table(d.backtest.map((b) => ({ ...b, error: Math.round((b.predicted - b.actual) * 10) / 10 })), [
        { label: "Month", key: "month", raw: true }, { label: "Actual", key: "actual", num: true }, { label: "Predicted", key: "predicted", num: true }, { label: "Error", key: "error", num: true }]));
      grid.appendChild(back);

      const reg = regressionPanel(d); reg.style.marginTop = "18px"; out.appendChild(reg);
      const grid2 = el("div", "", "grid g2"); grid2.style.marginTop = "18px"; out.appendChild(grid2);
      const season = reveal(panel("Seasonal pattern", `After removing the straight line, how far each calendar month usually sits above or below it. The noise left over has a standard deviation of ${fmt(d.decomposition.noise_std, 1)} baskets.`), 4);
      signedColumns(season, d.decomposition.seasonal.map((x) => ({ label: x.month, value: x.effect, lines: [x.month, `${x.effect >= 0 ? "+" : ""}${fmt(x.effect, 1)} baskets from the trend`] })), { label: "Seasonal effect by month" });
      grid2.appendChild(season);
      const res = reveal(panel("Residuals (what the line missed)", "Actual minus fitted, month by month. If the line were enough these would look random around zero; a run of same-sign bars means a pattern is left."), 4);
      const every = Math.ceil(d.history.length / 8);
      signedColumns(res, d.trend.residuals.map((v, i) => ({ label: i % every === 0 ? d.history[i].month.slice(2) : "", value: v, lines: [d.history[i].month, `Missed by ${fmt(v, 1)} baskets`] })), { label: "Residuals of the straight line" });
      grid2.appendChild(res);
    } catch (e) { clear(out); showError(out, e); }
  }
  draw();
  box.appendChild(stockingPanel());
}

// ====================================================================== Customers: segments and churn
function scatter(box, d) {
  const W = 760, H = 330, m = { l: 56, r: 20, t: 14, b: 40 };
  const maxX = Math.max(...d.points.map((p) => p[0])), maxY = Math.max(...d.points.map((p) => p[1]));
  const xr = niceRange(0, maxX, 5), yr = niceRange(0, maxY, 5);
  const x = (v) => m.l + (v / xr.hi) * (W - m.l - m.r), y = (v) => H - m.b - (v / yr.hi) * (H - m.t - m.b);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img", "aria-label": "Members by days since last visit and number of baskets" });
  for (let v = yr.lo; v <= yr.hi + yr.step / 1000; v += yr.step) { s.appendChild(svg("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), class: "grid-line", "stroke-dasharray": "2 5" })); s.appendChild(svg("text", { x: m.l - 10, y: y(v) + 4, "text-anchor": "end" }, fmt(v, 0))); }
  for (let v = xr.lo; v <= xr.hi + xr.step / 1000; v += xr.step) s.appendChild(svg("text", { x: x(v), y: H - 20, "text-anchor": "middle" }, fmt(v, 0)));
  s.appendChild(svg("text", { x: W / 2, y: H - 3, "text-anchor": "middle" }, "Days since the last visit  (left = came recently)"));
  s.appendChild(svg("text", { x: 12, y: H / 2, transform: `rotate(-90 12 ${H / 2})`, "text-anchor": "middle" }, "Baskets"));
  d.points.forEach((p, i) => {                       // a tiny fixed jitter so members with the same whole number of baskets do not hide each other
    const jitter = ((i * 37) % 11 - 5) / 22;
    const dot = svg("circle", { cx: x(p[0]), cy: y(p[1] + jitter), r: 2.6, fill: SEGMENT_COLOURS[p[3] % SEGMENT_COLOURS.length], "fill-opacity": 0.55 });
    hover(dot, () => [d.segments[p[3]].name, `Last visit ${p[0]} days ago`, `${p[1]} baskets, ${p[2]} items per basket`]);
    s.appendChild(dot);
  });
  box.appendChild(s);
}

export async function customers(box) {
  const intro = reveal(panel("Customers", "Members are grouped by how they shop (k-means clustering on three numbers: days since the last visit, number of baskets, average basket size). Below, a churn check shows who looks overdue for a visit, and how well that warning has really worked."), 0);
  box.appendChild(intro);

  // ---- segments
  const seg = el("div"); seg.style.marginTop = "18px"; box.appendChild(seg);
  let k = 4;
  async function drawSegments() {
    clear(seg); seg.appendChild(skeleton(380));
    try {
      const d = await api("/api/segments", { k });
      clear(seg);
      const head = reveal(panel("Segments", `${fmt(d.members, 0)} members in ${d.k} groups. Everyone's average: ${fmt(d.average.baskets, 1)} baskets, last visit ${fmt(d.average.recency_days, 0)} days before the end of the data, ${fmt(d.average.avg_basket_size, 2)} items per basket.`), 0);
      const pick = segmented(["3", "4", "5", "6"], (i) => { k = i + 3; drawSegments(); }, k - 3); pick.style.margin = "10px 0 4px"; head.appendChild(el("div", "Number of segments", "note")); head.appendChild(pick);
      seg.appendChild(head);
      const cards = el("div", "", "kpis"); cards.style.margin = "18px 0";
      d.segments.forEach((s, i) => {
        const c = reveal(el("div", "", "kpi"), i); c.style.borderTop = `3px solid ${SEGMENT_COLOURS[s.id % SEGMENT_COLOURS.length]}`;
        c.appendChild(el("div", s.name, "label")); c.appendChild(el("div", fmt(s.size, 0), "value"));
        c.appendChild(el("div", `${s.share}% of members · ${s.baskets} baskets · last visit ${s.recency_days} days ago · ${s.avg_basket_size} items per basket`, "label"));
        cards.appendChild(c);
      });
      seg.appendChild(cards);
      const grid = el("div", "", "grid g21"); seg.appendChild(grid);
      const plot = reveal(panel("Every member", "One dot per member, coloured by segment. Hover a dot to see who it is."), 1); scatter(plot, d); grid.appendChild(plot);
      const elbow = reveal(panel("Choosing the number of groups", "Total squared distance of members from their group centre. It always falls as groups are added; the bend (the 'elbow') suggests where more groups stop helping."), 2);
      columnChart(elbow, d.elbow.map((e) => ({ label: "k=" + e.k, value: e.inertia, lines: [`${e.k} segments`, `Spread inside groups: ${fmt(e.inertia, 0)}`] })), { label: "Elbow chart" });
      grid.appendChild(elbow);
    } catch (e) { clear(seg); showError(seg, e); }
  }
  drawSegments();

  // ---- find one member
  const find = reveal(panel("Which segment is a member in?", "Type a member number."), 3); find.style.marginTop = "18px";
  const row = el("div", "", "row"), input = el("input"), go = button("Look up", "", "search"), found = el("div");
  input.type = "text"; input.placeholder = "e.g. 1808"; row.appendChild(input); row.appendChild(go); find.appendChild(row); found.style.marginTop = "12px"; find.appendChild(found); box.appendChild(find);
  async function lookup() {
    clear(found);
    try {
      const d = await api("/api/segment_member", { member: input.value.trim(), k });
      found.appendChild(el("div", `Member ${d.member} is in "${d.segment.name}": ${d.features.baskets} baskets, last visit ${d.features.recency_days} days before the end of the data, ${d.features.avg_basket_size} items per basket.`));
    } catch (e) { showError(found, e); }
  }
  go.onclick = lookup; input.addEventListener("keydown", (e) => { if (e.key === "Enter") lookup(); });

  // ---- churn
  const churn = el("div"); churn.style.marginTop = "18px"; box.appendChild(churn);
  let status = "At risk";
  async function drawChurn() {
    clear(churn); churn.appendChild(skeleton(260));
    try {
      const [now, check] = await Promise.all([api("/api/churn", { status, n: 30 }), api("/api/churn_check")]);
      clear(churn);
      const head = reveal(panel("Churn alerts: who is overdue?", `Each member is compared with their OWN rhythm. A member who normally returns every 7 days and has been away 30 days is flagged; someone who shops twice a year is not. Counts as of ${now.as_of}, for the ${fmt(now.members_assessed, 0)} members with at least 3 visits.`), 0);
      const row = el("div", "", "kpis"); row.style.marginTop = "14px";
      ["Active", "Slipping", "At risk"].forEach((name, i) => { const c = reveal(el("div", "", "kpi"), i); c.appendChild(el("div", name, "label")); c.appendChild(el("div", fmt(now.counts[name], 0), "value")); row.appendChild(c); });
      head.appendChild(row); churn.appendChild(head);
      const rate = (n) => (check.by_status[n].did_not_return_rate === null ? "n/a" : pct(check.by_status[n].did_not_return_rate));
      const verdict = reveal(panel("Does the warning work? A backtest", `Pretending it is ${check.as_of}: members were flagged, then we looked at the next ${check.horizon_days} days to see who never came back.`), 1); verdict.style.marginTop = "18px";
      verdict.appendChild(el("div", "", "")).style.height = "8px";
      barList(verdict, ["Active", "Slipping", "At risk"].map((n) => ({ label: n, value: check.by_status[n].did_not_return_rate || 0, lines: [n, `${check.by_status[n].members} members`, `${rate(n)} did not return`] })), { format: pct });
      verdict.appendChild(banner(check.predictive ? "good" : "warn", `Did not return: Active ${rate("Active")}, Slipping ${rate("Slipping")}, At risk ${rate("At risk")}. ` + check.verdict));
      verdict.lastChild.style.marginTop = "14px"; churn.appendChild(verdict);
      const list = reveal(panel("Members to look at", "Most overdue first. Click a column to sort."), 2); list.style.marginTop = "18px";
      const pickStatus = segmented(["At risk", "Slipping", "Active"], (i) => { status = ["At risk", "Slipping", "Active"][i]; drawChurn(); }, ["At risk", "Slipping", "Active"].indexOf(status)); pickStatus.style.margin = "10px 0";
      list.appendChild(pickStatus);
      list.appendChild(el("div", `${fmt(now.matching, 0)} member${now.matching === 1 ? " is" : "s are"} ${status.toLowerCase()}` + (now.matching > now.rows.length ? `; the ${now.rows.length} most overdue are shown.` : "."), "note"));
      list.appendChild(table(now.rows, [{ label: "Member", key: "member", num: true, raw: true }, { label: "Visits", key: "visits", num: true }, { label: "Last visit", key: "last_visit", raw: true },
        { label: "Usual gap (days)", key: "typical_gap_days", num: true }, { label: "Days away", key: "days_away", num: true }, { label: "Times overdue", key: "ratio", num: true }]));
      churn.appendChild(list);
    } catch (e) { clear(churn); showError(churn, e); }
  }
  drawChurn();
}
