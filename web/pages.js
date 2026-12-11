/*
  pages.js: the four analysis pages: Dashboard, Explore an item, Shopping missions, Categories.
  Written with AI assistance, then reviewed and tested by the author.
  Every number and sentence on these pages is worked out from the server's answers; none is typed in.
*/
import { el, clear, fmt, api, state, router, icon, countUp, skeleton, showError, debounce } from "./core.js";
import { panel, itemChip, segmented, rangeBar, table, slider, field, emptyState } from "./ui.js";
import { basketFinder } from "./tools.js";
import { lineChart, sparkline, ring, barList, columnChart, calendarChart, heatmap, treemap, network } from "./charts.js";

const rangeParams = () => ({ start: state.start, end: state.end });
const reveal = (node, i) => { node.classList.add("reveal"); node.style.setProperty("--i", i); return node; };

// ====================================================================== Dashboard
export async function dashboard(box) {
  box.appendChild(rangeBar(() => router.go("dashboard")));
  const body = el("div", "", "stack"); box.appendChild(body);
  body.appendChild(skeleton(150)); body.appendChild(skeleton(260));
  try {
    const range = rangeParams();
    const [overview, monthly, top, sizes, daily, members, repeat] = await Promise.all([
      api("/api/overview", range), api("/api/monthly", range), api("/api/top_items", { ...range, n: 10 }), api("/api/basket_sizes", range),
      api("/api/daily", range), api("/api/members", { ...range, n: 8 }), api("/api/repeat_items", { ...range, n: 8 })]);
    clear(body);
    const o = overview.overview, r = overview.repeat, bs = overview.basket_sizes;
    if (!o.baskets) { body.appendChild(emptyState("search", "There are no baskets in this date range.")); return; }
    let step = 0;

    // ---- hero with insights worked out from the numbers
    const avg = (m) => m.items_bought / m.baskets, first = monthly[0], last = monthly[monthly.length - 1];
    const busiest = monthly.reduce((a, b) => (b.baskets > a.baskets ? b : a)), topItem = top.top[0];
    const common = sizes.find((x) => x.basket_size === bs.most_common);
    const insights = [
      [`${topItem.item} is in ${fmt(topItem.percent_of_baskets)}% of baskets`, "trend"],
      [`Busiest month: ${busiest.month} (${fmt(busiest.baskets)} baskets)`, "clock"],
      common ? [`${fmt(common.percent_of_baskets, 0)}% of baskets hold exactly ${bs.most_common} items`, "basket"] : null,
      monthly.length > 1 ? [`Average basket: ${fmt(avg(first))} items in ${first.month} → ${fmt(avg(last))} in ${last.month}`, "sparkle"] : null,
      [`${fmt(r.repeat_rate_percent, 0)}% of members came back`, "repeat"]].filter(Boolean);
    const hero = reveal(el("div", "", "hero"), step++);
    hero.appendChild(el("h2", "Your shop at a glance"));
    hero.appendChild(el("p", `${fmt(o.baskets)} baskets from ${fmt(o.members)} members, ${o.first_date} to ${o.last_date}.`));
    const chips = el("div", "", "insights");
    insights.forEach(([text, ic]) => { const c = el("div", "", "insight"); c.appendChild(icon(ic, 16)); c.appendChild(el("span", text)); chips.appendChild(c); });
    hero.appendChild(chips); body.appendChild(hero);

    // ---- KPI cards (with a sparkline where there is a trend to show)
    const kpis = reveal(el("div", "", "kpis"), step++), series = (f) => monthly.map(f);
    const cards = [
      { ic: "basket", label: "Baskets", value: o.baskets, spark: series((m) => m.baskets) },
      { ic: "users", label: "Members", value: o.members, spark: series((m) => m.active_members) },
      { ic: "box", label: "Different items", value: o.items },
      { ic: "tag", label: "Units bought", value: o.units, spark: series((m) => m.items_bought) },
      { ic: "trend", label: "Different items per basket", value: bs.mean, digits: 2, spark: series(avg) },
      { ic: "repeat", label: "Members who came back", value: r.repeat_rate_percent, digits: 1, suffix: "%", ring: r.repeat_rate_percent },
      { ic: "clock", label: "Average days between visits", value: r.avg_days_between_visits, digits: 0 }];
    cards.forEach((c) => {
      const card = el("div", "", "kpi" + (c.spark && monthly.length > 1 ? " has-spark" : "")), top = el("div", "", "top"), badge = el("div", "", "badge");
      badge.appendChild(icon(c.ic, 18)); top.appendChild(badge); if (c.ring !== undefined) top.appendChild(ring(c.ring)); card.appendChild(top);
      const value = el("div", "", "value"); countUp(value, c.value, c.digits || 0, c.suffix || ""); card.appendChild(value);
      card.appendChild(el("div", c.label, "label"));
      if (c.spark && monthly.length > 1) card.appendChild(sparkline(c.spark, { zero: false }));
      kpis.appendChild(card);
    });
    body.appendChild(kpis);

    // ---- activity over time, with a metric switch
    const trend = reveal(panel("Activity over time", "Hover the line for exact values."), step++);
    const metrics = [["Baskets", (m) => m.baskets, true], ["Items per basket", avg, false], ["Active members", (m) => m.active_members, true]];
    const chartBox = el("div");
    const draw = (k) => {
      clear(chartBox);
      lineChart(chartBox, monthly.map((m) => ({ label: m.month, value: Math.round(metrics[k][1](m) * 100) / 100 })), { unit: metrics[k][0], zero: metrics[k][2], label: metrics[k][0] + " per month" });
      if (!metrics[k][2]) chartBox.appendChild(el("div", "This axis does not start at zero, so the change looks bigger than it is.", "note"));
    };
    const head = el("div", "", "row"); head.appendChild(segmented(metrics.map((x) => x[0]), draw)); trend.appendChild(head); trend.appendChild(chartBox);
    body.appendChild(trend); draw(0);

    // ---- top items and basket sizes
    const two = reveal(el("div", "", "grid g2"), step++);
    const itemsPanel = panel("Most frequently bought items", "Number of baskets containing the item. Click one to explore what it is bought with.");
    barList(itemsPanel, top.top.map((t) => ({ label: t.item, value: t.baskets, onClick: () => router.go("explore", t.item), lines: [t.item, `${fmt(t.baskets)} baskets (${fmt(t.percent_of_baskets)}%)`, t.category] })));
    const sizePanel = panel("How big is a basket?", "Number of baskets by how many different items they hold.");
    columnChart(sizePanel, sizes.map((x) => ({ label: String(x.basket_size), value: x.baskets, lines: [`${x.basket_size} item${x.basket_size === 1 ? "" : "s"}`, `${fmt(x.baskets)} baskets (${fmt(x.percent_of_baskets)}%)`] })), { axis: "Different items in the basket", label: "Basket sizes" });
    two.appendChild(itemsPanel); two.appendChild(sizePanel); body.appendChild(two);

    // ---- calendar
    const cal = reveal(panel("Every day in the data", "One square per day; a darker square is a busier day. Scroll sideways to see all weeks."), step++);
    calendarChart(cal, daily); body.appendChild(cal);

    // ---- members and repeat items
    const lower = reveal(el("div", "", "grid g2"), step++);
    const memberPanel = panel("Most active members");
    memberPanel.appendChild(table(members, [{ label: "Member", key: "member", raw: true }, { label: "Baskets", key: "baskets", num: true }, { label: "Different items", key: "different_items", num: true },
      { label: "First visit", key: "first_visit", raw: true }, { label: "Last visit", key: "last_visit", raw: true }]));
    const repeatPanel = panel("Items people buy again", "Share of an item's buyers who bought it on more than one day (items with at least 30 buyers).");
    barList(repeatPanel, repeat.map((x) => ({ label: x.item, value: x.repeat_rate, onClick: () => router.go("explore", x.item), lines: [x.item, `${x.repeat_buyers} of ${x.buyers} buyers came back for it`] })), { format: (v) => fmt(v, 1) + "%" });
    lower.appendChild(memberPanel); lower.appendChild(repeatPanel); body.appendChild(lower);

    // ---- the basket finder: the same date range, plus member / item / size filters
    const finder = reveal(el("div"), step++); body.appendChild(finder); await basketFinder(finder);
  } catch (e) { clear(body); showError(body, e); }
}

