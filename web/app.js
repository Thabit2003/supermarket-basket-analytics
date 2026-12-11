/*
  app.js: the shell. It builds the sidebar, switches pages, runs the Ctrl+K command palette
  and remembers the theme. The pages themselves live in pages.js and tools.js.
  Written with AI assistance, then reviewed and tested by the author.
*/
import { el, clear, fmt, api, state, router, icon, hideTip, showError, skeleton } from "./core.js";
import { button } from "./ui.js";
import { dashboard, explore, missions, categories } from "./pages.js";
import { manage, sql, reports } from "./tools.js";
import { chat } from "./chat.js";
import { forecast, customers } from "./insights.js";

// id, title, one-line description, icon, sidebar group, the function that draws it
const PAGES = [
  { id: "dashboard", title: "Dashboard", about: "How the shop is doing: baskets, members, trends and the busiest days. Pick a date range, then find individual baskets at the bottom.", icon: "dashboard", group: "Analyse", render: dashboard },
  { id: "chat", title: "Ask the data", about: "Ask questions in plain English. Every answer is worked out from the database, never guessed.", icon: "sparkle", group: "Analyse", render: chat },
  { id: "explore", title: "Explore an item", about: "Pick any item and see what it is bought with, drawn as a live network.", icon: "explore", group: "Analyse", render: explore },
  { id: "missions", title: "Shopping missions", about: "Groups of items that belong together, found with graph search. Move the sliders and watch them change.", icon: "missions", group: "Analyse", render: missions },
  { id: "categories", title: "Categories", about: "Where the purchases go, and which categories are bought together.", icon: "categories", group: "Analyse", render: categories },
  { id: "forecast", title: "Demand forecast", about: "Time series and linear regression: the next months of baskets for the shop or one item, with a likely range, the fitted trend and a stocking table.", icon: "trend", group: "Predict", render: forecast },
  { id: "customers", title: "Customers", about: "Segments of similar shoppers, and churn alerts checked against what members really did.", icon: "users", group: "Predict", render: customers },
  { id: "manage", title: "Edit baskets", about: "Admin only: add, edit and delete baskets. Every change is checked, saved and logged.", icon: "manage", group: "Admin", admin: true, render: manage },
  { id: "sql", title: "SQL console", about: "Ask the database your own questions. Read-only and safe.", icon: "sql", group: "Tools", render: sql },
  { id: "charts", title: "Report charts", about: "The print-quality charts drawn by Python for the report.", icon: "charts", group: "Tools", render: reports },
];
const byId = new Map(PAGES.map((p) => [p.id, p]));

// ---------------------------------------------------------------- build the shell
// Layout (left to right): a narrow icon rail with the four sections, a sidebar with every page
// and a few live numbers, then the main area: top bar, page header with tabs, and the page itself.
const GROUPS = [["Analyse", "dashboard"], ["Predict", "trend"], ["Admin", "settings"], ["Tools", "sql"]];
const root = document.getElementById("app");
const app = el("div", "", "app"), rail = el("nav", "", "rail"), side = el("aside", "", "sidebar"), main = el("main", "", "main");
rail.setAttribute("aria-label", "Sections");

// ---- the icon rail
const logo = el("div", "", "logo"); logo.appendChild(icon("basket", 22)); rail.appendChild(logo); rail.appendChild(el("div", "", "rail-sep"));
const railButtons = new Map();
GROUPS.forEach(([name, ic]) => {
  const b = el("button", "", "rail-btn"); b.title = name; b.setAttribute("aria-label", name); b.appendChild(icon(ic, 21));
  b.onclick = () => router.go(PAGES.find((p) => p.group === name).id);
  railButtons.set(name, b); rail.appendChild(b);
});
const railFoot = el("div", "", "rail-foot"), paletteBtn = el("button", "", "rail-btn");
paletteBtn.title = "Search (Ctrl K)"; paletteBtn.setAttribute("aria-label", "Search"); paletteBtn.appendChild(icon("command", 20));
railFoot.appendChild(paletteBtn); rail.appendChild(railFoot);

