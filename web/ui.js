/*
  ui.js: reusable page pieces: sortable tables, item chips, the date filter, panels.
  Written with AI assistance, then reviewed and tested by the author.
*/
import { el, clear, fmt, state, router, icon, debounce } from "./core.js";

// A panel (white card) with a title and an optional explanation. Returns {panel, body}.
export function panel(title, note, extraClass = "") {
  const box = el("div", "", "panel " + extraClass);
  if (title) box.appendChild(el("h2", title));
  if (note) box.appendChild(el("div", note, "note"));
  return box;
}

// An item name you can click to jump to the Explore page.
export function itemChip(name) {
  let hash = 0;                                      // the same item always gets the same pastel colour
  for (const ch of String(name)) hash = (hash * 31 + ch.charCodeAt(0)) % 997;
  const chip = el("button", name, "chip tone" + (hash % 5));
  chip.onclick = () => router.go("explore", name);
  return chip;
}

// A segmented switch. options = [label]; onPick(index).
export function segmented(options, onPick, initial = 0) {
  const group = el("div", "", "seg");
  options.forEach((label, i) => {
    const b = el("button", label); if (i === initial) b.classList.add("on");
    b.onclick = () => { [...group.children].forEach((x, j) => x.classList.toggle("on", j === i)); onPick(i); };
    group.appendChild(b);
  });
  return group;
}

// A button with an icon.
// a coloured message box with an icon. kind "good" is green; anything else is the warning style
export function banner(kind, text) {
  const b = el("div", "", "banner " + (kind === "good" ? "good" : ""));
  b.appendChild(icon(kind === "good" ? "check" : "alert", 18)); b.appendChild(el("span", text));
  return b;
}

export function button(text, kind = "", iconName = "") {
  const b = el("button", "", "btn " + kind);
  if (iconName) b.appendChild(icon(iconName, 16));
  if (text) b.appendChild(el("span", text));
  return b;
}

// A labelled form control.
export function field(label, control) { const l = el("label", label); l.appendChild(control); return l; }

// A slider with its current value written beside it.
export function slider(label, min, max, step, value, onChange) {
  const input = el("input"); input.type = "range"; input.min = min; input.max = max; input.step = step; input.value = value;
  const shown = el("span", String(value), "val"), wrap = el("div"); wrap.style.cssText = "display:flex;gap:10px;align-items:center";
  wrap.appendChild(input); wrap.appendChild(shown);
  input.oninput = () => { shown.textContent = input.value; onChange(Number(input.value)); };
  return field(label, wrap);
}

// The date filter shared by the Dashboard and Categories pages.
export function rangeBar(onChange) {
  const bar = el("div", "", "row"), from = el("input"), to = el("input");
  from.type = to.type = "date"; from.value = state.start; to.value = state.end;
  const set = (start, end) => { state.start = start; state.end = end; onChange(); };
  from.onchange = () => set(from.value, to.value); to.onchange = () => set(from.value, to.value);
  bar.appendChild(field("From", from)); bar.appendChild(field("To", to));
  const presets = [["Whole period", "", ""], ["2014", "2014-01-01", "2014-12-31"], ["2015", "2015-01-01", "2015-12-31"],
                   ["First half of 2015", "2015-01-01", "2015-06-30"], ["Last quarter", "2015-10-01", "2015-12-31"]];
  const group = el("div", "", "seg");
  presets.forEach(([text, a, b]) => {
    const btn = el("button", text); if (state.start === a && state.end === b) btn.classList.add("on");
    btn.onclick = () => set(a, b); group.appendChild(btn);
  });
  bar.appendChild(group);
  return bar;
}

// A table; click a heading to sort. cols = [{label, key | get, num, raw, render(row) -> element}]
export function table(rows, cols) {
  const wrap = el("div", "", "table-wrap"), t = el("table");
  wrap.appendChild(t);
  let sortCol = null, direction = 1;
  const value = (c, r) => (c.get ? c.get(r) : r[c.key]);
  function draw() {
    clear(t);
    const thead = el("thead"), head = el("tr");
    cols.forEach((c, i) => {
      const th = el("th", c.label + (sortCol === i ? (direction > 0 ? "  ▲" : "  ▼") : ""), "sortable" + (c.num ? " num" : ""));
      th.onclick = () => { if (sortCol === i) direction = -direction; else { sortCol = i; direction = c.num ? -1 : 1; } draw(); };
      head.appendChild(th);
    });
    thead.appendChild(head); t.appendChild(thead);
    const data = rows.slice();
    if (sortCol !== null) { const c = cols[sortCol]; data.sort((a, b) => { const x = value(c, a), y = value(c, b); return (x > y ? 1 : x < y ? -1 : 0) * direction; }); }
    const tbody = el("tbody");
    data.forEach((row) => {
      const tr = el("tr");
      cols.forEach((c) => {
        const td = el("td", "", c.num ? "num" : "");
        if (c.render) td.appendChild(c.render(row));
        else {
          const v = value(c, row); td.textContent = c.raw ? (v ?? "") : Array.isArray(v) ? v.join(", ") : fmt(v);
          if (td.textContent.length <= 24) td.classList.add("nowrap");     // short values such as dates stay on one line; long text may wrap
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    if (!data.length) { const tr = el("tr"), td = el("td", "Nothing to show."); td.colSpan = cols.length; td.className = "muted"; tr.appendChild(td); tbody.appendChild(tr); }
    t.appendChild(tbody);
  }
  draw();
  return wrap;
}

export function emptyState(iconName, text) {
  const box = el("div", "", "empty"); box.appendChild(icon(iconName, 34)); box.appendChild(el("div", text)); return box;
}

export { debounce };