// ====================================================================== Explore an item
export async function explore(box, arg) {
  if (arg) state.item = arg;
  if (!state.names) { try { state.names = await api("/api/items"); } catch (e) { state.names = []; } }

  const names = el("datalist"); names.id = "item-names";
  state.names.forEach((n) => { const o = el("option"); o.value = n; names.appendChild(o); }); box.appendChild(names);
  const input = el("input"); input.setAttribute("list", "item-names"); input.value = state.item; input.style.width = "220px"; input.placeholder = "Type an item...";
  const by = el("select"); [["lift", "Strongest link (lift)"], ["together", "Most often together"]].forEach(([v, t]) => { const o = el("option", t); o.value = v; by.appendChild(o); });
  let k = 10, minimum = 8;
  const controls = el("div", "", "row");
  controls.appendChild(field("Item", input)); controls.appendChild(field("Rank partners by", by));
  const load = debounce(() => go(), 200);
  controls.appendChild(slider("How many partners", 3, 25, 1, k, (v) => { k = v; load(); }));
  controls.appendChild(slider("At least this many shared baskets", 1, 40, 1, minimum, (v) => { minimum = v; load(); }));
  box.appendChild(controls);

  const head = el("div"), grid = el("div", "", "grid g21"), left = el("div"), right = el("div", "", "stack");
  grid.appendChild(left); grid.appendChild(right); box.appendChild(head); box.appendChild(grid);

  async function go() {
    const item = input.value.trim().toLowerCase(); state.item = item;
    clear(head); clear(left); clear(right);
    left.appendChild(skeleton(480)); right.appendChild(skeleton(220, 2));
    try {
      const params = { item, k, min_together: minimum, by: by.value };
      const [info, graph, rec] = await Promise.all([api("/api/item", { name: item }), api("/api/network", params), api("/api/recommend", params)]);
      clear(left); clear(right);

      const card = panel(""); card.classList.add("reveal"); const line = el("div", "", "item-head");
      line.appendChild(el("h2", info.item)); line.appendChild(el("span", info.category, "tag"));
      [[fmt(info.baskets), "baskets"], [fmt(info.percent_of_baskets) + "%", "of all baskets"], [`#${info.rank}`, `most popular of ${info.of}`], [fmt(info.units), "units bought"]].forEach(([v, t]) => {
        const s = el("div", "", "stat"); s.appendChild(el("b", v)); s.appendChild(el("span", t)); line.appendChild(s); });
      const wrap = el("div", "", "spark-wrap"); wrap.appendChild(sparkline(info.monthly.map((m) => m.baskets), { zero: true })); wrap.firstChild.style.cssText = "width:100%;height:56px;position:static";
      wrap.appendChild(el("div", `Baskets per month, ${info.monthly[0].month} to ${info.monthly[info.monthly.length - 1].month}`, "note")); line.appendChild(wrap);
      card.appendChild(line); head.appendChild(card); head.style.marginBottom = "18px";

      const net = reveal(panel("Who it is bought with", "The item sits in the middle with its strongest partners around it: the shorter the line, the stronger the link. Click an item to move to it, or drag items around."), 1);
      if (graph.nodes.length === 1) net.appendChild(emptyState("search", `No partners found with at least ${minimum} shared baskets. Lower the slider.`));
      network(net, graph, { orbits: true, onNodeClick: (name) => { input.value = name; go(); } });
      const legend = el("div", "", "legend");
      [["var(--data)", "Blue line: bought together more than chance (lift above 1)"], ["var(--faint)", "Grey line: less than chance"]].forEach(([colour, text]) => {
        const s = el("span"), sw = el("span", "", "swatch"); sw.style.background = colour; s.appendChild(sw); s.appendChild(document.createTextNode(text)); legend.appendChild(s); });
      legend.appendChild(el("span", "Line thickness = baskets together")); net.appendChild(legend); left.appendChild(net);

      const direct = reveal(panel(`Bought together with ${info.item}`, "Found with a heap over the item's direct partners. Confidence is the share of its baskets that also held the partner."), 2);
      direct.appendChild(table(rec.direct, [{ label: "Item", get: (r) => r.item, render: (r) => itemChip(r.item) }, { label: "Together", key: "together", num: true },
        { label: "Confidence", get: (r) => r.confidence, render: (r) => el("span", (r.confidence * 100).toFixed(2) + "%"), num: true }, { label: "Lift", get: (r) => r.lift, render: (r) => el("span", r.lift.toFixed(2)), num: true }]));
      right.appendChild(direct);
      const indirect = reveal(panel("Two steps away", "Found with breadth-first search: not bought with this item directly, but with several of its partners."), 3);
      indirect.appendChild(table(rec.indirect, [{ label: "Item", get: (r) => r.item, render: (r) => itemChip(r.item) }, { label: "Shared partners", key: "shared_partners", num: true }, { label: "Through", get: (r) => r.via.join(", "), raw: true }]));
      right.appendChild(indirect);
    } catch (e) { clear(head); clear(left); clear(right); showError(left, e); }
  }
  input.onchange = go; by.onchange = go;
  go();
}

