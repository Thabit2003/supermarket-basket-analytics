/*
  app.js: the shell. It builds the sidebar, switches pages, runs the Ctrl+K command palette
  and remembers the theme. The pages themselves live in pages.js and tools.js.
  Written with AI assistance, then reviewed and tested by the author.
*/
import { el, clear, api, state, router, icon, hideTip, showError, skeleton } from "./core.js";
import { dashboard, explore, missions, categories } from "./pages.js";
import { search, manage, sql, reports } from "./tools.js";
import { chat } from "./chat.js";

// id, title, one-line description, icon, sidebar group, the function that draws it
const PAGES = [
  { id: "dashboard", title: "Dashboard", about: "How the shop is doing: baskets, members, trends and the busiest days.", icon: "dashboard", group: "Analyse", render: dashboard },
  { id: "chat", title: "Ask the data", about: "Ask questions in plain English. Every answer is worked out from the database, never guessed.", icon: "sparkle", group: "Analyse", render: chat },
  { id: "explore", title: "Explore an item", about: "Pick any item and see what it is bought with, drawn as a live network.", icon: "explore", group: "Analyse", render: explore },
  { id: "missions", title: "Shopping missions", about: "Groups of items that belong together, found with graph search. Move the sliders and watch them change.", icon: "missions", group: "Analyse", render: missions },
  { id: "categories", title: "Categories", about: "Where the purchases go, and which categories are bought together.", icon: "categories", group: "Analyse", render: categories },
  { id: "search", title: "Search baskets", about: "Filter every basket by member, item, date or size.", icon: "search", group: "Data", render: search },
  { id: "manage", title: "Manage baskets", about: "Add, edit and delete baskets. Every change is checked, saved and logged.", icon: "manage", group: "Data", render: manage },
  { id: "sql", title: "SQL console", about: "Ask the database your own questions. Read-only and safe.", icon: "sql", group: "Data", render: sql },
  { id: "charts", title: "Report charts", about: "The print-quality charts drawn by Python for the report.", icon: "charts", group: "Export", render: reports },
];
const byId = new Map(PAGES.map((p) => [p.id, p]));

// ---------------------------------------------------------------- build the shell
const root = document.getElementById("app");
const app = el("div", "", "app"), side = el("aside", "", "sidebar"), main = el("main", "", "main");
const brand = el("div", "", "brand"), logo = el("div", "", "logo"); logo.appendChild(icon("basket", 22)); brand.appendChild(logo);
const brandText = el("div"); brandText.appendChild(el("b", "Basket Atlas")); brandText.appendChild(el("span", "Supermarket basket analytics")); brand.appendChild(brandText); side.appendChild(brand);

const navButtons = new Map();
let lastGroup = "";
PAGES.forEach((p) => {
  if (p.group !== lastGroup) { side.appendChild(el("div", p.group, "nav-label")); lastGroup = p.group; }
  const b = el("button", "", "nav-item"); b.dataset.page = p.id; b.appendChild(icon(p.icon, 19)); b.appendChild(el("span", p.title)); b.onclick = () => router.go(p.id);
  navButtons.set(p.id, b); side.appendChild(b);
});
const foot = el("div", "", "sidebar-foot"), modePill = el("div", "", "pill"), themeBtn = el("button", "", "btn");
foot.appendChild(modePill); foot.appendChild(themeBtn); side.appendChild(foot);

const topbar = el("div", "", "topbar"), titles = el("div"), heading = el("h1"), about = el("p"); titles.appendChild(heading); titles.appendChild(about);
const searchBtn = el("button", "", "search-btn"); searchBtn.id = "open-palette"; searchBtn.appendChild(icon("search", 17)); searchBtn.appendChild(el("span", "Search or jump to...")); searchBtn.appendChild(el("kbd", "Ctrl K"));
topbar.appendChild(titles); topbar.appendChild(searchBtn);
const content = el("div", "", "content"); content.id = "content"; main.appendChild(topbar); main.appendChild(content);
app.appendChild(side); app.appendChild(main); root.appendChild(app);

// ---------------------------------------------------------------- router
let renderToken = 0;                                       // so a slow page cannot draw over a newer one
router.go = (id, arg) => {
  const page = byId.get(id) || byId.get("dashboard");
  hideTip(); renderToken++;
  const mine = renderToken;
  navButtons.forEach((b, key) => b.classList.toggle("on", key === page.id));
  heading.textContent = page.title; about.textContent = page.about; document.title = `${page.title} · Basket Atlas`;
  if (location.hash.slice(1) !== page.id) history.replaceState(null, "", "#" + page.id);
  window.scrollTo({ top: 0 });
  clear(content);
  Promise.resolve(page.render(content, arg)).catch((e) => { if (mine === renderToken) { clear(content); showError(content, e); } });
};
window.addEventListener("hashchange", () => { const id = location.hash.slice(1); if (byId.has(id)) router.go(id); });

// ---------------------------------------------------------------- theme
function setTheme(name) {
  document.documentElement.setAttribute("data-theme", name);
  clear(themeBtn); themeBtn.appendChild(icon(name === "dark" ? "sun" : "moon", 16)); themeBtn.appendChild(el("span", name === "dark" ? "Light mode" : "Dark mode"));
  try { localStorage.setItem("theme", name); } catch (e) { /* private mode: just do not remember it */ }
}
let saved = null; try { saved = localStorage.getItem("theme"); } catch (e) { /* ignore */ }
setTheme(saved || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
themeBtn.onclick = () => setTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");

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
    PAGES.filter((p) => !q || p.title.toLowerCase().includes(q)).forEach((p) => rows.push({ ic: p.icon, text: p.title, tag: "page", run: () => router.go(p.id) }));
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
searchBtn.onclick = openPalette;
document.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); } });

// ---------------------------------------------------------------- start
(async function start() {
  content.appendChild(skeleton(200, 2));
  try { state.session = await api("/api/session"); } catch (e) { state.session = { editable: false, token: "" }; }
  modePill.className = "pill " + (state.session.editable ? "ok" : "warn");
  modePill.appendChild(el("span", "", "dot")); modePill.appendChild(el("span", state.session.editable ? "Editing enabled" : "Read-only mode"));
  api("/api/items").then((names) => { state.names = names; }).catch(() => {});
  const wanted = location.hash.slice(1);
  router.go(byId.has(wanted) ? wanted : "dashboard");
})();
