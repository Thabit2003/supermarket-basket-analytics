/*
  core.js: the small tools every other file uses.
  Written with AI assistance, then reviewed and tested by the author.

  Safety rule for the whole front end: text from the data goes onto the page only with
  textContent (through el() and svg() below), never as an HTML string. A test checks that
  no file contains the words that build HTML from text.
*/
export const NS = "http://www.w3.org/2000/svg";

// ---------------------------------------------------------------- building elements
export function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null && text !== "") node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
export function svg(tag, attrs, text) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
export function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }
export function fmt(value, digits = 2) {
  return typeof value === "number" ? value.toLocaleString("en-GB", { maximumFractionDigits: digits }) : (value ?? "");
}
export function debounce(fn, ms = 180) { let timer; return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), ms); }; }
let counter = 0;
export const uid = (prefix) => `${prefix}${++counter}`;
export const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------- shared state and navigation
export const state = { start: "", end: "", item: "whole milk", names: null, session: { editable: false, token: "" }, overview: null };
export const router = { go: () => {} };                   // filled in by app.js: router.go("explore", "tea")

// ---------------------------------------------------------------- talking to the server
export async function api(path, params = {}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value !== undefined && value !== null && value !== "") query.set(key, value);
  const text = query.toString();
  return readAnswer(await fetch(path + (text ? "?" + text : "")));
}
// A change. The secret token proves the request came from a page this server gave out.
export async function post(path, data) {
  return readAnswer(await fetch(path, {
    method: "POST", body: JSON.stringify(data),
    headers: { "Content-Type": "application/json", "X-CSRF-Token": state.session.token },
  }));
}
async function readAnswer(response) {
  let data;
  try { data = await response.json(); } catch (e) { throw new Error("The server sent an unreadable answer."); }
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}
export function showError(box, error) { box.appendChild(el("div", error.message, "error")); }

// ---------------------------------------------------------------- icons (hand-drawn 24x24 line icons)
const ICONS = {
  dashboard: "M3 3h7v9H3z M14 3h7v5h-7z M14 12h7v9h-7z M3 16h7v5H3z",
  explore: "M18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M6 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M18 22a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M8.6 13.5l6.8 4 M15.4 6.5l-6.8 4",
  missions: "M12 2l10 5-10 5L2 7z M2 17l10 5 10-5 M2 12l10 5 10-5",
  categories: "M21.2 15.9A10 10 0 1 1 8 2.8 M22 12A10 10 0 0 0 12 2v10z",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16z M21 21l-4.3-4.3",
  manage: "M12 20h9 M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
  sql: "M4 17l6-6-6-6 M12 19h8",
  charts: "M3 3h18v18H3z M8.5 10a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z M21 15l-5-5L5 21",
  moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z",
  sun: "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10z M12 1v2 M12 21v2 M4.2 4.2l1.4 1.4 M18.4 18.4l1.4 1.4 M1 12h2 M21 12h2 M4.2 19.8l1.4-1.4 M18.4 5.6l1.4-1.4",
  trash: "M3 6h18 M8 6V4h8v2 M19 6l-1 14H6L5 6 M10 11v5 M14 11v5",
  plus: "M12 5v14 M5 12h14", minus: "M5 12h14", x: "M18 6L6 18 M6 6l12 12", check: "M20 6L9 17l-5-5",
  basket: "M3 9h18l-2 11H5z M8 9l3-6 M16 9l-3-6",
  trend: "M3 17l6-6 4 4 8-8 M14 7h7v7",
  users: "M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2 M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M23 21v-2a4 4 0 0 0-3-3.9 M16 3.1a4 4 0 0 1 0 7.8",
  tag: "M20.6 13.4l-7.2 7.2a2 2 0 0 1-2.8 0L2 12V2h10l8.6 8.6a2 2 0 0 1 0 2.8z M7 7h.01",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z M12 6v6l4 2",
  repeat: "M17 1l4 4-4 4 M3 11V9a4 4 0 0 1 4-4h14 M7 23l-4-4 4-4 M21 13v2a4 4 0 0 1-4 4H3",
  box: "M21 8l-9-5-9 5v8l9 5 9-5z M3.3 7.5L12 12.5l8.7-5 M12 22V12.5",
  lock: "M5 11h14v10H5z M8 11V7a4 4 0 0 1 8 0v4",
  edit: "M12 20h9 M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
  download: "M12 3v12 M7 10l5 5 5-5 M4 21h16",
  alert: "M12 9v4 M12 17h.01 M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  command: "M18 3a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3H6a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3V6a3 3 0 0 0-3-3 3 3 0 0 0-3 3 3 3 0 0 0 3 3h12a3 3 0 0 0 3-3 3 3 0 0 0-3-3z",
  log: "M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01",
  swap: "M16 3l4 4-4 4 M20 7H4 M8 21l-4-4 4-4 M4 17h16",
  send: "M22 2L11 13 M22 2l-7 20-4-9-9-4z",
  sparkle: "M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z",
  home: "M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M9 22V12h6v10",
  folder: "M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z",
  chevron: "M6 9l6 6 6-6",
  settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z",
  bell: "M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9 M13.7 21a2 2 0 0 1-3.4 0",
  info: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z M12 16v-4 M12 8h.01",
  layers: "M12 2L2 7l10 5 10-5z M2 17l10 5 10-5 M2 12l10 5 10-5",
};
export function icon(name, size = 20) {
  const s = svg("svg", { viewBox: "0 0 24 24", width: size, height: size, fill: "none", stroke: "currentColor", "stroke-width": 1.8,
                         "stroke-linecap": "round", "stroke-linejoin": "round", class: "ico", "aria-hidden": "true" });
  s.appendChild(svg("path", { d: ICONS[name] || ICONS.box }));
  return s;
}