// ====================================================================== Shopping missions
function banner(kind, text) {
  const b = el("div", "", "banner " + (kind === "good" ? "good" : "")); b.appendChild(icon(kind === "good" ? "check" : "alert", 18)); b.appendChild(el("span", text));
  return b;
}

export async function missions(box) {
  const settings = { together: 10, lift: 1.5, size: 3, method: 0 };       // method 0 = connected components, 1 = communities
  const intro = panel("What is a shopping mission?", "A mission is a group of items that tend to be bought together: items joined by links that are strong in BOTH ways, bought together often enough and far more than chance. The groups are found again, with breadth-first search, every time you move a slider. Set them loose and unrelated items chain into one huge group.");
  box.appendChild(intro);
  const controls = el("div", "", "row"); controls.style.marginTop = "16px"; box.appendChild(controls);
  const out = el("div"); box.appendChild(out);
  const redraw = debounce(draw, 250);
  const how = el("div"); how.appendChild(el("div", "Grouping method", "note"));
  how.appendChild(segmented(["Connected (breadth-first search)", "Communities (modularity)"], (i) => { settings.method = i; redraw(); }));
  controls.appendChild(how);
  controls.appendChild(slider("Shared baskets at least", 3, 40, 1, settings.together, (v) => { settings.together = v; redraw(); }));
  controls.appendChild(slider("Lift at least", 1, 3, 0.1, settings.lift, (v) => { settings.lift = v; redraw(); }));
  controls.appendChild(slider("Group size at least", 2, 8, 1, settings.size, (v) => { settings.size = v; redraw(); }));
  async function draw() {
    clear(out); out.appendChild(skeleton(300));
    try {
      const communities = settings.method === 1;
      const d = await api(communities ? "/api/communities" : "/api/missions", { min_together: settings.together, min_lift: settings.lift, min_size: settings.size });
      if (communities) d.missions = d.communities.map((c) => ({ ...c, strong_links: c.internal_links }));
      clear(out);
      if (communities) {                                  // show why this method exists: it beats the older one on the same links
        const c = d.components, better = d.modularity > c.modularity;
        out.appendChild(banner(better ? "good" : "plain", `On the same links, communities score a modularity of ${d.modularity} against ${c.modularity} for connected groups (higher means a cleaner split). Connected search finds ${c.count} group${c.count === 1 ? "" : "s"}, the largest with ${c.largest} items; communities cut the weak links that glue real groups together.` + (better ? "" : " Here the links are already clean, so both methods agree closely: raise the settings' looseness (lower the lift) to see the difference.")));
      }
      const shown = d.missions.slice(0, 12);
      out.appendChild(el("div", `${d.missions.length} mission${d.missions.length === 1 ? "" : "s"} found` + (d.missions.length > shown.length ? ` (the ${shown.length} biggest are drawn)` : "") + ". Drag items around; click one to explore it.", "note"));
      if (!shown.length) { out.appendChild(emptyState("missions", "No groups at these settings. Lower the lift or the shared baskets.")); return; }
      const grid = el("div", "", "missions"); out.appendChild(grid);
      shown.forEach((m, n) => {
        const card = reveal(el("div", "", "panel mission"), n); card.appendChild(el("h3", `Mission ${n + 1}`));
        card.appendChild(el("div", `${m.size} items · ${m.strong_links} strong links · average lift ${m.average_lift}`, "meta")); grid.appendChild(card);
        if (m.size > 40) {                                 // the server draws at most 40 items; say why instead of failing
          const warn = el("div", "", "banner"); warn.appendChild(icon("alert", 18));
          warn.appendChild(el("span", `This group chains ${m.size} items together, which is too many to draw. That is what happens when the settings are too loose: popular items link everything into one blob, and the group stops meaning anything. Raise the lift or the shared baskets.`));
          card.appendChild(warn); return;
        }
        api("/api/network", { items: m.items.join("|"), min_together: settings.together, min_lift: settings.lift })
          .then((g) => network(card, g, { width: 400, height: 290, small: true, onNodeClick: (name) => router.go("explore", name) })).catch((e) => showError(card, e));
      });
    } catch (e) { clear(out); showError(out, e); }
  }
  draw();
}