// ---- the sidebar: pages as folders, live dataset numbers, the assistant
const ws = el("div", "", "ws"); ws.appendChild(el("b", "Basket Atlas")); ws.appendChild(el("span", "Supermarket analytics")); side.appendChild(ws);
side.appendChild(el("div", "Pages", "side-title"));
const navButtons = new Map(), folders = new Map();
GROUPS.forEach(([name]) => {
  const folder = el("div", "", "folder"), head = el("button", "", "folder-head"), body = el("div", "", "folder-body");
  head.appendChild(icon("folder", 18)); head.appendChild(el("span", name)); const chev = icon("chevron", 15); chev.classList.add("chev"); head.appendChild(chev);
  head.onclick = () => folder.classList.toggle("shut");
  PAGES.filter((p) => p.group === name).forEach((p) => {
    const b = el("button", "", "nav-item"); b.dataset.page = p.id;
    const tile = el("span", "", "tile"); tile.appendChild(icon(p.icon, 13)); b.appendChild(tile); b.appendChild(el("span", p.title));
    b.onclick = () => router.go(p.id); navButtons.set(p.id, b); body.appendChild(b);
  });
  folder.appendChild(head); folder.appendChild(body); folders.set(name, folder); side.appendChild(folder);
});
side.appendChild(el("div", "Dataset", "side-title"));
const dataset = el("div", "", "dataset"); side.appendChild(dataset);
const DATASET_ROWS = [["baskets", "Baskets", "blue"], ["members", "Members", "green"], ["items", "Different items", "amber"], ["units", "Units bought", "red"]];
async function refreshDataset() {                          // the numbers come from the database, never typed in
  try {
    const o = (await api("/api/overview")).overview; clear(dataset);
    DATASET_ROWS.forEach(([key, label, tone]) => {
      const row = el("div", "", "data-row"); row.appendChild(el("i", "", "swatch-dot tone-" + tone)); row.appendChild(el("span", label)); row.appendChild(el("em", fmt(o[key], 0)));
      dataset.appendChild(row);
    });
  } catch (e) { /* the sidebar numbers are a nicety: leave them as they were */ }
}
side.appendChild(el("div", "Assistant", "side-title"));
const bot = el("button", "", "person"), botAvatar = el("span", "", "person-avatar"), botText = el("span");
botAvatar.appendChild(icon("sparkle", 18)); botAvatar.appendChild(el("i", "", "online")); botText.appendChild(el("b", "Data assistant")); botText.appendChild(el("small", "Ask in plain English"));
bot.appendChild(botAvatar); bot.appendChild(botText); bot.onclick = () => router.go("chat"); side.appendChild(bot);

// ---- the top bar and the page header
const topbar = el("header", "", "topbar");
const searchBtn = el("button", "", "search-btn"); searchBtn.id = "open-palette"; searchBtn.appendChild(icon("search", 17)); searchBtn.appendChild(el("span", "Search or jump to...")); searchBtn.appendChild(el("kbd", "Ctrl K"));
const chip = el("div", "", "user-chip"), avatar = el("span", "", "user-avatar", ), chipText = el("span"), modeLine = el("small");
avatar.textContent = "SA"; chipText.appendChild(el("b", "Store analyst")); chipText.appendChild(modeLine); chip.appendChild(avatar); chip.appendChild(chipText);
topbar.appendChild(searchBtn); topbar.appendChild(chip);

const headWrap = el("div", "", "head-wrap"), pageHead = el("div", "", "page-head"), tile = el("div", "", "page-tile");
const titles = el("div", "", "page-titles"), heading = el("h1"), about = el("p"); titles.appendChild(heading); titles.appendChild(about);
const askBtn = button("Ask the data", "primary", "sparkle"); askBtn.onclick = () => router.go("chat");
const actions = el("div", "", "page-actions"); actions.appendChild(askBtn);
pageHead.appendChild(tile); pageHead.appendChild(titles); pageHead.appendChild(actions);
const tabsRow = el("div", "", "tabs-row"), tabs = el("div", "", "tabs"), themeSeg = el("div", "", "seg");
const themeButtons = {};
[["light", "sun", "Light"], ["dark", "moon", "Dark"]].forEach(([name, ic, label]) => {
  const b = el("button", "", "seg-btn"); b.appendChild(icon(ic, 14)); b.appendChild(el("span", label)); b.onclick = () => setTheme(name);
  themeButtons[name] = b; themeSeg.appendChild(b);
});
tabsRow.appendChild(tabs); tabsRow.appendChild(themeSeg); headWrap.appendChild(pageHead); headWrap.appendChild(tabsRow);
const content = el("div", "", "content"); content.id = "content";
main.appendChild(topbar); main.appendChild(headWrap); main.appendChild(content);
app.appendChild(rail); app.appendChild(side); app.appendChild(main); root.appendChild(app);

