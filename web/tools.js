/*
  tools.js: the hands-on pages: the basket finder with its SQL tab (on the Dashboard), Manage baskets (add / edit / delete), Report charts.
  Written with AI assistance, then reviewed and tested by the author.

  Every change goes to the server as a POST with the session token; the server checks the
  token, the origin and the data again, and BasketRepository enforces the database rules.
  Nothing here is trusted to be correct just because the page says so.
*/
import { el, clear, fmt, api, post, state, router, icon, toast, confirmDialog, showError, skeleton } from "./core.js";
import { panel, itemChip, button, field, table, emptyState, segmented } from "./ui.js";

const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
function textInput(type, value = "", width = "") { const i = el("input"); i.type = type; i.value = value; if (width) i.style.width = width; return i; }
async function itemNames() { if (!state.names) { try { state.names = await api("/api/items"); } catch (e) { state.names = []; } } return state.names; }
async function itemList() {                                      // a hidden <datalist> that gives item inputs autocomplete
  let list = document.getElementById("item-names");
  if (!list) { list = el("datalist"); list.id = "item-names"; (await itemNames()).forEach((n) => { const o = el("option"); o.value = n; list.appendChild(o); }); document.body.appendChild(list); }
}
function itemInput(value = "", placeholder = "item name") { const i = textInput("text", value); i.setAttribute("list", "item-names"); i.placeholder = placeholder; return i; }

// ====================================================================== Find baskets (Dashboard): filters or SQL
// One panel, two ways in. "Filters" is for everyone; "SQL" is for people who know SQL and want their own question answered.
// The dashboard's date range narrows the filters too, so one set of dates drives the charts and the table.
export async function basketFinder(box) {
  await itemList();
  const card = panel("Find baskets", "Filter the baskets in the date range above, or switch to SQL and ask the database your own question.");
  const filters = el("div"), sqlBox = el("div"); sqlBox.style.display = "none";
  const tabs = segmented(["Filters", "SQL"], (i) => { filters.style.display = i === 0 ? "" : "none"; sqlBox.style.display = i === 1 ? "" : "none"; });
  tabs.style.marginBottom = "14px";
  card.appendChild(tabs); card.appendChild(filters); card.appendChild(sqlBox); box.appendChild(card);
  filterPane(filters); sqlPane(sqlBox);
}