// ---------------------------------------------------------------- tooltip (one shared box that follows the pointer)
const tip = el("div", "", "tip");
document.body.appendChild(tip);
export function showTip(event, lines) {
  clear(tip);
  lines.forEach((line, i) => tip.appendChild(el("div", line, i === 0 ? "tip-title" : "")));
  tip.style.display = "block";
  moveTip(event);
}
export function moveTip(event) {
  const pad = 16, box = tip.getBoundingClientRect();
  let x = event.clientX + pad, y = event.clientY + pad;
  if (x + box.width > window.innerWidth - 8) x = event.clientX - box.width - pad;
  if (y + box.height > window.innerHeight - 8) y = event.clientY - box.height - pad;
  tip.style.left = Math.max(4, x) + "px"; tip.style.top = Math.max(4, y) + "px";
}
export function hideTip() { tip.style.display = "none"; }
export function hover(node, linesFor) {                  // attach a tooltip to any element
  node.addEventListener("mousemove", (e) => showTip(e, linesFor()));
  node.addEventListener("mouseleave", hideTip);
}

// ---------------------------------------------------------------- toasts and the confirm dialog
const toasts = el("div", "", "toasts");
document.body.appendChild(toasts);
export function toast(message, kind = "ok") {
  const box = el("div", "", `toast ${kind}`);
  box.setAttribute("role", "status");
  box.appendChild(icon(kind === "ok" ? "check" : "alert", 20));
  box.appendChild(el("span", message));
  toasts.appendChild(box);
  setTimeout(() => { box.style.transition = "opacity .3s, transform .3s"; box.style.opacity = "0"; box.style.transform = "translateX(20px)"; setTimeout(() => box.remove(), 320); }, kind === "ok" ? 3200 : 5200);
}
// Asks "are you sure?" in our own dialog. Resolves true or false.
export function confirmDialog(title, message, yes = "Delete") {
  return new Promise((resolve) => {
    const overlay = el("div", "", "overlay center"), box = el("div", "", "modal"), actions = el("div", "", "actions");
    box.setAttribute("role", "dialog"); box.setAttribute("aria-modal", "true");
    const cancel = el("button", "Cancel", "btn"), ok = el("button", yes, "btn solid-danger");
    const done = (answer) => { document.removeEventListener("keydown", onKey); overlay.remove(); resolve(answer); };
    const onKey = (e) => { if (e.key === "Escape") done(false); };
    cancel.onclick = () => done(false); ok.onclick = () => done(true);
    overlay.addEventListener("mousedown", (e) => { if (e.target === overlay) done(false); });
    document.addEventListener("keydown", onKey);
    box.appendChild(el("h3", title)); box.appendChild(el("div", message, "muted"));
    actions.appendChild(cancel); actions.appendChild(ok); box.appendChild(actions);
    overlay.appendChild(box); document.body.appendChild(overlay); cancel.focus();
  });
}

// ---------------------------------------------------------------- number count-up and loading placeholders
export function countUp(node, target, digits = 0, suffix = "") {
  if (typeof target !== "number" || reduceMotion()) { node.textContent = fmt(target, digits) + suffix; return; }
  const started = performance.now(), duration = 900;
  function frame(now) {
    const t = Math.min(1, (now - started) / duration), eased = 1 - Math.pow(1 - t, 4);
    node.textContent = fmt(target * eased, digits) + suffix;
    if (t < 1 && node.isConnected) requestAnimationFrame(frame); else node.textContent = fmt(target, digits) + suffix;
  }
  requestAnimationFrame(frame);
}
export function skeleton(height = 120, count = 1) {
  const wrap = el("div", "", "stack");
  for (let i = 0; i < count; i++) { const s = el("div", "", "skeleton"); s.style.setProperty("--h", height + "px"); wrap.appendChild(s); }
  return wrap;
}

// ---------------------------------------------------------------- axis maths
export function niceStep(rough) {
  const power = Math.pow(10, Math.floor(Math.log10(rough || 1))), f = rough / power;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * power;
}
export function niceRange(low, high, count) {
  if (high === low) high = low + 1;
  const step = niceStep((high - low) / count);
  return { lo: Math.floor(low / step) * step, hi: Math.ceil(high / step) * step, step };
}