// ---------------------------------------------------------------- router
let renderToken = 0;                                       // so a slow page cannot draw over a newer one
router.go = (id, arg) => {
  const page = byId.get(id) || byId.get("dashboard");
  hideTip(); renderToken++;
  const mine = renderToken;
  navButtons.forEach((b, key) => b.classList.toggle("on", key === page.id));
  railButtons.forEach((b, key) => b.classList.toggle("on", key === page.group));
  folders.forEach((f, key) => { if (key === page.group) f.classList.remove("shut"); });
  heading.textContent = page.title; about.textContent = page.about; document.title = `${page.title} · Basket Atlas`;
  clear(tile); tile.appendChild(icon(page.icon, 24));
  clear(tabs);
  PAGES.filter((p) => p.group === page.group && (!p.admin || state.session.editable || p.id === page.id)).forEach((p) => {   // the pages of this section, as tabs
    const t = el("button", p.title, "tab" + (p.id === page.id ? " on" : "")); t.onclick = () => router.go(p.id); tabs.appendChild(t);
  });
  askBtn.style.display = page.id === "chat" ? "none" : "";
  if (location.hash.slice(1) !== page.id) history.replaceState(null, "", "#" + page.id);
  window.scrollTo({ top: 0 });
  clear(content);
  refreshDataset();
  Promise.resolve(page.render(content, arg)).catch((e) => { if (mine === renderToken) { clear(content); showError(content, e); } });
};
window.addEventListener("hashchange", () => { const id = location.hash.slice(1); if (byId.has(id)) router.go(id); });

// ---------------------------------------------------------------- theme (light is the default)
function setTheme(name) {
  document.documentElement.setAttribute("data-theme", name);
  Object.entries(themeButtons).forEach(([key, b]) => b.classList.toggle("on", key === name));
  try { localStorage.setItem("theme", name); } catch (e) { /* private mode: just do not remember it */ }
}
let saved = null; try { saved = localStorage.getItem("theme"); } catch (e) { /* ignore */ }
setTheme(saved === "dark" ? "dark" : "light");

// ---------------------------------------------------------------- command palette (Ctrl+K)
function openPalette() {
  if (document.querySelector(".palette")) return;
  const overlay = el("div", "", "overlay"), box = el("div", "", "palette"), input = el("input"), list = el("ul"), hint = el("div", "", "hint");
  input.placeholder = "Jump to a page, an item or a basket number..."; input.setAttribute("aria-label", "Search");
  ["↑↓ move", "Enter open", "Esc close"].forEach((t) => hint.appendChild(el("span", t)));
  box.appendChild(input); box.appendChild(list); box.appendChild(hint); overlay.appendChild(box); document.body.appendChild(overlay); input.focus();
  let rows = [], at = 0;
  const close = () => { document.removeEventListener("keydown", onKey, true); overlay.remove(); };
  function build() {
    const q = input.value.trim().toLowerCase(); rows = [];
    PAGES.filter((p) => (!p.admin || state.session.editable) && (!q || p.title.toLowerCase().includes(q))).forEach((p) => rows.push({ ic: p.icon, text: p.title, tag: "page", run: () => router.go(p.id) }));
    if (/^\d+$/.test(q)) rows.unshift({ ic: "basket", text: `Open basket #${q}`, tag: "basket", run: () => router.go("manage", q) });
    if (q) (state.names || []).filter((n) => n.includes(q)).slice(0, 8).forEach((n) => rows.push({ ic: "tag", text: n, tag: "item", run: () => router.go("explore", n) }));
    at = Math.min(at, Math.max(0, rows.length - 1)); paint();
  }
  function paint() {
    clear(list);
    if (!rows.length) { list.appendChild(el("li", "Nothing matches.")); return; }
    rows.forEach((r, i) => {
      const li = el("li", "", i === at ? "on" : ""); li.appendChild(icon(r.ic, 17)); li.appendChild(el("span", r.text)); li.appendChild(el("small", r.tag));
      li.onmousemove = () => { if (at !== i) { at = i; [...list.children].forEach((x, j) => x.classList.toggle("on", j === i)); } };
      li.onclick = () => { close(); r.run(); }; list.appendChild(li);
    });
    list.children[at]?.scrollIntoView({ block: "nearest" });
  }
  function onKey(e) {
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); at = Math.min(rows.length - 1, at + 1); paint(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); at = Math.max(0, at - 1); paint(); }
    else if (e.key === "Enter") { e.preventDefault(); const r = rows[at]; if (r) { close(); r.run(); } }
  }
  overlay.addEventListener("mousedown", (e) => { if (e.target === overlay) close(); });
  document.addEventListener("keydown", onKey, true); input.addEventListener("input", () => { at = 0; build(); }); build();
}
searchBtn.onclick = openPalette; paletteBtn.onclick = openPalette;
document.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); } });

// ---------------------------------------------------------------- start
(async function start() {
  content.appendChild(skeleton(200, 2));
  try { state.session = await api("/api/session"); } catch (e) { state.session = { editable: false, token: "" }; }
  const admin = state.session.editable;                    // admin mode can edit; read-only mode can only look
  modeLine.textContent = admin ? "Admin mode" : "Read-only mode"; modeLine.className = admin ? "ok" : "warn";
  if (!admin) { folders.get("Admin").style.display = "none"; railButtons.get("Admin").style.display = "none"; }
  api("/api/items").then((names) => { state.names = names; }).catch(() => {});
  const wanted = location.hash.slice(1);
  router.go(byId.has(wanted) ? wanted : "dashboard");
})();