// saves rows as a CSV file. A leading = + - @ would be run as a formula by a spreadsheet, so those cells get a quote in front
function downloadCsv(columns, rows, filename) {
  const cell = (v) => { let t = v === null || v === undefined ? "" : String(v); if (/^[=+\-@]/.test(t)) t = "'" + t; return '"' + t.replace(/"/g, '""') + '"'; };
  const text = [columns.map(cell).join(",")].concat(rows.map((r) => columns.map((c) => cell(r[c])).join(","))).join("\r\n");
  const link = el("a"); link.href = URL.createObjectURL(new Blob([text], { type: "text/csv" })); link.download = filename; link.click(); URL.revokeObjectURL(link.href);
}

function filterPane(host) {
  const fields = {}, row = el("div", "", "row"), editable = state.session.editable;
  [["member", "Member number", "number", "140px"], ["item", "Contains item", "text", "200px"], ["min_size", "At least this many items", "number", "190px"]]
    .filter(([key]) => key !== "member" || editable)               // read-only mode: no searching by member number
    .forEach(([key, label, type, width]) => { const i = textInput(type, "", width); if (key === "item") i.setAttribute("list", "item-names"); fields[key] = i; row.appendChild(field(label, i)); });
  const go = button("Filter", "primary", "search"), reset = button("Clear", "", "x"), save = button("Download CSV", "", "download");
  row.appendChild(go); row.appendChild(reset); row.appendChild(save);
  const out = el("div"); host.appendChild(row); host.appendChild(out);
  const filterParams = (limit) => {
    const params = { limit }; Object.entries(fields).forEach(([k, i]) => { if (i.value) params[k] = i.value; });
    if (state.start) params.start = state.start; if (state.end) params.end = state.end;
    return params;
  };
  // the file holds every basket that matches the filters, not only the 100 shown on screen
  save.onclick = async () => {
    try {
      const rows = await api("/api/search", filterParams(50000));
      if (!rows.length) { toast("No baskets match, so there is nothing to download."); return; }
      downloadCsv(["basket", "member", "date", "items", "units", "contents"],
        rows.map((r) => ({ basket: r.transaction_id, member: r.member_id, date: r.purchase_date, items: r.basket_size, units: r.units, contents: r.items.join("; ") })), "baskets.csv");
    } catch (e) { showError(out, e); }
  };
  async function run() {
    clear(out); out.appendChild(skeleton(220));
    const params = filterParams(100);
    try {
      const rows = await api("/api/search", params); clear(out);
      out.appendChild(el("div", `${rows.length} basket${rows.length === 1 ? "" : "s"} shown (at most 100). Click a heading to sort and an item to explore it.`, "note"));
      const cols = [{ label: "Basket", key: "transaction_id", raw: true }, { label: "Member", key: "member_id", raw: true }, { label: "Date", key: "purchase_date", raw: true },
        { label: "Items", key: "basket_size", num: true }, { label: "Contents", get: (r) => r.items.join(", "), render: (r) => { const s = el("span"); r.items.forEach((n) => s.appendChild(itemChip(n))); return s; } }];
      if (editable) cols.push({ label: "", get: () => "", render: (r) => { const b = button("Edit", "small", "edit"); b.onclick = () => router.go("manage", r.transaction_id); return b; } });
      out.appendChild(table(rows, cols));
    } catch (e) { clear(out); showError(out, e); }
  }
  go.onclick = run; reset.onclick = () => { Object.values(fields).forEach((i) => (i.value = "")); run(); };
  Object.values(fields).forEach((i) => i.addEventListener("keydown", (e) => { if (e.key === "Enter") run(); }));
  run();
}

async function sqlPane(host) {
  host.appendChild(el("div", "One SELECT statement. The database refuses any change, and at most 200 rows come back. A query that runs for more than 2 seconds is stopped. Press Ctrl+Enter to run. The date range above does not apply here: write the dates into your query." + (state.session.editable ? "" : " Member numbers are hidden in read-only mode, so a query cannot read member_id."), "note"));
  const area = el("textarea");
  area.value = "SELECT c.name AS category, COUNT(*) AS purchases\nFROM basket_items b\nJOIN items i ON i.item_id = b.item_id\nJOIN categories c ON c.category_id = i.category_id\nGROUP BY c.category_id\nORDER BY purchases DESC";
  area.spellcheck = false; host.appendChild(area);
  const row = el("div", "", "row"); row.style.margin = "14px 0 0";
  const go = button("Run query", "primary", "sql"), save = button("Download CSV", "", "download"); row.appendChild(go); row.appendChild(save); host.appendChild(row);
  const out = el("div"); out.style.marginTop = "18px";
  let last = null;
  async function run() {
    clear(out); last = null;
    try {
      const d = await api("/api/sql", { q: area.value }); last = d;
      out.appendChild(el("div", `${d.rows.length} row${d.rows.length === 1 ? "" : "s"}` + (d.cut_short ? ` (cut short at ${d.max_rows})` : ""), "note"));
      const numeric = (c) => d.rows.length > 0 && typeof d.rows[0][c] === "number";
      out.appendChild(table(d.rows, d.columns.map((c) => ({ label: c, key: c, num: numeric(c), raw: !numeric(c) }))));
    } catch (e) { showError(out, e); }
  }
  // what the database looks like, so nobody has to know our code to write a query; click a table to start from it
  host.appendChild(el("div", "Tables (click one to start a query)", "note")); host.lastChild.style.margin = "16px 0 6px";
  const schema = el("div", "", "schema"); host.appendChild(schema);
  try {
    (await api("/api/sql_schema")).forEach((t) => {
      const b = el("button", "", "schema-table"); b.appendChild(el("b", t.table)); b.appendChild(el("span", t.columns.map((c) => c.name).join(", ")));
      b.onclick = () => { area.value = `SELECT ${t.columns.map((c) => c.name).join(", ")} FROM ${t.table} LIMIT 20`; run(); }; schema.appendChild(b);
    });
  } catch (e) { /* the table list is optional */ }
  const chips = el("div"); chips.style.marginTop = "8px";
  try { (await api("/api/sql_examples")).forEach((e) => { const c = el("button", e.title, "chip"); c.onclick = () => { area.value = e.sql; run(); }; chips.appendChild(c); }); } catch (e) { /* examples are optional */ }
  host.appendChild(el("div", "Examples", "note")); host.lastChild.style.margin = "16px 0 4px"; host.appendChild(chips); host.appendChild(out);
  save.onclick = () => {
    if (!last) return;
    downloadCsv(last.columns, last.rows, "query_result.csv");
  };
  go.onclick = run; area.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) run(); });
  run();
}