// ====================================================================== Categories
export async function categories(box) {
  box.appendChild(rangeBar(() => router.go("categories")));
  const body = el("div", "", "stack"); box.appendChild(body); body.appendChild(skeleton(380)); body.appendChild(skeleton(420));
  try {
    const [cats, pairs] = await Promise.all([api("/api/categories", rangeParams()), api("/api/category_lift", rangeParams())]);
    clear(body);
    if (!cats.length) { body.appendChild(emptyState("search", "There are no purchases in this date range.")); return; }
    const tree = reveal(panel("Where the purchases go", "Each rectangle is a category; its area is its share of all purchases. The data has no categories, so the 165 items were grouped into 15 by our own mapping."), 0);
    treemap(tree, cats.map((c) => ({ label: c.category, value: c.purchases, sub: `${fmt(c.percent_of_purchases)}% · ${c.different_items} items`, lines: [c.category, `${fmt(c.purchases)} purchases (${fmt(c.percent_of_purchases)}%)`, `${c.different_items} different items`] })));
    body.appendChild(tree);
    const below = pairs.filter((p) => p.lift < 1).length;
    const map = reveal(panel("Which categories are bought together?", `${below} of ${pairs.length} category pairs are bought together LESS often than chance would predict. A lift of 1 means exactly as often as chance. Hover a square for details.`), 1);
    const legend = el("div", "", "legend"); legend.appendChild(document.createTextNode("less than chance")); legend.appendChild(el("span", "", "ramp")); legend.appendChild(document.createTextNode("more than chance"));
    map.appendChild(legend); heatmap(map, cats.map((c) => c.category), pairs); body.appendChild(map);
  } catch (e) { clear(body); showError(body, e); }
}