// ====================================================================== Manage baskets
function pickItemDialog(title, current) {                        // asks for an item name. Resolves to the name or null
  return new Promise((resolve) => {
    const overlay = el("div", "", "overlay center"), box = el("div", "", "modal"), input = itemInput("", "type a new item"), actions = el("div", "", "actions");
    const cancel = button("Cancel"), ok = button("Swap", "primary");
    const done = (v) => { document.removeEventListener("keydown", onKey); overlay.remove(); resolve(v); };
    const onKey = (e) => { if (e.key === "Escape") done(null); if (e.key === "Enter" && input.value.trim()) done(input.value.trim().toLowerCase()); };
    cancel.onclick = () => done(null); ok.onclick = () => input.value.trim() && done(input.value.trim().toLowerCase());
    overlay.addEventListener("mousedown", (e) => { if (e.target === overlay) done(null); }); document.addEventListener("keydown", onKey);
    box.appendChild(el("h3", title)); box.appendChild(el("div", `Replace "${current}" with:`, "note")); input.style.width = "100%"; box.appendChild(input);
    actions.appendChild(cancel); actions.appendChild(ok); box.appendChild(actions); overlay.appendChild(box); document.body.appendChild(overlay); input.focus();
  });
}

export async function manage(box, arg) {
  await itemList();
  const editable = state.session.editable;
  if (!editable) {
    const b = el("div", "", "banner"); b.appendChild(icon("lock", 18));
    b.appendChild(el("span", "The server is in read-only mode, so baskets can be looked at but not changed. Start the server without --read-only to open admin mode and edit.")); box.appendChild(b);
  }
  const split = el("div", "", "split"), left = el("div", "", "stack"), right = el("div"); split.appendChild(left); split.appendChild(right); box.appendChild(split);
  const logBox = panel("Recent changes", "Every change made here is written to the activity log, with the time."); logBox.style.marginTop = "18px"; box.appendChild(logBox);
  const logList = el("div", "", "log"); logBox.appendChild(logList);
  async function loadLog() {
    clear(logList);
    try { const lines = await api("/api/log", { n: 10 }); if (!lines.length) logList.appendChild(el("div", "Nothing yet.")); lines.slice().reverse().forEach((l) => logList.appendChild(el("div", l))); }
    catch (e) { showError(logList, e); }
  }

  // ---- left: find a basket
  const find = panel("Find a basket", editable ? "Search by basket number, member or item." : "Search by basket number or item.");
  const num = textInput("number", "", "100%"), member = textInput("number", "", "100%"), item = itemInput("", "contains item");
  num.placeholder = "basket number"; member.placeholder = "member number"; item.style.width = "100%";
  const fr = el("div", "", "stack"); fr.style.gap = "10px"; [num, member, item].forEach((c) => { if (c !== member || editable) fr.appendChild(c); });   // read-only mode: no member search
  const findBtn = button("Find", "primary", "search"), newBtn = button("New basket", "", "plus"); newBtn.disabled = !editable;
  const btnRow = el("div", "", "row"); btnRow.style.margin = "12px 0 0"; btnRow.appendChild(findBtn); btnRow.appendChild(newBtn);
  find.appendChild(fr); find.appendChild(btnRow); left.appendChild(find);
  const results = el("div", "", "list"); const resultsPanel = panel("Results"); resultsPanel.appendChild(results); left.appendChild(resultsPanel);

  let selected = null;
  function listEntry(b) {
    const entry = el("button", "", "list-item" + (b.transaction_id === selected ? " on" : "")); entry.dataset.id = b.transaction_id;
    entry.appendChild(el("b", `Basket #${b.transaction_id}`)); entry.appendChild(el("span", b.purchase_date, "muted"));
    entry.appendChild(el("small", `Member ${b.member_id} · ${b.items.join(", ")}`)); entry.onclick = () => openBasket(b.transaction_id); return entry;
  }
  async function runFind() {
    clear(results);
    try {
      let rows;
      if (num.value) rows = [await api("/api/basket", { id: num.value })];
      else rows = await api("/api/search", { member: member.value, item: item.value, limit: 30 });
      if (!rows.length) results.appendChild(emptyState("search", "No baskets match."));
      rows.forEach((b) => results.appendChild(listEntry(b)));
    } catch (e) { showError(results, e); }
  }
  findBtn.onclick = runFind; [num, member, item].forEach((i) => i.addEventListener("keydown", (e) => { if (e.key === "Enter") runFind(); }));

  // ---- shared: run a change, show the result, redraw
  async function change(path, data, message, after) {
    try { const answer = await post(path, data); toast(message(answer)); await loadLog(); after(answer); }
    catch (e) { toast(e.message, "bad"); }
  }
  function refreshEntry(basket) {
    const old = results.querySelector(`[data-id="${basket.transaction_id}"]`);
    if (old) results.replaceChild(listEntry(basket), old);
  }

  // ---- right: the editor for one basket
  async function openBasket(tid) {
    selected = Number(tid); results.querySelectorAll(".list-item").forEach((x) => x.classList.toggle("on", Number(x.dataset.id) === selected));
    clear(right); right.appendChild(skeleton(320));
    try { renderEditor(await api("/api/basket", { id: tid })); } catch (e) { clear(right); showError(right, e); }
  }
  function renderEditor(basket) {
    clear(right); selected = basket.transaction_id;
    const card = panel(""); card.classList.add("reveal");
    const head = el("div", "", "panel-head"), title = el("div"); title.appendChild(el("h2", `Basket #${basket.transaction_id}`));
    title.appendChild(el("span", `Member ${basket.member_id} · ${basket.basket_size} different item${basket.basket_size === 1 ? "" : "s"} · ${basket.units} unit${basket.units === 1 ? "" : "s"}`, "muted"));
    const del = button("Delete basket", "danger", "trash"); del.disabled = !editable; head.appendChild(title); head.appendChild(del); card.appendChild(head);

    const dateRow = el("div", "", "row"); dateRow.style.margin = "16px 0";
    const date = textInput("date", basket.purchase_date, "170px"), saveDate = button("Save date", "", "check"); date.disabled = saveDate.disabled = !editable;
    dateRow.appendChild(field("Purchase date", date)); dateRow.appendChild(saveDate); card.appendChild(dateRow);
    saveDate.onclick = () => change("/api/basket/date", { transaction_id: basket.transaction_id, date: date.value }, () => "Date saved.", (a) => { renderEditor(a.basket); refreshEntry(a.basket); });
    del.onclick = async () => {
      if (!(await confirmDialog(`Delete basket #${basket.transaction_id}?`, `This removes the basket and its ${basket.units} unit${basket.units === 1 ? "" : "s"} for good. The activity log will record it.`))) return;
      change("/api/basket/delete", { transaction_id: basket.transaction_id }, () => `Basket #${basket.transaction_id} deleted.`, () => { clear(right); right.appendChild(emptyState("manage", "Basket deleted. Pick another to edit.")); const old = results.querySelector(`[data-id="${basket.transaction_id}"]`); if (old) old.remove(); });
    };

    card.appendChild(el("h3", "Items")); card.lastChild.style.margin = "0 0 10px";
    const lines = el("div", "", "stack"); lines.style.gap = "8px";
    basket.items.forEach((name) => {
      const quantity = basket.quantities[name], line = el("div", "", "editor-line");
      const label = el("div"); label.appendChild(itemChip(name));
      const stepper = el("div", "", "stepper"), minus = button("", "icon", "minus"), plus = button("", "icon", "plus"), count = el("b", String(quantity));
      minus.disabled = !editable || quantity <= 1; plus.disabled = !editable; minus.title = "One fewer"; plus.title = "One more";
      const setQty = (q) => change("/api/basket/item/quantity", { transaction_id: basket.transaction_id, item: name, quantity: q }, () => `${name}: ${q}`, (a) => { renderEditor(a.basket); refreshEntry(a.basket); });
      minus.onclick = () => setQty(quantity - 1); plus.onclick = () => setQty(quantity + 1);
      [minus, count, plus].forEach((n) => stepper.appendChild(n));
      const actions = el("div"), swap = button("", "icon", "swap"), remove = button("", "icon danger", "x"); swap.title = "Swap for another item"; remove.title = "Remove from basket";
      swap.disabled = remove.disabled = !editable; actions.style.cssText = "display:flex;gap:4px"; actions.appendChild(swap); actions.appendChild(remove);
      swap.onclick = async () => { const next = await pickItemDialog("Swap item", name); if (next) change("/api/basket/item/replace", { transaction_id: basket.transaction_id, old_item: name, new_item: next }, () => `${name} swapped for ${next}.`, (a) => { renderEditor(a.basket); refreshEntry(a.basket); }); };
      remove.onclick = async () => {
        if (basket.items.length === 1 && !(await confirmDialog("Remove the last item?", "A basket cannot be empty, so this also deletes the whole basket.", "Remove and delete"))) return;
        change("/api/basket/item/remove", { transaction_id: basket.transaction_id, item: name }, (a) => (a.basket_deleted ? "Last item removed, so the basket was deleted." : `${name} removed.`),
          (a) => { if (a.basket_deleted) { clear(right); right.appendChild(emptyState("manage", "That basket no longer exists.")); const old = results.querySelector(`[data-id="${basket.transaction_id}"]`); if (old) old.remove(); } else { renderEditor(a.basket); refreshEntry(a.basket); } });
      };
      line.appendChild(label); line.appendChild(stepper); line.appendChild(actions); lines.appendChild(line);
    });
    card.appendChild(lines);

    const addRow = el("div", "", "row"); addRow.style.marginTop = "16px";
    const newItem = itemInput("", "add an item..."), newQty = textInput("number", "1", "90px"); newQty.min = 1; newItem.style.width = "230px"; newItem.disabled = newQty.disabled = !editable;
    const add = button("Add item", "primary", "plus"); add.disabled = !editable;
    addRow.appendChild(field("Add an item", newItem)); addRow.appendChild(field("Quantity", newQty)); addRow.appendChild(add); card.appendChild(addRow);
    add.onclick = () => change("/api/basket/item/add", { transaction_id: basket.transaction_id, item: newItem.value, quantity: Number(newQty.value) || 1 }, () => `${newItem.value.trim().toLowerCase()} added.`, (a) => { renderEditor(a.basket); refreshEntry(a.basket); });
    newItem.addEventListener("keydown", (e) => { if (e.key === "Enter") add.click(); });
    right.appendChild(card);
  }

  // ---- right: a form for a new basket
  function renderNew() {
    clear(right); selected = null; results.querySelectorAll(".list-item").forEach((x) => x.classList.remove("on"));
    const card = panel("New basket", "A basket is one member's visit on one day. Each member can have one basket per day."); card.classList.add("reveal");
    const top = el("div", "", "row"), who = textInput("number", "", "150px"), when = textInput("date", today(), "170px"); who.min = 1;
    top.appendChild(field("Member number", who)); top.appendChild(field("Date", when)); card.appendChild(top);
    const lines = el("div", "", "add-lines"); card.appendChild(lines);
    function addLine() {
      const line = el("div", "", "line"), name = itemInput(), qty = textInput("number", "1"); qty.min = 1; qty.setAttribute("aria-label", "quantity");
      const drop = button("", "icon danger", "x"); drop.onclick = () => { if (lines.children.length > 1) line.remove(); };
      line.appendChild(name); line.appendChild(qty); line.appendChild(drop); lines.appendChild(line); return name;
    }
    addLine().focus();
    const more = button("Another item", "small", "plus"); more.onclick = () => addLine().focus(); more.style.marginTop = "10px"; card.appendChild(more);
    const save = button("Create basket", "primary", "check"); save.style.cssText = "margin:18px 0 0 10px"; card.appendChild(save);
    save.onclick = () => {
      const items = [...lines.children].map((l) => ({ name: l.children[0].value, quantity: Number(l.children[1].value) || 1 })).filter((x) => x.name.trim());
      change("/api/basket/add", { member_id: who.value, date: when.value, items }, (a) => `Basket #${a.basket.transaction_id} created.`, (a) => { renderEditor(a.basket); const old = results.querySelector(`[data-id="${a.basket.transaction_id}"]`); if (!old) results.prepend(listEntry(a.basket)); else refreshEntry(a.basket); });
    };
    right.appendChild(card);
  }
  newBtn.onclick = renderNew;

  right.appendChild(emptyState("manage", editable ? "Pick a basket on the left to edit it, or create a new one." : "Pick a basket on the left to look at it."));
  runFind(); loadLog();
  if (arg) openBasket(arg);
}

// ====================================================================== Report charts (drawn by Python)
export async function reports(box) {
  const card = panel("Report charts", "These are the fixed, print-quality charts drawn by Python (matplotlib) for the report. Click one to draw it."); card.classList.add("reveal");
  const row = el("div", "", "row"), out = el("div"); card.appendChild(row); box.appendChild(card); out.style.marginTop = "18px"; box.appendChild(out);
  try {
    (await api("/api/charts")).forEach((c) => {
      const b = button(c.label, "", "charts");
      b.onclick = () => {
        clear(out); out.appendChild(skeleton(360));
        const img = el("img", "", "report-chart"); img.alt = c.label;
        img.onload = () => { clear(out); out.appendChild(img); };
        img.onerror = () => { clear(out); out.appendChild(el("div", "The chart could not be drawn.", "error")); };
        img.src = "/chart?name=" + encodeURIComponent(c.name);
      };
      row.appendChild(b);
    });
  } catch (e) { showError(box, e); }
}
